import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_character_asset_lookup as lookup


class CharacterAssetLookupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = lookup.build()

    def test_lookup_is_valid(self):
        if not all((ROOT / item["output_path"]).is_file() for item in self.result["assets"]):
            self.skipTest("character visual export images are local-only")
        self.assertTrue(self.result["validation"]["valid"])
        self.assertEqual(self.result["validation"]["errors"], [])

    def test_verified_pc_identity_has_no_fabricated_index(self):
        entries = [item for item in self.result["assets"] if item.get("category") == "characters"]
        self.assertEqual(len(entries), 173)
        self.assertTrue(all(item["identity_status"] == "VERIFIED" for item in entries))
        self.assertTrue(all(item["character_index"] is None for item in entries))

    def test_card_and_resource_ids_remain_unresolved(self):
        cards = [item for item in self.result["assets"] if item.get("category") == "cards"]
        stances = [item for item in self.result["assets"] if item.get("category") == "stances"]
        skills = [item for item in self.result["assets"] if item.get("category") == "skills"]
        self.assertEqual(len(cards), 141)
        self.assertTrue(all(item["character_index"] is None for item in cards))
        self.assertTrue(all(item["stance_index"] is None for item in stances))
        self.assertTrue(all(item["skill_index"] is None for item in skills))
        self.assertTrue(any(item["candidate_code"] == "EagleClaw" for item in stances))
        self.assertTrue(any(item["candidate_code"] == "Thrash" for item in skills))

    def test_required_lookup_maps_are_empty_until_numeric_rows_exist(self):
        self.assertEqual(self.result["character_index_to_artwork"], {})
        self.assertEqual(self.result["stance_index_to_icon"], {})
        self.assertEqual(self.result["skill_index_to_icon"], {})

    def test_manifest_paths_and_provenance_are_preserved(self):
        sample = self.result["assets"][0]
        self.assertFalse(Path(sample["output_path"]).is_absolute())
        if (ROOT / "data" / "character_visual_exports" / "characters").is_dir():
            self.assertTrue((ROOT / sample["output_path"]).is_file())
        self.assertTrue(sample["source_hash"])
        self.assertTrue(sample["source_container"])


if __name__ == "__main__":
    unittest.main()
