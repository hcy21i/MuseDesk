import base64
from contextlib import ExitStack, nullcontext
from datetime import datetime, timezone
import http.client
from io import BytesIO
import json
from shutil import which
import socket
import socketserver
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from zipfile import ZipFile

import psutil

from backend.account_views import AccountViews, DRAFT_IN_MUSE_JS, MAX_WARM_SESSIONS, TOP_BAR_HEIGHT, TOP_PANEL_HEIGHT
from backend.browser import running, runtime_path, serve_browser
from backend.proxy import relay_for, socks_tunnel, SocksFailure
from backend.quota_parser import QUOTA_PROBE_JS, parse_usage_text
from backend.backup import export_settings, read_settings
from backend.clash import SharedMihomo, detect_core, mihomo_port, read_configuration, read_nodes, route_config, selected_nodes
from backend.store import proxy_endpoint, read_json, seal, write_json
from backend.workspace import Workspace
from backend.windows_network import _physical_default_route, mihomo_network_config
from backend.window_theme import apply_native_dark_titlebar, resolve_dark_mode


class HttpProxyFixture(socketserver.StreamRequestHandler):
    def handle(self):
        self.server.request_line = self.rfile.readline()
        self.server.headers = []
        while (line := self.rfile.readline()) not in {b"\r\n", b""}:
            self.server.headers.append(line)
        self.wfile.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
        self.wfile.write(self.rfile.read(4))


class SocksProxyFixture(socketserver.StreamRequestHandler):
    def handle(self):
        version, length = self.rfile.read(2)
        assert version == 5 and self.rfile.read(length) == b"\x02"
        self.wfile.write(b"\x05\x02")
        version, length = self.rfile.read(2)
        username = self.rfile.read(length)
        password = self.rfile.read(self.rfile.read(1)[0])
        assert version == 1 and (username, password) == (b"alice", b"secret")
        self.wfile.write(b"\x01\x00")
        assert self.rfile.read(4) == b"\x05\x01\x00\x03"
        self.server.domain = self.rfile.read(self.rfile.read(1)[0])
        self.server.target_port = int.from_bytes(self.rfile.read(2), "big")
        self.wfile.write(b"\x05\x00\x00\x01\x7f\x00\x00\x01\x00\x50")
        self.wfile.write(self.rfile.read(4))


class RelayTests(unittest.TestCase):
    def tunnel(self, handler, scheme):
        with socketserver.TCPServer(("127.0.0.1", 0), handler) as upstream:
            thread = threading.Thread(target=upstream.handle_request, daemon=True)
            upstream.timeout = 3
            thread.start()
            endpoint, credentials = proxy_endpoint(f"{scheme}://alice:secret@127.0.0.1:{upstream.server_address[1]}")
            with relay_for({**endpoint, "secret": seal(credentials)}) as port:
                with socket.create_connection(("127.0.0.1", port), timeout=3) as conn:
                    conn.sendall(b"CONNECT example.invalid:443 HTTP/1.1\r\nHost: example.invalid:443\r\n\r\n")
                    with conn.makefile("rb") as reader:
                        self.assertEqual(reader.readline(), b"HTTP/1.1 200 Connection established\r\n")
                        self.assertEqual(reader.readline(), b"\r\n")
                        conn.sendall(b"ping")
                        self.assertEqual(reader.read(4), b"ping")
            thread.join(3)
            return upstream

    def test_http_basic_is_sent_upstream(self):
        fixture = self.tunnel(HttpProxyFixture, "http")
        self.assertEqual(fixture.request_line, b"CONNECT example.invalid:443 HTTP/1.1\r\n")
        self.assertIn(b"Proxy-Authorization: Basic " + base64.b64encode(b"alice:secret") + b"\r\n", fixture.headers)

    def test_socks_forwards_domain_to_upstream(self):
        fixture = self.tunnel(SocksProxyFixture, "socks5")
        self.assertEqual((fixture.domain, fixture.target_port), (b"example.invalid", 443))

    def test_socks_long_credentials_and_fragmented_reply(self):
        endpoint, credentials = proxy_endpoint("socks5://alice%40test:" + "x"*255 + "@127.0.0.1:443")
        self.assertEqual(endpoint["port"], 443)
        conn = Mock()
        conn.recv.side_effect = [b"\x05", b"\x02", b"\x01\x00", b"\x05\x00\x00\x03", b"\x03", b"abc\x01\xbb"]
        socks_tunnel(conn, "example.invalid", 443, *credentials)
        self.assertEqual(conn.sendall.call_args_list[1].args[0], b"\x01\x0aalice@test\xff" + b"x"*255)

    def test_socks_noauth_and_auth_method_mismatch(self):
        conn = Mock()
        conn.recv.side_effect = [b"\x05\x00", b"\x05\x00\x00\x04", bytes(18)]
        socks_tunnel(conn, "::1", 443, "", "")
        self.assertEqual(conn.sendall.call_args_list[0].args[0], b"\x05\x01\x00")
        self.assertEqual(conn.sendall.call_args_list[1].args[0], b"\x05\x01\x00\x04"+bytes(15)+b"\x01\x01\xbb")
        conn.recv.side_effect = [b"\x05\x00"]
        with self.assertRaisesRegex(SocksFailure, "SOCKS_METHOD"):
            socks_tunnel(conn, "example.invalid", 443, "alice", "secret")

    def test_socks_target_failure_and_early_close(self):
        conn = Mock()
        conn.recv.side_effect = [b"\x05\x00", b"\x05\x05\x00\x01"]
        with self.assertRaisesRegex(SocksFailure, "SOCKS_TARGET"):
            socks_tunnel(conn, "192.0.2.1", 443, "", "")
        conn.recv.side_effect = [b"\x05", b""]
        with self.assertRaisesRegex(SocksFailure, "SOCKS_PROTOCOL"):
            socks_tunnel(conn, "example.invalid", 443, "alice", "secret")

    def test_socks_auth_failure_reaches_workspace_without_credentials(self):
        class Refuse(socketserver.StreamRequestHandler):
            def handle(self):
                self.rfile.read(3)
                self.wfile.write(b"\x05\x02")
                self.rfile.read(14)
                self.wfile.write(b"\x01\x01")

        with socketserver.TCPServer(("127.0.0.1", 0), Refuse) as upstream, tempfile.TemporaryDirectory() as tmp:
            thread = threading.Thread(target=upstream.handle_request, daemon=True)
            thread.start()
            app = Workspace(Path(tmp))
            endpoint = f"socks5://alice:secret@127.0.0.1:{upstream.server_address[1]}"
            saved = app.dispatch("saveProxy", {"name": "test", "endpoint": endpoint})
            result = app.dispatch("checkProxy", {"id": saved["data"]["proxies"][0]["id"]})
            self.assertIn("SOCKS5 认证失败", result["data"]["notice"])
            self.assertNotIn("secret", str(result))
            thread.join(3)

    def test_unreachable_upstream_returns_502(self):
        with socket.socket() as reserved:
            reserved.bind(("127.0.0.1", 0))
            endpoint, _ = proxy_endpoint(f"127.0.0.1:{reserved.getsockname()[1]}")
            with relay_for({**endpoint, "secret": None}) as port:
                connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                try:
                    connection.request("CONNECT", "example.invalid:443")
                    self.assertEqual(connection.getresponse().status, 502)
                finally:
                    connection.close()


class SharedMihomoTests(unittest.TestCase):
    def test_named_routes_share_a_process_and_keep_open_tunnels_across_updates(self):
        core = detect_core()
        if not core:
            self.skipTest("Mihomo is not installed")

        class Upstream(socketserver.StreamRequestHandler):
            def handle(self):
                while self.rfile.readline() not in {b"\r\n", b""}:
                    pass
                self.wfile.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
                while self.rfile.read(1):
                    self.wfile.write(self.server.marker)

        def tunnel(port, stack):
            conn = stack.enter_context(socket.create_connection(("127.0.0.1", port), timeout=3))
            reader = stack.enter_context(conn.makefile("rb"))
            conn.sendall(b"CONNECT example.invalid:443 HTTP/1.1\r\nHost: example.invalid:443\r\n\r\n")
            self.assertIn(b" 200 ", reader.readline())
            while reader.readline() not in {b"\r\n", b""}:
                pass
            return conn, reader

        def expect(tunnel, marker):
            conn, reader = tunnel
            conn.sendall(b"?")
            self.assertEqual(reader.read(1), marker)

        with tempfile.TemporaryDirectory() as directory, ExitStack() as stack:
            profiles = []
            for marker in (b"A", b"B"):
                upstream = stack.enter_context(socketserver.ThreadingTCPServer(("127.0.0.1", 0), Upstream))
                upstream.marker = marker
                thread = threading.Thread(target=upstream.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
                thread.start()
                stack.callback(thread.join)
                stack.callback(upstream.shutdown)
                profile = Path(directory) / f"{marker.decode()}.yaml"
                profile.write_text(
                    "proxies:\n"
                    f"- {{name: Same, type: http, server: 127.0.0.1, port: {upstream.server_address[1]}}}\n",
                    encoding="utf-8",
                )
                profiles.append({"name": "Same", "source": str(profile)})
            pool = SharedMihomo()
            settings = {"core": core}
            first_port = stack.enter_context(pool.port(profiles[0], settings))
            kernel = next(iter(pool._cores.values())).process
            first = tunnel(first_port, stack)
            expect(first, b"A")
            invalid = Path(directory) / "invalid.yaml"
            invalid.write_text("proxies: [{name: Same, type: invalid, server: 127.0.0.1, port: 1}]", encoding="utf-8")
            with self.assertRaises(ValueError):
                with pool.port({"name": "Same", "source": str(invalid)}, settings):
                    self.fail("invalid node opened a port")
            expect(first, b"A")
            with ExitStack() as second_stack:
                second_port = second_stack.enter_context(pool.port(profiles[1], settings))
                self.assertNotEqual(first_port, second_port)
                self.assertIs(next(iter(pool._cores.values())).process, kernel)
                expect(tunnel(second_port, second_stack), b"B")
                expect(first, b"A")
                expect(tunnel(first_port, second_stack), b"A")
            expect(first, b"A")
            with socket.socket() as closed:
                closed.settimeout(1)
                self.assertNotEqual(closed.connect_ex(("127.0.0.1", second_port)), 0)
        self.assertIsNotNone(kernel.poll())


class AccountViewTests(unittest.TestCase):
    def test_recent_hidden_and_popup_sessions(self):
        views = AccountViews(None, None)
        views._layout = Mock()
        views._set_memory_target = Mock()
        views._invoke = lambda fn: fn()
        for index in range(6):
            core = SimpleNamespace(IsSuspended=False, TrySuspendAsync=Mock(return_value=SimpleNamespace(IsCompleted=False)),
                                   Resume=Mock())
            view = SimpleNamespace(Visible=False, CoreWebView2=core, Hide=Mock(), Show=Mock(), BringToFront=Mock())
            views.sessions[index] = {
                "view": view, "popups": [object()] if index == 0 else [],
                "hidden_at": 100 if index == 3 else 390, "last_shown": 390 + index,
            }
        views.active = 5

        with patch("backend.account_views.monotonic", return_value=400):
            views._suspend_idle()
            views._suspend_idle()
            for identifier, session in views.sessions.items():
                call_count = session["view"].CoreWebView2.TrySuspendAsync.call_count
                self.assertEqual(call_count, 1 if identifier in {1, 2, 3} else 0)
            selected = views.sessions[1]["view"]
            selected.CoreWebView2.IsSuspended = True
            views._suspend_idle()
            self.assertTrue(views.sessions[1]["suspended"])
            views.sleep_others()
            views.sessions[4]["view"].CoreWebView2.TrySuspendAsync.assert_called_once()
            views.sessions[0]["view"].CoreWebView2.TrySuspendAsync.assert_not_called()
            views._show(1)
            selected.CoreWebView2.Resume.assert_called_once()
            selected.Show.assert_called_once()
            self.assertFalse(views.sessions[1]["suspended"])
            views._set_memory_target.assert_any_call(views.sessions[5]["view"].CoreWebView2, low=True)
            views._set_memory_target.assert_called_with(selected.CoreWebView2, low=False)

    def test_toolbar_collapse_gives_muse_full_width_at_high_dpi(self):
        webview = SimpleNamespace(Dock=None, SetBounds=Mock())
        native = SimpleNamespace(webview=webview, ClientSize=SimpleNamespace(Width=1200, Height=800), DeviceDpi=144)
        views = AccountViews(SimpleNamespace(native=native), None)
        views.panel = SimpleNamespace(SetBounds=Mock(), Show=Mock(), Hide=Mock(), BringToFront=Mock())
        views.active = "acc1"
        views._invoke = lambda fn: fn()

        dock = SimpleNamespace(**{"Fill": "Fill", "None": "None"})
        fake_forms = SimpleNamespace(DockStyle=dock)
        fake_system = SimpleNamespace(Windows=SimpleNamespace(Forms=fake_forms))
        with patch.dict(sys.modules, {"System": fake_system, "System.Windows": fake_system.Windows, "System.Windows.Forms": fake_forms}):
            views.set_rail_collapsed(False)
            expanded = TOP_PANEL_HEIGHT * 3 // 2
            webview.SetBounds.assert_called_with(0, 0, 1200, expanded)
            views.panel.SetBounds.assert_called_with(0, expanded, 1200, 800 - expanded)

            views.set_rail_collapsed(True)
            collapsed = TOP_BAR_HEIGHT * 3 // 2
            webview.SetBounds.assert_called_with(0, 0, 1200, collapsed)
            views.panel.SetBounds.assert_called_with(0, collapsed, 1200, 800 - collapsed)

    def test_single_account_mode_releases_idle_view_but_keeps_unsent_work(self):
        views = AccountViews(None, None)
        views._invoke = lambda fn: fn()
        views.active = "current"
        for identifier, pending, result in [
            ("idle", False, "false"), ("draft", False, "true"), ("checking", True, None),
        ]:
            views.sessions[identifier] = {
                "view": SimpleNamespace(Visible=False, CoreWebView2=Mock(), Dispose=Mock()),
                "route": SimpleNamespace(__exit__=Mock()),
                "last_shown": 390, "hidden_at": 395, "popups": [],
                "unsent_work_check": SimpleNamespace(IsCompleted=not pending, Result=result),
            }
        idle = views.sessions["idle"]
        with (
            patch("backend.account_views.monotonic", return_value=400),
            patch("backend.account_views.Thread", side_effect=lambda target, args=(), daemon=True: SimpleNamespace(start=lambda: target(*args))),
        ):
            views.set_single_account_mode(True)
        self.assertEqual(set(views.sessions), {"draft", "checking"})
        idle["view"].Dispose.assert_called_once()
        idle["route"].__exit__.assert_called_once()

    def test_idle_eviction_and_close_others_dispose_background_sessions(self):
        views = AccountViews(None, None)
        views._layout = Mock()
        views._set_memory_target = Mock()
        views._invoke = lambda fn: fn()
        routes = {}
        for index in range(MAX_WARM_SESSIONS + 1):
            core = SimpleNamespace(IsSuspended=True, TrySuspendAsync=Mock(), Resume=Mock())
            view = SimpleNamespace(Visible=False, CoreWebView2=core, Hide=Mock(), Show=Mock(), BringToFront=Mock(), Dispose=Mock())
            routes[index] = SimpleNamespace(__exit__=Mock())
            views.sessions[index] = {
                "view": view, "popups": [], "route": routes[index], "suspended": True,
                "hidden_at": 390, "last_shown": 390 + index,
            }
        views.active = MAX_WARM_SESSIONS

        with (
            patch("backend.account_views.monotonic", return_value=400),
            patch("backend.account_views.Thread", side_effect=lambda target, args=(), daemon=True: SimpleNamespace(start=lambda: target(*args))),
        ):
            views._suspend_background()
        self.assertNotIn(0, views.sessions)
        routes[0].__exit__.assert_called_once()
        self.assertEqual(set(views.sessions), set(range(1, MAX_WARM_SESSIONS + 1)))

        views.close_others()
        self.assertEqual(set(views.sessions), {MAX_WARM_SESSIONS})
        for idx in range(1, MAX_WARM_SESSIONS):
            routes[idx].__exit__.assert_called_once()
        routes[MAX_WARM_SESSIONS].__exit__.assert_not_called()

    def test_quota_probe_protects_hidden_session_until_cleanup(self):
        views = AccountViews(None, None)
        views._invoke = lambda fn: fn()
        views._set_memory_target = Mock()
        core = SimpleNamespace(IsSuspended=True, TrySuspendAsync=Mock())
        core.Resume = lambda: setattr(core, "IsSuspended", False)
        route = SimpleNamespace(__exit__=Mock())
        view = SimpleNamespace(Visible=False, CoreWebView2=core, Dispose=Mock())
        session = {"view": view, "popups": [], "route": route,
                   "suspended": True, "hidden_at": 0, "last_shown": 0}
        views.sessions["acc"] = session

        def evaluate(_core, script):
            if script == QUOTA_PROBE_JS:
                views._suspend_idle()
                views.close_others()
                self.assertIs(views.sessions["acc"], session)
                core.TrySuspendAsync.assert_not_called()
                view.Dispose.assert_not_called()
                return {"status": "ok"}

        views._eval_js = evaluate
        with patch("backend.account_views.monotonic", return_value=400):
            self.assertEqual(views.inspect_quota({"id": "acc"}, None, None)["status"], "ok")
        self.assertNotIn("quota_probe", session)
        core.TrySuspendAsync.assert_called_once()
        views.close_others()
        route.__exit__.assert_called_once()

    def test_open_and_close_handle_eviction_before_ui_dispatch(self):
        with tempfile.TemporaryDirectory() as directory:
            views = AccountViews(None, Path(directory))
            views._show = Mock()
            view = SimpleNamespace(Dispose=Mock())
            route = SimpleNamespace(__exit__=Mock())

            def evict_then_invoke(fn):
                if views._invoke is evict_then_invoke:
                    views._invoke = lambda callback: callback()
                    views._dispose_view_only("acc").__exit__(None, None, None)
                fn()

            views.sessions["acc"] = {"view": view, "route": route, "popups": []}
            views._invoke = evict_then_invoke
            views.close("acc")
            view.Dispose.assert_called_once()
            route.__exit__.assert_called_once()

            views.sessions["acc"] = {"view": view, "route": route, "popups": []}
            views._invoke = evict_then_invoke

            def create(_profile, _port, _language, state, ready):
                state.update(success=True, view=object())
                ready.set()

            views._create = Mock(side_effect=create)
            views.open({"id": "acc"}, None, None)
            views._create.assert_called_once()
            views._show.assert_called_once_with("acc")
            self.assertIsNot(views.sessions["acc"]["view"], view)


class WorkspaceTests(unittest.TestCase):
    def test_auto_proxy_allocation_uses_fastest_unique_exit_and_persists_account_group(self):
        with tempfile.TemporaryDirectory() as directory:
            app = Workspace(Path(directory))
            for index, name in enumerate(("Assigned", "Duplicate", "Fast", "Slow"), 8000):
                self.assertTrue(app.dispatch("saveProxy", {"name": name, "endpoint": f"127.0.0.1:{index}"})["ok"])
            measurements = {
                "Assigned": ("203.0.113.1", 200), "Duplicate": ("::ffff:203.0.113.1", 10),
                "Fast": ("203.0.113.2", 100), "Slow": ("203.0.113.3", 270),
            }
            with patch("backend.proxy_service.check_exit", side_effect=lambda proxy, _: measurements[proxy["name"]]):
                measured = app.dispatch("checkAllProxies")["data"]
            ids = {proxy["name"]: proxy["id"] for proxy in measured["proxies"]}
            self.assertTrue(app.dispatch("saveAccount", {
                "name": "First", "browser": "edge", "proxyId": ids["Assigned"],
            })["ok"])
            first_auto = app.dispatch("saveAccount", {
                "name": "Second", "browser": "edge", "autoProxy": True, "group": "主力", "pinned": True,
            })["data"]["accounts"][-1]
            self.assertEqual(first_auto["proxyId"], ids["Fast"])
            self.assertEqual((first_auto["group"], first_auto["pinned"]), ("主力", True))
            second_auto = app.dispatch("saveAccount", {
                "name": "Third", "browser": "edge", "autoProxy": True,
            })["data"]["accounts"][-1]
            self.assertEqual(second_auto["proxyId"], ids["Slow"])
            self.assertFalse(app.dispatch("saveAccount", {"name": "Fourth", "browser": "edge", "autoProxy": True})["ok"])
            accounts = app.dispatch("snapshot")["data"]["accounts"]
            self.assertEqual(len(accounts), 3)

    def test_embedded_account_cannot_be_deleted_or_switched_to_another_browser(self):
        from types import SimpleNamespace

        with tempfile.TemporaryDirectory() as directory:
            app = Workspace(Path(directory))
            account = app.dispatch("saveAccount", {"name": "Example", "browser": "chrome"})["data"]["accounts"][0]
            identifier = account["id"]
            app._account_views = SimpleNamespace(active=identifier, sessions={identifier: {}})
            snapshot = app.dispatch("snapshot")["data"]
            self.assertEqual(snapshot["activeEmbedded"], identifier)
            self.assertTrue(snapshot["accounts"][0]["embedded"])
            self.assertFalse(app.dispatch("deleteAccount", {"id": identifier})["ok"])
            self.assertFalse(app.dispatch("saveAccount", {"id": identifier, "name": "Example", "browser": "edge"})["ok"])

    def test_delete_account_removes_local_profiles_and_releases_proxy(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            app = Workspace(root)
            proxy_id = app.dispatch("saveProxy", {"name": "P1", "endpoint": "127.0.0.1:8080"})["data"]["proxies"][0]["id"]
            account = app.dispatch("saveAccount", {
                "name": "Example", "browser": "edge", "proxyId": proxy_id,
            })["data"]["accounts"][0]
            identifier = account["id"]
            profile = root / "profiles" / identifier
            for engine in ("webview2", "chrome", "edge"):
                browser_profile = profile / engine
                browser_profile.mkdir(parents=True)
                (browser_profile / "marker.txt").write_text("profile", encoding="utf-8")
            backup = root / "profile-backups" / f"{identifier}-20261206-113000-000001"
            backup.mkdir(parents=True)
            (backup / "marker.txt").write_text("backup", encoding="utf-8")
            other_backup = root / "profile-backups" / "another-account-20261206-113000-000001"
            other_backup.mkdir()
            runtime_file = root / "runtime" / f"{identifier}.json"
            write_json(runtime_file, {"pid": 999999, "started": 1.0})

            reply = app.dispatch("deleteAccount", {"id": identifier})
            self.assertTrue(reply["ok"])
            self.assertEqual(reply["data"]["accounts"], [])
            self.assertIsNone(reply["data"]["proxies"][0]["assignedTo"])
            self.assertFalse(runtime_file.exists())
            self.assertFalse(profile.exists())
            self.assertFalse(backup.exists())
            self.assertTrue(other_backup.is_dir())
            missing = app.dispatch("deleteAccount", {"id": identifier})
            self.assertFalse(missing["ok"])
            self.assertIn("不存在", missing["error"])

    def test_delete_account_can_retry_after_profile_cleanup_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            app = Workspace(root)
            account = app.dispatch("saveAccount", {"name": "Example", "browser": "edge"})["data"]["accounts"][0]
            identifier = account["id"]
            profile = root / "profiles" / identifier
            profile.mkdir(parents=True)

            with patch("backend.workspace.rmtree", side_effect=PermissionError):
                reply = app.dispatch("deleteAccount", {"id": identifier})
            self.assertFalse(reply["ok"])
            self.assertIn("未能清理", reply["error"])
            self.assertIn(identifier, read_json(root / "workspace.json", {})["accounts"])

            self.assertTrue(app.dispatch("deleteAccount", {"id": identifier})["ok"])
            self.assertFalse(profile.exists())

    def test_delete_account_with_close_active_closes_embedded_and_external_windows(self):
        with tempfile.TemporaryDirectory() as directory:
            app = Workspace(Path(directory))
            embedded_acc = app.dispatch("saveAccount", {"name": "Embedded", "browser": "edge"})["data"]["accounts"][0]
            eid = embedded_acc["id"]
            sessions = {eid: {}}
            close_mock = Mock(side_effect=lambda aid: sessions.pop(aid, None))
            app._account_views = SimpleNamespace(active=eid, sessions=sessions, close=close_mock)
            self.assertFalse(app.dispatch("deleteAccount", {"id": eid})["ok"])
            res = app.dispatch("deleteAccount", {"id": eid, "closeActive": True})
            self.assertTrue(res["ok"])
            close_mock.assert_called_once_with(eid)
            self.assertEqual(res["data"]["accounts"], [])

            ext_acc = app.dispatch("saveAccount", {"name": "External", "browser": "chrome"})["data"]["accounts"][0]
            xid = ext_acc["id"]
            ext_checks = {"closed": False, "after_close": 0}

            def fake_running(*_):
                if not ext_checks["closed"]:
                    return 1234
                ext_checks["after_close"] += 1
                return 1234 if ext_checks["after_close"] == 1 else None

            def close_ext(_pid):
                ext_checks["closed"] = True

            with (
                patch("backend.workspace.running", side_effect=fake_running),
                patch("backend.workspace.window_handles", return_value=[101]),
                patch("backend.workspace.close_windows", side_effect=close_ext) as close_win_mock,
                patch("backend.workspace.sleep"),
            ):
                ext_res = app.dispatch("deleteAccount", {"id": xid, "closeActive": True})
            self.assertTrue(ext_res["ok"])
            close_win_mock.assert_called_once_with(1234)
            self.assertEqual(ext_res["data"]["accounts"], [])

            stuck_acc = app.dispatch("saveAccount", {"name": "Stuck", "browser": "chrome"})["data"]["accounts"][0]
            sid = stuck_acc["id"]
            with (
                patch("backend.workspace.running", return_value=5678),
                patch("backend.workspace.window_handles", return_value=[202]),
                patch("backend.workspace.close_windows") as close_stuck_mock,
                patch("backend.workspace.monotonic", side_effect=[0.0, 0.2, 3.1]),
                patch("backend.workspace.sleep"),
            ):
                stuck_res = app.dispatch("deleteAccount", {"id": sid, "closeActive": True})
            self.assertFalse(stuck_res["ok"])
            self.assertIn("完全关闭", stuck_res["error"])
            close_stuck_mock.assert_called_once_with(5678)
            self.assertEqual(len(app.dispatch("snapshot")["data"]["accounts"]), 1)

    def test_batch_cleanup_keeps_bound_proxies_and_reports_specific_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            app = Workspace(Path(directory))
            def add(name, port):
                return app.dispatch("saveProxy", {
                    "name": name, "endpoint": f"127.0.0.1:{port}",
                })["data"]["proxies"][-1]["id"]
            bound = add("Bound", 8080)
            unbound = add("Unbound", 8081)
            self.assertTrue(app.dispatch("saveAccount", {
                "name": "Muse", "browser": "chrome", "proxyId": bound,
            })["ok"])
            with patch("backend.proxy_service.check_exit", side_effect=TimeoutError):
                checked = app.dispatch("checkAllProxies")["data"]["proxies"]
            self.assertTrue(all("超时" in item["exitError"] for item in checked))
            result = app.dispatch("cleanProxies", {"mode": "failed"})["data"]["proxies"]
            self.assertEqual([item["id"] for item in result], [bound])
            self.assertNotEqual(bound, unbound)

    def test_tun_outbound_configuration_sets_interface_and_dns_only_when_active(self):
        with patch("backend.windows_network.outbound_network", return_value={"tun": False, "interface": ""}):
            self.assertEqual(mihomo_network_config(), {})
        with patch("backend.windows_network.outbound_network", return_value={"tun": True, "interface": "WLAN"}):
            config = mihomo_network_config()
            self.assertEqual(config["interface-name"], "WLAN")
            self.assertEqual(config["dns"]["enhanced-mode"], "redir-host")
        with patch("backend.windows_network.outbound_network", return_value={"tun": True, "interface": ""}):
            with self.assertRaisesRegex(ValueError, "物理默认路由"):
                mihomo_network_config()

    def test_tun_route_prefers_ipv4_and_combines_route_and_interface_metrics(self):
        def route(index, alias, family, metric, gateway="192.0.2.1"):
            return SimpleNamespace(InterfaceIndex=index, InterfaceAlias=alias, AddressFamily=family,
                                   RouteMetric=metric, NextHop=gateway)

        service = SimpleNamespace(ExecQuery=Mock(side_effect=[
            [SimpleNamespace(InterfaceIndex=index) for index in (1, 2, 3, 4)],
            [
                route(1, "First", socket.AF_INET, 1),
                route(2, "Second", socket.AF_INET, 10),
                route(3, "IPv6", socket.AF_INET6, 0, "fe80::1"),
                route(4, "No gateway", socket.AF_INET, 0, "0.0.0.0"),
                route(5, "Virtual", socket.AF_INET, 0),
            ],
            [SimpleNamespace(InterfaceIndex=1, AddressFamily=socket.AF_INET, InterfaceMetric=20)],
        ]))
        self.assertEqual(_physical_default_route(service), "Second")

    def test_clash_import_sync_preserves_binding_without_storing_credentials(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "nodes.yaml"
            data = Path(directory) / "data"
            path.write_text(
                "proxies:\n  - {name: Node A, type: http, server: example.invalid, port: 8080, password: private}\n",
                encoding="utf-8",
            )
            app = Workspace(data, choose_clash_file=lambda _: path)
            [node] = app.dispatch("importClash")["data"]["proxies"]
            self.assertEqual(node["scheme"], "clash")
            self.assertTrue(app.dispatch("saveAccount", {
                "name": "Muse", "browser": "edge", "proxyId": node["id"],
            })["ok"])
            self.assertNotIn("private", (data / "workspace.json").read_text("utf-8"))

            with patch("backend.proxy_service.check_exit", return_value=("203.0.113.1", 180)):
                result = app.dispatch("checkAllProxies")
                self.assertEqual(result["data"]["proxies"][0]["exitIp"], "203.0.113.1")
            synced = app.dispatch("syncClash")["data"]["proxies"][0]
            self.assertEqual((synced["id"], synced["assignedTo"]), (node["id"], "Muse"))
            self.assertEqual(synced["exitIp"], "203.0.113.1")
            self.assertEqual(synced["latencyMs"], 180)
            path.write_text("proxies: [{name: Node A, type: http, server: example.invalid, port: 8081}]\n",
                            encoding="utf-8")
            changed = app.dispatch("syncClash")["data"]["proxies"][0]
            self.assertEqual(changed["id"], node["id"])
            self.assertIsNone(changed["exitIp"])
            path.write_text("proxies: [{name: Node B, type: http, server: example.invalid, port: 8080}]\n",
                            encoding="utf-8")
            synced = app.dispatch("syncClash")["data"]["proxies"]
            old = next(record for record in synced if record["id"] == node["id"])
            self.assertTrue(old["unavailable"])
            self.assertEqual(old["assignedTo"], "Muse")

    def test_clash_provider_yaml_duplicates_and_group_dialer(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "provider.yaml").write_text(
                'proxies:\n- {name: Node, type: http, server: first.invalid, port: "443"}\n'
                '- {name: Node, type: http, server: second.invalid, port: 444}\n'
                '- {name: "剩余流量：100 GB", type: http, server: notice.invalid, port: 443}\n',
                encoding="utf-8",
            )
            source = root / "profile.yaml"
            source.write_text(
                'proxies: [{name: Outer, type: http, server: outer.invalid, port: 443, dialer-proxy: Dialer}]\n'
                'proxy-providers: {Local: {type: file, path: provider.yaml}}\n'
                'proxy-groups: [{name: Dialer, type: select, use: [Local]}]\n',
                encoding="utf-8",
            )
            nodes, groups, visible, stats = read_configuration(source, "outer")
            self.assertEqual(visible, ["Outer"])
            _, _, multi, _ = read_configuration(source, "outer | node", "node")
            self.assertEqual(multi, ["Outer"])
            self.assertEqual(stats, {"duplicates": 1, "skipped": 1, "missingProviders": 0})
            self.assertEqual(nodes["Node"]["port"], 443)
            config = route_config(nodes, groups, "Outer")
            self.assertEqual(len(config["proxy-groups"][0]["proxies"]), 2)
            self.assertEqual({node["server"] for node in config["proxies"]},
                             {"first.invalid", "second.invalid", "outer.invalid"})

    def test_ipv6_proxy_with_brackets_uses_its_explicit_port(self):
        fields, credentials = proxy_endpoint("[::1]:8080")
        self.assertEqual(fields, {"scheme": "http", "host": "::1", "port": 8080})
        self.assertEqual(credentials, ["", ""])
        with self.assertRaisesRegex(ValueError, "1–65535"):
            proxy_endpoint("[::1]:66000")

    def test_clash_selects_only_the_node_and_its_dialer(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "nodes.yaml"
            path.write_text(
                "proxies:\n"
                "- {name: First, type: http, server: example.invalid, port: 8080, dialer-proxy: Second}\n"
                "- {name: Second, type: http, server: example.invalid, port: 8080}\n"
                "- {name: Unused, type: http, server: example.invalid, port: 8080}\n"
                "- {name: Local, type: direct}\n",
                encoding="utf-8",
            )
            nodes = read_nodes(path)
            self.assertEqual([node["name"] for node in selected_nodes(nodes, "First")], ["First", "Second"])
            self.assertNotIn("Local", nodes)

    def test_encrypted_backup_restore_keeps_pre_restore_settings(self):
        with tempfile.TemporaryDirectory() as directory:
            data = Path(directory)
            backup = data / "export.musedesk"
            app = Workspace(data, choose_backup=lambda _: backup)
            fields = {"name": "Original account", "browser": "edge"}
            account = app.dispatch("saveAccount", fields)["data"]["accounts"][0]
            workspace_path = data / "workspace.json"
            legacy = read_json(workspace_path, {})
            legacy["accounts"][account["id"]]["cliKeyEnv"] = "MUSEDESK_META_OLD"
            write_json(workspace_path, legacy)
            self.assertNotIn("cliKeyEnv", app.dispatch("snapshot")["data"]["accounts"][0])
            self.assertTrue(app.dispatch("exportBackup")["ok"])
            self.assertNotIn(b"Original account", backup.read_bytes())
            export_settings(backup, legacy)
            app.dispatch("saveAccount", {**fields, "id": account["id"], "name": "Changed account"})
            with patch("backend.workspace.running", return_value=123):
                self.assertFalse(app.dispatch("restoreBackup")["ok"])
            restored = app.dispatch("restoreBackup")
            self.assertEqual(restored["data"]["accounts"][0]["name"], "Original account")
            self.assertNotIn("cliKeyEnv", read_json(workspace_path, {})["accounts"][account["id"]])
            [previous] = (data / "backups").glob("*.musedesk")
            self.assertEqual(read_settings(previous)["accounts"][account["id"]]["name"], "Changed account")

    def test_proxy_credentials_and_exclusive_binding_persist(self):
        with tempfile.TemporaryDirectory() as directory:
            data = Path(directory)
            app = Workspace(data)
            result = app.dispatch("saveProxy", {"name": "网络", "endpoint": "socks5://alice:private-secret@127.0.0.1:8080"})
            proxy = result["data"]["proxies"][0]
            self.assertNotIn("secret", proxy)
            self.assertNotIn("private-secret", (data / "workspace.json").read_text("utf-8"))
            fields = {"name": "账号", "browser": "chrome", "proxyId": proxy["id"]}
            self.assertTrue(app.dispatch("saveAccount", fields)["ok"])
            self.assertFalse(app.dispatch("saveAccount", {**fields, "name": "第二个账号"})["ok"])
            self.assertFalse(app.dispatch("deleteProxy", {"id": proxy["id"]})["ok"])
            self.assertEqual(Workspace(data).dispatch("snapshot")["data"]["proxies"][0]["assignedTo"], "账号")

    def test_review_persists_through_account_edits_and_can_be_cleared(self):
        with tempfile.TemporaryDirectory() as directory:
            app = Workspace(Path(directory))
            fields = {"name": "Muse", "browser": "edge"}
            account = app.dispatch("saveAccount", fields)["data"]["accounts"][0]
            review = {
                "id": account["id"], "quotaUsed": 0, "sessionState": "signedIn",
                "quotaReset": "2026-12-09T09:00:00+08:00", "reviewAt": "2026-12-08T09:00:00+08:00",
            }
            self.assertTrue(app.dispatch("saveAccountReview", review)["ok"])
            self.assertFalse(app.dispatch("saveAccountReview", {**review, "quotaUsed": 101})["ok"])
            self.assertFalse(app.dispatch("saveAccountReview", {**review, "reviewAt": "2026-12-08"})["ok"])
            saved = app.dispatch("saveAccount", {**fields, "id": account["id"], "note": "Updated"})
            recorded = saved["data"]["accounts"][0]["review"]
            self.assertEqual(recorded["quotaUsed"], 0)
            self.assertEqual(recorded["reviewAt"], "2026-12-08T01:00:00+00:00")
            cleared = app.dispatch("saveAccountReview", {"id": account["id"]})
            self.assertNotIn("review", cleared["data"]["accounts"][0])

    def test_proxy_checked_before_launch_and_skipped_for_existing_window(self):
        with tempfile.TemporaryDirectory() as directory:
            data = Path(directory)
            app = Workspace(data)
            proxy = app.dispatch("saveProxy", {"name": "Proxy", "endpoint": "127.0.0.1:7890"})["data"]["proxies"][0]
            account = app.dispatch("saveAccount", {
                "name": "Muse", "browser": "chrome", "proxyId": proxy["id"],
            })["data"]["accounts"][0]

            with patch("backend.workspace.browser_paths", return_value={"chrome": __file__}), \
                    patch("backend.workspace.proxy_port", side_effect=lambda *_: nullcontext(7890)), \
                    patch("backend.workspace.check_exit_port", return_value="192.0.2.1") as exit_check, \
                    patch("backend.workspace.check_https_port") as check, \
                    patch("backend.workspace.start_worker", return_value="launched") as launch:
                check.side_effect = OSError()
                self.assertFalse(app.dispatch("openAccount", {"id": account["id"]})["ok"])
                launch.assert_not_called()
                self.assertFalse(app.dispatch("snapshot")["data"]["proxies"][0]["museCheck"]["ok"])

                check.side_effect = None
                self.assertTrue(app.dispatch("openAccount", {"id": account["id"]})["ok"])
                self.assertTrue(app.dispatch("snapshot")["data"]["proxies"][0]["museCheck"]["ok"])
                self.assertEqual(check.call_args.args[1], "muse.ai")
                launch.assert_called_once_with(data, account["id"])

                check.reset_mock()
                exit_check.reset_mock()
                with patch("backend.workspace.running", return_value=123):
                    self.assertTrue(app.dispatch("openAccount", {"id": account["id"]})["ok"])
                check.assert_not_called()
                exit_check.assert_not_called()

    def test_launch_exit_guards_drift_collision_and_verification_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            app = Workspace(Path(directory))
            names = ("First", "Second")
            ids = []
            for name in names:
                self.assertTrue(app.dispatch("saveAccount", {"name": name, "browser": "chrome"})["ok"])
                ids.append(app.dispatch("snapshot")["data"]["accounts"][-1]["id"])

            def embedded_open(account, proxy, clash, verify_port):
                verify_port(None)

            app._account_views = SimpleNamespace(active=None, sessions={}, open=Mock(side_effect=embedded_open))
            with patch("backend.workspace.browser_paths", return_value={"chrome": __file__}), \
                    patch("backend.workspace.check_exit_port", return_value="192.0.2.1") as measure, \
                    patch("backend.workspace.start_worker", return_value="launched") as launch:
                self.assertTrue(app.dispatch("openEmbedded", {"id": ids[0]})["ok"])
                measure.assert_called_once_with(None)
                duplicate = app.dispatch("openAccount", {"id": ids[1], "acceptedExitIp": "192.0.2.1"})
                self.assertIn("First", duplicate["error"])
                launch.assert_not_called()

                measure.return_value = "192.0.2.2"
                drift = app.dispatch("openAccount", {"id": ids[0]})
                self.assertEqual(drift["exitChange"], "192.0.2.2")
                measure.return_value = "192.0.2.3"
                self.assertEqual(app.dispatch("openAccount", {"id": ids[0], "acceptedExitIp": "192.0.2.2"})["exitChange"],
                                 "192.0.2.3")
                launch.assert_not_called()
                self.assertTrue(app.dispatch("openAccount", {"id": ids[0], "acceptedExitIp": "192.0.2.3"})["ok"])
                self.assertEqual(app.dispatch("snapshot")["data"]["accounts"][0]["launchExitIp"], "192.0.2.3")
                launch.assert_called_once()
                measure.side_effect = OSError()
                self.assertFalse(app.dispatch("openAccount", {"id": ids[1]})["ok"])
                launch.assert_called_once()

    def test_reset_archives_only_the_closed_accounts_profiles(self):
        with tempfile.TemporaryDirectory() as directory:
            data = Path(directory)
            app = Workspace(data)
            account = app.dispatch("saveAccount", {"name": "Reset", "browser": "edge"})["data"]["accounts"][0]
            identifier = account["id"]
            profile = data / "profiles" / identifier / "webview2"
            profile.mkdir(parents=True)
            (profile / "data").write_bytes(b"old profile")
            other = data / "profiles" / "another-account"
            other.mkdir()
            app._account_views = SimpleNamespace(active=None, sessions={identifier: {}})
            self.assertFalse(app.dispatch("resetAccountProfile", {"id": identifier})["ok"])
            self.assertTrue(profile.is_dir())
            app._account_views.sessions.clear()
            self.assertTrue(app.dispatch("resetAccountProfile", {"id": identifier})["ok"])
            self.assertFalse(profile.exists())
            files = list((data / "profile-backups").glob(f"{identifier}-*/webview2/data"))
            self.assertEqual([path.read_bytes() for path in files], [b"old profile"])
            self.assertTrue(other.is_dir())
            self.assertEqual(app.dispatch("snapshot")["data"]["accounts"][0], account)

    def test_context_draft_exports_edited_markdown_after_file_choice(self):
        with tempfile.TemporaryDirectory() as directory:
            data = Path(directory)
            path = data / "context.md"
            chooser = Mock(side_effect=[None, path])
            app = Workspace(data, choose_context=chooser)
            views = SimpleNamespace(active="source", sessions={}, selected_text=Mock(return_value="原对话"))
            views.leave = lambda: setattr(views, "active", None)
            app._account_views = views
            draft = app.dispatch("prepareContext")["data"]
            self.assertEqual(draft["text"], "原对话")
            self.assertIsNone(draft["snapshot"]["activeEmbedded"])
            self.assertFalse(app.dispatch("exportContext", {"text": "   "})["ok"])
            self.assertIsNone(app.dispatch("exportContext", {"text": draft["text"]})["data"])
            self.assertFalse(path.exists())
            self.assertTrue(app.dispatch("exportContext", {"text": "# 交接\n\n- 下一步"})["ok"])
            self.assertEqual(path.read_text("utf-8"), "# 交接\n\n- 下一步\n")

    def test_multiple_clash_sources_coexist_sync_and_remove(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source_a = root / "home.yaml"
            source_b = root / "airport.yaml"
            source_a.write_text("proxies:\n- {name: US-01, type: http, server: a.invalid, port: 8081}\n", encoding="utf-8")
            source_b.write_text(
                "proxies:\n- {name: US-01, type: http, server: b.invalid, port: 8082}\n"
                "- {name: JP-01, type: http, server: jp.invalid, port: 8083}\n",
                encoding="utf-8",
            )
            chosen = [source_a]
            data = root / "data"
            app = Workspace(data, choose_clash_file=lambda _: chosen[0])
            self.assertTrue(app.dispatch("importClash")["ok"])
            chosen[0] = source_b
            snap = app.dispatch("importClash")["data"]
            self.assertEqual([item["label"] for item in snap["clash"]["sources"]], ["home", "airport"])
            self.assertEqual(len(snap["proxies"]), 3)
            proxy_a = next(item for item in snap["proxies"] if item["sourceLabel"] == "home")
            proxy_b = next(item for item in snap["proxies"] if item["sourceLabel"] == "airport" and item["name"] == "US-01")
            self.assertNotEqual(proxy_a["id"], proxy_b["id"])

            # Each Clash node resolves its own source YAML in mihomo_port
            fake_core = root / "mihomo.exe"
            fake_core.write_bytes(b"")
            seen_configs = []

            class FakeProc:
                pid = 1234

                def poll(self):
                    return 0

                def terminate(self):
                    pass

                def wait(self):
                    return 0

            def capture_popen(cmd, **_):
                seen_configs.append(Path(cmd[cmd.index("-f") + 1]).read_text("utf-8"))
                return FakeProc()

            with patch("backend.clash.mihomo_network_config", return_value={}), \
                    patch("backend.clash.subprocess.Popen", side_effect=capture_popen):
                with self.assertRaises(ValueError):
                    with mihomo_port(proxy_a, {"core": str(fake_core)}):
                        pass
                with self.assertRaises(ValueError):
                    with mihomo_port(proxy_b, {"core": str(fake_core)}):
                        pass
            self.assertIn("a.invalid", seen_configs[0])
            self.assertIn("b.invalid", seen_configs[1])

            # Bind account to proxy_a, sync only source_a, and check removeClashSource guards
            self.assertTrue(app.dispatch("saveAccount", {"name": "HomeAcc", "browser": "chrome", "proxyId": proxy_a["id"]})["ok"])
            source_a.write_text("proxies:\n- {name: US-01, type: http, server: a2.invalid, port: 8081}\n", encoding="utf-8")
            synced = app.dispatch("syncClash", {"source": str(source_a)})["data"]
            self.assertEqual(len(synced["proxies"]), 3)
            self.assertFalse(app.dispatch("removeClashSource", {"source": str(source_a)})["ok"])
            removed = app.dispatch("removeClashSource", {"source": str(source_b)})["data"]
            self.assertEqual([item["label"] for item in removed["clash"]["sources"]], ["home"])
            self.assertEqual([item["id"] for item in removed["proxies"]], [proxy_a["id"]])

    def test_legacy_single_source_migrates_on_load(self):
        with tempfile.TemporaryDirectory() as directory:
            data = Path(directory) / "data"
            yaml_path = Path(directory) / "legacy.yaml"
            yaml_path.write_text("proxies:\n- {name: Node 1, type: http, server: legacy.invalid, port: 8080}\n", encoding="utf-8")
            write_json(data / "workspace.json", {
                "accounts": {},
                "browsers": {},
                "clash": {"source": str(yaml_path), "filter": "Node", "exclude": "HK"},
                "proxies": {
                    "p1": {"id": "p1", "scheme": "clash", "name": "Node 1", "exitIp": "1.2.3.4", "checkedAt": "2026-12-06T00:00:00+00:00"},
                },
            })
            snap = Workspace(data).dispatch("snapshot")["data"]
            self.assertEqual(len(snap["clash"]["sources"]), 1)
            self.assertEqual(snap["clash"]["sources"][0]["filter"], "Node")
            self.assertEqual(snap["clash"]["sources"][0]["count"], 1)
            self.assertEqual(snap["proxies"][0]["exitIp"], "1.2.3.4")
            self.assertEqual(snap["proxies"][0]["sourceLabel"], "legacy.yaml")

    def test_clean_duplicate_exit_ips_keeps_bound_and_one_per_ip(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            yaml_path = root / "nodes.yaml"
            yaml_path.write_text(
                "proxies:\n"
                "- {name: C1, type: http, server: c1.invalid, port: 8081}\n"
                "- {name: C2, type: http, server: c2.invalid, port: 8082}\n"
                "- {name: C3, type: http, server: c3.invalid, port: 8083}\n"
                "- {name: C4, type: http, server: c4.invalid, port: 8084}\n",
                encoding="utf-8",
            )
            data = root / "data"
            app = Workspace(data, choose_clash_file=lambda _: yaml_path)
            app.dispatch("saveProxy", {"name": "M1", "endpoint": "127.0.0.1:7890"})
            snap = app.dispatch("importClash")["data"]
            by_name = {item["name"]: item["id"] for item in snap["proxies"]}
            self.assertTrue(app.dispatch("saveAccount", {"name": "BoundAcc", "browser": "edge", "proxyId": by_name["C3"]})["ok"])

            ips = {"M1": "198.51.100.1", "C1": "198.51.100.1", "C2": "198.51.100.2", "C3": "198.51.100.2"}

            def fake_exit(proxy, _):
                if proxy["name"] == "C4":
                    raise TimeoutError
                return ips[proxy["name"]], 380 if proxy["name"] in {"M1", "C3"} else 180

            with patch("backend.proxy_service.check_exit", side_effect=fake_exit):
                app.dispatch("checkAllProxies")
            cleaned = app.dispatch("cleanProxies", {"mode": "duplicate"})["data"]
            kept = {item["name"] for item in cleaned["proxies"]}
            self.assertEqual(kept, {"C1", "C3", "C4"})
            stored = read_json(data / "workspace.json", {})
            hidden = next(iter(stored["clash"]["hiddenBySource"].values()))
            self.assertEqual(set(hidden), {by_name["C2"]})

    def test_account_language_persists_validates_and_guards_active(self):
        from types import SimpleNamespace

        with tempfile.TemporaryDirectory() as directory:
            data = Path(directory)
            app = Workspace(data)
            saved = app.dispatch("saveAccount", {"name": "USAcc", "browser": "chrome", "language": "en-US"})
            self.assertTrue(saved["ok"])
            acc = saved["data"]["accounts"][0]
            self.assertEqual(acc["language"], "en-US")
            self.assertFalse(app.dispatch("saveAccount", {"id": acc["id"], "name": "USAcc", "browser": "chrome", "language": "fr-FR"})["ok"])

            app._account_views = SimpleNamespace(active=acc["id"], sessions={acc["id"]: {}})
            self.assertFalse(app.dispatch("saveAccount", {"id": acc["id"], "name": "USAcc", "browser": "chrome", "language": "ja-JP"})["ok"])
            app._account_views = None

            with patch("backend.browser.browser_paths", return_value={"chrome": r"C:\chrome.exe"}), \
                    patch("backend.browser.subprocess.Popen") as popen, \
                    patch("backend.browser.psutil.Process", return_value=SimpleNamespace(create_time=lambda: 1.0)), \
                    patch("backend.browser.write_json"):
                popen.return_value.__enter__.return_value = SimpleNamespace(pid=42, wait=lambda: 0)
                serve_browser(data, acc["id"])
            self.assertIn("--lang=en-US", popen.call_args.args[0])

            cleared = app.dispatch("saveAccount", {"id": acc["id"], "name": "USAcc", "browser": "chrome", "language": ""})
            self.assertNotIn("language", cleared["data"]["accounts"][0])

    def test_ui_preferences_persist_validate_and_sync_rail(self):
        with tempfile.TemporaryDirectory() as directory:
            data = Path(directory)
            app = Workspace(data)
            account = app.dispatch("saveAccount", {"name": "UIAcc", "browser": "edge"})["data"]["accounts"][0]
            acc_id = account["id"]

            initial = app.dispatch("snapshot")["data"]
            self.assertEqual(initial["ui"], {"theme": "system", "railCollapsed": True, "accountView": "grid", "performanceMode": "balanced", "singleAccountMode": False, "autoQuota": True, "autoUpdate": True})
            self.assertFalse(initial["accounts"][0]["suspended"])

            self.assertFalse(app.dispatch("saveUi", {"theme": "sepia"})["ok"])
            self.assertFalse(app.dispatch("saveUi", {"accountView": "kanban"})["ok"])
            self.assertFalse(app.dispatch("saveUi", {"singleAccountMode": "true"})["ok"])

            mock_views = SimpleNamespace(
                active=acc_id,
                rail_collapsed=True,
                sessions={acc_id: {"suspended": True}},
                set_rail_collapsed=Mock(side_effect=lambda collapsed: setattr(mock_views, "rail_collapsed", collapsed)),
                set_theme=Mock(),
                set_single_account_mode=Mock(),
            )
            app._account_views = mock_views
            updated = app.dispatch("saveUi", {"theme": "dark", "railCollapsed": False, "accountView": "list", "singleAccountMode": True, "autoQuota": False, "autoUpdate": False})
            self.assertTrue(updated["ok"])
            mock_views.set_rail_collapsed.assert_called_once_with(False)
            mock_views.set_theme.assert_called_once_with("dark")
            mock_views.set_single_account_mode.assert_called_once_with(True)
            self.assertEqual(updated["data"]["ui"], {"theme": "dark", "railCollapsed": False, "accountView": "list", "performanceMode": "eco", "singleAccountMode": True, "autoQuota": False, "autoUpdate": False})
            self.assertTrue(updated["data"]["accounts"][0]["suspended"])

            reloaded = Workspace(data)
            snap = reloaded.dispatch("snapshot")["data"]
            self.assertEqual(snap["ui"], {"theme": "dark", "railCollapsed": False, "accountView": "list", "performanceMode": "eco", "singleAccountMode": True, "autoQuota": False, "autoUpdate": False})
            reloaded.dispatch("saveUi", {"railCollapsed": True})
            self.assertTrue(Workspace(data).dispatch("snapshot")["data"]["ui"]["railCollapsed"])

            # Compatible with SimpleNamespace doubles lacking rail_collapsed / set_rail_collapsed / set_theme.
            reloaded._account_views = SimpleNamespace(active=None, sessions={})
            self.assertTrue(reloaded.dispatch("saveUi", {"theme": "light", "railCollapsed": False})["ok"])

    def test_window_theme_resolution_and_native_titlebar_fallback(self):
        self.assertTrue(resolve_dark_mode("dark"))
        self.assertFalse(resolve_dark_mode("light"))
        with patch("backend.window_theme.system_prefers_dark", return_value=True) as pref_mock:
            self.assertTrue(resolve_dark_mode("system"))
            pref_mock.assert_called_once()
        with patch("backend.window_theme.system_prefers_dark", return_value=False):
            self.assertFalse(resolve_dark_mode("system"))

        self.assertFalse(apply_native_dark_titlebar(0, True))
        dwm_mock = Mock()
        dwm_mock.DwmSetWindowAttribute.side_effect = [1, 0]
        user32_mock = Mock()
        user32_mock.GetForegroundWindow.return_value = 12345
        fake_windll = SimpleNamespace(dwmapi=dwm_mock, user32=user32_mock)
        with (
            patch("backend.window_theme.windll", fake_windll),
            patch("backend.window_theme.sys.getwindowsversion", return_value=SimpleNamespace(build=19045)),
        ):
            self.assertTrue(apply_native_dark_titlebar(12345, True))
        self.assertEqual([call.args[1] for call in dwm_mock.DwmSetWindowAttribute.call_args_list], [20, 19])
        user32_mock.SetWindowPos.assert_called_once()
        self.assertEqual(user32_mock.SendMessageW.call_count, 2)

        dwm_win11 = Mock()
        dwm_win11.DwmSetWindowAttribute.return_value = 0
        user32_win11 = Mock()
        user32_win11.GetForegroundWindow.return_value = 12345
        fake_win11 = SimpleNamespace(dwmapi=dwm_win11, user32=user32_win11)
        with (
            patch("backend.window_theme.windll", fake_win11),
            patch("backend.window_theme.sys.getwindowsversion", return_value=SimpleNamespace(build=26100)),
        ):
            self.assertTrue(apply_native_dark_titlebar(12345, True))
        self.assertEqual([call.args[1] for call in dwm_win11.DwmSetWindowAttribute.call_args_list], [20, 35, 34, 36])
        user32_win11.SetWindowPos.assert_called_once()

    def test_desktop_and_web_icons_exist_and_decode(self):
        from PIL import Image

        root = Path(__file__).resolve().parents[1]
        for relative in (
            "assets/musedesk.svg",
            "assets/musedesk.png",
            "assets/musedesk.ico",
            "frontend/public/favicon.svg",
        ):
            self.assertTrue((root / relative).is_file(), f"Missing generated icon asset: {relative}")
        with Image.open(root / "assets" / "musedesk.png") as png:
            self.assertEqual((png.size, png.mode), ((256, 256), "RGBA"))
        with Image.open(root / "assets" / "musedesk.ico") as ico:
            self.assertGreater(len(ico.ico.sizes()), 1)
            ico.load()

    def test_quota_refresh_single_batch_cancel_and_preserves_review(self):
        with tempfile.TemporaryDirectory() as directory:
            app = Workspace(Path(directory))
            names = ("A1", "A2", "A3", "A4")
            ids = [
                app.dispatch("saveAccount", {"name": name, "browser": "edge"})["data"]["accounts"][-1]["id"]
                for name in names
            ]
            # Seed an existing review reminder and prior launch IP for A4.
            reminder_iso = "2026-12-20T08:00:00+00:00"
            self.assertTrue(app.dispatch("saveAccountReview", {
                "id": ids[0], "sessionState": "signedIn", "quotaUsed": 10, "reviewAt": reminder_iso,
            })["ok"])
            data_file = Path(directory) / "workspace.json"
            stored = read_json(data_file, {})
            stored["accounts"][ids[3]]["launchExitIp"] = "198.51.100.1"
            write_json(data_file, stored)

            def inspect_ok(*_args, **_kwargs):
                return {
                    "status": "ok",
                    "text": "Free plan\n25% used\nWeekly limit resets on Dec 13\nAdditional tokens\n0% used (1B tokens left)\nNever expires",
                }

            app._account_views = SimpleNamespace(active=None, sessions={}, inspect_quota=inspect_ok)
            single = app.dispatch("refreshQuota", {"id": ids[0]})
            self.assertTrue(single["ok"])
            self.assertIn("25%", single["data"]["notice"])
            self.assertIn("1B tokens left", single["data"]["notice"])
            rev0 = single["data"]["accounts"][0]["review"]
            self.assertEqual(rev0["sessionState"], "signedIn")
            self.assertEqual(rev0["quotaUsed"], 25)
            self.assertEqual(rev0["planName"], "Free plan")
            self.assertEqual(rev0["extraTokens"], "0% used (1B tokens left)")
            self.assertEqual(rev0["extraUsed"], 0)
            self.assertEqual(rev0["extraRemaining"], "1B tokens left")
            self.assertTrue(rev0["extraNeverExpires"])
            self.assertEqual(rev0["reviewAt"], reminder_iso)

            # Manual edit retains planName and structured extra quota fields.
            edited = app.dispatch("saveAccountReview", {
                "id": ids[0], "sessionState": "signedIn", "quotaUsed": 50, "reviewAt": reminder_iso,
            })
            self.assertTrue(edited["ok"])
            rev0_edited = edited["data"]["accounts"][0]["review"]
            self.assertEqual(rev0_edited["planName"], "Free plan")
            self.assertEqual(rev0_edited["extraTokens"], "0% used (1B tokens left)")
            self.assertEqual(rev0_edited["extraUsed"], 0)
            self.assertEqual(rev0_edited["extraRemaining"], "1B tokens left")
            self.assertTrue(rev0_edited["extraNeverExpires"])

            # Batch run covering ok, needsLogin, noUsage on muse.ai, and ExitChanged on A4.
            exit_ips = iter(["198.51.100.10", "198.51.100.11", "198.51.100.12", "198.51.100.99"])

            def inspect_batch(account, _proxy, _clash, verify_port=None, cancel_event=None):
                verify_port(0)
                if account["id"] == ids[0]:
                    return {"status": "ok", "text": "Pro plan\n40% used\nWeekly limit resets on Dec 13"}
                if account["id"] == ids[1]:
                    return {"status": "needsLogin", "url": "https://auth.muse.ai/aymh/"}
                return {"status": "noUsage", "url": "https://muse.ai/"}

            app._account_views = SimpleNamespace(active=None, sessions={}, inspect_quota=inspect_batch)
            with patch("backend.workspace.check_exit_port", side_effect=lambda _port: next(exit_ips)), \
                    patch.object(threading.Event, "wait", return_value=False):
                batch = app.dispatch("refreshAllQuotas")
            self.assertTrue(batch["ok"])
            accounts_by_id = {acc["id"]: acc for acc in batch["data"]["accounts"]}
            self.assertEqual(accounts_by_id[ids[0]]["review"]["quotaUsed"], 40)
            self.assertEqual(accounts_by_id[ids[0]]["review"]["planName"], "Pro plan")
            self.assertEqual(accounts_by_id[ids[1]]["review"]["sessionState"], "needsLogin")
            self.assertNotIn("review", accounts_by_id[ids[2]])
            self.assertEqual(accounts_by_id[ids[2]]["syncError"], "未定位到用量面板")
            self.assertNotIn("review", accounts_by_id[ids[3]])
            self.assertIsNone(app.quota_progress)

            # Single refresh on A4 surfaces exitChange when exit IP drifted.
            with patch("backend.workspace.check_exit_port", return_value="198.51.100.99"):
                drift_reply = app.dispatch("refreshQuota", {"id": ids[3]})
            self.assertFalse(drift_reply["ok"])
            self.assertEqual(drift_reply["exitChange"], "198.51.100.99")

            # Cancellation stops batch after first account completes.
            seen = []

            def inspect_then_cancel(account, *_args, **_kwargs):
                seen.append(account["id"])
                app.dispatch("cancelQuotaRefresh")
                return {"status": "ok", "text": "Free plan\n60% used"}

            app._account_views = SimpleNamespace(active=None, sessions={}, inspect_quota=inspect_then_cancel)
            cancelled_reply = app.dispatch("refreshAllQuotas")
            self.assertTrue(cancelled_reply["ok"])
            self.assertEqual(seen, [ids[0]])
            self.assertIn("已停止", cancelled_reply["data"]["notice"])
            self.assertEqual(cancelled_reply["data"]["accounts"][0]["review"]["quotaUsed"], 60)
            self.assertIsNone(app.quota_progress)

    def test_shared_exit_ip_mode_close_other_embedded_and_stale_runtime_cleanup(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            app = Workspace(root)
            p1 = app.dispatch("saveProxy", {"name": "N1", "endpoint": "127.0.0.1:8001"})["data"]["proxies"][-1]["id"]
            p2 = app.dispatch("saveProxy", {"name": "N2", "endpoint": "127.0.0.1:8002"})["data"]["proxies"][-1]["id"]
            measurements = {"N1": ("198.51.100.5", 100), "N2": ("198.51.100.5", 180)}
            with patch("backend.proxy_service.check_exit", side_effect=lambda proxy, _: measurements[proxy["name"]]):
                app.dispatch("checkAllProxies")

            self.assertFalse(app.dispatch("snapshot")["data"]["allowSharedExit"])
            a1 = app.dispatch("saveAccount", {"name": "A1", "browser": "edge", "proxyId": p1})["data"]["accounts"][-1]
            self.assertFalse(app.dispatch("saveAccount", {"name": "A2", "browser": "edge", "proxyId": p1})["ok"])
            auto_denied = app.dispatch("saveAccount", {"name": "A2", "browser": "edge", "autoProxy": True})
            self.assertFalse(auto_denied["ok"])
            self.assertIn("允许共用出口 IP", auto_denied["error"])

            a2_payload = {"name": "A2", "browser": "edge", "proxyId": p2}
            denied = app.dispatch("saveAccount", a2_payload)
            self.assertFalse(denied["ok"])
            self.assertIn("允许共用出口 IP", denied["error"])

            toggled = app.dispatch("saveUi", {"allowSharedExit": True})
            self.assertTrue(toggled["ok"])
            self.assertTrue(toggled["data"]["allowSharedExit"])
            self.assertTrue(app.dispatch("saveAccount", a2_payload)["ok"])
            a3 = app.dispatch("saveAccount", {"name": "A3", "browser": "edge", "proxyId": p1})["data"]["accounts"][-1]
            a4 = app.dispatch("saveAccount", {"name": "A4", "browser": "edge", "autoProxy": True})["data"]["accounts"][-1]
            self.assertEqual(a4["proxyId"], p2)
            snap_proxies = {p["id"]: p for p in app.dispatch("snapshot")["data"]["proxies"]}
            self.assertEqual(snap_proxies[p1]["assignedCount"], 2)
            self.assertIn("等 2 个", snap_proxies[p1]["assignedTo"])
            self.assertEqual(snap_proxies[p2]["assignedCount"], 2)

            raw_ws = read_json(root / "workspace.json", {})
            with patch("backend.workspace.check_exit_port", return_value="198.51.100.5"):
                app._check_launch_exit(raw_ws, a3, None, None)

            close_others_mock = Mock()
            app._account_views = SimpleNamespace(active=a1["id"], sessions={}, close_others=close_others_mock)
            closed_reply = app.dispatch("closeOtherEmbedded")
            self.assertTrue(closed_reply["ok"])
            close_others_mock.assert_called_once()

            stale = runtime_path(root, a1["id"])
            write_json(stale, {"pid": 99999999, "started": 1.0})
            self.assertTrue(stale.exists())
            self.assertIsNone(running(root, a1["id"]))
            self.assertFalse(stale.exists())

    def test_snapshot_clears_inaccessible_stale_browser_pid(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            app = Workspace(root)
            account = app.dispatch("saveAccount", {"name": "Test", "browser": "edge"})["data"]["accounts"][0]
            stale = runtime_path(root, account["id"])
            write_json(stale, {"pid": 1234, "started": 1.0})
            process = Mock()
            process.create_time.side_effect = psutil.AccessDenied(1234)
            with patch("backend.browser.psutil.Process", return_value=process):
                snapshot = app.dispatch("snapshot")
            self.assertTrue(snapshot["ok"])
            self.assertFalse(snapshot["data"]["accounts"][0]["running"])
            self.assertFalse(stale.exists())


class QuotaParserTests(unittest.TestCase):
    @unittest.skipUnless(which("node"), "Node.js is required to test the embedded quota probe")
    def test_probe_ignores_chat_text_and_selects_usage_tab(self):
        script = r"""
const assert = require('node:assert/strict');
const vm = require('node:vm');
const visible = () => ({left: 0, top: 0, width: 200, height: 60});
let clicks = 0;
const tab = {
  innerText: 'Usage', tagName: 'BUTTON', getAttribute: (name) => name === 'aria-label' ? 'Usage' : null,
  closest: () => null, getBoundingClientRect: visible, dispatchEvent() {},
  click() { clicks++; },
};
function run({dialogText, bodyText = '', path = '/chat', page = null} = {}) {
  const dialog = dialogText && {
    innerText: dialogText, getAttribute: () => null, querySelector: () => null,
    querySelectorAll: () => [tab], getBoundingClientRect: visible,
  };
  const document = {
    body: {innerText: bodyText}, readyState: 'complete',
    querySelector: (selector) => selector.startsWith('main') ? page : null,
    querySelectorAll: (selector) => dialog && selector.includes('aria-modal') ? [dialog] : [],
  };
  return vm.runInNewContext(probe, {
    document, window: {__mdProbe: {started: Date.now(), lastClick: 0, dialogOpenedAt: 1}},
    location: {hostname: 'muse.ai', pathname: path, href: 'https://muse.ai' + path},
    getComputedStyle: () => ({display: 'block', visibility: 'visible', opacity: '1'}),
    PointerEvent: class {}, MouseEvent: class {},
  });
}
const quota = 'Free plan\n75% used\nWeekly limit resets on Dec 13';
assert.equal(run({bodyText: quota}).status, 'pending');
assert.equal(run({bodyText: quota}).stage, 'settings');
assert.equal(run({dialogText: '账户设置\n用量与限额\n每周用量 45％'}).status, 'ok');
assert.equal(run({dialogText: '设置\n使用量'}).stage, 'panel');
assert.equal(run({dialogText: '设置\n通用\n浏览器'}).stage, 'missingTab');
assert.equal(run({path: '/zh-CN/settings/usage', page: {innerText: quota}}).status, 'ok');
assert.equal(run({dialogText: 'Share conversation\n' + quota}).status, 'pending');
clicks = 0;
assert.equal(run({dialogText: 'Settings\nGeneral\nUsage'}).status, 'pending');
assert.equal(clicks, 1);
assert.equal(run({dialogText: 'Settings\nUsage\n' + quota}).status, 'ok');
assert.equal(run({path: '/settings/usage', page: {innerText: quota}}).status, 'ok');
"""
        result = subprocess.run(
            ["node", "-"], input=f"const probe = {json.dumps(QUOTA_PROBE_JS)};\n{script}",
            encoding="utf-8", capture_output=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_parses_screenshot_layout_and_preserves_weekly_over_extra(self):
        anchor = datetime(2026, 12, 6, 16, 45, tzinfo=timezone.utc)
        sample = (
            "Usage\n"
            "Free plan\n"
            "0% used\n"
            "Weekly limit resets on Dec 13\n"
            "Additional tokens\n"
            "0% used (1B tokens left)\n"
            "Never expires\n"
            "Upgrade"
        )
        parsed = parse_usage_text(sample, now=anchor)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["quotaUsed"], 0)
        self.assertEqual(parsed["planName"], "Free plan")
        self.assertEqual(parsed["extraTokens"], "0% used (1B tokens left)")
        self.assertEqual(parsed["extraUsed"], 0)
        self.assertEqual(parsed["extraRemaining"], "1B tokens left")
        self.assertTrue(parsed["extraNeverExpires"])
        reset_local = datetime.fromisoformat(parsed["quotaReset"]).astimezone()
        self.assertEqual((reset_local.year, reset_local.month, reset_local.day), (2026, 12, 13))

    def test_high_weekly_usage_with_zero_extra_tokens_and_year_rollover(self):
        anchor = datetime(2026, 12, 28, 12, 0, tzinfo=timezone.utc)
        sample = (
            "Pro plan\n"
            "Weekly limit resets on Jan 4 at 9:30 AM\n"
            "68% used\n"
            "Additional tokens\n"
            "Never expires\n"
            "0% used (1B tokens left)"
        )
        parsed = parse_usage_text(sample, now=anchor)
        self.assertEqual(parsed["quotaUsed"], 68)
        self.assertEqual(parsed["planName"], "Pro plan")
        reset_local = datetime.fromisoformat(parsed["quotaReset"]).astimezone()
        self.assertEqual((reset_local.year, reset_local.month, reset_local.day, reset_local.hour, reset_local.minute),
                         (2027, 1, 4, 9, 30))

    def test_chinese_and_remaining_formats_and_non_usage(self):
        anchor = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
        zh = parse_usage_text("免费版\n已用 45%\n12月13日 重置", now=anchor)
        self.assertEqual(zh["quotaUsed"], 45)
        self.assertEqual(zh["planName"], "免费版")
        reset_local = datetime.fromisoformat(zh["quotaReset"]).astimezone()
        self.assertEqual((reset_local.month, reset_local.day), (12, 13))

        left = parse_usage_text("Free plan\n30% left\nWeekly limit resets on Dec 13", now=anchor)
        self.assertEqual(left["quotaUsed"], 70)

        zh_muse = parse_usage_text(
            "免费套餐\n每周用量\n已使用 25%\n12月13日 23:59 重置\n额外代币\n已使用 0% (剩余 1B 代币)",
            now=anchor,
        )
        self.assertEqual(zh_muse["quotaUsed"], 25)
        self.assertEqual(zh_muse["planName"], "免费套餐")
        self.assertEqual(zh_muse["extraTokens"], "已使用 0% (剩余 1B 代币)")

        power = parse_usage_text("Power plan\n65%\nWeekly limit resets on Jan 4", now=anchor)
        self.assertEqual((power["planName"], power["quotaUsed"]), ("Power plan", 65))

        maximum = parse_usage_text("Maximum plan\n80% used\nResets on Dec 20", now=anchor)
        self.assertEqual((maximum["planName"], maximum["quotaUsed"]), ("Maximum plan", 80))

        self.assertIsNone(parse_usage_text("New chat\nSettings\nSend a message", now=anchor))

    def test_parses_live_chinese_muse_dialog_copy_and_nbsp_isolation(self):
        anchor = datetime(2026, 12, 7, 15, 0, tzinfo=timezone.utc)
        live_copy = (
            "设置\n通用\n浏览器\n连接器\n钱包\n安全存储\n权限\n消息渠道\n设备\n数据控制\n"
            "帮助与支持\n法律信息\n退出\n通用\nMeta 账户\n密码、安全、个人详情\n"
            "使用情况\n免费版\n周限额重置时间：12月14日\n已使用 0%\n"
            "额外的使用额度\n从不过期\n已使用 0%（剩余 10\u00a0亿个词元）\n升级\n"
            "语言\n外观\n模式\n主题颜色"
        )
        parsed = parse_usage_text(live_copy, now=anchor)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["quotaUsed"], 0)
        self.assertEqual(parsed["planName"], "免费版")
        expected_reset = (
            datetime(2026, 12, 14, 0, 0, tzinfo=datetime.now().astimezone().tzinfo)
            .astimezone(timezone.utc)
            .isoformat()
        )
        self.assertEqual(parsed["quotaReset"], expected_reset)
        self.assertEqual(parsed["extraTokens"], "已使用 0%（剩余 10 亿个词元）")
        self.assertEqual(parsed["extraUsed"], 0)
        self.assertEqual(parsed["extraRemaining"], "剩余 10 亿个词元")
        self.assertTrue(parsed["extraNeverExpires"])

        nonzero_copy = (
            "使用情况\n免费版\n周限额重置时间：12月14日\n已使用 42%\n"
            "额外的使用额度\n从不过期\n已使用 0%（剩余 10\u00a0亿个词元）\n升级"
        )
        parsed_nonzero = parse_usage_text(nonzero_copy, now=anchor)
        self.assertIsNotNone(parsed_nonzero)
        self.assertEqual(parsed_nonzero["quotaUsed"], 42)
        self.assertEqual(parsed_nonzero["planName"], "免费版")
        self.assertEqual(parsed_nonzero["extraTokens"], "已使用 0%（剩余 10 亿个词元）")
        self.assertEqual(parsed_nonzero["extraUsed"], 0)
        self.assertEqual(parsed_nonzero["extraRemaining"], "剩余 10 亿个词元")
        self.assertTrue(parsed_nonzero["extraNeverExpires"])

        exhausted_weekly_partial_extra = (
            "使用情况\n免费版\n周限额重置时间：12月14日\n已使用 100%\n"
            "额外的使用额度\n从不过期\n已使用 35%（剩余 6.5\u00a0亿个词元）\n升级"
        )
        parsed_extra = parse_usage_text(exhausted_weekly_partial_extra, now=anchor)
        self.assertIsNotNone(parsed_extra)
        self.assertEqual(parsed_extra["quotaUsed"], 100)
        self.assertEqual(parsed_extra["extraUsed"], 35)
        self.assertEqual(parsed_extra["extraRemaining"], "剩余 6.5 亿个词元")
        self.assertTrue(parsed_extra["extraNeverExpires"])


class SkillRepositoryTests(unittest.TestCase):
    def test_use_skill_prepares_draft_and_preserves_existing_draft_on_fallback(self):
        with tempfile.TemporaryDirectory() as directory:
            app = Workspace(Path(directory))
            result = app.dispatch("saveSkill", {"name": "Draft test", "body": "Write a short outline."})
            skill, = result["data"]["skills"]
            app._account_views = Mock()
            app._account_views.fill_skill_draft.side_effect = ["filled", "occupied"]
            with patch.object(app, "_open_embedded", return_value={"activeEmbedded": "test-account"}) as open_account:
                payload = {"id": "test-account", "skillId": skill["id"], "acceptedExitIp": "192.0.2.5"}
                first = app.dispatch("useSkillInMuse", payload)
                second = app.dispatch("useSkillInMuse", payload)
            self.assertTrue(first["ok"], first)
            self.assertIn("已填入", first["data"]["notice"])
            self.assertNotIn("skillCopy", first["data"])
            self.assertIn("已有草稿", second["data"]["notice"])
            self.assertIn("Write a short outline.", second["data"]["skillCopy"])
            self.assertTrue(second["data"]["skillCopy"].endswith("我的任务："))
            open_account.assert_called_with({"id": "test-account", "acceptedExitIp": "192.0.2.5"})
            app._account_views.fill_skill_draft.assert_called_with("test-account", second["data"]["skillCopy"])

    @unittest.skipUnless(which("node"), "Node.js is required to test the embedded draft action")
    def test_draft_script_inserts_plain_text_only_into_empty_muse_editor(self):
        script = r"""
const vm = require('node:vm');
const assert = require('node:assert/strict');
function run(initial, host, editorCount = 1) {
  let calls = 0;
  const draft = 'First line\n<script>plain text</script>';
  const editor = {
    value: initial, getBoundingClientRect: () => ({width:100,height:30}),
    closest: () => null, getAttribute: () => null,
    focus: () => { document.activeElement = editor; },
  };
  const document = {
    querySelectorAll: () => Array(editorCount).fill(editor),
    execCommand: (command, _, text) => {
      assert.equal(command, 'insertText');
      calls++;
      editor.value = text;
    },
  };
  const status = vm.runInNewContext('(() => {' + source + '\n})()', {
    document, draft, location: {hostname: host}, getComputedStyle: () => ({visibility: 'visible'}),
  });
  return [status, calls, editor.value];
}
assert.deepEqual(run('', 'muse.ai'), ['filled', 1, 'First line\n<script>plain text</script>']);
assert.deepEqual(run('Already in progress', 'muse.ai'), ['occupied', 0, 'Already in progress']);
assert.deepEqual(run('', 'auth.muse.ai'), ['waiting', 0, '']);
assert.deepEqual(run('', 'muse.ai', 2), ['waiting', 0, '']);
"""
        result = subprocess.run(
            ["node", "-"], input=f"const source = {json.dumps(DRAFT_IN_MUSE_JS)};\n{script}",
            encoding="utf-8", capture_output=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_community_search_lists_public_sources_without_saving_skills(self):
        data = {"items": [
            {"full_name": "owner/repo", "description": "Tools", "stargazers_count": 14},
            {"full_name": "owner/private", "private": True},
        ]}
        opener = Mock()
        opener.open.return_value = BytesIO(json.dumps(data).encode("utf-8"))
        with tempfile.TemporaryDirectory() as directory, patch(
            "backend.github_skills.build_opener", return_value=opener
        ):
            app = Workspace(Path(directory))
            result = app.dispatch("findCommunityRepos", {"keyword": "pdf"})
            self.assertTrue(result["ok"], result)
            self.assertEqual(result["data"], [{
                "repo": "owner/repo", "description": "Tools", "stars": 14, "url": "https://github.com/owner/repo",
            }])
            self.assertIn("topic%3Aagent-skills", opener.open.call_args.args[0].full_url)
            self.assertEqual(app.dispatch("snapshot")["data"]["skills"], [])

    def test_community_source_opens_only_a_github_link(self):
        with tempfile.TemporaryDirectory() as directory, patch(
            "backend.github_skills.webbrowser.open", return_value=True
        ) as browser:
            app = Workspace(Path(directory))
            url = "https://github.com/owner/repo/blob/main/SKILL.md"
            self.assertTrue(app.dispatch("openCommunitySource", {"url": url})["ok"])
            self.assertFalse(app.dispatch("openCommunitySource", {"url": "https://example.com/owner/repo"})["ok"])
            browser.assert_called_once_with(url)

    def test_github_import_preserves_bundle_and_source_and_skips_repeat(self):
        raw = BytesIO()
        with ZipFile(raw, "w") as archive:
            archive.writestr("owner-repo-sha/skills/example/SKILL.md", "# Example\n")
            archive.writestr("owner-repo-sha/skills/example/references/guide.md", "Guide")
            archive.writestr("owner-repo-sha/skills/example/../unsafe.md", "Outside")
            archive.writestr("owner-repo-sha/skills/other/SKILL.md", "# Other\n")
            archive.writestr("owner-repo-sha/README.md", "# Readme\n")
        with tempfile.TemporaryDirectory() as directory, patch(
            "backend.github_skills._download_archive", return_value=raw.getvalue()
        ) as download:
            app = Workspace(Path(directory))
            url = "https://github.com/owner/repo/blob/main/skills/example/SKILL.md"
            reply = app.dispatch("importGitHubSkills", {"url": url})
            self.assertTrue(reply["ok"], reply)
            download.assert_called_once_with("owner/repo", "main")
            skill, = reply["data"]["skills"]
            self.assertEqual(skill["githubSource"]["url"], url)
            self.assertEqual(skill["fileCount"], 2)
            detail = app.dispatch("readSkill", {"id": skill["id"]})
            self.assertEqual(detail["data"]["files"], ["SKILL.md", "references/guide.md"])
            repeat = app.dispatch("importGitHubSkills", {"url": url})
            self.assertEqual([item["id"] for item in repeat["data"]["skills"]], [skill["id"]])
            self.assertIn("已在仓库中", repeat["data"]["notice"])
            wrong_host = app.dispatch("importGitHubSkills", {"url": "https://github.com@elsewhere.test/owner/repo"})
            self.assertFalse(wrong_host["ok"])
            self.assertEqual(download.call_count, 2)

    def test_github_repository_import_finds_nested_skills(self):
        raw = BytesIO()
        with ZipFile(raw, "w") as archive:
            archive.writestr("root/a/SKILL.md", "# A\n")
            archive.writestr("root/b/nested/SKILL.md", "# B\n")
            archive.writestr("root/README.md", "# Readme\n")
        with tempfile.TemporaryDirectory() as directory, patch(
            "backend.github_skills._download_archive", return_value=raw.getvalue()
        ) as download:
            app = Workspace(Path(directory))
            reply = app.dispatch("importGitHubSkills", {"url": "https://github.com/owner/repo"})
            self.assertTrue(reply["ok"], reply)
            download.assert_called_once_with("owner/repo", "")
            self.assertEqual({item["name"] for item in reply["data"]["skills"]}, {"A", "B"})

    def test_save_read_edit_export_and_delete_skill(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            export_dest = root / "exported"
            app = Workspace(root, choose_skill_export=lambda _name: export_dest)

            self.assertEqual(app.dispatch("snapshot")["data"]["skills"], [])
            created = app.dispatch("saveSkill", {
                "name": "代码审查",
                "description": "按严重度列出真实缺陷",
                "tags": "工程, 审查, 工程",
                "body": "# 代码审查\n\n先阅读改动文件，再验证。",
            })
            self.assertTrue(created["ok"])
            skills = created["data"]["skills"]
            self.assertEqual(len(skills), 1)
            skill = skills[0]
            self.assertEqual(skill["name"], "代码审查")
            self.assertEqual(skill["description"], "按严重度列出真实缺陷")
            self.assertEqual(skill["tags"], ["工程", "审查"])
            self.assertEqual(skill["kind"], "file")

            detail = app.dispatch("readSkill", {"id": skill["id"]})
            self.assertTrue(detail["ok"])
            self.assertIn("先阅读改动文件", detail["data"]["body"])
            self.assertIn("tags:", detail["data"]["raw"])

            edited = app.dispatch("saveSkill", {
                "id": skill["id"],
                "name": "深度审查",
                "description": "补充回归检查",
                "tags": "审查, 测试",
                "body": "只输出已验证问题。",
            })
            self.assertTrue(edited["ok"])
            self.assertEqual(edited["data"]["skills"][0]["name"], "深度审查")
            self.assertEqual(edited["data"]["skills"][0]["tags"], ["审查", "测试"])

            exported = app.dispatch("exportSkill", {"id": skill["id"]})
            self.assertTrue(exported["ok"])
            exported_file = root / "exported.md"
            self.assertTrue(exported_file.is_file())
            self.assertIn("只输出已验证问题", exported_file.read_text(encoding="utf-8"))
            self.assertFalse(app.dispatch("exportSkill", {"id": skill["id"]})["ok"])

            removed = app.dispatch("deleteSkill", {"id": skill["id"]})
            self.assertTrue(removed["ok"])
            self.assertEqual(removed["data"]["skills"], [])
            self.assertFalse(Path(skill["path"]).exists())

    def test_import_skill_files_bundle_folder_and_path_guards(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            src = root / "imports"
            data = root / "data"

            # 1. Generic SKILL.md imported via importSkillFiles gets auto-named safely.
            named_dir = src / "planner"
            named_dir.mkdir(parents=True)
            skill_md = named_dir / "SKILL.md"
            skill_md.write_text("---\nname: Weekly Planner\ntags: [plan]\n---\n\nPlan steps.", encoding="utf-8")
            plain_md = src / "prompt-tips.md"
            plain_md.write_text("# 写作润色\n\n保持简洁。", encoding="utf-8")

            # 2. Multi-file skill bundle with .git excluded.
            bundle = src / "research-bundle"
            (bundle / ".git").mkdir(parents=True)
            (bundle / ".git" / "config").write_text("secret", encoding="utf-8")
            (bundle / "refs").mkdir()
            (bundle / "SKILL.md").write_text("---\nname: 深度调研包\ndescription: 多文件调研\n---\n\n使用步骤。", encoding="utf-8")
            (bundle / "refs" / "checklist.txt").write_text("item 1", encoding="utf-8")

            # 3. Parent batch folder containing a bundle subdir and a direct .md file.
            batch = src / "batch"
            (batch / "sub-skill").mkdir(parents=True)
            (batch / "sub-skill" / "SKILL.md").write_text("# Sub Skill\n\nBody.", encoding="utf-8")
            (batch / "extra.md").write_text("# Extra\n\nMore.", encoding="utf-8")

            chosen_folder = [bundle]
            app = Workspace(
                data,
                choose_skill_files=lambda: [skill_md, plain_md],
                choose_skill_folder=lambda: chosen_folder[0],
            )
            r1 = app.dispatch("importSkillFiles")
            self.assertTrue(r1["ok"])
            self.assertEqual({s["name"] for s in r1["data"]["skills"]}, {"Weekly Planner", "写作润色"})

            r2 = app.dispatch("importSkillFolder")
            self.assertTrue(r2["ok"])
            bundle_summary = next(s for s in r2["data"]["skills"] if s["name"] == "深度调研包")
            self.assertEqual(bundle_summary["kind"], "bundle")
            self.assertEqual(bundle_summary["fileCount"], 2)
            self.assertFalse((Path(bundle_summary["dirPath"]) / ".git").exists())

            bundle_detail = app.dispatch("readSkill", {"id": bundle_summary["id"]})["data"]
            self.assertEqual(bundle_detail["files"], ["SKILL.md", "refs/checklist.txt"])
            edited_bundle = app.dispatch("saveSkill", {
                "id": bundle_summary["id"],
                "name": "深度调研包 v2",
                "description": "保留附属文件",
                "tags": "调研",
                "body": "新正文。",
            })
            self.assertTrue(edited_bundle["ok"])
            self.assertTrue((Path(bundle_summary["dirPath"]) / "refs" / "checklist.txt").is_file())

            chosen_folder[0] = batch
            r3 = app.dispatch("importSkillFolder")
            self.assertTrue(r3["ok"])
            names = {s["name"] for s in r3["data"]["skills"]}
            self.assertTrue({"Sub Skill", "Extra"}.issubset(names))

            for bad_id in ("../escape", "a/b", r"a\b", "CON", "con.md", ".hidden", "missing.md"):
                self.assertFalse(app.dispatch("readSkill", {"id": bad_id})["ok"], bad_id)
                self.assertFalse(app.dispatch("deleteSkill", {"id": bad_id})["ok"], bad_id)

            with patch("backend.workspace.subprocess.Popen") as popen:
                rev = app.dispatch("revealSkill", {"id": bundle_summary["id"]})
                self.assertTrue(rev["ok"])
                popen.assert_called_once()

            deleted = app.dispatch("deleteSkill", {"id": bundle_summary["id"]})
            self.assertTrue(deleted["ok"])
            self.assertFalse(Path(bundle_summary["dirPath"]).exists())


