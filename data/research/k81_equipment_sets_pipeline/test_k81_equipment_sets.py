#!/usr/bin/env python3
"""Focused tests for the K81 equipment sets pipeline and generated datasets.

Run from the project root:
    PYTHONDONTWRITEBYTECODE=1 python data/research/k81_equipment_sets_pipeline/test_k81_equipment_sets.py
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_k81_equipment_sets as builder  # noqa: E402
import build_k81_sets_web as web_builder  # noqa: E402

INPUT = HERE.parents[2] / "PatchTable_latest.bin"
COMMITTED_OUT = HERE / "outputs"
COMMITTED_WEB = HERE / "web" / "k81_equipment_sets_web.json"


class K81EquipmentSetsPipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out = Path(cls.tmp.name)
        cls.validation, cls.summary = builder.run(INPUT, cls.out, quiet=True)
        cls.data = json.loads(
            (cls.out / "k81_equipment_sets.json").read_text(encoding="utf-8")
        )
        cls.sets = {entry["set_index"]: entry for entry in cls.data["sets"]}
        cls.web = web_builder.build_payload(cls.out / "k81_equipment_sets.json")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_source_tables_and_offsets(self):
        src = self.validation["source"]
        self.assertEqual(src["bytes"], 53_619_518)
        self.assertEqual(src["sha256"], builder.REFERENCE_SHA256)
        self.assertTrue(src["matches_reference_sha256"])
        tables = self.validation["tables"]
        equip = tables["cItemEquipTable"]
        self.assertEqual(equip["header_offset"], 45_922_656)
        self.assertEqual(equip["records_start"], 45_922_660)
        self.assertEqual(equip["records_end"], 46_203_460)
        self.assertEqual(equip["record_stride"], 208)
        self.assertEqual(equip["header_count"], 1_350)
        self.assertEqual(equip["rows"], 1_350)
        self.assertTrue(equip["header_count_matches"])
        effects = tables["cItemSetEffectTable"]
        self.assertEqual(effects["header_offset"], 46_203_460)
        self.assertEqual(effects["records_start"], 46_203_464)
        self.assertEqual(effects["records_end"], 46_207_972)
        self.assertEqual(effects["record_stride"], 46)
        self.assertEqual(effects["header_count"], 98)
        self.assertEqual(effects["rows"], 98)
        self.assertEqual(effects["next_header_count"], 420)
        self.assertTrue(effects["header_count_matches"])
        item_table = tables["cItemBasicTable"]
        self.assertEqual(item_table["records_count"], 6_583)
        self.assertEqual(item_table["records_start"], 44_375_839)
        self.assertEqual(item_table["records_end"], 45_501_714)
        self.assertTrue(self.validation["all_checks_pass"])

    def test_counts(self):
        counts = self.validation["counts"]
        self.assertEqual(counts["equip_rows"], 1_350)
        self.assertEqual(counts["equip_rows_with_set"], 225)
        self.assertEqual(counts["equip_rows_without_set"], 1_125)
        self.assertEqual(counts["active_sets"], 28)
        self.assertEqual(counts["pieces_total_unique_names"], 113)
        self.assertEqual(counts["set_effect_rows"], 98)
        self.assertEqual(counts["active_set_effect_rows"], 59)
        self.assertEqual(counts["unattached_set_effect_ids"], 16)
        self.assertEqual(counts["unattached_set_effect_rows"], 39)
        self.assertEqual(counts["ability_types_used_all"], 31)
        self.assertEqual(counts["ability_effect_slots"], 111)
        self.assertEqual(counts["max_abilities_in_one_tier"], 3)
        self.assertEqual(counts["piece_count_histogram"], {
            "1": 4, "2": 3, "3": 10, "4": 3, "5": 1, "8": 7,
        })
        self.assertEqual(counts["ability_types_used_list"], [
            1, 2, 10, 13, 21, 22, 25, 29, 33, 37, 41, 45, 49, 50, 53, 54, 61,
            69, 70, 77, 81, 100, 104, 108, 110, 112, 116, 117, 118, 122, 193,
        ])
        self.assertEqual(len(self.data["sets"]), 28)
        self.assertEqual(len(self.data["unattached_set_effects"]), 16)

    def test_dead_set_sample(self):
        dead = self.sets[40_025]
        self.assertEqual(dead["label"], "Dead Set")
        self.assertEqual(dead["label_source"], "derived_common_words_from_member_names")
        self.assertEqual(dead["label_coverage"], 8)
        self.assertEqual(dead["piece_count"], 8)
        self.assertEqual(dead["equip_row_count"], 16)
        self.assertEqual(
            sorted(piece["name"] for piece in dead["pieces"]),
            sorted(builder.DEAD_SET_NAMES),
        )
        self.assertEqual(dead["bonus_keys"], [2, 4, 6])
        self.assertEqual(
            [bonus["effects"][0]["ability_type"] for bonus in dead["bonuses"]],
            [70, 118, 21],
        )
        self.assertEqual(
            [bonus["effects"][0]["ability_enum"] for bonus in dead["bonuses"]],
            ["PVP_ATK_IN_RATE", "PVP_DEF_IN_RATE", "ATK_IN"],
        )
        self.assertEqual(
            [bonus["effects"][0]["value"] for bonus in dead["bonuses"]],
            [4, 4, 7],
        )
        self.assertEqual(
            [bonus["label"] for bonus in dead["bonuses"]],
            [
                "2 Set - PvP Damage +4%",
                "4 Set - Receiving PvP Damage Resistance +4%",
                "6 Set - Attack Power +7",
            ],
        )
        self.assertTrue(all(bonus["reachable_by_unique_pieces"] for bonus in dead["bonuses"]))
        wrath = next(piece for piece in dead["pieces"] if piece["name"] == "Wrath of the Dead")
        self.assertEqual(wrath["item_ids"], [4010170006, 4010175006])
        self.assertEqual(wrath["primary_item_id"], 4010170006)
        self.assertEqual(wrath["category"], "Weapon")

    def test_set_grade_fields_and_histogram(self):
        expected_histogram = {
            "Normal": 1, "Magic": 3, "Rare": 10, "Epic": 9,
            "Legendary": 1, "Mythic": 3, "Elder": 1,
        }
        self.assertEqual(self.data["counts"]["set_rarity_histogram"], expected_histogram)
        self.assertEqual(self.validation["anomalies"]["set_rarity_histogram"], expected_histogram)
        self.assertEqual(self.validation["anomalies"]["sets_with_mixed_member_grades"], [])
        self.assertTrue(self.validation["checks"]["all_set_members_have_grade"])
        self.assertTrue(self.validation["checks"]["all_set_pieces_have_rarity"])
        self.assertTrue(self.validation["all_checks_pass"])
        for entry in self.data["sets"]:
            self.assertEqual(entry["member_grade_values"], [entry["grade_value"]])
            self.assertTrue(entry["rarity"])
            for piece in entry["pieces"]:
                self.assertEqual(piece["rarity"], entry["rarity"])
                self.assertEqual(piece["grade_value"], entry["grade_value"])
        dead = self.sets[40_025]
        self.assertEqual(dead["rarity"], "Epic")
        self.assertEqual(dead["grade_value"], 4)
        wrath = next(piece for piece in dead["pieces"] if piece["name"] == "Wrath of the Dead")
        self.assertEqual(wrath["rarity"], "Epic")
        self.assertEqual(wrath["grade_value"], 4)
        self.assertEqual(self.sets[40_001]["rarity"], "Normal")
        self.assertEqual(self.sets[40_001]["grade_value"], 1)
        self.assertEqual(self.sets[40_000]["rarity"], "Mythic")
        self.assertEqual(self.sets[40_000]["grade_value"], 6)
        self.assertEqual(self.sets[40_039]["rarity"], "Elder")
        self.assertEqual(self.sets[40_039]["grade_value"], 7)

    def test_anomalies_are_explicit(self):
        anomalies = self.validation["anomalies"]
        self.assertEqual(anomalies["piece_count_histogram"], {
            "1": 4, "2": 3, "3": 10, "4": 3, "5": 1, "8": 7,
        })
        self.assertEqual(
            {entry["set_index"] for entry in anomalies["tiers_above_unique_piece_count"]},
            {40_000, 40_014, 40_021, 40_037, 40_039},
        )
        self.assertEqual(
            {entry["set_index"] for entry in anomalies["single_piece_sets"]},
            {40_000, 40_014, 40_037, 40_039},
        )
        unattached_ids = [entry["set_index"] for entry in anomalies["unattached_set_effect_ids"]]
        self.assertEqual(len(unattached_ids), 16)
        self.assertEqual(unattached_ids, [
            40_015, 40_017, 40_027, 40_028, 40_029, 40_030, 40_031, 40_032,
            40_033, 40_034, 40_035, 40_036, 40_038, 40_040, 41_033, 41_036,
        ])
        non_standard = {
            entry["set_index"]: entry["bonus_keys"]
            for entry in anomalies["sets_with_bonus_keys_outside_2_4_6"]
        }
        self.assertEqual(non_standard[40_004], [2, 5])
        self.assertEqual(non_standard[40_006], [3])
        self.assertEqual(non_standard[40_039], [3, 6])
        self.assertNotIn(40_025, non_standard)
        self.assertNotIn(1040035, non_standard)
        missing_names = anomalies["equip_rows_missing_names"]
        self.assertEqual(missing_names["count"], 22)
        self.assertTrue(missing_names["all_have_no_set"])
        self.assertEqual(anomalies["labels_missing_hud_template_key"], [])

    def test_local_ui_templates(self):
        ui = self.data["labels"]["ui_strings"]
        self.assertEqual(ui["set_title"], "Set information")
        self.assertEqual(ui["set_effect_title"], "Set effect")
        self.assertEqual(ui["set_number_template"], "{0} Set -")
        self.assertEqual(ui["set_effect_desc_template"], "{0} {1}")
        self.assertEqual(ui["set_count_template"], "{0}/{1} set")
        for name in (
            "set_title_localized",
            "set_effect_title_localized",
            "set_number_template_localized",
            "set_effect_desc_template_localized",
            "set_count_template_localized",
        ):
            self.assertTrue(self.validation["checks"][name], name)
        dead = self.sets[40_025]
        for bonus in dead["bonuses"]:
            for effect in bonus["effects"]:
                self.assertEqual(effect["display_text_template_key"], "UI_POPUP_ITEM_SET_EFFECT_DESC")
                self.assertEqual(effect["display_text_template"], "{0} {1}")

    def test_committed_outputs_and_rebuild_are_identical(self):
        for name in (
            "k81_equipment_sets.json",
            "validation_k81_equipment_sets.json",
            "k81_equipment_sets.csv",
            "k81_equipment_set_pieces.csv",
            "k81_equipment_set_bonuses.csv",
        ):
            fresh = (self.out / name).read_bytes()
            committed = (COMMITTED_OUT / name).read_bytes()
            self.assertEqual(fresh, committed, f"committed output differs: {name}")
        committed_web = json.loads(COMMITTED_WEB.read_text(encoding="utf-8"))
        self.assertEqual(committed_web, self.web)
        expected_text = json.dumps(self.web, ensure_ascii=False, indent=2) + "\n"
        self.assertEqual(COMMITTED_WEB.read_text(encoding="utf-8"), expected_text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
