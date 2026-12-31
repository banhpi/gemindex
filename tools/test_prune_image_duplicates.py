"""Unit checks for tools/prune_image_duplicates.py."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from prune_image_duplicates import ALIAS_FILE, prune_image_duplicates  # noqa: E402


class PruneImageDuplicatesTests(unittest.TestCase):
    def _make_tree(self, root: Path) -> None:
        for rel in (
            "boss_icons/a.webp",
            "boss_icons/b.webp",
            "boss_icons/c.webp",
            "loot_icons/items/x.webp",
            "static/images/costumes/d.webp",
            "static/images/costumes/e.webp",
        ):
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            if rel in ("boss_icons/a.webp", "boss_icons/b.webp", "loot_icons/items/x.webp"):
                path.write_bytes(b"same-boss-bytes")
            elif rel == "static/images/costumes/e.webp":
                path.write_bytes(b"same-costume-bytes")
            elif rel == "static/images/costumes/d.webp":
                path.write_bytes(b"same-costume-bytes")
            else:
                path.write_bytes(b"unique-bytes-" + rel.encode())

    def test_prunes_duplicates_within_each_mount(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._make_tree(root)
            result = prune_image_duplicates(root)
            self.assertEqual(result["removed"], 2)
            self.assertEqual(result["aliases"], 2)
            self.assertFalse((root / "boss_icons" / "b.webp").exists())
            self.assertTrue((root / "boss_icons" / "a.webp").exists())
            # Same bytes in another mount stay untouched (separate server mount).
            self.assertTrue((root / "loot_icons" / "items" / "x.webp").exists())
            self.assertFalse((root / "static" / "images" / "costumes" / "e.webp").exists())
            aliases = json.loads((root / ALIAS_FILE).read_text(encoding="utf-8"))
            self.assertEqual(aliases["boss_icons/b.webp"], "boss_icons/a.webp")
            self.assertEqual(
                aliases["static/images/costumes/e.webp"],
                "static/images/costumes/d.webp",
            )
            for canonical in aliases.values():
                self.assertTrue((root / canonical).is_file())

    def test_dry_run_changes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self._make_tree(root)
            result = prune_image_duplicates(root, dry_run=True)
            self.assertEqual(result["removed"], 2)
            self.assertTrue((root / "boss_icons" / "b.webp").exists())
            self.assertFalse((root / ALIAS_FILE).exists())


if __name__ == "__main__":
    unittest.main()
