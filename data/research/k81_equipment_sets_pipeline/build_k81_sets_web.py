#!/usr/bin/env python3
"""Build the compact equipment-sets web export from outputs/k81_equipment_sets.json."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_SOURCE = HERE / "outputs" / "k81_equipment_sets.json"
DEFAULT_WEB = HERE / "web" / "k81_equipment_sets_web.json"


def _project_bonus(bonus: dict) -> dict:
    return {
        "set_key": bonus["set_key"],
        "prefix": bonus["prefix"],
        "label": bonus["label"],
        "reachable_by_unique_pieces": bonus.get("reachable_by_unique_pieces"),
        "effects": [
            {
                "slot": effect.get("slot"),
                "ability_type": effect["ability_type"],
                "ability_enum": effect["ability_enum"],
                "value": effect["value"],
                "label": effect["family_label"],
                "display_value": effect["display_value"],
                "display_text": effect["display_text"],
                "hud_text": effect["hud_text"],
            }
            for effect in bonus["effects"]
        ],
    }


def _project_piece(piece: dict) -> dict:
    return {
        "name": piece["name"],
        "name_key": piece["name_key"],
        "primary_item_id": piece["primary_item_id"],
        "item_ids": piece["item_ids"],
        "category": piece["category"],
        "rarity": piece["rarity"],
        "grade_value": piece["grade_value"],
        "row_count": piece["row_count"],
    }


def build_payload(source_path: Path | str = DEFAULT_SOURCE) -> dict:
    source_path = Path(source_path)
    source_bytes = source_path.read_bytes()
    data = json.loads(source_bytes.decode("utf-8"))
    sets = []
    for entry in data["sets"]:
        sets.append({
            "set_index": entry["set_index"],
            "label": entry["label"],
            "label_source": entry["label_source"],
            "label_basis": entry["label_basis"],
            "label_coverage": entry["label_coverage"],
            "official_name": entry.get("official_name"),
            "rarity": entry["rarity"],
            "grade_value": entry["grade_value"],
            "piece_count": entry["piece_count"],
            "equip_row_count": entry["equip_row_count"],
            "bonus_keys": entry["bonus_keys"],
            "tiers_above_piece_count": entry["tiers_above_piece_count"],
            "bonuses": [_project_bonus(bonus) for bonus in entry["bonuses"]],
            "pieces": [_project_piece(piece) for piece in entry["pieces"]],
        })
    unattached = data.get("unattached_set_effects", [])
    labels = data["labels"]
    ui = labels["ui_strings"]
    return {
        "schema": "k81.equipment_sets.web.v1",
        "source": {
            "file": data["source"]["file"],
            "sha256": data["source"]["sha256"],
            "source_output_sha256": hashlib.sha256(source_bytes).hexdigest(),
        },
        "labels": {
            "set_title": ui["set_title"],
            "set_effect_title": ui["set_effect_title"],
            "set_number_template": ui["set_number_template"],
            "set_effect_desc_template": ui["set_effect_desc_template"],
            "set_count_template": ui["set_count_template"],
            "derived_name_note": labels["derived_name_note"],
            "abilities": {
                code: {
                    "ability_enum": info["ability_enum"],
                    "family_label": info["family_label_raw"],
                    "family_label_key": info["family_label_key"],
                    "hud_template_key": info["hud_template_key"],
                    "hud_template": info["hud_template"],
                }
                for code, info in labels["abilities"].items()
            },
        },
        "counts": data["counts"],
        "sets": sets,
        "unattached_set_effects": {
            "count": len(unattached),
            "row_count": sum(entry["row_count"] for entry in unattached),
            "set_indexes": [entry["set_index"] for entry in unattached],
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", default=str(DEFAULT_SOURCE))
    parser.add_argument("--out", default=str(DEFAULT_WEB))
    args = parser.parse_args()
    payload = build_payload(args.source)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(
        f"wrote {out} sets={len(payload['sets'])} "
        f"unattached_ids={payload['unattached_set_effects']['count']}"
    )


if __name__ == "__main__":
    main()
