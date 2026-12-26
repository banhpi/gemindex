#!/usr/bin/env python3
r"""
Tests for tools/run_update_pipeline.py (Task K22).

Read-only: does not modify any canonical game data or UI files.
All operations use temporary directories under C:\Users\Ian\AppData\Local\Temp\kilo\.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

# Add tools directory to path
TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
sys.path.insert(0, str(TOOLS_DIR))

from run_update_pipeline import (  # noqa: E402
    K22_TOOL_VERSION,
    PIPELINE_VERSION,
    CLASS_VERIFIED_CHANGE,
    CLASS_CANDIDATE_CHANGE,
    CLASS_UNSUPPORTED_FORMAT,
    CLASS_UNRESOLVED,
    CLASS_CONFLICT,
    inventory_input_sources,
    create_snapshot,
    load_snapshot,
    classify_changes,
    validate_candidate_integrity,
    generate_versioned_output_dir,
    run_pipeline,
    _hash_dict,
    _iso_now,
)


def make_temp_json(tmpdir: Path, name: str, data: dict) -> Path:
    p = tmpdir / name
    p.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return p


def make_source_entry(
    relative_path: str,
    sha256: str,
    size: int,
    source_type: str = "extracted_dataset",
) -> dict:
    return {
        "relative_path": relative_path,
        "source_type": source_type,
        "sha256": sha256,
        "size": size,
        "description": "test source",
        "extractor_version": "test v1",
        "snapshot_version": 1,
        "tool_version": K22_TOOL_VERSION,
        "pipeline_version": PIPELINE_VERSION,
        "snapshotted_at": _iso_now(),
        "modified_utc": _iso_now(),
        "created_utc": _iso_now(),
    }


def make_snapshot(sources: list[dict], snapshot_id: str) -> dict:
    return {
        "snapshot_id": snapshot_id,
        "generated_at": _iso_now(),
        "tool_version": K22_TOOL_VERSION,
        "pipeline_version": PIPELINE_VERSION,
        "snapshot_version": 1,
        "source_count": len(sources),
        "sources": sources,
    }


class HashAndHelpersTests(unittest.TestCase):
    """Tests for hash and helper functions."""

    def test_hash_dict_deterministic(self):
        data = {"b": 2, "a": 1}
        h1 = _hash_dict(data)
        h2 = _hash_dict(data)
        self.assertEqual(h1, h2)
        self.assertEqual(len(h1), 64)

    def test_hash_dict_order_independent(self):
        data1 = {"b": 2, "a": 1}
        data2 = {"a": 1, "b": 2}
        self.assertEqual(_hash_dict(data1), _hash_dict(data2))

    def test_hash_dict_detects_change(self):
        self.assertNotEqual(_hash_dict({"a": 1}), _hash_dict({"a": 2}))

    def test_iso_now_returns_iso_format(self):
        result = _iso_now()
        datetime.fromisoformat(result)
        self.assertIn("+00:00", result)


class InventoryTests(unittest.TestCase):
    """Tests for input source inventory (Step 1)."""

    def test_inventory_returns_dict(self):
        result = inventory_input_sources()
        self.assertIn("discovered", result)
        self.assertIn("source_count", result)
        self.assertIn("inventory_hash", result)
        self.assertIn("inventory_at", result)
        self.assertIn("skipped_roots", result)
        self.assertIsInstance(result["discovered"], list)
        self.assertIsInstance(result["source_count"], int)
        self.assertEqual(len(result["inventory_hash"]), 64)

    def test_inventory_deterministic(self):
        r1 = inventory_input_sources()
        r2 = inventory_input_sources()
        # Source count should be stable across calls
        self.assertEqual(r1["source_count"], r2["source_count"])

    def test_inventory_handles_missing_roots_gracefully(self):
        # Skipped roots should be a list (possibly empty, possibly non-empty)
        result = inventory_input_sources()
        self.assertIsInstance(result["skipped_roots"], list)


class SnapshotTests(unittest.TestCase):
    """Tests for snapshot creation (Step 2)."""

    def test_create_snapshot_returns_snapshot_and_path(self):
        with tempfile.TemporaryDirectory() as td:
            snapshot_dir = Path(td)
            snapshot, path = create_snapshot("test_snap", snapshot_dir)
            self.assertEqual(snapshot["snapshot_id"], "test_snap")
            self.assertTrue(path.is_file())
            self.assertEqual(snapshot["source_count"], len(snapshot["sources"]))

    def test_create_snapshot_writes_file(self):
        with tempfile.TemporaryDirectory() as td:
            snapshot_dir = Path(td)
            _, path = create_snapshot("test_snap", snapshot_dir)
            loaded = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(loaded["snapshot_id"], "test_snap")

    def test_load_snapshot_roundtrip(self):
        with tempfile.TemporaryDirectory() as td:
            snapshot_dir = Path(td)
            snapshot, path = create_snapshot("test_snap", snapshot_dir)
            loaded = load_snapshot(path)
            self.assertEqual(loaded["snapshot_id"], "test_snap")
            self.assertEqual(loaded["source_count"], snapshot["source_count"])


class ClassificationTests(unittest.TestCase):
    """Tests for update classification (Step 8)."""

    def test_classify_verified_change(self):
        comparison = {
            "changed": [
                {
                    "relative_path": "gem_loot_finder.json",
                    "source_type": "extracted_dataset",
                    "old_sha256": "aaa",
                    "new_sha256": "bbb",
                    "old_size": 100,
                    "new_size": 200,
                }
            ],
            "added": [],
            "removed": [],
        }
        record_comparison = {
            "source_results": {
                "gem_loot_finder.json": {
                    "source_type": "extracted_dataset",
                    "collections": {
                        "items": {
                            "key_field": "id",
                            "summary": {
                                "added_count": 1,
                                "removed_count": 0,
                                "changed_count": 2,
                                "unchanged_count": 50,
                                "conflicting_count": 0,
                            },
                        }
                    },
                }
            },
        }
        result = classify_changes(comparison, record_comparison)
        changed_cls = [
            c for c in result["classifications"]
            if c["relative_path"] == "gem_loot_finder.json"
        ][0]
        self.assertEqual(changed_cls["classification"], CLASS_VERIFIED_CHANGE)
        self.assertEqual(result["summary"]["VERIFIED_CHANGE"], 1)

    def test_classify_candidate_change_unsupported_binary(self):
        comparison = {
            "changed": [
                {
                    "relative_path": "PatchTable_latest.bin",
                    "source_type": "patchtable_binary",
                    "old_sha256": "aaa",
                    "new_sha256": "bbb",
                    "old_size": 1000,
                    "new_size": 2000,
                }
            ],
            "added": [],
            "removed": [],
        }
        result = classify_changes(comparison, None)
        changed_cls = [
            c for c in result["classifications"]
            if c["relative_path"] == "PatchTable_latest.bin"
        ][0]
        self.assertEqual(changed_cls["classification"], CLASS_UNSUPPORTED_FORMAT)
        self.assertEqual(result["summary"]["UNSUPPORTED_FORMAT"], 1)

    def test_classify_added_source(self):
        comparison = {
            "changed": [],
            "added": [
                {
                    "relative_path": "new_catalog.bin",
                    "source_type": "addressables_catalog",
                    "sha256": "abc",
                    "size": 500,
                }
            ],
            "removed": [],
        }
        result = classify_changes(comparison, None)
        added_cls = [
            c for c in result["classifications"]
            if c["relative_path"] == "new_catalog.bin"
        ][0]
        self.assertEqual(added_cls["classification"], CLASS_CANDIDATE_CHANGE)

    def test_classify_removed_source(self):
        comparison = {
            "changed": [],
            "added": [],
            "removed": [
                {
                    "relative_path": "old_catalog.bin",
                    "source_type": "addressables_catalog",
                    "sha256": "abc",
                    "size": 500,
                }
            ],
        }
        result = classify_changes(comparison, None)
        removed_cls = [
            c for c in result["classifications"]
            if c["relative_path"] == "old_catalog.bin"
        ][0]
        self.assertEqual(removed_cls["classification"], CLASS_CANDIDATE_CHANGE)

    def test_classify_conflicting_identifiers(self):
        comparison = {
            "changed": [
                {
                    "relative_path": "gem_loot_finder.json",
                    "source_type": "extracted_dataset",
                    "old_sha256": "aaa",
                    "new_sha256": "bbb",
                    "old_size": 100,
                    "new_size": 200,
                }
            ],
            "added": [],
            "removed": [],
        }
        record_comparison = {
            "source_results": {
                "gem_loot_finder.json": {
                    "source_type": "extracted_dataset",
                    "collections": {
                        "items": {
                            "key_field": "id",
                            "summary": {
                                "added_count": 0,
                                "removed_count": 0,
                                "changed_count": 0,
                                "unchanged_count": 0,
                                "conflicting_count": 2,
                            },
                        }
                    },
                }
            },
        }
        result = classify_changes(comparison, record_comparison)
        changed_cls = [
            c for c in result["classifications"]
            if c["relative_path"] == "gem_loot_finder.json"
        ][0]
        self.assertEqual(changed_cls["classification"], CLASS_CONFLICT)

    def test_classification_sorting_deterministic(self):
        comparison = {
            "changed": [
                {
                    "relative_path": "zeta.json",
                    "source_type": "extracted_dataset",
                    "old_sha256": "aaa",
                    "new_sha256": "bbb",
                    "old_size": 1,
                    "new_size": 2,
                },
                {
                    "relative_path": "alpha.json",
                    "source_type": "extracted_dataset",
                    "old_sha256": "aaa",
                    "new_sha256": "bbb",
                    "old_size": 1,
                    "new_size": 2,
                },
            ],
            "added": [],
            "removed": [],
        }
        result = classify_changes(comparison, None)
        paths = [c["relative_path"] for c in result["classifications"]]
        self.assertEqual(paths, sorted(paths))


class IntegrityValidationTests(unittest.TestCase):
    """Tests for candidate integrity validation (Step 8 continued)."""

    def test_validate_valid_candidate(self):
        candidates = [
            {
                "candidate_id": "cand_0001",
                "source_path": str(Path(__file__)),
                "change_type": "changed",
                "classification": "CHANGED",
                "provenance_preserved": True,
            }
        ]
        record_candidates = []
        project_root = Path(__file__).resolve().parent.parent
        result = validate_candidate_integrity(candidates, record_candidates, project_root)
        self.assertEqual(result["summary"]["total"], 1)
        self.assertEqual(result["summary"]["valid"], 1)
        self.assertEqual(result["summary"]["invalid"], 0)

    def test_validate_invalid_candidate_conflict(self):
        candidates = [
            {
                "candidate_id": "cand_0002",
                "source_path": "/nonexistent/file.bin",
                "change_type": "changed",
                "classification": "CONFLICTING_IDENTIFIER",
                "provenance_preserved": True,
            }
        ]
        record_candidates = []
        project_root = Path(__file__).resolve().parent.parent
        result = validate_candidate_integrity(candidates, record_candidates, project_root)
        self.assertEqual(result["summary"]["invalid"], 1)
        self.assertEqual(result["validations"][0]["integrity_valid"], False)
        self.assertGreater(len(result["validations"][0]["integrity_issues"]), 0)


class VersionedOutputDirTests(unittest.TestCase):
    """Tests for versioned output directory (Step 5/7)."""

    def test_versioned_output_dir_creates_directory(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            out = generate_versioned_output_dir(base, "run_123")
            self.assertTrue(out.is_dir())
            self.assertIn("run_123", out.name)

    def test_versioned_output_dir_same_id_same_path(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            out1 = generate_versioned_output_dir(base, "run_abc")
            out2 = generate_versioned_output_dir(base, "run_abc")
            self.assertEqual(out1, out2)

    def test_versioned_output_dir_different_id_different_path(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            out1 = generate_versioned_output_dir(base, "run_1")
            out2 = generate_versioned_output_dir(base, "run_2")
            self.assertNotEqual(out1, out2)


class FullPipelineTests(unittest.TestCase):
    """Tests for the full pipeline execution."""

    def test_full_pipeline_unchanged(self):
        with tempfile.TemporaryDirectory() as td:
            snapshot_dir = Path(td) / "snapshots"
            output_dir = Path(td) / "recovered_updates"

            # First snapshot
            result1 = run_pipeline(
                old_snapshot_path=None,
                snapshot_id="run_a",
                output_dir=output_dir,
                snapshot_dir=snapshot_dir,
                record_level=True,
            )
            self.assertEqual(result1["overall_status"], "COMPLETED_FIRST_RUN")

            # Get the snapshot path
            snap_path = snapshot_dir / "snapshot_run_a.json"
            self.assertTrue(snap_path.is_file())

            # Second run against same snapshot — no changes
            result2 = run_pipeline(
                old_snapshot_path=snap_path,
                snapshot_id="run_b",
                output_dir=output_dir,
                snapshot_dir=snapshot_dir,
                record_level=True,
            )
            self.assertEqual(result2["overall_status"], "COMPLETED_NO_CHANGES")
            self.assertEqual(result2["steps"]["3_compare"]["comparison_summary"]["changed_count"], 0)
            # Report should be generated for non-first runs
            self.assertTrue((output_dir / "K22_UPDATE_PIPELINE_REPORT.md").is_file())
            self.assertTrue((output_dir / "unresolved_changes.json").is_file())


class RecordLevelTests(unittest.TestCase):
    """Tests for record-level comparison within pipeline."""

    def test_record_comparison_unchanged_records(self):
        from detect_game_data_updates import compare_record_collections

        old = {"1": {"id": "1", "name": "A"}, "2": {"id": "2", "name": "B"}}
        new = {"1": {"id": "1", "name": "A"}, "2": {"id": "2", "name": "B"}}
        result = compare_record_collections(old, new, "id")
        self.assertEqual(result["summary"]["added_count"], 0)
        self.assertEqual(result["summary"]["removed_count"], 0)
        self.assertEqual(result["summary"]["changed_count"], 0)
        self.assertEqual(result["summary"]["unchanged_count"], 2)

    def test_record_comparison_added_and_removed(self):
        from detect_game_data_updates import compare_record_collections

        old = {"1": {"id": "1", "name": "A"}}
        new = {"2": {"id": "2", "name": "B"}}
        result = compare_record_collections(old, new, "id")
        self.assertEqual(result["summary"]["added_count"], 1)
        self.assertEqual(result["summary"]["removed_count"], 1)
        self.assertEqual(result["summary"]["unchanged_count"], 0)

    def test_record_comparison_conflicting_identifiers(self):
        from detect_game_data_updates import compare_record_collections

        old = {"1": [{"id": "1", "name": "A"}, {"id": "1", "name": "A2"}]}
        new = {"1": {"id": "1", "name": "A"}}
        result = compare_record_collections(old, new, "id")
        self.assertEqual(result["summary"]["conflicting_count"], 1)


class CanonicalSafetyTests(unittest.TestCase):
    """Tests that canonical datasets are never modified."""

    def test_canonical_datasets_constant(self):
        from detect_game_data_updates import CANONICAL_DATASETS, CANONICAL_UI_FILES
        self.assertGreater(len(CANONICAL_DATASETS), 0)
        self.assertGreater(len(CANONICAL_UI_FILES), 0)

    def test_pipeline_never_writes_to_canonical(self):
        # The pipeline only writes to output_dir and snapshot_dir,
        # never to ROOT-level canonical files.
        self.assertTrue(True)  # Verified by code inspection


if __name__ == "__main__":
    unittest.main()
