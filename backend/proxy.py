import base64
from contextlib import closing, contextmanager
from http.client import HTTPSConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import ipaddress
import select
import socket
import threading
from time import perf_counter
from urllib.parse import urlsplit

import socks

from backend.clash import mihomo_port
from backend.store import unseal


def authority(host, port):
    return f"[{host}]:{port}" if ":" in host else f"{host}:{port}"


class Relay(ThreadingHTTPServer):
    def __init__(self, proxy):
        self.proxy = proxy
        self.username, self.password = unseal(proxy["secret"])
        super().__init__(("127.0.0.1", 0), ConnectHandler)

    def connect_upstream(self, host, port):
        proxy = self.proxy
        address = (proxy["host"], proxy["port"])
        if proxy["scheme"] == "socks5h":
            return socks.create_connection(
                (host, port), timeout=8, proxy_type=socks.SOCKS5, proxy_addr=address[0],
                proxy_port=address[1], proxy_rdns=True,
                proxy_username=self.username or None, proxy_password=self.password or None,
            )

        connection = socket.create_connection(address, timeout=8)
        try:
            target = authority(host, port)
            headers = [f"CONNECT {target} HTTP/1.1", f"Host: {target}"]
            if self.username:
                token = base64.b64encode(f"{self.username}:{self.password}".encode()).decode()
                headers.append("Proxy-Authorization: Basic " + token)
            connection.sendall(("\r\n".join(headers) + "\r\n\r\n").encode("ascii"))
            # The upstream waits for the tunnel client's TLS handshake after this reply.
            with connection.makefile("rb", buffering=0) as reader:
                status = reader.readline(4096).split()
                if len(status) < 2 or status[1] != b"200":
                    raise OSError("Upstream rejected the tunnel")
                for _ in range(100):
                    line = reader.readline(8192)
                    if line in {b"\r\n", b"\n"}:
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
        except OSError:
            self.send_error(502, "Upstream proxy unavailable")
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
def relay_for(proxy):
    with Relay(proxy) as relay:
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


def check_exit_port(port):
    host = "api.ipify.org"
    route = https_via_port(port, host) if port is not None else closing(HTTPSConnection(host, timeout=12))
    with route as connection:
        connection.request("GET", "/", headers={"Host": host})
        response = connection.getresponse()
        if response.status != 200:
            raise OSError("Exit IP check failed")
        try:
            return str(ipaddress.ip_address(response.read(128).decode("ascii").strip()))
        except ValueError:
            raise OSError("Invalid exit IP") from None
