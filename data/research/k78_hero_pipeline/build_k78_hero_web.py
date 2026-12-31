#!/usr/bin/env python3
"""Build the compact hero dataset used by the GEM Index web UI.

Reads ``outputs/k78_heroes.json`` and ``static/data/character_assets_preview.json``
and writes ``web/k78_heroes_web.json``.  The web file keeps the K78 raw values
needed for the hero cards and detail modal (profile, stances, level-1 skill
gate stats and raw ability values) plus the existing preview portrait link.
It does not change the source datasets or the Markdown reference sheets.

Run from the project root:
    PYTHONDONTWRITEBYTECODE=1 python data/research/k78_hero_pipeline/build_k78_hero_web.py
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
DEFAULT_INPUT = HERE / "outputs" / "k78_heroes.json"
DEFAULT_PREVIEW = ROOT / "static" / "data" / "character_assets_preview.json"
DEFAULT_OUT = HERE / "web" / "k78_heroes_web.json"
DEFAULT_PORTRAITS = HERE / "web" / "hero_portraits.json"
DEFAULT_STANCE_ICONS = ROOT / "static" / "images" / "characters" / "stances"
EXPECTED_HERO_COUNT = 149
REQUIRED_GROUPS = 116
SAFE_CODE_RE = re.compile(r"^[A-Z0-9_]+$")


def fmt_number(value) -> str:
    """Format a number compactly; floats are rounded to 3 decimals for display."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if value.is_integer():
            return str(int(value))
        return f"{value:.3f}".rstrip("0").rstrip(".")
    return str(value)


def format_ability(ability: dict) -> str:
    code = ability.get("ability_code") or f"ability_{ability.get('ability_index', '?')}"
    values = []
    for i in range(1, 6):
        value = ability.get(f"ability_type_value_0{i}")
        if value not in (None, 0):
            values.append(f"v{i}={fmt_number(value)}")
    raw = "[" + ", ".join(values) + "]" if values else "[v1-v5=0]"
    hud = ability.get("ability_hud_name_en") or ""
    if hud:
        return f'{code} "{hud}" {raw}'
    return f"{code} {raw}"


def enum_name(obj):
    return obj.get("name") if isinstance(obj, dict) and obj.get("name") else None


def base_group_name(name: str) -> str:
    return re.sub(r"\s+\d+$", "", str(name or "")).strip()


def stance_role_ratings(stance: dict) -> dict | None:
    """Project the first cCharacterBasicStatus row for a stance."""
    rows = stance.get("basic_status") or []
    if not rows:
        return None
    row = rows[0] if isinstance(rows[0], dict) else None
    if not row:
        return None
    ratings = {
        "atk": row.get("basic_atk"),
        "def": row.get("basic_def"),
        "range": row.get("basic_atkrange"),
        "support": row.get("basic_supportability"),
        "cc": row.get("basic_enemyccability"),
    }
    return ratings if any(value is not None for value in ratings.values()) else None


def build_payload(input_path: Path, preview_path: Path, portraits_path: Path = DEFAULT_PORTRAITS,
                  stance_icon_dir: Path = DEFAULT_STANCE_ICONS,
                  allow_content_drift: bool = False) -> dict:
    source = json.loads(input_path.read_text(encoding="utf-8"))
    heroes = source.get("heroes") or []
    if not heroes:
        raise ValueError("No K78 heroes found")
    if not allow_content_drift and len(heroes) != EXPECTED_HERO_COUNT:
        raise ValueError(f"Expected {EXPECTED_HERO_COUNT} K78 heroes, found {len(heroes)}")

    preview = json.loads(preview_path.read_text(encoding="utf-8"))
    preview_by_code = {
        str(entry.get("code", "")).lower(): entry
        for entry in (preview.get("characters") or [])
        if entry.get("code")
    }

    portrait_by_code = {}
    portrait_sha256 = None
    if portraits_path and portraits_path.is_file():
        portrait_payload = json.loads(portraits_path.read_text(encoding="utf-8"))
        portrait_sha256 = hashlib.sha256(portraits_path.read_bytes()).hexdigest()
        for entry in portrait_payload.get("portraits") or []:
            code = str(entry.get("hero_code") or "").upper()
            if code:
                portrait_by_code[code] = entry

    stance_icon_by_code = {}
    if stance_icon_dir and stance_icon_dir.is_dir():
        for icon_file in sorted(stance_icon_dir.glob("SPR_Icon_Stance_*.webp")):
            code = icon_file.stem[len("SPR_Icon_Stance_"):].lower()
            stance_icon_by_code[code] = icon_file
    else:
        print(
            f"Warning: stance icon directory not found: {stance_icon_dir}; all stances will be marked icon_missing",
            file=sys.stderr,
        )

    out_heroes = []
    groups = set()
    for hero in heroes:
        code = hero.get("code") or ""
        name = hero.get("name") or code
        if not SAFE_CODE_RE.match(code):
            raise ValueError(f"Unexpected hero code: {code!r}")

        preview_entry = preview_by_code.get(code.lower())
        if preview_entry:
            preview_name = preview_entry.get("name") or name
            variant_group = base_group_name(preview_name)
            icon = preview_entry.get("icon") or None
            asset_key = (
                preview_entry.get("asset_key")
                or hero.get("icon_assetkey")
                or hero.get("image_assetkey")
                or ""
            )
        else:
            preview_name = None
            variant_group = base_group_name(name)
            icon = None
            asset_key = hero.get("icon_assetkey") or hero.get("image_assetkey") or ""

        groups.add(variant_group)
        coverage = hero.get("coverage") or {}
        desc_key = hero.get("desc_strkey") or ""
        bio = hero.get("desc_en") or ""
        desc_ids = set(coverage.get("stances_missing_desc_key") or [])
        resource_ids = set(coverage.get("stances_missing_resource") or [])

        portrait_entry = portrait_by_code.get(code.upper())
        portrait_path = None
        portrait_asset_key = None
        portrait_size = None
        if portrait_entry:
            rel = str(portrait_entry.get("output_path") or "").replace("\\", "/")
            if rel and (ROOT / rel).is_file():
                portrait_path = "/" + rel.lstrip("/")
                portrait_asset_key = portrait_entry.get("sprite_name") or ""
                width = portrait_entry.get("width")
                height = portrait_entry.get("height")
                if width and height:
                    portrait_size = [width, height]

        stances_out = []
        missing_desc = 0
        missing_resource = 0
        missing_icon = 0
        missing_stance_name = 0
        missing_skill_name = 0
        slot_count = 0
        passive_count = 0

        for stance in hero.get("stances") or []:
            stance_index = stance.get("stance_index")
            stance_name = stance.get("name_en") or ""
            stance_desc = stance.get("desc_en") or ""
            desc_missing = (
                stance_index in desc_ids
                or not stance.get("desc_key_present_in_tlv")
                or not stance_desc
            )
            resource_missing = stance_index in resource_ids or not stance.get("resources")
            icon_file = stance_icon_by_code.get((stance.get("stance_code") or "").lower())
            stance_icon = (
                f"/static/images/characters/stances/{icon_file.name}" if icon_file else None
            )
            icon_missing = not stance_icon
            if not stance_name:
                missing_stance_name += 1
            if desc_missing:
                missing_desc += 1
            if resource_missing:
                missing_resource += 1
            if icon_missing:
                missing_icon += 1

            passive = stance.get("passive_skill")
            if isinstance(passive, dict):
                passive_count += 1
                passive_out = {
                    "index": passive.get("skill_index"),
                    "code": passive.get("skill_code") or "",
                    "name": passive.get("name_en") or "",
                    "name_missing": not passive.get("name_en"),
                }
            else:
                passive_out = None

            skills_out = []
            for wrapper in stance.get("skills") or []:
                skill = wrapper.get("skill") or {}
                levels = skill.get("levels") or []
                level = levels[0] if levels else {}
                skill_name = skill.get("name_en") or ""
                skills_out.append(
                    {
                        "slot": str(wrapper.get("slot") or ""),
                        "index": skill.get("skill_index"),
                        "code": skill.get("skill_code") or "",
                        "name": skill_name,
                        "name_missing": not skill_name,
                        "cooldown_ms": skill.get("cooldown"),
                        "gate": level.get("require_character_level"),
                        "sp": level.get("spend_sp"),
                        "range": level.get("skill_use_distance"),
                        "targets": level.get("skill_target_count"),
                        "level_count": len(levels) if levels else (skill.get("level_count") or 0),
                        "abilities": [
                            format_ability(ability)
                            for ability in (level.get("abilities") or [])
                        ],
                    }
                )
                slot_count += 1
                if not skill_name:
                    missing_skill_name += 1

            stances_out.append(
                {
                    "index": stance_index,
                    "code": stance.get("stance_code") or "",
                    "name": stance_name,
                    "name_missing": not stance_name,
                    "desc": stance_desc,
                    "desc_missing": desc_missing,
                    "desc_key": stance.get("desc_strkey") or "",
                    "desc_key_present": bool(stance.get("desc_key_present_in_tlv")),
                    "icon": stance_icon,
                    "icon_key": stance.get("icon_assetkey") or "",
                    "icon_missing": icon_missing,
                    "resource_missing": resource_missing,
                    "range": stance.get("attack_range"),
                    "aspd": stance.get("aspd"),
                    "mspd": stance.get("mspd"),
                    "cooldown": stance.get("cool_time"),
                    "role_ratings": stance_role_ratings(stance),
                    "passive": passive_out,
                    "skills": skills_out,
                }
            )

        progression = hero.get("progression")
        progression_out = None
        if progression:
            max_levels = [
                row.get("MAX_LEVEL")
                for row in progression.get("promotion", [])
                if row.get("MAX_LEVEL") is not None
            ]
            progression_out = {
                "max_levels": max_levels,
                "awakening_group": progression.get("awakening_group"),
            }

        roster_number = hero.get("roster_number")
        category = hero.get("category_label_en") or (hero.get("category") or "").title()
        category_key = (hero.get("category") or "").lower() or "unknown"
        out_heroes.append(
            {
                "id": code,
                "code": code,
                "name": name,
                "roster_number": roster_number,
                "roster_label": f"#{roster_number:03d}" if isinstance(roster_number, int) else None,
                "category": category,
                "category_key": category_key,
                "in_visible_roster": bool(hero.get("in_screenshot_visible_roster")),
                "variant_group": variant_group,
                "preview_name": preview_name,
                "preview_code": preview_entry.get("code") if preview_entry else None,
                "portrait": portrait_path,
                "portrait_asset_key": portrait_asset_key,
                "portrait_size": portrait_size,
                "portrait_missing": not portrait_path,
                "icon": icon,
                "icon_missing": not icon,
                "asset_key": asset_key,
                "job": enum_name(hero.get("job")),
                "attack": enum_name(hero.get("attack_type")),
                "gender": enum_name(hero.get("gender")),
                "create_level": hero.get("create_level"),
                "bio": bio,
                "bio_missing": not bio,
                "bio_strkey": desc_key,
                "collection_sources": [str(x) for x in (hero.get("collection_sources") or [])],
                "progression": progression_out,
                "stances": stances_out,
                "gaps": {
                    "stances_missing": len(stances_out) == 0,
                    "stance_desc": missing_desc,
                    "stance_resource": missing_resource,
                    "stance_icon": missing_icon,
                    "stance_name": missing_stance_name,
                    "skill_name": missing_skill_name,
                    "slots": slot_count,
                    "passives": passive_count,
                },
            }
        )

    if not groups:
        raise ValueError("No hero variant groups found")
    if not allow_content_drift and len(groups) != REQUIRED_GROUPS:
        raise ValueError(f"Expected {REQUIRED_GROUPS} variant groups, found {len(groups)}")

    return {
        "schema": "k78.hero.web.v1",
        "source": "data/research/k78_hero_pipeline/outputs/k78_heroes.json",
        "source_sha256": hashlib.sha256(input_path.read_bytes()).hexdigest(),
        "preview_source": "static/data/character_assets_preview.json",
        "preview_sha256": hashlib.sha256(preview_path.read_bytes()).hexdigest(),
        "portrait_source": "data/research/k78_hero_pipeline/web/hero_portraits.json" if portrait_sha256 else None,
        "portrait_manifest_sha256": portrait_sha256,
        "stance_icon_source": "static/images/characters/stances",
        "hero_count": len(out_heroes),
        "group_count": len(groups),
        "missing_scope_note": (
            "A missing item means it is absent from this local data file or local "
            "extracted asset set. It does not prove the game has no such text, "
            "icon, image or row."
        ),
        "heroes": out_heroes,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--preview", type=Path, default=DEFAULT_PREVIEW)
    parser.add_argument("--portraits", type=Path, default=DEFAULT_PORTRAITS)
    parser.add_argument("--stance-icons", type=Path, default=DEFAULT_STANCE_ICONS)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument(
        "--allow-content-drift",
        action="store_true",
        help="Accept added or removed heroes and variant groups from a newer PatchTable (updater builds)",
    )
    args = parser.parse_args()

    payload = build_payload(
        args.input, args.preview, args.portraits, args.stance_icons,
        allow_content_drift=args.allow_content_drift,
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
    print(
        f"Wrote {args.out} ({args.out.stat().st_size:,} bytes): "
        f"{payload['hero_count']} heroes in {payload['group_count']} variant groups"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
