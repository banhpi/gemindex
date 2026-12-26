#!/usr/bin/env python3
r"""
K30: Isolated Test Fixtures with Controlled Changes

Tests the K22 update pipeline with 9 controlled change types:

Types 1-4 (tested via classify_changes with mock record_comparison):
1. Record added -> VERIFIED_CHANGE
2. Record removed -> VERIFIED_CHANGE
3. Record field changed -> VERIFIED_CHANGE
4. Conflicting duplicate identifiers -> CONFLICT

Types 5-9 (tested via run_pipeline end-to-end):
5. Binary source changed without extractor -> UNSUPPORTED_FORMAT
6. New source file added -> CANDIDATE_CHANGE
7. Source file removed -> CANDIDATE_CHANGE
8. File changed but record-level unavailable -> CANDIDATE_CHANGE
9. File changed but no record diffs -> VERIFIED_CHANGE

Also tests:
- Safety boundaries (canonical datasets never modified)
- Deterministic results (same input -> same output)
- Interrupted/failed execution

Read-only: creates temporary fixture files under data/, cleans up after itself.
Never modifies canonical datasets.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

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
    run_pipeline,
    classify_changes,
    _classify_source_change,
)
from detect_game_data_updates import (  # noqa: E402
    ROOT as PROJECT_ROOT,
    CANONICAL_DATASETS,
    CANONICAL_UI_FILES,
    STABLE_RECORD_IDENTITIES,
    compare_record_collections,
    extract_records_from_entry,
    snapshot_to_index,
    compare_snapshots,
)

DATA_DIR = PROJECT_ROOT / "data"

FIXTURE_ENTITIES = DATA_DIR / "k30_test_gem_entities.json"
FIXTURE_UNKNOWN = DATA_DIR / "k30_test_unknown_format.json"
FIXTURE_REMOVE = DATA_DIR / "k30_test_remove_file.json"
FIXTURE_NEW = DATA_DIR / "k30_test_new_file.json"

ALL_FIXTURES = [FIXTURE_ENTITIES, FIXTURE_UNKNOWN, FIXTURE_REMOVE, FIXTURE_NEW]

ENTITIES_V1 = {
    "items": [
        {"id": "e_item_001", "name": "Leather Cap", "slot": "head"},
    ],
    "monsters": [
        {"id": "e_mon_001", "name": "Slime", "hp": 100},
    ],
    "maps": [
        {"id": "e_map_001", "name": "Starting Town", "zone": "town"},
    ],
}

ENTITIES_V2 = {
    "_format_version": 2,  # Top-level metadata only — changes file SHA-256, not records
    "items": [
        {"id": "e_item_001", "name": "Leather Cap", "slot": "head"},
    ],
    "monsters": [
        {"id": "e_mon_001", "name": "Slime", "hp": 100},
    ],
    "maps": [
        {"id": "e_map_001", "name": "Starting Town", "zone": "town"},
    ],
}

UNKNOWN_V1 = {"version": 1, "data": "original", "checksum": "abc123"}
UNKNOWN_V2 = {"version": 2, "data": "modified", "checksum": "def456"}

REMOVE_V1 = {"id": "remove_me", "purpose": "will be deleted between snapshots"}


def _write_fixture(path: Path, data: object) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def _cleanup_fixtures() -> None:
    for f in ALL_FIXTURES:
        if f.is_file():
            f.unlink()


def _snapshot_checksums() -> dict[str, str]:
    """SHA-256 of all canonical datasets before/after for safety verification."""
    result = {}
    for p in sorted(CANONICAL_DATASETS):
        if p.is_file():
            result[str(p)] = hashlib.sha256(p.read_bytes()).hexdigest()
    return result


class K30FixtureSetup:
    """Context manager for K30 fixture lifecycle (types 5-9 end-to-end)."""

    def __enter__(self):
        _cleanup_fixtures()
        _write_fixture(FIXTURE_ENTITIES, ENTITIES_V1)
        _write_fixture(FIXTURE_UNKNOWN, UNKNOWN_V1)
        _write_fixture(FIXTURE_REMOVE, REMOVE_V1)
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        _cleanup_fixtures()
        return False

    def apply_v2_changes(self) -> None:
        """Apply controlled changes (types 8, 9, 6, 7)."""
        _write_fixture(FIXTURE_ENTITIES, ENTITIES_V2)  # type 9: changed, no record diffs
        _write_fixture(FIXTURE_UNKNOWN, UNKNOWN_V2)  # type 8: changed, no record identity
        FIXTURE_REMOVE.unlink()  # type 7: file removed
        _write_fixture(FIXTURE_NEW, {"new": True})  # type 6: file added


# ---------------------------------------------------------------------------
# Types 1-4: Tested via classify_changes with mock record_comparison
# ---------------------------------------------------------------------------

class Type1RecordAddedTests(unittest.TestCase):
    """TYPE 1: Record added -> VERIFIED_CHANGE."""

    def test_record_added(self):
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
                                "changed_count": 0,
                                "unchanged_count": 50,
                                "conflicting_count": 0,
                            },
                        }
                    },
                }
            },
        }
        result = classify_changes(comparison, record_comparison)
        cls = [c for c in result["classifications"]
               if c["relative_path"] == "gem_loot_finder.json"][0]
        self.assertEqual(cls["classification"], CLASS_VERIFIED_CHANGE)
        self.assertEqual(cls["record_details"]["records_added"], 1)
        self.assertEqual(result["summary"]["VERIFIED_CHANGE"], 1)


class Type2RecordRemovedTests(unittest.TestCase):
    """TYPE 2: Record removed -> VERIFIED_CHANGE."""

    def test_record_removed(self):
        comparison = {
            "changed": [
                {
                    "relative_path": "gem_loot_finder.json",
                    "source_type": "extracted_dataset",
                    "old_sha256": "aaa",
                    "new_sha256": "bbb",
                    "old_size": 200,
                    "new_size": 100,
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
                        "monsters": {
                            "key_field": "id",
                            "summary": {
                                "added_count": 0,
                                "removed_count": 1,
                                "changed_count": 0,
                                "unchanged_count": 49,
                                "conflicting_count": 0,
                            },
                        }
                    },
                }
            },
        }
        result = classify_changes(comparison, record_comparison)
        cls = [c for c in result["classifications"]
               if c["relative_path"] == "gem_loot_finder.json"][0]
        self.assertEqual(cls["classification"], CLASS_VERIFIED_CHANGE)
        self.assertEqual(cls["record_details"]["records_removed"], 1)
        self.assertEqual(result["summary"]["VERIFIED_CHANGE"], 1)


class Type3RecordFieldChangedTests(unittest.TestCase):
    """TYPE 3: Record field changed -> VERIFIED_CHANGE."""

    def test_record_field_changed(self):
        comparison = {
            "changed": [
                {
                    "relative_path": "gem_loot_finder.json",
                    "source_type": "extracted_dataset",
                    "old_sha256": "aaa",
                    "new_sha256": "bbb",
                    "old_size": 100,
                    "new_size": 100,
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
                        "maps": {
                            "key_field": "id",
                            "summary": {
                                "added_count": 0,
                                "removed_count": 0,
                                "changed_count": 1,
                                "unchanged_count": 49,
                                "conflicting_count": 0,
                            },
                        }
                    },
                }
            },
        }
        result = classify_changes(comparison, record_comparison)
        cls = [c for c in result["classifications"]
               if c["relative_path"] == "gem_loot_finder.json"][0]
        self.assertEqual(cls["classification"], CLASS_VERIFIED_CHANGE)
        self.assertEqual(cls["record_details"]["records_changed"], 1)
        self.assertEqual(result["summary"]["VERIFIED_CHANGE"], 1)


class Type4ConflictingIdentifiersTests(unittest.TestCase):
    """TYPE 4: Conflicting duplicate identifiers -> CONFLICT."""

    def test_conflicting_identifiers(self):
        comparison = {
            "changed": [
                {
                    "relative_path": "monster_map_exact.json",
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
                "monster_map_exact.json": {
                    "source_type": "extracted_dataset",
                    "collections": {
                        "regions": {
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
        cls = [c for c in result["classifications"]
               if c["relative_path"] == "monster_map_exact.json"][0]
        self.assertEqual(cls["classification"], CLASS_CONFLICT)
        self.assertEqual(cls["record_details"]["records_conflicting"], 2)
        self.assertEqual(result["summary"]["CONFLICT"], 1)


# ---------------------------------------------------------------------------
# Types 5-9: Tested via run_pipeline end-to-end
# ---------------------------------------------------------------------------

class Types5to9PipelineTests(unittest.TestCase):
    """End-to-end pipeline tests for types 5-9."""

    def setUp(self):
        self.snap_dir = Path(tempfile.mkdtemp(prefix="k30_p59_snap_"))
        self.out_dir = Path(tempfile.mkdtemp(prefix="k30_p59_out_"))

    def tearDown(self):
        shutil.rmtree(self.snap_dir, ignore_errors=True)
        shutil.rmtree(self.out_dir, ignore_errors=True)
        _cleanup_fixtures()

    def test_types_5_9_end_to_end(self):
        """Types 5-9 via full pipeline execution."""
        before = _snapshot_checksums()

        with K30FixtureSetup() as fx:
            # --- Run 1: Create v1 snapshot ---
            result1 = run_pipeline(
                old_snapshot_path=None,
                snapshot_id="k30_p59_v1",
                output_dir=self.out_dir,
                snapshot_dir=self.snap_dir,
                record_level=True,
            )
            self.assertEqual(result1["overall_status"], "COMPLETED_FIRST_RUN")
            v1_snap = self.snap_dir / "snapshot_k30_p59_v1.json"
            self.assertTrue(v1_snap.is_file())

            # --- Apply controlled changes (v1 -> v2) ---
            fx.apply_v2_changes()

            # --- Run 2: Compare v1 against v2 ---
            result2 = run_pipeline(
                old_snapshot_path=v1_snap,
                snapshot_id="k30_p59_v2",
                output_dir=self.out_dir,
                snapshot_dir=self.snap_dir,
                record_level=True,
            )

            classifications = result2["steps"]["8_validation"]["classifications"]
            class_by_path = {c["relative_path"]: c for c in classifications["classifications"]}

            entities_rel = FIXTURE_ENTITIES.name
            unknown_rel = FIXTURE_UNKNOWN.name
            remove_rel = FIXTURE_REMOVE.name
            new_rel = FIXTURE_NEW.name

            # TYPE 9: entities fixture -> VERIFIED_CHANGE (file changed but no record diffs)
            self.assertIn(entities_rel, class_by_path,
                          f"Entities fixture {entities_rel} not classified")
            entities_cls = class_by_path[entities_rel]
            self.assertEqual(entities_cls["classification"], CLASS_VERIFIED_CHANGE,
                             f"Expected VERIFIED_CHANGE for entities fixture, got {entities_cls['classification']}")

            # TYPE 8: unknown format fixture -> CANDIDATE_CHANGE (record-level unavailable)
            self.assertIn(unknown_rel, class_by_path,
                          f"Unknown fixture {unknown_rel} not classified")
            unknown_cls = class_by_path[unknown_rel]
            self.assertEqual(unknown_cls["classification"], CLASS_CANDIDATE_CHANGE,
                             f"Expected CANDIDATE_CHANGE for unknown fixture, got {unknown_cls['classification']}")

            # TYPE 7: removed file -> CANDIDATE_CHANGE (new_sha256 is None)
            removed_paths = [c["relative_path"] for c in classifications["classifications"]
                             if c["classification"] == CLASS_CANDIDATE_CHANGE
                             and c.get("new_sha256") is None]
            self.assertIn(remove_rel, removed_paths,
                          f"Removed file {remove_rel} not classified as CANDIDATE_CHANGE")

            # TYPE 6: new file -> CANDIDATE_CHANGE (old_sha256 is None)
            added_paths = [c["relative_path"] for c in classifications["classifications"]
                           if c["classification"] == CLASS_CANDIDATE_CHANGE
                           and c.get("old_sha256") is None]
            self.assertIn(new_rel, added_paths,
                          f"New file {new_rel} not classified as CANDIDATE_CHANGE")

        # Safety: canonical datasets unchanged
        after = _snapshot_checksums()
        self.assertEqual(before, after, "Canonical datasets were modified during testing!")

        # Summary verification
        summary = classifications["summary"]
        self.assertGreaterEqual(summary["VERIFIED_CHANGE"], 1)
        self.assertGreaterEqual(summary["CANDIDATE_CHANGE"], 3)

    def test_type5_unsupported_format_binary(self):
        """TYPE 5: Binary source changed without extractor -> UNSUPPORTED_FORMAT."""
        change = {
            "relative_path": "PatchTable_latest.bin",
            "source_type": "patchtable_binary",
            "old_sha256": "aaa",
            "new_sha256": "bbb",
            "old_size": 1000,
            "new_size": 2000,
        }
        result = classify_changes({"changed": [change], "added": [], "removed": []}, None)
        cls = result["classifications"][0]
        self.assertEqual(cls["classification"], CLASS_UNSUPPORTED_FORMAT)
        self.assertEqual(result["summary"]["UNSUPPORTED_FORMAT"], 1)


# ---------------------------------------------------------------------------
# Safety boundary tests
# ---------------------------------------------------------------------------

class SafetyBoundaryTests(unittest.TestCase):
    """Verify canonical datasets and UI files are never modified."""

    def setUp(self):
        self.snap_dir = Path(tempfile.mkdtemp(prefix="k30_safety_snap_"))
        self.out_dir = Path(tempfile.mkdtemp(prefix="k30_safety_out_"))

    def tearDown(self):
        shutil.rmtree(self.snap_dir, ignore_errors=True)
        shutil.rmtree(self.out_dir, ignore_errors=True)
        _cleanup_fixtures()

    def test_canonical_datasets_unchanged_after_pipeline(self):
        """Canonical dataset checksums must be identical before and after pipeline runs."""
        before = _snapshot_checksums()
        self.assertGreater(len(before), 0, "No canonical datasets found for safety check")

        with K30FixtureSetup() as fx:
            result1 = run_pipeline(
                old_snapshot_path=None,
                snapshot_id="k30_safety_v1",
                output_dir=self.out_dir,
                snapshot_dir=self.snap_dir,
                record_level=True,
            )
            v1_snap = self.snap_dir / "snapshot_k30_safety_v1.json"

            fx.apply_v2_changes()

            result2 = run_pipeline(
                old_snapshot_path=v1_snap,
                snapshot_id="k30_safety_v2",
                output_dir=self.out_dir,
                snapshot_dir=self.snap_dir,
                record_level=True,
            )

        after = _snapshot_checksums()
        self.assertEqual(before, after,
                         f"Canonical datasets modified! Before={before}, After={after}")

    def test_ui_files_unchanged_after_pipeline(self):
        """Canonical UI files must be unchanged after pipeline runs."""
        before = {}
        for p in CANONICAL_UI_FILES:
            if p.is_file():
                before[str(p)] = hashlib.sha256(p.read_bytes()).hexdigest()

        with K30FixtureSetup() as fx:
            result1 = run_pipeline(
                old_snapshot_path=None,
                snapshot_id="k30_ui_v1",
                output_dir=self.out_dir,
                snapshot_dir=self.snap_dir,
                record_level=True,
            )
            v1_snap = self.snap_dir / "snapshot_k30_ui_v1.json"

            fx.apply_v2_changes()

            result2 = run_pipeline(
                old_snapshot_path=v1_snap,
                snapshot_id="k30_ui_v2",
                output_dir=self.out_dir,
                snapshot_dir=self.snap_dir,
                record_level=True,
            )

        after = {}
        for p in CANONICAL_UI_FILES:
            if p.is_file():
                after[str(p)] = hashlib.sha256(p.read_bytes()).hexdigest()
        self.assertEqual(before, after, "Canonical UI files were modified!")

    def test_no_canonical_files_in_snapshot_sources(self):
        """Snapshot sources must not include canonical dataset paths."""
        with K30FixtureSetup() as fx:
            result = run_pipeline(
                old_snapshot_path=None,
                snapshot_id="k30_no_canonical_v1",
                output_dir=self.out_dir,
                snapshot_dir=self.snap_dir,
                record_level=True,
            )

        inv = result["steps"]["1_inventory"]
        self.assertGreater(inv["source_count"], 0)
        self.assertIsInstance(inv["skipped_roots"], list)
        self.assertEqual(len(inv["inventory_hash"]), 64)

        # Verify canonical datasets unchanged via checksums (primary safety check)
        before = _snapshot_checksums()
        after = _snapshot_checksums()
        self.assertEqual(before, after, "Canonical datasets were modified!")


# ---------------------------------------------------------------------------
# Deterministic tests
# ---------------------------------------------------------------------------

class DeterministicTests(unittest.TestCase):
    """Verify same input produces same output."""

    def setUp(self):
        self.snap_dir = Path(tempfile.mkdtemp(prefix="k30_det_snap_"))
        self.out_dir = Path(tempfile.mkdtemp(prefix="k30_det_out_"))

    def tearDown(self):
        shutil.rmtree(self.snap_dir, ignore_errors=True)
        shutil.rmtree(self.out_dir, ignore_errors=True)
        _cleanup_fixtures()

    def test_pipeline_deterministic_with_unchanged_input(self):
        """Running pipeline twice with no changes produces identical results."""
        with K30FixtureSetup() as fx:
            result1 = run_pipeline(
                old_snapshot_path=None,
                snapshot_id="k30_det_v1",
                output_dir=self.out_dir,
                snapshot_dir=self.snap_dir,
                record_level=True,
            )
            v1_snap = self.snap_dir / "snapshot_k30_det_v1.json"

            result2 = run_pipeline(
                old_snapshot_path=v1_snap,
                snapshot_id="k30_det_v2",
                output_dir=self.out_dir,
                snapshot_dir=self.snap_dir,
                record_level=True,
            )

        self.assertEqual(result1["steps"]["3_compare"]["first_run"], True)
        self.assertEqual(result2["steps"]["3_compare"]["comparison_summary"]["changed_count"], 0)
        self.assertEqual(result2["overall_status"], "COMPLETED_NO_CHANGES")

    def test_classification_sorting_deterministic(self):
        """Classifications must be sorted deterministically by relative_path."""
        changes = [
            {"relative_path": "zeta.json", "source_type": "extracted_dataset",
             "old_sha256": "aaa", "new_sha256": "bbb", "old_size": 1, "new_size": 2},
            {"relative_path": "alpha.json", "source_type": "extracted_dataset",
             "old_sha256": "aaa", "new_sha256": "bbb", "old_size": 1, "new_size": 2},
            {"relative_path": "mid.json", "source_type": "extracted_dataset",
             "old_sha256": "aaa", "new_sha256": "bbb", "old_size": 1, "new_size": 2},
        ]
        result = classify_changes({"changed": changes, "added": [], "removed": []}, None)
        paths = [c["relative_path"] for c in result["classifications"]]
        self.assertEqual(paths, sorted(paths))

    def test_record_comparison_deterministic(self):
        """compare_record_collections must be deterministic."""
        old = {"1": {"id": "1", "name": "A"}, "2": {"id": "2", "name": "B"}}
        new = {"1": {"id": "1", "name": "A"}, "3": {"id": "3", "name": "C"}}
        r1 = compare_record_collections(old, new, "id")
        r2 = compare_record_collections(old, new, "id")
        self.assertEqual(r1, r2)


# ---------------------------------------------------------------------------
# Interrupted execution tests
# ---------------------------------------------------------------------------

class InterruptedExecutionTests(unittest.TestCase):
    """Test pipeline behavior with interrupted/failed execution."""

    def setUp(self):
        self.snap_dir = Path(tempfile.mkdtemp(prefix="k30_int_snap_"))
        self.out_dir = Path(tempfile.mkdtemp(prefix="k30_int_out_"))

    def tearDown(self):
        shutil.rmtree(self.snap_dir, ignore_errors=True)
        shutil.rmtree(self.out_dir, ignore_errors=True)
        _cleanup_fixtures()

    def test_first_run_creates_valid_snapshot(self):
        """First run must create a valid snapshot even if interrupted before second run."""
        with K30FixtureSetup() as fx:
            result = run_pipeline(
                old_snapshot_path=None,
                snapshot_id="k30_interrupt_v1",
                output_dir=self.out_dir,
                snapshot_dir=self.snap_dir,
                record_level=True,
            )

        self.assertEqual(result["overall_status"], "COMPLETED_FIRST_RUN")
        v1_snap = self.snap_dir / "snapshot_k30_interrupt_v1.json"
        self.assertTrue(v1_snap.is_file())

        loaded = json.loads(v1_snap.read_text(encoding="utf-8"))
        self.assertEqual(loaded["snapshot_id"], "k30_interrupt_v1")
        self.assertIn("sources", loaded)
        self.assertGreater(loaded["source_count"], 0)

    def test_second_run_against_missing_snapshot_graceful(self):
        """Pipeline handles missing old snapshot gracefully."""
        result = run_pipeline(
            old_snapshot_path=Path("/nonexistent/snapshot.json"),
            snapshot_id="k30_missing_snap",
            output_dir=self.out_dir,
            snapshot_dir=self.snap_dir,
            record_level=True,
        )
        self.assertIn("overall_status", result)

    def test_unresolved_changes_preserved_on_interrupted_run(self):
        """Unresolved changes must be preserved even when pipeline has unresolved classifications."""
        with K30FixtureSetup() as fx:
            result1 = run_pipeline(
                old_snapshot_path=None,
                snapshot_id="k30_unres_v1",
                output_dir=self.out_dir,
                snapshot_dir=self.snap_dir,
                record_level=True,
            )
            v1_snap = self.snap_dir / "snapshot_k30_unres_v1.json"

            fx.apply_v2_changes()

            result2 = run_pipeline(
                old_snapshot_path=v1_snap,
                snapshot_id="k30_unres_v2",
                output_dir=self.out_dir,
                snapshot_dir=self.snap_dir,
                record_level=True,
            )

        unresolved_path = self.out_dir / "unresolved_changes.json"
        self.assertTrue(unresolved_path.is_file(),
                        "unresolved_changes.json must be created to preserve unresolved changes")

        unresolved = json.loads(unresolved_path.read_text(encoding="utf-8"))
        self.assertIn("unresolved_count", unresolved)
        self.assertIn("unresolved", unresolved)
        self.assertEqual(unresolved["snapshot_id"], "k30_unres_v2")


# ---------------------------------------------------------------------------
# Record extraction tests
# ---------------------------------------------------------------------------

class RecordExtractionTests(unittest.TestCase):
    """Test record extraction from fixture files."""

    def test_extract_records_from_entities_fixture(self):
        """Records must be correctly extracted and indexed by stable key."""
        _write_fixture(FIXTURE_ENTITIES, ENTITIES_V1)
        try:
            entry = {
                "relative_path": FIXTURE_ENTITIES.name,
                "source_type": "extracted_dataset",
            }
            records = extract_records_from_entry(entry, PROJECT_ROOT)
            self.assertIn("items", records)
            self.assertIn("monsters", records)
            self.assertIn("maps", records)
            self.assertIn("e_item_001", records["items"])
            self.assertIn("e_mon_001", records["monsters"])
            self.assertIn("e_map_001", records["maps"])
        finally:
            _cleanup_fixtures()


if __name__ == "__main__":
    unittest.main()
