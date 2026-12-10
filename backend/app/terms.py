"""Rule-based replacement of Thai-script technical terms with English spelling (no LLM)."""

from __future__ import annotations

import re
from collections.abc import Iterable

# Canonical term -> list of (Thai-script alias, rule name or "always").
ALIASES: dict[str, list[tuple[str, str]]] = {
    "prompt": [("พร้อม", "prompt")],
    "Claude": [("คลอด", "claude"), ("เคลาด์", "always"), ("คล้อด", "always")],
    "JSON": [("เจสัน", "always"), ("เจซัน", "always")],
    "Merlin": [
        ("เมอลิน", "always"),
        ("เมอริน", "always"),
        ("เมอร์ลิน", "always"),
        ("เมือลิน", "always"),
        ("มือลิน", "always"),
    ],
    "template": [("เทมเพลต", "always"), ("เทมเพลท", "always")],
    "dashboard": [("แดชบอร์ด", "always"), ("แดสบอร์ต", "always"), ("แดชบอร์ต", "always")],
    "section": [("เซกชั่น", "always"), ("เซ็กชั่น", "always"), ("สิกชั่น", "always")],
    "timeout": [("ทามเอาท์", "always"), ("ไทม์เอาท์", "always")],
    "codebook": [("โค้ดบุ๊ก", "always"), ("คอร์ดบุก", "always"), ("ควดบุก", "always")],
    "AI": [("อาย", "ai")],
}

# Context markers: (tech_before, tech_after, thai_before, thai_after).
RULES: dict[str, tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...], tuple[str, ...]]] = {
    "prompt": (
        ("ตัว", "ลด", "แก้", "ปรับ", "เอา", "อ่าน", "เขียน", "ใส่", "ส่ง", "ได้", "เป็น", "ของ", "ที่"),
        ("มัน", "ใหม่", "ล่าสุด", "ลง", "อย่างเดียว", "ของ"),
        ("ความ", "ไม่", "ยัง", "เตรียม", "ก็"),
        ("กัน", "กับ", "แล้ว", "ไหม", "มั้ย", "หรือ", "จะ", "ใช้", "เพรียง", "ด้วย", "สำหรับ", "ทั้ง"),
    ),
    "claude": (
        ("ให้", "จาก", "ตัว", "ใช้", "กับ", "ผ่าน", "ของ"),
        ("มัน", "อ่าน", "เจน", "CLI", "Code"),
        ("ทำ", "การ", "ช่วง", "หลัง", "ก่อน", "ใกล้"),
        ("ลูก", "บุตร", "ออก", "ก่อนกำหนด"),
    ),
    "ai": (
        ("ใช้", "ให้", "ตัว", "การใช้", "เรื่อง"),
        ("มัน", "ใน", "ช่วย"),
        ("ขี้", "น่า", "ความ", "รู้สึก", "ไม่"),
        ("มาก", "จัง", "จริง", "เขา", "ที่สุด"),
    ),
}

_EN_WORD_RE = re.compile(r"[A-Za-z][A-Za-z0-9_-]*(?:\.[A-Za-z0-9_-]+)*")


def glossary_from_text(text: str) -> set[str]:
    """Extract lowercase English technical words (>=2 chars) from text such as slide OCR."""
    return {m.lower() for m in _EN_WORD_RE.findall(text or "") if len(m) >= 2}


def _context_ok(text: str, start: int, end: int, rule: str) -> bool:
    tech_before, tech_after, thai_before, thai_after = RULES[rule]
    before, after = text[:start].rstrip(), text[end:].lstrip()
    if any(before.endswith(w) for w in thai_before) or any(after.startswith(w) for w in thai_after):
        return False
    return any(before.endswith(w) for w in tech_before) or any(
        after.startswith(w) for w in tech_after
    )


def fix_line(text: str, glossary: set[str]) -> tuple[str, list[str]]:
    """Replace Thai-script technical terms in one line using only terms present in glossary."""
    edits: list[str] = []
    for term, aliases in ALIASES.items():
        if term.lower() not in glossary:
            continue
        for alias, rule in aliases:
            out: list[str] = []
            pos = 0
            for m in re.finditer(re.escape(alias), text):
                if m.start() > 0 and text[m.start() - 1] in "เแโไใ":
                    continue
                if rule != "always" and not _context_ok(text, m.start(), m.end(), rule):
                    continue
                out.append(text[pos : m.start()])
                out.append(f" {term} ")
                pos = m.end()
                edits.append(f"{text[max(0, m.start() - 8) : m.end() + 8]} -> {term}")
            if out:
                text = re.sub(r" {2,}", " ", "".join(out) + text[pos:]).strip()
    return text, edits


def fix_segments(segments: list[dict], glossary: Iterable[str]) -> tuple[list[dict], int]:
    """Apply fix_line across transcript segments and preserve original ASR text in asrText."""
    glossary_set = {str(w).strip().lower() for w in glossary if str(w).strip()}
    if not glossary_set:
        return [dict(seg) for seg in segments], 0

    updated: list[dict] = []
    total_edits = 0
    for seg in segments:
        raw_text = str(seg.get("text") or "")
        fixed_text, edits = fix_line(raw_text, glossary_set)
        if edits:
            item = dict(seg)
            if not item.get("asrText"):
                item["asrText"] = raw_text
            item["text"] = fixed_text
            updated.append(item)
            total_edits += len(edits)
        else:
            updated.append(dict(seg))
    return updated, total_edits
