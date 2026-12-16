from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from backend.account_views import AccountViews
from backend.store import write_json
from backend.window_layout import ResourceMeter, centered, fit, performance_mode, tiles
from backend.workspace import Workspace


class WindowTests(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.app = Workspace(self.root)

    def test_tile_on_secondary_display(self):
        area = (-1921, -20, 1921, 1041)
        for count in (2, 4):
            grid = tiles(area, count)
            self.assertEqual(len(grid), count)
            for x, y, w, h in grid:
                self.assertTrue(-1921 < x < x+w < 0)
                self.assertTrue(-20 < y < y+h < 1021)
                self.assertEqual(fit([x,y,w,h], area), (x,y,w,h))
            self.assertLess(grid[0][0]+grid[0][2], grid[1][0])
            if count == 4:
                self.assertLess(grid[0][1]+grid[0][3], grid[2][1])
        self.assertEqual(fit([-961, 500, 961, 521], area), tiles(area, 4)[-1])
        self.assertEqual(fit([-1921, -20, 960, 1041], area), tiles(area, 2)[0])
        split = tiles(area, 3)
        self.assertEqual(split[0], tiles(area, 2)[0])
        self.assertEqual(split[1:], grid[1::2])
        triple = tiles(area, 3, 3)
        self.assertEqual(len({b[1] for b in triple}), 1)
        self.assertLess(triple[1][0]+triple[1][2], triple[2][0])

    def test_custom_layout_and_sizes(self):
        area = (0, 0, 1920, 1040)
        for columns in (2, 3, 4):
            layout = tiles(area, 5, columns)
            self.assertEqual(len(layout), 5)
            self.assertEqual(layout[0][0], layout[columns][0])
            self.assertGreater(layout[columns][1], layout[0][1]+layout[0][3])
        for size, width in [('compact',720),('standard',900),('wide',1160)]:
            self.app.dispatch("saveUi", {"windowSize":size})
            self.assertEqual(Workspace(self.root).dispatch("snapshot")["data"]["ui"]["windowSize"], size)
            self.assertEqual(tiles(area, 1, size=size)[0][2], width)
        self.assertFalse(self.app.dispatch("saveUi", {"windowSize":"invalid"})["ok"])
        for columns in (0, 1, 6, True):
            with self.assertRaises(ValueError):
                tiles(area, 5, columns)

    def test_arrange_preserves_selection_and_validates_before_open(self):
        ids = [self.app.dispatch("saveAccount", {"name": n, "browser": "edge"})["data"]["accounts"][-1]["id"]
               for n in ("a", "b", "c")][::-1]
        views = self.app._account_views = AccountViews(None, self.root)
        area = (0, 0, 1920, 1080)
        with patch("backend.window_layout.screens", return_value=[{"id":"primary", "area":area}]), \
                patch.object(self.app, "_float_account") as detach, patch.object(views, "arrange") as arrange:
            self.assertFalse(self.app.dispatch("arrange", {"ids":ids, "columns":4})["ok"])
            detach.assert_not_called()
            self.assertTrue(self.app.dispatch("arrange", {"ids":ids, "columns":3})["ok"])
            arrange.assert_called_once_with(ids, tiles(area, 3, 3))

    def test_missing_screen_and_resolution_change(self):
        self.assertEqual(fit((-1800, 30, 900, 720), (0, 0, 1366, 768)), (0, 30, 900, 720))
        self.assertEqual(fit((1500, 40, 1000, 700), (0, 0, 800, 600)), (40, 30, 720, 540))

    def test_windowed_defaults_and_manual_position(self):
        self.assertEqual(centered((0, 0, 1920, 1040), 900, 720), (510, 160, 900, 720))
        area = (0, 0, 1280, 720)
        self.assertEqual(centered(area, 1450, 950), (64, 36, 1152, 648))
        self.assertEqual(fit(area, area), (64, 36, 1152, 648))
        self.assertEqual(fit((50, 20, 940, 650), area), (50, 20, 940, 650))

    def test_modes_persist_and_migrate(self):
        self.assertEqual(performance_mode({"singleAccountMode": True}), "eco")
        self.assertEqual(performance_mode({}), "balanced")
        for mode in ["eco", "balanced", "performance"]:
            self.assertTrue(self.app.dispatch("saveUi", {"performanceMode": mode})["ok"])
            ui = Workspace(self.root).dispatch("snapshot")["data"]["ui"]
            self.assertEqual(ui["performanceMode"], mode)
            self.assertEqual(ui["singleAccountMode"], mode == "eco")
        self.assertFalse(self.app.dispatch("saveUi", {"performanceMode": "other"})["ok"])

    def test_combined_layout_reuses_open_pages_and_restores_order(self):
        ids = [self.app.dispatch("saveAccount", {"name":n,"browser":"edge"})["data"]["accounts"][-1]["id"]
               for n in ("first", "second")][::-1]
        area = (0,0,1920,1040)
        entry = dict(bounds=[100,100,1300,720], members=ids, screen="main", top=True, open=True, columns=2)
        write_json(self.root / "window-layout.json", {key:entry for key in reversed(ids)})
        views = self.app._account_views = AccountViews(None, self.root)
        views.sessions = {key:{"window":Mock()} for key in ids}
        with patch("backend.window_layout.screens", return_value=[dict(id="main",area=area)]), \
                patch.object(views,"combine") as combine, patch.object(self.app,"_start_embedded") as start:
            self.assertTrue(self.app.dispatch("arrange",dict(ids=ids,combined=True))["ok"])
            self.assertEqual([a["id"] for a in combine.call_args.args[0]],ids)
            self.assertEqual(combine.call_args.args[1],(96,52,1728,936))
            combine.reset_mock()
            self.assertTrue(self.app.dispatch("arrange",dict(restore=True))["ok"])
            combine.assert_called_once()
            self.assertEqual([a["id"] for a in combine.call_args.args[0]],ids)
            self.assertEqual(combine.call_args.args[1:],((100,100,1300,720),2,True))
            start.assert_not_called()
            self.assertFalse(views.staging)
            # Older saved layouts may lack the display or refer to removed accounts.
            for saved in views.previous_layout.values():
                saved.pop("screen", None)
                saved.update(members=[ids[0], "deleted", *ids], columns=0)
            combine.reset_mock()
            self.assertTrue(self.app.dispatch("arrange",dict(restore=True))["ok"])
            combine.assert_called_once()
            self.assertEqual([a["id"] for a in combine.call_args.args[0]], ids)
            self.assertIsNone(combine.call_args.args[2])

    def test_collect_all_keeps_pages_and_releases_only_forms(self):
        views = AccountViews(None, self.root)
        views._invoke = lambda fn: fn()
        views.panel = Mock()
        views._remember = Mock()
        pages = [Mock(), Mock()]
        forms = [Mock(), Mock()]
        for i, page in enumerate(pages):
            views.sessions[i] = dict(view=page, window=forms[i], last_shown=0, popups=[], route=Mock())
        views.collect_all()
        views.collect_all()
        for i, session in views.sessions.items():
            self.assertNotIn("window", session)
            self.assertIs(session["view"], pages[i])
            forms[i].Dispose.assert_called_once()
            session.pop("reply_task")
            session.pop("unsent_work_check")
            pages[i].Visible = False
        views.set_performance_mode("eco")
        self.assertEqual(len(views.sessions), 2)
        for page in pages:
            page.Dispose.assert_not_called()
            page.CoreWebView2.TrySuspendAsync.assert_not_called()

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
