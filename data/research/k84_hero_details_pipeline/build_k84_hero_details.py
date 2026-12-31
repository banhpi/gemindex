#!/usr/bin/env python3
"""K84 hero details and readable skills pipeline.

Reads the local K78 outputs and verifies them against PatchTable_latest.bin:

  * k78_heroes.json: hero basic rows, progression rows (from
    cCharacterLevelTable / cCharacterPromotionTable /
    cCharacterAwakeningAddStatTable), stances, skills, level rows, ability
    values and English description templates.
  * k78_progression.json: global exp, character-level, promotion, awakening
    and skill-upgrade-cost tables.

Outputs:
  * outputs/k84_hero_details.json       full stat tiers / growth / promotion /
                                        awakening rows + readable skills
  * outputs/k84_hero_stats.csv          flat hero level-stat rows
  * outputs/k84_skill_values.csv        flat per-level ability values
  * outputs/k84_skill_readability_audit.json
  * outputs/k84_validation.json         source / offset / value checks

Readable skill text keeps raw ability values. The only unit conversion is the
verified ms -> seconds conversion for ABILITY_s_5 when the template text that
follows the token says "seconds" (for example 10000 -> 10 seconds). Damage and
percentage scaling formulas are not applied because no local formula is proven.

Run from the project root:

    PYTHONDONTWRITEBYTECODE=1 python data/research/k84_hero_details_pipeline/build_k84_hero_details.py
"""
from __future__ import annotations

import argparse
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
K78_DIR = ROOT / "data" / "research" / "k78_hero_pipeline" / "outputs"
K78_HEROES = K78_DIR / "k78_heroes.json"
K78_PROGRESSION = K78_DIR / "k78_progression.json"

REFERENCE_SHA256 = "d37ebf8a3c9af1bc25e901eea70602a86b3f521faea891382b236ebed37a3959"
REFERENCE_BYTES = 53_619_518

STAT_FIELDS = [
    ("ATK", "ATK"),
    ("DEF", "DEF"),
    ("HIT", "HIT"),
    ("EVA", "EVA"),
    ("CRI", "CRI"),
    ("CRI_RES", "CRI Res"),
    ("HP_REGEN", "HP Regen"),
    ("SP_REGEN", "SP Regen"),
    ("MHP", "Max HP"),
    ("MSP", "Max SP"),
]

COLOR_TAG_RE = re.compile(r"<color=#[0-9a-fA-F]+>(.*?)</color>", re.DOTALL)
ABILITY_TOKEN_RE = re.compile(r"ABILITY_(\d+)_(\d+)")
# One pass: either a color tag or a bare ABILITY token.
TOKEN_OR_TAG_RE = re.compile(
    r"<color=#[0-9a-fA-F]+>(.*?)</color>|(ABILITY_(\d+)_(\d+))", re.DOTALL
)
FOLLOW_SECONDS_RE = re.compile(r"^(?:<color=#[0-9a-fA-F]+>)?\s*seconds\b", re.IGNORECASE)
# Spawn skills store a referenced skill/ability ID in a slot whose code is NONE
# (for example 3108418410 in SealSheaveGround_Spawn). These are references, not
# damage numbers, so their template tokens stay raw.
SPAWN_REFERENCE_ID_MIN = 1_000_000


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


def fmt_num(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if value.is_integer():
            return str(int(value))
        return f"{value:.3f}".rstrip("0").rstrip(".")
    return str(value)


def stat_block(row: dict) -> dict:
    return {key: row.get(key) for key, _ in STAT_FIELDS}


def growth_block(row: dict) -> dict:
    return {key: row.get("LEVELUP_" + key) for key, _ in STAT_FIELDS}


def level_ability_map(level: dict) -> dict[int, dict]:
    out = {}
    for ability in level.get("abilities") or []:
        slot = ability.get("slot")
        if isinstance(slot, int):
            out[slot] = ability
    return out


def ability_value(ability: dict, value_index: int):
    if not 1 <= value_index <= 5:
        return None
    # Accept both raw K78 ability rows (ability_type_value_0N) and projected
    # level rows (values list).
    values = ability.get("values")
    if isinstance(values, list) and len(values) >= value_index:
        return values[value_index - 1]
    return ability.get(f"ability_type_value_0{value_index}")


def ability_code_of(ability: dict) -> str:
    return str(ability.get("ability_code") or ability.get("code") or "").upper()


def is_spawn_reference_value(ability: dict, raw) -> bool:
    if ability_code_of(ability) != "NONE":
        return False
    return isinstance(raw, (int, float)) and not isinstance(raw, bool) and raw >= SPAWN_REFERENCE_ID_MIN


def substitute_template(template: str, level: dict) -> tuple[str, list[dict], list[dict]]:
    """Fill ABILITY_s_v placeholders from one skill level row.

    Only milliseconds -> seconds is converted, and only when the template text
    directly after the token says "seconds". Other values stay raw.
    """
    abilities = level_ability_map(level)
    substitutions: list[dict] = []
    unresolved: list[dict] = []
    pieces: list[str] = []
    cursor = 0

    def handle_token(token_text: str, slot: int, value_index: int, match_end: int) -> str:
        ability = abilities.get(slot)
        raw = ability_value(ability, value_index) if ability else None
        if ability is None or raw is None or is_spawn_reference_value(ability, raw):
            reason = "no matching ability slot/value at this level"
            if ability is not None and is_spawn_reference_value(ability, raw):
                reason = "ability slot code NONE with an ID-like value (>=1000000, spawn reference); raw token kept"
            unresolved.append({
                "token": token_text,
                "slot": slot,
                "value_index": value_index,
                "reason": reason,
            })
            return token_text
        following = template[match_end:match_end + 80]
        display = fmt_num(raw)
        conversion = None
        if value_index == 5 and FOLLOW_SECONDS_RE.match(following):
            display = fmt_num(round(float(raw) / 1000.0, 3))
            conversion = "milliseconds_to_seconds"
        substitutions.append({
            "token": token_text,
            "slot": slot,
            "value_index": value_index,
            "raw": raw,
            "display": display,
            "conversion": conversion,
            "ability_code": ability.get("ability_code") or ability.get("code") or "",
        })
        return display

    for match in TOKEN_OR_TAG_RE.finditer(template):
        pieces.append(template[cursor:match.start()])
        if match.group(1) is not None:
            inner = match.group(1)
            token = ABILITY_TOKEN_RE.fullmatch(inner.strip())
            if token:
                pieces.append(handle_token(inner.strip(), int(token.group(1)), int(token.group(2)), match.end()))
            else:
                pieces.append(inner)
        else:
            pieces.append(handle_token(match.group(2), int(match.group(3)), int(match.group(4)), match.end()))
        cursor = match.end()
    pieces.append(template[cursor:])
    text = re.sub(r"\s+", " ", "".join(pieces)).strip()
    return text, substitutions, unresolved


def project_skill(skill: dict, kind: str) -> dict:
    levels = skill.get("levels") or []
    level_rows = []
    for lv in levels:
        abilities = []
        for ability in lv.get("abilities") or []:
            abilities.append({
                "slot": ability.get("slot"),
                "code": ability.get("ability_code") or "",
                "ability_type": ability.get("ability_type"),
                "values": [ability.get(f"ability_type_value_0{i}") for i in range(1, 6)],
            })
        level_rows.append({
            "level": lv.get("skill_level_index"),
            "require_level": lv.get("require_character_level"),
            "sp": lv.get("spend_sp"),
            "range": lv.get("skill_use_distance"),
            "targets": lv.get("skill_target_count"),
            "length": lv.get("skill_length"),
            "width": lv.get("skill_width"),
            "abilities": abilities,
        })
    desc_template = skill.get("desc_en") or ""
    readable = None
    substitutions: list[dict] = []
    unresolved: list[dict] = []
    if desc_template and level_rows:
        for row in level_rows:
            lv_readable, lv_substitutions, lv_unresolved = substitute_template(desc_template, row)
            row["readable"] = lv_readable
            row["substitutions"] = lv_substitutions
            row["unresolved_tokens"] = lv_unresolved
        first_row = level_rows[0]
        readable = first_row["readable"]
        substitutions = first_row["substitutions"]
        unresolved = first_row["unresolved_tokens"]
    else:
        for row in level_rows:
            row["readable"] = None
            row["substitutions"] = []
            row["unresolved_tokens"] = []
    first = level_rows[0] if level_rows else {}
    return {
        "skill_index": skill.get("skill_index"),
        "code": skill.get("skill_code") or "",
        "name": skill.get("name_en") or "",
        "name_missing": not bool(skill.get("name_en")),
        "kind": kind,
        "desc_key": skill.get("desc_strkey") or "",
        "desc_template": desc_template,
        "desc_missing": not bool(desc_template),
        "readable": readable,
        "substitutions": substitutions,
        "unresolved_tokens": unresolved,
        "cooldown_ms": skill.get("cooldown"),
        "level_count": len(level_rows),
        "first_level": {
            "level": first.get("level"),
            "require_level": first.get("require_level"),
            "sp": first.get("sp"),
            "range": first.get("range"),
            "targets": first.get("targets"),
        },
        "levels": level_rows,
    }


def project_skill_upgrade_costs(rows: list[dict]) -> list[dict]:
    """Project cSkillUpgradeTable rows into one cost row per target skill level.

    The local table has 4 REQUIRE_CHARACTER_LEVEL rows (the 4 skill gate
    families) for every SKILL_LEVEL_INDEX; each group carries the same cost.
    The projection fails if a group does not have 4 identical-cost rows.
    """
    grouped: dict[int, list[dict]] = {}
    for row in rows:
        grouped.setdefault(row.get("SKILL_LEVEL_INDEX"), []).append(row)
    cost_fields = (
        "REQUIRE_CHARACTER_PIECE_VALUE", "REQUIRE_MONEY", "MONEY_TYPE",
        "REQUIRE_ITEM_INDEX_01_01", "REQUIRE_ITEM_INDEX_01_02", "REQUIRE_ITEM_COUNT_01",
        "REQUIRE_ITEM_INDEX_02_01", "REQUIRE_ITEM_INDEX_02_02", "REQUIRE_ITEM_COUNT_02",
        "REQUIRE_ITEM_INDEX_03_01", "REQUIRE_ITEM_INDEX_03_02", "REQUIRE_ITEM_COUNT_03",
    )
    out: list[dict] = []
    for level in sorted(key for key in grouped if isinstance(key, int)):
        group = sorted(grouped[level], key=lambda r: r.get("REQUIRE_CHARACTER_LEVEL") or 0)
        first = group[0]
        signature = tuple(first.get(field) for field in cost_fields)
        if len(group) != 4 or any(tuple(r.get(field) for field in cost_fields) != signature for r in group):
            raise ValueError(
                f"cSkillUpgradeTable rows differ at SKILL_LEVEL_INDEX {level}; expected 4 identical-cost rows"
            )
        items = []
        for slot in ("01", "02", "03"):
            count = first.get(f"REQUIRE_ITEM_COUNT_{slot}")
            if count:
                items.append({
                    "item_ids": [
                        first.get(f"REQUIRE_ITEM_INDEX_{slot}_01"),
                        first.get(f"REQUIRE_ITEM_INDEX_{slot}_02"),
                    ],
                    "count": count,
                })
        out.append({
            "level": level,
            "require_character_levels": [row.get("REQUIRE_CHARACTER_LEVEL") for row in group],
            "hero_pieces": first.get("REQUIRE_CHARACTER_PIECE_VALUE"),
            "money_type": first.get("MONEY_TYPE"),
            "money": first.get("REQUIRE_MONEY"),
            "items": items,
        })
    return out


def build_payload(raw: bytes) -> tuple[dict, dict, dict, dict]:
    hero_doc = json.loads(K78_HEROES.read_text(encoding="utf-8"))
    progression_doc = json.loads(K78_PROGRESSION.read_text(encoding="utf-8"))
    skill_upgrade_costs = project_skill_upgrade_costs(progression_doc.get("skill_upgrade_costs") or [])
    heroes = hero_doc.get("heroes") or []

    # Join the full local progression tables by their real keys:
    #   cCharacterLevelTable          -> CHARACTER_INDEX (2 tier rows per hero)
    #   cCharacterPromotionTable      -> CHARACTER_TYPE (tier 0/1 for each type)
    #   cCharacterAwakeningAddStatTable -> AWAKENING_ADD_STAT_GROUP (10 rows)
    levels_by_index: dict[int, list[dict]] = {}
    for row in progression_doc.get("character_levels") or []:
        levels_by_index.setdefault(row.get("CHARACTER_INDEX"), []).append(row)
    promotion_by_type: dict[int, list[dict]] = {}
    for row in progression_doc.get("promotion") or []:
        promotion_by_type.setdefault(row.get("CHARACTER_TYPE"), []).append(row)
    awakening_by_group: dict[int, list[dict]] = {}
    for row in progression_doc.get("awakening_add_stats") or []:
        awakening_by_group.setdefault(row.get("AWAKENING_ADD_STAT_GROUP"), []).append(row)
    for rows in levels_by_index.values():
        rows.sort(key=lambda r: r.get("TIER_TYPE") or 0)
    for rows in promotion_by_type.values():
        rows.sort(key=lambda r: r.get("TIER_TYPE") or 0)
    for rows in awakening_by_group.values():
        rows.sort(key=lambda r: r.get("AWAKENING_ADD_STATES_LEVEL") or 0)

    hero_stats: dict[str, dict] = {}
    hero_gaps: list[dict] = []
    stat_rows: list[dict] = []
    skills: dict[str, dict] = {}
    skill_conflicts: list[dict] = []

    for hero in heroes:
        code = hero.get("code") or ""
        character_index = hero.get("character_index")
        level_rows = levels_by_index.get(character_index) or []
        if not level_rows:
            hero_gaps.append({
                "code": code,
                "name": hero.get("name") or "",
                "reason": "No cCharacterBasicTable / cCharacterLevelTable progression rows exist for this hero code in local data.",
            })
            hero_stats[code] = {
                "code": code,
                "name": hero.get("name") or "",
                "character_index": character_index,
                "has_stats": False,
                "gap_note": "No local cCharacterLevelTable rows for this hero code; base stats and growth are unavailable.",
                "tiers": [],
                "promotion": [],
                "awakening_add_stats": [],
            }
        else:
            tiers = []
            for row in level_rows:
                stances = [row.get("CHARACTER_STANCE_01_INDEX"), row.get("CHARACTER_STANCE_02_INDEX")]
                stances = [s for s in stances if s not in (None, 0)]
                tiers.append({
                    "tier_type": row.get("TIER_TYPE"),
                    "stats": stat_block(row),
                    "growth": growth_block(row),
                    "stance_indexes": stances,
                    "source_offset": row.get("source_offset"),
                })
                stat_rows.append({
                    "hero_code": code,
                    "hero_name": hero.get("name") or "",
                    "character_index": row.get("CHARACTER_INDEX"),
                    "tier_type": row.get("TIER_TYPE"),
                    "source_offset": row.get("source_offset"),
                    **{key: row.get(key) for key, _ in STAT_FIELDS},
                    **{"LEVELUP_" + key: row.get("LEVELUP_" + key) for key, _ in STAT_FIELDS},
                })
            promotion = []
            for row in promotion_by_type.get(hero.get("character_type_basic")) or []:
                promotion.append({
                    "tier_type": row.get("TIER_TYPE"),
                    "character_type": row.get("CHARACTER_TYPE"),
                    "max_level": row.get("MAX_LEVEL"),
                    "require_character_piece_value": row.get("REQUIRE_CHARACTER_PIECE_VALUE"),
                    "money_type": row.get("MONEY_TYPE"),
                    "require_money": row.get("REQUIRE_MONEY"),
                    "acquired_family_exp": row.get("ACQUIRED_FAMILY_EXP"),
                    "awakening_add_stat_need_level": row.get("AWAKENING_ADD_STAT_NEED_LEVEL"),
                    "awakening_add_stat_group": row.get("AWAKENING_ADD_STAT_GROUP"),
                    "awakening_add_stat_level": row.get("AWAKENING_ADD_STAT_LEVEL"),
                    "source_offset": row.get("source_offset"),
                })
            awakening_group = next(
                (p.get("awakening_add_stat_group") for p in promotion if p.get("awakening_add_stat_group")),
                (hero.get("progression") or {}).get("awakening_group"),
            )
            awakening = []
            for row in awakening_by_group.get(awakening_group) or []:
                awakening.append({
                    "level": row.get("AWAKENING_ADD_STATES_LEVEL"),
                    "stats": stat_block(row),
                    "price_item_index": row.get("ADD_STAT_PRICE_ITEM_INDEX"),
                    "price_value": row.get("ADD_STAT_PRICE_VALUE"),
                    "need_character_card_value": row.get("NEED_CHARACTER_CARD_VALUE"),
                    "need_character_piece_value": row.get("NEED_CHARACTER_PIECE_VALUE"),
                    "source_offset": row.get("source_offset"),
                })
            hero_stats[code] = {
                "code": code,
                "name": hero.get("name") or "",
                "character_index": character_index,
                "has_stats": bool(tiers),
                "tiers": tiers,
                "promotion": promotion,
                "awakening_group": awakening_group,
                "awakening_add_stats": awakening,
            }

        # Collect active + passive skills (deduplicated by skill_index).
        for stance in hero.get("stances") or []:
            candidates = []
            for wrapper in stance.get("skills") or []:
                if isinstance(wrapper, dict) and wrapper.get("skill"):
                    candidates.append((wrapper["skill"], "active"))
            passive = stance.get("passive_skill")
            if isinstance(passive, dict) and passive.get("skill_index"):
                candidates.append((passive, "passive"))
            for skill, kind in candidates:
                sid = skill.get("skill_index")
                if sid is None:
                    continue
                key = str(sid)
                if key in skills:
                    existing = skills[key]
                    if existing.get("desc_template") != (skill.get("desc_en") or "") and (skill.get("desc_en") or ""):
                        skill_conflicts.append({
                            "skill_index": sid,
                            "field": "desc_en",
                            "existing": existing.get("desc_template"),
                            "other": skill.get("desc_en"),
                        })
                    if len(skill.get("levels") or []) > len(existing.get("levels") or []):
                        skills[key] = project_skill(skill, kind)
                    continue
                skills[key] = project_skill(skill, kind)

    skill_values_rows: list[dict] = []
    for key in sorted(skills, key=lambda k: int(k)):
        skill = skills[key]
        for lv in skill["levels"]:
            for ability in lv["abilities"]:
                skill_values_rows.append({
                    "skill_index": key,
                    "skill_code": skill["code"],
                    "skill_name": skill["name"],
                    "kind": skill["kind"],
                    "skill_level_index": lv["level"],
                    "require_character_level": lv["require_level"],
                    "spend_sp": lv["sp"],
                    "range": lv["range"],
                    "targets": lv["targets"],
                    "ability_slot": ability["slot"],
                    "ability_code": ability["code"],
                    "ability_type": ability["ability_type"],
                    "value_01": ability["values"][0],
                    "value_02": ability["values"][1],
                    "value_03": ability["values"][2],
                    "value_04": ability["values"][3],
                    "value_05": ability["values"][4],
                })

    # Counts / audit.
    active = [s for s in skills.values() if s["kind"] == "active"]
    passive = [s for s in skills.values() if s["kind"] == "passive"]
    tokens_total = 0
    tokens_resolved = 0
    tokens_unresolved = 0
    seconds_conversions = 0
    skills_with_desc = 0
    skills_readable = 0
    skills_with_unresolved = []
    for skill in skills.values():
        if skill["desc_template"]:
            skills_with_desc += 1
        if skill["readable"]:
            skills_readable += 1
        n_sub = len(skill["substitutions"])
        n_unres = len(skill["unresolved_tokens"])
        tokens_resolved += n_sub
        tokens_unresolved += n_unres
        tokens_total += n_sub + n_unres
        seconds_conversions += sum(1 for s in skill["substitutions"] if s["conversion"])
        if n_unres:
            skills_with_unresolved.append({
                "skill_index": skill["skill_index"],
                "code": skill["code"],
                "unresolved": skill["unresolved_tokens"],
            })

    level_rows_total = sum(len(s["levels"]) for s in skills.values())
    level_readable_texts = 0
    level_tokens_total = 0
    level_tokens_resolved = 0
    level_tokens_unresolved = 0
    level_seconds_conversions = 0
    level_unresolved_rows = 0
    level_unresolved_codes = set()
    for skill in skills.values():
        for lv in skill["levels"]:
            if lv.get("readable"):
                level_readable_texts += 1
            lv_subs = lv.get("substitutions") or []
            lv_unres = lv.get("unresolved_tokens") or []
            level_tokens_resolved += len(lv_subs)
            level_tokens_unresolved += len(lv_unres)
            level_tokens_total += len(lv_subs) + len(lv_unres)
            level_seconds_conversions += sum(1 for s in lv_subs if s.get("conversion"))
            if lv_unres:
                level_unresolved_rows += 1
                level_unresolved_codes.add(skill.get("code") or "")

    audit = {
        "schema": "k84.skill_readability.v1",
        "source": {
            "heroes": "data/research/k78_hero_pipeline/outputs/k78_heroes.json",
            "heroes_sha256": sha256_bytes(K78_HEROES.read_bytes()),
            "progression": "data/research/k78_hero_pipeline/outputs/k78_progression.json",
            "progression_sha256": sha256_bytes(K78_PROGRESSION.read_bytes()),
            "patch_table_sha256": sha256_bytes(raw),
        },
        "counts": {
            "skills_total": len(skills),
            "active_skills": len(active),
            "active_skills_with_desc_template": sum(1 for s in active if s["desc_template"]),
            "active_skills_missing_desc_template": sum(1 for s in active if not s["desc_template"]),
            "passive_skills": len(passive),
            "passive_skills_with_desc_template": sum(1 for s in passive if s["desc_template"]),
            "skills_with_desc_template": skills_with_desc,
            "skills_with_readable_desc": skills_readable,
            "skills_missing_desc_template": len(skills) - skills_with_desc,
            "placeholder_tokens_total": tokens_total,
            "placeholder_tokens_resolved": tokens_resolved,
            "placeholder_tokens_unresolved": tokens_unresolved,
            "milliseconds_to_seconds_conversions": seconds_conversions,
            "skills_with_unresolved_tokens": len(skills_with_unresolved),
            "skill_level_rows": level_rows_total,
            "skill_value_rows": len(skill_values_rows),
            "description_conflicts": len(skill_conflicts),
            "skill_levels_with_readable_desc": level_readable_texts,
            "skill_levels_missing_desc_template": level_rows_total - level_readable_texts,
            "level_placeholder_tokens_total": level_tokens_total,
            "level_placeholder_tokens_resolved": level_tokens_resolved,
            "level_placeholder_tokens_unresolved": level_tokens_unresolved,
            "level_milliseconds_to_seconds_conversions": level_seconds_conversions,
            "skill_levels_with_unresolved_tokens": level_unresolved_rows,
            "skills_with_unresolved_level_tokens": len(level_unresolved_codes),
        },
        "notes": [
            "Only active stance skills carry ABILITY_s_v placeholders; passive stance skills are plain text.",
            "Top-level readable, substitutions, unresolved_tokens and placeholder counts describe Lv 1. Each skill level row also carries readable, substitutions and unresolved_tokens rendered from the same local template with that level's ability values.",
            "ABILITY_s_v tokens are filled from the same skill level row: ability slot s, ability_type_value_0v.",
            "The only unit conversion is ms -> seconds for ABILITY_s_5 when the template text after the token says 'seconds' (10000 -> 10).",
            "Damage, chance and percentage scaling formulas are not applied; UI values are raw table values.",
            "Spawn/summon skills (SealSheaveGround_Spawn, Palude_Spawn) reference ability slots 2-4 that have no Lv1 ability rows; their template tokens stay raw and are listed in unresolved_token_examples.",
            "Spawn skills also put an ID-like spawn reference (>=1000000) in a NONE-coded slot; those template tokens stay raw instead of printing the ID as a damage value.",
            "Color tags (<color=#...>) are removed in readable text; inner text is kept.",
        ],
        "unresolved_token_examples": skills_with_unresolved[:10],
        "description_conflict_examples": skill_conflicts[:10],
    }

    validation = {
        "schema": "k84.validation.v1",
        "source": {
            "file": "PatchTable_latest.bin",
            "bytes": len(raw),
            "sha256": sha256_bytes(raw),
            "matches_reference_sha256": sha256_bytes(raw) == REFERENCE_SHA256 and len(raw) == REFERENCE_BYTES,
        },
        "checks": [],
    }

    def add_check(name: str, passed: bool, detail=None) -> None:
        item = {"name": name, "pass": bool(passed)}
        if detail is not None:
            item["detail"] = detail
        validation["checks"].append(item)

    retiff = hero_stats.get("RETIFF", {})
    deep = skills.get("3100100100", {})
    deep_lv6 = next((lv for lv in deep.get("levels") or [] if lv.get("level") == 6), {})
    deep_lv15 = next((lv for lv in deep.get("levels") or [] if lv.get("level") == 15), {})
    runa = next((s for s in skills.values() if s["code"] == "Guardian" and s["kind"] == "active"), None)
    irawan_entry = next((h for h in heroes if h.get("code") == "IRAWAN"), None)
    irawan_stats = hero_stats.get("IRAWAN", {})

    add_check("source_sha256_matches_reference", sha256_bytes(raw) == REFERENCE_SHA256 and len(raw) == REFERENCE_BYTES)
    add_check("k78_hero_count_149", len(heroes) == 149, len(heroes))
    with_stats = sum(1 for h in hero_stats.values() if h["has_stats"])
    add_check("heroes_with_stats_75", with_stats == 75, with_stats)
    add_check("heroes_without_stats_74", len(hero_gaps) == 74, len(hero_gaps))
    tier_count = sum(len(h["tiers"]) for h in hero_stats.values())
    add_check("hero_tier_rows_150", tier_count == 150, tier_count)
    global_levels = progression_doc.get("character_levels") or []
    add_check("global_character_level_rows_150", len(global_levels) == 150, len(global_levels))
    hero_indexes = {h.get("character_index") for h in heroes}
    unattached = sorted(i for i in levels_by_index if i not in hero_indexes)
    add_check("no_unattached_level_indexes", unattached == [], unattached)
    add_check("global_promotion_rows_6", len(progression_doc.get("promotion") or []) == 6,
              len(progression_doc.get("promotion") or []))
    add_check("global_awakening_rows_30", len(progression_doc.get("awakening_add_stats") or []) == 30,
              len(progression_doc.get("awakening_add_stats") or []))
    add_check("retiff_two_tiers", len(retiff.get("tiers") or []) == 2, len(retiff.get("tiers") or []))
    if retiff.get("tiers"):
        t0 = retiff["tiers"][0]
        add_check(
            "retiff_tier0_stats_match_k78",
            t0["stats"]["ATK"] == 8 and t0["stats"]["DEF"] == 35 and t0["stats"]["MHP"] == 223
            and t0["stats"]["MSP"] == 60 and t0["growth"]["MHP"] == 30 and t0["growth"]["MSP"] == 6
            and t0["stats"]["CRI"] == 61 and t0["stats"]["CRI_RES"] == 61,
            t0,
        )
    add_check("retiff_max_levels_60_80", [p["max_level"] for p in retiff.get("promotion") or []] == [60, 80],
              [p["max_level"] for p in retiff.get("promotion") or []])
    add_check("retiff_awakening_group_1_rows_10",
              retiff.get("awakening_group") == 1 and len(retiff.get("awakening_add_stats") or []) == 10,
              {"group": retiff.get("awakening_group"), "rows": len(retiff.get("awakening_add_stats") or [])})
    add_check("skills_total_1294", len(skills) == 1294, len(skills))
    add_check("active_skills_1028", len(active) == 1028, len(active))
    add_check("passive_skills_266", len(passive) == 266, len(passive))
    add_check("passive_skills_with_desc_220", audit["counts"]["passive_skills_with_desc_template"] == 220,
              audit["counts"]["passive_skills_with_desc_template"])
    add_check("skill_level_rows_15686", audit["counts"]["skill_level_rows"] == 15686,
              audit["counts"]["skill_level_rows"])
    add_check("active_skills_with_desc_816", audit["counts"]["active_skills_with_desc_template"] == 816,
              audit["counts"]["active_skills_with_desc_template"])
    add_check("skills_with_desc_template_1036", skills_with_desc == 1036, skills_with_desc)
    add_check("placeholder_tokens_1325", tokens_total == 1325, tokens_total)
    add_check("placeholder_tokens_resolved_1309", tokens_resolved == 1309, tokens_resolved)
    unresolved_expected_codes = {
        "TornadoHolding_Spawn", "FlameGround_Spawn", "NaturalDisaster_Spawn",
        "SealSheaveGround_Spawn", "BlizzardSweeper_Spawn", "Palude_Spawn",
        "NapalmStrike_Spawn",
    }
    add_check("placeholder_tokens_unresolved_16_in_9_skills",
              tokens_unresolved == 16 and len(skills_with_unresolved) == 9
              and {x["code"] for x in skills_with_unresolved} == unresolved_expected_codes,
              {"unresolved": tokens_unresolved, "skills": [x["code"] for x in skills_with_unresolved]})
    add_check("seconds_conversions_209", seconds_conversions == 209, seconds_conversions)
    add_check("skill_levels_with_readable_12460", level_readable_texts == 12460, level_readable_texts)
    add_check("level_placeholder_tokens_19875", level_tokens_total == 19875, level_tokens_total)
    add_check("level_placeholder_tokens_resolved_19635", level_tokens_resolved == 19635, level_tokens_resolved)
    add_check(
        "level_placeholder_tokens_unresolved_240_in_135_levels",
        level_tokens_unresolved == 240 and level_unresolved_rows == 135
        and level_unresolved_codes == unresolved_expected_codes,
        {"unresolved": level_tokens_unresolved, "levels": level_unresolved_rows,
         "skills": sorted(level_unresolved_codes)},
    )
    spawn_bad = [
        skill["code"] for skill in skills.values()
        if any(
            s.get("ability_code") == "NONE" and isinstance(s.get("raw"), (int, float)) and s.get("raw") >= SPAWN_REFERENCE_ID_MIN
            for s in skill.get("substitutions") or []
        )
    ]
    add_check("spawn_reference_ids_not_substituted", spawn_bad == [], spawn_bad)
    add_check("level_seconds_conversions_3135", level_seconds_conversions == 3135, level_seconds_conversions)
    add_check(
        "deep_straight_level_readable",
        "234" in (deep_lv6.get("readable") or "") and "10 seconds" in (deep_lv6.get("readable") or "")
        and "ABILITY_" not in (deep_lv6.get("readable") or "")
        and "358" in (deep_lv15.get("readable") or ""),
        {"lv6": deep_lv6.get("readable"), "lv15": deep_lv15.get("readable")},
    )
    add_check("deep_straight_readable",
              bool(deep) and "185" in (deep.get("readable") or "")
              and "10 seconds" in (deep.get("readable") or "")
              and "ABILITY_" not in (deep.get("readable") or "")
              and any(s["conversion"] == "milliseconds_to_seconds" and s["raw"] == 10000 for s in deep.get("substitutions") or []),
              deep.get("readable"))
    add_check("guardian_readable_raw_values",
              bool(runa) and all(v in (runa.get("readable") or "") for v in ("200", "10", "3", "30 seconds")),
              runa.get("readable") if runa else "Guardian skill not found")
    add_check("irawan_has_stats", bool(irawan_entry) and irawan_stats.get("has_stats") is True,
              {"hero_found": bool(irawan_entry), "has_stats": irawan_stats.get("has_stats")})
    add_check("all_described_active_skills_readable",
              all(bool(s["readable"]) for s in active if s["desc_template"]),
              len([s for s in active if s["desc_template"] and not s["readable"]]))
    add_check("all_described_passive_skills_readable",
              all(bool(s["readable"]) for s in passive if s["desc_template"]),
              len([s for s in passive if s["desc_template"] and not s["readable"]]))
    upgrade_rows = progression_doc.get("skill_upgrade_costs") or []
    upgrade_pieces = {row["level"]: row["hero_pieces"] for row in skill_upgrade_costs}
    hero_pieces_to_max = sum(pieces for level, pieces in upgrade_pieces.items() if level >= 2)
    add_check(
        "skill_upgrade_cost_table_60_rows_15_levels",
        len(upgrade_rows) == 60 and [row["level"] for row in skill_upgrade_costs] == list(range(1, 16))
        and all(len(row["require_character_levels"]) == 4 for row in skill_upgrade_costs),
        {"raw_rows": len(upgrade_rows), "levels": len(skill_upgrade_costs),
         "gates_per_level": [len(row["require_character_levels"]) for row in skill_upgrade_costs]},
    )
    add_check(
        "skill_upgrade_hero_pieces_start_at_level_6_23_to_max",
        all(upgrade_pieces.get(level) == 0 for level in range(1, 6))
        and upgrade_pieces.get(6) == 1 and upgrade_pieces.get(15) == 5
        and hero_pieces_to_max == 23
        and all(skill.get("level_count") == 15 for skill in active)
        and all(skill.get("level_count") == 1 for skill in passive),
        {"pieces_by_level": upgrade_pieces, "hero_pieces_to_max": hero_pieces_to_max},
    )
    validation["all_checks_pass"] = all(c["pass"] for c in validation["checks"])
    validation["counts"] = audit["counts"]

    full = {
        "schema": "k84.hero_details.v1",
        "source": {
            "file": "PatchTable_latest.bin",
            "bytes": len(raw),
            "sha256": sha256_bytes(raw),
            "matches_reference_sha256": sha256_bytes(raw) == REFERENCE_SHA256,
            "k78_heroes_sha256": sha256_bytes(K78_HEROES.read_bytes()),
            "k78_progression_sha256": sha256_bytes(K78_PROGRESSION.read_bytes()),
        },
        "stat_fields": [{"key": key, "label": label, "growth_key": "LEVELUP_" + key} for key, label in STAT_FIELDS],
        "notes": [
            "Base stats and growth are copied from K78 global progression rows (cCharacterLevelTable) joined by CHARACTER_INDEX. The global table has 150 rows (75 indexes x 2 tiers); all 75 basic-row roster heroes map to 150 rows, and no unattached character index remains (HELLGATEHUNTER uses 1014400100).",
            "Promotion rows join cCharacterPromotionTable by CHARACTER_TYPE (tier 0 max level 60, tier 1 max level 80). Awakening rows join cCharacterAwakeningAddStatTable by AWAKENING_ADD_STAT_GROUP (10 levels per group).",
            "Readable skill text uses raw ability values; only ms -> seconds is converted when the template says 'seconds'.",
            "Top-level readable text and substitutions use Lv 1 values. Every skill level row also carries readable, substitutions and unresolved_tokens rendered from the same local template with that level's raw ability values; no damage or percent formula is applied.",
            "Missing means absent from the local tables for this build; it does not prove the game has no such row.",
            "Skill upgrade costs come from the local K78 cSkillUpgradeTable (60 rows: 15 SKILL_LEVEL_INDEX values x 4 REQUIRE_CHARACTER_LEVEL gates; the 4 rows at each index carry identical costs). hero_pieces is the raw REQUIRE_CHARACTER_PIECE_VALUE: 0 for levels 1-5, then 1,1,1,1,2,2,3,3,4,5 for levels 6-15. Maxing one 15-level active skill from Lv 1 needs 23 hero pieces; all 266 passive skills have 1 level and need 0. Item and money costs are kept raw and are not shown as hero-piece values.",
        ],
        "counts": {
            "heroes_total": len(heroes),
            "heroes_with_stats": with_stats,
            "heroes_missing_stats": len(hero_gaps),
            "hero_tier_rows": tier_count,
            "hero_promotion_rows": sum(len(h["promotion"]) for h in hero_stats.values()),
            "hero_awakening_rows": sum(len(h["awakening_add_stats"]) for h in hero_stats.values()),
            "global_character_level_rows": len(global_levels),
            "global_promotion_rows": len(progression_doc.get("promotion") or []),
            "global_awakening_rows": len(progression_doc.get("awakening_add_stats") or []),
            "skill_upgrade_cost_levels": len(skill_upgrade_costs),
            "hero_pieces_to_max_active_skill": hero_pieces_to_max,
            "unattached_level_character_indexes": unattached,
            **audit["counts"],
        },
        "hero_stats": hero_stats,
        "hero_gaps": hero_gaps,
        "skill_upgrade_costs": skill_upgrade_costs,
        "skills": {key: skills[key] for key in sorted(skills, key=lambda k: int(k))},
        "readability_audit": audit["counts"],
        "validation": {"all_checks_pass": validation["all_checks_pass"], "checks": validation["checks"]},
    }
    return full, audit, validation, {"stat_rows": stat_rows, "skill_values": skill_values_rows}


def main() -> int:
    global K78_HEROES, K78_PROGRESSION
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--k78-dir", type=Path, default=K78_DIR,
                        help="Folder that contains k78_heroes.json and k78_progression.json")
    parser.add_argument(
        "--allow-content-drift", action="store_true",
        help="Keep exit code 0 when only legacy snapshot checks fail (updater use).",
    )
    args = parser.parse_args()
    K78_HEROES = args.k78_dir / "k78_heroes.json"
    K78_PROGRESSION = args.k78_dir / "k78_progression.json"

    raw = args.input.read_bytes()
    full, audit, validation, csv_data = build_payload(raw)
    out = args.out_dir
    write_json(out / "k84_hero_details.json", full)
    write_json(out / "k84_skill_readability_audit.json", audit)
    write_json(out / "k84_validation.json", validation)
    write_csv(
        out / "k84_hero_stats.csv",
        ["hero_code", "hero_name", "character_index", "tier_type", "source_offset"]
        + [key for key, _ in STAT_FIELDS]
        + ["LEVELUP_" + key for key, _ in STAT_FIELDS],
        csv_data["stat_rows"],
    )
    write_csv(
        out / "k84_skill_values.csv",
        ["skill_index", "skill_code", "skill_name", "kind", "skill_level_index",
         "require_character_level", "spend_sp", "range", "targets", "ability_slot",
         "ability_code", "ability_type", "value_01", "value_02", "value_03",
         "value_04", "value_05"],
        csv_data["skill_values"],
    )
    print(json.dumps(full["counts"], indent=2))
    if not validation["all_checks_pass"]:
        failed = [c["name"] for c in validation["checks"] if not c["pass"]]
        message = "K84 validation failed: " + ", ".join(failed)
        if args.allow_content_drift:
            print("WARNING (content drift allowed): " + message, file=sys.stderr)
        else:
            raise SystemExit(message)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
