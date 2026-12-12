from io import BytesIO
import hashlib
import json
from pathlib import Path, PureWindowsPath
import re
from shutil import rmtree
from tempfile import TemporaryDirectory
from urllib.error import HTTPError, URLError
from urllib.parse import quote, unquote, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
import webbrowser
from zipfile import BadZipFile, ZipFile

from backend.skills import (
    GITHUB_SOURCE_FILE, MAX_BATCH_IMPORT, MAX_BUNDLE_BYTES, MAX_BUNDLE_FILES, MAX_SKILL_BYTES,
    RESERVED_WINDOWS, SKIP_DIRS, _safe_slug, _unique_target, skills_dir, _validate_skill_id, _entry_file,
)
from backend.store import read_json, write_json


MAX_ARCHIVE_BYTES = 50 * 1024 * 1024


def _github_link(value):
    url = urlsplit(value.strip())
    parts = [unquote(part) for part in url.path.strip("/").split("/")]
    if (
        url.scheme != "https" or url.netloc.lower() != "github.com" or len(parts) < 2
        or not re.fullmatch(r"[\w-]+", parts[0], re.ASCII)
        or not re.fullmatch(r"[\w.-]+", parts[1], re.ASCII) or parts[1] in {".", ".."}
    ):
        raise ValueError("请粘贴公开 GitHub 仓库、文件夹或 Markdown 文件的 HTTPS 链接。")
    owner, name = parts[:2]
    if name.endswith(".git"):
        name = name[:-4]
    if not name or name in {".", ".."}:
        raise ValueError("GitHub 仓库名称无效。")
    repo = f"{owner}/{name}"
    if len(parts) == 2:
        return repo, "", "", ()
    kind, *tail = parts[2:]
    if kind not in {"tree", "blob"} or not tail or (kind == "blob" and len(tail) < 2):
        raise ValueError("请使用 GitHub 仓库、tree 文件夹或 blob Markdown 文件链接。")
    ref, *path = tail
    if any(part in {"", ".", ".."} for part in ref.split("/")) or any(
        part in {"", ".", ".."} or "/" in part or "\\" in part for part in path
    ):
        raise ValueError("GitHub 链接中的分支或文件路径无效。")
    return repo, kind, ref, tuple(path)


class _GitHubRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        url = urlsplit(newurl)
        if url.scheme != "https" or url.netloc.lower() not in {"api.github.com", "codeload.github.com"}:
            raise ValueError("GitHub 返回了无法识别的下载地址。")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def find_community_repos(keyword):
    keyword = keyword.strip()
    if len(keyword) > 100:
        raise ValueError("搜索词最多 100 字。")
    terms = f"{keyword} in:name,description,readme " if keyword else ""
    query = f"{terms}topic:agent-skills is:public archived:false"
    params = urlencode({"q": query, "sort": "stars", "order": "desc", "per_page": 12})
    request = Request(f"https://api.github.com/search/repositories?{params}", headers={
        "Accept": "application/vnd.github+json", "User-Agent": "MuseDesk",
    })
    try:
        with build_opener(_GitHubRedirect()).open(request, timeout=10) as response:
            result = json.loads(response.read(1024 * 1024))
    except HTTPError as error:
        if error.code in {403, 429}:
            raise ValueError("GitHub 搜索暂时限流，稍后再试。") from None
        raise ValueError(f"GitHub 搜索失败（HTTP {error.code}）。") from None
    except (OSError, ValueError):
        raise ValueError("无法获取 GitHub 仓库，请检查网络后重试。") from None

    items = []
    for item in result["items"]:
        if item.get("private") or item.get("archived"):
            continue
        repo = item["full_name"]
        items.append({
            "repo": repo,
            "description": item.get("description") or "",
            "stars": item["stargazers_count"],
            "url": f"https://github.com/{repo}",
        })
    return items


def open_community_source(value):
    _github_link(value)
    if not webbrowser.open(value.strip()):
        raise ValueError("无法打开默认浏览器。")


def read_community_skill(value):
    repo, kind, ref, path = _github_link(value)
    if kind != "blob" or path[-1].casefold() != "skill.md":
        raise ValueError("请选择 GitHub 上的 SKILL.md。")
    url = f"https://api.github.com/repos/{repo}/contents/{quote('/'.join(path))}?{urlencode({'ref': ref})}"
    request = Request(url, headers={"Accept": "application/vnd.github.raw+json", "User-Agent": "MuseDesk"})
    try:
        with build_opener(_GitHubRedirect()).open(request, timeout=10) as response:
            raw = response.read(MAX_SKILL_BYTES + 1)
    except HTTPError as error:
        if error.code == 404:
            raise ValueError("GitHub 上的 Skill 已移动或不可访问。") from None
        raise ValueError(f"GitHub 暂时无法读取 Skill（HTTP {error.code}）。") from None
    except OSError:
        raise ValueError("无法连接 GitHub，请检查网络后重试。") from None
    if len(raw) > MAX_SKILL_BYTES:
        raise ValueError("Skill 文件超过 2 MB，请使用文件上传。")
    return raw.decode("utf-8-sig", errors="replace")


def _download_archive(repo, ref):
    url = f"https://api.github.com/repos/{repo}/zipball"
    if ref:
        url += "/" + quote(ref, safe="")
    request = Request(url, headers={"Accept": "application/vnd.github+json", "User-Agent": "MuseDesk"})
    try:
        with build_opener(_GitHubRedirect()).open(request, timeout=15) as response:
            raw = response.read(MAX_ARCHIVE_BYTES + 1)
    except HTTPError as error:
        if error.code == 404:
            raise ValueError("GitHub 找不到该公开仓库或分支，请检查链接。") from None
        if error.code in {403, 429}:
            raise ValueError("GitHub 拒绝请求或已限流，请稍后重试。") from None
        raise ValueError(f"GitHub 下载失败（HTTP {error.code}），请稍后重试。") from None
    except (URLError, OSError):
        raise ValueError("无法连接 GitHub，请检查网络后重试。") from None
    if len(raw) > MAX_ARCHIVE_BYTES:
        raise ValueError("GitHub 仓库压缩包超过 50 MB，请下载后从本地导入所需文件夹。")
    return raw


def _archive_files(archive):
    files = {}
    for entry in archive.infolist():
        if entry.is_dir() or (entry.external_attr >> 16) & 0o170000 == 0o120000:
            continue
        parts = tuple(entry.orig_filename.split("/"))
        if len(parts) < 2 or any(
            not part or part != part.rstrip(" .") or part in {".", ".."}
            or re.search(r'[<>:"\\|?*\x00-\x1f]', part)
            or PureWindowsPath(part).is_reserved()
            for part in parts
        ):
            continue
        _, *relative = parts
        if any(part.casefold() in SKIP_DIRS for part in relative[:-1]):
            continue
        if relative[-1].casefold() != GITHUB_SOURCE_FILE:
            path = tuple(relative)
            if path in files:
                raise ValueError("GitHub 压缩包包含重名文件。")
            files[path] = entry
    return files


def _select_skills(files, kind, path):
    if kind == "blob":
        if path not in files or Path(path[-1]).suffix.lower() not in {".md", ".markdown"}:
            raise ValueError("链接所指的 Markdown 文件不存在或无法导入。")
        return [path]
    candidates = sorted(
        file for file in files if file[-1].casefold() == "skill.md" and file[:len(path)] == path
    )
    if not candidates:
        raise ValueError("该 GitHub 位置未找到 SKILL.md。也可以粘贴具体 Markdown 文件的链接。")
    exact = next((file for file in candidates if file[:-1] == path), None)
    return [exact] if exact else candidates[:MAX_BATCH_IMPORT]


def _stage_skill(archive, files, entry, destination):
    folder = entry[:-1]
    bundle = (
        [(path[len(folder):], info) for path, info in files.items() if path[:len(folder)] == folder]
        if entry[-1].casefold() == "skill.md"
        else [((entry[-1],), files[entry])]
    )
    total = sum(info.file_size for _, info in bundle)
    if len(bundle) > MAX_BUNDLE_FILES or total > MAX_BUNDLE_BYTES or files[entry].file_size > MAX_SKILL_BYTES:
        raise ValueError(f"技能包「{'/'.join(entry)}」超过本地仓库的文件数或体积限制，请选择更小的技能包。")
    if len({"/".join(path).casefold() for path, _ in bundle}) != len(bundle):
        raise ValueError("技能包包含 Windows 无法区分的同名文件。")
    for path, info in bundle:
        target = destination.joinpath(*path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(archive.read(info))
    return total


def import_github_skills(data_dir, value):
    repo, kind, ref, path = _github_link(value)
    raw = _download_archive(repo, ref)
    root = skills_dir(data_dir)
    root.mkdir(parents=True, exist_ok=True)
    known = _existing_sources(root)
    imported = []
    try:
        with ZipFile(BytesIO(raw)) as archive, TemporaryDirectory(dir=root, prefix=".github-import-") as temporary:
            files = _archive_files(archive)
            entries = _select_skills(files, kind, path)
            staged = []
            staged_bytes = 0
            for index, entry in enumerate(entries):
                source = {"repo": repo, "ref": ref, "path": "/".join(entry)}
                source["url"] = f"https://github.com/{repo}" + (
                    f"/blob/{quote(ref, safe='')}/{quote(source['path'])}" if ref else ""
                )
                if (repo.casefold(), ref, source["path"]) in known:
                    continue
                destination = Path(temporary) / str(index)
                staged_bytes += _stage_skill(archive, files, entry, destination)
                if staged_bytes > MAX_ARCHIVE_BYTES:
                    raise ValueError("所选技能包合计超过 50 MB，请分批导入。")
                write_json(destination / GITHUB_SOURCE_FILE, source)
                name = entry[-2] if entry[-1].casefold() == "skill.md" and len(entry) > 1 else (
                    repo.split("/")[-1] if entry[-1].casefold() == "skill.md" else Path(entry[-1]).stem
                )
                stem = _safe_slug(re.sub(r"[^A-Za-z0-9\u4e00-\u9fff._ -]", "-", name).replace("..", "-"))
                staged.append((destination, stem if Path(stem).stem.casefold() not in RESERVED_WINDOWS else "skill"))
            for destination, stem in staged:
                target = _unique_target(root, stem)
                destination.rename(target)
                imported.append(target)
    except (BadZipFile, RuntimeError, OSError) as error:
        for item in imported:
            rmtree(item)
        raise ValueError("无法完整导入 GitHub 技能包，请检查压缩包或本地目录权限。") from error
    return len(imported), len(entries) - len(imported)


def _existing_sources(root):
    sources = set()
    for folder in root.iterdir():
        meta = folder / GITHUB_SOURCE_FILE
        if folder.is_symlink() or meta.is_symlink() or not meta.is_file() or meta.stat().st_size > 8192:
            continue
        try:
            item = read_json(meta, {})
        except (OSError, ValueError):
            continue
        if isinstance(item, dict) and all(isinstance(item.get(key), str) for key in ("repo", "ref", "path")):
            sources.add((item["repo"].casefold(), item["ref"], item["path"]))
    return sources

def _fingerprint(folder):
    digest = hashlib.sha256()
    files = {}
    for path in sorted(folder.rglob("*")):
        if path.is_symlink() or path.is_junction():
            raise ValueError("技能包含链接，请手动检查。")
        if path.is_file() and path != folder / GITHUB_SOURCE_FILE:
            key = path.relative_to(folder).as_posix()
            with path.open("rb") as stream:
                files[key] = hashlib.file_digest(stream, "sha256").hexdigest()
            digest.update(key.encode() + b"\0" + files[key].encode())
    return digest.hexdigest(), files


def update_bundle(data_dir, skill_id, expected=None, restore=False):
    root = skills_dir(data_dir)
    local = _validate_skill_id(root, skill_id)
    if not local.is_dir():
        raise ValueError("仅支持从 GitHub 导入的技能包。")
    backups = data_dir / "skill-history"
    backups.mkdir(exist_ok=True)
    backup = backups / skill_id
    with TemporaryDirectory(dir=backups) as temp:
        fresh = Path(temp) / "new"
        old = Path(temp) / "previous"
        if restore:
            if not backup.is_dir() or not _entry_file(backup):
                raise ValueError("没有可恢复的上一版。")
            fresh = backup
        else:
            source = read_json(local / GITHUB_SOURCE_FILE, {})
            repo, _, ref, _ = _github_link(source.get("url", ""))
            if repo != source.get("repo") or ref != source.get("ref"):
                raise ValueError("Skill 来源不一致。")
            entry = tuple(source["path"].split("/"))
            try:
                with ZipFile(BytesIO(_download_archive(repo, ref))) as archive:
                    files = _archive_files(archive)
                    if entry not in files:
                        raise ValueError("上游已移动或删除该 Skill。")
                    _stage_skill(archive, files, entry, fresh)
            except BadZipFile as exc:
                raise ValueError("无法读取 GitHub 更新包。") from exc
            write_json(fresh / GITHUB_SOURCE_FILE, source)
        before, left = _fingerprint(local)
        after, right = _fingerprint(fresh)
        token = before + after
        changes = sorted(k for k in left.keys() | right.keys() if left.get(k) != right.get(k))
        if not expected:
            return {"token": token, "changes": changes, "canRestore": backup.is_dir()}
        if token != expected:
            raise ValueError("本地或上游内容已变化，请重新检查。")
        if not changes:
            return
        local.rename(old)
        try:
            fresh.rename(local)
        except OSError:
            old.rename(local)
            raise
        try:
            if backup.exists():
                backup.rename(Path(temp) / "expired")
            old.rename(backup)
        except OSError:
            local.rename(Path(temp) / "failed")
            old.rename(local)
            raise
