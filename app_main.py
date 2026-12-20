from ctypes import windll
import os
from pathlib import Path
import sys

import webview
import win32api
import win32event
import winerror

from backend.account_views import AccountViews
from backend.browser import serve_browser
from backend.clash import verge_homes
from backend import continuity, updates, window_layout, startup
from backend.store import ASSETS, DATA, FROZEN, ROOT, load, write_json
from backend.desktop import register_launcher
from backend.tray import start_tray
from backend.window_theme import DARK_BG, LIGHT_BG, apply_form_theme, resolve_dark_mode
from backend.workspace import Workspace


def main():
    if len(sys.argv) == 4 and sys.argv[1] == "--browser-worker":
        serve_browser(Path(sys.argv[2]), sys.argv[3])
        return
    index = ASSETS / "frontend" / "dist" / "index.html"
    if not index.is_file():
        windll.user32.MessageBoxW(0, "请完整解压 ZIP，保留 _internal 文件夹。" if FROZEN else "请先运行 pnpm --dir frontend build。", "Muse Desk", 0x10)
        return
    def choose_previous(path):
        answer = windll.user32.MessageBoxW(
            0, f"检测到旧工作区，是否继续使用原数据目录？\n{path}\n\n是：继续使用。否：跳过。取消：退出。", "Muse Desk", 0x23)
        if answer == 2:
            raise SystemExit
        return answer == 6

    startup.stage = "定位工作区"
    registry = Path(os.environ["LOCALAPPDATA"]) / "MuseDesk" / "workspace-location.json"
    data_dir = continuity.select_data(ROOT, registry, choose_previous) if FROZEN else DATA
    if FROZEN:
        startup.stage = "检查 WebView2"
        startup.check_runtime(ASSETS)
        startup.stage = "准备数据目录"
        data_dir = startup.writable_workspace(data_dir, ROOT, registry)
    workspace_id = continuity.workspace_key(data_dir.parent)
    mutex = win32event.CreateMutex(None, False, f"Local\\MuseDesk-{workspace_id}")
    stop_launcher = None
    tray = None
    account_views = None
    try:
        if win32api.GetLastError() == winerror.ERROR_ALREADY_EXISTS:
            windll.user32.MessageBoxW(0, "Muse Desk 已经打开，请从任务栏或系统托盘打开。", "Muse Desk", 0x40)
            return
        startup.stage = "写入启动日志"
        continuity.start_log(data_dir)
        startup.stage = "读取配置与创建备份"
        interrupted = continuity.begin_session(data_dir, updates.VERSION)
        if FROZEN and (data_dir / "workspace.json").is_file():
            startup.stage = "记录工作区位置"
            write_json(registry, {"directory": str(data_dir)})

        def choose_backup(name):
            paths = window.create_file_dialog(
                webview.FileDialog.SAVE if name else webview.FileDialog.OPEN,
                save_filename=name or "", file_types=("Muse Desk backup (*.musedesk)",),
            )
            return Path(paths[0]) if paths else None

        def choose_files():
            return window.create_file_dialog(webview.FileDialog.OPEN, allow_multiple=True) or []

        def choose_context():
            paths = window.create_file_dialog(
                webview.FileDialog.SAVE, save_filename="context.md", file_types=("Markdown (*.md)",),
            )
            return Path(paths[0]) if paths else None

        def hide_to_tray():
            if tray is None or not tray.visible:
                raise ValueError("系统托盘尚未就绪。")
            window.hide()

        def choose_clash_file(kind):
            file_type = "Clash YAML (*.yaml;*.yml)" if kind == "yaml" else "可执行文件 (*.exe)"
            profiles = next((home / "profiles" for home in verge_homes() if (home / "profiles").is_dir()), None)
            paths = window.create_file_dialog(webview.FileDialog.OPEN, file_types=(file_type,),
                                             directory=str(profiles) if kind == "yaml" and profiles else "")
            return Path(paths[0]) if paths else None

        def choose_skill_files():
            paths = window.create_file_dialog(
                webview.FileDialog.OPEN,
                allow_multiple=True,
                file_types=("Markdown / Skill (*.md;*.markdown;*.txt)",),
            )
            return [Path(path) for path in paths] if paths else []

        def choose_skill_folder():
            paths = window.create_file_dialog(webview.FileDialog.FOLDER)
            return Path(paths[0]) if paths else None

        def choose_skill_export(name):
            paths = window.create_file_dialog(
                webview.FileDialog.SAVE,
                save_filename=name or "SKILL.md",
                file_types=("Markdown (*.md)",),
            )
            return Path(paths[0]) if paths else None

        startup.stage = "初始化工作台"
        workspace = Workspace(
            data_dir=data_dir,
            choose_destination=choose_skill_folder,
            choose_backup=choose_backup,
            hide_window=hide_to_tray,
            choose_clash_file=choose_clash_file,
            choose_context=choose_context, choose_files=choose_files,
            choose_skill_files=choose_skill_files,
            choose_skill_folder=choose_skill_folder,
            choose_skill_export=choose_skill_export,
        )
        workspace.interrupted = interrupted
        try:
            saved_ui = load(workspace.data_dir).get("ui") or {}
        except (ValueError, KeyError, TypeError, AttributeError):
            saved_ui = {}  # Allow recovery from a damaged workspace in the desktop UI.
        initial_theme = saved_ui.get("theme") if saved_ui.get("theme") in {"system", "light", "dark"} else "system"
        initial_dark = resolve_dark_mode(initial_theme)
        startup.stage = "创建桌面窗口"
        window = webview.create_window(
            "Muse Desk", index.as_uri(),
            width=1160, height=760, min_size=(850, 590),
            background_color=DARK_BG if initial_dark else LIGHT_BG,
        )
        def before_show():
            window_layout.place_workbench(window.native)
            apply_form_theme(window.native, initial_dark)

        window.events.before_show += before_show
        window.expose(workspace.dispatch)
        account_views = AccountViews(window, workspace.data_dir)
        account_views.rail_collapsed = bool(saved_ui.get("railCollapsed", True))
        account_views.performance_mode = window_layout.performance_mode(saved_ui)
        account_views.single_account_mode = account_views.performance_mode == "eco"
        account_views.dark = initial_dark
        workspace._account_views = account_views
        def init_tray():
            nonlocal tray, stop_launcher

            def command(key):
                window.show()
                window.restore()
                account_views.dispatch_command(key)

            def notify(message):
                if tray and tray.visible:
                    try:
                        tray.notify(message, "Muse Desk")
                    except (OSError, NotImplementedError):
                        pass

            tray = start_tray(window, lambda *_: window.destroy(), command)
            workspace.notify = account_views.notify = notify
            stop_launcher = register_launcher(lambda: command("k"))
            workspace.launcher_available = stop_launcher is not None
            account_views.bind_main_shortcuts()
            account_views.set_theme(initial_theme)

        ico_path = ASSETS / "assets" / "musedesk.ico"
        startup.stage = "加载 WebView2 和 .NET"
        webview.start(
            init_tray,
            gui="edgechromium",
            private_mode=True,
            icon=str(ico_path) if ico_path.is_file() else None,
        )
        startup.stage = "保存退出备份"
        if not workspace.pending_changes and window.events.loaded.is_set():
            continuity.end_session(data_dir, updates.VERSION)
    finally:
        if stop_launcher:
            stop_launcher()
        if account_views:
            account_views.shutdown()
        if tray is not None:
            tray.stop()
        mutex.Close()


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        if "--browser-worker" in sys.argv:
            raise
        startup.report(error)
        sys.exit(1)
