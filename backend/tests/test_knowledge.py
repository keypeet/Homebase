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
