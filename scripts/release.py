"""Version resources and portable release validation for build-windows.ps1."""
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.updates import PACKAGE, VERSION, unpack

tag = "v" + VERSION
if json.loads((ROOT / "frontend/package.json").read_text(encoding="utf-8"))["version"] != VERSION:
    sys.exit("Frontend version mismatch")
log = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
notes = log.split(f"## [{VERSION}] - ", 1)[1].split("\n", 1)[1].split("\n## ", 1)[0].strip()
if not notes:
    sys.exit("Missing release notes")
build = ROOT / "build"
if sys.argv[1] == "metadata":
    if len(sys.argv) > 2 and sys.argv[2] and sys.argv[2] != tag:
        sys.exit("Git tag does not match application version")
    numbers = (*map(int, VERSION.split(".")), 0)
    (build / "version.txt").write_text(f"""VSVersionInfo(
 ffi=FixedFileInfo(filevers={numbers}, prodvers={numbers}, mask=63, flags=0, OS=262148, fileType=1, subtype=0, date=(0,0)),
 kids=[StringFileInfo([StringTable('040904B0', [
 StringStruct('FileDescription', 'Muse Desk'), StringStruct('ProductName', 'Muse Desk'),
 StringStruct('OriginalFilename', 'MuseDesk.exe'), StringStruct('FileVersion', '{VERSION}'),
 StringStruct('ProductVersion', '{VERSION}')])]), VarFileInfo([VarStruct('Translation', [1033,1200])])])
""", encoding="utf-8")
elif sys.argv[1] == "verify":
    package = ROOT / "release" / PACKAGE
    with package.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    with tempfile.TemporaryDirectory(dir=build) as stage:
        path = Path(stage) / PACKAGE
        shutil.copyfile(package, path)
        unpack(path, "sha256:" + digest)
        app = path.parent / "MuseDesk"
        if not (app / "_internal/frontend/dist/index.html").is_file():
            sys.exit("Missing frontend assets")
    package.with_suffix(".zip.sha256").write_text(f"{digest}  {PACKAGE}\n", encoding="ascii")
    (build / "release-notes.md").write_text(f"{notes}\n\nMuseDesk-Windows.zip SHA-256 `{digest}`\n", encoding="utf-8")
    print(tag, digest)
else:
    sys.exit("Expected metadata or verify")
