#!/usr/bin/env python3
"""Build the compact character EXP table used by the GEM Index EXP calculator.

Reads ``outputs/k78_progression.json`` (cCharacterExpTable rows exported by
build_k78_hero_pipeline.py) and writes ``web/k78_exp_table_web.json`` with the
columns the browser needs. The raw table is not changed.

Run from the project root:
    PYTHONDONTWRITEBYTECODE=1 python data/research/k78_hero_pipeline/build_k78_exp_table_web.py
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_INPUT = HERE / "outputs" / "k78_progression.json"
DEFAULT_OUT = HERE / "web" / "k78_exp_table_web.json"
EXPECTED_ROWS = 80


def build_payload(input_path: Path, allow_content_drift: bool = False) -> dict:
    source = json.loads(input_path.read_text(encoding="utf-8"))
    raw_rows = source.get("exp_table") or []
    if not raw_rows:
        raise ValueError("cCharacterExpTable has no rows")
    if not allow_content_drift and len(raw_rows) != EXPECTED_ROWS:
        raise ValueError(f"Expected {EXPECTED_ROWS} cCharacterExpTable rows, found {len(raw_rows)}")
    rows = []
    last_level = 0
    last_exp = -1
    for raw in raw_rows:
        level = int(raw["CHARACTER_LEVEL"])
        character_exp = int(raw["CHARACTER_EXP"])
        if level <= last_level:
            raise ValueError(f"EXP table levels must increase: {level} after {last_level}")
        if character_exp < last_exp:
            raise ValueError(f"EXP table totals must not decrease at level {level}")
        last_level = level
        last_exp = character_exp
        rows.append({
            "level": level,
            "tier_type": int(raw.get("TIER_TYPE", 0)),
            "tier_level": int(raw.get("TIER_LEVEL", level)),
            "character_exp": character_exp,
            "family_exp": int(raw.get("FAMILY_EXP", 0)),
        })
    return {
        "schema": "k78_exp_table_web_v1",
        "source": "data/research/k78_hero_pipeline/outputs/k78_progression.json",
        "source_sha256": hashlib.sha256(input_path.read_bytes()).hexdigest(),
        "row_count": len(rows),
        "rows": rows,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument(
        "--allow-content-drift",
        action="store_true",
        help="Accept a different cCharacterExpTable row count from a newer PatchTable (updater builds)",
    )
    args = parser.parse_args()
    payload = build_payload(args.input, allow_content_drift=args.allow_content_drift)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {args.out} ({args.out.stat().st_size:,} bytes): {payload['row_count']} EXP rows")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
