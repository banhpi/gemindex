#!/usr/bin/env python3
"""Generate an evidence-preserving monster-location verification queue."""
from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PRIORITY = ROOT / "data" / "monster_location_priority.json"
DEFAULT_LOCATIONS = ROOT / "data" / "monster_location_candidates.json"
DEFAULT_EXACT = ROOT / "data" / "monster_map_exact.json"
DEFAULT_CANONICAL = ROOT / "data" / "gem_loot_finder.json"
DEFAULT_OUTPUT = ROOT / "data" / "monster_location_evidence_queue.json"
DEFAULT_REPORT = ROOT / "data" / "reports" / "monster_location_evidence_queue.md"

STATUSES = {"OPEN", "IN_PROGRESS", "VERIFIED", "BLOCKED", "NEEDS_REVIEW"}
PRIORITIES = {"HIGH": 3, "MEDIUM": 2, "LOW": 1}
EVIDENCE_TYPES = [
    "NATIVE_SPAWN_TABLE_RECORD",
    "VERIFIED_IN_GAME_OBSERVATION",
    "SCREENSHOT_WITH_CONFIRMED_MONSTER_IDENTITY",
    "VERIFIED_MAP_MONSTER_IDENTIFIER_PAIR",
]


def load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def relative(path: Path) -> str:
    try:
        return path.resolve().relative_to(ROOT.resolve()).as_posix()
    except ValueError:
        return str(path)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def source_snapshot(paths: list[Path]) -> list[dict[str, Any]]:
    result = []
    for path in paths:
        result.append({"path": relative(path), "sha256": sha256(path), "bytes": path.stat().st_size})
    return result


def monster_priority(row: dict[str, Any]) -> str:
    if row.get("potential_coverage_improvement", 0) >= 10 or row.get("boss_classification", {}).get("is_boss"):
        return "HIGH"
    if row.get("potential_coverage_improvement", 0) >= 3:
        return "MEDIUM"
    return "LOW"


def map_priority(row: dict[str, Any]) -> str:
    if row.get("has_spawn_records") is True and (row.get("declared_monster_count") or 0) >= 5:
        return "HIGH"
    if row.get("has_spawn_records") is True:
        return "MEDIUM"
    return "LOW"


def task_sort_key(task: dict[str, Any]) -> tuple[int, float, str]:
    return (-PRIORITIES[task["priority"]], -float(task.get("impact", {}).get("score", 0)), task["task_id"])


def monster_tasks(priority_data: dict[str, Any]) -> list[dict[str, Any]]:
    tasks = []
    for row in priority_data.get("ranked_unlocated_monsters", []):
        if not row.get("associated_item_count"):
            continue
        priority = monster_priority(row)
        tasks.append({
            "task_id": f"MONSTER-{row['MONSTER_INDEX']}",
            "task_type": "MONSTER_VERIFICATION",
            "priority": priority,
            "status": "OPEN",
            "subject": {
                "MONSTER_INDEX": row["MONSTER_INDEX"],
                "name_en": row.get("name_en"),
                "grade": row.get("grade"),
                "level": row.get("level"),
            },
            "known_item_drops": row.get("associated_item_indexes", []),
            "affected_item_count": row.get("associated_item_count", 0),
            "items_with_no_other_located_source": row.get("items_with_no_other_located_source", []),
            "items_already_partially_covered": row.get("items_already_partially_covered", []),
            "existing_location_evidence": row.get("existing_verified_map_evidence", []),
            "evidence_needed": [
                "A verified MONSTER_INDEX to MAP_INDEX or WORLD_KEY pair",
                "A source reference identifying the evidence",
                "Confidence and content/build version when known",
            ],
            "verification_priority": row.get("priority_rank"),
            "known_references": [
                "data/monster_location_priority.json",
                "data/gem_loot_finder.json",
                "data/monster_location_candidates.json",
            ],
            "candidate_relationships": [],
            "verification_notes": row.get("recommended_verification_approach"),
            "impact": {
                "score": row.get("priority_score", 0),
                "potential_coverage_improvement": row.get("potential_coverage_improvement", 0),
                "evidence_score": row.get("evidence_score", 0),
                "subjective_tiebreak_score": row.get("subjective_tiebreak_score", 0),
            },
        })
    return tasks


def map_tasks(priority_data: dict[str, Any]) -> list[dict[str, Any]]:
    tasks = []
    for row in priority_data.get("ranked_unknown_maps", []):
        priority = map_priority(row)
        tasks.append({
            "task_id": f"MAP-{row['WORLD_KEY']}",
            "task_type": "MAP_VERIFICATION",
            "priority": priority,
            "status": "OPEN",
            "subject": {
                "WORLD_KEY": row["WORLD_KEY"],
                "MAP_INDEX": row.get("MAP_INDEX"),
                "name_en": row.get("name_en"),
                "area_en": row.get("area_en"),
            },
            "existing_map_type_evidence": {
                "category": row.get("category"),
                "category_evidence": row.get("category_evidence"),
            },
            "spawn_indicators": {
                "has_spawn_records": row.get("has_spawn_records"),
                "no_spawn_data_flag": row.get("no_spawn_data_flag"),
                "declared_monster_count": row.get("declared_monster_count"),
            },
            "known_verification_status": row.get("coverage_status", "UNKNOWN"),
            "evidence_needed": [
                "Map identifier: WORLD_KEY or MAP_INDEX",
                "If monsters are observed, a confirmed MONSTER_INDEX for each relationship",
                "Evidence source, confidence, and content/build version when known",
            ],
            "known_references": [
                "data/monster_location_priority.json",
                "data/gem_loot_finder.json",
                "data/monster_location_candidates.json",
            ],
            "candidate_relationships": [],
            "verification_notes": "Do not infer that this map contains monsters, or that it is empty, from the current status or spawn indicators.",
            "impact": {"score": row.get("investigation_priority_score", 0), "declared_monster_count": row.get("declared_monster_count")},
        })
    return tasks


def screenshot_tasks(exact_data: dict[str, Any], exact_path: Path) -> list[dict[str, Any]]:
    tasks = []
    for region in exact_data.get("regions", []):
        for ordinal, monster in enumerate(region.get("monsters", [])):
            if monster.get("monster_id") is not None:
                continue
            task_id = f"SCREENSHOT-{region.get('id')}-{ordinal + 1:02d}"
            candidates = []
            for candidate in monster.get("candidate_monsters", []):
                if isinstance(candidate, dict) and candidate.get("id") is not None:
                    candidates.append({
                        "MONSTER_INDEX": candidate.get("id"),
                        "level": candidate.get("level"),
                        "drop_count": candidate.get("drop_count"),
                        "status": "CANDIDATE",
                    })
            tasks.append({
                "task_id": task_id,
                "task_type": "SCREENSHOT_IDENTITY_RESOLUTION",
                "priority": "HIGH",
                "status": "OPEN",
                "subject": {
                    "WORLD_KEY": region.get("world_key"),
                    "map_name_en": region.get("name_en"),
                    "observed_monster_label": monster.get("name_en"),
                },
                "original_screenshot_reference": {
                    "source_image": region.get("source_image"),
                    "region_id": region.get("id"),
                    "source_path": relative(exact_path),
                },
                "candidate_relationships": candidates,
                "evidence_needed": [
                    "Confirmed identity of the observed monster label",
                    "The corresponding MONSTER_INDEX",
                    "The existing WORLD_KEY or MAP_INDEX confirmation",
                    "Screenshot or in-game/native evidence reference",
                ],
                "known_references": [relative(exact_path)],
                "verification_notes": "Candidate IDs are preserved for review and are not an automatic identity resolution.",
                "impact": {"score": 0, "affected_item_count": 0},
            })
    return tasks


def validate_queue(queue: dict[str, Any], root: Path = ROOT) -> list[str]:
    errors: list[str] = []
    tasks = queue.get("tasks", [])
    ids = [task.get("task_id") for task in tasks]
    if len(ids) != len(set(ids)):
        errors.append("duplicate task IDs")
    previous: tuple[int, float, str] | None = None
    for task in tasks:
        task_id = task.get("task_id")
        if not task_id:
            errors.append("missing task ID")
        if task.get("status") not in STATUSES:
            errors.append(f"invalid status: {task_id}")
        if task.get("conflicting_evidence") and task.get("status") == "VERIFIED":
            errors.append(f"conflicting evidence marked VERIFIED: {task_id}")
        if task.get("priority") not in PRIORITIES:
            errors.append(f"invalid priority: {task_id}")
        if not task.get("known_references"):
            errors.append(f"missing source references: {task_id}")
        if task.get("task_type") == "MONSTER_VERIFICATION" and task.get("subject", {}).get("MONSTER_INDEX") is None:
            errors.append(f"missing monster identifier: {task_id}")
        if task.get("task_type") == "MAP_VERIFICATION" and not (task.get("subject", {}).get("WORLD_KEY") or task.get("subject", {}).get("MAP_INDEX")):
            errors.append(f"missing map identifier: {task_id}")
        if task.get("task_type") == "SCREENSHOT_IDENTITY_RESOLUTION":
            if not task.get("candidate_relationships") and not task.get("subject", {}).get("observed_monster_label"):
                errors.append(f"screenshot task lacks label/candidate evidence: {task_id}")
        current = task_sort_key(task)
        if previous is not None and current < previous:
            errors.append(f"incorrect priority ordering at: {task_id}")
        previous = current
    for snapshot in queue.get("source_snapshot", []):
        path = root / snapshot["path"]
        if not path.exists():
            errors.append(f"missing source file: {snapshot['path']}")
        elif sha256(path) != snapshot.get("sha256"):
            errors.append(f"unexpected source change: {snapshot['path']}")
    return errors


def build_queue(priority_path: Path = DEFAULT_PRIORITY, locations_path: Path = DEFAULT_LOCATIONS, exact_path: Path = DEFAULT_EXACT, canonical_path: Path = DEFAULT_CANONICAL) -> dict[str, Any]:
    priority_data = load(priority_path)
    location_data = load(locations_path)
    exact_data = load(exact_path)
    tasks = monster_tasks(priority_data) + map_tasks(priority_data) + screenshot_tasks(exact_data, exact_path)
    tasks.sort(key=task_sort_key)
    queue = {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "status_values": sorted(STATUSES),
        "accepted_evidence_types": EVIDENCE_TYPES,
        "priority_policy": {
            "monster_high": "potential_coverage_improvement >= 10 OR explicit Field Boss grade",
            "monster_medium": "potential_coverage_improvement >= 3",
            "map_high": "has_spawn_records=true and declared_monster_count >= 5",
            "map_medium": "has_spawn_records=true",
            "screenshot_identity": "HIGH because identity is a prerequisite to preserve a verified relationship",
        },
        "source_snapshot": source_snapshot([priority_path, locations_path, exact_path, canonical_path]),
        "baseline": priority_data.get("baseline", {}),
        "tasks": tasks,
        "validation": {"task_count": len(tasks), "task_type_counts": dict(Counter(task["task_type"] for task in tasks))},
        "integration_policy": "Queue completion does not modify canonical exports. A VERIFIED task must be reviewed and integrated separately.",
    }
    queue["validation"]["errors"] = validate_queue(queue)
    return queue


def write_report(queue: dict[str, Any], path: Path = DEFAULT_REPORT) -> None:
    tasks = queue["tasks"]
    counts = Counter(task["task_type"] for task in tasks)
    priorities = Counter(task["priority"] for task in tasks)
    top_monsters = [task for task in tasks if task["task_type"] == "MONSTER_VERIFICATION"][:20]
    screenshots = [task for task in tasks if task["task_type"] == "SCREENSHOT_IDENTITY_RESOLUTION"]
    lines = [
        "# Monster Location Evidence Queue",
        "",
        "This queue is generated from existing priority, location, screenshot, and canonical loot artifacts. It creates verification work only; it does not assert new monster-map relationships.",
        "",
        "## Queue summary",
        "",
        f"- Total tasks: **{len(tasks)}**",
        f"- Monster verification tasks: **{counts['MONSTER_VERIFICATION']}**",
        f"- Unknown-map tasks: **{counts['MAP_VERIFICATION']}**",
        f"- Screenshot identity tasks: **{counts['SCREENSHOT_IDENTITY_RESOLUTION']}**",
        f"- Priority counts: **{dict(priorities)}**",
        f"- Queue validation errors: **{len(queue['validation']['errors'])}**",
        "",
        "## Accepted evidence",
        "",
        *[f"- `{kind}`" for kind in queue["accepted_evidence_types"]],
        "",
        "## Highest-impact monster tasks",
        "",
        "| Task | Priority | Monster | Name | Affected items | No alternative source | Status |",
        "|---|---|---:|---|---:|---:|---|",
    ]
    for task in top_monsters:
        subject = task["subject"]
        lines.append(f"| `{task['task_id']}` | {task['priority']} | `{subject['MONSTER_INDEX']}` | {subject.get('name_en') or 'Unknown'} | {task['affected_item_count']} | {len(task['items_with_no_other_located_source'])} | {task['status']} |")
    lines += ["", "## Screenshot identity tasks", "", "The following tasks retain unresolved labels and candidate IDs without automatically selecting one:", ""]
    for task in screenshots:
        subject = task["subject"]
        lines.append(f"- `{task['task_id']}` — `{subject['WORLD_KEY']}` — **{subject.get('map_name_en')}** — observed label **{subject.get('observed_monster_label')}** — candidates: `{[candidate['MONSTER_INDEX'] for candidate in task['candidate_relationships']]}`")
    lines += ["", "## Workflow", "", "1. Select an `OPEN` task by priority.", "2. Gather one accepted evidence type and record the exact source.", "3. Validate the `MONSTER_INDEX`, `MAP_INDEX`/`WORLD_KEY`, confidence, and build context.", "4. Set the task to `NEEDS_REVIEW`; do not set `VERIFIED` without evidence.", "5. Review contradictions and provenance, then integrate approved findings separately into canonical data.", "", "## Safety rules", "", "- Candidate IDs in screenshot tasks are not resolutions.", "- Map tasks do not imply that a map contains monsters.", "- Missing evidence leaves a task `OPEN`, `BLOCKED`, or `NEEDS_REVIEW`; it never creates a relationship.", "- Source fingerprints detect unexpected changes before regenerating the queue."]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--priority", type=Path, default=DEFAULT_PRIORITY)
    parser.add_argument("--locations", type=Path, default=DEFAULT_LOCATIONS)
    parser.add_argument("--exact", type=Path, default=DEFAULT_EXACT)
    parser.add_argument("--canonical", type=Path, default=DEFAULT_CANONICAL)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    args = parser.parse_args()
    queue = build_queue(args.priority, args.locations, args.exact, args.canonical)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(queue, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")
    write_report(queue, args.report)
    print(json.dumps({"output": str(args.output), "report": str(args.report), "tasks": len(queue["tasks"]), "errors": queue["validation"]["errors"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
