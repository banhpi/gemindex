#!/usr/bin/env python3
"""Build the K91 hero costume dataset from PatchTable_latest.bin.

Decodes the local costume tables and joins them to the K78 hero roster:
  * cCostumeBasicTable (592 rows): clothing / weapon / pose rows, names, images.
  * cShopBasicTable (341 rows): costume shop rows (SHOP_TYPE 3 / CATEGORY 105)
    with PRICE_ITEM_INDEX and PRICE_VALUE.
  * item -> costume link table (461 kind-4 records in 7 runs, 34 bytes each,
    ~45.88-45.92 MB): links shop ITEM_INDEX (4063xxxxxx / 4064xxxxxx) to
    COSTUME_INDEX (1xxxxxx / 2xxxxxx).
  * UI_IMAGE_* -> IMG_Portrait_* catalog pairs in the asset catalog block.
  * Localization records for costume names and ticket currency names.

Clothing outfits (COSTUME_TYPE 1) and weapon costumes (COSTUME_TYPE 2) for
the 75 K78 heroes with a basic costume row are included in the hero Costumes
tab dataset. Pose packages (COSTUME_TYPE 5) stay out of scope.

Usage:
    PYTHONDONTWRITEBYTECODE=1 python data/research/k91_hero_costumes_pipeline/build_k91_hero_costumes.py \
        --images-src <dir with extracted PNGs>
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import struct
import sys
from collections import Counter
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
DEFAULT_PATCH = ROOT / "PatchTable_latest.bin"
DEFAULT_K78 = ROOT / "data" / "research" / "k78_hero_pipeline" / "outputs" / "k78_heroes.json"
DEFAULT_OUT_DIR = HERE / "outputs"
DEFAULT_WEB_OUT = HERE / "web" / "k91_hero_costumes_web.json"
DEFAULT_STATIC_IMAGES = ROOT / "static" / "images" / "costumes"
DEFAULT_LOOT_ICONS = ROOT / "loot_icons" / "items"

# Table anchors (byte offsets in PatchTable_latest.bin).
COSTUME_COUNT_OFFSET = 51055429
COSTUME_ROW_COUNT = 592
SHOP_COUNT_OFFSET = 50198263
SHOP_ROW_COUNT = 341
MAP_SCAN_START = 45_800_000
MAP_SCAN_END = 46_000_000
CATALOG_SCAN_START = 32_000_000
CATALOG_SCAN_END = 34_000_000
LOCALIZATION_LIMIT = 35_000_000

COSTUME_TYPE_CLOTHES = 1
COSTUME_TYPE_WEAPON = 2
COSTUME_KIND_BY_TYPE = {
    COSTUME_TYPE_CLOTHES: "outfit",
    COSTUME_TYPE_WEAPON: "weapon",
}
SHOP_CATEGORY_COSTUME = 105
SHOP_TYPE_COSTUME = 3
WEB_IMAGE_SIZE = 384
WEB_IMAGE_QUALITY = 86

CURRENCY_KNOWN_KEYS = {
    4022310001: "ITEM_NAME_CONSUME_COSTUME_REPLACE_TICKET_4022310001",
    4022410001: "ITEM_NAME_CONSUME_COSTUME_SPECIAL_TICKET_4022410001",
    4022413001: "ITEM_NAME_CONSUME_COSTUME_SPECIAL_TICKET_4022413001",
}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_str7(raw: bytes, pos: int) -> tuple[str, int]:
    """Read a .NET BinaryWriter string (7-bit encoded byte length + UTF-8)."""
    shift = 0
    length = 0
    while True:
        byte = raw[pos]
        pos += 1
        length |= (byte & 0x7F) << shift
        if not byte & 0x80:
            break
        shift += 7
    value = raw[pos:pos + length].decode("utf-8", "replace")
    return value, pos + length


def parse_costume_row(raw: bytes, pos: int) -> tuple[dict, int]:
    start = pos
    row: dict = {"offset": start}
    row["index"] = struct.unpack_from("<q", raw, pos)[0]
    pos += 8
    row["effect"], pos = read_str7(raw, pos)
    row["codes"] = []
    for _ in range(3):
        value, pos = read_str7(raw, pos)
        row["codes"].append(value)
    row["view"] = struct.unpack_from("<i", raw, pos)[0]
    pos += 4
    row["type"] = struct.unpack_from("<b", raw, pos)[0]
    pos += 1
    row["sub1"] = struct.unpack_from("<i", raw, pos)[0]
    pos += 4
    row["sub2"] = struct.unpack_from("<i", raw, pos)[0]
    pos += 4
    row["char"] = struct.unpack_from("<q", raw, pos)[0]
    pos += 8
    row["pawns"] = []
    for _ in range(3):
        pawn, pos = read_str7(raw, pos)
        mesh, pos = read_str7(raw, pos)
        scale = struct.unpack_from("<f", raw, pos)[0]
        pos += 4
        row["pawns"].append({"pawn": pawn, "mesh": mesh, "scale": scale})
    row["fx"] = []
    for _ in range(4):
        value, pos = read_str7(raw, pos)
        row["fx"].append(value)
    row["icon"], pos = read_str7(raw, pos)
    row["image"], pos = read_str7(raw, pos)
    row["name_key"], pos = read_str7(raw, pos)
    row["purchase"] = bool(struct.unpack_from("<?", raw, pos)[0])
    pos += 1
    return row, pos


def _valid_costume_table(raw: bytes, header_offset: int) -> int | None:
    if header_offset < 0 or header_offset + 8 > len(raw):
        return None
    count = struct.unpack_from("<i", raw, header_offset)[0]
    if not 50 <= count <= 10_000:
        return None
    pos = header_offset + 4
    seen: set[int] = set()
    try:
        for _ in range(count):
            row, pos = parse_costume_row(raw, pos)
            if row["type"] not in COSTUME_KIND_BY_TYPE and row["type"] != 5:
                return None
            if not (0 < row["index"] <= 10**12) or row["index"] in seen:
                return None
            seen.add(row["index"])
    except Exception:
        return None
    return header_offset


def discover_costume_count_offset(raw: bytes) -> int:
    if _valid_costume_table(raw, COSTUME_COUNT_OFFSET) is not None:
        return COSTUME_COUNT_OFFSET
    anchor = struct.pack("<q", 1001000)
    pos = raw.find(anchor)
    while pos >= 0:
        header = pos - 4
        if _valid_costume_table(raw, header) is not None:
            return header
        pos = raw.find(anchor, pos + 1)
    raise ValueError("could not locate cCostumeBasicTable")


def parse_costume_rows(raw: bytes, count_offset: int | None = None) -> list[dict]:
    offset = discover_costume_count_offset(raw) if count_offset is None else count_offset
    count = struct.unpack_from("<i", raw, offset)[0]
    pos = offset + 4
    rows = []
    for _ in range(count):
        row, pos = parse_costume_row(raw, pos)
        rows.append(row)
    return rows


SHOP_STRING_FIELDS = (
    "DATE_SALE_START", "DATE_SALE_END", "DATE_DISCOUNT_START", "DATE_DISCOUNT_END",
    "PRODUCT_NAME_STRKEY", "PRODUCT_DESC_STRKEY", "ICON_01", "IMG_01", "IMG_02",
)


def parse_shop_row(raw: bytes, start: int) -> tuple[int, dict]:
    """Parse one cShopBasicTable record (schema order from cShopBasicTable.cs)."""
    pos = start
    row: dict = {"offset": start}

    def rd(name: str, fmt: str) -> None:
        nonlocal pos
        row[name] = struct.unpack_from(fmt, raw, pos)[0]
        pos += struct.calcsize(fmt)

    def rs(name: str) -> None:
        nonlocal pos
        row[name], pos = read_str7(raw, pos)

    rd("PRODUCT_INDEX", "<q")
    rd("PRODUCT_SUB_KEY", "<q")
    rd("SHOP_INDEX", "<q")
    rd("SHOP_TYPE", "<b")
    for name in ("ONLY_WEB_FLAG", "ONLY_PC_FLAG", "CHECK_TAX", "CHECK_ALL_BUY"):
        rd(name, "<?")
    rd("SHOP_RANDOM_INDEX", "<q")
    rd("ITEM_INDEX", "<q")
    rd("REIN_VALUE", "<i")
    rd("ITEM_COUNT", "<i")
    rd("PRICE_ITEM_INDEX", "<q")
    rd("PRICE_VALUE", "<q")
    rd("LOC_KO", "<q")
    rd("LOC_EN", "<q")
    rd("LOC_ZH", "<q")
    rd("BONUS_PRICE_TYPE", "<h")
    rd("BONUS_PRICE_VALUE", "<q")
    for name in ("DATE_SALE_START", "DATE_SALE_END", "DATE_DISCOUNT_START", "DATE_DISCOUNT_END"):
        rs(name)
    rd("DISCOUNT_PRICE_VALUE", "<q")
    rd("LOC_DISCOUNT_KO", "<q")
    rd("LOC_DISCOUNT_EN", "<q")
    rd("LOC_DISCOUNT_ZH", "<q")
    rd("SEMIGACHA_LOCK_FLAG", "<?")
    for i in (1, 2, 3):
        rd(f"CONDITION_TYPE_{i}", "<b")
        rd(f"CONDITION_VALUE_{i}", "<q")
    rd("BUY_LIMIT_RESET_TYPE", "<b")
    rd("BUY_LIMIT_RESET_VALUE", "<i")
    rd("BUY_LIMIT_COUNT", "<q")
    rd("BUY_ONCE_LIMIT_COUNT", "<q")
    rd("USE_ON_PURCHASE", "<?")
    rd("GUILD_GIFT_INDEX", "<q")
    rd("GUILD_GIFT_VALUE", "<i")
    rd("CATEGORY", "<i")
    rs("PRODUCT_NAME_STRKEY")
    rs("PRODUCT_DESC_STRKEY")
    rs("ICON_01")
    rs("IMG_01")
    rs("IMG_02")
    return pos, row


def _valid_shop_table(raw: bytes, header_offset: int) -> int | None:
    if header_offset < 0 or header_offset + 8 > len(raw):
        return None
    count = struct.unpack_from("<i", raw, header_offset)[0]
    if not 50 <= count <= 10_000:
        return None
    pos = header_offset + 4
    try:
        for _ in range(count):
            pos, row = parse_shop_row(raw, pos)
            if not (0 < row["PRODUCT_INDEX"] <= 10**9):
                return None
            if not (0 <= row["PRODUCT_SUB_KEY"] <= 10**12):
                return None
            if not (0 <= row["SHOP_TYPE"] <= 20):
                return None
            if not (0 <= row["CATEGORY"] <= 100_000):
                return None
            if not (0 <= row["ITEM_INDEX"] <= 10**12):
                return None
            if not (0 <= row["PRICE_VALUE"] <= 10**15):
                return None
    except Exception:
        return None
    return header_offset


def discover_shop_count_offset(raw: bytes) -> int:
    if _valid_shop_table(raw, SHOP_COUNT_OFFSET) is not None:
        return SHOP_COUNT_OFFSET
    anchor = struct.pack("<q", 50004)
    pos = raw.find(anchor, MAP_SCAN_START)
    while pos >= 0:
        header = pos - 4
        if _valid_shop_table(raw, header) is not None:
            return header
        pos = raw.find(anchor, pos + 1)
    raise ValueError("could not locate cShopBasicTable")


def parse_shop_rows(raw: bytes, count_offset: int | None = None) -> list[dict]:
    offset = discover_shop_count_offset(raw) if count_offset is None else count_offset
    count = struct.unpack_from("<i", raw, offset)[0]
    pos = offset + 4
    rows = []
    for _ in range(count):
        pos, row = parse_shop_row(raw, pos)
        rows.append(row)
    return rows


def _is_map_record(raw: bytes, offset: int) -> bool:
    if offset < 0 or offset + 34 > len(raw):
        return False
    item = struct.unpack_from("<q", raw, offset)[0]
    kind = struct.unpack_from("<H", raw, offset + 8)[0]
    costume = struct.unpack_from("<i", raw, offset + 10)[0]
    if not (4_000_000_000 <= item <= 4_999_999_999):
        return False
    if not (1 <= kind <= 16):
        return False
    if not (1_000_000 <= costume <= 3_500_000):
        return False
    return raw[offset + 14:offset + 34] == b"\x00" * 20


def find_item_costume_map(raw: bytes) -> list[dict]:
    """Find every 34-byte kind-4 item -> costume link record near 45.88-45.92 MB.

    The records are split into separate runs (the longest has 378 rows; six
    smaller runs hold the remaining weapon/pose links). Every run in the scan
    window is collected so weapon costume prices join to their shop rows.
    """
    records = []
    offset = MAP_SCAN_START
    while offset + 34 <= MAP_SCAN_END:
        if _is_map_record(raw, offset):
            kind = struct.unpack_from("<H", raw, offset + 8)[0]
            if kind == 4:
                records.append({
                    "offset": offset,
                    "item_index": struct.unpack_from("<q", raw, offset)[0],
                    "kind": kind,
                    "costume_index": struct.unpack_from("<i", raw, offset + 10)[0],
                })
            offset += 34
        else:
            offset += 1
    return records


def map_record_runs(records: list[dict]) -> list[list[int]]:
    """Group consecutive link records into [start_offset, row_count] runs."""
    runs: list[list[int]] = []
    for rec in records:
        offset = int(rec["offset"])
        if runs and offset == runs[-1][0] + runs[-1][1] * 34:
            runs[-1][1] += 1
        else:
            runs.append([offset, 1])
    return runs


def parse_ui_catalog_pairs(raw: bytes) -> dict[str, str]:
    """Parse UI_ICON_*/UI_IMAGE_* -> SPR_*/IMG_* asset key pairs."""
    pairs: dict[str, str] = {}
    pos = CATALOG_SCAN_START
    end = min(CATALOG_SCAN_END, len(raw))
    while pos < end:
        length = raw[pos]
        if 4 <= length <= 120 and pos + 1 + length < len(raw):
            key = raw[pos + 1:pos + 1 + length]
            if re.fullmatch(rb"UI_(ICON|IMAGE)_[A-Za-z0-9_]+", key):
                nxt = pos + 1 + length
                length2 = raw[nxt] if nxt < len(raw) else 0
                if 4 <= length2 <= 160 and nxt + 1 + length2 <= len(raw):
                    value = raw[nxt + 1:nxt + 1 + length2]
                    if re.fullmatch(rb"[A-Za-z0-9_]+", value) and value.startswith((b"IMG_", b"SPR_")):
                        pairs[key.decode("ascii")] = value.decode("ascii")
                        pos = nxt + 1 + length2
                        continue
        pos += 1
    return pairs


def localization_strings(raw: bytes, key: str) -> list[str] | None:
    """Parse the 9 locale strings that follow a localization key."""
    key_bytes = key.encode("utf-8")
    start = 0
    while True:
        hit = raw.find(key_bytes, start, LOCALIZATION_LIMIT)
        if hit < 0:
            return None
        try:
            pos = hit + len(key_bytes)
            values = []
            for _ in range(9):
                value, pos = read_str7(raw, pos)
                values.append(value)
            if any(values):
                return values
        except Exception:
            pass
        start = hit + 1


def pick_english(values: list[str] | None) -> tuple[str, str, bool]:
    if not values:
        return "", "", True
    local = values[0] if values else ""
    for index in (1, 6, 2):
        if len(values) > index and values[index].strip():
            return values[index].replace("\xa0", " ").strip(), local, False
    # Fall back to any Latin-script string (last resort for records with fewer locales).
    for value in values:
        if re.search(r"[A-Za-z]", value):
            return value.replace("\xa0", " ").strip(), local, False
    return "", local, True


def currency_loc_key(raw: bytes, item_id: int) -> str | None:
    if item_id in CURRENCY_KNOWN_KEYS:
        return CURRENCY_KNOWN_KEYS[item_id]
    pattern = re.compile(rb"ITEM_NAME_CONSUME_[A-Z0-9_]*COSTUME[A-Z0-9_]*_" + str(item_id).encode() + rb"(?![0-9])")
    for match in pattern.finditer(raw, 0, LOCALIZATION_LIMIT):
        return match.group(0).decode("ascii")
    return None


def build_dataset(raw: bytes, k78_path: Path) -> tuple[dict, dict]:
    costume_count_offset = discover_costume_count_offset(raw)
    shop_count_offset = discover_shop_count_offset(raw)
    costume_rows = parse_costume_rows(raw, costume_count_offset)
    shop_rows = parse_shop_rows(raw, shop_count_offset)
    map_rows = find_item_costume_map(raw)
    catalog = parse_ui_catalog_pairs(raw)

    item_to_costume: dict[int, int] = {}
    for rec in map_rows:
        item_to_costume.setdefault(rec["item_index"], rec["costume_index"])
    costume_to_map: dict[int, dict] = {}
    for rec in map_rows:
        costume_to_map.setdefault(rec["costume_index"], rec)

    shop_by_item = {
        row["ITEM_INDEX"]: row for row in shop_rows
        if row["CATEGORY"] == SHOP_CATEGORY_COSTUME or row["SHOP_TYPE"] == SHOP_TYPE_COSTUME
    }

    k78 = json.loads(k78_path.read_text(encoding="utf-8"))
    k78_heroes = k78["heroes"] if isinstance(k78, dict) and "heroes" in k78 else k78
    roster_by_char: dict[int, dict] = {}
    for hero in k78_heroes:
        basic = hero.get("basic_row") or {}
        char_index = basic.get("CHARACTER_INDEX")
        if char_index:
            roster_by_char[int(char_index)] = hero

    included_rows = []
    for row in costume_rows:
        kind = COSTUME_KIND_BY_TYPE.get(row["type"])
        if not kind:
            continue
        hero = roster_by_char.get(int(row["char"]))
        if not hero:
            continue
        basic_index = hero["basic_row"].get(
            "CLO_COSTUME_INDEX" if row["type"] == COSTUME_TYPE_CLOTHES else "WPN_COSTUME_INDEX"
        )
        is_default = bool(
            not row["purchase"] and basic_index is not None and int(row["index"]) == int(basic_index)
        )
        included_rows.append((hero, row, is_default))

    currencies_used: set[int] = set()
    missing_shop = []
    rows_out: list[dict] = []
    for hero, row, is_default in included_rows:
        cost = None
        shop = None
        map_rec = costume_to_map.get(row["index"])
        if map_rec:
            shop = shop_by_item.get(map_rec["item_index"])
        if shop:
            amount = int(shop["DISCOUNT_PRICE_VALUE"]) if int(shop["DISCOUNT_PRICE_VALUE"]) > 0 else int(shop["PRICE_VALUE"])
            cost = {
                "currency_item_id": int(shop["PRICE_ITEM_INDEX"]),
                "amount": amount,
                "list_amount": int(shop["PRICE_VALUE"]),
                "discount_amount": int(shop["DISCOUNT_PRICE_VALUE"]) if int(shop["DISCOUNT_PRICE_VALUE"]) > 0 else 0,
            }
            currencies_used.add(int(shop["PRICE_ITEM_INDEX"]))
        elif row["purchase"]:
            missing_shop.append(row["index"])

        name_en, name_local, name_missing_en = pick_english(localization_strings(raw, row["name_key"]))
        image_sprite = catalog.get(row["image"], "")
        hero_code = hero["code"]
        image_file = f"{re.sub(r'[^a-z0-9]+', '', hero_code.lower())}_{row['index']}.webp"
        rows_out.append({
            "hero_code": hero_code,
            "character_index": int(row["char"]),
            "index": int(row["index"]),
            "kind": COSTUME_KIND_BY_TYPE[int(row["type"])],
            "costume_type": int(row["type"]),
            "code": row["codes"][0] if row["codes"] else "",
            "name": name_en or name_local,
            "name_local": name_local,
            "name_missing_en": name_missing_en,
            "name_strkey": row["name_key"],
            "image": f"/static/images/costumes/{image_file}",
            "image_file": image_file,
            "image_asset_key": row["image"],
            "image_sprite": image_sprite,
            "table_offset": row["offset"],
            "default": is_default,
            "purchase_able": bool(row["purchase"]),
            "cost": cost,
            "shop_item_index": int(shop["ITEM_INDEX"]) if shop else (int(map_rec["item_index"]) if map_rec else None),
            "shop_product_sub_key": int(shop["PRODUCT_SUB_KEY"]) if shop else None,
            "shop_offset": int(shop["offset"]) if shop else None,
            "map_offset": int(map_rec["offset"]) if map_rec else None,
        })

    # Build currency metadata for currencies used by included outfit and weapon costumes.
    currencies: dict[str, dict] = {}
    for item_id in sorted(currencies_used):
        loc_key = currency_loc_key(raw, item_id)
        values = localization_strings(raw, loc_key) if loc_key else None
        name_en, name_local, name_missing_en = pick_english(values)
        icon_ui_key = next(
            (key for key in catalog if key.startswith("UI_ICON_") and "COSTUME" in key and key.endswith(f"_{item_id}")),
            "",
        )
        currencies[str(item_id)] = {
            "item_id": item_id,
            "name": name_en or name_local or f"Currency {item_id}",
            "name_local": name_local,
            "name_missing_en": name_missing_en,
            "name_strkey": loc_key or "",
            "icon": f"/static/images/costumes/currency_{item_id}.webp",
            "icon_ui_key": icon_ui_key,
            "icon_sprite": catalog.get(icon_ui_key, "") if icon_ui_key else "",
        }

    # Group by hero code in K78 order.
    heroes_order = [h["code"] for h in k78_heroes]
    heroes: dict[str, dict] = {}
    for row in rows_out:
        heroes.setdefault(row["hero_code"], {
            "code": row["hero_code"],
            "name": next(h["name"] for h in k78_heroes if h["code"] == row["hero_code"]),
            "character_index": row["character_index"],
            "costumes": [],
        })["costumes"].append(row)
    for code in list(heroes):
        for costume in heroes[code]["costumes"]:
            costume["cost"] = (
                {
                    **costume["cost"],
                    "currency_name": currencies[str(costume["cost"]["currency_item_id"])]["name"],
                    "currency_icon": currencies[str(costume["cost"]["currency_item_id"])]["icon"],
                } if costume["cost"] else None
            )
    heroes = {code: heroes[code] for code in heroes_order if code in heroes}

    all_costumes = [c for h in heroes.values() for c in h["costumes"]]
    counts = {
        "heroes_with_costumes": len(heroes),
        "heroes_with_weapon_costumes": len({c["hero_code"] for c in all_costumes if c["kind"] == "weapon"}),
        "costumes": len(all_costumes),
        "outfits": sum(1 for c in all_costumes if c["kind"] == "outfit"),
        "weapon_costumes": sum(1 for c in all_costumes if c["kind"] == "weapon"),
        "default_costumes": sum(1 for c in all_costumes if c["default"]),
        "default_outfits": sum(1 for c in all_costumes if c["default"] and c["kind"] == "outfit"),
        "default_weapons": sum(1 for c in all_costumes if c["default"] and c["kind"] == "weapon"),
        "purchaseable": sum(1 for c in all_costumes if c["purchase_able"]),
        "purchaseable_outfits": sum(1 for c in all_costumes if c["purchase_able"] and c["kind"] == "outfit"),
        "purchaseable_weapons": sum(1 for c in all_costumes if c["purchase_able"] and c["kind"] == "weapon"),
        "priced": sum(1 for c in all_costumes if c["cost"]),
        "with_images": sum(1 for c in all_costumes if c["image_sprite"]),
        "missing_english_names": sum(1 for c in all_costumes if c["name_missing_en"]),
        "currencies": len(currencies),
        "currency_usage": dict(Counter(str(c["cost"]["currency_item_id"]) for c in all_costumes if c["cost"])),
        "costume_table_rows": len(costume_rows),
        "shop_table_rows": len(shop_rows),
        "item_costume_map_rows": len(map_rows),
        "item_costume_map_runs": len(map_record_runs(map_rows)),
        "shop_costume_rows": len(shop_by_item),
    }

    source = {
        "patch_table": DEFAULT_PATCH.name,
        "patch_sha256": hashlib.sha256(raw).hexdigest(),
        "costume_table": {
            "name": "cCostumeBasicTable",
            "count_offset": costume_count_offset,
            "rows": len(costume_rows),
        },
        "shop_table": {
            "name": "cShopBasicTable",
            "count_offset": shop_count_offset,
            "rows": len(shop_rows),
        },
        "item_costume_map": {
            "offset": map_rows[0]["offset"] if map_rows else None,
            "record_size": 34,
            "rows": len(map_rows),
            "runs": len(map_record_runs(map_rows)),
            "run_offsets": [run[0] for run in map_record_runs(map_rows)],
        },
        "catalog_pairs": len(catalog),
    }

    payload = {
        "schema": "k91.hero_costumes.v1",
        "source": source,
        "counts": counts,
        "currencies": currencies,
        "heroes": heroes,
        "missing_shop_costume_indexes": missing_shop,
        "notes": [
            "COSTUME_TYPE 1 (clothing outfits) and COSTUME_TYPE 2 (weapon costumes) rows for the 75 K78 heroes with a basic costume row are included; COSTUME_TYPE 5 pose packages are excluded.",
            "Basic outfits and default weapons have COSTUME_PURCHASE_ABLE = 0 and no shop row; they match basic_row.CLO_COSTUME_INDEX / WPN_COSTUME_INDEX and are shown as default items with no cost.",
            "Paid costumes join COSTUME_INDEX -> item-costume link table (461 kind-4 records in 7 runs) -> cShopBasicTable ITEM_INDEX (SHOP_TYPE 3, CATEGORY 105).",
            "Cost = PRICE_VALUE in PRICE_ITEM_INDEX currency; no costume shop row has an active discount in this PatchTable. Costs are raw local table values and are not checked in game.",
            "Currency names come from local ITEM_NAME_CONSUME_COSTUME_* localization records; outfit names come from CHARACTER_COSTUME_NAME_* and weapon names from CHARACTER_WPN_NAME_* (English locale index 1, else 6).",
            "Costume images are local IMG_Portrait_CLO_* outfit and IMG_Portrait_WPN_* weapon Texture2D assets converted to 384x384 WebP.",
        ],
    }
    return payload, {"catalog": catalog, "costume_rows": costume_rows, "shop_rows": shop_rows}


def validate_payload(payload: dict, images_dir: Path | None, allow_content_drift: bool = False) -> dict:
    heroes = payload["heroes"]
    all_costumes = [c for h in heroes.values() for c in h["costumes"]]
    by_index = {c["index"]: c for c in all_costumes}
    check_list = []

    def add(name: str, ok: bool, detail: str = "", drift_tolerated: bool = False) -> None:
        check_list.append({
            "name": name,
            "pass": bool(ok),
            "detail": detail,
            "drift_tolerated": bool(drift_tolerated),
        })

    outfits = [c for c in all_costumes if c["kind"] == "outfit"]
    weapons = [c for c in all_costumes if c["kind"] == "weapon"]
    add("roster heroes with costumes = 75", len(heroes) == 75, str(len(heroes)), drift_tolerated=True)
    add("roster clothing costumes = 129", len(outfits) == 129, str(len(outfits)), drift_tolerated=True)
    add("roster weapon costumes = 130", len(weapons) == 130, str(len(weapons)), drift_tolerated=True)
    add("default outfits = 75", sum(1 for c in outfits if c["default"]) == 75, str(sum(1 for c in outfits if c["default"])), drift_tolerated=True)
    add("default weapons = 75", sum(1 for c in weapons if c["default"]) == 75, str(sum(1 for c in weapons if c["default"])), drift_tolerated=True)
    add("purchaseable costumes = 109", sum(1 for c in all_costumes if c["purchase_able"]) == 109, str(sum(1 for c in all_costumes if c["purchase_able"])), drift_tolerated=True)
    add("all purchaseable costumes have a shop cost", all(c["cost"] for c in all_costumes if c["purchase_able"]))
    add("default costumes have no cost", all(c["cost"] is None for c in all_costumes if c["default"]))
    add("all costumes have an image sprite", all(c["image_sprite"] for c in all_costumes), str(sum(1 for c in all_costumes if c["image_sprite"])))
    add("no missing English names", all(not c["name_missing_en"] for c in all_costumes), str(sum(1 for c in all_costumes if c["name_missing_en"])))

    sunset = by_index.get(1069001)
    school = by_index.get(1069003)
    add("Clair2 Sunset Rouge = 9 Normal Costume Tickets",
        bool(sunset and sunset["cost"] and sunset["cost"]["amount"] == 9 and sunset["cost"]["currency_item_id"] == 4022310001),
        json.dumps(sunset["cost"] if sunset else None), drift_tolerated=True)
    add("Clair2 Shooter School Outfit = 6 Special Costume Tickets",
        bool(school and school["cost"] and school["cost"]["amount"] == 6 and school["cost"]["currency_item_id"] == 4022410001),
        json.dumps(school["cost"] if school else None), drift_tolerated=True)
    retiff_weapon = by_index.get(2001002)
    add("Retiff Black Dragonic weapon = 5 Normal Costume Tickets",
        bool(retiff_weapon and retiff_weapon["cost"] and retiff_weapon["cost"]["amount"] == 5 and retiff_weapon["cost"]["currency_item_id"] == 4022310001),
        json.dumps(retiff_weapon["cost"] if retiff_weapon else None), drift_tolerated=True)
    jaina_weapon = by_index.get(2081002)
    add("Jaina Black Dragonic Shotgun = 5 Jaina Exclusive Costume Tickets",
        bool(jaina_weapon and jaina_weapon["cost"] and jaina_weapon["cost"]["amount"] == 5 and jaina_weapon["cost"]["currency_item_id"] == 4022413001),
        json.dumps(jaina_weapon["cost"] if jaina_weapon else None), drift_tolerated=True)
    add("currencies found = 3", len(payload["currencies"]) == 3, ",".join(payload["currencies"]), drift_tolerated=True)
    add("costume table rows = 592", payload["counts"]["costume_table_rows"] == 592, drift_tolerated=True)
    add("shop table rows = 341", payload["counts"]["shop_table_rows"] == 341, drift_tolerated=True)
    add("item-costume link rows = 461", payload["counts"]["item_costume_map_rows"] == 461, str(payload["counts"]["item_costume_map_rows"]), drift_tolerated=True)
    add("item-costume link runs = 7", payload["counts"]["item_costume_map_runs"] == 7, str(payload["counts"]["item_costume_map_runs"]), drift_tolerated=True)
    add("no purchaseable costume without shop cost", not payload["missing_shop_costume_indexes"], ",".join(map(str, payload["missing_shop_costume_indexes"])))

    if images_dir is not None:
        drift_note = " (allowed content drift; extract new images before release)"
        missing_images = [c["image"] for c in all_costumes if not (images_dir / c["image_file"]).exists()]
        missing_icons = [
            cid for cid, cur in payload["currencies"].items()
            if not (images_dir / Path(cur["icon"]).name).exists()
        ]
        image_note = drift_note if (allow_content_drift and missing_images) else ""
        icon_note = drift_note if (allow_content_drift and missing_icons) else ""
        add("all costume WebP images exist", not missing_images, f"{len(missing_images)} missing{image_note}", drift_tolerated=True)
        add("all currency icons exist", not missing_icons, ",".join(missing_icons) + icon_note, drift_tolerated=True)

    return {
        "schema": "k91.hero_costumes.validation.v1",
        "checks": check_list,
        "all_checks_pass": all(c["pass"] for c in check_list),
    }


def validation_status(validation: dict, allow_content_drift: bool = False) -> str:
    """Return ok, warning or failed; drift never hides structural failures."""
    failed = [check for check in validation["checks"] if not check["pass"]]
    if not failed:
        return "ok"
    if allow_content_drift and all(check.get("drift_tolerated") for check in failed):
        return "warning"
    return "failed"


def convert_images(payload: dict, images_src: Path, static_images: Path, loot_icons: Path) -> dict:
    static_images.mkdir(parents=True, exist_ok=True)
    converted = 0
    skipped = 0
    missing_src = []
    for hero in payload["heroes"].values():
        for costume in hero["costumes"]:
            dst = static_images / costume["image_file"]
            src = images_src / (costume["image_sprite"] + ".png")
            if src.exists():
                with Image.open(src) as im:
                    im = im.convert("RGBA").resize((WEB_IMAGE_SIZE, WEB_IMAGE_SIZE), Image.LANCZOS)
                    im.save(dst, "WEBP", quality=WEB_IMAGE_QUALITY, method=4)
                converted += 1
            elif dst.exists():
                skipped += 1
            else:
                missing_src.append(costume["image_sprite"])
    icons = []
    for cid, currency in payload["currencies"].items():
        dst = static_images / Path(currency["icon"]).name
        if dst.exists():
            icons.append({"item_id": int(cid), "status": "existing", "bytes": dst.stat().st_size})
            continue
        candidates = [
            images_src / f"{dst.stem}.png",
            images_src / dst.name,
            loot_icons / f"{cid}.webp",
            loot_icons / f"{cid}.png",
        ]
        src = next((p for p in candidates if p.exists()), None)
        if not src:
            icons.append({"item_id": int(cid), "status": "missing"})
            continue
        if src.suffix.lower() == ".webp":
            shutil.copyfile(src, dst)
        else:
            with Image.open(src) as im:
                im = im.convert("RGBA")
                im.save(dst, "WEBP", quality=86, method=4, alpha_quality=100)
        icons.append({"item_id": int(cid), "status": "copied", "source": str(src), "bytes": dst.stat().st_size})
    return {"converted": converted, "skipped": skipped, "missing_src": missing_src, "icons": icons}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--patch", type=Path, default=DEFAULT_PATCH)
    parser.add_argument("--k78", type=Path, default=DEFAULT_K78)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--static-images", type=Path, default=DEFAULT_STATIC_IMAGES)
    parser.add_argument("--images-src", type=Path, default=None, help="directory with extracted costume PNGs")
    parser.add_argument("--loot-icons", type=Path, default=DEFAULT_LOOT_ICONS)
    parser.add_argument("--no-convert", action="store_true", help="skip image conversion/validation")
    parser.add_argument("--allow-content-drift", action="store_true", help="keep going when new costume images are missing (updater)")
    args = parser.parse_args()

    raw = args.patch.read_bytes()
    payload, extras = build_dataset(raw, args.k78)

    image_report = None
    if args.images_src and not args.no_convert:
        if not args.images_src.is_dir():
            print(f"ERROR: images source directory not found: {args.images_src}", file=sys.stderr)
            return 2
        image_report = convert_images(payload, args.images_src, args.static_images, args.loot_icons)
        if image_report["missing_src"]:
            print("WARNING: missing costume source PNGs:", len(image_report["missing_src"]), file=sys.stderr)

    validation = validate_payload(payload, None if args.no_convert else args.static_images, args.allow_content_drift)
    payload["validation"] = validation
    if image_report is not None:
        payload["image_conversion"] = image_report

    args.out_dir.mkdir(parents=True, exist_ok=True)
    with (args.out_dir / "k91_hero_costumes.json").open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=1)
        handle.write("\n")
    with (args.out_dir / "k91_validation.json").open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(validation, handle, ensure_ascii=False, indent=1)
        handle.write("\n")

    print(
        f"Wrote {args.out_dir / 'k91_hero_costumes.json'}: "
        f"{payload['counts']['heroes_with_costumes']} heroes, {payload['counts']['costumes']} costumes "
        f"({payload['counts']['outfits']} outfits + {payload['counts']['weapon_costumes']} weapon costumes, "
        f"{payload['counts']['priced']} priced), {payload['counts']['currencies']} currencies"
    )
    if image_report is not None:
        print(
            f"Images: converted {image_report['converted']}, kept {image_report['skipped']}, "
            f"icons {len(image_report['icons'])}"
        )
    status = validation_status(validation, args.allow_content_drift)
    if status != "ok":
        label = "VALIDATION WARNINGS (content drift allowed):" if status == "warning" else "VALIDATION FAILED:"
        print(label)
        for check in validation["checks"]:
            if not check["pass"]:
                print(f"  - {check['name']} ({check['detail']})")
        return 0 if status == "warning" else 1
    print(f"Validation passed: {len(validation['checks'])} checks")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
