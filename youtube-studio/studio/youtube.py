"""YouTube login (one per channel) and uploads through the YouTube Data API v3."""

from __future__ import annotations

import random
import time
from pathlib import Path

from .config import CLIENT_SECRET, TOKENS_DIR, StudioError

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
]
RETRY_STATUS = {500, 502, 503, 504}
MAX_RETRIES = 8


def _token_path(channel: str) -> Path:
    return TOKENS_DIR / f"{channel}.json"


def login(channel: str):
    """Open the browser so the user signs in and picks the YouTube channel. Saves the token."""
    from google_auth_oauthlib.flow import InstalledAppFlow

    if not CLIENT_SECRET.exists():
        raise StudioError(
            f"Missing {CLIENT_SECRET}. Download the OAuth client (Desktop app) from Google Cloud "
            "and save it there as client_secret.json - see README step 1."
        )
    flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT_SECRET), SCOPES)
    creds = flow.run_local_server(port=0, prompt="consent", open_browser=True)
    TOKENS_DIR.mkdir(parents=True, exist_ok=True)
    _token_path(channel).write_text(creds.to_json(), encoding="utf-8")
    return creds


def credentials(channel: str):
    from google.auth.exceptions import RefreshError
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials

    path = _token_path(channel)
    if not path.exists():
        raise StudioError(f"Channel '{channel}' is not connected. Run: studio auth {channel}")
    creds = Credentials.from_authorized_user_file(str(path), SCOPES)
    if not creds.valid:
        try:
            creds.refresh(Request())
        except RefreshError:
            raise StudioError(
                f"The login for '{channel}' expired. Run: studio auth {channel}\n"
                "If this happens every 7 days, set the Google Cloud app to 'In production' (README step 1)."
            ) from None
        path.write_text(creds.to_json(), encoding="utf-8")
    return creds


def service(channel: str):
    from googleapiclient.discovery import build

    return build("youtube", "v3", credentials=credentials(channel), cache_discovery=False)


def my_channel(yt) -> dict:
    resp = yt.channels().list(part="snippet", mine=True).execute()
    items = resp.get("items") or []
    if not items:
        raise StudioError("This Google account has no YouTube channel")
    return {"id": items[0]["id"], "title": items[0]["snippet"]["title"]}


def build_body(meta: dict, channel: dict, title: str, description: str, tags: list[str], publish_at: str | None) -> dict:
    status = {
        "privacyStatus": "private",
        "selfDeclaredMadeForKids": bool(channel.get("made_for_kids", False)),
        "containsSyntheticMedia": bool(channel.get("contains_synthetic_media", True)),
    }
    if publish_at:
        status["publishAt"] = publish_at
    snippet = {
        "title": title,
        "description": description,
        "tags": tags,
        "categoryId": str(channel.get("category_id", "10")),
    }
    lang = channel.get("language")
    if lang:
        snippet["defaultLanguage"] = lang
        snippet["defaultAudioLanguage"] = lang
    return {"snippet": snippet, "status": status}


def _with_retries(step, what: str):
    from googleapiclient.errors import HttpError

    for attempt in range(MAX_RETRIES + 1):
        try:
            return step()
        except HttpError as e:
            if e.resp.status not in RETRY_STATUS or attempt == MAX_RETRIES:
                raise StudioError(f"YouTube refused the {what}: {_reason(e)}") from None
        except (ConnectionError, TimeoutError, OSError) as e:
            if attempt == MAX_RETRIES:
                raise StudioError(f"Network error during {what}: {e}") from None
        wait = min(2**attempt, 64) + random.random()
        print(f"  temporary error, retrying in {wait:.0f}s...")
        time.sleep(wait)


def _reason(e) -> str:
    try:
        import json

        err = json.loads(e.content.decode("utf-8"))["error"]
        reasons = ", ".join(x.get("reason", "") for x in err.get("errors", []))
        msg = err.get("message", "")
        if "quotaExceeded" in reasons:
            return "daily API quota used up (about 6 uploads a day). Try again tomorrow."
        if "uploadLimitExceeded" in reasons:
            return "this channel hit YouTube's upload limit for today. Try again tomorrow."
        return f"{msg} ({reasons})" if reasons else msg
    except Exception:
        return str(e)


def upload_video(yt, video: Path, body: dict) -> str:
    from googleapiclient.http import MediaFileUpload

    media = MediaFileUpload(str(video), chunksize=16 * 1024 * 1024, resumable=True)
    request = yt.videos().insert(part="snippet,status", body=body, media_body=media)
    response = None
    last = -1
    while response is None:
        status, response = _with_retries(request.next_chunk, "video upload")
        if status:
            pct = int(status.progress() * 100)
            if pct != last:
                print(f"  uploading... {pct}%", end="\r", flush=True)
                last = pct
    print("  uploading... 100%")
    if "id" not in response:
        raise StudioError(f"Upload finished without a video id: {response}")
    return response["id"]


def set_thumbnail(yt, video_id: str, thumb: Path) -> None:
    from googleapiclient.http import MediaFileUpload

    mime = "image/png" if thumb.suffix.lower() == ".png" else "image/jpeg"
    media = MediaFileUpload(str(thumb), mimetype=mime)
    _with_retries(lambda: yt.thumbnails().set(videoId=video_id, media_body=media).execute(), "thumbnail")
