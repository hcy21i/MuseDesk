from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from backend.account_views import AccountViews
from backend.store import write_json
from backend.window_layout import ResourceMeter, fit, performance_mode, tiles
from backend.workspace import Workspace


class WindowTests(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.app = Workspace(self.root)

    def test_tile_on_secondary_display(self):
        area = (-1921, -20, 1921, 1041)
        self.assertEqual(tiles(area, 2), [(-1921, -20, 960, 1041), (-961, -20, 961, 1041)])
        grid = tiles(area, 4)
        self.assertEqual(grid[-1], (-961, 500, 961, 521))
        self.assertEqual(sum(w*h for _, _, w, h in grid), 1921 * 1041)
        with self.assertRaises(ValueError):
            tiles(area, 3)

    def test_missing_screen_and_resolution_change(self):
        self.assertEqual(fit((-1800, 30, 900, 720), (0, 0, 1366, 768)), (0, 30, 900, 720))
        self.assertEqual(fit((1500, 40, 1000, 700), (0, 0, 800, 600)), (0, 0, 800, 600))

    def test_modes_persist_and_migrate(self):
        self.assertEqual(performance_mode({"singleAccountMode": True}), "eco")
        self.assertEqual(performance_mode({}), "balanced")
        for mode in ["eco", "balanced", "performance"]:
            self.assertTrue(self.app.dispatch("saveUi", {"performanceMode": mode})["ok"])
            ui = Workspace(self.root).dispatch("snapshot")["data"]["ui"]
            self.assertEqual(ui["performanceMode"], mode)
            self.assertEqual(ui["singleAccountMode"], mode == "eco")
        self.assertFalse(self.app.dispatch("saveUi", {"performanceMode": "other"})["ok"])

    def test_performance_keeps_recent_sessions_and_protects_floating_windows(self):
        views = AccountViews(None, self.root)
        views._invoke = lambda fn: fn()
        core = SimpleNamespace(IsSuspended=False, TrySuspendAsync=Mock())
        for key in range(5):
            views.sessions[key] = {"view": SimpleNamespace(Visible=False, CoreWebView2=core),
                                   "last_shown": 105 + key, "hidden_at": 100, "popups": []}
        views.sessions["floating"] = {"window": True}
        with patch("backend.account_views.monotonic", return_value=160):
            views.set_performance_mode("performance")
            core.TrySuspendAsync.assert_not_called()
            views.set_performance_mode("balanced")
            self.assertEqual(core.TrySuspendAsync.call_count, 5)
            self.assertIn("floating", views.sessions)

    def test_restore_skips_deleted_accounts_and_preserves_active(self):
        ids = [self.app.dispatch("saveAccount", {"name": n, "browser": "edge"})["data"]["accounts"][-1]["id"]
               for n in ["a", "b"]]
        item = {"bounds": [20, 30, 800, 600], "open": True, "top": True}
        write_json(self.root / "window-layout.json", {ids[0]: item, "deleted": item, "_active": ids[1]})
        views = self.app._account_views = AccountViews(None, self.root)
        with patch.object(self.app, "_float_account") as detach, patch.object(self.app, "_start_embedded") as start:
            self.assertTrue(self.app.dispatch("arrange", {"restore": True})["ok"])
            detach.assert_called_once_with({"id": ids[0]})
            start.assert_called_once_with({"id": ids[1]})
        self.assertTrue(views.positions[ids[0]]["top"])

    def test_arrange_rejects_invalid_selection_before_opening(self):
        self.app._account_views = AccountViews(None, self.root)
        with patch.object(self.app, "_float_account") as detach:
            for ids in ([], ["a"], ["a", "a"], ["a", "missing"]):
                self.assertFalse(self.app.dispatch("arrange", {"ids": ids})["ok"])
            detach.assert_not_called()

    def test_resource_samples(self):
        meter = ResourceMeter()
        self.assertIsNone(meter.sample()["cpu"])
        stats = meter.sample()
        self.assertGreater(stats["memory"], 0)
        self.assertGreaterEqual(stats["processes"], 1)
        self.assertTrue(0 <= stats["cpu"] <= 100)
