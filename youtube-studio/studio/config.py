"""Paths and JSON files for channels and projects.

Layout (relative to the studio home folder):

    secrets/client_secret.json        OAuth client from Google Cloud (never commit)
    secrets/tokens/<channel>.json     saved login per channel (never commit)
    channels/<channel>/channel.json   channel settings
    channels/<channel>/projects/<project>/metadata.json
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

HOME = Path(os.environ.get("STUDIO_HOME", Path(__file__).resolve().parent.parent))
CHANNELS_DIR = HOME / "channels"
SECRETS_DIR = HOME / "secrets"
TOKENS_DIR = SECRETS_DIR / "tokens"
CLIENT_SECRET = SECRETS_DIR / "client_secret.json"

PROJECT_SUBFOLDERS = ("audio", "clips", "images", "render")

# Project status path, in order. Phase 1 uses ready -> approved -> scheduled.
STATUSES = (
    "idea",
    "idea_approved",
    "audio",
    "video",
    "ready",
    "approved",
    "scheduled",
    "published",
)

DEFAULT_CHANNEL = {
    "name": "",
    "timezone": "America/New_York",
    "language": "en",
    "category_id": "10",
    "made_for_kids": False,
    "contains_synthetic_media": True,
    "default_tags": [],
    "description_footer": "",
    "min_lead_hours": 2,
    "schedule": {
        "long": [{"day": "thu", "time": "17:00"}],
        "short": [{"day": "tue", "time": "12:00"}, {"day": "sat", "time": "12:00"}],
    },
}

DEFAULT_METADATA = {
    "type": "long",
    "title": "",
    "description": "",
    "tags": [],
    "video": "render/final.mp4",
    "thumbnail": "thumbnail.jpg",
    "status": "ready",
    "publish_at": None,
    "youtube_id": None,
    "uploaded_at": None,
}


class StudioError(Exception):
    """An error with a message meant for the user."""


def read_json(path: Path) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, path)


def slugify(text: str) -> str:
    """Folder-safe name from the first part of a title ('LOCK IN | ...' -> 'lock-in')."""
    first = text.split("|")[0]
    slug = re.sub(r"[^a-z0-9]+", "-", first.lower()).strip("-")
    return slug[:40].strip("-") or "project"


def channel_dir(channel: str) -> Path:
    return CHANNELS_DIR / channel


def list_channels() -> list[str]:
    if not CHANNELS_DIR.exists():
        return []
    return sorted(p.name for p in CHANNELS_DIR.iterdir() if (p / "channel.json").exists())


def load_channel(channel: str) -> dict:
    path = channel_dir(channel) / "channel.json"
    if not path.exists():
        known = ", ".join(list_channels()) or "none yet"
        raise StudioError(f"Channel '{channel}' not found. Known channels: {known}")
    data = {**DEFAULT_CHANNEL, **read_json(path)}
    data["name"] = data.get("name") or channel
    return data


def create_channel(channel: str) -> Path:
    path = channel_dir(channel) / "channel.json"
    if path.exists():
        raise StudioError(f"Channel '{channel}' already exists: {path}")
    write_json(path, {**DEFAULT_CHANNEL, "name": channel})
    (channel_dir(channel) / "projects").mkdir(exist_ok=True)
    return path


def resolve_project(ref: str) -> Path:
    """Accept 'CHANNEL/PROJECT' or a path to a project folder."""
    candidates = [Path(ref), CHANNELS_DIR / ref]
    parts = Path(ref).parts
    if len(parts) == 2:
        candidates.append(CHANNELS_DIR / parts[0] / "projects" / parts[1])
    for c in candidates:
        if (c / "metadata.json").exists():
            return c.resolve()
    raise StudioError(f"Project '{ref}' not found. Use CHANNEL/PROJECT, e.g. SETFREQ/2026-12-14_lock-in")


def project_channel(project: Path) -> str:
    # channels/<channel>/projects/<project>
    return project.parent.parent.name


def list_projects(channel: str) -> list[Path]:
    root = channel_dir(channel) / "projects"
    if not root.exists():
        return []
    return sorted(p for p in root.iterdir() if (p / "metadata.json").exists())


def load_metadata(project: Path) -> dict:
    return {**DEFAULT_METADATA, **read_json(project / "metadata.json")}


def save_metadata(project: Path, meta: dict) -> None:
    write_json(project / "metadata.json", meta)


def create_project(channel: str, title: str, kind: str, date: str) -> Path:
    load_channel(channel)
    if kind not in ("long", "short"):
        raise StudioError("Type must be 'long' or 'short'")
    folder = channel_dir(channel) / "projects" / f"{date}_{slugify(title)}"
    if folder.exists():
        raise StudioError(f"Project already exists: {folder}")
    for sub in PROJECT_SUBFOLDERS:
        (folder / sub).mkdir(parents=True, exist_ok=True)
    meta = {**DEFAULT_METADATA, "type": kind, "title": title, "status": "video"}
    save_metadata(folder, meta)
    return folder
