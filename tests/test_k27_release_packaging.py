#!/usr/bin/env python3
r"""
Tests for tools/release_package.py (Task K27).

Read-only: does not modify the active installation. Staging writes to a
temporary directory under the system temp dir.
"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import stat
import sys
import tempfile
import unittest
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
sys.path.insert(0, str(TOOLS_DIR))

import release_package as rp  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


class AndroidStagingRuleTests(unittest.TestCase):
    """Android staging helpers accept the versioned app script and clean old trees."""

    @classmethod
    def setUpClass(cls):
        apk_path = Path(__file__).resolve().parent.parent / "android" / "build_apk.py"
        spec = importlib.util.spec_from_file_location("gem_android_build_apk", apk_path)
        cls.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.module)

    def test_android_bridge_injection_accepts_versioned_app_script(self):
        index_html = (Path(__file__).resolve().parent.parent / "static" / "index.html").read_text(encoding="utf-8")
        injected = self.module.inject_android_bridge(index_html)
        self.assertIn('<script src="static/js/gem-android-bridge.js"></script>', injected)
        self.assertLess(
            injected.index("static/js/gem-android-bridge.js"),
            injected.index("static/js/app.js"),
        )
        self.assertIn("static/js/app.js?v=58", injected)
        with self.assertRaises(SystemExit):
            self.module.inject_android_bridge('<script src="static/js/app.js"></script><script src="static/js/app.js"></script>')
        with self.assertRaises(SystemExit):
            self.module.inject_android_bridge("<html></html>")

    def test_app_version_check_matches_package_json(self):
        package_version = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))["version"]
        self.assertEqual(self.module.check_app_version(), package_version)

    def test_remove_build_tree_clears_read_only_files(self):
        tmpdir = Path(tempfile.mkdtemp(prefix="gem_apk_rmtree_"))
        try:
            readonly = tmpdir / "readonly.txt"
            readonly.write_text("x", encoding="utf-8")
            readonly.chmod(stat.S_IREAD)
            self.module.remove_build_tree(tmpdir)
            self.assertFalse(tmpdir.exists(), "remove_build_tree clears read-only files")
        finally:
            if tmpdir.exists():
                for item in tmpdir.rglob("*"):
                    item.chmod(stat.S_IWRITE)
                shutil.rmtree(tmpdir, ignore_errors=True)


class ManifestTests(unittest.TestCase):
    """Tests for manifest computation (Phase 2)."""

    def test_compute_manifest_structure(self):
        m = rp.compute_manifest()
        self.assertEqual(m["schema_version"], 1)
        self.assertEqual(m["tool"], "k27-release-package")
        self.assertIsInstance(m["generated_at"], str)
        self.assertIsInstance(m["app_version"], str)
        self.assertGreater(m["include_count"], 0)
        self.assertIsInstance(m["included"], list)
        self.assertIsInstance(m["excluded"], list)

    def test_app_version_is_read_from_package_json(self):
        package_version = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))["version"]
        self.assertEqual(rp._load_app_version(), package_version)

    def test_canonical_datasets_included(self):
        m = rp.compute_manifest()
        included_paths = {e["path"] for e in m["included"]}
        required = [
            "data/gem_loot_finder.json",
            "data/monster_map_complete.json",
            "data/monster_map_exact.json",
            "gem_entities.json",
            "gem_loot_guide.json",
        ]
        for req in required:
            self.assertIn(req, included_paths, f"{req} must be included in release")

    def test_application_files_included(self):
        m = rp.compute_manifest()
        included_paths = {e["path"] for e in m["included"]}
        required = [
            "server.py",
            "requirements.txt",
            "package.json",
            "electron/main.js",
            "electron/preload.js",
            "electron/python.js",
            "electron/backend.js",
            "electron/update.js",
            "static/index.html",
            "static/css/reference.css",
            "static/css/styles.css",
            "static/css/touch.css",
            "static/js/reference.js",
            "static/js/update-core.js",
            "static/js/app.js",
            "static/js/search.js",
            "data/research/k78_hero_pipeline/web/k78_heroes_web.json",
        ]
        for req in required:
            self.assertIn(req, included_paths, f"{req} must be included in release")

    def test_image_assets_included(self):
        m = rp.compute_manifest()
        included_paths = {e["path"] for e in m["included"]}
        self.assertTrue(
            any(p.startswith("boss_icons/") for p in included_paths),
            "boss_icons must be included",
        )
        self.assertTrue(
            any(p.startswith("loot_icons/items/") for p in included_paths),
            "loot_icons/items must be included",
        )
        self.assertTrue(
            any(p.startswith("static/images/maps/") for p in included_paths),
            "map images must be included",
        )
        self.assertTrue(
            any(p.startswith("static/images/characters/") for p in included_paths),
            "character images must be included",
        )

    def test_source_binaries_excluded(self):
        m = rp.compute_manifest()
        included_paths = {e["path"] for e in m["included"]}
        excluded_paths = {e["path"] for e in m["excluded"]}
        self.assertFalse(included_paths & {"PatchTable.bin", "PatchTable_latest.bin"})
        for name in ("PatchTable.bin", "PatchTable_latest.bin"):
            if (ROOT / name).is_file():
                self.assertIn(name, excluded_paths)

    def test_content_updater_excluded(self):
        m = rp.compute_manifest()
        included_paths = {e["path"] for e in m["included"]}
        excluded_paths = {e["path"] for e in m["excluded"]}
        self.assertFalse(
            any(p == "start_updater.bat" or p.startswith("updater/") for p in included_paths),
            "standalone content updater must not be staged for release",
        )
        if (ROOT / "start_updater.bat").is_file():
            self.assertIn("start_updater.bat", excluded_paths)
        if (ROOT / "updater").is_dir():
            self.assertTrue(any(p.startswith("updater/") for p in excluded_paths))

    def test_research_probes_excluded(self):
        m = rp.compute_manifest()
        included_paths = {e["path"] for e in m["included"]}
        excluded_paths = {e["path"] for e in m["excluded"]}
        self.assertFalse(any("probes/" in p or p.endswith("_probe.py") for p in included_paths))
        if (ROOT / "data" / "probes").is_dir():
            self.assertTrue(any("probes/" in p for p in excluded_paths))

    def test_candidate_datasets_excluded(self):
        m = rp.compute_manifest()
        excluded_paths = {e["path"] for e in m["excluded"]}
        self.assertIn("data/unknown_patch_map_candidates.json", excluded_paths)
        self.assertIn("data/monster_map_gap_candidates.json", excluded_paths)

    def test_recovery_outputs_excluded(self):
        m = rp.compute_manifest()
        included_paths = {e["path"] for e in m["included"]}
        excluded_paths = {e["path"] for e in m["excluded"]}
        names = ("recovered_updates/", "recovered_map_assets/")
        self.assertFalse(any(name in p for name in names for p in included_paths))
        present = [
            ROOT / "data" / "recovered_updates",
            ROOT / "data" / "recovered_map_assets",
            ROOT / "data" / "reports" / "recovered_updates",
        ]
        if any(path.exists() for path in present):
            for name in names:
                self.assertTrue(any(name in p for p in excluded_paths), name)

    def test_dev_reports_excluded(self):
        m = rp.compute_manifest()
        included_paths = {e["path"] for e in m["included"]}
        excluded_paths = {e["path"] for e in m["excluded"]}
        self.assertFalse(any(p.startswith("data/reports/") for p in included_paths))
        if (ROOT / "data" / "reports").is_dir():
            self.assertTrue(any(p.startswith("data/reports/") for p in excluded_paths))

    def test_no_file_both_included_and_excluded(self):
        m = rp.compute_manifest()
        included = {e["path"] for e in m["included"]}
        excluded = {e["path"] for e in m["excluded"]}
        self.assertEqual(included & excluded, set())

    def test_every_entry_has_sha256(self):
        m = rp.compute_manifest()
        for e in m["included"] + m["excluded"]:
            self.assertIn("sha256", e)
            self.assertEqual(len(e["sha256"]), 64)

    def test_manifest_json_roundtrip(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "manifest.json"
            # Simulate CLI manifest write.
            manifest = rp.compute_manifest()
            out.parent.mkdir(parents=True, exist_ok=True)
            tmp = out.with_suffix(out.suffix + ".tmp")
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(manifest, f, ensure_ascii=False, indent=2)
            os.replace(tmp, out)
            loaded = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(loaded["schema_version"], 1)
            self.assertEqual(loaded["include_count"], manifest["include_count"])


class StagingTests(unittest.TestCase):
    """Tests for isolated release staging (Phase 3)."""

    def setUp(self):
        self.stage_dir = Path(tempfile.mkdtemp(prefix="k27_stage_"))

    def tearDown(self):
        import shutil
        shutil.rmtree(self.stage_dir, ignore_errors=True)

    def test_stage_copies_required_files(self):
        manifest = rp.compute_manifest()
        summary = rp.stage_release(self.stage_dir, manifest=manifest)
        self.assertTrue(Path(self.stage_dir).is_dir())
        self.assertGreater(summary["copied_count"], 0)
        self.assertEqual(summary["skipped_count"], 0)
        # Manifest written alongside.
        self.assertTrue((Path(self.stage_dir) / "RELEASE_MANIFEST.json").is_file())

    def test_stage_is_copy_only_active_untouched(self):
        manifest = rp.compute_manifest()
        before = {
            e["path"]: e["sha256"] for e in manifest["included"]
        }
        rp.stage_release(self.stage_dir, manifest=manifest)
        after = rp.compute_manifest()
        after_map = {e["path"]: e["sha256"] for e in after["included"]}
        self.assertEqual(before, after_map, "active installation file hashes must be unchanged")

    def test_staged_files_match_source_hashes(self):
        manifest = rp.compute_manifest()
        summary = rp.stage_release(self.stage_dir, manifest=manifest)
        for copied in summary["copied"]:
            src = Path(".") / copied["path"]
            dst = Path(self.stage_dir) / copied["path"]
            self.assertTrue(dst.is_file(), f"{dst} must exist in stage")
            self.assertEqual(rp._sha256_file(dst), copied["sha256"])

    def test_stage_manifest_records_app_version(self):
        manifest = rp.compute_manifest()
        summary = rp.stage_release(self.stage_dir, manifest=manifest)
        staged_manifest = json.loads(
            (Path(self.stage_dir) / "RELEASE_MANIFEST.json").read_text(encoding="utf-8")
        )
        self.assertEqual(staged_manifest["app_version"], manifest["app_version"])
        self.assertEqual(staged_manifest["file_count"], summary["copied_count"])

    def test_categorization(self):
        manifest = rp.compute_manifest()
        cats = {e["path"]: e["category"] for e in manifest["included"]}
        self.assertEqual(cats.get("server.py"), "application")
        self.assertEqual(cats.get("static/js/app.js"), "application")
        self.assertEqual(cats.get("boss_icons/10001.webp"), "image")
        self.assertEqual(cats.get("data/gem_loot_finder.json"), "canonical_dataset")
        self.assertEqual(cats.get("gem_entities.json"), "canonical_dataset")


if __name__ == "__main__":
    unittest.main()
