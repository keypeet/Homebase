"""Single-command verification gate for Homebase (--quick or full)."""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def _configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def _stages(quick: bool) -> list[tuple[str, list[str]]]:
    npm_bin = "npm.cmd" if sys.platform == "win32" else "npm"
    base: list[tuple[str, list[str]]] = [
        ("Project Map Check", [sys.executable, "local/harness/gen-project-map.py", "--check"]),
        ("Frontend Unit Tests", [npm_bin, "test"]),
        ("Backend Pytest", ["uv", "run", "--directory", "backend", "python", "-m", "pytest", "-v"]),
        ("Backend Ruff Lint", ["uv", "run", "--directory", "backend", "ruff", "check", "app", "tests"]),
    ]
    if quick:
        return base
    return [
        base[0],
        base[1],
        ("Frontend Build", [npm_bin, "run", "build"]),
        base[2],
        base[3],
        ("Real OS & HTTP Smoke", [sys.executable, "scripts/smoke_check.py"]),
        ("Playwright E2E Smoke", ["node", "scripts/e2e_smoke.cjs"]),
    ]


def main(argv: list[str] | None = None) -> int:
    _configure_stdio()
    parser = argparse.ArgumentParser(description="Run all Homebase verification gates")
    parser.add_argument(
        "--quick",
        action="store_true",
        help="Run fast Layer 1 checks only (map check, vitest, pytest, ruff)",
    )
    args = parser.parse_args(argv)

    results: list[tuple[str, str, float]] = []
    failed = False
    for name, cmd in _stages(args.quick):
        print(f"\n=== [{name}] {' '.join(cmd)} ===", flush=True)
        t0 = time.monotonic()
        proc = subprocess.run(cmd, cwd=str(REPO_ROOT), check=False)
        elapsed = time.monotonic() - t0
        status = "PASS" if proc.returncode == 0 else "FAIL"
        results.append((name, status, elapsed))
        if proc.returncode != 0:
            failed = True
            break

    print("\n=== Verification Summary ===")
    total_time = 0.0
    for name, status, elapsed in results:
        total_time += elapsed
        print(f"  [{status}] {name:<26} {elapsed:6.2f}s")
    print(f"Total: {total_time:.2f}s · {'FAILED' if failed else 'ALL PASSED'}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
