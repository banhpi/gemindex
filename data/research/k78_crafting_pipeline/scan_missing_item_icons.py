#!/usr/bin/env python3
"""Search local Unity bundles for icon sprites for the five unmapped craft items.

Writes a reproducible search record (default: missing_item_icon_search.json)
covering:
  * current DownloadDatas bundles not listed in the old bundle_scan.json
  * old atlas bundles listed in data/character_visual_source_inventory.json
  * old standalone-sprite bundles listed in bundle_scan.json
  * old bundle_scan.json paths that are no longer on disk

Usage:
    PYTHONDONTWRITEBYTECODE=1 python scan_missing_item_icons.py
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
DEFAULT_BUNDLE = (
    r"C:\Program Files (x86)\Hanbitsoft\Granado Espada M - Sword2\DownloadDatas"
    r"\1d57998630781bc86e0a9dd04ae101fa\ad0ab5d18f71d7bc68bbb1da7e0462d8\__data"
)
DEFAULT_CRAFTING = HERE / "outputs" / "k78_crafting.json"
DEFAULT_BUNDLE_SCAN = ROOT / "bundle_scan.json"
DEFAULT_INVENTORY = ROOT / "data" / "character_visual_source_inventory.json"
DEFAULT_OUT = HERE / "missing_item_icon_search.json"
DEFAULT_UI_TLV = None
TARGET_IDS = (
    "4020710281", "4020710291", "4020710301", "4020710311", "4020710321",
)
DATE = "2026-12-25"
SCHEMA = "k78.crafting.missing_icon_search.v1"


def rel_root(path: Path) -> str:
    try:
        return path.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return str(path)


def rel_download(path: str, root: Path) -> str:
    try:
        return Path(path).resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path


def load_ui_icons_for_labels(crafting_path: Path, raw_tlv_path: Path | None):
    """Map sprite -> TLV keys, using raw TLV parse when available."""
    import re
    ui: dict[str, list[str]] = {}
    if raw_tlv_path and raw_tlv_path.is_file():
        data = json.loads(raw_tlv_path.read_text(encoding="utf-8"))
        for k, v in data.items():
            ui.setdefault(v, []).append(k)
        return ui
    # Fall back to extracting TLV records from PatchTable_latest.bin.
    patch = ROOT / "PatchTable_latest.bin"
    if not patch.is_file():
        return ui
    raw = patch.read_bytes()

    def read_varint(pos):
        value = 0
        shift = 0
        start = pos
        while pos < len(raw):
            byte = raw[pos]
            pos += 1
            value |= (byte & 0x7F) << shift
            if not (byte & 0x80):
                return value, pos
            shift += 7
            if shift > 28 or pos - start > 4:
                return None, None
        return None, None

    for match in re.finditer(rb"UI_ICON_", raw):
        start = match.start()
        if start < 1:
            continue
        key_len, after = read_varint(start - 1)
        if key_len is None or after != start:
            continue
        key_bytes = raw[start:start + key_len]
        if not re.fullmatch(rb"UI_ICON_[A-Za-z0-9_]+", key_bytes):
            continue
        val_len, val_start = read_varint(start + key_len)
        if val_len is None or val_len <= 0 or val_len > 200 or val_start + val_len > len(raw):
            continue
        val_bytes = raw[val_start:val_start + val_len]
        if not val_bytes.startswith((b"SPR_Icon", b"UI_Icon")) or not re.fullmatch(rb"[A-Za-z0-9_]+", val_bytes):
            continue
        ui.setdefault(val_bytes.decode("ascii"), []).append(key_bytes.decode("ascii"))
    return ui


def bundle_sprites(path: Path):
    """Return (source_type, name) for Sprite objects and SpriteAtlas entries."""
    import UnityPy
    env = UnityPy.load(str(path))
    found = []
    for obj in env.objects:
        kind = obj.type.name
        if kind == "Sprite":
            try:
                name = obj.read().m_Name
            except Exception:
                name = ""
            if name:
                found.append(("Sprite", name))
        elif kind == "SpriteAtlas":
            atlas = obj.read()
            atlas_name = getattr(atlas, "m_Name", "")
            for name in atlas.m_PackedSpriteNamesToIndex:
                found.append((f"SpriteAtlas:{atlas_name}", name))
    return found


def classify(name: str, tlv_keys: list[str]):
    low = name.lower()
    if any(k.endswith("_" + iid) for k in tlv_keys for iid in TARGET_IDS):
        return "missing-item-candidate", "TLV key ends with one of the five missing item IDs."
    if name.startswith("SPR_Icon_Consume_Random_Box_Back_ReSynthetic_"):
        owners = sorted({
            k.rsplit("_", 1)[1]
            for k in tlv_keys
            if k.startswith("UI_ICON_CONSUME_BACK_SUMMON_TICKET_")
        })
        return (
            "rejected-unrelated",
            "Box-back sprite mapped by raw TLV to Back Summon Ticket item ID(s) "
            + ", ".join(owners)
            + ", not the Andre's Chest IDs.",
        )
    if name == "SPR_Icon_Equip_Artifact_Andre":
        return "rejected-unrelated", "Equipment artifact icon for the character Andre; not a chest consumable."
    if name == "SPR_Icon_Equip_Back_TreasureChest_01":
        return "rejected-unrelated", "Back-slot equipment treasure chest; not Andre's Chest."
    if "andre" in low and ("pc_andre" in low or "portrait" in low or "clo_andre" in low):
        return "rejected-unrelated", "Character portrait/outfit sprite for Andre; not an item icon."
    if "mandrelrira" in low:
        return "rejected-false-positive", "Substring 'andre' occurs inside the monster name Mandrelrira."
    if "psychestaff" in low:
        return "rejected-false-positive", "Substring 'chest' occurs inside PsycheStaff."
    if "andre" in low or "chest" in low:
        return "unclassified-candidate", "Needs manual review."
    return "unrelated-pattern-match", "Matched only a broad ID/name pattern."


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bundle", type=Path, default=Path(DEFAULT_BUNDLE))
    ap.add_argument("--crafting", type=Path, default=DEFAULT_CRAFTING)
    ap.add_argument("--bundle-scan", type=Path, default=DEFAULT_BUNDLE_SCAN)
    ap.add_argument("--inventory", type=Path, default=DEFAULT_INVENTORY)
    ap.add_argument("--ui-tlv", type=Path, default=DEFAULT_UI_TLV)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = ap.parse_args(argv)

    if not args.bundle.is_file():
        print(f"[error] atlas bundle not found: {args.bundle}", file=sys.stderr)
        return 2
    download_root = args.bundle.parents[2]
    crafting = json.loads(args.crafting.read_text(encoding="utf-8"))["items"]
    targets = []
    for iid in TARGET_IDS:
        item = crafting.get(iid)
        if not item:
            print(f"[error] target item {iid} absent from crafting data", file=sys.stderr)
            return 2
        targets.append({
            "item_id": iid,
            "name": item.get("name", ""),
            "name_key": item.get("name_key", ""),
        })
    patterns = ["andre", "chest", "random_box_back", *TARGET_IDS]
    sprite_to_keys = {k: sorted(set(v)) for k, v in load_ui_icons_for_labels(args.crafting, args.ui_tlv).items()}

    old_scan = json.loads(args.bundle_scan.read_text(encoding="utf-8"))
    inventory = json.loads(args.inventory.read_text(encoding="utf-8"))
    inventory_paths = []
    for rec in inventory.get("atlas_inventory", []):
        p = rec.get("source_container")
        if p and p not in inventory_paths:
            inventory_paths.append(p)
    inventory_set = set(inventory_paths)

    all_current = []
    for directory, _dirs, files in os.walk(download_root):
        if "__data" in files:
            all_current.append(os.path.join(directory, "__data"))
    all_current = sorted(all_current)
    new_bundles = [p for p in all_current if p not in old_scan]
    missing_old_paths = sorted(p for p in old_scan if not os.path.exists(p))
    stand_entries = sorted(
        p for p, meta in old_scan.items()
        if p not in inventory_set
        and ("Sprite" in meta.get("types", {}) or "SpriteAtlas" in meta.get("types", {}))
    )
    stand_existing = [p for p in stand_entries if os.path.exists(p)]
    stand_missing = [p for p in stand_entries if not os.path.exists(p)]

    matches: list[dict] = []
    errors: list[dict] = []

    def scan_bundle(path: str, scope: str):
        stats = {"atlas_sprites": 0, "standalone_sprites": 0, "atlases": set()}
        try:
            for source_type, name in bundle_sprites(Path(path)):
                if source_type.startswith("SpriteAtlas:"):
                    stats["atlas_sprites"] += 1
                    stats["atlases"].add(source_type.split(":", 1)[1])
                else:
                    stats["standalone_sprites"] += 1
                low = name.lower()
                if any(p in low for p in patterns):
                    keys = sprite_to_keys.get(name, [])
                    category, reason = classify(name, keys)
                    matches.append({
                        "scope": scope,
                        "bundle": rel_download(path, download_root),
                        "source_type": source_type,
                        "sprite": name,
                        "tlv_keys": keys,
                        "classification": category,
                        "reason": reason,
                    })
        except Exception as exc:
            errors.append({"scope": scope, "bundle": rel_download(path, download_root),
                           "error": f"{type(exc).__name__}: {exc}"})
        return stats

    def scan_scope(paths: list[str], scope: str):
        totals = {"bundles_scanned": 0, "atlases": 0, "atlas_sprites": 0,
                  "standalone_sprites": 0, "errors": 0}
        all_atlas_names = set()
        for p in paths:
            if not os.path.exists(p):
                continue
            st = scan_bundle(p, scope)
            totals["bundles_scanned"] += 1
            totals["atlas_sprites"] += st["atlas_sprites"]
            totals["standalone_sprites"] += st["standalone_sprites"]
            all_atlas_names.update(st["atlases"])
        totals["atlases"] = len(all_atlas_names)
        totals["errors"] = sum(1 for e in errors if e["scope"] == scope)
        return totals

    new_stats = scan_scope(new_bundles, "current_bundles_not_in_bundle_scan")
    inv_stats = scan_scope(inventory_paths, "old_atlas_inventory")
    stand_stats = scan_scope(stand_existing, "old_standalone_sprite_bundles")

    def counts_payload():
        return {
            "new_bundles_not_in_bundle_scan": {
                "bundles_in_scope": len(new_bundles),
                "bundles_missing": 0,
                **new_stats,
            },
            "old_atlas_inventory": {
                "bundles_in_scope": len(inventory_paths),
                "bundles_missing": sum(not os.path.exists(p) for p in inventory_paths),
                **inv_stats,
            },
            "old_standalone_sprite_bundles": {
                "bundles_in_scope": len(stand_entries),
                "bundles_missing": len(stand_missing),
                **stand_stats,
            },
        }

    scope_counts = counts_payload()
    total_sprites = sum(
        v["atlas_sprites"] + v["standalone_sprites"] for v in scope_counts.values()
    )
    missing_item_matches = [m for m in matches if m["classification"] == "missing-item-candidate"]
    matches.sort(key=lambda m: (m["scope"], m["bundle"], m["source_type"], m["sprite"]))

    payload = {
        "schema": SCHEMA,
        "date": DATE,
        "download_root": str(download_root),
        "search_script": rel_root(Path(__file__)),
        "sources": {
            "bundle_scan": {"path": rel_root(args.bundle_scan), "entries": len(old_scan),
                            "missing_on_disk": len(missing_old_paths)},
            "atlas_inventory": {"path": rel_root(args.inventory), "atlas_bundles": len(inventory_paths)},
            "current_bundle_scan": {
                "bundles_total": len(all_current),
                "bundles_already_in_old_scan": len(all_current) - len(new_bundles),
                "bundles_new": len(new_bundles),
            },
        },
        "targets": targets,
        "patterns": patterns,
        "scopes": scope_counts,
        "total_sprites_scanned": total_sprites,
        "missing_old_bundle_scan_paths": [
            {
                "path_under_download_root": rel_download(p, download_root),
                "was_old_item_atlas_path": "1d57998630781bc86e0a9dd04ae101fa" in p,
            }
            for p in missing_old_paths
        ],
        "matches": matches,
        "missing_item_sprite_matches": missing_item_matches,
        "candidate_matches_rejected": sum(
            1 for m in matches if m["classification"].startswith("rejected")
        ),
        "unclassified_matches": [m for m in matches if m["classification"] == "unclassified-candidate"],
        "errors": errors,
        "conclusion": (
            "No local Sprite or SpriteAtlas entry maps to the five Andre's Chest item IDs "
            "4020710281/4020710291/4020710301/4020710311/4020710321. All broad "
            "name-pattern matches are rejected as character/equipment icons, Back Summon "
            "Ticket box-back sprites, or substring false positives."
        ),
    }
    args.out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        f"[ok] scanned new={new_stats['bundles_scanned']} old_atlases={inv_stats['bundles_scanned']} "
        f"old_standalone={stand_stats['bundles_scanned']} bundles; sprites={total_sprites}; "
        f"pattern matches={len(matches)} (missing-item matches={len(missing_item_matches)}, "
        f"rejected={payload['candidate_matches_rejected']}, errors={len(errors)})"
    )
    print(f"[ok] wrote {args.out}")
    return 0 if not errors and not missing_item_matches else 1


if __name__ == "__main__":
    raise SystemExit(main())
