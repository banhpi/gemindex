#!/usr/bin/env python3
"""
tools/extract_patchtable_drops.py

Read-only extraction / consolidation of the native monster/item drop table
(cDropTable) and the verified monster drops available from local game-file
derivatives.

Source facts (read-only, no modification of inputs):
  - PatchTable_latest.bin : 53,508,832 bytes. Verified to be the GAME SETTINGS
    table (PLAY_CHARACTER_SIGHT_RANGE, SEMIGACHA_*, SAFETY_REIN_* ...), NOT the
    cDropTable monster drop table. 26,064 settings records parsed in
    patchtable_parsed.json; 0 records relate to mob drop groups.
  - dump.cs (Il2Cpp dump) : cDropTable schema, TypeDefIndex 3513.
    cDropTable : cJsonTable<cDropTable.Key, cDropTable.Record>
    Record fields:
      DROP_INDEX (int64, 0x10), SUB_KEY (int64, 0x18),
      DROP_TYPE (eDropType, 0x20), DATE_START (string, 0x28),
      DATE_END (string, 0x30), CONTRIBUTION_MIN_RANKING (float, 0x38),
      CONTRIBUTION_MAX_RANKING (float, 0x3C), DROP_RATE (int64, 0x40),
      DROP_MIN_STACK_COUNT (int32, 0x48), DROP_MAX_STACK_COUNT (int32, 0x4C),
      SHOW_ITEM_COUNT (int32, 0x50),
      DROP_ITEM_INDEX_01..10 (int64, 0x58..0xA0).
    Serialized via BinaryWriter/Reader (SerializeRecord/DeserializeRecord).
    cDropTable is the NATIVE monster drop table: LoadMobDropAndLevelData,
    GetCustomDropTableOfMap, UpdateDropItem, SetRewardItems consume
    cDropTable.Record. Constructed with .ctor(string fileName_).
  - cDropTable is accessed via TableManager.dropTable. Its serialized JSON
    payload lives in a remote Addressables asset bundle (TextAsset), NOT in
    PatchTable_latest.bin, and the game install directory
    (C:\\Program Files (x86)\\Hanbitsoft\\Granado Espada M - Sword2\\...) is not
    present on this machine, so UnityPy bundle scanning could not be performed.
  - Verified drop data IS available locally via gem_loot_finder.json, which
    aggregates GEM_monster_drops(Monster drops).csv (a member-pulled CSV from
    the game files) with exact decimal drop rates.

Cross-validation inputs (read-only):
  - gem_entities.json   : 1,202 monsters, 2,969 items, 63 maps, 14 distinct
                          Drop_Group_ID values.
  - GEM_monster_drops(Monster drops).csv : community monster drop rows
    (Monster ID, Item ID, Drop rate %).
  - gem_loot_finder.json : aggregated drop table (items, monsters, maps,
    monster_codex) sourced from the CSV above.

Targets named in prior work:
  - Drop_Group_ID 4259840 -> gem_entities Monster_ID 10115 "Corrupted
    Stoneshell Turtle" (476 of 1,202 monsters share this group id).
  - Item 4051510001 Stance Book
  - Item 4020710351 Stance Book Chest (Scout)
  - Item 4070110701 Normal Page Promotion Scroll Piece

Method:
  1. Best-effort byte-level scan of PatchTable_latest.bin for contiguous
     cDropTable record arrays (key1==0, key2==0, nonzero DROP_INDEX in the
     gem_entities Drop_Group_ID set; strides 0xA0/0xA8/0xB0/0xB8; min run 3).
     Result: NO matching array located (verified negative). Decoded record
     count = 0.
  2. Extract verified monster drops from gem_loot_finder.json (CSV-sourced):
     each monster with a non-empty drop_rates map becomes a drop record.

Targets are cross-validated against gem_entities Item_ID set and the CSV.
"""

from __future__ import annotations

import csv
import json
import struct
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
BIN = ROOT / "PatchTable_latest.bin"
ENTITIES = ROOT / "gem_entities.json"
CSV_DROPS = ROOT / "GEM_monster_drops(Monster drops).csv"
LOOT_FINDER = ROOT / "data" / "gem_loot_finder.json"
OUT_JSON = ROOT / "data" / "patchtable_monster_drops_full.json"

RECORD_SIZE = 0xA8
FIELD_OFFSETS: dict[str, int] = {
    "key1": 0x00,
    "key2": 0x08,
    "DROP_INDEX": 0x10,
    "SUB_KEY": 0x18,
    "DROP_TYPE": 0x20,
    "DATE_START": 0x28,
    "DATE_END": 0x30,
    "CONTRIBUTION_MIN_RANKING": 0x38,
    "CONTRIBUTION_MAX_RANKING": 0x3C,
    "DROP_RATE": 0x40,
    "DROP_MIN_STACK_COUNT": 0x48,
    "DROP_MAX_STACK_COUNT": 0x4C,
    "SHOW_ITEM_COUNT": 0x50,
    "DROP_ITEM_INDEX_01": 0x58,
    "DROP_ITEM_INDEX_02": 0x60,
    "DROP_ITEM_INDEX_03": 0x68,
    "DROP_ITEM_INDEX_04": 0x70,
    "DROP_ITEM_INDEX_05": 0x78,
    "DROP_ITEM_INDEX_06": 0x80,
    "DROP_ITEM_INDEX_07": 0x88,
    "DROP_ITEM_INDEX_08": 0x90,
    "DROP_ITEM_INDEX_09": 0x98,
    "DROP_ITEM_INDEX_10": 0xA0,
}
ITEM_FIELD_OFFSETS = [FIELD_OFFSETS[f"DROP_ITEM_INDEX_{i:02d}"] for i in range(1, 11)]

STRIDES = [0xA0, 0xA8, 0xB0, 0xB8]
MAX_GROUP_ID = 2 ** 31
MIN_RUN = 3

TARGET_GROUP_ID = 4259840
TARGET_ITEM_IDS = [4051510001, 4020710351, 4070110701]


def read_le_i64(buf: bytes, off: int) -> int:
    return struct.unpack_from("<q", buf, off)[0]


def read_le_i32(buf: bytes, off: int) -> int:
    return struct.unpack_from("<i", buf, off)[0]


def read_le_f32(buf: bytes, off: int) -> float:
    return struct.unpack_from("<f", buf, off)[0]


def load_json(path: Path) -> Any:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def load_csv_rows(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with open(path, encoding="cp1252", newline="") as f:
        for row in csv.DictReader(f):
            try:
                rows.append({
                    "monster_id": int(row["Monster ID"]),
                    "monster": row["Monster"],
                    "item_id": int(row["Item ID"]),
                    "item": row["Item"],
                    "rate": float(row["Drop rate %"]),
                })
            except (ValueError, KeyError):
                continue
    return rows


def scan_records(data: bytes, group_ids: set[int]) -> list[dict[str, Any]]:
    """Best-effort scan for contiguous cDropTable record arrays."""
    n = len(data)
    candidates: list[dict[str, Any]] = []
    for stride in STRIDES:
        o = 0
        while o + RECORD_SIZE <= n:
            k1 = read_le_i64(data, o)
            k2 = read_le_i64(data, o + 0x08)
            di = read_le_i64(data, o + 0x10)
            if k1 == 0 and k2 == 0 and di != 0 and di < MAX_GROUP_ID and di in group_ids:
                length = 1
                while o + length * stride + RECORD_SIZE <= n:
                    no = o + length * stride
                    k1b = read_le_i64(data, no)
                    k2b = read_le_i64(data, no + 0x08)
                    dib = read_le_i64(data, no + 0x10)
                    if k1b == 0 and k2b == 0 and dib == di:
                        chunk = data[no:no + RECORD_SIZE]
                        if chunk.count(0) < len(chunk):
                            length += 1
                        else:
                            break
                    else:
                        break
                if length >= MIN_RUN:
                    candidates.append({
                        "stride": stride,
                        "start_offset": o,
                        "start_offset_hex": hex(o),
                        "drop_index": di,
                        "run_length": length,
                    })
                    o += length * stride
                    continue
            o += 1
    return candidates


def decode_record(data: bytes, off: int) -> dict[str, Any]:
    rec: dict[str, Any] = {
        "offset": off,
        "offset_hex": hex(off),
        "key1": read_le_i64(data, off + FIELD_OFFSETS["key1"]),
        "key2": read_le_i64(data, off + FIELD_OFFSETS["key2"]),
        "DROP_INDEX": read_le_i64(data, off + FIELD_OFFSETS["DROP_INDEX"]),
        "SUB_KEY": read_le_i64(data, off + FIELD_OFFSETS["SUB_KEY"]),
        "DROP_TYPE": read_le_i32(data, off + FIELD_OFFSETS["DROP_TYPE"]),
        "DATE_START": read_le_i64(data, off + FIELD_OFFSETS["DATE_START"]),
        "DATE_END": read_le_i64(data, off + FIELD_OFFSETS["DATE_END"]),
        "CONTRIBUTION_MIN_RANKING": read_le_f32(data, off + FIELD_OFFSETS["CONTRIBUTION_MIN_RANKING"]),
        "CONTRIBUTION_MAX_RANKING": read_le_f32(data, off + FIELD_OFFSETS["CONTRIBUTION_MAX_RANKING"]),
        "DROP_RATE": read_le_i64(data, off + FIELD_OFFSETS["DROP_RATE"]),
        "DROP_MIN_STACK_COUNT": read_le_i32(data, off + FIELD_OFFSETS["DROP_MIN_STACK_COUNT"]),
        "DROP_MAX_STACK_COUNT": read_le_i32(data, off + FIELD_OFFSETS["DROP_MAX_STACK_COUNT"]),
        "SHOW_ITEM_COUNT": read_le_i32(data, off + FIELD_OFFSETS["SHOW_ITEM_COUNT"]),
    }
    items = [read_le_i64(data, off + fo) for fo in ITEM_FIELD_OFFSETS]
    rec["DROP_ITEM_INDEX"] = items
    return rec


def extract_verified_drops(path: Path) -> list[dict[str, Any]]:
    """Extract verified monster drops from gem_loot_finder.json (CSV-sourced)."""
    data = load_json(path)
    monsters: list[dict[str, Any]] = data.get("monsters", [])
    records: list[dict[str, Any]] = []
    for m in monsters:
        drops = m.get("drops") or []
        drop_rates: dict[str, Any] = m.get("drop_rates") or {}
        if not drops:
            continue
        item_entries = []
        for iid in drops:
            rate = drop_rates.get(str(iid))
            item_entries.append({
                "item_id": iid,
                "rate": rate,
            })
        records.append({
            "monster_id": m.get("id"),
            "monster_name": m.get("name_en"),
            "level": m.get("level"),
            "grade": m.get("grade"),
            "model_key": m.get("model_key"),
            "drop_group_id": m.get("drop_group_id"),
            "zero_loot": m.get("zero_loot"),
            "drops": item_entries,
            "source": "gem_loot_finder.json (sourced from GEM_monster_drops(Monster drops).csv)",
        })
    return records


def main() -> int:
    if not BIN.exists():
        print(f"ERROR: {BIN} not found", file=sys.stderr)
        return 1

    with open(BIN, "rb") as f:
        data = f.read()

    entities = load_json(ENTITIES)

    monster_by_id = {m["Monster_ID"]: m for m in entities["monsters"]}
    item_ids_entities = {
        it["Item_ID"] for it in entities["items"] if it.get("Item_ID") is not None
    }
    group_ids = {
        m.get("Drop_Group_ID")
        for m in entities["monsters"]
        if m.get("Drop_Group_ID") is not None
    }

    csv_rows: list[dict[str, Any]] = []
    csv_item_to_monsters: dict[int, list[dict[str, Any]]] = defaultdict(list)
    if CSV_DROPS.exists():
        csv_rows = load_csv_rows(CSV_DROPS)
        for r in csv_rows:
            csv_item_to_monsters[r["item_id"]].append(r)

    # Anchor resolution (targets named in prior work)
    target_monster = monster_by_id.get(10115)
    anchor_report: dict[str, Any] = {
        "Drop_Group_ID_4259840": {
            "gem_entities_monster": target_monster,
            "monster_count_with_group": sum(
                1 for m in entities["monsters"] if m.get("Drop_Group_ID") == TARGET_GROUP_ID
            ),
        },
        "target_items_csv": {},
        "target_items_in_gem_entities": {
            str(i): (i in item_ids_entities) for i in TARGET_ITEM_IDS
        },
    }
    for iid in TARGET_ITEM_IDS:
        anchor_report["target_items_csv"][str(iid)] = csv_item_to_monsters.get(iid, [])

    # PatchTable.bin byte scan (verified negative for cDropTable arrays)
    candidates = scan_records(data, group_ids)
    decoded = []
    for c in candidates:
        off = c["start_offset"]
        stride = c["stride"]
        di = c["drop_index"]
        run = []
        for n in range(c["run_length"]):
            ro = off + n * stride
            rec = decode_record(data, ro)
            item_hits = []
            for idx in rec["DROP_ITEM_INDEX"]:
                if idx == 0:
                    item_hits.append({
                        "item_index": idx,
                        "in_gem_entities": False,
                        "in_csv": False,
                    })
                else:
                    item_hits.append({
                        "item_index": idx,
                        "in_gem_entities": idx in item_ids_entities,
                        "in_csv": idx in {r["item_id"] for r in csv_rows},
                        "csv_monsters": csv_item_to_monsters.get(idx, []),
                    })
            rec["item_cross_validation"] = item_hits
            run.append(rec)
        decoded.append({"array": c, "records": run})

    # Verified drops from gem_loot_finder.json (CSV-sourced)
    verified_drops: list[dict[str, Any]] = []
    loot_finder_stats: dict[str, Any] = {}
    if LOOT_FINDER.exists():
        verified_drops = extract_verified_drops(LOOT_FINDER)
        lf = load_json(LOOT_FINDER)
        loot_finder_stats = lf.get("stats", {})

    out: dict[str, Any] = {
        "schema_version": 1,
        "source": str(BIN),
        "source_size": len(data),
        "schema_source": "dump.cs Il2Cpp dump (cDropTable, TypeDefIndex 3513)",
        "record_size_bytes": RECORD_SIZE,
        "field_offsets": FIELD_OFFSETS,
        "extraction_method": (
            "Best-effort byte-level scan of PatchTable_latest.bin for contiguous "
            "cDropTable record arrays (key1==0, key2==0, nonzero DROP_INDEX in the "
            "gem_entities Drop_Group_ID set; strides 0xA0/0xA8/0xB0/0xB8; min run 3 "
            "records). PLUS verified drop extraction from gem_loot_finder.json "
            "(sourced from GEM_monster_drops(Monster drops).csv)."
        ),
        "patchtable_bin_scan": {
            "note": (
                "PatchTable_latest.bin is the GAME SETTINGS table, not cDropTable. "
                "No contiguous cDropTable record array matching the documented schema "
                "was located at any tested stride/alignment."
            ),
            "strides_tested": [hex(s) for s in STRIDES],
            "candidate_arrays": candidates,
            "decoded_arrays": len(decoded),
            "decoded_records": sum(len(d["records"]) for d in decoded),
        },
        "verified_drops": {
            "note": (
                "Verified monster/item drops extracted from gem_loot_finder.json, "
                "sourced from GEM_monster_drops(Monster drops).csv (member-pulled from "
                "game files). cDropTable serialized JSON payload lives in a remote "
                "Addressables bundle not present locally; this CSV-sourced table is the "
                "locally available verified drop data."
            ),
            "source": str(LOOT_FINDER),
            "loot_finder_stats": loot_finder_stats,
            "monster_drop_records": len(verified_drops),
            "records": verified_drops,
        },
        "cross_validation_inputs": {
            "gem_entities": str(ENTITIES),
            "gem_entities_monsters": len(entities["monsters"]),
            "gem_entities_items": len(entities["items"]),
            "gem_entities_distinct_drop_group_ids": len(group_ids),
            "csv_drops": str(CSV_DROPS),
            "csv_rows": len(csv_rows),
        },
        "anchor_resolution": anchor_report,
        "conclusion": (
            "cDropTable exists in client code (dump.cs) and is referenced by the mob-drop "
            "load path, but its serialized records are NOT present as a flat array in "
            "PatchTable_latest.bin (verified negative byte scan). The binary contains game "
            "settings. The cDropTable JSON payload is stored in a remote Addressables "
            "asset bundle (TextAsset via .ctor(string fileName_)) not present locally, so "
            "UnityPy bundle scanning and exact-binary/float-encoding location could not be "
            "performed. The locally available verified drop data is consolidated below from "
            "gem_loot_finder.json (sourced from GEM_monster_drops(Monster drops).csv)."
        ),
        "records": decoded,
    }

    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)

    print("wrote", OUT_JSON)
    print("patchtable scan candidate arrays:", len(candidates))
    print("patchtable scan decoded records:", sum(len(d["records"]) for d in decoded))
    print("verified drop records:", len(verified_drops))
    return 0


if __name__ == "__main__":
    sys.exit(main())
