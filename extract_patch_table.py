#!/usr/bin/env python3
"""
extract_patch_table.py
======================
Extract the Gem / Granado Espada M "PatchTable" TLV blob from the client's
LZ4-compressed Unity AssetBundle and write it to PatchTable_latest.bin for
downstream parsing.

Why a loader is needed: the bundle is LZ4-compressed on disk, so raw byte / string
searches miss it. We load each candidate with UnityPy, find the TextAsset named
PatchTable, and use its payload bytes. The first 4 payload bytes are the TLV entry
count (for example 467 = d3 01 00 00 in older builds, 468 = d4 01 00 00 in newer
builds); they are not a fixed magic number, so the payload must be read from its
real start, not searched by fixed bytes.

Safety: game folders are treated as read-only -- we only ever *read* __data bundles
and write the output .bin inside the workspace.

Usage:
    python extract_patch_table.py                       # auto-detect (scan DownloadDatas)
    python extract_patch_table.py --out out.bin         # custom output path
    python extract_patch_table.py --client "C:\\...\\DownloadDatas"
    python extract_patch_table.py --bundle "C:\\...\\__data"   # load one known bundle (fast)
    python extract_patch_table.py --max-size-mb 0       # 0 = no size cap (scan every bundle)
    python extract_patch_table.py --min-size-mb 5 --mtime-from 2025-11-26

Output:
    stdout : a <=20-line summary (source, sizes, offset, head hex, ref comparison)
    stderr : scan progress / diagnostics
"""
import argparse
import os
import sys
from datetime import datetime

try:
    import UnityPy
except ImportError:
    sys.exit("UnityPy is required:  pip install UnityPy")

# ---- Config (override with CLI flags) --------------------------------------
DEFAULT_CLIENT = r"C:\Program Files (x86)\Hanbitsoft\Granado Espada M - Sword2\DownloadDatas"
_HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_OUT = os.path.join(_HERE, "PatchTable_latest.bin")
REF_FILE = os.path.join(_HERE, "PatchTable.bin")      # existing dump, for head-compare
FIRST_KEY = b"PLAY_CHARACTER_SIGHT_RANGE"             # first TLV key in local builds
MIN_PATCHTABLE_BYTES = 1_000_000                       # reject header-only/truncated payloads
BUNDLE_NAME = "__data"
DEFAULT_MIN_MB = 0.0                                   # 0 = no lower floor
DEFAULT_MAX_MB = 25.0                                  # skip huge ART bundles (fast, still safe)
# ----------------------------------------------------------------------------


def log_err(msg):
    sys.stderr.write(msg + "\n")
    sys.stderr.flush()


def hex_head(b, n=16):
    return b[:n].hex(" ")


def _read_textasset(asset):
    """Return (name, payload bytes) for a UnityPy TextAsset ObjectReader."""
    try:
        data = asset.read()
    except Exception:
        return None, None
    name = getattr(data, "m_Name", None)
    script = getattr(data, "m_Script", None)
    payload = None
    if isinstance(script, str):
        try:
            payload = script.encode("utf-8", "surrogateescape")
        except UnicodeEncodeError:
            payload = script.encode("utf-8", "replace")
    elif isinstance(script, (bytes, bytearray)):
        payload = bytes(script)
    if payload is None:
        # Fallback: ObjectReader.bytes includes the Unity object framing header;
        # locate the payload by its first TLV key and slice from the count field.
        try:
            raw = bytes(asset.bytes)
        except Exception:
            return name, None
        idx = raw.find(FIRST_KEY)
        payload = raw[idx - 5:] if idx >= 5 else raw
    return name, payload


def looks_like_tlv(data):
    """Check count + key + printable first value and a plausible payload size."""
    if not data or len(data) < MIN_PATCHTABLE_BYTES:
        return False
    count = int.from_bytes(data[:4], "little")
    if not (1 <= count <= 1_000_000):
        return False
    key_len = data[4]
    if not (1 <= key_len <= 127) or len(data) < 5 + key_len:
        return False
    key = data[5:5 + key_len]
    if not all(48 <= c <= 57 or 65 <= c <= 90 or 97 <= c <= 122 or c == 95 for c in key):
        return False
    value_start = 5 + key_len
    if value_start + 2 > len(data):
        return False
    value_len = data[value_start]
    if not (1 <= value_len <= 127) or value_start + 1 + value_len > len(data):
        return False
    value = data[value_start + 1:value_start + 1 + value_len]
    return all(32 <= c < 127 for c in value)


def is_patchtable_payload(name, data):
    """True for the PatchTable TextAsset payload (name check plus TLV header)."""
    if not looks_like_tlv(data):
        return False
    if name == "PatchTable":
        return True
    key_len = data[4]
    return data[5:5 + key_len] == FIRST_KEY


def find_bundle_with_patchtable(client, min_mb, max_mb, mtime_from):
    """Walk the client tree for __data bundles; return (best_candidate, scanned).

    best_candidate = (path, TextAsset, payload_bytes, size). Tiebreak on newest mtime.
    A bundle qualifies if it has a PatchTable TextAsset with a valid TLV payload.
    """
    min_bytes = int(min_mb * 1024 * 1024)
    max_bytes = int(max_mb * 1024 * 1024) if max_mb > 0 else 0
    mtime_from_ts = datetime.fromisoformat(mtime_from).timestamp() if mtime_from else 0

    candidates = []
    scanned = 0
    for root, _dirs, files in os.walk(client):
        for name in files:
            if name != BUNDLE_NAME:
                continue
            path = os.path.join(root, name)
            try:
                size = os.path.getsize(path)
            except OSError:
                continue
            if size < min_bytes:
                continue
            if max_bytes and size > max_bytes:
                continue
            if mtime_from_ts:
                try:
                    if os.path.getmtime(path) < mtime_from_ts:
                        continue
                except OSError:
                    pass
            scanned += 1
            if scanned % 100 == 0:
                log_err(f"  ... scanned {scanned} bundle(s)")
            try:
                env = UnityPy.load(path)
            except Exception as exc:
                log_err(f"  [skip] {path} ({type(exc).__name__}: {exc})")
                continue
            for asset in env.objects:
                if asset.type.name != "TextAsset":
                    continue
                name, payload = _read_textasset(asset)
                if is_patchtable_payload(name, payload):
                    candidates.append((path, asset, payload, size))
                    log_err(f"  [hit] {path} ({size // 1024} KB, TextAsset={len(payload):,} B)")

    if not candidates:
        return None, scanned

    def _mtime(c):
        try:
            return os.path.getmtime(c[0])
        except OSError:
            return 0

    return max(candidates, key=_mtime), scanned


def load_single_bundle(bundle_path):
    """Fast path: load one known bundle and return (TextAsset, payload_bytes) or (None, None)."""
    env = UnityPy.load(bundle_path)
    for asset in env.objects:
        if asset.type.name != "TextAsset":
            continue
        name, payload = _read_textasset(asset)
        if is_patchtable_payload(name, payload):
            return asset, payload
    return None, None


def slice_tlv(raw):
    """Return (payload, offset). Payload starts at 0; fallback handles framing."""
    if not raw:
        return b"", -1
    if looks_like_tlv(raw):
        return raw, 0
    pos = raw.find(FIRST_KEY)
    while pos != -1:
        start = pos - 5
        if (
            start >= 0
            and raw[start + 4] == len(FIRST_KEY)
            and raw[start + 5:start + 5 + len(FIRST_KEY)] == FIRST_KEY
            and looks_like_tlv(raw[start:])
        ):
            return raw[start:], start
        pos = raw.find(FIRST_KEY, pos + 1)
    return b"", -1


def compare_ref(data):
    """Compare the fresh dump's head against the existing PatchTable.bin (if any)."""
    if not os.path.isfile(REF_FILE):
        return None
    try:
        ref_size = os.path.getsize(REF_FILE)
        with open(REF_FILE, "rb") as fh:
            ref_head = fh.read(64)
    except OSError:
        return None
    return {
        "ref_path": REF_FILE,
        "ref_size": ref_size,
        "head_match": data[:64] == ref_head,
        "delta_bytes": len(data) - ref_size,
    }


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--client", default=DEFAULT_CLIENT, help="DownloadDatas root to scan")
    ap.add_argument("--bundle", default=None,
                    help="Skip the scan; load this specific __data bundle directly (fast)")
    ap.add_argument("--out", default=DEFAULT_OUT, help="Output .bin path")
    ap.add_argument("--min-size-mb", type=float, default=DEFAULT_MIN_MB,
                    help="Lower size floor for candidate bundles (MB; 0 = none)")
    ap.add_argument("--max-size-mb", type=float, default=DEFAULT_MAX_MB,
                    help="Upper size cap, skips huge ART bundles (MB; 0 = no cap)")
    ap.add_argument("--mtime-from", default=None,
                    help="Only candidate bundles modified on/after YYYY-MM-DD")
    args = ap.parse_args()

    log_err(f"client      : {args.client}")
    log_err(f"size window : {args.min_size_mb} MB .. {args.max_size_mb or 'no cap'} MB   "
            f"mtime_from: {args.mtime_from or '(any)'}")

    if args.bundle:
        log_err(f"fast path   : {args.bundle}")
        _asset, raw = load_single_bundle(args.bundle)
        source = args.bundle
    else:
        best, _scanned = find_bundle_with_patchtable(
            args.client, args.min_size_mb, args.max_size_mb, args.mtime_from)
        if best is None:
            log_err("no __data bundle with a PatchTable TextAsset was found.")
            sys.exit(1)
        source, _asset, raw, _size = best

    data, offset = slice_tlv(raw)
    if not data:
        log_err("TextAsset found but PatchTable TLV payload not located inside it.")
        sys.exit(1)

    out = os.path.abspath(args.out)
    with open(out, "wb") as fh:
        fh.write(data)

    # ---- stdout summary (<=20 lines) ----------------------------------------
    lines = [
        "== PatchTable extraction summary ==",
        f"source bundle : {source}",
        f"textasset payload : {len(raw):,} bytes",
        f"tlv offset    : {offset}",
        f"tlv size      : {len(data):,} bytes",
        f"output        : {out}",
        f"head (16 B)   : {hex_head(data)}",
    ]
    ref = compare_ref(data)
    if ref:
        lines += [
            f"ref file      : {ref['ref_path']}",
            f"ref size      : {ref['ref_size']:,} bytes",
            f"head matches  : {ref['head_match']}",
            f"size delta    : {ref['delta_bytes']:+,} bytes (new - ref)",
        ]
    print("\n".join(lines))


if __name__ == "__main__":
    main()
