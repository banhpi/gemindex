#!/usr/bin/env python3
"""Tests for the K89 crafted-item + equipment gap pipeline (fresh rebuild + key facts)."""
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
BUILDER = HERE / "build_k89_crafted_items.py"
WEB_BUILDER = HERE / "build_k89_web.py"
OUTPUTS = HERE / "outputs"
WEB_FILE = HERE / "web" / "k89_crafted_items_web.json"
JSON_OUTPUTS = ("k89_crafted_items.json", "k89_equipment_gap_audit.json", "k89_validation.json")


def strip_time(value):
    if isinstance(value, dict):
        return {k: v for k, v in value.items() if k != "generated_at"}
    return value


class K89PipelineTests(unittest.TestCase):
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
        cls.rebuild_web = tmp / "k89_crafted_items_web.json"
        cls.web_run = subprocess.run(
            [sys.executable, str(WEB_BUILDER), "--out-dir", str(cls.rebuild_out), "--out", str(cls.rebuild_web)],
            cwd=ROOT, capture_output=True, text=True, env=env,
        ) if cls.builder_run.returncode == 0 else None
        cls.full = json.loads((OUTPUTS / "k89_crafted_items.json").read_text(encoding="utf-8"))
        cls.gap = json.loads((OUTPUTS / "k89_equipment_gap_audit.json").read_text(encoding="utf-8"))
        cls.web = json.loads(WEB_FILE.read_text(encoding="utf-8"))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_rebuild_runs_and_matches_committed_outputs(self):
        self.assertEqual(self.builder_run.returncode, 0, self.builder_run.stdout + self.builder_run.stderr)
        self.assertIsNotNone(self.web_run)
        self.assertEqual(self.web_run.returncode, 0, self.web_run.stdout + self.web_run.stderr)
        for name in JSON_OUTPUTS:
            committed = strip_time(json.loads((OUTPUTS / name).read_text(encoding="utf-8")))
            rebuilt = strip_time(json.loads((self.rebuild_out / name).read_text(encoding="utf-8")))
            self.assertEqual(rebuilt, committed, f"rebuilt {name} differs from committed output")
        rebuilt_web = strip_time(json.loads(self.rebuild_web.read_text(encoding="utf-8")))
        self.assertEqual(rebuilt_web, strip_time(self.web), "rebuilt web export differs from committed web export")

    def test_validation_and_counts(self):
        self.assertTrue(self.full["validation"]["all_checks_pass"])
        self.assertTrue(self.gap["validation"]["all_checks_pass"])
        combined = json.loads((OUTPUTS / "k89_validation.json").read_text(encoding="utf-8"))
        self.assertTrue(combined["all_checks_pass"])
        ci = combined["crafted_items_checks"]
        eg = combined["equipment_gap_checks"]
        ci_list = ci["checks"] if isinstance(ci, dict) else ci
        eg_list = eg["checks"] if isinstance(eg, dict) else eg
        self.assertTrue(ci_list and eg_list)
        self.assertTrue(all(c["ok"] for c in ci_list + eg_list))
        counts = self.full["counts"]
        self.assertEqual(counts["craft_items"], 366)
        self.assertEqual(counts["recipes"], 154)
        self.assertEqual(counts["in_dataset"], 48)
        self.assertEqual(counts["craft_only"], 318)
        self.assertEqual(counts["with_k82_base_stats"], 200)
        self.assertEqual(counts["craft_only_with_k82_base_stats"], 200)
        self.assertEqual(counts["craft_only_without_k82_base_stats"], 118)
        self.assertEqual(counts["items_missing_name"], 1)
        self.assertEqual(len(self.full["items"]), 366)
        self.assertEqual(len(self.full["craft_only_ids"]), 318)
        gap_counts = self.gap["counts"]
        self.assertEqual(gap_counts["gap_items"], 126)
        self.assertEqual(gap_counts["in_k82_exact"], 0)
        self.assertEqual(gap_counts["in_k79_craft_items"], 0)
        self.assertEqual(gap_counts["in_k81_set_members"], 0)
        self.assertEqual(gap_counts["dataset_stats_all_null"], 126)
        self.assertEqual(gap_counts["gem_loot_guide_has_stats"], 0)
        self.assertEqual(gap_counts["items_with_same_name_k82_candidates"], 12)
        self.assertEqual(gap_counts["items_with_paired_id_k82_candidates"], 24)
        self.assertEqual(gap_counts["recoverable_from_local_tables"], 0)
        self.assertEqual(len(self.gap["items"]), 126)

    def test_crafted_item_samples(self):
        sword = self.full["items"]["4010110006"]
        self.assertEqual(sword["name"], "Practice Sword & Shield")
        self.assertEqual(sword["type"], "Equipment")
        self.assertEqual(sword["category"], "Weapon")
        self.assertEqual(sword["rarity"], "Normal")
        self.assertEqual(sword["bound_type"], "BOUND")
        self.assertTrue(sword["in_k82"])
        self.assertFalse(sword["in_dataset"])
        self.assertIn("Attack Power 20", sword["base_stat_lines"])
        self.assertEqual(sword["base_stats"]["lines"], ["Attack Power 20"])
        self.assertEqual(sword["produced_by"][0]["craft_index"], 1011001)
        self.assertEqual(sword["produced_by"][0]["outcomes"][0]["result_rate_percent"], 90.0)
        self.assertEqual(sword["used_as_material"], [])
        talt = self.full["items"]["4070110004"]
        self.assertEqual(talt["name"], "Talt")
        self.assertTrue(talt["in_dataset"])
        self.assertIsNone(talt["base_stats"])
        self.assertEqual(talt["base_stat_lines"], [])
        self.assertIn(1011001, [u["craft_index"] for u in talt["used_as_material"]])

    def test_crafted_gap_and_no_stat_copy(self):
        for item_id, item in self.full["items"].items():
            if item["in_k82"]:
                self.assertTrue(item["base_stat_lines"], f"{item_id} marked in_k82 without lines")
            else:
                self.assertEqual(item["base_stat_lines"], [])
        chest = self.full["items"]["4020710281"]
        self.assertEqual(chest["name"], "Andre's Chest")
        self.assertEqual((chest["type"], chest["category"]), ("Consumable", "Random Box"))
        self.assertFalse(chest["in_k82"])
        self.assertEqual(chest["base_stat_lines"], [])
        self.assertEqual(chest["produced_by"][0]["craft_index"], 1101001)
        self.assertEqual(chest["used_as_material"], [])
        unnamed = self.full["items"]["4020756001"]
        self.assertEqual(unnamed["name"], "")
        self.assertTrue(unnamed["name_missing"])
        self.assertFalse(unnamed["in_k82"])

    def test_equipment_gap_audit(self):
        gap_items = self.gap["items"]
        belt = gap_items["4010310031"]
        self.assertEqual(belt["name"], "Plain Belt")
        self.assertFalse(belt["in_k82_exact"])
        self.assertFalse(belt["recoverable_from_local_tables"])
        self.assertEqual({c["item_id"] for c in belt["same_name_k82_candidates"]}, {"4010310002", "4010315002"})
        self.assertEqual(belt["paired_id_k82_candidates"], [])
        brooch = gap_items["4010910003"]
        self.assertEqual(brooch["name"], "Glass Brooch")
        self.assertTrue({c["item_id"] for c in brooch["same_name_k82_candidates"]} >= {"5010910003", "5010920003"})
        self.assertEqual(brooch["paired_id_k82_candidates"], [])
        cluster = gap_items["4010170011"]
        self.assertEqual(cluster["name"], "Cluster Staff")
        self.assertIn("4010165011", {c["item_id"] for c in cluster["paired_id_k82_candidates"]})
        staff = gap_items["4010110030"]
        self.assertEqual(staff["name"], "Solid Staff")
        self.assertEqual(staff["same_name_k82_candidates"], [])
        self.assertEqual(staff["paired_id_k82_candidates"], [])
        for item_id, gap in gap_items.items():
            self.assertFalse(gap["in_k82_exact"], item_id)
            self.assertFalse(gap["recoverable_from_local_tables"], item_id)
            self.assertTrue(gap["dataset_stats_all_null"], item_id)
            self.assertNotIn("stat_values", gap)
            self.assertNotIn("resolved_base_stats", gap)
        self.assertIn("not copied", self.gap["items"]["4010310031"]["reason"].lower())
        self.assertEqual(self.full["equipment_gap"]["counts"]["gap_items"], 126)
        self.assertEqual(self.web["schema"], "k89.crafted_items.web.v1")
        self.assertTrue(self.web["validated"])
        self.assertEqual(self.web["counts"]["craft_only"], 318)
        self.assertEqual(len(self.web["equipment_gap"]["items"]), 126)


if __name__ == "__main__":
    unittest.main(verbosity=2)
