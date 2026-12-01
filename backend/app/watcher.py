"""Phase 2.5a recording watcher: ingest finished videos into inbox/ with dedup (no auto-move)."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import time
from datetime import datetime
from pathlib import Path

DEFAULT_MIN_AGE_SEC = 10.0
MIN_FREE_BYTES = 20 * 1024**3
LEDGER_FILE = "ledger.json"
DEFAULT_VIDEO_EXTS = {".mp4", ".m4v", ".webm", ".mov", ".mkv"}
SCAN_MAX_DEPTH = 2


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _probe_video(path: Path) -> tuple[bool, str]:
    try:
        size = path.stat().st_size
    except OSError as exc:
        return False, str(exc)
    if size == 0:
        return False, "File is empty (0 bytes)"
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return True, ""
    try:
        proc = subprocess.run(
            [
                ffprobe,
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(path),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=15,
            check=False,
        )
    except (subprocess.TimeoutExpired, OSError) as exc:
        return False, str(exc)
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        return False, detail or "Unreadable media file"
    return True, ""


def _atomic_write_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
        os.replace(tmp_name, path)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


def _unique_dir(parent: Path, base_name: str) -> Path:
    candidate = parent / base_name
    if not candidate.exists():
        return candidate
    idx = 2
    while (parent / f"{base_name}-{idx}").exists():
        idx += 1
    return parent / f"{base_name}-{idx}"


def _collect_candidates(watch_root: Path, exts: set[str]) -> list[Path]:
    found: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(watch_root):
        depth = len(Path(dirpath).relative_to(watch_root).parts)
        if depth >= SCAN_MAX_DEPTH:
            dirnames[:] = []
        for name in sorted(filenames):
            p = Path(dirpath) / name
            if p.suffix.lower() in exts:
                found.append(p)
    return found


def scan_watch_folder(
    watch_root: Path,
    inbox_root: Path,
    broken_root: Path,
    *,
    min_age_sec: float = DEFAULT_MIN_AGE_SEC,
    min_free_bytes: int = MIN_FREE_BYTES,
    video_exts: set[str] | None = None,
) -> dict:
    """Move finished recordings from watch_root into inbox_root/broken_root without auto-assign."""
    if not watch_root.is_dir():
        return {"ingested": [], "broken": [], "skipped": 0, "warning": None}

    inbox_root.mkdir(parents=True, exist_ok=True)
    broken_root.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(inbox_root).free < min_free_bytes:
        return {
            "ingested": [],
            "broken": [],
            "skipped": 0,
            "warning": "Low disk space (<20 GB); paused recording ingest",
        }

    ledger_path = inbox_root / LEDGER_FILE
    try:
        ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
        if not isinstance(ledger, dict):
            ledger = {}
    except (OSError, json.JSONDecodeError):
        ledger = {}

    exts = video_exts or DEFAULT_VIDEO_EXTS
    ingested: list[dict] = []
    broken: list[dict] = []
    skipped = 0
    ledger_dirty = False
    now_sec = time.time()

    for path in _collect_candidates(watch_root, exts):
        try:
            st = path.stat()
        except OSError:
            continue
        if (now_sec - st.st_mtime) < min_age_sec:
            continue

        digest = _sha256(path)
        if digest in ledger:
            skipped += 1
            continue

        ok, err = _probe_video(path)
        dt = datetime.fromtimestamp(st.st_mtime)
        base_id = dt.strftime("rec-%Y%m%d-%H%M%S")
        now_ms = int(time.time() * 1000)
        ext = path.suffix.lower()

        target_parent = inbox_root if ok else broken_root
        dest_dir = _unique_dir(target_parent, base_id)
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest_video = dest_dir / f"recording{ext}"
        shutil.move(str(path), str(dest_video))

        source_meta = {
            "sourcePath": str(path),
            "size": st.st_size,
            "modifiedAt": int(st.st_mtime * 1000),
            "sha256": digest,
            "ingestedAt": now_ms,
        }
        _atomic_write_json(dest_dir / "source.json", source_meta)

        meeting_meta: dict = {
            "id": dest_dir.name,
            "scope": "general",
            "title": path.stem,
            "date": dt.strftime("%Y-%m-%d"),
            "startTime": dt.strftime("%H:%M"),
            "endTime": "",
            "visibility": "local_only",
            "participants": [],
            "summary": "",
            "actionItems": [],
            "keyframes": [],
            "videoPath": str(dest_video),
            "status": "inbox" if ok else "broken",
            "createdAt": now_ms,
            "updatedAt": now_ms,
        }
        if not ok:
            meeting_meta["errorState"] = {
                "code": "generic",
                "message": "ไฟล์อัดไม่สมบูรณ์",
                "detail": err,
            }
            _atomic_write_json(dest_dir / "meeting.json", meeting_meta)
            broken.append({**meeting_meta, "bucket": "broken"})
        else:
            _atomic_write_json(dest_dir / "meeting.json", meeting_meta)
            ledger[digest] = {
                "id": dest_dir.name,
                "sourcePath": str(path),
                "ingestedAt": now_ms,
            }
            ledger_dirty = True
            ingested.append({**meeting_meta, "bucket": "inbox"})

    if ledger_dirty:
        _atomic_write_json(ledger_path, ledger)

    return {"ingested": ingested, "broken": broken, "skipped": skipped, "warning": None}
