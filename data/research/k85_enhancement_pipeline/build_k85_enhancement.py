#!/usr/bin/env python3
"""K85 equipment enhancement, enhancement rates and artifact upgrade pipeline.

Local-only parser for PatchTable_latest.bin tables:

  * cReinTable          enhancement ladder steps (REIN_INDEX x 15 steps):
                        main ability index, bonus ability FIX/RANDOM slots,
                        output items and random group fields.
  * cReinAbilityTable   ability index -> ability type + value (18-byte rows).
  * cReinProTable       success / double / triple / down / double-down rate
                        columns in rate units (1,000,000 = 100%, inferred).
  * cUpgradeTable       artifact upgrade recipes (base item at REIN_NUMBER 15
                        + materials + currency -> result item). These are NOT
                        regular equipment enhancement steps.

Joins:
  * K82 equipment base-stat rows (rein_index, rein_pro_index) to attach
    equipment items to ladders.
  * cItemBasicTable + TLV English names to resolve output / material / result
    item names. Item IDs without a local cItemBasicTable row keep the raw ID
    and name_found = false.

Run from the project root:

    PYTHONDONTWRITEBYTECODE=1 python data/research/k85_enhancement_pipeline/build_k85_enhancement.py
"""
from __future__ import annotations

import argparse
import collections
import csv
import hashlib
import json
import re
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
DEFAULT_INPUT = ROOT / "PatchTable_latest.bin"
DEFAULT_OUT = HERE / "outputs"

# Reuse the verified K78 cItemBasicTable record parser.
sys.dont_write_bytecode = True
K78_CRAFT_DIR = ROOT / "data" / "research" / "k78_crafting_pipeline"
if str(K78_CRAFT_DIR) not in sys.path:
    sys.path.insert(0, str(K78_CRAFT_DIR))
import build_k78_crafting_pipeline as k78_crafting  # noqa: E402

K82_DIR = ROOT / "data" / "research" / "k82_equipment_base_stats_pipeline" / "outputs"
K82_INPUT = K82_DIR / "k82_equipment_base_stats.json"
K78_OUTPUTS = ROOT / "data" / "research" / "k78_hero_pipeline" / "outputs"
K78_HEROES_CSV = K78_OUTPUTS / "k78_heroes.csv"
K78_SKILLS_CSV = K78_OUTPUTS / "k78_skills.csv"
K78_STANCES_CSV = K78_OUTPUTS / "k78_stances.csv"
ABILITY_MAP_PATH = ROOT / "data" / "ability_type_map.json"

REFERENCE_SHA256 = "d37ebf8a3c9af1bc25e901eea70602a86b3f521faea891382b236ebed37a3959"
REFERENCE_BYTES = 53_619_518
RATE_SCALE = 1_000_000

# Table offsets verified against PatchTable_latest.bin SHA-256 above.
REIN_TABLE = {
    "header_offset": 46_306_146,
    "records_start": 46_306_150,
    "expected_count": 2340,
    "expected_end": 46_591_630,
}
REIN_ABILITY_TABLE = {
    "header_offset": 46_591_630,
    "records_start": 46_591_634,
    "expected_count": 1665,
    "record_size": 18,
    "expected_end": 46_621_604,
}
REIN_PRO_TABLE = {
    "header_offset": 46_621_604,
    "records_start": 46_621_608,
    "expected_count": 225,
    "record_size": 52,
    "expected_end": 46_633_308,
}
UPGRADE_TABLE = {
    "header_offset": 46_633_308,
    "records_start": 46_633_312,
    "expected_count": 198,
    "record_size": 193,
    "expected_end": 46_671_526,
}
ITEM_TABLE = {
    "header_offset": 44_375_835,
    "records_start": 44_375_839,
    "expected_count": 6583,
    "expected_end": 45_501_714,
}
ITEM_PRICE_TABLE = {
    "header_offset": 46_305_086,
    "records_start": 46_305_090,
    "expected_count": 12,
    "record_size": 88,
    "expected_end": 46_306_146,
}
EXCLUSIVE_MAIN_TABLE = {
    "header_offset": 51_534_909,
    "records_start": 51_534_913,
    "expected_count": 38,
    "record_size": 28,
    "expected_end": 51_535_977,
}
EXCLUSIVE_SUB_TABLE = {
    "header_offset": 51_535_977,
    "records_start": 51_535_981,
    "expected_count": 394,
    "record_size": 28,
    "expected_end": 51_547_013,
}
EXCLUSIVE_OPTION_TABLE = {
    "header_offset": 51_547_013,
    "records_start": 51_547_017,
    "expected_count": 399,
    "expected_end": 51_569_079,
}
EXCLUSIVE_REIN_ABILITY_TABLE = {
    "header_offset": 51_569_079,
    "records_start": 51_569_083,
    "expected_count": 4672,
    "record_size": 16,
    "expected_end": 51_643_835,
}
EXCLUSIVE_OPTION_TYPES = {
    2: "CHARACTER_STANCE",
    3: "CHARACTER_STANCE_PASSIVE",
    4: "CHARACTER_SKILL",
    5: "CHARACTER",
    6: "REGION",
    7: "SPECIALTY",
    8: "JOB",
}
STONE_RULES = [
    {"key": "shiny", "label": "Shiny", "max_bonus": 1},
    {"key": "mysterious", "label": "Mysterious", "max_bonus": 2},
    {"key": "blessed", "label": "Blessed", "max_bonus": 3},
]

# Set by ``--allow-content-drift`` (updater builds): parse cItemBasicTable using
# its header count so added item rows work without fixed reference counts.
ALLOW_CONTENT_DRIFT = False

# eNetReinAbilityType.cs, eRequireType.cs, eNetCurrencyType.cs.
REIN_ABILITY_TYPES = {0: "NONE", 1: "FIX", 2: "RANDOM"}
REQUIRE_TYPES = {0: "NONE", 1: "REIN_OVER", 2: "REIN_NUMBER"}
CURRENCIES = {
    0: "NONE", 1: "CASH", 11: "FESO_CHARGED", 12: "FESO_FREE", 13: "FESO",
    21: "MILEAGE", 101: "VIS_CHARGED", 102: "VIS_FREE", 103: "VIS",
    111: "FRIEND_POINT", 201: "ARENA_POINT", 210: "SILVER", 220: "SOUL_POINT",
    301: "GUILD_POINT", 310: "GUILD_TOKEN", 401: "PEERAGE_POINT",
    501: "FACTIONWAR_POINT", 601: "AREA_POINT",
}

# TLV name keys, 9 locale slots, English slots 6 then 1 (matches K83).
ENGLISH_LOCALE_SLOTS = (6, 1)
ALL_LOCALE_SLOTS = (0, 1, 2, 3, 4, 5, 6, 7, 8)
TLV_NAME_PATTERN = re.compile(rb"([\x0a-\x50])((?:ITEM_NAME_)[A-Z0-9_]{1,90})")

STAT_ORDER = ["MHP", "MSP", "HP_REGEN", "SP_REGEN", "MSPD", "ATK", "DEF", "HIT",
              "EVA", "CRI", "CRI_RES", "ASPD", "COOL_TIME"]


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def write_json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def write_csv(path: Path, fieldnames: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


# ---------------------------------------------------------------------------
# Item names: cItemBasicTable + TLV English
# ---------------------------------------------------------------------------

def _read_varint(raw: bytes, pos: int):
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


def parse_item_name_tlv(raw: bytes) -> dict[str, list[str]]:
    """Parse ITEM_NAME_ TLV keys with merged non-empty locale slots."""
    merged: dict[str, list[str]] = {}
    for match in TLV_NAME_PATTERN.finditer(raw):
        key_len = match.group(1)[0]
        key_bytes = match.group(2)
        if len(key_bytes) != key_len:
            continue
        pos = match.end()
        values = []
        ok = True
        for _ in ALL_LOCALE_SLOTS:
            length, next_pos = _read_varint(raw, pos)
            if length is None or length < 0 or length > 4000 or next_pos + length > len(raw):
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
        if not ok or not values:
            continue
        key = key_bytes.decode("ascii")
        current = merged.setdefault(key, [""] * 9)
        for index, text in enumerate(values[:9]):
            if text and not current[index]:
                current[index] = text
    return merged


def clean_text(text: str) -> str:
    return text.replace("\xa0", " ").replace("\u200b", "").strip()


def english_name(tlv: dict[str, list[str]], key: str) -> str:
    values = tlv.get(key) or []
    for index in ENGLISH_LOCALE_SLOTS:
        if index < len(values) and values[index].strip():
            return clean_text(values[index])
    return ""


ITEM_TABLE_ANCHOR = 4_010_110_001
REFERENCE_EQUIP_HEADER_OFFSET = 45_922_656


def load_item_table(raw: bytes, tlv: dict[str, list[str]]) -> tuple[dict[int, dict], dict]:
    try:
        records, stats = k78_crafting.discover_item_table(raw, [ITEM_TABLE_ANCHOR])
    except ValueError as exc:
        raise ValueError(f"cItemBasicTable not found: {exc}") from exc
    header_count = stats["items_count"]
    rows = {rec["base"]: rec for rec in records}
    if not ALLOW_CONTENT_DRIFT:
        if header_count != ITEM_TABLE["expected_count"]:
            raise ValueError(
                f"cItemBasicTable header count changed: expected {ITEM_TABLE['expected_count']}, "
                f"found {header_count}. Update ITEM_TABLE offsets in build_k85_enhancement.py (see README)."
            )
        if (stats["item_table_start"] != ITEM_TABLE["records_start"]
                or stats["item_table_end"] != ITEM_TABLE["expected_end"]):
            raise ValueError(
                "cItemBasicTable location changed: "
                f"start {stats['item_table_start']}, end {stats['item_table_end']}. "
                "Update ITEM_TABLE offsets in build_k85_enhancement.py (see README)."
            )
    meta = {
        "header_offset": stats["item_table_start"] - 4,
        "records_start": stats["item_table_start"],
        "count": header_count,
        "records_end": stats["item_table_end"],
        "expected_records_end": ITEM_TABLE["expected_end"],
    }
    return rows, meta


def _shifted_spec(spec: dict, shift: int) -> dict:
    out = dict(spec)
    for key in ("header_offset", "records_start", "expected_end"):
        if key in out:
            out[key] = out[key] + shift
    return out


def _valid_exclusive_block(raw: bytes, header_offset: int, count: int, stride: int) -> bool:
    """Check the exclusive-option table chain starting at a candidate header."""
    if header_offset < 0 or header_offset + 4 + count * stride + 4 > len(raw):
        return False
    sub_header = header_offset + 4 + count * stride
    sub_count = struct.unpack_from("<i", raw, sub_header)[0]
    if not 1 <= sub_count <= 100_000:
        return False
    opt_header = sub_header + 4 + sub_count * stride
    if opt_header + 4 > len(raw):
        return False
    opt_count = struct.unpack_from("<i", raw, opt_header)[0]
    if not 1 <= opt_count <= 100_000:
        return False
    pos = opt_header + 4
    for _ in range(opt_count):
        if pos + 15 > len(raw):
            return False
        key_len = raw[pos + 14]
        pos += 15
        if key_len > 200 or pos + key_len + 34 > len(raw):
            return False
        try:
            raw[pos:pos + key_len].decode("utf-8")
        except UnicodeDecodeError:
            return False
        pos += key_len + 34
    if pos + 4 > len(raw):
        return False
    rein_count = struct.unpack_from("<i", raw, pos)[0]
    if not 1 <= rein_count <= 100_000 or rein_count % 16 != 0:
        return False
    if pos + 4 + rein_count * 16 > len(raw):
        return False
    ladders: dict[int, set[int]] = {}
    cursor = pos + 4
    for _ in range(rein_count):
        ladder_index, _unknown, step, _value = struct.unpack_from("<4i", raw, cursor)
        cursor += 16
        if not 0 <= step <= 15:
            return False
        steps = ladders.setdefault(ladder_index, set())
        steps.add(step)
        if len(steps) > 16:
            return False
    return all(len(steps) == 16 for steps in ladders.values())


def discover_exclusive_shift(raw: bytes) -> int:
    """Locate the exclusive-option block, which can move separately from gear tables."""
    spec = EXCLUSIVE_MAIN_TABLE
    pattern = struct.pack("<i", spec["expected_count"])
    pos = raw.find(pattern)
    while pos >= 0:
        if _valid_exclusive_block(raw, pos, spec["expected_count"], spec["record_size"]):
            return pos - spec["header_offset"]
        pos = raw.find(pattern, pos + 1)
    raise ValueError("could not locate cExclusiveOptionMainSelectTable block")


# ---------------------------------------------------------------------------
# Binary table parsers with strict boundary checks
# ---------------------------------------------------------------------------

def _header_count(raw: bytes, spec: dict, name: str) -> int:
    count = struct.unpack_from("<i", raw, spec["header_offset"])[0]
    if count != spec["expected_count"]:
        raise ValueError(
            f"{name} header count changed: expected {spec['expected_count']}, found {count} "
            f"at offset {spec['header_offset']}. Update table offsets in build_k85_enhancement.py."
        )
    return count


def parse_rein_table(raw: bytes, spec: dict | None = None) -> tuple[list[dict], dict]:
    spec = spec or REIN_TABLE
    count = _header_count(raw, spec, "cReinTable")
    pos = spec["records_start"]
    rows = []
    for _ in range(count):
        start = pos
        row = {}
        row["REIN_INDEX"] = struct.unpack_from("<q", raw, pos)[0]; pos += 8
        row["REIN_STEP"] = struct.unpack_from("<i", raw, pos)[0]; pos += 4
        row["REIN_ITEM_VALUE"] = struct.unpack_from("<i", raw, pos)[0]; pos += 4
        row["MAIN_ABILITY_INDEX"] = struct.unpack_from("<q", raw, pos)[0]; pos += 8
        ntypes = struct.unpack_from("<i", raw, pos)[0]; pos += 4
        if not 0 <= ntypes <= 20:
            raise ValueError(f"cReinTable invalid REIN_ABILITY_TYPE count {ntypes} at offset {start}")
        row["REIN_ABILITY_TYPE"] = list(struct.unpack_from(f"<{ntypes}h", raw, pos)) if ntypes else []
        pos += 2 * ntypes
        nidx = struct.unpack_from("<i", raw, pos)[0]; pos += 4
        if not 0 <= nidx <= 20:
            raise ValueError(f"cReinTable invalid REIN_ABILITY_INDEX count {nidx} at offset {start}")
        row["REIN_ABILITY_INDEX"] = list(struct.unpack_from(f"<{nidx}q", raw, pos)) if nidx else []
        pos += 8 * nidx
        (row["OUTPUT_ITEM_INDEX_01"], row["ITEM_MIN_COUNT_01"], row["ITEM_MAX_COUNT_01"],
         row["OUTPUT_ITEM_INDEX_02"], row["ITEM_MIN_COUNT_02"], row["ITEM_MAX_COUNT_02"],
         row["RANDOM_ITEM_GROUP"], row["RANDOM_ITEM_COUNT"]) = struct.unpack_from("<qiiqiiii", raw, pos)
        pos += 40
        row["source_offset"] = start
        row["record_size"] = pos - start
        rows.append(row)
    if pos != spec["expected_end"]:
        raise ValueError(
            f"cReinTable end offset changed: expected {spec['expected_end']}, found {pos}. "
            "Update REIN_TABLE offsets in build_k85_enhancement.py."
        )
    sizes = sorted({r["record_size"] for r in rows})
    meta = {
        "header_offset": spec["header_offset"],
        "records_start": spec["records_start"],
        "count": count,
        "records_end": pos,
        "expected_records_end": spec["expected_end"],
        "record_sizes": sizes,
    }
    return rows, meta


def parse_rein_ability_table(raw: bytes, spec: dict | None = None) -> tuple[dict[int, dict], dict]:
    spec = spec or REIN_ABILITY_TABLE
    count = _header_count(raw, spec, "cReinAbilityTable")
    pos = spec["records_start"]
    rows: dict[int, dict] = {}
    for _ in range(count):
        idx, ability_type, value = struct.unpack_from("<qhq", raw, pos)
        rows[idx] = {
            "REIN_ABILITY_INDEX": idx,
            "ABILITY_TYPE": ability_type,
            "ABILITY_VALUE": value,
            "source_offset": pos,
        }
        pos += spec["record_size"]
    if pos != spec["expected_end"]:
        raise ValueError(
            f"cReinAbilityTable end offset changed: expected {spec['expected_end']}, found {pos}."
        )
    meta = {
        "header_offset": spec["header_offset"],
        "records_start": spec["records_start"],
        "count": count,
        "record_size": spec["record_size"],
        "records_end": pos,
        "expected_records_end": spec["expected_end"],
    }
    return rows, meta


def parse_rein_pro_table(raw: bytes, spec: dict | None = None) -> tuple[list[dict], dict]:
    spec = spec or REIN_PRO_TABLE
    count = _header_count(raw, spec, "cReinProTable")
    pos = spec["records_start"]
    rows = []
    for _ in range(count):
        (idx, step, pro, double_pro, triple_pro, down_pro, double_down_pro) = struct.unpack_from("<qiqqqqq", raw, pos)
        rows.append({
            "REIN_PRO_INDEX": idx,
            "REIN_PRO_STEP": step,
            "REIN_PRO": pro,
            "REIN_DOUBLE_PRO": double_pro,
            "REIN_TRIPLE_PRO": triple_pro,
            "REIN_DOWN_PRO": down_pro,
            "REIN_DOUBLE_DOWN_PRO": double_down_pro,
            "source_offset": pos,
        })
        pos += spec["record_size"]
    if pos != spec["expected_end"]:
        raise ValueError(
            f"cReinProTable end offset changed: expected {spec['expected_end']}, found {pos}."
        )
    meta = {
        "header_offset": spec["header_offset"],
        "records_start": spec["records_start"],
        "count": count,
        "record_size": spec["record_size"],
        "records_end": pos,
        "expected_records_end": spec["expected_end"],
    }
    return rows, meta


def parse_upgrade_table(raw: bytes, spec: dict | None = None) -> tuple[list[dict], dict]:
    spec = spec or UPGRADE_TABLE
    count = _header_count(raw, spec, "cUpgradeTable")
    pos = spec["records_start"]
    rows = []
    for _ in range(count):
        start = pos
        row = {}
        row["UPGRADE_INDEX"] = struct.unpack_from("<q", raw, pos)[0]; pos += 8
        row["UPGRADE_PRICE_TYPE"] = struct.unpack_from("<H", raw, pos)[0]; pos += 2
        row["UPGRADE_PRICE_VALUE"] = struct.unpack_from("<q", raw, pos)[0]; pos += 8
        row["MATERIAL_INDEX_01_01"] = struct.unpack_from("<q", raw, pos)[0]; pos += 8
        row["MATERIAL_VALUE_01"] = struct.unpack_from("<q", raw, pos)[0]; pos += 8
        row["REQUIRE_TYPE_01"] = struct.unpack_from("<i", raw, pos)[0]; pos += 4
        row["REQUIRE_VALUE_01"] = struct.unpack_from("<q", raw, pos)[0]; pos += 8
        row["MATERIAL_INDEX_02_01"] = struct.unpack_from("<q", raw, pos)[0]; pos += 8
        row["MATERIAL_INDEX_02_02"] = struct.unpack_from("<q", raw, pos)[0]; pos += 8
        row["MATERIAL_VALUE_02"] = struct.unpack_from("<q", raw, pos)[0]; pos += 8
        row["REQUIRE_TYPE_02"] = struct.unpack_from("<i", raw, pos)[0]; pos += 4
        row["REQUIRE_VALUE_02"] = struct.unpack_from("<q", raw, pos)[0]; pos += 8
        for slot in range(3, 7):
            row[f"MATERIAL_INDEX_{slot:02d}_01"] = struct.unpack_from("<q", raw, pos)[0]; pos += 8
            row[f"MATERIAL_INDEX_{slot:02d}_02"] = struct.unpack_from("<q", raw, pos)[0]; pos += 8
            row[f"MATERIAL_VALUE_{slot:02d}"] = struct.unpack_from("<q", raw, pos)[0]; pos += 8
        row["RESULT_INDEX"] = struct.unpack_from("<q", raw, pos)[0]; pos += 8
        row["RESULT_REIN_VALUE"] = struct.unpack_from("<i", raw, pos)[0]; pos += 4
        (row["CHECK_RESULT_ENCHANT"], row["CHECK_RESULT_REOPTION"],
         row["CHECK_RESULT_EXCLUSIVE_REOPTION"]) = struct.unpack_from("<???", raw, pos); pos += 3
        row["source_offset"] = start
        row["record_size"] = pos - start
        rows.append(row)
    if pos != spec["expected_end"]:
        raise ValueError(
            f"cUpgradeTable end offset changed: expected {spec['expected_end']}, found {pos}. "
            "Update UPGRADE_TABLE offsets in build_k85_enhancement.py."
        )
    if {r["record_size"] for r in rows} != {spec["record_size"]}:
        raise ValueError("cUpgradeTable record size changed; update parser layout.")
    meta = {
        "header_offset": spec["header_offset"],
        "records_start": spec["records_start"],
        "count": count,
        "record_size": spec["record_size"],
        "records_end": pos,
        "expected_records_end": spec["expected_end"],
    }
    return rows, meta


def parse_item_price_table(raw: bytes, spec: dict | None = None) -> tuple[dict[int, dict], dict]:
    spec = spec or ITEM_PRICE_TABLE
    count = _header_count(raw, spec, "cItemPriceTable")
    pos = spec["records_start"]
    rows: dict[int, dict] = {}
    for _ in range(count):
        start = pos
        price_index = struct.unpack_from("<q", raw, pos)[0]
        values = struct.unpack_from("<20i", raw, pos + 8)
        row = {
            "PRICE_INDEX": price_index,
            "ENCHANT_PRICE_VALUE_01": values[0],
            "ENCHANT_PRICE_VALUE_02": values[1],
            "REOPTION_PRICE_VALUE_01": values[2],
            "REOPTION_PRICE_VALUE_02": values[3],
            "EXCLUSIVE_REOPTION_PRICE_VALUE": values[4],
            "source_offset": start,
        }
        for step in range(1, 16):
            row[f"REIN_PRICE_VALUE_{step:02d}"] = values[4 + step]
        rows[price_index] = row
        pos += spec["record_size"]
    if pos != spec["expected_end"]:
        raise ValueError(
            f"cItemPriceTable end offset changed: expected {spec['expected_end']}, found {pos}."
        )
    meta = {
        "header_offset": spec["header_offset"],
        "records_start": spec["records_start"],
        "count": count,
        "record_size": spec["record_size"],
        "records_end": pos,
        "expected_records_end": spec["expected_end"],
    }
    return rows, meta


def parse_exclusive_main_table(raw: bytes, spec: dict | None = None) -> tuple[list[dict], dict]:
    spec = spec or EXCLUSIVE_MAIN_TABLE
    count = _header_count(raw, spec, "cExclusiveOptionMainSelectTable")
    pos = spec["records_start"]
    rows = []
    for _ in range(count):
        main_select, unknown_1, group, pro, unknown_2, sub_select, unknown_3 = struct.unpack_from("<7i", raw, pos)
        rows.append({
            "MAIN_SELECT_INDEX": main_select,
            "UNKNOWN_01": unknown_1,
            "GROUP_INDEX": group,
            "PRO": pro,
            "UNKNOWN_02": unknown_2,
            "SUB_SELECT_INDEX": sub_select,
            "UNKNOWN_03": unknown_3,
            "source_offset": pos,
        })
        pos += spec["record_size"]
    if pos != spec["expected_end"]:
        raise ValueError(
            f"cExclusiveOptionMainSelectTable end offset changed: expected {spec['expected_end']}, found {pos}."
        )
    meta = {
        "header_offset": spec["header_offset"],
        "records_start": spec["records_start"],
        "count": count,
        "record_size": spec["record_size"],
        "records_end": pos,
        "expected_records_end": spec["expected_end"],
    }
    return rows, meta


def parse_exclusive_sub_table(raw: bytes, spec: dict | None = None) -> tuple[list[dict], dict]:
    spec = spec or EXCLUSIVE_SUB_TABLE
    count = _header_count(raw, spec, "cExclusiveOptionSubSelectTable")
    pos = spec["records_start"]
    rows = []
    for _ in range(count):
        (sub_select, unknown_1, slot, pro, unknown_2, option_index, unknown_3) = struct.unpack_from("<7i", raw, pos)
        rows.append({
            "SUB_SELECT_INDEX": sub_select,
            "UNKNOWN_01": unknown_1,
            "ORDER_INDEX": slot,
            "PRO": pro,
            "UNKNOWN_02": unknown_2,
            "OPTION_INDEX": option_index,
            "UNKNOWN_03": unknown_3,
            "source_offset": pos,
        })
        pos += spec["record_size"]
    if pos != spec["expected_end"]:
        raise ValueError(
            f"cExclusiveOptionSubSelectTable end offset changed: expected {spec['expected_end']}, found {pos}."
        )
    meta = {
        "header_offset": spec["header_offset"],
        "records_start": spec["records_start"],
        "count": count,
        "record_size": spec["record_size"],
        "records_end": pos,
        "expected_records_end": spec["expected_end"],
    }
    return rows, meta


def parse_exclusive_option_table(raw: bytes, spec: dict | None = None) -> tuple[list[dict], dict]:
    spec = spec or EXCLUSIVE_OPTION_TABLE
    count = _header_count(raw, spec, "cExclusiveOptionTable")
    pos = spec["records_start"]
    rows = []
    for _ in range(count):
        start = pos
        option_index, unknown_1, check_fix, option_type = struct.unpack_from("<iiih", raw, pos)
        pos += 14
        key_len = raw[pos]
        pos += 1
        if key_len > 200 or pos + key_len + 34 > len(raw):
            raise ValueError(f"cExclusiveOptionTable invalid key length {key_len} at offset {start}")
        key = raw[pos:pos + key_len].decode("utf-8")
        pos += key_len
        q0, q1, q2, q3 = struct.unpack_from("<4q", raw, pos)
        pos += 32
        tail = struct.unpack_from("<h", raw, pos)[0]
        pos += 2
        rows.append({
            "OPTION_INDEX": option_index,
            "UNKNOWN_01": unknown_1,
            "CHECK_FIX_ABILITY": check_fix,
            "OPTION_TYPE": option_type,
            "OPTION_KEY": key,
            "CHARACTER_INDEX": q0,
            "STANCE_INDEX": q1,
            "SKILL_INDEX": q2,
            "VALUE_PACK": q3,
            "TAIL": tail,
            "source_offset": start,
            "record_size": pos - start,
        })
    if pos != spec["expected_end"]:
        raise ValueError(
            f"cExclusiveOptionTable end offset changed: expected {spec['expected_end']}, found {pos}."
        )
    meta = {
        "header_offset": spec["header_offset"],
        "records_start": spec["records_start"],
        "count": count,
        "records_end": pos,
        "expected_records_end": spec["expected_end"],
        "record_sizes": sorted({r["record_size"] for r in rows}),
    }
    return rows, meta


def parse_exclusive_rein_ability_table(raw: bytes, spec: dict | None = None) -> tuple[dict[int, dict], dict]:
    spec = spec or EXCLUSIVE_REIN_ABILITY_TABLE
    count = _header_count(raw, spec, "cExclusiveReinAbilityTable")
    pos = spec["records_start"]
    rows: dict[int, dict] = {}
    for _ in range(count):
        ladder_index, unknown, step, value = struct.unpack_from("<4i", raw, pos)
        entry = rows.setdefault(ladder_index, {"steps": {}, "unknowns": set()})
        entry["steps"][step] = value
        entry["unknowns"].add(unknown)
        pos += spec["record_size"]
    if pos != spec["expected_end"]:
        raise ValueError(
            f"cExclusiveReinAbilityTable end offset changed: expected {spec['expected_end']}, found {pos}."
        )
    ladders: dict[int, dict] = {}
    for ladder_index in sorted(rows):
        steps = rows[ladder_index]["steps"]
        if sorted(steps) != list(range(16)):
            raise ValueError(
                f"cExclusiveReinAbilityTable ladder {ladder_index} does not have steps 0..15: {sorted(steps)}"
            )
        ladders[ladder_index] = {
            "ladder_index": ladder_index,
            "values": [steps[step] for step in range(16)],
        }
    meta = {
        "header_offset": spec["header_offset"],
        "records_start": spec["records_start"],
        "count": count,
        "record_size": spec["record_size"],
        "records_end": pos,
        "expected_records_end": spec["expected_end"],
        "ladder_indexes": len(ladders),
    }
    return ladders, meta


def load_k78_name_maps() -> tuple[dict[int, str], dict[int, str], dict[int, str]]:
    def read_map(path: Path, key_field: str, value_field: str) -> dict[int, str]:
        out: dict[int, str] = {}
        if not path.exists():
            return out
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                try:
                    key = int(row.get(key_field) or 0)
                except ValueError:
                    continue
                value = (row.get(value_field) or "").strip()
                if key and value:
                    out[key] = value
        return out

    return (
        read_map(K78_HEROES_CSV, "character_index", "name"),
        read_map(K78_STANCES_CSV, "stance_index", "stance_name"),
        read_map(K78_SKILLS_CSV, "skill_index", "skill_name"),
    )


def exclusive_option_label(row: dict, character_names: dict[int, str],
                           stance_names: dict[int, str], skill_names: dict[int, str]) -> str:
    option_type = row["OPTION_TYPE"]
    key = row["OPTION_KEY"]
    character_index = row["CHARACTER_INDEX"]
    stance_index = row["STANCE_INDEX"]
    skill_index = row["SKILL_INDEX"]
    if option_type in (2, 3, 4, 5):
        character = character_names.get(character_index) or key.replace("_", " ").title()
        if option_type == 4:
            skill = skill_names.get(skill_index) or f"Skill {skill_index}"
            return f"{character} · {skill}"
        if option_type == 3:
            stance = stance_names.get(stance_index) or f"Stance {stance_index}"
            return f"{character} · {stance} passive"
        if option_type == 2:
            stance = stance_names.get(stance_index) or f"Stance {stance_index}"
            return f"{character} · {stance}"
        return f"{character} · SKILL_ATK_IN"
    if option_type in (6, 7, 8):
        return key.replace("_", " ").title()
    return key


def rate_outcome_pct(row: dict, stone_key: str) -> dict:
    success = row["success_pct"] / 100.0
    double_share = max(0.0, min(1.0, row["double_pct"] / 100.0))
    triple_share = max(0.0, min(1.0, row["triple_pct"] / 100.0))
    p3 = 0.0
    p2 = 0.0
    if stone_key == "blessed":
        p3 = success * triple_share
        p2 = success * double_share
    elif stone_key == "mysterious":
        p2 = success * double_share
    p1 = max(0.0, success - p2 - p3)
    destroy = max(0.0, 1.0 - p1 - p2 - p3)
    return {
        "plus1_pct": round(p1 * 100.0, 4),
        "plus2_pct": round(p2 * 100.0, 4),
        "plus3_pct": round(p3 * 100.0, 4),
        "destroy_pct": round(destroy * 100.0, 4),
    }


# ---------------------------------------------------------------------------
# Main build
# ---------------------------------------------------------------------------

def pct_of_rate(raw_value: int) -> float:
    return round(raw_value * 100.0 / RATE_SCALE, 2)


def build_payload(raw: bytes) -> tuple[dict, dict, dict, dict]:
    k82 = json.loads(K82_INPUT.read_text(encoding="utf-8"))
    ability_type_map = json.loads(ABILITY_MAP_PATH.read_text(encoding="utf-8"))
    ability_enums = ability_type_map.get("enum") or {}
    k82_ability_labels = ((k82.get("labels") or {}).get("abilities") or {})

    item_records, item_table_meta = load_item_table(raw, {})
    # load_item_table needs TLV only after; parse TLV once and build cache lazily.
    tlv_names = parse_item_name_tlv(raw)
    item_cache: dict[int, dict] = {}
    name_cache: dict[str, str] = {}

    def name_for_key(key: str) -> str:
        if key not in name_cache:
            name_cache[key] = english_name(tlv_names, key) if key else ""
        return name_cache[key]

    def item_info(item_id: int) -> dict:
        if item_id in item_cache:
            return item_cache[item_id]
        rec = item_records.get(item_id)
        if not rec:
            info = {
                "id": item_id,
                "in_item_table": False,
                "name": None,
                "name_key": "",
                "name_found": False,
                "type1": None,
                "type2": None,
                "grade": None,
                "display_name": f"Item {item_id} (no local name)",
            }
        else:
            name = name_for_key(rec.get("name_key") or "")
            info = {
                "id": item_id,
                "in_item_table": True,
                "name": name or None,
                "name_key": rec.get("name_key") or "",
                "name_found": bool(name),
                "type1": rec.get("type1"),
                "type2": rec.get("type2"),
                "grade": rec.get("grade"),
                "display_name": name if name else f"Item {item_id} (no local name)",
            }
        item_cache[item_id] = info
        return info

    def ability_label(ability_type: int | None) -> tuple[str | None, str | None]:
        if ability_type is None:
            return None, None
        enum_name = ability_enums.get(str(ability_type))
        label_info = k82_ability_labels.get(str(ability_type)) or {}
        label = None
        if label_info.get("equip_label_found") and label_info.get("equip_label_raw"):
            label = label_info.get("equip_label_raw")
        if not label and label_info.get("equip_label"):
            label = label_info.get("equip_label")
        if not label:
            label = enum_name or f"Ability type {ability_type}"
        return enum_name, clean_text(label)

    # Parse binary tables first; boundary errors stop the build.  The two
    # equipment tables shift together after content is inserted earlier in the
    # PatchTable; locate their block by the equip table and apply that shift.
    try:
        equip_block = k78_crafting.discover_equip_table(
            raw, preferred_offset=REFERENCE_EQUIP_HEADER_OFFSET
        )
        table_shift = equip_block["header_offset"] - REFERENCE_EQUIP_HEADER_OFFSET
    except ValueError:
        table_shift = 0
    exclusive_shift = discover_exclusive_shift(raw)
    rein_rows, rein_meta = parse_rein_table(
        raw, _shifted_spec(REIN_TABLE, table_shift)
    )
    rein_abilities, ability_meta = parse_rein_ability_table(
        raw, _shifted_spec(REIN_ABILITY_TABLE, table_shift)
    )
    pro_rows, pro_meta = parse_rein_pro_table(
        raw, _shifted_spec(REIN_PRO_TABLE, table_shift)
    )
    upgrade_rows, upgrade_meta = parse_upgrade_table(
        raw, _shifted_spec(UPGRADE_TABLE, table_shift)
    )
    price_rows, price_meta = parse_item_price_table(
        raw, _shifted_spec(ITEM_PRICE_TABLE, table_shift)
    )
    exclusive_main_rows, exclusive_main_meta = parse_exclusive_main_table(
        raw, _shifted_spec(EXCLUSIVE_MAIN_TABLE, exclusive_shift)
    )
    exclusive_sub_rows, exclusive_sub_meta = parse_exclusive_sub_table(
        raw, _shifted_spec(EXCLUSIVE_SUB_TABLE, exclusive_shift)
    )
    exclusive_option_rows, exclusive_option_meta = parse_exclusive_option_table(
        raw, _shifted_spec(EXCLUSIVE_OPTION_TABLE, exclusive_shift)
    )
    exclusive_ladders_raw, exclusive_ladder_meta = parse_exclusive_rein_ability_table(
        raw, _shifted_spec(EXCLUSIVE_REIN_ABILITY_TABLE, exclusive_shift)
    )
    character_names, stance_names, skill_names = load_k78_name_maps()
    k82_rows = k82.get("rows") or []

    price_tables: dict[str, dict] = {}
    for price_index in sorted(price_rows):
        row = price_rows[price_index]
        price_tables[str(price_index)] = {
            "price_index": price_index,
            "enchant_prices": [row["ENCHANT_PRICE_VALUE_01"], row["ENCHANT_PRICE_VALUE_02"]],
            "reoption_prices": [row["REOPTION_PRICE_VALUE_01"], row["REOPTION_PRICE_VALUE_02"]],
            "exclusive_reoption_price": row["EXCLUSIVE_REOPTION_PRICE_VALUE"],
            "vis_steps": [row[f"REIN_PRICE_VALUE_{step:02d}"] for step in range(1, 16)],
            "source_offset": row["source_offset"],
        }

    # Exclusive options: 25 selects -> groups -> sub-select pools -> options.
    exclusive_option_by_index: dict[int, dict] = {}
    for row in exclusive_option_rows:
        option_type = row["OPTION_TYPE"]
        direct_ladder = row["OPTION_INDEX"] in exclusive_ladders_raw
        derived_ladder = (row["VALUE_PACK"] >> 16) & 0xFFFF
        ladder_index = row["OPTION_INDEX"] if direct_ladder else derived_ladder
        if ladder_index not in exclusive_ladders_raw:
            raise ValueError(
                f"cExclusiveOptionTable option {row['OPTION_INDEX']} has no cExclusiveReinAbilityTable ladder "
                f"(direct={direct_ladder}, derived={derived_ladder})"
            )
        exclusive_option_by_index[row["OPTION_INDEX"]] = {
            "option_index": row["OPTION_INDEX"],
            "fixed": row["CHECK_FIX_ABILITY"] == 1,
            "type": option_type,
            "type_name": EXCLUSIVE_OPTION_TYPES.get(option_type, f"UNKNOWN_{option_type}"),
            "key": row["OPTION_KEY"],
            "label": exclusive_option_label(row, character_names, stance_names, skill_names),
            "character_index": row["CHARACTER_INDEX"],
            "stance_index": row["STANCE_INDEX"],
            "skill_index": row["SKILL_INDEX"],
            "value_pack": row["VALUE_PACK"],
            "ladder_index": ladder_index,
            "ladder_join": "option_index" if direct_ladder else "value_pack_bits_16_31",
            "source_offset": row["source_offset"],
        }

    exclusive_sub_by_index: dict[int, list[dict]] = collections.defaultdict(list)
    for row in exclusive_sub_rows:
        exclusive_sub_by_index[row["SUB_SELECT_INDEX"]].append(row)
    exclusive_pools: dict[str, dict] = {}
    for sub_index in sorted(exclusive_sub_by_index):
        sub_rows = sorted(exclusive_sub_by_index[sub_index], key=lambda r: (r["ORDER_INDEX"], r["OPTION_INDEX"]))
        fixed_options = []
        random_options = []
        for row in sub_rows:
            opt = exclusive_option_by_index.get(row["OPTION_INDEX"])
            if opt is None:
                raise ValueError(
                    f"cExclusiveOptionSubSelectTable pool {sub_index} references missing option {row['OPTION_INDEX']}"
                )
            ref = {
                "option_index": opt["option_index"],
                "fixed": opt["fixed"],
                "type": opt["type"],
                "type_name": opt["type_name"],
                "key": opt["key"],
                "label": opt["label"],
                "ladder_index": opt["ladder_index"],
                "pro": row["PRO"],
                "pro_pct": pct_of_rate(row["PRO"]),
                "source_offset": row["source_offset"],
            }
            if opt["fixed"]:
                fixed_options.append(ref)
            else:
                random_options.append(ref)
        random_total = sum(r["pro"] for r in random_options)
        exclusive_pools[str(sub_index)] = {
            "sub_select_index": sub_index,
            "fixed_options": fixed_options,
            "random_pool": random_options,
            "random_pro_total": random_total,
            "option_count": len(sub_rows),
        }

    exclusive_main_by_select: dict[int, list[dict]] = collections.defaultdict(list)
    for row in exclusive_main_rows:
        exclusive_main_by_select[row["MAIN_SELECT_INDEX"]].append(row)
    exclusive_gear_rows = [
        {
            "item_id": row.get("item_index"),
            "name": row.get("name") or "",
            "select_index": (row.get("other_table_fields") or {}).get("exclusive_select_index") or 0,
            "exclusive_option_count": (row.get("other_table_fields") or {}).get("exclusive_option_count") or 0,
            "price_index": (row.get("other_table_fields") or {}).get("price_index") or 0,
            "rein_index": (row.get("other_table_fields") or {}).get("rein_index") or 0,
            "pro_index": (row.get("other_table_fields") or {}).get("rein_pro_index") or 0,
        }
        for row in k82_rows
        if (row.get("other_table_fields") or {}).get("exclusive_select_index")
    ]
    gear_by_select: dict[int, list[dict]] = collections.defaultdict(list)
    for row in exclusive_gear_rows:
        gear_by_select[row["select_index"]].append({
            "item_id": row["item_id"],
            "name": row["name"],
            "exclusive_option_count": row["exclusive_option_count"],
            "price_index": row["price_index"],
        })
    exclusive_selects: dict[str, dict] = {}
    for select_index in sorted(exclusive_main_by_select):
        main_rows = sorted(
            exclusive_main_by_select[select_index],
            key=lambda r: (r["GROUP_INDEX"], r["SUB_SELECT_INDEX"]),
        )
        groups = []
        for group_row in main_rows:
            pool = exclusive_pools.get(str(group_row["SUB_SELECT_INDEX"]))
            if pool is None:
                raise ValueError(
                    f"cExclusiveOptionMainSelectTable select {select_index} references missing sub pool "
                    f"{group_row['SUB_SELECT_INDEX']}"
                )
            groups.append({
                "group": group_row["GROUP_INDEX"],
                "pro": group_row["PRO"],
                "pro_pct": pct_of_rate(group_row["PRO"]),
                "sub_select_index": group_row["SUB_SELECT_INDEX"],
                "fixed_options": pool["fixed_options"],
                "random_pool": pool["random_pool"],
                "random_pro_total": pool["random_pro_total"],
                "option_count": pool["option_count"],
                "source_offset": group_row["source_offset"],
            })
        exclusive_selects[str(select_index)] = {
            "select_index": select_index,
            "groups": groups,
            "gear": gear_by_select.get(select_index, []),
        }

    exclusive_select_indexes_used = sorted({
        (row.get("other_table_fields") or {}).get("exclusive_select_index")
        for row in k82_rows
        if (row.get("other_table_fields") or {}).get("exclusive_select_index")
    })

    def resolve_ability(index: int) -> dict:
        row = rein_abilities.get(index)
        if row is None:
            return {
                "index": index,
                "resolved": False,
                "ability_type": None,
                "enum": None,
                "label": None,
                "value": None,
                "value_label": f"Unresolved ability index {index}",
            }
        enum_name, label = ability_label(row["ABILITY_TYPE"])
        value = row["ABILITY_VALUE"]
        return {
            "index": index,
            "resolved": True,
            "ability_type": row["ABILITY_TYPE"],
            "enum": enum_name,
            "label": label,
            "value": value,
            "value_label": f"{label} {value:+d}" if value < 0 else f"{label} +{value}",
        }

    # K82 equipment links by REIN_INDEX.
    k82_rows = k82.get("rows") or []
    links_by_rein: dict[int, list[dict]] = collections.defaultdict(list)
    k82_rows_with_rein = 0
    for row in k82_rows:
        fields = row.get("other_table_fields") or {}
        rein_index = fields.get("rein_index")
        if not rein_index:
            continue
        k82_rows_with_rein += 1
        links_by_rein[rein_index].append({
            "item_id": row.get("item_index"),
            "name": row.get("name") or "",
            "pro_index": fields.get("rein_pro_index") or 0,
            "category": row.get("category"),
            "equip_type": row.get("equip_type"),
            "set_index": row.get("set_index"),
            "price_index": fields.get("price_index") or 0,
            "exclusive_option_count": fields.get("exclusive_option_count") or 0,
            "exclusive_select_index": fields.get("exclusive_select_index") or 0,
        })

    # Group cReinTable rows into ladders.
    rows_by_rein: dict[int, list[dict]] = collections.defaultdict(list)
    for row in rein_rows:
        rows_by_rein[row["REIN_INDEX"]].append(row)

    ladders: dict[str, dict] = {}
    missing_ability_refs: set[int] = set()
    referenced_ability_indexes: set[int] = set()
    pro_indexes_linked: set[int] = set()
    for rein_index in sorted(rows_by_rein):
        steps_src = sorted(rows_by_rein[rein_index], key=lambda r: r["REIN_STEP"])
        links = sorted(links_by_rein.get(rein_index) or [], key=lambda x: x["item_id"])
        pro_indexes = sorted({link["pro_index"] for link in links if link["pro_index"]})
        price_indexes = sorted({link["price_index"] for link in links if link["price_index"]})
        pro_indexes_linked.update(pro_indexes)
        steps = []
        for row in steps_src:
            main = resolve_ability(row["MAIN_ABILITY_INDEX"])
            if row["MAIN_ABILITY_INDEX"]:
                referenced_ability_indexes.add(row["MAIN_ABILITY_INDEX"])
            if not main["resolved"]:
                missing_ability_refs.add(row["MAIN_ABILITY_INDEX"])
            bonuses = []
            types = row["REIN_ABILITY_TYPE"]
            indexes = row["REIN_ABILITY_INDEX"]
            for slot, (type_value, ability_index) in enumerate(zip(types, indexes), start=1):
                if type_value == 0 and ability_index == 0:
                    continue
                type_name = REIN_ABILITY_TYPES.get(type_value, f"UNKNOWN_{type_value}")
                if ability_index:
                    referenced_ability_indexes.add(ability_index)
                ability = resolve_ability(ability_index) if ability_index else None
                if ability is not None and not ability["resolved"]:
                    missing_ability_refs.add(ability_index)
                bonuses.append({
                    "slot": slot,
                    "type": type_value,
                    "type_name": type_name,
                    "raw_index": ability_index,
                    "resolved": bool(ability and ability["resolved"]),
                    "ability_type": ability["ability_type"] if ability else None,
                    "enum": ability["enum"] if ability else None,
                    "label": ability["label"] if ability else None,
                    "value": ability["value"] if ability else None,
                    "value_label": ability["value_label"] if ability else None,
                    "ability_index": ability["index"] if ability else None,
                })
            outputs = []
            for slot, item_key, min_key, max_key in (
                (1, "OUTPUT_ITEM_INDEX_01", "ITEM_MIN_COUNT_01", "ITEM_MAX_COUNT_01"),
                (2, "OUTPUT_ITEM_INDEX_02", "ITEM_MIN_COUNT_02", "ITEM_MAX_COUNT_02"),
            ):
                item_id = row[item_key]
                if not item_id:
                    continue
                info = item_info(item_id)
                outputs.append({
                    "slot": slot,
                    "item_id": item_id,
                    "name": info["name"],
                    "name_found": info["name_found"],
                    "display_name": info["display_name"],
                    "min_count": row[min_key],
                    "max_count": row[max_key],
                })
            steps.append({
                "step": row["REIN_STEP"],
                "item_value": row["REIN_ITEM_VALUE"],
                "main": main,
                "bonuses": bonuses,
                "outputs": outputs,
                "random_item_group": row["RANDOM_ITEM_GROUP"],
                "random_item_count": row["RANDOM_ITEM_COUNT"],
                "source_offset": row["source_offset"],
            })
        first_main = next((s["main"] for s in steps if s["main"]["resolved"]), steps[0]["main"] if steps else None)
        ladders[str(rein_index)] = {
            "rein_index": rein_index,
            "step_count": len(steps),
            "steps": steps,
            "main_label": first_main["label"] if first_main else None,
            "main_enum": first_main["enum"] if first_main else None,
            "main_ability_type": first_main["ability_type"] if first_main else None,
            "main_values": [s["main"]["value"] for s in steps],
            "attached_items": links,
            "attached_count": len(links),
            "pro_indexes": pro_indexes,
            "price_indexes": price_indexes,
        }

    # Pro rates grouped by REIN_PRO_INDEX.
    pro_by_index: dict[int, list[dict]] = collections.defaultdict(list)
    for row in pro_rows:
        pro_by_index[row["REIN_PRO_INDEX"]].append(row)
    pro_rates: dict[str, dict] = {}
    for pro_index in sorted(pro_by_index):
        step_rows = sorted(pro_by_index[pro_index], key=lambda r: r["REIN_PRO_STEP"])
        pro_rates[str(pro_index)] = {
            "pro_index": pro_index,
            "steps": [
                {
                    "step": r["REIN_PRO_STEP"],
                    "success_units": r["REIN_PRO"],
                    "double_units": r["REIN_DOUBLE_PRO"],
                    "triple_units": r["REIN_TRIPLE_PRO"],
                    "down_units": r["REIN_DOWN_PRO"],
                    "double_down_units": r["REIN_DOUBLE_DOWN_PRO"],
                    "success_pct": pct_of_rate(r["REIN_PRO"]),
                    "double_pct": pct_of_rate(r["REIN_DOUBLE_PRO"]),
                    "triple_pct": pct_of_rate(r["REIN_TRIPLE_PRO"]),
                    "down_pct": pct_of_rate(r["REIN_DOWN_PRO"]),
                    "double_down_pct": pct_of_rate(r["REIN_DOUBLE_DOWN_PRO"]),
                    "source_offset": r["source_offset"],
                }
                for r in step_rows
            ],
        }

    # cUpgradeTable rows -> artifact upgrade recipes.
    upgrades = []
    for row in upgrade_rows:
        materials = []
        for slot in range(1, 7):
            index_1 = row.get(f"MATERIAL_INDEX_{slot:02d}_01", 0)
            index_2 = row.get(f"MATERIAL_INDEX_{slot:02d}_02", 0)
            value = row.get(f"MATERIAL_VALUE_{slot:02d}", 0)
            if not index_1 and not index_2 and not value:
                continue
            items = []
            for item_id in (index_1, index_2):
                if item_id:
                    info = item_info(item_id)
                    items.append({
                        "item_id": item_id,
                        "name": info["name"],
                        "name_found": info["name_found"],
                        "display_name": info["display_name"],
                    })
            req_type = row.get(f"REQUIRE_TYPE_{slot:02d}", 0) if slot <= 2 else 0
            req_value = row.get(f"REQUIRE_VALUE_{slot:02d}", 0) if slot <= 2 else 0
            requirement = None
            if req_type:
                requirement = {
                    "type": req_type,
                    "enum": REQUIRE_TYPES.get(req_type, f"UNKNOWN_{req_type}"),
                    "value": req_value,
                    "text": (
                        f"Base item at +{req_value} ({REQUIRE_TYPES.get(req_type, req_type)})"
                        if req_type == 2
                        else f"{REQUIRE_TYPES.get(req_type, req_type)} {req_value}"
                    ),
                }
            materials.append({
                "slot": slot,
                "items": items,
                "count": value,
                "requirement": requirement,
            })
        price_type = row["UPGRADE_PRICE_TYPE"]
        price_enum = CURRENCIES.get(price_type, f"UNKNOWN_{price_type}")
        result_info = item_info(row["RESULT_INDEX"])
        base_info = item_info(row["MATERIAL_INDEX_01_01"])
        family_key = base_info["name"] or base_info["name_key"] or f"item_{row['MATERIAL_INDEX_01_01']}"
        upgrades.append({
            "upgrade_index": row["UPGRADE_INDEX"],
            "category": "artifact_upgrade",
            "category_note": (
                "cUpgradeTable row: base artifact item at REIN_NUMBER 15 plus materials and currency "
                "produce a result item. This is an artifact upgrade recipe, not a regular equipment "
                "enhancement step."
            ),
            "family_key": family_key,
            "base_item": {
                "item_id": row["MATERIAL_INDEX_01_01"],
                "name": base_info["name"],
                "name_key": base_info["name_key"],
                "name_found": base_info["name_found"],
                "display_name": base_info["display_name"],
            },
            "requirement": materials[0]["requirement"] if materials else None,
            "price": {
                "type": price_type,
                "enum": price_enum,
                "value": row["UPGRADE_PRICE_VALUE"],
            },
            "materials": materials,
            "result_item": {
                "item_id": row["RESULT_INDEX"],
                "name": result_info["name"],
                "name_key": result_info["name_key"],
                "name_found": result_info["name_found"],
                "display_name": result_info["display_name"],
            },
            "result_rein_value": row["RESULT_REIN_VALUE"],
            "flags": {
                "check_result_enchant": bool(row["CHECK_RESULT_ENCHANT"]),
                "check_result_reoption": bool(row["CHECK_RESULT_REOPTION"]),
                "check_result_exclusive_reoption": bool(row["CHECK_RESULT_EXCLUSIVE_REOPTION"]),
            },
            "source_offset": row["source_offset"],
            "raw": {
                "UPGRADE_INDEX": row["UPGRADE_INDEX"],
                "UPGRADE_PRICE_TYPE": price_type,
                "UPGRADE_PRICE_VALUE": row["UPGRADE_PRICE_VALUE"],
                **{f"MATERIAL_INDEX_{slot:02d}_{part:02d}": row.get(f"MATERIAL_INDEX_{slot:02d}_{part:02d}", 0)
                   for slot in range(1, 7) for part in (1, 2)},
                **{f"MATERIAL_VALUE_{slot:02d}": row.get(f"MATERIAL_VALUE_{slot:02d}", 0) for slot in range(1, 7)},
                "REQUIRE_TYPE_01": row["REQUIRE_TYPE_01"],
                "REQUIRE_VALUE_01": row["REQUIRE_VALUE_01"],
                "REQUIRE_TYPE_02": row["REQUIRE_TYPE_02"],
                "REQUIRE_VALUE_02": row["REQUIRE_VALUE_02"],
                "RESULT_INDEX": row["RESULT_INDEX"],
                "RESULT_REIN_VALUE": row["RESULT_REIN_VALUE"],
                "CHECK_RESULT_ENCHANT": bool(row["CHECK_RESULT_ENCHANT"]),
                "CHECK_RESULT_REOPTION": bool(row["CHECK_RESULT_REOPTION"]),
                "CHECK_RESULT_EXCLUSIVE_REOPTION": bool(row["CHECK_RESULT_EXCLUSIVE_REOPTION"]),
            },
        })

    # Upgrade item name coverage.
    upgrade_referenced_ids: set[int] = set()
    for up in upgrades:
        upgrade_referenced_ids.add(up["base_item"]["item_id"])
        upgrade_referenced_ids.add(up["result_item"]["item_id"])
        for material in up["materials"]:
            for item in material["items"]:
                upgrade_referenced_ids.add(item["item_id"])
    upgrade_missing_table = sorted(i for i in upgrade_referenced_ids if not item_info(i)["in_item_table"])
    upgrade_missing_name = sorted(
        i for i in upgrade_referenced_ids
        if item_info(i)["in_item_table"] and not item_info(i)["name_found"]
    )

    # Output item name coverage across all cReinTable steps.
    output_item_ids = sorted({
        o["item_id"] for ladder in ladders.values() for step in ladder["steps"] for o in step["outputs"]
    })
    output_missing_table = [i for i in output_item_ids if not item_info(i)["in_item_table"]]
    output_missing_name = [i for i in output_item_ids if item_info(i)["in_item_table"] and not item_info(i)["name_found"]]

    # Link / coverage counts.
    linked_rein = sorted(links_by_rein)
    unattached_rein = sorted(i for i in rows_by_rein if i not in links_by_rein)
    missing_rein_links = sorted(i for i in linked_rein if i not in rows_by_rein)
    multi_pro_ladders = []
    for rein_index in linked_rein:
        pro_values = sorted({link["pro_index"] for link in links_by_rein[rein_index] if link["pro_index"]})
        if len(pro_values) > 1:
            multi_pro_ladders.append({"rein_index": rein_index, "pro_indexes": pro_values})
    k82_rows = k82.get("rows") or []
    k82_rows_without_rein = [row.get("item_index") for row in k82_rows if not ((row.get("other_table_fields") or {}).get("rein_index"))]
    exclusive_rows = [
        {
            "item_id": row.get("item_index"),
            "name": row.get("name") or "",
            "exclusive_select_index": (row.get("other_table_fields") or {}).get("exclusive_select_index"),
        }
        for row in k82_rows
        if (row.get("other_table_fields") or {}).get("exclusive_select_index")
    ]

    # Counts.
    all_pro_indexes_defined = sorted(pro_by_index)
    k82_rows_with_price_index = sum(
        1 for row in k82_rows if (row.get("other_table_fields") or {}).get("price_index")
    )
    linked_price_indexes = sorted({
        link["price_index"] for links in links_by_rein.values() for link in links if link["price_index"]
    })
    exclusive_fixed_count = sum(1 for opt in exclusive_option_by_index.values() if opt["fixed"])
    exclusive_random_count = len(exclusive_option_by_index) - exclusive_fixed_count
    exclusive_referenced_option_indexes = sorted({row["OPTION_INDEX"] for row in exclusive_sub_rows})
    exclusive_unreferenced_option_indexes = sorted(
        set(exclusive_option_by_index) - set(exclusive_referenced_option_indexes)
    )
    exclusive_type_counts = collections.Counter(opt["type"] for opt in exclusive_option_by_index.values())
    counts = {
        "cReinTable_rows": len(rein_rows),
        "cReinTable_ladders": len(ladders),
        "cReinTable_steps_per_ladder": 15,
        "cReinAbilityTable_rows": len(rein_abilities),
        "cReinProTable_rows": len(pro_rows),
        "cReinProTable_indexes": len(pro_rates),
        "cUpgradeTable_rows": len(upgrades),
        "referenced_ability_indexes": len(referenced_ability_indexes),
        "missing_ability_indexes": len(missing_ability_refs),
        "k82_rows_total": len(k82_rows),
        "k82_rows_with_rein_index": k82_rows_with_rein,
        "k82_rows_without_rein_index": len(k82_rows_without_rein),
        "linked_ladders": len(linked_rein),
        "unattached_ladders": len(unattached_rein),
        "linked_pro_indexes": len(pro_indexes_linked),
        "pro_indexes_not_linked": len(set(all_pro_indexes_defined) - pro_indexes_linked),
        "ladders_with_multiple_pro_indexes": len(multi_pro_ladders),
        "k82_rows_with_price_index": k82_rows_with_price_index,
        "linked_price_indexes": len(linked_price_indexes),
        "cItemPriceTable_rows": len(price_tables),
        "cExclusiveOptionMainSelectTable_rows": len(exclusive_main_rows),
        "cExclusiveOptionMainSelectTable_selects": len(exclusive_selects),
        "cExclusiveOptionSubSelectTable_rows": len(exclusive_sub_rows),
        "cExclusiveOptionSubSelectTable_pools": len(exclusive_pools),
        "cExclusiveOptionTable_rows": len(exclusive_option_by_index),
        "cExclusiveOptionTable_fixed": exclusive_fixed_count,
        "cExclusiveOptionTable_random": exclusive_random_count,
        "cExclusiveOptionTable_referenced": len(exclusive_referenced_option_indexes),
        "cExclusiveOptionTable_unreferenced": len(exclusive_unreferenced_option_indexes),
        "cExclusiveReinAbilityTable_rows": exclusive_ladder_meta["count"],
        "cExclusiveReinAbilityTable_indexes": len(exclusive_ladders_raw),
        "k82_rows_with_exclusive_select_index": len(exclusive_rows),
        "k82_exclusive_selects_linked": len(exclusive_select_indexes_used),
        "cReinTable_output_item_ids": len(output_item_ids),
        "cReinTable_output_items_missing_table": len(output_missing_table),
        "cReinTable_output_items_missing_name": len(output_missing_name),
        "cUpgrade_referenced_item_ids": len(upgrade_referenced_ids),
        "cUpgrade_item_ids_missing_item_table": len(upgrade_missing_table),
        "cUpgrade_item_ids_missing_english_name": len(upgrade_missing_name),
        "cUpgrade_families": len({up["family_key"] for up in upgrades}),
    }

    notes = [
        "All values come from local PatchTable_latest.bin tables and K82 equipment rows; nothing is copied from an external wiki.",
        "cReinTable main/bonus ability values come from cReinAbilityTable; unresolved ability indexes keep the raw index and resolved=false.",
        "Rate columns are raw REIN_PRO / REIN_DOUBLE_PRO / REIN_TRIPLE_PRO / REIN_DOWN_PRO / REIN_DOUBLE_DOWN_PRO units. Percent display = units / 10,000 (1,000,000 units = 100%); this scale is INFERRED from the table values and raw units are always kept.",
        "Outcome rule: REIN_PRO is the total success chance. REIN_DOUBLE_PRO and REIN_TRIPLE_PRO are shares of that success. Failure = 100% - success and destroys the item in the calculator; REIN_DOWN_PRO and REIN_DOUBLE_DOWN_PRO are kept raw and are not used as destroy rates.",
        "Cost rule: one selected enhancement stone and the next step VIS price per attempt. Bonus level gains from Mysterious (+2) and Blessed (+3) stop at +15. cReinTable step items and other materials are not priced.",
        "cUpgradeTable rows are artifact upgrade recipes (base artifact at REIN_NUMBER 15 -> result item). They are not regular equipment enhancement steps.",
        "Missing item names mean the ID has no cItemBasicTable row with English TLV text in this local build; it does not prove the game has no such item.",
        "Exclusive options come from cExclusiveOptionMainSelectTable, cExclusiveOptionSubSelectTable, cExclusiveOptionTable and cExclusiveReinAbilityTable. Fixed options have CHECK_FIX_ABILITY=1; random options use the listed sub-select weights (sum 1,000,000). 394 of 399 option rows are referenced by sub-select rows; 5 random REGION options (110-114, Reboldoeux) are not referenced by any select and stay raw. Fixed-option slot usage is not claimed.",
        "cItemAbilityTable random enhancement bonus pools are not exported in this pass; the 33 cReinAbilityTable index gaps stay raw. LOW_PRO/UPPER_PRO value distribution is not modeled.",
    ]

    gaps = {
        "missing_ability_indexes": sorted(missing_ability_refs),
        "missing_ability_examples": [
            {"rein_index": 141001, "step": 6, "raw_index": 1000000001, "type": "RANDOM"}
        ],
        "unattached_rein_indexes": unattached_rein,
        "linked_rein_indexes_missing_from_cReinTable": missing_rein_links,
        "pro_indexes_not_linked_to_k82": sorted(set(all_pro_indexes_defined) - pro_indexes_linked),
        "ladders_with_multiple_pro_indexes": multi_pro_ladders,
        "cReinTable_output_items_missing_table": output_missing_table,
        "cReinTable_output_items_missing_name": output_missing_name,
        "cUpgrade_item_ids_missing_item_table": upgrade_missing_table,
        "cUpgrade_item_ids_missing_english_name": upgrade_missing_name,
        "exclusive_select_index_rows": exclusive_rows,
        "exclusive_option_unreferenced_indexes": exclusive_unreferenced_option_indexes,
        "exclusive_option_scope_note": (
            "Exclusive option tables are decoded. 38 K82 equipment rows link to 25 selects; fixed options "
            "(CHECK_FIX_ABILITY=1) and random sub-select pools are listed with their table weights. "
            "394 of 399 option rows are referenced by sub-select rows; 5 random REGION options (110-114, Reboldoeux) "
            "are not referenced by any select and are not listed. "
            "The tables do not show whether a fixed option uses an EXCLUSIVE_OPTION_COUNT slot; no slot total is claimed. "
            "Reroll duplicate and cost rules are not modeled beyond the user rule that an item cannot hold duplicate options."
        ),
        "scope_note": "Missing means absent from the local tables for this build; it does not prove the game has no such row or item.",
    }

    validation = {"schema": "k85.validation.v1", "source": {
        "file": "PatchTable_latest.bin",
        "bytes": len(raw),
        "sha256": sha256_bytes(raw),
        "matches_reference_sha256": sha256_bytes(raw) == REFERENCE_SHA256 and len(raw) == REFERENCE_BYTES,
    }, "checks": []}

    def add_check(name: str, passed: bool, detail=None) -> None:
        item = {"name": name, "pass": bool(passed)}
        if detail is not None:
            item["detail"] = detail
        validation["checks"].append(item)

    add_check("source_sha256_matches_reference", sha256_bytes(raw) == REFERENCE_SHA256 and len(raw) == REFERENCE_BYTES)
    add_check("cReinTable_count_2340", rein_meta["count"] == 2340, rein_meta["count"])
    add_check("cReinTable_ladders_156_x_15", len(ladders) == 156 and all(l["step_count"] == 15 for l in ladders.values()),
              {"ladders": len(ladders), "rows": len(rein_rows)})
    add_check("cReinAbilityTable_count_1665", ability_meta["count"] == 1665, ability_meta["count"])
    add_check("cReinProTable_count_225_15_indexes", pro_meta["count"] == 225 and len(pro_rates) == 15,
              {"rows": pro_meta["count"], "indexes": len(pro_rates)})
    add_check("cUpgradeTable_count_198", upgrade_meta["count"] == 198, upgrade_meta["count"])
    add_check("all_tables_end_at_expected_offsets", (
        rein_meta["records_end"] == rein_meta["expected_records_end"]
        and ability_meta["records_end"] == ability_meta["expected_records_end"]
        and pro_meta["records_end"] == pro_meta["expected_records_end"]
        and upgrade_meta["records_end"] == upgrade_meta["expected_records_end"]
        and item_table_meta["records_end"] == item_table_meta["expected_records_end"]
        and price_meta["records_end"] == price_meta["expected_records_end"]
        and exclusive_main_meta["records_end"] == exclusive_main_meta["expected_records_end"]
        and exclusive_sub_meta["records_end"] == exclusive_sub_meta["expected_records_end"]
        and exclusive_option_meta["records_end"] == exclusive_option_meta["expected_records_end"]
        and exclusive_ladder_meta["records_end"] == exclusive_ladder_meta["expected_records_end"]
    ), {"rein": rein_meta["records_end"], "ability": ability_meta["records_end"],
        "pro": pro_meta["records_end"], "upgrade": upgrade_meta["records_end"],
        "item": item_table_meta["records_end"], "price": price_meta["records_end"],
        "exclusive_main": exclusive_main_meta["records_end"], "exclusive_sub": exclusive_sub_meta["records_end"],
        "exclusive_option": exclusive_option_meta["records_end"],
        "exclusive_ladder": exclusive_ladder_meta["records_end"]})
    add_check("ability_references_1498_missing_33",
              len(referenced_ability_indexes) == 1498 and len(missing_ability_refs) == 33,
              {"referenced": len(referenced_ability_indexes), "missing": len(missing_ability_refs)})
    add_check("missing_ability_1000000001_preserved",
              1000000001 in missing_ability_refs,
              sorted(missing_ability_refs)[:8])

    light = ladders.get("111001", {})
    add_check("light_sword_111001_main_values",
              light.get("main_values") == [1, 2, 3, 4, 5, 7, 9, 12, 15, 19, 24, 29, 35, 41, 48],
              light.get("main_values"))
    if light.get("steps"):
        s1 = light["steps"][0]
        add_check("light_sword_step1_main_and_outputs",
                  s1["main"]["label"] == "Attack Power" and s1["main"]["enum"] == "ATK_IN"
                  and s1["main"]["value"] == 1
                  and [(o["item_id"], o["name"], o["min_count"], o["max_count"]) for o in s1["outputs"]]
                  == [(4070110001, "Abrasive", 1, 1), (4050210001, "Shiny Weapon Enhance Stone", 0, 1)],
                  {"main": s1["main"], "outputs": s1["outputs"]})
        s6 = next((s for s in light["steps"] if s["step"] == 6), None)
        add_check("light_sword_step6_fix_bonus",
                  bool(s6) and len(s6["bonuses"]) == 1 and s6["bonuses"][0]["type_name"] == "FIX"
                  and s6["bonuses"][0]["resolved"] is True and s6["bonuses"][0]["enum"] == "HIT_IN"
                  and s6["bonuses"][0]["value"] == 1 and s6["bonuses"][0]["raw_index"] == 101010006,
                  s6["bonuses"] if s6 else None)
        s15 = next((s for s in light["steps"] if s["step"] == 15), None)
        add_check("light_sword_step15_fix_bonus_value_10",
                  bool(s15) and s15["bonuses"] and s15["bonuses"][0]["value"] == 10,
                  s15["bonuses"] if s15 else None)
    else:
        add_check("light_sword_step1_main_and_outputs", False, "ladder 111001 missing")

    bow = ladders.get("141001", {})
    add_check("ladder_141001_main_values",
              bow.get("main_values") == [4, 8, 12, 16, 20, 27, 36, 46, 58, 71, 86, 102, 120, 139, 160],
              bow.get("main_values"))
    if bow.get("steps"):
        s6 = next((s for s in bow["steps"] if s["step"] == 6), None)
        add_check("ladder_141001_step6_random_unresolved_preserved",
                  bool(s6) and s6["bonuses"] and s6["bonuses"][0]["type_name"] == "RANDOM"
                  and s6["bonuses"][0]["resolved"] is False and s6["bonuses"][0]["raw_index"] == 1000000001,
                  s6["bonuses"] if s6 else None)
    armor = ladders.get("210101", {})
    if armor.get("steps"):
        s1 = armor["steps"][0]
        add_check("armor_210101_step1_defense_and_outputs",
                  s1["main"]["enum"] == "DEF_IN" and s1["main"]["value"] == 1
                  and [(o["item_id"], o["name"]) for o in s1["outputs"]]
                  == [(4070110002, "Piece of Leather"), (4050310001, "Shiny Armor Enhance Stone")],
                  {"main": s1["main"], "outputs": s1["outputs"]})
        outputs_210 = [(o["item_id"], o["min_count"], o["max_count"]) for o in s1["outputs"]]
        add_check("armor_210101_step1_leather_1_1",
                  (4070110002, 1, 1) in outputs_210,
                  outputs_210)
    else:
        add_check("armor_210101_step1_defense_and_outputs", False, "ladder 210101 missing")
    armor2 = ladders.get("230101", {})
    if armor2.get("steps"):
        s1 = armor2["steps"][0]
        add_check("armor_230101_step1_leather_range_8_10",
                  any(o["item_id"] == 4070110002 and o["min_count"] == 8 and o["max_count"] == 10
                      for o in s1["outputs"])
                  and any(o["item_id"] == 4050310001 and o["name"] == "Shiny Armor Enhance Stone"
                          for o in s1["outputs"]),
                  [(o["item_id"], o["name"], o["min_count"], o["max_count"]) for o in s1["outputs"]])
    else:
        add_check("armor_230101_step1_leather_range_8_10", False, "ladder 230101 missing")
    add_check("output_item_missing_table_4070140032",
              output_missing_table == [4070140032], output_missing_table)

    pro111 = pro_rates.get("111001", {})
    if pro111.get("steps"):
        p1 = pro111["steps"][0]
        p6 = next((s for s in pro111["steps"] if s["step"] == 6), None)
        add_check("pro_111001_step1_rates",
                  [p1["success_units"], p1["double_units"], p1["triple_units"], p1["down_units"], p1["double_down_units"]]
                  == [1000000, 500000, 200000, 0, 0],
                  {k: p1[k] for k in ("step", "success_units", "double_units", "triple_units", "down_units", "double_down_units")})
        add_check("pro_111001_step6_rates",
                  bool(p6) and [p6["success_units"], p6["double_units"], p6["triple_units"], p6["down_units"], p6["double_down_units"]]
                  == [850000, 250000, 100000, 250000, 500000],
                  {k: p6[k] for k in ("step", "success_units", "double_units", "triple_units", "down_units", "double_down_units")} if p6 else None)
        add_check("pro_111001_step1_success_pct_100", p1["success_pct"] == 100.0, p1["success_pct"])
    pro211 = pro_rates.get("211001", {})
    if pro211.get("steps"):
        p1 = pro211["steps"][0]
        add_check("pro_211001_step1_rates",
                  [p1["success_units"], p1["double_units"], p1["triple_units"], p1["down_units"], p1["double_down_units"]]
                  == [1000000, 400000, 200000, 0, 0],
                  {k: p1[k] for k in ("step", "success_units", "double_units", "triple_units", "down_units", "double_down_units")})

    first_upgrade = upgrades[0] if upgrades else None
    add_check("upgrade_first_row_110910001",
              bool(first_upgrade) and first_upgrade["upgrade_index"] == 110910001
              and first_upgrade["base_item"]["item_id"] == 5010910001
              and first_upgrade["base_item"]["name"] == "Black Half-Cape"
              and first_upgrade["result_item"]["item_id"] == 5010920001
              and first_upgrade["result_item"]["name"] == "Black Half-Cape"
              and first_upgrade["price"] == {"type": 103, "enum": "VIS", "value": 2000}
              and first_upgrade["flags"] == {"check_result_enchant": True, "check_result_reoption": False, "check_result_exclusive_reoption": False},
              {k: first_upgrade[k] for k in ("upgrade_index", "base_item", "result_item", "price", "flags")} if first_upgrade else None)
    if first_upgrade:
        mats = [(m["slot"], [(i["item_id"], i["name"]) for i in m["items"]], m["count"],
                 m["requirement"]["enum"] if m["requirement"] else None,
                 m["requirement"]["value"] if m["requirement"] else None)
                for m in first_upgrade["materials"]]
        add_check("upgrade_first_row_materials",
                  mats[0] == (1, [(5010910001, "Black Half-Cape")], 1, "REIN_NUMBER", 15)
                  and mats[1] == (2, [(4051610001, "General Artifact Piece")], 5, None, None)
                  and mats[2] == (3, [(4051710001, "General Artifact Dust")], 10, None, None),
                  mats)
    add_check("upgrade_table_patterns",
              len({up["category"] for up in upgrades}) == 1
              and all(up["category"] == "artifact_upgrade" for up in upgrades)
              and all(up["price"]["type"] == 103 for up in upgrades)
              and all(up["materials"][0]["requirement"]["type"] == 2 and up["materials"][0]["requirement"]["value"] == 15 for up in upgrades)
              and all(up["flags"]["check_result_enchant"] and not up["flags"]["check_result_reoption"] and not up["flags"]["check_result_exclusive_reoption"] for up in upgrades)
              and all(up["result_rein_value"] == 0 for up in upgrades),
              {"rows": len(upgrades)})
    transitions = collections.Counter(
        (str(up["base_item"]["item_id"])[:6], str(up["result_item"]["item_id"])[:6]) for up in upgrades
    )
    add_check("upgrade_transition_counts_10_10_89_89",
              dict(transitions) == {("501091", "501092"): 10, ("501092", "501093"): 10,
                                    ("501093", "501094"): 89, ("501094", "501095"): 89},
              {f"{a}->{b}": c for (a, b), c in sorted(transitions.items())})
    add_check("upgrade_referenced_items_369_missing_table_326",
              len(upgrade_referenced_ids) == 369 and len(upgrade_missing_table) == 326,
              {"referenced": len(upgrade_referenced_ids), "missing_table": len(upgrade_missing_table)})

    add_check("k82_join_1266_rows_75_ladders_10_pro_indexes",
              k82_rows_with_rein == 1266 and len(linked_rein) == 75 and len(pro_indexes_linked) == 10,
              {"rows": k82_rows_with_rein, "ladders": len(linked_rein), "pro_indexes": len(pro_indexes_linked)})
    add_check("k82_rows_without_rein_84", len(k82_rows_without_rein) == 84, len(k82_rows_without_rein))
    add_check("linked_ladders_all_exist_in_cReinTable", not missing_rein_links, missing_rein_links)
    add_check("unattached_ladders_81", len(unattached_rein) == 81, len(unattached_rein))
    add_check("multi_pro_ladders_3", len(multi_pro_ladders) == 3,
              [x["rein_index"] for x in multi_pro_ladders])
    add_check("pro_indexes_not_linked_5", len(set(all_pro_indexes_defined) - pro_indexes_linked) == 5,
              sorted(set(all_pro_indexes_defined) - pro_indexes_linked))
    add_check("exclusive_select_rows_38", len(exclusive_rows) == 38, len(exclusive_rows))
    wrath_step10 = next(
        (step for step in pro_rates.get("111001", {}).get("steps", []) if step.get("step") == 10),
        None,
    )
    wrath_shiny = rate_outcome_pct(wrath_step10, "shiny") if wrath_step10 else None
    wrath_mysterious = rate_outcome_pct(wrath_step10, "mysterious") if wrath_step10 else None
    wrath_blessed = rate_outcome_pct(wrath_step10, "blessed") if wrath_step10 else None
    add_check("cItemPriceTable_12_rows_1001_1007_vis_steps",
              len(price_tables) == 12
              and price_tables.get("1001", {}).get("vis_steps") == [1000] * 15
              and price_tables.get("1007", {}).get("vis_steps")
              == [2000000, 2000000, 4000000, 4000000, 4000000, 10000000, 10000000, 10000000,
                  20000000, 20000000, 20000000, 36000000, 36000000, 36000000, 60000000]
              and price_tables.get("1007", {}).get("exclusive_reoption_price") == 10000000,
              {k: price_tables[k]["vis_steps"] for k in ("1001", "1007") if k in price_tables})
    group_sums_ok = all(
        sum(group["pro"] for group in select["groups"]) == RATE_SCALE
        for select in exclusive_selects.values()
    )
    add_check("cExclusive_main_38_selects_25_group_pro_1m",
              len(exclusive_main_rows) == 38 and len(exclusive_selects) == 25 and group_sums_ok,
              {"rows": len(exclusive_main_rows), "selects": len(exclusive_selects), "group_sums_ok": group_sums_ok})
    pool_weights_ok = True
    pool_fixed_ok = True
    pool_no_duplicates = True
    for pool in exclusive_pools.values():
        if pool["random_pro_total"] != RATE_SCALE:
            pool_weights_ok = False
        if any(opt["pro"] != RATE_SCALE for opt in pool["fixed_options"]):
            pool_fixed_ok = False
        ids = [opt["option_index"] for opt in pool["fixed_options"]] + [opt["option_index"] for opt in pool["random_pool"]]
        if len(ids) != len(set(ids)):
            pool_no_duplicates = False
    add_check("cExclusive_sub_394_pools_38_random_weights_1m",
              len(exclusive_sub_rows) == 394 and len(exclusive_pools) == 38 and pool_weights_ok
              and pool_fixed_ok and pool_no_duplicates,
              {"rows": len(exclusive_sub_rows), "pools": len(exclusive_pools),
               "random_weights_ok": pool_weights_ok, "fixed_pro_1m": pool_fixed_ok,
               "no_duplicate_options": pool_no_duplicates})
    expected_type_counts = {2: 2, 3: 23, 4: 234, 5: 25, 6: 35, 7: 70, 8: 10}
    add_check("cExclusive_options_399_fixed_26_types",
              len(exclusive_option_by_index) == 399 and exclusive_fixed_count == 26
              and exclusive_random_count == 373
              and dict(sorted(exclusive_type_counts.items())) == expected_type_counts,
              {"options": len(exclusive_option_by_index), "fixed": exclusive_fixed_count,
               "types": dict(sorted(exclusive_type_counts.items()))})
    add_check("exclusive_options_394_referenced_5_unreferenced",
              len(exclusive_referenced_option_indexes) == 394
              and exclusive_unreferenced_option_indexes == [110, 111, 112, 113, 114]
              and len(exclusive_option_by_index) - len(exclusive_unreferenced_option_indexes) == 394
              and all(not exclusive_option_by_index[i]["fixed"] for i in exclusive_unreferenced_option_indexes),
              {"referenced": len(exclusive_referenced_option_indexes),
               "unreferenced": exclusive_unreferenced_option_indexes})
    add_check("cExclusiveReinAbility_4672_292x16",
              exclusive_ladder_meta["count"] == 4672 and len(exclusive_ladders_raw) == 292
              and all(len(l["values"]) == 16 for l in exclusive_ladders_raw.values()),
              {"rows": exclusive_ladder_meta["count"], "indexes": len(exclusive_ladders_raw)})
    add_check("exclusive_options_399_join_ladders",
              len(exclusive_option_by_index) == 399
              and exclusive_option_by_index[101]["ladder_index"] == 1
              and exclusive_option_by_index[400010101]["ladder_index"] == 401
              and exclusive_option_by_index[500110101]["ladder_index"] == 500110101,
              {"option_101": exclusive_option_by_index[101]["ladder_index"],
               "option_400010101": exclusive_option_by_index[400010101]["ladder_index"],
               "option_500110101": exclusive_option_by_index[500110101]["ladder_index"]})
    add_check("k82_exclusive_38_rows_25_selects_join",
              len(exclusive_gear_rows) == 38 and len(exclusive_select_indexes_used) == 25
              and all(str(idx) in exclusive_selects for idx in exclusive_select_indexes_used)
              and sum(len(select["gear"]) for select in exclusive_selects.values()) == 38,
              {"rows": len(exclusive_gear_rows), "selects": len(exclusive_select_indexes_used),
               "selects_joined": sum(len(select["gear"]) for select in exclusive_selects.values())})
    add_check("wrath_step10_outcome_example",
              bool(wrath_step10)
              and wrath_step10["success_pct"] == 45.0
              and wrath_step10["double_pct"] == 10.0
              and wrath_step10["triple_pct"] == 5.0
              and wrath_shiny["plus1_pct"] == 45.0 and wrath_shiny["destroy_pct"] == 55.0
              and wrath_mysterious["plus1_pct"] == 40.5 and wrath_mysterious["plus2_pct"] == 4.5
              and wrath_mysterious["destroy_pct"] == 55.0
              and wrath_blessed["plus3_pct"] == 2.25 and wrath_blessed["plus2_pct"] == 4.5
              and wrath_blessed["plus1_pct"] == 38.25 and wrath_blessed["destroy_pct"] == 55.0,
              {"shiny": wrath_shiny, "mysterious": wrath_mysterious, "blessed": wrath_blessed})
    add_check("bonus_no_overshoot_step15_and_step14",
              all(
                  step["double_pct"] == 0.0 and step["triple_pct"] == 0.0
                  for pro in pro_rates.values()
                  for step in pro["steps"] if step["step"] == 15
              )
              and all(
                  step["triple_pct"] == 0.0
                  for pro in pro_rates.values()
                  for step in pro["steps"] if step["step"] == 14
              ),
              {"checked_rate_sets": len(pro_rates)})
    add_check("material_names_resolved",
              item_info(4070110001)["name"] == "Abrasive"
              and item_info(4070110002)["name"] == "Piece of Leather"
              and item_info(4050210001)["name"] == "Shiny Weapon Enhance Stone"
              and item_info(4050310001)["name"] == "Shiny Armor Enhance Stone"
              and item_info(4051610001)["name"] == "General Artifact Piece"
              and item_info(4051710001)["name"] == "General Artifact Dust"
              and item_info(4051710003)["name"] == "Exclusive Artifact Dust"
              and item_info(5010910001)["name"] == "Black Half-Cape",
              {str(i): item_info(i)["name"] for i in (4070110001, 4070110002, 4050210001, 4050310001, 4051610001, 4051710001, 4051710003, 5010910001)})

    validation["all_checks_pass"] = all(c["pass"] for c in validation["checks"])
    validation["counts"] = counts

    tables = {
        "cReinTable": rein_meta,
        "cReinAbilityTable": ability_meta,
        "cReinProTable": pro_meta,
        "cUpgradeTable": upgrade_meta,
        "cItemPriceTable": price_meta,
        "cExclusiveOptionMainSelectTable": exclusive_main_meta,
        "cExclusiveOptionSubSelectTable": exclusive_sub_meta,
        "cExclusiveOptionTable": exclusive_option_meta,
        "cExclusiveReinAbilityTable": exclusive_ladder_meta,
        "cItemBasicTable": item_table_meta,
        "tlv_item_names": {"keys_with_merged_locales": len(tlv_names), "english_slots": list(ENGLISH_LOCALE_SLOTS)},
    }
    rules = {
        "success": "REIN_PRO is the total success chance per attempt.",
        "shares": "REIN_DOUBLE_PRO and REIN_TRIPLE_PRO are shares of success. Mysterious adds +2 on success * double share and the rest of success adds +1. Blessed adds +3 on success * triple share, +2 on success * double share, and the rest of success adds +1.",
        "failure": "Failure chance = 100% - success. A failed attempt destroys the item in this calculator.",
        "down_columns": "REIN_DOWN_PRO and REIN_DOUBLE_DOWN_PRO stay raw. They are not used as destroy rates; for Wrath of the Dead +9 -> +10 the destroy chance is 55% (100% - 45%).",
        "stones": STONE_RULES,
        "stone_use": "One selected stone per attempt.",
        "cost": "VIS cost per attempt = the next step REIN_PRICE_VALUE from cItemPriceTable for the item's price_index. Other materials and cReinTable step items are not priced.",
        "cap": "Bonus level gains stop at +15; from +13 a +3 success reaches +15.",
        "exclusive": "Fixed options use CHECK_FIX_ABILITY=1. Each select group has its own random sub-select pool; random weights sum to 1,000,000 per pool. Duplicate options are not allowed on one item (user rule). Fixed-option slot usage is not claimed.",
    }

    full = {
        "schema": "k85.enhancement.v1",
        "source": {
            "file": "PatchTable_latest.bin",
            "bytes": len(raw),
            "sha256": sha256_bytes(raw),
            "matches_reference_sha256": sha256_bytes(raw) == REFERENCE_SHA256,
            "k82_source": "data/research/k82_equipment_base_stats_pipeline/outputs/k82_equipment_base_stats.json",
            "k82_sha256": sha256_bytes(K82_INPUT.read_bytes()),
            "ability_type_map_sha256": sha256_bytes(ABILITY_MAP_PATH.read_bytes()),
        },
        "tables": tables,
        "counts": counts,
        "notes": notes,
        "labels": {
            "rein_ability_types": {str(k): v for k, v in REIN_ABILITY_TYPES.items()},
            "require_types": {str(k): v for k, v in REQUIRE_TYPES.items()},
            "currencies": {str(k): v for k, v in CURRENCIES.items()},
            "rate_scale": RATE_SCALE,
            "rate_pct_note": "Percent display uses units / 10,000 (1,000,000 units = 100%); the scale is inferred from table values and raw units are kept.",
            "stat_order": STAT_ORDER,
            "exclusive_option_types": {str(k): v for k, v in EXCLUSIVE_OPTION_TYPES.items()},
            "stones": STONE_RULES,
        },
        "rules": rules,
        "ladders": ladders,
        "pro_rates": pro_rates,
        "price_tables": price_tables,
        "exclusive_ladders": {str(k): v["values"] for k, v in sorted(exclusive_ladders_raw.items())},
        "exclusive_options": list(exclusive_option_by_index.values()),
        "exclusive_selects": exclusive_selects,
        "exclusive_gear": {str(row["item_id"]): row for row in exclusive_gear_rows},
        "upgrades": upgrades,
        "gaps": gaps,
        "validation": {
            "all_checks_pass": validation["all_checks_pass"],
            "checks": validation["checks"],
        },
    }

    # CSV rows.
    step_csv = []
    for ladder in ladders.values():
        for step in ladder["steps"]:
            bonus_text = "; ".join(
                f"{b['type_name']}:{b['raw_index']}={b['enum'] or 'UNRESOLVED'}:{b['value'] if b['value'] is not None else ''}"
                for b in step["bonuses"]
            )
            out_text = "; ".join(
                f"{o['item_id']}:{o['display_name']}:{o['min_count']}-{o['max_count']}" for o in step["outputs"]
            )
            step_csv.append({
                "rein_index": ladder["rein_index"],
                "step": step["step"],
                "item_value": step["item_value"],
                "main_ability_index": step["main"]["index"],
                "main_resolved": step["main"]["resolved"],
                "main_ability_type": step["main"]["ability_type"],
                "main_enum": step["main"]["enum"],
                "main_label": step["main"]["label"],
                "main_value": step["main"]["value"],
                "bonuses": bonus_text,
                "outputs": out_text,
                "random_item_group": step["random_item_group"],
                "random_item_count": step["random_item_count"],
                "attached_item_count": ladder["attached_count"],
                "pro_indexes": "|".join(str(x) for x in ladder["pro_indexes"]),
                "source_offset": step["source_offset"],
            })
    pro_csv = []
    for pro in pro_rates.values():
        for step in pro["steps"]:
            pro_csv.append({
                "pro_index": pro["pro_index"],
                **{k: step[k] for k in ("step", "success_units", "double_units", "triple_units",
                                         "down_units", "double_down_units", "success_pct", "double_pct",
                                         "triple_pct", "down_pct", "double_down_pct", "source_offset")},
            })
    upgrade_csv = []
    for up in upgrades:
        upgrade_csv.append({
            "upgrade_index": up["upgrade_index"],
            "category": up["category"],
            "family_key": up["family_key"],
            "base_item_id": up["base_item"]["item_id"],
            "base_item_name": up["base_item"]["name"] or "",
            "requirement_type": up["requirement"]["enum"] if up["requirement"] else "",
            "requirement_value": up["requirement"]["value"] if up["requirement"] else "",
            "price_type": up["price"]["enum"],
            "price_value": up["price"]["value"],
            "materials": "; ".join(
                f"slot{m['slot']}:" + "|".join(str(i["item_id"]) for i in m["items"]) + f" x{m['count']}"
                + (f" ({m['requirement']['enum']} {m['requirement']['value']})" if m["requirement"] else "")
                for m in up["materials"]
            ),
            "result_item_id": up["result_item"]["item_id"],
            "result_item_name": up["result_item"]["name"] or "",
            "result_rein_value": up["result_rein_value"],
            "check_result_enchant": up["flags"]["check_result_enchant"],
            "check_result_reoption": up["flags"]["check_result_reoption"],
            "check_result_exclusive_reoption": up["flags"]["check_result_exclusive_reoption"],
            "source_offset": up["source_offset"],
        })
    link_csv = []
    for rein_index in linked_rein:
        for link in sorted(links_by_rein[rein_index], key=lambda x: x["item_id"]):
            link_csv.append({
                "rein_index": rein_index,
                "item_id": link["item_id"],
                "item_name": link["name"],
                "category": link["category"],
                "equip_type": link["equip_type"],
                "set_index": link["set_index"],
                "pro_index": link["pro_index"],
                "price_index": link["price_index"],
                "exclusive_option_count": link["exclusive_option_count"],
                "exclusive_select_index": link["exclusive_select_index"],
            })
    csv_data = {"steps": step_csv, "pro": pro_csv, "upgrades": upgrade_csv, "links": link_csv}
    return full, validation, gaps, csv_data


def main() -> int:
    global K82_INPUT, ALLOW_CONTENT_DRIFT
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--k82-source", type=Path, default=K82_INPUT,
                        help="Path to k82_equipment_base_stats.json")
    parser.add_argument(
        "--allow-content-drift", action="store_true",
        help="Keep exit code 0 when only legacy snapshot checks fail (updater use).",
    )
    args = parser.parse_args()
    K82_INPUT = args.k82_source
    ALLOW_CONTENT_DRIFT = args.allow_content_drift

    raw = args.input.read_bytes()
    full, validation, _gaps, csv_data = build_payload(raw)
    out = args.out_dir
    write_json(out / "k85_enhancement.json", full)
    write_json(out / "k85_validation.json", validation)
    write_csv(out / "k85_rein_steps.csv", [
        "rein_index", "step", "item_value", "main_ability_index", "main_resolved",
        "main_ability_type", "main_enum", "main_label", "main_value", "bonuses",
        "outputs", "random_item_group", "random_item_count", "attached_item_count",
        "pro_indexes", "source_offset",
    ], csv_data["steps"])
    write_csv(out / "k85_rein_pro.csv", [
        "pro_index", "step", "success_units", "double_units", "triple_units",
        "down_units", "double_down_units", "success_pct", "double_pct", "triple_pct",
        "down_pct", "double_down_pct", "source_offset",
    ], csv_data["pro"])
    write_csv(out / "k85_upgrades.csv", [
        "upgrade_index", "category", "family_key", "base_item_id", "base_item_name",
        "requirement_type", "requirement_value", "price_type", "price_value",
        "materials", "result_item_id", "result_item_name", "result_rein_value",
        "check_result_enchant", "check_result_reoption", "check_result_exclusive_reoption",
        "source_offset",
    ], csv_data["upgrades"])
    write_csv(out / "k85_equipment_links.csv", [
        "rein_index", "item_id", "item_name", "category", "equip_type", "set_index",
        "pro_index", "price_index", "exclusive_option_count", "exclusive_select_index",
    ], csv_data["links"])

    print(json.dumps(full["counts"], indent=2))
    if not validation["all_checks_pass"]:
        failed = [c["name"] for c in validation["checks"] if not c["pass"]]
        message = "K85 validation failed: " + ", ".join(failed)
        if args.allow_content_drift:
            print("WARNING (content drift allowed): " + message, file=sys.stderr)
        else:
            raise SystemExit(message)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
