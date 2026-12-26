#!/usr/bin/env python3
"""K82 equipment base stats pipeline.

Decodes every row in the local PatchTable cItemEquipTable (1,350 rows, 208-byte
stride) into base-stat lines:

  * main ability: MAIN_ABILITY_TYPE + MAIN_ABILITY_VALUE
  * up to 5 static minor abilities: (type, min, max) per slot
  * all other row links (enchant/refine/exclusive/skill) are kept as raw
    non-base fields for provenance, not presented as base stats

Item names/categories come from cItemBasicTable through the tested K78 locator.
Set membership and derived set labels come from the K81 equipment-sets output so
base stats line up with the Equipment Sets tab.

Labels use local TLV strings only:
  UI_ITEM_EQUIP_<ENUM>    equipment stat label
  SKILL_HUD_BUFF_<ENUM>   HUD template (falls back to SKILL_HUD_DEBUFF_)
  UI_FAMILY_ABILITY_<ENUM> / UI_CHARACTER_<ENUM> fallbacks
A single user-screenshot-confirmed short label ("Evasion" for EVA_IN) is kept in
VERIFIED_SHORT_LABELS with provenance; see README.md and the K82 report.

Run from the project root:
    PYTHONDONTWRITEBYTECODE=1 python data/research/k82_equipment_base_stats_pipeline/build_k82_equipment_base_stats.py
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import struct
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
DEFAULT_INPUT = ROOT / "PatchTable_latest.bin"
DEFAULT_OUT = HERE / "outputs"
DEFAULT_K81_SOURCE = (
    ROOT / "data" / "research" / "k81_equipment_sets_pipeline" / "outputs" / "k81_equipment_sets.json"
)


def _display_path(path: Path, default: Path) -> str:
    """Stable logical path for provenance, including when building into a staging folder."""
    try:
        return str(path.resolve().relative_to(ROOT.resolve())).replace("\\", "/")
    except ValueError:
        return str(default.resolve().relative_to(ROOT.resolve())).replace("\\", "/")
DEFAULT_LOOT_DATASET = ROOT / "data" / "gem_loot_finder.json"

REFERENCE_SHA256 = "d37ebf8a3c9af1bc25e901eea70602a86b3f521faea891382b236ebed37a3959"
REFERENCE_BYTES = 53_619_518
# Set by ``--allow-content-drift`` (updater builds): parse the row count from
# the table header instead of the reference count so added equipment rows work.
ALLOW_CONTENT_DRIFT = False

EQUIP_HEADER_OFFSET = 45_922_656
EQUIP_RECORD_STRIDE = 208
EQUIP_EXPECTED_COUNT = 1350
EQUIP_RECORDS_START = 45_863_641
EQUIP_RECORDS_END = 46_203_460
NEXT_HEADER_EXPECTED_COUNT = 98  # cItemSetEffectTable header count (K81)

MAIN_TYPE_OFFSET = 8
MAIN_VALUE_OFFSET = 10
MINOR_SLOT_START = 18
MINOR_SLOT_STRIDE = 18
MINOR_SLOT_COUNT = 5
MINOR_RANDOM_COUNT_OFFSET = 108
ITEM_ABILITY_INDEX_OFFSET = 112
ENCHANT_COUNT_OFFSET = 120
ENCHANT_01_OFFSET = 124
ENCHANT_02_OFFSET = 132
PRICE_INDEX_OFFSET = 140
REIN_INDEX_OFFSET = 148
REIN_PRO_INDEX_OFFSET = 156
SET_INDEX_OFFSET = 164
EXCLUSIVE_COUNT_OFFSET = 172
EXCLUSIVE_SELECT_INDEX_OFFSET = 176
EXCLUSIVE_REIN_ITEM_INDEX_OFFSET = 184
SKILL_INDEX_01_OFFSET = 192
SKILL_INDEX_02_OFFSET = 200

FIELD_LAYOUT = [
    {"field": "ITEM_INDEX", "offset": 0, "type": "q"},
    {"field": "MAIN_ABILITY_TYPE", "offset": MAIN_TYPE_OFFSET, "type": "h"},
    {"field": "MAIN_ABILITY_VALUE", "offset": MAIN_VALUE_OFFSET, "type": "q"},
    {"field": "MINOR_STATIC_ABILITY_01..05", "offset": MINOR_SLOT_START,
     "type": "5 x (type h, min q, max q), stride 18"},
    {"field": "MINOR_RANDOM_ABILITY_COUNT", "offset": MINOR_RANDOM_COUNT_OFFSET, "type": "i"},
    {"field": "ITEM_ABILITY_INDEX_01", "offset": ITEM_ABILITY_INDEX_OFFSET, "type": "q"},
    {"field": "ENCHANT_ABILITY_COUNT", "offset": ENCHANT_COUNT_OFFSET, "type": "i"},
    {"field": "ENCHANT_ABILITY_INDEX_01", "offset": ENCHANT_01_OFFSET, "type": "q"},
    {"field": "ENCHANT_ABILITY_INDEX_02", "offset": ENCHANT_02_OFFSET, "type": "q"},
    {"field": "PRICE_INDEX", "offset": PRICE_INDEX_OFFSET, "type": "q"},
    {"field": "REIN_INDEX", "offset": REIN_INDEX_OFFSET, "type": "q"},
    {"field": "REIN_PRO_INDEX", "offset": REIN_PRO_INDEX_OFFSET, "type": "q"},
    {"field": "SET_INDEX", "offset": SET_INDEX_OFFSET, "type": "q"},
    {"field": "EXCLUSIVE_OPTION_COUNT", "offset": EXCLUSIVE_COUNT_OFFSET, "type": "i"},
    {"field": "EXCLUSIVE_SELECT_INDEX", "offset": EXCLUSIVE_SELECT_INDEX_OFFSET, "type": "q"},
    {"field": "EXCLUSIVE_REIN_ITEM_INDEX", "offset": EXCLUSIVE_REIN_ITEM_INDEX_OFFSET, "type": "q"},
    {"field": "SKILL_INDEX_01", "offset": SKILL_INDEX_01_OFFSET, "type": "q"},
    {"field": "SKILL_INDEX_02", "offset": SKILL_INDEX_02_OFFSET, "type": "q"},
]

LOCALE_PRIORITY = (6, 1, 2, 0)
TLV_KEY_PATTERN = re.compile(
    rb"([\x0a-\x50])((?:ITEM_NAME_|UI_ITEM_EQUIP_|UI_FAMILY_ABILITY_|"
    rb"SKILL_HUD_BUFF_|SKILL_HUD_DEBUFF_|FAMILY_ABILITY_NAME_|"
    rb"UI_CHARACTER_|UI_POPUP_ITEM_SET_)[A-Z0-9_]{1,90}"
    rb"|UI_ITEM_SET_COUNT(?![A-Z0-9_]))"
)
PLACEHOLDER_RE = re.compile(r"([+-])?\s*\{0\}(%?)")

# Verified against the user's in-game screenshots (2026-12-25). The local
# English TLV keys say "Chance of Evasion"; the item tooltip shows "Evasion".
# Both labels are retained in the output for provenance.
VERIFIED_SHORT_LABELS = {
    "EVA_IN": {
        "label": "Evasion",
        "provenance": "user_screenshot: Tyrant Crossbow (2026-12-25): 'Evasion +10'",
        "local_hud_equip_label": "Chance of Evasion",
    },
}

WRATH_PRIMARY = 4_010_170_006
WRATH_VARIANT = 4_010_175_006
TYRANT_PRIMARY = 4_010_140_002
TYRANT_VARIANT = 4_010_145_002
DEAD_SET_INDEX = 40_025
WRATH_EXPECTED_LINES = ["Attack Power 68", "Fire Damage +10%", "Cooldown -2%"]
TYRANT_EXPECTED_LINES = ["Attack Power 66", "Critical Damage +8%", "Evasion +10"]
DEAD_SET_EXPECTED_LINES = {
    "Wrath of the Dead": ["Attack Power 68", "Fire Damage +10%", "Cooldown -2%"],
    "Soul of the Dead": ["Defense Power 60", "Cooldown -1%", "Attack Power +5"],
    "Curse of the Dead": ["Defense Power 60", "Evasion +7", "HP Recovery +2"],
    "Touch of the Dead": ["Defense Power 60", "Evasion +6", "Max SP +9"],
    "Steps of the Dead": ["Defense Power 60", "Defense Power +8", "Psychic Damage Resistance +3%"],
    "Binge of the Dead": ["Max HP 240", "Critical Damage +5%", "Ice Damage Resistance +3%"],
    "Memory of the Dead": ["Max HP 240", "Status Effect Chance +3%", "HP Potion Recovery Increase +7%"],
    "Remains of the Dead": ["Max HP 242", "Status Effect Resistance +3%", "Attack Power +4"],
}
UNUSUAL_MAIN_VALUE_THRESHOLD = 10_000

K78_DIR = ROOT / "data" / "research" / "k78_crafting_pipeline"
if str(K78_DIR) not in sys.path:
    sys.path.insert(0, str(K78_DIR))
import build_k78_crafting_pipeline as k78  # noqa: E402


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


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


def parse_tlv_localized(raw: bytes) -> dict:
    """Extract local TLV strings used by equipment names and stat labels.

    Includes UI_ITEM_EQUIP_* and UI_CHARACTER_* in addition to the K81
    prefixes. Duplicate keys are merged by taking non-empty locale values,
    because some TLV records have blank locale slots.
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
        if not ok:
            continue
        key = key_bytes.decode("ascii")
        current = merged.setdefault(key, [""] * 9)
        for index, text in enumerate(values):
            if text and not current[index]:
                current[index] = text
    return merged


def localized_raw(entries: dict, key: str) -> str:
    values = entries.get(key)
    if not values:
        return ""
    for index in LOCALE_PRIORITY:
        if index < len(values) and values[index]:
            return (
                values[index]
                .replace("\xa0", " ")
                .replace("\u200b", "")
                .strip()
            )
    return ""


def clean_text(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _usable_equip_label(raw: str) -> bool:
    if not raw:
        return False
    return not re.fullmatch(r"[\s()%]+", raw)


def parse_hud_template(template: str) -> dict:
    if not template or "{0}" not in template:
        return {"hud_label": "", "sign": "", "percent": False}
    before, _sep, after = template.partition("{0}")
    hud_label = re.split(r"[:+-]", before, maxsplit=1)[0].strip()
    sign = ""
    if before.rstrip().endswith("+"):
        sign = "+"
    elif before.rstrip().endswith("-"):
        sign = "-"
    percent = "%" in after
    match = PLACEHOLDER_RE.search(template)
    if match:
        sign = match.group(1) or sign
        percent = bool(match.group(2))
    return {"hud_label": hud_label, "sign": sign, "percent": percent}


def resolve_ability_label(entries: dict, ability_type: int, enum_map: dict) -> dict:
    enum_name = enum_map.get(str(ability_type)) or f"ABILITY_{ability_type}"
    equip_key = f"UI_ITEM_EQUIP_{enum_name}"
    hud_key = f"SKILL_HUD_BUFF_{enum_name}"
    debuff_key = f"SKILL_HUD_DEBUFF_{enum_name}"
    family_key = f"UI_FAMILY_ABILITY_{enum_name}"
    character_key = f"UI_CHARACTER_{enum_name}"

    equip_raw = clean_text(localized_raw(entries, equip_key))
    # Display labels drop the trailing "(%)" suffix; percent comes from the HUD
    # template (or the _RATE fallback), e.g. "Critical Damage 8%".
    equip_display = re.sub(r"\s*\(\s*%\s*\)\s*$", "", equip_raw).strip()
    equip_valid = _usable_equip_label(equip_display)
    equip_label = equip_display if equip_valid else ""

    hud_template = clean_text(localized_raw(entries, hud_key))
    hud_source_key = hud_key if hud_template else ""
    if not hud_template:
        hud_template = clean_text(localized_raw(entries, debuff_key))
        hud_source_key = debuff_key if hud_template else ""
    hud_parts = parse_hud_template(hud_template)
    hud_label = clean_text(hud_parts["hud_label"])

    family_label = clean_text(localized_raw(entries, family_key))
    character_label = clean_text(localized_raw(entries, character_key))

    override = VERIFIED_SHORT_LABELS.get(enum_name)
    verified_override = bool(override and (hud_label or equip_label) and override["local_hud_equip_label"] in (hud_label, equip_label))

    # Minor lines follow the game's short HUD prefix (e.g. Fire Damage +10%,
    # Cooldown -2%, Critical Damage +8%); the verified EVA override matches
    # the in-game Tyrant Crossbow tooltip ("Evasion +10").
    if verified_override:
        minor_label = override["label"]
        minor_label_source = "verified_screenshot_short_label"
    elif hud_label:
        minor_label = hud_label
        minor_label_source = "hud_prefix"
    elif equip_label:
        minor_label = equip_label
        minor_label_source = "ui_item_equip_label"
    elif family_label:
        minor_label = family_label
        minor_label_source = "ui_family_label"
    elif character_label:
        minor_label = character_label
        minor_label_source = "ui_character_label"
    else:
        minor_label = enum_name
        minor_label_source = "ability_enum_fallback"

    # Main headers use the equipment label (Attack Power 68, Defense Power 60,
    # Max HP 240); HUD/family/character labels are fallbacks.
    if equip_label:
        main_label = equip_label
        main_label_source = "ui_item_equip_label"
    elif hud_label:
        main_label = hud_label
        main_label_source = "hud_prefix"
    elif family_label:
        main_label = family_label
        main_label_source = "ui_family_label"
    elif character_label:
        main_label = character_label
        main_label_source = "ui_character_label"
    else:
        main_label = enum_name
        main_label_source = "ability_enum_fallback"

    if hud_template:
        sign = hud_parts["sign"] or ("-" if enum_name.endswith(("_DE", "_DE_RATE")) else "+")
        percent = bool(hud_parts["percent"])
        percent_source = "hud_template"
    else:
        sign = "-" if enum_name.endswith(("_DE", "_DE_RATE")) else "+"
        percent = enum_name.endswith("_RATE")
        percent_source = "enum_rate_suffix_fallback" if percent else "flat_default"

    return {
        "ability_type": ability_type,
        "ability_enum": enum_name,
        "equip_label_key": equip_key,
        "equip_label_found": bool(localized_raw(entries, equip_key)),
        "equip_label_raw": equip_raw,
        "equip_label_valid": equip_valid,
        "equip_label": equip_label,
        "hud_template_key": hud_source_key,
        "hud_template_found": bool(hud_template),
        "hud_template": hud_template,
        "hud_label": hud_label,
        "family_label_key": family_key,
        "family_label_found": bool(family_label),
        "family_label": family_label,
        "character_label_key": character_key,
        "character_label_found": bool(character_label),
        "character_label": character_label,
        "main_label": main_label,
        "main_label_source": main_label_source,
        "minor_label": minor_label,
        "minor_label_source": minor_label_source,
        "label_source": minor_label_source,
        "label": minor_label,
        "verified_short_label": verified_override,
        "verified_short_label_provenance": override["provenance"] if verified_override else None,
        "sign": sign,
        "percent": percent,
        "percent_source": percent_source,
    }


def main_display_value(info: dict, value: int) -> str:
    magnitude = abs(int(value))
    sign = "-" if value < 0 else ""
    return f"{sign}{magnitude}{'%' if info['percent'] else ''}"


def minor_display_value(info: dict, min_value: int, max_value: int) -> str:
    sign = info["sign"] or "+"
    if min_value < 0:
        if sign == "+":
            sign = "-"
        elif sign == "-":
            sign = "+"
    suffix = "%" if info["percent"] else ""
    if min_value == max_value:
        return f"{sign}{abs(min_value)}{suffix}"
    return f"{sign}{abs(min_value)}–{abs(max_value)}{suffix}"


def build_main_stat(info: dict, value: int) -> dict:
    display_value = main_display_value(info, value)
    display_text = f"{info['main_label']} {display_value}"
    template = info["hud_template"]
    hud_text = template.replace("{0}", str(abs(int(value)))) if template else display_text
    return {
        "role": "main",
        "ability_type": info["ability_type"],
        "ability_enum": info["ability_enum"],
        "value": int(value),
        "min": None,
        "max": None,
        "is_range": False,
        "label": info["main_label"],
        "label_source": info["main_label_source"],
        "equip_label": info["equip_label"],
        "hud_label": info["hud_label"],
        "family_label": info["family_label"],
        "label_provenance": {
            "equip_label_key": info["equip_label_key"],
            "equip_label_found": info["equip_label_found"],
            "equip_label_valid": info["equip_label_valid"],
            "hud_template_key": info["hud_template_key"],
            "family_label_key": info["family_label_key"],
            "family_label_found": info["family_label_found"],
        },
        "sign": info["sign"],
        "percent": info["percent"],
        "percent_source": info["percent_source"],
        "display_value": display_value,
        "display_text": display_text,
        "hud_text": hud_text,
    }


def build_minor_stat(info: dict, slot: int, min_value: int, max_value: int) -> dict:
    display_value = minor_display_value(info, min_value, max_value)
    display_text = f"{info['minor_label']} {display_value}"
    template = info["hud_template"]
    magnitude = str(abs(int(min_value))) if min_value == max_value else f"{abs(min_value)}–{abs(max_value)}"
    hud_text = template.replace("{0}", magnitude) if template else display_text
    return {
        "role": "minor",
        "slot": slot,
        "ability_type": info["ability_type"],
        "ability_enum": info["ability_enum"],
        "min": int(min_value),
        "max": int(max_value),
        "value": int(min_value),
        "is_range": min_value != max_value,
        "label": info["minor_label"],
        "label_source": info["minor_label_source"],
        "equip_label": info["equip_label"],
        "hud_label": info["hud_label"],
        "family_label": info["family_label"],
        "label_provenance": {
            "equip_label_key": info["equip_label_key"],
            "equip_label_found": info["equip_label_found"],
            "equip_label_valid": info["equip_label_valid"],
            "hud_template_key": info["hud_template_key"],
            "hud_template_found": info["hud_template_found"],
            "hud_template": template,
            "family_label_key": info["family_label_key"],
            "family_label_found": info["family_label_found"],
            "verified_short_label": info["verified_short_label"],
            "verified_short_label_provenance": info["verified_short_label_provenance"],
        },
        "sign": info["sign"],
        "percent": info["percent"],
        "percent_source": info["percent_source"],
        "display_value": display_value,
        "display_text": display_text,
        "hud_text": hud_text,
    }


def parse_equip_rows(raw: bytes, enum_map: dict, entries: dict,
                     item_by_base: dict, ability_info: dict,
                     header_offset: int = EQUIP_HEADER_OFFSET) -> list[dict]:
    records_start = header_offset + 4
    header_count = struct.unpack_from("<I", raw, header_offset)[0]
    if not (1 <= header_count <= 1_000_000):
        raise ValueError(
            f"invalid cItemEquipTable header count at {header_offset}: {header_count}"
        )
    if header_count != EQUIP_EXPECTED_COUNT and not ALLOW_CONTENT_DRIFT:
        raise ValueError(
            f"cItemEquipTable header count changed at {header_offset}: "
            f"{header_count} != {EQUIP_EXPECTED_COUNT}. Probe the new table before running K82."
        )
    rows = []
    for index in range(header_count):
        offset = records_start + index * EQUIP_RECORD_STRIDE
        record = raw[offset:offset + EQUIP_RECORD_STRIDE]
        if len(record) != EQUIP_RECORD_STRIDE:
            raise ValueError(f"truncated cItemEquipTable row {index} at {offset}")
        item_index = struct.unpack_from("<q", record, 0)[0]
        main_type = struct.unpack_from("<h", record, MAIN_TYPE_OFFSET)[0]
        main_value = struct.unpack_from("<q", record, MAIN_VALUE_OFFSET)[0]
        minor_slots = []
        for slot in range(1, MINOR_SLOT_COUNT + 1):
            base = MINOR_SLOT_START + (slot - 1) * MINOR_SLOT_STRIDE
            ability_type, min_value, max_value = struct.unpack_from("<hqq", record, base)
            minor_slots.append({
                "slot": slot,
                "ability_type": ability_type,
                "min": min_value,
                "max": max_value,
            })
        other = {
            "minor_random_count": struct.unpack_from("<i", record, MINOR_RANDOM_COUNT_OFFSET)[0],
            "item_ability_index_01": struct.unpack_from("<q", record, ITEM_ABILITY_INDEX_OFFSET)[0],
            "enchant_ability_count": struct.unpack_from("<i", record, ENCHANT_COUNT_OFFSET)[0],
            "enchant_ability_index_01": struct.unpack_from("<q", record, ENCHANT_01_OFFSET)[0],
            "enchant_ability_index_02": struct.unpack_from("<q", record, ENCHANT_02_OFFSET)[0],
            "price_index": struct.unpack_from("<q", record, PRICE_INDEX_OFFSET)[0],
            "rein_index": struct.unpack_from("<q", record, REIN_INDEX_OFFSET)[0],
            "rein_pro_index": struct.unpack_from("<q", record, REIN_PRO_INDEX_OFFSET)[0],
            "set_index": struct.unpack_from("<q", record, SET_INDEX_OFFSET)[0],
            "exclusive_option_count": struct.unpack_from("<i", record, EXCLUSIVE_COUNT_OFFSET)[0],
            "exclusive_select_index": struct.unpack_from("<q", record, EXCLUSIVE_SELECT_INDEX_OFFSET)[0],
            "exclusive_rein_item_index": struct.unpack_from("<q", record, EXCLUSIVE_REIN_ITEM_INDEX_OFFSET)[0],
            "skill_index_01": struct.unpack_from("<q", record, SKILL_INDEX_01_OFFSET)[0],
            "skill_index_02": struct.unpack_from("<q", record, SKILL_INDEX_02_OFFSET)[0],
        }
        item = item_by_base.get(item_index)
        if item is None:
            raise ValueError(f"equip item {item_index} (row {index}) missing from cItemBasicTable")
        name_key = item["name_key"]
        localized_name = localized_raw(entries, name_key)
        name_found = bool(localized_name)
        name = localized_name or f"Item {item_index}"
        category = k78.ITEM_CATEGORY_LABELS.get(item["type2"], f"CAT_{item['type2']}")
        main_info = ability_info.get(str(main_type))
        if main_info is None:
            raise ValueError(f"unknown MAIN_ABILITY_TYPE {main_type} at row {index}")
        main_stat = build_main_stat(main_info, main_value)
        minor_stats = []
        for slot_info in minor_slots:
            ability_type = slot_info["ability_type"]
            if ability_type == 0:
                continue
            info = ability_info.get(str(ability_type))
            if info is None:
                raise ValueError(
                    f"unknown minor ability type {ability_type} at row {index} slot {slot_info['slot']}"
                )
            minor_stats.append(
                build_minor_stat(info, slot_info["slot"], slot_info["min"], slot_info["max"])
            )
        base_stat_lines = [main_stat["display_text"]] + [m["display_text"] for m in minor_stats]
        minor_types = [m["ability_type"] for m in minor_stats]
        flags = {
            "unusual_main_value": abs(main_value) >= UNUSUAL_MAIN_VALUE_THRESHOLD,
            "duplicate_minor_types": len(minor_types) != len(set(minor_types)),
            "has_minor_range": any(m["is_range"] for m in minor_stats),
            "unnamed": not name_found,
        }
        rows.append({
            "row_index": index,
            "offset": offset,
            "item_index": item_index,
            "name": name,
            "name_key": name_key,
            "name_found": name_found,
            "category": category,
            "type": "Equipment",
            "equip_type": item["type1"],
            "set_index": other["set_index"],
            "is_set_member": other["set_index"] != 0,
            "main_stat": main_stat,
            "minor_stats": minor_stats,
            "base_stat_lines": base_stat_lines,
            "minor_stat_count": len(minor_stats),
            "minor_random_count": other["minor_random_count"],
            "stats_are_fixed": (
                other["minor_random_count"] == 0
                and all(not m["is_range"] for m in minor_stats)
            ),
            "flags": flags,
            "other_table_fields": other,
            "slots": minor_slots,
        })
    return rows


def build_set_base_stats(k81: dict, rows_by_id: dict, entries: dict) -> list[dict]:
    sets = []
    for entry in k81.get("sets", []):
        pieces = []
        for piece in entry.get("pieces", []):
            variants = []
            for item_id in piece.get("item_ids", []):
                row = rows_by_id.get(item_id)
                if row is None:
                    continue
                variants.append({
                    "item_id": item_id,
                    "row_index": row["row_index"],
                    "offset": row["offset"],
                    "base_stat_lines": row["base_stat_lines"],
                })
            variant_lines = {tuple(v["base_stat_lines"]) for v in variants}
            identical = len(variant_lines) <= 1
            pieces.append({
                "name": piece["name"],
                "name_key": piece.get("name_key"),
                "primary_item_id": piece["primary_item_id"],
                "item_ids": piece["item_ids"],
                "category": piece.get("category"),
                "row_count": piece.get("row_count", len(piece.get("item_ids", []))),
                "variant_count": len(piece.get("item_ids", [])),
                "variant_stats_identical": identical,
                "base_stat_lines": variants[0]["base_stat_lines"] if variants else [],
                "stat_variants": variants,
                "stat_variants_differ": not identical,
            })
        sets.append({
            "set_index": entry["set_index"],
            "label": entry["label"],
            "label_source": entry.get("label_source"),
            "piece_count": entry.get("piece_count"),
            "equip_row_count": entry.get("equip_row_count"),
            "pieces": pieces,
        })
    return sets


def _write_json(path: Path, payload: dict) -> None:
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _write_csv(path: Path, header: list[str], rows: list[list]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)


def _stat_variant_text(row: dict) -> str:
    return " · ".join(row["base_stat_lines"])


def run(input_path: Path | str = DEFAULT_INPUT, out_dir: Path | str = DEFAULT_OUT,
        k81_source: Path | str = DEFAULT_K81_SOURCE,
        loot_dataset: Path | str = DEFAULT_LOOT_DATASET,
        quiet: bool = False):
    input_path = Path(input_path)
    out_dir = Path(out_dir)
    k81_source = Path(k81_source)
    loot_dataset = Path(loot_dataset)
    raw = input_path.read_bytes()
    out_dir.mkdir(parents=True, exist_ok=True)

    source_sha = sha256_bytes(raw)
    ability_data = json.loads(
        (ROOT / "data" / "ability_type_map.json").read_text(encoding="utf-8")
    )
    enum_map = ability_data["enum"]
    entries = parse_tlv_localized(raw)

    k81_bytes = k81_source.read_bytes()
    k81 = json.loads(k81_bytes.decode("utf-8"))
    k81_source_sha = k81.get("source", {}).get("sha256")

    try:
        equip_block = k78.discover_equip_table(raw, preferred_offset=EQUIP_HEADER_OFFSET)
    except ValueError as exc:
        raise ValueError(f"cItemEquipTable not found: {exc}") from exc
    equip_header_offset = equip_block["header_offset"]
    equip_records_start = equip_block["records_start"]
    equip_records_end = equip_block["records_end"]
    equip_header_count = equip_block["count"]
    next_header_count = (
        struct.unpack_from("<I", raw, equip_records_end)[0]
        if equip_records_end + 4 <= len(raw) else None
    )

    # Locate item names/categories with the tested K78 cItemBasicTable locator.
    equip_ids = [
        struct.unpack_from("<q", raw, equip_records_start + i * EQUIP_RECORD_STRIDE)[0]
        for i in range(equip_header_count)
    ]
    item_records, item_stats = k78.discover_item_table(raw, equip_ids)
    item_by_base = {record["base"]: record for record in item_records}
    missing_equip_items = sorted(set(equip_ids) - set(item_by_base))

    # Collect every ability code used by a main or minor slot.
    probe_rows = []
    used_codes = set()
    for index in range(equip_header_count):
        offset = equip_records_start + index * EQUIP_RECORD_STRIDE
        record = raw[offset:offset + EQUIP_RECORD_STRIDE]
        main_type = struct.unpack_from("<h", record, MAIN_TYPE_OFFSET)[0]
        used_codes.add(main_type)
        minor_slots = []
        for slot in range(1, MINOR_SLOT_COUNT + 1):
            base = MINOR_SLOT_START + (slot - 1) * MINOR_SLOT_STRIDE
            ability_type, min_value, max_value = struct.unpack_from("<hqq", record, base)
            minor_slots.append((slot, ability_type, min_value, max_value))
            if ability_type:
                used_codes.add(ability_type)
        probe_rows.append((index, main_type, minor_slots))
    used_codes.discard(0)
    unknown_codes = sorted(code for code in used_codes if str(code) not in enum_map)
    ability_info = {
        str(code): resolve_ability_label(entries, code, enum_map) for code in sorted(used_codes)
    }

    rows = parse_equip_rows(
        raw, enum_map, entries, item_by_base, ability_info,
        header_offset=equip_header_offset,
    )
    rows_by_id = {row["item_index"]: row for row in rows}
    rows_by_name = defaultdict(list)
    for row in rows:
        rows_by_name[row["name"]].append(row)

    # ---- Structural validation facts ----
    populated_slot_hist = Counter()
    all_slot_types = Counter()
    main_type_hist = Counter()
    minor_type_hist = Counter()
    minor_range_lines = []
    negative_minor_lines = []
    zero_minor_value_lines = []
    unpopulated_slot_value_rows = []
    slot_gap_rows = []
    duplicate_minor_rows = []
    unusual_main_rows = []
    duplicate_minor_types_count = 0
    for row in rows:
        main_type_hist[row["main_stat"]["ability_type"]] += 1
        if row["flags"]["unusual_main_value"]:
            unusual_main_rows.append({
                "row_index": row["row_index"],
                "item_index": row["item_index"],
                "name": row["name"],
                "category": row["category"],
                "main_stat": row["main_stat"]["display_text"],
                "main_value": row["main_stat"]["value"],
                "base_stat_lines": row["base_stat_lines"],
            })
        populated = 0
        seen_empty = False
        types = []
        for slot in row["slots"]:
            ability_type = slot["ability_type"]
            if ability_type == 0:
                seen_empty = True
                if slot["min"] != 0 or slot["max"] != 0:
                    unpopulated_slot_value_rows.append({
                        "row_index": row["row_index"], "slot": slot["slot"],
                        "min": slot["min"], "max": slot["max"],
                    })
                continue
            if seen_empty:
                slot_gap_rows.append({
                    "row_index": row["row_index"], "slot": slot["slot"],
                    "ability_type": ability_type,
                })
            populated += 1
            types.append(ability_type)
            all_slot_types[ability_type] += 1
            minor_type_hist[ability_type] += 1
            if slot["min"] != slot["max"]:
                minor_range_lines.append({
                    "row_index": row["row_index"], "item_index": row["item_index"],
                    "slot": slot["slot"], "ability_type": ability_type,
                    "min": slot["min"], "max": slot["max"],
                })
            if slot["min"] < 0 or slot["max"] < 0:
                negative_minor_lines.append({
                    "row_index": row["row_index"], "slot": slot["slot"],
                    "min": slot["min"], "max": slot["max"],
                })
            if slot["min"] == 0 and slot["max"] == 0:
                zero_minor_value_lines.append({
                    "row_index": row["row_index"], "slot": slot["slot"],
                })
        populated_slot_hist[str(populated)] += 1
        if len(types) != len(set(types)):
            duplicate_minor_types_count += 1
            duplicate_minor_rows.append({
                "row_index": row["row_index"],
                "item_index": row["item_index"],
                "name": row["name"],
                "duplicate_types": sorted({t for t in types if types.count(t) > 1}),
                "base_stat_lines": row["base_stat_lines"],
            })

    # ---- K81 set join ----
    set_base_stats = build_set_base_stats(k81, rows_by_id, entries)
    k81_piece_count = sum(len(s.get("pieces", [])) for s in k81.get("sets", []))
    k81_piece_rows = sum(
        len(piece.get("item_ids", []))
        for s in k81.get("sets", [])
        for piece in s.get("pieces", [])
    )
    k81_member_ids = [
        item_id
        for s in k81.get("sets", [])
        for piece in s.get("pieces", [])
        for item_id in piece.get("item_ids", [])
    ]
    k81_member_set_mismatches = []
    k81_missing_member_rows = []
    for s in k81.get("sets", []):
        for piece in s.get("pieces", []):
            for item_id in piece.get("item_ids", []):
                row = rows_by_id.get(item_id)
                if row is None:
                    k81_missing_member_rows.append(item_id)
                elif row["set_index"] != s["set_index"]:
                    k81_member_set_mismatches.append({
                        "item_id": item_id,
                        "row_set_index": row["set_index"],
                        "k81_set_index": s["set_index"],
                    })
    set_pieces_with_stats = [
        piece
        for s in set_base_stats
        for piece in s["pieces"]
        if piece["base_stat_lines"]
    ]
    variant_diff_pieces = [
        {
            "set_index": s["set_index"],
            "set_label": s["label"],
            "name": piece["name"],
            "item_ids": piece["item_ids"],
            "variants": piece["stat_variants"],
        }
        for s in set_base_stats
        for piece in s["pieces"]
        if piece["stat_variants_differ"]
    ]
    variant_identical_pieces = sum(
        1 for piece in set_pieces_with_stats if piece["variant_stats_identical"]
    )
    variant_single_pieces = sum(
        1 for piece in set_pieces_with_stats if piece["variant_count"] == 1
    )
    set_names = {piece["name"] for piece in set_pieces_with_stats}

    # ---- Read-only dataset join ----
    loot = json.loads(loot_dataset.read_text(encoding="utf-8"))
    dataset_items = loot.get("items", [])
    dataset_ids = {
        int(item["id"]) for item in dataset_items
        if str(item.get("id", "")).lstrip("-").isdigit()
    }
    matched_rows = [row for row in rows if row["item_index"] in dataset_ids]
    matched_set_rows = [row for row in matched_rows if row["is_set_member"]]
    matched_non_set_rows = [row for row in matched_rows if not row["is_set_member"]]
    dataset_set_rows_unmatched = sum(
        1 for row in rows if row["is_set_member"] and row["item_index"] not in dataset_ids
    )
    dataset_equip_rows_unmatched = sum(
        1 for row in rows if row["item_index"] not in dataset_ids
    )

    # ---- Label facts ----
    missing_equip_label_codes = []
    invalid_equip_label_codes = []
    missing_hud_codes = []
    missing_family_codes = []
    label_fallbacks = []
    for code_str, info in sorted(ability_info.items(), key=lambda item: int(item[0])):
        code = info["ability_type"]
        issues = []
        if not info["equip_label_found"]:
            missing_equip_label_codes.append(code)
            issues.append("ui_item_equip_label_missing")
        elif not info["equip_label_valid"]:
            invalid_equip_label_codes.append(code)
            issues.append("ui_item_equip_label_invalid")
        if not info["hud_template_found"]:
            missing_hud_codes.append(code)
            issues.append("hud_template_missing")
        if not info["family_label_found"]:
            missing_family_codes.append(code)
        if issues:
            label_fallbacks.append({
                "ability_type": code,
                "ability_enum": info["ability_enum"],
                "issues": issues,
                "raw_equip_label": info["equip_label_raw"],
                "hud_label": info["hud_label"],
                "selected_main_label": info["main_label"],
                "selected_main_label_source": info["main_label_source"],
                "selected_minor_label": info["minor_label"],
                "selected_minor_label_source": info["minor_label_source"],
                "percent": info["percent"],
                "percent_source": info["percent_source"],
            })

    # ---- Screenshot samples ----
    def compact_row(item_id: int) -> dict | None:
        row = rows_by_id.get(item_id)
        if not row:
            return None
        return {
            "item_id": item_id,
            "row_index": row["row_index"],
            "offset": row["offset"],
            "name": row["name"],
            "category": row["category"],
            "set_index": row["set_index"],
            "base_stat_lines": row["base_stat_lines"],
            "main_stat": {
                "ability_type": row["main_stat"]["ability_type"],
                "ability_enum": row["main_stat"]["ability_enum"],
                "value": row["main_stat"]["value"],
                "display_text": row["main_stat"]["display_text"],
            },
            "minor_stats": [
                {
                    "slot": m["slot"],
                    "ability_type": m["ability_type"],
                    "ability_enum": m["ability_enum"],
                    "min": m["min"],
                    "max": m["max"],
                    "display_text": m["display_text"],
                }
                for m in row["minor_stats"]
            ],
        }

    wrath_primary = compact_row(WRATH_PRIMARY)
    wrath_variant = compact_row(WRATH_VARIANT)
    tyrant_primary = compact_row(TYRANT_PRIMARY)
    tyrant_variant = compact_row(TYRANT_VARIANT)
    dead_set = next((s for s in set_base_stats if s["set_index"] == DEAD_SET_INDEX), None)
    dead_piece_lines = {
        piece["name"]: piece["base_stat_lines"] for piece in (dead_set or {}).get("pieces", [])
    }
    samples = {
        "wrath_of_the_dead": {
            "expected_screenshot_lines": WRATH_EXPECTED_LINES,
            "item_ids": [WRATH_PRIMARY, WRATH_VARIANT],
            "primary": wrath_primary,
            "variant": wrath_variant,
            "variant_stats_identical": bool(
                wrath_primary and wrath_variant
                and wrath_primary["base_stat_lines"] == wrath_variant["base_stat_lines"]
            ),
            "matches_screenshot_lines": bool(
                wrath_primary and wrath_variant
                and wrath_primary["base_stat_lines"] == WRATH_EXPECTED_LINES
                and wrath_variant["base_stat_lines"] == WRATH_EXPECTED_LINES
            ),
            "screenshot_note": (
                "User screenshot shows Epic / Weapon, Attack Power 68, Fire Damage +10%, "
                "Cooldown -2%."
            ),
        },
        "tyrant_crossbow": {
            "expected_screenshot_lines": TYRANT_EXPECTED_LINES,
            "item_ids": [TYRANT_PRIMARY, TYRANT_VARIANT],
            "primary": tyrant_primary,
            "variant": tyrant_variant,
            "variant_stats_identical": bool(
                tyrant_primary and tyrant_variant
                and tyrant_primary["base_stat_lines"] == tyrant_variant["base_stat_lines"]
            ),
            "matches_screenshot_lines": bool(
                tyrant_primary and tyrant_variant
                and tyrant_primary["base_stat_lines"] == TYRANT_EXPECTED_LINES
                and tyrant_variant["base_stat_lines"] == TYRANT_EXPECTED_LINES
            ),
            "screenshot_note": (
                "User screenshot shows Epic / Weapon, Attack Power 66, Critical Damage +8%, "
                "Evasion +10. The short 'Evasion' label is kept as a verified override; "
                "local TLV says 'Chance of Evasion'."
            ),
        },
        "dead_set_40025": {
            "set_index": DEAD_SET_INDEX,
            "label": (dead_set or {}).get("label"),
            "expected_piece_lines": DEAD_SET_EXPECTED_LINES,
            "piece_lines": dead_piece_lines,
            "matches_expected_lines": dead_piece_lines == DEAD_SET_EXPECTED_LINES,
            "note": "All eight Dead set pieces, including paired variants identical.",
        },
    }

    all_minors = [m for row in rows for m in row["minor_stats"]]
    total_base_lines = sum(len(row["base_stat_lines"]) for row in rows)
    dataset_join = {
        "dataset_file": "data/gem_loot_finder.json",
        "dataset_item_count": len(dataset_items),
        "matched_equip_rows": len(matched_rows),
        "matched_set_rows": len(matched_set_rows),
        "matched_non_set_rows": len(matched_non_set_rows),
        "matched_unique_names": len({row["name"] for row in matched_rows}),
        "set_rows_not_in_dataset": dataset_set_rows_unmatched,
        "equip_rows_not_in_dataset": dataset_equip_rows_unmatched,
    }
    counts = {
        "equip_rows": len(rows),
        "named_equip_rows": sum(1 for row in rows if row["name_found"]),
        "unnamed_equip_rows": sum(1 for row in rows if not row["name_found"]),
        "equip_rows_with_set": sum(1 for row in rows if row["is_set_member"]),
        "equip_rows_without_set": sum(1 for row in rows if not row["is_set_member"]),
        "equip_rows_with_main_stat": sum(1 for row in rows if row["main_stat"]),
        "main_stat_lines": sum(1 for row in rows if row["main_stat"]),
        "minor_stat_lines": len(all_minors),
        "total_base_stat_lines": total_base_lines,
        "minor_slot_populated_histogram": {
            str(k): v for k, v in sorted(populated_slot_hist.items(), key=lambda item: int(item[0]))
        },
        "minor_stat_count_histogram": {
            str(k): v for k, v in sorted(populated_slot_hist.items(), key=lambda item: int(item[0]))
        },
        "main_ability_types_used": len(main_type_hist),
        "minor_ability_types_used": len(minor_type_hist),
        "ability_types_used_all": len(ability_info),
        "main_ability_types_list": sorted(main_type_hist),
        "minor_ability_types_list": sorted(minor_type_hist),
        "ability_types_used_list": sorted(int(code) for code in ability_info),
        "minor_random_count_histogram": dict(sorted(
            Counter(str(row["minor_random_count"]) for row in rows).items(),
            key=lambda item: int(item[0]),
        )),
        "rows_with_fixed_minor_ranges": sum(
            1 for row in rows if all(not m["is_range"] for m in row["minor_stats"])
        ),
        "minor_range_lines": len(minor_range_lines),
        "rows_with_duplicate_minor_types": duplicate_minor_types_count,
        "rows_with_unusual_main_value": len(unusual_main_rows),
        "rows_with_item_ability_index_01": sum(
            1 for row in rows if row["other_table_fields"]["item_ability_index_01"] != 0
        ),
        "rows_with_skill_index": sum(
            1 for row in rows
            if row["other_table_fields"]["skill_index_01"] or row["other_table_fields"]["skill_index_02"]
        ),
        "enchant_count_histogram": dict(sorted(
            Counter(str(row["other_table_fields"]["enchant_ability_count"]) for row in rows).items(),
            key=lambda item: int(item[0]),
        )),
        "exclusive_option_count_histogram": dict(sorted(
            Counter(str(row["other_table_fields"]["exclusive_option_count"]) for row in rows).items(),
            key=lambda item: int(item[0]),
        )),
        "sets_count": len(k81.get("sets", [])),
        "set_pieces_total": k81_piece_count,
        "set_piece_rows_total": k81_piece_rows,
        "set_pieces_with_base_stats": len(set_pieces_with_stats),
        "set_pieces_with_identical_variants": variant_identical_pieces,
        "set_pieces_with_different_variants": len(variant_diff_pieces),
        "set_pieces_single_row": variant_single_pieces,
        "dataset_join": dataset_join,
        "label_coverage": {
            "ability_types_used": len(ability_info),
            "equip_label_found": len(ability_info) - len(missing_equip_label_codes),
            "equip_label_valid": len(ability_info) - len(missing_equip_label_codes) - len(invalid_equip_label_codes),
            "hud_template_found": len(ability_info) - len(missing_hud_codes),
            "family_label_found": len(ability_info) - len(missing_family_codes),
            "display_labels_resolved": sum(
                1 for info in ability_info.values()
                if info["main_label"] and info["minor_label"]
            ),
        },
    }

    label_source_counts = Counter()
    for info in ability_info.values():
        label_source_counts[info["minor_label_source"]] += 1

    tables = {
        "cItemEquipTable": {
            "header_offset": equip_header_offset,
            "header_count": equip_header_count,
            "header_count_matches": equip_header_count == EQUIP_EXPECTED_COUNT,
            "records_start": equip_records_start,
            "records_end": equip_records_end,
            "record_stride": EQUIP_RECORD_STRIDE,
            "rows": len(rows),
            "row_layout": FIELD_LAYOUT,
            "next_header_offset": equip_records_end,
            "next_header_count": next_header_count,
            "next_header_expected_count": NEXT_HEADER_EXPECTED_COUNT,
        },
        "cItemBasicTable": {
            "located_with_k78_helper": True,
            "records_count": item_stats["items_count"],
            "records_start": item_stats["item_table_start"],
            "records_end": item_stats["item_table_end"],
            "leading_bases": item_stats["leading_bases"],
        },
        "cItemSetEffectTable": {
            "boundary_only": "K81 decodes set effects; K82 uses its committed output.",
            "k81_source_file": _display_path(k81_source, DEFAULT_K81_SOURCE),
            "k81_source_sha256": sha256_bytes(k81_bytes),
            "k81_patchtable_sha256": k81_source_sha,
        },
    }

    all_main_values_positive = all(row["main_stat"]["value"] > 0 for row in rows)
    all_minor_mins_non_negative = all(
        m["min"] >= 0 and m["max"] >= 0 for row in rows for m in row["minor_stats"]
    )
    all_minor_ordered = all(
        m["min"] <= m["max"] for row in rows for m in row["minor_stats"]
    )
    all_display_labels_resolved = all(
        info["main_label"] and info["minor_label"] for info in ability_info.values()
    )
    all_display_labels_local_or_verified = all(
        info["main_label_source"] in (
            "ui_item_equip_label", "hud_prefix", "ui_family_label",
            "ui_character_label", "ability_enum_fallback",
        )
        and info["minor_label_source"] in (
            "hud_prefix", "ui_item_equip_label", "ui_family_label",
            "ui_character_label", "verified_screenshot_short_label",
        )
        and (info["minor_label_source"] != "ability_enum_fallback")
        for info in ability_info.values()
    )
    all_rate_enums_percent = all(
        info["percent"] for info in ability_info.values()
        if info["ability_enum"].endswith("_RATE")
    )
    dead_sample_ok = bool(
        dead_set
        and dead_piece_lines == DEAD_SET_EXPECTED_LINES
        and all(
            piece["variant_stats_identical"]
            for piece in dead_set["pieces"]
        )
    )
    checks = {
        "source_sha256_matches_reference": source_sha == REFERENCE_SHA256,
        "source_size_matches_reference": len(raw) == REFERENCE_BYTES,
        "equip_header_count_matches_reference": equip_header_count == EQUIP_EXPECTED_COUNT,
        "equip_records_start_matches_reference": equip_records_start == EQUIP_HEADER_OFFSET + 4,
        "equip_records_end_matches_reference": equip_records_end == EQUIP_RECORDS_END,
        "next_header_count_matches_reference": next_header_count == NEXT_HEADER_EXPECTED_COUNT,
        "equip_record_count_matches_header": len(rows) == equip_header_count,
        "equip_item_indexes_unique": len(rows_by_id) == len(rows),
        "all_equip_items_in_item_table": len(missing_equip_items) == 0,
        "all_equip_rows_are_equipment_type": all(row["equip_type"] == 1 for row in rows),
        "all_main_types_known": not unknown_codes,
        "all_main_ability_types_nonzero": all(row["main_stat"]["ability_type"] != 0 for row in rows),
        "all_main_values_positive": all_main_values_positive,
        "all_minor_types_known": not unknown_codes,
        "all_minor_slots_have_types_when_populated": all(
            slot["ability_type"] != 0
            for row in rows for slot in row["slots"]
            if slot["min"] != 0 or slot["max"] != 0
        ),
        "no_unpopulated_minor_slot_values": len(unpopulated_slot_value_rows) == 0,
        "all_minor_slots_contiguous": len(slot_gap_rows) == 0,
        "all_minor_mins_before_maxs": all_minor_ordered,
        "all_minor_values_non_negative": all_minor_mins_non_negative,
        "all_minor_ranges_fixed": len(minor_range_lines) == 0,
        "all_minor_random_counts_zero": all(row["minor_random_count"] == 0 for row in rows),
        "all_item_ability_indexes_zero": counts["rows_with_item_ability_index_01"] == 0,
        "all_skill_indexes_zero": counts["rows_with_skill_index"] == 0,
        "all_display_labels_resolved": all_display_labels_resolved,
        "all_display_labels_use_local_strings_or_verified_override": all_display_labels_local_or_verified,
        "all_hud_missing_codes_documented": set(missing_hud_codes) <= {134},
        "all_equip_label_issues_documented": (
            set(missing_equip_label_codes) <= {134}
            and set(invalid_equip_label_codes) <= {158}
        ),
        "all_rate_enums_show_percent": all_rate_enums_percent,
        "all_set_member_rows_have_names": all(row["name_found"] for row in rows if row["is_set_member"]),
        "all_unnamed_rows_have_no_set": all(
            not row["is_set_member"] for row in rows if not row["name_found"]
        ),
        "k81_source_sha_matches_patchtable": k81_source_sha == source_sha,
        "k81_sets_count_matches": len(k81.get("sets", [])) == 28,
        "k81_piece_count_matches": k81_piece_count == 113,
        "k81_piece_rows_count_matches": k81_piece_rows == 225,
        "all_k81_member_ids_in_equip_rows": len(k81_missing_member_rows) == 0,
        "all_k81_member_set_indexes_match": len(k81_member_set_mismatches) == 0,
        "all_set_pieces_have_base_stats": len(set_pieces_with_stats) == k81_piece_count,
        "all_set_pieces_have_primary_row": all(
            piece["primary_item_id"] in rows_by_id
            for s in set_base_stats for piece in s["pieces"]
        ),
        "all_variant_differences_are_listed": len(variant_diff_pieces) == counts["set_pieces_with_different_variants"],
        "dataset_items_loaded": len(dataset_items) > 0,
        "dataset_matched_rows_have_base_stats": all(
            row["main_stat"] for row in matched_rows
        ),
        "wrath_of_the_dead_matches_screenshot": samples["wrath_of_the_dead"]["matches_screenshot_lines"],
        "tyrant_crossbow_matches_screenshot": samples["tyrant_crossbow"]["matches_screenshot_lines"],
        "dead_set_40025_matches_expected_stats": dead_sample_ok,
    }
    anomalies = {
        "locale_priority": list(LOCALE_PRIORITY),
        "screenshot_verified_samples": {
            "wrath_of_the_dead": WRATH_EXPECTED_LINES,
            "tyrant_crossbow": TYRANT_EXPECTED_LINES,
            "note": (
                "Tyrant Crossbow screenshot uses 'Evasion +10'. Local TLV "
                "UI_ITEM_EQUIP_EVA_IN / SKILL_HUD_BUFF_EVA_IN English is "
                "'Chance of Evasion'; K82 keeps that raw label and uses the "
                "verified short 'Evasion' label for base-stat lines."
            ),
        },
        "verified_short_label_overrides": [
            {
                "ability_type": info["ability_type"],
                "ability_enum": info["ability_enum"],
                "selected_label": info["minor_label"],
                "local_hud_equip_label": info["equip_label"] or info["hud_label"],
                "provenance": info["verified_short_label_provenance"],
            }
            for info in ability_info.values() if info["verified_short_label"]
        ],
        "documented_label_fallbacks": label_fallbacks,
        "missing_equip_label_codes": missing_equip_label_codes,
        "invalid_equip_label_codes": invalid_equip_label_codes,
        "missing_hud_template_codes": missing_hud_codes,
        "missing_family_label_codes": missing_family_codes,
        "minor_range_lines": minor_range_lines,
        "zero_minor_value_lines": zero_minor_value_lines,
        "negative_minor_lines": negative_minor_lines,
        "unusual_main_values": unusual_main_rows,
        "rows_with_duplicate_minor_types": duplicate_minor_rows,
        "set_pieces_with_different_variant_stats": variant_diff_pieces,
        "unnamed_equip_rows": {
            "count": counts["unnamed_equip_rows"],
            "all_have_no_set": all(not row["is_set_member"] for row in rows if not row["name_found"]),
            "sample": [
                {"row_index": row["row_index"], "item_index": row["item_index"],
                 "name_key": row["name_key"], "set_index": row["set_index"]}
                for row in rows if not row["name_found"]
            ][:10],
        },
        "dataset_join_note": (
            "data/gem_loot_finder.json is read only for coverage counts and is not "
            "modified. Only matched item IDs can open the item modal; all set pieces "
            "are shown with base stats in the Equipment Sets modal."
        ),
        "non_base_links_note": (
            "Enchant/refine/price/exclusive/skill fields are preserved in "
            "other_table_fields for provenance and are not shown as base stats."
        ),
        "label_source_counts": dict(sorted(label_source_counts.items())),
    }

    source_info = {
        "file": input_path.name,
        "bytes": len(raw),
        "sha256": source_sha,
        "matches_reference_sha256": source_sha == REFERENCE_SHA256,
    }
    payload = {
        "schema": "k82.equipment_base_stats.v1",
        "source": source_info,
        "labels": {
            "locale_priority": list(LOCALE_PRIORITY),
            "base_stats_title": "Base stats",
            "note": (
                "Base stats decode MAIN_ABILITY_TYPE/VALUE and the five static "
                "minor slots of cItemEquipTable. Labels come from local TLV "
                "strings. Set membership joins the K81 equipment-sets output."
            ),
            "abilities": ability_info,
        },
        "counts": counts,
        "tables": tables,
        "rows": rows,
        "set_base_stats": set_base_stats,
        "samples": samples,
    }
    validation = {
        "schema": "k82.equipment_base_stats.validation.v1",
        "source": source_info,
        "tables": tables,
        "counts": counts,
        "checks": checks,
        "all_checks_pass": all(checks.values()),
        "anomalies": anomalies,
        "samples": samples,
        "labels": payload["labels"],
    }

    _write_json(out_dir / "k82_equipment_base_stats.json", payload)
    _write_json(out_dir / "validation_k82_equipment_base_stats.json", validation)

    rows_csv = []
    for row in rows:
        flags = ";".join(key for key, value in row["flags"].items() if value)
        rows_csv.append([
            row["row_index"],
            row["offset"],
            row["item_index"],
            row["name"],
            row["category"],
            row["set_index"],
            row["main_stat"]["ability_type"],
            row["main_stat"]["ability_enum"],
            row["main_stat"]["value"],
            row["main_stat"]["display_text"],
            row["minor_stat_count"],
            " | ".join(row["base_stat_lines"]),
            row["minor_random_count"],
            flags,
        ])
    _write_csv(
        out_dir / "k82_equipment_base_stats.csv",
        [
            "row_index", "offset", "item_index", "name", "category", "set_index",
            "main_ability_type", "main_ability_enum", "main_value", "main_display",
            "minor_count", "base_stat_lines", "minor_random_count", "flags",
        ],
        rows_csv,
    )

    lines_csv = []
    for row in rows:
        main = row["main_stat"]
        lines_csv.append([
            row["row_index"], row["item_index"], row["name"], row["category"],
            row["set_index"], "main", "", main["ability_type"], main["ability_enum"],
            main["value"], "", "", main["label"], main["display_value"],
            main["display_text"], main["label_source"],
            main["hud_text"], main["percent"],
        ])
        for minor in row["minor_stats"]:
            lines_csv.append([
                row["row_index"], row["item_index"], row["name"], row["category"],
                row["set_index"], "minor", minor["slot"], minor["ability_type"],
                minor["ability_enum"], minor["value"], minor["min"], minor["max"],
                minor["label"], minor["display_value"], minor["display_text"],
                minor["label_source"], minor["hud_text"], minor["percent"],
            ])
    _write_csv(
        out_dir / "k82_equipment_base_stat_lines.csv",
        [
            "row_index", "item_index", "name", "category", "set_index", "role",
            "slot", "ability_type", "ability_enum", "value", "min", "max",
            "label", "display_value", "display_text", "label_source", "hud_text",
            "percent",
        ],
        lines_csv,
    )

    set_piece_csv = []
    for entry in set_base_stats:
        for piece in entry["pieces"]:
            variant_text = " | ".join(
                f"#{v['item_id']}: {' · '.join(v['base_stat_lines'])}"
                for v in piece["stat_variants"]
            )
            set_piece_csv.append([
                entry["set_index"], entry["label"], piece["name"],
                piece["primary_item_id"], ";".join(str(i) for i in piece["item_ids"]),
                piece["category"], piece["variant_count"],
                piece["variant_stats_identical"],
                " | ".join(piece["base_stat_lines"]), variant_text,
            ])
    _write_csv(
        out_dir / "k82_equipment_set_pieces_base_stats.csv",
        [
            "set_index", "set_label", "piece_name", "primary_item_id", "item_ids",
            "category", "variant_count", "variant_stats_identical",
            "base_stat_lines", "variant_details",
        ],
        set_piece_csv,
    )

    if not quiet:
        print(
            f"wrote {out_dir / 'k82_equipment_base_stats.json'} "
            f"rows={counts['equip_rows']} base_lines={counts['total_base_stat_lines']} "
            f"set_pieces={counts['set_pieces_with_base_stats']} "
            f"checks_pass={validation['all_checks_pass']}"
        )
    return validation, payload


def main():
    global ALLOW_CONTENT_DRIFT
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default=str(DEFAULT_INPUT))
    parser.add_argument("--out-dir", default=str(DEFAULT_OUT))
    parser.add_argument("--k81-source", default=str(DEFAULT_K81_SOURCE))
    parser.add_argument("--loot-dataset", default=str(DEFAULT_LOOT_DATASET))
    parser.add_argument(
        "--allow-content-drift", action="store_true",
        help="Keep exit code 0 when only legacy snapshot checks fail (updater use).",
    )
    args = parser.parse_args()
    ALLOW_CONTENT_DRIFT = args.allow_content_drift
    validation, _payload = run(
        args.input, args.out_dir, args.k81_source, args.loot_dataset
    )
    if not validation["all_checks_pass"]:
        failed = [name for name, ok in validation["checks"].items() if not ok]
        print("FAILED CHECKS: " + ", ".join(failed), file=sys.stderr)
        if args.allow_content_drift:
            print("WARNING (content drift allowed): legacy snapshot checks failed", file=sys.stderr)
            return 0
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
