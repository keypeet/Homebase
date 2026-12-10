"""Rule-based technical term replacement (B1) unit and meeting API tests."""

from __future__ import annotations

import time
from pathlib import Path

from fastapi.testclient import TestClient

from app import asr, ocr, terms
from app.main import create_app

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


def test_glossary_from_text_extracts_english_terms_and_ignores_single_letters() -> None:
    found = terms.glossary_from_text("ใช้ Claude Code อ่าน JSON และ OpenThai2.1 (v1), a b")
    assert found == {"claude", "code", "json", "openthai2.1", "v1"}


def test_fix_line_respects_glossary_aliases_and_thai_context_rules() -> None:
    # Not in glossary -> untouched
    text, edits = terms.fix_line("เปิดเจสันดูเมอลินและมือลิน", {"claude"})
    assert text == "เปิดเจสันดูเมอลินและมือลิน"
    assert edits == []

    # Always aliases including มือลิน / เมือลิน -> Merlin
    text, edits = terms.fix_line(
        "เปิดเจสันดูมือลินและเมือลินบนแดชบอร์ด", {"json", "merlin", "dashboard"}
    )
    assert text == "เปิด JSON ดู Merlin และ Merlin บน dashboard"
    assert len(edits) == 4

    # Context rules: technical sense replaced, ordinary Thai sense preserved
    glossary = {"prompt", "claude", "ai"}
    tech, tech_edits = terms.fix_line("แก้พร้อมของตัวคลอดให้ใช้ตัวอายมันช่วย", glossary)
    assert tech == "แก้ prompt ของตัว Claude ให้ใช้ตัว AI มันช่วย"
    assert len(tech_edits) == 3

    thai, thai_edits = terms.fix_line("เตรียมพร้อมกันแล้วหลังคลอดลูกที่น่าอายมาก", glossary)
    assert thai == "เตรียมพร้อมกันแล้วหลังคลอดลูกที่น่าอายมาก"
    assert thai_edits == []

    # "แก้พร้อมกับ" is ordinary Thai ("fix together with"), must not become "แก้ prompt กับ"
    with_thai, with_edits = terms.fix_line("ก็คือแก้พร้อมกับ Code Book", glossary)
    assert with_thai == "ก็คือแก้พร้อมกับ Code Book"
    assert with_edits == []


def test_fix_segments_preserves_original_asr_text_across_repeated_runs() -> None:
    segments = [
        {"id": "asr-1", "text": "เปิดเจสันก่อน"},
        {"id": "asr-2", "text": "ไม่มีศัพท์"},
    ]
    first, count1 = terms.fix_segments(segments, ["json"])
    assert count1 == 1
    assert first[0]["text"] == "เปิด JSON ก่อน"
    assert first[0]["asrText"] == "เปิดเจสันก่อน"
    assert "asrText" not in first[1]

    # Second run adding merlin on an already edited segment keeps the very first asrText
    first[0]["text"] = f"{first[0]['text']} แล้วเรียกมือลิน"
    second, count2 = terms.fix_segments(first, ["json", "merlin"])
    assert count2 == 1
    assert second[0]["text"] == "เปิด JSON ก่อน แล้วเรียก Merlin"
    assert second[0]["asrText"] == "เปิดเจสันก่อน"


def _wait_asr(client: TestClient, mid: str) -> dict:
    for _ in range(100):
        state = client.get(f"/api/meetings/{mid}/asr").json()
        if state["status"] != "running":
            return state
        time.sleep(0.02)
    raise AssertionError("transcription did not finish")


def test_asr_applies_b1_from_ocr_and_project_glossary_and_rerun_endpoint(
    tmp_path: Path, monkeypatch
) -> None:
    client = TestClient(create_app(data_root=tmp_path / "PlainMarkData"))
    media = tmp_path / "Videos"
    media.mkdir()
    client.put("/api/settings", json={"meetingsWatch": {"watchPath": str(media)}})
    proj = client.post("/api/projects", json={"name": "Alpha", "glossary": ["Merlin"]}).json()
    slug = proj["slug"]

    video = media / "demo.mp4"
    video.write_bytes(b"x")
    mid = client.post(
        "/api/meetings",
        json={"title": "Sync", "scope": f"project:{slug}"},
    ).json()["id"]
    assert client.patch(f"/api/meetings/{mid}", json={"videoPath": str(video)}).status_code == 200

    monkeypatch.setattr(ocr, "read_png", lambda _b: "Architecture JSON overview")
    client.post(
        f"/api/meetings/{mid}/captures",
        files={"file": ("s.png", PNG_BYTES, "image/png")},
        data={"timeSec": "10", "kind": "ocr"},
    )

    monkeypatch.setattr(
        asr,
        "transcribe_video",
        lambda _v, _t, _cb=None: {
            "status": "done",
            "device": "GPU",
            "durationSec": 8.0,
            "elapsedSec": 0.5,
            "segments": [
                {
                    "id": "asr-1",
                    "start": 0.0,
                    "end": 3.0,
                    "timestamp": "00:00",
                    "text": "เปิดเจสันของมือลินแล้วแก้พร้อมบนแดชบอร์ด",
                }
            ],
        },
    )

    start = client.post(f"/api/meetings/{mid}/transcribe")
    assert start.status_code == 200
    asr_state = _wait_asr(client, mid)
    assert asr_state["status"] == "done"
    assert asr_state["termFixes"] == 2

    meeting = client.get(f"/api/meetings/{mid}").json()
    seg = meeting["segments"][0]
    # JSON (from OCR) and Merlin (from project glossary) fixed; prompt/dashboard not in glossary yet
    assert seg["text"] == "เปิด JSON ของ Merlin แล้วแก้พร้อมบนแดชบอร์ด"
    assert seg["asrText"] == "เปิดเจสันของมือลินแล้วแก้พร้อมบนแดชบอร์ด"

    # Add prompt & dashboard to project glossary and re-run B1 via /fix-terms
    client.patch(f"/api/projects/{slug}", json={"glossary": ["Merlin", "prompt", "dashboard"]})
    rerun = client.post(f"/api/meetings/{mid}/fix-terms")
    assert rerun.status_code == 200
    payload = rerun.json()
    assert payload["edits"] == 2
    expected_text = "เปิด JSON ของ Merlin แล้วแก้ prompt บน dashboard"
    assert payload["meeting"]["segments"][0]["text"] == expected_text
    assert payload["meeting"]["segments"][0]["asrText"] == "เปิดเจสันของมือลินแล้วแก้พร้อมบนแดชบอร์ด"
    assert client.get(f"/api/meetings/{mid}/asr").json()["termFixes"] == 4

    history = client.get(f"/api/meetings/{mid}/history").json()["snapshots"]
    assert any("terms" in snap["name"] for snap in history)
