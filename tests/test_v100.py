import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch, Mock

from backend import updates
from backend.backup import read_settings
from backend.store import load
from backend.workspace import Workspace


class DesktopTests(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.app = Workspace(self.root)
        self.account = self.call("saveAccount", name="示例", browser="edge")["accounts"][0]["id"]

    def call(self, command, **values):
        reply = self.app.dispatch(command, values)
        self.assertTrue(reply["ok"], reply)
        return reply["data"]

    def test_project_lifecycle(self):
        skill = self.call("saveSkill", name="示例", body="工作记录")["skills"][0]["id"]
        project = self.call("project", name="项目一", accounts=[self.account], skills=[skill])["projects"][0]
        self.assertFalse(self.app.dispatch("project", {"name": "项目一"})["ok"])
        self.assertFalse(self.app.dispatch("project", {"name": "项目二", "accounts": ["missing"]})["ok"])
        project["notes"] = "继续"
        self.call("project", **project)
        self.assertEqual(Workspace(self.root).dispatch("snapshot")["data"]["projects"], [project])
        self.assertFalse(self.call("deleteSkill", id=skill)["projects"][0]["skills"])
        self.assertFalse(self.call("deleteAccount", id=self.account)["projects"][0]["accounts"])
        self.assertFalse(self.call("project", id=project["id"], delete=True)["projects"])

    def test_lock_restart_and_access(self):
        self.assertFalse(self.call("lockStatus"))
        self.assertFalse(self.app.dispatch("lock")["ok"])
        self.call("setPassword", pin="secret123")
        self.assertNotIn("secret123", (self.root / "lock.json").read_text())
        self.app._account_views = Mock()
        self.call("lock")
        self.app._account_views.set_locked.assert_called_once_with(True)
        for cmd in ("snapshot", "exportBackup", "openDataDir", "setPassword", "project", "checkUpdate"):
            self.assertFalse(self.app.dispatch(cmd)["ok"])
        self.app = Workspace(self.root)
        self.assertTrue(self.call("lockStatus"))
        self.assertFalse(self.app.dispatch("unlock", {"pin": "wrong"})["ok"])
        self.assertTrue(self.call("lockStatus"))
        with patch("backend.management.monotonic", return_value=float("inf")):
            self.assertFalse(self.call("unlock", pin="secret123"))
        self.assertFalse(self.call("setPassword", old="secret123", pin="")["hasPassword"])

    def test_repair_backed_up_and_reversible(self):
        path = self.root / "demo.md"
        path.write_text("content")
        self.app.choose_files = lambda: [path]
        item = self.call("library", action="files")["files"][0]
        self.call("project", name="项目", files=[item["id"]])
        path.unlink()
        self.assertEqual(self.call("diagnose")["broken"], 2)
        self.assertEqual(len(load(self.root)["files"]), 1)
        self.assertEqual(self.call("diagnose", repair=True)["fixed"], 2)
        self.assertFalse(load(self.root)["projects"][0]["files"])
        backup = next((self.root / "backups").glob("*.musedesk"))
        self.assertEqual(read_settings(backup)["files"], [item])

    def test_recover_broken_json(self):
        self.call("localBackup")
        backup = next((self.root / "backups").glob("*.musedesk"))
        self.app.choose_backup = lambda _: backup
        self.assertFalse(self.app.dispatch("recoverSettings")["ok"])
        (self.root / "workspace.json").write_bytes(b"{")
        self.assertEqual(self.call("recoverSettings")["accounts"][0]["id"], self.account)
        self.assertEqual(next((self.root / "backups").glob("damaged-*")).read_bytes(), b"{")

    def test_restore_archive_and_rollback(self):
        profile = self.root / "profiles" / self.account
        profile.mkdir(parents=True)
        (profile / "value").write_text("old")
        self.call("resetAccountProfile", id=self.account)
        archive = self.call("storage")["archives"][0]
        self.assertEqual(archive[:-23], self.account)
        profile.mkdir()
        (profile / "value").write_text("new")
        self.assertFalse(self.app.dispatch("restoreArchive", {"id": self.account, "name": "../" + archive})["ok"])
        rename = Path.rename

        def fail_restore(path, target):
            if path.name == archive:
                raise OSError
            return rename(path, target)

        with patch.object(Path, "rename", fail_restore):
            self.assertFalse(self.app.dispatch("restoreArchive", {"id": self.account, "name": archive})["ok"])
        self.assertEqual((profile / "value").read_text(), "new")
        self.call("restoreArchive", id=self.account, name=archive)
        self.assertEqual((profile / "value").read_text(), "old")
        self.assertEqual(self.call("storage")["sizes"]["profile-backups"], 3)

    def test_guide_and_version(self):
        self.assertTrue(self.call("saveUi", guided=True)["guided"])
        package = Path(__file__).resolve().parents[1] / "frontend/package.json"
        self.assertEqual(json.loads(package.read_text())["version"], updates.VERSION)
