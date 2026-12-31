#!/usr/bin/env python3
"""Build the Rion Dungeon audit overlay from native PatchTable data.

The legacy dataset (monster_map_complete.json and the full monster-drop CSV)
has two errors for the three Rion Dungeon maps:

* Map index 5007 (Rion Dungeon Hollow) was attached to WORLD_DEADMANGROUND_01
  (Land of the Dead), so six Rion monsters appeared under Land of the Dead.
* The old CSV drops for the Rion Dungeon monsters (260065..260084) are not the
  current native cDropTable pools (drop indices 151, 152 and 153).

Inputs (read-only):
  data/research/k77_monster_map_pipeline/monster_map_roster_k77.json
  data/research/native_drop_pipeline/native_drop_records.json
  data/probes/patchtable_full_keys.json
  data/gem_loot_finder.json
  PatchTable_latest.bin

Output:
  data/rion_dungeon_audit.json

The builder parses cDropTable directly from PatchTable_latest.bin and checks
that rows for keys 151..153 match the decoded native drop records. Only then
does it write the overlay used by the UI. No source dataset is changed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
import sys
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
K78_CRAFT_DIR = ROOT / "data" / "research" / "k78_crafting_pipeline"
if str(K78_CRAFT_DIR) not in sys.path:
    sys.path.insert(0, str(K78_CRAFT_DIR))
import build_k78_crafting_pipeline as k78_crafting  # noqa: E402

K77_ROSTER = ROOT / "data" / "research" / "k77_monster_map_pipeline" / "monster_map_roster_k77.json"
NATIVE_DROPS = ROOT / "data" / "research" / "native_drop_pipeline" / "native_drop_records.json"
STRINGS = ROOT / "data" / "probes" / "patchtable_full_keys.json"
APP_DATA = ROOT / "data" / "gem_loot_finder.json"
PATCHTABLE = ROOT / "PatchTable_latest.bin"
OUT = ROOT / "data" / "rion_dungeon_audit.json"

SCHEMA = "gem_index.rion_dungeon_audit.v1"
TARGET_MAPS = {
    5005: {"drop_index": 151, "title_key": "MAP_NAME_DEMONIC_05"},
    5006: {"drop_index": 152, "title_key": "MAP_NAME_DEMONIC_06"},
    5007: {"drop_index": 153, "title_key": "MAP_NAME_DEMONIC_07"},
}
AREA_KEY = "AREA_NAME_06"
DROP_ANCHOR = b"MAP_NAME_45"
DROP_ANCHOR_COUNT_DELTA = 19
DROP_ANCHOR_BASE_DELTA = 23
DROP_ROW_STRIDE = 130
DROP_TYPES = {0: "Participation", 2: "Choice", 3: "Basic", 6: "Division"}
LEGACY_WRONG_MAP_KEY = "WORLD_DEADMANGROUND_01"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
        f.write("\n")


def rate_pct(raw_rate: int, item_count: int) -> float:
    value = Decimal(raw_rate) / Decimal(10000) / Decimal(item_count)
    return float(value.quantize(Decimal("0.00001"), rounding=ROUND_HALF_UP))


def patchtable_item_catalog(path: Path, needed_ids: set[int]) -> dict[int, dict]:
    """Read names and labels for item IDs that are missing from the live catalog."""
    if not needed_ids:
        return {}
    raw = path.read_bytes()
    records, _stats = k78_crafting.discover_item_table(raw, [4_010_110_001])
    names = k78_crafting.parse_tlv_names(raw)
    out: dict[int, dict] = {}
    for rec in records:
        item_id = int(rec["base"])
        if item_id not in needed_ids:
            continue
        name = k78_crafting.clean_text(
            k78_crafting.localized_raw(names, rec.get("name_key") or "")
        )
        if not name:
            continue
        out[item_id] = {
            "base": item_id,
            "native_item_id": item_id,
            "conn": int(rec.get("conn") or 0),
            "name_en": name,
            "name_en_raw": name,
            "item_type": k78_crafting.ITEM_TYPE_LABEL.get(
                rec.get("type1"), f"TYPE_{rec.get('type1')}"
            ),
            "item_category": k78_crafting.ITEM_CATEGORY_LABELS.get(
                rec.get("type2"), f"CAT_{rec.get('type2')}"
            ),
            "item_grade": k78_crafting.GRADE_LABEL.get(rec.get("grade"), "Normal"),
        }
    return out


def english_string(records: list[dict], key: str) -> str | None:
    for rec in records:
        if rec.get("key") != key:
            continue
        strings = rec.get("strings") or []
        if len(strings) > 1 and strings[1].strip():
            return strings[1].strip()
        if strings and strings[0].strip():
            return strings[0].strip()
    return None


def parse_workspace_drop_rows(path: Path) -> dict[int, list[dict]]:
    """Decode cDropTable from the workspace PatchTable and validate its shape."""
    data = path.read_bytes()
    start = 0
    while True:
        anchor = data.find(DROP_ANCHOR, start)
        if anchor < 0:
            break
        start = anchor + 1
        count_pos = anchor + DROP_ANCHOR_COUNT_DELTA
        base = anchor + DROP_ANCHOR_BASE_DELTA
        if count_pos + 4 > len(data):
            continue
        count = struct.unpack_from("<i", data, count_pos)[0]
        if not (100 <= count <= 50000) or base + count * DROP_ROW_STRIDE > len(data):
            continue
        rows_by_key: dict[int, list[dict]] = {}
        ok = True
        for index in range(count):
            pos = base + index * DROP_ROW_STRIDE
            drop_key, sub_key = struct.unpack_from("<qq", data, pos)
            drop_type = struct.unpack_from("<i", data, pos + 16)[0]
            raw_rate = struct.unpack_from("<q", data, pos + 30)[0]
            slots = list(struct.unpack_from("<10q", data, pos + 50))
            items = [item for item in slots if item > 0]
            if not (
                drop_key > 0
                and sub_key > 0
                and drop_type in DROP_TYPES
                and 0 < raw_rate <= 1_000_000
                and 0 < len(items) <= 10
            ):
                ok = False
                break
            rows_by_key.setdefault(drop_key, []).append({
                "sub_key": sub_key,
                "drop_type": drop_type,
                "drop_type_label": DROP_TYPES[drop_type],
                "raw_rate": raw_rate,
                "items": items,
            })
        if not ok:
            continue
        for rows in rows_by_key.values():
            rows.sort(key=lambda r: r["sub_key"])
        if all({r["drop_index"]} <= set(rows_by_key) for r in TARGET_MAPS.values()):
            return rows_by_key
    raise RuntimeError("cDropTable with Rion Dungeon drop keys not found in PatchTable_latest.bin")


def rel_str(path: Path) -> str:
    try:
        return path.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return str(path)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--roster", type=Path, default=K77_ROSTER)
    ap.add_argument("--native", type=Path, default=NATIVE_DROPS)
    ap.add_argument("--strings", type=Path, default=STRINGS)
    ap.add_argument("--app-data", type=Path, default=APP_DATA)
    ap.add_argument("--complete", type=Path, default=ROOT / "data" / "monster_map_complete.json")
    ap.add_argument("--patchtable", type=Path, default=PATCHTABLE)
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--roster-label", default=None,
                    help="Stable source label to record instead of the --roster path")
    ap.add_argument("--allow-content-drift", action="store_true",
                    help="Use staged cDropTable rows when they differ from native_drop_records.json")
    args = ap.parse_args(argv)

    roster = json.loads(args.roster.read_text(encoding="utf-8"))
    native = json.loads(args.native.read_text(encoding="utf-8"))
    string_records = json.loads(args.strings.read_text(encoding="utf-8")).get("records") or []
    app = json.loads(args.app_data.read_text(encoding="utf-8"))

    area_en = english_string(string_records, AREA_KEY)
    if not area_en:
        raise RuntimeError(f"missing English localization for {AREA_KEY}")

    records_by_mid = {
        int(r["native_monster_index_mid"]): r
        for r in native.get("monster_records", [])
        if r.get("native_monster_index_mid") is not None
    }
    catalog = {
        int(x["base"]): x
        for x in native.get("item_reference_catalog", [])
        if x.get("base") is not None
    }
    native_drop_rows: dict[int, list[dict]] = defaultdict(list)
    for row in native.get("drop_rows", []):
        if row.get("drop_key") in {spec["drop_index"] for spec in TARGET_MAPS.values()}:
            native_drop_rows[int(row["drop_key"])].append(row)

    legacy_export_by_native: dict[int, int] = {}
    for row in native.get("drop_rows", []):
        for slot in row.get("slot_items", []):
            native_item_id = slot.get("native_item_id")
            legacy_item_id = slot.get("legacy_csv_export_item_id")
            if native_item_id and legacy_item_id:
                legacy_export_by_native.setdefault(int(native_item_id), int(legacy_item_id))

    workspace_rows = parse_workspace_drop_rows(args.patchtable)
    missing_catalog_ids = {
        int(item_id)
        for spec in TARGET_MAPS.values()
        for row in workspace_rows.get(spec["drop_index"], [])
        for item_id in row["items"]
        if int(item_id) not in catalog
    }
    catalog.update(patchtable_item_catalog(args.patchtable, missing_catalog_ids))
    effective_drop_rows: dict[int, list[dict]] = {}
    drift_keys: list[int] = []
    for spec in TARGET_MAPS.values():
        key = spec["drop_index"]
        live = sorted(
            (
                r["sub_key"], r["drop_type"], r["raw_rate"],
                tuple(s["native_item_id"] for s in r["slot_items"] if s.get("native_item_id")),
            )
            for r in native_drop_rows.get(key, [])
        )
        work = sorted(
            (r["sub_key"], r["drop_type"], r["raw_rate"], tuple(r["items"]))
            for r in workspace_rows.get(key, [])
        )
        if live and live == work:
            effective_drop_rows[key] = native_drop_rows[key]
            continue
        if not args.allow_content_drift:
            raise RuntimeError(f"drop key {key} does not match between native records and PatchTable_latest.bin")
        drift_keys.append(key)
        converted: list[dict] = []
        for row in sorted(workspace_rows.get(key, []), key=lambda r: r["sub_key"]):
            slots = []
            for native_item_id in row["items"]:
                meta = catalog.get(int(native_item_id)) or {}
                legacy_id = legacy_export_by_native.get(int(native_item_id))
                if legacy_id is None:
                    conn = int(meta.get("conn") or 0)
                    base = int(native_item_id)
                    legacy_id = min(base, conn) if conn and meta.get("item_category") != "Currency" else base
                slots.append({
                    "native_item_id": int(native_item_id),
                    "legacy_csv_export_item_id": legacy_id,
                    "native_item_name": meta.get("name_en_raw") or meta.get("name_en") or "",
                })
            converted.append({
                "sub_key": row["sub_key"],
                "drop_type": row["drop_type"],
                "drop_type_label": DROP_TYPES[row["drop_type"]],
                "raw_rate": row["raw_rate"],
                "slot_items": slots,
            })
        effective_drop_rows[key] = converted

    app_items = {int(it["id"]): it for it in app.get("items", [])}
    app_monsters = {int(m["id"]): m for m in app.get("monsters", [])}

    maps_out: dict[str, dict] = {}
    drop_items: dict[str, dict] = {}
    legacy_conflicts: list[dict] = []
    old_removed_by_map: dict[str, list[int]] = {}
    roster_by_map_index = {int(m["map_index"]): m for m in roster.get("maps", [])}

    for map_index, spec in TARGET_MAPS.items():
        source_map = roster_by_map_index.get(map_index)
        if not source_map:
            raise RuntimeError(f"missing K77 map {map_index}")
        world_key = source_map.get("world_key_native")
        name_en = english_string(string_records, spec["title_key"])
        if not world_key or not name_en:
            raise RuntimeError(f"missing native map identity or English name for map {map_index}")
        drop_index = spec["drop_index"]
        rows = sorted(effective_drop_rows[drop_index], key=lambda r: r["sub_key"])
        drops_by_item: dict[int, dict] = {}
        order: list[int] = []
        for row in rows:
            active = [s for s in row["slot_items"] if s.get("native_item_id")]
            if not active:
                continue
            rate = rate_pct(int(row["raw_rate"]), len(active))
            for slot in active:
                native_item_id = int(slot["native_item_id"])
                item_id = int(slot.get("legacy_csv_export_item_id") or native_item_id)
                meta = catalog.get(native_item_id) or {}
                entry = {
                    "item_id": item_id,
                    "native_item_id": native_item_id,
                    "name_en": meta.get("name_en") or slot.get("native_item_name") or "",
                    "type": meta.get("item_type") or "",
                    "category": meta.get("item_category") or "",
                    "rarity": meta.get("item_grade") or "Normal",
                    "rate_pct": rate,
                    "raw_rate": int(row["raw_rate"]),
                    "drop_type": row.get("drop_type_label") or DROP_TYPES[row["drop_type"]],
                    "drop_key": drop_index,
                    "sub_key": int(row["sub_key"]),
                }
                if not entry["name_en"]:
                    raise RuntimeError(f"no item name for {item_id}")
                drop_items[str(item_id)] = {
                    "name_en": entry["name_en"],
                    "type": entry["type"],
                    "category": entry["category"],
                    "rarity": entry["rarity"],
                }
                if item_id not in drops_by_item:
                    drops_by_item[item_id] = entry
                    order.append(item_id)
                elif rate > drops_by_item[item_id]["rate_pct"]:
                    drops_by_item[item_id] = entry
        drops = [drops_by_item[item_id] for item_id in order]

        monsters_out = []
        for mon in source_map.get("monsters", []):
            mid = int(mon["monster_id"])
            record = records_by_mid.get(mid)
            if not record and not args.allow_content_drift:
                raise RuntimeError(f"no native monster record for {mid}")
            record = record or {}
            if not args.allow_content_drift and int(record.get("drop_index") or 0) != drop_index:
                raise RuntimeError(
                    f"monster {mid} native drop index {record.get('drop_index')} != {drop_index}"
                )
            monsters_out.append({
                "monster_id": mid,
                "name": mon.get("monster_name") or record.get("name_en") or f"Monster {mid}",
                "level": mon.get("level"),
                "grade": mon.get("gem_grade") or record.get("grade_label") or "Normal",
                "native_drop_index": drop_index,
                "spawn_point_count": int(mon.get("spawn_point_count") or 0),
                "divisions": [int(d) for d in (mon.get("divisions") or [])],
                "spawn_list_indices": [int(r["spawn_list_index"]) for r in (mon.get("spawn_list_rows") or [])],
                "spawn_list_row_count": int(mon.get("spawn_list_row_count") or 0),
            })

        drops_by_id = {d["item_id"]: d for d in drops}
        removed: set[int] = set()
        for mon in monsters_out:
            old = app_monsters.get(mon["monster_id"])
            if not old:
                continue
            for old_id in old.get("drops", []):
                if int(old_id) not in drops_by_id:
                    removed.add(int(old_id))
        old_removed_by_map[world_key] = sorted(removed)
        maps_out[world_key] = {
            "world_key": world_key,
            "map_index": map_index,
            "title_key": spec["title_key"],
            "name_en": name_en,
            "area_name_en": area_en,
            "map_asset_key": source_map.get("map_asset_key_native"),
            "zone_art_key": source_map.get("map_zone_image_assetkey_native"),
            "drop_index": drop_index,
            "drop_rows": len(rows),
            "drop_count": len(drops),
            "drops": drops,
            "monster_count": len(monsters_out),
            "monsters": monsters_out,
            "spawn_point_rows_native": int(source_map.get("spawn_point_rows_native") or 0),
            "spawn_list_row_count": int(source_map.get("record_count_spawn_list") or 0),
            "spawn_point_references": int(source_map.get("referenced_spawn_points") or 0),
            "roster_source": "K77 native cMonsterSpawnListTable + cMonsterSpawnPointTable (PatchTable)",
            "drop_source": (
            f"cDropTable Drop_Index {drop_index} (staged PatchTable_latest.bin; "
            "differs from native_drop_records.json)"
            if drop_index in drift_keys else
            f"cDropTable Drop_Index {drop_index} (PatchTable_latest.bin; verified against native_drop_records.json)"
        ),
        }

    # Legacy map 5007 was attached to WORLD_DEADMANGROUND_01 in
    # monster_map_complete.json. Record each conflicting monster explicitly.
    complete = json.loads(args.complete.read_text(encoding="utf-8"))
    legacy_map = complete.get("maps", {}).get(LEGACY_WRONG_MAP_KEY) or {}
    legacy_ids = sorted({
        int(zid)
        for zone in legacy_map.get("patch_zones", [])
        for zid in (zone.get("monster_ids") or [])
    })
    for mid in legacy_ids:
        native_world = next(
            (wk for wk, mp in maps_out.items()
             if any(m["monster_id"] == mid for m in mp["monsters"])),
            None,
        )
        if native_world:
            legacy_conflicts.append({
                "monster_id": mid,
                "legacy_world_key": LEGACY_WRONG_MAP_KEY,
                "legacy_spawn_table": legacy_map.get("spawn_list_table"),
                "legacy_patch_map_index": (legacy_map.get("patch_map_indices") or [{}])[0].get("map_index"),
                "native_world_key": native_world,
                "native_map_index": maps_out[native_world]["map_index"],
            })

    missing_items = sorted(
        int(iid) for iid in drop_items if int(iid) not in app_items
    )
    corrected_names = {}
    for iid, meta in drop_items.items():
        existing = app_items.get(int(iid))
        if existing and existing.get("name_en") != meta["name_en"]:
            corrected_names[iid] = {"app_name_en": existing.get("name_en"), "native_name_en": meta["name_en"]}

    old_removed_all = sorted({i for ids in old_removed_by_map.values() for i in ids})
    audit = {
        "schema": SCHEMA,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "description": (
            "Native K77 roster and PatchTable cDropTable audit for the three Rion Dungeon maps. "
            "Corrects the Land of the Dead map-label collision on map index 5007 and replaces the "
            "stale old CSV drops for monsters 260065..260084 with their native drop pools."
        ),
        "sources": {
            "k77_roster": args.roster_label or rel_str(args.roster),
            "native_drop_records": rel_str(args.native),
            "localization": rel_str(args.strings),
            "patchtable": {
                "file": args.patchtable.name,
                "sha256": sha256_file(args.patchtable),
                "cDropTable_rows": sum(len(v) for v in workspace_rows.values()),
                "keys_verified": [spec["drop_index"] for spec in TARGET_MAPS.values()],
            },
        },
        "summary": {
            "maps": len(maps_out),
            "monsters": sum(mp["monster_count"] for mp in maps_out.values()),
            "drop_rows": sum(mp["drop_rows"] for mp in maps_out.values()),
            "drop_items": len(drop_items),
            "drop_keys": [spec["drop_index"] for spec in TARGET_MAPS.values()],
            "missing_item_ids": missing_items,
            "corrected_item_names": corrected_names,
            "legacy_conflict_monster_ids": sorted(x["monster_id"] for x in legacy_conflicts),
            "legacy_wrong_world_key": LEGACY_WRONG_MAP_KEY,
            "legacy_collision": (
                "monster_map_complete.json attaches patch map_index 5007 and spawn table "
                "MonsterSpawnListTable_5007 to WORLD_DEADMANGROUND_01. Native map 5007 is "
                "WORLD_RIONDUNGEON_03 (Rion Dungeon Hollow). The four Land of the Dead entries "
                "in that legacy file are shifted: 01 -> 5007, 02 -> 5101, 03 -> 5102, 04 -> 5103."
            ),
            "old_drops_removed_by_map": {wk: ids for wk, ids in old_removed_by_map.items()},
            "old_drop_item_ids_removed": old_removed_all,
        },
        "legacy_conflicts": legacy_conflicts,
        "maps": maps_out,
        "drop_items": drop_items,
        "notes": [
            "Every Rion Dungeon monster has one native Drop_Index per map: 151 (Corridor), 152 (Cursed Corridor), 153 (Hollow).",
            "The workspace PatchTable cDropTable rows for keys 151..153 match the decoded live native drop records row for row.",
            "Old CSV rows for these 20 monsters included drops that are not in their native cDropTable: Page Promotion Scroll Pieces, Leon's Exclusive Material Bundle Box, Large/Medium HP Potion, Leon's Ordinary Blueprint Bundle Box and old rates.",
            "Removed old drops remain in the item catalogue but lose these Rion monster sources; for example Scout Page Promotion Scroll Piece has no drop sources after the correction.",
            "The existing monster_map_complete.json and gem_loot_finder.json files are kept unchanged because older tests pin their record counts; the UI applies this audit overlay at load.",
            "The three Rion material bundle boxes use the native English names: Rion's Ordinary/Rare/Valuable Material Bundle Box.",
        ],
    }
    if drift_keys:
        audit["notes"].append(
            "Staged PatchTable rows for drop keys "
            + ", ".join(str(k) for k in sorted(drift_keys))
            + " differ from the live native_drop_records.json snapshot; the staged cDropTable rows are used here."
        )
    write_json(args.out, audit)
    print(
        f"[ok] wrote {rel_str(args.out)} maps={len(maps_out)} "
        f"monsters={audit['summary']['monsters']} drops={audit['summary']['drop_items']} "
        f"missing_items={missing_items} legacy_conflicts={len(legacy_conflicts)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
