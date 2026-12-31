#!/usr/bin/env python3
"""Build the K90 status-effect, Family Attribute trait and damage-type reference.

Local inputs only: PatchTable_latest.bin, K78 hero outputs for hero-skill
usage, ability_type_map.json, typed config from gem_loot_finder.json, and the
local enum source files. No formula, stat cap or in-game value is invented.

Run from the project root:

    PYTHONDONTWRITEBYTECODE=1 python data/research/k90_status_reference_pipeline/build_k90_reference.py
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import struct
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
DEFAULT_OUT_DIR = HERE / "outputs"

SCHEMA = "k90.reference.v1"
REFERENCE_SHA256 = "d37ebf8a3c9af1bc25e901eea70602a86b3f521faea891382b236ebed37a3959"
LOCALE_PRIORITY = (6, 1, 2, 0)
TLV_KEY_RE = re.compile(rb"[A-Za-z0-9_]+")
TLV_PREFIXES = ("SKILL_HUD_", "UI_COLLECTION_ABILITY_", "FAMILY_ABILITY_", "UI_FAMILY_ABILITY_")
ENUM_LINE = re.compile(r"^\s*([A-Z][A-Z0-9_]*)\s*=\s*(0x[0-9A-Fa-f]+|\d+)\s*,?")
ASSET_ANCHOR = b"UI_ICON_CHARACTER_COVER_01"

ENUMS_DIR = ROOT / "assetdump" / "ExportedProject" / "Assets" / "Scripts" / "Assembly-CSharp" / "GEM"
INPUTS = {
    "patchtable": ROOT / "PatchTable_latest.bin",
    "k78_heroes": ROOT / "data" / "research" / "k78_hero_pipeline" / "outputs" / "k78_heroes.json",
    "ability_type_map": ROOT / "data" / "ability_type_map.json",
    "gem_loot_finder": ROOT / "data" / "gem_loot_finder.json",
    "mez_immunity_enum": ENUMS_DIR / "eNetMezImmunityType.cs",
    "buff_type_enum": ENUMS_DIR / "eNetBuffType.cs",
    "family_category_enum": ENUMS_DIR / "eNetFamilyAbilityCategory.cs",
    "character_attack_enum": ENUMS_DIR / "Types" / "eAttackType.cs",
    "monster_attack_enum": ENUMS_DIR / "Types" / "eMonsterAttackType.cs",
    "skill_attack_enum": ENUMS_DIR / "eNetSkillAttackType.cs",
}
DEFAULT_INPUTS = dict(INPUTS)

STATUS_CATEGORIES = {
    "buff": {"label": "Buff", "enum": "BUFF"},
    "debuff": {"label": "Debuff", "enum": "DEBUFF"},
    "crowd_control": {"label": "Crowd control", "enum": "MEZ"},
}
TRAIT_CATEGORIES = {
    "attack": {"label": "Attack", "enum": "ATTACK"},
    "defense": {"label": "Defense", "enum": "DEFENSE"},
    "utility": {"label": "Utility", "enum": "UTILITY"},
}

# Damage rows: (key, display name, group key, attack/defense stat prefix). The
# stat prefix maps to UI_COLLECTION_ABILITY_<prefix>_ATK_IN / _DEF_IN labels.
DAMAGE_GROUPS = {
    "attack_style": "Attack style",
    "element": "Element",
    "modifier": "Target or source",
}
DAMAGE_ROWS = (
    ("melee", "Melee", "attack_style", "MELEE"),
    ("ranged", "Ranged", "attack_style", "RANGE"),
    ("magic", "Magic", "attack_style", "MAGIC"),
    ("fire", "Fire", "element", "FIRE"),
    ("ice", "Ice", "element", "ICE"),
    ("lightning", "Lightning", "element", "LIGHT"),
    ("psychic", "Psychic", "element", "PSY"),
    ("boss", "Boss", "modifier", "BOSS"),
    ("pvp", "PvP", "modifier", "PVP"),
    ("pvp_skill", "PvP Skill", "modifier", "PVP_SKILL"),
    ("skill", "Skill", "modifier", "SKILL"),
)
ATTACK_ENUM_SPECS = (
    ("character", "Character attack type", "character_attack_enum", "eAttackType",
     {"MELEE": "Melee", "MAGIC": "Magic", "RANGE": "Ranged", "HEAL": "Heal"}),
    ("monster", "Monster attack type", "monster_attack_enum", "eMonsterAttackType",
     {"MELEE": "Melee", "MAGIC": "Magic", "RANGE": "Ranged"}),
    ("skill", "Skill attack type", "skill_attack_enum", "eNetSkillAttackType",
     {"NORMAL": "Normal", "SKILL": "Skill"}),
)
CC_LABEL_OVERRIDES = {
    "KNOCKBACK": ("Knockback", "SKILL_HUD_MEZ_KNOCKBACK"),
    "KNOCKDOWN": ("Knockdown", "SKILL_HUD_MEZ_KNOCKDOWN"),
    "STUN": ("Stun", "SKILL_HUD_MEZ_STUN"),
    "TAUNT": ("Taunt", "SKILL_HUD_MEZ_TAUNT"),
}

NOTES = (
    "Status effects are all buff, debuff and crowd-control HUD text entries referenced by local cSkillAbilityTable rows that have English text. Hero-skill usage is marked. Rows with a blank HUD key or a HUD key with no English text are not listed.",
    "Family traits are the 39 local Family Attribute rows: 3 categories, 7 stages and 5 levels per trait.",
    "Damage types are the 11 local damage/resistance stat groups (attack style, element, target or source, including PvP Skill) built from eNetAbilityType codes and English UI labels.",
    "Values are local table values. They are not checked in game. No damage formula, stat cap, rounding rule or unit conversion is applied.",
    "Trait icon images are not shown. The stage number in the trait requirement template is not stored in cFamilyAbilityTable, so it is left as {0}.",
    "The 12 crowd-control immunity bits come from local eNetMezImmunityType.cs. Reading a set bit as immunity is inferred from the enum name, as in the Field Boss pages.",
)


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def input_label(name: str, path: Path) -> str:
    try:
        return str(path.resolve().relative_to(ROOT.resolve())).replace("\\", "/")
    except ValueError:
        return str(DEFAULT_INPUTS[name].resolve().relative_to(ROOT.resolve())).replace("\\", "/")


def read_r7(raw: bytes, pos: int) -> tuple[str, int]:
    length = 0
    shift = 0
    while True:
        byte = raw[pos]
        pos += 1
        length |= (byte & 0x7F) << shift
        if not byte & 0x80:
            break
        shift += 7
        if shift > 28:
            raise ValueError(f"invalid 7-bit string length at {pos}")
    return raw[pos:pos + length].decode("utf-8", "replace"), pos + length


def read_varint(raw: bytes, pos: int):
    value = 0
    shift = 0
    while True:
        if pos >= len(raw):
            return None, None
        byte = raw[pos]
        pos += 1
        value |= (byte & 0x7F) << shift
        shift += 7
        if not byte & 0x80:
            return value, pos
        if shift > 35:
            return None, None


def clean_text(value: str) -> str:
    value = value.replace("\xa0", " ").replace("\u200b", "")
    value = re.sub(r"<[^>]+>", "", value)
    return re.sub(r"\s+", " ", value).strip()


def parse_tlv(raw: bytes, limit: int) -> dict[str, list[str]]:
    """Parse 9-locale TLV records for the reference key prefixes.

    A binary key-length byte precedes each key; 9 varint-length-prefixed
    locale strings follow. Locale index 6 is English (Global); index 1/2/0
    are fallbacks.
    """
    out: dict[str, list[str]] = {}
    for prefix_text in sorted(TLV_PREFIXES, key=len, reverse=True):
        prefix = prefix_text.encode("ascii")
        start = 0
        while True:
            off = raw.find(prefix, start, limit)
            if off < 0:
                break
            start = off + 1
            if off < 1:
                continue
            key_len = raw[off - 1]
            if key_len <= len(prefix) or off + key_len > limit:
                continue
            key_bytes = raw[off:off + key_len]
            if not key_bytes.startswith(prefix) or not TLV_KEY_RE.fullmatch(key_bytes):
                continue
            key = key_bytes.decode("ascii")
            if key in out:
                continue
            pos = off + key_len
            values: list[str] = []
            ok = True
            for _ in range(9):
                length, next_pos = read_varint(raw, pos)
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
            if ok and len(values) == 9:
                out[key] = values
    return out


def en_value(tlv: dict[str, list[str]], key: str) -> str:
    values = tlv.get(key)
    if not values:
        return ""
    for index in LOCALE_PRIORITY:
        if index < len(values) and values[index]:
            return clean_text(values[index])
    return ""


def parse_enum_file(path: Path) -> dict[str, int]:
    values: dict[str, int] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        match = ENUM_LINE.match(line)
        if not match:
            continue
        name, raw_value = match.group(1), match.group(2)
        values[name] = int(raw_value, 16) if raw_value.lower().startswith("0x") else int(raw_value)
    return values


def locate_ability_table(raw: bytes) -> tuple[int, int]:
    pattern = struct.pack("<q", 10001) + bytes([len(b"Active_Hit")]) + b"Active_Hit"
    start = 0
    while True:
        off = raw.find(pattern, start)
        if off < 0:
            raise ValueError("cSkillAbilityTable anchor (10001 Active_Hit) not found")
        start = off + 1
        if off < 4:
            continue
        header = off - 4
        count = struct.unpack_from("<I", raw, header)[0]
        if 1 <= count <= 5000:
            return header, count


def locate_family_table(raw: bytes) -> tuple[int, int]:
    pattern = struct.pack("<q", 101001) + b"\x00\x00\x00\x00" + struct.pack("<i", 1)
    start = 0
    while True:
        off = raw.find(pattern, start)
        if off < 0:
            raise ValueError("cFamilyAbilityTable anchor (101001 step 1) not found")
        start = off + 1
        if off < 4 or b"FAMILY_ABILITY_NAME_01" not in raw[off:off + 80]:
            continue
        header = off - 4
        count = struct.unpack_from("<I", raw, header)[0]
        if 1 <= count <= 500:
            return header, count


def parse_abilities(raw: bytes, header: int, count: int) -> tuple[list[dict], int]:
    pos = header + 4
    rows = []
    for _ in range(count):
        row = {"source_offset": pos}
        row["SKILL_ABILITY_INDEX"] = struct.unpack_from("<q", raw, pos)[0]
        pos += 8
        row["ABILITY_CODE"], pos = read_r7(raw, pos)
        row["ABILITY_RANGE_TYPE"] = raw[pos]
        pos += 1
        row["ABILITY_BUFF_TYPE"] = raw[pos]
        pos += 1
        row["ABILITY_OVERLAP_STACK_TYPE"] = raw[pos]
        pos += 1
        row["ABILITY_OVERLAP_PRIORITY"] = struct.unpack_from("<i", raw, pos)[0]
        pos += 4
        row["SKILL_BUFF_GROUP"] = struct.unpack_from("<i", raw, pos)[0]
        pos += 4
        row["ABILITY_STACK_COUNT"] = struct.unpack_from("<i", raw, pos)[0]
        pos += 4
        row["ABILITY_ICON_GROUP"] = struct.unpack_from("<i", raw, pos)[0]
        pos += 4
        row["ABILITY_GROUP_TYPE"] = struct.unpack_from("<i", raw, pos)[0]
        pos += 4
        row["ABILITY_TYPE"] = struct.unpack_from("<h", raw, pos)[0]
        pos += 2
        row["ABILITY_SUB_TYPE"] = raw[pos]
        pos += 1
        row["ABILITY_CALCULATION_TYPE"] = raw[pos]
        pos += 1
        row["HUD_NAME_STRKEY"], pos = read_r7(raw, pos)
        row["_end"] = pos
        rows.append(row)
    return rows, pos


def parse_family_tables(raw: bytes, header: int, count: int) -> tuple[list[dict], list[dict], int, int]:
    pos = header + 4
    traits = []
    for _ in range(count):
        row = {"source_offset": pos}
        row["FAMILY_ABILITY_INDEX"] = struct.unpack_from("<q", raw, pos)[0]
        pos += 8
        row["CATEGORY"] = struct.unpack_from("<b", raw, pos)[0]
        pos += 1
        pos += 3
        row["STEP"] = struct.unpack_from("<i", raw, pos)[0]
        pos += 4
        row["SKILL_ABILITY_INDEX"] = struct.unpack_from("<q", raw, pos)[0]
        pos += 8
        row["NAME_STRKEY"], pos = read_r7(raw, pos)
        row["DESC_STRKEY"], pos = read_r7(raw, pos)
        row["REQUIRE_DESC_STRKEY"], pos = read_r7(raw, pos)
        row["ASSETKEY"], pos = read_r7(raw, pos)
        row["_end"] = pos
        traits.append(row)
    level_header = pos
    level_count = struct.unpack_from("<I", raw, level_header)[0]
    pos += 4
    levels = []
    for _ in range(level_count):
        levels.append({
            "source_offset": pos,
            "FAMILY_ABILITY_INDEX": struct.unpack_from("<q", raw, pos)[0],
            "FAMILY_ABILITY_LEVEL": struct.unpack_from("<q", raw, pos + 8)[0],
            "ABILITY_TYPE_VALUE": struct.unpack_from("<f", raw, pos + 16)[0],
            "REQUIRE_POINT": struct.unpack_from("<i", raw, pos + 20)[0],
        })
        pos += 24
    return traits, levels, level_header, pos


def format_value(value: float) -> str:
    rounded = round(value, 4)
    if abs(rounded - round(rounded)) < 1e-9:
        return str(int(round(rounded)))
    return f"{rounded:.4f}".rstrip("0").rstrip(".")


def used_ability_indices(k78_heroes: dict) -> set[int]:
    used: set[int] = set()
    for hero in k78_heroes.get("heroes") or []:
        for stance in hero.get("stances") or []:
            skills = [slot.get("skill") for slot in stance.get("skills") or [] if isinstance(slot, dict) and slot.get("skill")]
            if stance.get("passive_skill"):
                skills.append(stance["passive_skill"])
            for skill in skills:
                for level in skill.get("levels") or []:
                    for ability in level.get("abilities") or []:
                        index = ability.get("ability_index")
                        if isinstance(index, int):
                            used.add(index)
    return used


def build() -> dict:
    patchtable = INPUTS["patchtable"]
    raw = patchtable.read_bytes()
    patch_sha = hashlib.sha256(raw).hexdigest()
    ability_map = load_json(INPUTS["ability_type_map"]).get("enum") or {}
    ability_names = {int(k): v for k, v in ability_map.items()}
    ability_codes_to_number = {v: k for k, v in ability_names.items()}
    k78 = load_json(INPUTS["k78_heroes"])
    gem = load_json(INPUTS["gem_loot_finder"])
    constants = (gem.get("config") or {}).get("constants") or {}
    max_points_entry = constants.get("FAMILY_ABILITY_MAX_POINT") or {}
    max_points = max_points_entry.get("value")

    enum_files = {
        "mez_immunity": (INPUTS["mez_immunity_enum"], parse_enum_file(INPUTS["mez_immunity_enum"])),
        "buff_type": (INPUTS["buff_type_enum"], parse_enum_file(INPUTS["buff_type_enum"])),
        "family_category": (INPUTS["family_category_enum"], parse_enum_file(INPUTS["family_category_enum"])),
    }
    for _, _, spec_key, *_ in ATTACK_ENUM_SPECS:
        enum_files[spec_key] = (INPUTS[spec_key], parse_enum_file(INPUTS[spec_key]))
    buff_enum = enum_files["buff_type"][1]
    family_enum = enum_files["family_category"][1]
    category_by_buff_type = {
        buff_enum[spec["enum"]]: key
        for key, spec in STATUS_CATEGORIES.items()
        if spec["enum"] in buff_enum
    }
    trait_category_by_value = {
        family_enum[spec["enum"]]: key
        for key, spec in TRAIT_CATEGORIES.items()
        if spec["enum"] in family_enum
    }

    tlv_limit = raw.find(ASSET_ANCHOR)
    if tlv_limit < 0:
        tlv_limit = len(raw)
    tlv = parse_tlv(raw, tlv_limit)

    ability_header, ability_count = locate_ability_table(raw)
    abilities, ability_end = parse_abilities(raw, ability_header, ability_count)
    ability_by_index = {row["SKILL_ABILITY_INDEX"]: row for row in abilities}

    family_header, family_count = locate_family_table(raw)
    traits, level_rows, level_header, family_end = parse_family_tables(raw, family_header, family_count)

    # Family traits.
    levels_by_trait: dict[int, list[dict]] = defaultdict(list)
    for row in level_rows:
        levels_by_trait[row["FAMILY_ABILITY_INDEX"]].append(row)
    family_traits = []
    requirement_template = ""
    total_points_to_max = 0
    for row in traits:
        index = row["FAMILY_ABILITY_INDEX"]
        category = trait_category_by_value.get(row["CATEGORY"])
        name = en_value(tlv, row["NAME_STRKEY"])
        desc_key = row["DESC_STRKEY"]
        desc_template = en_value(tlv, desc_key)
        require_key = row["REQUIRE_DESC_STRKEY"]
        require_template = en_value(tlv, require_key) if require_key else ""
        if require_key and require_template:
            requirement_template = requirement_template or require_template
        level_list = sorted(levels_by_trait.get(index) or [], key=lambda x: x["FAMILY_ABILITY_LEVEL"])
        rendered_levels = []
        for lv in level_list:
            value = float(lv["ABILITY_TYPE_VALUE"])
            value_text = format_value(value)
            text = desc_template.replace("{0}", value_text) if desc_template else ""
            rendered_levels.append({
                "level": int(lv["FAMILY_ABILITY_LEVEL"]),
                "value": round(value, 4),
                "value_text": value_text,
                "require_point": int(lv["REQUIRE_POINT"]),
                "text": text,
            })
        points_to_max = sum(lv["require_point"] for lv in rendered_levels)
        total_points_to_max += points_to_max
        family_traits.append({
            "index": int(index),
            "name": name,
            "category": category,
            "category_label": TRAIT_CATEGORIES[category]["label"] if category else "",
            "step": int(row["STEP"]),
            "skill_ability_index": int(row["SKILL_ABILITY_INDEX"]),
            "name_strkey": row["NAME_STRKEY"],
            "desc_strkey": desc_key,
            "description_template": desc_template,
            "require_strkey": require_key,
            "require_template": require_template,
            "assetkey": row["ASSETKEY"],
            "levels": rendered_levels,
            "points_to_max": points_to_max,
            "point_per_level": rendered_levels[0]["require_point"] if rendered_levels and len({x["require_point"] for x in rendered_levels}) == 1 else None,
        })
    family_traits.sort(key=lambda t: t["index"])
    trait_join_missing = sorted(
        t["index"] for t in family_traits if t["skill_ability_index"] not in ability_by_index
    )

    # Status effects: all BUFF, DEBUFF and MEZ rows with English HUD text.
    used_indices = used_ability_indices(k78)
    usage_missing = sorted(i for i in used_indices if i not in ability_by_index)
    status_groups: dict[str, dict] = {}
    status_rows_total = 0
    status_rows_blank_key = 0
    status_hero_rows = 0
    raw_categories: dict[str, set[str]] = defaultdict(set)
    status_missing_labels: set[str] = set()
    for ability in abilities:
        buff_type = ability["ABILITY_BUFF_TYPE"]
        if buff_type not in category_by_buff_type:
            continue
        category = category_by_buff_type[buff_type]
        status_rows_total += 1
        is_hero = ability["SKILL_ABILITY_INDEX"] in used_indices
        if is_hero:
            status_hero_rows += 1
        key = ability["HUD_NAME_STRKEY"]
        if not key:
            status_rows_blank_key += 1
            continue
        raw_categories[key].add(category)
        template = en_value(tlv, key)
        if not template:
            status_missing_labels.add(key)
            continue
        group = status_groups.get(key)
        if group is None:
            group = {
                "hud_key": key,
                "template": template,
                "category": category,
                "category_label": STATUS_CATEGORIES[category]["label"],
                "buff_type": int(buff_type),
                "ability_types": [],
                "ability_type_codes": [],
                "ability_rows_total": 0,
                "ability_rows_hero_skill": 0,
                "ability_row_ids": [],
                "hero_skill": False,
            }
            status_groups[key] = group
        group["ability_rows_total"] += 1
        group["ability_row_ids"].append(int(ability["SKILL_ABILITY_INDEX"]))
        ability_type = int(ability["ABILITY_TYPE"])
        if ability_type not in group["ability_types"]:
            group["ability_types"].append(ability_type)
        if is_hero:
            group["ability_rows_hero_skill"] += 1
            group["hero_skill"] = True
    for group in status_groups.values():
        group["ability_types"].sort()
        group["ability_type_codes"] = [ability_names.get(t, "") for t in group["ability_types"]]
        group["ability_type"] = group["ability_types"][0] if group["ability_types"] else None
        group["ability_type_code"] = group["ability_type_codes"][0] if group["ability_type_codes"] else ""
    status_missing_english_keys = sorted(status_missing_labels)
    status_mixed = sorted(key for key, cats in raw_categories.items() if len(cats) > 1)
    category_order = {key: index for index, key in enumerate(STATUS_CATEGORIES)}
    status_entries = sorted(
        status_groups.values(),
        key=lambda g: (category_order.get(g["category"], 99), g["template"].lower(), g["hud_key"]),
    )
    status_by_category = Counter(g["category"] for g in status_entries)
    status_hero_keys = sum(1 for g in status_entries if g["hero_skill"])
    status_rows_listed = sum(g["ability_rows_total"] for g in status_entries)

    # Crowd-control immunity bits from local enum, plus HUD labels where they exist.
    mez_enum = enum_files["mez_immunity"][1]
    cc_immunity = []
    for name, bit in sorted(
        ((name, value) for name, value in mez_enum.items() if name != "NONE" and value > 0),
        key=lambda pair: pair[1],
    ):
        override = CC_LABEL_OVERRIDES.get(name)
        if override:
            label, hud_key = override
        else:
            label = name.capitalize()
            hud_key = ""
        ability_name = name
        ability_number = ability_codes_to_number.get(ability_name)
        cc_immunity.append({
            "enum": name,
            "name": label,
            "bit": int(bit),
            "hud_key": hud_key,
            "ability_type": int(ability_number) if ability_number is not None else None,
            "ability_type_code": ability_name if ability_number is not None else "",
        })

    # Damage-type rows and local labels.
    damage_types = []
    for key, display_name, group_key, prefix in DAMAGE_ROWS:
        entries = {}
        for slot, suffix, code_suffix, label_key_suffix in (
            ("attack_flat", "ATK_IN", "ATK_IN", "ATK_IN"),
            ("attack_rate", "ATK_IN_RATE", "ATK_IN_RATE", "ATK_IN_RATE"),
            ("resistance_flat", "DEF_IN", "DEF_IN", "DEF_IN"),
            ("resistance_rate", "DEF_IN_RATE", "DEF_IN_RATE", "DEF_IN_RATE"),
        ):
            code = f"{prefix}_{code_suffix}"
            number = ability_codes_to_number.get(code)
            label = en_value(tlv, f"UI_COLLECTION_ABILITY_{prefix}_{label_key_suffix}")
            entries[slot] = {
                "label": label,
                "ability_type": int(number) if number is not None else None,
                "ability_type_code": code,
            }
        damage_types.append({
            "key": key,
            "name": display_name,
            "group": group_key,
            "group_label": DAMAGE_GROUPS[group_key],
            "attack_flat": entries["attack_flat"]["label"],
            "attack_rate": entries["attack_rate"]["label"],
            "resistance_flat": entries["resistance_flat"]["label"],
            "resistance_rate": entries["resistance_rate"]["label"],
            "ability_types": {
                "attack_flat": entries["attack_flat"]["ability_type"],
                "attack_rate": entries["attack_rate"]["ability_type"],
                "resistance_flat": entries["resistance_flat"]["ability_type"],
                "resistance_rate": entries["resistance_rate"]["ability_type"],
            },
            "ability_type_codes": {
                "attack_flat": entries["attack_flat"]["ability_type_code"],
                "attack_rate": entries["attack_rate"]["ability_type_code"],
                "resistance_flat": entries["resistance_flat"]["ability_type_code"],
                "resistance_rate": entries["resistance_rate"]["ability_type_code"],
            },
        })

    # Attack-type enum fields (separate from damage bonus rows).
    attack_type_enums = []
    for key, label, input_key, enum_name, labels in ATTACK_ENUM_SPECS:
        enum_values = enum_files[input_key][1]
        rows = []
        for name, value in sorted(enum_values.items(), key=lambda pair: pair[1]):
            if name == "NONE" and value == 0:
                continue
            display = labels.get(name, name.capitalize())
            rows.append({"enum": name, "name": display, "value": int(value)})
        attack_type_enums.append({
            "key": key,
            "label": label,
            "enum": enum_name,
            "values": rows,
        })

    counts = {
        "status_effects": len(status_entries),
        "status_by_category": dict(sorted(status_by_category.items())),
        "status_hero_skill": status_hero_keys,
        "status_hero_skill_rows": status_hero_rows,
        "status_ability_rows_total": status_rows_total,
        "status_ability_rows_listed": status_rows_listed,
        "status_ability_rows_blank_hud_key": status_rows_blank_key,
        "status_hud_keys_total": len(raw_categories),
        "status_hud_keys_missing_english": len(status_missing_english_keys),
        "family_traits": len(family_traits),
        "family_trait_level_rows": len(level_rows),
        "family_traits_by_category": {
            key: sum(1 for t in family_traits if t["category"] == key) for key in TRAIT_CATEGORIES
        },
        "family_requirements": sum(1 for t in family_traits if t["require_template"]),
        "family_points_to_max_all": total_points_to_max,
        "family_max_points_config": max_points,
        "cc_immunity_bits": len(cc_immunity),
        "cc_immunity_all_bits_mask": sum(c["bit"] for c in cc_immunity),
        "damage_types": len(damage_types),
        "damage_type_labels": len(damage_types) * 4,
        "attack_type_enums": len(attack_type_enums),
    }

    tables = {
        "cSkillAbilityTable": {"header_offset": ability_header, "count": ability_count, "end_offset": ability_end},
        "cFamilyAbilityTable": {"header_offset": family_header, "count": family_count, "end_offset": level_header},
        "cFamilyAbilityLevelTable": {"header_offset": level_header, "count": len(level_rows), "end_offset": family_end},
    }

    checks = []

    def check(name: str, ok: bool, **detail):
        item = {"name": name, "ok": bool(ok)}
        if detail:
            item["detail"] = detail
        checks.append(item)

    check("patchtable_sha256_matches_reference", patch_sha == REFERENCE_SHA256, sha256=patch_sha)
    check("skill_ability_table_count_716", ability_count == 716, count=ability_count)
    check("family_ability_table_count_39", family_count == 39, count=family_count)
    check("family_ability_level_table_count_195", len(level_rows) == 195, count=len(level_rows))
    check("family_traits_have_5_levels", all([lv["level"] for lv in t["levels"]] == [1, 2, 3, 4, 5] for t in family_traits))
    check("family_trait_names_and_descs_present", all(t["name"] and t["description_template"] for t in family_traits))
    check("family_trait_level_texts_rendered", all(all(lv["text"] and "{0}" not in lv["text"] for lv in t["levels"]) for t in family_traits))
    check("family_categories_complete", all(t["category"] for t in family_traits), counts=counts["family_traits_by_category"])
    check("family_traits_join_skill_ability_table", not trait_join_missing, missing=trait_join_missing)
    check("family_traits_14_14_11", counts["family_traits_by_category"] == {"attack": 14, "defense": 14, "utility": 11}, counts=counts["family_traits_by_category"])
    check("family_steps_1_to_7", sorted({t["step"] for t in family_traits}) == [1, 2, 3, 4, 5, 6, 7])
    check("family_points_to_max_all_290", total_points_to_max == 290, total=total_points_to_max)
    check("family_max_points_config_150", max_points == 150, max_points=max_points)
    check("status_used_ability_refs_exist", not usage_missing, missing=usage_missing[:20])
    check("status_missing_english_keys_5", len(status_missing_english_keys) == 5, keys=status_missing_english_keys)
    check("status_effect_count_225", len(status_entries) == 225, count=len(status_entries))
    check("status_hero_skill_rows_161", status_hero_rows == 161, count=status_hero_rows)
    check("status_hero_skill_keys_95", status_hero_keys == 95, count=status_hero_keys)
    check("status_by_category_114_107_4", counts["status_by_category"] == {"buff": 114, "crowd_control": 4, "debuff": 107}, counts=counts["status_by_category"])
    check("status_hud_keys_unique_categories", not status_mixed, mixed=status_mixed)
    check("status_ability_types_known", all(g["ability_type_codes"] and all(g["ability_type_codes"]) for g in status_entries))
    check("cc_immunity_12_bits", len(cc_immunity) == 12 and counts["cc_immunity_all_bits_mask"] == 4095, count=len(cc_immunity), all_mask=counts["cc_immunity_all_bits_mask"])
    check("cc_labels_present", all(c["name"] for c in cc_immunity))
    damage_labels_ok = all(
        all(d[slot] for slot in ("attack_flat", "attack_rate", "resistance_flat", "resistance_rate"))
        and all(d["ability_types"][slot] is not None for slot in ("attack_flat", "attack_rate", "resistance_flat", "resistance_rate"))
        for d in damage_types
    )
    damage_codes = [
        d["ability_type_codes"][slot] for d in damage_types
        for slot in ("attack_flat", "attack_rate", "resistance_flat", "resistance_rate")
    ]
    check("damage_types_11_x_4_labels", len(damage_types) == 11 and damage_labels_ok, count=len(damage_types))
    check("damage_ability_codes_unique", len(damage_codes) == 44 and len(set(damage_codes)) == 44, count=len(set(damage_codes)))
    check("attack_type_enum_rows", [len(x["values"]) for x in attack_type_enums] == [4, 3, 2], counts=[len(x["values"]) for x in attack_type_enums])
    check(
        "enum_sources_used",
        buff_enum.get("BUFF") == 1 and buff_enum.get("DEBUFF") == 3 and buff_enum.get("MEZ") == 6
        and family_enum.get("ATTACK") == 0 and family_enum.get("DEFENSE") == 1 and family_enum.get("UTILITY") == 2,
        buff_types={k: buff_enum.get(STATUS_CATEGORIES[k]["enum"]) for k in STATUS_CATEGORIES},
        family_categories={k: family_enum.get(TRAIT_CATEGORIES[k]["enum"]) for k in TRAIT_CATEGORIES},
    )

    validation = {
        "schema": "k90.reference.validation.v1",
        "all_checks_pass": all(c["ok"] for c in checks),
        "checks": checks,
    }

    return {
        "schema": SCHEMA,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "generated_by": "data/research/k90_status_reference_pipeline/build_k90_reference.py",
        "sources": {
            name: {"path": input_label(name, path), "sha256": sha256(path)}
            for name, path in INPUTS.items() if path.exists()
        },
        "tables": tables,
        "config": {
            "family_ability_max_point": max_points,
            "family_ability_max_point_source": "data/gem_loot_finder.json config.constants.FAMILY_ABILITY_MAX_POINT",
            "family_points_to_max_all": total_points_to_max,
        },
        "counts": counts,
        "notes": list(NOTES),
        "family_requirement_template": requirement_template,
        "status_missing_english_hud_keys": status_missing_english_keys,
        "status_effects": status_entries,
        "cc_immunity": cc_immunity,
        "family_traits": family_traits,
        "damage_types": damage_types,
        "attack_type_enums": attack_type_enums,
        "validation": validation,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--inputs-json", type=Path, default=None,
                        help="JSON object mapping input keys to alternate file paths")
    parser.add_argument("--allow-content-drift", action="store_true",
                        help="Keep exit code 0 when snapshot checks fail (updater use).")
    args = parser.parse_args()
    if args.inputs_json:
        overrides = load_json(args.inputs_json)
        if not isinstance(overrides, dict):
            raise SystemExit("--inputs-json must contain a JSON object")
        for key, value in overrides.items():
            if key not in INPUTS:
                raise SystemExit(f"Unknown input key: {key}")
            INPUTS[key] = Path(value)
    payload = build()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    full_path = args.out_dir / "k90_reference.json"
    with full_path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=1)
        handle.write("\n")
    validation_path = args.out_dir / "k90_validation.json"
    with validation_path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload["validation"], handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    failed = [c["name"] for c in payload["validation"]["checks"] if not c["ok"]]
    print(
        f"Wrote {full_path} and {validation_path}: "
        f"{len(payload['family_traits'])} traits, {len(payload['status_effects'])} status effects, "
        f"{len(payload['damage_types'])} damage types; checks {'PASS' if not failed else 'FAIL ' + ','.join(failed)}"
    )
    if failed and args.allow_content_drift:
        print("WARNING (content drift allowed): checks failed: " + ", ".join(failed), file=sys.stderr)
        return 0
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
