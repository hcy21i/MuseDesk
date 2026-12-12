"""Account ordering, bulk edits and quota change records."""
from datetime import datetime, timedelta
from uuid import uuid4


def selected_accounts(workspace, ids):
    accounts = workspace["accounts"]
    if not isinstance(ids, list) or not ids or not all(isinstance(i, str) and i in accounts for i in ids):
        raise ValueError("请选择仍然存在的账号。")
    return [accounts[i] for i in dict.fromkeys(ids)]


def edit_accounts(workspace, payload):
    accounts = workspace["accounts"]
    action = payload["action"]
    selected = selected_accounts(workspace, payload["ids"])
    if action == "move":
        target = accounts[payload["target"]]
        if len(selected) != 1 or bool(selected[0].get("pinned")) != bool(target.get("pinned")):
            raise ValueError("置顶和普通账号请分别排序。")
        order = list(accounts)
        index = order.index(target["id"])
        order.insert(index, order.pop(order.index(selected[0]["id"])))
        workspace["accounts"] = {key: accounts[key] for key in order}
    elif action == "group":
        group = payload["group"].strip()
        if len(group) > 24:
            raise ValueError("分组名最多 24 字。")
        for account in selected:
            account["group"] = group
    elif action in ("pin", "unpin"):
        for account in selected:
            if action == "pin":
                account["pinned"] = True
            else:
                account.pop("pinned", None)
    else:
        raise ValueError("未知账号操作。")


def record_result(workspace, account, previous_error, previous_used):
    at = account["checkedQuotaAt"]
    error = account.get("syncError")
    message = None
    if error:
        if error != previous_error:
            message = "额度同步失败 · " + error
    else:
        used = account["review"]["quotaUsed"]
        day = datetime.fromisoformat(at).astimezone().date()
        cutoff = (day - timedelta(days=29)).isoformat()
        history = [p for p in account.get("quotaHistory", []) if cutoff <= p["day"] < day.isoformat()]
        history.append({"day": day.isoformat(), "at": at, "used": used})
        account["quotaHistory"] = history
        if used >= 90 and (previous_used is None or previous_used < 90 or used == 100 and previous_used != 100):
            message = f"周额度剩余 {100 - used}%"
        elif previous_used is not None and previous_used >= 90 and used < 90:
            message = f"周额度已恢复，剩余 {100 - used}%"
        elif previous_error:
            message = "额度同步已恢复"
    if message:
        events = workspace.setdefault("notifications", [])
        events.insert(0, {"id": uuid4().hex, "accountId": account["id"], "at": at,
                          "message": message, "error": bool(error), "read": False})
        del events[100:]


def manage_notifications(workspace, payload):
    events = workspace.get("notifications", [])
    if payload.get("clearRead") is True:
        workspace["notifications"] = [item for item in events if not item["read"]]
    else:
        for item in events:
            if not payload.get("id") or item["id"] == payload["id"]:
                item["read"] = True
