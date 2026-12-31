"""Audit checks for the Rion Dungeon map-label and drop correction.

Run: python -m pytest tests/test_rion_dungeon_audit.py
"""
from __future__ import annotations

import json
import re
import struct
import subprocess
import sys
import tempfile
import unittest
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AUDIT_PATH = ROOT / "data" / "rion_dungeon_audit.json"
K77_PATH = ROOT / "data" / "research" / "k77_monster_map_pipeline" / "monster_map_roster_k77.json"
NATIVE_DROPS_PATH = ROOT / "data" / "research" / "native_drop_pipeline" / "native_drop_records.json"
GEM_PATH = ROOT / "data" / "gem_loot_finder.json"
SERVER_PATH = ROOT / "server.py"
APP_PATH = ROOT / "static" / "js" / "app.js"

MAP_SPECS = {
    "WORLD_RIONDUNGEON_01": (5005, "Rion Dungeon, Corridor", 151, 12),
    "WORLD_RIONDUNGEON_02": (5006, "Rion Dungeon, Cursed Corridor", 152, 18),
    "WORLD_RIONDUNGEON_03": (5007, "Rion Dungeon Hollow", 153, 20),
}
RION_MONSTER_IDS = list(range(260065, 260085))


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


class RionDungeonAuditDataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.audit = load_json(AUDIT_PATH)
        cls.k77 = load_json(K77_PATH)
        cls.native = load_json(NATIVE_DROPS_PATH)
        cls.gem = load_json(GEM_PATH)
        cls.k77_maps = {int(m["map_index"]): m for m in cls.k77["maps"]}
        cls.native_records = {
            int(r["native_monster_index_mid"]): r
            for r in cls.native["monster_records"]
            if r.get("native_monster_index_mid") is not None
        }
        cls.native_rows = defaultdict(list)
        for row in cls.native["drop_rows"]:
            cls.native_rows[int(row["drop_key"])].append(row)

    def test_schema_and_summary(self):
        self.assertEqual(self.audit["schema"], "gem_index.rion_dungeon_audit.v1")
        s = self.audit["summary"]
        self.assertEqual(s["maps"], 3)
        self.assertEqual(s["monsters"], 20)
        self.assertEqual(s["drop_keys"], [151, 152, 153])
        self.assertEqual(s["drop_rows"], 50)
        self.assertEqual(s["drop_items"], 22)
        self.assertEqual(s["missing_item_ids"], [4070111005])
        self.assertEqual(sorted(s["corrected_item_names"]), ["4020713006", "4020713007", "4020713008"])
        self.assertEqual(s["legacy_conflict_monster_ids"], list(range(260079, 260085)))
        self.assertEqual(s["legacy_wrong_world_key"], "WORLD_DEADMANGROUND_01")
        self.assertIn("5007", s["legacy_collision"])
        self.assertIn("WORLD_RIONDUNGEON_03", s["legacy_collision"])

    def test_maps_match_k77_native_rosters(self):
        self.assertEqual(set(self.audit["maps"]), set(MAP_SPECS))
        for world_key, (map_index, name_en, drop_index, drop_count) in MAP_SPECS.items():
            mp = self.audit["maps"][world_key]
            self.assertEqual(mp["world_key"], world_key)
            self.assertEqual(mp["map_index"], map_index)
            self.assertEqual(mp["name_en"], name_en)
            self.assertEqual(mp["area_name_en"], "Dungeon")
            self.assertEqual(mp["drop_index"], drop_index)
            self.assertEqual(mp["drop_rows"], drop_count)
            self.assertEqual(mp["drop_count"], drop_count)
            self.assertGreater(mp["spawn_point_rows_native"], 0)
            self.assertGreater(mp["spawn_list_row_count"], 0)
            self.assertGreater(mp["spawn_point_references"], 0)
            self.assertEqual(mp["monster_count"], len(mp["monsters"]))
            source = self.k77_maps[map_index]
            self.assertEqual(source["world_key_native"], world_key)
            source_ids = sorted(int(m["monster_id"]) for m in source["monsters"])
            self.assertEqual(sorted(int(m["monster_id"]) for m in mp["monsters"]), source_ids)
            for mon in mp["monsters"]:
                self.assertEqual(mon["native_drop_index"], drop_index)
                self.assertEqual(
                    int(self.native_records[int(mon["monster_id"])]["drop_index"]), drop_index
                )
                self.assertGreater(mon["spawn_point_count"], 0)
                self.assertGreaterEqual(len(mon["divisions"]), 1)

    def test_all_rion_monsters_are_covered_once(self):
        ids = sorted(
            int(mon["monster_id"])
            for mp in self.audit["maps"].values()
            for mon in mp["monsters"]
        )
        self.assertEqual(ids, RION_MONSTER_IDS)
        self.assertEqual(len(ids), len(set(ids)), "each Rion monster belongs to one native map")

    def test_drop_pools_match_native_rows(self):
        for world_key, (_, _, drop_index, drop_count) in MAP_SPECS.items():
            mp = self.audit["maps"][world_key]
            drops = mp["drops"]
            self.assertEqual(len(drops), drop_count)
            ids = [int(d["item_id"]) for d in drops]
            self.assertEqual(len(ids), len(set(ids)), f"duplicate drop items on {world_key}")
            native_items = []
            for row in self.native_rows[drop_index]:
                for slot in row["slot_items"]:
                    if slot.get("native_item_id"):
                        native_items.append(int(slot.get("legacy_csv_export_item_id") or slot["native_item_id"]))
            self.assertEqual(sorted(ids), sorted(set(native_items)))
            for drop in drops:
                self.assertEqual(drop["drop_key"], drop_index)
                self.assertIsInstance(drop["raw_rate"], int)
                self.assertGreater(drop["raw_rate"], 0)
                self.assertAlmostEqual(drop["rate_pct"], drop["raw_rate"] / 10000.0, places=4)
                self.assertTrue(drop["name_en"])

    def test_land_of_the_dead_claim_and_stale_drops_are_removed(self):
        hollow = self.audit["maps"]["WORLD_RIONDUNGEON_03"]
        hollow_ids = {int(d["item_id"]) for d in hollow["drops"]}
        for wrong_item in (4070110701, 4070110702, 4070110703, 4020713009, 4020713104, 4020110003):
            self.assertNotIn(wrong_item, hollow_ids)
        self.assertIn("WORLD_DEADMANGROUND_01", self.audit["summary"]["legacy_collision"])
        self.assertIn("WORLD_RIONDUNGEON_03", self.audit["summary"]["legacy_collision"])
        self.assertIn(4070111005, hollow_ids, "Pioneer Support Ticket is a native Hollow drop")
        self.assertEqual(
            next(d["rate_pct"] for d in hollow["drops"] if d["item_id"] == 4070111005), 6.0
        )
        self.assertEqual(
            next(d["rate_pct"] for d in hollow["drops"] if d["item_id"] == 4020713008), 0.5212
        )
        self.assertNotIn(4070110703, hollow_ids)
        self.assertTrue(any("20 monsters" in note for note in self.audit["notes"]))
        self.assertEqual(
            sorted(self.audit["summary"]["old_drops_removed_by_map"]["WORLD_RIONDUNGEON_03"]),
            [4020110003, 4020713009, 4020713104, 4070110701, 4070110702, 4070110703],
        )
        # Every page promotion scroll piece was only attached to these monsters.
        for iid in (4070110701, 4070110702, 4070110703):
            self.assertIn(iid, self.audit["summary"]["old_drop_item_ids_removed"])
        # Native names for the three material bundle boxes.
        names = self.audit["drop_items"]
        self.assertEqual(names["4020713006"]["name_en"], "Rion's Ordinary Material Bundle Box")
        self.assertEqual(names["4020713007"]["name_en"], "Rion's Rare Material Bundle Box")
        self.assertEqual(names["4020713008"]["name_en"], "Rion's Valuable Material Bundle Box")
        self.assertEqual(names["4070111005"]["name_en"], "Pioneer Support Ticket")
        self.assertEqual(names["4070111005"]["type"], "Etc")
        self.assertEqual(names["4070111005"]["category"], "Material")

    def test_legacy_conflicts_are_exactly_the_hollow_six(self):
        conflicts = self.audit["legacy_conflicts"]
        self.assertEqual([c["monster_id"] for c in conflicts], list(range(260079, 260085)))
        for conflict in conflicts:
            self.assertEqual(conflict["legacy_world_key"], "WORLD_DEADMANGROUND_01")
            self.assertEqual(conflict["legacy_patch_map_index"], 5007)
            self.assertEqual(conflict["legacy_spawn_table"], "MonsterSpawnListTable_5007")
            self.assertEqual(conflict["native_world_key"], "WORLD_RIONDUNGEON_03")
            self.assertEqual(conflict["native_map_index"], 5007)

    def test_canonical_dataset_counts_are_untouched(self):
        self.assertEqual(len(self.gem["items"]), 1105)
        self.assertEqual(len(self.gem["monsters"]), 1303)
        app_items = {int(i["id"]) for i in self.gem["items"]}
        self.assertNotIn(4070111005, app_items)
        hollow = self.audit["maps"]["WORLD_RIONDUNGEON_03"]
        patched = {int(d["item_id"]) for d in hollow["drops"]}
        app_monster = next(m for m in self.gem["monsters"] if int(m["id"]) == 260081)
        self.assertIn(4070110703, app_monster["drops"], "legacy CSV still has the old row; UI overlay replaces it")
        self.assertTrue({4070110703}.isdisjoint(patched))

    @unittest.skipUnless(
        (ROOT / "data" / "probes" / "patchtable_full_keys.json").is_file(),
        "needs local data/probes/patchtable_full_keys.json",
    )
    def test_builder_drift_mode_uses_staged_drop_rows(self):
        # A future PatchTable can change the Rion cDropTable rows. The updater
        # step passes --allow-content-drift so the audit still builds from the
        # staged rows instead of blocking the whole update.
        fake = bytearray(b"MAP_NAME_45" + b"\0" * 8 + struct.pack("<i", 100))
        for i in range(100):
            row = bytearray(130)
            struct.pack_into("<qq", row, 0, (151, 152, 153)[i % 3], i + 1)
            struct.pack_into("<i", row, 16, 3)
            struct.pack_into("<q", row, 30, 60000)
            struct.pack_into("<10q", row, 50, 4070111005, 0, 0, 0, 0, 0, 0, 0, 0, 0)
            fake.extend(row)
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            patch = tmp_path / "PatchTable_latest.bin"
            out = tmp_path / "rion.json"
            patch.write_bytes(bytes(fake))
            base_cmd = [
                sys.executable, str(ROOT / "tools" / "build_rion_dungeon_audit.py"),
                "--patchtable", str(patch), "--out", str(out),
                "--roster-label", "k77_staged_test.json",
            ]
            bad = subprocess.run(base_cmd, capture_output=True, text=True)
            self.assertNotEqual(bad.returncode, 0, "drift must fail without --allow-content-drift")
            ok = subprocess.run(base_cmd + ["--allow-content-drift"], capture_output=True, text=True)
            self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
            doc = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(doc["sources"]["k77_roster"], "k77_staged_test.json")
            self.assertIn("151, 152, 153", doc["notes"][-1])
            self.assertIn("staged cDropTable rows", doc["notes"][-1])
            for wk, mp in doc["maps"].items():
                self.assertEqual(mp["drop_count"], 1, wk)
                self.assertEqual(mp["drops"][0]["item_id"], 4070111005)
                self.assertIn("differs from native_drop_records.json", mp["drop_source"])
                self.assertEqual(mp["monster_count"], len(mp["monsters"]))

    def test_static_wiring_and_server_route(self):
        server_src = SERVER_PATH.read_text(encoding="utf-8")
        self.assertIn('/data/rion_dungeon_audit.json', server_src)
        self.assertIn('tools/build_rion_dungeon_audit.py', server_src)
        app_src = APP_PATH.read_text(encoding="utf-8")
        self.assertIn('RION_DUNGEON_AUDIT', app_src)
        self.assertIn('applyRionDungeonAudit', app_src)
        self.assertIn('isNativeDropSource', app_src)
        self.assertIn('native_rion_cDropTable', app_src)
        self.assertIn('NATIVE_EXTRA_MAPS', app_src)
        self.assertRegex(app_src, r'fetch\("/data/rion_dungeon_audit\.json"\)')
        if (ROOT / "updater" / "manifest.py").is_file():
            manifest_src = (ROOT / "updater" / "manifest.py").read_text(encoding="utf-8")
            self.assertIn('id="rion_dungeon_audit"', manifest_src)
            self.assertIn("--allow-content-drift", manifest_src)
            self.assertIn("--roster-label", manifest_src)
            diffs_src = (ROOT / "updater" / "diffs.py").read_text(encoding="utf-8")
            self.assertIn('details["rion_dungeon_audit"]', diffs_src)
        package = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
        self.assertIn("data/rion_dungeon_audit.json", package["build"]["files"])
        apk_src = (ROOT / "android" / "build_apk.py").read_text(encoding="utf-8")
        self.assertIn("data/rion_dungeon_audit.json", apk_src)
        try:
            from fastapi.testclient import TestClient
            import server
        except Exception as exc:  # pragma: no cover
            self.skipTest(f"server/TestClient unavailable: {exc}")
        client = TestClient(server.app)
        res = client.get("/data/rion_dungeon_audit.json")
        self.assertEqual(res.status_code, 200)
        payload = res.json()
        self.assertEqual(payload["schema"], "gem_index.rion_dungeon_audit.v1")
        self.assertEqual(payload["summary"]["monsters"], 20)
        self.assertEqual(payload["summary"]["drop_rows"], 50)


if __name__ == "__main__":
    unittest.main()
