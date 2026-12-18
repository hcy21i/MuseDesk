"""Account settings, proxy allocation and launch exit policy."""
from ipaddress import ip_address
from uuid import uuid4

from backend.account_runtime import utc_now
from backend.snapshot import SnapshotUpdate
from backend.store import BROWSERS, LANGUAGES, load


class ExitChanged(ValueError):
    def __init__(self, expected, observed):
        super().__init__(f"出口 IP 已从 {expected} 变为 {observed}。请确认代理线路后再打开。")
        self.observed = observed


def normalized_ip(value):
    try:
        address = ip_address(value)
    except ValueError:
        return None
    return str(getattr(address, "ipv4_mapped", None) or address)


class AccountService:
    def __init__(self, runtime, has_window):
        self.runtime = runtime
        self.data_dir = runtime.data_dir
        self.has_window = has_window

    def active(self, identifier):
        return self.runtime.reserved(identifier) or self.has_window(identifier)

    def record_exit(self, workspace, account, accepted, observed):
        if not workspace.get("allowSharedExit", False):
            for other in workspace["accounts"].values():
                if other["id"] != account["id"] and self._expected_exit(workspace, other) == observed:
                    raise ValueError(
                        f"出口 IP {observed} 已登记给账号「{other['name']}」，已暂停开号。"
                        "如需多账号共用出口，可在「IP 与代理池」开启「允许共用出口 IP」。"
                    )
        expected = self._expected_exit(workspace, account)
        if expected and expected != observed:
            if self.has_window(account["id"]):
                raise ValueError(f"出口 IP 已从 {expected} 变为 {observed}。请先关闭此账号的其他窗口再确认。")
            if accepted != observed:
                raise ExitChanged(expected, observed)
        # Only reconcile the cached proxy result after all exit checks passed.
        proxy = workspace["proxies"].get(account.get("proxyId"))
        refresh_proxy = proxy is not None and (proxy.get("exitIp") != observed or proxy.get("exitError"))
        if refresh_proxy:
            proxy.update(exitIp=observed, checkedAt=utc_now())
            proxy.pop("exitError", None)
            proxy.pop("latencyMs", None)
        if refresh_proxy or account.get("launchExitIp") != observed:
            account["launchExitIp"] = observed
            self.runtime.save(workspace)

    @staticmethod
    def _expected_exit(workspace, account):
        proxy = workspace["proxies"].get(account["proxyId"], {})
        historical = proxy.get("exitIp") if not proxy.get("exitError") and not proxy.get("unavailable") else None
        return normalized_ip(account.get("launchExitIp") or historical)

    def bind_proxy(self, payload, views):
        workspace = load(self.data_dir)
        account = workspace["accounts"][payload["id"]]
        proxy = workspace["proxies"][payload["proxyId"]]
        if not proxy.get("exitIp") or proxy.get("exitError") or proxy.get("unavailable") or (proxy.get("museCheck") or {}).get("ok") is False:
            raise ValueError("请先检测节点出口。")
        if payload.get("exitIp", proxy["exitIp"]) != proxy["exitIp"]:
            raise ValueError("节点出口已变化，请重新选择。")
        if account.get("proxyId") != payload.get("previous"):
            raise ValueError("账号绑定已变化，请重新选择。")
        return self.save({**account, "proxyId": proxy["id"]}, views)

    def pin(self, payload):
        workspace = load(self.data_dir)
        account = workspace["accounts"][payload["id"]]
        if payload.get("pinned") is True:
            account["pinned"] = True
        else:
            account.pop("pinned", None)
        self.runtime.save(workspace)
        return SnapshotUpdate()

    def save(self, payload, views):
        workspace = load(self.data_dir)
        account_id = payload.get("id") or uuid4().hex
        previous = workspace["accounts"][account_id] if payload.get("id") else None
        name, note = payload["name"].strip(), payload.get("note", "").strip()
        kind, proxy_id = payload["browser"], payload.get("proxyId") or None
        language = (payload.get("language") or "").strip()
        group = payload.get("group", previous.get("group", "") if previous else "").strip()
        pinned = payload.get("pinned", previous.get("pinned", False) if previous else False)
        if not name or len(name) > 48 or len(note) > 120 or kind not in BROWSERS:
            raise ValueError("账号名最多 48 字，备注最多 120 字，请选择浏览器。")
        if len(group) > 24 or type(pinned) is not bool:
            raise ValueError("分组名称最多 24 字，请检查置顶设置。")
        if language not in LANGUAGES:
            raise ValueError("请选择有效的浏览器语言。")
        if payload.get("autoProxy") is True:
            proxy_id = self._fastest_available_proxy(workspace, account_id)
        if proxy_id and proxy_id not in workspace["proxies"]:
            raise ValueError("代理不存在，请重新选择。")
        if proxy_id and workspace["proxies"][proxy_id].get("unavailable") and (
            not previous or previous["proxyId"] != proxy_id
        ):
            raise ValueError("该 Clash 节点已不可用，请选择其他节点。")
        allow_shared = bool(workspace.get("allowSharedExit", False))
        if proxy_id and not allow_shared and any(
            record["proxyId"] == proxy_id and record["id"] != account_id
            for record in workspace["accounts"].values()
        ):
            raise ValueError("此代理已绑定其他账号。")
        if proxy_id and not allow_shared and (not previous or previous["proxyId"] != proxy_id):
            exit_ip = self._expected_exit(workspace, {"proxyId": proxy_id})
            if exit_ip and any(
                other["id"] != account_id and self._expected_exit(workspace, other) == exit_ip
                for other in workspace["accounts"].values()
            ):
                raise ValueError("该节点的出口 IP 已被其他账号使用。请选择不同出口，或开启「允许共用出口 IP」。")
        if previous and self.active(account_id):
            if (kind, proxy_id, language) != (previous["browser"], previous["proxyId"], previous.get("language", "")):
                raise ValueError("请先关闭该账号的窗口，再切换浏览器、代理或语言。")
        account = {
            **(previous or {}),
            "id": account_id, "name": name, "note": note, "browser": kind, "proxyId": proxy_id,
        }
        avatar = payload.get("avatar", account.get("avatar", "")).strip()
        if len(avatar) > 4:
            raise ValueError("头像最多支持 4 个字符。")
        if avatar:
            account["avatar"] = avatar
        else:
            account.pop("avatar", None)
        if group:
            account["group"] = group
        else:
            account.pop("group", None)
        if pinned:
            account["pinned"] = True
        else:
            account.pop("pinned", None)
        if language:
            account["language"] = language
        else:
            account.pop("language", None)
        if previous and previous["proxyId"] != proxy_id:
            account.pop("launchExitIp", None)
        workspace["accounts"][account_id] = account
        self.runtime.save(workspace)
        if previous and views and views.sessions.get(account_id, {}).get("window"):
            views.refresh_titles(workspace["accounts"])
        return SnapshotUpdate()

    def _fastest_available_proxy(self, workspace, account_id):
        other_accounts = [item for item in workspace["accounts"].values() if item["id"] != account_id]
        assigned = {item["proxyId"] for item in workspace["accounts"].values()}
        used_exits = {None, *(self._expected_exit(workspace, item) for item in other_accounts)}
        used_exits.update(normalized_ip(workspace["proxies"].get(item["proxyId"], {}).get("exitIp"))
                          for item in other_accounts)
        candidates = []
        for proxy in workspace["proxies"].values():
            latency = proxy.get("latencyMs")
            if (proxy["id"] not in assigned and normalized_ip(proxy.get("exitIp")) not in used_exits
                    and not proxy.get("unavailable") and not proxy.get("exitError")
                    and (proxy.get("museCheck") or {}).get("ok") is not False
                    and type(latency) is int and latency >= 0):
                candidates.append(proxy)
        best = min(candidates, key=lambda proxy: proxy["latencyMs"], default=None)
        if best is not None:
            return best["id"]
        if not workspace.get("allowSharedExit", False):
            raise ValueError("没有已测速、未绑定且出口不重复的可用节点。请先到代理池检测出口，或在代理池开启「允许共用出口 IP」。")

        proxy_counts = {}
        exit_counts = {}
        for item in other_accounts:
            pid = item.get("proxyId")
            if pid:
                proxy_counts[pid] = proxy_counts.get(pid, 0) + 1
            ip = self._expected_exit(workspace, item) or normalized_ip(
                workspace["proxies"].get(pid, {}).get("exitIp")
            )
            if ip:
                exit_counts[ip] = exit_counts.get(ip, 0) + 1
        shared_candidates = [
            proxy for proxy in workspace["proxies"].values()
            if not proxy.get("unavailable") and not proxy.get("exitError")
            and (proxy.get("museCheck") or {}).get("ok") is not False
            and type(proxy.get("latencyMs")) is int and proxy["latencyMs"] >= 0
        ]
        best = min(
            shared_candidates,
            key=lambda proxy: (
                exit_counts.get(normalized_ip(proxy.get("exitIp")), 0),
                proxy_counts.get(proxy["id"], 0),
                proxy["latencyMs"],
            ),
            default=None,
        )
        if best is None:
            raise ValueError("没有已测速的可用节点。请先到代理池检测出口。")
        return best["id"]
