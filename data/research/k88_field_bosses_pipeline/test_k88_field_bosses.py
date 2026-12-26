#!/usr/bin/env python3
"""Tests for the K88 Field Boss pipeline (fresh rebuild + key data facts)."""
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
BUILDER = HERE / "build_k88_field_bosses.py"
WEB_BUILDER = HERE / "build_k88_web.py"
OUTPUTS = HERE / "outputs"
WEB_FILE = HERE / "web" / "k88_field_bosses_web.json"
JSON_OUTPUTS = ("k88_field_bosses.json", "k88_validation.json")


def strip_time(value):
    if isinstance(value, dict):
        return {k: v for k, v in value.items() if k != "generated_at"}
    return value


class K88PipelineTests(unittest.TestCase):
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
        cls.rebuild_web = tmp / "k88_field_bosses_web.json"
        cls.web_run = subprocess.run(
            [sys.executable, str(WEB_BUILDER), "--out-dir", str(cls.rebuild_out), "--out", str(cls.rebuild_web)],
            cwd=ROOT, capture_output=True, text=True, env=env,
        ) if cls.builder_run.returncode == 0 else None
        cls.full = json.loads((OUTPUTS / "k88_field_bosses.json").read_text(encoding="utf-8"))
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
        self.assertEqual(len(validation["checks"]), 16)
        self.assertTrue(all(c["ok"] for c in validation["checks"]))
        counts = self.full["counts"]
        self.assertEqual(counts["field_bosses"], 18)
        self.assertEqual(counts["with_native_map"], 18)
        self.assertEqual(counts["map_entries"], 19)
        self.assertEqual(counts["with_one_spawn_point_per_map_entry"], 19)
        self.assertEqual(counts["total_spawn_points"], 19)
        self.assertEqual(counts["total_drop_links"], 381)
        self.assertEqual(counts["immunity_enum_bits"], 12)
        self.assertEqual(counts["all_bits_mask"], 4095)
        self.assertEqual(counts["mask_distribution"], {"4087": 18})
        self.assertEqual(counts["ai_type_distribution"], {"1": 18})
        self.assertEqual(counts["timer_fields"], 0)
        self.assertEqual(counts["behaviour_in_game_verified"], 0)
        self.assertEqual(len(self.full["bosses"]), 18)

    def test_immunity_enum_and_mask_4087(self):
        bits = self.full["immunity"]["bits"]
        self.assertEqual([(b["name"], b["bit"]) for b in bits], [
            ("KNOCKBACK", 1), ("KNOCKDOWN", 2), ("STUN", 4), ("TAUNT", 8), ("HOLD", 16), ("FROZEN", 32),
            ("STONE", 64), ("SLEEP", 128), ("PARALYZED", 256), ("FEAR", 512), ("GRAB", 1024), ("TAMING", 2048),
        ])
        self.assertEqual(self.full["immunity"]["all_bits_mask"], 4095)
        self.assertIn("INFERRED", self.full["immunity"]["confidence"])
        for boss in self.full["bosses"]:
            imm = boss["immunity"]
            self.assertEqual(imm["mask"], 4087)
            self.assertEqual(imm["raw_hex"], "0xFF7")
            self.assertEqual(imm["immune"], [
                "Knockback", "Knockdown", "Stun", "Hold", "Frozen", "Stone", "Sleep", "Paralyzed", "Fear", "Grab", "Taming",
            ])
            self.assertEqual(imm["not_immune"], ["Taunt"])
            self.assertEqual(imm["unknown_bits"], 0)

    def test_boss_samples_and_scope(self):
        bosses = {b["id"]: b for b in self.full["bosses"]}
        hill = bosses[220001]
        self.assertEqual(hill["name"], "Hill Giant")
        self.assertEqual(hill["level"], 13)
        self.assertEqual(hill["stats"]["max_hp"], 1070016)
        self.assertEqual(hill["stats"]["exp"], 144)
        self.assertEqual(hill["stats"]["mez_immunity"], 4087)
        self.assertEqual(len(hill["maps"]), 1)
        self.assertEqual(hill["maps"][0]["app_map_id"], "map::WORLD_REBOLDOEUXBATTLE4_01")
        self.assertEqual(len(hill["maps"][0]["spawn_points"]), 1)
        self.assertEqual((hill["loot"][0]["id"], hill["loot"][0]["name"]), (4070410001, "Bronze Bar"))
        self.assertEqual(len(hill["loot"]), 19)
        muertos = bosses[220022]
        self.assertEqual((muertos["name"], muertos["level"]), ("Muertos Chief", 90))
        self.assertEqual(muertos["maps"][0]["map_name"], "Land of the Dead")
        self.assertEqual(muertos["maps"][0]["app_map_id"], "map::WORLD_LOSTOLDOSBATTLE_01")
        demonio = bosses[220024]
        self.assertEqual(len(demonio["maps"]), 2)
        self.assertEqual({m["world_key"] for m in demonio["maps"]}, {"WORLD_DEADMANGROUND_03", "WORLD_DEADMANGROUND_04"})
        hollow = bosses[220015]
        self.assertEqual((hollow["name"], hollow["level"]), ("Hollow Footman Captain", 82))
        hollow_map = hollow["maps"][0]
        self.assertEqual((hollow_map["world_key"], hollow_map["native_map_index"]), ("WORLD_TORSCHEDUNGEON_01", 37))
        self.assertEqual(hollow_map["map_name"], "Dr. Torsche's Mansion, Reception Hall")
        self.assertEqual((hollow_map["divisions"], hollow_map["spawn_points"][0]["spawn_index"]), ([14], 174))
        self.assertEqual((hollow_map["spawn_points"][0]["pos_x"], hollow_map["spawn_points"][0]["pos_z"]), (165.02, -19.96))
        self.assertTrue(hollow_map["spawn_points"][0]["on_land"])
        self.assertEqual(len(hollow["loot"]), 16)
        mighty = bosses[220016]
        self.assertEqual((mighty["name"], mighty["level"]), ("Mighty Victor", 84))
        mighty_map = mighty["maps"][0]
        self.assertEqual((mighty_map["world_key"], mighty_map["native_map_index"]), ("WORLD_TORSCHEDUNGEON4_01", 39))
        self.assertEqual(mighty_map["map_name"], "Dr. Torsche's Mansion, Annex")
        self.assertEqual((mighty_map["divisions"], mighty_map["spawn_points"][0]["spawn_index"]), ([20], 151))
        self.assertEqual((mighty_map["spawn_points"][0]["pos_x"], mighty_map["spawn_points"][0]["pos_z"]), (82.074, 221.882))
        self.assertTrue(mighty_map["spawn_points"][0]["on_land"])
        self.assertEqual(len(mighty["loot"]), 18)
        for boss in bosses.values():
            self.assertFalse(boss["behaviour"]["in_game_verified"])
            self.assertEqual(boss["behaviour"]["aggressive_type"], 1)
            self.assertEqual(boss["behaviour"]["aggressive_label"], "Non-aggressive")
            self.assertEqual(boss["behaviour"]["ai_common_index"], 1)
            keys = {k.lower() for k in boss.keys()}
            self.assertFalse(any("timer" in k or "respawn" in k or "schedule" in k for k in keys))
        self.assertFalse(self.full["aggression_check"]["settled_in_game"])
        self.assertIn("docs/AGGRESSIVE_TYPE_INGAME_CHECK_2026-12-25.md", self.full["aggression_check"]["procedure"])
        self.assertIn("No boss timer", self.full["notes"][0] + " " + " ".join(self.full["notes"]))

    def test_web_export(self):
        self.assertEqual(self.web["schema"], "k88.field_bosses.web.v1")
        self.assertTrue(self.web["validated"])
        self.assertEqual(len(self.web["bosses"]), 18)
        self.assertEqual(len(self.web["immunity"]["bits"]), 12)
        self.assertFalse(self.web["aggression_check"]["settled_in_game"])
        self.assertEqual(self.web["counts"]["map_entries"], 19)


if __name__ == "__main__":
    unittest.main(verbosity=2)
