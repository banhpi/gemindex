#!/usr/bin/env python3
"""Build and validate the identity-aware character visual asset lookup."""
from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "data" / "character_visual_exports" / "manifest.json"
PREVIEW = ROOT / "static" / "data" / "character_assets_preview.json"
OUTPUT = ROOT / "data" / "character_visual_exports" / "asset_lookup.json"


def preview_records() -> dict[str, dict[str, Any]]:
    data = json.loads(PREVIEW.read_text(encoding="utf-8"))
    records: dict[str, dict[str, Any]] = {}
    for character in data.get("characters", []):
        for record in [character, *character.get("variants", [])]:
            if record.get("asset_key"):
                records[record["asset_key"]] = record
    return records


def suffix_for(asset_name: str, prefix: str) -> str | None:
    if not asset_name.startswith(prefix):
        return None
    return asset_name[len(prefix):]


def identity_for(entry: dict[str, Any], preview: dict[str, dict[str, Any]]) -> dict[str, Any]:
    name = entry.get("asset_name") or ""
    category = entry.get("category")
    identity: dict[str, Any] = {
        "identity_status": "UNRESOLVED",
        "identity_evidence": [],
        "character_index": None,
        "character_code": None,
        "stance_index": None,
        "stance_code": None,
        "skill_index": None,
        "skill_code": None,
        "candidate_code": None,
        "candidate_numeric_suffix": None,
    }
    if category == "characters" and name in preview:
        record = preview[name]
        identity.update({
            "identity_status": "VERIFIED",
            "character_code": record.get("code") or record.get("id"),
            "identity_evidence": ["static/data/character_assets_preview.json exact asset_key match"],
        })
        return identity
    prefixes = {
        "npc": "SPR_Icon_NPC_",
        "stances": "SPR_Icon_Stance_",
        "skills": "SPR_Icon_Skill_",
        "jobs": "SPR_Icon_Job_",
    }
    if category in prefixes:
        candidate = suffix_for(name, prefixes[category])
        identity["candidate_code"] = candidate
        identity["identity_status"] = "CANDIDATE" if candidate else "UNRESOLVED"
        identity["identity_evidence"] = ["sprite-name suffix only; no gameplay-row join verified"] if candidate else []
        if category == "stances":
            identity["stance_code"] = candidate
        elif category == "skills":
            identity["skill_code"] = candidate
        return identity
    if category in {"cards", "character_pieces"}:
        prefix = "SPR_Icon_Character_Card_" if category == "cards" else "SPR_Icon_Character_Piece_"
        suffix = suffix_for(name, prefix)
        if suffix and suffix.isdigit():
            identity["candidate_numeric_suffix"] = int(suffix)
            identity["identity_evidence"] = ["numeric sprite-name suffix only; not treated as a gameplay index"]
        return identity
    return identity


def validate(entries: list[dict[str, Any]], output_root: Path) -> dict[str, Any]:
    errors: list[dict[str, Any]] = []
    seen: Counter[str] = Counter()
    safe_names: Counter[tuple[str, str]] = Counter()
    unresolved = 0
    for entry in entries:
        asset_name = entry.get("asset_name")
        if asset_name:
            seen[asset_name] += 1
            safe_names[(entry.get("category", ""), Path(entry.get("output_path") or "").stem)] += 1
        if entry.get("identity_status") != "VERIFIED":
            unresolved += 1
        path_text = entry.get("output_path")
        if not path_text:
            errors.append({"type": "missing_output_path", "asset_name": asset_name})
            continue
        path = ROOT / path_text
        if not path.is_file():
            errors.append({"type": "missing_output_image", "path": path_text})
        else:
            try:
                with Image.open(path) as image:
                    actual_dimensions = list(image.size)
                if actual_dimensions != entry.get("extracted_dimensions"):
                    errors.append({"type": "dimension_mismatch", "asset_name": asset_name, "manifest": entry.get("extracted_dimensions"), "actual": actual_dimensions})
            except Exception as exc:
                errors.append({"type": "unreadable_output_image", "asset_name": asset_name, "error": str(exc)})
        if not entry.get("source_container") or not entry.get("source_hash"):
            errors.append({"type": "missing_provenance", "asset_name": asset_name})
        dims = entry.get("extracted_dimensions") or []
        if len(dims) != 2 or any(not isinstance(value, int) or value <= 0 for value in dims):
            errors.append({"type": "invalid_dimensions", "asset_name": asset_name, "dimensions": dims})
    duplicate_keys = sorted(key for key, count in seen.items() if count > 1)
    naming_collisions = sorted({f"{category}/{stem}" for (category, stem), count in safe_names.items() if stem and count > 1})
    return {
        "valid": not errors and not duplicate_keys and not naming_collisions,
        "errors": errors,
        "duplicate_asset_keys": duplicate_keys,
        "naming_collisions": naming_collisions,
        "unresolved_relationships": unresolved,
        "entry_count": len(entries),
    }


def build() -> dict[str, Any]:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    preview = preview_records()
    assets: list[dict[str, Any]] = []
    character_code_to_artwork: dict[str, list[str]] = defaultdict(list)
    candidate_code_to_assets: dict[str, list[str]] = defaultdict(list)
    for raw in manifest.get("entries", []):
        entry = dict(raw)
        entry.update(identity_for(entry, preview))
        assets.append(entry)
        path = entry.get("output_path")
        if entry.get("identity_status") == "VERIFIED" and entry.get("character_code") and path:
            character_code_to_artwork[entry["character_code"]].append(path)
        if entry.get("candidate_code") and path:
            candidate_code_to_assets[f"{entry['category']}:{entry['candidate_code']}"] .append(path)
    validation = validate(assets, ROOT)
    categories = Counter(asset.get("category") for asset in assets)
    statuses = Counter(asset.get("identity_status") for asset in assets)
    result = {
        "schema_version": 1,
        "identity_policy": "Only exact preview asset_key matches are verified. Numeric IDs and name suffixes are never promoted to gameplay identifiers.",
        "source_manifest": "data/character_visual_exports/manifest.json",
        "source_preview": "static/data/character_assets_preview.json",
        "character_index_to_artwork": {},
        "character_code_to_artwork": dict(character_code_to_artwork),
        "stance_index_to_icon": {},
        "skill_index_to_icon": {},
        "candidate_code_to_assets": dict(candidate_code_to_assets),
        "coverage": {"asset_counts": dict(categories), "identity_status_counts": dict(statuses), "verified_character_codes": len(character_code_to_artwork), "unresolved_numeric_or_code_assets": statuses.get("UNRESOLVED", 0) + statuses.get("CANDIDATE", 0)},
        "validation": validation,
        "assets": assets,
    }
    OUTPUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


if __name__ == "__main__":
    result = build()
    print(json.dumps(result["validation"], indent=2))
    raise SystemExit(0 if result["validation"]["valid"] else 1)
