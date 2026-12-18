"""Local workspace maintenance and access control."""
import hashlib
import hmac
import os
from pathlib import Path
import re
import shutil
import tempfile
from time import monotonic
from uuid import uuid4

from backend.backup import backup_name, export_settings
from backend.skills import list_skills
from backend.store import load, read_json, write_json


class DeskLock:
    def __init__(self, root):
        self.path = root / "lock.json"
        self.locked = self.path.exists()
        self.retry = 0

    def verify(self, pin):
        if monotonic() < self.retry:
            raise ValueError("请稍后再试。")
        record = read_json(self.path, None)
        if record is None and not self.locked and not self.path.exists():
            return
        if not isinstance(record, dict) or not record:
            raise ValueError("工作台锁文件损坏。")
        digest = hashlib.pbkdf2_hmac("sha256", pin.encode(), bytes.fromhex(record["salt"]), 600000)
        if not hmac.compare_digest(record["hash"], digest.hex()):
            self.retry = monotonic() + 2
            raise ValueError("密码不正确，请等待 2 秒再试。")
        self.retry = 0

    def configure(self, old, pin):
        self.verify(old)
        if not pin:
            self.path.unlink(missing_ok=True)
            return
        if not 6 <= len(pin.strip()) <= 128:
            raise ValueError("密码长度应为 6 至 128 个字符。")
        salt = os.urandom(16)
        digest = hashlib.pbkdf2_hmac("sha256", pin.encode(), salt, 600000)
        write_json(self.path, {"salt": salt.hex(), "hash": digest.hex()})


def valid_members(workspace, root):
    return {"accounts": set(workspace["accounts"]),
            "files": {item["id"] for item in workspace.get("files", [])},
            "skills": {item["id"] for item in list_skills(root)}}


def change_project(workspace, root, payload):
    projects = workspace.setdefault("projects", [])
    identifier = payload.get("id")
    current = next((p for p in projects if p["id"] == identifier), None)
    if identifier and not current:
        raise ValueError("项目不存在。")
    if payload.get("delete"):
        projects.remove(current)
        return
    name = payload["name"].strip()
    if not name or len(name) > 60 or any(p is not current and p["name"].casefold() == name.casefold() for p in projects):
        raise ValueError("请输入不重复的项目名称，最多 60 字。")
    item = {"name": name, "id": identifier or uuid4().hex, "notes": payload.get("notes", "").strip()}
    for key, allowed in valid_members(workspace, root).items():
        item[key] = list(dict.fromkeys(payload.get(key, [])))
        if not allowed.issuperset(item[key]):
            raise ValueError("部分项目资源已移除，请刷新后重试。")
    if current:
        current.update(item)
    else:
        projects.append(item)


def prune_links(workspace, root, missing=False):
    count = 0
    if missing:
        for key, keep in (
            ("files", lambda f: Path(f["path"]).is_file()),
            ("bookmarks", lambda b: b["accountId"] in workspace["accounts"]),
        ):
            entries = workspace.get(key, [])
            kept = [item for item in entries if keep(item)]
            count += len(entries) - len(kept)
            if len(entries) != len(kept):
                workspace[key] = kept
    if workspace.get("projects") or missing:
        members = valid_members(workspace, root)
        for project in workspace.get("projects", []):
            for key, allowed in members.items():
                refs = project[key]
                project[key] = [ref for ref in refs if ref in allowed]
                count += len(refs) - len(project[key])
        if missing and "favorites" in workspace:
            items = workspace["favorites"]
            workspace["favorites"] = [f for f in items if "skillId" not in f or f["skillId"] in members["skills"]]
            count += len(items) - len(workspace["favorites"])
    return count


def storage(root):
    sizes = {}
    for key in ("profiles", "profile-backups", "skills", "skill-history", "backups"):
        total = 0
        for folder, dirs, files in os.walk(root / key):
            for name in files:
                try:
                    total += (Path(folder) / name).stat().st_size
                except FileNotFoundError:
                    pass
        sizes[key] = total
    archives = [p.name for p in (root / "profile-backups").glob("*")
                if re.fullmatch(r"[a-zA-Z0-9_-]+-[0-9]{8}-[0-9]{6}-[0-9]{6}", p.name) and p.is_dir()]
    return {"sizes": sizes, "archives": sorted(archives, reverse=True)}


def diagnose(app, repair):
    root = app.data_dir
    workspace = load(root)
    issues = []
    try:
        root.mkdir(exist_ok=True, parents=True)
        with tempfile.TemporaryFile(dir=root):
            pass
    except OSError:
        issues.append("数据目录无法写入，请将程序移到当前用户可写的位置。")
    if shutil.disk_usage(root.parent).free < 512 * 1024 ** 2:
        issues.append("磁盘可用空间不足 512 MB，请释放空间。")
    for kind, path in app.snapshots.browser_paths(workspace).items():
        if not path or not Path(path).is_file():
            issues.append(f"{kind} 外部浏览器不可用，请在设置中选择安装路径。")
    clash = workspace.get("clash", {})
    if clash.get("sources") and not Path(clash.get("core") or app.proxies.detected_core or "").is_file():
        issues.append("未找到 Mihomo，请在代理池选择内核。")
    for source in clash.get("sources", {}).values():
        if not Path(source["path"]).is_file():
            issues.append("Clash 配置文件已移动，请重新导入。")
    for account in workspace["accounts"].values():
        pid = account.get("proxyId")
        proxy = workspace["proxies"].get(pid)
        if pid and (not proxy or proxy.get("unavailable") or proxy.get("exitError")):
            issues.append(account["name"] + " 的代理异常，请在代理池检测并重新绑定。")
        if account.get("syncError"):
            issues.append(account["name"] + " 额度同步失败，请检查登录并重新更新。")
    count = prune_links(workspace, root, True)
    if count and repair:
        export_settings(root / "backups" / backup_name(), load(root))
        app._save(workspace)
    return {"issues": issues, "broken": count if not repair else 0, "fixed": count if repair else 0}
