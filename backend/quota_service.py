"""Quota scheduling within a request, progress, cancellation and review records."""
from datetime import datetime, timezone
from threading import Event
from time import monotonic

from backend import dashboard
from backend.account_runtime import utc_now
from backend.quota_parser import parse_usage_text
from backend.snapshot import SnapshotUpdate
from backend.store import load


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


class QuotaService:
    def __init__(self, runtime, verify_exit):
        self.runtime = runtime
        self.data_dir = runtime.data_dir
        self.lock = runtime.lock
        self.verify_exit = verify_exit
        self.progress = None
        self._cancel = None
        self._paused_until = 0

    def save_review(self, payload):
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
        self.runtime.save(workspace)
        return SnapshotUpdate()

    def schedule(self, views, notify):
        # The bridge runs this request on its own worker. The caller only reports
        # that the account page has been visible and idle for the grace period.
        if views is None:
            return {"retryAfter": 60}
        result = self.refresh(views, notify, mode="auto", scheduled=True)
        return {"retryAfter": 30, **result}

    def cancel(self, _):
        self._paused_until = monotonic() + 3600
        if self._cancel is not None:
            self._cancel.set()
        if self.progress is not None:
            self.progress = {**self.progress, "cancelling": True}
        return ""

    def refresh(self, views, notify, only=None, accepted=None, mode=None, ids=None, *,
                scheduled=False, interrupted=False):
        with self.lock:
            if mode == "auto":
                remaining = self._paused_until - monotonic()
                if remaining > 0:
                    return {"retryAfter": remaining} if scheduled else SnapshotUpdate()
                if interrupted or self.progress is not None or getattr(views, "active", None):
                    return {"retryAfter": 30} if scheduled else SnapshotUpdate()
            if views is None or not hasattr(views, "inspect_quota"):
                raise ValueError("内嵌工作区尚未就绪，无法自动查询额度。")
            if self.progress is not None:
                raise ValueError("额度自动更新正在进行。")
            workspace = load(self.data_dir)
            if mode == "auto" and workspace.get("ui", {}).get("autoQuota") is False:
                return {"retryAfter": 60} if scheduled else SnapshotUpdate()
            targets = [workspace["accounts"][only]] if only else list(workspace["accounts"].values())
            if ids is not None:
                targets = dashboard.selected_accounts(workspace, ids)
            if mode == "failed":
                targets = [a for a in targets if a.get("syncError")]
            elif mode == "auto":
                now = datetime.now(timezone.utc).timestamp()
                delay = 3600
                for candidate in targets:
                    identifier = candidate["id"]
                    if identifier in views.sessions:
                        continue
                    if self.runtime.reserved(identifier):
                        delay = min(delay, 30)
                        continue
                    checked = candidate.get("checkedQuotaAt")
                    wait = datetime.fromisoformat(checked).timestamp() + 3600 - now if checked else 0
                    if wait <= 0:
                        # Allow interactive work between automatic probes.
                        targets = [candidate]
                        break
                    delay = min(delay, wait)
                else:
                    return {"retryAfter": max(1, delay)} if scheduled else SnapshotUpdate()
            if not targets:
                raise ValueError("还没有可更新的账号。")
            cancel = Event()
            self._cancel = cancel
            self.progress = {"done": 0, "total": len(targets), "current": targets[0]["name"], "cancelling": False}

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
                with self.runtime.reserve(target["id"]) as (workspace, account):
                    if mode == "auto" and (account["id"] in views.sessions or getattr(views, "active", None)):
                        return SnapshotUpdate()
                    target_name = account["name"]
                    proxy = workspace["proxies"].get(account["proxyId"]) if account["proxyId"] else None
                    clash = workspace.get("clash")
                    with self.lock:
                        self.progress = {
                            "done": index,
                            "total": len(targets),
                            "current": account["name"],
                            "cancelling": cancel.is_set(),
                        }

                    def verify(port):
                        self.verify_exit(workspace, account, accepted if only else None, port, cancel)

                    try:
                        result = views.inspect_quota(
                            account, proxy, clash, verify_port=verify, cancel_event=cancel,
                        )
                    except InterruptedError:
                        cancelled = True
                        break
                    except (ValueError, OSError, RuntimeError) as error:
                        with self.lock:
                            latest = load(self.data_dir)
                            self.runtime.require_route(latest, account["id"])
                            current = latest["accounts"].get(account["id"])
                            if current is not None:
                                current["checkedQuotaAt"] = utc_now()
                                previous_error = current.get("syncError")
                                current["syncError"] = str(error) if isinstance(error, ValueError) else "网络或浏览器连接失败"
                                dashboard.record_result(latest, current, previous_error, None)
                                self.runtime.save(latest)
                        if only and isinstance(error, ValueError):
                            raise
                        failed += 1
                        with self.lock:
                            if self.progress is not None:
                                self.progress = {**self.progress, "done": index + 1}
                        continue

                    with self.lock:
                        latest = load(self.data_dir)
                        self.runtime.require_route(latest, account["id"])
                        current = latest["accounts"].get(account["id"])
                        if current is not None:
                            previous_error = current.get("syncError")
                            prev = current.get("review") or {}
                            current["checkedQuotaAt"] = utc_now()
                            status = result.get("status")
                            parsed = parse_usage_text(result.get("text") or "") if status == "ok" else None
                            if status == "needsLogin":
                                current["syncError"] = "需要登录"
                                current["review"] = {**prev, "sessionState": "needsLogin", "updatedAt": utc_now()}
                                needs_login += 1
                            elif parsed is not None:
                                last_parsed = parsed
                                review_entry = {
                                    "sessionState": "signedIn",
                                    "quotaUsed": parsed["quotaUsed"],
                                    "quotaReset": parsed["quotaReset"],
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
                                current["syncedQuotaAt"] = current["checkedQuotaAt"]
                                current.pop("syncError", None)
                                current["review"] = review_entry
                                if (notify and prev.get("quotaUsed") == 100 and parsed["quotaUsed"] < 100):
                                    notify("有账号的周额度已恢复，打开工作台查看。")
                                updated += 1
                            else:
                                stage = result.get("stage")
                                reason = {
                                    "loading": "额度页面加载超时",
                                    "settings": "未找到设置入口",
                                    "opening": "设置面板未打开",
                                    "panel": "未找到用量内容",
                                    "missingTab": "设置中未加载用量选项",
                                }.get(stage, "未定位到用量面板")
                                if status == "ok":
                                    reason = "额度格式无法解析"
                                current["syncError"] = reason
                                if stage == "loading":
                                    failed += 1
                                else:
                                    partial += 1
                            dashboard.record_result(latest, current, previous_error, prev.get("quotaUsed"))
                            self.runtime.save(latest)
                        if self.progress is not None:
                            self.progress = {**self.progress, "done": index + 1}
        finally:
            with self.lock:
                self.progress = None
                self._cancel = None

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
            elif partial or (failed and current and current.get("syncError")):
                reason = current["syncError"]
                notice = f"「{target_name}」{reason}，请打开账号核对设置中的用量。"
            else:
                notice = f"未能读取「{target_name}」的额度页面，请确认网络或打开账号查看。"
        else:
            parts = []
            if updated:
                parts.append(f"已更新 {updated} 个")
            if needs_login:
                parts.append(f"需登录 {needs_login} 个")
            if partial:
                parts.append(f"未读到额度 {partial} 个")
            if failed:
                parts.append(f"失败 {failed} 个")
            if not parts:
                notice = "已停止额度更新。"
            else:
                prefix = "已停止自动更新：" if cancelled else "额度更新完成："
                notice = prefix + "，".join(parts) + "。"

        return SnapshotUpdate(notice=notice)
