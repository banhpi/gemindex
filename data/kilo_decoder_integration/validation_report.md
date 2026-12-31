# K66 Validation Report — Decoder Integration and Native Identity Recovery

- Task: K66
- Date: 2026-12-22 (UTC)
- Canonical gameplay data modified: **no**
- Deliverable directory: `data/kilo_decoder_integration/`

## 1. Test results

Full suite (K54 + K64 + K65 + K66):

```
40 passed in 1.41s
```

Per-suite collected/executed/skipped/failed:

| Test file | Collected | Executed | Skipped | Failed |
|---|---:|---:|---:|---:|
| `test_k54_base_evidence_audit.py` | 13 | 13 | 0 | 0 |
| `test_k64_wiki_decoder_verification.py` | 8 | 8 | 0 | 0 |
| `test_k65_decoder_identity_repair.py` | 11 | 11 | 0 | 0 |
| `test_k66_decoder_integration.py` | 8 | 8 | 0 | 0 |
| **Total** | **40** | **40** | **0** | **0** |

K66-specific regressions (8/8):

1. Integrated decoder resolves `mc.mons` names: 271/272, 1 unresolved
   (`MONSTER_NAME_243`), raw cache values preserved and equal to pre-integration.
2. Zone entries unchanged: 436 zone + 21 boss = 457 non-`__global__` entries,
   non-global content identical pre/post.
3. Decoder structures identical pre/post: candidate IDs, unresolved names, slugs,
   level bands, item→zone mappings; summary counts 43/228/379.
4. Regenerated comparison consistency: 272/271/1, 436 zone records, 0 differences.
5. Native recovery counts: 101 total, 1 recovered, 3 variant mismatches,
   93 insufficient, 4 unresolved, 4 multi-source IDs; 220015 evidence
   (offset 43971242, map_index 37, monster_index 220015) and variant mappings
   (220016→250519, 290012→220019, 290013→250519) with no-merge decisions.
6. Backlog priority/labels: 101 entries, priority 1 = 220015, priority 2 = the
   three variant IDs, priority 5 = 97, every entry has `recovery_status` and
   `next_action`.
7. No merge/no promotion plus canonical integrity (1,202 / 1,303 / 1,105 / 63 /
   10,969 / 43 / 228 / 379).
8. Pre-integration backup preserved with 272 image-path `__global__` names.

Phase 1 count reconciliation (pre-K66 32/32/0/0, post-K66 40/40/0/0) is documented
in `test_count_reconciliation.md`; the prior "34" was the K64 miscount (10 vs 8).

## 2. Decoder integration verification

- `tools/build_wiki_decoder.py` corrected only the `mc.mons` → `__global__` name
  resolution; zone/boss logic untouched.
- Regenerated decoder: 43 maps, 233 names seen / 228 resolved / 5 unresolved,
  39 world keys with level band and zone spawns, 379 item→zone mappings.
- `mc.mons`: 272 entries, 271 resolved, 1 unresolved (`MONSTER_NAME_243`);
  `raw_cache_name`/`image` preserved for all 272 and equal to the pre-integration
  image paths.
- Zone: 436 zone entries, 21 boss entries, non-global content identical to the
  pre-integration decoder.
- Structural keys identical pre/post: `internal_name_to_candidate_ids`,
  `unresolved_internal_names`, `wiki_slug_to_world_key`,
  `world_key_to_level_band`, `item_id_to_zones`.
- K65 corrected extraction comparison: 272 mc.mons, 271 resolved, 1 unresolved,
  436 zone records, 0 name/unresolved differences.

## 3. Native identity recovery verification

- 101 CSV IDs audited; classification counts: 1 recovered, 3 variant mismatches,
  93 insufficient evidence, 4 unresolved.
- 220015 recovered from `data/patchtable_records_full.json` offset 43971242
  (`monster_index` 220015, `map_index` 37), with localization `MONSTER_NAME_243`;
  confidence High; reproducible filter method; no merge into `gem_entities.json`.
- 220016/290012/290013 remain variant mismatches (250519/220019/250519); no merge.
- 4 IDs have multiple independent evidence sources; all are explicitly labeled.
- Backlog priorities: 1 → 220015; 2 → the three variant IDs; 3 → 0; 4 → 0;
  5 → 97 remaining. Every entry has `recovery_status` and `next_action`.

## 4. Canonical integrity checks (structural only)

| Dataset | Count |
|---|---:|
| `gem_entities.json` monsters | 1,202 |
| `data/gem_loot_finder.json` monsters / items / maps | 1,303 / 1,105 / 63 |
| Evidence registry records | 10,969 |
| Regenerated wiki decoder maps with data | 43 |
| Decoder internal names seen / resolved | 233 / 228 |
| Decoder unresolved internal names | 5 |
| Decoder item→zone mappings | 379 |

These counts confirm the deliverables did not alter canonical files. They are
**structural integrity checks, not proof of gameplay accuracy**; gameplay accuracy
requires runtime/native verification, which is out of scope here.

## 5. Limitations / non-goals

- 93 IDs remain valid candidates with insufficient evidence; 4 remain unresolved.
  Neither is promoted.
- 3 variant mismatches are not merged; 220016 remains a K60 unresolved discrepancy.
- JSON integrity checks do not validate gameplay behavior.
- No wiki→native verification promotions, no automatic CI integration, no Git
  initialization/publishing, no changes to Cline's active native decoder work.
- The pre-integration decoder backup (`data/research/wiki_decoder.pre_k66.json`) is
  preserved for audit; it is derived research data, not canonical gameplay data.

## 6. Reproduction

```powershell
python tools/build_wiki_decoder.py
python data/research/k66_build_deliverables.py
python -m pytest tests/test_k66_decoder_integration.py tests/test_k64_wiki_decoder_verification.py tests/test_k65_decoder_identity_repair.py tests/test_k54_base_evidence_audit.py -q
```

Expected: 40 passed, 0 failed, 0 skipped; canonical counts unchanged.
