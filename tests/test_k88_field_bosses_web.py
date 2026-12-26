#!/usr/bin/env python3
"""Integration tests for the K88 Field Boss web export, route and UI wiring."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PIPELINE = ROOT / "data" / "research" / "k88_field_bosses_pipeline"
WEB_FILE = PIPELINE / "web" / "k88_field_bosses_web.json"
APP_JS = ROOT / "static" / "js" / "app.js"
CSS = ROOT / "static" / "css" / "styles.css"
INDEX_HTML = ROOT / "static" / "index.html"
SERVER = ROOT / "server.py"


class K88FieldBossesWebTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.payload = json.loads(WEB_FILE.read_text(encoding="utf-8"))
        cls.js = APP_JS.read_text(encoding="utf-8")
        cls.css = CSS.read_text(encoding="utf-8")
        cls.index = INDEX_HTML.read_text(encoding="utf-8")
        cls.server = SERVER.read_text(encoding="utf-8")

    def test_web_schema_and_counts(self):
        self.assertEqual(self.payload["schema"], "k88.field_bosses.web.v1")
        self.assertTrue(self.payload["validated"])
        counts = self.payload["counts"]
        self.assertEqual(counts["field_bosses"], 18)
        self.assertEqual(counts["with_native_map"], 18)
        self.assertEqual(counts["map_entries"], 19)
        self.assertEqual(counts["with_one_spawn_point_per_map_entry"], 19)
        self.assertEqual(counts["total_spawn_points"], 19)
        self.assertEqual(counts["total_drop_links"], 381)
        self.assertEqual(counts["immunity_enum_bits"], 12)
        self.assertEqual(counts["all_bits_mask"], 4095)
        self.assertEqual(counts["mask_distribution"], {"4087": 18})
        self.assertEqual(counts["timer_fields"], 0)
        self.assertEqual(counts["behaviour_in_game_verified"], 0)
        self.assertEqual(len(self.payload["bosses"]), 18)
        self.assertFalse(self.payload["aggression_check"]["settled_in_game"])
        self.assertEqual(self.payload["aggression_check"]["procedure"], "docs/AGGRESSIVE_TYPE_INGAME_CHECK_2026-12-25.md")

    def test_immunity_payload(self):
        bits = self.payload["immunity"]["bits"]
        self.assertEqual(len(bits), 12)
        self.assertEqual([(b["name"], b["bit"], b["label"]) for b in bits], [
            ("KNOCKBACK", 1, "Knockback"), ("KNOCKDOWN", 2, "Knockdown"), ("STUN", 4, "Stun"), ("TAUNT", 8, "Taunt"),
            ("HOLD", 16, "Hold"), ("FROZEN", 32, "Frozen"), ("STONE", 64, "Stone"), ("SLEEP", 128, "Sleep"),
            ("PARALYZED", 256, "Paralyzed"), ("FEAR", 512, "Fear"), ("GRAB", 1024, "Grab"), ("TAMING", 2048, "Taming"),
        ])
        self.assertEqual(self.payload["immunity"]["all_bits_mask"], 4095)
        self.assertIn("INFERRED", self.payload["immunity"]["confidence"])
        for boss in self.payload["bosses"]:
            imm = boss["immunity"]
            self.assertEqual((imm["mask"], imm["raw_hex"]), (4087, "0xFF7"))
            self.assertEqual(len(imm["immune"]), 11)
            self.assertEqual(imm["immune"][0], "Knockback")
            self.assertEqual(imm["immune"][-1], "Taming")
            self.assertEqual(imm["not_immune"], ["Taunt"])
            self.assertEqual(imm["unknown_bits"], 0)

    def test_boss_samples(self):
        bosses = {b["id"]: b for b in self.payload["bosses"]}
        hill = bosses[220001]
        self.assertEqual((hill["name"], hill["level"]), ("Hill Giant", 13))
        self.assertEqual((hill["stats"]["max_hp"], hill["stats"]["exp"], hill["stats"]["mez_immunity"]), (1070016, 144, 4087))
        self.assertEqual(hill["maps"][0]["map_name"], "Ferruccio Junction")
        self.assertEqual(hill["maps"][0]["app_map_id"], "map::WORLD_REBOLDOEUXBATTLE4_01")
        self.assertEqual(hill["maps"][0]["spawn_point_count"], 1)
        self.assertEqual(hill["maps"][0]["divisions"], [49])
        self.assertEqual(hill["loot"][0]["name"], "Bronze Bar")
        muertos = bosses[220022]
        self.assertEqual((muertos["name"], muertos["level"]), ("Muertos Chief", 90))
        self.assertEqual(muertos["maps"][0]["map_name"], "Land of the Dead")
        self.assertEqual(muertos["maps"][0]["app_map_id"], "map::WORLD_LOSTOLDOSBATTLE_01")
        demonio = bosses[220024]
        self.assertEqual(len(demonio["maps"]), 2)
        self.assertEqual([m["world_key"] for m in demonio["maps"]], ["WORLD_DEADMANGROUND_03", "WORLD_DEADMANGROUND_04"])
        hollow = bosses[220015]
        self.assertEqual((hollow["name"], hollow["level"]), ("Hollow Footman Captain", 82))
        self.assertEqual((hollow["maps"][0]["app_map_id"], hollow["maps"][0]["spawn_points"][0]["spawn_index"]), ("map::WORLD_TORSCHEDUNGEON_01", 174))
        self.assertTrue(hollow["maps"][0]["spawn_points"][0]["on_land"])
        mighty = bosses[220016]
        self.assertEqual((mighty["name"], mighty["level"]), ("Mighty Victor", 84))
        self.assertEqual((mighty["maps"][0]["app_map_id"], mighty["maps"][0]["spawn_points"][0]["spawn_index"]), ("map::WORLD_TORSCHEDUNGEON4_01", 151))
        self.assertTrue(mighty["maps"][0]["spawn_points"][0]["on_land"])
        for boss in self.payload["bosses"]:
            self.assertFalse(boss["behaviour"]["in_game_verified"])
            self.assertEqual(boss["behaviour"]["aggressive_label"], "Non-aggressive")
            keys = {k.lower() for k in boss}
            self.assertFalse(any(t in k for k in keys for t in ("timer", "respawn", "schedule")))

    def test_app_boot_and_helpers_wired(self):
        self.assertIn('fetch("/data/k88_field_bosses.json")', self.js)
        self.assertIn("fieldBosses: null", self.js)
        for fn in (
            "function immunityBits()", "function immunityDecode(mask)", "function immunityBlockHtml(mask)",
            "function bossData()", "function bossList()", "function bossSearchText(b)", "function bossCard(b)",
            "function bossViewHtml(list)",
        ):
            self.assertIn(fn, self.js)
        self.assertIn("Field Boss export is not loaded", self.js)
        self.assertIn("Open spawn table (map)", self.js)
        self.assertIn("No boss timer, respawn time or schedule is included.", self.js)
        self.assertIn("AGGRESSIVE_TYPE stays an AI flag until an in-game check is done.", self.js)
        self.assertIn("immunityBlockHtml(s.mez_immunity)", self.js)

    def test_index_subnav_and_css(self):
        self.assertIn('data-sub="bosses"', self.index)
        self.assertIn("styles.css?v=18", self.index)
        self.assertIn(".monster-stat-tile .v--long", self.css)
        for cls in (".k88-boss-card", ".k88-immunity", ".k88-immunity--profile", ".k88-mask", ".k88-stat-row", ".k88-boss-actions", ".k88-boss-note", ".k88-immunity-note"):
            self.assertIn(cls, self.css)
        self.assertIn(".k88-stat-row { grid-template-columns: repeat(2, minmax(0, 1fr)); }", self.css.split("@media (max-width: 600px)")[-1])

    def test_server_route_serves_export(self):
        self.assertIn('@app.get("/data/k88_field_bosses.json")', self.server)
        self.assertIn("k88_field_bosses_web.json", self.server)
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
        response = TestClient(server.app).get("/data/k88_field_bosses.json")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["schema"], "k88.field_bosses.web.v1")
        self.assertEqual(len(payload["bosses"]), 18)

    def test_ui_behavior(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node unavailable")
        result = subprocess.run([node, str(ROOT / "tests" / "test_k88_field_bosses_ui.js")], capture_output=True, text=True)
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
        self.assertEqual(inventory["Field Bosses + Immunity Decode (K88)"]["record_count"], 18)
        checks = {check["name"]: check for check in report["relationship_checks"]}
        check = checks["Field Boss -> Native Map + Immunity Decode (K88)"]
        self.assertEqual(check["status"], "PASS")
        self.assertEqual(check["field_bosses"], 18)
        self.assertEqual(check["map_entries"], 19)
        self.assertEqual(check["total_spawn_points"], 19)
        self.assertEqual(check["timer_fields"], 0)
        self.assertEqual(check["mask_4087"]["not_immune"], ["Taunt"])
        self.assertEqual(len(check["mask_4087"]["immune"]), 11)


if __name__ == "__main__":
    unittest.main(verbosity=2)
