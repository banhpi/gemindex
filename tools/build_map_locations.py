#!/usr/bin/env python3
"""Build static map exits and zone points for the Maps pages.

Inputs (read-only):
  PatchTable_latest.bin
    cMapBasicTable   map index -> world key and title string key
    cMapPortalTable  portal location, destination title key, PORTAL_LIST flag
    cPortalLinkTable portal-to-portal links, direction, gates and costs
      cWaypointTable   waypoint name key, map index, travel price and position
  TLV localization English names for waypoint and map keys

Output:
  data/map_locations.json
    Per world key: exits (visible links to other maps with every non-zero
    requirement and cost) and waypoints (named zone points with travel price).
    Every exit and waypoint carries its world X/Z position and its pixel
    position on the 512x512 zone map image (client minimap formula).

Table layouts follow the decompiled GEM schemas
(assetdump/.../GEM/cMapPortalTable.cs, cPortalLinkTable.cs, cWaypointTable.cs)
and the K77 map record parser. The tables are found by structure, not by fixed
byte offsets or row counts, so a new PatchTable build can be read without
editing this script.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import struct
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_INPUT = ROOT / "PatchTable_latest.bin"
DEFAULT_OUT = ROOT / "data" / "map_locations.json"

SCHEMA = "gem_index.map_locations.v1"

PORTAL_RECORD_TAIL = 82  # bytes after the portal name key
PORTAL_LINK_STRIDE = 54
WAYPOINT_RECORD_TAIL = 36  # bytes after the waypoint name key
MAP_IMAGE_SIZE = 512  # every zone map tile is 512x512 pixels

MAP_NAME_RE = re.compile(rb"MAP_NAME_[A-Za-z0-9_]+")
WAYPOINT_KEY_RE = re.compile(rb"WAYPOINT_MAP_[A-Za-z0-9_]+")
LOC_KEY_RE = re.compile(
    rb"([\x0a-\x50])((?:WAYPOINT_MAP_\d+_\d+|MAP_NAME_\d+)[A-Za-z0-9_]*)"
)


def _read_str8(data: bytes, pos: int) -> tuple[str, int]:
    length = data[pos]
    return data[pos + 1:pos + 1 + length].decode("utf-8", "replace"), pos + 1 + length


def _read_varint(data: bytes, pos: int):
    value = 0
    shift = 0
    while True:
        if pos >= len(data):
            return None, None
        byte = data[pos]
        pos += 1
        value |= (byte & 0x7F) << shift
        shift += 7
        if not (byte & 0x80):
            return value, pos
        if shift > 35:
            return None, None


def _floats_ok(values) -> bool:
    return all(math.isfinite(v) and abs(v) <= 1_000_000.0 for v in values)


# ---------------------------------------------------------------------------
# cMapBasicTable (same layout as the K77 map parser)
# ---------------------------------------------------------------------------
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
    pos += 4  # CITY_TYPE
    pos += 8  # WORLDMAP_INDEX
    try:
        _area_name, pos = _read_str8(data, pos)
        _map_desc, pos = _read_str8(data, pos)
        _city_image, pos = _read_str8(data, pos)
        _tap_image, pos = _read_str8(data, pos)
    except Exception:
        return None
    if pos + 8 > len(data):
        return None
    pos += 8  # MAP_SOUND_INDEX
    try:
        world_asset, pos = _read_str8(data, pos)
        _map_asset, pos = _read_str8(data, pos)
    except Exception:
        return None
    if pos + 4 > len(data):
        return None
    pos += 4  # SECTOR_SIZE
    zoff = data.find(b"MAP_ZONE_", pos, pos + 128)
    if zoff < 0:
        return None
    zone_len = data[zoff - 1]
    if zone_len > 100:
        return None
    float_start = zoff - 1 - 48
    if float_start < pos:
        return None
    floats = struct.unpack_from("<12f", data, float_start)
    if not all(-100000.0 <= v <= 100000.0 for v in floats):
        return None
    return {
        "record_start": str_start - 17,
        "MAP_INDEX": map_index,
        "MAP_TITLE_STRKEY": title,
        "WORLD_ASSETKEY": world_asset,
        "bounds": {
            "FULL_SIZE_W": floats[0],
            "FULL_SIZE_H": floats[1],
            "OFFSET_SIZE_X": floats[2],
            "OFFSET_SIZE_Z": floats[3],
            "MAP_TOP_LEFT_X": floats[4],
            "MAP_TOP_LEFT_Y": floats[5],
            "MAP_BOTTOM_RIGHT_X": floats[6],
            "MAP_BOTTOM_RIGHT_Y": floats[7],
        },
    }


def parse_map_basic(data: bytes) -> list[dict]:
    anchors = []
    for match in MAP_NAME_RE.finditer(data):
        start = match.start()
        if start == 0:
            continue
        if data[start - 1] == match.end() - start:
            anchors.append(start)
    records = []
    for anchor in anchors:
        record = _parse_map_record_at(data, anchor)
        if record:
            records.append(record)
    records.sort(key=lambda r: r["MAP_INDEX"])
    if not records:
        raise RuntimeError("cMapBasicTable parse produced no records")
    first_start = min(r["record_start"] for r in records)
    header_count = struct.unpack_from("<I", data, first_start - 4)[0]
    indexes = [r["MAP_INDEX"] for r in records]
    if len(set(indexes)) != len(indexes):
        raise RuntimeError("cMapBasicTable duplicate MAP_INDEX")
    if header_count != len(records):
        raise RuntimeError(
            f"cMapBasicTable header count {header_count} != parsed {len(records)}"
        )
    return records


# ---------------------------------------------------------------------------
# cMapPortalTable + cPortalLinkTable
# ---------------------------------------------------------------------------
def _walk_portals(data: bytes, start: int, count: int, valid_maps: set[int]):
    portals: dict[int, dict] = {}
    pos = start
    for _ in range(count):
        if pos + 9 > len(data):
            return None
        index = struct.unpack_from("<q", data, pos)[0]
        key_len = data[pos + 8]
        if not (1 <= index <= 10_000_000 and 1 <= key_len <= 60):
            return None
        key_start = pos + 9
        key_end = key_start + key_len
        if key_end + PORTAL_RECORD_TAIL > len(data):
            return None
        key_bytes = data[key_start:key_end]
        if not MAP_NAME_RE.fullmatch(key_bytes):
            return None
        key = key_bytes.decode("ascii")
        portal_list = data[key_end]
        list_icon = data[key_end + 1]
        if portal_list not in (0, 1) or list_icon not in (0, 1):
            return None
        map_index = struct.unpack_from("<q", data, key_end + 2)[0]
        if map_index not in valid_maps:
            return None
        map_index_sub = struct.unpack_from("<i", data, key_end + 10)[0]
        if not (0 <= map_index_sub <= 1000):
            return None
        floats = struct.unpack_from("<9f", data, key_end + 14)
        if not _floats_ok(floats):
            return None
        arrows = struct.unpack_from("<6f", data, key_end + 58)
        if not _floats_ok(arrows):
            return None
        if index in portals:
            return None
        portals[index] = {
            "portal_index": index,
            "portal_list": portal_list,
            "map_index": map_index,
            "key": key,
            "pos_x": floats[0],
            "pos_y": floats[1],
            "pos_z": floats[2],
        }
        pos = key_end + PORTAL_RECORD_TAIL
    return portals, pos


def _walk_links(data: bytes, start: int, count: int, portals: dict[int, dict]):
    end = start + count * PORTAL_LINK_STRIDE
    if end > len(data):
        return None
    links = []
    seen = set()
    for i in range(count):
        offset = start + i * PORTAL_LINK_STRIDE
        (link_index, start_portal, dest_portal, req_family_level, req_battle_power,
         req_quest, cost_money, cost_item, cost_item_count) = struct.unpack_from(
            "<qqqHiqiqi", data, offset
        )
        if link_index <= 0 or link_index in seen:
            return None
        if start_portal not in portals or dest_portal not in portals:
            return None
        if req_battle_power < 0 or req_quest < 0:
            return None
        if cost_money < 0 or cost_item < 0 or cost_item_count < 0:
            return None
        seen.add(link_index)
        links.append({
            "link_index": link_index,
            "start": start_portal,
            "dest": dest_portal,
            "req_family_level": req_family_level,
            "req_battle_power": req_battle_power,
            "req_quest": req_quest,
            "cost_money": cost_money,
            "cost_item": cost_item,
            "cost_item_count": cost_item_count,
        })
    return links


def find_portal_table(data: bytes, valid_maps: set[int]):
    candidates = []
    for match in MAP_NAME_RE.finditer(data):
        key_start = match.start()
        if key_start == 0 or data[key_start - 1] != match.end() - key_start:
            continue
        record_start = key_start - 9
        if record_start < 4:
            continue
        count = struct.unpack_from("<I", data, record_start - 4)[0]
        if not (1 <= count <= 5000):
            continue
        walked = _walk_portals(data, record_start, count, valid_maps)
        if walked is None:
            continue
        portals, end = walked
        if end + 4 > len(data):
            continue
        link_count = struct.unpack_from("<I", data, end)[0]
        if not (1 <= link_count <= 5000):
            continue
        links = _walk_links(data, end + 4, link_count, portals)
        if links is None:
            continue
        candidates.append({
            "start": record_start,
            "count": count,
            "portals": portals,
            "links": links,
            "links_end": end + 4 + link_count * PORTAL_LINK_STRIDE,
        })
    if not candidates:
        raise RuntimeError("cMapPortalTable/cPortalLinkTable not found")
    best = max(c["count"] for c in candidates)
    winners = [c for c in candidates if c["count"] == best]
    if len(winners) != 1:
        starts = sorted(c["start"] for c in winners)
        raise RuntimeError(f"ambiguous portal table candidates at {starts}")
    return winners[0]


# ---------------------------------------------------------------------------
# cWaypointTable
# ---------------------------------------------------------------------------
def _walk_waypoints(data: bytes, start: int, count: int):
    rows = []
    seen = set()
    pos = start
    for _ in range(count):
        if pos + 45 > len(data):
            return None
        index = struct.unpack_from("<q", data, pos)[0]
        if not (1 <= index <= 10**12) or index in seen:
            return None
        key_len = data[pos + 8]
        if key_len > 80:
            return None
        key_start = pos + 9
        key_end = key_start + key_len
        if key_end + WAYPOINT_RECORD_TAIL > len(data):
            return None
        key = ""
        if key_len:
            key_bytes = data[key_start:key_end]
            if not WAYPOINT_KEY_RE.fullmatch(key_bytes):
                return None
            key = key_bytes.decode("ascii")
        map_index = struct.unpack_from("<q", data, key_end)[0]
        if not (1 <= map_index <= 100_000):
            return None
        floats = struct.unpack_from("<4f", data, key_end + 8)
        if not _floats_ok(floats):
            return None
        price = struct.unpack_from("<i", data, key_end + 24)[0]
        if not (0 <= price <= 1_000_000_000):
            return None
        resource = struct.unpack_from("<q", data, key_end + 28)[0]
        if not (0 <= resource <= 1_000_000):
            return None
        seen.add(index)
        rows.append({
            "waypoint_index": index,
            "key": key,
            "map_index": map_index,
            "price": price,
            "pos_x": floats[0],
            "pos_y": floats[1],
            "pos_z": floats[2],
        })
        pos = key_end + WAYPOINT_RECORD_TAIL
    return rows, pos


def find_waypoint_table(data: bytes):
    candidates = []
    for match in WAYPOINT_KEY_RE.finditer(data):
        key_start = match.start()
        if key_start == 0 or data[key_start - 1] != match.end() - key_start:
            continue
        record_start = key_start - 9
        if record_start < 4:
            continue
        count = struct.unpack_from("<I", data, record_start - 4)[0]
        if not (100 <= count <= 50_000):
            continue
        walked = _walk_waypoints(data, record_start, count)
        if walked is None:
            continue
        rows, end = walked
        candidates.append({
            "start": record_start,
            "count": count,
            "rows": rows,
            "end": end,
        })
    if not candidates:
        raise RuntimeError("cWaypointTable not found")
    best = max(c["count"] for c in candidates)
    winners = [c for c in candidates if c["count"] == best]
    if len(winners) != 1:
        starts = sorted(c["start"] for c in winners)
        raise RuntimeError(f"ambiguous waypoint table candidates at {starts}")
    return winners[0]


# ---------------------------------------------------------------------------
# TLV localization
# ---------------------------------------------------------------------------
def parse_localization(data: bytes, wanted: set[str]) -> dict[str, list[str]]:
    """Read English names for the requested keys from the TLV string blob.

    The key length byte is authoritative; some keys are followed by a byte that
    looks like key text, so slice the key to its length before reading the nine
    locale strings.
    """
    merged: dict[str, list[str]] = {}
    for match in LOC_KEY_RE.finditer(data):
        key_len = match.group(1)[0]
        key_start = match.start(2)
        raw_key = data[key_start:key_start + key_len]
        if len(raw_key) != key_len:
            continue
        try:
            key = raw_key.decode("ascii")
        except UnicodeDecodeError:
            continue
        if key not in wanted:
            continue
        pos = key_start + key_len
        values = []
        ok = True
        for _ in range(9):
            length, next_pos = _read_varint(data, pos)
            if length is None or length < 0 or length > 4000 or next_pos + length > len(data):
                ok = False
                break
            try:
                text = data[next_pos:next_pos + length].decode("utf-8")
            except UnicodeDecodeError:
                ok = False
                break
            if any(ord(ch) < 9 for ch in text):
                ok = False
                break
            values.append(text)
            pos = next_pos + length
        if not ok or len(values) != 9:
            continue
        current = merged.setdefault(key, [""] * 9)
        for index, text in enumerate(values):
            if text and not current[index]:
                current[index] = text
    return merged


def english_name(localization: dict[str, list[str]], key: str) -> str:
    values = localization.get(key) or []
    for index in (1, 6, 2):
        if index < len(values) and values[index].strip():
            return values[index].replace("\xa0", " ").replace("\u200b", "").strip()
    return ""


def project_map_px(bounds: dict, pos_x: float, pos_z: float) -> tuple[float, float]:
    """Project native world X/Z onto the 512x512 zone map image.

    Same client minimap formula used for spawn points (GameAssembly.dll
    UpdateMinimapData @0x1767610 / ChangeWorldPosToMinimapPos @0x176c030).
    """
    width = bounds["FULL_SIZE_W"]
    height = bounds["FULL_SIZE_H"]
    if not width or not height:
        raise ValueError("map bounds have a zero size")
    sx = (
        MAP_IMAGE_SIZE - bounds["MAP_TOP_LEFT_X"] - bounds["MAP_BOTTOM_RIGHT_X"]
    ) / width
    sy = (
        MAP_IMAGE_SIZE - bounds["MAP_TOP_LEFT_Y"] - bounds["MAP_BOTTOM_RIGHT_Y"]
    ) / height
    px = (pos_x + bounds["OFFSET_SIZE_X"]) * sx + bounds["MAP_TOP_LEFT_X"]
    py = (MAP_IMAGE_SIZE - bounds["MAP_TOP_LEFT_Y"]) - (
        pos_z + bounds["OFFSET_SIZE_Z"]
    ) * sy
    if not (math.isfinite(px) and math.isfinite(py)):
        raise ValueError("projected map pixel is not finite")
    return round(px, 2), round(py, 2)


# ---------------------------------------------------------------------------
# Build
# ---------------------------------------------------------------------------
def build(data: bytes) -> dict:
    basic_records = parse_map_basic(data)
    basics = {r["MAP_INDEX"]: r for r in basic_records}
    # A few shadow maps (MAP_INDEX >= 9000) reuse the world key of a real map.
    # The lowest map index owns that world key; shadow rows carry no exits or
    # named waypoints and are skipped.
    canonical_by_world: dict[str, dict] = {}
    for record in basic_records:
        current = canonical_by_world.get(record["WORLD_ASSETKEY"])
        if current is None or record["MAP_INDEX"] < current["MAP_INDEX"]:
            canonical_by_world[record["WORLD_ASSETKEY"]] = record
    primary_indices = {r["MAP_INDEX"] for r in canonical_by_world.values()}

    portal_table = find_portal_table(data, set(basics))
    portals = portal_table["portals"]
    links = portal_table["links"]
    waypoint_table = find_waypoint_table(data)
    waypoint_rows = waypoint_table["rows"]

    wanted = {r["MAP_TITLE_STRKEY"] for r in basic_records}
    wanted.update(p["key"] for p in portals.values())
    wanted.update(w["key"] for w in waypoint_rows if w["key"])
    localization = parse_localization(data, wanted)

    exits_by_map: dict[int, list[dict]] = defaultdict(list)
    seen_exits: dict[int, set[str]] = defaultdict(set)
    skipped_hidden = skipped_self = skipped_unknown = duplicate_exits = skipped_shadow = 0
    for link in links:
        start_portal = portals[link["start"]]
        if start_portal["portal_list"] != 1:
            skipped_hidden += 1
            continue
        if start_portal["map_index"] not in primary_indices:
            skipped_shadow += 1
            continue
        dest_portal = portals[link["dest"]]
        dest_basic = basics.get(dest_portal["map_index"])
        if dest_basic is None:
            skipped_unknown += 1
            continue
        world_key = dest_basic["WORLD_ASSETKEY"]
        dest_record = canonical_by_world.get(world_key)
        if dest_record is None:
            skipped_unknown += 1
            continue
        if dest_record["MAP_INDEX"] == start_portal["map_index"]:
            skipped_self += 1
            continue
        if world_key in seen_exits[start_portal["map_index"]]:
            duplicate_exits += 1
            continue
        seen_exits[start_portal["map_index"]].add(world_key)
        map_px, map_py = project_map_px(
            basics[start_portal["map_index"]]["bounds"],
            start_portal["pos_x"],
            start_portal["pos_z"],
        )
        exits_by_map[start_portal["map_index"]].append({
            "portal_index": start_portal["portal_index"],
            "to_map_index": dest_record["MAP_INDEX"],
            "to_world_key": world_key,
            "to_title_key": dest_record["MAP_TITLE_STRKEY"],
            "to_name_en": english_name(localization, dest_record["MAP_TITLE_STRKEY"]),
            "quest_required": bool(link["req_quest"]),
            "req_family_level": link["req_family_level"],
            "req_battle_power": link["req_battle_power"],
            "req_quest_index": link["req_quest"],
            "cost_money": link["cost_money"],
            "cost_item_index": link["cost_item"],
            "cost_item_count": link["cost_item_count"],
            "pos_x": round(start_portal["pos_x"], 3),
            "pos_z": round(start_portal["pos_z"], 3),
            "map_px": map_px,
            "map_py": map_py,
        })

    waypoints_by_map: dict[int, list[dict]] = defaultdict(list)
    seen_waypoints: dict[int, set[str]] = defaultdict(set)
    skipped_empty = skipped_no_name = skipped_unknown_map = skipped_wp_shadow = 0
    duplicate_waypoints = 0
    for row in waypoint_rows:
        if not row["key"]:
            skipped_empty += 1
            continue
        record = basics.get(row["map_index"])
        if record is None:
            skipped_unknown_map += 1
            continue
        if row["map_index"] not in primary_indices:
            skipped_wp_shadow += 1
            continue
        name = english_name(localization, row["key"])
        if not name:
            skipped_no_name += 1
            continue
        seen_key = name.casefold()
        if seen_key in seen_waypoints[row["map_index"]]:
            duplicate_waypoints += 1
            continue
        seen_waypoints[row["map_index"]].add(seen_key)
        map_px, map_py = project_map_px(
            record["bounds"], row["pos_x"], row["pos_z"]
        )
        waypoints_by_map[row["map_index"]].append({
            "waypoint_index": row["waypoint_index"],
            "name_en": name,
            "name_key": row["key"],
            "price": row["price"],
            "pos_x": round(row["pos_x"], 3),
            "pos_z": round(row["pos_z"], 3),
            "map_px": map_px,
            "map_py": map_py,
        })

    maps_out: dict[str, dict] = {}
    for map_index in sorted(primary_indices):
        exits = exits_by_map.get(map_index, [])
        waypoints = sorted(
            waypoints_by_map.get(map_index, []),
            key=lambda w: (w["waypoint_index"], w["name_en"]),
        )
        if not exits and not waypoints:
            continue
        record = basics[map_index]
        maps_out[record["WORLD_ASSETKEY"]] = {
            "world_key": record["WORLD_ASSETKEY"],
            "map_index": map_index,
            "title_key": record["MAP_TITLE_STRKEY"],
            "exits": exits,
            "waypoints": waypoints,
        }

    visible_pairs = {
        (portals[l["start"]]["map_index"], portals[l["dest"]]["map_index"])
        for l in links
        if portals[l["start"]]["portal_list"] == 1
    }
    one_way_pairs = sum(1 for a, b in visible_pairs if (b, a) not in visible_pairs)

    exits_total = sum(len(v["exits"]) for v in maps_out.values())
    waypoints_total = sum(len(v["waypoints"]) for v in maps_out.values())
    summary = {
        "map_basic_records": len(basic_records),
        "shadow_map_records_skipped": len(basics) - len(primary_indices),
        "portal_records": len(portals),
        "portal_list_visible": sum(1 for p in portals.values() if p["portal_list"] == 1),
        "portal_link_records": len(links),
        "maps_exported": len(maps_out),
        "exits_exported": exits_total,
        "maps_with_exits": sum(1 for v in maps_out.values() if v["exits"]),
        "quest_gated_exits": sum(
            1 for v in maps_out.values() for e in v["exits"] if e["quest_required"]
        ),
        "non_quest_gated_exits": sum(
            1 for v in maps_out.values() for e in v["exits"]
            if not e["quest_required"] and (
                e["req_family_level"] or e["req_battle_power"] or e["cost_money"]
                or e["cost_item_index"] or e["cost_item_count"]
            )
        ),
        "one_way_visible_map_pairs": one_way_pairs,
        "waypoint_records": len(waypoint_rows),
        "waypoints_exported": waypoints_total,
        "maps_with_waypoints": sum(1 for v in maps_out.values() if v["waypoints"]),
        "exits_with_map_pixel": sum(
            1 for v in maps_out.values() for e in v["exits"]
            if e.get("map_px") is not None and e.get("map_py") is not None
        ),
        "waypoints_with_map_pixel": sum(
            1 for v in maps_out.values() for w in v["waypoints"]
            if w.get("map_px") is not None and w.get("map_py") is not None
        ),
        "hidden_portal_links_skipped": skipped_hidden,
        "shadow_map_links_skipped": skipped_shadow,
        "self_links_skipped": skipped_self,
        "unknown_map_links_skipped": skipped_unknown,
        "duplicate_exits_skipped": duplicate_exits,
        "empty_waypoint_keys_skipped": skipped_empty,
        "waypoints_without_english_name_skipped": skipped_no_name,
        "waypoints_on_unknown_maps_skipped": skipped_unknown_map,
        "shadow_map_waypoints_skipped": skipped_wp_shadow,
        "duplicate_waypoints_skipped": duplicate_waypoints,
    }
    return {
        "schema": SCHEMA,
        "description": (
            "Native map exits (cMapPortalTable + cPortalLinkTable, PORTAL_LIST=1) "
            "and named zone points (cWaypointTable) for the Maps pages. Exits link "
            "to other maps; waypoints are travel points on the same map. Every "
            "exit and waypoint includes its world X/Z position and its pixel "
            "position on the 512x512 zone map image."
        ),
        "source": {
            "native_bin": "PatchTable_latest.bin",
            "native_bytes": len(data),
            "native_sha256": hashlib.sha256(data).hexdigest(),
            "tables": (
                "cMapBasicTable, cMapPortalTable, cPortalLinkTable, cWaypointTable, "
                "TLV localization"
            ),
            "schemas": (
                "assetdump/AssetRipper_export_20261223_144226/Scripts/"
                "Assembly-CSharp/GEM/cMapPortalTable.cs, cPortalLinkTable.cs, "
                "cWaypointTable.cs"
            ),
        },
        "rules": {
            "exits": (
                "Only portals with PORTAL_LIST=1 are used. Links to the same map, "
                "to maps missing from cMapBasicTable, and duplicate destinations "
                "are skipped. Every link keeps its quest gate, family level, battle "
                "power, money cost, item cost and item count (0 = no requirement)."
            ),
            "waypoints": (
                "Rows need a WAYPOINT_MAP_* key, a map in cMapBasicTable and an "
                "English name in the TLV localization blob. Empty-name rows and "
                "duplicate names on one map are skipped."
            ),
            "map_pixels": (
                "map_px and map_py use the client minimap formula on the "
                "cMapBasicTable bounds of the portal or waypoint map: "
                "sx = (512 - MAP_TOP_LEFT_X - MAP_BOTTOM_RIGHT_X) / FULL_SIZE_W, "
                "sy = (512 - MAP_TOP_LEFT_Y - MAP_BOTTOM_RIGHT_Y) / FULL_SIZE_H, "
                "px = (POS_X + OFFSET_SIZE_X) * sx + MAP_TOP_LEFT_X, "
                "py = (512 - MAP_TOP_LEFT_Y) - (POS_Z + OFFSET_SIZE_Z) * sy. "
                "The pixel pair addresses the 512x512 zone map image."
            ),
        },
        "summary": summary,
        "maps": maps_out,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Build map exits and zone points")
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    data = args.input.read_bytes()
    payload = build(data)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=1)
        handle.write("\n")
    summary = payload["summary"]
    print(
        f"wrote {args.out} ({summary['maps_exported']} maps, "
        f"{summary['exits_exported']} exits, {summary['waypoints_exported']} waypoints)"
    )
    for key, value in summary.items():
        print(f"  {key}: {value}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
