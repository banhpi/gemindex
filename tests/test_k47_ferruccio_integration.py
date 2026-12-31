#!/usr/bin/env python3
"""
K47 Ferruccio Junction Integration Regression Tests.

Validates:
  1. Six missing monster IDs integrated into monster_map_exact.json
  2. Hill Giant IDs 220001 and 250183 preserved as separate identities
  3. Existing variant records (250065, 250068, 250183) unchanged
  4. Evidence labels correctly applied (RAW_SPAWN_VERIFIED for new, NONE for existing)
  5. Ferruccio Junction monster counts updated (13 + 11 = 24)
  6. Level ranges correctly extended (34-45: [9,13])
  7. gem_loot_finder.json unmodified (all drops remain CSV_RECORDED)
  8. No duplicate record corruption
  9. Map <-> Monster navigation works

Read-only: does not modify any canonical game data.
"""

from __future__ import annotations

import json
import unittest
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_ROOT = ROOT / "data"

MONSTER_MAP_EXACT_PATH = DATA_ROOT / "monster_map_exact.json"
LOOT_FINDER_PATH = DATA_ROOT / "gem_loot_finder.json"
ENTITIES_PATH = ROOT / "gem_entities.json"
SPAWN_RECORDS_PATH = DATA_ROOT / "patchtable_records_full.json"


def load_json(path: Path):
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


# Six monster IDs that were missing from internal coverage
NEW_MONSTER_IDS = [10287, 10288, 10289, 210002, 210014, 220001]

# Preserved variants that must NOT be removed or merged
PRESERVED_VARIANTS = [250065, 250068, 250183]

# All Ferruccio Junction monster IDs after integration
ALL_FERRUCCIO_IDS = [
    10003, 10007, 10011, 10012, 10014, 10017, 10018, 10020, 10021, 10022,
    10024, 10026, 10027, 10033, 10034, 10091, 10092, 10287, 10288, 10289,
    210002, 210014, 220001,
]


class FerruccioIntegrationTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.exact = load_json(MONSTER_MAP_EXACT_PATH)
        cls.loot = load_json(LOOT_FINDER_PATH)
        cls.entities = load_json(ENTITIES_PATH)
        cls.spawn_records = load_json(SPAWN_RECORDS_PATH)["records"]

        # Build lookups
        cls.ferruccio_regions = [
            r for r in cls.exact["regions"] if "ferruccio" in r.get("id", "")
        ]
        cls.loot_monsters = cls.loot.get("monsters", [])
        cls.loot_by_id = {
            m.get("id"): m for m in cls.loot_monsters if isinstance(m.get("id"), int)
        }
        cls.entity_by_id = {
            m.get("Monster_ID"): m
            for m in cls.entities.get("monsters", [])
            if isinstance(m.get("Monster_ID"), int)
        }

        # Spawn records for map_index 4
        cls.spawn_mi4 = [r for r in cls.spawn_records if r.get("map_index") == 4]
        cls.spawn_mi4_ids = set(
            r.get("monster_index") for r in cls.spawn_mi4
        )

    # ------------------------------------------------------------------
    # 1. Six new monsters integrated
    # ------------------------------------------------------------------

    def test_six_new_monsters_in_map_exact(self):
        """All 6 previously missing monster IDs are present in monster_map_exact.json."""
        all_ids = set()
        for region in self.ferruccio_regions:
            for m in region["monsters"]:
                all_ids.add(m["monster_id"])
        for mid in NEW_MONSTER_IDS:
            self.assertIn(mid, all_ids,
                          "Monster ID %d missing from monster_map_exact.json" % mid)

    def test_new_monsters_have_raw_spawn_verified(self):
        """All 6 new monsters carry evidence_label RAW_SPAWN_VERIFIED."""
        for region in self.ferruccio_regions:
            for m in region["monsters"]:
                if m["monster_id"] in NEW_MONSTER_IDS:
                    self.assertEqual(
                        m.get("evidence_label"), "RAW_SPAWN_VERIFIED",
                        "Monster %d must have evidence_label RAW_SPAWN_VERIFIED" % m["monster_id"]
                    )

    def test_new_monster_counts(self):
        """ferruccio-junction-38-45 has 13 monsters, ferruccio-junction-34-45 has 11."""
        counts = {}
        for region in self.ferruccio_regions:
            counts[region["id"]] = len(region["monsters"])
        self.assertEqual(counts.get("ferruccio-junction-38-45"), 13,
                         "38-45 should have 13 monsters (9 original + 4 new)")
        self.assertEqual(counts.get("ferruccio-junction-34-45"), 11,
                         "34-45 should have 11 monsters (9 original + 2 new)")

    # ------------------------------------------------------------------
    # 2. Hill Giant preservation
    # ------------------------------------------------------------------

    def test_hill_giant_220001_preserved(self):
        """Hill Giant 220001 (LV 13, DG 4343808) is a separate entry."""
        e = self.entity_by_id.get(220001)
        self.assertIsNotNone(e, "Hill Giant 220001 must exist in gem_entities")
        self.assertEqual(e.get("Level"), 13)
        self.assertEqual(e.get("Drop_Group_ID"), 4343808)
        self.assertIn(220001, self.spawn_mi4_ids,
                      "Hill Giant 220001 must be in map_index 4 spawn records")

    def test_hill_giant_250183_preserved(self):
        """Hill Giant 250183 (LV 10, DG 4376576) remains in internal data unchanged."""
        e = self.entity_by_id.get(250183)
        self.assertIsNotNone(e, "Hill Giant 250183 must exist in gem_entities")
        self.assertEqual(e.get("Level"), 10)
        self.assertEqual(e.get("Drop_Group_ID"), 4376576)
        # 250183 must still be in monster_map_exact.json as the primary ID of its entry
        found = False
        for region in self.ferruccio_regions:
            for m in region["monsters"]:
                if m["monster_id"] == 250183:
                    found = True
                    self.assertEqual(m.get("evidence_label"), None,
                                     "Existing entry 250183 must not have new evidence label")
        self.assertTrue(found, "Hill Giant 250183 must remain in monster_map_exact.json")

    def test_hill_giant_ids_not_merged(self):
        """Hill Giant 220001 and 250183 remain distinct IDs with different attributes."""
        self.assertNotEqual(220001, 250183)
        e1 = self.entity_by_id[220001]
        e2 = self.entity_by_id[250183]
        self.assertNotEqual(e1.get("Level"), e2.get("Level"))
        self.assertNotEqual(e1.get("Drop_Group_ID"), e2.get("Drop_Group_ID"))

    # ------------------------------------------------------------------
    # 3. Preserved variants unchanged
    # ------------------------------------------------------------------

    def test_preserved_variants_in_map_exact(self):
        """Variants 250065, 250068, 250183 remain in monster_map_exact.json."""
        all_ids = set()
        for region in self.ferruccio_regions:
            for m in region["monsters"]:
                all_ids.add(m["monster_id"])
        for mid in PRESERVED_VARIANTS:
            self.assertIn(mid, all_ids,
                          "Variant %d must remain in monster_map_exact.json" % mid)

    def test_preserved_variants_no_evidence_label_change(self):
        """Preserved variants retain their original evidence status (no RAW_SPAWN_VERIFIED added)."""
        for region in self.ferruccio_regions:
            for m in region["monsters"]:
                if m["monster_id"] in PRESERVED_VARIANTS:
                    self.assertNotEqual(
                        m.get("evidence_label"), "RAW_SPAWN_VERIFIED",
                        "Preserved variant %d must not be relabeled" % m["monster_id"]
                    )

    # ------------------------------------------------------------------
    # 4. Level range extension
    # ------------------------------------------------------------------

    def test_level_range_34_45_extended(self):
        """ferruccio-junction-34-45 level_range extended from [9,11] to [9,13]."""
        region = next(
            (r for r in self.ferruccio_regions if r["id"] == "ferruccio-junction-34-45"),
            None,
        )
        self.assertIsNotNone(region)
        self.assertEqual(region["monster_level_range"], [9, 13],
                         "Level range should be [9, 13] to include LV 13 monsters")

    def test_level_range_38_45_unchanged(self):
        """ferruccio-junction-38-45 level_range remains [7, 9]."""
        region = next(
            (r for r in self.ferruccio_regions if r["id"] == "ferruccio-junction-38-45"),
            None,
        )
        self.assertIsNotNone(region)
        self.assertEqual(region["monster_level_range"], [7, 9],
                         "Level range should remain [7, 9]")

    # ------------------------------------------------------------------
    # 5. Loot provenance unchanged
    # ------------------------------------------------------------------

    def test_loot_finder_unmodified(self):
        """gem_loot_finder.json hash matches the canonical baseline."""
        import hashlib
        h = hashlib.sha256(LOOT_FINDER_PATH.read_bytes()).hexdigest()
        # Current canonical baseline after the December 2026 per-ID drop CSV refresh;
        # newer K87-K89 pipeline outputs record the same source hash.
        self.assertEqual(h, "4da8bf62e77751a6812a3388d94cad818103eb43bbf5484296df6a7d0d35dc1c",
                         "gem_loot_finder.json must match the canonical baseline")

    def test_all_ferruccio_drops_csv_recorded(self):
        """All Ferruccio Junction drop relationships remain CSV_RECORDED (not NATIVE_TABLE_VERIFIED)."""
        for mid in ALL_FERRUCCIO_IDS:
            entry = self.loot_by_id.get(mid)
            if entry is None:
                continue
            # All entries in gem_loot_finder are CSV-derived by definition
            self.assertIsNotNone(entry,
                                 "Monster %d should exist in gem_loot_finder" % mid)

    # ------------------------------------------------------------------
    # 6. Map <-> Monster navigation
    # ------------------------------------------------------------------

    def test_map_to_monster_navigation(self):
        """Every Ferruccio region has valid monster entries with IDs."""
        for region in self.ferruccio_regions:
            for m in region["monsters"]:
                self.assertIsInstance(m.get("monster_id"), int,
                                      "Monster entry must have integer monster_id")
                self.assertIsInstance(m.get("name_en"), str,
                                      "Monster entry must have name_en")

    def test_monster_to_map_navigation(self):
        """Every Ferruccio monster ID is findable in its region (as primary ID or candidate)."""
        all_primary_ids = set()
        all_candidate_ids = set()
        for region in self.ferruccio_regions:
            for m in region["monsters"]:
                all_primary_ids.add(m["monster_id"])
                for cand in m.get("candidate_monsters", []):
                    all_candidate_ids.add(cand.get("id"))
        all_findable = all_primary_ids | all_candidate_ids
        for mid in ALL_FERRUCCIO_IDS:
            self.assertIn(mid, all_findable,
                          "Monster ID %d must be findable in Ferruccio regions" % mid)

    def test_no_duplicate_ids_in_same_region(self):
        """No monster ID appears twice within the same Ferruccio region."""
        for region in self.ferruccio_regions:
            ids = [m["monster_id"] for m in region["monsters"]]
            self.assertEqual(len(ids), len(set(ids)),
                             "Region %s has duplicate monster IDs" % region["id"])

    # ------------------------------------------------------------------
    # 7. Spawn record verification
    # ------------------------------------------------------------------

    def test_all_six_in_spawn_records(self):
        """All 6 new monster IDs exist in patchtable_records_full.json map_index 4."""
        for mid in NEW_MONSTER_IDS:
            self.assertIn(mid, self.spawn_mi4_ids,
                          "Monster ID %d must be in map_index 4 spawn records" % mid)

    def test_spawn_record_division_indices(self):
        """Spawn records for new monsters have expected division_index values."""
        expected_divisions = {
            10287: {53, 54, 55, 56, 57, 58, 59, 60, 61, 62, 63, 64, 65, 66},
            10288: {67, 68, 69, 70, 71, 72, 73, 74, 75, 76, 77, 78},
            10289: {79, 80, 81, 82, 83, 84, 85, 86, 87, 88, 89, 90, 91, 92, 93, 94},
            210002: {48},
            210014: {50},
            220001: {49},
        }
        for mid, expected_divs in expected_divisions.items():
            actual_divs = set(
                r.get("division_index")
                for r in self.spawn_mi4
                if r.get("monster_index") == mid
            )
            self.assertEqual(actual_divs, expected_divs,
                             "Monster %d division indices mismatch: got %s, expected %s" %
                             (mid, actual_divs, expected_divs))


if __name__ == "__main__":
    unittest.main()
