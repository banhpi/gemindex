"""Semantic comparison helpers for the content updater.

File hashes decide what will be written.  This module turns those file changes
into readable per-domain facts: new heroes, reworked hero values, new items,
new monsters, new maps, spawn changes and derived-view changes.
"""
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path
from typing import Any

VOLATILE_KEYS = frozenset({"generated_at"})

# Byte positions and provenance hashes move when a PatchTable grows or shrinks.
# They stay in the output files, but they are not content values for the change
# summary.  This set is matched against lower-case key names.
POSITIONAL_KEYS = frozenset({
    "generated_at", "source", "source_offset", "source_offset_hex",
    "record_offset", "record_end_offset", "strings_end_offset",
    "profile_record_offset", "item_table_offset", "map_basic_record_offset",
    "source_offset_end", "offset", "off", "end", "_end", "row_index",
    "equip_offsets", "equip_row_indexes", "anchor_abs", "header_offset",
    "header_count_offset", "next_header_offset", "records_start", "records_end",
    "record_start", "record_end", "scan_range", "k70_source_provenance",
})

HERO_FILES = (
    "data/research/k78_hero_pipeline/outputs/k78_heroes.json",
    "data/research/k78_hero_pipeline/outputs/k78_progression.json",
    "data/research/k84_hero_details_pipeline/outputs/k84_hero_details.json",
)
ITEM_FILES = (
    "data/research/k78_crafting_pipeline/outputs/k78_crafting.json",
    "data/research/k81_equipment_sets_pipeline/outputs/k81_equipment_sets.json",
    "data/research/k82_equipment_base_stats_pipeline/outputs/k82_equipment_base_stats.json",
    "data/research/k83_monster_profiles_pipeline/outputs/k83_item_audit.json",
    "data/research/k85_enhancement_pipeline/outputs/k85_enhancement.json",
    "data/research/k89_crafted_items_pipeline/outputs/k89_crafted_items.json",
    "data/collection_data.json",
)
MONSTER_FILES = (
    "data/research/k83_monster_profiles_pipeline/outputs/k83_monster_profiles.json",
)
MAP_FILES = (
    "data/research/k77_monster_map_pipeline/monster_map_roster_k77.json",
    "data/map_spawn_regions.json",
    "data/research/k87_farm_finder_pipeline/outputs/k87_farm_finder.json",
    "data/research/k88_field_bosses_pipeline/outputs/k88_field_bosses.json",
    "data/map_locations.json",
    "data/weekly_dungeons.json",
    "data/rion_dungeon_audit.json",
    "data/map_pvp_tags.json",
)


def normalize_json(value: Any) -> Any:
    """Drop volatile timestamp fields before semantic equality checks."""
    if isinstance(value, dict):
        return {k: normalize_json(v) for k, v in value.items() if k not in VOLATILE_KEYS}
    if isinstance(value, list):
        return [normalize_json(v) for v in value]
    return value


def semantic_view(value: Any) -> Any:
    """Drop volatile and positional metadata for content comparisons."""
    if isinstance(value, dict):
        return {
            k: semantic_view(v)
            for k, v in value.items()
            if not _ignored_compare_key(k)
        }
    if isinstance(value, list):
        return [semantic_view(v) for v in value]
    return value


def _ignored_compare_key(key: Any) -> bool:
    k = str(key).lower()
    if k in POSITIONAL_KEYS:
        return True
    if k.endswith("_offset") or k.endswith("_offsets"):
        return True
    if k.endswith("_sha256") or k in ("sha256", "matches_reference_sha256"):
        return True
    return False


def semantically_equal(live_path: Path, staged_path: Path) -> bool:
    """True when two files have the same content, ignoring JSON timestamps."""
    if live_path.suffix.lower() == ".json" and staged_path.suffix.lower() == ".json":
        try:
            live = json.loads(live_path.read_text(encoding="utf-8"))
            staged = json.loads(staged_path.read_text(encoding="utf-8"))
            return normalize_json(live) == normalize_json(staged)
        except Exception:
            return live_path.read_bytes() == staged_path.read_bytes()
    return live_path.read_bytes() == staged_path.read_bytes()


def _load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _pair(root: Path, stage: Path, rel: str) -> tuple[Any | None, Any | None, bool]:
    live = root / rel
    staged = stage / rel
    if not staged.is_file():
        return None, None, False
    new = _load(staged)
    if not live.is_file():
        return None, new, True
    try:
        old = _load(live)
    except Exception:
        return None, new, True
    return old, new, normalize_json(old) == normalize_json(new)


def _key_sort(value: Any) -> tuple[int, Any]:
    text = str(value)
    return (0, int(text)) if text.lstrip("-").isdigit() else (1, text)


def _short(value: Any, limit: int = 180) -> Any:
    if isinstance(value, (dict, list)):
        text = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return text if len(text) <= limit else text[: limit - 1] + "…"
    if isinstance(value, str) and len(value) > limit:
        return value[: limit - 1] + "…"
    return value


def _index_rows(rows: Any, keys: tuple[str, ...]) -> dict[str, dict[str, Any]]:
    index: dict[str, dict[str, Any]] = {}
    if not isinstance(rows, list):
        return index
    for i, row in enumerate(rows):
        if not isinstance(row, dict):
            continue
        key: Any = None
        for name in keys:
            if row.get(name) is not None:
                key = row.get(name)
                break
        if key is None:
            key = f"row_{i}"
        index[str(key)] = row
    return index


def _index_dict(rows: Any) -> dict[str, Any]:
    if isinstance(rows, dict):
        return {str(k): v for k, v in rows.items()}
    return _index_rows(rows, ("id", "index", "code"))


def _field_diffs(old: Any, new: Any, max_fields: int = 8) -> list[dict[str, Any]]:
    fields: list[dict[str, Any]] = []

    def walk(a: Any, b: Any, prefix: str) -> None:
        if len(fields) >= max_fields:
            return
        if isinstance(a, dict) and isinstance(b, dict):
            for key in sorted(set(a) | set(b), key=str):
                if len(fields) >= max_fields:
                    break
                path = f"{prefix}.{key}" if prefix else str(key)
                if key not in a:
                    fields.append({"path": path, "old": None, "new": _short(b[key])})
                elif key not in b:
                    fields.append({"path": path, "old": _short(a[key]), "new": None})
                else:
                    walk(a[key], b[key], path)
        elif a != b:
            fields.append({"path": prefix, "old": _short(a), "new": _short(b)})

    walk(old, new, "")
    return fields


def _top_changed_keys(old: Any, new: Any) -> list[str]:
    if not isinstance(old, dict) or not isinstance(new, dict):
        return []
    return sorted(
        (str(k) for k in set(old) | set(new) if old.get(k) != new.get(k)),
        key=_key_sort,
    )


def _compare_keyed(
    old_map: dict[str, Any],
    new_map: dict[str, Any],
    *,
    max_items: int = 100,
    max_changed: int = 40,
    max_fields: int = 8,
) -> dict[str, Any]:
    old_view = {k: semantic_view(v) for k, v in old_map.items()}
    new_view = {k: semantic_view(v) for k, v in new_map.items()}
    added_keys = sorted(set(new_map) - set(old_map), key=_key_sort)
    removed_keys = sorted(set(old_map) - set(new_map), key=_key_sort)
    changed_keys = sorted(
        (k for k in set(old_map) & set(new_map) if old_view[k] != new_view[k]),
        key=_key_sort,
    )
    changed = [
        {
            "id": key,
            "changed_keys": _top_changed_keys(old_view[key], new_view[key]),
            "fields": _field_diffs(old_view[key], new_view[key], max_fields=max_fields),
        }
        for key in changed_keys[:max_changed]
    ]
    return {
        "added": added_keys[:max_items],
        "added_count": len(added_keys),
        "added_truncated": len(added_keys) > max_items,
        "removed": removed_keys[:max_items],
        "removed_count": len(removed_keys),
        "removed_truncated": len(removed_keys) > max_items,
        "changed": changed,
        "changed_count": len(changed_keys),
        "changed_truncated": len(changed_keys) > max_changed,
    }


def _compare_lists(rows_old: Any, rows_new: Any, keys: tuple[str, ...], **kwargs: Any) -> dict[str, Any]:
    return _compare_keyed(
        _index_rows(rows_old, keys),
        _index_rows(rows_new, keys),
        **kwargs,
    )


def _headline(parts: list[tuple[str, int]]) -> str:
    chunks = [f"{label}: {count}" for label, count in parts if count]
    return "; ".join(chunks) if chunks else "Output files changed (metadata or derived view only)"


# ---------------------------------------------------------------------------
# Heroes
# ---------------------------------------------------------------------------


def analyze_heroes(root: Path, stage: Path) -> dict[str, Any]:
    details: dict[str, Any] = {}
    summary: dict[str, Any] = {}
    counts: dict[str, int] = {}

    old, new, same = _pair(root, stage, HERO_FILES[0])
    if new is not None and not same:
        old_heroes = _index_rows((old or {}).get("heroes"), ("code",))
        new_heroes = _index_rows(new.get("heroes"), ("code",))
        cmp = _compare_keyed(old_heroes, new_heroes)
        names = {str(h.get("code")): h.get("name") for h in new.get("heroes") or []}
        cmp["added_names"] = {k: names.get(k) for k in cmp["added"]}
        details["k78_heroes"] = cmp
        summary.update(
            heroes_added=cmp["added_count"],
            heroes_removed=cmp["removed_count"],
            heroes_changed=cmp["changed_count"],
        )
        counts["New heroes"] = cmp["added_count"]
        counts["Removed heroes"] = cmp["removed_count"]
        counts["Heroes with changed values"] = cmp["changed_count"]

    old, new, same = _pair(root, stage, HERO_FILES[1])
    if new is not None and not same:
        table_keys = {
            "exp_table": ("CHARACTER_LEVEL_INDEX",),
            "character_levels": ("CHARACTER_INDEX", "TIER_TYPE"),
            "promotion": ("TIER_TYPE", "CHARACTER_TYPE"),
            "awakening_add_stats": ("AWAKENING_ADD_STAT_GROUP", "AWAKENING_ADD_STATES_LEVEL"),
            "skill_upgrade_costs": ("SKILL_LEVEL_INDEX",),
        }
        prog: dict[str, Any] = {}
        changed_tables = []
        for table, keys in table_keys.items():
            old_rows = (old or {}).get(table)
            new_rows = (new or {}).get(table)
            if semantic_view(old_rows) == semantic_view(new_rows):
                continue
            changed_tables.append(table)
            prog[table] = _compare_lists(old_rows, new_rows, keys)
        details["k78_progression"] = prog
        summary["progression_changed_tables"] = changed_tables
        if changed_tables:
            counts["Progression tables changed"] = len(changed_tables)

    old, new, same = _pair(root, stage, HERO_FILES[2])
    if new is not None and not same:
        stats_cmp = _compare_keyed(
            _index_dict((old or {}).get("hero_stats")),
            _index_dict(new.get("hero_stats")),
        )
        skills_cmp = _compare_keyed(
            _index_dict((old or {}).get("skills")),
            _index_dict(new.get("skills")),
        )
        details["k84_hero_stats"] = stats_cmp
        details["k84_skills"] = skills_cmp
        summary.update(
            hero_stat_heroes_added=stats_cmp["added_count"],
            hero_stat_heroes_removed=stats_cmp["removed_count"],
            hero_stat_heroes_changed=stats_cmp["changed_count"],
            skills_added=skills_cmp["added_count"],
            skills_removed=skills_cmp["removed_count"],
            skills_changed=skills_cmp["changed_count"],
        )
        counts["Hero stat heroes added"] = stats_cmp["added_count"]
        counts["Hero stat heroes changed"] = stats_cmp["changed_count"]
        counts["Skills added"] = skills_cmp["added_count"]
        counts["Skills changed"] = skills_cmp["changed_count"]

    if not details and not summary:
        return {"summary": {}, "details": {}}
    summary["values_changed"] = bool(
        summary.get("heroes_changed") or summary.get("hero_stat_heroes_changed")
        or summary.get("skills_changed")
    )
    return {"summary": summary, "headline": _headline(list(counts.items())), "details": details}


# ---------------------------------------------------------------------------
# Items
# ---------------------------------------------------------------------------


def analyze_items(root: Path, stage: Path) -> dict[str, Any]:
    details: dict[str, Any] = {}
    summary: dict[str, Any] = {}
    counts: dict[str, int] = {}
    all_new_ids: set[str] = set()

    # K79 crafting
    old, new, same = _pair(root, stage, ITEM_FILES[0])
    if new is not None and not same:
        items_cmp = _compare_keyed(_index_dict((old or {}).get("items")), _index_dict(new.get("items")))
        recipes_cmp = _compare_lists(
            (old or {}).get("recipes"), new.get("recipes"), ("craft_index",)
        )
        details["k79_crafting_items"] = items_cmp
        details["k79_crafting_recipes"] = recipes_cmp
        summary.update(
            crafting_items_added=items_cmp["added_count"],
            crafting_items_removed=items_cmp["removed_count"],
            crafting_items_changed=items_cmp["changed_count"],
            crafting_recipes_added=recipes_cmp["added_count"],
            crafting_recipes_removed=recipes_cmp["removed_count"],
            crafting_recipes_changed=recipes_cmp["changed_count"],
        )
        all_new_ids.update(items_cmp["added"])
        counts["New crafting items"] = items_cmp["added_count"]
        counts["Crafting recipes added"] = recipes_cmp["added_count"]
        counts["Crafting recipes changed"] = recipes_cmp["changed_count"]

    # K81 sets
    old, new, same = _pair(root, stage, ITEM_FILES[1])
    if new is not None and not same:
        cmp = _compare_lists((old or {}).get("sets"), new.get("sets"), ("set_index",))
        details["k81_sets"] = cmp
        summary.update(
            sets_added=cmp["added_count"],
            sets_removed=cmp["removed_count"],
            sets_changed=cmp["changed_count"],
        )
        counts["New equipment sets"] = cmp["added_count"]
        counts["Changed equipment sets"] = cmp["changed_count"]

    # K82 equipment base stats rows
    old, new, same = _pair(root, stage, ITEM_FILES[2])
    if new is not None and not same:
        cmp = _compare_lists((old or {}).get("rows"), new.get("rows"), ("item_index",))
        names = {
            str(r.get("item_index")): r.get("name")
            for r in (new.get("rows") or [])
            if isinstance(r, dict)
        }
        cmp["added_names"] = {k: names.get(k) for k in cmp["added"]}
        details["k82_equipment_rows"] = cmp
        summary.update(
            equipment_rows_added=cmp["added_count"],
            equipment_rows_removed=cmp["removed_count"],
            equipment_rows_changed=cmp["changed_count"],
        )
        all_new_ids.update(cmp["added"])
        counts["New equipment rows"] = cmp["added_count"]
        counts["Equipment rows with changed values"] = cmp["changed_count"]

    # K83 item audit
    old, new, same = _pair(root, stage, ITEM_FILES[3])
    if new is not None and not same:
        cmp = _compare_keyed(_index_dict((old or {}).get("items")), _index_dict(new.get("items")))
        names = {
            str(k): (v.get("name_en") if isinstance(v, dict) else None)
            for k, v in (new.get("items") or {}).items()
        }
        cmp["added_names"] = {k: names.get(k) for k in cmp["added"]}
        details["k83_item_audit"] = cmp
        old_counts = (old or {}).get("counts") or {}
        new_counts = new.get("counts") or {}
        summary.update(
            item_records_added=cmp["added_count"],
            item_records_removed=cmp["removed_count"],
            item_records_changed=cmp["changed_count"],
            item_table_rows_old=old_counts.get("all_item_table_rows"),
            item_table_rows_new=new_counts.get("all_item_table_rows"),
        )
        all_new_ids.update(cmp["added"])
        counts["New indexed item records"] = cmp["added_count"]
        counts["Item audit rows changed"] = cmp["changed_count"]
        old_total = old_counts.get("all_item_table_rows")
        new_total = new_counts.get("all_item_table_rows")
        if isinstance(old_total, int) and isinstance(new_total, int) and old_total != new_total:
            delta = new_total - old_total
            label = "Native item table rows added" if delta > 0 else "Native item table rows removed"
            counts[label] = abs(delta)

    # K85 enhancement
    old, new, same = _pair(root, stage, ITEM_FILES[4])
    if new is not None and not same:
        ladders_cmp = _compare_keyed(_index_dict((old or {}).get("ladders")), _index_dict(new.get("ladders")))
        upgrades_cmp = _compare_lists(
            (old or {}).get("upgrades"), new.get("upgrades"), ("upgrade_index",)
        )
        details["k85_ladders"] = ladders_cmp
        details["k85_upgrades"] = upgrades_cmp
        summary.update(
            enhancement_ladders_added=ladders_cmp["added_count"],
            enhancement_ladders_changed=ladders_cmp["changed_count"],
            enhancement_upgrades_added=upgrades_cmp["added_count"],
            enhancement_upgrades_changed=upgrades_cmp["changed_count"],
        )
        counts["New enhancement ladders"] = ladders_cmp["added_count"]
        counts["Changed enhancement ladders"] = ladders_cmp["changed_count"]
        counts["New upgrade recipes"] = upgrades_cmp["added_count"]

    # K89 crafted items (derived view)
    old, new, same = _pair(root, stage, ITEM_FILES[5])
    if new is not None and not same:
        cmp = _compare_keyed(_index_dict((old or {}).get("items")), _index_dict(new.get("items")))
        details["k89_crafted_items"] = cmp
        summary.update(
            crafted_items_added=cmp["added_count"],
            crafted_items_removed=cmp["removed_count"],
            crafted_items_changed=cmp["changed_count"],
        )
        counts["New crafted-item entries"] = cmp["added_count"]
        counts["Changed crafted-item entries"] = cmp["changed_count"]

    # Native Collection Book (hero, item, pet and monster collection groups)
    old, new, same = _pair(root, stage, ITEM_FILES[6])
    if new is not None and not same:
        specs = (
            ("heroes", "heroes", "groups", ("collection_index",), "New hero collection groups"),
            ("items", "items", "groups", ("collection_index",), "New item collection groups"),
            ("pets", "pets", "pets", ("pet_index",), "New pets"),
            ("monsters", "monsters", "groups", ("collection_index",), "New monster collection regions"),
        )
        for name, section, list_key, keys, added_label in specs:
            old_list = ((old or {}).get(section) or {}).get(list_key) or []
            new_list = (new.get(section) or {}).get(list_key) or []
            cmp = _compare_lists(old_list, new_list, keys)
            details[f"collections_{name}"] = cmp
            summary.update({
                f"collections_{name}_added": cmp["added_count"],
                f"collections_{name}_removed": cmp["removed_count"],
                f"collections_{name}_changed": cmp["changed_count"],
            })
            counts[added_label] = cmp["added_count"]
            if cmp["changed_count"]:
                counts[f"Changed {name} collection entries"] = cmp["changed_count"]

    if not details and not summary:
        return {"summary": {}, "details": {}}
    summary["new_item_ids"] = sorted(all_new_ids, key=_key_sort)
    summary["new_item_count"] = len(all_new_ids)
    summary["values_changed"] = bool(
        summary.get("equipment_rows_changed") or summary.get("crafting_items_changed")
        or summary.get("sets_changed") or summary.get("enhancement_ladders_changed")
        or summary.get("crafted_items_changed") or summary.get("item_records_changed")
        or summary.get("collections_heroes_changed") or summary.get("collections_items_changed")
        or summary.get("collections_pets_changed") or summary.get("collections_monsters_changed")
    )
    return {"summary": summary, "headline": _headline(list(counts.items())), "details": details}


# ---------------------------------------------------------------------------
# Monsters
# ---------------------------------------------------------------------------


def analyze_monsters(root: Path, stage: Path) -> dict[str, Any]:
    details: dict[str, Any] = {}
    summary: dict[str, Any] = {}
    counts: dict[str, int] = {}
    old, new, same = _pair(root, stage, MONSTER_FILES[0])
    if new is not None and not same:
        cmp = _compare_keyed(
            _index_dict((old or {}).get("profiles")),
            _index_dict(new.get("profiles")),
        )
        names = {
            str(k): (v.get("name_en") if isinstance(v, dict) else None)
            for k, v in (new.get("profiles") or {}).items()
        }
        cmp["added_names"] = {k: names.get(k) for k in cmp["added"]}
        details["k83_monsters"] = cmp
        old_counts = (old or {}).get("counts") or {}
        new_counts = new.get("counts") or {}
        summary.update(
            monsters_added=cmp["added_count"],
            monsters_removed=cmp["removed_count"],
            monsters_changed=cmp["changed_count"],
            native_monster_rows_old=old_counts.get("native_monster_rows"),
            native_monster_rows_new=new_counts.get("native_monster_rows"),
        )
        counts["New monsters"] = cmp["added_count"]
        counts["Removed monsters"] = cmp["removed_count"]
        counts["Monsters with changed stats/values"] = cmp["changed_count"]
    if not details and not summary:
        return {"summary": {}, "details": {}}
    summary["values_changed"] = bool(summary.get("monsters_changed"))
    return {"summary": summary, "headline": _headline(list(counts.items())), "details": details}


# ---------------------------------------------------------------------------
# Maps and spawns
# ---------------------------------------------------------------------------


def _map_label(map_index: Any, record: dict[str, Any]) -> str:
    world = record.get("world_key_native") or "?"
    name = record.get("wiki_map_name") or record.get("map_title_strkey_native") or ""
    return f"{map_index} {world}" + (f" ({name})" if name else "")


def _spawn_totals(roster: dict[str, Any]) -> dict[str, int | None]:
    validation = roster.get("validation") or {}
    spawn_list = validation.get("spawn_list") or {}
    spawn_table = validation.get("cMonsterSpawnTable") or {}
    join = validation.get("join") or {}
    points = 0
    for map_record in roster.get("maps") or []:
        for monster in map_record.get("monsters") or []:
            points += int(monster.get("spawn_point_count") or 0)
    return {
        "spawn_list_rows": spawn_list.get("rows"),
        "spawn_points": spawn_table.get("count"),
        "map_monster_spawn_points": points,
        "linked_monster_spawn_points": join.get("expanded_monster_spawnpoint_links"),
    }


def analyze_maps_spawns(root: Path, stage: Path) -> dict[str, Any]:
    details: dict[str, Any] = {}
    summary: dict[str, Any] = {}
    counts: dict[str, int] = {}

    # K77 native map + spawn roster
    old, new, same = _pair(root, stage, MAP_FILES[0])
    if new is not None and not same:
        old_maps = _index_rows((old or {}).get("maps"), ("map_index",))
        new_maps = _index_rows(new.get("maps"), ("map_index",))
        map_cmp = _compare_keyed(
            {
                k: {kk: vv for kk, vv in v.items() if kk != "monsters"}
                for k, v in old_maps.items()
            },
            {
                k: {kk: vv for kk, vv in v.items() if kk != "monsters"}
                for k, v in new_maps.items()
            },
        )
        added_maps = [
            {
                "map_index": new_maps[k].get("map_index"),
                "world_key": new_maps[k].get("world_key_native"),
                "label": _map_label(k, new_maps[k]),
                "monster_count": len(new_maps[k].get("monsters") or []),
            }
            for k in map_cmp["added"]
        ]
        removed_maps = [
            {
                "map_index": old_maps[k].get("map_index"),
                "world_key": old_maps[k].get("world_key_native"),
                "label": _map_label(k, old_maps[k]),
            }
            for k in map_cmp["removed"]
        ]
        changed_map_details = []
        map_changed = {c["id"]: c["changed_keys"] for c in map_cmp["changed"]}
        monster_additions = 0
        monster_removals = 0
        spawn_point_delta = 0
        monster_added_ids: set[str] = set()
        # New/removed maps contribute their spawn links and spawn points too.
        for key in map_cmp["added"]:
            nmon = _index_rows(new_maps[key].get("monsters"), ("monster_id",))
            monster_additions += len(nmon)
            monster_added_ids.update(nmon)
            spawn_point_delta += sum(int(m.get("spawn_point_count") or 0) for m in nmon.values())
        for key in map_cmp["removed"]:
            omon = _index_rows(old_maps[key].get("monsters"), ("monster_id",))
            monster_removals += len(omon)
            spawn_point_delta -= sum(int(m.get("spawn_point_count") or 0) for m in omon.values())
        for key in sorted(set(old_maps) & set(new_maps), key=_key_sort):
            om = old_maps[key]
            nm = new_maps[key]
            if semantic_view(om) == semantic_view(nm):
                continue
            omon = _index_rows(om.get("monsters"), ("monster_id",))
            nmon = _index_rows(nm.get("monsters"), ("monster_id",))
            added_m = sorted(set(nmon) - set(omon), key=_key_sort)
            removed_m = sorted(set(omon) - set(nmon), key=_key_sort)
            changed_m = sorted(
                (m for m in set(omon) & set(nmon)
                 if semantic_view(omon[m]) != semantic_view(nmon[m])),
                key=_key_sort,
            )
            old_points = sum(int(m.get("spawn_point_count") or 0) for m in omon.values())
            new_points = sum(int(m.get("spawn_point_count") or 0) for m in nmon.values())
            delta = new_points - old_points
            spawn_point_delta += delta
            monster_additions += len(added_m)
            monster_removals += len(removed_m)
            monster_added_ids.update(added_m)
            metadata_keys = map_changed.get(key) or _top_changed_keys(
                semantic_view({k: v for k, v in om.items() if k != "monsters"}),
                semantic_view({k: v for k, v in nm.items() if k != "monsters"}),
            )
            if added_m or removed_m or changed_m:
                metadata_keys = list(metadata_keys) + ([] if "monsters" in metadata_keys else ["monsters"])
            changed_map_details.append({
                "map_index": nm.get("map_index"),
                "world_key": nm.get("world_key_native"),
                "changed_keys": metadata_keys,
                "monsters_added": added_m[:25],
                "monsters_added_count": len(added_m),
                "monsters_removed": removed_m[:25],
                "monsters_removed_count": len(removed_m),
                "monsters_changed_count": len(changed_m),
                "spawn_points_delta": delta,
            })
        old_totals = _spawn_totals(old or {})
        new_totals = _spawn_totals(new)
        details["k77_maps"] = {
            "added": added_maps[:100],
            "added_count": len(added_maps),
            "removed": removed_maps[:100],
            "removed_count": len(removed_maps),
            "changed_count": len(changed_map_details),
            "changed": changed_map_details[:50],
            "spawn_totals_old": old_totals,
            "spawn_totals_new": new_totals,
            "monster_additions": monster_additions,
            "monster_removals": monster_removals,
            "monster_added_ids": sorted(monster_added_ids, key=_key_sort)[:100],
            "metadata_changed": map_cmp["changed_count"] > 0 and not changed_map_details,
        }
        spawn_list_delta = (
            (new_totals["spawn_list_rows"] or 0) - (old_totals["spawn_list_rows"] or 0)
            if old_totals["spawn_list_rows"] is not None and new_totals["spawn_list_rows"] is not None
            else 0
        )
        summary.update(
            new_native_maps=len(added_maps),
            removed_native_maps=len(removed_maps),
            changed_native_maps=len(changed_map_details),
            map_monsters_added=monster_additions,
            map_monsters_removed=monster_removals,
            map_spawn_points_delta=spawn_point_delta,
            spawn_list_rows_delta=spawn_list_delta,
            spawn_totals_old=old_totals,
            spawn_totals_new=new_totals,
        )
        counts["New native maps"] = len(added_maps)
        counts["Removed native maps"] = len(removed_maps)
        counts["Native maps changed"] = len(changed_map_details)
        counts["New map-monster spawn links"] = monster_additions
        if spawn_list_delta:
            summary["map_spawn_rows_net_change"] = spawn_list_delta

    # Projected map regions (frontend export)
    old, new, same = _pair(root, stage, MAP_FILES[1])
    if new is not None and not same:
        cmp = _compare_keyed(_index_dict((old or {}).get("maps")), _index_dict(new.get("maps")))
        details["map_spawn_regions"] = cmp
        summary.update(
            map_regions_added=cmp["added_count"],
            map_regions_removed=cmp["removed_count"],
            map_regions_changed=cmp["changed_count"],
        )
        counts["New map regions"] = cmp["added_count"]
        counts["Changed map regions"] = cmp["changed_count"]

    # Derived farm finder rows
    old, new, same = _pair(root, stage, MAP_FILES[2])
    if new is not None and not same:
        cmp = _compare_lists((old or {}).get("rows"), new.get("rows"), ("id",))
        details["k87_farm_rows"] = cmp
        summary.update(
            farm_rows_added=cmp["added_count"],
            farm_rows_removed=cmp["removed_count"],
            farm_rows_changed=cmp["changed_count"],
        )

    # Derived field bosses
    old, new, same = _pair(root, stage, MAP_FILES[3])
    if new is not None and not same:
        cmp = _compare_lists((old or {}).get("bosses"), new.get("bosses"), ("id",))
        details["k88_field_bosses"] = cmp
        summary.update(
            field_bosses_added=cmp["added_count"],
            field_bosses_removed=cmp["removed_count"],
            field_bosses_changed=cmp["changed_count"],
        )
        counts["New field bosses"] = cmp["added_count"]
        counts["Field bosses changed"] = cmp["changed_count"]

    # Map exits and zone points (frontend export)
    old, new, same = _pair(root, stage, MAP_FILES[4])
    if new is not None and not same:
        cmp = _compare_keyed(_index_dict((old or {}).get("maps")), _index_dict(new.get("maps")))
        details["map_locations"] = cmp
        summary.update(
            map_locations_added=cmp["added_count"],
            map_locations_removed=cmp["removed_count"],
            map_locations_changed=cmp["changed_count"],
        )
        counts["New maps with exits or zone points"] = cmp["added_count"]
        counts["Maps with changed exits or zone points"] = cmp["changed_count"]

    # Hero Trials weekly dungeon schedule and allowed heroes (frontend export)
    old, new, same = _pair(root, stage, MAP_FILES[5])
    if new is not None and not same:
        cmp = _compare_lists((old or {}).get("days"), new.get("days"), ("day_key",))
        details["weekly_dungeons"] = cmp
        summary.update(
            weekly_dungeons_added=cmp["added_count"],
            weekly_dungeons_removed=cmp["removed_count"],
            weekly_dungeons_changed=cmp["changed_count"],
        )
        counts["New weekly dungeon days"] = cmp["added_count"]
        counts["Weekly dungeon days changed"] = cmp["changed_count"]

    # Rion Dungeon label + drop audit overlay (frontend export)
    old, new, same = _pair(root, stage, MAP_FILES[6])
    if new is not None and not same:
        cmp = _compare_keyed(_index_dict((old or {}).get("maps")), _index_dict(new.get("maps")))
        details["rion_dungeon_audit"] = cmp
        summary.update(
            rion_audit_maps_added=cmp["added_count"],
            rion_audit_maps_removed=cmp["removed_count"],
            rion_audit_maps_changed=cmp["changed_count"],
        )
        counts["Rion audit maps changed"] = cmp["changed_count"]

    # Map Peace / PvP tags from cMapBasicTable PK_TYPE (frontend export)
    old, new, same = _pair(root, stage, MAP_FILES[7])
    if new is not None and not same:
        cmp = _compare_keyed(_index_dict((old or {}).get("maps")), _index_dict(new.get("maps")))
        details["map_pvp_tags"] = cmp
        summary.update(
            map_pvp_tags_added=cmp["added_count"],
            map_pvp_tags_removed=cmp["removed_count"],
            map_pvp_tags_changed=cmp["changed_count"],
        )
        counts["Map Peace/PvP tags changed"] = cmp["changed_count"]

    if not details and not summary:
        return {"summary": {}, "details": {}}
    return {"summary": summary, "headline": _headline(list(counts.items())), "details": details}


def analyze(root: Path, stage: Path, changed_paths: list[str]) -> dict[str, dict[str, Any]]:
    """Return semantic summaries for the domains touched by ``changed_paths``."""
    changed = set(changed_paths)
    result: dict[str, dict[str, Any]] = {}

    def touches(prefixes: tuple[str, ...]) -> bool:
        return any(p.startswith(prefix) for p in changed for prefix in prefixes)

    if touches((
        "data/research/k78_hero_pipeline/",
        "data/research/k84_hero_details_pipeline/",
    )):
        result["heroes"] = analyze_heroes(root, stage)
    if touches((
        "data/research/k78_crafting_pipeline/",
        "data/research/k81_equipment_sets_pipeline/",
        "data/research/k82_equipment_base_stats_pipeline/",
        "data/research/k83_monster_profiles_pipeline/outputs/k83_item_audit.json",
        "data/research/k83_monster_profiles_pipeline/web/",
        "data/research/k83_monster_profiles_pipeline/outputs/k83_equipment_audit.json",
        "data/research/k85_enhancement_pipeline/",
        "data/research/k89_crafted_items_pipeline/",
        "data/collection_data.json",
    )):
        result["items"] = analyze_items(root, stage)
    if touches(("data/research/k83_monster_profiles_pipeline/",)):
        result["monsters"] = analyze_monsters(root, stage)
    if touches((
        "data/research/k77_monster_map_pipeline/",
        "data/map_spawn_regions.json",
        "data/map_monster_spawn_audit.json",
        "data/map_locations.json",
        "data/weekly_dungeons.json",
        "data/rion_dungeon_audit.json",
        "data/map_pvp_tags.json",
        "data/research/k87_farm_finder_pipeline/",
        "data/research/k88_field_bosses_pipeline/",
    )):
        result["maps_spawns"] = analyze_maps_spawns(root, stage)
    return result
