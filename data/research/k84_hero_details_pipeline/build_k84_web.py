#!/usr/bin/env python3
"""Build the compact K84 hero-details web export from K84 pipeline outputs.

Run from the project root after build_k84_hero_details.py:

    PYTHONDONTWRITEBYTECODE=1 python data/research/k84_hero_details_pipeline/build_k84_web.py
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_OUT_DIR = HERE / "outputs"
DEFAULT_WEB = HERE / "web" / "k84_hero_details_web.json"


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def build_payload(out_dir: Path) -> dict:
    full = load_json(out_dir / "k84_hero_details.json")
    validation = load_json(out_dir / "k84_validation.json")

    heroes = {}
    for code, entry in full["hero_stats"].items():
        if not entry.get("has_stats"):
            continue
        heroes[code] = {
            "character_index": entry.get("character_index"),
            "tiers": [
                {
                    "tier": tier.get("tier_type"),
                    "stats": tier.get("stats"),
                    "growth": tier.get("growth"),
                    "stances": tier.get("stance_indexes") or [],
                }
                for tier in entry.get("tiers") or []
            ],
            "promotion": [
                {
                    "tier": p.get("tier_type"),
                    "character_type": p.get("character_type"),
                    "max_level": p.get("max_level"),
                    "require_money": p.get("require_money"),
                    "money_type": p.get("money_type"),
                    "require_character_piece_value": p.get("require_character_piece_value"),
                    "awakening_add_stat_need_level": p.get("awakening_add_stat_need_level"),
                    "awakening_add_stat_group": p.get("awakening_add_stat_group"),
                    "awakening_add_stat_level": p.get("awakening_add_stat_level"),
                }
                for p in entry.get("promotion") or []
            ],
            "awakening_group": entry.get("awakening_group"),
            "awakening": [
                {
                    "level": row.get("level"),
                    "stats": row.get("stats"),
                    "price_item_index": row.get("price_item_index"),
                    "price_value": row.get("price_value"),
                    "need_character_card_value": row.get("need_character_card_value"),
                }
                for row in entry.get("awakening_add_stats") or []
            ],
        }

    skills = {}
    for key, skill in full["skills"].items():
        levels = []
        for lv in skill.get("levels") or []:
            abilities = [
                [a.get("slot"), a.get("code") or "", a.get("values") or [None, None, None, None, None]]
                for a in lv.get("abilities") or []
            ]
            levels.append({
                "level": lv.get("level"),
                "req": lv.get("require_level"),
                "sp": lv.get("sp"),
                "range": lv.get("range"),
                "targets": lv.get("targets"),
                "abilities": abilities,
                "readable": lv.get("readable"),
                "substitutions": [
                    {
                        "slot": s.get("slot"),
                        "value_index": s.get("value_index"),
                        "raw": s.get("raw"),
                        "display": s.get("display"),
                        "conversion": s.get("conversion"),
                        "ability_code": s.get("ability_code") or "",
                    }
                    for s in lv.get("substitutions") or []
                ],
                "unresolved": lv.get("unresolved_tokens") or [],
            })
        skills[key] = {
            "name": skill.get("name") or "",
            "code": skill.get("code") or "",
            "kind": skill.get("kind"),
            "desc_missing": bool(skill.get("desc_missing")),
            "readable": skill.get("readable"),
            "substitutions": [
                {
                    "slot": s.get("slot"),
                    "value_index": s.get("value_index"),
                    "raw": s.get("raw"),
                    "display": s.get("display"),
                    "conversion": s.get("conversion"),
                    "ability_code": s.get("ability_code") or "",
                }
                for s in skill.get("substitutions") or []
            ],
            "unresolved": skill.get("unresolved_tokens") or [],
            "cooldown_ms": skill.get("cooldown_ms"),
            "levels": levels,
        }

    return {
        "schema": "k84.hero_details.web.v1",
        "source": full["source"],
        "validated": bool(validation.get("all_checks_pass")),
        "counts": full["counts"],
        "stat_fields": full["stat_fields"],
        "notes": full["notes"],
        "skill_upgrade_costs": full.get("skill_upgrade_costs") or [],
        "heroes": heroes,
        "skills": skills,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--out", type=Path, default=DEFAULT_WEB)
    args = parser.parse_args()
    payload = build_payload(args.out_dir)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=False, separators=(",", ":"))
        handle.write("\n")
    print(
        f"Wrote {args.out} ({args.out.stat().st_size:,} bytes): "
        f"{len(payload['heroes'])} hero stat blocks, {len(payload['skills'])} skills"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
