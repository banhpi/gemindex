#!/usr/bin/env python3
"""Run the GEM Index test suites.

Usage:
    python tools/run_tests.py            # JavaScript suites and Python suites
    python tools/run_tests.py --js       # tests/test_*.js
    python tools/run_tests.py --python   # tests/test_*.py and tools/test_*.py

Tests that need the local-only PatchTable_latest.bin skip themselves when it is
absent, so the same command works on a clean checkout and in GitHub Actions.
"""
from __future__ import annotations

import argparse
import importlib.util
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def run_js_tests() -> bool:
    node = shutil.which("node")
    if not node:
        print("FAIL: node was not found on PATH", flush=True)
        return False
    tests = sorted((ROOT / "tests").glob("test_*.js"))
    if not tests:
        print("FAIL: no JavaScript tests found", flush=True)
        return False
    failed: list[str] = []
    print(f"JavaScript suites: {len(tests)} files", flush=True)
    for test in tests:
        rel = test.relative_to(ROOT).as_posix()
        start = time.monotonic()
        result = subprocess.run(
            [node, str(test)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        elapsed = time.monotonic() - start
        if result.returncode != 0:
            failed.append(rel)
            print(f"FAIL {rel} ({elapsed:.1f}s)", flush=True)
            output = (result.stdout or "") + (result.stderr or "")
            print(output.rstrip(), flush=True)
            continue
        lines = [line.strip() for line in (result.stdout or "").splitlines() if line.strip()]
        summary = lines[-1] if lines else "ok"
        print(f"ok   {rel} ({elapsed:.1f}s) {summary}", flush=True)
    if failed:
        print(f"JavaScript suites failed: {len(failed)} of {len(tests)}", flush=True)
        return False
    print(f"JavaScript suites passed: {len(tests)} files", flush=True)
    return True


def run_python_tests() -> bool:
    if importlib.util.find_spec("pytest") is None:
        print(
            "FAIL: pytest is not installed. Run: python -m pip install -r requirements-dev.txt",
            flush=True,
        )
        return False
    tool_tests = sorted((ROOT / "tools").glob("test_*.py"))
    targets = [str(ROOT / "tests")] + [str(path) for path in tool_tests]
    print(f"Python suites: tests/ and {len(tool_tests)} tools/test_*.py files", flush=True)
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", *targets],
        cwd=ROOT,
    )
    return result.returncode == 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--js", action="store_true", help="run only the JavaScript suites")
    parser.add_argument("--python", action="store_true", help="run only the Python suites")
    args = parser.parse_args(argv)

    run_js = args.js or not args.python
    run_python = args.python or not args.js

    ok = True
    if run_js:
        ok = run_js_tests() and ok
    if run_python:
        ok = run_python_tests() and ok
    print("Test run passed." if ok else "Test run failed.", flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
