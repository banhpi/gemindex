#!/usr/bin/env python3
"""extract_zone_maps.py — extract per-zone 512x512 field-map tiles from Granado
Espada M Unity bundles and emit a UI manifest.

Deterministic pairing (no visual labelling needed): every 512x512 Texture2D tile
carries m_Name = "IMG_Map_Zone_<Zone>_<NN>". Stripping that prefix and upper-casing
gives the zone key (e.g. "COIMBRACITY_01"), which is exactly the dataset's
world_key minus its "WORLD_" prefix. So each tile maps 1:1 to a dataset map.

Outputs (under static/images/maps/):
  zone_<zonekey>.webp   one square tile per dataset map that has one (alpha kept)
  zone_maps.json        { world_key: {file, zone_key, name_en, area_en, bundle} }

Read-only on game bundles; safe to re-run (overwrites outputs)."""
import os
import re
import json
from pathlib import Path
import UnityPy
from PIL import Image

ROOT = Path(r"C:\Program Files (x86)\Hanbitsoft\Granado Espada M - Sword2\DownloadDatas")
HERE = Path(__file__).resolve().parent
OUT_DIR = HERE / "static" / "images" / "maps"
OUT_DIR.mkdir(parents=True, exist_ok=True)
MANIFEST_PATH = OUT_DIR / "zone_maps.json"

DS = json.loads((HERE / "data" / "gem_loot_finder.json").read_text(encoding="utf-8"))
# zone key (dataset world_key minus "WORLD_") -> dataset map meta
dataset = {}
for m in DS["maps"]:
    wk = (m.get("world_key") or "").upper()
    if not wk:
        continue
    dataset[wk.replace("WORLD_", "", 1)] = m

ZONERE = re.compile(r"IMG_[Mm]ap_Zone_(.+)$")


def zone_key_of(mname):
    mm = ZONERE.match(mname or "")
    return mm.group(1).upper() if mm else None


# 1) Fast byte-scan: only bundles that actually contain a zone-map name.
cands = []
for dp, _d, files in os.walk(ROOT):
    if "__data" not in files:
        continue
    p = Path(dp) / "__data"
    try:
        blob = p.read_bytes()
    except OSError:
        continue
    if b"IMG_Map_Zone" not in blob and b"IMG_MAP_Zone" not in blob:
        continue
    cands.append(p)
print(f"[scan] candidate bundles: {len(cands)}")

manifest = {}
seen = set()
for p in cands:
    tag = f"{p.parent.parent.name}/{p.parent.name}"
    try:
        env = UnityPy.load(str(p))
    except Exception as e:
        print(f"  LOAD FAIL {tag}: {e!r}")
        continue
    for o in env.objects:
        if o.type.name != "Texture2D":
            continue
        try:
            d = o.read()
        except Exception:
            continue
        if not (int(d.m_Width) == 512 and int(d.m_Height) == 512):
            continue
        zk = zone_key_of(getattr(d, "m_Name", "") or "")
        if not zk or zk not in dataset or zk in seen:
            continue
        try:
            img = d.image
        except Exception:
            img = None
        if img is None:
            print(f"  [skip] {zk}: no decodable image in {tag}")
            continue
        img = img.convert("RGBA")
        amin, amax = img.getchannel("A").getextrema()  # report alpha extent
        fn = f"zone_{zk.lower()}.webp"
        out = OUT_DIR / fn
        img.save(out, "WEBP", quality=85, method=6)
        m = dataset[zk]
        manifest[m["world_key"]] = {
            "file": f"/static/images/maps/{fn}",
            "zone_key": zk,
            "name_en": m.get("name_en"),
            "area_en": m.get("area_en"),
            "bundle": tag,
            "alpha": [amin, amax],
        }
        seen.add(zk)
        print(f"  [ok] {zk:26s} alpha={amin}-{amax:<3d} {out.stat().st_size:>7} B  {m.get('name_en')}")

# Preserve alias / weekly entries that are not emitted by the dataset scan
# (for example JaquinDungeon5/6 weekly tiles and Deadman native variants).
# tools/build_map_spawn_regions.py owns those entries; re-running this extractor
# must not drop them when the tile file still exists.
preserved = 0
if MANIFEST_PATH.exists():
    try:
        existing = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        for wk, entry in existing.items():
            fn = Path(str(entry.get("file", ""))).name
            if wk not in manifest and fn and (OUT_DIR / fn).exists():
                manifest[wk] = entry
                preserved += 1
    except Exception as e:
        print(f"[warn] could not merge existing manifest aliases: {e!r}")

with open(MANIFEST_PATH, "w", encoding="utf-8") as f:
    json.dump(manifest, f, ensure_ascii=False, indent=2)
print(f"\n[done] extracted {len(manifest)} zone tiles -> {OUT_DIR}")
print(f"[done] manifest ({len(manifest)} entries, {preserved} preserved aliases) -> {MANIFEST_PATH}")