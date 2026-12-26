#!/usr/bin/env python3
"""K77: Reproducible native monster -> map -> spawn-point pipeline.

Inputs (read-only):
  PatchTable_latest.bin                  cMapBasicTable + cMonsterSpawnTable (native)
  gem_entities.json                      monster names/levels/grades (external extraction)
  data/research/wiki_cache/*.json        wiki map names + Land of the Dead zone rosters (external)
  data/research/k70_corrected_spawns/    K70 spawn-list rows, re-verified against the binary
  static/images/maps/zone_*.webp         local zone map artwork (for projection validation)

Outputs (all inside this folder, or --out-dir):
  monster_map_roster_k77.json            complete structured map -> monster -> points dataset
  monster_map_membership_k77.csv         one row per monster x map (990 rows)
  monster_maps_k77.csv                   one row per monster (936 rows)
  all_map_spawn_points_k77.csv           all 9,046 native spawn points, used/unused
  map46_land_of_the_dead_k77.json        Land of the Dead zones, points, projection, pointer check
  map46_spawn_points_k77.csv             map 46 points with projected pixels + zone labels
  map46_zone_overlay_k77.png             annotated zone/spawn-point overlay
  validation_k77.json                    machine-readable validation summary
"""
import argparse
import csv
import hashlib
import json
import math
import re
import struct
from collections import defaultdict
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parents[2]
BIN_PATH = ROOT / "PatchTable_latest.bin"
GEM_PATH = ROOT / "gem_entities.json"
K70_PATH = ROOT / "data" / "research" / "k70_corrected_spawns" / "monster_map_spawns_k70.json"
WIKI_DIR = ROOT / "data" / "research" / "wiki_cache"
ZONE_IMAGE_DIR = ROOT / "static" / "images" / "maps"
SCREENSHOT_EVIDENCE = SCRIPT_DIR / "evidence_area_map_screenshot.webp"

PIPELINE_VERSION = "k77.1"
SPAWN_POINT_STRIDE = 49
SPAWN_LIST_STRIDE = 92
MAP46_ID = 46

# Pointer calibration measured from the user's Area Map screenshot (1600x1070).
# Land-mask alignment maps 512x512 zone-image pixels -> screenshot pixels:
SHOT_TO_ZONE = {"scale": 1.556, "tx": 152.5, "ty": 189.5, "method": "zone-image land-mask alignment to screenshot land mask (visual overlay checked)"}
# Teardrop navigation-pin tip (approx.; pin icon centre/heart near x=813, y=688).
POINTER_ANCHOR_SHOT_PX = [813.5, 710.5]


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def write_json(path: Path, obj) -> None:
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False)
        f.write("\n")


def write_csv(path: Path, fieldnames, rows) -> None:
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)


# ---------------------------------------------------------------------------
# 1. cMapBasicTable: native map identity, bounds, spawn-table tokens
# ---------------------------------------------------------------------------
def _read_str(data: bytes, pos: int):
    ln = data[pos]
    return data[pos + 1:pos + 1 + ln].decode("utf-8", "replace"), pos + 1 + ln


def _parse_map_record_at(data: bytes, str_start: int):
    title_len = data[str_start - 1]
    title = data[str_start:str_start + title_len].decode("ascii", "replace")
    pos = str_start - 17
    if pos < 0:
        return None
    map_index, main_map_index = struct.unpack_from("<qq", data, pos)
    if not (1 <= map_index <= 20000 and 0 <= main_map_index <= 20000):
        return None
    pos = str_start + title_len
    if pos + 12 > len(data):
        return None
    city_type = struct.unpack_from("<i", data, pos)[0]
    pos += 4
    worldmap_index = struct.unpack_from("<q", data, pos)[0]
    pos += 8
    try:
        area_name, pos = _read_str(data, pos)
        map_desc, pos = _read_str(data, pos)
        city_image, pos = _read_str(data, pos)
        tap_image, pos = _read_str(data, pos)
    except Exception:
        return None
    if pos + 8 > len(data):
        return None
    map_sound_index = struct.unpack_from("<q", data, pos)[0]
    pos += 8
    try:
        world_asset, pos = _read_str(data, pos)
        map_asset, pos = _read_str(data, pos)
    except Exception:
        return None
    if pos + 4 > len(data):
        return None
    sector_size = struct.unpack_from("<i", data, pos)[0]
    pos += 4
    zoff = data.find(b"MAP_ZONE_", pos, pos + 128)
    if zoff < 0:
        return None
    zone_len_pos = zoff - 1
    zone_len = data[zone_len_pos]
    if zone_len > 100:
        return None
    zone_image = data[zoff:zoff + zone_len].decode("utf-8", "replace")
    float_start = zone_len_pos - 48
    if float_start < pos:
        return None
    floats = struct.unpack_from("<12f", data, float_start)
    if not all(-100000.0 <= v <= 100000.0 for v in floats):
        return None
    zone_end = zoff + zone_len
    next_rec = data.find(b"MAP_NAME_", zone_end, zone_end + 1000)
    region_end = next_rec - 1 if next_rec > 0 else min(zone_end + 500, len(data))
    region = data[zone_end:region_end]
    toks = re.findall(rb"(?:MonsterSpawnListTable|MonsterSpawnTable|GadgetSpawnTable)_\d+", region)
    return {
        "record_start": str_start - 17,
        "MAP_INDEX": map_index,
        "MAIN_MAP_INDEX": main_map_index,
        "MAP_TITLE_STRKEY": title,
        "CITY_TYPE": city_type,
        "WORLDMAP_INDEX": worldmap_index,
        "AREA_NAME": area_name,
        "MAP_DESC_STRKEY": map_desc,
        "CITY_IMAGE_ASSETKEY": city_image,
        "TAP_IMAGE_ASSETKEY": tap_image,
        "MAP_SOUND_INDEX": map_sound_index,
        "WORLD_ASSETKEY": world_asset,
        "MAP_ASSETKEY": map_asset,
        "SECTOR_SIZE": sector_size,
        "FULL_SIZE_W": floats[0],
        "FULL_SIZE_H": floats[1],
        "OFFSET_SIZE_X": floats[2],
        "OFFSET_SIZE_Z": floats[3],
        "MAP_TOP_LEFT_X": floats[4],
        "MAP_TOP_LEFT_Y": floats[5],
        "MAP_BOTTOM_RIGHT_X": floats[6],
        "MAP_BOTTOM_RIGHT_Y": floats[7],
        "MAP_ZONE_CENTER_X": floats[8],
        "MAP_ZONE_CENTER_Y": floats[9],
        "MAP_ZONE_FULL_SIZE_X": floats[10],
        "MAP_ZONE_FULL_SIZE_Y": floats[11],
        "MAP_ZONE_IMAGE_ASSETKEY": zone_image,
        "spawn_tokens": [t.decode("ascii") for t in toks],
        "anchor_abs": str_start,
    }


def parse_map_basic(data: bytes):
    anchors = []
    for m in re.finditer(rb"MAP_NAME_[A-Za-z0-9_]+", data):
        a = m.start()
        if a == 0:
            continue
        if data[a - 1] == m.end() - a:
            anchors.append(a)
    recs = []
    for a in anchors:
        r = _parse_map_record_at(data, a)
        if r:
            recs.append(r)
    recs.sort(key=lambda r: r["MAP_INDEX"])
    if not recs:
        raise RuntimeError("cMapBasicTable parse produced no records")
    first_start = min(r["record_start"] for r in recs)
    header_count = struct.unpack_from("<I", data, first_start - 4)[0]
    idxs = [r["MAP_INDEX"] for r in recs]
    if len(set(idxs)) != len(idxs):
        raise RuntimeError("cMapBasicTable duplicate MAP_INDEX")
    if header_count != len(recs):
        raise RuntimeError(f"cMapBasicTable header count {header_count} != parsed {len(recs)}")
    spawn_token_maps = set()
    for r in recs:
        for tok in r["spawn_tokens"]:
            m = re.fullmatch(r"MonsterSpawnTable_(\d+)", tok)
            if m:
                spawn_token_maps.add(int(m.group(1)))
    return {
        "records": recs,
        "header_count_offset": first_start - 4,
        "header_count": header_count,
        "spawn_table_maps": spawn_token_maps,
    }


# ---------------------------------------------------------------------------
# 2. cMonsterSpawnTable: counted 49-byte packed records (dynamic block lookup)
# ---------------------------------------------------------------------------
def detect_spawn_points(data: bytes, map_basic):
    valid_maps = {r["MAP_INDEX"] for r in map_basic["records"]}
    expected_maps = map_basic["spawn_table_maps"]
    # Scan every byte offset, not only 4-byte-aligned offsets: later builds
    # can place this table at an unaligned position.
    cand_parts = []
    chunk_size = 4 * 1024 * 1024
    for base in range(0, max(0, len(data) - 3), chunk_size):
        stop = min(len(data) - 3, base + chunk_size)
        chunk = np.frombuffer(data, dtype=np.uint8, count=(stop - base) + 3, offset=base)
        vals = (
            chunk[:-3].astype(np.uint32)
            | (chunk[1:-2].astype(np.uint32) << 8)
            | (chunk[2:-1].astype(np.uint32) << 16)
            | (chunk[3:].astype(np.uint32) << 24)
        )
        hit = np.where((vals >= 100) & (vals <= 100000))[0]
        if hit.size:
            cand_parts.append(hit.astype(np.int64) + base)
    cand_idx = np.concatenate(cand_parts) if cand_parts else []
    matches = []
    for ci in cand_idx:
        ci = int(ci)
        cnt = int.from_bytes(data[ci:ci + 4], "little")
        start = ci + 4
        end = start + cnt * SPAWN_POINT_STRIDE
        if end > len(data) or cnt < 100:
            continue
        mp0, si0, _ = struct.unpack_from("<QQQ", data, start)
        if mp0 not in valid_maps or si0 != 1:
            continue
        grade0 = data[start + 24]
        x0, y0, z0, r0 = struct.unpack_from("<ffff", data, start + 25)
        if not (grade0 <= 10 and all(v == v and abs(v) < 1e6 for v in (x0, y0, z0, r0))):
            continue
        last = start + (cnt - 1) * SPAWN_POINT_STRIDE
        mpl, sil, _ = struct.unpack_from("<QQQ", data, last)
        if mpl not in valid_maps or not (1 <= sil <= 100000):
            continue
        maps = set()
        ok = True
        for i in range(cnt):
            off = start + i * SPAWN_POINT_STRIDE
            mp, si, grp = struct.unpack_from("<QQQ", data, off)
            grade = data[off + 24]
            x, y, z, rot = struct.unpack_from("<ffff", data, off + 25)
            div = struct.unpack_from("<Q", data, off + 41)[0]
            if not (mp in valid_maps and 1 <= si <= 100000 and grade <= 10
                    and all(v == v and abs(v) < 1e6 for v in (x, y, z, rot))
                    and 0 <= div <= 100000):
                ok = False
                break
            maps.add(mp)
        if ok and maps == expected_maps:
            matches.append((ci, cnt, start, end))
    if len(matches) != 1:
        raise RuntimeError(f"expected exactly 1 cMonsterSpawnTable block, found {len(matches)}")
    header_off, cnt, start, end = matches[0]
    rows = []
    for i in range(cnt):
        off = start + i * SPAWN_POINT_STRIDE
        mp, si, grp = struct.unpack_from("<QQQ", data, off)
        grade = data[off + 24]
        x, y, z, rot = struct.unpack_from("<ffff", data, off + 25)
        div = struct.unpack_from("<Q", data, off + 41)[0]
        rows.append({
            "row": i,
            "source_offset": off,
            "map_index": mp,
            "spawn_index": si,
            "spawn_group_index": grp,
            "monster_grade_native": grade,
            "pos_x": x,
            "pos_y": y,
            "pos_z": z,
            "rot_y": rot,
            "division_index": div,
        })
    malformed = 0
    for r in rows:
        if not (r["map_index"] in valid_maps and 1 <= r["spawn_index"] <= 100000
                and r["monster_grade_native"] <= 10
                and all(v == v and abs(v) < 1e6 for v in (r["pos_x"], r["pos_y"], r["pos_z"], r["rot_y"]))
                and 0 <= r["division_index"] <= 100000):
            malformed += 1
    return {
        "header_offset": header_off,
        "count": cnt,
        "start": start,
        "end": end,
        "stride": SPAWN_POINT_STRIDE,
        "rows": rows,
        "malformed_rows": malformed,
    }


# ---------------------------------------------------------------------------
# 3. Spawn-list rows: independent 92-byte scan + comparison with K70
# ---------------------------------------------------------------------------
def _parse_spawn_list_core(data: bytes, off: int):
    mp, sl, div, party, mon = struct.unpack_from("<qqqqq", data, off + 0x10)
    return {
        "map_index": mp,
        "spawn_list_index": sl,
        "division_index": div,
        "party_index": party,
        "monster_id": mon,
        "move_type": data[off + 0x38],
    }


def discover_spawn_lists(data: bytes, map_basic, spawn_points,
                         allow_content_drift: bool = False):
    """Scan the post-position-table region for chain-continuous 92-byte spawn-list rows."""
    valid_maps = {r["MAP_INDEX"] for r in map_basic["records"]}
    # Bounded region after the counted spawn-point block (covers all K70 rows and the
    # two later map blocks 10001/4101); rows need a same-map 92-byte neighbour.
    lo = spawn_points["end"] - 128
    hi = min(len(data), spawn_points["end"] + 512_000)

    def plausible(r):
        return (r["map_index"] in valid_maps and 1 <= r["spawn_list_index"] <= 5000
                and 1 <= r["division_index"] <= 100000 and 0 <= r["party_index"] <= 10000
                and 1 <= r["monster_id"] <= 10_000_000 and r["move_type"] <= 20)

    # Anti-byte-shift guard. Scanning every byte also finds aligned duplicates of real
    # records read 1 byte early: the little-endian indices then shift left by 8 bits and
    # all become multiples of 256 (e.g. map 8 read 1 byte early looks like map 2048).
    # Zero genuine K70 rows have spawn_list_index or division_index divisible by 256.
    def byte_shift_artifact(r):
        return (r["spawn_list_index"] % 256 == 0 and r["division_index"] % 256 == 0
                and r["monster_id"] % 256 == 0)

    cands = {}
    shift_rejected = 0
    for off in range(lo, hi - SPAWN_LIST_STRIDE):
        r = _parse_spawn_list_core(data, off)
        if plausible(r):
            if byte_shift_artifact(r):
                shift_rejected += 1
                continue
            cands[off] = r

    def has_same_map_neighbour(off):
        r = cands.get(off)
        if r is None:
            return False
        prev = cands.get(off - SPAWN_LIST_STRIDE)
        nxt = cands.get(off + SPAWN_LIST_STRIDE)
        return ((prev is not None and prev["map_index"] == r["map_index"])
                or (nxt is not None and nxt["map_index"] == r["map_index"]))

    selected = sorted(off for off in cands if has_same_map_neighbour(off))

    k70 = json.load(open(K70_PATH, encoding="utf-8-sig"))
    k70_recs = k70["records"]
    k70_by_offset = {r["source_offset"]: r for r in k70_recs}
    k70_offsets = set(k70_by_offset)
    selected_set = set(selected)
    match_fields = ("map_index", "spawn_list_index", "division_index", "party_index", "monster_id")
    offset_missing = sorted(k70_offsets - selected_set)
    # Prefer the legacy offset match when it still fits (the reference
    # PatchTable), so a no-op check against live stays byte-for-byte equal.
    # New game builds can move rows or change their fields in place, so use
    # native-field matching when either offset presence or values no longer fit.
    offset_field_mismatch = False
    if allow_content_drift and not offset_missing:
        for off in selected:
            k = k70_by_offset.get(off)
            if k is not None and any(cands[off][f] != k[f] for f in match_fields):
                offset_field_mismatch = True
                break
    use_field_mode = bool(allow_content_drift and (offset_missing or offset_field_mismatch))
    if use_field_mode:
        k70_by_fields = {}
        for r in k70_recs:
            k70_by_fields.setdefault(tuple(r[f] for f in match_fields), []).append(r)
        new_by_fields = {}
        for off in selected:
            core = cands[off]
            new_by_fields.setdefault(tuple(core[f] for f in match_fields), []).append(off)
        missing_field_keys = sorted(k for k in k70_by_fields if k not in new_by_fields)
        missing_rows = [r for key in missing_field_keys for r in k70_by_fields[key]]
        missing_k70 = sorted(r["source_offset"] for r in missing_rows)
        new_offsets = sorted(
            off for key, offs in new_by_fields.items() if key not in k70_by_fields for off in offs
        )
    else:
        missing_rows = []
        missing_k70 = offset_missing
        new_offsets = sorted(selected_set - k70_offsets)
        if missing_k70:
            raise RuntimeError(f"independent spawn-list scan missed {len(missing_k70)} K70 rows: {missing_k70[:5]}")

    out = []
    mismatches = 0
    for off in selected:
        core = cands[off]
        if use_field_mode:
            matches = k70_by_fields.get(tuple(core[f] for f in match_fields)) or []
            k = matches[0] if matches else None
        else:
            k = k70_by_offset.get(off)
        if k is not None:
            for f in match_fields:
                if core[f] != k[f]:
                    mismatches += 1
        out.append({
            **core,
            "source_offset": off,
            "source_offset_hex": hex(off),
            "in_k70": k is not None,
            "k70_source_provenance": k.get("source_provenance") if k else None,
            "k70_evidence_classification": k.get("evidence_classification") if k else None,
            "k77_scan_evidence": "native 92-byte chain-continuous record in post-spawn-table scan window",
        })
    if mismatches:
        raise RuntimeError(f"K70 spawn-list binary field mismatches among rediscovered rows: {mismatches}")
    old_null_maps = sorted(int(k) for k, v in k70.get("map_associations", {}).items() if v.get("world_key") is None)
    out.sort(key=lambda r: (r["map_index"], r["spawn_list_index"], r["source_offset"]))
    if use_field_mode:
        rediscovered = len(k70_recs) - len(missing_rows)
    else:
        rediscovered = len(k70_offsets & selected_set)
    return {
        "records": out,
        "stride": SPAWN_LIST_STRIDE,
        "scan_window": [lo, hi],
        "plausible_candidates": len(cands),
        "byte_shift_artifacts_rejected": shift_rejected,
        "selected_chain_rows": len(selected),
        "k70_rows": len(k70_offsets),
        "k70_rows_rediscovered": rediscovered,
        "k70_missing_from_scan": missing_k70,
        "new_rows_not_in_k70": len(new_offsets),
        "new_offsets": new_offsets,
        "field_mismatches": mismatches,
        "old_null_map_associations": old_null_maps,
        "k70_map_associations": sorted(int(k) for k in k70.get("map_associations", {})),
    }


# ---------------------------------------------------------------------------
# 4. External references: gem_entities + wiki cache
# ---------------------------------------------------------------------------
def load_external():
    gem = json.load(open(GEM_PATH, encoding="utf-8-sig"))
    monsters = {}
    for m in gem["monsters"]:
        monsters[m["Monster_ID"]] = {
            "monster_name": m.get("Monster_Name_EN"),
            "level": m.get("Level"),
            "gem_grade": m.get("Grade"),
            "model_key": m.get("Model_Key"),
            "string_key": m.get("String_Key"),
        }
    wiki_maps = {}
    for p in sorted(WIKI_DIR.glob("*.json")):
        try:
            d = json.load(open(p, encoding="utf-8-sig"))
        except Exception:
            continue
        if not isinstance(d, dict):
            continue
        wk = d.get("world_key")
        if wk and wk not in wiki_maps:
            wiki_maps[wk] = {
                "wiki_name": d.get("name"),
                "wiki_slug": d.get("slug"),
                "wiki_kind": d.get("kind"),
                "wiki_level_range": d.get("level_range"),
                "wiki_region": d.get("region"),
                "wiki_source_file": str(p.relative_to(ROOT)).replace("\\", "/"),
                "wiki_fetched_at": d.get("fetched_at"),
            }
    land = json.load(open(WIKI_DIR / "land-of-the-dead.json", encoding="utf-8-sig"))
    return monsters, wiki_maps, land


def build_land_of_the_dead_zones(land, gem_monsters, map46_slist, map46_points):
    # Resolve wiki zone monsters by unique (name, level); String_Key kept as corroboration.
    by_name_level = defaultdict(list)
    by_id = {mid: info for mid, info in gem_monsters.items()}
    for mid, info in gem_monsters.items():
        by_name_level[(info["monster_name"], info["level"])].append(mid)

    zone_letters = {}
    resolution_log = []
    for z in land.get("zones", []):
        m = re.search(r"Zone\s+([A-Z])$", z.get("name", ""))
        if not m:
            continue
        letter = m.group(1)
        zone_letters[letter] = {
            "zone": letter,
            "name": z.get("name"),
            "level_range": z.get("level_range"),
            "monsters": [],
        }
        for wm in z.get("monsters", []):
            cands = by_name_level.get((wm.get("name"), wm.get("level")), [])
            selected = None
            if len(cands) == 1:
                selected = cands[0]
            else:
                sub = [x for x in cands if by_id[x].get("string_key") == wm.get("internal_name")]
                if len(sub) == 1:
                    selected = sub[0]
            resolution_log.append({
                "zone": letter,
                "wiki_name": wm.get("name"),
                "wiki_level": wm.get("level"),
                "wiki_internal_name": wm.get("internal_name"),
                "wiki_grade": wm.get("grade"),
                "candidates": cands,
                "resolved_monster_id": selected,
                "resolution": "unique_name_level" if len(cands) == 1 else ("name_level_string_key" if selected else "unresolved"),
            })
            if selected is None:
                continue
            zone_letters[letter]["monsters"].append({
                "monster_id": selected,
                "name": wm.get("name"),
                "level": wm.get("level"),
                "wiki_grade": wm.get("grade"),
                "gem_grade": by_id[selected].get("gem_grade"),
                "wiki_internal_name": wm.get("internal_name"),
                "gem_string_key": by_id[selected].get("string_key"),
            })

    # Map 46 spawn-list helpers
    divs_by_monster = defaultdict(set)
    for r in map46_slist:
        divs_by_monster[r["monster_id"]].add(r["division_index"])

    zone_by_monster = defaultdict(set)
    zone_divisions = {}
    for letter, z in sorted(zone_letters.items()):
        divs = set()
        for zm in z["monsters"]:
            zone_by_monster[zm["monster_id"]].add(letter)
            divs |= divs_by_monster.get(zm["monster_id"], set())
        z["native_divisions"] = sorted(divs)
        zone_divisions[letter] = divs

    div_to_zones = defaultdict(set)
    for letter, divs in zone_divisions.items():
        for d in divs:
            div_to_zones[d].add(letter)
    shared_divisions = {d: sorted(ls) for d, ls in sorted(div_to_zones.items()) if len(ls) > 1}

    # Top-level wiki monster list (field boss etc.)
    field_boss_ids = set()
    for wm in land.get("monsters", []):
        if wm.get("grade") == "Field Boss":
            cands = [mid for mid, info in gem_monsters.items()
                     if info.get("level") == wm.get("level") and info.get("string_key") == wm.get("internal_name")]
            if len(cands) == 1:
                field_boss_ids.add(cands[0])

    # Zone scope for every map46 spawn point, by native division.
    points_out = []
    for r in map46_points:
        d = r["division_index"]
        zs = sorted(div_to_zones.get(d, set()))
        if len(zs) == 1:
            scope = f"Zone {zs[0]}"
            basis = "wiki zone monster roster joined to native spawn-list DIVISION_INDEX"
        elif len(zs) > 1:
            scope = f"Zones {zs[0]}-{zs[-1]} (shared division; exact zone not resolved)"
            basis = "division shared by multiple wiki zones' monsters"
        elif d == 22:
            scope = "Field Boss (wiki top list)"
            basis = "wiki field boss + native division"
        else:
            scope = "unlisted_in_wiki_cache"
            basis = "no matching wiki zone monster for this division"
        points_out.append({**r, "zone_scope": scope, "zone_letters": zs, "zone_assignment_basis": basis})

    for letter, z in sorted(zone_letters.items()):
        for zm in z["monsters"]:
            zm["native_divisions_on_map46"] = sorted(divs_by_monster.get(zm["monster_id"], set()))
            zm["spawn_list_row_count_on_map46"] = sum(
                1 for r in map46_slist if r["monster_id"] == zm["monster_id"])

    return {
        "zone_letters": zone_letters,
        "zone_by_monster": {str(k): sorted(v) for k, v in sorted(zone_by_monster.items())},
        "div_to_zones": {str(k): sorted(v) for k, v in sorted(div_to_zones.items())},
        "shared_divisions": {str(k): v for k, v in shared_divisions.items()},
        "field_boss_ids": sorted(field_boss_ids),
        "resolution_log": resolution_log,
        "points": points_out,
    }


# ---------------------------------------------------------------------------
# 5. Projection fit: world (POS_X, POS_Z) -> 512x512 zone image pixels
# ---------------------------------------------------------------------------
def _optimize_land_fit(xs, zs, mask, init):
    H, W = mask.shape

    def coverage(params):
        ax, bx, ay, by = params
        ix = np.round(ax * xs + bx).astype(int)
        iy = np.round(ay * zs + by).astype(int)
        ok = (ix >= 0) & (ix < W) & (iy >= 0) & (iy < H)
        if not ok.any():
            return 0.0
        return float(mask[iy[ok], ix[ok]].mean())

    best = (coverage(init), np.array(init, dtype=float))
    for step_scale in (1.0, 0.5, 0.25, 0.1, 0.05, 0.02, 0.01, 0.005, 0.002):
        improved = True
        while improved:
            improved = False
            base_s, base_p = best
            for i in range(4):
                for d in (-1, 1):
                    cand = base_p.copy()
                    if i in (0, 2):
                        cand[i] += d * 0.05 * step_scale
                    else:
                        cand[i] += d * 40.0 * step_scale
                    s = coverage(cand)
                    if s > best[0]:
                        best = (s, cand)
                        improved = True
    cov, params = best
    if cov < 1.0:
        for _ in range(40):
            improved = False
            for i in range(4):
                for d in (-1, 1):
                    cand = params.copy()
                    cand[i] += d * (0.002 if i in (0, 2) else 0.5)
                    s = coverage(cand)
                    if s > cov:
                        cov, params = s, cand
                        improved = True
            if not improved:
                break
    return cov, params


def fit_land_projection(map_rec, points, image_path: Path):
    img = Image.open(image_path).convert("RGBA")
    arr = np.array(img)
    mask = arr[:, :, 3] > 128
    H, W = mask.shape
    xs = np.array([r["pos_x"] for r in points], dtype=float)
    zs = np.array([r["pos_z"] for r in points], dtype=float)

    init = [
        W / map_rec["FULL_SIZE_W"],
        map_rec["OFFSET_SIZE_X"] * W / map_rec["FULL_SIZE_W"],
        -H / map_rec["FULL_SIZE_H"],
        (1.0 - map_rec["OFFSET_SIZE_Z"] / map_rec["FULL_SIZE_H"]) * H,
    ]
    cov, params = _optimize_land_fit(xs, zs, mask, init)
    ax, bx, ay, by = [float(v) for v in params]
    for r in points:
        r["projected_px"] = round(ax * r["pos_x"] + bx, 3)
        r["projected_py"] = round(ay * r["pos_z"] + by, 3)
        ix, iy = int(round(ax * r["pos_x"] + bx)), int(round(ay * r["pos_z"] + by))
        r["projected_in_land_mask"] = bool(0 <= ix < W and 0 <= iy < H and mask[iy, ix])

    # Sensitivity: alternate starts reach 278/278 land coverage with different affine fits.
    alt_starts = {
        "uniform_650_init": [W / 650.0, 220.0, -W / 650.0, 234.0],
        "full_x_650_z_init": [W / map_rec["FULL_SIZE_W"], 212.0, -W / 650.0, 233.0],
    }
    sensitivity = [{
        "name": "base_fit",
        "params": {"ax": round(ax, 8), "bx": round(bx, 8), "ay": round(ay, 8), "by": round(by, 8)},
        "land_coverage_fraction": round(cov, 6),
    }]
    for name, start in alt_starts.items():
        c, p = _optimize_land_fit(xs, zs, mask, start)
        sensitivity.append({
            "name": name,
            "params": {"ax": round(float(p[0]), 8), "bx": round(float(p[1]), 8),
                       "ay": round(float(p[2]), 8), "by": round(float(p[3]), 8)},
            "land_coverage_fraction": round(c, 6),
        })
    return {
        "method": "empirical affine coverage fit to zone-image alpha land mask (POS_X -> image x, -POS_Z -> image y)",
        "image": str(image_path.relative_to(ROOT)).replace("\\", "/"),
        "image_size": [W, H],
        "formula": "px = ax * POS_X + bx ; py = ay * POS_Z + by (origin top-left, py down)",
        "params": {"ax": round(ax, 8), "bx": round(bx, 8), "ay": round(ay, 8), "by": round(by, 8)},
        "land_points_inside": sum(1 for r in points if r["projected_in_land_mask"]),
        "land_points_total": len(points),
        "land_coverage_fraction": round(cov, 6),
        "init_from_map_fields": {"ax": init[0], "bx": init[1], "ay": init[2], "by": init[3]},
        "sensitivity_fits": sensitivity,
        "fit_uniqueness_note": "Multiple affine fits place all 278 points on the land mask; the base fit is one deterministic solution and the pin check therefore supports the Zone A soldier cluster rather than a unique spawn index.",
        "confidence": "empirical_affine_fit_278_of_278_on_land; fit_not_unique_see_sensitivity",
    }


def pointer_validation(points, projection):
    s = SHOT_TO_ZONE["scale"]
    tx = SHOT_TO_ZONE["tx"]
    ty = SHOT_TO_ZONE["ty"]
    zx = (POINTER_ANCHOR_SHOT_PX[0] - tx) / s
    zy = (POINTER_ANCHOR_SHOT_PX[1] - ty) / s
    soldier = [r for r in points if r["division_index"] in (1, 2)]
    nearest = []
    for r in soldier:
        d = math.hypot(r["projected_px"] - zx, r["projected_py"] - zy)
        nearest.append((d, r))
    nearest.sort(key=lambda t: t[0])
    cand = []
    for d, r in nearest[:5]:
        cand.append({
            "spawn_index": r["spawn_index"],
            "division_index": r["division_index"],
            "pos_x": r["pos_x"],
            "pos_z": r["pos_z"],
            "projected_px": r["projected_px"],
            "projected_py": r["projected_py"],
            "distance_px": round(d, 3),
        })

    # Fit sensitivity: nearest soldier point to the same pin anchor under alternate 100%-land fits.
    fit_sensitivity = []
    for fit in projection.get("sensitivity_fits", []):
        p = fit["params"]
        ds = sorted(((math.hypot(p["ax"] * r["pos_x"] + p["bx"] - zx,
                                  p["ay"] * r["pos_z"] + p["by"] - zy), r) for r in soldier),
                    key=lambda t: t[0])
        d, r = ds[0]
        fit_sensitivity.append({
            "fit": fit["name"],
            "land_coverage_fraction": fit["land_coverage_fraction"],
            "nearest_spawn_index": r["spawn_index"],
            "nearest_division_index": r["division_index"],
            "distance_px": round(d, 3),
        })

    # Alternative bottom white-swirl icon check (not the navigation pin).
    alt_px = [804.64, 818.42]
    azx = (alt_px[0] - tx) / s
    azy = (alt_px[1] - ty) / s
    base_p = projection["params"]
    ds_sold = sorted(((math.hypot(base_p["ax"] * r["pos_x"] + base_p["bx"] - azx,
                                     base_p["ay"] * r["pos_z"] + base_p["by"] - azy), r) for r in soldier),
                     key=lambda t: t[0])
    ds_any = sorted(((math.hypot(base_p["ax"] * r["pos_x"] + base_p["bx"] - azx,
                                    base_p["ay"] * r["pos_z"] + base_p["by"] - azy), r) for r in points),
                    key=lambda t: t[0])
    alt_check = {
        "icon": "white circular swirl at bottom centre of lower island (identical style to two other swirl icons on the map)",
        "screenshot_px": alt_px,
        "zone_px": [round(azx, 3), round(azy, 3)],
        "nearest_soldier_spawn_index": ds_sold[0][1]["spawn_index"],
        "nearest_soldier_division_index": ds_sold[0][1]["division_index"],
        "nearest_soldier_distance_px": round(ds_sold[0][0], 3),
        "nearest_any_spawn_index": ds_any[0][1]["spawn_index"],
        "nearest_any_division_index": ds_any[0][1]["division_index"],
        "nearest_any_distance_px": round(ds_any[0][0], 3),
        "conclusion": (f"under the base 278/278-land fit this icon is ~{ds_sold[0][0]:.1f} px from the nearest soldier point "
                       f"and ~{ds_any[0][0]:.1f} px from a division-{ds_any[0][1]['division_index']} point; "
                       "it is treated as a portal/waypoint icon, not the soldier pointer"),
    }

    shot_meta = None
    if SCREENSHOT_EVIDENCE.exists():
        raw = SCREENSHOT_EVIDENCE.read_bytes()
        shot_meta = {
            "file": str(SCREENSHOT_EVIDENCE.relative_to(ROOT)).replace("\\", "/"),
            "bytes": len(raw),
            "sha256": sha256_bytes(raw),
        }
    return {
        "source": "user Area Map screenshot (Land of the Dead, 1600x1070)",
        "screenshot": shot_meta,
        "zone_image_to_screenshot_alignment": SHOT_TO_ZONE,
        "pointer_anchor_screenshot_px": POINTER_ANCHOR_SHOT_PX,
        "pointer_anchor_zone_px": [round(zx, 3), round(zy, 3)],
        "pointer_anchor_note": "approx. teardrop navigation-pin tip; icon heart centre near (813, 688); anchor uncertainty about +/-3 screenshot px",
        "icon_choice_note": "The teardrop pin matches the pin icon shown on the monster rows in the right-hand zone list and sits on the lower island; the three white circular swirls are portal/waypoint-style icons. The teardrop pin is treated as the user's navigation pointer.",
        "candidate_monster_id": 10403,
        "candidate_monster_name": "Cursed Undead Soldier",
        "candidate_divisions": [1, 2],
        "candidate_spawn_points": len(soldier),
        "nearest_spawn_points": cand,
        "nearest_distance_px": cand[0]["distance_px"],
        "fit_sensitivity": fit_sensitivity,
        "alternative_bottom_swirl_check": alt_check,
        "result": (f"consistent with the Zone A Cursed Undead Soldier spawn cluster: base fit nearest is spawn "
                   f"{cand[0]['spawn_index']} (division {cand[0]['division_index']}) at {cand[0]['distance_px']:.2f} px; "
                   "alternate 278/278-land fits place the nearest soldier point ~7-12 px away but select different nearby "
                   "spawns (5, 8 or 14), so the exact spawn index is not uniquely resolved"),
    }


def make_zone_overlay(points, projection, out_path: Path):
    img = Image.open(ROOT / projection["image"]).convert("RGBA")
    # Map on the left, legend panel on the right (avoids clipped labels).
    panel_w = 288
    bg = Image.new("RGBA", (img.width + panel_w, img.height), (24, 27, 31, 255))
    bg.alpha_composite(img, (0, 0))
    dr = ImageDraw.Draw(bg)
    try:
        font = ImageFont.truetype("arial.ttf", 12)
        font_b = ImageFont.truetype("arial.ttf", 15)
    except Exception:
        font = ImageFont.load_default()
        font_b = font
    palette = {
        "A": (255, 70, 70), "B": (255, 150, 40), "C": (255, 225, 60), "D": (90, 220, 90),
        "E": (60, 210, 220), "F": (80, 140, 255), "G": (190, 100, 255), "H": (255, 105, 200),
    }
    # zone labels near zone centroids
    by_zone = defaultdict(list)
    for r in points:
        if len(r["zone_letters"]) == 1:
            by_zone[r["zone_letters"][0]].append((r["projected_px"], r["projected_py"]))
    zone_centroid = {}
    for z, pts in by_zone.items():
        cx = sum(p[0] for p in pts) / len(pts)
        cy = sum(p[1] for p in pts) / len(pts)
        zone_centroid[z] = (cx, cy)
    for r in points:
        x, y = r["projected_px"], r["projected_py"]
        zs = r["zone_letters"]
        if len(zs) == 1:
            col = palette.get(zs[0], (255, 255, 255))
            rad = 4 if r["division_index"] in (1, 2) else 2
            dr.ellipse([x - rad, y - rad, x + rad, y + rad], fill=col + (255,))
        else:
            dr.ellipse([x - 2, y - 2, x + 2, y + 2], fill=(220, 220, 220, 210))
    for z, (cx, cy) in zone_centroid.items():
        dr.text((cx - 4, cy - 16), z, fill=(255, 255, 255, 255), font=font_b, stroke_width=2, stroke_fill=(0, 0, 0, 255))
    # ring the Cursed Undead Soldier points
    for r in points:
        if r["division_index"] in (1, 2):
            x, y = r["projected_px"], r["projected_py"]
            dr.ellipse([x - 5, y - 5, x + 5, y + 5], outline=(255, 255, 255, 255), width=1)
    # pointer cross
    pv = projection.get("pointer_zone_px")
    if pv:
        x, y = pv
        dr.line([x - 8, y, x + 8, y], fill=(255, 255, 255, 255), width=2)
        dr.line([x, y - 8, x, y + 8], fill=(255, 255, 255, 255), width=2)
        dr.text((x + 7, y + 6), "pin", fill=(255, 255, 255, 255), font=font, stroke_width=2, stroke_fill=(0, 0, 0, 255))
    # right-side legend
    px0 = img.width + 12
    dr.text((px0, 14), "Land of the Dead (map 46)", fill=(240, 240, 240, 255), font=font_b)
    dr.text((px0, 36), "278 native spawn points", fill=(190, 190, 190, 255), font=font)
    y = 64
    for letter in "ABCDEFGH":
        col = palette[letter]
        dr.ellipse([px0, y + 2, px0 + 9, y + 11], fill=col + (255,))
        dr.text((px0 + 15, y), f"Zone {letter}", fill=(220, 220, 220, 255), font=font)
        y += 19
    dr.ellipse([px0 + 1, y + 3, px0 + 8, y + 10], fill=(220, 220, 220, 255))
    dr.text((px0 + 15, y), "shared skeleton div", fill=(220, 220, 220, 255), font=font)
    dr.text((px0 + 15, y + 17), "(24 = A-D, 25 = E-H)", fill=(170, 170, 170, 255), font=font)
    dr.ellipse([px0 + 1, y + 43, px0 + 10, y + 52], outline=(255, 255, 255, 255), width=1)
    dr.ellipse([px0 + 4, y + 46, px0 + 7, y + 49], fill=(255, 70, 70, 255))
    dr.text((px0 + 15, y + 41), "Cursed Undead Soldier", fill=(220, 220, 220, 255), font=font)
    dr.text((px0 + 15, y + 56), "(divisions 1-2)", fill=(170, 170, 170, 255), font=font)
    cx, cy = px0 + 5, y + 82
    dr.line([cx - 4, cy, cx + 4, cy], fill=(255, 255, 255, 255), width=2)
    dr.line([cx, cy - 4, cx, cy + 4], fill=(255, 255, 255, 255), width=2)
    dr.text((px0 + 15, y + 75), "screenshot pin (approx.)", fill=(220, 220, 220, 255), font=font)
    dr.text((px0, y + 110), "Projection: empirical affine fit", fill=(170, 170, 170, 255), font=font)
    dr.text((px0, y + 127), "278/278 points on land alpha mask", fill=(170, 170, 170, 255), font=font)
    dr.text((px0, y + 144), "Zones: wiki roster + native", fill=(170, 170, 170, 255), font=font)
    dr.text((px0, y + 161), "division join (shared 24/25).", fill=(170, 170, 170, 255), font=font)
    bg.convert("RGB").save(out_path, format="PNG")


# ---------------------------------------------------------------------------
# 6. Build everything
# ---------------------------------------------------------------------------
def native_world_class(world_key):
    """Classify a native WORLD_ASSETKEY prefix (no external assumptions)."""
    if not world_key:
        return "missing_world_key"
    for prefix, label in (
        ("WORLD_QUEST", "quest_instance"),
        ("WORLD_INFINITOCHALLENGE", "infinite_challenge"),
        ("WORLD_GUILDRAID", "guild_raid"),
        ("WORLD_GUILDBATTLE", "guild_battle"),
        ("WORLD_COLONYWAR", "colony_war"),
        ("WORLD_STARTONIABATTLE", "startonia_battle"),
    ):
        if world_key.startswith(prefix):
            return label
    return "field_or_shared_map"


def build(out_dir: Path, bin_path: Path | None = None, allow_content_drift: bool = False):
    out_dir.mkdir(parents=True, exist_ok=True)
    raw_bin = (bin_path or BIN_PATH).read_bytes()
    bin_sha = sha256_bytes(raw_bin)
    map_basic = parse_map_basic(raw_bin)
    map_basic_by_idx = {r["MAP_INDEX"]: r for r in map_basic["records"]}
    spawn_points = detect_spawn_points(raw_bin, map_basic)
    spawn_list = discover_spawn_lists(
        raw_bin, map_basic, spawn_points, allow_content_drift=allow_content_drift
    )
    gem_monsters, wiki_maps, land = load_external()

    # Join spawn-list rows -> spawn points on (MAP_INDEX, DIVISION_INDEX)
    pos_by = defaultdict(list)
    for r in spawn_points["rows"]:
        pos_by[(r["map_index"], r["division_index"])].append(r)
    for k in pos_by:
        pos_by[k].sort(key=lambda r: r["spawn_index"])

    slist_rows_with_match = []
    unmatched_rows = []
    expanded_links = 0
    for r in spawn_list["records"]:
        pts = pos_by.get((r["map_index"], r["division_index"]), [])
        matched = len(pts) > 0
        rr = {**r, "matched": matched, "spawn_point_count": len(pts)}
        slist_rows_with_match.append(rr)
        if not matched:
            unmatched_rows.append(rr)
        expanded_links += len(pts)

    slist_maps = sorted({r["map_index"] for r in spawn_list["records"]})
    pos_maps = {r["map_index"] for r in spawn_points["rows"]}
    used_div_keys = {(r["map_index"], r["division_index"]) for r in spawn_list["records"]}
    unused_points = [r for r in spawn_points["rows"] if (r["map_index"], r["division_index"]) not in used_div_keys]

    # Map metadata (native + wiki name)
    def map_public_meta(mid):
        mr = map_basic_by_idx.get(mid, {})
        wm = wiki_maps.get(mr.get("WORLD_ASSETKEY"), {})
        return {
            "map_index": mid,
            "world_key_native": mr.get("WORLD_ASSETKEY"),
            "map_asset_key_native": mr.get("MAP_ASSETKEY"),
            "map_title_strkey_native": mr.get("MAP_TITLE_STRKEY"),
            "main_map_index_native": mr.get("MAIN_MAP_INDEX"),
            "area_name_native": mr.get("AREA_NAME"),
            "city_type_native": mr.get("CITY_TYPE"),
            "worldmap_index_native": mr.get("WORLDMAP_INDEX"),
            "sector_size_native": mr.get("SECTOR_SIZE"),
            "map_zone_image_assetkey_native": mr.get("MAP_ZONE_IMAGE_ASSETKEY"),
            "map_basic_record_offset": mr.get("record_start"),
            "native_bounds": {
                "FULL_SIZE_W": mr.get("FULL_SIZE_W"),
                "FULL_SIZE_H": mr.get("FULL_SIZE_H"),
                "OFFSET_SIZE_X": mr.get("OFFSET_SIZE_X"),
                "OFFSET_SIZE_Z": mr.get("OFFSET_SIZE_Z"),
                "MAP_TOP_LEFT_X": mr.get("MAP_TOP_LEFT_X"),
                "MAP_TOP_LEFT_Y": mr.get("MAP_TOP_LEFT_Y"),
                "MAP_BOTTOM_RIGHT_X": mr.get("MAP_BOTTOM_RIGHT_X"),
                "MAP_BOTTOM_RIGHT_Y": mr.get("MAP_BOTTOM_RIGHT_Y"),
                "MAP_ZONE_CENTER_X": mr.get("MAP_ZONE_CENTER_X"),
                "MAP_ZONE_CENTER_Y": mr.get("MAP_ZONE_CENTER_Y"),
                "MAP_ZONE_FULL_SIZE_X": mr.get("MAP_ZONE_FULL_SIZE_X"),
                "MAP_ZONE_FULL_SIZE_Y": mr.get("MAP_ZONE_FULL_SIZE_Y"),
            },
            "wiki_map": wm if wm else None,
            "wiki_map_name": wm.get("wiki_name") if wm else None,
        }

    # Build structured rosters per map
    slist_by_map = defaultdict(list)
    for r in slist_rows_with_match:
        slist_by_map[r["map_index"]].append(r)

    map_rosters = {}
    for mid in slist_maps:
        meta = map_public_meta(mid)
        rows = slist_by_map[mid]
        by_monster = defaultdict(list)
        for r in rows:
            by_monster[r["monster_id"]].append(r)
        monsters_out = []
        for monster_id in sorted(by_monster):
            mrows = sorted(by_monster[monster_id], key=lambda r: (r["spawn_list_index"], r["source_offset"]))
            info = gem_monsters.get(monster_id, {})
            resolved = monster_id in gem_monsters
            # unique spawn points referenced by all rows of this monster on this map
            pts = {}
            for r in mrows:
                for p in pos_by.get((mid, r["division_index"]), []):
                    pts[p["spawn_index"]] = p
            point_list = []
            for si in sorted(pts):
                p = pts[si]
                point_list.append({
                    "spawn_index": p["spawn_index"],
                    "spawn_group_index": p["spawn_group_index"],
                    "division_index": p["division_index"],
                    "monster_grade_native": p["monster_grade_native"],
                    "pos_x": p["pos_x"],
                    "pos_y": p["pos_y"],
                    "pos_z": p["pos_z"],
                    "rot_y": p["rot_y"],
                    "source_offset": p["source_offset"],
                    "source_offset_hex": hex(p["source_offset"]),
                })
            monsters_out.append({
                "monster_id": monster_id,
                "monster_name": info.get("monster_name"),
                "level": info.get("level"),
                "gem_grade": info.get("gem_grade"),
                "model_key": info.get("model_key"),
                "string_key": info.get("string_key"),
                "identity_resolved": resolved,
                "identity_source": "gem_entities.json (external extraction)" if resolved else "unresolved",
                "spawn_list_rows": [{
                    "spawn_list_index": r["spawn_list_index"],
                    "division_index": r["division_index"],
                    "party_index": r["party_index"],
                    "source_offset": r["source_offset"],
                    "source_offset_hex": r["source_offset_hex"],
                    "in_k70": r["in_k70"],
                    "k77_scan_evidence": r["k77_scan_evidence"],
                    "matched": r["matched"],
                    "spawn_point_count": r["spawn_point_count"],
                } for r in mrows],
                "divisions": sorted({r["division_index"] for r in mrows}),
                "spawn_list_row_count": len(mrows),
                "spawn_point_count": len(point_list),
                "spawn_points": point_list,
            })
        map_points = [p for p in spawn_points["rows"] if p["map_index"] == mid]
        matched_unique = {p["spawn_index"] for m in monsters_out for p in m["spawn_points"]}
        map_obj = {
            **meta,
            "native_world_key_class": native_world_class(meta["world_key_native"]),
            "k70_map_association_present": mid in set(spawn_list["k70_map_associations"]),
            "k70_rows": sum(1 for r in rows if r["in_k70"]),
            "k77_additional_rows": sum(1 for r in rows if not r["in_k70"]),
            "record_count_spawn_list": len(rows),
            "unique_monster_count": len(monsters_out),
            "matched_spawn_list_rows": sum(1 for r in rows if r["matched"]),
            "unmatched_spawn_list_rows": sum(1 for r in rows if not r["matched"]),
            "spawn_point_rows_native": len(map_points),
            "referenced_spawn_points": len(matched_unique),
            "unused_spawn_points": len(map_points) - len(matched_unique),
            "monsters": monsters_out,
        }
        map_rosters[mid] = map_obj

    # Map 46 extras
    m46_points = [dict(p) for p in spawn_points["rows"] if p["map_index"] == MAP46_ID]
    m46_slist = [r for r in slist_rows_with_match if r["map_index"] == MAP46_ID]
    zone_data = build_land_of_the_dead_zones(land, gem_monsters, m46_slist, m46_points)
    m46_points = zone_data["points"]
    zone_image_asset = map_basic_by_idx[MAP46_ID]["MAP_ZONE_IMAGE_ASSETKEY"]
    zone_image_stem = zone_image_asset[len("MAP_ZONE_"):].lower()
    zone_image_path = ZONE_IMAGE_DIR / f"zone_{zone_image_stem}.webp"
    projection = None
    pointer = None
    if zone_image_path.exists():
        projection = fit_land_projection(map_basic_by_idx[MAP46_ID], m46_points, zone_image_path)
        pointer = pointer_validation(m46_points, projection)
        projection["pointer_zone_px"] = pointer["pointer_anchor_zone_px"]
    if projection is None:
        for p in m46_points:
            p["projected_px"] = None
            p["projected_py"] = None
            p["projected_in_land_mask"] = False

    # Attach zone info to map46 roster
    m46_roster = map_rosters[MAP46_ID]
    for mon in m46_roster["monsters"]:
        mid = mon["monster_id"]
        zs = zone_data["zone_by_monster"].get(str(mid), [])
        mon["wiki_zones"] = zs
        mon["wiki_zone_names"] = [zone_data["zone_letters"][z]["name"] for z in zs if z in zone_data["zone_letters"]]
        if mid in zone_data["field_boss_ids"]:
            mon["wiki_role"] = "Field Boss (wiki top-level monster list)"
        elif zs:
            mon["wiki_role"] = "zone monster"
        else:
            mon["wiki_role"] = "unlisted_in_wiki_zone_cache"
        mon["zone_scope_note"] = (
            f"Zones {','.join(zs)} (shared skeleton divisions 24/25; exact zone per point not resolved)"
            if mid in (10423, 10424) else (f"Zone {zs[0]}" if len(zs) == 1 else None)
        )
    # attach projected coordinates to map46 roster points
    proj_by_si = {p["spawn_index"]: p for p in m46_points}
    for mon in m46_roster["monsters"]:
        for p in mon["spawn_points"]:
            q = proj_by_si[p["spawn_index"]]
            p["projected_px"] = q.get("projected_px")
            p["projected_py"] = q.get("projected_py")
            p["projected_in_land_mask"] = q.get("projected_in_land_mask")
            p["zone_scope"] = q["zone_scope"]
            p["zone_letters"] = q["zone_letters"]
    m46_roster["zones"] = {
        "source": "data/research/wiki_cache/land-of-the-dead.json (external wiki cache)",
        "evidence_level": "external_wiki_roster_joined_to_native_divisions",
        "zones": [zone_data["zone_letters"][z] for z in sorted(zone_data["zone_letters"])],
        "zone_by_monster": zone_data["zone_by_monster"],
        "div_to_zones": zone_data["div_to_zones"],
        "shared_divisions": zone_data["shared_divisions"],
        "field_boss_ids": zone_data["field_boss_ids"],
        "div_to_zone_rule": "For every wiki zone, the union of native map-46 DIVISION_INDEX values of that zone's monsters gives the zone's divisions. Shared skeleton divisions (24 in A-D, 25 in E-H) are labelled as shared, not resolved per point.",
        "resolution_log": zone_data["resolution_log"],
    }
    m46_roster["projection"] = projection
    m46_roster["pointer_validation"] = pointer

    # Validation summary
    map46_mons = m46_roster["monsters"]
    validation = {
        "pipeline_version": PIPELINE_VERSION,
        "source_bin": {
            "file": "PatchTable_latest.bin",
            "bytes": len(raw_bin),
            "sha256": bin_sha,
        },
        "cMapBasicTable": {
            "records": len(map_basic["records"]),
            "unique_map_indexes": len(map_basic_by_idx),
            "header_count": map_basic["header_count"],
            "header_count_offset": map_basic["header_count_offset"],
            "native_world_keys_nonempty": sum(1 for r in map_basic["records"] if r["WORLD_ASSETKEY"]),
            "old_k70_null_map_associations_resolved": {
                "count": len(spawn_list["old_null_map_associations"]),
                "maps": spawn_list["old_null_map_associations"],
                "all_now_have_native_world_key": all(
                    map_basic_by_idx.get(m, {}).get("WORLD_ASSETKEY") for m in spawn_list["old_null_map_associations"]
                ),
                "rule": "K70 map_associations whose world_key was null now take the native cMapBasicTable WORLD_ASSETKEY",
            },
        },
        "cMonsterSpawnTable": {
            "count": spawn_points["count"],
            "header_offset": spawn_points["header_offset"],
            "start": spawn_points["start"],
            "end": spawn_points["end"],
            "stride_bytes": SPAWN_POINT_STRIDE,
            "maps": len(pos_maps),
            "matches_map_basic_spawn_token_maps": pos_maps == map_basic["spawn_table_maps"],
            "malformed_rows": spawn_points["malformed_rows"],
        },
        "spawn_list": {
            "discovery_method": "independent byte-by-byte 92-byte record scan over bounded post-spawn-table window with same-map 92-byte chain-neighbour requirement; 1-byte-shift duplicate reads (spawn_list_index, division_index and monster_id all divisible by 256) are rejected; compared against K70 offsets",
            "scan_window": spawn_list["scan_window"],
            "plausible_candidates": spawn_list["plausible_candidates"],
            "byte_shift_artifacts_rejected": spawn_list["byte_shift_artifacts_rejected"],
            "selected_chain_rows": spawn_list["selected_chain_rows"],
            "rows": len(spawn_list["records"]),
            "unique_source_offsets": len({r["source_offset"] for r in spawn_list["records"]}),
            "maps": len(slist_maps),
            "unique_monster_ids": len({r["monster_id"] for r in spawn_list["records"]}),
            "resolved_rows": sum(1 for r in spawn_list["records"] if r["monster_id"] in gem_monsters),
            "unresolved_rows": sum(1 for r in spawn_list["records"] if r["monster_id"] not in gem_monsters),
            "unresolved_monster_ids": sorted({r["monster_id"] for r in spawn_list["records"] if r["monster_id"] not in gem_monsters}),
            "k70_rows": spawn_list["k70_rows"],
            "k70_rows_rediscovered": spawn_list["k70_rows_rediscovered"],
            "k70_missing_from_scan": spawn_list["k70_missing_from_scan"],
            "k70_binary_field_mismatches": spawn_list["field_mismatches"],
            "k77_new_rows_not_in_k70": spawn_list["new_rows_not_in_k70"],
            "map_classes": {
                cls: {
                    "maps": sum(1 for m in slist_maps if native_world_class(map_basic_by_idx[m]["WORLD_ASSETKEY"]) == cls),
                    "rows": sum(1 for r in spawn_list["records"] if native_world_class(map_basic_by_idx[r["map_index"]]["WORLD_ASSETKEY"]) == cls),
                    "unique_monster_ids": len({r["monster_id"] for r in spawn_list["records"]
                                               if native_world_class(map_basic_by_idx[r["map_index"]]["WORLD_ASSETKEY"]) == cls}),
                } for cls in sorted({native_world_class(map_basic_by_idx[m]["WORLD_ASSETKEY"]) for m in slist_maps})
            },
            "map_basic_spawn_token_maps": len(map_basic["spawn_table_maps"]),
            "spawn_token_maps_without_spawn_list_rows": sorted(set(map_basic["spawn_table_maps"]) - set(slist_maps)),
            "new_rows_by_map": dict(sorted((str(m), sum(1 for r in spawn_list["records"] if r["map_index"] == m and not r["in_k70"]))
                                          for m in {r["map_index"] for r in spawn_list["records"] if not r["in_k70"]})),
            "new_rows": [{
                "map_index": r["map_index"],
                "world_key_native": map_basic_by_idx[r["map_index"]]["WORLD_ASSETKEY"],
                "spawn_list_index": r["spawn_list_index"],
                "division_index": r["division_index"],
                "monster_id": r["monster_id"],
                "monster_name": (gem_monsters.get(r["monster_id"]) or {}).get("monster_name"),
                "matched": r["matched"],
                "spawn_point_count": r["spawn_point_count"],
                "source_offset": r["source_offset"],
                "source_offset_hex": r["source_offset_hex"],
            } for r in slist_rows_with_match if not r["in_k70"]],
        },
        "join": {
            "rule": "(MAP_INDEX, DIVISION_INDEX) -> list of native spawn points",
            "spawn_list_rows_matched": sum(1 for r in slist_rows_with_match if r["matched"]),
            "spawn_list_rows_unmatched": len(unmatched_rows),
            "k70_rows_matched": sum(1 for r in slist_rows_with_match if r["in_k70"] and r["matched"]),
            "k70_rows_unmatched": sum(1 for r in slist_rows_with_match if r["in_k70"] and not r["matched"]),
            "k77_new_rows_matched": sum(1 for r in slist_rows_with_match if not r["in_k70"] and r["matched"]),
            "unmatched_maps": sorted({r["map_index"] for r in unmatched_rows}),
            "expanded_monster_spawnpoint_links": expanded_links,
            "spawn_point_rows_total": len(spawn_points["rows"]),
            "spawn_point_rows_referenced": len(spawn_points["rows"]) - len(unused_points),
            "spawn_point_rows_unused": len(unused_points),
            "unused_on_maps_with_spawn_list": sum(1 for r in unused_points if r["map_index"] in set(slist_maps)),
            "unused_on_maps_without_spawn_list": sum(1 for r in unused_points if r["map_index"] not in set(slist_maps)),
        },
        "map46": {
            "native_world_key": map_basic_by_idx[MAP46_ID]["WORLD_ASSETKEY"],
            "map_title_strkey": map_basic_by_idx[MAP46_ID]["MAP_TITLE_STRKEY"],
            "spawn_list_rows": len(m46_slist),
            "monsters": len(map46_mons),
            "spawn_point_rows": len(m46_points),
            "referenced_spawn_points": len({p["spawn_index"] for p in m46_points
                                           if p["division_index"] in {r["division_index"] for r in m46_slist}}),
            "divisions": len({p["division_index"] for p in m46_points}),
            "expanded_monster_spawnpoint_links": sum(m["spawn_point_count"] for m in map46_mons),
            "wiki_zone_roster_entries": len(zone_data["resolution_log"]),
            "wiki_zone_unique_rostered_monster_ids": len({x["resolved_monster_id"] for x in zone_data["resolution_log"] if x["resolved_monster_id"] is not None}),
            "wiki_zone_resolution_failures": sum(1 for x in zone_data["resolution_log"] if x["resolved_monster_id"] is None),
            "zone_monsters": {z: sorted({zm["monster_id"] for zm in zone_data["zone_letters"][z]["monsters"]})
                              for z in sorted(zone_data["zone_letters"])},
            "shared_divisions": zone_data["shared_divisions"],
            "projection": projection,
            "pointer_nearest_distance_px": pointer["nearest_distance_px"] if pointer else None,
            "pointer_nearest_spawn": pointer["nearest_spawn_points"][0] if pointer else None,
            "pointer_fit_sensitivity": pointer["fit_sensitivity"] if pointer else None,
            "pointer_alternative_bottom_swirl": pointer["alternative_bottom_swirl_check"] if pointer else None,
            "land_coverage": f"{projection['land_points_inside']}/{projection['land_points_total']}" if projection else None,
        },
    }
    if pointer and pointer["nearest_distance_px"] > 12:
        raise RuntimeError(f"pointer check failed: nearest soldier spawn {pointer['nearest_distance_px']} px")
    if projection and projection["land_points_inside"] != projection["land_points_total"]:
        raise RuntimeError("projection does not place all map46 points on land mask")

    # ------------------------------------------------------------------
    # Write outputs
    # ------------------------------------------------------------------
    roster_out = {
        "schema_version": PIPELINE_VERSION,
        "description": "Native monster -> map membership and spawn points (cMapBasicTable + cMonsterSpawnTable + independently scanned cMonsterSpawnListTable rows; includes 466 K77-recovered rows on 58 maps not in K70).",
        "source_bin": validation["source_bin"],
        "evidence_levels": {
            "native": "map index, native world/map/zone asset keys, spawn-list MAP_INDEX/SPAWN_LIST_INDEX/DIVISION_INDEX/MONSTER_INDEX, spawn-list source offsets, spawn-point coordinates/indices/grades/source offsets",
            "external": "monster names/levels/grades from gem_entities.json; wiki map names matched by native WORLD_ASSETKEY; Land of the Dead zones from wiki cache",
            "inferred": "map46 pixel projection is an empirical affine fit to the zone-image land mask (not unique); it supports the Zone A soldier cluster on the screenshot pin, not an exact spawn index; shared skeleton divisions 24/25 are multi-zone only",
        },
        "validation": validation,
        "maps": [map_rosters[m] for m in sorted(map_rosters)],
    }
    write_json(out_dir / "monster_map_roster_k77.json", roster_out)
    write_json(out_dir / "validation_k77.json", validation)

    map46_out = {
        "schema_version": PIPELINE_VERSION,
        "map": map_public_meta(MAP46_ID),
        "wiki_zone_data": m46_roster["zones"],
        "projection": projection,
        "pointer_validation": pointer,
        "monsters": m46_roster["monsters"],
        "spawn_points": sorted(m46_points, key=lambda r: r["spawn_index"]),
    }
    write_json(out_dir / "map46_land_of_the_dead_k77.json", map46_out)

    # CSV: monster x map membership (one row per map x monster)
    membership_rows = []
    for mid in sorted(map_rosters):
        mr = map_rosters[mid]
        for mon in mr["monsters"]:
            pts = mon["spawn_points"]
            xs = [p["pos_x"] for p in pts]
            zs = [p["pos_z"] for p in pts]
            ys = [p["pos_y"] for p in pts]
            membership_rows.append({
                "monster_id": mon["monster_id"],
                "monster_name": mon["monster_name"] or "",
                "level": mon["level"] if mon["level"] is not None else "",
                "gem_grade": mon["gem_grade"] or "",
                "identity_resolved": mon["identity_resolved"],
                "map_index": mid,
                "world_key_native": mr["world_key_native"],
                "map_asset_key_native": mr["map_asset_key_native"],
                "native_world_key_class": mr["native_world_key_class"],
                "k70_map_association_present": mr["k70_map_association_present"],
                "k70_rows": mr["k70_rows"],
                "k77_additional_rows": mr["k77_additional_rows"],
                "wiki_map_name": mr["wiki_map_name"] or "",
                "wiki_region": (mr["wiki_map"] or {}).get("wiki_region") or "",
                "wiki_level_range": (mr["wiki_map"] or {}).get("wiki_level_range") or "",
                "area_name_native": mr["area_name_native"],
                "spawn_list_row_count": mon["spawn_list_row_count"],
                "matched_spawn_list_rows": sum(1 for r in mon["spawn_list_rows"] if r["matched"]),
                "unmatched_spawn_list_rows": sum(1 for r in mon["spawn_list_rows"] if not r["matched"]),
                "divisions": ";".join(str(d) for d in mon["divisions"]),
                "spawn_point_count": mon["spawn_point_count"],
                "pos_x_min": min(xs) if xs else "",
                "pos_x_max": max(xs) if xs else "",
                "pos_y_min": min(ys) if ys else "",
                "pos_y_max": max(ys) if ys else "",
                "pos_z_min": min(zs) if zs else "",
                "pos_z_max": max(zs) if zs else "",
                "wiki_zones_on_map46": ";".join(mon.get("wiki_zones", [])),
                "zone_scope_note_on_map46": mon.get("zone_scope_note") or "",
            })
    membership_fields = list(membership_rows[0].keys())
    write_csv(out_dir / "monster_map_membership_k77.csv", membership_fields, membership_rows)

    # CSV: one row per monster (936 rows)
    monsters_summary = defaultdict(lambda: {"maps": [], "rows": 0, "points": 0})
    for row in membership_rows:
        s = monsters_summary[row["monster_id"]]
        s["name"] = row["monster_name"]
        s["level"] = row["level"]
        s["grade"] = row["gem_grade"]
        s["resolved"] = row["identity_resolved"]
        s["maps"].append(row["map_index"])
        s["world_keys"] = s.get("world_keys", []) + [row["world_key_native"]]
        s["wiki_names"] = s.get("wiki_names", []) + [row["wiki_map_name"]]
        s["rows"] += row["spawn_list_row_count"]
        s["points"] += row["spawn_point_count"]
    monster_rows = []
    for mid in sorted(monsters_summary):
        s = monsters_summary[mid]
        monster_rows.append({
            "monster_id": mid,
            "monster_name": s.get("name", ""),
            "level": s.get("level", ""),
            "gem_grade": s.get("grade", ""),
            "identity_resolved": s.get("resolved", False),
            "map_count": len(s["maps"]),
            "map_indices": ";".join(str(m) for m in s["maps"]),
            "world_keys_native": ";".join(s.get("world_keys", [])),
            "wiki_map_names": ";".join(s.get("wiki_names", [])),
            "spawn_list_row_count": s["rows"],
            "spawn_point_count": s["points"],
        })
    write_csv(out_dir / "monster_maps_k77.csv", list(monster_rows[0].keys()), monster_rows)

    # CSV: all native spawn points
    referenced_point_keys = {(r["map_index"], r["division_index"]) for r in spawn_list["records"]}
    mons_by_map_div = defaultdict(set)
    for r in spawn_list["records"]:
        mons_by_map_div[(r["map_index"], r["division_index"])].add(r["monster_id"])
    proj_map = {p["spawn_index"]: p for p in m46_points} if MAP46_ID == 46 else {}
    point_rows = []
    for p in sorted(spawn_points["rows"], key=lambda r: (r["map_index"], r["spawn_index"])):
        meta = map_public_meta(p["map_index"])
        row = {
            "map_index": p["map_index"],
            "world_key_native": meta["world_key_native"],
            "map_asset_key_native": meta["map_asset_key_native"],
            "wiki_map_name": meta["wiki_map_name"] or "",
            "spawn_index": p["spawn_index"],
            "spawn_group_index": p["spawn_group_index"],
            "division_index": p["division_index"],
            "monster_grade_native": p["monster_grade_native"],
            "pos_x": p["pos_x"],
            "pos_y": p["pos_y"],
            "pos_z": p["pos_z"],
            "rot_y": p["rot_y"],
            "source_offset": p["source_offset"],
            "source_offset_hex": hex(p["source_offset"]),
            "referenced_by_spawn_list": (p["map_index"], p["division_index"]) in referenced_point_keys,
            "referencing_monster_ids": ";".join(str(x) for x in sorted(mons_by_map_div.get((p["map_index"], p["division_index"]), set()))),
        }
        if p["map_index"] == MAP46_ID:
            q = proj_map[p["spawn_index"]]
            row["projected_px_map46"] = q.get("projected_px")
            row["projected_py_map46"] = q.get("projected_py")
            row["projected_in_land_mask_map46"] = q.get("projected_in_land_mask")
            row["zone_scope_map46"] = q["zone_scope"]
        point_rows.append(row)
    write_csv(out_dir / "all_map_spawn_points_k77.csv", list(point_rows[0].keys()), point_rows)

    # CSV: map46 points
    m46_rows = []
    for p in sorted(m46_points, key=lambda r: r["spawn_index"]):
        m46_rows.append({
            "spawn_index": p["spawn_index"],
            "division_index": p["division_index"],
            "pos_x": p["pos_x"],
            "pos_y": p["pos_y"],
            "pos_z": p["pos_z"],
            "rot_y": p["rot_y"],
            "projected_px": p.get("projected_px"),
            "projected_py": p.get("projected_py"),
            "projected_in_land_mask": p.get("projected_in_land_mask"),
            "zone_scope": p["zone_scope"],
            "zone_letters": ";".join(p["zone_letters"]),
            "zone_assignment_basis": p["zone_assignment_basis"],
            "source_offset": p["source_offset"],
            "source_offset_hex": hex(p["source_offset"]),
        })
    write_csv(out_dir / "map46_spawn_points_k77.csv", list(m46_rows[0].keys()), m46_rows)

    if projection:
        make_zone_overlay(m46_points, projection, out_dir / "map46_zone_overlay_k77.png")

    return validation


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default=str(SCRIPT_DIR))
    ap.add_argument("--input", type=Path, default=BIN_PATH,
                    help="PatchTable binary to read (default: project PatchTable_latest.bin)")
    ap.add_argument(
        "--allow-content-drift", action="store_true",
        help="Match K70 rows by native fields when offsets move (updater use).",
    )
    args = ap.parse_args()
    out_dir = Path(args.out_dir)
    val = build(out_dir, args.input, allow_content_drift=args.allow_content_drift)
    print("K77 built into", out_dir)
    print("map basic:", val["cMapBasicTable"]["records"], "records")
    print("spawn points:", val["cMonsterSpawnTable"]["count"], "rows /", val["cMonsterSpawnTable"]["maps"], "maps")
    print("spawn list:", val["spawn_list"]["rows"], "rows /", val["spawn_list"]["maps"], "maps /",
          val["spawn_list"]["unique_monster_ids"], "monsters; K70 rediscovered",
          val["spawn_list"]["k70_rows_rediscovered"], "/", val["spawn_list"]["k70_rows"],
          "; K77 additional rows", val["spawn_list"]["k77_new_rows_not_in_k70"])
    print("join: matched", val["join"]["spawn_list_rows_matched"], "unmatched", val["join"]["spawn_list_rows_unmatched"],
          "links", val["join"]["expanded_monster_spawnpoint_links"])
    print("map46:", val["map46"]["monsters"], "monsters,", val["map46"]["spawn_point_rows"], "points,",
          "land", val["map46"]["land_coverage"], "pointer distance", val["map46"]["pointer_nearest_distance_px"], "px")


if __name__ == "__main__":
    main()
