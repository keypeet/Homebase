"""Silent Windows Desktop App launcher for Homebase (PlainMark v2).

Starts the local FastAPI backend silently in the background (reused across
launches and stoppable via `--stop`), and opens Edge or Chrome in an isolated
frameless `--app` window without blocking on Edge's multi-process handoff.
"""
import argparse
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
APP_DATA_DIR = Path(os.environ.get("LOCALAPPDATA", str(ROOT))) / "PlainMark"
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


def _health_ok(host: str, port: int) -> bool:
    url = f"http://{host}:{port}/api/health"
    try:
        with urllib.request.urlopen(url, timeout=0.5) as resp:
            return resp.status == 200
    except (OSError, urllib.error.URLError, ValueError):
        return False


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


def stop_server() -> int:
    if not PID_FILE.is_file():
        return 0
    try:
        pid = int(PID_FILE.read_text(encoding="utf-8").strip())
    except ValueError:
        PID_FILE.unlink(missing_ok=True)
        return 0
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(pid)],
            capture_output=True,
            creationflags=flags,
        )
    else:
        try:
            os.kill(pid, 15)
        except OSError:
            pass
    PID_FILE.unlink(missing_ok=True)
    return 0


def start_server(port: int, data_dir: str = "") -> bool:
    """Start the local FastAPI backend if needed. Returns True if spawned here."""
    if _health_ok("127.0.0.1", port):
        return False

    APP_DATA_DIR.mkdir(parents=True, exist_ok=True)
    env = os.environ.copy()
    env["PLAINMARK_PORT"] = str(port)
    if data_dir:
        env["PLAINMARK_DATA_DIR"] = data_dir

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
    ap.add_argument("--data-dir", default="", help="override PlainMark data directory")
    ap.add_argument("--stop", action="store_true", help="stop the background server")
    args = ap.parse_args(argv)
    if args.stop:
        return stop_server()
    start_server(args.port, args.data_dir)
    open_app_window(args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
