#!/usr/bin/env python3
"""Integration tests for the K89 crafted-item web export, route and UI wiring."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PIPELINE = ROOT / "data" / "research" / "k89_crafted_items_pipeline"
WEB_FILE = PIPELINE / "web" / "k89_crafted_items_web.json"
GAP_FILE = PIPELINE / "outputs" / "k89_equipment_gap_audit.json"
APP_JS = ROOT / "static" / "js" / "app.js"
CSS = ROOT / "static" / "css" / "styles.css"
INDEX_HTML = ROOT / "static" / "index.html"
SERVER = ROOT / "server.py"


class K89CraftedItemsWebTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.payload = json.loads(WEB_FILE.read_text(encoding="utf-8"))
        cls.gap = json.loads(GAP_FILE.read_text(encoding="utf-8"))
        cls.js = APP_JS.read_text(encoding="utf-8")
        cls.css = CSS.read_text(encoding="utf-8")
        cls.index = INDEX_HTML.read_text(encoding="utf-8")
        cls.server = SERVER.read_text(encoding="utf-8")

    def test_web_schema_and_counts(self):
        self.assertEqual(self.payload["schema"], "k89.crafted_items.web.v1")
        self.assertTrue(self.payload["validated"])
        counts = self.payload["counts"]
        self.assertEqual(counts["craft_items"], 366)
        self.assertEqual(counts["recipes"], 154)
        self.assertEqual(counts["in_dataset"], 48)
        self.assertEqual(counts["craft_only"], 318)
        self.assertEqual(counts["with_k82_base_stats"], 200)
        self.assertEqual(counts["craft_only_with_k82_base_stats"], 200)
        self.assertEqual(counts["craft_only_without_k82_base_stats"], 118)
        self.assertEqual(counts["items_missing_name"], 1)
        self.assertEqual(len(self.payload["items"]), 366)
        self.assertEqual(len(self.payload["craft_only_ids"]), 318)
        self.assertEqual(len(self.payload["equipment_gap"]["items"]), 126)
        self.assertEqual(self.payload["equipment_gap"]["counts"], self.gap["counts"])
        self.assertIn("No new top-level section", " ".join(self.payload["notes"]))

    def test_crafted_and_gap_samples(self):
        items = self.payload["items"]
        sword = items["4010110006"]
        self.assertEqual((sword["name"], sword["type"], sword["category"], sword["rarity"], sword["bound_type"]), ("Practice Sword & Shield", "Equipment", "Weapon", "Normal", "BOUND"))
        self.assertFalse(sword["in_dataset"])
        self.assertTrue(sword["in_k82"])
        self.assertEqual(sword["base_stats"]["lines"], ["Attack Power 20"])
        self.assertEqual(sword["base_stat_lines"][0], "Attack Power 20")
        self.assertEqual(sword["produced_by"][0]["craft_index"], 1011001)
        self.assertEqual(sword["produced_by"][0]["outcomes"][0]["result_rate_percent"], 90.0)
        self.assertIn("4010110006", self.payload["craft_only_ids"])
        chest = items["4020710281"]
        self.assertEqual((chest["name"], chest["type"], chest["category"]), ("Andre's Chest", "Consumable", "Random Box"))
        self.assertFalse(chest["in_k82"])
        self.assertIsNone(chest["base_stats"])
        self.assertEqual(chest["base_stat_lines"], [])
        unnamed = items["4020756001"]
        self.assertTrue(unnamed["name_missing"])
        talt = items["4070110004"]
        self.assertTrue(talt["in_dataset"])
        self.assertIn(1011001, [u["craft_index"] for u in talt["used_as_material"]])
        for item_id, item in items.items():
            if item["in_k82"]:
                self.assertTrue(item["base_stats"] and item["base_stat_lines"], item_id)
            else:
                self.assertIsNone(item["base_stats"], item_id)
                self.assertEqual(item["base_stat_lines"], [], item_id)

    def test_gap_audit_and_no_stat_copy(self):
        gap = self.payload["equipment_gap"]["items"]
        self.assertEqual(len(gap), 126)
        belt = gap["4010310031"]
        self.assertEqual(belt["name"], "Plain Belt")
        self.assertFalse(belt["in_k82_exact"])
        self.assertFalse(belt["recoverable_from_local_tables"])
        self.assertEqual({c["item_id"] for c in belt["same_name_k82_candidates"]}, {"4010310002", "4010315002"})
        brooch = gap["4010910003"]
        self.assertEqual(brooch["name"], "Glass Brooch")
        self.assertTrue({c["item_id"] for c in brooch["same_name_k82_candidates"]} >= {"5010910003", "5010920003"})
        self.assertEqual(brooch["paired_id_k82_candidates"], [])
        cluster = gap["4010170011"]
        self.assertEqual(cluster["name"], "Cluster Staff")
        self.assertIn("4010165011", {c["item_id"] for c in cluster["paired_id_k82_candidates"]})
        staff = gap["4010110030"]
        self.assertEqual(staff["same_name_k82_candidates"], [])
        self.assertEqual(staff["paired_id_k82_candidates"], [])
        for item_id, item in gap.items():
            self.assertFalse(item["in_k82_exact"], item_id)
            self.assertFalse(item["recoverable_from_local_tables"], item_id)
            self.assertNotIn("base_stats", item)
            self.assertNotIn("stat_values", item)
            self.assertNotIn("resolved_base_stats", item)
        for gap_item in self.gap["items"].values():
            self.assertFalse(gap_item["in_k82_exact"])
            self.assertFalse(gap_item["recoverable_from_local_tables"])
            self.assertTrue(gap_item["dataset_stats_all_null"])
        self.assertEqual(self.gap["counts"]["items_with_same_name_k82_candidates"], 12)
        self.assertEqual(self.gap["counts"]["items_with_paired_id_k82_candidates"], 24)
        self.assertEqual(self.gap["counts"]["recoverable_from_local_tables"], 0)

    def test_app_boot_and_helpers_wired(self):
        self.assertIn('fetch("/data/k89_crafted_items.json")', self.js)
        self.assertIn("craftedItems: null", self.js)
        self.assertIn('craftMode = "recipes"', self.js)
        for fn in (
            "function craftedData()", "function craftedItemById(id)", "function craftedOnlyItems()",
            "function craftItemClickAttrs(id)", "function craftedItemRecipes(id)", "function craftedItemSearchText(it)",
            "function equipmentGapData(id)", "function equipmentGapNoteHtml(id)", "function craftedItemsBarHtml()",
            "function craftedItemCard(it)", "function openCraftedItem(id)",
        ):
            self.assertIn(fn, self.js)
        self.assertIn('data-act="craft-mode"', self.js)
        self.assertIn('data-act="crafted-item"', self.js)
        self.assertIn("Base stats missing", self.js)
        self.assertNotIn("K89 gap audit", self.js)
        self.assertIn("stats not copied", self.js)
        self.assertIn("Crafted-items export is not loaded", self.js)
        self.assertIn("equipmentGapNoteHtml(it.id)", self.js)
        self.assertIn("craftItemClickAttrs(id)", self.js)

    def test_css_and_home_copy(self):
        for cls in (".k89-mode-bar", ".k89-mode-buttons", ".k89-mode-copy", ".k89-base-missing", ".k89-gap-note", ".k89-recipe-row", ".k89-recipe-mats", ".k89-modal-note"):
            self.assertIn(cls, self.css)
        self.assertIn(".k89-mode-buttons", self.css.split("@media (max-width: 600px)")[-1])
        self.assertIn("Items · crafting · equipment · sets", self.js)
        self.assertIn('if (itemSubView === "crafting")', self.js)
        self.assertIn("crafting: null, gameSets: null", self.js)
        self.assertIn("styles.css?v=51", self.index)

    def test_server_route_serves_export(self):
        self.assertIn('@app.get("/data/k89_crafted_items.json")', self.server)
        self.assertIn("k89_crafted_items_web.json", self.server)
        try:
            from fastapi.testclient import TestClient
        except Exception as exc:  # pragma: no cover
            self.skipTest(f"TestClient unavailable: {exc}")
        if str(ROOT) not in sys.path:
            sys.path.insert(0, str(ROOT))
        try:
            import server
        except Exception as exc:  # pragma: no cover
            self.skipTest(f"server import unavailable: {exc}")
        response = TestClient(server.app).get("/data/k89_crafted_items.json")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["schema"], "k89.crafted_items.web.v1")
        self.assertEqual(len(payload["items"]), 366)

    def test_ui_behavior(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node unavailable")
        result = subprocess.run([node, str(ROOT / "tests" / "test_k89_crafted_items_ui.js")], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_validator_inventory_and_relation(self):
        sys.path.insert(0, str(ROOT))
        import validate_gem_index as validator
        data = validator.load_json(ROOT / "data" / "gem_loot_finder.json")
        entities = validator.load_json(ROOT / "gem_entities.json")
        guide = validator.load_json(ROOT / "gem_loot_guide.json")
        exact = validator.load_json(ROOT / "data" / "monster_map_exact.json")
        report = validator.validate(data, entities, guide, exact)
        self.assertEqual(report["failure_count"], 0)
        inventory = {entry["domain"]: entry for entry in report["inventory"]}
        self.assertEqual(inventory["Crafted Items + Equipment Gap Audit (K89)"]["record_count"], 366)
        checks = {check["name"]: check for check in report["relationship_checks"]}
        check = checks["Crafted Item -> Recipe + Base Stats (K89)"]
        self.assertEqual(check["status"], "PASS")
        self.assertEqual(check["crafted_items"], 366)
        self.assertEqual(check["craft_only"], 318)
        self.assertEqual(check["craft_only_with_k82_base_stats"], 200)
        self.assertEqual(check["gap_items"], 126)
        self.assertEqual(check["gap_recoverable"], 0)
        self.assertTrue(check["gap_never_copied"])
        self.assertTrue(check["base_stats_exact_id_only"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
