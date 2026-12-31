#!/usr/bin/env python3
r"""
Tests for tools/build_evidence_registry.py (Task K23).

Read-only: does not modify any canonical game data or UI files.
All operations use temporary directories under C:\Users\Ian\AppData\Local\Temp\kilo\.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

# Add tools directory to path
TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
sys.path.insert(0, str(TOOLS_DIR))

from build_evidence_registry import (  # noqa: E402
    REGISTRY_VERSION,
    TOOL_VERSION,
    CLASS_VERIFIED,
    CLASS_INFERRED,
    CLASS_CANDIDATE,
    CLASS_UNRESOLVED,
    CLASS_CONFLICT,
    REL_MONSTER_MAP,
    REL_MONSTER_ITEM,
    REL_ITEM_MONSTER,
    REL_MAP_MONSTER,
    _hash_dict,
    _make_evidence_record,
    _record_key,
    _reconcile_canonical_sources,
    build_registry,
    load_registry,
    compare_registries,
    validate_registry_integrity,
    write_registry_report,
)


class EvidenceRecordTests(unittest.TestCase):
    """Tests for evidence record construction."""

    def test_make_evidence_record_structure(self):
        rec = _make_evidence_record(
            entity_type="monster",
            entity_id=250038,
            relationship_type=REL_MONSTER_MAP,
            related_entity_id="WORLD_REBOLDOEUXBATTLE_01",
            source_dataset="gem_loot_finder",
            source_file="data/gem_loot_finder.json",
            source_record_ref="monsters[250038].verified_map_locations",
            extraction_method="direct_field_extraction",
            source_hash="abc123",
            source_verified=True,
            relationship_classification=CLASS_VERIFIED,
            supporting_report="K10_RELATIONSHIP_INTEGRITY.md",
            conflicting_evidence=None,
            verification_limitations=None,
        )
        self.assertEqual(rec["entity_type"], "monster")
        self.assertEqual(rec["entity_id"], "250038")
        self.assertEqual(rec["relationship_type"], REL_MONSTER_MAP)
        self.assertEqual(rec["related_entity_id"], "WORLD_REBOLDOEUXBATTLE_01")
        self.assertEqual(rec["source_dataset"], "gem_loot_finder")
        self.assertEqual(rec["source_file"], "data/gem_loot_finder.json")
        self.assertEqual(rec["source_hash"], "abc123")
        self.assertEqual(rec["source_verified"], True)
        self.assertEqual(rec["relationship_classification"], CLASS_VERIFIED)
        self.assertEqual(rec["supporting_report"], "K10_RELATIONSHIP_INTEGRITY.md")
        self.assertEqual(rec["conflicting_evidence"], [])
        self.assertEqual(rec["registry_version"], REGISTRY_VERSION)
        self.assertIsNotNone(rec["recorded_at"])

    def test_make_evidence_record_null_fields(self):
        rec = _make_evidence_record(
            entity_type="map",
            entity_id=None,
            relationship_type=REL_MAP_MONSTER,
            related_entity_id=None,
            source_dataset="unknown_patch_map_candidates",
            source_file="data/unknown_patch_map_candidates.json",
            source_record_ref="candidates[39]",
            extraction_method="patch_map_candidate_analysis",
            source_hash=None,
            source_verified=None,
            relationship_classification=CLASS_UNRESOLVED,
            supporting_report=None,
            conflicting_evidence=None,
            verification_limitations=None,
        )
        self.assertIsNone(rec["entity_id"])
        self.assertIsNone(rec["related_entity_id"])
        self.assertIsNone(rec["source_hash"])
        self.assertIsNone(rec["source_verified"])
        self.assertIsNone(rec["supporting_report"])
        self.assertEqual(rec["conflicting_evidence"], [])


class HashTests(unittest.TestCase):
    """Tests for hash helper."""

    def test_hash_dict_deterministic(self):
        data = {"b": 2, "a": 1}
        self.assertEqual(_hash_dict(data), _hash_dict(data))

    def test_hash_dict_order_independent(self):
        self.assertEqual(_hash_dict({"b": 2, "a": 1}), _hash_dict({"a": 1, "b": 2}))

    def test_hash_dict_detects_change(self):
        self.assertNotEqual(_hash_dict({"a": 1}), _hash_dict({"a": 2}))


class RecordKeyTests(unittest.TestCase):
    """Tests for record key generation."""

    def test_record_key_includes_source_record_ref(self):
        rec1 = {
            "entity_type": "monster",
            "entity_id": None,
            "relationship_type": "monster->map",
            "related_entity_id": "WORLD_X",
            "source_dataset": "ds",
            "source_file": "f.json",
            "source_record_ref": "ref1",
        }
        rec2 = dict(rec1)
        rec2["source_record_ref"] = "ref2"
        self.assertNotEqual(_record_key(rec1), _record_key(rec2))

    def test_record_key_deterministic(self):
        rec = {
            "entity_type": "monster",
            "entity_id": "1",
            "relationship_type": "monster->map",
            "related_entity_id": "WORLD_X",
            "source_dataset": "ds",
            "source_file": "f.json",
            "source_record_ref": "ref",
        }
        self.assertEqual(_record_key(rec), _record_key(dict(rec)))


class BuildRegistryTests(unittest.TestCase):
    """Tests for full registry build."""

    def test_build_registry_returns_dict_and_path(self):
        with tempfile.TemporaryDirectory() as td:
            output_dir = Path(td)
            registry, path = build_registry(output_dir)
            self.assertTrue(path.is_file())
            self.assertEqual(registry["registry_version"], REGISTRY_VERSION)
            self.assertEqual(registry["tool_version"], TOOL_VERSION)
            self.assertGreater(registry["total_evidence_records"], 0)
            self.assertIn("classification_summary", registry)
            self.assertIn("source_inventory", registry)
            self.assertIn("evidence_records", registry)

    def test_build_registry_writes_json(self):
        with tempfile.TemporaryDirectory() as td:
            output_dir = Path(td)
            _, path = build_registry(output_dir)
            loaded = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(loaded["registry_version"], REGISTRY_VERSION)
            self.assertIsInstance(loaded["evidence_records"], list)

    def test_build_registry_classification_summary(self):
        with tempfile.TemporaryDirectory() as td:
            output_dir = Path(td)
            registry, _ = build_registry(output_dir)
            cs = registry["classification_summary"]
            total = sum(cs.values())
            self.assertEqual(total, registry["total_evidence_records"])
            for cls in (CLASS_VERIFIED, CLASS_INFERRED, CLASS_CANDIDATE, CLASS_UNRESOLVED, CLASS_CONFLICT):
                self.assertIn(cls, cs)

    def test_build_registry_validation_passes(self):
        with tempfile.TemporaryDirectory() as td:
            output_dir = Path(td)
            registry, _ = build_registry(output_dir)
            validation = validate_registry_integrity(registry)
            self.assertTrue(validation["integrity_valid"])
            self.assertEqual(validation["issue_count"], 0)


class LoadRegistryTests(unittest.TestCase):
    """Tests for registry loading."""

    def test_stored_registry_matches_fresh_build(self):
        stored_path = (
            Path(__file__).resolve().parent.parent
            / "data" / "evidence_registry" / "evidence_registry.json"
        )
        stored = load_registry(stored_path)
        with tempfile.TemporaryDirectory() as td:
            fresh, _ = build_registry(Path(td))
        self.assertEqual(stored["total_evidence_records"], fresh["total_evidence_records"])
        self.assertEqual(stored["classification_summary"], fresh["classification_summary"])
        self.assertEqual(
            {_record_key(r): r["relationship_classification"] for r in stored["evidence_records"]},
            {_record_key(r): r["relationship_classification"] for r in fresh["evidence_records"]},
        )

    def test_load_registry_roundtrip(self):
        with tempfile.TemporaryDirectory() as td:
            output_dir = Path(td)
            registry, path = build_registry(output_dir)
            loaded = load_registry(path)
            self.assertEqual(loaded["registry_version"], registry["registry_version"])
            self.assertEqual(len(loaded["evidence_records"]), len(registry["evidence_records"]))


class CompareRegistriesTests(unittest.TestCase):
    """Tests for change tracking between registry versions."""

    def test_compare_identical_registries(self):
        with tempfile.TemporaryDirectory() as td:
            output_dir = Path(td)
            registry1, _ = build_registry(output_dir)
            registry2, _ = build_registry(output_dir)
            comparison = compare_registries(registry1, registry2)
            self.assertEqual(comparison["summary"]["newly_supported_count"], 0)
            self.assertEqual(comparison["summary"]["new_contradictions_count"], 0)
            self.assertEqual(comparison["summary"]["revised_classifications_count"], 0)
            self.assertEqual(comparison["summary"]["superseded_evidence_count"], 0)

    def test_compare_detects_new_records(self):
        old_registry = {
            "registry_version": REGISTRY_VERSION,
            "evidence_records": [],
        }
        new_rec = _make_evidence_record(
            entity_type="monster",
            entity_id=99999,
            relationship_type=REL_MONSTER_MAP,
            related_entity_id="WORLD_TEST",
            source_dataset="test_ds",
            source_file="test.json",
            source_record_ref="test[1]",
            extraction_method="test",
            source_hash=None,
            source_verified=True,
            relationship_classification=CLASS_VERIFIED,
            supporting_report=None,
            conflicting_evidence=None,
            verification_limitations=None,
        )
        new_registry = {
            "registry_version": REGISTRY_VERSION,
            "evidence_records": [new_rec],
        }
        comparison = compare_registries(old_registry, new_registry)
        self.assertEqual(comparison["summary"]["newly_supported_count"], 1)

    def test_compare_detects_revised_classification(self):
        old_rec = _make_evidence_record(
            entity_type="monster",
            entity_id=1,
            relationship_type=REL_MONSTER_MAP,
            related_entity_id="WORLD_X",
            source_dataset="ds",
            source_file="f.json",
            source_record_ref="ref",
            extraction_method="m",
            source_hash=None,
            source_verified=True,
            relationship_classification=CLASS_CANDIDATE,
            supporting_report=None,
            conflicting_evidence=None,
            verification_limitations=None,
        )
        new_rec = _make_evidence_record(
            entity_type="monster",
            entity_id=1,
            relationship_type=REL_MONSTER_MAP,
            related_entity_id="WORLD_X",
            source_dataset="ds",
            source_file="f.json",
            source_record_ref="ref",
            extraction_method="m",
            source_hash=None,
            source_verified=True,
            relationship_classification=CLASS_VERIFIED,
            supporting_report=None,
            conflicting_evidence=None,
            verification_limitations=None,
        )
        old_registry = {"registry_version": REGISTRY_VERSION, "evidence_records": [old_rec]}
        new_registry = {"registry_version": REGISTRY_VERSION, "evidence_records": [new_rec]}
        comparison = compare_registries(old_registry, new_registry)
        self.assertEqual(comparison["summary"]["revised_classifications_count"], 1)
        self.assertEqual(comparison["revised_classifications"][0]["old_classification"], CLASS_CANDIDATE)
        self.assertEqual(comparison["revised_classifications"][0]["new_classification"], CLASS_VERIFIED)

    def test_compare_detects_conflict(self):
        conflict_rec = _make_evidence_record(
            entity_type="monster",
            entity_id=1,
            relationship_type=REL_MONSTER_MAP,
            related_entity_id="WORLD_X",
            source_dataset="ds",
            source_file="f.json",
            source_record_ref="ref",
            extraction_method="m",
            source_hash=None,
            source_verified=False,
            relationship_classification=CLASS_CONFLICT,
            supporting_report=None,
            conflicting_evidence=None,
            verification_limitations=None,
        )
        old_registry = {"registry_version": REGISTRY_VERSION, "evidence_records": []}
        new_registry = {"registry_version": REGISTRY_VERSION, "evidence_records": [conflict_rec]}
        comparison = compare_registries(old_registry, new_registry)
        self.assertEqual(comparison["summary"]["new_contradictions_count"], 1)


class ValidationTests(unittest.TestCase):
    """Tests for registry integrity validation."""

    def test_validate_invalid_classification(self):
        bad_rec = _make_evidence_record(
            entity_type="monster",
            entity_id=1,
            relationship_type=REL_MONSTER_MAP,
            related_entity_id="WORLD_X",
            source_dataset="ds",
            source_file="f.json",
            source_record_ref="ref",
            extraction_method="m",
            source_hash=None,
            source_verified=True,
            relationship_classification="INVALID_CLASS",
            supporting_report=None,
            conflicting_evidence=None,
            verification_limitations=None,
        )
        registry = {"evidence_records": [bad_rec]}
        validation = validate_registry_integrity(registry)
        self.assertFalse(validation["integrity_valid"])
        self.assertEqual(validation["issue_count"], 1)
        self.assertEqual(validation["issues"][0]["type"], "invalid_classification")

    def test_validate_missing_required_fields(self):
        bad_rec = _make_evidence_record(
            entity_type=None,
            entity_id=1,
            relationship_type=REL_MONSTER_MAP,
            related_entity_id="WORLD_X",
            source_dataset="ds",
            source_file="f.json",
            source_record_ref="ref",
            extraction_method="m",
            source_hash=None,
            source_verified=True,
            relationship_classification=CLASS_VERIFIED,
            supporting_report=None,
            conflicting_evidence=None,
            verification_limitations=None,
        )
        registry = {"evidence_records": [bad_rec]}
        validation = validate_registry_integrity(registry)
        self.assertFalse(validation["integrity_valid"])
        self.assertEqual(validation["issue_count"], 2)  # missing entity_type + orphaned

    def test_validate_null_entity_id_is_valid(self):
        null_rec = _make_evidence_record(
            entity_type="map",
            entity_id=None,
            relationship_type=REL_MAP_MONSTER,
            related_entity_id=None,
            source_dataset="ds",
            source_file="f.json",
            source_record_ref="ref",
            extraction_method="m",
            source_hash=None,
            source_verified=None,
            relationship_classification=CLASS_UNRESOLVED,
            supporting_report=None,
            conflicting_evidence=None,
            verification_limitations=None,
        )
        registry = {"evidence_records": [null_rec]}
        validation = validate_registry_integrity(registry)
        self.assertTrue(validation["integrity_valid"])


class WriteReportTests(unittest.TestCase):
    """Tests for report generation."""

    def test_write_registry_report_creates_file(self):
        with tempfile.TemporaryDirectory() as td:
            output_dir = Path(td)
            registry, _ = build_registry(output_dir)
            validation = validate_registry_integrity(registry)
            report_path = output_dir / "test_report.md"
            write_registry_report(registry, validation, None, report_path)
            self.assertTrue(report_path.is_file())
            content = report_path.read_text(encoding="utf-8")
            self.assertIn("K23: Data Provenance and Evidence Registry", content)
            self.assertIn("VERIFIED", content)
            self.assertIn("INFERRED", content)
            self.assertIn("UNRESOLVED", content)
            self.assertIn("CONFLICT", content)


class K28ReconciliationTests(unittest.TestCase):
    """Tests for K28 evidence registry reconciliation."""

    def test_map_39_40_46_upgraded_to_verified(self):
        """MAP_INDEX 39, 40, 46 must be VERIFIED after canonical reconciliation."""
        with tempfile.TemporaryDirectory() as td:
            output_dir = Path(td)
            registry, _ = build_registry(output_dir)
            records = registry["evidence_records"]

            # Find records from unknown_patch_map_candidates for these world_keys
            target_world_keys = {
                "WORLD_TORSCHEDUNGEON4_01",  # MAP_INDEX 39
                "WORLD_TORSCHEBOSS_01",      # MAP_INDEX 40
                "WORLD_LOSTOLDOSBATTLE_01",  # MAP_INDEX 46
            }
            for wk in target_world_keys:
                matching = [
                    r for r in records
                    if r.get("source_dataset") == "unknown_patch_map_candidates"
                    and r.get("entity_id") == wk
                ]
                self.assertTrue(matching, f"No record found for {wk}")
                for rec in matching:
                    self.assertEqual(
                        rec["relationship_classification"],
                        CLASS_VERIFIED,
                        f"{wk} should be VERIFIED after reconciliation, got {rec['relationship_classification']}",
                    )
                    self.assertTrue(rec.get("source_verified"))
                    self.assertIsNotNone(rec.get("verification_limitations"))

    def test_no_records_deleted_during_reconciliation(self):
        """Reconciliation must preserve all historical evidence records."""
        with tempfile.TemporaryDirectory() as td:
            output_dir = Path(td)
            registry, _ = build_registry(output_dir)
            records = registry["evidence_records"]
            self.assertEqual(registry["total_evidence_records"], 19177)
            self.assertEqual(len(records), registry["total_evidence_records"])
            self.assertEqual(
                len({_record_key(r) for r in records}),
                len(records),
                "Reconciliation produced duplicate evidence records",
            )
            self.assertEqual(registry["classification_summary"]["UNRESOLVED"], 0)

    def test_candidate_maps_preserved_as_candidate(self):
        """MAP_INDEX 5001-5005 must remain CANDIDATE (not upgraded to VERIFIED)."""
        with tempfile.TemporaryDirectory() as td:
            output_dir = Path(td)
            registry, _ = build_registry(output_dir)
            records = registry["evidence_records"]

            candidate_world_keys = {
                "WORLD_ALQUELTMOREZADUNGEON3_DEMONIC",  # 5001 and 5004
                "WORLD_ALQUELTMOREZADUNGEON2_DEMONIC",  # 5002
                "WORLD_TETRADUNGEON2_DEMONIC3",         # 5003
                "WORLD_ALQUELTMOREZADUNGEON4_01",       # 5005
            }
            for wk in candidate_world_keys:
                matching = [
                    r for r in records
                    if r.get("source_dataset") == "unknown_patch_map_candidates"
                    and r.get("entity_id") == wk
                ]
                self.assertTrue(matching, f"No record found for {wk}")
                for rec in matching:
                    self.assertEqual(
                        rec["relationship_classification"],
                        CLASS_CANDIDATE,
                        f"{wk} should remain CANDIDATE, got {rec['relationship_classification']}",
                    )

    def test_conflict_evidence_preserved(self):
        """Conflicting evidence (5001/5004 zone conflict) must be preserved."""
        with tempfile.TemporaryDirectory() as td:
            output_dir = Path(td)
            registry, _ = build_registry(output_dir)
            records = registry["evidence_records"]

            # Find all records from unknown_patch_map_candidates with conflict evidence
            conflict_records = [
                r for r in records
                if r.get("source_dataset") == "unknown_patch_map_candidates"
                and r.get("conflicting_evidence")
            ]
            self.assertTrue(conflict_records, "No conflict evidence records found")
            for rec in conflict_records:
                self.assertIsInstance(rec["conflicting_evidence"], list)
                self.assertGreater(len(rec["conflicting_evidence"]), 0)

            # Verify the 5001/5004 zone conflict is preserved across records
            zone_conflict_found = False
            for rec in records:
                if rec.get("source_dataset") != "unknown_patch_map_candidates":
                    continue
                ce = rec.get("conflicting_evidence") or []
                for entry in ce:
                    desc = entry.get("description", "")
                    if "5001" in desc and "5004" in desc:
                        zone_conflict_found = True
            self.assertTrue(zone_conflict_found, "5001/5004 zone conflict not preserved")

    def test_entity_id_uses_world_key_not_map_index(self):
        """Records must use canonical world_key as entity_id, not raw map_index."""
        with tempfile.TemporaryDirectory() as td:
            output_dir = Path(td)
            registry, _ = build_registry(output_dir)
            records = registry["evidence_records"]

            for rec in records:
                if rec.get("source_dataset") == "unknown_patch_map_candidates":
                    eid = rec.get("entity_id")
                    self.assertIsNotNone(eid)
                    # entity_id should be a world_key format, not a bare number
                    self.assertTrue(
                        eid.startswith("WORLD_") or eid.startswith("MAP_"),
                        f"entity_id '{eid}' should be a world_key, not a raw map_index",
                    )

    def test_stable_relationship_identities(self):
        """Record keys must be stable and unique across the registry."""
        with tempfile.TemporaryDirectory() as td:
            output_dir = Path(td)
            registry, _ = build_registry(output_dir)
            records = registry["evidence_records"]

            keys = [_record_key(r) for r in records]
            self.assertEqual(len(keys), len(set(keys)), "Duplicate record keys found")

    def test_reconciliation_with_missing_canonical_file(self):
        """Reconciliation must not crash when monster_map_complete.json is missing."""
        # Build records manually without the canonical file
        rec1 = _make_evidence_record(
            entity_type="map",
            entity_id="WORLD_TEST_01",
            relationship_type=REL_MAP_MONSTER,
            related_entity_id="WORLD_TEST_01",
            source_dataset="unknown_patch_map_candidates",
            source_file="data/unknown_patch_map_candidates.json",
            source_record_ref="candidates[9999]",
            extraction_method="patch_map_candidate_analysis",
            source_hash=None,
            source_verified=False,
            relationship_classification=CLASS_UNRESOLVED,
            supporting_report="UNKNOWN_PATCH_MAP_IDENTITIES.md",
            conflicting_evidence=None,
            verification_limitations="test",
        )
        records = [rec1]
        # Pass a non-existent path
        missing_path = Path("/nonexistent/monster_map_complete.json")
        reconciled = _reconcile_canonical_sources(records, missing_path)
        self.assertEqual(len(reconciled), 1)
        # Without canonical verification, UNRESOLVED stays UNRESOLVED
        self.assertEqual(reconciled[0]["relationship_classification"], CLASS_UNRESOLVED)

    def test_classification_summary_counts(self):
        """Classification summary must match actual record classifications."""
        with tempfile.TemporaryDirectory() as td:
            output_dir = Path(td)
            registry, _ = build_registry(output_dir)
            summary = registry["classification_summary"]
            records = registry["evidence_records"]

            actual = {CLASS_VERIFIED: 0, CLASS_INFERRED: 0, CLASS_CANDIDATE: 0,
                      CLASS_UNRESOLVED: 0, CLASS_CONFLICT: 0}
            for rec in records:
                cls = rec["relationship_classification"]
                actual[cls] = actual.get(cls, 0) + 1

            self.assertEqual(summary[CLASS_VERIFIED], actual[CLASS_VERIFIED])
            self.assertEqual(summary[CLASS_INFERRED], actual[CLASS_INFERRED])
            self.assertEqual(summary[CLASS_CANDIDATE], actual[CLASS_CANDIDATE])
            self.assertEqual(summary[CLASS_UNRESOLVED], actual[CLASS_UNRESOLVED])
            self.assertEqual(summary[CLASS_CONFLICT], actual[CLASS_CONFLICT])


if __name__ == "__main__":
    unittest.main()
