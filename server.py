# ============================================================================
# Loot Companion - local server (FastAPI)
#
# Serves the static dark-mode Loot Finder UI, the loot dataset, and the
# boss/loot icons. Persists *user* state (equipment sets + owned/wishlist)
# to user_state.json and provides import/export "user pack" (.zip) endpoints.
#
# The loot database itself (gem_loot_finder.json) is static and read-only;
# this server never mutates it. Only the companion's own state is written.
#
# Run (web):  python -m uvicorn server:app --port 8000   (or start.bat)
# Run (desktop): npm start   (see package.json / electron/)
# ============================================================================
import io
import json
import mimetypes
import os
import re
import tempfile
import threading
import time
import zipfile
from pathlib import Path, PurePosixPath
from typing import List, Optional

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException

ROOT = Path(__file__).resolve().parent
# The build script (build_loot_finder_data.py) writes the dataset to
# data/gem_loot_finder.json, so serve that. Only fall back to a root-level copy
# if data/ is absent (e.g. a stale checkout) so the app still boots.
DATA_FILE = ROOT / "data" / "gem_loot_finder.json"
if not DATA_FILE.exists() and (ROOT / "gem_loot_finder.json").exists():
    DATA_FILE = ROOT / "gem_loot_finder.json"
EXACT_MONSTER_MAPS_FILE = ROOT / "data" / "monster_map_exact.json"
MONSTER_MAP_COMPLETE_FILE = ROOT / "data" / "monster_map_complete.json"
STATIC_DIR = ROOT / "static"
# Windows registries often miss WebP; serve K91 costume images with the right MIME type.
mimetypes.add_type("image/webp", ".webp")
def resolve_state_file(root: Optional[Path] = None, env: Optional[dict] = None) -> Path:
    """Return the user state path, honoring the desktop app's env override."""
    environ = os.environ if env is None else env
    override = str(environ.get("GEM_INDEX_STATE_FILE") or "").strip()
    if override:
        return Path(override).expanduser()
    return (root or ROOT) / "user_state.json"


STATE_FILE = resolve_state_file()


_STATE_LOCK = threading.Lock()
MAX_IMPORT_BYTES = 5 * 1024 * 1024
MAX_IMPORT_MEMBER_BYTES = 2 * 1024 * 1024
MAX_SETS = 1000
MAX_SET_ITEMS = 1000
MAX_OWNED = 10000
MAX_COLLECTION_OWNED = 12000
MAX_COLLECTION_BOOKMARKS = 2000
MAX_COLLECTION_HERO_GROW = 500
MAX_COLLECTION_HERO_GROW_VALUE = 99999
COLLECTION_OWNED_RE = re.compile(r"^(?:h:\d+:\d+|i:\d+:\d+|p:\d+|m:\d+:\d+:\d+)$")
COLLECTION_BOOKMARK_RE = re.compile(r"^(?:hero-group:\d+|item-group:\d+|pet:\d+|monster-group:\d+|monster:\d+:\d+)$")
# Group key: connect_index:grow_type (old combined total).
# Hero key: h:hero_index:grow_type (per-hero Level, Skill level, Costumes).
COLLECTION_HERO_GROW_RE = re.compile(r"^((?:\d+)|(?:h:\d+)):([012]):(\d+)$")
COLLECTION_HERO_GROW_KEY_RE = re.compile(r"^(?:\d+|h:\d+):[012]$")


def _now_ms() -> int:
    return int(time.time() * 1000)


def _atomic_write_json(path: Path, value) -> None:
    """Write JSON with a unique temp file in the same folder, then replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(value, handle, ensure_ascii=False, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except Exception:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


def _backup_corrupt_file(path: Path) -> Path | None:
    target = path.with_name(f"{path.name}.corrupt-{_now_ms()}.bak")
    try:
        os.replace(path, target)
        return target
    except OSError:
        return None


def _default_state() -> dict:
    return {
        "sets": [], "owned": [], "collection_owned": [],
        "collection_bookmarks": [], "collection_hero_grow": [],
        "changelog_seen": False,
    }


def _collection_key_list(value, pattern, label: str, limit: int) -> list:
    if value is None:
        return []
    if not isinstance(value, list) or any(not isinstance(x, str) for x in value):
        raise ValueError(f"user_state.json {label} must be a list of strings")
    if len(value) > limit:
        raise ValueError(f"user_state.json {label} can hold at most {limit} entries")
    keys = []
    for key in value:
        if not pattern.fullmatch(key):
            raise ValueError(f"user_state.json {label} has an invalid key")
        if key not in keys:
            keys.append(key)
    return keys


def _hero_grow_list(value) -> list[str]:
    entries = _collection_key_list(
        value, COLLECTION_HERO_GROW_RE, "collection_hero_grow", MAX_COLLECTION_HERO_GROW
    )
    out: list[str] = []
    seen: set[str] = set()
    for entry in entries:
        match = COLLECTION_HERO_GROW_RE.fullmatch(entry)
        grow_value = int(match.group(3))
        if grow_value > MAX_COLLECTION_HERO_GROW_VALUE:
            raise ValueError("user_state.json collection_hero_grow has a value that is too large")
        key = f"{match.group(1)}:{match.group(2)}"
        if key in seen:
            raise ValueError("user_state.json collection_hero_grow has duplicate group and type keys")
        seen.add(key)
        if grow_value > 0:
            out.append(f"{key}:{grow_value}")
    return out


def load_state() -> dict:
    if not STATE_FILE.exists():
        return _default_state()
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError("user_state.json must contain a JSON object")
        sets_value = data.get("sets", [])
        owned_value = data.get("owned", [])
        if not isinstance(sets_value, list) or not all(isinstance(s, dict) for s in sets_value):
            raise ValueError("user_state.json sets must be a list of objects")
        if not isinstance(owned_value, list) or any(isinstance(x, bool) or not isinstance(x, int) for x in owned_value):
            raise ValueError("user_state.json owned must be a list of integer item IDs")
        data["sets"] = sets_value
        data["owned"] = owned_value
        changelog_seen = data.get("changelog_seen", False)
        if not isinstance(changelog_seen, bool):
            raise ValueError("user_state.json changelog_seen must be true or false")
        data["changelog_seen"] = changelog_seen
        try:
            data["collection_owned"] = _collection_key_list(
                data.get("collection_owned", []), COLLECTION_OWNED_RE, "collection_owned", MAX_COLLECTION_OWNED
            )
            data["collection_bookmarks"] = _collection_key_list(
                data.get("collection_bookmarks", []), COLLECTION_BOOKMARK_RE, "collection_bookmarks", MAX_COLLECTION_BOOKMARKS
            )
            data["collection_hero_grow"] = _hero_grow_list(data.get("collection_hero_grow", []))
        except ValueError as exc:
            raise ValueError(str(exc)) from exc
        return data
    except Exception as exc:
        backup = _backup_corrupt_file(STATE_FILE)
        backup_name = backup.name if backup else "backup failed"
        raise HTTPException(
            500,
            f"user_state.json is unreadable; the file was kept as {backup_name}",
        ) from exc


def save_state(state: dict) -> None:
    _atomic_write_json(STATE_FILE, state)


app = FastAPI(title="Loot Companion")
# Local-only app: allow the same-origin dev server and the Electron file://
# renderer (Origin: null), but not arbitrary websites.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["null"],
    allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$",
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type"],
)


# Local dev app: never let the browser cache the dataset or static assets, so
# rebuilds (build_loot_finder_data.py) and CSS/JS edits show up immediately
# without a hard refresh. Applied only to read-only paths, not API mutations.
@app.middleware("http")
async def no_cache_static(request, call_next):
    response = await call_next(request)
    path = request.url.path
    if path == "/" or path.startswith(("/static", "/data/", "/boss_icons", "/loot_icons")):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    return response


class SetModel(BaseModel):
    name: str
    item_ids: List[int] = []
    note: Optional[str] = ""
    # User-entered set bonuses. Bonuses only stack up to 6 pieces even if the
    # set contains more members, so these are plain text the user types.
    bonus_2: Optional[str] = ""
    bonus_4: Optional[str] = ""
    bonus_6: Optional[str] = ""


class CollectionToggleModel(BaseModel):
    list: str
    key: str


class CollectionHeroGrowModel(BaseModel):
    key: str
    value: int


def _set_id(s: dict) -> str:
    return str(s.get("id", ""))


# ---------------------------------------------------------------------------
# UI / dataset
# ---------------------------------------------------------------------------
@app.get("/")
def index():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/data/gem_loot_finder.json")
def get_data():
    if not DATA_FILE.exists():
        raise HTTPException(404, "gem_loot_finder.json not found - run build_loot_finder_data.py")
    return FileResponse(DATA_FILE, media_type="application/json")


@app.get("/data/monster_map_complete.json")
def get_monster_map_complete():
    if not MONSTER_MAP_COMPLETE_FILE.exists():
        raise HTTPException(404, "monster_map_complete.json not found")
    return FileResponse(MONSTER_MAP_COMPLETE_FILE, media_type="application/json")


NATIVE_MAP_SPAWN_FILE = ROOT / "data" / "map_spawn_regions.json"
NATIVE_MAP_AUDIT_FILE = ROOT / "data" / "map_monster_spawn_audit.json"


@app.get("/data/map_spawn_regions.json")
def get_native_map_spawn_regions():
    if not NATIVE_MAP_SPAWN_FILE.exists():
        raise HTTPException(404, "map_spawn_regions.json not found - run tools/build_map_spawn_regions.py")
    return FileResponse(NATIVE_MAP_SPAWN_FILE, media_type="application/json")


@app.get("/data/map_monster_spawn_audit.json")
def get_native_map_spawn_audit():
    if not NATIVE_MAP_AUDIT_FILE.exists():
        raise HTTPException(404, "map_monster_spawn_audit.json not found - run tools/build_map_spawn_regions.py")
    return FileResponse(NATIVE_MAP_AUDIT_FILE, media_type="application/json")


MAP_LOCATIONS_FILE = ROOT / "data" / "map_locations.json"


@app.get("/data/map_locations.json")
def get_map_locations():
    if not MAP_LOCATIONS_FILE.exists():
        raise HTTPException(404, "map_locations.json not found - run tools/build_map_locations.py")
    return FileResponse(MAP_LOCATIONS_FILE, media_type="application/json")


WEEKLY_DUNGEONS_FILE = ROOT / "data" / "weekly_dungeons.json"


@app.get("/data/weekly_dungeons.json")
def get_weekly_dungeons():
    if not WEEKLY_DUNGEONS_FILE.exists():
        raise HTTPException(404, "weekly_dungeons.json not found - run tools/build_weekly_dungeons.py")
    return FileResponse(WEEKLY_DUNGEONS_FILE, media_type="application/json")


RION_DUNGEON_AUDIT_FILE = ROOT / "data" / "rion_dungeon_audit.json"


@app.get("/data/rion_dungeon_audit.json")
def get_rion_dungeon_audit():
    if not RION_DUNGEON_AUDIT_FILE.exists():
        raise HTTPException(404, "rion_dungeon_audit.json not found - run tools/build_rion_dungeon_audit.py")
    return FileResponse(RION_DUNGEON_AUDIT_FILE, media_type="application/json")


LIVE_MONSTER_DROPS_FILE = ROOT / "data" / "monster_live_drops.json"


@app.get("/data/monster_live_drops.json")
def get_live_monster_drops():
    if not LIVE_MONSTER_DROPS_FILE.exists():
        raise HTTPException(404, "monster_live_drops.json not found - run tools/build_live_monster_drops.py")
    return FileResponse(LIVE_MONSTER_DROPS_FILE, media_type="application/json")


MAP_PVP_TAGS_FILE = ROOT / "data" / "map_pvp_tags.json"


@app.get("/data/map_pvp_tags.json")
def get_map_pvp_tags():
    if not MAP_PVP_TAGS_FILE.exists():
        raise HTTPException(404, "map_pvp_tags.json not found - run tools/build_map_pvp_tags.py")
    return FileResponse(MAP_PVP_TAGS_FILE, media_type="application/json")


K68_SPAWN_FILE = ROOT / "data" / "monster_map_spawn_drop_verified.json"


@app.get("/data/k68_spawn_drop_verified.json")
def get_k68_spawn_drop_verified():
    if not K68_SPAWN_FILE.exists():
        raise HTTPException(404, "k68_spawn_drop_verified.json not found - run generate_canonical.py")
    return FileResponse(K68_SPAWN_FILE, media_type="application/json")


# K78 hero web export: compact UI projection built from the K78 roster dataset.
K78_HERO_WEB_FILE = (
    ROOT / "data" / "research" / "k78_hero_pipeline" / "web" / "k78_heroes_web.json"
)


@app.get("/data/k78_heroes.json")
def get_k78_heroes():
    if not K78_HERO_WEB_FILE.exists():
        raise HTTPException(
            404,
            "k78_heroes_web.json not found - run "
            "data/research/k78_hero_pipeline/build_k78_hero_web.py",
        )
    return FileResponse(K78_HERO_WEB_FILE, media_type="application/json")


# K78 global character EXP table: compact projection of cCharacterExpTable rows
# for the hero EXP calculator. The full raw table stays in outputs/k78_progression.json.
K78_EXP_TABLE_WEB_FILE = (
    ROOT / "data" / "research" / "k78_hero_pipeline" / "web" / "k78_exp_table_web.json"
)


@app.get("/data/k78_exp_table.json")
def get_k78_exp_table():
    if not K78_EXP_TABLE_WEB_FILE.exists():
        raise HTTPException(
            404,
            "k78_exp_table_web.json not found - run "
            "data/research/k78_hero_pipeline/build_k78_exp_table_web.py",
        )
    return FileResponse(K78_EXP_TABLE_WEB_FILE, media_type="application/json")


# K79 crafting web export: recipes, materials, outcomes and item names decoded
# from cCraftTable / cCraftResultTable in the local PatchTable blob.
K78_CRAFTING_WEB_FILE = (
    ROOT / "data" / "research" / "k78_crafting_pipeline" / "web" / "k78_crafting_web.json"
)


@app.get("/data/k78_crafting.json")
def get_k78_crafting():
    if not K78_CRAFTING_WEB_FILE.exists():
        raise HTTPException(
            404,
            "k78_crafting_web.json not found - run "
            "data/research/k78_crafting_pipeline/build_k78_crafting_pipeline.py "
            "and build_k78_crafting_web.py",
        )
    return FileResponse(K78_CRAFTING_WEB_FILE, media_type="application/json")


# K81 equipment sets web export: set membership from cItemEquipTable and
# bonuses from cItemSetEffectTable in the local PatchTable blob.
K81_EQUIPMENT_SETS_WEB_FILE = (
    ROOT / "data" / "research" / "k81_equipment_sets_pipeline" / "web" / "k81_equipment_sets_web.json"
)


@app.get("/data/k81_equipment_sets.json")
def get_k81_equipment_sets():
    if not K81_EQUIPMENT_SETS_WEB_FILE.exists():
        raise HTTPException(
            404,
            "k81_equipment_sets_web.json not found - run "
            "data/research/k81_equipment_sets_pipeline/build_k81_equipment_sets.py "
            "and build_k81_sets_web.py",
        )
    return FileResponse(K81_EQUIPMENT_SETS_WEB_FILE, media_type="application/json")


# K82 equipment base stats web export: main + static minor abilities from the
# cItemEquipTable rows in the local PatchTable blob.
K82_BASE_STATS_WEB_FILE = (
    ROOT / "data" / "research" / "k82_equipment_base_stats_pipeline" / "web" / "k82_equipment_base_stats_web.json"
)


@app.get("/data/k82_equipment_base_stats.json")
def get_k82_equipment_base_stats():
    if not K82_BASE_STATS_WEB_FILE.exists():
        raise HTTPException(
            404,
            "k82_equipment_base_stats_web.json not found - run "
            "data/research/k82_equipment_base_stats_pipeline/build_k82_equipment_base_stats.py "
            "and build_k82_base_stats_web.py",
        )
    return FileResponse(K82_BASE_STATS_WEB_FILE, media_type="application/json")


# K83 monster profiles + item descriptions web export: monster stats/behaviour
# from cMonsterBasicTable/cAICommonTable and item descriptions from
# cItemBasicTable + TLV in the local PatchTable blob.
K83_MONSTER_PROFILES_WEB_FILE = (
    ROOT / "data" / "research" / "k83_monster_profiles_pipeline" / "web" / "k83_monster_profiles_web.json"
)


@app.get("/data/k83_monster_profiles.json")
def get_k83_monster_profiles():
    if not K83_MONSTER_PROFILES_WEB_FILE.exists():
        raise HTTPException(
            404,
            "k83_monster_profiles_web.json not found - run "
            "data/research/k83_monster_profiles_pipeline/build_k83_monster_profiles.py "
            "and build_k83_web.py",
        )
    return FileResponse(K83_MONSTER_PROFILES_WEB_FILE, media_type="application/json")


# K84 hero details web export: cCharacterLevelTable tiers/growth, promotion and
# awakening rows plus readable skill descriptions from the local PatchTable
# blob and K78 outputs.
K84_HERO_DETAILS_WEB_FILE = (
    ROOT / "data" / "research" / "k84_hero_details_pipeline" / "web" / "k84_hero_details_web.json"
)


@app.get("/data/k84_hero_details.json")
def get_k84_hero_details():
    if not K84_HERO_DETAILS_WEB_FILE.exists():
        raise HTTPException(
            404,
            "k84_hero_details_web.json not found - run "
            "data/research/k84_hero_details_pipeline/build_k84_hero_details.py "
            "and build_k84_web.py",
        )
    return FileResponse(K84_HERO_DETAILS_WEB_FILE, media_type="application/json")


# K85 enhancement web export: cReinTable ladders, cReinAbilityTable values,
# cReinProTable rate sets, cUpgradeTable artifact upgrade recipes and K82 item
# links from the local PatchTable blob.
K85_ENHANCEMENT_WEB_FILE = (
    ROOT / "data" / "research" / "k85_enhancement_pipeline" / "web" / "k85_enhancement_web.json"
)


@app.get("/data/k85_enhancement.json")
def get_k85_enhancement():
    if not K85_ENHANCEMENT_WEB_FILE.exists():
        raise HTTPException(
            404,
            "k85_enhancement_web.json not found - run "
            "data/research/k85_enhancement_pipeline/build_k85_enhancement.py "
            "and build_k85_web.py",
        )
    return FileResponse(K85_ENHANCEMENT_WEB_FILE, media_type="application/json")


# K87 farm finder web export: Normal-grade monsters ranked by EXP / max HP
# from K83 profiles + native K77 maps + local dataset drops.
K87_FARM_FINDER_WEB_FILE = (
    ROOT / "data" / "research" / "k87_farm_finder_pipeline" / "web" / "k87_farm_finder_web.json"
)


@app.get("/data/k87_farm_finder.json")
def get_k87_farm_finder():
    if not K87_FARM_FINDER_WEB_FILE.exists():
        raise HTTPException(
            404,
            "k87_farm_finder_web.json not found - run "
            "data/research/k87_farm_finder_pipeline/build_k87_farm_finder.py "
            "and build_k87_web.py",
        )
    return FileResponse(K87_FARM_FINDER_WEB_FILE, media_type="application/json")


# K88 Field Boss index web export: 16 Field Bosses with native maps, spawn
# points, loot, stats and decoded status-immunity masks. No timers.
K88_FIELD_BOSSES_WEB_FILE = (
    ROOT / "data" / "research" / "k88_field_bosses_pipeline" / "web" / "k88_field_bosses_web.json"
)


@app.get("/data/k88_field_bosses.json")
def get_k88_field_bosses():
    if not K88_FIELD_BOSSES_WEB_FILE.exists():
        raise HTTPException(
            404,
            "k88_field_bosses_web.json not found - run "
            "data/research/k88_field_bosses_pipeline/build_k88_field_bosses.py "
            "and build_k88_web.py",
        )
    return FileResponse(K88_FIELD_BOSSES_WEB_FILE, media_type="application/json")


# K89 crafted-item web export: K79 crafted items, recipes, materials, exact-ID
# K82 base stats and the 126-item equipment gap audit.
K89_CRAFTED_ITEMS_WEB_FILE = (
    ROOT / "data" / "research" / "k89_crafted_items_pipeline" / "web" / "k89_crafted_items_web.json"
)


@app.get("/data/k89_crafted_items.json")
def get_k89_crafted_items():
    if not K89_CRAFTED_ITEMS_WEB_FILE.exists():
        raise HTTPException(
            404,
            "k89_crafted_items_web.json not found - run "
            "data/research/k89_crafted_items_pipeline/build_k89_crafted_items.py "
            "and build_k89_web.py",
        )
    return FileResponse(K89_CRAFTED_ITEMS_WEB_FILE, media_type="application/json")


# K90 status-effect, Family Attribute trait and damage-type reference.
K90_REFERENCE_WEB_FILE = (
    ROOT / "data" / "research" / "k90_status_reference_pipeline" / "web" / "k90_reference_web.json"
)


@app.get("/data/k90_reference.json")
def get_k90_reference():
    if not K90_REFERENCE_WEB_FILE.exists():
        raise HTTPException(
            404,
            "k90_reference_web.json not found - run "
            "data/research/k90_status_reference_pipeline/build_k90_reference.py "
            "and build_k90_web.py",
        )
    return FileResponse(K90_REFERENCE_WEB_FILE, media_type="application/json")


# K91 hero costumes: clothing outfits, local images and costume-ticket costs.
K91_HERO_COSTUMES_WEB_FILE = (
    ROOT / "data" / "research" / "k91_hero_costumes_pipeline" / "web" / "k91_hero_costumes_web.json"
)


@app.get("/data/k91_hero_costumes.json")
def get_k91_hero_costumes():
    if not K91_HERO_COSTUMES_WEB_FILE.exists():
        raise HTTPException(
            404,
            "k91_hero_costumes_web.json not found - run "
            "data/research/k91_hero_costumes_pipeline/build_k91_hero_costumes.py "
            "and build_k91_web.py",
        )
    return FileResponse(K91_HERO_COSTUMES_WEB_FILE, media_type="application/json")


COLLECTION_DATA_FILE = ROOT / "data" / "collection_data.json"


@app.get("/data/collection_data.json")
def get_collection_data():
    if not COLLECTION_DATA_FILE.exists():
        raise HTTPException(404, "collection_data.json not found - run tools/build_collection_data.py")
    return FileResponse(COLLECTION_DATA_FILE, media_type="application/json")


@app.get("/api/stats")
def get_stats():
    if not DATA_FILE.exists():
        raise HTTPException(404, "dataset missing")
    with open(DATA_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)
    return data.get("stats", {})


# ---------------------------------------------------------------------------
# User state: equipment sets + owned/wishlist
# ---------------------------------------------------------------------------
@app.get("/api/state")
def get_state():
    return load_state()


def _clean_set_payload(payload: SetModel) -> dict:
    name = (payload.name or "").strip()
    if len(name) > 200:
        raise HTTPException(400, "Set name is too long (max 200 characters)")
    item_ids = list(payload.item_ids)
    if len(item_ids) > MAX_SET_ITEMS:
        raise HTTPException(400, f"A set can hold at most {MAX_SET_ITEMS} items")
    if any(item_id <= 0 for item_id in item_ids):
        raise HTTPException(400, "Set item IDs must be positive integers")
    fields = {
        "note": (payload.note or ""),
        "bonus_2": (payload.bonus_2 or ""),
        "bonus_4": (payload.bonus_4 or ""),
        "bonus_6": (payload.bonus_6 or ""),
    }
    limits = {"note": 2000, "bonus_2": 500, "bonus_4": 500, "bonus_6": 500}
    for key, value in fields.items():
        if len(value) > limits[key]:
            raise HTTPException(400, f"{key} is too long (max {limits[key]} characters)")
    return {"name": name, "item_ids": list(dict.fromkeys(item_ids)), **fields}


@app.post("/api/state/sets")
def create_set(payload: SetModel):
    clean = _clean_set_payload(payload)
    with _STATE_LOCK:
        state = load_state()
        if len(state["sets"]) >= MAX_SETS:
            raise HTTPException(400, f"User state can hold at most {MAX_SETS} sets")
        new_set = {
            "id": f"set_{_now_ms()}_{len(state['sets'])}",
            "name": clean["name"] or f"Set {len(state['sets']) + 1}",
            "item_ids": clean["item_ids"],
            "note": clean["note"],
            "bonus_2": clean["bonus_2"],
            "bonus_4": clean["bonus_4"],
            "bonus_6": clean["bonus_6"],
        }
        state["sets"].append(new_set)
        save_state(state)
        return new_set


@app.put("/api/state/sets/{set_id}")
def update_set(set_id: str, payload: SetModel):
    clean = _clean_set_payload(payload)
    with _STATE_LOCK:
        state = load_state()
        target = next((s for s in state["sets"] if _set_id(s) == set_id), None)
        if target is None:
            raise HTTPException(404, "Set not found")
        target["name"] = clean["name"] or target.get("name", "Set")
        target["item_ids"] = clean["item_ids"]
        target["note"] = clean["note"]
        target["bonus_2"] = clean["bonus_2"]
        target["bonus_4"] = clean["bonus_4"]
        target["bonus_6"] = clean["bonus_6"]
        save_state(state)
        return state


@app.delete("/api/state/sets/{set_id}")
def delete_set(set_id: str):
    with _STATE_LOCK:
        state = load_state()
        if not any(_set_id(s) == set_id for s in state["sets"]):
            raise HTTPException(404, "Set not found")
        state["sets"] = [s for s in state["sets"] if _set_id(s) != set_id]
        save_state(state)
        return state


@app.post("/api/state/owned/{item_id}/toggle")
def toggle_owned(item_id: int):
    if item_id <= 0:
        raise HTTPException(400, "Item ID must be a positive integer")
    with _STATE_LOCK:
        state = load_state()
        if item_id in state["owned"]:
            state["owned"] = [i for i in state["owned"] if i != item_id]
        else:
            if len(state["owned"]) >= MAX_OWNED:
                raise HTTPException(400, f"Wishlist can hold at most {MAX_OWNED} items")
            state["owned"].append(item_id)
        save_state(state)
        return state


@app.post("/api/state/changelog-seen")
def mark_changelog_seen():
    with _STATE_LOCK:
        state = load_state()
        if state.get("changelog_seen") is not True:
            state["changelog_seen"] = True
            save_state(state)
        return state


@app.post("/api/state/collection/toggle")
def toggle_collection(payload: CollectionToggleModel):
    list_name = (payload.list or "").strip()
    key = (payload.key or "").strip()
    if list_name == "owned":
        field, pattern, limit = "collection_owned", COLLECTION_OWNED_RE, MAX_COLLECTION_OWNED
        label = "Collection progress"
    elif list_name == "bookmarks":
        field, pattern, limit = "collection_bookmarks", COLLECTION_BOOKMARK_RE, MAX_COLLECTION_BOOKMARKS
        label = "Collection bookmarks"
    else:
        raise HTTPException(400, "list must be 'owned' or 'bookmarks'")
    if not key or len(key) > 80 or not pattern.fullmatch(key):
        raise HTTPException(400, f"Invalid {label.lower()} key")
    with _STATE_LOCK:
        state = load_state()
        values = state.get(field, [])
        if key in values:
            state[field] = [x for x in values if x != key]
        else:
            if len(values) >= limit:
                raise HTTPException(400, f"{label} can hold at most {limit} entries")
            state[field] = values + [key]
        save_state(state)
        return state


@app.post("/api/state/collection/hero-grow")
def set_collection_hero_grow(payload: CollectionHeroGrowModel):
    key = (payload.key or "").strip()
    if not key or len(key) > 80 or not COLLECTION_HERO_GROW_KEY_RE.fullmatch(key):
        raise HTTPException(400, "Invalid hero growth key")
    if payload.value < 0 or payload.value > MAX_COLLECTION_HERO_GROW_VALUE:
        raise HTTPException(
            400, f"Hero growth total must be from 0 to {MAX_COLLECTION_HERO_GROW_VALUE}"
        )
    with _STATE_LOCK:
        state = load_state()
        values = state.get("collection_hero_grow", [])
        prefix = key + ":"
        next_values = [x for x in values if not x.startswith(prefix)]
        if payload.value > 0:
            if len(next_values) >= MAX_COLLECTION_HERO_GROW:
                raise HTTPException(
                    400, f"Hero growth totals can hold at most {MAX_COLLECTION_HERO_GROW} entries"
                )
            next_values.append(f"{key}:{payload.value}")
        state["collection_hero_grow"] = next_values
        save_state(state)
        return state


@app.post("/api/state/collection/reset")
def reset_collection_progress():
    with _STATE_LOCK:
        state = load_state()
        state["collection_owned"] = []
        state["collection_hero_grow"] = []
        save_state(state)
        return state


# ---------------------------------------------------------------------------
# Import / Export (user pack)
# ---------------------------------------------------------------------------
PACK_KEYS = ("gemminer_user_state.json", "user_state.json", "state.json")


def _verified_spawn_signature(mapping: dict) -> tuple[tuple, ...]:
    if not isinstance(mapping, dict):
        raise ValueError("verified spawn snapshot must be a JSON object")
    if mapping.get("schema_version") != 1:
        raise ValueError("unsupported verified spawn snapshot schema")
    regions = mapping.get("regions")
    if not isinstance(regions, list):
        raise ValueError("verified spawn snapshot has no regions list")
    links = []
    for region in regions:
        if not isinstance(region, dict):
            raise ValueError("verified spawn snapshot contains an invalid region")
        monsters = region.get("monsters", [])
        if not isinstance(monsters, list):
            raise ValueError("verified spawn snapshot region has an invalid monsters list")
        for observed in monsters:
            if not isinstance(observed, dict):
                raise ValueError("verified spawn snapshot contains an invalid monster")
            status = observed.get("status")
            if status in (
                "excluded_no_field_candidate",
                "unresolved_ambiguous",
                "unresolved_entity_match",
            ):
                if (
                    status.startswith("unresolved_")
                    and observed.get("monster_id") is not None
                ):
                    raise ValueError("unresolved spawn observation has a monster ID")
                continue
            if status != "verified":
                raise ValueError(f"unknown verified spawn status: {status!r}")
            world_key = region.get("world_key")
            region_id = region.get("id")
            if not isinstance(world_key, str) or not world_key:
                raise ValueError("verified spawn snapshot has an invalid map key")
            if not isinstance(region_id, str) or not region_id:
                raise ValueError("verified spawn snapshot has an invalid region ID")
            try:
                monster_id = int(observed["monster_id"])
                map_id = f"map::{world_key}"
                candidates = observed["candidate_monsters"]
                candidate_ids = [int(candidate["id"]) for candidate in candidates]
                field_ids = [
                    int(candidate["id"]) for candidate in candidates
                    if int(candidate["drop_count"]) > 0
                ]
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError("verified spawn snapshot has incomplete link data") from exc
            if (
                not candidate_ids
                or len(candidate_ids) != len(set(candidate_ids))
                or monster_id not in candidate_ids
                or (field_ids and field_ids != [monster_id])
                or (not field_ids and candidate_ids != [monster_id])
            ):
                raise ValueError("verified spawn snapshot has an unresolved monster ID")
            links.append((monster_id, map_id, region_id))
    signature = tuple(sorted(links))
    if len(signature) != len(set(signature)):
        raise ValueError("verified spawn snapshot contains duplicate links")
    return signature


def _installed_verified_spawn_signature() -> tuple[tuple, ...]:
    if not DATA_FILE.exists():
        raise FileNotFoundError(f"loot dataset not found: {DATA_FILE}")
    with open(DATA_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)
    links = [
        (int(monster["id"]), location["map_id"], location["collection_region_id"])
        for monster in data.get("monsters", [])
        for location in monster.get("verified_map_locations", [])
    ]
    return tuple(sorted(links))


@app.get("/api/export")
def export_pack():
    state = load_state()
    try:
        mapping = json.loads(EXACT_MONSTER_MAPS_FILE.read_text(encoding="utf-8"))
        verified_links = _verified_spawn_signature(mapping)
        if verified_links != _installed_verified_spawn_signature():
            raise ValueError("source and generated verified spawn links differ")
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        raise HTTPException(500, f"Could not verify spawn data for export: {exc}") from exc
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        payload = {
            "schema": "gemminer.user_state",
            "version": 2,
            "exported_at": _now_ms(),
            "state": state,
            "verified_spawn_links": len(verified_links),
        }
        z.writestr("gemminer_user_state.json", json.dumps(payload, ensure_ascii=False, indent=2))
        z.write(EXACT_MONSTER_MAPS_FILE, "data/monster_map_exact.json")
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/zip",
        headers={"Content-Disposition": "attachment; filename=GEM_Guild_Update.zip"},
    )


def _import_int(value, label: str) -> int:
    if isinstance(value, bool):
        raise ValueError(f"{label} must be an integer")
    if isinstance(value, int):
        result = value
    elif isinstance(value, str) and value.strip().isdigit():
        result = int(value.strip())
    else:
        raise ValueError(f"{label} must be an integer")
    if result <= 0:
        raise ValueError(f"{label} must be positive")
    return result


def _normalize_import_state(found: dict) -> dict:
    if not isinstance(found, dict):
        raise ValueError("User-state JSON must contain an object")
    sets_raw = found.get("sets", [])
    owned_raw = found.get("owned", [])
    if not isinstance(sets_raw, list):
        raise ValueError("sets must be a list")
    if not isinstance(owned_raw, list):
        raise ValueError("owned must be a list")
    if len(sets_raw) > MAX_SETS:
        raise ValueError(f"sets cannot contain more than {MAX_SETS} entries")
    if len(owned_raw) > MAX_OWNED:
        raise ValueError(f"owned cannot contain more than {MAX_OWNED} entries")
    sets = []
    text_limits = {"note": 2000, "bonus_2": 500, "bonus_4": 500, "bonus_6": 500}
    for i, raw_set in enumerate(sets_raw):
        if not isinstance(raw_set, dict):
            raise ValueError(f"set {i + 1} must be an object")
        raw_items = raw_set.get("item_ids", [])
        if not isinstance(raw_items, list):
            raise ValueError(f"set {i + 1} item_ids must be a list")
        if len(raw_items) > MAX_SET_ITEMS:
            raise ValueError(f"set {i + 1} has more than {MAX_SET_ITEMS} items")
        item_ids = list(dict.fromkeys(
            _import_int(x, f"set {i + 1} item ID") for x in raw_items
        ))
        name = raw_set.get("name", f"Set {i + 1}")
        if not isinstance(name, str):
            raise ValueError(f"set {i + 1} name must be a string")
        name = name.strip()
        if len(name) > 200:
            raise ValueError(f"set {i + 1} name is too long (max 200 characters)")
        extra = {}
        for key, limit in text_limits.items():
            value = raw_set.get(key, "")
            if value is None:
                value = ""
            if not isinstance(value, str):
                raise ValueError(f"set {i + 1} {key} must be a string")
            if len(value) > limit:
                raise ValueError(f"set {i + 1} {key} is too long (max {limit} characters)")
            extra[key] = value
        raw_id = raw_set.get("id", f"set_{_now_ms()}_{i}")
        set_id = str(raw_id).strip() if raw_id is not None else ""
        if not set_id or len(set_id) > 200:
            set_id = f"set_{_now_ms()}_{i}"
        sets.append({"id": set_id, "name": name or f"Set {i + 1}", "item_ids": item_ids, **extra})
    owned = list(dict.fromkeys(_import_int(x, "owned item ID") for x in owned_raw))
    collection_owned = _collection_key_list(
        found.get("collection_owned", []), COLLECTION_OWNED_RE, "collection_owned", MAX_COLLECTION_OWNED
    )
    collection_bookmarks = _collection_key_list(
        found.get("collection_bookmarks", []), COLLECTION_BOOKMARK_RE, "collection_bookmarks", MAX_COLLECTION_BOOKMARKS
    )
    collection_hero_grow = _hero_grow_list(found.get("collection_hero_grow", []))
    changelog_seen = found.get("changelog_seen", False)
    if not isinstance(changelog_seen, bool):
        raise ValueError("changelog_seen must be true or false")
    return {
        "sets": sets,
        "owned": owned,
        "collection_owned": collection_owned,
        "collection_bookmarks": collection_bookmarks,
        "collection_hero_grow": collection_hero_grow,
        "changelog_seen": changelog_seen,
    }


@app.post("/api/import")
async def import_pack(file: UploadFile = File(...)):
    if not (file.filename or "").lower().endswith(".zip"):
        raise HTTPException(400, "Please upload a .zip user pack")
    raw = await file.read(MAX_IMPORT_BYTES + 1)
    if len(raw) > MAX_IMPORT_BYTES:
        raise HTTPException(413, f"Pack is too large (max {MAX_IMPORT_BYTES // (1024 * 1024)} MB)")
    found = None
    spawn_snapshot = None
    try:
        with zipfile.ZipFile(io.BytesIO(raw), "r") as z:
            total_size = 0
            for info in z.infolist():
                if info.file_size > MAX_IMPORT_MEMBER_BYTES:
                    raise ValueError("Pack member is too large")
                total_size += info.file_size
                if total_size > MAX_IMPORT_BYTES:
                    raise ValueError("Uncompressed pack is too large")
            mapping_members = [
                member for member in z.namelist()
                if PurePosixPath(member).name.lower() == "monster_map_exact.json"
            ]
            if len(mapping_members) > 1:
                raise ValueError("Pack contains multiple monster_map_exact.json files")
            if mapping_members:
                spawn_snapshot = json.loads(z.read(mapping_members[0]).decode("utf-8"))
            for member in z.namelist():
                if PurePosixPath(member).name.lower() in PACK_KEYS:
                    obj = json.loads(z.read(member).decode("utf-8"))
                    if not isinstance(obj, dict):
                        raise ValueError("User-state JSON must contain an object")
                    found = obj.get("state", obj)
                    break
    except Exception as e:
        raise HTTPException(400, f"Could not read pack: {e}")
    if found is None:
        raise HTTPException(400, "No user-state JSON found inside the pack")
    if not isinstance(found, dict):
        raise HTTPException(400, "User-state JSON must contain an object")
    if spawn_snapshot is not None:
        try:
            archived_signature = _verified_spawn_signature(spawn_snapshot)
            installed_signature = _installed_verified_spawn_signature()
        except (FileNotFoundError, OSError, ValueError, json.JSONDecodeError) as exc:
            raise HTTPException(
                400, f"Invalid verified spawn snapshot; personal state was not imported: {exc}"
            ) from exc
        spawn_snapshot_result = {
            "included": True,
            "archived_links": len(archived_signature),
            "installed_links": len(installed_signature),
            "matches_installed": archived_signature == installed_signature,
            "local_mapping_modified": False,
        }
    else:
        try:
            installed_links = len(_installed_verified_spawn_signature())
        except (FileNotFoundError, OSError, ValueError, json.JSONDecodeError) as exc:
            raise HTTPException(500, f"Could not validate installed spawn data: {exc}") from exc
        spawn_snapshot_result = {
            "included": False,
            "archived_links": None,
            "installed_links": installed_links,
            "matches_installed": None,
            "local_mapping_modified": False,
        }
    try:
        normalized = _normalize_import_state(found)
    except ValueError as exc:
        raise HTTPException(400, f"Invalid user-state JSON: {exc}") from exc
    with _STATE_LOCK:
        save_state(normalized)
    return {
        "message": "Imported successfully",
        "sets": len(normalized["sets"]),
        "owned": len(normalized["owned"]),
        "collection_owned": len(normalized["collection_owned"]),
        "collection_bookmarks": len(normalized["collection_bookmarks"]),
        "collection_hero_grow": len(normalized["collection_hero_grow"]),
        "verified_spawn_snapshot": spawn_snapshot_result,
    }


# ---------------------------------------------------------------------------
# Static assets (mounted last so the dynamic routes above win)
# ---------------------------------------------------------------------------
def _load_image_aliases() -> dict[str, str]:
    """Load the packaged duplicate-image alias map when present."""
    path = ROOT / "image_aliases.json"
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    return {
        key: value
        for key, value in data.items()
        if isinstance(key, str) and isinstance(value, str)
    }


IMAGE_ALIASES = _load_image_aliases()


class _ImageStaticFiles(StaticFiles):
    """Serve WebP for legacy .png URLs and resolve packaged duplicate-image aliases."""

    def __init__(self, *args, mount_prefix: str = "", **kwargs):
        super().__init__(*args, **kwargs)
        self._mount_prefix = mount_prefix

    async def get_response(self, path: str, scope):
        try:
            return await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            if exc.status_code != 404:
                raise
            lookup_path = path
            if path.lower().endswith(".png"):
                alt = path[:-4] + ".webp"
                try:
                    return await super().get_response(alt, scope)
                except StarletteHTTPException as inner:
                    if inner.status_code != 404:
                        raise
                lookup_path = alt
            pointer = f"{self._mount_prefix}/{lookup_path}" if self._mount_prefix else lookup_path
            canonical = IMAGE_ALIASES.get(pointer)
            prefix = f"{self._mount_prefix}/" if self._mount_prefix else ""
            if canonical and canonical.startswith(prefix):
                try:
                    return await super().get_response(canonical[len(prefix):], scope)
                except StarletteHTTPException as inner:
                    if inner.status_code != 404:
                        raise
            raise exc


for sub in ("boss_icons", "loot_icons"):
    d = ROOT / sub
    if d.exists():
        app.mount(f"/{sub}", _ImageStaticFiles(directory=d, mount_prefix=sub), name=sub)
if STATIC_DIR.exists():
    app.mount("/static", _ImageStaticFiles(directory=STATIC_DIR, mount_prefix="static"), name="static")