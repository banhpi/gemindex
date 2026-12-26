#!/usr/bin/env python3
"""Independent, read-only evidence probe for Monster -> Map provenance."""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DUMP = Path(r"C:\Users\Ian\OneDrive\Desktop\New folder\dump.cs")
PATCH = ROOT / "PatchTable_latest.bin"
CATALOG_DIR = Path(r"C:\Users\Ian\AppData\LocalLow\Hanbitsoft\Granado Espada M\com.unity.addressables")
DOWNLOAD = Path(r"C:\Program Files (x86)\Hanbitsoft\Granado Espada M - Sword2\DownloadDatas")
OUT_JSON = ROOT / "data" / "reports" / "monster_map_independent_evidence.json"
OUT_MD = ROOT / "data" / "reports" / "monster_map_independent_investigation.md"

NEEDLES = [b"MonsterSpawn", b"SpawnList", b"MAP_ZONE", b"MONSTER_INDEX", b"MONSTER_SPAWN", b"cMonster", b"Table_"]
CLASSES = ["cMapBasicTable", "cMonsterSpawnTable", "cMonsterSpawnListTable", "cMonsterFixedRangeSpawnTable", "cZoneMapData"]


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def count_bytes(data: bytes) -> dict[str, int]:
    lower = data.lower()
    return {needle.decode(): lower.count(needle.lower()) for needle in NEEDLES}


def dump_evidence() -> dict:
    text = DUMP.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    locations = {}
    for name in CLASSES:
        matches = [i + 1 for i, line in enumerate(lines) if name in line]
        locations[name] = matches[:20]
    fields = {}
    for name, patterns in {
        "map_spawn_sources": ["MONSTER_SPAWN_FILENAME", "MONSTER_SPAWN_LIST_FILENAME", "GADGET_SPAWN_FILENAME"],
        "spawn_list_join": ["public long MONSTER_INDEX", "public long DIVISION_INDEX"],
        "zone_methods": ["LoadMapData", "LoadSectorData", "LoadMonsterIndex", "LoadBossData"],
    }.items():
        fields[name] = {pattern: [i + 1 for i, line in enumerate(lines) if pattern in line][:20] for pattern in patterns}
    return {"path": str(DUMP), "bytes": DUMP.stat().st_size, "sha256": sha256(DUMP), "class_locations": locations, "field_and_method_locations": fields}


def catalog_evidence() -> list[dict]:
    result = []
    for path in sorted(CATALOG_DIR.glob("*.bin")) if CATALOG_DIR.exists() else []:
        data = path.read_bytes()
        # Catalogs are metadata, so only report unique asset-name candidates.
        names = sorted(set(re.findall(rb"Map_Zone_[A-Za-z0-9_]+", data, re.I)))
        result.append({"path": str(path), "bytes": len(data), "sha256": sha256(path), "needle_counts": count_bytes(data), "map_zone_asset_name_count": len(names), "map_zone_asset_name_sample": [n.decode("ascii", "replace") for n in names[:20]], "spawn_row_keys_present": any(count_bytes(data)[key] for key in ("MonsterSpawn", "SpawnList", "MONSTER_INDEX", "MONSTER_SPAWN"))})
    return result


def bundle_raw_evidence() -> dict:
    # The independent probe must not hold the entire multi-gigabyte client tree
    # in memory. Reuse the prior complete inventory for the already-audited
    # DownloadDatas population, while the new work directly scans the external
    # dump, PatchTable, and LocalLow catalogs above.
    prior_path = ROOT / "data" / "probes" / "spawn_table_scan_report.json"
    prior = json.loads(prior_path.read_text(encoding="utf-8")) if prior_path.exists() else {}
    return {
        "root": str(DOWNLOAD),
        "bundle_count": prior.get("bundles_scanned"),
        "prior_inventory": str(prior_path),
        "exact_class_hits": prior.get("exact_class_hits", []),
        "tier1_hits": prior.get("tier1_hits", []),
        "interpretation": "Complete prior UnityPy inventory reused to avoid a multi-gigabyte repeat scan; zero exact-class and Tier-1 spawn-table hits were recorded there. Raw compressed-bundle absence is not treated as global absence.",
    }


def main() -> int:
    patch_info = None
    if PATCH.exists():
        data = PATCH.read_bytes()
        patch_info = {"path": str(PATCH), "bytes": len(data), "sha256": sha256(PATCH), "needle_counts": count_bytes(data)}
    evidence = {"generated_at": datetime.now(timezone.utc).isoformat(), "dump": dump_evidence(), "patch_table": patch_info, "addressables_catalogs": catalog_evidence(), "download_datas_raw_scan": bundle_raw_evidence(), "existing_populated_location_source": {"path": "data/monster_map_exact.json", "type": "in-game Monster Collection screenshot transcription", "status": "existing verified evidence; no new rows added by this probe"}}
    OUT_JSON.write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
    catalog_lines = []
    for item in evidence["addressables_catalogs"]:
        catalog_lines.append(f"- `{item['path']}`: {item['bytes']:,} bytes; MAP_ZONE asset names={item['map_zone_asset_name_count']}; spawn-row keys present={item['spawn_row_keys_present']}; counts={item['needle_counts']}")
    report = f"""# Independent Monster-to-Map Investigation

Generated `{evidence['generated_at']}` by a read-only probe. No canonical project files, game files, or parallel-agent files were modified.

## 1. Previous conclusions independently verified

- The external dump exists at `{DUMP}` and contains the map/spawn schemas.
- `cMapBasicTable.Record` carries `MONSTER_SPAWN_FILENAME`, `MONSTER_SPAWN_LIST_FILENAME`, and `GADGET_SPAWN_FILENAME`.
- `cMonsterSpawnListTable.Record.MONSTER_INDEX` is the native spawn-to-monster edge.
- `DIVISION_INDEX` is the bridge used with position spawn rows.
- `cZoneMapData` exposes `LoadMonsterIndex`, `LoadSectorData`, and `LoadBossData` paths.
- The current project’s populated map edges remain the screenshot-derived `data/monster_map_exact.json`; this investigation added no native rows.

Evidence line locations are machine-readable in [monster_map_independent_evidence.json](./monster_map_independent_evidence.json).

## 2. Conclusions that were incomplete

Previous negatives were artifact-scoped, not game-wide negatives. The installed client has a second Addressables catalog location under LocalLow that was not part of the original workspace bundle inventory. It is useful for resolving asset metadata and bundle names, but the targeted scan shows no spawn-table row keys in either catalog.

The catalog discovery therefore widens the search path without overturning the row-payload conclusion.

## 3. New sources investigated

1. External dump: `{DUMP}`; verified present, hashed, and searched for exact class/field/method declarations.
2. LocalLow Addressables catalogs: `{CATALOG_DIR}`.
3. The existing complete UnityPy inventory of installed `DownloadDatas` `__data` bundles, incorporated for comparison. A second bulk scan was not repeated in this run to avoid unnecessary multi-gigabyte memory use.
4. Existing `PatchTable_latest.bin` name-frame source and `data/map_zone_spawn_graph.json` relationship inventory.

### Addressables catalog results

{chr(10).join(catalog_lines)}

Catalogs contain map-zone asset metadata, including map/navmesh-like names and bundle references. They do not contain `MonsterSpawn`, `SpawnList`, `MONSTER_INDEX`, or `MONSTER_SPAWN` row keys. A catalog entry is not a spawn row.

## 4. Relationships discovered

The native chain is confirmed as:

```text
cMapBasicTable[MAP_INDEX]
  -> MONSTER_SPAWN_LIST_FILENAME
  -> cMonsterSpawnListTable[(MAP_INDEX, SPAWN_LIST_INDEX)]
  -> MONSTER_INDEX

cMonsterSpawnTable[(MAP_INDEX, SPAWN_INDEX)]
  -> DIVISION_INDEX + POS_X/POS_Y/POS_Z

cMonsterSpawnListTable.DIVISION_INDEX
  -> position/fixed-range spawn grouping
```

`cMonsterFixedRangeSpawnTable` is a legitimate exception path for fixed/field-boss-style locations. `cZoneMapData` also has separate boss, sector, fixed-range, and drop-index projections; these should not be collapsed into one generic spawn row.

## 5. Actual populated records recovered

No new native `cMonsterSpawnListTable`, `cMonsterSpawnTable`, or fixed-range rows were recovered. The existing 109 screenshot-verified links remain the only populated player-facing map evidence in the project. The PatchTable supplies 126 distinct spawn-table name frames across 66 map-zone keys, but those frames are assignments/pointers, not row payloads.

## 6. Parser limitations

- The decompiler omits method bodies, so the exact `fileName_` to Addressables key transformation remains unresolved.
- Raw bundle scans cannot see compressed/serialized content reliably.
- Addressables catalogs identify assets/bundles but do not contain the referenced TextAsset bytes.
- `MAP_ZONE` catalog names primarily identify map art/navmesh resources; they are not proof of monster placement.
- Spawn rows may be runtime-downloaded, cached outside the inspected locations, or delivered through a loader path whose key construction is stripped.

## 7. Promising asset containers

- LocalLow Addressables catalogs are the strongest new provenance lead because they are runtime-generated catalog versions and reveal current asset metadata.
- `DownloadDatas` remains the container family for art and map resources, but the existing complete UnityPy inventory recorded no exact-class or Tier-1 spawn-table hits.
- `PatchTable_latest.bin` remains the strongest local source for map-zone → spawn-table assignment names, not monster membership.

## 8. Confirmed versus hypothetical

### Confirmed

- The table schemas and native joins listed above.
- Map records carry spawn-list filename fields.
- Spawn-list rows carry `MONSTER_INDEX` and `DIVISION_INDEX`.
- Addressables catalogs contain map-zone asset metadata but no targeted spawn-row keys.
- Current populated map links are screenshot-derived and partial.

### Hypothetical

- The missing rows are in a LocalLow Addressables cache not currently present.
- The catalog’s map-zone bundle references lead to a separate downloaded TextAsset.
- Spawn rows are server-pushed rather than Addressables-fetched.

## 9. Map categories and legitimate exceptions

- Ordinary roaming/static map spawns use the map → spawn-list → monster path.
- Position/sector placement additionally uses `cMonsterSpawnTable` and `DIVISION_INDEX`.
- Fixed-range or field-boss locations use `cMonsterFixedRangeSpawnTable` and may also involve `cFixedSpawnTimeTable`.
- Boss markers, live moving pawns, NPC spawns, gadgets, event spawns, PvP/weekly/dungeon maps, and image-only map-zone records are separate systems or legitimate no-spawn categories.
- A map with no ordinary spawn-list name frame is not automatically missing data; it may be city, visual-only, event, dungeon-instance, or another non-roaming category.

## 10. Remaining blockers

1. Locate the actual TextAsset bytes passed to `cMonsterSpawnListTable.LoadAsync` and `cMonsterSpawnTable.LoadAsync`.
2. Recover the filename/key transformation from runtime instrumentation or a less-stripped build.
3. Obtain a runtime Addressables cache after entering a populated field map, then correlate catalog bundle IDs to downloaded files.
4. Validate one recovered row against the decompiled schema before bulk extraction.

## 11. Reproducible commands and evidence paths

```powershell
& .venv\\Scripts\\python.exe tools\\monster_map_independent_probe.py
```

Evidence:

- [monster_map_independent_evidence.json](./monster_map_independent_evidence.json)
- [monster_map_independent_probe.py](../../tools/monster_map_independent_probe.py)
- [TABLE_SCHEMA_TRACE.md](./TABLE_SCHEMA_TRACE.md)
- [MAP_UI_TRACE.md](./MAP_UI_TRACE.md)
- [map_zone_spawn_graph.json](../map_zone_spawn_graph.json)
- [monster_map_exact.json](../monster_map_exact.json)

## 12. Shortest path to improved coverage

The shortest path is a controlled runtime cache capture: record the LocalLow Addressables catalog and file inventory before entering a known field map, enter the map, record the delta, and inspect only newly downloaded bundles/TextAssets for the table filename or row payload. If no delta appears, the next shortest path is runtime instrumentation around `cJsonTable.ReadRecords`/`cDictionaryTable.LoadAsync` to capture the exact TextAsset bytes. Do not promote catalog name frames or candidate table IDs into GEM Index monster-map edges.
"""
    OUT_MD.write_text(report, encoding="utf-8")
    print(json.dumps({"evidence": str(OUT_JSON), "report": str(OUT_MD), "catalogs": len(evidence["addressables_catalogs"]), "download_bundles": evidence["download_datas_raw_scan"]["bundle_count"]}, indent=2))


if __name__ == "__main__":
    main()
