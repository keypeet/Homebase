"""Real OS and live HTTP smoke verification for Homebase (no mocking, no real data touched)."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"


def _configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def _backend_python() -> str:
    cand = BACKEND_DIR / ".venv" / "Scripts" / "python.exe"
    return str(cand if cand.is_file() else Path(sys.executable))


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _latest_mtime(root: Path) -> float:
    latest = 0.0
    if not root.exists():
        return latest
    for item in root.rglob("*"):
        if item.is_file():
            try:
                latest = max(latest, item.stat().st_mtime)
            except OSError:
                pass
    return latest


def _http_json(
    url: str,
    *,
    method: str = "GET",
    payload: object | None = None,
    timeout: float = 15.0,
) -> tuple[int, Any]:
    data = None
    headers = {}
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json; charset=utf-8"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return resp.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"{method} {url} -> HTTP {exc.code}: {body[:300]}") from exc


def _http_text(url: str, *, timeout: float = 10.0) -> tuple[int, str]:
    req = urllib.request.Request(url, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status, resp.read().decode("utf-8", errors="replace")


def _run_git(repo_dir: Path, args: list[str]) -> None:
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc = subprocess.run(
        ["git", "-C", str(repo_dir), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=flags,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {proc.stderr or proc.stdout}")


def _create_temp_git_repo(repo_dir: Path) -> None:
    repo_dir.mkdir(parents=True, exist_ok=True)
    _run_git(repo_dir, ["init", "-b", "main"])
    _run_git(repo_dir, ["config", "user.name", "SmokeTester"])
    _run_git(repo_dir, ["config", "user.email", "smoke@example.local"])
    (repo_dir / "README.md").write_text("# Demo Repo\nSmoke test repo", encoding="utf-8")
    (repo_dir / "STATE.md").write_text("Next: verify real git scan\n", encoding="utf-8")
    (repo_dir / "AGENTS.md").write_text("Rule: fail loudly\n", encoding="utf-8")
    _run_git(repo_dir, ["add", "."])
    _run_git(repo_dir, ["commit", "-m", "Initial commit"])
    (repo_dir / "work.txt").write_text("thai smoke line\n", encoding="utf-8")
    _run_git(repo_dir, ["add", "work.txt"])
    _run_git(repo_dir, ["commit", "-m", "อัปเดตงานภาษาไทย"])


class SmokeReporter:
    def __init__(self) -> None:
        self.failures: list[str] = []
        self.warnings: list[str] = []
        self.passes: list[str] = []

    def check(self, name: str, fn) -> bool:
        t0 = time.monotonic()
        try:
            detail = fn()
            elapsed = time.monotonic() - t0
            suffix = f" ({detail})" if detail else ""
            print(f"[PASS] {name}{suffix} [{elapsed:.2f}s]")
            self.passes.append(name)
            return True
        except Exception as exc:
            elapsed = time.monotonic() - t0
            print(f"[FAIL] {name}: {exc} [{elapsed:.2f}s]")
            self.failures.append(f"{name}: {exc}")
            return False

    def warn(self, name: str, detail: str) -> None:
        print(f"[WARN] {name}: {detail}")
        self.warnings.append(f"{name}: {detail}")


def check_dist_freshness() -> str:
    dist_index = REPO_ROOT / "dist" / "index.html"
    if not dist_index.is_file():
        raise AssertionError("dist/index.html missing — run npm.cmd run build")
    src_mtime = _latest_mtime(REPO_ROOT / "src")
    dist_mtime = dist_index.stat().st_mtime
    if src_mtime > dist_mtime + 1.0:
        raise AssertionError(
            f"dist/index.html is older than src/ ({dist_mtime:.0f} < {src_mtime:.0f}) — rebuild needed"
        )
    return "dist/index.html is up to date"


def check_folder_picker_preflight() -> str:
    py = _backend_python()
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    code = (
        "import subprocess, sys; "
        "from pathlib import Path; "
        "sys.path.insert(0, str(Path.cwd())); "
        "from app.main import _build_folder_picker_script; "
        "s = _build_folder_picker_script(run_dialog=False); "
        "p = subprocess.run([sys.executable, '-c', s], capture_output=True, text=True, "
        "encoding='utf-8', creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0), check=False); "
        "assert p.returncode == 0, f'rc={p.returncode} err={p.stderr}'; "
        "assert 'PICKER_PREFLIGHT_OK' in p.stdout, f'out={p.stdout}'; "
        "assert not p.stderr.strip(), f'stderr={p.stderr}'"
    )
    proc = subprocess.run(
        [py, "-c", code],
        cwd=str(BACKEND_DIR),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=20,
        creationflags=flags,
        check=False,
    )
    if proc.returncode != 0:
        raise AssertionError(proc.stderr.strip() or proc.stdout.strip() or f"exit {proc.returncode}")
    return "tkinter dialog preflight OK"


def check_task_scheduler_preflight() -> str:
    py = _backend_python()
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    code = (
        "import json, sys; "
        "from pathlib import Path; "
        "sys.path.insert(0, str(Path.cwd())); "
        "from app import nightly; "
        "res = nightly.get_task_status(); "
        "required = {'supported','registered','state','scheduledTime','nextRunTime','lastTaskResult'}; "
        "missing = required - set(res.keys()); "
        "assert not missing, f'missing keys: {missing}'; "
        "print(json.dumps({'supported': res['supported'], 'registered': res['registered'], 'state': res['state']}))"
    )
    proc = subprocess.run(
        [py, "-c", code],
        cwd=str(BACKEND_DIR),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=25,
        creationflags=flags,
        check=False,
    )
    if proc.returncode != 0:
        raise AssertionError(proc.stderr.strip() or proc.stdout.strip() or f"exit {proc.returncode}")
    return proc.stdout.strip().splitlines()[-1]


def check_git_scanner_preflight(repo_dir: Path) -> str:
    _create_temp_git_repo(repo_dir)
    py = _backend_python()
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    code = (
        "import json, sys; "
        "from pathlib import Path; "
        "sys.path.insert(0, str(Path.cwd())); "
        "from app import repo_context; "
        f"snap = repo_context.collect_repo_context([{str(repo_dir)!r}]); "
        "r = snap['repos'][0]; "
        "assert r['exists'] and r['isGit'], r; "
        "assert len(r['commits']) == 2, f'expected 2 commits, got {len(r[\"commits\"])}'; "
        "assert set(r['docs'].keys()) == {'README.md', 'STATE.md', 'AGENTS.md'}, r['docs'].keys(); "
        "print(f\"branch={r['branch']} commits={len(r['commits'])} docs={len(r['docs'])}\")"
    )
    proc = subprocess.run(
        [py, "-c", code],
        cwd=str(BACKEND_DIR),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=20,
        creationflags=flags,
        check=False,
    )
    if proc.returncode != 0:
        raise AssertionError(proc.stderr.strip() or proc.stdout.strip() or f"exit {proc.returncode}")
    return proc.stdout.strip().splitlines()[-1]


def check_live_uvicorn_flow(tmp_root: Path, git_repo_dir: Path) -> str:
    data_dir = (tmp_root / "HomebaseData").resolve()
    real_homebase_data = (Path.home() / "HomebaseData").resolve()
    if data_dir == real_homebase_data:
        raise RuntimeError("Safety abort: temp data dir matches real HomebaseData")
    data_dir.mkdir(parents=True, exist_ok=True)

    port = _free_port()
    base_url = f"http://127.0.0.1:{port}"
    py = _backend_python()
    env = os.environ.copy()
    env["HOMEBASE_DATA_DIR"] = str(data_dir)
    env["HOMEBASE_PORT"] = str(port)
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    proc = subprocess.Popen(
        [py, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)],
        cwd=str(BACKEND_DIR),
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=flags,
    )
    try:
        health = None
        deadline = time.monotonic() + 20.0
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                out = proc.stdout.read() if proc.stdout else ""
                raise RuntimeError(f"uvicorn exited early ({proc.returncode}): {out[:400]}")
            try:
                status, health = _http_json(f"{base_url}/api/health", timeout=1.5)
                if status == 200 and health.get("status") == "ok":
                    break
            except Exception:
                time.sleep(0.2)
        if not health or health.get("status") != "ok":
            raise RuntimeError("Timed out waiting for live uvicorn /api/health")

        if Path(health["dataRoot"]).resolve() != data_dir:
            raise AssertionError(f"Hard-guard failed: dataRoot={health['dataRoot']} != {data_dir}")
        for key in ("pid", "startedAt", "codeMtime"):
            if key not in health:
                raise AssertionError(f"/api/health missing {key}")

        # Verify built SPA + asset serving
        st_html, html = _http_text(f"{base_url}/")
        if st_html != 200 or "<div" not in html.lower():
            raise AssertionError("GET / did not serve valid SPA HTML")
        asset_match = re.search(r'(/assets/[^"\'\s>]+)', html)
        if not asset_match:
            raise AssertionError("No /assets/... reference found in served index.html")
        st_asset, _ = _http_text(f"{base_url}{asset_match.group(1)}")
        if st_asset != 200:
            raise AssertionError(f"Asset {asset_match.group(1)} returned {st_asset}")

        # Multi-folder CRUD + patch clearing
        f1 = str(tmp_root / "proj-a")
        f2 = str(tmp_root / "proj-b")
        _, proj = _http_json(
            f"{base_url}/api/projects",
            method="POST",
            payload={"name": "SmokeProj", "repoPaths": [f1, f2]},
        )
        slug = proj["slug"]
        if proj.get("repoPaths") != [f1, f2] or proj.get("repoPath") != f1:
            raise AssertionError(f"Unexpected initial repoPaths: {proj}")

        _, renamed = _http_json(
            f"{base_url}/api/projects/{urllib.parse.quote(slug)}",
            method="PATCH",
            payload={"name": "SmokeProj2"},
        )
        slug = renamed["slug"]
        if renamed.get("repoPaths") != [f1, f2]:
            raise AssertionError("Rename-only PATCH unexpectedly dropped repoPaths")

        _, cleared = _http_json(
            f"{base_url}/api/projects/{urllib.parse.quote(slug)}",
            method="PATCH",
            payload={"repoPaths": []},
        )
        if cleared.get("repoPaths") != [] or cleared.get("repoPath") is not None:
            raise AssertionError(f"Clearing repoPaths failed: {cleared}")

        _, linked = _http_json(
            f"{base_url}/api/projects/{urllib.parse.quote(slug)}",
            method="PATCH",
            payload={"repoPaths": [str(git_repo_dir)]},
        )
        if linked.get("repoPaths") != [str(git_repo_dir)]:
            raise AssertionError("Re-linking git repo failed")

        # Scope isolation: notes + scratches
        _, g_note = _http_json(
            f"{base_url}/api/notes",
            method="POST",
            payload={"scope": "general", "title": "GeneralNote"},
        )
        _, p_note = _http_json(
            f"{base_url}/api/notes",
            method="POST",
            payload={"scope": f"project:{slug}", "title": "ProjNote"},
        )
        _http_json(
            f"{base_url}/api/notes/write",
            method="POST",
            payload={"path": p_note["path"], "content": "# ทดสอบ\nคำค้นหาเฉพาะสมุทรปราการ"},
        )
        _, g_list = _http_json(f"{base_url}/api/notes?scope=general")
        _, p_list = _http_json(
            f"{base_url}/api/notes?scope={urllib.parse.quote(f'project:{slug}')}"
        )
        if any(n["path"] == p_note["path"] for n in g_list["notes"]):
            raise AssertionError("Project note leaked into general notes scope")
        if any(n["path"] == g_note["path"] for n in p_list["notes"]):
            raise AssertionError("General note leaked into project notes scope")

        _, g_sc = _http_json(
            f"{base_url}/api/scratches",
            method="POST",
            payload={"title": "GenScratch", "scope": "general"},
        )
        _, p_sc = _http_json(
            f"{base_url}/api/scratches",
            method="POST",
            payload={"title": "ProjScratch", "scope": f"project:{slug}"},
        )
        _, g_sc_list = _http_json(f"{base_url}/api/scratches?scope=general")
        _, p_sc_list = _http_json(
            f"{base_url}/api/scratches?scope={urllib.parse.quote(f'project:{slug}')}"
        )
        if {s["id"] for s in g_sc_list["scratches"]} != {g_sc["id"]}:
            raise AssertionError("General scratches not isolated")
        if {s["id"] for s in p_sc_list["scratches"]} != {p_sc["id"]}:
            raise AssertionError("Project scratches not isolated")

        # Thai FTS5 search
        q_thai = urllib.parse.quote("สมุทรปราการ")
        _, search_res = _http_json(f"{base_url}/api/search?q={q_thai}")
        if not any(hit["path"] == p_note["path"] for hit in search_res.get("results", [])):
            raise AssertionError(f"Thai search missed written note: {search_res}")

        # Nightly scan + profile update
        _, nightly_res = _http_json(
            f"{base_url}/api/nightly/run",
            method="POST",
            payload={"steps": ["scanRepos", "refreshProfile"], "force": True},
        )
        if nightly_res["health"]["status"] != "ok":
            raise AssertionError(f"Nightly scan/profile failed: {nightly_res['health']}")
        _, prof_res = _http_json(f"{base_url}/api/profile")
        profile_md = (prof_res.get("activeProjectsContext") or {}).get("content") or ""
        if str(git_repo_dir) not in profile_md:
            raise AssertionError("Living profile did not include scanned git repo path")

        # Fail-loudly AI unavailable (no silent fallback)
        dead_port = _free_port()
        _http_json(
            f"{base_url}/api/settings",
            method="PUT",
            payload={
                "ai": {
                    "lmsBaseUrl": f"http://127.0.0.1:{dead_port}",
                    "insights": {"provider": "lms", "model": "nonexistent", "effort": "medium"},
                }
            },
        )
        _, sync_res = _http_json(
            f"{base_url}/api/sync/smart",
            method="POST",
            payload={
                "scope": f"project:{slug}",
                "force": True,
                "runAi": True,
                "provider": "lms",
                "includeRepoContext": True,
            },
        )
        statuses = [r.get("status") for r in sync_res.get("results", [])]
        if "ai_unavailable" not in statuses:
            raise AssertionError(f"Expected ai_unavailable when LMS unreachable, got {statuses}")
        err_log = data_dir / "logs" / "app-errors.log"
        if not err_log.is_file():
            raise AssertionError("Expected logs/app-errors.log to record AI unavailability")

        return f"port={port}, CRUD/scopes/FTS5/nightly/fail-loudly verified"
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)


def check_live_instance(reporter: SmokeReporter) -> None:
    try:
        _, h = _http_json("http://127.0.0.1:4985/api/health", timeout=2.0)
        code_disk = _latest_mtime(BACKEND_DIR / "app")
        dist_disk = (REPO_ROOT / "dist" / "index.html").stat().st_mtime if (REPO_ROOT / "dist" / "index.html").is_file() else 0.0
        srv_code = float(h.get("codeMtime") or 0.0)
        srv_dist = float(h.get("distMtime") or 0.0)
        if not srv_code or code_disk > srv_code + 0.5 or dist_disk > srv_dist + 0.5:
            reporter.warn(
                "Live server 127.0.0.1:4985",
                f"stale server pid={h.get('pid')} (restart via scripts/launch-app.pyw --restart)",
            )
        else:
            print(f"[PASS] Live server 127.0.0.1:4985 up to date (pid={h.get('pid')})")
    except Exception:
        print("[INFO] Live server 127.0.0.1:4985 is not running")

    try:
        _, models = _http_json("http://127.0.0.1:1234/v1/models", timeout=2.0)
        count = len(models.get("data") or [])
        print(f"[PASS] LM Studio 127.0.0.1:1234 reachable ({count} models)")
    except Exception:
        reporter.warn("LM Studio 127.0.0.1:1234", "not reachable (scheduled AI insights will warn)")


def main(argv: list[str] | None = None) -> int:
    _configure_stdio()
    parser = argparse.ArgumentParser(description="Real OS and HTTP smoke check for Homebase")
    parser.add_argument(
        "--check-live",
        action="store_true",
        help="Also inspect running 127.0.0.1:4985 freshness and LM Studio availability (read-only)",
    )
    args = parser.parse_args(argv)

    reporter = SmokeReporter()
    with tempfile.TemporaryDirectory(prefix="homebase-smoke-") as tmp_str:
        tmp_root = Path(tmp_str)
        git_repo_dir = tmp_root / "sample-git-repo"

        reporter.check("Dist freshness", check_dist_freshness)
        reporter.check("Native folder picker preflight", check_folder_picker_preflight)
        reporter.check("Task Scheduler read-only preflight", check_task_scheduler_preflight)
        reporter.check("Git repo scanner preflight", lambda: check_git_scanner_preflight(git_repo_dir))
        reporter.check(
            "Live Uvicorn HTTP flow",
            lambda: check_live_uvicorn_flow(tmp_root, git_repo_dir),
        )

    if args.check_live:
        check_live_instance(reporter)

    shutil.rmtree(REPO_ROOT / "tmp-smoke", ignore_errors=True)
    print(
        f"Smoke summary: {len(reporter.passes)} passed, "
        f"{len(reporter.warnings)} warnings, {len(reporter.failures)} failed"
    )
    return 1 if reporter.failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
