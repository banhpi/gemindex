#!/usr/bin/env python3
"""K81 equipment sets pipeline.

Decodes the local PatchTable equipment-set tables:

  * cItemEquipTable      (SET_INDEX per equipment item)
  * cItemSetEffectTable  (SET_INDEX + SET_KEY piece thresholds -> up to 3 ability pairs)
  * cItemBasicTable      (item names and categories; read through the K78 locator)

It joins set members to cItemBasicTable names, formats set-effect text only from
local TLV strings (UI_FAMILY_ABILITY_* / SKILL_HUD_BUFF_* / UI_POPUP_ITEM_SET_*),
and writes deterministic JSON/CSV/validation outputs.

Run from the project root:
    PYTHONDONTWRITEBYTECODE=1 python data/research/k81_equipment_sets_pipeline/build_k81_equipment_sets.py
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

REFERENCE_SHA256 = "d37ebf8a3c9af1bc25e901eea70602a86b3f521faea891382b236ebed37a3959"
REFERENCE_BYTES = 53_619_518

EQUIP_HEADER_OFFSET = 45_922_656
EQUIP_RECORD_STRIDE = 208
EQUIP_EXPECTED_COUNT = 1350
EQUIP_SET_INDEX_OFFSET = 164

SET_EFFECT_HEADER_OFFSET = 46_203_460
SET_EFFECT_RECORD_STRIDE = 46
SET_EFFECT_EXPECTED_COUNT = 98
SET_EFFECT_RECORDS_END = 46_207_972
SET_EFFECT_NEXT_HEADER_EXPECTED_COUNT = 420

LOCALE_PRIORITY = (6, 1, 2, 0)
TLV_KEY_PATTERN = re.compile(
    rb"([\x0a-\x50])((?:ITEM_NAME_|UI_FAMILY_ABILITY_|SKILL_HUD_BUFF_|"
    rb"SKILL_HUD_DEBUFF_|FAMILY_ABILITY_NAME_|UI_POPUP_ITEM_SET_)[A-Z0-9_]{1,90}"
    rb"|UI_ITEM_SET_COUNT(?![A-Z0-9_]))"
)
SET_EFFECT_DESC_KEY = "UI_POPUP_ITEM_SET_EFFECT_DESC"
PLACEHOLDER_RE = re.compile(r"([+-])?\s*\{0\}(%?)")

DEAD_SET_INDEX = 40_025
DEAD_SET_NAMES = [
    "Wrath of the Dead",
    "Binge of the Dead",
    "Memory of the Dead",
    "Remains of the Dead",
    "Soul of the Dead",
    "Curse of the Dead",
    "Touch of the Dead",
    "Steps of the Dead",
]
DEAD_SET_TIERS = (2, 4, 6)

GENERIC_NAME_WORDS = {
    "of", "the", "and", "a", "an", "for", "to", "in", "on", "de", "set",
    "weapon", "armor", "armour", "belt", "glove", "gloves", "boots", "shoe",
    "shoes", "earring", "earrings", "necklace", "ring", "bracelet", "sword",
    "spear", "robe", "plate", "coat", "staff", "spellbook", "book", "shield",
    "helmet", "helm",
}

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
    """Extract local TLV strings for item names and set-related UI keys.

    Duplicate keys occur in the TLV block (some records have blank locale
    slots), so non-empty locale values are merged across records.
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
            return values[index].replace("\xa0", " ").replace("\u200b", "").strip()
    return ""


def _format_ability_labels(entries: dict, ability_types: list[int], enum_map: dict) -> dict:
    labels = {}
    for type_code in sorted(set(ability_types)):
        enum_name = enum_map.get(str(type_code)) or f"ABILITY_{type_code}"
        family_key = f"UI_FAMILY_ABILITY_{enum_name}"
        hud_key = f"SKILL_HUD_BUFF_{enum_name}"
        family_raw = entries.get(family_key) or []
        hud_raw = entries.get(hud_key) or []
        debuff_key = f"SKILL_HUD_DEBUFF_{enum_name}"
        debuff_raw = entries.get(debuff_key) or []
        family_label = localized_raw(entries, family_key)
        hud_template = localized_raw(entries, hud_key)
        hud_source = hud_key
        if not hud_template:
            hud_template = localized_raw(entries, debuff_key)
            hud_source = debuff_key if hud_template else ""
        hud_label = ""
        if hud_template:
            before_label, _sep, _after = hud_template.partition("{0}")
            hud_label = re.split(r"[:+-]", before_label, maxsplit=1)[0].strip()
        display_label = hud_label or family_label or enum_name
        if hud_template:
            before, _sep, after = hud_template.partition("{0}")
            sign = ""
            if before.rstrip().endswith("+"):
                sign = "+"
            elif before.rstrip().endswith("-"):
                sign = "-"
            percent = "%" in after
            match = PLACEHOLDER_RE.search(hud_template)
            if match:
                sign = match.group(1) or sign
                percent = bool(match.group(2))
        else:
            sign = "+"
            percent = False
        labels[str(type_code)] = {
            "ability_type": type_code,
            "ability_enum": enum_name,
            "family_label_key": family_key,
            "family_label_found": bool(family_raw),
            "ui_family_label_raw": family_label,
            "family_label_raw": display_label,
            "display_label_source": "hud_template_prefix" if hud_label else "ui_family_label",
            "hud_template_key": hud_key if hud_key in entries else hud_source,
            "hud_template_found": bool(hud_raw) or bool(debuff_raw),
            "hud_template": hud_template,
            "sign": sign,
            "percent": percent,
        }
    return labels


def encode_ability_value(label_info: dict, value: int, effect_desc_template: str) -> dict:
    """Return display fields for one ability value using local templates only."""
    enum_name = label_info["ability_enum"]
    label = label_info.get("family_label_raw") or enum_name
    template = label_info.get("hud_template") or ""
    sign = label_info.get("sign") or ""
    percent = label_info.get("percent", False)
    magnitude = abs(int(value))
    if value < 0:
        if sign == "+":
            sign = "-"
        elif sign == "-":
            sign = "+"
        elif not sign:
            sign = "-"
    elif not sign and value > 0:
        sign = "+"
    display_value = f"{sign}{magnitude}{'%' if percent else ''}"
    if "{0}" in effect_desc_template and "{1}" in effect_desc_template:
        display_text = effect_desc_template.replace("{0}", label).replace("{1}", display_value)
    else:
        display_text = f"{label} {display_value}"
    if template and "{0}" in template:
        hud_text = template.replace("{0}", str(magnitude))
    else:
        hud_text = display_text
    return {
        "ability_type": label_info["ability_type"],
        "ability_enum": enum_name,
        "family_label_key": label_info["family_label_key"],
        "family_label": label,
        "family_label_found": label_info["family_label_found"],
        "hud_template_key": label_info["hud_template_key"],
        "hud_template_found": label_info["hud_template_found"],
        "hud_template": template,
        "value": int(value),
        "display_value": display_value,
        "display_text": display_text,
        "display_text_template_key": SET_EFFECT_DESC_KEY,
        "display_text_template": effect_desc_template,
        "hud_text": hud_text,
    }


def _name_tokens(name: str) -> list[tuple[str, str]]:
    raw_tokens = re.findall(r"[A-Za-z0-9]+(?:['’][A-Za-z]+)?(?:-[A-Za-z0-9]+)*", name)
    tokens = []
    for token in raw_tokens:
        display = re.sub(r"['’][sS]$", "", token).strip("-'’")
        lowered = display.lower()
        if not lowered or lowered in GENERIC_NAME_WORDS:
            continue
        tokens.append((lowered, display))
    return tokens


def derive_set_label(pieces: list[dict]) -> dict:
    """Derive a display label from shared member-name words.

    The local tables have no set-name field. The derived label is explicitly
    marked as derived; member names remain the authoritative identity.
    """
    if len(pieces) == 1:
        name = pieces[0]["name"]
        return {
            "label": name,
            "label_source": "single_member_item_name",
            "label_basis": name,
            "label_coverage": 1,
        }
    piece_token_lists = [_name_tokens(piece["name"]) for piece in pieces]
    encodings = []
    for tokens in piece_token_lists:
        kept = [token[0] for token in tokens]
        items = set()
        for size in (2, 1):
            for start in range(0, max(0, len(kept) - size + 1)):
                gram = tuple(kept[start:start + size])
                if any(part in GENERIC_NAME_WORDS for part in gram):
                    continue
                items.add(gram)
        encodings.append(items)
    display_by_gram: dict[tuple[str, ...], str] = {}
    for tokens in piece_token_lists:
        for size in (2, 1):
            for start in range(0, max(0, len(tokens) - size + 1)):
                gram_tokens = tokens[start:start + size]
                gram = tuple(part[0] for part in gram_tokens)
                if any(part in GENERIC_NAME_WORDS for part in gram):
                    continue
                if gram not in display_by_gram:
                    display_by_gram[gram] = " ".join(part[1] for part in gram_tokens)
    counts = Counter()
    for items in encodings:
        for gram in items:
            counts[gram] += 1
    if counts:
        best_gram, best_count = max(
            counts.items(),
            key=lambda item: (item[1], len(item[0]), len(display_by_gram[item[0]]), -len(item[0][0])),
        )
    else:
        best_gram, best_count = (), 0
    if best_count >= 2 and best_gram:
        display = display_by_gram[best_gram]
        label = display if display.lower().endswith(" set") else f"{display} Set"
        return {
            "label": label,
            "label_source": "derived_common_words_from_member_names",
            "label_basis": display,
            "label_coverage": best_count,
        }
    fallback = f"{pieces[0]['name']} Set"
    return {
        "label": fallback,
        "label_source": "fallback_first_member_item_name",
        "label_basis": pieces[0]["name"],
        "label_coverage": 1,
    }


def parse_equip_preview(raw: bytes) -> dict:
    try:
        block = k78.discover_equip_table(raw, preferred_offset=EQUIP_HEADER_OFFSET)
    except ValueError as exc:
        raise ValueError(f"cItemEquipTable not found: {exc}") from exc
    header_offset = block["header_offset"]
    count = block["count"]
    records_start = block["records_start"]
    records_end = block["records_end"]
    rows = []
    for index in range(count):
        offset = records_start + index * EQUIP_RECORD_STRIDE
        item_index = struct.unpack_from("<q", raw, offset)[0]
        set_index = struct.unpack_from("<q", raw, offset + EQUIP_SET_INDEX_OFFSET)[0]
        if not (1 <= item_index <= 10**12):
            raise ValueError(f"invalid equip ITEM_INDEX at row {index}: {item_index}")
        if set_index < 0 or set_index > 10**12:
            raise ValueError(f"invalid equip SET_INDEX at row {index}: {set_index}")
        rows.append({
            "row_index": index,
            "offset": offset,
            "item_index": item_index,
            "set_index": set_index,
        })
    return {
        "header_offset": header_offset,
        "header_count": count,
        "records_start": records_start,
        "records_end": records_end,
        "records": rows,
    }


def parse_set_effect_rows(raw: bytes, start: int, count: int, enum_map: dict) -> dict:
    if start + count * SET_EFFECT_RECORD_STRIDE > len(raw):
        raise ValueError("cItemSetEffectTable records extend past end of file")
    rows = []
    unknown_types = set()
    inactive_nonzero_values = []
    for index in range(count):
        offset = start + index * SET_EFFECT_RECORD_STRIDE
        set_index, set_key = struct.unpack_from("<qq", raw, offset)
        effects = []
        for slot in range(1, 4):
            base = offset + 16 + (slot - 1) * 10
            ability_type = struct.unpack_from("<h", raw, base)[0]
            ability_value = struct.unpack_from("<q", raw, base + 2)[0]
            if ability_type == 0:
                if ability_value != 0:
                    inactive_nonzero_values.append(
                        {"row_index": index, "slot": slot, "value": ability_value}
                    )
                continue
            enum_name = enum_map.get(str(ability_type))
            if enum_name is None:
                unknown_types.add(ability_type)
            effects.append({
                "slot": slot,
                "ability_type": ability_type,
                "ability_enum": enum_name or f"ABILITY_{ability_type}",
                "value": ability_value,
            })
        if set_index <= 0 or set_key <= 0:
            raise ValueError(
                f"invalid cItemSetEffectTable key at row {index}: {set_index}/{set_key}"
            )
        rows.append({
            "row_index": index,
            "offset": offset,
            "set_index": set_index,
            "set_key": set_key,
            "effects": effects,
        })
    return {
        "records_start": start,
        "records_end": start + count * SET_EFFECT_RECORD_STRIDE,
        "rows": rows,
        "unknown_types": sorted(unknown_types),
        "inactive_nonzero_values": inactive_nonzero_values,
    }


def build_bonus_entry(
    row: dict,
    labels: dict,
    set_number_template: str,
    effect_desc_template: str,
) -> dict:
    effects = []
    for effect in row["effects"]:
        label_info = labels[str(effect["ability_type"])]
        encoded = encode_ability_value(label_info, effect["value"], effect_desc_template)
        encoded["slot"] = effect["slot"]
        effects.append(encoded)
    prefix = set_number_template.replace("{0}", str(row["set_key"]))
    display_parts = [effect["display_text"] for effect in effects]
    display_join = " · ".join(display_parts) if display_parts else "(no ability)"
    return {
        "row_index": row["row_index"],
        "offset": row["offset"],
        "set_key": row["set_key"],
        "prefix": prefix,
        "label": f"{prefix} {display_join}",
        "effects": effects,
    }


def build_piece_entries(equip_rows: list[dict]) -> list[dict]:
    grouped: dict[str, list[dict]] = defaultdict(list)
    for row in equip_rows:
        grouped[row["name"]].append(row)
    pieces = []
    for name, rows in grouped.items():
        rows_sorted = sorted(rows, key=lambda r: r["item_index"])
        primary = rows_sorted[0]
        grade_value = max(row["grade_value"] for row in rows_sorted)
        rarity = k78.GRADE_LABEL.get(grade_value, f"GRADE_{grade_value}")
        pieces.append({
            "name": name,
            "name_key": primary["name_key"],
            "primary_item_id": primary["item_index"],
            "item_ids": [row["item_index"] for row in rows_sorted],
            "category": primary["category"],
            "rarity": rarity,
            "grade_value": grade_value,
            "row_count": len(rows_sorted),
            "equip_row_indexes": [row["row_index"] for row in rows_sorted],
            "equip_offsets": [row["offset"] for row in rows_sorted],
        })
    pieces.sort(key=lambda piece: piece["primary_item_id"])
    return pieces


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


def run(input_path: Path | str = DEFAULT_INPUT, out_dir: Path | str = DEFAULT_OUT,
        quiet: bool = False):
    input_path = Path(input_path)
    out_dir = Path(out_dir)
    raw = input_path.read_bytes()
    out_dir.mkdir(parents=True, exist_ok=True)

    source_sha = sha256_bytes(raw)
    ability_data = json.loads(
        (ROOT / "data" / "ability_type_map.json").read_text(encoding="utf-8")
    )
    enum_map = ability_data["enum"]

    entries = parse_tlv_localized(raw)
    strings_ui = {
        "set_title_key": "UI_POPUP_ITEM_SET_TITLE",
        "set_title": localized_raw(entries, "UI_POPUP_ITEM_SET_TITLE"),
        "set_effect_title_key": "UI_POPUP_ITEM_SET_EFFECT_TITLE",
        "set_effect_title": localized_raw(entries, "UI_POPUP_ITEM_SET_EFFECT_TITLE"),
        "set_number_key": "UI_POPUP_ITEM_SET_NUMBER",
        "set_number_template": localized_raw(entries, "UI_POPUP_ITEM_SET_NUMBER"),
        "set_effect_desc_key": SET_EFFECT_DESC_KEY,
        "set_effect_desc_template": localized_raw(entries, SET_EFFECT_DESC_KEY),
        "set_count_key": "UI_ITEM_SET_COUNT",
        "set_count_template": localized_raw(entries, "UI_ITEM_SET_COUNT"),
    }
    if not strings_ui["set_number_template"]:
        strings_ui["set_number_template"] = "{0} Set -"
    if not strings_ui["set_title"]:
        strings_ui["set_title"] = "Set information"
    if not strings_ui["set_effect_title"]:
        strings_ui["set_effect_title"] = "Set effect"

    equip_block = parse_equip_preview(raw)
    equip_ids = [row["item_index"] for row in equip_block["records"]]
    item_records, item_stats = k78.discover_item_table(raw, equip_ids)
    item_by_base = {record["base"]: record for record in item_records}
    missing_equip_items = sorted(set(equip_ids) - set(item_by_base))
    if missing_equip_items:
        raise ValueError(
            f"equip item IDs missing from cItemBasicTable: {missing_equip_items[:5]}"
        )

    equip_rows = []
    missing_equip_names = []
    missing_set_member_names = []
    non_equipment_rows = []
    for base_row in equip_block["records"]:
        item = item_by_base[base_row["item_index"]]
        name_key = item["name_key"]
        name = localized_raw(entries, name_key)
        if not name:
            entry = {"item_index": base_row["item_index"], "name_key": name_key,
                     "set_index": base_row["set_index"]}
            missing_equip_names.append(entry)
            if base_row["set_index"] != 0:
                missing_set_member_names.append(entry)
            name = f"Item {base_row['item_index']}"
        category = k78.ITEM_CATEGORY_LABELS.get(item["type2"], f"CAT_{item['type2']}")
        grade_value = int(item["grade"])
        rarity = k78.GRADE_LABEL.get(grade_value, f"GRADE_{grade_value}")
        if item["type1"] != 1:
            non_equipment_rows.append(base_row["row_index"])
        equip_rows.append({
            "row_index": base_row["row_index"],
            "offset": base_row["offset"],
            "item_index": base_row["item_index"],
            "set_index": base_row["set_index"],
            "name_key": name_key,
            "name": name,
            "category": category,
            "rarity": rarity,
            "grade_value": grade_value,
            "type": "Equipment",
            "equip_type": item["type1"],
        })

    equip_end = equip_block["records_end"]
    if equip_end + 4 > len(raw):
        raise ValueError("cItemSetEffectTable header is missing after cItemEquipTable")
    set_header_count = struct.unpack_from("<I", raw, equip_end)[0]
    if not (1 <= set_header_count <= 100_000):
        raise ValueError(f"invalid cItemSetEffectTable header count at {equip_end}: {set_header_count}")
    set_block = parse_set_effect_rows(raw, equip_end + 4, set_header_count, enum_map)
    set_rows_raw = set_block["rows"]
    next_header_count = None
    if set_block["records_end"] + 4 <= len(raw):
        next_header_count = struct.unpack_from("<I", raw, set_block["records_end"])[0]

    all_ability_types = sorted({
        effect["ability_type"]
        for row in set_rows_raw
        for effect in row["effects"]
    })
    labels = _format_ability_labels(entries, all_ability_types, enum_map)

    equip_rows_with_set = [row for row in equip_rows if row["set_index"] != 0]
    equip_rows_without_set = [row for row in equip_rows if row["set_index"] == 0]
    equip_by_set: dict[int, list[dict]] = defaultdict(list)
    for row in equip_rows_with_set:
        equip_by_set[row["set_index"]].append(row)
    effect_by_set: dict[int, list[dict]] = defaultdict(list)
    for row in set_rows_raw:
        effect_by_set[row["set_index"]].append(row)

    active_set_ids = sorted(equip_by_set)
    unattached_set_ids = sorted(set(effect_by_set) - set(equip_by_set))

    sets = []
    for set_index in active_set_ids:
        member_rows = sorted(equip_by_set[set_index], key=lambda row: row["item_index"])
        pieces = build_piece_entries(member_rows)
        label_info = derive_set_label(pieces)
        piece_count = len(pieces)
        member_grade_values = sorted({row["grade_value"] for row in member_rows})
        grade_value = max(member_grade_values) if member_grade_values else 0
        rarity = k78.GRADE_LABEL.get(grade_value, f"GRADE_{grade_value}") if grade_value else "Unknown"
        effect_rows = sorted(effect_by_set.get(set_index, []), key=lambda row: row["set_key"])
        bonuses = []
        for effect_row in effect_rows:
            bonus = build_bonus_entry(
                effect_row, labels, strings_ui["set_number_template"],
                strings_ui["set_effect_desc_template"],
            )
            bonus["reachable_by_unique_pieces"] = bonus["set_key"] <= piece_count
            bonuses.append(bonus)
        bonus_keys = [bonus["set_key"] for bonus in bonuses]
        sets.append({
            "set_index": set_index,
            "label": label_info["label"],
            "label_source": label_info["label_source"],
            "label_basis": label_info["label_basis"],
            "label_coverage": label_info["label_coverage"],
            "official_name": None,
            "rarity": rarity,
            "grade_value": grade_value,
            "member_grade_values": member_grade_values,
            "piece_count": piece_count,
            "equip_row_count": len(member_rows),
            "bonus_keys": bonus_keys,
            "tiers_above_piece_count": [
                key for key in bonus_keys if key > piece_count
            ],
            "bonuses": bonuses,
            "pieces": pieces,
            "member_rows": [row["item_index"] for row in member_rows],
            "equip_row_indexes": [row["row_index"] for row in member_rows],
            "equip_offsets": [row["offset"] for row in member_rows],
        })

    unattached = []
    for set_index in unattached_set_ids:
        effect_rows = sorted(effect_by_set[set_index], key=lambda row: row["set_key"])
        bonuses = [
            build_bonus_entry(
                effect_row, labels, strings_ui["set_number_template"],
                strings_ui["set_effect_desc_template"],
            )
            for effect_row in effect_rows
        ]
        unattached.append({
            "set_index": set_index,
            "bonus_keys": [bonus["set_key"] for bonus in bonuses],
            "row_count": len(effect_rows),
            "bonuses": bonuses,
            "note": "cItemEquipTable has no member row with this SET_INDEX",
        })

    all_effect_values = [
        effect["value"] for row in set_rows_raw for effect in row["effects"]
    ]
    all_set_index_keys = [(row["set_index"], row["set_key"]) for row in set_rows_raw]
    piece_count_hist = Counter(set_entry["piece_count"] for set_entry in sets)
    bonus_key_hist = Counter(row["set_key"] for row in set_rows_raw)
    active_bonus_key_hist = Counter(
        row["set_key"] for row in set_rows_raw if row["set_index"] in equip_by_set
    )
    dead = next((s for s in sets if s["set_index"] == DEAD_SET_INDEX), None)
    dead_names = sorted(piece["name"] for piece in (dead or {}).get("pieces", []))
    dead_tiers = [bonus["set_key"] for bonus in (dead or {}).get("bonuses", [])]
    dead_bonus_map = {
        bonus["set_key"]: bonus["effects"][0] if len(bonus["effects"]) == 1 else None
        for bonus in (dead or {}).get("bonuses", [])
    }
    dead_matches = bool(
        dead
        and dead_names == sorted(DEAD_SET_NAMES)
        and dead_tiers == list(DEAD_SET_TIERS)
        and dead["piece_count"] == 8
        and dead_bonus_map.get(2) is not None
        and dead_bonus_map[2]["ability_type"] == 70
        and dead_bonus_map[2]["value"] == 4
        and dead_bonus_map[4] is not None
        and dead_bonus_map[4]["ability_type"] == 118
        and dead_bonus_map[4]["value"] == 4
        and dead_bonus_map[6] is not None
        and dead_bonus_map[6]["ability_type"] == 21
        and dead_bonus_map[6]["value"] == 7
    )

    missing_label_types = [
        code for code, info in labels.items() if not info["family_label_found"]
    ]
    missing_hud_types = [
        code for code, info in labels.items() if not info["hud_template_found"]
    ]
    checks = {
        "source_sha256_matches_reference": source_sha == REFERENCE_SHA256,
        "source_size_matches_reference": len(raw) == REFERENCE_BYTES,
        "equip_header_count_matches_reference": equip_block["header_count"] == EQUIP_EXPECTED_COUNT,
        "equip_record_count_matches_header": len(equip_block["records"]) == equip_block["header_count"],
        "equip_item_indexes_unique": len(set(equip_ids)) == len(equip_ids),
        "all_equip_items_in_item_table": len(missing_equip_items) == 0,
        "all_equip_rows_are_equipment_type": len(non_equipment_rows) == 0,
        "all_set_member_rows_have_names": len(missing_set_member_names) == 0,
        "set_effect_header_follows_equip_table": equip_end == SET_EFFECT_HEADER_OFFSET,
        "set_effect_header_count_matches_reference": set_header_count == SET_EFFECT_EXPECTED_COUNT,
        "set_effect_record_count_matches_header": len(set_rows_raw) == set_header_count,
        "set_effect_records_end_matches_reference": set_block["records_end"] == SET_EFFECT_RECORDS_END,
        "next_header_count_matches_reference": next_header_count == SET_EFFECT_NEXT_HEADER_EXPECTED_COUNT,
        "set_effect_keys_unique": len(set(all_set_index_keys)) == len(all_set_index_keys),
        "all_set_ability_types_known": len(set_block["unknown_types"]) == 0,
        "all_set_values_non_negative": all(value >= 0 for value in all_effect_values),
        "no_inactive_slot_values": len(set_block["inactive_nonzero_values"]) == 0,
        "set_title_localized": strings_ui["set_title"] == "Set information",
        "set_effect_title_localized": strings_ui["set_effect_title"] == "Set effect",
        "set_number_template_localized": strings_ui["set_number_template"] == "{0} Set -",
        "set_effect_desc_template_localized": strings_ui["set_effect_desc_template"] == "{0} {1}",
        "set_count_template_localized": strings_ui["set_count_template"] == "{0}/{1} set",
        "all_active_sets_have_effect_rows": all(
            effect_by_set.get(set_index) for set_index in active_set_ids
        ),
        "all_set_members_have_grade": all(
            row["grade_value"] >= 1 for row in equip_rows_with_set
        ),
        "all_set_pieces_have_rarity": all(
            piece["rarity"] and piece["grade_value"] >= 1
            for entry in sets for piece in entry["pieces"]
        ),
        "dead_set_40025_matches_sample": dead_matches,
        "all_set_labels_derived": all(
            bool(entry["label"]) and entry["label_source"] in (
                "single_member_item_name",
                "derived_common_words_from_member_names",
                "fallback_first_member_item_name",
            )
            for entry in sets
        ),
    }
    anomalies = {
        "localization_note": (
            "Set effect labels use local TLV strings. The screenshot sample uses "
            "shorter wording for ATK_IN ('Attack +7'); this PatchTable says "
            "'Attack Power +7' (UI_FAMILY_ABILITY_ATK_IN / SKILL_HUD_BUFF_ATK_IN)."
        ),
        "piece_count_histogram": {str(k): v for k, v in sorted(piece_count_hist.items())},
        "set_rarity_histogram": dict(sorted(Counter(
            entry["rarity"] for entry in sets
        ).items())),
        "sets_with_mixed_member_grades": [
            {"set_index": entry["set_index"], "label": entry["label"],
             "member_grade_values": entry["member_grade_values"]}
            for entry in sets if len(entry["member_grade_values"]) > 1
        ],
        "bonus_key_histogram_all_set_effect_rows": {
            str(k): v for k, v in sorted(bonus_key_hist.items())
        },
        "bonus_key_histogram_active_rows": {
            str(k): v for k, v in sorted(active_bonus_key_hist.items())
        },
        "sets_with_bonus_keys_outside_2_4_6": [
            {"set_index": entry["set_index"], "label": entry["label"],
             "bonus_keys": entry["bonus_keys"]}
            for entry in sets
            if any(key not in (2, 4, 6) for key in entry["bonus_keys"])
        ],
        "tiers_above_unique_piece_count": [
            {"set_index": entry["set_index"], "label": entry["label"],
             "piece_count": entry["piece_count"],
             "tiers_above_piece_count": entry["tiers_above_piece_count"]}
            for entry in sets if entry["tiers_above_piece_count"]
        ],
        "single_piece_sets": [
            {"set_index": entry["set_index"], "label": entry["label"],
             "equip_row_count": entry["equip_row_count"],
             "bonus_keys": entry["bonus_keys"]}
            for entry in sets if entry["piece_count"] == 1
        ],
        "unattached_set_effect_ids": [
            {"set_index": entry["set_index"], "bonus_keys": entry["bonus_keys"],
             "row_count": entry["row_count"]}
            for entry in unattached
        ],
        "labels_missing_family_key": missing_label_types,
        "labels_missing_hud_template_key": missing_hud_types,
        "equip_rows_without_set": len(equip_rows_without_set),
        "equip_rows_missing_names": {
            "count": len(missing_equip_names),
            "all_have_no_set": all(entry["set_index"] == 0 for entry in missing_equip_names),
            "sample": missing_equip_names[:10],
        },
        "set_member_categories": dict(sorted(Counter(
            row["category"] for row in equip_rows_with_set
        ).items())),
    }
    counts = {
        "equip_rows": len(equip_rows),
        "equip_rows_with_set": len(equip_rows_with_set),
        "equip_rows_without_set": len(equip_rows_without_set),
        "active_sets": len(sets),
        "pieces_total_unique_names": sum(entry["piece_count"] for entry in sets),
        "piece_count_histogram": {str(k): v for k, v in sorted(piece_count_hist.items())},
        "set_rarity_histogram": dict(sorted(Counter(
            entry["rarity"] for entry in sets
        ).items())),
        "set_effect_rows": len(set_rows_raw),
        "active_set_effect_rows": sum(
            len(effect_by_set.get(set_index, [])) for set_index in active_set_ids
        ),
        "unattached_set_effect_ids": len(unattached),
        "unattached_set_effect_rows": sum(entry["row_count"] for entry in unattached),
        "ability_types_used_all": len(all_ability_types),
        "ability_types_used_list": all_ability_types,
        "ability_effect_slots": len(all_effect_values),
        "max_abilities_in_one_tier": max(
            (len(row["effects"]) for row in set_rows_raw), default=0
        ),
    }
    tables = {
        "cItemEquipTable": {
            "header_offset": equip_block["header_offset"],
            "header_count": equip_block["header_count"],
            "header_count_matches": equip_block["header_count"] == EQUIP_EXPECTED_COUNT,
            "records_start": equip_block["records_start"],
            "records_end": equip_block["records_end"],
            "record_stride": EQUIP_RECORD_STRIDE,
            "rows": len(equip_rows),
        },
        "cItemSetEffectTable": {
            "header_offset": equip_end,
            "header_count": set_header_count,
            "header_count_matches": set_header_count == SET_EFFECT_EXPECTED_COUNT,
            "records_start": set_block["records_start"],
            "records_end": set_block["records_end"],
            "record_stride": SET_EFFECT_RECORD_STRIDE,
            "rows": len(set_rows_raw),
            "row_layout": "SET_INDEX q, SET_KEY q, 3 x (ABILITY_TYPE h, ABILITY_VALUE q)",
            "next_header_offset": set_block["records_end"],
            "next_header_count": next_header_count,
        },
        "cItemBasicTable": {
            "located_with_k78_helper": True,
            "records_count": item_stats["items_count"],
            "records_start": item_stats["item_table_start"],
            "records_end": item_stats["item_table_end"],
            "leading_bases": item_stats["leading_bases"],
        },
    }
    sample_dead_set = None
    if dead:
        sample_dead_set = {
            "set_index": dead["set_index"],
            "label": dead["label"],
            "label_source": dead["label_source"],
            "rarity": dead["rarity"],
            "grade_value": dead["grade_value"],
            "piece_count": dead["piece_count"],
            "equip_row_count": dead["equip_row_count"],
            "piece_names": [piece["name"] for piece in dead["pieces"]],
            "bonus_keys": dead["bonus_keys"],
            "bonus_labels": [bonus["label"] for bonus in dead["bonuses"]],
            "bonus_raw": [
                {
                    "set_key": bonus["set_key"],
                    "effects": [
                        {
                            "ability_type": effect["ability_type"],
                            "ability_enum": effect["ability_enum"],
                            "value": effect["value"],
                        }
                        for effect in bonus["effects"]
                    ],
                }
                for bonus in dead["bonuses"]
            ],
        }

    payload = {
        "schema": "k81.equipment_sets.v1",
        "source": {
            "file": input_path.name,
            "bytes": len(raw),
            "sha256": source_sha,
            "matches_reference_sha256": source_sha == REFERENCE_SHA256,
        },
        "labels": {
            "locale_priority": list(LOCALE_PRIORITY),
            "ui_strings": strings_ui,
            "derived_name_note": (
                "Local tables have no official set-name field. Labels are derived "
                "from shared member item-name words and are marked by label_source."
            ),
            "abilities": labels,
        },
        "counts": counts,
        "tables": tables,
        "sets": sets,
        "unattached_set_effects": unattached,
    }
    validation = {
        "schema": "k81.equipment_sets.validation.v1",
        "source": payload["source"],
        "tables": tables,
        "counts": counts,
        "checks": checks,
        "all_checks_pass": all(checks.values()),
        "anomalies": anomalies,
        "sample_dead_set_40025": sample_dead_set,
        "labels": payload["labels"],
    }

    _write_json(out_dir / "k81_equipment_sets.json", payload)
    _write_json(out_dir / "validation_k81_equipment_sets.json", validation)

    sets_csv_rows = []
    for entry in sets:
        sets_csv_rows.append([
            entry["set_index"],
            entry["label"],
            entry["label_source"],
            entry["label_basis"],
            entry["label_coverage"],
            entry["piece_count"],
            entry["equip_row_count"],
            ";".join(str(key) for key in entry["bonus_keys"]),
            " | ".join(bonus["label"] for bonus in entry["bonuses"]),
            ";".join(str(key) for key in entry["tiers_above_piece_count"]),
            " | ".join(piece["name"] for piece in entry["pieces"]),
            entry["rarity"],
            entry["grade_value"],
        ])
    _write_csv(
        out_dir / "k81_equipment_sets.csv",
        [
            "set_index", "label", "label_source", "label_basis", "label_coverage",
            "piece_count", "equip_row_count", "bonus_keys", "bonuses",
            "tiers_above_piece_count", "members", "rarity", "grade_value",
        ],
        sets_csv_rows,
    )

    pieces_csv_rows = []
    for entry in sets:
        for order, piece in enumerate(entry["pieces"], start=1):
            pieces_csv_rows.append([
                entry["set_index"],
                order,
                piece["name"],
                piece["primary_item_id"],
                ";".join(str(item_id) for item_id in piece["item_ids"]),
                piece["row_count"],
                piece["category"],
                piece["name_key"],
                piece["rarity"],
                piece["grade_value"],
            ])
    _write_csv(
        out_dir / "k81_equipment_set_pieces.csv",
        [
            "set_index", "piece_order", "name", "primary_item_id", "item_ids",
            "row_count", "category", "name_key", "rarity", "grade_value",
        ],
        pieces_csv_rows,
    )

    bonuses_csv_rows = []
    for entry in sets:
        for bonus in entry["bonuses"]:
            for effect in bonus["effects"]:
                bonuses_csv_rows.append([
                    entry["set_index"], "true", bonus["set_key"], bonus["label"],
                    effect["slot"], effect["ability_type"], effect["ability_enum"],
                    effect["value"], effect["family_label"], effect["display_value"],
                    effect["display_text"], effect["hud_text"],
                ])
    for entry in unattached:
        for bonus in entry["bonuses"]:
            for effect in bonus["effects"]:
                bonuses_csv_rows.append([
                    entry["set_index"], "false", bonus["set_key"], bonus["label"],
                    effect["slot"], effect["ability_type"], effect["ability_enum"],
                    effect["value"], effect["family_label"], effect["display_value"],
                    effect["display_text"], effect["hud_text"],
                ])
    _write_csv(
        out_dir / "k81_equipment_set_bonuses.csv",
        [
            "set_index", "attached", "set_key", "bonus_label", "ability_slot",
            "ability_type", "ability_enum", "value", "family_label",
            "display_value", "display_text", "hud_text",
        ],
        bonuses_csv_rows,
    )

    summary = {
        "sets": len(sets),
        "pieces": sum(entry["piece_count"] for entry in sets),
        "equip_rows_with_set": len(equip_rows_with_set),
        "set_effect_rows": len(set_rows_raw),
        "unattached_set_effect_ids": len(unattached),
        "all_checks_pass": validation["all_checks_pass"],
    }
    if not quiet:
        print(
            "wrote k81 equipment sets: "
            f"sets={summary['sets']} pieces={summary['pieces']} "
            f"set_effect_rows={summary['set_effect_rows']} "
            f"unattached_ids={summary['unattached_set_effect_ids']} "
            f"checks={summary['all_checks_pass']}"
        )
    return validation, summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default=str(DEFAULT_INPUT))
    parser.add_argument("--out-dir", default=str(DEFAULT_OUT))
    parser.add_argument("--quiet", action="store_true")
    parser.add_argument(
        "--allow-content-drift", action="store_true",
        help="Keep exit code 0 when only legacy snapshot checks fail (updater use).",
    )
    args = parser.parse_args()
    validation, _summary = run(args.input, args.out_dir, quiet=args.quiet)
    if not validation["all_checks_pass"]:
        failed = [name for name, ok in validation["checks"].items() if not ok]
        message = f"K81 validation checks failed: {failed}"
        if args.allow_content_drift:
            print("WARNING (content drift allowed): " + message, file=sys.stderr)
        else:
            raise SystemExit(message)


if __name__ == "__main__":
    main()
