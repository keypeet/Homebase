"""Configurable daily sync job with step isolation, PID lock self-repair, and Task Scheduler."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import traceback
import uuid
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

from . import backup, config, profile

if TYPE_CHECKING:
    from .storage import WorkspaceStorage

TASK_NAME = "Homebase-DailySync"
VALID_STEPS = ("scanRepos", "aiInsights", "refreshProfile", "backup")
TIME_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
HEALTH_FILE = "nightly_health.json"
LOCK_FILE = "nightly.lock"


def _atomic_write_json(target: Path, data: object) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f".{target.name}.{uuid.uuid4().hex[:8]}.tmp")
    text = json.dumps(data, ensure_ascii=False, indent=2)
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


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        try:
            import ctypes

            handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
            if not handle:
                return False
            ctypes.windll.kernel32.CloseHandle(handle)
            return True
        except (AttributeError, OSError):
            return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def acquire_lock(lock_path: Path) -> bool:
    """Acquire PID lock file, auto-repairing stale locks left by crashed processes."""
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    if lock_path.exists():
        try:
            old_pid = int(lock_path.read_text(encoding="utf-8").strip())
        except (OSError, ValueError):
            old_pid = 0
        if old_pid and _pid_alive(old_pid):
            return False
    lock_path.write_text(str(os.getpid()), encoding="utf-8")
    return True


def release_lock(lock_path: Path) -> None:
    try:
        if lock_path.exists() and lock_path.read_text(encoding="utf-8").strip() == str(os.getpid()):
            lock_path.unlink()
    except OSError:
        pass


def health_path(data_root: Path) -> Path:
    return data_root / HEALTH_FILE


def read_health(data_root: Path) -> dict:
    path = health_path(data_root)
    default = {
        "status": "never",
        "date": "",
        "startedAt": "",
        "finishedAt": "",
        "trigger": "",
        "ranSteps": [],
        "failedSteps": [],
        "pendingAiScopes": [],
        "stepResults": {},
        "message": "ยังไม่เคยรันอัตโนมัติ",
    }
    if not path.is_file():
        return default
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            return {**default, **loaded}
    except (OSError, ValueError, TypeError):
        pass
    return default


def read_log_tail(data_root: Path, max_lines: int = 40) -> str:
    logs_dir = data_root / "logs"
    if not logs_dir.is_dir():
        return ""
    logs = sorted(logs_dir.glob("nightly-*.log"))
    if not logs:
        return ""
    try:
        lines = logs[-1].read_text(encoding="utf-8", errors="replace").splitlines()
        return "\n".join(lines[-max_lines:])
    except OSError:
        return ""


def _enabled_steps_from_settings(settings: dict) -> list[str]:
    sched = (settings.get("sync") or {}).get("schedule") or {}
    steps_cfg = sched.get("steps") or {}
    defaults = {
        "scanRepos": True,
        "aiInsights": True,
        "refreshProfile": True,
        "backup": False,
    }
    return [
        step
        for step in VALID_STEPS
        if bool(steps_cfg.get(step, defaults.get(step, False)))
    ]


def run_nightly(
    storage: WorkspaceStorage,
    *,
    steps: list[str] | None = None,
    retry_failed: bool = False,
    force: bool = False,
    trigger: str = "manual",
) -> dict:
    """Run configured daily sync steps with isolation, health recording, and AI warning."""
    now = datetime.now()
    today_str = now.strftime("%Y-%m-%d")
    prev_health = read_health(storage.root)

    if (
        trigger == "scheduled"
        and prev_health.get("date") == today_str
        and prev_health.get("status") == "ok"
    ):
        return {**prev_health, "skipped": True, "skipReason": "already_ran_today"}

    lock_file = storage.root / LOCK_FILE
    if not acquire_lock(lock_file):
        return {
            **prev_health,
            "skipped": True,
            "skipReason": "locked",
            "message": "มีรอบอัตโนมัติกำลังทำงานอยู่แล้ว",
        }

    logs_dir = storage.root / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    log_file = logs_dir / f"nightly-{today_str}.log"

    def log(msg: str) -> None:
        stamp = datetime.now().strftime("%H:%M:%S")
        with open(log_file, "a", encoding="utf-8") as fh:
            fh.write(f"{stamp} {msg}\n")

    started_iso = now.isoformat(timespec="seconds")
    settings = storage.get_settings()

    if retry_failed:
        prev_failed = [s for s in (prev_health.get("failedSteps") or []) if s in VALID_STEPS]
        if not prev_failed and prev_health.get("pendingAiScopes"):
            prev_failed = ["aiInsights"]
        target_steps = prev_failed or _enabled_steps_from_settings(settings)
    elif steps is not None:
        target_steps = [s for s in steps if s in VALID_STEPS]
    else:
        target_steps = _enabled_steps_from_settings(settings)

    ran_steps: list[str] = []
    failed_steps: list[str] = []
    hard_errors: list[str] = []
    pending_ai_scopes: list[dict] = []
    step_results: dict[str, dict] = {}

    try:
        log(f"nightly start trigger={trigger} steps={target_steps}")
        for step in target_steps:
            ran_steps.append(step)
            try:
                if step == "scanRepos":
                    res = storage.scan_project_repos("all")
                    step_results[step] = {"status": "ok", **res}
                    log(f"scanRepos ok: {res}")
                elif step == "aiInsights":
                    res = storage.smart_sync(
                        scope="all",
                        force=force or retry_failed,
                        run_ai=True,
                        include_repo_context=True,
                    )
                    items = res.get("results") or []
                    unavailable = [
                        {
                            "scope": item.get("scope"),
                            "error": item.get("error") or "ค่ายหลักไม่พร้อมใช้งาน",
                        }
                        for item in items
                        if item.get("status") == "ai_unavailable"
                    ]
                    synced_n = sum(1 for item in items if item.get("status") == "synced")
                    skipped_n = sum(1 for item in items if item.get("status") == "skipped")
                    if unavailable:
                        pending_ai_scopes.extend(unavailable)
                        failed_steps.append(step)
                        step_results[step] = {
                            "status": "ai_unavailable",
                            "synced": synced_n,
                            "skipped": skipped_n,
                            "pendingAiScopes": unavailable,
                        }
                        log(f"aiInsights warning: unavailable={len(unavailable)}")
                    else:
                        step_results[step] = {
                            "status": "ok",
                            "synced": synced_n,
                            "skipped": skipped_n,
                        }
                        log(f"aiInsights ok: synced={synced_n} skipped={skipped_n}")
                elif step == "refreshProfile":
                    res = profile.refresh_living_profile(storage)
                    step_results[step] = {"status": "ok", **res}
                    log(f"refreshProfile ok: {res}")
                elif step == "backup":
                    bcfg = settings.get("backup") or {}
                    dest = str(bcfg.get("destination") or "").strip()
                    if not dest:
                        step_results[step] = {"status": "skipped", "reason": "no_destination"}
                        log("backup skipped: no destination configured")
                    else:
                        res = backup.run_backup(
                            storage.root,
                            Path(dest),
                            keep_daily=int(bcfg.get("keepDaily", 7)),
                            keep_weekly=int(bcfg.get("keepWeekly", 4)),
                        )
                        step_results[step] = {"status": "ok", **res}
                        log(f"backup ok: {res}")
            except Exception as exc:  # noqa: BLE001
                failed_steps.append(step)
                hard_errors.append(step)
                step_results[step] = {"status": "error", "error": str(exc)}
                log(f"step {step} failed: {exc}\n{traceback.format_exc()}")

        if hard_errors:
            overall_status = "error"
            message = f"พบข้อผิดพลาดในขั้นตอน: {', '.join(hard_errors)}"
        elif pending_ai_scopes:
            overall_status = "warning"
            message = (
                f"ยังไม่ได้รัน AI สรุป ({len(pending_ai_scopes)} ขอบเขต) — "
                "ค่ายหลักไม่พร้อมใช้งาน กดรันย้อนหลังได้"
            )
        else:
            overall_status = "ok"
            message = "รันอัปเดตประจำวันเรียบร้อยแล้ว"

        health_doc = {
            "status": overall_status,
            "date": today_str,
            "startedAt": started_iso,
            "finishedAt": datetime.now().isoformat(timespec="seconds"),
            "trigger": trigger,
            "ranSteps": ran_steps,
            "failedSteps": failed_steps,
            "pendingAiScopes": pending_ai_scopes,
            "stepResults": step_results,
            "message": message,
        }
        _atomic_write_json(health_path(storage.root), health_doc)
        log(f"nightly end status={overall_status}")
        return health_doc
    finally:
        release_lock(lock_file)


def _resolve_pythonw() -> Path:
    exe = Path(sys.executable)
    candidate = exe.with_name("pythonw.exe")
    return candidate if candidate.is_file() else exe


def _run_ps_json(script: str, env_vars: dict[str, str] | None = None) -> dict:
    if os.name != "nt":
        return {"supported": False, "registered": False}
    env = dict(os.environ)
    if env_vars:
        env.update(env_vars)
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc = subprocess.run(
        ["powershell.exe", "-NoProfile", "-Command", script],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
        env=env,
        creationflags=flags,
        check=False,
    )
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip() or f"exit {proc.returncode}"
        raise RuntimeError(detail)
    raw = (proc.stdout or "").strip()
    if not raw:
        return {"supported": True, "registered": False}
    return json.loads(raw)


def get_task_status() -> dict:
    """Inspect Windows Task Scheduler entry Homebase-DailySync."""
    if os.name != "nt":
        return {
            "supported": False,
            "registered": False,
            "scheduledTime": None,
            "state": "unsupported",
            "nextRunTime": None,
            "lastRunTime": None,
            "lastTaskResult": None,
        }
    script = (
        "$t = Get-ScheduledTask -TaskName $env:HOMEBASE_TASK_NAME -ErrorAction SilentlyContinue; "
        "if (-not $t) { "
        "@{ supported = $true; registered = $false; scheduledTime = $null; state = 'missing'; "
        "nextRunTime = $null; lastRunTime = $null; lastTaskResult = $null } "
        "| ConvertTo-Json -Compress; "
        "exit 0 }; "
        "$info = Get-ScheduledTaskInfo -TaskName $env:HOMEBASE_TASK_NAME; "
        "$daily = $t.Triggers | Where-Object { $_.StartBoundary } | Select-Object -First 1; "
        "$timeStr = $null; "
        "if ($daily -and $daily.StartBoundary) { "
        "try { $timeStr = ([datetime]$daily.StartBoundary).ToString('HH:mm') } catch {} }; "
        "$nextStr = if ($info.NextRunTime -and $info.NextRunTime.Year -gt 1999) { "
        "$info.NextRunTime.ToString('s') } else { $null }; "
        "$lastStr = if ($info.LastRunTime -and $info.LastRunTime.Year -gt 1999) { "
        "$info.LastRunTime.ToString('s') } else { $null }; "
        "@{ supported = $true; registered = $true; scheduledTime = $timeStr; "
        "state = [string]$t.State; nextRunTime = $nextStr; lastRunTime = $lastStr; "
        "lastTaskResult = [int]$info.LastTaskResult } | ConvertTo-Json -Compress"
    )
    return _run_ps_json(script, {"HOMEBASE_TASK_NAME": TASK_NAME})


def register_scheduled_task(time_str: str = "05:00", *, run_at_logon: bool = True) -> dict:
    """Register or update Windows Task Scheduler task Homebase-DailySync."""
    cleaned = (time_str or "05:00").strip()
    if not TIME_RE.match(cleaned):
        raise ValueError("Time must be in HH:MM (24-hour) format")
    if os.name != "nt":
        raise RuntimeError("Windows Task Scheduler is only supported on Windows")

    backend_dir = str(Path(__file__).resolve().parent.parent)
    python_bin = str(_resolve_pythonw())
    script = (
        "$ErrorActionPreference = 'Stop'; "
        "$action = New-ScheduledTaskAction -Execute $env:HOMEBASE_TASK_BIN "
        "-Argument '-m app.nightly --scheduled' -WorkingDirectory $env:HOMEBASE_TASK_DIR; "
        "$triggers = @((New-ScheduledTaskTrigger -Daily -At $env:HOMEBASE_TASK_TIME)); "
        "if ($env:HOMEBASE_TASK_LOGON -eq '1') { "
        "$triggers += (New-ScheduledTaskTrigger -AtLogOn -User $env:USERNAME) }; "
        "$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable "
        "-AllowStartIfOnBatteries -DontStopIfGoingOnBatteries "
        "-ExecutionTimeLimit (New-TimeSpan -Hours 1) -MultipleInstances IgnoreNew; "
        "$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME "
        "-LogonType Interactive -RunLevel Limited; "
        "Register-ScheduledTask -TaskName $env:HOMEBASE_TASK_NAME -Action $action "
        "-Trigger $triggers -Settings $settings -Principal $principal "
        "-Description 'Homebase daily repo scan, AI insights, living profile, and backup' "
        "-Force | Out-Null"
    )
    _run_ps_json(
        script,
        {
            "HOMEBASE_TASK_NAME": TASK_NAME,
            "HOMEBASE_TASK_BIN": python_bin,
            "HOMEBASE_TASK_DIR": backend_dir,
            "HOMEBASE_TASK_TIME": cleaned,
            "HOMEBASE_TASK_LOGON": "1" if run_at_logon else "0",
        },
    )
    return get_task_status()


def unregister_scheduled_task() -> dict:
    """Remove Windows Task Scheduler task Homebase-DailySync if present."""
    if os.name != "nt":
        return get_task_status()
    script = (
        "Unregister-ScheduledTask -TaskName $env:HOMEBASE_TASK_NAME "
        "-Confirm:$false -ErrorAction SilentlyContinue"
    )
    _run_ps_json(script, {"HOMEBASE_TASK_NAME": TASK_NAME})
    return get_task_status()


def main(argv: list[str] | None = None) -> int:
    from .storage import WorkspaceStorage

    parser = argparse.ArgumentParser(description="Homebase daily sync runner")
    parser.add_argument("--scheduled", action="store_true")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--retry-failed", action="store_true")
    parser.add_argument("--data-root", type=str, default=None)
    args = parser.parse_args(argv)

    root = Path(args.data_root) if args.data_root else config.default_data_root()
    storage = WorkspaceStorage(root)
    result = run_nightly(
        storage,
        retry_failed=args.retry_failed,
        force=args.force,
        trigger="scheduled" if args.scheduled else "manual",
    )
    return 1 if result.get("status") == "error" else 0


if __name__ == "__main__":
    raise SystemExit(main())
