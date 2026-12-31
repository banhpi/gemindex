#!/usr/bin/env python3
"""Tests for the single-source app version tool (tools/sync_app_version.py)."""
from __future__ import annotations

import json
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOLS_DIR = ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import sync_app_version as versioning  # noqa: E402

VERSION_FILES = (
    "package.json",
    "package-lock.json",
    "android/AndroidManifest.xml",
    "static/index.html",
    "static/js/app.js",
    "electron/preload.js",
    "android/java/com/ian/gemindex/MainActivity.java",
)


class AppVersionTests(unittest.TestCase):
    def test_repo_version_copies_match_package_json(self):
        self.assertEqual(versioning.check_versions(ROOT), [])
        source = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))["version"]
        self.assertEqual(versioning.read_source_version(ROOT), source)
        self.assertEqual(versioning.android_version_code("1.1.0"), 10100)
        self.assertEqual(versioning.android_version_code("2.3.4"), 20304)

    def test_version_code_rules_reject_bad_versions(self):
        for bad in ("1.1", "1.1.0-beta.1", "v1.1.0", "1.100.0", "1.1.100", ""):
            with self.assertRaises(ValueError):
                versioning.android_version_code(bad)

    def test_sync_updates_every_copy_and_check_detects_drift(self):
        with tempfile.TemporaryDirectory(prefix="gem_app_version_") as tmp:
            root = Path(tmp)
            for rel in VERSION_FILES:
                dst = root / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(ROOT / rel, dst)

            # Simulate editing only the single version source.
            package_path = root / "package.json"
            package_text = package_path.read_text(encoding="utf-8")
            package_text = re.sub(
                r'("version":\s*")[^"]*(")',
                r"\g<1>2.3.4\g<2>",
                package_text,
                count=1,
            )
            package_path.write_text(package_text, encoding="utf-8", newline="")

            problems = versioning.check_versions(root)
            self.assertTrue(problems)
            joined = "\n".join(problems)
            for rel in VERSION_FILES:
                if rel == "package.json":
                    continue
                self.assertIn(rel, joined, f"drift check should name {rel}")

            changed, sync_problems = versioning.sync_versions(root)
            self.assertEqual(sync_problems, [])
            self.assertEqual(set(changed), set(VERSION_FILES) - {"package.json"})
            self.assertEqual(versioning.check_versions(root), [])

            manifest = (root / "android/AndroidManifest.xml").read_text(encoding="utf-8")
            self.assertIn('android:versionName="2.3.4"', manifest)
            self.assertIn('android:versionCode="20304"', manifest)
            index = (root / "static/index.html").read_text(encoding="utf-8")
            self.assertEqual(index.count('<meta name="app-version" content="2.3.4" />'), 1)
            self.assertEqual(index.count("<span data-app-version>2.3.4</span>"), 2)
            app_js = (root / "static/js/app.js").read_text(encoding="utf-8")
            self.assertIn('String(text || "2.3.4")', app_js)
            preload = (root / "electron/preload.js").read_text(encoding="utf-8")
            self.assertIn("let version = '2.3.4';", preload)
            main_java = (root / "android/java/com/ian/gemindex/MainActivity.java").read_text(
                encoding="utf-8"
            )
            self.assertIn('APP_VERSION_FALLBACK = "2.3.4";', main_java)
            lock = json.loads((root / "package-lock.json").read_text(encoding="utf-8"))
            self.assertEqual(lock["version"], "2.3.4")
            self.assertEqual(lock["packages"][""]["version"], "2.3.4")

    def test_missing_markers_are_reported_without_partial_writes(self):
        with tempfile.TemporaryDirectory(prefix="gem_app_version_broken_") as tmp:
            root = Path(tmp)
            for rel in VERSION_FILES:
                dst = root / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(ROOT / rel, dst)
            index_path = root / "static/index.html"
            original_index = index_path.read_text(encoding="utf-8")
            index_path.write_text(
                original_index.replace("<span data-app-version>", "<span data-other>"),
                encoding="utf-8",
                newline="",
            )

            package_path = root / "package.json"
            package_text = package_path.read_text(encoding="utf-8")
            package_path.write_text(
                re.sub(
                    r'("version":\s*")[^"]*(")',
                    r"\g<1>2.3.4\g<2>",
                    package_text,
                    count=1,
                ),
                encoding="utf-8",
                newline="",
            )

            problems = versioning.check_versions(root)
            self.assertTrue(
                any("static/index.html" in p and "data-app-version" in p for p in problems)
            )
            before_sync = {
                rel: (root / rel).read_bytes() for rel in VERSION_FILES
            }
            changed, sync_problems = versioning.sync_versions(root)
            self.assertTrue(
                any("static/index.html" in p and "data-app-version" in p for p in sync_problems)
            )
            self.assertEqual(changed, [])
            for rel in VERSION_FILES:
                self.assertEqual(
                    (root / rel).read_bytes(),
                    before_sync[rel],
                    f"failed sync must not modify {rel}",
                )


if __name__ == "__main__":
    unittest.main()
