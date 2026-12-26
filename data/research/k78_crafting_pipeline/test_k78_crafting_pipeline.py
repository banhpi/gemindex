#!/usr/bin/env python3
"""Focused tests for the K78 crafting pipeline and generated datasets.

Run from the project root:
    PYTHONDONTWRITEBYTECODE=1 python data/research/k78_crafting_pipeline/test_k78_crafting_pipeline.py
"""
from __future__ import annotations

import csv
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_k78_crafting_pipeline as builder  # noqa: E402
import build_k78_crafting_web as web_builder  # noqa: E402

INPUT = HERE.parents[2] / "PatchTable_latest.bin"
COMMITTED_OUT = HERE / "outputs"
COMMITTED_WEB = HERE / "web" / "k78_crafting_web.json"


class K78CraftingPipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out = Path(cls.tmp.name)
        cls.validation, cls.summary = builder.run(INPUT, cls.out, quiet=True)
        cls.data = json.loads((cls.out / "k78_crafting.json").read_text(encoding="utf-8"))
        cls.items = cls.data["items"]
        cls.recipes = cls.data["recipes"]
        cls.by_index = {r["craft_index"]: r for r in cls.recipes}
        cls.web = web_builder.build_payload(cls.out / "k78_crafting.json")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_source_tables_and_offsets(self):
        src = self.validation["source"]
        self.assertEqual(src["bytes"], 53_508_832)
        self.assertEqual(src["sha256"], builder.REFERENCE_SHA256)
        self.assertTrue(src["matches_reference_sha256"])
        offsets = self.validation["table_offsets"]
        craft = offsets["cCraftTable"]
        self.assertEqual(craft["header_offset"], 46_816_779)
        self.assertEqual(craft["records_start"], 46_816_783)
        self.assertEqual(craft["records_end"], 46_856_823)
        self.assertEqual(craft["count"], 154)
        self.assertTrue(craft["header_count_matches"])
        result = offsets["cCraftResultTable"]
        self.assertEqual(result["header_offset"], 46_856_823)
        self.assertEqual(result["records_start"], 46_856_827)
        self.assertEqual(result["records_end"], 46_868_575)
        self.assertEqual(result["count"], 267)
        self.assertTrue(result["header_count_matches"])
        self.assertEqual(offsets["locator_anchor_craft_index"], 1_011_001)
        item_table = self.validation["item_table"]
        self.assertEqual(item_table["count"], 6_561)
        self.assertEqual(item_table["start_offset"], 44_322_580)
        self.assertEqual(item_table["end_offset"], 45_444_593)
        self.assertEqual(item_table["leading_bases"], [1, 11, 12, 13, 21])
        self.assertEqual(item_table["duplicate_bases"], [])

    def test_counts_rates_and_checks(self):
        counts = self.validation["counts"]
        self.assertEqual(counts["recipes"], 154)
        self.assertEqual(counts["results"], 267)
        self.assertEqual(counts["material_slots"], 453)
        self.assertEqual(counts["referenced_items"], 366)
        self.assertEqual(counts["result_rows_by_type"], {"FAIL": 7, "GREAT": 106, "SUCCESS": 154})
        self.assertEqual(counts["result_type_combos"], {
            "FAIL+SUCCESS": 7, "SUCCESS": 41, "SUCCESS+GREAT": 106,
        })
        self.assertEqual(counts["recipes_by_category"], {"GUILD": 2, "NONE": 152})
        self.assertEqual(counts["recipes_by_price_type"], {"NONE": 2, "VIS": 152})
        self.assertEqual(counts["active_slots_per_recipe"], {
            "1": 44, "2": 31, "3": 18, "4": 24, "5": 25, "6": 12,
        })
        self.assertEqual(counts["recipes_by_main_type"], {
            "ACCESSARY": 36, "BACK": 5, "DEFENSE": 48, "ETC": 47, "GUILD": 2, "WEAPON": 16,
        })
        checks = self.validation["checks"]
        self.assertTrue(checks["result_craft_indexes_all_known"])
        self.assertTrue(checks["all_recipes_have_results"])
        self.assertTrue(checks["result_min_le_max"])
        self.assertTrue(checks["rate_sum_is_1000000"])
        self.assertEqual(checks["rate_sums"], {"1000000": 154})
        self.assertTrue(checks["all_referenced_items_in_item_table"])
        self.assertEqual(checks["missing_item_records"], [])
        self.assertEqual(checks["dates_populated"], 0)
        self.assertEqual(checks["limit_craft_true"], 0)
        self.assertEqual(checks["max_count_values"], {"-1": 54, "100": 100})
        self.assertEqual(checks["rein_step_values"], {"0": 453})
        for recipe in self.recipes:
            self.assertEqual(sum(o["result_rate"] for o in recipe["outputs"]), 1_000_000)
            self.assertTrue(any(o["result_type"] == "SUCCESS" for o in recipe["outputs"]))
            for o in recipe["outputs"]:
                self.assertLessEqual(o["result_min"], o["result_max"])

    def test_known_recipes_and_names(self):
        r = self.by_index[1011001]
        self.assertEqual((r["category"], r["main_type"], r["sub_type"]), ("NONE", "WEAPON", "NONE"))
        self.assertEqual((r["require_type"], r["require_value"]), ("NONE", 0))
        self.assertEqual((r["price_type"], r["price_value"]), ("VIS", 1000))
        self.assertEqual(r["sequence"], 2)
        self.assertEqual(r["max_count"], 100)
        self.assertEqual(r["date_open"], "")
        self.assertEqual(r["date_close"], "")
        self.assertFalse(r["limit_craft"])
        self.assertEqual(r["materials"], [
            {"slot": 1, "item_ids": [4070110004, 4070115004],
             "item_id_01": 4070110004, "item_id_02": 4070115004, "value": 5, "rein_step": 0},
            {"slot": 2, "item_ids": [4070110001, 4070115001],
             "item_id_01": 4070110001, "item_id_02": 4070115001, "value": 2, "rein_step": 0},
        ])
        self.assertEqual(r["outputs"], [
            {"result_type": "SUCCESS", "result_type_value": 1,
             "result_rate": 900000, "result_rate_percent": 90.0,
             "item_id": 4010110006, "result_min": 1, "result_max": 1},
            {"result_type": "GREAT", "result_type_value": 2,
             "result_rate": 100000, "result_rate_percent": 10.0,
             "item_id": 4010115006, "result_min": 1, "result_max": 1},
        ])
        self.assertEqual(self.items["4070110004"]["name"], "Talt")
        self.assertEqual(self.items["4070110001"]["name"], "Abrasive")
        self.assertEqual(self.items["4010110006"]["name"], "Practice Sword & Shield")
        self.assertEqual(self.items["4010115006"]["name"], "Practice Sword & Shield")
        self.assertEqual(self.items["4010110006"]["rarity"], "Normal")
        self.assertEqual(self.items["4010110006"]["bound_type"], "BOUND")
        self.assertEqual(self.items["4010115006"]["bound_type"], "NONE")
        self.assertEqual(self.items["4070110004"]["category"], "Material")
        self.assertEqual(self.items["4010110006"]["category"], "Weapon")

        r2 = self.by_index[1012002]
        self.assertEqual(r2["materials"][2]["item_ids"], [4070130003, 4070135003])
        self.assertEqual(r2["materials"][2]["value"], 1)
        self.assertEqual(self.items["4070130003"]["name"], "Shiny Verdant Shard")
        self.assertEqual(self.items["4010120008"]["name"], "Staff De Perito")

        guild = self.by_index[200000009]
        self.assertEqual((guild["category"], guild["main_type"], guild["sub_type"]),
                         ("GUILD", "GUILD", "NORMAL"))
        self.assertEqual((guild["require_type"], guild["require_value"]), ("NONE", 0))
        self.assertEqual((guild["price_type"], guild["price_value"]), ("NONE", 0))
        self.assertEqual([m["value"] for m in guild["materials"]], [100, 100, 100, 100, 100])
        self.assertEqual(guild["outputs"][0]["result_type"], "SUCCESS")
        self.assertEqual(guild["outputs"][0]["result_rate"], 1_000_000)
        self.assertEqual(guild["outputs"][0]["item_id"], 4050911001)
        self.assertEqual(self.items["4050911001"]["name"], "Faction Dungeon Opening Ticket")

        guild2 = self.by_index[200000011]
        self.assertEqual((guild2["require_type"], guild2["require_value"]), ("GUILD_LEVEL", 5))
        self.assertEqual([m["value"] for m in guild2["materials"]], [100, 100, 100, 100, 50])
        self.assertEqual(guild2["outputs"][0]["item_id"], 4051811001)
        self.assertEqual(self.items["4051811001"]["name"], "Declare Hostility Ticket")

    def test_failure_recipes(self):
        fail_recipes = [r for r in self.recipes if any(o["result_type"] == "FAIL" for o in r["outputs"])]
        self.assertEqual(len(fail_recipes), 7)
        patterns = {}
        for r in fail_recipes:
            rates = {o["result_type"]: o["result_rate"] for o in r["outputs"]}
            key = (rates["FAIL"], rates["SUCCESS"])
            patterns[key] = patterns.get(key, 0) + 1
            self.assertEqual(len(r["outputs"]), 2)
            self.assertEqual(r["outputs"][0]["result_type"], "FAIL")
            self.assertLessEqual(r["outputs"][0]["result_min"], r["outputs"][0]["result_max"])
        self.assertEqual(patterns, {(600000, 400000): 4, (700000, 300000): 3})
        orb = self.by_index[7011029]
        fail, success = orb["outputs"]
        self.assertEqual((fail["item_id"], fail["result_min"], fail["result_max"]), (4070140011, 4, 6))
        self.assertEqual(self.items["4070140011"]["name"], "Orb of Fire Piece")
        self.assertEqual((success["item_id"], success["result_min"], success["result_max"]), (4070140007, 1, 1))
        self.assertEqual(self.items["4070140007"]["name"], "Orb of Fire")
        const = self.by_index[7011033]
        self.assertEqual(const["outputs"][0]["item_id"], 4070110501)
        self.assertEqual((const["outputs"][0]["result_min"], const["outputs"][0]["result_max"]), (50, 50))
        self.assertEqual(self.items["4070110501"]["name"], "Constellation Map (Cite de Reboldoeux)")

    def test_variants_and_item_coverage(self):
        checks = self.validation["checks"]
        self.assertEqual(checks["material_pair_count"], 447)
        self.assertEqual(checks["material_pairs_plus_5000"], 447)
        self.assertEqual(checks["material_pairs_same_name_key"], 447)
        self.assertEqual(checks["material_pairs_connect_reciprocal"], 447)
        self.assertEqual(checks["material_pairs_bound_to_unbound"], 446)
        self.assertEqual(checks["material_single_variant_slots"], 6)
        self.assertEqual(checks["success_great_pairs"], 106)
        self.assertEqual(checks["success_great_same_name_key"], 106)
        self.assertEqual(checks["success_great_connect_reciprocal"], 100)
        self.assertEqual(checks["success_great_bound_to_unbound"], 100)
        self.assertEqual(checks["success_great_same_item_id"], 6)
        self.assertEqual(checks["missing_localized_names"], [
            {"item_id": 4020756001, "name_key": "ITEM_NAME_CONS_RANDOM_BOX_4020756001"}
        ])
        missing = self.items["4020756001"]
        self.assertEqual(missing["name"], "")
        self.assertTrue(missing["name_missing"])
        self.assertEqual(self.validation["item_table"]["with_name_key"], 6544)
        self.assertEqual(self.validation["item_table"]["with_localized_name"], 4097)
        self.assertEqual(self.validation["gaps"]["item_table_localized_coverage"], "4097/6561")
        self.assertEqual(self.validation["gaps"]["missing_localized_name_item_ids"], [4020756001])
        referenced = set()
        for r in self.recipes:
            for m in r["materials"]:
                referenced.update(m["item_ids"])
            referenced.update(o["item_id"] for o in r["outputs"])
        self.assertEqual(len(referenced), 366)
        self.assertEqual(set(self.items.keys()), {str(i) for i in referenced})

    def test_csv_outputs_and_committed_files(self):
        fresh = {p.name for p in self.out.iterdir() if p.is_file()}
        committed = {p.name for p in COMMITTED_OUT.iterdir() if p.is_file()}
        self.assertEqual(fresh, committed)
        for name in sorted(fresh):
            self.assertEqual((self.out / name).read_bytes(),
                             (COMMITTED_OUT / name).read_bytes(), name)
        with open(self.out / "k78_crafting_recipes.csv", encoding="utf-8", newline="") as f:
            recipe_rows = list(csv.DictReader(f))
        self.assertEqual(len(recipe_rows), 154)
        first = recipe_rows[0]
        self.assertEqual(first["craft_index"], "1011001")
        self.assertEqual(first["price_type"], "VIS")
        self.assertEqual(first["material_count"], "2")
        self.assertIn("Talt x5", first["materials"])
        self.assertIn("Abrasive x2", first["materials"])
        self.assertIn("Practice Sword & Shield", first["outputs"])
        with open(self.out / "k78_crafting_materials.csv", encoding="utf-8", newline="") as f:
            material_rows = list(csv.DictReader(f))
        self.assertEqual(len(material_rows), 453)
        self.assertTrue(all(
            row["same_name_pair"] == "True"
            for row in material_rows if row["item_id_02"] not in ("", "0")
        ))
        self.assertEqual(sum(1 for row in material_rows if row["item_id_02"] in ("", "0")), 6)
        with open(self.out / "k78_crafting_results.csv", encoding="utf-8", newline="") as f:
            result_rows = list(csv.DictReader(f))
        self.assertEqual(len(result_rows), 267)
        self.assertEqual(sum(1 for row in result_rows if row["name_missing"] == "True"), 1)
        self.assertEqual(sum(1 for row in recipe_rows if "Unnamed" in row["outputs"]), 0)
        committed_web = json.loads(COMMITTED_WEB.read_text(encoding="utf-8"))
        self.assertEqual(self.web, committed_web)
        self.assertEqual(self.web["schema"], "k78.crafting.web.v1")
        self.assertEqual(
            self.web["source"]["source_output_sha256"],
            hashlib.sha256((COMMITTED_OUT / "k78_crafting.json").read_bytes()).hexdigest(),
        )

    def test_web_payload_fields(self):
        self.assertEqual(self.web["counts"]["recipes"], 154)
        self.assertEqual(self.web["counts"]["referenced_items"], 366)
        self.assertEqual(len(self.web["items"]), 366)
        self.assertEqual(len(self.web["recipes"]), 154)
        recipes = {r["craft_index"]: r for r in self.web["recipes"]}
        r = recipes[1011001]
        self.assertEqual(r["type_label"], "Weapon")
        self.assertEqual(r["main_type_label"], "Weapon")
        self.assertEqual(r["sub_type_label"], "")
        self.assertEqual(r["materials"], self.by_index[1011001]["materials"])
        self.assertEqual(r["outputs"], self.by_index[1011001]["outputs"])
        guild = recipes[200000009]
        self.assertEqual(guild["type_label"], "Guild · Normal")
        self.assertEqual(self.web["items"]["4010110006"]["name"], "Practice Sword & Shield")
        self.assertEqual(self.web["items"]["4010110006"]["bound_type"], "BOUND")
        self.assertTrue(self.web["items"]["4020756001"]["name_missing"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
