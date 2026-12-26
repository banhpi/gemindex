#!/usr/bin/env python3
"""
K21 Release Readiness Validation — unified entry point.

Runs:
  1. Python tests (all test_*.py under tests/ and tools/)
  2. JavaScript tests (all test_*.js under tests/)
  3. JSON validation (all JSON files under data/, static/data/, gem_entities.json, gem_loot_guide.json)
  4. Referential integrity checks (validate_gem_index.py)
  5. Required asset checks (image fallbacks for referenced character/map artwork)
  6. Application syntax checks (py_compile for .py, node --check for .js)

Read-only: does not modify canonical data, does not publish a release.

Usage:
    python tools/validate_release.py
    python tools/validate_release.py --output data/reports/K21_RELEASE_VALIDATION.json
"""

from __future__ import annotations

import argparse
import io
import json
import os
import subprocess
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent.parent
TESTS_DIR = ROOT / "tests"
TOOLS_DIR = ROOT / "tools"
DATA_DIR = ROOT / "data"
STATIC_DATA_DIR = ROOT / "static" / "data"
STATIC_JS_DIR = ROOT / "static" / "js"
STATIC_IMG_DIR = ROOT / "static" / "images"
DEFAULT_OUTPUT = ROOT / "data" / "reports" / "K21_RELEASE_VALIDATION.json"

PYTHON_TEST_PATTERNS = [
    TESTS_DIR / "test_*.py",
    TOOLS_DIR / "test_*.py",
    ROOT / "data" / "kilo_asset_join_prototype" / "test_*.py",
    ROOT / "prototypes" / "character_catalog" / "tests" / "test_*.py",
    ROOT / "tools" / "codex_map_research" / "test_*.py",
]

JS_TEST_PATTERNS = [
    TESTS_DIR / "test_*.js",
]

JSON_PATHS = [
    ROOT / "gem_entities.json",
    ROOT / "gem_loot_guide.json",
    DATA_DIR,
    STATIC_DATA_DIR,
]


def discover_python_tests() -> list[Path]:
    found: set[Path] = set()
    for pattern in PYTHON_TEST_PATTERNS:
        parent = pattern.parent
        if parent.is_dir():
            for path in parent.glob(pattern.name):
                found.add(path)
    return sorted(found)


PYTEST_TIMEOUT_SEC = 120


def _parse_unittest_output(stdout: str) -> tuple[int, int, int]:
    """Parse unittest text-runner output into (tests_run, failures, errors)."""
    import re as _re
    tests_run = 0
    failures = 0
    errors = 0
    for line in stdout.splitlines():
        lower = line.lower()
        m = _re.search(r"ran\s+(\d+)\s+test", lower)
        if m:
            tests_run = int(m.group(1))
        m = _re.search(r"failed\s*\(?\s*failures=(\d+)", lower)
        if m:
            failures = int(m.group(1))
        m = _re.search(r",?\s*errors=(\d+)\s*\)?", lower)
        if m and "failures" in lower:
            errors = int(m.group(1))
    return tests_run, failures, errors


def run_python_tests(test_files: list[Path]) -> dict[str, Any]:
    results: list[dict[str, Any]] = []
    total_passed = 0
    total_failed = 0
    total_errors = 0
    total_tests = 0

    for test_file in test_files:
        try:
            proc = subprocess.run(
                [sys.executable, str(test_file)],
                cwd=str(ROOT),
                capture_output=True,
                text=True,
                timeout=PYTEST_TIMEOUT_SEC,
                env={**os.environ, "PYTHONPATH": str(ROOT)},
            )

            combined = proc.stdout + "\n" + proc.stderr
            tests_run, failures, errors = _parse_unittest_output(combined)
            passed = tests_run - failures - errors

            total_tests += tests_run
            total_passed += passed
            total_failed += failures
            total_errors += errors

            status = "PASS" if (proc.returncode == 0 and failures == 0 and errors == 0) else "FAIL"
            results.append({
                "file": str(test_file.relative_to(ROOT)),
                "tests_run": tests_run,
                "passed": passed,
                "failed": failures,
                "errors": errors,
                "status": status,
                "stderr": proc.stderr[:500] if proc.returncode != 0 else "",
            })
        except subprocess.TimeoutExpired:
            total_tests += 0
            results.append({
                "file": str(test_file.relative_to(ROOT)),
                "tests_run": 0,
                "passed": 0,
                "failed": 0,
                "errors": 1,
                "status": "FAIL",
                "stderr": f"Timed out after {PYTEST_TIMEOUT_SEC}s",
            })
            total_errors += 1

    return {
        "suite": "python",
        "files": results,
        "total_tests": total_tests,
        "total_passed": total_passed,
        "total_failed": total_failed,
        "total_errors": total_errors,
        "status": "PASS" if (total_failed == 0 and total_errors == 0) else "FAIL",
    }


def os_pathsep(env: dict[str, str]) -> str:
    import os
    return os.pathsep


def run_js_tests(test_files: list[Path]) -> dict[str, Any]:
    results: list[dict[str, Any]] = []
    total_passed = 0
    total_failed = 0
    total_tests = 0

    for test_file in test_files:
        proc = subprocess.run(
            [sys.executable if False else "node", str(test_file)],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
        )

        passed = failed = 0
        for line in proc.stdout.splitlines():
            lower = line.lower()
            if "passed" in lower and "failed" in lower:
                import re as _re
                m = _re.search(r"(\d+)\s+passed", lower)
                if m:
                    passed = int(m.group(1))
                m = _re.search(r"(\d+)\s+failed", lower)
                if m:
                    failed = int(m.group(1))

        total_tests += passed + failed
        total_passed += passed
        total_failed += failed

        results.append({
            "file": str(test_file.relative_to(ROOT)),
            "tests_run": passed + failed,
            "passed": passed,
            "failed": failed,
            "errors": 0,
            "status": "PASS" if (failed == 0 and proc.returncode == 0) else "FAIL",
            "stderr": proc.stderr[:500] if proc.returncode != 0 else "",
        })

    return {
        "suite": "javascript",
        "files": results,
        "total_tests": total_tests,
        "total_passed": total_passed,
        "total_failed": total_failed,
        "total_errors": 0,
        "status": "PASS" if (total_failed == 0) else "FAIL",
    }


def validate_json_files() -> dict[str, Any]:
    results: list[dict[str, Any]] = []
    total_files = 0
    total_valid = 0
    total_invalid = 0

    for path_spec in JSON_PATHS:
        if path_spec.is_file():
            files = [path_spec]
        elif path_spec.is_dir():
            files = sorted(path_spec.rglob("*.json"))
        else:
            continue

        for json_file in files:
            total_files += 1
            try:
                with json_file.open("r", encoding="utf-8") as handle:
                    json.load(handle)
                total_valid += 1
                results.append({"file": str(json_file.relative_to(ROOT)), "status": "PASS"})
            except (json.JSONDecodeError, UnicodeDecodeError, OSError) as exc:
                total_invalid += 1
                results.append({"file": str(json_file.relative_to(ROOT)), "status": "FAIL", "error": str(exc)[:200]})

    return {
        "suite": "json_validation",
        "files": results,
        "total_files": total_files,
        "total_valid": total_valid,
        "total_invalid": total_invalid,
        "status": "PASS" if total_invalid == 0 else "FAIL",
    }


def run_referential_integrity() -> dict[str, Any]:
    validator = ROOT / "validate_gem_index.py"
    output = ROOT / "data" / "validation_report.json"
    proc = subprocess.run(
        [sys.executable, str(validator), "--output", str(output)],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
    )

    try:
        with output.open("r", encoding="utf-8") as handle:
            report = json.load(handle)
    except (OSError, json.JSONDecodeError):
        report = {}

    failures = report.get("failure_count", -1)
    not_testable = report.get("not_testable_count", -1)
    status = report.get("status", "UNKNOWN")

    return {
        "suite": "referential_integrity",
        "validator_status": status,
        "failures": failures,
        "not_testable": not_testable,
        "exit_code": proc.returncode,
        "status": "PASS" if (proc.returncode == 0 and failures == 0) else "FAIL",
        "report_file": str(output.relative_to(ROOT)),
    }


def check_required_assets() -> dict[str, Any]:
    """Verify referenced character/map artwork has files or fallbacks exist."""
    results: list[dict[str, Any]] = []
    missing_assets: list[str] = []

    loot_finder = DATA_DIR / "gem_loot_finder.json"
    if not loot_finder.exists():
        return {
            "suite": "required_assets",
            "status": "NOT_TESTABLE",
            "reason": "gem_loot_finder.json not found",
            "files": results,
        }

    with loot_finder.open("r", encoding="utf-8") as handle:
        data = json.load(handle)

    monsters = data.get("monsters", []) if isinstance(data, dict) else []
    maps = data.get("maps", []) if isinstance(data, dict) else []

    # Check monster artwork references
    for monster in monsters:
        if not isinstance(monster, dict):
            continue
        monster_id = monster.get("id", "unknown")
        artwork = monster.get("artwork") or monster.get("image") or monster.get("portrait")
        if artwork and isinstance(artwork, str):
            img_path = STATIC_IMG_DIR / artwork
            if not img_path.exists():
                missing_assets.append(f"monster:{monster_id}:{artwork}")
                results.append({"file": artwork, "referenced_by": f"monster:{monster_id}", "status": "MISSING"})

    # Check map artwork references
    for map_row in maps:
        if not isinstance(map_row, dict):
            continue
        world_key = map_row.get("world_key", "unknown")
        artwork = map_row.get("artwork") or map_row.get("image") or map_row.get("map_image")
        if artwork and isinstance(artwork, str):
            img_path = STATIC_IMG_DIR / artwork
            if not img_path.exists():
                missing_assets.append(f"map:{world_key}:{artwork}")
                results.append({"file": artwork, "referenced_by": f"map:{world_key}", "status": "MISSING"})

    # Check fallback CSS classes exist in styles.css
    styles_css = ROOT / "static" / "css" / "styles.css"
    fallback_classes = ["no-artwork", "missing-artwork", "artwork-fallback", "image-fallback"]
    fallback_found = []
    if styles_css.exists():
        css_content = styles_css.read_text(encoding="utf-8")
        for cls in fallback_classes:
            if cls in css_content:
                fallback_found.append(cls)

    # Check JS fallback handling exists in app.js
    app_js = STATIC_JS_DIR / "app.js"
    js_fallback_found = []
    if app_js.exists():
        js_content = app_js.read_text(encoding="utf-8")
        for pattern in ["onerror", "fallback", "default-image", "missing-artwork", "no-artwork"]:
            if pattern.lower() in js_content.lower():
                js_fallback_found.append(pattern)

    has_fallback = len(fallback_found) > 0 or len(js_fallback_found) > 0

    return {
        "suite": "required_assets",
        "files": results,
        "total_referenced": len([r for r in results]),
        "missing": missing_assets[:50],
        "missing_count": len(missing_assets),
        "css_fallback_classes": fallback_found,
        "js_fallback_patterns": js_fallback_found,
        "has_fallback_mechanism": has_fallback,
        "status": "PASS" if has_fallback else "FAIL",
    }


def check_app_syntax() -> dict[str, Any]:
    """Syntax-check Python and JavaScript application files."""
    py_results: list[dict[str, Any]] = []
    js_results: list[dict[str, Any]] = []
    py_failures = 0
    js_failures = 0

    # Python syntax check (exclude test files and tools that are already tested)
    py_files = [ROOT / "validate_gem_index.py", ROOT / "server.py"]
    for py_file in py_files:
        if not py_file.exists():
            continue
        proc = subprocess.run([sys.executable, "-m", "py_compile", str(py_file)], capture_output=True, text=True)
        if proc.returncode != 0:
            py_failures += 1
            py_results.append({"file": str(py_file.relative_to(ROOT)), "status": "FAIL", "error": proc.stderr[:200]})
        else:
            py_results.append({"file": str(py_file.relative_to(ROOT)), "status": "PASS"})

    # JS syntax check
    js_files = [STATIC_JS_DIR / "app.js"]
    for js_file in js_files:
        if not js_file.exists():
            continue
        proc = subprocess.run(["node", "--check", str(js_file)], capture_output=True, text=True)
        if proc.returncode != 0:
            js_failures += 1
            js_results.append({"file": str(js_file.relative_to(ROOT)), "status": "FAIL", "error": proc.stderr[:200]})
        else:
            js_results.append({"file": str(js_file.relative_to(ROOT)), "status": "PASS"})

    all_results = py_results + js_results
    return {
        "suite": "application_syntax",
        "files": all_results,
        "python_failures": py_failures,
        "javascript_failures": js_failures,
        "status": "PASS" if (py_failures == 0 and js_failures == 0) else "FAIL",
    }


def build_report(results: dict[str, Any]) -> dict[str, Any]:
    total_tests = 0
    total_passed = 0
    total_failed = 0
    total_not_testable = 0
    overall = "PASS"
    suite_failures = 0
    for key in ("python_tests", "js_tests", "json_validation", "referential_integrity", "required_assets", "app_syntax"):
        suite = results.get(key, {})
        if suite.get("status") == "NOT_TESTABLE":
            total_not_testable += 1
            continue
        if suite.get("status") == "FAIL":
            suite_failures += 1
        total_tests += suite.get("total_tests", suite.get("total_files", 0))
        total_passed += suite.get("total_passed", suite.get("total_valid", 0))
        total_failed += suite.get("total_failed", suite.get("total_invalid", 0))

    if suite_failures > 0:
        overall = "FAIL"
    elif total_not_testable > 0 and total_passed == 0:
        overall = "NOT_TESTABLE"

    return {
        "validator": "GEM Index Release Readiness (K21)",
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "overall_status": overall,
        "summary": {
            "total_checks": total_tests,
            "passed": total_passed,
            "failed": total_failed,
            "not_testable_suites": total_not_testable,
        },
        "suites": results,
    }


def write_markdown(report: dict[str, Any], output: Path) -> None:
    lines: list[str] = []
    lines.append("# K21 Release Readiness Validation Report")
    lines.append("")
    lines.append(f"Generated: {report['generated_at']}")
    lines.append(f"Overall Status: **{report['overall_status']}**")
    lines.append("")
    lines.append("## Summary")
    lines.append("")
    summary = report["summary"]
    lines.append(f"- Total checks: {summary['total_checks']}")
    lines.append(f"- Passed: {summary['passed']}")
    lines.append(f"- Failed: {summary['failed']}")
    lines.append(f"- Not-testable suites: {summary['not_testable_suites']}")
    lines.append("")

    lines.append("## Test Suites Executed")
    lines.append("")
    for key, label in (
        ("python_tests", "Python Tests"),
        ("js_tests", "JavaScript Tests"),
        ("json_validation", "JSON Validation"),
        ("referential_integrity", "Referential Integrity"),
        ("required_assets", "Required Asset Checks"),
        ("app_syntax", "Application Syntax Checks"),
    ):
        suite = report["suites"].get(key, {})
        status = suite.get("status", "UNKNOWN")
        lines.append(f"### {label}")
        lines.append(f"- Status: **{status}**")
        if "total_tests" in suite:
            lines.append(f"- Tests run: {suite['total_tests']}")
            lines.append(f"- Passed: {suite.get('total_passed', 0)}")
            lines.append(f"- Failed: {suite.get('total_failed', 0)}")
        if "total_files" in suite:
            lines.append(f"- Files checked: {suite['total_files']}")
            lines.append(f"- Valid: {suite.get('total_valid', 0)}")
            lines.append(f"- Invalid: {suite.get('total_invalid', 0)}")
        if "failures" in suite:
            lines.append(f"- Integrity failures: {suite['failures']}")
            lines.append(f"- Not-testable checks: {suite.get('not_testable', 0)}")
        if "missing_count" in suite:
            lines.append(f"- Missing assets: {suite['missing_count']}")
            lines.append(f"- CSS fallback classes: {', '.join(suite.get('css_fallback_classes', [])) or 'none'}")
            lines.append(f"- JS fallback patterns: {', '.join(suite.get('js_fallback_patterns', [])) or 'none'}")
        lines.append("")

    lines.append("## Known Limitations")
    lines.append("")
    lines.append("- Character, stance, skill, and ability data are schema-only (no populated rows); related integrity checks report NOT_TESTABLE.")
    lines.append("- Map artwork references are checked only where `artwork`/`image` fields exist in gem_loot_finder.json.")
    lines.append("- Application UI checks are static (syntax + file presence); browser-based interaction tests are not automated.")
    lines.append("- The validator does not publish a release; it only reports readiness.")
    lines.append("")

    lines.append("## Changed Files (K14–K21)")
    lines.append("")
    lines.append("- `static/js/app.js` — evidence labels, loot confidence badges, location terminology")
    lines.append("- `static/css/styles.css` — evidence badge classes, loot confidence badges")
    lines.append("- `tools/detect_game_data_updates.py` — record-level comparison (`--record-level`)")
    lines.append("- `tools/validate_release.py` — this unified validation entry point (new)")
    lines.append("- `tests/test_k20_evidence_labels.js` — K20 UI regression tests")
    lines.append("- `tests/test_k19_record_level_comparison.py` — K19 record-level tests")
    lines.append("")

    lines.append("## Release Decision")
    lines.append("")
    if report["overall_status"] == "PASS":
        lines.append("All validation suites passed. GEM Index is ready for release.")
    elif report["overall_status"] == "FAIL":
        lines.append("One or more validation suites failed. Do not release until failures are resolved.")
    else:
        lines.append("Some checks are not testable with current data. Review NOT_TESTABLE items before release.")
    lines.append("")

    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--markdown", type=Path, default=ROOT / "data" / "reports" / "K21_RELEASE_VALIDATION.md")
    args = parser.parse_args()

    python_test_files = discover_python_tests()
    js_test_files: list[Path] = []
    for pattern in JS_TEST_PATTERNS:
        parent = pattern.parent
        if parent.is_dir():
            js_test_files.extend(sorted(parent.glob(pattern.name)))

    results: dict[str, Any] = {}

    print("== K21 Release Readiness Validation ==")
    print("")

    print("[1/6] Running Python tests...")
    results["python_tests"] = run_python_tests(python_test_files)
    print(f"    {results['python_tests']['status']}: {results['python_tests']['total_passed']}/{results['python_tests']['total_tests']} passed")

    print("[2/6] Running JavaScript tests...")
    results["js_tests"] = run_js_tests(js_test_files)
    print(f"    {results['js_tests']['status']}: {results['js_tests']['total_passed']}/{results['js_tests']['total_tests']} passed")

    print("[3/6] Validating JSON files...")
    results["json_validation"] = validate_json_files()
    print(f"    {results['json_validation']['status']}: {results['json_validation']['total_valid']}/{results['json_validation']['total_files']} valid")

    print("[4/6] Running referential integrity checks...")
    results["referential_integrity"] = run_referential_integrity()
    print(f"    {results['referential_integrity']['status']}: {results['referential_integrity']['failures']} failures")

    print("[5/6] Checking required assets...")
    results["required_assets"] = check_required_assets()
    print(f"    {results['required_assets']['status']}: {len(results['required_assets'].get('missing', []))} missing assets")

    print("[6/6] Checking application syntax...")
    results["app_syntax"] = check_app_syntax()
    print(f"    {results['app_syntax']['status']}: {results['app_syntax']['python_failures']} py, {results['app_syntax']['javascript_failures']} js failures")

    print("")
    report = build_report(results)
    print(f"Overall: {report['overall_status']}")

    write_json(args.output, report)
    print(f"JSON report: {args.output}")

    write_markdown(report, args.markdown)
    print(f"Markdown report: {args.markdown}")

    return 1 if report["overall_status"] == "FAIL" else 0


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(value, handle, indent=2, ensure_ascii=False)
        handle.write("\n")


if __name__ == "__main__":
    raise SystemExit(main())
