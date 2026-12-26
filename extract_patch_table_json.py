#!/usr/bin/env python3
"""
extract_patch_table_json.py
===========================
Turn the extracted PatchTable TLV blob (PatchTable_latest.bin, magic d3 01 00 00)
into structured, UI-consumable JSON.

Format (confirmed by byte inspection, see PROGRESS.md / inspect_tlv.py):
  The TLV is a C# reflection-serialized object graph. Records are keyed by a
  stable anchor:

      [u8 keylen][KEY_utf8]   followed by   [value object]

  where KEY is an ALL-CAPS identifier containing at least one underscore, e.g.
      PLAY_CHARACTER_SIGHT_RANGE, ITEM_NAME_CONS_BUFF_4020210001,
      ITEM_UPGRADE_TYPE2_01, COLONYWAR_RESPAWN_COOLTIME, MONSTER_*, SPAWN_* ...

  String tokens are length-prefixed with a LEB128 varint (NOT a single byte):
      [varint length][UTF-8 bytes]
  (e.g. `a1 02` -> 0x0A1 & 0x02<<7 = 289). A record whose value is a CONTIGUOUS
  run of such frames (e.g. an item/monster name, or a localized description in
  EN/KO/ID/JP/ES/TH/...) is a localized string list. Other records carry a
  typed numeric/enum payload (Int32/Int64/float, rarity code, sprite ref) whose
  "envelope" differs per class.

Because that numeric envelope differs per record class, this tool is deliberately
FORMAT-TOLERANT rather than over-fitted to one shape (so it survives client
updates). It:
  1. Finds every [u8 keylen][ALL_CAPS_KEY_with_underscore] anchor (the spine).
  2. For each record (key + value region up to the next anchor):
       - extracts the CONTIGUOUS prefix of well-formed [varint][utf8] string
         frames (the localized text, in order), stopping at the first gap
         (so spurious 2-char frames inside binary data are NOT picked up);
       - keeps the remaining non-string payload as lossless `value_hex` for
         later rate/int calibration (IDs, weights, rarity codes).
  3. Emits patchtable_parsed.json ready for the gem_companion loot-finder UI.

Usage:
    python extract_patch_table_json.py                # full parse -> patchtable_parsed.json
    python extract_patch_table_json.py --limit 40     # first N records only (quick test)
    python extract_patch_table_json.py --show 5       # print N sample records
    python extract_patch_table_json.py --no-hex       # omit value_hex (smaller output)
    python extract_patch_table_json.py --classes item,monster,spawn/map,item_other,config/typed,rarity
    python extract_patch_table_json.py --out out.json

Stdout: a <=25-line summary. Details -> stderr.
"""
import argparse
import json
import os
import re
import sys
from collections import Counter

# ---- Config (override with CLI flags) --------------------------------------
_HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_IN = os.path.join(_HERE, "PatchTable_latest.bin")
DEFAULT_OUT = os.path.join(_HERE, "patchtable_parsed.json")

# Anchor = ALL-CAPS / digits / underscore with >=1 underscore; the byte right
# before the run MUST equal the run length (the [u8 keylen] prefix). Requiring an
# underscore excludes type/rarity tags (STRING, INT32, SINGLE, UNIQUE, RARE) and
# .NET names (System.Int64), which have no underscore.
KEY_RE = re.compile(rb"[A-Z][A-Z0-9_]{5,250}")
KEY_MIN = 6
KEY_MAX = 255

STR_MIN = 1          # min bytes for a string token
STR_MAX = 8192       # max bytes for a single string token (descriptions can be long)
HEX_PAYLOAD_CAP = 128  # max bytes of the non-string value payload kept as hex
STRINGS_CAP = 64     # cap strings per record (safety)
VARINT_MAX_BYTES = 5 # max bytes a length varint may consume


def read_varint(data, i, max_bytes=VARINT_MAX_BYTES):
    """Read a LEB128 unsigned varint starting at i. Return (value, next_i).
    Return (None, i) if it would exceed max_bytes or run off the end."""
    v = 0
    sh = 0
    j = i
    while True:
        if j >= len(data) or (j - i) >= max_bytes:
            return None, i
        b = data[j]
        j += 1
        v |= (b & 0x7f) << sh
        sh += 7
        if not (b & 0x80):
            return v, j


def log_err(msg):
    sys.stderr.write(msg + "\n")
    sys.stderr.flush()


def find_anchors(data):
    """Return [(keylen_off, key_off, key_str)] in file order, non-overlapping.

    A candidate is the maximal ALL-CAPS/digit/underscore run; it is accepted as a
    record anchor only if the byte immediately before the run equals the run length.
    """
    anchors = []
    for m in KEY_RE.finditer(data):
        start = m.start()
        if start == 0:
            continue
        L = data[start - 1]
        run = m.group()
        rlen = len(run)
        if not (KEY_MIN <= rlen <= KEY_MAX):
            continue
        if L != rlen:
            continue
        if b"_" not in run:
            continue
        anchors.append((start - 1, start, run.decode("latin1")))
    return anchors


def _is_text(s):
    """Accept a decoded utf8 chunk as a string token if it is genuinely textual."""
    if not s:
        return False
    if any(ord(c) < 9 or (10 < ord(c) < 32) for c in s):   # control chars
        return False
    return any(c.isalpha() for c in s)


def extract_record(region):
    """Parse a record's value region.

    A value is treated as a list of localized strings only when it is a
    CONTIGUOUS prefix of [varint-length][utf8] frames starting at offset 0.
    We stop at the first gap; whatever follows (typed ints/floats/enum codes)
    is kept as lossless hex for later calibration. Reading the contiguous
    prefix (instead of byte-walking) avoids the spurious 2-char frames that
    appear inside binary data.

    Returns (strings, value_hex)."""
    strings = []
    i = 0
    n = len(region)
    while i < n and len(strings) < STRINGS_CAP:
        L, Lend = read_varint(region, i)
        if (L is None) or not (STR_MIN <= L <= STR_MAX) or (Lend + L > n):
            break
        try:
            s = region[Lend:Lend + L].decode("utf-8")
        except UnicodeDecodeError:
            break
        if not _is_text(s):
            break
        strings.append(s)
        i = Lend + L
    # Remaining payload = typed/binary value (ints, floats, enum codes) -> hex.
    payload = region[i:]
    value_hex = payload[:HEX_PAYLOAD_CAP].hex() if payload else None
    return strings, value_hex


def classify(key, strings):
    """Heuristic class from key prefix + first token (type/rarity tag)."""
    k = key
    tag = strings[0] if strings else None
    if k.startswith("ITEM_NAME_"):
        return "item"
    if k.startswith("ITEM_"):
        return "item_other"
    if k.startswith("MONSTER_") or k.startswith("MOB_"):
        return "monster"
    if k.startswith("SPAWN_") or k.startswith("COLONYWAR_") or k.startswith("MAP_"):
        return "spawn/map"
    if tag in ("STRING", "INT32", "INT64", "BOOL", "FLOAT", "DOUBLE", "SYSTEM.INT64"):
        return "config/typed"
    if tag in ("SINGLE", "RARE", "UNIQUE", "COMMON", "EPIIC"):
        return "rarity"
    return "other"


def main():
    global KEY_MIN, KEY_MAX
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--in", dest="inp", default=DEFAULT_IN, help="input TLV .bin")
    ap.add_argument("--out", default=DEFAULT_OUT, help="output .json path")
    ap.add_argument("--limit", type=int, default=0, help="only process first N records (0=all)")
    ap.add_argument("--show", type=int, default=0, help="print N sample records to stdout")
    ap.add_argument("--no-hex", action="store_true",
                    help="omit value_hex (smaller output; skip int calibration data)")
    ap.add_argument("--classes", default="",
                    help="comma-separated classes to keep (item,monster,spawn/map,config/typed,"
                         "rarity,item_other,other). default=all")
    ap.add_argument("--min-key-len", type=int, default=KEY_MIN)
    ap.add_argument("--max-key-len", type=int, default=KEY_MAX)
    args = ap.parse_args()

    KEY_MIN = args.min_key_len
    KEY_MAX = args.max_key_len
    want_hex = not args.no_hex
    want_classes = {c.strip() for c in args.classes.split(",") if c.strip()} if args.classes else None

    with open(args.inp, "rb") as fh:
        data = fh.read()
    log_err(f"input  : {args.inp} ({len(data):,} bytes)")

    anchors = find_anchors(data)
    log_err(f"anchors: {len(anchors):,}")

    records = []
    prefix_counter = Counter()
    class_counter = Counter()
    tag_counter = Counter()

    n_anchors = len(anchors)
    for idx in range(n_anchors):
        if args.limit and idx >= args.limit:
            break
        keylen_off, key_off, key = anchors[idx]
        val_start = key_off + len(key)
        next_keylen = anchors[idx + 1][0] if idx + 1 < n_anchors else len(data)
        region = data[val_start:next_keylen]
        strings, value_hex = extract_record(region)
        cls = classify(key, strings)
        if want_classes is not None and cls not in want_classes:
            continue
        rec = {
            "key": key,
            "offset": keylen_off,
            "class": cls,
            "strings": strings,
        }
        if want_hex and value_hex:
            rec["value_hex"] = value_hex
        records.append(rec)

        prefix_counter[key.split("_", 1)[0] if "_" in key else key] += 1
        class_counter[cls] += 1
        if strings:
            tag_counter[strings[0]] += 1

    out_obj = {
        "meta": {
            "source": os.path.abspath(args.inp),
            "size_bytes": len(data),
            "total_anchors": n_anchors,
            "records_parsed": len(records),
            "limited": bool(args.limit),
            "keys_by_prefix": dict(prefix_counter.most_common(24)),
            "by_class": dict(class_counter.most_common()),
            "top_type_tags": dict(tag_counter.most_common(16)),
        },
        "records": records,
    }

    out_path = os.path.abspath(args.out)
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(out_obj, fh, ensure_ascii=False, indent=2)

    # ---- stdout summary (<=25 lines) ---------------------------------------
    L = []
    L.append("== PatchTable TLV parse summary ==")
    L.append(f"input        : {args.inp}")
    L.append(f"size         : {len(data):,} bytes")
    L.append(f"anchors      : {n_anchors:,}  (parsed {len(records):,}"
             + (f"  [LIMIT {args.limit}]" if args.limit else "") + ")")
    L.append("by class     : " + ", ".join(f"{k}={v}" for k, v in class_counter.most_common()))
    L.append("by prefix    : " + ", ".join(f"{k}={v}" for k, v in prefix_counter.most_common(12)))
    L.append("type/rarity  : " + ", ".join(f"{k}={v}" for k, v in tag_counter.most_common(10)))
    L.append(f"output       : {out_path} ({os.path.getsize(out_path) // 1024} KB)")

    if args.show:
        L.append("\n-- sample records --")
        for rec in records[:args.show]:
            L.append(f"[{rec['class']}] {rec['key']}")
            L.append(f"    strings   ={rec['strings']}")
            L.append(f"    value_hex ={rec.get('value_hex', '')}")
    print("\n".join(L))


if __name__ == "__main__":
    main()