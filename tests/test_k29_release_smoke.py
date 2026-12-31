#!/usr/bin/env python3
r"""
K29 Release Smoke Test — automated smoke tests for the staged release.

Tests the staged release at dist/k27_stage/ by starting the Python backend
and verifying all required endpoints return HTTP 200.

Read-only: does not modify any files. Starts a temporary server on port 8099.

Usage:
    python tests/test_k29_release_smoke.py
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

STAGE_DIR = Path(__file__).resolve().parent.parent / "dist" / "k27_stage"
BASE_URL = "http://127.0.0.1:8099"

passed = 0
failed = 0


def _get(path: str) -> int:
    """GET a path and return the HTTP status code, or -1 on error."""
    try:
        req = urllib.request.Request(f"{BASE_URL}{path}")
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception:
        return -1


def _assert_http(path: str, expected: int = 200, label: str = "") -> None:
    global passed, failed
    status = _get(path)
    if status == expected:
        passed += 1
        print(f"  PASS: {label or path} -> HTTP {status}")
    else:
        failed += 1
        print(f"  FAIL: {label or path} -> HTTP {status} (expected {expected})")


def _assert_file_exists(path: Path, label: str = "") -> None:
    global passed, failed
    if path.is_file():
        passed += 1
        print(f"  PASS: {label or path} exists")
    else:
        failed += 1
        print(f"  FAIL: {label or path} missing")


def main() -> int:
    global passed, failed

    if not STAGE_DIR.is_dir():
        print(f"FAIL: Staged release directory not found: {STAGE_DIR}")
        return 1

    print("=== K29 Release Smoke Test ===")
    print(f"Stage directory: {STAGE_DIR}")
    print()

    # --- Phase 1: Required files exist ---
    print("Phase 1: Required files present")
    required_files = [
        ("server.py", "Server entry point"),
        ("requirements.txt", "Python dependencies"),
        ("package.json", "Electron app manifest"),
        ("electron/main.js", "Electron main process"),
        ("electron/preload.js", "Electron preload script"),
        ("static/index.html", "Application HTML"),
        ("static/css/styles.css", "Application CSS"),
        ("static/js/app.js", "Application JS"),
        ("static/banner.png", "Banner image"),
        ("static/favicon.ico", "Favicon"),
        ("data/gem_loot_finder.json", "Canonical loot dataset"),
        ("data/monster_map_complete.json", "Canonical monster-map dataset"),
        ("data/monster_map_exact.json", "Canonical exact monster-map dataset"),
        ("gem_entities.json", "Canonical entity data"),
        ("gem_loot_guide.json", "Canonical loot guide"),
    ]
    for rel, label in required_files:
        _assert_file_exists(STAGE_DIR / rel, label)

    # --- Phase 2: Excluded files absent ---
    print()
    print("Phase 2: Excluded development files absent")
    excluded_files = [
        "PatchTable.bin",
        "PatchTable_latest.bin",
        Path("data") / "unknown_patch_map_candidates.json",
        Path("data") / "monster_map_gap_candidates.json",
        Path("data") / "recovered_updates",
        Path("data") / "reports",
        Path("probes"),
    ]
    excluded_passed = 0
    excluded_failed = 0
    for rel in excluded_files:
        p = STAGE_DIR / rel
        if not p.exists():
            excluded_passed += 1
            print(f"  PASS: {rel} absent (correctly excluded)")
        else:
            excluded_failed += 1
            print(f"  FAIL: {rel} present (should be excluded)")

    # --- Phase 3: Start server and test endpoints ---
    print()
    print("Phase 3: Runtime endpoint tests")

    server_proc = None
    try:
        server_proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "server:app",
             "--host", "127.0.0.1", "--port", "8099"],
            cwd=str(STAGE_DIR),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

        # Wait for server to be ready
        ready = False
        for _ in range(50):
            time.sleep(0.2)
            if _get("/") == 200:
                ready = True
                break

        if not ready:
            print("  FAIL: Server did not start within 10 seconds")
            failed += 1
            return 1

        print("  Server started successfully")

        # Test all endpoints
        _assert_http("/", 200, "HOME page")
        _assert_http("/data/gem_loot_finder.json", 200, "Items data endpoint")
        _assert_http("/data/monster_map_complete.json", 200, "Monster map data endpoint")
        _assert_http("/api/stats", 200, "API stats endpoint")
        _assert_http("/static/css/styles.css", 200, "CSS stylesheet")
        _assert_http("/static/js/app.js", 200, "JavaScript application")
        _assert_http("/static/images/maps/map_image_auchcity_01.webp", 200, "Map image")
        _assert_http("/boss_icons/10001.webp", 200, "Boss icon")
        _assert_http("/loot_icons/items/4070710002.webp", 200, "Item icon")
        _assert_http("/static/img/hub_heroes.webp", 200, "Hub hero image")

    finally:
        if server_proc:
            server_proc.terminate()
            try:
                server_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                server_proc.kill()

    # --- Summary ---
    total = passed + failed + excluded_passed + excluded_failed
    total_passed = passed + excluded_passed
    total_failed = failed + excluded_failed

    print()
    print(f"=== Summary: {total_passed}/{total} passed, {total_failed} failed ===")

    if total_failed > 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
