#!/usr/bin/env python3
"""Build the K87 farm finder dataset from local JSON exports only.

Ranking rule: Normal-grade dataset monsters with a K83 profile and base
max HP > 0 and base EXP > 0, ordered by EXP / max HP. Maps come from the
native K77 spawn regions; drops come from the local gem_loot_finder dataset.

Run from the project root:

    PYTHONDONTWRITEBYTECODE=1 python data/research/k87_farm_finder_pipeline/build_k87_farm_finder.py
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
DEFAULT_OUT_DIR = HERE / "outputs"

INPUTS = {
    "dataset": ROOT / "data" / "gem_loot_finder.json",
    "k83_profiles_web": ROOT / "data" / "research" / "k83_monster_profiles_pipeline" / "web" / "k83_monster_profiles_web.json",
    "map_spawn_regions": ROOT / "data" / "map_spawn_regions.json",
    "monster_map_complete": ROOT / "data" / "monster_map_complete.json",
}
DEFAULT_INPUTS = dict(INPUTS)


def input_label(name: str, path: Path) -> str:
    """Stable logical path for provenance, including staged inputs outside ROOT."""
    try:
        return str(path.resolve().relative_to(ROOT.resolve())).replace("\\", "/")
    except ValueError:
        return str(DEFAULT_INPUTS[name].resolve().relative_to(ROOT.resolve())).replace("\\", "/")

SCHEMA = "k87.farm_finder.v1"
CURRENT_LEVEL_CAP = 80
WINDOW_RADIUS = 5
DEFAULT_LEVEL = 80
NOTE_RANKING = (
    "Ranking = base EXP / max HP only. Spawn density, respawn speed, travel time "
    "and EXP buffs are not included."
)


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def map_names(dataset: dict, k77_maps: dict, monster_map: dict | None) -> dict:
    """world_key -> display name. Prefer K77 label, then app map name, then map metadata."""
    app_by_wk = {}
    for mp in dataset.get("maps") or []:
        wk = mp.get("world_key")
        if wk:
            app_by_wk[wk] = mp
    mm_names = {}
    for mp in ((monster_map or {}).get("maps") or {}).values():
        if not isinstance(mp, dict):
            continue
        wk = mp.get("world_key")
        if wk:
            mm_names[wk] = mp.get("display_name") or mp.get("map_name_en") or ""
    names = {}
    for wk, mp in k77_maps.items():
        label = mp.get("label") if isinstance(mp.get("label"), dict) else {}
        app = app_by_wk.get(wk) or {}
        names[wk] = (
            label.get("display_name")
            or app.get("name_en")
            or app.get("name")
            or mm_names.get(wk)
            or wk
        )
    return names


def native_index(k77_maps: dict) -> dict:
    """monster_id -> [{world_key, map entry}] from the native K77 spawn regions."""
    out: dict[str, list] = {}
    for wk, mp in k77_maps.items():
        for nm in mp.get("monsters") or []:
            mid = str(nm.get("monster_id"))
            out.setdefault(mid, []).append((wk, nm))
    return out


def map_entry(wk: str, nm: dict, names: dict, app_by_wk: dict) -> dict:
    app = app_by_wk.get(wk) or {}
    return {
        "world_key": wk,
        "map_name": names.get(wk, wk),
        "app_map_id": app.get("id"),
        "spawn_points": nm.get("spawn_point_count"),
        "spawn_list_rows": nm.get("spawn_list_row_count"),
        "divisions": nm.get("divisions") or [],
        "flags": nm.get("flags") or [],
    }


def drop_entries(monster: dict, items_by_id: dict) -> list:
    rates = monster.get("drop_rates") or {}
    out = []
    for raw_id in monster.get("drops") or []:
        it = items_by_id.get(str(raw_id)) or {}
        rate = rates.get(str(raw_id))
        out.append({
            "id": raw_id,
            "name": it.get("name_en") or it.get("name") or f"Item {raw_id}",
            "type": it.get("type"),
            "category": it.get("category"),
            "rarity": it.get("rarity"),
            "rate": rate,
        })
    out.sort(key=lambda d: (-(d["rate"] if isinstance(d["rate"], (int, float)) else -1), str(d["name"]), str(d["id"])))
    return out


def build() -> dict:
    dataset = load_json(INPUTS["dataset"])
    k83_web = load_json(INPUTS["k83_profiles_web"])
    k77 = load_json(INPUTS["map_spawn_regions"])
    mm = load_json(INPUTS["monster_map_complete"]) if INPUTS["monster_map_complete"].exists() else None
    profiles = k83_web.get("profiles") or {}
    k77_maps = k77.get("maps") or {}
    app_by_wk = {mp.get("world_key"): mp for mp in dataset.get("maps") or [] if mp.get("world_key")}
    items_by_id = {str(it.get("id")): it for it in dataset.get("items") or []}
    monsters_by_id = {str(m.get("id")): m for m in dataset.get("monsters") or []}
    names = map_names(dataset, k77_maps, mm)
    native = native_index(k77_maps)

    dataset_normal = []
    for mid, p in profiles.items():
        if p.get("grade") != "Normal":
            continue
        m = monsters_by_id.get(str(mid))
        if m:
            dataset_normal.append((str(mid), m, p))

    profiled_normals = [str(mid) for mid, p in profiles.items() if p.get("grade") == "Normal"]
    eligible = []
    exp_zero = []
    hp_zero = []
    for mid, m, p in dataset_normal:
        s = p.get("stats") or {}
        hp = s.get("max_hp")
        exp = s.get("exp")
        if not (isinstance(hp, (int, float)) and hp > 0):
            hp_zero.append(mid)
            continue
        if not (isinstance(exp, (int, float)) and exp > 0):
            exp_zero.append(mid)
            continue
        eligible.append((mid, m, p, s))

    rows = []
    for mid, m, p, s in eligible:
        hp = s["max_hp"]
        exp = s["exp"]
        maps = [map_entry(wk, nm, names, app_by_wk) for wk, nm in native.get(mid, [])]
        maps.sort(key=lambda x: (str(x["map_name"]), str(x["world_key"])))
        drops = drop_entries(m, items_by_id)
        b = p.get("behaviour") or {}
        rows.append({
            "id": int(mid),
            "name": m.get("name_en") or m.get("name") or p.get("name_en") or f"Monster {mid}",
            "level": p.get("level"),
            "grade": "Normal",
            "max_hp": hp,
            "exp": exp,
            "exp_per_hp": round(exp / hp, 6),
            "_ratio_sort": exp / hp,
            "ai": {
                "aggressive_type": b.get("aggressive_type"),
                "aggressive_label": b.get("aggressive_label"),
                "aggressive_tag": b.get("aggressive_tag"),
            },
            "future": bool(isinstance(p.get("level"), (int, float)) and p["level"] > CURRENT_LEVEL_CAP),
            "maps": maps,
            "map_count": len(maps),
            "legacy_map_locations": m.get("map_locations") or [],
            "drops": drops,
            "drop_count": len(drops),
            "source": {
                "profile_record_offset": (p.get("source") or {}).get("record_offset"),
                "dataset_monster_id": m.get("id"),
            },
        })
    rows.sort(key=lambda r: (-r["_ratio_sort"], -r["exp"], r["name"], r["id"]))
    for r in rows:
        del r["_ratio_sort"]

    group_counts = Counter((r["name"], r["level"], r["grade"]) for r in rows)
    duplicate_groups = sum(1 for v in group_counts.values() if v > 1)
    with_map = sum(1 for r in rows if r["maps"])
    with_drops = sum(1 for r in rows if r["drops"])
    levels = [r["level"] for r in rows if isinstance(r["level"], (int, float))]
    counts = {
        "dataset_normal_monsters": len(dataset_normal),
        "native_normal_profiles": len(profiled_normals),
        "normal_profiles_not_in_dataset": len(profiled_normals) - len(dataset_normal),
        "eligible_ranked": len(rows),
        "exp_zero_excluded": len(exp_zero),
        "hp_zero_excluded": len(hp_zero),
        "duplicate_name_level_groups": duplicate_groups,
        "eligible_with_native_map": with_map,
        "eligible_without_native_map": len(rows) - with_map,
        "eligible_with_drops": with_drops,
        "eligible_without_drops": len(rows) - with_drops,
        "native_map_links": sum(r["map_count"] for r in rows),
        "level_min": min(levels) if levels else None,
        "level_max": max(levels) if levels else None,
        "future_rows": sum(1 for r in rows if r["future"]),
        "dataset_maps": len(dataset.get("maps") or []),
        "dataset_items": len(dataset.get("items") or []),
    }
    notes = [
        NOTE_RANKING,
        "Other exclusions: Elite, Boss Instance and Field Boss grades; monsters without a K83 profile or dataset row; rows with max HP 0. EXP 0 rows cannot be ranked.",
        f"{len(exp_zero)} of {len(dataset_normal)} dataset Normal monsters have base EXP 0 in local data and are excluded from the ranking.",
        f"{with_map} of {len(rows)} ranked monsters have a native K77 map row; {len(rows) - with_map} have no native map row in local data.",
        "Map entries come from the native K77 spawn regions (monster id join). Spawn points are point rows in that table, not density or respawn speed.",
        "Drops come from the local gem_loot_finder dataset; rates are the recorded drop rates when present.",
        f"Future rows (level above the current Lv.{CURRENT_LEVEL_CAP} cap) keep the Future Update badge and are not removed from the data.",
    ]

    checks = [
        {"name": "sources_present", "ok": all(p.exists() for p in INPUTS.values() if p.name != "monster_map_complete.json")},
        {"name": "dataset_normal_monsters_882", "ok": counts["dataset_normal_monsters"] == 882},
        {"name": "eligible_ranked_384", "ok": counts["eligible_ranked"] == 384},
        {"name": "accounted_normals", "ok": len(exp_zero) + len(hp_zero) + len(rows) == len(dataset_normal)},
        {"name": "all_rows_normal_hp_exp_positive", "ok": all(r["grade"] == "Normal" and r["max_hp"] > 0 and r["exp"] > 0 for r in rows)},
        {"name": "ratio_matches_exp_div_hp", "ok": all(abs(r["exp_per_hp"] - round(r["exp"] / r["max_hp"], 6)) < 1e-9 for r in rows)},
        {"name": "rows_sorted_by_ratio_desc", "ok": all(rows[i]["exp_per_hp"] >= rows[i + 1]["exp_per_hp"] for i in range(len(rows) - 1))},
        {"name": "rankable_row_ids_unique", "ok": len({r["id"] for r in rows}) == len(rows)},
        {"name": "map_links_have_valid_world_key", "ok": all(m["world_key"] in k77_maps for r in rows for m in r["maps"])},
        {"name": "app_map_ids_exist", "ok": all(m["app_map_id"] is None or m["app_map_id"] in {x.get("id") for x in dataset.get("maps") or []} for r in rows for m in r["maps"])},
        {"name": "drop_ids_exist_in_dataset", "ok": all(str(d["id"]) in items_by_id for r in rows for d in r["drops"])},
        {"name": "native_map_coverage_304", "ok": counts["eligible_with_native_map"] == 304},
        {"name": "exp_zero_excluded_498", "ok": counts["exp_zero_excluded"] == 498},
        {"name": "hp_zero_excluded_zero", "ok": counts["hp_zero_excluded"] == 0},
        {"name": "ranking_note_present", "ok": any(NOTE_RANKING == n for n in notes)},
    ]
    validation = {
        "schema": "k87.farm_finder.validation.v1",
        "all_checks_pass": all(c["ok"] for c in checks),
        "checks": checks,
    }
    return {
        "schema": SCHEMA,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "generated_by": "data/research/k87_farm_finder_pipeline/build_k87_farm_finder.py",
        "window": {"radius": WINDOW_RADIUS, "min_level": 1, "current_level_cap": CURRENT_LEVEL_CAP, "default_level": DEFAULT_LEVEL},
        "source": {name: {"path": input_label(name, path), "sha256": sha256(path)} for name, path in INPUTS.items() if path.exists()},
        "counts": counts,
        "notes": notes,
        "rows": rows,
        "validation": validation,
    }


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
    payload = build()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    full_path = args.out_dir / "k87_farm_finder.json"
    with full_path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=1)
        handle.write("\n")
    validation_path = args.out_dir / "k87_validation.json"
    with validation_path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload["validation"], handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    failed = [c["name"] for c in payload["validation"]["checks"] if not c["ok"]]
    print(f"Wrote {full_path} and {validation_path}: {len(payload['rows'])} ranked rows; checks {'PASS' if not failed else 'FAIL ' + ','.join(failed)}")
    if failed and args.allow_content_drift:
        print("WARNING (content drift allowed): legacy checks failed: " + ", ".join(failed), file=sys.stderr)
        return 0
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
