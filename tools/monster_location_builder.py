#!/usr/bin/env python3
"""Build evidence-preserving monster-location indexes.

This module deliberately treats screenshot observations and native spawn rows as
different evidence types. It never turns a missing row into an empty map and it
does not join by display name.
"""
from __future__ import annotations

import argparse
import json
import math
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_EXACT = ROOT / "data" / "monster_map_exact.json"
DEFAULT_CANONICAL = ROOT / "data" / "gem_loot_finder.json"
DEFAULT_OUTPUT = ROOT / "data" / "monster_location_candidates.json"
DEFAULT_REPORT = ROOT / "data" / "reports" / "monster_location_integration.md"

NATIVE_TABLES = {
    "cMonsterSpawnListTable",
    "cMonsterSpawnTable",
    "cMonsterFixedRangeSpawnTable",
}


def _first(row: dict[str, Any], *names: str) -> Any:
    for name in names:
        if name in row and row[name] is not None and row[name] != "":
            return row[name]
    return None


def _int_or_none(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _float_or_none(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _status(value: Any, default: str = "UNVERIFIED") -> str:
    if isinstance(value, str) and value.strip():
        return value.strip().upper()
    return default


def _encounter_type(world_key: str | None, map_name: str | None = None) -> str | None:
    text = " ".join(x for x in (world_key, map_name) if x).upper()
    if "BOSS" in text:
        return "BOSS"
    if "DUNGEON" in text:
        return "DUNGEON"
    if "CITY" in text or "SHOP" in text or "TOWN" in text:
        return "TOWN"
    if text:
        return "FIELD"
    return None


def _source(kind: str, path: str | None, **extra: Any) -> dict[str, Any]:
    result = {"kind": kind, "path": path}
    result.update(extra)
    return result


def _record_key(record: dict[str, Any]) -> str:
    parts = [
        record.get("source", {}).get("kind"),
        record.get("source", {}).get("path"),
        record.get("source", {}).get("region_id"),
        record.get("observation_ordinal"),
        record.get("native_table"),
        record.get("MAP_INDEX"),
        record.get("WORLD_KEY"),
        record.get("SPAWN_LIST_INDEX"),
        record.get("DIVISION_INDEX"),
        record.get("MONSTER_INDEX"),
    ]
    return "|".join("" if x is None else str(x) for x in parts)


def relationship_key(record: dict[str, Any]) -> str:
    """Stable pair key; native dimensions remain on the record, not in the pair."""
    return f"{record.get('MONSTER_INDEX')}|{record.get('MAP_INDEX')}|{record.get('WORLD_KEY')}"


def make_record(
    *,
    monster_index: Any = None,
    map_index: Any = None,
    world_key: Any = None,
    division_index: Any = None,
    spawn_list_index: Any = None,
    encounter_type: str | None = None,
    spawn_conditions: Any = None,
    position: dict[str, Any] | None = None,
    source: dict[str, Any] | None = None,
    confidence: str = "UNVERIFIED",
    verification_status: str = "UNVERIFIED",
    content_version: str | None = None,
    native_table: str | None = None,
    native_record: dict[str, Any] | None = None,
    present: bool = True,
    observation_ordinal: int | None = None,
) -> dict[str, Any]:
    record = {
        "MONSTER_INDEX": _int_or_none(monster_index),
        "MAP_INDEX": _int_or_none(map_index),
        "WORLD_KEY": str(world_key) if world_key is not None else None,
        "DIVISION_INDEX": _int_or_none(division_index),
        "SPAWN_LIST_INDEX": _int_or_none(spawn_list_index),
        "encounter_type": encounter_type,
        "spawn_conditions": spawn_conditions,
        "position": position,
        "source": source or _source("unknown", None),
        "confidence": confidence,
        "verification_status": verification_status,
        "content_version": content_version,
        "native_table": native_table,
        "native_record": native_record,
        "present": bool(present),
        "observation_ordinal": observation_ordinal,
    }
    record["record_key"] = _record_key(record)
    record["relationship_key"] = relationship_key(record)
    return record


def load_exact_links(path: Path = DEFAULT_EXACT) -> list[dict[str, Any]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    records: list[dict[str, Any]] = []
    for region in payload.get("regions", []):
        world_key = region.get("world_key")
        for ordinal, monster in enumerate(region.get("monsters", [])):
            records.append(make_record(
                monster_index=monster.get("monster_id"),
                world_key=world_key,
                encounter_type=_encounter_type(world_key, region.get("name_en")),
                source=_source(
                    "screenshot",
                    str(path),
                    region_id=region.get("id"),
                    source_image=region.get("source_image"),
                    original_monster_identity={
                        "name_en": monster.get("name_en"),
                        "monster_id": monster.get("monster_id"),
                        "candidate_monsters": monster.get("candidate_monsters"),
                    },
                    verification_evidence={
                        "collection_level": monster.get("collection_level"),
                        "status": monster.get("status"),
                    },
                ),
                confidence="HIGH",
                verification_status=_status(monster.get("status"), "VERIFIED"),
                content_version=str(payload.get("schema_version")) if payload.get("schema_version") is not None else None,
                observation_ordinal=ordinal,
            ))
    return records


def _iter_rows(payload: Any) -> Iterable[dict[str, Any]]:
    if isinstance(payload, list):
        return (row for row in payload if isinstance(row, dict))
    if isinstance(payload, dict):
        for key in ("records", "rows", "data", "items"):
            if isinstance(payload.get(key), list):
                return (row for row in payload[key] if isinstance(row, dict))
    return iter(())


def adapt_native_rows(
    payload: Any,
    table_name: str,
    *,
    source_path: str | None = None,
    content_version: str | None = None,
) -> list[dict[str, Any]]:
    """Adapt future native rows without losing their original composite keys."""
    if table_name not in NATIVE_TABLES:
        raise ValueError(f"unsupported native table: {table_name}")
    records: list[dict[str, Any]] = []
    for row in _iter_rows(payload):
        monster = _first(row, "MONSTER_INDEX", "monster_index", "monsterId")
        world = _first(row, "WORLD_KEY", "world_key", "map_key")
        map_index = _first(row, "MAP_INDEX", "map_index", "mapId")
        division = _first(row, "DIVISION_INDEX", "division_index")
        spawn_list = _first(row, "SPAWN_LIST_INDEX", "spawn_list_index", "SPAWN_INDEX")
        if monster is None and not row.get("present", True):
            continue
        records.append(make_record(
            monster_index=monster,
            map_index=map_index,
            world_key=world,
            division_index=division,
            spawn_list_index=spawn_list,
            encounter_type=row.get("encounter_type"),
            spawn_conditions=row.get("spawn_conditions", row.get("conditions")),
            position={k: _float_or_none(row.get(k)) for k in ("x", "y", "z") if k in row} or row.get("position"),
            source=_source("native", source_path, table=table_name),
            confidence=_status(row.get("confidence"), "HIGH"),
            verification_status=_status(row.get("verification_status"), "VERIFIED"),
            content_version=content_version,
            native_table=table_name,
            native_record=dict(row),
            present=bool(row.get("present", True)),
        ))
    return records


def _canonical_maps(payload: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {str(row.get("world_key")): row for row in payload.get("maps", []) if row.get("world_key")}


def _canonical_monsters(payload: dict[str, Any]) -> dict[int, dict[str, Any]]:
    result = {}
    for row in payload.get("monsters", []):
        value = _int_or_none(row.get("id"))
        if value is not None:
            result[value] = row
    return result


def _map_ref(record: dict[str, Any], maps: dict[str, dict[str, Any]]) -> dict[str, Any]:
    row = maps.get(record.get("WORLD_KEY"), {})
    return {"MAP_INDEX": record.get("MAP_INDEX"), "WORLD_KEY": record.get("WORLD_KEY"), "name_en": row.get("name_en")}


def _aggregate(records: list[dict[str, Any]], maps: dict[str, dict[str, Any]]) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
    monster_maps: dict[str, dict[str, Any]] = {}
    map_monsters: dict[str, dict[str, Any]] = {}
    contradictions: list[dict[str, Any]] = []
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for record in records:
        if record.get("MONSTER_INDEX") is None:
            continue
        groups[record["relationship_key"]].append(record)
    for key, group in groups.items():
        present_values = {row["present"] for row in group}
        if len(present_values) > 1:
            contradictions.append({"relationship_key": key, "records": [row["record_key"] for row in group]})
        for row in group:
            if not row["present"]:
                continue
            mkey = str(row["MONSTER_INDEX"])
            map_key = row.get("WORLD_KEY") or f"MAP_INDEX::{row.get('MAP_INDEX')}"
            mentry = monster_maps.setdefault(mkey, {"MONSTER_INDEX": row["MONSTER_INDEX"], "maps": {}})
            mapentry = mentry["maps"].setdefault(map_key, {**_map_ref(row, maps), "evidence": []})
            mapentry["evidence"].append({"record_key": row["record_key"], "source": row["source"], "confidence": row["confidence"], "verification_status": row["verification_status"]})
            zentry = map_monsters.setdefault(map_key, {"MAP_INDEX": row.get("MAP_INDEX"), "WORLD_KEY": row.get("WORLD_KEY"), "monsters": {}})
            zentry["monsters"].setdefault(mkey, {"MONSTER_INDEX": row["MONSTER_INDEX"], "evidence": []})["evidence"].append({"record_key": row["record_key"], "source": row["source"], "confidence": row["confidence"], "verification_status": row["verification_status"]})
    return monster_maps, map_monsters, contradictions


def validate_records(records: list[dict[str, Any]], maps: dict[str, dict[str, Any]], monsters: dict[int, dict[str, Any]]) -> dict[str, Any]:
    issues: dict[str, list[Any]] = defaultdict(list)
    seen: dict[str, int] = defaultdict(int)
    relationship_counts: dict[str, int] = defaultdict(int)
    world_map_indexes: dict[str, set[Any]] = defaultdict(set)
    for row in records:
        seen[row["record_key"]] += 1
        if row.get("MONSTER_INDEX") is not None and row.get("present"):
            relationship_counts[row["relationship_key"]] += 1
        world_map_indexes[str(row.get("WORLD_KEY"))].add(row.get("MAP_INDEX"))
        if row.get("MONSTER_INDEX") is None and row.get("present"):
            issues["missing_monster_references"].append(row["record_key"])
        elif row.get("MONSTER_INDEX") not in monsters and row.get("present"):
            issues["unresolved_monster_references"].append(row["record_key"])
        if row.get("WORLD_KEY") is None and row.get("MAP_INDEX") is None and row.get("present"):
            issues["missing_map_references"].append(row["record_key"])
        elif row.get("WORLD_KEY") is not None and row.get("WORLD_KEY") not in maps and row.get("present"):
            issues["unresolved_map_references"].append(row["record_key"])
        if not row.get("source", {}).get("kind") or not row.get("source", {}).get("path"):
            issues["missing_provenance"].append(row["record_key"])
        position = row.get("position")
        if isinstance(position, dict) and any(value is None for value in position.values()):
            issues["invalid_coordinates"].append(row["record_key"])
        if row.get("verification_status") == "VERIFIED" and row.get("confidence") == "UNVERIFIED":
            issues["confidence_status_mismatch"].append(row["record_key"])
    issues["duplicate_record_keys"] = [key for key, count in seen.items() if count > 1]
    issues["duplicate_relationship_keys"] = [key for key, count in relationship_counts.items() if count > 1]
    issues["conflicting_map_identities"] = [key for key, indexes in world_map_indexes.items() if len(indexes) > 1 and key != "None"]
    issues["invalid_native_composite_keys"] = [
        row["record_key"] for row in records
        if row.get("native_table") and row.get("present") and row.get("MONSTER_INDEX") is not None
        and row.get("MAP_INDEX") is None and row.get("WORLD_KEY") is None
    ]
    return {key: value for key, value in issues.items() if value}


def coverage(
    records: list[dict[str, Any]],
    maps: dict[str, dict[str, Any]],
    monsters: dict[int, dict[str, Any]],
    *,
    verified_empty: Iterable[str] = (),
    not_applicable: Iterable[str] = (),
) -> dict[str, Any]:
    present_maps = {
        row.get("WORLD_KEY") for row in records
        if row.get("present") and row.get("WORLD_KEY") and row.get("MONSTER_INDEX") is not None
    }
    empty = set(verified_empty)
    na = set(not_applicable)
    statuses: dict[str, str] = {}
    for world_key in maps:
        if world_key in na:
            statuses[world_key] = "NOT_APPLICABLE"
        elif world_key in present_maps:
            statuses[world_key] = "VERIFIED_POPULATED"
        elif world_key in empty:
            statuses[world_key] = "VERIFIED_EMPTY"
        else:
            statuses[world_key] = "UNKNOWN"
    located_monsters = {row["MONSTER_INDEX"] for row in records if row.get("present") and row.get("verification_status") == "VERIFIED" and row.get("MONSTER_INDEX") is not None}
    item_rows = []
    for item in []:
        item_rows.append(item)
    return {"map_status": statuses, "counts": {
        "maps_verified_populated": sum(value == "VERIFIED_POPULATED" for value in statuses.values()),
        "maps_verified_empty": sum(value == "VERIFIED_EMPTY" for value in statuses.values()),
        "maps_unknown": sum(value == "UNKNOWN" for value in statuses.values()),
        "maps_not_applicable": sum(value == "NOT_APPLICABLE" for value in statuses.values()),
        "monsters_with_verified_locations": len(located_monsters),
        "monsters_without_verified_locations": len(set(monsters) - located_monsters),
    }}


def item_location_metrics(canonical: dict[str, Any], located_monsters: set[int], monster_maps: dict[str, Any]) -> dict[str, Any]:
    with_location = 0
    without_location = 0
    chains: list[dict[str, Any]] = []
    for item in canonical.get("items", []):
        monster_ids = {_int_or_none(drop.get("id")) for drop in item.get("drops_from", []) if isinstance(drop, dict)}
        monster_ids.discard(None)
        located = sorted(monster_ids & located_monsters)
        missing = sorted(monster_ids - located_monsters)
        maps_for_monsters = {
            str(monster_id): list(monster_maps.get(str(monster_id), {}).get("maps", {}).values())
            for monster_id in located
        }
        if located:
            with_location += 1
        elif monster_ids:
            without_location += 1
        chains.append({"ITEM_INDEX": item.get("id"), "monster_indexes": sorted(monster_ids), "located_monster_indexes": located, "unlocated_monster_indexes": missing, "maps_by_monster": maps_for_monsters})
    return {"items_linked_to_monsters_with_locations": with_location, "items_linked_to_monsters_without_locations": without_location, "item_to_monster_to_maps": chains}


def build_dataset(
    exact_path: Path = DEFAULT_EXACT,
    canonical_path: Path = DEFAULT_CANONICAL,
    *,
    native_inputs: list[tuple[str, Any, str | None, str | None]] | None = None,
    verified_empty: Iterable[str] = (),
    not_applicable: Iterable[str] = (),
) -> dict[str, Any]:
    canonical = json.loads(canonical_path.read_text(encoding="utf-8"))
    maps = _canonical_maps(canonical)
    monsters = _canonical_monsters(canonical)
    records = load_exact_links(exact_path)
    for table_name, payload, source_path, version in native_inputs or []:
        records.extend(adapt_native_rows(payload, table_name, source_path=source_path, content_version=version))
    monster_maps, map_monsters, contradictions = _aggregate(records, maps)
    located_monsters = {int(key) for key in monster_maps if key.isdigit()}
    cov = coverage(records, maps, monsters, verified_empty=verified_empty, not_applicable=not_applicable)
    item_metrics = item_location_metrics(canonical, located_monsters, monster_maps)
    validation = validate_records(records, maps, monsters)
    validation["contradictory_relationships"] = contradictions
    validation["unresolved_relationship_count"] = sum(
        len(value) for key, value in validation.items()
        if key.startswith("unresolved_") or key.startswith("missing_")
    )
    return {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "sources": {"verified_links": str(exact_path), "canonical": str(canonical_path)},
        "records": records,
        "monster_to_maps": list(monster_maps.values()),
        "map_to_monsters": list(map_monsters.values()),
        "coverage": {**cov, "item_metrics": {key: value for key, value in item_metrics.items() if key != "item_to_monster_to_maps"}},
        "item_to_monster_to_maps": item_metrics["item_to_monster_to_maps"],
        "validation": validation,
        "native_tables_supported": sorted(NATIVE_TABLES),
    }


def write_report(dataset: dict[str, Any], path: Path = DEFAULT_REPORT) -> None:
    counts = dataset["coverage"]["counts"]
    validation = dataset["validation"]
    lines = [
        "# Monster Location Integration",
        "",
        "This report is generated from evidence-preserving location records. Screenshot observations and future native spawn rows remain distinguishable; missing records are not promoted to empty maps.",
        "",
        "## Current coverage",
        "",
        f"- Records: **{len(dataset['records'])}**",
        f"- Monsters with verified locations: **{counts['monsters_with_verified_locations']}**",
        f"- Monsters without verified locations: **{counts['monsters_without_verified_locations']}**",
        f"- Maps verified populated: **{counts['maps_verified_populated']}**",
        f"- Maps verified empty: **{counts['maps_verified_empty']}**",
        f"- Maps unknown: **{counts['maps_unknown']}**",
        f"- Items linked to monsters with locations: **{dataset['coverage']['item_metrics']['items_linked_to_monsters_with_locations']}**",
        f"- Items linked only to monsters without locations: **{dataset['coverage']['item_metrics']['items_linked_to_monsters_without_locations']}**",
        "",
        "## Evidence policy",
        "",
        "- Existing screenshot links are imported as verified screenshot evidence, not native spawn rows.",
        "- Native adapters preserve `DIVISION_INDEX`, `SPAWN_LIST_INDEX`, table name, conditions, coordinates, and the original row.",
        "- A map with zero imported records remains `UNKNOWN` unless an explicit verified-empty declaration is supplied.",
        "- Multiple sources are retained. Contradictions are reported rather than overwritten.",
        "",
        "## Native adapters",
        "",
        "Supported: `cMonsterSpawnListTable`, `cMonsterSpawnTable`, and `cMonsterFixedRangeSpawnTable`.",
        "",
        "## Validation",
        "",
    ]
    if validation:
        lines.extend(f"- `{key}`: {len(value) if isinstance(value, list) else value}" for key, value in validation.items())
    else:
        lines.append("- No validation issues detected.")
    lines += ["", "## Limits", "", "The current native row inputs are empty because no populated native spawn export is available. The generated dataset therefore contains only the existing verified screenshot relationships until native rows are supplied."]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exact", type=Path, default=DEFAULT_EXACT)
    parser.add_argument("--canonical", type=Path, default=DEFAULT_CANONICAL)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    args = parser.parse_args()
    dataset = build_dataset(args.exact, args.canonical)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(dataset, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    write_report(dataset, args.report)
    print(json.dumps({"output": str(args.output), "report": str(args.report), "records": len(dataset["records"]), "coverage": dataset["coverage"]["counts"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
