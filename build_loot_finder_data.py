#!/usr/bin/env python3
"""build_loot_finder_data.py — build a clean, reusable Loot Finder JSON.

Pipeline
--------
1. **Decode** every `value_hex` payload in `patchtable_parsed.json` (Int32/Int64/
   float + enum/rarity codes). The PatchTable carries *global config constants*
   (e.g. `ITEM_REIN_MAX=15`, `ITEM_UPGRADE_TYPE2_01="ARTIFACT"`,
   `NONBATTLE_TIME=5000`, `PLAY_CHARACTER_SIGHT_RANGE=28`). Per-item stat rows
   are not present in the inspected export; their absence does not establish
   whether another local runtime source contains them.
2. **Join** decoded config + English localised names + monster pools + map
   drop locations into one normalised UTF-8 JSON (`gem_loot_finder.json`).
   English name = localised-string index 1 (KO=0, EN=1, ID/JP=2, …).
3. **Filter** cross-monster *Monster Piece* (codex) drops out of monster loot
   lists, keep a name-matched monster's own piece, and expose all pieces in a
   separate, clearly-labelled `monster_codex` section.

Usage
-----
    python build_loot_finder_data.py            # writes gem_loot_finder.json
    python build_loot_finder_data.py --show 20  # also print first 20 items
    python build_loot_finder_data.py --limit 100
    python build_loot_finder_data.py --no-codex
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import math
import re
import struct
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
PARSED = HERE / "patchtable_parsed.json"
ENTITIES = HERE / "gem_entities.json"
LOOT_XLSX = HERE / "GEM_Loot_Info.xlsx"
# AUTHORITATIVE per-monster drop table (CP949): every (Monster_ID, Item_ID)
# row carries the exact stored drop rate %, making it the single source of
# truth for drops. It replaces the XLSX "Top_Sources" name-string, which was
# name-based, top-N, and bled across the ~192 same-named monsters.
HISTORICAL_DROPS_CSV = HERE / "GEM_monster_drops(Monster drops).csv"
# Full drops CSV built by tools/build_full_monster_drops.py: historical rows
# plus exact native-ID aliases for codex-keyed blocks. The historical CSV stays
# unchanged for research baselines and exact screenshot validation.
DROPS_CSV = HERE / "GEM_monster_drops_full.csv"
# Real region art extracted from the client bundles by extract_map_images.py
# into static/images/maps/ + a name->file manifest (see resolve_map_image_url).
MAP_MANIFEST = HERE / "static" / "images" / "maps" / "_map_manifest.json"
# The web server (server.py) serves the dataset from data/, so write it there.
OUT = HERE / "data" / "gem_loot_finder.json"
# Phase 11: eNetAbilityType code -> (name, base-stat family) decode map
# (data/ability_type_map.json: 324 codes, 119 base-stat families).
ABILITY_MAP = HERE / "data" / "ability_type_map.json"
# Optional: the sibling "gem_companion" blueprint DB carries a small
# monster→map join we preserve. Absent => those links are simply skipped.
BLUEPRINT_DB = Path(r"C:\Users\Ian\OneDrive\Desktop\gem_companion\data\gem_data.db")
# In-game Monster Collection screenshots, resolved by region-level candidates
# and the authoritative non-zero drop table where it distinguishes duplicate IDs.
EXACT_MONSTER_MAPS = HERE / "data" / "monster_map_exact.json"
# K83 monster profiles web export. cMonsterBasicTable grade is authoritative;
# the legacy gem_entities.json grade is stale (most rows read "Normal").
K83_WEB_PROFILES = (
    HERE / "data" / "research" / "k83_monster_profiles_pipeline" / "web"
    / "k83_monster_profiles_web.json"
)
GRADE_ALIASES = {"fieldboss": "Field Boss"}
# World-Key prefixes for PVP / weekly-dungeon / decorative maps — no loot-finder data.
EXCLUDE_MAP_PREFIXES = ("WEEKLYDUNGEON", "ICON_", "ARENABATTLE", "COLONYWAR")
# English name overrides for maps whose name_en is blank or Korean in the entities JSON.
MAP_NAME_OVERRIDES = {
    "WORLD_KATOVICBATTLE2_01": "Oschu Faction War",
}


# --------------------------------------------------------------------------
# Ability-type decoder  (Phase 11 §4.2 / Phase 10 O5)
# --------------------------------------------------------------------------
# eNetAbilityType (dump.cs :171469, 324 values) maps each ability `type` code to a
# base-stat FAMILY (the 119 families in data/ability_type_map.json `base_stats`).
# decode_ability() turns a code and optional value into {type, value, family,
# label, category}. Numeric values are not present in the current export. This is
# an artifact-availability finding, not proof that static definition values are
# server-delivered.

# Human label for each of the 119 base-stat families (full list from base_stats).
FAMILY_DISPLAY = {
    "NONE": "None", "MHP": "Max HP", "MSP": "Max SP",
    "HP_REGEN": "HP Regen", "SP_REGEN": "SP Regen", "MSPD": "Move Speed",
    "ASPD": "Attack Speed", "CSPD": "Cast Speed", "ATK": "Attack", "DEF": "Defense",
    "HIT": "Accuracy", "EVA": "Evasion", "CRI": "Critical",
    "CRI_ATK": "CRIT Damage", "CRI_ATK_RES": "CRIT Damage Resist",
    "CRI_RES": "CRIT Resist", "IDEF": "Ignore DEF", "IDEF_DEF": "Ignore DEF (vs DEF)",
    "FIRE_ATK": "Fire Attack", "ICE_ATK": "Ice Attack", "LIGHT_ATK": "Light Attack",
    "PSY_ATK": "Psy Attack", "FIRE_DEF": "Fire Defense", "ICE_DEF": "Ice Defense",
    "LIGHT_DEF": "Light Defense", "PSY_DEF": "Psy Defense",
    "BOSS_ATK": "Boss Attack", "BOSS_DEF": "Boss Defense", "PVP_ATK": "PvP Attack",
    "PVP_DEF": "PvP Defense", "PVP_SKILL_ATK": "PvP Skill Attack", "PVP_SKILL_DEF": "PvP Skill Defense",
    "CC_HIT_PROB": "CC Hit Probability", "CC_RES_PROB": "CC Resist Probability",
    "CC_TIME": "CC Time", "BLK": "Block", "BLK_DEF": "Block DEF",
    "BLK_DEF_RATE": "Block DEF Rate", "IBLK_RATE": "Ignore Block Rate",
    "COOL_TIME": "Cool Time", "HP_HEAL": "HP Heal", "SP_HEAL": "SP Heal",
    "HP_HEAL_POTION_RATE": "HP Potion Rate", "SP_HEAL_POTION_RATE": "SP Potion Rate",
    "HP_HEAL_RATE": "HP Heal Rate", "HP_HEAL_ALL_RATE": "All Heal Rate",
    "HP_HEAL_ON_ATK": "HP on Attack", "HP_PER_DMG": "HP per Damage",
    "EXP_RATE": "EXP Rate", "VIS_RATE": "Visibility Rate",
    "MIX_POTION_QUANTITY": "Mixed Potion Qty", "HP_POTION_QUANTITY": "HP Potion Qty",
    "SP_POTION_QUANTITY": "SP Potion Qty",
    "REFLECT_DMG_PROB": "Reflect Probability", "REFLECT_DMG_RATE": "Reflect Rate",
    "THORNS_DMG_PROB": "Thorns Probability", "THORNS_DMG_RATE": "Thorns Rate",
    "MELEE_ATK": "Melee ATK", "RANGE_ATK": "Ranged ATK", "MAGIC_ATK": "Magic ATK",
    "MELEE_DEF": "Melee DEF", "RANGE_DEF": "Ranged DEF", "MAGIC_DEF": "Magic DEF",
    "SKILL_ATK": "Skill ATK", "SKILL_DEF": "Skill DEF", "PVO_DMG": "PvO Damage",
    "DMG": "Damage", "FIRE_DMG": "Fire Damage", "ICE_DMG": "Ice Damage",
    "LIGHT_DMG": "Light Damage", "PSY_DMG": "Psy Damage", "SP_DMG": "SP Damage",
    "DRAIN_SP": "SP Drain", "DRAIN_HP": "HP Drain", "HEAL": "Heal",
    "HEAL_POTION": "Heal Potion", "HP_HEAL_POTION": "HP Heal Potion",
    "SP_HEAL_POTION": "SP Heal Potion",
    "DEBUFF_CLEAR": "Debuff Clear", "DEBUFF_CLEAR_ALL": "Clear All Debuffs",
    "BUFF_CLEAR": "Buff Clear", "MHP_REINFORCE": "MHP Reinforce", "LINK_DMG": "Link Damage",
    "EXCLUSIVE_HIT_COUNT": "Exclusive Hit Count", "EXCLUSIVE_DISTANCE": "Exclusive Distance",
    "EXCLUSIVE_ATK_RANGE": "Exclusive Attack Range", "EXCLUSIVE_ATK": "Exclusive ATK",
    "EXCLUSIVE_TARGET_COUNT": "Exclusive Target Count",
    "EXCLUSIVE_DURATION_TIME": "Exclusive Duration", "EXCLUSIVE_SP_COST": "Exclusive SP Cost",
    "EXCLUSIVE_COOL_TIME": "Exclusive Cool Time", "EXCLUSIVE_CASTING_TIME": "Exclusive Cast Time",
    "KNOCKBACK": "Knockback", "KNOCKDOWN": "Knockdown", "STUN": "Stun", "TAUNT": "Taunt",
    "HOLD": "Hold", "FROZEN": "Frozen", "STONE": "Stoneskin", "SLEEP": "Sleep",
    "PARALYZED": "Paralyzed", "FEAR": "Fear", "IMMUN": "Immune",
    "DMG_IMMUN": "Damage Immune", "MEZ_IMMUN": "Mez Immune", "GRAB": "Grab",
    "DASH_PASS": "Dash Pass", "RESURRECT": "Resurrect", "NEXT_SKILL": "Next Skill",
    "NEXT_SKILL_IMMEDIATELY": "Next Skill (Immediate)",
    "SUMMON_MONSTER": "Summon Monster", "SUMMON_OBJECT": "Summon Object",
    "AREA": "Area", "TAMING": "Taming", "FLASH": "Flash",
    "MAP_FIRE_DOT_DMG": "Map Fire DoT", "MAP_ICE_DOT_DMG": "Map Ice DoT",
    "MAP_LIGHT_DOT_DMG": "Map Light DoT", "MAP_PSY_DOT_DMG": "Map Psy DoT",
}


# Variant suffixes a family takes in an enum name (e.g. ATK + _RATE = ATK_RATE,
# FIRE_ATK + _DE_RATE = FIRE_ATK_DE_RATE, DEF + _IN_RATE = DEF_IN_RATE).
_FAMILY_SUFFIXES = ("_IN_RATE", "_DE_RATE", "_IN", "_DE", "_RATE", "_RES", "_PROB", "")

# Lazy-loaded from ability_type_map.json.
_ABILITY_ENUM: dict[int, str] | None = None
_BASE_FAMILIES: list[str] | None = None


def _load_ability_map() -> None:
    """Load the enum (code->name) and the base-stat family list, ordered LONGEST
    first so family-prefix matching is unambiguous (FIRE_ATK beats ATK, etc.)."""
    global _ABILITY_ENUM, _BASE_FAMILIES
    if _ABILITY_ENUM is not None:
        return
    try:
        m = json.loads(ABILITY_MAP.read_text(encoding="utf-8"))
    except Exception:
        _ABILITY_ENUM = {}
        _BASE_FAMILIES = []
        return
    _ABILITY_ENUM = {int(k): v for k, v in (m.get("enum") or {}).items()}
    base = m.get("base_stats") or {}
    _BASE_FAMILIES = sorted(base.keys(), key=len, reverse=True)


def _family_of(name: str) -> str:
    """Map an enum NAME to its base-stat family (longest-prefix + known suffix)."""
    for fam in _BASE_FAMILIES or []:
        if name == fam:
            return fam
        if name.startswith(fam) and name[len(fam):] in _FAMILY_SUFFIXES:
            return fam
    return name  # fall back to the raw name (only for unknown enums)


def ability_category(name: str, family: str) -> str:
    """Classify the enum variant, not a game-defined presentation category."""
    if name == "NONE":
        return "none"
    if name.endswith("_IN_RATE"):
        return "increase_rate"
    if name.endswith("_DE_RATE"):
        return "decrease_rate"
    if name.endswith("_IN"):
        return "increase_flat"
    if name.endswith("_DE"):
        return "decrease_flat"
    if name == family:
        return "base_effect"
    if name == f"{family}_RATE":
        return "rate"
    return "special"


def ability_label(family: str, name: str) -> str:
    """Return a readable stat label independently of whether a value is known."""
    fam = FAMILY_DISPLAY.get(family, family.replace("_", " ").title())
    if name.endswith("_IN_RATE"):
        return f"{fam} increase (%)"
    if name.endswith("_DE_RATE"):
        return f"{fam} decrease (%)"
    if name.endswith("_IN"):
        return f"{fam} increase"
    if name.endswith("_DE"):
        return f"{fam} decrease"
    if name == f"{family}_RATE":
        return f"{fam} rate"
    if name == family:
        return fam
    return FAMILY_DISPLAY.get(name, name.replace("_", " ").title())


def decode_ability(code, value=None) -> dict | None:
    """Decode an eNetAbilityType code into the Phase 11 §3 typed shape:
    {type, value, family, label}. Returns None for code 0 / NONE / unknown.
    Drop-in ready: pass a value when a (type, value) row becomes available."""
    _load_ability_map()
    if code in (None, 0):
        return None
    name = _ABILITY_ENUM.get(int(code))
    if not name or name == "NONE":
        return None
    family = _family_of(name)
    return {
        "type": int(code),
        "name": name,
        "value": value,
        "family": family,
        "label": ability_label(family, name),
        "category": ability_category(name, family),
    }


def selftest_ability_decoder() -> int:
    """Exercise decode_ability() on known codes; return 0 on success.
    Re-runnable via:  python build_loot_finder_data.py --selftest"""
    _load_ability_map()
    cases = {
        1: ("MHP_IN", "MHP"),
        2: ("MHP_IN_RATE", "MHP"),
        3: ("MHP_DE", "MHP"),
        4: ("MHP_DE_RATE", "MHP"),
        5: ("MSP_IN", "MSP"),
        9: ("HP_REGEN_IN", "HP_REGEN"),
        10: ("HP_REGEN_IN_RATE", "HP_REGEN"),
        22: ("ATK_IN_RATE", "ATK"),
        26: ("HIT_IN_RATE", "HIT"),
        27: ("HIT_DE", "HIT"),
        33: ("FIRE_ATK_IN", "FIRE_ATK"),
        36: ("FIRE_ATK_DE_RATE", "FIRE_ATK"),
        73: ("CC_HIT_PROB_IN", "CC_HIT_PROB"),
        10034: ("MHP_REINFORCE_IN", "MHP_REINFORCE"),
        10036: ("LINK_DMG_RATE", "LINK_DMG"),
        20100: ("MAP_FIRE_DOT_DMG_DE_RATE", "MAP_FIRE_DOT_DMG"),
    }
    for code, (want_name, want_family) in cases.items():
        d = decode_ability(code, value=100)
        assert _ABILITY_ENUM.get(code) == want_name, \
            f"{code}: name {_ABILITY_ENUM.get(code)!r} != {want_name!r}"
        assert d is not None and d["name"] == want_name \
            and d["family"] == want_family, \
            f"{code}: family {d and d['family']!r} != {want_family!r}"
        assert d["label"].startswith(FAMILY_DISPLAY[want_family]), d["label"]
    for code, name in _ABILITY_ENUM.items():
        if code == 0:
            continue
        decoded = decode_ability(code)
        assert decoded is not None and decoded["label"], \
            f"{code} ({name}) did not receive a label"
        assert decoded["category"] in {
            "increase_flat", "increase_rate", "decrease_flat", "decrease_rate",
            "rate", "base_effect", "special",
        }, f"{code} ({name}) has invalid category {decoded['category']!r}"
    assert decode_ability(21)["label"] == "Attack increase"
    assert decode_ability(22)["label"] == "Attack increase (%)"
    assert decode_ability(23)["category"] == "decrease_flat"
    assert decode_ability(233)["category"] == "rate"
    assert decode_ability(0) is None
    assert decode_ability(999999) is None
    print(f"[selftest] ability decoder OK: {len(_ABILITY_ENUM) - 1} non-NONE codes labeled; "
          f"{len(cases)}/{len(cases)} samples checked "
          f"({len(_ABILITY_ENUM)} enum codes, {len(_BASE_FAMILIES)} base families)")
    return 0


# --------------------------------------------------------------------------
# value_hex decoder
# --------------------------------------------------------------------------
# PatchTable value envelope (observed in both typed-int and string records):
#
#   u32 total_len        total payload length (incl. this header)
#   u32 0x0100           constant "size class" tag (always 256)
#   u32 0xFFFFFFFF       end-of-stream sentinel
#   u32 0x00000001       (count — always 1 in the samples)
#   u32 0x00000000
#   u32 0x00000000
#   u8  version (0x01)
#   u8  tag  (0x04=Int64 slot, 0x06=String)
#   ... then either:
#       - **Int64**   u32 0x0C "System.Int64"  u32 0x07 "m_value" u8 0x00
#                     u8 0x09  i64 little-endian (8 B)  u8 0x0B (terminator)
#       - **String**  u8 strlen  utf8 bytes  u8 0x0B (terminator)
#
# We decode by scanning the tail (rather than trusting absolute offsets) so
# the parser stays robust to minor header variation.

def _find_int64_tail(buf: bytes) -> tuple[int, int] | None:
    """Locate the 8-byte Int64 payload: the 0x09 marker sits right before it."""
    if len(buf) < 10:
        return None
    end = len(buf) - 1 if buf[-1] == 0x0B else len(buf)
    # 0x09 can appear at end-10 or end-9 depending on terminator position.
    for marker in (end - 10, end - 9):
        if marker >= 0 and buf[marker] == 0x09:
            start = marker + 1
            if start + 8 <= len(buf):
                return (start, start + 8)
    return None


def decode_value_hex(hex_str: str | None) -> dict:
    """Decode a PatchTable value_hex payload into a small dict."""
    if not hex_str:
        return {"kind": "none", "value": None}
    try:
        b = bytes.fromhex(hex_str)
    except ValueError:
        return {"kind": "invalid_hex", "value": None}

    out: dict = {"kind": "unknown", "value": None}

    # 1) Typed int64 (System.Int64) — the common config-constant shape.
    if b"System.Int64" in b:
        tail = _find_int64_tail(b)
        if tail and tail[1] - tail[0] == 8:
            v = struct.unpack_from("<q", b, tail[0])[0]
            out.update(kind="int64", value=v, int32=v, float=float(v),
                       bool=(v in (0, 1)))
            return out

    # 2) String value — tail is [u8 strlen][utf8].
    end = len(b) - 1 if b[-1] == 0x0B else len(b)
    if end >= 2:
        for s in range(max(0, end - 16), end - 1):
            if b[s] == 0x09:  # int64 marker, not a string
                continue
            length = b[s]
            if 0 < length <= (end - s - 1):
                payload = b[s + 1:s + 1 + length]
                try:
                    text = payload.decode("utf-8")
                except UnicodeDecodeError:
                    continue
                if text and sum(ch.isprintable() or ch.isspace()
                                for ch in text) / len(text) > 0.85:
                    out.update(kind="string", value=text)
                    try:
                        out["float"] = float(text)
                    except ValueError:
                        pass
                    return out

    # 3) Raw fallback.
    printable = "".join(chr(x) if 32 <= x < 127 else "." for x in b)
    out.update(kind="raw", preview=printable[:80])
    return out


def _classify_key(key: str) -> str:
    """Bucket a config key into a friendly group for the `config` section."""
    k = key.upper()
    if k.startswith("ITEM_UPGRADE_TYPE2"):
        return "upgrade_types"
    if any(p in k for p in ("REIN", "ENCHANT", "OPTION", "SET_BONUS")):
        return "reinforcement"
    if "BOSS" in k or "SPAWN" in k:
        return "spawn"
    if any(p in k for p in ("TIME", "HOUR", "MINUTE", "SEC")):
        return "time"
    if any(p in k for p in ("DUNGEON", "PARTY", "COLONY", "ARENA")):
        return "gameplay"
    if any(p in k for p in ("SIGHT", "DISTANCE", "RANGE")):
        return "combat"
    if "GRADE" in k or "RARITY" in k:
        return "rarity"
    return "misc"


# --------------------------------------------------------------------------
# Localised-name helpers
# --------------------------------------------------------------------------
_ITEM_ID_RE = re.compile(r"(\d{6,})\s*$")


def _item_id_from_key(key: str) -> str | None:
    m = _ITEM_ID_RE.search(key)
    return m.group(1) if m else None


def _en_name_from_record(rec: dict) -> str | None:
    """EN localised name = strings[1] (KO=0, EN=1, ID/JP=2, …)."""
    s = rec.get("strings") or []
    if len(s) >= 2 and s[1].strip():
        return s[1].strip()
    return s[0].strip() if s and s[0].strip() else None


def _ko_name_from_record(rec: dict) -> str | None:
    s = rec.get("strings") or []
    return s[0].strip() if s and s[0].strip() else None


# --------------------------------------------------------------------------
# XLSX "By Item Lookup" reader
# --------------------------------------------------------------------------
def load_xlsx_loot(path: Path) -> dict[int, dict]:
    """Read the 1105-item "By Item Lookup" sheet into {item_id: row}."""
    import openpyxl  # local import — optional dep.

    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb["By Item Lookup"]
    rows = list(ws.iter_rows(values_only=True))
    hdr = [str(h).strip() if h is not None else "" for h in rows[0]]
    idx = {h: i for i, h in enumerate(hdr)}
    out: dict[int, dict] = {}
    for r in rows[1:]:
        if not r or r[idx["Item_ID"]] is None:
            continue
        try:
            iid = int(r[idx["Item_ID"]])
        except (TypeError, ValueError):
            continue
        out[iid] = {
            "id": iid,
            "name_en": str(r[idx["Item_Name"]] or "").strip(),
            "type": str(r[idx["Type"]] or "").strip(),
            "category": str(r[idx["Category"]] or "").strip(),
            "rarity": str(r[idx["Rarity"]] or "").strip(),
            "top_sources": str(r[idx["Top_Sources"]] or "").strip(),
            "total_sources": r[idx["Total_Sources"]],
        }
    wb.close()
    return out


# Drop-source parser: "Name (Lv.X Grade - Y.Y%); …"
_SRC_RE = re.compile(r"([^();]+)\(Lv\.(\d+)\s+(\w+)\s*-\s*([\d.]+)%\)")


def _parse_drops(top_sources: str) -> list[dict]:
    drops: list[dict] = []
    if not top_sources:
        return drops
    for m in _SRC_RE.finditer(top_sources):
        drops.append({
            "monster": m.group(1).strip(),
            "level": int(m.group(2)),
            "grade": m.group(3),
            "rate": float(m.group(4)),
        })
    return drops


_INVALID_SOURCE_NAMES = {"", "dummy", "n/a", "na", "none", "null",
                         "placeholder", "undefined", "unknown"}


def normalize_drop_sources(drops: list[dict]) -> tuple[list[dict], int, int]:
    """Keep one positive-rate source per monster ID and discard broken rows."""
    by_source: dict[tuple, dict] = {}
    duplicates = invalid = 0
    for source in drops:
        name = str(source.get("name") or source.get("monster") or "").strip()
        folded_name = name.casefold()
        try:
            rate = float(source.get("rate"))
        except (TypeError, ValueError):
            invalid += 1
            continue
        if (folded_name in _INVALID_SOURCE_NAMES or not math.isfinite(rate)
                or rate <= 0 or rate > 100):
            invalid += 1
            continue
        source_id = _int_from(source.get("id")) if source.get("id") is not None else None
        if source_id is not None and source_id > 0:
            key = ("id", source_id)
        else:
            key = ("name", folded_name, source.get("level"), source.get("grade"))
        normalized = {
            "id": source_id if source_id and source_id > 0 else None,
            "name": name,
            "level": source.get("level"),
            "grade": source.get("grade"),
            "rate": rate,
        }
        existing = by_source.get(key)
        if existing is None:
            by_source[key] = normalized
        else:
            duplicates += 1
            if rate > existing["rate"]:
                by_source[key] = normalized
    return list(by_source.values()), duplicates, invalid


# --------------------------------------------------------------------------
# Blueprint monster→map links (preserved from gem_companion)
# --------------------------------------------------------------------------
# --------------------------------------------------------------------------
# Authoritative CSV drop reader (ID-keyed)
# --------------------------------------------------------------------------
_NUM_RE = re.compile(r"\d+")


def _int_from(raw):
    """Best-effort integer from an ID field ('m10117' -> 10117, '4070710002'
    -> 4070710002). Returns None when there is no digit to extract."""
    if raw is None:
        return None
    m = _NUM_RE.search(str(raw))
    return int(m.group()) if m else None


def _read_text(path: Path) -> str:
    """Decode a possibly-CP949 file (the drop CSVs ship in CP949, not UTF-8)."""
    raw = path.read_bytes()
    for enc in ("cp949", "utf-8-sig", "utf-8"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def load_drops_csv(path: Path) -> tuple[dict, dict, dict]:
    """Read the authoritative per-monster drop CSV.

    Returns three lookups:
      monster_drops : {Monster_ID: {Item_ID: rate_%}}   (max rate on duplicate)
      item_drops    : {Item_ID: [{id, name, level, grade, rate}]}
      monster_info  : {Monster_ID: {name, level, grade}}

    Rows with an empty Monster ID (the ~22k "generic item" noise rows) are
    skipped for monster lookups but still contribute to item_drops.
    """
    monster_drops: dict[int, dict[int, float]] = {}
    item_drops: dict[int, list[dict]] = {}
    monster_info: dict[int, dict] = {}
    if not path.exists():
        return monster_drops, item_drops, monster_info
    rd = csv.reader(io.StringIO(_read_text(path)))
    try:
        hdr = [h.strip() for h in next(rd)]
    except StopIteration:
        return monster_drops, item_drops, monster_info
    col = {h: i for i, h in enumerate(hdr)}

    def g(row, *names):
        for n in names:
            if n in col and col[n] < len(row) and row[col[n]] not in (None, ""):
                return row[col[n]]
        return None

    for row in rd:
        if not row:
            continue
        mid = _int_from(g(row, "Monster ID", "Monster_Num_ID"))
        iid = _int_from(g(row, "Item ID", "Item_Num_ID"))
        name = (g(row, "Monster") or "").strip()
        lvl_raw = g(row, "Level")
        level = int(lvl_raw) if str(lvl_raw).isdigit() else None
        grade = (g(row, "Grade") or "").strip()
        try:
            rate = float(g(row, "Drop rate %", "Drop rate"))
        except (TypeError, ValueError):
            rate = 0.0
        if (iid is None or iid <= 0 or not math.isfinite(rate)
                or not 0 < rate <= 100):
            continue
        if mid is not None and mid <= 0:
            mid = None
        if mid is not None:
            md = monster_drops.setdefault(mid, {})
            if iid not in md or rate > md[iid]:
                md[iid] = rate
            if name:
                monster_info.setdefault(
                    mid, {"name": name, "level": level, "grade": grade})
        item_drops.setdefault(iid, []).append({
            "id": mid, "name": name, "level": level, "grade": grade,
            "rate": rate})
    return monster_drops, item_drops, monster_info


def load_blueprint_links(db: Path) -> tuple[dict[int, list[str]],
                                              dict[tuple, list[str]]]:
    """Read the gem_companion blueprint `monster_maps` join.

    Returns two lookup tables keyed for a GemMiner monster:
      * ``by_id``   -> {Monster_ID: [map_name_en, ...]}
      * ``by_nlg``  -> {(name_lower, level, grade): [map_name_en, ...]}
    Either key may be absent; the caller falls back through them. An absent
    DB / missing table yields empty dicts so the build is unaffected.
    """
    by_id: dict[int, list[str]] = {}
    by_nlg: dict[tuple, list[str]] = {}
    if not db.exists():
        return by_id, by_nlg
    try:
        import sqlite3
        con = sqlite3.connect(str(db))
        cur = con.execute(
            """SELECT m.name, m.level, m.grade, mp.name,
                      CAST(substr(mm.monster_id, 2) AS INTEGER) AS mid
               FROM monster_maps mm
               JOIN monsters m ON m.id = mm.monster_id
               JOIN maps mp ON mp.id = mm.map_id""")
        for name, level, grade, map_name, mid in cur.fetchall():
            maps = [map_name]
            if mid:
                by_id.setdefault(int(mid), [])
                if map_name not in by_id[mid]:
                    by_id[mid].append(map_name)
            key = (str(name).strip().lower(), level, str(grade).strip())
            by_nlg.setdefault(key, [])
            if map_name not in by_nlg[key]:
                by_nlg[key].append(map_name)
        con.close()
    except Exception as e:  # blueprint is optional — never break the build
        print(f"[warn] blueprint links skipped: {e}", file=sys.stderr)
    return by_id, by_nlg


def _en_field(rec: dict, idx: int = 1) -> str | None:
    """Return the English localisation slot of a localised PatchTable record."""
    s = rec.get("strings") or []
    if idx < len(s) and s[idx].strip():
        return s[idx].strip()
    return s[0].strip() if s and s[0].strip() else None


def resolve_map_image_url(world_key: str, name_en: str | None,
                          region: str | None, image_name: str | None,
                          manifest: dict) -> str | None:
    """Best extracted city-card WebP (``/static/images/maps/…``) for a map.

    ``extract_map_images.py`` pulls the real in-game region art out of the
    ``SpriteAtlas2D`` bundles into ``static/images/maps/`` plus a manifest keyed
    by the original asset name (``MAP_Image_*`` / ``SPR_Deco_*``). We resolve a
    map to one card:

    * if the map carries its own ``MAP_IMAGE_*`` asset name and it is in the
      manifest, use that exact card;
    * otherwise match the map's world-key / region / name against the manifest
      zone tokens and pick the longest (most specific) match, so sub-zones
      inherit their city's art. ``MAP_Image_*`` beats ``SPR_Deco_*`` on a tie.

    Returns ``None`` when the manifest is absent (e.g. a fresh CI checkout) so
    the UI gracefully falls back to the plain asset-name reference.
    """
    if not manifest:
        return None
    if image_name and image_name in manifest:
        return f"/static/images/maps/{manifest[image_name]['file']}"
    hay = " ".join(filter(None, [world_key, region, name_en])).upper()
    if not hay:
        return None
    best, best_score = None, -1
    for asset, v in manifest.items():
        zone = (v.get("zone") or "").upper()
        if not zone or zone not in hay:
            continue
        score = len(zone) * 2 + (1 if "MAP_IMAGE" in asset.upper() else 0)
        if score > best_score:
            best, best_score = v["file"], score
    return f"/static/images/maps/{best}" if best else None


# --------------------------------------------------------------------------
# Main build
# --------------------------------------------------------------------------
def _drop_item_counts(drops_tuple: tuple) -> dict[int, int]:
    monster_drops = drops_tuple[0]
    return {int(mid): len(rates) for mid, rates in monster_drops.items()}


def normalize_monster_grade(raw) -> str:
    grade = str(raw or "").strip()
    return GRADE_ALIASES.get(grade.casefold(), grade)


def load_k83_grades(path: Path) -> tuple[dict[int, str], dict[tuple[str, int], str]]:
    """Load grades from the K83 web export.

    Returns grades by monster ID plus a (lower-case name, level) map that keeps
    only keys with one unambiguous grade, so legacy duplicate IDs can inherit a
    grade without guessing between same-named rows of different grades.
    """
    if not path.exists():
        print(f"[warn] K83 monster profiles not found: {path}; "
              "falling back to dataset monster grades", file=sys.stderr)
        return {}, {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    by_id: dict[int, str] = {}
    name_level: dict[tuple[str, int], set[str]] = {}
    for raw_id, profile in (payload.get("profiles") or {}).items():
        profile = profile or {}
        grade = normalize_monster_grade(profile.get("grade"))
        if not grade:
            continue
        try:
            by_id[int(raw_id)] = grade
        except (TypeError, ValueError):
            pass
        level = profile.get("level")
        name = str(profile.get("name_en") or "").strip().casefold()
        if name and isinstance(level, int):
            name_level.setdefault((name, level), set()).add(grade)
    by_name_level = {
        key: next(iter(grades)) for key, grades in name_level.items()
        if len(grades) == 1
    }
    return by_id, by_name_level


def build(parsed: dict, entities: dict, xlsx: dict[int, dict],
          drops_csv: tuple, include_codex: bool = True,
          base_drop_counts: dict[int, int] | None = None) -> dict:
    recs = parsed["records"]
    csv_monster_drops, csv_item_drops, csv_monster_info = drops_csv
    k83_grade_by_id, k83_grade_by_name_level = load_k83_grades(K83_WEB_PROFILES)
    grade_source_counts = {"k83_native_id": 0, "k83_name_level": 0, "dataset_fallback": 0}

    def resolve_monster_grade(mid, name, level, fallback):
        if mid is not None:
            native_grade = k83_grade_by_id.get(int(mid))
            if native_grade:
                grade_source_counts["k83_native_id"] += 1
                return native_grade
        key = (str(name or "").strip().casefold(), level)
        if key[0] and isinstance(level, int) and key in k83_grade_by_name_level:
            grade_source_counts["k83_name_level"] += 1
            return k83_grade_by_name_level[key]
        grade_source_counts["dataset_fallback"] += 1
        return normalize_monster_grade(fallback)

    validation_counts = base_drop_counts if base_drop_counts is not None else _drop_item_counts(drops_csv)
    exact_monster_maps = json.loads(
        EXACT_MONSTER_MAPS.read_text(encoding="utf-8"))
    entity_by_id = {
        int(m["Monster_ID"]): m for m in entities.get("monsters", [])
        if m.get("Monster_ID") is not None
    }
    exact_locations_by_id: dict[int, list[dict]] = {}
    for region_data in exact_monster_maps["regions"]:
        min_level, max_level = region_data["monster_level_range"]
        world_key = region_data["world_key"]
        for observed in region_data["monsters"]:
            name = observed["name_en"]
            candidates = observed["candidate_monsters"]
            candidate_ids = [int(c["id"]) for c in candidates]
            expected_ids = sorted(
                mid for mid, entity in entity_by_id.items()
                if str(entity.get("Monster_Name_EN", "")).casefold() == name.casefold()
                and min_level <= entity.get("Level", -1) <= max_level
            )
            if sorted(candidate_ids) != expected_ids:
                # Screenshot candidate lists can predate later entity refreshes;
                # keep the recorded observation and report the drift.
                print(f"[warn] candidate IDs differ for {name} in {region_data['id']}",
                      file=sys.stderr)
            for candidate in candidates:
                mid = int(candidate["id"])
                entity = entity_by_id.get(mid)
                if entity is None:
                    print(f"[warn] screenshot candidate {mid} missing from entities ({name})",
                          file=sys.stderr)
                    continue
                drop_count = validation_counts.get(mid, 0)
                if candidate["level"] != entity.get("Level"):
                    print(f"[warn] candidate level drift for Monster_ID {mid}: "
                          f"recorded {candidate['level']}, entities {entity.get('Level')}",
                          file=sys.stderr)
                if candidate["drop_count"] != drop_count:
                    print(f"[warn] screenshot drop_count drift for Monster_ID {mid}: "
                          f"recorded {candidate['drop_count']}, historical CSV {drop_count}",
                          file=sys.stderr)
            field_ids = [
                int(c["id"]) for c in candidates
                if int(c["id"]) in entity_by_id and validation_counts.get(int(c["id"]), 0)
            ]
            if observed["status"] == "verified":
                mid = observed.get("monster_id")
                entity = entity_by_id.get(mid) if mid is not None else None
                if (mid not in candidate_ids or entity is None
                        or (field_ids and field_ids != [mid])
                        or str(entity.get("Monster_Name_EN", "")).casefold() != name.casefold()):
                    print(f"[warn] verified screenshot ID {mid} not uniquely resolved for "
                          f"{name} in {region_data['id']}; location skipped",
                          file=sys.stderr)
                    continue
                location = {
                    "map_id": f"map::{world_key}",
                    "map_world_key": world_key,
                    "map_name_en": region_data["name_en"],
                    "collection_region_id": region_data["id"],
                    "collection_region_name_en": region_data["name_en"],
                    "collection_progress": region_data["collection_progress"],
                    "source_image": region_data["source_image"],
                }
                exact_locations_by_id.setdefault(mid, []).append(location)
            elif observed["status"] == "excluded_no_field_candidate":
                if observed.get("monster_id") is not None or field_ids:
                    print(f"[warn] excluded observation now has a field candidate: "
                          f"{name} in {region_data['id']}", file=sys.stderr)
            elif observed["status"] == "unresolved_ambiguous":
                if (observed.get("monster_id") is not None
                        or len(candidate_ids) < 2
                        or len(field_ids) == 1):
                    print(f"[warn] ambiguous observation changed: "
                          f"{name} in {region_data['id']}", file=sys.stderr)
            elif observed["status"] == "unresolved_entity_match":
                if observed.get("monster_id") is not None or candidate_ids:
                    print(f"[warn] unmatched observation changed: "
                          f"{name} in {region_data['id']}", file=sys.stderr)
            else:
                raise ValueError(
                    f"Unknown screenshot match status {observed['status']!r}")

    # ---- 1) Decode all value_hex payloads ---------------------------------
    decoded: list[dict] = []
    for r in recs:
        if not r.get("value_hex"):
            continue
        d = decode_value_hex(r["value_hex"])
        if d["kind"] in ("int64", "string"):
            decoded.append({
                "key": r["key"],
                "group": _classify_key(r["key"]),
                "declared_type": (r["strings"][0] if r["strings"] else None),
                "value": d.get("value"),
                "int64": d.get("int64"),
                "float": d.get("float"),
                "bool": d.get("bool"),
                "kind": d["kind"],
            })

    upgrade_types: dict[str, str] = {}
    reinforcement: dict[str, dict] = {}
    constants: dict[str, dict] = {}
    for d in decoded:
        if d["group"] == "upgrade_types":
            num = d["key"].rsplit("_", 1)[-1]
            upgrade_types[num] = str(d["value"])
        elif d["group"] == "reinforcement":
            reinforcement[d["key"]] = d
        else:
            constants[d["key"]] = d

    # ---- 2) EN / KO name maps from ITEM_NAME_* ----------------------------
    en_by_id: dict[str, str] = {}
    ko_by_id: dict[str, str] = {}
    for r in recs:
        if not r["key"].startswith("ITEM_NAME_"):
            continue
        iid = _item_id_from_key(r["key"])
        if not iid:
            continue
        en = _en_name_from_record(r)
        ko = _ko_name_from_record(r)
        if en and iid not in en_by_id:
            en_by_id[iid] = en
        if ko and iid not in ko_by_id:
            ko_by_id[iid] = ko

    # ---- 3) Item table (anchored on the XLSX loot catalog) ----------------
    items: list[dict] = []
    duplicate_drop_sources_removed = 0
    invalid_drop_sources_removed = 0
    for iid, row in xlsx.items():
        is_codex_piece = row["category"].lower() == "monster piece"
        name_en = row["name_en"] or en_by_id.get(str(iid))
        # AUTHORITATIVE drop sources from the ID-keyed CSV (exact per-monster
        # rate, monster ID attached for deep-linking). Fall back to the XLSX
        # name-string only if the CSV lacks this item.
        drops = csv_item_drops.get(int(iid)) or [
            {"id": None, "name": d["monster"], "level": d["level"],
             "grade": d["grade"], "rate": d["rate"]}
            for d in _parse_drops(row["top_sources"])
        ]
        # ---- Codex bleed fix ----------------------------------------------
        # A monster's own "Monster Piece" is the one NAMED AFTER the monster
        # (dropped at 100% from it). Every other row on a codex piece is a
        # shared-pool bleed (the ~35 Lv80 monsters all carry the flat 0.5548%
        # rate). That rate is not unique - legit non-codex drops share it - so
        # discriminate by NAME: keep only sources that match the piece's own
        # name. Non-codex items are legitimate loot and are left untouched.
        if is_codex_piece and name_en:
            own = name_en.strip().lower()
            drops = [d for d in drops
                     if (d.get("name") or "").strip().lower() == own]
        drops, duplicate_count, invalid_count = normalize_drop_sources(drops)
        duplicate_drop_sources_removed += duplicate_count
        invalid_drop_sources_removed += invalid_count
        drops.sort(key=lambda d: d["rate"], reverse=True)
        source_verified = bool(drops) and all(d["id"] is not None for d in drops)
        items.append({
            "id": iid,
            "name_en": name_en,
            "name_ko": ko_by_id.get(str(iid)),
            "type": row["type"],
            "category": row["category"],
            "rarity": row["rarity"],
            # ---- Item-stat + set shape (Phase 11 §3) ----------------------
            # Structure verified against dump.cs (cItemEquipTable / cItemSetEffectTable
            # / cItemData). Values are absent from this export; that does not prove
            # server provenance. decode_ability() supplies labels/categories when
            # a type becomes available. `stats` is the legacy coarse slot (kept
            # for backward compatibility). Set membership and threshold semantics
            # remain unverified until item and set-effect rows are available.
            "stats": {"atk": None, "def": None, "ar": None, "dr": None,
                      "equip_requirements": {}},
            "main_ability": {"type": None, "value": None, "label": None, "family": None},
            "minor_abilities": [],
            "secondary_options": [],
            "enchant": {"count": None, "abilities": []},
            "set_index": None,
            "set_key": None,
            "set_bonuses": {
                "2": {"type": None, "value": None, "label": None, "family": None},
                "4": {"type": None, "value": None, "label": None, "family": None},
                "6": {"type": None, "value": None, "label": None, "family": None},
            },
            "set_note": "Set membership and bonus thresholds are unverified until source rows are available.",
            "refine": {"index": None, "pro_index": None, "mode": None, "abilities": []},
            "exclusive": {"available": None, "options": [], "max_options": None},
            "skills": [],
            "stat_provenance": {
                "main_ability": "local_table_not_exported",
                "minor_abilities": "local_definition_instance_overlay",
                "enchant": "local_definition_instance_overlay",
                "refine": "local_definition_instance_overlay",
                "exclusive": "local_choice_space_instance_overlay",
                "set_bonuses": "local_table_not_exported",
            },
            "drops_from": drops,
            "source_type": "Monster Drop" if source_verified else "Unverified",
            "source_verified": source_verified,
            "source_note": (
                None if source_verified else
                "No acquisition source was confirmed in the local PatchTable, "
                "entity data, or monster drop table."
            ),
            "total_sources": row["total_sources"],
            "is_codex_piece": is_codex_piece,
        })

    # ---- 4) Monsters: authoritative drops by Monster_ID (from the CSV) -----
    codex_piece_name_by_id = {
        item["id"]: item["name_en"].strip()
        for item in items
        if item["is_codex_piece"] and item["name_en"]
    }
    codex_cross_drops_removed = 0

    def filter_nonmatching_codex_drops(raw_rates, monster_name):
        nonlocal codex_cross_drops_removed
        name_key = str(monster_name or "").strip().casefold()
        rates = {}
        for item_id, rate in raw_rates.items():
            codex_name = codex_piece_name_by_id.get(item_id)
            if codex_name is not None and codex_name.casefold() != name_key:
                codex_cross_drops_removed += 1
                continue
            rates[item_id] = rate
        return rates

    # Preserved blueprint monster→map links (optional; empty if DB absent).
    bp_by_id, bp_by_nlg = load_blueprint_links(BLUEPRINT_DB)
    monsters_out: list[dict] = []
    seen_ids: set[int] = set()
    for m in entities.get("monsters", []):
        mid = m.get("Monster_ID")
        name = m["Monster_Name_EN"]
        name_l = str(name).strip().lower()
        # AUTHORITATIVE drops + exact per-item rate, keyed by Monster_ID from
        # the CSV (no name-matching => no bleed across same-named monsters).
        raw_rates = csv_monster_drops.get(int(mid), {}) if mid is not None else {}
        rates = filter_nonmatching_codex_drops(raw_rates, name)
        drops = sorted(rates.keys())
        drop_rates = {str(k): v for k, v in rates.items()}
        # map locations: prefer the exact Monster_ID join, fall back to the
        # (name, level, grade) identity from the blueprint DB.
        map_locations = []
        if mid is not None:
            map_locations = list(bp_by_id.get(int(mid), []))
        if not map_locations:
            map_locations = list(
                bp_by_nlg.get((name_l, m.get("Level"), str(m.get("Grade")).strip()), [])
            )
        if mid is not None:
            seen_ids.add(int(mid))
        monsters_out.append({
            "id": mid,
            "name_en": name,
            "level": m.get("Level"),
            "grade": resolve_monster_grade(mid, name, m.get("Level"), m.get("Grade")),
            "model_key": m.get("Model_Key"),
            "drop_group_id": m.get("Drop_Group_ID"),
            "drops": drops,
            # item_id -> exact drop rate (%) from the authoritative CSV.
            "drop_rates": drop_rates,
            "zero_loot": not drops,
            "map_locations": map_locations,
            "verified_map_locations": [],
        })
    # Safety net: monsters that drop items in the CSV but are absent from the
    # entities master (none expected; kept so no drop is silently lost).
    for mid, info in csv_monster_info.items():
        if mid in seen_ids:
            continue
        rates = filter_nonmatching_codex_drops(
            csv_monster_drops.get(mid, {}), info.get("name"))
        monsters_out.append({
            "id": mid, "name_en": info.get("name"), "level": info.get("level"),
            "grade": resolve_monster_grade(mid, info.get("name"), info.get("level"), info.get("grade")),
            "model_key": None, "drop_group_id": None,
            "drops": sorted(rates.keys()),
            "drop_rates": {str(k): v for k, v in rates.items()},
            "zero_loot": not rates, "map_locations": [],
            "verified_map_locations": [],
        })

    # Keep item/codex drop-source grades aligned with the authoritative
    # monster grade (legacy duplicate IDs 290012/290013 come from the CSV with
    # a stale grade). Drop sources share the items[].drops_from objects.
    monster_grade_by_id = {str(m["id"]): m["grade"] for m in monsters_out}
    for item in items:
        for src in item["drops_from"]:
            if isinstance(src, dict) and src.get("id") is not None:
                grade = monster_grade_by_id.get(str(src["id"]))
                if grade:
                    src["grade"] = grade

    # ---- 5) Maps + localisation + preserved links --------------------------
    # The UI (app.js mapCard / byId.map) requires a stable `id` per map; the
    # World_Key is unique per map, so use it. Localised names / descriptions /
    # region + floor tags / region art are joined in from the PatchTable here.
    map_name: dict[str, dict] = {}
    map_desc: dict[str, dict] = {}
    map_image: dict[str, str] = {}
    # Optional: real region art extracted from the client bundles.
    map_manifest = {}
    if MAP_MANIFEST.exists():
        try:
            map_manifest = json.loads(MAP_MANIFEST.read_text(encoding="utf-8"))
        except Exception:
            map_manifest = {}
    for r in recs:
        k = r["key"]
        # NOTE: the flat records list repeats a key across several sub-tables
        # (one localised-string row + several numeric value_hex rows), so take
        # the FIRST non-empty value per key and never let a later empty row
        # overwrite a good one.
        if k.startswith("MAP_NAME_"):
            num = k.rsplit("_", 1)[-1]
            entry = map_name.setdefault(num, {})
            en = _en_field(r, 1)
            if en:
                entry["name_en"] = en
            ko = _en_field(r, 0)
            if ko:
                entry["name_ko"] = ko
        elif k.startswith("MAP_DESC_"):
            num = k.rsplit("_", 1)[-1]
            entry = map_desc.setdefault(num, {})
            en = _en_field(r, 1)
            if en:
                entry["desc_en"] = en
        elif k.startswith("MAP_IMAGE_"):
            tail = k.split("_", 2)[-1].upper()
            if r.get("strings") and r["strings"][0]:
                map_image.setdefault(tail, r["strings"][0].strip())

    maps_out: list[dict] = []
    for mp in entities.get("maps", []):
        wk = mp.get("World_Key") or ""
        wk_upper = wk.upper()
        if any(wk_upper.startswith(p) for p in EXCLUDE_MAP_PREFIXES):
            continue
        msk = mp.get("Map_String_Key") or ""
        num = msk.rsplit("_", 1)[-1] if msk else ""
        wk_tail = wk.upper().split("WORLD_", 1)[-1]
        nm = map_name.get(num) or {}
        ds = map_desc.get(num) or {}
        name_en = (MAP_NAME_OVERRIDES.get(wk) or mp.get("Map_Name_EN") or nm.get("name_en"))
        name_ko = nm.get("name_ko")
        desc_en = ds.get("desc_en")
        region = (mp.get("Area_Name_EN") or "").strip() or None
        # floor: only surface a real "Floor N" token (e.g. Al Quelt Moreza
        # Nartex has none -> null). Kept explicit so the UI can group.
        floor = None
        fm = re.search(r"(?:Floor|floor|층)\s*(\d+)", name_en or "")
        if fm:
            floor = int(fm.group(1))
        image = map_image.get(wk_tail)
        map_url = resolve_map_image_url(wk, name_en, region, image, map_manifest)
        maps_out.append({
            "id": f"map::{wk or mp.get('Map_Name_EN')}",
            "name_en": name_en,
            "name_ko": name_ko,
            "area_en": mp.get("Area_Name_EN"),
            "region": region,
            "floor": floor,
            "description_en": desc_en,
            # MAP_IMAGE_* asset name (a region texture inside the game bundles);
            # the reusable extractor (extract_map_images.py) pulls it to static.
            "image": image,
            # Resolved real region art (see resolve_map_image_url); null when
            # no extracted card matches this map (UI falls back to `image`).
            "map_image": map_url,
            "world_key": wk,
            "map_string_key": msk,
            "monsters": [],          # populated below from preserved links
            "verified_monsters": [],
            "monster_count": 0,
            "has_spawn_records": False,
        })

    maps_by_world_key = {mp["world_key"]: mp for mp in maps_out}
    monsters_by_id = {
        int(mon["id"]): mon for mon in monsters_out if mon.get("id") is not None
    }
    for mid, locations in exact_locations_by_id.items():
        mon = monsters_by_id.get(mid)
        if mon is None:
            raise ValueError(f"Verified Monster_ID {mid} is missing from output")
        for location in locations:
            mp = maps_by_world_key.get(location["map_world_key"])
            if mp is None or mp["id"] != location["map_id"]:
                raise ValueError(
                    f"Verified map {location['map_world_key']} is missing from output")
            mon["verified_map_locations"].append(location)
            if not any(row["id"] == mid for row in mp["verified_monsters"]):
                mp["verified_monsters"].append({
                    "id": mid,
                    "name_en": mon["name_en"],
                    "level": mon["level"],
                    "collection_region_id": location["collection_region_id"],
                    "collection_region_name_en": location["collection_region_name_en"],
                })
            if mon["name_en"] not in mp["monsters"]:
                mp["monsters"].append(mon["name_en"])

    # preserved blueprint monster→map links, mirrored onto the map cards
    for mon in monsters_out:
        for loc in mon["map_locations"]:
            for mp in maps_out:
                if (mp.get("name_en") or "").strip().lower() == loc.strip().lower():
                    if mon["name_en"] not in mp["monsters"]:
                        mp["monsters"].append(mon["name_en"])
                    break

    for r in recs:
        k = r["key"].upper()
        if k.startswith(("SPN_", "MAP_", "SPAWN_", "WORLD_")):
            hint = re.sub(r"^(SPN|MAP|SPAWN|WORLD)_", "", k).split("_")[0]
            for mp in maps_out:
                if hint and hint in (mp["world_key"] or "").upper():
                    mp["monster_count"] += 1
                    mp["has_spawn_records"] = True
                    break

    # Flag maps with no spawn data at all (neither PatchTable spawn records
    # nor any monster links) so the UI can show a "No data" badge.
    for mp in maps_out:
        mp["no_spawn_data"] = (not mp.get("has_spawn_records")) and (not mp.get("monsters"))

    # ---- 6) Monster codex pieces (filtered out of main items) -------------
    codex = [
        {"item_id": it["id"], "item_name_en": it["name_en"],
         "rarity": it["rarity"], "drops_from": it["drops_from"]}
        for it in items if it["is_codex_piece"]
    ]
    if not include_codex:
        codex = []

    return {
        "game": "Granado Espada M",
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "schema_version": 1,
        "sources": {
            "patchtable_parsed": str(PARSED),
            "gem_entities": str(ENTITIES),
            "monster_drops_csv": str(DROPS_CSV),
            "monster_drops_historical_csv": str(HISTORICAL_DROPS_CSV),
            "full_drops_builder": str(HERE / "tools" / "build_full_monster_drops.py"),
            "loot_info_xlsx": str(LOOT_XLSX),
            "monster_map_exact": str(EXACT_MONSTER_MAPS),
            "k83_monster_profiles_web": str(K83_WEB_PROFILES),
        },
        "source_priority": {
            "monster_grade": (
                "k83_monster_profiles_web (PRIMARY, authoritative: native cMonsterBasicTable "
                "grade by monster ID; legacy IDs without a profile keep the dataset grade "
                "unless their exact name and level match one unambiguous K83 grade)"),
            "drops": ("monster_drops_csv (PRIMARY, authoritative: ID-keyed per-monster "
                      "rows with exact rates; full CSV adds exact native-ID aliases from "
                      "the local native drop pipeline) > loot_info_xlsx (FALLBACK: "
                      "name-catalog used only when the CSV lacks an item)"),
            "item_stats_and_set_bonuses": (
                "Rows not present in the inspected export; this does not establish "
                "server provenance. See stat_provenance per item and "
                "data/probes/phase11_t1_row_scan_report.json"),
            "ability_decoder": ("data/ability_type_map.json "
                                "(eNetAbilityType: 324 codes / 119 base-stat families)"),
        },
        "config": {
            "upgrade_types": upgrade_types,
            "reinforcement": reinforcement,
            "constants": constants,
        },
        "stats_note": (
            "Per-item stats (ATK/DEF/AR/DR, secondary options, equip reqs) and "
            "2/4/6 set bonuses are NOT present in the installed client's "
            "DownloadDatas bundles. A full scan of 2,097 bundles found no "
            "ItemMaster table: the 379 large MonoBehaviours are 3D mesh/scene "
            "content (largest decodes to a mesh named 'Polbrush-Mesh-25'), known "
            "item IDs appear at ~0 density across the largest candidate bundles, "
            "and no set-definition records or exact native monster-to-map "
            "table were found. The 165 items with no monster-drop rows are "
            "Monster Pieces with no source evidence in PatchTable or "
            "gem_entities.json, so they are marked Unverified. Verified "
            "monster-to-map links are sourced from in-game Monster Collection "
            "screenshots in monster_map_exact.json; only unique non-zero-drop "
            "field-spawn candidates are merged. Monster drop lists exclude "
            "Monster Piece IDs unless the piece name matches that monster, "
            "preventing shared Codex-pool bleed. Other map links remain "
            "unverified. Item stat and set-bonus slots are emitted empty."
        ),
        "items": items,
        "monsters": monsters_out,
        "maps": maps_out,
        "monster_codex": codex,
        "stats": {
            "records_total": len(recs),
            "items": len(items),
            "monsters": len(monsters_out),
            "maps": len(maps_out),
            "duplicate_drop_sources_removed": duplicate_drop_sources_removed,
            "invalid_drop_sources_removed": invalid_drop_sources_removed,
            "non_matching_codex_drops_removed": codex_cross_drops_removed,
            "source_verified_monster_drop_items": sum(
                item["source_verified"] for item in items),
            "source_unverified_items": sum(
                not item["source_verified"] for item in items),
            "verified_monster_map_links": sum(
                len(locations) for locations in exact_locations_by_id.values()),
            "monster_codex": len(codex),
            "monster_grade_sources": grade_source_counts,
            "decoded_constants": len(decoded),
        },
    }


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description="Build gem_loot_finder.json from the parsed PatchTable + "
                    "entity/loot joins.")
    ap.add_argument("-o", "--out", type=Path, default=OUT, help="output JSON")
    ap.add_argument("--parsed", type=Path, default=PARSED)
    ap.add_argument("--entities", type=Path, default=ENTITIES)
    ap.add_argument("--xlsx", type=Path, default=LOOT_XLSX)
    ap.add_argument("--csv", type=Path, default=DROPS_CSV,
                    help="authoritative per-monster drop CSV (CP949)")
    ap.add_argument("--limit", type=int, default=None, help="cap items list")
    ap.add_argument("--show", type=int, default=None,
                    help="print first N items to stdout")
    ap.add_argument("--no-codex", action="store_true",
                    help="exclude the monster_codex section")
    ap.add_argument("--selftest", action="store_true",
                    help="run the ability-decoder self-test and exit")
    args = ap.parse_args(argv)

    if args.selftest:
        return selftest_ability_decoder()

    for p in (args.parsed, args.entities, args.xlsx, EXACT_MONSTER_MAPS):
        if not p.exists():
            print(f"[error] missing input: {p}", file=sys.stderr)
            return 2

    parsed = json.loads(args.parsed.read_text(encoding="utf-8"))
    entities = json.loads(args.entities.read_text(encoding="utf-8"))
    xlsx = load_xlsx_loot(args.xlsx)
    drops_csv = load_drops_csv(args.csv)
    base_drop_counts = _drop_item_counts(load_drops_csv(HISTORICAL_DROPS_CSV))

    result = build(parsed, entities, xlsx, drops_csv,
                   include_codex=not args.no_codex,
                   base_drop_counts=base_drop_counts)

    if args.limit is not None:
        result["items"] = result["items"][:args.limit]
        result["stats"]["items"] = len(result["items"])

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2),
                        encoding="utf-8")

    s = result["stats"]
    print(f"[ok] wrote {args.out}")
    print(f"     items={s['items']}  monsters={s['monsters']}  "
          f"maps={s['maps']}  monster_codex={s['monster_codex']}  "
          f"decoded_constants={s['decoded_constants']}")

    if args.show:
        for it in result["items"][:args.show]:
            print(f"  {it['id']:<12} {it['rarity']:<10} {it['category']:<20} "
                  f"{it['name_en']!r:<40} drops={len(it['drops_from'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())