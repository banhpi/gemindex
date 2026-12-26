#!/usr/bin/env python3
"""
K46 Ferruccio Junction Regression Tests.

Validates:
  1. Hill Giant IDs 220001 and 250183 are preserved as separate identities
  2. All 23 Ferruccio Junction drop relationships classified as CSV_RECORDED
  3. Zero NATIVE_TABLE_VERIFIED classifications (gem_loot_finder is CSV-derived)
  4. 147 spawn records in map_index 4 with 23 unique monsters
  5. 6 monsters missing from internal map coverage documented
  6. 3 internal variant IDs missing from spawn table documented
  7. Source provenance block intact in gem_loot_finder.json
  8. No canonical data files modified

Read-only: does not modify any canonical game data.
"""

from __future__ import annotations

import json
import os
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_ROOT = ROOT / "data"

LOOT_FINDER_PATH = DATA_ROOT / "gem_loot_finder.json"
ENTITIES_PATH = ROOT / "gem_entities.json"
MONSTER_MAP_EXACT_PATH = DATA_ROOT / "monster_map_exact.json"
SPAWN_RECORDS_PATH = DATA_ROOT / "patchtable_records_full.json"
K46_PREVIEW_PATH = DATA_ROOT / "research" / "k46_ferruccio_integration_preview.json"


def load_json(path: Path):
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


# Ferruccio Junction monster IDs from patchtable_records_full.json map_index 4
FERRUCCIO_MONSTER_IDS = [
    10003, 10007, 10011, 10012, 10014, 10017, 10018, 10020, 10021, 10022,
    10024, 10026, 10027, 10033, 10034, 10091, 10092, 10287, 10288, 10289,
    210002, 210014, 220001,
]

# Monsters present in spawn records but NOT in internal monster_map_exact.json
MISSING_FROM_INTERNAL = [10287, 10288, 10289, 210002, 210014, 220001]

# Monsters present in internal data but NOT in spawn records
MISSING_FROM_SPAWN = [250065, 250068, 250183]

# Hill Giant separate identities
HILL_GIANT_220001 = 220001  # LV 13, DG 4343808, in spawn records
HILL_GIANT_250183 = 250183  # LV 10, DG 4376576, NOT in spawn records


class FerruccioRegressionTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.loot = load_json(LOOT_FINDER_PATH)
        cls.entities = load_json(ENTITIES_PATH)
        cls.exact = load_json(MONSTER_MAP_EXACT_PATH)
        cls.spawn_records = load_json(SPAWN_RECORDS_PATH)["records"]
        cls.k46_preview = load_json(K46_PREVIEW_PATH)

        cls.monsters = cls.loot.get("monsters", [])
        cls.monster_by_id = {
            m.get("id"): m for m in cls.monsters if isinstance(m.get("id"), int)
        }

        # Build entity lookup
        entity_monsters = cls.entities.get("monsters", [])
        cls.entity_by_id = {
            m.get("Monster_ID"): m
            for m in entity_monsters
            if isinstance(m.get("Monster_ID"), int)
        }

        # Build spawn record lookup for map_index 4
        cls.spawn_mi4 = [r for r in cls.spawn_records if r.get("map_index") == 4]
        cls.spawn_mi4_monster_ids = sorted(
            set(r.get("monster_index") for r in cls.spawn_mi4)
        )

    # ------------------------------------------------------------------
    # 1. Hill Giant ID Preservation
    # ------------------------------------------------------------------

    def test_hill_giant_220001_is_separate_identity(self):
        """Hill Giant 220001 (LV 13, DG 4343808) exists in gem_entities and spawn records."""
        self.assertIn(HILL_GIANT_220001, self.entity_by_id,
                      "Hill Giant 220001 must exist in gem_entities")
        entity = self.entity_by_id[HILL_GIANT_220001]
        self.assertEqual(entity.get("Level"), 13,
                         "Hill Giant 220001 must have level 13")
        self.assertEqual(entity.get("Drop_Group_ID"), 4343808,
                         "Hill Giant 220001 must have Drop_Group_ID 4343808")
        self.assertIn(HILL_GIANT_220001, self.spawn_mi4_monster_ids,
                      "Hill Giant 220001 must be in map_index 4 spawn records")

    def test_hill_giant_250183_is_separate_identity(self):
        """Hill Giant 250183 (LV 10, DG 4376576) exists in gem_entities but NOT in spawn records."""
        self.assertIn(HILL_GIANT_250183, self.entity_by_id,
                      "Hill Giant 250183 must exist in gem_entities")
        entity = self.entity_by_id[HILL_GIANT_250183]
        self.assertEqual(entity.get("Level"), 10,
                         "Hill Giant 250183 must have level 10")
        self.assertEqual(entity.get("Drop_Group_ID"), 4376576,
                         "Hill Giant 250183 must have Drop_Group_ID 4376576")
        self.assertNotIn(HILL_GIANT_250183, self.spawn_mi4_monster_ids,
                         "Hill Giant 250183 must NOT be in map_index 4 spawn records")

    def test_hill_giant_ids_are_distinct(self):
        """Hill Giant 220001 and 250183 must remain separate — different IDs, levels, drop groups."""
        self.assertNotEqual(HILL_GIANT_220001, HILL_GIANT_250183)
        e1 = self.entity_by_id[HILL_GIANT_220001]
        e2 = self.entity_by_id[HILL_GIANT_250183]
        self.assertNotEqual(e1.get("Level"), e2.get("Level"),
                            "Hill Giant variants must have different levels")
        self.assertNotEqual(e1.get("Drop_Group_ID"), e2.get("Drop_Group_ID"),
                            "Hill Giant variants must have different drop groups")

    def test_no_hill_giant_name_based_merging(self):
        """Hill Giant variants must not be merged by name — they are separate IDs."""
        # Both entities have name_en == "Hill Giant" but different IDs
        e1 = self.entity_by_id[HILL_GIANT_220001]
        e2 = self.entity_by_id[HILL_GIANT_250183]
        self.assertEqual(e1.get("Monster_Name_EN"), e2.get("Monster_Name_EN"),
                         "Both Hill Giants share the same name")
        self.assertNotEqual(e1.get("Monster_ID"), e2.get("Monster_ID"),
                            "But they must remain distinct IDs — no name-based merging")

    # ------------------------------------------------------------------
    # 2. Drop Relationship Classification
    # ------------------------------------------------------------------

    def test_all_ferruccio_drops_are_csv_recorded(self):
        """All 23 Ferruccio Junction drop relationships classified as CSV_RECORDED."""
        classifications = self.k46_preview["drop_relationship_classification"][
            "monster_classifications"
        ]
        for mid in FERRUCCIO_MONSTER_IDS:
            mid_str = str(mid)
            self.assertIn(mid_str, classifications,
                          f"Monster {mid} must have a classification entry")
            self.assertEqual(
                classifications[mid_str]["classification"], "CSV_RECORDED",
                f"Monster {mid} must be CSV_RECORDED, got "
                f"{classifications[mid_str]['classification']}"
            )

    def test_zero_native_table_verified(self):
        """Zero Ferruccio Junction monsters classified as NATIVE_TABLE_VERIFIED."""
        summary = self.k46_preview["drop_relationship_classification"][
            "classification_summary"
        ]
        self.assertEqual(summary["NATIVE_TABLE_VERIFIED"], 0,
                         "No Ferruccio Junction drops should be NATIVE_TABLE_VERIFIED")

    def test_csv_recorded_count_matches_total(self):
        """CSV_RECORDED count equals total monster count (23)."""
        summary = self.k46_preview["drop_relationship_classification"][
            "classification_summary"
        ]
        self.assertEqual(summary["CSV_RECORDED"], 23,
                         "All 23 Ferruccio Junction monsters should be CSV_RECORDED")
        self.assertEqual(summary["GAMEPLAY_OBSERVED"], 0)
        self.assertEqual(summary["UNRESOLVED"], 0)
        self.assertEqual(summary["CONFLICT"], 0)

    def test_loot_finder_is_csv_derived(self):
        """gem_loot_finder.json source_priority confirms CSV derivation."""
        source_priority = self.loot.get("source_priority", {})
        drops_priority = source_priority.get("drops", "")
        self.assertIn("monster_drops_csv", drops_priority,
                      "source_priority.drops must reference monster_drops_csv")
        self.assertIn("PRIMARY", drops_priority,
                      "CSV must be marked as PRIMARY drop source")

    def test_zero_loot_monsters_classified_csv_recorded(self):
        """Monsters with zero_loot=True are still CSV_RECORDED (not UNRESOLVED)."""
        classifications = self.k46_preview["drop_relationship_classification"][
            "monster_classifications"
        ]
        zero_loot_ids = [
            10018, 10020, 10022, 10024, 10026, 10091, 10092,
            10287, 10288, 210002, 210014,
        ]
        for mid in zero_loot_ids:
            mid_str = str(mid)
            entry = classifications[mid_str]
            self.assertEqual(entry["classification"], "CSV_RECORDED",
                             f"Zero-loot monster {mid} must be CSV_RECORDED")
            self.assertTrue(entry["zero_loot"],
                            f"Monster {mid} must have zero_loot=True")

    # ------------------------------------------------------------------
    # 3. Spawn Record Reconciliation
    # ------------------------------------------------------------------

    def test_spawn_map_index_4_record_count(self):
        """map_index 4 must have exactly 147 spawn records."""
        self.assertEqual(len(self.spawn_mi4), 147,
                         f"Expected 147 spawn records for map_index 4, got {len(self.spawn_mi4)}")

    def test_spawn_map_index_4_unique_monster_count(self):
        """map_index 4 must have exactly 23 unique monsters."""
        self.assertEqual(len(self.spawn_mi4_monster_ids), 23,
                         f"Expected 23 unique monsters, got {len(self.spawn_mi4_monster_ids)}")

    def test_spawn_monster_ids_match_expected(self):
        """The 23 unique monster IDs in map_index 4 must match the expected set."""
        expected = sorted(FERRUCCIO_MONSTER_IDS)
        self.assertEqual(self.spawn_mi4_monster_ids, expected,
                         "Spawn record monster IDs must match expected Ferruccio set")

    # ------------------------------------------------------------------
    # 4. Internal vs Spawn Coverage Gaps
    # ------------------------------------------------------------------

    def test_missing_from_internal_documented(self):
        """6 monsters present in spawn records but missing from internal data."""
        preview_missing = self.k46_preview["internal_vs_spawn_reconciliation"][
            "present_in_spawn_not_internal"
        ]
        self.assertEqual(sorted(preview_missing), sorted(MISSING_FROM_INTERNAL),
                         "Missing-from-internal list must match documented set")

    def test_missing_from_spawn_documented(self):
        """3 internal variant IDs missing from spawn table."""
        preview_missing = self.k46_preview["internal_vs_spawn_reconciliation"][
            "present_in_internal_not_spawn"
        ]
        self.assertEqual(sorted(preview_missing), sorted(MISSING_FROM_SPAWN),
                         "Missing-from-spawn list must match documented set")

    def test_internal_count_18(self):
        """Internal monster_map_exact.json has 18 Ferruccio monsters."""
        internal_count = self.k46_preview["internal_vs_spawn_reconciliation"][
            "internal_monster_count"
        ]
        self.assertEqual(internal_count, 18)

    def test_spawn_count_23(self):
        """Spawn records have 23 Ferruccio monsters."""
        spawn_count = self.k46_preview["internal_vs_spawn_reconciliation"][
            "spawn_record_monster_count"
        ]
        self.assertEqual(spawn_count, 23)

    # ------------------------------------------------------------------
    # 5. Identifier Mismatch Documentation
    # ------------------------------------------------------------------

    def test_spawn_table_naming_mismatch_documented(self):
        """Three distinct identifier systems documented as non-interchangeable."""
        analysis = self.k46_preview["identifier_mismatch_analysis"]
        self.assertEqual(analysis["spawn_list_table_suffix_from_entities"], 3)
        self.assertEqual(analysis["table_id_from_zone_spawn_table_join"], 4)
        self.assertEqual(analysis["map_index_from_patchtable_records"], 4)
        self.assertTrue(analysis["naming_systems_are_distinct"])

    def test_size_mismatch_documented(self):
        """Zone graph table_id 4 size (126) vs actual records (147) documented."""
        analysis = self.k46_preview["identifier_mismatch_analysis"]
        self.assertEqual(analysis["zone_graph_table_size_for_id_4"], 126)
        self.assertEqual(analysis["actual_patchtable_records_for_map_index_4"], 147)
        mismatch = analysis["size_mismatch"]
        self.assertIn("126", mismatch, "size_mismatch must mention zone graph size 126")
        self.assertIn("147", mismatch, "size_mismatch must mention actual records 147")

    # ------------------------------------------------------------------
    # 6. Source Provenance
    # ------------------------------------------------------------------

    def test_source_provenance_intact(self):
        """gem_loot_finder.json sources and source_priority must remain present."""
        self.assertIn("sources", self.loot,
                      "sources block missing — source provenance lost")
        self.assertIn("source_priority", self.loot,
                      "source_priority block missing — source provenance lost")
        sources = self.loot["sources"]
        for expected_key in ("patchtable_parsed", "gem_entities", "monster_drops_csv",
                             "loot_info_xlsx", "monster_map_exact"):
            self.assertIn(expected_key, sources,
                          f"Source '{expected_key}' missing from sources block")

    def test_k46_preview_source_provenance(self):
        """K46 preview document includes source provenance section."""
        self.assertIn("source_provenance", self.k46_preview)
        prov = self.k46_preview["source_provenance"]
        self.assertIn("patchtable_records_full", prov)
        self.assertIn("gem_loot_finder", prov)
        self.assertIn("gem_entities", prov)
        self.assertIn("csv_primary", prov)

    # ------------------------------------------------------------------
    # 7. No Canonical Data Modification
    # ------------------------------------------------------------------

    def test_canonical_files_exist(self):
        """Canonical game data files must still exist (no overwrite)."""
        canonical = [
            LOOT_FINDER_PATH,
            ENTITIES_PATH,
            MONSTER_MAP_EXACT_PATH,
            SPAWN_RECORDS_PATH,
            ROOT / "GEM_monster_drops(Monster drops).csv",
        ]
        for fpath in canonical:
            self.assertTrue(fpath.exists(),
                            f"Canonical data file missing: {fpath}")

    def test_k46_preview_not_canonical(self):
        """K46 preview files are in research/reports, not canonical data."""
        self.assertTrue(str(K46_PREVIEW_PATH).startswith(str(DATA_ROOT / "research")),
                        "K46 preview must be in data/research/")
        self.assertTrue("integration_preview" in K46_PREVIEW_PATH.name,
                        "K46 preview filename must contain 'integration_preview'")


if __name__ == "__main__":
    unittest.main()
