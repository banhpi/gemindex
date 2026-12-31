#!/usr/bin/env python3
"""Extract pet icons from the native ATLAS_Icon_Pet sprite atlas.

The 44 pet rows in PatchTable cPetResourceTable point at UI_ICON_* asset keys.
The catalog maps these to SPR_Icon_PET_* sprite names. All 44 sprites live in
the ATLAS_Icon_Pet SpriteAtlas bundle (124x124 each). This script crops each
sprite into static/images/pets/<pet_index>.webp.

Usage:
    python tools/extract_pet_icons.py
    python tools/extract_pet_icons.py --force
    python tools/extract_pet_icons.py --bundle "C:/path/to/__data"
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BUNDLE = Path(
    r"C:\Program Files (x86)\Hanbitsoft\Granado Espada M - Sword2\DownloadDatas"
    r"\c6be70a8c6cc67d375122dbe9bc45e24\1e5fa9a78052a6e48df48243464500a6\__data"
)
DEFAULT_PATCHTABLE = ROOT / "PatchTable_latest.bin"
DEFAULT_CATALOG = ROOT / "data" / "research" / "k78_hero_pipeline" / "probes" / "probe_asset_catalog_full.json"
DEFAULT_OUT = ROOT / "static" / "images" / "pets"
PET_RESOURCE_OFFSET = 51184763
PET_RESOURCE_COUNT = 44


def _read_7bit_string(data: bytes, pos: int) -> tuple[str, int]:
    length = 0
    shift = 0
    while True:
        byte = data[pos]
        pos += 1
        length |= (byte & 0x7F) << shift
        if not byte & 0x80:
            break
        shift += 7
        if shift > 21:
            raise ValueError("bad 7-bit string length")
    end = pos + length
    if end > len(data):
        raise ValueError("string runs past data end")
    return data[pos:end].decode("utf-8", "replace"), end


def parse_pet_resource_icons(patchtable: Path) -> list[tuple[int, str, str]]:
    data = patchtable.read_bytes()
    pos = PET_RESOURCE_OFFSET
    rows: list[tuple[int, str, str]] = []
    for _ in range(PET_RESOURCE_COUNT):
        pet_index = int.from_bytes(data[pos:pos + 8], "little")
        pos += 8
        _pawn, pos = _read_7bit_string(data, pos)
        _mesh, pos = _read_7bit_string(data, pos)
        pos += 4  # MESH_SCALE_01
        icon_key, pos = _read_7bit_string(data, pos)
        _prefab, pos = _read_7bit_string(data, pos)
        image_key, pos = _read_7bit_string(data, pos)
        _name, pos = _read_7bit_string(data, pos)
        _desc, pos = _read_7bit_string(data, pos)
        _gacha, pos = _read_7bit_string(data, pos)
        _appear, pos = _read_7bit_string(data, pos)
        rows.append((pet_index, icon_key, image_key))
    return rows


def load_pet_atlas(bundle: Path):
    import UnityPy

    env = UnityPy.load(str(bundle))
    for obj in env.objects:
        if obj.type.name != "SpriteAtlas":
            continue
        atlas = obj.read()
        names = [str(n) for n in atlas.m_PackedSpriteNamesToIndex]
        if getattr(atlas, "m_Name", "") == "ATLAS_Icon_Pet" or any(
            n.startswith("SPR_Icon_PET_") for n in names
        ):
            render = list(atlas.m_RenderDataMap)
            return dict(zip(names, render))
    raise ValueError("ATLAS_Icon_Pet sprite atlas not found in bundle")


def crop_to_webp(page: Image.Image, rect, out_path: Path) -> tuple[int, int]:
    x = float(rect.x)
    y = float(rect.y)
    w = float(rect.width)
    h = float(rect.height)
    left = max(0, int(round(x)))
    top = max(0, int(round(page.height - y - h)))
    right = min(page.width, int(round(x + w)))
    bottom = min(page.height, int(round(page.height - y)))
    if right <= left or bottom <= top:
        raise ValueError(f"invalid sprite rectangle {rect} for page {page.size}")
    icon = page.crop((left, top, right, bottom)).convert("RGBA")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    icon.save(out_path, "WEBP", quality=85, method=4, alpha_quality=100)
    return icon.size


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Extract 44 pet icons from ATLAS_Icon_Pet.")
    parser.add_argument("--bundle", type=Path, default=DEFAULT_BUNDLE)
    parser.add_argument("--patchtable", type=Path, default=DEFAULT_PATCHTABLE)
    parser.add_argument("--catalog", type=Path, default=DEFAULT_CATALOG)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args(argv)

    if not args.bundle.exists():
        print(f"[error] atlas bundle not found: {args.bundle}", file=sys.stderr)
        return 2
    catalog = json.loads(args.catalog.read_text(encoding="utf-8"))
    pairs = dict((str(a), str(b)) for a, b in catalog.get("pairs", []))
    resources = parse_pet_resource_icons(args.patchtable)
    atlas = load_pet_atlas(args.bundle)

    pages: dict[int, Image.Image] = {}
    written = skipped = 0
    missing: list[dict] = []
    for pet_index, icon_key, image_key in resources:
        out_path = args.out / f"{pet_index}.webp"
        if out_path.exists() and not args.force:
            skipped += 1
            continue
        sprite_name = pairs.get(icon_key)
        if not sprite_name or sprite_name not in atlas:
            missing.append({"pet_index": pet_index, "icon_key": icon_key, "sprite": sprite_name})
            continue
        _key, render = atlas[sprite_name]
        page_id = render.texture.path_id
        try:
            if page_id not in pages:
                pages[page_id] = render.texture.read().image.convert("RGBA")
            crop_to_webp(pages[page_id], render.textureRect, out_path)
            written += 1
        except Exception as exc:
            missing.append({"pet_index": pet_index, "icon_key": icon_key, "error": str(exc)})

    print(f"[ok] written={written} skipped={skipped} missing={len(missing)} total={len(resources)}")
    for item in missing:
        print("  missing:", item)
    return 0 if not missing else 1


if __name__ == "__main__":
    raise SystemExit(main())
