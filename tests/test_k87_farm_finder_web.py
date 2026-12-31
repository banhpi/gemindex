#!/usr/bin/env python3
"""Integration tests for the K87 farm finder web export, route and UI wiring."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PIPELINE = ROOT / "data" / "research" / "k87_farm_finder_pipeline"
WEB_FILE = PIPELINE / "web" / "k87_farm_finder_web.json"
APP_JS = ROOT / "static" / "js" / "app.js"
CSS = ROOT / "static" / "css" / "styles.css"
TOUCH_CSS = ROOT / "static" / "css" / "touch.css"
INDEX_HTML = ROOT / "static" / "index.html"
SERVER = ROOT / "server.py"


class K87FarmFinderWebTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.payload = json.loads(WEB_FILE.read_text(encoding="utf-8"))
        cls.js = APP_JS.read_text(encoding="utf-8") + "\n" + (APP_JS.parent / "search.js").read_text(encoding="utf-8")
        cls.css = CSS.read_text(encoding="utf-8")
        cls.index = INDEX_HTML.read_text(encoding="utf-8")
        cls.server = SERVER.read_text(encoding="utf-8")

    def test_web_schema_and_counts(self):
        self.assertEqual(self.payload["schema"], "k87.farm_finder.web.v1")
        self.assertTrue(self.payload["validated"])
        self.assertEqual(self.payload["window"], {"radius": 5, "min_level": 1, "current_level_cap": 80, "default_level": 80})
        counts = self.payload["counts"]
        self.assertEqual(counts["dataset_normal_monsters"], 882)
        self.assertEqual(counts["eligible_ranked"], 384)
        self.assertEqual(counts["exp_zero_excluded"], 498)
        self.assertEqual(counts["hp_zero_excluded"], 0)
        self.assertEqual(counts["eligible_with_native_map"], 304)
        self.assertEqual(counts["eligible_without_native_map"], 80)
        self.assertEqual(counts["eligible_with_drops"], 341)
        self.assertEqual(counts["eligible_without_drops"], 43)
        self.assertEqual(counts["future_rows"], 30)
        self.assertEqual(len(self.payload["rows"]), 384)
        self.assertIn("Spawn density, respawn speed, travel time and EXP buffs are not included", self.payload["notes"][0])

    def test_rows_samples(self):
        rows = self.payload["rows"]
        self.assertEqual((rows[0]["id"], rows[0]["name"], rows[0]["exp_per_hp"]), (260040, "Boxed Octopus", 3.258651))
        self.assertEqual(rows[0]["maps"], [])
        self.assertEqual(len(rows[0]["drops"]), 3)
        self.assertTrue(all(rows[i]["exp_per_hp"] >= rows[i + 1]["exp_per_hp"] for i in range(len(rows) - 1)))
        self.assertTrue(all(r["grade"] == "Normal" and r["max_hp"] > 0 and r["exp"] > 0 for r in rows))
        self.assertTrue(all(abs(r["exp_per_hp"] - round(r["exp"] / r["max_hp"], 6)) < 1e-9 for r in rows))
        turtle = next(r for r in rows if r["id"] == 10115)
        self.assertEqual((turtle["name"], turtle["level"], turtle["max_hp"], turtle["exp"], turtle["exp_per_hp"]), ("Corrupted Stoneshell Turtle", 1, 26, 82, 3.153846))
        self.assertEqual(turtle["maps"][0]["map_name"], "Startonia")
        self.assertEqual(turtle["maps"][0]["app_map_id"], "map::WORLD_STARTONIABATTLE_01")
        self.assertEqual(turtle["maps"][0]["spawn_points"], 4)
        self.assertEqual(turtle["drops"][0]["id"], 4070710190)
        self.assertEqual(turtle["drops"][1]["name"], "Experimental Magic Belt")
        window = [r for r in rows if 75 <= r["level"] <= 85]
        self.assertEqual(len(window), 123)
        self.assertEqual((window[0]["id"], window[0]["name"], window[0]["exp_per_hp"]), (280127, "Angry Komodo", 2.617512))
        self.assertEqual(sum(1 for r in window if r["future"]), 17)
        low = [r for r in rows if 1 <= r["level"] <= 6]
        self.assertEqual(len(low), 13)
        self.assertEqual(low[0]["id"], 10115)

    def test_app_boot_and_helpers_wired(self):
        self.assertNotIn('fetch("/data/k87_farm_finder.json")', self.js)
        self.assertIn("farm data is not fetched at boot", self.js)
        self.assertIn("farmFinder: null", self.js)
        for fn in (
            "function farmData()", "function farmWindow(level)", "function farmRows()", "function farmSearchText(row)",
            "function farmControlsHtml()", "function farmCard(row)", "function farmViewHtml(list)",
        ):
            self.assertIn(fn, self.js)
        self.assertIn('id="farm-level"', self.js)
        self.assertIn("Farm finder export is not loaded", self.js)
        self.assertIn("base EXP ÷ max HP only. Spawn density, respawn speed, travel time and EXP buffs are not included.", self.js)
        self.assertIn("No native spawn map row in local data.", self.js)

    def test_index_subnav_and_css(self):
        self.assertIn('id="monster-sub-nav"', self.index)
        for sub in ("monsters", "bosses"):
            self.assertIn(f'data-sub="{sub}"', self.index)
        self.assertNotIn('data-sub="farm"', self.index)
        self.assertIn("styles.css?v=51", self.index)
        combined_css = self.css + "\n" + TOUCH_CSS.read_text(encoding="utf-8")
        for cls in (".k87-farm-card", ".k87-window-box", ".k87-level-input", ".k87-ratio", ".k87-chip", ".k87-more", ".k87-missing", ".k87-ranking-note"):
            self.assertIn(cls, self.css)
        self.assertIn(".k87-level-field", self.css.split("@media (max-width: 600px)")[-1])
        # Mobile audit regressions: touch layouts own Farm/Boss density, wrap sub-tabs and use 44 px targets.
        self.assertIn(".grid.grid--farm, .grid.grid--bosses { grid-template-columns: 1fr; }", combined_css)
        self.assertIn("button.k87-chip { min-height: 44px; }", combined_css)
        self.assertIn("flex-wrap: wrap; overflow-x: visible", combined_css)
        self.assertIn("min-height: 44px; padding: 8px 12px", combined_css)
        self.assertIn(".btn.modal-close", combined_css)
        self.assertLess(self.css.index(".icon-btn:hover"), self.css.index(".home-btn {"), "home button size rule stays after icon-btn")
        self.assertNotIn(".drop-pct", combined_css, "dead drop percentage styles removed")
        self.assertIn("function syncTopSearchPlaceholder()", self.js)
        self.assertIn("Search farms or drops", self.js)
        self.assertNotIn('<span class="drop-pct', self.js, "drop rows no longer render a duplicate percentage")
        self.assertIn('placeholder="Search everything"', self.index)

    def test_subview_labels_match_shared_map(self):
        # One label source: JS SUBVIEW_LABELS must match the sub-nav button text.
        m = re.search(r"const SUBVIEW_LABELS = \{(.*?)\n\};", self.js, re.S)
        self.assertIsNotNone(m, "SUBVIEW_LABELS map exists in app.js")
        js_labels = {}
        for key, body in re.findall(r"(\w+): \{([^}]*)\}", m.group(1)):
            js_labels[key] = dict(re.findall(r"(\w+): \"([^\"]+)\"", body))
        nav_map = {"characters": "character-sub-nav", "items": "sub-nav", "monsters": "monster-sub-nav"}
        for section, nav_id in nav_map.items():
            block = re.search(rf'id="{nav_id}".*?</div>', self.index, re.S)
            self.assertIsNotNone(block, f"{nav_id} exists in index.html")
            html_labels = {sub: text.strip() for sub, text in re.findall(r'data-sub="([^"]+)"[^>]*>([^<]+)</button>', block.group(0))}
            self.assertEqual(html_labels, js_labels.get(section), f"{section} sub-view labels match the shared map")
        self.assertIn("function sectionViewTitle()", self.js)
        self.assertIn("const labels = SUBVIEW_LABELS[currentSection] || {};", self.js)

    def test_server_route_serves_export(self):
        self.assertIn('@app.get("/data/k87_farm_finder.json")', self.server)
        self.assertIn("k87_farm_finder_web.json", self.server)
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
        response = TestClient(server.app).get("/data/k87_farm_finder.json")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["schema"], "k87.farm_finder.web.v1")
        self.assertEqual(len(payload["rows"]), 384)

    def test_ui_behavior(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node unavailable")
        result = subprocess.run([node, str(ROOT / "tests" / "test_k87_farm_finder_ui.js")], capture_output=True, text=True)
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
        self.assertEqual(inventory["Farm Finder (K87)"]["record_count"], 384)
        checks = {check["name"]: check for check in report["relationship_checks"]}
        check = checks["Normal Monster -> Farm Rank (K87)"]
        self.assertEqual(check["status"], "PASS")
        self.assertEqual(check["ranked_rows"], 384)
        self.assertEqual(check["dataset_normal_monsters"], 882)
        self.assertEqual(check["exp_zero_excluded"], 498)
        self.assertEqual(check["with_native_map"], 304)
        self.assertEqual(check["without_native_map"], 80)
        self.assertTrue(check["ratio_and_sort_valid"])
        self.assertTrue(check["all_normals_accounted"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
