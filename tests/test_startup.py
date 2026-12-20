import errno
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from backend import startup


class StartupTests(unittest.TestCase):
    def test_missing_files(self):
        with TemporaryDirectory() as folder, self.assertRaisesRegex(ValueError, "WebView2Loader"):
            startup.check_runtime(Path(folder))

    def test_missing_runtime(self):
        with patch.object(Path, "is_file", return_value=True), patch("ctypes.WinDLL") as dll:
            dll.return_value.GetAvailableCoreWebView2BrowserVersionString.return_value = -2147024894
            with self.assertRaisesRegex(startup.MissingRuntime, "80070002"):
                startup.check_runtime(Path("."))

    def test_readonly_first_run(self):
        with TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            data = root / "MuseDeskData"
            registry = root / "user/location.json"
            with patch("tempfile.TemporaryFile", side_effect=PermissionError), patch.object(
                    startup.ctypes.windll.user32, "MessageBoxW", return_value=6) as ask:
                self.assertEqual(startup.writable_workspace(data, root, registry), registry.parent / data.name)
                ask.return_value = 7
                with self.assertRaises(SystemExit):
                    startup.writable_workspace(data, root, registry)
                data.mkdir()
                self.assertEqual(startup.writable_workspace(data, root, registry), data)
                self.assertEqual(ask.call_count, 2)

    def test_diagnostics(self):
        self.assertIn("空间", startup.describe(OSError(errno.ENOSPC, "full")))
        self.assertIn("权限", startup.describe(PermissionError()))
        self.assertNotIn("private", startup.describe(RuntimeError("private")))
