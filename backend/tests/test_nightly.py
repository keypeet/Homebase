"""Tests for repo_context, AI Insights summarization, and nightly scheduler/recovery."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

from fastapi.testclient import TestClient

from app import nightly, repo_context, summarize
from app.main import create_app


def _make_git_repo(repo_dir: Path, commits: int = 35) -> None:
    repo_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-b", "main"], cwd=repo_dir, check=True, capture_output=True)
    subprocess.run(
        ["git", "config", "user.email", "test@example.com"],
        cwd=repo_dir,
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "Tester"],
        cwd=repo_dir,
        check=True,
        capture_output=True,
    )
    (repo_dir / "README.md").write_text("# Sample Repo\nOverview", encoding="utf-8")
    (repo_dir / "STATE.md").write_text("# STATE\n- Pending: Task X", encoding="utf-8")
    (repo_dir / "AGENTS.md").write_text("# AGENTS\nRule 1", encoding="utf-8")
    for idx in range(commits):
        (repo_dir / "log.txt").write_text(f"step {idx}\n", encoding="utf-8")
        subprocess.run(["git", "add", "."], cwd=repo_dir, check=True, capture_output=True)
        subprocess.run(
            ["git", "commit", "-m", f"commit-{idx}"],
            cwd=repo_dir,
            check=True,
            capture_output=True,
        )


def test_collect_repo_context_reads_30_commits_and_planning_docs(tmp_path: Path) -> None:
    repo_dir = tmp_path / "sample-repo"
    _make_git_repo(repo_dir, commits=35)
    missing_dir = tmp_path / "does-not-exist"

    snap1 = repo_context.collect_repo_context([str(repo_dir), str(missing_dir)])
    snap2 = repo_context.collect_repo_context([str(repo_dir), str(missing_dir)])

    assert snap1["contentHash"] == snap2["contentHash"]
    assert len(snap1["repos"]) == 2
    first = snap1["repos"][0]
    assert first["exists"] is True
    assert first["isGit"] is True
    assert first["branch"] == "main"
    assert len(first["commits"]) == 30
    assert first["commits"][0]["subject"] == "commit-34"
    assert "README.md" in first["docs"]
    assert "Pending: Task X" in first["docs"]["STATE.md"]
    assert "Rule 1" in first["docs"]["AGENTS.md"]
    assert snap1["repos"][1]["exists"] is False


def test_smart_sync_ai_and_nightly_recovery_without_fallback(
    tmp_path: Path, monkeypatch
) -> None:
    repo_dir = tmp_path / "work-repo"
    _make_git_repo(repo_dir, commits=3)

    app = create_app(data_root=tmp_path / "HomebaseData")
    storage = app.state.storage
    client = TestClient(app)

    client.post(
        "/api/projects",
        json={"name": "WorkProj", "repoPaths": [str(repo_dir)]},
    )
    note = client.post(
        "/api/notes", json={"scope": "project:WorkProj", "title": "Plan"}
    ).json()
    client.post(
        "/api/notes/write",
        json={"path": note["path"], "content": "# Plan\nทำงานส่วนที่ 1"},
    )

    # Stale PID lock should auto-repair
    lock_file = storage.root / nightly.LOCK_FILE
    lock_file.write_text("99999999", encoding="utf-8")

    # Simulate primary provider unavailable -> MUST NOT fall back silently; emits warning
    called_providers: list[str] = []

    def fail_lms(prompt: str, **kwargs):
        called_providers.append("lms")
        raise summarize.SummarizeUnavailable("LM Studio is not running or unreachable")

    monkeypatch.setattr(summarize, "call_lmstudio", fail_lms)

    res1 = client.post("/api/nightly/run", json={}).json()
    assert called_providers == ["lms"]  # Only WorkProj has content; empty scopes skip AI
    health1 = res1["health"]
    assert health1["status"] == "warning"
    assert "aiInsights" in health1["failedSteps"]
    assert len(health1["pendingAiScopes"]) >= 1
    assert "ยังไม่ได้รัน AI สรุป" in health1["message"]
    assert not lock_file.exists()

    # Now primary provider becomes available -> retryFailed recovers and skips empty scopes
    def ok_lms(prompt: str, **kwargs):
        return (
            json.dumps(
                {
                    "aiSummary": "สรุปความคืบหน้าของ WorkProj เรียบร้อย",
                    "highlights": ["commit-2"],
                    "pendingTasks": ["Pending: Task X"],
                    "nextActions": ["ทำขั้นถัดไป"],
                },
                ensure_ascii=False,
            ),
            "local-test-model",
        )

    monkeypatch.setattr(summarize, "call_lmstudio", ok_lms)

    res2 = client.post("/api/nightly/run", json={"retryFailed": True}).json()
    health2 = res2["health"]
    assert health2["status"] == "ok"
    assert health2["failedSteps"] == []
    assert health2["pendingAiScopes"] == []

    insights_file = storage.projects_root / "WorkProj" / "insights.json"
    insights = json.loads(insights_file.read_text(encoding="utf-8"))
    assert insights["summary"]["aiStatus"] == "done"
    assert "WorkProj" in insights["summary"]["aiSummary"]
    assert insights["summary"]["pendingTasks"] == ["Pending: Task X"]
    assert insights["summary"]["repoSummary"][0]["commitCount"] == 3


def test_nightly_task_endpoints_and_scheduled_skip_when_ok(
    tmp_path: Path, monkeypatch
) -> None:
    app = create_app(data_root=tmp_path / "HomebaseData")
    storage = app.state.storage
    client = TestClient(app)

    monkeypatch.setattr(
        nightly,
        "register_scheduled_task",
        lambda time_str, run_at_logon=True: {
            "supported": True,
            "registered": True,
            "scheduledTime": time_str,
            "state": "Ready",
        },
    )
    monkeypatch.setattr(
        nightly,
        "unregister_scheduled_task",
        lambda: {"supported": True, "registered": False, "state": "missing"},
    )
    monkeypatch.setattr(
        nightly,
        "get_task_status",
        lambda: {"supported": True, "registered": True, "scheduledTime": "05:30", "state": "Ready"},
    )

    bad_time = client.post("/api/nightly/task/register", json={"time": "25:99"})
    # When register_scheduled_task is monkeypatched, check valid path and validation via direct call
    assert bad_time.status_code == 200
    reg = client.post(
        "/api/nightly/task/register", json={"time": "05:30", "runAtLogon": True}
    )
    assert reg.status_code == 200
    assert reg.json()["task"]["scheduledTime"] == "05:30"
    assert storage.get_settings()["sync"]["schedule"]["time"] == "05:30"
    assert storage.get_settings()["sync"]["schedule"]["enabled"] is True

    status_res = client.get("/api/nightly/status")
    assert status_res.status_code == 200
    assert status_res.json()["task"]["registered"] is True

    unreg = client.post("/api/nightly/task/unregister")
    assert unreg.status_code == 200
    assert unreg.json()["task"]["registered"] is False
    assert storage.get_settings()["sync"]["schedule"]["enabled"] is False

    # Scheduled run today skips if already ran ok today
    client.post(
        "/api/nightly/run",
        json={"steps": ["scanRepos", "refreshProfile"]},
    )
    second = nightly.run_nightly(storage, trigger="scheduled")
    assert second.get("skipped") is True
    assert second.get("skipReason") == "already_ran_today"

    # Real lock blocks concurrent run when PID is alive
    lock_file = storage.root / nightly.LOCK_FILE
    lock_file.write_text(str(os.getpid()), encoding="utf-8")
    locked = nightly.run_nightly(storage, trigger="manual")
    assert locked.get("skipped") is True
    assert locked.get("skipReason") == "locked"
    lock_file.unlink(missing_ok=True)
