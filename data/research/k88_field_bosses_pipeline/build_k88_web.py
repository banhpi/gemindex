#!/usr/bin/env python3
"""Build the compact K88 Field Boss web export from K88 outputs.

Run from the project root after build_k88_field_bosses.py:

    PYTHONDONTWRITEBYTECODE=1 python data/research/k88_field_bosses_pipeline/build_k88_web.py
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_OUT_DIR = HERE / "outputs"
DEFAULT_WEB = HERE / "web" / "k88_field_bosses_web.json"


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def build_payload(out_dir: Path) -> dict:
    full = load_json(out_dir / "k88_field_bosses.json")
    validation = load_json(out_dir / "k88_validation.json")
    bosses = []
    for b in full.get("bosses") or []:
        bosses.append({
            "id": b.get("id"),
            "name": b.get("name"),
            "level": b.get("level"),
            "grade": b.get("grade"),
            "attack_type": b.get("attack_type"),
            "stats": b.get("stats"),
            "behaviour": b.get("behaviour"),
            "immunity": b.get("immunity"),
            "maps": [
                {
                    "world_key": m.get("world_key"),
                    "native_map_index": m.get("native_map_index"),
                    "map_name": m.get("map_name"),
                    "app_map_id": m.get("app_map_id"),
                    "spawn_point_count": m.get("spawn_point_count"),
                    "divisions": m.get("divisions") or [],
                    "spawn_points": [
                        {
                            "spawn_index": sp.get("spawn_index"),
                            "division_index": sp.get("division_index"),
                            "pos_x": sp.get("pos_x"),
                            "pos_z": sp.get("pos_z"),
                            "px": sp.get("px"),
                            "py": sp.get("py"),
                            "on_land": sp.get("on_land"),
                        }
                        for sp in m.get("spawn_points") or []
                    ],
                    "spawn_note": m.get("spawn_note"),
                }
                for m in b.get("maps") or []
            ],
            "map_count": b.get("map_count"),
            "loot": [
                {"id": d.get("id"), "name": d.get("name"), "rarity": d.get("rarity"), "rate": d.get("rate")}
                for d in b.get("loot") or []
            ],
            "drop_count": b.get("drop_count"),
            "dataset_record": b.get("dataset_record"),
        })
    immunity = full.get("immunity") or {}
    return {
        "schema": "k88.field_bosses.web.v1",
        "generated_by": full.get("generated_by"),
        "generated_at": full.get("generated_at"),
        "validated": bool(validation.get("all_checks_pass")),
        "immunity": {
            "bits": immunity.get("bits") or [],
            "all_bits_mask": immunity.get("all_bits_mask"),
            "confidence": immunity.get("confidence"),
            "enum_source": immunity.get("enum_source"),
        },
        "aggression_check": full.get("aggression_check"),
        "counts": full.get("counts"),
        "notes": full.get("notes"),
        "bosses": bosses,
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
    print(f"Wrote {args.out} ({args.out.stat().st_size:,} bytes): {len(payload['bosses'])} Field Bosses")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
