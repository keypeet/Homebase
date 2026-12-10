"""Knowledge Hub URL/YouTube/file extraction and 2-tier AI summarization."""

from __future__ import annotations

import hashlib
import html
import ipaddress
import json
import re
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path

from . import ocr, privacy, summarize

ITEM_PROMPT_VERSION = "knowledge-item-v1"
DIGEST_PROMPT_VERSION = "knowledge-digest-v1"
MAX_FETCH_BYTES = 2 * 1024 * 1024
MAX_CONTENT_CHARS = 16_000
MAX_TEXT_FILE_CHARS = 32_000
USER_AGENT = "PlainMark/2.0 (+local-knowledge-hub)"
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
YOUTUBE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{6,20}$")
SKIP_TAGS = {"script", "style", "noscript", "svg", "nav", "footer", "aside"}
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
TEXT_EXTS = {".md", ".txt"}


def detect_source_type(url: str = "", filename: str = "") -> str:
    """Detect knowledge source type from URL and/or uploaded filename."""
    fname = (filename or "").strip().lower()
    if fname:
        ext = Path(fname).suffix.lower()
        if ext == ".pdf":
            return "pdf"
        if ext in IMAGE_EXTS:
            return "image"
        if ext in TEXT_EXTS:
            return "note"

    raw_url = (url or "").strip()
    if not raw_url:
        return "note"

    parsed = urllib.parse.urlparse(raw_url)
    host = (parsed.hostname or "").lower()
    path = (parsed.path or "").lower()

    if host in {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be", "music.youtube.com"}:
        return "youtube"
    if host in {"github.com", "www.github.com", "gist.github.com", "raw.githubusercontent.com"}:
        return "github"
    if path.endswith(".pdf"):
        return "pdf"
    if any(path.endswith(ext) for ext in IMAGE_EXTS):
        return "image"
    if any(path.endswith(ext) for ext in TEXT_EXTS):
        return "note"
    return "web"


def _validate_public_http_url(url: str) -> str:
    """Allow only public http/https URLs; reject local, loopback, and private network targets."""
    cleaned = (url or "").strip()
    if not cleaned:
        raise ValueError("URL is empty")
    parsed = urllib.parse.urlparse(cleaned)
    scheme = (parsed.scheme or "").lower()
    if scheme not in {"http", "https"}:
        raise ValueError(f"Unsupported URL scheme: {scheme or 'none'}")
    host = (parsed.hostname or "").strip().lower()
    if not host:
        raise ValueError("URL must include a hostname")
    if host in {"localhost", "localhost.localdomain"} or host.endswith((".localhost", ".local")):
        raise ValueError("Localhost URLs are not allowed")

    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if ip is not None:
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_unspecified
            or ip.is_reserved
            or ip.is_multicast
        ):
            raise ValueError(f"Private or loopback IP URL is not allowed: {host}")
    return cleaned


def _http_get_bytes(
    url: str, *, timeout: int = 15, max_bytes: int = MAX_FETCH_BYTES
) -> tuple[bytes, str]:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/json,text/plain;q=0.9,*/*;q=0.5",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        content_type = str(resp.headers.get("Content-Type") or "")
        data = resp.read(max_bytes + 1)
    if len(data) > max_bytes:
        data = data[:max_bytes]
    return data, content_type


def _decode_bytes(raw: bytes, content_type: str = "") -> str:
    m = re.search(r"charset=([A-Za-z0-9_.-]+)", content_type, re.IGNORECASE)
    if m:
        try:
            return raw.decode(m.group(1), errors="replace")
        except LookupError:
            pass
    return raw.decode("utf-8", errors="replace")


class _ReadableHTMLParser(HTMLParser):
    """Lightweight stdlib HTML text and metadata extractor."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title = ""
        self.og_title = ""
        self.description = ""
        self.og_description = ""
        self._in_title = False
        self._title_parts: list[str] = []
        self._skip_depth = 0
        self._body_parts: list[str] = []
        self._block_tags = {
            "p",
            "div",
            "section",
            "article",
            "li",
            "h1",
            "h2",
            "h3",
            "h4",
            "br",
            "tr",
        }

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        low = tag.lower()
        if low in SKIP_TAGS:
            self._skip_depth += 1
            return
        if low == "title" and self._skip_depth == 0:
            self._in_title = True
            return
        if low == "meta":
            attr_map = {k.lower(): (v or "").strip() for k, v in attrs if k}
            name = attr_map.get("name", "").lower()
            prop = attr_map.get("property", "").lower()
            content = attr_map.get("content", "")
            if content:
                if prop == "og:title" and not self.og_title:
                    self.og_title = content
                elif prop == "og:description" and not self.og_description:
                    self.og_description = content
                elif name == "description" and not self.description:
                    self.description = content
        if self._skip_depth == 0 and low in self._block_tags:
            self._body_parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        low = tag.lower()
        if low in SKIP_TAGS:
            if self._skip_depth > 0:
                self._skip_depth -= 1
            return
        if low == "title" and self._in_title:
            self._in_title = False
            self.title = re.sub(r"\s+", " ", "".join(self._title_parts)).strip()
            return
        if self._skip_depth == 0 and low in self._block_tags:
            self._body_parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._skip_depth > 0:
            return
        if self._in_title:
            self._title_parts.append(data)
            return
        self._body_parts.append(data)

    def extracted_text(self) -> str:
        raw = "".join(self._body_parts)
        lines = [re.sub(r"[ \t]+", " ", line).strip() for line in raw.splitlines()]
        cleaned = "\n".join(line for line in lines if line)
        return cleaned[:MAX_CONTENT_CHARS]


def extract_youtube_video_id(url: str) -> str:
    """Extract YouTube video id from watch, short, shorts, or embed URLs."""
    parsed = urllib.parse.urlparse((url or "").strip())
    host = (parsed.hostname or "").lower()
    path = (parsed.path or "").strip("/")
    if host == "youtu.be" and path:
        vid = path.split("/")[0]
        if YOUTUBE_ID_RE.match(vid):
            return vid
    qs = urllib.parse.parse_qs(parsed.query)
    if "v" in qs and qs["v"]:
        vid = qs["v"][0].strip()
        if YOUTUBE_ID_RE.match(vid):
            return vid
    parts = [p for p in path.split("/") if p]
    if len(parts) >= 2 and parts[0] in {"shorts", "embed", "live"}:
        vid = parts[1]
        if YOUTUBE_ID_RE.match(vid):
            return vid
    return ""


def _parse_caption_tracks(watch_html: str) -> list[dict]:
    m = re.search(r'"captionTracks"\s*:\s*(\[[^\]]*\])', watch_html)
    if not m:
        return []
    try:
        tracks = json.loads(m.group(1))
    except json.JSONDecodeError:
        return []
    return [t for t in tracks if isinstance(t, dict) and t.get("baseUrl")]


def _pick_caption_track(tracks: list[dict]) -> dict | None:
    if not tracks:
        return None
    for lang in ("th", "en"):
        for track in tracks:
            code = str(track.get("languageCode") or "").lower()
            if code == lang or code.startswith(f"{lang}-"):
                return track
    return tracks[0]


def _parse_caption_xml(xml_text: str) -> str:
    root = ET.fromstring(xml_text)
    chunks: list[str] = []
    for elem in root.iter("text"):
        raw_txt = "".join(elem.itertext())
        cleaned = re.sub(r"\s+", " ", html.unescape(raw_txt)).strip()
        if cleaned:
            chunks.append(cleaned)
    return "\n".join(chunks)[:MAX_CONTENT_CHARS]


def _format_fetch_error(exc: Exception) -> str:
    """Format HTTP, network, or validation exceptions into clear Thai warning messages."""
    if isinstance(exc, urllib.error.HTTPError):
        code = exc.code
        if code in {401, 403}:
            return f"เว็บปฏิเสธการเข้าถึง (HTTP {code} — อาจติดล็อกอินหรือ paywall)"
        if code == 404:
            return "ไม่พบหน้าเว็บ (HTTP 404)"
        if code == 429:
            return "ถูกจำกัดคำขอชั่วคราว (HTTP 429)"
        return f"โหลดหน้าเว็บไม่สำเร็จ (HTTP {code})"
    if isinstance(exc, TimeoutError):
        return "หมดเวลาเชื่อมต่อหน้าเว็บ"
    if isinstance(exc, urllib.error.URLError):
        return f"เชื่อมต่อหน้าเว็บไม่สำเร็จ ({exc.reason})"
    if isinstance(exc, OSError):
        return f"เชื่อมต่อหน้าเว็บไม่สำเร็จ ({exc})"
    return str(exc)


def fetch_youtube_content(url: str, *, timeout: int = 15) -> dict:
    """Fetch YouTube title via oEmbed and transcript captions with clear status/reason."""
    safe_url = _validate_public_http_url(url)
    vid = extract_youtube_video_id(safe_url)
    title = ""
    description = ""
    content = ""
    oembed_err: Exception | None = None
    watch_err: Exception | None = None
    caption_err: Exception | None = None
    tracks_found = False

    oembed_url = (
        "https://www.youtube.com/oembed?url="
        + urllib.parse.quote(safe_url, safe="")
        + "&format=json"
    )
    try:
        raw, ctype = _http_get_bytes(oembed_url, timeout=timeout)
        meta = json.loads(_decode_bytes(raw, ctype))
        if isinstance(meta, dict):
            title = str(meta.get("title") or "").strip()
            author = str(meta.get("author_name") or "").strip()
            if author:
                description = f"YouTube · {author}"
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError, ValueError) as exc:
        oembed_err = exc

    watch_url = f"https://www.youtube.com/watch?v={vid}" if vid else safe_url
    try:
        raw_html, ctype = _http_get_bytes(watch_url, timeout=timeout)
        watch_html = _decode_bytes(raw_html, ctype)
        if not title:
            parser = _ReadableHTMLParser()
            parser.feed(watch_html)
            title = (parser.og_title or parser.title).strip()
        tracks = _parse_caption_tracks(watch_html)
        track = _pick_caption_track(tracks)
        if track:
            tracks_found = True
            caption_url = html.unescape(str(track.get("baseUrl") or ""))
            if caption_url:
                try:
                    _validate_public_http_url(caption_url)
                    cap_bytes, cap_ctype = _http_get_bytes(caption_url, timeout=timeout)
                    content = _parse_caption_xml(_decode_bytes(cap_bytes, cap_ctype))
                except (
                    urllib.error.URLError,
                    TimeoutError,
                    OSError,
                    ET.ParseError,
                    ValueError,
                ) as exc:
                    caption_err = exc
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        watch_err = exc

    fetch_status = "ok"
    fetch_error = ""
    if content:
        fetch_status = "ok"
    elif not title and oembed_err is not None and watch_err is not None:
        fetch_status = "failed"
        fetch_error = f"โหลดข้อมูลคลิป YouTube ไม่สำเร็จ ({_format_fetch_error(watch_err)})"
    elif watch_err is not None:
        fetch_status = "partial"
        fetch_error = (
            f"ดึงหน้าคลิป YouTube เพื่อหาซับไม่สำเร็จ ({_format_fetch_error(watch_err)})"
        )
    elif caption_err is not None:
        fetch_status = "partial"
        fetch_error = f"ดึงซับไตเติล YouTube ไม่สำเร็จ ({_format_fetch_error(caption_err)})"
    elif not tracks_found:
        fetch_status = "partial"
        fetch_error = "ไม่พบซับไตเติล/คำบรรยายอัตโนมัติในคลิปนี้ (เก็บได้เฉพาะชื่อคลิป)"
    else:
        fetch_status = "partial"
        fetch_error = "ไฟล์ซับไตเติลของคลิปนี้ว่างเปล่า (เก็บได้เฉพาะชื่อคลิป)"

    return {
        "title": title or safe_url,
        "description": description,
        "content": content,
        "sourceType": "youtube",
        "fetchStatus": fetch_status,
        "fetchError": fetch_error,
    }


def fetch_url_content(url: str, *, timeout: int = 15) -> dict:
    """Fetch public web page or YouTube metadata and readable text content."""
    safe_url = _validate_public_http_url(url)
    source_type = detect_source_type(safe_url)
    if source_type == "youtube":
        return fetch_youtube_content(safe_url, timeout=timeout)

    raw, content_type = _http_get_bytes(safe_url, timeout=timeout)
    text = _decode_bytes(raw, content_type)
    lower_ct = content_type.lower()

    if "text/plain" in lower_ct or "text/markdown" in lower_ct:
        cleaned = text.strip()[:MAX_CONTENT_CHARS]
        first_line = next(
            (ln.lstrip("# ").strip() for ln in cleaned.splitlines() if ln.strip()), ""
        )
        status = "ok" if cleaned else "empty"
        err = "" if cleaned else "ไฟล์ข้อความจากลิงก์นี้ว่างเปล่า"
        return {
            "title": first_line[:120] or safe_url,
            "description": "",
            "content": cleaned,
            "sourceType": source_type,
            "fetchStatus": status,
            "fetchError": err,
        }

    parser = _ReadableHTMLParser()
    parser.feed(text)
    title = (parser.og_title or parser.title or safe_url).strip()
    description = (parser.og_description or parser.description).strip()
    body = parser.extracted_text()
    if description and description not in body:
        body = f"{description}\n\n{body}".strip()[:MAX_CONTENT_CHARS]

    if not body or (len(body.strip()) < 20 and not description):
        return {
            "title": title,
            "description": description,
            "content": body,
            "sourceType": source_type,
            "fetchStatus": "empty",
            "fetchError": (
                "หน้าเว็บนี้ไม่มีข้อความที่อ่านได้โดยตรง (อาจต้องรัน JavaScript หรือติดล็อกอิน)"
            ),
        }

    return {
        "title": title,
        "description": description,
        "content": body,
        "sourceType": source_type,
        "fetchStatus": "ok",
        "fetchError": "",
    }


def extract_file_content(file_path: Path, filename: str) -> tuple[str, str, str, str]:
    """Extract text, sourceType, fetchStatus, and fetchError from an uploaded file."""
    source_type = detect_source_type("", filename)
    ext = Path(filename).suffix.lower()
    if ext in TEXT_EXTS:
        text = file_path.read_text(encoding="utf-8", errors="replace")[:MAX_TEXT_FILE_CHARS].strip()
        if not text:
            return "", "note", "empty", "ไฟล์ข้อความว่างเปล่า"
        return text, "note", "ok", ""
    if ext in IMAGE_EXTS:
        try:
            text = ocr.read_png(file_path.read_bytes()).strip()
        except ocr.OcrUnavailable as exc:
            return "", "image", "failed", f"โมเดล OCR ยังไม่พร้อมใช้งาน ({exc})"
        except (ValueError, OSError) as exc:
            return "", "image", "failed", f"อ่านไฟล์ภาพไม่สำเร็จ ({exc})"
        if not text:
            return (
                "",
                "image",
                "empty",
                "ไม่พบตัวหนังสือในภาพนี้ (เช่น ภาพกราฟหรือรูปถ่าย)",
            )
        return text, "image", "ok", ""
    if ext == ".pdf":
        try:
            from pypdf import PdfReader

            reader = PdfReader(str(file_path))
            if reader.is_encrypted:
                return (
                    "",
                    "pdf",
                    "failed",
                    "ไฟล์ PDF ติดรหัสผ่าน ไม่สามารถอ่านข้อความได้",
                )
            pages = [(page.extract_text() or "").strip() for page in reader.pages]
            text = "\n\n".join(p for p in pages if p).strip()[:MAX_TEXT_FILE_CHARS]
        except Exception as exc:
            return "", "pdf", "failed", f"อ่านไฟล์ PDF ไม่สำเร็จ ({exc})"
        if not text:
            return (
                "",
                "pdf",
                "empty",
                "ไม่พบข้อความในไฟล์ PDF นี้ (อาจเป็นไฟล์สแกนภาพ ซึ่งรุ่นต้นแบบยังไม่รัน OCR หน้า PDF)",
            )
        return text, "pdf", "ok", ""
    return "", source_type, "empty", "ไม่รองรับการอ่านข้อความจากไฟล์นามสกุลนี้"


def _strip_json_fences(raw: str) -> str:
    body = (raw or "").strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", body, re.S)
    if m:
        return m.group(1).strip()
    return body


def parse_item_summary_json(raw: str, valid_slugs: set[str]) -> dict:
    """Parse Tier-1 beginner-friendly JSON response with safe plain-text fallback."""
    body = _strip_json_fences(raw)
    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        fallback = (raw or "").strip()
        return {
            "summary": fallback,
            "whatIsIt": fallback,
            "keyPoints": [],
            "howToApply": "",
            "tags": [],
            "suggestedProject": "",
        }
    if not isinstance(data, dict):
        fallback = (raw or "").strip()
        return {
            "summary": fallback,
            "whatIsIt": fallback,
            "keyPoints": [],
            "howToApply": "",
            "tags": [],
            "suggestedProject": "",
        }

    key_points = [
        str(p).strip()
        for p in (data.get("keyPoints") if isinstance(data.get("keyPoints"), list) else [])
        if str(p).strip()
    ][:6]
    tags = [
        str(t).strip().lstrip("#")
        for t in (data.get("tags") if isinstance(data.get("tags"), list) else [])
        if str(t).strip()
    ][:8]
    suggested = str(data.get("suggestedProject") or "").strip()
    if suggested not in valid_slugs:
        suggested = ""
    what_is_it = str(data.get("whatIsIt") or "").strip()
    how_to_apply = str(data.get("howToApply") or "").strip()
    summary = str(data.get("summary") or "").strip() or what_is_it

    return {
        "summary": summary,
        "whatIsIt": what_is_it,
        "keyPoints": key_points,
        "howToApply": how_to_apply,
        "tags": tags,
        "suggestedProject": suggested,
    }


def _item_source_hash(item: dict) -> str:
    h = hashlib.sha256()
    for field in ("title", "url", "reason", "content", "summary"):
        h.update(b"\n")
        h.update(str(item.get(field) or "").encode("utf-8"))
    return h.hexdigest()


def _invoke_ai(
    prompt: str,
    *,
    provider: str,
    model: str,
    effort: str = "medium",
) -> tuple[str, str]:
    if not privacy.is_cloud_provider(provider):
        return summarize.call_lmstudio(prompt, model=model)
    return summarize.call_cli(provider, prompt, model=model, effort=effort)


def summarize_knowledge_item(
    item: dict,
    project_slugs: list[str],
    *,
    provider: str = "lms",
    model: str = "",
    effort: str = "medium",
) -> dict:
    """Summarize a knowledge item into a beginner-friendly 3-part Thai explanation."""
    slugs_list = [s.strip() for s in project_slugs if s and s.strip()]
    slugs_hint = ", ".join(slugs_list) if slugs_list else "(ไม่มี)"
    title = str(item.get("title") or "ความรู้").strip()
    url = str(item.get("url") or "").strip()
    reason = str(item.get("reason") or "").strip()
    content = str(item.get("content") or item.get("summary") or "").strip()[:10_000]

    parts = [f"หัวข้อ: {title}"]
    if url:
        parts.append(f"URL: {url}")
    if reason:
        parts.append(f"เหตุผลที่ผู้ใช้บันทึกไว้: {reason}")
    if content:
        parts.append(f"เนื้อหา:\n{content}")
    parts.append(f"รายชื่อโปรเจคที่มีในระบบ: {slugs_hint}")
    body = "\n\n".join(parts)

    prompt = (
        "สรุปความรู้ต่อไปนี้เป็นภาษาไทยที่เข้าใจง่ายสำหรับคนที่ยังไม่มีพื้นฐาน ไม่ใช้ศัพท์เทคนิคเกินจำเป็น\n"
        "ตอบกลับเป็น JSON object เดียวเท่านั้น (ไม่ต้องมีคำอธิบายนอก JSON) ตามรูปแบบ:\n"
        '{"summary": "สรุปสั้น 1-2 ประโยค", '
        '"whatIsIt": "คืออะไร อธิบายง่าย ๆ สำหรับคนไม่มีพื้นฐาน", '
        '"keyPoints": ["ประเด็นสำคัญ 1", "ประเด็นสำคัญ 2"], '
        '"howToApply": "เอาไปใช้กับงานเราได้ยังไง", '
        '"tags": ["tag1", "tag2"], '
        '"suggestedProject": "เลือก 1 slug จากรายชื่อโปรเจคที่มี หรือใส่ค่าว่าง"}\n\n'
        + body
    )

    raw, used_model = _invoke_ai(prompt, provider=provider, model=model, effort=effort)
    parsed = parse_item_summary_json(raw, set(slugs_list))
    return {
        **parsed,
        "provenance": {
            "provider": provider,
            "model": used_model,
            "effort": effort,
            "prompt_version": ITEM_PROMPT_VERSION,
            "generated_at": datetime.now().isoformat(timespec="seconds"),
            "source_hash": _item_source_hash(item),
        },
    }


def parse_digest_json(raw: str, items: list[dict]) -> dict:
    """Parse Tier-2 daily digest JSON output with safe fallback."""
    body = _strip_json_fences(raw)
    fallback_headline = f"บันทึกความรู้ทั้งหมด {len(items)} เรื่อง"
    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        return {
            "interestHeadline": fallback_headline,
            "digestMarkdown": (raw or "").strip(),
            "interestSignals": [],
        }
    if not isinstance(data, dict):
        return {
            "interestHeadline": fallback_headline,
            "digestMarkdown": (raw or "").strip(),
            "interestSignals": [],
        }
    headline = str(data.get("interestHeadline") or "").strip() or fallback_headline
    digest_md = str(data.get("digestMarkdown") or "").strip()
    signals = [
        str(s).strip()
        for s in (
            data.get("interestSignals") if isinstance(data.get("interestSignals"), list) else []
        )
        if str(s).strip()
    ][:10]
    return {
        "interestHeadline": headline,
        "digestMarkdown": digest_md,
        "interestSignals": signals,
    }


def render_digest_markdown(
    date_str: str,
    digest: dict,
    items: list[dict],
    provenance: dict,
) -> str:
    """Render a standalone Daily Knowledge Digest markdown file."""
    prov_line = (
        f"> **Provenance:** `{provenance.get('provider')}` / `{provenance.get('model')}`"
        f" · `{provenance.get('generated_at')}`"
    )
    lines = [
        f"# Daily Knowledge Digest — {date_str}",
        "",
        f"> **วันนี้สนใจเรื่องอะไรบ้าง:** {digest.get('interestHeadline') or ''}",
        prov_line,
        "",
    ]
    signals = digest.get("interestSignals") or []
    if signals:
        lines.append("**Interest Signals:** " + ", ".join(f"`{s}`" for s in signals))
        lines.append("")
    body = str(digest.get("digestMarkdown") or "").strip()
    if body:
        lines.append(body)
        lines.append("")
    lines.append(f"## รายการที่บันทึก ({len(items)} รายการ)")
    lines.append("")
    for item in items:
        title = str(item.get("title") or "Untitled").strip()
        url = str(item.get("url") or "").strip()
        reason = str(item.get("reason") or "").strip()
        scope = str(item.get("scope") or "general")
        suffix = f" ({reason})" if reason else ""
        link_part = f" — {url}" if url else ""
        lines.append(f"- **[{scope}]** {title}{suffix}{link_part}")
    lines.append("")
    return "\n".join(lines)


def generate_daily_digest(
    date_str: str,
    items: list[dict],
    *,
    provider: str = "lms",
    model: str = "",
    effort: str = "medium",
) -> dict:
    """Generate a Tier-2 Daily Knowledge Digest and interest signals for a given YYYY-MM-DD date."""
    if not DATE_RE.match(date_str):
        raise ValueError(f"Invalid date format (expected YYYY-MM-DD): {date_str}")
    if not items:
        raise ValueError(f"No knowledge items for {date_str}")

    h = hashlib.sha256()
    h.update(date_str.encode("utf-8"))
    item_lines: list[str] = []
    item_ids: list[str] = []
    for item in items:
        iid = str(item.get("id") or "")
        item_ids.append(iid)
        title = str(item.get("title") or "").strip()
        scope = str(item.get("scope") or "general")
        reason = str(item.get("reason") or "").strip()
        summary = str(item.get("whatIsIt") or item.get("summary") or "").strip()
        tags = ", ".join(str(t) for t in (item.get("tags") or []) if t)
        line = f"- [{scope}] {title}"
        if reason:
            line += f" | เหตุผล: {reason}"
        if tags:
            line += f" | tags: {tags}"
        if summary:
            line += f"\n  สรุป: {summary[:500]}"
        item_lines.append(line)
        h.update(b"\n")
        h.update(line.encode("utf-8"))

    prompt = (
        f"สรุปความสนใจประจำวัน {date_str} จากรายการความรู้ที่บันทึกไว้ด้านล่างเป็นภาษาไทย\n"
        "เชื่อมโยงหัวข้อที่เกี่ยวข้องข้ามโปรเจคและสกัดสัญญาณความสนใจหลัก\n"
        "ตอบกลับเป็น JSON object เดียวเท่านั้น ตามรูปแบบ:\n"
        '{"interestHeadline": "วันนี้สนใจเรื่องอะไรบ้าง (1 ประโยคกระชับ)", '
        '"digestMarkdown": "สรุปเชื่อมโยงหัวข้อที่สนใจวันนี้เป็น Markdown", '
        '"interestSignals": ["topic1", "topic2"]}\n\n'
        + "\n".join(item_lines)
    )

    raw, used_model = _invoke_ai(prompt, provider=provider, model=model, effort=effort)
    parsed = parse_digest_json(raw, items)
    provenance = {
        "provider": provider,
        "model": used_model,
        "effort": effort,
        "prompt_version": DIGEST_PROMPT_VERSION,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "source_hash": h.hexdigest(),
    }
    full_md = render_digest_markdown(date_str, parsed, items, provenance)
    return {
        "date": date_str,
        "interestHeadline": parsed["interestHeadline"],
        "digestMarkdown": full_md,
        "digestBody": parsed["digestMarkdown"],
        "interestSignals": parsed["interestSignals"],
        "itemCount": len(items),
        "itemIds": item_ids,
        "provenance": provenance,
    }
