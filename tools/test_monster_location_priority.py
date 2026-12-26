import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from monster_location_priority import rank_maps, rank_monsters


def locations(verified=(1,)):
    records = [{"MONSTER_INDEX": value, "WORLD_KEY": "WORLD_KNOWN", "present": True, "verification_status": "VERIFIED", "relationship_key": f"{value}|None|WORLD_KNOWN"} for value in verified]
    return {"records": records, "coverage": {"map_status": {"WORLD_KNOWN": "VERIFIED_POPULATED", "WORLD_UNKNOWN": "UNKNOWN"}}}


class MonsterLocationPriorityTests(unittest.TestCase):
    def test_unlocated_monsters_are_ranked_by_uncovered_items(self):
        canonical = {
            "monsters": [
                {"id": 1, "name_en": "Located", "grade": "Normal"},
                {"id": 2, "name_en": "Candidate", "grade": "Normal"},
                {"id": 3, "name_en": "Boss Candidate", "grade": "Field Boss"},
            ],
            "items": [
                {"id": 10, "rarity": "Normal", "drops_from": [{"id": 2}, {"id": 1}]},
                {"id": 11, "rarity": "Rare", "drops_from": [{"id": 2}]},
                {"id": 12, "rarity": "Normal", "drops_from": [{"id": 3}]},
            ],
        }
        ranked = rank_monsters(canonical, locations())
        by_id = {row["MONSTER_INDEX"]: row for row in ranked}
        self.assertEqual(by_id[2]["potential_coverage_improvement"], 1)
        self.assertEqual(by_id[2]["items_already_partially_covered"], [10])
        self.assertEqual(by_id[2]["items_with_no_other_located_source"], [11])
        self.assertTrue(by_id[3]["boss_classification"]["is_boss"])

    def test_located_monsters_are_excluded(self):
        canonical = {"monsters": [{"id": 1, "grade": "Normal"}], "items": []}
        self.assertEqual(rank_monsters(canonical, locations()), [])

    def test_unknown_map_classification_uses_only_supported_key_tokens(self):
        canonical = {"maps": [
            {"world_key": "WORLD_TESTDUNGEON_01", "name_en": "Dungeon", "has_spawn_records": True, "monster_count": 3},
            {"world_key": "WORLD_SECRET_01", "name_en": "Secret", "has_spawn_records": False, "monster_count": 0},
        ]}
        result = rank_maps(canonical, {"coverage": {"map_status": {"WORLD_TESTDUNGEON_01": "UNKNOWN", "WORLD_SECRET_01": "UNKNOWN"}}})
        by_key = {row["WORLD_KEY"]: row for row in result}
        self.assertEqual(by_key["WORLD_TESTDUNGEON_01"]["category"], "DUNGEON")
        self.assertEqual(by_key["WORLD_SECRET_01"]["category"], "UNKNOWN")

    def test_unknown_is_not_verified_empty(self):
        canonical = {"maps": [{"world_key": "WORLD_SECRET_01", "has_spawn_records": False, "no_spawn_data": True, "monster_count": 0}]}
        result = rank_maps(canonical, {"coverage": {"map_status": {"WORLD_SECRET_01": "UNKNOWN"}}})
        self.assertEqual(result[0]["coverage_status"], "UNKNOWN")
        self.assertTrue(result[0]["caution"].startswith("Unknown does not mean empty"))


if __name__ == "__main__":
    unittest.main()
