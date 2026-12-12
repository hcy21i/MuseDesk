from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock

from backend.dashboard import record_result
from backend.store import load
from backend.workspace import Workspace


class DashboardTests(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.app = Workspace(Path(folder.name))
        self.ids = [self.call("saveAccount", name=name, browser="edge")["accounts"][-1]["id"]
                    for name in ("a", "b", "c")]
        self.inspect = Mock()
        self.app._account_views = SimpleNamespace(active=None, sessions={}, inspect_quota=self.inspect)

    def call(self, command, **params):
        response = self.app.dispatch(command, params)
        self.assertTrue(response["ok"], response)
        return response["data"]

    def test_order_and_pin_boundaries(self):
        a, b, c = self.ids
        self.call("editAccounts", ids=[a], action="move", target=c)
        self.assertEqual(list(load(self.app.data_dir)["accounts"]), [b, c, a])
        self.call("editAccounts", ids=[b, c], action="pin")
        self.assertFalse(self.app.dispatch("editAccounts", {"ids": [a], "action": "move", "target": b})["ok"])
        self.call("editAccounts", ids=[c], action="move", target=b)
        self.assertEqual(list(load(self.app.data_dir)["accounts"]), [c, b, a])
        self.call("editAccounts", ids=[b, c], action="unpin")
        self.assertFalse(any(a.get("pinned") for a in self.call("snapshot")["accounts"]))

    def test_batch_atomic_and_selected_sync(self):
        a, b, c = self.ids
        self.call("editAccounts", action="group", ids=[a, c], group="样品")
        for ids in ([], [a, "deleted"]):
            self.assertFalse(self.app.dispatch("editAccounts", {"action": "group", "ids": ids, "group": ""})["ok"])
            self.assertFalse(self.app.dispatch("refreshAllQuotas", {"ids": ids})["ok"])
        self.assertEqual([x.get("group") for x in self.call("snapshot")["accounts"]], ["样品", None, "样品"])
        self.inspect.return_value = {"status": "ok", "text": "Free plan\n25% used"}
        self.call("refreshAllQuotas", ids=[b, b])
        self.inspect.assert_called_once()
        self.assertEqual(self.inspect.call_args.args[0]["id"], b)

    def test_quota_errors_do_not_generate_fake_values(self):
        a = self.ids[0]
        for used in (90, 91):
            self.inspect.return_value = {"status": "ok", "text": f"Free plan\n{used}% used"}
            self.call("refreshQuota", id=a)
        self.inspect.return_value = {"status": "needsLogin"}
        for _ in range(2):
            self.call("refreshQuota", id=a)
        state = self.call("snapshot")
        self.assertEqual([p["used"] for p in state["accounts"][0]["quotaHistory"]], [91])
        self.assertEqual(len(state["notifications"]), 2)
        self.inspect.return_value = {"status": "ok", "text": "Free plan\n10% used"}
        self.call("refreshQuota", id=a)
        events = self.call("snapshot")["notifications"]
        self.assertEqual(len(events), 3)
        self.assertIn("恢复", events[0]["message"])
        self.call("notifications", id=events[0]["id"])
        self.assertEqual(len(self.call("notifications", clearRead=True)["notifications"]), 2)
        self.assertTrue(all(e["read"] for e in self.call("notifications")["notifications"]))
        self.assertFalse(self.call("deleteAccount", id=a)["notifications"])

    def test_history_window_and_event_limit(self):
        data = {}
        account = {"id": "x", "review": {"quotaUsed": 100}}
        for i in range(110):
            account["checkedQuotaAt"] = (datetime(2026, 1, 1, 12, tzinfo=timezone.utc) + timedelta(days=i)).isoformat()
            record_result(data, account, None, 0)
        self.assertEqual(len(account["quotaHistory"]), 30)
        self.assertEqual(len(data["notifications"]), 100)
