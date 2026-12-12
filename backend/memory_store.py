"""Thread/async-safe Markdown persistence, snapshot storage, and non-destructive merger."""

from __future__ import annotations

import asyncio
import base64
import binascii
import os
import re
import tempfile
import time
from datetime import datetime
from typing import Literal

from backend import config
from backend.schemas import MemoryUpdate, ProjectDetail, ProjectSummary

PROJECT_ID_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_SECTION_RE = re.compile(r"^##\s+(.+?)\s*$")
_PLACEHOLDER_NONE = "- (none recorded yet)"
_PLACEHOLDER_SNAPSHOTS = "- (no snapshots pinned yet)"
_PLACEHOLDER_GOAL_PREFIX = "- workspace initialized"

_locks: dict[str, asyncio.Lock] = {}


def get_project_lock(project_id: str) -> asyncio.Lock:
    """Return the per-project asyncio.Lock, creating it on first use."""
    lock = _locks.get(project_id)
    if lock is None:
        lock = asyncio.Lock()
        _locks[project_id] = lock
    return lock


def validate_project_id(project_id: str) -> str:
    """Validate project_id slug against length and path-traversal rules."""
    if (
        not project_id
        or len(project_id) > 80
        or "/" in project_id
        or "\\" in project_id
        or ".." in project_id
        or not PROJECT_ID_RE.fullmatch(project_id)
    ):
        raise ValueError("Invalid project ID")
    return project_id


def slugify(raw: str) -> str:
    """Convert an arbitrary project name or filename into a safe ASCII slug."""
    base = raw.strip().replace("\\", "/").rsplit("/", 1)[-1]
    stem = re.sub(r"\.(?:md|markdown)$", "", base, flags=re.IGNORECASE)
    slug = re.sub(r"[^a-z0-9]+", "-", stem.lower()).strip("-")
    slug = slug[:72].strip("-")
    return slug or "untitled-project"


def _project_path(project_id: str) -> str:
    return os.path.join(config.PROJECTS_DIR, f"{project_id}.md")


def _project_assets_dir(project_id: str) -> str:
    return os.path.join(config.ASSETS_DIR, project_id)


def _unique_project_id(base_slug: str) -> str:
    """Return an unused project_id in PROJECTS_DIR, appending -2, -3... on collision."""
    os.makedirs(config.PROJECTS_DIR, exist_ok=True)
    if not os.path.exists(_project_path(base_slug)):
        return base_slug
    counter = 2
    while True:
        suffix = f"-{counter}"
        candidate = f"{base_slug[: 80 - len(suffix)].rstrip('-')}{suffix}"
        if not os.path.exists(_project_path(candidate)):
            return candidate
        counter += 1


def _atomic_write(target_path: str, data: str | bytes, project_id: str) -> None:
    """Write text or bytes atomically via NamedTemporaryFile + fsync + os.replace."""
    target_dir = os.path.dirname(target_path) or "."
    os.makedirs(target_dir, exist_ok=True)
    is_bytes = isinstance(data, bytes)
    mode = "wb" if is_bytes else "w"
    kwargs = {"encoding": "utf-8"} if not is_bytes else {}
    tmp_path: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode=mode,
            dir=target_dir,
            prefix=f".tmp_{project_id}_",
            delete=False,
            **kwargs,
        ) as f:
            tmp_path = f.name
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, target_path)
    except Exception:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
        raise


def _atomic_write_text(target_path: str, content: str, project_id: str) -> None:
    _atomic_write(target_path, content, project_id)


def _atomic_write_bytes(target_path: str, data: bytes, project_id: str) -> None:
    _atomic_write(target_path, data, project_id)


def _extract_title(markdown: str, fallback: str) -> str:
    """Extract the first Markdown H1 title, or fall back to provided name."""
    for line in markdown.splitlines():
        stripped = line.strip()
        if stripped.startswith("# "):
            title = stripped[2:].strip()
            if title:
                return title
    return fallback


def _humanize_slug(project_id: str) -> str:
    return " ".join(part.capitalize() for part in project_id.split("-"))


def _build_starter_markdown(
    name: str, template: Literal["general", "hardware"]
) -> str:
    specs_heading = (
        "## Components & Pinouts" if template == "hardware" else "## Key Facts & Specs"
    )
    return (
        f"# Project: {name}\n\n"
        "## Goal & Context\n"
        "- Workspace initialized. Define target build, scope, and constraints.\n\n"
        f"{specs_heading}\n"
        "- (None recorded yet)\n\n"
        "## Completed Steps\n"
        "- (None recorded yet)\n\n"
        "## Warnings & Quirks\n"
        "- (None recorded yet)\n\n"
        "## Next Step\n"
        "- Capture workspace view or state your first engineering goal.\n\n"
        "## Visual Snapshots\n"
        "- (No snapshots pinned yet)\n"
    )


async def write_markdown(
    project_id: str, content: str, *, must_exist: bool = False
) -> str:
    """Validate and atomically write non-empty Markdown for a project."""
    validate_project_id(project_id)
    if not content or not content.strip():
        raise ValueError("Markdown content cannot be empty")
    path = _project_path(project_id)
    async with get_project_lock(project_id):
        if must_exist and not os.path.exists(path):
            raise FileNotFoundError(f"Project '{project_id}' not found")
        _atomic_write_text(path, content, project_id)
    return content


async def read_markdown(project_id: str) -> str:
    """Read UTF-8 Markdown for an existing project."""
    validate_project_id(project_id)
    path = _project_path(project_id)
    if not os.path.exists(path):
        raise FileNotFoundError(f"Project '{project_id}' not found")
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


async def create_project(
    name: str, template: Literal["general", "hardware"] = "hardware"
) -> ProjectDetail:
    """Create a new project from a starter template."""
    clean_name = name.strip() or "Untitled Project"
    project_id = _unique_project_id(slugify(clean_name))
    md = _build_starter_markdown(clean_name, template)
    await write_markdown(project_id, md)
    return ProjectDetail(
        id=project_id,
        title=f"Project: {clean_name}",
        markdown=md,
    )


async def import_project(filename: str, content: str) -> ProjectDetail:
    """Import an arbitrary Markdown file verbatim under a unique slug."""
    if not content or not content.strip():
        raise ValueError("Imported Markdown content cannot be empty")
    project_id = _unique_project_id(slugify(filename))
    await write_markdown(project_id, content)
    fallback = os.path.basename(filename.strip()) or project_id
    title = _extract_title(content, fallback=fallback)
    return ProjectDetail(id=project_id, title=title, markdown=content)


async def get_project(project_id: str) -> ProjectDetail:
    """Return ProjectDetail for an existing project."""
    md = await read_markdown(project_id)
    title = _extract_title(md, fallback=_humanize_slug(project_id))
    return ProjectDetail(id=project_id, title=title, markdown=md)


async def list_projects() -> list[ProjectSummary]:
    """List all projects sorted by mtime descending; auto-create default if empty."""
    os.makedirs(config.PROJECTS_DIR, exist_ok=True)

    def _scan_md_files() -> list[str]:
        entries = []
        for entry in os.scandir(config.PROJECTS_DIR):
            if (
                entry.is_file()
                and not entry.name.startswith(".")
                and entry.name.endswith(".md")
            ):
                entries.append(entry.name)
        return entries

    filenames = _scan_md_files()
    if not filenames:
        await create_project("Default Workspace", "hardware")
        filenames = _scan_md_files()

    summaries: list[ProjectSummary] = []
    for fname in filenames:
        pid = fname[:-3]
        try:
            validate_project_id(pid)
        except ValueError:
            continue
        path = _project_path(pid)
        try:
            mtime = os.path.getmtime(path)
            with open(path, "r", encoding="utf-8") as f:
                content = f.read()
        except OSError:
            continue
        title = _extract_title(content, fallback=_humanize_slug(pid))
        summaries.append(ProjectSummary(id=pid, title=title, updated_at=mtime))

    summaries.sort(key=lambda item: item.updated_at, reverse=True)
    return summaries


def _decode_base64_image(frame_b64: str) -> bytes:
    cleaned = frame_b64.split(",", 1)[-1].strip()
    if not cleaned:
        raise ValueError("Empty camera frame")
    try:
        data = base64.b64decode(cleaned, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("Invalid base64 image data") from exc
    if not data:
        raise ValueError("Decoded camera frame is empty")
    return data


def _sanitize_label(label: str | None) -> str:
    if not label:
        return "Workspace snapshot"
    cleaned = re.sub(r"[\r\n\[\]()]+", " ", label).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned or "Workspace snapshot"


def _save_snapshot_bytes_locked(project_id: str, frame_b64: str) -> str:
    """Decode and atomically write JPEG frame under an already-held project lock."""
    img_bytes = _decode_base64_image(frame_b64)
    assets_dir = _project_assets_dir(project_id)
    os.makedirs(assets_dir, exist_ok=True)
    ms = int(time.time() * 1000)
    while True:
        filename = f"frame-{ms}.jpg"
        target_path = os.path.join(assets_dir, filename)
        if not os.path.exists(target_path):
            break
        ms += 1
    _atomic_write_bytes(target_path, img_bytes, project_id)
    return f"/project-assets/{project_id}/{filename}"


def _parse_markdown_sections(markdown: str) -> tuple[list[str], list[tuple[str, list[str]]]]:
    """Split Markdown into preamble lines and ordered (heading, body_lines) pairs."""
    preamble: list[str] = []
    sections: list[tuple[str, list[str]]] = []
    current_heading: str | None = None
    current_body: list[str] = []
    in_code_block = False

    for line in markdown.splitlines():
        stripped = line.strip()
        if stripped.startswith("```"):
            in_code_block = not in_code_block

        if not in_code_block:
            match = _SECTION_RE.match(line)
            if match:
                if current_heading is None:
                    preamble = current_body
                else:
                    sections.append((current_heading, current_body))
                current_heading = match.group(1).strip()
                current_body = []
                continue

        current_body.append(line)

    if current_heading is None:
        preamble = current_body
    else:
        sections.append((current_heading, current_body))

    return preamble, sections


def _reassemble_markdown(
    preamble: list[str], sections: list[tuple[str, list[str]]]
) -> str:
    """Reconstruct clean Markdown while preserving section ordering and spacing."""
    chunks: list[str] = []
    trimmed_preamble = list(preamble)
    while trimmed_preamble and not trimmed_preamble[-1].strip():
        trimmed_preamble.pop()
    if trimmed_preamble:
        chunks.append("\n".join(trimmed_preamble))

    for heading, body in sections:
        trimmed_body = list(body)
        while trimmed_body and not trimmed_body[0].strip():
            trimmed_body.pop(0)
        while trimmed_body and not trimmed_body[-1].strip():
            trimmed_body.pop()
        if trimmed_body:
            chunks.append(f"## {heading}\n" + "\n".join(trimmed_body))
        else:
            chunks.append(f"## {heading}")

    return "\n\n".join(chunks).rstrip() + "\n"


def _find_section_index(
    sections: list[tuple[str, list[str]]], aliases: tuple[str, ...]
) -> int | None:
    normalized_aliases = {a.lower() for a in aliases}
    for idx, (heading, _) in enumerate(sections):
        if heading.strip().lower() in normalized_aliases:
            return idx
    return None


def _get_or_create_section(
    sections: list[tuple[str, list[str]]],
    aliases: tuple[str, ...],
    default_heading: str,
) -> int:
    idx = _find_section_index(sections, aliases)
    if idx is not None:
        return idx
    sections.append((default_heading, []))
    return len(sections) - 1


def _strip_placeholder_lines(body: list[str], placeholders: tuple[str, ...]) -> list[str]:
    cleaned: list[str] = []
    for line in body:
        low = line.strip().lower()
        if any(low == p or low.startswith(p) for p in placeholders):
            continue
        cleaned.append(line)
    return cleaned


def _normalize_bullet(text: str) -> str:
    cleaned = text.strip()
    cleaned = re.sub(r"^(?:[-*]\s*(?:\[[xX ]\]\s*)?)", "", cleaned)
    cleaned = re.sub(r"[^\w\s]", "", cleaned.lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def _collect_seen_bullets(
    preamble: list[str], sections: list[tuple[str, list[str]]]
) -> set[str]:
    seen: set[str] = set()
    all_lines = list(preamble)
    for _, body in sections:
        all_lines.extend(body)
    for line in all_lines:
        stripped = line.lstrip()
        if stripped.startswith("- ") or stripped.startswith("* "):
            norm = _normalize_bullet(stripped)
            if norm:
                seen.add(norm)
    return seen


def _append_snapshot_to_sections(
    sections: list[tuple[str, list[str]]], safe_label: str, public_url: str
) -> None:
    idx = _get_or_create_section(
        sections, ("visual snapshots", "snapshots"), "Visual Snapshots"
    )
    heading, body = sections[idx]
    body = _strip_placeholder_lines(body, (_PLACEHOLDER_SNAPSHOTS, _PLACEHOLDER_NONE))
    while body and not body[0].strip():
        body.pop(0)
    hh_mm = datetime.now().strftime("%H:%M")
    new_entry = [
        f"- **{safe_label}** ({hh_mm})",
        f"  ![{safe_label}]({public_url})",
    ]
    sections[idx] = (heading, new_entry + body)


async def save_and_pin_snapshot(
    project_id: str, frame_b64: str, label: str
) -> tuple[str, str]:
    """Save JPEG frame atomically and insert link under ## Visual Snapshots."""
    validate_project_id(project_id)
    path = _project_path(project_id)
    safe_label = _sanitize_label(label)

    async with get_project_lock(project_id):
        if not os.path.exists(path):
            raise FileNotFoundError(f"Project '{project_id}' not found")
        with open(path, "r", encoding="utf-8") as f:
            current_md = f.read()

        public_url = _save_snapshot_bytes_locked(project_id, frame_b64)
        preamble, sections = _parse_markdown_sections(current_md)
        _append_snapshot_to_sections(sections, safe_label, public_url)
        updated_md = _reassemble_markdown(preamble, sections)
        _atomic_write_text(path, updated_md, project_id)
        return updated_md, public_url


def _ext_for_mime(mime_type: str) -> str:
    low = (mime_type or "").lower().strip()
    if "svg" in low:
        return ".svg"
    if "png" in low:
        return ".png"
    if "webp" in low:
        return ".webp"
    return ".jpg"


async def save_generated_asset(
    project_id: str,
    img_bytes: bytes,
    mime_type: str,
    label: str | None = None,
    *,
    pin_to_memory: bool = False,
) -> tuple[str, str | None]:
    """Atomically save a generated image/SVG under project assets and optionally pin it."""
    validate_project_id(project_id)
    if not img_bytes:
        raise ValueError("Generated image payload is empty")
    path = _project_path(project_id)
    safe_label = _sanitize_label(label or "Visual Guide")
    ext = _ext_for_mime(mime_type)

    async with get_project_lock(project_id):
        if not os.path.exists(path):
            raise FileNotFoundError(f"Project '{project_id}' not found")
        assets_dir = _project_assets_dir(project_id)
        os.makedirs(assets_dir, exist_ok=True)
        ms = int(time.time() * 1000)
        while True:
            filename = f"gen-{ms}{ext}"
            target_path = os.path.join(assets_dir, filename)
            if not os.path.exists(target_path):
                break
            ms += 1
        _atomic_write_bytes(target_path, img_bytes, project_id)
        public_url = f"/project-assets/{project_id}/{filename}"
        updated_md: str | None = None
        if pin_to_memory:
            with open(path, "r", encoding="utf-8") as f:
                current_md = f.read()
            preamble, sections = _parse_markdown_sections(current_md)
            _append_snapshot_to_sections(sections, safe_label, public_url)
            updated_md = _reassemble_markdown(preamble, sections)
            _atomic_write_text(path, updated_md, project_id)
        return public_url, updated_md


async def pin_asset_url(project_id: str, asset_url: str, label: str | None = None) -> str:
    """Pin an existing /project-assets/<project_id>/<file> URL into ## Visual Snapshots."""
    validate_project_id(project_id)
    prefix = f"/project-assets/{project_id}/"
    clean_url = (asset_url or "").strip()
    if not clean_url.startswith(prefix) or ".." in clean_url or "/" in clean_url[len(prefix):]:
        raise ValueError("Invalid project asset URL")
    filename = clean_url[len(prefix):]
    if not os.path.exists(os.path.join(_project_assets_dir(project_id), filename)):
        raise FileNotFoundError(f"Asset '{filename}' not found")

    path = _project_path(project_id)
    safe_label = _sanitize_label(label or "Visual Guide")
    async with get_project_lock(project_id):
        if not os.path.exists(path):
            raise FileNotFoundError(f"Project '{project_id}' not found")
        with open(path, "r", encoding="utf-8") as f:
            current_md = f.read()
        preamble, sections = _parse_markdown_sections(current_md)
        _append_snapshot_to_sections(sections, safe_label, clean_url)
        updated_md = _reassemble_markdown(preamble, sections)
        _atomic_write_text(path, updated_md, project_id)
        return updated_md


async def clear_warnings(project_id: str) -> str:
    """Clear all items under ## Warnings & Quirks back to the default placeholder."""
    validate_project_id(project_id)
    path = _project_path(project_id)

    async with get_project_lock(project_id):
        if not os.path.exists(path):
            raise FileNotFoundError(f"Project '{project_id}' not found")
        with open(path, "r", encoding="utf-8") as f:
            current_md = f.read()

        preamble, sections = _parse_markdown_sections(current_md)
        for idx, (heading, _) in enumerate(sections):
            if heading.strip().lower() in {"warnings & quirks", "warnings"}:
                sections[idx] = (heading, ["- (None recorded yet)"])
        updated_md = _reassemble_markdown(preamble, sections)
        _atomic_write_text(path, updated_md, project_id)
        return updated_md


def get_recent_snapshot_paths(project_id: str, limit: int = 2) -> list[str]:
    """Return up to `limit` newest .jpg snapshot paths for a project."""
    validate_project_id(project_id)
    assets_dir = _project_assets_dir(project_id)
    if not os.path.isdir(assets_dir):
        return []
    candidates: list[tuple[float, str]] = []
    for entry in os.scandir(assets_dir):
        if (
            entry.is_file()
            and not entry.name.startswith(".")
            and entry.name.lower().endswith(".jpg")
        ):
            try:
                candidates.append((entry.stat().st_mtime, entry.path))
            except OSError:
                continue
    candidates.sort(key=lambda item: item[0], reverse=True)
    return [path for _, path in candidates[:limit]]


async def merge_memory_update(
    project_id: str,
    update: MemoryUpdate,
    frame_b64: str | None = None,
) -> str:
    """Merge structured MemoryUpdate into project Markdown without losing custom sections."""
    validate_project_id(project_id)
    path = _project_path(project_id)

    async with get_project_lock(project_id):
        if not os.path.exists(path):
            raise FileNotFoundError(f"Project '{project_id}' not found")
        with open(path, "r", encoding="utf-8") as f:
            current_md = f.read()

        preamble, sections = _parse_markdown_sections(current_md)
        seen_bullets = _collect_seen_bullets(preamble, sections)

        if update.goal_summary and update.goal_summary.strip():
            goal_text = update.goal_summary.strip()
            norm = _normalize_bullet(goal_text)
            if norm and norm not in seen_bullets:
                idx = _get_or_create_section(
                    sections, ("goal & context", "goal", "overview"), "Goal & Context"
                )
                heading, body = sections[idx]
                body = _strip_placeholder_lines(
                    body, (_PLACEHOLDER_GOAL_PREFIX, _PLACEHOLDER_NONE)
                )
                body.append(f"- {goal_text}")
                sections[idx] = (heading, body)
                seen_bullets.add(norm)

        if update.components_and_specs:
            idx = _get_or_create_section(
                sections,
                ("components & pinouts", "key facts & specs"),
                "Components & Pinouts",
            )
            heading, body = sections[idx]
            body = _strip_placeholder_lines(body, (_PLACEHOLDER_NONE,))
            for raw_item in update.components_and_specs:
                item = raw_item.strip()
                norm = _normalize_bullet(item)
                if item and norm and norm not in seen_bullets:
                    body.append(f"- {item}")
                    seen_bullets.add(norm)
            sections[idx] = (heading, body)

        if update.completed_steps:
            idx = _get_or_create_section(
                sections, ("completed steps",), "Completed Steps"
            )
            heading, body = sections[idx]
            body = _strip_placeholder_lines(body, (_PLACEHOLDER_NONE,))
            for raw_step in update.completed_steps:
                step = raw_step.strip()
                norm = _normalize_bullet(step)
                if step and norm and norm not in seen_bullets:
                    body.append(f"- [x] {step}")
                    seen_bullets.add(norm)
            sections[idx] = (heading, body)

        if update.warnings_and_quirks:
            idx = _get_or_create_section(
                sections, ("warnings & quirks",), "Warnings & Quirks"
            )
            heading, body = sections[idx]
            body = _strip_placeholder_lines(body, (_PLACEHOLDER_NONE,))
            for raw_warn in update.warnings_and_quirks:
                warn = raw_warn.strip()
                norm = _normalize_bullet(warn)
                if warn and norm and norm not in seen_bullets:
                    body.append(f"- {warn}")
                    seen_bullets.add(norm)
            sections[idx] = (heading, body)

        if update.next_immediate_step and update.next_immediate_step.strip():
            idx = _get_or_create_section(sections, ("next step",), "Next Step")
            heading, _ = sections[idx]
            sections[idx] = (heading, [f"- {update.next_immediate_step.strip()}"])

        if update.pin_snapshot and frame_b64:
            public_url = _save_snapshot_bytes_locked(project_id, frame_b64)
            safe_label = _sanitize_label(update.snapshot_label)
            _append_snapshot_to_sections(sections, safe_label, public_url)

        updated_md = _reassemble_markdown(preamble, sections)
        _atomic_write_text(path, updated_md, project_id)
        return updated_md
