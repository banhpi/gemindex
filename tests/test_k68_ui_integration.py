#!/usr/bin/env python3
"""
K68 UI Integration Tests.

Validates that the K68 PatchTable-verified spawn data is wired into the
Loot Companion UI (K50 map explorer):

  1. Canonical data integrity (verified-only, world_key present, counts).
  2. map_index_to_world_key.json consistency with the canonical file.
  3. server.py exposes /data/k68_spawn_drop_verified.json and serves it.
  4. app.js boots K68 data, resolves it by world_key in openMap, and renders
     the K68 spawns section with provenance labels.
  5. styles.css defines the K68 spawn table styles.

Read-only: does not modify any canonical game data.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_ROOT = ROOT / "data"
STATIC_JS = ROOT / "static" / "js" / "app.js"
STATIC_CSS = ROOT / "static" / "css" / "styles.css"
SERVER_PY = ROOT / "server.py"
K68_CANONICAL = DATA_ROOT / "monster_map_spawn_drop_verified.json"
K68_MAP_MAP = DATA_ROOT / "research" / "k68_spawn_table_parse" / "map_index_to_world_key.json"


def load_json(path: Path):
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


class K68UIIntegrationTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.k68 = load_json(K68_CANONICAL) if K68_CANONICAL.exists() else None
        cls.js = STATIC_JS.read_text(encoding="utf-8") if STATIC_JS.exists() else ""
        cls.css = STATIC_CSS.read_text(encoding="utf-8") if STATIC_CSS.exists() else ""
        cls.server = SERVER_PY.read_text(encoding="utf-8") if SERVER_PY.exists() else ""

    # -- 1. Canonical data integrity -----------------------------------------

    def test_canonical_exists_and_is_valid(self):
        self.assertIsNotNone(self.k68, "K68 canonical file missing")
        self.assertEqual(self.k68.get("schema_version"), 1)
        self.assertFalse(self.k68.get("canonical_data_modified", True))

    def test_canonical_counts(self):
        s = self.k68["summary"]
        self.assertEqual(s["total_spawn_records"], 1875)
        self.assertEqual(s["wiki_verified"], 1509)
        self.assertEqual(s["wiki_unverified_excluded"], 366)
        self.assertEqual(s["maps_with_verified_data"], 40)

    def test_canonical_maps_have_world_key_and_verified_only_spawns(self):
        self.assertEqual(len(self.k68["maps"]), 40)
        for map_idx, m in self.k68["maps"].items():
            self.assertTrue(m.get("world_key"), f"map {map_idx} missing world_key")
            self.assertEqual(m["authority"], ("MAP_VIEW_VERIFIED" if int(map_idx) in (3, 5) else "PARSED_VERIFIED"))
            self.assertEqual(m["total_verified"], len(m["spawns"]), f"map {map_idx} total_verified != spawn count")
            for sp in m["spawns"]:
                self.assertIsNotNone(sp.get("monster_name"), f"map {map_idx} spawn has null name")
                self.assertIsNotNone(sp.get("monster_level"), f"map {map_idx} spawn has null level")

    def test_unverified_only_maps_excluded(self):
        # Maps 9/18/21/5006/5007/5101-5104 had 0 verified spawns -> not in canonical
        for map_idx in ("9", "18", "21", "5006", "5007", "5101", "5102", "5103", "5104"):
            self.assertNotIn(map_idx, self.k68["maps"], f"unverified-only map {map_idx} should be excluded")

    def test_maps_3_and_5_are_map_view_verified(self):
        self.assertEqual(self.k68["maps"]["3"]["authority"], "MAP_VIEW_VERIFIED")
        self.assertEqual(self.k68["maps"]["3"]["in_game_observed"], True)
        self.assertEqual(self.k68["maps"]["5"]["authority"], "MAP_VIEW_VERIFIED")
        self.assertEqual(self.k68["maps"]["5"]["in_game_observed"], True)
        # all other maps are PARSED_VERIFIED
        for map_idx, m in self.k68["maps"].items():
            if int(map_idx) not in (3, 5):
                self.assertEqual(m["authority"], "PARSED_VERIFIED")

    # -- 2. map_index_to_world_key consistency --------------------------------

    def test_map_index_to_world_key_consistent_with_canonical(self):
        mapping = load_json(K68_MAP_MAP)
        mapping = {int(k): v for k, v in mapping.items()}
        for map_idx, m in self.k68["maps"].items():
            self.assertEqual(mapping.get(int(map_idx)), m["world_key"],
                             f"map {map_idx} world_key mismatch between mapping and canonical")

    # -- 3. server.py route ----------------------------------------------------

    def test_server_defines_k68_route(self):
        self.assertIn("K68_SPAWN_FILE", self.server)
        self.assertIn("/data/k68_spawn_drop_verified.json", self.server)
        self.assertIn("monster_map_spawn_drop_verified.json", self.server)

    def test_server_route_serves_canonical_file(self):
        try:
            from fastapi.testclient import TestClient
            import server
        except Exception as exc:  # pragma: no cover
            self.skipTest(f"server/TestClient unavailable: {exc}")
        client = TestClient(server.app)
        resp = client.get("/data/k68_spawn_drop_verified.json")
        self.assertEqual(resp.status_code, 200)
        payload = resp.json()
        self.assertEqual(payload["summary"]["wiki_verified"], 1509)
        self.assertEqual(len(payload["maps"]), 40)

    # -- 4. app.js wiring ------------------------------------------------------

    def test_app_boot_loads_k68(self):
        self.assertIn('fetch("/data/k68_spawn_drop_verified.json")', self.js)
        self.assertIn("K68_BY_WORLD_KEY", self.js)
        self.assertIn("k68r.ok", self.js)

    def test_open_map_resolves_k68_by_world_key(self):
        self.assertIn("const k68 = K68_BY_WORLD_KEY[worldKey] || null", self.js)
        self.assertIn("k68Html", self.js)
        self.assertIn("K68 verified spawns", self.js)
        self.assertIn("dataNotesParts.push(k68Html)", self.js)

    def test_open_map_provenance_labels(self):
        self.assertIn("MAP_VIEW_VERIFIED", self.js)
        self.assertIn("PARSED_VERIFIED", self.js)
        self.assertIn("provLabel", self.js)
        self.assertIn("provCls", self.js)

    def test_k68_spawns_rendered_in_table(self):
        self.assertIn("k68-spawn-table", self.js)
        self.assertIn("monster_name", self.js)
        self.assertIn("spawn_list_index", self.js)

    # -- 5. styles.css ----------------------------------------------------------

    def test_css_defines_k68_styles(self):
        self.assertIn(".k68-spawn-wrap", self.css)
        self.assertIn("table.k68-spawn-table", self.css)
        self.assertIn(".k68-provenance", self.css)


if __name__ == "__main__":
    unittest.main(verbosity=2)
