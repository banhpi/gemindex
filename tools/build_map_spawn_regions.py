#!/usr/bin/env python3
"""Build native map spawn regions and per-monster map audit data.

Inputs (read-only):
  data/research/k77_monster_map_pipeline/monster_map_roster_k77.json
  data/research/native_drop_pipeline/native_drop_records.json
  data/gem_loot_finder.json, data/monster_map_complete.json, gem_entities.json
  static/images/maps/zone_maps.json + zone_*.webp
  data/research/map_spawn_regions_2026-12-25/bundle_zone_variants/*.png

Outputs:
  static/images/maps/zone_jaquindungeon5_01.webp   (new weekly zone art)
  static/images/maps/zone_jaquindungeon6_01.webp   (new weekly zone art)
  static/images/maps/zone_maps.json                (alias + weekly entries)
  data/map_spawn_regions.json                      (frontend native regions/roster)
  data/map_monster_spawn_audit.json                (full per-map/monster audit)

Projection is the native client minimap formula traced from
GameAssembly.dll (UpdateMinimapData @0x1767610 / ChangeWorldPosToMinimapPos
@0x176c030):
  sx = (512 - MAP_TOP_LEFT_X - MAP_BOTTOM_RIGHT_X) / FULL_SIZE_W
  sy = (512 - MAP_TOP_LEFT_Y - MAP_BOTTOM_RIGHT_Y) / FULL_SIZE_H
  px = (POS_X + OFFSET_SIZE_X) * sx + MAP_TOP_LEFT_X
  py = (512 - MAP_TOP_LEFT_Y) - (POS_Z + OFFSET_SIZE_Z) * sy
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
K77 = ROOT / "data" / "research" / "k77_monster_map_pipeline"
NATIVE_DROP = ROOT / "data" / "research" / "native_drop_pipeline" / "native_drop_records.json"
HOUND_QUEST = ROOT / "data" / "research" / "map_spawn_regions_2026-12-25" / "hound_quest_evidence.json"
MAPS_DIR = ROOT / "static" / "images" / "maps"
VARIANTS_DIR = ROOT / "data" / "research" / "map_spawn_regions_2026-12-25" / "bundle_zone_variants"
OUT_REGIONS = ROOT / "data" / "map_spawn_regions.json"
OUT_AUDIT = ROOT / "data" / "map_monster_spawn_audit.json"
FULL_DROP_CSV = ROOT / "GEM_monster_drops_full.csv"
ZONE_MANIFEST = MAPS_DIR / "zone_maps.json"

IMAGE_SIZE = 512
LAND_ALPHA_MIN = 128
REGION_PAD_PX = 10.0
SINGLE_REGION_RADIUS_PX = 13.0
WEEKLY_BUNDLE = "7dca35447b5327e40d8ee5a9ff44d598/33dace953af9cdb15895cef9c4243d04"
JAQUIN5_SRC = VARIANTS_DIR / "IMG_MAP_Zone_JaquinDungeon5_01__e180867893e9__7dca35447b5327e40d8ee5a9ff44d598_33dace953af9cdb15895cef9c4243d04.png"
JAQUIN6_SRC = VARIANTS_DIR / "IMG_MAP_Zone_JaquinDungeon6_01__9b95f27fd9f6__7dca35447b5327e40d8ee5a9ff44d598_33dace953af9cdb15895cef9c4243d04.png"

LABELS = {
    46: {"display_name": "Land of the Dead", "variant": "Standard"},
    5101: {"display_name": "Land of the Dead, Twilight", "variant": "Twilight · A (Timed-Daily)"},
    5102: {"display_name": "Land of the Dead, Twilight", "variant": "Twilight · B (Timed-Daily)"},
    5103: {"display_name": "Land of the Dead, Night", "variant": "Night · A"},
    5104: {"display_name": "Land of the Dead, Night", "variant": "Night · B"},
}

# Extra zone-art aliases: native maps whose MAP_ZONE image asset already exists
# under another app world_key, plus the two missing Jaquin weekly tiles found in
# the local game bundles (see data/research/map_spawn_regions_2026-12-25).
ZONE_ALIASES = {
    "WORLD_DEADMANGROUND_01": "WORLD_LOSTOLDOSBATTLE_01",
    "WORLD_DEADMANGROUND_02": "WORLD_LOSTOLDOSBATTLE_01",
    "WORLD_DEADMANGROUND_03": "WORLD_LOSTOLDOSBATTLE_01",
    "WORLD_DEADMANGROUND_04": "WORLD_LOSTOLDOSBATTLE_01",
    "WORLD_WEEKLYDUNGEONMON_01": "WORLD_ALQUELTMOREZADUNGEON_01",
    "WORLD_WEEKLYDUNGEONTUE_01": "WORLD_TETRADUNGEON2_01",
    "WORLD_WEEKLYDUNGEONWED_01": "WORLD_PORTOBELLODUNGEON3_01",
    "WORLD_WEEKLYDUNGEONTHU_01": "WORLD_TORSCHEDUNGEON4_01",
}


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
        f.write("\n")


def load_hound_quest() -> dict:
    """Load and validate the Inferno Hound quest evidence before using it."""
    hq = json.loads(HOUND_QUEST.read_text(encoding="utf-8"))
    basic = hq["quest_basic"]
    text = hq["quest_text"]
    rec = hq["hunt_table"]["record"]
    wp = hq["waypoint"]
    auto = hq["automove"]
    geo = hq["geometry"]
    div = hq["map5_division_17"]
    loc = hq["localization"]
    spawn = hq["spawn_point"]
    reward = hq["quest_reward"]
    checks = [
        (hq.get("schema") == "gem_index.inferno_hound_quest_evidence.v1", "schema"),
        (hq.get("monster_id") == 210015 and hq.get("map_index") == 5, "monster and map"),
        (hq.get("world_key") == "WORLD_ALQUELTMOREZAFIELD_01", "world_key"),
        (spawn.get("spawn_list_indices") == [36], "spawn list row"),
        (spawn.get("spawn_index") == 47 and spawn.get("division_index") == 17, "spawn point and division"),
        (basic.get("quest_index") == 30301016340 and basic.get("play_type") == 2, "quest and play type"),
        (basic.get("start_type") == 2 and basic.get("start_map_index") == 5, "quest start"),
        (rec.get("hunt_target_type") == 2 and rec.get("hunt_target_index") == hq["monster_id"], "hunt target"),
        (rec.get("hunt_count") == 1 and hq["hunt_table"].get("records_targeting_210015") == 1, "hunt count and records"),
        (rec.get("waypoint_index") == wp.get("waypoint_index") == 501 and wp.get("map_index") == 5, "waypoint"),
        (wp.get("name_strkey") == "WAYPOINT_MAP_5_01" and wp.get("name_strkey") in loc, "waypoint name"),
        (auto.get("automove_index") == basic.get("quest_index") and auto.get("map_index") == 5, "automove"),
        (geo.get("automove_matches_spawn_point") is True, "automove spawn match"),
        (div.get("monster_count") == 1 and div.get("spawn_list_rows") == 1, "division 17 contents"),
        (hq.get("hud_template_key") in loc, "hud template"),
        (
            basic.get("quest_title_key") in loc
            and text["objective_strkeys"][0] in loc
            and text.get("desc_strkey") in loc,
            "localization keys",
        ),
        (reward.get("quest_index") == basic.get("quest_index") and reward.get("record_size") == 176, "quest reward"),
    ]
    failed = [name for ok, name in checks if not ok]
    if failed:
        raise RuntimeError(f"hound quest evidence validation failed: {', '.join(failed)}")
    return hq


def hound_quest_summary(hq: dict) -> dict:
    basic = hq["quest_basic"]
    return {
        "quest_index": basic["quest_index"],
        "quest_title_en": hq["localization"][basic["quest_title_key"]],
        "waypoint_index": hq["hunt_table"]["record"]["waypoint_index"],
        "automove_matches_spawn_point": hq["geometry"]["automove_matches_spawn_point"],
    }


# ---------------------------------------------------------------------------
# Zone art + manifest aliases
# ---------------------------------------------------------------------------
def ensure_zone_art(skip_writes: bool = False) -> dict:
    manifest = json.loads(ZONE_MANIFEST.read_text(encoding="utf-8"))
    added = []
    for src, dst, zkey, wk, name_en in (
        (JAQUIN5_SRC, MAPS_DIR / "zone_jaquindungeon5_01.webp", "JAQUINDUNGEON5_01", "WORLD_WEEKLYDUNGEONFRI_01", "Gentle Hall of Hearts"),
        (JAQUIN6_SRC, MAPS_DIR / "zone_jaquindungeon6_01.webp", "JAQUINDUNGEON6_01", "WORLD_WEEKLYDUNGEONSAT_01", "Thick Hall of Earth"),
    ):
        img = Image.open(src).convert("RGBA")
        if img.size != (IMAGE_SIZE, IMAGE_SIZE):
            raise RuntimeError(f"unexpected weekly tile size {img.size} for {src.name}")
        if not skip_writes:
            img.save(dst, "WEBP", lossless=True, method=6)
        amin, amax = img.getchannel("A").getextrema()
        entry = {
            "file": f"/static/images/maps/{dst.name}",
            "zone_key": zkey,
            "name_en": name_en,
            "area_en": "Dungeon",
            "bundle": WEEKLY_BUNDLE,
            "alpha": [amin, amax],
            "source": str(src.relative_to(ROOT)).replace("\\", "/"),
            "source_sha256": sha256_file(src),
        }
        manifest[wk] = entry
        if wk == "WORLD_WEEKLYDUNGEONSAT_01":
            manifest["WORLD_WEEKLYDUNGEONSUN_01"] = {
                **entry,
                "name_en": "Rugged Hall of Solitude",
                "note": "Reuses MAP_ZONE_JAQUINDUNGEON6_01; native zone art key confirmed from cMapBasicTable map 6701.",
            }
        added.append(dst.name)
    for wk, target in ZONE_ALIASES.items():
        if wk not in manifest:
            base = manifest[target]
            manifest[wk] = {
                **base,
                "alias_of": target,
                "note": f"Native MAP_ZONE image asset matches {target}.",
            }
    # Deadman aliases are Twilight/Night labels for readability in the manifest.
    for wk, label in (
        ("WORLD_DEADMANGROUND_01", "Land of the Dead, Twilight"),
        ("WORLD_DEADMANGROUND_02", "Land of the Dead, Twilight"),
        ("WORLD_DEADMANGROUND_03", "Land of the Dead, Night"),
        ("WORLD_DEADMANGROUND_04", "Land of the Dead, Night"),
    ):
        manifest[wk]["name_en"] = label
        manifest[wk]["area_en"] = "Dungeon"
    if not skip_writes:
        ZONE_MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return manifest


# ---------------------------------------------------------------------------
# Geometry helpers
# ---------------------------------------------------------------------------
def convex_hull(points):
    pts = sorted(set((round(float(x), 3), round(float(y), 3)) for x, y in points))
    if len(pts) <= 1:
        return pts

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower = []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    upper = []
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def expanded_region_polygon(points):
    hull = convex_hull(points)
    if not hull:
        return []
    if len(hull) == 1:
        cx, cy = hull[0]
        r = SINGLE_REGION_RADIUS_PX
        return [
            (cx + r * math.cos(2 * math.pi * i / 16), cy + r * math.sin(2 * math.pi * i / 16))
            for i in range(16)
        ]
    samples = []
    for x, y in hull:
        for i in range(12):
            a = 2 * math.pi * i / 12
            samples.append((x + REGION_PAD_PX * math.cos(a), y + REGION_PAD_PX * math.sin(a)))
    out = convex_hull(samples)
    return out if len(out) >= 3 else []


def polygon_path(poly):
    if not poly:
        return ""
    parts = [f"M {poly[0][0]:.1f} {poly[0][1]:.1f}"]
    parts += [f"L {x:.1f} {y:.1f}" for x, y in poly[1:]]
    return " ".join(parts) + " Z"


def land_pixels_in_polygon(poly, land_mask):
    if not poly:
        return 0
    m = Image.new("L", (IMAGE_SIZE, IMAGE_SIZE), 0)
    ImageDraw.Draw(m).polygon([(float(x), float(y)) for x, y in poly], fill=255)
    pm = np.array(m) > 0
    return int((pm & land_mask).sum())


# ---------------------------------------------------------------------------
# Build
# ---------------------------------------------------------------------------
def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--roster", type=Path, default=K77 / "monster_map_roster_k77.json")
    ap.add_argument("--out-regions", type=Path, default=OUT_REGIONS)
    ap.add_argument("--out-audit", type=Path, default=OUT_AUDIT)
    ap.add_argument(
        "--skip-zone-writes", action="store_true",
        help="Do not rewrite shared zone art/manifest (updater staging use).",
    )
    args = ap.parse_args()
    manifest = ensure_zone_art(skip_writes=args.skip_zone_writes)
    roster = json.loads(args.roster.read_text(encoding="utf-8"))
    hound_quest = load_hound_quest()
    hound_quest_link_summary = hound_quest_summary(hound_quest)
    hound_id = hound_quest["monster_id"]
    hq_basic = hound_quest["quest_basic"]
    hq_text = hound_quest["quest_text"]
    hq_loc = hound_quest["localization"]
    hq_hunt_table = hound_quest["hunt_table"]
    hq_hunt = hq_hunt_table["record"]
    hq_wp = hound_quest["waypoint"]
    hq_auto = hound_quest["automove"]
    hq_geo = hound_quest["geometry"]
    hq_div = hound_quest["map5_division_17"]
    hq_reward = hound_quest["quest_reward"]
    gem = json.loads((ROOT / "data" / "gem_loot_finder.json").read_text(encoding="utf-8"))
    mm = json.loads((ROOT / "data" / "monster_map_complete.json").read_text(encoding="utf-8"))
    land_wiki = None
    try:
        land_wiki = json.loads((ROOT / "data" / "research" / "wiki_cache" / "land-of-the-dead.json").read_text(encoding="utf-8"))
    except Exception:
        pass

    app_maps = {m["world_key"]: m for m in gem["maps"]}
    gem_monsters = {}
    for m in gem["monsters"]:
        gem_monsters[int(m["id"])] = m
    mm_maps_by_wk = {m.get("world_key"): m for m in mm.get("maps", {}).values() if m.get("world_key")}
    k77_by_wk = {m["world_key_native"]: m for m in roster["maps"]}

    # Raw rows present in the full drop CSV, including rows later removed by
    # build_loot_finder_data.filter_nonmatching_codex_drops (Monster Piece rows
    # whose piece name does not match the monster name). Used only to make the
    # drop-gap evidence precise; no rows are promoted to drops here.
    raw_csv_info = {}
    if FULL_DROP_CSV.exists():
        try:
            with FULL_DROP_CSV.open(encoding="cp1252", newline="") as f:
                for row in csv.DictReader(f):
                    raw_id = str(row.get("Monster ID") or "").strip()
                    if not raw_id.startswith("m"):
                        continue
                    try:
                        mid = int(raw_id[1:])
                    except ValueError:
                        continue
                    rec = raw_csv_info.setdefault(mid, {"rows": 0, "monster_piece_rows": 0})
                    rec["rows"] += 1
                    if str(row.get("Item category") or "").strip() == "Monster Piece":
                        rec["monster_piece_rows"] += 1
        except Exception as exc:
            print(f"[warn] raw CSV evidence scan skipped: {exc!r}")

    # Native monster basic records (for native grade and Drop_Index audit).
    native_mon = {}
    if NATIVE_DROP.exists():
        nd = json.loads(NATIVE_DROP.read_text(encoding="utf-8"))
        for rec in nd.get("monster_records", []):
            mid = rec.get("native_monster_index_mid")
            if mid is None:
                continue
            native_mon[int(mid)] = {
                "level": rec.get("level"),
                "code": rec.get("code"),
                "name_key": rec.get("name_key"),
                "grade": rec.get("grade"),
                "grade_enum": rec.get("grade_enum"),
                "grade_label": rec.get("grade_label"),
                "drop_index": rec.get("drop_index"),
                "custom_group_drop": rec.get("custom_group_drop"),
                "custom_group_in_drop_table": rec.get("custom_group_in_drop_table"),
                "is_monster_grade_drop": rec.get("is_monster_grade_drop"),
                "offset": rec.get("offset"),
            }

    regions_out = {}
    audit_maps = {}
    unmatched_app_maps = []
    total_refs = total_unique_points = total_on_land = total_off_land = 0
    points_without_zone_art = 0
    roster_diff_count = 0
    missing_drop_assoc = []
    single_point_monsters = {}
    field_bosses = []
    off_land_maps = []
    maps_without_art = []
    grade_mismatches = []

    for wk in sorted(set(app_maps) & set(k77_by_wk)):
        k = k77_by_wk[wk]
        midx = k["map_index"]
        bounds = k["native_bounds"]
        sx = (IMAGE_SIZE - bounds["MAP_TOP_LEFT_X"] - bounds["MAP_BOTTOM_RIGHT_X"]) / bounds["FULL_SIZE_W"]
        sy = (IMAGE_SIZE - bounds["MAP_TOP_LEFT_Y"] - bounds["MAP_BOTTOM_RIGHT_Y"]) / bounds["FULL_SIZE_H"]
        bx = bounds["MAP_TOP_LEFT_X"] + sx * bounds["OFFSET_SIZE_X"]
        by = (IMAGE_SIZE - bounds["MAP_TOP_LEFT_Y"]) - sy * bounds["OFFSET_SIZE_Z"]

        zone_key = (k.get("map_zone_image_assetkey_native") or "").replace("MAP_ZONE_", "", 1)
        expected_file = f"zone_{zone_key.lower()}.webp"
        art_entry = manifest.get(wk)
        art_path = None
        if art_entry and Path(art_entry["file"]).name == expected_file:
            cand = MAPS_DIR / expected_file
            if cand.exists() and expected_file != "zone_colonywar_01.webp":
                art_path = cand
        if art_path is None and wk != "WORLD_COLONYWAR_01":
            # Allow matched asset alias even when the manifest key came from an earlier pass.
            cand = MAPS_DIR / expected_file
            if cand.exists():
                art_path = cand
        art_available = art_path is not None
        if not art_available:
            maps_without_art.append(wk)
        alpha = None
        land_mask = None
        if art_available:
            img = Image.open(art_path).convert("RGBA")
            if img.size != (IMAGE_SIZE, IMAGE_SIZE):
                raise RuntimeError(f"zone image {art_path.name} is {img.size}, expected 512x512")
            alpha = np.array(img)[:, :, 3]
            land_mask = alpha > LAND_ALPHA_MIN

        # Native roster, projection, per-point land flags.
        monsters_out = []
        div_points = defaultdict(dict)  # division -> spawn_index -> projected point
        monster_ids_by_div = defaultdict(set)
        monster_names_by_div = defaultdict(list)
        for mon in k["monsters"]:
            mid = int(mon["monster_id"])
            db = gem_monsters.get(mid)
            nrec = native_mon.get(mid)
            points = []
            for p in mon["spawn_points"]:
                px = sx * float(p["pos_x"]) + bx
                py = -sy * float(p["pos_z"]) + by
                ix, iy = int(round(px)), int(round(py))
                inside = 0 <= ix < IMAGE_SIZE and 0 <= iy < IMAGE_SIZE
                al = int(alpha[iy, ix]) if art_available and inside else 0
                on_land = bool(art_available and inside and al > LAND_ALPHA_MIN)
                points.append({
                    "spawn_index": int(p["spawn_index"]),
                    "division_index": int(p["division_index"]),
                    "spawn_group_index": int(p.get("spawn_group_index") or 0),
                    "pos_x": round(float(p["pos_x"]), 3),
                    "pos_y": round(float(p["pos_y"]), 3),
                    "pos_z": round(float(p["pos_z"]), 3),
                    "px": round(px, 2),
                    "py": round(py, 2),
                    "alpha": al,
                    "on_land": on_land,
                })
                div_points[int(p["division_index"])][int(p["spawn_index"])] = {
                    "px": px, "py": py, "on_land": on_land, "spawn_index": int(p["spawn_index"]),
                }
            for d in sorted({int(x["division_index"]) for x in mon["spawn_list_rows"]} | {p["division_index"] for p in points}):
                monster_ids_by_div[d].add(mid)
                monster_names_by_div[d].append(str(mon.get("monster_name") or (db or {}).get("name") or (db or {}).get("name_en") or f"Monster {mid}"))
            raw_csv = raw_csv_info.get(mid, {"rows": 0, "monster_piece_rows": 0})
            drop_count = len(db.get("drops") or []) if db else 0
            zero_loot = bool(db.get("zero_loot")) if db else True
            if db is None:
                drop_status = "unidentified_no_monster_definition"
            elif zero_loot or drop_count == 0:
                if nrec is not None and nrec.get("drop_index") == 0 and nrec.get("custom_group_drop") == 0:
                    drop_status = "no_recorded_drops_native_drop_index_0"
                elif nrec is not None:
                    drop_status = "no_recorded_drops_native_record_present"
                else:
                    drop_status = "no_recorded_drops_no_native_monster_record"
            else:
                drop_status = "has_recorded_drops"
            on_count = sum(1 for p in points if p["on_land"]) if art_available else 0
            off_count = (len(points) - on_count) if art_available else 0
            single_point = len(points) == 1
            flags = []
            if not art_available:
                flags.append("land_check_unavailable")
            if single_point:
                flags.append("single_point_special")
            if mid in (220022, 220024, 220015, 220016):
                flags.append("field_boss")
            if mid == hound_id:
                flags.append("quest_target")
            grade_mismatch = bool(nrec and db and str(nrec.get("grade_label") or "").lower() != str(db.get("grade") or "").lower())
            if grade_mismatch:
                flags.append("native_grade_differs")
                grade_mismatches.append({
                    "world_key": wk, "map_index": midx, "monster_id": mid,
                    "name": mon.get("monster_name"), "app_grade": db.get("grade"),
                    "native_grade": nrec.get("grade_label"), "native_grade_enum": nrec.get("grade_enum"),
                    "native_drop_index": nrec.get("drop_index"),
                })
            notes = []
            short_note = ""
            if mid == hound_id:
                pt = points[0]
                hq_spawn = hound_quest["spawn_point"]
                if (
                    len(hq_spawn["spawn_list_indices"]) != 1
                    or pt["spawn_index"] != hq_spawn["spawn_index"]
                    or pt["division_index"] != hq_spawn["division_index"]
                    or abs(pt["pos_x"] - hq_spawn["pos_x"]) > 0.01
                    or abs(pt["pos_z"] - hq_spawn["pos_z"]) > 0.01
                ):
                    raise RuntimeError("Inferno Hound K77 spawn point does not match the quest evidence")
                auto_xyz = hq_auto["points"][0]
                hunt_records = hq_hunt_table["records_targeting_210015"]
                record_phrase = "one" if hunt_records == 1 else str(hunt_records)
                kill_phrase = "once" if hq_hunt["hunt_count"] == 1 else f"{hq_hunt['hunt_count']} times"
                short_note = (
                    f"The open-field check saw no {mon.get('monster_name') or (db or {}).get('name') or 'monster'}. "
                    f"Scout quest {hq_loc[hq_basic['quest_title_key']]} targets it here, which fits a quest-only target."
                )
                grade_label = nrec.get("grade_label") if nrec else None
                drop_index = nrec.get("drop_index") if nrec else None
                csv_phrase = (
                    "no drop rows exist for this monster ID in the full CSV."
                    if raw_csv["rows"] == 0
                    else f"{raw_csv['rows']} raw CSV rows exist for this monster ID but none are usable direct drops."
                )
                notes.append(
                    f"Inferno Hound: native cMonsterSpawnListTable row {hq_spawn['spawn_list_indices'][0]} "
                    f"(division {hq_spawn['division_index']}) maps to spawn point {hq_spawn['spawn_index']} "
                    f"at ({pt['pos_x']:.2f}, {pt['pos_z']:.2f}); it projects onto visible map art at pixel "
                    f"({pt['px']:.0f}, {pt['py']:.0f}), alpha {pt['alpha']}. Native cMonsterBasicTable record has "
                    f"grade {grade_label} and Drop_Index {drop_index} (no direct drop table link); {csv_phrase} "
                    f"Quest target: Scout quest {hq_loc[hq_basic['quest_title_key']]} (quest {hq_basic['quest_index']}, "
                    f"{hq_basic['quest_type_enum']}, {hq_basic['start_type_enum']} start) has {record_phrase} "
                    f"cQuestPlayHuntTable record targeting monster {hq_hunt['hunt_target_index']}: "
                    f"defeat it {kill_phrase} at waypoint {hq_hunt['waypoint_index']} "
                    f"({hq_loc[hq_wp['name_strkey']]}, {hq_geo['waypoint_to_spawn_distance_xz']} map units away); "
                    f"cQuestAutomoveTable record {hq_auto['automove_index']} gives map {hq_auto['map_index']} at "
                    f"({auto_xyz[0]:.2f}, {auto_xyz[2]:.2f}), the same X/Z as this spawn point. "
                    f"Division {hq_spawn['division_index']} contains only this spawn. "
                    "The normal field check saw no hound, which fits a quest-only target; local client data has no server spawn-condition flag, "
                    "so the row is flagged quest_target, not deleted."
                )
            if drop_status.startswith("no_recorded_drops") or drop_status == "unidentified_no_monster_definition":
                if mid != hound_id:
                    native_bits = []
                    if nrec:
                        native_bits.append(f"native grade {nrec.get('grade_label')}, Drop_Index {nrec.get('drop_index')}, custom group {nrec.get('custom_group_drop')}")
                    else:
                        native_bits.append("no native cMonsterBasicTable record found")
                    if db is None:
                        notes.append("Spawn-list monster index has no entry in gem_loot_finder/gem_entities; identity unresolved. " + "; ".join(native_bits) + ".")
                    else:
                        if raw_csv["rows"] > 0:
                            csv_bit = (
                                f"No usable direct drop rows remain after codex-piece filtering: GEM_monster_drops_full.csv has "
                                f"{raw_csv['rows']} raw rows under m{mid} ({raw_csv['monster_piece_rows']} Monster Piece rows), "
                                "removed by filter_nonmatching_codex_drops because the Monster Piece names do not match this monster. "
                            )
                        else:
                            csv_bit = "No drop rows exist for this monster ID in GEM_monster_drops_full.csv. "
                        notes.append(csv_bit + "; ".join(native_bits) + ".")
            mout = {
                "monster_id": mid,
                "name": mon.get("monster_name") or (((db or {}).get("name") or (db or {}).get("name_en")) if db else None),
                "level": mon.get("level") if mon.get("level") is not None else (db.get("level") if db else None),
                "grade": db.get("grade") if db else None,
                "native_grade": nrec.get("grade_label") if nrec else None,
                "model_key": mon.get("model_key"),
                "identity_resolved": bool(db is not None),
                "spawn_list_indices": sorted({int(r["spawn_list_index"]) for r in mon["spawn_list_rows"]}),
                "spawn_list_row_count": int(mon["spawn_list_row_count"]),
                "divisions": sorted({int(d) for d in mon["divisions"]}),
                "spawn_point_count": len(points),
                "raw_csv_rows": raw_csv["rows"],
                "raw_csv_monster_piece_rows": raw_csv["monster_piece_rows"],
                "on_land_points": on_count,
                "off_land_points": off_count,
                "land_check_available": art_available,
                "visible_region_ids": [],
                "drop_count": drop_count,
                "zero_loot": zero_loot,
                "drop_status": drop_status,
                "native_drop_index": nrec.get("drop_index") if nrec else None,
                "native_custom_group_drop": nrec.get("custom_group_drop") if nrec else None,
                "flags": flags,
                "notes": notes,
                "spawn_points": points,
            }
            if short_note:
                mout["short_note"] = short_note
            monsters_out.append(mout)
            total_refs += len(points)
            if single_point:
                key = str(mid)
                entry = single_point_monsters.setdefault(key, {
                    "monster_id": mid, "name": mout["name"], "level": mout["level"],
                    "native_grade": mout["native_grade"], "native_drop_index": mout["native_drop_index"],
                    "maps": [], "world_keys": [], "drop_status": drop_status,
                })
                entry["maps"].append({"world_key": wk, "map_index": midx, "name": mout["name"]})
                entry["world_keys"].append(wk)
                if mid == hound_id:
                    entry["user_field_check"] = (
                        "reported absent in the normal field by the user (2026-12-25); "
                        f"linked to Scout quest {hq_basic['quest_index']} ({hq_loc[hq_basic['quest_title_key']]}) "
                        f"with one hunt record for monster {hq_hunt['hunt_target_index']}"
                    )
                    entry["quest_link"] = hound_quest_link_summary
            if "field_boss" in flags:
                field_bosses.append({
                    "monster_id": mid, "name": mout["name"], "world_key": wk, "map_index": midx,
                    "division": mout["divisions"][0] if len(mout["divisions"]) == 1 else mout["divisions"],
                    "pos_x": points[0]["pos_x"] if single_point else None,
                    "pos_z": points[0]["pos_z"] if single_point else None,
                    "px": points[0]["px"] if single_point else None,
                    "py": points[0]["py"] if single_point else None,
                })
            if drop_status != "has_recorded_drops":
                missing_drop_assoc.append({
                    "world_key": wk, "map_index": midx, "monster_id": mid, "name": mout["name"],
                    "drop_status": drop_status, "native_grade": mout["native_grade"],
                    "native_drop_index": mout["native_drop_index"],
                    "raw_csv_rows": raw_csv["rows"],
                    "raw_csv_monster_piece_rows": raw_csv["monster_piece_rows"],
                    "spawn_point_count": len(points),
                })

        # Regions per division, built from unique referenced points.
        regions = []
        region_visible = {}
        for d in sorted(div_points):
            pts = list(div_points[d].values())
            if not pts:
                continue
            poly = expanded_region_polygon([(p["px"], p["py"]) for p in pts])
            land_px = land_pixels_in_polygon(poly, land_mask) if art_available else 0
            on_pts = sum(1 for p in pts if p["on_land"])
            # A region needs at least one spawn point actually on visible land;
            # a polygon that only overlaps alpha by accident is not a spawn region.
            visible = bool(art_available and land_px >= 3 and on_pts > 0)
            region_visible[d] = visible
            regions.append({
                "division_index": d,
                "monster_ids": sorted(monster_ids_by_div[d]),
                "monster_names": sorted(set(monster_names_by_div[d])),
                "point_count": len(pts),
                "on_land_points": on_pts,
                "off_land_points": len(pts) - on_pts,
                "path": polygon_path(poly),
                "land_pixels": land_px,
                "visible_on_land": visible,
            })
        for mon in monsters_out:
            mon["visible_region_ids"] = [d for d in mon["divisions"] if region_visible.get(d)]
            mon["visible_region_count"] = len(mon["visible_region_ids"])

        # Map-level point stats (unique referenced spawn points).
        unique_pts = {}
        for d, pd in div_points.items():
            unique_pts.update(pd)
        u_total = len(unique_pts)
        u_on = sum(1 for p in unique_pts.values() if p["on_land"]) if art_available else 0
        u_off = (u_total - u_on) if art_available else 0
        off_land_points_list = sorted(
            ({"spawn_index": p["spawn_index"], "px": round(p["px"], 1), "py": round(p["py"], 1)} for p in unique_pts.values() if not p["on_land"]),
            key=lambda x: x["spawn_index"],
        ) if art_available else []
        if art_available:
            total_unique_points += u_total
            total_on_land += u_on
            total_off_land += u_off
        else:
            points_without_zone_art += u_total
        if u_off:
            off_land_maps.append({
                "world_key": wk, "map_index": midx, "unique_points": u_total,
                "on_land_points": u_on, "off_land_points": u_off,
                "off_land_pct": round(100.0 * u_off / u_total, 2),
                "sample_off_land": off_land_points_list[:12],
            })

        # Land of the Dead variant notes.
        notes = []
        if midx in LABELS:
            all_deadman_pts = []
            for dwk in ("WORLD_LOSTOLDOSBATTLE_01", "WORLD_DEADMANGROUND_01", "WORLD_DEADMANGROUND_02", "WORLD_DEADMANGROUND_03", "WORLD_DEADMANGROUND_04"):
                dk = k77_by_wk.get(dwk)
                if dk:
                    all_deadman_pts.append({(round(float(p["pos_x"]), 2), round(float(p["pos_z"]), 2)) for mon in dk["monsters"] for p in mon["spawn_points"]})
            shared_coords = set.intersection(*all_deadman_pts) if all_deadman_pts else set()
            own_coords = {(round(float(p["pos_x"]), 2), round(float(p["pos_z"]), 2)) for mon in k["monsters"] for p in mon["spawn_points"]}
            notes.append(
                f"{LABELS[midx]['variant']} version. {u_total} native spawn-point rows across {len(own_coords)} unique map locations; "
                f"{len(shared_coords)} locations are common to all Land of the Dead variants."
            )
            if midx == 46:
                notes.append(
                    "Standard roster (Muertos undead + skeletons). Skeleton divisions 24 and 25 re-use the 156 base coordinates; the map adds two new locations: "
                    "Berserk Undead Warrior (division 23, -186.5, 131.8) and the Muertos Chief field boss (division 22, -134.5, 188.8)."
                )
            elif midx in (5101, 5102):
                notes.append(
                    "Twilight roster (Vistia undead). Identical roster and 156 spawn rows to the other Twilight map; all 156 locations are shared; no chief/field-boss point."
                )
            elif midx in (5103, 5104):
                notes.append(
                    "Night roster (Demonio undead). Identical roster and 157 spawn rows to the other Night map; adds Demonio Chief at "
                    "division 22 (52.8, -32.3), a different location from the Standard Muertos Chief."
                )
        if art_available:
            if u_off:
                notes.append(
                    f"{u_off} of {u_total} native spawn-point rows project outside the visible land alpha "
                    f"(alpha > {LAND_ALPHA_MIN}) under the exact client minimap formula. Spawn regions are clipped to the map art."
                )
            else:
                notes.append(f"All {u_total} native spawn-point rows project onto visible map art (alpha > {LAND_ALPHA_MIN}).")
        else:
            notes.append(
                "No zone map image was found in local game bundles for this map; roster and native point audit are shown, but no map region overlay can be drawn."
            )

        # Legacy app roster diff (both monster_map_complete and gem_loot_finder verified lists).
        meta = mm_maps_by_wk.get(wk) or {}
        legacy_ids = set(int(x) for x in (meta.get("monster_ids") or []))
        legacy_ids |= set(int(x) for x in (meta.get("verified_monster_ids") or []))
        legacy_ids |= set(int(x["id"]) for x in (app_maps[wk].get("verified_monsters") or []) if x.get("id") is not None)
        native_ids = {m["monster_id"] for m in monsters_out}
        only_native = sorted(native_ids - legacy_ids)
        only_legacy = sorted(legacy_ids - native_ids)
        if only_native or only_legacy:
            roster_diff_count += 1

        label = LABELS.get(midx) or {}
        map_obj = {
            "world_key": wk,
            "map_index": midx,
            "asset_key": k.get("map_asset_key_native"),
            "zone_image_asset_key": k.get("map_zone_image_assetkey_native"),
            "zone_key": zone_key,
            "zone_art": {
                "available": art_available,
                "file": art_entry.get("file") if art_entry else (f"/static/images/maps/{expected_file}" if art_available else None),
                "file_on_disk": str(art_path.relative_to(ROOT)).replace("\\", "/") if art_available else None,
                "sha256": sha256_file(art_path) if art_available else None,
                "source_bundle": art_entry.get("bundle") if art_entry else None,
                "alias_of": art_entry.get("alias_of") if art_entry else None,
            },
            "native_bounds": bounds,
            "projection": {
                "method": "client_minimap_formula",
                "formula_version": "GameAssembly.dll UpdateMinimapData 0x1767610 / ChangeWorldPosToMinimapPos 0x176c030",
                "image_size": IMAGE_SIZE,
                "sx": sx, "sy": sy, "bx": bx, "by": by,
                "formula": "px = (POS_X + OFFSET_SIZE_X)*sx + MAP_TOP_LEFT_X; py = (512 - MAP_TOP_LEFT_Y) - (POS_Z + OFFSET_SIZE_Z)*sy",
            },
            "label": label,
            "roster_source": "K77 native cMonsterSpawnListTable + cMonsterSpawnPointTable (PatchTable)",
            "monster_count": len(monsters_out),
            "spawn_list_row_count": int(k.get("record_count_spawn_list") or 0),
            "spawn_point_references": total_refs_for_map(monsters_out),
            "spawn_point_rows": u_total,
            "unused_spawn_points": int(k.get("unused_spawn_points") or 0),
            "division_count": len(regions),
            "land_check_available": art_available,
            "visible_region_count": sum(1 for r in regions if r["visible_on_land"]),
            "unique_spatial_locations": len({(round(float(p["pos_x"]), 2), round(float(p["pos_z"]), 2)) for mon in k["monsters"] for p in mon["spawn_points"]}),
            "on_land_count": u_on,
            "off_land_count": u_off,
            "on_land_pct": (round(100.0 * u_on / u_total, 2) if u_total else 0.0) if art_available else None,
            "legacy_roster": {
                "ids": sorted(legacy_ids),
                "only_native_ids": only_native,
                "only_legacy_ids": only_legacy,
                "matches_native": not (only_native or only_legacy),
            },
            "notes": notes,
            "monsters": monsters_out,
            "regions": regions,
        }
        regions_out[wk] = map_obj

        audit_maps[wk] = {
            **{kk: map_obj[kk] for kk in (
                "world_key", "map_index", "asset_key", "zone_image_asset_key", "zone_key", "zone_art",
                "label", "roster_source", "monster_count", "spawn_list_row_count", "spawn_point_references",
                "spawn_point_rows", "unused_spawn_points", "division_count", "land_check_available",
                "unique_spatial_locations", "on_land_count", "off_land_count",
                "on_land_pct", "legacy_roster", "notes", "projection",
            )},
            "off_land_spawn_points": off_land_points_list,
            "monsters": [
                {kk: mv for kk, mv in mon.items() if kk != "spawn_points"}
                | {"spawn_points": [
                    {kk: pv for kk, pv in p.items() if kk not in ("px", "py", "alpha", "on_land")}
                    | {"projected_px": p["px"], "projected_py": p["py"], "alpha": p["alpha"], "on_land": p["on_land"]}
                    for p in mon["spawn_points"]
                ]}
                for mon in monsters_out
            ],
            "regions": regions,
        }

    for wk in sorted(set(app_maps) - set(k77_by_wk)):
        am = app_maps[wk]
        unmatched_app_maps.append({
            "world_key": wk,
            "name_en": am.get("name_en"),
            "area_en": am.get("area_en"),
            "reason": "no native K77 map row with this world_key (town, icon, arena or non-spawn map)",
        })

    # Land of the Dead shared-point summary.
    deadman_wks = ["WORLD_LOSTOLDOSBATTLE_01", "WORLD_DEADMANGROUND_01", "WORLD_DEADMANGROUND_02", "WORLD_DEADMANGROUND_03", "WORLD_DEADMANGROUND_04"]
    deadman_summary = []
    for wk in deadman_wks:
        km = k77_by_wk.get(wk)
        if not km:
            continue
        pts = {(round(float(p["pos_x"]), 2), round(float(p["pos_z"]), 2)) for mon in km["monsters"] for p in mon["spawn_points"]}
        out_map = regions_out.get(wk) or {}
        deadman_summary.append({
            "world_key": wk, "map_index": km["map_index"],
            "label": LABELS.get(km["map_index"], {}),
            "unique_points": len(pts), "monster_count": len(km["monsters"]),
            "native_spawn_point_rows": out_map.get("spawn_point_rows"),
            "monster_point_references": out_map.get("spawn_point_references"),
            "spawn_list_row_count": out_map.get("spawn_list_row_count"),
            "boss_monsters": [
                {"monster_id": m["monster_id"], "name": m["monster_name"], "level": m["level"],
                 "divisions": m["divisions"],
                 "points": [(round(float(p["pos_x"]), 2), round(float(p["pos_z"]), 2)) for p in m["spawn_points"]]}
                for m in km["monsters"] if m["monster_id"] in (220022, 220024)
            ],
        })
    deadman_common = set()
    deadman_maps_present = [x for x in deadman_wks if x in k77_by_wk]
    if deadman_maps_present:
        sets = []
        for wk in deadman_maps_present:
            km = k77_by_wk[wk]
            sets.append({(round(float(p["pos_x"]), 2), round(float(p["pos_z"]), 2)) for mon in km["monsters"] for p in mon["spawn_points"]})
        deadman_common = set.intersection(*sets)

    # Drop gap summary.
    drop_gap_by_monster = {}
    for row in missing_drop_assoc:
        key = str(row["monster_id"])
        e = drop_gap_by_monster.setdefault(key, {
            "monster_id": row["monster_id"], "name": row["name"], "drop_status": row["drop_status"],
            "native_grade": row["native_grade"], "native_drop_index": row["native_drop_index"],
            "maps": [], "total_spawn_points_on_app_maps": 0,
        })
        e["maps"].append(row["world_key"])
        e["total_spawn_points_on_app_maps"] += row["spawn_point_count"]
        e["raw_csv_rows"] = row.get("raw_csv_rows", 0)
        e["raw_csv_monster_piece_rows"] = row.get("raw_csv_monster_piece_rows", 0)
    drop_status_counts = Counter(row["drop_status"] for row in missing_drop_assoc)

    hound_quest_link = {
        "quest_index": hq_basic["quest_index"],
        "quest_title_key": hq_basic["quest_title_key"],
        "quest_title_en": hq_loc[hq_basic["quest_title_key"]],
        "quest_type": hq_basic["quest_type"],
        "quest_type_enum": hq_basic["quest_type_enum"],
        "period_type": hq_basic["period_type"],
        "period_type_enum": hq_basic["period_type_enum"],
        "start_type": hq_basic["start_type"],
        "start_type_enum": hq_basic["start_type_enum"],
        "start_map_index": hq_basic["start_map_index"],
        "play_type": hq_basic["play_type"],
        "play_type_enum": hq_basic["play_type_enum"],
        "quest_play_index": hq_basic["quest_index"],
        "next_quest_index": hq_basic["next_quest_index"],
        "objective_strkey": hq_text["objective_strkeys"][0],
        "objective_en": hq_loc[hq_text["objective_strkeys"][0]],
        "desc_strkey": hq_text["desc_strkey"],
        "desc_en": hq_loc[hq_text["desc_strkey"]],
        "hud_template_key": hound_quest["hud_template_key"],
        "hud_template_en": hq_loc[hound_quest["hud_template_key"]],
        "hunt_record": hq_hunt,
        "hunt_table_record_count": hq_hunt_table["record_count"],
        "hunt_records_targeting_this_monster": hq_hunt_table["records_targeting_210015"],
        "waypoint": {
            "waypoint_index": hq_wp["waypoint_index"],
            "name_strkey": hq_wp["name_strkey"],
            "name_en": hq_loc[hq_wp["name_strkey"]],
            "map_index": hq_wp["map_index"],
            "pos_x": round(hq_wp["pos_x"], 3),
            "pos_y": round(hq_wp["pos_y"], 3),
            "pos_z": round(hq_wp["pos_z"], 3),
            "projected_pixel": hq_geo["waypoint_projected_pixel"],
            "distance_to_spawn_xz": hq_geo["waypoint_to_spawn_distance_xz"],
            "distance_to_spawn_3d": hq_geo["waypoint_to_spawn_distance_3d"],
            "source_offset": hq_wp["source_offset"],
        },
        "automove": {
            "automove_index": hq_auto["automove_index"],
            "map_index": hq_auto["map_index"],
            "spawn_type": hq_auto["spawn_type"],
            "spawn_type_enum": hq_auto["spawn_type_enum"],
            "spawn_index": hq_auto["spawn_index"],
            "source_offset": hq_auto["source_offset"],
            "pos_x": round(hq_auto["points"][0][0], 3),
            "pos_y": round(hq_auto["points"][0][1], 3),
            "pos_z": round(hq_auto["points"][0][2], 3),
            "projected_pixel": hq_geo["automove_projected_pixel"],
            "matches_spawn_point": hq_geo["automove_matches_spawn_point"],
            "to_spawn_delta": hq_geo["automove_to_spawn_delta"],
        },
        "map5_division_17": hq_div,
        "quest_reward": hq_reward,
        "evidence_file": "data/research/map_spawn_regions_2026-12-25/hound_quest_evidence.json",
        "evidence_sha256": sha256_file(HOUND_QUEST),
        "interpretation": hound_quest["interpretation"],
    }

    inferno = {
        "monster_id": 210015,
        "name": "Inferno Hound",
        "world_key": "WORLD_ALQUELTMOREZAFIELD_01",
        "map_index": 5,
        "native_spawn_list_row": hound_quest["spawn_point"]["spawn_list_indices"][0],
        "native_division_index": hound_quest["spawn_point"]["division_index"],
        "native_spawn_point_index": hound_quest["spawn_point"]["spawn_index"],
        "native_world_position": {
            "pos_x": hound_quest["spawn_point"]["pos_x"],
            "pos_y": hound_quest["spawn_point"]["pos_y"],
            "pos_z": hound_quest["spawn_point"]["pos_z"],
        },
        "projected_pixel": {
            "px": hq_geo["spawn_projected_pixel"][0],
            "py": hq_geo["spawn_projected_pixel"][1],
            "alpha": 255,
            "on_land": True,
        },
        "native_spawn_row_evidence": "K69 integrity audit (_fixtures.py) independently confirmed map 5 slist 36 monster 210015 in PatchTable; K77 roster joins it to division 17 and spawn point 47.",
        "native_character_record": native_mon.get(210015),
        "app_monster_record": {
            kk: (gem_monsters.get(210015) or {}).get(kk)
            for kk in ("id", "name_en", "level", "grade", "zero_loot")
        } | {"drop_count": len((gem_monsters.get(210015) or {}).get("drops") or [])},
        "drop_rows_in_full_csv": raw_csv_info.get(210015, {}).get("rows", 0),
        "drop_rows_in_historical_csv": 0,
        "raw_full_csv_rows_for_weekly_gap_monsters": {
            str(mid): raw_csv_info.get(int(mid), {"rows": 0, "monster_piece_rows": 0})
            for mid in sorted(drop_gap_by_monster) if int(mid) in (280105, 280129, 280132)
        },
        "native_drop_record_mapping": "No m210015 block in codex_monster_block_mappings; native cMonsterBasicTable record has Drop_Index 0 and custom_group_drop 0, so no direct drop-table join exists.",
        "user_observation": "User reports the Inferno Hound does not spawn on Al Quelt Moreza field after checking in game (2026-12-25).",
        "field_check_resolution": (
            f"Normal field absence is consistent with a quest-only target. Client tables link monster {hound_id} to Scout quest "
            f"{hq_basic['quest_index']} ({hq_loc[hq_basic['quest_title_key']]}), whose one hunt record targets "
            f"{hq_hunt['hunt_target_index']} and whose auto-move point matches the spawn X/Z. "
            "The local client data does not store the server-side spawn condition."
        ),
        "quest_link": hound_quest_link,
        "conclusion": (
            f"Native spawn table contains one Inferno Hound spawn (map {hound_quest['map_index']}, spawn-list "
            f"{hound_quest['spawn_point']['spawn_list_indices'][0]}, division {hound_quest['spawn_point']['division_index']}, "
            f"spawn point {hound_quest['spawn_point']['spawn_index']}; pixel {hq_geo['spawn_projected_pixel'][0]}/"
            f"{hq_geo['spawn_projected_pixel'][1]}, alpha 255). The same spot is the target of Scout quest "
            f"{hq_basic['quest_index']} '{hq_loc[hq_basic['quest_title_key']]}': cQuestPlayHuntTable targets "
            f"{hq_hunt['hunt_target_type_enum']} {hq_hunt['hunt_target_index']} x{hq_hunt['hunt_count']} at waypoint "
            f"{hq_hunt['waypoint_index']} ({hq_loc[hq_wp['name_strkey']]}, {hq_geo['waypoint_to_spawn_distance_xz']} map units away); "
            f"cQuestAutomoveTable for that quest gives map {hq_auto['map_index']} and the same X/Z coordinates; "
            f"division {hound_quest['spawn_point']['division_index']} contains only this spawn. "
            "This strongly supports a quest-only target or quest-triggered spawn and explains Drop_Index 0 with zero drop rows. "
            "The monster stays in the native roster flagged quest_target; no drops were added and the exact server spawn condition is not proven from local files."
        ),
        "decision": "keep_in_native_roster_flagged_quest_target_do_not_claim_normal_field_spawn",
    }

    summary = {
        "app_maps_total": len(app_maps),
        "native_matched_maps": len(regions_out),
        "unmatched_app_maps": len(unmatched_app_maps),
        "native_k77_maps_total": len(roster["maps"]),
        "native_k77_maps_not_in_app": len(k77_by_wk) - len(regions_out),
        "native_monster_map_associations": sum(m["monster_count"] for m in regions_out.values()),
        "maps_with_legacy_roster_diff": roster_diff_count,
        "spawn_point_references": total_refs,
        "unique_spawn_points": total_unique_points,
        "unique_spawn_points_including_no_art": total_unique_points + points_without_zone_art,
        "on_land_points": total_on_land,
        "off_land_points": total_off_land,
        "on_land_pct": round(100.0 * total_on_land / total_unique_points, 2) if total_unique_points else 0.0,
        "regions_total": sum(len(m["regions"]) for m in regions_out.values()),
        "regions_visible": sum(1 for m in regions_out.values() for r in m["regions"] if r["visible_on_land"]),
        "points_without_zone_art": points_without_zone_art,
        "maps_with_off_land_points": len(off_land_maps),
        "maps_without_zone_art": maps_without_art,
        "missing_drop_associations": len(missing_drop_assoc),
        "distinct_monsters_without_recorded_drops": len(drop_gap_by_monster),
        "missing_drop_status_counts": dict(drop_status_counts),
        "single_point_special_monsters": len(single_point_monsters),
        "quest_linked_map_monster_entries": sum(
            1 for m in regions_out.values() for mon in m["monsters"] if "quest_target" in mon.get("flags", [])
        ),
        "field_boss_entries": len(field_bosses),
        "native_grade_mismatch_entries": len(grade_mismatches),
    }

    regions_doc = {
        "schema": "gem_index.map_spawn_regions.v1",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "description": "Native map rosters and spawn regions projected with the client minimap formula traced from GameAssembly.dll; region polygons are per native division and clipped to zone-art alpha in the UI.",
        "source": {
            "roster": "data/research/k77_monster_map_pipeline/monster_map_roster_k77.json",
            "roster_sha256": sha256_file(args.roster),
            "native_bin": "PatchTable_latest.bin",
            "native_drop_audit": "data/research/native_drop_pipeline/native_drop_records.json",
            "hound_quest_evidence": "data/research/map_spawn_regions_2026-12-25/hound_quest_evidence.json",
            "hound_quest_evidence_sha256": sha256_file(HOUND_QUEST),
            "projection_evidence": "GameAssembly.dll IL2CPP: UpdateMinimapData @0x1767610, ChangeWorldPosToMinimapPos @0x176c030 (see data/research/map_spawn_regions_2026-12-25/).",
            "land_alpha_min": LAND_ALPHA_MIN,
            "region_pad_px": REGION_PAD_PX,
            "single_region_radius_px": SINGLE_REGION_RADIUS_PX,
        },
        "summary": summary,
        "maps": regions_out,
    }
    audit_doc = {
        "schema": "gem_index.map_monster_spawn_audit.v1",
        "generated_at": regions_doc["generated_at"],
        "source": regions_doc["source"],
        "summary": summary,
        "deadman_common_points_all_variants": len(deadman_common),
        "deadman_variants": deadman_summary,
        "off_land_maps": sorted(off_land_maps, key=lambda x: -x["off_land_points"]),
        "unmatched_app_maps": unmatched_app_maps,
        "single_point_special_monsters": sorted(single_point_monsters.values(), key=lambda x: x["monster_id"]),
        "field_bosses": field_bosses,
        "native_grade_mismatches": grade_mismatches,
        "drop_gaps": {
            "associations_missing_recorded_drops": len(missing_drop_assoc),
            "distinct_monsters": sorted(drop_gap_by_monster.values(), key=lambda x: (x["drop_status"], x["monster_id"])),
            "status_counts": dict(drop_status_counts),
            "note": "No drops were invented or promoted from wiki cache. Native cMonsterBasicTable Drop_Index and custom-group fields are recorded. raw_csv_rows counts all rows under m<id> in GEM_monster_drops_full.csv; raw_csv_monster_piece_rows counts Monster Piece rows removed by filter_nonmatching_codex_drops because their names do not match the monster, leaving no usable direct drops. Level-drop/custom-group tables are not decoded by this pass.",
        },
        "inferno_hound_investigation": inferno,
        "maps": audit_maps,
    }
    write_json(args.out_regions, regions_doc)
    write_json(args.out_audit, audit_doc)
    print(f"[ok] wrote {args.out_regions} ({args.out_regions.stat().st_size} bytes)")
    print(f"[ok] wrote {args.out_audit} ({args.out_audit.stat().st_size} bytes)")
    print(json.dumps(summary, indent=2))


def total_refs_for_map(monsters):
    return sum(m["spawn_point_count"] for m in monsters)


if __name__ == "__main__":
    main()
