from datetime import datetime
from http.client import HTTPException
import os
from pathlib import Path
import re
from shutil import rmtree
import subprocess
from threading import RLock
from time import monotonic, sleep
from urllib.parse import urlsplit
from uuid import uuid4

from backend import updates, management, continuity, dashboard, window_layout
from backend.backup import backup_name, export_settings, read_settings
from backend.browser import EXECUTABLES, MUSE_URL, browser_paths, close_windows, running, runtime_path, start_worker, window_handles
from backend.clash import verge_profiles
from backend.proxy import ExitCheckError, SOCKS_ERRORS, SocksFailure, check_exit_port, check_https_port, proxy_port
from backend.github_skills import update_bundle, find_community_repos, import_github_skills, open_community_source, read_community_skill
from backend.account_runtime import AccountRuntime, utc_now
from backend.account_service import AccountService, ExitChanged, normalized_ip
from backend.proxy_service import ProxyService
from backend.quota_service import QuotaService
from backend.snapshot import SnapshotBuilder, SnapshotFeed, SnapshotUpdate
from backend.skills import (
    delete_skill,
    export_skill,
    import_skill_files,
    import_skill_folder,
    read_skill,
    save_skill,
    skills_dir,
)
from backend.store import BROWSERS, DATA, load, write_bytes
from backend.windows_network import outbound_network


PARAMETER = re.compile(r"\{\{\s*([\w.-]{1,32})\s*\}\}")


def template_fields(text):
    return list(dict.fromkeys(PARAMETER.findall(text)))


def conversation_url(url):
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.netloc not in ("muse.ai", "www.muse.ai") or (
        parsed.path in ("", "/") and not parsed.query and not parsed.fragment
    ) or parsed.path.startswith(("/auth", "/login", "/settings")):
        raise ValueError("请先打开有独立链接的 Muse 对话。")
    return url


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
        choose_files=None,
        choose_destination=None,
    ):
        self.data_dir = data_dir
        self.runtime = AccountRuntime(data_dir)
        self.lock = self.runtime.lock
        self._views_lock = RLock()
        self._skills_lock = RLock()
        self._resources_lock = RLock()
        self._exclusive = False
        self.access = management.DeskLock(data_dir)
        self.gate = RLock()
        self.pending = 0
        self.pending_changes = 0
        self.choose_backup = choose_backup
        self.hide_window = hide_window
        self.choose_clash_file = choose_clash_file
        self.choose_context = choose_context
        self.choose_files = choose_files
        self.choose_destination = choose_destination
        self.interrupted = False
        self.choose_skill_files = choose_skill_files
        self.choose_skill_folder = choose_skill_folder
        self.choose_skill_export = choose_skill_export
        self.accounts = AccountService(self.runtime, self._has_window)
        self.snapshots = SnapshotBuilder(data_dir)
        self.feed = SnapshotFeed(self.snapshots, self.runtime)
        self.quotas = QuotaService(self.runtime, self._check_launch_exit)
        self.proxies = ProxyService(self.runtime, self.accounts.active,
                                    lambda kind: self.choose_clash_file(kind) if self.choose_clash_file else None)
        self._account_views = None
        self.notify = None
        self.launcher_available = False
        self.meter = window_layout.ResourceMeter()

    @property
    def quota_progress(self):
        return self.quotas.progress

    def _snapshot(self, _, *, since=None, force=False):
        return self.feed.read(self._account_views, has_password=self.access.path.exists(),
                              interrupted=self.interrupted, launcher_available=self.launcher_available,
                              detected_core=self.proxies.detected_core, since=since, force=force)

    def _skills_changed(self):
        self.feed.invalidate_skills()
        return self._snapshot({})

    def _save(self, workspace):
        self.runtime.save(workspace)

    def dispatch(self, command, payload=None):
        payload = payload or {}
        with self.gate:
            try:
                if command == "lockStatus":
                    return {"ok": True, "data": self.access.locked}
                if command == "unlock" and self.access.locked:
                    self.access.verify(payload["pin"])
                    if self._account_views:
                        self._account_views.set_locked(False)
                    self.access.locked = False
                    return {"ok": True, "data": False}
                if self.access.locked:
                    raise ValueError("工作台已锁定。")
                if command == "lock":
                    if not self.access.path.exists():
                        raise ValueError("请先在设置中创建工作台密码。")
                    if self.pending:
                        raise ValueError("操作进行中，请稍后再锁定。")
                    if self._account_views:
                        self._account_views.set_locked(True)
                    self.access.locked = True
                    return {"ok": True, "data": True}
            except ValueError as exc:
                return {"ok": False, "error": str(exc)}
            except Exception:
                return {"ok": False, "error": "无法切换工作台锁定状态。"}
            changing = command not in {"snapshot", "runtimeState", "checkUpdate", "outboundNetwork", "listClashProfiles",
                                       "checkProgress", "quotaProgress", "findCommunityRepos", "storage", "resources"}
            exclusive = command in {"copyWorkspace", "restoreBackup", "recoverSettings", "deleteAccount"}
            if command == "scheduleQuota" and (self.pending_changes or self.interrupted):
                return {"ok": True, "data": {"retryAfter": 30}}
            if changing and (self._exclusive or (exclusive and self.pending_changes)):
                return {"ok": False, "error": "工作区操作进行中，请稍后重试。"}
            self.pending += 1
            if changing:
                self.pending_changes += 1
                if exclusive:
                    self._exclusive = True
        try:
            return self._dispatch(command, payload)
        finally:
            with self.gate:
                self.pending -= 1
                if changing:
                    self.pending_changes -= 1
                    if exclusive:
                        self._exclusive = False

    def _dispatch(self, command, payload):
        methods = {
            "scheduleQuota": lambda _: self.quotas.schedule(self._account_views, self.notify),
            "refreshQuota": lambda p: self.quotas.refresh(self._account_views, self.notify, only=p["id"],
                                                          accepted=p.get("acceptedExitIp")),
            "refreshAllQuotas": lambda p: self.quotas.refresh(self._account_views, self.notify, mode=p.get("mode"),
                                                              ids=p.get("ids"), interrupted=self.interrupted),
            "checkAllProxies": lambda p: self.proxies.check_proxies(ids=p.get("ids")),
            "recoverSettings": self._recover_settings,
            "copyWorkspace": self._copy_workspace,
            "openLog": lambda _: os.startfile(self.data_dir / "runtime" / "desktop.log"),
            "resumeSession": self._resume_session,
            "editAccounts": lambda p: self._dashboard(dashboard.edit_accounts, p),
            "notifications": lambda p: self._dashboard(dashboard.manage_notifications, p),
            "project": self._project, "setPassword": self._password,
            "resources": self._resources, "arrange": self._arrange, "pinWindow": self._pin_window,
            "collectWindows": self._collect_windows,
            "detach": self._detach, "storage": lambda _: management.storage(self.data_dir),
            "restoreArchive": self._restore_archive,
            "diagnose": lambda p: management.diagnose(self, p.get("repair") is True),
            "localBackup": self._local_backup,
            "snapshot": lambda p: self._snapshot(p, force=True),
            "runtimeState": lambda p: self._snapshot(p, since=p.get("since") or 0),
            "saveAccount": lambda p: self.accounts.save(p, self._account_views), "pinAccount": self.accounts.pin,
            "deleteAccount": self._delete_account, "openAccount": self._open_account,
            "closeAccount": self._close_account, "saveProxy": self.proxies.save_proxy,
            "deleteProxy": self.proxies.delete_proxy, "checkProxy": self.proxies.check_proxy,
            "checkMuse": self.proxies.check_muse, "diagnoseProxy": self.proxies.diagnose_proxy,
            "saveBrowsers": self._save_browsers, "saveAccountReview": self.quotas.save_review,
            "exportBackup": self._export_backup, "restoreBackup": self._restore_backup,
            "hideToTray": self._hide_to_tray,
            "importClash": self.proxies.import_clash, "syncClash": self.proxies.sync_clash, "selectMihomo": self.proxies.select_mihomo,
            "removeClashSource": self.proxies.remove_clash_source,
            "listClashProfiles": lambda _: verge_profiles(),
            "checkProgress": lambda _: self.proxies.progress,
            "quotaProgress": lambda _: self.quota_progress,
            "cancelQuotaRefresh": self.quotas.cancel,
            "cleanProxies": self.proxies.clean_proxies, "browseBrowser": self._browse_browser,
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
            "saveUi": self._save_ui, "library": self._library,
            "bindProxy": lambda p: self.accounts.bind_proxy(p, self._account_views), "openBookmark": self._open_bookmark,
            "handoff": self._handoff,
        }
        try:
            if command == "skillTemplate":
                raw = self._template(payload)
                if len(raw) > 32_000:
                    raise ValueError("Skill 正文太长，请复制内容或上传原文件。")
                return {"ok": True, "data": {"fields": template_fields(raw), "template": raw}}
            if command == "updateSkill":
                with self._skills_lock:
                    result = update_bundle(self.data_dir, payload["id"], payload.get("token"), payload.get("restore"))
                    if result is None:
                        result = {**self._skills_changed(), "notice": "已切换 Skill 版本，原版可从版本管理恢复。"}
                    return {"ok": True, "data": result}
            if command == "screenshot":
                return {"ok": True, "data": self._account_views.screenshot(payload["id"])}
            if command == "checkUpdate":
                return {"ok": True, "data": updates.check()}
            if command == "installUpdate":
                return {"ok": True, "data": updates.prepare(payload["version"], self._upgrade_checkpoint)}
            if command == "useSkillInMuse":
                return {"ok": True, "data": self._use_skill_in_muse(payload or {})}
            if command == "findCommunityRepos":
                return {"ok": True, "data": find_community_repos((payload or {}).get("keyword", ""))}
            if command == "openCommunitySource":
                open_community_source((payload or {})["url"])
                return {"ok": True, "data": ""}
            method = methods[command]
            if command in {"scheduleQuota", "refreshQuota", "refreshAllQuotas", "checkProxy", "checkMuse", "diagnoseProxy", "checkAllProxies",
                           "snapshot", "runtimeState", "storage", "resources", "outboundNetwork", "listClashProfiles", "browseBrowser",
                           "copyWorkspace", "restoreBackup", "recoverSettings", "exportBackup", "localBackup",
                           "exportContext", "openAccount", "closeAccount", "deleteAccount", "library",
                           "importClash", "syncClash", "selectMihomo"}:
                result = method(payload)
            elif command in {"openEmbedded", "openBookmark", "handoff", "detach", "arrange", "collectWindows",
                             "pinWindow", "leaveEmbedded", "closeEmbedded", "navigateEmbedded", "sleepOtherAccounts",
                             "closeOtherEmbedded", "prepareContext"}:
                with self._views_lock:
                    result = method(payload)
            elif command in {"importGitHubSkills", "importSkillFiles", "importSkillFolder", "exportSkill",
                             "saveSkill", "deleteSkill", "readSkill"}:
                with self._skills_lock:
                    result = method(payload)
            else:
                with self.lock:
                    result = method(payload)
            if isinstance(result, SnapshotUpdate):
                result = {**self._snapshot({}), **result}
            return {"ok": True, "data": result}
        except ExitChanged as error:
            return {"ok": False, "error": str(error), "exitChange": error.observed}
        except ValueError as error:
            return {"ok": False, "error": str(error)}
        except (KeyError, TypeError):
            return {"ok": False, "error": "操作参数无效，请刷新后重试。"}
        except Exception as error:
            continuity.log.error("command=%s failure=%s", command if command in methods else "other", type(error).__name__)
            return {"ok": False, "error": "本地操作失败，请检查程序目录权限与 Windows 用户。"}

    def _dashboard(self, change, payload):
        workspace = load(self.data_dir)
        change(workspace, payload)
        self._save(workspace)
        if (change is dashboard.edit_accounts and payload["action"] == "group" and self._account_views
                and any(self._account_views.sessions.get(key, {}).get("window") for key in payload["ids"])):
            self._account_views.refresh_titles(workspace["accounts"])
        return SnapshotUpdate()

    def _upgrade_checkpoint(self):
        continuity.checkpoint(self.data_dir)

    def _resume_session(self, _):
        self.interrupted = False
        return SnapshotUpdate()

    def _copy_workspace(self, _):
        if not self.choose_destination:
            raise ValueError("请从桌面工作台导出。")
        workspace = load(self.data_dir)
        if self.quota_progress or self.proxies.progress or any(self.accounts.active(key) for key in workspace["accounts"]):
            raise ValueError("请先关闭账号窗口并等待检测完成。")
        folder = self.choose_destination()
        if not folder:
            return "已取消复制。"
        dest = folder / continuity.DATA_NAME
        count = continuity.copy_workspace(self.data_dir, dest)
        return f"已复制并校验 {count} 个文件，工作区副本位于 {dest}。"

    def _recover_settings(self, payload):
        try:
            load(self.data_dir)
        except (ValueError, KeyError, TypeError, AttributeError):
            path = (self.data_dir / "backups" / "last-clean.musedesk"
                    if payload.get("lastClean") else self.choose_backup(None))
            if not path:
                raise ValueError("已取消恢复。")
            restored = read_settings(path)
            original = self.data_dir / "workspace.json"
            copy = self.data_dir / "backups" / f"damaged-{uuid4().hex}.json"
            if original.exists():
                write_bytes(copy, original.read_bytes())
            self._save(restored)
            return self._snapshot({})
        raise ValueError("当前配置可读取，请通过设置恢复备份。")

    def _local_backup(self, _):
        path = export_settings(self.data_dir / "backups" / backup_name(), load(self.data_dir))
        return f"已创建加密配置备份 backups/{path.name}"

    def _restore_archive(self, payload):
        identifier = payload["id"]
        name = payload["name"]
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", identifier) or not re.fullmatch(
                re.escape(identifier) + r"-[0-9]{8}-[0-9]{6}-[0-9]{6}", name):
            raise ValueError("存档名称无效。")
        root = self.data_dir.resolve()
        source = root / "profile-backups" / name
        target = root / "profiles" / identifier
        if source.resolve() != source or not source.is_dir() or target.resolve() != target:
            raise ValueError("存档路径无效。")
        if identifier not in load(root)["accounts"] or self.quota_progress is not None or self.accounts.active(identifier):
            raise ValueError("请先关闭账号并等待额度更新完成。")
        target.parent.mkdir(exist_ok=True)
        previous = None
        if target.exists():
            previous = source.parent / f"{identifier}-{datetime.now():%Y%m%d-%H%M%S-%f}"
            target.rename(previous)
        try:
            source.rename(target)
        except OSError:
            if previous:
                previous.rename(target)
            raise
        return "已恢复账号环境。"

    def _password(self, payload):
        self.access.configure(payload.get("old", ""), payload["pin"])
        return SnapshotUpdate()

    def _project(self, payload):
        workspace = load(self.data_dir)
        management.change_project(workspace, self.data_dir, payload)
        self._save(workspace)
        return SnapshotUpdate()

    def _resources(self, _):
        views = self._account_views
        with self._resources_lock:
            sample = self.meter.sample()
        positions = list(views.positions.items()) if views else []
        previous = (views.previous_windows + ([views.previous_active] if views.previous_active else [])) if views else []
        return {**sample, "screens": window_layout.screens(),
                "previous": previous,
                "pinned": [key for key, item in positions if item.get("top")]}

    def _pin_window(self, payload):
        self._account_views.pin_window(payload["id"], payload["enabled"] is True)
        return self._snapshot({})

    def _collect_windows(self, _):
        self._account_views.collect_all()
        return self._snapshot({})

    def _arrange(self, payload):
        views = self._account_views
        workspace = load(self.data_dir)
        restore = payload.get("restore") is True
        ids = ([i for i in views.previous_windows if i in workspace["accounts"]]
               if restore else payload["ids"])
        active = views.previous_active if restore and views.previous_active in workspace["accounts"] else None
        accounts = dashboard.selected_accounts(workspace, ids) if ids or not active else []
        groups = []
        if restore:
            used = set()
            for key in ids:
                saved = views.previous_layout.get(key, {})
                if key in used or not isinstance(saved.get("members"), list):
                    continue
                members = list(dict.fromkeys(k for k in saved["members"] if k in ids and k not in used))
                if key not in members or len(members) < 2:
                    continue
                screens = window_layout.screens()
                display = next((s for s in screens if s["id"] == saved.get("screen")), screens[0])
                columns = saved.get("columns")
                if type(columns) is not int or columns < 1:
                    columns = None
                groups.append((members, window_layout.fit(saved["bounds"], display["area"]),
                               columns, bool(saved.get("top"))))
                used.update(members)
        if not restore:
            if len(accounts) != len(ids):
                raise ValueError("请勿重复选择账号。")
            available = window_layout.screens()
            screen = next((s for s in available if s["id"] == payload.get("screen")), available[0])
            size = workspace.get("ui", {}).get("windowSize", "standard")
            positions = window_layout.tiles(screen["area"], len(ids), payload.get("columns"), size)
            if len(ids) > 1 and payload.get("combined") is True:
                groups.append((ids, window_layout.windowed_area(screen["area"], size), payload.get("columns"),
                               any(views.positions.get(i, {}).get("top") for i in ids)))
        grouped = set()
        for members, bounds, columns, pinned in groups:
            views.staging.update(members)
            try:
                for key in members:
                    if key not in views.sessions:
                        try:
                            self._start_embedded({"id": key})
                        except ValueError as error:
                            name = workspace["accounts"][key]["name"]
                            raise ValueError(f"「{name}」未能打开，请先单独核对账号和线路。{error}") from error
                views.combine([workspace["accounts"][k] for k in members], bounds, columns, pinned)
                grouped.update(members)
            finally:
                views.staging.difference_update(members)
        for account in accounts:
            identifier = account["id"]
            if identifier in grouped:
                continue
            if views.sessions.get(identifier, {}).get("groupForm"):
                views._invoke(lambda: views._show(identifier))
            if views.sessions.get(identifier, {}).get("window"):
                continue
            try:
                self._float_account({"id": identifier})
            except ExitChanged as error:
                raise ValueError(f"「{account['name']}」出口发生变化，请先单独打开确认，再重试排列。") from error
            except ValueError as error:
                raise ValueError(f"「{account['name']}」打开失败：{error} 已打开的独立窗口已保留。") from error
        if not restore and not grouped:
            views.arrange(ids, positions)
        elif active and active not in ids:
            try:
                self._start_embedded({"id": active})
            except ExitChanged as error:
                raise ValueError("上次的主窗口账号出口已变化，请单独打开并确认。") from error
        return self._snapshot({})

    def _detach(self, payload):
        self._float_account(payload)
        return self._snapshot({})

    def _float_account(self, payload):
        workspace = load(self.data_dir)
        account = workspace["accounts"][payload["id"]]
        if account["id"] not in self._account_views.sessions:
            self._start_embedded(payload)
        self._account_views.detach(account["id"], window_layout.window_title(account),
                                   workspace.get("ui", {}).get("windowSize", "standard"))

    def _has_window(self, account_id):
        return running(self.data_dir, account_id) or (self._account_views and account_id in self._account_views.sessions)

    def _open_embedded(self, payload):
        self._start_embedded(payload)
        return self._snapshot({})

    def _start_embedded(self, payload):
        if self._account_views is None:
            raise ValueError("内嵌工作区尚未就绪，请使用外部浏览器。")
        with self.runtime.reserve(payload["id"]) as (workspace, account):
            proxy = workspace["proxies"].get(account["proxyId"])

            def verify(port):
                self._check_launch_exit(workspace, account, payload.get("acceptedExitIp"), port)

            self._account_views.open(account, proxy, workspace.get("clash"), verify_port=verify)

    def _check_launch_exit(self, workspace, account, accepted, port, cancel=None):
        try:
            observed = normalized_ip(check_exit_port(port))
        except SocksFailure as error:
            raise ValueError(SOCKS_ERRORS[str(error)]) from None
        except ExitCheckError as error:
            raise ValueError(f"{error}。已暂停开号。") from None
        except (OSError, HTTPException):
            observed = None
        if cancel is not None and cancel.is_set():
            raise InterruptedError
        if not observed:
            raise ValueError("未能检测出口 IP，已暂停开号。请检查网络后重试。")

        with self.lock:
            identifier = account["id"]
            if self.runtime.reserved(identifier):
                workspace = load(self.data_dir)
                self.runtime.require_route(workspace, identifier)
                account = workspace["accounts"][identifier]
            self.accounts.record_exit(workspace, account, accepted, observed)

    def _reset_account_profile(self, payload):
        identifier = load(self.data_dir)["accounts"][payload["id"]]["id"]
        if self.accounts.active(identifier):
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

    def _library(self, payload):
        action = payload["action"]
        if action == "files":
            files = self.choose_files()
        elif action == "bookmark":
            with self._views_lock:
                identifier = self._account_views.active
                page = self._account_views.bookmark()
                url = conversation_url(page["url"])
        elif action == "copyFile":
            workspace = load(self.data_dir)
            entry = next((x for x in workspace.get("files", []) if x["id"] == payload["id"]), None)
            if not entry or not Path(entry["path"]).is_file():
                raise ValueError("文件已移动或不存在，请重新添加。")
            self._account_views.copy_file(entry["path"])
            return "已复制文件，请在对话框按 Ctrl+V 粘贴。"

        with self.lock:
            workspace = load(self.data_dir)
            if action == "favorite":
                items = workspace.setdefault("favorites", [])
                source = payload["source"]
                key = source.get("skillId") or source["url"]
                match = next((x for x in items if (x.get("skillId") or x.get("url")) == key), None)
                if match:
                    items.remove(match)
                else:
                    items.append(source)
            elif action == "bookmark":
                if identifier not in workspace["accounts"]:
                    raise ValueError("账号已移除。")
                items = workspace.setdefault("bookmarks", [])
                items[:] = [x for x in items if (x["accountId"], x["url"]) != (identifier, url)]
                items.insert(0, {"id": uuid4().hex, "title": page["title"] or "Muse 对话",
                                 "url": url, "accountId": identifier})
            elif action == "files":
                items = workspace.setdefault("files", [])
                for name in files:
                    if not any(x["path"] == str(name) for x in items):
                        items.append({"id": uuid4().hex, "path": str(name), "name": Path(name).name})
            elif action in ("bookmarks", "filesRemove"):
                key = "bookmarks" if action == "bookmarks" else "files"
                workspace[key] = [x for x in workspace.get(key, []) if x["id"] != payload["id"]]
                management.prune_links(workspace, self.data_dir)
            else:
                raise ValueError("未知操作。")
            self._save(workspace)
        return self._snapshot({})

    def _open_bookmark(self, payload):
        item = next((b for b in load(self.data_dir).get("bookmarks", []) if b["id"] == payload["id"]), None)
        if not item:
            raise ValueError("收藏已移除。")
        url = conversation_url(item["url"])
        identifier = item["accountId"]
        if identifier in self._account_views.sessions and self._account_views.has_draft(identifier):
            raise ValueError("该账号有草稿、正在生成或页面暂时无法确认，请先打开账号检查。")
        snapshot = self._open_embedded({**payload, "id": identifier})
        self._account_views.visit_bookmark(identifier, url)
        return snapshot

    def _handoff(self, payload):
        text = payload["text"].strip()
        if not 0 < len(text) <= 32000:
            raise ValueError("请填写 1 至 32000 字的接续内容。")
        snapshot = self._open_embedded(payload)
        draft = "请根据以下上下文继续任务：\n\n" + text
        if self._account_views.fill_skill_draft(payload["id"], draft) == "filled":
            return {**snapshot, "notice": "上下文已填入草稿，请检查后发送。"}
        return {**snapshot, "notice": "没有覆盖现有内容，可复制上下文后粘贴。", "skillCopy": draft}

    def _template(self, payload):
        if payload.get("skillId"):
            with self._skills_lock:
                return read_skill(self.data_dir, payload["skillId"])["raw"]
        return read_community_skill(payload["url"])

    def _use_skill_in_muse(self, payload):
        identifier = payload["id"]
        raw = payload.get("template") or self._template(payload)
        values = payload.get("values", {})
        if any(not values.get(key, "").strip() for key in template_fields(raw)):
            raise ValueError("请填写 Skill 所需参数。")
        raw = PARAMETER.sub(lambda m: values[m[1]].strip(), raw)
        raw = raw.strip()
        if not raw:
            raise ValueError("这个 Skill 还没有正文。")
        if len(raw) > 32_000:
            raise ValueError("Skill 正文太长，请复制内容或上传原文件。")
        draft = f"请按下面的 Skill 完成文末的任务。\n\n{raw}\n\n我的任务："

        with self._views_lock:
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
        return {**self._skills_changed(), "notice": f"已保存 Skill「{saved['name']}」。"}

    def _delete_skill(self, payload):
        delete_skill(self.data_dir, payload["id"])
        with self.lock:
            workspace = load(self.data_dir)
            if "favorites" in workspace:
                workspace["favorites"] = [x for x in workspace["favorites"] if x.get("skillId") != payload["id"]]
            management.prune_links(workspace, self.data_dir)
            self._save(workspace)
        previous = self.data_dir / "skill-history" / payload["id"]
        if previous.is_dir():
            rmtree(previous)
        return {**self._skills_changed(), "notice": "已移除 Skill。"}

    def _import_skill_files(self, _):
        if not self.choose_skill_files:
            raise ValueError("请从桌面工作台导入 Skill 文件。")
        paths = self.choose_skill_files()
        if not paths:
            return None
        count = import_skill_files(self.data_dir, [Path(item) for item in paths])
        return {**self._skills_changed(), "notice": f"已导入 {count} 个 Skill。"}

    def _import_skill_folder(self, _):
        if not self.choose_skill_folder:
            raise ValueError("请从桌面工作台导入 Skill 文件夹。")
        folder = self.choose_skill_folder()
        if not folder:
            return None
        count = import_skill_folder(self.data_dir, Path(folder))
        return {**self._skills_changed(), "notice": f"已从文件夹导入 {count} 个 Skill。"}

    def _import_github_skills(self, payload):
        count, existing = import_github_skills(self.data_dir, payload["url"])
        notice = f"已从 GitHub 导入 {count} 个 Skill。" if count else "这些 GitHub Skill 已在仓库中。"
        if count and existing:
            notice += f"已跳过 {existing} 个重复项。"
        return {**self._skills_changed(), "notice": notice}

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
        if any(self.accounts.active(account_id) for account_id in workspace["accounts"]):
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
        if self.accounts.active(account_id):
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
        if "notifications" in workspace:
            workspace["notifications"] = [n for n in workspace["notifications"] if n["accountId"] != account_id]
        management.prune_links(workspace, self.data_dir)
        if "bookmarks" in workspace:
            workspace["bookmarks"] = [b for b in workspace["bookmarks"] if b["accountId"] != account_id]
        self._save(workspace)
        return self._snapshot({})

    def _open_account(self, payload):
        with self.runtime.reserve(payload["id"]) as (workspace, account):
            return self._launch_browser(workspace, account, payload.get("acceptedExitIp"))

    def _record_https(self, account, ok):
        with self.lock:
            latest = load(self.data_dir)
            self.runtime.require_route(latest, account["id"])
            latest["proxies"][account["proxyId"]]["museCheck"] = {"ok": ok, "at": utc_now()}
            self._save(latest)

    def _launch_browser(self, workspace, account, accepted):
        path = browser_paths(workspace)[account["browser"]]
        if not path or not Path(path).is_file():
            raise ValueError("找不到所选浏览器，请在设置里指定程序路径。")
        if running(self.data_dir, account["id"]):
            return start_worker(self.data_dir, account["id"])
        proxy = workspace["proxies"].get(account["proxyId"])
        if proxy is None:
            self._check_launch_exit(workspace, account, accepted, None)
        else:
            if proxy.get("unavailable"):
                raise ValueError("此账号绑定的 Clash 节点不在当前配置中，请重新选择。")
            with proxy_port(proxy, workspace.get("clash")) as port:
                try:
                    check_https_port(port, urlsplit(MUSE_URL).hostname)
                except SocksFailure as error:
                    self._record_https(account, False)
                    raise ValueError(SOCKS_ERRORS[str(error)]) from None
                except (OSError, HTTPException):
                    self._record_https(account, False)
                    raise ValueError("代理无法建立到 Muse 的 HTTPS 连接。请检查代理地址、认证或证书后重试。") from None
                self._record_https(account, True)
                self._check_launch_exit(workspace, account, accepted, port)
        return start_worker(self.data_dir, account["id"])

    def _close_account(self, payload):
        workspace = load(self.data_dir)
        account = workspace["accounts"][payload["id"]]
        if pid := running(self.data_dir, account["id"]):
            close_windows(pid)
        return "已请求关闭浏览器窗口。"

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
        return SnapshotUpdate()

    def _save_ui(self, payload):
        workspace = load(self.data_dir)
        existing = workspace.get("ui") if isinstance(workspace.get("ui"), dict) else {}
        ui = dict(existing)
        for key in ("autoQuota", "autoUpdate", "compact", "guided"):
            if key in payload and type(payload[key]) is bool:
                ui[key] = payload[key]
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
        if "windowSize" in payload:
            if payload["windowSize"] not in window_layout.SIZES:
                raise ValueError("无效的窗口尺寸。")
            ui["windowSize"] = payload["windowSize"]
        if "performanceMode" in payload:
            mode = payload["performanceMode"]
            if mode not in ("eco", "balanced", "performance"):
                raise ValueError("无效的性能模式。")
            ui["performanceMode"] = mode
            ui["singleAccountMode"] = mode == "eco"
            if self._account_views:
                self._account_views.set_performance_mode(mode)
        elif "singleAccountMode" in payload:
            single = payload["singleAccountMode"]
            if type(single) is not bool:
                raise ValueError("无效的省内存模式设置。")
            ui["performanceMode"] = "eco" if single else "balanced"
            ui["singleAccountMode"] = single
            if self._account_views is not None and hasattr(self._account_views, "set_single_account_mode"):
                self._account_views.set_single_account_mode(single)
        if "allowSharedExit" in payload:
            workspace["allowSharedExit"] = bool(payload["allowSharedExit"])
        workspace["ui"] = ui
        self._save(workspace)
        return SnapshotUpdate()
