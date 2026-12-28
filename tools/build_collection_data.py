#!/usr/bin/env python3
"""Build the native Collection Book dataset for the GEM Index app.

Decodes the four native collection families from PatchTable_latest.bin:
  * Hero Collection    (cCollectionBasicTable type 1 + cHeroCollectionTable
                        + cHeroGrowTable)
  * Item Collection    (cCollectionBasicTable type 2 + cItemCollectionTable)
  * Pet Collection     (cPetBasicTable + cPetResourceTable
                        + cPetCollectionTable + pet passive skill probes)
  * Monster Collection (cCollectionBasicTable type 4 + cMonsterCollectionTable
                        + cMonsterGrowTable)

It joins local app data for names, icons, maps, monsters, drops and crafting,
and extracts English text from the PatchTable localization blocks.

Output: data/collection_data.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import Counter, OrderedDict, defaultdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_INPUT = ROOT / "PatchTable_latest.bin"
DEFAULT_PROBE = ROOT / "data" / "probes" / "patchtable_full_keys.json"
DEFAULT_GEM = ROOT / "data" / "gem_loot_finder.json"
DEFAULT_K78_HEROES_OUT = ROOT / "data" / "research" / "k78_hero_pipeline" / "outputs" / "k78_heroes.json"
DEFAULT_K78_HEROES_WEB = ROOT / "data" / "research" / "k78_hero_pipeline" / "web" / "k78_heroes_web.json"
DEFAULT_K78_CRAFTING = ROOT / "data" / "research" / "k78_crafting_pipeline" / "web" / "k78_crafting_web.json"
DEFAULT_K82 = ROOT / "data" / "research" / "k82_equipment_base_stats_pipeline" / "web" / "k82_equipment_base_stats_web.json"
DEFAULT_K89 = ROOT / "data" / "research" / "k89_crafted_items_pipeline" / "web" / "k89_crafted_items_web.json"
DEFAULT_PROBE_DIR = ROOT / "data" / "research" / "k78_hero_pipeline" / "probes"
DEFAULT_CATALOG = DEFAULT_PROBE_DIR / "probe_asset_catalog_full.json"
DEFAULT_OUT = ROOT / "data" / "collection_data.json"
DEFAULT_ICON_DIR = ROOT / "static" / "images" / "pets"
DEFAULT_LOOT_ICON_DIR = ROOT / "loot_icons" / "items"
DEFAULT_BOSS_ICON_DIR = ROOT / "boss_icons"
DEFAULT_ABILITY_MAP = ROOT / "data" / "ability_type_map.json"

SCHEMA = "gem_index.collections.v1"

# Table anchors are count offsets; records start immediately after the 4-byte count.
TABLE_ANCHORS = {
    "collection_basic": (50632774, 625),
    "hero_collection": (50684150, 71),
    "hero_grow": (50689048, 331),
    "item_collection": (50702292, 1635),
    "pet_collection": (50826556, 24),
    "monster_collection": (50827544, 1495),
    "monster_grow": (50911268, 299),
    "pet_basic": (51179165, 44),
    "pet_resource": (51184759, 44),
}

GRADE_LABELS = {1: "Normal", 2: "Magic", 3: "Rare", 4: "Epic", 5: "Legendary"}
GRADE_WORDS = {"normal": 1, "magic": 2, "rare": 3, "epic": 4, "legendary": 5, "hero": 5}
ITEM_TABS = {1: ("attack", "Attack"), 2: ("defense", "Defense"), 3: ("etc", "ETC"), 4: ("event", "Event")}
GROW_TYPE_LABELS = {0: "Level", 1: "Skill Level", 2: "Costume"}
ABILITY_LABEL_OVERRIDES = {
    "MHP_IN": "Max HP",
    "MHP_IN_RATE": "Max HP",
    "MSP_IN": "Max SP",
    "HP_REGEN_IN": "HP Recovery",
    "SP_REGEN_IN": "SP Recovery",
    "ATK_IN": "Attack",
    "HIT_IN": "Hit",
    "DEF_IN": "Defense",
    "IDEF_IN": "Defense Negation",
    "IDEF_DEF_IN": "Defense Negation",
    "EVA_IN": "Evasion",
    "CRI_IN": "Critical",
    "CRI_ATK_IN": "Critical Damage",
    "CRI_RES_IN": "Critical Resistance",
    "CRI_ATK_RES_IN": "Critical Damage Resistance",
    "CC_HIT_PROB_IN": "Status Effect Chance",
    "CC_RES_IN": "Status Effect Resistance",
    "CC_RES_PROB_IN": "Status Effect Resistance",
    "COOL_TIME_IN": "Cooldown",
    "EXP_RATE_IN_RATE": "Hero EXP Gain",
    "VIS_RATE_IN_RATE": "Vis Gain",
    "HP_HEAL_POTION_RATE_IN_RATE": "HP Potion Recovery",
    "HP_POTION_QUANTITY_IN": "Max Number of HP Potions",
    "PVP_ATK_IN": "PvP Attack",
    "PVP_DEF_IN": "PvP Defense",
    "BLK_IN": "Block",
    "ICE_ATK_IN": "Ice Attack",
    "FIRE_ATK_IN": "Fire Attack",
    "LIGHTNING_ATK_IN": "Lightning Attack",
    "ASPD_IN": "Attack Speed",
    "MSPD_IN": "Move Speed",
    "LIGHT_ATK_IN": "Light Attack",
    "PSY_ATK_IN": "Psy Attack",
    "BOSS_ATK_IN": "Boss Attack",
    "RANGE_ATK_IN": "Range Attack",
    "FIRE_DEF_IN": "Fire Defense",
    "ICE_DEF_IN": "Ice Defense",
    "LIGHT_DEF_IN": "Light Defense",
    "PSY_DEF_IN": "Psy Defense",
    "BOSS_DEF_IN": "Boss Defense",
    "MELEE_DEF_IN": "Melee Defense",
    "RANGE_DEF_IN": "Range Defense",
    "MAGIC_DEF_IN": "Magic Defense",
}
KEY_RE = re.compile(r"^[A-Z0-9_]+$")
CJK_RE = re.compile(r"[\uac00-\ud7af\u3040-\u30ff\u4e00-\u9fff]")
LATIN_RE = re.compile(r"[A-Za-z]")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(obj, handle, ensure_ascii=False, indent=1)
        handle.write("\n")


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _read_7bit_string(data: bytes, pos: int) -> tuple[str, int]:
    length = 0
    shift = 0
    while True:
        byte = data[pos]
        pos += 1
        length |= (byte & 0x7F) << shift
        if not byte & 0x80:
            break
        shift += 7
        if shift > 21:
            raise ValueError("bad 7-bit string length")
    end = pos + length
    if end > len(data):
        raise ValueError("string runs past data end")
    return data[pos:end].decode("utf-8", "replace"), end


class Localizer:
    """English text lookup from the localization probe, with raw PatchTable fallback."""

    def __init__(self, data: bytes, probe_path: Path):
        self.data = data
        self.by_key: dict[str, list[str]] = {}
        for rec in read_json(probe_path).get("records", []):
            key = rec.get("key")
            if key:
                self.by_key[key] = [s for s in (rec.get("strings") or []) if isinstance(s, str)]
        self.cache: dict[str, str] = {}

    @staticmethod
    def _clean(value: str) -> str:
        return re.sub(r"[ \t]+", " ", value.replace("\xa0", " ")).strip()

    @classmethod
    def _acceptable(cls, value: str, key: str) -> bool:
        if not value or value == key:
            return False
        value = value.strip()
        if len(value) < 1:
            return False
        if KEY_RE.fullmatch(value):
            return False
        if not LATIN_RE.search(value) or CJK_RE.search(value):
            return False
        if value.startswith(("ITEM_NAME_", "ITEM_DESC_", "SKILL_NAME_", "PET_NAME_", "PET_DESC_", "UI_")):
            return False
        return True

    def _raw_english(self, key: str) -> str:
        needle = key.encode("utf-8")
        start = 0
        checked = 0
        while checked < 80:
            idx = self.data.find(needle, start)
            if idx < 0:
                break
            start = idx + 1
            checked += 1
            if idx < 40_000_000:
                # Standalone localization strings are preceded by a length byte.
                if idx > 0 and len(needle) < 128 and self.data[idx - 1] != len(needle):
                    continue
                pos = idx + len(needle)
                try:
                    values = []
                    for _ in range(8):
                        text, pos = _read_7bit_string(self.data, pos)
                        values.append(text)
                    for text in values:
                        if self._acceptable(text, key):
                            return self._clean(text)
                except Exception:
                    continue
        return ""

    def english(self, key: str) -> str:
        if not key:
            return ""
        if key in self.cache:
            return self.cache[key]
        result = ""
        for text in self.by_key.get(key, []):
            if self._acceptable(text, key):
                result = self._clean(text)
                break
        if not result:
            result = self._raw_english(key)
        self.cache[key] = result
        return result


def ability_catalog(enum_map: dict[int, str]):
    def info(ability_type: int, value: int) -> dict | None:
        ability_type = int(ability_type or 0)
        value = int(value or 0)
        if not ability_type:
            return None
        enum = enum_map.get(ability_type, f"TYPE_{ability_type}")
        label = ABILITY_LABEL_OVERRIDES.get(enum)
        if not label:
            label = enum.replace("_IN_RATE", "").replace("_RATE", "").replace("_IN", "").replace("_PROB", "")
            label = label.replace("_", " ").strip().title()
        percent = "RATE" in enum
        if enum == "COOL_TIME_IN":
            display = f"{label} -{value}" if value >= 0 else f"{label} +{abs(value)}"
        else:
            unit = "%" if percent else ""
            sign = "+" if value >= 0 else "-"
            display = f"{label} {sign}{abs(value)}{unit}"
        return {
            "ability_type": ability_type,
            "ability": enum,
            "label": label,
            "value": value,
            "percent": percent,
            "display_text": display,
        }

    def aggregate(bonuses: list[dict]) -> list[dict]:
        sums: OrderedDict[int, int] = OrderedDict()
        for bonus in bonuses:
            if not bonus:
                continue
            sums[bonus["ability_type"]] = sums.get(bonus["ability_type"], 0) + int(bonus["value"])
        out = []
        for atype, value in sums.items():
            if value == 0:
                continue
            item = info(atype, value)
            if item:
                out.append(item)
        return out

    return info, aggregate


def parse_tables(data: bytes) -> dict[str, list[dict]]:
    def start(name: str) -> tuple[int, int]:
        offset, expected = TABLE_ANCHORS[name]
        count = int.from_bytes(data[offset:offset + 4], "little")
        if count != expected:
            raise ValueError(f"{name}: expected {expected} rows, found {count}")
        return offset + 4, count

    out: dict[str, list[dict]] = {}

    pos, count = start("collection_basic")
    rows = []
    for _ in range(count):
        idx = int.from_bytes(data[pos:pos + 8], "little", signed=True); pos += 8
        ctype = int.from_bytes(data[pos:pos + 4], "little", signed=True); pos += 4
        conn = int.from_bytes(data[pos:pos + 8], "little", signed=True); pos += 8
        grow = int.from_bytes(data[pos:pos + 8], "little", signed=True); pos += 8
        a1 = int.from_bytes(data[pos:pos + 2], "little", signed=True); pos += 2
        v1 = int.from_bytes(data[pos:pos + 4], "little", signed=True); pos += 4
        a2 = int.from_bytes(data[pos:pos + 2], "little", signed=True); pos += 2
        v2 = int.from_bytes(data[pos:pos + 4], "little", signed=True); pos += 4
        period = data[pos]; pos += 1
        ds, pos = _read_7bit_string(data, pos)
        de, pos = _read_7bit_string(data, pos)
        itype = int.from_bytes(data[pos:pos + 4], "little", signed=True); pos += 4
        name, pos = _read_7bit_string(data, pos)
        story, pos = _read_7bit_string(data, pos)
        order = int.from_bytes(data[pos:pos + 4], "little", signed=True); pos += 4
        rows.append({
            "collection_index": idx, "collection_type": ctype, "connect_index": conn,
            "grow_index": grow, "ability_type_01": a1, "ability_value_01": v1,
            "ability_type_02": a2, "ability_value_02": v2, "period_type": period,
            "date_start": ds, "date_end": de, "item_tab_type": itype,
            "name_key": name, "story_key": story, "order": order,
        })
    out["collection_basic"] = rows

    pos, count = start("hero_collection")
    rows = []
    for _ in range(count):
        idx = int.from_bytes(data[pos:pos + 8], "little", signed=True); pos += 8
        hero = int.from_bytes(data[pos:pos + 8], "little", signed=True); pos += 8
        seq = int.from_bytes(data[pos:pos + 4], "little", signed=True); pos += 4
        atype = int.from_bytes(data[pos:pos + 2], "little", signed=True); pos += 2
        aval = int.from_bytes(data[pos:pos + 8], "little", signed=True); pos += 8
        source, pos = _read_7bit_string(data, pos)
        rows.append({
            "collection_index": idx, "hero_index": hero, "sequence": seq,
            "ability_type": atype, "ability_value": aval, "source_key": source,
        })
    out["hero_collection"] = rows

    pos, count = start("hero_grow")
    rows = []
    for _ in range(count):
        idx = int.from_bytes(data[pos:pos + 8], "little", signed=True); pos += 8
        sub = int.from_bytes(data[pos:pos + 4], "little", signed=True); pos += 4
        gtype = int.from_bytes(data[pos:pos + 4], "little", signed=True); pos += 4
        gvalue = int.from_bytes(data[pos:pos + 4], "little", signed=True); pos += 4
        a1 = int.from_bytes(data[pos:pos + 2], "little", signed=True); pos += 2
        v1 = int.from_bytes(data[pos:pos + 8], "little", signed=True); pos += 8
        a2 = int.from_bytes(data[pos:pos + 2], "little", signed=True); pos += 2
        v2 = int.from_bytes(data[pos:pos + 8], "little", signed=True); pos += 8
        rows.append({
            "grow_index": idx, "sub_key": sub, "grow_type": gtype, "grow_value": gvalue,
            "ability_type_01": a1, "ability_value_01": v1,
            "ability_type_02": a2, "ability_value_02": v2,
        })
    out["hero_grow"] = rows

    pos, count = start("item_collection")
    rows = []
    for _ in range(count):
        idx = int.from_bytes(data[pos:pos + 8], "little", signed=True); pos += 8
        key = int.from_bytes(data[pos:pos + 8], "little", signed=True); pos += 8
        i1 = int.from_bytes(data[pos:pos + 8], "little", signed=True); pos += 8
        i2 = int.from_bytes(data[pos:pos + 8], "little", signed=True); pos += 8
        rein = int.from_bytes(data[pos:pos + 4], "little", signed=True); pos += 4
        s1a = int.from_bytes(data[pos:pos + 8], "little", signed=True); pos += 8
        s1b = int.from_bytes(data[pos:pos + 8], "little", signed=True); pos += 8
        s1v = int.from_bytes(data[pos:pos + 4], "little", signed=True); pos += 4
        s2a = int.from_bytes(data[pos:pos + 8], "little", signed=True); pos += 8
        s2b = int.from_bytes(data[pos:pos + 8], "little", signed=True); pos += 8
        s2v = int.from_bytes(data[pos:pos + 4], "little", signed=True); pos += 4
        rows.append({
            "collection_index": idx, "row_key": key, "item_index_01": i1, "item_index_02": i2,
            "rein_value": rein, "sub_01_01": s1a, "sub_01_02": s1b, "sub_value_01": s1v,
            "sub_02_01": s2a, "sub_02_02": s2b, "sub_value_02": s2v,
        })
    out["item_collection"] = rows

    pos, count = start("pet_collection")
    rows = []
    for _ in range(count):
        idx = int.from_bytes(data[pos:pos + 8], "little", signed=True); pos += 8
        key = int.from_bytes(data[pos:pos + 8], "little", signed=True); pos += 8
        grade = int.from_bytes(data[pos:pos + 1], "little", signed=True); pos += 1
        value = int.from_bytes(data[pos:pos + 4], "little", signed=True); pos += 4
        a1 = int.from_bytes(data[pos:pos + 2], "little", signed=True); pos += 2
        v1 = int.from_bytes(data[pos:pos + 8], "little", signed=True); pos += 8
        a2 = int.from_bytes(data[pos:pos + 2], "little", signed=True); pos += 2
        v2 = int.from_bytes(data[pos:pos + 8], "little", signed=True); pos += 8
        rows.append({
            "collection_priority": idx, "collection_key": key, "grade": grade,
            "threshold": value, "ability_type_01": a1, "ability_value_01": v1,
            "ability_type_02": a2, "ability_value_02": v2,
        })
    out["pet_collection"] = rows

    pos, count = start("monster_collection")
    rows = []
    for _ in range(count):
        idx = int.from_bytes(data[pos:pos + 8], "little", signed=True); pos += 8
        key = int.from_bytes(data[pos:pos + 8], "little", signed=True); pos += 8
        group = int.from_bytes(data[pos:pos + 8], "little", signed=True); pos += 8
        item = int.from_bytes(data[pos:pos + 8], "little", signed=True); pos += 8
        monster = int.from_bytes(data[pos:pos + 8], "little", signed=True); pos += 8
        level = int.from_bytes(data[pos:pos + 4], "little", signed=True); pos += 4
        value = int.from_bytes(data[pos:pos + 8], "little", signed=True); pos += 8
        jumping = int.from_bytes(data[pos:pos + 4], "little", signed=True); pos += 4
        rows.append({
            "collection_index": idx, "row_key": key, "group_index": group,
            "piece_item_index": item, "monster_index": monster,
            "level": level, "item_value": value, "jumping_value": jumping,
        })
    out["monster_collection"] = rows

    pos, count = start("monster_grow")
    rows = []
    for _ in range(count):
        idx = int.from_bytes(data[pos:pos + 8], "little", signed=True); pos += 8
        key = int.from_bytes(data[pos:pos + 8], "little", signed=True); pos += 8
        lvl = int.from_bytes(data[pos:pos + 8], "little", signed=True); pos += 8
        a1 = int.from_bytes(data[pos:pos + 2], "little", signed=True); pos += 2
        v1 = int.from_bytes(data[pos:pos + 8], "little", signed=True); pos += 8
        a2 = int.from_bytes(data[pos:pos + 2], "little", signed=True); pos += 2
        v2 = int.from_bytes(data[pos:pos + 8], "little", signed=True); pos += 8
        rows.append({
            "grow_index": idx, "grow_key": key, "level_value": lvl,
            "ability_type_01": a1, "ability_value_01": v1,
            "ability_type_02": a2, "ability_value_02": v2,
        })
    out["monster_grow"] = rows

    pos, count = start("pet_basic")
    rows = []
    for _ in range(count):
        idx = int.from_bytes(data[pos:pos + 8], "little", signed=True); pos += 8
        view = int.from_bytes(data[pos:pos + 4], "little", signed=True); pos += 4
        event = int.from_bytes(data[pos:pos + 4], "little", signed=True); pos += 4
        exchange = data[pos]; pos += 1
        confirm = data[pos]; pos += 1
        grade = int.from_bytes(data[pos:pos + 1], "little", signed=True); pos += 1
        skills = [int.from_bytes(data[pos + j * 8:pos + j * 8 + 8], "little", signed=True) for j in range(4)]
        pos += 32
        pos += 36
        rows.append({
            "pet_index": idx, "view_type": view, "event_type": event,
            "exchange_type": exchange, "confirm_move": confirm, "grade": grade,
            "passive_skill_index_01": skills[0], "passive_skill_index_02": skills[1],
            "skill_index_01": skills[2], "skill_index_02": skills[3],
        })
    out["pet_basic"] = rows

    pos, count = start("pet_resource")
    rows = []
    for _ in range(count):
        idx = int.from_bytes(data[pos:pos + 8], "little", signed=True); pos += 8
        pawn, pos = _read_7bit_string(data, pos)
        mesh, pos = _read_7bit_string(data, pos)
        pos += 4
        icon, pos = _read_7bit_string(data, pos)
        prefab, pos = _read_7bit_string(data, pos)
        image, pos = _read_7bit_string(data, pos)
        name, pos = _read_7bit_string(data, pos)
        desc, pos = _read_7bit_string(data, pos)
        gacha, pos = _read_7bit_string(data, pos)
        appear, pos = _read_7bit_string(data, pos)
        rows.append({
            "pet_index": idx, "pawn": pawn, "mesh": mesh, "icon_key": icon,
            "prefab_key": prefab, "image_key": image, "name_key": name,
            "desc_key": desc, "gacha_key": gacha, "appear_key": appear,
        })
    out["pet_resource"] = rows
    return out


def _normalize_space(value: str) -> str:
    return re.sub(r"\s+", " ", (value or "").replace("\xa0", " ")).strip()


def _parse_grades_from_text(text: str) -> list[int]:
    if not text:
        return []
    words = re.findall(r"\b(normal|magic|rare|epic|legendary|hero)\b", text.lower())
    grades = sorted({GRADE_WORDS[w] for w in words if w in GRADE_WORDS})
    if not grades:
        return []
    return list(range(min(grades), max(grades) + 1))


def _dedupe_ticket_name(name: str) -> str:
    name = _normalize_space(name)
    name = re.sub(r"\b(?:1|11)\s*[- ]?\s*(?:time|x|call)\b", "", name, flags=re.I)
    name = re.sub(r"\b(?:1|11)\s*-\s*(?:time|x|call)\b", "", name, flags=re.I)
    name = re.sub(r"\b(1|11)\s+(?:time|call)\b", "", name, flags=re.I)
    name = re.sub(r"\s+", " ", name).strip()
    return name or _normalize_space(name)


def build_heroes(
    tables: dict[str, list[dict]],
    loc: Localizer,
    k78_out_path: Path,
    k78_web_path: Path,
    ability_info,
    aggregate,
) -> dict:
    k78_out = read_json(k78_out_path).get("heroes", [])
    k78_web = read_json(k78_web_path).get("heroes", [])
    web_by_code = {str(h.get("code")): h for h in k78_web if h.get("code")}
    web_by_id = {str(h.get("id")): h for h in k78_web if h.get("id")}
    out_by_ci = {int(h["character_index"]): h for h in k78_out if h.get("character_index")}
    source_labels: dict[str, str] = {}
    for hero in k78_out:
        for row in hero.get("collection") or []:
            if row.get("source_strkey") and row.get("source_en"):
                source_labels[row["source_strkey"]] = row["source_en"]
    source_labels["UI_HERO_COLLECTION_EVENT_LOGINBONUS"] = "Event - Attendance Event Reward"

    basic = [r for r in tables["collection_basic"] if r["collection_type"] == 1]
    hero_rows = tables["hero_collection"]
    grow_rows = tables["hero_grow"]
    by_group = defaultdict(list)
    for row in hero_rows:
        by_group[row["collection_index"]].append(row)
    grow_by_group = defaultdict(list)
    for row in grow_rows:
        grow_by_group[row["grow_index"]].append(row)

    groups = []
    hero_join_count = 0
    source_present = 0
    for base in basic:
        grow_index = base["grow_index"]
        grow_out = []
        for gtype in (0, 1, 2):
            rows = sorted(
                [r for r in grow_by_group.get(grow_index, []) if r["grow_type"] == gtype],
                key=lambda r: (r["grow_value"], r["sub_key"]),
            )
            if not rows:
                continue
            tier_rows = []
            for r in rows:
                bonuses = []
                for at, av in ((r["ability_type_01"], r["ability_value_01"]), (r["ability_type_02"], r["ability_value_02"])):
                    item = ability_info(at, av)
                    if item and av:
                        bonuses.append(item)
                tier_rows.append({
                    "sub_key": r["sub_key"], "value": r["grow_value"], "bonuses": bonuses,
                })
            grow_out.append({
                "grow_type": gtype, "label": GROW_TYPE_LABELS.get(gtype, str(gtype)), "rows": tier_rows,
            })

        effect_source = []
        for r in grow_by_group.get(grow_index, []):
            if r["grow_type"] not in (0, 1):
                continue
            for at, av in ((r["ability_type_01"], r["ability_value_01"]), (r["ability_type_02"], r["ability_value_02"])):
                item = ability_info(at, av)
                if item and av:
                    effect_source.append(item)
        effect = aggregate(effect_source)

        heroes = []
        for row in sorted(by_group.get(base["connect_index"], []), key=lambda r: (r["sequence"], r["hero_index"])):
            ci = int(row["hero_index"])
            out_hero = out_by_ci.get(ci)
            code = str(out_hero.get("code")) if out_hero else ""
            web_hero = web_by_code.get(code) or web_by_id.get(code)
            if out_hero:
                hero_join_count += 1
            source_key = row["source_key"]
            source_en = source_labels.get(source_key) or loc.english(source_key)
            if source_key and source_en:
                source_present += 1
            heroes.append({
                "hero_index": ci,
                "collection_index": base["connect_index"],
                "sequence": row["sequence"],
                "name": (web_hero or {}).get("name") or (out_hero or {}).get("name") or f"Hero {ci}",
                "code": code or (web_hero or {}).get("code") or "",
                "id": (web_hero or {}).get("id") or code or str(ci),
                "portrait": (web_hero or {}).get("portrait") or "",
                "icon": (web_hero or {}).get("icon") or "",
                "source_key": source_key,
                "source_en": source_en,
                "source_label": source_en or "Source not listed in game data",
            })

        name = loc.english(base["name_key"]) or base["name_key"]
        story = loc.english(base["story_key"]) if base["story_key"] else ""
        groups.append({
            "collection_index": base["collection_index"],
            "connect_index": base["connect_index"],
            "grow_index": grow_index,
            "name": name,
            "name_key": base["name_key"],
            "story_key": base["story_key"],
            "story": story,
            "order": base["order"],
            "heroes": heroes,
            "hero_count": len(heroes),
            "growth": {
                "types": grow_out,
                "effect": effect,
                "effect_note": "Collection effect sums Level and Skill Level growth rows (types 0 and 1), raw table values.",
            },
        })

    return {
        "groups": groups,
        "summary": {
            "groups": len(groups),
            "heroes": sum(g["hero_count"] for g in groups),
            "grow_rows": len(grow_rows),
            "hero_join_matches": hero_join_count,
            "hero_source_present": source_present,
            "hero_source_missing": len(hero_rows) - source_present,
        },
    }


def build_items(
    tables: dict[str, list[dict]],
    loc: Localizer,
    gem: dict,
    k78_crafting: dict,
    k82: dict,
    k89: dict,
    ability_info,
    as_of: str,
    loot_icon_dir: Path,
) -> dict:
    gem_items = {str(it.get("id")): it for it in gem.get("items", [])}
    k82_rows = k82.get("rows_by_item_id", {})
    k78_items = k78_crafting.get("items", {})
    k89_ids = {str(x) for x in k89.get("item_ids", [])}
    k89_items = k89.get("items", {}) if isinstance(k89.get("items"), dict) else {}
    name_catalog: dict[str, str] = {}
    for key, it in gem_items.items():
        if it.get("name_en"):
            name_catalog[key] = str(it["name_en"])
    for key, row in k82_rows.items():
        if row.get("name_found") and row.get("name"):
            name_catalog.setdefault(str(key), str(row["name"]))
    for key, it in k78_items.items():
        if isinstance(it, dict) and it.get("name"):
            name_catalog.setdefault(str(key), str(it["name"]))

    name_keys_by_id: dict[str, list[str]] = defaultdict(list)
    desc_keys_by_id: dict[str, list[str]] = defaultdict(list)
    for key in loc.by_key:
        m = re.search(r"_(\d{8,})$", key)
        if not m:
            continue
        if key.startswith("ITEM_NAME_"):
            name_keys_by_id[m.group(1)].append(key)
        elif key.startswith("ITEM_DESC_"):
            desc_keys_by_id[m.group(1)].append(key)

    def name_priority(key: str) -> tuple:
        if "SUB_ITEM_COLLECTION" in key:
            return (0, key)
        if "CODEX" in key:
            return (1, key)
        return (2, key)

    name_cache: dict[str, tuple[str, str]] = {}

    def resolve_item_name(item_id: int) -> tuple[str, str]:
        sid = str(item_id)
        if sid in name_cache:
            return name_cache[sid]
        if name_catalog.get(sid):
            result = (name_catalog[sid], "app_catalog")
        else:
            result = ("", "")
            for key in sorted(name_keys_by_id.get(sid, []), key=name_priority):
                text = loc.english(key)
                if text:
                    result = (text, key)
                    break
        if not result[0]:
            for key in sorted(desc_keys_by_id.get(sid, [])):
                text = loc.english(key)
                m = re.search(r"(?:The\s+)?(.+?Registration Item)\s+can\b", text)
                if m:
                    result = (m.group(1), "desc_fallback")
                    break
        if not result[0]:
            result = (f"Item {sid}", "fallback")
        name_cache[sid] = result
        return result

    craft_outputs: dict[str, list[int]] = defaultdict(list)
    for recipe in k78_crafting.get("recipes", []):
        craft_index = recipe.get("craft_index")
        for output in recipe.get("outputs", []):
            ids = []
            if isinstance(output, dict):
                for field in ("item_id_01", "item_id_02", "item_id", "item_index", "result_index"):
                    if output.get(field):
                        ids.append(str(output[field]))
                for field in ("item_ids",):
                    for value in output.get(field, []) or []:
                        ids.append(str(value))
            elif isinstance(output, (int, str)):
                ids.append(str(output))
            for sid in ids:
                if craft_index not in craft_outputs[sid]:
                    craft_outputs[sid].append(craft_index)

    def icon_for(item_id: int) -> str:
        rel = f"/loot_icons/items/{item_id}.png"
        return rel if (loot_icon_dir / f"{item_id}.png").exists() else ""

    basic_items = [r for r in tables["collection_basic"] if r["collection_type"] == 2]
    rows_by_index = defaultdict(list)
    for row in tables["item_collection"]:
        rows_by_index[row["collection_index"]].append(row)

    groups = []
    all_primary_ids: set[str] = set()
    all_alt_ids: set[str] = set()
    rows_total = 0
    unresolved_names: set[str] = set()
    substitute_ids: set[str] = set()
    active_groups = 0
    active_by_tab: Counter = Counter()
    all_by_tab: Counter = Counter()
    active_craftable_any = 0
    active_craftable_all = 0
    active_complete_sources = 0
    active_missing_sources = 0
    active_without_any_source = 0
    item_with_source: set[str] = set()
    item_without_source: set[str] = set()
    group_icon_rows = 0

    for base in basic_items:
        group_rows_raw = sorted(rows_by_index.get(base["connect_index"], []), key=lambda r: r["row_key"])
        group_name = loc.english(base["name_key"]) or base["name_key"]
        ds = (base["date_start"] or "")[:10]
        de = (base["date_end"] or "")[:10]
        active = (not ds or ds <= as_of) and (not de or as_of <= de)
        tab = ITEM_TABS.get(base["item_tab_type"], ("etc", "ETC"))
        bonuses = []
        for at, av in ((base["ability_type_01"], base["ability_value_01"]), (base["ability_type_02"], base["ability_value_02"])):
            item = ability_info(at, av)
            if item and av:
                bonuses.append(item)
        rows = []
        for raw in group_rows_raw:
            i1 = int(raw["item_index_01"])
            i2 = int(raw["item_index_02"])
            primary_name, primary_source = resolve_item_name(i1)
            if primary_source == "fallback":
                primary_name, primary_source = f"{group_name} Collection Registration Item", "group_fallback"
            alt_name, alt_source = resolve_item_name(i2) if i2 else ("", "")
            if i2 and alt_source == "fallback":
                alt_name = primary_name
            all_primary_ids.add(str(i1))
            if i2:
                all_alt_ids.add(str(i2))
            items_for_row = [str(i1)] + ([str(i2)] if i2 else [])
            recipes: list[int] = []
            for sid in items_for_row:
                for craft_index in craft_outputs.get(sid, []):
                    if craft_index not in recipes:
                        recipes.append(craft_index)
            craftable = any(sid in k89_ids for sid in items_for_row)
            source_item = gem_items.get(str(i1)) or gem_items.get(str(i2)) or {}
            drops = []
            for drop in (source_item.get("drops_from") or []):
                if not isinstance(drop, dict):
                    continue
                drops.append({
                    "monster_id": drop.get("id"),
                    "monster_name": drop.get("name") or "",
                    "level": drop.get("level"),
                    "grade": drop.get("grade") or "",
                    "rate": drop.get("rate"),
                })
            known = bool(drops or recipes or craftable)
            if i1 and str(i1) not in item_with_source and known:
                item_with_source.add(str(i1))
            substitutes = []
            for sub_a, sub_b, sub_val in (
                (raw["sub_01_01"], raw["sub_01_02"], raw["sub_value_01"]),
                (raw["sub_02_01"], raw["sub_02_02"], raw["sub_value_02"]),
            ):
                sub_id = int(sub_a or sub_b)
                if sub_id:
                    substitute_ids.add(str(sub_id))
                    sub_name = resolve_item_name(sub_id)[0]
                    entry = {"item_id": sub_id, "name": sub_name, "value": int(sub_val or 0)}
                    if entry not in substitutes:
                        substitutes.append(entry)
            primary_icon = icon_for(i1) or (icon_for(i2) if i2 else "")
            if primary_icon:
                group_icon_rows += 1
            rows.append({
                "row_key": raw["row_key"],
                "item_id": i1,
                "item_name": primary_name,
                "item_name_source": primary_source,
                "alt_item_id": i2,
                "alt_item_name": alt_name or primary_name,
                "refine_value": raw["rein_value"],
                "substitutes": substitutes,
                "icon": primary_icon,
                "craftable": craftable,
                "recipe_indices": recipes,
                "drops_count": len(drops),
                "drops": drops[:6],
                "known_source": known,
                "has_drops": bool(drops),
                "has_recipe": bool(recipes or craftable),
            })
            if primary_source == "fallback":
                unresolved_names.add(str(i1))
            rows_total += 1

        group_story = loc.english(base["story_key"]) if base["story_key"] else ""
        row_count = len(rows)
        craftable_count = sum(1 for r in rows if r["craftable"])
        known_source_rows = sum(1 for r in rows if r["known_source"])
        group = {
            "collection_index": base["collection_index"],
            "connect_index": base["connect_index"],
            "name": group_name,
            "name_key": base["name_key"],
            "story_key": base["story_key"],
            "story": group_story,
            "order": base["order"],
            "period_type": base["period_type"],
            "date_start": base["date_start"],
            "date_end": base["date_end"],
            "active": active,
            "tab": tab[0],
            "tab_label": tab[1],
            "bonuses": bonuses,
            "rows": rows,
            "row_count": row_count,
            "craftable_count": craftable_count,
            "all_craftable": bool(row_count and craftable_count == row_count),
            "known_source_rows": known_source_rows,
            "all_sources_known": bool(row_count and known_source_rows == row_count),
        }
        groups.append(group)
        all_by_tab[tab[0]] += 1
        if active:
            active_groups += 1
            active_by_tab[tab[0]] += 1
            if craftable_count:
                active_craftable_any += 1
            if row_count and craftable_count == row_count:
                active_craftable_all += 1
            if row_count and known_source_rows == row_count:
                active_complete_sources += 1
            else:
                active_missing_sources += 1

    for sid in all_primary_ids:
        if sid in item_with_source:
            continue
        item_without_source.add(sid)

    # Recompute item source coverage deterministically from the generated rows.
    source_union_ids: set[str] = set()
    for group in groups:
        for row in group["rows"]:
            if row["known_source"]:
                source_union_ids.add(str(row["item_id"]))
                for sub in row.get("substitutes", []):
                    pass
    # Include alternate IDs as aliases of the same source coverage set only when primary is known.
    primary_ids = set(all_primary_ids)
    covered_primary = primary_ids & source_union_ids
    missing_primary = primary_ids - source_union_ids

    return {
        "groups": groups,
        "summary": {
            "total_groups": len(groups),
            "active_groups": active_groups,
            "expired_groups": len(groups) - active_groups,
            "active_as_of": as_of,
            "active_by_tab": dict(active_by_tab),
            "all_by_tab": dict(all_by_tab),
            "total_rows": rows_total,
            "distinct_primary_item_ids": len(all_primary_ids),
            "distinct_alt_item_ids": len(all_alt_ids),
            "distinct_substitute_item_ids": len(substitute_ids),
            "unresolved_item_names": len(unresolved_names),
            "unresolved_item_ids": sorted(unresolved_names),
            "active_groups_with_craftable_item": active_craftable_any,
            "active_groups_all_items_craftable": active_craftable_all,
            "primary_items_with_known_source": len(covered_primary),
            "primary_items_without_known_source": len(missing_primary),
            "active_groups_all_sources_known": active_complete_sources,
            "active_groups_with_source_gap": active_missing_sources,
            "rows_with_icon": group_icon_rows,
        },
    }


def _load_probe_records(probe_dir: Path, filename: str):
    return read_json(probe_dir / filename)


def build_pets(
    tables: dict[str, list[dict]],
    loc: Localizer,
    probe_dir: Path,
    ability_info,
    aggregate,
    icon_dir: Path,
    catalog_path: Path,
) -> dict:
    skill_basic = {int(r["SKILL_INDEX"]): r for r in _load_probe_records(probe_dir, "probe_skill_basic.json").get("records", [])}
    skill_levels = _load_probe_records(probe_dir, "probe_skill_levels.json")
    ability_values = {int(r["SKILL_ABILITYVALUE_INDEX"]): r for r in _load_probe_records(probe_dir, "probe_skill_ability_values.json")}
    skill_abilities = {int(r["SKILL_ABILITY_INDEX"]): r for r in _load_probe_records(probe_dir, "probe_skill_abilities.json")}
    catalog_pairs = {}
    if catalog_path.exists():
        catalog_pairs = dict((str(a), str(b)) for a, b in read_json(catalog_path).get("pairs", []))

    resource_by_index = {int(r["pet_index"]): r for r in tables["pet_resource"]}
    tiers_by_grade: dict[int, list[dict]] = defaultdict(list)
    for raw in tables["pet_collection"]:
        bonuses = []
        for at, av in ((raw["ability_type_01"], raw["ability_value_01"]), (raw["ability_type_02"], raw["ability_value_02"])):
            item = ability_info(at, av)
            if item and av:
                bonuses.append(item)
        tiers_by_grade[int(raw["grade"])].append({
            "collection_key": raw["collection_key"],
            "threshold": int(raw["threshold"]),
            "bonuses": bonuses,
        })
    for grade in tiers_by_grade:
        tiers_by_grade[grade].sort(key=lambda t: t["threshold"])

    # Egg and summon-ticket item descriptions name the exact pet source where the game provides one.
    source_items: dict[str, dict] = {}
    for key in loc.by_key:
        m = re.match(r"^ITEM_(NAME|DESC)_(CONSUME_PET_SUMMON_TICKET|RESOURCE_PET_INCUBATION_EGG)_(\d+)$", key)
        if not m:
            continue
        kind, category, item_id = m.groups()
        entry = source_items.setdefault(item_id, {"item_id": int(item_id), "kind": "egg" if "EGG" in category else "ticket"})
        if kind == "NAME":
            entry["name"] = loc.english(key)
        else:
            entry["desc"] = loc.english(key)
    all_sources = []
    for item_id, entry in sorted(source_items.items()):
        desc = _normalize_space(entry.get("desc") or "")
        name = entry.get("name")
        if not name:
            m = re.match(r"^\d*\s*(.+?)\s+(?:can be acquired|at a random)", desc)
            if m:
                name = m.group(1) + (" Egg" if entry["kind"] == "egg" else " Summon Ticket")
            elif entry["kind"] == "egg":
                name = "Pet Egg " + item_id
            else:
                name = "Pet Summon Ticket " + item_id
        grades = _parse_grades_from_text(desc)
        event_specific = bool(re.search(r"x-mas|football|festival|blade of the phantom master|collaboration|commemorative", name + " " + desc, re.I))
        generic_pool = bool(grades) and not event_specific and not desc.lower().startswith("a normal pet, koko can be acquired")
        all_sources.append({
            "item_id": int(item_id), "kind": entry["kind"], "name": name, "desc": desc,
            "grades": grades, "specific_only": desc.lower().startswith("a normal pet, koko can be acquired"),
            "event_specific": event_specific, "generic_pool": generic_pool,
        })

    def pool_summary(source: dict, group_ids: list[int] | None = None) -> dict:
        return {
            "item_id": source["item_id"],
            "name": source.get("pool_name") or source["name"],
            "desc": source["desc"],
            "grades": source["grades"],
            "item_ids": group_ids or [source["item_id"]],
        }

    ticket_groups: dict[str, dict] = OrderedDict()
    for source in all_sources:
        if source["kind"] != "ticket" or not source["generic_pool"]:
            continue
        name = _dedupe_ticket_name(source["name"])
        key = name.lower()
        group = ticket_groups.get(key)
        if group is None:
            group = {"pool_name": name, "item_id": source["item_id"], "item_ids": [],
                     "desc": source["desc"], "grades": source["grades"]}
            ticket_groups[key] = group
        group["item_ids"].append(source["item_id"])

    pets = []
    collectible_by_grade: Counter = Counter()
    event_pets = 0
    specific_hits: Counter = Counter()
    event_tickets_for_display = [
        pool_summary(s) for s in all_sources
        if s["kind"] == "ticket" and s["event_specific"]
    ]
    # Dedupe event tickets on display.
    seen_event = set()
    event_tickets_for_display = [
        s for s in event_tickets_for_display
        if not (s["name"].lower() in seen_event or seen_event.add(s["name"].lower()))
    ]

    for raw in tables["pet_basic"]:
        pet_index = int(raw["pet_index"])
        grade = int(raw["grade"])
        resource = resource_by_index.get(pet_index, {})
        name = loc.english(resource.get("name_key", "")) or f"Pet {pet_index}"
        desc = loc.english(resource.get("desc_key", ""))
        collectible = int(raw["event_type"]) == 0
        if collectible:
            collectible_by_grade[grade] += 1
        else:
            event_pets += 1
        skill_indices = [int(raw[k]) for k in ("passive_skill_index_01", "passive_skill_index_02", "skill_index_01", "skill_index_02") if raw[k]]
        skills = []
        for sid in skill_indices:
            sb = skill_basic.get(sid, {})
            skill_name = loc.english(sb.get("SKILL_NAME_STRKEY", "")) or f"Pet Passive {sid}"
            level_rows = [r for r in skill_levels if int(r.get("SKILL_INDEX") or 0) == sid]
            level_rows.sort(key=lambda r: int(r.get("SKILL_LEVEL_INDEX") or 0))
            effects = []
            if level_rows:
                level = level_rows[0]
                for idx in range(1, 6):
                    vid = int(level.get(f"SKILL_ABILITYVALUE_INDEX_0{idx}") or 0)
                    if not vid:
                        continue
                    value_row = ability_values.get(vid)
                    if not value_row:
                        continue
                    ab = skill_abilities.get(int(value_row.get("SKILL_ABILITY_INDEX") or 0), {})
                    atype = int(ab.get("ABILITY_TYPE") or 0)
                    aval = int(value_row.get("ABILITY_TYPE_VALUE_01") or 0)
                    if not atype or not aval:
                        continue
                    item = ability_info(atype, aval)
                    if item and item not in effects:
                        effects.append(item)
            skills.append({"skill_index": sid, "name": skill_name, "effects": effects})

        icon_asset = resource.get("icon_key", "")
        sprite = catalog_pairs.get(icon_asset, "")
        icon_path = f"/static/images/pets/{pet_index}.png"
        icon_exists = (icon_dir / f"{pet_index}.png").exists()

        specific = []
        for source in all_sources:
            if len(name) < 3 or not source["desc"]:
                continue
            if source["kind"] == "ticket" and source["event_specific"] and collectible:
                continue
            if re.search(r"(?<![A-Za-z])" + re.escape(name) + r"(?![A-Za-z])", source["desc"], re.I):
                specific.append(pool_summary(source))
                specific_hits[pet_index] += 1

        if collectible:
            eggs = [pool_summary(s) for s in all_sources if s["kind"] == "egg" and s["generic_pool"] and grade in s["grades"]]
            tickets = [pool_summary(g, g["item_ids"]) for g in ticket_groups.values() if grade in g["grades"]]
            acquisition = {
                "specific": specific,
                "eggs": eggs,
                "tickets": tickets,
                "event_tickets": [],
                "note": "The Pet Collection tables do not list a per-pet source. These egg and ticket pools can award pets of this grade; tickets or eggs that name a pet appear under specific sources." if not specific else "Named source shown above. Other eggs and tickets can also award pets of this grade.",
            }
        else:
            acquisition = {
                "specific": specific,
                "eggs": [],
                "tickets": [],
                "event_tickets": event_tickets_for_display,
                "note": "Event pet. Not counted in the 43 standard Pet Collection pets. The egg and standard ticket pools do not list this pet; event summon tickets appear here.",
            }

        pets.append({
            "pet_index": pet_index,
            "name": name,
            "desc": desc,
            "grade": grade,
            "grade_label": GRADE_LABELS.get(grade, str(grade)),
            "collectible": collectible,
            "event": not collectible,
            "event_type": raw["event_type"],
            "exchange_type": raw["exchange_type"],
            "icon": icon_path,
            "icon_key": icon_asset,
            "icon_sprite": sprite,
            "icon_file_exists": icon_exists,
            "image_key": resource.get("image_key", ""),
            "skills": skills,
            "acquisition": acquisition,
            "collection_tiers": tiers_by_grade.get(grade, []),
        })

    grade_order = [5, 4, 3, 2, 1]
    pets.sort(key=lambda p: (0 if p["collectible"] else 1, -p["grade"], p["name"].lower(), p["pet_index"]))

    # Collection effect summed across every tier for documentation/tests.
    all_tier_bonuses = []
    for grade, tiers in tiers_by_grade.items():
        for tier in tiers:
            all_tier_bonuses.extend(tier["bonuses"])

    return {
        "pets": pets,
        "tiers": [
            {"grade": grade, "grade_label": GRADE_LABELS.get(grade, str(grade)), "tiers": tiers_by_grade.get(grade, [])}
            for grade in (1, 2, 3, 4, 5) if tiers_by_grade.get(grade)
        ],
        "sources": {
            "eggs": [pool_summary(s) for s in all_sources if s["kind"] == "egg"],
            "tickets": [pool_summary(g, g["item_ids"]) for g in ticket_groups.values()],
            "event_tickets": event_tickets_for_display,
            "specific_named": [pool_summary(s) for s in all_sources if s["specific_only"]],
        },
        "summary": {
            "pets_total": len(pets),
            "pets_collectible": sum(1 for p in pets if p["collectible"]),
            "pets_event": event_pets,
            "collectible_by_grade": {GRADE_LABELS[g]: collectible_by_grade.get(g, 0) for g in (1, 2, 3, 4, 5)},
            "collection_tiers": len(tables["pet_collection"]),
            "pet_skill_count": len({s["skill_index"] for p in pets for s in p["skills"]}),
            "pets_with_icon_file": sum(1 for p in pets if p["icon_file_exists"]),
            "pets_with_specific_source": sum(1 for p in pets if p["acquisition"]["specific"]),
            "egg_source_types": len([s for s in all_sources if s["kind"] == "egg"]),
            "summon_ticket_types": len([s for s in all_sources if s["kind"] == "ticket"]),
        },
    }


def build_monsters(
    tables: dict[str, list[dict]],
    loc: Localizer,
    gem: dict,
    ability_info,
    boss_icon_dir: Path,
    loot_icon_dir: Path,
    name_resolver=None,
) -> dict:
    gem_maps = gem.get("maps", [])
    maps_by_key: dict[str, list[dict]] = defaultdict(list)
    for m in gem_maps:
        if m.get("map_string_key"):
            maps_by_key[str(m["map_string_key"])].append(m)
    monsters_by_id = {int(m["id"]): m for m in gem.get("monsters", []) if m.get("id") is not None}
    gem_items = {str(it.get("id")): it for it in gem.get("items", [])}
    codex_by_item: dict[str, dict] = {}
    for entry in gem.get("monster_codex", []):
        iid = entry.get("item_id") or entry.get("id")
        if iid is not None:
            codex_by_item[str(iid)] = entry

    basic = [r for r in tables["collection_basic"] if r["collection_type"] == 4]
    name_key_counts = Counter(r["name_key"] for r in basic)
    rows_by_group = defaultdict(list)
    for row in tables["monster_collection"]:
        rows_by_group[row["collection_index"]].append(row)
    grow_by_index = defaultdict(list)
    for row in tables["monster_grow"]:
        grow_by_index[row["grow_index"]].append(row)

    groups = []
    monster_seen: set[int] = set()
    all_piece_ids: set[str] = set()
    boss_icons = 0
    name_key_duplicate_groups: list[dict] = []
    dup_counter: Counter = Counter()
    joined_maps = 0
    joined_monsters = 0

    for base in basic:
        name_key = base["name_key"]
        dup_total = name_key_counts[name_key]
        dup_counter[name_key] += 1
        dup_index = dup_counter[name_key]
        candidates = maps_by_key.get(name_key, [])
        main_maps = [m for m in candidates if not str(m.get("world_key", "")).startswith("WORLD_ICON_")]
        map_row = (main_maps or candidates or [None])[0]
        map_name = (map_row or {}).get("name_en") or loc.english(name_key) or name_key
        if map_row:
            joined_maps += 1
        display_name = f"{map_name} ({dup_index}/{dup_total})" if dup_total > 1 else map_name

        group_rows = rows_by_group.get(base["connect_index"], [])
        by_monster = defaultdict(list)
        for row in group_rows:
            by_monster[int(row["monster_index"])].append(row)
        monsters = []
        max_row_key = 0
        for monster_id, raw_levels in by_monster.items():
            raw_levels.sort(key=lambda r: int(r["level"]))
            level_rows = sorted(raw_levels, key=lambda r: r["row_key"])
            max_row_key = max(max_row_key, max(int(r["row_key"]) for r in raw_levels))
            gem_monster = monsters_by_id.get(monster_id)
            monster_seen.add(monster_id)
            if gem_monster:
                joined_monsters += 1
            monster_name = (gem_monster or {}).get("name_en") or f"Monster {monster_id}"
            piece_id = int(raw_levels[0]["piece_item_index"])
            all_piece_ids.add(str(piece_id))
            piece_name = (gem_items.get(str(piece_id)) or {}).get("name_en") or ""
            if not piece_name:
                codex = codex_by_item.get(str(piece_id), {})
                piece_name = codex.get("item_name_en") or ""
            if not piece_name and name_resolver is not None:
                piece_name = name_resolver(piece_id)
            if not piece_name:
                piece_name = f"{monster_name} Piece"
            icon = f"/boss_icons/{monster_id}.png"
            icon_exists = (boss_icon_dir / f"{monster_id}.png").exists()
            if icon_exists:
                boss_icons += 1
            piece_icon = f"/loot_icons/items/{piece_id}.png"
            levels = []
            for raw in raw_levels:
                levels.append({
                    "level": int(raw["level"]),
                    "piece_item_id": piece_id,
                    "piece_name": piece_name,
                    "item_value": int(raw["item_value"]),
                    "jumping_value": int(raw["jumping_value"]),
                })
            monsters.append({
                "monster_index": monster_id,
                "monster_name": monster_name,
                "monster_level": (gem_monster or {}).get("level"),
                "monster_grade": (gem_monster or {}).get("grade") or "",
                "in_app_monster_data": bool(gem_monster),
                "icon": icon if icon_exists else "",
                "icon_exists": icon_exists,
                "piece_item_id": piece_id,
                "piece_name": piece_name,
                "piece_icon": piece_icon if (loot_icon_dir / f"{piece_id}.png").exists() else "",
                "levels": levels,
                "max_level": max(l["level"] for l in levels),
            })
        monsters.sort(key=lambda m: (m["monster_index"], m["monster_name"]))

        tiers = []
        for raw in sorted(grow_by_index.get(base["grow_index"], []), key=lambda r: r["level_value"]):
            bonuses = []
            for at, av in ((raw["ability_type_01"], raw["ability_value_01"]), (raw["ability_type_02"], raw["ability_value_02"])):
                item = ability_info(at, av)
                if item and av:
                    bonuses.append(item)
            tiers.append({"level_value": int(raw["level_value"]), "bonuses": bonuses})

        group = {
            "collection_index": base["collection_index"],
            "connect_index": base["connect_index"],
            "grow_index": base["grow_index"],
            "name_key": name_key,
            "name": map_name,
            "display_name": display_name,
            "duplicate_name": dup_total > 1,
            "duplicate_index": dup_index,
            "duplicate_total": dup_total,
            "map": {
                "id": (map_row or {}).get("id") or "",
                "world_key": (map_row or {}).get("world_key") or "",
                "name": map_name,
                "area": (map_row or {}).get("area_en") or "",
            } if map_row else None,
            "monsters": monsters,
            "monster_count": len(monsters),
            "total_levels": sum(len(m["levels"]) for m in monsters),
            "bonus_tiers": tiers,
        }
        groups.append(group)

    for key, count in name_key_counts.items():
        if count > 1:
            name_key_duplicate_groups.append({
                "name_key": key,
                "map_name": next(g["name"] for g in groups if g["name_key"] == key),
                "group_count": count,
                "collection_indices": [g["collection_index"] for g in groups if g["name_key"] == key],
            })

    # Validate level continuity and row counts.
    for group in groups:
        for monster in group["monsters"]:
            levels = [l["level"] for l in monster["levels"]]
            if levels != [1, 2, 3, 4, 5]:
                raise ValueError(f"monster {monster['monster_index']} levels are {levels}")

    piece_with_explicit_name = 0
    for g in groups:
        for m in g["monsters"]:
            if m["piece_name"] != f"{m['monster_name']} Piece":
                piece_with_explicit_name += 1

    return {
        "groups": groups,
        "summary": {
            "groups": len(groups),
            "monsters": sum(g["monster_count"] for g in groups),
            "distinct_monsters": len(monster_seen),
            "levels": sum(g["total_levels"] for g in groups),
            "bonus_tiers": sum(len(g["bonus_tiers"]) for g in groups),
            "monster_join_matches": joined_monsters,
            "map_join_matches": joined_maps,
            "distinct_piece_items": len(all_piece_ids),
            "duplicate_name_key_count": len(name_key_duplicate_groups),
            "duplicate_name_groups": name_key_duplicate_groups,
            "boss_icon_coverage": boss_icons,
            "piece_explicit_name_count": piece_with_explicit_name,
            "total_regions_with_bonus_tiers": sum(1 for g in groups if g["bonus_tiers"]),
        },
    }


def build_collection_data(
    input_path: Path = DEFAULT_INPUT,
    probe_path: Path = DEFAULT_PROBE,
    gem_path: Path = DEFAULT_GEM,
    as_of: str | None = None,
    out_path: Path | None = None,
    icon_dir: Path = DEFAULT_ICON_DIR,
    loot_icon_dir: Path = DEFAULT_LOOT_ICON_DIR,
    boss_icon_dir: Path = DEFAULT_BOSS_ICON_DIR,
    k78_out_path: Path = DEFAULT_K78_HEROES_OUT,
    k78_web_path: Path = DEFAULT_K78_HEROES_WEB,
    k78_crafting_path: Path = DEFAULT_K78_CRAFTING,
    k82_path: Path = DEFAULT_K82,
    k89_path: Path = DEFAULT_K89,
    probe_dir: Path = DEFAULT_PROBE_DIR,
    catalog_path: Path = DEFAULT_CATALOG,
    ability_map_path: Path = DEFAULT_ABILITY_MAP,
) -> dict:
    data = input_path.read_bytes()
    as_of = as_of or date.today().isoformat()
    loc = Localizer(data, probe_path)
    enum_payload = read_json(ability_map_path)
    enum_map = {int(k): v for k, v in (enum_payload.get("enum") or {}).items()}
    ability_info, aggregate = ability_catalog(enum_map)

    tables = parse_tables(data)
    gem = read_json(gem_path)
    k78_crafting = read_json(k78_crafting_path)
    k82 = read_json(k82_path)
    k89 = read_json(k89_path)

    heroes = build_heroes(tables, loc, k78_out_path, k78_web_path, ability_info, aggregate)
    items = build_items(tables, loc, gem, k78_crafting, k82, k89, ability_info, as_of, loot_icon_dir)

    # Name resolver for monster pieces falls back to localized ITEM_NAME_* keys.
    name_keys_by_id: dict[str, list[str]] = defaultdict(list)
    for key in loc.by_key:
        if key.startswith("ITEM_NAME_"):
            m = re.search(r"_(\d{8,})$", key)
            if m:
                name_keys_by_id[m.group(1)].append(key)

    def piece_name_resolver(item_id: int) -> str:
        sid = str(item_id)
        keys = sorted(name_keys_by_id.get(sid, []), key=lambda k: (0 if "CODEX" in k else 1, k))
        for key in keys:
            text = loc.english(key)
            if text:
                return text
        return ""

    pets = build_pets(tables, loc, probe_dir, ability_info, aggregate, icon_dir, catalog_path)
    monsters = build_monsters(tables, loc, gem, ability_info, boss_icon_dir, loot_icon_dir, piece_name_resolver)

    # Verify hero groups and item rows match expected anchors.
    if len(heroes["groups"]) != 25 or heroes["summary"]["heroes"] != 71:
        raise ValueError("unexpected hero collection counts")
    if items["summary"]["total_rows"] != 1635:
        raise ValueError("unexpected item collection row count")
    if pets["summary"]["pets_collectible"] != 43 or pets["summary"]["pets_event"] != 1:
        raise ValueError("unexpected pet collection counts")
    if monsters["summary"]["monsters"] != 299 or monsters["summary"]["levels"] != 1495:
        raise ValueError("unexpected monster collection counts")

    # Labels actually used by the dataset, so the frontend can format bonuses.
    used_types: set[int] = set()
    def collect_bonus_types(obj):
        if isinstance(obj, dict):
            if "ability_type" in obj and "value" in obj:
                used_types.add(int(obj["ability_type"]))
            for value in obj.values():
                collect_bonus_types(value)
        elif isinstance(obj, list):
            for value in obj:
                collect_bonus_types(value)
    for section in (heroes, pets, monsters):
        collect_bonus_types(section)
    # Items have bonus dicts inside groups; collect from them too.
    for group in items["groups"]:
        collect_bonus_types(group["bonuses"])
        for row in group["rows"]:
            pass
    labels = {}
    for atype in sorted(used_types):
        item = ability_info(atype, 0)
        if item:
            labels[str(atype)] = {
                "ability": item["ability"], "label": item["label"], "percent": item["percent"],
            }

    payload = {
        "schema": SCHEMA,
        "source": {
            "patch_table": input_path.name,
            "patch_table_sha256": sha256_file(input_path),
            "patch_table_bytes": len(data),
            "ability_map": ability_map_path.relative_to(ROOT).as_posix() if ability_map_path.is_relative_to(ROOT) else str(ability_map_path),
            "as_of": as_of,
        },
        "labels": {
            "grades": {str(k): v for k, v in GRADE_LABELS.items()},
            "grade_order": [5, 4, 3, 2, 1],
            "item_tabs": [{"key": k, "label": v} for k, v in ITEM_TABS.values()],
            "grow_types": {str(k): v for k, v in GROW_TYPE_LABELS.items()},
            "abilities": labels,
        },
        "heroes": heroes,
        "items": items,
        "pets": pets,
        "monsters": monsters,
    }
    payload["summary"] = {
        "hero_groups": heroes["summary"]["groups"],
        "heroes": heroes["summary"]["heroes"],
        "item_groups_total": items["summary"]["total_groups"],
        "item_groups_active": items["summary"]["active_groups"],
        "item_groups_expired": items["summary"]["expired_groups"],
        "item_rows": items["summary"]["total_rows"],
        "pets_collectible": pets["summary"]["pets_collectible"],
        "pets_event": pets["summary"]["pets_event"],
        "pet_tiers": pets["summary"]["collection_tiers"],
        "monster_groups": monsters["summary"]["groups"],
        "monsters": monsters["summary"]["monsters"],
        "monster_levels": monsters["summary"]["levels"],
        "monster_bonus_tiers": monsters["summary"]["bonus_tiers"],
    }
    if out_path is not None:
        write_json(out_path, payload)
    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build collection_data.json from PatchTable.")
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--as-of", default=None, help="YYYY-MM-DD date used to mark item collections active/expired")
    parser.add_argument("--icons", type=Path, default=DEFAULT_ICON_DIR)
    parser.add_argument("--gem", type=Path, default=DEFAULT_GEM)
    parser.add_argument("--k78-heroes-out", type=Path, default=DEFAULT_K78_HEROES_OUT)
    parser.add_argument("--k78-heroes-web", type=Path, default=DEFAULT_K78_HEROES_WEB)
    parser.add_argument("--k78-crafting", type=Path, default=DEFAULT_K78_CRAFTING)
    parser.add_argument("--k82", type=Path, default=DEFAULT_K82)
    parser.add_argument("--k89", type=Path, default=DEFAULT_K89)
    args = parser.parse_args(argv)
    payload = build_collection_data(
        input_path=args.input, as_of=args.as_of, out_path=args.out, icon_dir=args.icons,
        gem_path=args.gem, k78_out_path=args.k78_heroes_out, k78_web_path=args.k78_heroes_web,
        k78_crafting_path=args.k78_crafting, k82_path=args.k82, k89_path=args.k89,
    )
    print(json.dumps(payload["summary"], indent=2, ensure_ascii=False))
    print("heroes:", json.dumps(payload["heroes"]["summary"], ensure_ascii=False))
    print("items:", json.dumps({k: v for k, v in payload["items"]["summary"].items() if k != "unresolved_item_ids"}, ensure_ascii=False))
    print("pets:", json.dumps(payload["pets"]["summary"], ensure_ascii=False))
    print("monsters:", json.dumps({k: v for k, v in payload["monsters"]["summary"].items() if k != "duplicate_name_groups"}, ensure_ascii=False))
    print(f"wrote {args.out} ({args.out.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
