#!/usr/bin/env python3
"""Build the compact K91 hero-costumes web export from the full pipeline output.

Run from the project root after build_k91_hero_costumes.py:

    PYTHONDONTWRITEBYTECODE=1 python data/research/k91_hero_costumes_pipeline/build_k91_web.py
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_OUT_DIR = HERE / "outputs"
DEFAULT_WEB = HERE / "web" / "k91_hero_costumes_web.json"

# Schema stays v1: each costume now also carries `kind` (outfit or weapon).


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def build_payload(out_dir: Path) -> dict:
    full = load_json(out_dir / "k91_hero_costumes.json")
    validation = load_json(out_dir / "k91_validation.json")

    currencies = {}
    for item_id, cur in full["currencies"].items():
        currencies[item_id] = {
            "item_id": cur["item_id"],
            "name": cur["name"],
            "name_local": cur.get("name_local", ""),
            "name_missing_en": bool(cur.get("name_missing_en")),
            "icon": cur["icon"],
        }

    heroes = {}
    for code, hero in full["heroes"].items():
        costumes = []
        for costume in hero["costumes"]:
            cost = costume.get("cost")
            costumes.append({
                "index": costume["index"],
                "kind": costume.get("kind", "outfit"),
                "code": costume.get("code", ""),
                "name": costume["name"],
                "name_local": costume.get("name_local", ""),
                "name_missing_en": bool(costume.get("name_missing_en")),
                "image": costume["image"],
                "default": bool(costume.get("default")),
                "purchase_able": bool(costume.get("purchase_able")),
                "cost": (
                    {
                        "currency_item_id": cost["currency_item_id"],
                        "amount": cost["amount"],
                        "currency_name": cost["currency_name"],
                        "currency_icon": cost["currency_icon"],
                    }
                    if cost else None
                ),
            })
        heroes[code] = {
            "code": hero["code"],
            "name": hero["name"],
            "character_index": hero["character_index"],
            "costumes": costumes,
        }

    return {
        "schema": "k91.hero_costumes.web.v1",
        "source": {
            "patch_table": full["source"]["patch_table"],
            "patch_sha256": full["source"]["patch_sha256"],
            "costume_table": full["source"]["costume_table"],
            "shop_table": full["source"]["shop_table"],
            "item_costume_map": full["source"]["item_costume_map"],
        },
        "validated": bool(validation.get("all_checks_pass")),
        "counts": full["counts"],
        "currencies": currencies,
        "heroes": heroes,
        "notes": full["notes"],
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
        f"{len(payload['heroes'])} heroes, "
        f"{sum(len(h['costumes']) for h in payload['heroes'].values())} costumes, "
        f"{len(payload['currencies'])} currencies"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
