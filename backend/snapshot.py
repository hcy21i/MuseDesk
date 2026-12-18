"""Build the bridge response from persisted settings and live desktop state."""
from pathlib import Path
from threading import RLock
from time import monotonic

from backend import updates, window_layout
from backend.browser import browser_paths, running
from backend.clash import clash_source_key, verge_profiles
from backend.skills import list_skills
from backend.store import load


class SnapshotUpdate(dict):
    """Extra response fields to merge after releasing the configuration lock."""


class SnapshotBuilder:
    def __init__(self, data_dir):
        self.data_dir = data_dir
        self._browser_cache = None

    def build(self, workspace, views, *, has_password, interrupted, launcher_available, detected_core):
        config = self.configuration(workspace, detected_core)
        live = self.live(config, views, has_password, interrupted, launcher_available)
        return {**config, **live, "skills": list_skills(self.data_dir),
                "accounts": [dict(account, **self.account_state(account["id"], views))
                             for account in config["accounts"]]}

    def account_state(self, identifier, views):
        session = views.sessions.get(identifier) if views else None
        return {
            "running": running(self.data_dir, identifier) is not None,
            "floating": bool(session and session.get("window")),
            "combined": bool(session and session.get("groupForm")),
            "unread": bool(session and session.get("unread")),
            "embedded": session is not None,
            "suspended": bool(session and session.get("suspended")),
        }

    @staticmethod
    def live(config, views, has_password, interrupted, launcher_available):
        ui = config["ui"]
        return {
            "hasPassword": has_password,
            "interrupted": interrupted,
            "launcherAvailable": launcher_available,
            "activeEmbedded": views.active if views else None,
            "ui": {**ui, "railCollapsed": bool(getattr(views, "rail_collapsed", ui["railCollapsed"]))},
        }

    def configuration(self, workspace, detected_core):
        assigned_map = {}
        for account in workspace["accounts"].values():
            if pid := account.get("proxyId"):
                assigned_map.setdefault(pid, []).append(account["name"])
        assigned_to = {
            pid: (f"{names[0]} 等 {len(names)} 个" if len(names) > 1 else names[0])
            for pid, names in assigned_map.items()
        }
        allow_shared = bool(workspace.get("allowSharedExit", False))
        clash = workspace.get("clash", {})
        core = clash.get("core") or detected_core
        sources = clash.get("sources") or {}
        profile_names = {}
        if any(not entry.get("label") for entry in sources.values()):
            profile_names = {clash_source_key(item["path"]): item["name"] for item in verge_profiles()}
        proxy_source_keys = {source: clash_source_key(source) for source in {
            proxy["source"] for proxy in workspace["proxies"].values()
            if proxy["scheme"] == "clash" and proxy.get("source")
        }}
        counts = {}
        for proxy in workspace["proxies"].values():
            if proxy.get("scheme") == "clash" and (src := proxy.get("source")):
                key = proxy_source_keys[src]
                counts[key] = counts.get(key, 0) + 1
        source_list = [
            {
                "path": entry["path"],
                "label": entry.get("label") or profile_names.get(key) or Path(entry["path"]).name,
                "filter": entry.get("filter", ""),
                "exclude": entry.get("exclude", ""),
                "count": counts.get(key, 0),
            }
            for key, entry in sources.items()
        ]
        source_labels = {key: item["label"] for key, item in zip(sources, source_list)}
        raw_ui = workspace.get("ui") if isinstance(workspace.get("ui"), dict) else {}
        theme = raw_ui.get("theme") if raw_ui.get("theme") in {"system", "light", "dark"} else "system"
        rail_collapsed = bool(raw_ui.get("railCollapsed", True))
        account_view = raw_ui.get("accountView") if raw_ui.get("accountView") in {"grid", "list"} else "grid"
        return {
            "notifications": workspace.get("notifications", []),
            "projects": workspace.get("projects", []),
            "guided": raw_ui.get("guided", bool(workspace["accounts"])) is True,
            "dataPath": str(self.data_dir),
            "favorites": workspace.get("favorites", []),
            "bookmarks": workspace.get("bookmarks", []),
            "files": workspace.get("files", []),
            "version": updates.VERSION,
            "compact": raw_ui.get("compact") is True,
            "allowSharedExit": allow_shared,
            "ui": {"autoQuota": raw_ui.get("autoQuota") is not False,
                   "autoUpdate": raw_ui.get("autoUpdate") is not False, "theme": theme, "railCollapsed": rail_collapsed, "accountView": account_view,
                   "performanceMode": window_layout.performance_mode(raw_ui),
                   **({"windowSize": raw_ui["windowSize"]} if "windowSize" in raw_ui else {}),
                   "singleAccountMode": window_layout.performance_mode(raw_ui) == "eco"},
            "clash": {"source": clash.get("source", ""), "core": core if core and Path(core).is_file() else "",
                      "filter": clash.get("filter", ""), "exclude": clash.get("exclude", ""),
                      "sources": source_list},
            "accounts": list(workspace["accounts"].values()),
            "proxies": [
                {**{key: value for key, value in proxy.items() if key not in {"secret", "revision"}},
                 "authenticated": bool(proxy.get("secret")),
                 "assignedTo": assigned_to.get(proxy["id"]),
                 "assignedCount": len(assigned_map.get(proxy["id"], [])),
                 **({"sourceLabel": (source_labels.get(proxy_source_keys[proxy["source"]]) or Path(proxy["source"]).name)
                                    if proxy.get("source") else ""}
                    if proxy.get("scheme") == "clash" else {})}
                for proxy in workspace["proxies"].values()
            ],
            "browsers": [
                {"kind": kind, "path": path, "available": bool(path and Path(path).is_file()),
                 "custom": workspace["browsers"].get(kind, "")}
                for kind, path in self.browser_paths(workspace).items()
            ],
        }

    def browser_paths(self, workspace):
        settings = workspace["browsers"]
        now = monotonic()
        cached = self._browser_cache
        if cached is None or cached[0] != settings or now >= cached[1]:
            cached = (settings.copy(), now + 30, browser_paths(workspace))
            self._browser_cache = cached
        return cached[2]


class SnapshotFeed:
    """Keep the latest value and change revision, never a per-client history."""

    def __init__(self, builder, runtime):
        self.builder = builder
        self.runtime = runtime
        self._lock = RLock()
        self._signature = None
        self._config = None
        self._skills = None
        self._recheck = 0
        self._revision = 0
        self._fields = {}
        self._changed = {}
        self._accounts = {}
        self._account_list = None
        self._account_changed = {}
        self._states = {}
        self._state_changed = {}
        self._order_changed = 0

    def invalidate_skills(self):
        with self._lock:
            self._skills = None

    def _read_config(self, core, force):
        # Track both atomic replacements and in-place edits by external tools.
        path = self.runtime.data_dir / "workspace.json"
        with self.runtime.lock:
            try:
                stat = path.stat()
                signature = (stat.st_ino, stat.st_mtime_ns, stat.st_size, core)
            except FileNotFoundError:
                signature = None
            if not force and signature is not None and signature == self._signature:
                return
            workspace = load(self.runtime.data_dir)
        self._config = self.builder.configuration(workspace, core)
        self._signature = signature

    def read(self, views, *, has_password, interrupted, launcher_available, detected_core,
             since=None, force=False):
        with self._lock:
            now = monotonic()
            recheck = force or now >= self._recheck
            self._read_config(detected_core, recheck)
            if recheck or self._skills is None:
                self._skills = list_skills(self.runtime.data_dir)
            if recheck:
                self._recheck = now + 60
            fields = dict(self._config)
            accounts = fields.pop("accounts")
            fields.update(self.builder.live(self._config, views, has_password, interrupted, launcher_available))
            fields["skills"] = self._skills
            self._update(fields, accounts, views)
            if since is None:
                return self._full()
            if type(since) is not int or not 0 < since <= self._revision:
                return {"snapshot": self._full()}
            changes = {k: v for k, v in self._fields.items() if self._changed[k] > since}
            reply = {"syncRevision": self._revision, "changes": changes}
            if self._order_changed > since:
                changes["accounts"] = self._records()
            else:
                updated = [self._record(key) for key, rev in self._account_changed.items() if rev > since]
                if updated:
                    reply["updatedAccounts"] = updated
                states = {key: self._states[key] for key, rev in self._state_changed.items()
                          if rev > since and self._account_changed[key] <= since}
                if states:
                    reply["states"] = states
            return reply

    def _record(self, key):
        return {**self._accounts[key], **self._states[key]}

    def _records(self):
        return [self._record(key) for key in self._accounts]

    def _full(self):
        return {**self._fields, "accounts": self._records(), "syncRevision": self._revision}

    def _update(self, fields, accounts, views):
        revision = self._revision + 1
        for key, value in fields.items():
            if key not in self._fields or self._fields[key] != value:
                self._changed[key] = revision
                self._revision = revision
        self._fields = fields

        if self._account_list is not accounts:
            current = {a["id"]: a for a in accounts}
            if list(current) != list(self._accounts):
                self._order_changed = self._revision = revision
                self._account_changed = {key: revision for key in current}
                self._states.clear()
                self._state_changed.clear()
            else:
                for key, account in current.items():
                    if self._accounts[key] != account:
                        self._account_changed[key] = self._revision = revision
            self._accounts = current
            self._account_list = accounts

        for key in self._accounts:
            state = self.builder.account_state(key, views)
            if self._states.get(key) != state:
                self._states[key] = state
                self._state_changed[key] = self._revision = revision
