#!/usr/bin/env python3
"""Build the compact K90 reference web export from K90 outputs.

Run from the project root after build_k90_reference.py:

    PYTHONDONTWRITEBYTECODE=1 python data/research/k90_status_reference_pipeline/build_k90_web.py
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_OUT_DIR = HERE / "outputs"
DEFAULT_WEB = HERE / "web" / "k90_reference_web.json"


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def build_payload(out_dir: Path) -> dict:
    full = load_json(out_dir / "k90_reference.json")
    validation = load_json(out_dir / "k90_validation.json")
    status_effects = [
        {
            "hud_key": row.get("hud_key"),
            "template": row.get("template"),
            "category": row.get("category"),
            "category_label": row.get("category_label"),
            "hero_skill": bool(row.get("hero_skill")),
            "ability_type_codes": row.get("ability_type_codes") or [],
        }
        for row in full.get("status_effects") or []
    ]
    family_traits = [
        {
            "index": row.get("index"),
            "name": row.get("name"),
            "category": row.get("category"),
            "category_label": row.get("category_label"),
            "step": row.get("step"),
            "description_template": row.get("description_template"),
            "require_template": row.get("require_template"),
            "levels": [
                {"level": lv.get("level"), "text": lv.get("text")}
                for lv in row.get("levels") or []
            ],
            "points_to_max": row.get("points_to_max"),
            "point_per_level": row.get("point_per_level"),
        }
        for row in full.get("family_traits") or []
    ]
    damage_types = [
        {
            "key": row.get("key"),
            "name": row.get("name"),
            "group": row.get("group"),
            "group_label": row.get("group_label"),
            "attack_flat": row.get("attack_flat"),
            "attack_rate": row.get("attack_rate"),
            "resistance_flat": row.get("resistance_flat"),
            "resistance_rate": row.get("resistance_rate"),
            "ability_type_codes": row.get("ability_type_codes") or {},
        }
        for row in full.get("damage_types") or []
    ]
    return {
        "schema": "k90.reference.web.v1",
        "generated_by": full.get("generated_by"),
        "generated_at": full.get("generated_at"),
        "validated": bool(validation.get("all_checks_pass")),
        "counts": full.get("counts"),
        "config": full.get("config"),
        "notes": full.get("notes"),
        "family_requirement_template": full.get("family_requirement_template"),
        "status_effects": status_effects,
        "cc_immunity": full.get("cc_immunity") or [],
        "family_traits": family_traits,
        "damage_types": damage_types,
        "attack_type_enums": full.get("attack_type_enums") or [],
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
        f"{len(payload['family_traits'])} traits, {len(payload['status_effects'])} status effects, "
        f"{len(payload['damage_types'])} damage types"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
