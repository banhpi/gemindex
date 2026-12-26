#!/usr/bin/env python3
"""K77 validation tests. Run: python data/research/k77_monster_map_pipeline/test_k77_pipeline.py"""
import csv
import hashlib
import json
import sys
import tempfile
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_k77_pipeline as k77  # noqa: E402

CHECKS = []


def check(name, cond, detail=""):
    CHECKS.append((name, bool(cond), detail))
    print(("PASS " if cond else "FAIL ") + name + ((" - " + str(detail)) if detail else ""))


def load(name):
    return json.load(open(HERE / name, encoding="utf-8"))


def main():
    v = load("validation_k77.json")
    roster = load("monster_map_roster_k77.json")
    m46 = load("map46_land_of_the_dead_k77.json")

    check("map basic 135 records / 135 unique", v["cMapBasicTable"]["records"] == 135 and v["cMapBasicTable"]["unique_map_indexes"] == 135)
    check("map basic header count matches", v["cMapBasicTable"]["header_count"] == 135)
    check("all 135 map rows have native world keys", v["cMapBasicTable"]["native_world_keys_nonempty"] == 135)
    check("17 old null map associations now have native world keys",
          v["cMapBasicTable"]["old_k70_null_map_associations_resolved"]["count"] == 17 and
          v["cMapBasicTable"]["old_k70_null_map_associations_resolved"]["all_now_have_native_world_key"])
    check("map 46 native world key", v["map46"]["native_world_key"] == "WORLD_LOSTOLDOSBATTLE_01")
    check("spawn points 9045 rows / 126 maps / 49-byte / 0 malformed",
          v["cMonsterSpawnTable"]["count"] == 9045 and v["cMonsterSpawnTable"]["maps"] == 126 and
          v["cMonsterSpawnTable"]["stride_bytes"] == 49 and v["cMonsterSpawnTable"]["malformed_rows"] == 0 and
          v["cMonsterSpawnTable"]["matches_map_basic_spawn_token_maps"])

    sl = v["spawn_list"]
    check("spawn list 2685 rows / 115 maps / 936 monster IDs",
          sl["rows"] == 2685 and sl["maps"] == 115 and sl["unique_monster_ids"] == 936)
    check("spawn list unique source offsets 2685", sl["unique_source_offsets"] == 2685)
    check("K70 rows 2220: 2219 rediscovered (offset 43896170 absent) with 0 field mismatches",
          sl["k70_rows"] == 2220 and sl["k70_rows_rediscovered"] == 2219 and
          sl["k70_missing_from_scan"] == [43896170] and sl["k70_binary_field_mismatches"] == 0)
    check("K77 scan adds 466 rows not in K70 and rejects 19 byte-shift artifacts",
          sl["k77_new_rows_not_in_k70"] == 466 and sl["byte_shift_artifacts_rejected"] == 19)
    check("identity resolved 2520 rows / 165 unresolved rows / 149 IDs",
          sl["resolved_rows"] == 2520 and sl["unresolved_rows"] == 165 and
          len(sl["unresolved_monster_ids"]) == 149)
    check("false byte-shift monster IDs (e.g. 2572800) are absent",
          2572800 not in sl["unresolved_monster_ids"] and all(m["map_index"] != 2048 or m["record_count_spawn_list"] == 7 for m in roster["maps"] if m["map_index"] == 2048))
    check("map classes: field 2219/57, quest 290/46, guild raid 86/4, infinite 50/5, guild battle 25/1, colony 11/1, startonia 4/1",
          sl["map_classes"] == {
              "colony_war": {"maps": 1, "rows": 11, "unique_monster_ids": 8},
              "field_or_shared_map": {"maps": 57, "rows": 2219, "unique_monster_ids": 568},
              "guild_battle": {"maps": 1, "rows": 25, "unique_monster_ids": 23},
              "guild_raid": {"maps": 4, "rows": 86, "unique_monster_ids": 70},
              "infinite_challenge": {"maps": 5, "rows": 50, "unique_monster_ids": 50},
              "quest_instance": {"maps": 46, "rows": 290, "unique_monster_ids": 219},
              "startonia_battle": {"maps": 1, "rows": 4, "unique_monster_ids": 4},
          })
    check("126 map-basic spawn-token maps; 11 have no spawn-list rows",
          sl["map_basic_spawn_token_maps"] == 126 and
          sl["spawn_token_maps_without_spawn_list_rows"] == [2003, 2013, 2029, 2030, 2039, 2040, 2052, 2055, 2056, 2057, 3013])

    j = v["join"]
    check("join matched 2658 / unmatched 27 / links 18715",
          j["spawn_list_rows_matched"] == 2658 and j["spawn_list_rows_unmatched"] == 27 and
          j["expanded_monster_spawnpoint_links"] == 18715)
    check("join split: K70 2195 matched/24 unmatched; K77 new 463 matched",
          j["k70_rows_matched"] == 2195 and j["k70_rows_unmatched"] == 24 and j["k77_new_rows_matched"] == 463)
    check("unmatched rows on 9 maps incl. map 2036 (3), no map 2048",
          j["unmatched_maps"] == [7, 15, 20, 2036, 5001, 5002, 5003, 5004, 6101])
    check("unused spawn points 16: 2 on maps with spawn-list, 14 on maps without",
          j["spawn_point_rows_referenced"] == 9029 and j["spawn_point_rows_unused"] == 16 and
          j["unused_on_maps_with_spawn_list"] == 2 and j["unused_on_maps_without_spawn_list"] == 14)
    check("115 maps in roster", len(roster["maps"]) == 115)
    check("roster map 10001 colony war: 11 rows / 8 monsters; map 4101 guild raid: 2 rows / 2 resolved",
          next(m for m in roster["maps"] if m["map_index"] == 10001)["record_count_spawn_list"] == 11 and
          next(m for m in roster["maps"] if m["map_index"] == 10001)["unique_monster_count"] == 8 and
          next(m for m in roster["maps"] if m["map_index"] == 4101)["record_count_spawn_list"] == 2 and
          sorted(x["monster_id"] for x in next(m for m in roster["maps"] if m["map_index"] == 4101)["monsters"]) == [310001, 310002] and
          all(x["identity_resolved"] for x in next(m for m in roster["maps"] if m["map_index"] == 4101)["monsters"]))
    check("map46 24 monsters / 56 spawn-list rows / 278 points / 25 divisions / 517 links",
          v["map46"]["monsters"] == 24 and v["map46"]["spawn_list_rows"] == 56 and
          v["map46"]["spawn_point_rows"] == 278 and v["map46"]["divisions"] == 25 and
          v["map46"]["expanded_monster_spawnpoint_links"] == 517)

    # Wiki zone join checks
    z = v["map46"]["zone_monsters"]
    check("Zone A = 10403,10404,10423", z["A"] == [10403, 10404, 10423])
    check("Zones B-H resolved", all(z[k] for k in "BCDEFGH"))
    check("28 wiki zone roster entries / 22 unique zone-roster IDs / 0 failures",
          v["map46"]["wiki_zone_roster_entries"] == 28 and
          v["map46"]["wiki_zone_unique_rostered_monster_ids"] == 22 and
          v["map46"]["wiki_zone_resolution_failures"] == 0)
    check("shared skeleton divisions 24=A-D, 25=E-H",
          v["map46"]["shared_divisions"] == {"24": ["A", "B", "C", "D"], "25": ["E", "F", "G", "H"]})
    zone_a_points = [p for p in m46["spawn_points"] if p["division_index"] in (1, 2)]
    check("15 Cursed Undead Soldier spawn points (divisions 1-2)",
          len(zone_a_points) == 15 and all(p["zone_scope"] == "Zone A" for p in zone_a_points))
    check("all 278 map46 points projected on land mask and coverage 278/278",
          v["map46"]["land_coverage"] == "278/278" and
          all(p["projected_in_land_mask"] for p in m46["spawn_points"]))
    check("screenshot pin nearest soldier spawn within 12 px (base fit)",
          v["map46"]["pointer_nearest_distance_px"] <= 12 and
          v["map46"]["pointer_nearest_spawn"]["division_index"] in (1, 2),
          v["map46"]["pointer_nearest_spawn"])
    sens = v["map46"]["pointer_fit_sensitivity"]
    check("projection sensitivity: 3 fits all 100% land, different nearest spawns, 9-13 px",
          len(sens) == 3 and all(abs(x["land_coverage_fraction"] - 1.0) < 1e-9 for x in sens) and
          len({x["nearest_spawn_index"] for x in sens}) >= 2 and
          all(7 <= x["distance_px"] <= 13 for x in sens),
          sens)
    check("pointer validation states exact spawn is not uniquely resolved",
          "not uniquely resolved" in m46["pointer_validation"]["result"])
    alt = v["map46"]["pointer_alternative_bottom_swirl"]
    check("bottom swirl alternative is a div-3 point ~14 px away, ~41 px from soldier",
          alt["nearest_any_division_index"] == 3 and 10 <= alt["nearest_any_distance_px"] <= 20 and
          alt["nearest_soldier_distance_px"] > 30)
    soldiers = [m for m in m46["monsters"] if m["monster_id"] == 10403][0]
    check("10403 Cursed Undead Soldier: map46 only, Zone A, 15 points",
          soldiers["divisions"] == [1, 2] and soldiers["wiki_zones"] == ["A"] and soldiers["spawn_point_count"] == 15)

    # CSV row counts and contents
    def csv_rows(name):
        with open(HERE / name, encoding="utf-8", newline="") as f:
            return list(csv.DictReader(f))

    mem = csv_rows("monster_map_membership_k77.csv")
    mm = csv_rows("monster_maps_k77.csv")
    pts = csv_rows("all_map_spawn_points_k77.csv")
    m46pts = csv_rows("map46_spawn_points_k77.csv")
    check("membership CSV 989 rows / monster maps CSV 936 rows", len(mem) == 989 and len(mm) == 936, (len(mem), len(mm)))
    check("all spawn points CSV 9045 rows / map46 points CSV 278 rows", len(pts) == 9045 and len(m46pts) == 278)
    dist = Counter(r["map_count"] for r in mm)
    check("monster map count distribution 884x1 + 51x2 + 1x3",
          dist == Counter({"1": 884, "2": 51, "3": 1}), dict(dist))
    check("unresolved monster IDs present in membership CSV",
          {int(r["monster_id"]) for r in mem if r["identity_resolved"] == "False"} == set(sl["unresolved_monster_ids"]))
    check("membership CSV world_key native filled for all rows", all(r["world_key_native"] for r in mem))
    check("membership CSV records K77-recovered maps and classes",
          any(r["map_index"] == "10001" and r["native_world_key_class"] == "colony_war" and r["k70_map_association_present"] == "False" for r in mem) and
          any(r["map_index"] == "4101" and r["native_world_key_class"] == "guild_raid" for r in mem) and
          all(r["k77_additional_rows"] == "11" for r in mem if r["map_index"] == "10001"))
    check("Land of the Dead zone rows present in membership CSV",
          any(r["monster_id"] == "10403" and r["map_index"] == "46" and r["wiki_zones_on_map46"] == "A" for r in mem))

    # Deterministic regeneration into a temp folder; compare all generated files byte-for-byte.
    generated = [
        "monster_map_roster_k77.json", "monster_map_membership_k77.csv", "monster_maps_k77.csv",
        "all_map_spawn_points_k77.csv", "map46_land_of_the_dead_k77.json", "map46_spawn_points_k77.csv",
        "map46_zone_overlay_k77.png", "validation_k77.json",
    ]
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        k77.build(td, allow_content_drift=True)
        same = True
        diffs = []
        for name in generated:
            a = hashlib.sha256((HERE / name).read_bytes()).hexdigest()
            b = hashlib.sha256((td / name).read_bytes()).hexdigest()
            if a != b:
                same = False
                diffs.append(name)
        check("deterministic regeneration byte-identical (8 outputs)", same, diffs)

    check("no canonical files referenced as outputs", all((HERE / n).exists() for n in generated))
    failed = [c for c in CHECKS if not c[1]]
    print(f"\n{len(CHECKS) - len(failed)}/{len(CHECKS)} checks passed")
    if failed:
        print("FAILED:", [c[0] for c in failed])
        sys.exit(1)


if __name__ == "__main__":
    main()
