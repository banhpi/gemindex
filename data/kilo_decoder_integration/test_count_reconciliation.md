# K66 Phase 1 — Test Count Reconciliation

- Task: K66 Phase 1
- Date: 2026-12-22 (UTC)
- Scope: `tests/test_k64_wiki_decoder_verification.py`,
  `tests/test_k65_decoder_identity_repair.py`,
  `tests/test_k54_base_evidence_audit.py`, and (after K66 addition)
  `tests/test_k66_decoder_integration.py`

## 1. Actual pytest collection and execution

Command:

```powershell
python -m pytest tests/test_k64_wiki_decoder_verification.py tests/test_k65_decoder_identity_repair.py tests/test_k54_base_evidence_audit.py -v
```

Observed summary:

```
collected 32 items
...
32 passed in 1.27s
```

Per-suite breakdown (collected = executed = passed; skipped = 0; failed = 0):

| Test file | Collected | Executed | Skipped | Failed |
|---|---:|---:|---:|---:|
| `test_k64_wiki_decoder_verification.py` | 8 | 8 | 0 | 0 |
| `test_k65_decoder_identity_repair.py` | 11 | 11 | 0 | 0 |
| `test_k54_base_evidence_audit.py` | 13 | 13 | 0 | 0 |
| **Subtotal (pre-K66)** | **32** | **32** | **0** | **0** |
| `test_k66_decoder_integration.py` | 8 | 8 | 0 | 0 |
| **Total (post-K66)** | **40** | **40** | **0** | **0** |

Verification with `--collect-only`:

```
32 tests collected in 0.03s
```

for the three pre-K66 files (8 + 11 + 13), and 40 collected for all four files.

## 2. Why the reported "34" was wrong

The prior summary claimed:

- K64: 10 tests
- K65: 11 tests
- K54: 13 tests
- Total claimed: 32
- Arithmetic suggested: 34

The arithmetic 10 + 11 + 13 = 34 assumed K64 had 10 tests. In reality the K64
test file contains **8** test functions:

1. `test_decoder_structure_counts`
2. `test_pair_comparison_exact_counts`
3. `test_pair_comparison_sets_consistent`
4. `test_drop_rate_audit_charlottes_ambush`
5. `test_unresolved_identity_pairs`
6. `test_provenance_audit_no_canonical_change`
7. `test_validation_report_no_canonical_change`
8. `test_canonical_datasets_unchanged`

So the correct pre-K66 total is 8 + 11 + 13 = **32**, which matches the observed
`collected 32` / `32 passed`. The "34" was a K64 count miscount, not a real
shortfall.

## 3. Ruled-out causes

- **Deselected:** no. All 32 collected items executed and passed.
- **Duplicated:** no. Each file's collected count equals its defined test count;
  no duplicate node IDs or duplicate parameter sets.
- **Parameterized:** no. K54's 13 tests are distinct named tests in three classes
  (`BaseEvidenceClassificationTests`, `RegistryK54Tests`, `CanonicalDataIntegrityTests`),
  not parameterized expansions of a single test. Pytest IDs include class prefixes
  but each is one collected item.
- **Incorrectly reported:** yes — the K64 count was overstated as 10 instead of 8.

## 4. K66 addition

After adding `tests/test_k66_decoder_integration.py` (8 tests), the full suite is:

```
40 passed in 1.41s
```

K66 coverage: integrated decoder mc.mons name resolution (271/272, 1 unresolved
`MONSTER_NAME_243`), zone-entry preservation (436 zone + 21 boss = 457 non-global),
structural equality with the pre-integration decoder, regenerated comparison
consistency, native recovery counts and 220015 evidence, backlog priority/labels,
no-merge/no-promotion plus canonical integrity, and pre-integration backup
preservation.

## 5. Conclusion

Exact counts: pre-K66 32 collected / 32 executed / 0 skipped / 0 failed;
post-K66 40 / 40 / 0 / 0. The 34 vs 32 discrepancy is fully explained by the K64
test count (8, not 10). No deselection, duplication, or parameterization was involved.
