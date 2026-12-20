from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile
import hashlib

from setup_windows import install, ensure_runtime, startup, updates


class SetupTests(unittest.TestCase):
    def test_runtime_bootstrap(self):
        missing = startup.MissingRuntime("missing")
        with patch.object(startup, "check_runtime", side_effect=[missing, None]) as check, patch("subprocess.run") as run:
            ensure_runtime(Path("."), Path("runtime.exe"))
            self.assertEqual(check.call_count, 2)
            self.assertEqual(run.call_args.args[0][1:], ["/silent", "/install"])
        with patch.object(startup, "check_runtime", side_effect=missing), patch("subprocess.run"), self.assertRaises(RuntimeError):
            ensure_runtime(Path("."), Path("runtime.exe"))

    def test_custom_path_and_upgrade(self):
        with tempfile.TemporaryDirectory() as directory, patch("setup_windows.ensure_runtime"):
            bundle = Path(directory)
            path = bundle / "中文 目录"
            package = bundle / updates.PACKAGE
            with ZipFile(package, "w") as z:
                for name in ("MuseDesk.exe", "README.md", "_internal/frontend/dist/index.html"):
                    z.writestr("MuseDesk/" + name, b"installed")
            (bundle / "package.sha256").write_text(hashlib.sha256(package.read_bytes()).hexdigest())
            exe = install(path, bundle, str)
            self.assertTrue(exe.is_file())
            data = path / "MuseDeskData"
            data.mkdir()
            config = data / "workspace.json"
            config.write_bytes(b"keep")
            install(path, bundle, str)
            self.assertEqual(config.read_bytes(), b"keep")
            with self.assertRaises(ValueError):
                install(data, bundle, str)
            with self.assertRaises(ValueError):
                install(bundle, bundle, str)
