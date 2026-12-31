"""K66: integrated wiki decoder and native identity recovery regressions."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "data" / "kilo_decoder_integration"
PRE_DECODER = ROOT / "data/research/wiki_decoder.pre_k66.json"
DECODER = ROOT / "data/research/wiki_decoder.json"


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def global_entries(d):
    out = []
    for wk, zones in d.get("world_key_to_zone_spawns", {}).items():
        for zn, entries in zones.items():
            if zn == "__global__":
                out.extend(entries)
    return out


def non_global(d):
    out = []
    for wk, zones in d.get("world_key_to_zone_spawns", {}).items():
        for zn, entries in zones.items():
            if zn != "__global__":
                out.append((wk, zn, entries))
    return out


def is_image_path(value):
    return str(value or "").lower().endswith((".webp", ".png", ".jpg"))


def test_integrated_decoder_resolves_mc_mons_names():
    pre = load_json(PRE_DECODER)
    new = load_json(DECODER)
    old_g = global_entries(pre)
    new_g = global_entries(new)
    assert len(old_g) == 272
    assert len(new_g) == 272
    assert all(is_image_path(x.get("name")) for x in old_g)
    assert sum(1 for x in new_g if x.get("name") and not is_image_path(x["name"])) == 271
    assert sum(1 for x in new_g if not x.get("name")) == 1
    assert sorted({x["internal_name"] for x in new_g if not x.get("name")}) == ["MONSTER_NAME_243"]
    # raw cache values preserved and equal to the pre-integration name
    by_internal = {x["internal_name"]: x for x in new_g}
    for x in old_g:
        nx = by_internal[x["internal_name"]]
        assert nx["raw_cache_name"] == x["name"]
        assert nx["image"] == x["name"]
    assert all(
        x.get("name_source") in ("internal_name->gem_entities", "unresolved") for x in new_g
    )


def test_integrated_decoder_zone_entries_unchanged():
    pre = load_json(PRE_DECODER)
    new = load_json(DECODER)
    assert non_global(pre) == non_global(new)
    entries = [e for _, _, es in non_global(new) for e in es]
    zone_entries = [e for e in entries if e.get("source") == "zone"]
    boss_entries = [e for e in entries if e.get("source") == "boss"]
    assert len(zone_entries) == 436
    assert len(boss_entries) == 21
    assert len(entries) == 457
    assert all(
        e.get("name")
        and not is_image_path(e.get("name"))
        and str(e.get("internal_name", "")).startswith("MONSTER_NAME_")
        for e in zone_entries
    )


def test_integrated_decoder_structures_identical():
    pre = load_json(PRE_DECODER)
    new = load_json(DECODER)
    for key in [
        "internal_name_to_candidate_ids",
        "unresolved_internal_names",
        "wiki_slug_to_world_key",
        "world_key_to_level_band",
        "item_id_to_zones",
    ]:
        assert pre.get(key) == new.get(key)
    assert new["summary"]["wiki_maps_with_data"] == 43
    assert len(new["internal_name_to_candidate_ids"]) == 228
    assert len(new["unresolved_internal_names"]) == 5
    assert new["summary"]["item_id_to_zones_mappings"] == 379


def test_regenerated_wiki_comparison_consistency():
    comp = load_json(OUT_DIR / "regenerated_wiki_comparison.json")
    assert comp["canonical_data_modified"] is False
    assert comp["pre_integration"]["mc_mons_image_path_names"] == 272
    assert comp["regenerated"]["mc_mons_resolved_display_names"] == 271
    assert comp["regenerated"]["mc_mons_names_unresolved"] == 1
    assert comp["regenerated"]["mc_mons_unresolved_internal_names"] == ["MONSTER_NAME_243"]
    assert comp["regenerated"]["raw_cache_name_preserved"] is True
    assert comp["regenerated"]["non_global_zone_groups_identical"] is True
    assert comp["regenerated"]["structural_keys_identical"] == {
        "internal_name_to_candidate_ids": True,
        "unresolved_internal_names": True,
        "wiki_slug_to_world_key": True,
        "world_key_to_level_band": True,
        "item_id_to_zones": True,
    }
    cmp = comp["comparison_to_k65_corrected_extraction"]
    assert cmp["mc_mons_total"] == 272
    assert cmp["mc_mons_resolved"] == 271
    assert cmp["mc_mons_unresolved"] == 1
    assert cmp["zone_records"] == 436
    assert cmp["name_resolution_differences"] == 0
    assert cmp["unresolved_internal_name_differences"] == 0
    assert comp["summary"]["structural_identical"] is True


def test_native_identity_recovery_counts_and_recovered_evidence():
    rec = load_json(OUT_DIR / "native_identity_recovery.json")
    assert rec["canonical_data_modified"] is False
    s = rec["summary"]
    assert s["csv_missing_ids_total"] == 101
    assert s["recovered"] == 1
    assert s["variant_mismatches"] == 3
    assert s["insufficient_evidence"] == 93
    assert s["unresolved"] == 4
    assert s["ids_with_multiple_independent_sources"] == 4

    recovered = {r["monster_id"]: r for r in rec["recovered"]}
    assert set(recovered) == {220015}
    r = recovered[220015]
    assert r["recovery_status"] == "Recovered (catalog gap)"
    assert r["source_file"] == "data/patchtable_records_full.json"
    assert r["source_record"]["offset"] == 43971242
    assert r["source_record"]["monster_index"] == 220015
    assert r["source_record"]["map_index"] == 37
    assert r["identity_fields"]["monster_id"] == 220015
    assert r["identity_fields"]["name_en"] == "Hollow Footman Captain"
    assert "No merge" in r["merge_policy"] or "no merge" in r["merge_policy"].lower()
    assert "High" in r["confidence"]

    vm = {r["monster_id"]: r for r in rec["variant_mismatches"]}
    assert set(vm) == {220016, 290012, 290013}
    assert vm[220016]["gem_entities_ids"] == [250519]
    assert vm[290012]["gem_entities_ids"] == [220019]
    assert vm[290013]["gem_entities_ids"] == [250519]
    assert all(
        ("no merge" in r["decision"].lower() or "do not merge" in r["decision"].lower())
        for r in vm.values()
    )


def test_unresolved_backlog_priority_and_labels():
    b = load_json(OUT_DIR / "unresolved_identity_backlog.json")
    assert b["canonical_data_modified"] is False
    assert b["summary"]["total_ids"] == 101
    assert b["summary"]["recovered"] == 1
    assert b["summary"]["not_recovered"] == 100
    assert b["summary"]["priority_counts"] == {"1": 1, "2": 3, "3": 0, "4": 0, "5": 97}

    backlog = b["backlog"]
    assert len(backlog) == 101
    assert backlog[0]["monster_id"] == 220015
    assert backlog[0]["priority"] == 1
    assert {r["monster_id"] for r in backlog if r["priority"] == 2} == {
        220016, 290012, 290013,
    }
    assert sum(1 for r in backlog if r["priority"] == 5) == 97
    assert all(r["priority"] in (1, 2, 3, 4, 5) for r in backlog)
    assert all(r["recovery_status"] for r in backlog)
    assert all(r.get("next_action") for r in backlog)
    # priority order is non-decreasing
    assert [r["priority"] for r in backlog] == sorted(r["priority"] for r in backlog)


def test_no_merge_no_promotion_and_canonical_integrity():
    rec = load_json(OUT_DIR / "native_identity_recovery.json")
    assert "No merge" in rec["summary"]["recovery_policy"] or "no merge" in rec["summary"]["recovery_policy"].lower()
    b = load_json(OUT_DIR / "unresolved_identity_backlog.json")
    assert any("No wiki->native verification promotions" in n for n in b["notes"])
    assert any("No automatic merges" in n for n in b["notes"])

    ge = load_json(ROOT / "gem_entities.json")
    monsters = ge["monsters"] if isinstance(ge, dict) else ge
    assert len(monsters) == 1202
    g = load_json(ROOT / "data/gem_loot_finder.json")
    assert len(g["monsters"]) == 1303
    assert len(g["items"]) == 1105
    assert len(g["maps"]) == 63
    ev = load_json(ROOT / "data/evidence_registry/evidence_registry.json")
    assert len(ev["evidence_records"]) == 19177
    d = load_json(DECODER)
    assert d["summary"]["wiki_maps_with_data"] == 43
    assert len(d["internal_name_to_candidate_ids"]) == 228
    assert len(d["item_id_to_zones"]) == 379


def test_pre_integration_backup_preserved():
    assert PRE_DECODER.exists()
    pre = load_json(PRE_DECODER)
    old_g = global_entries(pre)
    assert len(old_g) == 272
    assert all(is_image_path(x.get("name")) for x in old_g)
