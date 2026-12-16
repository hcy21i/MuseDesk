from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from backend import updates
from backend.account_views import AccountViews, track_reply
from backend.workspace import Workspace


class DesktopTests(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.app = Workspace(Path(directory.name))
        account = self.app.dispatch("saveAccount", {"name": "A", "browser": "edge", "avatar": "A1"})
        self.account = account["data"]["accounts"][0]

    def test_pin_compact_and_avatar_persist(self):
        app = self.app
        app.dispatch("pinAccount", {"id": self.account["id"], "pinned": True})
        app.dispatch("saveUi", {"compact": True})
        snapshot = Workspace(app.data_dir).dispatch("snapshot")["data"]
        self.assertTrue(snapshot["compact"])
        self.assertEqual(snapshot["version"], updates.VERSION)
        account = snapshot["accounts"][0]
        self.assertTrue(account["pinned"])
        self.assertEqual(account["avatar"], "A1")
        self.assertFalse(app.dispatch("saveAccount", {**account, "avatar": "12345"})["ok"])
        result = app.dispatch("pinAccount", {"id": account["id"], "pinned": False})
        self.assertNotIn("pinned", result["data"]["accounts"][0])

    def test_quota_recovery_notifies_once(self):
        self.app.notify = Mock()
        self.app._account_views = SimpleNamespace(active=None, sessions={}, inspect_quota=Mock())
        for used in [100, 100, 15, 10]:
            self.app._account_views.inspect_quota.return_value = {"status": "ok", "text": f"Free plan\n{used}% used"}
            self.assertTrue(self.app.dispatch("refreshQuota", {"id": self.account["id"]})["ok"])
        self.app.notify.assert_called_once()

    def test_reply_transition_and_background_badge(self):
        state = {}
        self.assertFalse(track_reply(state, "idle"))
        self.assertFalse(track_reply(state, "generating"))
        self.assertFalse(track_reply(state, None))
        self.assertTrue(track_reply(state, "idle"))
        self.assertFalse(track_reply(state, "idle"))
        views = AccountViews(None, self.app.data_dir)
        views.notify = Mock()
        views.dispatch_command = Mock()
        task = SimpleNamespace(IsCompleted=True, IsFaulted=False, IsCanceled=False, Result='"idle"')
        views.sessions["a"] = {"view": Mock(), "generating": True, "reply_task": task}
        views._poll_replies()
        self.assertTrue(views.sessions["a"]["unread"])
        views.notify.assert_called_once()

    def test_sending_survives_switch_without_false_completion(self):
        views = AccountViews(None, self.app.data_dir)
        views.single_account_mode = True
        state = {"view": Mock(Visible=False), "popups": [], "last_shown": 0, "hidden_at": 0,
                 "reply_task": SimpleNamespace(IsCompleted=True, IsFaulted=False, IsCanceled=False, Result='"sending"')}
        views.sessions["a"] = state
        views._suspend_background(force=True)
        views._poll_replies()
        self.assertTrue(state["sending"])
        state.pop("reply_task")
        views._suspend_background(force=True)
        state["view"].CoreWebView2.TrySuspendAsync.assert_not_called()
        self.assertFalse(track_reply(state, "idle"))
        self.assertNotIn("sending", state)

    def test_screenshot_cancel_and_target(self):
        views = AccountViews(None, self.app.data_dir)
        views.active = "a"
        views.sessions["a"] = {"view": Mock()}
        views._invoke = lambda action: action()
        views._eval_js = Mock(return_value="accepted")
        with self.assertRaises(ValueError):
            views.screenshot("b")
        with patch("backend.account_views.capture_region", return_value=None):
            self.assertFalse(views.screenshot("a"))
        views._eval_js.assert_not_called()
        with patch("backend.account_views.capture_region", return_value="AAAA"):
            self.assertIn("截图", views.screenshot("a"))
        self.assertIn("ClipboardEvent", views._eval_js.call_args.args[1])
        self.assertNotIn(".click()", views._eval_js.call_args.args[1])
