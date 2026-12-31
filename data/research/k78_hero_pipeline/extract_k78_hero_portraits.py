#!/usr/bin/env python3
"""Extract local 512x512 hero portraits for the K78 roster.

The PatchTable UI image catalog maps each hero image key (for example
UI_IMAGE_PC_IRAWAN_01) to a portrait texture name (IMG_Portrait_PC_Irawan_01).
The installed client stores those 512x512 Texture2D objects in DownloadDatas
bundles.  This script scans the bundles listed in bundle_scan.json read-only
with UnityPy, matches the textures to the 149 K78 roster codes, and writes WebP
files plus a provenance manifest.  When a roster code has no match, a fallback
pass also checks local bundle files that bundle_scan.json skipped (files outside
the scan size window and local bundle files missing from the scan file).  It
never modifies the client.

Run from the project root:
    PYTHONDONTWRITEBYTECODE=1 python data/research/k78_hero_pipeline/extract_k78_hero_portraits.py
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

import UnityPy

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
DEFAULT_INPUT = HERE / "outputs" / "k78_heroes.json"
DEFAULT_PATCH = ROOT / "PatchTable_latest.bin"
DEFAULT_SCAN = ROOT / "bundle_scan.json"
DEFAULT_OUT_DIR = ROOT / "static" / "images" / "characters" / "portraits"
DEFAULT_MANIFEST = HERE / "web" / "hero_portraits.json"
MIN_BUNDLE_BYTES = 200_000
MAX_BUNDLE_BYTES = 10_000_000
PORTRAIT_PREFIX = "IMG_Portrait_PC_"
EXPECTED_HERO_COUNT = 149
WEBP_QUALITY = 82


def norm(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.lower())


def read_r7(raw: bytes, pos: int):
    length = 0
    shift = 0
    while True:
        byte = raw[pos]
        pos += 1
        length |= (byte & 0x7F) << shift
        if not (byte & 0x80):
            break
        shift += 7
        if shift > 28:
            raise ValueError("invalid 7-bit string length")
    return raw[pos:pos + length].decode("utf-8", "replace"), pos + length


def parse_ui_image_mapping(raw: bytes) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for match in re.finditer(rb"UI_IMAGE_PC_[A-Za-z0-9_]+", raw):
        off = match.start()
        if off < 1:
            continue
        klen = raw[off - 1]
        if klen < 8 or off + klen > len(raw):
            continue
        key = raw[off:off + klen].decode("ascii", "replace")
        if not re.fullmatch(r"UI_IMAGE_PC_[A-Za-z0-9_]+", key):
            continue
        try:
            value, _ = read_r7(raw, off + klen)
        except Exception:
            continue
        if value.startswith(PORTRAIT_PREFIX):
            mapping.setdefault(key, value)
    return mapping


def collect_portraits(path: str, size: int | None, wanted: set[str] | None,
                      found: dict[str, dict]) -> None:
    if not Path(path).is_file():
        return
    if size is None:
        try:
            size = Path(path).stat().st_size
        except OSError:
            return
    try:
        env = UnityPy.load(path)
    except Exception:
        return
    for obj in env.objects:
        if obj.type.name != "Texture2D":
            continue
        try:
            data = obj.read()
            name = getattr(data, "m_Name", "") or ""
        except Exception:
            continue
        if not name.startswith(PORTRAIT_PREFIX):
            continue
        if wanted is not None:
            core = re.sub(r"_\d+$", "", name[len(PORTRAIT_PREFIX):])
            if norm(core) not in wanted:
                continue
        found.setdefault(name, {
            "sprite_name": name,
            "width": getattr(data, "m_Width", None),
            "height": getattr(data, "m_Height", None),
            "source_container": path,
            "source_size": size,
        })


def scan_bundles(bundle_meta: dict) -> dict[str, dict]:
    candidates = []
    for path, meta in bundle_meta.items():
        types = meta.get("types") or {}
        size = meta.get("size") or 0
        if types.get("Texture2D") and MIN_BUNDLE_BYTES <= size <= MAX_BUNDLE_BYTES:
            candidates.append((path, size))
    found: dict[str, dict] = {}
    for path, size in sorted(candidates):
        collect_portraits(path, size, None, found)
    return found


def fallback_bundle_paths(bundle_meta: dict, bundle_root: Path | None = None):
    """Local bundles skipped by the primary scan (size filter or unlisted files)."""
    listed = set(bundle_meta)
    if bundle_root is not None:
        roots = [str(bundle_root)]
    else:
        roots = sorted({
            str(Path(path).parents[2])
            for path in bundle_meta
            if len(Path(path).parents) >= 3
        })
    unscanned: list[str] = []
    for root in roots:
        root_path = Path(root)
        if not root_path.is_dir():
            continue
        unscanned.extend(
            str(bundle)
            for bundle in sorted(root_path.glob("*/*/__data"))
            if str(bundle) not in listed
        )
    excluded = [
        path
        for path, meta in sorted(bundle_meta.items())
        if (meta.get("types") or {}).get("Texture2D")
        and not (MIN_BUNDLE_BYTES <= (meta.get("size") or 0) <= MAX_BUNDLE_BYTES)
    ]
    return roots, unscanned + excluded


def scan_fallback_bundles(bundle_meta: dict, missing_codes: list[str],
                          bundle_root: Path | None = None):
    """Search larger or unscanned local bundles for the portraits still missing."""
    wanted = {norm(code) for code in missing_codes}
    found: dict[str, dict] = {}
    roots, paths = fallback_bundle_paths(bundle_meta, bundle_root)
    existing = [path for path in paths if Path(path).is_file()]
    scanned: list[str] = []
    for path in existing:
        if not wanted:
            break
        before = set(found)
        collect_portraits(path, None, wanted, found)
        scanned.append(path)
        for name in set(found) - before:
            core = re.sub(r"_\d+$", "", name[len(PORTRAIT_PREFIX):])
            wanted.discard(norm(core))
    info = {
        "bundle_roots": roots,
        "bundles_available": len(existing),
        "stale_paths_skipped": len(paths) - len(existing),
        "bundles_scanned": len(scanned),
        "scanned_bundles": scanned,
    }
    return found, info


def build_portrait_lookup(found_names: set[str], mapping: dict[str, str]):
    lookup: dict[str, list[str]] = {}
    for name in found_names:
        if not name.startswith(PORTRAIT_PREFIX):
            continue
        core = re.sub(r"_\d+$", "", name[len(PORTRAIT_PREFIX):])
        lookup.setdefault(norm(core), []).append(name)
    sprite_to_ui: dict[str, str] = {}
    for ui_key, sprite in sorted(mapping.items()):
        if sprite in found_names:
            core = re.sub(r"_\d+$", "", sprite[len(PORTRAIT_PREFIX):])
            bucket = lookup.setdefault(norm(core), [])
            if sprite not in bucket:
                bucket.append(sprite)
            sprite_to_ui.setdefault(sprite, ui_key)
    for names in lookup.values():
        names.sort(key=lambda name: (0 if name.endswith("_01") else 1, name))
    return lookup, sprite_to_ui


def match_hero_portrait(hero: dict, found_names: set[str], mapping: dict[str, str],
                        lookup: dict[str, list[str]], sprite_to_ui: dict[str, str]) -> tuple[str | None, str | None]:
    image_key = hero.get("image_assetkey") or ""
    direct = mapping.get(image_key)
    if direct and direct in found_names:
        return direct, image_key
    candidates = lookup.get(norm(hero["code"])) or []
    if not candidates:
        return None, None
    sprite = candidates[0]
    return sprite, sprite_to_ui.get(sprite, "")


def assign_portraits(heroes: list[dict], found_names: set[str], mapping: dict[str, str],
                     lookup: dict[str, list[str]], sprite_to_ui: dict[str, str]):
    assignments: dict[str, tuple[str, str | None]] = {}
    missing: list[str] = []
    for hero in heroes:
        sprite, ui_key = match_hero_portrait(hero, found_names, mapping, lookup, sprite_to_ui)
        if sprite:
            assignments[hero["code"]] = (sprite, ui_key)
        else:
            missing.append(hero["code"])
    return assignments, missing


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def run(input_path: Path, patch_path: Path, scan_path: Path, out_dir: Path, manifest_path: Path,
        bundle_root: Path | None = None) -> dict:
    heroes = json.loads(input_path.read_text(encoding="utf-8")).get("heroes") or []
    if len(heroes) != EXPECTED_HERO_COUNT:
        raise ValueError(f"expected {EXPECTED_HERO_COUNT} K78 heroes, found {len(heroes)}")
    raw = patch_path.read_bytes() if patch_path.is_file() else b""
    mapping = parse_ui_image_mapping(raw) if raw else {}
    bundle_meta = json.loads(scan_path.read_text(encoding="utf-8"))
    found = scan_bundles(bundle_meta)
    found_names = set(found)
    lookup, sprite_to_ui = build_portrait_lookup(found_names, mapping)
    assignments, missing = assign_portraits(heroes, found_names, mapping, lookup, sprite_to_ui)
    missing_before_fallback = sorted(missing)
    fallback = {
        "triggered": bool(missing_before_fallback),
        "missing_codes_before": missing_before_fallback,
        "scope": (
            "local DownloadDatas bundles not listed in bundle_scan.json, then "
            f"bundle_scan.json Texture2D entries outside {MIN_BUNDLE_BYTES}-{MAX_BUNDLE_BYTES} bytes"
        ),
        "bundle_roots": [],
        "bundles_available": 0,
        "stale_paths_skipped": 0,
        "bundles_scanned": 0,
        "scanned_bundles": [],
        "resolved_codes": [],
    }
    if missing_before_fallback:
        extra_found, fallback_info = scan_fallback_bundles(
            bundle_meta, missing_before_fallback, bundle_root
        )
        fallback.update(fallback_info)
        if extra_found:
            found.update(extra_found)
            found_names = set(found)
            lookup, sprite_to_ui = build_portrait_lookup(found_names, mapping)
            assignments, missing = assign_portraits(
                heroes, found_names, mapping, lookup, sprite_to_ui
            )
            fallback["resolved_codes"] = sorted(
                code for code in missing_before_fallback if code in assignments
            )

    out_dir.mkdir(parents=True, exist_ok=True)
    bundle_hashes: dict[str, str] = {}
    entries = []
    for hero in sorted(heroes, key=lambda item: item["code"]):
        code = hero["code"]
        assigned = assignments.get(code)
        if not assigned:
            continue
        sprite, ui_key = assigned
        meta = found[sprite]
        target = out_dir / f"{sprite}.webp"
        bundle_path = meta["source_container"]
        extracted = False
        env = UnityPy.load(bundle_path)
        for obj in env.objects:
            if obj.type.name != "Texture2D":
                continue
            data = obj.read()
            if getattr(data, "m_Name", "") != sprite:
                continue
            image = data.image.convert("RGBA")
            if image.size != (meta.get("width"), meta.get("height")):
                raise RuntimeError(f"portrait size mismatch for {sprite}: {image.size}")
            image.save(target, format="WEBP", quality=WEBP_QUALITY, method=4, alpha_quality=100)
            extracted = True
            break
        if not extracted or not target.is_file():
            raise RuntimeError(f"portrait texture not extracted: {sprite}")
        if bundle_path not in bundle_hashes:
            bundle_hashes[bundle_path] = sha256_file(Path(bundle_path))
        rel = target.resolve().relative_to(ROOT.resolve()).as_posix()
        entries.append({
            "hero_code": code,
            "hero_name": hero.get("name") or code,
            "sprite_name": sprite,
            "ui_image_key": ui_key or "",
            "width": meta.get("width"),
            "height": meta.get("height"),
            "source_container": bundle_path,
            "source_size": meta.get("source_size"),
            "source_sha256": bundle_hashes[bundle_path],
            "output_path": rel,
            "sha256": sha256_file(target),
        })

    manifest = {
        "schema": "k78.hero.portraits.v1",
        "source": "local DownloadDatas Texture2D bundles matched to PatchTable UI_IMAGE_PC_* -> IMG_Portrait_PC_* keys",
        "bundle_scan": "bundle_scan.json",
        "bundle_size_filter_bytes": [MIN_BUNDLE_BYTES, MAX_BUNDLE_BYTES],
        "fallback_scan": fallback,
        "output_dir": "static/images/characters/portraits",
        "count": len(entries),
        "missing_roster_codes": sorted(missing),
        "portraits": entries,
    }
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--patchtable", type=Path, default=DEFAULT_PATCH)
    parser.add_argument("--scan", type=Path, default=DEFAULT_SCAN)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--bundle-root", type=Path, default=None,
                        help="DownloadDatas root for the fallback scan (default: derive from bundle_scan.json)")
    args = parser.parse_args()
    manifest = run(args.input, args.patchtable, args.scan, args.out_dir, args.manifest,
                   args.bundle_root)
    print(
        f"Wrote {manifest['count']} portraits to {args.out_dir}; "
        f"missing roster codes: {manifest['missing_roster_codes']}; manifest: {args.manifest}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
