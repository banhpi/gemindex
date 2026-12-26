#!/usr/bin/env python3
"""Focused checks for K82 equipment base stats data and GEM Index UI wiring."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PIPELINE = ROOT / "data" / "research" / "k82_equipment_base_stats_pipeline"
WEB_FILE = PIPELINE / "web" / "k82_equipment_base_stats_web.json"
SOURCE_FILE = PIPELINE / "outputs" / "k82_equipment_base_stats.json"
BUILDER = PIPELINE / "build_k82_base_stats_web.py"
APP_JS = ROOT / "static" / "js" / "app.js"
STYLES_CSS = ROOT / "static" / "css" / "styles.css"
SERVER_PY = ROOT / "server.py"


def load_builder():
    spec = importlib.util.spec_from_file_location("build_k82_base_stats_web", BUILDER)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


class K82EquipmentBaseStatsWebTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.payload = json.loads(WEB_FILE.read_text(encoding="utf-8"))
        cls.source = json.loads(SOURCE_FILE.read_text(encoding="utf-8"))
        cls.rows = cls.payload["rows_by_item_id"]
        cls.sets = {entry["set_index"]: entry for entry in cls.payload["set_base_stats"]}

    def test_export_exists_and_matches_builder(self):
        builder = load_builder()
        fresh = builder.build_payload(SOURCE_FILE)
        self.assertEqual(self.payload, fresh)
        self.assertEqual(self.payload["schema"], "k82.equipment_base_stats.web.v1")
        self.assertEqual(len(self.rows), 1350)
        self.assertEqual(len(self.payload["set_base_stats"]), 28)
        self.assertEqual(
            sum(len(s["pieces"]) for s in self.payload["set_base_stats"]), 113
        )
        self.assertEqual(self.payload["counts"]["total_base_stat_lines"], 3329)
        self.assertEqual(self.payload["source"]["sha256"], self.source["source"]["sha256"])
        self.assertEqual(
            self.payload["source"]["source_output_sha256"],
            hashlib.sha256(SOURCE_FILE.read_bytes()).hexdigest(),
        )
        self.assertEqual(self.payload["labels"]["base_stats_title"], "Base stats")
        self.assertEqual(len(self.payload["labels"]["abilities"]), 70)

    def test_verified_samples_and_set_piece_stats(self):
        wrath = self.rows["4010170006"]
        self.assertEqual(wrath["base_stat_lines"], [
            "Attack Power 68", "Fire Damage +10%", "Cooldown -2%",
        ])
        self.assertEqual(self.rows["4010175006"]["base_stat_lines"], wrath["base_stat_lines"])
        tyrant = self.rows["4010140002"]
        self.assertEqual(tyrant["base_stat_lines"], [
            "Attack Power 66", "Critical Damage +8%", "Evasion +10",
        ])
        self.assertEqual(self.rows["4010145002"]["base_stat_lines"], tyrant["base_stat_lines"])
        self.assertEqual(tyrant["set_index"], 0)
        self.assertTrue(self.payload["samples"]["wrath_of_the_dead"]["matches_screenshot_lines"])
        self.assertTrue(self.payload["samples"]["tyrant_crossbow"]["matches_screenshot_lines"])
        dead = self.sets[40_025]
        self.assertEqual(dead["label"], "Dead Set")
        self.assertEqual(len(dead["pieces"]), 8)
        dead_lines = {p["name"]: p["base_stat_lines"] for p in dead["pieces"]}
        self.assertEqual(dead_lines["Memory of the Dead"], [
            "Max HP 240", "Status Effect Chance +3%", "HP Potion Recovery Increase +7%",
        ])
        self.assertTrue(all(p["variant_stats_identical"] for p in dead["pieces"]))
        ancient = next(
            piece for piece in self.sets[40009]["pieces"]
            if piece["name"] == "Ancient Ruler's Plate"
        )
        self.assertFalse(ancient["variant_stats_identical"])
        self.assertEqual(ancient["variants"][0]["base_stat_lines"], [
            "Defense Power 63", "Critical Resistance +1%", "Max HP +69",
        ])
        self.assertEqual(ancient["variants"][1]["base_stat_lines"], [
            "Defense Power 63", "Critical Resistance +35%", "Max HP +69",
        ])
        self.assertEqual(len(self.payload["set_base_stats"]), 28)
        self.assertTrue(all(
            piece["base_stat_lines"]
            for entry in self.payload["set_base_stats"] for piece in entry["pieces"]
        ))

    def test_ui_server_and_styles_are_wired(self):
        js = APP_JS.read_text(encoding="utf-8")
        css = STYLES_CSS.read_text(encoding="utf-8")
        server = SERVER_PY.read_text(encoding="utf-8")
        self.assertIn('fetch("/data/k82_equipment_base_stats.json")', js)
        self.assertIn("crafting: null, gameSets: null", js)
        self.assertIn("equipmentBaseStats: null", js)
        self.assertIn("function equipmentBaseStatsRow(itemId)", js)
        self.assertIn("function equipmentBaseStatsForPieceHtml(piece)", js)
        self.assertIn("function equipmentBaseStatsCardLine(itemId)", js)
        self.assertIn("function equipmentBaseStatsSearchParts(piece)", js)
        self.assertIn("function equipmentBaseStatsHtml(itemId)", js)
        self.assertIn("Variant stats differ", js)
        self.assertIn("K82_BASE_STATS_WEB_FILE", server)
        self.assertIn('@app.get("/data/k82_equipment_base_stats.json")', server)
        self.assertIn(".card-base-stat", css)
        self.assertIn(".base-stats", css)
        self.assertIn(".gset-piece-stats", css)
        self.assertIn(".gset-variant-stat", css)
        self.assertIn(".base-stat-warning", css)

    def test_ui_behavior(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node unavailable")
        result = subprocess.run(
            [node, str(ROOT / "tests" / "test_k82_equipment_base_stats_ui.js")],
            capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_js_syntax(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node unavailable")
        result = subprocess.run(
            [node, "--check", str(APP_JS)], capture_output=True, text=True
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_server_route_serves_export(self):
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
        response = TestClient(server.app).get("/data/k82_equipment_base_stats.json")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["schema"], "k82.equipment_base_stats.web.v1")
        self.assertEqual(len(payload["rows_by_item_id"]), 1350)
        self.assertEqual(
            payload["rows_by_item_id"]["4010140002"]["base_stat_lines"],
            ["Attack Power 66", "Critical Damage +8%", "Evasion +10"],
        )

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
        self.assertIn("Equipment Base Stats", inventory)
        self.assertEqual(inventory["Equipment Base Stats"]["record_count"], 1350)
        checks = {check["name"]: check for check in report["relationship_checks"]}
        self.assertEqual(checks["Set Piece -> Base Stats (K82 PatchTable)"]["status"], "PASS")
        self.assertEqual(
            checks["Set Piece -> Base Stats (K82 PatchTable)"]["set_pieces"],
            113,
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
