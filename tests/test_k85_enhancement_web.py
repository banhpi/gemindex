#!/usr/bin/env python3
"""Integration tests for the K85 enhancement web export, route and UI wiring."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PIPELINE = ROOT / "data" / "research" / "k85_enhancement_pipeline"
WEB_FILE = PIPELINE / "web" / "k85_enhancement_web.json"
APP_JS = ROOT / "static" / "js" / "app.js"
CSS = ROOT / "static" / "css" / "styles.css"
INDEX_HTML = ROOT / "static" / "index.html"
SERVER = ROOT / "server.py"


class K85EnhancementWebTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.payload = json.loads(WEB_FILE.read_text(encoding="utf-8"))
        cls.js = APP_JS.read_text(encoding="utf-8")
        cls.css = CSS.read_text(encoding="utf-8")
        cls.index = INDEX_HTML.read_text(encoding="utf-8")
        cls.server = SERVER.read_text(encoding="utf-8")

    def test_web_schema_and_counts(self):
        self.assertEqual(self.payload["schema"], "k85.enhancement.web.v1")
        self.assertTrue(self.payload["validated"])
        counts = self.payload["counts"]
        self.assertEqual(counts["cReinTable_rows"], 2340)
        self.assertEqual(counts["cReinTable_ladders"], 156)
        self.assertEqual(counts["cReinTable_steps_per_ladder"], 15)
        self.assertEqual(counts["cReinProTable_indexes"], 15)
        self.assertEqual(counts["cUpgradeTable_rows"], 198)
        self.assertEqual(counts["k82_rows_with_rein_index"], 1266)
        self.assertEqual(counts["linked_ladders"], 75)
        self.assertEqual(counts["unattached_ladders"], 81)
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
        self.assertEqual(counts["cUpgrade_item_ids_missing_item_table"], 326)
        self.assertEqual(len(self.payload["ladders"]), 156)
        self.assertEqual(len(self.payload["pro_rates"]), 15)
        self.assertEqual(len(self.payload["upgrades"]), 198)
        self.assertEqual(len(self.payload["item_to_ladder"]), 1266)
        self.assertEqual(len(self.payload["price_tables"]), 12)
        self.assertEqual(len(self.payload["exclusive_selects"]), 25)
        self.assertEqual(len(self.payload["exclusive_gear"]), 38)
        self.assertEqual(len(self.payload["exclusive_ladders"]), 292)
        self.assertIn("100% - success", self.payload["rules"]["failure"])
        self.assertEqual(self.payload["labels"]["currencies"]["103"], "VIS")
        self.assertIn("scale", self.payload["labels"]["rate_pct_note"].lower())

    def test_ladder_and_rate_samples(self):
        ladder = self.payload["ladders"]["111001"]
        self.assertEqual(ladder["main_label"], "Attack Power")
        self.assertEqual(ladder["main_enum"], "ATK_IN")
        self.assertEqual(ladder["main_values"], [1, 2, 3, 4, 5, 7, 9, 12, 15, 19, 24, 29, 35, 41, 48])
        self.assertEqual(len(ladder["steps"]), 15)
        self.assertEqual(ladder["attached_count"], 59)
        first_link = ladder["attached_items"][0]
        self.assertEqual((first_link["item_id"], first_link["name"], first_link["pro_index"]), (4010110001, "Light Sword", 111001))
        step1 = ladder["steps"][0]
        self.assertEqual(step1["main"]["enum"], "ATK_IN")
        self.assertEqual(step1["main"]["value"], 1)
        self.assertEqual([(o["item_id"], o["name"], o["min"], o["max"]) for o in step1["outputs"]], [
            (4070110001, "Abrasive", 1, 1), (4050210001, "Shiny Weapon Enhance Stone", 0, 1),
        ])
        step6 = ladder["steps"][5]
        self.assertEqual(step6["main"]["value"], 7)
        self.assertEqual(len(step6["bonuses"]), 1)
        self.assertEqual({k: step6["bonuses"][0][k] for k in ("type_name", "index", "resolved", "enum", "label", "value")}, {
            "type_name": "FIX", "index": 101010006, "resolved": True, "enum": "HIT_IN", "label": "Accuracy", "value": 1,
        })
        step15 = ladder["steps"][14]
        self.assertEqual(step15["main"]["value"], 48)
        self.assertEqual(step15["bonuses"][0]["index"], 101010015)
        self.assertEqual(step15["bonuses"][0]["value"], 10)

        random_step = self.payload["ladders"]["141001"]["steps"][5]
        random_bonus = [b for b in random_step["bonuses"] if b["type_name"] == "RANDOM"][0]
        self.assertEqual((random_bonus["index"], random_bonus["resolved"]), (1000000001, False))
        self.assertEqual(self.payload["pro_rates"]["111001"]["pro_index"], 111001)
        self.assertEqual(self.payload["pro_rates"]["111001"]["steps"][0][:11], [1, 1000000, 500000, 200000, 0, 0, 100, 50, 20, 0, 0])
        self.assertEqual(self.payload["pro_rates"]["111001"]["steps"][5][:11], [6, 850000, 250000, 100000, 250000, 500000, 85, 25, 10, 25, 50])
        self.assertEqual(self.payload["ladders"]["421001"]["pro_indexes"], [411001, 421001])
        self.assertEqual(self.payload["item_to_ladder"]["5010910006"], {
            "rein_index": 421001, "pro_index": 411001, "price_index": 1001,
            "exclusive_select_index": 0, "exclusive_option_count": 0,
        })
        self.assertEqual(self.payload["ladders"]["141001"]["price_indexes"], [1001])
        wrath = self.payload["ladders"]["141001"]["attached_items"]
        self.assertIn({"item_id": 4010170006, "name": "Wrath of the Dead", "pro_index": 111001, "price_index": 1001}, wrath)
        self.assertEqual(self.payload["price_tables"]["1001"]["vis_steps"], [1000] * 15)
        self.assertEqual(self.payload["price_tables"]["1007"]["vis_steps"][:6], [2000000, 2000000, 4000000, 4000000, 4000000, 10000000])
        self.assertEqual(self.payload["pro_rates"]["111001"]["steps"][9][:11], [10, 450000, 100000, 50000, 450000, 500000, 45, 10, 5, 45, 50])

    def test_upgrade_samples_and_gaps(self):
        upgrade = next(u for u in self.payload["upgrades"] if u["index"] == 110910001)
        self.assertEqual(upgrade["category"], "artifact_upgrade")
        self.assertEqual(upgrade["base"], {"id": 5010910001, "name": "Black Half-Cape", "name_found": True})
        self.assertEqual(upgrade["result"], {"id": 5010920001, "name": "Black Half-Cape", "name_found": True})
        self.assertEqual(upgrade["requirement"]["text"], "Base item at +15 (REIN_NUMBER)")
        self.assertEqual(upgrade["price"], {"type": 103, "enum": "VIS", "value": 2000})
        self.assertEqual(upgrade["result_rein"], 0)
        self.assertEqual(upgrade["family"], "Black Half-Cape")
        mats = upgrade["materials"]
        self.assertEqual([(m["slot"], m["count"], m["items"][0]["name"]) for m in mats], [
            (1, 1, "Black Half-Cape"), (2, 5, "General Artifact Piece"), (3, 10, "General Artifact Dust"),
        ])
        self.assertEqual(mats[0]["requirement"]["enum"], "REIN_NUMBER")
        self.assertEqual(mats[0]["requirement"]["value"], 15)
        missing = next(u for u in self.payload["upgrades"] if u["index"] == 110931001)
        self.assertEqual(missing["base"]["id"], 5010931001)
        self.assertEqual(missing["result"]["id"], 5010941001)
        self.assertFalse(missing["base"]["name_found"])
        self.assertIsNone(missing["base"]["name"])
        self.assertEqual(missing["price"], {"type": 103, "enum": "VIS", "value": 2000})
        gaps = self.payload["gaps"]
        self.assertEqual(len(gaps["missing_ability_indexes"]), 33)
        self.assertEqual(len(gaps["unattached_rein_indexes"]), 81)
        self.assertEqual(gaps["pro_indexes_not_linked_to_k82"], [451001, 461001, 462001, 464001, 570001])
        self.assertEqual(len(gaps["ladders_with_multiple_pro_indexes"]), 3)
        self.assertEqual(gaps["exclusive_select_index_rows"], 38)
        self.assertEqual(gaps["exclusive_option_unreferenced_indexes"], [110, 111, 112, 113, 114])
        self.assertIn("decoded", gaps["exclusive_option_scope_note"])
        self.assertNotIn("not decoded", gaps["exclusive_option_scope_note"])
        self.assertIn("no slot total", gaps["exclusive_option_scope_note"])
        self.assertIn("5 random REGION options", gaps["exclusive_option_scope_note"])
        self.assertEqual(gaps["cUpgrade_item_ids_missing_item_table"], 326)

    def test_app_boot_and_helpers_wired(self):
        self.assertIn('fetch("/data/k85_enhancement.json")', self.js)
        self.assertIn("enhancement: null", self.js)
        for fn in (
            "function k85Data()",
            "function k85RateStep(proIndex, stepNo)",
            "function k85PctText(pct)",
            "function k85Stone(key)",
            "function k85VisSteps(priceIndex)",
            "function k85VisStepPrice(priceIndex, stepNo)",
            "function k85AttemptOutcomes(rate, stoneKey)",
            "function k85SafeUpTo(proIndex, maxStep)",
            "function k85RateSummaryHtml(rate)",
            "function k85StepCardHtml(step, proIndex, priceIndex)",
            "function k85StepPanelHtml(ladder, proIndex, stepNo, priceIndex)",
            "function k85SliderHtml(ladder, proIndex, selectedStep, priceIndex)",
            "function k85ExclusiveValues(ladderIndex)",
            "function k85ExclusiveRangeText(opt)",
            "function k85ExclusiveGroupHtml(group, select)",
            "function k85ExclusiveOptionsPanelHtml()",
            "function itemExclusiveSectionHtml(itemId)",
            "function updateK85Slider(input)",
            "function toggleK85Ladder(act)",
            "function k85LadderCard(ladder)",
            "function k85UpgradeCard(up)",
            "function itemEnhancementSectionHtml(itemId, itemType)",
            "function enhanceEntries()",
            "function enhanceEntryCard(entry)",
            "function k85EnhanceTabsHtml(activeTab)",
            "function enhanceGridHtml(list)",
            "function setK85EnhanceTab(tab)",
            "function openHomeTool(tool)",
        ):
            self.assertIn(fn, self.js)
        self.assertIn('data-act="toggle-ladder"', self.js)
        self.assertIn('data-act="goto-enhance"', self.js)
        self.assertIn('data-tab="ladders"', self.js)
        self.assertIn('data-tab="exclusive"', self.js)
        self.assertIn('data-act="k85-tab"', self.js)
        self.assertIn('kind === "k85-tab"', self.js)
        self.assertIn('kind === "home-tool"', self.js)
        self.assertIn('data-k85-tab-panel="${key}"', self.js)
        self.assertIn('[data-k85-tab-panel]', self.js)
        self.assertNotIn('document.querySelectorAll("[data-k85-panel]")', self.js)
        self.assertIn('class="k85-step-panel" data-k85-panel>', self.js)
        self.assertIn('function focusSectionHeading()', self.js)
        self.assertIn('function navigate(section, setup)', self.js)
        self.assertNotIn('data-act="k85-calc"', self.js)
        self.assertNotIn('data-act="k85-calc-example"', self.js)
        self.assertNotIn('kind === "k85-calc-example"', self.js)
        self.assertNotIn("k85CalculatorPanelHtml", self.js)
        self.assertNotIn("Enhancement calculator", self.js)
        self.assertNotIn("×2 destroy", self.js)
        self.assertIn("itemEnhancementSectionHtml(id, it.type)", self.js)
        self.assertIn("k85CurrencyLabel", self.js)
        self.assertIn("K85 enhancement export is not loaded", self.js)

    def test_index_subnav_css_and_cache_version(self):
        self.assertNotIn('data-sub="enhance"', self.index)
        self.assertIn('<button class="sub-btn" data-act="subview" data-sub="collection">Collections</button>', self.index)
        self.assertNotIn('id="home-tools"', self.index)
        self.assertNotIn("Enhancement calculator", self.index)
        self.assertNotIn("Farm finder", self.index)
        self.assertNotIn('data-tool="enhance"', self.index)
        self.assertNotIn('data-tool="farm"', self.index)
        self.assertIn('data-tool="hero-collections"', self.js)
        self.assertIn('data-tool="item-collections"', self.js)
        self.assertIn('data-tool="monster-collections"', self.js)
        self.assertIn('data-tool="reference"', self.js)
        self.assertNotIn('data-tool="collections"', self.js)
        self.assertIn('id="tools-btn"', self.index)
        self.assertIn("Tools</span>", self.index)
        self.assertNotIn(">Collection Book<", self.index)
        self.assertIn("styles.css?v=51", self.index)
        for cls in (".k85-slider", ".k85-range", ".k85-step-panel", ".k85-step-card", ".k85-rates", ".k85-upgrade-card", ".k85-ladder-card", ".k85-group-head", ".k85-linklike", ".k85-missing-note", ".k85-calc", ".k85-calc-controls", ".k85-calc-outcomes", ".k85-calc-tile", ".k85-calc-note", ".k85-excl-panel", ".k85-excl-select", ".k85-excl-fixed-chip", ".k85-excl-row", ".k85-excl-note", ".k85-tabs", ".k85-tab", ".k85-tab-panel", ".k85-panel-empty", ".tools-modal-grid", ".home-tool-btn"):
            self.assertIn(cls, self.css)
        self.assertIn(".k85-tab-panel[hidden] { display: none !important; }", self.css)
        self.assertIn("@media (min-width: 901px) and (max-width: 1439px)", self.css)
        block = self.css.split("/* K85 item modal + Enhancement sub-view */")[1].split("/* ---------------- Crafting recipes")[0]
        self.assertIn("@media (max-width: 780px)", block)
        self.assertIn("@media (max-width: 600px)", block)
        self.assertIn(".k85-slider { padding: 8px; }", block)
        self.assertIn(".k85-calc-controls { grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); }", block)
        self.assertIn(".k85-excl-select > summary { min-height: 44px; }", block)
        self.assertIn('if (n > 0 && n < 0.005) return "<0.01%";', self.js)
        self.assertIn("Item-specific rates", self.js)
        self.assertIn("This differs from the general +1 to +5 guaranteed rule", self.js)
        self.assertNotIn("from the chosen start level only", self.js)

    def test_server_route_serves_export(self):
        self.assertIn('@app.get("/data/k85_enhancement.json")', self.server)
        self.assertIn("K85_ENHANCEMENT_WEB_FILE", self.server)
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
        response = TestClient(server.app).get("/data/k85_enhancement.json")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["schema"], "k85.enhancement.web.v1")
        self.assertEqual(len(payload["ladders"]), 156)
        self.assertEqual(len(payload["upgrades"]), 198)

    def test_ui_behavior(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node unavailable")
        result = subprocess.run([node, str(ROOT / "tests" / "test_k85_enhancement_ui.js")], capture_output=True, text=True)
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
        self.assertIn("Enhancement (K85)", inventory)
        self.assertEqual(inventory["Enhancement (K85)"]["record_count"], 156)
        checks = {check["name"]: check for check in report["relationship_checks"]}
        k85 = checks["Item -> Enhancement Ladder (K85 PatchTable)"]
        self.assertEqual(k85["status"], "PASS")
        self.assertEqual(k85["ladders"], 156)
        self.assertEqual(k85["ladder_steps"], 2340)
        self.assertEqual(k85["upgrades"], 198)
        self.assertEqual(k85["upgrade_categories"], ["artifact_upgrade"])
        self.assertEqual(k85["linked_ladders"], 75)
        self.assertEqual(k85["unattached_ladders"], 81)
        self.assertEqual(k85["k82_rows_with_rein_index"], 1266)
        coverage = checks["Enhancement Output / Upgrade -> Item Name Coverage (K85)"]
        self.assertEqual(coverage["status"], "PASS")
        self.assertEqual(coverage["cRein_output_missing_table"], [4070140032])
        self.assertEqual(coverage["cUpgrade_missing_item_table"], 326)


if __name__ == "__main__":
    unittest.main(verbosity=2)
