#!/usr/bin/env python3
"""Build the live cDropTable monster-drop overlay (data/monster_live_drops.json).

Why this file exists
--------------------
``data/gem_loot_finder.json`` monster drops come from the historical guild CSV
(``GEM_monster_drops_full.csv``). The live client drop table (cDropTable in the
live PatchTable) has newer pools with more items and current rates. Example:
Elite Muertos El Scout has 17 drops in the live table but only 4 in the old CSV
(Relic Piece, Idge Armor Blueprint Piece, Expert EXP Card, the eight "of the
Dead" Epic gear pieces, the summon tickets ... are missing in the old CSV).

The web app keeps the canonical dataset untouched (item/monster counts stay the
same) and overlays this file at boot, the same way the weekly dungeon and Rion
Dungeon overlays work.

Inputs (read-only)
------------------
* ``data/research/native_drop_pipeline/native_drop_records.json`` (tracked) -
  ``live_candidate_rows``: the 12,293 decoded live cDropTable rows as CSV rows
  (monster_id, item_id, item, item_type, item_category, item_grade,
  displayed_rate, drop_key), plus ``codex_monster_block_mappings`` (native
  monster MID -> live CSV block Monster_ID, with the block's drop keys) and
  ``monster_records`` (``drop_index`` per native MID). Monsters stored under a
  native MID get the same live pool as their live CSV block.
* ``data/gem_loot_finder.json`` - app monster IDs (to map and validate).
* ``data/research/native_drop_pipeline/combined_drop_research.csv`` (optional,
  untracked research CSV) - when present, its live rows must match
  ``live_candidate_rows`` row for row.
* ``PatchTable_latest.bin`` (optional, not tracked) - when present, the
  cDropTable rows for every used drop key must match the decoded native drop
  rows row for row (checked with
  ``tools/build_rion_dungeon_audit.parse_workspace_drop_rows``). A mismatch
  prints an error and exits with code 1: the overlay is stale and needs a new
  live capture before release.

Rules
-----
* One entry per (monster, item): the highest live rate wins (same rule as
  ``build_loot_finder_data.load_drops_csv``).
* A Monster Piece row whose piece name is not the monster's own name is removed
  (shared codex-pool bleed, same rule as ``build_loot_finder_data.py``).
* Every overlay monster must exist in ``data/gem_loot_finder.json`` monsters.

Output: ``data/monster_live_drops.json`` (schema ``gem_index.monster_live_drops.v1``)
    ``monsters``: {"<monster id>": {"live_monster_id", "native_mids",
                  "drop_keys", "drops": [{item_id, name_en, type, category,
                  rarity, rate_pct}]}}
    ``drop_items``: {"<item id>": {name_en, type, category, rarity}} for every
                  item in the overlay pools (the UI adds items missing from the
                  catalog).

Note: the counts recorded here (537 overlay monsters, 12,808 rows, 702 drop
items) are asserted by tests/test_live_monster_drops.py; update those numbers
with a new live capture.

Usage::

    python tools/build_live_monster_drops.py
    python tools/build_live_monster_drops.py --out C:/temp/preview.json
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMBINED_CSV = ROOT / "data" / "research" / "native_drop_pipeline" / "combined_drop_research.csv"
NATIVE_RECORDS = ROOT / "data" / "research" / "native_drop_pipeline" / "native_drop_records.json"
APP_DATA = ROOT / "data" / "gem_loot_finder.json"
PATCHTABLE = ROOT / "PatchTable_latest.bin"
OUT = ROOT / "data" / "monster_live_drops.json"
SCHEMA = "gem_index.monster_live_drops.v1"
LIVE_SOURCES = ("Live", "Live + Historical")


def read_text(path: Path) -> str:
    raw = path.read_bytes()
    for enc in ("cp949", "utf-8-sig", "utf-8"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def live_rows_from_native(native: dict) -> list[dict]:
    """The decoded live cDropTable rows (same rows as the live part of the research CSV)."""
    rows = []
    for r in native.get("live_candidate_rows", []):
        raw = r.get("displayed_rate")
        if raw is None or raw == "":
            continue
        rows.append({
            "monster_id": str(r.get("monster_id") or "").strip(),
            "monster": (r.get("monster") or "").strip(),
            "item_id": str(r.get("item_id") or "").strip(),
            "item": (r.get("item") or "").strip(),
            "item_type": (r.get("item_type") or "").strip(),
            "item_category": (r.get("item_category") or "").strip(),
            "item_grade": (r.get("item_grade") or "").strip(),
            "rate": float(raw),
        })
    if not rows:
        raise RuntimeError("native_drop_records.json has no live_candidate_rows")
    return rows


def verify_combined_csv(path: Path, live_rows: list[dict]) -> dict:
    """When the research CSV is present, its live rows must equal the native live rows."""
    if not path.is_file():
        return {"combined_csv_present": False, "combined_csv_rows": 0, "combined_csv_matches": None}
    rows = list(csv.DictReader(io.StringIO(read_text(path))))
    csv_live = [r for r in rows if (r.get("Data source") or "").strip() in LIVE_SOURCES]

    def sig(monster_id: str, item_id: str, rate: str) -> tuple:
        return (monster_id.strip(), int(item_id), round(float(rate), 6))

    native_sig = Counter(sig(r["monster_id"], r["item_id"], r["rate"]) for r in live_rows)
    csv_sig = Counter(sig(r["Monster ID"], r["Item ID"], r["Drop rate %"]) for r in csv_live)
    matches = native_sig == csv_sig
    if not matches:
        missing = list((native_sig - csv_sig).items())[:5]
        extra = list((csv_sig - native_sig).items())[:5]
        raise RuntimeError(
            "combined_drop_research.csv live rows differ from native live_candidate_rows "
            f"(native={len(live_rows)}, csv={len(csv_live)}, missing={missing}, extra={extra})"
        )
    return {"combined_csv_present": True, "combined_csv_rows": len(csv_live), "combined_csv_matches": True}


def rel_str(path: Path) -> str:
    try:
        return path.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return str(path)


def check_patchtable(path: Path, keys: set[int], native: dict) -> dict:
    """Compare PatchTable_latest.bin cDropTable rows with native records for the used keys."""
    if not path.is_file():
        return {"patchtable_present": False, "keys_checked": 0, "mismatched_keys": []}
    sys.path.insert(0, str(ROOT / "tools"))
    import build_rion_dungeon_audit as rion  # noqa: E402

    workspace = rion.parse_workspace_drop_rows(path)
    native_rows: dict[int, list[dict]] = defaultdict(list)
    for row in native.get("drop_rows", []):
        native_rows[int(row["drop_key"])].append(row)

    def ws_sig(rows: list[dict]):
        return sorted(
            (r["sub_key"], r["drop_type"], r["raw_rate"], tuple(r["items"])) for r in rows
        )

    def native_sig(rows: list[dict]):
        return sorted(
            (
                r["sub_key"],
                r["drop_type"],
                r["raw_rate"],
                tuple(s["native_item_id"] for s in r["slot_items"] if s.get("native_item_id")),
            )
            for r in rows
        )

    mismatched = []
    checked = 0
    for key in sorted(keys):
        if key not in workspace:
            mismatched.append(key)
            continue
        checked += 1
        if ws_sig(workspace[key]) != native_sig(native_rows.get(key, [])):
            mismatched.append(key)
    return {
        "patchtable_present": True,
        "patchtable_sha256": rion.sha256_file(path),
        "keys_checked": checked,
        "mismatched_keys": mismatched,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--native", type=Path, default=NATIVE_RECORDS)
    ap.add_argument("--app-data", type=Path, default=APP_DATA)
    ap.add_argument("--combined", type=Path, default=COMBINED_CSV,
                    help="optional research CSV; when present its live rows are verified against the native rows")
    ap.add_argument("--patchtable", type=Path, default=PATCHTABLE)
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args(argv)

    native = json.loads(args.native.read_text(encoding="utf-8"))
    app = json.loads(args.app_data.read_text(encoding="utf-8"))
    app_monsters = {str(m["id"]): m for m in app.get("monsters", [])}
    app_item_ids = {str(it["id"]) for it in app.get("items", [])}
    live_rows = live_rows_from_native(native)
    combined_check = verify_combined_csv(args.combined, live_rows)

    # 1) One pool per live CSV Monster_ID (max rate per item id).
    name_by_live_id: dict[str, str] = {}
    best: dict[str, dict[str, dict]] = defaultdict(dict)
    for row in live_rows:
        live_id = row["monster_id"].lstrip("m")
        item_id = row["item_id"]
        if not live_id or not item_id:
            continue
        name_by_live_id.setdefault(live_id, row["monster"])
        rate = row["rate"]
        item = {
            "item_id": int(item_id),
            "name_en": row["item"],
            "type": row["item_type"],
            "category": row["item_category"],
            "rarity": row["item_grade"] or "Normal",
            "rate_pct": rate,
        }
        pool = best[live_id]
        if item_id not in pool or rate > pool[item_id]["rate_pct"]:
            pool[item_id] = item

    # 2) Remove shared codex-pool bleed: a Monster Piece of another monster.
    codex_cross_removed = 0
    live_pools: dict[str, list[dict]] = {}
    for live_id, pool in best.items():
        own = (name_by_live_id.get(live_id) or "").strip().casefold()
        drops = []
        for item in pool.values():
            if (
                item["category"] == "Monster Piece"
                and item["name_en"].strip().casefold() != own
            ):
                codex_cross_removed += 1
                continue
            drops.append(item)
        drops.sort(key=lambda d: (-d["rate_pct"], d["name_en"].casefold(), d["item_id"]))
        live_pools[live_id] = drops

    # 3) Native monster MID -> live CSV block (codex id) and the block's drop keys.
    codex_drop_keys: dict[str, set[int]] = defaultdict(set)
    codex_native_mids: dict[str, set[int]] = defaultdict(set)
    mid_to_codex: dict[int, str] = {}
    for block in native.get("codex_monster_block_mappings", []):
        codex = str(block.get("codex_monster_id") or "").strip().lstrip("m")
        if not codex:
            continue
        for key in block.get("raw_drop_keys") or []:
            codex_drop_keys[codex].add(int(key))
        for mid in block.get("native_mids") or []:
            mid_to_codex[int(mid)] = codex
            codex_native_mids[codex].add(int(mid))

    native_drop_mids: dict[int, int] = {}
    for record in native.get("monster_records", []):
        mid = record.get("native_monster_index_mid")
        drop_index = int(record.get("drop_index") or 0)
        if mid is not None and drop_index > 0:
            native_drop_mids[int(mid)] = drop_index

    # 4) Overlay entries keyed by app monster id.
    live_id_to_app: dict[str, list[str]] = defaultdict(list)
    for app_id in app_monsters:
        if app_id in live_pools and live_pools[app_id]:
            live_id_to_app[app_id].append(app_id)
    by_native_mid = 0
    for mid in sorted(native_drop_mids):
        app_id = str(mid)
        if app_id not in app_monsters:
            continue
        if app_id in live_id_to_app:
            continue  # already has its own live pool
        codex = mid_to_codex.get(mid)
        if codex and live_pools.get(codex):
            live_id_to_app[codex].append(app_id)
            by_native_mid += 1

    monsters_out: dict[str, dict] = {}
    drop_items: dict[str, dict] = {}
    used_keys: set[int] = set()
    rows_total = 0
    for live_id in sorted(live_id_to_app, key=lambda x: int(x)):
        drops = live_pools[live_id]
        if not drops:
            continue
        keys = sorted(codex_drop_keys.get(live_id, set()))
        used_keys.update(keys)
        for app_id in sorted(live_id_to_app[live_id], key=lambda x: int(x)):
            monsters_out[app_id] = {
                "live_monster_id": f"m{live_id}",
                "native_mids": sorted(codex_native_mids.get(live_id, set())),
                "drop_keys": keys,
                "drops": [dict(d) for d in drops],
            }
            rows_total += len(drops)
        for d in drops:
            drop_items.setdefault(
                str(d["item_id"]),
                {"name_en": d["name_en"], "type": d["type"], "category": d["category"], "rarity": d["rarity"]},
            )

    if not monsters_out:
        raise RuntimeError("no overlay monsters were produced")

    # 5) Validation.
    missing_monsters = [mid for mid in monsters_out if mid not in app_monsters]
    if missing_monsters:
        raise RuntimeError(f"overlay monsters missing from app data: {missing_monsters[:5]}")
    added_items = sorted(iid for iid in drop_items if iid not in app_item_ids)
    table_check = check_patchtable(args.patchtable, used_keys, native)

    payload = {
        "schema": SCHEMA,
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "generated_by": "tools/build_live_monster_drops.py",
        "sources": {
            "native_drop_records": rel_str(args.native),
            "app_data": rel_str(args.app_data),
            "combined_drop_research": rel_str(args.combined) if args.combined.is_file() else None,
            "patchtable": rel_str(args.patchtable) if args.patchtable.is_file() else None,
        },
        "method": (
            "Live cDropTable rows (native_drop_records.json live_candidate_rows, the exact "
            "reconstruction of the live CSV; verified against combined_drop_research.csv when "
            "present) replace the historical-CSV drops for every app monster that has a live "
            "pool, directly or through its native MID block in codex_monster_block_mappings. A "
            "Monster Piece row of another monster is removed. The canonical gem_loot_finder.json "
            "dataset is not changed; the UI overlays this file."
        ),
        "counts": {
            "app_monsters": len(app_monsters),
            "live_csv_monsters": len(live_pools),
            "native_mids_with_drop_index": len(native_drop_mids),
            "overlay_monsters": len(monsters_out),
            "overlay_monsters_by_native_mid": by_native_mid,
            "overlay_rows": rows_total,
            "drop_items": len(drop_items),
            "drop_items_missing_from_catalog": len(added_items),
            "codex_piece_cross_rows_removed": codex_cross_removed,
        },
        "checks": {
            "overlay_monsters_in_app": not missing_monsters,
            "drop_item_ids_missing_from_catalog": [int(x) for x in added_items],
            **combined_check,
            **table_check,
        },
        "drop_items": dict(sorted(drop_items.items(), key=lambda kv: int(kv[0]))),
        "monsters": dict(sorted(monsters_out.items(), key=lambda kv: int(kv[0]))),
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    c = payload["counts"]
    print(
        f"[ok] wrote {args.out}: overlay_monsters={c['overlay_monsters']} rows={c['overlay_rows']} "
        f"drop_items={c['drop_items']} (new for catalog: {c['drop_items_missing_from_catalog']}) "
        f"combined_csv_matches={combined_check['combined_csv_matches']} "
        f"patchtable_keys_checked={table_check['keys_checked']} mismatched={len(table_check['mismatched_keys'])}"
    )
    if table_check["mismatched_keys"]:
        print(
            "[error] PatchTable_latest.bin cDropTable rows differ from native records for keys "
            f"{table_check['mismatched_keys'][:10]} - the live overlay is stale; refresh the live "
            "drop capture (native_drop_records.json) before release.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
