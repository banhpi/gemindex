# K64: Provenance Audit

Built at: `2026-12-22T01:33:26.504376+00:00`  
Canonical data modified: **no**

## Authoritative sources

- Drop rates and item<->monster: CP949 CSV `GEM_monster_drops(Monster drops).csv` (member-pulled, 9,953 rows).
- Item identity fallback: GEM_Loot_Info.xlsx.
- Monster<->map bridge: data/monster_map_exact.json (screenshots).
- PatchTable: data/patchtable_records_full.json (spawn records only, map_index/monster_index; no drop records).
- patchtable_parsed.json: settings only, hex-decoded; no drops.
- cDropTable exists in client code (dump.cs TypeDefIndex 3513) but no records in local PatchTable.bin (negative byte scan).

## Classification scheme

CSV_RECORDED | NATIVE_TABLE_VERIFIED | GAMEPLAY_OBSERVED | UNRESOLVED | CONFLICT (K46 precedent). K64 adds NATIVE_VERIFIED, CROSS_REFERENCED, WIKI_REFERENCE.

## Gaps

- Per-item stats unavailable locally; 165 no-drop glf items are Unverified.
- Wiki rates absent from cached pages; wiki-side IDs unknown.
- 101 CSV monster IDs absent from gem_entities.json (K65 audit).
