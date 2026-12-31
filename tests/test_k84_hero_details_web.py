#!/usr/bin/env python3
"""Integration tests for the K84 hero details web export, route and UI wiring."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PIPELINE = ROOT / "data" / "research" / "k84_hero_details_pipeline"
WEB_FILE = PIPELINE / "web" / "k84_hero_details_web.json"
APP_JS = ROOT / "static" / "js" / "app.js"
CSS = ROOT / "static" / "css" / "styles.css"
INDEX_HTML = ROOT / "static" / "index.html"
SERVER = ROOT / "server.py"


class K84HeroDetailsWebTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.payload = json.loads(WEB_FILE.read_text(encoding="utf-8"))
        cls.js = APP_JS.read_text(encoding="utf-8")
        cls.css = CSS.read_text(encoding="utf-8")
        cls.index = INDEX_HTML.read_text(encoding="utf-8")
        cls.server = SERVER.read_text(encoding="utf-8")

    def test_web_schema_and_counts(self):
        self.assertEqual(self.payload["schema"], "k84.hero_details.web.v1")
        self.assertTrue(self.payload["validated"])
        counts = self.payload["counts"]
        self.assertEqual(counts["heroes_total"], 149)
        self.assertEqual(counts["heroes_with_stats"], 75)
        self.assertEqual(counts["heroes_missing_stats"], 74)
        self.assertEqual(counts["hero_tier_rows"], 150)
        self.assertEqual(counts["skill_upgrade_cost_levels"], 15)
        self.assertEqual(counts["hero_pieces_to_max_active_skill"], 23)
        self.assertEqual(counts["skills_total"], 1294)
        self.assertEqual(counts["skills_with_readable_desc"], 1036)
        self.assertEqual(counts["skills_missing_desc_template"], 258)
        self.assertEqual(counts["placeholder_tokens_unresolved"], 16)
        self.assertEqual(counts["skills_with_unresolved_tokens"], 9)
        self.assertEqual(counts["milliseconds_to_seconds_conversions"], 209)
        self.assertEqual(counts["skill_levels_with_readable_desc"], 12460)
        self.assertEqual(counts["level_placeholder_tokens_total"], 19875)
        self.assertEqual(counts["level_placeholder_tokens_resolved"], 19635)
        self.assertEqual(counts["level_placeholder_tokens_unresolved"], 240)
        self.assertEqual(counts["level_milliseconds_to_seconds_conversions"], 3135)
        self.assertEqual(counts["skill_levels_with_unresolved_tokens"], 135)
        self.assertEqual(counts["skills_with_unresolved_level_tokens"], 7)
        self.assertEqual(len(self.payload["heroes"]), 75)
        self.assertEqual(len(self.payload["skills"]), 1294)
        costs = self.payload["skill_upgrade_costs"]
        self.assertEqual([c["level"] for c in costs], list(range(1, 16)))
        self.assertEqual(costs[5]["hero_pieces"], 1)
        self.assertEqual(costs[5]["require_character_levels"], [25, 35, 45, 55])
        self.assertEqual(sum(c["hero_pieces"] for c in costs if c["level"] >= 2), 23)
        self.assertNotIn("GARCIA", self.payload["heroes"])
        self.assertNotIn("GRANDIES2", self.payload["heroes"])
        hellgate = self.payload["heroes"]["HELLGATEHUNTER"]
        self.assertEqual(hellgate["character_index"], 1014400100)
        self.assertEqual([t["tier"] for t in hellgate["tiers"]], [0, 1])
        self.assertEqual(hellgate["tiers"][0]["stances"], [1149101, 1149102])
        self.assertEqual(hellgate["awakening_group"], 3)
        self.assertEqual(len(self.payload["stat_fields"]), 10)

    def test_reference_samples_in_web_payload(self):
        retiff = self.payload["heroes"]["RETIFF"]
        self.assertEqual([t["tier"] for t in retiff["tiers"]], [0, 1])
        stats = retiff["tiers"][0]["stats"]
        self.assertEqual((stats["ATK"], stats["DEF"], stats["HIT"], stats["EVA"]), (8, 35, 43, 39))
        self.assertEqual((stats["CRI"], stats["CRI_RES"], stats["HP_REGEN"], stats["SP_REGEN"], stats["MHP"], stats["MSP"]), (61, 61, 2, 2, 223, 60))
        growth = retiff["tiers"][0]["growth"]
        self.assertEqual((growth["ATK"], growth["DEF"], growth["HIT"], growth["EVA"], growth["CRI"], growth["CRI_RES"], growth["MHP"], growth["MSP"]), (1, 2, 1, 1, 1, 1, 30, 6))
        self.assertEqual([p["max_level"] for p in retiff["promotion"]], [60, 80])
        self.assertEqual(retiff["awakening_group"], 1)
        self.assertEqual(len(retiff["awakening"]), 10)
        self.assertEqual(retiff["awakening"][0]["stats"]["ATK"], 4)
        self.assertEqual(retiff["awakening"][0]["price_item_index"], 103)
        self.assertEqual(retiff["awakening"][0]["price_value"], 600000)
        self.assertEqual(retiff["awakening"][0]["need_character_card_value"], 1)

        deep = next(s for s in self.payload["skills"].values() if s.get("code") == "DeepStraight")
        self.assertEqual(deep["name"], "Deep-Straight")
        self.assertIn("185", deep["readable"])
        self.assertIn("10 seconds", deep["readable"])
        self.assertTrue(any(s.get("conversion") == "milliseconds_to_seconds" for s in deep["substitutions"]))
        self.assertEqual(len(deep["levels"]), 15)
        self.assertEqual(deep["levels"][0]["level"], 1)
        self.assertEqual(deep["levels"][0]["abilities"][0], [1, "Active_Hit", [185, 185, 0, 0, 0]])
        self.assertIn("Active_Hit", [s.get("ability_code") for s in deep["substitutions"]])
        lv6 = deep["levels"][5]
        self.assertEqual((lv6["level"], lv6["req"], lv6["sp"], lv6["range"], lv6["targets"]), (6, 25, 13, 2.5, 1))
        self.assertIn("additional 234 damage", lv6["readable"])
        self.assertIn("10 seconds", lv6["readable"])
        self.assertEqual(lv6["substitutions"][0]["raw"], 234)
        self.assertEqual(lv6["unresolved"], [])
        self.assertIn("additional 358 damage", deep["levels"][14]["readable"])

        unresolved = [s for s in self.payload["skills"].values() if s.get("unresolved")]
        self.assertEqual(len(unresolved), 9)
        self.assertEqual(
            {s["code"] for s in unresolved},
            {"TornadoHolding_Spawn", "FlameGround_Spawn", "NaturalDisaster_Spawn", "SealSheaveGround_Spawn", "BlizzardSweeper_Spawn", "Palude_Spawn", "NapalmStrike_Spawn"},
        )
        self.assertEqual(
            {s["name"] for s in unresolved},
            {"Tornado Holding", "Flame Ground", "Three Calamities", "Sheave Ground", "Blizzard Sweeper", "Palude", "Napalm Strike"},
        )
        self.assertEqual(sum(len(s["unresolved"]) for s in unresolved), 16)
        for skill in unresolved:
            self.assertIn("ABILITY_", skill["readable"])
            self.assertEqual(skill["kind"], "active")
            self.assertEqual(sum(1 for lv in skill["levels"] if lv.get("unresolved")), len(skill["levels"]))
        unresolved_levels = [lv for s in self.payload["skills"].values() for lv in s.get("levels") or [] if lv.get("unresolved")]
        self.assertEqual(len(unresolved_levels), 135)
        self.assertEqual(sum(len(lv["unresolved"]) for lv in unresolved_levels), 240)
        missing = [s for s in self.payload["skills"].values() if s.get("desc_missing")]
        self.assertEqual(len(missing), 258)

    def test_app_boot_and_helpers_wired(self):
        self.assertIn('fetch("/data/k84_hero_details.json")', self.js)
        self.assertIn("heroDetails: null", self.js)
        for fn in (
            "function k84SkillEntry(skill)",
            "function k84ReadableHtml(text)",
            "function k84ValueChipsHtml(detail, opts)",
            "function k84UnresolvedHtml(tokens, scope)",
            "function k84LevelByNumber(detail, level)",
            "function k84SkillUpgradeCostMap()",
            "function k84SkillPiecesAtLevel(level, costMap)",
            "function k84SkillPiecesToMax(detail, costMap)",
            "function k84SkillPiecesBreakdown(summary)",
            "function k84HeroSkillPiecesSummary(stances)",
            "function k84LevelSliderHtml(detail, skillIndex)",
            "function updateK84Slider(input)",
            "function k84DefaultTab(heroDetail)",
            "function switchHeroTab(act)",
            "function k84OverviewHtml(active, heroDetail, stances)",
            "function k84StatsHtml(active, heroDetail)",
            "function k84CompareHintHtml()",
            "function syncHeroCompareUi()",
            "function toggleHeroCompareMode()",
            "function pickHeroForCompare(id)",
            "function k84HeroBaseStats(heroDetail)",
            "function k84HeroMaxStats(heroDetail)",
            "function k84CompareComboHtml(slot, selectedId)",
            "function filterHeroCompareCombo(input, showAll)",
            "function chooseHeroCompareOption(option)",
            "function syncHeroCompareInputs()",
            "function k84CompareCardHtml(hero, mode, side)",
            "function openHeroCompare()",
            "function setHeroCompareMode(mode)",
            "function setHeroComparePick(slot, id)",
            "function swapHeroCompare()",
        ):
            self.assertIn(fn, self.js)
        self.assertIn('data-act="hero-tab"', self.js)
        self.assertIn("k84SkillEntry(s)", self.js)
        self.assertIn("k84SkillEntry(stance.passive)", self.js)
        self.assertIn("Hero details export not loaded", self.js)

    def test_css_and_cache_version_wired(self):
        for cls in (".k84-tabs", ".k84-tab", ".k84-panel", ".k84-stat-grid", ".k84-stat-card", ".k84-skill-readable", ".k84-readable-head", ".k84-chip-delta", ".k84-fact-delta", ".k84-ability-delta", ".k84-level-slider", ".k84-range", ".k84-level-pane", ".k84-passive-desc", ".k84-awaken-row", ".k84-missing-box", ".k84-compare-toolbar", ".k84-compare-toggle", ".k84-compare-hint", ".k84-compare-pick-btn", ".k84-compare-selectable", ".k84-compare-picked", ".k84-compare-combo", ".k84-compare-input", ".k84-compare-list", ".k84-compare-option", ".k84-compare-mode-btn", ".k84-compare-swap", ".k84-compare-grid", ".k84-compare-card", ".k84-compare-stat"):
            self.assertIn(cls, self.css, cls)
        self.assertNotIn(".k84-compare-bar", self.css)
        for helper in ("k84CompareHintHtml()", "k84CompareComboHtml(", "k84HeroMaxStats(", "openHeroCompare()", 'kind === "hero-compare-toggle"', 'kind === "hero-compare-select"', 'kind === "hero-compare-option"', 'kind === "hero-compare-swap"', "filterHeroCompareCombo(", "syncHeroCompareInputs()", "k84CompareStatsHtml("):
            self.assertIn(helper, self.js, helper)
        self.assertNotIn("k84CompareBarHtml", self.js)
        self.assertIn('id="hero-compare-bar"', self.index)
        self.assertIn('data-act="hero-compare-toggle"', self.index)
        self.assertIn("styles.css?v=51", self.index)
        self.assertNotIn("styles.css?v=17", self.index)
        self.assertNotIn("styles.css?v=15", self.index)
        self.assertNotIn("styles.css?v=14", self.index)
        self.assertNotIn("styles.css?v=13", self.index)
        self.assertNotIn("styles.css?v=12", self.index)
        self.assertNotIn("styles.css?v=10", self.index)
        self.assertIn("@media (max-width: 600px)", self.css.split(".k84-tabs")[1].split("/* ---------------- Crafting recipes")[0])

    def test_server_route_serves_export(self):
        self.assertIn('@app.get("/data/k84_hero_details.json")', self.server)
        self.assertIn("K84_HERO_DETAILS_WEB_FILE", self.server)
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
        client = TestClient(server.app)
        response = client.get("/data/k84_hero_details.json")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["schema"], "k84.hero_details.web.v1")
        self.assertEqual(len(payload["heroes"]), 75)
        self.assertEqual(len(payload["skills"]), 1294)
        route85 = client.get("/data/k85_enhancement.json")
        self.assertEqual(route85.status_code, 200)
        self.assertEqual(route85.json()["schema"], "k85.enhancement.web.v1")

    def test_ui_behavior(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node unavailable")
        for script in ("test_k84_hero_details_ui.js", "test_k85_enhancement_ui.js"):
            result = subprocess.run([node, str(ROOT / "tests" / script)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_js_syntax(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node unavailable")
        result = subprocess.run([node, "--check", str(APP_JS)], capture_output=True, text=True)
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
        self.assertIn("Hero Details (K84)", inventory)
        self.assertEqual(inventory["Hero Details (K84)"]["record_count"], 149)
        checks = {check["name"]: check for check in report["relationship_checks"]}
        k84 = checks["Hero -> Base Stats + Readable Skills (K84 PatchTable)"]
        self.assertEqual(k84["status"], "PASS")
        self.assertEqual(k84["heroes_with_stats"], 75)
        self.assertEqual(k84["heroes_missing_stats"], 74)
        self.assertEqual(k84["hero_tier_rows"], 150)
        self.assertEqual(k84["skills_total"], 1294)
        self.assertEqual(k84["skills_with_readable_desc"], 1036)
        self.assertEqual(k84["unresolved_tokens"], 16)
        self.assertEqual(k84["skills_with_unresolved_tokens"], 9)
        self.assertEqual(checks["Item -> Enhancement Ladder (K85 PatchTable)"]["status"], "PASS")
        self.assertEqual(checks["Enhancement Output / Upgrade -> Item Name Coverage (K85)"]["status"], "PASS")


if __name__ == "__main__":
    unittest.main(verbosity=2)
