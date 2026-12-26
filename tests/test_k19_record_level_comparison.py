#!/usr/bin/env python3
r"""
Tests for K19 record-level comparison in tools/detect_game_data_updates.py.

Read-only: does not modify any canonical game data or UI files.
All operations use temporary directories under C:\Users\Ian\AppData\Local\Temp\kilo\.
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

# Add tools directory to path
TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
sys.path.insert(0, str(TOOLS_DIR))

from detect_game_data_updates import (
    ROOT,
    SNAPSHOT_VERSION,
    TOOL_VERSION,
    STABLE_RECORD_IDENTITIES,
    compare_record_collections,
    compare_records_at_level,
    extract_records_from_entry,
    write_record_level_report,
    write_record_level_json_report,
    generate_record_candidates,
    _get_records_from_json,
)


def make_source_entry(relative_path: str, sha256: str, size: int, source_type: str = "extracted_dataset") -> dict:
    return {
        "relative_path": relative_path,
        "source_type": source_type,
        "sha256": sha256,
        "size": size,
        "description": "test source",
        "extractor_version": "test v1",
        "snapshot_version": SNAPSHOT_VERSION,
        "tool_version": TOOL_VERSION,
        "snapshotted_at": "2026-12-19T00:00:00+00:00",
        "modified_utc": "2026-12-19T00:00:00+00:00",
        "created_utc": "2026-12-19T00:00:00+00:00",
    }


def make_snapshot(sources: list[dict], snapshot_id: str) -> dict:
    return {
        "snapshot_id": snapshot_id,
        "generated_at": "2026-12-19T00:00:00+00:00",
        "tool_version": TOOL_VERSION,
        "snapshot_version": SNAPSHOT_VERSION,
        "source_count": len(sources),
        "sources": sources,
    }


def write_temp_json(tmpdir: Path, name: str, data: dict) -> Path:
    p = tmpdir / name
    p.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return p


class RecordCollectionComparisonTests(unittest.TestCase):
    """Tests for compare_record_collections with controlled fixtures."""

    def test_unchanged_records(self):
        old = {"1": {"id": "1", "name": "A"}, "2": {"id": "2", "name": "B"}}
        new = {"1": {"id": "1", "name": "A"}, "2": {"id": "2", "name": "B"}}
        result = compare_record_collections(old, new, "id")
        self.assertEqual(result["summary"]["added_count"], 0)
        self.assertEqual(result["summary"]["removed_count"], 0)
        self.assertEqual(result["summary"]["changed_count"], 0)
        self.assertEqual(result["summary"]["unchanged_count"], 2)
        self.assertEqual(result["summary"]["conflicting_count"], 0)

    def test_added_records(self):
        old = {"1": {"id": "1", "name": "A"}}
        new = {"1": {"id": "1", "name": "A"}, "2": {"id": "2", "name": "B"}}
        result = compare_record_collections(old, new, "id")
        self.assertEqual(result["summary"]["added_count"], 1)
        self.assertEqual(result["summary"]["removed_count"], 0)
        self.assertEqual(result["summary"]["changed_count"], 0)
        self.assertEqual(result["added"][0]["id"], "2")

    def test_removed_records(self):
        old = {"1": {"id": "1", "name": "A"}, "2": {"id": "2", "name": "B"}}
        new = {"1": {"id": "1", "name": "A"}}
        result = compare_record_collections(old, new, "id")
        self.assertEqual(result["summary"]["removed_count"], 1)
        self.assertEqual(result["removed"][0]["id"], "2")

    def test_changed_fields(self):
        old = {"1": {"id": "1", "name": "A", "level": 10}}
        new = {"1": {"id": "1", "name": "A", "level": 20}}
        result = compare_record_collections(old, new, "id")
        self.assertEqual(result["summary"]["changed_count"], 1)
        self.assertEqual(result["changed"][0]["key"], "1")
        self.assertEqual(len(result["changed"][0]["changed_fields"]), 1)
        cf = result["changed"][0]["changed_fields"][0]
        self.assertEqual(cf["field"], "level")
        self.assertEqual(cf["old_value"], 10)
        self.assertEqual(cf["new_value"], 20)

    def test_duplicate_identifiers_conflict(self):
        old = {"1": {"id": "1", "name": "A"}}
        new = {"1": [{"id": "1", "name": "A"}, {"id": "1", "name": "A2"}]}
        result = compare_record_collections(old, new, "id")
        self.assertEqual(result["summary"]["conflicting_count"], 1)
        self.assertEqual(result["conflicting"][0]["key"], "1")
        self.assertEqual(result["conflicting"][0]["classification"], "CONFLICTING_IDENTIFIER")

    def test_mixed_changes(self):
        old = {
            "1": {"id": "1", "name": "A", "level": 10},
            "2": {"id": "2", "name": "B", "level": 20},
            "3": {"id": "3", "name": "C", "level": 30},
        }
        new = {
            "1": {"id": "1", "name": "A", "level": 10},
            "2": {"id": "2", "name": "B2", "level": 20},
            "4": {"id": "4", "name": "D", "level": 40},
        }
        result = compare_record_collections(old, new, "id")
        s = result["summary"]
        self.assertEqual(s["added_count"], 1)
        self.assertEqual(s["removed_count"], 1)
        self.assertEqual(s["changed_count"], 1)
        self.assertEqual(s["unchanged_count"], 1)
        self.assertEqual(s["conflicting_count"], 0)

    def test_added_and_removed_fields(self):
        old = {"1": {"id": "1", "name": "A", "old_field": "x"}}
        new = {"1": {"id": "1", "name": "A", "new_field": "y"}}
        result = compare_record_collections(old, new, "id")
        self.assertEqual(result["summary"]["changed_count"], 1)
        cf = result["changed"][0]
        self.assertIn("old_field", cf["removed_fields"])
        self.assertIn("new_field", cf["added_fields"])


class RecordExtractionTests(unittest.TestCase):
    """Tests for _get_records_from_json (record extraction logic)."""

    def test_top_level_list(self):
        data = [{"id": "1", "name": "A"}, {"id": "2", "name": "B"}]
        result = _get_records_from_json(data, "monsters")
        self.assertEqual(len(result), 2)
        self.assertEqual(result[0]["id"], "1")

    def test_dict_with_collection_key_list(self):
        data = {"monsters": [{"id": "1", "name": "A"}]}
        result = _get_records_from_json(data, "monsters")
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["id"], "1")

    def test_dict_with_collection_key_dict_not_list(self):
        # maps in monster_map_complete.json is a dict keyed by world_key, not a list
        data = {"maps": {"WORLD_TEST_01": {"world_key": "WORLD_TEST_01"}}}
        result = _get_records_from_json(data, "maps")
        self.assertEqual(len(result), 0)

    def test_dict_with_records_key(self):
        data = {"records": [{"key": "ABC", "value": "1"}]}
        result = _get_records_from_json(data, "records")
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["key"], "ABC")

    def test_empty_data(self):
        self.assertEqual(_get_records_from_json({}, "monsters"), [])
        self.assertEqual(_get_records_from_json([], "monsters"), [])
        self.assertEqual(_get_records_from_json(None, "monsters"), [])

    def test_record_without_key_skipped_by_extractor(self):
        # extract_records_from_entry skips records without the key field
        data = {"monsters": [{"name_en": "No ID"}, {"id": "10001", "name_en": "Has ID"}]}
        result = _get_records_from_json(data, "monsters")
        self.assertEqual(len(result), 2)  # _get_records_from_json returns all, filter happens in extractor


class StableIdentityTests(unittest.TestCase):
    """Tests for STABLE_RECORD_IDENTITIES definitions."""

    def test_loot_finder_identities(self):
        identities = STABLE_RECORD_IDENTITIES.get("gem_loot_finder.json", {})
        self.assertEqual(identities.get("items"), "id")
        self.assertEqual(identities.get("monsters"), "id")
        self.assertEqual(identities.get("maps"), "id")
        self.assertEqual(identities.get("monster_codex"), "id")

    def test_entities_identities(self):
        identities = STABLE_RECORD_IDENTITIES.get("gem_entities.json", {})
        self.assertEqual(identities.get("items"), "id")
        self.assertEqual(identities.get("monsters"), "id")
        self.assertEqual(identities.get("maps"), "id")

    def test_patchtable_parsed_identity(self):
        identities = STABLE_RECORD_IDENTITIES.get("patchtable_parsed.json", {})
        self.assertEqual(identities.get("records"), "key")

    def test_monster_map_exact_identity(self):
        identities = STABLE_RECORD_IDENTITIES.get("monster_map_exact.json", {})
        self.assertEqual(identities.get("regions"), "id")

    def test_monster_map_complete_identity(self):
        identities = STABLE_RECORD_IDENTITIES.get("monster_map_complete.json", {})
        self.assertEqual(identities.get("maps"), "world_key")
        self.assertEqual(identities.get("monsters"), "id")

    def test_zone_maps_identity(self):
        identities = STABLE_RECORD_IDENTITIES.get("zone_maps.json", {})
        self.assertEqual(identities.get("entries"), "world_key")


class RecordLevelComparisonWithWorkspaceTests(unittest.TestCase):
    """Tests for compare_records_at_level using actual workspace files."""

    def test_unchanged_workspace_dataset(self):
        # Use the real gem_loot_finder.json which exists in data/
        loot_path = ROOT / "data" / "gem_loot_finder.json"
        if not loot_path.exists():
            self.skipTest("gem_loot_finder.json not found in workspace")
        entry = make_source_entry("gem_loot_finder.json", "x", loot_path.stat().st_size, "extracted_dataset")
        old_snapshot = make_snapshot([entry], "old")
        new_snapshot = make_snapshot([entry], "new")
        result = compare_records_at_level(old_snapshot, new_snapshot, ROOT)
        gs = result["grand_summary"]
        self.assertGreaterEqual(gs["sources_compared"], 1)
        self.assertEqual(gs["added_count"], 0)
        self.assertEqual(gs["removed_count"], 0)
        self.assertEqual(gs["changed_count"], 0)
        self.assertGreater(gs["unchanged_count"], 0)

    def test_source_without_stable_identity_skipped(self):
        entry = make_source_entry("nonexistent_file.json", "x", 100, "extracted_dataset")
        old_snapshot = make_snapshot([entry], "old")
        new_snapshot = make_snapshot([entry], "new")
        result = compare_records_at_level(old_snapshot, new_snapshot, ROOT)
        gs = result["grand_summary"]
        self.assertEqual(gs["sources_skipped_no_identity"], 1)
        self.assertEqual(gs["sources_compared"], 0)


class ReportGenerationTests(unittest.TestCase):
    """Tests for record-level report generation."""

    def setUp(self):
        self.tmpdir = Path(tempfile.mkdtemp(prefix="k19_report_"))

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_write_record_level_report_creates_file(self):
        record_comparison = {
            "compared_at": "2026-12-19T00:00:00+00:00",
            "old_snapshot": "old",
            "new_snapshot": "new",
            "source_results": {},
            "grand_summary": {
                "sources_compared": 0,
                "sources_skipped_no_identity": 0,
                "added_count": 0,
                "removed_count": 0,
                "changed_count": 0,
                "unchanged_count": 0,
                "conflicting_count": 0,
            },
        }
        report_path = write_record_level_report(record_comparison, self.tmpdir)
        self.assertTrue(report_path.exists())
        content = report_path.read_text(encoding="utf-8")
        self.assertIn("K19 Record-Level Update Detection Report", content)
        self.assertIn("Safety", content)
        self.assertIn("No canonical datasets were modified", content)

    def test_write_record_level_report_includes_safety(self):
        record_comparison = {
            "compared_at": "2026-12-19T00:00:00+00:00",
            "old_snapshot": "old",
            "new_snapshot": "new",
            "source_results": {},
            "grand_summary": {
                "sources_compared": 0,
                "sources_skipped_no_identity": 0,
                "added_count": 0,
                "removed_count": 0,
                "changed_count": 0,
                "unchanged_count": 0,
                "conflicting_count": 0,
            },
        }
        report_path = write_record_level_report(record_comparison, self.tmpdir)
        content = report_path.read_text(encoding="utf-8")
        self.assertIn("Never automatically modify canonical datasets", content)
        self.assertIn("Never automatically merge monster IDs", content)
        self.assertIn("Never automatically copy loot between monsters", content)
        self.assertIn("Never automatically assign unknown maps", content)
        self.assertIn("Never automatically promote inferred information", content)
        self.assertIn("Never automatically delete previous records", content)

    def test_write_record_level_report_new_monsters_section(self):
        record_comparison = {
            "compared_at": "2026-12-19T00:00:00+00:00",
            "old_snapshot": "old",
            "new_snapshot": "new",
            "source_results": {
                "gem_loot_finder.json": {
                    "source_type": "extracted_dataset",
                    "description": "loot finder",
                    "collections": {
                        "monsters": {
                            "key_field": "id",
                            "summary": {"added_count": 1, "removed_count": 0, "changed_count": 0, "unchanged_count": 0, "conflicting_count": 0},
                            "added": [{"key": "10002", "id": "10002", "name_en": "Wolf"}],
                            "removed": [],
                            "changed": [],
                            "conflicting": [],
                        }
                    },
                }
            },
            "grand_summary": {"sources_compared": 1, "sources_skipped_no_identity": 0, "added_count": 1, "removed_count": 0, "changed_count": 0, "unchanged_count": 0, "conflicting_count": 0},
        }
        report_path = write_record_level_report(record_comparison, self.tmpdir)
        content = report_path.read_text(encoding="utf-8")
        self.assertIn("NEW MONSTERS", content)
        self.assertIn("10002", content)

    def test_write_record_level_report_changed_monsters_section(self):
        record_comparison = {
            "compared_at": "2026-12-19T00:00:00+00:00",
            "old_snapshot": "old",
            "new_snapshot": "new",
            "source_results": {
                "gem_loot_finder.json": {
                    "source_type": "extracted_dataset",
                    "description": "loot finder",
                    "collections": {
                        "monsters": {
                            "key_field": "id",
                            "summary": {"added_count": 0, "removed_count": 0, "changed_count": 1, "unchanged_count": 0, "conflicting_count": 0},
                            "added": [],
                            "removed": [],
                            "changed": [{
                                "key": "10001",
                                "changed_fields": [{"field": "level", "old_value": 5, "new_value": 10}],
                                "added_fields": [],
                                "removed_fields": [],
                            }],
                            "conflicting": [],
                        }
                    },
                }
            },
            "grand_summary": {"sources_compared": 1, "sources_skipped_no_identity": 0, "added_count": 0, "removed_count": 0, "changed_count": 1, "unchanged_count": 0, "conflicting_count": 0},
        }
        report_path = write_record_level_report(record_comparison, self.tmpdir)
        content = report_path.read_text(encoding="utf-8")
        self.assertIn("CHANGED MONSTERS RECORDS", content)
        self.assertIn("10001", content)
        self.assertIn("level", content)

    def test_write_record_level_report_removed_records_safety_notice(self):
        record_comparison = {
            "compared_at": "2026-12-19T00:00:00+00:00",
            "old_snapshot": "old",
            "new_snapshot": "new",
            "source_results": {
                "gem_loot_finder.json": {
                    "source_type": "extracted_dataset",
                    "description": "loot finder",
                    "collections": {
                        "monsters": {
                            "key_field": "id",
                            "summary": {"added_count": 0, "removed_count": 1, "changed_count": 0, "unchanged_count": 0, "conflicting_count": 0},
                            "added": [],
                            "removed": [{"key": "10002", "id": "10002", "name_en": "Wolf"}],
                            "changed": [],
                            "conflicting": [],
                        }
                    },
                }
            },
            "grand_summary": {"sources_compared": 1, "sources_skipped_no_identity": 0, "added_count": 0, "removed_count": 1, "changed_count": 0, "unchanged_count": 0, "conflicting_count": 0},
        }
        report_path = write_record_level_report(record_comparison, self.tmpdir)
        content = report_path.read_text(encoding="utf-8")
        self.assertIn("REMOVED MONSTERS", content)
        self.assertIn("NOT authorization to delete canonical data", content)

    def test_write_record_level_report_conflicting_ids(self):
        record_comparison = {
            "compared_at": "2026-12-19T00:00:00+00:00",
            "old_snapshot": "old",
            "new_snapshot": "new",
            "source_results": {
                "gem_loot_finder.json": {
                    "source_type": "extracted_dataset",
                    "description": "loot finder",
                    "collections": {
                        "monsters": {
                            "key_field": "id",
                            "summary": {"added_count": 0, "removed_count": 0, "changed_count": 0, "unchanged_count": 0, "conflicting_count": 1},
                            "added": [],
                            "removed": [],
                            "changed": [],
                            "conflicting": [{"key": "10001", "old_records": [{"id": "10001"}], "new_records": [{"id": "10001"}, {"id": "10001"}], "classification": "CONFLICTING_IDENTIFIER"}],
                        }
                    },
                }
            },
            "grand_summary": {"sources_compared": 1, "sources_skipped_no_identity": 0, "added_count": 0, "removed_count": 0, "changed_count": 0, "unchanged_count": 0, "conflicting_count": 1},
        }
        report_path = write_record_level_report(record_comparison, self.tmpdir)
        content = report_path.read_text(encoding="utf-8")
        self.assertIn("CONFLICTING IDENTIFIERS", content)
        self.assertIn("manual review required", content.lower())
        self.assertNotIn("auto-merge", content.lower())
        self.assertNotIn("merge canonical", content.lower())

    def test_write_record_level_json_report_creates_file(self):
        record_comparison = {
            "compared_at": "2026-12-19T00:00:00+00:00",
            "old_snapshot": "old",
            "new_snapshot": "new",
            "source_results": {},
            "grand_summary": {
                "sources_compared": 0,
                "sources_skipped_no_identity": 0,
                "added_count": 0,
                "removed_count": 0,
                "changed_count": 0,
                "unchanged_count": 0,
                "conflicting_count": 0,
            },
        }
        report_path = write_record_level_json_report(record_comparison, self.tmpdir)
        self.assertTrue(report_path.exists())
        data = json.loads(report_path.read_text(encoding="utf-8"))
        self.assertEqual(data["tool_version"], TOOL_VERSION)
        self.assertEqual(data["comparison"]["old_snapshot"], "old")

    def test_generate_record_candidates_creates_file(self):
        record_comparison = {
            "compared_at": "2026-12-19T00:00:00+00:00",
            "old_snapshot": "old",
            "new_snapshot": "new",
            "source_results": {
                "gem_loot_finder.json": {
                    "source_type": "extracted_dataset",
                    "description": "test",
                    "collections": {
                        "monsters": {
                            "key_field": "id",
                            "summary": {"added_count": 1, "removed_count": 0, "changed_count": 0, "unchanged_count": 0, "conflicting_count": 0},
                            "added": [{"key": "10002", "id": "10002", "name_en": "Wolf"}],
                            "removed": [],
                            "changed": [],
                            "conflicting": [],
                        }
                    },
                }
            },
            "grand_summary": {"sources_compared": 1, "sources_skipped_no_identity": 0, "added_count": 1, "removed_count": 0, "changed_count": 0, "unchanged_count": 0, "conflicting_count": 0},
        }
        candidates = generate_record_candidates(record_comparison, self.tmpdir)
        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0]["candidate_id"], "k19_cand_0001")
        self.assertEqual(candidates[0]["change_type"], "added")
        self.assertTrue((self.tmpdir / "k19_record_candidates.json").exists())


class SafetyTests(unittest.TestCase):
    """Safety tests: record-level comparison never modifies canonical data."""

    def setUp(self):
        self.tmpdir = Path(tempfile.mkdtemp(prefix="k19_safety_"))

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def test_canonical_datasets_in_identities(self):
        # Stable record identities should only reference canonical datasets for reading.
        self.assertIn("gem_loot_finder.json", STABLE_RECORD_IDENTITIES)
        self.assertIn("gem_entities.json", STABLE_RECORD_IDENTITIES)

    def test_no_auto_merge_in_reports(self):
        # Reports must never suggest auto-merging conflicting IDs.
        record_comparison = {
            "compared_at": "2026-12-19T00:00:00+00:00",
            "old_snapshot": "old",
            "new_snapshot": "new",
            "source_results": {
                "gem_loot_finder.json": {
                    "source_type": "extracted_dataset",
                    "description": "test",
                    "collections": {
                        "monsters": {
                            "key_field": "id",
                            "summary": {"added_count": 0, "removed_count": 0, "changed_count": 0, "unchanged_count": 0, "conflicting_count": 1},
                            "added": [],
                            "removed": [],
                            "changed": [],
                            "conflicting": [{"key": "10001", "old_records": [{"id": "10001"}], "new_records": [{"id": "10001"}, {"id": "10001"}], "classification": "CONFLICTING_IDENTIFIER"}],
                        }
                    },
                }
            },
            "grand_summary": {"sources_compared": 1, "sources_skipped_no_identity": 0, "added_count": 0, "removed_count": 0, "changed_count": 0, "unchanged_count": 0, "conflicting_count": 1},
        }
        report_path = write_record_level_report(record_comparison, self.tmpdir)
        content = report_path.read_text(encoding="utf-8")
        self.assertIn("No automatic merging", content)
        self.assertIn("manual review required", content.lower())
        self.assertNotIn("auto-merge", content.lower())
        self.assertNotIn("merge canonical", content.lower())


if __name__ == "__main__":
    unittest.main()
