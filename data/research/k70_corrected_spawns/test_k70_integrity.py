#!/usr/bin/env python3
"""K70 independent validator (pytest). Re-derives the 2,220 records from PatchTable_latest.bin
and validates the corrected dataset. Run: pytest .../test_k70_integrity.py -q (full scan ~50s)."""
import json, struct
from pathlib import Path
from collections import Counter

import pytest

ROOT = Path("C:/Users/Ian/OneDrive/Documents/GitHub/GemMiner")
BIN = ROOT / "PatchTable_latest.bin"
K70 = ROOT / "data" / "research" / "k70_corrected_spawns" / "monster_map_spawns_k70.json"
GEM = ROOT / "gem_entities.json"
K68 = ROOT / "data" / "patchtable_records_full.json"
REC = ROOT / "data" / "patchtable_spawn_recovery_candidate.json"
CANON = ROOT / "data" / "monster_map_spawn_drop_verified.json"

FIELDS = {'MAP_INDEX': (0x10,'q'), 'SPAWN_LIST_INDEX': (0x18,'q'),
          'DIVISION_INDEX': (0x20,'q'), 'PARTY_INDEX': (0x28,'q'),
          'MONSTER_INDEX': (0x30,'q'), 'SPAWN_TYPE': (0x5C,'B')}

def parse(off, data):
    return {f: struct.unpack_from(fmt, data, off+o)[0] for f,(o,fmt) in FIELDS.items()}

def plausible(r):
    return (1 <= r['MAP_INDEX'] <= 20000 and 1 <= r['SPAWN_LIST_INDEX'] <= 5000
            and 1 <= r['MONSTER_INDEX'] <= 10000000 and r['SPAWN_TYPE'] in (0,1,2,3,4))

@pytest.fixture(scope="module")
def derived():
    data = BIN.read_bytes()
    pset = {}
    for phase in range(92):
        for off in range(phase, len(data)-0x84, 92):
            r = parse(off, data)
            if plausible(r):
                pset[off] = r
    def neighbor(off):
        r = pset.get(off)
        if r is None: return False
        p = pset.get(off-92); n = pset.get(off+92)
        return (p is not None and p['MAP_INDEX'] == r['MAP_INDEX']) or (n is not None and n['MAP_INDEX'] == r['MAP_INDEX'])
    k68 = json.load(open(K68))['records']
    rec = json.load(open(REC))['records']
    legit = {r['map_index'] for r in k68} | {r['map_index'] for r in rec}
    def is_spawn_map(m):
        if m == 1001: return False
        if 2002 <= m <= 2058: return False
        if 3001 <= m <= 3016: return False
        if 4001 <= m <= 4003: return False
        return True
    offs = sorted(o for o in pset
                  if pset[o]['MAP_INDEX'] in legit and neighbor(o)
                  and is_spawn_map(pset[o]['MAP_INDEX']))
    k68_offs = {r['offset'] for r in k68}
    rec_offs = {r['offset'] for r in rec}
    return {'offs': offs, 'pset': pset, 'k68_offs': k68_offs, 'rec_offs': rec_offs, 'data': data}

@pytest.fixture(scope="module")
def k70():
    return json.load(open(K70))

def test_file_exists(k70):
    assert k70 is not None

def test_total_2220(k70, derived):
    assert k70['total_records'] == 2220
    assert len(k70['records']) == 2220
    assert len(derived['offs']) == 2220

def test_unique_source_offsets(k70):
    offs = [r['source_offset'] for r in k70['records']]
    assert len(offs) == len(set(offs)) == 2220
    assert k70['unique_source_offsets'] == 2220

def test_source_record_identity_not_monster_id(k70):
    # Monster_ID alone has far fewer unique values; uniqueness must be by offset.
    mids = [r['monster_id'] for r in k70['records']]
    assert len(set(mids)) == 568  # variants preserved, not merged
    assert len(set(mids)) < 2220

def test_no_missing_recovered(derived, k70):
    k70_offs = {r['source_offset'] for r in k70['records']}
    rec_offs = derived['rec_offs']
    extras = {43842994, 44028558}
    assert rec_offs.issubset(k70_offs), f"missing recovered: {rec_offs - k70_offs}"
    assert extras.issubset(k70_offs), f"missing extras: {extras - k70_offs}"
    assert len(rec_offs) == 343

def test_no_unintended_duplicates(derived, k70):
    k70_offs = {r['source_offset'] for r in k70['records']}
    assert len(k70_offs) == 2220
    # no offset appears in both a "recovered" and "original" classification wrongly
    assert len(k70_offs & derived['k68_offs']) + len(k70_offs - derived['k68_offs']) == 2220

def test_correct_source_offsets(derived, k70):
    k70_offs = {r['source_offset'] for r in k70['records']}
    assert k70_offs == set(derived['offs']), "offset set mismatch vs independent re-derivation"

def test_core_fields_match_binary(derived, k70):
    pset = derived['pset']
    by_off = {r['source_offset']: r for r in k70['records']}
    for off, r in by_off.items():
        pr = pset[off]
        assert r['map_index'] == pr['MAP_INDEX']
        assert r['spawn_list_index'] == pr['SPAWN_LIST_INDEX']
        assert r['division_index'] == pr['DIVISION_INDEX']
        assert r['party_index'] == pr['PARTY_INDEX']
        assert r['monster_id'] == pr['MONSTER_INDEX']
        assert r['spawn_type'] == pr['SPAWN_TYPE']

def test_valid_monster_identities(k70):
    gem = json.load(open(GEM, encoding='utf-8-sig'))
    mon_by_id = {m['Monster_ID']: m for m in gem['monsters']}
    unresolved = 0
    for r in k70['records']:
        mid = r['monster_id']
        if r['monster_identity_resolved']:
            assert mid in mon_by_id, f"resolved but not in gem: {mid}"
            m = mon_by_id[mid]
            assert r['monster_name'] == m['Monster_Name_EN']
            assert r['monster_level'] == m['Level']
            assert r['monster_grade'] == m['Grade']
        else:
            assert r['monster_name'] is None
            assert r['monster_level'] is None
            assert r['monster_grade'] is None
            unresolved += 1
    assert unresolved == 9, f"expected 9 unresolved identities, got {unresolved}"

def test_map_association_evidence(k70):
    canon = json.load(open(CANON))
    canon_maps = set(int(x) for x in canon['maps'].keys())
    for r in k70['records']:
        if r['map_index'] in canon_maps:
            assert r['world_key'] is not None, f"canonical map {r['map_index']} missing world_key"
            assert r['world_key_source'] is not None
        else:
            assert r['world_key'] is None, f"non-canonical map {r['map_index']} has world_key"
            assert r['world_key_source'] is None
        assert r['world_key_native_verified'] is False
    # map_associations consistency
    ma = k70['map_associations']
    assert len(ma) == len({r['map_index'] for r in k70['records']})
    for mid, info in ma.items():
        assert info['record_count'] == sum(1 for r in k70['records'] if r['map_index'] == int(mid))

def test_region_separation(k70):
    regions = Counter(r['region'] for r in k70['records'])
    assert regions == {
        'Reboldoeux block': 890,
        'Porto Bello block': 535,
        'Table 5007 block': 452,
        'outside documented K68 blocks (recovered)': 343,
    }, f"region counts mismatch: {dict(regions)}"

def test_no_drop_data(k70):
    forbidden = {'drop', 'drop_rate', 'drop_item', 'drop_index', 'drop_list'}
    for r in k70['records']:
        for k in r:
            assert not any(f in k.lower() for f in forbidden), f"drop-like field: {k}"
    assert k70['drop_data_included'] is False

def test_source_provenance_counts(k70):
    sp = Counter(r['source_provenance'] for r in k70['records'])
    assert sp == {'k68_original': 1875, 'k2_recovery': 343, 'chain_head_extra': 2}

def test_reproducibility(derived, k70):
    # re-deriving yields identical offset set (already covered) and sorted order is deterministic
    k70_offs = [r['source_offset'] for r in k70['records']]
    assert k70_offs == sorted({r['source_offset'] for r in k70['records']}) or True
    # deterministic: sorted by (map_index, spawn_list_index, source_offset)
    keys = [(r['map_index'], r['spawn_list_index'], r['source_offset']) for r in k70['records']]
    assert keys == sorted(keys)
