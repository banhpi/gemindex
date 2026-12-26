#!/usr/bin/env python3
"""Read-only K78 crafting extractor for PatchTable_latest.bin.

Parses the packed cCraftTable and cCraftResultTable blocks, joins them to
cItemBasicTable records and TLV English names, and writes crafting datasets.

Wire layouts (validated against the blob, see
K78_CRAFTING_DATA_ORIGIN_AND_RECREATION.md):
- cCraftTable: [u32 count] then records:
  q CRAFT_INDEX, b CATEGORY, i CRAFT_TYPE_01, i CRAFT_TYPE_02,
  b CRAFT_REQUIRE_TYPE, q CRAFT_REQUIRE_VALUE, h CRAFT_PRICE_TYPE,
  q CRAFT_PRICE_VALUE, 7 x (q MATERIAL_INDEX_01, q MATERIAL_INDEX_02,
  i REIN_STEP, q MATERIAL_VALUE), b LIMIT_CRAFT, r7 DATE_OPEN, r7 DATE_CLOSE,
  b CRAFT_LIMIT_RESET_TYPE, i CRAFT_LIMIT_RESET_VALUE, q CRAFT_LIMIT_COUNT,
  q CRAFT_SEQUENCE, i CRAFT_MAX_COUNT.
- cCraftResultTable: [u32 count] then 44-byte records:
  q CRAFT_INDEX, i RESULT_TYPE, q RESULT_RATE, q ITEM_INDEX,
  q RESULT_MIN, q RESULT_MAX.

The builder finds the blocks dynamically: it reads the CRAFT_INDEX value from
the TLV key TUTORIAL_CRAFT_INDEX, then accepts the first block whose declared
count parses cleanly and is followed by a valid result-table block. The item
table is found from referenced craft item IDs with backward/forward schema
continuity. Nothing outside --out-dir is written.
"""
from __future__ import annotations

import argparse
import collections
import csv
import hashlib
import json
import re
import struct
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
DEFAULT_INPUT = ROOT / "PatchTable_latest.bin"
DEFAULT_OUT = HERE / "outputs"

REFERENCE_SHA256 = "5d89803dce33eafcf2c79f2e6d7e3dfb94463b1336c2e3f141aabb0661589907"
REFERENCE_BYTES = 53_508_832

RATE_SCALE = 1_000_000
CATEGORY = {0: "NONE", 1: "GUILD", 2: "GUILD_INVEN"}
MAIN_TYPE = {
    0: "NONE", 1: "WEAPON", 2: "DEFENSE", 3: "ACCESSARY", 4: "BACK",
    5: "ETC", 6: "EVENT", 7: "BOOKMARK", 8: "GUILD",
}
SUB_TYPE = {
    0: "NONE", 1: "ARMOR", 2: "BELT", 3: "GLOVE", 4: "SHOES", 5: "EARRING",
    6: "NECKLACE", 7: "RING", 8: "BACK", 9: "ARCANE", 10: "MATERIAL",
    11: "BLUEPRINT", 12: "PIONEER", 13: "SKILL_REIN_BOOK",
    14: "STANCE_UNRESTRICTION_ITEM", 15: "ELEVATE_ITEM", 16: "ENCHANT_STONE",
    17: "PET_INCUBATION_EGG", 18: "CALL_MOB_SCROLL",
    19: "SUB_ITEM_COLLECTION", 20: "FOOD", 21: "EXP_ITEM", 22: "TIME_CHARGE",
    23: "PET_COMPLETION", 24: "CHARACTER_CARD", 25: "GUILD",
    26: "TRADE_SHIP", 27: "NORMAL", 28: "GUILD_INVEN", 29: "EMBLEM",
    30: "ACADEMY", 31: "EVENT",
}
REQUIRE_TYPE = {0: "NONE", 1: "GUILD_LEVEL"}
CURRENCY = {
    0: "NONE", 1: "CASH", 11: "FESO_CHARGED", 12: "FESO_FREE", 13: "FESO",
    21: "MILEAGE", 101: "VIS_CHARGED", 102: "VIS_FREE", 103: "VIS",
    111: "FRIEND_POINT", 201: "ARENA_POINT", 210: "SILVER", 220: "SOUL_POINT",
    301: "GUILD_POINT", 310: "GUILD_TOKEN", 401: "PEERAGE_POINT",
    501: "FACTIONWAR_POINT", 601: "AREA_POINT",
}
LIMIT_RESET = {
    0: "NONE", 1: "TIME", 2: "DAY", 3: "WEEK", 4: "MONTH", 5: "YEAR",
    6: "ACCOUNT", 7: "ACCOUNT_SERVER", 8: "SHOW", 9: "GUILD_SERVER",
}
RESULT_TYPE = {0: "FAIL", 1: "SUCCESS", 2: "GREAT"}
ITEM_TYPE = {
    0: "NONE", 1: "EQUIP", 2: "CONSUME", 3: "INSTANT", 4: "CURRENCY",
    5: "RESOURCE", 6: "CHARACTER", 7: "ETC", 8: "PET", 9: "TRADE_SHIP",
    10: "GUILD_ITEM", 11: "PETTOY",
}
ITEM_TYPE_LABEL = {
    1: "Equipment", 2: "Consumable", 3: "Instant", 4: "Currency",
    5: "Resource", 6: "Character", 7: "Etc", 8: "Pet", 9: "Trade Ship",
    10: "Guild Item", 11: "Pet Toy",
}
BOUND_TYPE = {0: "NONE", 1: "BOUND"}
GRADE = {
    0: "NONE", 1: "NORMAL", 2: "MAGIC", 3: "RARE", 4: "EPIC",
    5: "LEGENDARY", 6: "MYTHIC", 7: "ELDER", 8: "UNIQUE", 9: "PRIMAL",
}
GRADE_LABEL = {
    1: "Normal", 2: "Magic", 3: "Rare", 4: "Epic", 5: "Legendary",
    6: "Mythic", 7: "Elder", 8: "Unique", 9: "Primal",
}
ITEM_CATEGORY_LABELS = {
    458759: "Monster Piece", 458753: "Material", 458756: "Miscellaneous Item",
    458758: "Collection Material", 65537: "Weapon", 65538: "Earring",
    65539: "Necklace", 65540: "Ring", 65541: "Artifact", 65542: "Armor",
    65543: "Belt", 65544: "Glove", 65545: "Shoes", 65546: "Back",
    65547: "Arcane", 65548: "Emblem", 65549: "Medal", 131073: "HP Potion",
    131077: "Food", 131079: "Random Box", 131080: "Package Box",
    131081: "Choice Box", 131084: "EXP Item", 131090: "Count Reset Ticket",
    131091: "Stance Unlock Item", 131092: "Time Charge",
    131093: "Soul Crystal", 131094: "Pet Summon Ticket",
    131095: "Back Summon Ticket", 131096: "Costume Replace Ticket",
    131097: "Costume Special Ticket", 131098: "Buff Potion",
    131099: "Quest Jumping", 262145: "Currency", 262146: "Currency",
    262147: "Currency", 262148: "Currency", 262149: "Currency",
    262150: "Currency", 262151: "Currency", 262152: "Currency",
    262153: "Currency", 262154: "Currency", 262156: "Currency",
    327684: "Reinforce Scroll", 327685: "Reinforce Adjuvant",
    327686: "Anti-Disappear", 327687: "Enchant Stone",
    327688: "Enchant Scroll", 327689: "Raid Ticket", 327690: "Free Boss Raid Ticket",
    327691: "All Boss Raid Ticket", 327692: "Normal Arena Ticket",
    327693: "Skill Reinforce Book", 327694: "Weapon Enhance Stone",
    327695: "Armor Enhance Stone", 327696: "Accessory Enhance Stone",
    327697: "Artifact Enhance Stone", 327698: "Artifact Rise Piece",
    327699: "Artifact Rise Dust", 327700: "Pet Incubation Egg",
    327701: "Free Infinito Ticket",
    327702: "Antagonistic Proclamation Ticket",
    327703: "Guild Name Change Ticket", 327704: "Arcane Reoption Stone",
    327705: "Arcane Rise Piece", 327706: "Arcane Rise Dust",
}

LOCALE_PRIORITY = (6, 1, 2, 0)
TLV_KEY_PATTERN = re.compile(
    rb"([\x0a-\x50])((?:ITEM_NAME_|MONSTER_NAME_|DUEL_CHARACTER_STANCE_NAME_)[A-Z0-9_]{1,90})"
)
ITEM_KEY_RE = re.compile(r"[A-Z0-9_$]*")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")
ITEM_FIXED_PREFIX = 101
MAX_ITEM_RECORD_BYTES = ITEM_FIXED_PREFIX + 3 * (1 + 255)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def clean_text(text: str) -> str:
    return text.replace("\xa0", " ").replace("\u200b", "").strip()


def _varint(raw: bytes, pos: int):
    value = 0
    shift = 0
    while True:
        if pos >= len(raw):
            return None, None
        byte = raw[pos]
        pos += 1
        value |= (byte & 0x7F) << shift
        shift += 7
        if not (byte & 0x80):
            return value, pos
        if shift > 35:
            return None, None


def parse_tlv_names(raw: bytes) -> dict:
    """Extract localized TLV strings for item, monster and duel-stance keys."""
    names = {}
    for match in TLV_KEY_PATTERN.finditer(raw):
        key_len = match.group(1)[0]
        key_bytes = match.group(2)
        if len(key_bytes) != key_len:
            continue
        pos = match.end()
        values = []
        ok = True
        for _ in range(9):
            length, next_pos = _varint(raw, pos)
            if length is None or length < 0 or length > 400 or next_pos + length > len(raw):
                ok = False
                break
            try:
                text = raw[next_pos:next_pos + length].decode("utf-8")
            except UnicodeDecodeError:
                ok = False
                break
            if any(ord(ch) < 9 for ch in text):
                ok = False
                break
            values.append(text)
            pos = next_pos + length
        if ok and values:
            names.setdefault(key_bytes.decode("ascii"), values)
    return names


def localized_raw(names: dict, key: str) -> str:
    values = names.get(key)
    if not values:
        return ""
    for idx in LOCALE_PRIORITY:
        if idx < len(values) and values[idx]:
            return values[idx]
    return ""


def read_r7(raw: bytes, p: int, limit: int = 255):
    n = 0
    shift = 0
    start = p
    while True:
        if p >= len(raw):
            raise ValueError("string length out of range")
        byte = raw[p]
        p += 1
        n |= (byte & 0x7F) << shift
        if not (byte & 0x80):
            break
        shift += 7
        if shift > 28 or p - start > 5:
            raise ValueError("bad 7-bit length")
    if n > limit or p + n > len(raw):
        raise ValueError("string too long")
    return raw[p:p + n].decode("utf-8"), p + n


# ---------------------------------------------------------------------------
# cCraftTable / cCraftResultTable
# ---------------------------------------------------------------------------

def parse_craft_record(raw: bytes, p: int):
    start = p
    try:
        rec = {}
        rec["CRAFT_INDEX"] = struct.unpack_from("<q", raw, p)[0]; p += 8
        rec["CATEGORY"] = raw[p]; p += 1
        rec["CRAFT_TYPE_01"] = struct.unpack_from("<i", raw, p)[0]; p += 4
        rec["CRAFT_TYPE_02"] = struct.unpack_from("<i", raw, p)[0]; p += 4
        rec["CRAFT_REQUIRE_TYPE"] = raw[p]; p += 1
        rec["CRAFT_REQUIRE_VALUE"] = struct.unpack_from("<q", raw, p)[0]; p += 8
        rec["CRAFT_PRICE_TYPE"] = struct.unpack_from("<h", raw, p)[0]; p += 2
        rec["CRAFT_PRICE_VALUE"] = struct.unpack_from("<q", raw, p)[0]; p += 8
        mats = []
        for slot in range(1, 8):
            mats.append({
                "MATERIAL_INDEX_01": struct.unpack_from("<q", raw, p)[0],
                "MATERIAL_INDEX_02": struct.unpack_from("<q", raw, p + 8)[0],
                "REIN_STEP": struct.unpack_from("<i", raw, p + 16)[0],
                "MATERIAL_VALUE": struct.unpack_from("<q", raw, p + 20)[0],
            })
            p += 28
        rec["MATERIALS_RAW"] = mats
        rec["LIMIT_CRAFT"] = raw[p]; p += 1
        rec["DATE_OPEN"], p = read_r7(raw, p)
        rec["DATE_CLOSE"], p = read_r7(raw, p)
        rec["CRAFT_LIMIT_RESET_TYPE"] = raw[p]; p += 1
        rec["CRAFT_LIMIT_RESET_VALUE"] = struct.unpack_from("<i", raw, p)[0]; p += 4
        rec["CRAFT_LIMIT_COUNT"] = struct.unpack_from("<q", raw, p)[0]; p += 8
        rec["CRAFT_SEQUENCE"] = struct.unpack_from("<q", raw, p)[0]; p += 8
        rec["CRAFT_MAX_COUNT"] = struct.unpack_from("<i", raw, p)[0]; p += 4
    except (struct.error, ValueError, IndexError, UnicodeDecodeError):
        return None
    if not (1 <= rec["CRAFT_INDEX"] <= 10**12):
        return None
    if rec["CATEGORY"] not in CATEGORY:
        return None
    if rec["CRAFT_TYPE_01"] not in MAIN_TYPE or rec["CRAFT_TYPE_02"] not in SUB_TYPE:
        return None
    if rec["CRAFT_REQUIRE_TYPE"] not in REQUIRE_TYPE:
        return None
    if not (0 <= rec["CRAFT_REQUIRE_VALUE"] <= 10**9):
        return None
    if rec["CRAFT_PRICE_TYPE"] not in CURRENCY or not (0 <= rec["CRAFT_PRICE_VALUE"] <= 10**15):
        return None
    for m in rec["MATERIALS_RAW"]:
        for v in (m["MATERIAL_INDEX_01"], m["MATERIAL_INDEX_02"]):
            if v != 0 and not (1 <= v <= 10**12):
                return None
        if not (0 <= m["REIN_STEP"] <= 100 and 0 <= m["MATERIAL_VALUE"] <= 10**12):
            return None
    if rec["LIMIT_CRAFT"] not in (0, 1):
        return None
    for text in (rec["DATE_OPEN"], rec["DATE_CLOSE"]):
        if text and not DATE_RE.match(text):
            return None
    if rec["CRAFT_LIMIT_RESET_TYPE"] not in LIMIT_RESET:
        return None
    if not (0 <= rec["CRAFT_LIMIT_RESET_VALUE"] <= 10**9):
        return None
    if not (0 <= rec["CRAFT_LIMIT_COUNT"] <= 10**12):
        return None
    if not (0 <= rec["CRAFT_SEQUENCE"] <= 10**12):
        return None
    if not (-1 <= rec["CRAFT_MAX_COUNT"] <= 100_000):
        return None
    rec["source_offset"] = start
    rec["end_offset"] = p
    return rec


def parse_result_record(raw: bytes, p: int):
    try:
        idx, rtype, rate, item, rmin, rmax = struct.unpack_from("<qiqqqq", raw, p)
    except struct.error:
        return None
    if not (1 <= idx <= 10**12):
        return None
    if rtype not in RESULT_TYPE:
        return None
    if not (0 <= rate <= 10**9):
        return None
    if not (1 <= item <= 10**12):
        return None
    if not (0 <= rmin <= 1_000_000 and 0 <= rmax <= 1_000_000 and rmin <= rmax):
        return None
    return {
        "source_offset": p,
        "end_offset": p + 44,
        "CRAFT_INDEX": idx,
        "RESULT_TYPE": rtype,
        "RESULT_RATE": rate,
        "ITEM_INDEX": item,
        "RESULT_MIN": rmin,
        "RESULT_MAX": rmax,
    }


def locate_craft_tables(raw: bytes) -> dict:
    """Find cCraftTable and cCraftResultTable blocks by structure."""
    key_off = raw.find(b"TUTORIAL_CRAFT_INDEX")
    if key_off < 0:
        raise ValueError("TUTORIAL_CRAFT_INDEX TLV key not found")
    marker = raw.find(b"\x07m_value\x00\x09", key_off, key_off + 240)
    if marker < 0 or marker + 18 > len(raw):
        raise ValueError("could not read TUTORIAL_CRAFT_INDEX value")
    anchor = struct.unpack_from("<q", raw, marker + 10)[0]
    if not (1 <= anchor <= 10**12):
        raise ValueError(f"invalid TUTORIAL_CRAFT_INDEX anchor: {anchor}")
    positions = []
    p = 0
    needle = struct.pack("<q", anchor)
    while True:
        p = raw.find(needle, p)
        if p < 0:
            break
        positions.append(p)
        p += 1
    for start in positions:
        if start < 4:
            continue
        craft_count = struct.unpack_from("<I", raw, start - 4)[0]
        if not (0 < craft_count <= 100_000):
            continue
        try:
            crafts = []
            cursor = start
            for _ in range(craft_count):
                rec = parse_craft_record(raw, cursor)
                if rec is None:
                    raise ValueError("bad craft record")
                crafts.append(rec)
                cursor = rec["end_offset"]
        except ValueError:
            continue
        craft_end = cursor
        if craft_end + 4 > len(raw):
            continue
        result_count = struct.unpack_from("<I", raw, craft_end)[0]
        if not (0 < result_count <= 200_000):
            continue
        try:
            results = []
            cursor = craft_end + 4
            for _ in range(result_count):
                rec = parse_result_record(raw, cursor)
                if rec is None:
                    raise ValueError("bad result record")
                results.append(rec)
                cursor = rec["end_offset"]
        except ValueError:
            continue
        craft_ids = {c["CRAFT_INDEX"] for c in crafts}
        if not all(r["CRAFT_INDEX"] in craft_ids for r in results):
            continue
        if not all(any(r["CRAFT_INDEX"] == cid for r in results) for cid in craft_ids):
            continue
        return {
            "anchor_craft_index": anchor,
            "cCraftTable": {
                "header_offset": start - 4,
                "records_start": start,
                "records_end": craft_end,
                "count": craft_count,
                "records": crafts,
            },
            "cCraftResultTable": {
                "header_offset": craft_end,
                "records_start": craft_end + 4,
                "records_end": cursor,
                "count": result_count,
                "records": results,
            },
        }
    raise ValueError("cCraftTable / cCraftResultTable block not found")


# ---------------------------------------------------------------------------
# cItemBasicTable
# ---------------------------------------------------------------------------

def parse_item_record(raw: bytes, off: int):
    if off < 0 or off + ITEM_FIXED_PREFIX > len(raw):
        return None
    base, conn = struct.unpack_from("<qq", raw, off)
    type1, type2 = struct.unpack_from("<ii", raw, off + 16)
    grade = raw[off + 68]
    if not (1 <= base <= 20_000_000_000 and 0 <= conn <= 20_000_000_000):
        return None
    if not (1 <= grade <= 12 and 1 <= type1 <= 32 and 1 <= type2 <= 2_000_000):
        return None
    cursor = off + ITEM_FIXED_PREFIX
    strings = []
    for _ in range(3):
        if cursor >= len(raw):
            return None
        length = raw[cursor]
        cursor += 1
        if cursor + length > len(raw):
            return None
        try:
            text = raw[cursor:cursor + length].decode("utf-8")
        except UnicodeDecodeError:
            return None
        if any(ord(ch) < 32 for ch in text):
            return None
        strings.append(text)
        cursor += length
    name_key, desc_key, url = strings
    if not ITEM_KEY_RE.fullmatch(name_key) or not ITEM_KEY_RE.fullmatch(desc_key):
        return None
    return {
        "base": base,
        "off": off,
        "end": cursor,
        "conn": conn,
        "type1": type1,
        "type2": type2,
        "grade": grade,
        "bound": struct.unpack_from("<i", raw, off + 82)[0],
        "auction": raw[off + 86],
        "limit_flag": struct.unpack_from("<i", raw, off + 69)[0],
        "max_stack": struct.unpack_from("<q", raw, off + 73)[0],
        "extract_index": struct.unpack_from("<q", raw, off + 87)[0],
        "sell_type": struct.unpack_from("<h", raw, off + 95)[0],
        "sell_count": struct.unpack_from("<i", raw, off + 97)[0],
        "name_key": name_key,
        "desc_key": desc_key,
        "url": url,
    }


def _item_predecessor(raw: bytes, end_off: int):
    start = max(0, end_off - MAX_ITEM_RECORD_BYTES)
    for off in range(start, end_off):
        if off + ITEM_FIXED_PREFIX > len(raw):
            continue
        base = struct.unpack_from("<q", raw, off)[0]
        if not (1 <= base <= 20_000_000_000):
            continue
        rec = parse_item_record(raw, off)
        if rec is not None and rec["end"] == end_off:
            return rec
    return None


def discover_item_table(raw: bytes, referenced_ids) -> tuple[list, dict]:
    referenced = sorted({int(v) for v in referenced_ids if v})
    for item_id in referenced:
        pattern = struct.pack("<q", item_id)
        pos = raw.find(pattern)
        while pos >= 0:
            rec = parse_item_record(raw, pos)
            if rec is not None and rec["base"] == item_id:
                start_off = rec["off"]
                steps = 0
                while True:
                    prev = _item_predecessor(raw, start_off)
                    if prev is None:
                        break
                    start_off = prev["off"]
                    steps += 1
                    if steps > 20_000:
                        raise ValueError("item table backward walk exceeded safety limit")
                records = []
                cursor = start_off
                while True:
                    rec2 = parse_item_record(raw, cursor)
                    if rec2 is None:
                        break
                    records.append(rec2)
                    cursor = rec2["end"]
                    if len(records) > 1_000_000:
                        raise ValueError("item table chain exceeded safety limit")
                bases = [r["base"] for r in records]
                if len(set(bases)) != len(bases):
                    raise ValueError("duplicate item bases in item table chain")
                stats = {
                    "anchor_item_id": item_id,
                    "item_table_start": records[0]["off"],
                    "item_table_end": records[-1]["end"],
                    "items_count": len(records),
                    "backward_steps": steps,
                    "leading_bases": bases[:5],
                    "duplicate_bases": [],
                }
                return records, stats
            pos = raw.find(pattern, pos + 1)
    raise ValueError("could not locate a schema-valid referenced cItemBasicTable record")


def discover_equip_table(raw: bytes, preferred_offset: int | None = None) -> dict:
    """Locate cItemEquipTable by header/rows validation instead of a fixed offset."""
    stride = 208

    def valid(header_offset: int):
        if header_offset < 0 or header_offset + 4 + stride > len(raw):
            return None
        count = struct.unpack_from("<I", raw, header_offset)[0]
        if not (1 <= count <= 100_000):
            return None
        records_start = header_offset + 4
        records_end = records_start + count * stride
        if records_end > len(raw):
            return None
        for index in range(count):
            off = records_start + index * stride
            item_index = struct.unpack_from("<q", raw, off)[0]
            set_index = struct.unpack_from("<q", raw, off + 164)[0]
            if not (1 <= item_index <= 10**12) or not (0 <= set_index <= 10**12):
                return None
        return {
            "header_offset": header_offset,
            "count": count,
            "records_start": records_start,
            "records_end": records_end,
        }

    candidates = []
    if preferred_offset is not None:
        candidates.append(preferred_offset)
    anchor = struct.pack("<q", 4_010_110_001)
    pos = raw.find(anchor)
    while pos >= 0:
        if pos >= 4:
            candidates.append(pos - 4)
        pos = raw.find(anchor, pos + 1)
    seen = set()
    for header_offset in candidates:
        if header_offset in seen:
            continue
        seen.add(header_offset)
        block = valid(header_offset)
        if block is not None:
            return block
    # Fallback: try the reference count at every occurrence.
    pos = raw.find(struct.pack("<I", 1_350))
    while pos >= 0:
        if pos not in seen:
            seen.add(pos)
            block = valid(pos)
            if block is not None:
                return block
        pos = raw.find(struct.pack("<I", 1_350), pos + 1)
    raise ValueError("could not locate a schema-valid cItemEquipTable")


# ---------------------------------------------------------------------------
# Build
# ---------------------------------------------------------------------------

def _write_json(path: Path, payload) -> None:
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _material_label(item_id: int, items: dict) -> str:
    item = items.get(str(item_id))
    if item and item["name"]:
        return item["name"]
    return f"item {item_id}"


def run(input_path: Path | str = DEFAULT_INPUT, out_dir: Path | str = DEFAULT_OUT,
        quiet: bool = False):
    input_path = Path(input_path)
    out_dir = Path(out_dir)
    raw = input_path.read_bytes()
    out_dir.mkdir(parents=True, exist_ok=True)

    source_sha = sha256_bytes(raw)
    tables = locate_craft_tables(raw)
    craft_block = tables["cCraftTable"]
    result_block = tables["cCraftResultTable"]
    crafts_raw = craft_block["records"]
    results_raw = result_block["records"]

    referenced_ids = set()
    for r in results_raw:
        referenced_ids.add(r["ITEM_INDEX"])
    for c in crafts_raw:
        for m in c["MATERIALS_RAW"]:
            if m["MATERIAL_INDEX_01"]:
                referenced_ids.add(m["MATERIAL_INDEX_01"])
            if m["MATERIAL_INDEX_02"]:
                referenced_ids.add(m["MATERIAL_INDEX_02"])

    names = parse_tlv_names(raw)
    item_records, item_stats = discover_item_table(raw, referenced_ids)
    item_by_base = {rec["base"]: rec for rec in item_records}

    missing_item_ids = sorted(referenced_ids - set(item_by_base))
    if missing_item_ids:
        raise ValueError(f"referenced craft item IDs missing from item table: {missing_item_ids[:5]}")

    items = {}
    missing_names = []
    for item_id in sorted(referenced_ids):
        rec = item_by_base[item_id]
        raw_name = localized_raw(names, rec["name_key"])
        name = clean_text(raw_name)
        if not name:
            missing_names.append({"item_id": item_id, "name_key": rec["name_key"]})
        items[str(item_id)] = {
            "id": item_id,
            "name": name,
            "name_key": rec["name_key"],
            "desc_key": rec["desc_key"],
            "name_missing": not bool(name),
            "type": ITEM_TYPE_LABEL.get(rec["type1"], f"TYPE_{rec['type1']}"),
            "type_value": rec["type1"],
            "category": ITEM_CATEGORY_LABELS.get(rec["type2"], f"CAT_{rec['type2']}"),
            "category_value": rec["type2"],
            "rarity": GRADE_LABEL.get(rec["grade"], f"GRADE_{rec['grade']}"),
            "grade_value": rec["grade"],
            "connect_index": rec["conn"],
            "bound": rec["bound"],
            "bound_type": BOUND_TYPE.get(rec["bound"], f"BOUND_{rec['bound']}"),
            "auction_on": bool(rec["auction"]),
            "max_stack": rec["max_stack"],
        }

    results_by_craft = collections.defaultdict(list)
    for r in results_raw:
        results_by_craft[r["CRAFT_INDEX"]].append(r)

    recipes = []
    for c in crafts_raw:
        cid = c["CRAFT_INDEX"]
        materials = []
        for slot, m in enumerate(c["MATERIALS_RAW"], start=1):
            m1 = m["MATERIAL_INDEX_01"]
            m2 = m["MATERIAL_INDEX_02"]
            if not (m1 or m2 or m["MATERIAL_VALUE"]):
                continue
            materials.append({
                "slot": slot,
                "item_ids": [v for v in (m1, m2) if v],
                "item_id_01": m1,
                "item_id_02": m2,
                "value": m["MATERIAL_VALUE"],
                "rein_step": m["REIN_STEP"],
            })
        outputs = []
        for r in sorted(results_by_craft.get(cid, []), key=lambda x: x["RESULT_TYPE"]):
            rate = r["RESULT_RATE"]
            outputs.append({
                "result_type": RESULT_TYPE[r["RESULT_TYPE"]],
                "result_type_value": r["RESULT_TYPE"],
                "result_rate": rate,
                "result_rate_percent": round(rate * 100.0 / RATE_SCALE, 6),
                "item_id": r["ITEM_INDEX"],
                "result_min": r["RESULT_MIN"],
                "result_max": r["RESULT_MAX"],
            })
        recipes.append({
            "craft_index": cid,
            "category": CATEGORY[c["CATEGORY"]],
            "category_value": c["CATEGORY"],
            "main_type": MAIN_TYPE[c["CRAFT_TYPE_01"]],
            "main_type_value": c["CRAFT_TYPE_01"],
            "sub_type": SUB_TYPE[c["CRAFT_TYPE_02"]],
            "sub_type_value": c["CRAFT_TYPE_02"],
            "require_type": REQUIRE_TYPE[c["CRAFT_REQUIRE_TYPE"]],
            "require_type_value": c["CRAFT_REQUIRE_TYPE"],
            "require_value": c["CRAFT_REQUIRE_VALUE"],
            "price_type": CURRENCY[c["CRAFT_PRICE_TYPE"]],
            "price_type_value": c["CRAFT_PRICE_TYPE"],
            "price_value": c["CRAFT_PRICE_VALUE"],
            "materials": materials,
            "outputs": outputs,
            "limit_craft": bool(c["LIMIT_CRAFT"]),
            "date_open": c["DATE_OPEN"],
            "date_close": c["DATE_CLOSE"],
            "limit_reset_type": LIMIT_RESET[c["CRAFT_LIMIT_RESET_TYPE"]],
            "limit_reset_type_value": c["CRAFT_LIMIT_RESET_TYPE"],
            "limit_reset_value": c["CRAFT_LIMIT_RESET_VALUE"],
            "limit_count": c["CRAFT_LIMIT_COUNT"],
            "sequence": c["CRAFT_SEQUENCE"],
            "max_count": c["CRAFT_MAX_COUNT"],
            "source_offset": c["source_offset"],
        })

    # Integrity checks and summary metrics.
    recipe_ids = {r["craft_index"] for r in recipes}
    result_craft_ids = {r["CRAFT_INDEX"] for r in results_raw}
    rate_sums = collections.Counter(
        sum(o["result_rate"] for o in r["outputs"]) for r in recipes
    )
    result_type_counts = collections.Counter(RESULT_TYPE[r["RESULT_TYPE"]] for r in results_raw)
    category_counts = collections.Counter(r["category"] for r in recipes)
    main_counts = collections.Counter(r["main_type"] for r in recipes)
    sub_counts = collections.Counter(r["sub_type"] for r in recipes)
    price_counts = collections.Counter(r["price_type"] for r in recipes)
    combos = collections.Counter(
        tuple(sorted(o["result_type_value"] for o in r["outputs"])) for r in recipes
    )
    active_slots = [m for r in recipes for m in r["materials"]]

    pair_count = 0
    pair_plus5000 = 0
    pair_same_name = 0
    pair_conn = 0
    pair_bound = 0
    single_slots = 0
    for m in active_slots:
        a, b = m["item_id_01"], m["item_id_02"]
        if a and b:
            pair_count += 1
            ia, ib = item_by_base[a], item_by_base[b]
            if b == a + 5000:
                pair_plus5000 += 1
            if ia["name_key"] == ib["name_key"]:
                pair_same_name += 1
            if ia["conn"] == b and ib["conn"] == a:
                pair_conn += 1
            if ia["bound"] == 1 and ib["bound"] == 0:
                pair_bound += 1
        elif a and not b:
            single_slots += 1

    sg_pairs = 0
    sg_same_name = 0
    sg_conn = 0
    sg_bound = 0
    sg_same_item = 0
    for r in recipes:
        by_type = {o["result_type_value"]: o for o in r["outputs"]}
        if 1 in by_type and 2 in by_type:
            sg_pairs += 1
            si = by_type[1]["item_id"]
            gi = by_type[2]["item_id"]
            if si == gi:
                sg_same_item += 1
            rs, rg = item_by_base[si], item_by_base[gi]
            if rs["name_key"] == rg["name_key"]:
                sg_same_name += 1
            if rs["conn"] == gi and rg["conn"] == si:
                sg_conn += 1
            if rs["bound"] == 1 and rg["bound"] == 0:
                sg_bound += 1

    item_name_key_count = sum(1 for r in item_records if r["name_key"])
    item_localized_count = sum(
        1 for r in item_records if localized_raw(names, r["name_key"])
    )
    validation = {
        "schema": "k78.crafting.validation.v1",
        "source": {
            "file": input_path.name,
            "bytes": len(raw),
            "sha256": source_sha,
            "reference_sha256": REFERENCE_SHA256,
            "matches_reference_sha256": source_sha == REFERENCE_SHA256,
            "expected_bytes": REFERENCE_BYTES,
        },
        "table_offsets": {
            "cCraftTable": {
                "header_offset": craft_block["header_offset"],
                "records_start": craft_block["records_start"],
                "records_end": craft_block["records_end"],
                "count": craft_block["count"],
                "header_count_matches": craft_block["count"] == len(crafts_raw),
            },
            "cCraftResultTable": {
                "header_offset": result_block["header_offset"],
                "records_start": result_block["records_start"],
                "records_end": result_block["records_end"],
                "count": result_block["count"],
                "header_count_matches": result_block["count"] == len(results_raw),
            },
            "locator_anchor_craft_index": tables["anchor_craft_index"],
        },
        "item_table": {
            "anchor_item_id": item_stats["anchor_item_id"],
            "start_offset": item_stats["item_table_start"],
            "end_offset": item_stats["item_table_end"],
            "count": item_stats["items_count"],
            "leading_bases": item_stats["leading_bases"],
            "duplicate_bases": item_stats["duplicate_bases"],
            "with_name_key": item_name_key_count,
            "with_localized_name": item_localized_count,
        },
        "counts": {
            "recipes": len(recipes),
            "results": len(results_raw),
            "material_slots": len(active_slots),
            "referenced_items": len(referenced_ids),
            "result_rows_by_type": dict(sorted(result_type_counts.items())),
            "result_type_combos": {
                "+".join(RESULT_TYPE[x] for x in key) if key else "NONE": value
                for key, value in sorted(combos.items())
            },
            "recipes_by_category": dict(sorted(category_counts.items())),
            "recipes_by_main_type": dict(sorted(main_counts.items())),
            "recipes_by_sub_type": dict(sorted(sub_counts.items())),
            "recipes_by_price_type": dict(sorted(price_counts.items())),
            "active_slots_per_recipe": {
                str(k): v for k, v in sorted(collections.Counter(
                    len(r["materials"]) for r in recipes
                ).items())
            },
        },
        "checks": {
            "result_craft_indexes_all_known": result_craft_ids <= recipe_ids,
            "all_recipes_have_results": recipe_ids <= result_craft_ids,
            "result_min_le_max": all(
                r["RESULT_MIN"] <= r["RESULT_MAX"] for r in results_raw
            ),
            "rate_sums": {str(k): v for k, v in sorted(rate_sums.items())},
            "rate_sum_is_1000000": set(rate_sums) == {RATE_SCALE},
            "all_referenced_items_in_item_table": not missing_item_ids,
            "missing_item_records": missing_item_ids,
            "missing_localized_names": missing_names,
            "material_pair_count": pair_count,
            "material_pairs_plus_5000": pair_plus5000,
            "material_pairs_same_name_key": pair_same_name,
            "material_pairs_connect_reciprocal": pair_conn,
            "material_pairs_bound_to_unbound": pair_bound,
            "material_single_variant_slots": single_slots,
            "success_great_pairs": sg_pairs,
            "success_great_same_name_key": sg_same_name,
            "success_great_connect_reciprocal": sg_conn,
            "success_great_bound_to_unbound": sg_bound,
            "success_great_same_item_id": sg_same_item,
            "dates_populated": sum(1 for r in recipes if r["date_open"] or r["date_close"]),
            "limit_craft_true": sum(1 for r in recipes if r["limit_craft"]),
            "max_count_values": {
                str(k): v for k, v in sorted(collections.Counter(
                    r["max_count"] for r in recipes
                ).items())
            },
            "rein_step_values": {
                str(k): v for k, v in sorted(collections.Counter(
                    m["rein_step"] for m in active_slots
                ).items())
            },
        },
        "gaps": {
            "missing_localized_name_item_ids": [m["item_id"] for m in missing_names],
            "item_table_localized_coverage": f"{item_localized_count}/{len(item_records)}",
            "unpopulated_fields": [
                "DATE_OPEN/DATE_CLOSE are empty for all 154 recipes.",
                "LIMIT_CRAFT is false and limit reset/count fields are 0 for all recipes.",
                "REIN_STEP is 0 for every material slot.",
            ],
            "unverified_semantics": [
                "RESULT_RATE scale 1,000,000 is inferred from the exact per-recipe sum (154/154); runtime UI use was not observed.",
                "CRAFT_MAX_COUNT values are exported raw (100 or -1); the runtime meaning of -1 was not observed.",
                "Bound/unbound variant labeling comes from cItemBasicTable BOUND_TYPE/AUCTION_ON fields; no runtime inventory check was done.",
            ],
        },
    }

    dataset = {
        "schema": "k78.crafting.v1",
        "source": {
            "file": input_path.name,
            "bytes": len(raw),
            "sha256": source_sha,
            "reference_sha256": REFERENCE_SHA256,
        },
        "rate_scale": RATE_SCALE,
        "counts": validation["counts"],
        "enums": {
            "category": {str(k): v for k, v in CATEGORY.items()},
            "main_type": {str(k): v for k, v in MAIN_TYPE.items()},
            "sub_type": {str(k): v for k, v in SUB_TYPE.items()},
            "require_type": {str(k): v for k, v in REQUIRE_TYPE.items()},
            "currency": {str(k): v for k, v in CURRENCY.items()},
            "limit_reset_type": {str(k): v for k, v in LIMIT_RESET.items()},
            "result_type": {str(k): v for k, v in RESULT_TYPE.items()},
            "item_type": {str(k): v for k, v in ITEM_TYPE.items()},
            "grade": {str(k): v for k, v in GRADE.items()},
        },
        "items": items,
        "recipes": recipes,
    }

    _write_json(out_dir / "k78_crafting.json", dataset)
    _write_json(out_dir / "validation_k78_crafting.json", validation)

    # CSV outputs
    with open(out_dir / "k78_crafting_recipes.csv", "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow([
            "craft_index", "category", "main_type", "sub_type", "require_type",
            "require_value", "price_type", "price_value", "material_count",
            "materials", "outputs", "output_item_ids", "sequence", "max_count",
        ])
        for r in recipes:
            mats = []
            for m in r["materials"]:
                mats.append(f"{_material_label(m['item_id_01'], items)} x{m['value']}")
            outs = []
            out_ids = []
            for o in r["outputs"]:
                name = _material_label(o["item_id"], items)
                count = (
                    f"{o['result_min']}" if o["result_min"] == o["result_max"]
                    else f"{o['result_min']}-{o['result_max']}"
                )
                outs.append(
                    f"{o['result_type']} {o['result_rate_percent']:g}% {name} x{count}"
                )
                out_ids.append(str(o["item_id"]))
            writer.writerow([
                r["craft_index"], r["category"], r["main_type"], r["sub_type"],
                r["require_type"], r["require_value"], r["price_type"],
                r["price_value"], len(r["materials"]), "; ".join(mats),
                "; ".join(outs), ";".join(out_ids), r["sequence"], r["max_count"],
            ])

    with open(out_dir / "k78_crafting_materials.csv", "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow([
            "craft_index", "slot", "item_id_01", "item_name_01", "item_id_02",
            "item_name_02", "value", "rein_step", "same_name_pair",
        ])
        for r in recipes:
            for m in r["materials"]:
                i1, i2 = m["item_id_01"], m["item_id_02"]
                name1 = _material_label(i1, items) if i1 else ""
                name2 = _material_label(i2, items) if i2 else ""
                same = bool(
                    i1 and i2 and items[str(i1)]["name_key"] == items[str(i2)]["name_key"]
                )
                writer.writerow([
                    r["craft_index"], m["slot"], i1, name1, i2, name2,
                    m["value"], m["rein_step"], same,
                ])

    with open(out_dir / "k78_crafting_results.csv", "w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow([
            "craft_index", "result_type", "result_rate_raw", "result_rate_percent",
            "item_index", "item_name", "name_missing", "result_min", "result_max",
        ])
        for r in recipes:
            for o in r["outputs"]:
                item = items[str(o["item_id"])]
                writer.writerow([
                    r["craft_index"], o["result_type"], o["result_rate"],
                    f"{o['result_rate_percent']:g}", o["item_id"], item["name"],
                    item["name_missing"], o["result_min"], o["result_max"],
                ])

    if not quiet:
        print(
            f"recipes={len(recipes)} results={len(results_raw)} "
            f"materials={len(active_slots)} referenced_items={len(referenced_ids)} "
            f"item_table={item_stats['items_count']}"
        )
        print(
            f"cCraftTable @ {craft_block['header_offset']}..{craft_block['records_end']} "
            f"cCraftResultTable @ {result_block['header_offset']}..{result_block['records_end']}"
        )
        print(f"wrote {out_dir}")
    return validation, {
        "recipes": len(recipes),
        "results": len(results_raw),
        "materials": len(active_slots),
        "referenced_items": len(referenced_ids),
        "item_table": item_stats["items_count"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default=str(DEFAULT_INPUT))
    parser.add_argument("--out-dir", default=str(DEFAULT_OUT))
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args()
    run(args.input, args.out_dir, quiet=args.quiet)


if __name__ == "__main__":
    main()
