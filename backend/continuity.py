"""Select a portable workspace, keep recovery checkpoints and verify migrations."""
import hashlib
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import re
import shutil
import tempfile

from backend.backup import backup_name, export_settings, read_settings
from backend.store import load, read_json, write_json

log = logging.getLogger("musedesk")
log.addHandler(logging.NullHandler())
DATA_NAME = "MuseDeskData"


def workspace_key(root):
    # Match the mutex used by versions through 1.0.0.
    return hashlib.sha256(str(root.resolve()).lower().encode()).hexdigest()[:24]


def select_data(root, registry, choose):
    local = root / DATA_NAME
    if local.exists() and any(p.name != "runtime" for p in local.iterdir()):
        return local.resolve()
    known = read_json(registry, {})
    if not isinstance(known, dict):
        raise ValueError("工作区位置记录损坏，请检查 " + str(registry))
    if known.get("directory"):
        previous = Path(known["directory"])
        if previous.name != DATA_NAME or not previous.is_absolute() or not previous.is_dir() or not any(previous.iterdir()):
            raise ValueError("上次使用的数据目录不可用。请连接原磁盘或恢复该目录后重试。\n" + str(previous))
        return previous.resolve()

    # Older portable layouts: MuseDesk/ and vX.Y.Z/MuseDesk/ side by side.
    base = root.parent
    if re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+|current", base.name):
        base = base.parent
    candidates = [base / "current" / "MuseDesk" / DATA_NAME, base / "MuseDesk" / DATA_NAME]
    candidates.extend(p / "MuseDesk" / DATA_NAME for p in base.glob("v*.*.*")
                      if re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", p.name))
    found = [p for p in candidates if (p / "workspace.json").is_file()]
    for path in sorted(found, key=lambda p: (p / "workspace.json").stat().st_mtime, reverse=True):
        if choose(path):
            return path.resolve()
    return local.resolve()


def start_log(data):
    runtime = data / "runtime"
    runtime.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(runtime / "desktop.log", maxBytes=512_000, backupCount=2, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log.setLevel(logging.INFO)
    log.addHandler(handler)


def checkpoint(data):
    if not (data / "workspace.json").is_file():
        return
    path = export_settings(data / "backups" / ("upgrade-" + backup_name()), load(data))
    read_settings(path)
    log.info("upgrade checkpoint verified")


def begin_session(data, version):
    state = data / "runtime" / "session.json"
    try:
        last = read_json(state, {})
    except ValueError:
        last = {"active": True}
    if not isinstance(last, dict):
        last = {"active": True}
    interrupted = bool(last.get("active"))
    log.info("start version=%s interrupted=%s", version, interrupted)
    try:
        config = load(data)
    except (ValueError, KeyError, TypeError, AttributeError):
        log.warning("workspace unreadable, recovery required")
        return True
    if last.get("version") != version:
        checkpoint(data)
    if not (data / "workspace.json").exists():
        write_json(data / "workspace.json", config)
    write_json(state, {"version": version, "active": True})
    return interrupted


def end_session(data, version):
    try:
        config = load(data)
    except (ValueError, KeyError, TypeError, AttributeError):
        log.warning("keeping previous recovery checkpoint")
        return
    export_settings(data / "backups" / "last-clean.musedesk", config)
    write_json(data / "runtime" / "session.json", {"version": version, "active": False})
    log.info("clean exit")


def copy_workspace(source, destination):
    source = source.resolve()
    destination = destination.resolve()
    if destination.exists() or destination.is_relative_to(source):
        raise ValueError("请选择工作区之外且尚无 MuseDeskData 的目录。")
    load(source)
    if not (source / "workspace.json").is_file():
        raise ValueError("找不到原工作区配置。")

    def inventory(root):
        files = {}
        for parent, dirs, names in os.walk(root, onerror=fail):
            folder = Path(parent)
            if folder == root and "runtime" in dirs:
                dirs.remove("runtime")
            for name in [*dirs, *names]:
                path = folder / name
                if path.is_symlink() or path.is_junction():
                    raise ValueError("工作区含链接或目录联接，请检查后重试。")
            for name in names:
                path = folder / name
                stat = path.stat()
                files[path.relative_to(root)] = (stat.st_size, stat.st_mtime_ns)
        return files

    def fail(error):
        raise error

    def digest(path):
        with path.open("rb") as stream:
            return hashlib.file_digest(stream, "sha256").digest()

    files = inventory(source)
    if shutil.disk_usage(destination.parent).free < sum(item[0] for item in files.values()):
        raise ValueError("目标磁盘空间不足。")
    with tempfile.TemporaryDirectory(dir=destination.parent, prefix=".muse-copy-") as temp:
        stage = Path(temp) / DATA_NAME
        shutil.copytree(source, stage, ignore=lambda folder, _: ["runtime"] if Path(folder) == source else [])
        if (inventory(stage).keys() != files.keys()
                or any(digest(source / rel) != digest(stage / rel) for rel in files)
                or inventory(source) != files):
            raise ValueError("复制期间数据发生变化或校验失败，未启用副本。")
        stage.rename(destination)
    log.info("migration verified files=%d", len(files))
    return len(files)
