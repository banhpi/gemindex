# K65: Pair-Count Reconciliation (CSV vs Wiki)

Built at: `2026-12-22T01:25:58.449236+00:00`  
Canonical data modified: **no**

## 1. Sources and scope

- CSV: `GEM_monster_drops(Monster drops).csv` (CP949), 9,953 rows, 410 monster IDs, 1,105 item IDs, 9,878 unique (Monster_ID, Item_ID) pairs, 69 duplicate pairs (75 extra rows).
- Wiki: 43 cached maps with data, 436 zone monsters, internal_name -> gem_entities String_Key -> Monster_ID expansion.
- `gem_loot_finder.json` item universe: 1,105 items; all CSV item IDs are present (0 missing).

## 2. Pair counts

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

## 3. Ambiguity handling

The wiki decoder has 147 ambiguous internal names (String_Keys mapping to multiple Monster_IDs). Of these, 134 appear in zone entries with drop lists and expand to 15,042 pairs; 13 ambiguous names occur only in mc.mons/boss/global entries without drops and contribute 0 pairs. The unambiguous wiki base is 1,349.

CSV pairs are already keyed by numeric Monster_ID, so CSV has no ambiguity expansion. Its 9,878 unique pairs are not inflated. The 15,042 wiki ambiguous pairs are not additional wiki observations: they are the same wiki drop lists multiplied by the multiple Monster_IDs behind 134 String_Keys. This is why exact matches rise from 400 (unambiguous) to 1,978 (including ambiguity): 1,578 new matches come from expansion, not from new wiki data.

## 4. Reconciliation identities

| Identity | Result |
|---|---:|
| CSV unambiguous - wiki unambiguous | 9,478 |
| CSV unambiguous - wiki all expanded | 7,900 |
| Wiki unambiguous - CSV unambiguous | 949 |
| Wiki all expanded - CSV unambiguous | 14,413 |
| CSV-only unambiguous + exact unambiguous | 9,878 = 9,878 |
| Wiki-only unambiguous + exact unambiguous | 1,349 = 1,349 |
| CSV-only incl ambiguity + exact incl ambiguity | 9,878 = 9,878 |
| Wiki-only incl ambiguity + exact incl ambiguity | 16,391 = 16,391 |

## 5. CSV-side identity gaps

- CSV pairs whose monster is not in gem_entities.json: 1,331.
- CSV pairs whose monster's String_Key is ambiguous in gem_entities: 5,898.
- Wiki unambiguous pairs whose item is not in gem_loot_finder.json: 86.

These are identity/coverage gaps, not pair-count inflation: they explain why CSV and wiki overlap is partial and why the 101-ID audit is required.

## 6. Conclusion

The counts reconcile exactly: CSV 9,878 = 9,478 CSV-only unambiguous + 400 exact unambiguous; wiki 1,349 = 949 wiki-only unambiguous + 400 exact unambiguous. Including ambiguity, CSV 9,878 = 7,900 + 1,978 and wiki 16,391 = 14,413 + 1,978. Ambiguity expansion is explicit and bounded to 134 names / 15,042 pairs, so the reconciliation does not inflate ambiguity or create duplicate pairs.
