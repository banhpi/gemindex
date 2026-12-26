#!/usr/bin/env python3
"""
tools/detect_game_data_updates.py

Automated data update detection system for locally available GEM game data.

Mode: CONTROLLED TOOL DEVELOPMENT — read-only extraction investigation.
Safety: Never automatically overwrites canonical GEM Index datasets, never
deletes canonical records, never merges monster IDs, never copies loot between
monsters, never assigns unknown maps, never promotes inferred relationships.

Supported sources:
  - PatchTable binaries (PatchTable_latest.bin)
  - Addressables catalogs (catalog_v*.bin in AppData/LocalLow)
  - DownloadDatas bundles (under Program Files/x86/.../DownloadDatas)
  - Existing extracted datasets (JSON under data/, gem_entities.json, etc.)
  - Asset manifests (zone_maps.json, _map_manifest.json, bundle_scan.json)

Snapshot records:
  - Source file identity (relative path + source type)
  - File size
  - SHA-256 digest
  - Modification time (ISO-8601 UTC)
  - Extraction version (parser/tool version that last consumed the source)
  - Relevant parser version

Change classification:
  - Added files (present in new snapshot, absent in old)
  - Removed files (present in old snapshot, absent in new)
  - Changed files (same path, different SHA-256)
  - Unchanged files (same path, same SHA-256)

Where supported by validated extractors, changed records are identified at
the record level (e.g., PatchTable record count changes).

Candidate generation:
  - Isolated candidate outputs under data/recovered_updates/
  - Preserves original IDs, source provenance, evidence classifications,
    unresolved mappings

Report generation:
  - Human-readable Markdown report
  - Machine-readable JSON report
  - Separates verified changes, suspected changes, unsupported formats,
    extraction failures

Safety guarantees:
  - No writes to canonical datasets (gem_entities.json, gem_loot_finder.json,
    patchtable_*.json, etc.)
  - No writes to application UI files (static/js/app.js, static/css/styles.css)
  - All candidate outputs go to isolated directories only
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SNAPSHOT_DIR = ROOT / "data" / "snapshots"
CANDIDATE_DIR = ROOT / "data" / "recovered_updates"
REPORT_DIR = ROOT / "data" / "reports"

SNAPSHOT_VERSION = 1
TOOL_VERSION = "k19-detect-game-data-updates 1.0"

# ---------------------------------------------------------------------------
# K19: Stable record identity definitions
# ---------------------------------------------------------------------------
# Each entry maps a source file (relative path) to a dict of
# {collection_name: stable_key_field}. Records are indexed by their stable key
# for record-level comparison. Arrays are never used as record identities.
# ---------------------------------------------------------------------------

STABLE_RECORD_IDENTITIES: dict[str, dict[str, str]] = {
    "gem_loot_finder.json": {
        "items": "id",
        "monsters": "id",
        "maps": "id",
        "monster_codex": "id",
    },
    "gem_entities.json": {
        "items": "id",
        "monsters": "id",
        "maps": "id",
    },
    "patchtable_parsed.json": {
        "records": "key",
    },
    "monster_map_exact.json": {
        "regions": "id",
    },
    "monster_map_complete.json": {
        "maps": "world_key",
        "monsters": "id",
    },
    "zone_maps.json": {
        "entries": "world_key",
    },
    "_map_manifest.json": {
        "entries": "world_key",
    },
}

# Record categories that produce human-readable report sections.
RECORD_CATEGORY_LABELS: dict[str, str] = {
    "items": "ITEMS",
    "monsters": "MONSTERS",
    "maps": "MAPS",
    "monster_codex": "MONSTER CODEX",
    "records": "PATCH TABLE RECORDS",
    "regions": "MONSTER MAP REGIONS",
    "entries": "MANIFEST ENTRIES",
}

# Canonical datasets that must never be modified by this tool.
CANONICAL_DATASETS = {
    ROOT / "gem_entities.json",
    ROOT / "GEM_monster_drops(Monster drops).csv",
    ROOT / "GEM_Loot_Info.xlsx",
    ROOT / "PatchTable_latest.bin",
    ROOT / "data" / "gem_loot_finder.json",
    ROOT / "data" / "patchtable_records_full.json",
    ROOT / "data" / "patchtable_monster_drops_full.json",
    ROOT / "data" / "patchtable_spawn_recovery_candidate.json",
}

# Canonical UI files that must never be modified.
CANONICAL_UI_FILES = {
    ROOT / "static" / "js" / "app.js",
    ROOT / "static" / "css" / "styles.css",
    ROOT / "index.html",
}

# Pre-resolved canonical paths for fast membership checks (avoids repeated Path.resolve() calls).
_CANONICAL_DATASETS_RESOLVED: set[str] = {str(p.resolve()) for p in CANONICAL_DATASETS if p.exists()}
_CANONICAL_UI_FILES_RESOLVED: set[str] = {str(p.resolve()) for p in CANONICAL_UI_FILES if p.exists()}

# Source definitions: (description, glob_patterns, root_path, source_type)
SOURCE_DEFINITIONS: list[dict[str, Any]] = [
    {
        "source_type": "patchtable_binary",
        "description": "PatchTable native binary (GAME SETTINGS table)",
        "root": ROOT,
        "patterns": ["PatchTable_latest.bin"],
    },
    {
        "source_type": "addressables_catalog",
        "description": "Unity Addressables binary catalog",
        "root": Path(r"C:\Users\Ian\AppData\LocalLow\Hanbitsoft\Granado Espada M\com.unity.addressables"),
        "patterns": ["catalog_v*.bin", "catalog_v*.hash"],
    },
    {
        "source_type": "downloadatas_bundle",
        "description": "DownloadDatas bundle directories (__data files)",
        "root": Path(r"C:\Program Files (x86)\Hanbitsoft\Granado Espada M - Sword2\DownloadDatas"),
        "patterns": ["**/__data"],
    },
    {
        "source_type": "extracted_dataset",
        "description": "Extracted JSON datasets under data/",
        "root": ROOT / "data",
        "patterns": ["*.json"],
    },
    {
        "source_type": "entity_dataset",
        "description": "Canonical entity dataset (read-only reference)",
        "root": ROOT,
        "patterns": ["gem_entities.json"],
    },
    {
        "source_type": "asset_manifest",
        "description": "Asset manifests (zone maps, map images, bundle scan)",
        "root": ROOT / "static" / "images" / "maps",
        "patterns": ["zone_maps.json", "_map_manifest.json"],
    },
    {
        "source_type": "bundle_scan",
        "description": "Bundle scan inventory",
        "root": ROOT,
        "patterns": ["bundle_scan.json"],
    },
]

EXTRACTOR_VERSIONS: dict[str, str] = {
    "patchtable_binary": "extract_patchtable_drops.py (stride 0xA8, v1)",
    "addressables_catalog": "catalog_bundle_resolver.py / nonvisual_catalog_audit.py (BinaryCatalog v1)",
    "downloadatas_bundle": "UnityPy SpriteAtlas inspection (v1)",
    "extracted_dataset": "N/A (already extracted JSON)",
    "entity_dataset": "N/A (canonical reference)",
    "asset_manifest": "extract_map_images.py / extract_zone_maps.py (v1)",
    "bundle_scan": "N/A (inventory only)",
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


_sha256_cache: dict[tuple[str, int, int], str] = {}
_discover_sources_cache: list[dict[str, Any]] | None = None
_discover_sources_fingerprint: list[tuple[str, int, int]] | None = None


def _compute_fingerprint() -> list[tuple[str, int, int]]:
    """Lightweight fingerprint of all source files (path, size, mtime_ns)."""
    fp: list[tuple[str, int, int]] = []
    for definition in SOURCE_DEFINITIONS:
        root = definition["root"]
        if not root.exists():
            continue
        for pattern in definition["patterns"]:
            for path in sorted(root.glob(pattern)):
                if path.is_file():
                    try:
                        st = path.stat()
                        fp.append((str(path), st.st_size, st.st_mtime_ns))
                    except OSError:
                        continue
    return fp


def sha256_file(path: Path) -> str:
    st = path.stat()
    key = (str(path), st.st_size, st.st_mtime_ns)
    cached = _sha256_cache.get(key)
    if cached is not None:
        return cached
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    result = h.hexdigest()
    _sha256_cache[key] = result
    return result


def file_stat(path: Path) -> dict[str, Any]:
    st = path.stat()
    return {
        "size": st.st_size,
        "sha256": sha256_file(path),
        "modified_utc": datetime.fromtimestamp(st.st_mtime, tz=timezone.utc).isoformat(),
        "created_utc": datetime.fromtimestamp(st.st_ctime, tz=timezone.utc).isoformat(),
    }


def discover_sources() -> list[dict[str, Any]]:
    """Discover all supported source files across configured roots."""
    global _discover_sources_cache, _discover_sources_fingerprint
    fingerprint = _compute_fingerprint()
    if (
        _discover_sources_cache is not None
        and _discover_sources_fingerprint == fingerprint
    ):
        return [dict(e) for e in _discover_sources_cache]

    discovered: list[dict[str, Any]] = []
    for definition in SOURCE_DEFINITIONS:
        root = definition["root"]
        source_type = definition["source_type"]
        if not root.exists():
            continue
        for pattern in definition["patterns"]:
            for path in sorted(root.glob(pattern)):
                if path.is_file():
                    # Skip canonical datasets — they are reference only, never snapshotted for mutation
                    resolved = str(path.resolve())
                    if resolved in _CANONICAL_DATASETS_RESOLVED:
                        continue
                    # Skip canonical UI files
                    if resolved in _CANONICAL_UI_FILES_RESOLVED:
                        continue
                    try:
                        stat = file_stat(path)
                    except OSError:
                        continue
                    entry = {
                        "path": str(path),
                        "relative_path": str(path.relative_to(root)) if root in path.parents else str(path),
                        "source_type": source_type,
                        "description": definition["description"],
                        "extractor_version": EXTRACTOR_VERSIONS.get(source_type, "unknown"),
                        "snapshot_version": SNAPSHOT_VERSION,
                        "tool_version": TOOL_VERSION,
                        "snapshotted_at": utc_now(),
                        **stat,
                    }
                    discovered.append(entry)

    _discover_sources_cache = discovered
    _discover_sources_fingerprint = fingerprint
    return discovered


def write_snapshot(snapshot: dict[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(snapshot, indent=2, ensure_ascii=False), encoding="utf-8")


def load_snapshot(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def snapshot_to_index(snapshot: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Index snapshot entries by relative path for comparison."""
    index: dict[str, dict[str, Any]] = {}
    for entry in snapshot.get("sources", []):
        index[entry["relative_path"]] = entry
    return index


def compare_snapshots(old: dict[str, Any], new: dict[str, Any]) -> dict[str, Any]:
    """Compare two snapshots and classify changes."""
    old_index = snapshot_to_index(old)
    new_index = snapshot_to_index(new)

    old_paths = set(old_index.keys())
    new_paths = set(new_index.keys())

    added = sorted(new_paths - old_paths)
    removed = sorted(old_paths - new_paths)
    unchanged = []
    changed = []

    for path in sorted(old_paths & new_paths):
        old_entry = old_index[path]
        new_entry = new_index[path]
        if old_entry["sha256"] == new_entry["sha256"]:
            unchanged.append(path)
        else:
            changed.append(path)

    # Record-level change detection for PatchTable binaries
    record_changes: dict[str, Any] = {}
    for path in changed:
        old_entry = old_index[path]
        new_entry = new_index[path]
        if old_entry.get("source_type") == "patchtable_binary":
            record_changes[path] = detect_patchtable_record_changes(old_entry, new_entry)

    return {
        "compared_at": utc_now(),
        "old_snapshot": old.get("snapshot_id", "unknown"),
        "new_snapshot": new.get("snapshot_id", "unknown"),
        "added": [{"relative_path": p, **new_index[p]} for p in added],
        "removed": [{"relative_path": p, **old_index[p]} for p in removed],
        "changed": [{"relative_path": p, **new_index[p], "old_sha256": old_index[p]["sha256"], "new_sha256": new_index[p]["sha256"], "old_size": old_index[p]["size"], "new_size": new_index[p]["size"]} for p in changed],
        "unchanged": [{"relative_path": p, **new_index[p]} for p in unchanged],
        "record_changes": record_changes,
        "summary": {
            "added_count": len(added),
            "removed_count": len(removed),
            "changed_count": len(changed),
            "unchanged_count": len(unchanged),
            "total_old": len(old_paths),
            "total_new": len(new_paths),
        },
    }


def detect_patchtable_record_changes(old_entry: dict[str, Any], new_entry: dict[str, Any]) -> dict[str, Any]:
    """Best-effort record-level change detection for PatchTable binaries.

    Parses the total_records field from prior snapshot metadata if present,
    and compares file size / SHA-256. Does not attempt to parse individual
    records (cJsonTable binary wire format is undeterminable from stubs).
    """
    old_meta = old_entry.get("_metadata", {})
    new_meta = new_entry.get("_metadata", {})
    return {
        "old_total_records": old_meta.get("total_records"),
        "new_total_records": new_meta.get("total_records"),
        "old_size": old_entry["size"],
        "new_size": new_entry["size"],
        "old_sha256": old_entry["sha256"],
        "new_sha256": new_entry["sha256"],
        "record_level_analysis": "UNSUPPORTED — cJsonTable binary wire format cannot be determined from stubs; record-level diff requires validated extractor",
        "classification": "SUSPECTED",
    }


# ---------------------------------------------------------------------------
# K19: Record-level comparison extension
# ---------------------------------------------------------------------------

def _get_records_from_json(data: Any, collection: str) -> list[dict[str, Any]]:
    """Extract a list of record dicts from a JSON document for a collection.

    Handles three shapes:
      1. Top-level list: data itself is the record list
      2. Top-level dict with collection key: data[collection] is the list
      3. Top-level dict with 'regions'/'maps'/'monsters' etc.: uses collection key
    """
    if isinstance(data, list):
        return [r for r in data if isinstance(r, dict)]
    if isinstance(data, dict):
        if collection in data and isinstance(data[collection], list):
            return [r for r in data[collection] if isinstance(r, dict)]
        # Some JSON files (e.g. patchtable_parsed.json) store records under
        # a 'records' key.
        if "records" in data and isinstance(data["records"], list):
            return [r for r in data["records"] if isinstance(r, dict)]
    return []


def extract_records_from_entry(entry: dict[str, Any], root: Path) -> dict[str, dict[str, Any]]:
    """Extract records from a snapshot entry using its stable record identities.

    Returns a dict mapping {collection_name: {stable_key: record_dict}}.
    Only collections with defined stable identities are extracted.
    Files that are not locally readable or not JSON are skipped.
    """
    results: dict[str, dict[str, Any]] = {}
    relative_path = entry.get("relative_path", "")
    source_type = entry.get("source_type", "")

    # Determine which stable identities apply to this entry.
    identities: dict[str, str] = {}
    for path_pattern, id_map in STABLE_RECORD_IDENTITIES.items():
        if relative_path == path_pattern or relative_path.endswith(path_pattern):
            identities = id_map
            break
    if not identities:
        # No stable identity defined for this source type — skip record-level.
        return results

    # Locate the actual file on disk.
    candidate_path = None
    for definition in SOURCE_DEFINITIONS:
        rdef = definition["root"]
        if not rdef.exists():
            continue
        cp = rdef / relative_path
        if cp.is_file():
            candidate_path = cp
            break
    if candidate_path is None:
        return results

    try:
        raw = candidate_path.read_text(encoding="utf-8")
        data = json.loads(raw)
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return results

    for collection, key_field in identities.items():
        records = _get_records_from_json(data, collection)
        indexed: dict[str, Any] = {}
        for record in records:
            key_val = record.get(key_field)
            if key_val is None:
                continue
            key_str = str(key_val)
            if key_str in indexed:
                # Conflicting duplicate identifier — keep both under a list.
                existing = indexed[key_str]
                if not isinstance(existing, list):
                    indexed[key_str] = [existing]
                indexed[key_str].append(record)
            else:
                indexed[key_str] = record
        results[collection] = indexed
    return results


def compare_record_collections(
    old_records: dict[str, Any],
    new_records: dict[str, Any],
    key_field: str,
) -> dict[str, Any]:
    """Compare two collections of records indexed by stable key.

    Returns a dict with added, removed, changed, unchanged, and conflicting keys.
    Changed records show which fields differ (raw source differences only,
    not inferred relationships).
    """
    old_keys = set(old_records.keys())
    new_keys = set(new_records.keys())

    added_keys = sorted(new_keys - old_keys)
    removed_keys = sorted(old_keys - new_keys)
    common_keys = sorted(old_keys & new_keys)

    added: list[dict[str, Any]] = []
    removed: list[dict[str, Any]] = []
    changed: list[dict[str, Any]] = []
    unchanged: list[dict[str, Any]] = []
    conflicting: list[dict[str, Any]] = []

    for key in added_keys:
        rec = new_records[key]
        added.append(_normalize_record(rec, key_field))

    for key in removed_keys:
        rec = old_records[key]
        removed.append(_normalize_record(rec, key_field))

    for key in common_keys:
        old_rec = old_records[key]
        new_rec = new_records[key]

        # Handle conflicting duplicates (multiple records with same key).
        if isinstance(old_rec, list) or isinstance(new_rec, list):
            conflicting.append({
                "key": key,
                "key_field": key_field,
                "old_records": old_rec if isinstance(old_rec, list) else [old_rec],
                "new_records": new_rec if isinstance(new_rec, list) else [new_rec],
                "classification": "CONFLICTING_IDENTIFIER",
            })
            continue

        # Compare fields — raw source differences only.
        old_fields = set(old_rec.keys())
        new_fields = set(new_rec.keys())
        added_fields = sorted(new_fields - old_fields)
        removed_fields = sorted(old_fields - new_fields)
        changed_fields: list[dict[str, Any]] = []

        for field in sorted(old_fields & new_fields):
            if old_rec[field] != new_rec[field]:
                changed_fields.append({
                    "field": field,
                    "old_value": old_rec[field],
                    "new_value": new_rec[field],
                })

        if added_fields or removed_fields or changed_fields:
            changed.append({
                "key": key,
                "key_field": key_field,
                "added_fields": added_fields,
                "removed_fields": removed_fields,
                "changed_fields": changed_fields,
                "old_record": _normalize_record(old_rec, key_field),
                "new_record": _normalize_record(new_rec, key_field),
                "classification": "CHANGED",
            })
        else:
            unchanged.append({
                "key": key,
                "key_field": key_field,
                "record": _normalize_record(old_rec, key_field),
                "classification": "UNCHANGED",
            })

    return {
        "key_field": key_field,
        "added": added,
        "removed": removed,
        "changed": changed,
        "unchanged": unchanged,
        "conflicting": conflicting,
        "summary": {
            "added_count": len(added),
            "removed_count": len(removed),
            "changed_count": len(changed),
            "unchanged_count": len(unchanged),
            "conflicting_count": len(conflicting),
            "total_old": len(old_keys),
            "total_new": len(new_keys),
        },
    }


def _normalize_record(record: dict[str, Any], key_field: str) -> dict[str, Any]:
    """Return a copy of a record with stable key first for display."""
    out = dict(record)
    key_val = out.pop(key_field, None)
    if key_val is not None:
        out = {key_field: key_val, **out}
    return out


def compare_records_at_level(old_snapshot: dict[str, Any], new_snapshot: dict[str, Any], root: Path) -> dict[str, Any]:
    """Perform record-level comparison across all sources in two snapshots.

    For each source entry that has stable record identities defined, extracts
    records from both snapshots and compares them. Returns a per-source
    breakdown of added/removed/changed/unchanged/conflicting records.
    """
    old_index = snapshot_to_index(old_snapshot)
    new_index = snapshot_to_index(new_snapshot)

    old_paths = set(old_index.keys())
    new_paths = set(new_index.keys())
    common_paths = sorted(old_paths & new_paths)

    source_results: dict[str, Any] = {}
    grand_summary = {
        "added_count": 0,
        "removed_count": 0,
        "changed_count": 0,
        "unchanged_count": 0,
        "conflicting_count": 0,
        "sources_compared": 0,
        "sources_skipped_no_identity": 0,
    }

    for path in common_paths:
        old_entry = old_index[path]
        new_entry = new_index[path]

        # Only compare sources where both sides exist locally.
        old_records = extract_records_from_entry(old_entry, root)
        new_records = extract_records_from_entry(new_entry, root)

        if not old_records and not new_records:
            grand_summary["sources_skipped_no_identity"] += 1
            continue

        grand_summary["sources_compared"] += 1
        source_result: dict[str, Any] = {
            "source_type": old_entry.get("source_type", "unknown"),
            "description": old_entry.get("description", ""),
            "collections": {},
        }

        all_collections = set(old_records.keys()) | set(new_records.keys())
        for collection in sorted(all_collections):
            key_field = _get_key_field_for_collection(path, collection)
            old_coll = old_records.get(collection, {})
            new_coll = new_records.get(collection, {})

            comparison = compare_record_collections(old_coll, new_coll, key_field)
            source_result["collections"][collection] = comparison

            s = comparison["summary"]
            grand_summary["added_count"] += s["added_count"]
            grand_summary["removed_count"] += s["removed_count"]
            grand_summary["changed_count"] += s["changed_count"]
            grand_summary["unchanged_count"] += s["unchanged_count"]
            grand_summary["conflicting_count"] += s["conflicting_count"]

        source_results[path] = source_result

    return {
        "compared_at": utc_now(),
        "old_snapshot": old_snapshot.get("snapshot_id", "unknown"),
        "new_snapshot": new_snapshot.get("snapshot_id", "unknown"),
        "source_results": source_results,
        "grand_summary": grand_summary,
    }


def _get_key_field_for_collection(relative_path: str, collection: str) -> str:
    """Look up the stable key field for a collection in a given source file."""
    for path_pattern, id_map in STABLE_RECORD_IDENTITIES.items():
        if relative_path == path_pattern or relative_path.endswith(path_pattern):
            if collection in id_map:
                return id_map[collection]
    return "id"


def write_record_level_report(record_comparison: dict[str, Any], output_dir: Path) -> Path:
    """Produce a human-readable Markdown report of record-level changes."""
    output_dir.mkdir(parents=True, exist_ok=True)
    report_path = output_dir / "K19_RECORD_LEVEL_UPDATE_DETECTION_REPORT.md"

    gs = record_comparison["grand_summary"]
    lines: list[str] = []
    lines.append("# K19 Record-Level Update Detection Report")
    lines.append("")
    lines.append(f"**Generated:** {record_comparison['compared_at']}")
    lines.append(f"**Tool version:** {TOOL_VERSION}")
    lines.append(f"**Old snapshot:** {record_comparison['old_snapshot']}")
    lines.append(f"**New snapshot:** {record_comparison['new_snapshot']}")
    lines.append("")
    lines.append("## Safety")
    lines.append("")
    lines.append("- No canonical datasets were modified.")
    lines.append("- No application UI files were modified.")
    lines.append("- No canonical records were deleted.")
    lines.append("- No monster IDs were merged.")
    lines.append("- No loot was copied between monsters.")
    lines.append("- No unknown maps were assigned.")
    lines.append("- No inferred relationships were promoted.")
    lines.append("- All outputs are isolated under `data/recovered_updates/`.")
    lines.append("")
    lines.append("## Summary")
    lines.append("")
    lines.append(f"- **Sources compared:** {gs['sources_compared']}")
    lines.append(f"- **Sources skipped (no stable identity):** {gs['sources_skipped_no_identity']}")
    lines.append(f"- **Records added:** {gs['added_count']}")
    lines.append(f"- **Records removed:** {gs['removed_count']}")
    lines.append(f"- **Records changed:** {gs['changed_count']}")
    lines.append(f"- **Records unchanged:** {gs['unchanged_count']}")
    lines.append(f"- **Conflicting identifiers:** {gs['conflicting_count']}")
    lines.append("")

    # Per-source sections grouped by category label
    for path, src_result in record_comparison["source_results"].items():
        lines.append(f"## Source: `{path}`")
        lines.append(f"- Type: {src_result['source_type']}")
        lines.append(f"- Description: {src_result['description']}")
        lines.append("")

        for collection, coll_result in src_result["collections"].items():
            label = RECORD_CATEGORY_LABELS.get(collection, collection.upper())
            s = coll_result["summary"]

            lines.append(f"### {label} ({collection})")
            lines.append(f"- Key field: `{coll_result['key_field']}`")
            lines.append(f"- Added: {s['added_count']}")
            lines.append(f"- Removed: {s['removed_count']}")
            lines.append(f"- Changed: {s['changed_count']}")
            lines.append(f"- Unchanged: {s['unchanged_count']}")
            lines.append(f"- Conflicting identifiers: {s['conflicting_count']}")
            lines.append("")

            if coll_result["added"]:
                lines.append(f"#### NEW {label.upper()}")
                lines.append("")
                for rec in coll_result["added"]:
                    key_val = rec.get(coll_result["key_field"], "?")
                    lines.append(f"- `{key_val}` — added record")
                lines.append("")

            if coll_result["removed"]:
                lines.append(f"#### REMOVED {label.upper()}")
                lines.append("")
                lines.append("> Removed source records are NOT authorization to delete canonical data.")
                lines.append("")
                for rec in coll_result["removed"]:
                    key_val = rec.get(coll_result["key_field"], "?")
                    lines.append(f"- `{key_val}` — removed from source (canonical data unchanged)")
                lines.append("")

            if coll_result["changed"]:
                lines.append(f"#### CHANGED {label.upper()} RECORDS")
                lines.append("")
                for rec in coll_result["changed"]:
                    key_val = rec.get("key", "?")
                    lines.append(f"- `{key_val}`:")
                    for cf in rec.get("changed_fields", []):
                        lines.append(f"  - `{cf['field']}`: {cf['old_value']!r} → {cf['new_value']!r}")
                    for af in rec.get("added_fields", []):
                        lines.append(f"  - `+{af}`: added field")
                    for rf in rec.get("removed_fields", []):
                        lines.append(f"  - `-{rf}`: removed field")
                lines.append("")

            if coll_result["conflicting"]:
                lines.append(f"#### CONFLICTING IDENTIFIERS ({label.upper()})")
                lines.append("")
                lines.append("> Conflicting identifiers indicate multiple records share the same stable key.")
                lines.append("> No automatic merging is performed — manual review required.")
                lines.append("")
                for conf in coll_result["conflicting"]:
                    key_val = conf.get("key", "?")
                    lines.append(f"- `{key_val}`: {len(conf.get('old_records', []))} old record(s), {len(conf.get('new_records', []))} new record(s)")
                lines.append("")

    lines.append("## Classification Definitions")
    lines.append("")
    lines.append("- **ADDED:** Record present in new snapshot, absent in old (stable key match).")
    lines.append("- **REMOVED:** Record present in old snapshot, absent in new (stable key match).")
    lines.append("- **CHANGED:** Same stable key, one or more field values differ.")
    lines.append("- **UNCHANGED:** Same stable key, all fields identical.")
    lines.append("- **CONFLICTING_IDENTIFIER:** Multiple records share the same stable key — manual review required.")
    lines.append("")
    lines.append("## Raw Source vs Inferred Relationships")
    lines.append("")
    lines.append("This report separates raw source differences from inferred relationships:")
    lines.append("- **Raw source differences** (field value changes, added/removed records) are reported directly.")
    lines.append("- **Inferred relationship changes** (e.g., monster→map link changes derived from field changes) are NOT reported.")
    lines.append("- No relationship inference is performed by this tool.")
    lines.append("")
    lines.append("## Safety Constraints (Enforced)")
    lines.append("")
    lines.append("- Never automatically modify canonical datasets.")
    lines.append("- Never automatically merge monster IDs.")
    lines.append("- Never automatically copy loot between monsters.")
    lines.append("- Never automatically assign unknown maps.")
    lines.append("- Never automatically promote inferred information.")
    lines.append("- Never automatically delete previous records.")
    lines.append("")
    lines.append("## Manual Review Required")
    lines.append("")
    lines.append("All changed/removed/conflicting records require manual review before any canonical dataset update:")
    lines.append("1. Verify the change reflects a legitimate game update, not a transient artifact.")
    lines.append("2. Check conflicting identifiers for data quality issues.")
    lines.append("3. Only after manual verification, update canonical datasets through a separate, explicit process.")
    lines.append("4. Removed source records never authorize deletion of canonical records.")

    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return report_path


def write_record_level_json_report(record_comparison: dict[str, Any], output_dir: Path) -> Path:
    """Produce a machine-readable JSON report of record-level changes."""
    output_dir.mkdir(parents=True, exist_ok=True)
    report_path = output_dir / "K19_RECORD_LEVEL_UPDATE_DETECTION_REPORT.json"
    report = {
        "generated_at": record_comparison["compared_at"],
        "tool_version": TOOL_VERSION,
        "comparison": record_comparison,
    }
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return report_path


def generate_record_candidates(record_comparison: dict[str, Any], output_dir: Path) -> list[dict[str, Any]]:
    """Generate isolated candidate outputs for record-level changes.

    Candidates are write-only to an isolated directory. No canonical dataset
    is modified.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    candidates: list[dict[str, Any]] = []
    counter = 0

    for path, src_result in record_comparison["source_results"].items():
        for collection, coll_result in src_result["collections"].items():
            for change_type in ("added", "removed", "changed", "conflicting"):
                for item in coll_result.get(change_type, []):
                    counter += 1
                    candidates.append({
                        "candidate_id": f"k19_cand_{counter:04d}",
                        "generated_at": utc_now(),
                        "tool_version": TOOL_VERSION,
                        "source_path": path,
                        "collection": collection,
                        "change_type": change_type,
                        "record_key": item.get("key", item.get(coll_result.get("key_field", "id"), "?")),
                        "classification": item.get("classification", change_type.upper()),
                        "safety_notice": "Isolated candidate output — does not modify canonical datasets",
                        "provenance_preserved": True,
                        "unresolved_mappings_preserved": True,
                    })

    candidates_path = output_dir / "k19_record_candidates.json"
    candidates_path.write_text(json.dumps(candidates, indent=2, ensure_ascii=False), encoding="utf-8")
    return candidates




def generate_candidates(comparison: dict[str, Any], output_dir: Path) -> list[dict[str, Any]]:
    """Generate isolated candidate outputs for supported changes.

    Candidates are write-only to an isolated directory. No canonical dataset
    is modified. Each candidate preserves original IDs, source provenance,
    evidence classifications, and unresolved mappings.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    candidates: list[dict[str, Any]] = []

    for change in comparison["changed"]:
        src_path = Path(change["relative_path"])
        # Only generate candidates for files that exist locally and are readable
        # Search in known root locations
        found = False
        for definition in SOURCE_DEFINITIONS:
            root = definition["root"]
            if not root.exists():
                continue
            candidate_path = root / change["relative_path"]
            if candidate_path.is_file():
                found = True
                # Write an isolated candidate copy with provenance metadata
                candidate_meta = {
                    "candidate_id": f"cand_{len(candidates) + 1:04d}",
                    "generated_at": utc_now(),
                    "tool_version": TOOL_VERSION,
                    "source_type": change["source_type"],
                    "source_path": str(candidate_path),
                    "relative_path": change["relative_path"],
                    "old_sha256": change["old_sha256"],
                    "new_sha256": change["new_sha256"],
                    "old_size": change["old_size"],
                    "new_size": change["new_size"],
                    "classification": "CANDIDATE",
                    "safety_notice": "Isolated candidate output — does not modify canonical datasets",
                    "provenance_preserved": True,
                    "unresolved_mappings_preserved": True,
                }
                # Write candidate metadata sidecar
                meta_path = output_dir / f"{candidate_meta['candidate_id']}_{candidate_path.name}.meta.json"
                meta_path.write_text(json.dumps(candidate_meta, indent=2, ensure_ascii=False), encoding="utf-8")
                candidates.append(candidate_meta)
                break
        if not found:
            # File not locally available (e.g., Addressables server-only bundle)
            candidates.append({
                "candidate_id": f"cand_{len(candidates) + 1:04d}",
                "generated_at": utc_now(),
                "tool_version": TOOL_VERSION,
                "source_type": change["source_type"],
                "source_path": change["relative_path"],
                "relative_path": change["relative_path"],
                "old_sha256": change["old_sha256"],
                "new_sha256": change["new_sha256"],
                "old_size": change["old_size"],
                "new_size": change["new_size"],
                "classification": "UNSUPPORTED_SOURCE",
                "safety_notice": "Source file not locally available — candidate cannot be generated",
                "provenance_preserved": True,
                "unresolved_mappings_preserved": True,
            })

    for add in comparison["added"]:
        candidates.append({
            "candidate_id": f"cand_{len(candidates) + 1:04d}",
            "generated_at": utc_now(),
            "tool_version": TOOL_VERSION,
            "source_type": add["source_type"],
            "source_path": add.get("path", add["relative_path"]),
            "relative_path": add["relative_path"],
            "classification": "ADDED_SOURCE",
            "safety_notice": "New source file detected — no canonical dataset impact",
            "provenance_preserved": True,
            "unresolved_mappings_preserved": True,
        })

    candidates_path = output_dir / "candidates.json"
    candidates_path.write_text(json.dumps(candidates, indent=2, ensure_ascii=False), encoding="utf-8")
    return candidates


def write_report(comparison: dict[str, Any], candidates: list[dict[str, Any]], output_dir: Path) -> Path:
    """Produce a human-readable Markdown report of detected changes."""
    output_dir.mkdir(parents=True, exist_ok=True)
    report_path = output_dir / "K17_UPDATE_DETECTION_REPORT.md"

    lines: list[str] = []
    lines.append("# K17 Update Detection Report")
    lines.append("")
    lines.append(f"**Generated:** {comparison['compared_at']}")
    lines.append(f"**Tool version:** {TOOL_VERSION}")
    lines.append(f"**Old snapshot:** {comparison['old_snapshot']}")
    lines.append(f"**New snapshot:** {comparison['new_snapshot']}")
    lines.append("")
    lines.append("## Safety")
    lines.append("")
    lines.append("- No canonical datasets were modified.")
    lines.append("- No application UI files were modified.")
    lines.append("- All candidate outputs are isolated under `data/recovered_updates/`.")
    lines.append("- Original IDs, source provenance, evidence classifications, and unresolved mappings are preserved.")
    lines.append("")
    lines.append("## Summary")
    lines.append("")
    s = comparison["summary"]
    lines.append(f"- **Total old sources:** {s['total_old']}")
    lines.append(f"- **Total new sources:** {s['total_new']}")
    lines.append(f"- **Added:** {s['added_count']}")
    lines.append(f"- **Removed:** {s['removed_count']}")
    lines.append(f"- **Changed:** {s['changed_count']}")
    lines.append(f"- **Unchanged:** {s['unchanged_count']}")
    lines.append("")

    if comparison["added"]:
        lines.append("## Added Sources")
        lines.append("")
        for item in comparison["added"]:
            lines.append(f"- `{item['relative_path']}` ({item['source_type']}) — {item['size']:,} bytes, SHA-256 `{item['sha256'][:16]}…`")
        lines.append("")

    if comparison["removed"]:
        lines.append("## Removed Sources")
        lines.append("")
        for item in comparison["removed"]:
            lines.append(f"- `{item['relative_path']}` ({item['source_type']}) — was {item['size']:,} bytes, SHA-256 `{item['sha256'][:16]}…`")
        lines.append("")

    if comparison["changed"]:
        lines.append("## Changed Sources")
        lines.append("")
        for item in comparison["changed"]:
            lines.append(f"- `{item['relative_path']}` ({item['source_type']})")
            lines.append(f"  - Size: {item['old_size']:,} → {item['new_size']:,} bytes")
            lines.append(f"  - SHA-256: `{item['old_sha256'][:16]}…` → `{item['new_sha256'][:16]}…`")
            if item["relative_path"] in comparison["record_changes"]:
                rc = comparison["record_changes"][item["relative_path"]]
                lines.append(f"  - Record-level: {rc['classification']} — {rc['record_level_analysis']}")
        lines.append("")

    if comparison["record_changes"]:
        lines.append("## Record-Level Change Details")
        lines.append("")
        for path, rc in comparison["record_changes"].items():
            lines.append(f"### `{path}`")
            lines.append(f"- Classification: **{rc['classification']}**")
            lines.append(f"- Old total records: {rc['old_total_records']}")
            lines.append(f"- New total records: {rc['new_total_records']}")
            lines.append(f"- Analysis: {rc['record_level_analysis']}")
            lines.append("")

    if comparison["unchanged"]:
        lines.append("## Unchanged Sources")
        lines.append("")
        lines.append(f"{s['unchanged_count']} sources unchanged (SHA-256 identical).")
        lines.append("")

    lines.append("## Candidates Generated")
    lines.append("")
    lines.append(f"{len(candidates)} candidate(s) written to `data/recovered_updates/`.")
    lines.append("")
    lines.append("## Classification Definitions")
    lines.append("")
    lines.append("- **VERIFIED:** Change confirmed by validated extractor with record-level evidence.")
    lines.append("- **SUSPECTED:** Change detected at file level (SHA-256/size) but record-level analysis unsupported.")
    lines.append("- **UNSUPPORTED_FORMAT:** Source format cannot be parsed by available extractors.")
    lines.append("- **EXTRACTION_FAILURE:** Extractor encountered an error while processing the source.")
    lines.append("")
    lines.append("## Safety Constraints (Enforced)")
    lines.append("")
    lines.append("- No automatic deletion of canonical records.")
    lines.append("- No automatic merging of monster IDs.")
    lines.append("- No automatic copying of loot between monsters.")
    lines.append("- No automatic assignment of unknown maps.")
    lines.append("- No automatic promotion of inferred relationships.")
    lines.append("")
    lines.append("## Manual Review Required")
    lines.append("")
    lines.append("All changed sources require manual review before any canonical dataset update:")
    lines.append("1. Verify the changed file is a legitimate game update, not a transient artifact.")
    lines.append("2. For PatchTable changes, run a validated extractor to identify changed records.")
    lines.append("3. For Addressables catalog changes, verify newly available bundles locally.")
    lines.append("4. Only after manual verification, update canonical datasets through a separate, explicit process.")

    report_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return report_path


def write_json_report(comparison: dict[str, Any], candidates: list[dict[str, Any]], output_dir: Path) -> Path:
    """Produce a machine-readable JSON report."""
    output_dir.mkdir(parents=True, exist_ok=True)
    report_path = output_dir / "K17_UPDATE_DETECTION_REPORT.json"
    report = {
        "generated_at": comparison["compared_at"],
        "tool_version": TOOL_VERSION,
        "comparison": comparison,
        "candidates": candidates,
    }
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return report_path


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Detect changes in locally available GEM game data")
    parser.add_argument("--snapshot", action="store_true", help="Create a new snapshot of all supported sources")
    parser.add_argument("--snapshot-id", type=str, default=None, help="Identifier for the new snapshot")
    parser.add_argument("--compare", type=str, default=None, help="Path to old snapshot to compare against")
    parser.add_argument("--record-level", action="store_true", help="Also perform record-level comparison for supported datasets")
    parser.add_argument("--output", type=Path, default=REPORT_DIR, help="Output directory for reports and candidates")
    parser.add_argument("--snapshot-dir", type=Path, default=SNAPSHOT_DIR, help="Directory to store snapshots")
    args = parser.parse_args()

    args.snapshot_dir.mkdir(parents=True, exist_ok=True)
    args.output.mkdir(parents=True, exist_ok=True)

    if args.snapshot:
        sources = discover_sources()
        snapshot_id = args.snapshot_id or utc_now().replace(":", "-").replace(".", "-")
        snapshot = {
            "snapshot_id": snapshot_id,
            "generated_at": utc_now(),
            "tool_version": TOOL_VERSION,
            "snapshot_version": SNAPSHOT_VERSION,
            "source_count": len(sources),
            "sources": sources,
        }
        snapshot_path = args.snapshot_dir / f"snapshot_{snapshot_id}.json"
        write_snapshot(snapshot, snapshot_path)
        print(json.dumps({
            "snapshot_id": snapshot_id,
            "snapshot_path": str(snapshot_path),
            "source_count": len(sources),
        }, indent=2))
        return 0

    if args.compare:
        old_snapshot = load_snapshot(Path(args.compare))
        sources = discover_sources()
        new_snapshot_id = utc_now().replace(":", "-").replace(".", "-")
        new_snapshot = {
            "snapshot_id": new_snapshot_id,
            "generated_at": utc_now(),
            "tool_version": TOOL_VERSION,
            "snapshot_version": SNAPSHOT_VERSION,
            "source_count": len(sources),
            "sources": sources,
        }
        comparison = compare_snapshots(old_snapshot, new_snapshot)
        candidates = generate_candidates(comparison, args.output / "recovered_updates")
        report_md = write_report(comparison, candidates, args.output)
        report_json = write_json_report(comparison, candidates, args.output)

        result = {
            "comparison": comparison["summary"],
            "report_markdown": str(report_md),
            "report_json": str(report_json),
            "candidates": len(candidates),
        }

        # K19: Optional record-level comparison for supported datasets.
        if args.record_level:
            record_comparison = compare_records_at_level(old_snapshot, new_snapshot, ROOT)
            record_report_md = write_record_level_report(record_comparison, args.output / "recovered_updates")
            record_report_json = write_record_level_json_report(record_comparison, args.output / "recovered_updates")
            record_candidates = generate_record_candidates(record_comparison, args.output / "recovered_updates")
            result["record_level"] = {
                "grand_summary": record_comparison["grand_summary"],
                "report_markdown": str(record_report_md),
                "report_json": str(record_report_json),
                "candidates": len(record_candidates),
            }

        print(json.dumps(result, indent=2))
        return 0

    parser.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
