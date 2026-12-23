"""Meeting summarizer unit and API tests (privacy gate, PII redaction, provenance)."""

from __future__ import annotations

import json
import types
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
    client = TestClient(create_app(data_root=tmp_path / "HomebaseData"))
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

    def fake_cli(provider: str, prompt: str, model=None, effort=None):
        seen_prompts.append(prompt)
        return ('{"summary": "- แชร์สรุป", "actionItems": []}', f"{provider}-sonnet")

    monkeypatch.setattr(summarize, "call_cli", fake_cli)
    cloud_res = client.post(f"/api/meetings/{mid}/summarize", json={"provider": "claude"})
    assert cloud_res.status_code == 200
    assert "พีท" not in seen_prompts[0]
    assert cloud_res.json()["provenance"]["provider"] == "claude"


def test_agy_and_gemini_models_are_strictly_separated() -> None:
    assert summarize.is_model_compatible("agy", "gemini-helium") is True
    assert summarize.is_model_compatible("agy", "gemini-helium-high") is True
    assert summarize.is_model_compatible("agy", "gemini-4-neon") is True
    assert summarize.is_model_compatible("agy", "gemini-4-carbon") is True
    assert summarize.is_model_compatible("agy", "gemini-4-hydrogen-high") is True
    assert summarize.is_model_compatible("agy", "gemini-4-argon") is False
    assert summarize.is_model_compatible("agy", "gemini-3.8-flash") is False
    assert summarize.is_model_compatible("agy", "gemini-2.5-pro") is False

    assert summarize.is_model_compatible("gemini", "gemini-2.5-pro") is True
    assert summarize.is_model_compatible("gemini", "gemini-4-neon") is False

    assert summarize.is_model_compatible("grok", "grok-4.7") is True
    assert summarize.is_model_compatible("grok", "grok-4.6") is False
    assert summarize.normalize_provider_model("grok", "grok-4.6") == "grok-4.7"

    assert summarize.normalize_provider_model("agy", "gemini-2.5-pro") == "gemini-helium"
    assert summarize.normalize_provider_model("agy", "gemini-4-argon") == "gemini-helium"
    assert (
        summarize.normalize_provider_model("agy", "gemini-2.5-pro", heavy=True)
        == "gemini-4-neon"
    )
    assert summarize.normalize_provider_model("gemini", "gemini-4-neon") == "gemini-2.5-flash"

    assert summarize.resolve_agy_model("gemini-helium", "high") == ("gemini-helium-high", "")
    assert summarize.resolve_agy_model("gemini-helium", "max") == ("gemini-helium-xhigh", "")
    assert summarize.resolve_agy_model("gemini-4-neon", "xhigh") == ("gemini-4-neon-xhigh", "")
    assert summarize.resolve_agy_model("gemini-4-carbon", "xhigh") == ("gemini-4-carbon-high", "")
    assert summarize.resolve_agy_model("gemini-4-carbon-xhigh") == ("gemini-4-carbon-high", "")
    assert summarize.resolve_agy_model("gemini-4-hydrogen-low", "high") == (
        "gemini-4-hydrogen-high",
        "",
    )


def test_opencode_restricts_to_three_configured_models() -> None:
    assert summarize.normalize_provider_model("opencode", "") == "opencode-go/deepseek-v4.1-flash"
    assert (
        summarize.normalize_provider_model("opencode", "deepseek")
        == "opencode-go/deepseek-v4.1-flash"
    )
    assert summarize.normalize_provider_model("opencode", "glm") == "opencode-go/glm-5.3-flash"
    assert (
        summarize.normalize_provider_model("opencode", "opencode-go/glm-5.3-flash")
        == "opencode-go/glm-5.3-flash"
    )
    assert (
        summarize.normalize_provider_model("opencode", "opencode-go/glm-5.3-flash#high")
        == "opencode-go/glm-5.3-flash"
    )
    assert summarize.normalize_provider_model("opencode", "kimi") == "opencode-go/kimi-k3.2-flash"
    assert (
        summarize.normalize_provider_model("opencode", "kimi-k3.2-flash")
        == "opencode-go/kimi-k3.2-flash"
    )
    assert (
        summarize.normalize_provider_model("opencode", "opencode-go/kimi-k3.2-flash#high")
        == "opencode-go/kimi-k3.2-flash"
    )
    assert (
        summarize.normalize_provider_model("opencode", "anthropic/claude-opus")
        == "opencode-go/deepseek-v4.1-flash"
    )

    assert summarize.is_model_compatible("opencode", "opencode-go/deepseek-v4.1-flash#max") is True
    assert summarize.is_model_compatible("opencode", "opencode-go/glm-5.3-flash#low") is True
    assert summarize.is_model_compatible("opencode", "opencode-go/glm-5.3-flash#medium") is False
    assert summarize.is_model_compatible("opencode", "opencode-go/kimi-k3.2-flash#high") is True
    assert summarize.is_model_compatible("opencode", "opencode-go/kimi-k3.2-flash#medium") is False

    assert summarize.resolve_opencode_model("deepseek") == "opencode-go/deepseek-v4.1-flash#max"
    assert summarize.resolve_opencode_model("glm") == "opencode-go/glm-5.3-flash#max"
    assert summarize.resolve_opencode_model("kimi") == "opencode-go/kimi-k3.2-flash#high"
    assert (
        summarize.resolve_opencode_model("kimi", "medium")
        == "opencode-go/kimi-k3.2-flash#high"
    )
    assert (
        summarize.resolve_opencode_model("kimi", "xhigh")
        == "opencode-go/kimi-k3.2-flash#high"
    )
    assert (
        summarize.resolve_opencode_model("kimi", "low")
        == "opencode-go/kimi-k3.2-flash#low"
    )
    assert (
        summarize.resolve_opencode_model("kimi", "max")
        == "opencode-go/kimi-k3.2-flash#max"
    )
    assert (
        summarize.resolve_opencode_model("opencode-go/kimi-k3.2-flash#medium")
        == "opencode-go/kimi-k3.2-flash#high"
    )
    assert (
        summarize.resolve_opencode_model("opencode-go/kimi-k3.2-flash#low")
        == "opencode-go/kimi-k3.2-flash#low"
    )
    assert (
        summarize.resolve_opencode_model("opencode-go/kimi-k3.2-flash#low", "max")
        == "opencode-go/kimi-k3.2-flash#max"
    )
    assert (
        summarize.resolve_opencode_model("glm", "low")
        == "opencode-go/glm-5.3-flash#low"
    )
    assert (
        summarize.resolve_opencode_model("glm", "high")
        == "opencode-go/glm-5.3-flash#high"
    )
    assert (
        summarize.resolve_opencode_model("glm", "medium")
        == "opencode-go/glm-5.3-flash#max"
    )
    assert (
        summarize.resolve_opencode_model("opencode-go/glm-5.3-flash#high")
        == "opencode-go/glm-5.3-flash#high"
    )
    assert (
        summarize.resolve_opencode_model("opencode-go/glm-5.3-flash#high", "low")
        == "opencode-go/glm-5.3-flash#low"
    )


def test_discover_cli_models_includes_agy_and_three_opencode_models(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setattr(
        summarize,
        "resolve_cli_binary",
        lambda p: [f"/bin/{p}"] if p != "lms" else None,
    )
    monkeypatch.setattr(summarize, "list_lmstudio_models", lambda: ["qwen3-8b"])

    client = TestClient(create_app(data_root=tmp_path / "HomebaseData"))
    res = client.post("/api/cli/discover")
    assert res.status_code == 200
    clis = res.json()["clis"]

    assert "agy" in clis
    assert clis["agy"]["hidden"] is False
    assert clis["agy"]["defaultModel"] == "gemini-helium"
    assert clis["agy"]["heavyModel"] == "gemini-4-neon"
    assert clis["agy"]["efforts"] == ["low", "medium", "high", "xhigh"]
    assert [m["id"] for m in clis["agy"]["models"]] == [
        "gemini-helium",
        "gemini-4-neon",
        "gemini-4-carbon",
        "gemini-4-hydrogen",
    ]
    assert [m["id"] for m in clis["grok"]["models"]] == ["grok-4.7"]
    assert clis["gemini"]["hidden"] is True
    assert clis["opencode"]["defaultModel"] == "opencode-go/deepseek-v4.1-flash"
    assert clis["opencode"]["heavyModel"] == "opencode-go/deepseek-v4.1-flash"
    assert clis["opencode"]["efforts"] == ["low", "high", "max"]
    assert clis["opencode"]["defaultEffort"] == "max"
    assert [m["id"] for m in clis["opencode"]["models"]] == [
        "opencode-go/deepseek-v4.1-flash",
        "opencode-go/glm-5.3-flash",
        "opencode-go/kimi-k3.2-flash",
    ]
    assert [m["id"] for m in clis["lms"]["models"]] == ["qwen3-8b"]


def test_resolve_cli_binary_prefers_root_opencode_desktop_cli(
    tmp_path: Path, monkeypatch
) -> None:
    local_dir = tmp_path / "local"
    appdata_dir = tmp_path / "roaming"
    root_cli = local_dir / "Programs" / "ai.opencode.desktop" / "opencode-cli.exe"
    resources_cli = root_cli.parent / "resources" / "opencode-cli.exe"
    resources_cli.parent.mkdir(parents=True, exist_ok=True)
    root_cli.write_bytes(b"")
    resources_cli.write_bytes(b"")

    monkeypatch.delenv("OPENCODE_CLI_BIN", raising=False)
    monkeypatch.delenv("OPENCODE_MCP_BIN", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(local_dir))
    monkeypatch.setenv("APPDATA", str(appdata_dir))

    assert summarize.resolve_cli_binary("opencode") == [str(root_cli)]

    root_cli.unlink()
    assert summarize.resolve_cli_binary("opencode") == [str(resources_cli)]


def test_call_cli_passes_provider_model_and_effort_flags(monkeypatch) -> None:
    calls: list[list[str]] = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        prov_bin = Path(cmd[0]).name
        if prov_bin == "agy":
            out = json.dumps({"response": "agy-ok", "model": "gemini-4-neon-xhigh"})
        elif prov_bin == "grok":
            out = json.dumps({"text": "grok-ok", "model": "grok-4.7"})
        elif prov_bin == "opencode":
            out = "\n".join([
                json.dumps({"type": "text", "part": {"text": "oc-ok"}}),
                json.dumps(
                    {"type": "step_finish", "part": {"model": "opencode-go/glm-5.3-flash"}}
                ),
            ])
        elif prov_bin == "codex":
            out_idx = cmd.index("-o") + 1
            Path(cmd[out_idx]).write_text("codex-ok", encoding="utf-8")
            out = ""
        else:
            out = "claude-ok"
        return types.SimpleNamespace(returncode=0, stdout=out, stderr="")

    monkeypatch.setattr(summarize, "resolve_cli_binary", lambda p: [f"/bin/{p}"])
    monkeypatch.setattr(summarize.subprocess, "run", fake_run)

    txt, mod = summarize.call_cli("agy", "hi", model="gemini-4-neon", effort="xhigh")
    assert txt == "agy-ok"
    assert mod == "gemini-4-neon-xhigh"
    assert "--model" in calls[-1] and "gemini-4-neon-xhigh" in calls[-1]

    txt, mod = summarize.call_cli("claude", "hi", model="opus", effort="max")
    assert txt == "claude-ok"
    assert mod == "opus"
    assert "--model" in calls[-1] and "opus" in calls[-1]
    assert "--effort" in calls[-1] and "max" in calls[-1]

    txt, mod = summarize.call_cli("codex", "hi", model="gpt-5.6-terra", effort="high")
    assert txt == "codex-ok"
    assert mod == "gpt-5.6-terra"
    assert "-m" in calls[-1] and "gpt-5.6-terra" in calls[-1]
    assert 'model_reasoning_effort="high"' in calls[-1]

    txt, mod = summarize.call_cli("grok", "hi", model="grok-4.7", effort="xhigh")
    assert txt == "grok-ok"
    assert mod == "grok-4.7"
    assert "-m" in calls[-1] and "grok-4.7" in calls[-1]
    assert "--reasoning-effort" in calls[-1] and "xhigh" in calls[-1]

    txt, mod = summarize.call_cli("opencode", "hi", model="glm")
    assert txt == "oc-ok"
    assert mod == "opencode-go/glm-5.3-flash"
    assert "-m" in calls[-1] and "opencode-go/glm-5.3-flash#max" in calls[-1]

    txt, mod = summarize.call_cli("opencode", "hi", model="glm", effort="medium")
    assert "-m" in calls[-1] and "opencode-go/glm-5.3-flash#max" in calls[-1]

    txt, mod = summarize.call_cli("opencode", "hi", model="glm", effort="low")
    assert "-m" in calls[-1] and "opencode-go/glm-5.3-flash#low" in calls[-1]

    txt, mod = summarize.call_cli("opencode", "hi", model="glm", effort="high")
    assert "-m" in calls[-1] and "opencode-go/glm-5.3-flash#high" in calls[-1]

    txt, mod = summarize.call_cli("opencode", "hi", model="kimi")
    assert "-m" in calls[-1] and "opencode-go/kimi-k3.2-flash#high" in calls[-1]

    txt, mod = summarize.call_cli("opencode", "hi", model="kimi", effort="medium")
    assert "-m" in calls[-1] and "opencode-go/kimi-k3.2-flash#high" in calls[-1]

    txt, mod = summarize.call_cli("opencode", "hi", model="kimi", effort="low")
    assert "-m" in calls[-1] and "opencode-go/kimi-k3.2-flash#low" in calls[-1]

    txt, mod = summarize.call_cli("opencode", "hi", model="kimi", effort="max")
    assert "-m" in calls[-1] and "opencode-go/kimi-k3.2-flash#max" in calls[-1]
