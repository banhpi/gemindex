#!/usr/bin/env python3
"""extract_map_images.py — pull the real per-map card art out of the asset cache.

How the map art is actually stored (reverse-engineered):
  The card-worthy map textures are NOT loose named Texture2D objects (their
  .name is empty/guid). They live inside Unity SpriteAtlases, the same
  mechanism as the monster loot icons:
    * an atlas holding 12 sprites  -> the official city cards  (MAP_Image_*)
    * an atlas holding 97 sprites  -> mostly UI decoration; the only usable
      map art in it is SPR_Deco_Cityof{Coimbra,Auch,Reboldoeux}
  The per-zone loading/zone art (IMG_Loading_MAP_* / IMG_Map_Zone_*) is keyed
  in the Addressables catalog and is NOT present in any atlas, so it is out of
  scope here (see PROGRESS.md -> "Map art: the remaining zone maps").

Strategy: scan every `__data` bundle for SpriteAtlas objects, read each atlas'
packed sprite names + render data (two parallel arrays, same as
extract_loot_icons.build_atlas), crop the wanted sprites (Y-flip, PIL top-left
origin) and save them as small WebP under static/images/maps/. A
_map_manifest.json maps asset name -> file / family / base-zone so
build_loot_finder_data.py can join them onto the 63 maps.

Safety / idempotency (safe to run on every patch update):
  * filenames derive from the *asset name* slug (e.g. map_image_coimbracity),
    never 1.webp..10.webp, so it can NEVER clobber your hand-shot screenshots;
  * an existing file is only overwritten with --force;
  * assets already in the manifest are skipped on re-run (resumable);
  * bundles that fail to load are logged and skipped, never fatal.

Usage:
    python extract_map_images.py                # extract missing, skip existing
    python extract_map_images.py --force        # re-extract everything
    python extract_map_images.py --dry-run      # list what would be written
    python extract_map_images.py --limit 200    # scan at most 200 bundles
"""
from __future__ import annotations
import argparse, json, os, re, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT_DIR = HERE / "static" / "images" / "maps"
MANIFEST = OUT_DIR / "_map_manifest.json"
LOOT_JSON = HERE / "data" / "gem_loot_finder.json"

DEFAULT_ROOTS = [
    r"C:\Program Files (x86)\Hanbitsoft\Granado Espada M - Sword2\DownloadDatas",
]

# family tag -> asset-name prefix. Order here IS the display priority (city first).
FAMILIES: list[tuple[str, str]] = [
    ("city", "MAP_Image_"),
    ("deco", "SPR_Deco_Cityof"),
]


def family_of(name: str):
    for tag, prefix in FAMILIES:
        if name.startswith(prefix):
            return tag, prefix
    return None, None


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def zone_token(name: str, prefix: str) -> str:
    """Reduce an asset name to its BASE region token for matching.

    MAP_Image_CoimbraCity_01 -> coimbracity -> coimbra
    SPR_Deco_CityofAuch      -> auch
    Dropping the trailing 'city' lets one city card cover the whole region
    (COIMBRA FIELD / BATTLE / CITY ...) via startswith in the join.
    """
    z = name[len(prefix):]
    z = re.sub(r"_\d{1,3}[A-Za-z]{0,2}$", "", z)   # drop a trailing _01 / _018
    z = norm(z)
    if z.endswith("city") and len(z) > 4:
        z = z[:-4]
    return z


def slugify(name: str) -> str:
    """Stable, unique, filesystem-safe slug (guaranteed != 1.webp..10.webp)."""
    return re.sub(r"[^a-z0-9]+", "_", (name or "").lower()).strip("_")


def find_data_files(roots: list[str]) -> list[Path]:
    found: list[Path] = []
    for root in roots:
        rp = Path(root)
        if not rp.exists():
            continue
        for dirpath, _dirs, files in os.walk(rp):
            if "__data" in files:
                found.append(Path(dirpath) / "__data")
    seen, uniq = set(), []
    for p in found:
        try:
            rp = p.resolve()
        except OSError:
            continue
        if rp not in seen:
            seen.add(rp)
            uniq.append(p)
    return uniq


def atlas_sprites(atlas):
    """Yield (name, PIL page image, (x, y, w, h)) for every sprite in an atlas.

    Mirrors extract_loot_icons.build_atlas: m_PackedSpriteNamesToIndex and
    m_RenderDataMap are parallel arrays of the same length (same sprite order).
    Pages are cached by the STABLE PPtr path_id (never id(), whose value is
    reused after GC and would corrupt the sprite->page mapping).
    """
    names = list(atlas.m_PackedSpriteNamesToIndex)
    rdm = list(atlas.m_RenderDataMap)
    if len(names) != len(rdm):
        raise ValueError(
            f"SpriteAtlas misalignment: {len(names)} sprite names vs "
            f"{len(rdm)} render-data entries (client update? re-verify).")
    pages: dict = {}
    for name, (_, rd) in zip(names, rdm):
        try:
            key = rd.texture.path_id
            if key not in pages:
                pages[key] = rd.texture.read().image    # RGBA PIL.Image
            img = pages[key]
        except Exception:                              # external/missing page
            continue
        tr = rd.textureRect
        yield name, img, (int(tr.x), int(tr.y), int(tr.width), int(tr.height))


def crop_sprite(page, rect):
    """Flip Unity's bottom-left rect to PIL's top-left origin and crop."""
    x, y, w, h = rect
    pw, ph = page.size
    y_top = ph - y - h
    box = (max(0, x), max(0, y_top), min(pw, x + w), min(ph, y_top + h))
    return page.crop(box)


def save_thumb(img, out_path: Path, max_dim: int) -> tuple[int, int]:
    """Downscale to max_dim on the long edge and save as WebP (RGB if opaque)."""
    from PIL import Image
    img = img.convert("RGBA")
    w, h = img.size
    scale = min(1.0, max_dim / max(w, h))
    if scale < 1.0:
        img = img.resize((max(1, int(w * scale)), max(1, int(h * scale))), Image.LANCZOS)
    if img.mode == "RGBA" and img.getchannel("A").getextrema()[0] == 255:
        img = img.convert("RGB")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, "WEBP", quality=82, method=4)
    return img.size


def load_manifest() -> dict:
    if MANIFEST.exists():
        try:
            return json.loads(MANIFEST.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def coverage_report(manifest: dict) -> None:
    """Join against the built data set and report which maps got real art."""
    if not LOOT_JSON.exists():
        return
    try:
        maps = json.loads(LOOT_JSON.read_text(encoding="utf-8")).get("maps", [])
    except Exception:
        return
    if not maps:
        return
    by_family: dict[str, list] = {tag: [] for tag, _ in FAMILIES}
    for _asset, v in manifest.items():
        by_family.setdefault(v.get("family", ""), []).append(v)

    def best(zone: str):
        z = norm(zone)
        if not z:
            return None
        for tag, _ in FAMILIES:                       # city -> deco
            if any(v.get("zone") and (z == v["zone"] or z.startswith(v["zone"]))
                   for v in by_family.get(tag, [])):
                return tag
        return None

    matched = miss = 0
    miss_list = []
    for mp in maps:
        zone = (mp.get("world_key") or "").split("WORLD_", 1)[-1]
        if best(zone):
            matched += 1
        else:
            miss += 1
            miss_list.append(mp.get("name_en") or zone or "?")
    print(f"[coverage] {matched}/{len(maps)} maps have a real map image "
          f"({'/'.join(t for t, _ in FAMILIES)}); {miss} fall back to screenshot/placeholder")
    if miss_list:
        print("  without extracted art: " + ", ".join(sorted(miss_list)[:24]))
        if len(miss_list) > 24:
            print(f"  ... and {len(miss_list) - 24} more")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Extract per-map card art from the asset cache.")
    ap.add_argument("--roots", nargs="*", default=DEFAULT_ROOTS, help="cache roots to scan")
    ap.add_argument("--out", type=Path, default=OUT_DIR, help="output folder (default static/images/maps)")
    ap.add_argument("--max-dim", type=int, default=768, help="max long-edge px (default 768)")
    ap.add_argument("--limit", type=int, default=0, help="scan at most N bundles (0=all)")
    ap.add_argument("--families", default="city,deco", help="comma list to restrict families")
    ap.add_argument("--force", action="store_true", help="overwrite existing files / re-extract")
    ap.add_argument("--dry-run", action="store_true", help="list what would be written, write nothing")
    ap.add_argument("--no-coverage", action="store_true", help="skip the map-coverage report")
    args = ap.parse_args(argv)

    want = {f.strip() for f in args.families.split(",") if f.strip()}
    try:
        import UnityPy  # noqa: F401
    except Exception as e:
        print(f"[error] missing dependency: {e}", file=sys.stderr)
        return 2

    files = find_data_files(args.roots)
    if args.limit:
        files = files[:args.limit]
    print(f"[info] scanning {len(files)} `__data` bundles for SpriteAtlases (families: {sorted(want)})")
    print(f"[info] output -> {args.out}")

    manifest = {} if args.force else load_manifest()
    already = set(manifest)

    written = skipped_exist = skipped_manifest = load_fail = scanned = atlas_count = 0
    t0 = time.time()
    last = 0.0

    for bp in files:
        try:
            env = UnityPy.load(str(bp))
        except Exception:
            load_fail += 1
            continue
        scanned += 1
        for o in env.objects:
            if o.type.name != "SpriteAtlas":
                continue
            try:
                atlas = o.read()
                sprites = list(atlas_sprites(atlas))
            except Exception:
                continue
            if not sprites:
                continue
            atlas_count += 1
            for name, page, rect in sprites:
                fam, prefix = family_of(name)
                if fam is None or fam not in want:
                    continue
                img = crop_sprite(page, rect)
                if img.size[0] < 16 or img.size[1] < 16:
                    continue
                slug = slugify(name)
                out_path = args.out / (slug + ".webp")
                if name in already and not args.force:
                    skipped_manifest += 1
                    continue
                if out_path.exists() and not args.force:
                    if not args.dry_run:
                        manifest[name] = {"file": out_path.name, "family": fam,
                                          "zone": zone_token(name, prefix), "source": str(bp)}
                    skipped_exist += 1
                    continue
                if args.dry_run:
                    print(f"  [dry] {name}  ({img.size[0]}x{img.size[1]}) -> {out_path.name}")
                    continue
                try:
                    dims = save_thumb(img, out_path, args.max_dim)
                except Exception as e:
                    print(f"  [warn] failed to save {name}: {e}", file=sys.stderr)
                    continue
                manifest[name] = {"file": out_path.name, "family": fam,
                                  "zone": zone_token(name, prefix), "dims": list(dims),
                                  "source": str(bp)}
                written += 1
        if time.time() - last > 15:
            last = time.time()
            print(f"  ... scanned {scanned}/{len(files)} bundles, atlases={atlas_count}, "
                  f"{written} new ({time.time() - t0:.0f}s)")

    if not args.dry_run:
        args.out.mkdir(parents=True, exist_ok=True)
        (args.out / "_map_manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n[ok] scanned={scanned} (load_fail={load_fail}) atlases={atlas_count} "
          f"written={written} skipped(manifest)={skipped_manifest} skipped(file)={skipped_exist}")
    print(f"[ok] manifest now holds {len(manifest)} map assets")
    if not args.dry_run and not args.no_coverage:
        print()
        coverage_report(manifest)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
