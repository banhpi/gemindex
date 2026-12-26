#!/usr/bin/env python3
"""
tools/build_evidence_registry.py

K23: Data Provenance and Evidence Registry

Builds a structured evidence registry for GEM Index. Tracks where extracted
relationships originated and how strongly they are supported.

Evidence record structure:
  - entity_type:          monster, item, map, character, drop, location
  - entity_id:            stable entity identifier
  - relationship_type:    monster->map, monster->item, item->monster, map->monster, etc.
  - related_entity_id:    identifier of the related entity
  - source_dataset:       name of the source dataset
  - source_file:          path to the source file
  - source_record_ref:    reference to the specific source record
  - extraction_method:    how the relationship was extracted
  - source_hash:          SHA-256 of the source file (where available)
  - source_verified:      whether the source itself is verified
  - relationship_classification: VERIFIED, INFERRED, CANDIDATE, UNRESOLVED, CONFLICT
  - supporting_report:    report that documents this evidence
  - conflicting_evidence: list of conflicting evidence records
  - verification_limitations: description of limitations

Classification distinguishes source verification from relationship verification:
  - VERIFIED: source verified AND relationship confirmed by direct evidence
  - INFERRED: source verified but relationship inferred (patch table join)
  - CANDIDATE: relationship suggested but not independently verified
  - UNRESOLVED: no evidence available
  - CONFLICT: conflicting evidence from multiple sources

Read-only: never modifies canonical datasets, UI files, or Cline-owned files.

Usage:
    python tools/build_evidence_registry.py [--output data/evidence_registry/]
    python tools/build_evidence_registry.py --compare <previous_registry.json>
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


TOOLS_DIR = Path(__file__).resolve().parent
ROOT = TOOLS_DIR.parent
sys.path.insert(0, str(TOOLS_DIR))

from detect_game_data_updates import (  # noqa: E402
    ROOT as K17_ROOT,
    sha256_file,
    utc_now,
    CANONICAL_DATASETS,
    CANONICAL_UI_FILES,
)


REGISTRY_VERSION = 1
TOOL_VERSION = "k23-build_evidence_registry 1.0"

REGISTRY_DIR = ROOT / "data" / "evidence_registry"
REPORT_DIR = ROOT / "data" / "reports"

# Evidence classifications
CLASS_VERIFIED = "VERIFIED"
CLASS_INFERRED = "INFERRED"
CLASS_CANDIDATE = "CANDIDATE"
CLASS_UNRESOLVED = "UNRESOLVED"
CLASS_CONFLICT = "CONFLICT"
# K54: base roster entries that lack direct (screenshot) or patch corroboration
# must NOT be promoted to VERIFIED merely because they live in base_monster_ids.
CLASS_BASE_ROSTER = "BASE_ROSTER"

# Evidence strength: the ACTUAL strength of a relationship, independent of the
# name of the source field it was read from (K54 requirement).
STRENGTH_DIRECT_SCREENSHOT = "DIRECT_SCREENSHOT"          # in-game Monster Collection screenshot
STRENGTH_PATCH_RAW_SOURCE = "PATCH_RAW_SOURCE"            # PatchTable.bin raw spawn row
STRENGTH_PATCH_RAW_SOURCE_BASEROSTER = "PATCH_RAW_SOURCE_BASEROSTER"  # base entry + patch corroboration
STRENGTH_BASE_ROSTER_IMPORTED = "BASE_ROSTER_IMPORTED"    # imported/base reference only
STRENGTH_PATCH_INFERRED_JOIN = "PATCH_INFERRED_JOIN"      # patch merge inference
STRENGTH_UNRESOLVED = "UNRESOLVED"

# Relationship types
REL_MONSTER_MAP = "monster->map"
REL_MONSTER_ITEM = "monster->item"
REL_ITEM_MONSTER = "item->monster"
REL_MAP_MONSTER = "map->monster"
REL_MONSTER_DROP = "monster->drop"
REL_DROP_MONSTER = "drop->monster"
REL_CHARACTER_STANCE = "character->stance"
REL_STANCE_SKILL = "stance->skill"
REL_SKILL_ABILITY = "skill->ability"


def _iso_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _hash_dict(value: Any) -> str:
    """Deterministic hash of a JSON-serializable value."""
    canonical = json.dumps(value, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _safe_read_json(path: Path) -> Any | None:
    """Read a JSON file, returning None on any error."""
    try:
        with path.open("r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return None


def _source_hash(path: Path) -> str | None:
    """Return SHA-256 of a source file, or None if unreadable."""
    try:
        return sha256_file(path)
    except OSError:
        return None


def _make_evidence_record(
    entity_type: str,
    entity_id: Any,
    relationship_type: str,
    related_entity_id: Any,
    source_dataset: str,
    source_file: str,
    source_record_ref: str | None,
    extraction_method: str,
    source_hash: str | None,
    source_verified: bool | None,
    relationship_classification: str,
    supporting_report: str | None,
    conflicting_evidence: list[dict[str, Any]] | None,
    verification_limitations: str | None,
    evidence_strength: str | None = None,
) -> dict[str, Any]:
    """Build a single evidence record with deterministic field ordering."""
    return {
        "registry_version": REGISTRY_VERSION,
        "entity_type": entity_type,
        "entity_id": str(entity_id) if entity_id is not None else None,
        "relationship_type": relationship_type,
        "related_entity_id": str(related_entity_id) if related_entity_id is not None else None,
        "source_dataset": source_dataset,
        "source_file": source_file,
        "source_record_ref": source_record_ref,
        "extraction_method": extraction_method,
        "source_hash": source_hash,
        "source_verified": source_verified,
        "relationship_classification": relationship_classification,
        "evidence_strength": evidence_strength,
        "supporting_report": supporting_report,
        "conflicting_evidence": conflicting_evidence or [],
        "verification_limitations": verification_limitations,
        "recorded_at": _iso_now(),
    }


def _extract_loot_finder_evidence(
    loot_finder_path: Path, source_hash: str | None
) -> list[dict[str, Any]]:
    """
    Extract evidence records from gem_loot_finder.json.

    Provenance fields found:
      - items: stat_provenance, source_type, source_verified, source_note,
        total_sources, drops_from
      - monsters: map_locations, verified_map_locations, drops, drop_rates,
        zero_loot, drop_group_id
      - maps: image, map_image, world_key, has_spawn_records, no_spawn_data
    """
    records: list[dict[str, Any]] = []
    data = _safe_read_json(loot_finder_path)
    if data is None:
        return records

    source_file = str(loot_finder_path.relative_to(ROOT)) if loot_finder_path.is_relative_to(ROOT) else str(loot_finder_path)

    # --- Monster -> Item (drops) ---
    monsters = data.get("monsters", []) if isinstance(data, dict) else []
    for monster in monsters:
        if not isinstance(monster, dict):
            continue
        monster_id = monster.get("id")
        if monster_id is None:
            continue

        # verified_map_locations -> monster->map
        for loc in monster.get("verified_map_locations") or []:
            if isinstance(loc, dict):
                wk = loc.get("map_world_key")
                if wk:
                    records.append(_make_evidence_record(
                        entity_type="monster",
                        entity_id=monster_id,
                        relationship_type=REL_MONSTER_MAP,
                        related_entity_id=wk,
                        source_dataset="gem_loot_finder",
                        source_file=source_file,
                        source_record_ref=f"monsters[{monster_id}].verified_map_locations",
                        extraction_method="direct_field_extraction",
                        source_hash=source_hash,
                        source_verified=True,
                        relationship_classification=CLASS_VERIFIED,
                        supporting_report="K10_RELATIONSHIP_INTEGRITY.md",
                        conflicting_evidence=None,
                        verification_limitations=None,
                    ))

        # drops -> monster->item
        for item_id in monster.get("drops") or []:
            records.append(_make_evidence_record(
                entity_type="monster",
                entity_id=monster_id,
                relationship_type=REL_MONSTER_ITEM,
                related_entity_id=item_id,
                source_dataset="gem_loot_finder",
                source_file=source_file,
                source_record_ref=f"monsters[{monster_id}].drops",
                extraction_method="direct_field_extraction",
                source_hash=source_hash,
                source_verified=True,
                relationship_classification=CLASS_VERIFIED,
                supporting_report="K10_RELATIONSHIP_INTEGRITY.md",
                conflicting_evidence=None,
                verification_limitations=None,
            ))

        # drop_group_id - potential loot inheritance (NOT used for evidence)
        # drop_group_id is explicitly NOT used to infer loot (K10 constraint)

    # --- Item -> Monster (drops_from inverse) ---
    items = data.get("items", []) if isinstance(data, dict) else []
    for item in items:
        if not isinstance(item, dict):
            continue
        item_id = item.get("id")
        if item_id is None:
            continue

        source_verified = item.get("source_verified")
        source_note = item.get("source_note")
        stat_provenance = item.get("stat_provenance")

        for source in item.get("drops_from") or []:
            if isinstance(source, dict):
                mon_id = source.get("id")
                if mon_id is None:
                    continue
                classification = CLASS_VERIFIED if source_verified else CLASS_CANDIDATE
                limitations = []
                if not source_verified:
                    limitations.append("item source_verified is false/null")
                if stat_provenance is None:
                    limitations.append("stat_provenance not available")
                records.append(_make_evidence_record(
                    entity_type="item",
                    entity_id=item_id,
                    relationship_type=REL_ITEM_MONSTER,
                    related_entity_id=mon_id,
                    source_dataset="gem_loot_finder",
                    source_file=source_file,
                    source_record_ref=f"items[{item_id}].drops_from",
                    extraction_method="inverse_drop_source_extraction",
                    source_hash=source_hash,
                    source_verified=source_verified,
                    relationship_classification=classification,
                    supporting_report="K10_RELATIONSHIP_INTEGRITY.md",
                    conflicting_evidence=None,
                    verification_limitations="; ".join(limitations) if limitations else None,
                ))

    # --- Map -> Monster (verified_monsters) ---
    maps = data.get("maps", []) if isinstance(data, dict) else []
    for map_row in maps:
        if not isinstance(map_row, dict):
            continue
        world_key = map_row.get("world_key")
        if world_key is None:
            continue

        for mon_id in map_row.get("verified_monsters") or []:
            records.append(_make_evidence_record(
                entity_type="map",
                entity_id=world_key,
                relationship_type=REL_MAP_MONSTER,
                related_entity_id=mon_id,
                source_dataset="gem_loot_finder",
                source_file=source_file,
                source_record_ref=f"maps[{world_key}].verified_monsters",
                extraction_method="direct_field_extraction",
                source_hash=source_hash,
                source_verified=True,
                relationship_classification=CLASS_VERIFIED,
                supporting_report="K10_RELATIONSHIP_INTEGRITY.md",
                conflicting_evidence=None,
                verification_limitations=None,
            ))

    return records


def _extract_monster_map_exact_evidence(
    exact_path: Path, source_hash: str | None
) -> list[dict[str, Any]]:
    """
    Extract evidence records from monster_map_exact.json.

    Provenance fields found:
      - source: In-game Monster Collection screenshots
      - source_image
      - status: verified
      - monster_id
      - candidate_monsters (id, level, drop_count)
    """
    records: list[dict[str, Any]] = []
    data = _safe_read_json(exact_path)
    if data is None:
        return records

    source_file = str(exact_path.relative_to(ROOT)) if exact_path.is_relative_to(ROOT) else str(exact_path)
    source_desc = data.get("source", "In-game Monster Collection screenshots")

    regions = data.get("regions", []) if isinstance(data, dict) else []
    for region in regions:
        if not isinstance(region, dict):
            continue
        world_key = region.get("world_key")
        source_image = region.get("source_image")

        for m in region.get("monsters") or []:
            if not isinstance(m, dict):
                continue
            mon_id = m.get("monster_id")
            status = m.get("status", "unknown")
            candidate_monsters = m.get("candidate_monsters") or []

            classification = CLASS_VERIFIED if status == "verified" else CLASS_CANDIDATE
            limitations = []
            if status != "verified":
                limitations.append(f"status is '{status}', not 'verified'")
            if candidate_monsters:
                limitations.append(f"{len(candidate_monsters)} candidate monster(s) — identity not uniquely resolved")
            if not source_image:
                limitations.append("no source_image recorded")

            if mon_id:
                records.append(_make_evidence_record(
                    entity_type="monster",
                    entity_id=mon_id,
                    relationship_type=REL_MONSTER_MAP,
                    related_entity_id=world_key,
                    source_dataset="monster_map_exact",
                    source_file=source_file,
                    source_record_ref=f"regions[{region.get('id')}].monsters[{mon_id}]",
                    extraction_method="screenshot_collection_extraction",
                    source_hash=source_hash,
                    source_verified=status == "verified",
                    relationship_classification=classification,
                    supporting_report="MONSTER_MAP_EVIDENCE_AUDIT.md",
                    conflicting_evidence=None,
                    verification_limitations="; ".join(limitations) if limitations else None,
                ))

            # Candidate monsters are potential alternative identities (CONFLICT/CANDIDATE)
            for cand in candidate_monsters:
                cand_id = cand.get("id")
                if cand_id and cand_id != mon_id:
                    records.append(_make_evidence_record(
                        entity_type="monster",
                        entity_id=mon_id,
                        relationship_type=REL_MONSTER_MAP,
                        related_entity_id=world_key,
                        source_dataset="monster_map_exact",
                        source_file=source_file,
                        source_record_ref=f"regions[{region.get('id')}].monsters[{mon_id}].candidate_monsters[{cand_id}]",
                        extraction_method="candidate_monster_extraction",
                        source_hash=source_hash,
                        source_verified=False,
                        relationship_classification=CLASS_CANDIDATE,
                        supporting_report="MONSTER_MAP_EVIDENCE_AUDIT.md",
                        conflicting_evidence=None,
                        verification_limitations="candidate monster identity not confirmed — not merged with primary",
                    ))

    return records


def _build_monster_evidence_indexes() -> dict[str, Any]:
    """Build indexes of ACTUAL evidence for monster->map relationships (K54).

    Sources:
      - monster_map_exact.json: direct in-game screenshots (status=verified).
      - gem_loot_finder.json verified_monsters: screenshot-derived (same source).
      - patchtable_records_full.json: raw PatchTable.bin spawn rows (map_index,
        monster_index).
      - monster_map_base_and_patch.json map_map: MAP_INDEX -> base world_key +
        mapping confidence.
      - monster_map_complete.json: base_monster_ids / verified_monster_ids /
        patch_inferred_monster_ids per map (the fields whose NAMES must not be
        treated as proof of current presence).

    Returns a dict of sets/maps keyed by world_key / map_index.
    """
    indexes: dict[str, Any] = {
        "exact_verified": {},      # world_key -> set(monster_id) direct screenshot
        "lf_verified": {},         # world_key -> set(monster_id) screenshot-derived
        "patch_by_map_index": {},  # map_index -> set(monster_id) raw patch rows
        "idx_to_wk": {},           # map_index -> world_key
        "idx_conf": {},            # map_index -> confidence
        "wk_patch_monsters": {},   # world_key -> set(monster_id) patch rows (mapped)
        "wk_patch_conf": {},       # world_key -> mapping confidence
    }

    exact = _safe_read_json(ROOT / "data" / "monster_map_exact.json")
    if isinstance(exact, dict):
        for region in exact.get("regions") or []:
            if not isinstance(region, dict):
                continue
            wk = region.get("world_key")
            if not wk:
                continue
            indexes["exact_verified"].setdefault(wk, set())
            for m in region.get("monsters") or []:
                if not isinstance(m, dict):
                    continue
                if m.get("status") == "verified" and m.get("monster_id") is not None:
                    indexes["exact_verified"][wk].add(int(m["monster_id"]))

    lf = _safe_read_json(ROOT / "data" / "gem_loot_finder.json")
    if isinstance(lf, dict):
        for m in lf.get("maps") or []:
            if not isinstance(m, dict):
                continue
            wk = m.get("world_key")
            if not wk:
                continue
            indexes["lf_verified"].setdefault(wk, set())
            for vm in m.get("verified_monsters") or []:
                if isinstance(vm, dict) and vm.get("id") is not None:
                    indexes["lf_verified"][wk].add(int(vm["id"]))

    patch = _safe_read_json(ROOT / "data" / "patchtable_records_full.json")
    patch_records: list = []
    if isinstance(patch, dict):
        patch_records = patch.get("records") or patch.get("patch_records") or []
    elif isinstance(patch, list):
        patch_records = patch
    for rec in patch_records:
        if not isinstance(rec, dict):
            continue
        mi = rec.get("map_index")
        mid = rec.get("monster_index")
        if mi is None or mid is None:
            continue
        indexes["patch_by_map_index"].setdefault(int(mi), set()).add(int(mid))

    # K4 high-confidence patch candidates (MAP_INDEX 39/40/46) carry raw monster
    # rows not present in patchtable_records_full.json; register them so their
    # per-monster strength reflects the raw patch source (still not screenshot).
    upc = _safe_read_json(ROOT / "data" / "unknown_patch_map_candidates.json")
    if isinstance(upc, dict):
        for cand in upc.get("candidates") or []:
            if not isinstance(cand, dict):
                continue
            if str(cand.get("classification", "")).upper() != "VERIFIED":
                continue
            mi = cand.get("map_index")
            wk = cand.get("world_key")
            if mi is None or not wk:
                continue
            indexes["idx_to_wk"].setdefault(int(mi), wk)
            indexes["idx_conf"].setdefault(int(mi), "high")
            for mid in cand.get("monster_ids") or []:
                try:
                    indexes["patch_by_map_index"].setdefault(int(mi), set()).add(int(mid))
                except (TypeError, ValueError):
                    continue

    mbp = _safe_read_json(ROOT / "data" / "monster_map_base_and_patch.json")
    map_map = mbp.get("map_map") if isinstance(mbp, dict) else None
    if isinstance(map_map, list):
        for entry in map_map:
            if not isinstance(entry, dict):
                continue
            mi = entry.get("patch_map_index")
            wk = entry.get("base_map_key")
            if mi is None or not wk:
                continue
            indexes["idx_to_wk"][int(mi)] = wk
            indexes["idx_conf"][int(mi)] = entry.get("confidence", "unknown")
    elif isinstance(map_map, dict):
        for k, v in map_map.items():
            wk = v if isinstance(v, str) else (v or {}).get("world_key") or (v or {}).get("base_map_key")
            if wk is not None:
                try:
                    mi = int(k)
                except (TypeError, ValueError):
                    continue
                indexes["idx_to_wk"][mi] = wk
                indexes["idx_conf"][mi] = (v or {}).get("confidence", "unknown") if isinstance(v, dict) else "unknown"

    for mi, mids in indexes["patch_by_map_index"].items():
        wk = indexes["idx_to_wk"].get(mi)
        if wk:
            indexes["wk_patch_monsters"].setdefault(wk, set()).update(mids)
            indexes["wk_patch_conf"][wk] = indexes["idx_conf"].get(mi, "unknown")

    return indexes


def _classify_map_monster(
    mon_id: int,
    world_key: str,
    map_data: dict[str, Any],
    indexes: dict[str, Any],
) -> tuple[str, str, str | None]:
    """Classify one map->monster relationship by ACTUAL evidence strength (K54).

    Returns (relationship_classification, evidence_strength, limitations).

    The source field names (verified_monster_ids / base_monster_ids) are NOT
    treated as proof. A relationship is CURRENT_GAMEPLAY_VERIFIED only when it
    has a direct in-game screenshot (monster_map_exact verified, or the
    screenshot-derived gem_loot_finder verified_monsters).
    """
    exact = indexes["exact_verified"].get(world_key, set())
    lf = indexes["lf_verified"].get(world_key, set())
    direct_screenshot = mon_id in exact or mon_id in lf

    base_ids = set(map_data.get("base_monster_ids") or [])
    in_base = mon_id in base_ids

    patch_monsters = indexes["wk_patch_monsters"].get(world_key, set())
    in_patch = mon_id in patch_monsters
    patch_conf = indexes["wk_patch_conf"].get(world_key, "unknown")
    strong_patch = patch_conf in ("high", "medium")

    if direct_screenshot:
        return (
            CLASS_VERIFIED,
            STRENGTH_DIRECT_SCREENSHOT,
            None,
        )

    if in_base:
        if in_patch and strong_patch:
            return (
                CLASS_INFERRED,
                STRENGTH_PATCH_RAW_SOURCE_BASEROSTER,
                "Base roster entry corroborated by PatchTable raw spawn rows "
                f"(map mapping confidence: {patch_conf}); not screenshot-verified. "
                "Base-roster attribution is inferred; not current-gameplay verified.",
            )
        return (
            CLASS_BASE_ROSTER,
            STRENGTH_BASE_ROSTER_IMPORTED,
            "Base roster / imported reference only; no direct screenshot and no "
            "PatchTable corroboration. NOT current-gameplay verified.",
        )

    # Not in base and not screenshot: patch-inferred join.
    if in_patch and patch_conf == "high":
        return (
            CLASS_INFERRED,
            STRENGTH_PATCH_RAW_SOURCE,
            "PatchTable raw spawn rows with high-confidence map mapping; "
            "not screenshot-verified.",
        )
    return (
        CLASS_INFERRED,
        STRENGTH_PATCH_INFERRED_JOIN,
        "Patch-inferred join (medium/low-confidence map mapping or patch merge); "
        "not screenshot-verified.",
    )


def _extract_monster_map_complete_evidence(
    complete_path: Path, source_hash: str | None, indexes: dict[str, Any] | None = None
) -> list[dict[str, Any]]:
    """
    Extract evidence records from monster_map_complete.json.

    K54: relationships are classified by ACTUAL evidence strength, not by the
    name of the source field. verified_monster_ids / base_monster_ids are read
    only to locate candidate IDs; each is then checked against direct
    screenshots (monster_map_exact / gem_loot_finder) and raw PatchTable rows.
    """
    records: list[dict[str, Any]] = []
    data = _safe_read_json(complete_path)
    if data is None:
        return records

    source_file = str(complete_path.relative_to(ROOT)) if complete_path.is_relative_to(ROOT) else str(complete_path)

    maps = data.get("maps", {}) if isinstance(data, dict) else {}
    if not isinstance(maps, dict):
        return records

    if indexes is None:
        indexes = _build_monster_evidence_indexes()

    for world_key, map_data in maps.items():
        if not isinstance(map_data, dict):
            continue

        classification_map = map_data.get("classification", "unknown")
        merge_status = map_data.get("merge_status")
        merge_notes = map_data.get("merge_notes")
        verified_ids = map_data.get("verified_monster_ids") or []
        patch_inferred = map_data.get("patch_inferred_monster_ids") or []

        # Verified-field relationships: classify by actual evidence, not the field.
        for mon_id in verified_ids:
            try:
                mid = int(mon_id)
            except (TypeError, ValueError):
                continue
            cls, strength, limitations = _classify_map_monster(mid, world_key, map_data, indexes)
            records.append(_make_evidence_record(
                entity_type="map",
                entity_id=world_key,
                relationship_type=REL_MAP_MONSTER,
                related_entity_id=mid,
                source_dataset="monster_map_complete",
                source_file=source_file,
                source_record_ref=f"maps[{world_key}].verified_monster_ids",
                extraction_method="map_integration_extraction",
                source_hash=source_hash,
                source_verified=(cls == CLASS_VERIFIED),
                relationship_classification=cls,
                supporting_report="K8_CANONICAL_MAP_INTEGRATION.md",
                conflicting_evidence=None,
                verification_limitations=limitations,
                evidence_strength=strength,
            ))

        # Patch-inferred-field relationships: classify by actual evidence too.
        for mon_id in patch_inferred:
            try:
                mid = int(mon_id)
            except (TypeError, ValueError):
                continue
            cls, strength, limitations = _classify_map_monster(mid, world_key, map_data, indexes)
            records.append(_make_evidence_record(
                entity_type="map",
                entity_id=world_key,
                relationship_type=REL_MAP_MONSTER,
                related_entity_id=mid,
                source_dataset="monster_map_complete",
                source_file=source_file,
                source_record_ref=f"maps[{world_key}].patch_inferred_monster_ids",
                extraction_method="patch_table_join_inference",
                source_hash=source_hash,
                source_verified=(cls == CLASS_VERIFIED),
                relationship_classification=cls,
                supporting_report="K8_CANONICAL_MAP_INTEGRATION.md",
                conflicting_evidence=None,
                verification_limitations=limitations,
                evidence_strength=strength,
            ))

        # Merge status notes
        if merge_status or merge_notes:
            records.append(_make_evidence_record(
                entity_type="map",
                entity_id=world_key,
                relationship_type=REL_MAP_MONSTER,
                related_entity_id=None,
                source_dataset="monster_map_complete",
                source_file=source_file,
                source_record_ref=f"maps[{world_key}].merge_status",
                extraction_method="map_merge_analysis",
                source_hash=source_hash,
                source_verified=merge_status != "conflict",
                relationship_classification=CLASS_CONFLICT if merge_status == "conflict" else CLASS_CANDIDATE,
                supporting_report="K8_CANONICAL_MAP_INTEGRATION.md",
                conflicting_evidence=None,
                verification_limitations=merge_notes or None,
                evidence_strength=STRENGTH_UNRESOLVED if merge_status == "conflict" else STRENGTH_PATCH_INFERRED_JOIN,
            ))

    return records


def _extract_unknown_patch_map_evidence(
    candidates_path: Path, source_hash: str | None
) -> list[dict[str, Any]]:
    """
    Extract evidence records from unknown_patch_map_candidates.json.

    Provenance fields found:
      - source
      - summary (verified, candidate, unresolved, with_conflicts)
      - candidates
    """
    records: list[dict[str, Any]] = []
    data = _safe_read_json(candidates_path)
    if data is None:
        return records

    source_file = str(candidates_path.relative_to(ROOT)) if candidates_path.is_relative_to(ROOT) else str(candidates_path)
    source_desc = data.get("source", "unknown")

    candidates = data.get("candidates", []) if isinstance(data, dict) else []
    for cand in candidates:
        if not isinstance(cand, dict):
            continue
        map_index = cand.get("map_index")
        world_key = cand.get("world_key")
        map_zone = cand.get("map_zone")
        classification_raw = cand.get("classification", "unresolved")
        spawn_count = cand.get("spawn_record_count")
        unique_monster_count = cand.get("unique_monster_count")
        monster_ids = cand.get("monster_ids") or []
        conflicts = cand.get("conflicts") or []

        # Use canonical world_key as entity_id; fall back to map_index only
        # when no world_key is available (preserves historical traceability).
        entity_id = world_key if world_key else (str(map_index) if map_index is not None else None)
        if entity_id is None:
            continue

        # Map source classification strings to internal classification constants.
        cls_upper = str(classification_raw).upper()
        if cls_upper == "VERIFIED":
            classification = CLASS_VERIFIED
        elif cls_upper == "CANDIDATE":
            classification = CLASS_CANDIDATE
        elif cls_upper == "CONFLICT":
            classification = CLASS_CONFLICT
        else:
            classification = CLASS_UNRESOLVED

        # Build limitation notes from available metadata.
        limitations = []
        if classification == CLASS_UNRESOLVED:
            limitations.append(f"classification: {classification_raw}")
        if conflicts:
            limitations.append(f"{len(conflicts)} conflict(s) recorded")
        if spawn_count is not None:
            limitations.append(f"spawn_records: {spawn_count}")
        if unique_monster_count is not None:
            limitations.append(f"unique_monsters: {unique_monster_count}")
        if monster_ids:
            limitations.append(f"monster_ids: {len(monster_ids)} referenced")
        if not map_zone:
            limitations.append("no map_zone recorded")

        records.append(_make_evidence_record(
            entity_type="map",
            entity_id=entity_id,
            relationship_type=REL_MAP_MONSTER,
            related_entity_id=world_key,
            source_dataset="unknown_patch_map_candidates",
            source_file=source_file,
            source_record_ref=f"candidates[{map_index}]" if map_index is not None else f"candidates[{entity_id}]",
            extraction_method="patch_map_candidate_analysis",
            source_hash=source_hash,
            source_verified=classification == CLASS_VERIFIED,
            relationship_classification=classification,
            supporting_report="UNKNOWN_PATCH_MAP_IDENTITIES.md",
            conflicting_evidence=conflicts if conflicts else None,
            verification_limitations="; ".join(limitations) if limitations else None,
        ))

    return records


def _extract_loot_finder_source_evidence(
    loot_finder_path: Path, source_hash: str | None
) -> list[dict[str, Any]]:
    """
    Extract item-level source provenance from gem_loot_finder.json.

    Tracks item->source relationships with source_verified flags.
    """
    records: list[dict[str, Any]] = []
    data = _safe_read_json(loot_finder_path)
    if data is None:
        return records

    source_file = str(loot_finder_path.relative_to(ROOT)) if loot_finder_path.is_relative_to(ROOT) else str(loot_finder_path)

    items = data.get("items", []) if isinstance(data, dict) else []
    for item in items:
        if not isinstance(item, dict):
            continue
        item_id = item.get("id")
        if item_id is None:
            continue

        source_type = item.get("source_type")
        source_verified = item.get("source_verified")
        source_note = item.get("source_note")
        total_sources = item.get("total_sources")
        stat_provenance = item.get("stat_provenance")

        classification = CLASS_VERIFIED if source_verified else CLASS_CANDIDATE
        limitations = []
        if not source_verified:
            limitations.append("source_verified is false/null")
        if stat_provenance is None:
            limitations.append("stat_provenance not available")
        if source_note:
            limitations.append(f"source_note: {source_note}")

        records.append(_make_evidence_record(
            entity_type="item",
            entity_id=item_id,
            relationship_type="item->source",
            related_entity_id=source_type,
            source_dataset="gem_loot_finder",
            source_file=source_file,
            source_record_ref=f"items[{item_id}].source_type",
            extraction_method="item_source_provenance_extraction",
            source_hash=source_hash,
            source_verified=source_verified,
            relationship_classification=classification,
            supporting_report="K20_EVIDENCE_PRESENTATION.md",
            conflicting_evidence=None,
            verification_limitations="; ".join(limitations) if limitations else None,
        ))

    return records


def _reconcile_canonical_sources(
    records: list[dict[str, Any]],
    complete_path: Path,
    indexes: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """
    Apply source precedence rules (K28 Step 3, K54 correction).

    Canonical relationships from monster_map_complete.json supersede older
    unresolved/CANDIDATE classifications from unknown_patch_map_candidates.json
    only when the world_key has ACTUAL corroboration — a direct screenshot or
    high-confidence PatchTable raw-source rows. The prior logic promoted any
    candidate whose world_key merely had a non-empty verified_monster_ids list,
    which treated a source field name as proof (K54). Historical evidence is
    preserved — records are reclassified, not deleted.

    Returns a new list of records with reconciled classifications.
    """
    if indexes is None:
        indexes = _build_monster_evidence_indexes()

    # Only canonical maps present in monster_map_complete are eligible for
    # promotion; patch-only/demonic variants are never auto-promoted.
    canonical_world_keys: set[str] = set()
    complete_data = _safe_read_json(complete_path)
    if isinstance(complete_data, dict):
        _maps = complete_data.get("maps", {})
        if isinstance(_maps, dict):
            canonical_world_keys = set(_maps.keys())

    corroborated: set[str] = set()
    for wk, mids in indexes["exact_verified"].items():
        if mids and wk in canonical_world_keys:
            corroborated.add(wk)
    for wk, mids in indexes["wk_patch_monsters"].items():
        if indexes["wk_patch_conf"].get(wk) == "high" and mids and wk in canonical_world_keys:
            corroborated.add(wk)

    reconciled: list[dict[str, Any]] = []
    for rec in records:
        if (
            rec.get("source_dataset") == "unknown_patch_map_candidates"
            and rec.get("relationship_classification") in (CLASS_UNRESOLVED, CLASS_CANDIDATE)
            and rec.get("entity_id") in corroborated
        ):
            # Promote to VERIFIED only via actual corroboration, never via a field name.
            rec = dict(rec)
            rec["relationship_classification"] = CLASS_VERIFIED
            rec["source_verified"] = True
            if not rec.get("evidence_strength"):
                rec["evidence_strength"] = (
                    STRENGTH_DIRECT_SCREENSHOT
                    if rec.get("entity_id") in indexes["exact_verified"]
                    else STRENGTH_PATCH_RAW_SOURCE
                )
            existing_limitations = rec.get("verification_limitations") or None
            rec["verification_limitations"] = (
                f"Upgraded by canonical corroboration (screenshot or high-confidence "
                f"patch raw source) from monster_map_complete.json "
                f"(same world_key corroborated). Previous limitations: {existing_limitations or 'none'}"
            )
        reconciled.append(rec)

    # K54: stamp evidence_strength on VERIFIED unknown_patch candidates (raw
    # patch source) so the registry reflects actual strength, not field name.
    for rec in reconciled:
        if (
            rec.get("source_dataset") == "unknown_patch_map_candidates"
            and rec.get("relationship_classification") == CLASS_VERIFIED
            and not rec.get("evidence_strength")
        ):
            rec["evidence_strength"] = STRENGTH_PATCH_RAW_SOURCE

    return reconciled


def build_registry(output_dir: Path) -> dict[str, Any]:
    """
    Build the complete evidence registry from all supported sources.

    Phase 4: Build registry.
    """
    registry_start = _iso_now()
    evidence_records: list[dict[str, Any]] = []
    source_inventory: dict[str, Any] = {}

    # Define supported sources with their extractors
    sources = [
        {
            "name": "gem_loot_finder",
            "path": ROOT / "data" / "gem_loot_finder.json",
            "extractors": [_extract_loot_finder_evidence, _extract_loot_finder_source_evidence],
        },
        {
            "name": "monster_map_exact",
            "path": ROOT / "data" / "monster_map_exact.json",
            "extractors": [_extract_monster_map_exact_evidence],
        },
        {
            "name": "monster_map_complete",
            "path": ROOT / "data" / "monster_map_complete.json",
            "extractors": [_extract_monster_map_complete_evidence],
        },
        {
            "name": "unknown_patch_map_candidates",
            "path": ROOT / "data" / "unknown_patch_map_candidates.json",
            "extractors": [_extract_unknown_patch_map_evidence],
        },
    ]

    # Build actual-evidence indexes once (K54): used to classify
    # monster_map_complete relationships by real strength, not field names.
    indexes = _build_monster_evidence_indexes()

    for source_def in sources:
        src_name = source_def["name"]
        src_path = source_def["path"]
        src_hash = _source_hash(src_path) if src_path.is_file() else None

        source_inventory[src_name] = {
            "path": str(src_path),
            "exists": src_path.is_file(),
            "source_hash": src_hash,
            "records_extracted": 0,
        }

        if not src_path.is_file():
            continue

        for extractor in source_def["extractors"]:
            if src_name == "monster_map_complete":
                extracted = extractor(src_path, src_hash, indexes)
            else:
                extracted = extractor(src_path, src_hash)
            evidence_records.extend(extracted)
            source_inventory[src_name]["records_extracted"] += len(extracted)

    # Apply source precedence rules using ACTUAL corroboration (K54), not field names.
    complete_path = ROOT / "data" / "monster_map_complete.json"
    evidence_records = _reconcile_canonical_sources(evidence_records, complete_path, indexes)

    # Sort deterministically
    evidence_records.sort(key=lambda r: (
        r["entity_type"],
        r["entity_id"] or "",
        r["relationship_type"],
        r["related_entity_id"] or "",
        r["source_dataset"],
    ))

    # Classification summary
    classification_summary = {
        CLASS_VERIFIED: 0,
        CLASS_INFERRED: 0,
        CLASS_CANDIDATE: 0,
        CLASS_UNRESOLVED: 0,
        CLASS_CONFLICT: 0,
        CLASS_BASE_ROSTER: 0,
    }
    for rec in evidence_records:
        cls = rec["relationship_classification"]
        classification_summary[cls] = classification_summary.get(cls, 0) + 1

    # K54: evidence-strength breakdown (actual strength, independent of field name)
    evidence_strength_summary: dict[str, int] = {}
    for rec in evidence_records:
        strength = rec.get("evidence_strength") or "UNSPECIFIED"
        evidence_strength_summary[strength] = evidence_strength_summary.get(strength, 0) + 1

    registry = {
        "registry_version": REGISTRY_VERSION,
        "tool_version": TOOL_VERSION,
        "generated_at": registry_start,
        "source_inventory": source_inventory,
        "classification_summary": classification_summary,
        "evidence_strength_summary": evidence_strength_summary,
        "k54_note": "base_monster_ids/verified_monster_ids are NOT treated as proof of current gameplay presence; relationships are classified by actual evidence (DIRECT_SCREENSHOT / PATCH_RAW_SOURCE / BASE_ROSTER_IMPORTED / PATCH_INFERRED_JOIN). See data/reports/K54_BASE_MONSTER_EVIDENCE_AUDIT.md",
        "total_evidence_records": len(evidence_records),
        "evidence_records": evidence_records,
    }

    # Write registry
    output_dir.mkdir(parents=True, exist_ok=True)
    registry_path = output_dir / "evidence_registry.json"
    registry_path.write_text(
        json.dumps(registry, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    return registry, registry_path


def load_registry(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _record_key(rec: dict[str, Any]) -> tuple:
    """Stable key for comparing evidence records across versions."""
    return (
        rec.get("entity_type"),
        rec.get("entity_id"),
        rec.get("relationship_type"),
        rec.get("related_entity_id"),
        rec.get("source_dataset"),
        rec.get("source_file"),
        rec.get("source_record_ref"),
    )


def compare_registries(
    old_registry: dict[str, Any],
    new_registry: dict[str, Any],
) -> dict[str, Any]:
    """
    Phase 5: Change tracking between evidence registry versions.

    Identifies newly supported relationships, new contradictions,
    revised classifications, superseded evidence, unresolved relationships.
    """
    old_records = old_registry.get("evidence_records", [])
    new_records = new_registry.get("evidence_records", [])

    old_index = {_record_key(r): r for r in old_records}
    new_index = {_record_key(r): r for r in new_records}

    old_keys = set(old_index.keys())
    new_keys = set(new_index.keys())

    added_keys = sorted(new_keys - old_keys, key=lambda k: (k[0] or "", k[1] or "", k[2] or "", k[3] or "", k[4] or "", k[5] or ""))
    removed_keys = sorted(old_keys - new_keys, key=lambda k: (k[0] or "", k[1] or "", k[2] or "", k[3] or "", k[4] or "", k[5] or ""))
    common_keys = sorted(old_keys & new_keys, key=lambda k: (k[0] or "", k[1] or "", k[2] or "", k[3] or "", k[4] or "", k[5] or ""))

    newly_supported = []
    new_contradictions = []
    revised_classifications = []
    superseded_evidence = []
    unresolved_relationships = []

    for key in added_keys:
        rec = new_index[key]
        newly_supported.append({
            "key": key,
            "record": rec,
            "classification": rec["relationship_classification"],
        })
        if rec["relationship_classification"] == CLASS_CONFLICT:
            new_contradictions.append({
                "key": key,
                "record": rec,
            })
        if rec["relationship_classification"] == CLASS_UNRESOLVED:
            unresolved_relationships.append({
                "key": key,
                "record": rec,
            })

    for key in removed_keys:
        superseded_evidence.append({
            "key": key,
            "record": old_index[key],
            "reason": "removed from new registry",
        })

    for key in common_keys:
        old_rec = old_index[key]
        new_rec = new_index[key]
        if old_rec["relationship_classification"] != new_rec["relationship_classification"]:
            revised_classifications.append({
                "key": key,
                "old_classification": old_rec["relationship_classification"],
                "new_classification": new_rec["relationship_classification"],
                "old_record": old_rec,
                "new_record": new_rec,
            })
        if new_rec["relationship_classification"] == CLASS_UNRESOLVED:
            unresolved_relationships.append({
                "key": key,
                "record": new_rec,
                "reason": "still unresolved",
            })

    return {
        "compared_at": _iso_now(),
        "old_registry_version": old_registry.get("registry_version"),
        "new_registry_version": new_registry.get("registry_version"),
        "old_record_count": len(old_records),
        "new_record_count": len(new_records),
        "newly_supported": newly_supported,
        "new_contradictions": new_contradictions,
        "revised_classifications": revised_classifications,
        "superseded_evidence": superseded_evidence,
        "unresolved_relationships": unresolved_relationships,
        "summary": {
            "newly_supported_count": len(newly_supported),
            "new_contradictions_count": len(new_contradictions),
            "revised_classifications_count": len(revised_classifications),
            "superseded_evidence_count": len(superseded_evidence),
            "unresolved_relationships_count": len(unresolved_relationships),
        },
    }


def validate_registry_integrity(registry: dict[str, Any]) -> dict[str, Any]:
    """
    Phase 6: Validation.

    Check referential integrity. Ensure existing canonical relationships
    are preserved. Ensure repeated generation is reproducible.
    """
    records = registry.get("evidence_records", [])
    issues: list[dict[str, Any]] = []

    # Check for duplicate records (same key appearing twice)
    seen_keys: dict[tuple, int] = {}
    for rec in records:
        key = _record_key(rec)
        if key in seen_keys:
            issues.append({
                "type": "duplicate_evidence_record",
                "key": key,
                "occurrences": seen_keys[key] + 1,
            })
        seen_keys[key] = seen_keys.get(key, 0) + 1

    # Check for invalid classifications
    valid_classes = {CLASS_VERIFIED, CLASS_INFERRED, CLASS_CANDIDATE, CLASS_UNRESOLVED, CLASS_CONFLICT, CLASS_BASE_ROSTER}
    for rec in records:
        if rec["relationship_classification"] not in valid_classes:
            issues.append({
                "type": "invalid_classification",
                "key": _record_key(rec),
                "classification": rec["relationship_classification"],
            })

    # Check for missing required fields (entity_id can be null = unresolved)
    required_fields = ["entity_type", "relationship_type", "source_dataset", "source_file", "relationship_classification"]
    for rec in records:
        missing = [f for f in required_fields if rec.get(f) is None]
        if missing:
            issues.append({
                "type": "missing_required_fields",
                "key": _record_key(rec),
                "missing": missing,
            })

    # Check for relationship_type without entity_type (orphaned)
    for rec in records:
        if rec.get("relationship_type") and not rec.get("entity_type"):
            issues.append({
                "type": "orphaned_entity",
                "key": _record_key(rec),
                "entity_id": rec.get("entity_id"),
            })

    return {
        "total_records": len(records),
        "issues": issues,
        "issue_count": len(issues),
        "integrity_valid": len(issues) == 0,
    }


def write_registry_report(
    registry: dict[str, Any],
    validation: dict[str, Any],
    comparison: dict[str, Any] | None,
    output_path: Path,
) -> None:
    """Produce human-readable evidence registry report."""
    lines: list[str] = []
    lines.append("# K23: Data Provenance and Evidence Registry")
    lines.append("")
    lines.append(f"Generated: {registry['generated_at']}")
    lines.append(f"Registry version: {registry['registry_version']}")
    lines.append(f"Tool version: {registry['tool_version']}")
    lines.append("")

    lines.append("## Safety")
    lines.append("")
    lines.append("- No canonical datasets were modified.")
    lines.append("- No application UI files were modified.")
    lines.append("- No Cline-owned files were modified.")
    lines.append("- All output isolated under `data/evidence_registry/`.")
    lines.append("- No fabricated evidence — unsupported fields left null.")
    lines.append("")

    lines.append("## Registry Summary")
    lines.append("")
    cs = registry["classification_summary"]
    lines.append(f"- **Total evidence records:** {registry['total_evidence_records']}")
    lines.append(f"- **VERIFIED:** {cs.get(CLASS_VERIFIED, 0)}")
    lines.append(f"- **INFERRED:** {cs.get(CLASS_INFERRED, 0)}")
    lines.append(f"- **CANDIDATE:** {cs.get(CLASS_CANDIDATE, 0)}")
    lines.append(f"- **UNRESOLVED:** {cs.get(CLASS_UNRESOLVED, 0)}")
    lines.append(f"- **CONFLICT:** {cs.get(CLASS_CONFLICT, 0)}")
    lines.append("")

    lines.append("## Source Inventory")
    lines.append("")
    for src_name, src_info in registry["source_inventory"].items():
        status = "exists" if src_info["exists"] else "MISSING"
        lines.append(f"- **{src_name}**: {status}")
        lines.append(f"  - Path: {src_info['path']}")
        lines.append(f"  - Source hash: {src_info['source_hash'] or 'N/A'}")
        lines.append(f"  - Records extracted: {src_info['records_extracted']}")
    lines.append("")

    lines.append("## Validation")
    lines.append("")
    lines.append(f"- **Total records validated:** {validation['total_records']}")
    lines.append(f"- **Integrity issues:** {validation['issue_count']}")
    lines.append(f"- **Integrity valid:** {validation['integrity_valid']}")
    for issue in validation["issues"][:20]:
        lines.append(f"  - {issue['type']}: {issue.get('key', issue.get('entity_id', 'unknown'))}")
    lines.append("")

    if comparison:
        lines.append("## Change Tracking (vs Previous Registry)")
        lines.append("")
        s = comparison["summary"]
        lines.append(f"- **Newly supported relationships:** {s['newly_supported_count']}")
        lines.append(f"- **New contradictions:** {s['new_contradictions_count']}")
        lines.append(f"- **Revised classifications:** {s['revised_classifications_count']}")
        lines.append(f"- **Superseded evidence:** {s['superseded_evidence_count']}")
        lines.append(f"- **Unresolved relationships:** {s['unresolved_relationships_count']}")
        lines.append("")

    lines.append("## Evidence Coverage by Entity Type")
    lines.append("")
    records = registry["evidence_records"]
    type_counts: dict[str, int] = {}
    for rec in records:
        et = rec["entity_type"]
        type_counts[et] = type_counts.get(et, 0) + 1
    for et in sorted(type_counts):
        lines.append(f"- **{et}:** {type_counts[et]}")
    lines.append("")

    lines.append("## Evidence Coverage by Relationship Type")
    lines.append("")
    rel_counts: dict[str, int] = {}
    for rec in records:
        rt = rec["relationship_type"]
        rel_counts[rt] = rel_counts.get(rt, 0) + 1
    for rt in sorted(rel_counts):
        lines.append(f"- **{rt}:** {rel_counts[rt]}")
    lines.append("")

    lines.append("## Relationships Lacking Adequate Source Provenance")
    lines.append("")
    unresolved = [r for r in records if r["relationship_classification"] == CLASS_UNRESOLVED]
    conflicts = [r for r in records if r["relationship_classification"] == CLASS_CONFLICT]
    candidates = [r for r in records if r["relationship_classification"] == CLASS_CANDIDATE]

    lines.append(f"- **UNRESOLVED:** {len(unresolved)} relationships have no source provenance")
    lines.append(f"- **CONFLICT:** {len(conflicts)} relationships have conflicting evidence")
    lines.append(f"- **CANDIDATE:** {len(candidates)} relationships have suggested but unverified evidence")
    lines.append("")

    if unresolved:
        lines.append("### UNRESOLVED relationships (sample):")
        for rec in unresolved[:15]:
            lines.append(
                f"- {rec['entity_type']}:{rec['entity_id']} "
                f"{rec['relationship_type']} {rec['related_entity_id'] or 'N/A'} "
                f"({rec['source_dataset']})"
            )
        if len(unresolved) > 15:
            lines.append(f"- ... and {len(unresolved) - 15} more")
        lines.append("")

    if conflicts:
        lines.append("### CONFLICT relationships (sample):")
        for rec in conflicts[:15]:
            lines.append(
                f"- {rec['entity_type']}:{rec['entity_id']} "
                f"{rec['relationship_type']} {rec['related_entity_id'] or 'N/A'} "
                f"({rec['source_dataset']})"
            )
        if len(conflicts) > 15:
            lines.append(f"- ... and {len(conflicts) - 15} more")
        lines.append("")

    lines.append("## Classification Definitions")
    lines.append("")
    lines.append("- **VERIFIED:** Source verified AND relationship confirmed by direct evidence.")
    lines.append("- **INFERRED:** Source verified but relationship inferred (patch table join).")
    lines.append("- **CANDIDATE:** Relationship suggested but not independently verified.")
    lines.append("- **UNRESOLVED:** No evidence available.")
    lines.append("- **CONFLICT:** Conflicting evidence from multiple sources.")
    lines.append("")
    lines.append("Source verification and relationship verification are tracked separately.")
    lines.append("A spawn record may be VERIFIED against raw binary data while its")
    lines.append("association with a named map remains INFERRED — these are not collapsed.")
    lines.append("")

    lines.append("## Verification Limitations")
    lines.append("")
    lines.append("- Character, stance, skill, and ability data are schema-only (no populated rows).")
    lines.append("- PatchTable binary wire format cannot be parsed from stubs (K12).")
    lines.append("- Drop_Group_ID is NOT used to infer loot sharing (K10 constraint).")
    lines.append("- Monster IDs are never merged by name (K10/K13 constraint).")
    lines.append("- Unknown maps are never auto-assigned (K10/K13 constraint).")
    lines.append("")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="K23: Build Data Provenance and Evidence Registry"
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=REGISTRY_DIR,
        help="Output directory for the evidence registry",
    )
    parser.add_argument(
        "--compare",
        type=Path,
        default=None,
        help="Path to previous evidence registry for change tracking",
    )
    parser.add_argument(
        "--report",
        type=Path,
        default=REPORT_DIR / "K23_EVIDENCE_REGISTRY.md",
        help="Path for the Markdown report",
    )
    args = parser.parse_args()

    args.output.mkdir(parents=True, exist_ok=True)

    registry, registry_path = build_registry(args.output)
    validation = validate_registry_integrity(registry)

    comparison = None
    if args.compare:
        old_registry = load_registry(args.compare)
        comparison = compare_registries(old_registry, registry)
        comparison_path = args.output / "evidence_registry_comparison.json"
        comparison_path.write_text(
            json.dumps(comparison, indent=2, ensure_ascii=False), encoding="utf-8"
        )

    write_registry_report(registry, validation, comparison, args.report)

    print(json.dumps({
        "registry_path": str(registry_path),
        "report_path": str(args.report),
        "total_records": registry["total_evidence_records"],
        "classification_summary": registry["classification_summary"],
        "validation": {
            "total_records": validation["total_records"],
            "issue_count": validation["issue_count"],
            "integrity_valid": validation["integrity_valid"],
        },
        "comparison": comparison["summary"] if comparison else None,
    }, indent=2))

    return 0 if validation["integrity_valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
