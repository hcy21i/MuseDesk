"""Read-only probe of one saved route. Only fixed destinations and safe messages."""
from http.client import HTTPException
import socket
from ssl import SSLError
from urllib.parse import urlsplit

from backend.browser import MUSE_URL
from backend.proxy import (SOCKS_ERRORS, TARGET_ERRORS, ExitCheckError, SocksFailure, check_https_port,
                           check_exit_port, dns_mode, proxy_port, relay_for)


def diagnose(proxy, clash):
    socks = proxy["scheme"] == "socks5h"
    managed = proxy["scheme"] == "clash"
    rows = {}

    def add(key, label):
        rows[key] = {"label": label, "state": "skip", "detail": "未执行"}

    def mark(key, detail, state="ok"):
        rows[key].update(state=state, detail=detail)

    if managed:
        add("route", "Clash 节点")
    else:
        add("server", "代理地址解析")
        add("tcp", "代理 TCP 连接")
        if socks:
            add("handshake", "SOCKS5 握手")
            add("auth", "账号密码认证")
            if not proxy.get("secret"):
                mark("auth", "免密模式", "skip")
            add("dns", "Muse 域名解析")
            if dns_mode(proxy) != "local":
                mark("dns", "由代理处理，无法单独验证", "skip")
        add("tunnel", "Muse 目标隧道")
    add("tls", "Muse HTTPS")
    add("exit", "出口 IP")
    report = list(rows.values())
    if not managed:
        try:
            socket.getaddrinfo(proxy["host"], proxy["port"], type=socket.SOCK_STREAM)
        except (OSError, UnicodeError):
            mark("server", "无法解析代理主机名，请核对地址和本机 DNS。", "fail")
            return report
        mark("server", "已获取代理地址")

    tracing = True
    auth_rejected = False

    def trace(key, detail):
        nonlocal auth_rejected
        if not tracing:
            return
        if key == "attempt":
            for stage in ("tcp", "handshake", "auth"):
                if stage in rows and rows[stage]["state"] == "ok":
                    mark(stage, "未执行", "skip")
        elif key == "fallback":
            mark("dns", "代理端无法使用域名，正在尝试本机解析", "warn")
        elif key == "dns" and rows[key]["state"] == "warn":
            mark(key, "代理端无法使用域名，已自动改用本机解析", "warn")
        elif key == "http407":
            auth_rejected = True
            mark("tunnel", detail, "fail")
        else:
            mark(key, detail)

    def failed_stage():
        for key in ("tcp", "handshake", "auth", "tunnel"):
            if key == "auth" and not proxy.get("secret"):
                continue
            if key in rows and rows[key]["state"] != "ok":
                return key
        return "tls"

    try:
        route = proxy_port(proxy, clash) if managed else relay_for(proxy, trace)
        with route as port:
            if managed:
                mark("route", "本地节点已启动，协议握手由 Clash 管理")
            try:
                check_https_port(port, urlsplit(MUSE_URL).hostname)
                mark("tls", "已通过证书校验，未登录账号")
            except SocksFailure as exc:
                code = str(exc)
                stage = {"SOCKS_DNS": "dns", "SOCKS_PROXY_DNS": "server", "SOCKS_AUTH": "auth",
                         "SOCKS_METHOD": "handshake"}.get(code, failed_stage())
                mark(stage, SOCKS_ERRORS[code], "fail")
                if code not in TARGET_ERRORS:
                    return report
            except (OSError, HTTPException) as exc:
                stage = failed_stage()
                if rows[stage]["state"] != "fail":
                    reason = "TLS 握手或证书校验失败" if isinstance(exc, SSLError) else (
                        "连接超时" if isinstance(exc, TimeoutError) else "连接失败，请检查代理协议、端口与网络")
                    mark(stage, reason, "fail")
                if stage in ("tcp", "handshake", "auth") or auth_rejected:
                    return report
            if socks and rows["tunnel"]["state"] == "ok" and rows["dns"]["state"] == "skip":
                mark("dns", "代理接受域名并成功建立目标连接")
            # Exit requests must not overwrite the observations from the Muse tunnel.
            tracing = False
            try:
                failures = []
                ip = check_exit_port(port, on_failure=failures.append)
                if failures:
                    mark("exit", f"{failures[0]}，备用源返回 {ip}", "warn")
                else:
                    mark("exit", ip)
            except SocksFailure as exc:
                mark("exit", SOCKS_ERRORS[str(exc)], "fail")
            except ExitCheckError as exc:
                mark("exit", str(exc), "fail")
    except (OSError, ValueError, HTTPException):
        mark("route" if managed else "tcp", "无法启动本地代理，请检查节点配置与运行环境。", "fail")
    return report
