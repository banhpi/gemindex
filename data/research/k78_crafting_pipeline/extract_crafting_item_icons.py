#!/usr/bin/env python3
"""Extract local item-atlas icons for the K78 crafting item list.

Reads the 366 craft-referenced item IDs from outputs/k78_crafting.json, maps
them to sprites in the local ATLAS_Icon_Item SpriteAtlas bundle using
UI_ICON_* records read directly from PatchTable_latest.bin, and writes only
missing PNGs into loot_icons/items/<item_id>.png.

Mapping evidence and validation results are written to
crafting_item_icons.json. Existing craft icons are validated pixel-for-pixel
against the current atlas before any file is written; existing files are never
overwritten.

Usage:
    PYTHONDONTWRITEBYTECODE=1 python scan_missing_item_icons.py
    PYTHONDONTWRITEBYTECODE=1 python extract_crafting_item_icons.py
    PYTHONDONTWRITEBYTECODE=1 python extract_crafting_item_icons.py --dry-run
    PYTHONDONTWRITEBYTECODE=1 python extract_crafting_item_icons.py --check
    PYTHONDONTWRITEBYTECODE=1 python extract_crafting_item_icons.py --refresh-evidence
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
DEFAULT_PATCH = ROOT / "PatchTable_latest.bin"
DEFAULT_CRAFTING = HERE / "outputs" / "k78_crafting.json"
DEFAULT_EVIDENCE = HERE / "crafting_item_icons.json"
DEFAULT_SCAN = HERE / "missing_item_icon_search.json"
DEFAULT_SCAN_SCRIPT = HERE / "scan_missing_item_icons.py"
DEFAULT_OUT_DIR = ROOT / "loot_icons" / "items"
DEFAULT_BUNDLE = (
    r"C:\Program Files (x86)\Hanbitsoft\Granado Espada M - Sword2\DownloadDatas"
    r"\1d57998630781bc86e0a9dd04ae101fa\ad0ab5d18f71d7bc68bbb1da7e0462d8\__data"
)
REFERENCE_PATCH_SHA256 = "5d89803dce33eafcf2c79f2e6d7e3dfb94463b1336c2e3f141aabb0661589907"
EXPECTED_ATLAS_NAME = "ATLAS_Icon_Item"
EXPECTED_ATLAS_SPRITES = 8165
EVIDENCE_SCHEMA = "k78.crafting.item_icons.v1"
SEARCH_SCHEMA = "k78.crafting.missing_icon_search.v1"
DATE = "2026-12-25"
NOT_IN_ATLAS_REASON = (
    "No UI_ICON_* TLV record matches the item name key or item ID, and "
    "ATLAS_Icon_Item has no Andre's Chest sprite. A local bundle scan "
    "(missing_item_icon_search.json) also found no sprite for this item ID."
)
SEARCH_PATTERNS = ("andre", "chest", "random_box_back")

# Candidate key suffix aliases backed by local TLV / atlas evidence.
EXPLICIT_NAME_ALIASES = {
    "ETC_MATERIAL_PIECE_OF_ANCIENT": {
        "candidate": "ETC_MATERIAL_RELIC_PIECE_OF_ANCIENT",
        "rule": "TLV key spelling adds RELIC_; raw key UI_ICON_ETC_MATERIAL_RELIC_PIECE_OF_ANCIENT -> SPR_Icon_Etc_Material_Relic_Piece_Of_Ancient; existing 4070130004.png is pixel-identical.",
    },
    "RESO_ENCHANT_STONE_4050410001": {
        "candidate": "RESOURCE_ENCHANT_STONE",
        "rule": "Raw TLV key UI_ICON_RESOURCE_ENCHANT_STONE -> SPR_Icon_Resource_Enchant_Chip01; existing 4050710001.png is pixel-identical.",
    },
    "RESO_ENCHANT_STONE_4050410002": {
        "candidate": "RESOURCE_ENCHANT_STONE2",
        "rule": "Raw TLV key UI_ICON_RESOURCE_ENCHANT_STONE2 -> SPR_Icon_Resource_Enchant_Chip02; existing 4050710002.png is pixel-identical.",
    },
}

# Two guild-recipe outputs have no ID-keyed icon record; the only matching
# local TLV raid-ticket icons are inferred from type/category/locale semantics.
SEMANTIC_ITEM_ALIASES = {
    "4050911001": {
        "ui_key": "UI_ICON_RESOURCE_RAID_TICKET_GUILD_RAID_OPEN",
        "reason": (
            "INCLUDED AS INFERRED SEMANTIC MATCH (no direct name-key/ID TLV record): "
            "Category Raid Ticket; localized TLV names call it a Faction Dungeon "
            "Opening Ticket (es: 'Pase de apertura de mazmorra de gremio', pt: "
            "'Passe de Abertura da Masmorra da Guilda', i.e. guild dungeon opening "
            "pass) and the item description says 'Used to open Faction Dungeon.' "
            "The only local non-ID raid-ticket-open UI icon is "
            "UI_ICON_RESOURCE_RAID_TICKET_GUILD_RAID_OPEN -> "
            "SPR_Icon_Resource_Raid_Ticket_Guild_Raid_Open."
        ),
    },
    "4051811001": {
        "ui_key": "UI_ICON_RESOURCE_RAID_TICKET_GUILD_ANTAGONISTIC_PROCLAMATION",
        "reason": (
            "INCLUDED AS INFERRED SEMANTIC MATCH (no direct name-key/ID TLV record): "
            "Category is Antagonistic Proclamation Ticket; localized TLV names use "
            "'Declare Hostility Ticket' / hostility declaration and the item "
            "description says 'Used during a declaration of hostilities.' The local "
            "UI key UI_ICON_RESOURCE_RAID_TICKET_GUILD_ANTAGONISTIC_PROCLAMATION -> "
            "SPR_Icon_Resource_Raid_Ticket_Guild_Antagonistic_Proclamation matches "
            "this item type."
        ),
    },
}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def rel_or_abs(path: Path) -> str:
    try:
        return path.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return str(path)


def read_varint(raw: bytes, pos: int):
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


def parse_ui_icon_tlv(raw: bytes):
    """Read UI_ICON_* -> sprite TLV records directly from PatchTable_latest.bin.

    Each record is [key_length varint][UI_ICON_*][value_length varint][sprite].
    """
    icons: dict[str, str] = {}
    offsets: list[int] = []
    for match in re.finditer(rb"UI_ICON_", raw):
        start = match.start()
        if start < 1:
            continue
        key_len, after_len = read_varint(raw, start - 1)
        if key_len is None or after_len != start:
            continue
        key_bytes = raw[start:start + key_len]
        if not re.fullmatch(rb"UI_ICON_[A-Za-z0-9_]+", key_bytes):
            continue
        val_len, val_start = read_varint(raw, start + key_len)
        if val_len is None or val_len <= 0 or val_len > 200 or val_start + val_len > len(raw):
            continue
        val_bytes = raw[val_start:val_start + val_len]
        if not val_bytes.startswith((b"SPR_Icon", b"UI_Icon")):
            continue
        if not re.fullmatch(rb"[A-Za-z0-9_]+", val_bytes):
            continue
        key = key_bytes.decode("ascii")
        val = val_bytes.decode("ascii")
        if key in icons and icons[key] != val:
            raise ValueError(f"conflicting UI_ICON TLV entries for {key}")
        if key not in icons:
            icons[key] = val
            offsets.append(start)
    stats = {
        "records": len(icons),
        "offset_min": min(offsets) if offsets else None,
        "offset_max": max(offsets) if offsets else None,
    }
    return icons, stats


def build_atlas(bundle: Path):
    """Load the item SpriteAtlas -> {sprite_name: (page, rect, path_id)}."""
    import UnityPy
    env = UnityPy.load(str(bundle))
    atlases = [o.read() for o in env.objects if o.type.name == "SpriteAtlas"]
    if len(atlases) != 1:
        raise ValueError(f"expected 1 SpriteAtlas in bundle, got {len(atlases)}")
    atlas = atlases[0]
    atlas_name = getattr(atlas, "m_Name", "") or ""
    if atlas_name != EXPECTED_ATLAS_NAME:
        raise ValueError(f"unexpected atlas name {atlas_name!r}")
    names = list(atlas.m_PackedSpriteNamesToIndex)
    render_data = list(atlas.m_RenderDataMap)
    if len(names) != len(render_data):
        raise ValueError(f"SpriteAtlas misalignment: {len(names)} vs {len(render_data)}")
    if len(names) != EXPECTED_ATLAS_SPRITES:
        raise ValueError(f"expected {EXPECTED_ATLAS_SPRITES} sprites, got {len(names)}")
    pages: dict[int, object] = {}
    mapping: dict[str, tuple] = {}
    for name, (_, rd) in zip(names, render_data):
        tr = rd.textureRect
        path_id = rd.texture.path_id
        if path_id not in pages:
            pages[path_id] = rd.texture.read().image
        mapping[name] = (
            pages[path_id],
            (int(tr.x), int(tr.y), int(tr.width), int(tr.height)),
            int(path_id),
        )
    return mapping, {
        "name": atlas_name,
        "sprites": len(names),
        "pages_referenced": len(pages),
    }


def crop_sprite(entry):
    page, (x, y, w, h), _ = entry
    pw, ph = page.size
    if x < 0 or y < 0 or w <= 0 or h <= 0 or x + w > pw or y + h > ph:
        raise ValueError(f"sprite rect out of page bounds: {(x, y, w, h)} page {page.size}")
    y_top = ph - y - h  # Unity UV bottom-left -> PIL top-left
    icon = page.crop((x, y_top, x + w, y_top + h))
    if icon.mode != "RGBA":
        icon = icon.convert("RGBA")
    return icon


def encode_png(icon) -> bytes:
    buf = io.BytesIO()
    icon.save(buf, "PNG")
    return buf.getvalue()


def pixels_equal(a, b) -> bool:
    return a.size == b.size and a.tobytes() == b.tobytes()


def file_pixels(path: Path):
    from PIL import Image
    with Image.open(path) as img:
        return img.convert("RGBA").copy()


def candidate_suffixes(name_key: str):
    """Yield (candidate_suffix, method, alias_rule) for a name key."""
    if not name_key.startswith("ITEM_NAME_"):
        return
    suffix = name_key[len("ITEM_NAME_"):]
    entries = [(suffix, "name-key-exact", None)]
    normalized_cons = suffix.replace("CONS_RANDOM_BOX", "CONSUME_RANDOM_BOX").replace("CONS_", "CONSUME_")
    if normalized_cons != suffix:
        entries.append((
            normalized_cons, "name-key-alias",
            "CONS_/CONS_RANDOM_BOX prefix normalized to CONSUME_/CONSUME_RANDOM_BOX to match the raw TLV UI_ICON key.",
        ))
    normalized_reso = suffix.replace("RESO_", "RESOURCE_")
    if normalized_reso != suffix:
        entries.append((
            normalized_reso, "name-key-alias",
            "RESO_ prefix normalized to RESOURCE_ to match the raw TLV UI_ICON key.",
        ))
    if suffix.startswith("ETC_MATERIAL_SILK_"):
        n = suffix.rsplit("_", 1)[1]
        entries.append((
            "ETC_MATERIAL_SKIL_" + n, "name-key-alias",
            f"Raw TLV key typo SKIL_ maps to SPR_Icon_Etc_Material_Silk_Piece_{n}; existing bound icon is pixel-identical.",
        ))
    alias = EXPLICIT_NAME_ALIASES.get(suffix)
    if alias:
        entries.append((alias["candidate"], "name-key-alias", alias["rule"]))
    seen: set[str] = set()
    for entry in entries:
        if entry[0] in seen:
            continue
        seen.add(entry[0])
        yield entry


def resolve_item(item: dict, items: dict, ui_icons: dict, depth: int = 0):
    name_key = item.get("name_key") or ""
    for candidate, method, rule in candidate_suffixes(name_key):
        ui_key = "UI_ICON_" + candidate
        if ui_key in ui_icons:
            out = {
                "mapping_method": method,
                "evidence_strength": "direct",
                "tlv_key": ui_key,
                "sprite": ui_icons[ui_key],
            }
            if rule:
                out["alias_rule"] = rule
            return out
    item_id = str(item["id"])
    id_matches = [(k, v) for k, v in ui_icons.items() if k.endswith("_" + item_id)]
    if len(id_matches) == 1:
        return {
            "mapping_method": "item-id-suffix",
            "evidence_strength": "direct",
            "tlv_key": id_matches[0][0],
            "sprite": id_matches[0][1],
            "alias_rule": "Unique UI_ICON_*_<item_id> record in raw TLV.",
        }
    semantic = SEMANTIC_ITEM_ALIASES.get(item_id)
    if semantic:
        return {
            "mapping_method": "semantic-alias",
            "evidence_strength": "inferred-semantic",
            "tlv_key": semantic["ui_key"],
            "sprite": ui_icons[semantic["ui_key"]],
            "mapping_reason": semantic["reason"],
        }
    if depth == 0 and item.get("connect_index"):
        paired_id = str(item["connect_index"])
        paired = items.get(paired_id)
        if paired and paired_id != item_id:
            same_identity = (
                paired.get("name_key") == item.get("name_key")
                and paired.get("name") == item.get("name")
            )
            if same_identity:
                paired_map = resolve_item(paired, items, ui_icons, depth=1)
                if paired_map:
                    return {
                        "mapping_method": "connected-pair",
                        "evidence_strength": paired_map["evidence_strength"],
                        "tlv_key": paired_map["tlv_key"],
                        "sprite": paired_map["sprite"],
                        "paired_item_id": paired_id,
                        "pair_mapping_method": paired_map["mapping_method"],
                        "alias_rule": (
                            f"Connected same-name pair item {paired_id} uses "
                            f"{paired_map['tlv_key']} ({paired_map['mapping_method']})."
                        ),
                    }
    return None


def classify_atlas_candidate(sprite: str, ui_icons: dict) -> dict:
    keys = sorted(k for k, v in ui_icons.items() if v == sprite)
    low = sprite.lower()
    if sprite.startswith("SPR_Icon_Consume_Random_Box_Back_ReSynthetic_"):
        owners = sorted({
            k.rsplit("_", 1)[1] for k in keys
            if k.startswith("UI_ICON_CONSUME_BACK_SUMMON_TICKET_")
        })
        category = "rejected-unrelated"
        reason = (
            "Box-back sprite mapped by raw TLV to Back Summon Ticket item ID(s) "
            + ", ".join(owners) + ", not the Andre's Chest IDs."
        )
    elif sprite == "SPR_Icon_Equip_Artifact_Andre":
        category, reason = "rejected-unrelated", "Equipment artifact icon for the character Andre; not a chest consumable."
    elif sprite == "SPR_Icon_Equip_Back_TreasureChest_01":
        category, reason = "rejected-unrelated", "Back-slot equipment treasure chest; not Andre's Chest."
    elif "andre" in low and ("pc_andre" in low or "portrait" in low or "clo_andre" in low):
        category, reason = "rejected-unrelated", "Character portrait/outfit sprite for Andre; not an item icon."
    elif "mandrelrira" in low:
        category, reason = "rejected-false-positive", "Substring 'andre' occurs inside the monster name Mandrelrira."
    elif "psychestaff" in low:
        category, reason = "rejected-false-positive", "Substring 'chest' occurs inside PsycheStaff."
    else:
        category, reason = "missing-item-candidate", "Needs manual review against missing item IDs."
    return {"sprite": sprite, "tlv_keys": keys, "classification": category, "reason": reason}


def missing_item_record(item_id: str, item: dict, ui_icons: dict, atlas_names: set[str]) -> dict:
    candidates = []
    name_key = item.get("name_key") or ""
    for candidate, _method, _rule in candidate_suffixes(name_key):
        key = "UI_ICON_" + candidate
        candidates.append({"ui_key": key, "found": key in ui_icons})
    id_matches = sorted(k for k in ui_icons if k.endswith("_" + item_id))
    pattern_matches = sorted(
        (classify_atlas_candidate(sprite, ui_icons) for sprite in atlas_names
         if any(p in sprite.lower() for p in SEARCH_PATTERNS)),
        key=lambda c: c["sprite"],
    )
    missing_matches = [c for c in pattern_matches if c["classification"] == "missing-item-candidate"]
    return {
        "item_id": item_id,
        "name": item.get("name", ""),
        "name_key": name_key,
        "reason": NOT_IN_ATLAS_REASON,
        "checks": {
            "tlv_name_key_candidates": candidates,
            "tlv_item_id_keys": id_matches,
            "atlas_pattern_matches": pattern_matches,
            "missing_item_sprite_matches": missing_matches,
            "local_bundle_search_script": rel_or_abs(DEFAULT_SCAN_SCRIPT),
            "local_bundle_search_record": rel_or_abs(DEFAULT_SCAN),
        },
    }


def mapping_record(item_id: str, item: dict, mapping: dict) -> dict:
    rec = {"item_id": item_id, "name": item.get("name", "")}
    rec.update(mapping)
    return rec


def icon_record(item_id: str, items: dict, mappings: dict, atlas: dict, out_dir: Path) -> dict:
    mapping = mappings[item_id]
    icon = crop_sprite(atlas[mapping["sprite"]])
    path = out_dir / f"{item_id}.png"
    data = path.read_bytes()
    disk = file_pixels(path)
    rec = mapping_record(item_id, items[item_id], mapping)
    rec.update({
        "file": f"loot_icons/items/{item_id}.png",
        "size": [icon.width, icon.height],
        "sha256": sha256_bytes(data),
        "pixel_exact_match": pixels_equal(icon, disk),
    })
    return rec


def validate_icon_ids(ids, items, mappings, atlas, out_dir: Path, label: str):
    records = []
    for item_id in ids:
        mapping = mappings.get(item_id)
        if not mapping:
            raise RuntimeError(f"{label} icon {item_id}.png has no atlas mapping; refusing to continue")
        if mapping["sprite"] not in atlas:
            raise RuntimeError(f"mapped sprite not in atlas: {mapping['sprite']} (item {item_id})")
        rec = icon_record(item_id, items, mappings, atlas, out_dir)
        if not rec["pixel_exact_match"]:
            raise RuntimeError(
                f"{label} icon {item_id}.png differs from atlas sprite {mapping['sprite']}; "
                "refusing to overwrite or proceed"
            )
        records.append(rec)
    return records


def load_scan_evidence(path: Path, missing_ids: list[str]):
    if not path.is_file():
        raise RuntimeError(
            f"missing local-bundle search record: {path}; run "
            f"scan_missing_item_icons.py first"
        )
    raw = path.read_bytes()
    data = json.loads(raw.decode("utf-8"))
    if data.get("schema") != SEARCH_SCHEMA:
        raise RuntimeError(f"unexpected search record schema: {data.get('schema')!r}")
    target_ids = sorted(t.get("item_id", "") for t in data.get("targets", []))
    if target_ids != sorted(missing_ids):
        raise RuntimeError(f"search record targets {target_ids} != missing items {sorted(missing_ids)}")
    if data.get("missing_item_sprite_matches"):
        raise RuntimeError("search record contains a missing-item sprite match; review mapping")
    if data.get("errors"):
        raise RuntimeError(f"search record contains {len(data['errors'])} scan errors")
    return data, sha256_bytes(raw)


def scan_summary(data: dict, raw_sha: str, missing_ids: list[str]) -> dict:
    scopes = data.get("scopes", {})
    bundles_scanned = sum(v.get("bundles_scanned", 0) for v in scopes.values())
    return {
        "path": rel_or_abs(DEFAULT_SCAN),
        "script": rel_or_abs(DEFAULT_SCAN_SCRIPT),
        "sha256": raw_sha,
        "target_item_ids": sorted(missing_ids),
        "total_sprites_scanned": data.get("total_sprites_scanned", 0),
        "bundles_scanned": bundles_scanned,
        "scopes": {
            name: {
                "bundles_in_scope": v.get("bundles_in_scope", 0),
                "bundles_scanned": v.get("bundles_scanned", 0),
                "bundles_missing": v.get("bundles_missing", 0),
                "atlases": v.get("atlases", 0),
                "atlas_sprites": v.get("atlas_sprites", 0),
                "standalone_sprites": v.get("standalone_sprites", 0),
            }
            for name, v in sorted(scopes.items())
        },
        "old_bundle_scan_paths_missing": len(data.get("missing_old_bundle_scan_paths", [])),
        "old_item_atlas_path_missing": any(
            p.get("was_old_item_atlas_path") for p in data.get("missing_old_bundle_scan_paths", [])
        ),
        "candidate_matches_rejected": data.get("candidate_matches_rejected", 0),
        "missing_item_sprite_matches": len(data.get("missing_item_sprite_matches", [])),
    }


def build_evidence(args, items, mappings, missing_ids, ui_icons, ui_stats, atlas_meta,
                   atlas_sha, atlas_bytes, existing_records, added_records,
                   patch_sha, patch_bytes, crafting_sha, atlas_names, scan_data, scan_sha):
    methods = dict(sorted(Counter(m["mapping_method"] for m in mappings.values()).items()))
    direct = sum(1 for m in mappings.values() if m["evidence_strength"] == "direct")
    inferred = sum(1 for m in mappings.values() if m["evidence_strength"] == "inferred-semantic")
    return {
        "schema": EVIDENCE_SCHEMA,
        "date": DATE,
        "sources": {
            "crafting_data": {"path": rel_or_abs(args.crafting), "sha256": crafting_sha},
            "patch_table": {
                "path": rel_or_abs(args.patch),
                "bytes": patch_bytes,
                "sha256": patch_sha,
                "matches_k78_reference_sha256": patch_sha == REFERENCE_PATCH_SHA256,
                "ui_icon_tlv_records": ui_stats["records"],
                "ui_icon_tlv_offset_range": [ui_stats["offset_min"], ui_stats["offset_max"]],
            },
            "atlas": {
                "bundle": str(args.bundle),
                "bytes": atlas_bytes,
                "sha256": atlas_sha,
                "name": atlas_meta["name"],
                "sprites": atlas_meta["sprites"],
                "pages_referenced": atlas_meta["pages_referenced"],
            },
            "output_dir": rel_or_abs(args.out_dir),
        },
        "mapping_rules": {
            "order": [
                "item name key -> UI_ICON_<suffix> (exact)",
                "name-key normalization/aliases (see explicit_name_aliases and alias_rule fields)",
                "unique UI_ICON_*_<item_id>",
                "explicit semantic item aliases (two guild tickets; inferred, not direct keys)",
                "connected same-name item pair (inherit paired item's mapping)",
            ],
            "explicit_name_aliases": EXPLICIT_NAME_ALIASES,
            "semantic_item_aliases": SEMANTIC_ITEM_ALIASES,
            "evidence_strength_values": {
                "direct": "Item name key or item ID/alias/pair maps via a raw TLV UI_ICON_* record.",
                "inferred-semantic": "No direct TLV record for the item; mapped by item type/category/locale semantics only.",
            },
        },
        "counts": {
            "craft_items": len(items),
            "icons_existing_before": len(existing_records),
            "icons_added": len(added_records),
            "icons_total_after": len(existing_records) + len(added_records),
            "placeholders_remaining": len(missing_ids),
            "mapped_items": len(mappings),
            "direct_mappings": direct,
            "inferred_semantic_mappings": inferred,
            "mapping_methods": methods,
            "unique_sprites_for_added": len({r["sprite"] for r in added_records}),
        },
        "existing_icons_validated": existing_records,
        "added_icons": added_records,
        "missing_items": [missing_item_record(i, items[i], ui_icons, atlas_names) for i in missing_ids],
        "missing_item_local_search": scan_summary(scan_data, scan_sha, missing_ids),
        "checks": {
            "all_craft_items_resolved_or_documented": len(mappings) + len(missing_ids) == len(items),
            "existing_icons_pixel_exact": all(r["pixel_exact_match"] for r in existing_records),
            "added_sprites_present_in_atlas": all(r["sprite"] in atlas_names for r in added_records),
            "no_missing_item_overwritten": all(not (args.out_dir / f"{i}.png").exists() for i in missing_ids),
        },
    }


def verify_evidence(args, items, mappings, missing_ids, ui_icons, ui_stats, atlas_meta,
                    atlas, atlas_sha, patch_sha, crafting_sha, scan_data, scan_sha) -> int:
    if not args.evidence.is_file():
        print(f"[error] evidence file not found: {args.evidence}", file=sys.stderr)
        return 1
    evidence = json.loads(args.evidence.read_text(encoding="utf-8"))
    atlas_names = set(atlas)
    errors: list[str] = []
    if evidence.get("schema") != EVIDENCE_SCHEMA:
        errors.append(f"schema mismatch: {evidence.get('schema')!r}")
    sources = evidence.get("sources", {})
    expected_sources = {
        ("patch_table", "sha256"): patch_sha,
        ("crafting_data", "sha256"): crafting_sha,
        ("atlas", "sha256"): atlas_sha,
        ("patch_table", "ui_icon_tlv_records"): ui_stats["records"],
        ("atlas", "sprites"): atlas_meta["sprites"],
    }
    for (section, key), expected in expected_sources.items():
        if sources.get(section, {}).get(key) != expected:
            errors.append(f"sources.{section}.{key} differs from live value")
    if sources.get("atlas", {}).get("name") != atlas_meta["name"]:
        errors.append("sources.atlas.name differs from live atlas")

    added = evidence.get("added_icons", [])
    existing = evidence.get("existing_icons_validated", [])
    by_id: dict[str, dict] = {}
    for rec in added + existing:
        iid = str(rec.get("item_id"))
        if iid in by_id:
            errors.append(f"duplicate evidence item {iid}")
        by_id[iid] = rec
    if set(by_id) != set(mappings):
        errors.append(
            f"evidence items {len(by_id)} != resolved items {len(mappings)} "
            f"(missing={sorted(set(mappings) - set(by_id))[:5]}, extra={sorted(set(by_id) - set(mappings))[:5]})"
        )
    if {str(r.get("item_id")) for r in added} & {str(r.get("item_id")) for r in existing}:
        errors.append("an item is listed as both added and pre-existing")
    evidence_missing = {str(r.get("item_id")) for r in evidence.get("missing_items", [])}
    if evidence_missing != set(missing_ids):
        errors.append(f"missing-item set differs: evidence {sorted(evidence_missing)} vs live {sorted(missing_ids)}")

    counts = evidence.get("counts", {})
    expected_methods = dict(sorted(Counter(m["mapping_method"] for m in mappings.values()).items()))
    expected_direct = sum(1 for m in mappings.values() if m["evidence_strength"] == "direct")
    expected_inferred = sum(1 for m in mappings.values() if m["evidence_strength"] == "inferred-semantic")
    expected_counts = {
        "craft_items": len(items),
        "icons_existing_before": len(existing),
        "icons_added": len(added),
        "icons_total_after": len(existing) + len(added),
        "placeholders_remaining": len(missing_ids),
        "mapped_items": len(mappings),
        "direct_mappings": expected_direct,
        "inferred_semantic_mappings": expected_inferred,
        "mapping_methods": expected_methods,
        "unique_sprites_for_added": len({r.get("sprite") for r in added}),
    }
    for key, value in expected_counts.items():
        if counts.get(key) != value:
            errors.append(f"count {key}: evidence {counts.get(key)!r} != {value!r}")
    expected_checks = {
        "all_craft_items_resolved_or_documented": len(mappings) + len(missing_ids) == len(items),
        "existing_icons_pixel_exact": all(r.get("pixel_exact_match") is True for r in existing),
        "added_sprites_present_in_atlas": all(r.get("sprite") in atlas_names for r in added),
        "no_missing_item_overwritten": all(not (args.out_dir / f"{i}.png").exists() for i in missing_ids),
    }
    if evidence.get("checks") != expected_checks:
        errors.append("evidence checks block differs from live checks")
    for iid in missing_ids:
        expected_rec = missing_item_record(iid, items[iid], ui_icons, atlas_names)
        rec = next((r for r in evidence.get("missing_items", []) if str(r.get("item_id")) == iid), None)
        if rec != expected_rec:
            errors.append(f"{iid}: missing-item evidence differs from live candidate checks")
    expected_scan = scan_summary(scan_data, scan_sha, missing_ids)
    if evidence.get("missing_item_local_search") != expected_scan:
        errors.append("missing_item_local_search differs from live local-bundle search record")

    mapping_keys = [
        "mapping_method", "evidence_strength", "tlv_key", "sprite", "alias_rule",
        "mapping_reason", "paired_item_id", "pair_mapping_method",
    ]
    for iid, mapping in sorted(mappings.items(), key=lambda kv: int(kv[0])):
        rec = by_id.get(iid)
        if rec is None:
            continue
        for key in mapping_keys:
            if rec.get(key) != mapping.get(key):
                errors.append(f"{iid}: evidence {key} differs from live mapping")
        if mapping["sprite"] not in atlas:
            errors.append(f"{iid}: sprite missing from atlas: {mapping['sprite']}")
            continue
        path = args.out_dir / f"{iid}.png"
        if not path.is_file():
            errors.append(f"{iid}: icon file missing: {path}")
            continue
        data = path.read_bytes()
        if sha256_bytes(data) != rec.get("sha256"):
            errors.append(f"{iid}: icon SHA-256 differs from evidence")
        disk = file_pixels(path)
        icon = crop_sprite(atlas[mapping["sprite"]])
        if not pixels_equal(icon, disk):
            errors.append(f"{iid}: icon pixels differ from atlas sprite {mapping['sprite']}")
        if rec.get("size") != [icon.width, icon.height] or rec.get("pixel_exact_match") is not True:
            errors.append(f"{iid}: evidence size/pixel flag differs from atlas sprite")
    for iid in missing_ids:
        if (args.out_dir / f"{iid}.png").exists():
            errors.append(f"{iid}: placeholder-marked item unexpectedly has an icon file")

    if errors:
        print(f"[fail] {len(errors)} verification error(s):", file=sys.stderr)
        for err in errors[:40]:
            print(f"  - {err}", file=sys.stderr)
        if len(errors) > 40:
            print(f"  ... and {len(errors) - 40} more", file=sys.stderr)
        return 1
    print(
        f"[ok] check passed: {len(mappings)}/{len(items)} craft items mapped "
        f"({expected_direct} direct, {expected_inferred} inferred-semantic); "
        f"{len(existing)} pre-existing and {len(added)} added icons match atlas sprites; "
        f"{len(missing_ids)} placeholders documented; local search hash verified"
    )
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--patch", type=Path, default=DEFAULT_PATCH)
    ap.add_argument("--crafting", type=Path, default=DEFAULT_CRAFTING)
    ap.add_argument("--bundle", type=Path, default=Path(DEFAULT_BUNDLE))
    ap.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    ap.add_argument("--evidence", type=Path, default=DEFAULT_EVIDENCE)
    ap.add_argument("--scan-evidence", type=Path, default=DEFAULT_SCAN)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--refresh-evidence", action="store_true")
    args = ap.parse_args(argv)

    for label, path in (("PatchTable", args.patch), ("crafting data", args.crafting), ("atlas bundle", args.bundle)):
        if not path.is_file():
            print(f"[error] {label} not found: {path}", file=sys.stderr)
            return 2

    patch_raw = args.patch.read_bytes()
    patch_sha = sha256_bytes(patch_raw)
    if patch_sha != REFERENCE_PATCH_SHA256:
        print(f"[error] PatchTable SHA-256 {patch_sha} differs from K78 reference", file=sys.stderr)
        return 2
    crafting_sha = sha256_file(args.crafting)
    atlas_sha = sha256_file(args.bundle)
    atlas_bytes = args.bundle.stat().st_size

    print(f"[info] parsing UI_ICON TLV records from {args.patch}")
    ui_icons, ui_stats = parse_ui_icon_tlv(patch_raw)
    print(f"[info] UI_ICON records: {ui_stats['records']} (offsets {ui_stats['offset_min']}..{ui_stats['offset_max']})")

    items = json.loads(args.crafting.read_text(encoding="utf-8"))["items"]
    print(f"[info] loading atlas {args.bundle}")
    atlas, atlas_meta = build_atlas(args.bundle)
    print(f"[info] atlas {atlas_meta['name']}: {atlas_meta['sprites']} sprites, {atlas_meta['pages_referenced']} pages")

    mappings: dict[str, dict] = {}
    missing_ids: list[str] = []
    for iid in sorted(items, key=lambda x: int(x)):
        mapping = resolve_item(items[iid], items, ui_icons)
        if mapping is None:
            missing_ids.append(iid)
        else:
            mappings[iid] = mapping
    unknown_missing = [i for i in missing_ids if i not in {"4020710281", "4020710291", "4020710301", "4020710311", "4020710321"}]
    if unknown_missing:
        print(f"[warn] unexpected unresolved items: {unknown_missing}", file=sys.stderr)
    bad_sprites = sorted({m["sprite"] for m in mappings.values() if m["sprite"] not in atlas})
    if bad_sprites:
        print(f"[error] mapped sprites absent from atlas: {bad_sprites[:10]}", file=sys.stderr)
        return 2

    if args.dry_run and not args.check and not args.refresh_evidence:
        existing_before = sorted(i for i in items if (args.out_dir / f"{i}.png").is_file())
        planned = [i for i in mappings if not (args.out_dir / f"{i}.png").is_file()]
        print(
            f"[info] craft items {len(items)}: mapped {len(mappings)}, missing {len(missing_ids)}; "
            f"existing craft icons {len(existing_before)}, to extract {len(planned)}"
        )
        print("[dry-run] no files written")
        return 0

    try:
        scan_data, scan_sha = load_scan_evidence(args.scan_evidence, missing_ids)
    except RuntimeError as exc:
        print(f"[error] {exc}", file=sys.stderr)
        return 2

    if args.check:
        return verify_evidence(
            args, items, mappings, missing_ids, ui_icons, ui_stats, atlas_meta,
            atlas, atlas_sha, patch_sha, crafting_sha, scan_data, scan_sha,
        )

    if args.refresh_evidence:
        if not args.evidence.is_file():
            print(f"[error] evidence not found for refresh: {args.evidence}", file=sys.stderr)
            return 2
        old = json.loads(args.evidence.read_text(encoding="utf-8"))
        existing_ids = sorted(str(r["item_id"]) for r in old.get("existing_icons_validated", []))
        added_ids = sorted(str(r["item_id"]) for r in old.get("added_icons", []))
        if set(existing_ids) | set(added_ids) != set(mappings) or (set(existing_ids) & set(added_ids)):
            print("[error] old evidence item sets do not match live mappings", file=sys.stderr)
            return 2
        existing_records = validate_icon_ids(existing_ids, items, mappings, atlas, args.out_dir, "existing")
        added_records = validate_icon_ids(added_ids, items, mappings, atlas, args.out_dir, "added")
        evidence = build_evidence(
            args, items, mappings, missing_ids, ui_icons, ui_stats, atlas_meta,
            atlas_sha, atlas_bytes, existing_records, added_records,
            patch_sha, len(patch_raw), crafting_sha, set(atlas), scan_data, scan_sha,
        )
        args.evidence.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"[ok] refreshed evidence -> {args.evidence}")
        return verify_evidence(
            args, items, mappings, missing_ids, ui_icons, ui_stats, atlas_meta,
            atlas, atlas_sha, patch_sha, crafting_sha, scan_data, scan_sha,
        )

    args.out_dir.mkdir(parents=True, exist_ok=True)
    existing_before = sorted(i for i in items if (args.out_dir / f"{i}.png").is_file())
    existing_records = validate_icon_ids(existing_before, items, mappings, atlas, args.out_dir, "existing")
    planned = [i for i in mappings if not (args.out_dir / f"{i}.png").is_file()]
    print(
        f"[info] craft items {len(items)}: mapped {len(mappings)}, missing {len(missing_ids)}; "
        f"existing craft icons {len(existing_before)} (all pixel-exact), to extract {len(planned)}"
    )

    added_records = []
    for iid in planned:
        mapping = mappings[iid]
        png = encode_png(crop_sprite(atlas[mapping["sprite"]]))
        path = args.out_dir / f"{iid}.png"
        try:
            with open(path, "xb") as fh:
                fh.write(png)
        except FileExistsError:
            raise RuntimeError(f"refusing to overwrite existing icon: {path}")
        rec = icon_record(iid, items, mappings, atlas, args.out_dir)
        if not rec["pixel_exact_match"]:
            raise RuntimeError(f"written icon {path} does not match atlas sprite")
        added_records.append(rec)

    if not args.evidence.is_file():
        evidence = build_evidence(
            args, items, mappings, missing_ids, ui_icons, ui_stats, atlas_meta,
            atlas_sha, atlas_bytes, existing_records, added_records,
            patch_sha, len(patch_raw), crafting_sha, set(atlas), scan_data, scan_sha,
        )
        args.evidence.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"[ok] wrote evidence -> {args.evidence}")
    else:
        print(f"[info] evidence already exists, keeping it: {args.evidence}")

    return verify_evidence(
        args, items, mappings, missing_ids, ui_icons, ui_stats, atlas_meta,
        atlas, atlas_sha, patch_sha, crafting_sha, scan_data, scan_sha,
    )


if __name__ == "__main__":
    raise SystemExit(main())
