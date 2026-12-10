"""Phase 2.5a recording watcher tests: inbox ingest, dedup, broken queue, and user confirm."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

from fastapi.testclient import TestClient

from app import watcher
from app.main import create_app


def _make_recording(path: Path, data: bytes, age_sec: float) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    ts = time.time() - age_sec
    os.utime(path, (ts, ts))
    return path


def test_probe_video_flags_empty_files() -> None:
    # 0-byte file fails immediately without needing ffprobe
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        empty = Path(tmp) / "empty.mp4"
        empty.write_bytes(b"")
        ok, err = watcher._probe_video(empty)
        assert not ok
        assert "empty" in err.lower()


def test_watch_scan_ingests_dedups_quarantines_and_requires_user_confirm(
    tmp_path: Path, monkeypatch
) -> None:
    data_root = tmp_path / "PlainMarkData"
    media = tmp_path / "Videos" / "Meetings"
    media.mkdir(parents=True)

    client = TestClient(create_app(data_root=data_root))
    client.put("/api/settings", json={"meetingsWatch": {"watchPath": str(media)}})
    proj = client.post("/api/projects", json={"name": "Alpha"}).json()
    slug = proj["slug"]

    # Mock ffprobe check for synthetic bytes (0-byte still fails inside helper)
    monkeypatch.setattr(
        watcher,
        "_probe_video",
        lambda p: (False, "File is empty (0 bytes)") if p.stat().st_size == 0 else (True, ""),
    )

    in_progress = _make_recording(media / "active.mp4", b"recording-now", age_sec=0.5)
    finished = _make_recording(media / "2026-12-01-standup.mp4", b"valid-video-bytes", age_sec=60)
    corrupt = _make_recording(media / "broken-clip.mp4", b"", age_sec=60)

    res = client.post("/api/meetings/watch/scan")
    assert res.status_code == 200
    body = res.json()
    assert len(body["ingested"]) == 1
    assert len(body["broken"]) == 1
    assert body["skipped"] == 0
    assert in_progress.exists()  # still being written -> untouched
    assert not finished.exists()  # moved to inbox
    assert not corrupt.exists()  # moved to broken

    inbox_item = body["ingested"][0]
    mid = inbox_item["id"]
    assert inbox_item["scope"] == "general"
    assert inbox_item["bucket"] == "inbox"

    # source.json and ledger.json recorded
    inbox_dir = data_root / "general" / "meetings" / "inbox" / mid
    assert (inbox_dir / "source.json").is_file()
    ledger = json.loads(
        (data_root / "general" / "meetings" / "inbox" / "ledger.json").read_text(encoding="utf-8")
    )
    assert len(ledger) == 1

    # Duplicate content on a second scan is skipped via sha256 ledger
    dup = _make_recording(media / "copy-of-standup.mp4", b"valid-video-bytes", age_sec=60)
    second = client.post("/api/meetings/watch/scan").json()
    assert second["ingested"] == []
    assert second["skipped"] == 1
    assert dup.exists()

    # Listed under inboxItems/brokenItems (never auto-moved to project)
    listing = client.get("/api/meetings", params={"scope": "general"}).json()
    assert [m["id"] for m in listing["inboxItems"]] == [mid]
    assert len(listing["brokenItems"]) == 1
    assert client.get("/api/meetings", params={"scope": f"project:{slug}"}).json()["items"] == []

    # User explicitly confirms move into project
    confirm = client.post(f"/api/meetings/{mid}/confirm", json={"targetScope": f"project:{slug}"})
    assert confirm.status_code == 200
    payload = confirm.json()
    assert payload["confirmedBy"] == "user"
    moved = payload["meeting"]
    assert moved["scope"] == f"project:{slug}"
    assert "bucket" not in moved
    assert moved["confirmedBy"] == "user"
    assert Path(moved["videoPath"]).is_file()
    assert str((data_root / "projects" / slug / "meetings").resolve()) in moved["videoPath"]

    # Streaming from confirmed project path works via /api/media/file
    stream = client.get("/api/media/file", params={"path": moved["videoPath"]})
    assert stream.status_code == 200
    assert stream.content == b"valid-video-bytes"

    # No longer in inboxItems; re-confirming fails with 400
    after_listing = client.get("/api/meetings", params={"scope": "general"}).json()
    assert after_listing["inboxItems"] == []
    assert client.post(
        f"/api/meetings/{mid}/confirm", json={"targetScope": "general"}
    ).status_code == 400


def test_dismiss_inbox_meeting_restores_video_and_prevents_reingest(
    tmp_path: Path, monkeypatch
) -> None:
    data_root = tmp_path / "PlainMarkData"
    media = tmp_path / "Videos"
    media.mkdir(parents=True)

    client = TestClient(create_app(data_root=data_root))
    client.put("/api/settings", json={"meetingsWatch": {"watchPath": str(media)}})
    monkeypatch.setattr(
        watcher,
        "_probe_video",
        lambda p: (False, "File is empty (0 bytes)") if p.stat().st_size == 0 else (True, ""),
    )

    unrelated = _make_recording(media / "game-clip.mp4", b"non-meeting-clip", age_sec=60)
    _make_recording(media / "bad-clip.mp4", b"", age_sec=60)
    scan_res = client.post("/api/meetings/watch/scan").json()
    assert len(scan_res["ingested"]) == 1
    assert len(scan_res["broken"]) == 1
    assert not unrelated.exists()

    mid = scan_res["ingested"][0]["id"]
    bid = scan_res["broken"][0]["id"]

    dismiss = client.post(f"/api/meetings/{mid}/dismiss")
    assert dismiss.status_code == 200
    assert dismiss.json()["dismissed"] is True
    assert unrelated.is_file()
    assert unrelated.read_bytes() == b"non-meeting-clip"

    ledger = json.loads(
        (data_root / "general" / "meetings" / "inbox" / "ledger.json").read_text(encoding="utf-8")
    )
    assert any(
        entry.get("status") == "ignored" and entry.get("id") == mid
        for entry in ledger.values()
    )

    # Dismissing the broken item also clears it
    assert client.post(f"/api/meetings/{bid}/dismiss").status_code == 200

    listing = client.get("/api/meetings", params={"scope": "general"}).json()
    assert listing["inboxItems"] == []
    assert listing["brokenItems"] == []

    # Re-scanning skips the restored unrelated video and broken clip
    rescan = client.post("/api/meetings/watch/scan").json()
    assert rescan["ingested"] == []
    assert rescan["skipped"] >= 1
