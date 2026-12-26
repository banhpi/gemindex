#!/usr/bin/env python3
"""
K54+ Wiki + Internal Data Correlation Script for GEM monster→map relationships.

Loads all local data, builds internal evidence per monster→map relationship,
and provides correlation logic for cross-referencing with wiki spawn data.

Outputs candidates_temp.json with full signal breakdowns for manual spot-check.
Does NOT modify any canonical data.

Key design decisions:
- 192 monster names have multiple IDs in gem_entities.json. We match wiki names
  to IDs by level band, not just by exact name match.
- Wiki spawn data is version-stable (confirmed by playing both versions).
- Wiki is corroborating evidence only - never auto-promotes to VERIFIED.
- K54 principle: base_monster_ids / verified_monster_ids are NOT proof of
  current gameplay presence.
"""

import json
import re
import sys
from pathlib import Path
from collections import defaultdict

ROOT = Path("C:/Users/Ian/OneDrive/Documents/GitHub/GemMiner")

# ═════════════════════════════════════════════════════════════════════════════
# LOAD LOCAL DATA
# ═════════════════════════════════════════════════════════════════════════════

print("Loading local data...")

# gem_entities.json - master monster and map catalog
ge = json.load(open(ROOT / "gem_entities.json", encoding="utf-8"))
entities_monsters = ge["monsters"]
entities_maps = ge["maps"]

id_to_monster = {m["Monster_ID"]: m for m in entities_monsters}
id_to_name = {m["Monster_ID"]: m["Monster_Name_EN"] for m in entities_monsters}
world_key_to_map = {m["World_Key"]: m for m in entities_maps if m.get("World_Key")}
map_name_to_world_key = {m["Map_Name_EN"]: m["World_Key"] for m in entities_maps}

# name_to_ids: monster_name -> list of {id, level, drop_group_id, grade}
# 192 names have multiple IDs - we need all of them
name_to_ids = defaultdict(list)
for m in entities_monsters:
    name_to_ids[m["Monster_Name_EN"]].append({
        "id": m["Monster_ID"],
        "level": m.get("Level"),
        "drop_group_id": m.get("Drop_Group_ID"),
        "grade": m.get("Grade"),
    })

print(f"  Monsters: {len(entities_monsters)}")
print(f"  Maps: {len(entities_maps)}")
print(f"  Names with multiple IDs: {sum(1 for v in name_to_ids.values() if len(v) > 1)}")

# monster_map_exact.json - screenshot-verified relationships
mme = json.load(open(ROOT / "data/monster_map_exact.json", encoding="utf-8"))
exact_regions = mme.get("regions", [])

# Build: world_key -> set of monster_ids with status=verified
exact_verified = defaultdict(set)
exact_verified_by_region = defaultdict(dict)
exact_level_bands = {}

for r in exact_regions:
    wk = r.get("world_key")
    if not wk:
        continue
    level_range = r.get("monster_level_range", [])
    if level_range and len(level_range) == 2:
        if wk not in exact_level_bands:
            exact_level_bands[wk] = [level_range[0], level_range[1]]
        else:
            exact_level_bands[wk][0] = min(exact_level_bands[wk][0], level_range[0])
            exact_level_bands[wk][1] = max(exact_level_bands[wk][1], level_range[1])
    
    region_name = r.get("name_en", "unknown")
    ids = set()
    for mon in r.get("monsters", []):
        if mon.get("status") == "verified" and mon.get("monster_id"):
            ids.add(mon["monster_id"])
    exact_verified[wk] |= ids
    exact_verified_by_region[wk][region_name] = ids

print(f"  Exact verified relationships: {sum(len(v) for v in exact_verified.values())} across {len(exact_verified)} maps")

# monster_map_complete.json - complete rosters per map
mmc = json.load(open(ROOT / "data/monster_map_complete.json", encoding="utf-8"))
complete_maps = mmc.get("maps", {})

print(f"  Complete maps: {len(complete_maps)}")

# patchtable_records_full.json - raw spawn rows
patch_data = json.load(open(ROOT / "data/patchtable_records_full.json", encoding="utf-8"))
patch_records = patch_data.get("records") or patch_data.get("patch_records") or []

# Build: map_index -> set of monster_index
patch_by_map_index = defaultdict(set)
patch_record_lookup = {}
for rec in patch_records:
    if not isinstance(rec, dict):
        continue
    mi = rec.get("map_index")
    mid = rec.get("monster_index")
    if mi is not None and mid is not None:
        patch_by_map_index[int(mi)].add(int(mid))
        patch_record_lookup[(int(mi), int(mid))] = rec

# map_map entries: map_index -> world_key + confidence
mbp = json.load(open(ROOT / "data/monster_map_base_and_patch.json", encoding="utf-8"))
map_map_entries = mbp.get("map_map", [])

map_index_to_wk = {}
map_index_to_confidence = {}
for entry in map_map_entries:
    if not isinstance(entry, dict):
        continue
    mi = entry.get("patch_map_index")
    wk = entry.get("base_map_key")
    conf = entry.get("confidence", "unknown")
    if mi is not None and wk:
        map_index_to_wk[int(mi)] = wk
        map_index_to_confidence[int(mi)] = conf

# world_key -> patch monster_ids
wk_patch_monsters = defaultdict(set)
wk_patch_confidence = {}
for mi, mids in patch_by_map_index.items():
    wk = map_index_to_wk.get(mi)
    if wk:
        wk_patch_monsters[wk] |= mids
        wk_patch_confidence[wk] = map_index_to_confidence.get(mi, "unknown")

print(f"  Patch table records: {len(patch_records)}")
print(f"  Map index mappings: {len(map_index_to_wk)}")
print(f"  World keys with patch monsters: {len(wk_patch_monsters)}")

# unknown_patch_map_candidates.json - K4 high-confidence candidates
upc_data = json.load(open(ROOT / "data/unknown_patch_map_candidates.json", encoding="utf-8"))
upc_candidates = upc_data.get("candidates", [])
print(f"  Unknown patch candidates: {len(upc_candidates)}")

# Add K4 candidates to patch index
for cand in upc_candidates:
    if not isinstance(cand, dict):
        continue
    if str(cand.get("classification", "")).upper() != "VERIFIED":
        continue
    mi = cand.get("map_index")
    wk = cand.get("world_key")
    if mi is None or not wk:
        continue
    map_index_to_wk.setdefault(int(mi), wk)
    map_index_to_confidence.setdefault(int(mi), "high")
    for mid in cand.get("monster_ids") or []:
        try:
            patch_by_map_index.setdefault(int(mi), set()).add(int(mid))
            wk_patch_monsters.setdefault(wk, set()).add(int(mid))
            wk_patch_confidence[wk] = "high"
        except (TypeError, ValueError):
            continue

# ═════════════════════════════════════════════════════════════════════════════
# CLASSIFICATION CONSTANTS
# ═════════════════════════════════════════════════════════════════════════════

CLASS_VERIFIED = "VERIFIED"
CLASS_INFERRED = "INFERRED"
CLASS_CANDIDATE = "CANDIDATE"
CLASS_UNRESOLVED = "UNRESOLVED"
CLASS_CONFLICT = "CONFLICT"
CLASS_BASE_ROSTER = "BASE_ROSTER"

STRENGTH_DIRECT_SCREENSHOT = "DIRECT_SCREENSHOT"
STRENGTH_PATCH_RAW_SOURCE = "PATCH_RAW_SOURCE"
STRENGTH_PATCH_RAW_SOURCE_BASEROSTER = "PATCH_RAW_SOURCE_BASEROSTER"
STRENGTH_BASE_ROSTER_IMPORTED = "BASE_ROSTER_IMPORTED"
STRENGTH_PATCH_INFERRED_JOIN = "PATCH_INFERRED_JOIN"
STRENGTH_UNRESOLVED = "UNRESOLVED"
STRENGTH_WIKI_ONLY = "WIKI_ONLY"
STRENGTH_WIKI_PATCH = "WIKI_PATCH"

REL_MAP_MONSTER = "map_monster"

# ═════════════════════════════════════════════════════════════════════════════
# HELPER FUNCTIONS
# ═════════════════════════════════════════════════════════════════════════════

def get_monster_info(mid):
    """Get full info dict for a monster ID."""
    return id_to_monster.get(mid, {})

def get_monster_level(mid):
    """Get level from gem_entities for a monster ID."""
    info = id_to_monster.get(mid, {})
    return info.get("Level")

def get_monster_drop_group(mid):
    """Get Drop_Group_ID from gem_entities."""
    info = id_to_monster.get(mid, {})
    return info.get("Drop_Group_ID")

def get_monster_grade(mid):
    """Get Grade from gem_entities."""
    info = id_to_monster.get(mid, {})
    return info.get("Grade")

def get_map_level_band(wk):
    """Get level band for a world_key from exact data."""
    return exact_level_bands.get(wk)

def level_in_band(level, band):
    """Check if a level fits within a map's level band."""
    if level is None or band is None:
        return False
    return band[0] <= level <= band[1]

def expand_wiki_name_to_ids(monster_name, level_band=None):
    """
    Given a wiki monster name, return all matching IDs from gem_entities.
    If level_band is provided, filter to IDs whose level falls within it.
    Returns list of {id, level, drop_group_id, grade}.
    """
    matches = name_to_ids.get(monster_name, [])
    if level_band is None:
        return matches
    return [m for m in matches if level_in_band(m["level"], level_band)]


def classify_internal_relationship(wk, mid, map_data):
    """
    Classify one internal map→monster relationship by actual evidence strength.
    Returns (classification, strength, limitations, signals_dict).
    """
    signals = {
        "screenshot_verified": False,
        "in_base_monster_ids": False,
        "in_verified_monster_ids": False,
        "in_patch_table": False,
        "patch_confidence": None,
        "level_in_band": False,
        "drop_group_overlap": False,
    }
    
    exact_ids = exact_verified.get(wk, set())
    map_data = map_data or {}
    base_ids = set(map_data.get("base_monster_ids") or [])
    verified_ids = set(map_data.get("verified_monster_ids") or [])
    
    signals["screenshot_verified"] = mid in exact_ids
    signals["in_base_monster_ids"] = mid in base_ids
    signals["in_verified_monster_ids"] = mid in verified_ids
    
    patch_mids = wk_patch_monsters.get(wk, set())
    signals["in_patch_table"] = mid in patch_mids
    signals["patch_confidence"] = wk_patch_confidence.get(wk, "unknown")
    
    # Level band check
    level = get_monster_level(mid)
    band = get_map_level_band(wk)
    signals["level_in_band"] = level_in_band(level, band)
    
    # Classification logic (K54: base_monster_ids is NOT proof of current presence)
    if mid in exact_ids:
        return CLASS_VERIFIED, STRENGTH_DIRECT_SCREENSHOT, None, signals
    
    if mid in base_ids:
        if mid in patch_mids and signals["patch_confidence"] in ("high", "medium"):
            return CLASS_INFERRED, STRENGTH_PATCH_RAW_SOURCE_BASEROSTER, \
                "Base roster entry corroborated by PatchTable raw rows", signals
        return CLASS_BASE_ROSTER, STRENGTH_BASE_ROSTER_IMPORTED, \
            "Base roster / imported reference only; not screenshot-verified", signals
    
    if mid in patch_mids:
        if signals["patch_confidence"] == "high":
            return CLASS_INFERRED, STRENGTH_PATCH_RAW_SOURCE, \
                "PatchTable raw spawn rows with high-confidence map mapping", signals
        return CLASS_INFERRED, STRENGTH_PATCH_INFERRED_JOIN, \
            "Patch-inferred join (medium/low confidence)", signals
    
    return CLASS_UNRESOLVED, STRENGTH_UNRESOLVED, "No internal evidence", signals


# ═════════════════════════════════════════════════════════════════════════════
# WIKI DATA STRUCTURES (populated by fetching wiki pages)
# ═════════════════════════════════════════════════════════════════════════════

# wiki_monster_maps: monster_name -> list of {"map_name": str, "level_min": int, "level_max": int, "zone": str, "wiki_url": str}
wiki_monster_maps = defaultdict(list)

# wiki_map_monsters: map_name -> set of monster_names (from wiki map pages)
wiki_map_monsters = defaultdict(set)

# Track which wiki pages we've fetched
wiki_fetch_log = []

def add_wiki_monster_map(monster_name, map_name, level_min=None, level_max=None, zone=None, wiki_url=None):
    """Record that a wiki monster page lists this map as a spawn location."""
    wiki_monster_maps[monster_name].append({
        "map_name": map_name,
        "level_min": level_min,
        "level_max": level_max,
        "zone": zone,
        "wiki_url": wiki_url,
    })
    wiki_map_monsters[map_name].add(monster_name)


def load_wiki_data_from_json(path, default_map_name=None):
    """Load previously saved wiki correlation data from JSON."""
    global wiki_monster_maps, wiki_map_monsters
    data = json.load(open(path, encoding="utf-8"))
    
    # Handle the monsters structure from our saved correlation file
    monsters_section = data.get("monsters")
    if isinstance(monsters_section, dict):
        map_name = default_map_name or data.get("map", "Unknown Map")
        for mon_name, info in monsters_section.items():
            if isinstance(info, dict) and info.get("wiki_confirmed"):
                add_wiki_monster_map(
                    mon_name, map_name,
                    level_min=None, level_max=None, zone=None,
                    wiki_url=f"https://gemobile.wiki/en/monsters/{mon_name.lower().replace(' ', '-')}/"
                )
    
    # Also try generic wiki section
    wiki_section = data.get("wiki")
    if isinstance(wiki_section, dict):
        for mon_name, maps_list in wiki_section.items():
            if isinstance(maps_list, list):
                for m in maps_list:
                    add_wiki_monster_map(
                        mon_name, m.get("map_name"), m.get("level_min"), m.get("level_max"),
                        m.get("zone"), m.get("wiki_url")
                    )
    
    print(f"  Loaded wiki data: {len(wiki_monster_maps)} monsters, {len(wiki_map_monsters)} maps")


def load_wiki_cache(cache_dir_path):
    """Load wiki data from cached wiki_auto_fetch JSON files.
    
    Each cached file contains mc.mons, zones[*].monsters, and bosses with
    monster names per map. Populates wiki_monster_maps and wiki_map_monsters.
    """
    global wiki_monster_maps, wiki_map_monsters
    cache_dir = Path(cache_dir_path)
    if not cache_dir.is_dir():
        print(f"  Wiki cache dir not found: {cache_dir}")
        return

    json_files = sorted(cache_dir.glob("*.json"))
    # Skip fetch_index.json
    json_files = [f for f in json_files if f.name != "fetch_index.json"]

    total_monsters = 0
    total_maps = 0

    for jf in json_files:
        try:
            data = json.loads(jf.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue

        map_name = data.get("name") or jf.stem
        world_key = data.get("world_key")
        wiki_url = data.get("wiki_url")
        if not map_name or data.get("error") or data.get("fetch_status") != "ok":
            continue

        total_maps += 1
        wiki_map_monsters[map_name] = set()

        # Collect all monster names for this map
        all_monsters = []  # list of (name, level_min, level_max, zone)

        # mc.mons - top-level monster list
        for mo in data.get("monsters", []) or []:
            name = mo.get("name")
            level = mo.get("level")
            if name:
                lmin, lmax = _parse_level(level)
                all_monsters.append((name, lmin, lmax, None))
                wiki_map_monsters[map_name].add(name)

        # zones[*].monsters - zone-specific monsters
        for z in data.get("zones", []) or []:
            zone_name = z.get("name")
            zone_level = z.get("level_range")
            z_lmin, z_lmax = _parse_level(zone_level)
            for zm in z.get("monsters", []) or []:
                name = zm.get("name")
                level = zm.get("level")
                if name:
                    lmin, lmax = _parse_level(level, z_lmin, z_lmax)
                    all_monsters.append((name, lmin, lmax, zone_name))
                    wiki_map_monsters[map_name].add(name)

        # bosses
        for b in data.get("bosses", []) or []:
            name = b.get("name")
            level = b.get("level")
            if name:
                lmin, lmax = _parse_level(level)
                all_monsters.append((name, lmin, lmax, None))
                wiki_map_monsters[map_name].add(name)

        # Register each monster->map relationship
        for name, lmin, lmax, zone in all_monsters:
            add_wiki_monster_map(
                name, map_name,
                level_min=lmin, level_max=lmax, zone=zone,
                wiki_url=wiki_url,
            )
            total_monsters += 1

    print(f"  Loaded wiki cache: {len(wiki_monster_maps)} monsters, {total_maps} maps, {total_monsters} monster-map entries")


def _parse_level(level_value, fallback_min=None, fallback_max=None):
    """Parse a level value (int or '7 ~ 13' string) into (min, max) tuple."""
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


# ═════════════════════════════════════════════════════════════════════════════
# CORRELATION ENGINE
# ═════════════════════════════════════════════════════════════════════════════

def compute_wiki_signal_strength(monster_name, map_name, wiki_entries):
    """
    Compute the strength of wiki evidence for a monster→map relationship.
    
    Returns (strength_score, details_dict)
    """
    details = {
        "wiki_confirmed": False,
        "wiki_level_match": False,
        "wiki_zone_count": 0,
        "wiki_map_count": 0,
    }
    
    if not wiki_entries:
        return 0, details
    
    details["wiki_confirmed"] = True
    details["wiki_map_count"] = len(set(e["map_name"] for e in wiki_entries))
    details["wiki_zone_count"] = len(set(e.get("zone") for e in wiki_entries if e.get("zone")))
    
    # Check if wiki level range overlaps with our exact level band for this map
    wk = map_name_to_world_key.get(map_name)
    if wk:
        band = get_map_level_band(wk)
        for e in wiki_entries:
            lmin = e.get("level_min")
            lmax = e.get("level_max")
            if lmin is not None and lmax is not None and band:
                if lmin <= band[1] and lmax >= band[0]:
                    details["wiki_level_match"] = True
                    break
    
    # Score: base confirmation + level match + zone specificity
    score = 1  # wiki confirms spawn
    if details["wiki_level_match"]:
        score += 1
    if details["wiki_zone_count"] > 0:
        score += 1
    
    return score, details


def correlate_map(wk, internal_map_data=None, wiki_map_name=None):
    """
    Correlate all monster relationships for a single map.
    
    Handles duplicate names by matching wiki names to all IDs with that name,
    filtered by the map's level band.
    
    Returns list of candidate dicts with full signal breakdown.
    """
    if wiki_map_name is None:
        for mn, wkey in map_name_to_world_key.items():
            if wkey == wk:
                wiki_map_name = mn
                break
    
    if wiki_map_name is None:
        wiki_map_name = wk
    
    map_data = internal_map_data or complete_maps.get(wk, {})
    complete_ids = set(map_data.get("monster_ids") or [])
    base_ids = set(map_data.get("base_monster_ids") or [])
    level_band = get_map_level_band(wk)
    
    # Wiki monsters for this map (by name)
    wiki_monster_names = wiki_map_monsters.get(wiki_map_name, set())
    
    # Build candidate set:
    # 1. All IDs already in complete_ids
    # 2. All IDs matching wiki names that fit the level band (even if not in complete_ids)
    candidate_ids = set(complete_ids)
    wiki_expanded_ids = set()  # IDs discovered via wiki name expansion
    
    for mon_name in wiki_monster_names:
        matches = expand_wiki_name_to_ids(mon_name, level_band)
        for m in matches:
            mid = m["id"]
            if mid not in complete_ids:
                candidate_ids.add(mid)
                wiki_expanded_ids.add(mid)
    
    candidates = []
    for mid in sorted(candidate_ids):
        mon_name = id_to_name.get(mid, f"UNKNOWN_{mid}")
        info = get_monster_info(mid)
        
        # Internal classification
        internal_class, internal_strength, limitations, internal_signals = \
            classify_internal_relationship(wk, mid, map_data)
        
        # Wiki signal: look up by monster name (all IDs with same name share wiki entries)
        wiki_entries = [e for e in wiki_monster_maps.get(mon_name, [])
                        if e["map_name"] == wiki_map_name]
        wiki_score, wiki_details = compute_wiki_signal_strength(mon_name, wiki_map_name, wiki_entries)
        
        # Check if this specific ID matches wiki level band
        wiki_level_match_for_id = False
        if wiki_details["wiki_confirmed"]:
            mid_level = get_monster_level(mid)
            for e in wiki_entries:
                lmin = e.get("level_min")
                lmax = e.get("level_max")
                if lmin is not None and lmax is not None and mid_level is not None:
                    if lmin <= mid_level <= lmax:
                        wiki_level_match_for_id = True
                        break
        
        # Combined scoring
        combined_signals = dict(internal_signals)
        combined_signals.update({
            "wiki_confirmed": wiki_details["wiki_confirmed"],
            "wiki_level_match": wiki_level_match_for_id,
            "wiki_zone_count": wiki_details["wiki_zone_count"],
            "wiki_score": wiki_score,
        })
        
        # Determine final classification
        # K54: never auto-promote based on field names; wiki is corroborating
        if internal_class == CLASS_VERIFIED:
            final_class = CLASS_VERIFIED
            final_strength = internal_strength
            promotion_reason = "Direct screenshot evidence"
        elif wiki_details["wiki_confirmed"]:
            # Wiki confirms spawn; combine with internal signals
            if internal_signals["in_patch_table"] and internal_signals["patch_confidence"] == "high":
                final_class = CLASS_INFERRED
                final_strength = STRENGTH_WIKI_PATCH
                promotion_reason = "Wiki spawn + PatchTable raw row (high confidence)"
            elif wiki_level_match_for_id:
                final_class = CLASS_CANDIDATE
                final_strength = STRENGTH_WIKI_ONLY
                promotion_reason = "Wiki spawn + level band fit (no patch row)"
            else:
                final_class = CLASS_CANDIDATE
                final_strength = STRENGTH_WIKI_ONLY
                promotion_reason = "Wiki spawn only (level band mismatch or no data)"
        else:
            # No wiki confirmation; use internal classification
            final_class = internal_class
            final_strength = internal_strength
            promotion_reason = limitations or "No wiki data"
        
        candidates.append({
            "monster_id": mid,
            "monster_name": mon_name,
            "world_key": wk,
            "map_name": wiki_map_name,
            "level": get_monster_level(mid),
            "grade": get_monster_grade(mid),
            "drop_group_id": get_monster_drop_group(mid),
            "final_classification": final_class,
            "final_strength": final_strength,
            "internal_classification": internal_class,
            "internal_strength": internal_strength,
            "promotion_reason": promotion_reason,
            "signals": combined_signals,
            "in_complete_ids": mid in complete_ids,
            "in_base_ids": mid in base_ids,
            "wiki_only": mid in wiki_expanded_ids,
            "limitations": limitations,
        })
    
    return candidates


def correlate_all_maps():
    """Run correlation for all maps in complete_maps."""
    all_candidates = []
    for wk, map_data in complete_maps.items():
        wiki_map_name = None
        for mn, wkey in map_name_to_world_key.items():
            if wkey == wk:
                wiki_map_name = mn
                break
        
        candidates = correlate_map(wk, map_data, wiki_map_name)
        all_candidates.extend(candidates)
    
    return all_candidates


def save_candidates(candidates, path):
    """Save candidates to JSON with summary statistics."""
    output = {
        "task": "K54+ Wiki Correlation",
        "description": "Wiki spawn data cross-referenced with internal evidence",
        "canonical_data_modified": False,
        "total_candidates": len(candidates),
        "by_classification": defaultdict(int),
        "by_strength": defaultdict(int),
        "wiki_confirmed_count": 0,
        "candidates": candidates,
    }
    
    for c in candidates:
        output["by_classification"][c["final_classification"]] += 1
        output["by_strength"][c["final_strength"]] += 1
        if c["signals"]["wiki_confirmed"]:
            output["wiki_confirmed_count"] += 1
    
    output["by_classification"] = dict(output["by_classification"])
    output["by_strength"] = dict(output["by_strength"])
    
    with open(path, "w", encoding="utf-8") as f:
        json.dump(output, f, indent=2, ensure_ascii=False)
    
    print(f"\nSaved {len(candidates)} candidates to {path}")
    print(f"  Classification breakdown: {dict(output['by_classification'])}")
    print(f"  Strength breakdown: {dict(output['by_strength'])}")
    print(f"  Wiki-confirmed: {output['wiki_confirmed_count']}")
    
    return output


if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(description="Wiki + Internal correlation for GEM monster→map")
    parser.add_argument("--map", help="World key or map name to correlate (dry-run)")
    parser.add_argument("--load-wiki", help="Path to wiki correlation JSON to load")
    parser.add_argument("--load-cache", help="Path to wiki_auto_fetch cache directory to load")
    parser.add_argument("--all", action="store_true", help="Run correlation for all maps")
    parser.add_argument("--output", default="data/research/candidates_temp.json", help="Output path")
    args = parser.parse_args()
    
    # Load wiki data if provided
    if args.load_wiki:
        load_wiki_data_from_json(args.load_wiki, default_map_name=args.map)
    
    # Load wiki cache if provided
    if args.load_cache:
        load_wiki_cache(args.load_cache)
    
    if args.all:
        print("\n" + "=" * 70)
        print("CORRELATION: All maps")
        print("=" * 70)
        candidates = correlate_all_maps()
        out_path = ROOT / args.output
        out_path.parent.mkdir(parents=True, exist_ok=True)
        save_candidates(candidates, out_path)
    elif args.map:
        # Resolve map identifier to world_key
        wk = args.map
        if wk not in complete_maps:
            # Try as map name
            wk = map_name_to_world_key.get(args.map)
        if not wk:
            print(f"ERROR: Could not resolve map '{args.map}' to a world_key")
            sys.exit(1)
        
        print("\n" + "=" * 70)
        print(f"DRY-RUN: {wk} correlation")
        print("=" * 70)
        
        map_data = complete_maps.get(wk, {})
        wiki_map_name = None
        for mn, wkey in map_name_to_world_key.items():
            if wkey == wk:
                wiki_map_name = mn
                break
        if not wiki_map_name:
            wiki_map_name = args.map
        
        fer_wiki_names = wiki_map_monsters.get(wiki_map_name, set())
        print(f"  Wiki monsters for {wiki_map_name}: {len(fer_wiki_names)}")
        if fer_wiki_names:
            print(f"  {sorted(fer_wiki_names)}")
        
        candidates = correlate_map(wk, map_data, wiki_map_name)
        
        print(f"\n  Total candidates: {len(candidates)}")
        for c in candidates:
            wiki_str = "WIKI" if c["signals"]["wiki_confirmed"] else "no-wiki"
            print(f"  {c['monster_name']:<30} ID={c['monster_id']:<7} "
                  f"class={c['final_classification']:<15} strength={c['final_strength']:<25} "
                  f"[{wiki_str}] reason={c['promotion_reason'][:60]}")
        
        out_path = ROOT / args.output
        out_path.parent.mkdir(parents=True, exist_ok=True)
        save_candidates(candidates, out_path)
    else:
        print("Use --map <world_key|map_name> for dry-run, or --all for full correlation")
        print("Use --load-wiki <path> to load previously saved wiki data")
