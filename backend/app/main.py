"""FastAPI local backend for Homebase."""

from __future__ import annotations

import json
import mimetypes
import os
import subprocess
import sys
import time
import urllib.error
import uuid
from datetime import datetime
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import (
    asr,
    backup,
    config,
    diarize,
    knowledge,
    nightly,
    ocr,
    profile,
    summarize,
    voiceprint,
    wordseg,
)
from .storage import WorkspaceStorage


class CreateProjectBody(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    repoPath: str | None = None
    repoPaths: list[str] | None = None
    glossary: list[str] | None = None
    hidden: bool = False
    defaultVisibility: str | None = None


class UpdateProjectBody(BaseModel):
    name: str | None = None
    repoPath: str | None = None
    repoPaths: list[str] | None = None
    glossary: list[str] | None = None
    hidden: bool | None = None
    defaultVisibility: str | None = None


class CreateNoteBody(BaseModel):
    projectSlug: str | None = None
    scope: str | None = None
    title: str | None = None


class WriteNoteBody(BaseModel):
    path: str
    content: str
    mustExist: bool = True
    historyIntervalMin: int = 5
    historyKeep: int = 30


class RenameNoteBody(BaseModel):
    path: str
    newTitle: str = Field(min_length=1, max_length=160)


class MoveNoteBody(BaseModel):
    path: str
    targetProjectSlug: str | None = None
    targetScope: str | None = None


class UnifiedMoveBody(BaseModel):
    itemType: str = Field(pattern="^(note|meeting|knowledge)$")
    idOrPath: str = Field(min_length=1)
    targetScope: str = Field(min_length=1)


class DeleteNoteBody(BaseModel):
    path: str


class SaveSnapshotBody(BaseModel):
    path: str
    content: str
    keep: int = 30


class InlineImagesBody(BaseModel):
    path: str
    content: str


class ImportLegacyBody(BaseModel):
    sourceDir: str | None = None


class CreateScratchBody(BaseModel):
    title: str | None = None
    content: str = ""
    scope: str | None = None


class PickFolderBody(BaseModel):
    initialPath: str | None = None


class UpdateScratchBody(BaseModel):
    content: str
    title: str | None = None


class PromoteScratchBody(BaseModel):
    targetScope: str = "general"
    title: str | None = None
    keepScratch: bool = False


class SmartSyncBody(BaseModel):
    scope: str = "all"
    force: bool = False
    provider: str | None = None
    model: str | None = None
    effort: str | None = None
    runAi: bool = False
    includeRepoContext: bool = False


class NightlyRunBody(BaseModel):
    steps: list[str] | None = None
    retryFailed: bool = False
    force: bool = False


class NightlyTaskBody(BaseModel):
    time: str | None = None
    runAtLogon: bool | None = None


class AssistantQueryBody(BaseModel):
    query: str = Field(min_length=1)
    scope: str = "all"
    includeAllScopes: bool = False
    provider: str | None = None
    model: str | None = None
    allowLocalOnly: bool = False


class BackupRunBody(BaseModel):
    destination: str | None = None
    keepDaily: int | None = None
    keepWeekly: int | None = None


class TranscriptUpdateBody(BaseModel):
    segments: list[dict]
    reason: str = "edit"


class DiarizeBody(BaseModel):
    audioTrack: int = Field(default=1, ge=1)
    micTrack: int | None = Field(default=None, ge=1)


class AsrBody(BaseModel):
    audioTrack: int = Field(default=1, ge=1)


class OcrBody(BaseModel):
    engine: Literal["openthai", "typhoon"] = "openthai"


class SummarizeMeetingBody(BaseModel):
    provider: str | None = None
    model: str | None = None
    effort: str | None = None


class CaptureKnowledgeBody(BaseModel):
    scope: str = "general"
    url: str = ""
    title: str = ""
    reason: str = ""
    content: str = ""
    summary: str = ""
    date: str | None = None
    fetchUrl: bool = True
    summarize: bool = False


class SummarizeKnowledgeBody(BaseModel):
    provider: str | None = None
    model: str | None = None
    effort: str | None = None


class GenerateDigestBody(BaseModel):
    scope: str = "all"
    provider: str | None = None
    model: str | None = None
    effort: str | None = None


class ConfirmInboxBody(BaseModel):
    targetScope: str = "general"


class NameSpeakerBody(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    remember: bool = False
    voiceprintId: str | None = None


class RenameSpeakerBody(BaseModel):
    oldSpeakerId: str = Field(min_length=1)
    newName: str = Field(min_length=1)
    newSpeakerId: str | None = None


def _build_folder_picker_script(run_dialog: bool = True) -> str:
    """Build the Python tkinter script used to show the native folder picker."""
    lines = [
        "import os, sys, tkinter as tk",
        "from tkinter import filedialog",
        "root = tk.Tk()",
        "root.withdraw()",
        "root.attributes('-topmost', True)",
        "root.update()",
    ]
    if run_dialog:
        lines.extend(
            [
                "init = os.environ.get('HOMEBASE_PICK_INITIAL', '').strip()",
                "kw = {'parent': root, 'title': 'เลือกโฟลเดอร์โปรเจค', 'mustexist': True}",
                "if init and os.path.isdir(init):",
                "    kw['initialdir'] = init",
                "picked = filedialog.askdirectory(**kw)",
                "root.destroy()",
                "if picked:",
                "    sys.stdout.buffer.write((os.path.normpath(picked) + '\\n').encode('utf-8'))",
            ]
        )
    else:
        lines.extend(
            [
                "root.destroy()",
                "sys.stdout.buffer.write(b'PICKER_PREFLIGHT_OK\\n')",
            ]
        )
    return "\n".join(lines)


def _pick_folder_native(initial_path: str | None = None) -> str | None:
    """Open a native OS folder picker dialog and return the chosen path or None."""
    if os.name != "nt":
        raise RuntimeError("Native folder picker is only supported on Windows")
    exe = Path(sys.executable)
    py_cli = exe.with_name("python.exe")
    python_bin = str(py_cli if py_cli.is_file() else exe)
    env = dict(os.environ)
    env["HOMEBASE_PICK_INITIAL"] = (initial_path or "").strip()
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc = subprocess.run(
        [python_bin, "-c", _build_folder_picker_script(run_dialog=True)],
        capture_output=True,
        timeout=120,
        env=env,
        creationflags=flags,
        check=False,
    )
    stdout = (proc.stdout or b"").decode("utf-8", errors="replace").strip()
    stderr = (proc.stderr or b"").decode("utf-8", errors="replace").strip()
    if proc.returncode != 0:
        detail = stderr or f"exit code {proc.returncode}"
        raise RuntimeError(f"Folder picker failed: {detail}")
    return stdout or None


_APP_ERROR_LOG_MAX_BYTES = 1_000_000


def _log_app_error(data_root: Path, source: str, exc: BaseException | str) -> None:
    """Append concise boundary errors to <dataRoot>/logs/app-errors.log and stderr."""
    detail = " ".join(str(exc).splitlines()).strip() or exc.__class__.__name__
    line = f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] [{source}] {detail}"
    print(line, file=sys.stderr)
    try:
        log_path = data_root / "logs" / "app-errors.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        if log_path.exists() and log_path.stat().st_size > _APP_ERROR_LOG_MAX_BYTES:
            rotated = log_path.with_name("app-errors.log.1")
            if rotated.exists():
                rotated.unlink()
            log_path.replace(rotated)
        with open(log_path, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except OSError:
        pass


def _latest_mtime(directory: Path, pattern: str) -> float:
    latest = 0.0
    try:
        for path in directory.glob(pattern):
            if path.is_file():
                latest = max(latest, path.stat().st_mtime)
    except OSError:
        pass
    return round(latest, 3)


def _file_mtime(path: Path) -> float:
    try:
        if path.is_file():
            return round(path.stat().st_mtime, 3)
    except OSError:
        pass
    return 0.0


def create_app(data_root: Path | None = None) -> FastAPI:
    storage = WorkspaceStorage(data_root or config.default_data_root())
    app = FastAPI(title="Homebase Local API", version="2.0.0")
    app.state.storage = storage
    started_at = round(time.time(), 3)
    server_pid = os.getpid()
    code_mtime = _latest_mtime(Path(__file__).resolve().parent, "*.py")
    dist_mtime = _file_mtime(config.dist_dir() / "index.html")

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://127.0.0.1:1420",
            "http://localhost:1420",
            f"http://127.0.0.1:{config.server_port()}",
            f"http://localhost:{config.server_port()}",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/api/health")
    def health() -> dict:
        legacy_dir = Path.home() / "Documents" / "PlainMark"
        return {
            "status": "ok",
            "version": "2.0.0",
            "pid": server_pid,
            "startedAt": started_at,
            "codeMtime": code_mtime,
            "distMtime": dist_mtime,
            "dataRoot": str(storage.root),
            "wordsegEngine": wordseg.active_engine(),
            "legacyNotesAvailable": legacy_dir.is_dir(),
            "legacyNotesPath": str(legacy_dir),
            "ocrModelReady": ocr.model_ready(),
            "diarizeModelReady": diarize.model_ready(),
            "voiceprintModelReady": voiceprint.model_ready(),
            "asrModelReady": asr.model_ready(),
            "modules": {
                "notes": "ready",
                "scratches": "ready",
                "board": "ready",
                "meetings": "metadata_ready",
                "knowledge": "ready",
                "insights": "ready",
                "profile": "ready",
            },
        }

    # ---------- Projects ----------

    @app.get("/api/projects")
    def list_projects(includeHidden: bool = Query(True)) -> dict:
        return {
            "dataRoot": str(storage.root),
            "projects": storage.list_projects(include_hidden=includeHidden),
        }

    @app.post("/api/projects")
    def create_project(body: CreateProjectBody) -> dict:
        return storage.create_project(
            body.name,
            repo_path=body.repoPath,
            repo_paths=body.repoPaths,
            glossary=body.glossary,
            hidden=body.hidden,
            default_visibility=body.defaultVisibility,
        )

    @app.patch("/api/projects/{slug}")
    def update_project(slug: str, body: UpdateProjectBody) -> dict:
        try:
            kwargs: dict = {
                "name": body.name,
                "glossary": body.glossary,
                "hidden": body.hidden,
                "default_visibility": body.defaultVisibility,
            }
            if "repoPath" in body.model_fields_set:
                kwargs["repo_path"] = body.repoPath
            if "repoPaths" in body.model_fields_set:
                kwargs["repo_paths"] = body.repoPaths
            return storage.update_project(slug, **kwargs)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except (FileExistsError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.delete("/api/projects/{slug}")
    def delete_project(slug: str) -> dict:
        try:
            storage.delete_project(slug)
            return {"deleted": True, "slug": slug}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    # ---------- Notes ----------

    @app.get("/api/notes")
    def list_notes(
        scope: str = Query("all"),
        includeHidden: bool = Query(False),
    ) -> dict:
        try:
            return {"notes": storage.list_notes(scope=scope, include_hidden=includeHidden)}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/notes")
    def create_note(body: CreateNoteBody) -> dict:
        try:
            return storage.create_note(body.projectSlug, body.title, scope=body.scope)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/notes/read")
    def read_note(path: str = Query(..., min_length=1)) -> dict:
        try:
            return storage.read_note(path)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Note not found") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/notes/write")
    def write_note(body: WriteNoteBody) -> dict:
        try:
            return storage.write_note(
                body.path,
                body.content,
                must_exist=body.mustExist,
                history_interval_min=body.historyIntervalMin,
                history_keep=body.historyKeep,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/notes/rename")
    def rename_note(body: RenameNoteBody) -> dict:
        try:
            return storage.rename_note(body.path, body.newTitle)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Note not found") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/notes/move")
    def move_note(body: MoveNoteBody) -> dict:
        try:
            return storage.move_note(
                body.path, body.targetProjectSlug, target_scope=body.targetScope
            )
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Note not found") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/move")
    def move_item(body: UnifiedMoveBody) -> dict:
        try:
            if body.itemType == "note":
                return storage.move_note(body.idOrPath, target_scope=body.targetScope)
            if body.itemType == "meeting":
                return storage.move_meeting(body.idOrPath, body.targetScope)
            return storage.move_knowledge(body.idOrPath, body.targetScope)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/notes/delete")
    def delete_note(body: DeleteNoteBody) -> dict:
        try:
            storage.delete_note(body.path)
            return {"deleted": True}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    # ---------- Scratches ----------

    @app.get("/api/scratches")
    def list_scratches(scope: str | None = Query(None)) -> dict:
        try:
            return {"scratches": storage.list_scratches(scope=scope)}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/scratches")
    def create_scratch(body: CreateScratchBody) -> dict:
        try:
            return storage.create_scratch(
                title=body.title, content=body.content, scope=body.scope
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/scratches/{scratch_id}")
    def read_scratch(scratch_id: str) -> dict:
        try:
            return storage.read_scratch(scratch_id)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Scratch not found") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.put("/api/scratches/{scratch_id}")
    def update_scratch(scratch_id: str, body: UpdateScratchBody) -> dict:
        try:
            return storage.update_scratch(scratch_id, body.content, title=body.title)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Scratch not found") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.delete("/api/scratches/{scratch_id}")
    def delete_scratch(scratch_id: str) -> dict:
        try:
            storage.delete_scratch(scratch_id)
            return {"deleted": True}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/scratches/{scratch_id}/promote")
    def promote_scratch(scratch_id: str, body: PromoteScratchBody) -> dict:
        try:
            return storage.promote_scratch(
                scratch_id,
                target_scope=body.targetScope,
                title=body.title,
                keep_scratch=body.keepScratch,
            )
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Scratch not found") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    # ---------- Board & Closed Items ----------

    @app.get("/api/board")
    def get_board(scope: str = Query("general")) -> dict:
        try:
            return storage.get_board(scope)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.put("/api/board")
    def put_board(payload: dict, scope: str = Query("general")) -> dict:
        try:
            return storage.save_board(scope, payload)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/closed-items")
    def list_closed_items(scope: str | None = Query(None)) -> dict:
        try:
            return {"items": storage.list_closed_items(scope=scope)}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/closed-items")
    def create_closed_item(payload: dict) -> dict:
        try:
            return storage.record_closed_item(payload)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/closed-items/{item_id}/restore")
    def restore_closed_item(item_id: str) -> dict:
        try:
            return storage.restore_closed_item(item_id)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Closed item not found") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    # ---------- Smart Sync, Settings, CLI Discovery, Assistant ----------

    @app.post("/api/sync/smart")
    def smart_sync(body: SmartSyncBody) -> dict:
        try:
            res = storage.smart_sync(
                scope=body.scope,
                force=body.force,
                provider=body.provider,
                model=body.model,
                effort=body.effort,
                run_ai=body.runAi,
                include_repo_context=body.includeRepoContext,
            )
            unavail = [
                r.get("scope", "")
                for r in (res.get("results") or [])
                if r.get("status") == "ai_unavailable"
            ]
            if unavail:
                _log_app_error(
                    storage.root,
                    "sync.smart",
                    f"AI unavailable for scopes={','.join(unavail)}",
                )
            return res
        except ValueError as exc:
            _log_app_error(storage.root, "sync.smart", exc)
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/nightly/status")
    def get_nightly_status() -> dict:
        try:
            task_status = nightly.get_task_status()
        except RuntimeError as exc:
            _log_app_error(storage.root, "nightly.status", exc)
            task_status = {"supported": True, "registered": False, "error": str(exc)}
        return {
            "health": nightly.read_health(storage.root),
            "task": task_status,
            "logTail": nightly.read_log_tail(storage.root),
        }

    @app.post("/api/nightly/run")
    def run_nightly_endpoint(body: NightlyRunBody | None = None) -> dict:
        payload = body or NightlyRunBody()
        health = nightly.run_nightly(
            storage,
            steps=payload.steps,
            retry_failed=payload.retryFailed,
            force=payload.force,
            trigger="manual",
        )
        if health.get("status") == "error" or health.get("failedSteps"):
            _log_app_error(
                storage.root,
                "nightly.run",
                f"status={health.get('status')} failed={health.get('failedSteps')} "
                f"msg={health.get('message', '')}",
            )
        return {
            "health": health,
            "logTail": nightly.read_log_tail(storage.root),
        }

    @app.post("/api/nightly/task/register")
    def register_nightly_task_endpoint(body: NightlyTaskBody | None = None) -> dict:
        settings = storage.get_settings()
        sched = (settings.get("sync") or {}).get("schedule") or {}
        time_str = (body.time if body and body.time is not None else None) or str(
            sched.get("time") or "05:00"
        )
        run_at_logon = (
            body.runAtLogon
            if body and body.runAtLogon is not None
            else bool(sched.get("runAtLogon", True))
        )
        try:
            task_status = nightly.register_scheduled_task(
                time_str, run_at_logon=run_at_logon
            )
        except ValueError as exc:
            _log_app_error(storage.root, "nightly.register", exc)
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except RuntimeError as exc:
            _log_app_error(storage.root, "nightly.register", exc)
            raise HTTPException(status_code=501, detail=str(exc)) from exc
        storage.update_settings(
            {"sync": {"schedule": {"enabled": True, "time": time_str, "runAtLogon": run_at_logon}}}
        )
        return {"task": task_status}

    @app.post("/api/nightly/task/unregister")
    def unregister_nightly_task_endpoint() -> dict:
        try:
            task_status = nightly.unregister_scheduled_task()
        except RuntimeError as exc:
            _log_app_error(storage.root, "nightly.unregister", exc)
            raise HTTPException(status_code=500, detail=str(exc)) from exc
        storage.update_settings({"sync": {"schedule": {"enabled": False}}})
        return {"task": task_status}

    @app.get("/api/settings")
    def get_settings() -> dict:
        return {"settings": storage.get_settings(), "cliCache": storage.get_cli_models_cache()}

    @app.put("/api/settings")
    def put_settings(payload: dict) -> dict:
        return {"settings": storage.update_settings(payload)}

    @app.post("/api/cli/discover")
    def discover_clis() -> dict:
        return storage.discover_cli_models()

    @app.post("/api/assistant/query")
    def assistant_query(body: AssistantQueryBody) -> dict:
        try:
            return storage.query_assistant(
                body.query,
                scope=body.scope,
                include_all_scopes=body.includeAllScopes,
                provider=body.provider,
                model=body.model,
                allow_local_only=body.allowLocalOnly,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    # ---------- Backup & Index Rebuild ----------

    @app.post("/api/backup/run")
    def run_backup_endpoint(body: BackupRunBody) -> dict:
        settings = storage.get_settings()
        backup_cfg = settings.get("backup", {})
        dest = body.destination or backup_cfg.get("destination")
        if not dest:
            raise HTTPException(status_code=400, detail="Backup destination is required")
        try:
            return backup.run_backup(
                storage.root,
                Path(dest),
                keep_daily=body.keepDaily or int(backup_cfg.get("keepDaily", 7)),
                keep_weekly=body.keepWeekly or int(backup_cfg.get("keepWeekly", 4)),
            )
        except (FileNotFoundError, ValueError) as exc:
            _log_app_error(storage.root, "backup.run", exc)
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/backup/status")
    def backup_status() -> dict:
        backup_cfg = storage.get_settings().get("backup", {})
        return {"backup": backup_cfg}

    @app.post("/api/index/rebuild")
    def rebuild_index() -> dict:
        count = storage.rebuild_index_from_disk()
        return {"rebuilt": True, "indexedNotes": count}

    # ---------- Meetings ----------

    @app.get("/api/meetings")
    def list_meetings(
        scope: str = Query("all"),
        limit: int = Query(50, ge=1, le=200),
        offset: int = Query(0, ge=0),
        q: str | None = Query(None),
        includeHidden: bool = Query(False),
    ) -> dict:
        try:
            return storage.list_meetings(
                scope=scope,
                limit=limit,
                offset=offset,
                q=q,
                include_hidden=includeHidden,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/meetings")
    def create_meeting(payload: dict) -> dict:
        try:
            return storage.create_meeting(payload)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/meetings/watch/scan")
    def scan_watch_folder() -> dict:
        return storage.scan_watch_folder()

    @app.post("/api/meetings/{meeting_id}/confirm")
    def confirm_inbox_meeting(meeting_id: str, body: ConfirmInboxBody | None = None) -> dict:
        target_scope = body.targetScope if body else "general"
        try:
            return storage.confirm_inbox_meeting(meeting_id, target_scope)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Meeting not found") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/meetings/{meeting_id}/dismiss")
    def dismiss_inbox_meeting(meeting_id: str) -> dict:
        try:
            return storage.dismiss_inbox_meeting(meeting_id)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Meeting not found") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/meetings/{meeting_id}")
    def get_meeting(meeting_id: str) -> dict:
        try:
            return storage.get_meeting(meeting_id)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Meeting not found") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.patch("/api/meetings/{meeting_id}")
    def update_meeting(meeting_id: str, payload: dict) -> dict:
        try:
            return storage.update_meeting(meeting_id, payload)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Meeting not found") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.delete("/api/meetings/{meeting_id}")
    def delete_meeting(meeting_id: str) -> dict:
        try:
            storage.delete_meeting(meeting_id)
            return {"deleted": True}
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Meeting not found") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.put("/api/meetings/{meeting_id}/transcript")
    def update_meeting_transcript(meeting_id: str, body: TranscriptUpdateBody) -> dict:
        try:
            return storage.update_meeting_transcript(
                meeting_id, body.segments, reason=body.reason
            )
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Meeting not found") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/meetings/{meeting_id}/rename-speaker")
    def rename_meeting_speaker(meeting_id: str, body: RenameSpeakerBody) -> dict:
        try:
            return storage.rename_meeting_speaker(
                meeting_id,
                body.oldSpeakerId,
                body.newName,
                new_speaker_id=body.newSpeakerId,
            )
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Meeting not found") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/meetings/{meeting_id}/history")
    def list_meeting_history(meeting_id: str) -> dict:
        try:
            return {"snapshots": storage.list_meeting_history(meeting_id)}
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Meeting not found") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/meetings/{meeting_id}/captures")
    async def add_meeting_capture(
        meeting_id: str,
        file: UploadFile = File(...),
        timeSec: float = Form(0.0),
        kind: str = Form("frame"),
        region: str = Form(""),
    ) -> dict:
        try:
            region_obj = json.loads(region) if region else None
            data = await file.read()
            return storage.add_meeting_capture(
                meeting_id,
                data,
                timeSec,
                kind,
                region_obj if isinstance(region_obj, dict) else None,
            )
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Meeting not found") from exc
        except (ValueError, json.JSONDecodeError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/meetings/{meeting_id}/captures/{name}")
    def get_meeting_capture(meeting_id: str, name: str) -> FileResponse:
        try:
            path = storage.resolve_meeting_capture(meeting_id, name)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Capture not found") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return FileResponse(path, media_type="image/png")

    @app.post("/api/meetings/{meeting_id}/keyframes/{keyframe_id}/ocr")
    def rerun_keyframe_ocr(
        meeting_id: str, keyframe_id: str, body: OcrBody | None = None
    ) -> dict:
        engine = body.engine if body else "openthai"
        try:
            return storage.run_keyframe_ocr(meeting_id, keyframe_id, engine=engine)
        except ocr.OcrUnavailable as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Keyframe not found") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/meetings/{meeting_id}/diarize")
    def start_meeting_diarization(meeting_id: str, body: DiarizeBody | None = None) -> dict:
        body = body or DiarizeBody()
        mic = body.micTrack - 1 if body.micTrack else None
        try:
            return storage.start_meeting_diarization(meeting_id, body.audioTrack - 1, mic)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Meeting not found") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/meetings/{meeting_id}/diarization")
    def get_meeting_diarization(meeting_id: str) -> dict:
        try:
            return storage.get_meeting_diarization(meeting_id)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Meeting not found") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/meetings/{meeting_id}/transcribe")
    def start_meeting_asr(meeting_id: str, body: AsrBody | None = None) -> dict:
        body = body or AsrBody()
        try:
            return storage.start_meeting_asr(meeting_id, body.audioTrack - 1)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Meeting not found") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/meetings/{meeting_id}/asr")
    def get_meeting_asr(meeting_id: str) -> dict:
        try:
            return storage.get_meeting_asr(meeting_id)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Meeting not found") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/meetings/{meeting_id}/fix-terms")
    def fix_meeting_terms(meeting_id: str) -> dict:
        try:
            return storage.fix_meeting_terms(meeting_id)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Meeting not found") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/meetings/{meeting_id}/summarize")
    def summarize_meeting(
        meeting_id: str, body: SummarizeMeetingBody | None = None
    ) -> dict:
        body = body or SummarizeMeetingBody()
        try:
            return storage.summarize_meeting(
                meeting_id,
                provider=body.provider,
                model=body.model,
                effort=body.effort,
            )
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except summarize.SummarizeUnavailable as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Meeting not found") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/meetings/{meeting_id}/diarization/speakers/{speaker_id}")
    def name_meeting_speaker(meeting_id: str, speaker_id: str, body: NameSpeakerBody) -> dict:
        try:
            return storage.name_meeting_speaker(
                meeting_id,
                speaker_id,
                body.name,
                remember=body.remember,
                voiceprint_id=body.voiceprintId,
            )
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Meeting or speaker not found") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.delete("/api/meetings/{meeting_id}/keyframes/{keyframe_id}")
    def delete_meeting_keyframe(meeting_id: str, keyframe_id: str) -> dict:
        try:
            return storage.delete_meeting_keyframe(meeting_id, keyframe_id)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Keyframe not found") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    # ---------- Meeting media (videos stay in the recording folder) ----------

    @app.get("/api/media/videos")
    def list_media_videos() -> dict:
        return storage.list_media_files()

    @app.get("/api/media/file")
    def get_media_file(path: str = Query(..., min_length=1)) -> FileResponse:
        try:
            video = storage.resolve_media_file(path)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Video not found") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        media_type = mimetypes.guess_type(video.name)[0] or "video/mp4"
        return FileResponse(video, media_type=media_type)

    # ---------- Voiceprints & Contacts ----------

    @app.get("/api/voiceprints")
    def list_voiceprints() -> dict:
        return {"voiceprints": storage.list_voiceprints()}

    @app.post("/api/voiceprints")
    def create_voiceprint(payload: dict) -> dict:
        try:
            return storage.upsert_voiceprint(payload)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.patch("/api/voiceprints/{vp_id}")
    def update_voiceprint(vp_id: str, payload: dict) -> dict:
        try:
            return storage.upsert_voiceprint(payload, vp_id=vp_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.delete("/api/voiceprints/{vp_id}")
    def delete_voiceprint(vp_id: str) -> dict:
        try:
            deleted = storage.delete_voiceprint(vp_id)
            if not deleted:
                raise HTTPException(status_code=404, detail="Voiceprint not found")
            return {"deleted": True, "id": vp_id}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/contacts")
    def list_contacts() -> dict:
        return {"contacts": storage.list_contacts()}

    @app.post("/api/contacts")
    def upsert_contact(payload: dict) -> dict:
        return storage.upsert_contact(payload)

    @app.delete("/api/contacts/{contact_id}")
    def delete_contact(contact_id: str) -> dict:
        deleted = storage.delete_contact(contact_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Contact not found")
        return {"deleted": True}

    # ---------- Knowledge ----------

    @app.get("/api/knowledge")
    def list_knowledge(
        scope: str = Query("all"),
        read: bool | None = Query(None),
        date: str | None = Query(None),
        dateFrom: str | None = Query(None),
        dateTo: str | None = Query(None),
        includeHidden: bool = Query(False),
    ) -> dict:
        try:
            return {
                "items": storage.list_knowledge(
                    scope=scope,
                    read=read,
                    date=date,
                    date_from=dateFrom,
                    date_to=dateTo,
                    include_hidden=includeHidden,
                )
            }
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/knowledge")
    def create_knowledge(payload: dict) -> dict:
        try:
            return storage.create_knowledge(payload)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/knowledge/capture")
    def capture_knowledge(body: CaptureKnowledgeBody) -> dict:
        url = body.url.strip()
        title = body.title.strip()
        content = body.content.strip()
        summary = body.summary.strip()
        source_type = knowledge.detect_source_type(url)
        fetch_status: str | None = None
        fetch_error: str | None = None

        if body.fetchUrl and url:
            try:
                fetched = knowledge.fetch_url_content(url)
                fetch_status = str(fetched.get("fetchStatus") or "ok")
                fetch_error = str(fetched.get("fetchError") or "")
                source_type = str(fetched.get("sourceType") or source_type)
                if not title:
                    title = str(fetched.get("title") or "").strip()
                if not content:
                    content = str(fetched.get("content") or "").strip()
            except (ValueError, urllib.error.URLError, TimeoutError, OSError) as exc:
                fetch_status = "failed"
                fetch_error = knowledge._format_fetch_error(exc)

        if not url and not title and not content:
            raise HTTPException(status_code=400, detail="Provide a URL, title, or content")

        payload: dict = {
            "scope": body.scope,
            "url": url,
            "title": title or url or "Untitled",
            "sourceType": source_type,
            "reason": body.reason.strip(),
            "summary": summary,
            "content": content,
        }
        if body.date:
            payload["date"] = body.date
        if fetch_status:
            payload["fetchStatus"] = fetch_status
        if fetch_error:
            payload["fetchError"] = fetch_error

        try:
            record = storage.create_knowledge(payload)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        if body.summarize:
            try:
                record = storage.summarize_knowledge(record["id"])
            except summarize.SummarizeUnavailable as exc:
                record = {**record, "summarizeError": str(exc)}
        return record

    @app.post("/api/knowledge/upload")
    async def upload_knowledge(
        file: UploadFile = File(...),
        scope: str = Form("general"),
        title: str = Form(""),
        reason: str = Form(""),
        summarize_now: bool = Form(False, alias="summarize"),
    ) -> dict:
        raw_bytes = await file.read()
        if not raw_bytes:
            raise HTTPException(status_code=400, detail="Uploaded file is empty")
        if len(raw_bytes) > 25 * 1024 * 1024:
            raise HTTPException(status_code=400, detail="Uploaded file exceeds 25 MB limit")

        filename = file.filename or "upload.bin"
        item_id = f"know-{uuid.uuid4().hex[:8]}"
        try:
            asset_name = storage.save_knowledge_asset(scope, item_id, filename, raw_bytes)
            asset_path = storage._knowledge_asset_path(scope, asset_name)
            extracted_text, source_type, fetch_status, fetch_error = knowledge.extract_file_content(
                asset_path, filename
            )
            record = storage.create_knowledge(
                {
                    "id": item_id,
                    "scope": scope,
                    "title": title.strip() or Path(filename).name,
                    "url": "",
                    "sourceType": source_type,
                    "reason": reason.strip(),
                    "content": extracted_text,
                    "assetPath": asset_name,
                    "fetchStatus": fetch_status,
                    "fetchError": fetch_error,
                }
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        if summarize_now:
            try:
                record = storage.summarize_knowledge(record["id"])
            except summarize.SummarizeUnavailable as exc:
                record = {**record, "summarizeError": str(exc)}
        return record

    @app.get("/api/knowledge/digests")
    def list_knowledge_digests(
        dateFrom: str | None = Query(None),
        dateTo: str | None = Query(None),
    ) -> dict:
        return {
            "digests": storage.list_knowledge_digests(date_from=dateFrom, date_to=dateTo)
        }

    @app.post("/api/knowledge/digests/{date_str}/generate")
    def generate_knowledge_digest(
        date_str: str, body: GenerateDigestBody | None = None
    ) -> dict:
        body = body or GenerateDigestBody()
        try:
            return storage.generate_knowledge_digest(
                date_str,
                scope=body.scope,
                provider=body.provider,
                model=body.model,
                effort=body.effort,
            )
        except summarize.SummarizeUnavailable as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/knowledge/{item_id}/fetch")
    def fetch_knowledge_item(item_id: str) -> dict:
        try:
            existing = storage.get_knowledge(item_id)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Knowledge item not found") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        url = str(existing.get("url") or "").strip()
        if not url:
            raise HTTPException(status_code=400, detail="Knowledge item has no URL to fetch")

        try:
            fetched = knowledge.fetch_url_content(url)
            patch: dict = {
                "content": fetched.get("content") or "",
                "sourceType": fetched.get("sourceType") or existing.get("sourceType") or "web",
                "fetchStatus": str(fetched.get("fetchStatus") or "ok"),
                "fetchError": str(fetched.get("fetchError") or ""),
            }
            if (not existing.get("title") or existing.get("title") == url) and fetched.get("title"):
                patch["title"] = fetched["title"]
            return storage.update_knowledge(item_id, patch)
        except (ValueError, urllib.error.URLError, TimeoutError, OSError) as exc:
            return storage.update_knowledge(
                item_id,
                {"fetchStatus": "failed", "fetchError": knowledge._format_fetch_error(exc)},
            )

    @app.post("/api/knowledge/{item_id}/summarize")
    def summarize_knowledge_item(
        item_id: str, body: SummarizeKnowledgeBody | None = None
    ) -> dict:
        body = body or SummarizeKnowledgeBody()
        try:
            return storage.summarize_knowledge(
                item_id,
                provider=body.provider,
                model=body.model,
                effort=body.effort,
            )
        except summarize.SummarizeUnavailable as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Knowledge item not found") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/knowledge/{item_id}/asset")
    def get_knowledge_asset(item_id: str) -> FileResponse:
        try:
            asset = storage.resolve_knowledge_asset(item_id)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        media_type = mimetypes.guess_type(asset.name)[0] or "application/octet-stream"
        return FileResponse(asset, media_type=media_type, filename=asset.name)

    @app.patch("/api/knowledge/{item_id}")
    def update_knowledge(item_id: str, payload: dict) -> dict:
        try:
            return storage.update_knowledge(item_id, payload)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Knowledge item not found") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.delete("/api/knowledge/{item_id}")
    def delete_knowledge(item_id: str) -> dict:
        try:
            storage.delete_knowledge(item_id)
            return {"deleted": True}
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Knowledge item not found") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    # ---------- History ----------

    @app.get("/api/notes/history")
    def list_history(path: str = Query(..., min_length=1)) -> dict:
        try:
            return {"snapshots": storage.list_snapshots(path)}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/notes/history/read")
    def read_history(path: str = Query(..., min_length=1)) -> dict:
        try:
            return {"path": path, "content": storage.read_snapshot(path)}
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Snapshot not found") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/notes/history/save")
    def save_history(body: SaveSnapshotBody) -> dict:
        try:
            saved = storage.save_snapshot(body.path, body.content, keep=body.keep)
            return {"saved": saved is not None, "snapshot": saved}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    # ---------- Assets ----------

    @app.post("/api/notes/assets")
    async def upload_asset(
        notePath: str = Form(...),
        file: UploadFile = File(...),
    ) -> dict:
        try:
            data = await file.read()
            rel = storage.save_image_asset(
                notePath, file.filename or "image.png", file.content_type, data
            )
            return {"relativePath": rel}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/notes/assets/file")
    def get_asset_file(
        notePath: str = Query(..., min_length=1),
        rel: str = Query(..., min_length=1),
    ) -> FileResponse:
        try:
            asset = storage.resolve_asset_file(notePath, rel)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail="Asset not found") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        media_type = mimetypes.guess_type(asset.name)[0] or "application/octet-stream"
        return FileResponse(asset, media_type=media_type)

    @app.post("/api/notes/inline-images")
    def inline_images(body: InlineImagesBody) -> dict:
        try:
            return {"content": storage.inline_note_images(body.path, body.content)}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/profile/interests")
    def get_profile_interests(
        mode: Literal["monthly", "yearly"] = Query("monthly"),
        year: str | None = Query(None),
    ) -> dict:
        try:
            return profile.get_interests_timeline(storage, mode=mode, year=year)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/profile")
    def get_profile() -> dict:
        return profile.get_living_profile(storage)

    @app.post("/api/profile/refresh")
    def refresh_profile() -> dict:
        summary = profile.refresh_living_profile(storage)
        return {
            **summary,
            "timeline": profile.get_interests_timeline(storage, mode="monthly"),
            "profile": profile.get_living_profile(storage),
        }

    # ---------- Search, Session & Legacy Import ----------

    @app.get("/api/search")
    def search(
        q: str = Query("", max_length=200),
        scope: str | None = Query(None),
        project: str | None = Query(None),
        includeHidden: bool = Query(False),
        limit: int = Query(30, ge=1, le=100),
    ) -> dict:
        return {
            "results": storage.search(
                q,
                scope=scope,
                project_slug=project,
                include_hidden=includeHidden,
                limit=limit,
            )
        }

    @app.get("/api/session")
    def get_session() -> dict:
        return {"session": storage.load_session()}

    @app.put("/api/session")
    def put_session(payload: dict) -> dict:
        return storage.save_session(payload)

    @app.post("/api/import-legacy")
    def import_legacy(body: ImportLegacyBody) -> dict:
        source = (
            Path(body.sourceDir)
            if body.sourceDir
            else (Path.home() / "Documents" / "PlainMark")
        )
        try:
            return storage.import_legacy_folder(source)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=f"Not found: {exc}") from exc

    @app.post("/api/system/pick-folder")
    def pick_folder(body: PickFolderBody | None = None) -> dict:
        try:
            picked = _pick_folder_native(body.initialPath if body else None)
            return {"path": picked, "cancelled": picked is None}
        except RuntimeError as exc:
            _log_app_error(storage.root, "system.pick_folder", exc)
            status = 501 if os.name != "nt" else 500
            raise HTTPException(status_code=status, detail=str(exc)) from exc
        except (subprocess.SubprocessError, OSError) as exc:
            _log_app_error(storage.root, "system.pick_folder", exc)
            raise HTTPException(status_code=500, detail=str(exc)) from exc

    # ---------- Serve built frontend when dist/ exists ----------
    static_root = config.dist_dir()
    if static_root.is_dir() and (static_root / "index.html").is_file():
        assets_dir = static_root / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

        @app.get("/{full_path:path}")
        def serve_spa(full_path: str) -> FileResponse:
            candidate = (static_root / full_path).resolve()
            try:
                candidate.relative_to(static_root.resolve())
                if full_path and candidate.is_file():
                    return FileResponse(candidate)
            except ValueError:
                pass
            return FileResponse(static_root / "index.html")

    return app


app = create_app()
