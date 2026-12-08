from ctypes import windll
import hashlib
from pathlib import Path
import sys

import webview
import win32api
import win32event
import winerror

from backend.account_views import AccountViews
from backend.browser import serve_browser
from backend.clash import verge_homes
from backend.store import ASSETS, ROOT, load
from backend.tray import start_tray
from backend.window_theme import DARK_BG, LIGHT_BG, resolve_dark_mode
from backend.workspace import Workspace


def main():
    if len(sys.argv) == 4 and sys.argv[1] == "--browser-worker":
        serve_browser(Path(sys.argv[2]), sys.argv[3])
        return
    index = ASSETS / "frontend" / "dist" / "index.html"
    if not index.is_file():
        windll.user32.MessageBoxW(0, "请先运行 pnpm --dir frontend build。", "Muse Desk", 0x10)
        return
    workspace_id = hashlib.sha256(str(ROOT).lower().encode()).hexdigest()[:24]
    mutex = win32event.CreateMutex(None, False, f"Local\\MuseDesk-{workspace_id}")
    tray = None
    account_views = None
    try:
        if win32api.GetLastError() == winerror.ERROR_ALREADY_EXISTS:
            windll.user32.MessageBoxW(0, "Muse Desk 已经打开，请从任务栏或系统托盘打开。", "Muse Desk", 0x40)
            return
        def choose_backup(name):
            paths = window.create_file_dialog(
                webview.FileDialog.SAVE if name else webview.FileDialog.OPEN,
                save_filename=name or "", file_types=("Muse Desk backup (*.musedesk)",),
            )
            return Path(paths[0]) if paths else None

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

        workspace = Workspace(
            choose_backup=choose_backup,
            hide_window=hide_to_tray,
            choose_clash_file=choose_clash_file,
            choose_context=choose_context,
            choose_skill_files=choose_skill_files,
            choose_skill_folder=choose_skill_folder,
            choose_skill_export=choose_skill_export,
        )
        saved_ui = load(workspace.data_dir).get("ui") or {}
        initial_theme = saved_ui.get("theme") if saved_ui.get("theme") in {"system", "light", "dark"} else "system"
        initial_dark = resolve_dark_mode(initial_theme)
        window = webview.create_window(
            "Muse Desk", index.as_uri(),
            width=1160, height=760, min_size=(850, 590),
            background_color=DARK_BG if initial_dark else LIGHT_BG,
        )
        window.expose(workspace.dispatch)
        account_views = AccountViews(window, workspace.data_dir)
        account_views.rail_collapsed = bool(saved_ui.get("railCollapsed", True))
        account_views.single_account_mode = saved_ui.get("singleAccountMode") is True
        account_views.dark = initial_dark
        workspace._account_views = account_views
        def init_tray():
            nonlocal tray
            tray = start_tray(window, lambda *_: window.destroy())
            account_views.bind_main_shortcuts()
            account_views.set_theme(initial_theme)

        ico_path = ASSETS / "assets" / "musedesk.ico"
        webview.start(
            init_tray,
            gui="edgechromium",
            private_mode=True,
            icon=str(ico_path) if ico_path.is_file() else None,
        )
    finally:
        if account_views:
            account_views.shutdown()
        if tray is not None:
            tray.stop()
        mutex.Close()


if __name__ == "__main__":
    main()
