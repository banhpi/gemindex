#!/usr/bin/env python3
r"""
tools/validate_table_wire_formats.py

K39: Table Wire Format Validation.

Validates all tables in c4_record_fields.json for wire-format constructibility,
scalar-only compatibility (K35), and round-trip consistency (K36). Produces a
JSON validation report at data/reports/K39_WIRE_VALIDATION.json.

Read-only: imports c4_wire.py and k35_complex_wire.py without modification.
"""

from __future__ import annotations

import json
import os
import sys
from typing import Any

_PROBE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "probes")
if _PROBE_DIR not in sys.path:
    sys.path.insert(0, _PROBE_DIR)

import c4_wire
import k35_complex_wire as kw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPORT_PATH = os.path.join(ROOT, "data", "reports", "K39_WIRE_VALIDATION.json")

FIELD_TYPE_DEFAULTS = {
    "string": "sample",
    "bool": True,
    "byte": 1,
    "float": 1.0,
    "int32": 42,
    "int64": 42,
}


def close(a: float, b: float, tol: float = 1e-5) -> bool:
    return abs(float(a) - float(b)) <= tol


def build_sample_values(wf: list[tuple[str, str]]) -> dict[str, Any]:
    """Build a minimal sample values dict for a wire format."""
    values: dict[str, Any] = {}
    for name, ftype in wf:
        values[name] = FIELD_TYPE_DEFAULTS.get(ftype, 42)
    return values


def validate_table(table: str, fields_map: dict[str, list[dict]]) -> dict[str, Any]:
    """Validate a single table's wire format. Returns a result dict."""
    fields = fields_map.get(table)
    if fields is None:
        return {
            "table": table,
            "status": "NOT_IN_FIELDS_MAP",
            "scalar_only": None,
            "wire_format_constructible": False,
            "round_trip_ok": False,
            "field_count": 0,
            "complex_fields": [],
            "reason": "table not found in c4_record_fields.json",
            "error": None,
        }

    # K35: scalar-only check
    cls = kw.classify_table_layout(table, fields_map=fields_map)
    scalar_only = cls["supported"]
    complex_fields = [
        {"name": f["name"], "type": f["type"], "offset": f.get("off", "?")}
        for f in cls["array_struct_fields"]
    ]

    # Wire format constructibility
    try:
        wf = c4_wire.get_wire_format(table)
        constructible = True
        wf_error = None
    except ValueError as e:
        constructible = False
        wf_error = str(e)
        wf = []

    # Round-trip
    round_trip_ok = False
    rt_error = None
    if constructible:
        try:
            values = build_sample_values(wf)
            enc = c4_wire.encode_record(wf, values)
            dec, end = c4_wire.decode_record(wf, enc)
            if end != len(enc):
                rt_error = f"offset mismatch {end}/{len(enc)}"
            else:
                all_ok = True
                for name, ftype in wf:
                    expected = values[name]
                    actual = dec[name]
                    if ftype == "float":
                        if not close(expected, actual):
                            all_ok = False
                            rt_error = f"float mismatch {name}: {expected} != {actual}"
                            break
                    elif expected != actual:
                        all_ok = False
                        rt_error = f"value mismatch {name}: {expected} != {actual}"
                        break
                round_trip_ok = all_ok
        except Exception as e:
            rt_error = str(e)

    status = "VALID" if (scalar_only and constructible and round_trip_ok) else "REVIEW"
    if not scalar_only:
        status = "UNSUPPORTED_LAYOUT"
    elif not constructible:
        status = "BRANCHED_CONTROL_FLOW"

    return {
        "table": table,
        "status": status,
        "scalar_only": scalar_only,
        "wire_format_constructible": constructible,
        "round_trip_ok": round_trip_ok,
        "field_count": len(fields),
        "wire_format_field_count": len(wf) if wf else 0,
        "complex_fields": complex_fields,
        "reason": cls["reason"],
        "evidence": cls["evidence"],
        "error": wf_error or rt_error,
    }


def main() -> int:
    fields_map = c4_wire._load_fields_map()
    results: list[dict[str, Any]] = []

    for table in sorted(fields_map.keys()):
        result = validate_table(table, fields_map)
        results.append(result)

    # Summary
    total = len(results)
    valid = sum(1 for r in results if r["status"] == "VALID")
    review = sum(1 for r in results if r["status"] == "REVIEW")
    unsupported = sum(1 for r in results if r["status"] == "UNSUPPORTED_LAYOUT")
    branched = sum(1 for r in results if r["status"] == "BRANCHED_CONTROL_FLOW")
    not_in_map = sum(1 for r in results if r["status"] == "NOT_IN_FIELDS_MAP")

    report = {
        "task": "K39: Table Wire Format Validation",
        "generated": "2026-12-20T00:00:00Z",
        "mode": "read-only validation",
        "summary": {
            "total_tables": total,
            "valid": valid,
            "review": review,
            "unsupported_layout": unsupported,
            "branched_control_flow": branched,
            "not_in_fields_map": not_in_map,
        },
        "tables": results,
    }

    os.makedirs(os.path.dirname(REPORT_PATH), exist_ok=True)
    with open(REPORT_PATH, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    # Print summary
    print(f"K39 Table Wire Format Validation")
    print(f"  Total tables: {total}")
    print(f"  Valid: {valid}")
    print(f"  Review: {review}")
    print(f"  Unsupported layout: {unsupported}")
    print(f"  Branched control flow: {branched}")
    print(f"  Not in fields map: {not_in_map}")
    print(f"\nReport written to: {REPORT_PATH}")

    for r in results:
        flag = {
            "VALID": "OK",
            "REVIEW": "REVIEW",
            "UNSUPPORTED_LAYOUT": "UNSUPPORTED",
            "BRANCHED_CONTROL_FLOW": "BRANCHED",
            "NOT_IN_FIELDS_MAP": "NOT_IN_MAP",
        }.get(r["status"], r["status"])
        extra = ""
        if r["error"]:
            extra = f" — {r['error'][:80]}"
        print(f"  {r['table']:28} [{flag}] {extra}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
