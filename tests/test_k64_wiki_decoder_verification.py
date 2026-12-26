"""K64: wiki decoder exact drop-relationship verification regressions."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "data" / "kilo_wiki_decoder_verification"


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def test_decoder_structure_counts():
    d = load_json(ROOT / "data/research/wiki_decoder.json")
    s = d["summary"]
    assert s["wiki_maps_fetched"] == 43
    assert s["wiki_maps_with_data"] == 43
    assert len(d["internal_name_to_candidate_ids"]) == 228
    assert len(d["unresolved_internal_names"]) == 5
    assert d["unresolved_internal_names"] == [
        "MONSTER_NAME_243",
        "MONSTER_NAME_836",
        "MONSTER_NAME_837",
        "MONSTER_NAME_838",
        "MONSTER_NAME_839",
    ]
    assert s["slug_to_world_key_mappings"] == 43
    assert s["world_keys_with_level_band"] == 39
    assert s["world_keys_with_zone_spawns"] == 39
    assert s["item_id_to_zones_mappings"] == 379
    # mc.mons defect: all 272 entries have image-path names (defect documented)
    assert len(d.get("internal_name_to_candidate_ids", {})) == 228


def test_pair_comparison_exact_counts():
    pc = load_json(OUT_DIR / "exact_drop_pair_comparison.json")
    assert pc["canonical_data_modified"] is False
    sm = pc["summary"]
    assert sm["csv_unique_pairs"] == 9878
    assert sm["wiki_unambiguous_pairs"] == 1349
    assert sm["wiki_ambiguous_expanded_pairs"] == 15042
    assert sm["wiki_all_expanded_pairs"] == 16391
    assert sm["exact_unambiguous_pairs"] == 400
    assert sm["exact_including_ambiguity_pairs"] == 1978
    assert sm["csv_only_unambiguous"] == 9478
    assert sm["wiki_only_unambiguous"] == 949
    assert sm["csv_only_including_ambiguity"] == 7900
    assert sm["wiki_only_including_ambiguity"] == 14413
    assert sm["csv_pairs_monster_not_in_gem_entities"] == 1331
    assert sm["csv_pairs_monster_ambiguous_string_key"] == 5898
    assert sm["wiki_unambiguous_pairs_item_not_in_glf"] == 86
    assert sm["csv_items_all_in_glf"] is True
    assert sm["csv_rows"] == 9953
    assert sm["csv_monster_ids"] == 410
    assert sm["csv_item_ids"] == 1105
    assert sm["csv_duplicate_pairs"] == 69
    assert sm["csv_duplicate_pair_occurrences"] == 75

    rid = pc["reconciliation_identities"]
    assert rid["csv_only_unambiguous_plus_exact_unambiguous"] == 9878
    assert rid["wiki_only_unambiguous_plus_exact_unambiguous"] == 1349
    assert rid["csv_only_including_plus_exact_including"] == 9878
    assert rid["wiki_only_including_plus_exact_including"] == 16391


def test_pair_comparison_sets_consistent():
    pc = load_json(OUT_DIR / "exact_drop_pair_comparison.json")
    sets = pc["sets"]
    # exact unambiguous is disjoint from csv-only unambiguous and wiki-only unambiguous
    eu = {tuple(p) for p in sets["exact_unambiguous_pairs"]}
    assert eu.isdisjoint({tuple(p) for p in sets["csv_only_unambiguous"]})
    assert eu.isdisjoint({tuple(p) for p in sets["wiki_only_unambiguous"]})
    assert len(eu) == 400
    assert len({tuple(p) for p in sets["exact_including_ambiguity_pairs"]}) == 1978
    assert len({tuple(p) for p in sets["csv_only_including_ambiguity"]}) == 7900
    assert len({tuple(p) for p in sets["wiki_only_including_ambiguity"]}) == 14413
    assert len({tuple(p) for p in sets["csv_no_gem_monster_pairs"]}) == 1331
    assert len({tuple(p) for p in sets["wiki_unambiguous_pairs_item_not_in_glf"]}) == 86


def test_drop_rate_audit_charlottes_ambush():
    ra = load_json(OUT_DIR / "drop_rate_conversion_audit.json")
    assert ra["csv_rate_storage"] == "fraction (e.g. 0.00004 = 4e-05)"
    assert ra["glf_rate_storage"] == "fraction (e.g. 4e-05)"
    assert ra["wiki_rate_storage"] == "percent (e.g. 0.0004% = 4e-06)"
    assert ra["fraction_to_percent_factor"] == 100
    cc = ra["charlottes_ambush"]
    assert cc["item_id"] == 4010150004
    assert cc["item_name"] == "Charlotte's Ambush"
    csv_rates = {round(row["rate_fraction"], 10) for row in cc["csv_rows"] if row["rate_fraction"] is not None}
    glf_rates = {round(row["rate"], 10) for row in cc["glf_rows"] if row["rate"] is not None}
    assert csv_rates == {round(4e-05, 10)}
    assert glf_rates == {round(4e-05, 10)}
    assert len(cc["csv_rows"]) == 2
    assert len(cc["glf_rows"]) == 2
    assert any(
        row["monster_name"] == "Puppy Panzer" and row["monster_id"] == 10433
        for row in cc["csv_rows"]
    )
    assert any(
        row["monster_name"] == "Twins Head" and row["monster_id"] == 10483
        for row in cc["csv_rows"]
    )
    assert cc["glf_rows"][0]["source_verified"] is True
    assert cc["glf_rows"][0]["total_sources"] == 2


def test_unresolved_identity_pairs():
    ui = load_json(OUT_DIR / "unresolved_identity_pairs.json")
    assert ui["canonical_data_modified"] is False
    assert ui["counts"]["csv_pairs_monster_not_in_gem_entities"] == 1331
    assert ui["counts"]["csv_pairs_monster_ambiguous_string_key"] == 5898
    assert ui["counts"]["wiki_unambiguous_pairs_item_not_in_glf"] == 86
    assert ui["charlottes_ambush_case"]["item_id"] == 4010150004
    assert "UNRESOLVED" in ui["charlottes_ambush_case"]["note"]
    assert "NOT assumed to be regional" in ui["charlottes_ambush_case"]["note"]
    assert "No wiki->native promotion" in "\n".join(ui["notes"])


def test_provenance_audit_no_canonical_change():
    md = (OUT_DIR / "provenance_audit.md").read_text(encoding="utf-8")
    assert "Canonical data modified: **no**" in md
    assert "CSV_RECORDED" in md
    assert "NATIVE_TABLE_VERIFIED" in md
    assert "UNRESOLVED" in md


def test_validation_report_no_canonical_change():
    md = (OUT_DIR / "validation_report.md").read_text(encoding="utf-8")
    assert "Canonical data modified: **no**" in md


def test_canonical_datasets_unchanged():
    ge = load_json(ROOT / "gem_entities.json")
    monsters = ge["monsters"] if isinstance(ge, dict) else ge
    assert len(monsters) == 1202

    g = load_json(ROOT / "data/gem_loot_finder.json")
    assert len(g["monsters"]) == 1303
    assert len(g["items"]) == 1105
    assert len(g["maps"]) == 63

    d = load_json(ROOT / "data/research/wiki_decoder.json")
    assert d["summary"]["wiki_maps_with_data"] == 43
    assert len(d["internal_name_to_candidate_ids"]) == 228
    assert len(d["item_id_to_zones"]) == 379
