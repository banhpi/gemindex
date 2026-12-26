#!/usr/bin/env python3
"""Build the compact equipment base-stats web export from outputs/k82_equipment_base_stats.json."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_SOURCE = HERE / "outputs" / "k82_equipment_base_stats.json"
DEFAULT_WEB = HERE / "web" / "k82_equipment_base_stats_web.json"


def _project_main_stat(stat: dict) -> dict:
    return {
        "ability_type": stat["ability_type"],
        "ability_enum": stat["ability_enum"],
        "label": stat["label"],
        "value": stat["value"],
        "percent": stat["percent"],
        "display_value": stat["display_value"],
        "display_text": stat["display_text"],
        "label_source": stat["label_source"],
    }


def _project_minor_stat(stat: dict) -> dict:
    return {
        "slot": stat["slot"],
        "ability_type": stat["ability_type"],
        "ability_enum": stat["ability_enum"],
        "label": stat["label"],
        "min": stat["min"],
        "max": stat["max"],
        "value": stat["value"],
        "is_range": stat["is_range"],
        "percent": stat["percent"],
        "display_value": stat["display_value"],
        "display_text": stat["display_text"],
        "label_source": stat["label_source"],
    }


def _project_row(row: dict) -> dict:
    return {
        "row_index": row["row_index"],
        "offset": row["offset"],
        "item_index": row["item_index"],
        "name": row["name"],
        "name_found": row["name_found"],
        "category": row["category"],
        "set_index": row["set_index"],
        "is_set_member": row["is_set_member"],
        "main_stat": _project_main_stat(row["main_stat"]),
        "minor_stats": [_project_minor_stat(stat) for stat in row["minor_stats"]],
        "base_stat_lines": row["base_stat_lines"],
        "minor_stat_count": row["minor_stat_count"],
        "minor_random_count": row["minor_random_count"],
        "stats_are_fixed": row["stats_are_fixed"],
        "flags": row["flags"],
    }


def _project_ability(info: dict) -> dict:
    return {
        "ability_type": info["ability_type"],
        "ability_enum": info["ability_enum"],
        "main_label": info["main_label"],
        "main_label_source": info["main_label_source"],
        "minor_label": info["minor_label"],
        "minor_label_source": info["minor_label_source"],
        "equip_label": info["equip_label"],
        "hud_label": info["hud_label"],
        "family_label": info["family_label"],
        "hud_template_key": info["hud_template_key"],
        "hud_template": info["hud_template"],
        "hud_template_found": info["hud_template_found"],
        "sign": info["sign"],
        "percent": info["percent"],
        "percent_source": info["percent_source"],
        "verified_short_label": info["verified_short_label"],
        "verified_short_label_provenance": info["verified_short_label_provenance"],
    }


def build_payload(source_path: Path | str = DEFAULT_SOURCE) -> dict:
    source_path = Path(source_path)
    source_bytes = source_path.read_bytes()
    data = json.loads(source_bytes.decode("utf-8"))
    rows_by_item_id = {
        str(row["item_index"]): _project_row(row)
        for row in data["rows"]
    }
    set_base_stats = []
    for entry in data.get("set_base_stats", []):
        set_base_stats.append({
            "set_index": entry["set_index"],
            "label": entry["label"],
            "label_source": entry.get("label_source"),
            "piece_count": entry.get("piece_count"),
            "equip_row_count": entry.get("equip_row_count"),
            "pieces": [
                {
                    "name": piece["name"],
                    "primary_item_id": piece["primary_item_id"],
                    "item_ids": piece["item_ids"],
                    "category": piece.get("category"),
                    "variant_count": piece["variant_count"],
                    "variant_stats_identical": piece["variant_stats_identical"],
                    "base_stat_lines": piece["base_stat_lines"],
                    "variants": [
                        {
                            "item_id": variant["item_id"],
                            "base_stat_lines": variant["base_stat_lines"],
                        }
                        for variant in piece.get("stat_variants", [])
                    ],
                }
                for piece in entry["pieces"]
            ],
        })
    labels = data["labels"]
    return {
        "schema": "k82.equipment_base_stats.web.v1",
        "source": {
            "file": data["source"]["file"],
            "sha256": data["source"]["sha256"],
            "source_output_sha256": hashlib.sha256(source_bytes).hexdigest(),
        },
        "labels": {
            "base_stats_title": labels["base_stats_title"],
            "note": labels["note"],
            "locale_priority": labels["locale_priority"],
            "abilities": {
                code: _project_ability(info)
                for code, info in labels["abilities"].items()
            },
        },
        "counts": data["counts"],
        "set_base_stats": set_base_stats,
        "rows_by_item_id": rows_by_item_id,
        "samples": data["samples"],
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
        f"wrote {out} rows={len(payload['rows_by_item_id'])} "
        f"set_pieces={sum(len(s['pieces']) for s in payload['set_base_stats'])}"
    )


if __name__ == "__main__":
    main()
