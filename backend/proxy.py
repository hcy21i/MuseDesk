import base64
from contextlib import closing, contextmanager
from http.client import HTTPException, HTTPSConnection
from ssl import SSLError
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ipaddress
import select
import socket
import threading
from time import perf_counter
from urllib.parse import urlsplit

from backend.clash import mihomo_port
from backend.store import unseal


def authority(host, port):
    return f"[{host}]:{port}" if ":" in host else f"{host}:{port}"


SOCKS_ERRORS = {
    "SOCKS_UNREACHABLE": "无法连接 SOCKS5 服务器，请检查地址、端口与网络。",
    "SOCKS_TIMEOUT": "SOCKS5 连接或握手超时，请检查线路和服务状态。",
    "SOCKS_PROTOCOL": "SOCKS5 握手异常，请核对协议和端口。",
    "SOCKS_METHOD": "SOCKS5 服务器不接受所选认证方式，请核对账密或白名单模式。",
    "SOCKS_AUTH": "SOCKS5 认证失败，请核对用户名、密码和服务有效期。",
    "SOCKS_DNS": "本机无法解析目标域名，请检查本地 DNS 或切换为代理解析。",
    "SOCKS_PROXY_DNS": "本机无法解析 SOCKS5 服务器地址，请检查代理主机名。",
    "SOCKS_DENIED": "SOCKS5 服务器策略拒绝访问目标，请检查线路权限。",
    "SOCKS_HOST": "SOCKS5 目标主机不可达，请检查线路或尝试切换 DNS 解析方式。",
    "SOCKS_ADDRESS": "SOCKS5 不支持目标地址类型，请尝试切换 DNS 解析方式。",
    "SOCKS_TARGET_TIMEOUT": "SOCKS5 已连接，等待代理连接目标超时。",
    "SOCKS_NETWORK": "代理端无法到达目标网络，请检查线路。",
    "SOCKS_TARGET_REFUSED": "目标拒绝连接，请核对目标服务和端口。",
    "SOCKS_TARGET": "SOCKS5 已连接，但代理未能连接目标地址。",
}


class SocksFailure(OSError):
    pass


def socks_tunnel(conn, host, port, username, password, trace=None):
    def read(size):
        data = bytearray()
        while len(data) < size:
            part = conn.recv(size - len(data))
            if not part:
                raise SocksFailure("SOCKS_PROTOCOL")
            data.extend(part)
        return bytes(data)

    def field(value):
        if not 1 <= len(value) <= 255:
            raise SocksFailure("SOCKS_PROTOCOL")
        return bytes([len(value)]) + value

    # Offer exactly the configured method. Some paid endpoints reject
    # mixed offers, and a credentialed proxy must not silently skip auth.
    method = 2 if username else 0
    conn.sendall(bytes([5, 1, method]))
    version, selected = read(2)
    if version != 5:
        raise SocksFailure("SOCKS_PROTOCOL")
    if selected != method:
        raise SocksFailure("SOCKS_METHOD")
    if trace:
        trace("handshake", "已协商账密认证" if username else "已协商免密连接")
    if username:
        conn.sendall(b"\x01" + field(username.encode()) + field(password.encode()))
        if read(2) != b"\x01\x00":
            raise SocksFailure("SOCKS_AUTH")
        if trace:
            trace("auth", "账号密码已通过")

    try:
        ip = ipaddress.ip_address(host)
        target = (b"\x01" if ip.version == 4 else b"\x04") + ip.packed
    except ValueError:
        target = b"\x03" + field(host.encode("idna"))
    conn.sendall(b"\x05\x01\x00" + target + port.to_bytes(2, "big"))
    try:
        version, status, reserved, kind = read(4)
    except TimeoutError:
        raise SocksFailure("SOCKS_TARGET_TIMEOUT") from None
    if version != 5 or reserved:
        raise SocksFailure("SOCKS_PROTOCOL")
    if status:
        codes = {2: "SOCKS_DENIED", 3: "SOCKS_NETWORK", 4: "SOCKS_HOST", 5: "SOCKS_TARGET_REFUSED", 8: "SOCKS_ADDRESS"}
        raise SocksFailure(codes.get(status, "SOCKS_TARGET"))
    size = read(1)[0] if kind == 3 else {1: 4, 4: 16}.get(kind)
    if not size:
        raise SocksFailure("SOCKS_PROTOCOL")
    read(size + 2)


TARGET_ERRORS = {"SOCKS_TARGET", "SOCKS_HOST", "SOCKS_DENIED", "SOCKS_ADDRESS", "SOCKS_DNS",
                 "SOCKS_TARGET_TIMEOUT", "SOCKS_NETWORK", "SOCKS_TARGET_REFUSED"}


def dns_mode(proxy):
    return proxy.get("dnsMode", "local" if proxy.get("localDns") else "remote")


def local_targets(host, port):
    try:
        addresses = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror:
        raise SocksFailure("SOCKS_DNS") from None
    # Prefer IPv4, allow one alternate address, and bound the number of handshakes.
    ordered = sorted(addresses, key=lambda item: item[0] != socket.AF_INET)
    targets = list(dict.fromkeys(item[4][0] for item in ordered))
    if not targets:
        raise SocksFailure("SOCKS_DNS")
    return targets[:2]


class Relay(ThreadingHTTPServer):
    def __init__(self, proxy, trace=None):
        self.trace = trace
        self.proxy = proxy
        self.username, self.password = unseal(proxy["secret"])
        super().__init__(("127.0.0.1", 0), ConnectHandler)

    def connect_upstream(self, host, port):
        if self.proxy["scheme"] != "socks5h":
            return self._connect(host, port)
        try:
            ipaddress.ip_address(host)
        except ValueError:
            pass
        else:
            return self._connect(host, port)
        mode = dns_mode(self.proxy)
        if mode != "local":
            try:
                return self._connect(host, port)
            except SocksFailure as error:
                if mode != "auto" or str(error) not in {"SOCKS_ADDRESS", "SOCKS_HOST", "SOCKS_NETWORK"}:
                    raise
                if self.trace:
                    self.trace("fallback", SOCKS_ERRORS[str(error)])
        targets = local_targets(host, port)
        if self.trace:
            self.trace("dns", "已由本机解析目标域名")
        for index, target in enumerate(targets):
            try:
                return self._connect(target, port)
            except SocksFailure as error:
                if index + 1 == len(targets) or str(error) not in {
                    "SOCKS_HOST", "SOCKS_NETWORK", "SOCKS_TARGET_REFUSED", "SOCKS_ADDRESS"
                }:
                    raise

    def _connect(self, host, port):
        proxy = self.proxy
        address = (proxy["host"], proxy["port"])
        if self.trace:
            self.trace("attempt", "")
        try:
            connection = socket.create_connection(address, timeout=8)
        except socket.gaierror:
            if proxy["scheme"] == "socks5h":
                raise SocksFailure("SOCKS_PROXY_DNS") from None
            raise
        try:
            if self.trace:
                self.trace("tcp", "已连接代理服务器")
            if proxy["scheme"] == "socks5h":
                try:
                    socks_tunnel(connection, host, port, self.username, self.password, self.trace)
                except ConnectionError:
                    raise SocksFailure("SOCKS_PROTOCOL") from None
                if self.trace:
                    self.trace("tunnel", "SOCKS5 隧道已建立")
                return connection
            target = authority(host, port)
            headers = [f"CONNECT {target} HTTP/1.1", f"Host: {target}"]
            if self.username:
                token = base64.b64encode(f"{self.username}:{self.password}".encode()).decode()
                headers.append("Proxy-Authorization: Basic " + token)
            connection.sendall(("\r\n".join(headers) + "\r\n\r\n").encode("ascii"))
            # The upstream waits for the tunnel client's TLS handshake after this reply.
            with connection.makefile("rb", buffering=0) as reader:
                status = reader.readline(4096).split()
                if len(status) > 1 and status[1] == b"407" and self.trace:
                    self.trace("http407", "HTTP 407，代理要求认证或拒绝了凭据")
                if len(status) < 2 or status[1] != b"200":
                    raise OSError("Upstream rejected the tunnel")
                for _ in range(100):
                    line = reader.readline(8192)
                    if line in {b"\r\n", b"\n"}:
                        if self.trace:
                            self.trace("tunnel", "HTTP CONNECT 已通过")
                        return connection
                    if not line or not line.endswith(b"\n"):
                        break
            raise OSError("Invalid upstream response")
        except BaseException:
            connection.close()
            raise


class ConnectHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 15

    def log_message(self, *_):
        pass

    def do_CONNECT(self):
        self.close_connection = True
        try:
            target = urlsplit("//" + self.path)
            if not target.hostname or not target.port or target.netloc != self.path or target.username:
                raise ValueError()
        except ValueError:
            self.send_error(400)
            return
        try:
            upstream = self.server.connect_upstream(target.hostname, target.port)
        except (OSError, UnicodeError) as error:
            reason = "Upstream proxy unavailable"
            if self.server.proxy["scheme"] == "socks5h":
                reason = "SOCKS_TIMEOUT" if isinstance(error, TimeoutError) else "SOCKS_UNREACHABLE"
                if isinstance(error, SocksFailure):
                    reason = str(error)
            self.send_error(502, reason)
            return

        with upstream:
            self.send_response_only(200, "Connection established")
            self.end_headers()
            upstream.settimeout(30)
            self.connection.settimeout(30)
            sockets = (self.connection, upstream)
            try:
                while readable := select.select(sockets, [], [], 300)[0]:
                    for source in readable:
                        payload = source.recv(65536)
                        if not payload:
                            return
                        destination = upstream if source is self.connection else self.connection
                        destination.sendall(payload)
            except OSError:
                return


@contextmanager
def relay_for(proxy, trace=None):
    with Relay(proxy, trace) as relay:
        thread = threading.Thread(target=relay.serve_forever, kwargs={"poll_interval": 0.2}, daemon=True)
        thread.start()
        try:
            yield relay.server_port
        finally:
            relay.shutdown()
            thread.join()


@contextmanager
def https_via_port(port, host):
    connection = HTTPSConnection("127.0.0.1", port, timeout=12)
    connection.set_tunnel(host, 443)
    try:
        yield connection
    except OSError as error:
        # http.client reports failed CONNECTs via the local relay's reason.
        code = str(error).removeprefix("Tunnel connection failed: 502 ")
        if code in SOCKS_ERRORS:
            raise SocksFailure(code) from None
        raise
    finally:
        connection.close()


def proxy_port(proxy, clash=None):
    if proxy["scheme"] == "clash":
        return mihomo_port(proxy, clash or {})
    return relay_for(proxy)


def check_https_port(port, host):
    with https_via_port(port, host) as connection:
        connection.connect()


def check_exit(proxy, clash=None):
    with proxy_port(proxy, clash) as port:
        started = perf_counter()
        ip = check_exit_port(port)
        return ip, round((perf_counter() - started) * 1000)


EXIT_HOSTS = ("api.ipify.org", "checkip.amazonaws.com")


class ExitCheckError(OSError):
    pass


def check_exit_port(port, *, on_failure=None):
    failures = []
    for host in EXIT_HOSTS:
        try:
            return _read_exit(port, host)
        except SocksFailure as error:
            # Only destination-specific failures can benefit from a different host.
            if str(error) not in TARGET_ERRORS:
                raise
            reason = SOCKS_ERRORS[str(error)]
        except SSLError:
            reason = "TLS 握手或证书验证失败"
        except TimeoutError:
            reason = "请求超时"
        except ExitCheckError as error:
            reason = str(error)
        except (OSError, HTTPException):
            reason = "HTTPS 连接失败"
        failures.append(f"{host}（{reason}）")
        if on_failure:
            on_failure(failures[-1])
    raise ExitCheckError("出口检测失败：" + "；".join(failures))


def _read_exit(port, host):
    route = https_via_port(port, host) if port is not None else closing(HTTPSConnection(host, timeout=12))
    with route as connection:
        connection.request("GET", "/", headers={"Host": host})
        response = connection.getresponse()
        if response.status != 200:
            raise ExitCheckError(f"HTTP {response.status}")
        try:
            raw = response.read(64)
            if len(raw) == 64 or b"%" in raw:
                raise ValueError
            return str(ipaddress.ip_address(raw.decode("ascii").strip()))
        except ValueError:
            raise ExitCheckError("未返回有效 IP") from None
