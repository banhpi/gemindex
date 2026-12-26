import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from monster_location_builder import (
    _aggregate,
    adapt_native_rows,
    coverage,
    make_record,
    validate_records,
)


def record(monster=1, world="WORLD_FIELD_01", **kwargs):
    return make_record(
        monster_index=monster,
        world_key=world,
        source={"kind": "test", "path": "synthetic-test"},
        confidence="HIGH",
        verification_status="VERIFIED",
        **kwargs,
    )


class MonsterLocationBuilderTests(unittest.TestCase):
    def test_one_monster_on_multiple_maps(self):
        monsters, maps, contradictions = _aggregate([record(world="A"), record(world="B")], {"A": {}, "B": {}})
        self.assertEqual(set(monsters["1"]["maps"]), {"A", "B"})
        self.assertFalse(contradictions)

    def test_multiple_monsters_on_one_map(self):
        _, maps, _ = _aggregate([record(1), record(2)], {"WORLD_FIELD_01": {}})
        self.assertEqual(set(maps["WORLD_FIELD_01"]["monsters"]), {"1", "2"})

    def test_verified_empty_town_is_explicit(self):
        result = coverage([], {"WORLD_TOWN_01": {}}, {1: {}}, verified_empty=["WORLD_TOWN_01"])
        self.assertEqual(result["map_status"]["WORLD_TOWN_01"], "VERIFIED_EMPTY")

    def test_zero_rows_without_declaration_are_unknown(self):
        result = coverage([], {"WORLD_FIELD_01": {}}, {1: {}})
        self.assertEqual(result["map_status"]["WORLD_FIELD_01"], "UNKNOWN")

    def test_boss_and_dungeon_metadata_are_preserved(self):
        boss = record(world="WORLD_BOSS_01", encounter_type="BOSS")
        dungeon = record(world="WORLD_DUNGEON_01", encounter_type="DUNGEON", spawn_conditions={"event": "open"})
        self.assertEqual(boss["encounter_type"], "BOSS")
        self.assertEqual(dungeon["spawn_conditions"], {"event": "open"})

    def test_native_adapter_preserves_composite_fields_and_row(self):
        rows = [{"MAP_INDEX": 7, "SPAWN_LIST_INDEX": 3, "DIVISION_INDEX": 2, "MONSTER_INDEX": 99, "x": 1.5, "y": 2, "z": 3}]
        result = adapt_native_rows(rows, "cMonsterSpawnListTable", source_path="native.json", content_version="build-x")
        self.assertEqual(result[0]["SPAWN_LIST_INDEX"], 3)
        self.assertEqual(result[0]["DIVISION_INDEX"], 2)
        self.assertEqual(result[0]["native_record"], rows[0])
        self.assertEqual(result[0]["position"], {"x": 1.5, "y": 2.0, "z": 3.0})

    def test_duplicate_evidence_is_retained(self):
        first = record()
        second = record()
        monster_maps, _, _ = _aggregate([first, second], {"WORLD_FIELD_01": {}})
        self.assertEqual(len(monster_maps["1"]["maps"]["WORLD_FIELD_01"]["evidence"]), 2)
        issues = validate_records([first, second], {"WORLD_FIELD_01": {}}, {1: {}})
        self.assertIn("duplicate_record_keys", issues)

    def test_contradictory_evidence_is_reported(self):
        negative = record(present=False)
        positive = record()
        _, _, contradictions = _aggregate([negative, positive], {"WORLD_FIELD_01": {}})
        self.assertEqual(len(contradictions), 1)

    def test_missing_map_and_monster_identifiers_are_not_hidden(self):
        broken = make_record(source={"kind": "test", "path": "synthetic-test"}, verification_status="VERIFIED", confidence="HIGH")
        issues = validate_records([broken], {}, {})
        self.assertIn("missing_monster_references", issues)
        self.assertIn("missing_map_references", issues)

    def test_unresolved_foreign_keys_are_reported(self):
        broken = record(monster=999, world="WORLD_MISSING")
        issues = validate_records([broken], {}, {1: {}})
        self.assertIn("unresolved_monster_references", issues)
        self.assertIn("unresolved_map_references", issues)

    def test_invalid_coordinates_are_reported(self):
        broken = record(position={"x": None, "y": 1, "z": 2})
        issues = validate_records([broken], {"WORLD_FIELD_01": {}}, {1: {}})
        self.assertIn("invalid_coordinates", issues)

    def test_screenshot_and_native_agreement_aggregates_both_sources(self):
        screenshot = record()
        native = adapt_native_rows([{"MONSTER_INDEX": 1, "WORLD_KEY": "WORLD_FIELD_01"}], "cMonsterSpawnTable", source_path="native.json")[0]
        monster_maps, _, contradictions = _aggregate([screenshot, native], {"WORLD_FIELD_01": {}})
        evidence = monster_maps["1"]["maps"]["WORLD_FIELD_01"]["evidence"]
        self.assertEqual({item["source"]["kind"] for item in evidence}, {"test", "native"})
        self.assertFalse(contradictions)


if __name__ == "__main__":
    unittest.main()
