"""Local-default meeting summarizer (LM Studio or optional Local CLIs) with privacy gate."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

from . import privacy

PROMPT_VERSION = "meeting-summary-v1"
LMSTUDIO_CHAT_URL = (
    os.environ.get("HOMEBASE_LMSTUDIO_URL", "").strip()
    or os.environ.get("PLAINMARK_LMSTUDIO_URL", "").strip()
    or "http://127.0.0.1:1234/v1/chat/completions"
)

EFFORT_LEVELS = ("low", "medium", "high", "xhigh", "max")
EFFORT_SUFFIXES = tuple(f"-{e}" for e in EFFORT_LEVELS)

AGY_MODEL_EFFORTS: dict[str, tuple[str, ...]] = {
    "gemini-helium": ("low", "medium", "high", "xhigh"),
    "gemini-4-neon": ("low", "medium", "high", "xhigh"),
    "gemini-4-carbon": ("low", "medium", "high"),
    "gemini-4-hydrogen": ("low", "medium", "high", "xhigh"),
}

OPENCODE_EFFORTS = ("low", "high", "max")
OPENCODE_DEFAULT_EFFORT = "max"
OPENCODE_ALLOWED_MODELS = (
    "opencode-go/deepseek-v4.1-flash",
    "opencode-go/glm-5.3-flash",
    "opencode-go/kimi-k3.2-flash",
)
OPENCODE_MODEL_DEFAULT_EFFORTS: dict[str, str] = {
    "opencode-go/kimi-k3.2-flash": "high",
}
OPENCODE_MODEL_ALIASES: dict[str, str] = {
    "deepseek": "opencode-go/deepseek-v4.1-flash",
    "deepseek-v4.1-flash": "opencode-go/deepseek-v4.1-flash",
    "opencode-go/deepseek-v4.1-flash": "opencode-go/deepseek-v4.1-flash",
    "glm": "opencode-go/glm-5.3-flash",
    "glm-5.3-flash": "opencode-go/glm-5.3-flash",
    "opencode-go/glm-5.3-flash": "opencode-go/glm-5.3-flash",
    "kimi": "opencode-go/kimi-k3.2-flash",
    "kimi-k3.2-flash": "opencode-go/kimi-k3.2-flash",
    "opencode-go/kimi-k3.2-flash": "opencode-go/kimi-k3.2-flash",
}

PROVIDER_CATALOG: dict[str, dict] = {
    "lms": {
        "label": "LM Studio (Local ฟรี)",
        "type": "local",
        "defaultModel": "",
        "heavyModel": "",
        "efforts": [],
        "hidden": False,
        "models": [],
    },
    "agy": {
        "label": "Antigravity (Gemini 4)",
        "type": "cloud",
        "defaultModel": "gemini-helium",
        "heavyModel": "gemini-4-neon",
        "efforts": ["low", "medium", "high", "xhigh"],
        "hidden": False,
        "models": [
            {
                "id": "gemini-helium",
                "label": "gemini-helium (เร็ว/สมดุล — แนะนำงานทั่วไป)",
                "tier": "balanced",
            },
            {
                "id": "gemini-4-neon",
                "label": "gemini-4-neon (ฉลาดสูง — แนะนำสรุป/วิเคราะห์)",
                "tier": "smart",
            },
            {
                "id": "gemini-4-carbon",
                "label": "gemini-4-carbon (ระดับสูง — สูงสุด High)",
                "tier": "high",
            },
            {
                "id": "gemini-4-hydrogen",
                "label": "gemini-4-hydrogen (รุ่นก่อน Helium — สำรอง)",
                "tier": "balanced",
            },
        ],
    },
    "claude": {
        "label": "Claude Code",
        "type": "cloud",
        "defaultModel": "sonnet",
        "heavyModel": "opus",
        "efforts": ["low", "medium", "high", "xhigh", "max"],
        "hidden": False,
        "models": [
            {
                "id": "sonnet",
                "label": "sonnet (สมดุล — แนะนำงานทั่วไป)",
                "tier": "balanced",
            },
            {
                "id": "opus",
                "label": "opus (ฉลาดสูงสุด — แนะนำสรุป/วิเคราะห์)",
                "tier": "smart",
            },
            {
                "id": "haiku",
                "label": "haiku (เร็ว ประหยัด — ไม่เหมาะงานลึก)",
                "tier": "fast",
            },
        ],
    },
    "codex": {
        "label": "Codex CLI (OpenAI)",
        "type": "cloud",
        "defaultModel": "gpt-5.6-sol",
        "heavyModel": "gpt-5.6-terra",
        "efforts": ["low", "medium", "high", "xhigh"],
        "hidden": False,
        "models": [
            {
                "id": "gpt-5.6-sol",
                "label": "gpt-5.6-sol (สมดุล — แนะนำงานทั่วไป)",
                "tier": "balanced",
            },
            {
                "id": "gpt-5.6-terra",
                "label": "gpt-5.6-terra (ฉลาดสูง — แนะนำสรุป/วิเคราะห์)",
                "tier": "smart",
            },
            {
                "id": "gpt-6-astra",
                "label": "gpt-6-astra (ฉลาดสูงสุด)",
                "tier": "smart",
            },
            {
                "id": "gpt-5.6-luna",
                "label": "gpt-5.6-luna (เร็ว ประหยัด)",
                "tier": "fast",
            },
            {
                "id": "gpt-6-luna",
                "label": "gpt-6-luna (เร็ว ประหยัด)",
                "tier": "fast",
            },
        ],
    },
    "grok": {
        "label": "Grok CLI",
        "type": "cloud",
        "defaultModel": "grok-4.7",
        "heavyModel": "grok-4.7",
        "efforts": ["low", "medium", "high", "xhigh"],
        "hidden": False,
        "models": [
            {
                "id": "grok-4.7",
                "label": "grok-4.7 (ฉลาดสูงสุด — ค่าเริ่มต้น)",
                "tier": "smart",
            },
        ],
    },
    "opencode": {
        "label": "OpenCode",
        "type": "cloud",
        "defaultModel": "opencode-go/deepseek-v4.1-flash",
        "heavyModel": "opencode-go/deepseek-v4.1-flash",
        "efforts": list(OPENCODE_EFFORTS),
        "defaultEffort": OPENCODE_DEFAULT_EFFORT,
        "hidden": False,
        "models": [
            {
                "id": "opencode-go/deepseek-v4.1-flash",
                "label": "DeepSeek V4.1 Flash (หลัก)",
                "tier": "balanced",
            },
            {
                "id": "opencode-go/glm-5.3-flash",
                "label": "GLM 5.3 Flash (คู่เทียบ)",
                "tier": "balanced",
            },
            {
                "id": "opencode-go/kimi-k3.2-flash",
                "label": "Kimi K3.2 Flash (สรุป/รีวิว แนะนำ #high)",
                "tier": "balanced",
            },
        ],
    },
    "gemini": {
        "label": "Gemini CLI (เก่า)",
        "type": "cloud",
        "defaultModel": "gemini-2.5-flash",
        "heavyModel": "gemini-2.5-pro",
        "efforts": [],
        "hidden": True,
        "models": [
            {
                "id": "gemini-2.5-pro",
                "label": "gemini-2.5-pro (ฉลาดสูง — CLI เก่า)",
                "tier": "smart",
            },
            {
                "id": "gemini-2.5-flash",
                "label": "gemini-2.5-flash (เร็ว ประหยัด — CLI เก่า)",
                "tier": "fast",
            },
        ],
    },
}

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")
_GROK_DISALLOWED_TOOLS = ",".join([
    "search_replace",
    "write",
    "bash",
    "run_terminal_command",
    "task",
    "use_tool",
    "search_tool",
    "kill_task",
    "get_task_output",
])


def strip_effort_suffix(model: str) -> str:
    """Remove trailing -low/-medium/-high/-xhigh/-max suffix from a model name."""
    for suf in EFFORT_SUFFIXES:
        if model.endswith(suf):
            return model[: -len(suf)]
    return model


def resolve_agy_model(model: str, effort: str | None = None) -> tuple[str, str]:
    """Map an agy model and effort into (resolved_model, cli_effort_flag)."""
    cleaned = (model or "").strip() or "gemini-helium"
    ef = (effort or "").strip().lower()
    base = strip_effort_suffix(cleaned)
    allowed = AGY_MODEL_EFFORTS.get(base)
    if allowed is not None:
        if ef in EFFORT_LEVELS:
            picked = ef if ef in allowed else allowed[-1]
            return (f"{base}-{picked}", "")
        if cleaned.endswith(EFFORT_SUFFIXES):
            suffix = cleaned[len(base) + 1 :]
            picked = suffix if suffix in allowed else allowed[-1]
            return (f"{base}-{picked}", "")
        return (cleaned, "")
    if cleaned.endswith(EFFORT_SUFFIXES):
        return (f"{base}-{ef}", "") if ef in EFFORT_LEVELS else (cleaned, "")
    return (cleaned, ef if ef in EFFORT_LEVELS else "")


def strip_opencode_variant(model: str) -> tuple[str, str]:
    """Split an OpenCode model string on the last '#' into (base, lowercase variant)."""
    cleaned = (model or "").strip()
    if "#" not in cleaned:
        return cleaned, ""
    base, variant = cleaned.rsplit("#", 1)
    return base.strip(), variant.strip().lower()


def resolve_opencode_model(model: str | None, effort: str | None = None) -> str:
    """Resolve an OpenCode model and effort into 'provider/model#variant'."""
    base_raw, embedded_variant = strip_opencode_variant(model or "")
    base = OPENCODE_MODEL_ALIASES.get(base_raw.lower(), OPENCODE_ALLOWED_MODELS[0])
    ef = (effort or "").strip().lower()
    if ef in OPENCODE_EFFORTS:
        variant = ef
    elif embedded_variant in OPENCODE_EFFORTS:
        variant = embedded_variant
    else:
        variant = OPENCODE_MODEL_DEFAULT_EFFORTS.get(base, OPENCODE_DEFAULT_EFFORT)
    return f"{base}#{variant}"


def is_model_compatible(provider: str, model: str) -> bool:
    """Return True if model belongs to the provider (preventing agy/gemini cross-mix)."""
    key = (provider or "").strip().lower()
    m = (model or "").strip().lower()
    if not m:
        return False
    if key == "agy":
        base = strip_effort_suffix(m)
        return base in AGY_MODEL_EFFORTS
    if key == "gemini":
        return m.startswith("gemini-2.5-")
    if key == "opencode":
        base, variant = strip_opencode_variant(m)
        return base in OPENCODE_MODEL_ALIASES and (not variant or variant in OPENCODE_EFFORTS)
    if key == "claude":
        return m in ("sonnet", "opus", "haiku") or m.startswith("claude")
    if key == "codex":
        return m.startswith(("gpt", "o1", "o3", "o4")) or "codex" in m
    if key == "grok":
        return m == "grok-4.7"
    if key == "lms":
        return True
    return False


def normalize_provider_model(
    provider: str,
    model: str | None,
    *,
    heavy: bool = False,
) -> str:
    """Return a valid model id for provider, falling back to its curated default if mismatched."""
    key = (provider or "").strip().lower()
    cleaned = (model or "").strip()
    if key == "opencode":
        base, _ = strip_opencode_variant(cleaned)
        return OPENCODE_MODEL_ALIASES.get(base.lower(), OPENCODE_ALLOWED_MODELS[0])
    if cleaned and is_model_compatible(key, cleaned):
        return cleaned
    entry = PROVIDER_CATALOG.get(key)
    if not entry:
        return cleaned
    return str(entry.get("heavyModel" if heavy else "defaultModel") or "")


def _which_no_ps1(name: str) -> str | None:
    if not name:
        return None
    p = Path(name)
    if p.is_file():
        return None if (os.name == "nt" and p.suffix.lower() == ".ps1") else str(p)
    found = shutil.which(name)
    if not found:
        return None
    if os.name == "nt" and found.lower().endswith(".ps1"):
        return None
    return found


def _node_for(cmd_path: Path) -> str:
    sibling = cmd_path.parent / ("node.exe" if os.name == "nt" else "node")
    if sibling.is_file():
        return str(sibling)
    return shutil.which("node") or "node"


def resolve_cli_binary(provider: str) -> list[str] | None:
    """Resolve the real executable argv prefix for a provider CLI, skipping .ps1 shims."""
    key = (provider or "").strip().lower()
    appdata = Path(os.environ.get("APPDATA", "")) if os.environ.get("APPDATA") else None
    local = Path(os.environ.get("LOCALAPPDATA", "")) if os.environ.get("LOCALAPPDATA") else None
    home = Path.home()

    if key == "claude":
        candidates = [
            os.environ.get("CLAUDE_CLI_BIN", "").strip(),
            str(appdata / "npm" / "claude.cmd") if appdata else "",
            "claude.cmd",
            "claude.exe",
            "claude",
        ]
        for cand in candidates:
            hit = _which_no_ps1(cand)
            if hit:
                p = Path(hit)
                if p.suffix.lower() in (".cmd", ".bat", ""):
                    exe = (
                        p.parent
                        / "node_modules"
                        / "@anthropic-ai"
                        / "claude-code"
                        / "bin"
                        / "claude.exe"
                    )
                    if exe.is_file():
                        return [str(exe)]
                return [hit]
        return None

    if key == "agy":
        candidates = [
            os.environ.get("AGY_CLI_BIN", "").strip(),
            os.environ.get("ANTIGRAVITY_MCP_BIN", "").strip(),
            str(local / "agy" / "bin" / "agy.exe") if local else "",
            "agy.exe",
            "agy.cmd",
            "agy",
        ]
        for cand in candidates:
            hit = _which_no_ps1(cand)
            if hit:
                return [hit]
        return None

    if key == "gemini":
        candidates = [
            os.environ.get("GEMINI_CLI_BIN", "").strip(),
            str(appdata / "npm" / "gemini.cmd") if appdata else "",
            "gemini.cmd",
            "gemini.exe",
            "gemini",
        ]
        for cand in candidates:
            hit = _which_no_ps1(cand)
            if hit:
                p = Path(hit)
                if p.suffix.lower() in (".cmd", ".bat"):
                    js = (
                        p.parent
                        / "node_modules"
                        / "@google"
                        / "gemini-cli"
                        / "bundle"
                        / "gemini.js"
                    )
                    if js.is_file():
                        return [_node_for(p), str(js)]
                return [hit]
        return None

    if key == "codex":
        candidates = [
            os.environ.get("CODEX_CLI_BIN", "").strip(),
            str(appdata / "npm" / "codex.cmd") if appdata else "",
            "codex.cmd",
            "codex.exe",
            "codex",
        ]
        for cand in candidates:
            hit = _which_no_ps1(cand)
            if hit:
                p = Path(hit)
                if p.suffix.lower() in (".cmd", ".bat"):
                    js = p.parent / "node_modules" / "@openai" / "codex" / "bin" / "codex.js"
                    if js.is_file():
                        return [_node_for(p), str(js)]
                return [hit]
        return None

    if key == "grok":
        candidates = [
            os.environ.get("GROK_CLI_BIN", "").strip(),
            os.environ.get("GROK_MCP_BIN", "").strip(),
            str(home / ".grok" / "bin" / ("grok.exe" if os.name == "nt" else "grok")),
            "grok.exe",
            "grok.cmd",
            "grok",
        ]
        for cand in candidates:
            hit = _which_no_ps1(cand)
            if hit:
                return [hit]
        return None

    if key == "opencode":
        candidates = [
            os.environ.get("OPENCODE_CLI_BIN", "").strip(),
            os.environ.get("OPENCODE_MCP_BIN", "").strip(),
            str(appdata / "npm" / "opencode.cmd") if appdata else "",
            str(local / "Programs" / "ai.opencode.desktop" / "opencode-cli.exe")
            if local
            else "",
            str(local / "Programs" / "ai.opencode.desktop" / "resources" / "opencode-cli.exe")
            if local
            else "",
            "opencode.cmd",
            "opencode-cli.exe",
            "opencode.exe",
            "opencode",
        ]
        for cand in candidates:
            hit = _which_no_ps1(cand)
            if hit:
                return [hit]
        return None

    if key == "lms":
        hit = _which_no_ps1("lms")
        return [hit] if hit else None

    return None


class SummarizeUnavailable(RuntimeError):
    """LM Studio or the selected CLI is offline, missing, or returned an error."""


def build_prompt(
    meta: dict,
    segments: list[dict],
    *,
    redact_names: list[str] | None = None,
) -> str:
    """Format meeting metadata, slide OCR text, and transcript into a JSON summary prompt."""
    title = str(meta.get("title") or "ประชุม")
    date = str(meta.get("date") or "")
    start = str(meta.get("startTime") or "")
    end = str(meta.get("endTime") or "")
    when = f"{date} {start}{f'-{end}' if end else ''}".strip()

    ocr_lines = [
        f"[{kf.get('timestamp') or ''}] {str(kf.get('ocrText') or '').strip()}"
        for kf in (meta.get("keyframes") or [])
        if isinstance(kf, dict) and str(kf.get("ocrText") or "").strip()
    ]
    transcript_lines = []
    for seg in segments:
        if not isinstance(seg, dict):
            continue
        text = str(seg.get("text") or "").strip()
        if not text:
            continue
        stamp = str(seg.get("timestamp") or "").strip()
        speaker = str(seg.get("speakerName") or seg.get("speaker") or seg.get("speakerId") or "")
        prefix = f"[{stamp}] " if stamp else ""
        who = f"{speaker}: " if speaker else ""
        transcript_lines.append(f"{prefix}{who}{text}")

    parts = [f"หัวข้อ: {title}"]
    if when:
        parts.append(f"เวลา: {when}")
    if ocr_lines:
        parts.append("ข้อความจากสไลด์:\n" + "\n".join(ocr_lines))
    if transcript_lines:
        parts.append("บทสนทนา:\n" + "\n".join(transcript_lines))
    body = "\n\n".join(parts)
    if redact_names is not None:
        body = privacy.redact_pii(body, names=redact_names)

    return (
        "สรุปการประชุมต่อไปนี้เป็นภาษาไทยให้กระชับ อ่านง่าย และตรงตามข้อเท็จจริงเท่านั้น\n"
        "ตอบกลับเป็น JSON object เดียวเท่านั้น (ไม่ต้องใส่คำอธิบายอื่น) ตามรูปแบบ:\n"
        '{"summary": "สรุปสาระสำคัญภาษาไทยแบบกระชับเป็นข้อ ๆ (markdown bullet)", '
        '"actionItems": [{"text": "งานที่ต้องทำต่อ", "assignee": "ผู้รับผิดชอบ (ถ้ามี)"}]}\n\n'
        + body
    )


def parse_summary_json(raw: str) -> tuple[str, list[dict]]:
    """Parse JSON summary output into (summary, normalized actionItems)."""
    body = (raw or "").strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", body, re.S)
    if m:
        body = m.group(1).strip()
    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        return (raw or "").strip(), []
    if not isinstance(data, dict):
        return (raw or "").strip(), []

    summary = str(data.get("summary") or "").strip()
    items: list[dict] = []
    raw_items = data.get("actionItems")
    if isinstance(raw_items, list):
        for idx, item in enumerate(raw_items, 1):
            if isinstance(item, dict):
                text = str(item.get("text") or "").strip()
                assignee = str(item.get("assignee") or "").strip()
            else:
                text = str(item).strip()
                assignee = ""
            if text:
                entry: dict = {"id": f"act-{idx}", "text": text, "done": False}
                if assignee:
                    entry["assignee"] = assignee
                items.append(entry)
    return summary, items


def list_lmstudio_models(
    chat_url: str | None = None,
    *,
    timeout: float = 2.0,
) -> list[str]:
    """List non-embedding/non-OCR models currently loaded in LM Studio, or [] if offline."""
    target = chat_url or LMSTUDIO_CHAT_URL
    if "/chat/completions" in target:
        models_url = target.rsplit("/chat/completions", 1)[0] + "/models"
    else:
        models_url = target.rstrip("/") + "/models"
    try:
        with urllib.request.urlopen(models_url, timeout=timeout) as resp:
            payload = json.load(resp)
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError):
        return []
    out: list[str] = []
    for item in payload.get("data") or []:
        if not isinstance(item, dict):
            continue
        mid = str(item.get("id") or "").strip()
        if not mid:
            continue
        low = mid.lower()
        if "embed" in low or "ocr" in low:
            continue
        out.append(mid)
    return out


def pick_lmstudio_model(chat_url: str, requested: str | None) -> str:
    """Return requested model or auto-pick a non-embedding/non-OCR model from LM Studio."""
    if requested and requested.strip():
        return requested.strip()
    if "/chat/completions" in chat_url:
        models_url = chat_url.rsplit("/chat/completions", 1)[0] + "/models"
    else:
        models_url = chat_url.rstrip("/") + "/models"
    try:
        with urllib.request.urlopen(models_url, timeout=15) as resp:
            payload = json.load(resp)
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        raise SummarizeUnavailable("LM Studio is not running or unreachable") from exc

    models = [
        str(m.get("id") or "").strip()
        for m in (payload.get("data") or [])
        if isinstance(m, dict) and m.get("id")
    ]
    if not models:
        raise SummarizeUnavailable("No model loaded in LM Studio")
    for mid in models:
        low = mid.lower()
        if "embed" not in low and "ocr" not in low:
            return mid
    return models[0]


def call_lmstudio(
    prompt: str,
    *,
    model: str | None = None,
    url: str | None = None,
    timeout: int = 300,
) -> tuple[str, str]:
    """Call local LM Studio chat completions and return (content, used_model)."""
    chat_url = url or LMSTUDIO_CHAT_URL
    used_model = pick_lmstudio_model(chat_url, model)
    body = {
        "model": used_model,
        "temperature": 0.2,
        "max_tokens": 2048,
        "messages": [{"role": "user", "content": prompt}],
    }
    req = urllib.request.Request(
        chat_url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.load(resp)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace").strip()
        raise SummarizeUnavailable(f"LM Studio HTTP {exc.code}: {detail or exc.reason}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise SummarizeUnavailable("LM Studio is not running or unreachable") from exc

    try:
        content = str(payload["choices"][0]["message"]["content"])
    except (KeyError, IndexError, TypeError) as exc:
        raise SummarizeUnavailable("Unexpected response from LM Studio") from exc
    return content, used_model


def _parse_json_tail(raw: str) -> dict | None:
    text = (raw or "").strip()
    if not text:
        return None
    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else None
    except ValueError:
        pass
    for line in reversed(text.splitlines()):
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            parsed = json.loads(line)
            if isinstance(parsed, dict):
                return parsed
        except ValueError:
            continue
    return None


def _parse_opencode_ndjson(raw: str) -> tuple[str, str]:
    texts: list[str] = []
    errors: list[str] = []
    used_model = ""
    found_event = False
    for line in (raw or "").splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict):
            continue
        found_event = True
        kind = event.get("type")
        part = event.get("part") or {}
        if kind == "text":
            txt = part.get("text") or ""
            if txt:
                texts.append(str(txt))
        elif kind == "step_finish":
            used_model = str(part.get("model") or used_model)
        elif kind == "error":
            err = event.get("error") or {}
            errors.append(str(err.get("message") or err.get("type") or "unknown error"))
    if found_event:
        if errors and not texts:
            raise SummarizeUnavailable(f"CLI opencode failed: {'; '.join(errors)}")
        return "\n".join(texts).strip(), used_model
    return _ANSI_RE.sub("", raw or "").strip(), used_model


def call_cli(
    provider: str,
    prompt: str,
    *,
    model: str | None = None,
    effort: str | None = None,
    timeout: int = 300,
) -> tuple[str, str]:
    """Invoke a configured local CLI provider and return (text, used_model)."""
    key = (provider or "").strip().lower()
    if key not in PROVIDER_CATALOG or key == "lms":
        raise SummarizeUnavailable(f"Unsupported CLI provider: {provider}")
    cmd_prefix = resolve_cli_binary(key)
    if not cmd_prefix:
        raise SummarizeUnavailable(f"CLI not installed: {key}")

    used_model = normalize_provider_model(key, model)
    eff = (effort or "").strip().lower()
    if eff not in EFFORT_LEVELS:
        eff = ""
    allowed_efforts = PROVIDER_CATALOG[key].get("efforts") or []
    default_eff = (
        OPENCODE_MODEL_DEFAULT_EFFORTS.get(used_model, OPENCODE_DEFAULT_EFFORT)
        if key == "opencode"
        else str(PROVIDER_CATALOG[key].get("defaultEffort") or "")
    )
    if allowed_efforts and eff and eff not in allowed_efforts:
        eff = default_eff or ("high" if "high" in allowed_efforts else "")

    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    tmp_dir: tempfile.TemporaryDirectory[str] | None = None
    stdin_text: str | None = prompt
    out_file: Path | None = None

    try:
        if key == "claude":
            cmd = [
                *cmd_prefix,
                "-p",
                "--no-session-persistence",
                "--tools",
                "",
                "--output-format",
                "text",
            ]
            if used_model:
                cmd += ["--model", used_model]
            if eff:
                cmd += ["--effort", eff]

        elif key == "agy":
            agy_model, agy_effort = resolve_agy_model(used_model, eff)
            used_model = agy_model
            extra: list[str] = []
            if len(prompt) > 6000:
                tmp_dir = tempfile.TemporaryDirectory(prefix="pm-agy-")
                ppath = Path(tmp_dir.name) / "prompt.md"
                ppath.write_text(prompt, encoding="utf-8")
                prompt_arg = f"Read and follow all instructions in `{ppath}` using view_file."
                extra = ["--add-dir", tmp_dir.name]
            else:
                prompt_arg = prompt
            stdin_text = None
            agents_dir = Path.home() / ".gemini" / "config" / "agents"
            consult_agent = "claude-consult" if (agents_dir / "claude-consult.md").is_file() else ""
            cmd = [
                *cmd_prefix,
                "-p",
                prompt_arg,
                "--output-format",
                "json",
                "--disable-slash-commands",
                "--mode",
                "plan",
                "--model",
                agy_model,
                "--print-timeout",
                f"{timeout}s",
                *(["--effort", agy_effort] if agy_effort else []),
                *(["--agent", consult_agent] if consult_agent else []),
                *extra,
            ]

        elif key == "codex":
            tmp_dir = tempfile.TemporaryDirectory(prefix="pm-codex-")
            out_file = Path(tmp_dir.name) / "last.txt"
            cmd = [
                *cmd_prefix,
                "exec",
                "--ephemeral",
                "--skip-git-repo-check",
                "--sandbox",
                "read-only",
                "-o",
                str(out_file),
            ]
            if used_model:
                cmd += ["-m", used_model]
            if eff:
                cmd += ["-c", f'model_reasoning_effort="{eff}"']
            cmd.append("-")

        elif key == "grok":
            tmp_dir = tempfile.TemporaryDirectory(prefix="pm-grok-")
            ppath = Path(tmp_dir.name) / "prompt.md"
            ppath.write_text(prompt, encoding="utf-8")
            stdin_text = None
            cmd = [
                *cmd_prefix,
                "--prompt-file",
                str(ppath),
                "--output-format",
                "json",
                "--permission-mode",
                "bypassPermissions",
                "--disallowed-tools",
                _GROK_DISALLOWED_TOOLS,
            ]
            if used_model:
                cmd += ["-m", used_model]
            if eff:
                cmd += ["--reasoning-effort", eff]

        elif key == "opencode":
            used_model = resolve_opencode_model(model or used_model, eff or None)
            agent_file = Path.home() / ".config" / "opencode" / "agents" / "oc-consult.md"
            oc_agent = "oc-consult" if agent_file.is_file() else "plan"
            cmd = [
                *cmd_prefix,
                "run",
                "--standalone",
                "--archived",
                "--format",
                "json",
                "--agent",
                oc_agent,
                "-m",
                used_model,
                "--",
                "Follow all instructions provided on stdin. Output the requested answer only.",
            ]

        else:  # gemini (legacy CLI)
            cmd = [
                *cmd_prefix,
                "-p",
                "Follow the instructions on stdin.",
                "-o",
                "json",
                "--approval-mode",
                "plan",
            ]
            if used_model:
                cmd += ["-m", used_model]

        try:
            proc = subprocess.run(
                cmd,
                input=stdin_text,
                text=True,
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                check=False,
                creationflags=flags,
            )
        except (subprocess.TimeoutExpired, OSError) as exc:
            raise SummarizeUnavailable(f"CLI {key} failed: {exc}") from exc

        raw_out = (proc.stdout or "").strip()
        raw_err = (proc.stderr or "").strip()
        if proc.returncode != 0 and not raw_out and not (out_file and out_file.is_file()):
            raise SummarizeUnavailable(f"CLI {key} exited with {proc.returncode}: {raw_err}")

        if key == "agy":
            payload = _parse_json_tail(raw_out)
            if payload is not None:
                if payload.get("is_error") or payload.get("error") or (
                    payload.get("status") not in (None, "", "SUCCESS", "DONE", "ok")
                ):
                    msg = str(
                        payload.get("error")
                        or payload.get("response")
                        or payload.get("status")
                        or raw_err
                    )[:300]
                    raise SummarizeUnavailable(f"CLI agy failed: {msg}")
                structured = payload.get("structured_output")
                if isinstance(structured, dict):
                    return json.dumps(structured, ensure_ascii=False), str(
                        payload.get("model") or used_model
                    )
                text = str(
                    payload.get("response") or payload.get("result") or payload.get("text") or ""
                ).strip()
                return text or raw_out, str(payload.get("model") or used_model)
            if proc.returncode != 0:
                detail = raw_err or raw_out
                raise SummarizeUnavailable(f"CLI agy exited with {proc.returncode}: {detail}")
            return raw_out, used_model

        if key == "grok":
            payload = _parse_json_tail(raw_out)
            if payload is not None:
                if payload.get("is_error") or payload.get("error"):
                    raise SummarizeUnavailable(f"CLI grok failed: {payload.get('error')}")
                text = str(
                    payload.get("text") or payload.get("response") or payload.get("result") or ""
                ).strip()
                return text or raw_out, str(payload.get("model") or used_model)
            if proc.returncode != 0:
                detail = raw_err or raw_out
                raise SummarizeUnavailable(f"CLI grok exited with {proc.returncode}: {detail}")
            return raw_out, used_model

        if key == "codex":
            text = (
                out_file.read_text(encoding="utf-8", errors="replace").strip()
                if (out_file and out_file.is_file())
                else ""
            )
            if proc.returncode != 0 and not text and not raw_out:
                raise SummarizeUnavailable(f"CLI codex exited with {proc.returncode}: {raw_err}")
            return text or raw_out, used_model

        if key == "opencode":
            text, reported_model = _parse_opencode_ndjson(raw_out)
            if proc.returncode != 0 and not text:
                detail = raw_err or raw_out
                raise SummarizeUnavailable(
                    f"CLI opencode exited with {proc.returncode}: {detail}"
                )
            return text, reported_model or used_model

        if key == "gemini":
            payload = _parse_json_tail(raw_out)
            if payload is not None:
                if payload.get("error") or payload.get("is_error"):
                    raise SummarizeUnavailable(f"CLI gemini failed: {payload.get('error')}")
                resp = payload.get("response")
                text = (
                    json.dumps(resp, ensure_ascii=False)
                    if isinstance(resp, dict)
                    else str(resp or "").strip()
                )
                return text or raw_out, str(payload.get("model") or used_model)
            if proc.returncode != 0:
                detail = raw_err or raw_out
                raise SummarizeUnavailable(f"CLI gemini exited with {proc.returncode}: {detail}")
            return raw_out, used_model

        if proc.returncode != 0:
            detail = raw_err or raw_out
            raise SummarizeUnavailable(f"CLI {key} exited with {proc.returncode}: {detail}")
        return raw_out, used_model
    finally:
        if tmp_dir is not None:
            tmp_dir.cleanup()


def _source_hash(meta: dict, segments: list[dict]) -> str:
    h = hashlib.sha256()
    h.update(str(meta.get("title") or "").encode("utf-8"))
    for seg in segments:
        if isinstance(seg, dict):
            h.update(b"\n")
            h.update(str(seg.get("text") or "").encode("utf-8"))
    for kf in meta.get("keyframes") or []:
        if isinstance(kf, dict) and kf.get("ocrText"):
            h.update(b"\n")
            h.update(str(kf.get("ocrText")).encode("utf-8"))
    return h.hexdigest()


def summarize_meeting(
    meta: dict,
    segments: list[dict],
    *,
    provider: str = "lms",
    model: str = "",
    effort: str = "medium",
) -> dict:
    """Summarize meeting transcript/OCR with privacy gate and provenance metadata."""
    is_cloud = privacy.is_cloud_provider(provider)
    if is_cloud and privacy.normalize_visibility(meta.get("visibility")) != "shareable":
        raise PermissionError(
            "Meeting is local_only; switch to shareable or use LM Studio (local)"
        )

    redact_names: list[str] | None = None
    if is_cloud:
        names: list[str] = []
        for p in meta.get("participants") or []:
            if isinstance(p, dict):
                for field in ("name", "nickname"):
                    val = str(p.get(field) or "").strip()
                    if val:
                        names.append(val)
        for seg in segments:
            if isinstance(seg, dict):
                val = str(seg.get("speakerName") or "").strip()
                if val:
                    names.append(val)
        redact_names = names

    prompt = build_prompt(meta, segments, redact_names=redact_names)
    if not is_cloud:
        raw, used_model = call_lmstudio(prompt, model=model)
    else:
        raw, used_model = call_cli(provider, prompt, model=model, effort=effort)

    summary_text, action_items = parse_summary_json(raw)
    return {
        "summary": summary_text,
        "actionItems": action_items,
        "provenance": {
            "provider": provider,
            "model": used_model,
            "effort": effort,
            "prompt_version": PROMPT_VERSION,
            "generated_at": datetime.now().isoformat(timespec="seconds"),
            "source_hash": _source_hash(meta, segments),
        },
    }


def _normalize_str_list(raw: object, limit: int = 8) -> list[str]:
    if not isinstance(raw, list):
        return []
    out: list[str] = []
    for item in raw:
        text = str(item or "").strip()
        if text:
            out.append(text)
        if len(out) >= limit:
            break
    return out


def build_insights_prompt(
    scope_label: str,
    *,
    notes: list[dict],
    meetings: list[dict],
    knowledge: list[dict],
    repo_context: dict | None = None,
    redact_pii: bool = False,
) -> str:
    """Build a bounded Thai prompt summarizing notes, meetings, knowledge, and repo context."""
    parts: list[str] = [
        f"สรุปความคืบหน้าและงานค้างสำหรับขอบเขต: {scope_label}",
        (
            "ตอบกลับเป็น JSON เท่านั้น รูปแบบ: "
            '{"aiSummary": "สรุปภาพรวมสั้น 2-4 ประโยค", '
            '"highlights": ["ประเด็นเด่นหรือสิ่งที่ทำไปแล้ว"], '
            '"pendingTasks": ["งานค้างจาก STATE.md / ประชุม / โน้ต"], '
            '"nextActions": ["สิ่งที่ควรทำต่อเป็นลำดับถัดไป"]}'
        ),
        "",
    ]

    if notes:
        parts.append("## โน้ตล่าสุด")
        for note in notes[:10]:
            title = str(note.get("name") or note.get("title") or "Untitled")
            snippet = str(note.get("snippet") or "").strip()
            if snippet:
                parts.append(f"- {title}: {snippet[:600]}")
            else:
                parts.append(f"- {title}")
        parts.append("")

    if meetings:
        parts.append("## ประชุมที่ยืนยันแล้ว")
        for mtg in meetings[:8]:
            title = str(mtg.get("title") or "ประชุม")
            date_str = str(mtg.get("date") or "")
            summary = str(mtg.get("summary") or "").strip()[:600]
            parts.append(f"- [{date_str}] {title}: {summary or '(ไม่มีสรุป)'}")
            for act in (mtg.get("actionItems") or [])[:5]:
                if isinstance(act, dict) and not act.get("done"):
                    parts.append(f"  * งานค้าง: {act.get('text', '')}")
        parts.append("")

    if knowledge:
        parts.append("## ความรู้ที่บันทึกไว้")
        for item in knowledge[:8]:
            title = str(item.get("title") or "")
            summary = str(item.get("summary") or item.get("reason") or "").strip()[:400]
            parts.append(f"- {title}: {summary}" if summary else f"- {title}")
        parts.append("")

    repos = (repo_context or {}).get("repos") if isinstance(repo_context, dict) else None
    if isinstance(repos, list) and repos:
        parts.append("## โฟลเดอร์งานที่เชื่อมไว้ (Repo & Docs)")
        for repo in repos:
            if not isinstance(repo, dict):
                continue
            rpath = str(repo.get("path") or "")
            if not repo.get("exists", True):
                parts.append(f"- {rpath}: (ไม่พบโฟลเดอร์)")
                continue
            branch = str(repo.get("branch") or "")
            commits = repo.get("commits") or []
            parts.append(
                f"- โฟลเดอร์ `{rpath}` (branch: {branch or 'n/a'}, "
                f"commits ล่าสุด {len(commits)}):"
            )
            for c in commits[:30]:
                if isinstance(c, dict):
                    parts.append(
                        f"  * {c.get('hash', '')} ({c.get('date', '')}) {c.get('subject', '')}"
                    )
            docs = repo.get("docs") or {}
            if isinstance(docs, dict):
                for doc_name in ("STATE.md", "AGENTS.md", "README.md"):
                    doc_text = str(docs.get(doc_name) or "").strip()
                    if doc_text:
                        parts.append(f"  [{doc_name}]\n{doc_text[:2500]}")
        parts.append("")

    prompt = "\n".join(parts).strip()
    if redact_pii:
        prompt = privacy.redact_pii(prompt)
    return prompt


def parse_insights_json(raw: str) -> dict:
    """Parse structured AI Insights JSON with graceful plain-text fallback."""
    cleaned = (raw or "").strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, flags=re.DOTALL)
    candidate = fenced.group(1) if fenced else cleaned
    parsed: dict | None = None
    try:
        obj = json.loads(candidate)
        if isinstance(obj, dict):
            parsed = obj
    except ValueError:
        brace_match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if brace_match:
            try:
                obj = json.loads(brace_match.group(0))
                if isinstance(obj, dict):
                    parsed = obj
            except ValueError:
                parsed = None

    if parsed is not None:
        return {
            "aiSummary": str(parsed.get("aiSummary") or parsed.get("summary") or "").strip(),
            "highlights": _normalize_str_list(parsed.get("highlights")),
            "pendingTasks": _normalize_str_list(parsed.get("pendingTasks")),
            "nextActions": _normalize_str_list(parsed.get("nextActions")),
        }

    return {
        "aiSummary": cleaned[:2000],
        "highlights": [],
        "pendingTasks": [],
        "nextActions": [],
    }


def summarize_insights(
    scope_label: str,
    *,
    notes: list[dict],
    meetings: list[dict],
    knowledge: list[dict],
    repo_context: dict | None = None,
    provider: str = "lms",
    model: str | None = None,
    effort: str | None = None,
    redact_pii: bool = True,
) -> dict:
    """Summarize scope progress with the primary AI provider (no silent fallback)."""
    chosen_provider = (provider or "lms").strip().lower()
    is_cloud = privacy.is_cloud_provider(chosen_provider)
    safe_meetings, _ = privacy.filter_meetings_for_provider(
        meetings, provider=chosen_provider, allow_local_only=False
    )
    prompt = build_insights_prompt(
        scope_label,
        notes=notes,
        meetings=safe_meetings,
        knowledge=knowledge,
        repo_context=repo_context,
        redact_pii=is_cloud and redact_pii,
    )
    if not is_cloud:
        raw, used_model = call_lmstudio(prompt, model=model or None)
    else:
        raw, used_model = call_cli(
            chosen_provider,
            prompt,
            model=model or None,
            effort=effort or None,
        )
    parsed = parse_insights_json(raw)
    return {
        **parsed,
        "provider": chosen_provider,
        "usedModel": used_model,
    }
