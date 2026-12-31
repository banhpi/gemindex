#!/usr/bin/env python3
"""Tests for the K85 enhancement pipeline (fresh rebuild + key data facts)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
BUILDER = HERE / "build_k85_enhancement.py"
WEB_BUILDER = HERE / "build_k85_web.py"
OUTPUTS = HERE / "outputs"
WEB_FILE = HERE / "web" / "k85_enhancement_web.json"
JSON_OUTPUTS = ("k85_enhancement.json", "k85_validation.json")
CSV_OUTPUTS = (
    "k85_rein_steps.csv",
    "k85_rein_pro.csv",
    "k85_upgrades.csv",
    "k85_equipment_links.csv",
)


class K85PipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        tmp = Path(cls.tmp.name)
        cls.rebuild_out = tmp / "outputs"
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        cls.builder_run = subprocess.run(
            [sys.executable, str(BUILDER), "--out-dir", str(cls.rebuild_out)],
            cwd=ROOT, capture_output=True, text=True, env=env,
        )
        cls.rebuild_web = tmp / "k85_enhancement_web.json"
        cls.web_run = subprocess.run(
            [sys.executable, str(WEB_BUILDER), "--out-dir", str(cls.rebuild_out), "--out", str(cls.rebuild_web)],
            cwd=ROOT, capture_output=True, text=True, env=env,
        ) if cls.builder_run.returncode == 0 else None
        cls.full = json.loads((OUTPUTS / "k85_enhancement.json").read_text(encoding="utf-8"))
        cls.web = json.loads(WEB_FILE.read_text(encoding="utf-8"))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_rebuild_runs_and_matches_committed_outputs(self):
        self.assertEqual(self.builder_run.returncode, 0, self.builder_run.stdout + self.builder_run.stderr)
        self.assertIsNotNone(self.web_run)
        self.assertEqual(self.web_run.returncode, 0, self.web_run.stdout + self.web_run.stderr)
        for name in JSON_OUTPUTS:
            committed = json.loads((OUTPUTS / name).read_text(encoding="utf-8"))
            rebuilt = json.loads((self.rebuild_out / name).read_text(encoding="utf-8"))
            self.assertEqual(rebuilt, committed, f"rebuilt {name} differs from committed output")
        for name in CSV_OUTPUTS:
            committed_text = (OUTPUTS / name).read_text(encoding="utf-8").replace("\r\n", "\n")
            rebuilt_text = (self.rebuild_out / name).read_text(encoding="utf-8").replace("\r\n", "\n")
            self.assertEqual(rebuilt_text, committed_text, f"rebuilt {name} differs from committed CSV")
        rebuilt_web = json.loads(self.rebuild_web.read_text(encoding="utf-8"))
        self.assertEqual(rebuilt_web, self.web, "rebuilt web export differs from committed web export")

    def test_validation_and_counts(self):
        validation = self.full["validation"]
        self.assertTrue(validation["all_checks_pass"])
        self.assertEqual(len(validation["checks"]), 46)
        check_names = {c["name"] for c in validation["checks"]}
        self.assertIn("all_tables_end_at_expected_offsets", check_names)
        self.assertIn("source_sha256_matches_reference", check_names)
        counts = self.full["counts"]
        self.assertEqual(counts["cReinTable_rows"], 2340)
        self.assertEqual(counts["cReinTable_ladders"], 156)
        self.assertEqual(counts["cReinTable_steps_per_ladder"], 15)
        self.assertEqual(counts["cReinAbilityTable_rows"], 1665)
        self.assertEqual(counts["cReinProTable_rows"], 225)
        self.assertEqual(counts["cReinProTable_indexes"], 15)
        self.assertEqual(counts["cUpgradeTable_rows"], 198)
        self.assertEqual(counts["referenced_ability_indexes"], 1498)
        self.assertEqual(counts["missing_ability_indexes"], 33)
        self.assertEqual(counts["k82_rows_total"], 1350)
        self.assertEqual(counts["k82_rows_with_rein_index"], 1266)
        self.assertEqual(counts["k82_rows_without_rein_index"], 84)
        self.assertEqual(counts["linked_ladders"], 75)
        self.assertEqual(counts["unattached_ladders"], 81)
        self.assertEqual(counts["linked_pro_indexes"], 10)
        self.assertEqual(counts["pro_indexes_not_linked"], 5)
        self.assertEqual(counts["ladders_with_multiple_pro_indexes"], 3)
        self.assertEqual(counts["k82_rows_with_exclusive_select_index"], 38)
        self.assertEqual(counts["k82_exclusive_selects_linked"], 25)
        self.assertEqual(counts["k82_rows_with_price_index"], 1306)
        self.assertEqual(counts["linked_price_indexes"], 9)
        self.assertEqual(counts["cItemPriceTable_rows"], 12)
        self.assertEqual(counts["cExclusiveOptionMainSelectTable_rows"], 38)
        self.assertEqual(counts["cExclusiveOptionMainSelectTable_selects"], 25)
        self.assertEqual(counts["cExclusiveOptionSubSelectTable_rows"], 394)
        self.assertEqual(counts["cExclusiveOptionSubSelectTable_pools"], 38)
        self.assertEqual(counts["cExclusiveOptionTable_rows"], 399)
        self.assertEqual(counts["cExclusiveOptionTable_fixed"], 26)
        self.assertEqual(counts["cExclusiveOptionTable_random"], 373)
        self.assertEqual(counts["cExclusiveOptionTable_referenced"], 394)
        self.assertEqual(counts["cExclusiveOptionTable_unreferenced"], 5)
        self.assertEqual(counts["cExclusiveReinAbilityTable_rows"], 4672)
        self.assertEqual(counts["cExclusiveReinAbilityTable_indexes"], 292)
        self.assertEqual(counts["cReinTable_output_item_ids"], 16)
        self.assertEqual(counts["cReinTable_output_items_missing_table"], 1)
        self.assertEqual(counts["cReinTable_output_items_missing_name"], 0)
        self.assertEqual(counts["cUpgrade_referenced_item_ids"], 369)
        self.assertEqual(counts["cUpgrade_item_ids_missing_item_table"], 326)
        self.assertEqual(counts["cUpgrade_item_ids_missing_english_name"], 0)
        self.assertEqual(counts["cUpgrade_families"], 168)

    def test_light_sword_ladder_values_and_bonuses(self):
        ladder = self.full["ladders"]["111001"]
        self.assertEqual(ladder["main_label"], "Attack Power")
        self.assertEqual(ladder["main_enum"], "ATK_IN")
        self.assertEqual(ladder["main_values"], [1, 2, 3, 4, 5, 7, 9, 12, 15, 19, 24, 29, 35, 41, 48])
        self.assertEqual(len(ladder["steps"]), 15)
        self.assertEqual(ladder["attached_count"], 59)
        step1 = ladder["steps"][0]
        self.assertEqual(step1["main"]["value"], 1)
        self.assertEqual([(o["name"], o["min_count"], o["max_count"]) for o in step1["outputs"]], [
            ("Abrasive", 1, 1), ("Shiny Weapon Enhance Stone", 0, 1),
        ])
        step6 = ladder["steps"][5]
        self.assertEqual(step6["main"]["value"], 7)
        self.assertEqual(len(step6["bonuses"]), 1)
        bonus = step6["bonuses"][0]
        self.assertEqual(bonus["type_name"], "FIX")
        self.assertEqual(bonus["raw_index"], 101010006)
        self.assertEqual(bonus["enum"], "HIT_IN")
        self.assertEqual(bonus["label"], "Accuracy")
        self.assertEqual(bonus["value"], 1)
        step15 = ladder["steps"][14]
        self.assertEqual(step15["main"]["value"], 48)
        self.assertEqual(step15["bonuses"][0]["raw_index"], 101010015)
        self.assertEqual(step15["bonuses"][0]["value"], 10)
        # Armor ladders use different main stats and output ranges.
        armor = self.full["ladders"]["210101"]
        self.assertEqual(armor["main_enum"], "DEF_IN")
        self.assertEqual(armor["main_values"][0], 1)
        self.assertEqual(armor["main_values"][-1], 48)
        self.assertEqual([(o["name"], o["min_count"], o["max_count"]) for o in armor["steps"][0]["outputs"]][0], ("Piece of Leather", 1, 1))
        leather = self.full["ladders"]["230101"]
        self.assertEqual([(o["name"], o["min_count"], o["max_count"]) for o in leather["steps"][0]["outputs"]][0], ("Piece of Leather", 8, 10))

    def test_unresolved_ability_and_rate_sets(self):
        referenced = set()
        for ladder in self.full["ladders"].values():
            for step in ladder["steps"]:
                referenced.add(step["main"]["index"])
                for bonus in step["bonuses"]:
                    referenced.add(bonus["raw_index"])
        missing = set(self.full["gaps"]["missing_ability_indexes"])
        self.assertEqual(len(referenced), 1498)
        self.assertEqual(len(referenced & missing), 33)
        self.assertEqual(len(referenced - missing), 1465)
        self.assertEqual(missing, referenced & missing)
        step6 = self.full["ladders"]["141001"]["steps"][5]
        random_bonus = [b for b in step6["bonuses"] if b["type_name"] == "RANDOM"]
        self.assertEqual(len(random_bonus), 1)
        self.assertEqual(random_bonus[0]["raw_index"], 1000000001)
        self.assertFalse(random_bonus[0]["resolved"])
        pro111 = self.full["pro_rates"]["111001"]
        step1 = pro111["steps"][0]
        self.assertEqual((step1["step"], step1["success_units"], step1["double_units"], step1["triple_units"], step1["down_units"], step1["double_down_units"]),
                         (1, 1000000, 500000, 200000, 0, 0))
        self.assertEqual((step1["success_pct"], step1["double_pct"], step1["triple_pct"]), (100.0, 50.0, 20.0))
        step6 = pro111["steps"][5]
        self.assertEqual((step6["step"], step6["success_units"], step6["double_units"], step6["triple_units"], step6["down_units"], step6["double_down_units"]),
                         (6, 850000, 250000, 100000, 250000, 500000))
        self.assertEqual((step6["success_pct"], step6["double_pct"], step6["triple_pct"], step6["down_pct"], step6["double_down_pct"]), (85.0, 25.0, 10.0, 25.0, 50.0))
        pro211 = self.full["pro_rates"]["211001"]["steps"][0]
        self.assertEqual((pro211["success_units"], pro211["double_units"], pro211["triple_units"]), (1000000, 400000, 200000))
        self.assertEqual(len(self.full["pro_rates"]), 15)
        self.assertEqual(self.full["ladders"]["421001"]["pro_indexes"], [411001, 421001])

    def test_artifact_upgrade_first_row_and_materials(self):
        first = self.full["upgrades"][0]
        self.assertEqual(first["upgrade_index"], 110910001)
        self.assertEqual(first["category"], "artifact_upgrade")
        self.assertEqual(first["base_item"]["item_id"], 5010910001)
        self.assertEqual(first["base_item"]["name"], "Black Half-Cape")
        self.assertEqual(first["result_item"]["item_id"], 5010920001)
        self.assertEqual(first["result_item"]["name"], "Black Half-Cape")
        self.assertEqual(first["requirement"]["type"], 2)
        self.assertEqual(first["requirement"]["enum"], "REIN_NUMBER")
        self.assertEqual(first["requirement"]["value"], 15)
        self.assertEqual(first["price"]["type"], 103)
        self.assertEqual(first["price"]["enum"], "VIS")
        self.assertEqual(first["price"]["value"], 2000)
        self.assertEqual(len(first["materials"]), 3)
        mats = first["materials"]
        self.assertEqual((mats[0]["items"][0]["name"], mats[0]["count"], mats[0]["requirement"]["enum"]), ("Black Half-Cape", 1, "REIN_NUMBER"))
        self.assertEqual((mats[1]["items"][0]["name"], mats[1]["count"]), ("General Artifact Piece", 5))
        self.assertEqual((mats[2]["items"][0]["name"], mats[2]["count"]), ("General Artifact Dust", 10))
        self.assertEqual(first["result_rein_value"], 0)
        self.assertEqual(first["flags"], {
            "check_result_enchant": True,
            "check_result_reoption": False,
            "check_result_exclusive_reoption": False,
        })
        self.assertEqual(len(self.full["upgrades"]), 198)
        self.assertEqual({u["category"] for u in self.full["upgrades"]}, {"artifact_upgrade"})

    def test_gaps_and_web_export(self):
        gaps = self.full["gaps"]
        self.assertEqual(len(gaps["missing_ability_indexes"]), 33)
        self.assertEqual(gaps["missing_ability_examples"][0]["raw_index"], 1000000001)
        self.assertEqual(len(gaps["unattached_rein_indexes"]), 81)
        self.assertEqual(gaps["linked_rein_indexes_missing_from_cReinTable"], [])
        self.assertEqual(gaps["pro_indexes_not_linked_to_k82"], [451001, 461001, 462001, 464001, 570001])
        self.assertEqual(len(gaps["ladders_with_multiple_pro_indexes"]), 3)
        self.assertEqual(gaps["cReinTable_output_items_missing_table"], [4070140032])
        self.assertEqual(len(gaps["cUpgrade_item_ids_missing_item_table"]), 326)
        self.assertEqual(len(gaps["exclusive_select_index_rows"]), 38)
        self.assertEqual(gaps["exclusive_option_unreferenced_indexes"], [110, 111, 112, 113, 114])
        self.assertIn("decoded", gaps["exclusive_option_scope_note"])
        self.assertNotIn("not decoded", gaps["exclusive_option_scope_note"])
        self.assertIn("not a regular equipment enhancement step", self.full["upgrades"][0]["category_note"])

        self.assertEqual(self.web["schema"], "k85.enhancement.web.v1")
        self.assertTrue(self.web["validated"])
        self.assertEqual(len(self.web["ladders"]), 156)
        self.assertEqual(len(self.web["pro_rates"]), 15)
        self.assertEqual(len(self.web["upgrades"]), 198)
        self.assertEqual(len(self.web["item_to_ladder"]), 1266)
        self.assertEqual(self.web["item_to_ladder"]["4010110001"], {
            "rein_index": 111001, "pro_index": 111001, "price_index": 1001,
            "exclusive_select_index": 0, "exclusive_option_count": 0,
        })
        self.assertEqual(self.web["item_to_ladder"]["4010170006"]["price_index"], 1001)
        self.assertEqual(self.web["ladders"]["141001"]["price_indexes"], [1001])
        self.assertEqual(self.web["ladders"]["141001"]["pro_indexes"], [111001])
        self.assertEqual(self.web["price_tables"]["1001"]["vis_steps"], [1000] * 15)
        self.assertEqual(self.web["price_tables"]["1007"]["vis_steps"][:6], [2000000, 2000000, 4000000, 4000000, 4000000, 10000000])
        self.assertEqual(self.web["price_tables"]["1007"]["exclusive_reoption_price"], 10000000)
        self.assertEqual(len(self.web["exclusive_selects"]), 25)
        self.assertEqual(len(self.web["exclusive_gear"]), 38)
        self.assertEqual(len(self.web["exclusive_ladders"]), 292)
        self.assertEqual(self.web["exclusive_ladders"]["1"][:4], [1, 1, 1, 2])
        select1 = self.web["exclusive_selects"]["1"]
        self.assertEqual(len(select1["groups"]), 4)
        self.assertEqual([len(g["fixed_options"]) for g in select1["groups"]], [0, 1, 1, 1])
        self.assertEqual([len(g["random_pool"]) for g in select1["groups"]], [4, 4, 10, 10])
        self.assertEqual([g["pro_pct"] for g in select1["groups"]], [0.0, 0.0, 50.0, 50.0])
        self.assertEqual(self.web["exclusive_selects"]["40001"]["groups"][0]["random_pool"][0]["label"], "Melee")
        self.assertEqual(self.web["exclusive_selects"]["40001"]["groups"][0]["random_pool"][0]["ladder_index"], 401)
        self.assertEqual(self.web["exclusive_gear"]["4011150001"]["select_index"], 1)
        self.assertEqual(self.web["counts"]["cExclusiveOptionTable_referenced"], 394)
        self.assertEqual(self.web["counts"]["cExclusiveOptionTable_unreferenced"], 5)
        self.assertEqual(self.web["gaps"]["exclusive_option_unreferenced_indexes"], [110, 111, 112, 113, 114])
        self.assertEqual(self.web["rules"]["stones"][1], {"key": "mysterious", "label": "Mysterious", "max_bonus": 2})
        self.assertIn("100% - success", self.web["rules"]["failure"])
        missing = [o for l in self.web["ladders"].values() for s in l["steps"] for o in s["outputs"] if not o["name_found"]]
        self.assertEqual({str(o["item_id"]) for o in missing}, {"4070140032"})
        self.assertEqual(self.web["upgrades"][0]["index"], 110910001)
        self.assertEqual(self.web["upgrades"][0]["price"], {"type": 103, "enum": "VIS", "value": 2000})


if __name__ == "__main__":
    unittest.main(verbosity=2)
