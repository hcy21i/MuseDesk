"""Proxy inventory, Clash subscription merges and independent connectivity checks."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from copy import deepcopy
from http.client import HTTPException
from pathlib import Path
from ssl import SSLError
from urllib.parse import urlsplit
from uuid import NAMESPACE_URL, uuid4, uuid5

from backend.account_runtime import utc_now
from backend.clash import CORE_NAMES, clash_source_key, detect_core, node_revision, read_configuration, verge_profiles
from backend.browser import MUSE_URL
from backend.proxy import ExitCheckError, SOCKS_ERRORS, SocksFailure, check_exit, check_https_port, dns_mode, proxy_port
from backend.proxy_diagnostics import diagnose
from backend.snapshot import SnapshotUpdate
from backend.store import load, proxy_endpoint, seal


class ProxyService:
    def __init__(self, runtime, account_active, choose_clash_file):
        self.runtime = runtime
        self.data_dir = runtime.data_dir
        self.lock = runtime.lock
        self.account_active = account_active
        self.choose_clash_file = choose_clash_file
        self.detected_core = detect_core()
        self.progress = None

    def import_clash(self, payload):
        source = payload.get("profile")
        label = ""
        if source:
            match = next((item for item in verge_profiles() if item["path"] == source), None)
            if not match:
                raise ValueError("找不到这个 Clash Verge 订阅，请刷新列表后重试。")
            path = Path(source)
            label = match["name"]
        else:
            path = self.choose_clash_file("yaml") if self.choose_clash_file else None
            if path:
                label = next((item["name"] for item in verge_profiles()
                              if clash_source_key(item["path"]) == clash_source_key(path)), path.stem)
        if not path:
            return "已取消导入。"
        return self._refresh_clash(load(self.data_dir), path, payload.get("filter", "").strip(),
                                   payload.get("exclude", "").strip(), restore_hidden=True, label=label)

    def sync_clash(self, payload):
        workspace = load(self.data_dir)
        clash = workspace.get("clash", {})
        sources = clash.get("sources") or {}
        if not sources:
            raise ValueError("请先导入 Clash YAML。")
        target = payload.get("source")
        if target:
            key = clash_source_key(target)
            if key not in sources:
                raise ValueError("找不到要同步的订阅。")
            entry = sources[key]
            return self._refresh_clash(
                workspace, Path(entry["path"]),
                payload.get("filter", entry.get("filter", "")).strip(),
                payload.get("exclude", entry.get("exclude", "")).strip(),
                label=entry.get("label", ""),
            )
        if len(sources) == 1:
            entry = next(iter(sources.values()))
            return self._refresh_clash(
                workspace, Path(entry["path"]),
                payload.get("filter", entry.get("filter", "")).strip(),
                payload.get("exclude", entry.get("exclude", "")).strip(),
                label=entry.get("label", ""),
            )
        original = deepcopy(workspace)
        total_imported = 0
        totals = {"duplicates": 0, "skipped": 0, "missingProviders": 0}
        for entry in list(sources.values()):
            imported, stats = self._refresh_clash(
                workspace, Path(entry["path"]),
                entry.get("filter", ""), entry.get("exclude", ""),
                label=entry.get("label", ""), save=False,
            )
            total_imported += imported
            for stat_key in totals:
                totals[stat_key] += stats[stat_key]
        self._commit_clash(original, workspace)
        summary = f"已同步 {len(sources)} 份订阅，共加载 {total_imported} 个节点"
        for stat_key, stat_label in (("duplicates", "重名"), ("skipped", "无效或说明项"), ("missingProviders", "未读取的代理集合")):
            if totals[stat_key]:
                summary += f"，{stat_label} {totals[stat_key]} 项"
        return SnapshotUpdate(notice=summary + "。")

    def _commit_clash(self, original, updated):
        # YAML parsing can take time. Only merge if the subscription inputs still match.
        def bindings(data):
            return {a["proxyId"] for a in data["accounts"].values() if a["proxyId"]}

        with self.lock:
            latest = load(self.data_dir)
            if (latest.get("clash") != original.get("clash") or latest["proxies"] != original["proxies"]
                    or bindings(latest) != bindings(original)):
                raise ValueError("同步期间代理或绑定已变更，请重新同步。")
            latest.update(clash=updated["clash"], proxies=updated["proxies"])
            self.runtime.save(latest)

    def _refresh_clash(self, workspace, path, name_filter, exclude_filter, restore_hidden=False, label="", save=True):
        path = path.resolve()
        nodes, groups, visible, stats = read_configuration(path, name_filter, exclude_filter)
        if save:
            original = deepcopy(workspace)
        clash = workspace.setdefault("clash", {})
        sources = clash.setdefault("sources", {})
        hidden = clash.setdefault("hiddenBySource", {})
        source_key = str(path).casefold()
        if restore_hidden:
            hidden.pop(source_key, None)
        excluded = set(hidden.get(source_key, []))
        proxies = {
            key: proxy for key, proxy in workspace["proxies"].items()
            if proxy["scheme"] != "clash" or clash_source_key(proxy.get("source") or clash.get("source", "")) != source_key
        }
        bound = {account["proxyId"] for account in workspace["accounts"].values() if account["proxyId"]}
        visible = set(visible)
        imported = 0
        for name in nodes:
            identifier = uuid5(NAMESPACE_URL, f"{source_key}\n{name}").hex
            if identifier not in bound and (name not in visible or identifier in excluded):
                continue
            revision = node_revision(nodes, groups, name)
            previous = workspace["proxies"].get(identifier, {})
            retained = previous if revision and previous.get("revision", revision) == revision and not previous.get("unavailable") else {}
            proxies[identifier] = {
                **retained, "id": identifier, "scheme": "clash", "name": name, "source": str(path),
                "exitIp": retained.get("exitIp"), "checkedAt": retained.get("checkedAt"),
                "revision": revision, "unavailable": revision is None,
            }
            imported += 1
        for account in workspace["accounts"].values():
            identifier = account["proxyId"]
            if identifier and identifier not in proxies:
                previous = workspace["proxies"][identifier]
                proxies[identifier] = {**previous, "unavailable": True}
        workspace["proxies"] = proxies
        prev_entry = sources.get(source_key, {})
        sources[source_key] = {
            "path": str(path),
            "label": label or prev_entry.get("label") or path.stem,
            "filter": name_filter,
            "exclude": exclude_filter,
        }
        clash["source"] = str(path)
        clash["filter"] = name_filter
        clash["exclude"] = exclude_filter
        if not clash.get("core"):
            self.detected_core = detect_core()
        if not save:
            return imported, stats
        self._commit_clash(original, workspace)
        summary = f"已加载 {imported} 个节点"
        for key, stat_label in (("duplicates", "重名"), ("skipped", "无效或说明项"), ("missingProviders", "未读取的代理集合")):
            if stats[key]:
                summary += f"，{stat_label} {stats[key]} 项"
        return SnapshotUpdate(notice=summary + "。")

    def remove_clash_source(self, payload):
        source = (payload.get("source") or "").strip()
        if not source:
            raise ValueError("请选择要移除的订阅。")
        source_key = clash_source_key(source)
        workspace = load(self.data_dir)
        clash = workspace.get("clash", {})
        sources = clash.get("sources") or {}
        if source_key not in sources:
            raise ValueError("找不到该订阅。")
        target_ids = [
            identifier for identifier, proxy in workspace["proxies"].items()
            if proxy["scheme"] == "clash" and clash_source_key(proxy.get("source") or clash.get("source", "")) == source_key
        ]
        bound = {account["proxyId"] for account in workspace["accounts"].values() if account["proxyId"]}
        if any(identifier in bound for identifier in target_ids):
            raise ValueError("该订阅下仍有已绑定账号，请先在账号设置里解绑。")
        for identifier in target_ids:
            workspace["proxies"].pop(identifier, None)
        sources.pop(source_key, None)
        (clash.get("hiddenBySource") or {}).pop(source_key, None)
        if sources:
            first = next(iter(sources.values()))
            clash["source"] = first["path"]
            clash["filter"] = first.get("filter", "")
            clash["exclude"] = first.get("exclude", "")
        else:
            clash["source"] = ""
            clash["filter"] = ""
            clash["exclude"] = ""
        self.runtime.save(workspace)
        return SnapshotUpdate(notice=f"已移除订阅及 {len(target_ids)} 条未绑定节点。")

    def select_mihomo(self, _):
        path = self.choose_clash_file("exe") if self.choose_clash_file else None
        if not path:
            return "已取消选择。"
        if not path.is_file() or path.name.lower() not in CORE_NAMES:
            raise ValueError("请选择 verge-mihomo.exe、verge-mihomo-alpha.exe 或 mihomo.exe。")
        with self.lock:
            workspace = load(self.data_dir)
            workspace.setdefault("clash", {})["core"] = str(path)
            self.runtime.save(workspace)
        return SnapshotUpdate()

    def save_proxy(self, payload):
        workspace = load(self.data_dir)
        proxy_id = payload.get("id") or uuid4().hex
        previous = workspace["proxies"][proxy_id] if payload.get("id") else None
        if previous and previous["scheme"] == "clash":
            raise ValueError("Clash 节点请在源 YAML 中更新，再同步。")
        name, endpoint = payload["name"].strip(), payload.get("endpoint", "").strip()
        if not name or len(name) > 48:
            raise ValueError("请填写代理名称，最多 48 字。")
        mode = payload.get("dnsMode", dns_mode(previous) if previous else "auto")
        if "localDns" in payload:
            if type(payload["localDns"]) is not bool:
                raise ValueError("请选择 DNS 解析方式。")
            mode = "local" if payload["localDns"] else "remote"
        if mode not in ("local", "remote", "auto"):
            raise ValueError("请选择 DNS 解析方式。")
        dns_changed = previous and previous["scheme"] == "socks5h" and mode != dns_mode(previous)
        if endpoint or dns_changed:
            if any(
                account["proxyId"] == proxy_id and self.account_active(account["id"])
                for account in workspace["accounts"].values()
            ):
                raise ValueError("请先关闭使用此代理的浏览器窗口。")
        if endpoint:
            fields, credentials = proxy_endpoint(endpoint, payload.get("defaultScheme", "http"))
            record = {**fields, "secret": seal(credentials), "exitIp": None, "checkedAt": None}
        elif dns_changed:
            record = {key: previous[key] for key in ("host", "port", "scheme", "secret")}
            record.update(exitIp=None, checkedAt=None)
        elif previous:
            record = previous
        else:
            raise ValueError("请填写代理地址。")
        if record["scheme"] == "socks5h" and (endpoint or dns_changed):
            record["dnsMode"] = mode
        workspace["proxies"][proxy_id] = {**record, "id": proxy_id, "name": name}
        self.runtime.save(workspace)
        return SnapshotUpdate()

    def delete_proxy(self, payload):
        proxy_id = payload["id"]
        workspace = load(self.data_dir)
        if any(account["proxyId"] == proxy_id for account in workspace["accounts"].values()):
            raise ValueError("请先在账号设置里解绑此代理。")
        self._remove_proxy_record(workspace, proxy_id)
        self.runtime.save(workspace)
        return SnapshotUpdate()

    @staticmethod
    def _remove_proxy_record(workspace, proxy_id):
        proxy = workspace["proxies"].pop(proxy_id)
        if proxy["scheme"] == "clash":
            clash = workspace.setdefault("clash", {})
            source = clash_source_key(proxy.get("source") or clash.get("source", ""))
            if source:
                hidden = clash.setdefault("hiddenBySource", {}).setdefault(source, [])
                if proxy_id not in hidden:
                    hidden.append(proxy_id)

    def clean_proxies(self, payload):
        mode = payload["mode"]
        if mode not in {"failed", "unbound", "duplicate"}:
            raise ValueError("请选择清理范围。")
        workspace = load(self.data_dir)
        bound = {account["proxyId"] for account in workspace["accounts"].values() if account["proxyId"]}
        if mode == "duplicate":
            groups = {}
            for identifier, proxy in workspace["proxies"].items():
                if proxy.get("exitIp") and not proxy.get("exitError") and not proxy.get("unavailable"):
                    groups.setdefault(proxy["exitIp"], []).append(identifier)
            targets = []
            for ids in groups.values():
                if len(ids) < 2:
                    continue
                if any(pid in bound for pid in ids):
                    targets.extend(pid for pid in ids if pid not in bound)
                else:
                    def priority(pid):
                        proxy = workspace["proxies"][pid]
                        reachable = (proxy.get("museCheck") or {}).get("ok")
                        latency = proxy.get("latencyMs")
                        return (
                            reachable is not True,
                            reachable is False,
                            latency if type(latency) is int and latency >= 0 else float("inf"),
                            proxy["scheme"] == "clash",
                        )

                    ordered = sorted(ids, key=priority)
                    targets.extend(ordered[1:])
            notice = f"已按出口 IP 去重，移除 {len(targets)} 条重复未绑定代理。"
        else:
            targets = [identifier for identifier, proxy in workspace["proxies"].items()
                       if identifier not in bound and (mode == "unbound" or proxy.get("exitError") or proxy.get("unavailable"))]
            notice = f"已移除 {len(targets)} 条未绑定代理。"
        for identifier in targets:
            self._remove_proxy_record(workspace, identifier)
        self.runtime.save(workspace)
        return SnapshotUpdate(notice=notice)

    def diagnose_proxy(self, payload):
        identifier = payload["id"]
        with self.lock:
            data = load(self.data_dir)
            proxy = data["proxies"][identifier]
            clash = data.get("clash")
            if proxy.get("unavailable"):
                raise ValueError("此节点已不可用。")
        rows = diagnose(proxy, clash)
        with self.lock:
            latest = load(self.data_dir)
            if latest["proxies"].get(identifier) != proxy or (
                proxy["scheme"] == "clash" and latest.get("clash") != clash
            ):
                raise ValueError("检测期间线路已变更，请重新检测。")
        return rows

    def check_muse(self, payload):
        identifier = payload["id"]
        with self.lock:
            workspace = load(self.data_dir)
            proxy = workspace["proxies"][identifier]
            clash = workspace.get("clash")
            if proxy.get("unavailable"):
                raise ValueError("此节点已不可用。")
        error = None
        try:
            with proxy_port(proxy, clash) as port:
                check_https_port(port, urlsplit(MUSE_URL).hostname)
        except SocksFailure as exc:
            error = SOCKS_ERRORS[str(exc)]
        except SSLError:
            error = "Muse TLS 握手或证书验证失败。"
        except TimeoutError:
            error = "连接 Muse 超时。"
        except (OSError, HTTPException):
            error = "无法通过此代理建立到 Muse 的 HTTPS 连接。"
        with self.lock:
            latest = load(self.data_dir)
            current = latest["proxies"].get(identifier)
            if current != proxy or (proxy["scheme"] == "clash" and latest.get("clash") != clash):
                return SnapshotUpdate(notice="检测期间代理配置已变更，请重新检测。")
            current["museCheck"] = {"ok": not error, "at": utc_now(), "error": error}
            self.runtime.save(latest)
        return SnapshotUpdate(notice=error or "已通过此代理建立 Muse HTTPS 连接。")

    def check_proxy(self, payload):
        return self.check_proxies(payload["id"])

    def check_proxies(self, only=None, ids=None):
        with self.lock:
            workspace = load(self.data_dir)
            clash = workspace.get("clash")
            candidates = [workspace["proxies"][only]] if only else list(workspace["proxies"].values())
            if ids is not None:
                selected = set(ids)
                candidates = [proxy for proxy in candidates if proxy["id"] in selected]
            candidates = [proxy for proxy in candidates if not proxy.get("unavailable")]
        if not candidates:
            raise ValueError("没有可检测的代理。")

        def measure(proxy):
            try:
                ip, latency = check_exit(proxy, clash)
                return ip, latency, None
            except SocksFailure as error:
                return None, None, SOCKS_ERRORS[str(error)]
            except (ValueError, ExitCheckError) as error:
                return None, None, str(error)
            except TimeoutError:
                return None, None, "连接或读取超时。"
            except SSLError:
                return None, None, "TLS 握手或证书验证失败。"
            except (OSError, HTTPException):
                return None, None, "代理连接失败或拒绝 HTTPS 隧道，请检查连通性与认证。"

        if only:
            results = [measure(candidates[0])]
        else:
            with self.lock:
                if self.progress is not None:
                    raise ValueError("批量检测正在进行。")
                self.progress = {"done": 0, "total": len(candidates)}
            try:
                with ThreadPoolExecutor(max_workers=4) as pool:
                    futures = {pool.submit(measure, proxy): idx for idx, proxy in enumerate(candidates)}
                    results = [None] * len(candidates)
                    for done, future in enumerate(as_completed(futures), 1):
                        results[futures[future]] = future.result()
                        with self.lock:
                            self.progress = {"done": done, "total": len(candidates)}
            finally:
                with self.lock:
                    self.progress = None
        with self.lock:
            workspace = load(self.data_dir)
            passed = failed = changed = 0
            for proxy, (ip, latency, error) in zip(candidates, results):
                current = workspace["proxies"].get(proxy["id"])
                if current != proxy or (proxy["scheme"] == "clash" and (
                    (workspace.get("clash") or {}).get("core") != (clash or {}).get("core")
                )):
                    changed += 1
                    continue
                if error:
                    failed += 1
                    current["exitError"] = error
                    current.pop("latencyMs", None)
                else:
                    passed += 1
                    current.pop("exitError", None)
                    current.update(exitIp=ip, latencyMs=latency, checkedAt=utc_now())
            self.runtime.save(workspace)
            notice = (f"检测完成，成功 {passed} 条，失败 {failed} 条" +
                      (f"，配置已变更 {changed} 条" if changed else "") + "。")
            if only:
                notice = results[0][2] or "已更新出口 IP 和检测耗时。"
                if changed:
                    notice = "检测期间代理配置已变更，请重新检测。"
        return SnapshotUpdate(notice=notice)
