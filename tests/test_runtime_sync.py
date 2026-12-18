import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from backend.store import load, write_json
from backend.workspace import Workspace


class RuntimeSyncTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.app = Workspace(self.root)
        self.probe = Mock(return_value={"status": "ok", "text": "Free plan\n25% used"})
        self.views = SimpleNamespace(active=None, sessions={}, inspect_quota=self.probe)
        self.app._account_views = self.views
        self.a = self.call("saveAccount", name="A", browser="edge")["accounts"][0]["id"]
        self.b = self.call("saveAccount", name="B", browser="edge")["accounts"][1]["id"]
        self.initial = self.call("snapshot")
        self.rev = self.initial["syncRevision"]

    def call(self, command, **payload):
        reply = self.app.dispatch(command, payload)
        self.assertTrue(reply["ok"], reply)
        return reply["data"]

    def test_idle_polls_skip_configuration_and_skill_reads(self):
        with patch("backend.snapshot.load") as config, patch("backend.snapshot.list_skills") as skills, \
                patch.object(self.app.snapshots, "configuration") as assemble:
            for _ in range(4):
                result = self.call("runtimeState", since=self.rev)
                self.assertEqual(result, {"syncRevision": self.rev, "changes": {}})
            config.assert_not_called()
            skills.assert_not_called()
            assemble.assert_not_called()

    def test_live_state_only_and_closed_session_clears_flags(self):
        self.views.active = self.a
        self.views.sessions[self.a] = {"window": object(), "unread": True}
        self.views.rail_collapsed = False
        change = self.call("runtimeState", since=self.rev)
        self.assertEqual(set(change["changes"]), {"activeEmbedded", "ui"})
        self.assertFalse(change["changes"]["ui"]["railCollapsed"])
        self.assertEqual(list(change["states"]), [self.a])
        self.assertTrue(change["states"][self.a]["unread"])
        self.assertNotIn("name", change["states"][self.a])
        self.views.active = None
        self.views.sessions.clear()
        with patch("backend.snapshot.running", side_effect=lambda _, key: 42 if key == self.b else None):
            change = self.call("runtimeState", since=change["syncRevision"])
        self.assertTrue(change["states"][self.b]["running"])
        self.assertFalse(any(change["states"][self.a].values()))
        self.assertIsNone(change["changes"]["activeEmbedded"])

    def test_missed_updates_merge_and_new_order_replaces_accounts(self):
        self.call("pinAccount", id=self.a, pinned=True)
        self.call("saveAccountReview", id=self.b, sessionState="signedIn", quotaUsed=54)
        self.call("saveUi", theme="dark")
        self.views.sessions[self.b] = {"suspended": True}
        diff = self.call("runtimeState", since=self.rev)
        self.assertEqual(set(diff["changes"]), {"ui"})
        self.assertEqual(diff["changes"]["ui"]["theme"], "dark")
        updates = {a["id"]: a for a in diff["updatedAccounts"]}
        self.assertTrue(updates[self.a]["pinned"])
        self.assertTrue(updates[self.b]["suspended"])
        self.assertEqual(updates[self.b]["review"]["quotaUsed"], 54)
        self.call("pinAccount", id=self.a, pinned=False)
        self.call("editAccounts", action="move", ids=[self.b], target=self.a)
        order = self.call("runtimeState", since=diff["syncRevision"])
        self.assertEqual([a["id"] for a in order["changes"]["accounts"]], [self.b, self.a])
        self.call("deleteAccount", id=self.a)
        deletion = self.call("runtimeState", since=order["syncRevision"])
        self.assertEqual([a["id"] for a in deletion["changes"]["accounts"]], [self.b])
        self.assertNotIn("states", deletion)

    def test_invalid_baseline_and_changed_config_recover_without_leaking_credentials(self):
        self.call("saveProxy", name="test", endpoint="http://user:private@localhost:8080")
        delta = self.call("runtimeState", since=self.rev)
        self.assertTrue(delta["changes"]["proxies"][0]["authenticated"])
        self.assertNotIn("secret", json.dumps(delta))
        self.assertNotIn("private", json.dumps(delta))
        for since in (0, -1, 999999, "invalid"):
            self.assertIn("accounts", self.call("runtimeState", since=since)["snapshot"])
        config = load(self.root)
        config["accounts"][self.a]["note"] = "outside edit"
        write_json(self.root / "workspace.json", config)
        reply = self.call("runtimeState", since=delta["syncRevision"])
        self.assertEqual(reply["updatedAccounts"][0]["note"], "outside edit")
        (self.root / "workspace.json").write_bytes(b"{")
        self.assertFalse(self.app.dispatch("runtimeState", {"since": self.rev})["ok"])

    def test_skill_mutation_and_periodic_external_recheck(self):
        with patch("backend.snapshot.monotonic", return_value=100) as clock:
            self.call("snapshot")
            result = self.call("saveSkill", name="Example", body="Original")
            skill = result["skills"][0]
            self.assertEqual(self.call("runtimeState", since=self.rev)["changes"]["skills"], [skill])
            Path(skill["path"]).write_text("Updated externally", encoding="utf-8")
            clock.return_value = 161
            delta = self.call("runtimeState", since=result["syncRevision"])
            self.assertIn("Updated externally", delta["changes"]["skills"][0]["preview"])

    def test_automatic_probe_updates_one_due_account_without_full_snapshot(self):
        self.views.sessions[self.a] = {}
        with patch.object(self.app.feed, "read", side_effect=AssertionError("full snapshot")):
            result = self.call("scheduleQuota")
        self.assertIn("notice", result)
        delta = self.call("runtimeState", since=self.rev)
        self.assertEqual([a["id"] for a in delta["updatedAccounts"]], [self.b])
        self.assertEqual(delta["updatedAccounts"][0]["review"]["quotaUsed"], 25)
        self.call("scheduleQuota")
        self.probe.assert_called_once()

    def test_schedule_waits_for_nearest_due_account_and_respects_legacy_pause(self):
        data = load(self.root)
        now = datetime.now(timezone.utc)
        for key, minutes in ((self.a, 10), (self.b, 45)):
            data["accounts"][key]["checkedQuotaAt"] = (now - timedelta(minutes=minutes)).isoformat()
        self.app._save(data)
        delay = self.call("scheduleQuota")["retryAfter"]
        self.assertAlmostEqual(delay, 900, delta=3)
        self.call("cancelQuotaRefresh")
        self.call("saveAccount", name="new", browser="edge")
        self.call("refreshAllQuotas", mode="auto")
        self.probe.assert_not_called()

    def test_automatic_probe_guards_and_manual_override_during_pause(self):
        self.app.interrupted = True
        self.call("scheduleQuota")
        self.app.interrupted = False
        self.views.active = self.a
        self.call("scheduleQuota")
        self.views.active = None
        self.call("saveUi", autoQuota=False)
        self.call("scheduleQuota")
        self.call("saveUi", autoQuota=True)
        self.app.access.locked = True
        self.assertFalse(self.app.dispatch("scheduleQuota")["ok"])
        self.assertFalse(self.app.dispatch("runtimeState", {"since": self.rev})["ok"])
        self.app.access.locked = False
        with patch("backend.quota_service.monotonic", return_value=100) as clock:
            self.call("cancelQuotaRefresh")
            clock.return_value = 3699
            self.call("scheduleQuota")
            self.probe.assert_not_called()
            self.call("refreshQuota", id=self.a)
            clock.return_value = 3701
            self.call("scheduleQuota")
            self.assertEqual(self.probe.call_count, 2)

    def test_automatic_probe_can_be_cancelled_without_blocking_edits(self):
        def inspect(*args, cancel_event, **kwargs):
            self.assertEqual(self.call("quotaProgress")["current"], "A")
            self.call("pinAccount", id=self.b, pinned=True)
            self.call("scheduleQuota")
            self.call("cancelQuotaRefresh")
            self.assertTrue(cancel_event.is_set())
            raise InterruptedError

        self.probe.side_effect = inspect
        result = self.call("scheduleQuota")
        self.assertIn("停止", result["notice"])
        self.assertIsNone(self.call("quotaProgress"))
        self.assertTrue(load(self.root)["accounts"][self.b]["pinned"])
        self.probe.assert_called_once()
