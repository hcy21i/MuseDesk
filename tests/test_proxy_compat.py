import socket
import socketserver
import tempfile
import threading
import unittest
from contextlib import nullcontext
from pathlib import Path
from ssl import SSLError
from unittest.mock import Mock, call, patch

from backend import proxy
from backend.store import load, proxy_endpoint, unseal
from backend.workspace import Workspace


class ExitTests(unittest.TestCase):
    def test_fallback_stays_on_same_route(self):
        for failure in [SSLError(), TimeoutError(), proxy.SocksFailure("SOCKS_TARGET_TIMEOUT"),
                        proxy.SocksFailure("SOCKS_HOST"), proxy.SocksFailure("SOCKS_DENIED")]:
            with self.subTest(failure=failure), patch.object(proxy, "_read_exit", side_effect=[failure, "192.0.2.1"]) as probe:
                self.assertEqual(proxy.check_exit_port(4123), "192.0.2.1")
                self.assertEqual(probe.call_args_list, [call(4123, host) for host in proxy.EXIT_HOSTS])

    def test_auth_and_handshake_fail_fast(self):
        for code in ["SOCKS_AUTH", "SOCKS_METHOD", "SOCKS_PROTOCOL", "SOCKS_UNREACHABLE"]:
            with patch.object(proxy, "_read_exit", side_effect=proxy.SocksFailure(code)) as probe:
                with self.assertRaisesRegex(proxy.SocksFailure, code):
                    proxy.check_exit_port(4321)
                self.assertEqual(probe.call_count, 1)

    def test_rejects_invalid_replies(self):
        def reply(status, body):
            conn = Mock()
            conn.getresponse.return_value.status = status
            conn.getresponse.return_value.read.return_value = body
            return nullcontext(conn)

        with patch.object(proxy, "https_via_port", side_effect=[reply(403, b""), reply(200, b"<html>private</html>")]):
            with self.assertRaises(proxy.ExitCheckError) as result:
                proxy.check_exit_port(42)
            self.assertIn("HTTP 403", str(result.exception))
            self.assertIn("有效 IP", str(result.exception))
            self.assertNotIn("private", str(result.exception))
        with patch.object(proxy, "https_via_port", side_effect=[reply(200, b"bad"), reply(200, b"2001:db8::1\n")]):
            self.assertEqual(proxy.check_exit_port(42), "2001:db8::1")

    def test_real_relay_local_dns_sends_ip_and_remote_sends_name(self):
        seen = []

        class Endpoint(socketserver.StreamRequestHandler):
            def handle(self):
                self.request.settimeout(3)
                if self.rfile.read(3) != bytes([5, 1, 0]):
                    return
                self.wfile.write(bytes([5, 0]))
                kind = self.rfile.read(4)[3]
                size = self.rfile.read(1)[0] if kind == 3 else 4
                seen.append((kind, self.rfile.read(size), self.rfile.read(2)))
                self.wfile.write(bytes([5, 8 if kind == 3 else 0, 0, 1]) + bytes(6))
                if kind == 1:
                    self.wfile.write(self.rfile.read(4))

        with socketserver.TCPServer(("127.0.0.1", 0), Endpoint) as server:
            server.timeout = 4
            for local in (False, True):
                thread = threading.Thread(target=server.handle_request, daemon=True)
                thread.start()
                config = dict(scheme="socks5h", host="127.0.0.1", port=server.server_address[1],
                              secret=None, localDns=local)
                with proxy.relay_for(config) as port:
                    if not local:
                        with self.assertRaisesRegex(proxy.SocksFailure, "SOCKS_ADDRESS"):
                            proxy.check_https_port(port, "localhost")
                    else:
                        with socket.create_connection(("127.0.0.1", port), timeout=4) as conn:
                            conn.sendall(b"CONNECT localhost:443 HTTP/1.1\r\nHost: localhost:443\r\n\r\n")
                            with conn.makefile("rb") as reader:
                                self.assertIn(b"200", reader.readline())
                                self.assertEqual(reader.readline(), b"\r\n")
                                conn.sendall(b"ping")
                                self.assertEqual(reader.read(4), b"ping")
                thread.join(5)
        self.assertEqual(seen, [(3, b"localhost", b"\x01\xbb"), (1, socket.inet_aton("127.0.0.1"), b"\x01\xbb")])


class ProxySettingsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.app = Workspace(self.path)
        saved = self.app.dispatch("saveProxy", {"name": "demo", "endpoint": "localhost:2345:user:pass",
                                                "defaultScheme": "socks5"})
        self.key = saved["data"]["proxies"][0]["id"]

    def test_dns_edit_preserves_credentials_and_invalidates_checks(self):
        self.assertEqual(proxy_endpoint("localhost:2345:user:pass")[0]["scheme"], "http")
        self.assertEqual(proxy_endpoint("http://host:33", "socks5")[0]["scheme"], "http")
        with patch("backend.proxy_service.check_exit", return_value=("192.0.2.1", 8)):
            self.app.dispatch("checkProxy", {"id": self.key})
        data = self.app.dispatch("saveProxy", {"id": self.key, "name": "demo", "localDns": True})
        record = load(self.path)["proxies"][self.key]
        self.assertEqual(record["scheme"], "socks5h")
        self.assertEqual(proxy.dns_mode(record), "local")
        self.assertIsNone(record["exitIp"])
        self.assertEqual(unseal(record["secret"]), ["user", "pass"])
        self.assertNotIn("secret", data["data"]["proxies"][0])

    def test_reserved_account_blocks_dns_change(self):
        saved = self.app.dispatch("saveAccount", {"name": "A", "browser": "edge", "proxyId": self.key})
        with self.app.runtime.reserve(saved["data"]["accounts"][0]["id"]):
            reply = self.app.dispatch("saveProxy", {"name": "demo", "id": self.key, "localDns": True})
        self.assertFalse(reply["ok"])
        self.assertEqual(proxy.dns_mode(load(self.path)["proxies"][self.key]), "auto")

    def test_independent_muse_retry(self):
        with patch("backend.proxy_service.check_exit", return_value=("192.0.2.1", 8)):
            self.app.dispatch("checkProxy", {"id": self.key})
        with patch("backend.proxy_service.proxy_port", return_value=nullcontext(8765)), \
                patch("backend.proxy_service.check_https_port", side_effect=[SSLError(), None]) as probe:
            for ok in [False, True]:
                record = self.app.dispatch("checkMuse", {"id": self.key})["data"]["proxies"][0]
                self.assertEqual(record["museCheck"]["ok"], ok)
                self.assertEqual(record["exitIp"], "192.0.2.1")
                self.assertEqual(record["latencyMs"], 8)
                probe.assert_called_with(8765, "muse.ai")

    def test_stale_muse_result_discarded(self):
        def change(*_):
            self.app.dispatch("saveProxy", {"id": self.key, "name": "demo", "localDns": True})
        with patch("backend.proxy_service.proxy_port", return_value=nullcontext(8765)), \
                patch("backend.proxy_service.check_https_port", side_effect=change):
            result = self.app.dispatch("checkMuse", {"id": self.key})
        self.assertNotIn("museCheck", result["data"]["proxies"][0])
        self.assertIn("已变更", result["data"]["notice"])

class LocalHttpsTests(unittest.TestCase):
    def test_authenticated_proxy_failover_and_muse_tls(self):
        import shutil
        import ssl
        import subprocess
        from functools import partial
        from http.client import HTTPSConnection

        openssl = shutil.which("openssl") or r"C:\Program Files\Git\usr\bin\openssl.exe"
        if not Path(openssl).is_file():
            self.skipTest("OpenSSL required to generate a temporary local TLS certificate")
        names = []
        targets = []
        hosts = (*proxy.EXIT_HOSTS, "muse.ai")

        def record_sni(sock, name, context):
            names.append(name)

        class Handler(socketserver.StreamRequestHandler):
            def handle(self):
                self.request.settimeout(4)
                if self.rfile.read(3) != bytes([5, 1, 2]):
                    return
                self.wfile.write(bytes([5, 2]))
                if self.rfile.read(11) != b"\x01\x04user\x04pass":
                    return
                self.wfile.write(bytes([1, 0]))
                head = self.rfile.read(4)
                if head == bytes([5, 1, 0, 3]):
                    dest = self.rfile.read(self.rfile.read(1)[0]).decode()
                else:
                    assert head == bytes([5, 1, 0, 1])
                    dest = socket.inet_ntoa(self.rfile.read(4))
                targets.append((dest, int.from_bytes(self.rfile.read(2), "big")))
                if self.server.reject_domain and dest in ("muse.ai", "localhost"):
                    self.wfile.write(bytes([5, 8, 0, 1]) + bytes(6))
                    return
                self.wfile.write(bytes([5, 0, 0, 1]) + bytes(6))
                with server_tls.wrap_socket(self.request, server_side=True) as sock:
                    if dest in ("muse.ai", "192.0.2.42", "127.0.0.1"):
                        return
                    with sock.makefile("rb") as reader:
                        while reader.readline() not in (b"", b"\r\n"):
                            pass
                    if dest == hosts[0]:
                        sock.sendall(b"HTTP/1.1 503 Unavailable\r\nContent-Length: 0\r\n\r\n")
                    else:
                        sock.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 9\r\n\r\n192.0.2.1")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cert, key = root / "cert.pem", root / "key.pem"
            subprocess.run([openssl, "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                            "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost," + ",".join("DNS:" + h for h in hosts),
                            "-keyout", str(key), "-out", str(cert)], check=True, capture_output=True)
            server_tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            # The Muse probe closes immediately after TLS, without reading session tickets.
            server_tls.num_tickets = 0
            server_tls.load_cert_chain(cert, key)
            server_tls.set_servername_callback(record_sni)
            client_tls = ssl.create_default_context(cafile=str(cert))
            with socketserver.TCPServer(("127.0.0.1", 0), Handler) as server, \
                    patch.object(proxy, "HTTPSConnection", partial(HTTPSConnection, context=client_tls)):
                server.reject_domain = False
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    app = Workspace(root)
                    endpoint = f"socks5://user:pass@127.0.0.1:{server.server_address[1]}"
                    saved = app.dispatch("saveProxy", {"name": "local", "endpoint": endpoint})
                    params = {"id": saved["data"]["proxies"][0]["id"]}
                    checked = app.dispatch("checkProxy", params)["data"]
                    self.assertEqual(checked["proxies"][0]["exitIp"], "192.0.2.1", checked["notice"])
                    muse = app.dispatch("checkMuse", params)["data"]
                    self.assertTrue(muse["proxies"][0]["museCheck"]["ok"], muse["notice"])
                    self.assertEqual(targets, [(host, 443) for host in hosts])
                    self.assertEqual(names, list(hosts))
                    before = load(root)
                    server.reject_domain = True
                    with patch.object(proxy, "local_targets", return_value=["192.0.2.42"]) as resolve:
                        result = app.dispatch("diagnoseProxy", params)
                    resolve.assert_called_once_with("muse.ai", 443)
                    self.assertTrue(result["ok"], result)
                    self.assertEqual([r["state"] for r in result["data"]], ["ok"]*4 + ["warn", "ok", "ok", "warn"])
                    self.assertIn("503", result["data"][-1]["detail"])
                    self.assertIn("192.0.2.1", result["data"][-1]["detail"])
                    self.assertEqual(names[-3:], ["muse.ai", *proxy.EXIT_HOSTS])
                    self.assertEqual(targets[-4:-2], [("muse.ai", 443), ("192.0.2.42", 443)])
                    self.assertEqual(load(root), before)
                    # Exercise the OS resolver and the regular Muse connection path, not only diagnostics.
                    with patch("backend.proxy_service.MUSE_URL", "https://localhost/"):
                        verified = app.dispatch("checkMuse", params)["data"]
                    self.assertTrue(verified["proxies"][0]["museCheck"]["ok"], verified["notice"])
                    self.assertEqual(targets[-2:], [("localhost", 443), ("127.0.0.1", 443)])
                    self.assertEqual(names[-1], "localhost")
                finally:
                    server.shutdown()
                    thread.join()

class DeepDiagnosticTests(unittest.TestCase):
    def test_never_retry_auth_or_policy_errors_or_leak_remote_dns(self):
        for mode, reason in [("remote", "SOCKS_ADDRESS"), ("auto", "SOCKS_AUTH"),
                             ("auto", "SOCKS_METHOD"), ("auto", "SOCKS_DENIED"),
                             ("auto", "SOCKS_TARGET_TIMEOUT")]:
            with self.subTest(mode=mode, reason=reason), proxy.Relay(
                {"scheme": "socks5h", "dnsMode": mode, "secret": None}
            ) as relay, patch.object(relay, "_connect", side_effect=proxy.SocksFailure(reason)) as connect, \
                    patch.object(proxy, "local_targets") as lookup:
                with self.assertRaisesRegex(proxy.SocksFailure, reason):
                    relay.connect_upstream("example.invalid", 443)
                lookup.assert_not_called()
                connect.assert_called_once_with("example.invalid", 443)
        self.assertEqual(proxy.dns_mode({"scheme": "socks5h"}), "remote")

    def test_local_second_address(self):
        with proxy.Relay({"scheme": "socks5h", "dnsMode": "local", "secret": None}) as relay, \
                patch.object(proxy, "local_targets", return_value=["192.0.2.1", "192.0.2.2"]), \
                patch.object(relay, "_connect", side_effect=[proxy.SocksFailure("SOCKS_HOST"), "ok"]) as connect:
            self.assertEqual(relay.connect_upstream("example.invalid", 443), "ok")
            self.assertEqual(connect.call_args_list, [call("192.0.2.1", 443), call("192.0.2.2", 443)])

    def test_auth_rejected_and_not_disclosed(self):
        class Reject(socketserver.StreamRequestHandler):
            def handle(self):
                self.rfile.read(3)
                self.wfile.write(bytes([5, 2]))
                self.rfile.read(11)
                self.wfile.write(bytes([1, 1]))

        with socketserver.TCPServer(("127.0.0.1", 0), Reject) as server, tempfile.TemporaryDirectory() as tmp:
            server.timeout = 5
            thread = threading.Thread(target=server.handle_request, daemon=True)
            thread.start()
            app = Workspace(Path(tmp))
            endpoint = f"socks5://user:pass@127.0.0.1:{server.server_address[1]}"
            saved = app.dispatch("saveProxy", {"name": "test", "endpoint": endpoint})
            params = {"id": saved["data"]["proxies"][0]["id"]}
            with patch("backend.proxy_diagnostics.check_exit_port") as exits:
                reply = app.dispatch("diagnoseProxy", params)
                exits.assert_not_called()
            thread.join(5)
            self.assertNotIn("user", str(reply))
            self.assertNotIn("pass", str(reply))
            self.assertEqual([r["state"] for r in reply["data"]], ["ok"]*3 + ["fail"] + ["skip"]*4)
            self.assertIn("认证失败", reply["data"][3]["detail"])

    def test_managed_exit_independent_of_tls(self):
        from backend.proxy_diagnostics import diagnose
        with patch("backend.proxy_diagnostics.proxy_port", return_value=nullcontext(42)), \
                patch("backend.proxy_diagnostics.check_https_port", side_effect=SSLError()), \
                patch("backend.proxy_diagnostics.check_exit_port", return_value="192.0.2.1"):
            report = diagnose({"scheme": "clash"}, {})
        self.assertEqual([r["state"] for r in report], ["ok", "fail", "ok"])

    def test_proxy_hostname_failure_stops_before_tcp(self):
        from backend.proxy_diagnostics import diagnose
        with patch("socket.getaddrinfo", side_effect=socket.gaierror()), patch("socket.create_connection") as tcp:
            report = diagnose({"host": "bad.invalid", "port": 8080, "scheme": "http"}, {})
            tcp.assert_not_called()
        self.assertEqual([r["state"] for r in report], ["fail"] + ["skip"]*4)
