"""Knowledge Hub unit and API tests (URL/YouTube/file capture, 2-tier AI summary, digests)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import knowledge, ocr, summarize
from app.main import create_app


class _FakeHttpResponse:
    def __init__(self, body: bytes, content_type: str = "text/html; charset=utf-8") -> None:
        self._body = body
        self.headers = {"Content-Type": content_type}

    def read(self, n: int = -1) -> bytes:
        return self._body if n < 0 else self._body[:n]

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False


def test_detect_source_type_and_url_validation() -> None:
    assert knowledge.detect_source_type("https://youtu.be/dQw4w9WgXcQ") == "youtube"
    assert knowledge.detect_source_type("https://github.com/keypeet/PlainMark") == "github"
    assert knowledge.detect_source_type("https://example.com/spec.pdf") == "pdf"
    assert knowledge.detect_source_type("", "diagram.PNG") == "image"
    assert knowledge.detect_source_type("", "notes.md") == "note"
    assert knowledge.detect_source_type("https://example.com/article") == "web"

    assert knowledge._validate_public_http_url("https://example.com/a") == "https://example.com/a"
    for bad in (
        "file:///etc/passwd",
        "http://localhost:8000/test",
        "http://127.0.0.1:4985/api/health",
        "http://192.168.1.10/admin",
        "http://10.0.0.1/",
    ):
        with pytest.raises(ValueError):
            knowledge._validate_public_http_url(bad)


def test_fetch_url_and_youtube_content_with_mocked_http(monkeypatch: pytest.MonkeyPatch) -> None:
    html_page = (
        b"<html><head><title>Ignored Title</title>"
        b'<meta property="og:title" content="OpenVINO Guide">'
        b'<meta name="description" content="Run AI locally on Arc GPU."></head>'
        b"<body><nav>Menu</nav><script>var x=1;</script>"
        b"<article><h1>OpenVINO Guide</h1><p>Fast local inference.</p></article>"
        b"<footer>Copyright</footer></body></html>"
    )

    def fake_urlopen(req, timeout=15):
        url = req.full_url if hasattr(req, "full_url") else str(req)
        if "youtube.com/oembed" in url:
            payload = json.dumps({"title": "คลิปสอน FastAPI", "author_name": "DevChannel"}).encode()
            return _FakeHttpResponse(payload, "application/json")
        if "youtube.com/watch" in url:
            tracks = [{"languageCode": "th", "baseUrl": "https://example.com/timedtext?lang=th"}]
            watch_html = (
                f'<script>var ytInitialPlayerResponse = '
                f'{{"captionTracks":{json.dumps(tracks)}}};</script>'
            )
            return _FakeHttpResponse(watch_html.encode("utf-8"))
        if "example.com/timedtext" in url:
            xml = (
                '<transcript><text start="0" dur="2">สวัสดีครับ &amp; ยินดีต้อนรับ</text>'
                '<text start="2">เรียน FastAPI</text></transcript>'
            )
            return _FakeHttpResponse(xml.encode("utf-8"), "text/xml")
        return _FakeHttpResponse(html_page)

    monkeypatch.setattr(knowledge.urllib.request, "urlopen", fake_urlopen)

    web = knowledge.fetch_url_content("https://example.com/openvino")
    assert web["sourceType"] == "web"
    assert web["title"] == "OpenVINO Guide"
    assert "Fast local inference." in web["content"]
    assert "var x=1" not in web["content"]
    assert "Menu" not in web["content"]

    yt = knowledge.fetch_url_content("https://www.youtube.com/watch?v=abc12345")
    assert yt["sourceType"] == "youtube"
    assert yt["title"] == "คลิปสอน FastAPI"
    assert "สวัสดีครับ & ยินดีต้อนรับ" in yt["content"]
    assert "เรียน FastAPI" in yt["content"]


def test_knowledge_capture_upload_summarize_and_digest_api(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = create_app(data_root=tmp_path)
    client = TestClient(app)

    # Create project to test suggestedProject validation and asset move
    client.post("/api/projects", json={"name": "PlainMark"})

    monkeypatch.setattr(
        knowledge,
        "fetch_url_content",
        lambda url, timeout=15: {
            "title": "Local RAG Patterns",
            "description": "Offline RAG notes",
            "content": "RAG keeps documents local and indexed via FTS5.",
            "sourceType": "web",
        },
    )

    captured = client.post(
        "/api/knowledge/capture",
        json={
            "scope": "general",
            "url": "https://example.com/rag",
            "reason": "ไอเดียต่อยอด",
            "date": "2026-12-03",
            "fetchUrl": True,
            "summarize": False,
        },
    )
    assert captured.status_code == 200
    item = captured.json()
    assert item["title"] == "Local RAG Patterns"
    assert item["fetchStatus"] == "ok"
    assert "indexed via FTS5" in item["content"]
    item_id = item["id"]

    # Mock LM Studio for Tier-1 item summary (including an invalid project fallback test)
    def fake_lmstudio(
        prompt: str, *, model: str | None = None, url: str | None = None, timeout: int = 300
    ):
        return (
            json.dumps(
                {
                    "summary": "สรุปสั้น RAG ออฟไลน์",
                    "whatIsIt": "วิธีค้นหาข้อมูลส่วนตัวก่อนตอบ",
                    "keyPoints": ["เก็บไฟล์ในเครื่อง", "ใช้ FTS5 ช่วยค้น"],
                    "howToApply": "นำมาต่อกับ Knowledge Hub ของ PlainMark",
                    "tags": ["rag", "offline"],
                    "suggestedProject": "PlainMark",
                },
                ensure_ascii=False,
            ),
            "qwen3-local",
        )

    monkeypatch.setattr(summarize, "call_lmstudio", fake_lmstudio)

    summarized = client.post(f"/api/knowledge/{item_id}/summarize", json={})
    assert summarized.status_code == 200
    s_data = summarized.json()
    assert s_data["whatIsIt"] == "วิธีค้นหาข้อมูลส่วนตัวก่อนตอบ"
    assert s_data["keyPoints"] == ["เก็บไฟล์ในเครื่อง", "ใช้ FTS5 ช่วยค้น"]
    assert s_data["howToApply"] == "นำมาต่อกับ Knowledge Hub ของ PlainMark"
    assert s_data["tags"] == ["rag", "offline"]
    assert s_data["suggestedProject"] == "PlainMark"
    assert s_data["provenance"]["model"] == "qwen3-local"
    assert s_data["provenance"]["prompt_version"] == "knowledge-item-v1"

    # Tier-1 503 when LM Studio is unavailable
    def fail_lmstudio(*_args, **_kwargs):
        raise summarize.SummarizeUnavailable("LM Studio offline")

    monkeypatch.setattr(summarize, "call_lmstudio", fail_lmstudio)
    err_res = client.post(f"/api/knowledge/{item_id}/summarize", json={})
    assert err_res.status_code == 503

    # File upload (.md and .png with mocked OCR), serve asset, move, and delete
    md_up = client.post(
        "/api/knowledge/upload",
        data={"scope": "general", "title": "บันทึกย่อ", "reason": "ใช้อ้างอิง"},
        files={"file": ("note.md", b"# Hello\nLocal markdown body", "text/markdown")},
    )
    assert md_up.status_code == 200
    md_item = md_up.json()
    assert md_item["sourceType"] == "note"
    assert "Local markdown body" in md_item["content"]
    assert md_item["assetPath"]

    asset_get = client.get(f"/api/knowledge/{md_item['id']}/asset")
    assert asset_get.status_code == 200
    assert b"Local markdown body" in asset_get.content

    moved = client.post(
        "/api/move",
        json={
            "itemType": "knowledge",
            "idOrPath": md_item["id"],
            "targetScope": "project:PlainMark",
        },
    )
    assert moved.status_code == 200
    moved_asset = (
        tmp_path / "projects" / "PlainMark" / "knowledge" / "assets" / md_item["assetPath"]
    )
    assert moved_asset.is_file()

    monkeypatch.setattr(ocr, "read_png", lambda _data: "ข้อความจากภาพสไลด์")
    img_up = client.post(
        "/api/knowledge/upload",
        data={"scope": "general", "reason": "เก็บไว้อ่าน"},
        files={"file": ("slide.png", b"\x89PNG\r\n\x1a\nfake", "image/png")},
    )
    assert img_up.status_code == 200
    assert img_up.json()["sourceType"] == "image"
    assert img_up.json()["content"] == "ข้อความจากภาพสไลด์"

    deleted = client.delete(f"/api/knowledge/{md_item['id']}")
    assert deleted.status_code == 200
    assert not moved_asset.exists()

    # Tier-2 Daily Digest generation + listing
    def fake_digest_lms(
        prompt: str, *, model: str | None = None, url: str | None = None, timeout: int = 300
    ):
        return (
            json.dumps(
                {
                    "interestHeadline": "วันนี้สนใจเรื่องการค้นหาเอกสารออฟไลน์",
                    "digestMarkdown": "เชื่อมโยงความรู้ RAG เข้ากับโปรเจค PlainMark",
                    "interestSignals": ["RAG", "FTS5"],
                },
                ensure_ascii=False,
            ),
            "gemma-4-local",
        )

    monkeypatch.setattr(summarize, "call_lmstudio", fake_digest_lms)
    gen_res = client.post("/api/knowledge/digests/2026-12-03/generate", json={"scope": "all"})
    assert gen_res.status_code == 200
    digest = gen_res.json()
    assert digest["interestHeadline"] == "วันนี้สนใจเรื่องการค้นหาเอกสารออฟไลน์"
    assert digest["interestSignals"] == ["RAG", "FTS5"]
    assert (tmp_path / "general" / "knowledge" / "digests" / "2026-12-03.json").is_file()
    assert (tmp_path / "general" / "knowledge" / "digests" / "2026-12-03.md").is_file()

    list_res = client.get("/api/knowledge/digests")
    assert list_res.status_code == 200
    assert len(list_res.json()["digests"]) == 1
    assert list_res.json()["digests"][0]["date"] == "2026-12-03"


def _minimal_text_pdf(text: str) -> bytes:
    """Build a minimal valid single-page PDF containing readable ASCII text."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode("latin-1")
    objs = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        (
            b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>\nendobj\n"
        ),
        (
            f"4 0 obj\n<< /Length {len(stream)} >>\nstream\n".encode("latin-1")
            + stream
            + b"\nendstream\nendobj\n"
        ),
        b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objs:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode("latin-1"))
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
    out.extend(
        f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode(
            "latin-1"
        )
    )
    return bytes(out)


def test_knowledge_extraction_warnings_and_pdf_reader(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import io
    import urllib.error

    from pypdf import PdfWriter

    # 1. Web JS-only / empty page returns fetchStatus='empty' with Thai reason
    def fake_js_only(req, timeout=15):
        return _FakeHttpResponse(b"<html><head><title>App</title></head><body></body></html>")

    monkeypatch.setattr(knowledge.urllib.request, "urlopen", fake_js_only)
    empty_web = knowledge.fetch_url_content("https://example.com/spa")
    assert empty_web["fetchStatus"] == "empty"
    assert "JavaScript" in empty_web["fetchError"]

    # 2. YouTube without captions -> partial; YouTube fully unreachable -> failed
    def fake_yt_no_subs(req, timeout=15):
        url = req.full_url if hasattr(req, "full_url") else str(req)
        if "oembed" in url:
            return _FakeHttpResponse(json.dumps({"title": "No Sub Video"}).encode())
        return _FakeHttpResponse(b"<html><body>No captions here</body></html>")

    monkeypatch.setattr(knowledge.urllib.request, "urlopen", fake_yt_no_subs)
    yt_partial = knowledge.fetch_youtube_content("https://www.youtube.com/watch?v=nosubs123")
    assert yt_partial["fetchStatus"] == "partial"
    assert "ไม่พบซับไตเติล" in yt_partial["fetchError"]

    def fake_yt_down(req, timeout=15):
        raise urllib.error.URLError("network down")

    monkeypatch.setattr(knowledge.urllib.request, "urlopen", fake_yt_down)
    yt_failed = knowledge.fetch_youtube_content("https://www.youtube.com/watch?v=down12345")
    assert yt_failed["fetchStatus"] == "failed"
    assert "YouTube" in yt_failed["fetchError"]

    # 3. Image OCR empty vs OcrUnavailable
    img_path = tmp_path / "chart.png"
    img_path.write_bytes(b"\x89PNG\r\n\x1a\nfake")

    monkeypatch.setattr(ocr, "read_png", lambda _data: "")
    txt, stype, status, err = knowledge.extract_file_content(img_path, "chart.png")
    assert (txt, stype, status) == ("", "image", "empty")
    assert "ไม่พบตัวหนังสือ" in err

    def raise_ocr_unavail(_data):
        raise ocr.OcrUnavailable("OCR model missing")

    monkeypatch.setattr(ocr, "read_png", raise_ocr_unavail)
    txt2, stype2, status2, err2 = knowledge.extract_file_content(img_path, "chart.png")
    assert (txt2, stype2, status2) == ("", "image", "failed")
    assert "โมเดล OCR" in err2

    # 4. PDF upload: text PDF succeeds, blank-page PDF returns empty with clear warning
    app = create_app(data_root=tmp_path)
    client = TestClient(app)

    text_pdf_res = client.post(
        "/api/knowledge/upload",
        data={"scope": "general", "reason": "ใช้อ้างอิง"},
        files={"file": ("guide.pdf", _minimal_text_pdf("PlainMark PDF Test"), "application/pdf")},
    )
    assert text_pdf_res.status_code == 200
    text_pdf_item = text_pdf_res.json()
    assert text_pdf_item["sourceType"] == "pdf"
    assert text_pdf_item["fetchStatus"] == "ok"
    assert "PlainMark PDF Test" in text_pdf_item["content"]

    blank_writer = PdfWriter()
    blank_writer.add_blank_page(width=200, height=200)
    buf = io.BytesIO()
    blank_writer.write(buf)
    blank_pdf_res = client.post(
        "/api/knowledge/upload",
        data={"scope": "general", "reason": "เก็บไว้อ่าน"},
        files={"file": ("scan.pdf", buf.getvalue(), "application/pdf")},
    )
    assert blank_pdf_res.status_code == 200
    blank_pdf_item = blank_pdf_res.json()
    assert blank_pdf_item["sourceType"] == "pdf"
    assert blank_pdf_item["fetchStatus"] == "empty"
    assert "สแกนภาพ" in blank_pdf_item["fetchError"]
