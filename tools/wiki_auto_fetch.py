#!/usr/bin/env python3
"""
K54+ Wiki Auto-Fetch Script for GEM Index.

Fetches wiki map pages from gemobile.wiki, caches them locally, and parses
the embedded pl-data JSON payload to extract monster spawn data.

Canonical data is NEVER modified. All output isolated under data/research/wiki_cache/.

Usage:
    python tools/wiki_auto_fetch.py [--all] [--map <slug>] [--delay 0.75]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

import urllib.request
import urllib.error

ROOT = Path("C:/Users/Ian/OneDrive/Documents/GitHub/GemMiner")
CACHE_DIR = ROOT / "data" / "research" / "wiki_cache"
WIKI_BASE = "https://gemobile.wiki"

# Rate limiting: polite delay between requests (seconds)
DEFAULT_DELAY = 0.75

# User-Agent to identify our fetcher
USER_AGENT = "GEM-Index-K54-Wiki-Correlation/1.0 (educational research; contact via repo)"


def slugify(name: str) -> str:
    """Convert a map/monster name to a wiki URL slug."""
    s = name.lower().strip()
    s = re.sub(r"[^a-z0-9]+", "-", s)
    s = re.sub(r"-+", "-", s).strip("-")
    return s


def wiki_map_url(map_name: str) -> str:
    return f"{WIKI_BASE}/en/maps/{slugify(map_name)}/"


def fetch_url(url: str, timeout: int = 30) -> str | None:
    """Fetch a URL and return its HTML text, or None on error."""
    req = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "text/html"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status != 200:
                return None
            raw = resp.read()
            return raw.decode("utf-8", errors="replace")
    except (urllib.error.HTTPError, urllib.error.URLError, OSError, TimeoutError) as e:
        print(f"    fetch error {url}: {e}")
        return None


def parse_pldata(html: str) -> dict | None:
    """Extract and parse the pl-data JSON payload from a wiki page."""
    m = re.search(
        r'<script type="application/json" id="pl-data">(.*?)</script>',
        html,
        re.DOTALL,
    )
    if not m:
        return None
    try:
        return json.loads(m.group(1))
    except json.JSONDecodeError as e:
        print(f"    pl-data JSON parse error: {e}")
        return None


def extract_map_data(payload: dict) -> dict:
    """Extract structured map data from the pl-data payload."""
    p = payload.get("p", {})
    if not p:
        return {}

    mc = p.get("mc", {})
    mons = mc.get("mons", []) if isinstance(mc, dict) else []

    monsters = []
    for mo in mons:
        if not isinstance(mo, list) or len(mo) < 6:
            continue
        monsters.append({
            "name": mo[1] if len(mo) > 1 else mo[0] if mo else None,
            "grade": mo[2] if len(mo) > 2 else None,
            "level": mo[3] if len(mo) > 3 else None,
            "internal_name": mo[5] if len(mo) > 5 else None,
        })

    zones = []
    zn = p.get("zn", []) if isinstance(p.get("zn"), list) else []
    for z in zn:
        if not isinstance(z, list) or len(z) < 3:
            continue
        zone_name = z[0] if len(z) > 0 else None
        level_range = z[1] if len(z) > 1 else None
        zone_mons = z[2] if len(z) > 2 and isinstance(z[2], list) else []
        zone_monsters = []
        for zm in zone_mons:
            if not isinstance(zm, list) or len(zm) < 7:
                continue
            zone_monsters.append({
                "internal_name": zm[0],
                "name": zm[1],
                "image": zm[2] if len(zm) > 2 else None,
                "level": zm[3] if len(zm) > 3 else None,
                "grade": zm[4] if len(zm) > 4 else None,
                "type": zm[5] if len(zm) > 5 else None,
                "drops": zm[6] if len(zm) > 6 else [],
            })
        zones.append({
            "name": zone_name,
            "level_range": level_range,
            "monsters": zone_monsters,
        })

    bosses = []
    for b in p.get("bosses", []) or []:
        if not isinstance(b, list) or len(b) < 6:
            continue
        bosses.append({
            "internal_name": b[0],
            "name": b[1],
            "image": b[2] if len(b) > 2 else None,
            "level": b[3] if len(b) > 3 else None,
            "type": b[4] if len(b) > 4 else None,
            "role": b[5] if len(b) > 5 else None,
        })

    drops = []
    for d in p.get("drops", []) or []:
        if not isinstance(d, list) or len(d) < 5:
            continue
        drops.append({
            "item_id": d[0],
            "item_name": d[1],
            "image": d[2] if len(d) > 2 else None,
            "zones": d[3] if len(d) > 3 else None,
            "rarity": d[4] if len(d) > 4 else None,
        })

    return {
        "id": p.get("id"),
        "name": p.get("n") or p.get("en"),
        "kind": p.get("kind"),
        "area": p.get("area"),
        "slug": p.get("slug"),
        "level_range": p.get("lv"),
        "region": p.get("rg"),
        "zone_images": p.get("zones", []),
        "art": p.get("art"),
        "monsters": monsters,
        "zones": zones,
        "bosses": bosses,
        "drops": drops,
        "wiki_url": None,  # set by caller
        "fetched_at": datetime.now(timezone.utc).isoformat(),
    }


def fetch_map(map_name: str, world_key: str, delay: float = DEFAULT_DELAY) -> dict:
    """Fetch one wiki map page, cache HTML + parsed JSON, return parsed data."""
    url = wiki_map_url(map_name)
    slug = slugify(map_name)
    html_path = CACHE_DIR / f"{slug}.html"
    json_path = CACHE_DIR / f"{slug}.json"

    # Check cache
    if json_path.exists():
        try:
            cached = json.loads(json_path.read_text(encoding="utf-8"))
            print(f"  CACHE HIT: {map_name} ({world_key})")
            return cached
        except (json.JSONDecodeError, OSError):
            pass

    html = fetch_url(url)
    if html is None:
        print(f"  FETCH FAILED: {map_name} ({world_key}) -> {url}")
        return {"name": map_name, "world_key": world_key, "wiki_url": url, "error": "fetch_failed", "fetched_at": datetime.now(timezone.utc).isoformat()}

    # Cache raw HTML
    html_path.write_text(html, encoding="utf-8")

    # Parse pl-data
    payload = parse_pldata(html)
    if payload is None:
        print(f"  PARSE FAILED: {map_name} ({world_key}) -> {url}")
        return {"name": map_name, "world_key": world_key, "wiki_url": url, "error": "parse_failed", "fetched_at": datetime.now(timezone.utc).isoformat()}

    map_data = extract_map_data(payload)
    map_data["world_key"] = world_key
    map_data["wiki_url"] = url
    map_data["fetch_status"] = "ok"

    # Cache parsed JSON
    json_path.write_text(json.dumps(map_data, indent=2, ensure_ascii=False), encoding="utf-8")

    print(f"  FETCHED: {map_name} ({world_key}) -> {len(map_data.get('monsters', []))} monsters, {len(map_data.get('zones', []))} zones")

    # Polite rate limiting
    if delay > 0:
        time.sleep(delay)

    return map_data


def load_all_maps() -> list[dict]:
    """Load all maps from gem_entities.json."""
    ge_path = ROOT / "gem_entities.json"
    ge = json.loads(ge_path.read_text(encoding="utf-8"))
    maps = ge.get("maps", []) if isinstance(ge, dict) else ge
    if isinstance(maps, dict):
        maps = maps.get("maps", [])
    return maps


def main() -> int:
    # Ensure UTF-8 output on Windows console
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(description="K54+ Wiki Auto-Fetch for GEM Index")
    parser.add_argument("--all", action="store_true", help="Fetch all wiki map pages")
    parser.add_argument("--map", help="Fetch a single map by name")
    parser.add_argument("--delay", type=float, default=DEFAULT_DELAY, help="Delay between requests in seconds (default: 0.75)")
    parser.add_argument("--resume", action="store_true", help="Skip already-cached maps (default behavior)")
    args = parser.parse_args()

    CACHE_DIR.mkdir(parents=True, exist_ok=True)

    if args.map:
        maps = [{"Map_Name_EN": args.map, "World_Key": args.map.upper()}]
    elif args.all:
        maps = load_all_maps()
    else:
        parser.error("Use --all or --map <name>")

    print(f"Wiki Auto-Fetch: {len(maps)} map(s) to process")
    print(f"Cache dir: {CACHE_DIR}")
    print(f"Delay: {args.delay}s")
    print()

    results = []
    for i, m in enumerate(maps):
        map_name = m.get("Map_Name_EN") or m.get("name") or str(m)
        world_key = m.get("World_Key") or m.get("world_key") or ""
        print(f"[{i+1}/{len(maps)}] {map_name} ({world_key})")
        result = fetch_map(map_name, world_key, delay=args.delay)
        results.append(result)

    # Write index
    index = {
        "task": "K54+ Wiki Auto-Fetch",
        "description": "Wiki map pages fetched and parsed for GEM Index evidence correlation",
        "canonical_data_modified": False,
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "total_maps": len(maps),
        "cache_dir": str(CACHE_DIR),
        "results": results,
    }
    index_path = CACHE_DIR / "fetch_index.json"
    index_path.write_text(json.dumps(index, indent=2, ensure_ascii=False), encoding="utf-8")

    ok = sum(1 for r in results if r.get("fetch_status") == "ok")
    failed = sum(1 for r in results if r.get("error"))
    print()
    print(f"Done: {ok} succeeded, {failed} failed, {len(results)} total")
    print(f"Index: {index_path}")

    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
