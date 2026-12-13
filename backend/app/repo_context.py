"""Read-only scanner for linked project folders (git log + README/STATE/AGENTS)."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import uuid
from datetime import datetime
from pathlib import Path

MAX_COMMITS = 30
DOC_LIMITS: tuple[tuple[str, int], ...] = (
    ("README.md", 3000),
    ("STATE.md", 4000),
    ("AGENTS.md", 3000),
)
REPO_CONTEXT_FILE = "repo_context.json"


def _find_doc_file(folder: Path, filename: str) -> Path | None:
    exact = folder / filename
    if exact.is_file():
        return exact
    target_lower = filename.lower()
    try:
        for entry in folder.iterdir():
            if entry.is_file() and entry.name.lower() == target_lower:
                return entry
    except OSError:
        return None
    return None


def _read_text_bounded(path: Path, limit: int) -> str:
    try:
        text = path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""
    if len(text) <= limit:
        return text
    return text[:limit].rstrip() + "\n...(truncated)"


def _run_git(folder: Path, args: list[str], *, timeout: int = 10) -> tuple[int, str]:
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = subprocess.run(
            ["git", "-C", str(folder), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            creationflags=flags,
            check=False,
        )
        return proc.returncode, (proc.stdout or "").strip()
    except (subprocess.SubprocessError, OSError):
        return 1, ""


def _read_git_info(folder: Path, max_commits: int = MAX_COMMITS) -> tuple[bool, str, list[dict]]:
    rc, branch = _run_git(folder, ["rev-parse", "--abbrev-ref", "HEAD"])
    if rc != 0:
        return False, "", []

    rc_log, raw_log = _run_git(
        folder,
        [
            "log",
            f"-n{max_commits}",
            "--date=short",
            "--pretty=format:%h%x1f%ad%x1f%an%x1f%s",
        ],
    )
    if rc_log != 0 or not raw_log:
        return True, branch, []

    commits: list[dict] = []
    for line in raw_log.splitlines():
        parts = line.split("\x1f", 3)
        if len(parts) < 4:
            continue
        commits.append(
            {
                "hash": parts[0].strip(),
                "date": parts[1].strip(),
                "author": parts[2].strip(),
                "subject": parts[3].strip(),
            }
        )
    return True, branch, commits


def collect_repo_context(repo_paths: list[str], *, max_commits: int = MAX_COMMITS) -> dict:
    """Scan linked folders read-only for git commits and key planning docs."""
    repos: list[dict] = []
    for raw_path in repo_paths:
        cleaned = str(raw_path or "").strip()
        if not cleaned:
            continue
        folder = Path(cleaned)
        if not folder.is_dir():
            repos.append({"path": cleaned, "exists": False, "error": "ไม่พบโฟลเดอร์"})
            continue

        is_git, branch, commits = _read_git_info(folder, max_commits=max_commits)
        docs: dict[str, str] = {}
        for doc_name, limit in DOC_LIMITS:
            found = _find_doc_file(folder, doc_name)
            if found:
                content = _read_text_bounded(found, limit)
                if content:
                    docs[doc_name] = content

        repos.append(
            {
                "path": cleaned,
                "exists": True,
                "isGit": is_git,
                "branch": branch,
                "commits": commits,
                "docs": docs,
            }
        )

    digest_payload = json.dumps(repos, sort_keys=True, ensure_ascii=False).encode("utf-8")
    content_hash = hashlib.sha256(digest_payload).hexdigest()
    return {
        "scannedAt": datetime.now().isoformat(timespec="seconds"),
        "contentHash": content_hash,
        "repos": repos,
    }


def repo_context_path(project_dir: Path) -> Path:
    return project_dir / REPO_CONTEXT_FILE


def load_repo_context(project_dir: Path) -> dict | None:
    path = repo_context_path(project_dir)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError, TypeError):
        return None


def save_repo_context(project_dir: Path, snapshot: dict) -> None:
    target = repo_context_path(project_dir)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f".{target.name}.{uuid.uuid4().hex[:8]}.tmp")
    text = json.dumps(snapshot, ensure_ascii=False, indent=2)
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, target)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass
