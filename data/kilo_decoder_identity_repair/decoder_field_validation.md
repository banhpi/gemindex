# K65: Wiki Decoder Field-Index Validation

Built at: `2026-12-22T01:25:58.449236+00:00`  
Canonical data modified: **no**

## 1. Defect

The wiki cache stores each top-level `mc.mons` monster as a normalized dict whose `name` field contains the **image path**, not the display name. All 272 mc.mons entries in the 43 wiki maps with data are affected (272/272). The internal_name, level, grade, and image path are correct; only the display name is wrong.

Root cause: the `mc.mons` array is a 6-element list: `[display name, image path, grade, level, rate-tier, internal_name]`. The normalization used index 1 (image path) for `name` instead of index 0 (display name). Index 5 (`internal_name`) was mapped correctly.

## 2. Zone entries are correct

Zone monsters use a different 7-element list: `[internal_name, display name, image, level, grade, type, drops]`. All 436/436 cached zone entries have a non-image display name and an image path; 436/436 validate as cached. No zone-entry correction was required.

## 3. Evidence

| Check | Result |
|---|---|
| mc.mons entries in 43 data maps | 272 |
| mc.mons entries with image-path `name` | 272/272 |
| mc.mons entries with resolved display name | 271/272 |
| mc.mons entries with unresolved display name | 1/272 |
| Zone monsters | 436 |
| Zone entries with valid display name + image | 436/436 |
| Zone entries needing correction | 0 |

Unresolved mc.mons display names (internal_name not present in gem_entities.json): MONSTER_NAME_243.

## 4. Correction method

The correction does not invent names. It joins `internal_name` (String_Key) to `gem_entities.json` and uses `Monster_Name_EN` as `display_name`, while retaining the original image path in `image` and the original cache value in `raw_cache_name`. If the String_Key is absent from gem_entities.json, `display_name` is null and `name_source` is `unresolved`.

## 5. Impact

- Cosmetic only: internal_name, Monster_ID joins, levels, grades, images, and all drop data are unaffected.
- The decoder's `__global__` spawns inherited the image-path names; the corrected extraction separates `display_name` from `image`.
- No wiki→native promotion and no canonical file changes.

## 6. Verification

See `validation_report.md` and `tests/test_k65_decoder_identity_repair.py`.
