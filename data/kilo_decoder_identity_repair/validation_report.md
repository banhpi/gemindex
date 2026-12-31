# K65 Validation Report — Wiki Decoder Field-Index Repair and Missing Monster ID Audit

- Task: K65
- Built: 2026-12-22 (UTC)
- Canonical data modified: **no**
- Deliverable directory: `data/kilo_decoder_identity_repair/`

## 1. Scope

This report covers two K65 workstreams:

1. Repair/validate the confirmed wiki decoder field-index defect in top-level
   `mc.mons` entries (name field held the image path instead of the display name).
2. Audit all 101 CSV monster IDs absent from `gem_entities.json` and classify each
   using local evidence only, without fabrication, inference, or merging.

No wiki→native promotion was performed. No canonical Global, `gem_entities.json`,
`gem_loot_finder.json`, evidence registry, or decoder file was edited. Original wiki
source records were preserved.

## 2. Deliverables

| File | Purpose |
|---|---|
| `decoder_field_validation.md` | Defect description, root cause, evidence, correction method, impact |
| `corrected_wiki_extraction.json` | Corrected extraction for 43 maps: 272 mc.mons entries + 436 zone entries |
| `before_after_comparison.json` | Before/after per entry and per map; 272/272 before image paths |
| `missing_monster_id_audit.json` | Per-ID evidence and classification for all 101 missing CSV IDs |
| `pair_count_reconciliation.md` | CSV vs wiki pair counts, ambiguity expansion, reconciliation identities |
| `validation_report.md` | This report |

Reproducible generator: `data/research/k65_build_deliverables.py`.

## 3. Test results

| Suite | Result |
|---|---|
| `tests/test_k65_decoder_identity_repair.py` | **11/11 passed** |
| `tests/test_k54_base_evidence_audit.py` | **13/13 passed** |
| Combined K65 + K54 | **24/24 passed** (1.58 s) |
| `python validate_gem_index.py --output data/validation_report.json` | **PASS_WITH_NOT_TESTABLE_CHECKS**, 0 failures, 19 not-testable checks |

K65 tests cover: mc.mons image-path defect (272/272), zone-entry correctness
(436/436), corrected name resolution without invented names, before/after totals,
missing-ID counts and integrity, specific evidence for 220015/220016/290012/290013,
exact pair-count reconciliation, reconciliation markdown numbers, no-canonical-change
statement, canonical dataset counts, and absence of duplicate/fabricated audit IDs.

## 4. Decoder field-index validation

- Cached `mc.mons` entries: **272/272** have the image path in the `name` field.
- Corrected display names: **271/272** resolved through `internal_name` →
  `gem_entities.json` String_Key → `Monster_Name_EN`.
- Unresolved: **1** — `MONSTER_NAME_243` (Hollow Footman Captain, CSV ID 220015),
  absent from `gem_entities.json` and confirmed by a patchtable `monster_index`
  record instead.
- Zone entries: **436/436** already use the correct 7-element mapping
  (`internal_name`, display name, image, level, grade, type, drops); 0 corrections.
- The decoder's 5 unresolved internal names are `MONSTER_NAME_243` plus
  `MONSTER_NAME_836`–`839`; only `MONSTER_NAME_243` occurs in the 272 mc.mons
  entries. The other four are not mc.mons entries in the cached data.

## 5. Missing monster ID audit (101 IDs)

Classification counts:

| Classification | Count |
|---|---:|
| Valid candidate, insufficient evidence | 93 |
| Unresolved: no localization/name/ID evidence | 4 |
| Variant mismatch: same String_Key, different Monster_ID | 3 |
| Native identity confirmed by patchtable record | 1 |
| **Total** | **101** |

Specific findings:

- **220015 — Hollow Footman Captain (L82, Field Boss, 16 CSV rows):**
  patchtable record at offset 43971242, `map_index` 37, `spawn_list_index` 38,
  `division_index` 14, `party_index` 0, `monster_index` 220015. Native identity
  confirmed; `gem_entities.json` has a catalog gap. `MONSTER_NAME_243` exists in
  localization but not in gem_entities.
- **220016 — Mighty Victor (L84, Field Boss, 18 rows):**
  unknown-patch candidate for Dr. Torsche's Mansion, Annex (`map_index` 39,
  `WORLD_TORSCHEDUNGEON4_01`, VERIFIED/High, 47 spawn records, 12 unique monsters).
  `MONSTER_NAME_244` resolves in gem_entities to **250519** (Mighty Victor, L76,
  Normal). Variant mismatch; K60 unresolved discrepancy. Not merged.
- **290012 — Captain Scharffenberger (L69, Normal, 9 rows):**
  `MONSTER_NAME_247` resolves in gem_entities to **220019**. Variant mismatch;
  not merged.
- **290013 — Mighty Victor (L84, Normal, 6 rows):**
  `MONSTER_NAME_244` resolves in gem_entities to **250519**. Variant mismatch;
  not merged.
- **290026/290027/290029/290030 — Swamp Poison Frog, Bigfoot, Temple Defender,
  Temple Paladin (all L100, Normal, 2 CSV rows each):**
  no localization `MONSTER_NAME_<suffix>` match, no gem_entities name/String_Key
  match, and no patchtable/unknown-patch/map-index evidence. Unresolved.

All 101 IDs appear in the evidence registry, but that registry is CSV-derived and
is not independent evidence. None of the 101 IDs appears in
`monster_map_exact.json` or `monster_map_complete.json`. No ID was fabricated or
added; every audit ID is a CSV ID and remains a distinct CSV Monster_ID.

## 6. Pair-count reconciliation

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

- CSV: 9,953 rows, 410 monster IDs, 1,105 item IDs, 9,878 unique pairs, **69
  duplicate pairs (75 extra rows)**.
- Ambiguity: 147 ambiguous internal names in the decoder; 134 appear in zone
  entries with drops and expand to 15,042 pairs; 13 occur only in mc.mons/boss/
  global entries without drops and contribute 0 pairs. The unambiguous wiki base
  is 1,349.
- CSV is already keyed by numeric Monster_ID, so it has no ambiguity expansion.
  The 15,042 wiki ambiguous pairs are expansions of the same drop lists, not new
  observations. Exact matches rise 400 → 1,978 (1,578 new from expansion).
- Reconciliation identities hold:
  - 9,478 + 400 = 9,878 (CSV unambiguous)
  - 949 + 400 = 1,349 (wiki unambiguous)
  - 7,900 + 1,978 = 9,878 (CSV incl. ambiguity)
  - 14,413 + 1,978 = 16,391 (wiki incl. ambiguity)
- CSV-side gaps: 1,331 pairs have a monster not in `gem_entities.json`; 5,898
  pairs have an ambiguous String_Key monster; 86 wiki unambiguous pairs have an
  item not in `gem_loot_finder.json`. These are coverage/identity gaps, not
  pair-count inflation.

## 7. Canonical integrity checks

| Dataset | Count |
|---|---:|
| `gem_entities.json` monsters | 1,202 |
| `data/gem_loot_finder.json` monsters / items / maps | 1,303 / 1,105 / 63 |
| Evidence registry records | 10,969 |
| `data/research/wiki_decoder.json` maps with data | 43 |
| Decoder internal names seen / resolved | 233 / 228 |
| Decoder unresolved internal names | 5 |
| Decoder item→zone mappings | 379 |

The K65 generator writes only under `data/kilo_decoder_identity_repair/` and marks
`canonical_data_modified: false` in its JSON deliverables. No canonical file was
modified by this task.

## 8. Limitations / non-goals

- 93 IDs are valid candidates with insufficient evidence: their names are
  localized, but their numeric Monster_IDs are not recoverable from the available
  native records. They remain unresolved for identity purposes.
- 4 IDs have no local evidence at all and remain unresolved.
- 3 IDs are variant mismatches (same String_Key, different Monster_ID) and must
  not be merged without a dedicated identity decision. K60 remains the baseline
  for the Mighty Victor discrepancy (220016 vs 250519).
- 1 ID (220015) is patchtable-confirmed but still absent from `gem_entities.json`;
  this is a catalog gap, not a decoder defect.
- The corrected extraction resolves display names only where gem_entities contains
  the String_Key. It does not reconstruct names for absent catalog entries and does
  not alter the original wiki records.
- No wiki→native promotion, no fabricated identities, and no Git init/publish were
  performed.

## 9. Reproduction

```powershell
python data/research/k65_build_deliverables.py
python -m pytest tests/test_k65_decoder_identity_repair.py tests/test_k54_base_evidence_audit.py -q
python validate_gem_index.py --output data/validation_report.json
```

Expected: 11/11 K65 tests, 13/13 K54 tests, 0 validation failures with
19 not-testable checks.
