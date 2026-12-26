#!/usr/bin/env python3
r"""
tests/test_k39_wire_validation.py

K39: Table Wire Format Validation Tests.

Tests the validate_table_wire_formats.py tool logic independently:
  - All tables classified correctly (scalar vs unsupported)
  - Wire format constructibility for linear tables
  - Round-trip consistency for constructible tables
  - Report JSON structure
"""

import json
import os
import sys
import unittest

_PROBE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "probes")
if _PROBE_DIR not in sys.path:
    sys.path.insert(0, _PROBE_DIR)

import c4_wire
import k35_complex_wire as kw


class TestTableClassification(unittest.TestCase):
    """All tables in fields map are classified correctly."""

    def test_supported_tables(self):
        fields_map = c4_wire._load_fields_map()
        supported = ["cDropTable", "cStringTable", "cEventItemTable", "cLevelDropTable"]
        for table in supported:
            cls = kw.classify_table_layout(table, fields_map=fields_map)
            self.assertTrue(cls["supported"], f"{table} should be supported")
            self.assertEqual(cls["evidence"], "DISASSEMBLY_VERIFIED")
            self.assertEqual(cls["array_struct_fields"], [])

    def test_unsupported_tables(self):
        fields_map = c4_wire._load_fields_map()
        unsupported = ["cMonsterBasicTable", "cSkillBasicTable"]
        for table in unsupported:
            cls = kw.classify_table_layout(table, fields_map=fields_map)
            self.assertFalse(cls["supported"], f"{table} should be unsupported")
            self.assertEqual(cls["evidence"], "DISASSEMBLY_VERIFIED_UNSUPPORTED")
            self.assertGreater(len(cls["array_struct_fields"]), 0)


class TestWireFormatConstructibility(unittest.TestCase):
    """Wire format constructibility for all tables."""

    def test_constructible_tables(self):
        constructible = ["cDropTable", "cStringTable", "cEventItemTable", "cLevelDropTable"]
        for table in constructible:
            wf = c4_wire.get_wire_format(table)
            self.assertGreater(len(wf), 0, f"{table} should have wire format fields")

    def test_branched_tables(self):
        """cCharacterBasicTable and cStanceBasicTable have branched control flow."""
        branched = ["cCharacterBasicTable", "cStanceBasicTable"]
        for table in branched:
            with self.assertRaises(ValueError):
                c4_wire.get_wire_format(table)


class TestRoundTripConsistency(unittest.TestCase):
    """Round-trip consistency for all constructible tables."""

    def test_round_trip_all_constructible(self):
        constructible = ["cDropTable", "cStringTable", "cEventItemTable", "cLevelDropTable"]
        for table in constructible:
            wf = c4_wire.get_wire_format(table)
            values = {}
            for name, ftype in wf:
                if ftype == "string":
                    values[name] = "sample"
                elif ftype == "bool":
                    values[name] = True
                elif ftype == "byte":
                    values[name] = 1
                elif ftype == "float":
                    values[name] = 1.0
                else:
                    values[name] = 42
            enc = c4_wire.encode_record(wf, values)
            dec, end = c4_wire.decode_record(wf, enc)
            self.assertEqual(end, len(enc), f"{table}: offset mismatch")
            for name, ftype in wf:
                expected = values[name]
                actual = dec[name]
                if ftype == "float":
                    self.assertAlmostEqual(expected, actual, places=5,
                                           msg=f"{table}.{name}: {expected} != {actual}")
                else:
                    self.assertEqual(expected, actual,
                                     msg=f"{table}.{name}: {expected} != {actual}")


class TestReportStructure(unittest.TestCase):
    """K39 validation report JSON structure."""

    def test_report_exists(self):
        report_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "data", "reports", "K39_WIRE_VALIDATION.json"
        )
        self.assertTrue(os.path.isfile(report_path), f"Report not found: {report_path}")

    def test_report_has_required_keys(self):
        report_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "data", "reports", "K39_WIRE_VALIDATION.json"
        )
        if not os.path.isfile(report_path):
            self.skipTest("Report not yet generated")
        with open(report_path, encoding="utf-8") as f:
            report = json.load(f)
        self.assertIn("task", report)
        self.assertIn("summary", report)
        self.assertIn("tables", report)
        self.assertIn("total_tables", report["summary"])
        self.assertIsInstance(report["tables"], list)
        for entry in report["tables"]:
            self.assertIn("table", entry)
            self.assertIn("status", entry)
            self.assertIn("scalar_only", entry)
            self.assertIn("wire_format_constructible", entry)
            self.assertIn("round_trip_ok", entry)
            self.assertIn(entry["status"], ["VALID", "REVIEW", "UNSUPPORTED_LAYOUT",
                                              "BRANCHED_CONTROL_FLOW", "NOT_IN_FIELDS_MAP"])


if __name__ == "__main__":
    unittest.main()
