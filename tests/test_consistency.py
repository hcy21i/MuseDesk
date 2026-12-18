import tempfile
import unittest
from contextlib import nullcontext
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import patch

from backend import continuity
from backend.backup import export_settings, read_settings
from backend.store import load, write_json
from backend.workspace import Workspace


class WorkspaceConsistency(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.app = Workspace(self.root)
        self.app._account_views = SimpleNamespace(active=None, sessions={})
        self.proxy = self.call("saveProxy", name="P", endpoint="localhost:8000")["proxies"][0]["id"]
        self.account = self.call("saveAccount", name="A", browser="edge", proxyId=self.proxy)["accounts"][0]["id"]
        self.config = self.root / "workspace.json"

    def call(self, command, **params):
        reply = self.app.dispatch(command, params)
        self.assertTrue(reply["ok"], reply)
        return reply["data"]

    def test_nested_damage_keeps_checkpoint_and_allows_recovery(self):
        continuity.end_session(self.root, "test")
        checkpoint = self.root / "backups/last-clean.musedesk"
        original = checkpoint.read_bytes()
        for field, broken in (("proxies", {self.proxy: {}}), ("proxies", {}), ("ui", ["dark"]),
                              ("clash", {"sources": {"x": {}}}), ("accounts", {"x": {}})):
            with self.subTest(field=field):
                bad = {**load(self.root), field: broken}
                write_json(self.config, bad)
                self.assertFalse(self.app.dispatch("snapshot")["ok"])
                continuity.end_session(self.root, "test")
                self.assertEqual(checkpoint.read_bytes(), original)
                self.assertEqual(self.call("recoverSettings", lastClean=True)["accounts"][0]["id"], self.account)

    def test_invalid_backup_never_replaces_config(self):
        path = self.root / "bad.musedesk"
        export_settings(path, {**load(self.root), "proxies": {self.proxy: {}}})
        before = self.config.read_bytes()
        self.app.choose_backup = lambda _: path
        self.assertFalse(self.app.dispatch("restoreBackup")["ok"])
        self.assertEqual(self.config.read_bytes(), before)
        with self.assertRaises(ValueError):
            read_settings(path)

    def test_probe_guards_profile_and_route_but_accepts_rename(self):
        replies = []

        def inspect(*args, **kwargs):
            for command, params in (
                ("saveAccount", dict(id=self.account, browser="edge", name="A")),
                ("saveProxy", dict(id=self.proxy, name="P", endpoint="localhost:8080")),
                ("resetAccountProfile", dict(id=self.account)),
                ("restoreBackup", {}),
            ):
                replies.append(self.app.dispatch(command, params)["ok"])
            self.call("saveAccount", id=self.account, browser="edge", name="B", proxyId=self.proxy)
            return {"status": "needsLogin"}

        self.app.choose_backup = lambda _: None
        self.app._account_views.inspect_quota = inspect
        self.call("refreshQuota", id=self.account)
        self.assertEqual(replies, [False] * 4)
        self.assertEqual(load(self.root)["accounts"][self.account]["name"], "B")
        self.call("saveAccount", id=self.account, browser="edge", name="B")

    def test_stale_probe_does_not_update_new_binding(self):
        def inspect(*args, **kwargs):
            data = load(self.root)
            data["accounts"][self.account]["proxyId"] = None
            write_json(self.config, data)
            kwargs["verify_port"](123)
            return {"status": "needsLogin"}

        self.app._account_views.inspect_quota = inspect
        with patch("backend.workspace.check_exit_port", return_value="192.0.2.4"):
            self.assertFalse(self.app.dispatch("refreshQuota", {"id": self.account})["ok"])
        account = load(self.root)["accounts"][self.account]
        self.assertNotIn("launchExitIp", account)
        self.assertNotIn("checkedQuotaAt", account)

    def while_blocked(self, command, params, operation, check, target="backend.workspace.check_exit_port"):
        started, release = Event(), Event()

        def blocked(*args, **kwargs):
            started.set()
            if not release.wait(8):
                raise TimeoutError
            return operation(*args, **kwargs)

        with ThreadPoolExecutor(2) as pool:
            with patch(target, side_effect=blocked):
                job = pool.submit(self.app.dispatch, command, params)
                try:
                    self.assertTrue(started.wait(3))
                    pool.submit(check).result(timeout=2)
                finally:
                    release.set()
                return job.result(timeout=4)

    def test_open_does_not_block_snapshot_or_overwrite_edits(self):
        def check():
            self.call("snapshot")
            self.call("pinAccount", id=self.account, pinned=True)
            self.assertFalse(self.app.dispatch("resetAccountProfile", {"id": self.account})["ok"])

        self.app._account_views.open = lambda *a, **kw: kw["verify_port"](123)
        reply = self.while_blocked("openEmbedded", {"id": self.account}, lambda port: "192.0.2.2", check)
        self.assertTrue(reply["ok"], reply)
        account = load(self.root)["accounts"][self.account]
        self.assertTrue(account["pinned"])
        self.assertEqual(account["launchExitIp"], "192.0.2.2")

    def test_cancel_while_exit_check_waits(self):
        def check():
            self.assertTrue(self.call("quotaProgress"))
            self.call("cancelQuotaRefresh")

        def inspect(*args, **kwargs):
            kwargs["verify_port"](123)
            if kwargs["cancel_event"].is_set():
                raise InterruptedError
            return {"status": "needsLogin"}

        self.app._account_views.inspect_quota = inspect
        reply = self.while_blocked("refreshQuota", {"id": self.account}, lambda port: "192.0.2.2", check)
        self.assertTrue(reply["ok"], reply)
        self.assertIsNone(self.call("quotaProgress"))
        self.assertNotIn("launchExitIp", load(self.root)["accounts"][self.account])
        self.call("saveAccount", id=self.account, browser="edge", name="A")

    def test_download_allows_unrelated_writes(self):
        reply = self.while_blocked(
            "importGitHubSkills", {"url": "mock"}, lambda *_: (0, 1),
            lambda: self.call("pinAccount", id=self.account, pinned=True),
            "backend.workspace.import_github_skills",
        )
        self.assertTrue(reply["ok"], reply)
        self.assertTrue(reply["data"]["accounts"][0]["pinned"])

    def test_copy_allows_reads_excludes_changes_and_releases_on_failure(self):
        self.app.choose_destination = lambda: self.root.parent

        def check():
            self.call("snapshot")
            self.assertFalse(self.app.dispatch("pinAccount", {"id": self.account, "pinned": True})["ok"])

        def fail(*args):
            raise ValueError("copy failed")

        reply = self.while_blocked("copyWorkspace", {}, fail, check, "backend.continuity.copy_workspace")
        self.assertEqual(reply["error"], "copy failed")
        self.call("pinAccount", id=self.account, pinned=True)

    def test_clash_merge_preserves_edits_and_rejects_conflicting_proxy_changes(self):
        self.app.choose_clash_file = lambda _: self.root / "example.yaml"

        def parse(*args):
            return {}, {}, [], {"duplicates": 0, "skipped": 0, "missingProviders": 0}

        reply = self.while_blocked(
            "importClash", {}, parse, lambda: self.call("pinAccount", id=self.account, pinned=True),
            "backend.proxy_service.read_configuration",
        )
        self.assertTrue(reply["ok"], reply)
        self.assertTrue(reply["data"]["accounts"][0]["pinned"])
        reply = self.while_blocked(
            "syncClash", {}, parse, lambda: self.call("saveProxy", id=self.proxy, name="changed"),
            "backend.proxy_service.read_configuration",
        )
        self.assertFalse(reply["ok"])
        self.assertEqual(load(self.root)["proxies"][self.proxy]["name"], "changed")

    def test_stale_success_and_error_are_discarded_after_endpoint_change(self):
        for failure in (False, True):
            with self.subTest(failure=failure):
                def inspect(*args, **kwargs):
                    workspace = load(self.root)
                    workspace["proxies"][self.proxy]["port"] += 1
                    write_json(self.config, workspace)
                    if failure:
                        raise ValueError("old route failed")
                    return {"status": "needsLogin"}

                self.app._account_views.inspect_quota = inspect
                self.assertFalse(self.app.dispatch("refreshQuota", {"id": self.account})["ok"])
                account = load(self.root)["accounts"][self.account]
                self.assertNotIn("syncError", account)
                self.assertNotIn("checkedQuotaAt", account)
                self.call("saveProxy", id=self.proxy, name="P", endpoint="localhost:8000")

    def test_invalid_save_preserves_existing_file(self):
        before = self.config.read_bytes()
        data = load(self.root)
        data["accounts"][self.account]["proxyId"] = "missing"
        with self.assertRaises(ValueError):
            self.app._save(data)
        self.assertEqual(self.config.read_bytes(), before)

    def test_external_https_check_merges_latest_config_and_releases_after_worker_failure(self):
        with patch("backend.workspace.browser_paths", return_value={"edge": __file__}), \
                patch("backend.workspace.proxy_port", return_value=nullcontext(123)), \
                patch("backend.workspace.check_exit_port", return_value="192.0.2.2"), \
                patch("backend.workspace.start_worker", side_effect=ValueError("worker failed")):
            reply = self.while_blocked(
                "openAccount", {"id": self.account}, lambda *_: None,
                lambda: self.call("pinAccount", id=self.account, pinned=True),
                "backend.workspace.check_https_port",
            )
        self.assertEqual(reply["error"], "worker failed")
        workspace = load(self.root)
        self.assertTrue(workspace["accounts"][self.account]["pinned"])
        self.assertTrue(workspace["proxies"][self.proxy]["museCheck"]["ok"])
        self.call("saveAccount", id=self.account, browser="edge", name="A")
