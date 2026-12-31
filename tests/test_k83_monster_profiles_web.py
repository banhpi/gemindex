#!/usr/bin/env python3
"""Integration tests for the K83 monster profiles web export, route and UI wiring."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PIPELINE = ROOT / "data" / "research" / "k83_monster_profiles_pipeline"
WEB_FILE = PIPELINE / "web" / "k83_monster_profiles_web.json"
APP_JS = ROOT / "static" / "js" / "app.js"
CSS = ROOT / "static" / "css" / "styles.css"
INDEX_HTML = ROOT / "static" / "index.html"
SERVER = ROOT / "server.py"


class K83MonsterProfilesWebTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.payload = json.loads(WEB_FILE.read_text(encoding="utf-8"))
        cls.js = APP_JS.read_text(encoding="utf-8")
        cls.css = CSS.read_text(encoding="utf-8")
        cls.index = INDEX_HTML.read_text(encoding="utf-8")
        cls.server = SERVER.read_text(encoding="utf-8")

    def test_web_schema_and_counts(self):
        self.assertEqual(self.payload["schema"], "k83.monster_profiles.web.v1")
        self.assertTrue(self.payload["validated"])
        counts = self.payload["counts"]
        self.assertEqual(counts["native_monster_rows"], 1298)
        self.assertEqual(counts["aggressive"], 618)
        self.assertEqual(counts["non_aggressive"], 680)
        self.assertEqual(counts["native_with_linked_description"], 20)
        self.assertEqual(counts["dataset_monsters"], 1303)
        self.assertEqual(counts["dataset_monsters_with_profile"], 1204)
        self.assertEqual(counts["dataset_monsters_missing_profile"], 99)
        self.assertEqual(counts["dataset_items"], 1105)
        self.assertEqual(counts["items_in_item_basic_table"], 760)
        self.assertEqual(counts["items_with_description"], 375)
        self.assertEqual(counts["equipment_dataset_items"], 502)
        self.assertEqual(counts["equipment_with_k82_row"], 376)
        self.assertEqual(counts["equipment_without_k82_row"], 126)

    def test_reference_samples_in_web_payload(self):
        wolf = self.payload["profiles"]["10116"]
        self.assertEqual(wolf["stats"]["max_hp"], 26)
        self.assertEqual(wolf["stats"]["atk"], 2)
        self.assertEqual(wolf["stats"]["exp"], 82)
        self.assertEqual(wolf["stats"]["hit"], 34)
        self.assertEqual(wolf["stats"]["eva"], 1)
        self.assertEqual(wolf["attack_type"], "Melee")
        self.assertEqual(wolf["behaviour"]["aggressive_label"], "Non-aggressive")
        self.assertEqual(wolf["description_status"], "name_duplicate")
        muertos = self.payload["profiles"]["220022"]
        self.assertEqual(muertos["stats"]["max_hp"], 21075840)
        self.assertEqual(muertos["stats"]["atk"], 463)
        self.assertEqual(muertos["stats"]["def"], 69)
        self.assertEqual(muertos["stats"]["exp"], 5989)
        self.assertEqual(muertos["stats"]["hit"], 210)
        self.assertEqual(muertos["stats"]["eva"], 139)
        self.assertEqual(muertos["stats"]["cri"], 375)
        self.assertEqual(muertos["attack_type"], "Magic")
        abyss = self.payload["profiles"]["240016"]
        self.assertEqual(abyss["behaviour"]["aggressive_tag"], "aggressive")
        self.assertIn("Abyss, the incarnation of hell", abyss["description"])
        self.assertEqual(self.payload["items"]["4020110001"]["description_status"], "description_en")
        self.assertEqual(self.payload["items"]["4010910003"]["description_status"], "missing_item_table_row")

    def test_app_boot_and_helpers_wired(self):
        self.assertIn('fetch("/data/k83_monster_profiles.json")', self.js)
        self.assertIn("monsterProfiles: null", self.js)
        self.assertIn("function monsterProfileFor(id)", self.js)
        self.assertIn("function itemProfileFor(id)", self.js)
        self.assertIn("function monsterAggroBadgeHtml(profile)", self.js)
        self.assertIn("function monsterProfileCardHtml(id, m)", self.js)
        self.assertIn("function itemDescriptionSectionHtml(id)", self.js)
        self.assertIn("monsterProfileCardHtml(id, m)", self.js)
        self.assertIn("itemDescriptionSectionHtml(id)", self.js)
        self.assertIn("aggro-badge--aggressive", self.js)
        self.assertIn("aggro-badge--nonaggressive", self.js)

    def test_css_and_cache_version_wired(self):
        self.assertIn(".monster-card", self.css)
        self.assertIn(".monster-stat-grid", self.css)
        self.assertIn(".badge.aggro-badge--aggressive", self.css)
        block = self.css.split(".badge.aggro-badge--aggressive")[1].split("}")[0]
        self.assertIn("rgba(220, 38, 38", block)
        self.assertIn(".item-desc", self.css)
        self.assertIn("styles.css?v=51", self.index)
        self.assertNotIn("styles.css?v=17", self.index)

    def test_server_route_serves_export(self):
        self.assertIn('@app.get("/data/k83_monster_profiles.json")', self.server)
        self.assertIn("K83_MONSTER_PROFILES_WEB_FILE", self.server)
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
        response = TestClient(server.app).get("/data/k83_monster_profiles.json")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["schema"], "k83.monster_profiles.web.v1")
        self.assertEqual(len(payload["profiles"]), 1298)
        self.assertEqual(len(payload["items"]), 1105)

    def test_ui_behavior(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node unavailable")
        result = subprocess.run(
            [node, str(ROOT / "tests" / "test_k83_monster_profiles_ui.js")],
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
        self.assertIn("Monster Profiles", inventory)
        self.assertEqual(inventory["Monster Profiles"]["record_count"], 1298)
        self.assertIn("Item Descriptions", inventory)
        self.assertEqual(inventory["Item Descriptions"]["record_count"], 1105)
        self.assertIn("Equipment Audit", inventory)
        self.assertEqual(inventory["Equipment Audit"]["record_count"], 126)
        checks = {check["name"]: check for check in report["relationship_checks"]}
        self.assertEqual(checks["Monster Profile -> AI Common Behaviour (K83 PatchTable)"]["status"], "PASS")
        self.assertEqual(checks["Monster Profile -> AI Common Behaviour (K83 PatchTable)"]["native_monsters"], 1298)
        self.assertEqual(checks["Item -> Description Audit (K83 PatchTable)"]["status"], "PASS")
        self.assertEqual(checks["Equipment -> Base Stats + Description Audit (K83)"]["status"], "PASS")


if __name__ == "__main__":
    unittest.main(verbosity=2)
