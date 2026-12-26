"""K65: wiki decoder field-index repair and 101 missing-ID audit regressions."""

from __future__ import annotations

import csv
import io
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CACHE_DIR = ROOT / "data" / "research" / "wiki_cache"
OUT_DIR = ROOT / "data" / "kilo_decoder_identity_repair"

IMAGE_SUFFIXES = (".webp", ".png", ".jpg")


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def cache_pages():
    pages = []
    for jf in sorted(CACHE_DIR.glob("*.json")):
        if jf.name == "fetch_index.json":
            continue
        try:
            d = json.loads(jf.read_text(encoding="utf-8"))
        except Exception:
            continue
        if d.get("fetch_status") == "ok":
            pages.append(d)
    return pages


def csv_rows_and_ids():
    raw = (ROOT / "GEM_monster_drops(Monster drops).csv").read_bytes()
    text = raw.decode("cp949", errors="replace")
    reader = csv.reader(io.StringIO(text))
    next(reader)
    rows = [r for r in reader if any(c.strip() for c in r)]
    ids = set()
    pairs = set()
    pair_counts = Counter()
    for r in rows:
        m = re.search(r"\d+", str(r[0])) if r and r[0] else None
        if not m:
            continue
        mid = int(m.group())
        ids.add(mid)
        m2 = re.search(r"\d+", str(r[4])) if len(r) > 4 and r[4] else None
        if m2:
            iid = int(m2.group())
            pair = (mid, iid)
            pair_counts[pair] += 1
            pairs.add(pair)
    duplicate_pairs = sum(1 for c in pair_counts.values() if c > 1)
    duplicate_occurrences = sum(c - 1 for c in pair_counts.values() if c > 1)
    return rows, ids, pairs, duplicate_pairs, duplicate_occurrences


def gem_entities_index():
    ge = load_json(ROOT / "gem_entities.json")
    monsters = ge["monsters"] if isinstance(ge, dict) else ge
    sk_to_ids = defaultdict(set)
    sk_to_names = defaultdict(set)
    ids = set()
    for m in monsters:
        ids.add(int(m["Monster_ID"]))
        if m.get("String_Key"):
            sk_to_ids[str(m["String_Key"])].add(int(m["Monster_ID"]))
            sk_to_names[str(m["String_Key"])].add(m.get("Monster_Name_EN"))
    return monsters, ids, sk_to_ids, sk_to_names


def wiki_zone_pairs():
    """Recompute wiki pairs from cached zone entries and gem_entities."""
    _, _, sk_to_ids, _ = gem_entities_index()
    unambiguous = set()
    ambiguous_expanded = set()
    for d in cache_pages():
        for z in d.get("zones", []) or []:
            for zm in z.get("monsters", []) or []:
                if not isinstance(zm, dict):
                    continue
                iname = zm.get("internal_name")
                if not iname:
                    continue
                ids = sorted(sk_to_ids.get(str(iname), set()))
                items = [int(x) for x in (zm.get("drops") or []) if str(x).isdigit()]
                if len(ids) == 1:
                    for iid in items:
                        unambiguous.add((ids[0], iid))
                elif len(ids) > 1:
                    for mid in ids:
                        for iid in items:
                            ambiguous_expanded.add((mid, iid))
    return unambiguous, ambiguous_expanded


def test_cache_mc_mons_names_are_image_paths():
    entries = []
    for d in cache_pages():
        for mo in d.get("monsters", []) or []:
            if isinstance(mo, dict):
                entries.append(mo)
    assert len(entries) == 272
    assert all(str(mo["name"]).lower().endswith(IMAGE_SUFFIXES) for mo in entries)
    assert all(mo.get("internal_name") for mo in entries)


def test_cache_zone_entries_use_correct_fields():
    zones = []
    for d in cache_pages():
        for z in d.get("zones", []) or []:
            for zm in z.get("monsters", []) or []:
                if isinstance(zm, dict):
                    zones.append(zm)
    assert len(zones) == 436
    assert all(
        zm.get("name")
        and not str(zm["name"]).lower().endswith(IMAGE_SUFFIXES)
        and zm.get("image")
        and str(zm.get("internal_name", "")).startswith("MONSTER_NAME_")
        for zm in zones
    )


def test_corrected_extraction_resolves_names_without_inventing_them():
    ce = load_json(OUT_DIR / "corrected_wiki_extraction.json")
    assert ce["canonical_data_modified"] is False
    assert ce["summary"]["maps_with_data"] == 43
    assert ce["summary"]["mc_mons_entries"] == 272
    assert ce["summary"]["mc_mons_names_resolved"] == 271
    assert ce["summary"]["mc_mons_names_unresolved"] == 1
    assert ce["summary"]["zone_monsters"] == 436
    assert ce["summary"]["zone_monsters_valid_as_cached"] == 436

    _, gem_ids, sk_to_ids, sk_to_names = gem_entities_index()
    unresolved = []
    for m in ce["maps"]:
        for e in m["mc_mons"]:
            if e["display_name"]:
                assert not str(e["display_name"]).lower().endswith(IMAGE_SUFFIXES)
                assert e["image"] == e["raw_cache_name"]
                assert e["internal_name"] in sk_to_ids or e["internal_name"] in {
                    k for k in sk_to_names
                }
                expected = sk_to_names.get(str(e["internal_name"]), set())
                if expected:
                    assert e["display_name"] in expected
            else:
                unresolved.append(e)
    assert len(unresolved) == 1
    assert unresolved[0]["internal_name"] == "MONSTER_NAME_243"
    assert unresolved[0]["name_source"] == "unresolved"


def test_before_after_totals_and_entries():
    ba = load_json(OUT_DIR / "before_after_comparison.json")
    s = ba["summary"]
    assert s["mc_mons_entries"] == 272
    assert s["before_image_path_names"] == 272
    assert s["after_resolved_display_names"] == 271
    assert s["after_unresolved_names"] == 1
    assert s["zone_monsters"] == 436
    assert s["zone_monsters_unchanged_correct"] == 436
    assert s["zone_before_after_differences"] == 0
    assert len(ba["entries"]) == 272
    for e in ba["entries"]:
        assert e["before_name"] == e["image"]
        if e["after_name"]:
            assert e["after_name"] != e["before_name"]


def test_missing_id_audit_counts_and_integrity():
    ma = load_json(OUT_DIR / "missing_monster_id_audit.json")
    assert ma["canonical_data_modified"] is False
    assert ma["summary"]["total"] == 101
    assert ma["summary"]["missing_from_gem_entities"] == 101
    counts = ma["summary"]["classification_counts"]
    assert counts["Valid candidate, insufficient evidence"] == 93
    assert counts["Unresolved: no localization/name/ID evidence"] == 4
    assert counts["Variant mismatch: same String_Key, different Monster_ID"] == 3
    assert counts["Native identity confirmed by patchtable record"] == 1
    assert sum(counts.values()) == 101

    _, gem_ids, _, _ = gem_entities_index()
    _, csv_ids, _, _, _ = csv_rows_and_ids()
    ids = [m["monster_id"] for m in ma["monsters"]]
    assert len(ids) == 101
    assert len(set(ids)) == 101
    assert set(ids) <= csv_ids
    assert not (set(ids) & gem_ids)
    for m in ma["monsters"]:
        assert m["classification"] in ma["classification_definitions"]
        assert m["classification_definition"]
        assert m["identity_action"] == "Preserve CSV ID as-is; do not merge or rewrite."


def test_missing_id_specific_evidence():
    ma = load_json(OUT_DIR / "missing_monster_id_audit.json")
    by_id = {m["monster_id"]: m for m in ma["monsters"]}

    assert by_id[220015]["classification"] == "Native identity confirmed by patchtable record"
    assert by_id[220015]["evidence_hits"]["patchtable_monster_index"] is True
    assert any("43971242" in n for n in by_id[220015]["notes"])

    for mid in (220016, 290012, 290013):
        assert by_id[mid]["classification"].startswith("Variant mismatch")
        gem_ids = {
            gid
            for v in by_id[mid]["string_key_matches"].values()
            for gid in v["gem_entities_ids"]
        }
        assert gem_ids
        assert mid not in gem_ids
    assert by_id[220016]["evidence_hits"]["unknown_patch_candidates"] is True
    assert any("Dr. Torsche" in n for n in by_id[220016]["notes"])

    unresolved = {
        m["monster_id"]
        for m in ma["monsters"]
        if m["classification"].startswith("Unresolved")
    }
    assert unresolved == {290026, 290027, 290029, 290030}
    assert all(
        not m["localization_suffixes"]
        for m in ma["monsters"]
        if m["monster_id"] in unresolved
    )


def test_pair_counts_reconcile_exactly():
    _, csv_ids, csv_pairs, duplicates, duplicate_occurrences = csv_rows_and_ids()
    assert duplicates == 69
    assert duplicate_occurrences == 75
    assert len(csv_pairs) == 9878
    assert len(csv_ids) == 410

    wiki_unamb, wiki_amb = wiki_zone_pairs()
    wiki_all = wiki_unamb | wiki_amb
    assert len(wiki_unamb) == 1349
    assert len(wiki_amb) == 15042
    assert len(wiki_all) == 16391

    exact_unamb = csv_pairs & wiki_unamb
    exact_incl = csv_pairs & wiki_all
    assert len(exact_unamb) == 400
    assert len(exact_incl) == 1978

    assert len(csv_pairs - wiki_unamb) == 9478
    assert len(wiki_unamb - csv_pairs) == 949
    assert len(csv_pairs - wiki_all) == 7900
    assert len(wiki_all - csv_pairs) == 14413


def test_reconciliation_markdown_contains_key_numbers():
    md = (OUT_DIR / "pair_count_reconciliation.md").read_text(encoding="utf-8")
    for token in ("9,878", "1,349", "15,042", "16,391", "1,978", "7,900", "14,413"):
        assert token in md


def test_validation_markdown_states_no_canonical_change():
    md = (OUT_DIR / "decoder_field_validation.md").read_text(encoding="utf-8")
    assert "272/272" in md
    assert "436/436" in md
    assert "Canonical data modified: **no**" in md


def test_canonical_datasets_unchanged():
    ge = load_json(ROOT / "gem_entities.json")
    monsters = ge["monsters"] if isinstance(ge, dict) else ge
    assert len(monsters) == 1202

    g = load_json(ROOT / "data/gem_loot_finder.json")
    assert len(g["monsters"]) == 1303
    assert len(g["items"]) == 1105
    assert len(g["maps"]) == 63

    ev = load_json(ROOT / "data/evidence_registry/evidence_registry.json")
    assert len(ev["evidence_records"]) == 10969

    d = load_json(ROOT / "data/research/wiki_decoder.json")
    assert d["summary"]["wiki_maps_with_data"] == 43
    assert len(d["internal_name_to_candidate_ids"]) == 228
    assert len(d["unresolved_internal_names"]) == 5
    assert d["summary"]["internal_names_seen"] == 233
    assert d["summary"]["internal_names_resolved"] == 228
    assert len(d["item_id_to_zones"]) == 379


def test_no_duplicate_or_fabricated_ids_in_audit():
    ma = load_json(OUT_DIR / "missing_monster_id_audit.json")
    ids = [m["monster_id"] for m in ma["monsters"]]
    assert len(ids) == len(set(ids))
    # Every audit ID must appear in the CSV, and no ID outside the CSV may be added.
    _, csv_ids, _, _, _ = csv_rows_and_ids()
    assert set(ids) == {
        m["monster_id"] for m in ma["monsters"] if m["monster_id"] in csv_ids
    }
    assert len(ma["monsters"]) == 101
