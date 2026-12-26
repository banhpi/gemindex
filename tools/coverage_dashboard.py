#!/usr/bin/env python3
r"""
tools/coverage_dashboard.py

K33: Data Coverage and Quality Dashboard

Builds a developer-only coverage report showing:
  - Monster locations (verified / inferred / unresolved)
  - Loot coverage (items with drops, monsters with drops)
  - Map completeness (maps with monsters, verified vs inferred)
  - Character data availability
  - Evidence confidence (VERIFIED / INFERRED / CANDIDATE / UNRESOLVED / CONFLICT)

Populations and counting methods are clearly distinguished throughout.

Read-only: never modifies canonical data. Outputs are written to caller-specified
directories only.

Usage:
    python tools/coverage_dashboard.py --output data/reports/K33_COVERAGE_DASHBOARD.json
    python tools/coverage_dashboard.py --output data/reports/K33_COVERAGE_DASHBOARD.json --html data/reports/K33_COVERAGE_DASHBOARD.html
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"

LOOT_FINDER = DATA_DIR / "gem_loot_finder.json"
ENTITIES = ROOT / "gem_entities.json"
MONSTER_MAP_COMPLETE = DATA_DIR / "monster_map_complete.json"
EVIDENCE_REGISTRY = DATA_DIR / "evidence_registry" / "evidence_registry.json"


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _load_json(path: Path) -> Any:
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return None


def _count_with_locations(monsters: list[dict]) -> dict[str, int]:
    """Count monsters by location evidence status."""
    verified = 0
    inferred = 0
    unresolved = 0
    both = 0
    for m in monsters:
        has_verified = len(m.get("verified_map_locations") or []) > 0
        has_inferred = len(m.get("inferred_map_locations") or []) > 0
        if has_verified and has_inferred:
            both += 1
        elif has_verified:
            verified += 1
        elif has_inferred:
            inferred += 1
        else:
            unresolved += 1
    return {
        "verified_only": verified,
        "inferred_only": inferred,
        "both_verified_and_inferred": both,
        "unresolved_no_locations": unresolved,
    }


def _count_items_with_drops(items: list[dict]) -> dict[str, int]:
    """Count items by drop source availability."""
    with_drops = 0
    without_drops = 0
    codex_pieces = 0
    for it in items:
        if it.get("is_codex_piece") or it.get("category") == "Monster Piece":
            codex_pieces += 1
        elif len(it.get("drops_from") or []) > 0:
            with_drops += 1
        else:
            without_drops += 1
    return {
        "with_drop_sources": with_drops,
        "without_drop_sources": without_drops,
        "codex_or_monster_pieces": codex_pieces,
    }


def _count_monsters_with_drops(monsters: list[dict]) -> dict[str, int]:
    """Count monsters by drop availability."""
    with_drops = 0
    without_drops = 0
    zero_loot = 0
    for m in monsters:
        if m.get("zero_loot") is True:
            zero_loot += 1
        elif len(m.get("drops") or []) > 0:
            with_drops += 1
        else:
            without_drops += 1
    return {
        "with_drops": with_drops,
        "without_drops": without_drops,
        "confirmed_empty_zero_loot": zero_loot,
    }


def _count_map_completeness(maps: dict) -> dict[str, int]:
    """Count maps by monster coverage."""
    total = 0
    with_monsters = 0
    without_monsters = 0
    verified_only = 0
    inferred_only = 0
    hidden_test = 0
    for wk, mp in maps.items():
        total += 1
        if mp.get("hidden_test"):
            hidden_test += 1
            continue
        monster_ids = mp.get("monster_ids") or []
        if len(monster_ids) > 0:
            with_monsters += 1
        else:
            without_monsters += 1
        # Classification from map metadata
        classification = (mp.get("classification") or "").lower()
        if "verified" in classification:
            verified_only += 1
        elif "inferred" in classification or "patch" in classification:
            inferred_only += 1
    return {
        "total_maps": total,
        "hidden_test_maps": hidden_test,
        "maps_with_monsters": with_monsters,
        "maps_without_monsters": without_monsters,
        "verified_classification": verified_only,
        "inferred_classification": inferred_only,
    }


def _count_character_availability(characters: list[dict]) -> dict[str, int]:
    """Count characters by data completeness."""
    total = 0
    with_icon = 0
    with_code = 0
    with_asset_key = 0
    with_all = 0
    variants = 0
    for c in characters:
        total += 1
        if c.get("icon"):
            with_icon += 1
        if c.get("code"):
            with_code += 1
        if c.get("asset_key"):
            with_asset_key += 1
        if c.get("icon") and c.get("code") and c.get("asset_key"):
            with_all += 1
    # Count variant-suffixed names (e.g. "Adelina 2")
    import re
    for c in characters:
        name = c.get("name") or ""
        if re.search(r"\s+\d+$", name):
            variants += 1
    return {
        "total_characters": total,
        "with_icon": with_icon,
        "with_code": with_code,
        "with_asset_key": with_asset_key,
        "with_all_fields": with_all,
        "variant_suffixed_names": variants,
    }


def _monster_map_coverage(monsters: list[dict], maps: dict) -> dict[str, Any]:
    """Cross-reference monsters and maps for location coverage."""
    map_monster_ids = set()
    for mp in maps.values():
        for mid in mp.get("monster_ids") or []:
            map_monster_ids.add(mid)

    monster_ids_in_maps = set()
    for m in monsters:
        mid = m.get("id")
        if mid is not None:
            monster_ids_in_maps.add(mid)

    monsters_not_on_any_map = monster_ids_in_maps - map_monster_ids
    maps_with_no_canonical_monsters = [
        wk for wk, mp in maps.items()
        if not mp.get("hidden_test") and len(mp.get("monster_ids") or []) == 0
    ]

    return {
        "unique_monster_ids": len(monster_ids_in_maps),
        "monster_ids_referenced_by_maps": len(map_monster_ids),
        "monster_ids_not_on_any_map": len(monsters_not_on_any_map),
        "monsters_not_on_any_map_ids": sorted(monsters_not_on_any_map)[:50],
        "maps_with_no_canonical_monsters": len(maps_with_no_canonical_monsters),
        "maps_with_no_canonical_monsters_ids": maps_with_no_canonical_monsters[:50],
    }


def generate_dashboard() -> dict[str, Any]:
    """Generate the complete coverage dashboard report."""
    loot_data = _load_json(LOOT_FINDER) or {}
    entities = _load_json(ENTITIES) or {}
    mm_data = _load_json(MONSTER_MAP_COMPLETE) or {}
    evidence = _load_json(EVIDENCE_REGISTRY) or {}

    items = loot_data.get("items") or []
    monsters = loot_data.get("monsters") or []
    maps = loot_data.get("maps") or []
    monster_codex = loot_data.get("monster_codex") or []

    # Monster map complete data (flat sections)
    mm_monsters = mm_data.get("monsters") or {}
    mm_maps = mm_data.get("maps") or {}

    # Entity data
    entity_items = entities.get("items") or [] if isinstance(entities, dict) else []
    entity_monsters = entities.get("monsters") or [] if isinstance(entities, dict) else []
    entity_maps = entities.get("maps") or [] if isinstance(entities, dict) else []

    # Evidence registry summary
    evidence_summary = evidence.get("classification_summary") or {}
    evidence_total = evidence.get("total_evidence_records") or 0

    report: dict[str, Any] = {
        "generated_at": _utc_now(),
        "schema_version": 1,
        "data_sources": {
            "gem_loot_finder.json": str(LOOT_FINDER),
            "gem_entities.json": str(ENTITIES),
            "monster_map_complete.json": str(MONSTER_MAP_COMPLETE),
            "evidence_registry.json": str(EVIDENCE_REGISTRY),
        },
    }

    # --- Populations (raw counts) ---
    report["populations"] = {
        "items": len(items),
        "monsters": len(monsters),
        "maps": len(maps),
        "monster_codex_entries": len(monster_codex),
        "entity_items": len(entity_items),
        "entity_monsters": len(entity_monsters),
        "entity_maps": len(entity_maps),
        "evidence_records_total": evidence_total,
    }

    # --- Monster locations (counting method: verified vs inferred vs unresolved) ---
    report["monster_locations"] = {
        "counting_method": "Each monster counted once by its highest-confidence location evidence: verified > inferred > unresolved. Monsters with both verified and inferred are counted in 'both'.",
        **_count_with_locations(monsters),
    }

    # --- Loot coverage ---
    report["loot_coverage"] = {
        "counting_method": "Items with at least one entry in drops_from have drop sources. Codex pieces and Monster Pieces are excluded from drop-source counting. Monsters with zero_loot=true are counted as confirmed empty (not missing data).",
        "items": _count_items_with_drops(items),
        "monsters": _count_monsters_with_drops(monsters),
    }

    # --- Map completeness ---
    report["map_completeness"] = {
        "counting_method": "Maps are counted by whether they reference any canonical monster IDs. Hidden test maps are excluded from with/without counts but tracked separately. Classification (verified/inferred) comes from map metadata class field.",
        **_count_map_completeness(mm_maps),
    }

    # --- Character data availability ---
    report["character_availability"] = {
        "counting_method": "Characters from gem_entities.json. A character is 'complete' only when it has icon, code, and asset_key. Variant-suffixed names (e.g. 'Adelina 2') are counted separately.",
        **_count_character_availability(entity_items + entity_monsters + entity_maps),
    }

    # --- Monster-map cross-reference ---
    report["monster_map_cross_reference"] = {
        "counting_method": "Monster IDs referenced by maps are collected from map.monster_ids. Monster IDs not on any map are canonical monster IDs that appear in gem_loot_finder.json but are not referenced by any map entry.",
        **_monster_map_coverage(monsters, mm_maps),
    }

    # --- Evidence confidence ---
    report["evidence_confidence"] = {
        "counting_method": "From evidence_registry.json classification_summary. VERIFIED = confirmed by screenshot or canonical source. INFERRED = patch table join (medium/low confidence). CANDIDATE = needs review. UNRESOLVED = no evidence. CONFLICT = duplicate identifiers.",
        "total": evidence_total,
        "breakdown": evidence_summary,
        "verified_pct": round(evidence_summary.get("VERIFIED", 0) / max(evidence_total, 1) * 100, 2) if evidence_total else 0,
        "inferred_pct": round(evidence_summary.get("INFERRED", 0) / max(evidence_total, 1) * 100, 2) if evidence_total else 0,
        "candidate_pct": round(evidence_summary.get("CANDIDATE", 0) / max(evidence_total, 1) * 100, 2) if evidence_total else 0,
        "unresolved_pct": round(evidence_summary.get("UNRESOLVED", 0) / max(evidence_total, 1) * 100, 2) if evidence_total else 0,
        "conflict_pct": round(evidence_summary.get("CONFLICT", 0) / max(evidence_total, 1) * 100, 2) if evidence_total else 0,
    }

    # --- Overall data quality score ---
    total_evidence = evidence_total
    verified = evidence_summary.get("VERIFIED", 0)
    report["data_quality_score"] = {
        "score_0_to_100": round(verified / max(total_evidence, 1) * 100, 2) if total_evidence else 0,
        "basis": "Percentage of evidence records classified VERIFIED.",
    }

    return report


def _html_escape(s: str) -> str:
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def generate_html(report: dict[str, Any]) -> str:
    """Generate an HTML version of the dashboard."""
    pop = report["populations"]
    ml = report["monster_locations"]
    lc = report["loot_coverage"]
    mc = report["map_completeness"]
    ca = report["character_availability"]
    mm = report["monster_map_cross_reference"]
    ev = report["evidence_confidence"]
    dq = report["data_quality_score"]

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>K33 Data Coverage and Quality Dashboard</title>
<style>
  body {{ font-family: system-ui, -apple-system, sans-serif; margin: 24px; background: #f5f5f5; }}
  h1 {{ font-size: 24px; margin-bottom: 8px; color: #1a1a1a; }}
  h2 {{ font-size: 18px; margin-top: 28px; margin-bottom: 12px; color: #2a2a2a; border-bottom: 1px solid #ccc; padding-bottom: 4px; }}
  .subtitle {{ color: #666; font-size: 14px; margin-bottom: 16px; }}
  table {{ border-collapse: collapse; width: 100%; margin-bottom: 20px; }}
  th, td {{ border: 1px solid #ddd; padding: 8px 10px; text-align: left; font-size: 14px; }}
  th {{ background: #f0f0f0; font-weight: 600; }}
  td.num {{ text-align: right; font-family: ui-monospace, SFMono-Regular, monospace; }}
  td.method {{ font-size: 12px; color: #666; font-style: italic; }}
  .badge {{ display: inline-block; padding: 2px 8px; border-radius: 10px; font-size: 12px; font-weight: 600; }}
  .v {{ background: #d4edda; color: #155724; }}
  .i {{ background: #fff3cd; color: #856404; }}
  .c {{ background: #f8d7da; color: #721c24; }}
  .u {{ background: #e2e3e5; color: #383d41; }}
  .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 16px; margin-bottom: 24px; }}
  .card {{ background: white; border: 1px solid #ddd; border-radius: 6px; padding: 16px; }}
  .card h3 {{ margin: 0 0 10px 0; font-size: 16px; color: #1a1a1a; }}
  .card .big {{ font-size: 32px; font-weight: 700; color: #2a2a2a; }}
  .card .label {{ font-size: 13px; color: #666; }}
  .footer {{ margin-top: 32px; padding-top: 16px; border-top: 1px solid #ccc; font-size: 12px; color: #888; }}
</style>
</head>
<body>
<h1>K33 Data Coverage and Quality Dashboard</h1>
<p class="subtitle">Developer-only coverage report &mdash; populations and counting methods clearly distinguished. Generated {_html_escape(report['generated_at'])}.</p>

<div class="grid">
  <div class="card">
    <h3>Total Evidence Records</h3>
    <div class="big">{pop['evidence_records_total']:,}</div>
    <div class="label">From evidence_registry.json</div>
  </div>
  <div class="card">
    <h3>Data Quality Score</h3>
    <div class="big">{dq['score_0_to_100']}%</div>
    <div class="label">VERIFIED evidence percentage</div>
  </div>
  <div class="card">
    <h3>Items</h3>
    <div class="big">{pop['items']:,}</div>
    <div class="label">From gem_loot_finder.json</div>
  </div>
  <div class="card">
    <h3>Monsters</h3>
    <div class="big">{pop['monsters']:,}</div>
    <div class="label">From gem_loot_finder.json</div>
  </div>
  <div class="card">
    <h3>Maps</h3>
    <div class="big">{pop['maps']:,}</div>
    <div class="label">From gem_loot_finder.json</div>
  </div>
  <div class="card">
    <h3>Characters</h3>
    <div class="big">{ca['total_characters']:,}</div>
    <div class="label">From gem_entities.json</div>
  </div>
</div>

<h2>1. Monster Locations</h2>
<p class="td method">{ml['counting_method']}</p>
<table>
  <tr><th>Category</th><th class="num">Count</th></tr>
  <tr><td>Verified only</td><td class="num">{ml['verified_only']:,}</td></tr>
  <tr><td>Inferred only</td><td class="num">{ml['inferred_only']:,}</td></tr>
  <tr><td>Both verified and inferred</td><td class="num">{ml['both_verified_and_inferred']:,}</td></tr>
  <tr><td>Unresolved (no locations)</td><td class="num">{ml['unresolved_no_locations']:,}</td></tr>
</table>

<h2>2. Loot Coverage</h2>
<p class="td method">{lc['counting_method']}</p>
<h3>Items</h3>
<table>
  <tr><th>Category</th><th class="num">Count</th></tr>
  <tr><td>With drop sources</td><td class="num">{lc['items']['with_drop_sources']:,}</td></tr>
  <tr><td>Without drop sources</td><td class="num">{lc['items']['without_drop_sources']:,}</td></tr>
  <tr><td>Codex or Monster Pieces</td><td class="num">{lc['items']['codex_or_monster_pieces']:,}</td></tr>
</table>
<h3>Monsters</h3>
<table>
  <tr><th>Category</th><th class="num">Count</th></tr>
  <tr><td>With drops</td><td class="num">{lc['monsters']['with_drops']:,}</td></tr>
  <tr><td>Without drops</td><td class="num">{lc['monsters']['without_drops']:,}</td></tr>
  <tr><td>Confirmed empty (zero_loot)</td><td class="num">{lc['monsters']['confirmed_empty_zero_loot']:,}</td></tr>
</table>

<h2>3. Map Completeness</h2>
<p class="td method">{mc['counting_method']}</p>
<table>
  <tr><th>Category</th><th class="num">Count</th></tr>
  <tr><td>Total maps</td><td class="num">{mc['total_maps']:,}</td></tr>
  <tr><td>Hidden test maps</td><td class="num">{mc['hidden_test_maps']:,}</td></tr>
  <tr><td>Maps with monsters</td><td class="num">{mc['maps_with_monsters']:,}</td></tr>
  <tr><td>Maps without monsters</td><td class="num">{mc['maps_without_monsters']:,}</td></tr>
  <tr><td>Verified classification</td><td class="num">{mc['verified_classification']:,}</td></tr>
  <tr><td>Inferred classification</td><td class="num">{mc['inferred_classification']:,}</td></tr>
</table>

<h2>4. Character Data Availability</h2>
<p class="td method">{ca['counting_method']}</p>
<table>
  <tr><th>Category</th><th class="num">Count</th></tr>
  <tr><td>Total characters</td><td class="num">{ca['total_characters']:,}</td></tr>
  <tr><td>With icon</td><td class="num">{ca['with_icon']:,}</td></tr>
  <tr><td>With code</td><td class="num">{ca['with_code']:,}</td></tr>
  <tr><td>With asset_key</td><td class="num">{ca['with_asset_key']:,}</td></tr>
  <tr><td>With all fields</td><td class="num">{ca['with_all_fields']:,}</td></tr>
  <tr><td>Variant-suffixed names</td><td class="num">{ca['variant_suffixed_names']:,}</td></tr>
</table>

<h2>5. Monster-Map Cross-Reference</h2>
<p class="td method">{mm['counting_method']}</p>
<table>
  <tr><th>Category</th><th class="num">Count</th></tr>
  <tr><td>Unique monster IDs</td><td class="num">{mm['unique_monster_ids']:,}</td></tr>
  <tr><td>Monster IDs referenced by maps</td><td class="num">{mm['monster_ids_referenced_by_maps']:,}</td></tr>
  <tr><td>Monster IDs not on any map</td><td class="num">{mm['monster_ids_not_on_any_map']:,}</td></tr>
  <tr><td>Maps with no canonical monsters</td><td class="num">{mm['maps_with_no_canonical_monsters']:,}</td></tr>
</table>

<h2>6. Evidence Confidence</h2>
<p class="td method">{ev['counting_method']}</p>
<table>
  <tr><th>Classification</th><th class="num">Count</th><th class="num">Percentage</th></tr>
  <tr><td><span class="badge v">VERIFIED</span></td><td class="num">{ev['breakdown'].get('VERIFIED', 0):,}</td><td class="num">{ev['verified_pct']}%</td></tr>
  <tr><td><span class="badge i">INFERRED</span></td><td class="num">{ev['breakdown'].get('INFERRED', 0):,}</td><td class="num">{ev['inferred_pct']}%</td></tr>
  <tr><td><span class="badge c">CANDIDATE</span></td><td class="num">{ev['breakdown'].get('CANDIDATE', 0):,}</td><td class="num">{ev['candidate_pct']}%</td></tr>
  <tr><td><span class="badge u">UNRESOLVED</span></td><td class="num">{ev['breakdown'].get('UNRESOLVED', 0):,}</td><td class="num">{ev['unresolved_pct']}%</td></tr>
  <tr><td><span class="badge c">CONFLICT</span></td><td class="num">{ev['breakdown'].get('CONFLICT', 0):,}</td><td class="num">{ev['conflict_pct']}%</td></tr>
</table>

<div class="footer">
  <p>K33 Data Coverage and Quality Dashboard &mdash; read-only report, no canonical data modified.</p>
  <p>Populations (raw counts) are in section "Populations". Counting methods are documented inline for each section.</p>
</div>
</body>
</html>"""
    return html


def main() -> int:
    parser = argparse.ArgumentParser(
        description="K33 Data Coverage and Quality Dashboard (developer-only, read-only)."
    )
    parser.add_argument("--output", required=True, help="Output JSON file path.")
    parser.add_argument("--html", default=None, help="Optional HTML output file path.")
    args = parser.parse_args()

    report = generate_dashboard()

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    if args.html:
        html_path = Path(args.html)
        html_path.parent.mkdir(parents=True, exist_ok=True)
        html_path.write_text(generate_html(report), encoding="utf-8")

    print(json.dumps({
        "json_output": str(out_path),
        "html_output": str(html_path) if args.html else None,
        "data_quality_score": report["data_quality_score"]["score_0_to_100"],
        "evidence_records": report["populations"]["evidence_records_total"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
