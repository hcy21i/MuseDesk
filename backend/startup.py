"""Portable Windows startup checks. Never redirect an existing workspace."""
import ctypes
import errno
import tempfile
import traceback
import webbrowser

from backend import continuity

stage = "启动"


class MissingRuntime(Exception):
    pass


def check_runtime(assets):
    loader = assets / "webview/lib/runtimes/win-x64/native/WebView2Loader.dll"
    if not loader.is_file():
        raise ValueError("缺少 WebView2Loader.dll。请完整解压 Windows x64 发行包，保留 _internal。")
    dll = ctypes.WinDLL(str(loader))
    version = ctypes.c_void_p()
    status = dll.GetAvailableCoreWebView2BrowserVersionString(None, ctypes.byref(version))
    if version.value:
        ctypes.windll.ole32.CoTaskMemFree(version)
    if status or not version.value:
        raise MissingRuntime(f"0x{status & 0xffffffff:08X}")


def writable_workspace(data, root, registry):
    if data != (root / continuity.DATA_NAME).resolve() or data.exists() or registry.exists():
        return data
    try:
        with tempfile.TemporaryFile(dir=root):
            return data
    except PermissionError:
        alternate = registry.parent / continuity.DATA_NAME
        if alternate.exists():
            raise ValueError(f"程序目录不可写。请将程序解压到可写目录。已保留原数据目录 {alternate}") from None
        answer = ctypes.windll.user32.MessageBoxW(
            0, f"程序目录不可写。要在当前用户目录保存工作区吗？\n{alternate}", "Muse Desk", 0x24)
        if answer != 6:
            raise SystemExit
        return alternate


def describe(error):
    if isinstance(error, MissingRuntime):
        return f"未检测到可用的 WebView2 Runtime（{error}）。是否打开微软官方下载页？安装 Evergreen Runtime 后重新启动工作台。"
    if isinstance(error, PermissionError):
        return "没有写入权限。请完整解压到当前用户可写的目录，并保留原 MuseDeskData。"
    if getattr(error, "errno", None) == errno.ENOSPC or getattr(error, "winerror", None) == 112:
        return "磁盘空间不足。请清理程序目录和系统临时目录所在磁盘后重试。"
    if isinstance(error, ValueError):
        return str(error)
    if isinstance(error, (ImportError, FileNotFoundError)) or getattr(error, "winerror", None) in (126, 193):
        return "组件缺失或无法加载。请在 Windows x64 上完整解压发行包，检查 _internal 是否齐全。"
    return "请提供此窗口截图，以便定位故障。"


def report(error):
    # Record code locations, never exception payloads or account data.
    frames = traceback.extract_tb(error.__traceback__)
    location = " > ".join(f"{f.name}:{f.lineno}" for f in frames[-5:])
    code = getattr(error, "winerror", None) or getattr(error, "errno", None) or getattr(error, "HResult", None)
    detail = type(error).__name__ + (f" ({code})" if code else "")
    continuity.log.error("stage=%s error=%s frames=%s", stage, detail, location)
    message = f"{stage}失败 · {detail}\n{describe(error)}\n{location}"
    offer = isinstance(error, MissingRuntime)
    answer = ctypes.windll.user32.MessageBoxW(0, message, "Muse Desk", 0x24 if offer else 0x10)
    if offer and answer == 6:
        webbrowser.open("https://developer.microsoft.com/microsoft-edge/webview2/")
