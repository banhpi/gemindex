#!/usr/bin/env python3
"""Remove byte-identical WebP copies from staged app folders and write aliases.

The source tree keeps every image path. Staged packages (Android assets and the
Electron unpacked app) only need one file per unique WebP content. The generated
``image_aliases.json`` maps each removed path to its surviving canonical path so
the app server and Android WebView can serve every original URL.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from collections import defaultdict
from pathlib import Path

DEFAULT_ROOTS = ("boss_icons", "loot_icons", "static")
ALIAS_FILE = "image_aliases.json"


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 16), b""):
            digest.update(chunk)
    return digest.hexdigest()


def prune_image_duplicates(root: Path, roots: tuple[str, ...] = DEFAULT_ROOTS, *, dry_run: bool = False) -> dict:
    """Prune duplicate WebP files inside each mounted folder and write aliases.

    Groups are scoped per top-level mount (``boss_icons``, ``loot_icons``, ``static``)
    so every canonical file is served by the same server mount as its aliases.
    """
    root = Path(root).resolve()
    aliases: dict[str, str] = {}
    scanned = 0
    removed = 0
    removed_bytes = 0

    for mount in roots:
        base = root / mount
        if not base.is_dir():
            continue
        groups: dict[str, list[tuple[str, Path]]] = defaultdict(list)
        for path in sorted(base.rglob("*.webp")):
            if not path.is_file():
                continue
            rel = path.relative_to(root).as_posix()
            scanned += 1
            groups[_sha256_file(path)].append((rel, path))
        for members in groups.values():
            if len(members) < 2:
                continue
            members.sort(key=lambda item: item[0])
            canonical_rel = members[0][0]
            for rel, path in members[1:]:
                aliases[rel] = canonical_rel
                removed += 1
                removed_bytes += path.stat().st_size
                if not dry_run:
                    path.unlink()

    manifest = {key: aliases[key] for key in sorted(aliases)}
    if not dry_run:
        alias_path = root / ALIAS_FILE
        alias_path.write_text(
            json.dumps(manifest, ensure_ascii=False, separators=(",", ":"), sort_keys=True) + "\n",
            encoding="utf-8",
            newline="\n",
        )

    return {
        "root": str(root),
        "scanned": scanned,
        "removed": removed,
        "removed_bytes": removed_bytes,
        "aliases": len(manifest),
        "alias_file": ALIAS_FILE,
        "dry_run": dry_run,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, help="Staged app folder with boss_icons, loot_icons and static")
    parser.add_argument("--dry-run", action="store_true", help="Report duplicates without changing files")
    args = parser.parse_args(argv)
    result = prune_image_duplicates(Path(args.root), dry_run=args.dry_run)
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
