# K64 Validation Report — Wiki Decoder Exact Drop-Relationship Verification

- Task: K64
- Built: 2026-12-22 (UTC)
- Canonical data modified: **no**
- Deliverable directory: `data/kilo_wiki_decoder_verification/`

## 1. Scope

K64 verifies exact drop relationships between the authoritative CP949 CSV
(`GEM_monster_drops(Monster drops).csv`) and the cached wiki decoder, plus the
drop-rate conversion audit, provenance audit, and unresolved identity pairs
inventory. This is the required baseline referenced by the K65 work.

No canonical Global, `gem_entities.json`, `gem_loot_finder.json`, decoder, or wiki
cache file was modified. Original wiki source records were preserved. No
wiki→native promotion, no fabricated identities, no Git init/publish.

## 2. Deliverables

| File | Purpose |
|---|---|
| `decoder_verification_report.md` | 5 verification steps and findings |
| `exact_drop_pair_comparison.json` | CSV vs wiki pair counts and sets |
| `drop_rate_conversion_audit.json` | Rate storage formats + Charlotte's Ambush case |
| `provenance_audit.md` | Authoritative sources, classification scheme, gaps |
| `unresolved_identity_pairs.json` | Unresolved pair inventory + Charlotte's Ambush |
| `validation_report.md` | This report |

Reproducible generator: `data/research/k64_build_deliverables.py`.

## 3. Test results

| Suite | Result |
|---|---|
| `tests/test_k64_wiki_decoder_verification.py` | **8/8 passed** |

Tests cover decoder structure counts (43 maps, 233 names seen, 228 resolved, 5
unresolved), exact pair-count comparison, set consistency, Charlotte's Ambush rate
audit, unresolved identity pairs, provenance audit wording, and canonical dataset
integrity.

## 4. Decoder verification results

### Step 1 — Decoder structure

| Check | Value |
|---|---:|
| Wiki maps fetched | 43 |
| Wiki maps with data | 43 |
| Fetch failures | 13 (10 weekly dungeons + Dr. Torsche's Lab, Los Toldos, Land of the Dead Night x2) |
| Internal names seen | 233 |
| Internal names resolved | 228 |
| Unresolved internal names | 5 (`MONSTER_NAME_243`, `MONSTER_NAME_836`–`839`) |
| Slug → world_key mappings | 43 |
| World keys with level band | 39 |
| World keys with zone spawns | 39 |
| Item → zones mappings | 379 |
| mc.mons entries | 272 |
| mc.mons entries with image-path `name` (defect) | 272/272 |
| Zone monsters | 436 |
| Zone entries valid (display name + image) | 436/436 |

The mc.mons field-index defect is cosmetic: internal_name, Monster_ID joins,
levels, grades, images, and drop data are unaffected. The corrected extraction is
published under K65 (`data/kilo_decoder_identity_repair/corrected_wiki_extraction.json`);
this K64 report does not alter canonical or decoder files.

### Step 2 — Exact drop-pair comparison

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

CSV rows: 9,953; CSV monster IDs: 410; CSV item IDs: 1,105; duplicate pairs: 69
(75 extra rows).

Ambiguity is explicit and bounded: 147 ambiguous internal names in the decoder;
those appearing in zone entries with drops expand to 15,042 pairs; names occurring
only in mc.mons/boss/global entries without drops contribute 0 pairs. CSV is keyed
by numeric Monster_ID (no ambiguity expansion). Exact matches rise from 400 to
1,978 including ambiguity — 1,578 new matches from expansion, not new wiki data.

Reconciliation identities hold:
- 9,478 + 400 = 9,878 (CSV)
- 949 + 400 = 1,349 (wiki unambiguous)
- 7,900 + 1,978 = 9,878 (CSV incl. ambiguity)
- 14,413 + 1,978 = 16,391 (wiki incl. ambiguity)

CSV-side identity gaps: 1,331 pairs have a monster not in `gem_entities.json`;
5,898 pairs have an ambiguous String_Key monster; 86 wiki unambiguous pairs have
an item not in `gem_loot_finder.json`. All CSV item IDs are in glf (0 missing).

### Step 3 — Drop rate conversion audit

- CSV rate storage: fraction (e.g. 0.00004 = 4e-05).
- glf rate storage: fraction (e.g. 4e-05).
- Wiki rate storage: percent (e.g. 0.0004% = 4e-06); ×100 conversion.
- CSV rate range: 1e-05 .. 100.

### Charlotte's Ambush (item 4010150004)

| Source | Monster | Level | Rate |
|---|---|---:|---:|
| CSV | Puppy Panzer (10433) | 88 | 4e-05 |
| CSV | Twins Head (10483) | 95 | 4e-05 |
| glf | Puppy Panzer (10433) | 88 | 4e-05 |
| glf | Twins Head (10483) | 95 | 4e-05 |

glf `source_verified: true`, `total_sources: 2`. CSV and glf agree at 4e-05.
Task-reported wiki rate 0.0004% (4e-06) implies a 10x difference. Wiki-side
monster IDs are unknown and wiki rates are not present in the cached wiki pages,
so the difference is **UNRESOLVED** and is **not assumed regional**. No
wiki→native promotion performed.

### Step 4 — Provenance audit

- Drop rates and item↔monster authority: CP949 CSV (member-pulled); GEM_Loot_Info.xlsx fallback for item identities only.
- Monster↔map verified bridge: `data/monster_map_exact.json` (screenshots).
- PatchTable: `patchtable_records_full.json` has spawn records only; `patchtable_parsed.json` has settings only; no drop records; cDropTable dump exists but no records in local PatchTable.bin.
- Per-item stats unavailable locally; 165 no-drop glf items are Unverified.
- Classification: CSV_RECORDED / NATIVE_TABLE_VERIFIED / GAMEPLAY_OBSERVED / UNRESOLVED / CONFLICT (K46 precedent); K64 adds NATIVE_VERIFIED, CROSS_REFERENCED, WIKI_REFERENCE.

### Step 5 — Unresolved identity pairs

- CSV pairs whose monster is not in `gem_entities.json`: 1,331.
- CSV pairs whose monster's String_Key is ambiguous in `gem_entities.json`: 5,898.
- Wiki unambiguous pairs whose item is not in `gem_loot_finder.json`: 86.
- Charlotte's Ambush case is UNRESOLVED (wiki IDs unknown, 10x rate difference not verifiable).

## 5. Canonical integrity checks

| Dataset | Count |
|---|---:|
| `gem_entities.json` monsters | 1,202 |
| `data/gem_loot_finder.json` monsters / items / maps | 1,303 / 1,105 / 63 |
| Wiki decoder maps with data | 43 |
| Decoder internal names seen / resolved | 233 / 228 |
| Decoder item→zone mappings | 379 |

## 6. Limitations

- The mc.mons name defect is documented and corrected in a separate K65 artifact;
  canonical decoder/cache files are intentionally unmodified.
- 101 CSV monster IDs are absent from `gem_entities.json` (K65 audit); 93 remain
  candidates with insufficient evidence, 4 unresolved, 3 variant mismatches, 1
  patchtable-confirmed catalog gap.
- Charlotte's Ambush wiki rate/ID provenance remains UNRESOLVED pending
  wiki-side evidence.

## 7. Reproduction

```powershell
python data/research/k64_build_deliverables.py
python -m pytest tests/test_k64_wiki_decoder_verification.py -q
```

Expected: K64 8/8 tests pass; canonical data unchanged.
