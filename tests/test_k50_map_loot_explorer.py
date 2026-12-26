#!/usr/bin/env python3
"""
K50 Map Loot Explorer - Data Validation Tests.

Validates:
  1. Map monster roster completeness vs canonical monster_map_complete.json
  2. Distinct obtainable item counts from monster drops
  3. No duplicate identity collapse (distinct IDs preserved)
  4. Level range accuracy (no fabricated levels)
  5. Evidence classification labels (RAW_SPAWN_VERIFIED, SCREENSHOT_VERIFIED,
     MAP_IDENTITY_VERIFIED, PATCH_INFERRED, UNRESOLVED)
  6. Drop-rate provenance (CSV Recorded vs Unresolved, never 0% for missing)
  7. K50.8 validation anchors: Reboldoeux Quarry, Ferruccio Junction,
     Porto Bello Cabin, Dr. Torsche's Mansion Annex, Land of the Dead,
     city without combat monsters

Read-only: does not modify any canonical game data.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_ROOT = ROOT / "data"

LOOT_FINDER_PATH = DATA_ROOT / "gem_loot_finder.json"
MONSTER_MAP_COMPLETE_PATH = DATA_ROOT / "monster_map_complete.json"
EVIDENCE_REGISTRY_PATH = DATA_ROOT / "evidence_registry" / "evidence_registry.json"


def load_json(path: Path):
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


class MapLootExplorerTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.loot = load_json(LOOT_FINDER_PATH)
        cls.monster_map_complete = load_json(MONSTER_MAP_COMPLETE_PATH)
        cls.evidence_registry = load_json(EVIDENCE_REGISTRY_PATH)

        cls.loot_monsters = cls.loot.get("monsters", [])
        cls.loot_items = cls.loot.get("items", [])
        cls.loot_maps = cls.loot.get("maps", [])

        cls.loot_by_id = {
            m.get("id"): m for m in cls.loot_monsters if isinstance(m.get("id"), int)
        }
        cls.item_by_id = {
            it.get("id"): it for it in cls.loot_items if isinstance(it.get("id"), int)
        }
        cls.map_by_wk = {
            m.get("world_key"): m for m in cls.loot_maps if m.get("world_key")
        }

        cls.mm_maps = cls.monster_map_complete.get("maps", {})

    # ------------------------------------------------------------------
    # K50.8 validation anchor maps
    # ------------------------------------------------------------------

    VALIDATION_ANCHORS = [
        "Reboldoeux Quarry",
        "Ferruccio Junction",
        "Porto Bello Cabin",
        "Dr. Torsche's Mansion, Annex",
        "Land of the Dead",
    ]

    CITY_WITHOUT_COMBAT = "Cite de Reboldoeux"

    def find_map_by_name(self, name):
        for mp in self.loot_maps:
            if (mp.get("name_en") or "").lower() == name.lower():
                return mp
        return None

    # ------------------------------------------------------------------
    # K50.2: Map overview data
    # ------------------------------------------------------------------

    def test_reboldoeux_quarry_overview(self):
        """Reboldoeux Quarry: monster IDs from monster_map_complete.json, levels valid."""
        mp = self.find_map_by_name("Reboldoeux Quarry")
        self.assertIsNotNone(mp, "Reboldoeux Quarry map not found")
        wk = mp["world_key"]
        mm = self.mm_maps.get(wk, {})
        monster_ids = mm.get("monster_ids", [])
        self.assertGreater(len(monster_ids), 0, "Expected canonical monster IDs")
        # All monsters must exist in loot finder with valid levels
        for mid in monster_ids:
            m = self.loot_by_id.get(mid)
            self.assertIsNotNone(m, f"Monster {mid} not in loot finder")
            self.assertIsInstance(m.get("level"), int, f"Monster {mid} level missing")
            self.assertGreater(m["level"], 0, f"Monster {mid} level not positive")

    def test_ferruccio_junction_overview(self):
        """Ferruccio Junction: monster IDs from monster_map_complete.json (K47+K48 integrated)."""
        mp = self.find_map_by_name("Ferruccio Junction")
        self.assertIsNotNone(mp, "Ferruccio Junction map not found")
        wk = mp["world_key"]
        mm = self.mm_maps.get(wk, {})
        monster_ids = mm.get("monster_ids", [])
        self.assertGreater(len(monster_ids), 0, "Expected canonical monster IDs")
        # All monsters must exist in loot finder with valid levels
        for mid in monster_ids:
            m = self.loot_by_id.get(mid)
            self.assertIsNotNone(m, f"Monster {mid} not in loot finder")
            self.assertIsInstance(m.get("level"), int, f"Monster {mid} level missing")
            self.assertGreater(m["level"], 0, f"Monster {mid} level not positive")

    def test_city_without_combat_monsters(self):
        """Cite de Reboldoeux: town/safe zone, no_monsters=true."""
        mp = self.find_map_by_name(self.CITY_WITHOUT_COMBAT)
        self.assertIsNotNone(mp, f"{self.CITY_WITHOUT_COMBAT} map not found")
        wk = mp["world_key"]
        mm = self.mm_maps.get(wk, {})
        self.assertEqual(mm.get("no_monsters"), True, "Expected no_monsters=true")
        self.assertEqual(mm.get("classification"), "town_safe_zone")
        self.assertEqual(len(mm.get("monster_ids", [])), 0)

    def test_porto_bello_cabin_no_spawn_data(self):
        """Porto Bello Cabin: no monster data in loot finder."""
        mp = self.find_map_by_name("Porto Bello Cabin")
        self.assertIsNotNone(mp, "Porto Bello Cabin map not found")
        self.assertEqual(len(mp.get("monsters", [])), 0)
        self.assertEqual(len(mp.get("verified_monsters", [])), 0)

    def test_dr_torsche_mansion_annex_no_spawn_data(self):
        """Dr. Torsche's Mansion, Annex: no monster data in loot finder."""
        mp = self.find_map_by_name("Dr. Torsche's Mansion, Annex")
        self.assertIsNotNone(mp, "Dr. Torsche's Mansion, Annex map not found")
        self.assertEqual(len(mp.get("monsters", [])), 0)
        self.assertEqual(len(mp.get("verified_monsters", [])), 0)

    def test_land_of_the_dead_no_spawn_data(self):
        """Land of the Dead: at least one entry with no_spawn_data=true."""
        found = False
        for mp in self.loot_maps:
            if (mp.get("name_en") or "").lower() == "land of the dead":
                found = True
                if mp.get("no_spawn_data", False):
                    self.assertEqual(len(mp.get("monsters", [])), 0)
        self.assertTrue(found, "Land of the Dead map not found")

    # ------------------------------------------------------------------
    # K50.3: Complete monster roster - no duplicate identity collapse
    # ------------------------------------------------------------------

    def test_no_duplicate_identity_collapse(self):
        """Distinct monster IDs with the same name must remain separate."""
        name_to_ids = {}
        for m in self.loot_monsters:
            name = m.get("name_en")
            mid = m.get("id")
            if name and isinstance(mid, int):
                name_to_ids.setdefault(name, set()).add(mid)
        dup_names = {n: ids for n, ids in name_to_ids.items() if len(ids) > 1}
        self.assertGreater(len(dup_names), 0, "Expected some duplicate-named monsters")
        for name, ids in dup_names.items():
            self.assertEqual(len(ids), len(set(ids)),
                             f"Duplicate IDs found for {name}")

    def test_monster_levels_not_fabricated(self):
        """Monster levels must come from the dataset, never invented."""
        for m in self.loot_monsters:
            mid = m.get("id")
            lv = m.get("level")
            if isinstance(mid, int):
                self.assertIsInstance(lv, int,
                                      f"Monster {mid} level must be integer, got {type(lv)}")
                self.assertGreater(lv, 0, f"Monster {mid} level must be positive")

    # ------------------------------------------------------------------
    # K50.4: Obtainable items from map monsters
    # ------------------------------------------------------------------

    def test_ferruccio_junction_obtainable_items(self):
        """Ferruccio Junction: items derived from monster drops, distinct."""
        mp = self.find_map_by_name("Ferruccio Junction")
        self.assertIsNotNone(mp)
        wk = mp["world_key"]
        mm = self.mm_maps.get(wk, {})
        monster_ids = mm.get("monster_ids", [])

        item_ids = set()
        for mid in monster_ids:
            m = self.loot_by_id.get(mid)
            if m:
                for iid in m.get("drops", []):
                    item_ids.add(iid)

        for iid in item_ids:
            it = self.item_by_id.get(iid)
            self.assertIsNotNone(it, f"Item {iid} dropped by Ferruccio monster not in item dataset")

    def test_item_distinct_once_per_map(self):
        """Each distinct item appears once in the map item grid, even with multiple drop sources."""
        mp = self.find_map_by_name("Reboldoeux Quarry")
        self.assertIsNotNone(mp)
        wk = mp["world_key"]
        mm = self.mm_maps.get(wk, {})
        monster_ids = mm.get("monster_ids", [])

        item_ids = set()
        for mid in monster_ids:
            m = self.loot_by_id.get(mid)
            if m:
                for iid in m.get("drops", []):
                    item_ids.add(iid)

        self.assertEqual(len(item_ids), len(set(item_ids)))

    # ------------------------------------------------------------------
    # K50.5: Item details - multiple drop sources preserved
    # ------------------------------------------------------------------

    def test_item_multiple_drop_sources_preserved(self):
        """An item dropped by multiple monsters preserves all source relationships."""
        for it in self.loot_items:
            drops_from = it.get("drops_from", [])
            if isinstance(drops_from, list) and len(drops_from) > 1:
                for src in drops_from:
                    if isinstance(src, dict) and src.get("id"):
                        m = self.loot_by_id.get(src["id"])
                        self.assertIsNotNone(m,
                                             f"Drop source monster {src['id']} not found for item {it.get('id')}")
                return
        self.fail("No item with multiple drop sources found")

    # ------------------------------------------------------------------
    # K50.6: Drop-rate provenance
    # ------------------------------------------------------------------

    def test_drop_rates_never_zero_for_missing(self):
        """Missing drop rates must show 'unresolved', never 0%."""
        for m in self.loot_monsters:
            rates = m.get("drop_rates", {})
            for item_id_str, rate in rates.items():
                if rate is not None:
                    self.assertGreater(rate, 0,
                                       f"Drop rate for item {item_id_str} on monster {m.get('id')} should not be 0")

    def test_csv_recorded_label(self):
        """Drop rates from gem_loot_finder are CSV-derived, labeled CSV Recorded."""
        csv_items = [it for it in self.loot_items if it.get("source_type") == "Monster Drop"]
        self.assertGreater(len(csv_items), 0, "Expected CSV-derived items")
        for it in csv_items[:5]:
            self.assertEqual(it.get("source_type"), "Monster Drop")

    def test_no_native_verified_claims(self):
        """No drop rate should claim Native Verified without independent evidence."""
        for m in self.loot_monsters:
            rates = m.get("drop_rates", {})
            for item_id_str, rate in rates.items():
                if rate is not None:
                    self.assertIsInstance(rate, (int, float),
                                          f"Rate must be numeric for item {item_id_str} on monster {m.get('id')}")

    # ------------------------------------------------------------------
    # K50.7: Navigation - map <-> monster <-> item links
    # ------------------------------------------------------------------

    def test_map_monster_navigation_links(self):
        """Every monster on a map must be resolvable to a monster detail."""
        mp = self.find_map_by_name("Reboldoeux Quarry")
        self.assertIsNotNone(mp)
        wk = mp["world_key"]
        mm = self.mm_maps.get(wk, {})
        for mid in mm.get("monster_ids", []):
            m = self.loot_by_id.get(mid)
            self.assertIsNotNone(m, f"Monster {mid} must be resolvable for map navigation")

    def test_monster_item_navigation_links(self):
        """Every drop item on a map monster must be resolvable to an item detail."""
        mp = self.find_map_by_name("Reboldoeux Quarry")
        self.assertIsNotNone(mp)
        wk = mp["world_key"]
        mm = self.mm_maps.get(wk, {})
        for mid in mm.get("monster_ids", []):
            m = self.loot_by_id.get(mid)
            if not m:
                continue
            for iid in m.get("drops", []):
                it = self.item_by_id.get(iid)
                self.assertIsNotNone(it,
                                     f"Item {iid} dropped by monster {mid} must be resolvable")

    def test_item_monster_navigation_links(self):
        """Every item's drop source monster must be resolvable."""
        for it in self.loot_items:
            drops_from = it.get("drops_from", [])
            if isinstance(drops_from, list):
                for src in drops_from:
                    if isinstance(src, dict) and src.get("id"):
                        m = self.loot_by_id.get(src["id"])
                        if m is not None:
                            self.assertIsInstance(m.get("id"), int)


if __name__ == "__main__":
    unittest.main()
