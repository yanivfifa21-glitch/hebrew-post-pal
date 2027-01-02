"""Command line: studio <command> ...  (run `studio help`)."""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import config, metadata, schedule
from .config import StudioError


def _taken_slots(channel: str) -> set[datetime]:
    taken = set()
    for p in config.list_projects(channel):
        meta = config.load_metadata(p)
        if meta.get("publish_at") and meta.get("status") in ("scheduled", "published"):
            taken.add(schedule.from_rfc3339(meta["publish_at"]))
    return taken


def _project_label(project: Path) -> str:
    return f"{config.project_channel(project)}/{project.name}"


# ---------- commands ----------


def cmd_new_channel(a):
    path = config.create_channel(a.name)
    print(f"Created channel '{a.name}': {path}")
    print("Edit it to set the time zone, tags, description footer and weekly schedule, then run:")
    print(f"  studio auth {a.name}")


def cmd_auth(a):
    from . import youtube

    config.load_channel(a.channel)
    print("A browser window opens. Sign in and choose the YouTube channel for", a.channel)
    youtube.login(a.channel)
    yt = youtube.service(a.channel)
    info = youtube.my_channel(yt)
    print(f"Connected '{a.channel}' to YouTube channel: {info['title']} ({info['id']})")
    print("If that is the wrong channel, run the command again and choose the right one.")


def cmd_whoami(a):
    from . import youtube

    for ch in [a.channel] if a.channel else config.list_channels():
        try:
            info = youtube.my_channel(youtube.service(ch))
            print(f"{ch}: {info['title']} ({info['id']})")
        except StudioError as e:
            print(f"{ch}: {e}")


def cmd_new_project(a):
    date = a.date or datetime.now().strftime("%Y-%m-%d")
    folder = config.create_project(a.channel, a.title, a.type, date)
    print(f"Created {_project_label(folder)}")
    print(f"  put the finished video at: {folder / 'render' / 'final.mp4'}")
    if a.type == "long":
        print(f"  put the thumbnail at:      {folder / 'thumbnail.jpg'}")
    print(f"  fill in description and tags: {folder / 'metadata.json'}")
    print(f"  then: studio check {_project_label(folder)}")


def _check(project: Path, quiet=False) -> bool:
    meta = config.load_metadata(project)
    channel = config.load_channel(config.project_channel(project))
    errors, warnings = metadata.check(project, meta, channel)
    if not quiet or errors or warnings:
        print(f"{_project_label(project)}:")
    for w in warnings:
        print(f"  warning: {w}")
    for e in errors:
        print(f"  ERROR: {e}")
    if not errors and not quiet:
        print("  OK, ready to approve")
    return not errors


def cmd_check(a):
    ok = _check(config.resolve_project(a.project))
    if not ok:
        sys.exit(1)


def cmd_approve(a):
    project = config.resolve_project(a.project)
    if not _check(project, quiet=True):
        raise StudioError("Fix the errors above before approving")
    meta = config.load_metadata(project)
    if meta["status"] in ("scheduled", "published"):
        raise StudioError(f"Already {meta['status']}")
    meta["status"] = "approved"
    config.save_metadata(project, meta)
    print(f"Approved {_project_label(project)}. Upload with: studio upload {_project_label(project)}")


def cmd_plan(a):
    channel = config.load_channel(a.channel)
    taken = _taken_slots(a.channel)
    for kind in ("long", "short"):
        print(f"Next free {kind} slots:")
        n, booked = 0, set(taken)
        while n < a.count:
            when = schedule.next_free_slot(channel, kind, booked)
            print("  " + schedule.local_str(when, channel))
            booked.add(when)
            n += 1


def cmd_queue(a):
    channels = [a.channel] if a.channel else config.list_channels()
    for ch in channels:
        channel = config.load_channel(ch)
        print(f"== {ch} ==")
        projects = config.list_projects(ch)
        if not projects:
            print("  (no projects)")
        for p in projects:
            m = config.load_metadata(p)
            when = ""
            if m.get("publish_at"):
                when = " -> " + schedule.local_str(schedule.from_rfc3339(m["publish_at"]), channel)
            yt = f" https://youtu.be/{m['youtube_id']}" if m.get("youtube_id") else ""
            print(f"  [{m['status']:<9}] {m['type']:<5} {p.name}{when}{yt}")


def _upload_one(project: Path, at: str | None, dry_run: bool, now_flag: bool) -> None:
    ch_name = config.project_channel(project)
    channel = config.load_channel(ch_name)
    meta = config.load_metadata(project)
    label = _project_label(project)

    if meta.get("youtube_id"):
        raise StudioError(f"{label} is already on YouTube: https://youtu.be/{meta['youtube_id']}")
    if meta["status"] != "approved":
        raise StudioError(f"{label} is '{meta['status']}', not approved. Run: studio approve {label}")
    if not _check(project, quiet=True):
        raise StudioError("Fix the errors above first")

    if now_flag:
        publish_at = None
    elif at:
        when = schedule.from_rfc3339(at)
        if when <= datetime.now(timezone.utc):
            raise StudioError("--at must be in the future")
        publish_at = schedule.to_rfc3339(when)
    elif meta.get("publish_at"):
        publish_at = meta["publish_at"]
    else:
        publish_at = schedule.to_rfc3339(schedule.next_free_slot(channel, meta["type"], _taken_slots(ch_name)))

    tags = metadata.fit_tags(metadata.all_tags(meta, channel))
    description = metadata.full_description(meta, channel)
    from . import youtube

    body = youtube.build_body(meta, channel, meta["title"].strip(), description, tags, publish_at)
    video = project / meta["video"]
    thumb = project / meta["thumbnail"] if meta.get("thumbnail") else None

    when_txt = schedule.local_str(schedule.from_rfc3339(publish_at), channel) if publish_at else "stays private (no schedule)"
    print(f"{label}")
    print(f"  title:   {body['snippet']['title']}")
    print(f"  tags:    {len(tags)}")
    print(f"  publish: {when_txt}")
    print(f"  file:    {video.name} ({video.stat().st_size / 1e6:.0f} MB)")
    if dry_run:
        print("  dry run - nothing uploaded")
        return

    yt = youtube.service(ch_name)
    video_id = youtube.upload_video(yt, video, body)
    meta.update(
        youtube_id=video_id,
        publish_at=publish_at,
        status="scheduled" if publish_at else "approved",
        uploaded_at=schedule.to_rfc3339(datetime.now(timezone.utc)),
    )
    config.save_metadata(project, meta)
    print(f"  uploaded: https://youtu.be/{video_id}")

    if thumb and thumb.is_file():
        try:
            youtube.set_thumbnail(yt, video_id, thumb)
            print("  thumbnail set")
        except StudioError as e:
            print(f"  warning: video is up but the thumbnail failed: {e}")
            print("  (custom thumbnails need a phone-verified channel: youtube.com/verify)")


def cmd_upload(a):
    _upload_one(config.resolve_project(a.project), a.at, a.dry_run, a.now)


def cmd_upload_ready(a):
    channels = [a.channel] if a.channel else config.list_channels()
    done = 0
    for ch in channels:
        for p in config.list_projects(ch):
            m = config.load_metadata(p)
            if m["status"] == "approved" and not m.get("youtube_id"):
                try:
                    _upload_one(p, None, a.dry_run, False)
                    done += 1
                except StudioError as e:
                    print(f"  skipped: {e}")
    print(f"{done} project(s) {'checked' if a.dry_run else 'uploaded'}")


# ---------- parser ----------


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="studio", description="YouTube channel studio - phase 1: upload and schedule")
    sub = p.add_subparsers(dest="cmd", required=True, metavar="command")

    s = sub.add_parser("new-channel", help="create a channel folder with default settings")
    s.add_argument("name")
    s.set_defaults(func=cmd_new_channel)

    s = sub.add_parser("auth", help="sign in to YouTube for a channel (opens the browser)")
    s.add_argument("channel")
    s.set_defaults(func=cmd_auth)

    s = sub.add_parser("whoami", help="show which YouTube channel each channel is connected to")
    s.add_argument("channel", nargs="?")
    s.set_defaults(func=cmd_whoami)

    s = sub.add_parser("new-project", help="create a project folder for one video")
    s.add_argument("channel")
    s.add_argument("title")
    s.add_argument("--type", choices=["long", "short"], default="long")
    s.add_argument("--date", help="folder date, default today (YYYY-MM-DD)")
    s.set_defaults(func=cmd_new_project)

    s = sub.add_parser("check", help="check a project against YouTube's limits")
    s.add_argument("project", help="CHANNEL/PROJECT")
    s.set_defaults(func=cmd_check)

    s = sub.add_parser("approve", help="approve a checked project for upload")
    s.add_argument("project")
    s.set_defaults(func=cmd_approve)

    s = sub.add_parser("plan", help="show the next free publishing slots")
    s.add_argument("channel")
    s.add_argument("--count", type=int, default=3)
    s.set_defaults(func=cmd_plan)

    s = sub.add_parser("queue", help="list projects and their status")
    s.add_argument("channel", nargs="?")
    s.set_defaults(func=cmd_queue)

    s = sub.add_parser("upload", help="upload one approved project and schedule it")
    s.add_argument("project")
    s.add_argument("--at", help="publish time, e.g. 2026-12-18T22:00:00Z (default: next free slot)")
    s.add_argument("--now", action="store_true", help="upload without a schedule (stays private)")
    s.add_argument("--dry-run", action="store_true", help="show what would be sent, upload nothing")
    s.set_defaults(func=cmd_upload)

    s = sub.add_parser("upload-ready", help="upload every approved project")
    s.add_argument("channel", nargs="?")
    s.add_argument("--dry-run", action="store_true")
    s.set_defaults(func=cmd_upload_ready)
    return p


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:
            pass
    args = build_parser().parse_args(argv)
    try:
        args.func(args)
    except StudioError as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nStopped.", file=sys.stderr)
        return 130
    return 0
