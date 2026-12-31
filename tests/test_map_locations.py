"""Tests for the static map exits / zone points export and its wiring."""
from __future__ import annotations

import importlib.util
import json
import math
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOC_FILE = ROOT / "data" / "map_locations.json"
PATCHTABLE_AVAILABLE = (ROOT / "PatchTable_latest.bin").is_file()
requires_patchtable = unittest.skipUnless(
    PATCHTABLE_AVAILABLE, "PatchTable_latest.bin is local-only"
)


def _load_builder():
    spec = importlib.util.spec_from_file_location(
        "build_map_locations", ROOT / "tools" / "build_map_locations.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class MapLocationsDataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.payload = json.loads(LOC_FILE.read_text(encoding="utf-8"))
        cls.maps = cls.payload["maps"]

    def test_schema_and_summary(self):
        self.assertEqual(self.payload["schema"], "gem_index.map_locations.v1")
        summary = self.payload["summary"]
        self.assertEqual(summary["map_basic_records"], 135)
        self.assertEqual(summary["portal_records"], 116)
        self.assertEqual(summary["portal_link_records"], 116)
        self.assertEqual(summary["portal_list_visible"], 84)
        self.assertEqual(summary["exits_exported"], 82)
        self.assertEqual(summary["quest_gated_exits"], 3)
        self.assertEqual(summary["non_quest_gated_exits"], 0)
        self.assertEqual(summary["one_way_visible_map_pairs"], 0)
        self.assertEqual(summary["hidden_portal_links_skipped"], 32)
        self.assertEqual(summary["self_links_skipped"], 2)
        self.assertEqual(summary["shadow_map_records_skipped"], 2)
        self.assertEqual(summary["maps_exported"], len(self.maps))
        self.assertEqual(summary["exits_with_map_pixel"], 82)
        self.assertEqual(summary["waypoints_with_map_pixel"], 129)
        self.assertEqual(
            summary["exits_exported"],
            sum(len(m["exits"]) for m in self.maps.values()),
        )
        self.assertEqual(
            summary["waypoints_exported"],
            sum(len(m["waypoints"]) for m in self.maps.values()),
        )

    def test_thueringenwald_and_lakeside(self):
        tw = self.maps["WORLD_AUCHBATTLE_01"]
        self.assertEqual((tw["map_index"], tw["title_key"]), (33, "MAP_NAME_33"))
        self.assertEqual([e["to_world_key"] for e in tw["exits"]], ["WORLD_AUCHFIELD_01"])
        exit0 = tw["exits"][0]
        self.assertEqual(
            (
                exit0["portal_index"],
                exit0["to_map_index"],
                exit0["to_title_key"],
                exit0["to_name_en"],
                exit0["quest_required"],
                exit0["pos_x"],
                exit0["pos_z"],
                exit0["map_px"],
                exit0["map_py"],
            ),
            (66, 29, "MAP_NAME_29", "Thueringen Lakeside", False, 76.28, 291.29, 300.18, 17.76),
        )
        self.assertEqual(
            [
                (w["waypoint_index"], w["name_en"], w["price"], w["pos_x"], w["pos_z"], w["map_px"], w["map_py"])
                for w in tw["waypoints"]
            ],
            [
                (3301, "Thueringen Lakeside Entrance", 4300, 92.36, 239.82, 313.25, 59.44),
                (3302, "Thueringenwald Center", 4300, -25.548, -15.557, 217.39, 266.23),
                (3303, "Steep Road", 4300, 1.48, -230.59, 239.36, 440.36),
            ],
        )
        lakeside = self.maps["WORLD_AUCHFIELD_01"]
        self.assertEqual(
            [e["to_world_key"] for e in lakeside["exits"]],
            [
                "WORLD_PORTOBELLOBATTLE_01",
                "WORLD_AUCHCITY_01",
                "WORLD_AUCHBATTLE2_01",
                "WORLD_AUCHBATTLE_01",
                "WORLD_AUCHBATTLE3_01",
            ],
        )
        self.assertEqual(
            [e["to_name_en"] for e in lakeside["exits"]],
            [
                "Porto Bello, Deserted Quay",
                "City of Auch",
                "El Lago de Tres Hermanas",
                "Thueringenwald",
                "El Tejado Verde",
            ],
        )
        self.assertEqual(
            [w["name_en"] for w in lakeside["waypoints"]],
            [
                "Porto Bello Ruins",
                "El Lago de Tres Hermanas Bridge",
                "City of Auch Entrance",
            ],
        )
        self.assertTrue(all(e["quest_required"] is False for e in lakeside["exits"]))

    def test_quest_exits_and_hidden_portals(self):
        gated = sorted(
            (wk, e["to_world_key"])
            for wk, m in self.maps.items()
            for e in m["exits"]
            if e["quest_required"]
        )
        self.assertEqual(
            gated,
            sorted([
                ("WORLD_ALQUELTMOREZABATTLE_01", "WORLD_TETRABATTLE2_01"),
                ("WORLD_PORTOBELLOBATTLE_01", "WORLD_AUCHFIELD_01"),
                ("WORLD_TORSCHEDUNGEON2_01", "WORLD_TORSCHELAB_01"),
            ]),
        )
        # Scripted hidden portals (PORTAL_LIST=0) to quest maps are not exits.
        self.assertFalse(
            any(
                e["to_world_key"].startswith("WORLD_QUEST")
                for m in self.maps.values()
                for e in m["exits"]
            )
        )
        # Self links are skipped.
        self.assertTrue(
            all(e["to_world_key"] != wk for wk, m in self.maps.items() for e in m["exits"])
        )
        # Every link gate and cost is carried; on this build only the quest gate is used.
        gate_keys = (
            "req_family_level", "req_battle_power", "req_quest_index",
            "cost_money", "cost_item_index", "cost_item_count",
        )
        for wk, m in self.maps.items():
            for e in m["exits"]:
                for key in gate_keys:
                    self.assertIsInstance(e[key], int, f"{wk} {key}")
                    self.assertGreaterEqual(e[key], 0, f"{wk} {key}")
                if e["quest_required"]:
                    self.assertGreater(e["req_quest_index"], 0, wk)
                else:
                    self.assertEqual(tuple(e[k] for k in gate_keys), (0, 0, 0, 0, 0, 0), wk)
        # Shadow maps (MAP_INDEX 9xxx) never own a world-key page.
        self.assertTrue(all(m["map_index"] < 9000 for m in self.maps.values()))

    def test_waypoints_are_unique_and_named(self):
        for wk, m in self.maps.items():
            names = [w["name_en"].casefold() for w in m["waypoints"]]
            self.assertEqual(len(names), len(set(names)), wk)
            self.assertTrue(all(w["name_key"].startswith("WAYPOINT_MAP_") for w in m["waypoints"]))
            indexes = [w["waypoint_index"] for w in m["waypoints"]]
            self.assertEqual(indexes, sorted(indexes), wk)

    def test_every_exit_and_waypoint_has_a_map_pixel(self):
        for wk, m in self.maps.items():
            for item in list(m["exits"]) + list(m["waypoints"]):
                for key in ("pos_x", "pos_z", "map_px", "map_py"):
                    value = item[key]
                    self.assertIsInstance(value, (int, float), f"{wk} {key}")
                    self.assertTrue(math.isfinite(value), f"{wk} {key}")
                self.assertGreaterEqual(item["map_px"], 0, wk)
                self.assertLessEqual(item["map_px"], 512, wk)
                self.assertGreaterEqual(item["map_py"], 0, wk)
                self.assertLessEqual(item["map_py"], 512, wk)

    @requires_patchtable
    def test_waypoint_projection_matches_hound_evidence(self):
        builder = _load_builder()
        data = (ROOT / "PatchTable_latest.bin").read_bytes()
        records = {r["MAP_INDEX"]: r for r in builder.parse_map_basic(data)}
        evidence = json.loads(
            (ROOT / "data" / "research" / "map_spawn_regions_2026-12-25" / "hound_quest_evidence.json")
            .read_text(encoding="utf-8")
        )
        wp = evidence["waypoint"]
        px, py = builder.project_map_px(
            records[wp["map_index"]]["bounds"], wp["pos_x"], wp["pos_z"]
        )
        self.assertEqual([px, py], evidence["geometry"]["waypoint_projected_pixel"])
        map_wp = next(
            w for w in self.maps["WORLD_ALQUELTMOREZAFIELD_01"]["waypoints"]
            if w["waypoint_index"] == 501
        )
        self.assertEqual((map_wp["map_px"], map_wp["map_py"]), (px, py))

    @requires_patchtable
    def test_builder_matches_committed_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "map_locations.json"
            result = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "tools" / "build_map_locations.py"),
                    "--input",
                    str(ROOT / "PatchTable_latest.bin"),
                    "--out",
                    str(out),
                ],
                capture_output=True,
                text=True,
                cwd=str(ROOT),
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            rebuilt = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(rebuilt, self.payload)

    @requires_patchtable
    def test_builder_tables_are_found_by_structure(self):
        builder = _load_builder()
        data = (ROOT / "PatchTable_latest.bin").read_bytes()
        records = builder.parse_map_basic(data)
        self.assertEqual(len(records), 135)
        portal_table = builder.find_portal_table(data, {r["MAP_INDEX"] for r in records})
        self.assertEqual(portal_table["count"], 116)
        self.assertEqual(len(portal_table["links"]), 116)
        self.assertEqual(portal_table["portals"][66]["key"], "MAP_NAME_29")
        self.assertEqual(portal_table["portals"][66]["map_index"], 33)
        self.assertEqual(portal_table["portals"][65]["map_index"], 29)
        self.assertAlmostEqual(portal_table["portals"][66]["pos_x"], 76.28, places=2)
        self.assertAlmostEqual(portal_table["portals"][66]["pos_z"], 291.29, places=2)
        waypoint_table = builder.find_waypoint_table(data)
        self.assertEqual(waypoint_table["count"], 739)
        tw_waypoints = [w for w in waypoint_table["rows"] if w["map_index"] == 33]
        self.assertEqual([w["key"] for w in tw_waypoints], [
            "WAYPOINT_MAP_33_01", "WAYPOINT_MAP_33_02", "WAYPOINT_MAP_33_03",
        ])
        self.assertAlmostEqual(tw_waypoints[0]["pos_x"], 92.36, places=2)
        self.assertAlmostEqual(tw_waypoints[0]["pos_z"], 239.82, places=2)

    @requires_patchtable
    def test_map_parser_matches_k77_pipeline(self):
        builder = _load_builder()
        k77_path = (
            ROOT / "data" / "research" / "k77_monster_map_pipeline" / "build_k77_pipeline.py"
        )
        spec = importlib.util.spec_from_file_location("k77_parser_cross_check", k77_path)
        k77 = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(k77)
        data = (ROOT / "PatchTable_latest.bin").read_bytes()
        ours = {
            r["MAP_INDEX"]: (r["MAP_TITLE_STRKEY"], r["WORLD_ASSETKEY"])
            for r in builder.parse_map_basic(data)
        }
        theirs = {
            r["MAP_INDEX"]: (r["MAP_TITLE_STRKEY"], r["WORLD_ASSETKEY"])
            for r in k77.parse_map_basic(data)["records"]
        }
        self.assertEqual(ours, theirs)
        self.assertEqual(len(ours), 135)

    @requires_patchtable
    def test_localization_reads_keys_followed_by_digits(self):
        builder = _load_builder()
        data = (ROOT / "PatchTable_latest.bin").read_bytes()
        localized = builder.parse_localization(
            data,
            {
                "WAYPOINT_MAP_6_02",
                "WAYPOINT_MAP_33_01",
                "MAP_NAME_33",
                "GADGET_OBJECT_MEMORIAL",
            },
        )
        self.assertEqual(
            builder.english_name(localized, "WAYPOINT_MAP_6_02"),
            "Al Quelt Moreza Nartex West Warehouse",
        )
        self.assertEqual(
            builder.english_name(localized, "WAYPOINT_MAP_33_01"),
            "Thueringen Lakeside Entrance",
        )
        self.assertEqual(builder.english_name(localized, "MAP_NAME_33"), "Thueringenwald")

    def test_server_route(self):
        try:
            from fastapi.testclient import TestClient
            import server
        except Exception as exc:  # pragma: no cover
            self.skipTest(f"server/TestClient unavailable: {exc}")
        client = TestClient(server.app)
        response = client.get("/data/map_locations.json")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["schema"], "gem_index.map_locations.v1")
        tw = body["maps"]["WORLD_AUCHBATTLE_01"]
        self.assertEqual(tw["exits"][0]["to_world_key"], "WORLD_AUCHFIELD_01")
        self.assertEqual((tw["exits"][0]["map_px"], tw["exits"][0]["map_py"]), (300.18, 17.76))
        self.assertEqual(
            [w["name_en"] for w in tw["waypoints"]],
            ["Thueringen Lakeside Entrance", "Thueringenwald Center", "Steep Road"],
        )

    def test_static_wiring_and_cache_version(self):
        index = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
        js = (ROOT / "static" / "js" / "app.js").read_text(encoding="utf-8")
        css = (ROOT / "static" / "css" / "styles.css").read_text(encoding="utf-8")
        server_py = (ROOT / "server.py").read_text(encoding="utf-8")
        self.assertIn("styles.css?v=51", index)
        self.assertIn('fetch("/data/map_locations.json")', js)
        self.assertIn('@app.get("/data/map_locations.json")', server_py)
        self.assertIn('data-act="map-exit"', js)
        self.assertIn('data-act="map-back"', js)
        self.assertIn('const MAP_LOCATIONS = {};', js)
        for needle in (".map-connections-body", ".map-exit-btn", ".map-exit-quest",
                       ".map-waypoint-list", ".map-back-row", ".map-marker-layer",
                       ".map-marker-frame", ".map-loc-marker--waypoint",
                       ".map-loc-legend"):
            self.assertIn(needle, css)
        self.assertIn("function mapMarkerOverlayHtml(", js)
        self.assertIn("map-loc-marker--exit", js)
        self.assertIn("data-map-px=", js)
        self.assertIn("id=\"map-loc-hint\"", js)

    def test_updater_manifest_and_diff(self):
        if not (ROOT / "updater" / "manifest.py").is_file():
            self.skipTest("standalone PatchTable content updater is not part of this release")
        from updater.diffs import analyze
        from updater.manifest import production_manifest
        manifest = production_manifest()
        outputs = manifest.outputs()
        self.assertEqual(outputs.get("data/map_locations.json"), "maps_spawns")
        step = next(s for s in manifest.steps if s.id == "map_locations")
        self.assertEqual(step.script, "tools/build_map_locations.py")
        self.assertEqual(step.outputs, ("data/map_locations.json",))

        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp)
            (stage / "data").mkdir()
            changed = json.loads(LOC_FILE.read_text(encoding="utf-8"))
            changed["maps"]["WORLD_AUCHBATTLE_01"]["exits"].append({
                "portal_index": 999,
                "to_map_index": 1,
                "to_world_key": "WORLD_REBOLDOEUXCITY_01",
                "to_title_key": "MAP_NAME_1",
                "to_name_en": "Cite de Reboldoeux",
                "quest_required": False,
            })
            (stage / "data" / "map_locations.json").write_text(
                json.dumps(changed), encoding="utf-8"
            )
            result = analyze(ROOT, stage, ["data/map_locations.json"])
        self.assertIn("maps_spawns", result)
        cmp = result["maps_spawns"]["details"]["map_locations"]
        self.assertEqual(cmp["changed_count"], 1)
        self.assertEqual(cmp["added_count"], 0)
        self.assertEqual(result["maps_spawns"]["summary"]["map_locations_changed"], 1)


if __name__ == "__main__":
    unittest.main()
