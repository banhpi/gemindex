#!/usr/bin/env python3
"""Extract local costume portraits and the Jaina-only ticket icon for K91.

Requires the installed game client (DownloadDatas bundles) and bundle_scan.json.
Writes PNGs into the given output directory:

  * IMG_Portrait_CLO_*.png  (local portrait Texture2D assets used by clothing outfits)
  * IMG_Portrait_WPN_*.png  (local portrait Texture2D assets used by weapon costumes)
  * currency_4022413001.png (SPR_Icon_Consume_Costume_Special_Ticket_4022413001_GL
    cropped from the ATLAS_Icon_Item SpriteAtlas; the other two ticket icons
    already exist in loot_icons/items/)

Some textures are packed in duplicate or later bundles (for example the Mertis
cube weapon portrait), so the extractor tracks found names, not bundles, and
does not stop until every wanted texture name is found.

After extraction, run build_k91_hero_costumes.py --images-src <out> to convert
the costume PNGs to WebP and copy the currency icons into static/images/costumes.

Usage:
    PYTHONDONTWRITEBYTECODE=1 python data/research/k91_hero_costumes_pipeline/extract_k91_costume_images.py \
        --out <dir>
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
DEFAULT_PATCH = ROOT / "PatchTable_latest.bin"
DEFAULT_K78 = ROOT / "data" / "research" / "k78_hero_pipeline" / "outputs" / "k78_heroes.json"
DEFAULT_OUT = HERE / "outputs" / "textures"
DEFAULT_SCAN = ROOT / "bundle_scan.json"
DEFAULT_ATLAS_BUNDLE = (
    r"C:\Program Files (x86)\Hanbitsoft\Granado Espada M - Sword2\DownloadDatas"
    r"\1d57998630781bc86e0a9dd04ae101fa\ad0ab5d18f71d7bc68bbb1da7e0462d8\__data"
)
JAINA_TICKET_SPRITE = "SPR_Icon_Consume_Costume_Special_Ticket_4022413001_GL"
JAINA_TICKET_ICON = "currency_4022413001.png"

sys.path.insert(0, str(HERE))
import build_k91_hero_costumes as builder  # noqa: E402


def needed_sprites() -> tuple[set[str], set[str]]:
    raw = DEFAULT_PATCH.read_bytes()
    payload, _ = builder.build_dataset(raw, DEFAULT_K78)
    textures = {
        c["image_sprite"] for h in payload["heroes"].values() for c in h["costumes"]
        if c["image_sprite"]
    }
    atlas_sprites = {
        cur["icon_sprite"] for cur in payload["currencies"].values()
        if cur.get("icon_sprite") and not (ROOT / "loot_icons" / "items" / f"{cur['item_id']}.webp").exists()
    }
    return textures, atlas_sprites


def extract_textures(wanted: set[str], out_dir: Path) -> None:
    import UnityPy

    scan_path = DEFAULT_SCAN
    if not scan_path.exists():
        raise SystemExit(f"bundle_scan.json not found: {scan_path}")
    scan = json.loads(scan_path.read_text(encoding="utf-8"))
    cands = [(p, m.get("size") or 0) for p, m in scan.items() if (m.get("types") or {}).get("Texture2D")]
    cands.sort(key=lambda item: (not (200_000 <= item[1] <= 10_000_000), item[1]))
    roots = sorted({str(Path(p).parents[2]) for p in scan})
    all_bundles = []
    for root in roots:
        rp = Path(root)
        if rp.is_dir():
            all_bundles.extend(str(b) for b in sorted(rp.glob("*/*/__data")))
    queue = [p for p, _ in cands] + [p for p in all_bundles if p not in {c[0] for c in cands}]
    found_names: set[str] = set()
    seen = set()
    for path in queue:
        if path in seen or not os.path.isfile(path):
            continue
        seen.add(path)
        if len(found_names) >= len(wanted):
            break
        try:
            env = UnityPy.load(path)
        except Exception:
            continue
        for obj in env.objects:
            if obj.type.name != "Texture2D":
                continue
            try:
                data = obj.read()
                name = getattr(data, "m_Name", "") or ""
            except Exception:
                continue
            if name not in wanted or name in found_names:
                continue
            dst = out_dir / f"{name}.png"
            if dst.exists():
                found_names.add(name)
                continue
            try:
                data.image.save(dst)
                found_names.add(name)
                print(f"FOUND {name} -> {dst}", flush=True)
            except Exception as exc:
                print(f"WARN {name}: {exc}", flush=True)
    missing = sorted(wanted - {p.stem for p in out_dir.glob("*.png")})
    if missing:
        print(f"WARNING: {len(missing)} costume textures not found", flush=True)
        for name in missing[:20]:
            print(f"  - {name}", flush=True)


def extract_atlas_sprite(sprite_name: str, out_dir: Path, bundle: str) -> None:
    import UnityPy

    dst = out_dir / JAINA_TICKET_ICON
    if dst.exists():
        return
    if not os.path.isfile(bundle):
        print(f"WARNING: atlas bundle not found: {bundle}", file=sys.stderr)
        return
    env = UnityPy.load(bundle)
    atlas = next(o.read() for o in env.objects if o.type.name == "SpriteAtlas")
    names = list(atlas.m_PackedSpriteNamesToIndex)
    rdm = list(atlas.m_RenderDataMap)
    if len(names) != len(rdm):
        raise ValueError("SpriteAtlas names and render data map are misaligned")
    for name, (_, rd) in zip(names, rdm):
        if name != sprite_name:
            continue
        tr = rd.textureRect
        page = rd.texture.read().image
        x, y, w, h = int(tr.x), int(tr.y), int(tr.width), int(tr.height)
        page_h = page.size[1]
        crop = page.crop((x, page_h - y - h, x + w, page_h - y))
        crop.save(dst)
        print(f"FOUND {sprite_name} -> {dst} ({crop.size[0]}x{crop.size[1]})", flush=True)
        return
    print(f"WARNING: sprite {sprite_name} not found in atlas", file=sys.stderr)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--atlas-bundle", default=DEFAULT_ATLAS_BUNDLE)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    textures, atlas_sprites = needed_sprites()
    print(f"Wanted: {len(textures)} costume textures, {len(atlas_sprites)} atlas currency sprites")
    extract_textures(textures, args.out)
    for sprite in sorted(atlas_sprites):
        extract_atlas_sprite(sprite, args.out, args.atlas_bundle)
    print(f"Done: {len(list(args.out.glob('*.png')))} PNG files in {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
