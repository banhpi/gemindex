#!/usr/bin/env python3
"""Build the compact K83 web export from K83 pipeline outputs.

Run from the project root after build_k83_monster_profiles.py:

    PYTHONDONTWRITEBYTECODE=1 python data/research/k83_monster_profiles_pipeline/build_k83_web.py
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_OUT_DIR = HERE / "outputs"
DEFAULT_WEB = HERE / "web" / "k83_monster_profiles_web.json"

# Only the stat fields rendered by the K83 monster card. The full
# k83_monster_profiles.json keeps every decoded stat.
WEB_PROFILE_STATS = (
    "max_hp", "atk", "def", "exp", "hit", "eva", "cri", "aggro_range",
    "sight_range", "walk_speed", "run_speed", "attack_speed", "mez_immunity",
)


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def build_payload(out_dir: Path) -> dict:
    monsters = load_json(out_dir / "k83_monster_profiles.json")
    items = load_json(out_dir / "k83_item_audit.json")
    equipment = load_json(out_dir / "k83_equipment_audit.json")
    validation = load_json(out_dir / "k83_monster_profiles_validation.json")

    compact_profiles = {}
    for key, profile in monsters["profiles"].items():
        compact_profiles[key] = {
            "name_en": profile["name_en"],
            "level": profile["level"],
            "grade": profile["grade"]["label"],
            "attack_type": profile["attack_type"]["label"],
            "behaviour": {
                "ai_common_index": profile["behaviour"]["ai_common_index"],
                "aggressive_type": profile["behaviour"]["aggressive_type"],
                "aggressive_label": profile["behaviour"]["aggressive_label"],
                "aggressive_tag": profile["behaviour"]["aggressive_tag"],
            },
            "stats": {field: profile["stats"][field] for field in WEB_PROFILE_STATS},
            "description": profile["description"],
            "description_status": profile["description_status"],
            "description_note": profile["description_note"],
            "source": {"record_offset": profile["source"]["record_offset"]},
        }

    compact_items = {}
    for key, item in items["items"].items():
        compact_items[key] = {
            "description": item["description"],
            "description_status": item["description_status"],
            "description_note": item["description_note"],
            "placeholder_tokens": item["placeholder_tokens"],
        }

    eq_counts = equipment["counts"]
    return {
        "schema": "k83.monster_profiles.web.v1",
        "source": monsters["source"],
        "validated": bool(validation.get("all_checks_pass")),
        "counts": {
            "native_monster_rows": monsters["counts"]["native_monster_rows"],
            "aggressive": monsters["counts"]["aggressive_count"],
            "non_aggressive": monsters["counts"]["non_aggressive_count"],
            "unknown_behaviour": monsters["counts"]["unknown_behaviour_count"],
            "native_with_linked_description": monsters["counts"]["description_status"].get(
                "linked_lore_description", 0
            ),
            "dataset_monsters": monsters["counts"]["dataset_monsters"],
            "dataset_monsters_with_profile": monsters["counts"]["dataset_monsters_with_profile"],
            "dataset_monsters_missing_profile": monsters["counts"]["dataset_monsters_missing_profile"],
            "dataset_items": items["counts"]["dataset_items"],
            "items_in_item_basic_table": items["counts"]["in_item_basic_table"],
            "items_missing_item_basic_table": items["counts"]["missing_item_basic_table"],
            "items_with_description": items["counts"]["description_status"].get("description_en", 0),
            "equipment_dataset_items": eq_counts["dataset_equipment_items"],
            "equipment_with_k82_row": eq_counts["with_k82_row"],
            "equipment_without_k82_row": eq_counts["without_k82_row"],
            "equipment_description_status": eq_counts["description_status"],
        },
        "profiles": compact_profiles,
        "items": compact_items,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--out", type=Path, default=DEFAULT_WEB)
    args = parser.parse_args()
    payload = build_payload(args.out_dir)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    print(json.dumps(payload["counts"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
