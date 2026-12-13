"""Silent Windows Desktop App launcher for Homebase.

Starts the local FastAPI backend silently in the background (reused across
launches and stoppable via `--stop`), and opens Edge or Chrome in an isolated
frameless `--app` window without blocking on Edge's multi-process handoff.
"""
import argparse
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT / "backend"
DEFAULT_PORT = 4985
APP_DATA_DIR = Path(os.environ.get("LOCALAPPDATA", str(ROOT))) / "Homebase"
PID_FILE = APP_DATA_DIR / "backend.pid"
LOG_FILE = APP_DATA_DIR / "backend.log"
PROFILE_DIR = APP_DATA_DIR / "EdgeApp"


def _venv_pythonw() -> str:
    scripts_dir = BACKEND_DIR / ".venv" / "Scripts"
    for name in ("pythonw.exe", "python.exe"):
        cand = scripts_dir / name
        if cand.is_file():
            return str(cand)
    return sys.executable


def _fetch_health(host: str, port: int) -> dict | None:
    url = f"http://{host}:{port}/api/health"
    try:
        with urllib.request.urlopen(url, timeout=0.8) as resp:
            if resp.status != 200:
                return None
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
            if isinstance(data, dict) and data.get("status") == "ok":
                return data
            return None
    except (OSError, urllib.error.URLError, ValueError):
        return None


def _health_ok(host: str, port: int) -> bool:
    return _fetch_health(host, port) is not None


def _disk_mtimes() -> tuple[float, float]:
    code_mtime = 0.0
    app_dir = BACKEND_DIR / "app"
    if app_dir.is_dir():
        for py_file in app_dir.glob("*.py"):
            try:
                code_mtime = max(code_mtime, py_file.stat().st_mtime)
            except OSError:
                pass
    dist_index = ROOT / "dist" / "index.html"
    dist_mtime = 0.0
    try:
        if dist_index.is_file():
            dist_mtime = dist_index.stat().st_mtime
    except OSError:
        pass
    return code_mtime, dist_mtime


def _is_server_stale(health: dict) -> bool:
    code_mtime, dist_mtime = _disk_mtimes()
    srv_code = health.get("codeMtime")
    srv_dist = health.get("distMtime")
    if srv_code is None:
        return True
    if code_mtime > float(srv_code) + 0.5:
        return True
    if dist_mtime > 0 and (srv_dist is None or dist_mtime > float(srv_dist) + 0.5):
        return True
    return False


def _port_listener_pid(port: int) -> int | None:
    if os.name != "nt":
        return None
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-Command",
                f"(Get-NetTCPConnection -LocalPort {int(port)} -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty OwningProcess)",
            ],
            capture_output=True,
            text=True,
            timeout=5,
            creationflags=flags,
            check=False,
        )
        raw = (proc.stdout or "").strip()
        return int(raw) if raw.isdigit() else None
    except (subprocess.SubprocessError, OSError, ValueError):
        return None


def _find_app_browser() -> str | None:
    local = Path(os.environ.get("LOCALAPPDATA", "")) if os.environ.get("LOCALAPPDATA") else None
    candidates = [
        Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
        Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
        Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
        Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
    ]
    if local:
        candidates.extend([
            local / "Microsoft" / "Edge" / "Application" / "msedge.exe",
            local / "Google" / "Chrome" / "Application" / "chrome.exe",
        ])
    for cand in candidates:
        if cand.is_file():
            return str(cand)
    return None


def _kill_pid(pid: int) -> None:
    if pid <= 0:
        return
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(pid)],
            capture_output=True,
            creationflags=flags,
            check=False,
        )
    else:
        try:
            os.kill(pid, 15)
        except OSError:
            pass


def stop_server(port: int = DEFAULT_PORT) -> int:
    pids: list[int] = []
    health = _fetch_health("127.0.0.1", port)
    if health and isinstance(health.get("pid"), int):
        pids.append(int(health["pid"]))
    if PID_FILE.is_file():
        try:
            pids.append(int(PID_FILE.read_text(encoding="utf-8").strip()))
        except ValueError:
            pass
    listener_pid = _port_listener_pid(port)
    if listener_pid:
        pids.append(listener_pid)

    seen: set[int] = set()
    for pid in pids:
        if pid not in seen:
            seen.add(pid)
            _kill_pid(pid)

    PID_FILE.unlink(missing_ok=True)
    deadline = time.monotonic() + 5.0
    while time.monotonic() < deadline and _health_ok("127.0.0.1", port):
        time.sleep(0.15)
    return 0


def start_server(port: int, data_dir: str = "", restart: bool = False) -> bool:
    """Start or restart the local FastAPI backend if missing or stale. Returns True if spawned."""
    health = _fetch_health("127.0.0.1", port)
    if health is not None:
        if not restart and not _is_server_stale(health):
            return False
        stop_server(port)

    APP_DATA_DIR.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["HOMEBASE_PORT"] = str(port)
    if data_dir:
        env["HOMEBASE_DATA_DIR"] = data_dir

    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
    logf = LOG_FILE.open("ab")
    try:
        proc = subprocess.Popen(
            [_venv_pythonw(), "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)],
            cwd=str(BACKEND_DIR),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=logf,
            stderr=logf,
            creationflags=flags,
            close_fds=True,
        )
        PID_FILE.write_text(str(proc.pid), encoding="utf-8")
    finally:
        logf.close()

    deadline = time.monotonic() + 10.0
    while time.monotonic() < deadline:
        if _health_ok("127.0.0.1", port):
            return True
        if proc.poll() is not None:
            break
        time.sleep(0.2)
    return True


def open_app_window(port: int) -> None:
    url = f"http://127.0.0.1:{port}"
    browser = _find_app_browser()
    if browser:
        PROFILE_DIR.mkdir(parents=True, exist_ok=True)
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        subprocess.Popen(
            [
                browser,
                f"--app={url}",
                f"--user-data-dir={PROFILE_DIR}",
                "--no-first-run",
                "--no-default-browser-check",
                "--disable-background-mode",
                "--window-size=1280,840",
            ],
            cwd=str(ROOT),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=flags,
        )
    else:
        webbrowser.open(url)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Launch Homebase as a Windows desktop app.")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT, help="server port (default: 4985)")
    ap.add_argument("--data-dir", default="", help="override Homebase data directory")
    ap.add_argument("--restart", action="store_true", help="force restart running backend")
    ap.add_argument("--stop", action="store_true", help="stop the background server")
    args = ap.parse_args(argv)
    if args.stop:
        return stop_server(args.port)
    start_server(args.port, args.data_dir, restart=args.restart)
    open_app_window(args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
