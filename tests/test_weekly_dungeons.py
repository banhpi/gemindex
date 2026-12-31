"""Tests for the Hero Trials weekly dungeon export and its wiring."""
from __future__ import annotations

import ast
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEEKLY_FILE = ROOT / "data" / "weekly_dungeons.json"
K78_WEB = ROOT / "data" / "research" / "k78_hero_pipeline" / "web" / "k78_heroes_web.json"
K78_HEROES = ROOT / "data" / "research" / "k78_hero_pipeline" / "outputs" / "k78_heroes.json"

EXPECTED_DAYS = [
    ("MON", "Monday", "Monday Dungeon", "Hall of Ages", "WORLD_WEEKLYDUNGEONMON_01", 6101, 201, 10),
    ("TUE", "Tuesday", "Tuesday Dungeon", "Hall of Hellfire", "WORLD_WEEKLYDUNGEONTUE_01", 6201, 202, 10),
    ("WED", "Wednesday", "Wednesday Dungeon", "Hall of Floods", "WORLD_WEEKLYDUNGEONWED_01", 6301, 203, 9),
    ("THU", "Thursday", "Thursday Dungeon", "Hall of Forests", "WORLD_WEEKLYDUNGEONTHU_01", 6401, 204, 10),
    ("FRI", "Friday", "Friday Dungeon", "Hall of Hearts", "WORLD_WEEKLYDUNGEONFRI_01", 6501, 205, 10),
    ("SAT", "Saturday", "Saturday Dungeon", "Hall of Earth", "WORLD_WEEKLYDUNGEONSAT_01", 6601, 206, 10),
    ("SUN", "Sunday", "Sunday Dungeon", "Hall of Solitude", "WORLD_WEEKLYDUNGEONSUN_01", 6701, 207, 12),
]


class WeeklyDungeonsDataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.payload = json.loads(WEEKLY_FILE.read_text(encoding="utf-8"))
        cls.days = cls.payload["days"]
        cls.summary = cls.payload["summary"]
        cls.heroes_web = json.loads(K78_WEB.read_text(encoding="utf-8"))["heroes"]
        cls.heroes_k78 = json.loads(K78_HEROES.read_text(encoding="utf-8"))["heroes"]

    def test_schema_and_summary(self):
        self.assertEqual(self.payload["schema"], "gem_index.weekly_dungeons.v1")
        self.assertEqual(self.payload["open_hour_utc"], 4)
        self.assertEqual(self.summary["days"], 7)
        self.assertEqual(self.summary["open_hour_utc"], 4)
        self.assertEqual(self.summary["heroes_listed"], 71)
        self.assertEqual(self.summary["distinct_heroes"], 71)
        self.assertEqual(self.summary["family_level"], 20)
        self.assertEqual(self.summary["encourage_power"], 148000)
        self.assertEqual(self.summary["free_minutes_per_week"], 30)
        self.assertEqual(self.summary["max_reserve_hours"], 20.0)
        self.assertEqual(self.summary["map_limits_with_open_day"], 7)
        self.assertEqual(len(self.days), 7)
        self.assertEqual(
            self.summary["heroes_per_day"],
            {name: count for _, name, _, _, _, _, _, count in EXPECTED_DAYS},
        )
        self.assertEqual(
            sum(len(day["heroes"]) for day in self.days),
            self.summary["heroes_listed"],
        )
        self.assertEqual(
            len({h["id"] for day in self.days for h in day["heroes"]}),
            self.summary["distinct_heroes"],
        )

    def test_seven_day_schedule(self):
        for index, (day, expected) in enumerate(zip(self.days, EXPECTED_DAYS), start=1):
            day_key, day_name, label, hall, world_key, map_index, limit, hero_count = expected
            with self.subTest(day=day_key):
                self.assertEqual(day["day_index"], index)
                self.assertEqual(day["day_key"], day_key)
                self.assertEqual(day["day_name"], day_name)
                self.assertEqual(day["dungeon_label"], label)
                self.assertEqual(day["hall_name"], hall)
                self.assertEqual(day["world_key"], world_key)
                self.assertEqual(day["map_index"], map_index)
                self.assertEqual(day["map_limit_index"], limit)
                self.assertEqual(day["char_limit_index"], limit)
                self.assertEqual(day["open_weekdays"], [day_key])
                self.assertEqual(day["map_limit_type"], "WEEKLY_LIMIT")
                self.assertEqual(day["reset_type"], "WEEK")
                self.assertEqual(day["open_hour_utc"], 4)
                self.assertEqual(day["require_type"], "FAMILY_LEVEL")
                self.assertEqual(day["require_value"], 20)
                self.assertEqual(day["req_family_level"], 20)
                self.assertEqual(day["encourage_power"], 148000)
                self.assertEqual(day["free_minutes_per_week"], 30)
                self.assertEqual(day["max_reserve_hours"], 20.0)
                self.assertEqual(day["hero_count"], hero_count)
                self.assertEqual(len(day["heroes"]), hero_count)
                slots = [h["slot"] for h in day["heroes"]]
                self.assertEqual(slots, sorted(slots), "hero slots follow CHAR_LIMIT_KEY order")
                self.assertEqual(len(set(slots)), hero_count, "each hero slot is used once per day")
                self.assertTrue(all(1 <= slot <= 24 for slot in slots), "hero slots stay inside the native 1..24 range")
                self.assertIn(f"on {day_name}", day["description"])
                self.assertIn("04 o'clock", day["description"])
                self.assertTrue(day["stage_text"])
                self.assertEqual(len(day["map_limit_asset_keys"]), 2)

    def test_drop_pools_match_native_cdrop_and_remove_old_csv_rows(self):
        expected = {
            "MON": (6101, 16, 3, 0, 107, "Hero Piece RandomBox of Ages"),
            "TUE": (6201, 12, 3, 0, 86, "Hero Piece RandomBox of Hellfire"),
            "WED": (6301, 13, 3, 0, 86, "Hero Piece RandomBox of Floods"),
            "THU": (6401, 11, 3, 0, 80, "Hero Piece RandomBox of Forests"),
            "FRI": (6501, 3, 3, 0, 0, "Hero Piece RandomBox of Hearts"),
            "SAT": (6601, 28, 3, 0, 222, "Hero Piece RandomBox of Earth"),
            "SUN": (6701, 30, 3, 0, 233, "Hero Piece RandomBox of Solitude"),
        }
        drop_items = self.payload["drop_items"]
        native = json.loads(
            (ROOT / "data" / "research" / "native_drop_pipeline" / "native_drop_records.json").read_text(encoding="utf-8")
        )
        native_rows = {}
        for row in native["drop_rows"]:
            native_rows.setdefault(row["drop_key"], []).append(row)
        self.assertIn("cDropTable", self.payload["source"]["native_tables"])
        self.assertIn("cDropTable", self.payload["rules"]["drops"])
        for day in self.days:
            with self.subTest(day=day["day_key"]):
                drop_index, row_count, unique_count, piece_count, excluded_pieces, random_box = expected[day["day_key"]]
                summary = day["drop_summary"]
                self.assertEqual(day["drop_index"], day["map_index"])
                self.assertEqual(day["drop_index"], drop_index)
                self.assertEqual(summary["rows"], row_count)
                self.assertEqual(summary["unique_items"], unique_count)
                self.assertEqual(len(day["drops"]), unique_count)
                self.assertEqual(summary["monster_piece_items"], piece_count)
                self.assertEqual(summary["excluded_monster_piece_items"], excluded_pieces)
                self.assertEqual(summary["equipment_items"], 0)
                self.assertEqual(summary["special_items"], ["Vis", "Crystal", random_box])
                self.assertEqual(len(native_rows[drop_index]), row_count)
                native_unique = set()
                for row in native_rows[drop_index]:
                    for item_id in row["nonzero_items"]:
                        native_unique.add(101 if int(item_id) == 102 else int(item_id))
                self.assertEqual(len(day["drops"]), 3)
                self.assertTrue({d["item_id"] for d in day["drops"]} <= native_unique)
                self.assertTrue(all(drop_items[str(d["item_id"])]["category"] != "Monster Piece" for d in day["drops"]))
                vis = next(d for d in day["drops"] if d["item_id"] == 101)
                self.assertEqual(vis["native_item_id"], 102)
                self.assertEqual(vis["rate_pct"], 100.0)
                crystal = next(d for d in day["drops"] if d["item_id"] == 4070110003)
                self.assertEqual(crystal["rate_pct"], 5.808)
                box = next(d for d in day["drops"] if drop_items[str(d["item_id"])]["category"] == "Random Box")
                self.assertEqual(drop_items[str(box["item_id"])]["name_en"], random_box)
                self.assertEqual(box["rate_pct"], 0.0122)
                self.assertEqual({d["item_id"] for d in day["drops"]}, {101, 4070110003, box["item_id"]})
                for drop in day["drops"]:
                    meta = drop_items[str(drop["item_id"])]
                    self.assertTrue(meta["name_en"])
                    self.assertNotEqual(meta["type"], "Equipment")
                    self.assertNotIn(meta["category"], ("Weapon", "Armor", "Glove", "Shoes", "Belt", "Necklace", "Earring", "Ring", "Artifact"))
                names = [drop_items[str(d["item_id"])]["name_en"] for d in day["drops"]]
                self.assertNotIn("Magic Mineral Ore", names)
                self.assertNotIn("Bloody Mary Staff", names)
                self.assertNotIn("Clean Armor", names)
        self.assertEqual(len(drop_items), 9)
        self.assertEqual(self.summary["drop_rows_total"], 113)
        self.assertEqual(self.summary["drop_unique_items_total"], len(drop_items))
        self.assertEqual(self.summary["drop_unique_items_total"], 9)
        self.assertEqual(self.summary["drop_excluded_monster_piece_items"], 814)
        self.assertEqual(self.summary["drop_monster_piece_days"], [])
        self.assertEqual(self.summary["drop_no_monster_piece_days"], ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"])
        self.assertEqual(self.summary["drop_equipment_items"], 0)
        self.assertIn("Friday's drop index 6501 has none", self.payload["drop_check"]["monster_pieces"])
        self.assertIn("excludes them from every hall's drops", self.payload["drop_check"]["monster_pieces"])
        self.assertIn("no equipment drops", self.payload["drop_check"]["other_drops"])

    def test_weekly_mob_rosters_use_the_day_drop_index(self):
        regions = json.loads((ROOT / "data" / "map_spawn_regions.json").read_text(encoding="utf-8"))
        expected_mobs = {"MON": 12, "TUE": 6, "WED": 6, "THU": 10, "FRI": 8, "SAT": 8, "SUN": 8}
        total = 0
        for day in self.days:
            with self.subTest(day=day["day_key"]):
                region = regions["maps"][day["world_key"]]
                self.assertEqual(region["monster_count"], expected_mobs[day["day_key"]])
                self.assertEqual(len(region["monsters"]), expected_mobs[day["day_key"]])
                for monster in region["monsters"]:
                    self.assertEqual(monster["native_drop_index"], day["drop_index"])
                    self.assertEqual(monster["level"], 80)
                    self.assertEqual(monster["native_grade"], "Normal")
                    self.assertEqual(monster["native_custom_group_drop"], 0)
                total += region["monster_count"]
        self.assertEqual(total, 58)

    def test_heroes_join_to_k78_and_have_icons(self):
        by_id = {h["id"]: h for h in self.heroes_web}
        by_char = {h["character_index"]: h for h in self.heroes_k78}
        seen = []
        for day in self.days:
            for hero in day["heroes"]:
                with self.subTest(day=day["day_key"], hero=hero["id"]):
                    self.assertTrue(hero["name"])
                    self.assertIn(hero["character_index"], by_char)
                    self.assertEqual(by_char[hero["character_index"]]["code"], hero["id"])
                    self.assertEqual(by_char[hero["character_index"]]["name"], hero["name"])
                    self.assertIn(hero["id"], by_id)
                    self.assertEqual(by_id[hero["id"]]["name"], hero["name"])
                    web = by_id[hero["id"]]
                    self.assertFalse(web.get("icon_missing"))
                    icon = (web.get("icon") or "").lstrip("/")
                    self.assertTrue(icon.startswith("static/images/characters/"))
                    self.assertTrue((ROOT / icon).exists(), f"missing icon file for {hero['id']}: {icon}")
                    seen.append(hero["id"])
        self.assertEqual(len(seen), 71)
        self.assertEqual(len(set(seen)), 71)

    def test_known_hero_lists(self):
        by_key = {day["day_key"]: day for day in self.days}
        self.assertEqual(by_key["MON"]["heroes"][0], {
            "slot": 1,
            "character_index": 1000100100,
            "id": "RETIFF",
            "name": "Retiff",
        })
        self.assertEqual(
            [h["name"] for h in by_key["SUN"]["heroes"]],
            [
                "Ganazu", "Verita", "Andre", "Adelina", "Claire", "Marie",
                "Catherine", "Kurt", "Sage Emilia", "Becky", "Roht", "Cutie Claire",
            ],
        )
        self.assertIn("Roizia", [h["name"] for h in by_key["WED"]["heroes"]])
        self.assertIn("Echella", [h["name"] for h in by_key["FRI"]["heroes"]])

    def test_rules_and_source(self):
        rules = self.payload["rules"]
        self.assertIn("04:00 UTC Monday", rules["game_day"])
        self.assertIn("cCharLimitTable", rules["heroes"])
        self.assertIn("cMapLimitTable", self.payload["source"]["native_tables"])
        self.assertIn("cMapLimitKeyTable", self.payload["source"]["native_tables"])
        self.assertIn("cCharLimitTable", self.payload["source"]["native_tables"])

    @unittest.skipUnless((ROOT / "PatchTable_latest.bin").is_file(), "PatchTable_latest.bin is local-only")
    def test_builder_rebuild_matches_data_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "weekly_dungeons.json"
            proc = subprocess.run(
                [sys.executable, str(ROOT / "tools" / "build_weekly_dungeons.py"), "--out", str(out)],
                cwd=ROOT,
                capture_output=True,
                text=True,
                timeout=120,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertTrue(out.exists())
            self.assertEqual(out.read_text(encoding="utf-8"), WEEKLY_FILE.read_text(encoding="utf-8"))

    def test_server_route(self):
        try:
            from fastapi.testclient import TestClient
            import server
        except Exception as exc:  # pragma: no cover
            self.skipTest(f"server/TestClient unavailable: {exc}")
        client = TestClient(server.app)
        response = client.get("/data/weekly_dungeons.json")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["schema"], "gem_index.weekly_dungeons.v1")
        self.assertEqual(len(body["days"]), 7)
        self.assertEqual(body["open_hour_utc"], 4)
        self.assertEqual(body["days"][4]["hall_name"], "Hall of Hearts")

    def test_static_wiring(self):
        index = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
        js = (ROOT / "static" / "js" / "app.js").read_text(encoding="utf-8")
        css = (ROOT / "static" / "css" / "styles.css").read_text(encoding="utf-8")
        server_py = (ROOT / "server.py").read_text(encoding="utf-8")
        self.assertIn("styles.css?v=51", index)
        self.assertIn('fetch("/data/weekly_dungeons.json")', js)
        self.assertIn('@app.get("/data/weekly_dungeons.json")', server_py)
        self.assertIn("const WEEKLY_DUNGEONS = { days: [], summary: {}, rules: {}, open_hour_utc: 4 };", js)
        self.assertIn("function weeklyDungeonClock(", js)
        self.assertIn("function weeklyDungeonHtml(", js)
        self.assertIn("function applyWeeklyDungeonDrops(", js)
        self.assertIn("function weeklyResetTimeText(", js)
        self.assertIn("Today in game", js)
        self.assertIn('data-weekly-card=', js)
        self.assertIn("map-weekly-today", js)
        self.assertIn("function provenanceBadgeClass(", js)
        self.assertIn("NATIVE_DROP_TABLE", js)
        self.assertNotIn("Hero Trials weekly dungeon · ${days.length} days", js)
        self.assertIn('return mapStats(map).weekly ? "Hero Trials" : mapAreaName(map);', js)
        self.assertIn("map-allowed-heroes", js)
        self.assertIn('id="map-weekly-section"', js)
        self.assertIn('data-target="map-weekly-section"', js)
        self.assertIn('data-act="map-waypoint"', js)
        self.assertIn('id="map-waypoint-card"', js)
        self.assertIn("function startWeeklyClock(", js)
        self.assertIn("setInterval(weeklyTick, 30000)", js)
        self.assertIn("data-weekly-clock-day=", js)
        for needle in (".map-weekly-section", ".map-weekly-now", ".map-weekly-day.is-today",
                       ".map-weekly-rules", ".map-weekly-open", ".map-weekly-hero",
                       ".map-weekly-hero img", ".map-weekly-badge--today",
                       ".map-weekly-badge--current", ".map-weekly-days",
                       ".map-card.map-weekly-today", ".badge.prov-native",
                       ".map-weekly-day-drops", ".map-weekly-drop-audit"):
            self.assertIn(needle, css)

    def test_fetch_assets_stay_in_packaging_lists(self):
        js = (ROOT / "static" / "js" / "app.js").read_text(encoding="utf-8")
        fetch_urls = sorted(set(re.findall(r"fetch\(\s*['\"](/data/[^'\"]+)['\"]", js)))
        self.assertIn("/data/weekly_dungeons.json", fetch_urls)
        self.assertIn("/data/map_locations.json", fetch_urls)
        android_src = (ROOT / "android" / "build_apk.py").read_text(encoding="utf-8")
        data_sources = None
        for node in ast.parse(android_src).body:
            if isinstance(node, ast.Assign) and any(
                isinstance(target, ast.Name) and target.id == "DATA_SOURCES" for target in node.targets
            ):
                data_sources = ast.literal_eval(node.value)
        self.assertIsInstance(data_sources, dict, "android/build_apk.py must declare DATA_SOURCES")
        package = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
        electron_files = set(package.get("build", {}).get("files", []))
        for url in fetch_urls:
            rel = url.lstrip("/")
            with self.subTest(asset=rel):
                self.assertIn(rel, data_sources, f"Android DATA_SOURCES is missing {rel}")
                source_path = data_sources[rel]
                self.assertTrue((ROOT / source_path).is_file(), f"{source_path} does not exist on disk")
                self.assertIn(source_path, electron_files, f"package.json build.files is missing {source_path}")

    def test_updater_manifest_and_diff(self):
        if not (ROOT / "updater" / "manifest.py").is_file():
            self.skipTest("standalone PatchTable content updater is not part of this release")
        from updater.diffs import analyze
        from updater.manifest import production_manifest
        manifest = production_manifest()
        outputs = manifest.outputs()
        self.assertEqual(outputs.get("data/weekly_dungeons.json"), "maps_spawns")
        step = next(s for s in manifest.steps if s.id == "weekly_dungeons")
        self.assertEqual(step.script, "tools/build_weekly_dungeons.py")
        self.assertEqual(step.outputs, ("data/weekly_dungeons.json",))
        self.assertIn("--heroes", step.args)
        self.assertTrue(any("k78_heroes.json" in a for a in step.args))
        self.assertTrue((ROOT / step.script).exists())

        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp)
            (stage / "data").mkdir()
            changed = json.loads(WEEKLY_FILE.read_text(encoding="utf-8"))
            changed["days"][0]["description"] = "Changed Monday description."
            extra = dict(changed["days"][0])
            extra["day_key"] = "FUN"
            extra["day_name"] = "Funday"
            changed["days"].append(extra)
            (stage / "data" / "weekly_dungeons.json").write_text(
                json.dumps(changed), encoding="utf-8"
            )
            result = analyze(ROOT, stage, ["data/weekly_dungeons.json"])
        self.assertIn("maps_spawns", result)
        cmp = result["maps_spawns"]["details"]["weekly_dungeons"]
        self.assertEqual(cmp["changed_count"], 1)
        self.assertEqual(cmp["added_count"], 1)
        self.assertEqual(cmp["removed_count"], 0)
        self.assertEqual(result["maps_spawns"]["summary"]["weekly_dungeons_changed"], 1)
        self.assertEqual(result["maps_spawns"]["summary"]["weekly_dungeons_added"], 1)


if __name__ == "__main__":
    unittest.main()
