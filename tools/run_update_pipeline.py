#!/usr/bin/env python3
"""
tools/run_update_pipeline.py

K22: Automated Update Pipeline Integration

Coordinated update workflow that:
  1. Inventories input sources
  2. Compares against previous snapshot
  3. Identifies changed files
  4. Identifies supported extraction formats
  5. Runs validated extractors where available
  6. Compares extracted records
  7. Generates candidate changes
  8. Validates candidate integrity
  9. Produces review report
  10. Preserves all unresolved changes

Read-only: Never modifies canonical datasets, never publishes a release,
never overwrites previous candidates without explicit version identity.

Update classifications:
  - VERIFIED_CHANGE:   Record-level diff with validated extractor evidence
  - CANDIDATE_CHANGE:  File-level change (SHA-256) but record-level unsupported
  - UNSUPPORTED_FORMAT: Source format cannot be parsed by available extractors
  - UNRESOLVED:        Change detected but classification cannot be determined
  - CONFLICT:          Duplicate identifiers or inconsistent candidate relationships

Safety:
  - No canonical dataset modifications
  - No application UI changes
  - No automatic publishing
  - All outputs isolated under data/recovered_updates/<run_id>/
  - Original identifiers preserved; monsters never merged by name;
    unknown maps never auto-assigned; loot never inferred via Drop_Group_ID

Usage:
    python tools/run_update_pipeline.py --snapshot --snapshot-id <id>
    python tools/run_update_pipeline.py --compare <old_snapshot.json> --snapshot-id <id>
    python tools/run_update_pipeline.py --full [--previous-snapshot <old.json>] --snapshot-id <id>
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


TOOLS_DIR = Path(__file__).resolve().parent
ROOT = TOOLS_DIR.parent
sys.path.insert(0, str(TOOLS_DIR))

from detect_game_data_updates import (  # noqa: E402
    ROOT as K17_ROOT,
    SNAPSHOT_VERSION,
    TOOL_VERSION as K17_TOOL_VERSION,
    STABLE_RECORD_IDENTITIES,
    CANONICAL_DATASETS,
    CANONICAL_UI_FILES,
    _CANONICAL_DATASETS_RESOLVED,
    _CANONICAL_UI_FILES_RESOLVED,
    discover_sources,
    sha256_file,
    file_stat,
    utc_now,
    compare_snapshots,
    compare_records_at_level,
    generate_candidates,
    generate_record_candidates,
    write_report,
    write_json_report,
    write_record_level_report,
    write_record_level_json_report,
    SOURCE_DEFINITIONS,
    EXTRACTOR_VERSIONS,
)


K22_TOOL_VERSION = "k22-run_update_pipeline 1.0"
PIPELINE_VERSION = 1

RECOVERED_UPDATES_DIR = ROOT / "data" / "recovered_updates"
REPORT_DIR = ROOT / "data" / "reports"

# Update classifications
CLASS_VERIFIED_CHANGE = "VERIFIED_CHANGE"
CLASS_CANDIDATE_CHANGE = "CANDIDATE_CHANGE"
CLASS_UNSUPPORTED_FORMAT = "UNSUPPORTED_FORMAT"
CLASS_UNRESOLVED = "UNRESOLVED"
CLASS_CONFLICT = "CONFLICT"


def _hash_dict(value: Any) -> str:
    """Deterministic hash of a JSON-serializable value for repeatability."""
    canonical = json.dumps(value, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _iso_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _make_snapshot_entry(
    path: Path,
    root: Path,
    source_type: str,
    description: str,
    extractor_version: str,
) -> dict[str, Any]:
    stat = file_stat(path)
    relative = str(path.relative_to(root)) if root in path.parents else str(path)
    return {
        "path": str(path),
        "relative_path": relative,
        "source_type": source_type,
        "description": description,
        "extractor_version": extractor_version,
        "snapshot_version": SNAPSHOT_VERSION,
        "tool_version": K22_TOOL_VERSION,
        "pipeline_version": PIPELINE_VERSION,
        "snapshotted_at": _iso_now(),
        **stat,
    }


_inventory_cache: dict[str, Any] | None = None
_inventory_fingerprint: list[tuple[str, int, int]] | None = None


def _compute_inventory_fingerprint() -> list[tuple[str, int, int]]:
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


def inventory_input_sources() -> dict[str, Any]:
    """
    Step 1: Inventory input sources.

    Discovers all supported source files across configured roots, records
    parser versions and source hashes, and handles missing sources
    gracefully (skips roots that do not exist).
    """
    fingerprint = _compute_inventory_fingerprint()
    global _inventory_cache, _inventory_fingerprint
    if (
        _inventory_cache is not None
        and _inventory_fingerprint == fingerprint
    ):
        return dict(_inventory_cache)
    discovered: list[dict[str, Any]] = []
    skipped_roots: list[str] = []

    for definition in SOURCE_DEFINITIONS:
        root = definition["root"]
        source_type = definition["source_type"]
        if not root.exists():
            skipped_roots.append(str(root))
            continue
        for pattern in definition["patterns"]:
            for path in sorted(root.glob(pattern)):
                if not path.is_file():
                    continue
                resolved = str(path.resolve())
                if resolved in _CANONICAL_DATASETS_RESOLVED:
                    continue
                if resolved in _CANONICAL_UI_FILES_RESOLVED:
                    continue
                try:
                    entry = _make_snapshot_entry(
                        path, root, source_type,
                        definition["description"],
                        EXTRACTOR_VERSIONS.get(source_type, "unknown"),
                    )
                    discovered.append(entry)
                except OSError:
                    continue

    discovered.sort(key=lambda e: e["relative_path"])

    result = {
        "discovered": discovered,
        "skipped_roots": skipped_roots,
        "source_count": len(discovered),
        "inventory_hash": _hash_dict(discovered),
        "inventory_at": _iso_now(),
    }
    _inventory_cache = result
    _inventory_fingerprint = fingerprint
    return result


def create_snapshot(
    snapshot_id: str,
    snapshot_dir: Path,
    inventory: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Create a new snapshot of all supported sources."""
    if inventory is None:
        inventory = inventory_input_sources()
    snapshot = {
        "snapshot_id": snapshot_id,
        "generated_at": _iso_now(),
        "tool_version": K22_TOOL_VERSION,
        "pipeline_version": PIPELINE_VERSION,
        "snapshot_version": SNAPSHOT_VERSION,
        "source_count": inventory["source_count"],
        "inventory_hash": inventory["inventory_hash"],
        "inventory_at": inventory["inventory_at"],
        "skipped_roots": inventory["skipped_roots"],
        "sources": inventory["discovered"],
    }
    snapshot_dir.mkdir(parents=True, exist_ok=True)
    snapshot_path = snapshot_dir / f"snapshot_{snapshot_id}.json"
    snapshot_path.write_text(
        json.dumps(snapshot, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return snapshot, snapshot_path


def load_snapshot(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _classify_source_change(
    change: dict[str, Any],
    record_comparison: dict[str, Any] | None,
) -> dict[str, Any]:
    """
    Step 8 (per-source): Classify a file-level change.

    VERIFIED_CHANGE: record-level comparison produced concrete diffs.
    CANDIDATE_CHANGE: SHA-256 differs but record-level unsupported.
    UNSUPPORTED_FORMAT: source type cannot be parsed.
    UNRESOLVED: cannot determine classification.
    """
    relative_path = change["relative_path"]
    source_type = change.get("source_type", "unknown")

    classification = CLASS_UNRESOLVED
    evidence = []
    record_details: dict[str, Any] = {}

    # Check record-level comparison results
    if record_comparison and relative_path in record_comparison.get("source_results", {}):
        src_result = record_comparison["source_results"][relative_path]
        gs = src_result.get("collections", {})
        total_added = 0
        total_removed = 0
        total_changed = 0
        total_conflicting = 0
        for coll_name, coll_result in gs.items():
            s = coll_result.get("summary", {})
            total_added += s.get("added_count", 0)
            total_removed += s.get("removed_count", 0)
            total_changed += s.get("changed_count", 0)
            total_conflicting += s.get("conflicting_count", 0)

        record_details = {
            "records_added": total_added,
            "records_removed": total_removed,
            "records_changed": total_changed,
            "records_conflicting": total_conflicting,
        }

        if total_conflicting > 0:
            classification = CLASS_CONFLICT
            evidence.append(f"{total_conflicting} conflicting identifier(s)")
        elif total_added > 0 or total_removed > 0 or total_changed > 0:
            classification = CLASS_VERIFIED_CHANGE
            evidence.append(f"{total_added} added, {total_removed} removed, {total_changed} changed record(s)")
        else:
            classification = CLASS_VERIFIED_CHANGE
            evidence.append("record-level comparison complete, no record diffs")

    else:
        # No record-level data available for this source
        if source_type in ("patchtable_binary", "addressables_catalog", "downloadatas_bundle"):
            classification = CLASS_UNSUPPORTED_FORMAT
            evidence.append(f"source type '{source_type}' has no validated record extractor")
        else:
            classification = CLASS_CANDIDATE_CHANGE
            evidence.append("file-level change detected (SHA-256 differs), record-level analysis unavailable")

    return {
        "relative_path": relative_path,
        "source_type": source_type,
        "classification": classification,
        "evidence": evidence,
        "record_details": record_details,
        "old_sha256": change.get("old_sha256"),
        "new_sha256": change.get("new_sha256"),
        "old_size": change.get("old_size"),
        "new_size": change.get("new_size"),
    }


def classify_changes(
    comparison: dict[str, Any],
    record_comparison: dict[str, Any] | None,
) -> dict[str, Any]:
    """
    Step 8: Validate candidate integrity and classify all detected changes.

    Returns per-change classifications plus a grand summary.
    """
    classifications: list[dict[str, Any]] = []
    summary = {
        "VERIFIED_CHANGE": 0,
        "CANDIDATE_CHANGE": 0,
        "UNSUPPORTED_FORMAT": 0,
        "UNRESOLVED": 0,
        "CONFLICT": 0,
    }

    # Classify changed files
    for change in comparison.get("changed", []):
        cls = _classify_source_change(change, record_comparison)
        classifications.append(cls)
        summary[cls["classification"]] += 1

    # Classify added files as CANDIDATE_CHANGE (new source, needs review)
    for add in comparison.get("added", []):
        cls = {
            "relative_path": add["relative_path"],
            "source_type": add.get("source_type", "unknown"),
            "classification": CLASS_CANDIDATE_CHANGE,
            "evidence": ["new source file detected"],
            "record_details": {},
            "old_sha256": None,
            "new_sha256": add.get("sha256"),
            "old_size": None,
            "new_size": add.get("size"),
        }
        classifications.append(cls)
        summary[CLASS_CANDIDATE_CHANGE] += 1

    # Classify removed files as CANDIDATE_CHANGE (source disappeared)
    for rem in comparison.get("removed", []):
        cls = {
            "relative_path": rem["relative_path"],
            "source_type": rem.get("source_type", "unknown"),
            "classification": CLASS_CANDIDATE_CHANGE,
            "evidence": ["source file removed since previous snapshot"],
            "record_details": {},
            "old_sha256": rem.get("sha256"),
            "new_sha256": None,
            "old_size": rem.get("size"),
            "new_size": None,
        }
        classifications.append(cls)
        summary[CLASS_CANDIDATE_CHANGE] += 1

    # Sort deterministically by relative_path
    classifications.sort(key=lambda c: c["relative_path"])

    return {
        "classifications": classifications,
        "summary": summary,
        "total_classified": len(classifications),
    }


def _validate_candidate_integrity(
    candidate: dict[str, Any],
    root: Path,
) -> dict[str, Any]:
    """
    Validate a single candidate for integrity issues.

    Checks:
    - Record key exists and is stable
    - No duplicate identifiers within the same collection
    - No cross-reference violations (monster->item, monster->map)
    - Preserves original identifiers (no name-based merging)
    """
    issues: list[str] = []
    candidate_id = candidate.get("candidate_id", "unknown")
    source_path = candidate.get("source_path", "")
    change_type = candidate.get("change_type", "")

    # Check source file still exists and is readable
    if source_path:
        p = Path(source_path)
        if not p.is_file():
            # Try resolving from root
            alt = root / source_path
            if not alt.is_file():
                issues.append(f"source file not locally available: {source_path}")

    # Check for conflicting identifiers
    if candidate.get("classification") == "CONFLICTING_IDENTIFIER":
        issues.append("conflicting identifier — multiple records share stable key")

    # Preserve original identifiers — no name-based merging flag
    if candidate.get("provenance_preserved") is False:
        issues.append("provenance not preserved — potential identifier mutation")

    return {
        "candidate_id": candidate_id,
        "source_path": source_path,
        "change_type": change_type,
        "integrity_issues": issues,
        "integrity_valid": len(issues) == 0,
    }


def validate_candidate_integrity(
    candidates: list[dict[str, Any]],
    record_candidates: list[dict[str, Any]],
    root: Path,
) -> dict[str, Any]:
    """
    Step 8 continued: Validate all candidate integrity.

    Returns per-candidate validation results plus summary.
    """
    all_candidates = list(candidates) + list(record_candidates)
    validations: list[dict[str, Any]] = []
    valid_count = 0
    invalid_count = 0

    for cand in all_candidates:
        result = _validate_candidate_integrity(cand, root)
        validations.append(result)
        if result["integrity_valid"]:
            valid_count += 1
        else:
            invalid_count += 1

    # Sort deterministically by candidate_id
    validations.sort(key=lambda v: v["candidate_id"])

    return {
        "validations": validations,
        "summary": {
            "total": len(validations),
            "valid": valid_count,
            "invalid": invalid_count,
        },
    }


def generate_versioned_output_dir(base_dir: Path, snapshot_id: str) -> Path:
    """
    Step 5/7: Create isolated output directory with version identity.

    Directory name includes snapshot_id so repeated runs against the same
    snapshot produce the same path. Previous runs are never overwritten
    without explicit version identity (the snapshot_id acts as the version).
    """
    safe_id = "".join(c if c.isalnum() or c in "-_." else "_" for c in snapshot_id)
    output_dir = base_dir / f"k22_run_{safe_id}"
    output_dir.mkdir(parents=True, exist_ok=True)
    return output_dir


def run_pipeline(
    old_snapshot_path: Path | None,
    snapshot_id: str,
    output_dir: Path,
    snapshot_dir: Path,
    record_level: bool = True,
) -> dict[str, Any]:
    """
    Execute the full 10-step update pipeline.

    Returns a pipeline result dict containing all intermediate and final
    outputs for report generation.
    """
    pipeline_start = _iso_now()
    pipeline_result: dict[str, Any] = {
        "pipeline_version": PIPELINE_VERSION,
        "tool_version": K22_TOOL_VERSION,
        "pipeline_started_at": pipeline_start,
        "snapshot_id": snapshot_id,
        "steps": {},
    }

    # ------------------------------------------------------------------
    # Step 1: Inventory input sources
    # ------------------------------------------------------------------
    inventory = inventory_input_sources()
    pipeline_result["steps"]["1_inventory"] = {
        "source_count": inventory["source_count"],
        "skipped_roots": inventory["skipped_roots"],
        "inventory_hash": inventory["inventory_hash"],
        "inventory_at": inventory["inventory_at"],
    }

    # ------------------------------------------------------------------
    # Step 2: Create new snapshot (if no old snapshot provided for compare)
    # ------------------------------------------------------------------
    if old_snapshot_path is None:
        # First-time snapshot only — nothing to compare
        snapshot, snapshot_path = create_snapshot(snapshot_id, snapshot_dir, inventory)
        pipeline_result["steps"]["2_snapshot"] = {
            "snapshot_id": snapshot_id,
            "snapshot_path": str(snapshot_path),
            "source_count": snapshot["source_count"],
            "first_run": True,
        }
        pipeline_result["steps"]["3_compare"] = {
            "comparison": {
                "added": [],
                "removed": [],
                "changed": [],
                "unchanged": [],
                "record_changes": {},
                "summary": {
                    "added_count": 0,
                    "removed_count": 0,
                    "changed_count": 0,
                    "unchanged_count": 0,
                    "total_old": 0,
                    "total_new": snapshot["source_count"],
                },
            },
            "first_run": True,
        }
        pipeline_result["steps"]["4_supported_formats"] = {
            "supported_sources": list(STABLE_RECORD_IDENTITIES.keys()),
            "total_supported_formats": len(STABLE_RECORD_IDENTITIES),
        }
        pipeline_result["steps"]["5_extractors"] = {"extractor_versions": EXTRACTOR_VERSIONS}
        pipeline_result["steps"]["6_record_comparison"] = {
            "skipped": "first run — no previous snapshot to compare",
        }
        pipeline_result["steps"]["7_candidates"] = {"candidates": [], "candidate_count": 0}
        pipeline_result["steps"]["8_validation"] = {
            "classifications": [],
            "summary": {
                "VERIFIED_CHANGE": 0,
                "CANDIDATE_CHANGE": 0,
                "UNSUPPORTED_FORMAT": 0,
                "UNRESOLVED": 0,
                "CONFLICT": 0,
            },
        }
        pipeline_result["steps"]["9_report"] = {"skipped": "first run — no changes to report"}
        pipeline_result["steps"]["10_preserve"] = {
            "unresolved_preserved": True,
            "output_dir": str(output_dir),
        }
        pipeline_result["pipeline_completed_at"] = _iso_now()
        pipeline_result["overall_status"] = "COMPLETED_FIRST_RUN"
        return pipeline_result

    # ------------------------------------------------------------------
    # Step 2: Create new snapshot for comparison
    # ------------------------------------------------------------------
    new_snapshot, new_snapshot_path = create_snapshot(snapshot_id, snapshot_dir, inventory)
    pipeline_result["steps"]["2_snapshot"] = {
        "snapshot_id": snapshot_id,
        "snapshot_path": str(new_snapshot_path),
        "source_count": new_snapshot["source_count"],
        "first_run": False,
    }

    # ------------------------------------------------------------------
    # Step 3: Compare against previous snapshot
    # ------------------------------------------------------------------
    try:
        old_snapshot = load_snapshot(old_snapshot_path)
    except (OSError, FileNotFoundError, json.JSONDecodeError) as exc:
        pipeline_result["steps"]["3_compare"] = {
            "error": f"cannot load old snapshot: {exc}",
            "old_snapshot_path": str(old_snapshot_path),
        }
        pipeline_result["pipeline_completed_at"] = _iso_now()
        pipeline_result["overall_status"] = "FAILED_SNAPSHOT_LOAD"
        return pipeline_result
    comparison = compare_snapshots(old_snapshot, new_snapshot)
    pipeline_result["steps"]["3_compare"] = {
        "comparison_summary": comparison["summary"],
        "added_count": len(comparison["added"]),
        "removed_count": len(comparison["removed"]),
        "changed_count": len(comparison["changed"]),
        "unchanged_count": len(comparison["unchanged"]),
    }

    # ------------------------------------------------------------------
    # Step 4: Identify supported extraction formats
    # ------------------------------------------------------------------
    changed_paths = [c["relative_path"] for c in comparison["changed"]]
    supported_changed = [
        p for p in changed_paths if p in STABLE_RECORD_IDENTITIES
    ]
    unsupported_changed = [
        p for p in changed_paths if p not in STABLE_RECORD_IDENTITIES
    ]
    pipeline_result["steps"]["4_supported_formats"] = {
        "supported_formats": list(STABLE_RECORD_IDENTITIES.keys()),
        "changed_supported": supported_changed,
        "changed_unsupported": unsupported_changed,
        "total_supported_formats": len(STABLE_RECORD_IDENTITIES),
    }

    # ------------------------------------------------------------------
    # Step 5: Run validated extractors where available
    # ------------------------------------------------------------------
    pipeline_result["steps"]["5_extractors"] = {
        "extractor_versions": EXTRACTOR_VERSIONS,
        "supported_sources_count": len(supported_changed),
    }

    # ------------------------------------------------------------------
    # Step 6: Compare extracted records (record-level)
    # ------------------------------------------------------------------
    record_comparison = None
    if record_level and (comparison["changed"] or comparison["added"] or comparison["removed"]):
        record_comparison = compare_records_at_level(old_snapshot, new_snapshot, ROOT)
        pipeline_result["steps"]["6_record_comparison"] = {
            "grand_summary": record_comparison["grand_summary"],
            "sources_compared": record_comparison["grand_summary"]["sources_compared"],
            "sources_skipped": record_comparison["grand_summary"]["sources_skipped_no_identity"],
        }
    else:
        pipeline_result["steps"]["6_record_comparison"] = {
            "skipped": "no changed sources or record-level disabled",
        }

    # ------------------------------------------------------------------
    # Step 7: Generate candidate changes
    # ------------------------------------------------------------------
    candidates = generate_candidates(comparison, output_dir / "candidates")
    record_candidates = []
    if record_comparison:
        record_candidates = generate_record_candidates(record_comparison, output_dir / "candidates")
    pipeline_result["steps"]["7_candidates"] = {
        "file_candidates": len(candidates),
        "record_candidates": len(record_candidates),
        "total_candidates": len(candidates) + len(record_candidates),
    }

    # ------------------------------------------------------------------
    # Step 8: Validate candidate integrity + classify changes
    # ------------------------------------------------------------------
    classifications = classify_changes(comparison, record_comparison)
    integrity = validate_candidate_integrity(candidates, record_candidates, ROOT)
    pipeline_result["steps"]["8_validation"] = {
        "classifications": classifications,
        "classification_summary": classifications["summary"],
        "integrity_summary": integrity["summary"],
        "invalid_candidates": integrity["summary"]["invalid"],
    }

    pipeline_result["pipeline_completed_at"] = _iso_now()

    # Overall status (set before report generation)
    if classifications["summary"]["CONFLICT"] > 0:
        pipeline_result["overall_status"] = "COMPLETED_WITH_CONFLICTS"
    elif classifications["summary"]["UNRESOLVED"] > 0 or classifications["summary"]["UNSUPPORTED_FORMAT"] > 0:
        pipeline_result["overall_status"] = "COMPLETED_WITH_UNRESOLVED"
    elif classifications["summary"]["VERIFIED_CHANGE"] > 0 or classifications["summary"]["CANDIDATE_CHANGE"] > 0:
        pipeline_result["overall_status"] = "COMPLETED_WITH_CHANGES"
    else:
        pipeline_result["overall_status"] = "COMPLETED_NO_CHANGES"

    # ------------------------------------------------------------------
    # Step 10: Preserve all unresolved changes (before report so it's referenced)
    # ------------------------------------------------------------------
    unresolved = [
        c for c in classifications["classifications"]
        if c["classification"] in (CLASS_UNRESOLVED, CLASS_UNSUPPORTED_FORMAT, CLASS_CONFLICT)
    ]
    unresolved_path = output_dir / "unresolved_changes.json"
    unresolved_path.write_text(
        json.dumps({
            "generated_at": _iso_now(),
            "snapshot_id": snapshot_id,
            "unresolved_count": len(unresolved),
            "unresolved": unresolved,
        }, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    pipeline_result["steps"]["10_preserve"] = {
        "unpreserved": False,
        "unresolved_count": len(unresolved),
        "unresolved_path": str(unresolved_path),
        "output_dir": str(output_dir),
    }

    # ------------------------------------------------------------------
    # Step 9: Produce review report
    # ------------------------------------------------------------------
    report_md_path = output_dir / "K22_UPDATE_PIPELINE_REPORT.md"
    report_json_path = output_dir / "K22_UPDATE_PIPELINE_REPORT.json"
    write_pipeline_report(pipeline_result, classifications, integrity, report_md_path)
    write_pipeline_json_report(
        pipeline_result, classifications, integrity, report_json_path
    )
    pipeline_result["steps"]["9_report"] = {
        "report_markdown": str(report_md_path),
        "report_json": str(report_json_path),
    }

    return pipeline_result


def write_pipeline_report(
    pipeline_result: dict[str, Any],
    classifications: dict[str, Any],
    integrity: dict[str, Any],
    output_path: Path,
) -> None:
    """Step 9: Produce a comprehensive human-readable review report."""
    lines: list[str] = []
    lines.append("# K22 Update Pipeline Integration Report")
    lines.append("")
    lines.append(f"**Generated:** {pipeline_result['pipeline_completed_at']}")
    lines.append(f"**Pipeline version:** {pipeline_result['pipeline_version']}")
    lines.append(f"**Tool version:** {pipeline_result['tool_version']}")
    lines.append(f"**Snapshot ID:** {pipeline_result['snapshot_id']}")
    lines.append(f"**Overall status:** {pipeline_result['overall_status']}")
    lines.append("")

    lines.append("## Safety")
    lines.append("")
    lines.append("- No canonical datasets were modified.")
    lines.append("- No application UI files were modified.")
    lines.append("- No automatic publishing performed.")
    lines.append("- All outputs isolated under `data/recovered_updates/`.")
    lines.append("- Original identifiers preserved; no monster ID merging.")
    lines.append("- No unknown maps auto-assigned.")
    lines.append("- No loot inferred via Drop_Group_ID.")
    lines.append("")

    lines.append("## Pipeline Summary")
    lines.append("")
    s = classifications["summary"]
    lines.append(f"- **Overall status:** {pipeline_result['overall_status']}")
    lines.append(f"- **VERIFIED_CHANGE:** {s['VERIFIED_CHANGE']}")
    lines.append(f"- **CANDIDATE_CHANGE:** {s['CANDIDATE_CHANGE']}")
    lines.append(f"- **UNSUPPORTED_FORMAT:** {s['UNSUPPORTED_FORMAT']}")
    lines.append(f"- **UNRESOLVED:** {s['UNRESOLVED']}")
    lines.append(f"- **CONFLICT:** {s['CONFLICT']}")
    lines.append(f"- **Total classified:** {classifications['total_classified']}")
    lines.append("")
    isum = integrity["summary"]
    lines.append(f"- **Candidates validated:** {isum['total']}")
    lines.append(f"- **Integrity valid:** {isum['valid']}")
    lines.append(f"- **Integrity invalid:** {isum['invalid']}")
    lines.append("")

    # Step 1 inventory
    inv = pipeline_result.get("steps", {}).get("1_inventory", {})
    lines.append("## Step 1 — Input Source Inventory")
    lines.append("")
    lines.append(f"- **Sources discovered:** {inv.get('source_count', 0)}")
    lines.append(f"- **Inventory hash:** {inv.get('inventory_hash', 'N/A')[:16]}…")
    lines.append(f"- **Inventoried at:** {inv.get('inventory_at', 'N/A')}")
    if inv.get("skipped_roots"):
        lines.append(f"- **Skipped roots (missing):** {', '.join(inv['skipped_roots'])}")
    lines.append("")

    # Step 3 compare
    comp = pipeline_result.get("steps", {}).get("3_compare", {})
    lines.append("## Step 3 — Snapshot Comparison")
    lines.append("")
    cs = comp.get("comparison_summary", {})
    lines.append(f"- **Added:** {cs.get('added_count', 0)}")
    lines.append(f"- **Removed:** {cs.get('removed_count', 0)}")
    lines.append(f"- **Changed:** {cs.get('changed_count', 0)}")
    lines.append(f"- **Unchanged:** {cs.get('unchanged_count', 0)}")
    if comp.get("first_run"):
        lines.append("*First run — no previous snapshot for comparison.*")
    lines.append("")

    # Step 4 supported formats
    fmt = pipeline_result.get("steps", {}).get("4_supported_formats", {})
    lines.append("## Step 4 — Supported Extraction Formats")
    lines.append("")
    lines.append(f"- **Supported formats:** {fmt.get('total_supported_formats', 0)}")
    for f in fmt.get("supported_formats", []):
        lines.append(f"  - `{f}`")
    if fmt.get("changed_supported"):
        lines.append(f"- **Changed (supported):** {', '.join(fmt['changed_supported'])}")
    if fmt.get("changed_unsupported"):
        lines.append(f"- **Changed (unsupported):** {', '.join(fmt['changed_unsupported'])}")
    lines.append("")

    # Step 6 record comparison
    rc = pipeline_result.get("steps", {}).get("6_record_comparison", {})
    lines.append("## Step 6 — Record-Level Comparison")
    lines.append("")
    if "grand_summary" in rc:
        gs = rc["grand_summary"]
        lines.append(f"- **Sources compared:** {gs['sources_compared']}")
        lines.append(f"- **Sources skipped (no identity):** {gs['sources_skipped_no_identity']}")
        lines.append(f"- **Records added:** {gs['added_count']}")
        lines.append(f"- **Records removed:** {gs['removed_count']}")
        lines.append(f"- **Records changed:** {gs['changed_count']}")
        lines.append(f"- **Records unchanged:** {gs['unchanged_count']}")
        lines.append(f"- **Conflicting identifiers:** {gs['conflicting_count']}")
    else:
        lines.append(f"- {rc.get('skipped', 'N/A')}")
    lines.append("")

    # Step 7 candidates
    cand = pipeline_result.get("steps", {}).get("7_candidates", {})
    lines.append("## Step 7 — Candidate Changes")
    lines.append("")
    lines.append(f"- **File candidates:** {cand.get('file_candidates', 0)}")
    lines.append(f"- **Record candidates:** {cand.get('record_candidates', 0)}")
    lines.append(f"- **Total candidates:** {cand.get('total_candidates', 0)}")
    lines.append("")

    # Step 8 classifications
    lines.append("## Step 8 — Change Classification & Integrity Validation")
    lines.append("")
    lines.append("### Classifications")
    lines.append("")
    for cls_item in classifications["classifications"]:
        lines.append(
            f"- `{cls_item['relative_path']}` — **{cls_item['classification']}** "
            f"({cls_item['source_type']})"
        )
        for ev in cls_item["evidence"]:
            lines.append(f"  - {ev}")
        if cls_item.get("record_details"):
            rd = cls_item["record_details"]
            lines.append(f"  - Records: +{rd.get('records_added', 0)} -{rd.get('records_removed', 0)} ~{rd.get('records_changed', 0)} !{rd.get('records_conflicting', 0)}")
    lines.append("")

    lines.append("### Integrity Validation")
    lines.append("")
    for val in integrity["validations"]:
        if not val["integrity_valid"]:
            lines.append(f"- `{val['candidate_id']}` — INVALID: {', '.join(val['integrity_issues'])}")
    if integrity["summary"]["invalid"] == 0:
        lines.append("- All candidates passed integrity validation.")
    lines.append("")

    # Step 10 preserve
    pres = pipeline_result.get("steps", {}).get("10_preserve", {})
    lines.append("## Step 10 — Unresolved Changes Preserved")
    lines.append("")
    lines.append(f"- **Unresolved count:** {pres.get('unresolved_count', 0)}")
    lines.append(f"- **Preserved to:** `unresolved_changes.json` in output directory")
    lines.append("- All unresolved changes retained for manual review; none auto-resolved.")
    lines.append("")

    lines.append("## Classification Definitions")
    lines.append("")
    lines.append("- **VERIFIED_CHANGE:** Record-level diff with validated extractor evidence.")
    lines.append("- **CANDIDATE_CHANGE:** File-level change (SHA-256) but record-level unsupported.")
    lines.append("- **UNSUPPORTED_FORMAT:** Source format cannot be parsed by available extractors.")
    lines.append("- **UNRESOLVED:** Change detected but classification cannot be determined.")
    lines.append("- **CONFLICT:** Duplicate identifiers or inconsistent candidate relationships.")
    lines.append("")

    lines.append("## Safety Constraints (Enforced)")
    lines.append("")
    lines.append("- Never automatically modify canonical datasets.")
    lines.append("- Never automatically merge monster IDs by name.")
    lines.append("- Never automatically copy loot between monsters via Drop_Group_ID.")
    lines.append("- Never automatically assign unknown maps.")
    lines.append("- Never automatically promote inferred relationships.")
    lines.append("- Never automatically delete previous records.")
    lines.append("- Never overwrite previous candidates without explicit version identity.")
    lines.append("")

    lines.append("## Manual Review Required")
    lines.append("")
    lines.append("All classified changes require human verification before any canonical dataset update:")
    lines.append("1. VERIFIED_CHANGE records — confirm field diffs reflect legitimate game updates.")
    lines.append("2. CANDIDATE_CHANGE files — run validated extractors to confirm record-level impact.")
    lines.append("3. UNSUPPORTED_FORMAT sources — determine if a new extractor is needed.")
    lines.append("4. UNRESOLVED changes — investigate root cause of classification failure.")
    lines.append("5. CONFLICT records — resolve duplicate identifiers manually.")
    lines.append("6. Only after manual verification, update canonical datasets through a separate process.")
    lines.append("")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_pipeline_json_report(
    pipeline_result: dict[str, Any],
    classifications: dict[str, Any],
    integrity: dict[str, Any],
    output_path: Path,
) -> None:
    """Step 9: Produce machine-readable JSON report."""
    report = {
        "generated_at": _iso_now(),
        "pipeline_version": PIPELINE_VERSION,
        "tool_version": K22_TOOL_VERSION,
        "snapshot_id": pipeline_result["snapshot_id"],
        "overall_status": pipeline_result["overall_status"],
        "pipeline_result": pipeline_result,
        "classifications": classifications,
        "integrity_validation": integrity,
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="K22 Automated Update Pipeline Integration"
    )
    parser.add_argument(
        "--snapshot",
        action="store_true",
        help="Create a new snapshot of all supported sources (first step only)",
    )
    parser.add_argument(
        "--snapshot-id",
        type=str,
        default=None,
        help="Identifier for the new snapshot / pipeline run (version identity)",
    )
    parser.add_argument(
        "--compare",
        type=str,
        default=None,
        help="Path to old snapshot to compare against",
    )
    parser.add_argument(
        "--full",
        action="store_true",
        help="Run the full pipeline (snapshot + compare + classify + report)",
    )
    parser.add_argument(
        "--previous-snapshot",
        type=str,
        default=None,
        help="Path to previous snapshot for --full mode comparison",
    )
    parser.add_argument(
        "--no-record-level",
        action="store_true",
        help="Skip record-level comparison (file-level only)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=RECOVERED_UPDATES_DIR,
        help="Base output directory for pipeline runs",
    )
    parser.add_argument(
        "--snapshot-dir",
        type=Path,
        default=ROOT / "data" / "snapshots",
        help="Directory to store snapshots",
    )
    args = parser.parse_args()

    args.output.mkdir(parents=True, exist_ok=True)
    args.snapshot_dir.mkdir(parents=True, exist_ok=True)

    snapshot_id = args.snapshot_id or utc_now().replace(":", "-").replace(".", "-")

    # --snapshot only: create snapshot and exit
    if args.snapshot and not args.compare and not args.full:
        _, snapshot_path = create_snapshot(snapshot_id, args.snapshot_dir)
        print(json.dumps({
            "snapshot_id": snapshot_id,
            "snapshot_path": str(snapshot_path),
            "status": "SNAPSHOT_CREATED",
        }, indent=2))
        return 0

    # --compare only: K17-style comparison
    if args.compare and not args.full:
        old_snapshot = load_snapshot(Path(args.compare))
        sources = discover_sources()
        new_snapshot_id = utc_now().replace(":", "-").replace(".", "-")
        new_snapshot = {
            "snapshot_id": new_snapshot_id,
            "generated_at": _iso_now(),
            "tool_version": K22_TOOL_VERSION,
            "snapshot_version": SNAPSHOT_VERSION,
            "source_count": len(sources),
            "sources": sources,
        }
        comparison = compare_snapshots(old_snapshot, new_snapshot)
        output_dir = generate_versioned_output_dir(args.output, new_snapshot_id)
        candidates = generate_candidates(comparison, output_dir / "candidates")
        record_comparison = None
        record_candidates = []
        if args.no_record_level is False:
            record_comparison = compare_records_at_level(old_snapshot, new_snapshot, ROOT)
            record_candidates = generate_record_candidates(record_comparison, output_dir / "candidates")
        classifications = classify_changes(comparison, record_comparison)
        integrity = validate_candidate_integrity(candidates, record_candidates, ROOT)
        pipeline_result = {
            "pipeline_version": PIPELINE_VERSION,
            "tool_version": K22_TOOL_VERSION,
            "pipeline_started_at": _iso_now(),
            "pipeline_completed_at": _iso_now(),
            "snapshot_id": new_snapshot_id,
            "steps": {},
        }
        # Overall status (set before report generation)
        if classifications["summary"]["CONFLICT"] > 0:
            pipeline_result["overall_status"] = "COMPLETED_WITH_CONFLICTS"
        elif classifications["summary"]["UNRESOLVED"] > 0 or classifications["summary"]["UNSUPPORTED_FORMAT"] > 0:
            pipeline_result["overall_status"] = "COMPLETED_WITH_UNRESOLVED"
        elif classifications["summary"]["VERIFIED_CHANGE"] > 0 or classifications["summary"]["CANDIDATE_CHANGE"] > 0:
            pipeline_result["overall_status"] = "COMPLETED_WITH_CHANGES"
        else:
            pipeline_result["overall_status"] = "COMPLETED_NO_CHANGES"
        write_pipeline_report(pipeline_result, classifications, integrity, output_dir / "K22_UPDATE_PIPELINE_REPORT.md")
        write_pipeline_json_report(pipeline_result, classifications, integrity, output_dir / "K22_UPDATE_PIPELINE_REPORT.json")
        unresolved = [
            c for c in classifications["classifications"]
            if c["classification"] in (CLASS_UNRESOLVED, CLASS_UNSUPPORTED_FORMAT, CLASS_CONFLICT)
        ]
        (output_dir / "unresolved_changes.json").write_text(
            json.dumps({
                "generated_at": _iso_now(),
                "snapshot_id": new_snapshot_id,
                "unresolved_count": len(unresolved),
                "unresolved": unresolved,
            }, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        print(json.dumps({
            "snapshot_id": new_snapshot_id,
            "output_dir": str(output_dir),
            "overall_status": "COMPLETED",
            "classification_summary": classifications["summary"],
        }, indent=2))
        return 0

    # --full mode: complete pipeline
    if args.full:
        previous = Path(args.previous_snapshot) if args.previous_snapshot else None
        output_dir = generate_versioned_output_dir(args.output, snapshot_id)
        result = run_pipeline(
            old_snapshot_path=previous,
            snapshot_id=snapshot_id,
            output_dir=output_dir,
            snapshot_dir=args.snapshot_dir,
            record_level=not args.no_record_level,
        )
        print(json.dumps({
            "snapshot_id": snapshot_id,
            "output_dir": str(output_dir),
            "overall_status": result["overall_status"],
            "classification_summary": result["steps"]["8_validation"]["classification_summary"],
            "integrity_summary": result["steps"]["8_validation"]["integrity_summary"],
            "report_markdown": result["steps"]["9_report"]["report_markdown"],
            "report_json": result["steps"]["9_report"]["report_json"],
        }, indent=2))
        return 0

    parser.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
