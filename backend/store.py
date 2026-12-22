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
    return validate_workspace(read_json(config, {"accounts": {}, "proxies": {}, "browsers": {}}))


def validate_workspace(workspace):
    """Use the same persisted format for startup, recovery and encrypted backups."""
    def require(condition):
        if not condition:
            raise ValueError("工作区配置格式错误，请从备份恢复。")

    def text(value):
        return isinstance(value, str) and bool(value.strip())

    require(isinstance(workspace, dict))
    for key in ("accounts", "proxies", "browsers"):
        require(isinstance(workspace.get(key), dict))
    for key in ("ui", "clash"):
        require(isinstance(workspace.get(key, {}), dict))
    require(all(isinstance(path, str) for path in workspace["browsers"].values()))
    ui = workspace.get("ui", {})
    for key in ("theme", "performanceMode", "accountView", "windowSize"):
        require(isinstance(ui.get(key, ""), str))
    for key in ("projects", "files", "bookmarks", "notifications", "favorites"):
        entries = workspace.get(key, [])
        require(isinstance(entries, list) and all(isinstance(item, dict) for item in entries))
    for key, fields in (("files", ("id", "path", "name")), ("bookmarks", ("id", "accountId", "url")),
                        ("notifications", ("id", "accountId", "message")), ("projects", ("id", "name"))):
        for item in workspace.get(key, []):
            require(all(text(item.get(field)) for field in fields))
    for project in workspace.get("projects", []):
        require(all(isinstance(project.get(key), list) for key in ("accounts", "files", "skills")))

    clash = workspace.get("clash", {})
    require(isinstance(clash.get("sources", {}), dict))
    for entry in clash.get("sources", {}).values():
        require(isinstance(entry, dict) and text(entry.get("path")))
    for key in ("source", "core"):
        require(clash.get(key) is None or isinstance(clash[key], str))
    for group in ("accounts", "proxies"):
        for key, item in workspace[group].items():
            require(isinstance(item, dict) and item.get("id") == key and text(item.get("name")))
    normalize_clash(discard_legacy_cli_settings(workspace))
    for proxy in workspace["proxies"].values():
        require(type(proxy.get("localDns", False)) is bool)
        require(proxy.get("dnsMode", "remote") in ("remote", "local", "auto"))
        if proxy.get("scheme") == "clash":
            require(text(proxy.get("source")))
        else:
            require(proxy.get("scheme") in ("http", "socks5h") and text(proxy.get("host")))
            require(type(proxy.get("port")) is int and 1 <= proxy["port"] <= 65535)
            require("secret" in proxy and (proxy["secret"] is None or text(proxy["secret"])))
    for key, account in workspace["accounts"].items():
        require(re.fullmatch(r"[a-zA-Z0-9_-]+", key))
        require(isinstance(account.get("browser"), str) and account["browser"] in BROWSERS)
        require("proxyId" in account)
        pid = account["proxyId"]
        require(pid is None or (text(pid) and pid in workspace["proxies"]))
        require(isinstance(account.get("review", {}), dict))
        for field in ("note", "language", "group", "avatar"):
            require(isinstance(account.get(field, ""), str))
        history = account.get("quotaHistory", [])
        require(isinstance(history, list) and all(isinstance(point, dict) and text(point.get("day"))
                                                  for point in history))
    return workspace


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


def proxy_endpoint(value, default_scheme="http"):
    if default_scheme not in ("http", "socks5"):
        raise ValueError("请选择 HTTP 或 SOCKS5。")
    value = value.strip()
    if "://" not in value and "[" not in value and value.count(":") == 3:
        host, port, username, password = value.split(":", 3)
        endpoint = urlsplit(f"{default_scheme}://{host}:{port}")
    else:
        endpoint = urlsplit(value if "://" in value else default_scheme + "://" + value)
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
