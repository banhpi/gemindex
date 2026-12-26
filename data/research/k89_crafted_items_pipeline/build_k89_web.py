#!/usr/bin/env python3
"""Build the compact K89 crafted-items web export from K89 outputs.

Run from the project root after build_k89_crafted_items.py:

    PYTHONDONTWRITEBYTECODE=1 python data/research/k89_crafted_items_pipeline/build_k89_web.py
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_OUT_DIR = HERE / "outputs"
DEFAULT_WEB = HERE / "web" / "k89_crafted_items_web.json"


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def build_payload(out_dir: Path) -> dict:
    full = load_json(out_dir / "k89_crafted_items.json")
    validation = load_json(out_dir / "k89_validation.json")
    gap = full.get("equipment_gap") or {}
    return {
        "schema": "k89.crafted_items.web.v1",
        "generated_by": full.get("generated_by"),
        "generated_at": full.get("generated_at"),
        "validated": bool(validation.get("all_checks_pass")),
        "counts": full.get("counts"),
        "notes": full.get("notes"),
        "item_ids": full.get("item_ids") or [],
        "craft_only_ids": full.get("craft_only_ids") or [],
        "items": full.get("items") or {},
        "equipment_gap": {
            "counts": gap.get("counts") or {},
            "notes": gap.get("notes") or [],
            "conclusion": gap.get("conclusion"),
            "items": gap.get("items") or {},
        },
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
    print(f"Wrote {args.out} ({args.out.stat().st_size:,} bytes): {len(payload['items'])} craft items, "
          f"{len(payload['craft_only_ids'])} craft-only, gap {len(payload['equipment_gap']['items'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
