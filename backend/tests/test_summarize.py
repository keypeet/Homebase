"""Meeting summarizer unit and API tests (privacy gate, PII redaction, provenance)."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app import summarize
from app.main import create_app


def test_parse_summary_json_handles_fenced_json_and_plain_fallback() -> None:
    raw = (
        '```json\n{"summary": "- สรุปข้อ 1", '
        '"actionItems": [{"text": "ส่งรายงาน", "assignee": "พีท"}]}\n```'
    )
    summary, items = summarize.parse_summary_json(raw)
    assert summary == "- สรุปข้อ 1"
    assert items == [{"id": "act-1", "text": "ส่งรายงาน", "done": False, "assignee": "พีท"}]

    plain_summary, plain_items = summarize.parse_summary_json("สรุปแบบข้อความธรรมดา")
    assert plain_summary == "สรุปแบบข้อความธรรมดา"
    assert plain_items == []


def test_build_prompt_redacts_emails_and_names_when_requested() -> None:
    meta = {
        "title": "Weekly Sync",
        "date": "2026-12-01",
        "startTime": "10:00",
        "keyframes": [{"timestamp": "01:00", "ocrText": "ติดต่อ alice@example.com"}],
    }
    segments = [
        {"timestamp": "00:10", "speakerName": "สมชาย", "text": "สมชาย ส่งเมลให้ bob@test.org แล้ว"}
    ]
    redacted = summarize.build_prompt(meta, segments, redact_names=["สมชาย"])
    assert "alice@example.com" not in redacted
    assert "bob@test.org" not in redacted
    assert "สมชาย" not in redacted
    assert "[REDACTED_EMAIL]" in redacted
    assert "[REDACTED_NAME]" in redacted


def test_summarize_api_enforces_privacy_gate_and_saves_provenance(
    tmp_path: Path, monkeypatch
) -> None:
    client = TestClient(create_app(data_root=tmp_path / "PlainMarkData"))
    meeting = client.post(
        "/api/meetings",
        json={
            "title": "Budget Review",
            "scope": "general",
            "participants": [{"name": "พีท", "email": "peet@example.com"}],
        },
    ).json()
    mid = meeting["id"]

    # No transcript or OCR yet -> 400
    assert client.post(f"/api/meetings/{mid}/summarize", json={}).status_code == 400

    client.put(
        f"/api/meetings/{mid}/transcript",
        json={"segments": [{"timestamp": "00:05", "speakerName": "พีท", "text": "อนุมัติงบ Q1"}]},
    )

    # Default visibility is local_only -> cloud provider is blocked (403)
    blocked = client.post(f"/api/meetings/{mid}/summarize", json={"provider": "claude"})
    assert blocked.status_code == 403

    # Local LM Studio works on local_only
    monkeypatch.setattr(
        summarize,
        "call_lmstudio",
        lambda _p, model=None: (
            '{"summary": "- อนุมัติงบ Q1", "actionItems": [{"text": "เปิด PO", "assignee": "พีท"}]}',
            "qwen3-8b",
        ),
    )
    local_res = client.post(f"/api/meetings/{mid}/summarize", json={})
    assert local_res.status_code == 200
    data = local_res.json()
    assert data["summary"] == "- อนุมัติงบ Q1"
    assert data["actionItems"][0]["text"] == "เปิด PO"
    assert data["provenance"]["provider"] == "lms"
    assert data["provenance"]["model"] == "qwen3-8b"
    assert data["provenance"]["prompt_version"] == summarize.PROMPT_VERSION

    # Switch to shareable -> cloud CLI works with PII redacted
    client.patch(f"/api/meetings/{mid}", json={"visibility": "shareable"})
    seen_prompts: list[str] = []

    def fake_cli(provider: str, prompt: str, model=None):
        seen_prompts.append(prompt)
        return ('{"summary": "- แชร์สรุป", "actionItems": []}', f"{provider}-sonnet")

    monkeypatch.setattr(summarize, "call_cli", fake_cli)
    cloud_res = client.post(f"/api/meetings/{mid}/summarize", json={"provider": "claude"})
    assert cloud_res.status_code == 200
    assert "พีท" not in seen_prompts[0]
    assert cloud_res.json()["provenance"]["provider"] == "claude"
