import base64
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from urllib.parse import unquote, urlsplit

import win32crypt

FROZEN = getattr(sys, "frozen", False)
ROOT = Path(sys.executable).resolve().parent if FROZEN else Path(__file__).resolve().parents[1]
ASSETS = Path(sys._MEIPASS) if FROZEN else ROOT
DATA = ROOT / "MuseDeskData"
BROWSERS = {"chrome": "Chrome", "edge": "Edge"}
LANGUAGES = {
    "": "跟随系统",
    "en-US": "英语（美国）",
    "en-GB": "英语（英国）",
    "ja-JP": "日语",
    "zh-CN": "简体中文",
    "zh-TW": "繁体中文",
    "de-DE": "德语",
}


def read_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default


def write_json(path, data):
    write_bytes(path, json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8"))


def write_bytes(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="wb", dir=path.parent, delete=False) as file:
        temporary = Path(file.name)
        try:
            file.write(data)
            file.close()
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


def load(data_dir):
    config = data_dir / "workspace.json"
    if not config.exists() and any((data_dir / name).exists() for name in ("profiles", "backups", "runtime/session.json")):
        raise ValueError("工作区配置文件缺失，请从备份恢复。")
    workspace = read_json(config, {"accounts": {}, "proxies": {}, "browsers": {}})
    if not isinstance(workspace, dict) or not all(isinstance(workspace.get(key), dict)
                                                  for key in ("accounts", "proxies", "browsers")):
        raise ValueError("工作区配置格式错误，请从备份恢复。")
    return normalize_clash(discard_legacy_cli_settings(workspace))


def discard_legacy_cli_settings(workspace):
    for account in workspace["accounts"].values():
        account.pop("cliKeyEnv", None)
    return workspace


def normalize_clash(workspace):
    """Migrate legacy single-source Clash metadata to the multi-source layout."""
    clash = workspace.get("clash")
    if not isinstance(clash, dict):
        return workspace
    sources = clash.get("sources")
    if not isinstance(sources, dict):
        sources = {}
        clash["sources"] = sources
    legacy_source = clash.get("source")
    if isinstance(legacy_source, str) and legacy_source.strip():
        try:
            key = str(Path(legacy_source).resolve()).casefold()
        except OSError:
            key = legacy_source.casefold()
        if not sources and key not in sources:
            sources[key] = {
                "path": legacy_source,
                "label": "",
                "filter": clash.get("filter", "") if isinstance(clash.get("filter"), str) else "",
                "exclude": clash.get("exclude", "") if isinstance(clash.get("exclude"), str) else "",
            }
    for proxy in (workspace.get("proxies") or {}).values():
        if isinstance(proxy, dict) and proxy.get("scheme") == "clash" and not proxy.get("source"):
            if isinstance(legacy_source, str) and legacy_source.strip():
                proxy["source"] = legacy_source
    return workspace


def proxy_endpoint(value):
    value = value.strip()
    if "://" not in value and "[" not in value and value.count(":") == 3:
        host, port, username, password = value.split(":", 3)
        endpoint = urlsplit(f"http://{host}:{port}")
    else:
        endpoint = urlsplit(value if "://" in value else "http://" + value)
        username, password = unquote(endpoint.username or ""), unquote(endpoint.password or "")

    if endpoint.scheme not in {"http", "socks5", "socks5h"}:
        raise ValueError("代理协议必须为 HTTP 或 SOCKS5。")
    try:
        port = endpoint.port
    except ValueError:
        raise ValueError("代理端口必须是 1–65535 之间的整数。") from None
    if not port:
        raise ValueError("代理端口必须是 1–65535 之间的整数。")
    if (
        not endpoint.hostname
        or re.search(r"[^\w.:%-]", endpoint.hostname)
        or endpoint.path not in {"", "/"}
        or endpoint.query
        or endpoint.fragment
        or (password and not username)
    ):
        raise ValueError("代理格式无效，请填写 HTTP 或 SOCKS5 地址。")
    scheme = "socks5h" if endpoint.scheme.startswith("socks5") else "http"
    credentials = [username, password]
    if username:
        if scheme == "http" and (":" in username or "\n" in username or "\r" in username):
            raise ValueError("HTTP 代理用户名包含无效字符。")
        if scheme == "socks5h" and any(not 1 <= len(part.encode()) <= 255 for part in credentials):
            raise ValueError("SOCKS5 用户名和密码均需为 1–255 字节。")
    return {"scheme": scheme, "host": endpoint.hostname, "port": port}, credentials


def seal(credentials):
    if not credentials[0]:
        return None
    raw = json.dumps(credentials, ensure_ascii=False).encode()
    return base64.b64encode(win32crypt.CryptProtectData(raw, "Muse Desk", None, None, None, 1)).decode()


def unseal(value):
    if value is None:
        return "", ""
    _, raw = win32crypt.CryptUnprotectData(base64.b64decode(value), None, None, None, 1)
    return json.loads(raw)
