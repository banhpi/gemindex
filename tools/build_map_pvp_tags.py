#!/usr/bin/env python3
"""Build Peace / PvP map tags from the native cMapBasicTable PK_TYPE trigger.

Inputs (read-only):
  PatchTable_latest.bin
    cMapBasicTable   MAP_INDEX, WORLD_ASSETKEY, MAP_TITLE_STRKEY, PK_TYPE, AREA_TYPE
  data/probes/patchtable_full_keys.json
    UIPOPUP_ZONE_*   in-game zone labels (Safe / Conflict / Lawless / Brawl)
    UI_MAP_ZONE_*    in-game zone icon names (SAFE -> SPR_Icon_Zone_Peace)
    MAP_NAME_*       English map names
  data/gem_loot_finder.json, data/map_spawn_regions.json,
  data/rion_dungeon_audit.json
    App map list and each map's title string key for canonical matching.

Output:
  data/map_pvp_tags.json

Tag rule (eNetAreaPkType PK_TYPE):
  SAFE                              -> Peace
  PK, FREE_PK, FREE_PK_ALL, RVR     -> PvP
  NONE                              -> no tag (unresolved for app maps)

Two native records share a world key with an RvR event record
(WORLD_COIMBRACITY_01: 13 SAFE + 9013 RVR; WORLD_REBOLDOEUXBATTLE3_01:
44 SAFE + 9044 RVR). The app map's title string key selects the base map
record. The event record is kept in alternate_records.

Four hidden legacy WORLD_ICON_* app keys have no cMapBasicTable world key.
Their map_string_key resolves to one unique native map record; they are
included as title_key matches so every app map has a tag.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import struct
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PATCHTABLE = ROOT / "PatchTable_latest.bin"
DEFAULT_STRINGS = ROOT / "data" / "probes" / "patchtable_full_keys.json"
DEFAULT_GEM = ROOT / "data" / "gem_loot_finder.json"
DEFAULT_REGIONS = ROOT / "data" / "map_spawn_regions.json"
DEFAULT_RION_AUDIT = ROOT / "data" / "rion_dungeon_audit.json"
DEFAULT_OUT = ROOT / "data" / "map_pvp_tags.json"

SCHEMA = "gem_index.map_pvp_tags.v1"

MAP_NAME_RE = re.compile(rb"MAP_NAME_[A-Za-z0-9_]+")
MAP_TITLE_TEXT_RE = re.compile(r"^MAP_NAME_[A-Za-z0-9_]+$")
HTML_TAG_RE = re.compile(r"<[^>]+>")

PK_NAMES = {
    0: "NONE",
    1: "SAFE",
    2: "FREE_PK",
    3: "PK",
    4: "FREE_PK_ALL",
    5: "RVR",
}
AREA_NAMES = {
    0: "NONE",
    1: "ZONE_CITY",
    2: "ZONE_FIELD",
    3: "INSTANCE_PVP",
    4: "INSTANCE_PVE",
    5: "INSTANCE_GVG",
    6: "ZONE_LIMIT",
    7: "FACTIONWAR_RVR",
    8: "COLONYWAR_RVR",
}
PK_LABEL_KEYS = {
    "SAFE": "UIPOPUP_ZONE_SAFE",
    "FREE_PK": "UIPOPUP_ZONE_FREE_PK",
    "PK": "UIPOPUP_ZONE_PK",
    "FREE_PK_ALL": "UIPOPUP_ZONE_FREE_PK_ALL",
}
PK_ICON_KEYS = {
    "SAFE": "UI_MAP_ZONE_SAFE",
    "FREE_PK": "UI_MAP_ZONE_FREE_PK",
    "PK": "UI_MAP_ZONE_PK",
    "FREE_PK_ALL": "UI_MAP_ZONE_FREE_PK_ALL",
}
RULE = {
    "SAFE": "Peace",
    "FREE_PK": "PvP",
    "PK": "PvP",
    "FREE_PK_ALL": "PvP",
    "RVR": "PvP",
}
PK_TAGS = {code: RULE.get(name) for code, name in PK_NAMES.items()}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
        f.write("\n")


def rel_str(path: Path) -> str:
    try:
        return path.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        pass
    # Staged updater paths live outside ROOT; keep stable logical paths so
    # staged output provenance matches a live rebuild.
    parts = path.as_posix().split("/")
    for index in range(len(parts) - 1, -1, -1):
        if parts[index] == "data":
            return "/".join(parts[index:])
    if path.name == "PatchTable_latest.bin":
        return path.name
    return str(path)


def _read_str8(data: bytes, pos: int) -> tuple[str, int]:
    length = data[pos]
    if pos + 1 + length > len(data):
        raise ValueError("string runs past the data end")
    return data[pos + 1:pos + 1 + length].decode("utf-8", "replace"), pos + 1 + length


def parse_map_record_at(data: bytes, str_start: int):
    """Parse one cMapBasicTable record anchored on its MAP_TITLE_STRKEY.

    The 35 bytes between SECTOR_SIZE and the 12 bounds floats are:
      bool CHECK_SEARCH, bool CHECK_COLLISION, bool DIE_PENALTY,
      sbyte PK_TYPE, sbyte AREA_TYPE, int32 PARTY_TYPE,
      int32 EMERGENCE_TYPE, int32 DISPLAY_EXCEPTION, bool SAVE_POSITION,
      int64 SAVE_POSITION_WAYPOINT_INDEX, bool AFTER_ANNIHILATION_REVIVAL,
      int64 ORIGINAL_MAP_INDEX.
    """
    if str_start < 17:
        return None
    title_len = data[str_start - 1]
    if not (1 <= title_len <= 100):
        return None
    title = data[str_start:str_start + title_len].decode("ascii", "replace")
    if not MAP_TITLE_TEXT_RE.fullmatch(title):
        return None
    record_start = str_start - 17
    map_index, main_map_index = struct.unpack_from("<qq", data, record_start)
    if not (1 <= map_index <= 20000 and 0 <= main_map_index <= 20000):
        return None
    pos = str_start + title_len
    if pos + 12 > len(data):
        return None
    city_type = struct.unpack_from("<i", data, pos)[0]
    worldmap_index = struct.unpack_from("<q", data, pos + 4)[0]
    pos += 12
    try:
        _area_name, pos = _read_str8(data, pos)
        _map_desc, pos = _read_str8(data, pos)
        _city_image, pos = _read_str8(data, pos)
        _tap_image, pos = _read_str8(data, pos)
    except Exception:
        return None
    if pos + 8 > len(data):
        return None
    pos += 8  # MAP_SOUND_INDEX
    try:
        world_asset, pos = _read_str8(data, pos)
        map_asset, pos = _read_str8(data, pos)
    except Exception:
        return None
    if pos + 4 > len(data):
        return None
    sector_size = struct.unpack_from("<i", data, pos)[0]
    pos += 4
    details_start = pos
    zoff = data.find(b"MAP_ZONE_", pos, pos + 160)
    if zoff < 0:
        return None
    zone_len = data[zoff - 1]
    if not (1 <= zone_len <= 100):
        return None
    zone = data[zoff:zoff + zone_len].decode("ascii", "replace")
    if not zone.startswith("MAP_ZONE_"):
        return None
    float_start = zoff - 1 - 48
    if float_start - details_start != 35:
        return None
    details = data[details_start:float_start]
    if any(details[i] not in (0, 1) for i in (0, 1, 2, 17, 26)):
        return None
    pk_code = struct.unpack_from("<b", details, 3)[0]
    area_code = struct.unpack_from("<b", details, 4)[0]
    if pk_code not in PK_NAMES or area_code not in AREA_NAMES:
        return None
    party_type = struct.unpack_from("<i", details, 5)[0]
    emergence_type = struct.unpack_from("<i", details, 9)[0]
    display_exception = struct.unpack_from("<i", details, 13)[0]
    save_waypoint = struct.unpack_from("<q", details, 18)[0]
    original_map_index = struct.unpack_from("<q", details, 27)[0]
    floats = struct.unpack_from("<12f", data, float_start)
    if not all(math.isfinite(v) and abs(v) <= 1_000_000.0 for v in floats):
        return None
    return {
        "record_start": record_start,
        "map_index": map_index,
        "main_map_index": main_map_index,
        "title_key": title,
        "city_type": city_type,
        "worldmap_index": worldmap_index,
        "world_key": world_asset,
        "map_asset_key": map_asset,
        "sector_size": sector_size,
        "check_search": bool(details[0]),
        "check_collision": bool(details[1]),
        "die_penalty": bool(details[2]),
        "pk_type_code": pk_code,
        "pk_type": PK_NAMES[pk_code],
        "tag": PK_TAGS[pk_code],
        "area_type_code": area_code,
        "area_type": AREA_NAMES[area_code],
        "party_type": party_type,
        "emergence_type": emergence_type,
        "display_exception": display_exception,
        "save_position": bool(details[17]),
        "save_position_waypoint_index": save_waypoint,
        "after_annihilation_revival": bool(details[26]),
        "original_map_index": original_map_index,
        "zone_key": zone,
    }


def parse_map_basic(data: bytes) -> list[dict]:
    anchors = []
    for match in MAP_NAME_RE.finditer(data):
        start = match.start()
        if start == 0:
            continue
        if data[start - 1] == match.end() - start:
            anchors.append(start)
    records = []
    for anchor in anchors:
        record = parse_map_record_at(data, anchor)
        if record:
            records.append(record)
    records.sort(key=lambda r: r["map_index"])
    if not records:
        raise RuntimeError("cMapBasicTable parse produced no records")
    first_start = min(r["record_start"] for r in records)
    if first_start < 4:
        raise RuntimeError("cMapBasicTable first record has no header count")
    header_count = struct.unpack_from("<I", data, first_start - 4)[0]
    indexes = [r["map_index"] for r in records]
    if len(set(indexes)) != len(indexes):
        raise RuntimeError("cMapBasicTable duplicate MAP_INDEX")
    if header_count != len(records):
        raise RuntimeError(
            f"cMapBasicTable header count {header_count} != parsed {len(records)}"
        )
    return records


def load_string_records(path: Path) -> dict[str, list[list[str]]]:
    doc = json.loads(path.read_text(encoding="utf-8"))
    records = doc.get("records", []) if isinstance(doc, dict) else []
    by_key: dict[str, list[list[str]]] = defaultdict(list)
    for rec in records:
        key = rec.get("key")
        if not key:
            continue
        strings = [s for s in (rec.get("strings") or []) if isinstance(s, str)]
        if strings:
            by_key[str(key)].append(strings)
    return by_key


def _has_cjk(text: str) -> bool:
    return any(
        0xAC00 <= ord(ch) <= 0xD7AF
        or 0x3040 <= ord(ch) <= 0x30FF
        or 0x4E00 <= ord(ch) <= 0x9FFF
        for ch in text
    )


def english_string(by_key: dict[str, list[list[str]]], key: str) -> str | None:
    """Return the first Latin-script string for a localization key."""
    for strings in by_key.get(key, []):
        for value in strings[:2]:
            text = value.strip()
            if text and not _has_cjk(text):
                return text
    return None


def asset_string(by_key: dict[str, list[list[str]]], key: str) -> str | None:
    for strings in by_key.get(key, []):
        for value in strings:
            text = value.strip()
            if text and " " not in text and not _has_cjk(text):
                return text
    return None


def plain_label(text: str | None) -> str | None:
    if not text:
        return None
    value = HTML_TAG_RE.sub("", text).strip()
    return value or None


def build_pk_types(by_key: dict[str, list[list[str]]]) -> dict[str, dict]:
    pk_types: dict[str, dict] = {}
    for code in (1, 2, 3, 4, 5):
        name = PK_NAMES[code]
        label = None
        icon = None
        if name in PK_LABEL_KEYS:
            raw = english_string(by_key, PK_LABEL_KEYS[name])
            label = plain_label(raw)
            if not label:
                raise RuntimeError(
                    f"localization key {PK_LABEL_KEYS[name]} not found for PK_TYPE {name}"
                )
        if name in PK_ICON_KEYS:
            icon = asset_string(by_key, PK_ICON_KEYS[name])
            if not icon:
                raise RuntimeError(
                    f"localization key {PK_ICON_KEYS[name]} not found for PK_TYPE {name}"
                )
        pk_types[name] = {
            "code": code,
            "tag": PK_TAGS[code],
            "zone_label": label,
            "icon_asset": icon,
        }
    return pk_types


def load_app_maps(
    gem_path: Path,
    regions_path: Path,
    rion_path: Path,
) -> dict[str, dict]:
    app: dict[str, dict] = {}

    def add(world_key: str, name_en, title_key, source: str, map_index=None):
        if not world_key:
            return
        entry = app.setdefault(
            world_key,
            {"world_key": world_key, "name_en": None, "title_key": None, "map_index": None, "sources": []},
        )
        if name_en and not entry["name_en"]:
            entry["name_en"] = name_en
        if title_key and not entry["title_key"]:
            entry["title_key"] = title_key
        if map_index is not None and entry["map_index"] is None:
            entry["map_index"] = map_index
        if source not in entry["sources"]:
            entry["sources"].append(source)

    if gem_path.is_file():
        gem = json.loads(gem_path.read_text(encoding="utf-8"))
        for mp in gem.get("maps", []):
            add(
                mp.get("world_key"),
                mp.get("name_en") or mp.get("name"),
                mp.get("map_string_key"),
                "gem_loot_finder",
            )
    if regions_path.is_file():
        regions = json.loads(regions_path.read_text(encoding="utf-8"))
        for wk, mp in (regions.get("maps") or {}).items():
            label = (mp.get("label") or {}).get("display_name") if isinstance(mp, dict) else None
            add(
                wk,
                label,
                None,
                "map_spawn_regions",
                mp.get("map_index") if isinstance(mp, dict) else None,
            )
    if rion_path.is_file():
        rion = json.loads(rion_path.read_text(encoding="utf-8"))
        for wk, mp in (rion.get("maps") or {}).items():
            add(
                wk,
                mp.get("name_en"),
                mp.get("title_key"),
                "rion_dungeon_audit",
                mp.get("map_index"),
            )
    return app


def compact_record(record: dict, pk_types: dict[str, dict], name_en: str | None = None) -> dict:
    info = pk_types.get(record["pk_type"], {})
    out = {
        "map_index": record["map_index"],
        "title_key": record["title_key"],
        "world_key": record["world_key"],
        "pk_type": record["pk_type"],
        "pk_type_code": record["pk_type_code"],
        "tag": record["tag"],
        "area_type": record["area_type"],
        "area_type_code": record["area_type_code"],
        "zone_label": info.get("zone_label"),
        "icon_asset": info.get("icon_asset"),
    }
    if name_en:
        out["name_en"] = name_en
    return out


def ordered_counts(counter: Counter, order: list[str]) -> dict[str, int]:
    return {key: int(counter[key]) for key in order if counter.get(key)}


def build_document(
    patchtable: Path,
    strings_path: Path,
    gem_path: Path,
    regions_path: Path,
    rion_path: Path,
) -> dict:
    data = patchtable.read_bytes()
    records = parse_map_basic(data)
    by_key = load_string_records(strings_path)
    pk_types = build_pk_types(by_key)

    native_records = []
    for record in records:
        name = plain_label(english_string(by_key, record["title_key"]))
        native_records.append(compact_record(record, pk_types, name))

    by_world: dict[str, list[dict]] = defaultdict(list)
    by_title: dict[str, list[dict]] = defaultdict(list)
    for record in records:
        by_world[record["world_key"]].append(record)
        by_title[record["title_key"]].append(record)

    app = load_app_maps(gem_path, regions_path, rion_path)
    maps: dict[str, dict] = {}
    unresolved: list[dict] = []
    alias_keys: list[str] = []
    duplicate_world_keys: list[str] = []

    for world_key in sorted(app):
        meta = app[world_key]
        title_key = meta.get("title_key")
        candidates = by_world.get(world_key, [])
        chosen = None
        match = None
        alternates: list[dict] = []
        if candidates:
            if len(candidates) == 1:
                chosen = candidates[0]
                match = "world_key"
            else:
                duplicate_world_keys.append(world_key)
                title_matches = [r for r in candidates if title_key and r["title_key"] == title_key]
                if len(title_matches) == 1:
                    chosen = title_matches[0]
                    match = "world_key+title_key"
                else:
                    non_rvr = [r for r in candidates if r["pk_type"] != "RVR"]
                    pool = non_rvr or candidates
                    chosen = sorted(pool, key=lambda r: r["map_index"])[0]
                    match = "world_key+lowest_map_index"
                alternates = [
                    compact_record(r, pk_types, plain_label(english_string(by_key, r["title_key"])))
                    for r in candidates
                    if r["map_index"] != chosen["map_index"]
                ]
        elif title_key:
            title_matches = by_title.get(title_key, [])
            if len(title_matches) == 1:
                chosen = title_matches[0]
                match = "title_key"
                alias_keys.append(world_key)
            else:
                unresolved.append({
                    "world_key": world_key,
                    "title_key": title_key,
                    "reason": (
                        "ambiguous title_key matches: "
                        + ", ".join(str(r["map_index"]) for r in title_matches)
                        if title_matches else "no cMapBasicTable record"
                    ),
                })
        else:
            unresolved.append({
                "world_key": world_key,
                "title_key": None,
                "reason": "no cMapBasicTable world_key or title_key",
            })

        if chosen is None:
            continue

        info = pk_types.get(chosen["pk_type"], {})
        if not chosen["tag"]:
            unresolved.append({
                "world_key": world_key,
                "title_key": title_key,
                "reason": f"PK_TYPE {chosen['pk_type']} has no Peace/PvP tag",
            })
            continue

        title_name = plain_label(english_string(by_key, chosen["title_key"]))
        entry = {
            "world_key": world_key,
            "name_en": meta.get("name_en") or title_name or chosen["title_key"],
            "map_index": chosen["map_index"],
            "title_key": chosen["title_key"],
            "match": match,
            "tag": chosen["tag"],
            "pk_type": chosen["pk_type"],
            "pk_type_code": chosen["pk_type_code"],
            "pk_zone_label": info.get("zone_label"),
            "pk_icon_asset": info.get("icon_asset"),
            "area_type": chosen["area_type"],
            "area_type_code": chosen["area_type_code"],
        }
        if alternates:
            entry["alternate_records"] = alternates
        maps[world_key] = entry

    native_pk_counts = Counter(r["pk_type"] for r in native_records)
    native_tag_counts = Counter(r["tag"] for r in native_records if r["tag"])
    app_pk_counts = Counter(m["pk_type"] for m in maps.values())
    app_tag_counts = Counter(m["tag"] for m in maps.values())

    native_world_counts = Counter(r["world_key"] for r in native_records)
    duplicates = sorted(wk for wk, count in native_world_counts.items() if count > 1)

    return {
        "schema": SCHEMA,
        "generated_by": "tools/build_map_pvp_tags.py",
        "source": {
            "patchtable": rel_str(patchtable),
            "patchtable_sha256": sha256_file(patchtable),
            "table": "cMapBasicTable",
            "record_count": len(records),
            "tag_field": "PK_TYPE",
            "tag_enum": "eNetAreaPkType",
            "area_field": "AREA_TYPE",
            "area_enum": "eNetAreaType",
            "zone_label_keys": "UIPOPUP_ZONE_*",
            "zone_icon_keys": "UI_MAP_ZONE_*",
            "strings": rel_str(strings_path),
            "app_inputs": [
                rel_str(p) for p in (gem_path, regions_path, rion_path) if p.is_file()
            ],
        },
        "rules": RULE,
        "pk_types": pk_types,
        "summary": {
            "native_records": len(native_records),
            "native_pk_counts": ordered_counts(native_pk_counts, ["SAFE", "PK", "FREE_PK", "FREE_PK_ALL", "RVR", "NONE"]),
            "native_tag_counts": ordered_counts(native_tag_counts, ["Peace", "PvP"]),
            "app_maps": len(app),
            "tagged_app_maps": len(maps),
            "app_pk_counts": ordered_counts(app_pk_counts, ["SAFE", "PK", "FREE_PK", "FREE_PK_ALL", "RVR", "NONE"]),
            "app_tag_counts": ordered_counts(app_tag_counts, ["Peace", "PvP"]),
            "title_key_aliases": len(alias_keys),
            "duplicate_native_world_keys": duplicates,
            "unresolved": len(unresolved),
        },
        "maps": maps,
        "unresolved": unresolved,
        "native_records": native_records,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--input", "--patchtable", dest="patchtable", type=Path, default=DEFAULT_PATCHTABLE)
    ap.add_argument("--strings", type=Path, default=DEFAULT_STRINGS)
    ap.add_argument("--gem", type=Path, default=DEFAULT_GEM)
    ap.add_argument("--regions", type=Path, default=DEFAULT_REGIONS)
    ap.add_argument("--rion-audit", type=Path, default=DEFAULT_RION_AUDIT)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = ap.parse_args(argv)

    doc = build_document(args.patchtable, args.strings, args.gem, args.regions, args.rion_audit)
    write_json(args.out, doc)
    s = doc["summary"]
    print(
        f"cMapBasicTable records: {s['native_records']} "
        f"({s['native_pk_counts']})"
    )
    print(
        f"app maps tagged: {s['tagged_app_maps']}/{s['app_maps']} "
        f"({s['app_tag_counts']}); aliases: {s['title_key_aliases']}; "
        f"unresolved: {s['unresolved']}"
    )
    print(f"Wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
