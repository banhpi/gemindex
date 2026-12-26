#!/usr/bin/env python3
"""K70: Build corrected native spawn dataset (2,220 records) from PatchTable_latest.bin.
Non-destructive: creates new file under data/research/k70_corrected_spawns/. Does not modify canonical."""
import struct, json
from pathlib import Path
from collections import Counter, defaultdict

ROOT = Path("C:/Users/Ian/OneDrive/Documents/GitHub/GemMiner")
BIN = ROOT / "PatchTable_latest.bin"
OUTDIR = ROOT / "data" / "research" / "k70_corrected_spawns"
OUT = OUTDIR / "monster_map_spawns_k70.json"

data = BIN.read_bytes()

FIELDS = {
    'MAP_INDEX': (0x10,'q'), 'SPAWN_LIST_INDEX': (0x18,'q'),
    'DIVISION_INDEX': (0x20,'q'), 'PARTY_INDEX': (0x28,'q'),
    'MONSTER_INDEX': (0x30,'q'), 'MOVE_TYPE': (0x38,'B'),
    'FOLLOWER_TYPE': (0x39,'B'), 'PATROL_INDEX': (0x40,'q'),
    'PATROL_RETURN': (0x48,'?'), 'IDLE_MIN': (0x4C,'i'),
    'IDLE_MAX': (0x50,'i'), 'MOVE_RANGE_MIN': (0x54,'f'),
    'MOVE_RANGE_MAX': (0x58,'i'), 'SPAWN_TYPE': (0x5C,'B'),
    'SPAWN_TIME': (0x60,'i'), 'AGGRO_TYPE': (0x64,'B'),
    'AGGRO_TYPE_VALUE': (0x68,'q'), 'AGGRO_TARGET_POINT': (0x70,'i'),
    'CHASE_TYPE': (0x74,'B'), 'CHASE_TYPE_VALUE': (0x78,'q'),
    'IS_AGGRO_TARGET_ACTOR': (0x80,'?'),
}

def parse(off):
    r = {'offset': off}
    for f,(o,fmt) in FIELDS.items():
        r[f] = struct.unpack_from(fmt, data, off+o)[0]
    return r

def plausible(r):
    return (1 <= r['MAP_INDEX'] <= 20000 and 1 <= r['SPAWN_LIST_INDEX'] <= 5000
            and 1 <= r['MONSTER_INDEX'] <= 10000000 and r['SPAWN_TYPE'] in (0,1,2,3,4))

pset = {}
for phase in range(92):
    for off in range(phase, len(data)-0x84, 92):
        r = parse(off)
        if plausible(r):
            pset[off] = r

def neighbor(off):
    r = pset.get(off)
    if r is None: return False
    p = pset.get(off-92); n = pset.get(off+92)
    return (p is not None and p['MAP_INDEX'] == r['MAP_INDEX']) or (n is not None and n['MAP_INDEX'] == r['MAP_INDEX'])

k68 = json.load(open(ROOT/'data/patchtable_records_full.json'))
k68_recs = k68['records']
rec = json.load(open(ROOT/'data/patchtable_spawn_recovery_candidate.json'))
rec_recs = rec['records']
k68_offs = {r['offset'] for r in k68_recs}
rec_offs = {r['offset'] for r in rec_recs}
legit_maps = {r['map_index'] for r in k68_recs} | {r['map_index'] for r in rec_recs}

def is_spawn_map(m):
    if m == 1001: return False
    if 2002 <= m <= 2058: return False
    if 3001 <= m <= 3016: return False
    if 4001 <= m <= 4003: return False
    return True

indep_offs = sorted(o for o in pset
                    if pset[o]['MAP_INDEX'] in legit_maps
                    and neighbor(o)
                    and is_spawn_map(pset[o]['MAP_INDEX']))

assert len(indep_offs) == 2220, f"expected 2220, got {len(indep_offs)}"

# gem_entities monster identity lookup
gem = json.load(open(ROOT/'gem_entities.json', encoding='utf-8-sig'))
mon_by_id = {m['Monster_ID']: m for m in gem['monsters']}

# canonical world keys (heuristic)
canon = json.load(open(ROOT/'data/monster_map_spawn_drop_verified.json'))
wk_map = canon.get('map_index_to_world_key', {})  # not present? check
# canonical stores world_key per map in maps dict
canon_wk = {}
for mid, m in canon['maps'].items():
    canon_wk[int(mid)] = m.get('world_key')
# also load the heuristic map_index_to_world_key.json
heur = json.load(open(ROOT/'data/research/k68_spawn_table_parse/map_index_to_world_key.json'))
for k, v in heur.items():
    canon_wk.setdefault(int(k), v)

# patch-only maps (no base counterpart) per K69 U5
PATCH_ONLY = {2, 18, 21, 5006, 6701, 39, 40, 46, 5001, 5002, 5003, 5004, 5005}

# region by binary block
def region(off):
    if 43843584 <= off < 43925504: return 'Reboldoeux block'
    if 43925504 <= off < 43974656: return 'Porto Bello block'
    if 44048384 <= off < 44105728: return 'Table 5007 block'
    return 'outside documented K68 blocks (recovered)'

# build records
records = []
for off in indep_offs:
    r = pset[off]
    mid = r['MONSTER_INDEX']
    mmap = r['MAP_INDEX']
    # source provenance
    in_k68 = off in k68_offs
    in_rec = off in rec_offs
    if in_k68 and in_rec:
        src_prov = 'k68_and_k2_recovery'
    elif in_k68:
        src_prov = 'k68_original'
    elif in_rec:
        src_prov = 'k2_recovery'
    else:
        src_prov = 'chain_head_extra'
    # monster identity
    m = mon_by_id.get(mid)
    if m is not None:
        mon_name = m['Monster_Name_EN']
        mon_level = m['Level']
        mon_grade = m['Grade']
        mon_model = m['Model_Key']
        mon_strkey = m['String_Key']
        mon_drop_group = m['Drop_Group_ID']
        ident_src = 'gem_entities (CSV/XLSX extraction)'
        ident_resolved = True
    else:
        mon_name = None
        mon_level = None
        mon_grade = None
        mon_model = None
        mon_strkey = None
        mon_drop_group = None
        ident_src = 'unresolved (Monster_ID not in gem_entities)'
        ident_resolved = False
    # world key
    wk = canon_wk.get(mmap)
    if wk is not None:
        wk_src = 'canonical_map_index_to_world_key (heuristic, wiki-derived)'
        wk_native = False
    else:
        wk_src = None
        wk_native = False
    wk_in_bin = (wk is not None and (wk.encode() in data))
    # base status
    base_status = 'patch_only_no_base_counterpart' if mmap in PATCH_ONLY else 'base_or_unknown'
    # evidence classification
    if src_prov == 'chain_head_extra':
        ev = 'native_chain_head_extra (validated by 92-stride chain continuity)'
    elif src_prov == 'k2_recovery':
        ev = 'native_recovered (K2 recovery, 92-stride)'
    elif src_prov == 'k68_and_k2_recovery':
        ev = 'native_k68_plus_recovery (independently corroborated)'
    else:
        ev = 'native_k68_original (K68 parse)'
    rec_out = {
        'monster_id': mid,
        'map_index': mmap,
        'world_key': wk,
        'world_key_source': wk_src,
        'world_key_native_verified': wk_native,
        'world_key_string_in_binary': wk_in_bin,
        'spawn_list_index': r['SPAWN_LIST_INDEX'],
        'division_index': r['DIVISION_INDEX'],
        'party_index': r['PARTY_INDEX'],
        'source_offset': off,
        'source_offset_hex': hex(off),
        'source_file': 'PatchTable_latest.bin',
        'region': region(off),
        'version_provenance': 'PatchTable_latest.bin',
        'base_status': base_status,
        'evidence_classification': ev,
        'source_provenance': src_prov,
        'monster_name': mon_name,
        'monster_level': mon_level,
        'monster_grade': mon_grade,
        'monster_model_key': mon_model,
        'monster_string_key': mon_strkey,
        'monster_identity_source': ident_src,
        'monster_identity_resolved': ident_resolved,
        # native spawn fields (all from 92-byte record)
        'spawn_type': r['SPAWN_TYPE'],
    }
    records.append(rec_out)

# sort deterministically
records.sort(key=lambda x: (x['map_index'], x['spawn_list_index'], x['source_offset']))

# map associations summary
map_assoc = {}
for mmap in sorted({r['map_index'] for r in records}):
    rs = [r for r in records if r['map_index'] == mmap]
    map_assoc[str(mmap)] = {
        'record_count': len(rs),
        'world_key': canon_wk.get(mmap),
        'world_key_native_verified': False,
        'world_key_source': ('canonical_map_index_to_world_key (heuristic, wiki-derived)' if canon_wk.get(mmap) else None),
        'base_status': 'patch_only_no_base_counterpart' if mmap in PATCH_ONLY else 'base_or_unknown',
        'regions': dict(Counter(r['region'] for r in rs)),
        'source_provenance_counts': dict(Counter(r['source_provenance'] for r in rs)),
        'identity_resolved_count': sum(1 for r in rs if r['monster_identity_resolved']),
        'identity_unresolved_count': sum(1 for r in rs if not r['monster_identity_resolved']),
        'in_canonical': mmap in canon['maps'],
    }

# top-level
out = {
    'schema_version': 'k70.1',
    'generated': 'K70 corrected native spawn dataset',
    'source_file': 'PatchTable_latest.bin',
    'source_size': len(data),
    'stride_bytes': 92,
    'total_records': len(records),
    'unique_source_offsets': len({r['source_offset'] for r in records}),
    'unique_monster_ids': len({r['monster_id'] for r in records}),
    'method': '92-phase scan + chain continuity + legit-map filter (K69), full 92-byte record parse (dump.cs cMonsterSpawnListTable.Record offsets)',
    'anti_cheat_safe': True,
    'read_only_parse': True,
    'no_runtime_capture': True,
    'no_injection': True,
    'no_memory_reading': True,
    'no_overwrite_canonical': True,
    'drop_data_included': False,
    'drop_note': 'No drop rates/items included. cDropTable not extracted. Monster identity sourced from gem_entities (name/level/grade only); drop_group_id reference excluded to avoid implying drop data.',
    'world_key_note': 'World keys are from canonical map_index_to_world_key (heuristic, wiki-derived); NOT natively verified (no cMapBasicTable offline). world_key_native_verified=false for all. world_key_string_in_binary indicates the string exists in PatchTable_latest.bin.',
    'identity_note': 'Monster names/levels/grades from gem_entities (CSV/XLSX extraction), not native binary. 8 Monster_IDs unresolved (not in gem_entities). Variants preserved by Monster_ID (not merged by name).',
    'map_associations': map_assoc,
    'records': records,
}

OUTDIR.mkdir(parents=True, exist_ok=True)
with open(OUT, 'w', encoding='utf-8') as f:
    json.dump(out, f, indent=2, ensure_ascii=False, default=str)

print('wrote', OUT)
print('total records:', len(records))
print('unique offsets:', len({r['source_offset'] for r in records}))
print('unique monster_ids:', len({r['monster_id'] for r in records}))
print('identity unresolved:', sum(1 for r in records if not r['monster_identity_resolved']))
print('world_key null (unresolved maps):', sum(1 for r in records if r['world_key'] is None))
print('patch_only maps records:', sum(1 for r in records if r['base_status']=='patch_only_no_base_counterpart'))
print('region counts:', dict(Counter(r['region'] for r in records)))
print('source provenance:', dict(Counter(r['source_provenance'] for r in records)))