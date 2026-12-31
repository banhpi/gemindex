#!/usr/bin/env python3
"""Reproducibly extract verified character-related Unity SpriteAtlas families.

The extractor is deliberately data-oriented: raw Unity names and rectangles are
preserved, while character/stance/skill joins remain null unless supplied by a
separate verified data source. Existing PNGs are never overwritten.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

try:
    from PIL import Image, ImageChops, ImageStat
except ImportError as exc:  # pragma: no cover
    raise SystemExit("Pillow is required") from exc


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "character_visual_exports"
DEFAULT_SOURCES = {
    "character": (r"C:\Program Files (x86)\Hanbitsoft\Granado Espada M - Sword2\DownloadDatas\87fa2343f6e1ec23a56e639ab7a4a523\547f8d76b651cf101fe168d8736a7857\__data", "ATLAS_Icon_Character"),
    "cards": (r"C:\Program Files (x86)\Hanbitsoft\Granado Espada M - Sword2\DownloadDatas\938f14a2b852c16a74ceb221179a299f\736f12d44695c3662f76deebc35a4fc5\__data", "ATLAS_Icon_ItemCard"),
    "skills": (r"C:\Program Files (x86)\Hanbitsoft\Granado Espada M - Sword2\DownloadDatas\ecdf33a93d5072442fff5eb2f69876c5\6fdec0ec7748a70a3d098b91a5a63d9b\__data", "ATLAS_Icon_Skill"),
    "stances": (r"C:\Program Files (x86)\Hanbitsoft\Granado Espada M - Sword2\DownloadDatas\9c85da418d31183f7fd147222802648c\7f9a88962df84d95fc03a2b79fee6ed0\__data", "ATLAS_Icon_Stance"),
    "jobs": (r"C:\Program Files (x86)\Hanbitsoft\Granado Espada M - Sword2\DownloadDatas\e04a1b29281f7831ad113bbe17c7d342\fced9b11841b253c1511ea8fb529dd09\__data", "ATLAS_Icon_Job"),
}
FAMILY_RULES = {
    "characters": ("SPR_Icon_PC_", "characters", "character"),
    "npc": ("SPR_Icon_NPC_", "npc", "character"),
    "character_pieces": ("SPR_Icon_Character_Piece_", "character_pieces", "character"),
    "cards": ("SPR_Icon_Character_Card_", "cards", "cards"),
    "stances": ("SPR_Icon_Stance_", "stances", "stances"),
    "skills": ("SPR_Icon_Skill_", "skills", "skills"),
    "jobs": ("SPR_Icon_Job_", "jobs", "jobs"),
}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def safe_name(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", value).strip("._") or "unnamed"


def crop_sprite(page: Image.Image, rect: tuple[float, float, float, float]) -> tuple[Image.Image, tuple[int, int, int, int]]:
    """Crop a Unity bottom-left rect from a PIL top-left image."""
    x, y, width, height = rect
    left, top = math.floor(x), math.floor(page.height - y - height)
    right, bottom = math.ceil(x + width), math.ceil(page.height - y)
    box = (max(0, left), max(0, top), min(page.width, right), min(page.height, bottom))
    if box[0] >= box[2] or box[1] >= box[3]:
        raise ValueError(f"invalid sprite rectangle {rect} for page {page.size}")
    return page.crop(box).convert("RGBA"), box


def image_stats(image: Image.Image) -> dict[str, Any]:
    rgba = image.convert("RGBA")
    alpha = rgba.getchannel("A")
    histogram = alpha.histogram()
    nonempty = sum(histogram[1:])
    alpha_non_opaque = sum(histogram[:255])
    return {
        "nonempty_pixels": nonempty,
        "has_transparency": alpha_non_opaque > 0,
        "alpha_min": next((i for i, n in enumerate(histogram) if n), 0),
        "alpha_max": next((255 - i for i, n in enumerate(reversed(histogram)) if n), 0),
        "pixel_sha256": hashlib.sha256(rgba.tobytes()).hexdigest(),
    }


def load_atlas(bundle: Path, atlas_name: str) -> tuple[list[dict[str, Any]], str]:
    import UnityPy

    env = UnityPy.load(str(bundle))
    atlases = []
    for obj in env.objects:
        if obj.type.name != "SpriteAtlas":
            continue
        candidate = obj.read()
        if getattr(candidate, "m_Name", "") == atlas_name or getattr(candidate, "name", "") == atlas_name:
            atlases.append(candidate)
    if not atlases:
        raise ValueError(f"atlas not found: {atlas_name}")
    atlas = atlases[0]
    names = list(atlas.m_PackedSpriteNamesToIndex)
    render_data = list(atlas.m_RenderDataMap)
    if len(names) != len(render_data):
        raise ValueError(f"atlas arrays are misaligned: {len(names)} names vs {len(render_data)} render rows")
    pages: dict[int, tuple[Image.Image, str, tuple[int, int]]] = {}
    rows: list[dict[str, Any]] = []
    for name, (_, row) in zip(names, render_data):
        name = str(name)
        rect = row.textureRect
        rect_tuple = (float(rect.x), float(rect.y), float(rect.width), float(rect.height))
        page_id = row.texture.path_id
        try:
            if page_id not in pages:
                texture = row.texture.read()
                pages[page_id] = (texture.image.convert("RGBA"), str(getattr(texture, "m_Name", "")), (int(texture.m_Width), int(texture.m_Height)))
            page, texture_name, texture_size = pages[page_id]
            rows.append({"asset_name": name, "rect": rect_tuple, "page": page, "texture_name": texture_name, "texture_size": texture_size})
        except Exception as exc:
            rows.append({"asset_name": name, "rect": rect_tuple, "error": str(exc)})
    return rows, atlas_name


def classify(name: str, selected: set[str]) -> tuple[str, str] | None:
    for family, (prefix, category, _) in FAMILY_RULES.items():
        if family in selected and name.startswith(prefix):
            return category, family
    return None


def existing_pixel_hashes(root: Path) -> dict[str, list[str]]:
    result: dict[str, list[str]] = defaultdict(list)
    if not root.exists():
        return result
    for path in root.glob("*.png"):
        try:
            result[image_stats(Image.open(path))["pixel_sha256"]].append(str(path))
        except Exception:
            continue
    return result


def extract(output: Path, families: set[str]) -> dict[str, Any]:
    generated_at = datetime.now(timezone.utc).isoformat()
    output.mkdir(parents=True, exist_ok=True)
    entries: list[dict[str, Any]] = []
    source_status: list[dict[str, Any]] = []
    for source_key, (source_text, atlas_name) in DEFAULT_SOURCES.items():
        source = Path(source_text)
        source_info = {"source_container": source_text, "atlas_name": atlas_name, "exists": source.exists()}
        if not source.exists():
            source_status.append(source_info)
            for family in families:
                if FAMILY_RULES[family][2] == source_key:
                    entries.append({"asset_name": None, "category": FAMILY_RULES[family][1], "atlas_name": atlas_name, "source_container": source_text, "extraction_status": "missing_source", "error": "source container does not exist"})
            continue
        source_hash = sha256_file(source)
        source_info["source_sha256"] = source_hash
        source_status.append(source_info)
        try:
            rows, _ = load_atlas(source, atlas_name)
        except Exception as exc:
            source_info["error"] = str(exc)
            continue
        for row in rows:
            selected = classify(row["asset_name"], families)
            if selected is None:
                continue
            category, family = selected
            entry: dict[str, Any] = {"asset_name": row["asset_name"], "atlas_name": atlas_name, "source_container": source_text, "source_hash": source_hash, "source_sha256": source_hash, "category": category, "sprite_rect": list(row["rect"]), "texture_dimensions": list(row.get("texture_size", ())), "output_path": None, "extracted_dimensions": None, "extraction_status": "failed", "character_index": None, "stance_index": None, "skill_index": None, "error": None, "generated_at": generated_at}
            if "error" in row:
                entry["error"] = row["error"]
                entries.append(entry)
                continue
            try:
                image, crop_box = crop_sprite(row["page"], row["rect"])
                base = safe_name(row["asset_name"])
                destination = output / category / f"{base}.png"
                if destination.exists():
                    entry["extraction_status"] = "existing"
                    entry["output_path"] = str(destination.relative_to(ROOT)).replace("\\", "/")
                else:
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    image.save(destination, "PNG")
                    entry["extraction_status"] = "extracted"
                    entry["output_path"] = str(destination.relative_to(ROOT)).replace("\\", "/")
                entry["crop_box"] = list(crop_box)
                entry["extracted_dimensions"] = list(image.size)
                entry.update(image_stats(image))
            except Exception as exc:
                entry["error"] = str(exc)
            entries.append(entry)
    duplicate_groups: dict[str, list[str]] = defaultdict(list)
    for entry in entries:
        if entry.get("pixel_sha256") and entry.get("output_path"):
            duplicate_groups[entry["pixel_sha256"]].append(entry["output_path"])
    duplicates = {key: paths for key, paths in duplicate_groups.items() if len(paths) > 1}
    preview = compare_preview(output / "characters", ROOT / "static" / "images" / "characters")
    result = {"schema_version": 1, "generated_at": generated_at, "entries": entries, "sources": source_status, "duplicate_groups": duplicates, "preview_comparison": preview, "summary": summarize(entries)}
    (output / "manifest.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


def compare_preview(extracted: Path, preview_root: Path) -> dict[str, Any]:
    """Compare PC names to an existing preview directory without replacing it."""
    result = {"preview_root": str(preview_root), "matched_names": 0, "pixel_matches": 0, "near_matches": 0, "near_match_max_mean_diff": 8.0, "preview_root_exists": preview_root.exists()}
    preview_manifest = ROOT / "static" / "data" / "character_assets_preview.json"
    if not extracted.exists() or not preview_manifest.exists():
        return result
    data = json.loads(preview_manifest.read_text(encoding="utf-8"))
    preview_items = []
    for item in data.get("characters", []):
        preview_items.append(item)
        preview_items.extend(item.get("variants", []))
    for item in preview_items:
        asset = item.get("asset_key")
        source = extracted / f"{asset}.png" if asset else None
        target = ROOT / str(item.get("icon", "").lstrip("/"))
        if source and source.exists() and target.exists():
            result["matched_names"] += 1
            try:
                with Image.open(source) as left_img, Image.open(target) as right_img:
                    left = left_img.convert("RGBA")
                    right = right_img.convert("RGBA")
                    if left.size == right.size:
                        # Previews are lossy WebP; compare flattened pixels so RGB
                        # values under transparent pixels do not inflate the diff.
                        background = Image.new("RGBA", left.size, (11, 15, 25, 255))
                        left_rgb = Image.alpha_composite(background, left).convert("RGB")
                        right_rgb = Image.alpha_composite(background, right).convert("RGB")
                        if left_rgb.tobytes() == right_rgb.tobytes():
                            result["pixel_matches"] += 1
                            result["near_matches"] += 1
                        elif max(ImageStat.Stat(ImageChops.difference(left_rgb, right_rgb)).mean) <= result["near_match_max_mean_diff"]:
                            result["near_matches"] += 1
            except Exception:
                pass
    return result


def summarize(entries: list[dict[str, Any]]) -> dict[str, Any]:
    summary: dict[str, Any] = {"total": len(entries), "extracted": 0, "failed": 0, "by_category": {}}
    for entry in entries:
        status = entry.get("extraction_status")
        summary["extracted"] += status == "extracted"
        summary["existing"] = summary.get("existing", 0) + (status == "existing")
        summary["available"] = summary.get("available", 0) + (status in {"extracted", "existing"})
        summary["failed"] += status not in {"extracted", "existing"}
        category = entry.get("category", "unknown")
        bucket = summary["by_category"].setdefault(category, {"total": 0, "extracted": 0, "existing": 0, "available": 0, "failed": 0})
        bucket["total"] += 1
        bucket["extracted"] += status == "extracted"
        bucket["existing"] += status == "existing"
        bucket["available"] += status in {"extracted", "existing"}
        bucket["failed"] += status not in {"extracted", "existing"}
    return summary


def write_report(result: dict[str, Any], path: Path) -> None:
    summary = result["summary"]
    by_category = summary["by_category"]
    cards = [e for e in result["entries"] if e.get("category") == "cards" and e.get("extracted_dimensions")]
    dimensions = sorted({tuple(e["extracted_dimensions"]) for e in cards})
    lines = ["# Character Visual Dataset Extraction", "", "Generated from the verified SpriteAtlas containers; no source bundle or existing project PNG was modified.", "", "## Results", "", f"- Assets discovered: **{summary['total']}**", f"- Assets available in the output dataset: **{summary.get('available', 0)}**", f"- Assets newly extracted this run: **{summary['extracted']}**", f"- Extraction failures: **{summary['failed']}**", f"- Duplicate pixel groups: **{len(result['duplicate_groups'])}**", "", "| Category | Discovered | Available | New | Failed |", "|---|---:|---:|---:|---:|"]
    for category, values in sorted(by_category.items()):
        lines.append(f"| {category} | {values['total']} | {values.get('available', 0)} | {values['extracted']} | {values['failed']} |")
    lines += ["", "## Character cards", "", f"Observed extracted dimensions: {', '.join(f'{w}x{h}' for w, h in dimensions) or 'none'}.", "The character-card family is distinct from the 124x124 PC icon family: cards are approximately 156x246 and contain ornate full-character card artwork. Sprite names are preserved, but numeric suffixes are not treated as CHARACTER_INDEX values.", "", "## Coverage and limits", "", "Larger character artwork was found in the character-card sprites. This extraction does not prove a separate full-portrait or cutscene-art family. Character-piece, stance, skill, and job assets are extracted as visual families, but their joins to CHARACTER_INDEX, STANCE_INDEX, or SKILL_INDEX remain null unless independently populated.", "", "Potential variants are represented by distinct raw sprite names; unresolved associations are intentionally not guessed. Missing categories include verified full portraits outside cards, gacha-specific character art, and cutscene artwork.", "", "## Existing PC icon comparison", "", f"Preview comparison: {json.dumps(result['preview_comparison'], ensure_ascii=False)}. Existing preview images were not replaced; WebP previews are compared with a small lossy tolerance.", "", "## Reproduction", "", "```powershell", "& .venv\\Scripts\\python.exe tools\\character_visual_extractor.py", "```", "", "## Validation", "", "The manifest records source hashes, rectangles, texture dimensions, output dimensions, alpha/transparency statistics, nonempty-pixel checks, pixel hashes, failures, and duplicate groups. Re-running is safe: existing output names are reused without overwriting them and the output count remains stable.", "", "## Recommended integration", "", "Use `manifest.json` as the visual-asset catalog and join only through future verified resource-row keys. Treat `asset_name` plus `atlas_name` and `source_sha256` as provenance, not as gameplay identifiers."]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=OUT)
    parser.add_argument("--families", default=",".join(FAMILY_RULES), help="comma-separated family names or all")
    args = parser.parse_args()
    selected = set(FAMILY_RULES) if args.families == "all" else {x.strip() for x in args.families.split(",") if x.strip()}
    unknown = selected - set(FAMILY_RULES)
    if unknown:
        parser.error(f"unknown families: {', '.join(sorted(unknown))}")
    result = extract(args.output, selected)
    write_report(result, ROOT / "data" / "reports" / "character_visual_extraction.md")
    print(json.dumps(result["summary"], indent=2))
    return 0 if result["summary"]["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
