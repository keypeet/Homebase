"""Local-default meeting summarizer (LM Studio or optional Local CLIs) with privacy gate."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import urllib.error
import urllib.request
from datetime import datetime

from . import privacy

PROMPT_VERSION = "meeting-summary-v1"
LMSTUDIO_CHAT_URL = os.environ.get(
    "PLAINMARK_LMSTUDIO_URL", "http://127.0.0.1:1234/v1/chat/completions"
)
CLI_SPECS: dict[str, list[str]] = {
    "claude": ["claude", "-p"],
    "gemini": ["gemini", "-p"],
    "codex": ["codex", "exec", "-"],
    "grok": ["grok", "-p"],
    "opencode": ["opencode", "run"],
}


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


def call_cli(
    provider: str,
    prompt: str,
    *,
    model: str | None = None,
    timeout: int = 300,
) -> tuple[str, str]:
    """Invoke a configured local CLI provider and return (stdout, used_model)."""
    key = provider.strip().lower()
    spec = CLI_SPECS.get(key)
    if not spec:
        raise SummarizeUnavailable(f"Unsupported CLI provider: {provider}")
    exe = shutil.which(spec[0])
    if not exe:
        raise SummarizeUnavailable(f"CLI not installed: {spec[0]}")
    cmd = [exe, *spec[1:]]
    try:
        proc = subprocess.run(
            cmd,
            input=prompt,
            text=True,
            capture_output=True,
            encoding="utf-8",
            timeout=timeout,
            check=False,
        )
    except (subprocess.TimeoutExpired, OSError) as exc:
        raise SummarizeUnavailable(f"CLI {key} failed: {exc}") from exc
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        raise SummarizeUnavailable(f"CLI {key} exited with {proc.returncode}: {detail}")
    return proc.stdout.strip(), (model or "").strip() or key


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
        raw, used_model = call_cli(provider, prompt, model=model)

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
