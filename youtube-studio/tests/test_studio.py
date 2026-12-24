import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from studio import cli, config, metadata, schedule
from studio.config import StudioError


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CHANNELS_DIR", tmp_path / "channels")
    monkeypatch.setattr(config, "SECRETS_DIR", tmp_path / "secrets")
    monkeypatch.setattr(config, "TOKENS_DIR", tmp_path / "secrets" / "tokens")
    config.create_channel("TEST")
    return tmp_path


def make_ready_project(kind="long", title="LOCK IN 1 Hour Mix"):
    folder = config.create_project("TEST", title, kind, "2026-12-14")
    (folder / "render" / "final.mp4").write_bytes(b"\x00" * 2048)
    (folder / "thumbnail.jpg").write_bytes(b"\xff\xd8\xff" + b"\x00" * 100)
    meta = config.load_metadata(folder)
    meta.update(description="Original gym mix.", tags=["phonk", "gym music"], status="ready")
    config.save_metadata(folder, meta)
    return folder


# ---------- schedule ----------

CHANNEL = {**config.DEFAULT_CHANNEL, "name": "T", "timezone": "America/New_York"}


def test_long_slot_is_thursday_5pm_new_york():
    now = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)  # Monday
    when = schedule.next_free_slot(CHANNEL, "long", set(), now)
    assert schedule.to_rfc3339(when) == "2026-12-10T22:00:00Z"  # Thu 17:00 EST


def test_two_shorts_a_week_in_order():
    now = datetime(2026, 12, 7, 12, 0, tzinfo=timezone.utc)
    taken = set()
    got = []
    for _ in range(3):
        when = schedule.next_free_slot(CHANNEL, "short", taken, now)
        taken.add(when)
        got.append(schedule.to_rfc3339(when))
    assert got == ["2026-12-08T17:00:00Z", "2026-12-12T17:00:00Z", "2026-12-15T17:00:00Z"]


def test_lead_time_skips_a_slot_too_close():
    now = datetime(2026, 12, 10, 21, 30, tzinfo=timezone.utc)  # 30 min before Thu slot
    when = schedule.next_free_slot(CHANNEL, "long", set(), now)
    assert schedule.to_rfc3339(when) == "2026-12-17T22:00:00Z"


def test_daylight_saving_is_handled():
    now = datetime(2027, 7, 5, 12, 0, tzinfo=timezone.utc)
    when = schedule.next_free_slot(CHANNEL, "long", set(), now)
    assert schedule.to_rfc3339(when) == "2027-07-08T21:00:00Z"  # Thu 17:00 EDT


def test_bad_schedule_day():
    bad = {**CHANNEL, "schedule": {"long": [{"day": "funday", "time": "10:00"}]}}
    with pytest.raises(StudioError):
        schedule.next_free_slot(bad, "long", set())


# ---------- metadata checks ----------


def test_ready_project_passes(home):
    folder = make_ready_project()
    errors, warnings = metadata.check(folder, config.load_metadata(folder), config.load_channel("TEST"))
    assert errors == [] and warnings == []


def test_long_title_and_missing_video_fail(home):
    folder = make_ready_project()
    (folder / "render" / "final.mp4").unlink()
    meta = config.load_metadata(folder)
    meta["title"] = "x" * 101
    errors, _ = metadata.check(folder, meta, config.load_channel("TEST"))
    assert any("Title" in e for e in errors)
    assert any("Video file not found" in e for e in errors)


def test_tags_are_merged_deduped_and_trimmed():
    tags = metadata.all_tags({"tags": ["Phonk", "gym"]}, {"default_tags": ["phonk", "SETFREQ"]})
    assert tags == ["Phonk", "gym", "SETFREQ"]
    many = [f"tag number {i}" for i in range(100)]
    assert metadata.tags_length(metadata.fit_tags(many)) <= 500


# ---------- full flow with a fake YouTube server ----------


def fake_youtube(responses):
    from googleapiclient.discovery import build
    from googleapiclient.http import HttpMockSequence

    http = HttpMockSequence(responses)
    return build("youtube", "v3", http=http, static_discovery=True), http


def test_upload_flow_schedules_and_sets_thumbnail(home, monkeypatch, capsys):
    from studio import youtube

    folder = make_ready_project()
    label = "TEST/" + folder.name
    assert cli.main(["approve", label]) == 0

    yt, http = fake_youtube(
        [
            ({"status": "200", "location": "https://upload.example/session"}, ""),
            ({"status": "200"}, json.dumps({"id": "abc123XYZ"})),
            ({"status": "200"}, "{}"),
        ]
    )
    monkeypatch.setattr(youtube, "service", lambda ch: yt)
    monkeypatch.setattr(
        schedule, "next_free_slot",
        lambda ch, kind, taken, now=None: datetime(2030, 1, 3, 22, 0, tzinfo=timezone.utc),
    )

    assert cli.main(["upload", label]) == 0
    meta = config.load_metadata(folder)
    assert meta["youtube_id"] == "abc123XYZ"
    assert meta["status"] == "scheduled"
    assert meta["publish_at"] == "2030-01-03T22:00:00Z"

    uri, method, body, headers = http.request_sequence[0]
    assert method == "POST" and "uploadType=resumable" in uri and "part=snippet%2Cstatus" in uri
    sent = json.loads(body)
    assert sent["status"] == {
        "privacyStatus": "private",
        "selfDeclaredMadeForKids": False,
        "containsSyntheticMedia": True,
        "publishAt": "2030-01-03T22:00:00Z",
    }
    assert sent["snippet"]["title"] == "LOCK IN 1 Hour Mix"
    assert sent["snippet"]["categoryId"] == "10"
    assert sent["snippet"]["tags"] == ["phonk", "gym music"]
    assert "thumbnails/set?videoId=abc123XYZ" in http.request_sequence[2][0]
    out = capsys.readouterr().out
    assert "https://youtu.be/abc123XYZ" in out and "thumbnail set" in out

    # a second upload of the same project is refused
    assert cli.main(["upload", label]) == 1


def test_thumbnail_failure_keeps_the_uploaded_video(home, monkeypatch, capsys):
    from studio import youtube

    folder = make_ready_project()
    label = "TEST/" + folder.name
    cli.main(["approve", label])
    yt, _ = fake_youtube(
        [
            ({"status": "200", "location": "https://upload.example/session"}, ""),
            ({"status": "200"}, json.dumps({"id": "vid1"})),
            ({"status": "403"}, json.dumps({"error": {"message": "verify", "errors": [{"reason": "forbidden"}]}})),
        ]
    )
    monkeypatch.setattr(youtube, "service", lambda ch: yt)
    assert cli.main(["upload", label, "--at", "2030-01-01T10:00:00Z"]) == 0
    assert config.load_metadata(folder)["youtube_id"] == "vid1"
    assert "thumbnail failed" in capsys.readouterr().out


def test_quota_error_is_explained(home, monkeypatch, capsys):
    from studio import youtube

    folder = make_ready_project()
    label = "TEST/" + folder.name
    cli.main(["approve", label])
    yt, _ = fake_youtube(
        [({"status": "403"}, json.dumps({"error": {"message": "q", "errors": [{"reason": "quotaExceeded"}]}}))]
    )
    monkeypatch.setattr(youtube, "service", lambda ch: yt)
    assert cli.main(["upload", label, "--at", "2030-01-01T10:00:00Z"]) == 1
    assert "quota" in capsys.readouterr().err
    assert config.load_metadata(folder)["youtube_id"] is None


def test_unapproved_project_is_not_uploaded(home):
    folder = make_ready_project()
    assert cli.main(["upload", "TEST/" + folder.name, "--dry-run"]) == 1


def test_scheduled_slots_are_not_reused(home, monkeypatch):
    a = make_ready_project(title="first")
    meta = config.load_metadata(a)
    meta.update(status="scheduled", publish_at="2030-01-03T22:00:00Z", youtube_id="x")
    config.save_metadata(a, meta)
    assert datetime(2030, 1, 3, 22, tzinfo=timezone.utc) in cli._taken_slots("TEST")
