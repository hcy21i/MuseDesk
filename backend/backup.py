from datetime import datetime
import json

import win32crypt
from pywintypes import error as WindowsError

from backend.store import validate_workspace, write_bytes

EXTENSION = ".musedesk"


def export_settings(path, workspace):
    if not path.name.lower().endswith(EXTENSION):
        path = path.with_name(path.name + EXTENSION)
    raw = json.dumps({"version": 1, "workspace": workspace}, ensure_ascii=False).encode()
    encrypted = win32crypt.CryptProtectData(raw, "Muse Desk backup", None, None, None, 1)
    write_bytes(path, encrypted)
    return path


def read_settings(path):
    try:
        _, raw = win32crypt.CryptUnprotectData(path.read_bytes(), None, None, None, 1)
        payload = json.loads(raw)
        if payload["version"] != 1:
            raise ValueError
        return validate_workspace(payload["workspace"])
    except (OSError, ValueError, KeyError, TypeError, WindowsError):
        raise ValueError("无法读取备份。请选择由当前 Windows 用户创建的 Muse Desk 备份。") from None


def backup_name():
    return f"MuseDesk-{datetime.now():%Y%m%d-%H%M%S-%f}{EXTENSION}"
