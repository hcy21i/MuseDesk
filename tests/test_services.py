import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from backend.account_runtime import AccountRuntime
from backend.account_service import AccountService
from backend.proxy_service import ProxyService
from backend.quota_service import QuotaService
from backend.snapshot import SnapshotBuilder, SnapshotUpdate
from backend.store import load


class ServiceTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.runtime = AccountRuntime(self.root)
        self.accounts = AccountService(self.runtime, lambda _: False)
        self.proxies = ProxyService(self.runtime, self.accounts.active, lambda _: None)
        with self.runtime.lock:
            self.proxies.save_proxy({"name": "local", "endpoint": "localhost:8000"})
            self.pid = next(iter(load(self.root)["proxies"]))
            self.accounts.save({"name": "Alice", "browser": "edge", "proxyId": self.pid}, None)
            self.aid = next(iter(load(self.root)["accounts"]))

    def test_profile_ownership_crosses_service_boundaries_and_releases_on_error(self):
        with self.assertRaisesRegex(RuntimeError, "interrupted"):
            with self.runtime.reserve(self.aid):
                with self.runtime.lock:
                    with self.assertRaises(ValueError):
                        self.proxies.save_proxy({"id": self.pid, "name": "new", "endpoint": "localhost:8001"})
                    self.accounts.pin({"id": self.aid, "pinned": True})
                raise RuntimeError("interrupted")
        self.assertFalse(self.accounts.active(self.aid))
        with self.runtime.lock:
            self.proxies.save_proxy({"id": self.pid, "name": "new", "endpoint": "localhost:8001"})
        latest = load(self.root)
        self.assertEqual(latest["proxies"][self.pid]["port"], 8001)
        self.assertTrue(latest["accounts"][self.aid]["pinned"])

    def test_auto_quota_skips_reserved_profile_without_starting_probe(self):
        quotas = QuotaService(self.runtime, Mock())
        views = SimpleNamespace(sessions={}, inspect_quota=Mock())
        with self.runtime.reserve(self.aid):
            result = quotas.refresh(views, None, mode="auto")
        self.assertIsInstance(result, SnapshotUpdate)
        self.assertEqual(result, {})
        views.inspect_quota.assert_not_called()
        self.assertIsNone(quotas.progress)

    def test_snapshot_uses_live_views_and_never_exports_proxy_credentials(self):
        builder = SnapshotBuilder(self.root)
        config = load(self.root)
        config["proxies"][self.pid].update(secret="private", revision="internal")
        views = SimpleNamespace(active=self.aid, sessions={self.aid: {"unread": True}})
        flags = dict(has_password=True, interrupted=False, launcher_available=True, detected_core=None)
        with patch("backend.snapshot.browser_paths", return_value={"edge": ""}) as paths:
            first = builder.build(config, views, **flags)
            views.sessions.clear()
            views.active = None
            second = builder.build(config, views, **flags)
            paths.assert_called_once()
        self.assertTrue(first["accounts"][0]["unread"])
        self.assertFalse(second["accounts"][0]["embedded"])
        self.assertIsNone(second["activeEmbedded"])
        proxy = first["proxies"][0]
        self.assertTrue(proxy["authenticated"])
        self.assertEqual(proxy["assignedTo"], "Alice")
        self.assertNotIn("secret", proxy)
        self.assertNotIn("revision", proxy)
        self.assertEqual(config["proxies"][self.pid]["secret"], "private")
