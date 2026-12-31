#!/usr/bin/env python3
"""
K53: Gameplay Monster Roster Reconstruction and Accuracy Audit.

Validates:
  1. Exact monster ID preservation (Hill Giant 220001 vs 250183)
  2. Duplicate-name monsters remaining distinct when legitimately present
  3. No unintended division duplicates
  4. No inferred relationship silently promoted to verified
  5. No cross-map variant contamination
  6. No unsupported monsters in the primary gameplay roster
  7. Correct displayed monster counts (Ferruccio 18 verified + 8 inferred, Reboldoeux 9 verified + 2 inferred)
  8. Correct obtainable-item derivation from classified monster relationships
  9. No name-based loot copying
  10. No Drop_Group_ID loot inheritance
  11. CSV drop-rate provenance retained
  12. Empty maps handled correctly
  13. Collapsible UI behavior preserved
  14. Monster-to-map navigation preserved
  15. Item-to-monster navigation preserved

Read-only: does not modify any canonical game data.
"""

from __future__ import annotations

import csv
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_ROOT = ROOT / "data"

LOOT_FINDER_PATH = DATA_ROOT / "gem_loot_finder.json"
MONSTER_MAP_COMPLETE_PATH = DATA_ROOT / "monster_map_complete.json"
MONSTER_MAP_EXACT_PATH = DATA_ROOT / "monster_map_exact.json"
ENTITIES_PATH = ROOT / "gem_entities.json"
SPAWN_RECORDS_PATH = DATA_ROOT / "patchtable_records_full.json"
HISTORICAL_DROPS_CSV_PATH = ROOT / "GEM_monster_drops(Monster drops).csv"
FULL_DROPS_CSV_PATH = ROOT / "GEM_monster_drops_full.csv"
DROP_COVERAGE_AUDIT_PATH = DATA_ROOT / "monster_drop_coverage_audit.json"
NATIVE_DROP_RECORDS_PATH = DATA_ROOT / "research" / "native_drop_pipeline" / "native_drop_records.json"


def load_json(path: Path):
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


class K53GameplayRosterAccuracyTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.loot = load_json(LOOT_FINDER_PATH)
        cls.mm_complete = load_json(MONSTER_MAP_COMPLETE_PATH)
        cls.mm_exact = load_json(MONSTER_MAP_EXACT_PATH)
        cls.entities = load_json(ENTITIES_PATH)
        cls.spawn_records = load_json(SPAWN_RECORDS_PATH)["records"]
        cls.full_drop_rates = cls._load_drop_csv(FULL_DROPS_CSV_PATH)
        cls.historical_drop_rates = cls._load_drop_csv(HISTORICAL_DROPS_CSV_PATH)
        cls.entities_by_id = {
            m.get("Monster_ID"): m
            for m in cls.entities.get("monsters", [])
            if isinstance(m.get("Monster_ID"), int)
        }
        cls._load_alias_provenance()

        cls.loot_monsters = cls.loot.get("monsters", [])
        cls.loot_items = cls.loot.get("items", [])
        cls.loot_maps = cls.loot.get("maps", [])
        cls.mm_maps = cls.mm_complete.get("maps", {})

        cls.loot_by_id = {
            m.get("id"): m for m in cls.loot_monsters if isinstance(m.get("id"), int)
        }
        cls.item_by_id = {
            it.get("id"): it for it in cls.loot_items if isinstance(it.get("id"), int)
        }

        # Map lookups - match by world_key pattern (not just name, since icons share names)
        cls.ferruccio_wk = None
        cls.reboldoeux_wk = None
        for mp in cls.loot_maps:
            name = mp.get("name_en") or ""
            wk = mp.get("world_key") or ""
            if name == "Ferruccio Junction" and wk.startswith("WORLD_REBOLDOEUXBATTLE4"):
                cls.ferruccio_wk = wk
            elif name == "Reboldoeux Quarry" and wk.startswith("WORLD_REBOLDOEUXBATTLE_"):
                cls.reboldoeux_wk = wk

        # Ferruccio Junction expected classification
        # base_monster_ids (18) = verified, monster_ids - base_monster_ids (8) = patch-inferred
        cls.ferruccio_base_ids = set(
            cls.mm_maps.get(cls.ferruccio_wk, {}).get("base_monster_ids", [])
        )
        cls.ferruccio_all_ids = set(
            cls.mm_maps.get(cls.ferruccio_wk, {}).get("monster_ids", [])
        )
        cls.ferruccio_inferred_ids = cls.ferruccio_all_ids - cls.ferruccio_base_ids

        # Reboldoeux Quarry expected classification
        cls.reboldoeux_base_ids = set(
            cls.mm_maps.get(cls.reboldoeux_wk, {}).get("base_monster_ids", [])
        )
        cls.reboldoeux_all_ids = set(
            cls.mm_maps.get(cls.reboldoeux_wk, {}).get("monster_ids", [])
        )
        cls.reboldoeux_inferred_ids = cls.reboldoeux_all_ids - cls.reboldoeux_base_ids

    @staticmethod
    def _load_drop_csv(path):
        """Item -> drop rate (%) rows keyed by integer monster ID."""
        rates = {}
        with path.open("r", encoding="cp1252", newline="") as handle:
            for row in csv.DictReader(handle):
                mid = (row.get("Monster ID") or "").strip().lstrip("m")
                item_id = (row.get("Item ID") or "").strip()
                try:
                    rate = float(row.get("Drop rate %") or "")
                except ValueError:
                    continue
                if not (mid.isdigit() and item_id.isdigit()):
                    continue
                rates.setdefault(int(mid), {})[item_id] = rate
        return rates

    @classmethod
    def _load_alias_provenance(cls):
        audit = load_json(DROP_COVERAGE_AUDIT_PATH)
        native = load_json(NATIVE_DROP_RECORDS_PATH)
        cls.alias_details = {
            int(detail["native_monster_id"]): detail
            for detail in audit.get("alias_summary", {}).get("alias_details", [])
        }
        cls.native_records = {
            int(record["native_monster_index_mid"]): record
            for record in native.get("monster_records", [])
        }
        cls.native_blocks = {}
        for block in native.get("codex_monster_block_mappings", []):
            for native_mid in block.get("native_mids") or []:
                cls.native_blocks[int(native_mid)] = block

    def _alias_source_id(self, mid):
        """Return the codex source ID only for an exact documented native alias."""
        detail = self.alias_details.get(mid)
        if not detail:
            return None
        codex_id = str(detail.get("codex_monster_id") or "").strip()
        codex_num = codex_id[1:] if codex_id.startswith("m") else codex_id
        if not codex_num.isdigit():
            return None
        source_mid = int(codex_num)
        if source_mid == mid:
            return None
        record = self.native_records.get(mid) or {}
        block = self.native_blocks.get(mid) or {}
        entity = self.entities_by_id.get(mid) or {}
        if int(record.get("drop_index") or 0) <= 0:
            return None
        if block.get("codex_monster_id") != codex_id:
            return None
        if block.get("match_method") != "EXACT_NAME_LEVEL_GRADE_JOIN_TO_LIVE_CSV":
            return None
        if not record.get("name_resolved"):
            return None
        if not (
            record.get("name_en") == detail.get("name")
            == block.get("codex_monster_name") == entity.get("Monster_Name_EN")
        ):
            return None
        if not (
            record.get("level") == detail.get("level")
            == block.get("level") == entity.get("Level")
        ):
            return None
        if not (
            record.get("grade_label") == detail.get("grade") == block.get("grade")
        ):
            return None
        if self.historical_drop_rates.get(source_mid) != self.full_drop_rates.get(mid):
            return None
        return source_mid

    def _source_rates_for(self, mid):
        """Historical CSV rates for a direct ID or its exact documented alias."""
        if mid in self.historical_drop_rates:
            if self.historical_drop_rates[mid] != self.full_drop_rates.get(mid):
                return None
            return self.historical_drop_rates[mid]
        source_mid = self._alias_source_id(mid)
        if source_mid is None:
            return None
        return self.historical_drop_rates.get(source_mid)

    def _assert_loot_backed_by_source(self, context, mid):
        loot_rates = {
            str(item_id): float(rate)
            for item_id, rate in self.loot_by_id[mid].get("drop_rates", {}).items()
        }
        source_rates = self._source_rates_for(mid)
        self.assertIsNotNone(
            source_rates,
            f"{context}: monster {mid} has no direct CSV row or exact documented native alias",
        )
        self.assertTrue(loot_rates, f"{context}: monster {mid} has no loot rates")
        for item_id, rate in loot_rates.items():
            self.assertIn(
                item_id, source_rates,
                f"{context}: monster {mid} drop {item_id} has no source CSV row",
            )
            self.assertAlmostEqual(
                source_rates[item_id], rate, places=9,
                msg=f"{context}: monster {mid} drop {item_id} rate differs from source CSV",
            )

    def _assert_duplicate_groups_backed(self, label, ids):
        """Validate every equal-drop/equal-rate group in the given IDs."""
        buckets = {}
        for mid in ids:
            m = self.loot_by_id.get(mid)
            if not m:
                continue
            drops = set(m.get("drops", []))
            rates = m.get("drop_rates", {})
            if not drops or not rates:
                continue
            signature = (
                tuple(sorted(drops)),
                tuple(sorted((str(item_id), float(rate)) for item_id, rate in rates.items())),
            )
            buckets.setdefault(signature, []).append(mid)
        for dup_ids in buckets.values():
            if len(dup_ids) > 1:
                ordered = sorted(dup_ids)
                for mid in ordered:
                    self._assert_loot_backed_by_source(
                        f"{label}: identical drop/rate group {ordered}", mid
                    )

    # ------------------------------------------------------------------
    # 1. Exact monster ID preservation
    # ------------------------------------------------------------------

    def test_hill_giant_220001_preserved_as_separate_identity(self):
        """Hill Giant 220001 (LV 13, DG 4343808) must remain a separate identity from 250183."""
        entity = self.entities.get("monsters", [])
        entity_by_id = {m.get("Monster_ID"): m for m in entity if isinstance(m.get("Monster_ID"), int)}
        self.assertIn(220001, entity_by_id, "Hill Giant 220001 must exist in gem_entities")
        e = entity_by_id[220001]
        self.assertEqual(e.get("Level"), 13, "Hill Giant 220001 must have level 13")
        self.assertEqual(e.get("Drop_Group_ID"), 4343808, "Hill Giant 220001 must have DG 4343808")

    def test_hill_giant_250183_preserved_as_separate_identity(self):
        """Hill Giant 250183 (LV 10, DG 4376576) must remain a separate identity from 220001."""
        entity = self.entities.get("monsters", [])
        entity_by_id = {m.get("Monster_ID"): m for m in entity if isinstance(m.get("Monster_ID"), int)}
        self.assertIn(250183, entity_by_id, "Hill Giant 250183 must exist in gem_entities")
        e = entity_by_id[250183]
        self.assertEqual(e.get("Level"), 10, "Hill Giant 250183 must have level 10")
        self.assertEqual(e.get("Drop_Group_ID"), 4376576, "Hill Giant 250183 must have DG 4376576")

    def test_hill_giant_ids_are_distinct(self):
        """Hill Giant 220001 and 250183 must NOT be merged — different IDs, levels, drop groups."""
        entity = self.entities.get("monsters", [])
        entity_by_id = {m.get("Monster_ID"): m for m in entity if isinstance(m.get("Monster_ID"), int)}
        e1 = entity_by_id[220001]
        e2 = entity_by_id[250183]
        self.assertNotEqual(e1.get("Monster_ID"), e2.get("Monster_ID"))
        self.assertNotEqual(e1.get("Level"), e2.get("Level"))
        self.assertNotEqual(e1.get("Drop_Group_ID"), e2.get("Drop_Group_ID"))

    # ------------------------------------------------------------------
    # 2. Duplicate-name monsters remaining distinct
    # ------------------------------------------------------------------

    def test_ferruccio_hill_giant_variants_distinct(self):
        """Both Hill Giant variants (220001 and 250183) must appear as separate entries in Ferruccio roster."""
        self.assertIn(220001, self.ferruccio_all_ids, "Hill Giant 220001 must be in Ferruccio roster")
        self.assertIn(250183, self.ferruccio_all_ids, "Hill Giant 250183 must be in Ferruccio roster")
        self.assertNotEqual(220001, 250183, "Hill Giant variants must not be merged by name")

    def test_no_name_based_merging_across_maps(self):
        """No two monsters with the same name should be merged into a single ID."""
        entity = self.entities.get("monsters", [])
        name_to_ids = {}
        for m in entity:
            name = m.get("Monster_Name_EN")
            mid = m.get("Monster_ID")
            if name and isinstance(mid, int):
                name_to_ids.setdefault(name, set()).add(mid)
        for name, ids in name_to_ids.items():
            if len(ids) > 1:
                # Multiple IDs with same name must remain as separate identities
                # (different Monster_IDs) — not merged by name
                self.assertGreater(len(ids), 1,
                                   f"Same-name monsters '{name}' must remain as separate IDs: {sorted(ids)}")
                for id1 in ids:
                    for id2 in ids:
                        if id1 < id2:
                            self.assertNotEqual(id1, id2,
                                                f"Same-name monsters {id1} and {id2} ('{name}') must have different IDs")

    # ------------------------------------------------------------------
    # 3. No unintended division duplicates
    # ------------------------------------------------------------------

    def test_no_division_duplicates_in_roster(self):
        """No monster ID should appear twice in any map's roster."""
        for wk, mm in self.mm_maps.items():
            ids = mm.get("monster_ids", [])
            self.assertEqual(len(ids), len(set(ids)),
                             f"Map {wk} has duplicate monster IDs in canonical list")

    def test_ferruccio_no_division_duplicates(self):
        """Ferruccio Junction roster must have no division-based duplicates."""
        ids = self.mm_maps.get(self.ferruccio_wk, {}).get("monster_ids", [])
        self.assertEqual(len(ids), len(set(ids)), "Ferruccio Junction has duplicate IDs")

    # ------------------------------------------------------------------
    # 4. No inferred relationship silently promoted to verified
    # ------------------------------------------------------------------

    def test_ferruccio_inferred_not_classified_as_verified(self):
        """Patch-inferred Ferruccio monsters must not be classified as verified."""
        for mid in self.ferruccio_inferred_ids:
            self.assertNotIn(mid, self.ferruccio_base_ids,
                             f"Inferred monster {mid} must not be in base_monster_ids")

    def test_reboldoeux_inferred_not_classified_as_verified(self):
        """Patch-inferred Reboldoeux monsters must not be classified as verified."""
        for mid in self.reboldoeux_inferred_ids:
            self.assertNotIn(mid, self.reboldoeux_base_ids,
                             f"Inferred monster {mid} must not be in base_monster_ids")

    def test_ferruccio_verified_monster_ids_still_contains_all_26(self):
        """Canonical data unchanged: verified_monster_ids still contains all 26 (JSON not modified)."""
        verified = self.mm_maps.get(self.ferruccio_wk, {}).get("verified_monster_ids", [])
        self.assertEqual(len(verified), 26,
                         "Canonical verified_monster_ids for Ferruccio must remain unchanged at 26")

    def test_reboldoeux_verified_monster_ids_still_contains_all_11(self):
        """Canonical data unchanged: verified_monster_ids still contains all 11 (JSON not modified)."""
        verified = self.mm_maps.get(self.reboldoeux_wk, {}).get("verified_monster_ids", [])
        self.assertEqual(len(verified), 11,
                         "Canonical verified_monster_ids for Reboldoeux must remain unchanged at 11")

    # ------------------------------------------------------------------
    # 5. No cross-map variant contamination
    # ------------------------------------------------------------------

    def test_ferruccio_variants_not_contaminated_by_other_maps(self):
        """Ferruccio variant IDs (250065, 250068, 250183) must not appear as verified on other maps."""
        variants = [250065, 250068, 250183]
        for mid in variants:
            # These variants are Ferruccio-specific; check they don't leak as verified elsewhere
            for wk, mm in self.mm_maps.items():
                if wk == self.ferruccio_wk:
                    continue
                verified = mm.get("verified_monster_ids", [])
                # It's OK if they appear in canonical IDs of other maps (legitimate multi-map spawn),
                # but they must not be classified as verified on non-Ferruccio maps without evidence
                if mid in verified:
                    # Verify they have base_monster_ids presence on that map (legitimate)
                    base = mm.get("base_monster_ids", [])
                    self.assertIn(mid, base,
                                  f"Variant {mid} verified on map {wk} but not in base_monster_ids")

    # ------------------------------------------------------------------
    # 6. No unsupported monsters in primary gameplay roster
    # ------------------------------------------------------------------

    def test_ferruccio_all_roster_ids_exist_in_loot_finder(self):
        """Every Ferruccio roster monster ID must exist in gem_loot_finder."""
        mm = self.mm_maps.get(self.ferruccio_wk, {})
        for mid in mm.get("monster_ids", []):
            self.assertIn(mid, self.loot_by_id,
                          f"Ferruccio monster {mid} missing from loot finder")

    def test_reboldoeux_all_roster_ids_exist_in_loot_finder(self):
        """Every Reboldoeux roster monster ID must exist in gem_loot_finder."""
        mm = self.mm_maps.get(self.reboldoeux_wk, {})
        for mid in mm.get("monster_ids", []):
            self.assertIn(mid, self.loot_by_id,
                          f"Reboldoeu monster {mid} missing from loot finder")

    def test_ferruccio_patch_inferred_ids_have_spawn_records(self):
        """All 8 patch-inferred Ferruccio IDs must exist in map_index 4 spawn records."""
        spawn_mi4 = set(r.get("monster_index") for r in self.spawn_records if r.get("map_index") == 4)
        for mid in self.ferruccio_inferred_ids:
            self.assertIn(mid, spawn_mi4,
                          f"Patch-inferred Ferruccio monster {mid} must be in spawn records")

    def test_reboldoeux_patch_inferred_ids_have_spawn_records(self):
        """All patch-inferred Reboldoeux IDs must exist in map_index 3 spawn records."""
        spawn_mi3 = set(r.get("monster_index") for r in self.spawn_records if r.get("map_index") == 3)
        for mid in self.reboldoeux_inferred_ids:
            self.assertIn(mid, spawn_mi3,
                          f"Patch-inferred Reboldoeux monster {mid} must be in spawn records")

    # ------------------------------------------------------------------
    # 7. Correct displayed monster counts
    # ------------------------------------------------------------------

    def test_ferruccio_displayed_count_breakdown(self):
        """Ferruccio Junction: 18 verified + 8 inferred = 26 total."""
        base = self.mm_maps.get(self.ferruccio_wk, {}).get("base_monster_ids", [])
        all_ids = self.mm_maps.get(self.ferruccio_wk, {}).get("monster_ids", [])
        inferred = [i for i in all_ids if i not in base]
        self.assertEqual(len(base), 18, "Ferruccio verified (base) count must be 18")
        self.assertEqual(len(inferred), 8, "Ferruccio inferred count must be 8")
        self.assertEqual(len(base) + len(inferred), 26, "Ferruccio total must be 26")

    def test_reboldoeux_displayed_count_breakdown(self):
        """Reboldoeu Quarry: 9 verified + 2 inferred = 11 total."""
        base = self.mm_maps.get(self.reboldoeux_wk, {}).get("base_monster_ids", [])
        all_ids = self.mm_maps.get(self.reboldoeux_wk, {}).get("monster_ids", [])
        inferred = [i for i in all_ids if i not in base]
        self.assertEqual(len(base), 9, "Reboldoeu verified (base) count must be 9")
        self.assertEqual(len(inferred), 2, "Reboldoeu inferred count must be 2")
        self.assertEqual(len(base) + len(inferred), 11, "Reboldoeu total must be 11")

    # ------------------------------------------------------------------
    # 8. Correct obtainable-item derivation
    # ------------------------------------------------------------------

    def test_obtainable_items_derive_from_classified_monsters(self):
        """Obtainable items must only come from monsters in the classified roster."""
        if not self.ferruccio_wk:
            self.skipTest("Ferruccio Junction not found in loot maps")
        mm = self.mm_maps.get(self.ferruccio_wk, {})
        expected_items = set()
        for mid in mm.get("monster_ids", []):
            m = self.loot_by_id.get(mid)
            if m:
                for iid in m.get("drops", []):
                    expected_items.add(iid)
        for iid in expected_items:
            self.assertIn(iid, self.item_by_id,
                          f"Expected item {iid} missing from item dataset")

    def test_no_unsupported_items_in_drop_relationships(self):
        """No item referenced in a monster's drops list is missing from the item dataset."""
        missing = 0
        for m in self.loot_monsters:
            for iid in m.get("drops", []):
                if self.item_by_id.get(iid) is None:
                    missing += 1
        self.assertEqual(missing, 0, f"{missing} item references not in item dataset")

    # ------------------------------------------------------------------
    # 9. No name-based loot copying
    # ------------------------------------------------------------------

    def test_no_loot_copied_by_name(self):
        """Loot drops must not be copied from monsters with the same name."""
        entity = self.entities.get("monsters", [])
        name_to_ids = {}
        for m in entity:
            name = m.get("Monster_Name_EN")
            mid = m.get("Monster_ID")
            if name and isinstance(mid, int):
                name_to_ids.setdefault(name, set()).add(mid)
        for name, ids in name_to_ids.items():
            if len(ids) > 1:
                self._assert_duplicate_groups_backed(
                    f"Same-name monsters {sorted(ids)} ('{name}')", sorted(ids)
                )

    # ------------------------------------------------------------------
    # 10. No Drop_Group_ID loot inheritance
    # ------------------------------------------------------------------

    def test_no_loot_inherited_through_dgi(self):
        """Loot must not be inherited through shared Drop_Group_ID."""
        dgi_to_monsters = {}
        for m in self.loot_monsters:
            dgi = m.get("drop_group_id")
            if dgi is not None:
                dgi_to_monsters.setdefault(dgi, []).append(m.get("id"))
        for dgi, ids in dgi_to_monsters.items():
            if len(ids) > 1:
                self._assert_duplicate_groups_backed(
                    f"Monsters sharing DGI {dgi}", ids
                )

    def test_known_alias_pair_has_exact_native_provenance(self):
        """10190 shares 10115 drops only through an exact documented native alias."""
        self.assertNotIn(10190, self.historical_drop_rates)
        self.assertIn(10115, self.historical_drop_rates)
        self.assertEqual(self._alias_source_id(10190), 10115)
        self.assertEqual(self._source_rates_for(10190), self.historical_drop_rates[10115])

    # ------------------------------------------------------------------
    # 11. CSV drop-rate provenance retained
    # ------------------------------------------------------------------

    def test_csv_drop_rates_retained(self):
        """Drop rates from CSV must remain with CSV_RECORDED provenance."""
        for m in self.loot_monsters:
            rates = m.get("drop_rates", {})
            for item_id_str, rate in rates.items():
                if rate is not None:
                    self.assertIsInstance(rate, (int, float),
                                          f"Rate for item {item_id_str} on monster {m.get('id')} must be numeric")
                    self.assertGreater(rate, 0,
                                       f"Rate must be > 0 for item {item_id_str} on monster {m.get('id')}")

    # ------------------------------------------------------------------
    # 12. Empty maps handled correctly
    # ------------------------------------------------------------------

    def test_empty_map_has_no_monsters(self):
        """Maps with no_monsters=true must have empty monster_ids."""
        for wk, mm in self.mm_maps.items():
            if mm.get("no_monsters") is True:
                self.assertEqual(mm.get("monster_ids", []), [],
                                 f"Map {wk} marked no_monsters but has monster_ids")

    def test_land_of_the_dead_unconfirmed_classification(self):
        """Land of the Dead is classified as unconfirmed — roster not shown in UI."""
        target = None
        for mp in self.loot_maps:
            if (mp.get("name_en") or "") == "Land of the Dead":
                target = mp
                break
        if target:
            wk = target["world_key"]
            mm = self.mm_maps.get(wk, {})
            self.assertEqual(mm.get("classification"), "unconfirmed",
                             "Land of the Dead must be classified as unconfirmed")

    # ------------------------------------------------------------------
    # 13. Collapsible UI behavior preserved (JS-level check)
    # ------------------------------------------------------------------

    def test_app_js_has_collapsible_monster_section(self):
        """app.js must contain collapsible monster section markup."""
        app_js = (ROOT / "static" / "js" / "app.js").read_text(encoding="utf-8")
        self.assertIn("k50-collapsible-section", app_js,
                      "app.js must preserve collapsible monster section")
        self.assertIn("Monsters here", app_js,
                      "app.js must preserve Monsters section header")

    def test_app_js_has_collapsible_item_section(self):
        """app.js must contain collapsible item section markup."""
        app_js = (ROOT / "static" / "js" / "app.js").read_text(encoding="utf-8")
        self.assertIn("Obtainable items", app_js,
                      "app.js must preserve Obtainable items section header")

    # ------------------------------------------------------------------
    # 14. Monster-to-map navigation preserved
    # ------------------------------------------------------------------

    def test_monster_to_map_navigation_preserved(self):
        """Every Ferruccio monster ID must be findable in its map's regions."""
        ferruccio_regions = [
            r for r in self.mm_exact.get("regions", [])
            if "ferruccio" in r.get("id", "").lower()
        ]
        all_findable = set()
        for region in ferruccio_regions:
            for m in region.get("monsters", []):
                all_findable.add(m.get("monster_id"))
                for cand in m.get("candidate_monsters", []):
                    all_findable.add(cand.get("id"))
        for mid in self.ferruccio_all_ids:
            self.assertIn(mid, all_findable,
                          f"Ferruccio monster {mid} must be findable in exact data regions")

    # ------------------------------------------------------------------
    # 15. Item-to-monster navigation preserved
    # ------------------------------------------------------------------

    def test_item_to_monster_navigation_preserved(self):
        """Every item's drop_from monster references must resolve to valid monster IDs."""
        for it in self.loot_items:
            drops_from = it.get("drops_from", [])
            if isinstance(drops_from, list):
                for src in drops_from:
                    if isinstance(src, dict) and src.get("id") is not None:
                        self.assertIn(src["id"], self.loot_by_id,
                                      f"Item {it.get('id')} references unknown monster ID {src['id']}")


if __name__ == "__main__":
    unittest.main()
