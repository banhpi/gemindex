# K66: Decoder Integration and Native Monster Identity Recovery

- Task: K66
- Date: 2026-12-22 (UTC)
- Canonical gameplay data modified: **no**
- Deliverable directory: `data/kilo_decoder_integration/`

## 1. Phase 1 — Test count reconciliation

See `test_count_reconciliation.md`. Result: **32 collected / 32 executed / 0
skipped / 0 failed** before K66, and **40 / 40 / 0 / 0** after adding K66's 8
tests. The prior "34" came from counting K64 as 10 tests; K64 actually has 8.
No deselection, duplication, or parameterization was involved.

## 2. Phase 2 — Decoder integration

### 2.1 Location and original fields

The maintained wiki decoder is built by `tools/build_wiki_decoder.py` from the
cached wiki pages in `data/research/wiki_cache/` plus `gem_entities.json`.

Original `mc.mons` fields in the cached JSON (normalized dicts):

- `name` — contained the **image path** (field-index defect; raw `mc.mons`
  index 1), not the display name.
- `internal_name` — correct String_Key (raw index 5).
- `grade`, `level` — correct.

Zone entries use a different 7-element structure
(`[internal_name, display name, image, level, grade, type, drops]`); the decoder
read them correctly via `zm.get("internal_name")` and `zm.get("name")`.

### 2.2 Minimal justified correction

Only the `mc.mons` → `__global__` spawn block was changed. The correction:

1. Resolves the display name from `internal_name` via
   `string_key_to_monsters` → `Monster_Name_EN`.
2. Writes the resolved name to `name`.
3. Preserves the raw cache value in `raw_cache_name` and `image`.
4. Records `name_source` (`internal_name->gem_entities` or `unresolved`).

Zone extraction, boss extraction, level bands, slug mappings, and item→zone
mappings were not altered. No unrelated behavior changed.

### 2.3 Reproduction

```powershell
python tools/build_wiki_decoder.py
```

The pre-integration decoder is preserved at
`data/research/wiki_decoder.pre_k66.json` for comparison.

## 3. Phase 3 — Regeneration and comparison

Regenerated decoder results (identical aggregate counts to before):

- 43 maps with data
- 233 internal names seen / 228 resolved / 5 unresolved
- 39 world keys with level band / zone spawns
- 379 item→zone mappings
- 272 `mc.mons` → `__global__` entries

`mc.mons` name resolution:

- 271/272 resolved display names (via String_Key → gem_entities)
- 1 unresolved: `MONSTER_NAME_243` (Hollow Footman Captain, CSV ID 220015)
- All 272 `raw_cache_name`/`image` values equal the pre-integration image paths
- Internal name set identical; `internal_name_to_candidate_ids`, `unresolved_internal_names`,
  `wiki_slug_to_world_key`, `world_key_to_level_band`, and `item_id_to_zones`
  are identical pre/post regeneration.

Zone records:

- 436 zone entries (`source: "zone"`) — unchanged, valid names/internal IDs
- 21 boss entries (`source: "boss"`) — unchanged
- 457 non-`__global__` entries total; non-global content identical pre/post

Comparison to the K65 corrected extraction:

- 272 mc.mons total, 271 resolved, 1 unresolved (`MONSTER_NAME_243`)
- 436 zone records
- 0 name-resolution differences, 0 unresolved-name differences

Differences documented in `regenerated_wiki_comparison.json`:

1. `__global__` `name` changed from image path (272) to resolved display name
   (271), null for 243.
2. `__global__` entries gained `raw_cache_name`, `image`, and `name_source`.
3. Zone entries and all mapping/unresolved structures are content-identical.

No differences were found in map relationships (43 slugs, 39 world keys) or drop
relationships (379 item→zone mappings).

## 4. Phase 4 — Native identity recovery

Full per-ID evidence is in `native_identity_recovery.json` and
`unresolved_identity_backlog.json`.

Summary for the 101 CSV IDs absent from `gem_entities.json`:

| Outcome | Count |
|---|---:|
| Recovered (PatchTable-confirmed catalog gap) | 1 |
| Variant mismatches (no merge) | 3 |
| Valid candidate, insufficient evidence | 93 |
| Unresolved | 4 |

### 4.1 Monster 220015 — recovered

- Source: `data/patchtable_records_full.json`, record offset **43971242**
- Record fields: `monster_index` 220015, `map_index` 37, `spawn_list_index` 38,
  `division_index` 14, `party_index` 0
- Localization: `MONSTER_NAME_243`
- Identity fields: Hollow Footman Captain, L82, Field Boss, 16 CSV rows
- Confidence: High — direct native patchtable record (`monster_index == Monster_ID`)
- Reproducible method: filter records where `monster_index == 220015`; join the CSV row
- Policy: preserve CSV ID; catalog gap only — **no merge into gem_entities.json**

### 4.2 Three known variant mismatches — not merged

| CSV ID | Name | String_Key | gem_entities ID | Difference |
|---|---|---|---|---|
| 220016 | Mighty Victor (L84, Field Boss) | MONSTER_NAME_244 | 250519 | different ID/level/grade; K60 unresolved |
| 290012 | Captain Scharffenberger (L69, Normal) | MONSTER_NAME_247 | 220019 | different ID |
| 290013 | Mighty Victor (L84, Normal) | MONSTER_NAME_244 | 250519 | different ID/level/grade |

These have multiple independent evidence sources (localization, gem_entities
String_Key, and for 220016 an unknown-patch candidate), but the numeric IDs differ.
No merge was performed solely because names/String_Keys match. 220016 remains a
K60 unresolved discrepancy.

### 4.3 Evidence prioritization and backlog

`unresolved_identity_backlog.json` orders all 101 IDs by priority:

1. 220015 — recovered (priority 1)
2. 220016, 290012, 290013 — variant mismatches (priority 2)
3. Other PatchTable references — none beyond 220015 (priority 3: 0)
4. Other multi-source IDs — none beyond the above (priority 4: 0)
5. Remaining 97 (93 insufficient + 4 unresolved) — priority 5

Four IDs have multiple independent evidence sources: 220015 (2) and the three
variant mismatches (2–3). Every backlog entry has an explicit `recovery_status`
and `next_action`; no entry is promoted or merged without evidence.

## 5. Phase 5 — Validation

- K54 + K64 + K65 + K66: **40 passed / 0 failed / 0 skipped**.
- New K66 regressions cover integrated decoder names (271/272, 243 unresolved),
  raw-value preservation, zone preservation (436 zone + 21 boss), structural
  equality with the pre-integration decoder, regenerated comparison consistency,
  recovery counts and 220015 offset evidence, backlog priority/labels, no-merge/
  no-promotion, canonical integrity, and pre-integration backup preservation.
- Canonical datasets remain unchanged: `gem_entities.json` 1,202 monsters;
  `gem_loot_finder.json` 1,303 monsters / 1,105 items / 63 maps; evidence registry
  10,969 records; decoder 43 maps / 228 candidate keys / 379 item→zone mappings.

See `validation_report.md` for full results, integrity checks, and limitations.

## 6. Limitations and non-goals

- JSON integrity checks are structural; they are **not** proof of gameplay accuracy.
- 93 IDs remain valid candidates with insufficient evidence; 4 are unresolved.
  Neither is promoted.
- 3 variant mismatches are not merged.
- No wiki→native verification promotions, no automatic CI integration, no Git
  initialization/publishing, and no changes to Cline's active native decoder work.
- The decoder correction is research/decoder tooling only; canonical Global and
  gameplay datasets are untouched.

## 7. Deliverables and reproduction

| File | Purpose |
|---|---|
| `decoder_integration_report.md` | This report |
| `regenerated_wiki_comparison.json` | Pre/post decoder and K65 comparison |
| `native_identity_recovery.json` | Per-ID recovery evidence and classification |
| `unresolved_identity_backlog.json` | Priority-ordered backlog with next actions |
| `test_count_reconciliation.md` | Phase 1 exact pytest counts |
| `validation_report.md` | Phase 5 results and limitations |

Reproduction:

```powershell
python tools/build_wiki_decoder.py
python data/research/k66_build_deliverables.py
python -m pytest tests/test_k66_decoder_integration.py -q
```
