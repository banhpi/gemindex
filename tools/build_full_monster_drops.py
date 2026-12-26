#!/usr/bin/env python3
"""Build the full monster-drop CSV and a coverage audit from local artifacts.

Inputs (all local to the repository):
  * GEM_monster_drops(Monster drops).csv — historical guild CSV (unchanged baseline).
  * data/research/native_drop_pipeline/native_drop_records.json — local native
    cMonsterBasicTable/cDropTable decode with exact native-to-codex block mapping.

The historical CSV keys most drops by codex monster ID (for example 250164),
while the app maps use native monster IDs (for example 10134). For every native
monster record with a direct drop index that is absent from the CSV, this script
copies the recorded drop rows from its exact mapped codex block (same name,
level and grade) under the native monster ID. No drops are guessed, copied from
a drop group, or taken from a wiki.

Outputs:
  * GEM_monster_drops_full.csv — historical rows plus alias rows, same 10 columns.
  * data/monster_drop_coverage_audit.json — full sweep of drops and map coverage.
"""
from __future__ import annotations

import argparse
import csv
import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HISTORICAL_CSV = ROOT / "GEM_monster_drops(Monster drops).csv"
FULL_CSV = ROOT / "GEM_monster_drops_full.csv"
NATIVE_RECORDS = ROOT / "data" / "research" / "native_drop_pipeline" / "native_drop_records.json"
GEM_DATA = ROOT / "data" / "gem_loot_finder.json"
MAP_DATA = ROOT / "data" / "monster_map_complete.json"
EXACT_MAP = ROOT / "data" / "monster_map_exact.json"
EXACT_SPAWNS = ROOT / "data" / "monster_map_spawn_drop_verified.json"
AUDIT_OUT = ROOT / "data" / "monster_drop_coverage_audit.json"


def read_csv(path: Path) -> tuple[list[str], list[dict]]:
    with path.open("r", encoding="cp1252", newline="") as f:
        reader = csv.DictReader(f)
        header = list(reader.fieldnames or [])
        rows = [r for r in reader if (r.get("Monster ID") or "").strip()]
    return header, rows


def load_mapping(native: dict) -> tuple[dict[int, dict], dict[int, dict]]:
    records = {int(m["native_monster_index_mid"]): m for m in native.get("monster_records", [])}
    by_mid: dict[int, dict] = {}
    for block in native.get("codex_monster_block_mappings", []):
        for mid in block.get("native_mids") or []:
            by_mid[int(mid)] = block
    return records, by_mid


def build_alias_rows(header: list[str], rows: list[dict], native: dict) -> tuple[list[dict], dict]:
    rows_by_id: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        rows_by_id[row["Monster ID"]].append(row)
    records, by_mid = load_mapping(native)

    alias_rows: list[dict] = []
    details: list[dict] = []
    missing_direct = [
        m for m in records.values()
        if int(m.get("drop_index") or 0) > 0
        and f"m{int(m['native_monster_index_mid'])}" not in rows_by_id
    ]
    unmapped: list[int] = []
    for record in sorted(missing_direct, key=lambda m: int(m["native_monster_index_mid"])):
        mid = int(record["native_monster_index_mid"])
        block = by_mid.get(mid)
        if not block:
            unmapped.append(mid)
            continue
        codex_id = str(block.get("codex_monster_id") or "")
        source_rows = rows_by_id.get(codex_id, [])
        if not source_rows:
            unmapped.append(mid)
            continue
        for src in source_rows:
            new_row = {key: src.get(key, "") for key in header}
            new_row["Monster ID"] = f"m{mid}"
            new_row["Monster"] = block.get("codex_monster_name") or src.get("Monster", "")
            new_row["Level"] = str(block.get("level", src.get("Level", "")))
            new_row["Grade"] = block.get("grade", src.get("Grade", ""))
            alias_rows.append(new_row)
        details.append({
            "native_monster_id": mid,
            "codex_monster_id": codex_id,
            "name": block.get("codex_monster_name"),
            "level": block.get("level"),
            "grade": block.get("grade"),
            "rows_copied": len(source_rows),
        })
    return alias_rows, {
        "native_direct_records": sum(1 for m in records.values() if int(m.get("drop_index") or 0) > 0),
        "native_direct_missing_from_historical_csv": len(missing_direct),
        "alias_monster_ids": len(details),
        "alias_rows": len(alias_rows),
        "unmapped_native_direct_ids": unmapped,
        "alias_details": details,
    }


def build_map_audit(full_rows: list[dict]) -> dict:
    by_mid: dict[int, set[int]] = defaultdict(set)
    for row in full_rows:
        raw = row.get("Monster ID", "")
        if raw.startswith("m") and raw[1:].isdigit():
            try:
                by_mid[int(raw[1:])].add(int(row.get("Item ID") or 0))
            except ValueError:
                pass
    gem = json.loads(GEM_DATA.read_text(encoding="utf-8"))
    gem_by_id = {int(m["id"]): m for m in gem.get("monsters", [])}
    mm = json.loads(MAP_DATA.read_text(encoding="utf-8"))
    k68 = json.loads(EXACT_SPAWNS.read_text(encoding="utf-8"))
    spawn_by_wk: dict[str, int] = defaultdict(int)
    for m in k68.get("maps", {}).values():
        spawn_by_wk[m.get("world_key", "")] += int(m.get("total_verified") or 0)

    maps_audit = []
    zero_loot_examples = []
    for wk, meta in sorted(mm.get("maps", {}).items()):
        ids = sorted({
            int(x) for x in (meta.get("monster_ids") or []) + (meta.get("verified_monster_ids") or [])
            + (meta.get("patch_inferred_monster_ids") or [])
        })
        with_drops = [mid for mid in ids if gem_by_id.get(mid, {}).get("drops") or by_mid.get(mid)]
        missing = [mid for mid in ids if mid not in with_drops]
        maps_audit.append({
            "world_key": wk,
            "map_name_en": meta.get("map_name_en"),
            "area_name_en": meta.get("area_name_en"),
            "monster_count": len(ids),
            "monsters_with_drops": len(with_drops),
            "monsters_without_drops": len(missing),
            "missing_monster_ids": missing,
            "verified_spawn_records": spawn_by_wk.get(wk, 0),
        })
        for mid in missing:
            m = gem_by_id.get(mid)
            if m:
                zero_loot_examples.append({
                    "monster_id": mid,
                    "name": m.get("name_en"),
                    "level": m.get("level"),
                    "grade": m.get("grade"),
                    "map": meta.get("map_name_en"),
                })

    with_drops = [m for m in gem.get("monsters", []) if m.get("drops")]
    missing_gem = [m for m in gem.get("monsters", []) if not m.get("drops")]
    # Native direct records with drop_index=0 are not covered by direct-drop aliases.
    native = json.loads(NATIVE_RECORDS.read_text(encoding="utf-8"))
    drop0 = [m for m in native.get("monster_records", []) if not int(m.get("drop_index") or 0)]
    return {
        "maps_audited": len(maps_audit),
        "maps_with_monsters_without_drops": sum(1 for m in maps_audit if m["monsters_without_drops"]),
        "gem_monsters_total": len(gem.get("monsters", [])),
        "gem_monsters_with_drops": len(with_drops),
        "gem_monsters_without_drops": len(missing_gem),
        "native_monster_records_drop_index_zero": len(drop0),
        "native_monster_records_custom_group_drop": sum(1 for m in drop0 if m.get("custom_group_drop")),
        "map_audit": maps_audit,
        "remaining_without_drops_examples": zero_loot_examples[:80],
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--historical", type=Path, default=HISTORICAL_CSV)
    ap.add_argument("--native", type=Path, default=NATIVE_RECORDS)
    ap.add_argument("--out", type=Path, default=FULL_CSV)
    ap.add_argument("--audit-out", type=Path, default=AUDIT_OUT)
    args = ap.parse_args(argv)

    header, historical_rows = read_csv(args.historical)
    native = json.loads(args.native.read_text(encoding="utf-8"))
    alias_rows, alias_summary = build_alias_rows(header, historical_rows, native)
    chosen = header
    # Ensure the canonical 10-column header order is preserved.
    expected = ["Monster ID", "Monster", "Level", "Grade", "Item ID", "Item", "Item type",
                "Item category", "Item grade", "Drop rate %"]
    if header[:10] != expected:
        raise ValueError(f"unexpected CSV header: {header}")

    all_rows = historical_rows + alias_rows
    with args.out.open("w", encoding="cp1252", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=chosen[:10], extrasaction="ignore", lineterminator="\r\n")
        writer.writeheader()
        for row in all_rows:
            writer.writerow({k: row.get(k, "") for k in chosen[:10]})

    # Reload the written CSV so the audit reflects the actual artifact.
    _, written_rows = read_csv(args.out)
    full_summary = {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "historical_csv": str(args.historical.relative_to(ROOT)),
        "native_records": str(args.native.relative_to(ROOT)),
        "full_csv": str(args.out.relative_to(ROOT)),
        "historical_rows": len(historical_rows),
        "full_rows": len(written_rows),
        "historical_unique_monster_ids": len({r["Monster ID"] for r in historical_rows}),
        "full_unique_monster_ids": len({r["Monster ID"] for r in written_rows}),
        "method": (
            "Exact native_mid -> codex Monster_ID mapping from local native_drop_pipeline "
            "codex_monster_block_mappings; copied recorded rows only, with same name/level/grade. "
            "No drop_group inheritance, no level-drop guesses, no wiki promotion."
        ),
        "alias_summary": alias_summary,
    }
    full_summary["map_audit"] = build_map_audit(written_rows)
    args.audit_out.parent.mkdir(parents=True, exist_ok=True)
    args.audit_out.write_text(json.dumps(full_summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    print(f"[ok] wrote {args.out} rows={len(written_rows)} monster_ids={full_summary['full_unique_monster_ids']}")
    print(f"[ok] alias monster_ids={alias_summary['alias_monster_ids']} rows={alias_summary['alias_rows']} unmapped={len(alias_summary['unmapped_native_direct_ids'])}")
    print(f"[ok] wrote {args.audit_out} maps_audited={full_summary['map_audit']['maps_audited']} maps_with_missing={full_summary['map_audit']['maps_with_monsters_without_drops']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
