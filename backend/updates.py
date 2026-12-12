"""GitHub stable releases. Only replace portable program files after normal exit."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from threading import Lock
from urllib.request import Request, urlopen
from zipfile import ZipFile

from backend.store import FROZEN, ROOT

VERSION = "1.2.0"
REPO = "hcy21i/MuseDesk"
PACKAGE = "MuseDesk-Windows.zip"
_lock = Lock()
_pending = False


def release_info(release):
    tag = release.get("tag_name", "")
    if not re.fullmatch(r"v?\d+\.\d+\.\d+", tag):
        raise ValueError("无法识别发布版本。")
    version = tag.removeprefix("v")
    newer = tuple(map(int, version.split("."))) > tuple(map(int, VERSION.split(".")))
    asset = next((item for item in release.get("assets", []) if item["name"] == PACKAGE), {})
    digest = asset.get("digest") or ""
    return {"version": version, "newer": newer, "notes": (release.get("body") or "")[:3000],
            "url": f"https://github.com/{REPO}/releases/download/{tag}/{PACKAGE}",
            "digest": digest if re.fullmatch("sha256:[0-9a-f]{64}", digest) else ""}


def check():
    req = Request(f"https://api.github.com/repos/{REPO}/releases/latest",
                  headers={"User-Agent": f"MuseDesk/{VERSION}"})
    try:
        with urlopen(req, timeout=12) as response:
            release = json.load(response)
    except (OSError, ValueError) as exc:
        raise ValueError("无法读取 GitHub 发布信息，请检查网络或稍后重试。") from exc
    return release_info(release)


def unpack(package, digest):
    with package.open("rb") as stream:
        if "sha256:" + hashlib.file_digest(stream, "sha256").hexdigest() != digest:
            raise ValueError("更新包校验失败，已取消安装。")
    with ZipFile(package) as archive:
        for item in archive.infolist():
            parts = item.filename.replace(chr(92), "/").rstrip("/").split("/")
            if (parts[0] != "MuseDesk" or any(p in ("", ".", "..") or ":" in p for p in parts)
                    or (len(parts) > 1 and parts[1] not in ("MuseDesk.exe", "_internal", "README.md"))):
                raise ValueError("更新包目录异常。")
            archive.extract(item, package.parent)
    app = package.parent / "MuseDesk"
    if not (app / "MuseDesk.exe").is_file() or not (app / "_internal").is_dir():
        raise ValueError("更新包缺少程序文件。")


# The helper runs in a unique staging directory beside the executable.
INSTALL = r"""
$ErrorActionPreference = 'Stop'
$stage = (Get-Location).Path
$root = Split-Path -Parent $stage
$old = New-Item -ItemType Directory -Path (Join-Path $stage 'previous')
$names = @('_internal','MuseDesk.exe','README.md')
$installed = @()
if (Get-Process -Id $waitId -ErrorAction SilentlyContinue) {
    Wait-Process -Id $waitId -ErrorAction SilentlyContinue
}
try {
    foreach ($name in $names) {
        $src = Join-Path $stage "MuseDesk/$name"
        $dest = Join-Path $root $name
        if (!(Test-Path -LiteralPath $src)) { continue }
        if (Test-Path -LiteralPath $dest) { Move-Item -LiteralPath $dest -Destination $old.FullName }
        Move-Item -LiteralPath $src -Destination $root
        $installed += $name
    }
} catch {
    foreach ($name in $installed) {
        Move-Item -LiteralPath (Join-Path $root $name) -Destination (Join-Path $stage 'MuseDesk')
    }
    Get-ChildItem -LiteralPath $old.FullName | Move-Item -Destination $root
    Add-Type -AssemblyName PresentationFramework
    [System.Windows.MessageBox]::Show('Update failed. Previous version restored.', 'Muse Desk')
    exit 1
}
Set-Location -LiteralPath $root
[Environment]::CurrentDirectory = $root
if ((Split-Path -Leaf $stage) -like '.muse-update-*') {
    Remove-Item -LiteralPath $stage -Recurse -Force
}
"""


def prepare(version, checkpoint):
    global _pending
    if not FROZEN:
        raise ValueError("请在 Windows 便携版中安装更新。")
    with _lock:
        if _pending:
            return "已准备好更新，正常退出后安装。"
        info = check()
        if not info["newer"] or info["version"] != version or not info["digest"]:
            raise ValueError("版本已变化或缺少校验值，请重新检查。")
        stage = Path(tempfile.mkdtemp(prefix=".muse-update-", dir=ROOT))
        try:
            package = stage / PACKAGE
            with urlopen(info["url"], timeout=45) as response, package.open("wb") as output:
                shutil.copyfileobj(response, output)
            unpack(package, info["digest"])
            try:
                checkpoint()
            except Exception as error:
                raise ValueError("升级前配置备份失败，已停止安装。") from error
            shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
            subprocess.Popen([str(shell), "-NoProfile", "-NonInteractive", "-Command",
                              f"$waitId={os.getpid()}\n" + INSTALL], cwd=stage,
                             creationflags=subprocess.CREATE_NO_WINDOW)
        except Exception as exc:
            shutil.rmtree(stage, ignore_errors=True)
            if isinstance(exc, ValueError):
                raise
            raise ValueError("更新下载或解压失败，原程序未改动。") from exc
        _pending = True
        return "校验通过，正常退出后自动安装。请稍后重新打开 Muse Desk。"
