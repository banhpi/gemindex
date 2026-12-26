#!/usr/bin/env python3
"""
Build data/research/wiki_decoder.json from 50 cached wiki_auto_fetch pages
plus gem_entities.json.

Produces a read-only research artifact that lets future patch analysis
interpret PatchTable.bin spawn rows and validate map->monster assignments
without fetching live wiki pages.

Decoder mappings built:
  1. internal_name (String_Key) -> Monster_ID(s)          [via gem_entities.json]
  2. wiki slug -> world_key                               [via map name match]
  3. world_key -> level_band                              [wiki + gem_entities]
  4. world_key -> zone_spawn_expectations                 [wiki mc.mons + zn]
  5. item_id -> zone list (drop locations)                [wiki drops]

No canonical files are modified. All output isolated under data/research/.
"""

from __future__ import annotations

import json
import re
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("C:/Users/Ian/OneDrive/Documents/GitHub/GemMiner")
CACHE_DIR = ROOT / "data" / "research" / "wiki_cache"
OUTPUT_PATH = ROOT / "data" / "research" / "wiki_decoder.json"


def slugify(name: str) -> str:
    s = name.lower().strip()
    s = re.sub(r"[^a-z0-9]+", "-", s)
    s = re.sub(r"-+", "-", s).strip("-")
    return s


def parse_level(level_value, fallback_min=None, fallback_max=None):
    if level_value is None:
        return (fallback_min, fallback_max)
    if isinstance(level_value, int):
        return (level_value, level_value)
    if isinstance(level_value, str):
        s = level_value.strip()
        m = re.match(r"(\d+)\s*~\s*(\d+)", s)
        if m:
            return (int(m.group(1)), int(m.group(2)))
        m = re.match(r"(\d+)", s)
        if m:
            v = int(m.group(1))
            return (v, v)
    return (fallback_min, fallback_max)


def build_decoder() -> dict:
    # ── Load gem_entities.json ──
    ge_path = ROOT / "gem_entities.json"
    ge = json.loads(ge_path.read_text(encoding="utf-8"))
    monsters = ge.get("monsters", []) if isinstance(ge, dict) else ge
    maps = ge.get("maps", []) if isinstance(ge, dict) else []

    # internal_name (String_Key) -> list of monster dicts
    string_key_to_monsters: dict[str, list[dict]] = defaultdict(list)
    for m in monsters:
        if not isinstance(m, dict):
            continue
        sk = m.get("String_Key")
        if sk:
            string_key_to_monsters[str(sk)].append(m)

    # world_key -> map info
    world_key_to_map: dict[str, dict] = {}
    for m in maps:
        if not isinstance(m, dict):
            continue
        wk = m.get("World_Key")
        if wk:
            world_key_to_map[str(wk)] = m

    # ── Load cached wiki pages ──
    json_files = sorted(
        f for f in CACHE_DIR.glob("*.json") if f.name != "fetch_index.json"
    )

    # Decoder accumulators
    internal_name_to_ids: dict[str, set[int]] = defaultdict(set)
    wiki_slug_to_world_key: dict[str, str] = {}
    world_key_to_level_band: dict[str, list[int]] = {}
    world_key_to_zones: dict[str, dict[str, list[dict]]] = defaultdict(
        lambda: defaultdict(list)
    )
    item_id_to_zones: dict[int, set[str]] = defaultdict(set)

    maps_processed = 0
    maps_with_data = 0
    internal_names_seen: set[str] = set()

    for jf in json_files:
        try:
            data = json.loads(jf.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue

        if data.get("error") or data.get("fetch_status") != "ok":
            continue

        maps_processed += 1
        map_name = data.get("name")
        world_key = data.get("world_key")
        slug = data.get("slug") or slugify(map_name or "")

        if not map_name or not world_key:
            continue

        maps_with_data += 1

        # slug -> world_key
        if slug:
            wiki_slug_to_world_key[slug] = world_key

        # mc.mons - top-level monster list (dicts with name/grade/level/internal_name)
        for mo in data.get("monsters", []) or []:
            if not isinstance(mo, dict):
                continue
            w_name = mo.get("name")
            grade = mo.get("grade")
            level = mo.get("level")
            internal_name = mo.get("internal_name")
            if not internal_name:
                continue
            internal_names_seen.add(str(internal_name))
            lmin, lmax = parse_level(level)
            band = [lmin, lmax] if lmin is not None and lmax is not None else None

            # Match internal_name (String_Key) -> Monster_ID(s)
            matched_ids = set()
            for m in string_key_to_monsters.get(str(internal_name), []):
                matched_ids.add(int(m["Monster_ID"]))
            for mid in matched_ids:
                internal_name_to_ids[str(internal_name)].add(mid)

            # Update level band for this world_key
            if world_key and band:
                cur = world_key_to_level_band.get(world_key)
                if cur is None:
                    world_key_to_level_band[world_key] = band
                else:
                    cur[0] = min(cur[0], band[0])
                    cur[1] = max(cur[1], band[1])

            # Resolve mc.mons display name from internal_name (String_Key).
            # The cached mc.mons 'name' holds the image path (field-index defect);
            # preserve it raw and use the catalog display name for 'name'.
            catalog_names = sorted(
                {
                    str(m.get("Monster_Name_EN"))
                    for m in string_key_to_monsters.get(str(internal_name), [])
                    if m.get("Monster_Name_EN")
                }
            )
            resolved_name = catalog_names[0] if catalog_names else None

            # Zone spawn expectations (top-level mc.mons are not zone-scoped)
            if world_key:
                world_key_to_zones[world_key]["__global__"].append({
                    "name": resolved_name,
                    "internal_name": str(internal_name),
                    "grade": grade,
                    "level_min": lmin,
                    "level_max": lmax,
                    "source": "mc.mons",
                    "raw_cache_name": w_name,
                    "image": w_name,
                    "name_source": (
                        "internal_name->gem_entities" if resolved_name else "unresolved"
                    ),
                })

        # zones[*].monsters - zone-scoped spawns (dicts)
        for z in data.get("zones", []) or []:
            if not isinstance(z, dict):
                continue
            zone_name = z.get("name")
            zone_level = z.get("level_range")
            z_lmin, z_lmax = parse_level(zone_level)
            if not world_key or not zone_name:
                continue
            for zm in z.get("monsters", []) or []:
                if not isinstance(zm, dict):
                    continue
                zm_internal = zm.get("internal_name")
                zm_name = zm.get("name")
                zm_level = zm.get("level")
                zm_grade = zm.get("grade")
                zm_type = zm.get("type")
                zm_drops = zm.get("drops") or []
                if not zm_internal:
                    continue
                internal_names_seen.add(str(zm_internal))
                zlmin, zlmax = parse_level(zm_level, z_lmin, z_lmax)

                # Match internal_name -> Monster_ID(s)
                matched_ids = set()
                for m in string_key_to_monsters.get(str(zm_internal), []):
                    matched_ids.add(int(m["Monster_ID"]))
                for mid in matched_ids:
                    internal_name_to_ids[str(zm_internal)].add(mid)

                # Update level band
                band = [zlmin, zlmax] if zlmin is not None and zlmax is not None else None
                if band:
                    cur = world_key_to_level_band.get(world_key)
                    if cur is None:
                        world_key_to_level_band[world_key] = band
                    else:
                        cur[0] = min(cur[0], band[0])
                        cur[1] = max(cur[1], band[1])

                world_key_to_zones[world_key][zone_name].append({
                    "name": zm_name,
                    "internal_name": str(zm_internal),
                    "grade": zm_grade,
                    "level_min": zlmin,
                    "level_max": zlmax,
                    "type": zm_type,
                    "source": "zone",
                })

                # Drop item -> zone mapping
                for item_id in zm_drops:
                    if item_id is None:
                        continue
                    try:
                        iid = int(item_id)
                    except (TypeError, ValueError):
                        continue
                    item_id_to_zones[iid].add(zone_name)

        # bosses (dicts)
        for b in data.get("bosses", []) or []:
            if not isinstance(b, dict):
                continue
            b_internal = b.get("internal_name")
            b_name = b.get("name")
            b_level = b.get("level")
            b_type = b.get("type")
            b_role = b.get("role")
            if not b_internal:
                continue
            internal_names_seen.add(str(b_internal))
            blmin, blmax = parse_level(b_level)
            matched_ids = set()
            for m in string_key_to_monsters.get(str(b_internal), []):
                matched_ids.add(int(m["Monster_ID"]))
            for mid in matched_ids:
                internal_name_to_ids[str(b_internal)].add(mid)

            band = [blmin, blmax] if blmin is not None and blmax is not None else None
            if band and world_key:
                cur = world_key_to_level_band.get(world_key)
                if cur is None:
                    world_key_to_level_band[world_key] = band
                else:
                    cur[0] = min(cur[0], band[0])
                    cur[1] = max(cur[1], band[1])

            if world_key:
                world_key_to_zones[world_key]["__bosses__"].append({
                    "name": b_name,
                    "internal_name": str(b_internal),
                    "level_min": blmin,
                    "level_max": blmax,
                    "type": b_type,
                    "role": b_role,
                    "source": "boss",
                })

        # drops - item_id -> zones (dicts)
        for d in data.get("drops", []) or []:
            if not isinstance(d, dict):
                continue
            item_id = d.get("item_id")
            zones_str = d.get("zones")
            if item_id is None or not zones_str:
                continue
            try:
                iid = int(item_id)
            except (TypeError, ValueError):
                continue
            if isinstance(zones_str, str):
                for zn in zones_str.split(","):
                    zn = zn.strip()
                    if zn:
                        item_id_to_zones[iid].add(zn)

    # ── Convert sets to sorted lists for JSON serialization ──
    internal_name_to_ids_sorted = {
        k: sorted(v) for k, v in internal_name_to_ids.items()
    }
    item_id_to_zones_sorted = {
        str(k): sorted(v) for k, v in item_id_to_zones.items()
    }
    world_key_to_zones_sorted = {}
    for wk, zdict in world_key_to_zones.items():
        world_key_to_zones_sorted[wk] = {
            zn: sorted(v, key=lambda x: (x.get("name") or "", x.get("internal_name") or ""))
            for zn, v in zdict.items()
        }

    # ── Resolve internal_name -> Monster_ID detail with level band ──
    internal_name_detail: dict[str, dict] = {}
    for iname, ids in internal_name_to_ids_sorted.items():
        id_list = sorted(ids)
        candidates = []
        for mid in id_list:
            for m in string_key_to_monsters.get(iname, []):
                if int(m["Monster_ID"]) == mid:
                    candidates.append({
                        "id": mid,
                        "name": m.get("Monster_Name_EN"),
                        "level": m.get("Level"),
                        "grade": m.get("Grade"),
                        "drop_group_id": m.get("Drop_Group_ID"),
                    })
                    break
        internal_name_detail[iname] = {
            "candidate_ids": id_list,
            "candidates": candidates,
            "ambiguous": len(id_list) > 1,
        }

    decoder = {
        "task": "K54+ Wiki Decoder",
        "description": "Decoder mappings from cached wiki map pages to enable "
                       "future patch analysis without live wiki fetches.",
        "canonical_data_modified": False,
        "source_cache_dir": str(CACHE_DIR),
        "source_gem_entities": str(ge_path),
        "built_at": datetime.now(timezone.utc).isoformat(),
        "summary": {
            "wiki_maps_fetched": maps_processed,
            "wiki_maps_with_data": maps_with_data,
            "internal_names_seen": len(internal_names_seen),
            "internal_names_resolved": len(internal_name_detail),
            "slug_to_world_key_mappings": len(wiki_slug_to_world_key),
            "world_keys_with_level_band": len(world_key_to_level_band),
            "world_keys_with_zone_spawns": len(world_key_to_zones_sorted),
            "item_id_to_zones_mappings": len(item_id_to_zones_sorted),
        },
        "internal_name_to_candidate_ids": internal_name_to_ids_sorted,
        "internal_name_detail": internal_name_detail,
        "wiki_slug_to_world_key": wiki_slug_to_world_key,
        "world_key_to_level_band": world_key_to_level_band,
        "world_key_to_zone_spawns": world_key_to_zones_sorted,
        "item_id_to_zones": item_id_to_zones_sorted,
        "unresolved_internal_names": sorted(
            n for n in internal_names_seen
            if n not in string_key_to_monsters
        ),
    }

    return decoder


def main() -> int:
    if not CACHE_DIR.is_dir():
        print(f"ERROR: Wiki cache dir not found: {CACHE_DIR}")
        print("Run tools/wiki_auto_fetch.py --all first.")
        return 1

    decoder = build_decoder()

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(
        json.dumps(decoder, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    s = decoder["summary"]
    print(f"Wiki decoder built: {OUTPUT_PATH}")
    print(f"  Wiki maps with data: {s['wiki_maps_with_data']}")
    print(f"  Internal names seen: {s['internal_names_seen']}")
    print(f"  Internal names resolved: {s['internal_names_resolved']}")
    print(f"  Slug->world_key mappings: {s['slug_to_world_key_mappings']}")
    print(f"  World keys with level band: {s['world_keys_with_level_band']}")
    print(f"  World keys with zone spawns: {s['world_keys_with_zone_spawns']}")
    print(f"  Item->zones mappings: {s['item_id_to_zones_mappings']}")
    print(f"  Unresolved internal names: {len(decoder['unresolved_internal_names'])}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
