#!/usr/bin/env python3
"""Focused tests for the K82 equipment base stats pipeline and generated datasets.

Run from the project root:
    PYTHONDONTWRITEBYTECODE=1 python data/research/k82_equipment_base_stats_pipeline/test_k82_equipment_base_stats.py
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_k82_equipment_base_stats as builder  # noqa: E402
import build_k82_base_stats_web as web_builder  # noqa: E402

INPUT = HERE.parents[2] / "PatchTable_latest.bin"
COMMITTED_OUT = HERE / "outputs"
COMMITTED_WEB = HERE / "web" / "k82_equipment_base_stats_web.json"


class K82EquipmentBaseStatsPipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out = Path(cls.tmp.name)
        cls.validation, cls.data = builder.run(INPUT, cls.out, quiet=True)
        cls.rows = cls.data["rows"]
        cls.rows_by_id = {row["item_index"]: row for row in cls.rows}
        cls.sets = {entry["set_index"]: entry for entry in cls.data["set_base_stats"]}
        cls.web = web_builder.build_payload(cls.out / "k82_equipment_base_stats.json")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_source_tables_and_offsets(self):
        src = self.validation["source"]
        self.assertEqual(src["bytes"], 53_619_518)
        self.assertEqual(src["sha256"], builder.REFERENCE_SHA256)
        self.assertTrue(src["matches_reference_sha256"])
        equip = self.validation["tables"]["cItemEquipTable"]
        self.assertEqual(equip["header_offset"], 45_922_656)
        self.assertEqual(equip["records_start"], 45_922_660)
        self.assertEqual(equip["records_end"], 46_203_460)
        self.assertEqual(equip["record_stride"], 208)
        self.assertEqual(equip["header_count"], 1350)
        self.assertEqual(equip["rows"], 1350)
        self.assertEqual(equip["next_header_count"], 98)
        self.assertTrue(equip["header_count_matches"])
        self.assertTrue(self.validation["all_checks_pass"])

    def test_counts(self):
        counts = self.validation["counts"]
        self.assertEqual(counts["equip_rows"], 1350)
        self.assertEqual(counts["named_equip_rows"], 1328)
        self.assertEqual(counts["unnamed_equip_rows"], 22)
        self.assertEqual(counts["equip_rows_with_set"], 225)
        self.assertEqual(counts["equip_rows_without_set"], 1125)
        self.assertEqual(counts["main_stat_lines"], 1350)
        self.assertEqual(counts["minor_stat_lines"], 1979)
        self.assertEqual(counts["total_base_stat_lines"], 3329)
        self.assertEqual(counts["minor_slot_populated_histogram"], {
            "0": 233, "1": 444, "2": 535, "3": 91, "4": 43, "5": 4,
        })
        self.assertEqual(counts["main_ability_types_used"], 12)
        self.assertEqual(counts["minor_ability_types_used"], 66)
        self.assertEqual(counts["ability_types_used_all"], 70)
        self.assertEqual(counts["minor_random_count_histogram"], {"0": 1350})
        self.assertEqual(counts["rows_with_fixed_minor_ranges"], 1350)
        self.assertEqual(counts["minor_range_lines"], 0)
        self.assertEqual(counts["rows_with_duplicate_minor_types"], 10)
        self.assertEqual(counts["rows_with_unusual_main_value"], 4)
        self.assertEqual(counts["rows_with_item_ability_index_01"], 0)
        self.assertEqual(counts["rows_with_skill_index"], 0)
        self.assertEqual(counts["sets_count"], 28)
        self.assertEqual(counts["set_pieces_total"], 113)
        self.assertEqual(counts["set_piece_rows_total"], 225)
        self.assertEqual(counts["set_pieces_with_base_stats"], 113)
        self.assertEqual(counts["set_pieces_with_different_variants"], 5)
        self.assertEqual(counts["set_pieces_single_row"], 1)
        expected_join = {
            "dataset_item_count": 1105,
            "matched_equip_rows": 376,
            "matched_set_rows": 79,
            "matched_non_set_rows": 297,
            "matched_unique_names": 376,
            "set_rows_not_in_dataset": 146,
            "equip_rows_not_in_dataset": 974,
        }
        for key, value in expected_join.items():
            self.assertEqual(counts["dataset_join"][key], value, key)
        self.assertEqual(counts["label_coverage"], {
            "ability_types_used": 70,
            "equip_label_found": 69,
            "equip_label_valid": 68,
            "hud_template_found": 69,
            "family_label_found": 60,
            "display_labels_resolved": 70,
        })

    def test_screenshot_samples_match(self):
        wrath = self.data["samples"]["wrath_of_the_dead"]
        self.assertTrue(wrath["matches_screenshot_lines"])
        self.assertTrue(wrath["variant_stats_identical"])
        self.assertEqual(wrath["primary"]["base_stat_lines"], [
            "Attack Power 68", "Fire Damage +10%", "Cooldown -2%",
        ])
        self.assertEqual(wrath["variant"]["base_stat_lines"], [
            "Attack Power 68", "Fire Damage +10%", "Cooldown -2%",
        ])
        tyrant = self.data["samples"]["tyrant_crossbow"]
        self.assertTrue(tyrant["matches_screenshot_lines"])
        self.assertTrue(tyrant["variant_stats_identical"])
        self.assertEqual(tyrant["primary"]["base_stat_lines"], [
            "Attack Power 66", "Critical Damage +8%", "Evasion +10",
        ])
        self.assertEqual(tyrant["variant"]["base_stat_lines"], [
            "Attack Power 66", "Critical Damage +8%", "Evasion +10",
        ])
        self.assertEqual(self.rows_by_id[4010140002]["set_index"], 0)

    def test_dead_set_all_eight_piece_lines(self):
        dead = self.data["samples"]["dead_set_40025"]
        self.assertTrue(dead["matches_expected_lines"])
        self.assertEqual(dead["piece_lines"], builder.DEAD_SET_EXPECTED_LINES)
        self.assertEqual(len(dead["piece_lines"]), 8)
        dead_set = self.sets[40_025]
        self.assertEqual(dead_set["label"], "Dead Set")
        self.assertEqual(len(dead_set["pieces"]), 8)
        self.assertTrue(all(piece["variant_stats_identical"] for piece in dead_set["pieces"]))

    def test_main_and_minor_formatting(self):
        self.assertEqual(self.rows_by_id[4010170006]["base_stat_lines"], [
            "Attack Power 68", "Fire Damage +10%", "Cooldown -2%",
        ])
        ivory = self.rows_by_id[4011010004]
        self.assertEqual(ivory["base_stat_lines"], ["Critical 1%", "Attack Speed +5%"])
        satchel = self.rows_by_id[4011010007]
        self.assertEqual(satchel["base_stat_lines"], ["Critical Damage 1%", "Attack Speed +5%"])
        lion = self.rows_by_id[4011260001]
        self.assertEqual(lion["main_stat"]["display_text"], "Melee Attack Power 1%")
        arcane = self.rows_by_id[4011110001]
        self.assertEqual(arcane["base_stat_lines"], ["Skill Damage 20"])
        memory = self.rows_by_id[4010770006]
        self.assertEqual(memory["base_stat_lines"], [
            "Max HP 240", "Status Effect Chance +3%", "HP Potion Recovery Increase +7%",
        ])
        hp_line = memory["minor_stats"][1]
        self.assertEqual(hp_line["ability_type"], 134)
        self.assertEqual(hp_line["label"], "HP Potion Recovery Increase")
        self.assertEqual(hp_line["label_source"], "ui_family_label")
        self.assertTrue(hp_line["percent"])
        self.assertEqual(hp_line["percent_source"], "enum_rate_suffix_fallback")

    def test_variant_differences_are_explicit(self):
        diffs = self.validation["anomalies"]["set_pieces_with_different_variant_stats"]
        self.assertEqual(len(diffs), 5)
        ancient = next(
            piece for piece in self.sets[40009]["pieces"]
            if piece["name"] == "Ancient Ruler's Plate"
        )
        self.assertFalse(ancient["variant_stats_identical"])
        self.assertTrue(ancient["stat_variants_differ"])
        self.assertEqual(len(ancient["stat_variants"]), 2)
        lines = [variant["base_stat_lines"] for variant in ancient["stat_variants"]]
        self.assertNotEqual(lines[0], lines[1])
        self.assertEqual(lines[0][0], "Defense Power 63")
        self.assertIn("Max HP +69", lines[0])
        self.assertIn("Max HP +69", lines[1])
        names = {d["name"] for d in diffs}
        self.assertEqual(names, {
            "Ancient Ruler's Plate", "Basket Hilt Coat", "Consolidar Magic Gloves",
            "Bahamar Gloves", "Clarcana Boots",
        })

    def test_anomalies_and_label_fallbacks(self):
        anomalies = self.validation["anomalies"]
        self.assertEqual(anomalies["missing_equip_label_codes"], [134])
        self.assertEqual(anomalies["invalid_equip_label_codes"], [158])
        self.assertEqual(anomalies["missing_hud_template_codes"], [134])
        fallback_codes = {entry["ability_type"] for entry in anomalies["documented_label_fallbacks"]}
        self.assertEqual(fallback_codes, {134, 158})
        self.assertEqual(len(anomalies["unusual_main_values"]), 4)
        outlier_ids = {entry["item_index"] for entry in anomalies["unusual_main_values"]}
        self.assertEqual(outlier_ids, {4010119015, 4010160006, 4010260002, 4010360002})
        self.assertEqual(len(anomalies["rows_with_duplicate_minor_types"]), 10)
        self.assertEqual(anomalies["minor_range_lines"], [])
        self.assertTrue(anomalies["unnamed_equip_rows"]["all_have_no_set"])
        self.assertEqual(anomalies["unnamed_equip_rows"]["count"], 22)
        eva = anomalies["verified_short_label_overrides"]
        self.assertEqual(len(eva), 1)
        self.assertEqual(eva[0]["ability_enum"], "EVA_IN")
        self.assertEqual(eva[0]["selected_label"], "Evasion")
        self.assertEqual(eva[0]["local_hud_equip_label"], "Chance of Evasion")
        self.assertIn("Tyrant Crossbow", eva[0]["provenance"])
        pvp = self.rows_by_id[4011050004]["minor_stats"][2]
        self.assertEqual(pvp["label"], "PVP Skill Damage Resistance")
        self.assertEqual(pvp["display_text"], "PVP Skill Damage Resistance +15%")
        self.assertEqual(pvp["label_source"], "hud_prefix")

    def test_zero_width_name_normalization_documented(self):
        entries = builder.parse_tlv_localized(INPUT.read_bytes())
        for item_id in (4010820010, 4010825010):
            row = self.rows_by_id[item_id]
            self.assertEqual(row["name"], "High Quality RubyRing")
            raw_values = entries.get(row["name_key"], [])
            chosen = next(
                raw_values[index]
                for index in builder.LOCALE_PRIORITY
                if index < len(raw_values) and raw_values[index]
            )
            self.assertIn("\u200b", chosen)
            self.assertEqual(builder.localized_raw(entries, row["name_key"]), "High Quality RubyRing")

    def test_all_set_pieces_have_base_stats_and_fields_are_not_mixed(self):
        for set_entry in self.data["set_base_stats"]:
            for piece in set_entry["pieces"]:
                self.assertTrue(piece["base_stat_lines"], f"{set_entry['set_index']} {piece['name']}")
                for variant in piece["stat_variants"]:
                    row = self.rows_by_id[variant["item_id"]]
                    self.assertIn(row["item_index"], piece["item_ids"])
                    self.assertEqual(row["base_stat_lines"], variant["base_stat_lines"])
        wrath = self.rows_by_id[4010170006]
        self.assertEqual(wrath["other_table_fields"]["enchant_ability_count"], 1)
        self.assertEqual(wrath["other_table_fields"]["set_index"], 40_025)
        self.assertEqual(wrath["other_table_fields"]["skill_index_01"], 0)
        self.assertNotIn("enchant", wrath["base_stat_lines"])
        self.assertEqual(self.rows_by_id[4010140002]["other_table_fields"]["rein_index"], 141001)

    def test_committed_outputs_and_rebuild_are_identical(self):
        for name in (
            "k82_equipment_base_stats.json",
            "validation_k82_equipment_base_stats.json",
            "k82_equipment_base_stats.csv",
            "k82_equipment_base_stat_lines.csv",
            "k82_equipment_set_pieces_base_stats.csv",
        ):
            fresh = (self.out / name).read_bytes()
            committed = (COMMITTED_OUT / name).read_bytes()
            self.assertEqual(fresh, committed, f"committed output differs: {name}")
        committed_web = json.loads(COMMITTED_WEB.read_text(encoding="utf-8"))
        self.assertEqual(committed_web, self.web)
        expected_text = json.dumps(self.web, ensure_ascii=False, indent=2) + "\n"
        self.assertEqual(COMMITTED_WEB.read_text(encoding="utf-8"), expected_text)

    def test_csv_shape(self):
        rows_csv = (self.out / "k82_equipment_base_stats.csv").read_text(encoding="utf-8").splitlines()
        lines_csv = (self.out / "k82_equipment_base_stat_lines.csv").read_text(encoding="utf-8").splitlines()
        pieces_csv = (self.out / "k82_equipment_set_pieces_base_stats.csv").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(rows_csv), 1351)
        self.assertEqual(len(lines_csv), 3330)
        self.assertEqual(len(pieces_csv), 114)
        self.assertIn("Attack Power 66", rows_csv[118])


if __name__ == "__main__":
    unittest.main(verbosity=2)
