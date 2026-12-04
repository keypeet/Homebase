"""Phase 4 Living Personal Profile & Interests Timeline tests."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from fastapi.testclient import TestClient

from app import profile
from app.main import create_app
from app.storage import WorkspaceStorage


def _seed_workspace(tmp_path: Path) -> WorkspaceStorage:
    storage = WorkspaceStorage(tmp_path)
    storage.create_project("PlainMark", repo_path="C:/dev/personal/PlainMark")
    storage.create_project("SecretProj", hidden=True)

    # Scratch note (must be excluded)
    storage.create_scratch(title="Draft Prompt", content="SCRATCH_SECRET_TOKEN")

    # Hidden project note & knowledge (must be excluded)
    hidden_note = storage.create_note("SecretProj", "Hidden Note")
    storage.write_note(hidden_note["path"], "HIDDEN_PROJECT_CONTENT", must_exist=True)
    storage.create_knowledge(
        {
            "scope": "project:SecretProj",
            "title": "Hidden Knowledge",
            "date": "2026-12-02",
            "tags": ["HiddenTag"],
        }
    )

    # General note & knowledge
    gen_note = storage.create_note(None, "AI Ideas", scope="general")
    storage.write_note(gen_note["path"], "General note body", must_exist=True)
    storage.create_knowledge(
        {
            "scope": "general",
            "title": "Rust Wasm Intro",
            "date": "2026-12-01",
            "tags": ["Rust", "WebAssembly"],
        }
    )
    storage.create_knowledge(
        {
            "scope": "general",
            "title": "Rust Async Deep Dive",
            "date": "2026-12-03",
            "tags": ["Rust"],
        }
    )

    # Visible project note, knowledge, and meeting (with raw transcript)
    proj_note = storage.create_note("PlainMark", "Phase 4 Spec")
    storage.write_note(proj_note["path"], "Architecture details", must_exist=True)
    storage.create_knowledge(
        {
            "scope": "project:PlainMark",
            "title": "OpenVINO Arc Guide",
            "date": "2026-12-02",
            "tags": ["OpenVINO"],
        }
    )
    mtg = storage.create_meeting(
        {
            "scope": "project:PlainMark",
            "title": "Sprint Sync",
            "date": "2026-12-04",
            "startTime": "10:00",
            "endTime": "10:30",
            "summary": "Reviewed Phase 4 milestones",
            "actionItems": [{"id": "a1", "text": "Ship timeline UI", "done": False}],
        }
    )
    storage.update_meeting_transcript(
        mtg["id"],
        [{"start": 0.0, "end": 5.0, "text": "RAW_TRANSCRIPT_SECRET_DO_NOT_LEAK"}],
    )
    return storage


def test_refresh_living_profile_and_exclusions(tmp_path: Path) -> None:
    storage = _seed_workspace(tmp_path)
    res = profile.refresh_living_profile(storage, now=datetime(2026, 12, 4, 23, 0))

    assert res["latestMonth"] == "2026-12"
    assert res["latestYear"] == "2026"

    monthly_file = tmp_path / "profile" / "interests" / "2026-12.json"
    yearly_file = tmp_path / "profile" / "interests" / "2026-yearly.json"
    active_md = tmp_path / "profile" / "active-projects-context.md"
    growth_md = tmp_path / "profile" / "learning-and-growth.md"

    assert monthly_file.is_file()
    assert yearly_file.is_file()
    assert active_md.is_file()
    assert growth_md.is_file()

    monthly = json.loads(monthly_file.read_text(encoding="utf-8"))
    assert monthly["counts"]["notes"] == 2  # general + PlainMark (no scratch, no hidden)
    assert monthly["counts"]["meetings"] == 1
    assert monthly["counts"]["knowledge"] == 3  # 2 general + 1 PlainMark (no hidden)

    topics_by_name = {t["topic"]: t for t in monthly["topics"]}
    assert topics_by_name["Rust"]["kind"] == "general_emerging"
    assert topics_by_name["Rust"]["generalCount"] == 2
    assert topics_by_name["OpenVINO"]["kind"] == "project_active"
    assert topics_by_name["OpenVINO"]["projects"] == ["PlainMark"]
    assert "HiddenTag" not in topics_by_name

    yearly = json.loads(yearly_file.read_text(encoding="utf-8"))
    assert len(yearly["months"]) == 12
    assert yearly["months"][11]["month"] == "2026-12"
    assert yearly["months"][11]["knowledge"] == 3
    assert yearly["totals"]["notes"] == 2

    active_text = active_md.read_text(encoding="utf-8")
    growth_text = growth_md.read_text(encoding="utf-8")
    for text in (active_text, growth_text):
        assert "SecretProj" not in text
        assert "SCRATCH_SECRET_TOKEN" not in text
        assert "RAW_TRANSCRIPT_SECRET_DO_NOT_LEAK" not in text
    assert "Reviewed Phase 4 milestones" in active_text
    assert "Rust (2)" in growth_text


def test_profile_api_endpoints(tmp_path: Path) -> None:
    _seed_workspace(tmp_path)
    app = create_app(data_root=tmp_path)
    client = TestClient(app)

    r_monthly = client.get("/api/profile/interests", params={"mode": "monthly"})
    assert r_monthly.status_code == 200
    m_data = r_monthly.json()
    assert m_data["mode"] == "monthly"
    assert len(m_data["months"]) >= 1

    r_yearly = client.get("/api/profile/interests", params={"mode": "yearly", "year": "2026"})
    assert r_yearly.status_code == 200
    y_data = r_yearly.json()
    assert y_data["mode"] == "yearly"
    assert y_data["year"] == "2026"
    assert len(y_data["yearly"]["months"]) == 12

    r_prof = client.get("/api/profile")
    assert r_prof.status_code == 200
    p_data = r_prof.json()
    assert "Active Projects Context" in p_data["activeProjectsContext"]["content"]
    assert "Learning & Growth" in p_data["learningAndGrowth"]["content"]

    r_ref = client.post("/api/profile/refresh")
    assert r_ref.status_code == 200
    assert r_ref.json()["monthsWritten"] >= 1
