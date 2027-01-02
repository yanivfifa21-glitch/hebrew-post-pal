"""Weekly publishing slots: by default 1 long video and 2 Shorts per channel per week."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from .config import StudioError

DAYS = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}


def _parse_slot(slot: dict) -> tuple[int, int, int]:
    day = str(slot.get("day", "")).lower()[:3]
    if day not in DAYS:
        raise StudioError(f"Bad schedule day '{slot.get('day')}'. Use mon/tue/wed/thu/fri/sat/sun")
    try:
        hh, mm = (int(x) for x in str(slot["time"]).split(":"))
    except (KeyError, ValueError):
        raise StudioError(f"Bad schedule time '{slot.get('time')}'. Use HH:MM, e.g. 17:00") from None
    if not (0 <= hh < 24 and 0 <= mm < 60):
        raise StudioError(f"Bad schedule time '{slot['time']}'")
    return DAYS[day], hh, mm


def iter_slots(channel: dict, kind: str, start: datetime, weeks: int = 12):
    """Yield the channel's slots for `kind` ('long'/'short') from `start` on, in UTC, in order."""
    slots = channel.get("schedule", {}).get(kind) or []
    if not slots:
        raise StudioError(f"Channel '{channel.get('name')}' has no '{kind}' slots in its schedule")
    tz = ZoneInfo(channel.get("timezone") or "UTC")
    parsed = sorted(_parse_slot(s) for s in slots)
    local_start = start.astimezone(tz)
    monday = (local_start - timedelta(days=local_start.weekday())).date()
    for week in range(weeks):
        for weekday, hh, mm in parsed:
            day = monday + timedelta(days=7 * week + weekday)
            local = datetime(day.year, day.month, day.day, hh, mm, tzinfo=tz)
            when = local.astimezone(timezone.utc)
            if when >= start:
                yield when


def next_free_slot(channel: dict, kind: str, taken: set[datetime], now: datetime | None = None) -> datetime:
    now = now or datetime.now(timezone.utc)
    earliest = now + timedelta(hours=float(channel.get("min_lead_hours", 2)))
    for when in iter_slots(channel, kind, earliest):
        if when not in taken:
            return when
    raise StudioError("No free slot in the next 12 weeks")


def to_rfc3339(when: datetime) -> str:
    return when.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def from_rfc3339(text: str) -> datetime:
    when = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if when.tzinfo is None:
        raise StudioError(f"Time '{text}' needs a time zone, e.g. 2026-12-18T22:00:00Z")
    return when.astimezone(timezone.utc)


def local_str(when: datetime, channel: dict) -> str:
    tz = ZoneInfo(channel.get("timezone") or "UTC")
    il = when.astimezone(ZoneInfo("Asia/Jerusalem"))
    return f"{when.astimezone(tz):%a %d %b %Y %H:%M} ({tz.key}) = {il:%H:%M} Israel"
