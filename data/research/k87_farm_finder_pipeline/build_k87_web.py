#!/usr/bin/env python3
"""Build the compact K87 farm finder web export from K87 outputs.

Run from the project root after build_k87_farm_finder.py:

    PYTHONDONTWRITEBYTECODE=1 python data/research/k87_farm_finder_pipeline/build_k87_web.py
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_OUT_DIR = HERE / "outputs"
DEFAULT_WEB = HERE / "web" / "k87_farm_finder_web.json"


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def build_payload(out_dir: Path) -> dict:
    full = load_json(out_dir / "k87_farm_finder.json")
    validation = load_json(out_dir / "k87_validation.json")
    rows = []
    for row in full.get("rows") or []:
        rows.append({
            "id": row.get("id"),
            "name": row.get("name"),
            "level": row.get("level"),
            "grade": row.get("grade"),
            "max_hp": row.get("max_hp"),
            "exp": row.get("exp"),
            "exp_per_hp": row.get("exp_per_hp"),
            "ai": row.get("ai"),
            "future": bool(row.get("future")),
            "maps": [
                {
                    "world_key": m.get("world_key"),
                    "map_name": m.get("map_name"),
                    "app_map_id": m.get("app_map_id"),
                    "spawn_points": m.get("spawn_points"),
                    "divisions": m.get("divisions") or [],
                }
                for m in row.get("maps") or []
            ],
            "map_note": None if row.get("maps") else "No native K77 spawn map row in local data.",
            "legacy_map_locations": row.get("legacy_map_locations") or [],
            "drops": [
                {"id": d.get("id"), "name": d.get("name"), "rarity": d.get("rarity"), "rate": d.get("rate")}
                for d in row.get("drops") or []
            ],
            "drop_count": row.get("drop_count", len(row.get("drops") or [])),
            "map_count": row.get("map_count", len(row.get("maps") or [])),
        })
    return {
        "schema": "k87.farm_finder.web.v1",
        "generated_by": full.get("generated_by"),
        "generated_at": full.get("generated_at"),
        "validated": bool(validation.get("all_checks_pass")),
        "window": full.get("window"),
        "counts": full.get("counts"),
        "notes": full.get("notes"),
        "rows": rows,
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
    print(f"Wrote {args.out} ({args.out.stat().st_size:,} bytes): {len(payload['rows'])} farm rows")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
