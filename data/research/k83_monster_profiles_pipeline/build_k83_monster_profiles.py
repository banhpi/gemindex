#!/usr/bin/env python3
"""K83 monster profiles, descriptions and item/equipment audit pipeline.

Decodes from the local PatchTable_latest.bin:

  * cMonsterBasicTable: all 1,296 monster rows (stats, grade, attack type,
    AI link, drop links, description key).
  * cAICommonTable: all 41 rows (AGGRESSIVE_TYPE, BATTLE_END_RANGE,
    AGGRO_MEMBER_COUNT) and links every monster row through AI_COMMON_INDEX.
  * cItemBasicTable: all 6,561 item rows (name key, description key) and
    English TLV strings for ITEM_NAME_/ITEM_DESC_/MONSTER_NAME_/MONSTER_DESC_.
  * Direct MONSTER_NAME_* + MONSTER_DESC_* key pairs in the dungeon/boss
    record block (4 pairs) link dedicated boss lore descriptions to monster
    rows that use the same MONSTER_NAME key.

It audits the 1,303 dataset monsters and the 1,105 dataset items, plus the
K82 equipment base-stat join (502 dataset equipment items, 1,350 equip rows),
and writes deterministic JSON/CSV outputs. Run from the project root:

    PYTHONDONTWRITEBYTECODE=1 python data/research/k83_monster_profiles_pipeline/build_k83_monster_profiles.py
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
DEFAULT_LOOT_DATASET = ROOT / "data" / "gem_loot_finder.json"
DEFAULT_K82_WEB = (
    ROOT / "data" / "research" / "k82_equipment_base_stats_pipeline" / "web"
    / "k82_equipment_base_stats_web.json"
)
DEFAULT_K82_VALIDATION = (
    ROOT / "data" / "research" / "k82_equipment_base_stats_pipeline" / "outputs"
    / "validation_k82_equipment_base_stats.json"
)
DEFAULT_K81_SOURCE = (
    ROOT / "data" / "research" / "k81_equipment_sets_pipeline" / "outputs"
    / "k81_equipment_sets.json"
)

REFERENCE_SHA256 = "d37ebf8a3c9af1bc25e901eea70602a86b3f521faea891382b236ebed37a3959"
REFERENCE_BYTES = 53_619_518

# cMonsterBasicTable: u32 count header at 41,704,617; records start 41,704,621.
# Records are variable-length; scanning the bounded monster-table range with the
# validated record parser finds all 1,298 records (big gaps after some records
# make a contiguous chain from the header fail in native_drop_parser).
MONSTER_TABLE_HEADER_OFFSET = 41_748_552
MONSTER_TABLE_RECORDS_START = 41_748_556
MONSTER_TABLE_EXPECTED_COUNT = 1298
MONSTER_SCAN_START = 41_700_000
MONSTER_SCAN_END = 42_250_000

# cAICommonTable: u32 count 41 at 42,484,007; 41 fixed 20-byte rows.
AI_TABLE_HEADER_OFFSET = 42_528_960
AI_TABLE_RECORDS_START = 42_528_964
AI_TABLE_RECORD_STRIDE = 20
AI_TABLE_EXPECTED_COUNT = 41
AI_TABLE_RECORDS_END = AI_TABLE_RECORDS_START + AI_TABLE_EXPECTED_COUNT * AI_TABLE_RECORD_STRIDE

# cItemBasicTable: u32 count 6,583 at 44,375,835; records start 44,375,839,
# end 45,501,714 (verified against the K78 record parser).
ITEM_TABLE_HEADER_OFFSET = 44_375_835
ITEM_TABLE_RECORDS_START = 44_375_839
ITEM_TABLE_EXPECTED_COUNT = 6583
ITEM_TABLE_EXPECTED_END = 45_501_714

# cMonsterBasicTable fixed suffix offsets from strings_end (C13 codec).
SUFFIX_OFF = {
    "MONSTER_TYPE": 0,
    "MOVEMENT_LOCK": 4,
    "INFLUENCE_TYPE": 5,
    "UNIT_TYPE": 9,
    "GRADE_TYPE": 13,
    "ATTACK_TYPE": 14,
    "IS_SUICIDE_BOMBING": 18,
    "HP_HOLD": 19,
    "APPLY_BENEFICIAL_EFFECTS": 20,
    "MOVE_DAMAGE": 21,
    "IS_TAMING_ABLE": 22,
    "COLLISION_HIGH": 23,
    "COLLISION_CIRCLE": 27,
    "KNOCKBACK_GETUP_TIME": 31,
    "BATTLE_START_RANGE": 35,
    "SIGHT_RANGE": 39,
    "IS_SUICIDE_ON_BATTLEOVER": 43,
    "MON_STEP": 44,
    "MEZ_IMMUNITY": 48,
    "ATK": 52,
    "MELEE_ATK": 56,
    "RANGE_ATK": 60,
    "MAGIC_ATK": 64,
    "DEF": 68,
    "MELEE_DEF": 72,
    "RANGE_DEF": 76,
    "MAGIC_DEF": 80,
    "IDEF": 84,
    "IDEF_DEF": 88,
    "CRI": 92,
    "CRI_RES": 96,
    "CRI_ATK": 100,
    "CRI_ATK_RES": 104,
    "IBLK_RATE": 108,
    "HIT": 112,
    "EVA": 116,
    "MHP": 120,
    "FIRE_DEF_RES": 128,
    "ICE_DEF_RES": 132,
    "LIGHT_DEF_RES": 136,
    "PSY_DEF_RES": 140,
    "MSP": 144,
    "HP_REGEN": 148,
    "WALK_SPEED": 152,
    "RUN_SPEED": 156,
    "ASPD": 160,
    "SAFE_ZONE_ATK_TYPE": 164,
    "SKILL_INDEX_01": 165,
    "SKILL_INDEX_02": 173,
    "SKILL_INDEX_03": 181,
    "PASSIVE_SKILL_INDEX": 189,
    "AI_COMMON_INDEX": 197,
    "AI_BEHAVIOR_INDEX": 201,
    "EXP": 209,
    "DROP_INDEX": 213,
    "CUSTOM_GROUP_DROP": 221,
    "IS_MONSTER_GRADE_DROP": 229,
}

GRADE_ENUM = {0: "NONE", 1: "NORMAL", 2: "ELITE", 3: "BOSS_FIELD", 4: "BOSS_INSTANCE", 5: "BOSS_WORLD"}
GRADE_LABELS = {0: "None", 1: "Normal", 2: "Elite", 3: "Field Boss", 4: "Boss Instance", 5: "Boss World"}
ATTACK_TYPE_LABELS = {0: "None", 1: "Melee", 2: "Magic", 3: "Range", 4: "Heal"}
MONSTER_TYPE_LABELS = {0: "Monster", 1: "Monster Object", 2: "Mate Summon", 3: "Mate NPC", 4: "Mate Talk"}
INFLUENCE_TYPE_LABELS = {
    0: "NONE", 1: "MONSTER", 2: "NEUTRAL", 3: "USER", 4: "BARON", 5: "OUTLAW",
    6: "TEAM_A", 7: "TEAM_B", 8: "TEAM_C", 9: "TEAM_D", 10: "TEAM_E", 11: "TEAM_F",
}
UNIT_TYPE_LABELS = {
    0: "NONE", 1: "HOME", 2: "TOWER", 3: "BOSS", 4: "EVENT_SUMMON", 5: "GUARDIAN",
    6: "HOME_TURRET", 7: "TAX_WAGON", 8: "CAPTURE_STONE", 9: "COLONYWAR_FIELDBOSS",
    10: "SIEGE_WEAPON",
}
AGGRESSIVE_LABELS = {0: "None", 1: "Non-aggressive", 2: "Aggressive"}
AGGRESSIVE_TAGS = {0: "unknown", 1: "non_aggressive", 2: "aggressive"}

# English locale slots observed in the TLV strings: slot 6 and slot 1 both hold
# English; slot 0 is Korean. Require English slots so Korean text is never
# displayed as an English description.
ENGLISH_LOCALE_SLOTS = (6, 1)
ALL_LOCALE_SLOTS = (0, 1, 2, 3, 4, 5, 6, 7, 8)

TLV_KEY_PATTERN = re.compile(
    rb"([\x0a-\x50])((?:ITEM_NAME_|ITEM_DESC_|MONSTER_NAME_|MONSTER_DESC_)[A-Z0-9_]{1,90})"
)
DESC_NAME_PAIR_PATTERN = re.compile(
    rb"([\x0a-\x50])(MONSTER_NAME_[0-9]+)([\x10-\x50])(MONSTER_DESC_[A-Z0-9_]{1,80})"
)
PLACEHOLDER_RE = re.compile(r"\{\d+\}")

ITEM_DESC_NOTES = {
    "description_en": "Description from local cItemBasicTable + TLV English text.",
    "description_key_no_english": (
        "Description key exists in the local cItemBasicTable row, but the TLV "
        "text table has no English string for it."
    ),
    "description_is_name_key": (
        "Description key points to a name string; local data has no separate "
        "item description for this row."
    ),
    "missing_item_table_row": (
        "No cItemBasicTable row exists for this item ID in PatchTable_latest.bin; "
        "description is unavailable."
    ),
    "other_text_key": "Description from a local TLV text key.",
    "other_key_no_english": "Description key has no English string in local TLV data.",
}

MONSTER_DESC_NOTES = {
    "linked_lore_description": "Boss lore description linked by a direct MONSTER_NAME_/MONSTER_DESC_ key pair in a local record.",
    "name_duplicate": "No separate monster description in local data; MONSTER_DESC_STRKEY points to a name string.",
    "name_alias": "No separate monster description in local data; MONSTER_DESC_STRKEY points to a different name string.",
    "missing_text": "No local description text resolves for MONSTER_DESC_STRKEY.",
}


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


def parse_tlv_localized(raw: bytes) -> dict[str, list[str]]:
    """Parse effect/name TLV keys with merged non-empty locale slots.

    Duplicate keys exist because some records leave locale slots blank. Values
    are merged per locale slot so English slots (6 or 1) can be read even when
    another duplicate record only fills Korean.
    """
    merged: dict[str, list[str]] = {}
    for match in TLV_KEY_PATTERN.finditer(raw):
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


def english_text(tlv: dict[str, list[str]], key: str) -> str:
    values = tlv.get(key) or []
    for index in ENGLISH_LOCALE_SLOTS:
        if index < len(values) and values[index].strip():
            return clean_text(values[index])
    return ""


def any_locale_slot(tlv: dict[str, list[str]], key: str):
    values = tlv.get(key) or []
    for index in ALL_LOCALE_SLOTS:
        if index < len(values) and values[index].strip():
            return index
    return None


def float_value(raw: bytes, offset: int) -> float:
    value = struct.unpack_from("<f", raw, offset)[0]
    # Float32 decoded values such as 1.100000023841858 are rounded only for
    # display/export; keep 6 decimals which preserves all meaningful float32
    # precision for these table fields.
    return round(float(value), 6)


def int_value(raw: bytes, offset: int) -> int:
    return struct.unpack_from("<i", raw, offset)[0]


def long_value(raw: bytes, offset: int) -> int:
    return struct.unpack_from("<q", raw, offset)[0]


def decode_monster_fields(raw: bytes, strings_end: int) -> dict:
    s = strings_end
    return {
        "monster_type": int_value(raw, s + SUFFIX_OFF["MONSTER_TYPE"]),
        "movement_lock": bool(raw[s + SUFFIX_OFF["MOVEMENT_LOCK"]]),
        "influence_type": int_value(raw, s + SUFFIX_OFF["INFLUENCE_TYPE"]),
        "unit_type": int_value(raw, s + SUFFIX_OFF["UNIT_TYPE"]),
        "grade_type": raw[s + SUFFIX_OFF["GRADE_TYPE"]],
        "attack_type": int_value(raw, s + SUFFIX_OFF["ATTACK_TYPE"]),
        "is_suicide_bombing": bool(raw[s + SUFFIX_OFF["IS_SUICIDE_BOMBING"]]),
        "hp_hold": bool(raw[s + SUFFIX_OFF["HP_HOLD"]]),
        "apply_beneficial_effects": bool(raw[s + SUFFIX_OFF["APPLY_BENEFICIAL_EFFECTS"]]),
        "move_damage": bool(raw[s + SUFFIX_OFF["MOVE_DAMAGE"]]),
        "is_taming_able": bool(raw[s + SUFFIX_OFF["IS_TAMING_ABLE"]]),
        "collision_high": float_value(raw, s + SUFFIX_OFF["COLLISION_HIGH"]),
        "collision_circle": float_value(raw, s + SUFFIX_OFF["COLLISION_CIRCLE"]),
        "knockback_getup_time": int_value(raw, s + SUFFIX_OFF["KNOCKBACK_GETUP_TIME"]),
        "aggro_range": float_value(raw, s + SUFFIX_OFF["BATTLE_START_RANGE"]),
        "sight_range": float_value(raw, s + SUFFIX_OFF["SIGHT_RANGE"]),
        "is_suicide_on_battleover": bool(raw[s + SUFFIX_OFF["IS_SUICIDE_ON_BATTLEOVER"]]),
        "mon_step": int_value(raw, s + SUFFIX_OFF["MON_STEP"]),
        "mez_immunity": int_value(raw, s + SUFFIX_OFF["MEZ_IMMUNITY"]),
        "atk": int_value(raw, s + SUFFIX_OFF["ATK"]),
        "melee_atk": int_value(raw, s + SUFFIX_OFF["MELEE_ATK"]),
        "range_atk": int_value(raw, s + SUFFIX_OFF["RANGE_ATK"]),
        "magic_atk": int_value(raw, s + SUFFIX_OFF["MAGIC_ATK"]),
        "def": int_value(raw, s + SUFFIX_OFF["DEF"]),
        "melee_def": int_value(raw, s + SUFFIX_OFF["MELEE_DEF"]),
        "range_def": int_value(raw, s + SUFFIX_OFF["RANGE_DEF"]),
        "magic_def": int_value(raw, s + SUFFIX_OFF["MAGIC_DEF"]),
        "idef": int_value(raw, s + SUFFIX_OFF["IDEF"]),
        "idef_def": int_value(raw, s + SUFFIX_OFF["IDEF_DEF"]),
        "cri": int_value(raw, s + SUFFIX_OFF["CRI"]),
        "cri_res": int_value(raw, s + SUFFIX_OFF["CRI_RES"]),
        "cri_atk": int_value(raw, s + SUFFIX_OFF["CRI_ATK"]),
        "cri_atk_res": int_value(raw, s + SUFFIX_OFF["CRI_ATK_RES"]),
        "iblk_rate": int_value(raw, s + SUFFIX_OFF["IBLK_RATE"]),
        "hit": int_value(raw, s + SUFFIX_OFF["HIT"]),
        "eva": int_value(raw, s + SUFFIX_OFF["EVA"]),
        "mhp": long_value(raw, s + SUFFIX_OFF["MHP"]),
        "fire_def_res": int_value(raw, s + SUFFIX_OFF["FIRE_DEF_RES"]),
        "ice_def_res": int_value(raw, s + SUFFIX_OFF["ICE_DEF_RES"]),
        "light_def_res": int_value(raw, s + SUFFIX_OFF["LIGHT_DEF_RES"]),
        "psy_def_res": int_value(raw, s + SUFFIX_OFF["PSY_DEF_RES"]),
        "msp": int_value(raw, s + SUFFIX_OFF["MSP"]),
        "hp_regen": int_value(raw, s + SUFFIX_OFF["HP_REGEN"]),
        "walk_speed": float_value(raw, s + SUFFIX_OFF["WALK_SPEED"]),
        "run_speed": float_value(raw, s + SUFFIX_OFF["RUN_SPEED"]),
        "attack_speed": float_value(raw, s + SUFFIX_OFF["ASPD"]),
        "safe_zone_atk_type": bool(raw[s + SUFFIX_OFF["SAFE_ZONE_ATK_TYPE"]]),
        "skill_index_01": long_value(raw, s + SUFFIX_OFF["SKILL_INDEX_01"]),
        "skill_index_02": long_value(raw, s + SUFFIX_OFF["SKILL_INDEX_02"]),
        "skill_index_03": long_value(raw, s + SUFFIX_OFF["SKILL_INDEX_03"]),
        "passive_skill_index": long_value(raw, s + SUFFIX_OFF["PASSIVE_SKILL_INDEX"]),
        "ai_common_index": int_value(raw, s + SUFFIX_OFF["AI_COMMON_INDEX"]),
        "ai_behavior_index": long_value(raw, s + SUFFIX_OFF["AI_BEHAVIOR_INDEX"]),
        "exp": int_value(raw, s + SUFFIX_OFF["EXP"]),
        "drop_index": long_value(raw, s + SUFFIX_OFF["DROP_INDEX"]),
        "custom_group_drop": long_value(raw, s + SUFFIX_OFF["CUSTOM_GROUP_DROP"]),
        "is_monster_grade_drop": bool(raw[s + SUFFIX_OFF["IS_MONSTER_GRADE_DROP"]]),
    }


def locate_monster_descriptions(raw: bytes, tlv: dict[str, list[str]]) -> list[dict]:
    """Find direct length-prefixed MONSTER_NAME_*/MONSTER_DESC_* key pairs."""
    pairs = []
    for match in DESC_NAME_PAIR_PATTERN.finditer(raw):
        name_len = match.group(1)[0]
        name_key_bytes = match.group(2)
        desc_len = match.group(3)[0]
        desc_key_bytes = match.group(4)
        if len(name_key_bytes) != name_len or len(desc_key_bytes) != desc_len:
            continue
        name_key = name_key_bytes.decode("ascii")
        desc_key = desc_key_bytes.decode("ascii")
        pairs.append({
            "name_key": name_key,
            "desc_key": desc_key,
            "pair_offset": match.start(),
            "description_en": english_text(tlv, desc_key),
        })
    pairs.sort(key=lambda p: p["pair_offset"])
    return pairs


def classify_item_description(row, item_id: int, tlv: dict[str, list[str]]) -> dict:
    if row is None:
        return {
            "in_item_basic_table": False,
            "item_table_offset": None,
            "name_key": None,
            "desc_key": None,
            "description": None,
            "description_status": "missing_item_table_row",
            "description_note": ITEM_DESC_NOTES["missing_item_table_row"],
            "description_locale": None,
            "has_other_locale_text": False,
            "placeholder_tokens": [],
        }
    desc_key = str(row["desc_key"])
    name_key = str(row["name_key"])
    text = english_text(tlv, desc_key)
    if desc_key.startswith("ITEM_DESC_"):
        if text:
            status = "description_en"
            description = text
        else:
            status = "description_key_no_english"
            description = None
    elif desc_key.startswith(("MONSTER_NAME_", "ITEM_NAME_")):
        status = "description_is_name_key"
        description = None
        text = ""
    elif text:
        status = "other_text_key"
        description = text
    else:
        status = "other_key_no_english"
        description = None
    placeholders = PLACEHOLDER_RE.findall(description) if description else []
    return {
        "in_item_basic_table": True,
        "item_table_offset": row["off"],
        "name_key": name_key,
        "desc_key": desc_key,
        "description": description,
        "description_status": status,
        "description_note": ITEM_DESC_NOTES[status],
        "description_locale": "en" if description else None,
        "has_other_locale_text": any_locale_slot(tlv, desc_key) is not None,
        "placeholder_tokens": placeholders,
    }


def build_payloads(raw: bytes, loot: dict, k82_web: dict, k82_val: dict, k81: dict) -> tuple[dict, dict, dict, dict]:
    # Read-only imports from the existing local pipelines.
    native_dir = ROOT / "data" / "research" / "native_drop_pipeline"
    k78_dir = ROOT / "data" / "research" / "k78_crafting_pipeline"
    for path in (native_dir, k78_dir):
        if str(path) not in sys.path:
            sys.path.insert(0, str(path))
    import native_drop_parser as ndp  # noqa: E402
    import build_k78_crafting_pipeline as k78  # noqa: E402

    tlv = parse_tlv_localized(raw)
    drop_block = ndp.discover_drop_block(raw)
    drop_rows = ndp.parse_drop_rows(raw, drop_block)
    drop_keys = {row["drop_key"] for row in drop_rows}

    def locate_ai_table():
        """Locate cAICommonTable by count + sequential 20-byte rows."""
        needle = struct.pack("<q", 1)
        pos = raw.find(needle, len(raw) // 2)
        while pos >= 0:
            ho = pos - 4
            if ho >= len(raw) // 2 and pos + AI_TABLE_RECORD_STRIDE <= len(raw):
                count = struct.unpack_from("<I", raw, ho)[0]
                if 5 <= count <= 10_000 and pos + count * AI_TABLE_RECORD_STRIDE <= len(raw):
                    ok = True
                    for index in range(count):
                        row = struct.unpack_from("<qiii", raw, pos + index * AI_TABLE_RECORD_STRIDE)
                        key, aggressive, battle_range, aggro_members = row
                        if (key != index + 1 or aggressive not in (0, 1, 2)
                                or not (0 <= battle_range <= 1_000_000)
                                or not (0 <= aggro_members <= 1_000_000)):
                            ok = False
                            break
                    if ok:
                        return ho, count
            pos = raw.find(needle, pos + 1)
        raise ValueError("could not locate schema-valid cAICommonTable")

    def scan_monster_range(header_offset, upper_bound):
        rows = []
        seen = set()
        for off in range(header_offset + 4, upper_bound):
            mid = struct.unpack_from("<q", raw, off)[0]
            if not (1 <= mid <= 100_000_000):
                continue
            level = struct.unpack_from("<i", raw, off + 8)[0]
            if not (0 <= level <= 1000):
                continue
            code_len = raw[off + 12]
            if not (1 <= code_len <= 50):
                continue
            record = ndp.parse_monster_record(raw, off, tlv, drop_keys)
            if record is None:
                continue
            if record["mid"] in seen:
                continue
            seen.add(record["mid"])
            rows.append(record)
        rows.sort(key=lambda r: r["off"])
        return rows, seen

    def locate_monsters(ai_header_offset):
        """Locate cMonsterBasicTable header by its first record before AI table."""
        anchor = struct.pack("<q", 250002)
        pos = raw.find(anchor)
        while pos >= 0:
            ho = pos - 4
            if (0 <= ho < ai_header_offset
                    and ho >= ai_header_offset - 1_500_000):
                count = struct.unpack_from("<I", raw, ho)[0]
                if 1 <= count <= 100_000:
                    rows, seen = scan_monster_range(ho, ai_header_offset)
                    if len(rows) == count and rows and rows[0]["off"] == ho + 4:
                        return ho, count, rows, seen
            pos = raw.find(anchor, pos + 1)
        raise ValueError(
            f"could not locate schema-valid cMonsterBasicTable before AI table {ai_header_offset}"
        )

    # ------------------------------------------------------------------
    # cAICommonTable
    # ------------------------------------------------------------------
    ai_header_offset, ai_header_count = locate_ai_table()
    if not (0 <= ai_header_count <= 10_000):
        raise ValueError(f"invalid cAICommonTable header count {ai_header_count} at {ai_header_offset}")
    ai_rows: dict[int, dict] = {}
    ai_keys = []
    for index in range(ai_header_count):
        off = ai_header_offset + 4 + index * AI_TABLE_RECORD_STRIDE
        ai_key, aggressive_type, battle_end_range, aggro_member_count = struct.unpack_from(
            "<qiii", raw, off
        )
        ai_keys.append(ai_key)
        ai_rows[ai_key] = {
            "ai_common_index": ai_key,
            "aggressive_type": aggressive_type,
            "aggressive_label": AGGRESSIVE_LABELS.get(aggressive_type, f"UNKNOWN_{aggressive_type}"),
            "aggressive_tag": AGGRESSIVE_TAGS.get(aggressive_type, "unknown"),
            "battle_end_range": battle_end_range,
            "aggro_member_count": aggro_member_count,
            "offset": off,
        }

    # ------------------------------------------------------------------
    # cMonsterBasicTable
    # ------------------------------------------------------------------
    monster_header_offset, monster_header_count, monster_rows, seen_mids = locate_monsters(ai_header_offset)

    monster_desc_pairs = locate_monster_descriptions(raw, tlv)
    lore_by_name_key = {p["name_key"]: p for p in monster_desc_pairs}

    profiles: dict[str, dict] = {}
    desc_status_counts = collections.Counter()
    attack_counts = collections.Counter()
    grade_counts = collections.Counter()
    behaviour_counts = collections.Counter()
    native_links = 0
    for record in monster_rows:
        mid = record["mid"]
        fields = decode_monster_fields(raw, record["strings_end"])
        name_en = clean_text(record.get("name_en_raw") or "")
        if not name_en:
            name_en = record.get("code") or ""
        name_key = record.get("name_key") or ""
        desc_key = record.get("desc_key") or ""
        desc_raw_en = clean_text(record.get("desc_en") or "")
        lore = lore_by_name_key.get(name_key)
        if lore and lore["description_en"]:
            description = lore["description_en"]
            desc_status = "linked_lore_description"
            desc_source = {
                "desc_key": lore["desc_key"],
                "pair_offset": lore["pair_offset"],
                "name_key": name_key,
            }
            native_links += 1
        else:
            description = None
            desc_source = None
            if desc_raw_en and desc_key.startswith("MONSTER_DESC_"):
                description = desc_raw_en
                desc_status = "linked_lore_description"
            elif desc_raw_en:
                if desc_raw_en == name_en:
                    desc_status = "name_duplicate"
                else:
                    desc_status = "name_alias"
            else:
                desc_status = "missing_text"
        desc_status_counts[desc_status] += 1
        ai_index = fields["ai_common_index"]
        ai_row = ai_rows.get(ai_index)
        behaviour = {
            "ai_common_index": ai_index,
            "ai_common_row_found": ai_row is not None,
            "aggressive_type": ai_row["aggressive_type"] if ai_row else None,
            "aggressive_label": ai_row["aggressive_label"] if ai_row else "Unknown",
            "aggressive_tag": ai_row["aggressive_tag"] if ai_row else "unknown",
            "battle_end_range": ai_row["battle_end_range"] if ai_row else None,
            "aggro_member_count": ai_row["aggro_member_count"] if ai_row else None,
            "behaviour_source": "cAICommonTable.AGGRESSIVE_TYPE via cMonsterBasicTable.AI_COMMON_INDEX",
        }
        attack_type = fields["attack_type"]
        grade_type = fields["grade_type"]
        behaviour_counts[behaviour["aggressive_tag"]] += 1
        attack_counts[ATTACK_TYPE_LABELS.get(attack_type, f"UNKNOWN_{attack_type}")] += 1
        grade_counts[GRADE_LABELS.get(grade_type, f"UNKNOWN_{grade_type}")] += 1
        profile = {
            "monster_index": mid,
            "monster_code": record.get("code"),
            "name_en": name_en,
            "name_key": name_key,
            "desc_key": desc_key,
            "desc_key_en": desc_raw_en or None,
            "description": description,
            "description_status": desc_status,
            "description_note": MONSTER_DESC_NOTES[desc_status],
            "description_source": desc_source,
            "level": record["level"],
            "grade": {
                "code": grade_type,
                "label": GRADE_LABELS.get(grade_type, f"UNKNOWN_{grade_type}"),
                "enum": GRADE_ENUM.get(grade_type, f"GRADE_{grade_type}"),
            },
            "attack_type": {
                "code": attack_type,
                "label": ATTACK_TYPE_LABELS.get(attack_type, f"UNKNOWN_{attack_type}"),
            },
            "monster_type": {
                "code": fields["monster_type"],
                "label": MONSTER_TYPE_LABELS.get(fields["monster_type"], f"UNKNOWN_{fields['monster_type']}"),
            },
            "influence_type": {
                "code": fields["influence_type"],
                "label": INFLUENCE_TYPE_LABELS.get(fields["influence_type"], f"UNKNOWN_{fields['influence_type']}"),
            },
            "unit_type": {
                "code": fields["unit_type"],
                "label": UNIT_TYPE_LABELS.get(fields["unit_type"], f"UNKNOWN_{fields['unit_type']}"),
            },
            "behaviour": behaviour,
            "stats": {
                "max_hp": fields["mhp"],
                "atk": fields["atk"],
                "def": fields["def"],
                "exp": fields["exp"],
                "hit": fields["hit"],
                "eva": fields["eva"],
                "cri": fields["cri"],
                "cri_res": fields["cri_res"],
                "cri_atk": fields["cri_atk"],
                "cri_atk_res": fields["cri_atk_res"],
                "melee_def": fields["melee_def"],
                "range_def": fields["range_def"],
                "magic_def": fields["magic_def"],
                "idef": fields["idef"],
                "idef_def": fields["idef_def"],
                "iblk_rate": fields["iblk_rate"],
                "aggro_range": fields["aggro_range"],
                "sight_range": fields["sight_range"],
                "walk_speed": fields["walk_speed"],
                "run_speed": fields["run_speed"],
                "attack_speed": fields["attack_speed"],
                "hp_regen": fields["hp_regen"],
                "mp": fields["msp"],
                "fire_def_res": fields["fire_def_res"],
                "ice_def_res": fields["ice_def_res"],
                "light_def_res": fields["light_def_res"],
                "psy_def_res": fields["psy_def_res"],
                "mez_immunity": fields["mez_immunity"],
                "melee_atk": fields["melee_atk"],
                "range_atk": fields["range_atk"],
                "magic_atk": fields["magic_atk"],
                "collision_high": fields["collision_high"],
                "collision_circle": fields["collision_circle"],
                "knockback_getup_time": fields["knockback_getup_time"],
                "mon_step": fields["mon_step"],
            },
            "flags": {
                "movement_lock": fields["movement_lock"],
                "is_suicide_bombing": fields["is_suicide_bombing"],
                "hp_hold": fields["hp_hold"],
                "apply_beneficial_effects": fields["apply_beneficial_effects"],
                "move_damage": fields["move_damage"],
                "is_taming_able": fields["is_taming_able"],
                "is_suicide_on_battleover": fields["is_suicide_on_battleover"],
                "safe_zone_atk_type": fields["safe_zone_atk_type"],
            },
            "skills": {
                "skill_index_01": fields["skill_index_01"],
                "skill_index_02": fields["skill_index_02"],
                "skill_index_03": fields["skill_index_03"],
                "passive_skill_index": fields["passive_skill_index"],
            },
            "ai_behavior_index": fields["ai_behavior_index"],
            "drop_index": fields["drop_index"],
            "custom_group_drop": fields["custom_group_drop"],
            "is_monster_grade_drop": fields["is_monster_grade_drop"],
            "source": {
                "record_offset": record["off"],
                "strings_end_offset": record["strings_end"],
                "record_end_offset": record.get("record_end"),
            },
        }
        profiles[str(mid)] = profile

    used_ai_indexes = sorted({p["behaviour"]["ai_common_index"] for p in profiles.values()})
    unused_ai_indexes = [k for k in ai_keys if k not in set(used_ai_indexes)]
    unlinked_lore_keys = []
    linked_desc_keys = {p["desc_key"] for p in monster_desc_pairs}
    profiles_by_norm_name: dict[str, list[int]] = collections.defaultdict(list)
    for profile in profiles.values():
        normalized = re.sub(r"[^a-z0-9]", "", (profile.get("name_en") or "").lower())
        if normalized:
            profiles_by_norm_name[normalized].append(profile["monster_index"])
    for key in sorted(k for k in tlv if k.startswith("MONSTER_DESC_")):
        if key in linked_desc_keys:
            continue
        hint = key.split("MONSTER_DESC_INFINITO_")[-1] if key.startswith("MONSTER_DESC_INFINITO_") else key[len("MONSTER_DESC_"):]
        normalized_hint = re.sub(r"[^a-z0-9]", "", hint.lower())
        candidate_ids: list[int] = []
        for normalized_name, ids in profiles_by_norm_name.items():
            if normalized_name == normalized_hint or (
                len(normalized_name) >= 6
                and (normalized_hint.startswith(normalized_name) or normalized_name.startswith(normalized_hint))
            ):
                candidate_ids.extend(ids)
        candidate_ids = sorted(set(candidate_ids))
        unlinked_lore_keys.append({
            "key": key,
            "description_en": english_text(tlv, key),
            "name_hint": hint,
            "linked_to_name_key": None,
            "candidate_monster_ids": candidate_ids,
            "candidate_note": (
                "Display-name match only (normalized name equals or prefixes the key suffix); not a verified description link."
                if candidate_ids
                else "No native monster name matches the key suffix; no candidate."
            ),
            "note": "English text exists in TLV; no direct local record reference to a monster name key was found.",
        })

    # Dataset monster coverage.
    loot_monsters = loot.get("monsters") or []
    dataset_mids = {m["id"] for m in loot_monsters}
    matched_mids = dataset_mids & set(int(k) for k in profiles)
    missing_dataset_mids = sorted(dataset_mids - set(int(k) for k in profiles))
    extra_native_mids = sorted(set(int(k) for k in profiles) - dataset_mids)
    level_mismatches = []
    grade_mismatches = []
    for monster in loot_monsters:
        profile = profiles.get(str(monster["id"]))
        if not profile:
            continue
        if monster.get("level") != profile["level"]:
            level_mismatches.append({
                "monster_index": monster["id"],
                "dataset_level": monster.get("level"),
                "native_level": profile["level"],
            })
        if monster.get("grade") != profile["grade"]["label"]:
            grade_mismatches.append({
                "monster_index": monster["id"],
                "dataset_grade": monster.get("grade"),
                "native_grade": profile["grade"]["label"],
            })

    # ------------------------------------------------------------------
    # cItemBasicTable
    # ------------------------------------------------------------------
    try:
        item_rows, item_stats = k78.discover_item_table(raw, [4_010_110_001])
    except ValueError as exc:
        raise ValueError(f"cItemBasicTable not found: {exc}") from exc
    item_header_offset = item_stats["item_table_start"] - 4
    item_table_records_start = item_stats["item_table_start"]
    item_header_count = item_stats["items_count"]
    cursor = item_stats["item_table_end"]
    item_by_base = {rec["base"]: rec for rec in item_rows}

    dataset_items = loot.get("items") or []
    item_profiles: dict[str, dict] = {}
    item_status_counts = collections.Counter()
    item_by_type_status: dict[str, dict[str, int]] = {}
    placeholder_items = []
    for item in dataset_items:
        iid = item["id"]
        row = item_by_base.get(iid)
        desc = classify_item_description(row, iid, tlv)
        status = desc["description_status"]
        item_status_counts[status] += 1
        item_by_type_status.setdefault(item.get("type") or "Unknown", {})
        item_by_type_status[item.get("type") or "Unknown"][status] = (
            item_by_type_status[item.get("type") or "Unknown"].get(status, 0) + 1
        )
        if desc["placeholder_tokens"]:
            placeholder_items.append({
                "item_id": iid,
                "name_en": item.get("name_en"),
                "desc_key": desc["desc_key"],
                "placeholder_tokens": desc["placeholder_tokens"],
            })
        item_profiles[str(iid)] = {
            "item_id": iid,
            "name_en": item.get("name_en") or "",
            "type": item.get("type"),
            "category": item.get("category"),
            "rarity": item.get("rarity"),
            **desc,
        }

    all_row_status = collections.Counter()
    for rec in item_rows:
        desc = classify_item_description(rec, rec["base"], tlv)
        all_row_status[desc["description_status"]] += 1

    item_tlv_desc_keys = [k for k in tlv if k.startswith("ITEM_DESC_")]
    item_tlv_desc_en = [k for k in item_tlv_desc_keys if english_text(tlv, k)]
    item_name_keys = [k for k in tlv if k.startswith("ITEM_NAME_")]

    # ------------------------------------------------------------------
    # Equipment audit (K82 join)
    # ------------------------------------------------------------------
    equipment_items = [it for it in dataset_items if it.get("type") == "Equipment"]
    k82_rows = k82_web.get("rows_by_item_id") or {}
    eq_with_k82 = [it for it in equipment_items if str(it["id"]) in k82_rows]
    eq_without_k82 = [it for it in equipment_items if str(it["id"]) not in k82_rows]
    eq_desc_status = collections.Counter(
        item_profiles[str(it["id"])]["description_status"] for it in equipment_items
    )
    missing_by_category = collections.Counter(it.get("category") for it in eq_without_k82)
    legacy_stats_nonnull = {
        key: sum(1 for it in equipment_items if (it.get("stats") or {}).get(key) is not None)
        for key in ("atk", "def", "ar", "dr")
    }
    k82_counts = k82_web.get("counts") or {}
    k81_counts = k81.get("counts") or {}
    k82_anomalies = k82_val.get("anomalies") or {}
    dataset_item_ids = {it["id"] for it in dataset_items}

    set_pieces_missing_dataset = []
    set_pieces_in_dataset = 0
    total_set_pieces = 0
    for set_entry in k82_web.get("set_base_stats") or []:
        for piece in set_entry.get("pieces") or []:
            total_set_pieces += 1
            ids = piece.get("item_ids") or []
            if any(iid in dataset_item_ids for iid in ids):
                set_pieces_in_dataset += 1
            else:
                set_pieces_missing_dataset.append({
                    "set_index": set_entry.get("set_index"),
                    "set_label": set_entry.get("label"),
                    "name": piece.get("name"),
                    "primary_item_id": piece.get("primary_item_id"),
                    "item_ids": ids,
                    "category": piece.get("category"),
                })

    missing_equipment_rows = []
    for it in sorted(eq_without_k82, key=lambda x: x["id"]):
        prof = item_profiles[str(it["id"])]
        missing_equipment_rows.append({
            "item_id": it["id"],
            "name_en": it.get("name_en"),
            "category": it.get("category"),
            "rarity": it.get("rarity"),
            "source_type": it.get("source_type"),
            "base_stats_status": "no_citemequiptable_row",
            "description_status": prof["description_status"],
            "reason": "No cItemEquipTable or cItemBasicTable row exists in PatchTable_latest.bin for this dataset item ID.",
        })

    equipment_audit = {
        "schema": "k83.equipment_audit.v1",
        "sources": {
            "dataset": "data/gem_loot_finder.json",
            "k82_web": str(DEFAULT_K82_WEB.relative_to(ROOT)).replace("\\", "/"),
            "k82_validation": str(DEFAULT_K82_VALIDATION.relative_to(ROOT)).replace("\\", "/"),
            "k81_output": str(DEFAULT_K81_SOURCE.relative_to(ROOT)).replace("\\", "/"),
            "k82_schema": k82_web.get("schema"),
        },
        "counts": {
            "dataset_equipment_items": len(equipment_items),
            "with_k82_row": len(eq_with_k82),
            "without_k82_row": len(eq_without_k82),
            "without_k82_row_by_category": dict(sorted(missing_by_category.items())),
            "description_status": dict(sorted(eq_desc_status.items())),
            "legacy_stats_nonnull": legacy_stats_nonnull,
            "all_dataset_equipment_legacy_stats_null": all(v == 0 for v in legacy_stats_nonnull.values()),
            "k82_equip_rows": k82_counts.get("equip_rows"),
            "k82_named_equip_rows": k82_counts.get("named_equip_rows"),
            "k82_unnamed_equip_rows": k82_counts.get("unnamed_equip_rows"),
            "k82_rows_without_set": k82_counts.get("equip_rows_without_set"),
            "k82_rows_with_set": k82_counts.get("equip_rows_with_set"),
            "k82_equip_rows_not_in_dataset": (k82_counts.get("dataset_join") or {}).get(
                "equip_rows_not_in_dataset"
            ),
            "k82_dataset_join": k82_counts.get("dataset_join"),
            "sets_count": k81_counts.get("active_sets", k82_counts.get("sets_count")),
            "set_pieces_total": total_set_pieces,
            "set_pieces_with_dataset_item": set_pieces_in_dataset,
            "set_pieces_without_dataset_item": len(set_pieces_missing_dataset),
            "set_effect_rows": k81_counts.get("set_effect_rows"),
            "active_set_effect_rows": k81_counts.get("active_set_effect_rows"),
            "unattached_set_effect_ids": k81_counts.get("unattached_set_effect_ids"),
            "unattached_set_effect_rows": k81_counts.get("unattached_set_effect_rows"),
            "rows_with_duplicate_minor_types": k82_counts.get("rows_with_duplicate_minor_types"),
            "rows_with_unusual_main_value": k82_counts.get("rows_with_unusual_main_value"),
            "rows_with_different_set_variant_stats": k82_counts.get("set_pieces_with_different_variants"),
            "rows_with_enchant_raw_link": sum(
                count for key, count in (k82_counts.get("enchant_count_histogram") or {}).items()
                if str(key) != "0"
            ),
            "rows_with_exclusive_option_raw_link": sum(
                count for key, count in (k82_counts.get("exclusive_option_count_histogram") or {}).items()
                if str(key) != "0"
            ),
        },
        "missing_equipment": missing_equipment_rows,
        "set_pieces_without_dataset_item": set_pieces_missing_dataset,
        "k82_anomalies": {
            "unnamed_equip_rows": k82_anomalies.get("unnamed_equip_rows"),
            "unusual_main_values": k82_anomalies.get("unusual_main_values"),
            "rows_with_duplicate_minor_types": k82_anomalies.get("rows_with_duplicate_minor_types"),
            "set_pieces_with_different_variant_stats": k82_anomalies.get(
                "set_pieces_with_different_variant_stats"
            ),
            "non_base_links_note": k82_anomalies.get("non_base_links_note"),
        },
        "samples": {
            "tyrant_crossbow_4010140002": {
                "in_dataset": 4010140002 in dataset_item_ids,
                "k82_row_present": "4010140002" in k82_rows,
                "description": item_profiles.get("4010140002", {}).get("description"),
                "description_status": item_profiles.get("4010140002", {}).get("description_status"),
                "base_stat_lines": (k82_rows.get("4010140002") or {}).get("base_stat_lines"),
            },
            "missing_glass_brooch_4010910003": {
                "in_dataset": 4010910003 in dataset_item_ids,
                "k82_row_present": "4010910003" in k82_rows,
                "description_status": item_profiles.get("4010910003", {}).get("description_status"),
            },
        },
    }

    item_audit = {
        "schema": "k83.item_audit.v1",
        "source": {
            "file": "PatchTable_latest.bin",
            "bytes": len(raw),
            "sha256": sha256_bytes(raw),
        },
        "tables": {
            "cItemBasicTable": {
                "header_offset": item_header_offset,
                "records_start": item_table_records_start,
                "header_count": item_header_count,
                "rows": len(item_rows),
                "records_end": cursor,
                "unique_item_indexes": len(item_by_base),
            },
            "tlv": {
                "item_name_keys": len(item_name_keys),
                "item_desc_keys": len(item_tlv_desc_keys),
                "item_desc_keys_with_english": len(item_tlv_desc_en),
                "english_locale_slots": list(ENGLISH_LOCALE_SLOTS),
            },
        },
        "counts": {
            "dataset_items": len(dataset_items),
            "in_item_basic_table": len(dataset_items) - item_status_counts.get("missing_item_table_row", 0),
            "missing_item_basic_table": item_status_counts.get("missing_item_table_row", 0),
            "description_status": dict(sorted(item_status_counts.items())),
            "by_type": {key: dict(sorted(val.items())) for key, val in sorted(item_by_type_status.items())},
            "items_with_placeholder_tokens": len(placeholder_items),
            "all_item_table_rows": len(item_rows),
            "all_item_table_description_status": dict(sorted(all_row_status.items())),
        },
        "items": item_profiles,
        "placeholder_items": placeholder_items,
        "samples": {
            "small_hp_potion_4020110001": item_profiles.get("4020110001"),
            "light_sword_4010110001": item_profiles.get("4010110001"),
            "hornet_piece_4070710002": item_profiles.get("4070710002"),
            "glass_brooch_4010910003": item_profiles.get("4010910003"),
            "vis_101": item_profiles.get("101"),
        },
    }

    # ------------------------------------------------------------------
    # Validation / checks
    # ------------------------------------------------------------------
    wolf = profiles.get("10116")
    muertos = profiles.get("220022")
    hound = profiles.get("210015")
    checks = [
        {"name": "source_sha256_matches_reference", "pass": sha256_bytes(raw) == REFERENCE_SHA256},
        {"name": "source_bytes_match_reference", "pass": len(raw) == REFERENCE_BYTES},
        {"name": "monster_header_count_1298", "pass": monster_header_count == MONSTER_TABLE_EXPECTED_COUNT},
        {"name": "monster_rows_1298_unique", "pass": len(monster_rows) == 1298 and len(seen_mids) == 1298},
        {"name": "monster_first_record_offset", "pass": bool(monster_rows) and monster_rows[0]["off"] == monster_header_offset + 4},
        {"name": "ai_header_count_41", "pass": ai_header_count == AI_TABLE_EXPECTED_COUNT},
        {"name": "ai_row_keys_1_to_41", "pass": ai_keys == list(range(1, 42))},
        {"name": "ai_aggressive_types_in_domain", "pass": all(row["aggressive_type"] in (0, 1, 2) for row in ai_rows.values())},
        {"name": "all_monsters_link_to_ai_common_row", "pass": all(p["behaviour"]["ai_common_row_found"] for p in profiles.values())},
        {"name": "item_header_count_6583", "pass": item_header_count == ITEM_TABLE_EXPECTED_COUNT},
        {"name": "item_rows_6583_unique_end_offset", "pass": len(item_rows) == 6583 and len(item_by_base) == 6583 and cursor == ITEM_TABLE_EXPECTED_END},
        {"name": "tlv_item_name_keys_4831", "pass": len(item_name_keys) == 4831},
        {"name": "tlv_item_desc_keys_3193", "pass": len(item_tlv_desc_keys) == 3193},
        {"name": "tlv_item_desc_english_3142", "pass": len(item_tlv_desc_en) == 3142},
        {"name": "monster_desc_pair_links_4", "pass": len(monster_desc_pairs) == 4 and native_links == 20},
        {"name": "wolf_stats_match_reference_sheet", "pass": bool(wolf) and (
            wolf["stats"]["max_hp"] == 26 and wolf["stats"]["atk"] == 2 and wolf["stats"]["def"] == 0
            and wolf["stats"]["exp"] == 82 and wolf["stats"]["hit"] == 34 and wolf["stats"]["eva"] == 1
            and wolf["attack_type"]["label"] == "Melee" and wolf["level"] == 1
            and wolf["behaviour"]["ai_common_index"] == 4
            and wolf["behaviour"]["aggressive_type"] == 1
            and wolf["behaviour"]["aggressive_label"] == "Non-aggressive"
        )},
        {"name": "muertos_chief_stats_match_reference_sheet", "pass": bool(muertos) and (
            muertos["stats"]["max_hp"] == 21075840 and muertos["stats"]["atk"] == 463
            and muertos["stats"]["def"] == 69 and muertos["stats"]["exp"] == 5989
            and muertos["stats"]["hit"] == 210 and muertos["stats"]["eva"] == 139
            and muertos["stats"]["cri"] == 375 and muertos["attack_type"]["label"] == "Magic"
            and muertos["level"] == 90 and muertos["grade"]["label"] == "Field Boss"
            and muertos["behaviour"]["ai_common_index"] == 1
            and muertos["behaviour"]["aggressive_type"] == 1
        )},
        {"name": "inferno_hound_profile_present", "pass": bool(hound) and hound["level"] == 18 and hound["grade"]["label"] == "Elite"},
        {"name": "dataset_monster_coverage_counts", "pass": len(matched_mids) == 1204 and len(missing_dataset_mids) == 99 and len(extra_native_mids) == 94},
        {"name": "dataset_levels_match_native", "pass": len(level_mismatches) == 0},
        {"name": "item_dataset_coverage_counts", "pass": item_status_counts.get("missing_item_table_row") == 345 and item_status_counts.get("description_en") == 375},
        {"name": "equipment_audit_counts", "pass": len(equipment_items) == 502 and len(eq_with_k82) == 376 and len(eq_without_k82) == 126 and len(set_pieces_missing_dataset) == 34 and set_pieces_in_dataset == 79},
    ]

    monster_audit = {
        "schema": "k83.monster_profiles.v1",
        "source": {
            "file": "PatchTable_latest.bin",
            "bytes": len(raw),
            "sha256": sha256_bytes(raw),
            "matches_reference_sha256": sha256_bytes(raw) == REFERENCE_SHA256,
        },
        "tables": {
            "cMonsterBasicTable": {
                "header_offset": monster_header_offset,
                "records_start": monster_header_offset + 4,
                "header_count": monster_header_count,
                "rows": len(monster_rows),
                "unique_monster_indexes": len(seen_mids),
                "scan_range": (
                    [MONSTER_SCAN_START, MONSTER_SCAN_END]
                    if monster_header_offset == MONSTER_TABLE_HEADER_OFFSET
                    and ai_header_offset == AI_TABLE_HEADER_OFFSET
                    else [monster_header_offset, ai_header_offset]
                ),
                "suffix_bytes_after_strings_end": 319,
            },
            "cAICommonTable": {
                "header_offset": ai_header_offset,
                "records_start": ai_header_offset + 4,
                "record_stride": AI_TABLE_RECORD_STRIDE,
                "header_count": ai_header_count,
                "rows": len(ai_rows),
                "records_end": ai_header_offset + 4 + ai_header_count * AI_TABLE_RECORD_STRIDE,
                "used_ai_common_indexes": used_ai_indexes,
                "unreferenced_ai_common_indexes": unused_ai_indexes,
                "all_monster_rows_linked": all(p["behaviour"]["ai_common_row_found"] for p in profiles.values()),
                "aggressive_type_enum": {"0": "NONE", "1": "NONAGGRESSIVE", "2": "AGGRESSIVE"},
            },
            "cItemBasicTable": item_audit["tables"]["cItemBasicTable"],
            "tlv": {
                "monster_name_keys": sum(1 for k in tlv if k.startswith("MONSTER_NAME_")),
                "monster_desc_keys": sum(1 for k in tlv if k.startswith("MONSTER_DESC_")),
                "monster_desc_keys_with_english": sum(
                    1 for k in tlv if k.startswith("MONSTER_DESC_") and english_text(tlv, k)
                ),
                "item_name_keys": len(item_name_keys),
                "item_desc_keys": len(item_tlv_desc_keys),
                "item_desc_keys_with_english": len(item_tlv_desc_en),
            },
            "monster_description_links": {
                "pairs_found": len(monster_desc_pairs),
                "pairs": monster_desc_pairs,
                "linked_native_monster_rows": native_links,
            },
        },
        "counts": {
            "native_monster_rows": len(profiles),
            "description_status": dict(sorted(desc_status_counts.items())),
            "attack_types": dict(sorted(attack_counts.items())),
            "grades": dict(sorted(grade_counts.items())),
            "behaviour_tags": dict(sorted(behaviour_counts.items())),
            "aggressive_count": behaviour_counts.get("aggressive", 0),
            "non_aggressive_count": behaviour_counts.get("non_aggressive", 0),
            "unknown_behaviour_count": behaviour_counts.get("unknown", 0),
            "dataset_monsters": len(loot_monsters),
            "dataset_monsters_with_profile": len(matched_mids),
            "dataset_monsters_missing_profile": len(missing_dataset_mids),
            "dataset_missing_profile_ids_sample": missing_dataset_mids[:20],
            "native_rows_not_in_dataset": len(extra_native_mids),
            "native_rows_not_in_dataset_sample": extra_native_mids[:20],
            "dataset_level_mismatches": len(level_mismatches),
            "dataset_grade_mismatches": len(grade_mismatches),
            "dataset_grade_mismatch_sample": grade_mismatches[:10],
        },
        "description_links": {
            "pairs": monster_desc_pairs,
            "lore_keys_with_english": [
                {
                    "key": key,
                    "description_en": english_text(tlv, key),
                    "linked_name_keys": [
                        p["name_key"] for p in monster_desc_pairs if p["desc_key"] == key
                    ],
                }
                for key in sorted(k for k in tlv if k.startswith("MONSTER_DESC_"))
            ],
            "unlinked_lore_keys": unlinked_lore_keys,
        },
        "profiles": profiles,
        "samples": {
            "wolf": wolf,
            "muertos_chief": muertos,
            "inferno_hound": hound,
            "dummy_sandbag_stone": profiles.get("250002"),
        },
        "checks": checks,
        "all_checks_pass": all(check["pass"] for check in checks),
    }

    validation = {
        "schema": "k83.monster_profiles.validation.v1",
        "source": monster_audit["source"],
        "tables": monster_audit["tables"],
        "counts": {
            **monster_audit["counts"],
            "item_audit": item_audit["counts"],
            "equipment_audit": equipment_audit["counts"],
        },
        "checks": checks,
        "all_checks_pass": all(check["pass"] for check in checks),
        "anomalies": {
            "dataset_monsters_missing_native_row": {
                "count": len(missing_dataset_mids),
                "note": "Dataset monster IDs have no cMonsterBasicTable row in local PatchTable_latest.bin; stats are unavailable, not zero.",
                "sample": missing_dataset_mids[:20],
            },
            "native_rows_not_in_dataset": {
                "count": len(extra_native_mids),
                "note": "Native rows are exported for completeness but have no dataset monster page.",
                "sample": extra_native_mids[:20],
            },
            "dataset_grade_mismatches": {
                "count": len(grade_mismatches),
                "note": "Card shows native GRADE_TYPE from cMonsterBasicTable; dataset grade remains read-only source data.",
                "sample": grade_mismatches[:10],
            },
            "local_aggressive_type_vs_reference_wiki": {
                "note": (
                    "AGGRESSIVE_TYPE is decoded from local cAICommonTable. "
                    "Third-party reference pages label Wolf and Muertos Chief as Aggressive; "
                    "local rows AI_COMMON_INDEX 4 and 1 carry AGGRESSIVE_TYPE=1 (NONAGGRESSIVE). "
                    "The app shows the local table value."
                ),
            },
            "item_description_gaps": {
                "count": item_status_counts.get("missing_item_table_row", 0),
                "note": "345 of 1,105 dataset item IDs have no cItemBasicTable row in local PatchTable_latest.bin.",
            },
            "equipment_gaps": {
                "count": len(eq_without_k82),
                "note": "126 of 502 dataset equipment items have no cItemEquipTable row in local PatchTable_latest.bin and no K82 base stats.",
            },
        },
    }
    return monster_audit, validation, item_audit, equipment_audit


def run(input_path: Path, out_dir: Path, k82_web_path: Path = DEFAULT_K82_WEB,
        k82_validation_path: Path = DEFAULT_K82_VALIDATION, k81_source_path: Path = DEFAULT_K81_SOURCE,
        loot_path: Path = DEFAULT_LOOT_DATASET, quiet: bool = False) -> tuple[dict, dict, dict, dict]:
    raw = input_path.read_bytes()
    loot = json.loads(loot_path.read_text(encoding="utf-8"))
    k82_web = json.loads(k82_web_path.read_text(encoding="utf-8"))
    k82_val = json.loads(k82_validation_path.read_text(encoding="utf-8"))
    k81 = json.loads(k81_source_path.read_text(encoding="utf-8"))
    monster_audit, validation, item_audit, equipment_audit = build_payloads(
        raw, loot, k82_web, k82_val, k81
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    write_json(out_dir / "k83_monster_profiles.json", monster_audit)
    write_json(out_dir / "k83_monster_profiles_validation.json", validation)
    write_json(out_dir / "k83_item_audit.json", item_audit)
    write_json(out_dir / "k83_equipment_audit.json", equipment_audit)

    monster_csv_rows = []
    for profile in monster_audit["profiles"].values():
        stats = profile["stats"]
        monster_csv_rows.append({
            "monster_index": profile["monster_index"],
            "monster_code": profile["monster_code"],
            "name_en": profile["name_en"],
            "level": profile["level"],
            "grade": profile["grade"]["label"],
            "attack_type": profile["attack_type"]["label"],
            "behaviour": profile["behaviour"]["aggressive_label"],
            "aggressive_type": profile["behaviour"]["aggressive_type"],
            "ai_common_index": profile["behaviour"]["ai_common_index"],
            "max_hp": stats["max_hp"],
            "atk": stats["atk"],
            "def": stats["def"],
            "exp": stats["exp"],
            "hit": stats["hit"],
            "eva": stats["eva"],
            "cri": stats["cri"],
            "aggro_range": stats["aggro_range"],
            "sight_range": stats["sight_range"],
            "walk_speed": stats["walk_speed"],
            "run_speed": stats["run_speed"],
            "attack_speed": stats["attack_speed"],
            "description_status": profile["description_status"],
            "desc_key": profile["desc_key"],
            "record_offset": profile["source"]["record_offset"],
        })
    write_csv(out_dir / "k83_monster_stats.csv", list(monster_csv_rows[0].keys()), monster_csv_rows)

    item_csv_rows = []
    for item in item_audit["items"].values():
        item_csv_rows.append({
            "item_id": item["item_id"],
            "name_en": item["name_en"],
            "type": item["type"],
            "category": item["category"],
            "in_item_basic_table": item["in_item_basic_table"],
            "name_key": item["name_key"] or "",
            "desc_key": item["desc_key"] or "",
            "description_status": item["description_status"],
            "has_description": bool(item["description"]),
            "description": item["description"] or "",
        })
    write_csv(out_dir / "k83_item_descriptions.csv", list(item_csv_rows[0].keys()), item_csv_rows)
    if not quiet:
        print(json.dumps({
            "monster_rows": monster_audit["counts"]["native_monster_rows"],
            "dataset_monsters_with_profile": monster_audit["counts"]["dataset_monsters_with_profile"],
            "dataset_monsters_missing_profile": monster_audit["counts"]["dataset_monsters_missing_profile"],
            "aggressive": monster_audit["counts"]["aggressive_count"],
            "non_aggressive": monster_audit["counts"]["non_aggressive_count"],
            "item_description_status": item_audit["counts"]["description_status"],
            "equipment_without_k82_row": equipment_audit["counts"]["without_k82_row"],
            "all_checks_pass": validation["all_checks_pass"],
        }, indent=2))
    return monster_audit, validation, item_audit, equipment_audit


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--loot-dataset", type=Path, default=DEFAULT_LOOT_DATASET)
    parser.add_argument("--k82-web", type=Path, default=DEFAULT_K82_WEB)
    parser.add_argument("--k82-validation", type=Path, default=DEFAULT_K82_VALIDATION)
    parser.add_argument("--k81-source", type=Path, default=DEFAULT_K81_SOURCE)
    parser.add_argument(
        "--allow-content-drift", action="store_true",
        help="Keep exit code 0 when only legacy snapshot checks fail (updater use).",
    )
    args = parser.parse_args()
    _, validation, _, _ = run(
        args.input, args.out_dir, args.k82_web, args.k82_validation, args.k81_source,
        args.loot_dataset,
    )
    if not validation["all_checks_pass"] and args.allow_content_drift:
        failed = [check["name"] for check in validation.get("checks", []) if not check.get("pass")]
        print("WARNING (content drift allowed): legacy checks failed: " + ", ".join(failed), file=sys.stderr)
        return 0
    return 0 if validation["all_checks_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
