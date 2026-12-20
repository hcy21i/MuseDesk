"""Per-user setup with a bundled, signed WebView2 runtime."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

from backend import startup, updates


def ensure_runtime(assets, installer):
    try:
        startup.check_runtime(assets)
        return
    except startup.MissingRuntime:
        pass
    result = subprocess.run([str(installer), "/silent", "/install"], creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        startup.check_runtime(assets)
    except startup.MissingRuntime as error:
        raise RuntimeError(f"WebView2 安装后检测失败（{error}），安装器返回 {result.returncode}。请重启电脑后重试。") from error


def install(folder, bundle, status):
    if not folder.is_absolute() or folder == folder.parent or folder.name.lower() in ("musedeskdata", "_internal"):
        raise ValueError("请选择完整的程序目录，不能使用磁盘根目录或数据目录。")
    folder = folder.resolve()
    if any(p.name.lower() == "musedeskdata" for p in folder.parents):
        raise ValueError("请在 MuseDeskData 之外安装。")
    folder.mkdir(parents=True, exist_ok=True)
    exe = folder / "MuseDesk.exe"
    if not exe.exists() and any(p.name != "MuseDeskData" for p in folder.iterdir()):
        raise ValueError("请选择空文件夹，或选择原 MuseDesk.exe 所在的目录。")
    if exe.exists():
        if not (folder / "_internal/frontend/dist/index.html").is_file():
            raise ValueError("无法确认旧程序目录，请选择空文件夹。")
        import psutil
        if any(p.info["exe"] and Path(p.info["exe"]) == exe for p in psutil.process_iter(["exe"])):
            raise ValueError("请先退出此目录中运行的 Muse Desk，再重试。")
    with tempfile.TemporaryDirectory(dir=folder, prefix=".setup-") as tmp:
        stage = Path(tmp)
        status("正在校验并解压工作台…")
        import shutil
        package = stage / updates.PACKAGE
        shutil.copyfile(bundle / updates.PACKAGE, package)
        digest = (bundle / "package.sha256").read_text("ascii").strip()
        updates.unpack(package, "sha256:" + digest)
        app = stage / "MuseDesk"
        status("正在检查 WebView2，首次安装可能需要几分钟…")
        ensure_runtime(bundle, bundle / "WebView2Setup.exe")
        status("正在安装程序文件…")
        old = folder / (stage.name + "-previous")
        old.mkdir()
        moved = []
        try:
            for name in ("_internal", "README.md", "MuseDesk.exe"):
                target = folder / name
                if target.exists():
                    target.rename(old / name)
                (app / name).rename(target)
                moved.append(name)
        except Exception:
            for name in reversed(moved):
                (folder / name).rename(app / name)
            for item in old.iterdir():
                item.rename(folder / item.name)
            old.rmdir()
            raise
        shutil.rmtree(old, ignore_errors=True)
    return exe


def main():
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk
    from queue import SimpleQueue
    from win32com.client import Dispatch

    root = tk.Tk()
    root.title("安装 Muse Desk " + updates.VERSION)
    root.resizable(False, False)
    frame = ttk.Frame(root, padding=24)
    frame.grid()
    path = tk.StringVar(value=str(Path(os.environ["LOCALAPPDATA"]) / "Programs" / "MuseDesk"))
    status = tk.StringVar(value="缺少 WebView2 时自动安装。升级保留 MuseDeskData。")
    shortcut = tk.BooleanVar(value=True)
    launch = tk.BooleanVar(value=True)
    ttk.Label(frame, text="选择安装目录", font=("Microsoft YaHei UI", 15, "bold")).grid(sticky="w")
    entry = ttk.Entry(frame, textvariable=path, width=56)
    entry.grid(row=1, column=0, pady=14)

    def choose():
        target = filedialog.askdirectory(parent=root, title="选择安装目录", mustexist=False)
        if target:
            path.set(str(Path(target)))

    browse = ttk.Button(frame, text="浏览…", command=choose)
    browse.grid(row=1, column=1, padx=(10, 0))
    ttk.Label(frame, textvariable=status, wraplength=440).grid(row=2, columnspan=2, sticky="w")
    ttk.Checkbutton(frame, text="创建桌面快捷方式", variable=shortcut).grid(row=3, sticky="w", pady=(16, 4))
    ttk.Checkbutton(frame, text="安装完成后启动", variable=launch).grid(row=4, sticky="w")
    progress = ttk.Progressbar(frame, mode="indeterminate")
    progress.grid(row=5, columnspan=2, sticky="ew", pady=16)
    pool = ThreadPoolExecutor(max_workers=1)
    messages = SimpleQueue()

    def begin():
        dest = Path(path.get().strip())
        if (dest / "MuseDesk.exe").exists() and not messagebox.askyesno(
                "确认更新", f"替换此目录中的程序文件？账号数据将保留。\n{dest}"):
            return
        for widget in (entry, browse, button):
            widget.configure(state="disabled")
        root.protocol("WM_DELETE_WINDOW", lambda: None)
        progress.start()
        job = pool.submit(install, dest, Path(sys._MEIPASS), messages.put)

        def poll():
            while not messages.empty():
                status.set(messages.get())
            if not job.done():
                root.after(150, poll)
                return
            progress.stop()
            root.protocol("WM_DELETE_WINDOW", root.destroy)
            try:
                exe = job.result()
            except Exception as error:
                status.set("安装未完成，请检查目录和可用空间。")
                messagebox.showerror("安装失败", str(error))
                for widget in (entry, browse, button):
                    widget.configure(state="normal")
                return
            try:
                if shortcut.get():
                    shell = Dispatch("WScript.Shell")
                    link = shell.CreateShortcut(str(Path(shell.SpecialFolders("Desktop")) / "Muse Desk.lnk"))
                    link.TargetPath = str(exe)
                    link.WorkingDirectory = str(exe.parent)
                    link.Save()
                if launch.get():
                    # Launch independently of the one-file setup extraction directory.
                    subprocess.Popen([str(exe)], cwd=exe.parent,
                                     env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"})
                else:
                    messagebox.showinfo("安装完成", str(exe))
            except Exception as error:
                messagebox.showwarning("程序已安装", f"请手动打开 {exe}\n{error}")
            root.destroy()
        poll()

    button = ttk.Button(frame, text="开始安装", command=begin)
    button.grid(row=6, column=1)
    root.mainloop()
    pool.shutdown()


if __name__ == "__main__":
    main()
