#!/usr/bin/env python3
"""Tests for the K87 farm finder pipeline (fresh rebuild + key data facts)."""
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
BUILDER = HERE / "build_k87_farm_finder.py"
WEB_BUILDER = HERE / "build_k87_web.py"
OUTPUTS = HERE / "outputs"
WEB_FILE = HERE / "web" / "k87_farm_finder_web.json"
JSON_OUTPUTS = ("k87_farm_finder.json", "k87_validation.json")


def strip_time(value):
    if isinstance(value, dict):
        return {k: v for k, v in value.items() if k != "generated_at"}
    return value


class K87PipelineTests(unittest.TestCase):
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
        cls.rebuild_web = tmp / "k87_farm_finder_web.json"
        cls.web_run = subprocess.run(
            [sys.executable, str(WEB_BUILDER), "--out-dir", str(cls.rebuild_out), "--out", str(cls.rebuild_web)],
            cwd=ROOT, capture_output=True, text=True, env=env,
        ) if cls.builder_run.returncode == 0 else None
        cls.full = json.loads((OUTPUTS / "k87_farm_finder.json").read_text(encoding="utf-8"))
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
        self.assertEqual(len(validation["checks"]), 15)
        self.assertTrue(all(c["ok"] for c in validation["checks"]))
        counts = self.full["counts"]
        self.assertEqual(counts["dataset_normal_monsters"], 882)
        self.assertEqual(counts["eligible_ranked"], 384)
        self.assertEqual(counts["exp_zero_excluded"], 498)
        self.assertEqual(counts["hp_zero_excluded"], 0)
        self.assertEqual(counts["eligible_with_native_map"], 304)
        self.assertEqual(counts["eligible_without_native_map"], 80)
        self.assertEqual(counts["eligible_with_drops"], 341)
        self.assertEqual(counts["eligible_without_drops"], 43)
        self.assertEqual(counts["native_map_links"], 324)
        self.assertEqual(len(self.full["rows"]), 384)
        self.assertEqual(counts["exp_zero_excluded"] + counts["hp_zero_excluded"] + counts["eligible_ranked"], 882)

    def test_ranking_rule_and_window_facts(self):
        rows = self.full["rows"]
        self.assertIn("Spawn density, respawn speed, travel time and EXP buffs are not included", self.full["notes"][0])
        self.assertEqual(self.full["window"], {"radius": 5, "min_level": 1, "current_level_cap": 80, "default_level": 80})
        for row in rows:
            self.assertEqual(row["grade"], "Normal")
            self.assertGreater(row["max_hp"], 0)
            self.assertGreater(row["exp"], 0)
            self.assertAlmostEqual(row["exp_per_hp"], row["exp"] / row["max_hp"], places=6)
        self.assertTrue(all(rows[i]["exp_per_hp"] >= rows[i + 1]["exp_per_hp"] for i in range(len(rows) - 1)))
        window = [r for r in rows if 75 <= r["level"] <= 85]
        self.assertEqual(len(window), 123)
        self.assertEqual((window[0]["id"], window[0]["name"]), (280127, "Angry Komodo"))
        self.assertEqual(sum(1 for r in window if r["future"]), 17)
        low = [r for r in rows if 1 <= r["level"] <= 6]
        self.assertEqual(len(low), 13)
        self.assertEqual((low[0]["id"], low[0]["exp_per_hp"]), (10115, 3.153846))
        top = rows[0]
        self.assertEqual(top["id"], 260040)
        self.assertEqual(top["name"], "Boxed Octopus")
        self.assertEqual(top["maps"], [])
        self.assertEqual(len(top["drops"]), 3)

    def test_row_samples(self):
        turtle = next(r for r in self.full["rows"] if r["id"] == 10115)
        self.assertEqual((turtle["level"], turtle["max_hp"], turtle["exp"], turtle["exp_per_hp"]), (1, 26, 82, 3.153846))
        self.assertEqual(turtle["maps"][0]["map_name"], "Startonia")
        self.assertEqual(turtle["maps"][0]["app_map_id"], "map::WORLD_STARTONIABATTLE_01")
        self.assertEqual(turtle["maps"][0]["spawn_points"], 4)
        self.assertEqual(turtle["drops"][0]["id"], 4070710190)
        self.assertEqual(turtle["drops"][0]["name"], "Corrupted Stoneshell Turtle")
        self.assertEqual(turtle["drops"][1]["name"], "Experimental Magic Belt")
        self.assertEqual(self.web["schema"], "k87.farm_finder.web.v1")
        self.assertTrue(self.web["validated"])
        self.assertEqual(len(self.web["rows"]), 384)
        self.assertEqual(self.web["window"]["radius"], 5)
        self.assertEqual(self.web["rows"][0]["id"], 260040)


if __name__ == "__main__":
    unittest.main(verbosity=2)
