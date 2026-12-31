#!/usr/bin/env python3
"""Sync and check the app version copies against package.json.

`package.json` `version` is the single source of truth. Edit it, then run this
script to update every copy used by the Windows package, Android package and
web page:

  * package-lock.json (root version and packages[""].version)
  * android/AndroidManifest.xml (versionName and a versionCode derived from it)
  * static/index.html (app-version meta tag and data-app-version labels)
  * static/js/app.js (web version fallback)
  * electron/preload.js (preload version fallback)
  * android/java/com/ian/gemindex/MainActivity.java (Android fallback constant)

Usage:
    python tools/sync_app_version.py          # update copies from package.json
    python tools/sync_app_version.py --check  # fail if any copy differs
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE_REL = "package.json"
VERSION_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")
MAX_MINOR = 99
MAX_PATCH = 99
VERSION_CODE_MAJOR_SCALE = 10000
VERSION_CODE_MINOR_SCALE = 100

MANIFEST_VERSION_NAME_RE = re.compile(r'(android:versionName=")([^"]*)(")')
MANIFEST_VERSION_CODE_RE = re.compile(r'(android:versionCode=")(\d+)(")')
INDEX_META_RE = re.compile(r'(<meta name="app-version" content=")([^"]*)(" />)')
INDEX_LABEL_RE = re.compile(r"(<span data-app-version>)([^<]*)(</span>)")
APP_JS_FALLBACK_RE = re.compile(r'(String\(text \|\| ")([^"]*)("\))')
PRELOAD_FALLBACK_RE = re.compile(r"(let version = ')([^']*)(';)")
JAVA_FALLBACK_RE = re.compile(
    r'(private static final String APP_VERSION_FALLBACK = ")([^"]*)(";)'
)
LOCK_ROOT_RE = re.compile(
    r'(\A\{\s*"name":\s*"[^"]+",\s*"version":\s*")([^"]*)(")'
)
LOCK_PACKAGE_RE = re.compile(
    r'("packages":\s*\{\s*"":\s*\{\s*"name":\s*"[^"]+",\s*"version":\s*")([^"]*)(")'
)


def parse_version(version: str) -> tuple[int, int, int]:
    text = str(version or "").strip()
    match = VERSION_RE.fullmatch(text)
    if not match:
        raise ValueError(
            f"App version {version!r} must be a release version like 1.2.3 (no pre-release suffix)."
        )
    major, minor, patch = (int(part) for part in match.groups())
    if minor > MAX_MINOR or patch > MAX_PATCH:
        raise ValueError(
            f"App version {version!r} has a minor or patch number above {MAX_MINOR}."
        )
    return major, minor, patch


def android_version_code(version: str) -> int:
    major, minor, patch = parse_version(version)
    return major * VERSION_CODE_MAJOR_SCALE + minor * VERSION_CODE_MINOR_SCALE + patch


def read_source_version(root: Path = ROOT) -> str:
    path = Path(root) / SOURCE_REL
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ValueError(f"Cannot read {SOURCE_REL}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"{SOURCE_REL} is not valid JSON: {exc}") from exc
    version = str(data.get("version", "")).strip()
    parse_version(version)
    return version


def _read_exact(path: Path) -> str:
    with open(path, "r", encoding="utf-8", newline="") as handle:
        return handle.read()


def _write_exact(path: Path, text: str) -> None:
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write(text)


def _rules(version: str) -> list[tuple[str, list[tuple[str, re.Pattern[str], int, str]]]]:
    code = str(android_version_code(version))
    return [
        (
            "android/AndroidManifest.xml",
            [
                ("android:versionName", MANIFEST_VERSION_NAME_RE, 1, version),
                ("android:versionCode", MANIFEST_VERSION_CODE_RE, 1, code),
            ],
        ),
        (
            "static/index.html",
            [
                ('meta name="app-version"', INDEX_META_RE, 1, version),
                ("data-app-version labels", INDEX_LABEL_RE, 2, version),
            ],
        ),
        (
            "static/js/app.js",
            [("web version fallback", APP_JS_FALLBACK_RE, 1, version)],
        ),
        (
            "electron/preload.js",
            [("preload version fallback", PRELOAD_FALLBACK_RE, 1, version)],
        ),
        (
            "android/java/com/ian/gemindex/MainActivity.java",
            [("Android version fallback", JAVA_FALLBACK_RE, 1, version)],
        ),
        (
            "package-lock.json",
            [
                ("root version", LOCK_ROOT_RE, 1, version),
                ('packages[""] version', LOCK_PACKAGE_RE, 1, version),
            ],
        ),
    ]


def _scan_text(
    rel: str,
    text: str,
    rules: list[tuple[str, re.Pattern[str], int, str]],
) -> tuple[str, list[str], list[str]]:
    """Return updated text, mismatch descriptions and structural errors."""
    updated = text
    mismatches: list[str] = []
    errors: list[str] = []
    for label, pattern, count, expected in rules:
        matches = list(pattern.finditer(text))
        if len(matches) != count:
            errors.append(
                f"{rel}: {label}: expected {count} match(es), found {len(matches)}"
            )
            continue
        for match in matches:
            actual = match.group(2)
            if actual != expected:
                mismatches.append(
                    f"{rel}: {label}: found {actual!r}, expected {expected!r}"
                )
        for match in reversed(matches):
            if match.group(2) != expected:
                updated = updated[: match.start(2)] + expected + updated[match.end(2) :]
    return updated, mismatches, errors


def check_versions(root: Path = ROOT) -> list[str]:
    root = Path(root)
    try:
        version = read_source_version(root)
    except ValueError as exc:
        return [str(exc)]
    problems: list[str] = []
    for rel, rules in _rules(version):
        try:
            text = _read_exact(root / rel)
        except OSError as exc:
            problems.append(f"{rel}: cannot read file ({exc})")
            continue
        _updated, mismatches, errors = _scan_text(rel, text, rules)
        problems.extend(errors)
        problems.extend(mismatches)
    return problems


def sync_versions(root: Path = ROOT) -> tuple[list[str], list[str]]:
    root = Path(root)
    version = read_source_version(root)
    planned: list[tuple[str, Path, str, str]] = []
    problems: list[str] = []
    for rel, rules in _rules(version):
        path = root / rel
        try:
            text = _read_exact(path)
        except OSError as exc:
            problems.append(f"{rel}: cannot read file ({exc})")
            continue
        new_text, _mismatches, errors = _scan_text(rel, text, rules)
        problems.extend(errors)
        planned.append((rel, path, text, new_text))
    if problems:
        # All-or-nothing: do not write a half-synced tree when a marker is missing.
        return [], problems
    changed: list[str] = []
    for rel, path, text, new_text in planned:
        if new_text != text:
            _write_exact(path, new_text)
            changed.append(rel)
    return changed, []


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--check",
        action="store_true",
        help="check that every copy matches package.json without writing files",
    )
    args = parser.parse_args(argv)

    if args.check:
        problems = check_versions()
        if problems:
            print("App version files do not match package.json:", file=sys.stderr)
            for problem in problems:
                print("  - " + problem, file=sys.stderr)
            print("Run: python tools/sync_app_version.py", file=sys.stderr)
            return 1
        print(f"App version files match package.json ({read_source_version()}).")
        return 0

    try:
        changed, problems = sync_versions()
    except ValueError as exc:
        print(f"Cannot sync app version: {exc}", file=sys.stderr)
        return 1
    if problems:
        print("Some app version copies could not be updated:", file=sys.stderr)
        for problem in problems:
            print("  - " + problem, file=sys.stderr)
        return 1
    if changed:
        print(f"Synced app version {read_source_version()} in:")
        for rel in changed:
            print("  - " + rel)
    else:
        print(f"App version files already match package.json ({read_source_version()}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
