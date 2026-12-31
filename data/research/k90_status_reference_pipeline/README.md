# K90 status-effect, Family Attribute trait and damage-type reference

A read-only local reference modal for the **Reference** button in the top bar.
It adds no new top-level section and stores no progress.

## Inputs and provenance

| Input | Path | Role |
|---|---|---|
| PatchTable | `PatchTable_latest.bin` | `cSkillAbilityTable`, `cFamilyAbilityTable`, `cFamilyAbilityLevelTable` and English TLV text |
| K78 heroes | `data/research/k78_hero_pipeline/outputs/k78_heroes.json` | Hero skill levels (active and passive) that reference each ability |
| Ability map | `data/ability_type_map.json` | `eNetAbilityType` code names and values |
| Typed config | `data/gem_loot_finder.json` | `config.constants.FAMILY_ABILITY_MAX_POINT = 150` |
| Enum sources | `assetdump/ExportedProject/Assets/Scripts/Assembly-CSharp/GEM/` | `eNetMezImmunityType.cs`, `eNetBuffType.cs`, `eNetFamilyAbilityCategory.cs`, `Types/eAttackType.cs`, `Types/eMonsterAttackType.cs`, `eNetSkillAttackType.cs` |

Local PatchTable snapshot: 53,619,518 bytes, SHA-256
`d37ebf8a3c9af1bc25e901eea70602a86b3f521faea891382b236ebed37a3959`.

## Decoded data

- `cSkillAbilityTable`: header 41660902, 716 rows. 646 rows have
  `ABILITY_BUFF_TYPE` BUFF (1), DEBUFF (3) or MEZ (6). 40 of those rows have a
  blank HUD key; the other 606 rows reference 230 unique HUD keys. **225 keys
  have English TLV text**: 114 buffs, 107 debuffs and 4 crowd-control entries
  (601 ability rows). 5 keys have no English text and are not listed:
  `SKILL_HUD_BUFF_IBLK_IN`, `SKILL_HUD_BUFF_IBLK_IN_RATE`,
  `SKILL_HUD_DEBUFF_DMG_RATE_TICK`, `SKILL_HUD_DEBUFF_IBLK_DE` and
  `SKILL_HUD_DEBUFF_IBLK_DE_RATE`. Clear/remove (2, 4, 5, 7) and release (10)
  rows are out of scope. Hero skill levels reference 161 of these rows, which
  collapse to 95 unique HUD keys, all with English text; those entries carry a
  `hero_skill` flag and a **Hero skills** filter. The local `eNetBuffType.cs`
  enum supplies the buff/debuff/MEZ values.
- `cFamilyAbilityTable`: header 33816554, 39 rows, ends 33821416. Categories:
  Attack 14, Defense 14, Utility 11. Stages 1–7. All 39 names and descriptions
  have English TLV text and join `cSkillAbilityTable` (39/39). 36 rows use
  `FAMILY_ABILITY_REQUIRE_DESC_01` = "Lv. MAX of Family Attribute Stage {0} is
  required." The table stores no stage number, so the app does not fill it.
- `cFamilyAbilityLevelTable`: header 33821416, 195 rows, ends 33826100. Every
  trait has levels 1–5. Point cost is constant per trait: 26 traits cost 1, 7
  cost 2, 6 cost 3. Total cost to max all traits: **290** points. Local config
  max: **150** points. Raw float values are formatted without unit conversion
  (for example `0.6`, `50`, `4`); level text uses the local description template.
- `eNetMezImmunityType.cs`: 12 bits (1, 2, 4, 8, 16, 32, 64, 128, 256, 512,
  1024, 2048; mask 4095). Four names use local HUD text (Knockback, Knockdown,
  Stun, Taunt); the rest use title-case enum names. Set bit = immunity is
  inferred from the enum name, same as the Field Boss pages.
- Damage types: **11 rows × 4 labels** (flat/rate attack and resistance) from
  `eNetAbilityType` codes and `UI_COLLECTION_ABILITY_*` English text — Melee,
  Ranged, Magic, Fire, Ice, Lightning, Psychic, Boss, PvP, PvP Skill, Skill.
  PvP Skill uses codes 153/154/157/158 (`PVP_SKILL_ATK_IN` /
  `PVP_SKILL_ATK_IN_RATE` / `PVP_SKILL_DEF_IN` / `PVP_SKILL_DEF_IN_RATE`).
  Attack-type enums (`eAttackType` 4 values, `eMonsterAttackType` 3,
  `eNetSkillAttackType` 2) are shown separately as type fields, not damage
  bonus rows. The local `eNetFamilyAbilityCategory.cs` enum supplies the trait
  category values.

## Outputs

| File | Contents |
|---|---|
| `outputs/k90_reference.json` | Full reference data, table offsets, sources, counts and 27 validation checks |
| `outputs/k90_validation.json` | Validation result (all 27 checks pass) |
| `web/k90_reference_web.json` | Compact web export (69,673 bytes), served at `/data/k90_reference.json` |

## UI wiring

- `DB.reference` loads from `/data/k90_reference.json` at boot (best-effort).
- Top-bar `? Reference` button (`data-act="open-reference"`) opens the modal;
  on narrow screens only `?` shows, with an aria-label.
- Modal tabs: Status effects (225), Family traits (39), Damage types (11), with
  search, category filters (`Hero skills` is a status filter), `X of Y` count,
  trait level tables, crowd-control immunity bits and attack-type enum fields.
  Tabs are pressed buttons (`aria-pressed`), not ARIA tab roles.
- Status templates show `{0}` as a highlight `N` ("N is the effect value").
  Status cards used by hero skill levels show a `Hero skill` chip.
- CSS classes: `.modal-panel--reference`, `.ref-tabs`, `.ref-tab`,
  `.ref-filter`, `.ref-grid`, `.ref-card`, `.ref-chip`, `.ref-chip--hero`,
  `.ref-levels`, `.ref-stats`, `.ref-cc-grid`, `.ref-dmg-row`,
  `.ref-attack-grid`, `.ref-limits`, plus ≤900px and ≤600px rules. The K90
  base block comes before the final 600px block so mobile rules take effect.
  `styles.css` cache version is `v=30`.

## Update procedure

Run from the project root after PatchTable, K78 heroes, config or enum changes:

```bash
PYTHONDONTWRITEBYTECODE=1 python data/research/k90_status_reference_pipeline/build_k90_reference.py
PYTHONDONTWRITEBYTECODE=1 python data/research/k90_status_reference_pipeline/build_k90_web.py
PYTHONDONTWRITEBYTECODE=1 python data/research/k90_status_reference_pipeline/test_k90_reference.py
PYTHONDONTWRITEBYTECODE=1 python tests/test_k90_reference_web.py
node tests/test_k90_reference_ui.js
```

Do not edit generated JSON by hand. The builder exits non-zero when a validation
check fails.

## Gaps and scope

- Status effects cover all local BUFF/DEBUFF/MEZ HUD keys with English text
  (225 of 230 referenced keys). 5 keys have no English text and 40 rows have a
  blank HUD key; those rows are not listed. Clear/remove and release rows are
  out of scope. Monster-only or item-only status rows are not included because
  the builder reads `cSkillAbilityTable` only.
- Trait icons are not shown (asset keys exist in the table; no icon PNG was
  extracted for them).
- The requirement stage number is not stored in `cFamilyAbilityTable`; only the
  local template is shown.
- All values are local table values. They are not checked in game. No damage
  formula, stat cap, rounding or unit conversion is applied.
