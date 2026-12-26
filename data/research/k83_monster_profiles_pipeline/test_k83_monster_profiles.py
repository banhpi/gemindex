#!/usr/bin/env python3
"""Focused tests for the K83 monster profiles + item/equipment audit pipeline.

Run from the project root:
    PYTHONDONTWRITEBYTECODE=1 python data/research/k83_monster_profiles_pipeline/test_k83_monster_profiles.py
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_k83_monster_profiles as builder  # noqa: E402
import build_k83_web as web_builder  # noqa: E402

INPUT = HERE.parents[2] / "PatchTable_latest.bin"
COMMITTED_OUT = HERE / "outputs"
COMMITTED_WEB = HERE / "web" / "k83_monster_profiles_web.json"
COMMITTED_FILES = (
    "k83_monster_profiles.json",
    "k83_monster_profiles_validation.json",
    "k83_item_audit.json",
    "k83_equipment_audit.json",
    "k83_monster_stats.csv",
    "k83_item_descriptions.csv",
)


class K83MonsterProfilesPipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out = Path(cls.tmp.name)
        cls.monsters, cls.validation, cls.items, cls.equipment = builder.run(
            INPUT, cls.out, quiet=True
        )
        cls.profiles = cls.monsters["profiles"]
        cls.web = web_builder.build_payload(cls.out)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_committed_outputs_are_reproducible(self):
        for name in COMMITTED_FILES:
            with self.subTest(file=name):
                self.assertEqual(
                    (self.out / name).read_bytes(),
                    (COMMITTED_OUT / name).read_bytes(),
                    f"{name} differs from a fresh build",
                )
        fresh_web = json.dumps(self.web, ensure_ascii=False, indent=2) + "\n"
        self.assertEqual(fresh_web.encode("utf-8"), COMMITTED_WEB.read_bytes())

    def test_source_tables_and_offsets(self):
        src = self.monsters["source"]
        self.assertEqual(src["bytes"], 53_619_518)
        self.assertEqual(src["sha256"], builder.REFERENCE_SHA256)
        self.assertTrue(src["matches_reference_sha256"])
        mt = self.monsters["tables"]["cMonsterBasicTable"]
        self.assertEqual(mt["header_offset"], 41_748_552)
        self.assertEqual(mt["records_start"], 41_748_556)
        self.assertEqual(mt["header_count"], 1298)
        self.assertEqual(mt["rows"], 1298)
        self.assertEqual(mt["unique_monster_indexes"], 1298)
        ai = self.monsters["tables"]["cAICommonTable"]
        self.assertEqual(ai["header_offset"], 42_528_960)
        self.assertEqual(ai["records_start"], 42_528_964)
        self.assertEqual(ai["record_stride"], 20)
        self.assertEqual(ai["header_count"], 41)
        self.assertEqual(ai["rows"], 41)
        self.assertEqual(ai["records_end"], 42_529_784)
        self.assertTrue(ai["all_monster_rows_linked"])
        it = self.items["tables"]["cItemBasicTable"]
        self.assertEqual(it["header_offset"], 44_375_835)
        self.assertEqual(it["records_start"], 44_375_839)
        self.assertEqual(it["header_count"], 6583)
        self.assertEqual(it["rows"], 6583)
        self.assertEqual(it["records_end"], 45_501_714)
        self.assertEqual(it["unique_item_indexes"], 6583)
        self.assertTrue(self.validation["all_checks_pass"])

    def test_ai_table_and_behaviour_counts(self):
        ai = self.monsters["tables"]["cAICommonTable"]
        self.assertEqual(ai["used_ai_common_indexes"], [
            1, 2, 3, 4, 5, 6, 7, 9, 13, 14, 15, 16, 17, 19, 20, 22, 23, 24, 25, 26,
            29, 30, 31, 32, 33,
        ])
        self.assertEqual(ai["unreferenced_ai_common_indexes"], [8, 10, 11, 12, 18, 21, 27, 28, 34, 35, 36, 37, 38, 39, 40, 41])
        counts = self.monsters["counts"]
        self.assertEqual(counts["aggressive_count"], 618)
        self.assertEqual(counts["non_aggressive_count"], 680)
        self.assertEqual(counts["unknown_behaviour_count"], 0)
        self.assertEqual(counts["attack_types"], {"Magic": 232, "Melee": 921, "Range": 145})
        self.assertEqual(counts["grades"], {
            "Boss Instance": 72, "Elite": 233, "Field Boss": 18, "Normal": 975,
        })
        self.assertEqual(counts["behaviour_tags"], {"aggressive": 618, "non_aggressive": 680})

    def test_wolf_muertos_chief_and_hound_profiles(self):
        wolf = self.profiles["10116"]
        self.assertEqual(wolf["name_en"], "Wolf")
        self.assertEqual(wolf["level"], 1)
        self.assertEqual(wolf["grade"]["label"], "Normal")
        self.assertEqual(wolf["attack_type"]["label"], "Melee")
        self.assertEqual(wolf["behaviour"]["ai_common_index"], 4)
        self.assertEqual(wolf["behaviour"]["aggressive_type"], 1)
        self.assertEqual(wolf["behaviour"]["aggressive_label"], "Non-aggressive")
        self.assertEqual(wolf["behaviour"]["battle_end_range"], 25)
        self.assertEqual(wolf["behaviour"]["aggro_member_count"], 3)
        stats = wolf["stats"]
        self.assertEqual(
            (stats["max_hp"], stats["atk"], stats["def"], stats["exp"], stats["hit"], stats["eva"]),
            (26, 2, 0, 82, 34, 1),
        )
        self.assertEqual((stats["aggro_range"], stats["sight_range"]), (8.0, 8.0))
        self.assertEqual((stats["walk_speed"], stats["run_speed"], stats["attack_speed"]), (2.0, 8.0, 1.1))
        self.assertEqual(wolf["description_status"], "name_duplicate")
        self.assertIsNone(wolf["description"])

        muertos = self.profiles["220022"]
        self.assertEqual(muertos["name_en"], "Muertos Chief")
        self.assertEqual(muertos["level"], 90)
        self.assertEqual(muertos["grade"]["label"], "Field Boss")
        self.assertEqual(muertos["attack_type"]["label"], "Magic")
        self.assertEqual(muertos["behaviour"]["ai_common_index"], 1)
        self.assertEqual(muertos["behaviour"]["aggressive_type"], 1)
        ms = muertos["stats"]
        self.assertEqual(
            (ms["max_hp"], ms["atk"], ms["def"], ms["exp"], ms["hit"], ms["eva"], ms["cri"]),
            (21075840, 463, 69, 5989, 210, 139, 375),
        )
        self.assertEqual(ms["mez_immunity"], 4087)
        self.assertEqual((ms["aggro_range"], ms["sight_range"]), (50.0, 50.0))

        hound = self.profiles["210015"]
        self.assertEqual(hound["name_en"], "Inferno Hound")
        self.assertEqual(hound["level"], 18)
        self.assertEqual(hound["grade"]["label"], "Elite")
        self.assertEqual(hound["stats"]["max_hp"], 11662)
        self.assertEqual(hound["stats"]["atk"], 49)
        self.assertEqual(hound["stats"]["exp"], 0)

        sandbag = self.profiles["250002"]
        self.assertEqual(sandbag["behaviour"]["ai_common_index"], 19)
        self.assertEqual(sandbag["behaviour"]["aggressive_type"], 1)
        self.assertIsNone(sandbag["description"])

    def test_dedicated_boss_descriptions_are_directly_linked(self):
        links = self.monsters["tables"]["monster_description_links"]
        self.assertEqual(links["pairs_found"], 4)
        self.assertEqual(
            [(p["name_key"], p["desc_key"]) for p in links["pairs"]],
            [
                ("MONSTER_NAME_177", "MONSTER_DESC_INFINITO_TEMPEST"),
                ("MONSTER_NAME_178", "MONSTER_DESC_INFINITO_GOLDGARAS"),
                ("MONSTER_NAME_184", "MONSTER_DESC_INFINITO_ABYSSGLOOM"),
                ("MONSTER_NAME_185", "MONSTER_DESC_INFINITO_ABYSS"),
            ],
        )
        self.assertEqual(links["linked_native_monster_rows"], 20)
        abyss = self.profiles["240016"]
        self.assertEqual(abyss["description_status"], "linked_lore_description")
        self.assertIn("Abyss, the incarnation of hell", abyss["description"])
        self.assertEqual(abyss["description_source"]["desc_key"], "MONSTER_DESC_INFINITO_ABYSS")
        tempest = self.profiles["240001"]
        self.assertIn("Swirling despair, The Tempest", tempest["description"])
        unlinked = self.monsters["description_links"]["unlinked_lore_keys"]
        self.assertEqual(len(unlinked), 6)
        by_key = {entry["key"]: entry for entry in unlinked}
        dilos = by_key["MONSTER_DESC_INFINITO_DILOSLATEMN"]
        self.assertEqual(
            dilos["candidate_monster_ids"], [10068, 10087, 10088, 10089, 10090, 10161, 250102]
        )
        self.assertIsNone(dilos["linked_to_name_key"])
        self.assertIn("not a verified description link", dilos["candidate_note"])
        for key in (
            "MONSTER_DESC_INFINITO_LAVALEAF",
            "MONSTER_DESC_INFINITO_MEDUSA",
            "MONSTER_DESC_INFINITO_MUFASAR",
            "MONSTER_DESC_INFINITO_NECROBUS",
            "MONSTER_DESC_INFINITO_NOVIA",
        ):
            self.assertEqual(by_key[key]["candidate_monster_ids"], [], key)

    def test_monster_dataset_coverage_and_descriptions(self):
        counts = self.monsters["counts"]
        self.assertEqual(counts["native_monster_rows"], 1298)
        self.assertEqual(counts["dataset_monsters"], 1303)
        self.assertEqual(counts["dataset_monsters_with_profile"], 1204)
        self.assertEqual(counts["dataset_monsters_missing_profile"], 99)
        self.assertEqual(counts["native_rows_not_in_dataset"], 94)
        self.assertEqual(counts["dataset_level_mismatches"], 0)
        self.assertEqual(counts["dataset_grade_mismatches"], 320)
        self.assertEqual(self.monsters["counts"]["description_status"], {
            "linked_lore_description": 20,
            "missing_text": 92,
            "name_alias": 7,
            "name_duplicate": 1179,
        })
        self.assertNotIn("10427", self.profiles)
        self.assertIn(10427, counts["dataset_missing_profile_ids_sample"])

    def test_item_audit(self):
        counts = self.items["counts"]
        self.assertEqual(counts["dataset_items"], 1105)
        self.assertEqual(counts["in_item_basic_table"], 760)
        self.assertEqual(counts["missing_item_basic_table"], 345)
        self.assertEqual(counts["description_status"], {
            "description_en": 375,
            "description_is_name_key": 300,
            "description_key_no_english": 85,
            "missing_item_table_row": 345,
        })
        self.assertEqual(counts["by_type"]["Equipment"], {
            "description_en": 324,
            "description_key_no_english": 52,
            "missing_item_table_row": 126,
        })
        self.assertEqual(counts["all_item_table_rows"], 6583)
        self.assertEqual(counts["all_item_table_description_status"], {
            "description_en": 2655,
            "description_is_name_key": 454,
            "description_key_no_english": 2722,
            "other_key_no_english": 752,
        })
        self.assertEqual(counts["items_with_placeholder_tokens"], 2)
        tlv = self.items["tables"]["tlv"]
        self.assertEqual(tlv["item_name_keys"], 4831)
        self.assertEqual(tlv["item_desc_keys"], 3193)
        self.assertEqual(tlv["item_desc_keys_with_english"], 3142)

        potion = self.items["items"]["4020110001"]
        self.assertEqual(potion["description_status"], "description_en")
        self.assertEqual(potion["description"], "Medication that slightly recovers the team’s HP")
        light_sword = self.items["items"]["4010110001"]
        self.assertEqual(light_sword["description_status"], "description_key_no_english")
        self.assertIsNone(light_sword["description"])
        hornet = self.items["items"]["4070710002"]
        self.assertEqual(hornet["description_status"], "description_is_name_key")
        glass = self.items["items"]["4010910003"]
        self.assertEqual(glass["description_status"], "missing_item_table_row")
        rootbeer = self.items["items"]["4020510003"]
        self.assertEqual(rootbeer["description_status"], "description_en")
        self.assertEqual(rootbeer["placeholder_tokens"], ["{0}"])

    def test_equipment_audit(self):
        counts = self.equipment["counts"]
        self.assertEqual(counts["dataset_equipment_items"], 502)
        self.assertEqual(counts["with_k82_row"], 376)
        self.assertEqual(counts["without_k82_row"], 126)
        self.assertEqual(counts["without_k82_row_by_category"], {
            "Armor": 16, "Artifact": 10, "Belt": 16, "Earring": 13, "Glove": 15,
            "Necklace": 14, "Ring": 13, "Shoes": 12, "Weapon": 17,
        })
        self.assertEqual(counts["description_status"], {
            "description_en": 324,
            "description_key_no_english": 52,
            "missing_item_table_row": 126,
        })
        self.assertTrue(counts["all_dataset_equipment_legacy_stats_null"])
        self.assertEqual(counts["legacy_stats_nonnull"], {"atk": 0, "def": 0, "ar": 0, "dr": 0})
        self.assertEqual(counts["k82_equip_rows"], 1350)
        self.assertEqual(counts["k82_named_equip_rows"], 1328)
        self.assertEqual(counts["k82_unnamed_equip_rows"], 22)
        self.assertEqual(counts["k82_equip_rows_not_in_dataset"], 974)
        self.assertEqual(counts["sets_count"], 28)
        self.assertEqual(counts["set_pieces_total"], 113)
        self.assertEqual(counts["set_pieces_with_dataset_item"], 79)
        self.assertEqual(counts["set_pieces_without_dataset_item"], 34)
        self.assertEqual(counts["set_effect_rows"], 98)
        self.assertEqual(counts["active_set_effect_rows"], 59)
        self.assertEqual(counts["unattached_set_effect_ids"], 16)
        self.assertEqual(counts["unattached_set_effect_rows"], 39)
        self.assertEqual(counts["rows_with_duplicate_minor_types"], 10)
        self.assertEqual(counts["rows_with_unusual_main_value"], 4)
        self.assertEqual(counts["rows_with_different_set_variant_stats"], 5)
        self.assertEqual(counts["rows_with_enchant_raw_link"], 763)
        self.assertEqual(counts["rows_with_exclusive_option_raw_link"], 38)
        missing = self.equipment["missing_equipment"]
        self.assertEqual(len(missing), 126)
        self.assertIn(4010910003, [row["item_id"] for row in missing])
        sample = self.equipment["samples"]["tyrant_crossbow_4010140002"]
        self.assertEqual(sample["base_stat_lines"], [
            "Attack Power 66", "Critical Damage +8%", "Evasion +10",
        ])
        self.assertEqual(sample["description_status"], "description_en")

    def test_web_export_is_compact_and_marked_validated(self):
        self.assertEqual(self.web["schema"], "k83.monster_profiles.web.v1")
        self.assertTrue(self.web["validated"])
        self.assertEqual(len(self.web["profiles"]), 1298)
        self.assertEqual(len(self.web["items"]), 1105)
        self.assertEqual(self.web["counts"]["aggressive"], 618)
        self.assertEqual(self.web["counts"]["non_aggressive"], 680)
        wolf = self.web["profiles"]["10116"]
        self.assertEqual(wolf["behaviour"]["aggressive_tag"], "non_aggressive")
        self.assertEqual(wolf["stats"]["max_hp"], 26)
        abyss = self.web["profiles"]["240016"]
        self.assertEqual(abyss["behaviour"]["aggressive_tag"], "aggressive")
        self.assertIn("Abyss, the incarnation of hell", abyss["description"])
        self.assertNotIn("flags", wolf)
        self.assertNotIn("skills", wolf)
        self.assertEqual(self.web["items"]["4020110001"]["description_status"], "description_en")
        self.assertEqual(self.web["items"]["4010910003"]["description_status"], "missing_item_table_row")
        self.assertNotIn("behaviour_legend", self.web)
        self.assertNotIn("equipment_audit_summary", self.web)
        self.assertNotIn("samples", self.web)
        self.assertNotIn("monster_code", wolf)
        self.assertNotIn("strings_end_offset", wolf["source"])
        self.assertNotIn("name_en", self.web["items"]["4020110001"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
