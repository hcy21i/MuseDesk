from contextlib import contextmanager
from ctypes import windll
from functools import lru_cache
from hashlib import md5, sha256
from http.client import HTTPConnection, HTTPException
from ipaddress import ip_address
import json
import os
from pathlib import Path
import re
from secrets import token_urlsafe
from shutil import which
import socket
import subprocess
from tempfile import TemporaryDirectory
from threading import Lock
import time
import winreg

import psutil
import yaml

from backend.store import ASSETS, FROZEN
from backend.windows_network import mihomo_network_config

CORE_NAMES = ("verge-mihomo.exe", "verge-mihomo-alpha.exe", "mihomo.exe")
_spawn_lock = Lock()
BUILTIN = {"DIRECT", "REJECT", "REJECT-DROP", "PASS", "COMPATIBLE"}
INFO_NODE = re.compile(r"^\s*(?:[^\w\s]+\s*)?(?:\u5269\u4f59\u6d41\u91cf|\u5269\u9918\u6d41\u91cf|\u5957\u9910\u5230\u671f|\u5230\u671f\u65f6\u95f4|\u8ddd\u79bb\u4e0b\u6b21\u91cd\u7f6e|traffic remaining|expire time)\s*[:\uff1a]", re.I)


def clash_source_key(value):
    try:
        return str(Path(value).resolve()).casefold()
    except OSError:
        return str(value).casefold()


def verge_homes():
    if base := os.environ.get("APPDATA"):
        for name in ("io.github.clash-verge-rev.clash-verge-rev", "io.github.clash-verge-rev.clash-verge-rev.dev", "clash-verge"):
            yield Path(base) / name


@lru_cache(maxsize=12)
def _profile_index(path, mtime_ns, size):
    return read_yaml(path)


def verge_profiles():
    profiles = []
    for home in verge_homes():
        try:
            path = home / "profiles.yaml"
            stat = path.stat()
            index = _profile_index(path, stat.st_mtime_ns, stat.st_size)
        except (ValueError, OSError):
            continue
        items = index.get("items")
        if not isinstance(items, list):
            continue
        for item in items:
            if not isinstance(item, dict) or item.get("type") not in {"remote", "local"}:
                continue
            file = item.get("file")
            if not isinstance(file, str) or Path(file).name != file:
                continue
            path = home / "profiles" / file
            if path.is_file():
                profiles.append({"name": item.get("name") or file, "path": str(path)})
    return profiles


def installation_dirs():
    uninstall = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
            try:
                with winreg.OpenKey(hive, uninstall, 0, winreg.KEY_READ | view) as root:
                    for index in range(winreg.QueryInfoKey(root)[0]):
                        with winreg.OpenKey(root, winreg.EnumKey(root, index)) as entry:
                            try:
                                name = winreg.QueryValueEx(entry, "DisplayName")[0]
                                if "clash verge" not in name.lower():
                                    continue
                                for key in ("InstallLocation", "DisplayIcon", "UninstallString"):
                                    try:
                                        value = winreg.QueryValueEx(entry, key)[0].strip()
                                    except OSError:
                                        continue
                                    match = re.match(r'^"?(.+?\.exe)(?:"|,|\s|$)', value, re.I)
                                    path = Path(match[1]).parent if match else Path(value.strip('"'))
                                    if path.is_absolute():
                                        yield path
                            except OSError:
                                continue
            except OSError:
                continue


def detect_core():
    for process in psutil.process_iter(["name", "exe"]):
        if (process.info["name"] or "").lower() in CORE_NAMES and process.info["exe"]:
            return process.info["exe"]
    directories = list(installation_dirs())
    for variable in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        if base := os.environ.get(variable):
            directories.extend(Path(base) / folder for folder in ("Clash Verge", "Programs/Clash Verge"))
    for name in CORE_NAMES:
        if path := which(name):
            return path
        for folder in directories:
            path = folder / name
            if path.is_file():
                return str(path)
    return ""


def read_yaml(path):
    try:
        document = yaml.safe_load(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, yaml.YAMLError):
        raise ValueError("无法读取 Clash YAML，请检查文件路径和格式。") from None
    if not isinstance(document, dict):
        raise ValueError("Clash YAML 的顶层需要是一个映射。")
    return document


def provider_entries(provider, source):
    if provider.get("type") == "inline":
        return provider.get("payload") or []
    file = provider.get("path")
    if not file and provider.get("type") == "http" and isinstance(provider.get("url"), str):
        file = "proxies/" + md5(provider["url"].encode(), usedforsecurity=False).hexdigest()
    if not isinstance(file, str):
        return None
    for root in (source.parent, *verge_homes()):
        for path in (root / file, root / Path(file).name) if not provider.get("path") else (root / file,):
            if path.is_file():
                return read_yaml(path).get("proxies") or []
    return None


def matches_node(name, include="", exclude=""):
    def terms(value):
        return [part.casefold() for part in re.split(r"[\s|,，、]+", value) if part]

    name = name.casefold()
    includes = terms(include)
    return (not includes or any(term in name for term in includes)) and not any(term in name for term in terms(exclude))


def informational_node(name):
    if INFO_NODE.match(name):
        return True
    label = name.strip().lstrip("📢📣⚠️🔔🌐🆘 ").casefold()
    return (
        label.startswith(("http://", "https://", "有问题", "遇到问题", "通知", "公告", "剩余流量", "剩餘流量", "套餐到期", "到期时间"))
        or (label.startswith(("官网", "官網", "备用", "備用", "订阅", "客服")) and ("http" in label or "://" in label))
    )


def read_configuration(path, name_filter="", exclude_filter=""):
    source = Path(path)
    document = read_yaml(source)
    nodes, providers, groups = {}, {}, {}
    stats = {"duplicates": 0, "skipped": 0, "missingProviders": 0}

    def collect(entries, override=None, include=None, exclude=None):
        names = []
        if not isinstance(entries, list):
            stats["skipped"] += 1
            return names
        fields = override or {}
        for node in entries:
            if not isinstance(node, dict):
                stats["skipped"] += 1
                continue
            node = {**node, **{key: value for key, value in fields.items()
                               if key not in {"additional-prefix", "additional-suffix"}}}
            name, kind, port = node.get("name"), node.get("type"), node.get("port")
            if isinstance(port, str) and re.fullmatch(r"[0-9]{1,5}", port.strip()):
                port = int(port)
            if (
                not isinstance(name, str) or not name.strip() or informational_node(name)
                or not isinstance(node.get("server"), str) or not node["server"].strip()
                or not isinstance(kind, str) or not kind or kind.lower() in {"direct", "reject", "pass", "dns", "compatible"}
                or type(port) is not int or not 1 <= port <= 65535
                or (include and not include.search(name)) or (exclude and exclude.search(name))
            ):
                stats["skipped"] += 1
                continue
            name = f"{fields.get('additional-prefix', '')}{name}{fields.get('additional-suffix', '')}"
            node = {**node, "name": name, "port": port}
            if name in nodes:
                stats["duplicates"] += 1
                if node != nodes[name]:
                    stamp = sha256(yaml.safe_dump(node, sort_keys=True).encode()).hexdigest()[:8]
                    alias = f"{name} [{stamp}]"
                    while alias in nodes and nodes[alias] != {**node, "name": alias}:
                        alias += "·"
                    name = alias
            nodes[name] = {**node, "name": name}
            names.append(name)
        return names

    collect(document.get("proxies") or [])
    provider_configs = document.get("proxy-providers") or {}
    if not isinstance(provider_configs, dict):
        raise ValueError("proxy-providers 须为按名称定义的映射。")
    for name, provider in provider_configs.items():
        if not isinstance(provider, dict):
            continue
        try:
            entries = provider_entries(provider, source)
            if entries is None:
                stats["missingProviders"] += 1
                continue
            include = re.compile(provider["filter"]) if provider.get("filter") else None
            exclude = re.compile(provider["exclude-filter"]) if provider.get("exclude-filter") else None
        except (ValueError, re.error):
            stats["missingProviders"] += 1
            continue
        override = provider.get("override")
        providers[name] = collect(entries, override if isinstance(override, dict) else None, include, exclude)
    for group in document.get("proxy-groups") or []:
        if not isinstance(group, dict) or not isinstance(group.get("name"), str):
            continue
        group = dict(group)
        members = list(group.pop("proxies", []) or [])
        for provider in group.pop("use", []) or []:
            members.extend(providers.get(provider, []))
        if group.pop("include-all", False):
            members.extend(nodes)
        if group.pop("include-all-proxies", False):
            members.extend(nodes)
        if group.pop("include-all-providers", False):
            for names in providers.values():
                members.extend(names)
        groups[group["name"]] = {**group, "proxies": list(dict.fromkeys(member for member in members if isinstance(member, str)))}
    for group in groups.values():
        group["proxies"] = [name for name in group["proxies"] if name in nodes or name in groups or name in BUILTIN]
    if not nodes and stats["missingProviders"]:
        raise ValueError("未找到可用节点。请先在 Clash Verge 更新订阅，确保代理集合缓存已下载。")
    if not nodes and "proxies" not in document and "proxy-providers" not in document:
        raise ValueError("该 YAML 没有 proxies 或 proxy-providers 节点列表。")
    visible = [name for name in nodes if matches_node(name, name_filter, exclude_filter)]
    return nodes, groups, visible, stats


def read_nodes(path):
    return read_configuration(path)[0]


def route_config(nodes, groups, name):
    selected, selected_groups, active = {}, {}, set()

    def visit(current):
        if not isinstance(current, str) or current in active:
            raise ValueError("Clash 节点的前置代理无效或存在循环引用。")
        if current in selected or current in selected_groups or current in BUILTIN:
            return
        active.add(current)
        if current in nodes:
            node = nodes[current]
            if dialer := node.get("dialer-proxy"):
                visit(dialer)
            selected[current] = node
        elif current in groups:
            group = groups[current]
            if not group["proxies"]:
                raise ValueError("前置策略组没有可用节点，请检查代理集合缓存。")
            for member in group["proxies"]:
                visit(member)
            selected_groups[current] = group
        else:
            raise ValueError("所选 Clash 节点或其前置代理不可用，请同步配置后重新选择。")
        active.remove(current)

    visit(name)
    return {"proxies": list(reversed(selected.values())), "proxy-groups": list(selected_groups.values())}


def selected_nodes(nodes, name):
    return route_config(nodes, {}, name)["proxies"]


def node_revision(nodes, groups, name):
    try:
        config = route_config(nodes, groups, name)
    except ValueError:
        return None
    return sha256(yaml.safe_dump(config, sort_keys=True).encode()).hexdigest()


def local_server(host):
    if host.rstrip(".").casefold() == "localhost":
        return True
    try:
        return ip_address(host.strip("[]")).is_loopback
    except ValueError:
        return False



def _mihomo_route(proxy, clash):
    core = Path(clash.get("core") or detect_core()).resolve()
    if not core.is_file() or core.name.lower() not in CORE_NAMES:
        raise ValueError("未找到 Mihomo 内核，请在代理池选择已安装的 Mihomo 程序。")
    source = proxy.get("source") or clash.get("source", "")
    if not source:
        raise ValueError("找不到该 Clash 节点的源 YAML，请重新导入。")
    nodes, groups, _, _ = read_configuration(source)
    name = proxy["name"]
    if name not in nodes:
        raise ValueError("所选 Clash 节点已不存在，请同步 YAML 后重新选择。")
    selected = route_config(nodes, groups, name)
    network = {} if all(local_server(node["server"]) for node in selected["proxies"]) else mihomo_network_config()
    return core, name, selected, network


def _free_port():
    with socket.socket() as reserved:
        reserved.bind(("127.0.0.1", 0))
        return reserved.getsockname()[1]


def _listener(port, name):
    return {"name": f"muse-{port}", "type": "http", "listen": "127.0.0.1", "port": port, "proxy": name}


def _spawn_core(core, directory, path):
    with _spawn_lock:
        if FROZEN:
            windll.kernel32.SetDllDirectoryW(None)
        try:
            return subprocess.Popen(
                [str(core), "-d", directory, "-f", str(path)], cwd=directory,
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        finally:
            if FROZEN:
                windll.kernel32.SetDllDirectoryW(str(ASSETS))


def _wait_for_ports(process, ports):
    deadline = time.monotonic() + 8
    while process.poll() is None and time.monotonic() < deadline:
        try:
            connections = psutil.Process(process.pid).net_connections(kind="tcp")
        except psutil.NoSuchProcess:
            break
        listening = {c.laddr.port for c in connections
                     if c.status == psutil.CONN_LISTEN and c.laddr.ip == "127.0.0.1"}
        if ports <= listening:
            return
        time.sleep(0.1)
    raise ValueError("Mihomo 无法启动所选节点，请检查节点配置和内核版本。")


def _stop_core(process):
    if process.poll() is None:
        process.terminate()
    process.wait()


@contextmanager
def mihomo_port(proxy, clash):
    core, name, selected, network = _mihomo_route(proxy, clash)
    port = _free_port()
    config = {
        "mode": "rule",
        "log-level": "silent",
        **selected,
        **network,
        "listeners": [_listener(port, name)],
        "rules": ["MATCH,REJECT"],
    }
    with TemporaryDirectory(prefix="muse-desk-mihomo-") as directory:
        path = Path(directory) / "config.yaml"
        path.write_text(yaml.safe_dump(config, allow_unicode=True), encoding="utf-8")
        process = _spawn_core(core, directory, path)
        try:
            _wait_for_ports(process, {port})
            path.unlink()
            yield port
        finally:
            _stop_core(process)


def _isolated_route(port, name, selected):
    nodes, groups = selected["proxies"], selected["proxy-groups"]
    # Keep same-named nodes and dialer groups from different subscriptions independent.
    aliases = {item["name"]: f"muse-{port}-{index}" for index, item in enumerate([*nodes, *groups])}
    proxies = []
    for node in nodes:
        proxy = {**node, "name": aliases[node["name"]]}
        if dialer := proxy.get("dialer-proxy"):
            proxy["dialer-proxy"] = aliases.get(dialer, dialer)
        proxies.append(proxy)
    groups = [
        {**group, "name": aliases[group["name"]],
         "proxies": [aliases.get(member, member) for member in group["proxies"]]}
        for group in groups
    ]
    return _listener(port, aliases[name]), proxies, groups


class _SharedCore:
    def __init__(self, core, network):
        self.core = core
        self.network = network
        self.routes = {}
        self.process = None
        self.directory = None
        self.secret = token_urlsafe(32)

    def _config(self, routes):
        listeners, proxies, groups = [], [], []
        for listener, nodes, route_groups in routes.values():
            listeners.append(listener)
            proxies.extend(nodes)
            groups.extend(route_groups)
        return yaml.safe_dump({
            "mode": "rule", "log-level": "silent", **self.network,
            "external-controller": f"127.0.0.1:{self.controller}",
            "secret": self.secret,
            "proxies": proxies, "proxy-groups": groups, "listeners": listeners,
            "rules": ["MATCH,REJECT"],
        }, allow_unicode=True)

    def apply(self, routes):
        if self.process is None or self.process.poll() is not None:
            self.close()
            self.controller = _free_port()
            while self.controller in routes:
                self.controller = _free_port()
            self.directory = TemporaryDirectory(prefix="muse-desk-mihomo-")
            path = Path(self.directory.name) / "config.yaml"
            try:
                path.write_text(self._config(routes), encoding="utf-8")
                self.process = _spawn_core(self.core, self.directory.name, path)
                _wait_for_ports(self.process, {*routes, self.controller})
                path.unlink()
            except BaseException:
                self.close()
                raise
            return

        connection = HTTPConnection("127.0.0.1", self.controller, timeout=8)
        try:
            connection.request("PUT", "/configs?force=true", json.dumps({"payload": self._config(routes)}), {
                "Authorization": f"Bearer {self.secret}", "Content-Type": "application/json",
            })
            if connection.getresponse().status != 204:
                raise ValueError("共享 Mihomo 无法加载所选节点，请检查节点配置和内核版本。")
        except (OSError, HTTPException):
            raise ValueError("无法连接共享 Mihomo，请关闭账号后重试。") from None
        finally:
            connection.close()

    def close(self):
        if self.process is not None:
            _stop_core(self.process)
            self.process = None
        if self.directory is not None:
            self.directory.cleanup()
            self.directory = None


class SharedMihomo:
    """Share a kernel among embedded accounts with compatible network settings."""

    def __init__(self):
        self._cores = {}
        self._lock = Lock()

    @contextmanager
    def port(self, proxy, clash):
        core, name, selected, network = _mihomo_route(proxy, clash or {})
        key = (core, json.dumps(network, sort_keys=True))
        with self._lock:
            runtime = self._cores.get(key) or _SharedCore(core, network)
            assigned = {port for instance in self._cores.values() for port in instance.routes}
            port = _free_port()
            while port in assigned:
                port = _free_port()
            routes = {**runtime.routes, port: _isolated_route(port, name, selected)}
            try:
                runtime.apply(routes)
                _wait_for_ports(runtime.process, {port})
            except (ValueError, OSError):
                if runtime.routes:
                    try:
                        runtime.apply(runtime.routes)
                    except (ValueError, OSError):
                        pass  # The next open can retry without changing the existing account leases.
                else:
                    runtime.close()
                raise
            runtime.routes = routes
            self._cores[key] = runtime
        try:
            yield port
        finally:
            with self._lock:
                del runtime.routes[port]
                if not runtime.routes:
                    del self._cores[key]
                    runtime.close()
                elif runtime.process is not None and runtime.process.poll() is None:
                    try:
                        runtime.apply(runtime.routes)
                    except (ValueError, OSError):
                        pass  # Retry pruning on the next configuration change.

