# K91 hero costumes: outfits, weapon costumes, images and Dress Room costs

Read-only local costume data for the Hero details modal. It adds a **Costumes**
tab to heroes that have local costume rows (clothing outfits and weapon
costumes). It stores no progress.

## Inputs and provenance

| Input | Path | Role |
|---|---|---|
| PatchTable | `PatchTable_latest.bin` | `cCostumeBasicTable`, `cShopBasicTable`, item-costume link table, item names and UI catalog key pairs |
| K78 heroes | `data/research/k78_hero_pipeline/outputs/k78_heroes.json` | 75 roster heroes with a basic costume row (`basic_row.CHARACTER_INDEX`) |
| Client bundles | installed game `DownloadDatas` + `bundle_scan.json` | Local `IMG_Portrait_CLO_*` outfit textures, `IMG_Portrait_WPN_*` weapon textures and one ticket sprite (`extract_k91_costume_images.py`, optional for rebuilds) |
| Existing ticket WebP icons | `loot_icons/items/4022310001.webp`, `4022410001.webp` | Normal and Special Costume Ticket icons |

Local PatchTable snapshot: 53,619,518 bytes, SHA-256
`d37ebf8a3c9af1bc25e901eea70602a86b3f521faea891382b236ebed37a3959`.

## Decoded data

- `cCostumeBasicTable`: count offset **51055429** (592 rows). Only
  `COSTUME_TYPE 1` (clothing) and `COSTUME_TYPE 2` (weapon) rows for the 75 K78
  heroes with a basic row are kept: **259 costumes** = **129 outfits** (75
  default outfits + **54 purchaseable outfits**) + **130 weapon costumes** (75
  default weapons + **55 purchaseable weapons**). `COSTUME_TYPE 5` pose packages
  (74 roster rows) are excluded.
- Defaults: `basic_row.CLO_COSTUME_INDEX` marks one default outfit and
  `basic_row.WPN_COSTUME_INDEX` marks one default weapon per hero, only when the
  row is not purchaseable. Each of the 75 heroes has one default outfit and one
  default weapon (**150 defaults**, no shop row). 46 heroes have purchaseable
  weapons (37 with one, 9 with two); 31 heroes have only their default outfit
  (18 of them have purchaseable weapons); 13 heroes have no purchaseable outfit
  or weapon.
- `cShopBasicTable`: count offset **50198263** (341 rows, variable-length
  strings, ends 50279160). Costume rows use `CATEGORY 105` / `SHOP_TYPE 3`;
  cost = `PRICE_VALUE` in currency `PRICE_ITEM_INDEX`. `DISCOUNT_PRICE_VALUE` is
  0 and no costume row has an active sale date. **109 costume rows** = 54
  outfits + 55 weapons.
- Item → costume link table: **461 records** of 34 bytes across **7 separate
  runs** (first offset **45881346**; record = `int64 item_index`,
  `uint16 kind = 4`, `int32 costume_index`, 20 zero bytes). Runs start at
  `45881346`, `45914802`, `45915482`, `45916026`, `45916944`, `45917930`,
  `45919800` with 378, 12, 15, 11, 15, 16 and 14 rows. Every purchaseable
  costume joins `COSTUME_INDEX` → link row → shop `ITEM_INDEX` (**109/109
  priced**). One unrelated kind-10 record at 45875124 is ignored. Four
  purchaseable weapons are linked only in the extra runs: Lisa Sharpened Spade
  `2025003`, Backho Emperor `2041002`, Keuen Lover Rifle `2043003`, Trina Lover
  Rifle `2044003` (each 6 Special Costume Tickets).
- Currencies (3 found, all English names resolved from `ITEM_NAME_CONSUME_COSTUME_*`):

  | Item ID | Name | Local name | Used by |
  |---|---|---|---|
  | `4022310001` | Normal Costume Ticket | 일반 코스튬 티켓 | 80 costumes: 38 outfits (7 or 9 tickets) and 42 weapons (5 tickets) |
  | `4022410001` | Special Costume Ticket | 스페셜 코스튬 티켓 | 27 costumes: 15 outfits (6 tickets) and 12 weapons (11 at 6, 1 at 5) |
  | `4022413001` | Jaina Exclusive Costume Ticket | 제이나 전용 코스튬 티켓 | 2 costumes: Jaina Enfermera outfit and Black Dragonic Shotgun weapon (5 tickets each; icon cropped from `ATLAS_Icon_Item`) |

- Names: outfit names use `CHARACTER_COSTUME_NAME_*`, weapon names use
  `CHARACTER_WPN_NAME_*`; the TLV parser reads 9 locale strings after each key
  and picks locale index 1, else 6 (all 259 costumes have an English name). Do
  not use truncated key dumps.
- Catalog: 9,290 `UI_ICON`/`UI_IMAGE` → `SPR_`/`IMG_` pairs parsed from the
  PatchTable resolve every costume to an `IMG_Portrait_CLO_*` (129 rows) or
  `IMG_Portrait_WPN_*` (130 rows, 100 unique sprites) texture.
- Images: 259 PNGs converted to **384×384 WebP** at
  `static/images/costumes/<herocode_lower>_<costume_index>.webp` (about 6.3 MB
  total, 2.9 MB weapon). The default Mertis cube weapon texture
  `IMG_Portrait_WPN_Cube_MertisCube` is 200×320 in a later bundle;
  `extract_k91_costume_images.py` tracks found texture names, not bundles, so
  duplicate bundles no longer stop the scan early. Ticket icons are
  `static/images/costumes/currency_<item_id>.webp`.

## Outputs

| File | Contents |
|---|---|
| `outputs/k91_hero_costumes.json` | Full dataset: source anchors, currencies, 75 heroes (259 costumes), notes and 22 validation checks |
| `outputs/k91_validation.json` | Validation result (22 checks pass) |
| `web/k91_hero_costumes_web.json` | Compact web export (about 86 KB), served at `/data/k91_hero_costumes.json` |

The web schema stays `k91.hero_costumes.web.v1`; each costume now also carries
`kind` (`"outfit"` or `"weapon"`). The full dataset also keeps `costume_type`.

## UI wiring

- `DB.heroCostumes` loads from `/data/k91_hero_costumes.json` at boot
  (best-effort). Missing export keeps the old 3-tab hero modal.
- Heroes with costume rows get a 4th tab `Costumes <total>` (`data-tab="costumes"`).
  The panel shows the header count (`N costumes · N outfits · N weapons · N sold
  in the Dress Room`) and two groups when present: `Outfits <count>` and
  `Weapon costumes <count>` (`.k91-costume-group-head` +
  `.k91-costume-group-count`). A currency legend lists the currencies used by
  that hero across both kinds. The tab is never the default.
- Cards: local image, name, index/code, a top-right `Weapon` badge
  (`.k91-badge--weapon`) and the `Default` badge for default items, or a cost
  chip with ticket icon, amount and currency name. Default outfits say
  `Default outfit · not sold`; default weapons say `Default weapon · not sold`.
- CSS classes: `.k91-costume-grid`, `.k91-costume-card`,
  `.k91-costume-card--weapon`, `.k91-costume-img`, `.k91-costume-img--weapon`,
  `.k91-costume-body`, `.k91-costume-title`, `.k91-costume-meta`,
  `.k91-costume-costline`, `.k91-costume-note`, `.k91-costume-group-head`,
  `.k91-costume-group-count`, `.k91-badge`,
  `.k91-badge--default`, `.k91-badge--weapon`, `.k91-currency-legend`,
  `.k91-legend-item`, `.k91-cost`, `.k91-cost-icon`, `.k91-cost-amount`,
  `.k91-cost-label`, `.k84-tab-count`, `.k84-tab-link`, plus ≤600px rules.

## Update procedure

Run from the project root after PatchTable or K78 hero changes:

```bash
# Only when costume textures are new or missing (needs the game client):
PYTHONDONTWRITEBYTECODE=1 python data/research/k91_hero_costumes_pipeline/extract_k91_costume_images.py --out <temp-dir>
PYTHONDONTWRITEBYTECODE=1 python data/research/k91_hero_costumes_pipeline/build_k91_hero_costumes.py --images-src <temp-dir>
# Data-only rebuild (uses existing static/images/costumes):
PYTHONDONTWRITEBYTECODE=1 python data/research/k91_hero_costumes_pipeline/build_k91_hero_costumes.py
PYTHONDONTWRITEBYTECODE=1 python data/research/k91_hero_costumes_pipeline/build_k91_web.py
PYTHONDONTWRITEBYTECODE=1 python data/research/k91_hero_costumes_pipeline/test_k91_hero_costumes.py
PYTHONDONTWRITEBYTECODE=1 python tests/test_k91_hero_costumes_web.py
node tests/test_k91_hero_costumes_ui.js
```

The extractor scans `bundle_scan.json` Texture2D bundles, then other bundles
under the game `DownloadDatas` folder, and stops only when every wanted texture
name is found. Do not edit generated JSON by hand. The builder exits non-zero
when a validation check fails, unless `--allow-content-drift` is passed. The
content updater uses that flag so a PatchTable with new costume rows and missing
WebP images warns in the check detail instead of failing the whole update;
extract new images before a release.

## Gaps and scope

- Only clothing outfits (`COSTUME_TYPE 1`) and weapon costumes (`COSTUME_TYPE 2`)
  for the 75 K78 heroes with a basic costume row are listed. Pose packages
  (`COSTUME_TYPE 5`, 74 roster rows) and 74 heroes without a basic row are out of
  scope. 31 heroes have only their default outfit (18 of them have purchaseable
  weapons); 13 heroes have no purchaseable outfit or weapon.
- Costs are raw local `cShopBasicTable` values, not checked in game. No cost is
  shown for default outfits or default weapons because they have no shop row.
  No discount is active in this PatchTable.
- The Jaina-only ticket appears on both an outfit (Enfermera Jaina) and a weapon
  (Black Dragonic Shotgun); both are included at 5 tickets each.
