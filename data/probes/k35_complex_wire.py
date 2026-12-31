#!/usr/bin/env python3
r"""
data/probes/k35_complex_wire.py

K35: Complex Binary Serialization — array and nested-structure wire-format research.

This module investigates cJsonTable array (T[]) and nested-struct (A.B) field
serialization using native disassembly evidence from GameAssembly.dll.

ISOLATION: This file does NOT modify data/probes/c4_wire.py or any Cline-owned file.
It imports c4_wire.py read-only and adds complex-layout detection on top.

KEY FINDING (from native disassembly of cMonsterBasicTable / cSkillBasicTable
DeserializeRecord + SerializeRecord):

  The native code does NOT serialize array (T[]) or nested-struct (A.B) fields
  as part of the cJsonTable wire format:

  - cSkillBasicTable.DeserializeRecord reads only scalar fields through
    SKILL_USE_UI (offset 0x98). The declared fields targetOrderCondition (struct,
    off 0xA0), COMBO_COUNT_LIST_ARRAY / CAST_FIRE_TIME_ARRAY / COMBO_HIT_TYPE_ARRAY /
    COMBO_FX_TYPE_ARRAY (int[], offs 0xA8-0xC0) and COMBO_COUNT_LIST_MAX (int, off 0xC8)
    are NOT read by DeserializeRecord.

  - cSkillBasicTable.SerializeRecord similarly writes only scalars through
    SKILL_USE_UI (offset 0x98). The array and struct fields are NOT written.

  - cMonsterBasicTable.DeserializeRecord reads an int32 count near JOB_DAMAGE_RATE
    (offset 0x190) but calls a non-vtable address (0x1807e7ed0) that is not a real
    array reader (disassembly shows loopne/add/jmp, no buffer reads). SerializeRecord
    writes JOB_DAMAGE_RATE using the int64 writer slot (0x298) — a single 8-byte value,
    NOT a float[]. Serialize and Deserialize are NOT symmetric for this field.

CONCLUSION: Arrays and nested structures are UNSUPPORTED in the cJsonTable wire
format. Only scalar-only (1:1) layouts are established by evidence. This module
detects array/struct fields and raises descriptive errors when they are encountered.

Wire types (from c4_wire.py, verified):
  0x1C8 bool/byte (1 byte), 0x1E8 byte/enum (1 byte), 0x228 int32 (4 LE),
  0x248 int64 (8 LE), 0x268 float (4 LE), 0x298 string (int32 length + payload)
"""

from __future__ import annotations

import json
import os
import struct
import sys
from typing import Any

# Allow import of c4_wire from the same directory
_PROBE_DIR = os.path.dirname(os.path.abspath(__file__))
if _PROBE_DIR not in sys.path:
    sys.path.insert(0, _PROBE_DIR)

import c4_wire  # noqa: E402  (read-only import of Cline-owned probe)

# --------------------------------------------------------------------------- #
# Array / struct field detection
# --------------------------------------------------------------------------- #

def has_array_or_struct_fields(table: str, fields_map: dict[str, list[dict]] | None = None) -> bool:
    """Return True if the table declares any array (T[]) or nested-struct (A.B) fields.

    These layouts are NOT supported by the verified wire format. The native
    DeserializeRecord/SerializeRecord do not serialize them.
    """
    if fields_map is None:
        fields_map = c4_wire._load_fields_map()
    fields = fields_map.get(table)
    if fields is None:
        return False
    for f in fields:
        ft = f.get("type", "")
        if "[]" in ft or "." in ft:
            return True
    return False


def array_struct_fields(table: str, fields_map: dict[str, list[dict]] | None = None) -> list[dict]:
    """Return the list of array/struct field declarations for a table."""
    if fields_map is None:
        fields_map = c4_wire._load_fields_map()
    fields = fields_map.get(table)
    if fields is None:
        return []
    return [
        f for f in fields
        if "[]" in f.get("type", "") or "." in f.get("type", "")
    ]


# --------------------------------------------------------------------------- #
# Wire format classification
# --------------------------------------------------------------------------- #

def classify_table_layout(table: str, fields_map: dict[str, list[dict]] | None = None) -> dict[str, Any]:
    """Classify a table's wire-layout support status.

    Returns:
        {
            "table": str,
            "supported": bool,          # True = scalar-only, supported by evidence
            "reason": str,              # Human-readable explanation
            "array_struct_fields": list, # Declared array/struct fields (if any)
            "field_count": int,          # Total declared fields
            "evidence": str,             # Evidence strength classification
        }
    """
    if fields_map is None:
        fields_map = c4_wire._load_fields_map()

    fields = fields_map.get(table)
    if fields is None:
        return {
            "table": table,
            "supported": False,
            "reason": f"table '{table}' not found in fields map",
            "array_struct_fields": [],
            "field_count": 0,
            "evidence": "UNRESOLVED",
        }

    complex_fields = array_struct_fields(table, fields_map=fields_map)

    if complex_fields:
        names = ", ".join(f"{f['name']}:{f['type']}" for f in complex_fields)
        return {
            "table": table,
            "supported": False,
            "reason": (
                f"array/struct field(s) not supported by verified wire format: {names}. "
                f"Native DeserializeRecord/SerializeRecord do not serialize these layouts "
                f"(disassembly evidence: reader stops before array/struct fields; writer "
                f"treats array reference as single int64, not element data)."
            ),
            "array_struct_fields": complex_fields,
            "field_count": len(fields),
            "evidence": "DISASSEMBLY_VERIFIED_UNSUPPORTED",
        }

    return {
        "table": table,
        "supported": True,
        "reason": "scalar-only layout; supported by verified wire format",
        "array_struct_fields": [],
        "field_count": len(fields),
        "evidence": "DISASSEMBLY_VERIFIED",
    }


# --------------------------------------------------------------------------- #
# Decode / encode with complex-layout rejection
# --------------------------------------------------------------------------- #

def decode_record(wire_format: list[tuple[str, str]], data: bytes, offset: int = 0,
                  encoding: str = "utf-8") -> tuple[dict, int]:
    """Decode one record, rejecting any array/struct wire types.

    Raises ValueError with a descriptive message if wire_format contains
    array or struct wire types (not established by evidence).
    """
    for name, ftype in wire_format:
        if "[]" in ftype or "." in ftype:
            raise ValueError(
                f"unsupported wire type '{ftype}' for field '{name}': "
                f"array and nested-struct layouts are not established by "
                f"native disassembly evidence. Only scalar wire types are "
                f"supported: bool, byte, int32, int64, float, string."
            )
    return c4_wire.decode_record(wire_format, data, offset=offset, encoding=encoding)


def encode_record(wire_format: list[tuple[str, str]], values: dict,
                  encoding: str = "utf-8") -> bytes:
    """Encode one record, rejecting any array/struct wire types.

    Raises ValueError with a descriptive message if wire_format contains
    array or struct wire types (not established by evidence).
    """
    for name, ftype in wire_format:
        if "[]" in ftype or "." in ftype:
            raise ValueError(
                f"unsupported wire type '{ftype}' for field '{name}': "
                f"array and nested-struct layouts are not established by "
                f"native disassembly evidence. Only scalar wire types are "
                f"supported: bool, byte, int32, int64, float, string."
            )
    return c4_wire.encode_record(wire_format, values, encoding=encoding)


# --------------------------------------------------------------------------- #
# Self-test / demonstration
# --------------------------------------------------------------------------- #

def _demonstrate() -> None:
    """Print classification for all tables in the fields map."""
    fields_map = c4_wire._load_fields_map()
    print("=== K35 Complex Wire Format — Table Layout Classification ===")
    print()
    for entry in fields_map:
        table = entry["table"]
        result = classify_table_layout(table, fields_map=fields_map)
        status = "SUPPORTED" if result["supported"] else "UNSUPPORTED"
        print(f"  {table:28} [{status}]  {result['reason'][:80]}")
        if result["array_struct_fields"]:
            for f in result["array_struct_fields"]:
                print(f"    - {f['name']}: {f['type']}  (offset {f.get('off', '?')})")


if __name__ == "__main__":
    _demonstrate()
