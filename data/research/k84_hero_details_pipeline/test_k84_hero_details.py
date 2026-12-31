#!/usr/bin/env python3
"""Tests for the K84 hero details pipeline (fresh rebuild + key data facts)."""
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
BUILDER = HERE / "build_k84_hero_details.py"
WEB_BUILDER = HERE / "build_k84_web.py"
OUTPUTS = HERE / "outputs"
WEB_FILE = HERE / "web" / "k84_hero_details_web.json"
JSON_OUTPUTS = (
    "k84_hero_details.json",
    "k84_skill_readability_audit.json",
    "k84_validation.json",
)
CSV_OUTPUTS = ("k84_hero_stats.csv", "k84_skill_values.csv")


class K84PipelineTests(unittest.TestCase):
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
        cls.rebuild_web = tmp / "k84_hero_details_web.json"
        cls.web_run = subprocess.run(
            [sys.executable, str(WEB_BUILDER), "--out-dir", str(cls.rebuild_out), "--out", str(cls.rebuild_web)],
            cwd=ROOT, capture_output=True, text=True, env=env,
        ) if cls.builder_run.returncode == 0 else None
        cls.full = json.loads((OUTPUTS / "k84_hero_details.json").read_text(encoding="utf-8"))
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
        self.assertEqual(len(validation["checks"]), 38)
        self.assertTrue(all(check.get("pass") for check in validation["checks"]))
        counts = self.full["counts"]
        self.assertEqual(counts["heroes_total"], 149)
        self.assertEqual(counts["heroes_with_stats"], 75)
        self.assertEqual(counts["heroes_missing_stats"], 74)
        self.assertEqual(counts["hero_tier_rows"], 150)
        self.assertEqual(counts["hero_promotion_rows"], 150)
        self.assertEqual(counts["hero_awakening_rows"], 750)
        self.assertEqual(counts["global_character_level_rows"], 150)
        self.assertEqual(counts["skill_upgrade_cost_levels"], 15)
        self.assertEqual(counts["hero_pieces_to_max_active_skill"], 23)
        self.assertEqual(counts["unattached_level_character_indexes"], [])
        self.assertEqual(counts["skills_total"], 1294)
        self.assertEqual(counts["active_skills"], 1028)
        self.assertEqual(counts["passive_skills"], 266)
        self.assertEqual(counts["active_skills_with_desc_template"], 816)
        self.assertEqual(counts["active_skills_missing_desc_template"], 212)
        self.assertEqual(counts["passive_skills_with_desc_template"], 220)
        self.assertEqual(counts["skills_with_desc_template"], 1036)
        self.assertEqual(counts["skills_with_readable_desc"], 1036)
        self.assertEqual(counts["skills_missing_desc_template"], 258)
        self.assertEqual(counts["placeholder_tokens_total"], 1325)
        self.assertEqual(counts["placeholder_tokens_resolved"], 1309)
        self.assertEqual(counts["placeholder_tokens_unresolved"], 16)
        self.assertEqual(counts["milliseconds_to_seconds_conversions"], 209)
        self.assertEqual(counts["skills_with_unresolved_tokens"], 9)
        self.assertEqual(counts["skill_level_rows"], 15686)
        self.assertEqual(counts["skill_value_rows"], 22817)
        self.assertEqual(counts["description_conflicts"], 0)
        self.assertEqual(counts["skill_levels_with_readable_desc"], 12460)
        self.assertEqual(counts["skill_levels_missing_desc_template"], 3226)
        self.assertEqual(counts["level_placeholder_tokens_total"], 19875)
        self.assertEqual(counts["level_placeholder_tokens_resolved"], 19635)
        self.assertEqual(counts["level_placeholder_tokens_unresolved"], 240)
        self.assertEqual(counts["level_milliseconds_to_seconds_conversions"], 3135)
        self.assertEqual(counts["skill_levels_with_unresolved_tokens"], 135)
        self.assertEqual(counts["skills_with_unresolved_level_tokens"], 7)
        self.assertEqual(len(self.full["hero_gaps"]), 74)

    def test_retiff_stats_growth_and_awakening(self):
        retiff = self.full["hero_stats"]["RETIFF"]
        self.assertTrue(retiff["has_stats"])
        self.assertEqual(len(retiff["tiers"]), 2)
        tier0 = retiff["tiers"][0]
        self.assertEqual(tier0["stats"], {
            "ATK": 8, "DEF": 35, "HIT": 43, "EVA": 39, "CRI": 61,
            "CRI_RES": 61, "HP_REGEN": 2, "SP_REGEN": 2, "MHP": 223, "MSP": 60,
        })
        self.assertEqual(tier0["growth"], {
            "ATK": 1, "DEF": 2, "HIT": 1, "EVA": 1, "CRI": 1,
            "CRI_RES": 1, "HP_REGEN": 0, "SP_REGEN": 0, "MHP": 30, "MSP": 6,
        })
        self.assertEqual([p["max_level"] for p in retiff["promotion"]], [60, 80])
        self.assertEqual([p["require_money"] for p in retiff["promotion"]], [0, 100000])
        self.assertEqual(retiff["awakening_group"], 1)
        self.assertEqual(len(retiff["awakening_add_stats"]), 10)
        first_awaken = retiff["awakening_add_stats"][0]
        self.assertEqual(first_awaken["level"], 1)
        self.assertEqual(first_awaken["stats"]["ATK"], 4)
        self.assertEqual(first_awaken["stats"]["MHP"], 100)
        self.assertEqual(first_awaken["price_value"], 600000)
        self.assertEqual(first_awaken["need_character_card_value"], 1)
        # Hero without local level rows stays a documented gap.
        self.assertFalse(self.full["hero_stats"]["GARCIA"]["has_stats"])
        self.assertEqual(self.full["hero_stats"]["GARCIA"].get("tiers"), [])
        hellgate = self.full["hero_stats"]["HELLGATEHUNTER"]
        self.assertTrue(hellgate["has_stats"])
        self.assertEqual(hellgate["character_index"], 1014400100)
        self.assertEqual(len(hellgate["tiers"]), 2)
        self.assertEqual(hellgate["awakening_group"], 3)
        self.assertFalse(self.full["hero_stats"]["GRANDIES2"]["has_stats"])

    def test_skill_upgrade_hero_piece_costs(self):
        costs = self.full["skill_upgrade_costs"]
        self.assertEqual([c["level"] for c in costs], list(range(1, 16)))
        self.assertEqual(
            {c["level"]: c["hero_pieces"] for c in costs},
            {1: 0, 2: 0, 3: 0, 4: 0, 5: 0, 6: 1, 7: 1, 8: 1, 9: 1, 10: 2, 11: 2, 12: 3, 13: 3, 14: 4, 15: 5},
        )
        self.assertEqual(sum(c["hero_pieces"] for c in costs if c["level"] >= 2), 23)
        self.assertEqual(costs[0]["require_character_levels"], [1, 10, 20, 30])
        self.assertEqual(costs[5]["require_character_levels"], [25, 35, 45, 55])
        self.assertEqual(costs[0]["items"], [{"item_ids": [4070110051, 4070115051], "count": 1}])
        self.assertEqual(costs[0]["money"], 1000)
        self.assertEqual(costs[0]["money_type"], 103)
        self.assertEqual(self.web["skill_upgrade_costs"], costs)

    def test_readable_skills_and_unresolved_placeholders(self):
        skills = self.full["skills"].values()
        deep = next(s for s in skills if s.get("code") == "DeepStraight")
        self.assertEqual(deep.get("name"), "Deep-Straight")
        self.assertIn("185", deep["readable"])
        self.assertIn("10 seconds", deep["readable"])
        seconds_subs = [s for s in deep["substitutions"] if s.get("conversion") == "milliseconds_to_seconds"]
        self.assertTrue(seconds_subs, "DeepStraight has an explicit ms -> s substitution")
        self.assertIn("10", [str(s.get("display")) for s in seconds_subs])
        self.assertTrue(any(s.get("ability_code") == "Active_Hit" and s.get("raw") == 185 for s in deep["substitutions"]))
        self.assertEqual(deep["first_level"], {"level": 1, "require_level": 1, "sp": 13, "range": 2.5, "targets": 1})
        raw_lv1 = deep["levels"][0]["abilities"]
        self.assertEqual(raw_lv1[0]["code"], "Active_Hit")
        self.assertEqual(raw_lv1[0]["values"], [185, 185, 0, 0, 0])
        self.assertEqual(raw_lv1[1]["code"], "Mez_Taunt")
        self.assertEqual(raw_lv1[1]["values"], [10, 10, 0, 0, 10000])
        self.assertEqual(deep["level_count"], 15)
        deep_lv6 = deep["levels"][5]
        self.assertEqual(deep_lv6["level"], 6)
        self.assertIn("additional 234 damage", deep_lv6["readable"])
        self.assertIn("10 seconds", deep_lv6["readable"])
        self.assertEqual(deep_lv6["substitutions"][0]["raw"], 234)
        self.assertEqual(deep_lv6["substitutions"][0]["ability_code"], "Active_Hit")
        self.assertTrue(any(s.get("conversion") == "milliseconds_to_seconds" for s in deep_lv6["substitutions"]))
        self.assertEqual(deep_lv6["unresolved_tokens"], [])
        deep_lv15 = deep["levels"][14]
        self.assertEqual(deep_lv15["level"], 15)
        self.assertIn("additional 358 damage", deep_lv15["readable"])

        unresolved_skills = [s for s in skills if s.get("unresolved_tokens")]
        self.assertEqual(len(unresolved_skills), 9)
        self.assertEqual(
            {s.get("name") for s in unresolved_skills},
            {"Tornado Holding", "Flame Ground", "Three Calamities", "Sheave Ground", "Blizzard Sweeper", "Palude", "Napalm Strike"},
        )
        self.assertEqual(sum(len(s["unresolved_tokens"]) for s in unresolved_skills), 16)
        self.assertEqual(sum(len(lv["unresolved_tokens"]) for s in unresolved_skills for lv in s["levels"]), 240)
        self.assertEqual(sum(1 for s in unresolved_skills for lv in s["levels"] if lv["unresolved_tokens"]), 135)
        spawn_reference_skills = [s for s in unresolved_skills if any("ID-like value" in t.get("reason", "") for t in s["unresolved_tokens"])]
        self.assertEqual(len(spawn_reference_skills), 9)
        self.assertEqual(len([t for s in spawn_reference_skills for t in s["unresolved_tokens"] if "ID-like value" in t.get("reason", "")]), 9)
        for skill in unresolved_skills:
            for lv in skill["levels"]:
                self.assertTrue(lv["unresolved_tokens"])
                self.assertIn("ABILITY_", lv["readable"])
                self.assertTrue(all(t.get("resolved", False) is False for t in lv["unresolved_tokens"]))
            self.assertIn("ABILITY_", skill["readable"], "unresolved placeholder text stays raw in readable text")
            for token in skill["unresolved_tokens"]:
                self.assertEqual(token.get("resolved", False), False)
                self.assertIn(token.get("token", ""), skill["readable"])

    def test_web_export_is_compact_and_matches_full_outputs(self):
        self.assertEqual(self.web["schema"], "k84.hero_details.web.v1")
        self.assertTrue(self.web["validated"])
        self.assertEqual(self.web["counts"]["heroes_with_stats"], 75)
        self.assertEqual(len(self.web["heroes"]), 75)
        self.assertEqual(len(self.web["skills"]), 1294)
        self.assertIn("HELLGATEHUNTER", self.web["heroes"])
        self.assertNotIn("GRANDIES2", self.web["heroes"])
        self.assertEqual(self.web["heroes"]["RETIFF"]["tiers"][0]["stats"]["ATK"], 8)
        self.assertEqual(self.web["heroes"]["RETIFF"]["tiers"][0]["growth"]["MHP"], 30)
        deep = next(s for s in self.web["skills"].values() if s.get("code") == "DeepStraight")
        self.assertIn("10 seconds", deep["readable"])
        self.assertEqual(deep["levels"][5]["level"], 6)
        self.assertIn("additional 234 damage", deep["levels"][5]["readable"])
        self.assertEqual(deep["levels"][5]["substitutions"][0]["raw"], 234)
        self.assertEqual(deep["levels"][5]["req"], 25)


if __name__ == "__main__":
    unittest.main(verbosity=2)
