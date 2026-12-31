#!/usr/bin/env python3
"""Focused checks for K81 equipment sets data and GEM Index UI wiring."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
PIPELINE = ROOT / "data" / "research" / "k81_equipment_sets_pipeline"
WEB_FILE = PIPELINE / "web" / "k81_equipment_sets_web.json"
SOURCE_FILE = PIPELINE / "outputs" / "k81_equipment_sets.json"
BUILDER = PIPELINE / "build_k81_sets_web.py"
APP_JS = ROOT / "static" / "js" / "app.js"
INDEX_HTML = ROOT / "static" / "index.html"
STYLES_CSS = ROOT / "static" / "css" / "styles.css"
SERVER_PY = ROOT / "server.py"


def load_builder():
    spec = importlib.util.spec_from_file_location("build_k81_sets_web", BUILDER)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


class K81EquipmentSetsWebTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.payload = json.loads(WEB_FILE.read_text(encoding="utf-8"))
        cls.source = json.loads(SOURCE_FILE.read_text(encoding="utf-8"))
        cls.sets = {entry["set_index"]: entry for entry in cls.payload["sets"]}

    def test_export_exists_and_matches_builder(self):
        builder = load_builder()
        fresh = builder.build_payload(SOURCE_FILE)
        self.assertEqual(self.payload, fresh)
        self.assertEqual(self.payload["schema"], "k81.equipment_sets.web.v1")
        self.assertEqual(len(self.payload["sets"]), 28)
        self.assertEqual(self.payload["unattached_set_effects"]["count"], 16)
        self.assertEqual(self.payload["unattached_set_effects"]["row_count"], 39)
        self.assertEqual(
            self.payload["unattached_set_effects"]["set_indexes"],
            [40015, 40017, 40027, 40028, 40029, 40030, 40031, 40032,
             40033, 40034, 40035, 40036, 40038, 40040, 41033, 41036],
        )
        self.assertEqual(self.payload["source"]["sha256"], self.source["source"]["sha256"])
        self.assertEqual(
            self.payload["source"]["source_output_sha256"],
            hashlib.sha256(SOURCE_FILE.read_bytes()).hexdigest(),
        )
        labels = self.payload["labels"]
        self.assertEqual(labels["set_title"], "Set information")
        self.assertEqual(labels["set_effect_title"], "Set effect")
        self.assertEqual(labels["set_number_template"], "{0} Set -")
        self.assertEqual(labels["set_effect_desc_template"], "{0} {1}")
        self.assertEqual(labels["set_count_template"], "{0}/{1} set")

    def test_dead_set_and_piece_membership(self):
        dead = self.sets[40_025]
        self.assertEqual(dead["label"], "Dead Set")
        self.assertEqual(dead["piece_count"], 8)
        self.assertEqual(dead["equip_row_count"], 16)
        self.assertEqual(dead["bonus_keys"], [2, 4, 6])
        self.assertEqual(
            [bonus["label"] for bonus in dead["bonuses"]],
            [
                "2 Set - PvP Damage +4%",
                "4 Set - Receiving PvP Damage Resistance +4%",
                "6 Set - Attack Power +7",
            ],
        )
        self.assertTrue(all(bonus["reachable_by_unique_pieces"] for bonus in dead["bonuses"]))
        wrath = next(piece for piece in dead["pieces"] if piece["name"] == "Wrath of the Dead")
        self.assertEqual(wrath["item_ids"], [4010170006, 4010175006])
        self.assertEqual(wrath["category"], "Weapon")
        single = self.sets[40_014]
        self.assertEqual(single["label"], "Prophet's Bracelet")
        self.assertEqual(single["piece_count"], 1)
        self.assertEqual(single["bonus_keys"], [3])

    def test_set_grade_export(self):
        expected = {
            "Normal": 1, "Magic": 3, "Rare": 10, "Epic": 9,
            "Legendary": 1, "Mythic": 3, "Elder": 1,
        }
        counts = {}
        for set_index, entry in self.sets.items():
            self.assertTrue(entry["rarity"], f"set {set_index} has a rarity")
            self.assertGreaterEqual(entry["grade_value"], 1)
            counts[entry["rarity"]] = counts.get(entry["rarity"], 0) + 1
            for piece in entry["pieces"]:
                self.assertEqual(piece["rarity"], entry["rarity"])
                self.assertEqual(piece["grade_value"], entry["grade_value"])
        self.assertEqual(counts, expected)
        self.assertEqual(self.payload["counts"]["set_rarity_histogram"], expected)
        self.assertEqual((self.sets[40_025]["rarity"], self.sets[40_025]["grade_value"]), ("Epic", 4))
        self.assertEqual((self.sets[40_001]["rarity"], self.sets[40_001]["grade_value"]), ("Normal", 1))
        self.assertEqual((self.sets[40_000]["rarity"], self.sets[40_000]["grade_value"]), ("Mythic", 6))
        self.assertEqual((self.sets[40_039]["rarity"], self.sets[40_039]["grade_value"]), ("Elder", 7))

    def test_ui_server_and_styles_are_wired(self):
        js = APP_JS.read_text(encoding="utf-8") + "\n" + (APP_JS.parent / "search.js").read_text(encoding="utf-8")
        html = INDEX_HTML.read_text(encoding="utf-8")
        css = STYLES_CSS.read_text(encoding="utf-8")
        server = SERVER_PY.read_text(encoding="utf-8")
        self.assertIn('data-act="subview" data-sub="sets"', html)
        self.assertIn("Equipment Sets", html)
        self.assertIn('fetch("/data/k81_equipment_sets.json")', js)
        self.assertIn("crafting: null, gameSets: null", js)
        self.assertIn("function gameSetList()", js)
        self.assertIn("function gameSetById(id)", js)
        self.assertIn("function gameSetForItem(itemId)", js)
        self.assertIn("function gameSetSearchText(s)", js)
        self.assertIn("function gameSetBadge(itemId)", js)
        self.assertIn("function gameSetDerivedBadge(s)", js)
        self.assertIn("function gameSetRarity(s)", js)
        self.assertIn("function gameSetRarityKey(s)", js)
        self.assertIn("function gameSetGradeBadge(s)", js)
        self.assertIn("function gameSetWishlistStoredId(setIndex)", js)
        self.assertIn("function gameSetWishlistSetIndex(storedId)", js)
        self.assertIn("function gameSetIsWishlisted(s)", js)
        self.assertIn("function wishlistButtonView(isSet, wished)", js)
        self.assertIn("function gameSetWishlistButton(s)", js)
        self.assertIn("function closeFavoritesForModal()", js)
        self.assertIn("function syncOpenWishlistButtons()", js)
        self.assertIn("function toggleGameSetWishlist(setId)", js)
        self.assertIn('kind === "gset-own" || kind === "gset-unown"', js)
        self.assertIn("Equipment sets (", js)
        self.assertIn("fav-thumb--set", js)
        self.assertIn("Open an item or equipment set", js)
        self.assertIn("All grades", js)
        self.assertIn("Sort: Grade", js)
        self.assertIn("function onKeydownDelegate(e)", js)
        self.assertIn('document.addEventListener("keydown", onKeydownDelegate)', js)
        self.assertIn("function gameSetSectionHtml(itemId)", js)
        self.assertIn("function gameSetCard(s)", js)
        self.assertIn("function openGameSet(id)", js)
        self.assertIn('data-act="gset"', js)
        self.assertIn('kind === "gset"', js)
        self.assertIn("game equipment set", js)
        self.assertIn("local PatchTable equipment + set-effect tables", js)
        self.assertIn('gameSetList().length', js)
        # K74 adapter contract remains intact.
        self.assertIn("raw.set_bonuses || null", js)
        # Personal sets and import/export are retired; Equipment Sets remain.
        for removed in (
            'data-act="sets"',
            "Export pack",
            "Import pack",
            'id="menu-btn"',
            'id="overflow-menu"',
            'id="export-btn"',
            'id="import-btn"',
            'id="import-file"',
            "#overflow-menu",
            "#menu-btn",
        ):
            self.assertNotIn(removed, html)
        for removed_fn in (
            "function openMySets()",
            "function setCard",
            "function openSetEditor",
            "function doExport",
            "function doImport",
        ):
            self.assertNotIn(removed_fn, js)
        self.assertNotIn("You have no equipment sets yet", js)
        self.assertNotIn("#overflow-menu", js)
        self.assertNotIn("#menu-btn", js)
        self.assertIn("K81_EQUIPMENT_SETS_WEB_FILE", server)
        self.assertIn('@app.get("/data/k81_equipment_sets.json")', server)
        self.assertIn(".gset-card", css)
        self.assertIn(".gset-card-open", css)
        self.assertIn(".gset-wish-btn", css)
        self.assertIn(".fav-thumb--set", css)
        self.assertIn(".gset-badge", css)
        self.assertIn(".gset-note", css)
        self.assertIn(".gset-inline", css)
        self.assertIn(".gset-bonus-row", css)
        self.assertIn(".gset-warning-badge", css)
        self.assertIn(".gset-derived-badge", css)
        self.assertIn("gset-grade-badge", js)
        self.assertIn(".gset-modal-grade", css)
        self.assertIn(".card.r-Elder", css)
        self.assertIn(".badge.rarity.Elder { background: #17757a; }", css)
        self.assertIn('id="f3" class="select" aria-label="Filter by rarity or grade"', html)
        self.assertIn("border-left-color: var(--rarity-accent", css)
        self.assertIn("color: var(--rarity-ink", css)
        self.assertIn('styles.css?v=51', html)
        self.assertIn('app.js?v=58', html)
        self.assertIn('search.js?v=36', html)

    def test_ui_behavior(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node unavailable")
        result = subprocess.run(
            [node, str(ROOT / "tests" / "test_k81_equipment_sets_ui.js")],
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
        response = TestClient(server.app).get("/data/k81_equipment_sets.json")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["schema"], "k81.equipment_sets.web.v1")
        self.assertEqual(len(payload["sets"]), 28)
        self.assertEqual(payload["sets"][0]["set_index"], 40000)

    def test_equipment_set_wishlist_round_trip(self):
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
        key = 1_000_000_000_000 + int(self.sets[40_025]["set_index"])
        with tempfile.TemporaryDirectory() as tmp:
            state_file = Path(tmp) / "user_state.json"
            with mock.patch.object(server, "STATE_FILE", state_file):
                client = TestClient(server.app)
                response = client.post(f"/api/state/owned/{key}/toggle")
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.json()["owned"], [key])
                response = client.post("/api/state/owned/4010170006/toggle")
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.json()["owned"], [key, 4010170006])
                saved = json.loads(state_file.read_text(encoding="utf-8"))
                self.assertEqual(saved["owned"], [key, 4010170006])
                response = client.post(f"/api/state/owned/{key}/toggle")
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.json()["owned"], [4010170006])
                normalized = server._normalize_import_state(
                    {"sets": [], "owned": [key, 4010170006]}
                )
                self.assertEqual(normalized["owned"], [key, 4010170006])


if __name__ == "__main__":
    unittest.main(verbosity=2)
