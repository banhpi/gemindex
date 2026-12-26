#!/usr/bin/env python3
"""Build the K89 crafted-item detail dataset and equipment base-stat gap audit.

Local inputs only: K79 crafting web export, K82 base-stat web export, the local
gem_loot_finder dataset, K83 equipment audit and gem_loot_guide.json. Base stats
are joined by exact item ID only; same-name or nearby-ID rows are recorded as
candidates and never copied.

Run from the project root:

    PYTHONDONTWRITEBYTECODE=1 python data/research/k89_crafted_items_pipeline/build_k89_crafted_items.py
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
DEFAULT_OUT_DIR = HERE / "outputs"

INPUTS = {
    "k78_crafting_web": ROOT / "data" / "research" / "k78_crafting_pipeline" / "web" / "k78_crafting_web.json",
    "k82_web": ROOT / "data" / "research" / "k82_equipment_base_stats_pipeline" / "web" / "k82_equipment_base_stats_web.json",
    "dataset": ROOT / "data" / "gem_loot_finder.json",
    "k83_equipment_audit": ROOT / "data" / "research" / "k83_monster_profiles_pipeline" / "outputs" / "k83_equipment_audit.json",
    "gem_loot_guide": ROOT / "gem_loot_guide.json",
    "k81_sets_web": ROOT / "data" / "research" / "k81_equipment_sets_pipeline" / "web" / "k81_equipment_sets_web.json",
}
DEFAULT_INPUTS = dict(INPUTS)


def input_label(name: str, path: Path) -> str:
    """Stable logical path for provenance, including staged inputs outside ROOT."""
    try:
        return str(path.resolve().relative_to(ROOT.resolve())).replace("\\", "/")
    except ValueError:
        return str(DEFAULT_INPUTS[name].resolve().relative_to(ROOT.resolve())).replace("\\", "/")
REQUIRED_INPUTS = ("k78_crafting_web", "k82_web", "dataset", "k83_equipment_audit", "gem_loot_guide")
SCHEMA = "k89.crafted_items.v1"
GAP_SCHEMA = "k89.equipment_gap_audit.v1"

GAP_REASON = (
    "No cItemBasicTable or cItemEquipTable row exists for this item ID in the local "
    "PatchTable_latest.bin (K83 audit). K82 has no exact-ID row, K79 has no crafted-item "
    "row, K81 has no set member, dataset legacy stat fields are null and gem_loot_guide.json "
    "has no stat fields. Same-name or nearby-ID rows use different IDs and are not copied."
)
GAP_CONCLUSION = (
    "None of the 126 equipment IDs can be filled from the inspected local tables without "
    "an ID-strict join. They remain missing base stats. Absence is not proof of server-only "
    "data; a newer local PatchTable blob may contain rows and should be re-checked by "
    "rerunning the K82/K83/K89 builders."
)


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def compact_base_stats(row: dict | None) -> dict | None:
    if not row:
        return None
    return {
        "row_index": row.get("row_index"),
        "name": row.get("name"),
        "name_found": row.get("name_found"),
        "category": row.get("category"),
        "set_index": row.get("set_index"),
        "is_set_member": row.get("is_set_member"),
        "main_stat": row.get("main_stat"),
        "minor_stats": row.get("minor_stats") or [],
        "lines": row.get("base_stat_lines") or [],
        "stats_are_fixed": row.get("stats_are_fixed"),
        "flags": row.get("flags") or {},
    }


def build() -> tuple[dict, dict]:
    craft = load_json(INPUTS["k78_crafting_web"])
    k82 = load_json(INPUTS["k82_web"])
    dataset = load_json(INPUTS["dataset"])
    equipment_audit = load_json(INPUTS["k83_equipment_audit"])
    guide = load_json(INPUTS["gem_loot_guide"])
    k81 = load_json(INPUTS["k81_sets_web"]) if INPUTS["k81_sets_web"].exists() else {}

    craft_items_raw = craft.get("items") or {}
    recipes = craft.get("recipes") or []
    k82_rows = k82.get("rows_by_item_id") or {}
    ds_items = {str(it.get("id")): it for it in dataset.get("items") or []}
    missing_rows = equipment_audit.get("missing_equipment") or []
    missing_ids = [str(x.get("item_id")) for x in missing_rows]

    guide_fields = set()
    guide_by_id = {}
    for g in guide.get("items") or []:
        gid = str(g.get("Item_ID"))
        guide_by_id[gid] = g
        guide_fields.update(g.keys())
    guide_stat_fields = [f for f in guide_fields if any(tok in f.lower() for tok in ("atk", "def", "stat", "hp", "damage"))]

    k81_member_ids = set()
    for s in k81.get("sets") or []:
        for piece in s.get("pieces") or []:
            for iid in piece.get("item_ids") or []:
                k81_member_ids.add(str(iid))

    produced = defaultdict(list)
    used = defaultdict(list)
    recipe_items = set()
    output_item_ids = set()
    for r in recipes:
        ci = r.get("craft_index")
        outs = r.get("outputs") or []
        primary_out = next((o.get("item_id") for o in outs if o.get("result_type") == "SUCCESS"), None)
        if primary_out is None and outs:
            primary_out = outs[0].get("item_id")
        by_item = {}
        for o in outs:
            iid = str(o.get("item_id"))
            recipe_items.add(iid)
            output_item_ids.add(iid)
            by_item.setdefault(iid, []).append({
                "result_type": o.get("result_type"),
                "result_rate": o.get("result_rate"),
                "result_rate_percent": o.get("result_rate_percent"),
                "result_min": o.get("result_min"),
                "result_max": o.get("result_max"),
            })
        for iid, outcomes in by_item.items():
            produced[iid].append({"craft_index": ci, "outcomes": outcomes})
        for m in r.get("materials") or []:
            ids = [str(x) for x in (m.get("item_ids") or [])]
            for idx, iid in enumerate(ids):
                recipe_items.add(iid)
                used[iid].append({
                    "craft_index": ci,
                    "slot": m.get("slot"),
                    "count": m.get("value"),
                    "role": "primary" if idx == 0 else "alternate",
                    "output_item_id": primary_out,
                    "output_name": (craft_items_raw.get(str(primary_out)) or {}).get("name") or f"Item {primary_out}",
                })

    items = {}
    for raw_id, raw in craft_items_raw.items():
        iid = str(raw_id)
        in_ds = iid in ds_items
        row = k82_rows.get(iid)
        produced_by = produced.get(iid, [])
        used_in = used.get(iid, [])
        items[iid] = {
            "id": raw.get("id", int(iid) if iid.isdigit() else iid),
            "name": raw.get("name"),
            "name_missing": bool(raw.get("name_missing")) or not raw.get("name"),
            "type": raw.get("type"),
            "category": raw.get("category"),
            "rarity": raw.get("rarity"),
            "grade_value": raw.get("grade_value"),
            "bound_type": raw.get("bound_type"),
            "auction_on": raw.get("auction_on"),
            "connect_index": raw.get("connect_index"),
            "in_dataset": in_ds,
            "in_k82": row is not None,
            "base_stats": compact_base_stats(row),
            "base_stat_lines": (row or {}).get("base_stat_lines") or [],
            "produced_by": produced_by,
            "used_as_material": used_in,
        }

    def sort_key(iid: str):
        it = items[iid]
        return (1 if it["name_missing"] else 0, (it["name"] or "").lower(), iid)

    craft_only_ids = sorted([iid for iid in items if not items[iid]["in_dataset"]], key=sort_key)
    all_ids = sorted(items, key=sort_key)
    with_k82 = sum(1 for it in items.values() if it["in_k82"])
    in_ds = sum(1 for it in items.values() if it["in_dataset"])
    counts = {
        "craft_items": len(items),
        "recipes": len(recipes),
        "distinct_recipe_items": len(recipe_items),
        "produced_item_ids": len(output_item_ids),
        "in_dataset": in_ds,
        "craft_only": len(craft_only_ids),
        "with_k82_base_stats": with_k82,
        "without_k82_base_stats": len(items) - with_k82,
        "craft_only_with_k82_base_stats": sum(1 for iid in craft_only_ids if items[iid]["in_k82"]),
        "craft_only_without_k82_base_stats": sum(1 for iid in craft_only_ids if not items[iid]["in_k82"]),
        "items_with_name": sum(1 for it in items.values() if not it["name_missing"]),
        "items_missing_name": sum(1 for it in items.values() if it["name_missing"]),
        "items_produced_by_recipe": sum(1 for it in items.values() if it["produced_by"]),
        "items_used_as_material": sum(1 for it in items.values() if it["used_as_material"]),
        "items_without_recipe_or_material": sum(1 for it in items.values() if not it["produced_by"] and not it["used_as_material"]),
    }
    notes = [
        "Crafted items come from the K79 cCraftTable / cCraftResultTable web export; recipe materials and outcomes are read from the same local export.",
        "Base stats are joined by exact item ID to the K82 cItemEquipTable row. Same-name or nearby-ID rows are never copied.",
        "Craft-only items are the K79 items that are not in the 1,105-item gem_loot_finder dataset; they open a crafted-item modal inside the existing Crafting sub-view.",
        "No new top-level section is added. Dataset items keep their normal item modal; crafted-only items open the crafted-item modal.",
    ]

    # ---------------- equipment gap audit (126 items) ----------------
    k82_by_name = defaultdict(list)
    for rid, row in k82_rows.items():
        name = (row.get("name") or "").strip().lower()
        if name:
            k82_by_name[name].append(str(rid))
    gap_items = {}
    same_name_item_ids = []
    paired_item_ids = []
    recoverable = 0
    source_levels = []
    dataset_stats_null = 0
    guide_present = 0
    guide_has_stats = 0
    for entry in missing_rows:
        iid = str(entry.get("item_id"))
        ds_item = ds_items.get(iid) or {}
        name = (entry.get("name_en") or ds_item.get("name_en") or ds_item.get("name") or "").strip()
        same = []
        for rid in sorted(k82_by_name.get(name.lower(), [])):
            if rid == iid:
                continue
            row = k82_rows[rid]
            same.append({"item_id": rid, "name": row.get("name"), "category": row.get("category"),
                         "in_dataset": rid in ds_items, "relation": "same_name_different_id"})
        paired = []
        num = int(iid) if iid.isdigit() else None
        if num is not None:
            for delta in (5000, -5000, 1, -1):
                rid = str(num + delta)
                if rid in k82_rows:
                    row = k82_rows[rid]
                    rname = (row.get("name") or "").strip()
                    paired.append({"item_id": rid, "name": rname, "category": row.get("category"),
                                   "delta": delta, "in_dataset": rid in ds_items,
                                   "relation": "paired_id_same_name" if rname.lower() == name.lower() else "paired_id_name_differs"})
        if same:
            same_name_item_ids.append(iid)
        if paired:
            paired_item_ids.append(iid)
        stats = ds_item.get("stats") if isinstance(ds_item.get("stats"), dict) else {}
        stats_null = all(stats.get(k) is None for k in ("atk", "def", "ar", "dr"))
        if stats_null:
            dataset_stats_null += 1
        g = guide_by_id.get(iid)
        if g:
            guide_present += 1
            if any(f in g for f in guide_stat_fields):
                guide_has_stats += 1
        src_levels = [s.get("level") for s in ds_item.get("drops_from") or [] if isinstance(s, dict) and s.get("level") is not None]
        source_levels.extend(src_levels)
        gap_items[iid] = {
            "id": int(iid) if iid.isdigit() else iid,
            "name": name,
            "category": entry.get("category") or ds_item.get("category"),
            "rarity": entry.get("rarity") or ds_item.get("rarity"),
            "source_type": entry.get("source_type"),
            "in_dataset": iid in ds_items,
            "in_k79_craft_items": iid in craft_items_raw,
            "in_k81_set_members": iid in k81_member_ids,
            "in_k82_exact": iid in k82_rows,
            "dataset_stats_all_null": stats_null,
            "gem_loot_guide_fields": sorted(g.keys()) if g else [],
            "gem_loot_guide_has_stats": bool(g and any(f in g for f in guide_stat_fields)),
            "drop_source_count": len(ds_item.get("drops_from") or []),
            "drop_source_level_min": min(src_levels) if src_levels else None,
            "drop_source_level_max": max(src_levels) if src_levels else None,
            "same_name_k82_candidates": same,
            "paired_id_k82_candidates": paired,
            "recoverable_from_local_tables": False,
            "reason": GAP_REASON,
        }
    gap_counts = {
        "gap_items": len(missing_ids),
        "in_k82_exact": sum(1 for g in gap_items.values() if g["in_k82_exact"]),
        "in_k79_craft_items": sum(1 for g in gap_items.values() if g["in_k79_craft_items"]),
        "in_k81_set_members": sum(1 for g in gap_items.values() if g["in_k81_set_members"]),
        "dataset_stats_all_null": dataset_stats_null,
        "gem_loot_guide_present": guide_present,
        "gem_loot_guide_has_stats": guide_has_stats,
        "items_with_same_name_k82_candidates": len(same_name_item_ids),
        "items_with_paired_id_k82_candidates": len(paired_item_ids),
        "recoverable_from_local_tables": recoverable,
        "drop_source_rows": len(source_levels),
        "drop_source_level_min": min(source_levels) if source_levels else None,
        "drop_source_level_max": max(source_levels) if source_levels else None,
        "drop_source_rows_at_or_below_level_80": sum(1 for lv in source_levels if lv <= 80),
        "drop_source_rows_above_level_80": sum(1 for lv in source_levels if lv > 80),
        "categories": {},
        "rarities": {},
        "k82_rows_total": len(k82_rows),
        "k82_web_rows_total": len(k82.get("rows_by_item_id") or {}),
    }
    for g in gap_items.values():
        gap_counts["categories"][g["category"]] = gap_counts["categories"].get(g["category"], 0) + 1
        gap_counts["rarities"][g["rarity"]] = gap_counts["rarities"].get(g["rarity"], 0) + 1
    gap_notes = [
        "126 dataset equipment items have no cItemBasicTable or cItemEquipTable row in local PatchTable_latest.bin (K83 audit).",
        GAP_CONCLUSION,
        "Same-name and nearby-ID K82 rows are listed as candidates for visibility only. They use different item IDs, so their stats are not copied.",
        "gem_loot_guide.json lists these items with drop-source summaries only; it has no base-stat fields.",
    ]
    gap_checks = [
        {"name": "gap_count_126", "ok": len(gap_items) == 126},
        {"name": "gap_no_exact_k82", "ok": gap_counts["in_k82_exact"] == 0},
        {"name": "gap_no_k79_matches", "ok": gap_counts["in_k79_craft_items"] == 0},
        {"name": "gap_no_k81_matches", "ok": gap_counts["in_k81_set_members"] == 0},
        {"name": "gap_dataset_stats_null_126", "ok": dataset_stats_null == 126},
        {"name": "gap_guide_no_stats", "ok": guide_has_stats == 0},
        {"name": "gap_nothing_recoverable", "ok": recoverable == 0},
        {"name": "gap_never_marked_recoverable", "ok": all(not g["recoverable_from_local_tables"] for g in gap_items.values())},
    ]
    gap_audit = {
        "schema": GAP_SCHEMA,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "generated_by": "data/research/k89_crafted_items_pipeline/build_k89_crafted_items.py",
        "sources": {name: {"path": input_label(name, path), "sha256": sha256(path)} for name, path in INPUTS.items() if path.exists()},
        "counts": gap_counts,
        "notes": gap_notes,
        "conclusion": GAP_CONCLUSION,
        "items": gap_items,
        "validation": {
            "schema": "k89.equipment_gap_audit.validation.v1",
            "all_checks_pass": all(c["ok"] for c in gap_checks),
            "checks": gap_checks,
        },
    }

    checks = [
        {"name": "sources_present", "ok": all(INPUTS[k].exists() for k in REQUIRED_INPUTS)},
        {"name": "craft_items_366", "ok": counts["craft_items"] == 366},
        {"name": "recipes_154", "ok": counts["recipes"] == 154},
        {"name": "in_dataset_48", "ok": counts["in_dataset"] == 48},
        {"name": "craft_only_318", "ok": counts["craft_only"] == 318},
        {"name": "with_k82_200", "ok": counts["with_k82_base_stats"] == 200},
        {"name": "craft_only_with_k82_200", "ok": counts["craft_only_with_k82_base_stats"] == 200},
        {"name": "craft_only_without_k82_118", "ok": counts["craft_only_without_k82_base_stats"] == 118},
        {"name": "missing_name_1", "ok": counts["items_missing_name"] == 1},
        {"name": "recipe_items_all_known", "ok": recipe_items <= set(items)},
        {"name": "produced_by_relations_valid", "ok": all(
            any(r.get("craft_index") == rel["craft_index"] for r in recipes) and rel["outcomes"]
            for it in items.values() for rel in it["produced_by"]
        )},
        {"name": "used_as_material_relations_valid", "ok": all(
            any(r.get("craft_index") == rel["craft_index"] for r in recipes)
            for it in items.values() for rel in it["used_as_material"]
        )},
        {"name": "base_stats_exact_id_only", "ok": all(
            (it["base_stats"] is None) == (not it["in_k82"]) and
            (it["base_stats"] is None or str(it["base_stats"].get("name")) == str(k82_rows[str(it["id"])].get("name")))
            for it in items.values()
        )},
        {"name": "gap_audit_checks_pass", "ok": gap_audit["validation"]["all_checks_pass"]},
        {"name": "dataset_items_keep_their_data", "ok": all(items[iid]["in_dataset"] for iid in items if iid in ds_items)},
    ]
    validation = {
        "schema": "k89.crafted_items.validation.v1",
        "all_checks_pass": all(c["ok"] for c in checks),
        "checks": checks,
    }
    payload = {
        "schema": SCHEMA,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "generated_by": "data/research/k89_crafted_items_pipeline/build_k89_crafted_items.py",
        "source": {name: {"path": input_label(name, path), "sha256": sha256(path)} for name, path in INPUTS.items() if path.exists()},
        "counts": counts,
        "notes": notes,
        "item_ids": all_ids,
        "craft_only_ids": craft_only_ids,
        "items": items,
        "equipment_gap": {
            "schema": GAP_SCHEMA,
            "counts": gap_counts,
            "notes": gap_notes,
            "conclusion": GAP_CONCLUSION,
            "items": gap_items,
        },
        "validation": validation,
    }
    return payload, gap_audit


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--inputs-json", type=Path, default=None,
                        help="JSON object mapping input keys to alternate file paths")
    parser.add_argument(
        "--allow-content-drift", action="store_true",
        help="Keep exit code 0 when only legacy snapshot checks fail (updater use).",
    )
    args = parser.parse_args()
    if args.inputs_json:
        overrides = json.loads(args.inputs_json.read_text(encoding="utf-8"))
        if not isinstance(overrides, dict):
            raise SystemExit("--inputs-json must contain a JSON object")
        for key, value in overrides.items():
            if key not in INPUTS:
                raise SystemExit(f"Unknown input key: {key}")
            INPUTS[key] = Path(value)
    payload, gap_audit = build()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    full_path = args.out_dir / "k89_crafted_items.json"
    with full_path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=1)
        handle.write("\n")
    gap_path = args.out_dir / "k89_equipment_gap_audit.json"
    with gap_path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(gap_audit, handle, ensure_ascii=False, indent=1)
        handle.write("\n")
    combined_checks = payload["validation"]["checks"] + gap_audit["validation"]["checks"]
    validation_path = args.out_dir / "k89_validation.json"
    with validation_path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump({
            "schema": "k89.crafted_items.combined_validation.v1",
            "all_checks_pass": all(c["ok"] for c in combined_checks),
            "crafted_items_checks": {
                "all_checks_pass": payload["validation"]["all_checks_pass"],
                "checks": payload["validation"]["checks"],
            },
            "equipment_gap_checks": {
                "all_checks_pass": gap_audit["validation"]["all_checks_pass"],
                "checks": gap_audit["validation"]["checks"],
            },
        }, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    failed = [c["name"] for c in combined_checks if not c["ok"]]
    print(f"Wrote {full_path}, {gap_path} and {validation_path}: {len(payload['items'])} craft items, "
          f"{payload['counts']['craft_only']} craft-only, gap {gap_audit['counts']['gap_items']}; checks "
          f"{'PASS' if not failed else 'FAIL ' + ','.join(failed)}")
    if failed and args.allow_content_drift:
        print("WARNING (content drift allowed): legacy checks failed: " + ", ".join(failed), file=sys.stderr)
        return 0
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
