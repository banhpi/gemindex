#!/usr/bin/env python3
"""extract_loot_icons.py — batch-decode the monster icon atlas into per-monster PNGs.

Reads the confirmed Granado Espada M icon bundle (a Unity SpriteAtlas with 4 BC7
Texture2D pages, one icon per monster) and cuts out each sprite into a
transparent PNG in the convention the Loot Finder UI already loads:

    boss_icons/<Monster_ID>.png

Monster_ID -> sprite name comes from gem_sprite_map.json["monsters"] (the
validated source of truth: 1,058 monsters -> SPR_Icon_MON_* names).

Reverse-engineered facts that make this work:
  * names / sprites / m_RenderDataMap are three PARALLEL arrays of the same
    length (493) in the same sprite order, so names[i] -> m_RenderDataMap[i].
  * Each SpriteAtlasData has .textureRect (x, y, w, h) and a .texture PPtr to
    one of the BC7 pages.  Deref .texture.read() to get the page image.
  * textureRect is in Unity's bottom-left (UV) origin, so flip Y to crop with
    PIL's top-left origin:  y_top = page_height - rect.y - rect.height
    (Verified: Y-flipped crops match the 15 pre-existing boss_icons pixel-for-
     pixel; un-flipped crops do not.)

Usage:
    python extract_loot_icons.py            # write missing, skip existing
    python extract_loot_icons.py --force    # re-extract everything
    python extract_loot_icons.py --out DIR  # custom output folder
"""
from __future__ import annotations
import argparse, json, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_BUNDLE = (
    r"C:\Program Files (x86)\Hanbitsoft\Granado Espada M - Sword2\DownloadDatas"
    r"\03635d2256b1b9283bef58f2359fde9a\836c989a081980e03ce96dbfeb62e9ef\__data"
)
MAP_PATH = HERE / "gem_sprite_map.json"
OUT_DIR = HERE / "boss_icons"


def build_atlas(bundle: str) -> dict:
    """Load the SpriteAtlas -> {sprite_name: (PIL page image, (x, y, w, h))}."""
    import UnityPy
    env = UnityPy.load(bundle)
    atlas = next(o.read() for o in env.objects if o.type.name == "SpriteAtlas")
    names = list(atlas.m_PackedSpriteNamesToIndex)
    rdm = list(atlas.m_RenderDataMap)                  # list[(key, SpriteAtlasData)]
    # Fail fast if a future update changes the SpriteAtlas layout: the whole
    # pipeline relies on these two arrays being parallel and same-length.
    if len(names) != len(rdm):
        raise ValueError(
            f"SpriteAtlas misalignment: {len(names)} sprite names vs "
            f"{len(rdm)} render-data entries. Re-verify the parallel-array "
            f"assumption for this client update before extracting.")
    # Cache pages by their STABLE PPtr path_id (never id(): its value is reused
    # after garbage collection, which corrupts the sprite->page mapping).
    pages: dict = {}
    mapping: dict = {}
    bad = 0
    for name, (_, rd) in zip(names, rdm):
        tr = rd.textureRect
        key = rd.texture.path_id
        try:
            if key not in pages:
                pages[key] = rd.texture.read().image   # RGBA PIL.Image
            img = pages[key]
        except Exception:   # sprite points at an external/missing page
            bad += 1
            continue
        mapping[name] = (img, (int(tr.x), int(tr.y), int(tr.width), int(tr.height)))
    if bad:
        print(f"[warn] {bad} sprites had unresolvable texture pages and were skipped")
    return mapping


def crop_icon(page, rect: tuple, out: Path) -> None:
    """Flip Unity's bottom-left rect to PIL top-left and save a transparent PNG."""
    x, y, w, h = rect
    pw, ph = page.size
    y_top = ph - y - h                                 # Y flip (UV -> image origin)
    box = (max(0, x), max(0, y_top), min(pw, x + w), min(ph, y_top + h))
    icon = page.crop(box)
    if icon.mode != "RGBA":
        icon = icon.convert("RGBA")
    icon.save(out, "PNG")


def main(argv: list | None = None) -> int:
    ap = argparse.ArgumentParser(description="Extract monster icons from the atlas bundle.")
    ap.add_argument("--bundle", default=DEFAULT_BUNDLE)
    ap.add_argument("--map", type=Path, default=MAP_PATH)
    ap.add_argument("--out", type=Path, default=OUT_DIR)
    ap.add_argument("--force", action="store_true", help="re-extract even if the PNG exists")
    ap.add_argument("--limit", type=int, default=0, help="only process the first N monsters (0 = all)")
    ap.add_argument("--show-miss", action="store_true", help="list monsters left without a PNG")
    ap.add_argument("--report", type=Path, default=HERE / "_icon_report.json")
    args = ap.parse_args(argv)

    if not Path(args.bundle).exists():
        print(f"[error] atlas bundle not found: {args.bundle}", file=sys.stderr); return 2
    if not args.map.exists():
        print(f"[error] sprite map not found: {args.map}", file=sys.stderr); return 2

    monsters = json.loads(args.map.read_text(encoding="utf-8")).get("monsters", {})
    if not monsters:
        print("[error] gem_sprite_map.json has no 'monsters' section", file=sys.stderr); return 2

    print(f"[info] loading atlas: {args.bundle}")
    atlas = build_atlas(args.bundle)
    print(f"[info] atlas sprites: {len(atlas)}")
    args.out.mkdir(parents=True, exist_ok=True)

    written = skipped = missing = 0
    missing_ids: list = []
    done = 0
    for mon_id, spr in monsters.items():
        if args.limit and done >= args.limit:
            break
        done += 1
        out = args.out / f"{mon_id}.png"
        if out.exists() and not args.force:
            skipped += 1; continue
        entry = atlas.get(spr)
        if entry is None:
            missing += 1; missing_ids.append({"id": mon_id, "sprite": spr}); continue
        crop_icon(entry[0], entry[1], out)
        written += 1

    pngs = sum(1 for p in args.out.glob("*.png") if not p.name.startswith("_test"))
    print(f"\n[ok] written={written}  skipped(existing)={skipped}  "
          f"missing(sprite)={missing}  processed={done}/{len(monsters)}")
    print(f"[ok] {args.out.name}/ now holds {pngs} monster icons")
    if missing_ids:
        print(f"  {len(missing_ids)} monsters reference a sprite absent from the atlas:")
        for m in missing_ids[:20]:
            print(f"    {m['id']}  {m['sprite']}")
        if len(missing_ids) > 20:
            print(f"    ... and {len(missing_ids) - 20} more")

    report = {"bundle": args.bundle, "sprite_map": str(args.map), "out_dir": str(args.out),
              "monsters_mapped": len(monsters), "processed": done, "out_dir_pngs": pngs,
              "written": written, "skipped_existing": skipped, "missing_sprite": missing,
              "missing": missing_ids}
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[ok] report -> {args.report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
