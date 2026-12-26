#!/usr/bin/env python3
"""Focused checks for the K78 crafting data used by the GEM Index web UI."""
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
PIPELINE = ROOT / "data" / "research" / "k78_crafting_pipeline"
WEB_FILE = PIPELINE / "web" / "k78_crafting_web.json"
SOURCE_FILE = PIPELINE / "outputs" / "k78_crafting.json"
BUILDER = PIPELINE / "build_k78_crafting_web.py"
APP_JS = ROOT / "static" / "js" / "app.js"
INDEX_HTML = ROOT / "static" / "index.html"
STYLES_CSS = ROOT / "static" / "css" / "styles.css"
SERVER_PY = ROOT / "server.py"


def load_builder():
    spec = importlib.util.spec_from_file_location("build_k78_crafting_web", BUILDER)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


class K78CraftingWebTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.payload = json.loads(WEB_FILE.read_text(encoding="utf-8"))
        cls.source = json.loads(SOURCE_FILE.read_text(encoding="utf-8"))
        cls.recipes = {r["craft_index"]: r for r in cls.payload["recipes"]}

    def test_export_exists_and_matches_builder(self):
        builder = load_builder()
        fresh = builder.build_payload(SOURCE_FILE)
        self.assertEqual(self.payload, fresh)
        self.assertEqual(self.payload["schema"], "k78.crafting.web.v1")
        self.assertEqual(self.payload["rate_scale"], 1_000_000)
        counts = self.payload["counts"]
        self.assertEqual(counts["recipes"], 154)
        self.assertEqual(counts["results"], 267)
        self.assertEqual(counts["material_slots"], 453)
        self.assertEqual(counts["referenced_items"], 366)
        self.assertEqual(len(self.payload["items"]), 366)
        self.assertEqual(len(self.payload["recipes"]), 154)
        self.assertEqual(
            self.payload["source"]["sha256"], self.source["source"]["sha256"]
        )
        self.assertEqual(
            self.payload["source"]["source_output_sha256"],
            hashlib.sha256(SOURCE_FILE.read_bytes()).hexdigest(),
        )

    def test_recipes_and_items(self):
        r = self.recipes[1011001]
        self.assertEqual(r["type_label"], "Weapon")
        self.assertEqual(r["price_type"], "VIS")
        self.assertEqual(r["price_value"], 1000)
        self.assertEqual([m["item_ids"] for m in r["materials"]],
                         [[4070110004, 4070115004], [4070110001, 4070115001]])
        self.assertEqual([(o["result_type"], o["result_rate"], o["item_id"]) for o in r["outputs"]],
                         [("SUCCESS", 900000, 4010110006), ("GREAT", 100000, 4010115006)])
        item = self.payload["items"]["4010110006"]
        self.assertEqual(item["name"], "Practice Sword & Shield")
        self.assertEqual((item["rarity"], item["type"], item["category"]),
                         ("Normal", "Equipment", "Weapon"))
        self.assertEqual(item["bound_type"], "BOUND")
        self.assertEqual(item["auction_on"], False)
        great = self.payload["items"]["4010115006"]
        self.assertEqual((great["bound_type"], great["auction_on"]), ("NONE", True))
        missing = self.payload["items"]["4020756001"]
        self.assertEqual(missing["name"], "")
        self.assertTrue(missing["name_missing"])
        guild = self.recipes[200000009]
        self.assertEqual(guild["type_label"], "Guild · Normal")
        self.assertEqual(guild["category"], "GUILD")
        for recipe in self.payload["recipes"]:
            for m in recipe["materials"]:
                for item_id in m["item_ids"]:
                    self.assertIn(str(item_id), self.payload["items"])
            for o in recipe["outputs"]:
                self.assertIn(str(o["item_id"]), self.payload["items"])

    def test_ui_server_and_styles_are_wired(self):
        js = APP_JS.read_text(encoding="utf-8")
        html = INDEX_HTML.read_text(encoding="utf-8")
        css = STYLES_CSS.read_text(encoding="utf-8")
        server = SERVER_PY.read_text(encoding="utf-8")
        self.assertIn('data-act="subview" data-sub="crafting"', html)
        self.assertIn("Crafting", html)
        self.assertIn('fetch("/data/k78_crafting.json")', js)
        self.assertIn("crafting: null", js)
        self.assertIn("Items · crafting · equipment · sets", js)
        self.assertIn("function craftCard(r)", js)
        self.assertIn("function openCraft(craftIndex)", js)
        self.assertIn("function craftSearchText(r)", js)
        self.assertIn("function craftVariant(id)", js)
        self.assertIn("function craftVariantBadge(id)", js)
        self.assertIn('data-act="craft"', js)
        self.assertIn("Crafted by", js)
        self.assertIn("Used to craft", js)
        self.assertIn("Results &amp; chances", js)
        self.assertIn("cCraftTable", js)
        self.assertIn('if (itemSubView === "crafting")', js)
        self.assertIn('else if (kind === "craft") openCraft(id);', js)
        self.assertIn("K78_CRAFTING_WEB_FILE", server)
        self.assertIn('@app.get("/data/k78_crafting.json")', server)
        self.assertIn(".craft-card", css)
        self.assertIn(".craft-mats", css)
        self.assertIn(".craft-details", css)
        self.assertIn(".craft-result-badge", css)
        self.assertIn(".craft-variant", css)

    def test_ui_behavior(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node unavailable")
        result = subprocess.run(
            [node, str(ROOT / "tests" / "test_k78_crafting_ui.js")],
            capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_js_syntax(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node unavailable")
        result = subprocess.run([node, "--check", str(APP_JS)],
                                capture_output=True, text=True)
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
        response = TestClient(server.app).get("/data/k78_crafting.json")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["schema"], "k78.crafting.web.v1")
        self.assertEqual(len(payload["recipes"]), 154)
        self.assertEqual(len(payload["items"]), 366)


if __name__ == "__main__":
    unittest.main(verbosity=2)
