"""Coordinate account profile use and validate route ownership at commit time."""
from contextlib import contextmanager
from datetime import datetime, timezone
from threading import RLock

from backend.store import load, validate_workspace, write_json


def utc_now():
    return datetime.now(timezone.utc).isoformat()


class AccountRuntime:
    def __init__(self, data_dir):
        self.data_dir = data_dir
        self.lock = RLock()
        self._routes = {}

    def reserved(self, identifier):
        with self.lock:
            return identifier in self._routes

    @staticmethod
    def _route_key(workspace, identifier):
        account = workspace["accounts"].get(identifier)
        if account is None:
            return None
        proxy = workspace["proxies"].get(account["proxyId"], {})
        fields = ("scheme", "host", "port", "secret", "localDns", "dnsMode", "source", "revision", "unavailable")
        clash = proxy.get("scheme") == "clash"
        return (account["browser"], account.get("language"), account["proxyId"],
                workspace["browsers"].get(account["browser"]), tuple(proxy.get(key) for key in fields),
                proxy.get("name") if clash else None,
                workspace.get("clash", {}).get("core") if clash else None)

    @contextmanager
    def reserve(self, identifier):
        # A temporary probe owns the same profile as a visible WebView.
        with self.lock:
            if identifier in self._routes:
                raise ValueError("此账号正在启动或巡检，请稍后重试。")
            workspace = load(self.data_dir)
            account = workspace["accounts"][identifier]
            self._routes[identifier] = self._route_key(workspace, identifier)
        try:
            yield workspace, account
        finally:
            with self.lock:
                del self._routes[identifier]

    def require_route(self, workspace, identifier):
        if self._route_key(workspace, identifier) != self._routes[identifier]:
            raise ValueError("账号线路已变化或正在使用，请稍后重试。")

    def save(self, workspace):
        # Callers hold lock across their read/modify/write transaction.
        for identifier in self._routes:
            self.require_route(workspace, identifier)
        write_json(self.data_dir / "workspace.json", validate_workspace(workspace))
