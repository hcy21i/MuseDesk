from hashlib import sha256
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from zipfile import ZipFile

from backend import updates
from backend.workspace import ExitChanged, Workspace


class ReleaseTests(unittest.TestCase):
    def test_numeric_versions(self):
        self.assertTrue(updates.release_info({"tag_name": "v1.10.0"})["newer"])
        self.assertFalse(updates.release_info({"tag_name": "v0.1.0"})["newer"])
        self.assertFalse(updates.release_info({"tag_name": updates.VERSION})["newer"])

    def test_update_package(self):
        with tempfile.TemporaryDirectory() as folder:
            package = Path(folder) / "update.zip"
            with ZipFile(package, "w") as archive:
                archive.writestr("MuseDesk/MuseDesk.exe", b"new")
                archive.writestr("MuseDesk/_internal/lib", b"lib")
            with self.assertRaises(ValueError):
                updates.unpack(package, "sha256:wrong")
            updates.unpack(package, "sha256:" + sha256(package.read_bytes()).hexdigest())
            with ZipFile(package, "a") as archive:
                archive.writestr("MuseDesk/MuseDeskData/workspace.json", "{}")
            with self.assertRaises(ValueError):
                updates.unpack(package, "sha256:" + sha256(package.read_bytes()).hexdigest())

    def test_installer_preserves_data(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            stage = root / ".muse-update-test"
            for base, content in [(root, "old"), (stage / "MuseDesk", "new")]:
                (base / "_internal").mkdir(parents=True)
                (base / "_internal/lib").write_text(content)
                (base / "MuseDesk.exe").write_text(content)
            (root / "MuseDeskData").mkdir()
            marker = root / "MuseDeskData/workspace.json"
            marker.write_text("preserved")
            result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
                            "$waitId=2147483647" + chr(10) + updates.INSTALL],
                           cwd=stage, capture_output=True, timeout=15, creationflags=subprocess.CREATE_NO_WINDOW)
            self.assertEqual(result.returncode, 0, result.stderr.decode("gbk", "replace"))
            self.assertEqual(marker.read_text(), "preserved")
            self.assertEqual((root / "MuseDesk.exe").read_text(), "new")
            self.assertEqual((root / "_internal/lib").read_text(), "new")
            self.assertFalse(stage.exists())

    def test_rollback_after_partial_replacement(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            stage = root / ".muse-update-test"
            for base, content in [(root, "old"), (stage / "MuseDesk", "new")]:
                (base / "_internal").mkdir(parents=True)
                (base / "_internal/lib").write_text(content)
                (base / "MuseDesk.exe").write_text(content)
            script = updates.INSTALL.replace("Move-Item -LiteralPath $src -Destination $root",
                "if ($name -eq 'MuseDesk.exe') { throw 'test' }\n"
                "Move-Item -LiteralPath $src -Destination $root")
            script = script.split("Add-Type -AssemblyName")[0] + "exit 7 }"
            result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
                                     "$waitId=2147483647" + chr(10) + script],
                                    cwd=stage, timeout=15, creationflags=subprocess.CREATE_NO_WINDOW)
            self.assertEqual(result.returncode, 7)
            self.assertEqual((root / "MuseDesk.exe").read_text(), "old")
            self.assertEqual((root / "_internal/lib").read_text(), "old")

    def test_verified_exit_replaces_stale_cache_only_after_validation(self):
        with tempfile.TemporaryDirectory() as folder:
            app = Workspace(Path(folder))
            account = {"id": "a", "proxyId": "p", "launchExitIp": "192.0.2.1", "name": "A", "browser": "edge"}
            proxy = {"exitIp": "192.0.2.2", "latencyMs": 12, "id": "p", "name": "P", "scheme": "http",
                     "host": "localhost", "port": 8080, "secret": None}
            data = {"accounts": {"a": account}, "proxies": {"p": proxy}, "browsers": {}}
            with patch("backend.workspace.check_exit_port", return_value="192.0.2.3"):
                with self.assertRaises(ExitChanged):
                    app._check_launch_exit(data, account, None, 1234)
                self.assertEqual(proxy["exitIp"], "192.0.2.2")
            with patch("backend.workspace.check_exit_port", return_value="192.0.2.1"):
                app._check_launch_exit(data, account, None, 1234)
            self.assertEqual(proxy["exitIp"], account["launchExitIp"])
            self.assertNotIn("latencyMs", proxy)

    def test_quota_failure_stages_keep_only_last_good_reading(self):
        with tempfile.TemporaryDirectory() as folder:
            app = Workspace(Path(folder))
            account = app.dispatch("saveAccount", {"name": "demo", "browser": "edge"})["data"]["accounts"][0]
            probe = Mock(return_value={"status": "ok", "text": "账户设置\n每周用量 45％"})
            app._account_views = SimpleNamespace(active=None, sessions={}, inspect_quota=probe)
            def refresh():
                return app.dispatch("refreshQuota", {"id": account["id"]})["data"]["accounts"][0]
            first = refresh()
            self.assertEqual(first["review"]["quotaUsed"], 45)
            for stage, message in [("loading", "加载超时"), ("settings", "设置入口"),
                                   ("opening", "未打开"), ("panel", "用量内容"), ("bad", "解析")]:
                probe.return_value = {"status": "ok" if stage == "bad" else "noUsage", "stage": stage}
                result = refresh()
                self.assertIn(message, result["syncError"])
                self.assertEqual(result["syncedQuotaAt"], first["syncedQuotaAt"])
                self.assertEqual(result["review"]["quotaUsed"], 45)

    def test_quota_retry_and_automatic_filter(self):
        with tempfile.TemporaryDirectory() as folder:
            app = Workspace(Path(folder))
            for name in ("first", "second"):
                accounts = app.dispatch("saveAccount", {"name": name, "browser": "edge"})["data"]["accounts"]
            first, second = [a["id"] for a in accounts]
            probe = Mock(return_value={"status": "ok", "text": "Free plan\n25% used"})
            app._account_views = SimpleNamespace(active=None, sessions={second: {}}, inspect_quota=probe)
            def batch(mode):
                return app.dispatch("refreshAllQuotas", {"mode": mode})["data"]["accounts"][0]
            success = batch("auto")["syncedQuotaAt"]
            batch("auto")
            self.assertEqual(probe.call_count, 1)
            probe.side_effect = ValueError("offline")
            self.assertFalse(app.dispatch("refreshQuota", {"id": first})["ok"])
            failed = app.dispatch("snapshot")["data"]["accounts"][0]
            self.assertEqual(failed["syncedQuotaAt"], success)
            self.assertEqual(failed["syncError"], "offline")
            probe.side_effect = None
            self.assertNotIn("syncError", batch("failed"))
            self.assertEqual(probe.call_count, 3)
            self.assertEqual(probe.call_args.args[0]["id"], first)
