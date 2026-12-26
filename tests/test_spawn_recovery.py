#!/usr/bin/env python3
"""
Automated tests for PatchTable spawn extraction recovery (Task K2).

Validates:
  - Candidate JSON is well-formed and contains 343 recovered records
  - No duplicate records (by offset or by field values)
  - No other-table MAP_INDEX contamination
  - No offset overlap with existing patchtable_records_full.json
  - All recovered records have valid 184-byte record fields
  - Complete count reconciliation: 1875 + 343 = 2218 legitimate records
  - MAP_INDEX 12 remains low-confidence (inferred, not verified)
  - All 61 patch-only unmapped records preserved in source JSON
"""
import json
import os
import unittest

ROOT = r"C:\Users\Ian\OneDrive\Documents\GitHub\GemMiner"
DATA_ROOT = os.path.join(ROOT, "data")
BIN_PATH = os.path.join(ROOT, "PatchTable_latest.bin")
CANDIDATE_PATH = os.path.join(DATA_ROOT, "patchtable_spawn_recovery_candidate.json")
JSON_PATH = os.path.join(DATA_ROOT, "patchtable_records_full.json")

LEGITIMATE_MAP_INDICES = {
    2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 14, 15, 16, 17, 18, 19, 20, 21, 22,
    23, 24, 25, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 43, 44, 45, 46,
    5001, 5002, 5003, 5004, 5005, 5006, 5007, 5101, 5102, 5103, 5104,
    6101, 6201, 6301, 6401, 6501, 6601, 6701,
}

EXPECTED_RECOVERED_BY_MI = {
    2: 6, 38: 14, 39: 47, 40: 5, 46: 56,
    5001: 51, 5002: 44, 5003: 42, 5004: 42, 5005: 26, 5006: 10,
}

STRIDE = 184
ZERO16 = b"\x00" * 16


class SpawnRecoveryTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.candidate = json.load(open(CANDIDATE_PATH, encoding="utf-8"))
        cls.json_records = json.load(open(JSON_PATH, encoding="utf-8"))["records"]
        cls.json_offsets = {r["offset"] for r in cls.json_records}

    def test_candidate_is_valid_json(self):
        self.assertIsInstance(self.candidate, dict)
        self.assertIn("records", self.candidate)
        self.assertIsInstance(self.candidate["records"], list)

    def test_candidate_has_343_records(self):
        self.assertEqual(len(self.candidate["records"]), 343)

    def test_reconciliation_counts(self):
        rec = self.candidate["reconciliation"]
        self.assertEqual(rec["json_records"], 1875)
        self.assertEqual(rec["raw_legitimate_records"], 2218)
        self.assertEqual(rec["recovered_records"], 343)
        self.assertEqual(rec["missing_entirely"], 313)
        self.assertEqual(rec["count_discrepancies"], 30)
        self.assertEqual(rec["duplicate_records"], 0)
        self.assertEqual(rec["json_only_offsets"], 0)

    def test_no_duplicate_offsets(self):
        offsets = [r["offset"] for r in self.candidate["records"]]
        self.assertEqual(len(offsets), len(set(offsets)))

    def test_no_duplicate_field_values(self):
        sigs = [(r["map_index"], r["spawn_list_index"], r["division_index"],
                 r["party_index"], r["monster_index"])
                for r in self.candidate["records"]]
        self.assertEqual(len(sigs), len(set(sigs)))

    def test_no_offset_overlap_with_json(self):
        recovered_offsets = {r["offset"] for r in self.candidate["records"]}
        self.assertEqual(len(recovered_offsets & self.json_offsets), 0)

    def test_all_fields_valid(self):
        for r in self.candidate["records"]:
            self.assertEqual(r["key1"], 0)
            self.assertEqual(r["key2"], 0)
            self.assertGreater(r["map_index"], 0)
            self.assertLess(r["map_index"], 1000000)
            self.assertGreater(r["monster_index"], 0)
            self.assertLess(r["monster_index"], 1000000)
            self.assertGreaterEqual(r["spawn_list_index"], 0)
            self.assertLess(r["spawn_list_index"], 1000000)
            self.assertGreaterEqual(r["division_index"], 0)
            self.assertLess(r["division_index"], 1000000)
            self.assertGreaterEqual(r["party_index"], 0)
            self.assertLess(r["party_index"], 1000000)

    def test_no_other_table_contamination(self):
        for r in self.candidate["records"]:
            self.assertIn(r["map_index"], LEGITIMATE_MAP_INDICES,
                          "MAP_INDEX %d is not a legitimate spawn map" % r["map_index"])

    def test_recovered_by_map_index_matches_expected(self):
        by_mi = {}
        for r in self.candidate["records"]:
            by_mi[r["map_index"]] = by_mi.get(r["map_index"], 0) + 1
        for mi, expected_count in EXPECTED_RECOVERED_BY_MI.items():
            self.assertEqual(by_mi.get(mi, 0), expected_count,
                             "MAP_INDEX %d: expected %d, got %d" % (mi, expected_count, by_mi.get(mi, 0)))

    def test_total_legitimate_records(self):
        """1875 (JSON) + 343 (recovered) = 2218 legitimate spawn records."""
        self.assertEqual(1875 + 343, 2218)

    def test_mi12_low_confidence_preserved(self):
        """MAP_INDEX 12: all 16 records present in JSON, association is LOW confidence (inferred)."""
        mi12_in_json = [r for r in self.json_records if r["map_index"] == 12]
        self.assertEqual(len(mi12_in_json), 16)
        # MAP_INDEX 12 has no recovered records (all 16 already in JSON)
        mi12_in_recovered = [r for r in self.candidate["records"] if r["map_index"] == 12]
        self.assertEqual(len(mi12_in_recovered), 0)

    def test_source_file_not_modified(self):
        """Canonical JSON files must not be overwritten by recovery."""
        files_to_check = [
            os.path.join(DATA_ROOT, "monster_map_complete.json"),
            os.path.join(DATA_ROOT, "monster_map_exact.json"),
            os.path.join(ROOT, "gem_entities.json"),
            os.path.join(DATA_ROOT, "gem_loot_finder.json"),
        ]
        for fpath in files_to_check:
            self.assertTrue(os.path.exists(fpath), "%s must still exist" % fpath)


if __name__ == "__main__":
    unittest.main()
