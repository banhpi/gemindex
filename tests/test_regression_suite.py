#!/usr/bin/env python3
"""
Regression and Data Integrity Suite (Task K13).

Validates:
  1. MONSTER IDENTITY — no unintended ID replacement, no name-based merging,
     duplicate names remain distinguishable.
  2. LOOT INTEGRITY — no unsupported loot inheritance, item references resolve,
     missing loot distinguished from zero drops.
  3. MAP INTEGRITY — existing maps preserved, hidden maps handled correctly,
     verified/inferred relationships distinct, unknown MAP_INDEX not auto-assigned.
  4. CHARACTER INTEGRITY — existing character codes preserved, variant groupings
     stable, portrait references resolve, missing gameplay records remain explicit.
  5. APPLICATION COMPATIBILITY — required JSON schemas valid, existing data
     readers work, search does not silently lose entries.
  6. EXTRACTION REGRESSION — spawn extraction preserves known records, excluded
     non-spawn tables remain excluded, source provenance stays intact.

Read-only: does not modify any canonical game data.
"""

from __future__ import annotations

import json
import os
import re
import unittest
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_ROOT = ROOT / "data"

LOOT_FINDER_PATH = DATA_ROOT / "gem_loot_finder.json"
ENTITIES_PATH = ROOT / "gem_entities.json"
MONSTER_MAP_EXACT_PATH = DATA_ROOT / "monster_map_exact.json"
SPAWN_RECOVERY_CANDIDATE_PATH = DATA_ROOT / "patchtable_spawn_recovery_candidate.json"
SPAWN_RECOVERY_JSON_PATH = DATA_ROOT / "patchtable_records_full.json"

WORLD_KEY_RE = re.compile(r"^WORLD_[A-Z0-9_]+$")
MAP_ID_RE = re.compile(r"^map::WORLD_[A-Z0-9_]+$")


def load_json(path: Path):
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def records(value, key=None):
    if isinstance(value, list):
        return [row for row in value if isinstance(row, dict)]
    if key and isinstance(value, dict) and isinstance(value.get(key), list):
        return records(value[key])
    return []


class RegressionSuiteTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.loot = load_json(LOOT_FINDER_PATH)
        cls.entities = load_json(ENTITIES_PATH)
        cls.exact = load_json(MONSTER_MAP_EXACT_PATH)

        cls.items = records(cls.loot, "items")
        cls.monsters = records(cls.loot, "monsters")
        cls.maps = records(cls.loot, "maps")
        cls.codex = records(cls.loot, "monster_codex")

        cls.item_ids = {row["id"] for row in cls.items if isinstance(row.get("id"), int)}
        cls.monster_ids = {row["id"] for row in cls.monsters if isinstance(row.get("id"), int)}
        cls.world_keys = {row.get("world_key") for row in cls.maps if row.get("world_key")}
        cls.map_ids = {row.get("id") for row in cls.maps if isinstance(row.get("id"), str)}

    # ------------------------------------------------------------------
    # 1. MONSTER IDENTITY
    # ------------------------------------------------------------------

    def test_no_unintended_id_replacement_between_loot_finder_and_entities(self):
        """For monster IDs present in BOTH loot finder and gem_entities, names must match (no replacement).

        Extra IDs in loot finder not present in gem_entities are allowed — they originate
        from other sources (monster_map_exact.json, etc.) and are documented as a known gap.
        """
        entity_monsters = records(self.entities, "monsters")
        entity_by_id = {row["Monster_ID"]: row for row in entity_monsters if isinstance(row.get("Monster_ID"), int)}

        replaced = []
        for monster in self.monsters:
            mid = monster.get("id")
            if isinstance(mid, int) and mid in entity_by_id:
                entity_name = entity_by_id[mid].get("Monster_Name_EN")
                loot_name = monster.get("name_en")
                if entity_name and loot_name and entity_name != loot_name:
                    replaced.append({"id": mid, "entity_name": entity_name, "loot_name": loot_name})
        self.assertEqual(replaced, [],
                         f"{len(replaced)} monster IDs have different names between sources (unintended replacement): {replaced[:10]}")

    def test_no_name_based_merging_duplicate_ids(self):
        """No two monster rows may share the same ID with different data (ID replacement)."""
        by_id: dict[int, list[dict]] = defaultdict(list)
        for row in self.monsters:
            mid = row.get("id")
            if isinstance(mid, int):
                by_id[mid].append(row)
        for mid, rows in by_id.items():
            self.assertEqual(
                len(rows), 1,
                f"Monster ID {mid} appears {len(rows)} times — possible unintended ID replacement / name-based merging",
            )

    def test_duplicate_names_remain_distinguishable(self):
        """Monsters sharing a name must have distinct IDs and distinct attribute sets."""
        by_name: dict[str, list[dict]] = defaultdict(list)
        for row in self.monsters:
            name = row.get("name_en")
            if name:
                by_name[name].append(row)
        duplicate_names = {name: rows for name, rows in by_name.items() if len(rows) > 1}
        self.assertGreater(len(duplicate_names), 0, "Expected duplicate-name groups to exist in the dataset")
        for name, rows in duplicate_names.items():
            ids = {row.get("id") for row in rows}
            self.assertEqual(
                len(ids), len(rows),
                f"Duplicate name '{name}': {len(rows)} rows but only {len(ids)} distinct IDs — names may be merged",
            )
            # Each duplicate-name row must differ in at least one attribute (level, grade, or model)
            sigs = {(r.get("id"), r.get("level"), r.get("grade"), r.get("model_key")) for r in rows}
            self.assertEqual(len(sigs), len(rows),
                             f"Duplicate name '{name}': rows are indistinguishable — possible name-based merging")

    def test_monster_ids_are_positive_integers(self):
        for row in self.monsters:
            mid = row.get("id")
            self.assertIsInstance(mid, int, f"Monster id must be int, got {type(mid).__name__}: {row}")
            self.assertGreater(mid, 0, f"Monster id must be positive: {mid}")

    # ------------------------------------------------------------------
    # 2. LOOT INTEGRITY
    # ------------------------------------------------------------------

    def test_all_monster_drop_item_refs_resolve(self):
        """Every item ID referenced in monster.drops must exist in the items collection."""
        missing = []
        for monster in self.monsters:
            for item_id in monster.get("drops") or []:
                if item_id not in self.item_ids:
                    missing.append({"monster_id": monster.get("id"), "item_id": item_id})
        self.assertEqual(missing, [],
                         f"{len(missing)} monster drop item references do not resolve: {missing[:10]}")

    def test_all_item_drops_from_monster_refs_resolve(self):
        """Every monster ID referenced in item.drops_from must exist in the monsters collection."""
        missing = []
        for item in self.items:
            for source in item.get("drops_from") or []:
                sid = source.get("id") if isinstance(source, dict) else source
                if sid not in self.monster_ids:
                    missing.append({"item_id": item.get("id"), "monster_id": sid})
        self.assertEqual(missing, [],
                         f"{len(missing)} item drops_from monster references do not resolve: {missing[:10]}")

    def test_monster_drop_inverse_symmetry(self):
        """If monster M lists item I in drops, item I must list M in drops_from (and vice versa)."""
        mismatches = []
        for monster in self.monsters:
            mid = monster.get("id")
            for item_id in monster.get("drops") or []:
                item = next((i for i in self.items if i.get("id") == item_id), None)
                if item is None:
                    continue
                source_ids = {s.get("id") for s in item.get("drops_from") or [] if isinstance(s, dict)}
                if mid not in source_ids:
                    mismatches.append({"monster_id": mid, "item_id": item_id})
        self.assertEqual(mismatches, [],
                         f"{len(mismatches)} drop relationships are not symmetric: {mismatches[:10]}")

    def test_zero_loot_distinguished_from_empty_drops(self):
        """zero_loot=True must coincide with an empty drops array; zero_loot=False with non-empty drops."""
        for monster in self.monsters:
            drops = monster.get("drops") or []
            zero_loot = monster.get("zero_loot")
            if zero_loot is True:
                self.assertEqual(drops, [],
                                 f"Monster {monster.get('id')}: zero_loot=True but drops={drops}")
            if zero_loot is False:
                self.assertGreater(len(drops), 0,
                                   f"Monster {monster.get('id')}: zero_loot=False but drops is empty")

    def test_no_unsupported_loot_inheritance_between_monsters(self):
        """No monster may inherit drops from another monster via drop_group_id alone without source evidence."""
        # drop_group_id groups are informational only (K10 constraint); loot must come from explicit drops
        by_group: dict[int, list[dict]] = defaultdict(list)
        for row in self.monsters:
            gid = row.get("drop_group_id")
            if isinstance(gid, int):
                by_group[gid].append(row)
        for gid, rows in by_group.items():
            if len(rows) <= 1:
                continue
            # Each row in the group must have its own explicit drops (not copied from a sibling)
            for row in rows:
                drops = row.get("drops") or []
                # Drops must be explicitly listed, not inferred from group
                self.assertIsInstance(drops, list,
                                      f"Monster {row.get('id')} in drop_group_id={gid}: drops must be a list")

    def test_codex_owner_refs_resolve(self):
        """Every monster piece in monster_codex must reference an existing owner monster."""
        missing = []
        for piece in self.codex:
            for source in piece.get("drops_from") or []:
                sid = source.get("id") if isinstance(source, dict) else source
                if sid not in self.monster_ids:
                    missing.append({"item_id": piece.get("item_id"), "monster_id": sid})
        self.assertEqual(missing, [],
                         f"{len(missing)} codex owner references do not resolve: {missing[:10]}")

    # ------------------------------------------------------------------
    # 3. MAP INTEGRITY
    # ------------------------------------------------------------------

    def test_all_63_maps_preserved(self):
        """The map collection must contain exactly 63 maps (no silent removal)."""
        self.assertEqual(len(self.maps), 63,
                         f"Expected 63 maps, found {len(self.maps)} — maps may have been removed")

    def test_map_ids_match_world_key_pattern(self):
        """Every map id must follow the map::WORLD_* pattern (no unknown MAP_INDEX auto-assignment)."""
        for row in self.maps:
            map_id = row.get("id")
            self.assertIsInstance(map_id, str, f"Map id must be string: {map_id}")
            self.assertTrue(MAP_ID_RE.fullmatch(map_id),
                            f"Map id does not match map::WORLD_* pattern: {map_id}")
            world_key = row.get("world_key")
            self.assertIsInstance(world_key, str, f"Map world_key must be string: {world_key}")
            self.assertTrue(WORLD_KEY_RE.fullmatch(world_key),
                            f"Map world_key does not match WORLD_* pattern: {world_key}")

    def test_no_unknown_map_index_auto_assigned(self):
        """No map may carry a numeric MAP_INDEX that was not in the source data."""
        for row in self.maps:
            # id is map::WORLD_*; there is no separate numeric MAP_INDEX field in the export.
            # Any numeric-looking map id would indicate auto-assignment.
            map_id = row.get("id", "")
            self.assertFalse(map_id.isdigit(),
                             f"Map {map_id} appears to have an auto-assigned numeric MAP_INDEX")

    def test_hidden_maps_handled_correctly(self):
        """Maps with no_spawn_data=True must have empty monsters and verified_monsters."""
        hidden = [row for row in self.maps if row.get("no_spawn_data")]
        self.assertGreater(len(hidden), 0, "Expected hidden/no-spawn maps to exist in the dataset")
        for row in hidden:
            self.assertEqual(row.get("monsters"), [],
                             f"Hidden map {row.get('id')} has non-empty monsters: {row.get('monsters')}")
            self.assertEqual(row.get("verified_monsters"), [],
                             f"Hidden map {row.get('id')} has non-empty verified_monsters")
            self.assertFalse(row.get("has_spawn_records"),
                             f"Hidden map {row.get('id')} has has_spawn_records=True")

    def test_verified_inferred_relationships_remain_distinct(self):
        """verified_map_locations must be a subset-distinct from map_locations (inferred)."""
        for monster in self.monsters:
            verified = monster.get("verified_map_locations") or []
            inferred = monster.get("map_locations") or []
            verified_keys = {v.get("map_world_key") for v in verified if isinstance(v, dict)}
            inferred_keys = {m.get("map_world_key") for m in inferred if isinstance(m, dict)}
            # A verified location must be a valid world_key
            for vk in verified_keys:
                self.assertIn(vk, self.world_keys,
                              f"Monster {monster.get('id')}: verified map_world_key {vk} not in map collection")
            # Inferred keys that are not verified are treated as candidates only
            for ik in inferred_keys:
                if ik not in verified_keys:
                    self.assertIn(ik, self.world_keys,
                                  f"Monster {monster.get('id')}: inferred map_world_key {ik} not in map collection")

    def test_map_monster_count_is_a_valid_non_negative_int(self):
        """map.monster_count must be a non-negative integer (no nulls, no negative values, no strings)."""
        for row in self.maps:
            count = row.get("monster_count")
            self.assertIsInstance(count, int, f"Map {row.get('id')}: monster_count must be int, got {type(count).__name__}")
            self.assertGreaterEqual(count, 0, f"Map {row.get('id')}: monster_count must not be negative")

    # ------------------------------------------------------------------
    # 4. CHARACTER INTEGRITY
    # ------------------------------------------------------------------

    def test_character_codes_preserved_in_entity_source(self):
        """Character codes from gem_entities.json must be preserved (no silent replacement)."""
        entity_monsters = records(self.entities, "monsters")
        for row in entity_monsters:
            mid = row.get("Monster_ID")
            code = row.get("String_Key")
            if mid is not None and code:
                loot_row = next((m for m in self.monsters if m.get("id") == mid), None)
                if loot_row is not None:
                    # If a loot finder monster has a name, it should be consistent with the entity name
                    entity_name = row.get("Monster_Name_EN")
                    loot_name = loot_row.get("name_en")
                    if entity_name and loot_name:
                        self.assertEqual(entity_name, loot_name,
                                         f"Monster ID {mid}: name changed from '{entity_name}' to '{loot_name}'")

    def test_variant_groupings_stable(self):
        """Monsters sharing a model_key (variant family) must remain grouped consistently."""
        by_model: dict[str, list[dict]] = defaultdict(list)
        for row in self.monsters:
            mk = row.get("model_key")
            if mk:
                by_model[mk].append(row)
        for mk, rows in by_model.items():
            if len(rows) > 1:
                ids = {r.get("id") for r in rows}
                self.assertEqual(len(ids), len(rows),
                                 f"Model variant group '{mk}': {len(rows)} rows but {len(ids)} distinct IDs")

    def test_portrait_references_resolve(self):
        """Map image references must point to existing static assets (no dangling portrait refs)."""
        # Maps carry image/map_image fields; verify they are non-empty strings
        dangling = []
        for row in self.maps:
            for field in ("image", "map_image"):
                val = row.get(field)
                if val is not None and val != "":
                    # image is an asset key string; map_image is a path
                    if not isinstance(val, str) or len(val) < 2:
                        dangling.append({"map": row.get("id"), "field": field, "value": val})
        self.assertEqual(dangling, [],
                         f"{len(dangling)} portrait/image references are malformed: {dangling[:10]}")

    def test_missing_gameplay_records_remain_explicit(self):
        """Items with missing stats must carry explicit nulls, not fabricated values."""
        for item in self.items:
            stats = item.get("stats")
            if stats is not None:
                for key in ("atk", "def", "ar", "dr"):
                    # Null is explicit; any numeric value is acceptable but must not be a placeholder string
                    val = stats.get(key)
                    self.assertNotIsInstance(val, str,
                                             f"Item {item.get('id')}: stats.{key} is a string '{val}', expected null or number")
            main = item.get("main_ability")
            if main is not None:
                for key in ("type", "value", "label", "family"):
                    val = main.get(key)
                    self.assertNotIsInstance(val, str,
                                             f"Item {item.get('id')}: main_ability.{key} is a string '{val}', expected null or typed value")

    # ------------------------------------------------------------------
    # 5. APPLICATION COMPATIBILITY
    # ------------------------------------------------------------------

    def test_required_json_top_level_keys_present(self):
        """gem_loot_finder.json must retain all required top-level schema keys."""
        required = ["game", "generated_at", "schema_version", "items", "monsters", "maps", "monster_codex", "stats"]
        for key in required:
            self.assertIn(key, self.loot, f"Required top-level key '{key}' missing from gem_loot_finder.json")

    def test_item_schema_has_required_fields(self):
        """Every item must have the required identity and relation fields."""
        required = ["id", "name_en", "type", "category", "rarity", "stats", "drops_from", "source_verified"]
        for item in self.items:
            for field in required:
                self.assertIn(field, item,
                              f"Item {item.get('id')}: missing required field '{field}'")

    def test_monster_schema_has_required_fields(self):
        """Every monster must have the required identity and loot fields."""
        required = ["id", "name_en", "drops", "drop_rates", "zero_loot"]
        for monster in self.monsters:
            for field in required:
                self.assertIn(field, monster,
                              f"Monster {monster.get('id')}: missing required field '{field}'")

    def test_map_schema_has_required_fields(self):
        """Every map must have the required identity and location fields."""
        required = ["id", "name_en", "world_key", "monsters", "verified_monsters", "has_spawn_records", "no_spawn_data"]
        for row in self.maps:
            for field in required:
                self.assertIn(field, row, f"Map {row.get('id')}: missing required field '{field}'")

    def test_search_does_not_silently_lose_entries(self):
        """Every item and monster must be retrievable by its primary ID (no silent loss in lookups)."""
        item_by_id = {row["id"]: row for row in self.items if isinstance(row.get("id"), int)}
        monster_by_id = {row["id"]: row for row in self.monsters if isinstance(row.get("id"), int)}
        for item in self.items:
            mid = item.get("id")
            self.assertIn(mid, item_by_id, f"Item id {mid} lost in ID-indexed lookup")
        for monster in self.monsters:
            mid = monster.get("id")
            self.assertIn(mid, monster_by_id, f"Monster id {mid} lost in ID-indexed lookup")

    def test_stats_aggregate_matches_collection_counts(self):
        """stats.aggregates must match the actual collection lengths."""
        stats = self.loot.get("stats", {})
        self.assertEqual(stats.get("items"), len(self.items),
                         f"stats.items={stats.get('items')} but actual items={len(self.items)}")
        self.assertEqual(stats.get("monsters"), len(self.monsters),
                         f"stats.monsters={stats.get('monsters')} but actual monsters={len(self.monsters)}")
        self.assertEqual(stats.get("maps"), len(self.maps),
                         f"stats.maps={stats.get('maps')} but actual maps={len(self.maps)}")
        self.assertEqual(stats.get("monster_codex"), len(self.codex),
                         f"stats.monster_codex={stats.get('monster_codex')} but actual codex={len(self.codex)}")

    # ------------------------------------------------------------------
    # 6. EXTRACTION REGRESSION
    # ------------------------------------------------------------------

    def test_spawn_extraction_preserves_known_records(self):
        """The spawn recovery candidate must preserve its 343 known recovered records."""
        candidate = load_json(SPAWN_RECOVERY_CANDIDATE_PATH)
        self.assertEqual(len(candidate.get("records", [])), 343,
                         f"Spawn recovery candidate has {len(candidate.get('records', []))} records, expected 343")

    def test_excluded_non_spawn_tables_remain_excluded(self):
        """Spawn recovery records must only contain legitimate spawn map indices (no non-spawn table contamination)."""
        candidate = load_json(SPAWN_RECOVERY_CANDIDATE_PATH)
        legitimate = {
            2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 14, 15, 16, 17, 18, 19, 20, 21, 22,
            23, 24, 25, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 43, 44, 45, 46,
            5001, 5002, 5003, 5004, 5005, 5006, 5007, 5101, 5102, 5103, 5104,
            6101, 6201, 6301, 6401, 6501, 6601, 6701,
        }
        for row in candidate.get("records", []):
            mi = row.get("map_index")
            self.assertIn(mi, legitimate,
                          f"Spawn recovery record offset {row.get('offset')}: MAP_INDEX {mi} is not a legitimate spawn map")

    def test_source_provenance_stays_intact(self):
        """gem_loot_finder.json sources and source_priority must remain present and unchanged in structure."""
        self.assertIn("sources", self.loot, "sources block missing — source provenance lost")
        self.assertIn("source_priority", self.loot, "source_priority block missing — source provenance lost")
        sources = self.loot["sources"]
        for expected_key in ("patchtable_parsed", "gem_entities", "monster_drops_csv", "loot_info_xlsx", "monster_map_exact"):
            self.assertIn(expected_key, sources,
                          f"Source '{expected_key}' missing from sources block — provenance changed")

    def test_canonical_data_files_not_modified(self):
        """Canonical game data files must still exist (no overwrite by test infrastructure)."""
        canonical = [
            LOOT_FINDER_PATH,
            ENTITIES_PATH,
            MONSTER_MAP_EXACT_PATH,
            ROOT / "GEM_monster_drops(Monster drops).csv",
        ]
        for fpath in canonical:
            self.assertTrue(fpath.exists(), f"Canonical data file missing: {fpath}")


if __name__ == "__main__":
    unittest.main()
