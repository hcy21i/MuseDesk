from datetime import datetime, timezone
from pathlib import Path
import re
from shutil import rmtree
import yaml

from backend.store import read_json, write_bytes


MAX_SKILL_BYTES = 2 * 1024 * 1024
MAX_BUNDLE_BYTES = 10 * 1024 * 1024
MAX_BUNDLE_FILES = 100
MAX_BATCH_IMPORT = 50
SKILL_EXTENSIONS = {".md", ".markdown", ".txt"}
BUNDLE_EXTENSIONS = {".md", ".markdown"}
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv"}
GITHUB_SOURCE_FILE = ".musedesk-github.json"
RESERVED_WINDOWS = {
    "con", "prn", "aux", "nul",
    *(f"com{i}" for i in range(1, 10)),
    *(f"lpt{i}" for i in range(1, 10)),
}


def skills_dir(data_dir: Path) -> Path:
    return (Path(data_dir) / "skills").resolve()


def _validate_skill_id(root: Path, skill_id: str) -> Path:
    if (
        not isinstance(skill_id, str)
        or not re.fullmatch(r"[A-Za-z0-9\u4e00-\u9fff._ -]{1,96}", skill_id)
        or ".." in skill_id
        or skill_id != skill_id.strip(" .")
    ):
        raise ValueError("Skill 标识无效。")
    stem = Path(skill_id).stem.lower()
    if skill_id.lower() in RESERVED_WINDOWS or stem in RESERVED_WINDOWS:
        raise ValueError("Skill 标识无效。")
    target = root / skill_id
    if target.is_symlink() or target.resolve().parent != root:
        raise ValueError("Skill 标识无效。")
    return target


def _safe_slug(text: str, fallback: str = "skill") -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f\x7f]', "", str(text or ""))
    collapsed = re.sub(r"\s+", "-", cleaned).strip(". -")
    slug = collapsed[:64].strip(". -")
    if not slug or slug.lower() in RESERVED_WINDOWS:
        return fallback
    return slug


def _unique_target(root: Path, stem: str, suffix: str = "") -> Path:
    base = stem[: max(1, 80 - len(suffix))].strip(". -") or "skill"
    candidate = root / f"{base}{suffix}"
    if not candidate.exists() and not candidate.is_symlink():
        return candidate
    index = 2
    while True:
        tag = f"-{index}"
        trimmed = base[: max(1, 96 - len(suffix) - len(tag))].rstrip(". -") or "skill"
        candidate = root / f"{trimmed}{tag}{suffix}"
        if not candidate.exists() and not candidate.is_symlink():
            return candidate
        index += 1


def _normalize_tags(raw_tags) -> list[str]:
    if raw_tags is None:
        return []
    if isinstance(raw_tags, str):
        items = re.split(r"[,，]", raw_tags)
    elif isinstance(raw_tags, (list, tuple)):
        items = [str(item) for item in raw_tags]
    else:
        return []
    tags = []
    seen = set()
    for item in items:
        clean = " ".join(item.split()).strip()[:24]
        key = clean.casefold()
        if clean and key not in seen:
            seen.add(key)
            tags.append(clean)
            if len(tags) >= 8:
                break
    return tags


def _parse_markdown(raw: str, fallback_name: str) -> dict:
    normalized = raw.replace("\r\n", "\n").replace("\r", "\n")
    lines = normalized.split("\n")
    frontmatter = {}
    body = normalized
    if lines and lines[0].rstrip() == "---":
        for idx in range(1, len(lines)):
            if lines[idx].rstrip() == "---":
                fm_text = "\n".join(lines[1:idx])
                try:
                    loaded = yaml.safe_load(fm_text)
                    if isinstance(loaded, dict):
                        frontmatter = loaded
                except Exception:
                    frontmatter = {}
                body = "\n".join(lines[idx + 1 :])
                break

    raw_name = frontmatter.get("name")
    name = " ".join(raw_name.split()).strip()[:64] if isinstance(raw_name, str) and raw_name.strip() else ""
    if not name:
        for line in body.splitlines():
            heading = re.match(r"^#\s+(.+)$", line.strip())
            if heading:
                name = " ".join(heading.group(1).split())[:64]
                break
    if not name:
        name = fallback_name[:64] or "未命名 Skill"

    raw_desc = frontmatter.get("description")
    description = (
        " ".join(raw_desc.split()).strip()[:160]
        if isinstance(raw_desc, str) and raw_desc.strip()
        else ""
    )
    if not description:
        for line in body.splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or stripped.startswith("```") or re.fullmatch(r"[-=*_]{3,}", stripped):
                continue
            description = " ".join(stripped.split())[:160]
            break

    tags = _normalize_tags(frontmatter.get("tags"))
    clean_body = body.lstrip("\n")
    preview = " ".join(clean_body.split())[:160]
    return {
        "name": name,
        "description": description,
        "tags": tags,
        "body": clean_body,
        "preview": preview,
    }


def _render_markdown(name: str, description: str, tags: list[str], body: str) -> str:
    meta: dict[str, object] = {"name": name}
    if description:
        meta["description"] = description
    if tags:
        meta["tags"] = tags
    frontmatter = yaml.safe_dump(meta, allow_unicode=True, sort_keys=False).strip()
    clean_body = body.replace("\r\n", "\n").replace("\r", "\n").lstrip("\n").rstrip()
    if clean_body:
        return f"---\n{frontmatter}\n---\n\n{clean_body}\n"
    return f"---\n{frontmatter}\n---\n"


def _entry_file(item_path: Path) -> Path | None:
    if item_path.is_symlink():
        return None
    if item_path.is_file():
        return item_path if item_path.suffix.lower() in SKILL_EXTENSIONS else None
    if item_path.is_dir():
        children = sorted(
            (child for child in item_path.iterdir() if not child.is_symlink() and child.is_file()),
            key=lambda p: p.name.lower(),
        )
        for preferred in ("skill.md", "readme.md"):
            match = next((child for child in children if child.name.lower() == preferred), None)
            if match is not None:
                return match
        return next((child for child in children if child.suffix.lower() in BUNDLE_EXTENSIONS), None)
    return None


def _bundle_files(item_path: Path, entry: Path) -> list[tuple[str, int]]:
    if item_path.is_file():
        return [(entry.name, entry.stat().st_size)]
    collected = []

    def walk(current: Path):
        for child in sorted(current.iterdir(), key=lambda p: p.name.lower()):
            if child.is_symlink():
                continue
            if child.is_dir():
                if child.name in SKIP_DIRS:
                    continue
                walk(child)
            elif child.is_file() and child.name.casefold() != GITHUB_SOURCE_FILE:
                collected.append((child.relative_to(item_path).as_posix(), child.stat().st_size))

    walk(item_path)
    entry_rel = entry.relative_to(item_path).as_posix()
    collected.sort(key=lambda item: (0 if item[0] == entry_rel else 1, item[0].lower()))
    return collected


def _summary_from_item(item_path: Path, entry: Path, parsed: dict) -> dict:
    is_bundle = item_path.is_dir()
    files = _bundle_files(item_path, entry)
    stat = entry.stat()
    summary = {
        "id": item_path.name,
        "name": parsed["name"],
        "description": parsed["description"],
        "tags": parsed["tags"],
        "kind": "bundle" if is_bundle else "file",
        "entryFile": entry.name,
        "path": str(entry.resolve()),
        "dirPath": str(item_path.resolve()),
        "fileCount": len(files),
        "sizeBytes": sum(size for _, size in files),
        "updatedAt": datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat(),
        "preview": parsed["preview"],
    }
    if is_bundle:
        source_path = item_path / GITHUB_SOURCE_FILE
        if source_path.is_file() and not source_path.is_symlink() and source_path.stat().st_size <= 8192:
            try:
                source = read_json(source_path, {})
            except (OSError, ValueError):
                source = None
            if isinstance(source, dict) and all(isinstance(source.get(key), str) for key in ("repo", "url", "path")):
                summary["githubSource"] = source
    return summary


def _decode_utf8(raw_bytes: bytes) -> str:
    return raw_bytes.decode("utf-8-sig", errors="replace")


def list_skills(data_dir: Path) -> list[dict]:
    root = skills_dir(data_dir)
    if not root.is_dir():
        return []
    entries = []
    for item_path in root.iterdir():
        if item_path.is_symlink():
            continue
        try:
            entry = _entry_file(item_path)
            if entry is None:
                continue
            with entry.open("rb") as handle:
                raw = _decode_utf8(handle.read(MAX_SKILL_BYTES))
            fallback = item_path.name if item_path.is_dir() else item_path.stem
            parsed = _parse_markdown(raw, fallback)
            entries.append(_summary_from_item(item_path, entry, parsed))
        except OSError:
            continue
    entries.sort(key=lambda item: (item["updatedAt"], item["name"].casefold()), reverse=True)
    return entries


def read_skill(data_dir: Path, skill_id: str) -> dict:
    root = skills_dir(data_dir)
    item_path = _validate_skill_id(root, skill_id)
    entry = _entry_file(item_path)
    if entry is None:
        raise ValueError("找不到该 Skill。")
    size = entry.stat().st_size
    if size > MAX_SKILL_BYTES:
        raise ValueError("Skill 文件过大，超过 2 MB 读取限制。")
    raw = _decode_utf8(entry.read_bytes())
    fallback = item_path.name if item_path.is_dir() else item_path.stem
    parsed = _parse_markdown(raw, fallback)
    files = [name for name, _ in _bundle_files(item_path, entry)]
    return {
        **_summary_from_item(item_path, entry, parsed),
        "body": parsed["body"],
        "raw": raw,
        "files": files,
    }


def save_skill(
    data_dir: Path,
    *,
    skill_id: str | None = None,
    name: str,
    description: str = "",
    tags=None,
    body: str = "",
) -> dict:
    clean_name = " ".join(str(name or "").split()).strip()
    clean_desc = " ".join(str(description or "").split()).strip()
    if not clean_name or len(clean_name) > 64:
        raise ValueError("请填写 Skill 名称，最多 64 字。")
    if len(clean_desc) > 200:
        raise ValueError("简介最多 200 字。")
    clean_tags = _normalize_tags(tags)
    raw = _render_markdown(clean_name, clean_desc, clean_tags, str(body or ""))
    encoded = raw.encode("utf-8")
    if len(encoded) > MAX_SKILL_BYTES:
        raise ValueError("Skill 内容过大，请控制在 2 MB 以内。")

    root = skills_dir(data_dir)
    root.mkdir(parents=True, exist_ok=True)
    if skill_id:
        item_path = _validate_skill_id(root, skill_id)
        entry = _entry_file(item_path)
        if entry is None:
            raise ValueError("找不到该 Skill。")
    else:
        item_path = _unique_target(root, _safe_slug(clean_name), ".md")
        entry = item_path

    write_bytes(entry, encoded)
    parsed = _parse_markdown(raw, item_path.name if item_path.is_dir() else item_path.stem)
    return _summary_from_item(item_path, entry, parsed)


def delete_skill(data_dir: Path, skill_id: str) -> None:
    root = skills_dir(data_dir)
    item_path = _validate_skill_id(root, skill_id)
    if _entry_file(item_path) is None:
        raise ValueError("Skill 不存在。")
    if item_path.is_dir():
        rmtree(item_path)
    else:
        item_path.unlink()


def import_skill_files(data_dir: Path, paths: list[Path]) -> int:
    root = skills_dir(data_dir)
    root.mkdir(parents=True, exist_ok=True)
    imported = 0
    for raw_path in paths:
        if imported >= MAX_BATCH_IMPORT:
            break
        src = Path(raw_path)
        if src.is_symlink() or not src.is_file() or src.suffix.lower() not in SKILL_EXTENSIONS:
            continue
        if src.stat().st_size > MAX_SKILL_BYTES:
            continue
        data = src.read_bytes()
        if src.name.lower() == "skill.md":
            parsed = _parse_markdown(_decode_utf8(data), src.parent.name or "skill")
            stem = _safe_slug(parsed["name"] or src.parent.name, fallback="skill")
        else:
            stem = _safe_slug(src.stem, fallback="skill")
        target = _unique_target(root, stem, ".md")
        write_bytes(target, data)
        imported += 1
    if imported == 0:
        raise ValueError("未找到可导入的 Markdown (.md) 技能文件。")
    return imported


def _copy_bundle(src: Path, root: Path) -> Path:
    items: list[tuple[Path, Path, int]] = []
    total_bytes = 0

    def walk(current: Path):
        nonlocal total_bytes
        for child in sorted(current.iterdir(), key=lambda p: p.name.lower()):
            if child.is_symlink():
                continue
            if child.is_dir():
                if child.name in SKIP_DIRS:
                    continue
                walk(child)
            elif child.is_file() and child.name.casefold() != GITHUB_SOURCE_FILE:
                size = child.stat().st_size
                if len(items) >= MAX_BUNDLE_FILES:
                    raise ValueError(f"技能包「{src.name}」文件数超过 {MAX_BUNDLE_FILES} 个限制。")
                total_bytes += size
                if total_bytes > MAX_BUNDLE_BYTES:
                    raise ValueError(f"技能包「{src.name}」体积超过 10 MB 限制。")
                items.append((child, child.relative_to(src), size))

    walk(src)
    if not items:
        raise ValueError(f"技能包「{src.name}」为空。")
    dst_dir = _unique_target(root, _safe_slug(src.name))
    dst_dir.mkdir(parents=True, exist_ok=False)
    try:
        for child, rel, _ in items:
            dst_file = dst_dir / rel
            dst_file.parent.mkdir(parents=True, exist_ok=True)
            write_bytes(dst_file, child.read_bytes())
    except BaseException:
        rmtree(dst_dir, ignore_errors=True)
        raise
    return dst_dir


def import_skill_folder(data_dir: Path, folder: Path) -> int:
    src = Path(folder)
    if src.is_symlink() or not src.is_dir():
        raise ValueError("所选文件夹无效。")
    root = skills_dir(data_dir)
    root.mkdir(parents=True, exist_ok=True)
    src_resolved = src.resolve()
    if src_resolved == root or root in src_resolved.parents:
        raise ValueError("不能重复导入技能仓库自身目录。")

    has_root_skill_md = any(
        not child.is_symlink() and child.is_file() and child.name.lower() == "skill.md"
        for child in src.iterdir()
    )
    if has_root_skill_md:
        _copy_bundle(src, root)
        return 1

    imported = 0
    direct_files = []
    for child in sorted(src.iterdir(), key=lambda p: p.name.lower()):
        if imported >= MAX_BATCH_IMPORT:
            break
        if child.is_symlink():
            continue
        if child.is_dir() and child.name not in SKIP_DIRS:
            has_child_skill = any(
                not item.is_symlink() and item.is_file() and item.name.lower() == "skill.md"
                for item in child.iterdir()
            )
            if has_child_skill:
                _copy_bundle(child, root)
                imported += 1
        elif child.is_file() and child.suffix.lower() in BUNDLE_EXTENSIONS:
            direct_files.append(child)

    if direct_files and imported < MAX_BATCH_IMPORT:
        imported += import_skill_files(data_dir, direct_files[: MAX_BATCH_IMPORT - imported])

    if imported == 0:
        raise ValueError("所选文件夹中未找到 SKILL.md 或 Markdown (.md) 技能文件。")
    return imported


def export_skill(data_dir: Path, skill_id: str, destination: Path) -> Path:
    detail = read_skill(data_dir, skill_id)
    dest = Path(destination)
    if dest.suffix.lower() != ".md":
        dest = dest.with_name(dest.name + ".md")
        if dest.exists():
            raise ValueError("同名 Markdown 已存在，请选择该文件以确认覆盖，或换一个文件名。")
    write_bytes(dest, Path(detail["path"]).read_bytes())
    return dest
