#!/usr/bin/env python3
"""Data, server, and build checks for full monster drops and map markers."""
from __future__ import annotations

import csv
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


class FullDropsDataTests(unittest.TestCase):
    def test_full_csv_counts_and_historical_baseline(self):
        def read_csv(path, encoding):
            with open(path, "r", encoding=encoding, newline="") as f:
                rows = [r for r in csv.DictReader(f) if (r.get("Monster ID") or "").strip()]
            return rows

        full = read_csv(ROOT / "GEM_monster_drops_full.csv", "cp1252")
        hist = read_csv(ROOT / "GEM_monster_drops(Monster drops).csv", "cp949")
        self.assertEqual(len(full), 21777)
        self.assertEqual(len(hist), 9953)
        full_ids = {str(r.get("Monster ID", "")).strip() for r in full}
        hist_ids = {str(r.get("Monster ID", "")).strip() for r in hist}
        self.assertEqual(len(full_ids), 643)
        self.assertEqual(len(hist_ids), 410)
        self.assertTrue(hist_ids.issubset(full_ids))

    def test_coverage_audit_matches_full_csv(self):
        audit = json.loads((ROOT / "data" / "monster_drop_coverage_audit.json").read_text(encoding="utf-8"))
        self.assertEqual(audit["historical_rows"], 9953)
        self.assertEqual(audit["full_rows"], 21777)
        self.assertEqual(audit["historical_unique_monster_ids"], 410)
        self.assertEqual(audit["full_unique_monster_ids"], 643)
        self.assertEqual(audit["alias_summary"]["alias_monster_ids"], 233)
        self.assertEqual(audit["alias_summary"]["alias_rows"], 11824)
        self.assertEqual(audit["alias_summary"]["unmapped_native_direct_ids"], [])
        self.assertEqual(audit["map_audit"]["maps_audited"], 63)
        self.assertEqual(audit["map_audit"]["maps_with_monsters_without_drops"], 13)

    def test_tetra_drops_present_in_loot_finder(self):
        data = json.loads((ROOT / "data" / "gem_loot_finder.json").read_text(encoding="utf-8"))
        self.assertTrue(data["sources"]["monster_drops_csv"].replace("\\", "/").endswith("GEM_monster_drops_full.csv"))
        self.assertTrue(data["sources"]["monster_drops_historical_csv"].replace("\\", "/").endswith("GEM_monster_drops(Monster drops).csv"))
        by_id = {int(m["id"]): m for m in data["monsters"]}
        tetra = by_id[10134]
        self.assertEqual(len(tetra["drops"]), 20)
        self.assertFalse(tetra["zero_loot"])
        with_drops = [m for m in data["monsters"] if (m.get("drops") or []) and not m.get("zero_loot")]
        self.assertEqual(len(with_drops), 640)
        self.assertEqual(sum(1 for m in data["monsters"] if m.get("zero_loot")), 663)
        self.assertEqual(data["stats"]["maps"], 63)

    def test_monster_grades_match_k83_native_profiles(self):
        data = json.loads((ROOT / "data" / "gem_loot_finder.json").read_text(encoding="utf-8"))
        k83 = json.loads((ROOT / "data" / "research" / "k83_monster_profiles_pipeline" / "web" / "k83_monster_profiles_web.json").read_text(encoding="utf-8"))
        profiles = k83["profiles"]
        by_id = {str(m["id"]): m for m in data["monsters"]}
        mismatches = [
            (mid, m.get("grade"), profiles[mid].get("grade"))
            for mid, m in by_id.items()
            if mid in profiles and m.get("grade") != profiles[mid].get("grade")
        ]
        self.assertEqual(mismatches, [])
        self.assertEqual([m for m in data["monsters"] if m.get("grade") == "FieldBoss"], [])
        for mid in ("220002", "220007", "220011", "220019", "290012", "290013"):
            self.assertEqual(by_id[mid]["grade"], "Field Boss", f"monster {mid} grade")
        self.assertEqual(by_id["310002"]["grade"], "Boss Instance")
        self.assertEqual(by_id["10005"]["grade"], "Elite")
        self.assertTrue(data["sources"]["k83_monster_profiles_web"].replace("\\", "/").endswith("k83_monster_profiles_web.json"))
        self.assertEqual(sum(data["stats"]["monster_grade_sources"].values()), len(data["monsters"]))
        drop_sources = [src for it in data["items"] for src in (it.get("drops_from") or [])
                        if isinstance(src, dict) and src.get("id") is not None]
        drop_sources += [src for c in data["monster_codex"] for src in (c.get("drops_from") or [])
                         if isinstance(src, dict) and src.get("id") is not None]
        self.assertEqual([
            (src["id"], src.get("grade"))
            for src in drop_sources
            if by_id.get(str(src["id"])) and src.get("grade") != by_id[str(src["id"])]["grade"]
        ], [])
        import build_loot_finder_data as builder
        by_id_grades, by_name_level = builder.load_k83_grades(builder.K83_WEB_PROFILES)
        self.assertEqual(by_id_grades[220011], "Field Boss")
        self.assertEqual(by_name_level[("captain scharffenberger", 69)], "Field Boss")
        self.assertNotIn(("dilos latem", 35), by_name_level)

    def test_historical_drop_rows_still_used_for_build_validation(self):
        import build_loot_finder_data as builder
        self.assertEqual(builder.DROPS_CSV.name, "GEM_monster_drops_full.csv")
        self.assertEqual(builder.HISTORICAL_DROPS_CSV.name, "GEM_monster_drops(Monster drops).csv")
        hist = builder.load_drops_csv(builder.HISTORICAL_DROPS_CSV)
        full = builder.load_drops_csv(builder.DROPS_CSV)
        self.assertEqual(len(hist[0]), 410)
        self.assertEqual(len(full[0]), 643)
        self.assertEqual(len(full[1]), 1105)
        self.assertTrue(set(hist[0]).issubset(set(full[0])))


class NativeMapSpawnRegionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.regions = json.loads((ROOT / "data" / "map_spawn_regions.json").read_text(encoding="utf-8"))
        cls.audit = json.loads((ROOT / "data" / "map_monster_spawn_audit.json").read_text(encoding="utf-8"))
        cls.zone = json.loads((ROOT / "static" / "images" / "maps" / "zone_maps.json").read_text(encoding="utf-8"))

    def test_schema_and_summary_counts(self):
        self.assertEqual(self.regions.get("schema"), "gem_index.map_spawn_regions.v1")
        self.assertEqual(self.audit.get("schema"), "gem_index.map_monster_spawn_audit.v1")
        s = self.regions["summary"]
        self.assertEqual(s["app_maps_total"], 63)
        self.assertEqual(s["native_matched_maps"], 52)
        self.assertEqual(s["unmatched_app_maps"], 11)
        self.assertEqual(s["native_monster_map_associations"], 560)
        self.assertEqual(s["unique_spawn_points"], 7023)
        self.assertEqual(s["unique_spawn_points_including_no_art"], 7034)
        self.assertEqual(s["on_land_points"], 6743)
        self.assertEqual(s["off_land_points"], 280)
        self.assertEqual(s["regions_total"], 1051)
        self.assertEqual(s["regions_visible"], 986)
        self.assertEqual(s["maps_without_zone_art"], ["WORLD_COLONYWAR_01"])
        self.assertEqual(s["points_without_zone_art"], 11)
        self.assertEqual(len(self.regions["maps"]), 52)
        self.assertEqual(len(self.audit["unmatched_app_maps"]), 11)

    def test_projection_formula_and_region_shapes(self):
        total_points = 0
        for wk, m in self.regions["maps"].items():
            proj = m["projection"]
            self.assertEqual(proj["method"], "client_minimap_formula")
            self.assertIn("UpdateMinimapData", proj["formula_version"])
            for mon in m["monsters"]:
                self.assertEqual(len(mon["spawn_points"]), mon["spawn_point_count"], wk)
                for p in mon["spawn_points"]:
                    self.assertGreaterEqual(p["px"], 0)
                    self.assertLessEqual(p["px"], 512)
                    self.assertGreaterEqual(p["py"], 0)
                    self.assertLessEqual(p["py"], 512)
                    total_points += 1
            for region in m["regions"]:
                self.assertTrue(region["path"].startswith("M ") and region["path"].endswith(" Z"), wk)
                self.assertGreaterEqual(region["point_count"], 1)
                self.assertTrue(region["monster_ids"])
                if region["visible_on_land"]:
                    self.assertGreater(region["on_land_points"], 0, wk)
                if m["zone_art"]["available"]:
                    self.assertIn(region["visible_on_land"], (True, False))
            for mon in m["monsters"]:
                if mon["land_check_available"] and mon["on_land_points"] == 0:
                    self.assertEqual(mon["visible_region_count"], 0, (wk, mon["monster_id"]))
                    self.assertEqual(mon["visible_region_ids"], [])
        self.assertGreater(total_points, 7000)

    def test_land_of_the_dead_native_rosters_and_shared_points(self):
        m46 = self.regions["maps"]["WORLD_LOSTOLDOSBATTLE_01"]
        m5101 = self.regions["maps"]["WORLD_DEADMANGROUND_01"]
        m5102 = self.regions["maps"]["WORLD_DEADMANGROUND_02"]
        m5103 = self.regions["maps"]["WORLD_DEADMANGROUND_03"]
        m5104 = self.regions["maps"]["WORLD_DEADMANGROUND_04"]
        self.assertEqual([m["monster_id"] for m in m5101["monsters"]], list(range(260045, 260065)))
        self.assertEqual([m["monster_id"] for m in m5102["monsters"]], list(range(260045, 260065)))
        self.assertEqual(sorted(m["monster_id"] for m in m5103["monsters"]), [220024] + list(range(260091, 260111)))
        self.assertEqual(sorted(m["monster_id"] for m in m5104["monsters"]), [220024] + list(range(260091, 260111)))
        self.assertNotIn(260079, [m["monster_id"] for m in m5101["monsters"]])
        m46_boss = [m for m in m46["monsters"] if m["monster_id"] == 220022][0]
        self.assertIn("field_boss", m46_boss["flags"])
        self.assertEqual(m46_boss["spawn_points"][0]["pos_x"], -134.52)
        chief3 = [m for m in m5103["monsters"] if m["monster_id"] == 220024][0]
        self.assertIn("field_boss", chief3["flags"])
        self.assertEqual(chief3["spawn_points"][0]["pos_x"], 52.82)
        self.assertEqual(m5101["spawn_point_rows"], 156)
        self.assertEqual(m5103["spawn_point_rows"], 157)
        self.assertEqual(self.audit["deadman_common_points_all_variants"], 156)
        dv = {x["world_key"]: x for x in self.audit["deadman_variants"]}
        self.assertEqual(dv["WORLD_LOSTOLDOSBATTLE_01"]["native_spawn_point_rows"], 278)
        self.assertEqual(dv["WORLD_LOSTOLDOSBATTLE_01"]["monster_point_references"], 517)
        self.assertEqual(dv["WORLD_DEADMANGROUND_01"]["native_spawn_point_rows"], 156)
        self.assertEqual(dv["WORLD_DEADMANGROUND_03"]["native_spawn_point_rows"], 157)
        self.assertEqual(m5101["on_land_count"], 156)
        self.assertEqual(m5103["on_land_count"], 157)
        self.assertEqual(m5101["label"]["variant"], "Twilight · A (Timed-Daily)")
        self.assertEqual(m5103["label"]["display_name"], "Land of the Dead, Night")
        self.assertTrue(m5101["legacy_roster"]["only_legacy_ids"] == list(range(260079, 260085)))
        self.assertEqual(len(m5103["legacy_roster"]["only_legacy_ids"]), 20)

    def test_inferno_hound_investigation_and_flags(self):
        inf = self.audit["inferno_hound_investigation"]
        self.assertEqual(inf["monster_id"], 210015)
        self.assertEqual(inf["native_character_record"]["drop_index"], 0)
        self.assertEqual(inf["native_character_record"]["grade_label"], "Elite")
        self.assertEqual(inf["native_spawn_list_row"], 36)
        self.assertEqual(inf["native_spawn_point_index"], 47)
        self.assertTrue(inf["projected_pixel"]["on_land"])
        self.assertEqual(inf["app_monster_record"]["name_en"], "Inferno Hound")
        self.assertEqual(inf["app_monster_record"]["drop_count"], 0)
        hm = [m for m in self.regions["maps"]["WORLD_ALQUELTMOREZAFIELD_01"]["monsters"] if m["monster_id"] == 210015][0]
        self.assertIn("single_point_special", hm["flags"])
        self.assertIn("quest_target", hm["flags"])
        self.assertNotIn("field_check_conflict", hm["flags"])
        self.assertNotIn("native_grade_differs", hm["flags"])
        self.assertEqual(hm["grade"], "Elite")
        self.assertEqual(hm["native_grade"], "Elite")
        q = inf["quest_link"]
        self.assertEqual(q["quest_index"], 30301016340)
        self.assertEqual(q["quest_title_en"], "Way to Purification")
        self.assertEqual(q["quest_type_enum"], "SCOUT")
        self.assertEqual(q["start_type_enum"], "REMOTE")
        self.assertEqual(q["start_map_index"], 5)
        self.assertEqual(q["play_type_enum"], "HUNT")
        self.assertEqual(q["objective_en"], "Defeat Nearby Monsters")
        self.assertEqual(q["hunt_record"]["hunt_target_type_enum"], "MONSTER")
        self.assertEqual(q["hunt_record"]["hunt_target_index"], 210015)
        self.assertEqual(q["hunt_record"]["hunt_count"], 1)
        self.assertEqual(q["hunt_record"]["waypoint_index"], 501)
        self.assertEqual(q["hunt_records_targeting_this_monster"], 1)
        self.assertEqual(q["hunt_table_record_count"], 559)
        self.assertEqual(q["waypoint"]["name_en"], "Al Quelt Moreza Crossroads")
        self.assertEqual(q["waypoint"]["map_index"], 5)
        self.assertEqual(q["waypoint"]["distance_to_spawn_xz"], 4.008)
        self.assertEqual(q["automove"]["map_index"], 5)
        self.assertEqual(q["automove"]["spawn_type_enum"], "NONE")
        self.assertTrue(q["automove"]["matches_spawn_point"])
        self.assertEqual(q["map5_division_17"]["monster_count"], 1)
        self.assertEqual(q["map5_division_17"]["spawn_list_rows"], 1)
        evidence = json.loads((ROOT / "data" / "research" / "map_spawn_regions_2026-12-25" / "hound_quest_evidence.json").read_text(encoding="utf-8"))
        self.assertEqual(evidence["spawn_point"]["spawn_list_indices"], [36])
        self.assertEqual(q["play_type"], evidence["quest_basic"]["play_type"])
        self.assertEqual(q["objective_strkey"], evidence["quest_text"]["objective_strkeys"][0])
        self.assertEqual(q["desc_strkey"], evidence["quest_text"]["desc_strkey"])
        self.assertEqual(q["hud_template_key"], evidence["hud_template_key"])
        self.assertEqual(q["quest_reward"], evidence["quest_reward"])
        self.assertEqual(q["quest_reward"]["source_offset"], 50110898)
        self.assertEqual(q["quest_reward"]["record_size"], 176)
        self.assertEqual(q["quest_reward"]["family_exp"], 1250)
        self.assertEqual(q["quest_reward"]["character_exp"], 10000)
        self.assertEqual(q["quest_reward"]["items"], [[102, 4070], [4021210001, 1]])
        self.assertEqual(q["quest_reward"]["previous_record_quest_index"], 30301016320)
        self.assertEqual(q["quest_reward"]["next_record_quest_index"], 30301016360)
        sp = [x for x in self.audit["single_point_special_monsters"] if x["monster_id"] == 210015][0]
        self.assertEqual(sp["quest_link"], {
            "quest_index": q["quest_index"],
            "quest_title_en": "Way to Purification",
            "waypoint_index": q["hunt_record"]["waypoint_index"],
            "automove_matches_spawn_point": True,
        })
        self.assertIn("quest_target", inf["decision"])
        self.assertIn("Quest target", " ".join(hm["notes"]))
        self.assertIn("waypoint 501", " ".join(hm["notes"]))
        self.assertEqual(hm.get("short_note"), "The open-field check saw no Inferno Hound. Scout quest Way to Purification targets it here, which fits a quest-only target.")
        self.assertLess(len(hm["short_note"]), 200)
        audit_hm = [m for m in self.audit["maps"]["WORLD_ALQUELTMOREZAFIELD_01"]["monsters"] if m["monster_id"] == 210015][0]
        self.assertEqual(audit_hm.get("short_note"), hm["short_note"])
        self.assertEqual(hm["spawn_point_count"], 1)
        self.assertEqual(hm["divisions"], [17])
        self.assertEqual(hm["drop_status"], "no_recorded_drops_native_drop_index_0")
        self.assertEqual(hm["spawn_points"][0]["px"], 214.96)
        self.assertEqual(hm["spawn_points"][0]["py"], 302.53)
        self.assertEqual(hm["spawn_points"][0]["alpha"], 255)

    def test_weekly_zone_art_and_projected_coverage(self):
        for wk, zk in (
            ("WORLD_WEEKLYDUNGEONFRI_01", "zone_jaquindungeon5_01.webp"),
            ("WORLD_WEEKLYDUNGEONSAT_01", "zone_jaquindungeon6_01.webp"),
            ("WORLD_WEEKLYDUNGEONSUN_01", "zone_jaquindungeon6_01.webp"),
        ):
            self.assertEqual(self.zone[wk]["file"], f"/static/images/maps/{zk}")
            self.assertTrue((ROOT / "static" / "images" / "maps" / zk).exists())
            m = self.regions["maps"][wk]
            self.assertTrue(m["zone_art"]["available"])
            self.assertEqual(m["off_land_count"], 0)
            self.assertEqual(m["on_land_count"], m["spawn_point_rows"])
        for wk in ("WORLD_WEEKLYDUNGEONFRI_01", "WORLD_WEEKLYDUNGEONSAT_01", "WORLD_WEEKLYDUNGEONSUN_01"):
            self.assertEqual(self.regions["maps"][wk]["monster_count"], 8)
        self.assertEqual(self.regions["maps"]["WORLD_WEEKLYDUNGEONFRI_01"]["spawn_point_rows"], 101)
        self.assertTrue(all(m["visible_on_land"] for m in self.regions["maps"]["WORLD_WEEKLYDUNGEONFRI_01"]["regions"]))

    def test_new_patch_monster_map_placements_and_map12_cleanup(self):
        k77 = json.loads((ROOT / "data" / "research" / "k77_monster_map_pipeline" / "monster_map_roster_k77.json").read_text(encoding="utf-8"))
        k88 = json.loads((ROOT / "data" / "research" / "k88_field_bosses_pipeline" / "outputs" / "k88_field_bosses.json").read_text(encoding="utf-8"))
        by_wk = {m["world_key_native"]: m for m in k77["maps"]}
        expected = {
            220015: (37, "WORLD_TORSCHEDUNGEON_01", "Hollow Footman Captain", "Dr. Torsche's Mansion, Reception Hall", 82, 174, 14, 165.02, 10.99, -19.96, 444.21, 276.58, 16),
            220016: (39, "WORLD_TORSCHEDUNGEON4_01", "Mighty Victor", "Dr. Torsche's Mansion, Annex", 84, 151, 20, 82.074, 10.16, 221.882, 290.4, 149.52, 18),
        }
        bosses = {b["id"]: b for b in k88["bosses"]}
        for mid, (midx, wk, name, map_name, level, si, div, x, y, z, px, py, drops) in expected.items():
            owners = [(m["map_index"], mon) for m in k77["maps"] for mon in m["monsters"] if mon["monster_id"] == mid]
            self.assertEqual([(m, mon["spawn_points"][0]["spawn_index"]) for m, mon in owners], [(midx, si)])
            self.assertEqual([(m, mon["spawn_points"][0]["division_index"]) for m, mon in owners], [(midx, div)])
            mon = owners[0][1]
            self.assertEqual(mon["spawn_list_row_count"], 1)
            self.assertEqual(mon["spawn_point_count"], 1)
            self.assertEqual(round(mon["spawn_points"][0]["pos_x"], 4), round(x, 4))
            self.assertEqual(round(mon["spawn_points"][0]["pos_z"], 4), round(z, 4))
            region_map = self.regions["maps"][wk]
            self.assertEqual(region_map["map_index"], midx)
            rm = next(item for item in region_map["monsters"] if item["monster_id"] == mid)
            self.assertEqual(rm["name"], name)
            self.assertEqual(rm["level"], level)
            self.assertIn("field_boss", rm["flags"])
            self.assertIn("single_point_special", rm["flags"])
            self.assertEqual(rm["drop_status"], "has_recorded_drops")
            self.assertEqual(rm["drop_count"], drops)
            self.assertEqual(rm["spawn_points"][0]["spawn_index"], si)
            self.assertEqual(rm["spawn_points"][0]["pos_x"], x)
            self.assertEqual(rm["spawn_points"][0]["pos_y"], y)
            self.assertEqual(rm["spawn_points"][0]["pos_z"], z)
            self.assertEqual(rm["spawn_points"][0]["px"], px)
            self.assertEqual(rm["spawn_points"][0]["py"], py)
            self.assertTrue(rm["spawn_points"][0]["on_land"])
            self.assertEqual([r["monster_ids"] for r in region_map["regions"] if r["division_index"] == div], [[mid]])
            boss = bosses[mid]
            self.assertEqual((boss["name"], boss["level"]), (name, level))
            self.assertEqual(len(boss["maps"]), 1)
            self.assertEqual((boss["maps"][0]["world_key"], boss["maps"][0]["native_map_index"], boss["maps"][0]["map_name"]), (wk, midx, map_name))
            self.assertEqual(boss["maps"][0]["divisions"], [div])
            self.assertEqual(boss["maps"][0]["spawn_points"][0]["spawn_index"], si)
            self.assertTrue(boss["maps"][0]["spawn_points"][0]["on_land"])
            # The old map link must not remain anywhere else in native or region data.
            self.assertEqual(sum(1 for m in k77["maps"] for item in m["monsters"] if item["monster_id"] == mid), 1)
            self.assertEqual([(w, item["monster_id"]) for w, m in self.regions["maps"].items() for item in m["monsters"] if item["monster_id"] == mid], [(wk, mid)])

        m12 = by_wk["WORLD_COIMBRAFIELD_01"]
        self.assertEqual(m12["map_index"], 12)
        self.assertEqual([mon["monster_id"] for mon in m12["monsters"]], [10110, 10111, 10112, 10113, 10114, 10302])
        self.assertNotIn(250002, [mon["monster_id"] for mon in m12["monsters"]])
        m12_region = self.regions["maps"]["WORLD_COIMBRAFIELD_01"]
        self.assertEqual([mon["monster_id"] for mon in m12_region["monsters"]], [10110, 10111, 10112, 10113, 10114, 10302])
        self.assertEqual((m12_region["monster_count"], m12_region["spawn_point_rows"]), (6, 51))
        gaps_250002 = [x for x in self.audit["drop_gaps"]["distinct_monsters"] if x["monster_id"] == 250002]
        self.assertEqual([x["maps"] for x in gaps_250002], [["WORLD_REBOLDOEUXFIELD_01"]])
        self.assertEqual([m["map_index"] for m in k77["maps"] if any(mon["monster_id"] == 250002 for mon in m["monsters"])], [2])
        m2 = by_wk["WORLD_REBOLDOEUXFIELD_01"]
        sandbag = next(mon for mon in m2["monsters"] if mon["monster_id"] == 250002)
        self.assertEqual(sandbag["spawn_point_count"], 1)
        self.assertEqual(sandbag["spawn_points"][0]["spawn_index"], 31)
        self.assertEqual(sandbag["spawn_points"][0]["division_index"], 9)

    def test_off_land_and_missing_art_are_honest(self):
        off = {m["world_key"]: m for m in self.audit["off_land_maps"]}
        self.assertEqual(off["WORLD_REBOLDOEUXBATTLE_01"]["off_land_points"], 15)
        self.assertEqual(off["WORLD_REBOLDOEUXBATTLE_01"]["unique_points"], 31)
        self.assertEqual(off["WORLD_ALQUELTMOREZAFIELD_01"]["off_land_points"], 8)
        cw = self.regions["maps"]["WORLD_COLONYWAR_01"]
        self.assertFalse(cw["zone_art"]["available"])
        self.assertFalse(cw["land_check_available"])
        self.assertEqual(cw["off_land_count"], 0)
        self.assertTrue(all(not r["visible_on_land"] for r in cw["regions"]))
        self.assertEqual(cw["monster_count"], 8)
        self.assertEqual(cw["spawn_point_rows"], 11)

    def test_roster_translation_from_legacy_and_unidentified_reports(self):
        s = self.audit["summary"]
        self.assertEqual(s["maps_with_legacy_roster_diff"], 41)
        self.assertEqual(s["missing_drop_associations"], 54)
        self.assertEqual(s["distinct_monsters_without_recorded_drops"], 54)
        self.assertEqual(s["missing_drop_status_counts"]["no_recorded_drops_native_drop_index_0"], 37)
        self.assertEqual(s["missing_drop_status_counts"]["unidentified_no_monster_definition"], 14)
        self.assertEqual(s["missing_drop_status_counts"]["no_recorded_drops_native_record_present"], 3)
        self.assertEqual(s["quest_linked_map_monster_entries"], 1)
        present = {x["monster_id"]: x for x in self.audit["drop_gaps"]["distinct_monsters"] if x["drop_status"] == "no_recorded_drops_native_record_present"}
        self.assertEqual(sorted(present), [280105, 280129, 280132])
        self.assertEqual(present[280105]["native_drop_index"], 6501)
        self.assertEqual(present[280105]["raw_csv_rows"], 120)
        self.assertEqual(present[280105]["raw_csv_monster_piece_rows"], 120)
        self.assertEqual(present[280129]["raw_csv_rows"], 120)
        self.assertEqual(present[280132]["raw_csv_rows"], 118)
        self.assertEqual(present[280132]["raw_csv_monster_piece_rows"], 118)
        self.assertEqual(self.audit["inferno_hound_investigation"]["raw_full_csv_rows_for_weekly_gap_monsters"]["280105"]["rows"], 120)
        self.assertEqual(self.audit["inferno_hound_investigation"]["drop_rows_in_full_csv"], 0)

    @unittest.skipUnless(
        (ROOT / "PatchTable_latest.bin").is_file(), "PatchTable_latest.bin is local-only"
    )
    def test_hound_quest_evidence_matches_patchtable(self):
        import subprocess
        probe = ROOT / "data" / "research" / "map_spawn_regions_2026-12-25" / "probe_hound_quest.py"
        result = subprocess.run([sys.executable, str(probe), "--verify"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("OK: hound_quest_evidence.json matches PatchTable_latest.bin", result.stdout)
        evidence = json.loads((probe.parent / "hound_quest_evidence.json").read_text(encoding="utf-8"))
        self.assertEqual(evidence["quest_reward"]["record_size"], 176)
        self.assertEqual(evidence["quest_reward"]["items"], [[102, 4070], [4021210001, 1]])
        self.assertEqual(evidence["quest_reward"]["family_exp"], 1250)
        self.assertEqual(evidence["quest_reward"]["character_exp"], 10000)

    def test_server_routes_for_native_spawn_data(self):
        try:
            from fastapi.testclient import TestClient
            import server
        except Exception as exc:  # pragma: no cover
            self.skipTest(f"server/TestClient unavailable: {exc}")
        client = TestClient(server.app)
        r = client.get("/data/map_spawn_regions.json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["summary"]["native_matched_maps"], 52)
        r = client.get("/data/map_monster_spawn_audit.json")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["inferno_hound_investigation"]["monster_id"], 210015)


class K68SpawnMarkerDataTests(unittest.TestCase):
    def test_k68_has_real_division_records_for_markers(self):
        data = json.loads((ROOT / "data" / "monster_map_spawn_drop_verified.json").read_text(encoding="utf-8"))
        maps = data["maps"]
        self.assertEqual(len(maps), 40)
        spawns = [s for m in maps.values() for s in m.get("spawns", [])]
        self.assertGreaterEqual(len(spawns), 1500)
        self.assertTrue(any(s.get("division_index") is not None for s in spawns))
        self.assertTrue(all("division_index" in s and "monster_index" in s for s in spawns))


if __name__ == "__main__":
    unittest.main()
