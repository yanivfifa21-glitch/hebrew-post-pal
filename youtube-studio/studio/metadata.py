"""Checks a project against YouTube's limits before upload."""

from __future__ import annotations

from pathlib import Path

MAX_TITLE = 100
MAX_DESCRIPTION_BYTES = 5000
MAX_TAGS_CHARS = 500
MAX_THUMBNAIL_BYTES = 2 * 1024 * 1024
VIDEO_EXT = {".mp4", ".mov", ".mkv", ".webm", ".avi"}
THUMB_EXT = {".jpg", ".jpeg", ".png"}


def full_description(meta: dict, channel: dict) -> str:
    parts = [meta.get("description", "").strip(), channel.get("description_footer", "").strip()]
    return "\n\n".join(p for p in parts if p)


def all_tags(meta: dict, channel: dict) -> list[str]:
    seen, tags = set(), []
    for tag in list(meta.get("tags") or []) + list(channel.get("default_tags") or []):
        tag = str(tag).strip()
        if tag and tag.lower() not in seen:
            seen.add(tag.lower())
            tags.append(tag)
    return tags


def tags_length(tags: list[str]) -> int:
    # YouTube counts a tag with a space as if it were quoted (+2), plus a comma between tags.
    return sum(len(t) + (2 if " " in t else 0) for t in tags) + max(len(tags) - 1, 0)


def fit_tags(tags: list[str]) -> list[str]:
    kept: list[str] = []
    for tag in tags:
        if tags_length(kept + [tag]) <= MAX_TAGS_CHARS:
            kept.append(tag)
    return kept


def check(project: Path, meta: dict, channel: dict) -> tuple[list[str], list[str]]:
    """Return (errors, warnings). Errors block upload."""
    errors: list[str] = []
    warnings: list[str] = []

    title = (meta.get("title") or "").strip()
    if not title:
        errors.append("Title is empty")
    elif len(title) > MAX_TITLE:
        errors.append(f"Title is {len(title)} characters; YouTube allows {MAX_TITLE}")
    if "<" in title or ">" in title:
        errors.append("Title cannot contain < or >")

    desc = full_description(meta, channel)
    if len(desc.encode("utf-8")) > MAX_DESCRIPTION_BYTES:
        errors.append(f"Description is {len(desc.encode('utf-8'))} bytes; YouTube allows {MAX_DESCRIPTION_BYTES}")
    if "<" in desc or ">" in desc:
        errors.append("Description cannot contain < or >")
    if not desc:
        warnings.append("Description is empty")

    tags = all_tags(meta, channel)
    if tags_length(tags) > MAX_TAGS_CHARS:
        warnings.append(
            f"Tags are {tags_length(tags)} characters; only the first {len(fit_tags(tags))} of {len(tags)} will be sent"
        )

    if meta.get("type") not in ("long", "short"):
        errors.append("type must be 'long' or 'short'")

    video = project / (meta.get("video") or "")
    if not meta.get("video") or not video.is_file():
        errors.append(f"Video file not found: {video}")
    elif video.suffix.lower() not in VIDEO_EXT:
        errors.append(f"Video must be one of {sorted(VIDEO_EXT)}")

    thumb_name = meta.get("thumbnail")
    if thumb_name:
        thumb = project / thumb_name
        if not thumb.is_file():
            if meta.get("type") == "long":
                warnings.append(f"Thumbnail not found ({thumb}); YouTube will pick a frame")
        elif thumb.suffix.lower() not in THUMB_EXT:
            errors.append("Thumbnail must be JPG or PNG")
        elif thumb.stat().st_size > MAX_THUMBNAIL_BYTES:
            errors.append("Thumbnail is over 2 MB")

    return errors, warnings
