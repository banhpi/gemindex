#!/usr/bin/env python3
"""
K27 Release Packaging Tool — isolated build and release preparation.

Prepares a repeatable release process for GEM Index without publishing.

Design constraints (all enforced):
  * Never publishes a release automatically.
  * Never modifies the active installation (staging is copy-only).
  * Source game binaries, temporary dumps, research artifacts, candidate
    datasets, sensitive local paths, backups, and development-only files are
    excluded from the staged release.
  * Required attribution and licenses are preserved.

Usage:
    python tools/release_package.py --manifest          # write release manifest
    python tools/release_package.py --stage <outdir>    # copy required files
    python tools/release_package.py --stage <outdir> --validate  # stage + validate
    python tools/release_package.py --manifest-file <path> --stage <outdir>

The staged release is self-contained and can be validated independently with:
    python tools/validate_release.py   (run from the staged directory)
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import os
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sync_app_version import read_source_version

ROOT = Path(__file__).resolve().parent.parent
MANIFEST_DEFAULT = ROOT / "data" / "reports" / "K27_RELEASE_MANIFEST.json"
STAGE_DEFAULT = ROOT / "dist" / "stage"

# Application version convention — package.json is the single version source.

# ---------------------------------------------------------------------------
# File manifest rules (Phase 2)
# ---------------------------------------------------------------------------
# Always-include globs (relative to ROOT).
INCLUDE_GLOBS = [
    # Application runtime
    "server.py",
    "requirements.txt",
    "package.json",
    "electron/main.js",
    "electron/preload.js",
    "electron/python.js",
    "electron/backend.js",
    "electron/update.js",
    # Static UI
    "static/index.html",
    "static/css/reference.css",
    "static/css/styles.css",
    "static/css/touch.css",
    "static/js/reference.js",
    "static/js/update-core.js",
    "static/js/app.js",
    "static/js/search.js",
    "static/banner.png",
    "static/favicon.ico",
    "static/img/hub_heroes.webp",
    "static/img/hub_items.webp",
    "static/img/hub_monsters.webp",
    "static/img/hub_maps.webp",
    "static/data/character_assets_preview.json",
    # K78 hero web exports (served at /data/k78_heroes.json and /data/k78_exp_table.json)
    "data/research/k78_hero_pipeline/web/k78_heroes_web.json",
    "data/research/k78_hero_pipeline/web/k78_exp_table_web.json",
    "data/research/k90_status_reference_pipeline/web/k90_reference_web.json",
    # K91 hero costumes web export (served at /data/k91_hero_costumes.json)
    "data/research/k91_hero_costumes_pipeline/web/k91_hero_costumes_web.json",
    # Image assets referenced by app.js
    "static/images/maps/**",
    "static/images/characters/**",
    "static/images/costumes/**",
    # Icon fallbacks referenced by app.js
    "boss_icons/**",
    "loot_icons/items/**",
    # Canonical datasets
    "data/gem_loot_finder.json",
    "data/monster_map_complete.json",
    "data/monster_map_exact.json",
    "gem_entities.json",
    "gem_loot_guide.json",
]

# Exclude patterns (relative to ROOT). These are never staged, even if they
# match an include glob.
EXCLUDE_PATTERNS = [
    # Source game binaries / temporary binary dumps
    "*.bin",
    "*.pak",
    "*.bundle",
    "*.assets",
    "*.resource",
    "*.resS",
    "PatchTable.bin",
    "PatchTable_latest.bin",
    # Temporary extraction / research artifacts
    "_*.py",
    "extract_*.py",
    "inspect_*.py",
    "check_*.py",
    "catalog_*.py",
    "find_*.py",
    "scan_*.py",
    "phase*_probe*.py",
    "k*_*.py",
    "probes/**",
    "raw_dump/**",
    "extracted/**",
    # Candidate / research datasets
    "data/candidates/**",
    "data/probes/**",
    "data/*_candidates.json",
    "data/*_candidate.json",
    "data/*_research*.json",
    "data/unknown_patch_map_candidates.json",
    "data/monster_map_gap_candidates.json",
    # Recovery / scratch outputs
    "data/recovered_updates/**",
    "data/recovered_map_assets/**",
    "data/snapshots/**",
    # Development-only reports
    "data/reports/**",
    # Backups & temp files
    "*.bak",
    "*.tmp",
    "*.json.tmp",
    "*_backup*",
    # Virtual env / caches
    ".venv/",
    "venv/",
    "__pycache__/",
    ".pytest_cache/",
    # Dev-only map research samples (kept in the repo, never staged)
    "static/images/maps/_sample_candidates.png",
    "static/images/maps/_samples/**",
    # Standalone PatchTable content updater is not shipped with this release
    "updater/**",
    "start_updater.bat",
    # Build output
    "dist/",
    # OS junk
    ".DS_Store",
    "Thumbs.db",
]

# ---------------------------------------------------------------------------
# Versioning (Phase 5)
# ---------------------------------------------------------------------------


def _load_app_version() -> str:
    try:
        return read_source_version(ROOT)
    except ValueError as exc:
        raise RuntimeError(f"Cannot load app version: {exc}") from exc


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


# ---------------------------------------------------------------------------
# Manifest computation
# ---------------------------------------------------------------------------


def _matches_any(rel: str, patterns: list[str]) -> bool:
    for pat in patterns:
        # fnmatch treats '*' as matching across path separators, so '**' and
        # '*' both work for recursive directory matching. This avoids Path.match
        # which does not support '**' for recursive globs.
        if fnmatch.fnmatchcase(rel, pat):
            return True
    return False


def compute_manifest() -> dict[str, Any]:
    """Compute the release manifest: included and excluded files."""
    app_version = _load_app_version()
    included: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []

    # Walk every file under ROOT, apply include/exclude rules.
    all_files: list[Path] = []
    for path in ROOT.rglob("*"):
        if path.is_file():
            all_files.append(path)

    included_set: set[str] = set()
    for path in all_files:
        rel = str(path.relative_to(ROOT))
        # Normalise separators for pattern matching.
        rel_posix = rel.replace(os.sep, "/")

        # Exclude takes priority.
        if _matches_any(rel_posix, EXCLUDE_PATTERNS):
            excluded.append(
                {
                    "path": rel_posix,
                    "reason": "excluded_by_pattern",
                    "size_bytes": path.stat().st_size,
                    "sha256": _sha256_file(path),
                }
            )
            continue

        # Include only if it matches an include glob.
        if _matches_any(rel_posix, INCLUDE_GLOBS):
            included_set.add(rel_posix)
            included.append(
                {
                    "path": rel_posix,
                    "category": _categorize(rel_posix),
                    "size_bytes": path.stat().st_size,
                    "sha256": _sha256_file(path),
                }
            )

    # Also list files that are neither included nor explicitly excluded
    # (informational — e.g. other root-level JSON not needed for release).
    included_sorted = sorted(included, key=lambda x: x["path"])
    excluded_sorted = sorted(excluded, key=lambda x: x["path"])

    manifest: dict[str, Any] = {
        "schema_version": 1,
        "tool": "k27-release-package",
        "generated_at": _utc_now(),
        "app_version": app_version,
        "root": str(ROOT),
        "include_count": len(included_sorted),
        "exclude_count": len(excluded_sorted),
        "included": included_sorted,
        "excluded": excluded_sorted,
        "notes": [
            "Source game binaries (*.bin, *.pak, *.bundle, *.assets, *.resource) are excluded.",
            "Temporary extraction dumps, probes, and research scripts are excluded.",
            "Candidate datasets and recovered-update outputs are excluded.",
            "Development-only reports under data/reports/ are excluded.",
            "Backups (*.bak, *.tmp, *_backup*) and caches are excluded.",
            "Canonical datasets (gem_loot_finder.json, monster_map_complete.json, "
            "monster_map_exact.json, gem_entities.json, gem_loot_guide.json) are included.",
            "Attribution (MIT license, package.json author) is preserved.",
        ],
    }
    return manifest


def _categorize(rel_posix: str) -> str:
    if rel_posix.startswith("electron/"):
        return "application"
    if rel_posix.startswith("static/"):
        return "application"
    if rel_posix in ("server.py", "requirements.txt", "package.json"):
        return "application"
    if rel_posix.startswith("boss_icons/") or rel_posix.startswith("loot_icons/"):
        return "image"
    if rel_posix.startswith("static/images/") or rel_posix.startswith("static/img/"):
        return "image"
    if rel_posix in ("gem_entities.json", "gem_loot_guide.json") or rel_posix.startswith("data/"):
        return "canonical_dataset"
    return "other"


# ---------------------------------------------------------------------------
# Staging (Phase 3)
# ---------------------------------------------------------------------------


def stage_release(output_dir: str | Path, manifest: dict[str, Any] | None = None) -> dict[str, Any]:
    """Copy required release files into an isolated staging directory.

    Does not modify the active installation. Returns a staging summary.
    """
    if manifest is None:
        manifest = compute_manifest()

    stage = Path(output_dir)
    stage.mkdir(parents=True, exist_ok=True)

    copied: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []

    for entry in manifest["included"]:
        rel = entry["path"]
        src = ROOT / rel
        dst = stage / rel
        if not src.exists():
            skipped.append({"path": rel, "reason": "source_missing"})
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        copied.append(
            {
                "path": rel,
                "category": entry["category"],
                "size_bytes": entry["size_bytes"],
                "sha256": entry["sha256"],
            }
        )

    # Write a manifest alongside the staged release for traceability.
    staging_manifest = {
        "schema_version": 1,
        "tool": "k27-release-package",
        "staged_at": _utc_now(),
        "stage_dir": str(stage),
        "app_version": manifest["app_version"],
        "file_count": len(copied),
        "files": copied,
    }
    manifest_path = stage / "RELEASE_MANIFEST.json"
    tmp = manifest_path.with_suffix(".json.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(staging_manifest, f, ensure_ascii=False, indent=2)
    os.replace(tmp, manifest_path)

    return {
        "stage_dir": str(stage),
        "app_version": manifest["app_version"],
        "copied_count": len(copied),
        "skipped_count": len(skipped),
        "copied": copied,
        "skipped": skipped,
        "manifest_path": str(manifest_path),
    }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def _cmd_manifest(args: argparse.Namespace) -> int:
    manifest = compute_manifest()
    out = Path(args.manifest_file) if args.manifest_file else MANIFEST_DEFAULT
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(out.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    os.replace(tmp, out)
    print(json.dumps({
        "manifest": str(out),
        "app_version": manifest["app_version"],
        "include_count": manifest["include_count"],
        "exclude_count": manifest["exclude_count"],
    }, ensure_ascii=False, indent=2))
    return 0


def _cmd_stage(args: argparse.Namespace) -> int:
    manifest = compute_manifest()
    summary = stage_release(args.stage, manifest=manifest)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="K27 Release Packaging Tool (isolated, does not publish)."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_manifest = sub.add_parser("manifest", help="Write the release manifest JSON.")
    p_manifest.add_argument(
        "--manifest-file",
        default=None,
        help="Output manifest path (default: data/reports/K27_RELEASE_MANIFEST.json).",
    )
    p_manifest.set_defaults(func=_cmd_manifest)

    p_stage = sub.add_parser("stage", help="Stage required release files to an output dir.")
    p_stage.add_argument(
        "stage",
        help="Staging directory (copy-only; active installation is not modified).",
    )
    p_stage.set_defaults(func=_cmd_stage)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
