#!/usr/bin/env python3
"""Tests for the K90 reference pipeline (fresh rebuild + key data facts)."""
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
BUILDER = HERE / "build_k90_reference.py"
WEB_BUILDER = HERE / "build_k90_web.py"
OUTPUTS = HERE / "outputs"
WEB_FILE = HERE / "web" / "k90_reference_web.json"
JSON_OUTPUTS = ("k90_reference.json", "k90_validation.json")


def strip_time(value):
    if isinstance(value, dict):
        return {k: v for k, v in value.items() if k != "generated_at"}
    return value


class K90PipelineTests(unittest.TestCase):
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
        cls.rebuild_web = tmp / "k90_reference_web.json"
        cls.web_run = subprocess.run(
            [sys.executable, str(WEB_BUILDER), "--out-dir", str(cls.rebuild_out), "--out", str(cls.rebuild_web)],
            cwd=ROOT, capture_output=True, text=True, env=env,
        ) if cls.builder_run.returncode == 0 else None
        cls.full = json.loads((OUTPUTS / "k90_reference.json").read_text(encoding="utf-8"))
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
        validation = self.full["validation"]
        self.assertTrue(validation["all_checks_pass"])
        self.assertEqual(len(validation["checks"]), 27)
        self.assertTrue(all(c["ok"] for c in validation["checks"]))
        counts = self.full["counts"]
        self.assertEqual(counts["status_effects"], 225)
        self.assertEqual(counts["status_by_category"], {"buff": 114, "crowd_control": 4, "debuff": 107})
        self.assertEqual(counts["status_hero_skill"], 95)
        self.assertEqual(counts["status_hero_skill_rows"], 161)
        self.assertEqual(counts["status_ability_rows_total"], 646)
        self.assertEqual(counts["status_ability_rows_listed"], 601)
        self.assertEqual(counts["status_ability_rows_blank_hud_key"], 40)
        self.assertEqual(counts["status_hud_keys_total"], 230)
        self.assertEqual(counts["status_hud_keys_missing_english"], 5)
        self.assertEqual(counts["family_traits"], 39)
        self.assertEqual(counts["family_trait_level_rows"], 195)
        self.assertEqual(counts["family_traits_by_category"], {"attack": 14, "defense": 14, "utility": 11})
        self.assertEqual(counts["family_points_to_max_all"], 290)
        self.assertEqual(counts["family_max_points_config"], 150)
        self.assertEqual(counts["cc_immunity_bits"], 12)
        self.assertEqual(counts["cc_immunity_all_bits_mask"], 4095)
        self.assertEqual(counts["damage_types"], 11)
        self.assertEqual(counts["damage_type_labels"], 44)
        self.assertEqual(counts["attack_type_enums"], 3)

    def test_tables_and_source_evidence(self):
        tables = self.full["tables"]
        self.assertEqual(tables["cSkillAbilityTable"], {"header_offset": 41660902, "count": 716, "end_offset": 41717722})
        self.assertEqual(tables["cFamilyAbilityTable"], {"header_offset": 33816554, "count": 39, "end_offset": 33821416})
        self.assertEqual(tables["cFamilyAbilityLevelTable"], {"header_offset": 33821416, "count": 195, "end_offset": 33826100})
        self.assertEqual(self.full["sources"]["patchtable"]["sha256"], "d37ebf8a3c9af1bc25e901eea70602a86b3f521faea891382b236ebed37a3959")
        self.assertEqual(self.full["config"]["family_ability_max_point"], 150)
        self.assertEqual(self.full["config"]["family_points_to_max_all"], 290)

    def test_family_traits(self):
        traits = {t["index"]: t for t in self.full["family_traits"]}
        self.assertEqual(len(traits), 39)
        attack = traits[101001]
        self.assertEqual((attack["name"], attack["category"], attack["category_label"], attack["step"]), ("Attack Power Increase", "attack", "Attack", 1))
        self.assertEqual([lv["text"] for lv in attack["levels"]], ["Attack Power +2", "Attack Power +4", "Attack Power +6", "Attack Power +8", "Attack Power +10"])
        self.assertEqual((attack["point_per_level"], attack["points_to_max"]), (1, 5))
        self.assertEqual(traits[102001]["levels"][-1]["text"], "Critical +300")
        crit_dmg = traits[102002]
        self.assertEqual([lv["text"] for lv in crit_dmg["levels"]], ["Critical Damage +4%", "Critical Damage +8%", "Critical Damage +12%", "Critical Damage +16%", "Critical Damage +20%"])
        accuracy = traits[103001]
        self.assertEqual([lv["value_text"] for lv in accuracy["levels"]], ["0.6", "1.2", "1.8", "2.4", "3"])
        self.assertEqual(traits[301001]["levels"][-1]["text"], "Increased Max Number of HP Potions +100")
        self.assertEqual(traits[305001]["name"], "Max HP Increase")
        self.assertEqual(traits[307001]["levels"][-1]["text"], "Hero EXP Gain Boost When Defeating Monsters +15%")
        self.assertEqual(self.full["family_requirement_template"], "Lv. MAX of Family Attribute Stage {0} is required.")
        self.assertTrue(all(t["require_template"] == self.full["family_requirement_template"] for t in traits.values() if t["require_strkey"]))
        self.assertEqual(sum(1 for t in traits.values() if not t["require_strkey"]), 3)
        self.assertEqual({t["category"] for t in traits.values()}, {"attack", "defense", "utility"})
        self.assertEqual(sorted({t["step"] for t in traits.values()}), [1, 2, 3, 4, 5, 6, 7])
        self.assertTrue(all(len(t["levels"]) == 5 for t in traits.values()))
        cost_dist = {}
        for t in traits.values():
            cost_dist[t["point_per_level"]] = cost_dist.get(t["point_per_level"], 0) + 1
        self.assertEqual(cost_dist, {1: 26, 2: 7, 3: 6})

    def test_status_effects(self):
        rows = self.full["status_effects"]
        self.assertEqual(len(rows), 225)
        by_key = {r["hud_key"]: r for r in rows}
        self.assertEqual(by_key["SKILL_HUD_BUFF_ATK_IN"]["template"], "Attack Power: +{0}")
        self.assertEqual(by_key["SKILL_HUD_BUFF_ATK_IN_RATE"]["template"], "Attack Power: +{0}%")
        self.assertEqual(by_key["SKILL_HUD_BUFF_ATK_IN"]["category"], "buff")
        self.assertEqual(by_key["SKILL_HUD_BUFF_ATK_IN"]["hero_skill"], True)
        self.assertEqual(by_key["SKILL_HUD_DEBUFF_ASPD_DE_RATE"]["category"], "debuff")
        self.assertEqual(by_key["SKILL_HUD_MEZ_STUN"]["category"], "crowd_control")
        self.assertEqual(by_key["SKILL_HUD_MEZ_STUN"]["template"], "Stun")
        self.assertEqual(by_key["SKILL_HUD_BUFF_FIRE_ATK_IN"]["template"], "Fire Damage: +{0}")
        self.assertEqual(by_key["SKILL_HUD_BUFF_FIRE_ATK_IN"]["hero_skill"], False)
        self.assertEqual(by_key["SKILL_HUD_BUFF_DEF_DE"]["ability_type_codes"], ["DEF_DE", "DEF_DE_RATE"])
        self.assertEqual(sum(1 for r in rows if r["hero_skill"]), 95)
        self.assertEqual(self.full["status_missing_english_hud_keys"], [
            "SKILL_HUD_BUFF_IBLK_IN", "SKILL_HUD_BUFF_IBLK_IN_RATE",
            "SKILL_HUD_DEBUFF_DMG_RATE_TICK", "SKILL_HUD_DEBUFF_IBLK_DE",
            "SKILL_HUD_DEBUFF_IBLK_DE_RATE",
        ])
        self.assertTrue(all(r["template"] and r["template"] == r["template"].strip() for r in rows))
        self.assertTrue(all(r["category"] in {"buff", "debuff", "crowd_control"} for r in rows))
        self.assertTrue(all(r["ability_type_codes"] and all(r["ability_type_codes"]) for r in rows))
        self.assertEqual(sorted({r["category"] for r in rows}), ["buff", "crowd_control", "debuff"])

    def test_cc_immunity(self):
        cc = self.full["cc_immunity"]
        self.assertEqual([c["bit"] for c in cc], [1, 2, 4, 8, 16, 32, 64, 128, 256, 512, 1024, 2048])
        self.assertEqual(sum(c["bit"] for c in cc), 4095)
        by_enum = {c["enum"]: c for c in cc}
        self.assertEqual((by_enum["STUN"]["name"], by_enum["STUN"]["ability_type"]), ("Stun", 15002))
        self.assertEqual(by_enum["STUN"]["hud_key"], "SKILL_HUD_MEZ_STUN")
        self.assertEqual((by_enum["GRAB"]["name"], by_enum["GRAB"]["ability_type"]), ("Grab", 20000))
        self.assertEqual((by_enum["TAMING"]["name"], by_enum["TAMING"]["ability_type"]), ("Taming", 20008))
        self.assertEqual(by_enum["PARALYZED"]["name"], "Paralyzed")

    def test_damage_types_and_attack_enums(self):
        by_key = {d["key"]: d for d in self.full["damage_types"]}
        self.assertEqual(len(by_key), 11)
        fire = by_key["fire"]
        self.assertEqual((fire["name"], fire["group"], fire["group_label"]), ("Fire", "element", "Element"))
        self.assertEqual((fire["attack_flat"], fire["attack_rate"], fire["resistance_flat"], fire["resistance_rate"]),
                         ("Fire Damage +{0}", "Fire Damage +{0}%", "Fire Damage Resistance +{0}", "Fire Damage Resistance +{0}%"))
        self.assertEqual(fire["ability_types"], {"attack_flat": 33, "attack_rate": 34, "resistance_flat": 93, "resistance_rate": 94})
        pvp = by_key["pvp"]
        self.assertEqual((pvp["attack_flat"], pvp["resistance_flat"]),
                         ("PvP Damage +{0}", "Receiving PvP Damage Resistance +{0}"))
        pvp_skill = by_key["pvp_skill"]
        self.assertEqual((pvp_skill["name"], pvp_skill["group"], pvp_skill["group_label"]),
                         ("PvP Skill", "modifier", "Target or source"))
        self.assertEqual((pvp_skill["attack_flat"], pvp_skill["attack_rate"], pvp_skill["resistance_flat"], pvp_skill["resistance_rate"]),
                         ("PvP Skill Damage +{0}", "PvP Skill Damage +{0}%", "PvP Skill Damage Resistance +{0}", "PvP Skill Damage Resistance +{0}%"))
        self.assertEqual(pvp_skill["ability_types"], {"attack_flat": 153, "attack_rate": 154, "resistance_flat": 157, "resistance_rate": 158})
        self.assertEqual(pvp_skill["ability_type_codes"], {"attack_flat": "PVP_SKILL_ATK_IN", "attack_rate": "PVP_SKILL_ATK_IN_RATE", "resistance_flat": "PVP_SKILL_DEF_IN", "resistance_rate": "PVP_SKILL_DEF_IN_RATE"})
        self.assertEqual(by_key["lightning"]["name"], "Lightning")
        self.assertEqual(by_key["psychic"]["attack_flat"], "Psychic Damage +{0}")
        self.assertEqual(by_key["melee"]["resistance_flat"], "Melee Defense +{0}")
        enums = {e["key"]: e for e in self.full["attack_type_enums"]}
        self.assertEqual([(v["name"], v["value"]) for v in enums["character"]["values"]],
                         [("Melee", 1), ("Magic", 2), ("Ranged", 3), ("Heal", 4)])
        self.assertEqual([(v["name"], v["value"]) for v in enums["monster"]["values"]],
                         [("Melee", 0), ("Magic", 1), ("Ranged", 2)])
        self.assertEqual([(v["name"], v["value"]) for v in enums["skill"]["values"]],
                         [("Normal", 1), ("Skill", 2)])

    def test_web_export_is_compact_and_complete(self):
        self.assertEqual(self.web["schema"], "k90.reference.web.v1")
        self.assertTrue(self.web["validated"])
        self.assertEqual(len(self.web["status_effects"]), 225)
        self.assertEqual(self.web["counts"]["status_hero_skill"], 95)
        self.assertEqual(len(self.web["family_traits"]), 39)
        self.assertEqual(len(self.web["damage_types"]), 11)
        self.assertEqual(len(self.web["cc_immunity"]), 12)
        self.assertNotIn("ability_row_ids", json.dumps(self.web))
        self.assertNotIn("value_text", json.dumps(self.web))
        first_status = self.web["status_effects"][0]
        self.assertIn("hero_skill", first_status)
        self.assertIn("ability_type_codes", first_status)
        self.assertNotIn("ability_type", first_status)
        self.assertNotIn("ability_rows_total", first_status)
        self.assertNotIn("ability_row_ids", first_status)
        first_level = self.web["family_traits"][0]["levels"][0]
        self.assertEqual(set(first_level), {"level", "text"})
        self.assertIn("ability_type_codes", self.web["damage_types"][0])
        self.assertTrue(any("not checked in game" in note for note in self.web["notes"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
