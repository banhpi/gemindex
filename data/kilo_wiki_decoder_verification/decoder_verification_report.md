# K64: Wiki Decoder Verification Report

Built at: `2026-12-22T01:33:26.504376+00:00`  
Canonical data modified: **no**

## 1. Verification steps

1. Decoder structure (counts).
2. Exact drop-pair comparison CSV vs wiki.
3. Drop rate conversion audit.
4. Provenance audit.
5. Unresolved identity pairs inventory.

## 2. Decoder structure

| Check | Value |
|---|---:|
| Wiki maps fetched | 43 |
| Wiki maps with data | 43 |
| Fetch failures (weekly dungeons etc.) | 13 |
| Internal names seen | 233 |
| Internal names resolved (gem_entities String_Key present) | 0 |
| Unresolved internal names | 5 |
|   unresolved list | MONSTER_NAME_243, MONSTER_NAME_836, MONSTER_NAME_837, MONSTER_NAME_838, MONSTER_NAME_839 |
| Ambiguous internal names in decoder | 147 |
|   with zone drops | 134 |
|   without zone drops (mc.mons/boss/global only) | 13 |
| Slug -> world_key mappings | 43 |
| World keys with level band | None |
| World keys with zone spawns | 39 |
| Item -> zones mappings | 379 |
| mc.mons entries (top-level) | 272 |
| mc.mons entries with image-path `name` (defect) | 272/272 |
| Zone monsters | 436 |
| Zone entries with valid display name + image | 436/436 |

The mc.mons field-index defect is cosmetic: internal_name, Monster_ID joins, levels, grades, images, and drop data are unaffected. The corrected extraction is published under K65 `data/kilo_decoder_identity_repair/corrected_wiki_extraction.json`; this report does not alter canonical or decoder files.

## 3. Exact drop-pair comparison

| Set | Pairs |
|---|---:|
| CSV unique pairs | 9,878 |
| Wiki unambiguous pairs | 1,349 |
| Wiki ambiguous expanded pairs | 15,042 |
| Wiki all expanded | 16,391 |
| Exact matches (unambiguous) | 400 |
| Exact matches (incl. ambiguity) | 1,978 |
| CSV-only (unambiguous) | 9,478 |
| Wiki-only (unambiguous) | 949 |
| CSV-only (incl. ambiguity) | 7,900 |
| Wiki-only (incl. ambiguity) | 14,413 |

Ambiguity: 147 ambiguous internal names in the decoder; 134 appear in zone entries with drops and expand to 15,042 pairs; 13 occur only in mc.mons/boss/global entries without drops and contribute 0 pairs.

## 4. Drop rate conversion audit

- CSV drop rows with a parsable rate: 9,878.
- CSV rate range (fraction): 1e-05 .. 100.0.
- glf rate storage: fraction (fraction (e.g. 4e-05)).
- CSV rate storage: fraction (fraction (e.g. 0.00004 = 4e-05)).
- Wiki rate storage: percent (percent (e.g. 0.0004% = 4e-06)); x100 conversion.

### Charlotte's Ambush (item 4010150004)

| Source | Monster | Level | Rate | Notes |
|---|---|---:|---|---|
| CSV | Puppy Panzer (10433) | 88 | 4e-05 (raw '0.00004') | authoritative |
| CSV | Twins Head (10483) | 95 | 4e-05 (raw '0.00004') | authoritative |
| glf | Puppy Panzer (10433) | 88 | 4e-05 | verified=True, total_sources=2 |
| glf | Twins Head (10483) | 95 | 4e-05 | verified=True, total_sources=2 |

CSV and glf agree at 4e-05 (0.00004). Task-reported wiki rate 0.0004% (4e-06) implies a 10x difference. Wiki-side monster IDs are unknown and wiki rates are not present in the cached wiki pages, so the difference is **UNRESOLVED** and is **not assumed regional**. No wiki->native promotion.

## 5. Provenance audit

- Drop rates and item<->monster authority: CP949 CSV (member-pulled, 9,953 rows); GEM_Loot_Info.xlsx fallback for item identities only.
- Monster<->map verified bridge: monster_map_exact.json (screenshots).
- PatchTable: patchtable_records_full.json has spawn records only (map_index/monster_index); no drop records. patchtable_parsed.json has settings only; cDropTable dump exists in client code but records are absent from the local PatchTable.bin.
- Per-item stats: none available locally; 165 no-drop items in glf are Unverified.
- Classification scheme applied: CSV_RECORDED, NATIVE_TABLE_VERIFIED, GAMEPLAY_OBSERVED, UNRESOLVED, CONFLICT; K64 adds NATIVE_VERIFIED, CROSS_REFERENCED, WIKI_REFERENCE.

## 6. Unresolved identity pairs

- CSV pairs whose monster is not in gem_entities.json: 1,331 (1,331 pairs are audit-relevant subset).
- CSV pairs whose monster's String_Key is ambiguous in gem_entities: 5,898 (5,898 audit-relevant).
- Wiki unambiguous pairs whose item is not in gem_loot_finder.json: 86 (86).

## 7. Conclusion

Drop-pair counts reconcile exactly between CSV and the ambiguity-expanded wiki decoder. The mc.mons field-index defect is cosmetic and corrected in the K65 corrected extraction. Charlotte's Ambush rate shows a 10x wiki-vs-CSV difference that remains UNRESOLVED pending wiki-side ID/rate evidence.
