#!/usr/bin/env python3
"""Build the compact K85 enhancement web export from K85 pipeline outputs.

Run from the project root after build_k85_enhancement.py:

    PYTHONDONTWRITEBYTECODE=1 python data/research/k85_enhancement_pipeline/build_k85_web.py
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_OUT_DIR = HERE / "outputs"
DEFAULT_WEB = HERE / "web" / "k85_enhancement_web.json"


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def build_payload(out_dir: Path) -> dict:
    full = load_json(out_dir / "k85_enhancement.json")
    validation = load_json(out_dir / "k85_validation.json")

    ladders = {}
    item_to_ladder = {}
    for key, ladder in full["ladders"].items():
        attached = []
        for link in ladder.get("attached_items") or []:
            attached.append({
                "item_id": link.get("item_id"),
                "name": link.get("name") or "",
                "pro_index": link.get("pro_index") or 0,
            })
            if link.get("item_id") is not None:
                item_to_ladder[str(link["item_id"])] = {
                    "rein_index": ladder.get("rein_index"),
                    "pro_index": link.get("pro_index") or 0,
                }
        steps = []
        for step in ladder.get("steps") or []:
            main = step.get("main") or {}
            steps.append({
                "step": step.get("step"),
                "item_value": step.get("item_value"),
                "main": {
                    "index": main.get("index"),
                    "resolved": bool(main.get("resolved")),
                    "type": main.get("ability_type"),
                    "enum": main.get("enum"),
                    "label": main.get("label"),
                    "value": main.get("value"),
                },
                "bonuses": [
                    {
                        "slot": b.get("slot"),
                        "type": b.get("type"),
                        "type_name": b.get("type_name"),
                        "index": b.get("raw_index"),
                        "resolved": bool(b.get("resolved")),
                        "enum": b.get("enum"),
                        "label": b.get("label"),
                        "value": b.get("value"),
                    }
                    for b in step.get("bonuses") or []
                ],
                "outputs": [
                    {
                        "item_id": o.get("item_id"),
                        "name": o.get("name"),
                        "name_found": bool(o.get("name_found")),
                        "min": o.get("min_count"),
                        "max": o.get("max_count"),
                    }
                    for o in step.get("outputs") or []
                ],
                "random_group": step.get("random_item_group"),
                "random_count": step.get("random_item_count"),
            })
        ladders[key] = {
            "index": ladder.get("rein_index"),
            "step_count": ladder.get("step_count"),
            "main_label": ladder.get("main_label"),
            "main_enum": ladder.get("main_enum"),
            "main_type": ladder.get("main_ability_type"),
            "main_values": ladder.get("main_values"),
            "attached_count": ladder.get("attached_count"),
            "attached_items": attached,
            "pro_indexes": ladder.get("pro_indexes") or [],
            "steps": steps,
        }

    pro_rates = {}
    for key, pro in (full.get("pro_rates") or {}).items():
        pro_rates[key] = {
            "pro_index": pro.get("pro_index"),
            "steps": [
                [
                    s.get("step"),
                    s.get("success_units"), s.get("double_units"), s.get("triple_units"),
                    s.get("down_units"), s.get("double_down_units"),
                    s.get("success_pct"), s.get("double_pct"), s.get("triple_pct"),
                    s.get("down_pct"), s.get("double_down_pct"),
                ]
                for s in pro.get("steps") or []
            ],
        }

    upgrades = []
    for up in full.get("upgrades") or []:
        upgrades.append({
            "index": up.get("upgrade_index"),
            "family": up.get("family_key"),
            "category": up.get("category"),
            "base": {
                "id": up["base_item"].get("item_id"),
                "name": up["base_item"].get("name"),
                "name_found": bool(up["base_item"].get("name_found")),
            },
            "requirement": up.get("requirement"),
            "price": up.get("price"),
            "materials": [
                {
                    "slot": m.get("slot"),
                    "count": m.get("count"),
                    "items": [
                        {"id": i.get("item_id"), "name": i.get("name"),
                         "name_found": bool(i.get("name_found"))}
                        for i in m.get("items") or []
                    ],
                    "requirement": m.get("requirement"),
                }
                for m in up.get("materials") or []
            ],
            "result": {
                "id": up["result_item"].get("item_id"),
                "name": up["result_item"].get("name"),
                "name_found": bool(up["result_item"].get("name_found")),
            },
            "result_rein": up.get("result_rein_value"),
            "flags": up.get("flags"),
        })

    gaps = full.get("gaps") or {}
    web_gaps = {
        "missing_ability_indexes": gaps.get("missing_ability_indexes") or [],
        "unattached_rein_indexes": gaps.get("unattached_rein_indexes") or [],
        "pro_indexes_not_linked_to_k82": gaps.get("pro_indexes_not_linked_to_k82") or [],
        "ladders_with_multiple_pro_indexes": gaps.get("ladders_with_multiple_pro_indexes") or [],
        "exclusive_select_index_rows": len(gaps.get("exclusive_select_index_rows") or []),
        "exclusive_option_scope_note": gaps.get("exclusive_option_scope_note"),
        "cUpgrade_item_ids_missing_item_table": len(gaps.get("cUpgrade_item_ids_missing_item_table") or []),
        "scope_note": gaps.get("scope_note"),
    }

    return {
        "schema": "k85.enhancement.web.v1",
        "source": full["source"],
        "validated": bool(validation.get("all_checks_pass")),
        "counts": full["counts"],
        "notes": full["notes"],
        "labels": full["labels"],
        "ladders": ladders,
        "pro_rates": pro_rates,
        "item_to_ladder": item_to_ladder,
        "upgrades": upgrades,
        "gaps": web_gaps,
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
        f"{len(payload['ladders'])} ladders, {len(payload['pro_rates'])} rate sets, "
        f"{len(payload['upgrades'])} artifact upgrade rows, {len(payload['item_to_ladder'])} item links"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
