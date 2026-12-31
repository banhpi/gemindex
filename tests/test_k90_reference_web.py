#!/usr/bin/env python3
"""Integration tests for the K90 reference web export, route and UI wiring."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PIPELINE = ROOT / "data" / "research" / "k90_status_reference_pipeline"
WEB_FILE = PIPELINE / "web" / "k90_reference_web.json"
FULL_FILE = PIPELINE / "outputs" / "k90_reference.json"
VALIDATION_FILE = PIPELINE / "outputs" / "k90_validation.json"
APP_JS = ROOT / "static" / "js" / "app.js"
CSS = ROOT / "static" / "css" / "styles.css"
INDEX_HTML = ROOT / "static" / "index.html"
SERVER = ROOT / "server.py"


class K90ReferenceWebTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.payload = json.loads(WEB_FILE.read_text(encoding="utf-8"))
        cls.full = json.loads(FULL_FILE.read_text(encoding="utf-8"))
        cls.validation = json.loads(VALIDATION_FILE.read_text(encoding="utf-8"))
        cls.js = "\n".join((APP_JS.parent / name).read_text(encoding="utf-8") for name in ("reference.js", "app.js", "search.js"))
        cls.css = "\n".join((ROOT / "static" / "css" / name).read_text(encoding="utf-8") for name in ("reference.css", "styles.css", "touch.css"))
        cls.index = INDEX_HTML.read_text(encoding="utf-8")
        cls.server = SERVER.read_text(encoding="utf-8")

    def test_web_schema_and_counts(self):
        self.assertEqual(self.payload["schema"], "k90.reference.web.v1")
        self.assertTrue(self.payload["validated"])
        self.assertTrue(self.validation["all_checks_pass"])
        self.assertEqual(len(self.validation["checks"]), 27)
        counts = self.payload["counts"]
        self.assertEqual(counts["family_traits"], 39)
        self.assertEqual(counts["status_effects"], 225)
        self.assertEqual(counts["status_by_category"], {"buff": 114, "crowd_control": 4, "debuff": 107})
        self.assertEqual(counts["status_hero_skill"], 95)
        self.assertEqual(counts["status_hero_skill_rows"], 161)
        self.assertEqual(counts["status_ability_rows_total"], 646)
        self.assertEqual(counts["status_ability_rows_listed"], 601)
        self.assertEqual(counts["status_ability_rows_blank_hud_key"], 40)
        self.assertEqual(counts["status_hud_keys_total"], 230)
        self.assertEqual(counts["status_hud_keys_missing_english"], 5)
        self.assertEqual(counts["cc_immunity_bits"], 12)
        self.assertEqual(counts["damage_types"], 11)
        self.assertEqual(counts["damage_type_labels"], 44)
        self.assertEqual(counts["family_points_to_max_all"], 290)
        self.assertEqual(counts["family_max_points_config"], 150)
        self.assertEqual(len(self.payload["family_traits"]), 39)
        self.assertEqual(len(self.payload["status_effects"]), 225)
        self.assertEqual(len(self.payload["cc_immunity"]), 12)
        self.assertEqual(len(self.payload["damage_types"]), 11)
        self.assertEqual(len(self.payload["attack_type_enums"]), 3)

    def test_reference_samples(self):
        traits = {t["index"]: t for t in self.payload["family_traits"]}
        attack = traits[101001]
        self.assertEqual((attack["name"], attack["category"], attack["step"]), ("Attack Power Increase", "attack", 1))
        self.assertEqual([lv["text"] for lv in attack["levels"]], ["Attack Power +2", "Attack Power +4", "Attack Power +6", "Attack Power +8", "Attack Power +10"])
        self.assertEqual(attack["points_to_max"], 5)
        self.assertEqual(traits[305001]["name"], "Max HP Increase")
        self.assertEqual(traits[301001]["levels"][-1]["text"], "Increased Max Number of HP Potions +100")
        self.assertEqual(self.payload["family_requirement_template"], "Lv. MAX of Family Attribute Stage {0} is required.")
        self.assertTrue(all("require_template" in t for t in traits.values()))

        status = {s["hud_key"]: s for s in self.payload["status_effects"]}
        self.assertEqual((status["SKILL_HUD_BUFF_ATK_IN"]["template"], status["SKILL_HUD_BUFF_ATK_IN"]["category"]), ("Attack Power: +{0}", "buff"))
        self.assertEqual(status["SKILL_HUD_BUFF_ATK_IN"]["hero_skill"], True)
        self.assertEqual((status["SKILL_HUD_BUFF_ATK_IN_RATE"]["template"], status["SKILL_HUD_BUFF_ATK_IN_RATE"]["category"]), ("Attack Power: +{0}%", "buff"))
        self.assertEqual((status["SKILL_HUD_DEBUFF_ASPD_DE_RATE"]["template"], status["SKILL_HUD_DEBUFF_ASPD_DE_RATE"]["category"]), ("Attack Speed: -{0}%", "debuff"))
        self.assertEqual((status["SKILL_HUD_MEZ_STUN"]["template"], status["SKILL_HUD_MEZ_STUN"]["category"]), ("Stun", "crowd_control"))
        self.assertEqual((status["SKILL_HUD_BUFF_FIRE_ATK_IN"]["template"], status["SKILL_HUD_BUFF_FIRE_ATK_IN"]["hero_skill"]), ("Fire Damage: +{0}", False))
        self.assertEqual(status["SKILL_HUD_BUFF_DEF_DE"]["ability_type_codes"], ["DEF_DE", "DEF_DE_RATE"])
        self.assertNotIn("ability_row_ids", self.payload["status_effects"][0])
        self.assertNotIn("ability_type", self.payload["status_effects"][0])

        cc = {c["enum"]: c for c in self.payload["cc_immunity"]}
        self.assertEqual((cc["STUN"]["name"], cc["STUN"]["bit"], cc["STUN"]["ability_type"]), ("Stun", 4, 15002))
        self.assertEqual((cc["GRAB"]["name"], cc["GRAB"]["bit"], cc["GRAB"]["ability_type"]), ("Grab", 1024, 20000))
        self.assertEqual((cc["TAMING"]["name"], cc["TAMING"]["bit"], cc["TAMING"]["ability_type"]), ("Taming", 2048, 20008))
        self.assertEqual(sum(c["bit"] for c in cc.values()), 4095)

        damage = {d["key"]: d for d in self.payload["damage_types"]}
        fire = damage["fire"]
        self.assertEqual((fire["attack_flat"], fire["attack_rate"], fire["resistance_flat"], fire["resistance_rate"]),
                         ("Fire Damage +{0}", "Fire Damage +{0}%", "Fire Damage Resistance +{0}", "Fire Damage Resistance +{0}%"))
        self.assertEqual(fire["ability_type_codes"], {"attack_flat": "FIRE_ATK_IN", "attack_rate": "FIRE_ATK_IN_RATE", "resistance_flat": "FIRE_DEF_IN", "resistance_rate": "FIRE_DEF_IN_RATE"})
        self.assertNotIn("ability_types", fire)
        self.assertEqual(damage["melee"]["attack_flat"], "Melee Attack Power +{0}")
        self.assertEqual(damage["boss"]["resistance_flat"], "Receiving Boss Damage Resistance +{0}")
        self.assertEqual(damage["pvp_skill"]["attack_flat"], "PvP Skill Damage +{0}")
        self.assertEqual(damage["pvp_skill"]["resistance_rate"], "PvP Skill Damage Resistance +{0}%")
        self.assertEqual(damage["pvp_skill"]["ability_type_codes"]["resistance_flat"], "PVP_SKILL_DEF_IN")
        enums = {e["key"]: e for e in self.payload["attack_type_enums"]}
        self.assertEqual([(v["name"], v["value"]) for v in enums["character"]["values"]], [("Melee", 1), ("Magic", 2), ("Ranged", 3), ("Heal", 4)])
        self.assertEqual([(v["name"], v["value"]) for v in enums["monster"]["values"]], [("Melee", 0), ("Magic", 1), ("Ranged", 2)])
        self.assertEqual([(v["name"], v["value"]) for v in enums["skill"]["values"]], [("Normal", 1), ("Skill", 2)])

    def test_source_evidence_and_notes(self):
        tables = self.full["tables"]
        self.assertEqual(tables["cSkillAbilityTable"]["header_offset"], 41660902)
        self.assertEqual(tables["cSkillAbilityTable"]["count"], 716)
        self.assertEqual(tables["cFamilyAbilityTable"]["header_offset"], 33816554)
        self.assertEqual(tables["cFamilyAbilityTable"]["end_offset"], 33821416)
        self.assertEqual(tables["cFamilyAbilityLevelTable"]["header_offset"], 33821416)
        self.assertEqual(tables["cFamilyAbilityLevelTable"]["end_offset"], 33826100)
        self.assertEqual(len(tables), 3)
        self.assertEqual(self.full["config"]["family_ability_max_point"], 150)
        self.assertEqual(self.full["config"]["family_points_to_max_all"], 290)
        notes = " ".join(self.payload["notes"])
        self.assertIn("not checked in game", notes)
        self.assertIn("No damage formula", notes)
        self.assertIn("stage number", notes)
        self.assertIn("not shown", notes)

    def test_app_boot_and_helpers_wired(self):
        self.assertIn('fetch("/data/k90_reference.json")', self.js)
        self.assertIn("reference: null", self.js)
        for fn in (
            "function referenceData()", "function referenceStatusRows(data)",
            "function referenceTraitRows(data)", "function referenceDamageRows(data)",
            "function referenceFiltersHtml()", "function referenceBodyHtml()",
            "function referenceModalHtml()", "function setReferenceTab(tab)",
            "function setReferenceFilter(filter)", "function filterReferenceSearch(value)",
            "function openReference(tab)", "function refreshReferenceBody()",
        ):
            self.assertIn(fn, self.js)
        for action in ('data-act="reference-tab"', 'data-act="reference-filter"', 'data-act="reference-search"'):
            self.assertIn(action, self.js + self.index)
        self.assertIn('id="tools-btn"', self.index)
        self.assertIn('data-act="open-tools"', self.index)
        self.assertIn("Tools</span>", self.index)
        self.assertIn('aria-label="Open tools"', self.index)
        self.assertNotIn('id="reference-btn"', self.index)
        self.assertNotIn('id="home-tools"', self.index)
        self.assertIn('data-tool="reference"', self.js)
        self.assertIn('data-tool="hero-collections"', self.js)
        self.assertIn('data-tool="item-collections"', self.js)
        self.assertIn('data-tool="monster-collections"', self.js)
        self.assertIn('<div class="m-title">Game Reference</div>', self.js)
        self.assertIn('kind === "open-reference"', self.js)
        self.assertIn('kind === "reference-tab"', self.js)
        self.assertIn('kind === "reference-filter"', self.js)
        self.assertIn('kind === "reference-search"', self.js)
        self.assertIn("DB.reference = refData", self.js)
        self.assertIn("Game Reference data is not loaded", self.js)

    def test_css_and_cache_version(self):
        for cls in (
            ".modal-panel--reference", ".ref-tabs", ".ref-tab", ".ref-filter",
            ".ref-grid--status", ".ref-grid--traits", ".ref-grid--damage",
            ".ref-card", ".ref-chip", ".ref-levels", ".ref-stats",
            ".ref-cc-grid", ".ref-dmg-row", ".ref-attack-grid", ".ref-limits",
        ):
            self.assertIn(cls, self.css)
        last_mobile = self.css.rfind("@media (max-width: 600px)")
        base_start = self.css.find("/* ---------------- K90 status effect, trait and damage-type reference")
        self.assertGreater(base_start, 0, "K90 base CSS block must exist")
        self.assertLess(base_start, last_mobile, "K90 base CSS must come before the last 600px block")
        tail = self.css[last_mobile:]
        for rule in (
            ".ref-tabs { gap: 4px; }",
            ".ref-tab { flex: 1 1 auto; justify-content: center; font-size: 12px; padding: 8px 9px; }",
            ".ref-stats { grid-template-columns: repeat(2, minmax(0, 1fr)); }",
            ".ref-grid--status, .ref-grid--traits, .ref-grid--damage { grid-template-columns: 1fr; }",
            ".ref-dmg-row { flex-direction: column; gap: 2px; }",
            ".ref-dmg-tag { width: auto; }",
        ):
            self.assertIn(rule, tail)
        self.assertIn(".modal-panel--reference { --modal-width: min(980px, 96vw); }", self.css)
        self.assertIn(".modal-panel--reference { --modal-width: 100%; }", self.css)
        self.assertIn("reference.css?v=36", self.index)
        self.assertIn("styles.css?v=51", self.index)

    def test_server_route_serves_export(self):
        self.assertIn('@app.get("/data/k90_reference.json")', self.server)
        self.assertIn("k90_reference_web.json", self.server)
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
        response = TestClient(server.app).get("/data/k90_reference.json")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["schema"], "k90.reference.web.v1")
        self.assertEqual(len(payload["family_traits"]), 39)
        self.assertEqual(len(payload["status_effects"]), 225)
        self.assertEqual(len(payload["damage_types"]), 11)

    def test_packaging_and_updater_wiring(self):
        web_rel = "data/research/k90_status_reference_pipeline/web/k90_reference_web.json"
        package = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
        self.assertIn(web_rel, package["build"]["files"])
        android = (ROOT / "android" / "build_apk.py").read_text(encoding="utf-8")
        self.assertIn('"data/k90_reference.json": "data/research/k90_status_reference_pipeline/web/k90_reference_web.json"', android)
        self.assertIn(web_rel, (ROOT / "tools" / "release_package.py").read_text(encoding="utf-8"))
        if not (ROOT / "updater" / "manifest.py").is_file():
            return
        if str(ROOT) not in sys.path:
            sys.path.insert(0, str(ROOT))
        from updater.manifest import production_manifest

        manifest = production_manifest()
        steps = {s.id: s for s in manifest.steps}
        self.assertIn("k90_reference", steps)
        self.assertIn("k90_reference_web", steps)
        self.assertEqual(steps["k90_reference"].script, "data/research/k90_status_reference_pipeline/build_k90_reference.py")
        self.assertEqual(steps["k90_reference_web"].script, "data/research/k90_status_reference_pipeline/build_k90_web.py")
        self.assertIn("data/research/k90_status_reference_pipeline/outputs/k90_reference.json", steps["k90_reference"].outputs)
        self.assertIn("data/research/k90_status_reference_pipeline/outputs/k90_validation.json", steps["k90_reference"].outputs)
        self.assertIn(web_rel, steps["k90_reference_web"].outputs)
        self.assertIn("data/research/k90_status_reference_pipeline/outputs/k90_reference.json", manifest.outputs())
        self.assertIn(web_rel, manifest.outputs())
        diffs = (ROOT / "updater" / "diffs.py").read_text(encoding="utf-8")
        self.assertIn("data/research/k90_status_reference_pipeline/outputs/k90_reference.json", diffs)
        self.assertIn('details["k90_reference"]', diffs)

    def test_ui_behavior(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node unavailable")
        result = subprocess.run([node, str(ROOT / "tests" / "test_k90_reference_ui.js")], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
