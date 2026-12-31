#!/usr/bin/env python3
"""Build the weekly dungeon (Hero Trials) schedule for the Maps pages.

Inputs (read-only):
  PatchTable_latest.bin
    cMapLimitTable      weekly limit index -> hall name/desc keys, time charge, reset
    cMapLimitKeyTable   weekday open flags, requirement, recommended power
    cCharLimitTable     allowed hero slots per CHAR_LIMIT_INDEX
    cMapBasicTable      weekly dungeon map index, world key and bounds
  data/research/k78_hero_pipeline/outputs/k78_heroes.json
    character_index -> hero code and English name
  data/research/native_drop_pipeline/native_drop_records.json
    item_reference_catalog -> English name, type and category for drop items
  TLV localization English names for hall, map, day and schedule keys

Output:
  data/weekly_dungeons.json
    Seven weekdays (Monday..Sunday), each with its hall, map world key,
    description, open weekday flags, entry requirements, time-charge values,
    the ordered allowed hero list from cCharLimitTable and the hall's native
    cDropTable drop pool (drop index = hall MAP_INDEX).

Table layouts follow the decompiled GEM schemas (assetdump/.../GEM/
cMapLimitTable.cs, cMapLimitKeyTable.cs, cCharLimitTable.cs, cMapBasicTable.cs,
cDropTable.cs). Tables are found by structure and record validation, not fixed
byte offsets, so a new PatchTable build can be read without editing this script.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import struct
import sys
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_map_locations import _read_varint, english_name, parse_map_basic  # noqa: E402

DEFAULT_INPUT = ROOT / "PatchTable_latest.bin"
DEFAULT_HEROES = (
    ROOT / "data" / "research" / "k78_hero_pipeline" / "outputs" / "k78_heroes.json"
)
DEFAULT_OUT = ROOT / "data" / "weekly_dungeons.json"
DEFAULT_ITEM_CATALOG = (
    ROOT / "data" / "research" / "native_drop_pipeline" / "native_drop_records.json"
)

SCHEMA = "gem_index.weekly_dungeons.v1"

# cDropTable rows are 130-byte records found through the MAP_NAME_45 anchor.
DROP_ANCHOR = b"MAP_NAME_45"
DROP_ANCHOR_COUNT_DELTA = 19
DROP_ANCHOR_BASE_DELTA = 23
DROP_ROW_STRIDE = 130
DROP_TYPES = {0: "Participation", 2: "Choice", 3: "Basic", 6: "Division"}
# The native cDropTable uses currency ID 102 (Vis). The dataset exports Vis as 101.
NATIVE_ITEM_ALIASES = {102: 101}

# Monday..Sunday. day_index is ISO weekday (1 = Monday, 7 = Sunday).
DAYS = [
    ("MON", 1, "WORLD_WEEKLYDUNGEONMON_01", "UI_DUNGEON_POPUP_CHAR_LIMIT_01"),
    ("TUE", 2, "WORLD_WEEKLYDUNGEONTUE_01", "UI_DUNGEON_POPUP_CHAR_LIMIT_02"),
    ("WED", 3, "WORLD_WEEKLYDUNGEONWED_01", "UI_DUNGEON_POPUP_CHAR_LIMIT_03"),
    ("THU", 4, "WORLD_WEEKLYDUNGEONTHU_01", "UI_DUNGEON_POPUP_CHAR_LIMIT_04"),
    ("FRI", 5, "WORLD_WEEKLYDUNGEONFRI_01", "UI_DUNGEON_POPUP_CHAR_LIMIT_05"),
    ("SAT", 6, "WORLD_WEEKLYDUNGEONSAT_01", "UI_DUNGEON_POPUP_CHAR_LIMIT_06"),
    ("SUN", 7, "WORLD_WEEKLYDUNGEONSUN_01", "UI_DUNGEON_POPUP_CHAR_LIMIT_07"),
]
DAY_KEYS = [d[0] for d in DAYS]
OPEN_FLAG_NAMES = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]
LIMIT_TYPES = {0: "NONE", 1: "NO_LIMIT", 2: "USER_LIMIT_TIME", 3: "DAY_OF_WEEK", 4: "WEEKLY_LIMIT"}
RESET_TYPES = {0: "NONE", 1: "DAY", 2: "WEEK", 3: "MONTH"}
REQUIRE_TYPES = {0: "NONE", 1: "BATTLE_POWER", 2: "FAMILY_LEVEL", 3: "QUEST"}
KEY_RE = re.compile(r"^[A-Z][A-Z0-9_]*$")
OPEN_HOUR_RE = re.compile(r"from\s+(\d{1,2})\s*o['\u2019]?clock", re.I)

MAP_LIMIT_FIXED = 34  # long index + byte type + long max charge + byte reset + long provision + long char limit


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _read_str8_checked(data: bytes, pos: int, *, allow_empty: bool = True) -> tuple[str, int]:
    if pos >= len(data):
        raise ValueError("string out of bounds")
    length = data[pos]
    if length > 200 or pos + 1 + length > len(data):
        raise ValueError("bad string8 length")
    raw = data[pos + 1:pos + 1 + length]
    if length == 0:
        if not allow_empty:
            raise ValueError("empty string8")
        return "", pos + 1
    if any(b < 0x20 or b > 0x7E for b in raw):
        raise ValueError("non-printable string8")
    return raw.decode("ascii"), pos + 1 + length


def _read_str8_array(data: bytes, pos: int, *, max_count: int = 32) -> tuple[list[str], int]:
    if pos + 4 > len(data):
        raise ValueError("array count out of bounds")
    count = struct.unpack_from("<i", data, pos)[0]
    if not (0 <= count <= max_count):
        raise ValueError("bad string array count")
    pos += 4
    out = []
    for _ in range(count):
        text, pos = _read_str8_checked(data, pos)
        out.append(text)
    return out, pos


def _read_long_array(data: bytes, pos: int, *, max_count: int = 16) -> tuple[list[int], int]:
    if pos + 4 > len(data):
        raise ValueError("array count out of bounds")
    count = struct.unpack_from("<i", data, pos)[0]
    if not (0 <= count <= max_count):
        raise ValueError("bad long array count")
    pos += 4
    if pos + 8 * count > len(data):
        raise ValueError("long array out of bounds")
    values = list(struct.unpack_from(f"<{count}q", data, pos)) if count else []
    return values, pos + 8 * count


# ---------------------------------------------------------------------------
# Localization
# ---------------------------------------------------------------------------
def _valid_loc_entry(data: bytes, pos: int) -> list[str] | None:
    values = []
    for _ in range(9):
        length, next_pos = _read_varint(data, pos)
        if length is None or length < 0 or length > 4000 or next_pos + length > len(data):
            return None
        try:
            text = data[next_pos:next_pos + length].decode("utf-8")
        except UnicodeDecodeError:
            return None
        if any(ord(ch) < 32 and ch not in "\n\t\r" for ch in text):
            return None
        values.append(text)
        pos = next_pos + length
    return values


def loc_for_key(data: bytes, key: str) -> list[str] | None:
    """Return the nine locale strings for a TLV localization key, if present."""
    kb = key.encode("ascii")
    merged: list[str] | None = None
    start = 0
    while True:
        index = data.find(kb, start)
        if index < 0:
            break
        start = index + 1
        if index == 0 or data[index - 1] != len(kb):
            continue
        values = _valid_loc_entry(data, index + len(kb))
        if values is None or not any(values):
            continue
        if merged is None:
            merged = ["", "", "", "", "", "", "", "", ""]
        for i, text in enumerate(values):
            if text and not merged[i]:
                merged[i] = text
    return merged


# ---------------------------------------------------------------------------
# cMapLimitTable
# ---------------------------------------------------------------------------
def _parse_limit_record(data: bytes, pos: int):
    start = pos
    if pos + MAP_LIMIT_FIXED > len(data):
        raise ValueError("limit record fixed fields out of bounds")
    limit_index = struct.unpack_from("<q", data, pos)[0]
    pos += 8
    limit_type = data[pos]
    pos += 1
    max_charge = struct.unpack_from("<q", data, pos)[0]
    pos += 8
    reset_type = data[pos]
    pos += 1
    provision = struct.unpack_from("<q", data, pos)[0]
    pos += 8
    char_limit = struct.unpack_from("<q", data, pos)[0]
    pos += 8
    if not (
        1 <= limit_index <= 100000
        and limit_type in LIMIT_TYPES
        and 0 <= reset_type <= 3
        and 0 <= max_charge <= 10**12
        and 0 <= provision <= 10**12
        and 0 <= char_limit <= 100000
    ):
        raise ValueError("bad limit record fields")
    name_key, pos = _read_str8_checked(data, pos, allow_empty=False)
    desc_key, pos = _read_str8_checked(data, pos, allow_empty=False)
    if not (KEY_RE.match(name_key) and KEY_RE.match(desc_key)):
        raise ValueError("bad limit name/desc key")
    assets, pos = _read_str8_array(data, pos)
    zone_asset, pos = _read_str8_checked(data, pos)
    drop_assets, pos = _read_str8_array(data, pos)
    if pos + 2 > len(data):
        raise ValueError("limit bools out of bounds")
    time_on, charge_on = data[pos], data[pos + 1]
    pos += 2
    if time_on not in (0, 1) or charge_on not in (0, 1):
        raise ValueError("bad limit bool")
    if any(a and not KEY_RE.match(a) for a in assets + drop_assets + [zone_asset]):
        raise ValueError("bad asset key")
    return {
        "record_start": start,
        "map_limit_index": limit_index,
        "map_limit_type": LIMIT_TYPES[limit_type],
        "max_charge_ms": max_charge,
        "reset_type": RESET_TYPES[reset_type],
        "provision_ms": provision,
        "char_limit_index": char_limit,
        "name_key": name_key,
        "desc_key": desc_key,
        "asset_keys": assets,
        "zone_asset_key": zone_asset,
        "drop_asset_keys": drop_assets,
        "time_on": bool(time_on),
        "charge_on": bool(charge_on),
    }, pos


def _weekly_limits_valid(records: list[dict]) -> bool:
    by_name = {r["name_key"]: r for r in records}
    names = [f"MAP_NAME_WEEKLY_{i:02d}" for i in range(1, 8)]
    if not all(n in by_name for n in names):
        return False
    indices = [by_name[n]["map_limit_index"] for n in names]
    chars = [by_name[n]["char_limit_index"] for n in names]
    if len(set(indices)) != 7 or len(set(chars)) != 7:
        return False
    return all(r["map_limit_type"] == "WEEKLY_LIMIT" for r in records if r["name_key"] in names)


def find_limit_table(data: bytes, lo: int, hi: int):
    # Locate a weekly table record by its MAP_NAME_WEEKLY_01 + MAP_DESC_WEEKLY_01 pair.
    anchors = []
    start = 0
    needle = b"MAP_NAME_WEEKLY_01"
    while True:
        index = data.find(needle, start)
        if index < 0:
            break
        start = index + 1
        if index == 0 or data[index - 1] != len(needle):
            continue
        p = index + len(needle)
        if data[p:p + 1] == bytes([len("MAP_DESC_WEEKLY_01")]) and data[p + 1:p + 1 + 18] == b"MAP_DESC_WEEKLY_01":
            anchors.append(index)
    for anchor in anchors:
        rec_start = anchor - 1 - MAP_LIMIT_FIXED
        if rec_start < 4 or not (lo <= anchor <= hi):
            continue
        try:
            record, _ = _parse_limit_record(data, rec_start)
        except (ValueError, IndexError, struct.error):
            continue
        if record["name_key"] != "MAP_NAME_WEEKLY_01" or record["map_limit_type"] != "WEEKLY_LIMIT":
            continue
        # Try table starts near the record. A valid table starts with a count
        # and parses exactly that many records, including all seven weeklies.
        for table_start in range(max(4, rec_start - 6000), rec_start + 1):
            count = struct.unpack_from("<i", data, table_start)[0]
            if not (7 <= count <= 500):
                continue
            pos = table_start + 4
            records = []
            try:
                for _ in range(count):
                    rec, pos = _parse_limit_record(data, pos)
                    records.append(rec)
            except (ValueError, IndexError, struct.error):
                continue
            offsets = [r["record_start"] for r in records]
            if rec_start not in offsets:
                continue
            if _weekly_limits_valid(records):
                return {
                    "count": count,
                    "records": records,
                    "start": table_start,
                    "records_start": table_start + 4,
                    "end": pos,
                }
    raise RuntimeError("cMapLimitTable with the seven weekly records not found")


# ---------------------------------------------------------------------------
# cMapLimitKeyTable
# ---------------------------------------------------------------------------
def _parse_limit_key_record(data: bytes, pos: int):
    start = pos
    if pos + 16 > len(data):
        raise ValueError("limit key record out of bounds")
    limit_index, limit_key = struct.unpack_from("<qq", data, pos)
    pos += 16
    if not (1 <= limit_index <= 100000 and 1 <= limit_key <= 1000):
        raise ValueError("bad limit key index")
    if pos + 1 + 8 > len(data):
        raise ValueError("limit key require out of bounds")
    require_type = data[pos]
    pos += 1
    if require_type not in REQUIRE_TYPES:
        raise ValueError("bad require type")
    require_value = struct.unpack_from("<q", data, pos)[0]
    pos += 8
    if not (0 <= require_value <= 10**9):
        raise ValueError("bad require value")
    price1, pos = _read_long_array(data, pos)
    if pos + 4 > len(data):
        raise ValueError("price1 value out of bounds")
    price1_value = struct.unpack_from("<i", data, pos)[0]
    pos += 4
    price2, pos = _read_long_array(data, pos)
    if pos + 4 > len(data):
        raise ValueError("price2 value out of bounds")
    price2_value = struct.unpack_from("<i", data, pos)[0]
    pos += 4
    waypoints, pos = _read_long_array(data, pos)
    if pos + 8 + 20 > len(data):
        raise ValueError("limit key flags out of bounds")
    flags = list(data[pos:pos + 8])
    pos += 8
    if any(f not in (0, 1) for f in flags):
        raise ValueError("bad weekday flag")
    open1, keep1, open2, keep2, encourage = struct.unpack_from("<5i", data, pos)
    pos += 20
    if not (0 <= encourage <= 10**9):
        raise ValueError("bad encourage power")
    desc_key, pos = _read_str8_checked(data, pos, allow_empty=False)
    if not KEY_RE.match(desc_key):
        raise ValueError("bad limit key desc")
    if pos >= len(data):
        raise ValueError("limit key drop flag missing")
    drop_on = data[pos]
    pos += 1
    if drop_on not in (0, 1):
        raise ValueError("bad limit key drop flag")
    open_weekdays = [OPEN_FLAG_NAMES[i] for i in range(7) if flags[i]]
    return {
        "record_start": start,
        "map_limit_index": limit_index,
        "map_limit_key": limit_key,
        "require_type": REQUIRE_TYPES[require_type],
        "require_value": require_value,
        "price_item_index_01": price1,
        "price_item_value_01": price1_value,
        "price_item_index_02": price2,
        "price_item_value_02": price2_value,
        "waypoint_index": waypoints,
        "open_weekdays": open_weekdays,
        "use_open_time": bool(flags[7]),
        "open_time_01": open1,
        "keep_hour_01": keep1,
        "open_time_02": open2,
        "keep_hour_02": keep2,
        "encourage_power": encourage,
        "desc_key": desc_key,
        "drop_on": bool(drop_on),
    }, pos


def _weekly_keys_valid(records: list[dict]) -> bool:
    weekly = [r for r in records if r["map_limit_index"] in range(201, 208) and r["map_limit_key"] == 1]
    if len(weekly) != 7:
        return False
    if {r["map_limit_index"] for r in weekly} != set(range(201, 208)):
        return False
    if not all(r["desc_key"].startswith("MAP_NAME_WEEKLY_") for r in weekly):
        return False
    for r in weekly:
        day = (r["map_limit_index"] - 201)
        if r["open_weekdays"] != [OPEN_FLAG_NAMES[day]]:
            return False
    return True


def find_drop_table(data: bytes):
    """Find the cDropTable block and return its rows grouped by drop key."""
    start = 0
    while True:
        anchor = data.find(DROP_ANCHOR, start)
        if anchor < 0:
            break
        start = anchor + 1
        count_pos = anchor + DROP_ANCHOR_COUNT_DELTA
        base = anchor + DROP_ANCHOR_BASE_DELTA
        if count_pos + 4 > len(data):
            continue
        count = struct.unpack_from("<i", data, count_pos)[0]
        if not (100 <= count <= 50000) or base + count * DROP_ROW_STRIDE > len(data):
            continue
        rows_by_key: dict[int, list[dict]] = {}
        ok = True
        for index in range(count):
            pos = base + index * DROP_ROW_STRIDE
            drop_key, sub_key = struct.unpack_from("<qq", data, pos)
            drop_type = struct.unpack_from("<i", data, pos + 16)[0]
            raw_rate = struct.unpack_from("<q", data, pos + 30)[0]
            min_stack, max_stack = struct.unpack_from("<ii", data, pos + 38)
            slots = list(struct.unpack_from("<10q", data, pos + 50))
            items = [item for item in slots if item > 0]
            if not (
                drop_key > 0
                and sub_key > 0
                and drop_type in DROP_TYPES
                and 0 < raw_rate <= 1_000_000
                and 0 <= min_stack <= 100_000
                and 0 <= max_stack <= 100_000
                and 0 < len(items) <= 10
            ):
                ok = False
                break
            rows_by_key.setdefault(drop_key, []).append({
                "drop_key": drop_key,
                "sub_key": sub_key,
                "drop_type": DROP_TYPES[drop_type],
                "raw_rate": raw_rate,
                "min_stack": min_stack,
                "max_stack": max_stack,
                "items": items,
            })
        if not ok:
            continue
        weekly_keys = {6101, 6201, 6301, 6401, 6501, 6601, 6701}
        if not weekly_keys.issubset(rows_by_key):
            continue
        for key, rows in rows_by_key.items():
            rows.sort(key=lambda r: r["sub_key"])
            if [r["sub_key"] for r in rows] != list(range(1, len(rows) + 1)):
                ok = False
                break
        if ok:
            return {"start": count_pos, "records_start": base, "count": count, "rows_by_key": rows_by_key}
    raise RuntimeError("cDropTable with weekly drop keys not found")


def _split_drop_rate(raw_rate: int, item_count: int) -> float:
    value = Decimal(raw_rate) / Decimal(10000) / Decimal(item_count)
    return float(value.quantize(Decimal("0.00001"), rounding=ROUND_HALF_UP))


def _build_drop_pool(rows: list[dict], item_catalog: dict[int, dict]):
    drops_by_item: dict[int, dict] = {}
    order: list[int] = []
    for row in rows:
        rate = _split_drop_rate(row["raw_rate"], len(row["items"]))
        for native_item_id in row["items"]:
            item_id = NATIVE_ITEM_ALIASES.get(native_item_id, native_item_id)
            meta = item_catalog.get(native_item_id)
            if meta is None:
                raise RuntimeError(f"drop item {native_item_id} has no native item catalog entry")
            if item_id not in drops_by_item:
                drops_by_item[item_id] = {
                    "item_id": item_id,
                    "native_item_id": native_item_id,
                    "name_en": meta.get("name_en") or meta.get("name_en_raw") or "",
                    "rate_pct": rate,
                    "min_stack": row["min_stack"],
                    "max_stack": row["max_stack"],
                    "drop_type": row["drop_type"],
                    "category": meta.get("item_category") or "",
                    "item_type": meta.get("item_type") or "",
                }
                order.append(item_id)
            elif rate > drops_by_item[item_id]["rate_pct"]:
                drops_by_item[item_id]["rate_pct"] = rate
    return [drops_by_item[item_id] for item_id in order]


def _locate_table(data: bytes, lo: int, hi: int, count_min: int, count_max: int, parse_one, valid):
    hi = min(hi, len(data) - 4)
    for pos in range(max(4, lo), hi):
        count = struct.unpack_from("<i", data, pos)[0]
        if not (count_min <= count <= count_max):
            continue
        p = pos + 4
        records = []
        try:
            for _ in range(count):
                rec, p = parse_one(data, p)
                records.append(rec)
        except (ValueError, IndexError, struct.error, UnicodeDecodeError):
            continue
        if valid(records):
            return {
                "count": count,
                "records": records,
                "start": pos,
                "records_start": pos + 4,
                "end": p,
            }
    return None


def find_limit_key_table(data: bytes, after: int):
    table = _locate_table(
        data, after, min(len(data), after + 100_000), 5, 500,
        _parse_limit_key_record, _weekly_keys_valid,
    )
    if table is None:
        raise RuntimeError("cMapLimitKeyTable with weekly weekday flags not found")
    return table


# ---------------------------------------------------------------------------
# cCharLimitTable
# ---------------------------------------------------------------------------
def _parse_char_limit_record(data: bytes, pos: int, hero_indexes: set[int]):
    if pos + 20 > len(data):
        raise ValueError("char limit record out of bounds")
    limit_index = struct.unpack_from("<q", data, pos)[0]
    limit_key = struct.unpack_from("<i", data, pos + 8)[0]
    char_index = struct.unpack_from("<q", data, pos + 12)[0]
    if not (1 <= limit_index <= 100000 and 1 <= limit_key <= 10000):
        raise ValueError("bad char limit key")
    if char_index <= 0 or char_index >= 10**15:
        raise ValueError("bad character index")
    if hero_indexes and char_index not in hero_indexes:
        raise ValueError("character index not in K78 hero list")
    return {
        "record_start": pos,
        "char_limit_index": limit_index,
        "slot": limit_key,
        "char_index": char_index,
    }, pos + 20


def _char_limit_records_valid(records: list[dict]) -> bool:
    weekly = [r for r in records if 201 <= r["char_limit_index"] <= 207]
    if not weekly:
        return False
    if {r["char_limit_index"] for r in weekly} != set(range(201, 208)):
        return False
    seen = set()
    for r in records:
        key = (r["char_limit_index"], r["slot"])
        if key in seen:
            return False
        seen.add(key)
    return True


def find_char_limit_table(data: bytes, after: int, hero_indexes: set[int]):
    parser = lambda d, p: _parse_char_limit_record(d, p, hero_indexes)  # noqa: E731
    table = _locate_table(
        data, after, min(len(data), after + 500_000), 7, 5000,
        parser, _char_limit_records_valid,
    )
    if table is None:
        raise RuntimeError("cCharLimitTable with weekly hero slots not found")
    return table


# ---------------------------------------------------------------------------
# Build
# ---------------------------------------------------------------------------
def _ms_to_minutes(value: int) -> int:
    if value <= 0:
        return 0
    return int(round(value / 60000.0))


def _ms_to_hours(value: int) -> float:
    if value <= 0:
        return 0
    return round(value / 3_600_000.0, 2)


def build(
    data: bytes,
    heroes_payload: dict,
    heroes_sha256: str,
    input_sha256: str,
    item_catalog_payload: dict,
    item_catalog_sha256: str,
) -> dict:
    hero_by_index: dict[int, dict] = {}
    for hero in heroes_payload.get("heroes", []):
        raw = hero.get("character_index")
        if raw in (None, ""):
            continue
        try:
            char_index = int(raw)
        except (TypeError, ValueError):
            continue
        if char_index > 0 and char_index not in hero_by_index:
            hero_by_index[char_index] = {
                "id": hero.get("code") or hero.get("id") or "",
                "name": hero.get("name") or "",
            }
    if not hero_by_index:
        raise RuntimeError("K78 hero export has no character_index values")
    hero_indexes = set(hero_by_index)

    limit_table = find_limit_table(data, 0, len(data))
    limit_records_by_name = {
        r["name_key"]: r for r in limit_table["records"] if r["name_key"].startswith("MAP_NAME_WEEKLY_")
    }
    key_table = find_limit_key_table(data, limit_table["end"])
    key_by_limit = {
        r["map_limit_index"]: r for r in key_table["records"]
        if 201 <= r["map_limit_index"] <= 207 and r["map_limit_key"] == 1
    }
    char_table = find_char_limit_table(data, key_table["end"], hero_indexes)
    basic_records = parse_map_basic(data)
    basic_by_world = {r["WORLD_ASSETKEY"]: r for r in basic_records}
    item_catalog: dict[int, dict] = {}
    for item in item_catalog_payload.get("item_reference_catalog", []):
        base = item.get("base")
        if base is not None:
            item_catalog[int(base)] = item
    if not item_catalog:
        raise RuntimeError("native item catalog has no item_reference_catalog entries")
    drop_table = find_drop_table(data)

    days_cfg = []
    for day_key, day_index, world_key, day_loc_key in DAYS:
        idx = day_index
        rec = limit_records_by_name.get(f"MAP_NAME_WEEKLY_{idx:02d}")
        if rec is None:
            raise RuntimeError(f"cMapLimitTable row for weekly day {idx} not found")
        days_cfg.append((day_key, day_index, world_key, day_loc_key, rec))

    wanted_keys = {"UI_WEEKLY_LIMIT_NAME"}
    for day_key, day_index, world_key, day_loc_key, rec in days_cfg:
        wanted_keys.update({rec["name_key"], rec["desc_key"], day_loc_key})
    key_records_for_days = []
    for day_key, day_index, world_key, day_loc_key, rec in days_cfg:
        krec = key_by_limit.get(rec["map_limit_index"])
        if krec is None:
            raise RuntimeError(f"cMapLimitKeyTable row for map limit {rec['map_limit_index']} not found")
        wanted_keys.add(krec["desc_key"])
        basic = basic_by_world.get(world_key)
        if basic is None:
            raise RuntimeError(f"cMapBasicTable row for {world_key} not found")
        wanted_keys.add(basic["MAP_TITLE_STRKEY"])
        key_records_for_days.append(krec)

    loc_cache: dict[str, list[str] | None] = {}

    def english(key: str) -> str:
        if key not in loc_cache:
            loc_cache[key] = loc_for_key(data, key)
        values = loc_cache[key]
        if not values:
            return ""
        picked = english_name({key: values}, key)
        if picked:
            return picked
        for value in values:
            if value.strip():
                return value.strip()
        return ""

    # All seven descriptions name their weekday and the 04:00 open hour.
    open_hours = set()
    for day_key, day_index, world_key, day_loc_key, rec in days_cfg:
        description = english(rec["desc_key"])
        match = OPEN_HOUR_RE.search(description)
        if match:
            open_hours.add(int(match.group(1)))
    if len(open_hours) != 1:
        raise RuntimeError(
            "Expected one weekly dungeon open hour in the MAP_DESC_WEEKLY descriptions, "
            f"found {sorted(open_hours)}"
        )
    open_hour_utc = next(iter(open_hours))
    day_name_template = english("UI_WEEKLY_LIMIT_NAME") or "{0} Dungeon"

    days_out = []
    for (day_key, day_index, world_key, day_loc_key, rec), krec in zip(days_cfg, key_records_for_days):
        basic = basic_by_world[world_key]
        day_name = english(day_loc_key) or day_key.title()
        hall_name = english(rec["name_key"])
        map_name = english(basic["MAP_TITLE_STRKEY"])
        description = english(rec["desc_key"])
        stage_text = english(krec["desc_key"])
        heroes = []
        for crow in sorted(
            (r for r in char_table["records"] if r["char_limit_index"] == rec["char_limit_index"]),
            key=lambda r: (r["slot"], r["char_index"]),
        ):
            hero = hero_by_index.get(crow["char_index"])
            if hero is None:
                raise RuntimeError(
                    f"CHAR_INDEX {crow['char_index']} for {day_name} has no K78 hero"
                )
            heroes.append({
                "slot": crow["slot"],
                "character_index": crow["char_index"],
                "id": hero["id"],
                "name": hero["name"],
            })
        if not heroes:
            raise RuntimeError(f"no cCharLimitTable heroes for {day_name}")
        if not hall_name or not map_name or not description:
            raise RuntimeError(f"missing localization text for {day_name}")
        req_type = krec["require_type"]
        req_value = krec["require_value"]
        drop_index = basic["MAP_INDEX"]
        drop_rows = drop_table["rows_by_key"].get(drop_index)
        if not drop_rows:
            raise RuntimeError(f"cDropTable has no rows for {day_name} map index {drop_index}")
        raw_drop_pool = _build_drop_pool(drop_rows, item_catalog)
        if not raw_drop_pool:
            raise RuntimeError(f"cDropTable drop index {drop_index} has no items")
        # The day pools also hold shared Monster Piece (codex) rows for monsters
        # from other regions. They are not drops for this hall, so keep only
        # the hall's own drops (Vis, Crystal and the day's Hero Piece RandomBox).
        drop_pool = [d for d in raw_drop_pool if d["category"] != "Monster Piece"]
        excluded_piece_count = len(raw_drop_pool) - len(drop_pool)
        if not drop_pool:
            raise RuntimeError(f"cDropTable drop index {drop_index} has no hall drops after excluding Monster Pieces")
        piece_items = [d for d in drop_pool if d["category"] == "Monster Piece"]
        equipment_items = [d for d in drop_pool if d["item_type"] == "Equipment"]
        special_items = [d["name_en"] for d in drop_pool if d["category"] != "Monster Piece"]
        days_out.append({
            "day_index": day_index,
            "day_key": day_key,
            "day_name": day_name,
            "dungeon_label": day_name_template.replace("{0}", day_name),
            "hall_name": hall_name,
            "name_key": rec["name_key"],
            "description": description,
            "stage_key": krec["desc_key"],
            "stage_text": stage_text,
            "world_key": world_key,
            "map_index": basic["MAP_INDEX"],
            "map_title_key": basic["MAP_TITLE_STRKEY"],
            "map_name": map_name,
            "map_limit_index": rec["map_limit_index"],
            "map_limit_key": krec["map_limit_key"],
            "map_limit_type": rec["map_limit_type"],
            "char_limit_index": rec["char_limit_index"],
            "open_weekdays": krec["open_weekdays"],
            "open_hour_utc": open_hour_utc,
            "require_type": req_type,
            "require_value": req_value,
            "req_family_level": req_value if req_type == "FAMILY_LEVEL" else None,
            "req_battle_power": req_value if req_type == "BATTLE_POWER" else None,
            "req_quest_index": req_value if req_type == "QUEST" else None,
            "encourage_power": krec["encourage_power"],
            "waypoint_index": next((w for w in krec["waypoint_index"] if w > 0), None),
            "map_limit_asset_keys": rec["asset_keys"],
            "map_limit_zone_asset_key": rec["zone_asset_key"],
            "time_on": rec["time_on"],
            "charge_on": rec["charge_on"],
            "max_charge_ms": rec["max_charge_ms"],
            "max_reserve_hours": _ms_to_hours(rec["max_charge_ms"]),
            "reset_type": rec["reset_type"],
            "provision_ms": rec["provision_ms"],
            "free_minutes_per_week": _ms_to_minutes(rec["provision_ms"]),
            "use_open_time": krec["use_open_time"],
            "open_time_01": krec["open_time_01"],
            "keep_hour_01": krec["keep_hour_01"],
            "open_time_02": krec["open_time_02"],
            "keep_hour_02": krec["keep_hour_02"],
            "heroes": heroes,
            "hero_count": len(heroes),
            "drop_index": drop_index,
            "drops": [
                {
                    "item_id": d["item_id"],
                    "native_item_id": d["native_item_id"],
                    "rate_pct": d["rate_pct"],
                    "min_stack": d["min_stack"],
                    "max_stack": d["max_stack"],
                    "drop_type": d["drop_type"],
                }
                for d in drop_pool
            ],
            "drop_summary": {
                "rows": len(drop_rows),
                "unique_items": len(drop_pool),
                "monster_piece_items": len(piece_items),
                "excluded_monster_piece_items": excluded_piece_count,
                "equipment_items": len(equipment_items),
                "special_items": special_items,
            },
        })

    heroes_total = sum(d["hero_count"] for d in days_out)
    distinct_heroes = len({h["id"] for d in days_out for h in d["heroes"]})
    drop_items: dict[str, dict] = {}
    for day in days_out:
        for drop in day["drops"]:
            key = str(drop["item_id"])
            if key in drop_items:
                continue
            meta = item_catalog.get(drop["native_item_id"], {})
            drop_items[key] = {
                "name_en": meta.get("name_en") or meta.get("name_en_raw") or "",
                "type": meta.get("item_type") or "Etc",
                "category": meta.get("item_category") or "",
                "rarity": meta.get("item_grade") or "Normal",
            }
    family_levels = {d["req_family_level"] for d in days_out if d["req_family_level"] is not None}
    battle_powers = {d["encourage_power"] for d in days_out}
    summary = {
        "days": len(days_out),
        "heroes_listed": heroes_total,
        "distinct_heroes": distinct_heroes,
        "open_hour_utc": open_hour_utc,
        "family_level": next(iter(family_levels)) if len(family_levels) == 1 else None,
        "encourage_power": next(iter(battle_powers)) if len(battle_powers) == 1 else None,
        "free_minutes_per_week": days_out[0]["free_minutes_per_week"],
        "max_reserve_hours": days_out[0]["max_reserve_hours"],
        "map_limits_with_open_day": sum(1 for d in days_out if d["open_weekdays"]),
        "heroes_per_day": {d["day_name"]: d["hero_count"] for d in days_out},
        "drop_rows_total": sum(d["drop_summary"]["rows"] for d in days_out),
        "drop_unique_items_total": len(drop_items),
        "drop_excluded_monster_piece_items": sum(d["drop_summary"]["excluded_monster_piece_items"] for d in days_out),
        "drop_monster_piece_days": [d["day_key"] for d in days_out if d["drop_summary"]["monster_piece_items"] > 0],
        "drop_no_monster_piece_days": [d["day_key"] for d in days_out if d["drop_summary"]["monster_piece_items"] == 0],
        "drop_equipment_items": sum(d["drop_summary"]["equipment_items"] for d in days_out),
    }
    drop_check = {
        "method": (
            "Every weekly monster's cMonsterBasicTable Drop_Index equals its hall MAP_INDEX (6101..6701). "
            "The builder reads cDropTable rows for those seven drop indices from PatchTable_latest.bin and "
            "splits each multi-item row rate by its nonzero item slot count (legacy CSV formula, HALF_UP 5 decimals)."
        ),
        "monster_pieces": (
            "The raw cDropTable day pools also contain shared Monster Piece (codex) rows for MON, TUE, WED, THU, SAT and SUN "
            "(Friday's drop index 6501 has none). These rows are codex entries for monsters from other regions and do not "
            "belong to the halls, so the builder excludes them from every hall's drops and drop_items."
        ),
        "other_drops": (
            "Each hall's drops are Vis, Crystal and one Hero Piece RandomBox per day. "
            "They contain no equipment drops, no Magic Mineral Ore and no other items from the old CSV lists. "
            "The UI replaces the old CSV drop lists for weekly monsters with these native hall drops."
        ),
    }
    rules = {
        "day_order": "Monday..Sunday from cMapLimitKeyTable MON_OPEN..SUN_OPEN (one open day per weekly limit index).",
        "open_hour_utc": (
            "cMapLimitTable description keys MAP_DESC_WEEKLY_01..07 say 'from 04 o'clock on <weekday>'. "
            "The in-game schedule text marks this time as UTC; open_hour_utc is parsed from the descriptions."
        ),
        "game_day": (
            "Game day = weekday of (UTC time - open_hour_utc hours). The weekly dungeon day changes "
            "at open_hour_utc UTC, so 04:00 UTC Monday starts the Monday dungeon."
        ),
        "heroes": (
            "Allowed heroes are cCharLimitTable rows for the day's CHAR_LIMIT_INDEX, in CHAR_LIMIT_KEY "
            "(slot) order. CHAR_INDEX joins to K78 character_index."
        ),
        "requirements": (
            "cMapLimitKeyTable REQUIRE_TYPE 1=BATTLE_POWER, 2=FAMILY_LEVEL, 3=QUEST; ENCOURAGE_POWER is "
            "shown as the recommended Battle Power."
        ),
        "time_charge": (
            "RESOURCE_RESET_PROVISION_VALUE is the free weekly time in milliseconds; MAX_CHARGE_VALUE is "
            "the reserve cap in milliseconds."
        ),
        "drops": (
            "Each hall's drop pool is cDropTable for drop index = hall MAP_INDEX, with shared Monster Piece (codex) rows "
            "removed. Multi-item rows match the legacy CSV rate split; Vis native ID 102 displays as dataset item ID 101."
        ),
    }
    return {
        "schema": SCHEMA,
        "description": (
            "Hero Trials weekly dungeon for all seven weekdays: hall name, map world key, description, "
            "open weekday flags, entry requirement, recommended power, time charge, allowed heroes and "
            "native cDropTable hall drop pool per hall (shared Monster Piece rows excluded)."
        ),
        "source": {
            "input": "PatchTable_latest.bin",
            "input_sha256": input_sha256,
            "heroes": "data/research/k78_hero_pipeline/outputs/k78_heroes.json",
            "heroes_sha256": heroes_sha256,
            "item_catalog": "data/research/native_drop_pipeline/native_drop_records.json",
            "item_catalog_sha256": item_catalog_sha256,
            "native_tables": [
                "cMapLimitTable",
                "cMapLimitKeyTable",
                "cCharLimitTable",
                "cMapBasicTable",
                "cDropTable",
            ],
            "decompiled_schemas": (
                "assetdump/AssetRipper_export_20261223_144226/Scripts/Assembly-CSharp/GEM/"
                "cMapLimitTable.cs, cMapLimitKeyTable.cs, cCharLimitTable.cs, cMapBasicTable.cs, cDropTable.cs"
            ),
        },
        "open_hour_utc": open_hour_utc,
        "rules": rules,
        "drop_check": drop_check,
        "summary": summary,
        "drop_items": drop_items,
        "days": days_out,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    ap.add_argument("--heroes", type=Path, default=DEFAULT_HEROES)
    ap.add_argument("--item-catalog", type=Path, default=DEFAULT_ITEM_CATALOG)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = ap.parse_args()
    data = args.input.read_bytes()
    heroes_payload = json.loads(args.heroes.read_text(encoding="utf-8"))
    item_catalog_payload = json.loads(args.item_catalog.read_text(encoding="utf-8"))
    result = build(
        data,
        heroes_payload,
        _sha256(args.heroes),
        _sha256(args.input),
        item_catalog_payload,
        _sha256(args.item_catalog),
    )
    args.out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    s = result["summary"]
    print(
        f"Wrote {args.out} ({len(result['days'])} days, {s['heroes_listed']} hero slots, "
        f"open hour {s['open_hour_utc']}:00 UTC)"
    )


if __name__ == "__main__":
    main()
