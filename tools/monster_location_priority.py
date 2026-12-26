#!/usr/bin/env python3
"""Rank unresolved monster locations by measurable player impact.

The ranking uses only existing canonical relationships and verified location
records. It does not infer a monster's location from a map name or spawn flag.
"""
from __future__ import annotations

import argparse
import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CANONICAL = ROOT / "data" / "gem_loot_finder.json"
DEFAULT_LOCATIONS = ROOT / "data" / "monster_location_candidates.json"
DEFAULT_OUTPUT = ROOT / "data" / "monster_location_priority.json"
DEFAULT_REPORT = ROOT / "data" / "reports" / "monster_location_priority.md"

SCORING_POLICY = {
    "no_alternative_located_item": {"weight": 10, "basis": "evidence-backed coverage opportunity"},
    "partially_covered_item": {"weight": 2, "basis": "evidence-backed incremental option"},
    "associated_item": {"weight": 1, "basis": "evidence-backed breadth"},
    "known_boss": {"weight": 5, "basis": "subjective prioritization; explicit Field Boss grade only"},
    "known_non_normal_rarity_item": {"weight": 1, "basis": "subjective tie-breaker; not demand evidence"},
}


def load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def verified_location_ids(location_data: dict[str, Any]) -> set[int]:
    result: set[int] = set()
    for row in location_data.get("records", []):
        value = row.get("MONSTER_INDEX")
        if row.get("present") and row.get("verification_status") == "VERIFIED" and isinstance(value, int):
            result.add(value)
    return result


def item_source_index(canonical: dict[str, Any]) -> dict[int, set[int]]:
    result: dict[int, set[int]] = defaultdict(set)
    for item in canonical.get("items", []):
        item_id = item.get("id")
        if not isinstance(item_id, int):
            continue
        for source in item.get("drops_from", []):
            if isinstance(source, dict) and isinstance(source.get("id"), int):
                result[source["id"]].add(item_id)
    return result


def item_rows_by_id(canonical: dict[str, Any]) -> dict[int, dict[str, Any]]:
    return {row["id"]: row for row in canonical.get("items", []) if isinstance(row.get("id"), int)}


def _boss_classification(monster: dict[str, Any]) -> tuple[bool, str]:
    grade = str(monster.get("grade") or "")
    if grade.lower().replace(" ", "") == "fieldboss":
        return True, "EXPLICIT_FIELD_BOSS_GRADE"
    return False, "NOT_EXPLICITLY_CLASSIFIED_AS_BOSS"


def rank_monsters(canonical: dict[str, Any], location_data: dict[str, Any]) -> list[dict[str, Any]]:
    located = verified_location_ids(location_data)
    sources = item_source_index(canonical)
    items = item_rows_by_id(canonical)
    ranked: list[dict[str, Any]] = []
    for monster in canonical.get("monsters", []):
        monster_id = monster.get("id")
        if not isinstance(monster_id, int) or monster_id in located:
            continue
        item_ids = sorted(sources.get(monster_id, set()))
        no_alternative: list[int] = []
        partial: list[int] = []
        non_normal: list[int] = []
        for item_id in item_ids:
            source_ids = {
                source.get("id") for source in items[item_id].get("drops_from", [])
                if isinstance(source, dict) and isinstance(source.get("id"), int)
            }
            if not (source_ids & located):
                no_alternative.append(item_id)
            else:
                partial.append(item_id)
            rarity = str(items[item_id].get("rarity") or "").lower()
            if rarity and rarity != "normal":
                non_normal.append(item_id)
        boss, boss_basis = _boss_classification(monster)
        evidence_score = len(no_alternative) * SCORING_POLICY["no_alternative_located_item"]["weight"] + len(partial) * SCORING_POLICY["partially_covered_item"]["weight"] + len(item_ids) * SCORING_POLICY["associated_item"]["weight"]
        subjective_score = (SCORING_POLICY["known_boss"]["weight"] if boss else 0) + len(non_normal) * SCORING_POLICY["known_non_normal_rarity_item"]["weight"]
        ranked.append({
            "MONSTER_INDEX": monster_id,
            "name_en": monster.get("name_en"),
            "level": monster.get("level"),
            "grade": monster.get("grade"),
            "boss_classification": {"is_boss": boss, "basis": boss_basis},
            "associated_item_count": len(item_ids),
            "associated_item_indexes": item_ids,
            "distinct_item_source_count": len(item_ids),
            "potential_coverage_improvement": len(no_alternative),
            "affected_unique_items": item_ids,
            "items_with_no_other_located_source": no_alternative,
            "items_already_partially_covered": partial,
            "non_normal_rarity_items": non_normal,
            "known_related_metadata": {
                "model_key": monster.get("model_key"),
                "drop_group_id": monster.get("drop_group_id"),
                "zero_loot": monster.get("zero_loot"),
                "map_locations": monster.get("map_locations"),
                "verified_map_locations": monster.get("verified_map_locations"),
            },
            "existing_verified_map_evidence": [],
            "recommended_verification_approach": "Verify native spawn rows or obtain direct in-game evidence for this MONSTER_INDEX; do not infer a map from item drops or map names.",
            "missing_information": ["MAP_INDEX or WORLD_KEY", "native spawn provenance"],
            "evidence_score": evidence_score,
            "subjective_tiebreak_score": subjective_score,
            "priority_score": evidence_score + subjective_score,
        })
    ranked.sort(key=lambda row: (-row["priority_score"], -row["evidence_score"], -row["potential_coverage_improvement"], row["MONSTER_INDEX"]))
    for index, row in enumerate(ranked, 1):
        row["priority_rank"] = index
    return ranked


def classify_map(map_row: dict[str, Any]) -> tuple[str, str]:
    key = str(map_row.get("world_key") or "").upper()
    if "PVP" in key:
        return "PVP", "WORLD_KEY contains PVP"
    if "EVENT" in key:
        return "EVENT", "WORLD_KEY contains EVENT"
    if "BOSS" in key:
        return "BOSS", "WORLD_KEY contains BOSS"
    if "DUNGEON" in key:
        return "DUNGEON", "WORLD_KEY contains DUNGEON"
    if any(token in key for token in ("CITY", "SHOP", "TOWN")):
        return "TOWN_OR_HUB", "WORLD_KEY contains CITY/SHOP/TOWN"
    if any(token in key for token in ("FIELD", "BATTLE")):
        return "ORDINARY_OR_FIELD_COMBAT", "WORLD_KEY contains FIELD/BATTLE"
    return "UNKNOWN", "No supported category token in WORLD_KEY"


def rank_maps(canonical: dict[str, Any], location_data: dict[str, Any]) -> list[dict[str, Any]]:
    status = location_data.get("coverage", {}).get("map_status", {})
    rows: list[dict[str, Any]] = []
    for map_row in canonical.get("maps", []):
        world_key = map_row.get("world_key")
        if status.get(world_key) != "UNKNOWN":
            continue
        category, basis = classify_map(map_row)
        has_spawn = map_row.get("has_spawn_records") is True
        declared_count = map_row.get("monster_count") if isinstance(map_row.get("monster_count"), int) else None
        # This ranks investigation readiness, not actual monster content.
        score = (100 if has_spawn else 0) + (declared_count or 0)
        rows.append({
            "WORLD_KEY": world_key,
            "MAP_INDEX": None,
            "name_en": map_row.get("name_en"),
            "area_en": map_row.get("area_en"),
            "category": category,
            "category_evidence": basis,
            "coverage_status": "UNKNOWN",
            "has_spawn_records": map_row.get("has_spawn_records"),
            "no_spawn_data_flag": map_row.get("no_spawn_data"),
            "declared_monster_count": declared_count,
            "investigation_priority_score": score,
            "ranking_basis": "Existing map metadata only; no monster is assigned to this map.",
            "caution": "Unknown does not mean empty, and the current data cannot reliably associate an unlocated monster with this map.",
        })
    rows.sort(key=lambda row: (-row["investigation_priority_score"], row["WORLD_KEY"] or ""))
    for index, row in enumerate(rows, 1):
        row["investigation_rank"] = index
    return rows


def build_priority(canonical_path: Path = DEFAULT_CANONICAL, locations_path: Path = DEFAULT_LOCATIONS) -> dict[str, Any]:
    canonical = load(canonical_path)
    locations = load(locations_path)
    monster_rows = rank_monsters(canonical, locations)
    map_rows = rank_maps(canonical, locations)
    return {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "sources": {"canonical": str(canonical_path), "locations": str(locations_path)},
        "baseline": {
            "verified_relationships": len({row["relationship_key"] for row in locations.get("records", []) if row.get("present") and row.get("MONSTER_INDEX") is not None}),
            "unresolved_observations": sum(row.get("MONSTER_INDEX") is None for row in locations.get("records", [])),
            "verified_monsters": len(verified_location_ids(locations)),
            "verified_maps": sum(value == "VERIFIED_POPULATED" for value in locations.get("coverage", {}).get("map_status", {}).values()),
            "unknown_maps": sum(value == "UNKNOWN" for value in locations.get("coverage", {}).get("map_status", {}).values()),
            "items_linked_to_monsters_with_locations": locations.get("coverage", {}).get("item_metrics", {}).get("items_linked_to_monsters_with_locations"),
            "items_linked_to_monsters_without_locations": locations.get("coverage", {}).get("item_metrics", {}).get("items_linked_to_monsters_without_locations"),
        },
        "scoring_policy": SCORING_POLICY,
        "ranked_unlocated_monsters": monster_rows,
        "ranked_unknown_maps": map_rows,
        "unrankable_unknowns": [
            "Which unknown map contains a particular unlocated monster cannot be determined from current evidence.",
            "Item rarity is retained as a tie-breaker only; it is not treated as demand or player frequency.",
            "Maps with no imported links are not classified as empty without an explicit verified-empty declaration.",
        ],
    }


def write_report(data: dict[str, Any], path: Path = DEFAULT_REPORT) -> None:
    monsters = data["ranked_unlocated_monsters"]
    maps = data["ranked_unknown_maps"]
    category_counts: dict[str, int] = defaultdict(int)
    for row in maps:
        category_counts[row["category"]] += 1
    lines = [
        "# Monster Location Coverage Priority",
        "",
        "This report ranks unresolved work using existing item-drop relationships and verified location evidence. It does not infer locations or alter canonical data.",
        "",
        "## Baseline",
        "",
        *[f"- {key.replace('_', ' ').title()}: **{value}**" for key, value in data["baseline"].items()],
        "",
        "## Scoring policy",
        "",
        "Evidence-backed counts are separated from subjective tie-breakers. `potential_coverage_improvement` is the number of affected items with no other located source monster; it avoids double counting within each candidate.",
        "",
        "| Component | Weight | Interpretation |",
        "|---|---:|---|",
    ]
    for key, policy in data["scoring_policy"].items():
        lines.append(f"| `{key}` | {policy['weight']} | {policy['basis']} |")
    lines += ["", "## Highest-priority unlocated monsters", "", "| Rank | Monster | Name | Items with no alternative | Affected items | Grade | Evidence score | Subjective tie-break |", "|---:|---:|---|---:|---:|---|---:|---:|"]
    for row in monsters[:50]:
        lines.append(f"| {row['priority_rank']} | `{row['MONSTER_INDEX']}` | {row.get('name_en') or 'Unknown'} | {row['potential_coverage_improvement']} | {row['associated_item_count']} | {row.get('grade') or 'Unknown'} | {row['evidence_score']} | {row['subjective_tiebreak_score']} |")
    lines += ["", "## Unknown map gap analysis", "", f"Unknown maps ranked: **{len(maps)}**", "", "Category counts: " + ", ".join(f"{key}={value}" for key, value in sorted(category_counts.items())), "", "| Rank | World key | Name | Category | Spawn metadata | Declared monster count | Score |", "|---:|---|---|---|---|---:|---:|"]
    for row in maps[:50]:
        lines.append(f"| {row['investigation_rank']} | `{row['WORLD_KEY']}` | {row.get('name_en') or 'Unknown'} | {row['category']} | `{row['has_spawn_records']}` | {row['declared_monster_count'] if row['declared_monster_count'] is not None else 'null'} | {row['investigation_priority_score']} |")
    lines += ["", "## Unrankable conclusions", "", *[f"- {item}" for item in data["unrankable_unknowns"]], "", "## Recommended use", "", "Investigate the highest-ranked monsters first when manual or native evidence becomes available. For native work, target the monster identifier and preserve the full spawn-table composite key. For manual work, verify the monster directly in-game and record the map evidence; do not promote a map category or declared spawn count into a monster relationship."]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--canonical", type=Path, default=DEFAULT_CANONICAL)
    parser.add_argument("--locations", type=Path, default=DEFAULT_LOCATIONS)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    args = parser.parse_args()
    data = build_priority(args.canonical, args.locations)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(data, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")
    write_report(data, args.report)
    print(json.dumps({"output": str(args.output), "report": str(args.report), "unlocated_monsters": len(data["ranked_unlocated_monsters"]), "unknown_maps": len(data["ranked_unknown_maps"])}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
