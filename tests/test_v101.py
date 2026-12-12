from hashlib import sha256
from io import BytesIO
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch
from zipfile import ZipFile

from backend import continuity, updates
from backend.backup import read_settings
from backend.store import load, write_json
from backend.workspace import Workspace


class WorkspaceContinuityTests(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name).resolve()
        self.old = self.base / "v1.0.0/MuseDesk/MuseDeskData"
        self.root = self.base / "current/MuseDesk"
        self.root.mkdir(parents=True)
        self.registry = self.base / "location.json"
        self.app = Workspace(self.old, choose_destination=lambda: self.root)
        result = self.app.dispatch("saveAccount", {"name": "示例", "browser": "edge"})
        self.assertTrue(result["ok"])
        self.account = result["data"]["accounts"][0]["id"]

    def test_legacy_discovery_and_local_precedence(self):
        choose = Mock(return_value=True)
        self.assertEqual(continuity.select_data(self.root, self.registry, choose), self.old)
        choose.assert_called_once_with(self.old)
        write_json(self.registry, {"directory": str(self.old)})
        self.assertEqual(continuity.select_data(self.root, self.registry, None), self.old)
        self.assertEqual(continuity.workspace_key(self.old.parent),
                         sha256(str(self.old.parent).lower().encode()).hexdigest()[:24])
        local = self.root / "MuseDeskData"
        write_json(local / "workspace.json", load(self.old))
        self.assertEqual(continuity.select_data(self.root, self.registry, None), local)

    def test_unavailable_registered_workspace_does_not_start_empty(self):
        write_json(self.registry, {"directory": str(self.root / "missing/MuseDeskData")})
        with self.assertRaises(ValueError):
            continuity.select_data(self.root, self.registry, None)

    def test_verified_copy_and_no_overwrite(self):
        for name in ["runtime/stale.json", "profiles/a/file", "skills/demo/SKILL.md", "lock.json"]:
            path = self.old / name
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_text("test")
        result = self.app.dispatch("copyWorkspace")
        self.assertTrue(result["ok"], result)
        dest = self.root / "MuseDeskData"
        self.assertEqual(load(dest), load(self.old))
        self.assertFalse((dest / "runtime").exists())
        for name in ["profiles/a/file", "skills/demo/SKILL.md", "lock.json"]:
            self.assertEqual((dest / name).read_text(), "test")
        self.assertFalse(self.app.dispatch("copyWorkspace")["ok"])
        with self.assertRaises(ValueError):
            continuity.copy_workspace(self.old, self.old / "nested")

    def test_failed_copy_never_activates(self):
        copy = shutil.copytree

        def corrupt(src, dst, **kwargs):
            copy(src, dst, **kwargs)
            (dst / "workspace.json").write_text("damaged")

        with patch("backend.continuity.shutil.copytree", corrupt):
            self.assertFalse(self.app.dispatch("copyWorkspace")["ok"])
        self.assertFalse(list(self.root.iterdir()))
        self.assertIn(self.account, load(self.old)["accounts"])

    def test_session_checkpoint_and_recovery(self):
        version = updates.VERSION
        self.assertFalse(continuity.begin_session(self.old, version))
        self.assertTrue(continuity.begin_session(self.old, version))
        self.assertEqual(len(list((self.old / "backups").glob("upgrade-*"))), 1)
        continuity.end_session(self.old, version)
        self.assertFalse(continuity.begin_session(self.old, version))
        clean = self.old / "backups/last-clean.musedesk"
        original = clean.read_bytes()
        for damage in (b"{", b'{"accounts": {}}', None):
            path = self.old / "workspace.json"
            if damage is not None:
                path.write_bytes(damage)
            else:
                path.unlink()
            self.assertTrue(continuity.begin_session(self.old, version))
            continuity.end_session(self.old, version)
            self.assertEqual(clean.read_bytes(), original)
            result = self.app.dispatch("recoverSettings", {"lastClean": True})
            self.assertTrue(result["ok"], result)
            self.assertIn(self.account, load(self.old)["accounts"])

    def test_explicit_guide_and_resume(self):
        self.assertTrue(self.app.dispatch("snapshot")["data"]["guided"])
        self.assertFalse(self.app.dispatch("saveUi", {"guided": False})["data"]["guided"])
        self.app.interrupted = True
        self.assertFalse(self.app.dispatch("resumeSession")["data"]["interrupted"])

    def test_upgrade_requires_checkpoint_before_installer(self):
        output = BytesIO()
        with ZipFile(output, "w") as archive:
            archive.writestr("MuseDesk/MuseDesk.exe", "new")
            archive.writestr("MuseDesk/_internal/lib", "new")
        content = output.getvalue()
        info = {"version": "1.0.2", "newer": True, "url": "local",
                "digest": "sha256:" + sha256(content).hexdigest()}
        with (patch.multiple(updates, FROZEN=True, ROOT=self.root, _pending=False),
              patch.object(updates, "check", return_value=info),
              patch.object(updates, "urlopen", side_effect=lambda *a, **k: BytesIO(content)),
              patch.object(updates.subprocess, "Popen") as launch):
            with self.assertRaisesRegex(ValueError, "备份失败"):
                updates.prepare(info["version"], Mock(side_effect=OSError))
            launch.assert_not_called()
            self.assertFalse(list(self.root.iterdir()))
            self.assertTrue(self.app.dispatch("installUpdate", {"version": info["version"]})["ok"])
            launch.assert_called_once()
            backup = next((self.old / "backups").glob("upgrade-*"))
            self.assertEqual(read_settings(backup), load(self.old))
