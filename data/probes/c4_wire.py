#!/usr/bin/env python3
"""c4_wire.py — cJsonTable binary wire-format builder + record decoder.

Recovered from GameAssembly.dll disassembly of each table's DeserializeRecord.

READER CLASS (VERIFIED)
    BAReader  (dump.cs TypeDefIndex 8, paired with BAWriter TypeDefIndex 9)
    - memory-buffer reader (SetBuffer(byte[], offset)); NOT a file stream
    - object layout: +0x00=int32 position, +0x14=int32 size, +0x18=byte* buffer
    - virtual read methods dispatched via vtable slot (mov rax,[rdx+SLOT]; call rax)

VTABLE SLOT -> TYPE (VERIFIED from disassembled read methods)
    0x1C8  ReadBool    -> bool    1 byte
    0x1E8  ReadByte    -> byte    1 byte
    0x228  ReadInt     -> int32   4 bytes LE
    0x248  ReadLong    -> int64   8 bytes LE
    0x268  ReadFloat   -> float   4 bytes LE
    0x298  ReadString  -> string  int32 byte-length prefix + N bytes (position += N)

STRING (ReadString, RVA 0x8CD410, VERIFIED structure):
    read int32 length (ReadInt); bounds-check position+length<=size;
    decode buffer[position : position+length]; then 'add [reader+0x00], length'
    => length is a BYTE count. Decoded via a .NET Encoding (runtime static, not
    statically resolvable). Default to UTF-8 (most common for .NET table data);
    UTF-16LE is the fallback if a decoded field is mojibake.

WIRE LAYOUT: sequential little-endian; fixed fields in declaration order;
strings are length-prefixed blobs (variable), so a running cursor is required.
"""

import json
import os
import struct

DLL = r"C:\Program Files (x86)\Hanbitsoft\Granado Espada M - Sword2\GameAssembly.dll"
IMAGE_BASE = 0x180000000
HERE = os.path.dirname(os.path.abspath(__file__))
RVA_MAP = os.path.join(HERE, "c4_rva_map.json")
FIELDS_JSON = os.path.join(HERE, "c4_record_fields.json")

SLOT_TYPE = {
    0x1C8: "bool",   # 1 byte
    0x1E8: "byte",   # 1 byte
    0x228: "int32",  # 4 bytes LE
    0x248: "int64",  # 8 bytes LE
    0x268: "float",  # 4 bytes LE
    0x298: "string", # int32 length + N bytes
}

# Fields declared on the C# record (c4_record_fields.json) but NEVER serialized
# on the wire -- the deserializer reads around them. Verified per table from
# disassembly; used to align the wire contract to the record schema.
#
#   cMonsterBasicTable.RACE_TYPE  (rec_off 0x48, eNetRaceType)
#     evidence: DeserializeRecord (RVA 0x1341DB0) reads 0x44 UNIT_TYPE then
#     jumps straight to 0x4C GRADE_TYPE; no vtable read lands at 0x48. It is
#     server-side/default only, so the codec must skip it (73 wire fields, not
#     the 74 declared). ref: data/probes/c4_wire_format.txt (C10/c10b),
#     docs/resolved_findings.md
NON_WIRE_FIELDS = {
    "cMonsterBasicTable": frozenset({"RACE_TYPE"}),
}

# Decoder-side safety bound for a count-prefixed float[] field. The game reads
# the element count with no explicit cap (`for i < array.Length`), so this is
# NOT a protocol constant -- it guards against a corrupted/hostile length prefix
# allocating gigabytes. 100k floats = 400 KB, far above any real per-job table.
MAX_FLOAT_ARRAY_LEN = 100_000


# --------------------------------------------------------------------------- #
# extraction (disassembly)
# --------------------------------------------------------------------------- #
def _extract_read_sequence(table, blob=None, rva_map=None):
    from capstone import Cs, CS_ARCH_X86, CS_MODE_64
    if blob is None:
        blob = open(DLL, "rb").read()
    if rva_map is None:
        rva_map = json.load(open(RVA_MAP))
    info = rva_map["types"][table]["DeserializeRecord"][0]

    def _i(v):
        return v if isinstance(v, int) else int(v, 16)

    file_off, va = _i(info["file_offset"]), _i(info["rva"])
    md = Cs(CS_ARCH_X86, CS_MODE_64)
    try:
        insns = list(md.disasm(blob[file_off:file_off + 9000], va))
    except Exception:
        insns = []
    # bound to this method: stop at the first 'ret'
    for k, ins in enumerate(insns):
        if ins.mnemonic == "ret":
            insns = insns[:k]
            break
    import re
    slots = []
    for i, ins in enumerate(insns):
        if ins.mnemonic != "mov" or not ins.op_str.startswith("rax,"):
            continue
        m = re.search(r"\[rdx \+ (0x[0-9a-fA-F]+)\]", ins.op_str)
        if not m:
            continue
        disp = int(m.group(1), 16)
        if disp not in SLOT_TYPE:
            continue
        if any(
            i + j < len(insns) and insns[i + j].mnemonic == "call" and insns[i + j].op_str.strip() == "rax"
            for j in range(1, 4)
        ):
            slots.append(disp)
    return slots


def _load_fields_map():
    raw = json.load(open(FIELDS_JSON))
    return {e["table"]: e["fields"] for e in raw}


def get_wire_format(table, rva_map=None, fields=None):
    """Return ordered list of (field_name, wire_type) for a cJsonTable record.

    wire_type comes from the disassembly vtable slot (authoritative), and the
    field order is the record declaration order (minus non-wire fields).

    Supported layouts:
      * 1:1 linear tables: N reads == N fields (each field is one vtable read).
      * a SINGLE trailing ``float[]`` field (verified for
        cMonsterBasicTable.JOB_DAMAGE_RATE): laid out on the wire as
        ``[int32 count] + [count * float32]``. In the disasm this appears as
        the final two vtable reads -- the count read (0x228 ReadInt) and the
        loop element read (0x268 ReadSingle) -- so it is consumed as TWO reads
        but maps to ONE record field.

    Raises ValueError (unsupported) in every other case, including:
      * nested-struct (A.B) fields (e.g. cSkillBasicTable),
      * more than one array field, or a non-float[] array element type,
      * an array field that is not the last wire field,
      * the array count/element slots not being 0x228/0x268,
      * any read/field count mismatch (branched control flow).
    """
    if rva_map is None:
        rva_map = json.load(open(RVA_MAP))
    if fields is None:
        fields = _load_fields_map()[table]

    # Drop fields that are declared on the record but never serialized (verified).
    non_wire = NON_WIRE_FIELDS.get(table, frozenset())
    wire_fields = [f for f in fields if f["name"] not in non_wire]

    # Nested structs are never supported (non-trivial layout).
    structs = [f for f in wire_fields if "." in f["type"]]
    if structs:
        names = ", ".join(f"{a['name']}:{a['type']}" for a in structs)
        raise ValueError(f"struct field(s) -> {names}")

    arrays = [f for f in wire_fields if "[]" in f["type"]]
    slots = _extract_read_sequence(table, rva_map=rva_map)

    if not arrays:
        # 1:1 linear table.
        if len(slots) != len(wire_fields):
            raise ValueError(f"{len(slots)} reads != {len(wire_fields)} fields "
                             f"(branched control flow; needs control-flow analysis)")
        return [(f["name"], SLOT_TYPE[s]) for f, s in zip(wire_fields, slots)]

    # --- single trailing float[] array field (cMonsterBasicTable) ---
    if len(arrays) != 1:
        names = ", ".join(f"{a['name']}:{a['type']}" for a in arrays)
        raise ValueError(f"multiple array field(s) -> {names}")
    arr = arrays[0]
    if arr["type"] != "float[]":
        raise ValueError(f"array element type {arr['type']!r} unsupported "
                         f"(only float[] verified)")
    if wire_fields[-1]["name"] != arr["name"]:
        raise ValueError(f"array field {arr['name']} is not the last wire field "
                         f"-> unsupported")

    n_scalar = len(wire_fields) - 1
    # The array contributes exactly two reads: the int32 count + the float element.
    if len(slots) != n_scalar + 2:
        raise ValueError(f"{len(slots)} reads != {n_scalar} scalars + 2 array reads "
                         f"(count+element); unexpected array layout")
    count_slot, elem_slot = slots[-2], slots[-1]
    if SLOT_TYPE.get(count_slot) != "int32":
        raise ValueError(f"array count slot {count_slot:#x} != ReadInt 0x228")
    if SLOT_TYPE.get(elem_slot) != "float":
        raise ValueError(f"array element slot {elem_slot:#x} != ReadSingle 0x268")

    wf = [(f["name"], SLOT_TYPE[s]) for f, s in zip(wire_fields[:n_scalar], slots[:n_scalar])]
    wf.append((arr["name"], "float[]"))
    return wf


# --------------------------------------------------------------------------- #
# decode / encode
# --------------------------------------------------------------------------- #
def read_value(pos, ftype, data, encoding="utf-8"):
    if ftype == "bool":
        return bool(data[pos]), pos + 1
    if ftype == "byte":
        return data[pos], pos + 1
    if ftype == "int32":
        return struct.unpack_from("<i", data, pos)[0], pos + 4
    if ftype == "int64":
        return struct.unpack_from("<q", data, pos)[0], pos + 8
    if ftype == "float":
        return struct.unpack_from("<f", data, pos)[0], pos + 4
    if ftype == "string":
        n = struct.unpack_from("<i", data, pos)[0]
        raw = data[pos + 4: pos + 4 + n]
        return raw.decode(encoding, "replace"), pos + 4 + n
    if ftype == "float[]":
        n = struct.unpack_from("<i", data, pos)[0]
        if n < 0:
            raise ValueError(f"float[] count is negative ({n}) at offset {pos}")
        if n > MAX_FLOAT_ARRAY_LEN:
            raise ValueError(f"float[] count excessive ({n} > {MAX_FLOAT_ARRAY_LEN}) "
                             f"at offset {pos}")
        need = 4 + 4 * n
        if pos + need > len(data):
            raise ValueError(f"float[] truncated at offset {pos}: need {need} bytes, "
                             f"have {len(data) - pos}")
        if n == 0:
            return [], pos + 4
        return list(struct.unpack_from(f"<{n}f", data, pos + 4)), pos + 4 + 4 * n
    raise ValueError(f"unknown wire type {ftype}")


def write_value(buf, ftype, value, encoding="utf-8"):
    if ftype == "bool":
        buf.append(1 if value else 0)
    elif ftype == "byte":
        buf.append(int(value) & 0xFF)
    elif ftype == "int32":
        buf += struct.pack("<i", int(value))
    elif ftype == "int64":
        buf += struct.pack("<q", int(value))
    elif ftype == "float":
        buf += struct.pack("<f", float(value))
    elif ftype == "string":
        raw = str(value).encode(encoding)
        buf += struct.pack("<i", len(raw)) + raw
    elif ftype == "float[]":
        seq = [] if value is None else list(value)
        n = len(seq)
        if n > MAX_FLOAT_ARRAY_LEN:
            raise ValueError(f"float[] length excessive ({n} > {MAX_FLOAT_ARRAY_LEN})")
        buf += struct.pack("<i", n)
        if n:
            buf += struct.pack(f"<{n}f", *seq)
    else:
        raise ValueError(f"unknown wire type {ftype}")


def decode_record(wire_format, data, offset=0, encoding="utf-8"):
    """Decode one record. Returns (dict, new_offset)."""
    pos = offset
    out = {}
    for name, ftype in wire_format:
        val, pos = read_value(pos, ftype, data, encoding)
        out[name] = val
    return out, pos


def encode_record(wire_format, values, encoding="utf-8"):
    """Encode a dict of values (in wire order) into a record byte blob."""
    buf = bytearray()
    for name, ftype in wire_format:
        write_value(buf, ftype, values.get(name), encoding)
    return bytes(buf)


# --------------------------------------------------------------------------- #
# self-test: build wire format for every 1:1 table + a round-trip check
# --------------------------------------------------------------------------- #
def _synthetic_sample(wire_format):
    """Build a value dict exercising every wire type present in wire_format."""
    vals = {}
    for i, (name, t) in enumerate(wire_format):
        if t == "bool":
            vals[name] = (i % 2) == 0
        elif t == "byte":
            vals[name] = 7
        elif t == "int32":
            vals[name] = 1000 + i
        elif t == "int64":
            vals[name] = (1 << 40) + i
        elif t == "float":
            vals[name] = 1.5 + (i % 8) * 0.25  # all exactly representable in f32
        elif t == "string":
            vals[name] = f"key_{i}"
        elif t == "float[]":
            vals[name] = [0.25, 1.0, 2.5, 3.75, 4.0]  # all exactly representable
        else:
            raise ValueError(f"no synthetic value for wire type {t}")
    return vals


def _rt_equal(t, a, b):
    """Value equality tolerant of float32 round-trip for float / float[]."""
    if t == "float":
        return abs(a - b) < 1e-4
    if t == "float[]":
        return len(a) == len(b) and all(abs(x - y) < 1e-4 for x, y in zip(a, b))
    return a == b


def main():
    rva_map = json.load(open(RVA_MAP))
    fields_map = _load_fields_map()
    print("=== cJsonTable wire formats (recovered from disassembly) ===")
    for table, fields in fields_map.items():
        try:
            wf = get_wire_format(table, rva_map=rva_map, fields=fields)
            from collections import Counter
            c = Counter(t for _, t in wf)
            sig = " ".join(f"{k}:{v}" for k, v in c.items())
            # cross-check C# declared type vs disassembly wire type (by NAME, so
            # non-wire fields like RACE_TYPE are skipped and order shift can't
            # mispair a C# type with the wrong wire slot).
            wmap = dict(wf)
            warn = []
            for f in fields:
                if f["name"] not in wmap:
                    continue  # non-wire field (e.g. cMonsterBasicTable.RACE_TYPE)
                expected = _cs_to_wire(f["type"])
                if expected and expected != wmap[f["name"]]:
                    warn.append(f"{f['name']}:{f['type']}->{wmap[f['name']]}")
            flag = f"  [CS-type mismatch: {', '.join(warn)}]" if warn else ""
            print(f"  {table:24} {len(wf):2d} fields   [{sig}]{flag}")
        except ValueError as e:
            print(f"  {table:24} SPECIAL: {e}")

    ok_all = True

    # --- round-trip: cDropTable (1:1 linear) ---
    wf = get_wire_format("cDropTable")
    sample = {
        "DROP_INDEX": 1234567, "SUB_KEY": 88, "DROP_TYPE": 1,
        "DATE_START": "2024-01-01 00:00:00", "DATE_END": "2025-12-31 23:59:59",
        "CONTRIBUTION_MIN_RANKING": 10.5, "CONTRIBUTION_MAX_RANKING": 99.25,
        "DROP_RATE": 5000, "DROP_MIN_STACK_COUNT": 1, "DROP_MAX_STACK_COUNT": 999,
        "SHOW_ITEM_COUNT": 3,
    }
    for i in range(1, 11):
        sample[f"DROP_ITEM_INDEX_{i:02d}"] = 100 + i
    enc = encode_record(wf, sample)
    dec, end = decode_record(wf, enc)
    ok = all(_rt_equal(t, sample[n], dec[n]) for n, t in wf) and end == len(enc)
    print("\n=== round-trip (cDropTable, 1:1) ===")
    print(f"  encoded {len(enc)} bytes -> decoded {len(dec)} fields, offset={end}/{len(enc)}")
    print(f"  RESULT: {'PASS' if ok else 'FAIL'}")
    ok_all = ok_all and ok

    # --- round-trip: cMonsterBasicTable (72 scalar + trailing float[]) ---
    wf = get_wire_format("cMonsterBasicTable")
    assert len(wf) == 73, f"expected 73 wire fields, got {len(wf)}"
    assert wf[-1] == ("JOB_DAMAGE_RATE", "float[]"), wf[-1]
    assert not any(n == "RACE_TYPE" for n, _ in wf), "RACE_TYPE must be excluded"
    sample = _synthetic_sample(wf)
    enc = encode_record(wf, sample)
    dec, end = decode_record(wf, enc)
    ok = all(_rt_equal(t, sample[n], dec[n]) for n, t in wf) and end == len(enc)
    print("\n=== round-trip (cMonsterBasicTable, 72 scalar + float[]) ===")
    print(f"  {len(wf)} wire fields (RACE_TYPE excluded); JOB_DAMAGE_RATE={sample['JOB_DAMAGE_RATE']}")
    print(f"  encoded {len(enc)} bytes -> decoded {len(dec)} fields, offset={end}/{len(enc)}")
    print(f"  RESULT: {'PASS' if ok else 'FAIL'}")
    ok_all = ok_all and ok

    # --- float[] length validation (negative / excessive / truncated / oversized) ---
    print("\n=== float[] length validation ===")
    def _rejects(fn):
        try:
            fn()
            return False
        except ValueError:
            return True
    print(f"  negative count rejected:     {'PASS' if _rejects(lambda: read_value(0, 'float[]', struct.pack('<i', -1))) else 'FAIL'}")
    print(f"  excessive count rejected:    {'PASS' if _rejects(lambda: read_value(0, 'float[]', struct.pack('<i', MAX_FLOAT_ARRAY_LEN + 1))) else 'FAIL'}")
    print(f"  truncated payload rejected:  {'PASS' if _rejects(lambda: read_value(0, 'float[]', struct.pack('<i', 5) + struct.pack('<2f', 1.0, 2.0))) else 'FAIL'}")
    print(f"  oversized encode rejected:   {'PASS' if _rejects(lambda: write_value(bytearray(), 'float[]', [0.0] * (MAX_FLOAT_ARRAY_LEN + 1))) else 'FAIL'}")
    empty_ok = decode_record([("A", "float[]")], struct.pack("<i", 0))[0]["A"] == []
    print(f"  empty array (count=0):       {'PASS' if empty_ok else 'FAIL'}")
    ok_all = ok_all and empty_ok

    print(f"\n=== OVERALL: {'PASS' if ok_all else 'FAIL'} ===")
    return ok_all


def _cs_to_wire(cs):
    cs = cs.lower()
    if cs in ("long", "ulong"):
        return "int64"
    if cs in ("int", "uint"):
        return "int32"
    if cs == "float":
        return "float"
    if cs == "bool":
        return "bool"
    if cs == "string":
        return "string"
    if cs == "byte":
        return "byte"
    return None  # enum / unknown - wire type decided by disassembly slot


if __name__ == "__main__":
    main()