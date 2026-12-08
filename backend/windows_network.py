import ipaddress
import socket
from threading import Lock
from time import monotonic

import psutil
import pythoncom
import winerror
from win32com.client import GetObject

_TUN_RANGE = ipaddress.ip_network("198.18.0.0/15")
_lock = Lock()
_cached_at = float("-inf")
_cached = {"tun": False, "interface": ""}


def _physical_default_route(service):
    physical = {row.InterfaceIndex for row in service.ExecQuery(
        "SELECT InterfaceIndex FROM MSFT_NetAdapter "
        "WHERE HardwareInterface = TRUE AND InterfaceOperationalStatus = 1 AND Hidden = FALSE"
    )}
    routes = [row for row in service.ExecQuery(
        "SELECT AddressFamily, InterfaceIndex, InterfaceAlias, RouteMetric, NextHop FROM MSFT_NetRoute "
        "WHERE Store = 1 AND (DestinationPrefix = '0.0.0.0/0' OR DestinationPrefix = '::/0')"
    ) if row.InterfaceIndex in physical and row.NextHop not in {"0.0.0.0", "::"}]
    if not routes:
        return ""
    metrics = {(row.AddressFamily, row.InterfaceIndex): row.InterfaceMetric for row in service.ExecQuery(
        "SELECT AddressFamily, InterfaceIndex, InterfaceMetric FROM MSFT_NetIPInterface WHERE Store = 1"
    )}
    best = min(routes, key=lambda row: (
        row.AddressFamily != socket.AF_INET,
        row.RouteMetric + metrics.get((row.AddressFamily, row.InterfaceIndex), 0),
    ))
    return best.InterfaceAlias or ""


def _query_outbound_interface():
    initialized = False
    try:
        pythoncom.CoInitializeEx(pythoncom.COINIT_APARTMENTTHREADED)
        initialized = True
    except pythoncom.com_error as error:
        if error.hresult != winerror.RPC_E_CHANGED_MODE:
            raise
    try:
        return _physical_default_route(GetObject(r"winmgmts:\\.\root\StandardCimv2"))
    finally:
        if initialized:
            pythoncom.CoUninitialize()


def _detect_outbound():
    adapters = psutil.net_if_addrs()
    stats = psutil.net_if_stats()
    tun = any(
        stats.get(name) and stats[name].isup and (
            "mihomo" in name.casefold() or "meta tunnel" in name.casefold()
        )
        for name in adapters
    )
    # TUN adapters can be renamed. Match Mihomo's default IPv4 tunnel subnet as well.
    if not tun:
        tun = any(
            stats.get(name) and stats[name].isup
            and any(address.family == socket.AF_INET and ipaddress.ip_address(address.address) in _TUN_RANGE
                    for address in addresses)
            for name, addresses in adapters.items()
        )
    if not tun:
        return {"tun": False, "interface": ""}
    try:
        interface = _query_outbound_interface()
    except pythoncom.com_error:
        interface = ""
    return {"tun": True, "interface": interface}


def outbound_network():
    global _cached_at, _cached
    with _lock:
        if monotonic() - _cached_at > 10:
            _cached = _detect_outbound()
            _cached_at = monotonic()
        return _cached


def mihomo_network_config():
    network = outbound_network()
    if not network["tun"]:
        return {}
    interface = network["interface"]
    if not interface:
        raise ValueError("检测到 Mihomo TUN，但未找到可用的物理默认路由。请检查 Wi-Fi 或网线连接。")
    resolvers = ["223.5.5.5", "119.29.29.29"]
    return {
        "interface-name": interface,
        "ipv6": False,
        "dns": {
            "enable": True,
            "enhanced-mode": "redir-host",
            "default-nameserver": resolvers,
            "nameserver": resolvers,
            "proxy-server-nameserver": resolvers,
        },
    }

