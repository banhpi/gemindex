#!/usr/bin/env python3
"""Build the K88 Field Boss index (18 bosses) and decoded immunity masks.

Local inputs only: K83 monster profiles, gem_loot_finder dataset, native K77
spawn regions, monster_map_complete map names and the local
eNetMezImmunityType.cs enum source. No timer or schedule data is read or added.

Run from the project root:

    PYTHONDONTWRITEBYTECODE=1 python data/research/k88_field_bosses_pipeline/build_k88_field_bosses.py
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
DEFAULT_OUT_DIR = HERE / "outputs"

INPUTS = {
    "k83_profiles_web": ROOT / "data" / "research" / "k83_monster_profiles_pipeline" / "web" / "k83_monster_profiles_web.json",
    "dataset": ROOT / "data" / "gem_loot_finder.json",
    "map_spawn_regions": ROOT / "data" / "map_spawn_regions.json",
    "monster_map_complete": ROOT / "data" / "monster_map_complete.json",
    "immunity_enum": ROOT / "assetdump" / "ExportedProject" / "Assets" / "Scripts" / "Assembly-CSharp" / "GEM" / "eNetMezImmunityType.cs",
}
DEFAULT_INPUTS = dict(INPUTS)


def input_label(name: str, path: Path) -> str:
    """Stable logical path for provenance, including staged inputs outside ROOT."""
    try:
        return str(path.resolve().relative_to(ROOT.resolve())).replace("\\", "/")
    except ValueError:
        return str(DEFAULT_INPUTS[name].resolve().relative_to(ROOT.resolve())).replace("\\", "/")
SCHEMA = "k88.field_bosses.v1"
ENUM_LINE = re.compile(r"^\s*([A-Z][A-Z0-9_]*)\s*=\s*(0x[0-9A-Fa-f]+|\d+)\s*,?")
IMMUNITY_NOTE = (
    "Enum names and bit values are VERIFIED from local eNetMezImmunityType.cs. "
    "Reading a set bit as immunity is INFERRED from the enum/flag name: local "
    "AiBuff/AiMonster/AiStats methods that use the mask are stub bodies."
)
AGGRESSION_NOTE = (
    "AGGRESSIVE_TYPE is the local cAICommonTable flag from K83. In-game aggression "
    "is not verified. Do not treat this label as settled until the in-game check in "
    "the K88 README is done."
)


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def parse_enum(path: Path) -> list:
    bits = []
    for line in path.read_text(encoding="utf-8").splitlines():
        m = ENUM_LINE.match(line)
        if not m:
            continue
        name, raw = m.group(1), m.group(2)
        value = int(raw, 16) if raw.lower().startswith("0x") else int(raw)
        if value <= 0:
            continue
        bits.append({"name": name, "bit": value, "label": name.capitalize()})
    bits.sort(key=lambda b: b["bit"])
    return bits


def decode_mask(mask: int, bits: list) -> dict:
    all_bits = 0
    for b in bits:
        all_bits |= b["bit"]
    immune = [b["label"] for b in bits if mask & b["bit"]]
    not_immune = [b["label"] for b in bits if not (mask & b["bit"])]
    unknown = mask & ~all_bits
    if immune:
        text = "Immune to " + ", ".join(immune)
        if not_immune:
            text += ". Not immune to " + ", ".join(not_immune)
        text += "."
    else:
        text = "No status immunity bits set in the local mask."
    if unknown:
        text += f" Unknown mask bits: {unknown}."
    return {
        "mask": mask,
        "raw_hex": f"0x{mask:X}",
        "immune": immune,
        "not_immune": not_immune,
        "unknown_bits": unknown,
        "text": text,
    }


def map_names(dataset: dict, k77_maps: dict, monster_map: dict | None) -> dict:
    app_by_wk = {mp.get("world_key"): mp for mp in dataset.get("maps") or [] if mp.get("world_key")}
    mm_names = {}
    for mp in ((monster_map or {}).get("maps") or {}).values():
        if isinstance(mp, dict) and mp.get("world_key"):
            mm_names[mp["world_key"]] = mp.get("display_name") or mp.get("map_name_en") or ""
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


def build() -> dict:
    k83 = load_json(INPUTS["k83_profiles_web"])
    dataset = load_json(INPUTS["dataset"])
    k77 = load_json(INPUTS["map_spawn_regions"])
    mm = load_json(INPUTS["monster_map_complete"]) if INPUTS["monster_map_complete"].exists() else None
    enum_path = INPUTS["immunity_enum"]
    bits = parse_enum(enum_path)
    profiles = k83.get("profiles") or {}
    k77_maps = k77.get("maps") or {}
    app_by_wk = {mp.get("world_key"): mp for mp in dataset.get("maps") or [] if mp.get("world_key")}
    items_by_id = {str(it.get("id")): it for it in dataset.get("items") or []}
    monsters_by_id = {str(m.get("id")): m for m in dataset.get("monsters") or []}
    names = map_names(dataset, k77_maps, mm)

    native = {}
    for wk, mp in k77_maps.items():
        for nm in mp.get("monsters") or []:
            native.setdefault(str(nm.get("monster_id")), []).append((wk, mp, nm))

    bosses = []
    for mid, p in sorted(profiles.items(), key=lambda kv: int(kv[0])):
        if p.get("grade") != "Field Boss":
            continue
        m = monsters_by_id.get(str(mid)) or {}
        s = p.get("stats") or {}
        b = p.get("behaviour") or {}
        maps = []
        for wk, mp, nm in native.get(str(mid), []):
            app = app_by_wk.get(wk) or {}
            spawn_points = []
            for sp in nm.get("spawn_points") or []:
                spawn_points.append({
                    "spawn_index": sp.get("spawn_index"),
                    "division_index": sp.get("division_index"),
                    "spawn_group_index": sp.get("spawn_group_index"),
                    "pos_x": sp.get("pos_x"),
                    "pos_y": sp.get("pos_y"),
                    "pos_z": sp.get("pos_z"),
                    "px": sp.get("px"),
                    "py": sp.get("py"),
                    "alpha": sp.get("alpha"),
                    "on_land": sp.get("on_land"),
                })
            maps.append({
                "world_key": wk,
                "native_map_index": mp.get("map_index"),
                "map_name": names.get(wk, wk),
                "app_map_id": app.get("id"),
                "spawn_point_count": nm.get("spawn_point_count"),
                "spawn_list_rows": nm.get("spawn_list_row_count"),
                "divisions": nm.get("divisions") or [],
                "flags": nm.get("flags") or [],
                "spawn_points": spawn_points,
                "spawn_note": None if all(sp.get("on_land") for sp in spawn_points) and spawn_points else (
                    "One or more projected spawn points are off visible zone art (counted, not moved)." if spawn_points else "No spawn point rows in local table."
                ),
            })
        maps.sort(key=lambda x: (str(x["map_name"]), str(x["world_key"])))

        rates = m.get("drop_rates") or {}
        loot = []
        for raw_id in m.get("drops") or []:
            it = items_by_id.get(str(raw_id)) or {}
            loot.append({
                "id": raw_id,
                "name": it.get("name_en") or it.get("name") or f"Item {raw_id}",
                "type": it.get("type"),
                "category": it.get("category"),
                "rarity": it.get("rarity"),
                "rate": rates.get(str(raw_id)),
            })
        loot.sort(key=lambda d: (-(d["rate"] if isinstance(d["rate"], (int, float)) else -1), str(d["name"]), str(d["id"])))

        mask = s.get("mez_immunity") or 0
        bosses.append({
            "id": int(mid),
            "name": m.get("name_en") or m.get("name") or p.get("name_en") or f"Monster {mid}",
            "level": p.get("level"),
            "grade": "Field Boss",
            "attack_type": p.get("attack_type"),
            "stats": {
                "max_hp": s.get("max_hp"),
                "atk": s.get("atk"),
                "def": s.get("def"),
                "exp": s.get("exp"),
                "hit": s.get("hit"),
                "eva": s.get("eva"),
                "cri": s.get("cri"),
                "aggro_range": s.get("aggro_range"),
                "sight_range": s.get("sight_range"),
                "walk_speed": s.get("walk_speed"),
                "run_speed": s.get("run_speed"),
                "attack_speed": s.get("attack_speed"),
                "mez_immunity": mask,
            },
            "behaviour": {
                "ai_common_index": b.get("ai_common_index"),
                "aggressive_type": b.get("aggressive_type"),
                "aggressive_label": b.get("aggressive_label"),
                "aggressive_tag": b.get("aggressive_tag"),
                "in_game_verified": False,
                "label_scope": "Local cAICommonTable AGGRESSIVE_TYPE flag; in-game aggression not verified.",
            },
            "immunity": decode_mask(mask, bits),
            "maps": maps,
            "map_count": len(maps),
            "loot": loot,
            "drop_count": len(loot),
            "dataset_record": bool(m),
            "source": {
                "profile_record_offset": (p.get("source") or {}).get("record_offset"),
                "dataset_monster_id": m.get("id"),
            },
        })

    all_bits_mask = 0
    for bit in bits:
        all_bits_mask |= bit["bit"]
    masks = Counter(b["stats"]["mez_immunity"] for b in bosses)
    ai_counts = Counter(b["behaviour"]["aggressive_type"] for b in bosses)
    map_entries = sum(b["map_count"] for b in bosses)
    spawn_point_counts = [sp["spawn_point_count"] for b in bosses for sp in b["maps"]]
    counts = {
        "field_bosses": len(bosses),
        "with_dataset_record": sum(1 for b in bosses if b["dataset_record"]),
        "with_native_map": sum(1 for b in bosses if b["maps"]),
        "with_single_map": sum(1 for b in bosses if b["map_count"] == 1),
        "with_multiple_maps": sum(1 for b in bosses if b["map_count"] > 1),
        "map_entries": map_entries,
        "with_one_spawn_point_per_map_entry": sum(1 for b in bosses for sp in b["maps"] if sp["spawn_point_count"] == 1),
        "total_spawn_points": sum(sp["spawn_point_count"] or 0 for b in bosses for sp in b["maps"]),
        "total_drop_links": sum(b["drop_count"] for b in bosses),
        "bosses_with_drops": sum(1 for b in bosses if b["drop_count"] > 0),
        "immunity_enum_bits": len(bits),
        "all_bits_mask": all_bits_mask,
        "mask_distribution": {str(k): v for k, v in sorted(masks.items())},
        "ai_type_distribution": {str(k): v for k, v in sorted(ai_counts.items(), key=lambda x: str(x[0]))},
        "behaviour_in_game_verified": 0,
        "timer_fields": 0,
    }
    notes = [
        AGGRESSION_NOTE,
        IMMUNITY_NOTE,
        "No boss timer, respawn interval or schedule is included in this export.",
        "Maps and spawn points come from the native K77 spawn regions table joined by monster id. App map names come from local dataset maps; K77 labels are used when present.",
        "Loot comes from the local gem_loot_finder dataset (drops + recorded rates when present).",
        f"All {len(bosses)} Field Bosses have a native map entry. Each map entry has one spawn point; total map entries {map_entries}, total spawn points {counts['total_spawn_points']}.",
    ]
    checks = [
        {"name": "sources_present", "ok": all(p.exists() for p in INPUTS.values() if p.name != "monster_map_complete.json")},
        {"name": "field_bosses_18", "ok": counts["field_bosses"] == 18},
        {"name": "dataset_record_18", "ok": counts["with_dataset_record"] == 18},
        {"name": "native_map_18", "ok": counts["with_native_map"] == 18},
        {"name": "map_entries_19", "ok": map_entries == 19},
        {"name": "all_map_entries_one_spawn_point", "ok": all(v == 1 for v in spawn_point_counts)},
        {"name": "total_spawn_points_19", "ok": counts["total_spawn_points"] == 19},
        {"name": "enum_bits_12", "ok": len(bits) == 12},
        {"name": "all_bits_mask_4095", "ok": all_bits_mask == 4095},
        {"name": "mask_4087_decodes_all_except_taunt", "ok": decode_mask(4087, bits)["not_immune"] == ["Taunt"] and len(decode_mask(4087, bits)["immune"]) == 11},
        {"name": "masks_decoded", "ok": all(b["immunity"]["mask"] == b["stats"]["mez_immunity"] for b in bosses)},
        {"name": "all_ai_flag_1", "ok": set(ai_counts) == {1}},
        {"name": "all_drop_ids_exist", "ok": all(str(d["id"]) in items_by_id for b in bosses for d in b["loot"])},
        {"name": "app_map_ids_exist", "ok": all(m["app_map_id"] is None or m["app_map_id"] in {x.get("id") for x in dataset.get("maps") or []} for b in bosses for m in b["maps"])},
        {"name": "no_timer_fields", "ok": all(not any("timer" in k.lower() or "respawn" in k.lower() or "schedule" in k.lower() for k in b.keys()) for b in bosses)},
        {"name": "behaviour_not_marked_verified", "ok": all(b["behaviour"]["in_game_verified"] is False for b in bosses)},
    ]
    validation = {
        "schema": "k88.field_bosses.validation.v1",
        "all_checks_pass": all(c["ok"] for c in checks),
        "checks": checks,
    }
    return {
        "schema": SCHEMA,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "generated_by": "data/research/k88_field_bosses_pipeline/build_k88_field_bosses.py",
        "source": {name: {"path": input_label(name, path), "sha256": sha256(path)} for name, path in INPUTS.items() if path.exists()},
        "immunity": {
            "enum_source": input_label("immunity_enum", enum_path),
            "enum_sha256": sha256(enum_path),
            "bits": bits,
            "all_bits_mask": all_bits_mask,
            "confidence": IMMUNITY_NOTE,
        },
        "aggression_check": {
            "settled_in_game": False,
            "label_scope": AGGRESSION_NOTE,
            "procedure": "docs/AGGRESSIVE_TYPE_INGAME_CHECK_2026-12-25.md",
        },
        "counts": counts,
        "notes": notes,
        "bosses": bosses,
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
    full_path = args.out_dir / "k88_field_bosses.json"
    with full_path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=1)
        handle.write("\n")
    validation_path = args.out_dir / "k88_validation.json"
    with validation_path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload["validation"], handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    failed = [c["name"] for c in payload["validation"]["checks"] if not c["ok"]]
    print(f"Wrote {full_path} and {validation_path}: {len(payload['bosses'])} Field Bosses; checks {'PASS' if not failed else 'FAIL ' + ','.join(failed)}")
    if failed and args.allow_content_drift:
        print("WARNING (content drift allowed): legacy checks failed: " + ", ".join(failed), file=sys.stderr)
        return 0
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
