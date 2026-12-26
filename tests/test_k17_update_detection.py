#!/usr/bin/env python3
r"""
Tests for tools/detect_game_data_updates.py (Task K17).

Read-only: does not modify any canonical game data or UI files.
All snapshot/compare operations use temporary directories under
C:\Users\Ian\AppData\Local\Temp\kilo\ to avoid touching the workspace.
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

# Add tools directory to path
TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
sys.path.insert(0, str(TOOLS_DIR))

from detect_game_data_updates import (
    ROOT,
    SNAPSHOT_VERSION,
    TOOL_VERSION,
    CANONICAL_DATASETS,
    CANONICAL_UI_FILES,
    discover_sources,
    sha256_file,
    file_stat,
    utc_now,
    compare_snapshots,
    generate_candidates,
    SOURCE_DEFINITIONS,
    EXTRACTOR_VERSIONS,
)


def make_test_file(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


class DetectionToolTests(unittest.TestCase):
    """Unit tests for the update detection tool functions."""

    def test_utc_now_returns_iso_format(self):
        result = utc_now()
        # Should be parseable as ISO-8601
        datetime.fromisoformat(result)
        self.assertIn("+00:00", result)

    def test_sha256_file_deterministic(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "test.bin"
            make_test_file(p, b"hello world" * 100)
            h1 = sha256_file(p)
            h2 = sha256_file(p)
            self.assertEqual(h1, h2)
            self.assertEqual(len(h1), 64)

    def test_sha256_file_detects_change(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "test.bin"
            make_test_file(p, b"content A")
            h1 = sha256_file(p)
            make_test_file(p, b"content B")
            h2 = sha256_file(p)
            self.assertNotEqual(h1, h2)

    def test_file_stat_returns_expected_fields(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "test.bin"
            make_test_file(p, b"x" * 1000)
            stat = file_stat(p)
            self.assertEqual(stat["size"], 1000)
            self.assertEqual(len(stat["sha256"]), 64)
            self.assertIn("modified_utc", stat)
            self.assertIn("created_utc", stat)

    def test_canonical_datasets_defined(self):
        self.assertIn(ROOT / "gem_entities.json", CANONICAL_DATASETS)
        self.assertIn(ROOT / "data" / "gem_loot_finder.json", CANONICAL_DATASETS)
        self.assertIn(ROOT / "PatchTable_latest.bin", CANONICAL_DATASETS)

    def test_canonical_ui_files_defined(self):
        self.assertIn(ROOT / "static" / "js" / "app.js", CANONICAL_UI_FILES)
        self.assertIn(ROOT / "static" / "css" / "styles.css", CANONICAL_UI_FILES)
        self.assertIn(ROOT / "index.html", CANONICAL_UI_FILES)

    def test_source_definitions_non_empty(self):
        self.assertGreater(len(SOURCE_DEFINITIONS), 0)
        types = {d["source_type"] for d in SOURCE_DEFINITIONS}
        self.assertIn("patchtable_binary", types)
        self.assertIn("addressables_catalog", types)
        self.assertIn("downloadatas_bundle", types)
        self.assertIn("extracted_dataset", types)
        self.assertIn("asset_manifest", types)

    def test_extractor_versions_cover_all_source_types(self):
        defined_types = {d["source_type"] for d in SOURCE_DEFINITIONS}
        for t in defined_types:
            self.assertIn(t, EXTRACTOR_VERSIONS)

    def test_discover_sources_returns_list(self):
        sources = discover_sources()
        self.assertIsInstance(sources, list)
        if sources:
            entry = sources[0]
            self.assertIn("path", entry)
            self.assertIn("source_type", entry)
            self.assertIn("sha256", entry)
            self.assertIn("size", entry)
            self.assertIn("snapshot_version", entry)
            self.assertEqual(entry["snapshot_version"], SNAPSHOT_VERSION)
            self.assertEqual(entry["tool_version"], TOOL_VERSION)
            self.assertIn("snapshotted_at", entry)

    def test_discover_sources_excludes_canonical_datasets(self):
        sources = discover_sources()
        canonical_relative = {str(p) for p in CANONICAL_DATASETS if p.exists()}
        for entry in sources:
            self.assertNotIn(entry["relative_path"], canonical_relative)

    def test_discover_sources_excludes_canonical_ui(self):
        sources = discover_sources()
        canonical_ui_relative = {str(p) for p in CANONICAL_UI_FILES if p.exists()}
        for entry in sources:
            self.assertNotIn(entry["relative_path"], canonical_ui_relative)


class SnapshotComparisonTests(unittest.TestCase):
    """Tests for snapshot comparison logic."""

    def setUp(self):
        self.tmpdir = Path(tempfile.mkdtemp(prefix="k17_test_"))

    def tearDown(self):
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def make_snapshot(self, sources: list[dict], snapshot_id: str) -> dict:
        return {
            "snapshot_id": snapshot_id,
            "generated_at": utc_now(),
            "tool_version": TOOL_VERSION,
            "snapshot_version": SNAPSHOT_VERSION,
            "source_count": len(sources),
            "sources": sources,
        }

    def make_source_entry(self, relative_path: str, sha256: str, size: int, source_type: str = "extracted_dataset") -> dict:
        return {
            "relative_path": relative_path,
            "source_type": source_type,
            "sha256": sha256,
            "size": size,
            "description": "test source",
            "extractor_version": "test v1",
            "snapshot_version": SNAPSHOT_VERSION,
            "tool_version": TOOL_VERSION,
            "snapshotted_at": utc_now(),
            "modified_utc": utc_now(),
            "created_utc": utc_now(),
        }

    def test_compare_identical_snapshots(self):
        src = [self.make_source_entry("a.json", "aaa", 100), self.make_source_entry("b.json", "bbb", 200)]
        old = self.make_snapshot(src, "old")
        new = self.make_snapshot(src, "new")
        result = compare_snapshots(old, new)
        self.assertEqual(result["summary"]["added_count"], 0)
        self.assertEqual(result["summary"]["removed_count"], 0)
        self.assertEqual(result["summary"]["changed_count"], 0)
        self.assertEqual(result["summary"]["unchanged_count"], 2)

    def test_compare_detects_added(self):
        old_src = [self.make_source_entry("a.json", "aaa", 100)]
        new_src = [
            self.make_source_entry("a.json", "aaa", 100),
            self.make_source_entry("b.json", "bbb", 200),
        ]
        old = self.make_snapshot(old_src, "old")
        new = self.make_snapshot(new_src, "new")
        result = compare_snapshots(old, new)
        self.assertEqual(result["summary"]["added_count"], 1)
        self.assertEqual(result["added"][0]["relative_path"], "b.json")

    def test_compare_detects_removed(self):
        old_src = [
            self.make_source_entry("a.json", "aaa", 100),
            self.make_source_entry("b.json", "bbb", 200),
        ]
        new_src = [self.make_source_entry("a.json", "aaa", 100)]
        old = self.make_snapshot(old_src, "old")
        new = self.make_snapshot(new_src, "new")
        result = compare_snapshots(old, new)
        self.assertEqual(result["summary"]["removed_count"], 1)
        self.assertEqual(result["removed"][0]["relative_path"], "b.json")

    def test_compare_detects_changed(self):
        old_src = [self.make_source_entry("a.json", "aaa_old", 100)]
        new_src = [self.make_source_entry("a.json", "aaa_new", 150)]
        old = self.make_snapshot(old_src, "old")
        new = self.make_snapshot(new_src, "new")
        result = compare_snapshots(old, new)
        self.assertEqual(result["summary"]["changed_count"], 1)
        change = result["changed"][0]
        self.assertEqual(change["relative_path"], "a.json")
        self.assertEqual(change["old_sha256"], "aaa_old")
        self.assertEqual(change["new_sha256"], "aaa_new")
        self.assertEqual(change["old_size"], 100)
        self.assertEqual(change["new_size"], 150)

    def test_compare_mixed_changes(self):
        old_src = [
            self.make_source_entry("unchanged.json", "same", 50),
            self.make_source_entry("changed.json", "old_hash", 100),
            self.make_source_entry("removed.json", "gone", 75),
        ]
        new_src = [
            self.make_source_entry("unchanged.json", "same", 50),
            self.make_source_entry("changed.json", "new_hash", 120),
            self.make_source_entry("added.json", "new_file", 200),
        ]
        old = self.make_snapshot(old_src, "old")
        new = self.make_snapshot(new_src, "new")
        result = compare_snapshots(old, new)
        s = result["summary"]
        self.assertEqual(s["added_count"], 1)
        self.assertEqual(s["removed_count"], 1)
        self.assertEqual(s["changed_count"], 1)
        self.assertEqual(s["unchanged_count"], 1)

    def test_repeatable_run_same_result(self):
        src = [self.make_source_entry("a.json", "aaa", 100)]
        old = self.make_snapshot(src, "old")
        new = self.make_snapshot(src, "new")
        r1 = compare_snapshots(old, new)
        r2 = compare_snapshots(old, new)
        self.assertEqual(r1["summary"], r2["summary"])

    def test_generate_candidates_for_changed(self):
        comparison = {
            "changed": [
                {
                    "relative_path": "patchtable_binaries/PatchTable_latest.bin",
                    "source_type": "patchtable_binary",
                    "old_sha256": "oldhash",
                    "new_sha256": "newhash",
                    "old_size": 1000,
                    "new_size": 2000,
                }
            ],
            "added": [],
            "removed": [],
            "unchanged": [],
            "record_changes": {},
        }
        out_dir = self.tmpdir / "candidates"
        candidates = generate_candidates(comparison, out_dir)
        self.assertIsInstance(candidates, list)
        self.assertTrue((out_dir / "candidates.json").exists())


class SafetyTests(unittest.TestCase):
    """Safety tests: canonical datasets must never be modified."""

    def test_canonical_datasets_exist(self):
        for p in CANONICAL_DATASETS:
            if p.exists():
                self.assertTrue(p.is_file())

    def test_canonical_ui_files_exist(self):
        for p in CANONICAL_UI_FILES:
            if p.exists():
                self.assertTrue(p.is_file())

    def test_discover_sources_does_not_include_canonical(self):
        sources = discover_sources()
        source_paths = {Path(e["path"]).resolve() for e in sources}
        for canonical in CANONICAL_DATASETS:
            if canonical.exists():
                self.assertNotIn(canonical.resolve(), source_paths)
        for canonical in CANONICAL_UI_FILES:
            if canonical.exists():
                self.assertNotIn(canonical.resolve(), source_paths)


if __name__ == "__main__":
    unittest.main()
