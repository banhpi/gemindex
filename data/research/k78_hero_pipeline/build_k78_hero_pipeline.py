#!/usr/bin/env python3
"""Build the K78 Granado Espada M hero dataset from PatchTable_latest.bin.

The script finds the packed cJsonTable blocks, TLV localization blob and asset
catalog dynamically from signatures, parses them with the field layouts observed
in the decompiled GEM classes, and writes only into this research folder.

Reference blob (SHA-256):
d37ebf8a3c9af1bc25e901eea70602a86b3f521faea891382b236ebed37a3959
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import struct
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_INPUT = ROOT / "PatchTable_latest.bin"
DEFAULT_OUT = Path(__file__).resolve().parent / "outputs"

REFERENCE_SHA256 = "d37ebf8a3c9af1bc25e901eea70602a86b3f521faea891382b236ebed37a3959"
LOCALE_PRIORITY = (6, 1, 2, 0)
TLV_PREFIXES = (
    "CHARACTER_NAME_", "CHARACTER_DESC_", "STANCE_NAME_", "STANCE_DESC_",
    "SKILL_NAME_", "SKILL_DESC_", "SKILL_HUD_", "PERSUATION_", "UI_CHARACTER_TYPE_",
    "JOB_NAME_", "UI_HERO_COLLECTION_",
)
TLV_KEY_RE = re.compile(rb"^[A-Za-z0-9_]+$")
ASSET_TOKEN_RE = re.compile(rb"[A-Za-z0-9_./-]+")

# Screenshot evidence: 117 visible roster tiles (#001-#117). The hidden Scout
# heroes are below the image crop and are classified from binary PERSUATION
# keys plus the explicit EXTRA_COLLECT_CODES, not from this list.
VISIBLE_ROSTER_NAMES = [
    # #001-#010 STARTER HEROES
    "Retiff", "Roizia", "Rakib", "Canabel", "Nolette", "Echella", "Nix",
    "Tikanile", "Henik", "Ganazu",
    # #011-#073 RECRUIT HEROES
    "Claude", "Sharif", "Ramiro", "Falso", "Verita", "Brunie", "Andre",
    "Angie", "Yeganeh", "Idge", "Jack", "Panfilo", "Gracielo", "Berneli",
    "Lisa", "Soho", "Adelina", "Irawan", "Alejandro", "Emilia",
    "Reckless Emilia", "M'Boma", "Calyce", "Vinar", "Corthasar", "Garcia",
    "Grutrude", "Lorch", "Karjalainen", "Valeria", "Beak Ho", "Rio", "Keuen",
    "Trina", "Claire", "Tiburon", "Hellena", "Catherine", "Catherine Torsche",
    "Marie", "Viki", "Grandma", "Serth", "Romina", "Kurt", "Edward", "Nena",
    "Laval", "Sharon", "Sierra", "Natalie", "Selva Norte", "Delphina", "Nar",
    "Ania", "Ludin", "Soso", "Jacky", "Adriana", "Elisa", "Cruz", "Grandies",
    "Lionel",
    # #074-#117 COLLECT / SCOUT HEROES
    "Scavenger Yeganeh", "Battle Cook Panfilo", "Battle Smith Idge",
    "Battlefield Claude", "Sniper Bernelli", "Sage Emilia", "Pirate Adelina",
    "Soho The Wind", "Mercenary Calyce", "Cannon Shooter Claire",
    "Designer Karjalainen", "Meister Lorch", "Conductor Rio",
    "Rescue Officer Romina", "P. Queen Grandma", "Cutie Claire", "Roht",
    "Jane", "Loreta", "Bane", "Vanessa", "Jaina", "Becky", "Giltine",
    "Valeria Vendetta", "Bianca", "Miho", "Miha", "Chungha", "Wanida",
    "Marcelino", "Seolhwa", "Elizabeth", "Ivy", "Psyche", "Sage Sharon",
    "Asoka", "Jin", "Sherry", "Selane", "Banshee Natalie", "Mertis",
    "Winona", "Ralph",
]
# Screenshot spellings that differ from the English TLV string (index 6).
VISIBLE_NAME_ALIASES = {
    "jacky": "JACKY",       # TLV English: Jackie
    "ludin": "LUDIN",       # TLV English: Rudin
    "berneli": "BERNELI",   # TLV English: Bernelli
    "grandies": "GRANDIES", # TLV English: Grandis
}
# Recruit codes without a cCharacterBasicTable row.  They are identified from
# the visible RECRUIT roster tiles (screenshot) and have PERSUATION keys = 0.
EXTRA_RECRUIT_CODES = {
    "ADRIANA", "ANIA", "CATHERINE2", "CRUISE", "DELFINA", "ELISA", "GARCIA",
    "GRANDIES", "GRANDMA", "GURTRUDE", "HELLENA", "JACKY", "LAVAL", "LEONELE",
    "LUDIN", "NAR", "NATALIE", "NENA", "ROMINA", "SELVA", "SERTH", "SHARON",
    "SOSO", "VALLERIA",
}
# Collect/Scout heroes confirmed playable without PERSUATION keys.
# HELLGATEHUNTER has a type-2 COLLECT basic row plus event collection and
# progression rows (K84 orphan index 1014400100). GRANDIES2 has local
# stances/skills and is Reckless Grandies (Collect #151) on the current
# Timegate roster. Missing profile fields stay empty; nothing is invented.
EXTRA_COLLECT_CODES = {"GRANDIES2", "HELLGATEHUNTER"}
JOB_LABELS = {0: "NONE", 1: "FIGHTER", 2: "WIZARD", 3: "SCOUT", 4: "MUSKETEER", 5: "WARLOCK"}
ATTACK_LABELS = {0: "NONE", 1: "MELEE", 2: "MAGIC", 3: "RANGE", 4: "HEAL"}
GENDER_LABELS = {0: "NONE", 1: "MALE", 2: "FEMALE"}
CHAR_TYPE_LABELS = {0: "NORMAL", 1: "RECRUIT", 2: "COLLECT"}
EXPECTED_TABLE_COUNTS = {
    "cCharacterBasicTable": 75,
    "cCharacterResourceTable": 75,
    "cCharacterExpTable": 80,
    "cCharacterLevelTable": 150,
    "cCharacterBasicStatus": 60,
    "cCharacterPromotionTable": 6,
    "cCharacterInitialTable": 5,
    "cCharacterCreationTable": 12,
    "cCharacterPoseTable": 222,
    "cCharacterAwakeningAddStatTable": 30,
    "cStanceBasicTable": 311,
    "cStanceResourceTable": 77,
    "cSkillBasicTable": 4075,
    "cSkillLevelTable": 21732,
    "cSkillResourceTable": 41,
    "cSkillAbilityValueTable": 31468,
    "cSkillAbilityTable": 716,
    "cBuffDebuffIconResourceTable": 102,
    "cSkillUpgradeTable": 60,
    "cHeroCollectionTable": 71,
}
EXPECTED_ASSET_PAIRS = 22062
EXPECTED_TLV_COUNTS = {
    "CHARACTER_NAME_": 164,
    "CHARACTER_DESC_": 162,
    "STANCE_NAME_": 186,
    "STANCE_DESC_": 251,
    "SKILL_NAME_": 979,
    "SKILL_DESC_": 1366,
    "SKILL_HUD_": 309,
    "PERSUATION_": 3539,
    "UI_CHARACTER_TYPE_": 3,
    "JOB_NAME_": 5,
    "UI_HERO_COLLECTION_": 50,
}
# Set by ``--allow-content-drift`` (updater builds): keep parsing with counts
# read from the binary headers so new hero/skill rows and localization keys can
# flow through.  Structural/join checks still run and raise on real failures.
ALLOW_CONTENT_DRIFT = False


# ---------------------------------------------------------------------------
# Binary primitives
# ---------------------------------------------------------------------------

def u32(raw: bytes, p: int) -> int:
    return struct.unpack_from("<I", raw, p)[0]


def read_r7(raw: bytes, p: int):
    """BinaryWriter 7-bit-length-prefixed UTF-8 string."""
    n = 0
    shift = 0
    while True:
        b = raw[p]
        p += 1
        n |= (b & 0x7F) << shift
        if not (b & 0x80):
            break
        shift += 7
        if shift > 28:
            raise ValueError(f"invalid 7-bit string length at {p}")
    return raw[p:p + n].decode("utf-8", "replace"), p + n


def read_val(raw: bytes, p: int, fmt: str):
    vals = struct.unpack_from(fmt, raw, p)
    return (vals[0] if len(vals) == 1 else list(vals)), p + struct.calcsize(fmt)


def expect_count(raw: bytes, p: int, name: str, table_offsets: dict) -> int:
    n = u32(raw, p)
    expected = EXPECTED_TABLE_COUNTS.get(name)
    if n > 5_000_000:
        raise ValueError(f"{name}: implausible count {n} at {p}; layout changed or misaligned")
    if expected is not None and n != expected and not ALLOW_CONTENT_DRIFT:
        raise ValueError(f"{name}: count {n} at {p}, expected {expected}; layout changed or misaligned")
    table_offsets[name] = {"header_offset": p, "count": n}
    return n


def expect_value(raw: bytes, p: int, value: int, label: str):
    got = u32(raw, p)
    if got != value:
        raise ValueError(f"{label}: got {got} at {p}, expected {value}")


# ---------------------------------------------------------------------------
# TLV localization
# ---------------------------------------------------------------------------

def read_varint(raw: bytes, pos: int):
    value = 0
    shift = 0
    while True:
        if pos >= len(raw):
            return None, None
        b = raw[pos]
        pos += 1
        value |= (b & 0x7F) << shift
        shift += 7
        if not (b & 0x80):
            return value, pos
        if shift > 35:
            return None, None


def clean_text(s: str) -> str:
    return s.replace("\xa0", " ").replace("\u200b", "").strip()


def parse_tlv(raw: bytes, limit: int) -> dict:
    """Parse TLV records using the binary key-length byte before each key.

    A text regex can consume the first locale string-length byte when that
    byte is printable ASCII (for example 90 = 'Z'), which skipped valid keys.
    Read the key length from the byte before the prefix instead, validate the
    key bytes, then read the 9 varint-length-prefixed locale strings.
    """
    best = {}
    prefixes = tuple(
        p.encode("ascii") for p in sorted(TLV_PREFIXES, key=len, reverse=True)
    )
    for prefix in prefixes:
        start = 0
        while True:
            off = raw.find(prefix, start, limit)
            if off < 0:
                break
            start = off + 1
            if off < 1:
                continue
            klen = raw[off - 1]
            if klen <= len(prefix) or off + klen > limit:
                continue
            kb = raw[off:off + klen]
            if not kb.startswith(prefix) or not TLV_KEY_RE.fullmatch(kb):
                continue
            key = kb.decode("ascii")
            if key in best:
                continue
            pos = off + klen
            vals = []
            ok = True
            for _ in range(9):
                ln, np = read_varint(raw, pos)
                if ln is None or ln < 0 or ln > 4000 or np + ln > len(raw):
                    ok = False
                    break
                try:
                    s = raw[np:np + ln].decode("utf-8")
                except UnicodeDecodeError:
                    ok = False
                    break
                if any(ord(ch) < 9 for ch in s):
                    ok = False
                    break
                vals.append(s)
                pos = np + ln
            if ok and len(vals) == 9:
                best[key] = vals
    return best


def en_value(tlv: dict, key: str) -> str:
    vals = tlv.get(key)
    if not vals:
        return ""
    for idx in LOCALE_PRIORITY:
        if idx < len(vals) and vals[idx]:
            return clean_text(vals[idx])
    return ""


# ---------------------------------------------------------------------------
# Asset catalog
# ---------------------------------------------------------------------------

def parse_asset_catalog(raw: bytes):
    anchor = raw.find(b"UI_ICON_CHARACTER_COVER_01")
    if anchor < 0 or raw[anchor - 1] != len(b"UI_ICON_CHARACTER_COVER_01"):
        raise ValueError("asset catalog anchor UI_ICON_CHARACTER_COVER_01 not found")
    p = anchor - 1
    start = p
    pairs = []
    while p < len(raw):
        try:
            a, p1 = read_r7(raw, p)
            b, p2 = read_r7(raw, p1)
        except Exception:
            break
        if not ASSET_TOKEN_RE.fullmatch(a.encode("utf-8", "replace")) or not ASSET_TOKEN_RE.fullmatch(b.encode("utf-8", "replace")):
            break
        pairs.append((a, b))
        p = p2
    if len(pairs) != EXPECTED_ASSET_PAIRS and not ALLOW_CONTENT_DRIFT:
        raise ValueError(f"asset catalog: walked {len(pairs)} pairs, expected {EXPECTED_ASSET_PAIRS}")
    index = {}
    for a, b in pairs:
        index.setdefault(a, b)
    return {"start": start, "end": p, "count": len(pairs), "pairs": pairs, "index": index}


# ---------------------------------------------------------------------------
# Packed cJsonTable parsers
# ---------------------------------------------------------------------------

def parse_character_basic(raw: bytes, search_from: int):
    pos = raw.find(b"CV_NAME_", search_from)
    while pos != -1:
        start = pos - 29
        if start >= 4:
            hdr = start - 4
            n = u32(raw, hdr)
            if 1 <= n <= 500:
                try:
                    recs = []
                    p = start
                    for _ in range(n):
                        r, p = parse_basic_record(raw, p)
                        recs.append(r)
                    if (
                        all(r["CHARACTER_CODE"] for r in recs)
                        and all(all(32 <= ord(ch) < 127 for ch in r["CHARACTER_CODE"]) for r in recs)
                        and u32(raw, p) == n
                    ):
                        return hdr, n, recs, p
                except Exception:
                    pass
        pos = raw.find(b"CV_NAME_", pos + 1)
    raise ValueError("cCharacterBasicTable not found")


def parse_basic_record(raw: bytes, p: int):
    r = {"source_offset": p}
    r["CHARACTER_INDEX"] = struct.unpack_from("<q", raw, p)[0]; p += 8
    r["CHARACTER_VIEW_TYPE"] = struct.unpack_from("<i", raw, p)[0]; p += 4
    r["CLO_COSTUME_INDEX"] = struct.unpack_from("<q", raw, p)[0]; p += 8
    r["WPN_COSTUME_INDEX"] = struct.unpack_from("<q", raw, p)[0]; p += 8
    r["VC_NAME"], p = read_r7(raw, p)
    r["CHARACTER_CODE"], p = read_r7(raw, p)
    r["CHARACTER_NAME_STRKEY"], p = read_r7(raw, p)
    r["JOB_TYPE"] = struct.unpack_from("<i", raw, p)[0]; p += 4
    r["ATTACK_TYPE"] = struct.unpack_from("<i", raw, p)[0]; p += 4
    r["GENDER_TYPE"] = struct.unpack_from("<i", raw, p)[0]; p += 4
    r["CHARACTER_TYPE"] = struct.unpack_from("<b", raw, p)[0]; p += 1
    r["CREATE_LV"] = struct.unpack_from("<i", raw, p)[0]; p += 4
    r["ACQUIRED_FAMILY_EXP"] = struct.unpack_from("<q", raw, p)[0]; p += 8
    r["STANCE_INDEX01"] = struct.unpack_from("<q", raw, p)[0]; p += 8
    r["STANCE_INDEX02"] = struct.unpack_from("<q", raw, p)[0]; p += 8
    r["COLLISION_HIGH"] = struct.unpack_from("<f", raw, p)[0]; p += 4
    r["COLLISION_CIRCLE"] = struct.unpack_from("<f", raw, p)[0]; p += 4
    r["CHARACTER_DESC_STRKEY"], p = read_r7(raw, p)
    r["SIGHT_RANGE"] = struct.unpack_from("<f", raw, p)[0]; p += 4
    r["ADD_SIGHT_RANGE"] = struct.unpack_from("<f", raw, p)[0]; p += 4
    r["KEY_WORD_01"], r["KEY_WORD_02"], r["KEY_WORD_03"], r["KEY_WORD_04"] = raw[p:p + 4]; p += 4
    r["REGION_KEYWORD"], p = read_r7(raw, p)
    r["SPECIALTY_KEYWORD"], p = read_r7(raw, p)
    r["JOB_KEYWORD"], p = read_r7(raw, p)
    r["CITY_TYPE"] = struct.unpack_from("<i", raw, p)[0]; p += 4
    r["REQUIRE_CHARACTER_PIECE_INDEX"] = struct.unpack_from("<q", raw, p)[0]; p += 8
    r["REQUIRE_MASTER_CHARACTER_PIECE_INDEX"] = struct.unpack_from("<q", raw, p)[0]; p += 8
    r["AWAKENING_CHARACTER_PIECE_CHANGE_COUNT"] = struct.unpack_from("<q", raw, p)[0]; p += 8
    r["_end"] = p
    return r, p


def parse_character_resources(raw: bytes, p: int, table_offsets: dict):
    hdr = p
    n = expect_count(raw, p, "cCharacterResourceTable", table_offsets); p += 4
    recs = []
    for _ in range(n):
        r = {"source_offset": p}
        r["CHARACTER_INDEX"] = struct.unpack_from("<q", raw, p)[0]; p += 8
        for key in ("SELF_HIT_EFFECT_ASSETKEY", "JOB_ICON_ASSETKEY", "ICON_ASSETKEY",
                    "IMAGE_ASSETKEY", "GACHA_MAP_ASSETKEY", "APPEAR_CUTSCENE_ASSETKEY"):
            r[key], p = read_r7(raw, p)
        r["PERSUASION_CUTSCENE_STANCE_INDEX"] = struct.unpack_from("<q", raw, p)[0]; p += 8
        r["PERSUASION_CUTSCENE_SKILL_INDEX"] = struct.unpack_from("<q", raw, p)[0]; p += 8
        for key in ("CV_VOICE_01", "CV_VOICE_02", "CV_VOICE_03", "CV_VOICE_04"):
            r[key], p = read_r7(raw, p)
        r["POS_3D_X"], r["POS_3D_Y"], r["POS_3D_Z"] = struct.unpack_from("<fff", raw, p); p += 12
        r["_end"] = p
        recs.append(r)
    table_offsets["cCharacterResourceTable"].update({"header_offset": hdr, "end_offset": p})
    return recs, p


def parse_character_exp(raw: bytes, p: int, table_offsets: dict):
    hdr = p
    n = expect_count(raw, p, "cCharacterExpTable", table_offsets); p += 4
    recs = []
    for _ in range(n):
        r = {"source_offset": p}
        r["CHARACTER_LEVEL_INDEX"] = struct.unpack_from("<i", raw, p)[0]; p += 4
        r["CHARACTER_LEVEL"] = struct.unpack_from("<i", raw, p)[0]; p += 4
        r["CHARACTER_EXP"] = struct.unpack_from("<q", raw, p)[0]; p += 8
        r["CHARACTER_DIE_EXP"] = struct.unpack_from("<q", raw, p)[0]; p += 8
        r["CHARACTER_RESTORE_VIS"] = struct.unpack_from("<q", raw, p)[0]; p += 8
        r["CHARACTER_RESTORE_FESO"] = struct.unpack_from("<q", raw, p)[0]; p += 8
        r["TIER_STRKEY"], p = read_r7(raw, p)
        r["TIER_TYPE"] = raw[p]; p += 1
        r["TIER_LEVEL"] = struct.unpack_from("<i", raw, p)[0]; p += 4
        r["FAMILY_EXP"] = struct.unpack_from("<i", raw, p)[0]; p += 4
        r["CHECK_AWAKENING_ADD_STAT_OPEN"] = raw[p]; p += 1
        r["_end"] = p
        recs.append(r)
    table_offsets["cCharacterExpTable"].update({"header_offset": hdr, "end_offset": p})
    return recs, p


def parse_character_levels(raw: bytes, p: int, table_offsets: dict):
    hdr = p
    n = expect_count(raw, p, "cCharacterLevelTable", table_offsets); p += 4
    recs = []
    for _ in range(n):
        r = {"source_offset": p}
        r["CHARACTER_INDEX"] = struct.unpack_from("<q", raw, p)[0]; p += 8
        r["TIER_TYPE"] = raw[p]; p += 1
        for f in ("ATK", "DEF", "HIT", "EVA", "CRI", "CRI_RES", "HP_REGEN", "SP_REGEN", "MHP", "MSP"):
            r[f] = struct.unpack_from("<i", raw, p)[0]; p += 4
        for f in ("ATK", "DEF", "HIT", "EVA", "CRI", "CRI_RES", "HP_REGEN", "SP_REGEN", "MHP", "MSP"):
            r["LEVELUP_" + f] = struct.unpack_from("<i", raw, p)[0]; p += 4
        for f in ("CHARACTER_STANCE_01_INDEX", "AWAKENING_STANCE_01_ADD_OPTION_INDEX",
                  "CHARACTER_STANCE_02_INDEX", "AWAKENING_STANCE_02_ADD_OPTION_INDEX"):
            r[f] = struct.unpack_from("<q", raw, p)[0]; p += 8
        r["_end"] = p
        recs.append(r)
    table_offsets["cCharacterLevelTable"].update({"header_offset": hdr, "end_offset": p})
    return recs, p


def parse_basic_status(raw: bytes, p: int, table_offsets: dict):
    hdr = p
    n = expect_count(raw, p, "cCharacterBasicStatus", table_offsets); p += 4
    recs = []
    for _ in range(n):
        r = {"source_offset": p}
        for f in ("CHARACTER_INDEX", "SKILL_INDEX_KEY", "STANCE_INDEX"):
            r[f] = struct.unpack_from("<q", raw, p)[0]; p += 8
        for f in ("BASIC_ATK", "BASIC_DEF", "BASIC_ATKRANGE", "BASIC_SUPPORTABILITY", "BASIC_ENEMYCCABILITY"):
            r[f] = struct.unpack_from("<i", raw, p)[0]; p += 4
        r["_end"] = p
        recs.append(r)
    table_offsets["cCharacterBasicStatus"].update({"header_offset": hdr, "end_offset": p})
    return recs, p


def parse_promotion(raw: bytes, p: int, table_offsets: dict):
    hdr = p
    n = expect_count(raw, p, "cCharacterPromotionTable", table_offsets); p += 4
    recs = []
    for _ in range(n):
        r = {"source_offset": p}
        r["TIER_TYPE"] = struct.unpack_from("<b", raw, p)[0]; p += 1
        r["CHARACTER_TYPE"] = struct.unpack_from("<b", raw, p)[0]; p += 1
        r["MAX_LEVEL"] = struct.unpack_from("<i", raw, p)[0]; p += 4
        r["REQUIRE_ITEM_INDEX_01_01"] = struct.unpack_from("<q", raw, p)[0]; p += 8
        r["REQUIRE_ITEM_INDEX_01_02"] = struct.unpack_from("<q", raw, p)[0]; p += 8
        r["REQUIRE_ITEM_COUNT_01"] = struct.unpack_from("<i", raw, p)[0]; p += 4
        r["REQUIRE_ITEM_INDEX_02_01"] = struct.unpack_from("<q", raw, p)[0]; p += 8
        r["REQUIRE_ITEM_INDEX_02_02"] = struct.unpack_from("<q", raw, p)[0]; p += 8
        r["REQUIRE_ITEM_COUNT_02"] = struct.unpack_from("<i", raw, p)[0]; p += 4
        r["REQUIRE_CHARACTER_PIECE_VALUE"] = struct.unpack_from("<i", raw, p)[0]; p += 4
        r["MONEY_TYPE"] = struct.unpack_from("<h", raw, p)[0]; p += 2
        r["REQUIRE_MONEY"] = struct.unpack_from("<q", raw, p)[0]; p += 8
        r["ACQUIRED_FAMILY_EXP"] = struct.unpack_from("<q", raw, p)[0]; p += 8
        r["AWAKENING_ADD_STAT_NEED_LEVEL"] = struct.unpack_from("<i", raw, p)[0]; p += 4
        r["AWAKENING_ADD_STAT_GROUP"] = struct.unpack_from("<i", raw, p)[0]; p += 4
        r["AWAKENING_ADD_STAT_LEVEL"] = struct.unpack_from("<i", raw, p)[0]; p += 4
        r["_end"] = p
        recs.append(r)
    table_offsets["cCharacterPromotionTable"].update({"header_offset": hdr, "end_offset": p})
    return recs, p


def parse_initial(raw: bytes, p: int, table_offsets: dict):
    hdr = p
    n = expect_count(raw, p, "cCharacterInitialTable", table_offsets); p += 4
    indexes = [struct.unpack_from("<q", raw, p + i * 8)[0] for i in range(n)]
    p += n * 8
    table_offsets["cCharacterInitialTable"].update({"header_offset": hdr, "end_offset": p})
    return indexes, p


def parse_creation(raw: bytes, p: int, table_offsets: dict):
    hdr = p
    n = expect_count(raw, p, "cCharacterCreationTable", table_offsets); p += 4
    recs = []
    for _ in range(n):
        vals = struct.unpack_from("<10q", raw, p); p += 80
        recs.append({"source_offset": p - 80, "CREATION_INDEX": vals[0], "ITEMS": list(vals[1:])})
    table_offsets["cCharacterCreationTable"].update({"header_offset": hdr, "end_offset": p})
    return recs, p


def parse_poses(raw: bytes, p: int, table_offsets: dict):
    hdr = p
    n = expect_count(raw, p, "cCharacterPoseTable", table_offsets); p += 4
    recs = []
    for _ in range(n):
        r = {"source_offset": p}
        r["POSE_INDEX"] = struct.unpack_from("<q", raw, p)[0]; p += 8
        r["CHARACTER_INDEX"] = struct.unpack_from("<q", raw, p)[0]; p += 8
        r["POSE_PURCHASE_ABLE"] = bool(raw[p]); p += 1
        r["POSE_CODE"] = struct.unpack_from("<i", raw, p)[0]; p += 4
        r["POSE_ICON_ASSETKEY"], p = read_r7(raw, p)
        r["_end"] = p
        recs.append(r)
    table_offsets["cCharacterPoseTable"].update({"header_offset": hdr, "end_offset": p})
    return recs, p


def parse_awakening(raw: bytes, p: int, table_offsets: dict):
    hdr = p
    n = expect_count(raw, p, "cCharacterAwakeningAddStatTable", table_offsets); p += 4
    recs = []
    for _ in range(n):
        vals = struct.unpack_from("<42i", raw, p)
        r = {
            "source_offset": p,
            "AWAKENING_ADD_STAT_GROUP": vals[0],
            "AWAKENING_ADD_STATES_LEVEL": vals[2],
            "ATK": vals[3], "DEF": vals[4], "MHP": vals[5], "MSP": vals[6],
            "HP_REGEN": vals[7], "SP_REGEN": vals[8], "HIT": vals[9],
            "EVA": vals[10], "CRI": vals[11], "CRI_RES": vals[12],
            "ADD_STAT_PRICE_ITEM_INDEX": vals[13], "ADD_STAT_PRICE_VALUE": vals[14],
            "NEED_CHARACTER_CARD_VALUE": vals[15], "NEED_CHARACTER_PIECE_VALUE": vals[16],
            "NEED_ITEMS": [],
        }
        base = 17
        for slot in range(1, 6):
            r["NEED_ITEMS"].append({
                "slot": slot,
                "NEED_ITEM_INDEX_01": vals[base],
                "NEED_ITEM_INDEX_02": vals[base + 1],
                "NEED_ITEM_VALUE": vals[base + 2],
            })
            base += 5
        recs.append(r)
        p += 168
    table_offsets["cCharacterAwakeningAddStatTable"].update({"header_offset": hdr, "end_offset": p})
    return recs, p


def parse_stances(raw: bytes, p: int, table_offsets: dict):
    hdr = p
    n = expect_count(raw, p, "cStanceBasicTable", table_offsets); p += 4
    recs = []
    for _ in range(n):
        r = {"source_offset": p}
        r["STANCE_INDEX"] = struct.unpack_from("<q", raw, p)[0]; p += 8
        r["STANCE_CODE"], p = read_r7(raw, p)
        r["STANCE_NAME_STRKEY"], p = read_r7(raw, p)
        r["HUD_INFO_Y"] = struct.unpack_from("<f", raw, p)[0]; p += 4
        r["STANCE_USE_TYPE"], p = read_r7(raw, p)
        r["KNOCKBACK_GETUP_TIME"], r["NORMAL_FIRE_TIME_01"], r["NORMAL_FIRE_TIME_02"], r["NORMAL_FIRE_TIME_03"] = struct.unpack_from("<iiii", raw, p); p += 16
        r["GET_TIER_LEVEL"] = struct.unpack_from("<i", raw, p)[0]; p += 4
        r["GET_ITEM_INDEX_01"] = struct.unpack_from("<q", raw, p)[0]; p += 8
        r["GET_ITEM_INDEX_02"] = struct.unpack_from("<q", raw, p)[0]; p += 8
        r["COOL_TIME"] = struct.unpack_from("<i", raw, p)[0]; p += 4
        r["COMBO_COUNT_01"], r["COMBO_COUNT_02"], r["COMBO_COUNT_03"] = struct.unpack_from("<iii", raw, p); p += 12
        r["SKILL_INDEX"] = struct.unpack_from("<q", raw, p)[0]; p += 8
        r["ATTACK_RANGE"], r["ASPD"], r["MSPD"] = struct.unpack_from("<fff", raw, p); p += 12
        r["PASSIVE_SKILL_INDEX"] = struct.unpack_from("<q", raw, p)[0]; p += 8
        for i in range(1, 6):
            r[f"SKILL_INDEX_0{i}"] = struct.unpack_from("<q", raw, p)[0]; p += 8
            r[f"SKILL_INIT_LEVEL_0{i}"] = struct.unpack_from("<i", raw, p)[0]; p += 4
        r["STANCE_DESC_STRKEY"], p = read_r7(raw, p)
        r["_end"] = p
        recs.append(r)
    table_offsets["cStanceBasicTable"].update({"header_offset": hdr, "end_offset": p})
    return recs, p


def parse_stance_resources(raw: bytes, p: int, table_offsets: dict):
    hdr = p
    n = expect_count(raw, p, "cStanceResourceTable", table_offsets); p += 4
    recs = []
    for _ in range(n):
        r = {"source_offset": p}
        r["STANCE_INDEX"] = struct.unpack_from("<q", raw, p)[0]; p += 8
        for key in ("STANCE_ICON_ASSETKEY", "AUTO_ATTACK_ASSETKEY", "WALK_ANI_ASSETKEY",
                    "RUN_ANI_ASSETKEY", "SPURT_ANI_ASSETKEY", "KNOCK_ANI_ASSETKEY",
                    "INGAMEIDLE_ANI_ASSETKEY"):
            r[key], p = read_r7(raw, p)
        r["_end"] = p
        recs.append(r)
    table_offsets["cStanceResourceTable"].update({"header_offset": hdr, "end_offset": p})
    return recs, p


def parse_skill_basic(raw: bytes, p: int, table_offsets: dict):
    hdr = p
    n = expect_count(raw, p, "cSkillBasicTable", table_offsets); p += 4
    recs = []
    for _ in range(n):
        r = {"source_offset": p}
        r["SKILL_INDEX"] = struct.unpack_from("<q", raw, p)[0]; p += 8
        r["SKILL_CODE"], p = read_r7(raw, p)
        r["CHARACTER_CODE"], p = read_r7(raw, p)
        r["SKILL_NAME_STRKEY"], p = read_r7(raw, p)
        r["SKILL_ATTACK_TYPE"] = raw[p]; p += 1
        r["SKILL_USE_TYPE"] = raw[p]; p += 1
        r["TARGET_OBJECT_TYPE"] = raw[p]; p += 1
        r["SKILL_USE_TARGET_TYPE"] = raw[p]; p += 1
        r["SKILL_DASH_TYPE"] = raw[p]; p += 1
        r["CONDITION_OPERATOR"] = struct.unpack_from("<i", raw, p)[0]; p += 4
        r["TARGET_ORDER_CONDITION_01"] = struct.unpack_from("<i", raw, p)[0]; p += 4
        r["TARGET_ORDER_VALUE_01"] = struct.unpack_from("<i", raw, p)[0]; p += 4
        r["TARGET_ORDER_CONDITION_02"] = struct.unpack_from("<i", raw, p)[0]; p += 4
        r["TARGET_ORDER_VALUE_02"] = struct.unpack_from("<i", raw, p)[0]; p += 4
        r["COMBO_COUNT_LIST"], p = read_r7(raw, p)
        r["COMBO_MAX_COUNT_DESC"] = struct.unpack_from("<i", raw, p)[0]; p += 4
        r["COMBO_HIT_TYPE"], p = read_r7(raw, p)
        r["COMBO_FX_TYPE"], p = read_r7(raw, p)
        r["CASTING_CANCEL_TYPE"] = struct.unpack_from("<i", raw, p)[0]; p += 4
        r["CASTING_TYPE"] = struct.unpack_from("<i", raw, p)[0]; p += 4
        r["COOL_TIME"] = struct.unpack_from("<i", raw, p)[0]; p += 4
        r["CAST_FIRE_TIME"], p = read_r7(raw, p)
        r["ANI_TOTAL_TIME"] = struct.unpack_from("<i", raw, p)[0]; p += 4
        r["SKILL_HIT_TYPE"] = struct.unpack_from("<i", raw, p)[0]; p += 4
        r["SKILL_DESC_STRKEY"], p = read_r7(raw, p)
        r["SKILL_USE_UI"] = struct.unpack_from("<i", raw, p)[0]; p += 4
        r["_end"] = p
        recs.append(r)
    table_offsets["cSkillBasicTable"].update({"header_offset": hdr, "end_offset": p})
    return recs, p


def parse_skill_levels(raw: bytes, p: int, table_offsets: dict):
    hdr = p
    n = expect_count(raw, p, "cSkillLevelTable", table_offsets); p += 4
    recs = []
    for _ in range(n):
        r = {"source_offset": p}
        r["SKILL_INDEX"] = struct.unpack_from("<q", raw, p)[0]; p += 8
        r["SKILL_LEVEL_INDEX"] = struct.unpack_from("<q", raw, p)[0]; p += 8
        r["REQUIRE_CHARACTER_LEVEL"] = struct.unpack_from("<q", raw, p)[0]; p += 8
        r["AGGRO_VALUE"] = struct.unpack_from("<f", raw, p)[0]; p += 4
        r["SKILL_USE_DISTANCE"] = struct.unpack_from("<f", raw, p)[0]; p += 4
        r["SKILL_USE_POSITION_DISTANCE"] = struct.unpack_from("<f", raw, p)[0]; p += 4
        r["SKILL_USE_POSITION_ANGLE"] = struct.unpack_from("<f", raw, p)[0]; p += 4
        r["SKILL_DASH_DISTANCE"] = struct.unpack_from("<q", raw, p)[0]; p += 8
        r["SKILL_DASH_SPEED"] = struct.unpack_from("<q", raw, p)[0]; p += 8
        r["TARGET_PATTERN_TYPE"] = raw[p]; p += 1
        r["SKILL_LENGTH"] = struct.unpack_from("<f", raw, p)[0]; p += 4
        r["SKILL_WIDTH"] = struct.unpack_from("<f", raw, p)[0]; p += 4
        r["SKILL_TARGET_COUNT"] = struct.unpack_from("<i", raw, p)[0]; p += 4
        r["SPEND_SP"] = struct.unpack_from("<i", raw, p)[0]; p += 4
        for nslot in range(1, 6):
            r[f"SKILL_ABILITYVALUE_INDEX_{nslot:02d}"] = struct.unpack_from("<q", raw, p)[0]; p += 8
        r["ARTIFACT_DESC_INDEX"] = struct.unpack_from("<q", raw, p)[0]; p += 8
        r["SKILL_DESC_STRKEY_01"], p = read_r7(raw, p)
        r["_end"] = p
        recs.append(r)
    table_offsets["cSkillLevelTable"].update({"header_offset": hdr, "end_offset": p})
    return recs, p


def parse_skill_resources(raw: bytes, p: int, table_offsets: dict):
    hdr = p
    n = expect_count(raw, p, "cSkillResourceTable", table_offsets); p += 4
    recs = []
    for _ in range(n):
        r = {"source_offset": p}
        r["SKILL_INDEX"] = struct.unpack_from("<q", raw, p)[0]; p += 8
        for key in ("SKILL_ICON_ASSETKEY", "SKILL_START_SOUND_ASSETKEY",
                    "SKILL_USE_SOUND_ASSETKEY", "ANI_ASSETKEY"):
            r[key], p = read_r7(raw, p)
        r["_end"] = p
        recs.append(r)
    table_offsets["cSkillResourceTable"].update({"header_offset": hdr, "end_offset": p})
    return recs, p


def parse_ability_values(raw: bytes, p: int, table_offsets: dict):
    hdr = p
    n = expect_count(raw, p, "cSkillAbilityValueTable", table_offsets); p += 4
    recs = []
    for _ in range(n):
        r = {"source_offset": p}
        r["SKILL_ABILITYVALUE_INDEX"] = struct.unpack_from("<q", raw, p)[0]; p += 8
        r["KILL_COUNT"] = struct.unpack_from("<q", raw, p)[0]; p += 8
        r["CONDITION_OPERATOR"] = struct.unpack_from("<i", raw, p)[0]; p += 4
        r["SKILL_OPERATION_CONDITION_01"] = raw[p]; p += 1
        r["SKILL_OPERATION_VALUE_01"] = struct.unpack_from("<q", raw, p)[0]; p += 8
        r["SKILL_OPERATION_CONDITION_02"] = raw[p]; p += 1
        r["SKILL_OPERATION_VALUE_02"] = struct.unpack_from("<q", raw, p)[0]; p += 8
        r["SKILL_TARGET_TYPE"] = raw[p]; p += 1
        r["COMBO_FIRE_NUM"], p = read_r7(raw, p)
        r["BUFF_FLAG"] = struct.unpack_from("<q", raw, p)[0]; p += 8
        r["ABILITY_HIT_TYPE"] = raw[p]; p += 1
        r["ABILITY_HIT_VALUE"] = struct.unpack_from("<i", raw, p)[0]; p += 4
        r["SKILL_ABILITY_INDEX"] = struct.unpack_from("<q", raw, p)[0]; p += 8
        for nslot in range(1, 6):
            r[f"ABILITY_TYPE_VALUE_{nslot:02d}"] = struct.unpack_from("<q", raw, p)[0]; p += 8
        r["PVE_FDMG_FACTER"] = struct.unpack_from("<q", raw, p)[0]; p += 8
        r["PVP_FDMG_FACTER"] = struct.unpack_from("<q", raw, p)[0]; p += 8
        r["PVO_FDMG"] = struct.unpack_from("<q", raw, p)[0]; p += 8
        r["FORM_TYPE"] = raw[p]; p += 1
        r["SKILL_DESC_STRKEY"], p = read_r7(raw, p)
        r["_end"] = p
        recs.append(r)
    table_offsets["cSkillAbilityValueTable"].update({"header_offset": hdr, "end_offset": p})
    return recs, p


def parse_abilities(raw: bytes, p: int, table_offsets: dict):
    hdr = p
    n = expect_count(raw, p, "cSkillAbilityTable", table_offsets); p += 4
    recs = []
    for _ in range(n):
        r = {"source_offset": p}
        r["SKILL_ABILITY_INDEX"] = struct.unpack_from("<q", raw, p)[0]; p += 8
        r["ABILITY_CODE"], p = read_r7(raw, p)
        r["ABILITY_RANGE_TYPE"] = raw[p]; p += 1
        r["ABILITY_BUFF_TYPE"] = raw[p]; p += 1
        r["ABILITY_OVERLAP_STACK_TYPE"] = raw[p]; p += 1
        r["ABILITY_OVERLAP_PRIORITY"] = struct.unpack_from("<i", raw, p)[0]; p += 4
        r["SKILL_BUFF_GROUP"] = struct.unpack_from("<i", raw, p)[0]; p += 4
        r["ABILITY_STACK_COUNT"] = struct.unpack_from("<i", raw, p)[0]; p += 4
        r["ABILITY_ICON_GROUP"] = struct.unpack_from("<i", raw, p)[0]; p += 4
        r["ABILITY_GROUP_TYPE"] = struct.unpack_from("<i", raw, p)[0]; p += 4
        r["ABILITY_TYPE"] = struct.unpack_from("<h", raw, p)[0]; p += 2
        r["ABILITY_SUB_TYPE"] = raw[p]; p += 1
        r["ABILITY_CALCULATION_TYPE"] = raw[p]; p += 1
        r["HUD_NAME_STRKEY"], p = read_r7(raw, p)
        r["_end"] = p
        recs.append(r)
    table_offsets["cSkillAbilityTable"].update({"header_offset": hdr, "end_offset": p})
    return recs, p


def parse_buff_icons(raw: bytes, p: int, table_offsets: dict):
    hdr = p
    n = expect_count(raw, p, "cBuffDebuffIconResourceTable", table_offsets); p += 4
    recs = []
    for _ in range(n):
        r = {"source_offset": p}
        r["ABILITY_ICON_GROUP_INDEX"] = struct.unpack_from("<q", raw, p)[0]; p += 8
        r["BUFFDEBUFF_ICON_ASSETKEY"], p = read_r7(raw, p)
        r["_end"] = p
        recs.append(r)
    table_offsets["cBuffDebuffIconResourceTable"].update({"header_offset": hdr, "end_offset": p})
    return recs, p


def parse_skill_upgrades(raw: bytes, p: int, table_offsets: dict):
    hdr = p
    n = expect_count(raw, p, "cSkillUpgradeTable", table_offsets); p += 4
    recs = []
    for _ in range(n):
        r = {"source_offset": p}
        r["SKILL_LEVEL_INDEX"] = struct.unpack_from("<q", raw, p)[0]; p += 8
        r["REQUIRE_CHARACTER_LEVEL"] = struct.unpack_from("<q", raw, p)[0]; p += 8
        for slot in (1, 2, 3):
            r[f"REQUIRE_ITEM_INDEX_{slot:02d}_01"] = struct.unpack_from("<q", raw, p)[0]; p += 8
            r[f"REQUIRE_ITEM_INDEX_{slot:02d}_02"] = struct.unpack_from("<q", raw, p)[0]; p += 8
            r[f"REQUIRE_ITEM_COUNT_{slot:02d}"] = struct.unpack_from("<i", raw, p)[0]; p += 4
        r["MONEY_TYPE"] = struct.unpack_from("<h", raw, p)[0]; p += 2
        r["REQUIRE_MONEY"] = struct.unpack_from("<q", raw, p)[0]; p += 8
        r["REQUIRE_CHARACTER_PIECE_VALUE"] = struct.unpack_from("<q", raw, p)[0]; p += 8
        r["_end"] = p
        recs.append(r)
    table_offsets["cSkillUpgradeTable"].update({"header_offset": hdr, "end_offset": p})
    return recs, p


def parse_hero_collection(raw: bytes, search_from: int, table_offsets: dict):
    sig = struct.pack("<qqi", 11111, 1000100100, 1)
    pos = raw.find(sig, search_from)
    while pos != -1:
        hdr = pos - 4
        n = u32(raw, hdr)
        if 1 <= n <= 500:
            try:
                p = pos
                recs = []
                for _ in range(n):
                    r = {"source_offset": p}
                    r["HERO_COLLECTION_INDEX"] = struct.unpack_from("<q", raw, p)[0]; p += 8
                    r["HERO_INDEX"] = struct.unpack_from("<q", raw, p)[0]; p += 8
                    r["HERO_SEQUENCE"] = struct.unpack_from("<i", raw, p)[0]; p += 4
                    r["ABILITY_TYPE"] = struct.unpack_from("<h", raw, p)[0]; p += 2
                    r["ABILITY_VALUE"] = struct.unpack_from("<q", raw, p)[0]; p += 8
                    r["HERO_COLLECTION_SOURCE_STRKEY"], p = read_r7(raw, p)
                    r["_end"] = p
                    recs.append(r)
                if (
                    n > 0
                    and (ALLOW_CONTENT_DRIFT or n == EXPECTED_TABLE_COUNTS["cHeroCollectionTable"])
                    and all((not r["HERO_COLLECTION_SOURCE_STRKEY"]) or r["HERO_COLLECTION_SOURCE_STRKEY"].startswith("UI_HERO_COLLECTION_") for r in recs)
                ):
                    table_offsets["cHeroCollectionTable"] = {"header_offset": hdr, "count": n, "end_offset": p}
                    return recs, p
            except Exception:
                pass
        pos = raw.find(sig, pos + 1)
    raise ValueError("cHeroCollectionTable not found")


# ---------------------------------------------------------------------------
# Build helpers
# ---------------------------------------------------------------------------

def parse_all_tables(raw: bytes):
    table_offsets = {}
    catalog = parse_asset_catalog(raw)
    tlv = parse_tlv(raw, catalog["start"])

    tlv_counts = Counter()
    for key in tlv:
        for prefix in sorted(TLV_PREFIXES, key=len, reverse=True):
            if key.startswith(prefix):
                tlv_counts[prefix] += 1
                break
    if not ALLOW_CONTENT_DRIFT:
        for prefix, expected in EXPECTED_TLV_COUNTS.items():
            if tlv_counts.get(prefix, 0) != expected:
                raise ValueError(f"TLV {prefix}: got {tlv_counts.get(prefix, 0)} keys, expected {expected}")

    # cCharacterBasicTable is the first record block with CV_NAME_ after catalog.
    hdr, n, basic, p = parse_character_basic(raw, catalog["end"])
    table_offsets["cCharacterBasicTable"] = {"header_offset": hdr, "count": n, "end_offset": p}
    resources, p = parse_character_resources(raw, p, table_offsets)
    exp_table, p = parse_character_exp(raw, p, table_offsets)
    levels, p = parse_character_levels(raw, p, table_offsets)

    # Two small numeric tables sit between cCharacterLevelTable and
    # cCharacterBasicStatus; they contain no hero keys or strings.
    unidentified = []
    for label in ("level_gap_numeric_1", "level_gap_numeric_2"):
        off = p
        cnt = u32(raw, off)
        rec_size = 16
        unidentified.append({
            "label": label, "header_offset": off, "count": cnt, "record_size": rec_size,
            "end_offset": off + 4 + cnt * rec_size,
            "note": "numeric-only 16-byte records; no character index, string key, or hero join found",
        })
        p = off + 4 + cnt * rec_size
    basic_status, p = parse_basic_status(raw, p, table_offsets)
    promotion, p = parse_promotion(raw, p, table_offsets)
    initial, p = parse_initial(raw, p, table_offsets)
    creation, p = parse_creation(raw, p, table_offsets)
    poses, p = parse_poses(raw, p, table_offsets)
    awakening, p = parse_awakening(raw, p, table_offsets)
    stances, p = parse_stances(raw, p, table_offsets)
    stance_resources, p = parse_stance_resources(raw, p, table_offsets)
    skills, p = parse_skill_basic(raw, p, table_offsets)
    skill_levels, p = parse_skill_levels(raw, p, table_offsets)
    skill_resources, p = parse_skill_resources(raw, p, table_offsets)
    ability_values, p = parse_ability_values(raw, p, table_offsets)
    abilities, p = parse_abilities(raw, p, table_offsets)
    buff_icons, p = parse_buff_icons(raw, p, table_offsets)
    skill_upgrades, p = parse_skill_upgrades(raw, p, table_offsets)
    next_block_count = u32(raw, p)
    unidentified.append({
        "label": "block_after_cSkillUpgradeTable", "header_offset": p, "count": next_block_count,
        "end_offset": None,
        "note": "next table starts after skill upgrades; not parsed, not needed for hero joins",
    })
    hero_collection, collection_end = parse_hero_collection(raw, p, table_offsets)

    return {
        "catalog": catalog, "tlv": tlv, "tlv_counts": dict(sorted(tlv_counts.items())),
        "basic": basic, "resources": resources, "exp": exp_table, "levels": levels,
        "basic_status": basic_status, "promotion": promotion, "initial": initial,
        "creation": creation, "poses": poses, "awakening": awakening,
        "stances": stances, "stance_resources": stance_resources,
        "skills": skills, "skill_levels": skill_levels, "skill_resources": skill_resources,
        "ability_values": ability_values, "abilities": abilities,
        "buff_icons": buff_icons, "skill_upgrades": skill_upgrades,
        "hero_collection": hero_collection, "collection_end": collection_end,
        "table_offsets": table_offsets, "unidentified_tables": unidentified,
    }


def norm_name(s: str) -> str:
    return re.sub(r"\s+", " ", s.replace("\xa0", " ").replace("\u2019", "'").replace("\u2018", "'").strip()).casefold()


def build_dataset(raw: bytes):
    parsed = parse_all_tables(raw)
    tlv = parsed["tlv"]
    catalog_index = parsed["catalog"]["index"]
    basic_by_code = {r["CHARACTER_CODE"].upper(): r for r in parsed["basic"]}
    basic_by_idx = {r["CHARACTER_INDEX"]: r for r in parsed["basic"]}
    resource_by_idx = {r["CHARACTER_INDEX"]: r for r in parsed["resources"]}
    status_by_idx = defaultdict(list)
    status_by_stance = defaultdict(list)
    for r in parsed["basic_status"]:
        status_by_idx[r["CHARACTER_INDEX"]].append(r)
        status_by_stance[r["STANCE_INDEX"]].append(r)
    poses_by_idx = defaultdict(list)
    for r in parsed["poses"]:
        poses_by_idx[r["CHARACTER_INDEX"]].append(r)
    collection_by_hero = defaultdict(list)
    for r in parsed["hero_collection"]:
        collection_by_hero[r["HERO_INDEX"]].append(r)
    stance_by_id = {s["STANCE_INDEX"]: s for s in parsed["stances"]}
    stance_res_by_id = {s["STANCE_INDEX"]: s for s in parsed["stance_resources"]}
    skill_by_id = {s["SKILL_INDEX"]: s for s in parsed["skills"]}
    levels_by_skill = defaultdict(list)
    for lv in parsed["skill_levels"]:
        levels_by_skill[lv["SKILL_INDEX"]].append(lv)
    for lvs in levels_by_skill.values():
        lvs.sort(key=lambda x: (x["SKILL_LEVEL_INDEX"], x["REQUIRE_CHARACTER_LEVEL"]))
    av_by_id = {a["SKILL_ABILITYVALUE_INDEX"]: a for a in parsed["ability_values"]}
    ability_by_id = {a["SKILL_ABILITY_INDEX"]: a for a in parsed["abilities"]}
    buff_icon_by_group = {b["ABILITY_ICON_GROUP_INDEX"]: b["BUFFDEBUFF_ICON_ASSETKEY"] for b in parsed["buff_icons"]}
    skill_res_by_id = {r["SKILL_INDEX"]: r for r in parsed["skill_resources"]}

    # Skill icon keys present in the asset catalog (sparse; see report).
    skill_icon_catalog = {}
    for key, sprite in parsed["catalog"]["pairs"]:
        if key.startswith("UI_ICON_SKILL_"):
            suffix = key[len("UI_ICON_SKILL_"):]
            skill_icon_catalog[suffix.upper()] = (key, sprite)

    # PERSUATION keys -> character code (longest matching code prefix).
    name_codes = sorted(
        (k[len("CHARACTER_NAME_"):] for k in tlv if k.startswith("CHARACTER_NAME_")),
        key=len, reverse=True,
    )
    persuasion_by_code = defaultdict(list)
    persuasion_leftover = []
    for key in sorted(k for k in tlv if k.startswith("PERSUATION_")):
        rest = key[len("PERSUATION_"):]
        hit = None
        for code in name_codes:
            if rest == code or rest.startswith(code + "_"):
                hit = code
                break
        if hit:
            persuasion_by_code[hit].append(key)
        else:
            persuasion_leftover.append(key)

    # Classify roster.
    non_roster = []
    roster_codes = []
    categories = {}
    for code in sorted(name_codes):
        b = basic_by_code.get(code)
        cat = None
        if b:
            if b["CHARACTER_TYPE"] == 0:
                cat = "starter"
            elif b["CHARACTER_TYPE"] == 1:
                cat = "recruit"
            elif b["CHARACTER_TYPE"] == 2 and (code in persuasion_by_code or code in EXTRA_COLLECT_CODES):
                cat = "scout"
        else:
            if code in persuasion_by_code:
                cat = "scout"
            elif code in EXTRA_RECRUIT_CODES:
                cat = "recruit"
            elif code in EXTRA_COLLECT_CODES:
                cat = "scout"
        if cat:
            categories[code] = cat
            roster_codes.append(code)
        else:
            non_roster.append(code)
    missing_extra = sorted(EXTRA_RECRUIT_CODES - set(categories))
    if missing_extra:
        raise ValueError(f"extra recruit codes missing from roster: {missing_extra}")
    missing_extra_collect = sorted(EXTRA_COLLECT_CODES - set(categories))
    if missing_extra_collect:
        raise ValueError(f"extra collect codes missing from roster: {missing_extra_collect}")
    category_counts = Counter(categories.values())

    # Screenshot visible roster mapping.
    roster_name_index = defaultdict(list)
    for code in roster_codes:
        if code in basic_by_code:
            key = basic_by_code[code]["CHARACTER_NAME_STRKEY"]
        else:
            key = "CHARACTER_NAME_" + code
        roster_name_index[norm_name(en_value(tlv, key))].append(code)
    visible_map = {}
    visible_unmapped = []
    visible_mismatch = []
    for i, display in enumerate(VISIBLE_ROSTER_NAMES, 1):
        key = norm_name(display)
        codes = []
        if key in VISIBLE_NAME_ALIASES:
            codes = [VISIBLE_NAME_ALIASES[key]]
        elif len(roster_name_index.get(key, [])) == 1:
            codes = roster_name_index[key]
        if len(codes) != 1 or codes[0] not in categories:
            visible_unmapped.append({"number": i, "display_name": display, "candidates": codes})
            continue
        code = codes[0]
        expected_cat = "starter" if i <= 10 else ("recruit" if i <= 73 else "scout")
        if categories[code] != expected_cat:
            visible_mismatch.append({"number": i, "display_name": display, "code": code,
                                     "expected": expected_cat, "got": categories[code]})
        visible_map[code] = i
    if visible_unmapped or visible_mismatch:
        raise ValueError(f"visible roster mapping problems: unmapped={visible_unmapped}, mismatch={visible_mismatch}")

    # Stance ownership by skill CHARACTER_CODE.
    owner_stances = defaultdict(set)
    for st in parsed["stances"]:
        idxs = [st["PASSIVE_SKILL_INDEX"]] + [st[f"SKILL_INDEX_{n:02d}"] for n in range(1, 6)]
        for si in idxs:
            sk = skill_by_id.get(si) if si else None
            if sk and sk["CHARACTER_CODE"]:
                owner_stances[sk["CHARACTER_CODE"].upper()].add(st["STANCE_INDEX"])

    # Existing portrait artwork cross-reference (read-only, never overwritten).
    preview_by_code = {}
    preview_path = ROOT / "static" / "data" / "character_assets_preview.json"
    if preview_path.exists():
        try:
            for entry in json.loads(preview_path.read_text(encoding="utf-8")).get("characters", []):
                preview_by_code[str(entry.get("code", "")).lower()] = entry
        except Exception:
            preview_by_code = {}
    artwork_by_code = {}
    lookup_path = ROOT / "data" / "character_visual_exports" / "asset_lookup.json"
    if lookup_path.exists():
        try:
            lookup = json.loads(lookup_path.read_text(encoding="utf-8"))
            artwork_by_code = {str(k).lower(): v for k, v in lookup.get("character_code_to_artwork", {}).items()}
        except Exception:
            artwork_by_code = {}

    def skill_icon_for(skill):
        code = (skill["SKILL_CODE"] or "").upper()
        if not code:
            return None, None
        hit = skill_icon_catalog.get(code)
        if hit:
            return hit
        return None, None

    def ability_payload(av):
        ab = ability_by_id.get(av["SKILL_ABILITY_INDEX"])
        icon_group = ab["ABILITY_ICON_GROUP"] if ab else None
        icon_asset = buff_icon_by_group.get(icon_group) if icon_group is not None else None
        desc_key = av["SKILL_DESC_STRKEY"]
        return {
            "ability_value_index": av["SKILL_ABILITYVALUE_INDEX"],
            "ability_index": av["SKILL_ABILITY_INDEX"],
            "ability_code": ab["ABILITY_CODE"] if ab else None,
            "ability_hud_name_strkey": ab["HUD_NAME_STRKEY"] if ab else None,
            "ability_hud_name_en": en_value(tlv, ab["HUD_NAME_STRKEY"]) if ab else "",
            "ability_type": ab["ABILITY_TYPE"] if ab else None,
            "ability_sub_type": ab["ABILITY_SUB_TYPE"] if ab else None,
            "ability_buff_type": ab["ABILITY_BUFF_TYPE"] if ab else None,
            "ability_calculation_type": ab["ABILITY_CALCULATION_TYPE"] if ab else None,
            "ability_icon_group": icon_group,
            "ability_icon_assetkey": icon_asset or "",
            "ability_icon_sprite": catalog_index.get(icon_asset, "") if icon_asset else "",
            "buff_flag": av["BUFF_FLAG"],
            "ability_hit_type": av["ABILITY_HIT_TYPE"],
            "ability_hit_value": av["ABILITY_HIT_VALUE"],
            "combo_fire_num": av["COMBO_FIRE_NUM"],
            "ability_type_value_01": av["ABILITY_TYPE_VALUE_01"],
            "ability_type_value_02": av["ABILITY_TYPE_VALUE_02"],
            "ability_type_value_03": av["ABILITY_TYPE_VALUE_03"],
            "ability_type_value_04": av["ABILITY_TYPE_VALUE_04"],
            "ability_type_value_05": av["ABILITY_TYPE_VALUE_05"],
            "pve_fdmg_facter": av["PVE_FDMG_FACTER"],
            "pvp_fdmg_facter": av["PVP_FDMG_FACTER"],
            "pvo_fdmg": av["PVO_FDMG"],
            "form_type": av["FORM_TYPE"],
            "desc_strkey": desc_key,
        }

    skill_payload_cache = {}

    def skill_payload(si):
        if si in skill_payload_cache:
            return skill_payload_cache[si]
        sk = skill_by_id.get(si)
        if not sk:
            payload = {"skill_index": si, "unresolved": True}
            skill_payload_cache[si] = payload
            return payload
        icon_key, icon_sprite = skill_icon_for(sk)
        sk_res = skill_res_by_id.get(si)
        levels_out = []
        for lv in levels_by_skill.get(si, []):
            avs = []
            for nslot in range(1, 6):
                avi = lv[f"SKILL_ABILITYVALUE_INDEX_{nslot:02d}"]
                if avi:
                    av = av_by_id.get(avi)
                    if av:
                        avs.append({"slot": nslot, **ability_payload(av)})
                    else:
                        avs.append({"slot": nslot, "ability_value_index": avi, "unresolved": True})
            desc_key = lv["SKILL_DESC_STRKEY_01"]
            levels_out.append({
                "skill_level_index": lv["SKILL_LEVEL_INDEX"],
                "require_character_level": lv["REQUIRE_CHARACTER_LEVEL"],
                "spend_sp": lv["SPEND_SP"],
                "skill_use_distance": lv["SKILL_USE_DISTANCE"],
                "skill_target_count": lv["SKILL_TARGET_COUNT"],
                "skill_length": lv["SKILL_LENGTH"],
                "skill_width": lv["SKILL_WIDTH"],
                "aggro_value": lv["AGGRO_VALUE"],
                "skill_dash_distance": lv["SKILL_DASH_DISTANCE"],
                "skill_dash_speed": lv["SKILL_DASH_SPEED"],
                "skill_use_position_distance": lv["SKILL_USE_POSITION_DISTANCE"],
                "skill_use_position_angle": lv["SKILL_USE_POSITION_ANGLE"],
                "target_pattern_type": lv["TARGET_PATTERN_TYPE"],
                "artifact_desc_index": lv["ARTIFACT_DESC_INDEX"],
                "desc_strkey": desc_key,
                "abilities": avs,
            })
        payload = {
            "skill_index": sk["SKILL_INDEX"],
            "skill_code": sk["SKILL_CODE"],
            "character_code": sk["CHARACTER_CODE"],
            "name_strkey": sk["SKILL_NAME_STRKEY"],
            "name_en": en_value(tlv, sk["SKILL_NAME_STRKEY"]),
            "desc_strkey": sk["SKILL_DESC_STRKEY"],
            "desc_en": en_value(tlv, sk["SKILL_DESC_STRKEY"]),
            "cooldown": sk["COOL_TIME"],
            "cast_fire_time": sk["CAST_FIRE_TIME"],
            "ani_total_time": sk["ANI_TOTAL_TIME"],
            "combo_max_count_desc": sk["COMBO_MAX_COUNT_DESC"],
            "combo_count_list": sk["COMBO_COUNT_LIST"],
            "skill_attack_type": sk["SKILL_ATTACK_TYPE"],
            "skill_use_type": sk["SKILL_USE_TYPE"],
            "target_object_type": sk["TARGET_OBJECT_TYPE"],
            "skill_use_target_type": sk["SKILL_USE_TARGET_TYPE"],
            "skill_dash_type": sk["SKILL_DASH_TYPE"],
            "skill_hit_type": sk["SKILL_HIT_TYPE"],
            "casting_type": sk["CASTING_TYPE"],
            "casting_cancel_type": sk["CASTING_CANCEL_TYPE"],
            "skill_use_ui": sk["SKILL_USE_UI"],
            "skill_icon_assetkey": icon_key or (sk_res["SKILL_ICON_ASSETKEY"] if sk_res else "") or "",
            "skill_icon_sprite": icon_sprite or (catalog_index.get(sk_res["SKILL_ICON_ASSETKEY"], "") if sk_res else "") or "",
            "skill_resource": sk_res if sk_res else None,
            "levels": levels_out,
            "level_count": len(levels_out),
        }
        skill_payload_cache[si] = payload
        return payload

    stance_payload_cache = {}

    def stance_payload(sid, sources):
        cache_key = (sid, tuple(sources))
        if cache_key in stance_payload_cache:
            return stance_payload_cache[cache_key]
        st = stance_by_id.get(sid)
        if not st:
            payload = {"stance_index": sid, "unresolved": True, "sources": list(sources)}
            stance_payload_cache[cache_key] = payload
            return payload
        res = stance_res_by_id.get(sid)
        icon_key = res["STANCE_ICON_ASSETKEY"] if res else ""
        skills_out = []
        for nslot in range(1, 6):
            si = st[f"SKILL_INDEX_{nslot:02d}"]
            if not si:
                continue
            skills_out.append({
                "slot": f"{nslot:02d}",
                "initial_level": st[f"SKILL_INIT_LEVEL_{nslot:02d}"],
                "skill": skill_payload(si),
            })
        passive_si = st["PASSIVE_SKILL_INDEX"]
        passive = skill_payload(passive_si) if passive_si else None
        payload = {
            "stance_index": st["STANCE_INDEX"],
            "stance_code": st["STANCE_CODE"],
            "name_strkey": st["STANCE_NAME_STRKEY"],
            "name_en": en_value(tlv, st["STANCE_NAME_STRKEY"]),
            "desc_strkey": st["STANCE_DESC_STRKEY"],
            "desc_en": en_value(tlv, st["STANCE_DESC_STRKEY"]),
            "desc_key_present_in_tlv": bool(tlv.get(st["STANCE_DESC_STRKEY"])),
            "stance_use_type": st["STANCE_USE_TYPE"],
            "hud_info_y": st["HUD_INFO_Y"],
            "knockback_getup_time": st["KNOCKBACK_GETUP_TIME"],
            "normal_fire_time_01": st["NORMAL_FIRE_TIME_01"],
            "normal_fire_time_02": st["NORMAL_FIRE_TIME_02"],
            "normal_fire_time_03": st["NORMAL_FIRE_TIME_03"],
            "get_tier_level": st["GET_TIER_LEVEL"],
            "get_item_index_01": st["GET_ITEM_INDEX_01"],
            "get_item_index_02": st["GET_ITEM_INDEX_02"],
            "cool_time": st["COOL_TIME"],
            "combo_count_01": st["COMBO_COUNT_01"],
            "combo_count_02": st["COMBO_COUNT_02"],
            "combo_count_03": st["COMBO_COUNT_03"],
            "attack_range": st["ATTACK_RANGE"],
            "aspd": st["ASPD"],
            "mspd": st["MSPD"],
            "skill_index": st["SKILL_INDEX"],
            "passive_skill_index": passive_si,
            "skills": skills_out,
            "passive_skill": passive,
            "basic_status": [
                {
                    "skill_index_key": r["SKILL_INDEX_KEY"],
                    "basic_atk": r["BASIC_ATK"],
                    "basic_def": r["BASIC_DEF"],
                    "basic_atkrange": r["BASIC_ATKRANGE"],
                    "basic_supportability": r["BASIC_SUPPORTABILITY"],
                    "basic_enemyccability": r["BASIC_ENEMYCCABILITY"],
                }
                for r in sorted(status_by_stance.get(sid, []), key=lambda x: x["SKILL_INDEX_KEY"])
            ],
            "icon_assetkey": icon_key,
            "icon_sprite": catalog_index.get(icon_key, "") if icon_key else "",
            "resources": res if res else None,
            "sources": list(sources),
        }
        stance_payload_cache[cache_key] = payload
        return payload

    # Progression lookups keyed by basic-row fields.
    levels_by_char = defaultdict(list)
    for lv in parsed["levels"]:
        levels_by_char[lv["CHARACTER_INDEX"]].append(lv)
    promotion_by_type = defaultdict(list)
    for pr in parsed["promotion"]:
        promotion_by_type[pr["CHARACTER_TYPE"]].append(pr)
    awakening_by_group = defaultdict(list)
    for aw in parsed["awakening"]:
        awakening_by_group[aw["AWAKENING_ADD_STAT_GROUP"]].append(aw)

    # Roster heroes + non-roster appendix (same join rules, clearly separated).
    heroes = []
    non_roster_records = []
    for code in sort_roster_codes(roster_codes, basic_by_code, visible_map) + sorted(non_roster):
        cat = categories.get(code) or "non_roster"
        b = basic_by_code.get(code)
        name_key = b["CHARACTER_NAME_STRKEY"] if b else "CHARACTER_NAME_" + code
        name_locales = tlv.get(name_key, [])
        desc_key = b["CHARACTER_DESC_STRKEY"] if b else "CHARACTER_DESC_" + code
        desc_en = en_value(tlv, desc_key)
        # Stances: direct basic-row stances; for heroes without a basic row use
        # skill CHARACTER_CODE ownership.  Union to keep any extra owned stance.
        stance_sources = defaultdict(list)
        if b:
            for sid in (b["STANCE_INDEX01"], b["STANCE_INDEX02"]):
                if sid:
                    stance_sources[sid].append("cCharacterBasicTable")
        for sid in owner_stances.get(code, set()):
            stance_sources[sid].append("skill_ownership")
        stance_objs = []
        for sid in sorted(stance_sources):
            stance_objs.append(stance_payload(sid, stance_sources[sid]))
        active_sis = set()
        all_sis = set()
        for st in stance_objs:
            for s in st.get("skills", []):
                if s.get("skill", {}).get("skill_index"):
                    active_sis.add(s["skill"]["skill_index"])
                    all_sis.add(s["skill"]["skill_index"])
            ps = st.get("passive_skill")
            if ps and ps.get("skill_index"):
                all_sis.add(ps["skill_index"])
        missing_levels = sorted(si for si in all_sis if not levels_by_skill.get(si))
        missing_skill_basic = sorted(si for st in stance_objs for s in st.get("skills", []) if s.get("skill", {}).get("unresolved"))
        res = resource_by_idx.get(b["CHARACTER_INDEX"]) if b else None
        icon_key = res["ICON_ASSETKEY"] if res else ""
        image_key = res["IMAGE_ASSETKEY"] if res else ""
        persuasion_keys = sorted(persuasion_by_code.get(code, []))
        collection = []
        if b:
            for cr in sorted(collection_by_hero.get(b["CHARACTER_INDEX"], []), key=lambda x: x["HERO_SEQUENCE"]):
                collection.append({
                    "hero_collection_index": cr["HERO_COLLECTION_INDEX"],
                    "hero_sequence": cr["HERO_SEQUENCE"],
                    "source_strkey": cr["HERO_COLLECTION_SOURCE_STRKEY"],
                    "source_en": en_value(tlv, cr["HERO_COLLECTION_SOURCE_STRKEY"]),
                })
        collection_sources_en = sorted({c["source_en"] for c in collection if c["source_en"]})
        poses = []
        if b:
            for pr in sorted(poses_by_idx.get(b["CHARACTER_INDEX"], []), key=lambda x: x["POSE_CODE"]):
                poses.append({
                    "pose_index": pr["POSE_INDEX"],
                    "pose_code": pr["POSE_CODE"],
                    "pose_icon_assetkey": pr["POSE_ICON_ASSETKEY"],
                    "pose_icon_sprite": catalog_index.get(pr["POSE_ICON_ASSETKEY"], ""),
                    "pose_purchase_able": pr["POSE_PURCHASE_ABLE"],
                })
        job_type = b["JOB_TYPE"] if b else None
        job_code = JOB_LABELS.get(job_type) if job_type is not None else None
        job_name = en_value(tlv, "JOB_NAME_" + job_code) if job_code else ""
        attack_type = b["ATTACK_TYPE"] if b else None
        gender_type = b["GENDER_TYPE"] if b else None
        preview = preview_by_code.get(code.lower())
        artwork = artwork_by_code.get(code.lower(), [])
        header_key = tlv.get("CHARACTER_NAME_" + code) or tlv.get(name_key)
        if b and cat != "non_roster" and code in EXTRA_COLLECT_CODES:
            category_evidence = "cCharacterBasicTable type 2 COLLECT + cHeroCollectionTable event source (no PERSUATION keys)"
        elif b and cat != "non_roster":
            category_evidence = "cCharacterBasicTable type + PERSUATION keys"
        elif b:
            category_evidence = "cCharacterBasicTable type (non-roster code)"
        elif cat == "scout" and code in EXTRA_COLLECT_CODES:
            category_evidence = "local stance/skill ownership + current roster cross-check (no basic row or PERSUATION keys)"
        elif cat == "scout":
            category_evidence = "PERSUATION keys (no basic row)"
        elif cat == "recruit":
            category_evidence = "screenshot RECRUIT tile (no basic row; PERSUATION keys = 0)"
        else:
            category_evidence = "localized code outside the 149-hero roster (no PERSUATION keys)"
        progression = None
        if b:
            ctype = b["CHARACTER_TYPE"]
            prom_rows = sorted(promotion_by_type.get(ctype, []), key=lambda x: x["TIER_TYPE"])
            aw_group = None
            for pr in prom_rows:
                if pr["TIER_TYPE"] == 1 and pr["AWAKENING_ADD_STAT_GROUP"]:
                    aw_group = pr["AWAKENING_ADD_STAT_GROUP"]
            progression = {
                "levels": sorted(levels_by_char.get(b["CHARACTER_INDEX"], []), key=lambda x: x["TIER_TYPE"]),
                "promotion": prom_rows,
                "awakening_group": aw_group,
                "awakening_add_stats": sorted(awakening_by_group.get(aw_group, []), key=lambda x: x["AWAKENING_ADD_STATES_LEVEL"]) if aw_group else [],
            }
        hero = {
            "code": code,
            "name": en_value(tlv, name_key),
            "name_strkey": name_key,
            "name_locales": header_key,
            "category": cat,
            "category_label_en": {"starter": "Starter", "recruit": "Recruit", "scout": "Scout", "non_roster": "Non-roster localized character"}[cat],
            "character_type_basic": b["CHARACTER_TYPE"] if b else None,
            "character_type_label_en": (
                en_value(tlv, "UI_CHARACTER_TYPE_" + CHAR_TYPE_LABELS[b["CHARACTER_TYPE"]])
                if b else None
            ),
            "category_evidence": category_evidence,
            "in_screenshot_visible_roster": code in visible_map,
            "roster_number": visible_map.get(code),
            "character_index": b["CHARACTER_INDEX"] if b else None,
            "job": {"type": job_type, "code": job_code, "name": job_name} if b else None,
            "attack_type": {"type": attack_type, "code": ATTACK_LABELS.get(attack_type, ""),
                            "name": ATTACK_LABELS.get(attack_type, "").title()} if b else None,
            "gender": {"type": gender_type, "code": GENDER_LABELS.get(gender_type, ""),
                       "name": GENDER_LABELS.get(gender_type, "").title()} if b else None,
            "create_level": b["CREATE_LV"] if b else None,
            "desc_strkey": desc_key,
            "desc_en": desc_en,
            "basic_row": {k: v for k, v in b.items() if k not in ("_end",)} if b else None,
            "progression": progression,
            "resource": {k: v for k, v in res.items() if k not in ("_end",)} if res else None,
            "icon_assetkey": icon_key or "",
            "icon_sprite": catalog_index.get(icon_key, "") if icon_key else "",
            "image_assetkey": image_key or "",
            "image_sprite": catalog_index.get(image_key, "") if image_key else "",
            "basic_status": sorted(
                [{"skill_index_key": r["SKILL_INDEX_KEY"], "stance_index": r["STANCE_INDEX"],
                  "basic_atk": r["BASIC_ATK"], "basic_def": r["BASIC_DEF"],
                  "basic_atkrange": r["BASIC_ATKRANGE"],
                  "basic_supportability": r["BASIC_SUPPORTABILITY"],
                  "basic_enemyccability": r["BASIC_ENEMYCCABILITY"]}
                 for r in status_by_idx.get(b["CHARACTER_INDEX"], [])] if b else [],
                key=lambda x: (x["stance_index"], x["skill_index_key"]),
            ),
            "collection": collection,
            "collection_sources": collection_sources_en,
            "poses": poses,
            "persuasion": {
                "has_persuasion_keys": bool(persuasion_keys),
                "key_count": len(persuasion_keys),
                "keys_file": "k78_persuasion_keys.json",
            },
            "stances": stance_objs,
            "stance_count": len(stance_objs),
            "unique_skill_count": len(all_sis),
            "active_skill_count": len(active_sis),
            "existing_assets": {
                "source_preview_entry": preview,
                "source_artwork_paths": artwork,
            },
            "coverage": {
                "has_basic_row": bool(b),
                "has_resource_row": bool(res),
                "has_character_desc_en": bool(desc_en),
                "has_character_name_tlv": bool(name_locales),
                "has_stances": bool(stance_objs),
                "has_stance_skill_data": bool(all_sis),
                "stances_missing_resource": sorted(sid for sid in stance_sources if sid not in stance_res_by_id),
                "stances_missing_desc_key": sorted(
                    sid for sid in stance_sources
                    if sid in stance_by_id and not tlv.get(stance_by_id[sid]["STANCE_DESC_STRKEY"])
                ),
                "skills_missing_levels": missing_levels,
                "unresolved_skill_refs": missing_skill_basic,
                "has_persuasion_keys": bool(persuasion_keys),
                "has_collection_source": bool(collection),
                "has_poses": bool(poses),
                "has_progression": bool(progression),
                "has_catalog_icon_sprite": bool(icon_key and catalog_index.get(icon_key)),
            },
        }
        if cat == "non_roster":
            non_roster_records.append(hero)
        else:
            heroes.append(hero)

    # Validation / summary.
    all_skill_refs = set()
    missing_skill_level_refs = []
    missing_ability_value_refs = []
    missing_ability_refs = []
    for h in heroes:
        for st in h["stances"]:
            items = [s["skill"] for s in st.get("skills", [])]
            if st.get("passive_skill"):
                items.append(st["passive_skill"])
            for sk in items:
                si = sk.get("skill_index")
                if not si or sk.get("unresolved"):
                    continue
                all_skill_refs.add(si)
                if not levels_by_skill.get(si):
                    missing_skill_level_refs.append(si)
                for lv in sk.get("levels", []):
                    for av in lv.get("abilities", []):
                        if av.get("unresolved"):
                            missing_ability_refs.append(av.get("ability_index"))
                            continue
                        if av["ability_value_index"] not in av_by_id:
                            missing_ability_value_refs.append(av["ability_value_index"])
                        if av.get("ability_index") not in ability_by_id:
                            missing_ability_refs.append(av.get("ability_index"))

    stances_used = sorted({st["stance_index"] for h in heroes for st in h["stances"]})
    missing_stance_res = [sid for sid in stances_used if sid not in stance_res_by_id]
    missing_stance_desc_key = [sid for sid in stances_used if sid in stance_by_id and not tlv.get(stance_by_id[sid]["STANCE_DESC_STRKEY"])]
    skill_names_missing = sorted({sk["skill_index"] for h in heroes for st in h["stances"]
                                  for sk in ([s["skill"] for s in st.get("skills", [])] + ([st["passive_skill"]] if st.get("passive_skill") else []))
                                  if not sk.get("unresolved") and not (sk.get("name_strkey") and tlv.get(sk["name_strkey"]))})
    basic_no_stance = sorted(b["CHARACTER_CODE"] for b in parsed["basic"]
                             if b["CHARACTER_TYPE"] != 2 or b["CHARACTER_CODE"].upper() in categories)
    no_basic_but_basic_status = sorted({r["CHARACTER_INDEX"] for r in parsed["basic_status"]} - set(basic_by_idx))
    missing_poses = sorted(code for code, cat in categories.items()
                           if code in basic_by_code and not poses_by_idx.get(basic_by_code[code]["CHARACTER_INDEX"]))
    extra_recruit_no_stance = sorted(code for code, cat in categories.items()
                                     if cat == "recruit" and code not in basic_by_code and not owner_stances.get(code))
    extra_scout_no_stance = sorted(code for code, cat in categories.items()
                                   if cat == "scout" and code not in basic_by_code and not owner_stances.get(code))
    existing_preview_count = sum(1 for h in heroes if h["existing_assets"]["source_preview_entry"])
    existing_artwork_count = sum(1 for h in heroes if h["existing_assets"]["source_artwork_paths"])
    non_roster_with_stances = sorted(h["code"] for h in non_roster_records if h["coverage"]["has_stances"])
    non_roster_with_skills = sorted(h["code"] for h in non_roster_records if h["coverage"]["has_stance_skill_data"])
    non_roster_without_stances = sorted(h["code"] for h in non_roster_records if not h["coverage"]["has_stances"])
    missing_stance_ids = [sid for sid in stances_used if sid not in stance_by_id]
    unresolved_skill_refs = sorted({si for h in heroes for si in h["coverage"]["unresolved_skill_refs"]})
    critical_join_failures = []
    if missing_stance_ids:
        critical_join_failures.append(f"stances_missing_from_stance_table={missing_stance_ids}")
    if missing_skill_level_refs:
        critical_join_failures.append(f"skills_missing_levels={sorted(set(missing_skill_level_refs))}")
    if missing_ability_value_refs or missing_ability_refs:
        critical_join_failures.append(
            f"ability_refs_missing={sorted(set(missing_ability_value_refs)) + sorted(set(missing_ability_refs))}"
        )
    if unresolved_skill_refs:
        critical_join_failures.append(f"unresolved_skill_refs={unresolved_skill_refs}")
    if critical_join_failures:
        raise ValueError("critical hero join checks failed: " + "; ".join(critical_join_failures))

    table_counts = {k: v["count"] for k, v in parsed["table_offsets"].items()}
    validation = {
        "schema": "k78_hero_validation_v1",
        "source": {
            "input_filename": "PatchTable_latest.bin",
            "bytes": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(),
            "reference_sha256": REFERENCE_SHA256,
            "matches_reference_sha256": hashlib.sha256(raw).hexdigest() == REFERENCE_SHA256,
        },
        "locale_priority": list(LOCALE_PRIORITY),
        "locale_note": "TLV arrays contain 9 locales; index 6 is English (Global), with index 1/2/0 fallbacks.",
        "tlv_parser_note": "TLV keys use the preceding binary key-length byte; 9 varint-length-prefixed locale strings follow each key.",
        "table_counts": table_counts,
        "table_offsets": parsed["table_offsets"],
        "asset_catalog": {"start": parsed["catalog"]["start"], "end": parsed["catalog"]["end"],
                          "pairs": parsed["catalog"]["count"]},
        "tlv_key_counts": parsed["tlv_counts"],
        "roster": {
            "total": len(heroes),
            "starter": category_counts.get("starter", 0),
            "recruit": category_counts.get("recruit", 0),
            "scout": category_counts.get("scout", 0),
            "non_roster_localized_codes": len(non_roster),
            "non_roster_codes": sorted(non_roster),
            "basic_rows": len(parsed["basic"]),
            "extra_recruit_codes": sorted(EXTRA_RECRUIT_CODES),
            "extra_collect_codes": sorted(EXTRA_COLLECT_CODES),
            "scout_with_persuasion_keys": sum(1 for h in heroes if h["category"] == "scout" and h["persuasion"]["has_persuasion_keys"]),
            "scout_without_persuasion_keys": [h["code"] for h in heroes if h["category"] == "scout" and not h["persuasion"]["has_persuasion_keys"]],
            "recruit_or_starter_with_persuasion_keys": [h["code"] for h in heroes if h["category"] != "scout" and h["persuasion"]["has_persuasion_keys"]],
            "persuasion_keys": sum(len(v) for v in persuasion_by_code.values()),
            "persuasion_leftover_keys": len(persuasion_leftover),
            "non_roster_appendix_file": "k78_non_roster_characters.json",
        },
        "visible_roster": {
            "screenshot_visible": len(VISIBLE_ROSTER_NAMES),
            "mapped": len(visible_map),
            "unmapped": visible_unmapped,
            "category_mismatches": visible_mismatch,
            "hidden_scout_count": category_counts.get("scout", 0) - sum(1 for code in visible_map if categories[code] == "scout"),
        },
        "join_checks": {
            "basic_rows_joined_to_resources": sum(1 for b in parsed["basic"] if b["CHARACTER_INDEX"] in resource_by_idx),
            "basic_rows_joined_to_levels": len({r["CHARACTER_INDEX"] for r in parsed["levels"]} & set(basic_by_idx)),
            "basic_rows_joined_to_collection": sum(1 for b in parsed["basic"] if b["CHARACTER_INDEX"] in collection_by_hero),
            "basic_rows_joined_to_poses": len({r["CHARACTER_INDEX"] for r in parsed["poses"]} & set(basic_by_idx)),
            "heroes_with_basic_row": sum(1 for h in heroes if h["coverage"]["has_basic_row"]),
            "heroes_without_basic_row": sum(1 for h in heroes if not h["coverage"]["has_basic_row"]),
            "heroes_with_stances": sum(1 for h in heroes if h["coverage"]["has_stances"]),
            "heroes_without_stances": sorted(h["code"] for h in heroes if not h["coverage"]["has_stances"]),
            "extra_recruits_without_stances": extra_recruit_no_stance,
            "extra_scouts_without_stances": extra_scout_no_stance,
            "stances_used": len(stances_used),
            "stances_missing_from_stance_table": missing_stance_ids,
            "stances_missing_resource": missing_stance_res,
            "stances_missing_desc_key_in_tlv": missing_stance_desc_key,
            "basic_status_rows": len(parsed["basic_status"]),
            "basic_status_stances_resolved": sum(1 for r in parsed["basic_status"] if r["STANCE_INDEX"] in stance_by_id),
            "basic_status_chars_not_in_basic": no_basic_but_basic_status,
            "basic_rows_without_poses": missing_poses,
            "hero_skill_refs": len(all_skill_refs),
            "skills_missing_levels": sorted(set(missing_skill_level_refs)),
            "skills_missing_name_tlv": skill_names_missing,
            "ability_value_refs_missing": sorted(set(missing_ability_value_refs)),
            "ability_refs_missing": sorted(set(missing_ability_refs)),
            "unresolved_hero_skill_refs": unresolved_skill_refs,
            "skill_icon_catalog_entries": len(skill_icon_catalog),
            "skill_icon_catalog_matched_hero_skill_codes": len({
                (sk["skill_code"] or "").upper() for h in heroes for st in h["stances"]
                for sk in ([s["skill"] for s in st.get("skills", [])] + ([st["passive_skill"]] if st.get("passive_skill") else []))
                if sk.get("skill_code") and (sk["skill_code"] or "").upper() in skill_icon_catalog
            }),
            "hero_skill_codes_total": len({
                (sk["skill_code"] or "").upper() for h in heroes for st in h["stances"]
                for sk in ([s["skill"] for s in st.get("skills", [])] + ([st["passive_skill"]] if st.get("passive_skill") else []))
                if sk.get("skill_code")
            }),
            "skill_resources_rows": len(parsed["skill_resources"]),
            "buff_icons_rows": len(parsed["buff_icons"]),
            "skill_upgrade_rows": len(parsed["skill_upgrades"]),
        },
        "coverage": {
            "heroes_total": len(heroes),
            "heroes_with_basic_row": sum(1 for h in heroes if h["coverage"]["has_basic_row"]),
            "heroes_with_resource_row": sum(1 for h in heroes if h["coverage"]["has_resource_row"]),
            "heroes_with_character_desc_en": sum(1 for h in heroes if h["coverage"]["has_character_desc_en"]),
            "heroes_without_character_desc_en": sorted(h["code"] for h in heroes if not h["coverage"]["has_character_desc_en"]),
            "heroes_with_stances": sum(1 for h in heroes if h["coverage"]["has_stances"]),
            "heroes_without_stances": sorted(h["code"] for h in heroes if not h["coverage"]["has_stances"]),
            "heroes_with_poses": sum(1 for h in heroes if h["coverage"]["has_poses"]),
            "heroes_with_basic_progression": sum(1 for h in heroes if h["coverage"]["has_progression"]),
            "stances_used_unique": len(stances_used),
            "stances_used_with_resource": sum(1 for sid in stances_used if sid in stance_res_by_id),
            "stances_used_missing_desc_key": len(missing_stance_desc_key),
            "heroes_with_catalog_icon_sprite": sum(1 for h in heroes if h["coverage"]["has_catalog_icon_sprite"]),
            "heroes_with_existing_preview_entry": existing_preview_count,
            "heroes_with_existing_artwork_paths": existing_artwork_count,
            "heroes_without_existing_preview_entry": sorted(h["code"] for h in heroes if not h["existing_assets"]["source_preview_entry"]),
            "stances_used_with_catalog_icon_sprite": sum(1 for h in heroes for st in h["stances"] if st.get("icon_sprite")),
            "character_icon_assets_note": f"cCharacterResourceTable icon keys (UI_ICON_<CODE>_01 / UI_IMAGE_PC_<CODE>_01) are not entries in the {parsed['catalog']['count']}-pair asset catalog; use existing portrait art exports for those portraits.",
        },
        "progression": {
            "exp_rows": len(parsed["exp"]),
            "character_level_rows": len(parsed["levels"]),
            "promotion_rows": len(parsed["promotion"]),
            "awakening_add_stat_rows": len(parsed["awakening"]),
            "skill_upgrade_rows": len(parsed["skill_upgrades"]),
            "heroes_with_basic_progression": sum(1 for h in heroes if h["coverage"]["has_progression"]),
            "file": "k78_progression.json",
        },
        "non_roster_appendix": {
            "count": len(non_roster_records),
            "with_stances": len(non_roster_with_stances),
            "with_skills": len(non_roster_with_skills),
            "with_stances_codes": non_roster_with_stances,
            "without_stances_codes": non_roster_without_stances,
            "with_skills_codes": non_roster_with_skills,
            "file": "k78_non_roster_characters.json",
        },
        "critical_join_failures": critical_join_failures,
        "critical_join_policy": "Builder raises ValueError before writing outputs if any listed critical hero join fails.",
        "unidentified_tables": parsed["unidentified_tables"],
        "expected_counts": EXPECTED_TABLE_COUNTS,
        "expected_tlv_counts": EXPECTED_TLV_COUNTS,
    }
    return heroes, non_roster_records, parsed, validation, persuasion_by_code


def sort_roster_codes(codes, basic_by_code, visible_map):
    """Order: screenshot order where visible, then binary/basic order, then code."""
    def key(code):
        if code in visible_map:
            return (0, visible_map[code], code)
        b = basic_by_code.get(code)
        if b:
            return (1, b["CHARACTER_INDEX"], code)
        return (2, 0, code)
    return sorted(codes, key=key)


def write_csv(path: Path, fieldnames, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        w.writeheader()
        for row in rows:
            w.writerow(row)


def write_outputs(heroes, non_roster_records, parsed, validation, persuasion_by_code, out_dir: Path):
    out_dir.mkdir(parents=True, exist_ok=True)
    main = {
        "schema": "k78_hero_dataset_v1",
        "source": validation["source"],
        "locale_priority": list(LOCALE_PRIORITY),
        "notes": [
            "Values are raw cJsonTable values; no balancing formulas are applied.",
            "Ability damage/effect numbers can differ from the live UI screenshot; raw binary values are kept.",
            "Extra Scout/Recruit rows without a basic row have no job/gender/icon resource fields in the local tables.",
            "TLV localization uses binary key-length boundaries, not a text regex; this recovers keys whose first locale string-length byte is printable ASCII.",
            "Progression, exp and skill-upgrade tables are attached per hero where possible and exported in full in k78_progression.json.",
            "Non-roster localized characters are in the separate k78_non_roster_characters.json appendix, not in the 149-hero roster.",
        ],
        "heroes": heroes,
        "progression_file": "k78_progression.json",
        "non_roster_appendix_file": "k78_non_roster_characters.json",
        "non_roster_codes": validation["roster"]["non_roster_codes"],
        "roster_evidence": {
            "visible_roster_count": len(VISIBLE_ROSTER_NAMES),
            "visible_roster_names": VISIBLE_ROSTER_NAMES,
            "visible_name_aliases": VISIBLE_NAME_ALIASES,
            "hidden_scout_count": validation["visible_roster"]["hidden_scout_count"],
        },
    }
    with open(out_dir / "k78_heroes.json", "w", encoding="utf-8") as f:
        json.dump(main, f, ensure_ascii=False, separators=(",", ":"))
    with open(out_dir / "validation_k78.json", "w", encoding="utf-8") as f:
        json.dump(validation, f, ensure_ascii=False, indent=1)

    # Non-roster localized characters appendix (same join rules, excluded from roster totals).
    with open(out_dir / "k78_non_roster_characters.json", "w", encoding="utf-8") as f:
        json.dump({
            "schema": "k78_non_roster_characters_v1",
            "source": validation["source"],
            "note": "Localized character codes outside the 149-hero roster; not counted in starter/recruit/scout totals.",
            "characters": non_roster_records,
        }, f, ensure_ascii=False, separators=(",", ":"))

    # Full progression tables (also attached to basic-row heroes in k78_heroes.json).
    with open(out_dir / "k78_progression.json", "w", encoding="utf-8") as f:
        json.dump({
            "schema": "k78_hero_progression_v1",
            "source": validation["source"],
            "notes": [
                "cCharacterLevelTable rows join by CHARACTER_INDEX (2 tier rows per basic character).",
                "cCharacterPromotionTable rows join by CHARACTER_TYPE (tier 0/1); basic-row heroes carry matching rows in .progression.promotion.",
                "cCharacterAwakeningAddStatTable rows join by AWAKENING_ADD_STAT_GROUP (1..3) and level; basic-row heroes carry their group rows in .progression.awakening_add_stats.",
                "cSkillUpgradeTable SKILL_LEVEL_INDEX is 1..15 (skill-level ordinal); it is exported verbatim and not force-joined to individual skills.",
                "cCharacterExpTable has 80 global character-level rows.",
            ],
            "exp_table": parsed["exp"],
            "character_levels": parsed["levels"],
            "promotion": parsed["promotion"],
            "awakening_add_stats": parsed["awakening"],
            "skill_upgrade_costs": parsed["skill_upgrades"],
        }, f, ensure_ascii=False, separators=(",", ":"))

    # Persuasion keys file.
    pers = {code: sorted(keys) for code, keys in sorted(persuasion_by_code.items())}
    with open(out_dir / "k78_persuasion_keys.json", "w", encoding="utf-8") as f:
        json.dump({"schema": "k78_persuasion_keys_v1", "counts": {c: len(v) for c, v in pers.items()},
                   "keys_by_character_code": pers}, f, ensure_ascii=False, indent=1)

    # Localization keys used by the hero pipeline (all 9 locales retained).
    tlv = parsed["tlv"]
    used_keys = set()
    for key in tlv:
        if key.startswith(("CHARACTER_NAME_", "CHARACTER_DESC_", "STANCE_NAME_", "STANCE_DESC_",
                           "SKILL_NAME_", "SKILL_DESC_", "SKILL_HUD_", "PERSUATION_", "UI_CHARACTER_TYPE_",
                           "JOB_NAME_", "UI_HERO_COLLECTION_")):
            used_keys.add(key)
    with open(out_dir / "k78_localization_hero.json", "w", encoding="utf-8") as f:
        json.dump({"schema": "k78_hero_localization_v1", "locale_priority": list(LOCALE_PRIORITY),
                   "locale_index_note": "0..8 TLV locale slots; index 6 is English (Global); fallback order 6,1,2,0.",
                   "keys": {k: tlv[k] for k in sorted(used_keys)}}, f, ensure_ascii=False, indent=1)

    # CSV: hero roster.
    hero_rows = []
    for h in heroes:
        hero_rows.append({
            "roster_number": h["roster_number"] or "",
            "category": h["category"],
            "visible_in_screenshot": h["in_screenshot_visible_roster"],
            "code": h["code"],
            "name": h["name"],
            "character_index": h["character_index"] or "",
            "job": h["job"]["name"] if h["job"] else "",
            "attack_type": h["attack_type"]["name"] if h["attack_type"] else "",
            "gender": h["gender"]["name"] if h["gender"] else "",
            "create_level": h["create_level"] if h["create_level"] is not None else "",
            "desc_en": h["desc_en"],
            "stance_count": h["stance_count"],
            "unique_skill_count": h["unique_skill_count"],
            "active_skill_count": h["active_skill_count"],
            "persuasion_key_count": h["persuasion"]["key_count"],
            "collection_sources": " | ".join(h["collection_sources"]),
            "has_basic_row": h["coverage"]["has_basic_row"],
            "has_resource_row": h["coverage"]["has_resource_row"],
            "has_desc": h["coverage"]["has_character_desc_en"],
            "has_stances": h["coverage"]["has_stances"],
            "has_poses": h["coverage"]["has_poses"],
            "icon_assetkey": h["icon_assetkey"],
            "icon_sprite": h["icon_sprite"],
        })
    write_csv(out_dir / "k78_heroes.csv", list(hero_rows[0].keys()), hero_rows)

    # CSV: stances.
    stance_rows = []
    for h in heroes:
        for st in h["stances"]:
            names = []
            for s in st.get("skills", []):
                sk = s.get("skill", {})
                names.append(sk.get("name_en") or sk.get("skill_code") or str(sk.get("skill_index")))
            passive = st.get("passive_skill")
            stance_rows.append({
                "hero_code": h["code"], "hero_name": h["name"], "category": h["category"],
                "stance_index": st.get("stance_index"), "stance_code": st.get("stance_code", ""),
                "stance_name": st.get("name_en", ""), "attack_range": st.get("attack_range", ""),
                "aspd": st.get("aspd", ""), "mspd": st.get("mspd", ""),
                "cool_time": st.get("cool_time", ""), "stance_use_type": st.get("stance_use_type", ""),
                "sources": " | ".join(st.get("sources", [])),
                "active_skill_count": len(st.get("skills", [])),
                "active_skill_names": " | ".join(names),
                "passive_skill_name": (passive or {}).get("name_en", "") if passive else "",
                "desc_en": st.get("desc_en", ""), "desc_key_present": st.get("desc_key_present_in_tlv", False),
                "icon_assetkey": st.get("icon_assetkey", ""), "icon_sprite": st.get("icon_sprite", ""),
                "basic_status_present": bool(st.get("basic_status")),
            })
    if stance_rows:
        write_csv(out_dir / "k78_stances.csv", list(stance_rows[0].keys()), stance_rows)

    # CSV: skills (unique per hero).
    skill_rows = []
    for h in heroes:
        seen = set()
        for st in h["stances"]:
            for s in st.get("skills", []):
                sk = s["skill"]
                si = sk.get("skill_index")
                if si in seen:
                    continue
                seen.add(si)
                lv1 = (sk.get("levels") or [{}])[0]
                ab = lv1.get("abilities") or []
                skill_rows.append({
                    "hero_code": h["code"], "hero_name": h["name"], "category": h["category"],
                    "stance_index": st.get("stance_index"), "stance_name": st.get("name_en", ""),
                    "slot": s.get("slot", ""), "initial_level": s.get("initial_level", ""),
                    "skill_index": si, "skill_code": sk.get("skill_code", ""),
                    "skill_name": sk.get("name_en", ""), "cooldown": sk.get("cooldown", ""),
                    "level_count": sk.get("level_count", 0),
                    "min_require_character_level": lv1.get("require_character_level", ""),
                    "sp_lv1": lv1.get("spend_sp", ""),
                    "targets_lv1": lv1.get("skill_target_count", ""),
                    "range_lv1": lv1.get("skill_use_distance", ""),
                    "ability_codes_lv1": " | ".join(a.get("ability_code") or "" for a in ab if a.get("ability_code")),
                    "desc_en": sk.get("desc_en", ""),
                    "icon_assetkey": sk.get("skill_icon_assetkey", ""),
                    "icon_sprite": sk.get("skill_icon_sprite", ""),
                })
    if skill_rows:
        write_csv(out_dir / "k78_skills.csv", list(skill_rows[0].keys()), skill_rows)

    # CSV: skill levels (one row per hero skill level).
    level_rows = []
    for h in heroes:
        seen = set()
        for st in h["stances"]:
            for s in st.get("skills", []):
                sk = s["skill"]
                si = sk.get("skill_index")
                if si in seen or sk.get("unresolved"):
                    continue
                seen.add(si)
                for lv in sk.get("levels", []):
                    level_rows.append({
                        "hero_code": h["code"], "hero_name": h["name"], "skill_index": si,
                        "skill_code": sk.get("skill_code", ""), "skill_name": sk.get("name_en", ""),
                        "skill_level_index": lv.get("skill_level_index"),
                        "require_character_level": lv.get("require_character_level"),
                        "spend_sp": lv.get("spend_sp"),
                        "skill_use_distance": lv.get("skill_use_distance"),
                        "skill_target_count": lv.get("skill_target_count"),
                        "skill_length": lv.get("skill_length"),
                        "skill_width": lv.get("skill_width"),
                        "desc_strkey": lv.get("desc_strkey", ""),
                        "desc_en": en_value(parsed["tlv"], lv.get("desc_strkey", "")) if lv.get("desc_strkey") else "",
                        "ability_count": len(lv.get("abilities", [])),
                        "ability_codes": " | ".join(a.get("ability_code") or "" for a in lv.get("abilities", []) if a.get("ability_code")),
                        "ability_type_value_01": " | ".join(str(a.get("ability_type_value_01", "")) for a in lv.get("abilities", [])),
                        "ability_hit_values": " | ".join(str(a.get("ability_hit_value", "")) for a in lv.get("abilities", [])),
                    })
    if level_rows:
        write_csv(out_dir / "k78_skill_levels.csv", list(level_rows[0].keys()), level_rows)

    return {
        "heroes_json": str(out_dir / "k78_heroes.json"),
        "non_roster_json": str(out_dir / "k78_non_roster_characters.json"),
        "progression_json": str(out_dir / "k78_progression.json"),
        "heroes_csv_rows": len(hero_rows),
        "stances_csv_rows": len(stance_rows),
        "skills_csv_rows": len(skill_rows),
        "skill_levels_csv_rows": len(level_rows),
    }


def run(input_path: Path, out_dir: Path, quiet: bool = False):
    raw = input_path.read_bytes()
    heroes, non_roster_records, parsed, validation, persuasion_by_code = build_dataset(raw)
    summary = write_outputs(heroes, non_roster_records, parsed, validation, persuasion_by_code, out_dir)
    if not quiet:
        r = validation["roster"]
        print(f"source: {input_path} ({len(raw)} bytes, sha256 {validation['source']['sha256'][:16]}...)")
        print(f"roster: {r['total']} heroes = {r['starter']} starter + {r['recruit']} recruit + {r['scout']} scout; non-roster localized codes: {r['non_roster_localized_codes']}")
        print(f"visible roster mapped: {validation['visible_roster']['mapped']}/{validation['visible_roster']['screenshot_visible']}; hidden scouts: {validation['visible_roster']['hidden_scout_count']}")
        print(f"stances used: {validation['join_checks']['stances_used']}; heroes without stances: {validation['join_checks']['heroes_without_stances']}")
        print(f"non-roster appendix: {validation['non_roster_appendix']['count']} codes ({validation['non_roster_appendix']['with_stances']} with stances)")
        print(f"outputs: {summary}")
    return validation, summary


def main():
    global ALLOW_CONTENT_DRIFT
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", type=Path, default=DEFAULT_INPUT, help="path to PatchTable_latest.bin")
    ap.add_argument("--out-dir", type=Path, default=DEFAULT_OUT, help="output directory (inside this research folder)")
    ap.add_argument(
        "--allow-content-drift", action="store_true",
        help="Parse header counts instead of fixed reference counts (updater builds).",
    )
    args = ap.parse_args()
    ALLOW_CONTENT_DRIFT = args.allow_content_drift
    run(args.input, args.out_dir)


if __name__ == "__main__":
    main()
