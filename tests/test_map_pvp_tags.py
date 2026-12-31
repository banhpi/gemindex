"""Checks for native map Peace / PvP tags from cMapBasicTable PK_TYPE.

Run: python -m pytest tests/test_map_pvp_tags.py
"""
from __future__ import annotations

import ast
import json
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TAGS_PATH = ROOT / "data" / "map_pvp_tags.json"
GEM_PATH = ROOT / "data" / "gem_loot_finder.json"
REGIONS_PATH = ROOT / "data" / "map_spawn_regions.json"
RION_PATH = ROOT / "data" / "rion_dungeon_audit.json"
PATCHTABLE_PATH = ROOT / "PatchTable_latest.bin"
STRINGS_PATH = ROOT / "data" / "probes" / "patchtable_full_keys.json"
requires_patchtable = unittest.skipUnless(
    PATCHTABLE_PATH.is_file(), "PatchTable_latest.bin is local-only"
)
requires_patchtable_and_strings = unittest.skipUnless(
    PATCHTABLE_PATH.is_file() and STRINGS_PATH.is_file(),
    "needs local PatchTable_latest.bin and patchtable_full_keys.json",
)
BUILDER_PATH = ROOT / "tools" / "build_map_pvp_tags.py"
SERVER_PATH = ROOT / "server.py"
APP_PATH = ROOT / "static" / "js" / "app.js"
CSS_PATH = ROOT / "static" / "css" / "styles.css"


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


class MapPvpTagDataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tags = load_json(TAGS_PATH)
        cls.gem = load_json(GEM_PATH)
        cls.regions = load_json(REGIONS_PATH)
        cls.rion = load_json(RION_PATH)
        cls.maps = cls.tags["maps"]
        cls.native = cls.tags["native_records"]
        cls.native_by_index = {int(r["map_index"]): r for r in cls.native}

    def test_schema_source_and_rules(self):
        doc = self.tags
        self.assertEqual(doc["schema"], "gem_index.map_pvp_tags.v1")
        self.assertEqual(doc["generated_by"], "tools/build_map_pvp_tags.py")
        source = doc["source"]
        self.assertEqual(source["table"], "cMapBasicTable")
        self.assertEqual(source["tag_field"], "PK_TYPE")
        self.assertEqual(source["tag_enum"], "eNetAreaPkType")
        self.assertEqual(source["area_field"], "AREA_TYPE")
        self.assertEqual(source["record_count"], 135)
        self.assertEqual(len(source["patchtable_sha256"]), 64)
        self.assertEqual(doc["rules"], {
            "SAFE": "Peace",
            "FREE_PK": "PvP",
            "PK": "PvP",
            "FREE_PK_ALL": "PvP",
            "RVR": "PvP",
        })

    def test_pk_types_use_game_zone_labels_and_icons(self):
        pk = self.tags["pk_types"]
        self.assertEqual(set(pk), {"SAFE", "FREE_PK", "PK", "FREE_PK_ALL", "RVR"})
        self.assertEqual(pk["SAFE"]["code"], 1)
        self.assertEqual(pk["SAFE"]["tag"], "Peace")
        self.assertEqual(pk["SAFE"]["zone_label"], "Safe Zone")
        self.assertEqual(pk["SAFE"]["icon_asset"], "SPR_Icon_Zone_Peace")
        self.assertEqual(pk["FREE_PK"]["zone_label"], "Lawless Zone")
        self.assertEqual(pk["FREE_PK"]["icon_asset"], "SPR_Icon_Zone_Battle")
        self.assertEqual(pk["PK"]["zone_label"], "Conflict Zone")
        self.assertEqual(pk["PK"]["icon_asset"], "SPR_Icon_Zone_Neutrality")
        self.assertEqual(pk["FREE_PK_ALL"]["zone_label"], "Brawl Zone")
        self.assertEqual(pk["FREE_PK_ALL"]["icon_asset"], "SPR_Icon_Zone_Baron")
        self.assertEqual(pk["RVR"]["tag"], "PvP")
        self.assertIsNone(pk["RVR"]["zone_label"])
        self.assertIsNone(pk["RVR"]["icon_asset"])

    def test_native_records_and_pk_counts(self):
        self.assertEqual(len(self.native), 135)
        self.assertEqual(len(self.native_by_index), 135)
        counts = Counter(r["pk_type"] for r in self.native)
        self.assertEqual(counts, {"SAFE": 101, "PK": 23, "FREE_PK_ALL": 4, "RVR": 5, "FREE_PK": 2})
        self.assertNotIn("NONE", counts)
        for record in self.native:
            expected = "Peace" if record["pk_type"] == "SAFE" else "PvP"
            self.assertEqual(record["tag"], expected, record["map_index"])
            self.assertEqual(record["world_key"], record["world_key"].upper())
        self.assertEqual(self.tags["summary"]["native_records"], 135)
        self.assertEqual(self.tags["summary"]["native_pk_counts"], {
            "SAFE": 101, "PK": 23, "FREE_PK": 2, "FREE_PK_ALL": 4, "RVR": 5,
        })
        self.assertEqual(self.tags["summary"]["native_tag_counts"], {"Peace": 101, "PvP": 34})

    def test_native_trigger_values_for_key_maps(self):
        expected = {
            1: "SAFE", 2: "SAFE", 12: "PK", 13: "SAFE", 28: "SAFE", 44: "SAFE",
            46: "FREE_PK", 2001: "FREE_PK", 5005: "SAFE", 5006: "SAFE", 5007: "SAFE",
            5101: "FREE_PK_ALL", 5102: "FREE_PK_ALL", 5103: "FREE_PK_ALL", 5104: "FREE_PK_ALL",
            6101: "SAFE", 6201: "SAFE", 6301: "SAFE", 6401: "SAFE", 6501: "SAFE",
            6601: "SAFE", 6701: "SAFE", 9013: "RVR", 9044: "RVR", 9084: "RVR", 10001: "RVR",
        }
        for map_index, pk_type in expected.items():
            self.assertEqual(self.native_by_index[map_index]["pk_type"], pk_type, map_index)
        self.assertEqual(self.native_by_index[2001]["area_type"], "INSTANCE_PVP")
        self.assertEqual(self.native_by_index[9013]["area_type"], "FACTIONWAR_RVR")
        self.assertEqual(self.native_by_index[10001]["area_type"], "COLONYWAR_RVR")

    def test_every_app_map_is_tagged_with_peace_or_pvp(self):
        app_keys = {m["world_key"] for m in self.gem["maps"]}
        app_keys |= set((self.regions.get("maps") or {}).keys())
        app_keys |= set((self.rion.get("maps") or {}).keys())
        self.assertEqual(len(app_keys), 66)
        self.assertEqual(set(self.maps), app_keys)
        self.assertEqual(self.tags["unresolved"], [])
        self.assertEqual(self.tags["summary"]["app_maps"], 66)
        self.assertEqual(self.tags["summary"]["tagged_app_maps"], 66)
        self.assertEqual(self.tags["summary"]["app_tag_counts"], {"Peace": 34, "PvP": 32})
        self.assertEqual(self.tags["summary"]["app_pk_counts"], {
            "SAFE": 34, "PK": 24, "FREE_PK": 2, "FREE_PK_ALL": 4, "RVR": 2,
        })
        for world_key, entry in self.maps.items():
            self.assertIn(entry["tag"], {"Peace", "PvP"}, world_key)
            self.assertEqual(entry["world_key"], world_key)
            if entry["pk_type"] == "SAFE":
                self.assertEqual(entry["tag"], "Peace", world_key)
            else:
                self.assertEqual(entry["tag"], "PvP", world_key)
            record = self.native_by_index[int(entry["map_index"])]
            self.assertEqual(entry["pk_type"], record["pk_type"], world_key)
            self.assertEqual(entry["tag"], record["tag"], world_key)
            self.assertEqual(entry["pk_type_code"], record["pk_type_code"], world_key)
            self.assertEqual(entry["area_type"], record["area_type"], world_key)

    def test_hero_trials_rion_and_cities_are_peace(self):
        weekly = [wk for wk in self.maps if wk.startswith("WORLD_WEEKLYDUNGEON")]
        self.assertEqual(len(weekly), 7)
        for wk in weekly:
            entry = self.maps[wk]
            self.assertEqual(entry["tag"], "Peace", wk)
            self.assertEqual(entry["pk_type"], "SAFE", wk)
            self.assertEqual(entry["pk_type_code"], 1, wk)
            self.assertEqual(entry["pk_icon_asset"], "SPR_Icon_Zone_Peace", wk)
        for wk in ("WORLD_RIONDUNGEON_01", "WORLD_RIONDUNGEON_02", "WORLD_RIONDUNGEON_03"):
            self.assertEqual(self.maps[wk]["tag"], "Peace", wk)
            self.assertEqual(self.maps[wk]["pk_type"], "SAFE", wk)
            self.assertIn(int(self.maps[wk]["map_index"]), {5005, 5006, 5007})
        for wk in ("WORLD_REBOLDOEUXCITY_01", "WORLD_REBOLDOEUXFIELD_01",
                   "WORLD_REBOLDOEUXBATTLE3_01", "WORLD_COIMBRACITY_01",
                   "WORLD_AUCHCITY_01", "WORLD_LOSTOLDOSCITY_01"):
            self.assertEqual(self.maps[wk]["tag"], "Peace", wk)
        self.assertEqual(self.maps["WORLD_REBOLDOEUXBATTLE3_01"]["map_index"], 44)

    def test_pvp_maps_and_duplicate_world_key_events(self):
        pvp_expected = {
            "WORLD_COIMBRAFIELD_01": "PK",
            "WORLD_TETRAFIELD_01": "PK",
            "WORLD_PORTOBELLOFIELD_01": "PK",
            "WORLD_AUCHFIELD_01": "PK",
            "WORLD_TORSCHELAB_01": "PK",
            "WORLD_LOSTOLDOSBATTLE_01": "FREE_PK",
            "WORLD_ARENABATTLE_01": "FREE_PK",
            "WORLD_DEADMANGROUND_01": "FREE_PK_ALL",
            "WORLD_DEADMANGROUND_02": "FREE_PK_ALL",
            "WORLD_DEADMANGROUND_03": "FREE_PK_ALL",
            "WORLD_DEADMANGROUND_04": "FREE_PK_ALL",
            "WORLD_KATOVICBATTLE2_01": "RVR",
            "WORLD_COLONYWAR_01": "RVR",
        }
        for wk, pk_type in pvp_expected.items():
            self.assertEqual(self.maps[wk]["tag"], "PvP", wk)
            self.assertEqual(self.maps[wk]["pk_type"], pk_type, wk)

        # Shared world keys resolve to the base city/field record, not the RvR event.
        coimbra = self.maps["WORLD_COIMBRACITY_01"]
        self.assertEqual(coimbra["map_index"], 13)
        self.assertEqual(coimbra["tag"], "Peace")
        self.assertEqual(coimbra["match"], "world_key+title_key")
        self.assertEqual([r["map_index"] for r in coimbra["alternate_records"]], [9013])
        self.assertEqual(coimbra["alternate_records"][0]["pk_type"], "RVR")
        self.assertEqual(coimbra["alternate_records"][0]["tag"], "PvP")

        rion_plains = self.maps["WORLD_REBOLDOEUXBATTLE3_01"]
        self.assertEqual(rion_plains["map_index"], 44)
        self.assertEqual(rion_plains["tag"], "Peace")
        self.assertEqual(rion_plains["match"], "world_key+title_key")
        self.assertEqual([r["map_index"] for r in rion_plains["alternate_records"]], [9044])
        self.assertEqual(rion_plains["alternate_records"][0]["tag"], "PvP")

        self.assertEqual(self.tags["summary"]["duplicate_native_world_keys"], [
            "WORLD_COIMBRACITY_01", "WORLD_REBOLDOEUXBATTLE3_01",
        ])

    def test_hidden_icon_aliases_resolve_by_title_key(self):
        expected = {
            "WORLD_ICON_STATUE": (1, "MAP_NAME_1", "Peace"),
            "WORLD_ICON_DUNGEON": (4, "MAP_NAME_4", "Peace"),
            "WORLD_ICON_CITY_02": (11, "MAP_NAME_11", "Peace"),
            "WORLD_ICON_CITY_03": (32, "MAP_NAME_32", "PvP"),
        }
        self.assertEqual(self.tags["summary"]["title_key_aliases"], 4)
        for wk, (map_index, title_key, tag) in expected.items():
            entry = self.maps[wk]
            self.assertEqual(entry["match"], "title_key", wk)
            self.assertEqual(entry["map_index"], map_index, wk)
            self.assertEqual(entry["title_key"], title_key, wk)
            self.assertEqual(entry["tag"], tag, wk)

    def test_staged_paths_use_logical_provenance(self):
        sys.path.insert(0, str(ROOT / "tools"))
        import build_map_pvp_tags as builder
        stage = Path(tempfile.gettempdir()) / "gemminer_stage"
        self.assertEqual(builder.rel_str(TAGS_PATH), "data/map_pvp_tags.json")
        self.assertEqual(
            builder.rel_str(stage / "data" / "map_spawn_regions.json"),
            "data/map_spawn_regions.json",
        )
        self.assertEqual(
            builder.rel_str(stage / "data" / "nested" / "file.json"),
            "data/nested/file.json",
        )
        self.assertEqual(
            builder.rel_str(stage / "PatchTable_latest.bin"),
            "PatchTable_latest.bin",
        )

    @requires_patchtable_and_strings
    def test_builder_reproduces_committed_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "map_pvp_tags.json"
            proc = subprocess.run(
                [
                    sys.executable, str(BUILDER_PATH),
                    "--input", str(PATCHTABLE_PATH),
                    "--strings", str(STRINGS_PATH),
                    "--gem", str(GEM_PATH),
                    "--regions", str(REGIONS_PATH),
                    "--rion-audit", str(RION_PATH),
                    "--out", str(out),
                ],
                capture_output=True, text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            rebuilt = load_json(out)
        self.assertEqual(rebuilt, self.tags)
        self.assertEqual(rebuilt["summary"]["app_maps"], 66)

    @requires_patchtable
    def test_builder_reads_modified_pk_trigger_from_input(self):
        # Change PK_TYPE SAFE -> PK for map 44 inside an in-memory copy of the
        # record and check the parser follows the native byte, not a fixed list.
        sys.path.insert(0, str(ROOT / "tools"))
        import build_map_pvp_tags as builder
        raw = bytearray(PATCHTABLE_PATH.read_bytes())
        records = builder.parse_map_basic(bytes(raw))
        target = next(r for r in records if r["map_index"] == 44)
        anchor = target["record_start"] + 17
        record = builder.parse_map_record_at(raw, anchor)
        self.assertIsNotNone(record)
        zone_pos = raw.find(b"MAP_ZONE_REBOLDOEUXBATTLE3_01", record["record_start"])
        self.assertGreater(zone_pos, record["record_start"])
        details_start = zone_pos - 1 - 48 - 35
        self.assertEqual(raw[details_start + 3], 1)  # SAFE
        self.assertEqual(record["pk_type"], "SAFE")
        self.assertEqual(record["tag"], "Peace")
        raw[details_start + 3] = 3  # PK
        changed = builder.parse_map_record_at(bytes(raw), anchor)
        self.assertEqual(changed["pk_type"], "PK")
        self.assertEqual(changed["tag"], "PvP")

    def test_static_wiring_server_route_and_packaging(self):
        server_src = SERVER_PATH.read_text(encoding="utf-8")
        self.assertIn('/data/map_pvp_tags.json', server_src)
        self.assertIn('tools/build_map_pvp_tags.py', server_src)
        app_src = APP_PATH.read_text(encoding="utf-8")
        self.assertRegex(app_src, r'fetch\("/data/map_pvp_tags\.json"\)')
        self.assertIn("MAP_PVP_TAGS", app_src)
        self.assertIn("mapPvpTagBadge", app_src)
        self.assertIn("data-map-pvp", app_src)
        self.assertIn("map-pvp-badge--", app_src)
        self.assertIn("regionPvpSummaryHtml", app_src)
        self.assertIn("data-region-pvp", app_src)
        self.assertIn('const key = tag === "PvP" ? "pvp" : "peace"', app_src)
        css = CSS_PATH.read_text(encoding="utf-8")
        self.assertIn(".badge.map-pvp-badge--peace", css)
        self.assertIn(".badge.map-pvp-badge--pvp", css)
        self.assertIn(".badge.map-pvp-count--peace", css)
        self.assertIn(".badge.map-pvp-count--pvp", css)
        self.assertIn(".region-pvp-summary", css)
        self.assertIn(".map-pvp-detail", css)

        package = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
        self.assertIn("data/map_pvp_tags.json", package["build"]["files"])
        android_src = (ROOT / "android" / "build_apk.py").read_text(encoding="utf-8")
        data_sources = None
        for node in ast.parse(android_src).body:
            if isinstance(node, ast.Assign) and any(
                isinstance(target, ast.Name) and target.id == "DATA_SOURCES" for target in node.targets
            ):
                data_sources = ast.literal_eval(node.value)
        self.assertIn("data/map_pvp_tags.json", data_sources)
        self.assertEqual(data_sources["data/map_pvp_tags.json"], "data/map_pvp_tags.json")
        gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
        self.assertIn("!/data/map_pvp_tags.json", gitignore)

        if (ROOT / "updater" / "manifest.py").is_file():
            manifest_src = (ROOT / "updater" / "manifest.py").read_text(encoding="utf-8")
            self.assertIn('id="map_pvp_tags"', manifest_src)
            self.assertIn("tools/build_map_pvp_tags.py", manifest_src)
            diffs_src = (ROOT / "updater" / "diffs.py").read_text(encoding="utf-8")
            self.assertIn('details["map_pvp_tags"]', diffs_src)
            self.assertIn("data/map_pvp_tags.json", diffs_src)

    def test_updater_manifest_outputs_and_diff(self):
        if not (ROOT / "updater" / "manifest.py").is_file():
            self.skipTest("standalone PatchTable content updater is not part of this release")
        from updater.diffs import analyze
        from updater.manifest import production_manifest
        manifest = production_manifest()
        outputs = manifest.outputs()
        self.assertEqual(outputs.get("data/map_pvp_tags.json"), "maps_spawns")
        step = next(s for s in manifest.steps if s.id == "map_pvp_tags")
        self.assertEqual(step.outputs, ("data/map_pvp_tags.json",))
        ids = [s.id for s in manifest.steps]
        self.assertLess(ids.index("rion_dungeon_audit"), ids.index("map_pvp_tags"))
        self.assertLess(ids.index("map_pvp_tags"), ids.index("k87_farm_finder"))

        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp)
            staged_path = stage / "data" / "map_pvp_tags.json"
            staged_path.parent.mkdir(parents=True)
            staged = load_json(TAGS_PATH)
            staged["maps"]["WORLD_REBOLDOEUXCITY_01"]["tag"] = "PvP"
            staged_path.write_text(json.dumps(staged, ensure_ascii=False), encoding="utf-8")
            report = analyze(ROOT, stage, ["data/map_pvp_tags.json"])
        self.assertIn("maps_spawns", report)
        details = report["maps_spawns"]["details"]["map_pvp_tags"]
        self.assertEqual(details["changed_count"], 1)
        self.assertEqual(details["changed"][0]["id"], "WORLD_REBOLDOEUXCITY_01")

    def test_server_route_returns_tags(self):
        try:
            from fastapi.testclient import TestClient
            import server
        except Exception as exc:  # pragma: no cover
            self.skipTest(f"server/TestClient unavailable: {exc}")
        client = TestClient(server.app)
        res = client.get("/data/map_pvp_tags.json")
        self.assertEqual(res.status_code, 200)
        payload = res.json()
        self.assertEqual(payload["schema"], "gem_index.map_pvp_tags.v1")
        self.assertEqual(payload["summary"]["tagged_app_maps"], 66)
        self.assertEqual(payload["maps"]["WORLD_WEEKLYDUNGEONMON_01"]["tag"], "Peace")


if __name__ == "__main__":
    unittest.main()
