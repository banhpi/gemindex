#!/usr/bin/env python3
"""Build the compact crafting web export from outputs/k78_crafting.json."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_SOURCE = HERE / "outputs" / "k78_crafting.json"
DEFAULT_WEB = HERE / "web" / "k78_crafting_web.json"

MAIN_LABELS = {
    "NONE": "Other",
    "WEAPON": "Weapon",
    "DEFENSE": "Defense",
    "ACCESSARY": "Accessory",
    "BACK": "Back",
    "ETC": "Etc",
    "EVENT": "Event",
    "BOOKMARK": "Bookmark",
    "GUILD": "Guild",
}
SUB_LABELS = {
    "NONE": "",
    "SKILL_REIN_BOOK": "Skill Reinforce Book",
    "STANCE_UNRESTRICTION_ITEM": "Stance Unrestriction Item",
    "PET_INCUBATION_EGG": "Pet Incubation Egg",
    "CALL_MOB_SCROLL": "Call Mob Scroll",
    "SUB_ITEM_COLLECTION": "Sub Item Collection",
    "CHARACTER_CARD": "Character Card",
    "TRADE_SHIP": "Trade Ship",
}


def _sub_label(value: str) -> str:
    if value in SUB_LABELS:
        return SUB_LABELS[value]
    return value.replace("_", " ").title()


def build_payload(source_path: Path | str = DEFAULT_SOURCE) -> dict:
    source_path = Path(source_path)
    source_bytes = source_path.read_bytes()
    data = json.loads(source_bytes.decode("utf-8"))
    items = {}
    for key, item in data["items"].items():
        items[key] = {
            "id": item["id"],
            "name": item["name"],
            "name_missing": item["name_missing"],
            "type": item["type"],
            "category": item["category"],
            "rarity": item["rarity"],
            "grade_value": item["grade_value"],
            "bound_type": item["bound_type"],
            "auction_on": item["auction_on"],
            "connect_index": item["connect_index"],
        }
    recipes = []
    for r in data["recipes"]:
        main_label = MAIN_LABELS.get(r["main_type"], _sub_label(r["main_type"]))
        sub_label = _sub_label(r["sub_type"])
        type_label = f"{main_label} · {sub_label}" if sub_label else main_label
        recipes.append({
            "craft_index": r["craft_index"],
            "category": r["category"],
            "main_type": r["main_type"],
            "main_type_label": main_label,
            "sub_type": r["sub_type"],
            "sub_type_label": sub_label,
            "type_label": type_label,
            "require_type": r["require_type"],
            "require_value": r["require_value"],
            "price_type": r["price_type"],
            "price_value": r["price_value"],
            "materials": r["materials"],
            "outputs": r["outputs"],
            "limit_craft": r["limit_craft"],
            "date_open": r["date_open"],
            "date_close": r["date_close"],
            "limit_reset_type": r["limit_reset_type"],
            "limit_reset_value": r["limit_reset_value"],
            "limit_count": r["limit_count"],
            "sequence": r["sequence"],
            "max_count": r["max_count"],
        })
    return {
        "schema": "k78.crafting.web.v1",
        "source": {
            "file": data["source"]["file"],
            "sha256": data["source"]["sha256"],
            "source_output_sha256": hashlib.sha256(source_bytes).hexdigest(),
        },
        "rate_scale": data["rate_scale"],
        "counts": data["counts"],
        "items": items,
        "recipes": recipes,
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
        f"wrote {out} recipes={len(payload['recipes'])} items={len(payload['items'])}"
    )


if __name__ == "__main__":
    main()
