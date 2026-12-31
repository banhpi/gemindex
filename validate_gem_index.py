"""Validate the populated GEM Index exports without requiring complete datasets.

The validator is intentionally tolerant of partial exports.  Missing domain rows
produce NOT_TESTABLE checks; malformed populated rows produce failures.

Usage:
    python validate_gem_index.py
    python validate_gem_index.py --output data/validation_report.json
"""

from __future__ import annotations

import argparse
import csv
import json
import re
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable


ROOT = Path(__file__).resolve().parent
DEFAULT_OUTPUT = ROOT / "data" / "validation_report.json"
WORLD_KEY_RE = re.compile(r"^WORLD_[A-Z0-9_]+$")
MAP_ID_RE = re.compile(r"^map::WORLD_[A-Z0-9_]+$")


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(value, handle, indent=2, ensure_ascii=False)
        handle.write("\n")


def records(value: Any, key: str | None = None) -> list[dict[str, Any]]:
    if isinstance(value, list):
        return [row for row in value if isinstance(row, dict)]
    if key and isinstance(value, dict) and isinstance(value.get(key), list):
        return records(value[key])
    return []


def json_shape(path: Path, collection_keys: Iterable[str]) -> dict[str, Any]:
    value = load_json(path)
    collections: dict[str, int] = {}
    for key in collection_keys:
        candidate = value.get(key) if isinstance(value, dict) else None
        if isinstance(candidate, list):
            collections[key] = len(candidate)
    return {"path": str(path.relative_to(ROOT)), "format": "JSON", "collections": collections}


def identifier_value(row: dict[str, Any], aliases: tuple[str, ...]) -> Any:
    for alias in aliases:
        if alias in row:
            return row[alias]
    return None


def canonical_id(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


def id_check(
    name: str,
    rows: list[dict[str, Any]],
    aliases: tuple[str, ...],
    *,
    required: bool = True,
    validator: Any = canonical_id,
) -> dict[str, Any]:
    if not rows:
        return {"name": name, "status": "NOT_TESTABLE", "reason": "No populated rows supplied."}

    missing = 0
    malformed: list[Any] = []
    by_id: dict[Any, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        raw = identifier_value(row, aliases)
        if raw is None or raw == "":
            missing += 1
            continue
        value = validator(raw)
        if value is None or (required and isinstance(value, int) and value <= 0):
            malformed.append(raw)
            continue
        by_id[value].append(row)

    duplicate_ids = [key for key, grouped in by_id.items() if len(grouped) > 1]
    conflicting_ids = []
    for key in duplicate_ids:
        projections = {
            json.dumps(row, sort_keys=True, ensure_ascii=False)
            for row in by_id[key]
        }
        if len(projections) > 1:
            conflicting_ids.append(key)

    status = "PASS"
    if missing or malformed or duplicate_ids or conflicting_ids:
        status = "FAIL"
    return {
        "name": name,
        "status": status,
        "rows": len(rows),
        "missing": missing,
        "malformed": malformed[:20],
        "duplicate_ids": duplicate_ids[:100],
        "conflicting_ids": conflicting_ids[:100],
    }


def composite_check(name: str, rows: list[dict[str, Any]], fields: tuple[str, ...]) -> dict[str, Any]:
    if not rows:
        return {"name": name, "status": "NOT_TESTABLE", "reason": "No populated rows supplied."}
    if not any(any(row.get(field) not in (None, "") for field in fields) for row in rows):
        return {
            "name": name,
            "status": "NOT_TESTABLE",
            "reason": "Composite-key fields exist in the schema but all supplied values are null or empty.",
            "fields": list(fields),
        }
    missing = [index for index, row in enumerate(rows) if any(row.get(field) in (None, "") for field in fields)]
    keys: dict[tuple[Any, ...], int] = defaultdict(int)
    for row in rows:
        key = tuple(row.get(field) for field in fields)
        if all(value not in (None, "") for value in key):
            keys[key] += 1
    duplicates = [list(key) for key, count in keys.items() if count > 1]
    return {
        "name": name,
        "status": "FAIL" if missing or duplicates else "PASS",
        "fields": list(fields),
        "missing_component_rows": missing[:100],
        "duplicate_keys": duplicates[:100],
    }


def relation_check(name: str, status: str, **details: Any) -> dict[str, Any]:
    return {"name": name, "status": status, **details}


def load_k83_bundle() -> dict[str, Any]:
    base = ROOT / "data" / "research" / "k83_monster_profiles_pipeline" / "outputs"
    profiles_path = base / "k83_monster_profiles.json"
    item_path = base / "k83_item_audit.json"
    equipment_path = base / "k83_equipment_audit.json"
    profiles = load_json(profiles_path) if profiles_path.exists() else {}
    item_audit = load_json(item_path) if item_path.exists() else {}
    equipment = load_json(equipment_path) if equipment_path.exists() else {}
    return {
        "profiles": profiles,
        "profile_rows": list((profiles.get("profiles") or {}).values()) if isinstance(profiles, dict) else [],
        "item_audit": item_audit,
        "item_rows": list((item_audit.get("items") or {}).values()) if isinstance(item_audit, dict) else [],
        "equipment": equipment,
        "missing_equipment": list(equipment.get("missing_equipment") or []) if isinstance(equipment, dict) else [],
    }


def load_k84_bundle() -> dict[str, Any]:
    base = ROOT / "data" / "research" / "k84_hero_details_pipeline" / "outputs"
    full_path = base / "k84_hero_details.json"
    validation_path = base / "k84_validation.json"
    full = load_json(full_path) if full_path.exists() else {}
    validation = load_json(validation_path) if validation_path.exists() else {}
    hero_stats = full.get("hero_stats") if isinstance(full.get("hero_stats"), dict) else {}
    skills = full.get("skills") if isinstance(full.get("skills"), dict) else {}
    return {
        "full": full,
        "hero_stats": hero_stats,
        "skills": skills,
        "validation": validation,
        "counts": full.get("counts") or {},
    }


def load_k85_bundle() -> dict[str, Any]:
    base = ROOT / "data" / "research" / "k85_enhancement_pipeline" / "outputs"
    full_path = base / "k85_enhancement.json"
    validation_path = base / "k85_validation.json"
    full = load_json(full_path) if full_path.exists() else {}
    validation = load_json(validation_path) if validation_path.exists() else {}
    ladders = full.get("ladders") if isinstance(full.get("ladders"), dict) else {}
    upgrades = full.get("upgrades") if isinstance(full.get("upgrades"), list) else []
    pro_rates = full.get("pro_rates") if isinstance(full.get("pro_rates"), dict) else {}
    gaps = full.get("gaps") if isinstance(full.get("gaps"), dict) else {}
    return {
        "full": full,
        "ladders": ladders,
        "upgrades": upgrades,
        "pro_rates": pro_rates,
        "gaps": gaps,
        "validation": validation,
        "counts": full.get("counts") or {},
    }


def load_k87_bundle() -> dict[str, Any]:
    base = ROOT / "data" / "research" / "k87_farm_finder_pipeline" / "outputs"
    full_path = base / "k87_farm_finder.json"
    validation_path = base / "k87_validation.json"
    full = load_json(full_path) if full_path.exists() else {}
    validation = load_json(validation_path) if validation_path.exists() else {}
    return {
        "full": full,
        "rows": full.get("rows") if isinstance(full.get("rows"), list) else [],
        "counts": full.get("counts") or {},
        "validation": validation,
    }


def load_k88_bundle() -> dict[str, Any]:
    base = ROOT / "data" / "research" / "k88_field_bosses_pipeline" / "outputs"
    full_path = base / "k88_field_bosses.json"
    validation_path = base / "k88_validation.json"
    full = load_json(full_path) if full_path.exists() else {}
    validation = load_json(validation_path) if validation_path.exists() else {}
    return {
        "full": full,
        "bosses": full.get("bosses") if isinstance(full.get("bosses"), list) else [],
        "immunity": full.get("immunity") or {},
        "counts": full.get("counts") or {},
        "validation": validation,
    }


def load_k89_bundle() -> dict[str, Any]:
    base = ROOT / "data" / "research" / "k89_crafted_items_pipeline" / "outputs"
    full_path = base / "k89_crafted_items.json"
    gap_path = base / "k89_equipment_gap_audit.json"
    validation_path = base / "k89_validation.json"
    full = load_json(full_path) if full_path.exists() else {}
    gap = load_json(gap_path) if gap_path.exists() else {}
    validation = load_json(validation_path) if validation_path.exists() else {}
    return {
        "full": full,
        "gap": gap,
        "items": full.get("items") if isinstance(full.get("items"), dict) else {},
        "gap_items": gap.get("items") if isinstance(gap.get("items"), dict) else {},
        "counts": full.get("counts") or {},
        "gap_counts": gap.get("counts") or {},
        "validation": validation,
    }


def build_inventory(data: dict[str, Any], entities: dict[str, Any], guide: dict[str, Any], exact: dict[str, Any], k83: dict[str, Any] | None = None, k84: dict[str, Any] | None = None, k85: dict[str, Any] | None = None, k87: dict[str, Any] | None = None, k88: dict[str, Any] | None = None, k89: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    loot_path = ROOT / "data" / "gem_loot_finder.json"
    csv_path = ROOT / "GEM_monster_drops(Monster drops).csv"
    # The maintained workbook/CSV exports are Windows-authored and may contain
    # cp1252 punctuation in names.  Replacement keeps inventory validation from
    # failing before any row-level checks run.
    with csv_path.open("r", encoding="cp1252", errors="replace", newline="") as handle:
        drop_csv_count = sum(1 for _ in csv.DictReader(handle))
    k81_path = ROOT / "data" / "research" / "k81_equipment_sets_pipeline" / "outputs" / "k81_equipment_sets.json"
    k81_sets = records(load_json(k81_path), "sets") if k81_path.exists() else []
    k82_path = ROOT / "data" / "research" / "k82_equipment_base_stats_pipeline" / "outputs" / "k82_equipment_base_stats.json"
    k82_rows = records(load_json(k82_path), "rows") if k82_path.exists() else []
    k83 = k83 if k83 is not None else load_k83_bundle()
    k84 = k84 if k84 is not None else load_k84_bundle()
    k85 = k85 if k85 is not None else load_k85_bundle()
    k87 = k87 if k87 is not None else load_k87_bundle()
    k88 = k88 if k88 is not None else load_k88_bundle()
    k89 = k89 if k89 is not None else load_k89_bundle()
    k84_counts = k84.get("counts") or {}
    k85_counts = k85.get("counts") or {}
    k87_counts = k87.get("counts") or {}
    k88_counts = k88.get("counts") or {}
    k89_counts = k89.get("counts") or {}
    k89_gap_counts = k89.get("gap_counts") or {}
    k83_profiles = k83["profiles"]
    k83_profile_rows = k83["profile_rows"]
    k83_item_audit = k83["item_audit"]
    k83_item_rows = k83["item_rows"]
    k83_equipment = k83["equipment"]
    k83_missing_equipment = k83["missing_equipment"]
    k78_path = ROOT / "data" / "research" / "k78_hero_pipeline" / "outputs" / "k78_heroes.json"
    k78_heroes = records(load_json(k78_path), "heroes") if k78_path.exists() else []
    k78_stances = [st for hero in k78_heroes for st in (hero.get("stances") or []) if isinstance(st, dict)]
    k78_slots = [slot for st in k78_stances for slot in (st.get("skills") or []) if isinstance(slot, dict)]
    k79_path = ROOT / "data" / "research" / "k78_crafting_pipeline" / "web" / "k78_crafting_web.json"
    k79_web = load_json(k79_path) if k79_path.exists() else {}
    k79_recipes = records(k79_web, "recipes") if isinstance(k79_web, dict) else []
    k79_items = k79_web.get("items") if isinstance(k79_web, dict) and isinstance(k79_web.get("items"), dict) else {}
    return [
        {
            "domain": "Items",
            "path": "data/gem_loot_finder.json",
            "format": "JSON",
            "record_count": len(records(data, "items")),
            "primary_identifier": "id (export alias for ITEM_INDEX)",
            "relation_fields": ["drops_from", "set_index", "set_key", "is_codex_piece"],
            "data_class": "populated plus schema-only stat fields; equipment set membership in K81 and base stats in K82 datasets",
            "limitations": [
                "gem_loot_finder.json stat/set placeholders remain null",
                "K81 holds 28 sets / 225 member item rows; K82 holds base stats for all 1,350 cItemEquipTable rows (376 match dataset item IDs)",
            ],
        },
        {
            "domain": "Monsters",
            "path": "data/gem_loot_finder.json",
            "format": "JSON",
            "record_count": len(records(data, "monsters")),
            "primary_identifier": "id (MONSTER_INDEX)",
            "relation_fields": ["drops", "drop_rates", "verified_map_locations"],
            "data_class": "populated and derived projections",
            "limitations": ["different project projections have different counts"],
        },
        {
            "domain": "Drops",
            "path": "GEM_monster_drops(Monster drops).csv",
            "format": "CSV",
            "record_count": drop_csv_count,
            "primary_identifier": "Monster ID + Item ID relation",
            "relation_fields": ["Monster ID", "Item ID", "Drop rate %", "Grade"],
            "data_class": "populated authoritative project input",
            "limitations": ["not a native cDropTable row export"],
        },
        {
            "domain": "Maps",
            "path": "data/gem_loot_finder.json",
            "format": "JSON",
            "record_count": len(records(data, "maps")),
            "primary_identifier": "world_key / id",
            "relation_fields": ["world_key", "monsters", "verified_monsters", "monster_count"],
            "data_class": "populated metadata plus manually verified subset",
            "limitations": ["109 verified monster-map links; full spawn rows unavailable"],
        },
        {
            "domain": "Characters",
            "path": "data/research/k78_hero_pipeline/outputs/k78_heroes.json",
            "format": "JSON (K78 local extraction)",
            "record_count": len(k78_heroes),
            "primary_identifier": "CHARACTER_CODE (unique); CHARACTER_INDEX shared by variants",
            "relation_fields": ["character_index", "stances.stance_index", "basic_status"],
            "data_class": "populated local extraction (K78)",
            "limitations": [
                "149 roster hero codes across 116 variant groups",
                "74 heroes have no CHARACTER_INDEX/basic row; 10 have no local stance rows",
            ],
        },
        {
            "domain": "Stances",
            "path": "data/research/k78_hero_pipeline/outputs/k78_heroes.json",
            "format": "JSON (K78 local extraction)",
            "record_count": len(k78_stances),
            "primary_identifier": "STANCE_INDEX",
            "relation_fields": ["stance_index", "skills.skill_index", "basic_status", "icon_assetkey"],
            "data_class": "populated local extraction (K78)",
            "limitations": [
                "266 stances; 45 missing stance descriptions; 44 missing stance names",
                "45 have no local stance icon PNG; 189 have no raw resource row (separate gaps)",
            ],
        },
        {
            "domain": "Skills",
            "path": "data/research/k78_hero_pipeline/outputs/k78_heroes.json",
            "format": "JSON (K78 local extraction)",
            "record_count": len(k78_slots),
            "primary_identifier": "skill_index within active skill slots",
            "relation_fields": ["skill_index", "levels[].abilities", "passive_skill"],
            "data_class": "populated local extraction (K78)",
            "limitations": [
                "1,028 active skill slots across 266 stances; 176 missing active skill names",
                "Raw ability strings are exported; separate ability-value tables are not joined here",
            ],
        },
        {
            "domain": "Crafting",
            "path": "data/research/k78_crafting_pipeline/web/k78_crafting_web.json",
            "format": "JSON (K78/K79 local extraction)",
            "record_count": len(k79_recipes),
            "primary_identifier": "craft_index",
            "relation_fields": ["outputs.item_id", "materials.item_ids"],
            "data_class": "populated local extraction (K79)",
            "limitations": [
                f"{len(k79_items)} crafted item metadata rows",
                "Only 154 recipes are exposed; item metadata coverage is separate from gem_loot_finder.json",
            ],
        },
        {
            "domain": "Sets",
            "path": "data/research/k81_equipment_sets_pipeline/outputs/k81_equipment_sets.json",
            "format": "JSON (decoded from PatchTable_latest.bin)",
            "record_count": len(k81_sets),
            "primary_identifier": "SET_INDEX (cItemEquipTable SET_INDEX -> cItemSetEffectTable SET_INDEX, SET_KEY)",
            "relation_fields": ["set_index", "bonus_keys", "pieces.item_ids", "bonuses.effects.ability_type"],
            "data_class": "populated local PatchTable extraction (K81)",
            "limitations": [
                "set labels are derived from member item names (no official set-name field)",
                "16 set-effect IDs have no cItemEquipTable member row",
                "5 sets have tiers above their unique piece count",
                "Per-item refine/enchant/exclusive rows remain unextracted; base stats are in K82",
            ],
        },
        {
            "domain": "Equipment Base Stats",
            "path": "data/research/k82_equipment_base_stats_pipeline/outputs/k82_equipment_base_stats.json",
            "format": "JSON (decoded from PatchTable_latest.bin)",
            "record_count": len(k82_rows),
            "primary_identifier": "ITEM_INDEX (cItemEquipTable row, stride 208)",
            "relation_fields": ["set_index", "main_stat.ability_type", "minor_stats[].slot/ability_type", "base_stat_lines"],
            "data_class": "populated local PatchTable extraction (K82)",
            "limitations": [
                "1328 named / 22 unnamed equipment rows; all 113 K81 set pieces have base stats",
                "5 set pieces have different stats on paired +5000 variants; UI shows each variant",
                "Random minor count is 0 for all 1350 rows; all minor ranges are fixed (min == max)",
                "Enchant/refine/exclusive/skill links are raw fields, not base stats",
            ],
        },
        {
            "domain": "Monster Profiles",
            "path": "data/research/k83_monster_profiles_pipeline/outputs/k83_monster_profiles.json",
            "format": "JSON (decoded from PatchTable_latest.bin)",
            "record_count": len(k83_profile_rows),
            "primary_identifier": "MONSTER_INDEX (cMonsterBasicTable row)",
            "relation_fields": ["behaviour.ai_common_index", "grade", "attack_type", "stats", "description_status"],
            "data_class": "populated local PatchTable extraction (K83)",
            "limitations": [
                "1,298 native rows; 1,204/1,303 dataset monsters have a profile and 99 have no local cMonsterBasicTable row",
                "Dedicated lore descriptions are linked for 20 native boss rows; other rows have no separate description text",
                "Behaviour uses local cAICommonTable.AGGRESSIVE_TYPE (618 Aggressive / 680 Non-aggressive); third-party wiki labels can differ",
            ],
        },
        {
            "domain": "Item Descriptions",
            "path": "data/research/k83_monster_profiles_pipeline/outputs/k83_item_audit.json",
            "format": "JSON (decoded from PatchTable_latest.bin)",
            "record_count": len(k83_item_rows),
            "primary_identifier": "item id (dataset) joined to cItemBasicTable base",
            "relation_fields": ["name_key", "desc_key", "description_status"],
            "data_class": "populated local PatchTable extraction + coverage audit (K83)",
            "limitations": [
                "760/1,105 dataset items have a cItemBasicTable row; 345 do not",
                "375/1,105 dataset items have an English ITEM_DESC description; 300 use a name key and 85 have no English text",
            ],
        },
        {
            "domain": "Equipment Audit",
            "path": "data/research/k83_monster_profiles_pipeline/outputs/k83_equipment_audit.json",
            "format": "JSON (K82 join + K83 coverage audit)",
            "record_count": len(k83_missing_equipment),
            "primary_identifier": "item id / missing equipment list",
            "relation_fields": ["k82_equipment_base_stats_web.rows_by_item_id", "description_status"],
            "data_class": "coverage audit of local K82/K83 extractions (K83)",
            "limitations": [
                "376/502 dataset equipment items have a K82 base-stat row; 126 have no cItemEquipTable row",
                "324/502 dataset equipment items have an English description; 52 have a description key without English text; 126 have no item table row",
                "All 502 dataset equipment legacy stat fields are null; K82 has 1,350 rows, 22 unnamed, 974 not in the dataset",
            ],
        },
        {
            "domain": "Hero Details (K84)",
            "path": "data/research/k84_hero_details_pipeline/outputs/k84_hero_details.json",
            "format": "JSON (decoded from PatchTable_latest.bin + K78 progression join)",
            "record_count": len(k84.get("hero_stats") or {}),
            "primary_identifier": "CHARACTER_CODE / CHARACTER_INDEX + tier, SKILL_INDEX for skills",
            "relation_fields": ["tiers[].stats", "tiers[].growth", "promotion[]", "awakening_add_stats[]", "skills[].substitutions", "skills[].unresolved_tokens"],
            "data_class": "populated local extraction + readability conversion (K84)",
            "limitations": [
                f"{k84_counts.get('heroes_with_stats', 0)} heroes have cCharacterLevelTable tiers; {k84_counts.get('heroes_missing_stats', 0)} have no local stat row and stay empty",
                f"{k84_counts.get('skills_with_readable_desc', 0)} of {k84_counts.get('skills_total', 0)} skills have readable text; {k84_counts.get('skills_missing_desc_template', 0)} have no English template",
                f"{k84_counts.get('placeholder_tokens_unresolved', 0)} template placeholders in {k84_counts.get('skills_with_unresolved_tokens', 0)} spawn skills stay raw",
                f"Per-level readable text exists for {k84_counts.get('skill_levels_with_readable_desc', 0)} of {k84_counts.get('skill_level_rows', 0)} skill level rows; {k84_counts.get('level_placeholder_tokens_unresolved', 0)} placeholders stay raw across {k84_counts.get('skill_levels_with_unresolved_tokens', 0)} levels",
                "Only verified conversion is ms to seconds when the template says seconds; no damage or percent formulas",
            ],
        },
        {
            "domain": "Enhancement (K85)",
            "path": "data/research/k85_enhancement_pipeline/outputs/k85_enhancement.json",
            "format": "JSON (decoded from PatchTable_latest.bin + K82 link)",
            "record_count": len(k85.get("ladders") or {}),
            "primary_identifier": "REIN_INDEX ladder + step 1..15; UPGRADE_INDEX for artifact upgrades",
            "relation_fields": ["ladders[].steps[].main/bonuses/outputs", "pro_rates", "upgrades[].materials/requirement/price/result", "item_to_ladder"],
            "data_class": "populated local PatchTable extraction (K85)",
            "limitations": [
                f"{k85_counts.get('cReinTable_ladders', 0)} ladders x 15 steps = {k85_counts.get('cReinTable_rows', 0)} rows; {k85_counts.get('linked_ladders', 0)} linked to K82 rows, {k85_counts.get('unattached_ladders', 0)} unattached",
                f"{k85_counts.get('cUpgradeTable_rows', 0)} cUpgradeTable rows are artifact upgrade recipes, not regular gear enhancement steps",
                f"{k85_counts.get('missing_ability_indexes', 0)} cReinAbilityTable ability indexes are missing from the local table; {k85_counts.get('k82_rows_with_exclusive_select_index', 0)} K82 rows link to {k85_counts.get('k82_exclusive_selects_linked', 0)} exclusive selects ({k85_counts.get('cExclusiveOptionTable_rows', 0)} options, fixed-option slot use not claimed)",
                f"{k85_counts.get('cUpgrade_item_ids_missing_item_table', 0)} upgrade item IDs have no cItemBasicTable row; rate percent = raw units / 10,000 is INFERRED (raw units kept)",
            ],
        },
        {
            "domain": "Farm Finder (K87)",
            "path": "data/research/k87_farm_finder_pipeline/outputs/k87_farm_finder.json",
            "format": "JSON (derived from local K83 profiles + K77 spawn regions + dataset drops)",
            "record_count": len(k87.get("rows") or []),
            "primary_identifier": "monster id + level window",
            "relation_fields": ["rows[].max_hp", "rows[].exp", "rows[].exp_per_hp", "rows[].maps", "rows[].drops"],
            "data_class": "local derived ranking (base EXP / max HP only)",
            "limitations": [
                f"{k87_counts.get('eligible_ranked', 0)} of {k87_counts.get('dataset_normal_monsters', 0)} dataset Normal monsters have EXP > 0 and max HP > 0; {k87_counts.get('exp_zero_excluded', 0)} have EXP 0 and are excluded",
                f"{k87_counts.get('eligible_with_native_map', 0)} ranked rows have a native K77 map row; {k87_counts.get('eligible_without_native_map', 0)} have none",
                "Spawn density, respawn speed, travel time and EXP buffs are not included",
            ],
        },
        {
            "domain": "Field Bosses + Immunity Decode (K88)",
            "path": "data/research/k88_field_bosses_pipeline/outputs/k88_field_bosses.json",
            "format": "JSON (local K83 profiles + K77 maps + dataset loot + local enum source)",
            "record_count": len(k88.get("bosses") or []),
            "primary_identifier": "monster id (grade Field Boss)",
            "relation_fields": ["bosses[].maps", "bosses[].loot", "bosses[].stats", "bosses[].immunity"],
            "data_class": "populated local extraction + derived decode",
            "limitations": [
                f"{k88_counts.get('field_bosses', 0)} Field Bosses, {k88_counts.get('map_entries', 0)} native map entries, {k88_counts.get('total_spawn_points', 0)} spawn points",
                "Immunity enum bits are VERIFIED; reading a set bit as immunity is INFERRED (AI methods are stubs)",
                "No timer, respawn time or schedule field is included",
                "AGGRESSIVE_TYPE stays a local AI-flag label; in-game aggression is not verified",
            ],
        },
        {
            "domain": "Crafted Items + Equipment Gap Audit (K89)",
            "path": "data/research/k89_crafted_items_pipeline/outputs/k89_crafted_items.json",
            "format": "JSON (K79 crafting + K82 exact-ID base stats + K89 gap audit)",
            "record_count": len(k89.get("items") or {}),
            "primary_identifier": "item id (crafted items) / gap item id",
            "relation_fields": ["items[].produced_by", "items[].used_as_material", "items[].base_stats", "equipment_gap.items"],
            "data_class": "local derived join + gap audit",
            "limitations": [
                f"{k89_counts.get('craft_only', 0)} of {k89_counts.get('craft_items', 0)} crafted items are not in the dataset; {k89_counts.get('in_dataset', 0)} are in the dataset",
                f"{k89_counts.get('craft_only_with_k82_base_stats', 0)} craft-only items have an exact-ID K82 base-stat row; {k89_counts.get('craft_only_without_k82_base_stats', 0)} do not",
                f"Equipment gap audit: {k89_gap_counts.get('gap_items', 0)} dataset equipment items have no local base-stat row; {k89_gap_counts.get('recoverable_from_local_tables', 0)} recoverable from inspected local tables",
                "Same-name or nearby-ID rows are listed as candidates only; stats are never copied across item IDs",
            ],
        },
        {
            "domain": "Localization",
            "path": "data/character_phase1_schema.json; data/reports/MONSTER_NAME_ID_MAPPING.md",
            "format": "JSON schema and Markdown evidence",
            "record_count": 0,
            "primary_identifier": "STRKEY (schema-only)",
            "relation_fields": ["*_STRKEY", "KO_KR", "EN_US"],
            "data_class": "schema-only in current project export",
            "limitations": ["locale rows and build availability are not complete"],
        },
        {
            "domain": "Monster-map manual evidence",
            "path": "data/monster_map_exact.json",
            "format": "JSON",
            "record_count": len(records(exact, "regions")),
            "primary_identifier": "region id / monster_id within verified region",
            "relation_fields": ["world_key", "monster_id", "status", "source_image"],
            "data_class": "manually verified derived relationship",
            "limitations": ["subset only; candidate lists must not be treated as verified edges"],
        },
    ]


def validate(data: dict[str, Any], entities: dict[str, Any], guide: dict[str, Any], exact: dict[str, Any]) -> dict[str, Any]:
    items = records(data, "items")
    monsters = records(data, "monsters")
    maps = records(data, "maps")
    codex = records(data, "monster_codex")
    k81_path = ROOT / "data" / "research" / "k81_equipment_sets_pipeline" / "outputs" / "k81_equipment_sets.json"
    k81 = load_json(k81_path) if k81_path.exists() else {}
    k81_sets = records(k81, "sets")
    k82_path = ROOT / "data" / "research" / "k82_equipment_base_stats_pipeline" / "outputs" / "k82_equipment_base_stats.json"
    k82 = load_json(k82_path) if k82_path.exists() else {}
    k82_rows = records(k82, "rows")
    k82_by_item_id = {
        row.get("item_index"): row for row in k82_rows
        if canonical_id(row.get("item_index")) is not None
    }
    k83_bundle = load_k83_bundle()
    k84_bundle = load_k84_bundle()
    k84_full = k84_bundle["full"]
    k84_hero_stats = k84_bundle["hero_stats"]
    k84_skills = k84_bundle["skills"]
    k85_bundle = load_k85_bundle()
    k85_ladders = k85_bundle["ladders"]
    k85_upgrades = k85_bundle["upgrades"]
    k85_pro_rates = k85_bundle["pro_rates"]
    k85_gaps = k85_bundle["gaps"]
    k87_bundle = load_k87_bundle()
    k88_bundle = load_k88_bundle()
    k89_bundle = load_k89_bundle()
    k87_rows = k87_bundle["rows"]
    k88_bosses = k88_bundle["bosses"]
    k89_items = k89_bundle["items"]
    k89_gap_items = k89_bundle["gap_items"]
    k83_base_path = ROOT / "data" / "research" / "k83_monster_profiles_pipeline" / "outputs"
    k83_profiles_path = k83_base_path / "k83_monster_profiles.json"
    k83_item_path = k83_base_path / "k83_item_audit.json"
    k83_equipment_path = k83_base_path / "k83_equipment_audit.json"
    k83_profiles = k83_bundle["profiles"]
    k83_profile_rows = k83_bundle["profile_rows"]
    k83_item_audit = k83_bundle["item_audit"]
    k83_item_rows = k83_bundle["item_rows"]
    k83_equipment = k83_bundle["equipment"]
    k78_path = ROOT / "data" / "research" / "k78_hero_pipeline" / "outputs" / "k78_heroes.json"
    k78 = load_json(k78_path) if k78_path.exists() else {}
    k78_heroes = records(k78, "heroes")
    k78_stances = [st for hero in k78_heroes for st in (hero.get("stances") or []) if isinstance(st, dict)]
    k78_slots = [slot for st in k78_stances for slot in (st.get("skills") or []) if isinstance(slot, dict)]
    k79_path = ROOT / "data" / "research" / "k78_crafting_pipeline" / "web" / "k78_crafting_web.json"
    k79 = load_json(k79_path) if k79_path.exists() else {}
    k79_recipes = records(k79, "recipes") if isinstance(k79, dict) else []
    k79_items = k79.get("items") if isinstance(k79, dict) and isinstance(k79.get("items"), dict) else {}

    item_ids = {row["id"] for row in items if canonical_id(row.get("id")) is not None}
    monster_ids = {row["id"] for row in monsters if canonical_id(row.get("id")) is not None}
    world_keys = {row.get("world_key") for row in maps if row.get("world_key")}

    identifier_checks = [
        id_check("ITEM_INDEX", items, ("id", "ITEM_INDEX", "Item_ID")),
        id_check("MONSTER_INDEX", monsters, ("id", "MONSTER_INDEX", "Monster_ID")),
        id_check("MAP_INDEX", [], ("MAP_INDEX", "map_index")),
        id_check("WORLD_KEY", maps, ("world_key", "WORLD_KEY"), validator=lambda value: value if isinstance(value, str) and WORLD_KEY_RE.fullmatch(value) else None),
        id_check("CHARACTER_CODE (K78)", k78_heroes, ("code",), validator=lambda value: value if isinstance(value, str) and value else None),
        id_check("STANCE_INDEX (K78)", k78_stances, ("stance_index",)),
        id_check("CRAFT_INDEX (K79)", k79_recipes, ("craft_index",)),
        composite_check("Item set key (SET_INDEX, SET_KEY)", items, ("set_index", "set_key")),
        composite_check("cDropTable (DROP_INDEX, SUB_KEY)", [], ("DROP_INDEX", "SUB_KEY")),
        composite_check("cLevelDropTable (LEVEL_INDEX, MONSTER_GRADE_TYPE)", [], ("LEVEL_INDEX", "MONSTER_GRADE_TYPE")),
        composite_check("cMonsterSpawnTable (MAP_INDEX, SPAWN_INDEX)", [], ("MAP_INDEX", "SPAWN_INDEX")),
        composite_check("cMonsterSpawnListTable (MAP_INDEX, SPAWN_LIST_INDEX)", [], ("MAP_INDEX", "SPAWN_LIST_INDEX")),
        composite_check("cCharacterBasicStatus (CHARACTER_INDEX, SKILL_INDEX_KEY)", [], ("CHARACTER_INDEX", "SKILL_INDEX_KEY")),
        composite_check("cCharacterLevelTable (CHARACTER_INDEX, TIER_TYPE)", [], ("CHARACTER_INDEX", "TIER_TYPE")),
        composite_check("cCharLimitTable (CHAR_LIMIT_INDEX, CHAR_LIMIT_KEY)", [], ("CHAR_LIMIT_INDEX", "CHAR_LIMIT_KEY")),
        composite_check("cSkillLevelTable (SKILL_INDEX, SKILL_LEVEL_INDEX)", [], ("SKILL_INDEX", "SKILL_LEVEL_INDEX")),
        composite_check("cSkillUpgradeTable (SKILL_LEVEL_INDEX, REQUIRE_CHARACTER_LEVEL)", [], ("SKILL_LEVEL_INDEX", "REQUIRE_CHARACTER_LEVEL")),
    ]

    missing_item_refs: list[Any] = []
    missing_monster_refs: list[Any] = []
    inverse_mismatches: list[dict[str, Any]] = []
    for monster in monsters:
        monster_id = monster.get("id")
        for item_id in monster.get("drops") or []:
            if canonical_id(item_id) not in item_ids:
                missing_item_refs.append({"monster_id": monster_id, "item_id": item_id})
    for item in items:
        item_id = item.get("id")
        for source in item.get("drops_from") or []:
            source_id = canonical_id(source.get("id")) if isinstance(source, dict) else None
            if source_id not in monster_ids:
                missing_monster_refs.append({"item_id": item_id, "monster_id": source.get("id") if isinstance(source, dict) else source})
            elif item_id not in next((m.get("drops", []) for m in monsters if m.get("id") == source_id), []):
                inverse_mismatches.append({"item_id": item_id, "monster_id": source_id})

    relationship_checks = [
        relation_check(
            "Monster -> Drop -> Item",
            "FAIL" if missing_item_refs else "PASS",
            monster_count=len(monsters),
            item_count=len(items),
            missing_item_references=missing_item_refs[:100],
        ),
        relation_check(
            "Item -> Monster inverse",
            "FAIL" if missing_monster_refs or inverse_mismatches else "PASS",
            missing_monster_references=missing_monster_refs[:100],
            inverse_mismatches=inverse_mismatches[:100],
        ),
    ]

    map_refs = []
    for monster in monsters:
        for location in monster.get("verified_map_locations") or []:
            world_key = location.get("map_world_key") if isinstance(location, dict) else None
            if world_key not in world_keys:
                map_refs.append({"monster_id": monster.get("id"), "world_key": world_key})
    relationship_checks.append(relation_check(
        "Monster -> Map verified locations",
        "FAIL" if map_refs else "PASS",
        verified_edge_count=sum(len(row.get("verified_map_locations") or []) for row in monsters),
        missing_map_references=map_refs[:100],
    ))

    codex_refs = []
    for item in codex:
        for source in item.get("drops_from") or []:
            source_id = canonical_id(source.get("id")) if isinstance(source, dict) else None
            if source_id not in monster_ids:
                codex_refs.append({"item_id": item.get("item_id"), "monster_id": source_id})
    relationship_checks.append(relation_check(
        "Monster Piece -> Owner Monster",
        "FAIL" if codex_refs else "PASS",
        codex_count=len(codex),
        missing_owner_references=codex_refs[:100],
    ))

    if k78_heroes:
        missing_stance_ids = [hero.get("code") for hero in k78_heroes if any(st.get("stance_index") is None for st in (hero.get("stances") or []))]
        missing_skill_ids = [
            st.get("stance_index") for st in k78_stances
            if any(((slot.get("skill") or {}).get("skill_index") is None) for slot in (st.get("skills") or []) if isinstance(slot, dict))
        ]
        relationship_checks.append(relation_check(
            "Character -> Stance (K78)",
            "FAIL" if missing_stance_ids else "PASS",
            hero_count=len(k78_heroes),
            stance_count=len(k78_stances),
            heroes_without_stance_rows=sum(1 for hero in k78_heroes if not (hero.get("stances") or [])),
            heroes_with_missing_stance_index=missing_stance_ids[:100],
        ))
        relationship_checks.append(relation_check(
            "Stance -> Skill (K78)",
            "FAIL" if missing_skill_ids else "PASS",
            stance_count=len(k78_stances),
            active_skill_slots=len(k78_slots),
            stances_with_missing_skill_index=missing_skill_ids[:100],
        ))
    else:
        relationship_checks.append(relation_check("Character -> Stance (K78)", "NOT_TESTABLE", reason="K78 hero dataset missing or empty."))
        relationship_checks.append(relation_check("Stance -> Skill (K78)", "NOT_TESTABLE", reason="K78 hero dataset missing or empty."))

    for name in (
        "Skill -> Ability Value",
        "Ability Value -> Ability",
    ):
        relationship_checks.append(relation_check(name, "NOT_TESTABLE", reason="K78 exports raw ability value strings; separate ability-value rows are not joined in this validator."))

    if k79_recipes:
        missing_craft_refs = []
        for recipe in k79_recipes:
            for output in recipe.get("outputs") or []:
                item_id = output.get("item_id") if isinstance(output, dict) else None
                if str(item_id) not in k79_items:
                    missing_craft_refs.append({"craft_index": recipe.get("craft_index"), "item_id": item_id})
            for material in recipe.get("materials") or []:
                if not isinstance(material, dict):
                    continue
                for item_id in material.get("item_ids") or []:
                    if str(item_id) not in k79_items:
                        missing_craft_refs.append({"craft_index": recipe.get("craft_index"), "item_id": item_id})
        relationship_checks.append(relation_check(
            "Crafting Recipe -> Item (K79)",
            "FAIL" if missing_craft_refs else "PASS",
            recipe_count=len(k79_recipes),
            craft_item_count=len(k79_items),
            missing_item_references=missing_craft_refs[:100],
        ))
    else:
        relationship_checks.append(relation_check("Crafting Recipe -> Item (K79)", "NOT_TESTABLE", reason="K79 crafting web dataset missing or empty."))

    if k81_sets:
        missing_bonus = [s.get("set_index") for s in k81_sets if not s.get("bonuses")]
        missing_pieces = [s.get("set_index") for s in k81_sets if not s.get("pieces")]
        effect_count = sum(
            len(bonus.get("effects") or [])
            for s in k81_sets for bonus in (s.get("bonuses") or [])
        )
        relationship_checks.append(relation_check(
            "Set -> Set Effect (K81 PatchTable)",
            "FAIL" if missing_bonus or missing_pieces or effect_count == 0 else "PASS",
            set_count=len(k81_sets),
            active_bonus_rows=sum(len(s.get("bonuses") or []) for s in k81_sets),
            ability_effects=effect_count,
            unattached_set_effect_ids=len(k81.get("unattached_set_effects") or []),
            missing_bonus_sets=missing_bonus[:100],
            missing_piece_sets=missing_pieces[:100],
        ))
    else:
        relationship_checks.append(relation_check(
            "Item -> Set Effect",
            "NOT_TESTABLE",
            reason="K81 equipment sets dataset missing or empty.",
        ))

    if k82_rows:
        missing_base_rows: list[Any] = []
        empty_base_stats: list[Any] = []
        set_piece_count = 0
        set_piece_rows = 0
        for set_entry in k81_sets:
            for piece in set_entry.get("pieces") or []:
                set_piece_count += 1
                for item_id in piece.get("item_ids") or []:
                    set_piece_rows += 1
                    row = k82_by_item_id.get(canonical_id(item_id))
                    if row is None:
                        missing_base_rows.append(item_id)
                    elif not row.get("main_stat") or not row.get("base_stat_lines"):
                        empty_base_stats.append(item_id)
        relationship_checks.append(relation_check(
            "Set Piece -> Base Stats (K82 PatchTable)",
            "FAIL" if missing_base_rows or empty_base_stats else "PASS",
            equip_rows=len(k82_rows),
            named_equip_rows=sum(1 for row in k82_rows if row.get("name_found")),
            set_pieces=set_piece_count,
            set_piece_rows=set_piece_rows,
            missing_rows=missing_base_rows[:100],
            empty_base_stats=empty_base_stats[:100],
        ))
    else:
        relationship_checks.append(relation_check(
            "Set Piece -> Base Stats (K82 PatchTable)",
            "NOT_TESTABLE",
            reason="K82 equipment base stats dataset missing or empty.",
        ))

    if k83_profile_rows:
        expected_tag = {0: "unknown", 1: "non_aggressive", 2: "aggressive"}
        expected_label = {0: "None", 1: "Non-aggressive", 2: "Aggressive"}
        actual_tags = {"aggressive": 0, "non_aggressive": 0, "unknown": 0}
        bad_behaviour: list[Any] = []
        for profile in k83_profile_rows:
            behaviour = profile.get("behaviour") or {}
            atype = behaviour.get("aggressive_type")
            ai_index = behaviour.get("ai_common_index")
            if (
                not behaviour.get("ai_common_row_found")
                or not ai_index
                or atype not in expected_tag
                or behaviour.get("aggressive_tag") != expected_tag[atype]
                or behaviour.get("aggressive_label") != expected_label[atype]
            ):
                bad_behaviour.append(profile.get("monster_index"))
                continue
            actual_tags[expected_tag[atype]] += 1
        stored_counts = k83_profiles.get("counts") or {}
        stored_tags = stored_counts.get("behaviour_tags") or {}
        counts_ok = (
            stored_counts.get("native_monster_rows") == len(k83_profile_rows)
            and stored_tags.get("aggressive") == actual_tags["aggressive"]
            and stored_tags.get("non_aggressive") == actual_tags["non_aggressive"]
            and stored_counts.get("aggressive_count") == actual_tags["aggressive"]
            and stored_counts.get("non_aggressive_count") == actual_tags["non_aggressive"]
            and stored_counts.get("unknown_behaviour_count") == actual_tags["unknown"]
        )
        ai_indexes = sorted({
            (profile.get("behaviour") or {}).get("ai_common_index")
            for profile in k83_profile_rows
            if (profile.get("behaviour") or {}).get("ai_common_index")
        })
        relationship_checks.append(relation_check(
            "Monster Profile -> AI Common Behaviour (K83 PatchTable)",
            "FAIL" if bad_behaviour or not counts_ok else "PASS",
            native_monsters=len(k83_profile_rows),
            aggressive=actual_tags["aggressive"],
            non_aggressive=actual_tags["non_aggressive"],
            unknown=actual_tags["unknown"],
            referenced_ai_indexes=len(ai_indexes),
            unresolved_or_inconsistent=bad_behaviour[:100],
            counts_match=counts_ok,
            semantic_scope="AGGRESSIVE_TYPE is a local AI table flag; in-game aggression is not verified",
        ))
    else:
        relationship_checks.append(relation_check(
            "Monster Profile -> AI Common Behaviour (K83 PatchTable)",
            "NOT_TESTABLE",
            reason="K83 monster profiles dataset missing or empty.",
        ))

    if k83_item_rows:
        dataset_items_by_id = {
            str(item.get("id")): item for item in items if item.get("id") is not None
        }
        audit_items = k83_item_audit.get("items") or {}
        missing_item_profiles = sorted(set(dataset_items_by_id) - set(audit_items))
        bad_item_rows: list[Any] = []
        actual_item_status: dict[str, int] = {}
        in_table_count = 0
        for item_id, dataset_item in dataset_items_by_id.items():
            row = audit_items.get(item_id)
            if not isinstance(row, dict):
                continue
            status = row.get("description_status")
            actual_item_status[status] = actual_item_status.get(status, 0) + 1
            in_table = status != "missing_item_table_row"
            if row.get("item_id") != dataset_item.get("id") or row.get("in_item_basic_table") != in_table:
                bad_item_rows.append(item_id)
            if status == "description_en" and not row.get("description"):
                bad_item_rows.append(item_id)
            if status != "description_en" and row.get("description") is not None:
                bad_item_rows.append(item_id)
            if in_table:
                in_table_count += 1
        stored_item_counts = k83_item_audit.get("counts") or {}
        stored_item_status = stored_item_counts.get("description_status") or {}
        item_counts_ok = (
            stored_item_counts.get("dataset_items") == len(dataset_items_by_id)
            and stored_item_counts.get("in_item_basic_table") == in_table_count
            and stored_item_counts.get("missing_item_basic_table") == len(dataset_items_by_id) - in_table_count
            and {k: v for k, v in stored_item_status.items() if v} == {k: v for k, v in actual_item_status.items() if v}
        )
        relationship_checks.append(relation_check(
            "Item -> Description Audit (K83 PatchTable)",
            "FAIL" if missing_item_profiles or bad_item_rows or not item_counts_ok else "PASS",
            dataset_items=len(dataset_items_by_id),
            audited_items=len(k83_item_rows),
            in_item_basic_table=in_table_count,
            description_status=actual_item_status,
            missing_item_profiles=missing_item_profiles[:100],
            inconsistent_rows=sorted(set(bad_item_rows))[:100],
        ))
    else:
        relationship_checks.append(relation_check(
            "Item -> Description Audit (K83 PatchTable)",
            "NOT_TESTABLE",
            reason="K83 item audit dataset missing or empty.",
        ))

    if k83_equipment:
        eq_counts = k83_equipment.get("counts") or {}
        eq_items = [
            item for item in items
            if item.get("type") == "Equipment" and item.get("id") is not None
        ]
        eq_ids = {str(item.get("id")) for item in eq_items}
        k82_ids = {str(row.get("item_index")) for row in k82_rows if row.get("item_index") is not None}
        expected_with = eq_ids & k82_ids
        expected_without = eq_ids - k82_ids
        eq_missing_rows = k83_equipment.get("missing_equipment") or []
        actual_missing = {str(row.get("item_id")) for row in eq_missing_rows}
        status_by_id = {
            str(row.get("item_id")): row.get("description_status") for row in k83_item_rows
        }
        actual_eq_desc: dict[str, int] = {}
        for item_id in eq_ids:
            status = status_by_id.get(item_id)
            actual_eq_desc[status] = actual_eq_desc.get(status, 0) + 1
        stored_eq_desc = {
            k: v for k, v in (eq_counts.get("description_status") or {}).items() if v
        }
        legacy_nonnull = {
            key: sum(
                1 for item in eq_items
                if isinstance(item.get("stats"), dict) and item["stats"].get(key) is not None
            )
            for key in ("atk", "def", "ar", "dr")
        }
        k82_named = sum(1 for row in k82_rows if row.get("name_found"))
        equipment_ok = (
            eq_counts.get("dataset_equipment_items") == len(eq_ids)
            and eq_counts.get("with_k82_row") == len(expected_with)
            and eq_counts.get("without_k82_row") == len(expected_without)
            and eq_counts.get("k82_equip_rows") == len(k82_rows)
            and eq_counts.get("k82_named_equip_rows") == k82_named
            and eq_counts.get("k82_unnamed_equip_rows") == len(k82_rows) - k82_named
            and actual_missing == expected_without
            and stored_eq_desc == actual_eq_desc
            and eq_counts.get("legacy_stats_nonnull") == legacy_nonnull
            and eq_counts.get("all_dataset_equipment_legacy_stats_null") is all(
                value == 0 for value in legacy_nonnull.values()
            )
        )
        relationship_checks.append(relation_check(
            "Equipment -> Base Stats + Description Audit (K83)",
            "FAIL" if not equipment_ok else "PASS",
            dataset_equipment_items=len(eq_ids),
            with_k82_row=len(expected_with),
            without_k82_row=len(expected_without),
            k82_rows=len(k82_rows),
            description_status=actual_eq_desc,
            missing_k82_sample=sorted(actual_missing)[:10],
            missing_list_matches=actual_missing == expected_without,
        ))
    else:
        relationship_checks.append(relation_check(
            "Equipment -> Base Stats + Description Audit (K83)",
            "NOT_TESTABLE",
            reason="K83 equipment audit dataset missing or empty.",
        ))

    if k84_full and k84_skills:
        k84_counts = k84_bundle["counts"]
        stats_heroes = [h for h in k84_hero_stats.values() if isinstance(h, dict) and h.get("has_stats")]
        actual_with_stats = len(stats_heroes)
        actual_tiers = sum(len(h.get("tiers") or []) for h in stats_heroes)
        actual_gaps = len(k84_full.get("hero_gaps") or [])
        readable_skills = sum(1 for s in k84_skills.values() if isinstance(s, dict) and s.get("readable"))
        unresolved_total = sum(len(s.get("unresolved_tokens") or []) for s in k84_skills.values() if isinstance(s, dict))
        unresolved_skills = sum(1 for s in k84_skills.values() if isinstance(s, dict) and s.get("unresolved_tokens"))
        k84_validation_ok = bool((k84_bundle["validation"] or {}).get("all_checks_pass"))
        k84_ok = (
            k84_validation_ok
            and k84_counts.get("heroes_total") == len(k78_heroes) == 149
            and k84_counts.get("heroes_with_stats") == actual_with_stats == 75
            and k84_counts.get("heroes_missing_stats") == actual_gaps == 74
            and k84_counts.get("hero_tier_rows") == actual_tiers == 150
            and k84_counts.get("skills_total") == len(k84_skills) == 1294
            and k84_counts.get("skills_with_readable_desc") == readable_skills == 1036
            and k84_counts.get("placeholder_tokens_unresolved") == unresolved_total == 16
            and k84_counts.get("skills_with_unresolved_tokens") == unresolved_skills == 9
        )
        relationship_checks.append(relation_check(
            "Hero -> Base Stats + Readable Skills (K84 PatchTable)",
            "PASS" if k84_ok else "FAIL",
            heroes_with_stats=actual_with_stats,
            heroes_missing_stats=actual_gaps,
            hero_tier_rows=actual_tiers,
            skills_total=len(k84_skills),
            skills_with_readable_desc=readable_skills,
            unresolved_tokens=unresolved_total,
            skills_with_unresolved_tokens=unresolved_skills,
            validation_checks_passed=k84_validation_ok,
            semantic_scope="Base stats and growth come from K78 global cCharacterLevelTable rows joined by CHARACTER_INDEX; heroes without a local row stay empty and are not given copied values.",
        ))
    else:
        relationship_checks.append(relation_check(
            "Hero -> Base Stats + Readable Skills (K84 PatchTable)",
            "NOT_TESTABLE",
            reason="K84 hero details dataset missing or empty.",
        ))

    if k85_ladders and k85_upgrades:
        k85_counts = k85_bundle["counts"]
        k82_rein_rows = [
            row for row in k82_rows
            if isinstance(row.get("other_table_fields"), dict)
            and row["other_table_fields"].get("rein_index")
        ]
        total_steps = sum(len(l.get("steps") or []) for l in k85_ladders.values() if isinstance(l, dict))
        linked_ladders = sum(1 for l in k85_ladders.values() if isinstance(l, dict) and l.get("attached_count"))
        upgrade_families = len({u.get("family_key") for u in k85_upgrades if isinstance(u, dict) and u.get("family_key")})
        k85_validation_ok = bool((k85_bundle["validation"] or {}).get("all_checks_pass"))
        k85_ok = (
            k85_validation_ok
            and k85_counts.get("cReinTable_rows") == total_steps == 2340
            and k85_counts.get("cReinTable_ladders") == len(k85_ladders) == 156
            and k85_counts.get("cReinProTable_indexes") == len(k85_pro_rates) == 15
            and k85_counts.get("cUpgradeTable_rows") == len(k85_upgrades) == 198
            and k85_counts.get("k82_rows_total") == len(k82_rows) == 1350
            and k85_counts.get("k82_rows_with_rein_index") == len(k82_rein_rows) == 1266
            and k85_counts.get("k82_rows_without_rein_index") == len(k82_rows) - len(k82_rein_rows) == 84
            and k85_counts.get("linked_ladders") == linked_ladders == 75
            and k85_counts.get("unattached_ladders") == len(k85_ladders) - linked_ladders == 81
            and k85_counts.get("cUpgrade_families") == upgrade_families == 168
            and all(u.get("category") == "artifact_upgrade" for u in k85_upgrades)
        )
        relationship_checks.append(relation_check(
            "Item -> Enhancement Ladder (K85 PatchTable)",
            "PASS" if k85_ok else "FAIL",
            ladders=len(k85_ladders),
            ladder_steps=total_steps,
            pro_rate_sets=len(k85_pro_rates),
            upgrades=len(k85_upgrades),
            upgrade_categories=["artifact_upgrade"],
            upgrade_families=upgrade_families,
            k82_rows_with_rein_index=len(k82_rein_rows),
            k82_rows_without_rein_index=len(k82_rows) - len(k82_rein_rows),
            linked_ladders=linked_ladders,
            unattached_ladders=len(k85_ladders) - linked_ladders,
            validation_checks_passed=k85_validation_ok,
            semantic_scope="cUpgradeTable rows are artifact upgrade recipes, not regular gear enhancement steps; rates use raw units and percent scale is INFERRED.",
        ))
    else:
        relationship_checks.append(relation_check(
            "Item -> Enhancement Ladder (K85 PatchTable)",
            "NOT_TESTABLE",
            reason="K85 enhancement dataset missing or empty.",
        ))

    if k85_ladders and k85_upgrades:
        k85_counts = k85_bundle["counts"]
        output_missing_ids = sorted({
            int(o.get("item_id"))
            for l in k85_ladders.values() if isinstance(l, dict)
            for s in l.get("steps") or [] if isinstance(s, dict)
            for o in s.get("outputs") or [] if isinstance(o, dict)
            if o.get("item_id") is not None and not o.get("name_found")
        })
        gaps_output_missing = sorted(int(x) for x in k85_gaps.get("cReinTable_output_items_missing_table") or [])
        gaps_upgrade_missing = k85_gaps.get("cUpgrade_item_ids_missing_item_table") or []
        gaps_missing_abilities = k85_gaps.get("missing_ability_indexes") or []
        k85_validation_ok = bool((k85_bundle["validation"] or {}).get("all_checks_pass"))
        coverage_ok = (
            k85_validation_ok
            and output_missing_ids == gaps_output_missing == [4070140032]
            and k85_counts.get("cReinTable_output_items_missing_table") == len(output_missing_ids) == 1
            and len(gaps_upgrade_missing) == k85_counts.get("cUpgrade_item_ids_missing_item_table") == 326
            and k85_counts.get("cUpgrade_referenced_item_ids") == 369
            and k85_counts.get("cUpgrade_item_ids_missing_english_name") == k85_counts.get("cReinTable_output_items_missing_name") == 0
            and len(gaps_missing_abilities) == k85_counts.get("missing_ability_indexes") == 33
        )
        relationship_checks.append(relation_check(
            "Enhancement Output / Upgrade -> Item Name Coverage (K85)",
            "PASS" if coverage_ok else "FAIL",
            cRein_output_missing_table=output_missing_ids,
            cUpgrade_referenced_item_ids=k85_counts.get("cUpgrade_referenced_item_ids"),
            cUpgrade_missing_item_table=len(gaps_upgrade_missing),
            cUpgrade_named_item_ids=k85_counts.get("cUpgrade_referenced_item_ids", 0) - len(gaps_upgrade_missing),
            missing_ability_indexes=len(gaps_missing_abilities),
            missing_name_rule="Item names absent from local cItemBasicTable stay as Item <id> (no local name); absence is not proof the game has no name.",
        ))
    else:
        relationship_checks.append(relation_check(
            "Enhancement Output / Upgrade -> Item Name Coverage (K85)",
            "NOT_TESTABLE",
            reason="K85 enhancement dataset missing or empty.",
        ))

    if k87_rows:
        c87 = k87_bundle["counts"]
        v87 = bool((k87_bundle["validation"] or {}).get("all_checks_pass"))
        ratio_ok = all(
            r.get("grade") == "Normal"
            and r.get("max_hp", 0) > 0 and r.get("exp", 0) > 0
            and abs((r.get("exp", 0) / r.get("max_hp", 1)) - r.get("exp_per_hp", -1)) < 1e-6
            for r in k87_rows
        )
        sorted_ok = all(k87_rows[i].get("exp_per_hp", 0) >= k87_rows[i + 1].get("exp_per_hp", 0) for i in range(len(k87_rows) - 1))
        accounted = (
            c87.get("exp_zero_excluded", 0) + c87.get("hp_zero_excluded", 0) + len(k87_rows)
            == c87.get("dataset_normal_monsters")
        )
        k87_ok = (
            v87 and ratio_ok and sorted_ok and accounted
            and len(k87_rows) == c87.get("eligible_ranked") == 384
            and c87.get("dataset_normal_monsters") == 882
            and c87.get("exp_zero_excluded") == 498
            and c87.get("hp_zero_excluded") == 0
            and c87.get("eligible_with_native_map") == 304
            and c87.get("eligible_without_native_map") == 80
        )
        relationship_checks.append(relation_check(
            "Normal Monster -> Farm Rank (K87)",
            "PASS" if k87_ok else "FAIL",
            ranked_rows=len(k87_rows),
            dataset_normal_monsters=c87.get("dataset_normal_monsters"),
            exp_zero_excluded=c87.get("exp_zero_excluded"),
            hp_zero_excluded=c87.get("hp_zero_excluded"),
            with_native_map=c87.get("eligible_with_native_map"),
            without_native_map=c87.get("eligible_without_native_map"),
            ratio_and_sort_valid=ratio_ok and sorted_ok,
            all_normals_accounted=accounted,
            ranking_scope=c87.get("ranking_scope") or "base EXP / max HP only; spawn density, respawn speed, travel time and EXP buffs are not included",
        ))
    else:
        relationship_checks.append(relation_check(
            "Normal Monster -> Farm Rank (K87)",
            "NOT_TESTABLE",
            reason="K87 farm finder dataset missing or empty.",
        ))

    if k88_bosses:
        c88 = k88_bundle["counts"]
        v88 = bool((k88_bundle["validation"] or {}).get("all_checks_pass"))
        imm = k88_bundle["immunity"]
        decoded_ok = all(
            isinstance(b.get("immunity"), dict)
            and b["immunity"].get("mask") == (b.get("stats") or {}).get("mez_immunity")
            and isinstance(b["immunity"].get("immune"), list)
            and isinstance(b["immunity"].get("not_immune"), list)
            for b in k88_bosses
        )
        timer_free = all(
            not any(tok in key.lower() for tok in ("timer", "respawn", "schedule"))
            for b in k88_bosses for key in b.keys()
        )
        behaviour_unverified = all((b.get("behaviour") or {}).get("in_game_verified") is False for b in k88_bosses)
        k88_ok = (
            v88 and decoded_ok and timer_free and behaviour_unverified
            and len(k88_bosses) == c88.get("field_bosses") == 18
            and c88.get("with_native_map") == 18
            and c88.get("map_entries") == 19
            and c88.get("total_spawn_points") == 19
            and c88.get("with_one_spawn_point_per_map_entry") == 19
            and c88.get("immunity_enum_bits") == 12
            and c88.get("all_bits_mask") == 4095
            and c88.get("timer_fields") == 0
            and c88.get("behaviour_in_game_verified") == 0
            and len(imm.get("bits") or []) == 12
        )
        relationship_checks.append(relation_check(
            "Field Boss -> Native Map + Immunity Decode (K88)",
            "PASS" if k88_ok else "FAIL",
            field_bosses=len(k88_bosses),
            with_native_map=c88.get("with_native_map"),
            map_entries=c88.get("map_entries"),
            total_spawn_points=c88.get("total_spawn_points"),
            immunity_enum_bits=c88.get("immunity_enum_bits"),
            all_bits_mask=c88.get("all_bits_mask"),
            mask_4087=next((b.get("immunity") for b in k88_bosses if (b.get("immunity") or {}).get("mask") == 4087), {}),
            timer_fields=c88.get("timer_fields"),
            behaviour_in_game_verified=c88.get("behaviour_in_game_verified"),
            semantic_scope="Enum bit values are VERIFIED from local eNetMezImmunityType.cs; set bit = immunity is INFERRED. AGGRESSIVE_TYPE is a local AI flag and is not settled in-game. No timer data is included.",
        ))
    else:
        relationship_checks.append(relation_check(
            "Field Boss -> Native Map + Immunity Decode (K88)",
            "NOT_TESTABLE",
            reason="K88 Field Boss dataset missing or empty.",
        ))

    if k89_items:
        c89 = k89_bundle["counts"]
        g89 = k89_bundle["gap_counts"]
        v89 = bool((k89_bundle["validation"] or {}).get("all_checks_pass"))
        base_exact = all(
            (it.get("base_stats") is None) == (not it.get("in_k82"))
            for it in k89_items.values()
        )
        gap_not_copied = all(
            g.get("recoverable_from_local_tables") is False
            and not g.get("in_k82_exact")
            for g in k89_gap_items.values()
        )
        k89_ok = (
            v89 and base_exact and gap_not_copied
            and len(k89_items) == c89.get("craft_items") == 366
            and c89.get("recipes") == 154
            and c89.get("in_dataset") == 48
            and c89.get("craft_only") == 318
            and c89.get("with_k82_base_stats") == 200
            and c89.get("craft_only_with_k82_base_stats") == 200
            and c89.get("craft_only_without_k82_base_stats") == 118
            and c89.get("items_missing_name") == 1
            and len(k89_gap_items) == g89.get("gap_items") == 126
            and g89.get("in_k82_exact") == 0
            and g89.get("in_k79_craft_items") == 0
            and g89.get("in_k81_set_members") == 0
            and g89.get("dataset_stats_all_null") == 126
            and g89.get("gem_loot_guide_has_stats") == 0
            and g89.get("recoverable_from_local_tables") == 0
        )
        relationship_checks.append(relation_check(
            "Crafted Item -> Recipe + Base Stats (K89)",
            "PASS" if k89_ok else "FAIL",
            crafted_items=len(k89_items),
            in_dataset=c89.get("in_dataset"),
            craft_only=c89.get("craft_only"),
            craft_only_with_k82_base_stats=c89.get("craft_only_with_k82_base_stats"),
            craft_only_without_k82_base_stats=c89.get("craft_only_without_k82_base_stats"),
            gap_items=len(k89_gap_items),
            gap_recoverable=g89.get("recoverable_from_local_tables"),
            gap_items_with_same_name_candidates=g89.get("items_with_same_name_k82_candidates"),
            gap_items_with_paired_id_candidates=g89.get("items_with_paired_id_k82_candidates"),
            gap_never_copied=gap_not_copied,
            base_stats_exact_id_only=base_exact,
            semantic_scope="Base stats join by exact item ID only. Same-name and nearby-ID K82 rows stay candidates and are not copied. The 126 gap items stay without base stats.",
        ))
    else:
        relationship_checks.append(relation_check(
            "Crafted Item -> Recipe + Base Stats (K89)",
            "NOT_TESTABLE",
            reason="K89 crafted-item dataset missing or empty.",
        ))

    sources = {
        "data/gem_loot_finder.json": json_shape(ROOT / "data" / "gem_loot_finder.json", ("items", "monsters", "maps", "monster_codex")),
        "gem_entities.json": json_shape(ROOT / "gem_entities.json", ("items", "monsters", "maps")),
        "gem_loot_guide.json": json_shape(ROOT / "gem_loot_guide.json", ("items", "drops")),
        "data/monster_map_exact.json": json_shape(ROOT / "data" / "monster_map_exact.json", ("regions",)),
        "static/data/character_assets_preview.json": json_shape(ROOT / "static" / "data" / "character_assets_preview.json", ("characters",)),
    }
    if k81_path.exists():
        sources["data/research/k81_equipment_sets_pipeline/outputs/k81_equipment_sets.json"] = json_shape(
            k81_path, ("sets", "unattached_set_effects")
        )
    if k82_path.exists():
        sources["data/research/k82_equipment_base_stats_pipeline/outputs/k82_equipment_base_stats.json"] = json_shape(
            k82_path, ("rows", "set_base_stats")
        )
    if k83_profiles_path.exists():
        sources["data/research/k83_monster_profiles_pipeline/outputs/k83_monster_profiles.json"] = json_shape(
            k83_profiles_path, ("profiles", "counts", "description_links")
        )
    if k83_item_path.exists():
        sources["data/research/k83_monster_profiles_pipeline/outputs/k83_item_audit.json"] = json_shape(
            k83_item_path, ("items", "counts")
        )
    if k83_equipment_path.exists():
        sources["data/research/k83_monster_profiles_pipeline/outputs/k83_equipment_audit.json"] = json_shape(
            k83_equipment_path, ("counts", "missing_equipment")
        )
    if k78_path.exists():
        sources["data/research/k78_hero_pipeline/outputs/k78_heroes.json"] = json_shape(
            k78_path, ("heroes",)
        )
    if k79_path.exists():
        sources["data/research/k78_crafting_pipeline/web/k78_crafting_web.json"] = json_shape(
            k79_path, ("recipes",)
        )
    k84_full_path = ROOT / "data" / "research" / "k84_hero_details_pipeline" / "outputs" / "k84_hero_details.json"
    if k84_full_path.exists():
        sources["data/research/k84_hero_details_pipeline/outputs/k84_hero_details.json"] = json_shape(
            k84_full_path, ("hero_stats", "skills", "counts")
        )
    k85_full_path = ROOT / "data" / "research" / "k85_enhancement_pipeline" / "outputs" / "k85_enhancement.json"
    if k85_full_path.exists():
        sources["data/research/k85_enhancement_pipeline/outputs/k85_enhancement.json"] = json_shape(
            k85_full_path, ("ladders", "upgrades", "pro_rates", "counts")
        )
    k87_full_path = ROOT / "data" / "research" / "k87_farm_finder_pipeline" / "outputs" / "k87_farm_finder.json"
    if k87_full_path.exists():
        sources["data/research/k87_farm_finder_pipeline/outputs/k87_farm_finder.json"] = json_shape(
            k87_full_path, ("rows", "counts")
        )
    k88_full_path = ROOT / "data" / "research" / "k88_field_bosses_pipeline" / "outputs" / "k88_field_bosses.json"
    if k88_full_path.exists():
        sources["data/research/k88_field_bosses_pipeline/outputs/k88_field_bosses.json"] = json_shape(
            k88_full_path, ("bosses", "immunity", "counts")
        )
    k89_full_path = ROOT / "data" / "research" / "k89_crafted_items_pipeline" / "outputs" / "k89_crafted_items.json"
    if k89_full_path.exists():
        sources["data/research/k89_crafted_items_pipeline/outputs/k89_crafted_items.json"] = json_shape(
            k89_full_path, ("items", "equipment_gap", "counts")
        )
    k89_gap_path = ROOT / "data" / "research" / "k89_crafted_items_pipeline" / "outputs" / "k89_equipment_gap_audit.json"
    if k89_gap_path.exists():
        sources["data/research/k89_crafted_items_pipeline/outputs/k89_equipment_gap_audit.json"] = json_shape(
            k89_gap_path, ("items", "counts")
        )
    failures = [check for check in identifier_checks + relationship_checks if check["status"] == "FAIL"]
    return {
        "validator": "GEM Index data integrity framework",
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "status": "FAIL" if failures else "PASS_WITH_NOT_TESTABLE_CHECKS",
        "inventory": build_inventory(data, entities, guide, exact, k83_bundle, k84_bundle, k85_bundle, k87_bundle, k88_bundle, k89_bundle),
        "source_shapes": sources,
        "identifier_checks": identifier_checks,
        "relationship_checks": relationship_checks,
        "not_testable_count": sum(check["status"] == "NOT_TESTABLE" for check in identifier_checks + relationship_checks),
        "failure_count": len(failures),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    data = load_json(ROOT / "data" / "gem_loot_finder.json")
    entities = load_json(ROOT / "gem_entities.json")
    guide = load_json(ROOT / "gem_loot_guide.json")
    exact = load_json(ROOT / "data" / "monster_map_exact.json")
    report = validate(data, entities, guide, exact)
    write_json(args.output, report)
    print(json.dumps({"status": report["status"], "failures": report["failure_count"], "not_testable": report["not_testable_count"], "output": str(args.output)}, indent=2))
    return 1 if report["failure_count"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
