from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from http.client import HTTPException
from ipaddress import ip_address
import os
from pathlib import Path
import re
from shutil import rmtree
from ssl import SSLError
import subprocess
from threading import Event, RLock
from time import monotonic, sleep
from urllib.parse import urlsplit
from uuid import NAMESPACE_URL, uuid4, uuid5

from backend.backup import backup_name, export_settings, read_settings
from backend.browser import EXECUTABLES, MUSE_URL, browser_paths, close_windows, running, runtime_path, start_worker, window_handles
from backend.clash import CORE_NAMES, detect_core, node_revision, read_configuration, verge_profiles
from backend.proxy import check_exit, check_exit_port, check_https_port, proxy_port
from backend.github_skills import find_community_repos, import_github_skills, open_community_source, read_community_skill
from backend.quota_parser import parse_usage_text
from backend.skills import (
    delete_skill,
    export_skill,
    import_skill_files,
    import_skill_folder,
    list_skills,
    read_skill,
    save_skill,
    skills_dir,
)
from backend.store import BROWSERS, DATA, LANGUAGES, load, proxy_endpoint, seal, write_bytes, write_json
from backend.windows_network import outbound_network


def _source_key(value):
    try:
        return str(Path(value).resolve()).casefold()
    except OSError:
        return str(value).casefold()


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def optional_date(value):
    if not value:
        return None
    try:
        date = datetime.fromisoformat(value)
        if date.tzinfo is None:
            raise ValueError
        return date.astimezone(timezone.utc).isoformat()
    except (ValueError, OverflowError):
        raise ValueError("请填写有效的日期和时间。") from None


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


class Workspace:
    def __init__(
        self,
        data_dir=DATA,
        choose_backup=None,
        hide_window=None,
        choose_clash_file=None,
        choose_context=None,
        choose_skill_files=None,
        choose_skill_folder=None,
        choose_skill_export=None,
    ):
        self.data_dir = data_dir
        self.lock = RLock()
        self.choose_backup = choose_backup
        self.hide_window = hide_window
        self.choose_clash_file = choose_clash_file
        self.choose_context = choose_context
        self.choose_skill_files = choose_skill_files
        self.choose_skill_folder = choose_skill_folder
        self.choose_skill_export = choose_skill_export
        self.detected_core = detect_core()
        self.check_progress = None
        self.quota_progress = None
        self._quota_cancel = None
        self._account_views = None
        self._browser_cache = None

    def dispatch(self, command, payload=None):
        methods = {
            "snapshot": self._snapshot, "saveAccount": self._save_account,
            "deleteAccount": self._delete_account, "openAccount": self._open_account,
            "closeAccount": self._close_account, "saveProxy": self._save_proxy,
            "deleteProxy": self._delete_proxy, "checkProxy": self._check_proxy,
            "saveBrowsers": self._save_browsers, "saveAccountReview": self._save_account_review,
            "exportBackup": self._export_backup, "restoreBackup": self._restore_backup,
            "hideToTray": self._hide_to_tray,
            "importClash": self._import_clash, "syncClash": self._sync_clash, "selectMihomo": self._select_mihomo,
            "removeClashSource": self._remove_clash_source,
            "listClashProfiles": lambda _: verge_profiles(),
            "checkProgress": lambda _: self.check_progress,
            "quotaProgress": lambda _: self.quota_progress,
            "cancelQuotaRefresh": self._cancel_quota_refresh,
            "cleanProxies": self._clean_proxies, "browseBrowser": self._browse_browser,
            "openDataDir": self._open_data_dir, "outboundNetwork": lambda _: outbound_network(),
            "openEmbedded": self._open_embedded, "leaveEmbedded": self._leave_embedded,
            "closeEmbedded": self._close_embedded, "navigateEmbedded": self._navigate_embedded,
            "sleepOtherAccounts": self._sleep_other_accounts,
            "closeOtherEmbedded": self._close_other_embedded,
            "resetAccountProfile": self._reset_account_profile,
            "prepareContext": self._prepare_context, "exportContext": self._export_context,
            "readSkill": self._read_skill, "saveSkill": self._save_skill, "deleteSkill": self._delete_skill,
            "importSkillFiles": self._import_skill_files, "importSkillFolder": self._import_skill_folder,
            "importGitHubSkills": self._import_github_skills,
            "exportSkill": self._export_skill, "revealSkill": self._reveal_skill,
            "openSkillsDir": self._open_skills_dir,
            "saveUi": self._save_ui,
        }
        try:
            if command == "useSkillInMuse":
                return {"ok": True, "data": self._use_skill_in_muse(payload or {})}
            if command == "findCommunityRepos":
                return {"ok": True, "data": find_community_repos((payload or {}).get("keyword", ""))}
            if command == "openCommunitySource":
                open_community_source((payload or {})["url"])
                return {"ok": True, "data": ""}
            if command == "checkProxy":
                return {"ok": True, "data": self._check_proxy(payload or {})}
            if command == "checkAllProxies":
                return {"ok": True, "data": self._check_proxies()}
            if command == "refreshQuota":
                return {"ok": True, "data": self._refresh_quotas((payload or {})["id"], accepted=(payload or {}).get("acceptedExitIp"))}
            if command == "refreshAllQuotas":
                return {"ok": True, "data": self._refresh_quotas()}
            with self.lock:
                return {"ok": True, "data": methods[command](payload or {})}
        except ExitChanged as error:
            return {"ok": False, "error": str(error), "exitChange": error.observed}
        except ValueError as error:
            return {"ok": False, "error": str(error)}
        except (KeyError, TypeError):
            return {"ok": False, "error": "操作参数无效，请刷新后重试。"}
        except Exception:
            return {"ok": False, "error": "本地操作失败，请检查程序目录权限与 Windows 用户。"}

    def _snapshot(self, _):
        workspace = load(self.data_dir)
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
        core = clash.get("core") or self.detected_core
        sources = clash.get("sources") or {}
        profile_names = {}
        if any(not entry.get("label") for entry in sources.values()):
            profile_names = {_source_key(item["path"]): item["name"] for item in verge_profiles()}
        proxy_source_keys = {source: _source_key(source) for source in {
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
        rail_collapsed = bool(getattr(self._account_views, "rail_collapsed", raw_ui.get("railCollapsed", True)))
        account_view = raw_ui.get("accountView") if raw_ui.get("accountView") in {"grid", "list"} else "grid"
        return {
            "activeEmbedded": self._account_views.active if self._account_views else None,
            "allowSharedExit": allow_shared,
            "ui": {"theme": theme, "railCollapsed": rail_collapsed, "accountView": account_view,
                   "singleAccountMode": raw_ui.get("singleAccountMode") is True},
            "clash": {"source": clash.get("source", ""), "core": core if core and Path(core).is_file() else "",
                      "filter": clash.get("filter", ""), "exclude": clash.get("exclude", ""),
                      "sources": source_list},
            "skills": list_skills(self.data_dir),
            "accounts": [
                {**account, "running": running(self.data_dir, account["id"]) is not None,
                 "embedded": bool(self._account_views and account["id"] in self._account_views.sessions),
                 "suspended": bool(self._account_views and self._account_views.sessions.get(account["id"], {}).get("suspended"))}
                for account in workspace["accounts"].values()
            ],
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
                for kind, path in self._snapshot_browser_paths(workspace).items()
            ],
        }

    def _snapshot_browser_paths(self, workspace):
        settings = workspace["browsers"]
        now = monotonic()
        if self._browser_cache is None or self._browser_cache[0] != settings or now >= self._browser_cache[1]:
            self._browser_cache = (settings.copy(), now + 30, browser_paths(workspace))
        return self._browser_cache[2]

    def _save(self, workspace):
        write_json(self.data_dir / "workspace.json", workspace)

    def _account_active(self, account_id):
        return running(self.data_dir, account_id) or (self._account_views and account_id in self._account_views.sessions)

    def _open_embedded(self, payload):
        if self._account_views is None:
            raise ValueError("内嵌工作区尚未就绪，请使用外部浏览器。")
        workspace = load(self.data_dir)
        account = workspace["accounts"][payload["id"]]
        proxy = workspace["proxies"][account["proxyId"]] if account["proxyId"] else None
        def verify(port):
            self._check_launch_exit(workspace, account, payload.get("acceptedExitIp"), port)

        self._account_views.open(account, proxy, workspace.get("clash"), verify_port=verify)
        return self._snapshot({})

    def _check_launch_exit(self, workspace, account, accepted, port):
        try:
            observed = normalized_ip(check_exit_port(port))
        except (OSError, HTTPException):
            observed = None
        if not observed:
            raise ValueError("未能检测出口 IP，已暂停开号。请检查网络后重试。")

        if not workspace.get("allowSharedExit", False):
            for other in workspace["accounts"].values():
                if other["id"] != account["id"] and self._expected_exit(workspace, other) == observed:
                    raise ValueError(
                        f"出口 IP {observed} 已登记给账号「{other['name']}」，已暂停开号。"
                        "如需多账号共用出口，可在「IP 与代理池」开启「允许共用出口 IP」。"
                    )
        expected = self._expected_exit(workspace, account)
        if expected and expected != observed:
            if self._account_active(account["id"]):
                raise ValueError(f"出口 IP 已从 {expected} 变为 {observed}。请先关闭此账号的其他窗口再确认。")
            if accepted != observed:
                raise ExitChanged(expected, observed)
        if account.get("launchExitIp") != observed:
            account["launchExitIp"] = observed
            self._save(workspace)

    @staticmethod
    def _expected_exit(workspace, account):
        proxy = workspace["proxies"].get(account["proxyId"], {})
        historical = proxy.get("exitIp") if not proxy.get("exitError") and not proxy.get("unavailable") else None
        return normalized_ip(account.get("launchExitIp") or historical)

    def _reset_account_profile(self, payload):
        identifier = load(self.data_dir)["accounts"][payload["id"]]["id"]
        if self._account_active(identifier):
            raise ValueError("请先关闭此账号的所有浏览器窗口。")
        root = self.data_dir.resolve()
        source = root / "profiles" / identifier
        if source.resolve() != source or source.parent != root / "profiles":
            raise ValueError("账号配置目录路径无效。")
        if not source.is_dir():
            return "这个账号还没有本地浏览器配置。"
        archives = root / "profile-backups"
        if archives.resolve() != archives:
            raise ValueError("账号配置存档目录路径无效。")
        archives.mkdir(exist_ok=True)
        destination = archives / f"{identifier}-{datetime.now():%Y%m%d-%H%M%S-%f}"
        try:
            source.rename(destination)
        except OSError:
            raise ValueError("无法归档此账号的配置。请确认浏览器已退出，稍等后重试。") from None
        return f"环境已重置，旧配置已归档到 {destination.relative_to(root)}。"

    def _prepare_context(self, _):
        if self._account_views is None or self._account_views.active is None:
            raise ValueError("请先打开要导出上下文的内嵌页面。")
        text = self._account_views.selected_text()
        self._account_views.leave()
        return {"text": text, "snapshot": self._snapshot({})}

    def _export_context(self, payload):
        text = payload["text"].strip()
        if not text:
            raise ValueError("请填写要导出的上下文。")
        if not self.choose_context:
            raise ValueError("请从桌面工作台导出上下文。")
        path = self.choose_context()
        if path is None:
            return None
        if path.suffix.lower() != ".md":
            path = path.with_name(path.name + ".md")
            if path.exists():
                raise ValueError("同名 Markdown 已存在，请选择该文件以确认覆盖，或换一个文件名。")
        write_bytes(path, (text + "\n").encode("utf-8"))
        return f"已导出 {path.name}。"

    def _read_skill(self, payload):
        return read_skill(self.data_dir, payload["id"])

    def _use_skill_in_muse(self, payload):
        identifier = payload["id"]
        if payload.get("skillId"):
            with self.lock:
                raw = read_skill(self.data_dir, payload["skillId"])["raw"]
        else:
            raw = read_community_skill(payload["url"])
        raw = raw.strip()
        if not raw:
            raise ValueError("这个 Skill 还没有正文。")
        if len(raw) > 32_000:
            raise ValueError("Skill 正文太长，请复制内容或上传原文件。")
        draft = f"请按下面的 Skill 完成文末的任务。\n\n{raw}\n\n我的任务："

        with self.lock:
            snapshot = self._open_embedded({"id": identifier, "acceptedExitIp": payload.get("acceptedExitIp")})
            status = self._account_views.fill_skill_draft(identifier, draft)
        if status == "filled":
            return {**snapshot, "notice": "Skill 已填入 Muse 草稿，请补上任务后发送。"}
        notice = "Muse 已有草稿，可复制 Skill 后自行粘贴。" if status == "occupied" else "暂时无法填写 Muse 草稿，可复制 Skill 后粘贴。"
        return {**snapshot, "notice": notice, "skillCopy": draft}

    def _save_skill(self, payload):
        saved = save_skill(
            self.data_dir,
            skill_id=payload.get("id") or None,
            name=payload["name"],
            description=payload.get("description", ""),
            tags=payload.get("tags", ""),
            body=payload.get("body", ""),
        )
        return {**self._snapshot({}), "notice": f"已保存 Skill「{saved['name']}」。"}

    def _delete_skill(self, payload):
        delete_skill(self.data_dir, payload["id"])
        return {**self._snapshot({}), "notice": "已移除 Skill。"}

    def _import_skill_files(self, _):
        if not self.choose_skill_files:
            raise ValueError("请从桌面工作台导入 Skill 文件。")
        paths = self.choose_skill_files()
        if not paths:
            return None
        count = import_skill_files(self.data_dir, [Path(item) for item in paths])
        return {**self._snapshot({}), "notice": f"已导入 {count} 个 Skill。"}

    def _import_skill_folder(self, _):
        if not self.choose_skill_folder:
            raise ValueError("请从桌面工作台导入 Skill 文件夹。")
        folder = self.choose_skill_folder()
        if not folder:
            return None
        count = import_skill_folder(self.data_dir, Path(folder))
        return {**self._snapshot({}), "notice": f"已从文件夹导入 {count} 个 Skill。"}

    def _import_github_skills(self, payload):
        count, existing = import_github_skills(self.data_dir, payload["url"])
        notice = f"已从 GitHub 导入 {count} 个 Skill。" if count else "这些 GitHub Skill 已在仓库中。"
        if count and existing:
            notice += f"已跳过 {existing} 个重复项。"
        return {**self._snapshot({}), "notice": notice}

    def _export_skill(self, payload):
        if not self.choose_skill_export:
            raise ValueError("请从桌面工作台导出 Skill。")
        detail = read_skill(self.data_dir, payload["id"])
        path = self.choose_skill_export(detail["entryFile"])
        if path is None:
            return None
        saved = export_skill(self.data_dir, payload["id"], Path(path))
        return f"已导出 {saved.name}。"

    def _reveal_skill(self, payload):
        detail = read_skill(self.data_dir, payload["id"])
        if os.name == "nt":
            subprocess.Popen(["explorer.exe", f"/select,{detail['path']}"])
        else:
            os.startfile(detail["dirPath"])
        return "已在文件管理器中定位该 Skill，可直接拖入 Muse 对话框上传。"

    def _open_skills_dir(self, _):
        path = skills_dir(self.data_dir)
        path.mkdir(parents=True, exist_ok=True)
        os.startfile(path)
        return ""

    def _leave_embedded(self, _):
        if self._account_views:
            self._account_views.leave()
        return self._snapshot({})

    def _close_embedded(self, payload):
        if self._account_views:
            self._account_views.close(payload["id"])
        return self._snapshot({})

    def _sleep_other_accounts(self, _):
        if self._account_views:
            self._account_views.sleep_others()
        return {**self._snapshot({}), "notice": "已请求休眠后台账号。"}

    def _close_other_embedded(self, _):
        if self._account_views and hasattr(self._account_views, "close_others"):
            self._account_views.close_others()
        return {**self._snapshot({}), "notice": "已关闭其他后台页面以释放内存。"}

    def _navigate_embedded(self, payload):
        if self._account_views:
            self._account_views.navigate(payload["action"])
        return ""

    def _import_clash(self, payload):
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
                              if _source_key(item["path"]) == _source_key(path)), path.stem)
        if not path:
            return "已取消导入。"
        return self._refresh_clash(load(self.data_dir), path, payload.get("filter", "").strip(),
                                   payload.get("exclude", "").strip(), restore_hidden=True, label=label)

    def _sync_clash(self, payload):
        workspace = load(self.data_dir)
        clash = workspace.get("clash", {})
        sources = clash.get("sources") or {}
        if not sources:
            raise ValueError("请先导入 Clash YAML。")
        target = payload.get("source")
        if target:
            key = _source_key(target)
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
        self._save(workspace)
        summary = f"已同步 {len(sources)} 份订阅，共加载 {total_imported} 个节点"
        for stat_key, stat_label in (("duplicates", "重名"), ("skipped", "无效或说明项"), ("missingProviders", "未读取的代理集合")):
            if totals[stat_key]:
                summary += f"，{stat_label} {totals[stat_key]} 项"
        return {**self._snapshot({}), "notice": summary + "。"}

    def _refresh_clash(self, workspace, path, name_filter, exclude_filter, restore_hidden=False, label="", save=True):
        path = path.resolve()
        nodes, groups, visible, stats = read_configuration(path, name_filter, exclude_filter)
        clash = workspace.setdefault("clash", {})
        sources = clash.setdefault("sources", {})
        hidden = clash.setdefault("hiddenBySource", {})
        source_key = str(path).casefold()
        if restore_hidden:
            hidden.pop(source_key, None)
        excluded = set(hidden.get(source_key, []))
        proxies = {
            key: proxy for key, proxy in workspace["proxies"].items()
            if proxy["scheme"] != "clash" or _source_key(proxy.get("source") or clash.get("source", "")) != source_key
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
        self._save(workspace)
        summary = f"已加载 {imported} 个节点"
        for key, stat_label in (("duplicates", "重名"), ("skipped", "无效或说明项"), ("missingProviders", "未读取的代理集合")):
            if stats[key]:
                summary += f"，{stat_label} {stats[key]} 项"
        return {**self._snapshot({}), "notice": summary + "。"}

    def _remove_clash_source(self, payload):
        source = (payload.get("source") or "").strip()
        if not source:
            raise ValueError("请选择要移除的订阅。")
        source_key = _source_key(source)
        workspace = load(self.data_dir)
        clash = workspace.get("clash", {})
        sources = clash.get("sources") or {}
        if source_key not in sources:
            raise ValueError("找不到该订阅。")
        target_ids = [
            identifier for identifier, proxy in workspace["proxies"].items()
            if proxy["scheme"] == "clash" and _source_key(proxy.get("source") or clash.get("source", "")) == source_key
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
        self._save(workspace)
        return {**self._snapshot({}), "notice": f"已移除订阅及 {len(target_ids)} 条未绑定节点。"}

    def _select_mihomo(self, _):
        path = self.choose_clash_file("exe") if self.choose_clash_file else None
        if not path:
            return "已取消选择。"
        if not path.is_file() or path.name.lower() not in CORE_NAMES:
            raise ValueError("请选择 verge-mihomo.exe、verge-mihomo-alpha.exe 或 mihomo.exe。")
        workspace = load(self.data_dir)
        workspace.setdefault("clash", {})["core"] = str(path)
        self._save(workspace)
        return self._snapshot({})

    def _export_backup(self, _):
        if not self.choose_backup:
            raise ValueError("请从桌面工作台导出备份。")
        path = self.choose_backup(backup_name())
        if not path:
            return "已取消导出。"
        saved = export_settings(path, load(self.data_dir))
        return f"已导出加密备份：{saved.name}"

    def _restore_backup(self, _):
        if not self.choose_backup:
            raise ValueError("请从桌面工作台恢复备份。")
        workspace = load(self.data_dir)
        if any(self._account_active(account_id) for account_id in workspace["accounts"]):
            raise ValueError("请先关闭账号浏览器窗口，再恢复工作区。")
        path = self.choose_backup(None)
        if not path:
            return "已取消恢复。"
        restored = read_settings(path)
        export_settings(self.data_dir / "backups" / backup_name(), workspace)
        self._save(restored)
        return self._snapshot({})

    def _hide_to_tray(self, _):
        if not self.hide_window:
            raise ValueError("系统托盘尚未就绪。")
        self.hide_window()
        return ""

    def _save_account(self, payload):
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
        if previous and self._account_active(account_id):
            if (kind, proxy_id, language) != (previous["browser"], previous["proxyId"], previous.get("language", "")):
                raise ValueError("请先关闭该账号的窗口，再切换浏览器、代理或语言。")
        account = {
            **(previous or {}),
            "id": account_id, "name": name, "note": note, "browser": kind, "proxyId": proxy_id,
        }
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
        self._save(workspace)
        return self._snapshot({})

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

    def _delete_account(self, payload):
        account_id = payload["id"]
        workspace = load(self.data_dir)
        if account_id not in workspace["accounts"]:
            raise ValueError("账号不存在，请刷新后重试。")
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", account_id):
            raise ValueError("账号配置目录路径无效。")
        if self.quota_progress is not None:
            raise ValueError("请等待额度更新结束后再移除账号。")
        if payload.get("closeActive") is True:
            if (
                self._account_views
                and account_id in self._account_views.sessions
                and hasattr(self._account_views, "close")
            ):
                self._account_views.close(account_id)
            if pid := running(self.data_dir, account_id):
                if window_handles(pid):
                    try:
                        close_windows(pid)
                    except ValueError:
                        pass
                deadline = monotonic() + 3.0
                while running(self.data_dir, account_id) and monotonic() < deadline:
                    sleep(0.15)
                if running(self.data_dir, account_id):
                    raise ValueError("已请求关闭外部浏览器窗口，请确认窗口已完全关闭后再移除。")
        if self._account_active(account_id):
            raise ValueError("请先关闭此账号的浏览器窗口。")

        root = self.data_dir.resolve()
        profile = root / "profiles" / account_id
        archives = root / "profile-backups"
        runtime = runtime_path(root, account_id)
        try:
            if any(path.resolve() != path for path in (profile.parent, profile, archives, runtime.parent)):
                raise ValueError("账号配置目录路径无效。")
            archive_name = re.compile(rf"{re.escape(account_id)}-\d{{8}}-\d{{6}}-\d{{6}}")
            backups = (
                [path for path in archives.iterdir() if archive_name.fullmatch(path.name)]
                if archives.exists() else []
            )
            if any(path.resolve() != path for path in backups):
                raise ValueError("账号配置存档目录路径无效。")
            for path in [profile, *backups]:
                if path.exists():
                    rmtree(path)
            runtime.unlink(missing_ok=True)
        except OSError:
            raise ValueError("未能清理账号的本地配置。请确认浏览器已退出后重试。") from None

        workspace = load(self.data_dir)
        del workspace["accounts"][account_id]
        self._save(workspace)
        return self._snapshot({})

    def _open_account(self, payload):
        workspace = load(self.data_dir)
        account = workspace["accounts"][payload["id"]]
        path = browser_paths(workspace)[account["browser"]]
        if not path or not Path(path).is_file():
            raise ValueError("找不到所选浏览器，请在设置里指定程序路径。")
        if running(self.data_dir, account["id"]):
            return start_worker(self.data_dir, account["id"])
        accepted = payload.get("acceptedExitIp")
        proxy = workspace["proxies"].get(account["proxyId"])
        if proxy is None:
            self._check_launch_exit(workspace, account, accepted, None)
        else:
            if proxy.get("unavailable"):
                raise ValueError("此账号绑定的 Clash 节点不在当前配置中，请重新选择。")
            with proxy_port(proxy, workspace.get("clash")) as port:
                try:
                    check_https_port(port, urlsplit(MUSE_URL).hostname)
                except (OSError, HTTPException):
                    proxy["museCheck"] = {"ok": False, "at": utc_now()}
                    self._save(workspace)
                    raise ValueError("代理无法建立到 Muse 的 HTTPS 连接。请检查代理地址、认证或证书后重试。") from None
                proxy["museCheck"] = {"ok": True, "at": utc_now()}
                self._save(workspace)
                self._check_launch_exit(workspace, account, accepted, port)
        return start_worker(self.data_dir, account["id"])

    def _save_account_review(self, payload):
        workspace = load(self.data_dir)
        account = workspace["accounts"][payload["id"]]
        state = payload.get("sessionState") or "unknown"
        if state not in {"unknown", "signedIn", "needsLogin"}:
            raise ValueError("请选择有效的登录记录状态。")
        used = payload.get("quotaUsed")
        if used is not None and (type(used) not in {float, int} or not 0 <= used <= 100):
            raise ValueError("已用周额度必须是 0 至 100 之间的百分比。")
        review = {
            "sessionState": state, "quotaUsed": used,
            "quotaReset": optional_date(payload.get("quotaReset")),
            "reviewAt": optional_date(payload.get("reviewAt")),
        }
        previous = account.get("review") or {}
        if state == "unknown" and all(review[key] is None for key in ("quotaUsed", "quotaReset", "reviewAt")):
            account.pop("review", None)
        else:
            extra = {
                key: previous[key]
                for key in ("planName", "extraTokens", "extraUsed", "extraRemaining", "extraNeverExpires")
                if previous.get(key) is not None and previous.get(key) != ""
            }
            account["review"] = {**extra, **review, "updatedAt": utc_now()}
        self._save(workspace)
        return self._snapshot({})

    def _cancel_quota_refresh(self, _):
        if self._quota_cancel is not None:
            self._quota_cancel.set()
        if self.quota_progress is not None:
            self.quota_progress = {**self.quota_progress, "cancelling": True}
        return ""

    def _refresh_quotas(self, only=None, accepted=None):
        with self.lock:
            if self._account_views is None or not hasattr(self._account_views, "inspect_quota"):
                raise ValueError("内嵌工作区尚未就绪，无法自动查询额度。")
            if self.quota_progress is not None:
                raise ValueError("额度自动更新正在进行。")
            workspace = load(self.data_dir)
            targets = [workspace["accounts"][only]] if only else list(workspace["accounts"].values())
            if not targets:
                raise ValueError("还没有可更新的账号。")
            cancel = Event()
            self._quota_cancel = cancel
            self.quota_progress = {"done": 0, "total": len(targets), "current": targets[0]["name"], "cancelling": False}

        updated = needs_login = partial = failed = 0
        cancelled = False
        last_parsed = None
        target_name = targets[0]["name"]
        try:
            for index, target in enumerate(targets):
                if cancel.is_set():
                    cancelled = True
                    break
                if only is None and index > 0:
                    if cancel.wait(2.0):
                        cancelled = True
                        break
                with self.lock:
                    workspace = load(self.data_dir)
                    account = workspace["accounts"].get(target["id"])
                    if account is None:
                        continue
                    target_name = account["name"]
                    proxy = workspace["proxies"].get(account["proxyId"]) if account["proxyId"] else None
                    clash = workspace.get("clash")
                    self.quota_progress = {
                        "done": index,
                        "total": len(targets),
                        "current": account["name"],
                        "cancelling": cancel.is_set(),
                    }

                def verify(port, acc_id=account["id"]):
                    with self.lock:
                        latest = load(self.data_dir)
                        latest_account = latest["accounts"][acc_id]
                        self._check_launch_exit(latest, latest_account, accepted if only else None, port)

                try:
                    result = self._account_views.inspect_quota(
                        account, proxy, clash, verify_port=verify, cancel_event=cancel,
                    )
                except InterruptedError:
                    cancelled = True
                    break
                except (ExitChanged, ValueError):
                    if only:
                        raise
                    failed += 1
                    with self.lock:
                        if self.quota_progress is not None:
                            self.quota_progress = {**self.quota_progress, "done": index + 1}
                    continue

                with self.lock:
                    latest = load(self.data_dir)
                    current = latest["accounts"].get(account["id"])
                    if current is not None:
                        prev = current.get("review") or {}
                        status = result.get("status")
                        if status == "needsLogin":
                            current["review"] = {
                                **prev,
                                "sessionState": "needsLogin",
                                "quotaUsed": prev.get("quotaUsed"),
                                "quotaReset": prev.get("quotaReset"),
                                "reviewAt": prev.get("reviewAt"),
                                "updatedAt": utc_now(),
                            }
                            needs_login += 1
                        elif status == "ok":
                            parsed = parse_usage_text(result.get("text") or "")
                            if parsed is not None:
                                last_parsed = parsed
                                review_entry = {
                                    "sessionState": "signedIn",
                                    "quotaUsed": parsed["quotaUsed"],
                                    "quotaReset": (parsed["quotaReset"] if parsed["quotaReset"] is not None
                                                   else prev.get("quotaReset")),
                                    "reviewAt": prev.get("reviewAt"),
                                    "updatedAt": utc_now(),
                                }
                                plan_name = parsed.get("planName") or prev.get("planName")
                                if plan_name:
                                    review_entry["planName"] = plan_name
                                has_extra = any(
                                    parsed.get(key) is not None
                                    for key in ("extraTokens", "extraUsed", "extraRemaining")
                                )
                                if has_extra:
                                    if parsed.get("extraTokens"):
                                        review_entry["extraTokens"] = parsed["extraTokens"]
                                    if parsed.get("extraUsed") is not None:
                                        review_entry["extraUsed"] = parsed["extraUsed"]
                                    if parsed.get("extraRemaining"):
                                        review_entry["extraRemaining"] = parsed["extraRemaining"]
                                    if parsed.get("extraNeverExpires"):
                                        review_entry["extraNeverExpires"] = True
                                else:
                                    for key in ("extraTokens", "extraUsed", "extraRemaining", "extraNeverExpires"):
                                        if prev.get(key) is not None and prev.get(key) != "":
                                            review_entry[key] = prev[key]
                                current["review"] = review_entry
                                updated += 1
                            else:
                                current["review"] = {
                                    **prev,
                                    "sessionState": "signedIn",
                                    "quotaUsed": prev.get("quotaUsed"),
                                    "quotaReset": prev.get("quotaReset"),
                                    "reviewAt": prev.get("reviewAt"),
                                    "updatedAt": utc_now(),
                                }
                                partial += 1
                        else:
                            host = urlsplit(result.get("url") or "").hostname or ""
                            if host == "muse.ai" or (host.endswith(".muse.ai") and host != "auth.muse.ai"):
                                current["review"] = {
                                    **prev,
                                    "sessionState": "signedIn",
                                    "quotaUsed": prev.get("quotaUsed"),
                                    "quotaReset": prev.get("quotaReset"),
                                    "reviewAt": prev.get("reviewAt"),
                                    "updatedAt": utc_now(),
                                }
                                partial += 1
                            else:
                                failed += 1
                        self._save(latest)
                    if self.quota_progress is not None:
                        self.quota_progress = {**self.quota_progress, "done": index + 1}
        finally:
            with self.lock:
                self.quota_progress = None
                self._quota_cancel = None

        if only:
            if cancelled:
                notice = "已停止额度检查。"
            elif updated and last_parsed is not None:
                plan = f"（{last_parsed['planName']}）" if last_parsed.get("planName") else ""
                extra_part = ""
                if last_parsed.get("extraUsed") is not None:
                    rem = f"（{last_parsed['extraRemaining']}）" if last_parsed.get("extraRemaining") else ""
                    extra_part = f"，额外额度已用 {last_parsed['extraUsed']}%{rem}"
                elif last_parsed.get("extraTokens"):
                    extra_part = f"，额外额度：{last_parsed['extraTokens']}"
                notice = f"已更新「{target_name}」{plan}：周额度已用 {last_parsed['quotaUsed']}%{extra_part}。"
            elif needs_login:
                notice = f"「{target_name}」当前未登录，请先打开账号登录。"
            elif partial:
                notice = f"「{target_name}」已登录，但未自动定位到设置里的用量面板，请手动点开核对。"
            else:
                notice = f"未能读取「{target_name}」的额度页面，请确认网络或打开账号查看。"
        else:
            parts = []
            if updated:
                parts.append(f"已更新 {updated} 个")
            if needs_login:
                parts.append(f"需登录 {needs_login} 个")
            if partial:
                parts.append(f"未定位用量页 {partial} 个")
            if failed:
                parts.append(f"失败 {failed} 个")
            if not parts:
                notice = "已停止额度更新。"
            else:
                prefix = "已停止自动更新：" if cancelled else "额度更新完成："
                notice = prefix + "，".join(parts) + "。"

        with self.lock:
            return {**self._snapshot({}), "notice": notice}

    def _close_account(self, payload):
        workspace = load(self.data_dir)
        account = workspace["accounts"][payload["id"]]
        if pid := running(self.data_dir, account["id"]):
            close_windows(pid)
        return "已请求关闭浏览器窗口。"

    def _save_proxy(self, payload):
        workspace = load(self.data_dir)
        proxy_id = payload.get("id") or uuid4().hex
        previous = workspace["proxies"][proxy_id] if payload.get("id") else None
        if previous and previous["scheme"] == "clash":
            raise ValueError("Clash 节点请在源 YAML 中更新，再同步。")
        name, endpoint = payload["name"].strip(), payload.get("endpoint", "").strip()
        if not name or len(name) > 48:
            raise ValueError("请填写代理名称，最多 48 字。")
        if endpoint:
            if any(
                account["proxyId"] == proxy_id and self._account_active(account["id"])
                for account in workspace["accounts"].values()
            ):
                raise ValueError("请先关闭使用此代理的浏览器窗口。")
            fields, credentials = proxy_endpoint(endpoint)
            record = {**fields, "secret": seal(credentials), "exitIp": None, "checkedAt": None}
        elif previous:
            record = previous
        else:
            raise ValueError("请填写代理地址。")
        workspace["proxies"][proxy_id] = {**record, "id": proxy_id, "name": name}
        self._save(workspace)
        return self._snapshot({})

    def _delete_proxy(self, payload):
        proxy_id = payload["id"]
        workspace = load(self.data_dir)
        if any(account["proxyId"] == proxy_id for account in workspace["accounts"].values()):
            raise ValueError("请先在账号设置里解绑此代理。")
        self._remove_proxy_record(workspace, proxy_id)
        self._save(workspace)
        return self._snapshot({})

    @staticmethod
    def _remove_proxy_record(workspace, proxy_id):
        proxy = workspace["proxies"].pop(proxy_id)
        if proxy["scheme"] == "clash":
            clash = workspace.setdefault("clash", {})
            source = _source_key(proxy.get("source") or clash.get("source", ""))
            if source:
                hidden = clash.setdefault("hiddenBySource", {}).setdefault(source, [])
                if proxy_id not in hidden:
                    hidden.append(proxy_id)

    def _clean_proxies(self, payload):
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
        self._save(workspace)
        return {**self._snapshot({}), "notice": notice}

    def _check_proxy(self, payload):
        return self._check_proxies(payload["id"])

    def _check_proxies(self, only=None):
        with self.lock:
            workspace = load(self.data_dir)
            clash = workspace.get("clash")
            candidates = [workspace["proxies"][only]] if only else list(workspace["proxies"].values())
            candidates = [proxy for proxy in candidates if not proxy.get("unavailable")]
        if not candidates:
            raise ValueError("没有可检测的代理。")

        def measure(proxy):
            try:
                ip, latency = check_exit(proxy, clash)
                return ip, latency, None
            except ValueError as error:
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
                if self.check_progress is not None:
                    raise ValueError("批量检测正在进行。")
                self.check_progress = {"done": 0, "total": len(candidates)}
            try:
                with ThreadPoolExecutor(max_workers=4) as pool:
                    futures = {pool.submit(measure, proxy): idx for idx, proxy in enumerate(candidates)}
                    results = [None] * len(candidates)
                    for done, future in enumerate(as_completed(futures), 1):
                        results[futures[future]] = future.result()
                        with self.lock:
                            self.check_progress = {"done": done, "total": len(candidates)}
            finally:
                with self.lock:
                    self.check_progress = None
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
            self._save(workspace)
            notice = (f"检测完成，成功 {passed} 条，失败 {failed} 条" +
                      (f"，配置已变更 {changed} 条" if changed else "") + "。")
            if only:
                notice = results[0][2] or "已更新出口 IP 和检测耗时。"
                if changed:
                    notice = "检测期间代理配置已变更，请重新检测。"
            return {**self._snapshot({}), "notice": notice}

    def _browse_browser(self, payload):
        kind = payload["kind"]
        if kind not in EXECUTABLES:
            raise ValueError("请选择 Chrome 或 Edge。")
        path = self.choose_clash_file(kind) if self.choose_clash_file else None
        if not path:
            return None
        if not path.is_file() or path.name.lower() != EXECUTABLES[kind]:
            raise ValueError(f"请选择 {EXECUTABLES[kind]}。")
        return str(path)

    def _open_data_dir(self, _):
        self.data_dir.mkdir(parents=True, exist_ok=True)
        os.startfile(self.data_dir)
        return ""

    def _save_browsers(self, payload):
        workspace = load(self.data_dir)
        paths = {}
        for kind in BROWSERS:
            value = payload.get(kind, "").strip().strip('"')
            if value and (not Path(value).is_absolute() or not Path(value).is_file()
                          or Path(value).name.lower() != {"chrome": "chrome.exe", "edge": "msedge.exe"}[kind]):
                raise ValueError(f"请选择有效的 {BROWSERS[kind]} 程序路径。")
            if value:
                paths[kind] = value
        workspace["browsers"] = paths
        self._save(workspace)
        return self._snapshot({})

    def _save_ui(self, payload):
        workspace = load(self.data_dir)
        existing = workspace.get("ui") if isinstance(workspace.get("ui"), dict) else {}
        ui = dict(existing)
        if "theme" in payload:
            theme = payload["theme"]
            if theme not in {"system", "light", "dark"}:
                raise ValueError("无效的主题设置。")
            ui["theme"] = theme
            if self._account_views is not None and hasattr(self._account_views, "set_theme"):
                self._account_views.set_theme(theme)
        if "railCollapsed" in payload:
            collapsed = bool(payload["railCollapsed"])
            ui["railCollapsed"] = collapsed
            if self._account_views is not None and hasattr(self._account_views, "set_rail_collapsed"):
                self._account_views.set_rail_collapsed(collapsed)
        if "accountView" in payload:
            account_view = payload["accountView"]
            if account_view not in {"grid", "list"}:
                raise ValueError("无效的账号视图设置。")
            ui["accountView"] = account_view
        if "singleAccountMode" in payload:
            single = payload["singleAccountMode"]
            if type(single) is not bool:
                raise ValueError("无效的省内存模式设置。")
            ui["singleAccountMode"] = single
            if self._account_views is not None and hasattr(self._account_views, "set_single_account_mode"):
                self._account_views.set_single_account_mode(single)
        if "allowSharedExit" in payload:
            workspace["allowSharedExit"] = bool(payload["allowSharedExit"])
        workspace["ui"] = ui
        self._save(workspace)
        return self._snapshot({})
