/* =========================================================================
   Loot Companion - front-end logic
   Loads the static loot dataset + user state from the FastAPI backend,
   renders the 4-card Collection Home hub and the Hero / Item / Monster /
   World & Maps section views and detail modals. No frameworks.
   ========================================================================= */
"use strict";

const DB = { items: [], monsters: [], characters: [], maps: [], monster_codex: [], stats: {}, monsterMap: null, heroDataMode: "preview", crafting: null, gameSets: null, equipmentBaseStats: null, monsterProfiles: null, heroDetails: null, heroCostumes: null, heroExpTable: null, enhancement: null, farmFinder: null, fieldBosses: null, craftedItems: null, collections: null, reference: null };
const byId = { item: new Map(), monster: new Map(), map: new Map() };
const monsterByName = new Map(); // name -> first monster (drop sources reference by name)
const monstersByName = new Map(); // name -> [monster, ...] for accurate per-item drop rates
let monsterView = [];            // deduped + merged monster list for the Monsters tab
const MERGED_MONSTER_BY_ID = new Map(); // representative monster ID -> merged Monsters-tab record
const owned = new Set();
const collectionOwned = new Set();
const collectionBookmarks = new Set();
const collectionHeroGrow = new Map(); // "connect_index:grow_type" -> entered combined total
let collectionWriteQueue = Promise.resolve(); // serializes collection state writes in click order
let currentSection = "home";     // home | characters | items | monsters | maps
let characterSubView = "characters"; // characters | collection (inside Heroes)
let heroCollectionTab = "hero";  // hero | pets (inside the Heroes Collection Book)
let petGradeFilter = "all";      // all | 1..5 | event
let itemSubView = "items";       // items | collection | crafting | sets | enhance (inside Item Collection)
let k85EnhanceTab = "ladders"; // ladders | exclusive | upgrades (inside Enhancement)
let itemCollectionTab = "attack"; // attack | defense | etc | event
let itemCollectionStatus = "active"; // active | expired
let itemCollectionCraftable = false;
let collectionBookmarksOnly = false;
let collectionHideCompleted = false;
let monsterSubView = "monsters"; // monsters | collection | farm | bosses (inside Monsters)
let monsterCollectionAreaFilter = ""; // map.area inside Monster Collection Book; empty = first area
let farmLevel = 80;              // Farm finder level input
let farmWindowRadius = 5;        // Farm finder level window radius preset (3, 5 or 10)
let farmMode = "exp";            // Farm finder ranking mode: exp | item
let farmMapFilter = null;        // { id, worldKey, name } set by "Farm here" on a map
let craftMode = "recipes";       // recipes | items (inside Crafting)
let toastTimer = null;
const ZONE_ART = {}; // world_key -> {file,...}  per-zone 512x512 map tiles (zone_maps.json)
let lastFocused = null;          // element that had focus before modal opened
let searchDebounceTimer = null;  // debounce timer for search input
let monsterRegion = null;        // selected monster region group; null = region index
let monsterShowAll = false;      // true = all monsters flat list (secondary choice)
let itemPageLimit = 120;          // Items list paging: rows shown before "Show more"
let itemPageSig = "";             // Query/filter signature that resets item paging
const ITEM_PAGE_SIZE = 120;
let ICON_AVAILABILITY = null;    // {items:Set, monsters:Set} from icon_availability.json
let heroCompare = { a: null, b: null, mode: "base", picking: false, picked: [], level: 80 }; // compared hero ids, Base/Max/Level mode, level input, and compare-mode card selection
let heroStancePick = {}; // hero code or id -> selected stance index, shared by the hero sheet and the compare tool
let heroSkillLevelPick = {}; // skill index -> selected skill level, keeps the slider level across stance switches
let heroExpCalc = { from: 1, to: 80 }; // Character EXP calculator input levels
let referenceState = { tab: "status", filter: "all", query: "" }; // K90 reference modal state

// monster_map_complete.json lookups (built at boot, never mutates source files)
const MONSTER_MAP_LOOKUP = {};   // monster_id -> { verified_locations[], drops[], level, is_target, ... }
const MAP_CLASSIFICATION = {};   // world_key -> { no_monsters, classification, map_name_en, area_name_en, ... }
const MAP_META = {};             // world_key -> flat map metadata incl. canonical monster_ids/variants
const WORLD_MONSTER_IDS = {};    // world_key -> Set(canonical monster ids)
const GEM_MAP_BY_WK = new Map(); // world_key -> gem_loot_finder map entry (counts/images)
const K68_BY_WORLD_KEY = {};     // world_key -> { map_index, authority, total_verified, spawns[] } (K68 PatchTable verified spawns)
// Rion Dungeon audit overlay (K77 native rosters + cDropTable keys 151..153).
const RION_DUNGEON_AUDIT = { schema: "", maps: {}, drop_items: {}, legacy_conflicts: [] };
// Live cDropTable monster-drop overlay (tools/build_live_monster_drops.py).
const LIVE_MONSTER_DROPS = { schema: "", monsters: {}, drop_items: {} };
const NATIVE_EXTRA_MAPS = {};    // world_key -> native K77 map roster outside the 52 app-map regions
// Native map Peace/PvP tags from cMapBasicTable PK_TYPE (tools/build_map_pvp_tags.py).
const MAP_PVP_TAGS = { schema: "", maps: {}, pk_types: {} };

const filters = {
  search: "", f1: "", f2: "", f3: "", sort: "name",
  showZero: false, showCodex: true, verifiedSpawnsOnly: false, droppableOnly: false,
  itemSetOnly: false, itemCraftableOnly: false, itemEnhanceableOnly: false,
  mapLevelMin: "", mapLevelMax: "", hasBoss: false,
};
const RARITY_ORDER = ["Normal", "Magic", "Rare", "Epic", "Legendary", "Mythic", "Elder", "Unique", "Primal"];
const RARITY_RANK = { Normal: 1, Magic: 2, Rare: 3, Epic: 4, Legendary: 5, Mythic: 6, Elder: 7, Unique: 8, Primal: 9 };

// ---------------------------------------------------------------------------
// K32: Search benchmark + pre-computed indexes + filter cache
// ---------------------------------------------------------------------------

const SEARCH_BENCHMARK = {
  lastRenderMs: 0,
  lastFilterMs: 0,
  totalRenders: 0,
  records: [],
  record(phase, ms) {
    this[`last${phase.charAt(0).toUpperCase() + phase.slice(1)}Ms`] = ms;
    this.totalRenders++;
    this.records.push({ phase, ms, at: Date.now() });
    if (this.records.length > 100) this.records.shift();
  },
  summary() {
    const filterMs = this.records.filter((r) => r.phase === "filter").map((r) => r.ms);
    const renderMs = this.records.filter((r) => r.phase === "render").map((r) => r.ms);
    const avg = (arr) => arr.length ? (arr.reduce((a, b) => a + b, 0) / arr.length).toFixed(2) : "0";
    return {
      totalRenders: this.totalRenders,
      avgFilterMs: avg(filterMs),
      avgRenderMs: avg(renderMs),
      maxFilterMs: filterMs.length ? Math.max(...filterMs) : 0,
      maxRenderMs: renderMs.length ? Math.max(...renderMs) : 0,
    };
  },
};

// Pre-computed search indexes (built at boot, read-only).
const SEARCH_INDEX = {
  byName: new Map(),     // lowercase name -> [items]
  byId: new Map(),       // id string -> [items]
  byCategory: new Map(), // lowercase category -> [items]
  byBaseName: new Map(), // lowercase baseName -> [items]
};

// Filter result cache: key = JSON.stringify({search, f1, f2, f3, sort, section, subView})
const FILTER_CACHE = new Map();
const FILTER_CACHE_MAX = 50;

function _cacheKey() {
  return JSON.stringify({
    s: filters.search, f1: filters.f1, f2: filters.f2, f3: filters.f3,
    sort: filters.sort, section: currentSection, subView: itemSubView, monsterSubView, craftMode, farmLevel,
    farmMap: farmMapFilter ? farmMapFilter.id : null,
    farmMode, farmWindowRadius,
    showZero: filters.showZero, showCodex: filters.showCodex,
    verifiedSpawnsOnly: filters.verifiedSpawnsOnly, droppableOnly: filters.droppableOnly,
    itemSetOnly: filters.itemSetOnly, itemCraftableOnly: filters.itemCraftableOnly, itemEnhanceableOnly: filters.itemEnhanceableOnly,
    mapLevelMin: filters.mapLevelMin, mapLevelMax: filters.mapLevelMax, hasBoss: filters.hasBoss,
  });
}

function _getCachedList() {
  return FILTER_CACHE.get(_cacheKey()) || null;
}

function _setCachedList(list) {
  const key = _cacheKey();
  FILTER_CACHE.set(key, list);
  if (FILTER_CACHE.size > FILTER_CACHE_MAX) {
    const firstKey = FILTER_CACHE.keys().next().value;
    FILTER_CACHE.delete(firstKey);
  }
}

function _clearFilterCache() {
  FILTER_CACHE.clear();
}

// Build pre-computed search indexes from current DB state.
function _buildSearchIndexes() {
  SEARCH_INDEX.byName.clear();
  SEARCH_INDEX.byId.clear();
  SEARCH_INDEX.byCategory.clear();
  SEARCH_INDEX.byBaseName.clear();

  const addToIndex = (map, key, item) => {
    if (!map.has(key)) map.set(key, []);
    map.get(key).push(item);
  };

  for (const it of DB.items) {
    const name = String(it.name || "").toLowerCase();
    if (name) addToIndex(SEARCH_INDEX.byName, name, it);
    const id = String(it.id || "");
    if (id) addToIndex(SEARCH_INDEX.byId, id, it);
    const cat = String(it.category || "").toLowerCase();
    if (cat) addToIndex(SEARCH_INDEX.byCategory, cat, it);
    const bn = String(it.baseName || "").toLowerCase();
    if (bn) addToIndex(SEARCH_INDEX.byBaseName, bn, it);
  }
  for (const m of DB.monsters) {
    const name = String(m.name || "").toLowerCase();
    if (name) addToIndex(SEARCH_INDEX.byName, name, m);
    const id = String(m.id || "");
    if (id) addToIndex(SEARCH_INDEX.byId, id, m);
    const cat = String(m.category || "").toLowerCase();
    if (cat) addToIndex(SEARCH_INDEX.byCategory, cat, m);
    const bn = String(m.baseName || "").toLowerCase();
    if (bn) addToIndex(SEARCH_INDEX.byBaseName, bn, m);
  }
  for (const mp of DB.maps) {
    if (isHiddenTestMap(mp)) continue;
    const name = String(mp.name || "").toLowerCase();
    if (name) addToIndex(SEARCH_INDEX.byName, name, mp);
    const id = String(mp.id || "");
    if (id) addToIndex(SEARCH_INDEX.byId, id, mp);
    const cat = String(mp.category || "").toLowerCase();
    if (cat) addToIndex(SEARCH_INDEX.byCategory, cat, mp);
    const area = String(mp.area_en || mp.area || "").toLowerCase();
    if (area) addToIndex(SEARCH_INDEX.byCategory, area, mp);
  }
}
const SECTIONS = {
  home: "Home",
  characters: "Hero Collection",
  items: "Item Collection",
  monsters: "Monster Collection",
  maps: "Maps",
};
const APP_DOCUMENT_TITLE = (typeof document !== "undefined" && document.title) || "GEM Index by BanhPi";
// One label source for sub-view tabs and section headings. The button text in
// static/index.html must match these labels; a test guards against drift.
const SUBVIEW_LABELS = {
  characters: { characters: "Heroes", collection: "Collections" },
  items: { items: "Items", collection: "Collections", crafting: "Crafting", sets: "Equipment Sets" },
  monsters: { monsters: "Monsters", collection: "Collections", bosses: "Field Bosses" },
};

// English display-name overrides where the local English fields still hold Korean
// text (or are missing). Kept out of the canonical JSON files.
const MAP_NAME_OVERRIDES = {
  WORLD_COLONYWAR_01: "Colony War",
  WORLD_KATOVICBATTLE2_01: "Oschu Faction War",
};
const MAP_AREA_OVERRIDES = {
  WORLD_KATOVICBATTLE2_01: "Katovic Snowfield",
};
const MONSTER_NAME_OVERRIDES = {
  310001: "Knight Commander Hadeon",
  310002: "Demon of Destruction",
};

// English display name for a monster id when local data only has Korean text.
function monsterDisplayName(id, fallback) {
  const override = MONSTER_NAME_OVERRIDES[Number(id)];
  return override || fallback || `Monster ${id}`;
}

// Apply the English overrides to loaded DB maps and monsters before name indexes
// and dedupe views are built. Source JSON files stay untouched.
function applyDisplayNameOverrides() {
  DB.maps.forEach((x) => {
    if (!x || !x.world_key) return;
    const mapOverride = MAP_NAME_OVERRIDES[x.world_key];
    if (mapOverride) { x.name = mapOverride; x.name_en = mapOverride; }
    const areaOverride = MAP_AREA_OVERRIDES[x.world_key];
    if (areaOverride) { x.area = areaOverride; x.area_en = areaOverride; x.region = areaOverride; }
  });
  DB.monsters.forEach((x) => {
    if (!x) return;
    const override = MONSTER_NAME_OVERRIDES[Number(x.id)];
    if (override) { x.name = override; x.name_en = override; }
  });
}

// Location rows copied from monster_map_complete may carry Korean map names for
// the overridden world keys; rewrite those labels for display.
function normalizeLocationNames(list) {
  return (Array.isArray(list) ? list : []).map((loc) => {
    if (!loc) return loc;
    const wk = loc.world_key || loc.worldKey || "";
    const nameOverride = MAP_NAME_OVERRIDES[wk];
    const areaOverride = MAP_AREA_OVERRIDES[wk];
    if (!nameOverride && !areaOverride) return loc;
    const out = Object.assign({}, loc);
    if (nameOverride) { out.region_name = nameOverride; out.map_name_en = nameOverride; out.mapName = nameOverride; }
    if (areaOverride) out.area_name_en = areaOverride;
    return out;
  });
}

// --- Unreleased content (Lv.80+ future content) tagging -----------------------
// Current game level cap is Lv.80 for normal content. Current Field Bosses
// (K83 profile grade Field Boss, the same 18 bosses as the K88 Field Boss
// index) are live content even above Lv.80 (for example Muertos Chief, Lv 90),
// so the Future Update tag skips them and their drop sources. Legacy
// dataset-only Field Bosses with no current K83 profile keep the tag.
function isCurrentFieldBoss(id) {
    if (id == null) return false;
    const p = monsterProfileFor(id);
    return !!(p && monsterGradeKey(p.grade) === "field-boss");
}
function isUnreleasedMonster(m) {
    return m != null && Number(m.level) > 80 && !isCurrentFieldBoss(m.id);
}
function isUnreleasedItem(it) {
    const drops = it.drops_from || [];
    if (!drops.length) return false;
    return drops.every(d => d.level != null && Number(d.level) > 80 && !isCurrentFieldBoss(d.id));
}
// -----------------------------------------------------------------------------

const $ = (s) => document.querySelector(s);

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])
  );
}

// Image fallback (partial icon coverage) - replaces the  with a placeholder.
// Missing icon IDs use one designed placeholder tile and make no icon request.
// The availability list is fetched at boot; if it is unavailable, the old URL + onerror path is used.
function iconAvailable(kind, id) {
  if (!ICON_AVAILABILITY) return true;
  const set = kind === "monster" ? ICON_AVAILABILITY.monsters : ICON_AVAILABILITY.items;
  return set.has(String(id));
}
function iconInner(kind, id, lazy) {
  if (!iconAvailable(kind, id)) return '<span class="icon-ph" aria-hidden="true"></span>';
  const src = kind === "monster" ? `/boss_icons/${id}.webp` : `/loot_icons/items/${id}.webp`;
  const ph = kind === "monster" ? "☠" : "◈";
  return `<img src="${src}" alt=""${lazy ? ' loading="lazy"' : ""} onerror="window.__ph(this,'${ph}')">`;
}
window.__ph = function (img, ph) {
  const c = img.closest(".thumb, .m-thumb, .d-thumb, .fav-thumb, .k50-drop-thumb, .k50-monster-thumb, .k50-item-thumb") || img.parentElement;
  if (c) c.innerHTML = `<span class="ph">${esc(ph || "•")}</span>`;
};

function thumbItem(id) {
  return `<div class="thumb">${iconInner("item", id, true)}</div>`;
}
function thumbMonster(id) {
  return `<div class="thumb">${iconInner("monster", id, true)}</div>`;
}
function thumbCharacter(src) {
  return `<div class="thumb"><img src="${esc(src)}" alt="" loading="lazy" onerror="window.__ph(this,'♙')"></div>`;
}

function hubImg(primary, fallback, emoji) {
  return `
    <img class="home-card-img" src="${esc(primary)}" alt="" loading="lazy"
      onerror="this.onerror=null; this.src='${esc(fallback)}'; this.onerror=function(){this.style.display='none'; this.closest('.home-card-art').querySelector('.home-card-fallback').style.display='grid';}">
    <div class="home-card-fallback" aria-hidden="true">${emoji}</div>`;
}

// ---- Drop-rate helpers ------------------------------------------------------
// `drop_rates` values are percentages (0–100). Keys are string item ids.
function fmtPct(v) {
  if (v == null) return null;
  const n = Number(v);
  if (!Number.isFinite(n)) return null;
  if (n === 0) return "0%";
  const maxDigits = n < 0.1 ? 8 : n < 1 ? 4 : 1;
  return `${n.toLocaleString("en-US", { maximumFractionDigits: maxDigits })}%`;
}
function rateFor(monster, itemId) {
  const r = monster && monster.drop_rates;
  if (!r) return null;
  const v = r[String(itemId)] != null ? r[String(itemId)] : r[itemId];
  return v == null ? null : fmtPct(v);
}

function gameSetList() {
  return DB.gameSets && Array.isArray(DB.gameSets.sets) ? DB.gameSets.sets : [];
}

function gameSetById(id) {
  const key = String(id);
  return gameSetList().find((s) => String(s.set_index) === key) || null;
}

function gameSetForItem(itemId) {
  const key = String(itemId);
  for (const s of gameSetList()) {
    for (const piece of s.pieces || []) {
      if ((piece.item_ids || []).some((id) => String(id) === key)) return s;
    }
  }
  return null;
}

const GAME_SET_WISHLIST_BASE = 1000000000000; // Reserved favorite ID range for equipment sets (above item IDs).

function gameSetWishlistStoredId(setIndex) {
  const id = Number(setIndex);
  if (!Number.isFinite(id) || id <= 0) return null;
  const stored = GAME_SET_WISHLIST_BASE + Math.trunc(id);
  return Number.isSafeInteger(stored) ? stored : null;
}

function gameSetWishlistSetIndex(storedId) {
  const id = Number(storedId);
  if (!Number.isSafeInteger(id) || id <= GAME_SET_WISHLIST_BASE) return null;
  return id - GAME_SET_WISHLIST_BASE;
}

function gameSetIsWishlisted(s) {
  const stored = s ? gameSetWishlistStoredId(s.set_index) : null;
  return stored != null && owned.has(stored);
}

function wishlistButtonView(isSet, wished) {
  const prefix = isSet ? "gset-" : "";
  return {
    act: wished ? `${prefix}unown` : `${prefix}own`,
    cls: `btn ${wished ? "danger" : "primary"} sm${isSet ? " gset-wish-btn" : ""}`,
    text: wished ? "− Remove from wishlist" : "★ Add to wishlist",
  };
}

function gameSetWishlistButton(s) {
  const wished = gameSetIsWishlisted(s);
  const btn = wishlistButtonView(true, wished);
  return `<button type="button" class="${btn.cls}" data-act="${btn.act}" data-id="${esc(s.set_index)}" aria-pressed="${wished ? "true" : "false"}">${btn.text}</button>`;
}

function gameSetRarity(s) {
  if (!s) return "";
  if (s.rarity) return s.rarity;
  const grades = (s.pieces || []).map((p) => p && p.rarity).filter(Boolean);
  if (!grades.length) return "";
  return grades.sort((a, b) => (RARITY_RANK[b] || 0) - (RARITY_RANK[a] || 0))[0];
}

function gameSetRarityKey(s) {
  const rarity = gameSetRarity(s);
  return RARITY_ORDER.includes(rarity) ? rarity : "Normal";
}

function gameSetGradeBadge(s) {
  const rarity = gameSetRarity(s);
  if (!rarity) return "";
  return `<span class="badge rarity gset-grade-badge r-${esc(gameSetRarityKey(s))}" title="Gear grade of the pieces in this set">${esc(rarity)}</span>`;
}

function itemSetIdSet() {
  const out = new Set();
  for (const s of gameSetList()) {
    for (const piece of s.pieces || []) {
      for (const id of piece.item_ids || []) out.add(String(id));
    }
  }
  return out;
}

function itemCraftableIdSet() {
  const out = new Set();
  const recipes = (DB.crafting && Array.isArray(DB.crafting.recipes)) ? DB.crafting.recipes : [];
  for (const r of recipes) {
    for (const o of r.outputs || []) {
      if (o && o.item_id != null) out.add(String(o.item_id));
    }
  }
  return out;
}

function itemEnhanceableIdSet() {
  const out = new Set();
  const data = DB.enhancement;
  if (!data) return out;
  for (const id of Object.keys(data.item_to_ladder || {})) out.add(String(id));
  for (const up of data.upgrades || []) {
    if (up && up.base && up.base.id != null) out.add(String(up.base.id));
    if (up && up.result && up.result.id != null) out.add(String(up.result.id));
  }
  return out;
}

function gameSetBonusLine(bonus) {
  if (!bonus) return "";
  if (bonus.label) return bonus.label;
  const prefix = bonus.prefix || `${bonus.set_key} Set -`;
  return `${prefix} ${(bonus.effects || []).map((e) => e.display_text || e.hud_text || "").filter(Boolean).join(" · ")}`;
}

function gameSetSearchText(s) {
  return [
    String(s.set_index),
    s.label || "",
    s.label_basis || "",
    s.rarity || "",
    ...(s.piece_names || (s.pieces || []).map((p) => p.name)),
    ...(s.pieces || []).map((p) => p.rarity || ""),
    ...(s.pieces || []).flatMap((p) => (p.item_ids || []).map(String)),
    ...(s.pieces || []).flatMap((p) => equipmentBaseStatsSearchParts(p)),
    ...(s.bonuses || []).map(gameSetBonusLine),
    ...(s.bonuses || []).flatMap((b) => (b.effects || []).map((e) => e.ability_enum || "")),
  ].join(" ").toLowerCase();
}

function gameSetDerivedBadge(s) {
  if (!s || s.official_name) return "";
  const tip = s.label_source === "single_member_item_name"
    ? "Label is the member item name; local tables have no official set-name field."
    : "Derived from shared member-name words; local tables have no official set-name field.";
  return `<span class="badge gset-derived-badge" title="${esc(tip)}">Derived name</span>`;
}

function gameSetBadge(itemId) {
  const gs = gameSetForItem(itemId);
  if (!gs) return "";
  const derived = gs.official_name ? "" : " (derived)";
  const rarity = gameSetRarity(gs);
  const tip = `Set ${gs.set_index} · ${gs.official_name ? "official name" : "derived label; no official set-name field"}${rarity ? ` · ${rarity} gear` : ""}`;
  return `<span class="badge gset-badge r-${esc(gameSetRarityKey(gs))}" title="${esc(tip)}">${esc(gs.label)}${derived} · ${esc(gs.piece_count)}pc</span>`;
}

function gameSetSectionHtml(itemId) {
  const gs = gameSetForItem(itemId);
  if (!gs) return "";
  const rows = (gs.bonuses || []).map((bonus) =>
    `<div class="gset-bonus-row"><span class="gset-bonus-tier">${esc(bonus.prefix || `${bonus.set_key} Set -`)}</span> <span>${esc((bonus.effects || []).map((e) => e.display_text || e.hud_text || "").join(" · "))}</span></div>`
  ).join("");
  return `<div class="section-title">Equipment set</div>
    <div class="gset-inline r-${esc(gameSetRarityKey(gs))}" data-act="gset" data-id="${esc(gs.set_index)}" role="button" tabindex="0" aria-label="Open set ${esc(gs.set_index)} ${esc(gs.label)}">
      <div class="gset-inline-head"><span class="d-name">Set ${esc(gs.set_index)} · ${esc(gs.label)} ${gameSetGradeBadge(gs)} ${gameSetDerivedBadge(gs)}</span><span class="badge">${esc(gs.piece_count)} piece${gs.piece_count === 1 ? "" : "s"}</span></div>
      <div class="gset-inline-bonuses">${rows}</div>
    </div>`;
}

/* ---------------- K82 equipment base stats ---------------- */
function equipmentBaseStatsRow(itemId) {
  const data = DB.equipmentBaseStats;
  if (!data || !data.rows_by_item_id) return null;
  return data.rows_by_item_id[String(itemId)] || null;
}

function equipmentBaseStatsVariantRows(piece) {
  const ids = (piece && piece.item_ids) || [];
  return ids.map((id) => ({ id, row: equipmentBaseStatsRow(id) })).filter((x) => x.row);
}

function equipmentBaseStatsLinesHtml(lines) {
  if (!lines || !lines.length) return "";
  return `<div class="base-stats">${lines.map((line, idx) =>
    `<div class="base-stat-row${idx === 0 ? " base-stat-main" : ""}">${esc(line)}</div>`
  ).join("")}</div>`;
}

function equipmentBaseStatsFlagsHtml(rows) {
  const flags = [];
  if (rows.some((r) => r.flags && r.flags.unusual_main_value)) {
    flags.push('<span class="badge base-stat-warning" title="Raw main value is 10,000 or more; preserved without clamping.">outlier</span>');
  }
  if (rows.some((r) => r.flags && r.flags.duplicate_minor_types)) {
    flags.push('<span class="badge base-stat-warning" title="Two or more minor slots use the same ability type; all slots are kept.">duplicate minor</span>');
  }
  return flags.length ? `<div class="base-stat-flags">${flags.join("")}</div>` : "";
}

function equipmentBaseStatsHtml(itemId) {
  const row = equipmentBaseStatsRow(itemId);
  if (!row) return "";
  return `<div class="base-stat-panel">${equipmentBaseStatsLinesHtml(row.base_stat_lines)}${equipmentBaseStatsFlagsHtml([row])}</div>`;
}

function equipmentBaseStatsForPieceHtml(piece) {
  const variants = equipmentBaseStatsVariantRows(piece);
  if (!variants.length) return "";
  const signatures = new Set(variants.map((v) => (v.row.base_stat_lines || []).join(" | ")));
  const flags = equipmentBaseStatsFlagsHtml(variants.map((v) => v.row));
  if (signatures.size <= 1) {
    return `<div class="gset-piece-stats">${equipmentBaseStatsLinesHtml(variants[0].row.base_stat_lines)}${flags}</div>`;
  }
  const blocks = variants.map((v) =>
    `<div class="gset-variant-stat"><span class="gset-variant-id">#${esc(v.id)}</span>${equipmentBaseStatsLinesHtml(v.row.base_stat_lines)}</div>`
  ).join("");
  return `<div class="gset-piece-stats gset-piece-stats--variants"><div class="gset-variant-note"><span class="badge base-stat-warning">Variant stats differ</span></div>${blocks}${flags}</div>`;
}

function equipmentBaseStatsSearchParts(piece) {
  const parts = [];
  const ids = (piece && piece.item_ids) || [];
  for (const id of ids) {
    const row = equipmentBaseStatsRow(id);
    if (!row) continue;
    parts.push(...(row.base_stat_lines || []));
    if (row.main_stat) parts.push(row.main_stat.ability_enum || "", row.main_stat.label || "");
    for (const stat of row.minor_stats || []) {
      parts.push(stat.ability_enum || "", stat.label || "", stat.display_text || "");
    }
  }
  return parts;
}

function equipmentBaseStatsCardLine(itemId) {
  const row = equipmentBaseStatsRow(itemId);
  if (!row || !row.base_stat_lines || !row.base_stat_lines.length) return "";
  const extra = Math.max(0, row.base_stat_lines.length - 1);
  const outlier = row.flags && row.flags.unusual_main_value
    ? ' <span class="base-stat-warning-dot" title="Raw main value is 10,000 or more; preserved without clamping.">outlier</span>'
    : "";
  return `<div class="card-base-stat" title="Base stats from PatchTable cItemEquipTable">${esc(row.base_stat_lines[0])}${extra ? ` <span class="base-stat-extra">+${extra} stat${extra === 1 ? "" : "s"}</span>` : ""}${outlier}</div>`;
}

/* ---------------- K84 hero stats/skills + K85 enhancement helpers ---------------- */
function fmtGrouped(value) {
  if (value === null || value === undefined) return "—";
  const n = Number(value);
  if (!Number.isFinite(n)) return esc(value);
  if (Number.isInteger(n)) return String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  return String(Number(n.toFixed(3)));
}

function k85CurrencyLabel(code) {
  const labels = DB.enhancement && DB.enhancement.labels ? DB.enhancement.labels.currencies || {} : {};
  if (code === null || code === undefined) return "NONE";
  const builtin = { 0: "NONE", 1: "CASH", 13: "FESO", 21: "MILEAGE", 103: "VIS", 210: "SILVER" };
  return labels[String(code)] || builtin[Number(code)] || String(code);
}

function k84StatFields() {
  const fields = DB.heroDetails && Array.isArray(DB.heroDetails.stat_fields) ? DB.heroDetails.stat_fields : [];
  if (fields.length) return fields;
  return [
    { key: "ATK", label: "ATK", growth_key: "LEVELUP_ATK" },
    { key: "DEF", label: "DEF", growth_key: "LEVELUP_DEF" },
    { key: "HIT", label: "HIT", growth_key: "LEVELUP_HIT" },
    { key: "EVA", label: "EVA", growth_key: "LEVELUP_EVA" },
    { key: "CRI", label: "CRI", growth_key: "LEVELUP_CRI" },
    { key: "CRI_RES", label: "CRI Res", growth_key: "LEVELUP_CRI_RES" },
    { key: "HP_REGEN", label: "HP Regen", growth_key: "LEVELUP_HP_REGEN" },
    { key: "SP_REGEN", label: "SP Regen", growth_key: "LEVELUP_SP_REGEN" },
    { key: "MHP", label: "Max HP", growth_key: "LEVELUP_MHP" },
    { key: "MSP", label: "Max SP", growth_key: "LEVELUP_MSP" },
  ];
}

// ---- Skill elements, skill damage and stance selection (hero sheet + compare) ----
const K78_ELEMENT_ORDER = ["fire", "ice", "lightning", "psychic"];
const K78_ELEMENT_LABELS = { fire: "Fire", ice: "Ice", lightning: "Lightning", psychic: "Psychic" };
// Element words only count when the local text ties them to an element, damage,
// resistance, shield, spell or attribute. This keeps "rapid-fire", "covering fire"
// and "like lightning" out, because those describe speed, not an element.
const K78_ELEMENT_SCAN_RE = /(?<![\w-])(fireball|flames?|fiery|fire|frost|lightning|electric|psychic|ice|cold|cryo|icy)\b(?:[\s-]*(?:element(?:al)?|type|based)\b|[\s-]+(?:damage|resistance|shield|magic|spirit|energy|properties|projectile|spells?|attacks?|attribute)\b)/gi;
function k78ElementKeyForWord(word) {
  const w = String(word || "").toLowerCase();
  if (w === "fire" || w === "flame" || w === "flames" || w === "fiery" || w === "fireball") return "fire";
  if (w === "ice" || w === "icy" || w === "frost" || w === "cold" || w === "cryo") return "ice";
  if (w === "lightning" || w === "electric") return "lightning";
  if (w === "psychic") return "psychic";
  return "";
}
function k78SkillElementKeys(text) {
  const src = text == null ? "" : String(text);
  const found = [];
  const add = (key) => { if (key && found.indexOf(key) === -1) found.push(key); };
  K78_ELEMENT_SCAN_RE.lastIndex = 0;
  let m = K78_ELEMENT_SCAN_RE.exec(src);
  while (m) {
    add(k78ElementKeyForWord(m[1]));
    m = K78_ELEMENT_SCAN_RE.exec(src);
  }
  if (/(?<![\w-])(?:flames?|fireball|fiery)\b/i.test(src)) add("fire");
  if (/(?<![\w-])frost\b/i.test(src)) add("ice");
  if (/(?<![\w-])psychic\b/i.test(src)) add("psychic");
  return K78_ELEMENT_ORDER.filter((key) => found.indexOf(key) !== -1);
}
function k78NameElementKeys(name) {
  const src = String(name || "");
  const found = [];
  if (/(?<![\w-])(?:fire|flame|flames|fiery|fireball)\b/i.test(src)) found.push("fire");
  if (/(?<![\w-])(?:ice|icy|frost|cold|cryo)\b/i.test(src)) found.push("ice");
  if (/(?<![\w-])(?:lightning|electric)\b/i.test(src)) found.push("lightning");
  if (/(?<![\w-])psychic\b/i.test(src)) found.push("psychic");
  return K78_ELEMENT_ORDER.filter((key) => found.indexOf(key) !== -1);
}
function k78SkillElementsFromDetail(detail) {
  if (!detail) return [];
  const readable = String(detail.readable || "");
  const name = String(detail.name || detail.code || "");
  if (!readable) return k78NameElementKeys(name);
  return k78SkillElementKeys(`${name} ${readable}`);
}
function k78SkillElements(skill) {
  if (!skill) return [];
  const detail = k84SkillEntry(skill);
  if (detail) return k78SkillElementsFromDetail(detail);
  return k78NameElementKeys(skill.name || skill.code || "");
}
function k78StanceElements(stance) {
  const found = [];
  for (const sk of (stance && stance.skills) || []) {
    k78SkillElements(sk).forEach((key) => { if (found.indexOf(key) === -1) found.push(key); });
  }
  if (stance && stance.passive) {
    k78SkillElements(stance.passive).forEach((key) => { if (found.indexOf(key) === -1) found.push(key); });
  }
  return K78_ELEMENT_ORDER.filter((key) => found.indexOf(key) !== -1);
}
function k78HeroElements(character) {
  const found = [];
  for (const st of (character && character.stances) || []) {
    k78StanceElements(st).forEach((key) => { if (found.indexOf(key) === -1) found.push(key); });
  }
  return K78_ELEMENT_ORDER.filter((key) => found.indexOf(key) !== -1);
}
function k78ElementTagsHtml(keys, opts) {
  const list = K78_ELEMENT_ORDER.filter((key) => Array.isArray(keys) && keys.indexOf(key) !== -1);
  if (!list.length) return "";
  const note = (opts && opts.titleNote) || "element in the local skill text";
  return `<span class="k78-elem-tags">${list.map((key) => `<span class="k78-elem-tag k78-elem-tag--${key}" title="${esc(K78_ELEMENT_LABELS[key])} ${esc(note)}">${esc(K78_ELEMENT_LABELS[key])}</span>`).join("")}</span>`;
}
function heroStanceKey(hero) {
  return String((hero && (hero.code || hero.id)) || "");
}
function heroStanceIndex(hero, stances) {
  const list = Array.isArray(stances) ? stances : [];
  if (!list.length) return null;
  const picked = heroStancePick[heroStanceKey(hero)];
  const hit = list.find((st) => String(st.index) === String(picked));
  return String((hit || list[0]).index);
}
// Extra skill damage from the local skill level rows. Active_Hit is the damage
// ability in the local rows; the readable text shows the same value ("additional N
// damage"). Returns null when a skill has no numeric damage at that level.
function k84SkillDamageAtLevel(detail, level) {
  if (!detail || !level) return null;
  const subs = Array.isArray(level.substitutions) ? level.substitutions : [];
  let total = 0;
  let found = false;
  subs.forEach((sub) => {
    if (!sub || sub.ability_code !== "Active_Hit" || sub.conversion != null) return;
    const raw = Number(sub.raw);
    if (!Number.isFinite(raw)) return;
    total += raw;
    found = true;
  });
  return found ? total : null;
}
function k84SkillDamageSummary(detail) {
  if (!detail || !Array.isArray(detail.levels) || !detail.levels.length) return null;
  const levels = detail.levels;
  const first = levels[0];
  const last = levels[levels.length - 1];
  const minDamage = k84SkillDamageAtLevel(detail, first);
  const maxDamage = k84SkillDamageAtLevel(detail, last);
  const cdRaw = Number(detail.cooldown_ms);
  const cooldownMs = Number.isFinite(cdRaw) && cdRaw > 0 ? cdRaw : null;
  const seconds = cooldownMs ? cooldownMs / 1000 : null;
  const dpsMin = minDamage != null && seconds ? minDamage / seconds : null;
  const dpsMax = maxDamage != null && seconds ? maxDamage / seconds : null;
  return {
    minLevel: Number(first.level),
    maxLevel: Number(last.level),
    minDamage,
    maxDamage,
    cooldownMs,
    dpsMin,
    dpsMax,
    hasDamage: minDamage != null || maxDamage != null,
    dpsApplicable: dpsMin != null || dpsMax != null,
  };
}

function k84SkillEntry(skill) {
  const data = DB.heroDetails;
  if (!data || !data.skills || !skill || skill.index === null || skill.index === undefined) return null;
  return data.skills[String(skill.index)] || null;
}

function k84ReadableHtml(text) {
  return esc(text).replace(/ABILITY_\d+_\d+/g, (m) =>
    `<code class="k84-raw-token" title="Local template placeholder kept raw (no usable local ability value at this level)">${m}</code>`);
}

function k84ValueChipsHtml(detail, opts) {
  const subs = detail && Array.isArray(detail.substitutions) ? detail.substitutions : [];
  if (!subs.length) return "";
  const compare = Boolean(opts && opts.compare);
  const baseByKey = {};
  for (const b of (opts && Array.isArray(opts.baseline) ? opts.baseline : [])) {
    baseByKey[`${b.slot}:${b.value_index}`] = b;
  }
  return `<div class="k84-value-chips" title="${compare ? "Raw ability values for the selected level" : "Raw Lv1 ability values used in the readable text"}">${subs.map((s) => {
    const code = s.ability_code || `slot ${s.slot}`;
    const isSeconds = s.conversion === "milliseconds_to_seconds";
    const conversion = isSeconds
      ? ` → ${esc(s.display)} s <span class="k84-conv" title="Milliseconds converted to seconds because the template says seconds">ms→s</span>`
      : "";
    let delta = "";
    const base = compare ? baseByKey[`${s.slot}:${s.value_index}`] : null;
    if (base) {
      const curN = Number(isSeconds ? s.display : s.raw);
      const baseN = Number(isSeconds ? base.display : base.raw);
      if (Number.isFinite(curN) && Number.isFinite(baseN) && curN !== baseN) {
        const diff = curN - baseN;
        delta = ` <span class="k84-chip-delta" title="Change from Lv 1 (${esc(isSeconds ? `${base.display} s` : base.raw)})">${diff > 0 ? "+" : ""}${esc(fmtGrouped(diff))}${isSeconds ? " s" : ""} vs Lv 1</span>`;
      }
    }
    return `<span class="k84-value-chip"><b>${esc(code)}</b> ${esc(s.raw)}${conversion}${delta}</span>`;
  }).join("")}</div>`;
}

function k84UnresolvedHtml(tokens, scope) {
  const unresolvedTokens = Array.isArray(tokens) ? tokens : [];
  if (!unresolvedTokens.length) return "";
  const where = scope === "level" ? "no usable ability value at this level for that slot" : "no usable Lv 1 ability value for that slot";
  return `<div class="k84-unresolved-note">${unresolvedTokens.length} template placeholder${unresolvedTokens.length === 1 ? "" : "s"} ${unresolvedTokens.length === 1 ? "stays" : "stay"} raw (${where}): <code>${esc([...new Set(unresolvedTokens.map((u) => u.token || ""))].join(", "))}</code></div>`;
}

function k84LevelByNumber(detail, level) {
  if (!detail || !Array.isArray(detail.levels)) return null;
  return detail.levels.find((lv) => Number(lv.level) === Number(level)) || null;
}

function k84SkillUpgradeCostMap() {
  const rows = DB.heroDetails && Array.isArray(DB.heroDetails.skill_upgrade_costs)
    ? DB.heroDetails.skill_upgrade_costs
    : [];
  const map = {};
  for (const row of rows) {
    const level = Number(row && row.level);
    if (Number.isInteger(level) && level >= 1) map[level] = row;
  }
  return map;
}

function k84SkillPiecesAtLevel(level, costMap) {
  const map = costMap || k84SkillUpgradeCostMap();
  const row = map[Number(level)];
  const pieces = row ? Number(row.hero_pieces) : NaN;
  return Number.isFinite(pieces) && pieces >= 0 ? pieces : null;
}

function k84SkillPiecesToMax(detail, costMap) {
  const map = costMap || k84SkillUpgradeCostMap();
  const levels = detail && Array.isArray(detail.levels) ? detail.levels : [];
  if (!Object.keys(map).length || levels.length < 2) return null;
  const levelNums = levels.map((lv) => Number(lv.level)).filter((n) => Number.isFinite(n));
  if (levelNums.length < 2) return null;
  const firstLevel = Math.min(...levelNums);
  const maxLevel = Math.max(...levelNums);
  const steps = [];
  let pieces = 0;
  for (let level = firstLevel + 1; level <= maxLevel; level += 1) {
    const cost = k84SkillPiecesAtLevel(level, map);
    if (cost === null) return null;
    steps.push({ level, pieces: cost });
    pieces += cost;
  }
  const paid = steps.filter((step) => step.pieces > 0);
  return {
    maxLevel,
    pieces,
    firstPaidLevel: paid.length ? paid[0].level : null,
    steps,
  };
}

function k84SkillPiecesBreakdown(summary) {
  if (!summary || !Array.isArray(summary.steps)) return "";
  const paid = summary.steps.filter((step) => step.pieces > 0);
  if (!paid.length) return "";
  return `Lv ${paid[0].level}–${summary.maxLevel}: ${paid.map((step) => step.pieces).join("+")}`;
}

function k84HeroSkillPiecesSummary(stances) {
  const costMap = k84SkillUpgradeCostMap();
  if (!Object.keys(costMap).length) return null;
  const seen = new Set();
  let pieces = 0;
  let skills = 0;
  let skipped = 0;
  for (const stance of stances || []) {
    for (const skill of stance.skills || []) {
      const index = skill && skill.index;
      if (index === null || index === undefined || seen.has(String(index))) continue;
      seen.add(String(index));
      const summary = k84SkillPiecesToMax(k84SkillEntry(skill), costMap);
      if (!summary) {
        skipped += 1;
      } else {
        pieces += summary.pieces;
        skills += 1;
      }
    }
  }
  return { pieces, skills, skipped };
}

function k84FactDeltaHtml(label, baseLevel, baseVal, curVal) {
  if (curVal === baseVal || curVal === null || curVal === undefined || baseVal === null || baseVal === undefined) return "";
  const curN = Number(curVal);
  const baseN = Number(baseVal);
  const diff = curN - baseN;
  const shown = Number.isFinite(diff) ? `${diff > 0 ? "+" : ""}${fmtGrouped(diff)}` : `${fmtGrouped(baseVal)} → ${fmtGrouped(curVal)}`;
  return ` <em class="k84-fact-delta" title="${esc(label)} change from Lv ${esc(baseLevel)} (${esc(fmtGrouped(baseVal))})">${esc(shown)} vs Lv ${esc(baseLevel)}</em>`;
}

function k84AbilityDeltaHtml(ability, firstAbilities, firstLevel, level) {
  if (String(ability && ability[1] || "").toUpperCase() === "NONE") return "";
  const base = (firstAbilities || []).find((b) => b[0] === ability[0]);
  if (!base) return "";
  const curVals = ability[2] || [];
  const baseVals = base[2] || [];
  const changes = [];
  for (let i = 0; i < 5; i += 1) {
    const cur = curVals[i] === null || curVals[i] === undefined ? 0 : curVals[i];
    const prev = baseVals[i] === null || baseVals[i] === undefined ? 0 : baseVals[i];
    if (Number(cur) !== Number(prev)) {
      const diff = Number(cur) - Number(prev);
      changes.push(`v${i + 1} ${fmtGrouped(prev)} → ${fmtGrouped(cur)} (${diff > 0 ? "+" : ""}${fmtGrouped(diff)})`);
    }
  }
  if (!changes.length) return "";
  return ` <span class="k84-ability-delta" title="Raw value change from Lv ${esc(firstLevel)} (not a damage formula)">Lv ${esc(firstLevel)} → Lv ${esc(level)}: ${esc(changes.join(", "))}</span>`;
}

function k84LevelSliderHtml(detail, skillIndex) {
  if (!detail || !Array.isArray(detail.levels) || !detail.levels.length) return "";
  const levels = detail.levels;
  const first = levels[0];
  const last = levels[levels.length - 1];
  const pickedLevel = skillIndex != null ? Number(heroSkillLevelPick[String(skillIndex)]) : NaN;
  const startRow = levels.find((row) => Number(row.level) === pickedLevel) || first;
  const firstAbilities = first.abilities || [];
  const costMap = k84SkillUpgradeCostMap();
  const piecesSummary = k84SkillPiecesToMax(detail, costMap);
  const panes = levels.map((lv, idx) => {
    const values = (lv.abilities || []).map((a) => {
      const slot = a[0];
      const code = a[1];
      const vals = (a[2] || []).map((x) => (x === null || x === undefined ? "—" : fmtGrouped(x))).join(" / ");
      const delta = idx === 0 || String(code || "").toUpperCase() === "NONE" ? "" : k84AbilityDeltaHtml(a, firstAbilities, first.level, lv.level);
      return `<div class="k84-level-ability"><span class="k84-level-slot">S${esc(slot)}</span> ${esc(code || "—")} <span class="k84-level-vals">${esc(vals)}</span>${delta}</div>`;
    }).join("");
    const pieces = k84SkillPiecesAtLevel(lv.level, costMap);
    const piecesTitle = pieces === null ? "" : (piecesSummary && piecesSummary.firstPaidLevel != null
      ? `Hero pieces for this skill at Lv ${lv.level}; costs start at Lv ${piecesSummary.firstPaidLevel} in local cSkillUpgradeTable`
      : `No hero pieces are needed at Lv ${lv.level} in local cSkillUpgradeTable`);
    const piecesFact = pieces === null ? "" : `\n        <span data-k84-level-pieces="${pieces}" title="${esc(piecesTitle)}">Hero pieces <b>${esc(fmtGrouped(pieces))}</b></span>`;
    return `<div class="k84-level-pane" data-k84-level-pane="${esc(lv.level)}"${Number(lv.level) === Number(startRow.level) ? "" : " hidden"}>
      <div class="k84-level-facts">
        <span>Level <b>${esc(lv.level)}</b></span>
        <span title="Character level needed to unlock this skill level">Gate Lv <b>${esc(lv.req)}</b>${k84FactDeltaHtml("Gate Lv", first.level, first.req, lv.req)}</span>
        <span title="Skill points spent at this level">SP cost <b>${esc(lv.sp)}</b>${k84FactDeltaHtml("SP cost", first.level, first.sp, lv.sp)}</span>
        <span>Range <b>${esc(lv.range)}</b>${k84FactDeltaHtml("Range", first.level, first.range, lv.range)}</span>
        <span>Targets <b>${esc(lv.targets)}</b>${k84FactDeltaHtml("Targets", first.level, first.targets, lv.targets)}</span>${piecesFact}
      </div>
      <div class="k84-level-abilities">${values || '<span class="k84-level-vals">—</span>'}</div>
    </div>`;
  }).join("");
  const skillAttr = skillIndex !== null && skillIndex !== undefined ? ` data-skill-index="${esc(skillIndex)}"` : "";
  const firstPieces = k84SkillPiecesAtLevel(startRow.level, costMap);
  const firstAria = `Level ${startRow.level}, gate level ${startRow.req}, SP cost ${startRow.sp}, range ${startRow.range}, targets ${startRow.targets}${firstPieces === null ? "" : `, hero pieces ${firstPieces}`}`;
  return `<div class="k84-levels k84-level-slider" data-k84-slider${skillAttr}>
    <div class="k84-slider-head">
      <span class="k84-slider-label" title="Move the slider to recalculate the readable values and level costs from local skill level rows">Skill level growth</span>
      <b class="k84-slider-value" data-k84-value>Lv ${esc(startRow.level)}</b>
    </div>
    <input class="k84-range" type="range" min="${esc(first.level)}" max="${esc(last.level)}" step="1" value="${esc(startRow.level)}" data-act="k84-slider" aria-label="Skill level from ${esc(first.level)} to ${esc(last.level)}" aria-valuetext="${esc(firstAria)}">
    <div class="k84-range-scale" aria-hidden="true"><span>Lv ${esc(first.level)}</span><span>Lv ${esc(last.level)}</span></div>
    <div class="k84-level-panel">${panes}</div>
  </div>`;
}

function k91HeroCostumesFor(code) {
  const data = DB.heroCostumes;
  if (!data || !data.heroes) return null;
  const entry = data.heroes[String(code || "")];
  return entry && Array.isArray(entry.costumes) && entry.costumes.length ? entry : null;
}

function k91CurrencyFor(data, cost) {
  if (!cost) return null;
  const currencies = (data && data.currencies) || {};
  const cur = currencies[String(cost.currency_item_id)] || {};
  return {
    item_id: cost.currency_item_id,
    name: cur.name || cost.currency_name || "Costume Ticket",
    name_local: cur.name_local || "",
    name_missing_en: Boolean(cur.name_missing_en),
    icon: cur.icon || cost.currency_icon || "",
  };
}

function k91CostHtml(data, costume) {
  if (costume.cost) {
    const cur = k91CurrencyFor(data, costume.cost);
    const title = `${collNum(costume.cost.amount)} ${cur.name}${cur.name_missing_en && cur.name_local ? ` (${cur.name_local})` : ""}`;
    const icon = cur.icon
      ? `<img class="k91-cost-icon" src="${esc(cur.icon)}" alt="" loading="lazy">`
      : '<span class="k91-cost-icon k91-cost-icon--fallback" aria-hidden="true">🎟</span>';
    return `<span class="k91-cost" title="${esc(title)}" aria-label="${esc(title)}">${icon}<span class="k91-cost-amount">${esc(collNum(costume.cost.amount))}</span><span class="k91-cost-label">${esc(cur.name)}</span></span>`;
  }
  if (costume.default) {
    const label = costume.kind === "weapon" ? "Default weapon · not sold" : "Default outfit · not sold";
    return `<span class="k91-cost k91-cost--default">${label}</span>`;
  }
  return '<span class="k91-cost k91-cost--missing">No shop price in local tables</span>';
}

function k91CostumeCardHtml(data, costume) {
  const missingBadge = costume.name_missing_en ? '<span class="k91-badge k91-badge--warn">No English name</span>' : "";
  const local = costume.name_missing_en && costume.name_local && costume.name_local !== costume.name
    ? `<div class="k91-costume-local">${esc(costume.name_local)}</div>` : "";
  const weapon = costume.kind === "weapon";
  return `<article class="k91-costume-card${weapon ? " k91-costume-card--weapon" : ""}" data-costume-index="${esc(costume.index)}" data-costume-kind="${esc(weapon ? "weapon" : "outfit")}">
    <div class="k91-costume-img${weapon ? " k91-costume-img--weapon" : ""}">
      <img src="${esc(costume.image)}" alt="${esc(costume.name)}" loading="lazy" onerror="this.style.visibility='hidden'">
      ${weapon ? '<span class="k91-badge k91-badge--weapon">Weapon</span>' : ""}
      ${costume.default ? '<span class="k91-badge k91-badge--default">Default</span>' : ""}
    </div>
    <div class="k91-costume-body">
      <div class="k91-costume-title"><h4>${esc(costume.name)}</h4>${missingBadge}</div>
      ${local}
      <div class="k91-costume-meta"><span>#${esc(costume.index)}</span>${costume.code && costume.code !== costume.name ? `<span>${esc(costume.code)}</span>` : ""}</div>
      <div class="k91-costume-costline">${k91CostHtml(data, costume)}</div>
    </div>
  </article>`;
}

function k91CostumesPanelHtml(entry) {
  const data = DB.heroCostumes || {};
  const costumes = entry.costumes || [];
  const outfits = costumes.filter((c) => c.kind !== "weapon");
  const weapons = costumes.filter((c) => c.kind === "weapon");
  const paid = costumes.filter((c) => c.purchase_able).length;
  const currencyIds = [];
  for (const c of costumes) {
    if (!c.cost) continue;
    const id = String(c.cost.currency_item_id);
    if (!currencyIds.includes(id)) currencyIds.push(id);
  }
  const legend = currencyIds.map((id) => {
    const cur = k91CurrencyFor(data, { currency_item_id: Number(id) });
    const localNote = cur.name_missing_en && cur.name_local ? ` <span class="k91-legend-local">(${esc(cur.name_local)})</span>` : "";
    const icon = cur.icon ? `<img class="k91-legend-icon" src="${esc(cur.icon)}" alt="" loading="lazy">` : "";
    return `<span class="k91-legend-item" title="${esc(cur.name)}">${icon}<span>${esc(cur.name)}</span>${localNote}</span>`;
  }).join("");
  const gridHtml = (list) => `<div class="k91-costume-grid">${list.map((costume) => k91CostumeCardHtml(data, costume)).join("")}</div>`;
  const outfitSection = outfits.length
    ? `<section class="k91-costume-group" aria-label="Hero outfits"><h4 class="k91-costume-group-head">Outfits <span class="k91-costume-group-count">${outfits.length}</span></h4>${gridHtml(outfits)}</section>`
    : "";
  const weaponSection = weapons.length
    ? `<section class="k91-costume-group" aria-label="Hero weapon costumes"><h4 class="k91-costume-group-head">Weapon costumes <span class="k91-costume-group-count">${weapons.length}</span></h4>${gridHtml(weapons)}</section>`
    : "";
  const countParts = [`${costumes.length} costume${costumes.length === 1 ? "" : "s"}`];
  if (outfits.length) countParts.push(`${outfits.length} outfit${outfits.length === 1 ? "" : "s"}`);
  if (weapons.length) countParts.push(`${weapons.length} weapon${weapons.length === 1 ? "" : "s"}`);
  countParts.push(`${paid} sold in the Dress Room`);
  return `<div class="k78-main-head">
      <h3 class="k78-section-heading">Costumes</h3>
      <span class="k78-main-meta">${esc(countParts.join(" · "))}</span>
    </div>
    ${legend ? `<div class="k91-currency-legend" aria-label="Costume cost currencies"><span class="k91-legend-title">Cost currencies</span>${legend}</div>` : ""}
    ${outfitSection}${weaponSection}
    <div class="k91-costume-note">Costumes and images come from local <code>cCostumeBasicTable</code> (outfits and weapon costumes; pose packages are excluded). Prices come from <code>cShopBasicTable</code> (<code>SHOP_TYPE 3</code> / <code>CATEGORY 105</code>) matched by costume index through the local item-costume link table. Basic outfits and default weapons are not sold. Costs are raw local table values in the ticket currency shown on each card; no sale discount is active in this PatchTable.</div>`;
}

function k84DefaultTab(heroDetail) {
  return heroDetail && Array.isArray(heroDetail.tiers) && heroDetail.tiers.length ? "stats" : "stances";
}

function switchHeroTab(act) {
  const tab = act && act.getAttribute ? act.getAttribute("data-tab") : "";
  const panel = document.getElementById("modal-panel");
  if (!panel) return;
  panel.querySelectorAll(".k84-tab").forEach((btn) => {
    const on = btn.getAttribute("data-tab") === tab;
    btn.classList.toggle("active", on);
    btn.setAttribute("aria-selected", on ? "true" : "false");
  });
  panel.querySelectorAll(".k84-panel").forEach((p) => { p.hidden = p.getAttribute("data-panel") !== tab; });
}

function k84OverviewHtml(active, heroDetail, stances) {
  const skillData = DB.heroDetails && DB.heroDetails.skills ? DB.heroDetails.skills : null;
  const firstTier = heroDetail && Array.isArray(heroDetail.tiers) && heroDetail.tiers.length ? heroDetail.tiers[0] : null;
  const overviewKeys = [["MHP", "Max HP"], ["MSP", "Max SP"], ["ATK", "ATK"], ["DEF", "DEF"], ["HIT", "HIT"], ["EVA", "EVA"], ["CRI", "CRI"], ["CRI_RES", "CRI Res"]];
  const statTiles = firstTier && firstTier.stats
    ? overviewKeys.map(([k, label]) => `<div class="k84-mini-stat"><span>${esc(label)}</span><b>${fmtGrouped(firstTier.stats[k])}</b></div>`).join("")
    : "";
  let readableCount = 0;
  for (const st of stances) {
    for (const s of st.skills || []) {
      const d = skillData ? skillData[String(s.index)] : null;
      if (d && d.readable) readableCount++;
    }
    if (st.passive) {
      const pd = skillData ? skillData[String(st.passive.index)] : null;
      if (pd && pd.readable) readableCount++;
    }
  }
  const passiveCount = stances.filter((st) => st.passive).length;
  const gaps = active.gaps || {};
  const promo = heroDetail && Array.isArray(heroDetail.promotion) ? heroDetail.promotion : [];
  const maxLevels = promo.map((p) => p.max_level).filter((v) => v != null);
  const tiers = firstTier ? (heroDetail.tiers || []).length : 0;
  return `<div class="k84-overview-grid">
    <section class="k84-overview-card">
      <div class="k84-card-head"><h4>Base stats snapshot</h4><span class="badge">${tiers ? `Tier 1${tiers > 1 ? ` of ${tiers}` : ""}` : "No local stats"}</span></div>
      ${firstTier && statTiles ? `<div class="k84-mini-stats">${statTiles}</div><div class="k84-card-note">Lv 1 table values for tier 1.${tiers > 1 ? " Tier 2 base stats and growth are in Stats &amp; growth." : ""}</div>` : '<div class="k84-missing-line">No base stats are available for this hero.</div><details class="profile-source"><summary>Data note</summary>No row for this hero in the local cCharacterLevelTable table.</details>'}
      <button type="button" class="btn sm ghost k84-tab-link" data-act="hero-tab" data-tab="stats">Open Stats &amp; growth →</button>
    </section>
    <section class="k84-overview-card">
      <div class="k84-card-head"><h4>Stances &amp; skills</h4><span class="badge">${esc(stances.length)} stance${stances.length === 1 ? "" : "s"}</span></div>
      <div class="k84-mini-stats">
        <div class="k84-mini-stat"><span>Active slots</span><b>${esc(gaps.slots || 0)}</b></div>
        <div class="k84-mini-stat"><span>Passive skills</span><b>${esc(passiveCount)}</b></div>
        <div class="k84-mini-stat"><span>Readable skills</span><b>${esc(readableCount)}</b></div>
      </div>
      <div class="k84-card-note">Readable text uses raw local ability values (Lv 1 by default; move a skill's level slider to recalculate it, the level costs and hero pieces). Time converts ms → seconds only when the template says “seconds”.</div>
      <button type="button" class="btn sm ghost k84-tab-link" data-act="hero-tab" data-tab="stances">Open Stances &amp; skills →</button>
    </section>
    <section class="k84-overview-card">
      <div class="k84-card-head"><h4>Progression</h4><span class="badge">${maxLevels.length ? `Max Lv ${esc(maxLevels.join(" / "))}` : "No stat rows"}</span></div>
      <div class="k84-kv"><span>Max levels</span><b>${maxLevels.length ? esc(maxLevels.join(" / ")) : "—"}</b></div>
      <div class="k84-kv"><span>Awakening group</span><b>${heroDetail && heroDetail.awakening_group != null ? esc(heroDetail.awakening_group) : "—"}</b></div>
      <div class="k84-kv"><span>Profile unlock</span><b>${active.create_level != null ? `Lv ${esc(active.create_level)}` : "—"}</b></div>
      <div class="k84-kv"><span>Roster</span><b>${esc(rosterBadgeText(active) || "Hidden / no roster row")}</b></div>
      <div class="k84-card-note">${heroDetail ? "Progression rows come from the local progression tables." : "No progression rows are available for this hero; no values were copied from another hero."}</div>
    </section>
  </div>`;
}

function k84HeroLevelRange(heroDetail) {
  if (!heroDetail || !Array.isArray(heroDetail.tiers) || !heroDetail.tiers.length) return null;
  const tiers = [...heroDetail.tiers].sort((a, b) => Number(a.tier) - Number(b.tier));
  const promoByTier = {};
  for (const p of heroDetail.promotion || []) promoByTier[String(p.tier)] = p;
  let maxLevel = 0;
  const ranges = tiers.map((tier, idx) => {
    const promo = promoByTier[String(tier.tier)] || {};
    const ml = k84CompareNum(promo.max_level);
    const num = ml !== null && ml >= 1 ? Math.floor(ml) : null;
    if (num !== null && num > maxLevel) maxLevel = num;
    return { tier, tierNo: idx + 1, maxLevel: num };
  });
  if (!maxLevel) return null;
  return { min: 1, maxLevel, tiers: ranges };
}

function k84HeroStatsAtLevel(heroDetail, level) {
  const range = k84HeroLevelRange(heroDetail);
  if (!range) return null;
  const requested = k84CompareNum(level);
  const lvl = Math.max(1, Math.min(range.maxLevel, requested === null ? range.maxLevel : Math.round(requested)));
  let selected = range.tiers[range.tiers.length - 1];
  for (const item of range.tiers) {
    if (item.maxLevel !== null && lvl <= item.maxLevel) { selected = item; break; }
  }
  if (!selected || !selected.tier) return null;
  const stats = {};
  for (const f of k84StatFields()) {
    const base = k84CompareNum(selected.tier.stats ? selected.tier.stats[f.key] : null);
    if (base === null) { stats[f.key] = null; continue; }
    const growthRaw = k84CompareNum(selected.tier.growth ? selected.tier.growth[f.key] : null);
    const growth = growthRaw === null ? 0 : growthRaw;
    stats[f.key] = base + growth * (lvl - 1);
  }
  return {
    stats,
    level: lvl,
    maxLevel: range.maxLevel,
    tier: selected.tier.tier,
    tierNo: selected.tierNo,
    tierMaxLevel: selected.maxLevel,
    baseStats: selected.tier.stats || {},
    growth: selected.tier.growth || {},
  };
}

function k84HeroLevelResultHtml(heroDetail, level) {
  const cur = k84HeroStatsAtLevel(heroDetail, level);
  if (!cur) return '<div class="k84-missing-line">No promotion max level is available for this hero, so level stats cannot be shown.</div>';
  const tiles = k84StatFields().map((f) => {
    const base = k84CompareNum(cur.baseStats[f.key]);
    const growthRaw = k84CompareNum(cur.growth[f.key]);
    const growth = growthRaw === null ? 0 : growthRaw;
    const tip = base === null
      ? `${f.label || f.key}: no local value`
      : `${f.label || f.key}: ${fmtGrouped(base)} base + ${fmtGrouped(growth)} × ${cur.level - 1} levels`;
    return `<div class="k84-stat-card" title="${esc(tip)}">
      <div class="k84-stat-label">${esc(f.label || f.key)}</div>
      <div class="k84-stat-value">${fmtGrouped(cur.stats[f.key])}</div>
      <div class="k84-stat-growth">Lv ${esc(cur.level)}</div>
    </div>`;
  }).join("");
  const tierMax = cur.tierMaxLevel != null ? ` · tier max Lv ${esc(cur.tierMaxLevel)}` : "";
  return `<div class="k84-level-basis">Lv ${esc(cur.level)} · Tier ${esc(cur.tierNo)}${tierMax}</div>
    <div class="k84-stat-grid">${tiles}</div>
    <div class="k84-card-note">Tier ${esc(cur.tierNo)} base + growth × ${esc(cur.level - 1)} levels. Awakening bonus is not included.</div>`;
}

function k84HeroLevelCalcHtml(active, heroDetail) {
  const range = k84HeroLevelRange(heroDetail);
  if (!range) return "";
  const code = active && active.code ? active.code : "";
  const level = range.maxLevel;
  return `<section class="k84-tier-card k84-level-calc" data-k84-level-calc data-hero-code="${esc(code)}">
    <div class="k84-card-head"><h4>Stats at level</h4><span class="badge">No awakening</span></div>
    <div class="k84-level-controls">
      <label for="k84-level-input">Level</label>
      <input id="k84-level-input" class="input k84-level-input" type="number" min="1" max="${esc(range.maxLevel)}" step="1" value="${esc(level)}" inputmode="numeric" data-k84-level-input="${esc(code)}">
      <span class="k84-level-max">of ${esc(range.maxLevel)}</span>
    </div>
    <div data-k84-level-result>${k84HeroLevelResultHtml(heroDetail, level)}</div>
    <div class="k84-card-note">Tier switches at the previous promotion max level. Lv 1 base stats and growth come from local cCharacterLevelTable rows. Calculated from local rows; the exact in-game formula is not verified.</div>
  </section>`;
}

function updateK84HeroLevelCalc(input) {
  if (!input) return;
  const wrap = input.closest ? input.closest("[data-k84-level-calc]") : null;
  const code = input.getAttribute ? input.getAttribute("data-k84-level-input") : null;
  const detail = DB.heroDetails && DB.heroDetails.heroes && code != null ? DB.heroDetails.heroes[String(code)] : null;
  if (!wrap || !detail) return;
  const range = k84HeroLevelRange(detail);
  if (!range) return;
  const target = wrap.querySelector("[data-k84-level-result]");
  const rawText = String(input.value == null ? "" : input.value).trim();
  const raw = parseInt(rawText, 10);
  if (!rawText || !Number.isFinite(raw)) {
    if (target) target.innerHTML = `<div class="k84-missing-line">Enter a level from ${esc(range.min)} to ${esc(range.maxLevel)}.</div>`;
    return;
  }
  const level = Math.max(range.min, Math.min(range.maxLevel, raw));
  if (String(input.value) !== String(level)) input.value = String(level);
  if (target) target.innerHTML = k84HeroLevelResultHtml(detail, level);
}

function k78ExpRows() {
  const data = DB.heroExpTable;
  if (Array.isArray(data)) return data;
  return data && Array.isArray(data.rows) ? data.rows : [];
}

function k78ExpRange() {
  const levels = k78ExpRows().map((r) => Number(r.level)).filter((n) => Number.isFinite(n));
  if (!levels.length) return null;
  return { min: Math.min(...levels), max: Math.max(...levels) };
}

function k78ExpAtLevel(rows, level) {
  if (level <= 1) return 0;
  const row = rows.find((r) => Number(r.level) === level - 1);
  return row ? Number(row.character_exp) : NaN;
}

function k78ExpBetween(fromRaw, toRaw) {
  const rows = k78ExpRows();
  const range = k78ExpRange();
  if (!range || !rows.length) return { ok: false, reason: "Character EXP table is not loaded." };
  const parse = (v) => {
    if (v === null || v === undefined || v === "") return null;
    const n = parseInt(v, 10);
    return Number.isFinite(n) ? n : null;
  };
  const rawFrom = parse(fromRaw);
  const rawTo = parse(toRaw);
  if (rawFrom === null || rawTo === null) return { ok: false, range, reason: "Enter a current level and a target level." };
  const from = Math.max(range.min, Math.min(range.max, rawFrom));
  const to = Math.max(range.min, Math.min(range.max, rawTo));
  if (to <= from) return { ok: false, from, to, range, reason: "Target level must be higher than current level." };
  const fromTotal = k78ExpAtLevel(rows, from);
  const toTotal = k78ExpAtLevel(rows, to);
  if (!Number.isFinite(fromTotal) || !Number.isFinite(toTotal)) {
    return { ok: false, from, to, range, reason: "Local table rows are incomplete for these levels." };
  }
  return { ok: true, from, to, range, fromTotal, toTotal, required: toTotal - fromTotal };
}

function k78ExpResultHtml() {
  const res = k78ExpBetween(heroExpCalc.from, heroExpCalc.to);
  if (!res.ok) return `<div class="k84-missing-line">${esc(res.reason)}</div>`;
  return `<div class="k78-exp-answer"><span>Character EXP needed</span><b>${fmtGrouped(res.required)}</b></div>
    <div class="k84-card-note">Lv ${esc(res.from)} → Lv ${esc(res.to)} · cumulative total ${fmtGrouped(res.fromTotal)} → ${fmtGrouped(res.toTotal)}.</div>`;
}

function k78ExpCalculatorHtml() {
  const range = k78ExpRange();
  if (!range) return "";
  const from = Math.max(range.min, Math.min(range.max, Number(heroExpCalc.from) || range.min));
  const to = Math.max(range.min, Math.min(range.max, Number(heroExpCalc.to) || range.max));
  return `<section class="k84-tier-card k78-exp-calc" data-k78-exp-calc>
    <div class="k84-card-head"><h4>Character EXP calculator</h4><span class="badge">Lv ${esc(range.min)}–${esc(range.max)}</span></div>
    <div class="k78-exp-controls">
      <label>Current level<input class="input k84-level-input" type="number" min="${esc(range.min)}" max="${esc(range.max)}" step="1" value="${esc(from)}" data-k78-exp-input="from" inputmode="numeric"></label>
      <label>Target level<input class="input k84-level-input" type="number" min="${esc(range.min)}" max="${esc(range.max)}" step="1" value="${esc(to)}" data-k78-exp-input="to" inputmode="numeric"></label>
    </div>
    <div data-k78-exp-result>${k78ExpResultHtml()}</div>
    <div class="k84-card-note">Uses cumulative thresholds from the local cCharacterExpTable. Reaching target level T uses the row for level T − 1. Calculated from local rows; the exact in-game formula is not verified.</div>
  </section>`;
}

function updateK78ExpCalculator(input) {
  const wrap = input && input.closest ? input.closest("[data-k78-exp-calc]") : null;
  if (!wrap) return;
  const range = k78ExpRange();
  if (!range) return;
  const fromEl = wrap.querySelector('[data-k78-exp-input="from"]');
  const toEl = wrap.querySelector('[data-k78-exp-input="to"]');
  const parse = (el, fallback) => {
    if (!el) return fallback;
    const raw = String(el.value == null ? "" : el.value).trim();
    if (!raw) return null;
    const n = parseInt(raw, 10);
    return Number.isFinite(n) ? n : null;
  };
  const sync = (el, parsed) => {
    if (parsed === null) return null;
    const clamped = Math.max(range.min, Math.min(range.max, parsed));
    if (el && String(el.value) !== String(clamped)) el.value = String(clamped);
    return clamped;
  };
  const fromRaw = parse(fromEl, heroExpCalc.from);
  const toRaw = parse(toEl, heroExpCalc.to);
  const nextFrom = sync(fromEl, fromRaw);
  const nextTo = sync(toEl, toRaw);
  if (nextFrom !== null) heroExpCalc.from = nextFrom;
  if (nextTo !== null) heroExpCalc.to = nextTo;
  const out = wrap.querySelector("[data-k78-exp-result]");
  if (!out) return;
  if (fromRaw === null || toRaw === null) {
    out.innerHTML = '<div class="k84-missing-line">Enter a current level and a target level.</div>';
    return;
  }
  out.innerHTML = k78ExpResultHtml();
}

function k84StatsHtml(active, heroDetail) {
  if (!DB.heroDetails) {
    return `<div class="k84-missing-box"><strong>Hero details export not loaded.</strong> Base stats and readable skills stay unavailable until the export is built.<details class="profile-source"><summary>Data note</summary>Run <code>data/research/k84_hero_details_pipeline/build_k84_hero_details.py</code> and <code>build_k84_web.py</code>.</details></div>${k78ExpCalculatorHtml()}`;
  }
  if (!heroDetail || !Array.isArray(heroDetail.tiers) || !heroDetail.tiers.length) {
    return `<div class="k84-missing-box"><strong>Base stats and growth unavailable.</strong> Local data has no stat rows for hero code <code>${esc(active.code)}</code>. No values were copied from another hero.<details class="profile-source"><summary>Data note</summary>No row for hero code <code>${esc(active.code)}</code>${active.character_index != null ? ` (character index ${esc(active.character_index)})` : ""} in the local <code>cCharacterLevelTable</code> table. A missing row does not prove the game has none.</details></div>${k78ExpCalculatorHtml()}`;
  }
  const fields = k84StatFields();
  const promoByTier = {};
  for (const p of heroDetail.promotion || []) promoByTier[String(p.tier)] = p;
  const tierCards = heroDetail.tiers.map((tier, idx) => {
    const promo = promoByTier[String(tier.tier)] || {};
    const tierNo = idx + 1;
    const rows = fields.map((f) => {
      const value = tier.stats ? tier.stats[f.key] : null;
      const growth = tier.growth ? tier.growth[f.key] : null;
      return `<div class="k84-stat-card">
        <div class="k84-stat-label">${esc(f.label || f.key)}</div>
        <div class="k84-stat-value">${fmtGrouped(value)}</div>
        <div class="k84-stat-growth" title="${esc(f.growth_key || "LEVELUP_" + f.key)} growth value from cCharacterLevelTable">${growth == null ? "growth —" : `+${fmtGrouped(growth)} / level`}</div>
      </div>`;
    }).join("");
    const stanceList = (tier.stances || []).length ? tier.stances.join(", ") : "—";
    return `<section class="k84-tier-card">
      <div class="k84-card-head">
        <h4>Tier ${tierNo} base stats <span class="k84-tier-type">(tier_type ${esc(tier.tier)})</span></h4>
        <span class="badge">${promo.max_level != null ? `Max Lv ${esc(promo.max_level)}` : "Max level —"}</span>
      </div>
      <div class="k84-stat-grid">${rows}</div>
      <div class="k84-card-note">Lv 1 base stats and <code>LEVELUP_*</code> growth per level from <code>cCharacterLevelTable</code>. Stance indexes: <code>${esc(stanceList)}</code>.</div>
    </section>`;
  }).join("");
  const promoRows = (heroDetail.promotion || []).map((p) => {
    const money = Number(p.require_money || 0);
    const cost = money > 0 ? `${fmtGrouped(money)} ${k85CurrencyLabel(p.money_type)}` : "No currency cost";
    return `<div class="k84-promo-row"><span class="badge">Tier ${esc((p.tier || 0) + 1)}</span><span>Max Lv <b>${esc(p.max_level)}</b></span><span>${esc(cost)}</span>${p.awakening_add_stat_group ? `<span>Awakening group <b>${esc(p.awakening_add_stat_group)}</b></span>` : ""}</div>`;
  }).join("");
  const awakening = heroDetail.awakening || [];
  const awakeningRows = awakening.map((row) => {
    const parts = fields.map((f) => [f.label || f.key, row.stats ? row.stats[f.key] : 0])
      .filter(([, v]) => Number(v) !== 0 && v != null)
      .map(([label, v]) => `${esc(label)} +${fmtGrouped(v)}`);
    const extras = [];
    if (Number(row.price_value || 0) > 0) extras.push(`Cost ${fmtGrouped(row.price_value)} ${k85CurrencyLabel(row.price_item_index)}`);
    if (Number(row.need_character_card_value || 0) > 0) extras.push(`Needs ${fmtGrouped(row.need_character_card_value)} character card${Number(row.need_character_card_value) === 1 ? "" : "s"}`);
    return `<div class="k84-awaken-row"><span class="badge">Lv ${esc(row.level)}</span><span class="k84-awaken-stats">${parts.length ? parts.join(" · ") : "No stat bonus"}</span><span class="k84-awaken-cost">${esc(extras.join(" · "))}</span></div>`;
  }).join("");
  const awakenHtml = awakening.length
    ? `<details class="k84-details"><summary>Awakening bonuses — ${awakening.length} levels (group ${esc(heroDetail.awakening_group ?? "—")})</summary><div class="k84-awaken-list">${awakeningRows}</div></details>`
    : '<div class="k84-card-note">No awakening bonus rows are available for this hero.</div>';
  return `<div class="k84-stats-head"><div><h3 class="k78-section-heading">Base stats &amp; growth</h3><div class="k78-main-meta">Per-tier base stats and growth for each level. Table source is in the note below.</div></div><button type="button" class="btn sm ghost" data-act="hero-tab" data-tab="stances">Stances &amp; skills →</button></div>
    ${k84HeroLevelCalcHtml(active, heroDetail)}
    ${k78ExpCalculatorHtml()}
    ${tierCards}
    <section class="k84-tier-card">
      <div class="k84-card-head"><h4>Promotion</h4><span class="badge">${(heroDetail.promotion || []).length} row${(heroDetail.promotion || []).length === 1 ? "" : "s"}</span></div>
      <div class="k84-promo-list">${promoRows || '<div class="k84-card-note">No promotion rows are available for this hero.</div>'}</div>
    </section>
    <section class="k84-tier-card">
      <div class="k84-card-head"><h4>Awakening add stats</h4><span class="badge">Group ${esc(heroDetail.awakening_group ?? "—")}</span></div>
      ${awakenHtml}
    </section>
    <details class="profile-source"><summary>Data note</summary>Base stats, growth, promotion and awakening rows come from local K78 progression tables joined by CHARACTER_INDEX / CHARACTER_TYPE / group. Missing values mean no local row exists; they are not invented zeros.</details>`;
}

/* ---------------- K84 hero comparison (Base / Max toggle) ---------------- */
function k84CompareHeroById(id) {
  const heroes = Array.isArray(DB.characters) ? DB.characters : [];
  return heroes.find((c) => String(c.id) === String(id)) || null;
}

function k84CompareDetailFor(hero) {
  return DB.heroDetails && DB.heroDetails.heroes && hero ? DB.heroDetails.heroes[hero.code] || null : null;
}

function k84CompareEnsureSelection() {
  const heroes = Array.isArray(DB.characters) ? DB.characters : [];
  if (!heroes.length) {
    heroCompare.a = null;
    heroCompare.b = null;
    return { a: null, b: null };
  }
  if (!k84CompareHeroById(heroCompare.a)) heroCompare.a = heroes[0].id;
  const first = k84CompareHeroById(heroCompare.a);
  if (!k84CompareHeroById(heroCompare.b)) {
    const second = heroes.find((c) => String(c.id) !== String(heroCompare.a) && (!first || characterGroupKey(c) !== characterGroupKey(first)))
      || heroes.find((c) => String(c.id) !== String(heroCompare.a))
      || null;
    heroCompare.b = second ? second.id : null;
  }
  return { a: k84CompareHeroById(heroCompare.a), b: k84CompareHeroById(heroCompare.b) };
}

function k84CompareOptionLabel(hero) {
  const cat = heroCategory(hero);
  const roster = rosterBadgeText(hero);
  const detail = k84CompareDetailFor(hero);
  const missing = DB.heroDetails && !(detail && Array.isArray(detail.tiers) && detail.tiers.length) ? " · no local stats" : "";
  return `${hero.name} · ${cat.label || "Hero"}${roster ? ` · ${roster}` : ""}${missing}`;
}

function k84CompareSearchText(hero) {
  return `${k84CompareOptionLabel(hero)} ${hero.code || ""} ${hero.id || ""}`.toLowerCase();
}

function k84CompareOptionHtml(hero, slot, selectedId) {
  const selected = String(hero.id) === String(selectedId);
  const label = k84CompareOptionLabel(hero);
  return `<button type="button" class="k84-compare-option${selected ? " selected" : ""}" role="option" tabindex="-1" aria-selected="${selected ? "true" : "false"}" data-act="hero-compare-option" data-slot="${esc(slot)}" data-id="${esc(hero.id)}" data-search="${esc(k84CompareSearchText(hero))}">${esc(label)}</button>`;
}

function k84CompareComboHtml(slot, selectedId) {
  const heroes = Array.isArray(DB.characters) ? DB.characters : [];
  const selected = k84CompareHeroById(selectedId);
  const label = slot === "a" ? "Hero A" : "Hero B";
  const inputId = `k84-compare-input-${slot}`;
  const listId = `k84-compare-list-${slot}`;
  const options = heroes.map((hero) => k84CompareOptionHtml(hero, slot, selected ? selected.id : "")).join("");
  return `<div class="k84-compare-combo" data-compare-slot="${slot}">
    <label class="k84-compare-combo-label" for="${inputId}">${label}</label>
    <div class="k84-compare-input-wrap">
      <input id="${inputId}" class="input k84-compare-input" type="text" role="combobox" aria-autocomplete="list" aria-expanded="false" aria-controls="${listId}" aria-label="${label}: search or choose a hero" autocomplete="off" spellcheck="false" enterkeyhint="search" data-act="hero-compare-search" data-slot="${slot}" value="${esc(selected ? selected.name : "")}" placeholder="Type a hero name">
      <button type="button" class="k84-compare-caret" data-act="hero-compare-open-list" data-slot="${slot}" aria-label="Show heroes for ${label}" aria-expanded="false" aria-controls="${listId}" tabindex="-1">▾</button>
    </div>
    <div class="k84-compare-list" id="${listId}" role="listbox" aria-label="${label} hero choices" data-k84-compare-list="${slot}" hidden>
      ${options}
      <div class="k84-compare-empty" data-k84-compare-empty hidden>No hero name matches.</div>
    </div>
  </div>`;
}

function k84CompareComboFrom(el) {
  return el && el.closest ? el.closest(".k84-compare-combo") : null;
}

function k84CompareComboInput(combo) {
  return combo && combo.querySelector ? combo.querySelector('[data-act="hero-compare-search"]') : null;
}

function k84CompareComboList(combo) {
  return combo && combo.querySelector ? combo.querySelector("[data-k84-compare-list]") : null;
}

function k84CompareComboCaret(combo) {
  return combo && combo.querySelector ? combo.querySelector('[data-act="hero-compare-open-list"]') : null;
}

function k84CompareHintHtml() {
  if (!heroCompare.picking) return "";
  const picked = (Array.isArray(heroCompare.picked) ? heroCompare.picked : []).map(k84CompareHeroById).filter(Boolean);
  const chips = picked.map((hero) => `<button type="button" class="k84-compare-chip" data-act="hero-compare-pick-clear" data-id="${esc(hero.id)}" title="Remove ${esc(hero.name)} from the comparison">${esc(hero.name)} <span aria-hidden="true">×</span></button>`).join("");
  const text = picked.length
    ? "Compare mode: 1 of 2 heroes selected. Tap one more hero."
    : "Compare mode: tap two heroes to compare.";
  return `<span class="k84-compare-hint-text" data-k84-compare-hint-text>${esc(text)}</span>${chips ? `<span class="k84-compare-chips">${chips}</span>` : ""}`;
}

function syncHeroCompareUi() {
  const bar = document.getElementById("hero-compare-bar");
  if (bar) bar.hidden = currentSection !== "characters" || isCollectionView();
  const btn = document.getElementById("hero-compare-btn");
  if (btn) {
    const active = Boolean(heroCompare.picking);
    btn.textContent = active ? "Cancel compare" : "Compare heroes";
    btn.classList.toggle("active", active);
    btn.setAttribute("aria-pressed", active ? "true" : "false");
  }
  const hint = document.getElementById("hero-compare-hint");
  if (hint) hint.innerHTML = k84CompareHintHtml();
  const grid = document.getElementById("grid");
  if (grid) grid.classList.toggle("grid--compare-mode", currentSection === "characters" && !isCollectionView() && Boolean(heroCompare.picking));
}

function toggleHeroCompareMode() {
  heroCompare.picking = !heroCompare.picking;
  heroCompare.picked = [];
  if (currentSection === "characters") render();
  else syncHeroCompareUi();
}

function clearHeroComparePick(id) {
  heroCompare.picked = (Array.isArray(heroCompare.picked) ? heroCompare.picked : []).filter((pid) => String(pid) !== String(id));
  if (currentSection === "characters") render();
  else syncHeroCompareUi();
}

function pickHeroForCompare(id) {
  if (!heroCompare.picking) return false;
  const hero = k84CompareHeroById(id);
  if (!hero) return false;
  const picked = Array.isArray(heroCompare.picked) ? heroCompare.picked.slice() : [];
  const existing = picked.findIndex((pid) => String(pid) === String(hero.id));
  if (existing >= 0) {
    picked.splice(existing, 1);
    heroCompare.picked = picked;
    if (currentSection === "characters") render();
    else syncHeroCompareUi();
    return true;
  }
  picked.push(hero.id);
  heroCompare.picked = picked;
  if (picked.length >= 2) {
    heroCompare.a = picked[0];
    heroCompare.b = picked[1];
    heroCompare.picking = false;
    heroCompare.picked = [];
    heroCompare.mode = "base";
    if (currentSection === "characters") render();
    else syncHeroCompareUi();
    const compareBtn = document.getElementById("hero-compare-btn");
    if (compareBtn && typeof compareBtn.focus === "function") compareBtn.focus();
    openHeroCompare();
    return true;
  }
  if (currentSection === "characters") render();
  else syncHeroCompareUi();
  return true;
}

function closeHeroCompareCombo(combo) {
  if (!combo) return;
  const list = k84CompareComboList(combo);
  if (list) list.hidden = true;
  const input = k84CompareComboInput(combo);
  if (input) {
    const slot = input.getAttribute ? input.getAttribute("data-slot") : null;
    const hero = slot ? k84CompareHeroById(heroCompare[slot]) : null;
    if (hero) input.value = hero.name;
    if (input.setAttribute) input.setAttribute("aria-expanded", "false");
  }
  const caret = k84CompareComboCaret(combo);
  if (caret && caret.setAttribute) caret.setAttribute("aria-expanded", "false");
}

function closeHeroCompareLists() {
  document.querySelectorAll(".k84-compare-combo").forEach((combo) => closeHeroCompareCombo(combo));
}

function filterHeroCompareCombo(input, showAll) {
  const combo = k84CompareComboFrom(input);
  if (!combo) return;
  const list = k84CompareComboList(combo);
  if (!list) return;
  const query = showAll ? "" : String(input.value || "").trim().toLowerCase();
  let visible = 0;
  list.querySelectorAll(".k84-compare-option").forEach((opt) => {
    const hay = String(opt.getAttribute ? opt.getAttribute("data-search") || "" : "").toLowerCase();
    const match = !query || hay.includes(query);
    opt.hidden = !match;
    if (match) visible++;
  });
  const empty = list.querySelector("[data-k84-compare-empty]");
  if (empty) empty.hidden = visible > 0;
  list.hidden = false;
  if (input.setAttribute) input.setAttribute("aria-expanded", "true");
  const caret = k84CompareComboCaret(combo);
  if (caret && caret.setAttribute) caret.setAttribute("aria-expanded", "true");
}

function openHeroCompareList(el) {
  const combo = k84CompareComboFrom(el);
  if (!combo) return;
  document.querySelectorAll(".k84-compare-combo").forEach((other) => { if (other !== combo) closeHeroCompareCombo(other); });
  filterHeroCompareCombo(k84CompareComboInput(combo), true);
}

function k84CompareVisibleOptions(list) {
  if (!list || !list.querySelectorAll) return [];
  return [...list.querySelectorAll(".k84-compare-option")].filter((opt) => !opt.hidden);
}

function chooseHeroCompareOption(option) {
  if (!option || !option.getAttribute) return;
  const slot = option.getAttribute("data-slot");
  const id = option.getAttribute("data-id");
  const combo = k84CompareComboFrom(option);
  setHeroComparePick(slot, id);
  closeHeroCompareCombo(combo);
}

function k84CompareSelectFirstOption(input) {
  const combo = k84CompareComboFrom(input);
  if (!combo) return false;
  const first = k84CompareVisibleOptions(k84CompareComboList(combo))[0];
  if (first) {
    chooseHeroCompareOption(first);
    return true;
  }
  closeHeroCompareCombo(combo);
  return false;
}

function handleHeroCompareSearchKeydown(e) {
  const t = e && e.target;
  if (!t || !t.getAttribute || t.getAttribute("data-act") !== "hero-compare-search") return false;
  if (e.key === "ArrowDown" || e.key === "ArrowUp") {
    e.preventDefault();
    openHeroCompareList(t);
    return true;
  }
  if (e.key === "Tab") {
    closeHeroCompareCombo(k84CompareComboFrom(t));
    return false;
  }
  if (e.key === "Enter") {
    e.preventDefault();
    k84CompareSelectFirstOption(t);
    return true;
  }
  if (e.key === "Escape") {
    const combo = k84CompareComboFrom(t);
    const list = k84CompareComboList(combo);
    if (list && !list.hidden) {
      e.preventDefault();
      if (e.stopImmediatePropagation) e.stopImmediatePropagation();
      closeHeroCompareCombo(combo);
      return true;
    }
  }
  return false;
}

function k84CompareNum(value) {
  if (value === null || value === undefined || value === "") return null;
  const n = Number(value);
  return Number.isFinite(n) ? n : null;
}

function k84HeroBaseStats(heroDetail) {
  if (!heroDetail || !Array.isArray(heroDetail.tiers) || !heroDetail.tiers.length) return null;
  const tier = [...heroDetail.tiers].sort((a, b) => Number(a.tier) - Number(b.tier))[0];
  return {
    stats: Object.assign({}, tier.stats || {}),
    tier: tier.tier,
    level: 1,
    growth: Object.assign({}, tier.growth || {}),
  };
}

function k84HeroMaxStats(heroDetail) {
  if (!heroDetail || !Array.isArray(heroDetail.tiers) || !heroDetail.tiers.length) return null;
  const tiers = [...heroDetail.tiers].sort((a, b) => Number(a.tier) - Number(b.tier));
  const tier = tiers[tiers.length - 1];
  const promos = Array.isArray(heroDetail.promotion) ? heroDetail.promotion : [];
  const promo = promos.find((p) => Number(p.tier) === Number(tier.tier)) || null;
  if (!promo) return null;
  const maxLevel = k84CompareNum(promo.max_level);
  if (maxLevel === null || maxLevel < 1) return null;
  const awakeningRows = Array.isArray(heroDetail.awakening) ? heroDetail.awakening : [];
  let awakening = null;
  for (const row of awakeningRows) {
    if (!awakening || Number(row.level) > Number(awakening.level)) awakening = row;
  }
  const stats = {};
  for (const f of k84StatFields()) {
    const base = k84CompareNum(tier.stats ? tier.stats[f.key] : null);
    if (base === null) {
      stats[f.key] = null;
      continue;
    }
    const growthRaw = k84CompareNum(tier.growth ? tier.growth[f.key] : null);
    const growth = growthRaw === null ? 0 : growthRaw;
    const bonusRaw = awakening && awakening.stats ? k84CompareNum(awakening.stats[f.key]) : null;
    const bonus = bonusRaw === null ? 0 : bonusRaw;
    stats[f.key] = base + growth * (maxLevel - 1) + bonus;
  }
  return {
    stats,
    tier: tier.tier,
    level: maxLevel,
    maxLevel,
    growth: tier.growth || {},
    baseStats: tier.stats || {},
    awakeningLevel: awakening ? awakening.level : null,
    awakeningStats: awakening && awakening.stats ? awakening.stats : {},
  };
}

function k84CompareModeValue(mode) {
  const value = String(mode || "").toLowerCase();
  return value === "max" || value === "level" ? value : "base";
}

function k84CompareLevelValue(raw) {
  if (raw === null || raw === undefined || String(raw).trim() === "") return 80;
  const n = Number(raw);
  return Number.isFinite(n) ? Math.max(1, Math.min(80, Math.round(n))) : 80;
}

function k84CompareStatValues(heroDetail, mode, level) {
  if (!DB.heroDetails || !heroDetail) return null;
  const resolvedMode = k84CompareModeValue(mode);
  const cur = resolvedMode === "level" ? k84HeroStatsAtLevel(heroDetail, level)
    : (resolvedMode === "max" ? k84HeroMaxStats(heroDetail) : k84HeroBaseStats(heroDetail));
  return cur && cur.stats ? cur.stats : null;
}
// = is blue (equal), ▲ is green (higher), ▼ is red (lower) than the other hero.
function k84CompareStatMarkerHtml(val, otherVal, otherName) {
  const a = k84CompareNum(val);
  const b = k84CompareNum(otherVal);
  if (a === null || b === null) return "";
  const who = otherName ? String(otherName) : "the other hero";
  if (a === b) return `<span class="k84-cmp-marker k84-cmp-eq" title="Equal to ${esc(who)}" aria-label="Equal to ${esc(who)}">=</span>`;
  if (a > b) return `<span class="k84-cmp-marker k84-cmp-up" title="Higher than ${esc(who)}" aria-label="Higher than ${esc(who)}">▲</span>`;
  return `<span class="k84-cmp-marker k84-cmp-down" title="Lower than ${esc(who)}" aria-label="Lower than ${esc(who)}">▼</span>`;
}
function k84CompareStatsHtml(heroDetail, mode, level, otherStats, otherName) {
  const resolvedMode = k84CompareModeValue(mode);
  if (!DB.heroDetails) {
    return '<div class="k84-missing-box"><strong>Hero details export not loaded.</strong> Stats are unavailable until the K84 builders run.</div>';
  }
  const base = k84HeroBaseStats(heroDetail);
  if (!base) {
    return '<div class="k84-missing-box"><strong>No base stats are available for this hero.</strong> No values were copied from another hero.<details class="profile-source"><summary>Data note</summary>No row for this hero in the local cCharacterLevelTable table.</details></div>';
  }
  if (resolvedMode === "level") {
    const cur = k84HeroStatsAtLevel(heroDetail, level);
    if (!cur) {
      return '<div class="k84-missing-box"><strong>Level calculation unavailable.</strong> No promotion max level is available for this hero.</div>';
    }
    const tiles = k84StatFields().map((f) => {
      const val = cur.stats ? cur.stats[f.key] : null;
      const baseVal = cur.baseStats ? cur.baseStats[f.key] : null;
      const growthRaw = k84CompareNum(cur.growth ? cur.growth[f.key] : null);
      const grow = growthRaw === null ? 0 : growthRaw;
      const levels = cur.level - 1;
      const diff = val !== null && baseVal !== null ? val - baseVal : null;
      const sub = diff !== null ? `${diff > 0 ? "+" : ""}${fmtGrouped(diff)} vs base` : "Level";
      const title = `${f.label || f.key}: ${fmtGrouped(baseVal)} base + ${fmtGrouped(grow)} × ${levels} levels`;
      return `<div class="k84-compare-stat" title="${esc(title)}">
        <span class="k84-compare-stat-label">${esc(f.label || f.key)}</span>
        <div class="k84-compare-stat-line"><b class="k84-compare-stat-value">${fmtGrouped(val)}</b>${k84CompareStatMarkerHtml(val, otherStats ? otherStats[f.key] : null, otherName)}</div>
        <span class="k84-compare-stat-sub">${esc(sub)}</span>
      </div>`;
    }).join("");
    return `<div class="k84-compare-basis">Level ${esc(cur.level)} · Tier ${esc(cur.tierNo)}</div>
      <div class="k84-compare-stat-grid">${tiles}</div>
      <div class="k84-compare-formula">Tier ${esc(cur.tierNo)} base + growth × ${esc(cur.level - 1)} levels (no awakening). Calculated from local K84 rows; exact game formula not verified.</div>`;
  }
  const current = resolvedMode === "max" ? k84HeroMaxStats(heroDetail) : base;
  if (!current) {
    return '<div class="k84-missing-box"><strong>Max-level calculation unavailable.</strong> No promotion max level is available for this hero.</div>';
  }
  const tiles = k84StatFields().map((f) => {
    const val = current.stats ? current.stats[f.key] : null;
    const baseVal = base.stats ? base.stats[f.key] : null;
    let sub = "Lv 1 base";
    let title = `${f.label || f.key}: Lv 1 base value from cCharacterLevelTable tier ${Number(current.tier) + 1}`;
    if (resolvedMode === "max") {
      const growthRaw = k84CompareNum(current.growth ? current.growth[f.key] : null);
      const grow = growthRaw === null ? 0 : growthRaw;
      const awRaw = k84CompareNum(current.awakeningStats ? current.awakeningStats[f.key] : null);
      const aw = awRaw === null ? 0 : awRaw;
      const levels = current.maxLevel - 1;
      title = `${f.label || f.key}: ${fmtGrouped(baseVal)} base + ${fmtGrouped(grow)} × ${levels} levels${current.awakeningLevel != null ? ` + ${fmtGrouped(aw)} awakening Lv ${current.awakeningLevel}` : ""}`;
      if (val !== null && baseVal !== null) {
        const diff = val - baseVal;
        sub = `${diff > 0 ? "+" : ""}${fmtGrouped(diff)} vs base`;
      } else {
        sub = "Max";
      }
    }
    return `<div class="k84-compare-stat" title="${esc(title)}">
      <span class="k84-compare-stat-label">${esc(f.label || f.key)}</span>
      <div class="k84-compare-stat-line"><b class="k84-compare-stat-value">${fmtGrouped(val)}</b>${k84CompareStatMarkerHtml(val, otherStats ? otherStats[f.key] : null, otherName)}</div>
      <span class="k84-compare-stat-sub">${esc(sub)}</span>
    </div>`;
  }).join("");
  const tierNo = Number(current.tier) + 1;
  const basis = resolvedMode === "max"
    ? `Max Lv ${esc(current.maxLevel)} · Tier ${esc(tierNo)} advanced`
    : `Base · Lv 1 · Tier ${esc(tierNo)}`;
  const formula = resolvedMode === "max"
    ? `Tier ${esc(tierNo)} base + growth × ${esc(current.maxLevel - 1)} levels${current.awakeningLevel != null ? ` + awakening Lv ${esc(current.awakeningLevel)} bonus` : ""}.`
    : "Lv 1 table values from cCharacterLevelTable.";
  return `<div class="k84-compare-basis">${basis}</div>
    <div class="k84-compare-stat-grid">${tiles}</div>
    <div class="k84-compare-formula">${formula}</div>`;
}

function k84CompareCardHtml(hero, mode, side) {
  const detail = k84CompareDetailFor(hero);
  const cat = heroCategory(hero);
  const roster = rosterBadgeText(hero);
  const role = [hero.job, hero.attack].filter(Boolean).join(" · ");
  const resolvedMode = k84CompareModeValue(mode);
  const level = k84CompareLevelValue(heroCompare.level);
  const modeLabel = resolvedMode === "max" ? "Max" : (resolvedMode === "level" ? "Level" : "Base");
  const otherHero = side === "A" ? k84CompareHeroById(heroCompare.b) : (side === "B" ? k84CompareHeroById(heroCompare.a) : null);
  const otherStats = otherHero ? k84CompareStatValues(k84CompareDetailFor(otherHero), resolvedMode, level) : null;
  const otherName = otherHero ? otherHero.name : "";
  return `<article class="k84-compare-card" data-compare-hero="${esc(hero.code)}" data-compare-mode="${esc(resolvedMode)}">
    <div class="k84-compare-card-head">
      <div class="k84-compare-portrait">${characterPortraitHtml(hero)}</div>
      <div class="k84-compare-identity">
        <span class="k84-compare-side">Hero ${esc(side || "A")} · ${modeLabel}</span>
        <h3 class="k84-compare-name">${esc(hero.name)}</h3>
        <div class="k84-compare-tags">
          <span class="badge k78-cat k78-cat--${esc(cat.key)}">${esc(cat.label || "Hero")}</span>
          ${roster ? `<span class="badge k78-roster">${esc(roster)}</span>` : '<span class="badge k78-hidden">Hidden</span>'}
          <span class="badge char-code">${esc(hero.code)}</span>
        </div>
        <div class="k84-compare-role">${role ? esc(role) : "Profile data missing"}</div>
      </div>
    </div>
    ${k84CompareStatsHtml(detail, resolvedMode, level, otherStats, otherName)}
  </article>`;
}

function k84CompareGridHtml() {
  const sel = k84CompareEnsureSelection();
  const mode = k84CompareModeValue(heroCompare.mode);
  if (!sel.a && !sel.b) return '<div class="k84-missing-box">No heroes are loaded.</div>';
  return [sel.a, sel.b].map((hero, idx) => {
    const side = idx === 0 ? "A" : "B";
    return hero
      ? k84CompareCardHtml(hero, mode, side)
      : `<article class="k84-compare-card k84-compare-card--empty"><div class="k84-missing-box">Choose a hero for slot ${side}.</div></article>`;
  }).join("");
}

function k84CompareModeButtonsHtml() {
  const mode = k84CompareModeValue(heroCompare.mode);
  const modes = [
    ["base", "Base", "Lv 1 base stats"],
    ["max", "Max", "Max level with advancement, growth and awakening"],
    ["level", "Level", "Calculated stats at a chosen level 1–80 (no awakening)"],
  ];
  return modes.map(([id, label, title]) => `<button type="button" class="k84-compare-mode-btn${mode === id ? " active" : ""}" data-act="hero-compare-mode" data-mode="${id}" aria-pressed="${mode === id ? "true" : "false"}" title="${title}">${label}</button>`).join("");
}

function k84CompareNoteHtml() {
  return "<strong>Base</strong> shows Lv 1 tier 1 base stats. <strong>Max</strong> includes tier 2 advancement, level growth to the promotion max level, and the highest awakening stat row. Awakening rows are treated as stored level totals and are not summed. <strong>Level</strong> shows calculated Lv 1–80 stats at the chosen level with no awakening. All levels use local K84 rows; the game's exact formula is not verified. Stat markers compare each value with the other hero in the same mode: <strong class=\"k84-cmp-eq\">=</strong> equal (blue), <strong class=\"k84-cmp-up\">▲</strong> higher (green), <strong class=\"k84-cmp-down\">▼</strong> lower (red).";
}

/* ---- Compare skills and damage (one stance per hero, chosen in the sheet or here) ---- */
function k84CompareStanceFor(hero, stances) {
  const list = Array.isArray(stances) ? stances : [];
  if (!list.length) return null;
  const sel = heroStanceIndex(hero, list);
  return list.find((st) => String(st.index) === String(sel)) || list[0];
}
function k84CompareSkillRows(stance) {
  return ((stance && stance.skills) || []).map((sk) => ({
    skill: sk,
    detail: k84SkillEntry(sk),
    elements: k78SkillElements(sk),
    dmg: k84SkillDamageSummary(k84SkillEntry(sk)),
  }));
}
function k84CompareSkillTotals(rows) {
  const totals = { minDamage: null, maxDamage: null, dpsMin: null, dpsMax: null, damaging: 0 };
  (rows || []).forEach((row) => {
    const dmg = row && row.dmg;
    if (!dmg) return;
    if (dmg.minDamage != null) totals.minDamage = (totals.minDamage == null ? 0 : totals.minDamage) + dmg.minDamage;
    if (dmg.maxDamage != null) totals.maxDamage = (totals.maxDamage == null ? 0 : totals.maxDamage) + dmg.maxDamage;
    if (dmg.dpsMin != null) totals.dpsMin = (totals.dpsMin == null ? 0 : totals.dpsMin) + dmg.dpsMin;
    if (dmg.dpsMax != null) totals.dpsMax = (totals.dpsMax == null ? 0 : totals.dpsMax) + dmg.dpsMax;
    if (dmg.hasDamage) totals.damaging += 1;
  });
  return totals;
}
function k84CompareRoundDamage(value) {
  return value == null ? null : Math.round(value);
}
function k84CompareRoundDps(value) {
  return value == null ? null : Math.round(value * 10) / 10;
}
// Slot keys compare as numbers, so "01", "1" and 1 all match the same slot.
function k84CompareSlotKey(slot) {
  if (slot === null || slot === undefined) return "";
  const text = String(slot).trim();
  if (!text) return "";
  const num = Number(text);
  return Number.isFinite(num) ? String(num) : text;
}
function k84CompareSkillDamageText(value) {
  return value == null ? "—" : fmtGrouped(Math.round(value));
}
function k84CompareDpsText(value) {
  if (value == null) return "—";
  return fmtGrouped(Number(Number(value).toFixed(1)));
}
function k84CompareSkillColumnHtml(hero, slot, otherHero) {
  const side = slot === "a" ? "A" : "B";
  const stances = Array.isArray(hero && hero.stances) ? hero.stances : [];
  const otherStances = Array.isArray(otherHero && otherHero.stances) ? otherHero.stances : [];
  const stance = k84CompareStanceFor(hero, stances);
  const rows = k84CompareSkillRows(stance);
  const otherRows = k84CompareSkillRows(k84CompareStanceFor(otherHero, otherStances));
  const totals = k84CompareSkillTotals(rows);
  const otherTotals = k84CompareSkillTotals(otherRows);
  const otherName = otherHero ? otherHero.name : "";
  const heroElems = k78HeroElements(hero);
  // Skill rows are matched to the other hero's skill in the same slot, not by name.
  const otherBySlot = {};
  otherRows.forEach((row) => {
    const key = k84CompareSlotKey(row.skill ? row.skill.slot : null);
    if (key) otherBySlot[key] = row;
  });
  const chips = stances.length > 1 ? `<div class="k84-cmp-stances" role="group" aria-label="Stance for Hero ${side}">${stances.map((st) => {
    const on = stance && String(st.index) === String(stance.index);
    const label = st.name ? esc(st.name) : `Unnamed stance — ${esc(st.code || st.index || "?")}`;
    return `<button type="button" class="k84-cmp-stance-btn${on ? " active" : ""}" data-act="hero-compare-stance" data-slot="${slot}" data-index="${esc(st.index)}" aria-pressed="${on ? "true" : "false"}" title="Compare ${esc(hero.name)} in ${label}">${label}${k78ElementTagsHtml(k78StanceElements(st), { titleNote: "element in this stance's local skill text" })}</button>`;
  }).join("")}</div>` : (stances.length === 1 && stance && stance.name ? `<div class="k84-cmp-stance-single" title="Stance">Stance <b>${esc(stance.name)}</b></div>` : "");
  const skillsHtml = rows.length ? rows.map((row) => {
    const sk = row.skill || {};
    const dmg = row.dmg;
    const slotKey = k84CompareSlotKey(sk.slot);
    const otherRow = slotKey ? otherBySlot[slotKey] || null : null;
    const otherDmg = otherRow && otherRow.dmg && otherRow.dmg.hasDamage ? otherRow.dmg : null;
    const cd = dmg && dmg.cooldownMs ? fmtK78Cooldown(dmg.cooldownMs) : (sk.cooldown_ms ? fmtK78Cooldown(sk.cooldown_ms) : "—");
    const name = sk.name || (row.detail && row.detail.name) || `Unnamed skill — ${sk.code || sk.index || "?"}`;
    const minLv = dmg && dmg.minLevel != null ? dmg.minLevel : 1;
    const maxLv = dmg && dmg.maxLevel != null ? dmg.maxLevel : (sk.level_count || "max");
    const skillMark = (value, otherValue, isDps) => {
      const shown = isDps ? k84CompareRoundDps(value) : k84CompareRoundDamage(value);
      const otherShown = isDps ? k84CompareRoundDps(otherValue) : k84CompareRoundDamage(otherValue);
      return k84CompareStatMarkerHtml(shown, otherShown, otherName);
    };
    const nums = dmg && dmg.hasDamage
      ? `<div class="k84-cmp-skill-nums"><span>Lv ${esc(minLv)} (min): <b>${esc(k84CompareSkillDamageText(dmg.minDamage))}</b>${skillMark(dmg.minDamage, otherDmg ? otherDmg.minDamage : null, false)} dmg · <b>${esc(k84CompareDpsText(dmg.dpsMin))}</b>${skillMark(dmg.dpsMin, otherDmg ? otherDmg.dpsMin : null, true)} DPS</span><span>Lv ${esc(maxLv)} (max): <b>${esc(k84CompareSkillDamageText(dmg.maxDamage))}</b>${skillMark(dmg.maxDamage, otherDmg ? otherDmg.maxDamage : null, false)} dmg · <b>${esc(k84CompareDpsText(dmg.dpsMax))}</b>${skillMark(dmg.dpsMax, otherDmg ? otherDmg.dpsMax : null, true)} DPS</span></div>`
      : `<div class="k84-cmp-skill-nums k84-cmp-nodmg">No damage number in local skill rows — DPS not applicable</div>`;
    return `<div class="k84-cmp-skill-row">
      <div class="k84-cmp-skill-head">
        <span class="k78-skill-slot" aria-hidden="true">${esc(sk.slot != null ? sk.slot : "—")}</span>
        <span class="k84-cmp-skill-name">${esc(name)}</span>
        ${k78ElementTagsHtml(row.elements, { titleNote: "element in this skill's local text" })}
        <span class="k84-cmp-skill-cd" title="Cooldown">${esc(cd)}</span>
      </div>
      ${nums}
    </div>`;
  }).join("") : `<div class="k84-cmp-skill-empty">${stances.length ? "No active skills are listed for this stance." : "No stances or skills are available for this hero."}</div>`;
  const totalRow = (label, value, otherValue, isDps) => {
    const shown = isDps ? k84CompareRoundDps(value) : k84CompareRoundDamage(value);
    const otherShown = isDps ? k84CompareRoundDps(otherValue) : k84CompareRoundDamage(otherValue);
    return `<div class="k84-cmp-total-row"><span>${esc(label)}</span><b>${esc(isDps ? k84CompareDpsText(value) : k84CompareSkillDamageText(value))}</b>${k84CompareStatMarkerHtml(shown, otherShown, otherName)}</div>`;
  };
  const totalsHtml = rows.length ? `<div class="k84-cmp-totals">${totalRow("Stance min damage (Lv 1)", totals.minDamage, otherTotals.minDamage, false)}${totalRow("Stance max damage (max Lv)", totals.maxDamage, otherTotals.maxDamage, false)}${totalRow("Stance min DPS", totals.dpsMin, otherTotals.dpsMin, true)}${totalRow("Stance max DPS", totals.dpsMax, otherTotals.dpsMax, true)}</div>` : "";
  return `<div class="k84-cmp-skill-col" data-compare-slot="${slot}" data-stance-index="${esc(stance ? stance.index : "")}">
    <div class="k84-cmp-skill-col-head">
      <span class="k84-compare-side">Hero ${side}</span>
      <b class="k84-cmp-skill-hero">${esc(hero ? hero.name : "")}</b>
      ${k78ElementTagsHtml(heroElems, { titleNote: "element in this hero's local skill text" })}
    </div>
    ${chips}
    <div class="k84-cmp-skill-list">${skillsHtml}</div>
    ${totalsHtml}
  </div>`;
}
function k84CompareSkillsHtml() {
  const sel = k84CompareEnsureSelection();
  if (!sel.a && !sel.b) return "";
  const colA = sel.a ? k84CompareSkillColumnHtml(sel.a, "a", sel.b) : '<div class="k84-cmp-skill-col k84-cmp-skill-col--empty"><div class="k84-missing-box">Choose a hero for slot A.</div></div>';
  const colB = sel.b ? k84CompareSkillColumnHtml(sel.b, "b", sel.a) : '<div class="k84-cmp-skill-col k84-cmp-skill-col--empty"><div class="k84-missing-box">Choose a hero for slot B.</div></div>';
  return `<div class="k84-compare-skills-head">
      <h3 class="k78-section-heading">Skills &amp; damage</h3>
      <span class="k78-main-meta">One stance per hero · Lv 1 (min) to max skill level · DPS from cooldown</span>
      <span class="k84-cmp-slot-note" data-k84-compare-slot-note>Each skill's min/max damage and DPS are marked against the other hero's skill in the same slot, not by name.</span>
    </div>
    <div class="k84-cmp-skills-grid">${colA}${colB}</div>
    <div class="k84-compare-skills-note" data-k84-compare-skills-note><strong>Skill damage</strong> is the extra damage written in the local skill level rows (Lv 1 = min, highest skill level = max). The basic attack part of each hit is not included. <strong>DPS = skill damage ÷ cooldown (seconds)</strong> and assumes the skill is used as soon as its cooldown ends, with <strong>no bonuses, no cooldown reductions, no buffs, no critical hits, no cast time and no extra hits</strong>. Skills without a number in the local rows show — and no DPS. Element tags come from element words in the local skill text; one skill can name more than one element (for example a resistance buff). Skill markers match by slot (slot 1 vs slot 1, and so on), not by name; a marker shows only when both skills have a value. Stance totals use the same = / ▲ / ▼ markers against the other hero's chosen stance.</div>`;
}
function setHeroCompareStance(slot, index) {
  if (slot !== "a" && slot !== "b") return;
  const sel = k84CompareEnsureSelection();
  const hero = slot === "a" ? sel.a : sel.b;
  if (!hero || !Array.isArray(hero.stances) || !hero.stances.some((st) => String(st.index) === String(index))) return;
  heroStancePick[heroStanceKey(hero)] = String(index);
  refreshHeroCompareModal();
  if (typeof document !== "undefined" && typeof document.querySelector === "function") {
    const btn = document.querySelector(`[data-act="hero-compare-stance"][data-slot="${slot}"][data-index="${String(index).replace(/"/g, "\\\"")}"]`);
    if (btn && btn.focus) btn.focus();
  }
}

function openHeroCompare() {
  const sel = k84CompareEnsureSelection();
  const mode = k84CompareModeValue(heroCompare.mode);
  const level = k84CompareLevelValue(heroCompare.level);
  const html = `
    <button class="btn sm modal-close" data-close aria-label="Close hero comparison">×</button>
    <div class="k84-compare-modal">
      <div class="k84-compare-head">
        <div>
          <h2 class="k78-hero-name k84-compare-title">Hero comparison</h2>
          <div class="k78-main-meta">Base / Max / Level modes</div>
        </div>
        <div class="k84-compare-actions">
          <div class="k84-compare-mode" role="group" aria-label="Stat level" data-k84-compare-mode-group>${k84CompareModeButtonsHtml()}</div>
          <label class="k84-compare-level" data-k84-compare-level-wrap${mode === "level" ? "" : " hidden"}>Level<input class="input k84-level-input" type="number" min="1" max="80" step="1" value="${level}" data-k84-compare-level-input inputmode="numeric" aria-label="Comparison level"></label>
          <button type="button" class="btn sm ghost k84-compare-swap" data-act="hero-compare-swap" title="Swap Hero A and Hero B">Swap A/B</button>
        </div>
      </div>
      <div class="k84-compare-pickers">
        ${k84CompareComboHtml("a", sel.a ? sel.a.id : "")}
        ${k84CompareComboHtml("b", sel.b ? sel.b.id : "")}
      </div>
      <div class="k84-compare-note" data-k84-compare-note>${k84CompareNoteHtml()}</div>
      <div class="k84-compare-grid" data-k84-compare-grid>${k84CompareGridHtml()}</div>
      <div class="k84-compare-skills" data-k84-compare-skills>${k84CompareSkillsHtml()}</div>
      <div class="k78-source-note">Stats use local K84 tier/growth, promotion and awakening rows. Missing values mean no local row exists; they are not invented zeros. Hero portraits come from local assets.</div>
    </div>`;
  openModal(html, "modal-panel--hero-compare");
}

function syncHeroCompareInputs() {
  const sel = k84CompareEnsureSelection();
  document.querySelectorAll('[data-act="hero-compare-search"]').forEach((input) => {
    const slot = input.getAttribute("data-slot");
    const hero = slot === "a" ? sel.a : sel.b;
    if (hero && input.value !== hero.name) input.value = hero.name;
    const combo = k84CompareComboFrom(input);
    const list = k84CompareComboList(combo);
    if (!list) return;
    list.querySelectorAll(".k84-compare-option").forEach((opt) => {
      const on = String(opt.getAttribute("data-id")) === String(hero ? hero.id : "");
      opt.classList.toggle("selected", on);
      opt.setAttribute("aria-selected", on ? "true" : "false");
    });
  });
}

function refreshHeroCompareModal() {
  const panel = document.getElementById("modal-panel");
  if (!panel) return;
  const grid = panel.querySelector("[data-k84-compare-grid]");
  if (!grid) return;
  const mode = k84CompareModeValue(heroCompare.mode);
  const level = k84CompareLevelValue(heroCompare.level);
  grid.innerHTML = k84CompareGridHtml();
  const skills = panel.querySelector("[data-k84-compare-skills]");
  if (skills) skills.innerHTML = k84CompareSkillsHtml();
  const note = panel.querySelector("[data-k84-compare-note]");
  if (note) note.innerHTML = k84CompareNoteHtml();
  const levelWrap = panel.querySelector("[data-k84-compare-level-wrap]");
  if (levelWrap) levelWrap.hidden = mode !== "level";
  const levelInput = panel.querySelector("[data-k84-compare-level-input]");
  if (levelInput && String(levelInput.value) !== String(level)) levelInput.value = String(level);
  panel.querySelectorAll('[data-act="hero-compare-mode"]').forEach((btn) => {
    const on = btn.getAttribute("data-mode") === mode;
    btn.classList.toggle("active", on);
    btn.setAttribute("aria-pressed", on ? "true" : "false");
  });
  syncHeroCompareInputs();
}

function updateHeroCompareLevel(input) {
  if (!input) return;
  const level = k84CompareLevelValue(input.value);
  heroCompare.level = level;
  if (String(input.value) !== String(level)) input.value = String(level);
  const panel = document.getElementById("modal-panel");
  const grid = panel && panel.querySelector ? panel.querySelector("[data-k84-compare-grid]") : null;
  if (grid) grid.innerHTML = k84CompareGridHtml();
}

function setHeroCompareMode(mode) {
  heroCompare.mode = k84CompareModeValue(mode);
  heroCompare.level = k84CompareLevelValue(heroCompare.level);
  refreshHeroCompareModal();
}

function setHeroComparePick(slot, id) {
  if (slot !== "a" && slot !== "b") return;
  if (!k84CompareHeroById(id)) return;
  heroCompare[slot] = id;
  refreshHeroCompareModal();
}

function swapHeroCompare() {
  k84CompareEnsureSelection();
  const tmp = heroCompare.a;
  heroCompare.a = heroCompare.b;
  heroCompare.b = tmp;
  refreshHeroCompareModal();
}

function k85Data() {
  return DB.enhancement && DB.enhancement.ladders ? DB.enhancement : null;
}

function k85RateStep(proIndex, stepNo) {
  const data = k85Data();
  if (!data || !Number(proIndex)) return null;
  const rates = (data.pro_rates || {})[String(proIndex)];
  if (!rates || !Array.isArray(rates.steps)) return null;
  const row = rates.steps.find((r) => Array.isArray(r) && Number(r[0]) === Number(stepNo));
  if (!row) return null;
  return {
    step: row[0],
    successUnits: row[1], doubleUnits: row[2], tripleUnits: row[3], downUnits: row[4], doubleDownUnits: row[5],
    successPct: row[6], doublePct: row[7], triplePct: row[8], downPct: row[9], doubleDownPct: row[10],
  };
}

function k85PctText(pct) {
  const n = Number(pct);
  if (!Number.isFinite(n)) return "—";
  if (n > 0 && n < 0.005) return "<0.01%";
  if (n < 0 && n > -0.005) return ">-0.01%";
  return `${Number(n.toFixed(2))}%`;
}

function k85PctHtml(pct) {
  return esc(k85PctText(pct));
}

const K85_STONE_MODES = [
  { key: "shiny", label: "Shiny", bonus: 1 },
  { key: "mysterious", label: "Mysterious", bonus: 2 },
  { key: "blessed", label: "Blessed", bonus: 3 },
];

function k85Stone(key) {
  return K85_STONE_MODES.find((s) => s.key === key) || K85_STONE_MODES[0];
}

function k85VisSteps(priceIndex) {
  const data = k85Data();
  const row = data && priceIndex ? (data.price_tables || {})[String(priceIndex)] : null;
  return row && Array.isArray(row.vis_steps) && row.vis_steps.length >= 15
    ? row.vis_steps.map(Number)
    : null;
}

function k85VisStepPrice(priceIndex, stepNo) {
  const steps = k85VisSteps(priceIndex);
  const n = Number(stepNo);
  if (!steps || !Number.isFinite(n) || n < 1 || n > 15) return null;
  const value = Number(steps[n - 1]);
  return Number.isFinite(value) ? value : null;
}

function k85VisRangeText(priceIndex) {
  const steps = k85VisSteps(priceIndex);
  if (!steps) return "—";
  return `${fmtGrouped(steps[0])} → ${fmtGrouped(steps[steps.length - 1])} VIS`;
}

function k85NumText(value, digits = 2) {
  const n = Number(value);
  if (!Number.isFinite(n)) return "—";
  return n.toLocaleString("en-US", { maximumFractionDigits: digits, minimumFractionDigits: 0 });
}

function k85AttemptOutcomes(rate, stoneKey) {
  if (!rate) return null;
  const success = Math.max(0, Math.min(1, Number(rate.successPct) / 100));
  const doubleShare = Math.max(0, Math.min(1, Number(rate.doublePct) / 100));
  const tripleShare = Math.max(0, Math.min(1, Number(rate.triplePct) / 100));
  const stone = k85Stone(stoneKey);
  let plus3 = 0;
  let plus2 = 0;
  if (stone.bonus >= 3) plus3 = success * tripleShare;
  if (stone.bonus >= 2) plus2 = success * doubleShare;
  const plus1 = Math.max(0, success - plus2 - plus3);
  const destroy = Math.max(0, 1 - plus1 - plus2 - plus3);
  const round6 = (v) => Math.round(v * 1e6) / 1e6;
  return {
    stone: stone.key,
    successPct: round6(success * 100),
    plus1Pct: round6(plus1 * 100),
    plus2Pct: round6(plus2 * 100),
    plus3Pct: round6(plus3 * 100),
    destroyPct: round6(destroy * 100),
  };
}

function k85RateSummaryHtml(rate) {
  if (!rate) return "";
  const shiny = k85AttemptOutcomes(rate, "shiny");
  const mysterious = k85AttemptOutcomes(rate, "mysterious");
  const blessed = k85AttemptOutcomes(rate, "blessed");
  const destroyCls = shiny.destroyPct > 0 ? "k85-rate--down" : "k85-rate--safe";
  const parts = [
    `<span class="k85-rate k85-rate--success" title="REIN_PRO ${fmtGrouped(rate.successUnits)} rate units">Success <b>${k85PctHtml(rate.successPct)}</b></span>`,
    `<span class="k85-rate k85-rate--shiny" title="Shiny stone: success adds +1 level">Shiny +1 <b>${k85PctHtml(shiny.plus1Pct)}</b></span>`,
    `<span class="k85-rate k85-rate--mysterious" title="Mysterious stone: REIN_DOUBLE_PRO ${fmtGrouped(rate.doubleUnits)} units is the share of success that adds +2; the rest of success adds +1">Mysterious +2 <b>${k85PctHtml(mysterious.plus2Pct)}</b> · +1 <b>${k85PctHtml(mysterious.plus1Pct)}</b></span>`,
    `<span class="k85-rate k85-rate--blessed" title="Blessed stone: REIN_TRIPLE_PRO ${fmtGrouped(rate.tripleUnits)} units is the share of success that adds +3, REIN_DOUBLE_PRO adds +2, and the rest adds +1">Blessed +3 <b>${k85PctHtml(blessed.plus3Pct)}</b> · +2 <b>${k85PctHtml(blessed.plus2Pct)}</b> · +1 <b>${k85PctHtml(blessed.plus1Pct)}</b></span>`,
    `<span class="k85-rate ${destroyCls}" title="Failure = 100% - REIN_PRO. The raw REIN_DOWN_PRO / REIN_DOUBLE_DOWN_PRO columns are not used as destroy rates.">Destroy <b>${k85PctHtml(shiny.destroyPct)}</b></span>`,
  ];
  return `<div class="k85-rates">${parts.join("")}</div>`;
}

function k85StepCardHtml(step, proIndex, priceIndex) {
  if (!step) return "";
  const main = step.main || {};
  const mainText = main.resolved
    ? `${esc(main.label || main.enum || "Stat")} <b>+${fmtGrouped(main.value)}</b>`
    : `Main ability <code>${esc(main.enum || main.index)}</code> unresolved`;
  const bonusHtml = (step.bonuses || []).map((b) => b.resolved
    ? `<span class="k85-bonus k85-bonus--${esc(String(b.type_name || "fix").toLowerCase())}">${esc(b.type_name || "")}: ${esc(b.label || b.enum || "Stat")} <b>${Number(b.value) >= 0 ? "+" : ""}${fmtGrouped(b.value)}</b></span>`
    : `<span class="k85-bonus k85-bonus--unresolved">${esc(b.type_name || "Ability")}: <code>${esc(b.index)}</code> unresolved</span>`
  ).join("");
  const outputsHtml = (step.outputs || []).map((o) => {
    const name = o.name_found && o.name ? o.name : `Item ${o.item_id} (no local name)`;
    const count = Number(o.min) === Number(o.max)
      ? `×${fmtGrouped(o.min)}`
      : `×${fmtGrouped(o.min)}–${fmtGrouped(o.max)}`;
    return `<span class="k85-output">${esc(name)} <b>${count}</b></span>`;
  }).join("");
  const rate = k85RateStep(proIndex, step.step);
  const outcomes = rate ? k85AttemptOutcomes(rate, "shiny") : null;
  let safetyHtml = "";
  if (outcomes) {
    safetyHtml = outcomes.destroyPct > 0
      ? `<div class="k85-step-risk">Failure destroys the item (${k85PctHtml(outcomes.destroyPct)}).</div>`
      : '<div class="k85-step-safe">Guaranteed success on this step.</div>';
  }
  const vis = priceIndex ? k85VisStepPrice(priceIndex, step.step) : null;
  const costHtml = vis != null
    ? `<div class="k85-step-cost">Cost: <b>${fmtGrouped(vis)} VIS</b> + 1 stone</div>`
    : (priceIndex ? `<div class="k85-step-cost k85-muted">VIS step price not found for price index ${esc(priceIndex)}.</div>` : "");
  return `<div class="k85-step-card">
      <div class="k85-step-head"><span class="k85-step-no">+${esc(step.step)}</span>${bonusHtml ? `<span class="k85-step-bonus">${bonusHtml}</span>` : ""}</div>
      <div class="k85-step-main">${mainText}</div>
      ${outputsHtml ? `<div class="k85-step-outputs">${outputsHtml}</div>` : '<div class="k85-step-outputs k85-muted">No step item row</div>'}
      ${rate ? k85RateSummaryHtml(rate) : ""}
      ${costHtml}
      ${safetyHtml}
    </div>`;
}

function k85BasePanelHtml(ladder) {
  const label = ladder && (ladder.main_label || ladder.main_enum) ? esc(ladder.main_label || ladder.main_enum) : "Main stat";
  return `<div class="k85-step-card k85-step-card--base">
      <div class="k85-step-head"><span class="k85-step-no">Base</span><span class="badge">No enhancement</span></div>
      <div class="k85-step-main">Base item · ${label} gain starts at +1.</div>
      <div class="k85-step-outputs k85-muted">Move the slider from +1 to +15 to see stat gains, step items and rates.</div>
    </div>`;
}

function k85StepPanelHtml(ladder, proIndex, stepNo, priceIndex) {
  if (!ladder || !Array.isArray(ladder.steps) || !ladder.steps.length) return "";
  const n = Number(stepNo);
  if (!n || n <= 0) return k85BasePanelHtml(ladder);
  const row = ladder.steps.find((s) => Number(s.step) === n) || ladder.steps[n - 1];
  return row ? k85StepCardHtml(row, proIndex, priceIndex) : k85BasePanelHtml(ladder);
}

function k85LadderPriceIndex(ladder) {
  const direct = (ladder && Array.isArray(ladder.price_indexes)) ? ladder.price_indexes : [];
  const prices = direct.length
    ? direct
    : [...new Set((ladder && ladder.attached_items || []).map((a) => Number(a.price_index) || 0).filter(Boolean))];
  return prices.length === 1 ? Number(prices[0]) : 0;
}

function k85SafeUpTo(proIndex, maxStep) {
  const max = Math.max(0, Math.floor(Number(maxStep) || 0));
  if (!Number(proIndex)) return Math.min(5, max);
  const data = k85Data();
  const rates = data ? (data.pro_rates || {})[String(proIndex)] : null;
  if (!rates || !Array.isArray(rates.steps)) return Math.min(5, max);
  let safe = 0;
  for (let n = 1; n <= max; n++) {
    const rate = k85RateStep(proIndex, n);
    if (!rate || Number(rate.successPct) < 100) break;
    safe = n;
  }
  return safe;
}

function k85SliderHtml(ladder, proIndex, selectedStep, priceIndex) {
  if (!ladder || !Array.isArray(ladder.steps) || !ladder.steps.length) return "";
  const maxStep = ladder.steps.reduce((m, s) => Math.max(m, Number(s.step) || 0), 0);
  const raw = selectedStep === null || selectedStep === undefined ? 1 : Number(selectedStep);
  const initial = Number.isFinite(raw) ? Math.min(maxStep, Math.max(0, raw)) : 1;
  const initialText = initial <= 0 ? "Base" : `+${initial}`;
  const safeLimit = Math.min(5, maxStep);
  const ladderRates = Array.isArray(ladder.pro_indexes) ? ladder.pro_indexes : [];
  const rateSetKnown = Boolean(proIndex && k85RateStep(proIndex, 1));
  const safeUntil = k85SafeUpTo(proIndex, maxStep);
  const allSafe = rateSetKnown && safeUntil >= maxStep;
  let safeScaleText;
  let safeNote;
  if (!proIndex) {
    if (ladderRates.length > 1) {
      safeScaleText = "Item-specific rates";
      safeNote = `Rate set depends on the item (rate sets ${ladderRates.join(" / ")}). Open an item to see its exact rates and failure chance.`;
    } else {
      safeScaleText = `+1 to +${safeLimit} guaranteed`;
      safeNote = `No rate set is linked to this ladder. Standard rule: +1 to +${safeLimit} are guaranteed; at +${safeLimit + 1} and above, a failed attempt destroys the item.`;
    }
  } else if (allSafe) {
    safeScaleText = "100% success all steps";
    safeNote = `All ${maxStep} enhancement steps in rate set ${proIndex} have 100% success. There is no failure or destroy chance in this rate set.`;
  } else if (safeUntil >= safeLimit) {
    safeScaleText = `+1 to +${safeLimit} guaranteed`;
    safeNote = `Enhancement is guaranteed up to +${safeLimit}. At +${safeLimit + 1} and above, a failed attempt destroys the item.`;
  } else if (safeUntil > 0) {
    safeScaleText = `+1 to +${safeUntil} guaranteed`;
    safeNote = `This rate set has a failure chance from +${safeUntil + 1}. A failed attempt destroys the item at any step.`;
  } else {
    safeScaleText = "Failure from +1";
    safeNote = `Local rate set ${proIndex} has a failure chance from +1. This differs from the general +1 to +5 guaranteed rule. A failed attempt destroys the item at any step.`;
  }
  const price = Number(priceIndex) || 0;
  const ladderPrices = Array.isArray(ladder.price_indexes) ? ladder.price_indexes : [];
  const priceNote = !price && ladderPrices.length > 1
    ? `VIS price depends on the item (price indexes ${ladderPrices.join(" / ")}). Open an item for its exact step cost.`
    : "";
  return `<div class="k85-slider" data-k85-slider data-rein="${esc(ladder.index)}" data-rate="${esc(proIndex || 0)}" data-price="${esc(price)}">
    <div class="k85-slider-head">
      <span class="k85-slider-label">Enhancement level</span>
      <b class="k85-slider-value" data-k85-value>${esc(initialText)}</b>
    </div>
    <input class="k85-range" type="range" min="0" max="${esc(maxStep)}" step="1" value="${esc(initial)}" data-act="k85-slider" aria-label="Enhancement level from base to +${esc(maxStep)}" aria-valuetext="${esc(initialText)}">
    <div class="k85-range-scale" aria-hidden="true"><span>Base</span><span>${esc(safeScaleText)}</span><span>+${esc(maxStep)}</span></div>
    <div class="k85-step-panel" data-k85-panel>${k85StepPanelHtml(ladder, proIndex, initial, price)}</div>
    <div class="k85-slider-note">${esc(safeNote)}</div>
    ${priceNote ? `<div class="k85-slider-note">${esc(priceNote)}</div>` : ""}
  </div>`;
}

function toggleK85Ladder(act) {
  const card = act && act.closest ? act.closest(".k85-ladder-card") : null;
  if (!card) return;
  const box = card.querySelector(".k85-ladder-steps");
  if (!box) return;
  const open = box.hidden;
  if (open && !box.innerHTML.trim()) {
    const data = k85Data();
    const ladder = data ? (data.ladders || {})[String(act.getAttribute("data-rein"))] : null;
    box.innerHTML = k85SliderHtml(ladder, Number(act.getAttribute("data-rate")) || 0, 1, k85LadderPriceIndex(ladder));
  }
  box.hidden = !open;
  act.setAttribute("aria-expanded", String(open));
  act.textContent = open ? "Hide +1 to +15 steps" : "Show +1 to +15 steps";
}

function k85LadderCard(ladder) {
  const proIndexes = ladder.pro_indexes || [];
  const ratePro = proIndexes.length === 1 ? proIndexes[0] : 0;
  const attached = ladder.attached_items || [];
  const previewItems = attached.slice(0, 5).filter((a) => a.name);
  const more = attached.length - previewItems.length;
  const gearChipsHtml = previewItems.map((a) => {
    const label = esc(a.name);
    return a.item_id != null && byId.item.has(Number(a.item_id))
      ? `<button type="button" class="k85-gear-chip k85-gear-link" data-act="item" data-id="${esc(a.item_id)}" title="Open ${label} item details">${label}</button>`
      : `<span class="k85-gear-chip">${label}</span>`;
  }).join("");
  const mainValues = ladder.main_values || [];
  const firstMain = mainValues.length ? mainValues[0] : null;
  const lastMain = mainValues.length ? mainValues[mainValues.length - 1] : null;
  const mainLabel = ladder.main_label || ladder.main_enum || (firstMain == null ? "Unresolved main stat" : "Main stat");
  const step1 = (ladder.steps || [])[0] || {};
  const mats = (step1.outputs || []).map((o) => (o.name_found && o.name ? o.name : `Item ${o.item_id}`)).join(" · ");
  const rateNote = proIndexes.length > 1
    ? `<div class="k85-rate-note">Rate set depends on the item: ${esc(proIndexes.join(" / "))}. Open an item to see its exact rates.</div>`
    : (!proIndexes.length ? '<div class="k85-rate-note">No enhancement rate set is linked to this ladder from K82 rows.</div>' : `<div class="k85-rate-note">Rate set ${esc(proIndexes[0])}.</div>`);
  return `<article class="card k85-ladder-card" data-k85-ladder="${esc(ladder.index)}">
    <div class="k85-card-head">
      <div class="card-name k85-card-title">${esc(mainLabel)} <span class="k85-title-plus">+1 to +15</span></div>
      <span class="badge k85-index-badge">Ladder ${esc(ladder.index)}</span>
    </div>
    <div class="card-tags">
      <span class="badge">${step1.main && step1.main.resolved ? esc(step1.main.enum || "main") : "main unresolved"}</span>
      <span class="badge">${attached.length ? `${attached.length} linked gear item${attached.length === 1 ? "" : "s"}` : "No linked K82 gear row"}</span>
      ${proIndexes.length ? `<span class="badge k85-rate-badge">Rate set${proIndexes.length === 1 ? " " + esc(proIndexes[0]) : "s " + esc(proIndexes.join(" / "))}</span>` : '<span class="badge k85-warn-badge">No rate set</span>'}
    </div>
    <div class="k85-ladder-summary">
      <div class="k85-summary-row"><span>Main stat gain</span><b>${firstMain == null ? "—" : `+${fmtGrouped(firstMain)} → +${fmtGrouped(lastMain)}`}</b></div>
      <div class="k85-summary-row"><span>Step 1 materials</span><b>${esc(mats || "None")}</b></div>
    </div>
    <div class="k85-gear-preview">${previewItems.length ? gearChipsHtml + (more > 0 ? `<span class="k85-gear-more">+${more} more</span>` : "") : '<span class="k85-muted">No equipment row in K82 references this ladder.</span>'}</div>
    ${rateNote}
    <div class="k85-ladder-steps" data-steps-for="${esc(ladder.index)}" hidden></div>
    <div class="k85-card-actions">
      <button type="button" class="btn sm k85-steps-btn" data-act="toggle-ladder" data-rein="${esc(ladder.index)}" data-rate="${esc(ratePro)}" aria-expanded="false">Show +1 to +15 steps</button>
    </div>
  </article>`;
}

function k85UpgradeCard(up) {
  const base = up.base || {};
  const result = up.result || {};
  const baseName = base.name_found && base.name ? base.name : `Item ${base.id != null ? base.id : "?"} (no local name)`;
  const resultName = result.name_found && result.name ? result.name : `Item ${result.id != null ? result.id : "?"} (no local name)`;
  const materials = (up.materials || []).map((m) => {
    const names = (m.items || []).map((i) => (i.name_found && i.name ? i.name : `Item ${i.id} (no local name)`)).join(" / ");
    const req = m.requirement ? ` <span class="k85-req">(${esc(m.requirement.text || m.requirement.enum || "Requirement")})</span>` : "";
    return `<div class="k85-material-row"><span class="k85-mat-slot">Slot ${esc(m.slot)}</span><span>${esc(names || "—")} <b>×${fmtGrouped(m.count)}</b>${req}</span></div>`;
  }).join("");
  const flags = up.flags || {};
  const reqText = up.requirement ? (up.requirement.text || `${up.requirement.enum} ${up.requirement.value}`) : "—";
  const baseLinked = base.id != null && byId.item.has(Number(base.id));
  const resultLinked = result.id != null && byId.item.has(Number(result.id));
  const baseNameHtml = baseLinked ? `<button type="button" class="k85-linklike" data-act="item" data-id="${esc(base.id)}">${esc(baseName)}</button>` : esc(baseName);
  const resultNameHtml = resultLinked ? `<button type="button" class="k85-linklike" data-act="item" data-id="${esc(result.id)}">${esc(resultName)}</button>` : esc(resultName);
  return `<article class="card k85-upgrade-card">
    <div class="k85-card-head">
      <div class="card-name k85-card-title">${baseNameHtml} <span class="k85-upgrade-arrow">→</span> ${resultNameHtml}</div>
      <span class="badge k85-upgrade-badge" title="cUpgradeTable artifact upgrade recipe; this is not a regular equipment enhancement step">Artifact upgrade</span>
    </div>
    <div class="card-tags">
      <span class="badge k85-index-badge">Recipe ${esc(up.index)}</span>
      <span class="badge">${esc(up.requirement && up.requirement.enum ? up.requirement.enum : "Requirement")}${up.requirement && up.requirement.value != null ? " " + esc(up.requirement.value) : ""}</span>
      <span class="badge">${fmtGrouped(up.price ? up.price.value : 0)} ${esc(up.price ? up.price.enum : "")}</span>
    </div>
    <div class="k85-upgrade-flow">
      <div class="k85-flow-line"><span class="k85-flow-label">Base item</span><span>${baseNameHtml} <code class="k85-item-id">${esc(base.id)}</code></span></div>
      <div class="k85-flow-line"><span class="k85-flow-label">Requirement</span><span>${esc(reqText)}</span></div>
      <div class="k85-flow-line"><span class="k85-flow-label">Result</span><span>${resultNameHtml} <code class="k85-item-id">${esc(result.id)}</code></span></div>
      <div class="k85-flow-line"><span class="k85-flow-label">Cost</span><span>${fmtGrouped(up.price ? up.price.value : 0)} ${esc(up.price ? up.price.enum : "")}</span></div>
    </div>
    <div class="k85-materials"><div class="k85-subhead">Materials</div>${materials || '<div class="k85-muted">No material rows.</div>'}</div>
    <details class="k85-raw-details"><summary>Data note</summary>
      <div class="k85-raw-grid">
        <span>UPGRADE_INDEX <b>${esc(up.index)}</b></span>
        <span>RESULT_INDEX <b>${esc(result.id)}</b></span>
        <span>RESULT_REIN_VALUE <b>${esc(up.result_rein)}</b></span>
        <span>CHECK_RESULT_ENCHANT <b>${flags.check_result_enchant ? "true" : "false"}</b></span>
        <span>CHECK_RESULT_REOPTION <b>${flags.check_result_reoption ? "true" : "false"}</b></span>
        <span>CHECK_RESULT_EXCLUSIVE_REOPTION <b>${flags.check_result_exclusive_reoption ? "true" : "false"}</b></span>
      </div>
      <p class="k85-note">cUpgradeTable artifact upgrade recipe. The base item must be at reinforcement +15. This is not a regular gear enhancement step.</p>
    </details>
  </article>`;
}

function itemEnhancementSectionHtml(itemId, itemType) {
  const data = k85Data();
  const gear = itemType === "Equipment";
  if (!data) {
    if (!gear) return "";
    return `<div class="section-title">Enhancement</div><div class="k85-missing-note">K85 enhancement export is not loaded; run the K85 pipeline builders to show enhancement steps for gear.</div>`;
  }
  const link = (data.item_to_ladder || {})[String(itemId)];
  const ladder = link ? (data.ladders || {})[String(link.rein_index)] : null;
  if (!link || !ladder) {
    if (!gear) return "";
    return `<div class="section-title">Enhancement</div><div class="k85-missing-note">No cReinTable enhancement ladder is linked to this item (K82 rein_index is 0 or no row exists).</div>`;
  }
  const proIndex = Number(link.pro_index) || 0;
  const priceIndex = Number(link.price_index) || 0;
  const mainLabel = ladder.main_label || ladder.main_enum || "Main stat";
  const values = ladder.main_values || [];
  const rateSets = ladder.pro_indexes || [];
  return `<div class="k85-section-head">
      <div class="section-title">Enhancement (+1 to +15)</div>
      <button type="button" class="btn sm ghost k85-all-ladders-btn" data-act="goto-enhance" data-tab="ladders">All ladders →</button>
    </div>
    <div class="k85-item-summary">
      <div class="k85-item-summary-card"><span>Main stat</span><b>${esc(mainLabel)} ${values.length ? `+${fmtGrouped(values[0])} → +${fmtGrouped(values[values.length - 1])}` : "—"}</b></div>
      <div class="k85-item-summary-card"><span>Ladder</span><b>${esc(ladder.index)} · 15 steps</b></div>
      <div class="k85-item-summary-card"><span>Rate set</span><b>${esc(proIndex || "—")}${rateSets.length > 1 ? " (item-specific)" : ""}</b></div>
      <div class="k85-item-summary-card"><span>VIS per step</span><b>${priceIndex ? esc(k85VisRangeText(priceIndex)) : "Not linked"}</b></div>
    </div>
    <div class="k85-item-note">Values are raw cReinAbilityTable numbers. REIN_PRO is success; failure (100% - success) destroys the item. One selected stone and the step VIS price are counted per attempt. <button type="button" class="k85-linklike" data-act="goto-enhance">Browse all ladders and exclusive options</button>.</div>
    ${k85SliderHtml(ladder, proIndex, 1, priceIndex)}
    ${itemExclusiveSectionHtml(itemId)}
    <div class="k85-note">Artifact upgrade recipes from cUpgradeTable are listed separately in the Enhancement view; they are not regular equipment enhancement steps.</div>`;
}

function k85ExclusiveNoteText() {
  return "Fixed options are the CHECK_FIX_ABILITY=1 rows for this gear select. Random pools show the stored sub-select weights. Only options linked to a select pool are listed (394 of 399 option rows; 5 unreferenced rows are not shown). The tables do not state whether a fixed option uses an option slot; no slot total is calculated. An item cannot hold duplicate options.";
}

function k85ExclusiveValues(ladderIndex) {
  const data = k85Data();
  const values = data && (data.exclusive_ladders || {})[String(ladderIndex)];
  return Array.isArray(values) && values.length ? values.map(Number) : null;
}

function k85ExclusiveRangeText(opt) {
  const values = k85ExclusiveValues(opt.ladder_index);
  if (!values) return "No value ladder";
  return `${fmtGrouped(values[0])} → ${fmtGrouped(values[values.length - 1])}`;
}

function k85ExclusiveTitle(opt) {
  const values = k85ExclusiveValues(opt.ladder_index);
  return `Option ${opt.index} · ${opt.type_name} · Ladder ${opt.ladder_index}${values ? ` · steps 0-15: ${values.join(", ")}` : ""}`;
}

function k85ExclusiveFixedHtml(opt) {
  return `<span class="k85-excl-fixed-chip" title="${esc(k85ExclusiveTitle(opt))}"><span class="k85-excl-fixed-tag">Fixed</span>${esc(opt.label)} <span class="k85-excl-type">${esc(opt.type_name)}</span> <b>${esc(k85ExclusiveRangeText(opt))}</b></span>`;
}

function k85ExclusiveRowHtml(opt) {
  return `<div class="k85-excl-row" title="${esc(k85ExclusiveTitle(opt))}"><span class="k85-excl-pct">${k85PctHtml(opt.pro_pct)}</span><span class="k85-excl-name">${esc(opt.label)} <span class="k85-excl-type">${esc(opt.type_name)}</span></span><span class="k85-excl-range">${esc(k85ExclusiveRangeText(opt))}</span></div>`;
}

function k85ExclusiveGroupHtml(group, select) {
  const fixed = group.fixed_options || [];
  const rand = group.random_pool || [];
  const head = `<div class="k85-excl-group-head"><b>Group ${esc(group.group)}</b><span>${k85PctHtml(group.pro_pct)} group weight</span></div>`;
  const fixedHtml = fixed.length
    ? `<div class="k85-excl-fixed">${fixed.map(k85ExclusiveFixedHtml).join("")}</div>`
    : '<div class="k85-excl-nofixed">No fixed option in this group.</div>';
  const randomHtml = rand.length
    ? `<details class="k85-excl-random"><summary>Random pool · ${rand.length} option${rand.length === 1 ? "" : "s"}${group.random_pro_total === 1000000 ? " · weights sum to 100%" : ""}</summary><div class="k85-excl-pool">${rand.map(k85ExclusiveRowHtml).join("")}</div></details>`
    : "";
  return `<div class="k85-excl-group">${head}${fixedHtml}${randomHtml}</div>`;
}

function k85ExclusiveGroupsHtml(select) {
  return (select.groups || []).map((g) => k85ExclusiveGroupHtml(g, select)).join("");
}

function k85ExclusiveSelectDetailsHtml(select) {
  const gear = select.gear || [];
  const gearHtml = gear.map((g) => {
    const name = g.name || `Item ${g.item_id}`;
    const linked = byId.item && byId.item.has(Number(g.item_id));
    const tag = linked
      ? `<button type="button" class="k85-linklike" data-act="item" data-id="${esc(g.item_id)}">${esc(name)}</button>`
      : `<span>${esc(name)}</span>`;
    return `<span class="k85-excl-gear-item">${tag} <span class="k85-excl-slots">K82 option slots: ${esc(g.exclusive_option_count)}</span></span>`;
  }).join("");
  const summary = `<summary><b>Select ${esc(select.select_index)}</b><span class="k85-excl-summary-gear">${esc(gear.map((g) => g.name || `Item ${g.item_id}`).join(" · "))}</span><span class="badge">${gear.length} gear row${gear.length === 1 ? "" : "s"}</span></summary>`;
  return `<details class="k85-excl-select">${summary}<div class="k85-excl-body"><div class="k85-excl-gear">${gearHtml}</div><div class="k85-excl-groups">${k85ExclusiveGroupsHtml(select)}</div></div></details>`;
}

function k85ExclusiveOptionsPanelHtml() {
  const data = k85Data();
  if (!data || !data.exclusive_selects) return "";
  const selects = Object.values(data.exclusive_selects).sort((a, b) => Number(a.select_index) - Number(b.select_index));
  if (!selects.length) return "";
  const gearCount = Object.keys(data.exclusive_gear || {}).length;
  return `<div class="k85-group-head k85-excl-head"><div><h3>Exclusive options</h3><p class="muted">Fixed options and random pools by gear select from local tables. Open a select to see its fixed picks, pool weights and value ranges.</p></div><span class="badge">${selects.length} selects · ${gearCount} gear rows</span></div>
    <section class="card k85-excl-panel" aria-label="Exclusive options">
      <div class="k85-excl-note">${esc(k85ExclusiveNoteText())}</div>
      ${selects.map(k85ExclusiveSelectDetailsHtml).join("")}
    </section>`;
}

function itemExclusiveSectionHtml(itemId) {
  const data = k85Data();
  if (!data) return "";
  const gear = (data.exclusive_gear || {})[String(itemId)];
  if (!gear || !gear.select_index) return "";
  const select = (data.exclusive_selects || {})[String(gear.select_index)];
  if (!select) return "";
  return `<div class="k85-section-head"><div class="section-title">Exclusive options</div><button type="button" class="btn sm ghost k85-all-ladders-btn" data-act="goto-enhance" data-tab="exclusive">All exclusive options →</button></div>
    <div class="k85-item-note">Gear select ${esc(gear.select_index)} · K82 option slots ${esc(gear.exclusive_option_count)}.</div>
    <div class="k85-excl-note">${esc(k85ExclusiveNoteText())}</div>
    <div class="k85-excl-groups">${k85ExclusiveGroupsHtml(select)}</div>`;
}

function enhanceEntries() {
  const data = k85Data();
  if (!data) return [];
  const out = [];
  for (const key of Object.keys(data.ladders || {})) {
    const ladder = data.ladders[key];
    out.push({ kind: "ladder", key: "ladder:" + key, index: ladder.index, ladder });
  }
  for (const up of data.upgrades || []) {
    out.push({ kind: "upgrade", key: "upgrade:" + up.index, index: up.index, upgrade: up });
  }
  return out;
}

function enhanceSearchText(entry) {
  if (entry.kind === "ladder") {
    const l = entry.ladder || {};
    return [l.index, l.main_label, l.main_enum, ...(l.main_values || []),
      ...(l.attached_items || []).flatMap((a) => [a.item_id, a.name, a.pro_index]),
      ...(l.steps || []).flatMap((s) => [s.main && s.main.label, s.main && s.main.enum,
        ...(s.bonuses || []).flatMap((b) => [b.label, b.enum, b.type_name, b.index]),
        ...(s.outputs || []).flatMap((o) => [o.item_id, o.name])])]
      .filter((v) => v != null && v !== "").join(" ").toLowerCase();
  }
  const u = entry.upgrade || {};
  return [u.index, u.family, u.category, u.base && u.base.id, u.base && u.base.name,
    u.result && u.result.id, u.result && u.result.name, u.requirement && u.requirement.enum,
    u.price && u.price.enum,
    ...(u.materials || []).flatMap((m) => [m.slot, m.count, ...(m.items || []).flatMap((i) => [i.id, i.name])])]
    .filter((v) => v != null && v !== "").join(" ").toLowerCase();
}

function enhanceEntryCard(entry) {
  return entry.kind === "ladder" ? k85LadderCard(entry.ladder) : k85UpgradeCard(entry.upgrade);
}

const K85_ENHANCE_TAB_LABELS = {
  ladders: "Enhancement ladders",
  exclusive: "Exclusive options",
  upgrades: "Upgrade recipes",
};
const K85_ENHANCE_TABS = Object.keys(K85_ENHANCE_TAB_LABELS);

function k85EnhanceTabsHtml(activeTab) {
  return `<div class="k85-tabs" role="group" aria-label="Enhancement sections">${K85_ENHANCE_TABS.map((key) => `<button type="button" class="k85-tab${activeTab === key ? " is-active" : ""}" data-act="k85-tab" data-tab="${key}" aria-pressed="${activeTab === key ? "true" : "false"}">${K85_ENHANCE_TAB_LABELS[key]}</button>`).join("")}</div>`;
}

function enhanceGridHtml(list) {
  const ladders = list.filter((e) => e.kind === "ladder");
  const upgrades = list.filter((e) => e.kind === "upgrade");
  const activeTab = K85_ENHANCE_TABS.includes(k85EnhanceTab) ? k85EnhanceTab : "ladders";
  const missingMsg = '<div class="k85-calc-empty">K85 enhancement export is not loaded. Run the K85 pipeline builders.</div>';
  const exclHtml = k85Data() ? k85ExclusiveOptionsPanelHtml() : missingMsg;
  const ladderParts = [];
  if (ladders.length) {
    ladderParts.push(`<div class="k85-group-head"><div><h3>Enhancement ladders (+1 to +15)</h3><p class="muted">cReinTable main stat gain, bonus abilities, output materials and rate rows from local PatchTable data.</p></div><span class="badge">${ladders.length} ladder${ladders.length === 1 ? "" : "s"}</span></div>`);
    ladderParts.push(...ladders.map(enhanceEntryCard));
  } else {
    ladderParts.push('<div class="k85-panel-empty">No enhancement ladders match the current search or filters.</div>');
  }
  const upgradeParts = [];
  if (upgrades.length) {
    upgradeParts.push(`<div class="k85-group-head"><div><h3>Artifact upgrade recipes</h3><p class="muted">cUpgradeTable rows: base artifact at +15 + materials + currency → result item. Not regular gear enhancement steps.</p></div><span class="badge">${upgrades.length} recipe${upgrades.length === 1 ? "" : "s"}</span></div>`);
    upgradeParts.push(...upgrades.map(enhanceEntryCard));
  } else {
    upgradeParts.push('<div class="k85-panel-empty">No artifact upgrade recipes match the current search or filters.</div>');
  }
  const panel = (key, label, html) => `<section class="k85-tab-panel" data-k85-tab-panel="${key}" aria-label="${label}"${activeTab === key ? "" : " hidden"}>${html}</section>`;
  return `${k85EnhanceTabsHtml(activeTab)}
    ${panel("ladders", "Enhancement ladders", ladderParts.join(""))}
    ${panel("exclusive", "Exclusive options", exclHtml)}
    ${panel("upgrades", "Upgrade recipes", upgradeParts.join(""))}`;
}

function setK85EnhanceTab(tab) {
  if (!K85_ENHANCE_TABS.includes(tab)) return false;
  k85EnhanceTab = tab;
  if (typeof document === "undefined" || !document.querySelectorAll) return true;
  document.querySelectorAll("[data-act='k85-tab']").forEach((btn) => {
    const on = btn.getAttribute("data-tab") === tab;
    if (btn.classList) btn.classList.toggle("is-active", on);
    btn.setAttribute("aria-pressed", on ? "true" : "false");
  });
  document.querySelectorAll("[data-k85-tab-panel]").forEach((section) => {
    section.hidden = section.getAttribute("data-k85-tab-panel") !== tab;
  });
  return true;
}

/* ---------------- K83 monster profiles + item descriptions ---------------- */
function monsterProfileFor(id) {
  const data = DB.monsterProfiles;
  if (!data || !data.profiles) return null;
  return data.profiles[String(id)] || null;
}

function itemProfileFor(id) {
  const data = DB.monsterProfiles;
  if (!data || !data.items) return null;
  return data.items[String(id)] || null;
}

function k83Number(value) {
  if (value === null || value === undefined) return "—";
  const n = Number(value);
  if (!Number.isFinite(n)) return esc(value);
  if (Number.isInteger(n)) return String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  return String(Number(n.toFixed(3)));
}

function monsterAggroBadgeHtml(profile) {
  const behaviour = (profile && profile.behaviour) || {};
  const tag = behaviour.aggressive_tag;
  const title = `Local AI table value: cAICommonTable.AGGRESSIVE_TYPE=${behaviour.aggressive_type == null ? "?" : behaviour.aggressive_type} via AI_COMMON_INDEX ${behaviour.ai_common_index == null ? "?" : behaviour.ai_common_index}. This is a local table flag, not a verified in-game aggression label.`;
  if (tag === "aggressive") {
    return `<span class="badge aggro-badge aggro-badge--aggressive" title="${esc(title)}">Aggressive · AI flag</span>`;
  }
  if (tag === "non_aggressive") {
    return `<span class="badge aggro-badge aggro-badge--nonaggressive" title="${esc(title)}">Non-aggressive · AI flag</span>`;
  }
  return `<span class="badge aggro-badge aggro-badge--unknown" title="${esc(title)}">Behaviour unknown</span>`;
}

function monsterDescriptionHtml(profile) {
  if (profile && profile.description) {
    return `<div class="m-desc">${esc(profile.description).replace(/\n/g, "<br>")}</div>`;
  }
  const note = (profile && profile.description_note) || "";
  return `<div class="m-desc m-desc--missing">No description is available for this monster.</div>${note ? `<details class="profile-source"><summary>Data note</summary>${esc(note)}</details>` : ""}`;
}

function monsterProfileCardHtml(id, m) {
  const p = monsterProfileFor(id);
  const active = DB.monsterProfiles;
  if (!p) {
    const level = m && m.level != null ? esc(m.level) : "—";
    const grade = m && m.grade ? esc(m.grade) : "—";
    const note = active
      ? "No profile data is available for this monster. Stats and description are unavailable."
      : "Monster profile export is not loaded. Stats and description are unavailable.";
    return `<div class="m-head monster-card-head">
      <div class="m-thumb">${iconInner("monster", id, false)}</div>
      <div class="monster-card-identity">
        <div class="monster-card-badges">
          <span class="badge stat-badge">Lv ${level}</span>
          ${m && m.grade ? monsterGradeTagHtml(m.grade, "badge stat-badge grade-badge") : `<span class="badge stat-badge">${grade}</span>`}
          <span class="badge aggro-badge aggro-badge--unknown">Behaviour unknown</span>
          ${isUnreleasedMonster(m) ? '<span class="badge unreleased">Future Update (Lv.80+)</span>' : ""}
        </div>
        <div class="m-title">${esc(m.name)}</div>
        <div class="m-sub">Level ${level} · Grade ${grade}${m.zero_loot ? ' · <span style="color:var(--err)">no recorded loot</span>' : ""}</div>
        <div class="m-desc m-desc--missing">${esc(note)}</div>
        <details class="profile-source"><summary>Data note</summary><div>${active ? "No row for this monster ID in the local cMonsterBasicTable table (PatchTable_latest.bin). Stats are not available." : "Monster profile export is not loaded."}</div></details>
      </div>
    </div>`;
  }
  const s = p.stats || {};
  const level = p.level != null ? esc(p.level) : (m && m.level != null ? esc(m.level) : "—");
  const grade = p.grade || (m && m.grade) || "—";
  const mainStats = [
    ["Max HP", s.max_hp], ["ATK", s.atk], ["DEF", s.def], ["EXP", s.exp],
    ["HIT", s.hit], ["EVA", s.eva], ["CRI", s.cri],
  ].filter(([, value]) => value !== null && value !== undefined)
    .map(([label, value]) => {
      const text = k83Number(value);
      const cls = text.length >= 8 ? "v v--long" : "v";
      return `<div class="monster-stat-tile"><div class="k">${esc(label)}</div><div class="${cls}">${text}</div></div>`;
    })
    .join("");
  const info = [
    ["Attack type", p.attack_type || "—"],
    ["Aggro range", s.aggro_range != null ? `${k83Number(s.aggro_range)} m` : "—"],
    ["Sight range", s.sight_range != null ? `${k83Number(s.sight_range)} m` : "—"],
    ["Attack speed", k83Number(s.attack_speed)],
    ["Move speed", (s.walk_speed != null || s.run_speed != null)
      ? `${k83Number(s.walk_speed)} walk · ${k83Number(s.run_speed)} run` : "—"],
  ];
  if (s.mez_immunity) info.push(["Status immunity mask", k83Number(s.mez_immunity)]);
  const infoHtml = info.map(([label, value]) =>
    `<span class="monster-info-chip">${esc(label)}<b>${esc(value)}</b></span>`
  ).join("");
  const behaviour = p.behaviour || {};
  const caveat = (behaviour.aggressive_type === 1 && grade === "Field Boss")
    ? `<div class="profile-caveat">Local AI table flag: Field Boss rows use AI 1 and read Non-aggressive; in-game aggression is not verified. Compare with field observation before relying on this tag.</div>`
    : "";
  const source = `Stats: PatchTable_latest.bin cMonsterBasicTable @ offset ${p.source.record_offset} · Behaviour: cAICommonTable AGGRESSIVE_TYPE=${behaviour.aggressive_type == null ? "?" : behaviour.aggressive_type} (${behaviour.aggressive_label || "Unknown"}) via AI_COMMON_INDEX ${behaviour.ai_common_index == null ? "?" : behaviour.ai_common_index}. Behaviour is the local table flag; in-game aggression is not verified.`;
  return `<div class="m-head monster-card-head">
      <div class="m-thumb">${iconInner("monster", id, false)}</div>
      <div class="monster-card-identity">
        <div class="monster-card-badges">
          <span class="badge stat-badge">Lv ${level}</span>
          ${monsterGradeTagHtml(grade, "badge stat-badge grade-badge")}
          ${monsterAggroBadgeHtml(p)}
          ${isUnreleasedMonster(m) ? '<span class="badge unreleased">Future Update (Lv.80+)</span>' : ""}
        </div>
        <div class="m-title">${esc(m.name)}</div>
        <div class="m-sub">Level ${level} · Grade ${esc(grade)}${m.zero_loot ? ' · <span style="color:var(--err)">no recorded loot</span>' : ""}</div>
        ${monsterDescriptionHtml(p)}
      </div>
    </div>
    <div class="monster-stat-grid">${mainStats}</div>
    <div class="monster-info-grid">${infoHtml}</div>
    ${immunityBlockHtml(s.mez_immunity)}
    ${caveat}
    <details class="profile-source"><summary>Data note</summary><div>${esc(source)}</div></details>`;
}

function itemDescriptionSectionHtml(id) {
  if (!DB.monsterProfiles) return "";
  const p = itemProfileFor(id);
  if (!p) {
    return `<div class="section-title">Description</div><div class="item-desc item-desc--missing">No description is available for this item.</div><details class="profile-source"><summary>Data note</summary>No local item profile row exists for this item ID.</details>`;
  }
  if (p.description) {
    const placeholders = (p.placeholder_tokens || []).length
      ? ` <span class="desc-template-note">Raw template text; placeholders not filled (${esc((p.placeholder_tokens || []).join(", "))}).</span>`
      : "";
    return `<div class="section-title">Description</div><div class="item-desc">${esc(p.description).replace(/\n/g, "<br>")}${placeholders}</div>`;
  }
  return `<div class="section-title">Description</div><div class="item-desc item-desc--missing">No description is available for this item.</div><details class="profile-source"><summary>Data note</summary>${esc(p.description_note || "No description in local data.")}</details>`;
}

function itemDropHighlights(item) {
  const tags = [];
  const category = String(item.category || "").toLowerCase();
  const searchable = `${item.name || ""} ${item.type || ""} ${item.category || ""}`.toLowerCase();
  if (item.is_codex_piece || category === "monster piece") {
    tags.push('<span class="badge drop-highlight drop-highlight--codex">Codex</span>');
  }
  if (/\brecipe\b/.test(searchable)) {
    tags.push('<span class="badge drop-highlight drop-highlight--recipe">Recipe</span>');
  }
  if (item.type === "Equipment" && (RARITY_RANK[item.rarity] || 0) >= RARITY_RANK.Rare) {
    tags.push(`<span class="badge drop-highlight drop-highlight--gear">${esc(item.rarity)} gear</span>`);
  }
  return tags.join("");
}

async function api(url, opts = {}) {
  const headers = {};
  if (opts.body && !(opts.body instanceof FormData)) {
    headers["Content-Type"] = "application/json";
    if (typeof opts.body !== "string") opts.body = JSON.stringify(opts.body);
  }
  const res = await fetch(url, { ...opts, headers });
  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    try { const j = await res.json(); msg = j.detail || msg; } catch (_e) { /* ignore */ }
    throw new Error(msg);
  }
  return res.json();
}

function applyCollectionState(s) {
  collectionOwned.clear();
  ((s && s.collection_owned) || []).forEach((key) => collectionOwned.add(String(key)));
  collectionBookmarks.clear();
  ((s && s.collection_bookmarks) || []).forEach((key) => collectionBookmarks.add(String(key)));
  collectionHeroGrow.clear();
  ((s && s.collection_hero_grow) || []).forEach((entry) => {
    const match = /^((?:\d+)|(?:h:\d+)):([012]):(\d+)$/.exec(String(entry));
    if (match && Number(match[3]) > 0) collectionHeroGrow.set(`${match[1]}:${match[2]}`, Number(match[3]));
  });
}

function queueCollectionWrite(task) {
  const next = collectionWriteQueue.then(task, task);
  collectionWriteQueue = next.catch(() => {});
  return next;
}

async function refreshState() {
  const s = await api("/api/state");
  owned.clear();
  (s.owned || []).forEach((id) => owned.add(id));
  applyCollectionState(s);
  const topOwned = $("#top-owned-count"); if (topOwned) topOwned.textContent = owned.size ? `${owned.size}` : "0";
  renderFavoritesPanel();
  render();
}

function applyMapLevelFilter() {
  const minEl = document.getElementById("map-level-min");
  const maxEl = document.getElementById("map-level-max");
  const minVal = minEl ? mapFilterLevelValue(minEl.value) : null;
  const maxVal = maxEl ? mapFilterLevelValue(maxEl.value) : null;
  filters.mapLevelMin = minVal == null ? "" : String(minVal);
  filters.mapLevelMax = maxVal == null ? "" : String(maxVal);
  if (minEl) minEl.value = filters.mapLevelMin;
  if (maxEl) maxEl.value = filters.mapLevelMax;
  _clearFilterCache();
  render();
  refreshFilterUi();
}

function bindStatic() {
  const search = $("#search");
  search.addEventListener("input", () => {
    filters.search = search.value;
    refreshFilterUi();
    if (searchDebounceTimer) clearTimeout(searchDebounceTimer);
    searchDebounceTimer = setTimeout(() => { render(); }, 150);
  });
  ["f1", "f2", "f3"].forEach((id) =>
    document.getElementById(id).addEventListener("change", () => { filters[id] = document.getElementById(id).value; render(); refreshFilterUi(); })
  );
  $("#fSort").addEventListener("change", () => { filters.sort = $("#fSort").value; render(); });
  const zt = $("#zero-loot-toggle"); if (zt) zt.addEventListener("change", () => { filters.showZero = zt.checked; render(); refreshFilterUi(); });
  const ct = $("#codex-toggle"); if (ct) ct.addEventListener("change", () => { filters.showCodex = ct.checked; render(); refreshFilterUi(); });
  const dt = $("#droppable-toggle"); if (dt) dt.addEventListener("change", () => { filters.droppableOnly = dt.checked; render(); refreshFilterUi(); });
  const stf = $("#set-filter-toggle"); if (stf) stf.addEventListener("change", () => { filters.itemSetOnly = stf.checked; render(); refreshFilterUi(); });
  const ctf = $("#craftable-filter-toggle"); if (ctf) ctf.addEventListener("change", () => { filters.itemCraftableOnly = ctf.checked; render(); refreshFilterUi(); });
  const etf = $("#enhance-filter-toggle"); if (etf) etf.addEventListener("change", () => { filters.itemEnhanceableOnly = etf.checked; render(); refreshFilterUi(); });
  const vst = $("#verified-spawns-toggle");
  if (vst) vst.addEventListener("change", () => {
    filters.verifiedSpawnsOnly = vst.checked;
    render();
    refreshFilterUi();
  });
  ["map-level-min", "map-level-max"].forEach((id) => {
    const el = document.getElementById(id);
    if (!el) return;
    el.addEventListener("change", applyMapLevelFilter);
    el.addEventListener("keydown", (e) => {
      if (e.key === "Enter") { e.preventDefault(); applyMapLevelFilter(); }
    });
  });
  const mbt = document.getElementById("map-boss-toggle");
  if (mbt) mbt.addEventListener("change", () => {
    filters.hasBoss = mbt.checked;
    _clearFilterCache();
    render();
    refreshFilterUi();
  });
  const applyFarmLevelInput = (raw) => {
    const n = parseInt(raw, 10);
    farmLevel = Math.min(200, Math.max(1, Number.isFinite(n) ? n : 80));
    _clearFilterCache();
    render();
  };
  document.addEventListener("change", (e) => {
    if (e.target && e.target.id === "farm-level") applyFarmLevelInput(e.target.value);
  });
  document.addEventListener("focusin", (e) => {
    if (e.target && e.target.getAttribute && e.target.getAttribute("data-act") === "hero-compare-search") {
      openHeroCompareList(e.target);
    }
  });
  document.addEventListener("keydown", (e) => {
    if (e.target && e.target.id === "farm-level" && e.key === "Enter") {
      e.preventDefault();
      applyFarmLevelInput(e.target.value);
    }
  });
  document.addEventListener("click", onClickDelegate);
  document.addEventListener("input", onInputDelegate);
  document.addEventListener("keydown", onKeydownDelegate);
  document.addEventListener("pointerover", showMapLocHint);
  document.addEventListener("pointerout", clearMapLocHint);
  document.addEventListener("focusin", showMapLocHint);
  document.addEventListener("focusout", clearMapLocHint);
  document.addEventListener("keydown", (e) => {
    const overlayOpen = Boolean(document.getElementById("global-search-overlay"));
    const modalOpen = Boolean($("#modal") && !$("#modal").hidden);
    if (e.key === "Escape") {
      if (overlayOpen) { closeGlobalSearch(); return; }
      if (modalOpen) { closeModal(); return; }
      return;
    }
    const typing = e.target && e.target.closest && e.target.closest("input, select, textarea");
    if (e.key === "/" && !typing && !overlayOpen && !modalOpen) {
      e.preventDefault();
      const collectionSearch = $("#search");
      const visibleSearch = collectionSearch && collectionSearch.offsetParent !== null ? collectionSearch : (document.getElementById("top-search-input") || collectionSearch);
      if (visibleSearch) visibleSearch.focus();
    }
    // K32: Quick section navigation via number keys
    if (!typing && !overlayOpen && !modalOpen) {
      const sectionMap = { "1": "home", "2": "items", "3": "monsters", "4": "maps", "5": "characters" };
      if (e.key in sectionMap) {
        e.preventDefault();
        navigate(sectionMap[e.key]);
      }
    }
  });
}

function resetFilters() {
  filters.search = ""; filters.f1 = ""; filters.f2 = ""; filters.f3 = "";
  filters.sort = "name";
  filters.showZero = false; filters.verifiedSpawnsOnly = false; filters.droppableOnly = false;
  filters.itemSetOnly = false; filters.itemCraftableOnly = false; filters.itemEnhanceableOnly = false;
  filters.mapLevelMin = ""; filters.mapLevelMax = ""; filters.hasBoss = false;
  farmMapFilter = null; farmMode = "exp"; farmWindowRadius = 5;
  const bar = document.getElementById("collection-toolbar");
  if (bar) bar.classList.remove("filters-open");
  const filterToggle = document.getElementById("filter-toggle");
  if (filterToggle) filterToggle.setAttribute("aria-expanded", "false");
  const search = $("#search"); if (search) search.value = "";
  ["f1", "f2", "f3"].forEach((id) => { const el = document.getElementById(id); if (el) el.value = ""; });
  const zt = $("#zero-loot-toggle"); if (zt) zt.checked = false;
  const ct = $("#codex-toggle"); if (ct) ct.checked = true; filters.showCodex = true;
  const dt = $("#droppable-toggle"); if (dt) dt.checked = false;
  const stf = $("#set-filter-toggle"); if (stf) stf.checked = false;
  const ctf = $("#craftable-filter-toggle"); if (ctf) ctf.checked = false;
  const etf = $("#enhance-filter-toggle"); if (etf) etf.checked = false;
  const vst = $("#verified-spawns-toggle"); if (vst) vst.checked = false;
  const mlMin = $("#map-level-min"); if (mlMin) mlMin.value = "";
  const mlMax = $("#map-level-max"); if (mlMax) mlMax.value = "";
  const mbt = $("#map-boss-toggle"); if (mbt) mbt.checked = false;
  _clearFilterCache();
}

// Navigate between Home and the four collection sections. One tap anywhere.
// Optional setup() runs after filter reset and before the single toolbar/render pass.
function navigate(section, setup) {
  if (!(section in SECTIONS)) section = "home";
  currentSection = section;
  if (section !== "characters") {
    heroCompare.picking = false;
    heroCompare.picked = [];
  }
  if (section !== "home") {
    characterSubView = "characters"; heroCollectionTab = "hero"; petGradeFilter = "all";
    itemSubView = "items"; monsterSubView = "monsters"; craftMode = "recipes"; k85EnhanceTab = "ladders";
    itemCollectionTab = "attack"; itemCollectionStatus = "active"; itemCollectionCraftable = false;
    collectionBookmarksOnly = false; collectionHideCompleted = false;
    monsterCollectionAreaFilter = "";
  }
  monsterRegion = null;
  monsterShowAll = false;
  clearTopSearch();
  resetFilters();
  if (typeof setup === "function") setup();
  const app = $("#app"); if (app) app.classList.toggle("app--home", section === "home");
  $("#home-hub").hidden = section !== "home";
  $("#section-view").hidden = section === "home";
  const homeBtn = $("#home-btn"); if (homeBtn) homeBtn.hidden = section === "home";
  document.querySelectorAll(".top-pill").forEach((p) => {
    const isActive = p.dataset.section === section;
    p.classList.toggle("active", isActive);
    p.setAttribute("aria-pressed", String(isActive));
  });
  configureToolbar(section);
  syncHeroCompareUi();
  render();
  const sectionView = $("#section-view"); if (sectionView) sectionView.scrollTop = 0;
}

// Move keyboard focus from a hidden Home tool button to the opened section heading.
function focusSectionHeading() {
  if (typeof document === "undefined" || typeof document.getElementById !== "function") return;
  const heading = document.getElementById("section-title");
  if (!heading || typeof heading.focus !== "function") return;
  if (typeof heading.hasAttribute === "function" && !heading.hasAttribute("tabindex")) heading.setAttribute("tabindex", "-1");
  try { heading.focus({ preventScroll: true }); } catch (e) { heading.focus(); }
}

// Tools modal: one entry point for the Collection Books, Pet Collection and Game Reference.
function toolsModalHtml() {
  return `<button class="btn sm modal-close" data-close aria-label="Close">×</button>
    <div class="m-title">Tools</div>
    <div class="m-sub">Open a Collection Book, Pet Collection or Game Reference.</div>
    <div class="tools-modal-grid">
      <button type="button" class="home-tool-btn" data-act="home-tool" data-tool="hero-collections" title="Open Hero Collections"><span class="home-tool-icon" aria-hidden="true">♙</span><span class="home-tool-text"><b>Hero Collections</b><small>Hero groups and hero growth</small></span></button>
      <button type="button" class="home-tool-btn" data-act="home-tool" data-tool="pet-collections" title="Open Pet Collection"><span class="home-tool-icon" aria-hidden="true">🐾</span><span class="home-tool-text"><b>Pet Collection</b><small>Pets by grade and collection tiers</small></span></button>
      <button type="button" class="home-tool-btn" data-act="home-tool" data-tool="item-collections" title="Open Item Collections"><span class="home-tool-icon" aria-hidden="true">◈</span><span class="home-tool-text"><b>Item Collections</b><small>Item and outfit collection sets</small></span></button>
      <button type="button" class="home-tool-btn" data-act="home-tool" data-tool="monster-collections" title="Open Monster Collections"><span class="home-tool-icon" aria-hidden="true">☠</span><span class="home-tool-text"><b>Monster Collections</b><small>Monster piece collections by region</small></span></button>
      <button type="button" class="home-tool-btn" data-act="home-tool" data-tool="reference" title="Open Game Reference"><span class="home-tool-icon" aria-hidden="true">?</span><span class="home-tool-text"><b>Game Reference</b><small>Status effects, traits and damage types</small></span></button>
    </div>`;
}

function openToolsModal() {
  closeShellPanels();
  openModal(toolsModalHtml(), "modal-panel--tools");
}

// Open a tool from the Tools modal. The five top tabs stay unchanged.
function openHomeTool(tool) {
  closeShellPanels();
  const modal = document.getElementById("modal");
  if (modal && !modal.hidden) closeModal();
  if (tool === "reference") { openReference(); return; }
  if (tool === "hero-collections") {
    navigate("characters", () => { characterSubView = "collection"; heroCollectionTab = "hero"; });
  } else if (tool === "pet-collections") {
    navigate("characters", () => { characterSubView = "collection"; heroCollectionTab = "pets"; petGradeFilter = "all"; });
  } else if (tool === "item-collections") {
    navigate("items", () => { itemSubView = "collection"; });
  } else if (tool === "monster-collections") {
    navigate("monsters", () => { monsterSubView = "collection"; });
  } else {
    return;
  }
  if (typeof window !== "undefined" && typeof window.scrollTo === "function") window.scrollTo(0, 0);
  focusSectionHeading();
}

async function boot() {
  bindStatic();
  initShellControls();
  initVersionDisplay();
  initUpdateUi();
  try {
    const data = await fetch("/data/gem_loot_finder.json").then((r) => {
      if (!r.ok) throw new Error("dataset not found - run build_loot_finder_data.py");
      return r.json();
    });
    DB.items = data.items || [];
    DB.monsters = data.monsters || [];
    DB.maps = data.maps || [];
    DB.monster_codex = data.monster_codex || [];
    DB.stats = data.stats || {};
    // Icon availability manifest: IDs with no local icon use one placeholder asset.
    // Best-effort; if it is missing, thumbnails use the normal URL + onerror glyph.
    try {
      const iconsRes = await fetch("/static/data/icon_availability.json");
      if (iconsRes.ok) {
        const icons = await iconsRes.json();
        ICON_AVAILABILITY = {
          items: new Set((icons.items || []).map(String)),
          monsters: new Set((icons.monsters || []).map(String)),
        };
      }
    } catch (e) { /* icon manifest unavailable - use onerror fallback */ }
    // Preview portraits are optional when the K78 web export is available.
    let characterPreview = { characters: [] };
    try {
      const previewRes = await fetch("/static/data/character_assets_preview.json");
      if (previewRes.ok) characterPreview = await previewRes.json();
    } catch (e) { /* preview data unavailable - K78 export can still load */ }
    // K78 hero data: best-effort upgrade from preview-only cards to full K78
    // profiles, stances and skill cards. If it is missing or unreadable, the
    // app keeps the existing preview-only hero cards and modal.
    let k78Heroes = null;
    try {
      const k78Res = await fetch("/data/k78_heroes.json");
      if (k78Res.ok) k78Heroes = await k78Res.json();
    } catch (e) { /* K78 hero web export unavailable - use preview fallback */ }
    if (k78Heroes && Array.isArray(k78Heroes.heroes) && k78Heroes.heroes.length) {
      DB.characters = k78Heroes.heroes;
      DB.heroDataMode = "k78";
    } else {
      DB.characters = characterPreview.characters || [];
      DB.heroDataMode = "preview";
    }
    // K79 crafting data: best-effort upgrade. If the export is missing the
    // Crafting tab stays empty and the rest of the index still works.
    try {
      const craftRes = await fetch("/data/k78_crafting.json");
      if (craftRes.ok) {
        const crafting = await craftRes.json();
        if (crafting && Array.isArray(crafting.recipes)) DB.crafting = crafting;
      }
    } catch (e) { /* K79 crafting export unavailable */ }
    // K81 equipment sets data: best-effort upgrade from PatchTable cItemEquipTable
    // and cItemSetEffectTable. If missing, the Equipment Sets tab stays empty.
    try {
      const setsRes = await fetch("/data/k81_equipment_sets.json");
      if (setsRes.ok) {
        const gameSets = await setsRes.json();
        if (gameSets && Array.isArray(gameSets.sets)) DB.gameSets = gameSets;
      }
    } catch (e) { /* K81 equipment sets export unavailable */ }
    // K82 equipment base stats data: best-effort upgrade from PatchTable
    // cItemEquipTable main + static minor slots. If missing, item cards,
    // item modals and Equipment Sets keep their K81 behavior.
    try {
      const baseStatsRes = await fetch("/data/k82_equipment_base_stats.json");
      if (baseStatsRes.ok) {
        const baseStats = await baseStatsRes.json();
        if (baseStats && baseStats.rows_by_item_id) DB.equipmentBaseStats = baseStats;
      }
    } catch (e) { /* K82 equipment base stats export unavailable */ }
    // K83 monster profiles + item descriptions: best-effort upgrade from
    // PatchTable cMonsterBasicTable / cAICommonTable / cItemBasicTable + TLV.
    // If missing, monster cards keep their existing layout and item modals
    // omit the K83 description block.
    try {
      const profileRes = await fetch("/data/k83_monster_profiles.json");
      if (profileRes.ok) {
        const profiles = await profileRes.json();
        if (profiles && profiles.profiles) DB.monsterProfiles = profiles;
      }
    } catch (e) { /* K83 monster profiles export unavailable */ }
    // K84 hero details: base stats, growth, promotion, awakening rows and
    // readable skill text. Best-effort; the hero modal keeps its K78 layout
    // and shows a gap note when this export is missing.
    try {
      const heroDetailsRes = await fetch("/data/k84_hero_details.json");
      if (heroDetailsRes.ok) {
        const heroDetails = await heroDetailsRes.json();
        if (heroDetails && heroDetails.heroes && heroDetails.skills) DB.heroDetails = heroDetails;
      }
    } catch (e) { /* K84 hero details export unavailable */ }
    // K91 hero costumes: clothing outfits, local images and costume-ticket costs.
    // Best-effort; the hero modal omits the Costumes tab when this export is missing.
    try {
      const heroCostumesRes = await fetch("/data/k91_hero_costumes.json");
      if (heroCostumesRes.ok) {
        const heroCostumes = await heroCostumesRes.json();
        if (heroCostumes && heroCostumes.heroes) DB.heroCostumes = heroCostumes;
      }
    } catch (e) { /* K91 hero costumes export unavailable */ }
    // K78 character EXP table: global level thresholds shown by the EXP calculator.
    // Best-effort; the calculator is hidden when this export is missing.
    try {
      const expRes = await fetch("/data/k78_exp_table.json");
      if (expRes.ok) {
        const expTable = await expRes.json();
        if (expTable && Array.isArray(expTable.rows) && expTable.rows.length) DB.heroExpTable = expTable;
      }
    } catch (e) { /* K78 EXP table export unavailable */ }
    // K85 enhancement: ladders, rate sets, item links and artifact upgrade
    // recipes. Best-effort; item modals and the Enhancement tab show gap notes
    // when this export is missing.
    try {
      const enhanceRes = await fetch("/data/k85_enhancement.json");
      if (enhanceRes.ok) {
        const enhancement = await enhanceRes.json();
        if (enhancement && enhancement.ladders) DB.enhancement = enhancement;
      }
    } catch (e) { /* K85 enhancement export unavailable */ }
    // K87 Farm finder UI is removed; farm data is not fetched at boot.
    // K88 Field Bosses and K89 crafted-item pages: best-effort local web exports.
    // Missing exports leave the related views and links empty without breaking
    // the rest of the index.
    try {
      const bossRes = await fetch("/data/k88_field_bosses.json");
      if (bossRes.ok) {
        const fieldBosses = await bossRes.json();
        if (fieldBosses && Array.isArray(fieldBosses.bosses)) DB.fieldBosses = fieldBosses;
      }
    } catch (e) { /* K88 Field Boss export unavailable */ }
    try {
      const craftedRes = await fetch("/data/k89_crafted_items.json");
      if (craftedRes.ok) {
        const craftedItems = await craftedRes.json();
        if (craftedItems && craftedItems.items) DB.craftedItems = craftedItems;
      }
    } catch (e) { /* K89 crafted items export unavailable */ }
    // Native Collection Book data: hero, item, pet and monster collection
    // tables from PatchTable. Best-effort; the Collection Book tabs show a
    // clear message when this file has not been built yet.
    try {
      const collRes = await fetch("/data/collection_data.json");
      if (collRes.ok) {
        const collData = await collRes.json();
        if (collData && collData.heroes && collData.items && collData.pets && collData.monsters) DB.collections = collData;
      }
    } catch (e) { /* Collection Book data unavailable */ }
    // K90 local reference: hero-skill status effects, Family Attribute traits,
    // crowd-control immunity bits and damage-type labels. Best-effort.
    try {
      const refRes = await fetch("/data/k90_reference.json");
      if (refRes.ok) {
        const refData = await refRes.json();
        if (refData && Array.isArray(refData.status_effects) && Array.isArray(refData.family_traits) && Array.isArray(refData.damage_types)) DB.reference = refData;
      }
    } catch (e) { /* K90 reference export unavailable */ }
    DB.items.forEach((x) => byId.item.set(x.id, x));
    DB.monsters.forEach((x) => byId.monster.set(x.id, x));
    DB.maps.forEach((x) => byId.map.set(x.id, x));
    DB.maps.forEach((x) => { if (x.world_key) GEM_MAP_BY_WK.set(x.world_key, x); });
    // Dataset uses name_en / area_en; alias to plain .name / .area so search,
    // cards, modals and sort all read the same field. Also index monsters by
    // name, because item drop sources reference monsters by name, not id.
    DB.items.forEach((x) => { if (x.name == null) x.name = x.name_en || ""; });
    DB.monsters.forEach((x) => { if (x.name == null) x.name = x.name_en || ""; });
    DB.maps.forEach((x) => { if (x.name == null) x.name = x.name_en || ""; if (x.area == null) x.area = x.area_en || ""; });
    applyDisplayNameOverrides();
    DB.monsters.forEach((x) => { if (x.name && !monsterByName.has(x.name)) monsterByName.set(x.name, x); });
    // Index monsters by name (plural) so an item's "Dropped by" can pick the
    // best rate across duplicate-named mobs, then build the deduped+merged
    // monster view used by the Monsters tab.
    DB.monsters.forEach((x) => {
      if (!x.name) return;
      if (!monstersByName.has(x.name)) monstersByName.set(x.name, []);
      monstersByName.get(x.name).push(x);
    });
    monsterView = dedupeMonsters();

    // Per-zone 512x512 map art (optional). Best-effort: if the manifest or a
    // tile is missing we simply fall back to the shared city card below.
    try {
      const zr = await fetch("/static/images/maps/zone_maps.json");
      if (zr.ok) Object.assign(ZONE_ART, await zr.json());
    } catch (e) { /* no zone tiles yet */ }

    // Native K77 map rosters + projected spawn regions (best-effort).
    try {
      const nr = await fetch("/data/map_spawn_regions.json");
      if (nr.ok) {
        const nd = await nr.json();
        Object.entries(nd.maps || {}).forEach(([wk, m]) => { NATIVE_MAP_SPAWNS[wk] = m; });
      }
    } catch (e) { /* native map spawn data unavailable — legacy map wiring remains */ }

    // Native map exits and zone points (best-effort). Missing data hides the
    // Connections section on every map page.
    try {
      const lr = await fetch("/data/map_locations.json");
      if (lr.ok) {
        const ld = await lr.json();
        Object.entries(ld.maps || {}).forEach(([wk, m]) => { MAP_LOCATIONS[wk] = m; });
      }
    } catch (e) { /* map location data unavailable — connections section stays hidden */ }

    // Live cDropTable monster-drop overlay: replaces the old historical-CSV
    // drops for monsters that have a live drop pool (best-effort; the legacy
    // drops stay when the overlay file is missing). Runs before the weekly
    // and Rion overlays so their own halls keep their native pools.
    try {
      const ldr = await fetch("/data/monster_live_drops.json");
      if (ldr.ok) {
        const ldd = await ldr.json();
        if (ldd && ldd.monsters && Object.keys(ldd.monsters).length) {
          Object.assign(LIVE_MONSTER_DROPS, ldd);
          applyLiveMonsterDrops();
          monsterView = dedupeMonsters();
        }
      }
    } catch (e) { /* live monster drop overlay unavailable — legacy drops remain */ }

    // Hero Trials weekly dungeon schedule and allowed heroes (best-effort).
    // Missing data hides the weekly dungeon section on map pages.
    try {
      const wr = await fetch("/data/weekly_dungeons.json");
      if (wr.ok) {
        const wd = await wr.json();
        if (wd && Array.isArray(wd.days)) {
          Object.assign(WEEKLY_DUNGEONS, wd);
          applyWeeklyDungeonDrops();
          monsterView = dedupeMonsters();
          startWeeklyClock();
        }
      }
    } catch (e) { /* weekly dungeon data unavailable — weekly section stays hidden */ }

    // Load monster_map_complete.json for verified map/zone wiring (best-effort;
    // the app remains fully functional without it — fallbacks handle missing data).
    try {
      const mmr = await fetch("/data/monster_map_complete.json");
      if (mmr.ok) {
        const mm = await mmr.json();
        DB.monsterMap = mm;
        // Build flat lookups from the nested worlds structure and the flat
        // monsters/maps sections. Never mutates the source file.
        const flatMonsters = mm.monsters || {};
        const flatMaps = mm.maps || {};
        Object.entries(flatMonsters).forEach(([idStr, m]) => {
          MONSTER_MAP_LOOKUP[Number(idStr)] = {
            verified_locations: normalizeLocationNames(m.verified_locations || []),
            inferred_locations: normalizeLocationNames(m.inferred_locations || []),
            drops: (() => {
              const appMob = byId.monster.get(Number(idStr)) || byId.monster.get(String(idStr));
              return appMob && Array.isArray(appMob.drops) ? appMob.drops.slice() : (m.drops || []);
            })(),
            level: m.level,
            is_target: m.is_target,
            verified: m.verified,
          };
        });
        Object.values(flatMaps).forEach((map) => {
          if (!map.world_key) return;
          const monsterIds = (map.monster_ids || []).map(Number);
          const englishMapName = MAP_NAME_OVERRIDES[map.world_key] || map.map_name_en || "";
          const englishAreaName = MAP_AREA_OVERRIDES[map.world_key] || map.area_name_en || "";
          const meta = {
            world_key: map.world_key,
            no_monsters: map.no_monsters === true,
            classification: map.classification || "",
            map_name_en: englishMapName,
            area_name_en: englishAreaName,
            spawn_list_table: map.spawn_list_table || "",
            string_key: map.string_key || "",
            monster_ids: monsterIds,
            monster_count: Number.isInteger(map.monster_count) ? map.monster_count : monsterIds.length,
            variant: map.variant || "",
            parent_world_key: map.parent_world_key || "",
            thumbnail_world_key: map.thumbnail_world_key || "",
            is_weekly_dungeon: map.is_weekly_dungeon === true,
            hidden_test: map.hidden_test === true,
            display_name: MAP_NAME_OVERRIDES[map.world_key] || map.display_name || "",
            base_monster_ids: (map.base_monster_ids || []).map(Number),
            verified_monster_ids: (map.verified_monster_ids || []).map(Number),
            patch_inferred_monster_ids: (map.patch_inferred_monster_ids || []).map(Number),
            patch_map_indices: map.patch_map_indices || [],
            patch_record_count: Number.isInteger(map.patch_record_count) ? map.patch_record_count : 0,
            patch_unique_monsters: Number.isInteger(map.patch_unique_monsters) ? map.patch_unique_monsters : 0,
            missing_canonical_ids: map.missing_canonical_ids || [],
            patch_zones: map.patch_zones || [],
            merge_status: map.merge_status || "",
          };
          MAP_META[map.world_key] = meta;
          MAP_CLASSIFICATION[map.world_key] = meta;
          WORLD_MONSTER_IDS[map.world_key] = new Set(monsterIds);
          (map.patch_zones || []).forEach((zone) => {
            (zone.monster_ids || []).forEach((rawId) => {
              const id = Number(rawId);
              const existing = MONSTER_MAP_LOOKUP[id];
              if (!existing) return;
              if (!existing.inferred_locations) existing.inferred_locations = [];
              existing.inferred_locations.push({
                world_key: map.world_key,
                region_name: englishMapName,
                spawn_table: map.spawn_list_table || "",
                zone_name: zone.zone_name || "",
                division_index: zone.division_index,
                spawn_list_index: zone.spawn_list_indices && zone.spawn_list_indices.length ? zone.spawn_list_indices[0] : null,
                spawn_list_indices: zone.spawn_list_indices || [],
                party_index: zone.party_indices && zone.party_indices.length ? zone.party_indices[0] : null,
                party_indices: zone.party_indices || [],
                map_index: zone.map_index,
                confidence: zone.confidence,
                status: "patch_inferred",
              });
            });
          });
        });
        // Detect duplicate map names (flat maps section) for variant labels in the UI.
        const mapNameCounts = {};
        Object.values(flatMaps).forEach((map) => {
          const n = MAP_NAME_OVERRIDES[map.world_key] || map.map_name_en || "";
          mapNameCounts[n] = (mapNameCounts[n] || 0) + 1;
        });
        window.__DUPLICATE_MAP_NAMES = new Set(Object.entries(mapNameCounts).filter(([, c]) => c > 1).map(([n]) => n));
        // Also index zones from the nested worlds structure for division-level
        // detail (world_key -> map_key -> division_key -> monsters[]).
        const worlds = mm.worlds || {};
        Object.values(worlds).forEach((w) => {
          Object.values(w.maps || {}).forEach((mapEntry) => {
            Object.values(mapEntry.zones || {}).forEach((zone) => {
              (zone.monsters || []).forEach((zmon) => {
                const id = zmon.id;
                const existing = MONSTER_MAP_LOOKUP[id];
                if (existing) {
                  if (!existing.zone_spawns) existing.zone_spawns = [];
                  existing.zone_spawns.push({
                    world_key: zone.zone_name,
                    division_index: zone.division_index,
                    spawn_list_index: zmon.spawn_list_index,
                    party_index: zmon.party_index,
                    position: zmon.position,
                    has_drops: zmon.has_drops,
                    verified: zmon.verified,
                  });
                }
              });
            });
          });
        });
      }
    } catch (e) { /* monster_map_complete.json unavailable — map wiring degraded */ }

    // Rion Dungeon audit overlay: native K77 rosters and cDropTable drops for
    // maps 5005..5007. Corrects the legacy Land of the Dead map-index collision
    // and the stale old CSV drops for monsters 260065..260084. Best-effort.
    try {
      const rr = await fetch("/data/rion_dungeon_audit.json");
      if (rr.ok) {
        const rd = await rr.json();
        if (rd && rd.maps && Object.keys(rd.maps).length) {
          Object.assign(RION_DUNGEON_AUDIT, rd);
          applyRionDungeonAudit();
          monsterView = dedupeMonsters();
        }
      }
    } catch (e) { /* Rion Dungeon audit overlay unavailable — legacy data remains */ }

    // Native map Peace/PvP tags from cMapBasicTable PK_TYPE (best-effort).
    // Missing data hides the map tags; the rest of the app is unchanged.
    try {
      const pkr = await fetch("/data/map_pvp_tags.json");
      if (pkr.ok) {
        const pkd = await pkr.json();
        if (pkd && pkd.maps && Object.keys(pkd.maps).length) Object.assign(MAP_PVP_TAGS, pkd);
      }
    } catch (e) { /* map PvP tag data unavailable — map tags stay hidden */ }

    // K68: PatchTable-verified spawn drops (read-only). Best-effort; the app
    // remains fully functional without it. Aggregates verified spawns by world_key
    // so multiple map indices sharing a world key are displayed together.
    try {
      const k68r = await fetch("/data/k68_spawn_drop_verified.json");
      if (k68r.ok) {
        const k68 = await k68r.json();
        Object.values(k68.maps || {}).forEach((m) => {
          if (!m.world_key || m.world_key === "UNKNOWN") return;
          const existing = K68_BY_WORLD_KEY[m.world_key];
          if (!existing) {
            K68_BY_WORLD_KEY[m.world_key] = {
              map_index: m.map_index,
              authority: m.authority,
              total_verified: m.total_verified,
              spawns: m.spawns || [],
            };
          } else {
            existing.total_verified += m.total_verified;
            existing.spawns = existing.spawns.concat(m.spawns || []);
            if (m.authority === "MAP_VIEW_VERIFIED") existing.authority = "MAP_VIEW_VERIFIED";
          }
        });
      }
    } catch (e) { /* K68 data unavailable — map detail omits K68 section */ }

    const s = await api("/api/state");
    owned.clear();
    (s.owned || []).forEach((id) => owned.add(id));
    applyCollectionState(s);
    changelogSeenSaved = s && s.changelog_seen === true;
    const topOwnedCount = $("#top-owned-count"); if (topOwnedCount) topOwnedCount.textContent = owned.size ? `${owned.size}` : "0";
    renderFavoritesPanel();

    $("#loading").hidden = true;
    _buildSearchIndexes();
    buildSearchIndex();
    navigate("home");
    maybeShowChangelogOnOpen();
  } catch (err) {
    const loading = $("#loading"); if (loading) loading.hidden = true;
    const homeHub = $("#home-hub"); if (homeHub) homeHub.hidden = true;
    const sectionView = $("#section-view"); if (sectionView) sectionView.hidden = false;
    const e = $("#error");
    if (e) {
      e.hidden = false;
      e.textContent = "Failed to load: " + err.message;
    }
  }
}

document.addEventListener("DOMContentLoaded", boot);

// Expose K32 search benchmark for developer console inspection.
window.__searchBenchmark = SEARCH_BENCHMARK;
window.__searchBenchmarkSummary = () => SEARCH_BENCHMARK.summary();

/* ---------------- Home Hub ---------------- */
function renderHome() {
  const heroCount = DB.characters.length;
  const itemCount = DB.items.length;
  const monCount = monsterView.length;
  const mapCount = visibleMaps().length;

  // Hub banner art — specified extracted hub art paths, each falling back to an
  // existing extracted sprite, then an emoji placeholder.
  const heroPrimary = "/static/img/hub_heroes.webp";
  const heroFallback = (DB.characters[0] && DB.characters[0].icon) || "/static/images/characters/adelina-01.webp";
  const itemPrimary = "/static/img/hub_items.webp";
  const itemFallback = "/loot_icons/items/4070710002.webp";
  const monsterPrimary = "/static/img/hub_monsters.webp";
  const monsterFallback = "/boss_icons/10115.webp";
  const mapPrimary = "/static/img/hub_maps.webp";
  const mapFallback = "/static/images/maps/map_image_auchcity_01.webp";

  $("#hub-grid").innerHTML = `
    <div class="home-card" data-act="section" data-section="characters" role="button" tabindex="0" aria-label="Open Hero Collection">
      <div class="home-card-art">
        ${hubImg(heroPrimary, heroFallback, "♙")}
        <span class="home-card-count">${heroCount} heroes</span>
      </div>
      <div class="home-card-cap">
        <h3 class="home-card-title">Hero Collection</h3>
        <p class="home-card-sub">Characters · variants · stances</p>
        <span class="home-card-arrow">→ Open</span>
      </div>
    </div>
    <div class="home-card" data-act="section" data-section="items" role="button" tabindex="0" aria-label="Open Item Collection">
      <div class="home-card-art">
        ${hubImg(itemPrimary, itemFallback, "◈")}
        <span class="home-card-count">${itemCount} items</span>
      </div>
      <div class="home-card-cap">
        <h3 class="home-card-title">Item Collection</h3>
        <p class="home-card-sub">Items · crafting · equipment · sets</p>
        <span class="home-card-arrow">→ Open</span>
      </div>
    </div>
    <div class="home-card" data-act="section" data-section="monsters" role="button" tabindex="0" aria-label="Open Monster Collection">
      <div class="home-card-art">
        ${hubImg(monsterPrimary, monsterFallback, "☠")}
        <span class="home-card-count">${monCount} monsters</span>
      </div>
      <div class="home-card-cap">
        <h3 class="home-card-title">Monster Collection</h3>
        <p class="home-card-sub">Codex · field bosses · loot</p>
        <span class="home-card-arrow">→ Open</span>
      </div>
    </div>
    <div class="home-card" data-act="section" data-section="maps" role="button" tabindex="0" aria-label="Open Maps">
      <div class="home-card-art">
        ${hubImg(mapPrimary, mapFallback, "🗺️")}
        <span class="home-card-count">${mapCount} maps</span>
      </div>
      <div class="home-card-cap">
        <h3 class="home-card-title">Maps</h3>
        <p class="home-card-sub">Regions · spawn points · drops</p>
        <span class="home-card-arrow">→ Open</span>
      </div>
    </div>
  `;
}

/* ---------------- Tabs, toolbar, filtering ---------------- */
function setSelect(selId, opts, value) {
  const sel = document.getElementById(selId);
  sel.innerHTML = opts.map(([v, l]) => `<option value="${esc(v)}" ${v === value ? "selected" : ""}>${esc(l)}</option>`).join("");
  sel.value = value;
}

function filterChipLabel(select) {
  const first = select && select.options && select.options[0] ? select.options[0].textContent.trim() : "";
  const rest = first.replace(/^All\s+/i, "");
  return rest ? rest.charAt(0).toUpperCase() + rest.slice(1) : "Filter";
}

function collectionToolbarVisible() {
  if (isCollectionView()) return true;
  const bar = document.getElementById("collection-toolbar");
  if (!bar) return true;
  return !bar.hidden;
}

function refreshFilterUi() {
  const bar = document.getElementById("collection-toolbar");
  const chips = document.getElementById("filter-chips");
  const toggle = document.getElementById("filter-toggle");
  if (!bar || !chips) return;
  let hasExtraControls = false;
  const active = [];
  const visible = (el) => Boolean(el && !el.hidden);
  ["f1", "f2", "f3"].forEach((id) => {
    const el = document.getElementById(id);
    if (!visible(el)) return;
    hasExtraControls = true;
    if (el.value) {
      const label = filterChipLabel(el);
      const text = el.selectedIndex >= 0 && el.options[el.selectedIndex] ? el.options[el.selectedIndex].textContent.trim() : el.value;
      active.push({ key: id, text: `${label}: ${text}` });
    }
  });
  const boxes = [
    { wrap: "zero-loot-wrap", input: "zero-loot-toggle", key: "zero-loot", on: (el) => el.checked, text: "Show 0-drop mobs" },
    { wrap: "codex-wrap", input: "codex-toggle", key: "codex", on: (el) => !el.checked, text: "Codex pieces hidden" },
    { wrap: "droppable-wrap", input: "droppable-toggle", key: "droppable", on: (el) => el.checked, text: "Droppable only" },
    { wrap: "set-filter-wrap", input: "set-filter-toggle", key: "item-set", on: (el) => el.checked, text: "In an equipment set" },
    { wrap: "craftable-filter-wrap", input: "craftable-filter-toggle", key: "item-craftable", on: (el) => el.checked, text: "Craftable only" },
    { wrap: "enhance-filter-wrap", input: "enhance-filter-toggle", key: "item-enhanceable", on: (el) => el.checked, text: "Enhanceable only" },
    { wrap: "verified-spawns-wrap", input: "verified-spawns-toggle", key: "verified", on: (el) => el.checked, text: "Verified Spawns Only" },
    { wrap: "map-boss-wrap", input: "map-boss-toggle", key: "map-boss", on: (el) => el.checked, text: "Has field boss" },
  ];
  boxes.forEach((spec) => {
    const wrap = document.getElementById(spec.wrap);
    const el = document.getElementById(spec.input);
    if (!visible(wrap) || !el) return;
    hasExtraControls = true;
    if (spec.on(el)) active.push({ key: spec.key, text: spec.text });
  });
  const mapLevelWrap = document.getElementById("map-level-wrap");
  if (visible(mapLevelWrap)) {
    hasExtraControls = true;
    const minVal = mapFilterLevelValue(filters.mapLevelMin);
    const maxVal = mapFilterLevelValue(filters.mapLevelMax);
    if (minVal != null || maxVal != null) {
      const min = minVal != null ? String(minVal) : "";
      const max = maxVal != null ? String(maxVal) : "";
      const text = min && max
        ? `Recommended Level: ${min}–${max}`
        : min ? `Recommended Level: ${min}+` : `Recommended Level: up to ${max}`;
      active.push({ key: "map-level", text });
    }
  }
  if (filters.search && filters.search.trim()) {
    active.unshift({ key: "search", text: `Search: ${filters.search.trim()}` });
  }
  const filtersBox = document.getElementById("toolbar-filters");
  if (filtersBox) filtersBox.hidden = !hasExtraControls;
  bar.classList.toggle("search-only", !hasExtraControls);
  if (toggle) {
    toggle.textContent = "Filter";
    toggle.setAttribute("aria-expanded", bar.classList.contains("filters-open") ? "true" : "false");
    toggle.setAttribute("aria-controls", hasExtraControls ? "toolbar-filters" : "search");
  }
  chips.innerHTML = active.map((a) => `<button type="button" class="filter-chip" data-act="clear-filter" data-filter="${esc(a.key)}" title="Remove filter">${esc(a.text)} <span aria-hidden="true">×</span></button>`).join("");
  chips.hidden = active.length === 0;
}

function clearFilterChip(key) {
  if (key === "search") {
    filters.search = "";
    const el = document.getElementById("search");
    if (el) el.value = "";
  } else if (key === "f1" || key === "f2" || key === "f3") {
    filters[key] = "";
    const el = document.getElementById(key);
    if (el) el.value = "";
  } else if (key === "zero-loot") {
    filters.showZero = false;
    const el = document.getElementById("zero-loot-toggle");
    if (el) el.checked = false;
  } else if (key === "codex") {
    filters.showCodex = true;
    const el = document.getElementById("codex-toggle");
    if (el) el.checked = true;
  } else if (key === "droppable") {
    filters.droppableOnly = false;
    const el = document.getElementById("droppable-toggle");
    if (el) el.checked = false;
  } else if (key === "item-set" || key === "item-craftable" || key === "item-enhanceable") {
    const map = {
      "item-set": ["itemSetOnly", "set-filter-toggle"],
      "item-craftable": ["itemCraftableOnly", "craftable-filter-toggle"],
      "item-enhanceable": ["itemEnhanceableOnly", "enhance-filter-toggle"],
    };
    const [flag, id] = map[key];
    filters[flag] = false;
    const el = document.getElementById(id);
    if (el) el.checked = false;
  } else if (key === "verified") {
    filters.verifiedSpawnsOnly = false;
    const el = document.getElementById("verified-spawns-toggle");
    if (el) el.checked = false;
  } else if (key === "map-level") {
    filters.mapLevelMin = ""; filters.mapLevelMax = "";
    const minEl = document.getElementById("map-level-min"); if (minEl) minEl.value = "";
    const maxEl = document.getElementById("map-level-max"); if (maxEl) maxEl.value = "";
  } else if (key === "map-boss") {
    filters.hasBoss = false;
    const el = document.getElementById("map-boss-toggle");
    if (el) el.checked = false;
  }
  _clearFilterCache();
  render();
  refreshFilterUi();
}

function configureToolbar(section) {
  const f1 = $("#f1"), f2 = $("#f2"), f3 = $("#f3");
  const searchEl = $("#search");
  if (searchEl) searchEl.placeholder = "Filter this collection...";
  [f1, f2, f3].forEach((s) => (s.hidden = true));
  const zw = $("#zero-loot-wrap"); if (zw) zw.hidden = !(section === "monsters" && monsterSubView === "monsters");
  const itemMain = section === "items" && itemSubView === "items";
  const cw = $("#codex-wrap"); if (cw) cw.hidden = !itemMain;
  const dw = $("#droppable-wrap"); if (dw) dw.hidden = !itemMain;
  const sw = $("#set-filter-wrap"); if (sw) sw.hidden = !(itemMain && gameSetList().length > 0);
  const cfw = $("#craftable-filter-wrap"); if (cfw) cfw.hidden = !(itemMain && DB.crafting && Array.isArray(DB.crafting.recipes) && DB.crafting.recipes.length > 0);
  const efw = $("#enhance-filter-wrap"); if (efw) efw.hidden = !(itemMain && DB.enhancement);
  const vsw = $("#verified-spawns-wrap");
  if (vsw) vsw.hidden = !((section === "monsters" && monsterSubView === "monsters") || section === "maps");
  const mlw = $("#map-level-wrap"); if (mlw) mlw.hidden = true;
  const mbw = $("#map-boss-wrap"); if (mbw) mbw.hidden = true;
  if (isCollectionView()) {
    if (searchEl) searchEl.placeholder = collectionSearchPlaceholder();
    setSelect("fSort", [["name", "Sort: Name"]], "name");
    const sortSel = $("#fSort"); if (sortSel) sortSel.hidden = true;
    refreshFilterUi();
    return;
  }
  if (section === "items" && itemSubView === "items") {
    const types = [...new Set(DB.items.map((x) => x.type))].filter(Boolean).sort();
    const cats = [...new Set(DB.items.map((x) => x.category))].filter(Boolean).sort();
    const rars = RARITY_ORDER.filter((r) => DB.items.some((x) => x.rarity === r));
    setSelect("f1", [["", "All types"], ...types.map((t) => [t, t])], ""); f1.hidden = false;
    setSelect("f2", [["", "All categories"], ...cats.map((c) => [c, c])], ""); f2.hidden = false;
    setSelect("f3", [["", "All rarities"], ...rars.map((r) => [r, r])], ""); f3.hidden = false;
    setSelect("fSort", [["name", "Sort: Name"], ["rarity", "Sort: Rarity"], ["drops", "Sort: Most drops"]], filters.sort || "name");
  } else if (section === "items" && itemSubView === "crafting" && craftMode === "items") {
    const itemSort = ["name", "rarity", "recipes"].includes(filters.sort) ? filters.sort : "name";
    setSelect("fSort", [["name", "Sort: Name"], ["rarity", "Sort: Rarity"], ["recipes", "Sort: Most recipes"]], itemSort);
  } else if (section === "items" && itemSubView === "crafting") {
    const recipes = (DB.crafting && DB.crafting.recipes) || [];
    const mainTypes = [...new Map(recipes.map((r) => [r.main_type, r.main_type_label || r.main_type])).entries()]
      .sort((a, b) => a[1].localeCompare(b[1]));
    const subTypes = [...new Map(recipes.filter((r) => r.sub_type && r.sub_type !== "NONE")
      .map((r) => [r.sub_type, r.sub_type_label || r.sub_type])).entries()]
      .sort((a, b) => a[1].localeCompare(b[1]));
    setSelect("f1", [["", "All craft types"], ...mainTypes], filters.f1 || ""); f1.hidden = false;
    setSelect("f2", [["", "All subtypes"], ...subTypes], filters.f2 || ""); f2.hidden = false;
    const craftSort = ["name", "sequence", "cost"].includes(filters.sort) ? filters.sort : "name";
    setSelect("fSort", [["name", "Sort: Output name"], ["sequence", "Sort: Craft order"], ["cost", "Sort: Cost"]], craftSort);
  } else if (section === "items" && itemSubView === "sets") {
    const setGrades = RARITY_ORDER.filter((r) => gameSetList().some((s) => gameSetRarity(s) === r));
    const setGrade = setGrades.includes(filters.f3) ? filters.f3 : "";
    if (filters.f3 !== setGrade) filters.f3 = setGrade;
    setSelect("f3", [["", "All grades"], ...setGrades.map((r) => [r, r])], setGrade); f3.hidden = false;
    const setSort = ["name", "rarity", "pieces", "index"].includes(filters.sort) ? filters.sort : "name";
    setSelect("fSort", [["name", "Sort: Name"], ["rarity", "Sort: Grade"], ["pieces", "Sort: Piece count"], ["index", "Sort: Set index"]], setSort);
  } else if (section === "items" && itemSubView === "enhance") {
    const entries = enhanceEntries();
    const hasUpgrades = entries.some((e) => e.kind === "upgrade");
    setSelect("f1", [["", "All enhancement entries"], ["ladders", "Enhancement ladders (+1 to +15)"], ["linked", "Ladders linked to gear"], ...(hasUpgrades ? [["upgrades", "Artifact upgrades"]] : [])], filters.f1 || ""); f1.hidden = false;
    const enhanceSort = ["name", "items", "index"].includes(filters.sort) ? filters.sort : "name";
    setSelect("fSort", [["name", "Sort: Name"], ["items", "Sort: Most linked gear"], ["index", "Sort: Ladder / recipe index"]], enhanceSort);
  } else if (section === "monsters" && monsterSubView === "farm") {
    const farmOptions = farmMode === "item"
      ? [["drop", "Sort: Best drop rate"], ["ratio", "Sort: EXP ÷ HP"], ["exp", "Sort: EXP"], ["hp", "Sort: HP"], ["level", "Sort: Level"], ["name", "Sort: Name"]]
      : [["ratio", "Sort: EXP ÷ HP"], ["exp", "Sort: EXP"], ["hp", "Sort: HP"], ["level", "Sort: Level"], ["name", "Sort: Name"]];
    const allowedFarmSort = farmOptions.map((o) => o[0]);
    const farmSort = allowedFarmSort.includes(filters.sort) ? filters.sort : allowedFarmSort[0];
    setSelect("fSort", farmOptions, farmSort);
    if (searchEl) searchEl.placeholder = farmMode === "item" ? "Search item drops..." : "Search farms or drops";
  } else if (section === "monsters" && monsterSubView === "bosses") {
    const bossSort = ["level", "name", "hp", "exp"].includes(filters.sort) ? filters.sort : "level";
    setSelect("fSort", [["level", "Sort: Level"], ["name", "Sort: Name"], ["hp", "Sort: HP"], ["exp", "Sort: EXP"]], bossSort);
  } else if (section === "monsters") {
    const grades = [...new Set(DB.monsters.map((x) => x.grade))].filter(Boolean).sort();
    setSelect("f1", [["", "All grades"], ...grades.map((g) => [g, g])], ""); f1.hidden = false;
    setSelect("f2", [["", "All loot"], ["equipment", "Drops equipment"], ["codex", "Drops codex"]], ""); f2.hidden = false;
    setSelect("fSort", [["name", "Sort: Name"], ["level", "Sort: Level"], ["drops", "Sort: Most loot"]], filters.sort || "name");
  } else if (section === "maps") {
    const areas = [...new Set(DB.maps.map((x) => mapGroupName(x)).filter(Boolean))].sort();
    setSelect("f1", [["", "All areas"], ...areas.map((a) => [a, a])], filters.f1 || ""); f1.hidden = false;
    setSelect("f2", [["", "All map types"], ["field", "Field / combat zone"], ["town", "Town / safe zone"], ["weekly", "Weekly dungeon"], ["unconfirmed", "Unconfirmed"]], filters.f2 || ""); f2.hidden = false;
    if (mlw) mlw.hidden = false;
    if (mbw) mbw.hidden = false;
    setSelect("fSort", [["name", "Sort: Name"], ["area", "Sort: Area"]], filters.sort || "name");
  } else {
    setSelect("fSort", [["name", "Sort: Name"]], "name");
  }
  refreshFilterUi();
}

function hasType(monsterId, type) {
  const merged = MERGED_MONSTER_BY_ID.get(Number(monsterId));
  const monster = merged || byId.monster.get(monsterId) || byId.monster.get(String(monsterId));
  return ((monster && monster.drops) || []).some((iid) => {
    const it = byId.item.get(iid); if (!it) return false;
    if (type === "equipment") return it.type === "Equipment";
    if (type === "codex") return it.category === "Monster Piece" || it.is_codex_piece;
    return it.type === type;
  });
}

// Collapse duplicate monsters (same name+level+grade, which appear once per
// drop table / map they spawn in) into one merged card, except verified IDs
// stay separate so their exact map links remain attached to the right record.
function dedupeMonsters() {
  const groups = new Map();
  for (const m of DB.monsters) {
    if (!m.name) continue;
    const hasVerifiedLocations = (m.verified_map_locations || []).length > 0;
    const key = m.name + "|" + m.level + "|" + m.grade
      + (hasVerifiedLocations ? "|verified:" + m.id : "");
    let g = groups.get(key);
    if (!g) {
      g = {
        rep: m,
        drops: new Set(m.drops || []),
        rates: Object.fromEntries(
          Object.entries(m.drop_rates || {}).map(([id, rate]) => [String(id), rate])
        ),
        locs: new Set((m.map_locations || []).map(String)),
        memberIds: new Set([Number(m.id)]),
        verifiedLocations: new Map(),
      };
      groups.set(key, g);
    } else {
      (m.drops || []).forEach((iid) => g.drops.add(iid));
      if (m.drop_rates) {
        for (const [k, v] of Object.entries(m.drop_rates)) {
          const kk = String(k);
          if (g.rates[kk] == null || v > g.rates[kk]) g.rates[kk] = v;
        }
      }
      (m.map_locations || []).forEach((l) => g.locs.add(String(l)));
      g.memberIds.add(Number(m.id));
      if ((m.drops || []).length > (g.rep.drops || []).length) g.rep = m; // richest record wins
    }
    (m.verified_map_locations || []).forEach((loc) => {
      g.verifiedLocations.set(`${loc.map_id}|${loc.collection_region_id}`, loc);
    });
  }
  const out = [];
  MERGED_MONSTER_BY_ID.clear();
  for (const g of groups.values()) {
    // Keep the source monster (byId.monster) untouched: map pages read drops
    // per monster ID, so a merged clone must not leak another variant's drops.
    const merged = Object.assign({}, g.rep, {
      drops: [...g.drops],
      drop_rates: g.rates,
      map_locations: [...g.locs],
      verified_map_locations: [...g.verifiedLocations.values()],
      merged_ids: [...g.memberIds],
    });
    MERGED_MONSTER_BY_ID.set(Number(merged.id), merged);
    out.push(merged);
  }
  return out;
}

// Strip a trailing " N" variant suffix from a character name (e.g. "Adelina 2" -> "Adelina").
// Multi-word names like "Hellgate Crocker" are left intact.
function baseCharName(name) {
  return String(name).replace(/\s+\d+$/, "");
}

// Group characters by their base form. K78 entries carry an explicit
// variant_group from the existing preview base-name grouping; preview-only
// fallback entries still use their trailing " N" suffix.
function characterGroupKey(c) {
  return c.variant_group || baseCharName(c.name);
}

// Sort variants so the base roster form is first, followed by later roster
// numbers and hidden forms. Preview fallback entries keep their suffix order.
function sortCharacterVariants(a, b) {
  const aHasRoster = a.roster_number != null;
  const bHasRoster = b.roster_number != null;
  if (aHasRoster && bHasRoster && Number(a.roster_number) !== Number(b.roster_number)) {
    return Number(a.roster_number) - Number(b.roster_number);
  }
  if (aHasRoster !== bHasRoster) return aHasRoster ? -1 : 1;
  const aSuffix = a.name.match(/\s+(\d+)$/);
  const bSuffix = b.name.match(/\s+(\d+)$/);
  if (!aSuffix && !bSuffix) return a.name.localeCompare(b.name);
  if (!aSuffix) return -1;
  if (!bSuffix) return 1;
  return Number(aSuffix[1]) - Number(bSuffix[1]);
}

// Hero roster category. category_key is preferred; rows with only the display
// category still get the matching key (for example "Scout" -> "scout").
function heroCategory(c) {
  const rawLabel = c && c.category ? String(c.category).trim() : "";
  const rawKey = c && c.category_key ? String(c.category_key).trim().toLowerCase() : "";
  const key = rawKey || (rawLabel ? rawLabel.toLowerCase().replace(/[^a-z0-9]+/g, "-") : "unknown");
  const label = rawLabel || (rawKey ? rawKey.charAt(0).toUpperCase() + rawKey.slice(1) : "");
  return { key, label };
}

// Roster label (#018) for a hero row; empty when the row has no roster number.
function rosterBadgeText(c) {
  if (!c || c.roster_number == null) return "";
  return c.roster_label || `#${String(c.roster_number).padStart(3, "0")}`;
}

// True when a hero row is in the Scout category (scouted, not recruited).
function isScoutCharacter(c) {
  return heroCategory(c).key === "scout";
}

// Tag for a multi-variant base-name group when at least one variant is
// scouted. The title names the scouted variant(s) and their roster number.
function scoutVariantBadgeHtml(chars) {
  const list = Array.isArray(chars) ? chars : [];
  if (list.length < 2) return "";
  const scouts = list.filter(isScoutCharacter);
  if (!scouts.length) return "";
  const names = scouts.map((v) => {
    const roster = rosterBadgeText(v);
    return roster ? `${v.name} (${roster})` : v.name;
  });
  const title = `${scouts.length === 1 ? "Scouted variant" : "Scouted variants"}: ${names.join(", ")}`;
  const label = scouts.length === 1 ? "Scout variant" : `${scouts.length} Scout variants`;
  return `<span class="badge k78-scout-variant" title="${esc(title)}">${esc(label)}</span>`;
}

// Group character entries by base form. Returns one entry per base with all
// variants listed underneath, sorted so the base form is first.
function groupCharactersByBase() {
  const groups = new Map();
  for (const c of DB.characters) {
    const key = characterGroupKey(c);
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(c);
  }
  return [...groups.entries()].map(([key, chars]) => {
    chars.sort(sortCharacterVariants);
    const rep = chars[0];
    return {
      baseName: rep.name,
      groupKey: key,
      name: rep.name,
      code: rep.code,
      icon: rep.icon,
      asset_key: rep.asset_key,
      id: rep.id,
      category: rep.category || "",
      characters: chars,
      variantCount: chars.length,
    };
  }).sort((a, b) => a.baseName.localeCompare(b.baseName));
}

function itemSearchText(it) {
  const parts = [
    it.id, it.name, it.name_en, it.name_ko, it.type, it.category, it.rarity,
    it.baseName, it.base_name, it.source_note,
  ];
  for (const source of it.drops_from || []) {
    if (typeof source === "string") parts.push(source);
    else if (source && typeof source === "object") parts.push(source.id, source.name, source.monster);
  }
  return parts.filter((v) => v != null && v !== "").join(" ").toLowerCase();
}

function monsterSearchText(m) {
  const parts = [
    m.id, m.name, m.name_en, m.grade, m.level, m.category, m.baseName,
  ];
  const nativeLocs = nativeMapsForMonster(m.id);
  if (nativeLocs.length) {
    // Native K77 memberships replace legacy map names so search matches the
    // same map rosters shown in map detail.
    for (const loc of nativeLocs) {
      parts.push(loc.mapName, loc.variant, loc.worldKey);
      const appMap = loc.mapId ? byId.map.get(loc.mapId) : null;
      if (appMap) parts.push(appMap.name_en, appMap.name, appMap.area_en, appMap.area, mapGroupName(appMap));
    }
    return parts.filter((v) => v != null && v !== "").join(" ").toLowerCase();
  }
  for (const loc of m.map_locations || []) parts.push(loc);
  for (const loc of m.verified_map_locations || []) {
    parts.push(loc.map_name_en, loc.collection_region_name_en, loc.map_world_key, loc.region_name, loc.world_key);
  }
  const mm = MONSTER_MAP_LOOKUP[m.id] || {};
  for (const loc of [...(mm.verified_locations || []), ...(mm.inferred_locations || [])]) {
    parts.push(loc.region_name, loc.world_key, loc.spawn_table, loc.map_name_en);
  }
  return parts.filter((v) => v != null && v !== "").join(" ").toLowerCase();
}

function mapSearchText(mp) {
  const weeklyDay = weeklyDungeonForWorld(mp.world_key);
  // Weekly halls are not part of the Dungeon region for search: hide the raw
  // area and world key (WORLD_WEEKLYDUNGEON*) so a "Dungeon" search does not
  // pull Hero Trials back into the Maps results.
  const parts = [
    mp.name, mp.name_en, mp.name_ko, mp.floor, mp.description_en, mapGroupName(mp),
  ];
  if (weeklyDay) {
    parts.push(weeklyDay.hall_name, weeklyDay.day_name, weeklyDay.day_key, "Hero Trials");
  } else {
    parts.push(mp.id, mp.area, mp.area_en, mp.region, mp.world_key);
  }
  const native = NATIVE_MAP_SPAWNS[mp.world_key] || null;
  if (native) {
    for (const nm of native.monsters || []) {
      const mon = byId.monster.get(Number(nm.monster_id)) || byId.monster.get(String(nm.monster_id));
      parts.push(nm.name, nm.monster_id);
      if (mon) parts.push(mon.name, mon.id);
    }
    return parts.filter((v) => v != null && v !== "").join(" ").toLowerCase();
  }
  const meta = MAP_META[mp.world_key] || {};
  const monsterIds = new Set([
    ...(meta.monster_ids || []), ...(meta.verified_monster_ids || []),
    ...(meta.patch_inferred_monster_ids || []),
  ]);
  for (const vm of mp.verified_monsters || []) {
    const id = vm && vm.id != null ? vm.id : vm;
    monsterIds.add(Number(id));
  }
  for (const id of monsterIds) {
    const mon = byId.monster.get(Number(id)) || byId.monster.get(id);
    if (mon) parts.push(mon.name, mon.id);
  }
  return parts.filter((v) => v != null && v !== "").join(" ").toLowerCase();
}

function characterSearchText(g) {
  const parts = [g.baseName, g.groupKey, g.code, g.id, g.category];
  for (const c of g.characters || [g]) {
    parts.push(
      c.id, c.code, c.name, c.preview_name, c.category, c.category_key,
      c.job, c.attack, c.gender, c.roster_label, c.roster_number, c.bio,
    );
    for (const st of c.stances || []) {
      parts.push(st.index, st.code, st.name, st.desc);
      if (st.role_ratings) {
        Object.values(st.role_ratings).forEach((v) => parts.push(v));
      }
      for (const sk of st.skills || []) parts.push(sk.index, sk.code, sk.name);
    }
  }
  return parts.filter((v) => v != null && v !== "").join(" ").toLowerCase();
}

function currentList() {
  const t0 = performance.now();
  if (isCollectionView()) {
    SEARCH_BENCHMARK.record("filter", performance.now() - t0);
    return [];
  }
  const cached = _getCachedList();
  if (cached) {
    SEARCH_BENCHMARK.record("filter", performance.now() - t0);
    return cached;
  }

  if (currentSection === "monsters" && monsterSubView === "farm") {
    let list = farmFilteredRows();
    const fs = filters.sort;
    if (fs === "drop") list = [...list].sort((a, b) => farmBestDropRate(b, filters.search) - farmBestDropRate(a, filters.search) || (b.drop_count || 0) - (a.drop_count || 0) || a.name.localeCompare(b.name));
    else if (fs === "exp") list = [...list].sort((a, b) => b.exp - a.exp || a.name.localeCompare(b.name));
    else if (fs === "hp") list = [...list].sort((a, b) => b.max_hp - a.max_hp || a.name.localeCompare(b.name));
    else if (fs === "level") list = [...list].sort((a, b) => a.level - b.level || b.exp_per_hp - a.exp_per_hp);
    else if (fs === "name") list = [...list].sort((a, b) => a.name.localeCompare(b.name));
    else list = [...list].sort((a, b) => b.exp_per_hp - a.exp_per_hp || b.exp - a.exp || a.name.localeCompare(b.name));
    _setCachedList(list);
    SEARCH_BENCHMARK.record("filter", performance.now() - t0);
    return list;
  }
  if (currentSection === "monsters" && monsterSubView === "bosses") {
    const bq = filters.search.trim().toLowerCase();
    let list = bossList();
    if (bq) list = list.filter((b) => bossSearchText(b).includes(bq));
    const bs = filters.sort;
    if (bs === "name") list = [...list].sort((a, b) => a.name.localeCompare(b.name));
    else if (bs === "hp") list = [...list].sort((a, b) => ((b.stats || {}).max_hp || 0) - ((a.stats || {}).max_hp || 0));
    else if (bs === "exp") list = [...list].sort((a, b) => ((b.stats || {}).exp || 0) - ((a.stats || {}).exp || 0));
    else list = [...list].sort((a, b) => (a.level || 0) - (b.level || 0) || a.name.localeCompare(b.name));
    _setCachedList(list);
    SEARCH_BENCHMARK.record("filter", performance.now() - t0);
    return list;
  }
  const q = filters.search.trim().toLowerCase();
  let list;
  if (currentSection === "items") {
    if (itemSubView === "sets") {
      list = gameSetList();
      if (filters.f3) list = list.filter((x) => gameSetRarity(x) === filters.f3);
    } else if (itemSubView === "crafting") {
      list = craftMode === "items" ? craftedOnlyItems() : ((DB.crafting && DB.crafting.recipes) || []);
    } else if (itemSubView === "enhance") {
      list = enhanceEntries();
      if (filters.f1 === "ladders") list = list.filter((x) => x.kind === "ladder");
      else if (filters.f1 === "linked") list = list.filter((x) => x.kind === "ladder" && (x.ladder.attached_count || 0) > 0);
      else if (filters.f1 === "upgrades") list = list.filter((x) => x.kind === "upgrade");
    } else {
      list = DB.items;
    }
    if (itemSubView === "items") {
      if (filters.f1) list = list.filter((x) => x.type === filters.f1);
      if (filters.f2) list = list.filter((x) => x.category === filters.f2);
      if (filters.f3) list = list.filter((x) => x.rarity === filters.f3);
      if (filters.droppableOnly) list = list.filter((x) => (x.drops_from || []).length > 0);
      if (filters.itemSetOnly) { const ids = itemSetIdSet(); list = list.filter((x) => ids.has(String(x.id))); }
      if (filters.itemCraftableOnly) { const ids = itemCraftableIdSet(); list = list.filter((x) => ids.has(String(x.id))); }
      if (filters.itemEnhanceableOnly) { const ids = itemEnhanceableIdSet(); list = list.filter((x) => ids.has(String(x.id))); }
      if (!filters.showCodex) list = list.filter((x) => !x.is_codex_piece && x.category !== "Monster Piece");
    } else if (itemSubView === "crafting") {
      if (craftMode !== "items" && filters.f1) list = list.filter((x) => x.main_type === filters.f1);
      if (craftMode !== "items" && filters.f2) list = list.filter((x) => x.sub_type === filters.f2);
    }
  } else if (currentSection === "monsters") {
    list = monsterView && monsterView.length ? monsterView : DB.monsters;
    if (filters.f1) list = list.filter((x) => x.grade === filters.f1);
    if (filters.f2 === "equipment") list = list.filter((x) => hasType(x.id, "equipment"));
    if (filters.f2 === "codex") list = list.filter((x) => hasType(x.id, "codex"));
    if (!filters.showZero) list = list.filter((x) => !x.zero_loot); // hide 0-drop mobs by default
    if (filters.verifiedSpawnsOnly) {
      list = list.filter((x) => (x.verified_map_locations || []).length > 0 || ((MONSTER_MAP_LOOKUP[x.id] || {}).verified_locations || []).length > 0 || nativeMapsForMonster(x.id).length > 0);
    }
  } else if (currentSection === "characters") {
    list = groupCharactersByBase();
  } else if (currentSection === "maps") {
    list = visibleMaps();
    if (filters.f1) list = list.filter((x) => mapGroupName(x) === filters.f1);
    if (filters.f2) list = list.filter((x) => mapTypeInfo(x).key === filters.f2);
    const levelMin = mapFilterLevelValue(filters.mapLevelMin);
    const levelMax = mapFilterLevelValue(filters.mapLevelMax);
    if (levelMin != null || levelMax != null) {
      list = list.filter((x) => {
        const range = mapRecommendedLevelForMap(x);
        if (!range) return false;
        if (levelMin != null && range.max < levelMin) return false;
        if (levelMax != null && range.min > levelMax) return false;
        return true;
      });
    }
    if (filters.hasBoss) list = list.filter((x) => mapFieldBossEntries(x).length > 0);
    if (filters.verifiedSpawnsOnly) {
      list = list.filter((x) => (x.verified_monsters || []).length > 0 || mapStats(x).verifiedCount > 0 || Boolean(NATIVE_MAP_SPAWNS[x.world_key]) || Boolean((K68_BY_WORLD_KEY[x.world_key] || {}).spawns && K68_BY_WORLD_KEY[x.world_key].spawns.length));
    }
  } else {
    list = [];
  }
  if (q) {
    const qLower = q.toLowerCase();
    if (currentSection === "items" && itemSubView === "sets") {
      list = list.filter((x) => gameSetSearchText(x).includes(qLower));
    } else if (currentSection === "items" && itemSubView === "crafting") {
      list = list.filter((x) => (craftMode === "items" ? craftedItemSearchText(x) : craftSearchText(x)).includes(qLower));
    } else if (currentSection === "items" && itemSubView === "enhance") {
      list = list.filter((x) => enhanceSearchText(x).includes(qLower));
    } else if (currentSection === "characters") {
      list = list.filter((x) => characterSearchText(x).includes(qLower));
    } else if (currentSection === "items") {
      list = list.filter((x) => itemSearchText(x).includes(qLower));
    } else if (currentSection === "monsters") {
      list = list.filter((x) => monsterSearchText(x).includes(qLower));
    } else if (currentSection === "maps") {
      list = list.filter((x) => mapSearchText(x).includes(qLower));
    }
  }
  const s = filters.sort;
  if (currentSection === "items" && itemSubView === "items") {
    if (s === "rarity") list = [...list].sort((a, b) => (RARITY_RANK[b.rarity] || 0) - (RARITY_RANK[a.rarity] || 0) || a.name.localeCompare(b.name));
    else if (s === "drops") list = [...list].sort((a, b) => (b.drops_from || []).length - (a.drops_from || []).length);
    else list = [...list].sort((a, b) => a.name.localeCompare(b.name));
  } else if (currentSection === "items" && itemSubView === "sets") {
    if (s === "rarity") list = [...list].sort((a, b) => (RARITY_RANK[gameSetRarity(b)] || 0) - (RARITY_RANK[gameSetRarity(a)] || 0) || String(a.label || "").localeCompare(String(b.label || "")));
    else if (s === "pieces") list = [...list].sort((a, b) => (b.piece_count || 0) - (a.piece_count || 0) || String(a.label || "").localeCompare(String(b.label || "")));
    else if (s === "index") list = [...list].sort((a, b) => Number(a.set_index) - Number(b.set_index));
    else list = [...list].sort((a, b) => String(a.label || "").localeCompare(String(b.label || "")));
  } else if (currentSection === "items" && itemSubView === "crafting" && craftMode === "items") {
    if (s === "rarity") list = [...list].sort((a, b) => (RARITY_RANK[b.rarity] || 0) - (RARITY_RANK[a.rarity] || 0) || String(a.name || "").localeCompare(String(b.name || "")));
    else if (s === "recipes") list = [...list].sort((a, b) => (b.produced_by || []).length - (a.produced_by || []).length || String(a.name || "").localeCompare(String(b.name || "")));
    else list = [...list].sort((a, b) => String(a.name || "").localeCompare(String(b.name || "")));
  } else if (currentSection === "items" && itemSubView === "crafting") {
    if (s === "sequence") list = [...list].sort((a, b) => a.sequence - b.sequence || a.craft_index - b.craft_index);
    else if (s === "cost") list = [...list].sort((a, b) => (b.price_value || 0) - (a.price_value || 0) || craftOutputName(a).localeCompare(craftOutputName(b)));
    else list = [...list].sort((a, b) => craftOutputName(a).localeCompare(craftOutputName(b)) || a.craft_index - b.craft_index);
  } else if (currentSection === "items" && itemSubView === "enhance") {
    const titleOf = (e) => e.kind === "ladder"
      ? `${(e.ladder.main_label || e.ladder.main_enum || "Unresolved stat")} ${String(e.index)}`
      : `${(e.upgrade.base && e.upgrade.base.name) || "Item " + (e.upgrade.base ? e.upgrade.base.id : "")} ${String(e.index)}`;
    if (s === "items") {
      list = [...list].sort((a, b) => {
        const av = a.kind === "ladder" ? (a.ladder.attached_count || 0) : -1;
        const bv = b.kind === "ladder" ? (b.ladder.attached_count || 0) : -1;
        return bv - av || a.kind.localeCompare(b.kind) || Number(a.index) - Number(b.index);
      });
    } else if (s === "index") {
      list = [...list].sort((a, b) => a.kind.localeCompare(b.kind) || Number(a.index) - Number(b.index));
    } else {
      list = [...list].sort((a, b) => a.kind.localeCompare(b.kind) || titleOf(a).localeCompare(titleOf(b)) || Number(a.index) - Number(b.index));
    }
  } else if (currentSection === "items") {
    list = [...list].sort((a, b) => a.name.localeCompare(b.name));
  } else if (currentSection === "monsters") {
    if (s === "level") list = [...list].sort((a, b) => a.level - b.level);
    else if (s === "drops") list = [...list].sort((a, b) => (b.drops || []).length - (a.drops || []).length);
    else list = [...list].sort((a, b) => a.name.localeCompare(b.name));
  } else if (currentSection === "maps") {
    if (s === "area") list = [...list].sort((a, b) => mapGroupName(a).localeCompare(mapGroupName(b)) || a.name.localeCompare(b.name));
    else list = [...list].sort((a, b) => a.name.localeCompare(b.name));
  } else if (currentSection === "characters") {
    list = [...list].sort((a, b) => a.baseName.localeCompare(b.baseName));
  }
  _setCachedList(list);
  SEARCH_BENCHMARK.record("filter", performance.now() - t0);
  return list;
}

function sectionViewTitle() {
  if (isCollectionView()) return collectionBookTitle();
  if (currentSection === "items" && itemSubView === "enhance") return "Enhancement";
  if (currentSection === "monsters" && monsterSubView === "farm") return "Farm finder";
  const sub = currentSection === "items" ? itemSubView
    : currentSection === "monsters" ? monsterSubView
      : currentSection === "characters" ? characterSubView : null;
  const labels = SUBVIEW_LABELS[currentSection] || {};
  if (sub && labels[sub]) return labels[sub];
  return SECTIONS[currentSection];
}

// Keep the page heading and the window title in sync with the active view.
function syncViewTitles() {
  const heading = $("#section-title");
  if (heading) heading.textContent = sectionViewTitle();
  if (typeof document !== "undefined") {
    document.title = isPetCollectionView() ? `Pet Collection · ${APP_DOCUMENT_TITLE}` : APP_DOCUMENT_TITLE;
  }
}

function subFor(section, n, list) {
  if (isCollectionView()) return collectionSubText();
  if (section === "items") {
    if (itemSubView === "sets") return `${n} game equipment set${n === 1 ? "" : "s"} · local PatchTable equipment + set-effect tables`;
    if (itemSubView === "crafting" && craftMode === "items") return `${n} crafted item${n === 1 ? "" : "s"} · K79 crafting, K82 exact-ID base stats when matched`;
    if (itemSubView === "crafting") return `${n} crafting recipe${n === 1 ? "" : "s"} · from PatchTable cCraftTable`;
    if (itemSubView === "enhance") {
      const ladderCount = list.filter((x) => x.kind === "ladder").length;
      const upgradeCount = list.length - ladderCount;
      return `${n} enhancement entr${n === 1 ? "y" : "ies"} · ${ladderCount} ladder${ladderCount === 1 ? "" : "s"} + ${upgradeCount} artifact upgrade${upgradeCount === 1 ? "" : "s"}`;
    }
    return `${n} item${n === 1 ? "" : "s"} · Granado Espada M`;
  }
  if (section === "monsters" && monsterSubView === "farm") {
    const w = farmWindow(farmLevel);
    if (farmMode === "item") {
      const q = filters.search.trim();
      const dropPart = q ? ` matching “${q}”` : " with drops";
      const where = farmMapFilter ? ` on ${farmMapFilter.name} · all levels` : ` in Lv ${w.min}–${w.max} · ±${w.radius}`;
      return `${n} Normal monster${n === 1 ? "" : "s"}${dropPart}${where} · ranked by best drop rate`;
    }
    if (farmMapFilter) return `${n} Normal monster${n === 1 ? "" : "s"} on ${farmMapFilter.name} · all levels · ranked by EXP ÷ HP`;
    return `${n} Normal monster${n === 1 ? "" : "s"} in Lv ${w.min}–${w.max} · ranked by EXP ÷ HP`;
  }
  if (section === "monsters" && monsterSubView === "bosses") return `${n} Field Boss${n === 1 ? "" : "es"} · native map, spawn point, loot and stats`;
  if (section === "monsters") return `${n} monster${n === 1 ? "" : "s"} · with loot data`;
  if (section === "characters") {
    if (DB.heroDataMode === "k78") {
      const shownHeroes = Array.isArray(list)
        ? list.reduce((sum, g) => sum + (Number(g.variantCount) || 1), 0)
        : DB.characters.length;
      return `${n} base-name group${n === 1 ? "" : "s"} · ${shownHeroes} K78 roster hero${shownHeroes === 1 ? "" : "es"}`;
    }
    return `${n} character${n === 1 ? "" : "s"} · grouped by base name`;
  }
  if (section === "maps") return `${n} map${n === 1 ? "" : "s"} · grouped by area`;
  return `${n} entries`;
}

function emptyState(tab) {
  if (tab === "sets") {
    return `<div class="empty-state" style="grid-column:1/-1"><div class="big">📦</div>
      <div>No equipment sets are available in the loaded data.</div></div>`;
  }
  return `<div class="empty-state" style="grid-column:1/-1"><div class="big">🔍</div><div>No results match your filters.</div></div>`;
}

// Quick category chips on the Items list. They set the same type/category filters
// as the Filter selects, so the two controls always agree.
const ITEM_QUICK_CHIPS = [
  { label: "All", f1: "", f2: "" },
  { label: "Equipment", f1: "Equipment", f2: "" },
  { label: "Weapons", f1: "Equipment", f2: "Weapon" },
  { label: "Armor", f1: "Equipment", f2: "Armor" },
  { label: "Materials", f1: "Etc", f2: "Material" },
  { label: "Consumables", f1: "Consumable", f2: "" },
];
function itemQuickChipActive(chip) {
  const f1 = String(filters.f1 || "");
  const f2 = String(filters.f2 || "");
  if (!chip.f1 && !chip.f2) return !f1 && !f2;
  return f1 === chip.f1 && f2 === chip.f2;
}
function itemQuickChipsHtml() {
  return ITEM_QUICK_CHIPS.map((chip) => {
    const active = itemQuickChipActive(chip);
    return `<button type="button" class="item-cat-chip${active ? " active" : ""}" data-act="item-cat" data-f1="${esc(chip.f1)}" data-f2="${esc(chip.f2)}" aria-pressed="${active}">${esc(chip.label)}</button>`;
  }).join("");
}

function itemsListHtml(list) {
  const chips = `<div class="item-cat-chips" role="group" aria-label="Quick item categories">${itemQuickChipsHtml()}</div>`;
  if (!list.length) return chips + emptyState("items");
  // Large list paging: render a first page of rows and let the user load more.
  const searchEl = document.getElementById("search");
  const sig = JSON.stringify(filters) + "|" + (searchEl && searchEl.value ? searchEl.value : "");
  if (sig !== itemPageSig) { itemPageSig = sig; itemPageLimit = ITEM_PAGE_SIZE; }
  const shown = list.slice(0, itemPageLimit);
  const remaining = list.length - shown.length;
  let html = chips + shown.map(itemRow).join("");
  if (remaining > 0) {
    html += `<div class="list-more"><span>Showing ${shown.length} of ${list.length} items</span><button type="button" class="btn sm ghost" data-act="items-show-more">Show more items (${remaining} remaining)</button></div>`;
  }
  return html;
}

function render() {
  syncViewTitles();
  if (currentSection === "home") {
    renderHome();
    return;
  }
  refreshFilterUi();
  const grid = $("#grid");
  const list = currentList();
  const monsterBrowse = monsterRegionActive();
  const monsterRegionIndex = monsterBrowse && !monsterShowAll && !monsterRegion && list.length > 0;
  // Region cards are ordered by monster count, so hide the monster Sort control on the index (no inert control).
  const collView = isCollectionView();
  const sortSel = document.getElementById("fSort");
  if (sortSel) sortSel.hidden = monsterRegionIndex || collView;
  const displayList = monsterBrowse && monsterRegion ? list.filter((m) => monsterInRegion(m, monsterRegion)) : list;
  grid.classList.remove("grid--characters", "grid--regions", "grid--rows", "grid--monster-regions", "grid--farm", "grid--bosses", "coll-grid");
  grid.classList.toggle("grid--farm", currentSection === "monsters" && monsterSubView === "farm");
  grid.classList.toggle("grid--bosses", currentSection === "monsters" && monsterSubView === "bosses");
  grid.classList.toggle("grid--characters", currentSection === "characters" && !collView);
  grid.classList.toggle("grid--regions", currentSection === "maps");
  grid.classList.toggle("grid--rows", (currentSection === "items" && itemSubView === "items")
    || (currentSection === "monsters" && monsterSubView === "monsters" && !monsterRegionIndex));
  grid.classList.toggle("grid--monster-regions", monsterRegionIndex);
  grid.classList.toggle("grid--compare-mode", currentSection === "characters" && Boolean(heroCompare.picking));
  syncHeroCompareUi();
  const charSubNav = $("#character-sub-nav");
  if (charSubNav) {
    charSubNav.hidden = currentSection !== "characters";
    if (!charSubNav.hidden) [...charSubNav.querySelectorAll(".sub-btn")].forEach((b) => b.classList.toggle("active", b.dataset.sub === characterSubView));
  }
  const subNav = $("#sub-nav");
  if (subNav) {
    subNav.hidden = currentSection !== "items";
    const monsterSubNav = $("#monster-sub-nav");
    if (monsterSubNav) {
      monsterSubNav.hidden = currentSection !== "monsters";
      if (!monsterSubNav.hidden) [...monsterSubNav.querySelectorAll(".sub-btn")].forEach((b) => b.classList.toggle("active", b.dataset.sub === monsterSubView));
    }
    if (!subNav.hidden) {
      [...subNav.querySelectorAll(".sub-btn")].forEach((b) =>
        b.classList.toggle("active", b.dataset.sub === itemSubView));
    }
  }
  const sub = $("#section-sub"); if (sub) sub.textContent = subFor(currentSection, displayList.length, displayList);
  if (collView) {
    grid.classList.add("coll-grid");
    grid.innerHTML = collectionViewHtml();
    return;
  }
  if (currentSection === "monsters" && monsterSubView === "farm") {
    grid.innerHTML = farmViewHtml(list);
    return;
  }
  if (currentSection === "monsters" && monsterSubView === "bosses") {
    grid.innerHTML = bossViewHtml(list);
    return;
  }
  if (currentSection === "items" && itemSubView === "crafting") {
    grid.innerHTML = craftedItemsBarHtml() + (list.length ? list.map(craftMode === "items" ? craftedItemCard : craftCard).join("") : emptyState("crafting"));
    return;
  }
  if (currentSection === "items" && itemSubView === "enhance") {
    if (!k85Data() && !list.length) {
      grid.innerHTML = '<div class="empty-state" style="grid-column:1/-1"><div class="big">⚒</div><div>Enhancement export not loaded. Run the K85 pipeline builders.</div></div>';
      return;
    }
    grid.innerHTML = enhanceGridHtml(list);
    return;
  }
  const isGameSetsView = currentSection === "items" && itemSubView === "sets";
  if (!list.length) {
    if (currentSection === "items" && itemSubView === "items") {
      grid.innerHTML = itemsListHtml([]);
      return;
    }
    grid.innerHTML = (isGameSetsView && !gameSetList().length) ? emptyState("sets") : emptyState(currentSection);
    return;
  }
  if (currentSection === "monsters" && monsterSubView === "monsters") {
    if (monsterRegionIndex) {
      const groups = monsterRegionGroups(list);
      const label = `${list.length} monster${list.length === 1 ? "" : "s"} in ${groups.length} region group${groups.length === 1 ? "" : "s"}`;
      grid.innerHTML = monsterBrowseBarHtml(label, { showAll: true, allCount: list.length })
        + groups.map(monsterRegionCardHtml).join("");
      return;
    }
    if (!monsterBrowse) {
      grid.innerHTML = monsterBrowseBarHtml(`${list.length} result${list.length === 1 ? "" : "s"} across all regions`, { showRegions: true })
        + list.map(monsterRow).join("");
      return;
    }
    if (monsterRegion) {
      const label = `${monsterRegion} · ${displayList.length} monster${displayList.length === 1 ? "" : "s"}`;
      grid.innerHTML = monsterBrowseBarHtml(label, { showRegions: true, showAll: true, allCount: list.length })
        + (displayList.length ? displayList.map(monsterRow).join("") : emptyState(currentSection));
      return;
    }
    grid.innerHTML = monsterBrowseBarHtml(`All monsters · ${list.length}`, { showRegions: true })
      + list.map(monsterRow).join("");
    return;
  }
  if (currentSection === "items" && itemSubView === "items") {
    grid.innerHTML = itemsListHtml(list);
    return;
  }
  if (currentSection === "maps") {
    grid.innerHTML = groupMapsByArea(list).map(mapRegionCard).join("");
    return;
  }
  const cardFn = (currentSection === "items" && itemSubView === "sets")
    ? gameSetCard
    : (currentSection === "items" && itemSubView === "crafting")
      ? craftCard
      : { items: itemCard, monsters: monsterCard, characters: characterCard, maps: mapCard }[currentSection];
  grid.innerHTML = list.map(cardFn).join("");
}

/* ---------------- Compact collection rows (default browse) ---------------- */
function futureRowBadgeHtml(reason) {
  const title = `Future Update (Lv.80+ content — ${reason})`;
  return `<span class="c-status c-status--future" title="${esc(title)}" aria-label="Future update (Lv.80+ content)">Future</span>`;
}

function itemRow(it) {
  const drops = (it.drops_from || []).length;
  const unreleased = isUnreleasedItem(it);
  const wished = owned.has(it.id);
  const meta = [it.type, it.category].filter(Boolean).map(esc).join(" · ");
  return `<div class="c-row r-${esc(it.rarity || "Normal")}" data-act="item" data-id="${esc(it.id)}" role="button" tabindex="0" title="${esc(it.name)} · ID ${esc(it.id)}">
    <div class="c-row-thumb">${iconInner("item", it.id, true)}</div>
    <div class="c-row-main">
      <div class="c-row-name">${esc(it.name)}${wished ? ' <span class="c-row-star" title="On wishlist" aria-label="On wishlist">★</span>' : ""}</div>
      <div class="c-row-meta">${it.rarity ? `<span class="c-row-rarity r-${esc(it.rarity)}">${esc(it.rarity)}</span>` : ""}${meta ? `<span>${meta}</span>` : ""}</div>
    </div>
    <div class="c-row-side">
      ${unreleased ? futureRowBadgeHtml("all drop sources are above the current Lv.80 cap") : ""}
      <span class="c-row-count">${drops} drop${drops === 1 ? "" : "s"}</span>
    </div>
  </div>`;
}

/* Monster grade labels and CSS class keys shared by rows, cards and map rosters. */
function monsterGradeLabel(grade) {
  const label = String(grade == null ? "" : grade).trim();
  if (!label) return "Unknown";
  return label.toLowerCase() === "fieldboss" ? "Field Boss" : label;
}
function monsterGradeKey(grade) {
  const key = monsterGradeLabel(grade).toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "");
  return key || "unknown";
}
function monsterGradeTagHtml(grade, extraClass) {
  const cls = (extraClass ? `${extraClass} ` : "grade-tag ") + `g-${monsterGradeKey(grade)}`;
  return `<span class="${cls}">${esc(monsterGradeLabel(grade))}</span>`;
}

function monsterRow(m) {
  const info = monsterRegionInfo(m);
  const drops = (m.drops || []).length;
  let status;
  if (isUnreleasedMonster(m)) status = futureRowBadgeHtml("not available at the current Lv.80 cap");
  else if (info.hasVerified) status = '<span class="c-status c-status--verified" title="Verified map or spawn data">Verified</span>';
  else if (info.hasInferred) status = '<span class="c-status c-status--inferred" title="Patch table join; medium/low confidence">Inferred</span>';
  else status = '<span class="c-status c-status--unresolved" title="No verified or inferred map location">Unresolved</span>';
  return `<div class="c-row c-row--monster g-${monsterGradeKey(m.grade)}" data-act="monster" data-id="${esc(m.id)}" data-merged="1" role="button" tabindex="0" title="${esc(m.name)} · ID ${esc(m.id)}">
    <div class="c-row-thumb">${iconInner("monster", m.id, true)}</div>
    <div class="c-row-main">
      <div class="c-row-name">${esc(m.name)}</div>
      <div class="c-row-meta"><span>Lv ${esc(m.level)}</span>${m.grade ? monsterGradeTagHtml(m.grade) : ""}</div>
    </div>
    <div class="c-row-side">
      ${status}
      <span class="c-row-count">${drops} drop${drops === 1 ? "" : "s"}</span>
    </div>
  </div>`;
}

/* ---------------- Cards ---------------- */
function itemCard(it) {
  const drops = (it.drops_from || []).length;
  const wishTag = owned.has(it.id) ? '<span class="owned-tag">★ wishlist</span>' : "";
  const setBadges = gameSetBadge(it.id);
  const sourceTag = it.source_verified
    ? ""
    : '<span class="badge evidence-source-unverified" title="No acquisition source confirmed in local data">Source unverified</span>';
  return `<div class="card r-${esc(it.rarity || "Normal")}" data-act="item" data-id="${it.id}">
    <div class="card-top">${thumbItem(it.id)}<div class="card-name" title="${esc(it.name)}">${esc(it.name)}</div></div>
    <div class="card-tags">
      <span class="badge rarity ${esc(it.rarity)}">${esc(it.rarity)}</span>
      <span class="badge">${esc(it.type || "")}</span>
      <span class="badge">${esc(it.category || "")}</span>
      ${sourceTag}
      ${setBadges}
      ${isUnreleasedItem(it) ? '<span class="badge unreleased" title="Future Update (Lv.80+ content — all drop sources are above current Lv.80 cap)">Future Update (Lv.80+)</span>' : ""}
    </div>
    ${equipmentBaseStatsCardLine(it.id)}
    <div class="card-foot"><span class="drops-pill">${drops} drop${drops === 1 ? "" : "s"}</span>${wishTag}</div>
  </div>`;
}

function monsterCard(m) {
  const drops = (m.drops || []).length;
  const hasCodex = hasType(m.id, "codex");
  const mmEntry = MONSTER_MAP_LOOKUP[m.id] || {};
  const hasNativeMap = nativeMapsForMonster(m.id).length > 0;
  const hasVerifiedSpawn = hasNativeMap || (m.verified_map_locations || []).length > 0 || (mmEntry.verified_locations || []).length > 0;
  const hasInferredSpawn = !hasNativeMap && (mmEntry.inferred_locations || []).length > 0;
  let rateBadge;
  if (m.zero_loot) {
    rateBadge = '<span class="badge loot-confirmed-empty" title="No drops recorded in the local full drop CSV for this monster ID — not proof that it drops nothing">no recorded drops</span>';
  } else if (drops === 0) {
    rateBadge = '<span class="badge loot-data-unavailable" title="Loot data not yet available for this monster — not confirmed empty">loot n/a</span>';
  } else {
    const rates = Object.values(m.drop_rates || {}).filter((v) => v != null);
    if (rates.length) {
      const best = Math.max(...rates);
      const cls = best >= 50 ? "high" : best >= 5 ? "mid" : "low";
      rateBadge = `<span class="drop-rate-badge ${cls}" title="${rates.length} drop rate${rates.length === 1 ? "" : "s"} tracked">best ${fmtPct(best)} · ${rates.length} tracked</span>`;
    } else {
      rateBadge = '<span class="badge loot-data-unavailable" title="Drop rates not yet tracked for this monster">rates n/a</span>';
    }
  }
  return `<div class="card g-${monsterGradeKey(m.grade)}" data-act="monster" data-id="${m.id}" data-merged="1">
    <div class="card-top">${thumbMonster(m.id)}
      <div class="card-name" title="${esc(m.name)}">${esc(m.name)}</div>
    </div>
    <div class="card-tags">
      <span class="badge">Lv ${esc(m.level)}</span>${monsterGradeTagHtml(m.grade, "badge grade-badge")}
      <span class="badge monster-id">ID ${m.id}</span>
      ${hasCodex ? '<span class="badge" style="color:var(--accent-2)">codex</span>' : ""}
      ${hasVerifiedSpawn ? '<span class="badge evidence-verified" title="Verified spawn data (Monster Collection screenshot or local spawn table)">Verified</span>' : ""}
      ${!hasVerifiedSpawn && hasInferredSpawn ? '<span class="badge evidence-inferred" title="Patch table join; medium/low confidence">Inferred</span>' : ""}
      ${!hasVerifiedSpawn && !hasInferredSpawn ? '<span class="badge evidence-unresolved" title="No verified or inferred map location">Unresolved</span>' : ""}
      ${isUnreleasedMonster(m) ? '<span class="badge unreleased" title="Future Update (Lv.80+ content — not available at current Lv.80 cap)">Future Update (Lv.80+)</span>' : ""}
    </div>
    <div class="card-foot"><span class="drops-pill">${drops} loot item${drops === 1 ? "" : "s"}</span>${rateBadge}</div>
  </div>`;
}

function characterPortraitHtml(character) {
  const src = character.portrait || character.icon;
  if (src) {
    const fallback = character.portrait && character.icon ? ` data-fallback="${esc(character.icon)}"` : "";
    const onerror = fallback
      ? "if(this.dataset.fallback){this.src=this.dataset.fallback;this.removeAttribute('data-fallback');}else{this.style.display='none';this.nextElementSibling.style.display='flex';}"
      : "this.style.display='none'; this.nextElementSibling.style.display='flex'";
    return `<img class="portrait" src="${esc(src)}" alt="${esc(character.name)}" loading="lazy"${fallback} onerror="${onerror}"><span class="portrait-fallback">♙</span>`;
  }
  return '<span class="portrait-fallback" style="display:flex" aria-hidden="true">♙</span>';
}

function k78CharacterCard(g, rep) {
  const repCat = heroCategory(rep);
  const catKey = esc(repCat.key);
  const repRoster = rosterBadgeText(rep);
  const rosterBadge = repRoster
    ? `<span class="badge k78-roster">${esc(repRoster)}</span>`
    : '<span class="badge k78-hidden" title="No roster number in the local evidence">Hidden</span>';
  const role = [rep.job, rep.attack].filter(Boolean).join(" · ");
  const stanceCount = (rep.stances || []).length;
  const stanceBadge = stanceCount
    ? `<span class="badge k78-stance-count">${stanceCount} stance${stanceCount === 1 ? "" : "s"}</span>`
    : '<span class="badge k78-missing-badge" title="No local stance or skill rows">No stance data</span>';
  const bioBadge = rep.bio_missing
    ? '<span class="badge k78-missing-badge" title="No English bio in the local data">Bio missing</span>'
    : "";
  const cardElements = k78HeroElements(rep);
  const cardElementsHtml = cardElements.length ? `<div class="k78-card-elems">${k78ElementTagsHtml(cardElements)}</div>` : "";
  const comparePicking = currentSection === "characters" && Boolean(heroCompare.picking);
  const pickedIndex = comparePicking && Array.isArray(heroCompare.picked)
    ? heroCompare.picked.findIndex((pid) => String(pid) === String(rep.id))
    : -1;
  const comparePicked = pickedIndex >= 0;
  const comparePickBtn = comparePicking
    ? `<button type="button" class="k84-compare-pick-btn${comparePicked ? " active" : ""}" data-act="hero-compare-select" data-id="${esc(rep.id)}" aria-pressed="${comparePicked ? "true" : "false"}" title="${comparePicked ? "Remove this hero from the comparison" : "Select this hero for comparison"}">${comparePicked ? `Selected ${pickedIndex + 1}` : "Select"}</button>`
    : "";
  return `<div class="card character-card k78-character-card${comparePicking ? " k84-compare-selectable" : ""}${comparePicked ? " k84-compare-picked" : ""}" data-act="character" data-id="${esc(rep.id)}">
    ${comparePickBtn}
    <div class="portrait-wrap">${characterPortraitHtml(rep)}</div>
    <div class="card-name" title="${esc(g.baseName)}">${esc(g.baseName)}</div>
    <div class="k78-card-role">${role ? esc(role) : '<span class="k78-role-missing">Profile data missing</span>'}</div>
    ${cardElementsHtml}
    <div class="card-tags" style="margin-top:auto">
      <span class="badge k78-cat k78-cat--${catKey}">${esc(repCat.label || "Hero")}</span>
      ${rosterBadge}
      ${stanceBadge}
      ${g.variantCount > 1 ? `<span class="badge variant-badge">${g.variantCount} variants</span>` : ""}
      ${scoutVariantBadgeHtml(g.characters)}
      ${bioBadge}
    </div>
  </div>`;
}

function characterCard(g) {
  const rep = g.characters[0];
  if (Array.isArray(rep.stances)) return k78CharacterCard(g, rep);
  return `<div class="card character-card" data-act="character" data-id="${esc(rep.id)}">
    <div class="portrait-wrap">
      <img class="portrait" src="${esc(rep.icon)}" alt="${esc(rep.name)}" loading="lazy" onerror="this.style.display='none'; this.nextElementSibling.style.display='flex'">
      <span class="portrait-fallback">♙</span>
    </div>
    <div class="card-name" title="${esc(g.baseName)}">${esc(g.baseName)}</div>
    <div class="card-tags" style="margin-top:auto">
      <span class="badge char-code">${esc(rep.code)}</span>
      ${g.variantCount > 1 ? `<span class="badge variant-badge">${g.variantCount} variants</span>` : ""}
      <span class="badge source-unverified">Preview only</span>
    </div>
  </div>`;
}

function gameSetCard(s) {
  const bonuses = (s.bonuses || []).map((b) =>
    `<div class="gset-card-bonus"><span class="gset-bonus-tier">${esc(b.prefix || `${b.set_key} Set -`)}</span> ${esc((b.effects || []).map((e) => e.display_text || e.hud_text || "").join(" · "))}</div>`
  ).join("");
  const tierBadges = (s.bonus_keys || []).map((k) => `<span class="badge gset-tier-badge">${esc(k)} Set</span>`).join("");
  const offRule = (s.bonus_keys || []).some((k) => ![2, 4, 6].includes(k));
  const abovePieces = (s.tiers_above_piece_count || []).length > 0;
  const anomalyBadges = [
    s.piece_count === 1 ? '<span class="badge gset-warning-badge" title="Local data has a single unique member name for this SET_INDEX.">single piece</span>' : "",
    offRule ? '<span class="badge gset-warning-badge" title="One or more bonus tiers are outside the usual 2/4/6 thresholds.">tiers outside 2/4/6</span>' : "",
    abovePieces ? '<span class="badge gset-warning-badge" title="One or more bonus tiers are above the unique piece count.">tier above pieces</span>' : "",
  ].join("");
  const names = (s.pieces || []).map((p) => p.name);
  const preview = names.slice(0, 2).join(" · ") + (names.length > 2 ? ` · +${names.length - 2} more` : "");
  return `<div class="card gset-card r-${esc(gameSetRarityKey(s))}">
    <div class="gset-card-open" data-act="gset" data-id="${esc(s.set_index)}" role="button" tabindex="0" aria-label="Open set ${esc(s.set_index)} ${esc(s.label)}">
      <div class="gset-card-head">
        <div class="card-name">${esc(s.label)}</div>
        <span class="badge gset-code">Set ${esc(s.set_index)}</span>
      </div>
      <div class="card-tags">
        ${gameSetGradeBadge(s)}
        <span class="badge">${esc(s.piece_count)} piece${s.piece_count === 1 ? "" : "s"}</span>
        <span class="badge">${esc(s.equip_row_count)} item rows</span>
        ${gameSetDerivedBadge(s)}
        ${tierBadges}
        ${anomalyBadges}
      </div>
      <div class="gset-card-bonuses">${bonuses || '<div class="gset-card-empty">No bonus rows in cItemSetEffectTable.</div>'}</div>
      <div class="gset-card-members">${esc(preview)}</div>
    </div>
    ${gameSetWishlistButton(s)}
  </div>`;
}

/* ---------------- Crafting recipes (K79) ---------------- */
function craftItem(id) {
  const items = DB.crafting && DB.crafting.items;
  return items ? items[String(id)] || null : null;
}
function craftItemName(id) {
  const it = craftItem(id);
  return it && it.name ? it.name : `Unnamed item (ID ${id})`;
}
function craftVariant(id) {
  const it = craftItem(id);
  if (!it) return null;
  const bound = it.bound_type === "BOUND";
  return {
    label: bound ? "Bound" : "Unbound",
    slug: bound ? "bound" : "unbound",
    title: `bound_type ${it.bound_type || "UNKNOWN"} · auction_on ${it.auction_on ? "true" : "false"}`,
  };
}
function craftVariantBadge(id) {
  const v = craftVariant(id);
  if (!v) return "";
  return `<span class="badge craft-variant craft-variant--${v.slug}" title="${esc(v.title)}">${v.label}</span>`;
}
function craftResultDisplayOrder(rt) {
  return rt === "SUCCESS" ? 0 : rt === "GREAT" ? 1 : 2;
}
function craftResultLabel(rt) {
  return { SUCCESS: "Success", GREAT: "Great Success", FAIL: "Failure" }[rt] || rt;
}
function craftRatePct(raw) {
  const pct = Number(raw || 0) / 10000;
  return `${Number(pct.toFixed(2)).toLocaleString("en-US")}%`;
}
function craftPriceLabel(r) {
  if ((!r.price_type || r.price_type === "NONE") && !Number(r.price_value || 0)) return "No currency cost";
  const amount = Number(r.price_value || 0).toLocaleString("en-US");
  return `${amount} ${r.price_type || "NONE"}`;
}
function craftPrimaryOutput(r) {
  const outs = (r.outputs || []).slice().sort((a, b) => craftResultDisplayOrder(a.result_type) - craftResultDisplayOrder(b.result_type));
  return outs[0] || null;
}
function craftOutputName(r) {
  const out = craftPrimaryOutput(r);
  return out ? craftItemName(out.item_id) : `Craft #${r.craft_index}`;
}
function craftSearchText(r) {
  const parts = [String(r.craft_index), r.main_type, r.main_type_label, r.sub_type, r.sub_type_label,
    r.type_label, r.category, r.price_type, String(r.price_value || ""), r.require_type, String(r.require_value || "")];
  (r.outputs || []).forEach((o) => {
    const v = craftVariant(o.item_id);
    parts.push(String(o.item_id), craftItemName(o.item_id), craftResultLabel(o.result_type), v && v.label);
  });
  (r.materials || []).forEach((m) => {
    (m.item_ids || []).forEach((id) => {
      const v = craftVariant(id);
      parts.push(String(id), craftItemName(id), v && v.label);
    });
  });
  return parts.filter(Boolean).join(" ").toLowerCase();
}
function craftCard(r) {
  const out = craftPrimaryOutput(r);
  const outName = out ? craftItemName(out.item_id) : `Craft #${r.craft_index}`;
  const materialNames = (r.materials || []).map((m) => {
    const id = (m.item_ids || [])[0];
    return `${craftItemName(id)} ×${m.value}`;
  });
  const extraCount = materialNames.length - 3;
  const extraMats = extraCount > 0
    ? `<div class="craft-mat-row craft-mat-more">+${extraCount} more material${extraCount === 1 ? "" : "s"}</div>`
    : "";
  const rates = (r.outputs || []).slice()
    .sort((a, b) => craftResultDisplayOrder(a.result_type) - craftResultDisplayOrder(b.result_type))
    .map((o) => `${craftResultLabel(o.result_type)} ${craftRatePct(o.result_rate)}`).join(" · ");
  const guildBadge = r.category && r.category !== "NONE"
    ? `<span class="badge craft-guild" title="Guild crafting category">${esc(r.category.replace(/_/g, " "))}</span>` : "";
  return `<div class="card craft-card" data-act="craft" data-id="${r.craft_index}">
    <div class="card-top">${out ? thumbItem(out.item_id) : ""}<div style="min-width:0">
      <div class="card-name" title="${esc(outName)}">${esc(outName)}</div>
      <div class="craft-card-type">${esc(r.type_label || r.main_type_label || r.main_type)}</div>
    </div></div>
    <div class="card-tags">
      <span class="badge">${esc(craftPriceLabel(r))}</span>
      <span class="badge">${(r.materials || []).length} material${(r.materials || []).length === 1 ? "" : "s"}</span>
      ${guildBadge}
    </div>
    <div class="craft-mats">
      ${materialNames.slice(0, 3).map((line) => `<div class="craft-mat-row" title="${esc(line)}">${esc(line)}</div>`).join("")}
      ${extraMats}
    </div>
    <div class="card-foot"><span class="drops-pill" title="${esc(rates)}">${esc(rates)}</span><span class="craft-id">#${r.craft_index}</span></div>
  </div>`;
}
function openCraft(craftIndex) {
  const recipes = (DB.crafting && DB.crafting.recipes) || [];
  const r = recipes.find((x) => String(x.craft_index) === String(craftIndex));
  if (!r) return;
  const primary = craftPrimaryOutput(r);
  const outRows = (r.outputs || []).slice()
    .sort((a, b) => craftResultDisplayOrder(a.result_type) - craftResultDisplayOrder(b.result_type))
    .map((o) => {
      const count = o.result_min === o.result_max ? `${o.result_min}` : `${o.result_min}–${o.result_max}`;
      const name = craftItemName(o.item_id);
      const linkAttrs = craftItemClickAttrs(o.item_id);
      return `<div class="drop-row craft-item-row" ${linkAttrs}>
        <div class="d-thumb">${iconInner("item", o.item_id, true)}</div>
        <div class="drop-item-info">
          <div class="d-name">${esc(name)} ${craftVariantBadge(o.item_id)} <span class="craft-id">ID ${o.item_id}</span></div>
          <div class="craft-result-meta">${esc(craftResultLabel(o.result_type))} · ${esc(craftRatePct(o.result_rate))} · ×${esc(count)}</div>
        </div>
        <span class="badge craft-result-badge craft-result-${esc(o.result_type.toLowerCase())}">${esc(craftRatePct(o.result_rate))}</span>
      </div>`;
    }).join("");
  const matRows = (r.materials || []).map((m) => {
    const id = (m.item_ids || [])[0];
    const altId = (m.item_ids || []).length > 1 ? m.item_ids[1] : null;
    const altVariant = altId ? craftVariant(altId) : null;
    const altNote = altId ? ` · or ${esc(craftItemName(altId))} (ID ${altId})${altVariant ? ` · ${altVariant.label}` : ""}` : "";
    const linkAttrs = craftItemClickAttrs(id);
    return `<div class="drop-row craft-item-row" ${linkAttrs}>
      <div class="d-thumb">${iconInner("item", id, true)}</div>
      <div class="drop-item-info">
        <div class="d-name">${esc(craftItemName(id))} ${craftVariantBadge(id)} <span class="craft-id">ID ${id}</span> ×${esc(m.value)}</div>
        <div class="craft-requirement-meta">Slot ${m.slot}${m.rein_step ? ` · reinforce step ${m.rein_step}` : ""}${altNote}</div>
      </div>
      <span class="badge">×${esc(m.value)}</span>
    </div>`;
  }).join("");
  const detailRows = [];
  const reqLabel = r.require_type === "GUILD_LEVEL"
    ? `Guild level ${r.require_value}`
    : (r.require_type && r.require_type !== "NONE" ? `${r.require_type} ${r.require_value}` : "None");
  if (r.date_open || r.date_close) {
    detailRows.push(`<div class="craft-detail"><span>Available</span><b>${esc(r.date_open || "?")} → ${esc(r.date_close || "?")}</b></div>`);
  }
  if (r.limit_craft || r.limit_count) {
    detailRows.push(`<div class="craft-detail"><span>Limit</span><b>${r.limit_craft ? "Limited" : ""}${r.limit_count ? ` ×${r.limit_count}` : ""}</b></div>`);
  }
  const html = `
    <button class="btn sm modal-close" data-close aria-label="Close">×</button>
    <div class="m-head">
      ${primary ? `<div class="m-thumb">${iconInner("item", primary.item_id, true)}</div>` : ""}
      <div>
        <div class="m-title">${esc(craftOutputName(r))}</div>
        <div class="m-sub">${esc(r.type_label || r.main_type_label || r.main_type)} · ${esc(r.category === "NONE" ? "Standard craft" : r.category)} · <b style="color:#fff">Craft #${r.craft_index}</b></div>
      </div>
    </div>
    <div class="section-title">Results &amp; chances (${(r.outputs || []).length})</div>
    <div class="drops-list">${outRows || '<div style="color:var(--muted);font-size:13px">No outcome rows in the table.</div>'}</div>
    <div class="section-title">Materials needed (${(r.materials || []).length} slot${(r.materials || []).length === 1 ? "" : "s"})</div>
    <div class="drops-list">${matRows}</div>
    <div class="section-title">Craft details</div>
    <div class="craft-details">
      <div class="craft-detail"><span>Craft cost</span><b>${esc(craftPriceLabel(r))}</b></div>
      <div class="craft-detail"><span>Requirement</span><b>${esc(reqLabel)}</b></div>
      <div class="craft-detail"><span>Craft order</span><b>${esc(r.sequence)}</b></div>
      ${detailRows.join("")}
    </div>
    <div class="craft-note">Source: local <code>PatchTable_latest.bin</code> · cCraftTable / cCraftResultTable (K78 crafting pipeline).</div>`;
  openModal(html);
}

/* ---------------- K87 farm finder helpers ---------------- */
const FARM_WINDOW_RADII = [3, 5, 10];
function farmData() {
  return DB.farmFinder && Array.isArray(DB.farmFinder.rows) ? DB.farmFinder : null;
}
function farmWindow(level) {
  const center = Math.min(200, Math.max(1, parseInt(level, 10) || 80));
  const parsedRadius = parseInt(farmWindowRadius, 10);
  const r = FARM_WINDOW_RADII.includes(parsedRadius) ? parsedRadius : 5;
  return { center, min: Math.max(1, center - r), max: center + r, radius: r };
}
function farmDropMatches(drop, q) {
  const needle = String(q || "").trim().toLowerCase();
  if (!needle) return true;
  return [drop && drop.id, drop && drop.name]
    .some((v) => String(v == null ? "" : v).toLowerCase().includes(needle));
}
function farmMatchingDrops(row, q) {
  return (row && row.drops ? row.drops : []).filter((d) => farmDropMatches(d, q));
}
function farmBestDrop(row, q) {
  const drops = farmMatchingDrops(row, q);
  let best = null;
  for (const d of drops) {
    const rate = Number(d.rate);
    if (!Number.isFinite(rate)) continue;
    if (!best || rate > Number(best.rate)) best = d;
  }
  return best || drops[0] || null;
}
function farmBestDropRate(row, q) {
  const best = farmBestDrop(row, q);
  const rate = best ? Number(best.rate) : NaN;
  return Number.isFinite(rate) ? rate : -1;
}
function farmRateLabel(rate) {
  const n = Number(rate);
  return Number.isFinite(n) ? fmtPct(n) : "rate n/a";
}
function farmTopSpawnMap(row) {
  const maps = (row && row.maps ? row.maps : []).filter((m) => Number.isFinite(Number(m.spawn_points)));
  if (!maps.length) return null;
  return [...maps].sort((a, b) => Number(b.spawn_points) - Number(a.spawn_points) || String(a.map_name || "").localeCompare(String(b.map_name || "")))[0];
}
function farmRows() {
  const data = farmData();
  return data ? data.rows : [];
}
function farmRowMatchesMap(row, mapFilter) {
  if (!mapFilter) return true;
  const id = mapFilter.id != null ? String(mapFilter.id) : "";
  const wk = mapFilter.worldKey || "";
  return (row.maps || []).some((m) => (id && m.app_map_id && String(m.app_map_id) === id) || (wk && m.world_key === wk));
}
function farmRowsForMap(map) {
  if (!map) return [];
  return farmRows().filter((r) => farmRowMatchesMap(r, { id: map.id, worldKey: map.world_key }));
}
function farmMapFilterMatches(row) {
  return farmRowMatchesMap(row, farmMapFilter);
}
function farmFilteredRows() {
  const w = farmWindow(farmLevel);
  const fq = filters.search.trim().toLowerCase();
  return farmRows().filter((r) => {
    if (!farmMapFilterMatches(r)) return false;
    if (!farmMapFilter && (r.level < w.min || r.level > w.max)) return false;
    if (farmMode === "item") {
      if (!(r.drops || []).length) return false;
      return !fq || (r.drops || []).some((d) => farmDropMatches(d, fq));
    }
    return !fq || farmSearchText(r).includes(fq);
  });
}
function farmSearchText(row) {
  const parts = [
    row.id, row.name, row.level, "normal",
    ...(row.maps || []).flatMap((m) => [m.map_name, m.world_key, m.spawn_points]),
    ...(row.drops || []).flatMap((d) => [d.id, d.name, d.rarity]),
  ];
  return parts.filter((v) => v != null && v !== "").join(" ").toLowerCase();
}
function farmControlsHtml() {
  const data = farmData();
  const w = farmWindow(farmLevel);
  const inWindow = farmFilteredRows();
  const counts = data ? (data.counts || {}) : {};
  const coverage = data
    ? `${counts.eligible_ranked || 0} Normal monsters ranked · ${counts.exp_zero_excluded || 0} Normal monsters with EXP 0 are not ranked · ${counts.eligible_without_native_map || 0} ranked rows have no native map row.`
    : "Farm finder export is not loaded. Run the K87 pipeline builders.";
  const windowHtml = farmMapFilter
    ? '<div class="k87-window-box">Map view <b>All levels</b><small>Level window paused for this map</small></div>'
    : `<div class="k87-window-box">Level window <b>Lv ${w.min}–${w.max}</b><small>±${w.radius} around Lv ${w.center}</small></div>`;
  const countLabel = farmMode === "item"
    ? `${inWindow.length} monster${inWindow.length === 1 ? "" : "s"} with drops${farmMapFilter ? " on this map" : " in window"}`
    : (farmMapFilter
      ? `${inWindow.length} monster${inWindow.length === 1 ? "" : "s"} on this map`
      : `${inWindow.length} monster${inWindow.length === 1 ? "" : "s"} in window`);
  const mapFilterHtml = farmMapFilter
    ? `<div class="k87-map-filter" role="status"><span><b>Map filter:</b> ${esc(farmMapFilter.name)} · all levels shown</span><button type="button" class="btn sm ghost" data-act="clear-farm-map">Clear map filter</button></div>`
    : "";
  const modeHtml = `<div class="k87-mode" role="group" aria-label="Farm ranking mode">
      <button type="button" class="k87-mode-btn${farmMode === "exp" ? " active" : ""}" data-act="farm-mode" data-mode="exp" aria-pressed="${farmMode === "exp"}">EXP farming</button>
      <button type="button" class="k87-mode-btn${farmMode === "item" ? " active" : ""}" data-act="farm-mode" data-mode="item" aria-pressed="${farmMode === "item"}">Item drops</button>
    </div>`;
  const presetHtml = farmMapFilter ? "" : `<div class="k87-presets" role="group" aria-label="Level window size">
      ${FARM_WINDOW_RADII.map((r) => `<button type="button" class="k87-preset${w.radius === r ? " active" : ""}" data-act="farm-window-radius" data-radius="${r}" aria-pressed="${w.radius === r}" title="Show monsters within ${r} levels of your level">±${r}</button>`).join("")}
    </div>`;
  const rankingNote = farmMode === "item"
    ? "<b>Ranking:</b> monsters with recorded drops only, sorted by best recorded drop rate. Rates come from local drop tables. Spawn density, respawn speed and travel time are not included."
    : "<b>Ranking:</b> base EXP ÷ max HP only. Spawn density, respawn speed, travel time and EXP buffs are not included.";
  return `<div class="k87-head">
    <div class="k87-head-top">
      <label class="k87-level-field" for="farm-level">Your level
        <input id="farm-level" class="input k87-level-input" type="number" min="1" max="200" step="1" value="${esc(farmLevel)}" inputmode="numeric" />
      </label>
      ${windowHtml}
      ${presetHtml}
      <div class="k87-head-count">${countLabel}</div>
    </div>
    <div class="k87-mode-row">${modeHtml}</div>
    ${mapFilterHtml}
    <div class="k87-ranking-note">${rankingNote}</div>
    <div class="k87-coverage-note">${esc(coverage)}</div>
  </div>`;
}
function farmCard(row) {
  const q = filters.search.trim().toLowerCase();
  const topMap = farmTopSpawnMap(row);
  const sortedMaps = [...(row.maps || [])].sort((a, b) => Number(b.spawn_points || 0) - Number(a.spawn_points || 0) || String(a.map_name || "").localeCompare(String(b.map_name || "")));
  const maps = sortedMaps.map((m) => {
    const text = `${esc(m.map_name)} <span class="k87-pt">· ${esc(m.spawn_points)} pt${m.spawn_points === 1 ? "" : "s"}</span>`;
    return m.app_map_id
      ? `<button type="button" class="k87-chip k87-chip--link" data-act="map" data-id="${esc(m.app_map_id)}" title="Open map and native spawn table">${text}</button>`
      : `<span class="k87-chip">${text}</span>`;
  }).join("");
  const extraMaps = (row.maps || []).length > 3 ? `<span class="k87-more">+${row.maps.length - 3} more map${row.maps.length - 3 === 1 ? "" : "s"}</span>` : "";
  let dropList = (row.drops || []).slice();
  if (farmMode === "item") {
    if (q) dropList = dropList.filter((d) => farmDropMatches(d, q));
    dropList.sort((a, b) => Number(b.rate || 0) - Number(a.rate || 0) || String(a.name || "").localeCompare(String(b.name || "")));
  }
  const drops = dropList.slice(0, 4).map((d) => {
    const rateText = farmMode === "item" ? farmRateLabel(d.rate) : "";
    const label = farmMode === "item" && rateText
      ? `${esc(d.name)} <span class="k87-drop-rate">${esc(rateText)}</span>`
      : esc(d.name);
    const title = farmMode === "item" && rateText ? `Open item details · ${rateText} drop rate` : "Open item details";
    return `<button type="button" class="k87-chip k87-chip--drop" data-act="item" data-id="${esc(d.id)}" title="${esc(title)}">${label}</button>`;
  }).join("");
  const shownDropTotal = farmMode === "item" ? dropList.length : (row.drop_count || 0);
  const extraDrops = shownDropTotal > 4 ? `<span class="k87-more">+${shownDropTotal - 4} more drop${shownDropTotal - 4 === 1 ? "" : "s"}</span>` : "";
  const ratio = Number(row.exp_per_hp || 0);
  const bestDrop = farmMode === "item" ? farmBestDrop(row, q) : null;
  const dropRate = bestDrop ? farmRateLabel(bestDrop.rate) : "—";
  const ratioTitle = farmMode === "item"
    ? (bestDrop ? `Best recorded drop rate: ${bestDrop.name} · ${dropRate}` : "No recorded drop rate")
    : `Base EXP ÷ max HP = ${row.exp} ÷ ${row.max_hp}`;
  const ratioBox = farmMode === "item"
    ? `<div class="k87-ratio k87-ratio--drop" title="${esc(ratioTitle)}"><b>${esc(dropRate)}</b><small>Best drop</small></div>`
    : `<div class="k87-ratio" title="${esc(ratioTitle)}"><b>${ratio.toFixed(4)}</b><small>EXP ÷ HP</small></div>`;
  const mapLabel = topMap
    ? `Map &amp; spawn points · top listed: ${esc(topMap.map_name)} (${esc(topMap.spawn_points)} pt${topMap.spawn_points === 1 ? "" : "s"})`
    : "Map &amp; spawn points";
  const topMapBtn = topMap && topMap.app_map_id
    ? `<button type="button" class="btn sm ghost k87-open-map" data-act="map" data-id="${esc(topMap.app_map_id)}" title="Open ${esc(topMap.map_name)} in Maps">Open map →</button>`
    : "";
  return `<div class="card k87-farm-card g-normal" data-act="monster" data-id="${row.id}" role="button" tabindex="0" aria-label="Open ${esc(row.name)}">
    <div class="card-top">
      ${thumbMonster(row.id)}
      <div class="k87-farm-title">
        <div class="card-name" title="${esc(row.name)}">${esc(row.name)}</div>
        <div class="card-tags">
          <span class="badge">Lv ${esc(row.level)}</span>${monsterGradeTagHtml("Normal", "badge grade-badge")}
          <span class="badge monster-id">ID ${row.id}</span>
          ${row.future ? '<span class="badge unreleased">Future Update (Lv.80+)</span>' : ""}
        </div>
      </div>
      ${ratioBox}
    </div>
    <div class="k87-stat-line">
      <span><b>EXP</b> ${k83Number(row.exp)}</span>
      <span><b>HP</b> ${k83Number(row.max_hp)}</span>
      <span><b>Drops</b> ${esc(row.drop_count || 0)}</span>
    </div>
    <div class="k87-row-label">${mapLabel}</div>
    <div class="k87-chip-row">${maps || '<span class="k87-missing">No native spawn map row in local data.</span>'}${extraMaps}${topMapBtn}</div>
    <div class="k87-row-label">Drops</div>
    <div class="k87-chip-row">${drops || '<span class="k87-missing">No recorded drops in local data.</span>'}${extraDrops}</div>
  </div>`;
}
function farmViewHtml(list) {
  if (!farmData()) {
    return `<div class="k87-head"><div class="k87-ranking-note">Farm finder export is not loaded. Run the K87 pipeline builders (<code>build_k87_farm_finder.py</code>, <code>build_k87_web.py</code>).</div></div>`;
  }
  const empty = farmMapFilter
    ? "No ranked Normal monsters on this map match your current filters."
    : (farmMode === "item"
      ? "No ranked Normal monsters with matching drops in this level window."
      : "No ranked Normal monsters in this level window match your filters.");
  return farmControlsHtml() + (list.length ? list.map(farmCard).join("") : `<div class="empty-state" style="grid-column:1/-1"><div class="big">🔍</div><div>${empty}</div></div>`);
}
function showFarmForMap(mapId) {
  const map = byId.map.get(mapId) || byId.map.get(String(mapId));
  if (!map) return;
  const target = { id: map.id, worldKey: map.world_key, name: mapDisplayName(map) };
  closeModal();
  navigate("monsters");
  monsterSubView = "farm";
  farmMapFilter = target;
  filters.sort = "ratio";
  _clearFilterCache();
  configureToolbar("monsters");
  render();
  if (typeof window !== "undefined" && typeof window.scrollTo === "function") window.scrollTo(0, 0);
}
function clearFarmMapFilter() {
  farmMapFilter = null;
  _clearFilterCache();
  if (currentSection === "monsters" && monsterSubView === "farm") {
    configureToolbar("monsters");
    render();
  }
}

/* ---------------- K88 status-immunity decode helpers ---------------- */
function immunityBits() {
  const data = DB.fieldBosses;
  return data && data.immunity && Array.isArray(data.immunity.bits) ? data.immunity.bits : [];
}
function immunityDecode(mask) {
  const bits = immunityBits();
  const n = Number(mask);
  if (!bits.length || !Number.isFinite(n)) return null;
  let all = 0;
  bits.forEach((b) => { all |= Number(b.bit) || 0; });
  return {
    mask: n,
    rawHex: "0x" + n.toString(16).toUpperCase(),
    immune: bits.filter((b) => n & Number(b.bit)).map((b) => b.label),
    notImmune: bits.filter((b) => !(n & Number(b.bit))).map((b) => b.label),
    unknownBits: n & ~all,
  };
}
function immunityBlockHtml(mask) {
  if (!mask) return "";
  const d = immunityDecode(mask);
  if (!d) return "";
  const unknown = d.unknownBits ? ` Unknown bits: ${d.unknownBits}.` : "";
  return `<div class="k88-immunity k88-immunity--profile"><b>Status immunities</b> <span class="k88-mask">mask ${k83Number(d.mask)} = ${esc(d.rawHex)}</span><div>${d.immune.length ? `Immune to ${esc(d.immune.join(", "))}.` : "No immunity bits set."}${d.notImmune.length ? ` Not immune to ${esc(d.notImmune.join(", "))}.` : ""}${esc(unknown)}</div><div class="k88-immunity-note">Labels from local <code>eNetMezImmunityType</code>; a set bit = immunity is INFERRED (AI methods are stubs).</div></div>`;
}

/* ---------------- K88 Field Boss helpers ---------------- */
function bossData() {
  return DB.fieldBosses && Array.isArray(DB.fieldBosses.bosses) ? DB.fieldBosses : null;
}
function bossList() {
  const data = bossData();
  return data ? data.bosses : [];
}
function bossSearchText(b) {
  const parts = [
    b.id, b.name, b.level, "field boss", b.attack_type,
    b.immunity && b.immunity.text,
    ...(b.maps || []).flatMap((m) => [m.map_name, m.world_key, m.spawn_point_count]),
    ...(b.loot || []).flatMap((d) => [d.id, d.name, d.rarity]),
    b.behaviour && b.behaviour.aggressive_label,
  ];
  return parts.filter((v) => v != null && v !== "").join(" ").toLowerCase();
}
function bossCard(b) {
  const s = b.stats || {};
  const imm = b.immunity || {};
  const maps = (b.maps || []).map((m) => {
    const pts = `${esc(m.spawn_point_count)} spawn pt${m.spawn_point_count === 1 ? "" : "s"}`;
    const div = (m.divisions || []).length ? ` · div ${esc((m.divisions || []).join(", "))}` : "";
    return m.app_map_id
      ? `<button type="button" class="k87-chip k87-chip--link" data-act="map" data-id="${esc(m.app_map_id)}" title="Open map and native spawn table">${esc(m.map_name)} <span class="k87-pt">· ${pts}${div}</span></button>`
      : `<span class="k87-chip">${esc(m.map_name)} <span class="k87-pt">· ${pts}${div}</span></span>`;
  }).join("");
  const loot = (b.loot || []).slice(0, 5).map((d) =>
    `<button type="button" class="k87-chip k87-chip--drop" data-act="item" data-id="${esc(d.id)}" title="Open item details">${esc(d.name)}</button>`
  ).join("");
  const extraLoot = (b.drop_count || 0) > 5 ? `<span class="k87-more">+${b.drop_count - 5} more drop${b.drop_count - 5 === 1 ? "" : "s"}</span>` : "";
  const beh = b.behaviour || {};
  const tag = beh.aggressive_tag === "aggressive" ? "Aggressive · AI flag" : beh.aggressive_tag === "non_aggressive" ? "Non-aggressive · AI flag" : "Behaviour unknown";
  const tagCls = beh.aggressive_tag === "aggressive" ? "aggro-badge--aggressive" : beh.aggressive_tag === "non_aggressive" ? "aggro-badge--nonaggressive" : "aggro-badge--unknown";
  const statTiles = [["HP", s.max_hp], ["EXP", s.exp], ["ATK", s.atk], ["DEF", s.def]].filter(([, v]) => v != null)
    .map(([k, v]) => `<div class="k88-stat"><span>${k}</span><b>${k83Number(v)}</b></div>`).join("");
  const firstMap = (b.maps || [])[0];
  const mapBtn = firstMap && firstMap.app_map_id ? `<button type="button" class="btn sm ghost" data-act="map" data-id="${esc(firstMap.app_map_id)}">Open spawn table (map)</button>` : "";
  return `<div class="card k88-boss-card g-field-boss" data-act="monster" data-id="${b.id}" role="button" tabindex="0" aria-label="Open ${esc(b.name)}">
    <div class="card-top">
      ${thumbMonster(b.id)}
      <div style="min-width:0;flex:1">
        <div class="card-name" title="${esc(b.name)}">${esc(b.name)}</div>
        <div class="card-tags">
          <span class="badge">Lv ${esc(b.level)}</span>${monsterGradeTagHtml("Field Boss", "badge grade-badge")}
          <span class="badge aggro-badge ${tagCls}" title="Local cAICommonTable AGGRESSIVE_TYPE=${esc(beh.aggressive_type)} flag; in-game aggression is not verified.">${esc(tag)}</span>
        </div>
      </div>
    </div>
    <div class="k88-stat-row">${statTiles}</div>
    <div class="k88-immunity"><b>Status immunity</b> <span class="k88-mask">mask ${k83Number(imm.mask)}</span><div>${esc(imm.text || "No decoded immunity mask.")}</div></div>
    <div class="k87-row-label">Map &amp; spawn point</div>
    <div class="k87-chip-row">${maps || '<span class="k87-missing">No native map row in local data.</span>'}</div>
    <div class="k87-row-label">Loot (${esc(b.drop_count || 0)})</div>
    <div class="k87-chip-row">${loot || '<span class="k87-missing">No recorded drops in local data.</span>'}${extraLoot}</div>
    <div class="k88-boss-actions">
      <button type="button" class="btn sm primary" data-act="monster" data-id="${b.id}">Stats &amp; all drops</button>
      ${mapBtn}
    </div>
    <div class="k88-boss-note">Local AI flag AGGRESSIVE_TYPE=${esc(beh.aggressive_type)} (${esc(beh.aggressive_label || "?")}); in-game aggression is not verified. No boss timer is shown.</div>
  </div>`;
}
function bossViewHtml(list) {
  const data = bossData();
  if (!data) {
    return `<div class="k87-head"><div class="k87-ranking-note">Field Boss export is not loaded. Run the K88 pipeline builders (<code>build_k88_field_bosses.py</code>, <code>build_k88_web.py</code>).</div></div>`;
  }
  const counts = data.counts || {};
  const head = `<div class="k87-head"><div class="k87-head-top"><div class="k87-window-box">Field Boss shortcut <b>${esc(counts.field_bosses || 0)} bosses</b><small>${esc(counts.map_entries || 0)} native map entries · ${esc(counts.total_spawn_points || 0)} spawn points</small></div><div class="k87-head-count">${list.length} shown</div></div><div class="k87-ranking-note">Each card shows the native map, spawn point, loot, stats and decoded status-immunity mask. No boss timer, respawn time or schedule is included.</div><div class="k87-coverage-note">Immunity labels come from local <code>eNetMezImmunityType</code>; a set bit is read as immunity (INFERRED; local AI methods are stubs). AGGRESSIVE_TYPE stays an AI flag until an in-game check is done.</div></div>`;
  return head + (list.length ? list.map(bossCard).join("") : '<div class="empty-state" style="grid-column:1/-1"><div class="big">🔍</div><div>No Field Bosses match your search.</div></div>');
}

/* ---------------- K89 crafted-item helpers ---------------- */
function craftedData() {
  return DB.craftedItems && DB.craftedItems.items ? DB.craftedItems : null;
}
function craftedItemById(id) {
  const data = craftedData();
  return data ? data.items[String(id)] || null : null;
}
function craftedOnlyItems() {
  const data = craftedData();
  if (!data) return [];
  const ids = Array.isArray(data.craft_only_ids) ? data.craft_only_ids : Object.keys(data.items).filter((id) => !data.items[id].in_dataset);
  return ids.map((id) => data.items[String(id)]).filter(Boolean);
}
function craftItemClickAttrs(id) {
  if (byId.item.has(Number(id)) || byId.item.has(id)) return `data-act="item" data-id="${id}" style="cursor:pointer"`;
  if (craftItem(id)) return `data-act="crafted-item" data-id="${id}" style="cursor:pointer"`;
  return "";
}
function craftedItemRecipes(id) {
  const recipes = (DB.crafting && DB.crafting.recipes) || [];
  const key = Number(id);
  const producedBy = [];
  const usedIn = [];
  for (const r of recipes) {
    const outs = (r.outputs || []).filter((o) => Number(o.item_id) === key);
    if (outs.length) producedBy.push({ recipe: r, outputs: outs });
    for (const m of r.materials || []) {
      if ((m.item_ids || []).some((mid) => Number(mid) === key)) usedIn.push({ recipe: r, material: m });
    }
  }
  return { producedBy, usedIn };
}
function craftedItemSearchText(it) {
  const parts = [it.id, it.name, it.type, it.category, it.rarity, it.bound_type, ...(it.base_stat_lines || [])];
  const rels = craftedItemRecipes(it.id);
  for (const p of rels.producedBy) {
    parts.push(p.recipe.craft_index, p.recipe.type_label, craftOutputName(p.recipe));
    for (const m of p.recipe.materials || []) (m.item_ids || []).forEach((mid) => parts.push(mid, craftItemName(mid)));
  }
  for (const u of rels.usedIn) parts.push(u.recipe.craft_index, craftOutputName(u.recipe));
  return parts.filter((v) => v != null && v !== "").join(" ").toLowerCase();
}
function equipmentGapData(id) {
  const data = craftedData();
  if (!data || !data.equipment_gap || !data.equipment_gap.items) return null;
  return data.equipment_gap.items[String(id)] || null;
}
function k89GapCount() {
  const data = craftedData();
  return (data && data.equipment_gap && data.equipment_gap.counts && Number(data.equipment_gap.counts.gap_items)) || 0;
}
function k89Counts() {
  const data = craftedData();
  const c = (data && data.counts) || {};
  const recipes = (DB.crafting && DB.crafting.recipes) || [];
  return {
    recipes: recipes.length,
    craftItems: Number.isFinite(c.craft_items) ? c.craft_items : 0,
    craftOnly: Number.isFinite(c.craft_only) ? c.craft_only : craftedOnlyItems().length,
    datasetItems: (DB.items && DB.items.length) || 0,
    gapItems: k89GapCount(),
  };
}
function equipmentGapNoteHtml(id) {
  if (id == null) return "";
  const gap = equipmentGapData(id);
  if (!gap) return "";
  const cands = [...(gap.same_name_k82_candidates || []), ...(gap.paired_id_k82_candidates || [])].slice(0, 4);
  const candText = cands.length
    ? ` Possible local rows (different ID; stats not copied): ${cands.map((c) => `${esc(c.item_id)} (${esc(c.name || "no name")})`).join(", ")}.`
    : "";
  return `<div class="k89-gap-note"><span class="badge base-stat-warning">Base stats missing</span> This item has no base stats in local data.<details class="profile-source"><summary>Data note</summary>It is in the ${k89Counts().gapItems}-item gap list.${candText}</details></div>`;
}
function craftedItemsBarHtml() {
  const recipes = (DB.crafting && DB.crafting.recipes) || [];
  const count = craftedOnlyItems().length;
  const mode = craftMode === "items" ? "items" : "recipes";
  const c89 = k89Counts();
  const copy = craftedData()
    ? `${c89.recipes} recipes produce ${c89.craftItems} K79 item rows; ${c89.craftOnly} are not in the ${c89.datasetItems.toLocaleString("en-US")}-item dataset and open here.`
    : `${recipes.length} recipes are loaded; the K89 crafted-item export is not loaded.`;
  const bar = `<div class="k89-mode-bar">
    <div class="k89-mode-copy"><b>Crafted items</b><span>${copy}</span></div>
    <div class="k89-mode-buttons" role="group" aria-label="Crafting view">
      <button type="button" class="sub-btn${mode === "recipes" ? " active" : ""}" data-act="craft-mode" data-mode="recipes" aria-pressed="${mode === "recipes"}">Recipes (${recipes.length})</button>
      <button type="button" class="sub-btn${mode === "items" ? " active" : ""}" data-act="craft-mode" data-mode="items" aria-pressed="${mode === "items"}"${craftedData() ? "" : " disabled"}>Crafted items (${count})</button>
    </div>
  </div>`;
  return bar + (!craftedData() && mode === "items" ? '<div class="k89-gap-note">Crafted-items export is not loaded. Run the K89 pipeline builders.</div>' : "");
}
function craftedItemCard(it) {
  const name = it.name || `Unnamed item (ID ${it.id})`;
  const statsLines = it.base_stat_lines || (it.base_stats && it.base_stats.lines) || [];
  const statsLine = statsLines.length
    ? `<div class="card-base-stat" title="Base stats from PatchTable cItemEquipTable (K82 exact item ID)">${esc(statsLines[0])}${statsLines.length > 1 ? ` <span class="base-stat-extra">+${statsLines.length - 1} stat${statsLines.length - 1 === 1 ? "" : "s"}</span>` : ""}</div>`
    : '<div class="card-base-stat k89-base-missing" title="No cItemEquipTable row in local data">Base stats unavailable</div>';
  const variant = it.bound_type === "BOUND" ? "Bound" : "Unbound";
  const variantSlug = it.bound_type === "BOUND" ? "bound" : "unbound";
  const prodCount = (it.produced_by || []).length;
  const usedCount = (it.used_as_material || []).length;
  const gapTag = equipmentGapData(it.id) ? `<span class="badge base-stat-warning" title="In the ${k89GapCount()}-item K89 equipment gap list">base stats gap</span>` : "";
  return `<div class="card craft-card k89-item-card" data-act="crafted-item" data-id="${esc(it.id)}" role="button" tabindex="0" aria-label="Open ${esc(name)}">
    <div class="card-top">${thumbItem(it.id)}
      <div style="min-width:0">
        <div class="card-name" title="${esc(name)}">${esc(name)}${it.name_missing ? ' <span class="k89-missing-inline">name missing</span>' : ""}</div>
        <div class="craft-card-type">${esc(it.type || "—")} · ${esc(it.category || "—")}</div>
      </div>
    </div>
    <div class="card-tags">
      <span class="badge rarity ${esc(it.rarity || "Normal")}">${esc(it.rarity || "—")}</span>
      <span class="badge craft-variant craft-variant--${variantSlug}">${variant}</span>
      ${prodCount ? `<span class="badge">${prodCount} recipe${prodCount === 1 ? "" : "s"}</span>` : ""}
      ${usedCount ? `<span class="badge">${usedCount} material use${usedCount === 1 ? "" : "s"}</span>` : ""}
      ${gapTag}
    </div>
    ${statsLine}
    <div class="card-foot"><span class="drops-pill">${it.in_k82 ? "Base stats matched (K82)" : "Base stats unavailable"}</span><span class="craft-id">ID ${esc(it.id)}</span></div>
  </div>`;
}
function openCraftedItem(id) {
  const it = craftedItemById(id);
  if (!it) return;
  const name = it.name || `Unnamed item (ID ${it.id})`;
  const numId = Number(it.id);
  const inDs = byId.item.has(numId) || byId.item.has(it.id);
  const baseRow = equipmentBaseStatsRow(it.id);
  const statsLines = it.base_stat_lines || (it.base_stats && it.base_stats.lines) || [];
  const baseHtml = baseRow
    ? equipmentBaseStatsHtml(it.id)
    : (statsLines.length ? equipmentBaseStatsLinesHtml(statsLines) : `<div class="item-desc item-desc--missing">Base stats are unavailable for this item.<details class="profile-source"><summary>Data note</summary>No cItemEquipTable row exists for this item ID in local data.${equipmentGapData(it.id) ? ` This ID is in the ${k89GapCount()}-item equipment gap list.` : ""}</details></div>`);
  const gapNote = baseRow ? "" : equipmentGapNoteHtml(it.id);
  const rels = craftedItemRecipes(it.id);
  const variant = it.bound_type === "BOUND" ? "Bound" : "Unbound";
  const variantTitle = `bound_type ${it.bound_type || "UNKNOWN"} · auction_on ${it.auction_on ? "true" : "false"}`;
  const producedRows = rels.producedBy.map(({ recipe, outputs }) => {
    const chances = outputs.map((o) => `${craftResultLabel(o.result_type)} ${craftRatePct(o.result_rate)} · ×${o.result_min === o.result_max ? o.result_min : `${o.result_min}–${o.result_max}`}`).join(" · ");
    const mats = (recipe.materials || []).map((m) => {
      const ids = m.item_ids || [];
      const alt = ids.length > 1 ? ` or ${craftItemName(ids[1])} (ID ${ids[1]})` : "";
      return `${craftItemName(ids[0])} ×${m.value}${alt}`;
    }).join(" · ");
    return `<div class="drop-row k89-recipe-row" data-act="craft" data-id="${recipe.craft_index}" style="cursor:pointer">
      <div class="drop-item-info">
        <div class="d-name">Craft #${recipe.craft_index} · ${esc(recipe.type_label || recipe.main_type_label || "Recipe")} <span class="badge">View recipe</span></div>
        <div class="craft-result-meta">${esc(chances)}</div>
        <div class="k89-recipe-mats"><b>Materials:</b> ${esc(mats || "None listed")}</div>
      </div>
    </div>`;
  }).join("");
  const usedRows = rels.usedIn.map(({ recipe, material }) => {
    const outName = craftOutputName(recipe);
    return `<div class="drop-row k89-recipe-row" data-act="craft" data-id="${recipe.craft_index}" style="cursor:pointer">
      <div class="drop-item-info">
        <div class="d-name">${esc(outName)} <span class="craft-id">#${recipe.craft_index}</span></div>
        <div class="craft-result-meta">Needs ×${esc(material.value)} in slot ${esc(material.slot)}${material.rein_step ? ` · reinforce step ${esc(material.rein_step)}` : ""}</div>
      </div>
      <span class="badge">View recipe</span>
    </div>`;
  }).join("");
  const wishBtn = inDs
    ? (owned.has(numId) ? `<button class="btn danger sm" data-act="unown" data-id="${numId}">− Remove from wishlist</button>` : `<button class="btn primary sm" data-act="own" data-id="${numId}">★ Add to wishlist</button>`)
    : "";
  const html = `
    <button class="btn sm modal-close" data-close aria-label="Close">×</button>
    <div class="m-head">
      <div class="m-thumb">${iconInner("item", it.id, false)}</div>
      <div>
        <div class="m-title">${esc(name)}${inDs ? ' <span class="badge evidence-verified">In item dataset</span>' : ""}</div>
        <div class="m-sub">${esc(it.type || "—")} · ${esc(it.category || "—")} · <b style="color:#fff">${esc(it.rarity || "—")}</b> · ${esc(variant)} <span class="badge" title="${esc(variantTitle)}">ID ${esc(it.id)}</span></div>
      </div>
    </div>
    <div class="k89-modal-note">Crafted-item page from local K79 crafting data${it.in_dataset ? " (this ID is also in the item dataset)" : ` (not in the ${k89Counts().datasetItems.toLocaleString("en-US")}-item dataset)`}. Base stats use K82 only when the exact item ID matches.</div>
    <div class="section-title">Base stats</div>
    ${baseHtml}
    ${gapNote}
    <div class="section-title">Recipes producing this item (${rels.producedBy.length})</div>
    ${producedRows ? `<div class="drops-list">${producedRows}</div>` : '<div style="color:var(--muted);font-size:13px">No recipe produces this item in the K79 crafting data.</div>'}
    <div class="section-title">Used as a material in (${rels.usedIn.length})</div>
    ${usedRows ? `<div class="drops-list">${usedRows}</div>` : '<div style="color:var(--muted);font-size:13px">Not a material in any recipe.</div>'}
    ${inDs ? `<div class="m-actions"><button class="btn sm primary" data-act="item" data-id="${numId}">Open full item page</button>${wishBtn}</div>` : ""}`;
  openModal(html);
}

function isHiddenTestMap(map) {
  return Boolean(map && MAP_META[map.world_key] && MAP_META[map.world_key].hidden_test);
}

function visibleMaps() {
  return (DB.maps || []).filter((m) => !isHiddenTestMap(m));
}

function mapMetaFor(map) {
  const meta = MAP_META[map.world_key] || {};
  const native = NATIVE_MAP_SPAWNS[map.world_key] || null;
  const ownHasRoster = native ? native.monster_count > 0 : ((meta.monster_ids || []).length > 0 || (meta.patch_map_indices || []).length > 0);
  // Native roster exists -> always use this map's own world_key (never a parent
  // thumbnail/roster from another Land of the Dead variant or weekly map).
  const effectiveWk = !native && !ownHasRoster && meta.parent_world_key ? meta.parent_world_key : map.world_key;
  const effective = MAP_META[effectiveWk] || meta;
  return { meta, effective, worldKey: effective.world_key, native };
}

function mapDisplayName(map) {
  const s = mapMetaFor(map);
  const override = MAP_NAME_OVERRIDES[map.world_key] || MAP_NAME_OVERRIDES[s.effective.world_key];
  if (override) return override;
  const native = NATIVE_MAP_SPAWNS[map.world_key];
  const label = native && native.label && native.label.display_name;
  if (label) return label;
  return s.effective.display_name || map.name_en || map.name || "Map";
}

function mapGemFor(map) {
  const { effective } = mapMetaFor(map);
  return GEM_MAP_BY_WK.get(effective.world_key) || map;
}

/* Native map zone tag: cMapBasicTable PK_TYPE. SAFE -> Peace; PK, FREE_PK,
   FREE_PK_ALL and RVR -> PvP. The tag lookup follows a parent world key only
   when the map itself has no direct record in the overlay. */
function mapPvpEntry(map) {
  const maps = (MAP_PVP_TAGS && MAP_PVP_TAGS.maps) || {};
  const wk = map && map.world_key;
  if (wk && maps[wk]) return maps[wk];
  const parent = wk && MAP_META[wk] && MAP_META[wk].parent_world_key;
  return parent && maps[parent] ? maps[parent] : null;
}

function mapPvpTagLabel(map) {
  const entry = mapPvpEntry(map);
  return entry && (entry.tag === "Peace" || entry.tag === "PvP") ? entry.tag : "";
}

function mapPvpTagTitle(entry) {
  const bits = [`PK_TYPE ${entry.pk_type || "?"}`];
  if (entry.pk_zone_label) bits.push(entry.pk_zone_label);
  if (entry.map_index != null) bits.push(`map ${entry.map_index}`);
  return `Map trigger: ${bits.join(" · ")}`;
}

function mapPvpTagBadge(map) {
  const entry = mapPvpEntry(map);
  const tag = mapPvpTagLabel(map);
  if (!entry || !tag) return "";
  const key = tag === "PvP" ? "pvp" : "peace";
  return `<span class="badge map-pvp-badge map-pvp-badge--${key}" data-map-pvp="${key}" title="${esc(mapPvpTagTitle(entry))}">${tag}</span>`;
}

function mapAreaName(map) {
  const wk = map && map.world_key;
  const s = mapMetaFor(map);
  const override = MAP_AREA_OVERRIDES[wk] || MAP_AREA_OVERRIDES[s.effective.world_key];
  if (override) return override;
  return (map.area_en || map.area || map.region || "Other areas").trim() || "Other areas";
}
/* Maps category shown on the Maps hub. Weekly dungeon halls move out of the
   Dungeon region into their own Hero Trials category. */
function mapGroupName(map) {
  return mapStats(map).weekly ? "Hero Trials" : mapAreaName(map);
}
function mapArtSrc(map) {
  const { effective, worldKey } = mapMetaFor(map);
  const native = NATIVE_MAP_SPAWNS[worldKey];
  if (native) {
    // Native map: use its own zone tile only. Never fall back to a city image
    // or another map's art when the zone tile is missing (for example Colony War).
    if (native.zone_art && native.zone_art.available && native.zone_art.file) return native.zone_art.file;
    return null;
  }
  const zone = ZONE_ART[worldKey] || (effective.thumbnail_world_key ? ZONE_ART[effective.thumbnail_world_key] : null);
  if (zone && zone.file) return zone.file;
  const gem = mapGemFor(map);
  if (gem && gem.map_image) return gem.map_image;
  const thumbWk = effective.thumbnail_world_key;
  if (thumbWk && thumbWk !== worldKey) {
    const thumbZone = ZONE_ART[thumbWk];
    if (thumbZone && thumbZone.file) return thumbZone.file;
    const thumbGem = GEM_MAP_BY_WK.get(thumbWk);
    if (thumbGem && thumbGem.map_image) return thumbGem.map_image;
  }
  return null;
}

function mapStats(map) {
  const { effective, worldKey, native, meta } = mapMetaFor(map);
  const gem = mapGemFor(map);
  const canonicalIds = native ? native.monsters.map((nm) => Number(nm.monster_id)) : (effective.monster_ids || []);
  const canonicalCount = native ? native.monster_count : canonicalIds.length;
  const verifiedIds = native ? [] : [...new Set((effective.verified_monster_ids || []).map(Number))];
  const inferredIds = native ? [] : [...new Set((effective.patch_inferred_monster_ids || []).map(Number))];
  const gemCount = Number(gem && gem.monster_count ? gem.monster_count : 0);
  const noMonsters = native ? false : (effective.no_monsters === true || effective.classification === "town_safe_zone");
  const unconfirmed = native ? false : effective.classification === "unconfirmed";
  const weekly = effective.is_weekly_dungeon === true || !!(meta && meta.is_weekly_dungeon === true);
  const pending = canonicalCount === 0 && gemCount > 0 && !noMonsters;
  return { effective, worldKey, native, gem, canonicalIds, canonicalCount, verifiedIds, inferredIds, verifiedCount: verifiedIds.length, inferredCount: inferredIds.length, gemCount, noMonsters, unconfirmed, weekly, pending, hasIds: canonicalCount > 0 };
}

function mapVariantLabel(map) {
  const native = NATIVE_MAP_SPAWNS[map.world_key];
  const area = map.area_en || map.area || "";
  if (native && native.label && native.label.variant && native.label.variant !== area) return esc(native.label.variant);
  const meta = MAP_META[map.world_key] || {};
  if (meta.variant) return esc(meta.variant);
  const name = map.name_en || map.name || "";
  if (!window.__DUPLICATE_MAP_NAMES || !window.__DUPLICATE_MAP_NAMES.has(name)) return "";
  if (area && area !== name) return esc(area);
  const wk = map.world_key || "";
  const tail = wk.replace(/^WORLD_/, "").replace(/_0\d*$/, "").replace(/_/g, " ");
  return tail ? esc(tail) : "";
}

function mapCard(m) {
  const s = mapStats(m);
  const fieldBossTag = mapFieldBossTagHtml(m);
  const pvpBadge = mapPvpTagBadge(m);
  const name = mapDisplayName(m);
  const weeklyDay = s.weekly ? weeklyDungeonForWorld(s.worldKey) : null;
  const region = weeklyDay ? "Hero Trials" : (m.region || m.area || m.area_en || "");
  const metaBits = [];
  if (weeklyDay && weeklyDay.hall_name) metaBits.push(`Hero Trials · ${esc(weeklyDay.hall_name)}`);
  else if (region) metaBits.push(esc(region));
  if (m.floor) metaBits.push(esc(m.floor));
  const metaLine = metaBits.join(" · ");
  const weeklyToday = !!(weeklyDay && weeklyDungeonClock().dayIndex + 1 === Number(weeklyDay.day_index));
  const weeklyCardKey = weeklyDay ? String(weeklyDay.day_key || "") : "";
  const weeklyHeroes = weeklyDay && Array.isArray(weeklyDay.heroes)
    ? weeklyDay.heroes.map((hero) => (hero && hero.name) || "").filter(Boolean)
    : [];
  const allowedHeroesLine = weeklyHeroes.length
    ? `<div class="map-roster-line map-allowed-heroes" title="Allowed heroes: ${esc(weeklyHeroes.join(", "))}"><span>Allowed heroes:</span> ${esc(weeklyHeroes.join(", "))}</div>`
    : "";
  const entries = mapMonsterEntries(m);
  const positiveLootCount = entries.filter((monster) => (monster.drops || []).length > 0).length;
  const desc = m.description_en ? `<div class="map-desc">${esc(m.description_en)}</div>` : "";
  const artSrc = mapArtSrc(m);
  const artContent = artSrc
    ? `      <img class="map-artimg" src="${artSrc}" alt="${esc(name)} map art" loading="lazy" onerror="this.style.display='none';this.insertAdjacentHTML('afterend','<span class=&quot;map-art-placeholder&quot;>Map preview unavailable</span>')">`
    : m.image
      ? `<div class="map-art" title="Region art asset reference">art: ${esc(m.image)}</div>`
      : '<span class="map-art-placeholder">Map preview unavailable</span>';
  const artBlock = `<div class="map-artbox map-artbox--card${ZONE_ART[s.worldKey] ? " map-artbox--zone" : ""}">${artContent}</div>`;
  let badge;
  if (s.noMonsters) badge = '<span class="badge no-monsters">NO_MONSTERS</span>';
  else if (s.native) {
    const counts = [`<span class="badge evidence-native">${s.native.monster_count} native spawns</span>`];
    if (positiveLootCount) counts.unshift(`<span class="badge">${positiveLootCount} with loot</span>`);
    if (s.native.off_land_count > 0) counts.push(`<span class="badge map-offland-badge" title="Native spawn points that project outside visible map art">${s.native.off_land_count} off-art points</span>`);
    badge = counts.join("");
  }
  else if (s.hasIds) {
    const counts = [];
    if (s.verifiedCount > 0) counts.push(`<span class="badge evidence-verified">${s.verifiedCount} verified</span>`);
    if (s.inferredCount > 0) counts.push(`<span class="badge evidence-inferred">${s.inferredCount} inferred</span>`);
    if (counts.length === 0) counts.push(`<span class="badge">${s.canonicalCount} monsters</span>`);
    badge = `${positiveLootCount ? `<span class="badge">${positiveLootCount} with loot</span>` : ""}${counts.join("")}`;
  }
  else if (s.pending) badge = `<span class="badge pending">${s.gemCount} monsters (IDs pending)</span>`;
  else if (s.weekly) badge = '<span class="badge weekly">Weekly Dungeon</span><span class="badge spawn-empty">Spawn data pending</span>';
  else if (s.unconfirmed) badge = '<span class="badge unconfirmed">UNCONFIRMED</span>';
  else badge = '<span class="badge evidence-unresolved" title="No verified or inferred spawn data for this map">No spawn data</span>';
  const dropIds = new Set();
  entries.forEach((monster) => (monster.drops || []).forEach((id) => dropIds.add(id)));
  const previewNames = entries.slice(0, 5).map((monster) => esc(monster.name)).join(", ");
  const moreNames = entries.length > 5 ? ` +${entries.length - 5} more` : "";
  const locCount = s.native
    ? `${s.native.division_count} native region${s.native.division_count === 1 ? "" : "s"}`
    : `${s.verifiedCount + s.inferredCount}`;
  const rosterLine = entries.length
    ? `<div class="map-roster-line"><span>Monsters:</span> ${previewNames}${moreNames}</div>
       <div class="map-roster-line"><span>Drops:</span> ${dropIds.size} item${dropIds.size === 1 ? "" : "s"} · <span>Locations:</span> ${locCount}</div>`
    : "";
  const variant = s.weekly ? "" : mapVariantLabel(m);
  const hidden = isHiddenTestMap(m);
  return `<div class="card map-card${weeklyToday ? " map-weekly-today" : ""}${fieldBossTag ? " map-has-field-boss" : ""}" data-act="map" data-id="${m.id}"${weeklyDay ? ` data-weekly-card="${esc(weeklyCardKey)}"` : ""}>
    ${artBlock}
    <div class="card-name" title="${esc(name)}">${esc(name)}</div>
    <div class="map-meta">${metaLine}</div>
    ${allowedHeroesLine}
    ${rosterLine}
    <div class="card-tags">
      ${fieldBossTag}
      ${pvpBadge}
      ${badge}
      ${weeklyCardBadge(m)}
      ${variant ? `<span class="badge ${s.weekly ? "weekly" : "variant"}">${variant}</span>` : ""}
      ${hidden ? '<span class="badge hidden-test">Hidden test map</span>' : ""}
    </div>
    ${desc}
  </div>`;
}

/* ---------------- Region cards and region detail ---------------- */
function groupMapsByArea(list) {
  const groups = new Map();
  for (const map of list) {
    const area = mapGroupName(map);
    if (!groups.has(area)) groups.set(area, []);
    groups.get(area).push(map);
  }
  return [...groups.entries()]
    .map(([area, maps]) => ({
      area,
      maps: maps.slice().sort((a, b) => (a.name_en || a.name || "").localeCompare(b.name_en || b.name || "")),
    }))
    .sort((a, b) => a.area.localeCompare(b.area));
}

/* Hub region-card summary of its map tags. A uniform region shows one Peace or
   PvP badge (for example Hero Trials -> Peace, Katovic -> PvP); a mixed region
   shows the count of Peace and PvP maps. */
function regionPvpSummaryHtml(maps) {
  const list = Array.isArray(maps) ? maps : [];
  const counts = { Peace: 0, PvP: 0 };
  list.forEach((m) => {
    const tag = mapPvpTagLabel(m);
    if (tag) counts[tag]++;
  });
  if (!list.length || (!counts.Peace && !counts.PvP)) return "";
  if (!counts.Peace || !counts.PvP) {
    const tag = counts.Peace ? "Peace" : "PvP";
    const key = tag === "PvP" ? "pvp" : "peace";
    const title = list.length === 1 ? `1 map tagged ${tag}` : `All ${list.length} maps tagged ${tag}`;
    return `<div class="region-pvp-summary" aria-label="Map zone tags"><span class="badge map-pvp-badge map-pvp-badge--${key}" data-region-pvp="${key}" title="${title}">${tag}</span></div>`;
  }
  const parts = [];
  if (counts.Peace) parts.push(`<span class="badge map-pvp-count map-pvp-count--peace" title="${counts.Peace} map${counts.Peace === 1 ? "" : "s"} tagged Peace">Peace ${counts.Peace}</span>`);
  if (counts.PvP) parts.push(`<span class="badge map-pvp-count map-pvp-count--pvp" title="${counts.PvP} map${counts.PvP === 1 ? "" : "s"} tagged PvP">PvP ${counts.PvP}</span>`);
  return `<div class="region-pvp-summary" aria-label="Map zone tags">${parts.join("")}</div>`;
}

function regionSummary(maps) {
  const monsterIds = new Set();
  const itemIds = new Set();
  let mappedCount = 0;
  for (const map of maps) {
    const stats = mapStats(map);
    if (stats.hasIds || stats.noMonsters) mappedCount++;
    mapMonsterEntries(map).forEach((monster) => {
      monsterIds.add(Number(monster.id));
      (monster.drops || []).forEach((id) => itemIds.add(Number(id)));
    });
  }
  const pct = maps.length ? Math.round((mappedCount / maps.length) * 100) : 0;
  return { maps, mapCount: maps.length, monsterCount: monsterIds.size, itemCount: itemIds.size, pct };
}

function mapRegionCard(group) {
  const summary = regionSummary(group.maps);
  const isHeroTrials = group.area === "Hero Trials";
  const first = group.maps[0];
  const artSrc = first ? mapArtSrc(first) : null;
  const artContent = artSrc
    ? `<img class="region-artimg" src="${artSrc}" alt="${esc(group.area)} region map" loading="lazy" onerror="this.style.display='none'">`
    : '<span class="map-art-placeholder">Region preview unavailable</span>';
  return `<div class="card region-card" data-act="region" data-area="${esc(group.area)}" tabindex="0" role="button" aria-label="Open ${esc(group.area)} ${isHeroTrials ? "category" : "maps"}">
    <div class="region-artbox">${artContent}<div class="region-art-shade"></div><div class="region-art-title">${esc(group.area)}</div></div>
    <div class="region-card-body">
      <div class="region-card-stats">
        <span><b>${summary.mapCount}</b> map${summary.mapCount === 1 ? "" : "s"}</span>
        <span><b>${summary.monsterCount}</b> monster${summary.monsterCount === 1 ? "" : "s"}</span>
        <span><b>${summary.itemCount}</b> drop${summary.itemCount === 1 ? "" : "s"}</span>
      </div>
      ${regionPvpSummaryHtml(group.maps)}
      ${regionFieldBossSummaryHtml(group.maps)}
      <div class="region-progress" title="Maps with spawn or safe-zone data: ${summary.pct}%"><div class="region-progress-fill" style="width:${summary.pct}%"></div></div>
      <div class="region-card-foot"><span>${isHeroTrials ? "Open category" : "Open region"}</span><span>${summary.pct}% mapped</span></div>
    </div>
  </div>`;
}

function openRegion(area) {
  const isHeroTrials = area === "Hero Trials";
  let maps = DB.maps
    .filter((m) => mapGroupName(m) === area && !isHiddenTestMap(m));
  if (currentSection === "maps") {
    const visibleIds = new Set(currentList().map((m) => String(m.id)));
    maps = maps.filter((m) => visibleIds.has(String(m.id)));
  }
  maps = maps.sort((a, b) => (a.name_en || a.name || "").localeCompare(b.name_en || b.name || ""));
  if (!maps.length) return;
  const summary = regionSummary(maps);
  const first = maps[0];
  const artSrc = mapArtSrc(first);
  const art = artSrc
    ? `<div class="region-modal-art"><img src="${artSrc}" alt="${esc(area)} region map" onerror="this.style.display='none'"></div>`
    : "";
  const metrics = `<div class="region-modal-metrics">
    <span><b>${summary.mapCount}</b> map${summary.mapCount === 1 ? "" : "s"}</span><span><b>${summary.monsterCount}</b> monster${summary.monsterCount === 1 ? "" : "s"}</span>
    <span><b>${summary.itemCount}</b> drop${summary.itemCount === 1 ? "" : "s"}</span><span><b>${summary.pct}%</b> mapped</span>
  </div>`;
  const html = `
    <button class="btn sm modal-close" data-close aria-label="Close">×</button>
    <div class="region-modal-head">
      ${art}
      <div><div class="m-title">${esc(area)}</div>
      <div class="m-sub">${isHeroTrials ? "Hero Trials · weekly dungeons · one hall each day" : "Region maps · open a map for monsters, drops and spawn locations"}</div></div>
    </div>
    ${metrics}
    <div class="grid region-map-grid">${maps.map(mapCard).join("")}</div>
    <div class="m-actions"><button class="btn sm" data-act="goto" data-id="maps">${isHeroTrials ? "← All maps" : "← All regions"}</button></div>`;
  openModal(html, "modal-panel--region");
  if (isHeroTrials) {
    // Bring the current Hero Trials hall into view on small screens, where the
    // alphabetical card list can push today's card below the fold.
    const panel = document.getElementById("modal-panel");
    const todayCard = panel && typeof panel.querySelector === "function" ? panel.querySelector(".map-card.map-weekly-today") : null;
    if (todayCard && typeof todayCard.scrollIntoView === "function") todayCard.scrollIntoView({ block: "center", inline: "nearest" });
  }
}

/* =========================================================================
   Native Collection Book (Hero, Item, Pet and Monster collections)
   Data: data/collection_data.json (built by tools/build_collection_data.py).
   Progress and bookmarks persist in user_state.json through /api/state.
   ========================================================================= */
const COLL_GRADES = [5, 4, 3, 2, 1];
const COLL_GRADE_LABELS = { 1: "Normal", 2: "Magic", 3: "Rare", 4: "Epic", 5: "Legendary" };
const COLL_ITEM_TABS = [
  { key: "attack", label: "Attack" },
  { key: "defense", label: "Defense" },
  { key: "etc", label: "ETC" },
  { key: "event", label: "Event" },
];

function collNum(n) {
  const value = Number(n);
  return Number.isFinite(value) ? value.toLocaleString("en-US") : String(n == null ? "" : n);
}

function isCollectionView() {
  return (currentSection === "characters" && characterSubView === "collection")
    || (currentSection === "items" && itemSubView === "collection")
    || (currentSection === "monsters" && monsterSubView === "collection");
}

function isPetCollectionView() {
  return currentSection === "characters" && characterSubView === "collection" && heroCollectionTab === "pets";
}

function collectionBookTitle() {
  if (currentSection === "characters") return isPetCollectionView() ? "Pet Collection" : "Hero Collections";
  if (currentSection === "items") return "Item Collections";
  return "Monster Collections";
}

function collectionSearchPlaceholder() {
  if (currentSection === "characters") return isPetCollectionView() ? "Search pets, bonuses or sources..." : "Search hero groups, heroes or bonuses...";
  if (currentSection === "items") return "Search item collections, items or sources...";
  return "Search regions, monsters or pieces...";
}

function collMissingHtml() {
  return '<div class="coll-view"><div class="coll-empty"><div class="big">📖</div><div>Collection data is not loaded. Run <code>tools/build_collection_data.py</code> and reload.</div></div></div>';
}

function collPct(done, total) {
  return total > 0 ? Math.max(0, Math.min(100, Math.round((done / total) * 100))) : 0;
}

function collProgressHtml(done, total) {
  return `<div class="coll-progress" role="progressbar" aria-valuemin="0" aria-valuemax="${total}" aria-valuenow="${done}"><span style="width:${collPct(done, total)}%"></span></div>`;
}

function collBonusChips(bonuses, max) {
  const list = Array.isArray(bonuses) ? bonuses : [];
  if (!list.length) return '<span class="coll-muted">No listed bonus</span>';
  const shown = max && list.length > max ? list.slice(0, max) : list;
  const more = list.length - shown.length;
  return shown.map((b) => `<span class="coll-bonus">${esc(b.display_text || b.label || "")}</span>`).join("")
    + (more > 0 ? `<span class="coll-bonus coll-bonus--more" title="${esc(list.map((b) => b.display_text || b.label).join(" · "))}">+${more} more</span>` : "");
}

function collStarButton(key, label, extraAttrs) {
  const on = collectionBookmarks.has(key);
  return `<button type="button" class="coll-star${on ? " is-on" : ""}" data-act="coll-toggle" data-list="bookmarks" data-key="${esc(key)}" aria-pressed="${on}" aria-label="${esc(label)}" title="${esc(label)}"${extraAttrs || ""}>${on ? "★" : "☆"}</button>`;
}

function collCheckButton(key, checked, label, extraClass, extraAttrs) {
  return `<button type="button" class="coll-check${extraClass ? " " + extraClass : ""}${checked ? " is-on" : ""}" data-act="coll-toggle" data-list="owned" data-key="${esc(key)}" aria-pressed="${checked}" aria-label="${esc(label)}" title="${esc(label)}"${extraAttrs || ""}><span class="coll-check-mark" aria-hidden="true">${checked ? "✓" : "○"}</span><span class="coll-check-label">${checked ? "Collected" : "Mark"}</span></button>`;
}

function collToggleToolButton(act, on, text, extraAttrs) {
  return `<button type="button" class="coll-tool-btn${on ? " is-on" : ""}" data-act="${act}" aria-pressed="${on}"${extraAttrs || ""}>${text}</button>`;
}

function collHideCompletedButton() {
  return collToggleToolButton("coll-hide-completed", collectionHideCompleted, "Hide completed", ' title="Hide collection groups that are fully checked"');
}

function collResetButton() {
  return '<button type="button" class="coll-tool-btn coll-tool-btn--danger" data-act="coll-reset-progress" title="Uncheck all collection progress and clear saved hero growth totals. Bookmarks and wishlist stay.">Reset progress</button>';
}

function collStatTotalButton() {
  return '<button type="button" class="coll-tool-btn coll-tool-btn--primary" data-act="coll-stat-total" title="Show totals from your checked collection bonuses">My Stat Total</button>';
}

function collStatDisplayText(label, ability, percent, value) {
  const amount = Math.abs(Number(value));
  const number = amount.toLocaleString("en-US");
  if (ability === "COOL_TIME_IN") {
    return `${label} ${Number(value) >= 0 ? "-" : "+"}${number}`;
  }
  return `${label} ${Number(value) >= 0 ? "+" : "-"}${number}${percent ? "%" : ""}`;
}

function collTodayDateString() {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

function collStatAsOfDate(value) {
  return typeof value === "string" && /^\d{4}-\d{2}-\d{2}$/.test(value) ? value : collTodayDateString();
}

// Item groups with dates count only inside their start/end window. Compare calendar days.
function itemGroupActiveOn(g, today) {
  const day = today || collTodayDateString();
  const start = String((g && g.date_start) || "").slice(0, 10);
  const end = String((g && g.date_end) || "").slice(0, 10);
  return (!start || start <= day) && (!end || day <= end);
}

// Sum collection bonuses from checked entries only. See the modal rules for limits.
function collectionStatTotals(today) {
  const asOf = collStatAsOfDate(today);
  const totals = new Map();
  const summary = {
    bonusCount: 0,
    heroes: { checked: 0, total: 0, tiers: 0 },
    items: { counted: 0, active: 0, total: 0 },
    monsters: { levelsChecked: 0, levelsTotal: 0, tiers: 0 },
    pets: { checked: 0, total: 0, tiers: 0 },
  };
  const addBonus = (bonus) => {
    if (!bonus || typeof bonus !== "object") return;
    const abilityType = Number(bonus.ability_type);
    const value = Number(bonus.value);
    if (!Number.isFinite(abilityType) || !abilityType || !Number.isFinite(value) || value === 0) return;
    let row = totals.get(abilityType);
    if (!row) {
      row = {
        ability_type: abilityType,
        ability: bonus.ability || "",
        label: bonus.label || bonus.ability || "Type " + abilityType,
        percent: Boolean(bonus.percent),
        value: 0,
        count: 0,
      };
      totals.set(abilityType, row);
    }
    row.value += value;
    row.count += 1;
    summary.bonusCount += 1;
  };

  // Items: count only checked groups inside their date window at the local date.
  const itemGroups = (DB.collections && DB.collections.items && DB.collections.items.groups) || [];
  summary.items.total = itemGroups.length;
  for (const g of itemGroups) {
    if (!itemGroupActiveOn(g, asOf)) continue;
    summary.items.active += 1;
    if (!itemGroupComplete(g)) continue;
    summary.items.counted += 1;
    for (const bonus of g.bonuses || []) addBonus(bonus);
  }

  // Monsters: a region tier counts when checked levels reach its level value.
  const monsterGroups = (DB.collections && DB.collections.monsters && DB.collections.monsters.groups) || [];
  for (const g of monsterGroups) {
    let doneLevels = 0;
    for (const m of g.monsters || []) {
      for (const level of m.levels || []) {
        summary.monsters.levelsTotal += 1;
        if (collectionOwned.has(monsterOwnedKey(g, m, level.level))) doneLevels += 1;
      }
    }
    summary.monsters.levelsChecked += doneLevels;
    for (const tier of g.bonus_tiers || []) {
      if (Number(tier.level_value) > doneLevels) continue;
      summary.monsters.tiers += 1;
      for (const bonus of tier.bonuses || []) addBonus(bonus);
    }
  }

  // Pets: a grade tier counts when checked collectible pets of that grade reach it.
  const petRoot = (DB.collections && DB.collections.pets) || {};
  const collectiblePets = (petRoot.pets || []).filter((p) => p.collectible);
  summary.pets.total = collectiblePets.length;
  summary.pets.checked = collectiblePets.filter((p) => collectionOwned.has(petOwnedKey(p))).length;
  for (const grade of petRoot.tiers || []) {
    const gradePets = collectiblePets.filter((p) => Number(p.grade) === Number(grade.grade));
    const owned = gradePets.filter((p) => collectionOwned.has(petOwnedKey(p))).length;
    for (const tier of grade.tiers || []) {
      if (Number(tier.threshold) > owned) continue;
      summary.pets.tiers += 1;
      for (const bonus of tier.bonuses || []) addBonus(bonus);
    }
  }

  // Heroes: growth tiers unlock from entered combined totals. Level also starts
  // at 1 level per checked hero, so owned heroes always count as a lower bound.
  const heroGroups = (DB.collections && DB.collections.heroes && DB.collections.heroes.groups) || [];
  for (const g of heroGroups) {
    const heroes = g.heroes || [];
    const checked = heroes.filter((h) => collectionOwned.has(heroOwnedKey(g, h))).length;
    summary.heroes.total += Number(g.hero_count) || heroes.length;
    summary.heroes.checked += checked;
    const types = (g.growth && g.growth.types) || [];
    for (const type of types) {
      const total = heroGrowTotal(g, type.grow_type);
      for (const row of type.rows || []) {
        if (Number(row.value) > total) continue;
        summary.heroes.tiers += 1;
        for (const bonus of row.bonuses || []) addBonus(bonus);
      }
    }
  }

  const stats = [...totals.values()]
    .filter((row) => row.value !== 0)
    .sort((a, b) => a.ability_type - b.ability_type)
    .map((row) => ({
      ...row,
      display_text: collStatDisplayText(row.label, row.ability, row.percent, row.value),
    }));
  const labelCounts = new Map();
  for (const row of stats) {
    const key = `${row.label}|${row.percent ? "percent" : "flat"}`;
    labelCounts.set(key, (labelCounts.get(key) || 0) + 1);
  }
  for (const row of stats) {
    row.duplicate_label = labelCounts.get(`${row.label}|${row.percent ? "percent" : "flat"}`) > 1;
  }
  return { stats, summary, today: asOf };
}

function collectionStatTotalHtml(today) {
  const totals = collectionStatTotals(today);
  const s = totals.summary;
  const statCards = totals.stats.length
    ? totals.stats.map((row) => {
        const countText = `${collNum(row.count)} bonus${row.count === 1 ? "" : "es"}`;
        const sub = row.duplicate_label && row.ability ? `${countText} · ${row.ability}` : countText;
        return `<div class="coll-stat-total-item"><div class="v">${esc(row.display_text)}</div><div class="k">${esc(sub)}</div></div>`;
      }).join("")
    : "";
  const statsBlock = totals.stats.length
    ? `<div class="coll-stat-total-grid">${statCards}</div>`
    : '<div class="coll-empty coll-stat-total-empty"><div class="big">∑</div><div>No collection rewards are unlocked yet. Check items, monsters, pets or heroes in Collections to see totals.</div></div>';
  const sources = [
    {
      label: "Items",
      value: `Groups counted: ${collNum(s.items.counted)} of ${collNum(s.items.active)} active`,
      note: `Checked groups whose date window includes ${totals.today}.`,
    },
    {
      label: "Monsters",
      value: `Tiers: ${collNum(s.monsters.tiers)} · Levels checked: ${collNum(s.monsters.levelsChecked)} / ${collNum(s.monsters.levelsTotal)}`,
      note: "Checked levels in each region.",
    },
    {
      label: "Pets",
      value: `Tiers: ${collNum(s.pets.tiers)} · Collectible pets checked: ${collNum(s.pets.checked)} / ${collNum(s.pets.total)}`,
      note: "Checked collectible pets in each grade.",
    },
    {
      label: "Heroes",
      value: `Growth tiers reached: ${collNum(s.heroes.tiers)} · Heroes checked: ${collNum(s.heroes.checked)} / ${collNum(s.heroes.total)}`,
      note: "A group counts only when every hero in it is checked; its Level, Skill Level and Costume totals then add up from the hero fields you enter (each checked hero adds 1 level).",
    },
  ].map((x) => `<div class="coll-stat-total-source"><div class="k">${esc(x.label)}</div><div class="v">${esc(x.value)}</div><div class="note">${esc(x.note)}</div></div>`).join("");
  const countLine = `${collNum(s.bonusCount)} bonus${s.bonusCount === 1 ? "" : "es"} counted across ${collNum(totals.stats.length)} stat${totals.stats.length === 1 ? "" : "s"}.`;
  return `<button class="btn sm modal-close" data-close aria-label="Close">×</button>
    <div class="m-title">My Stat Total</div>
    <div class="m-sub">${esc(countLine)}</div>
    <div class="section-title">Earned bonuses</div>
    ${statsBlock}
    <div class="section-title">What counts</div>
    <div class="coll-stat-total-breakdown">${sources}</div>
    <div class="section-title">Sum rule and limits</div>
    <ul class="coll-stat-total-rules">
      <li><strong>Count once:</strong> each earned reward counts one time.</li>
      <li><strong>Items:</strong> a group counts when every item row in it is checked and its date window includes today. Expired limited-term groups do not count.</li>
      <li><strong>Monsters:</strong> a region tier counts when the checked levels in that region reach the tier level.</li>
      <li><strong>Pets:</strong> a grade tier counts when checked collectible pets of that grade reach the tier number. Event pets do not count.</li>
      <li><strong>Heroes:</strong> a collection group counts only when every hero in it is checked. Its Level, Skill Level and Costume fields then unlock and their tiers use the totals you enter for each hero (each checked hero adds 1 level by default).</li>
      <li><strong>Adding:</strong> values add by ability type. Flat and percent bonuses stay separate. Bonuses from different tabs can add to the same stat.</li>
      <li><strong>Limits:</strong> this uses the checked boxes and entered hero growth totals in this tracker. It does not read your game save. It does not apply in-game caps, rounding or hidden formulas. It is not verified in game. Item date windows use your local calendar date; server reset times are not checked.</li>
    </ul>
    <div class="m-actions"><button class="btn sm" type="button" data-close>Close</button></div>`;
}

function openCollectionStatTotal(today) {
  if (!DB.collections) return;
  openModal(collectionStatTotalHtml(today), "modal-panel--stat-total");
}

function heroGroupComplete(g) {
  return Boolean(g && g.hero_count > 0 && (g.heroes || []).length && g.heroes.every((h) => collectionOwned.has(heroOwnedKey(g, h))));
}

function heroGroupByConnect(groupKey) {
  return (((DB.collections && DB.collections.heroes) || {}).groups || [])
    .find((g) => String(g.connect_index) === String(groupKey)) || null;
}

function heroGroupByHeroIndex(heroKey) {
  return (((DB.collections && DB.collections.heroes) || {}).groups || [])
    .find((g) => (g.heroes || []).some((h) => String(h.hero_index) === String(heroKey))) || null;
}

function itemGroupComplete(g) {
  return Boolean(g && g.row_count > 0 && (g.rows || []).length && g.rows.every((r) => collectionOwned.has(itemOwnedKey(g, r))));
}

function monsterGroupComplete(g) {
  const monsters = g && g.monsters ? g.monsters : [];
  return monsters.length > 0 && monsters.every((m) => (m.levels || []).length > 0 && m.levels.every((l) => collectionOwned.has(monsterOwnedKey(g, m, l.level))));
}

function resetCollectionProgress() {
  if (!collectionOwned.size && !collectionHeroGrow.size) {
    showToast("No collection progress to reset.", "warn");
    return Promise.resolve(false);
  }
  const ok = (typeof window !== "undefined" && typeof window.confirm === "function")
    ? window.confirm("Reset all collection progress and hero growth totals? Bookmarks and wishlist stay.")
    : true;
  if (!ok) return Promise.resolve(false);
  return queueCollectionWrite(async () => {
    try {
      const s = await api("/api/state/collection/reset", { method: "POST" });
      applyCollectionState(s);
      _clearFilterCache();
      render();
      refreshFilterUi();
      showToast("Collection progress reset.");
      return true;
    } catch (e) {
      showToast("Could not reset progress: " + (e && e.message ? e.message : "request failed"), "err");
      return false;
    }
  });
}

function collMonsterButton(monsterId, name) {
  const id = Number(monsterId);
  if (byId.monster && (byId.monster.has(id) || byId.monster.has(monsterId))) {
    return `<button type="button" class="coll-inline-link" data-act="monster" data-id="${esc(monsterId)}" data-merged="0">${esc(name)}</button>`;
  }
  return `<span>${esc(name)}</span>`;
}

function collItemButton(itemId, name, cls) {
  const id = Number(itemId);
  if (byId.item && byId.item.has(id)) {
    return `<button type="button" class="coll-inline-link${cls ? " " + cls : ""}" data-act="item" data-id="${id}" title="Open ${esc(name)} item details">${esc(name)}</button>`;
  }
  return `<span class="${cls || ""}">${esc(name)}</span>`;
}

function collHeroButton(hero) {
  return `<button type="button" class="coll-inline-link coll-hero-name" data-act="character" data-id="${esc(hero.id || hero.code || hero.hero_index)}">${esc(hero.name)}</button>`;
}

function collRecipeButton(recipeIndex) {
  const recipes = (DB.crafting && DB.crafting.recipes) || [];
  const found = recipes.some((r) => String(r.craft_index) === String(recipeIndex));
  if (!found) return `<span class="coll-source-mini">Recipe ${esc(recipeIndex)}</span>`;
  return `<button type="button" class="coll-inline-link" data-act="craft" data-id="${esc(recipeIndex)}">Recipe ${esc(recipeIndex)}</button>`;
}

/* ---------------- K90 status effect, trait and damage-type reference ---------------- */
// Reference modal code lives in static/js/reference.js (loaded before this file).

/* ---------------- Collection Book top-level views ---------------- */
function collectionViewHtml() {
  if (!DB.collections) return collMissingHtml();
  if (currentSection === "characters") {
    const d = DB.collections.heroes;
    const groups = d.groups || [];
    const totalHeroes = groups.reduce((n, g) => n + g.hero_count, 0);
    const ownedHeroes = groups.reduce((n, g) => n + g.heroes.filter((h) => collectionOwned.has(heroOwnedKey(g, h))).length, 0);
    const pets = DB.collections.pets.pets || [];
    const collectible = pets.filter((p) => p.collectible);
    const ownedPets = collectible.filter((p) => collectionOwned.has(`p:${p.pet_index}`)).length;
    const tabs = `<div class="coll-tabs" role="tablist" aria-label="Hero and Pet Collection tabs">
      <button type="button" class="coll-tab${heroCollectionTab === "hero" ? " active" : ""}" data-act="coll-hero-tab" data-tab="hero" role="tab" aria-selected="${heroCollectionTab === "hero"}">Hero Collection <span class="coll-tab-count">${ownedHeroes}/${totalHeroes}</span></button>
      <button type="button" class="coll-tab${heroCollectionTab === "pets" ? " active" : ""}" data-act="coll-hero-tab" data-tab="pets" role="tab" aria-selected="${heroCollectionTab === "pets"}">Pet Collection <span class="coll-tab-count">${ownedPets}/${collectible.length}</span></button>
    </div>`;
    return `<div class="coll-view coll-hero-view">${tabs}${heroCollectionTab === "pets" ? renderPetCollectionView() : renderHeroGroupsView()}</div>`;
  }
  if (currentSection === "items") return `<div class="coll-view coll-item-view">${renderItemCollectionView()}</div>`;
  return `<div class="coll-view coll-monster-view">${renderMonsterCollectionView()}</div>`;
}

function heroOwnedKey(group, hero) { return `h:${group.connect_index}:${hero.hero_index}`; }
function heroBookmarkKey(group) { return `hero-group:${group.collection_index}`; }
function itemOwnedKey(group, row) { return `i:${group.collection_index}:${row.row_key}`; }
function itemBookmarkKey(group) { return `item-group:${group.collection_index}`; }
function monsterOwnedKey(group, monster, level) { return `m:${group.collection_index}:${monster.monster_index}:${level}`; }
function monsterBookmarkKey(group) { return `monster-group:${group.collection_index}`; }
function petOwnedKey(pet) { return `p:${pet.pet_index}`; }
function petBookmarkKey(pet) { return `pet:${pet.pet_index}`; }

function collectionSubText() {
  if (!DB.collections) return "Collection data not loaded";
  if (currentSection === "characters") {
    if (heroCollectionTab === "pets") {
      const pets = DB.collections.pets.pets || [];
      const collectible = pets.filter((p) => p.collectible);
      const owned = collectible.filter((p) => collectionOwned.has(petOwnedKey(p))).length;
      return `${owned}/${collectible.length} collectible pets checked · ${pets.length - collectible.length} event pet · eggs, tickets and pet bonuses`;
    }
    const groups = DB.collections.heroes.groups || [];
    const total = groups.reduce((n, g) => n + g.hero_count, 0);
    const owned = groups.reduce((n, g) => n + g.heroes.filter((h) => collectionOwned.has(heroOwnedKey(g, h))).length, 0);
    const done = groups.filter((g) => g.hero_count > 0 && g.heroes.every((h) => collectionOwned.has(heroOwnedKey(g, h)))).length;
    return `${owned}/${total} heroes checked · ${done}/${groups.length} groups complete · native collection bonuses`;
  }
  if (currentSection === "items") {
    const s = DB.collections.items.summary || {};
    const checked = collectionOwned.size ? [...collectionOwned].filter((k) => k.startsWith("i:")).length : 0;
    return `${s.active_groups || 0} active groups (${s.total_groups || 0} total) · ${checked}/${s.total_rows || 0} rows checked · craftable filter and source links`;
  }
  const groups = DB.collections.monsters.groups || [];
  const stats = monsterCollectionStats(groups);
  return `${stats.maxed}/${stats.monsters} monsters maxed · ${stats.levelsDone}/${stats.levelsTotal} levels checked · ${groups.length} regions`;
}

function collEmptyHtml(message, extraHtml) {
  return `<div class="coll-empty"><div class="big">🔎</div><div>${esc(message)}</div>${extraHtml || ""}</div>`;
}

/* ---------------- Hero Collection tab ---------------- */
// Per-hero growth fields. Group totals add up from the heroes you own.
const COLL_HERO_GROW_FIELDS = [
  { growType: 0, label: "Level", aria: "level", min: 1, max: 80 },
  { growType: 1, label: "Skill level", aria: "skill level", min: 0, max: 40 },
  { growType: 2, label: "Costumes", aria: "costumes owned", min: 0, max: 2 },
];

function heroGrowStateKey(group, growType) {
  const groupKey = group && group.connect_index != null ? group.connect_index : "";
  return `${groupKey}:${Number(growType)}`;
}

// Old saved combined totals (connect_index:grow_type) remain as a fallback when
// no individual hero values exist yet for the group.
function heroGrowEnteredValue(group, growType) {
  const value = Number(collectionHeroGrow.get(heroGrowStateKey(group, growType)));
  return Number.isFinite(value) && value > 0 ? Math.trunc(value) : 0;
}

function heroGrowHeroKey(hero, growType) {
  return `h:${hero && hero.hero_index != null ? hero.hero_index : ""}:${Number(growType)}`;
}

function heroGrowHeroValue(hero, growType) {
  const value = Number(collectionHeroGrow.get(heroGrowHeroKey(hero, growType)));
  return Number.isFinite(value) && value > 0 ? Math.trunc(value) : 0;
}

function collHeroGrowField(growType) {
  return COLL_HERO_GROW_FIELDS.find((f) => f.growType === Number(growType)) || COLL_HERO_GROW_FIELDS[0];
}

function collHeroGrowSliderText(field, value) {
  return `${field.label} ${collNum(value)}`;
}

// Per-hero slider max from the local growth tiers: the top tier is a group total,
// so divide it by the number of heroes in that group. Constants are the fallback.
let collHeroGrowMaxCache = { groups: null, max: {} };
function collHeroGrowDataMax(field) {
  const groups = (DB.collections && DB.collections.heroes && DB.collections.heroes.groups) || [];
  if (collHeroGrowMaxCache.groups !== groups) {
    const max = {};
    for (const f of COLL_HERO_GROW_FIELDS) max[f.growType] = f.max;
    for (const g of groups) {
      const heroCount = Math.max(1, (g.heroes || []).length || Number(g.hero_count) || 1);
      for (const type of (g.growth && g.growth.types) || []) {
        const growType = Number(type.grow_type);
        const top = Math.max(0, ...((type.rows || []).map((r) => Number(r.value) || 0)));
        if (!Number.isFinite(top) || top <= 0) continue;
        max[growType] = Math.max(max[growType] || 0, Math.ceil(top / heroCount));
      }
    }
    collHeroGrowMaxCache = { groups, max };
  }
  return collHeroGrowMaxCache.max[field.growType] || field.max;
}

// Saved values above the base range keep a larger ceiling while the page is open.
const collHeroGrowCeilings = new Map();
function collHeroGrowLimits(hero, field) {
  const baseMax = collHeroGrowDataMax(field);
  const saved = hero ? heroGrowHeroValue(hero, field.growType) : 0;
  const key = hero ? heroGrowHeroKey(hero, field.growType) : "";
  if (key && saved > baseMax) {
    collHeroGrowCeilings.set(key, Math.max(collHeroGrowCeilings.get(key) || 0, saved));
  }
  const ceiling = key && saved > 0 ? Math.max(saved, collHeroGrowCeilings.get(key) || 0) : 0;
  const max = Math.max(baseMax, ceiling);
  const value = saved > 0 ? Math.min(saved, max) : field.min;
  return { saved, value, max };
}

function collHeroGrowFieldHtml(hero, field, allDone, lockedNote) {
  const limits = collHeroGrowLimits(hero, field);
  const value = limits.value;
  const max = limits.max;
  const locked = allDone ? "" : " disabled";
  const title = allDone ? `${field.label} from ${collNum(field.min)} to ${collNum(max)}` : lockedNote;
  return `<label class="coll-hero-grow-field">
    <span class="coll-hero-grow-head"><span class="coll-hero-grow-name">${esc(field.label)}</span><b class="coll-hero-grow-value" data-coll-grow-value>${esc(collNum(value))}</b></span>
    <input class="coll-hero-grow-range" type="range" min="${field.min}" max="${max}" step="1" value="${value}" data-act="coll-hero-grow-hero" data-hero="${esc(hero.hero_index)}" data-grow-type="${field.growType}" aria-label="${esc(hero.name)} ${esc(field.aria)}" aria-valuetext="${esc(collHeroGrowSliderText(field, value))}" title="${esc(title)}"${locked}>
    <span class="coll-hero-grow-scale" aria-hidden="true"><span>${esc(collNum(field.min))}</span><span>${esc(collNum(max))}</span></span>
  </label>`;
}

function heroHasGrowValues(group, growType) {
  return ((group && group.heroes) || []).some((h) => heroGrowHeroValue(h, growType) > 0);
}

function heroGroupCheckedCount(group) {
  return ((group && group.heroes) || []).filter((h) => collectionOwned.has(heroOwnedKey(group, h))).length;
}

// Growth fields unlock only when every hero in the collection is checked.
// After unlock, owned heroes add their own values; a hero with no level entered counts as level 1.
function heroGrowHeroTotal(group, growType) {
  if (!heroGroupComplete(group)) return 0;
  let total = 0;
  for (const h of (group && group.heroes) || []) {
    if (!collectionOwned.has(heroOwnedKey(group, h))) continue;
    const value = heroGrowHeroValue(h, growType);
    total += Number(growType) === 0 ? Math.max(1, value) : value;
  }
  return total;
}

function heroGrowTotal(group, growType) {
  if (!heroGroupComplete(group)) return 0;
  const fromHeroes = heroGrowHeroTotal(group, growType);
  if (heroHasGrowValues(group, growType)) return fromHeroes;
  const legacy = heroGrowEnteredValue(group, growType);
  return legacy > 0 ? Math.max(legacy, fromHeroes) : fromHeroes;
}

function heroGrowLegacyOnly(group, growType) {
  return heroGroupComplete(group) && !heroHasGrowValues(group, growType) && heroGrowEnteredValue(group, growType) > 0;
}

function collAggregateBonuses(bonuses) {
  const totals = new Map();
  for (const bonus of bonuses || []) {
    if (!bonus || typeof bonus !== "object") continue;
    const abilityType = Number(bonus.ability_type);
    const value = Number(bonus.value);
    if (!Number.isFinite(abilityType) || !abilityType || !Number.isFinite(value) || value === 0) continue;
    let row = totals.get(abilityType);
    if (!row) {
      row = {
        ability_type: abilityType,
        ability: bonus.ability || "",
        label: bonus.label || bonus.ability || "Type " + abilityType,
        percent: Boolean(bonus.percent),
        value: 0,
      };
      totals.set(abilityType, row);
    }
    row.value += value;
  }
  return [...totals.values()].map((row) => ({
    ...row,
    display_text: collStatDisplayText(row.label, row.ability, row.percent, row.value),
  }));
}

function heroGrowthInfo(group) {
  const types = (group && group.growth && group.growth.types) || [];
  const checked = heroGroupCheckedCount(group);
  const bonuses = [];
  let tiersReached = 0;
  let tiersTotal = 0;
  const parts = types.map((type) => {
    const rows = (type.rows || []).slice().sort((a, b) => Number(a.value) - Number(b.value));
    const growType = Number(type.grow_type);
    const total = heroGrowTotal(group, growType);
    const min = growType === 0 ? checked : 0;
    const reached = rows.filter((row) => Number(row.value) <= total);
    const next = rows.find((row) => Number(row.value) > total) || null;
    const top = rows.length ? Number(rows[rows.length - 1].value) : 0;
    tiersReached += reached.length;
    tiersTotal += rows.length;
    for (const row of reached) for (const bonus of row.bonuses || []) bonuses.push(bonus);
    return {
      type, growType, rows, total, min, top, reached, next,
      reachedCount: reached.length,
      entered: heroGroupComplete(group) ? heroGrowEnteredValue(group, growType) : 0,
      label: type.label || ({ 0: "Level", 1: "Skill Level", 2: "Costume" }[growType] || "Tier"),
    };
  });
  return { parts, tiersReached, tiersTotal, bonuses: collAggregateBonuses(bonuses) };
}

function heroGrowStepLabel(growType, value) {
  const number = collNum(value);
  if (Number(growType) === 1) return `Skill ${number}`;
  if (Number(growType) === 2) return `Costume ${number}`;
  return `Level ${number}`;
}

function heroGrowthPanelHtml(group, part) {
  const rowsHtml = part.rows.map((row) => {
    const isReached = Number(row.value) <= part.total;
    const isNext = part.next === row;
    return `<div class="coll-growth-row${isReached ? " is-reached" : ""}${isNext ? " is-next" : ""}">
      <span class="coll-growth-step">${isReached ? "✓ " : ""}${esc(heroGrowStepLabel(part.growType, row.value))}</span>
      <span class="coll-growth-bonuses">${collBonusChips(row.bonuses)}</span>
    </div>`;
  }).join("");
  const nextHtml = part.next
    ? `<div class="coll-growth-next"><span class="coll-growth-next-label">Next at ${esc(collNum(part.next.value))}:</span>${collBonusChips(part.next.bonuses)}<span class="coll-muted">${esc(collNum(part.next.value - part.total))} to go</span></div>`
    : (part.rows.length ? `<div class="coll-growth-next coll-growth-all-done">All ${part.rows.length} tiers reached ✓</div>` : "");
  const legacyOnly = heroGrowLegacyOnly(group, part.growType);
  const totalNote = legacyOnly ? "saved combined total" : "from hero values";
  const legacyClear = legacyOnly
    ? `<button type="button" class="coll-growth-clear" data-act="coll-hero-grow-clear" data-key="${esc(heroGrowStateKey(group, part.growType))}" title="Clear saved combined total" aria-label="Clear saved combined ${esc(part.label)} total">×</button>`
    : "";
  return `<div class="coll-growth-panel${part.reachedCount ? " has-progress" : ""}${part.rows.length && !part.next ? " is-complete" : ""}" data-grow-type="${part.growType}">
    <div class="coll-growth-panel-head">
      <span class="coll-growth-name">${esc(part.label)}</span>
      <span class="coll-growth-count">${part.reachedCount}/${part.rows.length} tiers</span>
    </div>
    <div class="coll-growth-total"><span>Hero total</span><b>${esc(collNum(part.total))}</b><small>${esc(totalNote)}</small>${legacyClear}</div>
    ${nextHtml}
    ${part.rows.length ? `<details class="coll-growth-details"><summary>${esc(part.label)} tier list (${part.rows.length})</summary><div class="coll-growth-rows">${rowsHtml}</div></details>` : ""}
  </div>`;
}

function setHeroGrowValue(key, rawValue, minValue) {
  const keyText = String(key || "");
  if (!/^\d+:[012]$/.test(keyText)) return Promise.resolve(false);
  const parsed = Number(String(rawValue == null ? "" : rawValue).replace(/,/g, "").trim());
  const suppliedMin = Math.max(0, Math.trunc(Number(minValue) || 0));
  return queueCollectionWrite(async () => {
    const [groupKey, growType] = keyText.split(":");
    const group = heroGroupByConnect(groupKey);
    if (group && !heroGroupComplete(group)) {
      showToast("Check all heroes in this collection to unlock growth fields.", "warn");
      return false;
    }
    let min = suppliedMin;
    if (growType === "0" && group) min = Math.max(min, heroGroupCheckedCount(group));
    const value = Number.isFinite(parsed) ? Math.max(min, Math.min(99999, Math.trunc(parsed))) : min;
    try {
      const s = await api("/api/state/collection/hero-grow", { method: "POST", body: { key: keyText, value } });
      applyCollectionState(s);
      render();
      showToast(value > 0 ? "Hero growth total saved" : "Hero growth total cleared");
      return true;
    } catch (e) {
      render();
      showToast("Error: " + e.message, "err");
      return false;
    }
  });
}

function setHeroHeroGrowValue(heroIndex, growType, rawValue) {
  const heroKey = String(heroIndex == null ? "" : heroIndex).trim();
  const type = Number(growType);
  if (!/^\d+$/.test(heroKey) || ![0, 1, 2].includes(type)) return Promise.resolve(false);
  const field = collHeroGrowField(type);
  const parsed = Number(String(rawValue == null ? "" : rawValue).replace(/,/g, "").trim());
  const key = `h:${heroKey}:${type}`;
  const group = heroGroupByHeroIndex(heroKey);
  const hero = group ? (group.heroes || []).find((h) => String(h.hero_index) === heroKey) : null;
  const max = collHeroGrowLimits(hero, field).max;
  const value = Number.isFinite(parsed) ? Math.max(0, Math.min(max, Math.trunc(parsed))) : 0;
  if (group && !heroGroupComplete(group)) {
    showToast("Check all heroes in this collection to unlock growth fields.", "warn");
    return Promise.resolve(false);
  }
  return queueCollectionWrite(async () => {
    try {
      const s = await api("/api/state/collection/hero-grow", { method: "POST", body: { key, value } });
      applyCollectionState(s);
      const focusToken = collectionFocusToken(typeof document !== "undefined" ? document.activeElement : null);
      render();
      restoreCollectionFocus(focusToken);
      showToast(value > 0 ? `Hero ${field.label.toLowerCase()} saved` : `Hero ${field.label.toLowerCase()} cleared`);
      return true;
    } catch (e) {
      const focusToken = collectionFocusToken(typeof document !== "undefined" ? document.activeElement : null);
      render();
      restoreCollectionFocus(focusToken);
      showToast("Error: " + e.message, "err");
      return false;
    }
  });
}

function handleHeroGrowChange(input) {
  if (!input || typeof input.getAttribute !== "function") return;
  if (input.getAttribute("data-act") === "coll-hero-grow-hero") {
    return setHeroHeroGrowValue(input.getAttribute("data-hero"), input.getAttribute("data-grow-type"), input.value);
  }
  const groupKey = input.getAttribute("data-group");
  const growType = input.getAttribute("data-grow-type");
  const minValue = Number(input.getAttribute("data-min")) || 0;
  return setHeroGrowValue(`${groupKey}:${growType}`, input.value, minValue);
}

// Live readout while a growth slider is dragged; the change event saves the value.
function updateCollHeroGrowSlider(input) {
  if (!input || typeof input.closest !== "function") return;
  const wrap = input.closest(".coll-hero-grow-field");
  if (!wrap) return;
  const field = collHeroGrowField(input.getAttribute ? input.getAttribute("data-grow-type") : "");
  const raw = Number(input.value);
  const attrMax = Number(input.getAttribute ? input.getAttribute("max") : NaN);
  const max = Number.isFinite(attrMax) && attrMax > 0 ? attrMax : collHeroGrowDataMax(field);
  const value = Number.isFinite(raw) ? Math.max(field.min, Math.min(max, Math.trunc(raw))) : field.min;
  const valueEl = typeof wrap.querySelector === "function" ? wrap.querySelector("[data-coll-grow-value]") : null;
  if (valueEl) valueEl.textContent = collNum(value);
  if (input.setAttribute) input.setAttribute("aria-valuetext", collHeroGrowSliderText(field, value));
}

function renderHeroGroupsView() {
  const groups = (DB.collections.heroes && DB.collections.heroes.groups) || [];
  const totalHeroes = groups.reduce((n, g) => n + g.hero_count, 0);
  const ownedHeroes = groups.reduce((n, g) => n + g.heroes.filter((h) => collectionOwned.has(heroOwnedKey(g, h))).length, 0);
  const completeGroups = groups.filter(heroGroupComplete).length;
  const bookmarked = groups.filter((g) => collectionBookmarks.has(heroBookmarkKey(g))).length;
    const q = (filters.search || "").trim().toLowerCase();
  const list = groups.filter((g) => {
    if (collectionBookmarksOnly && !collectionBookmarks.has(heroBookmarkKey(g))) return false;
    if (collectionHideCompleted && heroGroupComplete(g)) return false;
    if (!q) return true;
    const growHay = ((g.growth && g.growth.types) || []).flatMap((t) => [
      t.label,
      ...(t.rows || []).flatMap((r) => [String(r.value), ...(r.bonuses || []).map((b) => b.display_text || b.label)]),
    ]);
    const hay = [g.name, g.story, ...g.heroes.map((h) => `${h.name} ${h.code} ${h.source_label}`), ...growHay].join(" ").toLowerCase();
    return hay.includes(q);
  });
  const summary = `<div class="coll-summary">
    <div class="coll-summary-grid">
      <div class="coll-stat"><div class="v">${ownedHeroes}/${totalHeroes}</div><div class="k">Heroes checked</div></div>
      <div class="coll-stat"><div class="v">${completeGroups}/${groups.length}</div><div class="k">Groups complete</div></div>
      <div class="coll-stat"><div class="v">${bookmarked}</div><div class="k">Bookmarked groups</div></div>
    </div>
    ${collProgressHtml(ownedHeroes, totalHeroes)}
    <div class="coll-summary-note">Each hero counts once. A collection unlocks Level, Skill level and Costumes when all its heroes are checked.</div>
  </div>`;
  const toolbar = `<div class="coll-tools-row"><div class="coll-tools">${collStatTotalButton()}${collToggleToolButton("coll-bookmarks-only", collectionBookmarksOnly, "★ Bookmarked only")}${collHideCompletedButton()}${collResetButton()}</div></div>`;
  const cards = list.map((g) => {
    const done = g.heroes.filter((h) => collectionOwned.has(heroOwnedKey(g, h))).length;
    const allDone = heroGroupComplete(g);
    const mark = collectionBookmarks.has(heroBookmarkKey(g));
    const growth = heroGrowthInfo(g);
    const growthBonus = growth.bonuses.length
      ? collBonusChips(growth.bonuses)
      : '<span class="coll-muted">No growth tiers reached yet.</span>';
    const growthPanels = growth.parts.map((part) => heroGrowthPanelHtml(g, part)).join("");
    const lockedNote = `Check all ${g.hero_count} heroes in this collection to unlock Level, Skill level and Costumes.`;
    const growthBlock = allDone
      ? (growthPanels ? `<div class="coll-growth coll-growth-tracker" aria-label="Growth tier totals for ${esc(g.name)}">${growthPanels}</div>` : '<div class="coll-note">No growth tiers in the local table.</div>')
      : `<div class="coll-growth coll-growth-tracker"><div class="coll-growth-locked">${esc(lockedNote)} Each checked hero adds 1 level after unlock.</div></div>`;
    return `<article class="coll-card coll-hero-card${allDone ? " is-complete" : ""}${mark ? " is-bookmarked" : ""}">
      <div class="coll-card-head">
        <div class="coll-card-title-row"><h3>${esc(g.name)}</h3>${collStarButton(heroBookmarkKey(g), "Bookmark " + g.name)}</div>
        <div class="coll-meta-line"><span class="coll-progress-text">${done}/${g.hero_count} heroes${allDone ? " · Complete" : ""}</span></div>
        ${collProgressHtml(done, g.hero_count)}
      </div>
      ${g.story ? `<p class="coll-story">${esc(g.story)}</p>` : ""}
      <div class="coll-effect-row"><span class="coll-effect-label">Growth bonus</span><span class="coll-bonus-wrap">${growthBonus}</span></div>
      <div class="coll-hero-list">${g.heroes.map((h) => {
        const key = heroOwnedKey(g, h);
        const checked = collectionOwned.has(key);
        const portrait = h.portrait || h.icon || "";
        const costumes = heroGrowHeroValue(h, 2);
        const costumeBadge = allDone && checked && costumes > 0 ? `<span class="coll-badge coll-badge--costume" title="Costumes owned for ${esc(h.name)}">Costume ×${costumes}</span>` : "";
        return `<div class="coll-hero-row${checked ? " is-owned" : ""}">
          <div class="coll-hero-main">
            <div class="coll-avatar"><span class="coll-avatar-fallback" aria-hidden="true">♙</span>${portrait ? `<img src="${esc(portrait)}" alt="" loading="lazy" onerror="this.style.display='none'">` : ""}</div>
            <div class="coll-hero-info">
              <div class="coll-hero-name-line">${collHeroButton(h)}${h.code ? `<span class="coll-code">${esc(h.code)}</span>` : ""}${costumeBadge}</div>
              <div class="coll-meta"><span class="coll-source-tag">${esc(h.source_label)}</span></div>
            </div>
            ${collCheckButton(key, checked, `${checked ? "Unmark" : "Mark"} ${h.name} as collected`, "coll-check--compact")}
          </div>
          <div class="coll-hero-grow-row${allDone ? "" : " is-locked"}">
            ${allDone ? "" : `<div class="coll-hero-grow-lock"><span aria-hidden="true">🔒</span> ${esc(lockedNote)}</div>`}
            ${COLL_HERO_GROW_FIELDS.map((field) => collHeroGrowFieldHtml(h, field, allDone, lockedNote)).join("")}
          </div>
        </div>`;
      }).join("")}</div>
      <div class="coll-growth-head"><span class="coll-growth-heading">Growth tiers</span><span class="coll-growth-count">${allDone ? `${growth.tiersReached}/${growth.tiersTotal} reached` : "Unlocks when the collection is complete"}</span></div>
      ${growthBlock}
    </article>`;
  }).join("");
  const emptyHeroMsg = collectionBookmarksOnly
    ? "No bookmarked hero collection groups match."
    : (collectionHideCompleted ? "No incomplete hero collection groups match. Turn off Hide completed to see complete groups." : "No hero collection groups match your search.");
  return `${summary}${toolbar}${list.length ? `<div class="coll-hero-grid">${cards}</div>` : collEmptyHtml(emptyHeroMsg)}`;
}

/* ---------------- Pet Collection tab ---------------- */
function petBonusGroups(skills) {
  const byName = new Map();
  for (const skill of skills || []) {
    const name = String((skill && skill.name) || "").trim() || "Pet passive";
    const key = name.toLowerCase();
    const group = byName.get(key) || { name, effects: [] };
    byName.set(key, group);
    for (const effect of (skill && skill.effects) || []) {
      const text = String((effect && (effect.display_text || effect.label)) || "").trim();
      if (!text || group.effects.some((e) => String((e.display_text || e.label) || "").trim() === text)) continue;
      group.effects.push(effect);
    }
  }
  return [...byName.values()];
}

function petGradeOwnedCount(grade) {
  const pets = (DB.collections && DB.collections.pets && DB.collections.pets.pets) || [];
  return pets.filter((p) => p.collectible && Number(p.grade) === Number(grade) && collectionOwned.has(petOwnedKey(p))).length;
}

function petGradeTotal(grade) {
  const pets = (DB.collections && DB.collections.pets && DB.collections.pets.pets) || [];
  return pets.filter((p) => p.collectible && Number(p.grade) === Number(grade)).length;
}

function petTiersHtml(grade, compact) {
  const tiers = ((DB.collections.pets.tiers || []).find((t) => Number(t.grade) === Number(grade)) || {}).tiers || [];
  if (!tiers.length) return `<div class="coll-muted">No collection tiers in the local table.</div>`;
  const owned = petGradeOwnedCount(grade);
  return `<div class="coll-tier-list${compact ? " coll-tier-list--compact" : ""}">${tiers.map((t) => {
    const done = owned >= t.threshold;
    return `<div class="coll-tier-row${done ? " is-done" : ""}"><span class="coll-tier-th" title="Required collected pets">${t.threshold}</span><span class="coll-tier-bonuses">${collBonusChips(t.bonuses)}</span><span class="coll-tier-mark" title="${done ? "Unlocked" : "Need " + Math.max(0, t.threshold - owned) + " more"}">${done ? "✓" : `need ${Math.max(0, t.threshold - owned)}`}</span></div>`;
  }).join("")}</div>`;
}

function renderPetCollectionView() {
  const data = DB.collections.pets;
  const pets = data.pets || [];
  const collectible = pets.filter((p) => p.collectible);
  const owned = collectible.filter((p) => collectionOwned.has(petOwnedKey(p))).length;
  const bookmarked = collectible.filter((p) => collectionBookmarks.has(petBookmarkKey(p))).length;
  const eventPets = pets.filter((p) => !p.collectible).length;
  const q = (filters.search || "").trim().toLowerCase();
  const gradeOrder = [5, 4, 3, 2, 1];
  const gradeFilters = [
    { key: "all", label: "All" },
    ...gradeOrder.map((g) => ({ key: String(g), label: COLL_GRADE_LABELS[g] })),
    { key: "event", label: "Event" },
  ];
  const gradeButtons = gradeFilters.map((f) => {
    const count = f.key === "all" ? collectible.length : f.key === "event" ? eventPets : petGradeTotal(Number(f.key));
    return `<button type="button" class="coll-pill${petGradeFilter === f.key ? " active" : ""}" data-act="coll-pet-grade" data-grade="${f.key}" aria-pressed="${petGradeFilter === f.key}">${esc(f.label)} <span class="coll-pill-count">${count}</span></button>`;
  }).join("");
  const tierCards = gradeOrder.map((g) => {
    const total = petGradeTotal(g);
    const done = petGradeOwnedCount(g);
    return `<div class="coll-pet-tier-card coll-grade-border--${g}">
      <div class="coll-tier-head"><span class="coll-grade coll-grade--${g}">${COLL_GRADE_LABELS[g]}</span><span class="coll-tier-count">${done}/${total} collected</span></div>
      ${collProgressHtml(done, total)}
      ${petTiersHtml(g, true)}
    </div>`;
  }).join("");
  const list = pets.filter((p) => {
    if (collectionBookmarksOnly && !collectionBookmarks.has(petBookmarkKey(p))) return false;
    if (petGradeFilter === "event" && p.collectible) return false;
    if (petGradeFilter !== "all" && petGradeFilter !== "event" && Number(p.grade) !== Number(petGradeFilter)) return false;
    if (!q) return true;
    const effects = petBonusGroups(p.skills).flatMap((s) => [s.name, ...s.effects.map((e) => `${e.label || ""} ${e.display_text || e.label || ""}`)]);
    const sources = [...(p.acquisition.specific || []), ...(p.acquisition.eggs || []), ...(p.acquisition.tickets || []), ...(p.acquisition.event_tickets || [])].map((s) => `${s.name} ${s.desc}`);
    return [p.name, p.desc, p.grade_label, effects.join(" "), sources.join(" ")].join(" ").toLowerCase().includes(q);
  });
  const summary = `<div class="coll-summary">
    <div class="coll-summary-grid">
      <div class="coll-stat"><div class="v">${owned}/${collectible.length}</div><div class="k">Collectible pets checked</div></div>
      <div class="coll-stat"><div class="v">5</div><div class="k">Grade collections</div></div>
      <div class="coll-stat"><div class="v">${bookmarked}</div><div class="k">Bookmarked pets</div></div>
    </div>
    <div class="coll-summary-note">${esc(data.summary ? `${data.summary.pets_collectible} collectible pets + ${data.summary.pets_event} event pet` : "")} · Each checked pet counts toward its grade tier. Select a pet for bonuses and sources.</div>
  </div>`;
  const controls = `<div class="coll-tools-row"><div class="coll-pills" role="group" aria-label="Filter pets by grade">${gradeButtons}</div><div class="coll-tools">${collStatTotalButton()}${collToggleToolButton("coll-bookmarks-only", collectionBookmarksOnly, "★ Bookmarked only")}${collResetButton()}</div></div>`;
  const tiles = list.map((p) => {
    const checked = collectionOwned.has(petOwnedKey(p));
    const allEffects = petBonusGroups(p.skills).flatMap((s) => s.effects);
    const preview = allEffects.slice(0, 2).map((b) => b.display_text).join(" · ");
    const extra = allEffects.length > 2 ? ` +${allEffects.length - 2}` : "";
    return `<article class="coll-pet-tile${checked ? " is-owned" : ""}" data-act="coll-pet" data-id="${p.pet_index}" role="button" tabindex="0" aria-label="Open ${esc(p.name)} details">
      <div class="coll-pet-imgwrap coll-grade-border--${p.grade}">
        <img src="${esc(p.icon)}" alt="${esc(p.name)}" loading="lazy" onerror="this.style.visibility='hidden'">
        <span class="coll-grade coll-grade--${p.grade}">${esc(p.grade_label)}</span>
        ${p.event ? '<span class="coll-event-badge">Event</span>' : ""}
        ${checked ? '<span class="coll-owned-badge">✓ Collected</span>' : ""}
      </div>
      <div class="coll-pet-name">${esc(p.name)}</div>
      <div class="coll-pet-effects" title="${esc(allEffects.map((b) => b.display_text).join(" · "))}">${esc(preview || "No listed bonuses")}${esc(extra)}</div>
      <div class="coll-pet-actions">
        ${p.collectible ? collCheckButton(petOwnedKey(p), checked, `${checked ? "Unmark" : "Mark"} ${p.name} as collected`, "coll-check--compact coll-check--icon") : '<span class="coll-muted coll-event-note">Not in standard pets</span>'}
        ${collStarButton(petBookmarkKey(p), "Bookmark " + p.name)}
      </div>
    </article>`;
  }).join("");
  return `${summary}<div class="coll-pet-tiers">${tierCards}</div>${controls}${list.length ? `<div class="coll-pet-grid">${tiles}</div>` : collEmptyHtml(collectionBookmarksOnly ? "No bookmarked pets match these filters." : "No pets match these filters.")}`;
}

/* ---------------- Item Collection Book ---------------- */
function itemGroupSearchText(g) {
  const parts = [g.name, g.story, g.tab_label, g.date_start, g.date_end];
  for (const b of g.bonuses || []) parts.push(b.display_text);
  for (const r of g.rows || []) {
    parts.push(r.item_name, r.alt_item_name, r.item_id, r.alt_item_id, r.item_name_source);
    for (const d of r.drops || []) parts.push(d.monster_name);
    for (const s of r.substitutes || []) parts.push(s.name);
  }
  return parts.filter((v) => v != null && v !== "").join(" ").toLowerCase();
}

function renderItemCollectionView() {
  const data = DB.collections.items;
  const groups = data.groups || [];
  const status = itemCollectionStatus === "active" ? "active" : "expired";
  const activeCount = groups.filter((g) => g.active).length;
  const expiredCount = groups.length - activeCount;
  const statusGroups = groups.filter((g) => (status === "active" ? g.active : !g.active));
  const tabCounts = {};
  for (const tab of COLL_ITEM_TABS) tabCounts[tab.key] = statusGroups.filter((g) => g.tab === tab.key).length;
  const tabs = COLL_ITEM_TABS.map((t) => `<button type="button" class="coll-tab${itemCollectionTab === t.key ? " active" : ""}" data-act="coll-item-tab" data-tab="${t.key}" role="tab" aria-selected="${itemCollectionTab === t.key}">${esc(t.label)} <span class="coll-tab-count">${tabCounts[t.key] || 0}</span></button>`).join("");
  const q = (filters.search || "").trim().toLowerCase();
  const list = statusGroups.filter((g) => {
    if (g.tab !== itemCollectionTab) return false;
    if (itemCollectionCraftable && !g.craftable_count) return false;
    if (collectionBookmarksOnly && !collectionBookmarks.has(itemBookmarkKey(g))) return false;
    if (collectionHideCompleted && itemGroupComplete(g)) return false;
    if (q && !itemGroupSearchText(g).includes(q)) return false;
    return true;
  });
  const totalRows = list.reduce((n, g) => n + g.row_count, 0);
  const checkedRows = list.reduce((n, g) => n + g.rows.filter((r) => collectionOwned.has(itemOwnedKey(g, r))).length, 0);
  const completed = list.filter(itemGroupComplete).length;
  const bookmarked = groups.filter((g) => collectionBookmarks.has(itemBookmarkKey(g))).length;
  const summary = `<div class="coll-summary">
    <div class="coll-summary-grid">
      <div class="coll-stat"><div class="v">${checkedRows}/${totalRows}</div><div class="k">Rows checked (shown)</div></div>
      <div class="coll-stat"><div class="v">${completed}/${list.length}</div><div class="k">Groups complete (shown)</div></div>
      <div class="coll-stat"><div class="v">${bookmarked}</div><div class="k">Bookmarked groups</div></div>
    </div>
    ${collProgressHtml(checkedRows, totalRows)}
    <div class="coll-summary-note">${data.summary ? `${data.summary.active_groups} active / ${data.summary.total_groups} total groups · ${data.summary.active_groups_with_craftable_item} active groups have a craftable item · data as of ${esc(data.summary.active_as_of)}` : ""} A group completes when every item row is checked.</div>
  </div>`;
  const statusButtons = `<div class="coll-segment" role="group" aria-label="Collection status">
    <button type="button" class="coll-seg-btn${status === "active" ? " active" : ""}" data-act="coll-item-status" data-status="active" aria-pressed="${status === "active"}">Active <span class="coll-pill-count">${activeCount}</span></button>
    <button type="button" class="coll-seg-btn${status === "expired" ? " active" : ""}" data-act="coll-item-status" data-status="expired" aria-pressed="${status === "expired"}">Expired <span class="coll-pill-count">${expiredCount}</span></button>
  </div>`;
  const controls = `<div class="coll-tools-row"><div class="coll-tabs coll-tabs--sub" role="tablist" aria-label="Item collection categories">${tabs}</div><div class="coll-tools">${collStatTotalButton()}${statusButtons}${collToggleToolButton("coll-item-craftable", itemCollectionCraftable, "Craftable only")}${collToggleToolButton("coll-bookmarks-only", collectionBookmarksOnly, "★ Bookmarked only")}${collHideCompletedButton()}${collResetButton()}</div></div>`;
  const cards = list.map((g) => {
    const done = g.rows.filter((r) => collectionOwned.has(itemOwnedKey(g, r))).length;
    const allDone = g.row_count > 0 && done === g.row_count;
    const mark = collectionBookmarks.has(itemBookmarkKey(g));
    const endDate = (g.date_end || "").slice(0, 10);
    const rowsHtml = g.rows.map((r) => {
      const key = itemOwnedKey(g, r);
      const checked = collectionOwned.has(key);
      const hasDb = byId.item && byId.item.has(Number(r.item_id));
      const altDifferent = r.alt_item_id && r.alt_item_name && r.alt_item_name !== r.item_name;
      const dropTitle = (r.drops || []).map((d) => d.monster_name).filter(Boolean).join(", ");
      const dropLinks = (r.drops || []).slice(0, 2).map((d) => collMonsterButton(d.monster_id, d.monster_name || "Monster")).join(", ");
      const moreDrops = r.drops_count > 2 ? ` +${r.drops_count - 2} more` : "";
      const subHtml = (r.substitutes || []).length ? `<div class="coll-alt-line">or ${r.substitutes.map((s) => `${collItemButton(s.item_id, s.name)} ×${esc(s.value)}`).join(", ")}</div>` : "";
      const titleText = hasDb ? `Open ${r.item_name} item details` : r.item_name;
      return `<div class="coll-item-row${checked ? " is-owned" : ""}">
        <div class="coll-item-thumb">${r.icon ? `<img src="${esc(r.icon)}" alt="" loading="lazy" onerror="this.style.display='none'"><span class="coll-thumb-fallback" aria-hidden="true">◈</span>` : '<span class="coll-thumb-fallback" aria-hidden="true">◈</span>'}</div>
        <div class="coll-item-info">
          <div class="coll-item-name-line">${collItemButton(r.item_id, r.item_name, "coll-item-name")}<span class="coll-source-id">#${esc(r.item_id)}</span></div>
          <div class="coll-item-badges">
            ${r.craftable ? '<span class="coll-badge coll-badge--craft">Craftable</span>' : ""}
            ${r.drops_count ? `<span class="coll-badge" title="${esc(dropTitle)}">${r.drops_count} drop${r.drops_count === 1 ? "" : "s"}</span>` : ""}
            ${r.known_source ? "" : '<span class="coll-badge coll-badge--warn">Source not in local data</span>'}
            ${r.refine_value ? `<span class="coll-badge coll-badge--refine">Refine +${esc(r.refine_value)}</span>` : ""}
            ${altDifferent ? `<span class="coll-alt" title="Alternative variant item ID ${esc(r.alt_item_id)}">Alt: ${esc(r.alt_item_name)}</span>` : (r.alt_item_id ? `<span class="coll-alt" title="Variant item ID ${esc(r.alt_item_id)}">Alt #${esc(r.alt_item_id)}</span>` : "")}
          </div>
          ${subHtml}
          <div class="coll-source-line">
            ${dropLinks ? `<span class="coll-source-label">Drops:</span> ${dropLinks}${moreDrops ? `<span class="coll-muted">${moreDrops}</span>` : ""}` : (r.craftable ? '<span class="coll-source-label">Source: Crafting</span>' : (r.known_source ? "" : '<span class="coll-muted">No drop or recipe recorded in local data.</span>'))}
            ${(r.recipe_indices || []).length ? `<span class="coll-source-label">Recipe:</span> ${r.recipe_indices.map((idx) => collRecipeButton(idx)).join(", ")}` : ""}
          </div>
        </div>
        ${collCheckButton(key, checked, `${checked ? "Unmark" : "Mark"} ${r.item_name} as collected`, "coll-check--compact")}
      </div>`;
    }).join("");
    return `<article class="coll-card coll-item-card${allDone ? " is-complete" : ""}${mark ? " is-bookmarked" : ""}">
      <div class="coll-card-head">
        <div class="coll-card-title-row"><h3>${esc(g.name)}</h3>${collStarButton(itemBookmarkKey(g), "Bookmark " + g.name)}</div>
        <div class="coll-meta-line"><span class="coll-progress-text">${done}/${g.row_count} items${allDone ? " · Complete" : ""}</span>${g.date_end ? `<span class="coll-date${g.active ? "" : " is-expired"}">${g.active ? "Ends" : "Ended"} ${esc(endDate)}</span>` : ""}${g.all_craftable ? '<span class="coll-badge coll-badge--craft">All craftable</span>' : ""}</div>
        ${collProgressHtml(done, g.row_count)}
      </div>
      ${(g.bonuses || []).length ? `<div class="coll-effect-row"><span class="coll-effect-label">Collection bonus</span><span class="coll-bonus-wrap">${collBonusChips(g.bonuses)}</span></div>` : ""}
      ${g.story ? `<p class="coll-story">${esc(g.story)}</p>` : ""}
      <div class="coll-item-rows">${rowsHtml}</div>
    </article>`;
  }).join("");
  const emptyMessage = collectionBookmarksOnly
    ? "No bookmarked item collections match these filters."
    : (collectionHideCompleted ? "No incomplete item collections match these filters. Turn off Hide completed to see complete groups." : (itemCollectionCraftable ? "No craftable item collections match these filters." : "No item collections match these filters."));
  return `${summary}${controls}${list.length ? `<div class="coll-item-grid">${cards}</div>` : collEmptyHtml(emptyMessage)}`;
}

/* ---------------- Monster Collection Book ---------------- */
function monsterCollectionStats(groups) {
  const stats = { monsters: 0, levelsTotal: 0, levelsDone: 0, maxed: 0 };
  for (const g of groups || []) {
    for (const m of g.monsters || []) {
      stats.monsters += 1;
      stats.levelsTotal += (m.levels || []).length;
      const done = (m.levels || []).filter((l) => collectionOwned.has(monsterOwnedKey(g, m, l.level))).length;
      stats.levelsDone += done;
      if (done === (m.levels || []).length && (m.levels || []).length > 0) stats.maxed += 1;
    }
  }
  return stats;
}

function monsterGroupSearchText(g) {
  const parts = [g.display_name, g.name, g.map ? g.map.area : "", g.name_key];
  for (const b of g.bonus_tiers || []) for (const bonus of b.bonuses || []) parts.push(bonus.display_text);
  for (const m of g.monsters || []) {
    parts.push(m.monster_name, m.piece_name, m.monster_index, m.piece_item_id);
  }
  return parts.filter((v) => v != null && v !== "").join(" ").toLowerCase();
}

function monsterCollectionAreaName(g) {
  return (g && g.map && g.map.area) ? g.map.area : "Other regions";
}

function monsterCollectionAreaGroups(groups) {
  const areas = [];
  const byArea = new Map();
  const ordered = (groups || []).slice().sort((a, b) => Number(a.collection_index) - Number(b.collection_index));
  for (const g of ordered) {
    const area = monsterCollectionAreaName(g);
    if (!byArea.has(area)) {
      byArea.set(area, []);
      areas.push(area);
    }
    byArea.get(area).push(g);
  }
  return { areas, byArea };
}

function monsterCollectionAreaSelection(value) {
  const groups = (DB.collections && DB.collections.monsters && DB.collections.monsters.groups) || [];
  const areas = monsterCollectionAreaGroups(groups).areas;
  return areas.includes(value) ? value : (areas[0] || "");
}

function selectMonsterArea(value) {
  monsterCollectionAreaFilter = monsterCollectionAreaSelection(value);
  render();
  const btn = typeof document !== "undefined" && document.querySelector
    ? document.querySelector(`.coll-region-tabs [data-act="coll-monster-area"][data-area="${monsterCollectionAreaFilter}"]`)
    : null;
  if (!btn) return;
  if (typeof btn.focus === "function") btn.focus({ preventScroll: true });
  if (typeof btn.scrollIntoView === "function") btn.scrollIntoView({ block: "nearest", inline: "nearest" });
}

function monsterCollectionNode(groupIndex, monsterIndex) {
  const groups = (DB.collections && DB.collections.monsters && DB.collections.monsters.groups) || [];
  const g = groups.find((group) => Number(group.collection_index) === Number(groupIndex));
  const m = g && (g.monsters || []).find((monster) => Number(monster.monster_index) === Number(monsterIndex));
  return { g, m };
}

function monsterLevelNumbers(monster) {
  return ((monster && monster.levels) || []).map((level) => Number(level.level)).filter((level) => Number.isFinite(level));
}

function monsterCheckedLevels(g, m) {
  return new Set(monsterLevelNumbers(m).filter((level) => collectionOwned.has(monsterOwnedKey(g, m, level))));
}

// Keep focus on the collection control the user is using after a re-render.
function collectionFocusToken(el) {
  if (!el || typeof el.getAttribute !== "function") return null;
  const act = el.getAttribute("data-act");
  if (act === "coll-hero-grow-hero") {
    return {
      selector: `[data-act="coll-hero-grow-hero"][data-hero="${el.getAttribute("data-hero") || ""}"][data-grow-type="${el.getAttribute("data-grow-type") || ""}"]`,
      start: typeof el.selectionStart === "number" ? el.selectionStart : null,
      end: typeof el.selectionEnd === "number" ? el.selectionEnd : null,
    };
  }
  const key = el.getAttribute("data-key");
  if (act === "coll-toggle" && key) {
    return { selector: `[data-act="coll-toggle"][data-key="${key}"]` };
  }
  return null;
}

function restoreCollectionFocus(token) {
  if (!token || !token.selector || typeof document === "undefined" || typeof document.querySelector !== "function") return;
  const el = document.querySelector(token.selector);
  if (!el || typeof el.focus !== "function") return;
  el.focus();
  if (token.start != null && typeof el.setSelectionRange === "function") {
    try { el.setSelectionRange(token.start, token.end == null ? token.start : token.end); }
    catch (e) { /* some input types do not allow selection range */ }
  }
}

async function toggleCollectionKeys(keys, toastMessage) {
  const wanted = (keys || []).filter(Boolean);
  if (!wanted.length) return false;
  let state = null;
  try {
    for (const key of wanted) {
      state = await api("/api/state/collection/toggle", { method: "POST", body: { list: "owned", key } });
      if (state) applyCollectionState(state);
    }
    if (state) applyCollectionState(state);
    const focusToken = collectionFocusToken(typeof document !== "undefined" ? document.activeElement : null);
    render();
    restoreCollectionFocus(focusToken);
    if (toastMessage) showToast(toastMessage);
    return true;
  } catch (e) {
    if (state) applyCollectionState(state);
    const focusToken = collectionFocusToken(typeof document !== "undefined" ? document.activeElement : null);
    render();
    restoreCollectionFocus(focusToken);
    showToast("Error: " + e.message, "err");
    return false;
  }
}

function setMonsterLevelPrefix(g, m, level) {
  const levelNumber = Number(level);
  const levels = monsterLevelNumbers(m);
  if (!g || !m || !levels.includes(levelNumber)) return Promise.resolve(false);
  return queueCollectionWrite(() => {
    const current = monsterCheckedLevels(g, m);
    const target = new Set(levels.filter((lv) => lv <= levelNumber));
    const isExact = target.size === current.size && [...target].every((lv) => current.has(lv));
    if (isExact) target.delete(levelNumber);
    const keys = levels.filter((lv) => current.has(lv) !== target.has(lv)).map((lv) => monsterOwnedKey(g, m, lv));
    return toggleCollectionKeys(keys, isExact ? `Level ${levelNumber} unchecked` : `Levels 1–${levelNumber} marked`);
  });
}

function setMonsterAllLevels(g, m) {
  const levels = monsterLevelNumbers(m);
  if (!g || !m || !levels.length) return Promise.resolve(false);
  return queueCollectionWrite(() => {
    const current = monsterCheckedLevels(g, m);
    const allDone = levels.every((lv) => current.has(lv));
    const keys = levels.filter((lv) => current.has(lv) === allDone).map((lv) => monsterOwnedKey(g, m, lv));
    return toggleCollectionKeys(keys, allDone ? `${m.monster_name}: all levels cleared` : `${m.monster_name}: all levels marked`);
  });
}

function renderMonsterCollectionView() {
  const data = DB.collections.monsters;
  const groups = data.groups || [];
  const stats = monsterCollectionStats(groups);
  const bookmarked = groups.filter((g) => collectionBookmarks.has(monsterBookmarkKey(g))).length;
  const q = (filters.search || "").trim().toLowerCase();
  const allGrouped = monsterCollectionAreaGroups(groups);
  const areaKeys = allGrouped.areas;
  const areaOptions = areaKeys.map((area) => ({ key: area, label: area, count: (allGrouped.byArea.get(area) || []).length }));
  const selectedArea = monsterCollectionAreaSelection(monsterCollectionAreaFilter);
  const areaGroups = selectedArea ? (allGrouped.byArea.get(selectedArea) || []) : [];
  const matchesFilters = (g) => {
    if (collectionBookmarksOnly && !collectionBookmarks.has(monsterBookmarkKey(g))) return false;
    if (collectionHideCompleted && monsterGroupComplete(g)) return false;
    return !q || monsterGroupSearchText(g).includes(q);
  };
  const list = areaGroups.filter(matchesFilters);
  const otherAreas = (q || collectionBookmarksOnly || collectionHideCompleted)
    ? areaKeys.filter((a) => a !== selectedArea).map((a) => ({ key: a, count: (allGrouped.byArea.get(a) || []).filter(matchesFilters).length })).filter((a) => a.count > 0)
    : [];
  const regionTabs = areaOptions
    .map((a) => `<button type="button" class="coll-tab${selectedArea === a.key ? " active" : ""}" data-act="coll-monster-area" data-area="${esc(a.key)}" aria-pressed="${selectedArea === a.key}">${esc(a.label)} <span class="coll-tab-count">${a.count}</span></button>`).join("");
  const summary = `<div class="coll-summary coll-summary--monster">
    <div class="coll-summary-grid">
      <div class="coll-stat"><div class="v">${stats.maxed}/${stats.monsters}</div><div class="k">Monsters maxed</div></div>
      <div class="coll-stat"><div class="v">${collNum(stats.levelsDone)}/${collNum(stats.levelsTotal)}</div><div class="k">Levels checked</div></div>
      <div class="coll-stat"><div class="v">${bookmarked}</div><div class="k">Bookmarked regions</div></div>
    </div>
    ${collProgressHtml(stats.levelsDone, stats.levelsTotal)}
    <div class="coll-summary-note">Pick one area to keep the codex small. Click a level to mark levels 1 through it; click Done to fill all levels, then click again to clear. Top progress counts all regions.</div>
  </div>`;
  const controls = `<div class="coll-tools-row"><div class="coll-tabs coll-tabs--sub coll-region-tabs" role="group" aria-label="Monster codex areas">${regionTabs}</div><div class="coll-tools">${collStatTotalButton()}${collToggleToolButton("coll-bookmarks-only", collectionBookmarksOnly, "★ Bookmarked only")}${collHideCompletedButton()}${collResetButton()}<span class="coll-muted coll-result-count">${list.length}/${areaGroups.length} regions shown</span></div></div>`;
  const renderCard = (g) => {
    const gDoneLevels = g.monsters.reduce((n, m) => n + m.levels.filter((l) => collectionOwned.has(monsterOwnedKey(g, m, l.level))).length, 0);
    const gMaxed = g.monsters.filter((m) => m.levels.length > 0 && m.levels.every((l) => collectionOwned.has(monsterOwnedKey(g, m, l.level)))).length;
    const mark = collectionBookmarks.has(monsterBookmarkKey(g));
    const mapInApp = g.map && byId.map && byId.map.has(g.map.id);
    const tiersHtml = (g.bonus_tiers || []).map((t) => `<div class="coll-bonus-tier"><span class="coll-tier-th">Lv ${esc(t.level_value)}</span><span class="coll-tier-bonuses">${collBonusChips(t.bonuses)}</span></div>`).join("");
    const monstersHtml = g.monsters.map((m) => {
      const done = m.levels.filter((l) => collectionOwned.has(monsterOwnedKey(g, m, l.level))).length;
      const allDone = m.levels.length > 0 && done === m.levels.length;
      const hasMonsterDb = byId.monster && byId.monster.has(Number(m.monster_index));
      const monsterName = hasMonsterDb
        ? `<button type="button" class="coll-inline-link coll-monster-name" data-act="monster" data-id="${esc(m.monster_index)}" data-merged="0">${esc(m.monster_name)}</button>`
        : `<span class="coll-monster-name">${esc(m.monster_name)}</span>`;
      const levelButtons = m.levels.map((l) => {
        const key = monsterOwnedKey(g, m, l.level);
        const on = collectionOwned.has(key);
        return `<button type="button" class="coll-lvl${on ? " is-on" : ""}" data-act="coll-monster-level" data-group="${esc(g.collection_index)}" data-monster="${esc(m.monster_index)}" data-level="${esc(l.level)}" data-key="${esc(key)}" aria-pressed="${on}" title="Level ${l.level} · ${collNum(l.item_value)} ${esc(m.piece_name)} · Click to mark levels 1–${l.level}" aria-label="Level ${l.level}, cost ${collNum(l.item_value)} ${esc(m.piece_name)}, ${on ? "collected" : "not collected"}; click to mark levels 1 to ${l.level}"><span class="coll-lvl-no">Lv ${l.level}</span><span class="coll-lvl-cost">${collNum(l.item_value)}</span><span class="coll-lvl-mark" aria-hidden="true">${on ? "✓" : "○"}</span></button>`;
      }).join("");
      return `<div class="coll-monster-row${allDone ? " is-complete" : ""}">
        <div class="coll-monster-main">
          <div class="coll-monster-thumb">${m.icon ? `<img src="${esc(m.icon)}" alt="" loading="lazy" onerror="this.style.display='none'"><span class="coll-thumb-fallback" aria-hidden="true">☠</span>` : '<span class="coll-thumb-fallback" aria-hidden="true">☠</span>'}</div>
          <div class="coll-monster-info">
            <div class="coll-monster-name-line">${monsterName}<span class="coll-monster-progress">${done}/${m.levels.length}</span><button type="button" class="coll-done-btn${allDone ? " is-on" : ""}" data-act="coll-monster-done" data-group="${esc(g.collection_index)}" data-monster="${esc(m.monster_index)}" aria-pressed="${allDone}" title="${allDone ? "Clear all levels" : "Mark all levels done"}" aria-label="${allDone ? `Clear all levels for ${esc(m.monster_name)}` : `Mark all levels for ${esc(m.monster_name)} done`}"><span class="coll-done-mark" aria-hidden="true">${allDone ? "✓" : "○"}</span> Done</button></div>
            <div class="coll-meta"><span class="coll-source-label">Piece:</span> ${collItemButton(m.piece_item_id, m.piece_name)}<span class="coll-source-id">#${esc(m.piece_item_id)}</span></div>
          </div>
        </div>
        <div class="coll-lvl-buttons" role="group" aria-label="${esc(m.monster_name)} collection levels">${levelButtons}</div>
      </div>`;
    }).join("");
    return `<article class="coll-card coll-monster-card${mark ? " is-bookmarked" : ""}">
      <div class="coll-card-head">
        <div class="coll-card-title-row"><h3>${esc(g.display_name)}</h3>${collStarButton(monsterBookmarkKey(g), "Bookmark " + g.display_name)}</div>
        <div class="coll-meta-line"><span class="coll-progress-text">${gMaxed}/${g.monster_count} monsters maxed</span><span class="coll-progress-text">${gDoneLevels}/${g.total_levels} levels</span>${mapInApp ? `<button type="button" class="coll-link-btn" data-act="map" data-id="${esc(g.map.id)}">Open map →</button>` : (g.map ? `<span class="coll-muted">${esc(g.map.area || "")}</span>` : "")}</div>
        ${collProgressHtml(gDoneLevels, g.total_levels)}
      </div>
      <details class="coll-details coll-monster-bonus"><summary>Region bonus tiers (${(g.bonus_tiers || []).length})</summary><div class="coll-bonus-grid">${tiersHtml || '<div class="coll-muted">No bonus tiers in the local table.</div>'}</div></details>
      <div class="coll-monster-rows">${monstersHtml}</div>
    </article>`;
  };
  if (!selectedArea || !areaGroups.length) return `${summary}${controls}${collEmptyHtml("No monster codex regions are available.")}`;
  if (!list.length) {
    const otherAreasHtml = otherAreas.length
      ? `<div class="coll-muted">${collectionBookmarksOnly ? "Bookmarked regions" : "Search matches"} in other areas:</div><div class="coll-pills">${otherAreas.map((a) => `<button type="button" class="coll-pill" data-act="coll-monster-area" data-area="${esc(a.key)}">${esc(a.key)} <span class="coll-pill-count">${a.count}</span></button>`).join("")}</div>`
      : "";
    const emptyMsg = collectionBookmarksOnly
      ? `No bookmarked monster regions in ${selectedArea}.`
      : (collectionHideCompleted ? `No incomplete monster regions in ${selectedArea}. Turn off Hide completed to see complete regions.` : `No monster regions match your search in ${selectedArea}.`);
    return `${summary}${controls}${collEmptyHtml(emptyMsg, otherAreasHtml)}`;
  }
  const areaStats = monsterCollectionStats(areaGroups);
  const sectionHtml = `<div class="coll-monster-regions"><section class="coll-monster-region" data-area="${esc(selectedArea)}" aria-label="${esc(selectedArea)} collection regions">
      <div class="coll-region-head">
        <div class="coll-region-title-row"><h3 class="coll-region-title">${esc(selectedArea)}</h3><span class="coll-region-meta">${areaGroups.length} region${areaGroups.length === 1 ? "" : "s"} · ${areaStats.monsters} monsters · ${collNum(areaStats.levelsDone)}/${collNum(areaStats.levelsTotal)} levels</span></div>
        <div class="coll-region-progress">${collProgressHtml(areaStats.levelsDone, areaStats.levelsTotal)}</div>
      </div>
      <div class="coll-monster-grid">${list.map(renderCard).join("")}</div>
    </section></div>`;
  return `${summary}${controls}${sectionHtml}`;
}

/* ---------------- Pet detail modal ---------------- */
function collSourceListHtml(items, kindLabel) {
  if (!items || !items.length) return '<div class="coll-muted">None listed.</div>';
  return `<ul class="coll-source-list">${items.map((s) => {
    const ids = Array.isArray(s.item_ids) && s.item_ids.length ? s.item_ids : (s.item_id != null ? [s.item_id] : []);
    return `<li class="coll-source-row"><div class="coll-source-top"><span class="coll-source-name">${esc(s.name)}</span><span class="coll-badge coll-badge--kind">${esc(kindLabel)}</span>${ids.length ? `<span class="coll-source-id">#${ids.map((id) => esc(id)).join(", #")}</span>` : ""}</div>${s.desc ? `<div class="coll-source-desc">${esc(s.desc)}</div>` : ""}</li>`;
  }).join("")}</ul>`;
}

function openPetDetail(petIndex) {
  if (!DB.collections || !DB.collections.pets) return;
  const pet = (DB.collections.pets.pets || []).find((p) => Number(p.pet_index) === Number(petIndex));
  if (!pet) return;
  const key = petOwnedKey(pet);
  const checked = collectionOwned.has(key);
  const reopen = ` data-reopen-pet="${pet.pet_index}"`;
  const skills = petBonusGroups(pet.skills).map((s) => {
    const effects = s.effects.length
      ? s.effects.map((e) => `<span class="coll-effect-pill">${esc(e.display_text || e.label || "")}</span>`).join("")
      : '<span class="coll-muted">No listed effects.</span>';
    return `<div class="coll-skill-row"><div class="coll-skill-name">${esc(s.name)}</div><div class="coll-effect-list">${effects}</div></div>`;
  }).join("") || '<div class="coll-muted">No pet passive skill in the local data.</div>';
  const acq = pet.acquisition || {};
  const gradeTotal = pet.collectible ? petGradeTotal(pet.grade) : 0;
  const gradeOwned = pet.collectible ? petGradeOwnedCount(pet.grade) : 0;
  const tierSection = pet.collectible ? `<div class="section-title">Collection reward tiers · ${esc(pet.grade_label)}</div><div class="coll-tier-inline"><div class="coll-tier-inline-head"><span class="coll-progress-text">${gradeOwned}/${gradeTotal} ${esc(pet.grade_label)} pets checked</span>${collProgressHtml(gradeOwned, gradeTotal)}</div>${petTiersHtml(pet.grade, false)}<div class="coll-note">Tiers count checked pets of this grade in the Pet Collection book.</div></div>` : "";
  const specificSection = (acq.specific || []).length
    ? `<div class="coll-subhead">Named source${acq.specific.length === 1 ? "" : "s"} in item text</div>${collSourceListHtml(acq.specific, "Ticket")}`
    : `<div class="coll-muted coll-specific-none">No egg or ticket description names this pet directly. It can come from the grade pools below.</div>`;
  const eventSection = (acq.event_tickets || []).length ? `<div class="coll-subhead">Event summon tickets</div>${collSourceListHtml(acq.event_tickets, "Event ticket")}` : "";
  const poolSections = pet.collectible
    ? `${specificSection}<div class="coll-subhead">Eggs that can award ${esc(pet.grade_label)} pets</div>${collSourceListHtml(acq.eggs, "Egg")}<div class="coll-subhead">Tickets that can award ${esc(pet.grade_label)} pets</div>${collSourceListHtml(acq.tickets, "Ticket")}`
    : `${eventSection}${specificSection}<div class="coll-note">Event pets are not in the standard egg or ticket pools listed for the 43 collectible pets.</div>`;
  const html = `<button class="btn sm modal-close" data-close aria-label="Close">×</button>
    <div class="coll-pet-modal-head">
      <div class="coll-pet-modal-img coll-grade-border--${pet.grade}">
        <img src="${esc(pet.icon)}" alt="${esc(pet.name)}" onerror="this.style.visibility='hidden'">
      </div>
      <div class="coll-pet-modal-info">
        <div class="m-title">${esc(pet.name)}</div>
        <div class="m-sub coll-pet-modal-badges"><span class="coll-grade coll-grade--${pet.grade}">${esc(pet.grade_label)}</span>${pet.event ? '<span class="coll-event-badge">Event pet</span>' : '<span class="coll-badge coll-badge--collect">Collectible pet</span>'}<span class="coll-source-id">Pet #${pet.pet_index}</span></div>
        <div class="coll-modal-actions">${pet.collectible ? collCheckButton(key, checked, `${checked ? "Unmark" : "Mark"} ${pet.name} as collected`, "", reopen) : ""}${collStarButton(petBookmarkKey(pet), "Bookmark " + pet.name, reopen)}</div>
      </div>
    </div>
    ${pet.desc ? `<p class="coll-pet-desc">${esc(pet.desc)}</p>` : ""}
    ${pet.event ? '<div class="coll-note coll-note--event">Event pet. It is not counted in the 43 standard Pet Collection pets and has no check-off in the grade tiers.</div>' : ""}
    <div class="section-title">Pet bonuses</div>
    <div class="coll-skill-list">${skills}</div>
    ${tierSection}
    <div class="section-title">Acquisition</div>
    <div class="coll-note">${esc(acq.note || "")}</div>
    ${poolSections}
    <div class="m-actions"><button class="btn sm" type="button" data-close>Close</button></div>`;
  openModal(html, "modal-panel--pet");
}

function toggleCollection(listName, key, reopenPetAttr) {
  if (!key || (listName !== "owned" && listName !== "bookmarks")) return Promise.resolve(false);
  return queueCollectionWrite(async () => {
    const target = listName === "owned" ? collectionOwned : collectionBookmarks;
    const was = target.has(key);
    try {
      const s = await api("/api/state/collection/toggle", { method: "POST", body: { list: listName, key } });
      applyCollectionState(s);
      const modalOpen = typeof document !== "undefined" && $("#modal") && !$("#modal").hidden;
      const focusToken = modalOpen ? null : collectionFocusToken(document.activeElement);
      render();
      restoreCollectionFocus(focusToken);
      const reopen = reopenPetAttr != null && reopenPetAttr !== "" ? parseInt(reopenPetAttr, 10) : null;
      if (reopen != null && !Number.isNaN(reopen) && !$("#modal").hidden) openPetDetail(reopen);
      showToast(listName === "owned" ? (was ? "Unmarked as collected" : "Marked as collected") : (was ? "Bookmark removed" : "Bookmark added"));
      return true;
    } catch (e) {
      showToast("Error: " + e.message, "err");
      return false;
    }
  });
}

/* ---------------- Modal ---------------- */
function openModal(html) {
  const panelClass = arguments[1] || "";
  const modal = $("#modal");
  if (!modal) return;
  if (modal.hidden) lastFocused = document.activeElement;
  const panel = $("#modal-panel");
  panel.className = "modal-panel" + (panelClass ? " " + panelClass : "");
  panel.innerHTML = html;
  modal.hidden = false;
  modal.setAttribute("role", "dialog");
  modal.setAttribute("aria-modal", "true");
  document.body.style.overflow = "hidden";
  // Move focus into the modal panel so keyboard users land inside it
  const focusable = panel.querySelector("button, [href], input, select, textarea, [tabindex]:not([tabindex='-1'])");
  if (focusable) focusable.focus();
}
function closeModal() {
  const modal = $("#modal");
  if (!modal || modal.hidden) return;
  mapTrail = [];
  currentMapId = null;
  modal.hidden = true;
  modal.removeAttribute("aria-modal");
  document.body.style.overflow = "";
  // Return focus to the element that had it before the modal opened
  if (lastFocused && typeof lastFocused.focus === "function") {
    lastFocused.focus();
  }
  lastFocused = null;
}

/* Resolve all monster records matching a drop source entry.
   Duplicate-named monsters share a name but have distinct IDs and drops;
   return every match so none are collapsed. */
function monstersForDropSource(e) {
  if (e.id != null) {
    const m = byId.monster.get(e.id);
    return m ? [m] : [];
  }
  if (e.name) {
    return (monstersByName.get(e.name) || []).slice();
  }
  return [];
}

function openItem(id) {
  const it = byId.item.get(id); if (!it) return;
  const stats = it.stats;
  const statBoxes = stats
    ? [["atk", "ATK"], ["def", "DEF"], ["ar", "AR"], ["dr", "DR"]]
      .filter(([k]) => stats[k] != null)
      .map(([k, l]) => `<div class="stat-box"><div class="k">${l}</div><div class="v">${stats[k]}</div></div>`)
      .join("")
    : "";
  const baseStatsRow = equipmentBaseStatsRow(id);
  const baseStatsEmptyText = it.type === "Equipment"
    ? "Base stats are unavailable for this item."
    : "Base stats are not available for this item.";
  const baseStatsDataNote = it.type === "Equipment"
    ? '<details class="profile-source"><summary>Data note</summary>No matching cItemEquipTable row in local data for this item ID.</details>'
    : "";
  const baseStatsSectionHtml = baseStatsRow
    ? equipmentBaseStatsHtml(id)
    : (statBoxes ? `<div class="stat-grid">${statBoxes}</div>` : `<div style="color:var(--muted);font-size:13px">${baseStatsEmptyText}</div>${baseStatsDataNote}`) + equipmentGapNoteHtml(it.type === "Equipment" ? id : null);
  const sb = it.set_bonuses;
  const bonuses = sb && (sb["2piece"] || sb["4piece"] || sb["6piece"])
    ? ["2piece", "4piece", "6piece"]
        .filter((pc) => sb[pc])
        .map((pc) => `<div class="set-bonus-row"><span class="set-bonus-pc">${pc.replace("piece", "pc")}</span><span class="set-bonus-txt">${esc(sb[pc])}</span></div>`)
        .join("")
    : "";
  const srcRows = (it.drops_from || []).map((row) =>
    typeof row === "string"
      ? { id: null, name: row, rate: null, level: null, grade: null, native: false }
      : { id: row.id != null ? row.id : null,
          name: row.name || row.monster || "",
          rate: row.rate != null ? row.rate : null,
          level: row.level != null ? row.level : null,
          grade: row.grade || null,
          native: isNativeDropSource(row.source_type) }
  ).filter((r) => r.name);
  // Dedup by monster id (or name) keeping the best rate for that monster.
  const bySrc = new Map();
  for (const r of srcRows) {
    const key = r.id != null ? "id:" + r.id : "nm:" + r.name;
    const e = bySrc.get(key);
    if (!e) bySrc.set(key, { id: r.id, name: r.name, rate: r.rate, level: r.level, grade: r.grade, native: r.native });
    else {
      if (r.rate != null && (e.rate == null || r.rate > e.rate)) e.rate = r.rate;
      if (r.native) e.native = true;
    }
  }
  const uniqueSrcs = [...bySrc.values()];
  const srcNameCounts = new Map();
  uniqueSrcs.forEach((e) => { if (e.name) srcNameCounts.set(e.name, (srcNameCounts.get(e.name) || 0) + 1); });
  const drops = uniqueSrcs.flatMap((e) => {
    const ms = monstersForDropSource(e);
    if (ms.length === 0) {
      return `<div class="drop-row"><div class="d-name">${esc(e.name)}</div>${dropRateBadgeHtml(e.rate, e.native)}</div>`;
    }
    return ms.map((m) => {
      const isNativeDrop = e.native || (m && isNativeDropSource(m.drop_source));
      const provBadge = dropRateBadgeHtml(e.rate, isNativeDrop);
      const lv = e.level != null ? e.level : m.level;
      const gr = m.grade || e.grade;
      const nativeLocs = nativeMapsForMonster(m.id);
      const nativeLoc = nativeLocs[0] || null;
      // Map/zone wiring from monster_map_complete.json — show verified location
      // for the drop source monster, with Verified / Patch Inferred badges, or
      // NO_MONSTERS for town/safe zones.
      const mmEntry = MONSTER_MAP_LOOKUP[m.id] || {};
      const mmVerified = mmEntry.verified_locations && mmEntry.verified_locations.length ? mmEntry.verified_locations : [];
      const mmInferred = mmEntry.inferred_locations && mmEntry.inferred_locations.length ? mmEntry.inferred_locations : [];
      const mmLoc = mmVerified[0];
      const mmCls = mmLoc ? (MAP_CLASSIFICATION[mmLoc.world_key] || {}) : {};
      const isNoMonsters = mmCls.classification === "town_safe_zone";
      const isUnconfirmed = mmCls.classification === "unconfirmed";
      let mapHintHtml;
      if (nativeLoc) {
        const pts = Number(nativeLoc.hit.spawn_point_count) || 0;
        const divs = (nativeLoc.hit.divisions || []).join(", ");
        const extraMaps = nativeLocs.length > 1 ? ` +${nativeLocs.length - 1} more map${nativeLocs.length - 1 === 1 ? "" : "s"}` : "";
        mapHintHtml = `<span class="badge evidence-native" title="Native K77 / current PatchTable spawn table row">Native spawn</span> <div style="font-size:11px;color:var(--muted)">${esc(nativeLoc.mapName)}${nativeLoc.variant ? ` (${esc(nativeLoc.variant)})` : ""} · ${esc(pts)} pt${pts === 1 ? "" : "s"}${divs ? ` · div ${esc(divs)}` : ""}${esc(extraMaps)}</div>`;
      } else if (isNoMonsters) {
        mapHintHtml = `<span class="badge no-monsters" title="Town / safe zone — no monster spawns">NO_MONSTERS</span> <div style="font-size:11px;color:var(--muted)">Town / safe zone — no monster spawns</div>`;
      } else if (isUnconfirmed) {
        mapHintHtml = `<span class="badge unconfirmed" title="No verified spawn data yet">UNCONFIRMED</span> <div style="font-size:11px;color:var(--muted)">UNCONFIRMED (no verified spawn data)</div>`;
      } else if (mmLoc || mmInferred.length) {
        const verifiedBadge = mmLoc ? `<span class="badge evidence-verified" title="Verified spawn row in local map data (monster_map_complete.json)">Verified</span>` : "";
        const inferredBadge = mmInferred.length ? `<span class="badge evidence-inferred" title="Patch table join; medium/low confidence">Inferred</span>` : "";
        const loc = mmLoc || mmInferred[0];
        mapHintHtml = `${verifiedBadge}${inferredBadge} <div style="font-size:11px;color:var(--muted)">Zone: ${esc(loc.region_name || loc.world_key)}${loc.spawn_table ? ` · ${esc(loc.spawn_table)}` : ""}</div>`;
      } else {
        mapHintHtml = `<div style="font-size:11px;color:var(--muted)">Location unconfirmed</div>`;
      }
      const unreleasedBadge = isUnreleasedMonster(m)
        ? '<span class="badge unreleased" style="font-size:10px;margin-left:6px">Future Update (Lv.80+)</span>'
        : "";
      const idBadge = (ms.length > 1 || (srcNameCounts.get(e.name) || 0) > 1) ? `<span class="badge monster-id">ID ${m.id}</span>` : "";
      return `<div class="drop-row" data-act="monster" data-id="${m.id}" style="cursor:pointer">
          <div class="d-thumb">${iconInner("monster", m.id, false)}</div>
          <div class="drop-item-info">
            <div class="d-name">${esc(e.name)}${idBadge}${unreleasedBadge}</div>
            <div style="font-size:11px;color:var(--muted)">Lv ${esc(lv)} · ${esc(gr)}</div>
            ${mapHintHtml}
          </div>
          ${provBadge}
        </div>`;
    });
  }).join("");
  const wished = owned.has(id);
  const sourceNote = it.source_verified
    ? ""
    : `<div class="source-note"><span class="badge evidence-source-unverified">Source unverified</span> ${esc(it.source_note || "No acquisition source confirmed in local data.")}</div>`;
  const craftOutRecipes = [];
  const craftMatRecipes = [];
  if (DB.crafting) {
    for (const r of DB.crafting.recipes || []) {
      if ((r.outputs || []).some((o) => Number(o.item_id) === Number(id))) craftOutRecipes.push(r);
      if ((r.materials || []).some((m) => (m.item_ids || []).some((mid) => Number(mid) === Number(id)))) craftMatRecipes.push(r);
    }
  }
  const craftOutHtml = craftOutRecipes.length
    ? `<div class="drops-list">${craftOutRecipes.map((r) => {
        const chances = (r.outputs || []).filter((o) => Number(o.item_id) === Number(id))
          .map((o) => `${craftResultLabel(o.result_type)} ${craftRatePct(o.result_rate)} · ×${o.result_min === o.result_max ? o.result_min : `${o.result_min}–${o.result_max}`}`).join(" · ");
        return `<div class="drop-row" data-act="craft" data-id="${r.craft_index}" style="cursor:pointer"><div class="drop-item-info"><div class="d-name">Craft #${r.craft_index} · ${esc(craftOutputName(r))}</div><div class="craft-result-meta">${esc(chances)}</div></div><span class="badge">View recipe</span></div>`;
      }).join("")}</div>`
    : `<div style="color:var(--muted);font-size:13px">No crafting recipe produces this item.</div>`;
  const craftMatHtml = craftMatRecipes.length
    ? `<div class="drops-list">${craftMatRecipes.map((r) => {
        const need = (r.materials || []).filter((m) => (m.item_ids || []).some((mid) => Number(mid) === Number(id))).map((m) => `×${m.value}`).join(", ");
        return `<div class="drop-row" data-act="craft" data-id="${r.craft_index}" style="cursor:pointer"><div class="drop-item-info"><div class="d-name">${esc(craftOutputName(r))} <span class="craft-id">#${r.craft_index}</span></div><div class="craft-result-meta">Needs ${esc(need)}</div></div><span class="badge">View recipe</span></div>`;
      }).join("")}</div>`
    : `<div style="color:var(--muted);font-size:13px">Not a material in any recipe.</div>`;
  const wishBtn = wished
    ? `<button class="btn danger sm" data-act="unown" data-id="${id}">− Remove from wishlist</button>`
    : `<button class="btn primary sm" data-act="own" data-id="${id}">★ Add to wishlist</button>`;
  const html = `
    <button class="btn sm modal-close" data-close aria-label="Close">×</button>
    <div class="m-head">
      <div class="m-thumb">${iconInner("item", id, false)}</div>
      <div>
        <div class="m-title">${esc(it.name)}${it.name_ko ? ` <span class="ko-name">${esc(it.name_ko)}</span>` : ""}</div>
        <div class="m-sub">${esc(it.type)} · ${esc(it.category)} · <b style="color:#fff">${esc(it.rarity)}</b></div>
      </div>
    </div>
    ${itemDescriptionSectionHtml(id)}
    ${sourceNote}
    <div class="section-title">Base stats</div>
    ${baseStatsSectionHtml}
    ${itemEnhancementSectionHtml(id, it.type)}
    ${bonuses ? `<div class="section-title">Set bonuses</div>${bonuses}` : ""}
    ${gameSetSectionHtml(id)}
    ${DB.crafting ? `<div class="section-title">Crafted by (${craftOutRecipes.length})</div>${craftOutHtml}` : ""}
    ${DB.crafting ? `<div class="section-title">Used to craft (${craftMatRecipes.length})</div>${craftMatHtml}` : ""}
    <div class="section-title">Dropped by (${uniqueSrcs.length})</div>
    ${drops ? `<div class="drops-list">${drops}</div>` : `<div style="color:var(--muted);font-size:13px">No drop sources recorded.</div>`}
    <div class="m-actions">${wishBtn}</div>`;
  openModal(html);
}

/* ---------------- Timegate-style spawn-area overlay ---------------- */
function k68SpawnRecordsForMonster(k68, m) {
  const spawns = (k68 && k68.spawns) || [];
  const mid = String(m.id);
  // ID-strict: name+level matching can collide when two monsters share a name
  // and level (for example Lloyd Lv 80 IDs 10267 and 280080).
  return spawns.filter((sp) => sp.monster_index != null && String(sp.monster_index) === mid);
}

/* When map art fails to load, hide the marker layer and its legend so they do
   not sit on top of the placeholder. */
function mapArtError(img) {
  if (!img) return;
  img.style.display = "none";
  img.insertAdjacentHTML("afterend", '<span class="map-art-placeholder">Map preview unavailable</span>');
  const box = img.closest ? img.closest(".map-artbox") : null;
  const markers = box ? box.querySelector(".map-marker-layer") : null;
  if (markers) markers.style.display = "none";
  const panel = img.closest ? img.closest(".map-preview-panel") : null;
  const legend = panel ? panel.querySelector(".map-loc-legend") : null;
  if (legend) legend.style.display = "none";
  const card = panel ? panel.querySelector("#map-waypoint-card") : null;
  if (card) {
    card.style.display = "none";
    card.hidden = true;
    card.innerHTML = "";
  }
}

function buildNativeSpawnOverlay(worldKey, mapId) {
  const native = NATIVE_MAP_SPAWNS[worldKey] || null;
  const art = ZONE_ART[worldKey] || null;
  const hasArt = !!(native && native.zone_art && native.zone_art.available && art && art.file);
  if (!native || !hasArt) return { html: "", count: 0, divisions: 0, visibleRegions: 0 };
  const regions = (native.regions || []).filter((r) => r.visible_on_land && r.path);
  const bossByMonsterId = new Map();
  fieldBossMarkerEntries(worldKey, mapId).forEach(({ boss }) => {
    bossByMonsterId.set(String(boss.id), boss);
  });
  const paths = regions.map((r) => {
    const ids = (r.monster_ids || []).join(",");
    const names = (r.monster_names || []).slice(0, 5).join(", ");
    const more = (r.monster_names || []).length > 5 ? ` +${r.monster_names.length - 5} more` : "";
    const label = `Spawn region div ${r.division_index}`;
    const title = `Spawn region (division ${r.division_index}) · ${r.point_count} point${r.point_count === 1 ? "" : "s"} · ${names}${more}`;
    const boss = (r.monster_ids || []).map((id) => bossByMonsterId.get(String(id))).find(Boolean) || null;
    const bossAttrs = boss ? ` data-boss-id="${esc(boss.id)}"` : "";
    const cls = `spawn-region${boss ? " spawn-region--fieldboss" : ""}`;
    return `<path class="${cls}" d="${esc(r.path)}" data-act="highlight-map-marker" data-division="${r.division_index}" data-monster-ids="${esc(ids)}" data-label="${esc(label)}"${bossAttrs} tabindex="0" role="button" aria-label="${esc(title)}"><title>${esc(title)}</title></path>`;
  }).join("");
  const maskUrl = String(art.file).replace(/'/g, "%27");
  const html = `<div class="map-region-layer" style="-webkit-mask-image:url('${maskUrl}');mask-image:url('${maskUrl}')"><svg class="map-region-svg" viewBox="0 0 512 512" preserveAspectRatio="xMidYMid meet" aria-label="Native spawn regions">${paths}</svg></div>`;
  return { html, count: native.spawn_point_rows, divisions: native.division_count, visibleRegions: regions.length };
}

/* Buttons for the monsters in the selected spawn region. Tapping one opens the
   same monster details modal as a Field boss icon marker. */
function mapRegionMonstersHtml(rawIds) {
  const ids = [...new Set((Array.isArray(rawIds) ? rawIds : String(rawIds || "").split(","))
    .map((x) => String(x).trim()).filter(Boolean))];
  if (!ids.length) return "";
  const buttons = ids.map((id) => {
    const m = byId.monster.get(Number(id)) || byId.monster.get(id);
    const p = m ? null : monsterProfileFor(id);
    const name = (m && m.name) || (p && (p.name_en || p.name)) || monsterDisplayName(id);
    const level = m && m.level != null ? m.level : (p && p.level != null ? p.level : null);
    const grade = m && m.grade ? m.grade : (p && p.grade ? p.grade : "");
    const meta = [
      level != null ? `Lv ${level}` : "",
      grade ? monsterGradeLabel(grade) : "",
    ].filter(Boolean).join(" · ");
    return `<button type="button" class="map-region-monster-btn" data-act="monster" data-id="${esc(id)}" title="Open ${esc(name)} stats and details">
        <span class="map-region-monster-icon">${iconInner("monster", id, false)}</span>
        <span class="map-region-monster-info"><b>${esc(name)}</b>${meta ? `<small>${esc(meta)}</small>` : ""}</span>
      </button>`;
  }).join("");
  const title = ids.length === 1 ? "Monster in this area" : `Monsters in this area (${ids.length})`;
  return `<div class="map-region-monsters-head" role="heading" aria-level="3">${title} <span>Tap for stats</span></div><div class="map-region-monsters-list">${buttons}</div>`;
}

function highlightMapMonsterIds(rawIds, label) {
  const ids = new Set((Array.isArray(rawIds) ? rawIds : String(rawIds || "").split(","))
    .map((x) => String(x).trim()).filter(Boolean));
  if (!ids.size) { clearMapHighlight(); return; }
  const regions = Array.from(document.querySelectorAll("#map-spawn-overlay .spawn-region"));
  const bossMarkers = Array.from(document.querySelectorAll("#map-spawn-overlay .map-loc-marker--fieldboss"));
  const bossMarkerHits = bossMarkers.filter((marker) => ids.has(String(marker.getAttribute("data-boss-id") || "")));
  const anyHit = regions.some((region) => String(region.getAttribute("data-monster-ids") || "")
    .split(",").filter(Boolean).some((id) => ids.has(id)));
  const cards = Array.from(document.querySelectorAll("#modal .k50-monster-card"));
  const anyCard = cards.some((card) => ids.has(String(card.getAttribute("data-monster-id") || "")));
  if (!regions.length && !anyCard && !bossMarkerHits.length) { clearMapHighlight(); return; }
  const sharedIds = new Set();
  let bossHighlight = bossMarkerHits.length > 0;
  // Field boss spawns highlight the monster icon, not a green region.
  bossMarkers.forEach((marker) => {
    const hit = ids.has(String(marker.getAttribute("data-boss-id") || ""));
    marker.classList.toggle("is-boss-highlighted", hit);
  });
  if (anyHit) {
    regions.forEach((region) => {
      const regionIds = String(region.getAttribute("data-monster-ids") || "").split(",").filter(Boolean);
      const hit = regionIds.some((id) => ids.has(id));
      const bossRegion = region.getAttribute("data-boss-id") != null;
      if (bossRegion) {
        region.classList.remove("is-highlighted");
        region.classList.toggle("is-boss-highlighted", hit);
      } else {
        region.classList.remove("is-boss-highlighted");
        region.classList.toggle("is-highlighted", hit);
      }
      region.classList.toggle("is-dimmed", !hit);
      if (hit) {
        if (bossRegion) bossHighlight = true;
        regionIds.forEach((rid) => { if (!ids.has(rid)) sharedIds.add(rid); });
      }
    });
  } else {
    regions.forEach((region) => region.classList.remove("is-highlighted", "is-boss-highlighted", "is-dimmed"));
  }
  const status = $("#map-highlight-status");
  const clearBtn = $("#map-clear-highlight");
  const legend = $("#map-spawn-legend");
  if (legend && legend.classList) legend.classList.toggle("is-boss-highlighted", bossHighlight);
  if (status) {
    if (status.classList) status.classList.toggle("is-boss-highlighted", bossHighlight);
    const suffix = bossHighlight
      ? (anyHit ? "" : " · spawn point off visible map art")
      : ((regions.length && !anyHit) ? " · no visible spawn region on map art" : "");
    const sharedNames = Array.from(sharedIds).map((rid) => {
      const m = byId.monster.get(Number(rid)) || byId.monster.get(rid);
      return m && m.name ? m.name : "";
    }).filter(Boolean);
    const shared = sharedNames.length
      ? ` · shared with ${sharedNames.slice(0, 3).join(", ")}${sharedNames.length > 3 ? ` +${sharedNames.length - 3} more` : ""}`
      : "";
    let bossName = "";
    if (bossHighlight) {
      const bossId = String((bossMarkerHits[0] && bossMarkerHits[0].getAttribute("data-boss-id")) || "");
      const boss = bossList().find((b) => String(b.id) === bossId);
      if (boss) bossName = `${boss.name} · Lv ${boss.level ?? "—"}`;
    }
    status.textContent = bossHighlight
      ? `Field boss: ${bossName || label || "spawn region"}${suffix}${shared}`
      : `Highlighted: ${label || "spawn region"}${suffix}${shared}`;
  }
  const regionMonsters = $("#map-region-monsters");
  if (regionMonsters) {
    regionMonsters.innerHTML = mapRegionMonstersHtml(Array.from(ids));
    regionMonsters.hidden = false;
  }
  const hiddenHit = cards.some((card) => ids.has(String(card.getAttribute("data-monster-id") || "")) && card.hidden);
  if (hiddenHit) setMapShowAll("monsters", true, null);
  cards.forEach((card) => {
    const hit = ids.has(String(card.getAttribute("data-monster-id") || ""));
    card.classList.toggle("is-map-highlighted", hit);
  });
  if (clearBtn) {
    clearBtn.hidden = false;
    if (clearBtn.classList) clearBtn.classList.toggle("is-boss-highlighted", bossHighlight);
  }
}

function highlightMapMonster(id) {
  const key = String(id || "");
  if (!key) { clearMapHighlight(); return; }
  const ids = key.split(",").filter(Boolean);
  let label = "";
  if (ids.length === 1) {
    const m = byId.monster.get(Number(ids[0])) || byId.monster.get(ids[0]);
    label = m ? `${m.name} · Lv ${m.level}` : `Monster ${ids[0]}`;
  }
  highlightMapMonsterIds(ids, label || "spawn region");
}

function clearMapHighlight() {
  const regionMonsters = $("#map-region-monsters");
  if (regionMonsters) {
    regionMonsters.hidden = true;
    regionMonsters.innerHTML = "";
  }
  const status = $("#map-highlight-status");
  if (status) {
    status.textContent = "All monsters";
    if (status.classList) status.classList.remove("is-boss-highlighted");
  }
  const legend = $("#map-spawn-legend");
  if (legend && legend.classList) legend.classList.remove("is-boss-highlighted");
  document.querySelectorAll("#map-spawn-overlay .spawn-region").forEach((region) => {
    region.classList.remove("is-highlighted", "is-boss-highlighted", "is-dimmed");
  });
  document.querySelectorAll("#map-spawn-overlay .map-loc-marker--fieldboss").forEach((marker) => {
    marker.classList.remove("is-boss-highlighted");
  });
  document.querySelectorAll("#modal .k50-monster-card").forEach((card) => {
    card.classList.remove("is-map-highlighted");
  });
  const clearBtn = $("#map-clear-highlight");
  if (clearBtn) {
    clearBtn.hidden = true;
    if (clearBtn.classList) clearBtn.classList.remove("is-boss-highlighted");
  }
}

/* Scroll the map modal panel to a given offset, honoring reduced-motion. */
function scrollPanelTo(panel, top) {
  if (!panel) return;
  const target = Math.max(0, Math.round(top));
  let reduce = false;
  if (typeof window !== "undefined" && typeof window.matchMedia === "function") {
    try { reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches; } catch (e) { reduce = false; }
  }
  if (typeof panel.scrollTo === "function") {
    try { panel.scrollTo({ top: target, behavior: reduce ? "auto" : "smooth" }); return; } catch (e) { /* fall back to scrollTop */ }
  }
  panel.scrollTop = target;
}

/* Jump links scroll the map modal to a section; Data notes opens when targeted. */
function jumpToMapSection(targetId) {
  const panel = document.getElementById("modal-panel");
  const target = targetId ? document.getElementById(targetId) : null;
  if (!panel || !target || typeof panel.getBoundingClientRect !== "function" || typeof target.getBoundingClientRect !== "function") return;
  if (target.tagName && target.tagName.toLowerCase() === "details") target.open = true;
  const mr = panel.getBoundingClientRect();
  const tr = target.getBoundingClientRect();
  scrollPanelTo(panel, tr.top - mr.top + panel.scrollTop - mapScrollOffset(panel));
}

/* Space above a jumped-to section or the map preview: sticky jump bar plus a small gap. */
function mapScrollOffset(panel) {
  const bar = panel && typeof panel.querySelector === "function" ? panel.querySelector(".map-jump-bar") : null;
  return (bar && bar.offsetHeight ? bar.offsetHeight : 0) + 8;
}

/* After a monster or spawn-region highlight, bring the map preview and its
   monster list into view. On desktop the preview is sticky, but it can be
   taller than the visible modal once the region monster list appears. */
function revealMapPreview() {
  const panel = document.getElementById("modal-panel");
  const preview = panel && typeof panel.querySelector === "function" ? panel.querySelector(".map-preview-panel") : null;
  if (!panel || !preview || typeof panel.getBoundingClientRect !== "function" || typeof preview.getBoundingClientRect !== "function") return;
  const mr = panel.getBoundingClientRect();
  const pr = preview.getBoundingClientRect();
  const bar = typeof panel.querySelector === "function" ? panel.querySelector(".map-jump-bar") : null;
  const barBottom = bar && typeof bar.getBoundingClientRect === "function" ? bar.getBoundingClientRect().bottom : mr.top;
  const fullyVisible = pr.top >= barBottom - 1 && pr.bottom <= mr.bottom + 1;
  if (fullyVisible) return;
  scrollPanelTo(panel, pr.top - mr.top + panel.scrollTop - mapScrollOffset(panel));
}

const MAP_LIST_PREVIEW = 5;

function setMapShowAll(kind, showAll, button) {
  const isItems = kind === "items";
  const grid = document.getElementById(isItems ? "map-item-grid" : "map-monster-grid");
  if (!grid) return;
  grid.setAttribute("data-show-all", showAll ? "true" : "false");
  if (!isItems) {
    grid.querySelectorAll(".map-list-extra").forEach((el) => { el.hidden = !showAll; });
  }
  const btn = button || document.querySelector(`[data-act="show-all-map-${kind}"]`);
  if (btn) {
    const total = Number(btn.getAttribute("data-total") || 0);
    const preview = Number(btn.getAttribute("data-preview") || MAP_LIST_PREVIEW);
    const noun = isItems ? "items" : "monsters";
    btn.textContent = showAll ? `Show top ${preview} ${noun}` : `Show all ${total} ${noun}`;
    btn.setAttribute("aria-expanded", String(showAll));
  }
  if (isItems) applyMapItemFilter();
}

function toggleMapShowAll(kind, button) {
  const grid = document.getElementById(kind === "items" ? "map-item-grid" : "map-monster-grid");
  if (!grid) return;
  setMapShowAll(kind, grid.getAttribute("data-show-all") !== "true", button);
}

/* Filter the map item list by text and/or item type. When a filter is active,
   every matching item is shown; when it is cleared, the five-row preview returns. */
function applyMapItemFilter() {
  const grid = document.getElementById("map-item-grid");
  if (!grid) return;
  const input = document.getElementById("map-item-search");
  const query = input && input.value ? String(input.value).trim().toLowerCase() : "";
  const activeChip = document.querySelector("#map-item-chips .map-chip.is-active");
  const type = activeChip ? (activeChip.getAttribute("data-type") || "all") : "all";
  const searching = query !== "" || type !== "all";
  const showAll = grid.getAttribute("data-show-all") === "true";
  const tiles = Array.from(grid.querySelectorAll(".k50-item-tile"));
  let visible = 0;
  tiles.forEach((tile) => {
    const index = Number(tile.getAttribute("data-item-index") || 0);
    const text = String(tile.getAttribute("data-item-search") || "").toLowerCase();
    const tileType = tile.getAttribute("data-item-type") || "";
    const matches = (!query || text.includes(query)) && (type === "all" || tileType === type);
    const hidden = !matches || (!searching && !showAll && index >= MAP_LIST_PREVIEW);
    tile.hidden = hidden;
    if (!hidden) visible++;
  });
  const empty = document.getElementById("map-item-empty");
  if (empty) {
    const noneRecorded = tiles.length === 0;
    empty.textContent = noneRecorded ? "No obtainable items recorded for the monsters on this map." : "No items match your search.";
    empty.hidden = noneRecorded ? false : !(searching && visible === 0);
  }
  const result = document.getElementById("map-item-result");
  if (result) result.textContent = searching ? `${visible} of ${tiles.length} item${tiles.length === 1 ? "" : "s"} match` : "";
  const more = document.getElementById("map-item-more");
  if (more) more.hidden = searching;
}

function setMapItemType(type) {
  const group = document.getElementById("map-item-chips");
  if (!group) return;
  group.querySelectorAll(".map-chip").forEach((chip) => {
    const active = chip.getAttribute("data-type") === type;
    chip.classList.toggle("is-active", active);
    chip.setAttribute("aria-pressed", active ? "true" : "false");
  });
  applyMapItemFilter();
}

/* ---------------- Map exits, zone points and back trail ---------------- */
let mapTrail = [];       // map ids visited through exit links, for the Back button
let currentMapId = null; // map shown in the open map panel

/* Inline icons that match the game's area map: an arch for an exit and a
   swirl for a zone point. */
function mapLocIconSvg(kind) {
  if (kind === "exit") {
    return '<svg class="map-loc-icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M5.6 20v-8.2a6.4 6.4 0 0 1 12.8 0V20h-3.5v-8.2a2.9 2.9 0 0 0-5.8 0V20Z"/></svg>';
  }
  return '<svg class="map-loc-icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d="M12 3.4a8.6 8.6 0 1 1-8.6 8.6 5.8 5.8 0 0 1 5.8-5.8 3.6 3.6 0 0 1 3.6 3.6 2 2 0 0 1-2 2" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round"/></svg>';
}

function mapWaypointFeeText(price) {
  const value = Number(price);
  return Number.isFinite(value) && value > 0 ? `Fee ${value.toLocaleString("en-US")}` : "Free";
}

/* Keep markers 70 art pixels apart so every marker stays readable and
   tappable. The CSS marker is clamp(22px, 6%, 32px) and positions clamp to
   15px from the edge. On the smallest supported map square (170px, 280px
   viewport) a marker is 66 art pixels wide and the inset is 45 art pixels,
   so 70 art pixels and the 46..466 safe box keep all markers clear.
   Markers that must move keep their true map pixel in data-map-px/py and
   get a dashed line back to the true spot. */
function mapMarkerPlacement(px, py, placed) {
  const MIN_SEP = 70;
  const LO = 46;
  const HI = 466;
  const clampSafe = (v) => Math.min(HI, Math.max(LO, v));
  const ex = clampSafe(px);
  const ey = clampSafe(py);
  const clear = (x, y) => placed.every((p) => Math.hypot(x - p.x, y - p.y) >= MIN_SEP);
  if (clear(ex, ey)) return { x: ex, y: ey, drawX: px, drawY: py, moved: false };
  let near = placed[0];
  let best = Infinity;
  for (const p of placed) {
    const d = Math.hypot(ex - p.x, ey - p.y);
    if (d < best) { best = d; near = p; }
  }
  const base = best > 0.01 ? Math.atan2(ey - near.y, ex - near.x) : -Math.PI / 2;
  for (const dist of [MIN_SEP, MIN_SEP + 12, MIN_SEP + 28, MIN_SEP + 48]) {
    for (const offset of [0, 30, -30, 60, -60, 90, -90, 120, -120, 150, -150, 180]) {
      const angle = base + offset * Math.PI / 180;
      const cx = clampSafe(near.x + Math.cos(angle) * dist);
      const cy = clampSafe(near.y + Math.sin(angle) * dist);
      if (clear(cx, cy)) return { x: cx, y: cy, drawX: cx, drawY: cy, moved: true };
    }
  }
  return { x: ex, y: ey, drawX: px, drawY: py, moved: false };
}

/* Field boss markers use the same icon the game shows on its minimap:
   the SPR_Icon_FieldBoss sprite from ATLAS_Content_MapMark (local client
   bundle). The image is 60x60 RGBA, cropped from that atlas. */
const FIELD_BOSS_MARKER_SRC = "static/images/maps/marker_field_boss.webp";

/* Shared Field boss -> map join used by the map boss list and map markers.
   app_map_id is authoritative when present; otherwise match world_key. */
function bossEntriesForMap(worldKey, mapId) {
  const wk = worldKey || "";
  const id = mapId != null ? String(mapId) : "";
  const out = [];
  if (!wk && !id) return out;
  for (const boss of bossList()) {
    for (const entry of boss.maps || []) {
      const match = id && entry && entry.app_map_id
        ? String(entry.app_map_id) === id
        : Boolean(wk && entry && entry.world_key === wk);
      if (match) out.push({ boss, entry });
    }
  }
  return out.sort((a, b) => (a.boss.level || 0) - (b.boss.level || 0) || String(a.boss.name || "").localeCompare(String(b.boss.name || "")));
}

/* Field boss map entries and their native spawn points for one world. */
function fieldBossMarkerEntries(worldKey, mapId) {
  return bossEntriesForMap(worldKey, mapId);
}

/* Draw exits, zone points and Field boss spawn points on the 512x512 zone map
   image. Exit markers open the linked map; zone point markers show their name
   and fee; Field boss markers use the minimap monster icon and open the boss. */
function mapMarkerOverlayHtml(worldKey, mapId) {
  const info = worldKey ? MAP_LOCATIONS[worldKey] : null;
  const exits = info && Array.isArray(info.exits) ? info.exits : [];
  const waypoints = info && Array.isArray(info.waypoints) ? info.waypoints : [];
  const bossEntries = fieldBossMarkerEntries(worldKey, mapId);
  const hasPixel = (item) => item
    && Number.isFinite(Number(item.map_px)) && Number.isFinite(Number(item.map_py));
  const clamp = (v) => Math.min(508, Math.max(4, v));
  const styleFor = (px, py) => {
    const left = (px / 512 * 100).toFixed(2);
    const top = (py / 512 * 100).toFixed(2);
    return `left:clamp(15px, ${left}%, calc(100% - 15px));top:clamp(15px, ${top}%, calc(100% - 15px))`;
  };
  const placed = [];
  const links = [];
  const exitMarkers = [];
  const waypointMarkers = [];
  const fieldBossMarkers = [];
  const linkFor = (trueX, trueY, place) => {
    if (!place.moved) return;
    links.push(`<line x1="${trueX.toFixed(2)}" y1="${trueY.toFixed(2)}" x2="${place.drawX.toFixed(2)}" y2="${place.drawY.toFixed(2)}"/><circle cx="${trueX.toFixed(2)}" cy="${trueY.toFixed(2)}" r="3"/>`);
  };
  exits.forEach((exit) => {
    if (!exit || !exit.to_world_key || !hasPixel(exit)) return;
    const dest = GEM_MAP_BY_WK.get(exit.to_world_key);
    const label = dest ? mapDisplayName(dest) : (exit.to_name_en || "");
    if (!label) return;
    const trueX = clamp(Number(exit.map_px));
    const trueY = clamp(Number(exit.map_py));
    const place = mapMarkerPlacement(trueX, trueY, placed);
    placed.push({ x: place.x, y: place.y });
    linkFor(trueX, trueY, place);
    const px = place.drawX;
    const py = place.drawY;
    const tip = `Exit to ${label}${exit.quest_required ? " · Quest required" : ""}`;
    const cls = "map-loc-marker map-loc-marker--exit";
    const attrs = `style="${styleFor(px, py)}" data-map-px="${esc(exit.map_px)}" data-map-py="${esc(exit.map_py)}" data-tip="${esc(tip)}" aria-label="${esc(tip)}"`;
    if (dest) {
      exitMarkers.push(`<button type="button" class="${cls}" ${attrs} data-act="map-exit" data-id="${esc(dest.id)}">${mapLocIconSvg("exit")}</button>`);
    } else {
      exitMarkers.push(`<span class="${cls} map-loc-marker--static" ${attrs} tabindex="0" role="note">${mapLocIconSvg("exit")}</span>`);
    }
  });
  waypoints.forEach((wp, wpIndex) => {
    if (!wp || !wp.name_en || !hasPixel(wp)) return;
    const trueX = clamp(Number(wp.map_px));
    const trueY = clamp(Number(wp.map_py));
    const place = mapMarkerPlacement(trueX, trueY, placed);
    placed.push({ x: place.x, y: place.y });
    linkFor(trueX, trueY, place);
    const px = place.drawX;
    const py = place.drawY;
    const tip = `Zone point: ${wp.name_en} · ${mapWaypointFeeText(wp.price)}`;
    waypointMarkers.push(`<button type="button" class="map-loc-marker map-loc-marker--waypoint" style="${styleFor(px, py)}" data-map-px="${esc(wp.map_px)}" data-map-py="${esc(wp.map_py)}" data-tip="${esc(tip)}" aria-label="${esc(tip)}" aria-expanded="false" data-act="map-waypoint" data-wp="${wpIndex}">${mapLocIconSvg("waypoint")}</button>`);
  });
  bossEntries.forEach(({ boss, entry }) => {
    const points = entry && Array.isArray(entry.spawn_points) ? entry.spawn_points : [];
    points.forEach((pt, ptIndex) => {
      if (!pt || !Number.isFinite(Number(pt.px)) || !Number.isFinite(Number(pt.py))) return;
      const trueX = clamp(Number(pt.px));
      const trueY = clamp(Number(pt.py));
      const place = mapMarkerPlacement(trueX, trueY, placed);
      placed.push({ x: place.x, y: place.y });
      linkFor(trueX, trueY, place);
      const px = place.drawX;
      const py = place.drawY;
      const offLand = pt.on_land === false;
      const divText = pt.division_index != null ? ` · div ${pt.division_index}` : "";
      const tip = `Field boss: ${boss.name} · Lv ${boss.level ?? "—"}${divText}${offLand ? " · projected position off visible map art" : ""}`;
      fieldBossMarkers.push(`<button type="button" class="map-loc-marker map-loc-marker--fieldboss${offLand ? " map-loc-marker--offland" : ""}" style="${styleFor(px, py)}" data-map-px="${esc(pt.px)}" data-map-py="${esc(pt.py)}" data-tip="${esc(tip)}" aria-label="${esc(tip)}" data-act="monster" data-id="${esc(boss.id)}" data-boss-id="${esc(boss.id)}" data-spawn-index="${esc(pt.spawn_index ?? ptIndex)}"><img class="map-loc-marker-img" src="${FIELD_BOSS_MARKER_SRC}" alt="" width="60" height="60" aria-hidden="true" draggable="false"></button>`);
    });
  });
  if (!exitMarkers.length && !waypointMarkers.length && !fieldBossMarkers.length) {
    return { html: "", count: 0, exitCount: 0, waypointCount: 0, bossCount: 0, movedCount: 0 };
  }
  const linksSvg = links.length
    ? `<svg class="map-loc-links" viewBox="0 0 512 512" preserveAspectRatio="xMidYMid meet" aria-hidden="true">${links.join("")}</svg>`
    : "";
  return {
    html: `<div class="map-marker-layer"><div class="map-marker-frame">${linksSvg}${waypointMarkers.join("")}${exitMarkers.join("")}${fieldBossMarkers.join("")}</div></div>`,
    count: exitMarkers.length + waypointMarkers.length + fieldBossMarkers.length,
    exitCount: exitMarkers.length,
    waypointCount: waypointMarkers.length,
    bossCount: fieldBossMarkers.length,
    movedCount: links.length,
  };
}

function mapMarkerLegendHtml(markers) {
  if (!markers || !markers.count) return "";
  const exitText = `Exit${markers.exitCount === 1 ? "" : "s"} (${markers.exitCount})`;
  const waypointText = `Zone point${markers.waypointCount === 1 ? "" : "s"} (${markers.waypointCount})`;
  const bossCount = Number(markers.bossCount || 0);
  const bossText = `Field boss${bossCount === 1 ? "" : "es"} (${bossCount})`;
  let hint = markers.exitCount
    ? "Positions from native map tables. Select an exit marker to open its map."
    : "Positions from native map tables.";
  if (bossCount) hint += " Monster icon = Field boss spawn point.";
  if (markers.movedCount) hint += " Dashed lines mark the exact spot of a moved marker.";
  return `<div class="map-loc-legend" aria-label="Map markers">
      ${markers.exitCount ? `<span class="map-loc-legend-item"><span class="map-loc-legend-icon map-loc-legend-icon--exit">${mapLocIconSvg("exit")}</span>${exitText}</span>` : ""}
      ${markers.waypointCount ? `<span class="map-loc-legend-item"><span class="map-loc-legend-icon map-loc-legend-icon--waypoint">${mapLocIconSvg("waypoint")}</span>${waypointText}</span>` : ""}
      ${bossCount ? `<span class="map-loc-legend-item"><span class="map-loc-legend-icon map-loc-legend-icon--fieldboss"><img src="${FIELD_BOSS_MARKER_SRC}" alt="" width="20" height="20" aria-hidden="true"></span>${bossText}</span>` : ""}
      <span class="map-loc-legend-hint" id="map-loc-hint" data-default="${esc(hint)}">${esc(hint)}</span>
    </div>`;
}

/* Show a marker label in the legend hint on hover, focus or tap. While a zone
   point is selected, leaving the marker keeps its label in the hint. */
function updateMapLocHint(target, reset) {
  const hint = document.getElementById("map-loc-hint");
  if (!hint) return;
  const marker = !reset && target && target.closest ? target.closest(".map-loc-marker") : null;
  const selected = document.querySelector("#map-spawn-overlay .map-loc-marker--waypoint.is-selected");
  const fallback = hint.getAttribute("data-default") || "";
  const shown = marker || selected;
  hint.textContent = shown ? (shown.getAttribute("data-tip") || fallback) : fallback;
}

function showMapLocHint(e) { updateMapLocHint(e.target, false); }
function clearMapLocHint(e) { updateMapLocHint(e.target, true); }

/* Zone points stay on the current map, so selecting one opens a detail card
   under the map and marks the chosen marker. The Connections list reuses the
   same action through data-wp. */
function clearMapWaypoint(restoreFocus) {
  const selected = document.querySelector("#map-spawn-overlay .map-loc-marker--waypoint.is-selected");
  const markers = Array.from(document.querySelectorAll("#map-spawn-overlay .map-loc-marker--waypoint"));
  markers.forEach((m) => {
    if (m.classList) m.classList.remove("is-selected");
    if (m.setAttribute) m.setAttribute("aria-expanded", "false");
  });
  const listButtons = Array.from(document.querySelectorAll(".map-waypoint-btn"));
  listButtons.forEach((b) => { if (b.setAttribute) b.setAttribute("aria-expanded", "false"); });
  const card = document.getElementById("map-waypoint-card");
  if (card) { card.hidden = true; card.innerHTML = ""; }
  const hint = document.getElementById("map-loc-hint");
  if (hint) hint.textContent = hint.getAttribute("data-default") || "";
  if (restoreFocus && selected && typeof selected.focus === "function") {
    try { selected.focus(); } catch (e) { /* focus could not be restored */ }
  }
}

function toggleMapWaypoint(act) {
  if (!act || !act.getAttribute) return;
  const isListButton = !!(act.classList && act.classList.contains("map-waypoint-btn"));
  const wp = act.getAttribute("data-wp");
  const markers = Array.from(document.querySelectorAll("#map-spawn-overlay .map-loc-marker--waypoint"));
  const marker = act.classList && act.classList.contains("map-loc-marker")
    ? act
    : markers.find((m) => String(m.getAttribute("data-wp")) === String(wp));
  const wasSelected = !!(marker && marker.classList && marker.classList.contains("is-selected"));
  if (isListButton && wasSelected) { revealMapPreview(); return; }
  clearMapWaypoint();
  if (wasSelected || !marker) return;
  const overlay = document.getElementById("map-spawn-overlay");
  const worldKey = overlay ? overlay.getAttribute("data-world-key") : "";
  const info = worldKey ? MAP_LOCATIONS[worldKey] : null;
  const item = info && Array.isArray(info.waypoints) ? info.waypoints[Number(wp)] : null;
  const card = document.getElementById("map-waypoint-card");
  if (!card || !item || !item.name_en) return;
  marker.classList.add("is-selected");
  marker.setAttribute("aria-expanded", "true");
  const listButtons = Array.from(document.querySelectorAll(".map-waypoint-btn"));
  listButtons.forEach((b) => {
    if (b.setAttribute) b.setAttribute("aria-expanded", String(String(b.getAttribute("data-wp")) === String(wp)));
  });
  const fee = mapWaypointFeeText(item.price);
  card.innerHTML = `<span class="map-loc-legend-icon map-loc-legend-icon--waypoint map-waypoint-card-icon" aria-hidden="true">${mapLocIconSvg("waypoint")}</span><div class="map-waypoint-card-text"><div class="map-waypoint-card-title">${esc(item.name_en)}</div><div class="map-waypoint-card-meta">Zone point · ${esc(fee)}</div><div class="map-waypoint-card-note">In the game, this point warps you to another spot on this map. It does not open a different map.</div></div><button type="button" class="btn sm map-waypoint-card-close" data-act="map-waypoint-close" aria-label="Close zone point details">×</button>`;
  card.hidden = false;
  const hint = document.getElementById("map-loc-hint");
  if (hint) hint.textContent = marker.getAttribute("data-tip") || hint.getAttribute("data-default") || "";
  if (typeof card.scrollIntoView === "function") {
    try { card.scrollIntoView({ block: "nearest" }); } catch (e) { /* older engines */ }
  }
  if (isListButton) revealMapPreview();
}

/* Connections section: clickable exits to other maps and named zone points.
   Only exits whose destination map exists in this app become buttons; other
   exits stay plain text. Returns an empty string when no data exists. */
function mapConnectionsHtml(worldKey) {
  const info = worldKey ? MAP_LOCATIONS[worldKey] : null;
  if (!info) return "";
  const exitItems = (Array.isArray(info.exits) ? info.exits : []).map((exit) => {
    if (!exit || !exit.to_world_key) return "";
    const dest = GEM_MAP_BY_WK.get(exit.to_world_key);
    const label = dest ? mapDisplayName(dest) : (exit.to_name_en || "");
    if (!label) return "";
    const gates = [];
    if (exit.quest_required) gates.push('<span class="map-exit-quest">Quest required</span>');
    const familyLevel = Number(exit.req_family_level);
    if (Number.isFinite(familyLevel) && familyLevel > 0) gates.push(`<span class="map-exit-gate">Family Lv ${familyLevel.toLocaleString("en-US")}</span>`);
    const battlePower = Number(exit.req_battle_power);
    if (Number.isFinite(battlePower) && battlePower > 0) gates.push(`<span class="map-exit-gate">Battle Power ${battlePower.toLocaleString("en-US")}</span>`);
    const moneyCost = Number(exit.cost_money);
    if (Number.isFinite(moneyCost) && moneyCost > 0) gates.push(`<span class="map-exit-gate">Cost ${moneyCost.toLocaleString("en-US")}</span>`);
    const itemCount = Number(exit.cost_item_count);
    if (Number.isFinite(itemCount) && itemCount > 0) gates.push(`<span class="map-exit-gate">Item cost ×${itemCount.toLocaleString("en-US")}</span>`);
    const inner = `<span class="map-exit-name">${esc(label)}</span><span class="map-exit-arrow" aria-hidden="true">→</span>${gates.join("")}`;
    if (dest) {
      return `<button type="button" class="map-exit-btn" data-act="map-exit" data-id="${esc(dest.id)}" title="Open the ${esc(label)} map">${inner}</button>`;
    }
    return `<span class="map-exit-plain">${inner}</span>`;
  }).filter(Boolean);
  const waypointItems = (Array.isArray(info.waypoints) ? info.waypoints : []).map((wp, wpIndex) => {
    if (!wp || !wp.name_en) return "";
    return `<li class="map-waypoint"><button type="button" class="map-waypoint-btn" data-act="map-waypoint" data-wp="${wpIndex}" aria-expanded="false" aria-controls="map-waypoint-card" title="Show ${esc(wp.name_en)} on the map"><span class="map-waypoint-name">${esc(wp.name_en)}</span><span class="map-waypoint-fee">${esc(mapWaypointFeeText(wp.price))}</span></button></li>`;
  }).filter(Boolean);
  if (!exitItems.length && !waypointItems.length) return "";
  const exitsHtml = exitItems.length
    ? `<div class="map-conn-group"><div class="map-conn-head"><span class="map-conn-title">Exits (${exitItems.length})</span><span class="map-conn-sub">Open a linked map</span></div><div class="map-exit-list">${exitItems.join("")}</div></div>`
    : "";
  const waypointsHtml = waypointItems.length
    ? `<div class="map-conn-group"><div class="map-conn-head"><span class="map-conn-title">Zone points (${waypointItems.length})</span><span class="map-conn-sub">Named travel points on this map</span></div><ul class="map-waypoint-list">${waypointItems.join("")}</ul></div>`
    : "";
  return `<details class="k50-collapsible-section map-connections" id="map-connections" open>
      <summary class="k50-section-head">
        <span class="k50-section-title">Connections</span>
        <span class="k50-section-sub">Exits and zone points · native map tables</span>
      </summary>
      <div class="map-connections-body">${exitsHtml}${waypointsHtml}</div>
    </details>`;
}

/* ---------------- Hero Trials weekly dungeon ---------------- */
const WEEKLY_DAY_KEYS = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"];
const WEEKLY_DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

function weeklyDungeonForWorld(worldKey) {
  const days = Array.isArray(WEEKLY_DUNGEONS.days) ? WEEKLY_DUNGEONS.days : [];
  return days.find((d) => d && d.world_key === worldKey) || null;
}

/* Maps grid card badges: name the weekly dungeon and its weekday, and mark
   today's hall so the seven halls are easy to find in the Maps list. */
function weeklyCardBadge(m) {
  if (!m) return "";
  const day = weeklyDungeonForWorld(m.world_key);
  if (!day) return "";
  const clock = weeklyDungeonClock();
  const isToday = clock.dayIndex + 1 === Number(day.day_index);
  const title = isToday ? "Today's weekly dungeon" : `Weekly dungeon open on ${day.day_name || ""}`;
  return `<span class="badge weekly">Weekly Dungeon</span><span class="badge map-weekly-day-badge${isToday ? " is-today" : ""}" data-weekly-day="${esc(day.day_key || "")}" data-weekly-day-name="${esc(day.day_name || "")}" title="${esc(title)}">${esc(day.day_name || "")}${isToday ? " · Today" : ""}</span>`;
}

/* Monster Piece (codex) rows sit in the shared cDropTable day pools, but they
   are codex entries for monsters from other regions and do not belong to the
   Hero Trials halls. Leave them out of every hall drop list. */
function weeklyDropIsMonsterPiece(drop) {
  if (!drop) return false;
  const id = Number(drop.item_id);
  const meta = (WEEKLY_DUNGEONS.drop_items || {})[String(id)] || {};
  if ((meta.category || "") === "Monster Piece" || meta.is_codex_piece === true) return true;
  const existing = byId.item.get(id);
  return !!(existing && (existing.category === "Monster Piece" || existing.is_codex_piece === true));
}

function weeklyHallDrops(day) {
  const drops = day && Array.isArray(day.drops) ? day.drops : [];
  return drops.filter((drop) => drop && !weeklyDropIsMonsterPiece(drop));
}

function weeklyDropName(drop) {
  const id = Number(drop && drop.item_id);
  const existing = byId.item.get(id);
  const meta = (WEEKLY_DUNGEONS.drop_items || {})[String(id)] || {};
  return (existing && (existing.name || existing.name_en)) || meta.name_en || `Item ${id}`;
}

/* Names of one hall's own drops (never shared Monster Pieces). */
function weeklyHallDropNames(day) {
  const drops = weeklyHallDrops(day);
  const summary = (day && day.drop_summary) || {};
  const special = Array.isArray(summary.special_items) ? summary.special_items.filter(Boolean) : [];
  return special.length ? special : drops.map(weeklyDropName).filter(Boolean);
}

/* Drop pool text for one Hero Trials day card. */
function weeklyDropPoolText(day) {
  const drops = weeklyHallDrops(day);
  if (!drops.length) return "";
  const names = weeklyHallDropNames(day);
  const unit = drops.length === 1 ? "item" : "items";
  return `${drops.length} ${unit}${names.length ? ` · ${names.join(", ")}` : ""}`;
}

/* Apply the native cDropTable drop pool to each hall's monsters. The old CSV
   lists had equipment and Magic Mineral Ore rows that are not in cDropTable for
   the weekly drop indices; this replaces them per monster ID (same-name monsters
   in different halls keep their own hall pool). Shared Monster Piece (codex)
   rows are left out so each hall shows only its own drops. */
function applyWeeklyDungeonDrops() {
  const days = Array.isArray(WEEKLY_DUNGEONS.days) ? WEEKLY_DUNGEONS.days : [];
  const dropItems = WEEKLY_DUNGEONS.drop_items || {};
  const dayMobs = new Map();
  const weeklyMobIds = new Set();
  for (const day of days) {
    if (!day || !day.world_key) continue;
    const native = NATIVE_MAP_SPAWNS[day.world_key] || null;
    let ids = native && Array.isArray(native.monsters) ? native.monsters.map((nm) => Number(nm.monster_id)) : [];
    if (!ids.length && MAP_META[day.world_key]) ids = (MAP_META[day.world_key].monster_ids || []).map(Number);
    ids = ids.filter((id) => Number.isFinite(id) && id > 0);
    dayMobs.set(day, ids);
    ids.forEach((id) => weeklyMobIds.add(id));
  }
  if (!weeklyMobIds.size) return { monsters: 0, itemsAdded: 0, days: 0 };
  let itemsAdded = 0;
  const usedIds = new Set();
  for (const day of days) {
    weeklyHallDrops(day).forEach((drop) => usedIds.add(Number(drop.item_id)));
  }
  for (const id of usedIds) {
    if (byId.item.has(id)) continue;
    const meta = dropItems[String(id)];
    if (!meta) continue;
    const item = {
      id, name_en: meta.name_en || `Item ${id}`, name_ko: "", type: meta.type || "Etc",
      category: meta.category || "", rarity: meta.rarity || "Normal", stats: null,
      main_ability: {}, minor_abilities: [], secondary_options: [], enchant: {},
      set_index: null, set_key: null, set_bonuses: {}, set_note: "", refine: {}, exclusive: {},
      skills: [], stat_provenance: {}, drops_from: [], source_type: "native_weekly_cDropTable",
      source_verified: true, source_note: "Hero Trials weekly dungeon native cDropTable drop pool.",
      total_sources: 0, is_codex_piece: (meta.category || "") === "Monster Piece",
    };
    item.name = item.name_en;
    DB.items.push(item);
    byId.item.set(id, item);
    itemsAdded++;
  }
  // Remove old weekly monster links from every item before adding native ones.
  for (const item of DB.items) {
    if (!Array.isArray(item.drops_from) || !item.drops_from.length) continue;
    item.drops_from = item.drops_from.filter((src) => !(src && src.id != null && weeklyMobIds.has(Number(src.id))));
    item.total_sources = item.drops_from.length;
  }
  const weeklySources = new Map();
  let monsterCount = 0;
  for (const day of days) {
    const drops = weeklyHallDrops(day).filter((drop) => drop && byId.item.has(Number(drop.item_id)));
    if (!drops.length) continue;
    const itemIds = drops.map((drop) => Number(drop.item_id));
    const rates = {};
    drops.forEach((drop) => { rates[String(Number(drop.item_id))] = drop.rate_pct; });
    for (const id of (dayMobs.get(day) || [])) {
      const mob = byId.monster.get(id);
      if (!mob) continue;
      mob.drops = itemIds.slice();
      mob.drop_rates = Object.assign({}, rates);
      mob.zero_loot = false;
      mob.drop_source = "native_weekly_cDropTable";
      mob.drop_index = day.drop_index != null ? day.drop_index : null;
      monsterCount++;
      drops.forEach((drop) => {
        const itemId = Number(drop.item_id);
        if (!weeklySources.has(itemId)) weeklySources.set(itemId, []);
        weeklySources.get(itemId).push({
          id: mob.id, name: mob.name || mob.name_en || "", level: mob.level, grade: mob.grade, rate: drop.rate_pct,
          source_type: "native_weekly_cDropTable",
        });
      });
    }
  }
  for (const [itemId, sources] of weeklySources.entries()) {
    const item = byId.item.get(itemId);
    if (!item) continue;
    if (!Array.isArray(item.drops_from)) item.drops_from = [];
    const seen = new Set(item.drops_from.map((src) => (src && src.id != null ? String(src.id) : "")));
    sources.forEach((src) => {
      if (seen.has(String(src.id))) return;
      item.drops_from.push(src);
      seen.add(String(src.id));
    });
    item.total_sources = item.drops_from.length;
  }
  return { monsters: monsterCount, itemsAdded, days: days.length };
}

/* Live cDropTable monster-drop overlay (data/monster_live_drops.json).
   Replaces the old historical-CSV drops for each monster that has a live drop
   pool (e.g. Elite Muertos El Scout: 17 drops instead of 4). Missing drop
   items are added to the item index, the monster -> item and item -> monster
   links are rebuilt, and the provenance is native cDropTable. */
function applyLiveMonsterDrops() {
  const data = LIVE_MONSTER_DROPS || {};
  const monsters = data.monsters || {};
  const dropItems = data.drop_items || {};
  const SOURCE_TYPE = "native_live_cDropTable";
  const mobIds = Object.keys(monsters).map(Number)
    .filter((id) => Number.isFinite(id) && byId.monster.has(id));
  if (!mobIds.length) return { monsters: 0, itemsAdded: 0, links: 0, farmRows: 0 };
  let itemsAdded = 0;
  for (const [idStr, meta] of Object.entries(dropItems)) {
    const id = Number(idStr);
    if (!Number.isFinite(id) || byId.item.has(id)) continue;
    const item = {
      id, name_en: meta.name_en || `Item ${id}`, name_ko: "", type: meta.type || "Etc",
      category: meta.category || "", rarity: meta.rarity || "Normal", stats: null,
      main_ability: {}, minor_abilities: [], secondary_options: [], enchant: {},
      set_index: null, set_key: null, set_bonuses: {}, set_note: "", refine: {}, exclusive: {},
      skills: [], stat_provenance: {}, drops_from: [], source_type: SOURCE_TYPE,
      source_verified: true, source_note: "Live cDropTable drop pool (data/monster_live_drops.json).",
      total_sources: 0, is_codex_piece: (meta.category || "") === "Monster Piece",
    };
    item.name = item.name_en;
    DB.items.push(item);
    byId.item.set(id, item);
    itemsAdded++;
  }
  const mobSet = new Set(mobIds);
  // Remove the old links of every overlaid monster from every item first.
  for (const item of DB.items) {
    if (!Array.isArray(item.drops_from) || !item.drops_from.length) continue;
    const before = item.drops_from.length;
    item.drops_from = item.drops_from.filter((src) => !(src && src.id != null && mobSet.has(Number(src.id))));
    if (item.drops_from.length !== before) item.total_sources = item.drops_from.length;
  }
  const links = new Map();
  let monsterCount = 0;
  let linkCount = 0;
  for (const mobId of mobIds) {
    const mob = byId.monster.get(mobId);
    const entry = monsters[String(mobId)] || {};
    const drops = Array.isArray(entry.drops) ? entry.drops : [];
    const itemIds = [];
    const rates = {};
    drops.forEach((drop) => {
      const itemId = Number(drop && drop.item_id);
      if (!Number.isFinite(itemId) || !byId.item.has(itemId) || rates[String(itemId)] != null) return;
      const rate = Number(drop.rate_pct);
      const rateVal = Number.isFinite(rate) ? rate : null;
      itemIds.push(itemId);
      rates[String(itemId)] = rateVal;
      if (!links.has(itemId)) links.set(itemId, []);
      links.get(itemId).push({
        id: mob.id, name: mob.name || mob.name_en || "", level: mob.level, grade: mob.grade,
        rate: rateVal, source_type: SOURCE_TYPE,
      });
      linkCount++;
    });
    if (!itemIds.length) continue;
    mob.drops = itemIds;
    mob.drop_rates = rates;
    mob.zero_loot = false;
    mob.drop_source = SOURCE_TYPE;
    mob.live_drop_source = entry.live_monster_id || null;
    const lookup = MONSTER_MAP_LOOKUP[mob.id];
    if (lookup) lookup.drops = itemIds.slice();
    monsterCount++;
  }
  for (const [itemId, sources] of links.entries()) {
    const item = byId.item.get(itemId);
    if (!item) continue;
    if (!Array.isArray(item.drops_from)) item.drops_from = [];
    const seen = new Set(item.drops_from.map((src) => (src && src.id != null ? String(src.id) : "")));
    sources.forEach((src) => {
      if (seen.has(String(src.id))) return;
      item.drops_from.push(src);
      seen.add(String(src.id));
    });
    item.total_sources = item.drops_from.length;
  }
  // Farm Finder rows (when loaded) keep the same live drop list and count.
  let farmRowsChanged = 0;
  const farmData = DB.farmFinder;
  if (farmData && Array.isArray(farmData.rows)) {
    farmData.rows.forEach((row) => {
      const mobId = Number(row && row.id);
      if (!mobSet.has(mobId)) return;
      const mob = byId.monster.get(mobId);
      if (!mob) return;
      row.drops = (mob.drops || []).map((itemId) => {
        const it = byId.item.get(itemId) || {};
        return {
          id: Number(itemId),
          name: it.name_en || it.name || `Item ${itemId}`,
          rarity: it.rarity || "Normal",
          rate: mob.drop_rates ? mob.drop_rates[String(itemId)] : null,
        };
      });
      row.drop_count = row.drops.length;
      farmRowsChanged++;
    });
  }
  return { monsters: monsterCount, itemsAdded, links: linkCount, farmRows: farmRowsChanged };
}

/* Native cDropTable-backed drop sources carry this provenance badge. */
function isNativeDropSource(sourceType) {
  return sourceType === "native_weekly_cDropTable" || sourceType === "native_rion_cDropTable" || sourceType === "native_live_cDropTable";
}

/* Apply the Rion Dungeon native audit overlay.
   - Replaces the Land of the Dead mislabel for map 5007 monsters with their K77
     native maps: Rion Dungeon, Corridor / Cursed Corridor / Rion Dungeon Hollow.
   - Replaces the stale old CSV drops for monsters 260065..260084 with the
     native cDropTable pools for Drop_Index 151, 152 and 153.
   - Adds/repairs native-only drop items and their reverse item -> monster links.
   - Filters the wrong Rion IDs out of the legacy Land of the Dead metadata and
     re-applies the native data to the Farm Finder rows. */
function rionAuditMapList() {
  return Object.values((RION_DUNGEON_AUDIT || {}).maps || {}).filter((m) => m && m.world_key);
}

function applyRionFarmFinderOverlay() {
  const data = DB.farmFinder;
  const maps = rionAuditMapList();
  if (!data || !Array.isArray(data.rows) || !maps.length) return 0;
  const dropItems = (RION_DUNGEON_AUDIT || {}).drop_items || {};
  const byMob = new Map();
  maps.forEach((mp) => {
    (mp.monsters || []).forEach((mon) => {
      const mid = Number(mon.monster_id);
      if (mid) byMob.set(mid, { map: mp, mon });
    });
  });
  let changed = 0;
  data.rows.forEach((row) => {
    const hit = byMob.get(Number(row.id));
    if (!hit) return;
    const mp = hit.map;
    const mon = hit.mon;
    const appMap = GEM_MAP_BY_WK.get(mp.world_key);
    row.maps = [{
      world_key: mp.world_key,
      map_name: mp.name_en || mp.world_key,
      app_map_id: appMap ? appMap.id : null,
      spawn_points: Number(mon.spawn_point_count) || 0,
      divisions: Array.isArray(mon.divisions) ? mon.divisions.slice() : [],
    }];
    row.map_note = "";
    const drops = (mp.drops || []).map((drop) => {
      const meta = dropItems[String(drop.item_id)] || {};
      return {
        id: Number(drop.item_id),
        name: meta.name_en || drop.name_en || `Item ${drop.item_id}`,
        rarity: meta.rarity || drop.rarity || "Normal",
        rate: drop.rate_pct,
      };
    });
    row.drops = drops;
    row.drop_count = drops.length;
    changed++;
  });
  data._rionAuditApplied = true;
  return changed;
}

function scrubRionLegacyWorldMeta(worldKey, rionMobIds) {
  if (!worldKey) return;
  const meta = MAP_META[worldKey];
  if (!meta) return;
  const strip = (list) => (Array.isArray(list) ? list : []).map(Number).filter((id) => !rionMobIds.has(id));
  ["monster_ids", "verified_monster_ids", "patch_inferred_monster_ids",
    "high_confidence_patch_monster_ids", "medium_low_patch_monster_ids",
    "patch_monster_ids", "base_monster_ids", "exact_verified_monster_ids"].forEach((key) => {
    if (Array.isArray(meta[key])) meta[key] = strip(meta[key]);
  });
  if (Array.isArray(meta.patch_zones)) {
    meta.patch_zones = meta.patch_zones.map((zone) => Object.assign({}, zone, {
      monster_ids: strip(zone.monster_ids),
      spawn_list_indices: [],
      party_indices: [],
    })).filter((zone) => (zone.monster_ids || []).length > 0);
  }
  if (Array.isArray(meta.patch_map_indices)) {
    meta.patch_map_indices = meta.patch_map_indices.filter((entry) => {
      const ids = (entry && entry.monster_ids ? entry.monster_ids : []).map(Number);
      return !(Number(entry && entry.map_index) === 5007 || (ids.length && ids.every((id) => rionMobIds.has(id))));
    });
  }
  if (String(meta.spawn_list_table || "").includes("5007")) meta.spawn_list_table = "";
  meta.monster_count = (meta.monster_ids || []).length;
  meta.patch_record_count = 0;
  meta.patch_unique_monsters = 0;
  const native = NATIVE_MAP_SPAWNS[worldKey] || null;
  if (native && Array.isArray(native.monsters)) {
    const nativeIds = native.monsters.map((nm) => Number(nm.monster_id)).filter((id) => Number.isFinite(id));
    meta.monster_ids = nativeIds;
    meta.monster_count = nativeIds.length;
    meta.verified_monster_ids = [];
    meta.patch_inferred_monster_ids = [];
    meta.patch_zones = [];
    meta.patch_map_indices = [];
    meta.patch_monster_ids = [];
    meta.merge_status = "native_roster";
    meta.source = "Native K77 map roster";
    WORLD_MONSTER_IDS[worldKey] = new Set(nativeIds);
  } else {
    WORLD_MONSTER_IDS[worldKey] = new Set((meta.monster_ids || []).map(Number));
  }
}

function applyRionDungeonAudit() {
  const audit = RION_DUNGEON_AUDIT || {};
  const maps = rionAuditMapList();
  if (!maps.length) return { maps: 0, monsters: 0, itemsAdded: 0 };
  const SOURCE_TYPE = "native_rion_cDropTable";
  const dropItems = audit.drop_items || {};
  let itemsAdded = 0;

  // Register the native Rion maps in DB.maps / NATIVE_MAP_SPAWNS so map pages,
  // search, clickable location rows and the Farm Finder all share one source.
  const rionMobIds = new Set();
  for (const map of maps) {
    const id = Number(map.map_index);
    const areaName = map.area_name_en || "Dungeon";
    const mapId = `map::${map.world_key}`;
    let appMap = GEM_MAP_BY_WK.get(map.world_key) || byId.map.get(mapId) || null;
    if (!appMap) {
      appMap = {
        id: mapId, name_en: map.name_en || map.world_key, name: map.name_en || map.world_key,
        name_ko: "", area_en: areaName, area: areaName, region: areaName,
        floor: null, description_en: null, image: null, map_image: null,
        world_key: map.world_key, map_string_key: map.title_key || "",
        monsters: [], verified_monsters: [], monster_count: (map.monsters || []).length,
        has_spawn_records: true, no_spawn_data: false,
      };
      DB.maps.push(appMap);
      byId.map.set(mapId, appMap);
      GEM_MAP_BY_WK.set(map.world_key, appMap);
    }
    const nativeMonsters = (map.monsters || []).map((mon) => ({
      monster_id: Number(mon.monster_id),
      name: mon.name || "",
      level: mon.level,
      grade: mon.grade || "Normal",
      native_grade: mon.grade || "Normal",
      spawn_point_count: Number(mon.spawn_point_count) || 0,
      divisions: Array.isArray(mon.divisions) ? mon.divisions : [],
      spawn_list_indices: Array.isArray(mon.spawn_list_indices) ? mon.spawn_list_indices : [],
      spawn_list_row_count: Number(mon.spawn_list_row_count) || 0,
      drop_count: Number(map.drop_count) || 0,
      drop_status: "has_recorded_drops",
      zero_loot: false,
      native_drop_index: map.drop_index,
      flags: [],
      visible_region_count: 0,
      land_check_available: false,
      spawn_points: [],
    }));
    const divisions = new Set();
    nativeMonsters.forEach((mon) => (mon.divisions || []).forEach((d) => divisions.add(Number(d))));
    const extra = {
      world_key: map.world_key,
      map_index: id,
      label: { display_name: map.name_en || "", variant: areaName },
      monsters: nativeMonsters,
      monster_count: nativeMonsters.length,
      spawn_point_rows: Number(map.spawn_point_rows_native) || 0,
      spawn_list_row_count: Number(map.spawn_list_row_count) || 0,
      spawn_point_references: Number(map.spawn_point_references) || 0,
      unused_spawn_points: 0,
      division_count: divisions.size,
      land_check_available: false,
      visible_region_count: 0,
      on_land_count: 0,
      off_land_count: 0,
      zone_art: { available: false },
      regions: [],
      notes: ["Native K77 roster overlay from the Rion Dungeon audit. No zone map image in local bundles, so spawn regions are listed as cards only."],
      roster_source: map.roster_source || "K77 native map roster",
      drop_index: map.drop_index,
    };
    NATIVE_MAP_SPAWNS[map.world_key] = extra;
    NATIVE_EXTRA_MAPS[map.world_key] = extra;
    MAP_META[map.world_key] = Object.assign({}, MAP_META[map.world_key] || {}, {
      world_key: map.world_key,
      map_name_en: map.name_en || "",
      display_name: map.name_en || "",
      area_name_en: areaName,
      classification: "combat_zone",
      map_index: id,
      monster_ids: nativeMonsters.map((mon) => mon.monster_id),
      monster_count: nativeMonsters.length,
      verified_monster_ids: [],
      patch_inferred_monster_ids: [],
      patch_zones: [],
      patch_map_indices: [],
      is_weekly_dungeon: false,
      hidden_test: false,
      source: "K77 native map roster (Rion Dungeon audit)",
    });
    MAP_CLASSIFICATION[map.world_key] = MAP_META[map.world_key];
    extra.monsters.forEach((mon) => { if (mon.monster_id) rionMobIds.add(mon.monster_id); });
  }
  for (const [idStr, meta] of Object.entries(dropItems)) {
    const id = Number(idStr);
    if (!Number.isFinite(id)) continue;
    let item = byId.item.get(id);
    if (!item) {
      item = {
        id, name_en: meta.name_en || `Item ${id}`, name_ko: "", type: meta.type || "Etc",
        category: meta.category || "", rarity: meta.rarity || "Normal", stats: null,
        main_ability: {}, minor_abilities: [], secondary_options: [], enchant: {},
        set_index: null, set_key: null, set_bonuses: {}, set_note: "", refine: {}, exclusive: {},
        skills: [], stat_provenance: {}, drops_from: [], source_type: SOURCE_TYPE,
        source_verified: true, source_note: "Rion Dungeon native cDropTable drop pool (Drop_Index 151/152/153).",
        total_sources: 0, is_codex_piece: (meta.category || "") === "Monster Piece",
      };
      item.name = item.name_en;
      DB.items.push(item);
      byId.item.set(id, item);
      itemsAdded++;
    } else if (meta.name_en && item.name_en !== meta.name_en) {
      item.name_en = meta.name_en;
      item.name = meta.name_en;
    }
  }

  // Drop the wrong Land of the Dead inferred location from the legacy lookup.
  const wrongWorldKeys = new Set();
  for (const conflict of audit.legacy_conflicts || []) {
    const wrongKey = conflict.legacy_world_key;
    if (wrongKey) wrongWorldKeys.add(wrongKey);
    const lookup = MONSTER_MAP_LOOKUP[Number(conflict.monster_id)];
    if (lookup && wrongKey && Array.isArray(lookup.inferred_locations)) {
      lookup.inferred_locations = lookup.inferred_locations.filter((loc) => !loc || loc.world_key !== wrongKey);
    }
  }
  for (const wrongKey of wrongWorldKeys) scrubRionLegacyWorldMeta(wrongKey, rionMobIds);

  // Remove old Rion monster links from every item before adding native ones.
  for (const item of DB.items) {
    if (!Array.isArray(item.drops_from) || !item.drops_from.length) continue;
    const before = item.drops_from.length;
    item.drops_from = item.drops_from.filter((src) => !(src && src.id != null && rionMobIds.has(Number(src.id))));
    if (item.drops_from.length !== before) item.total_sources = item.drops_from.length;
  }

  const rionSources = new Map();
  let monsterCount = 0;
  for (const map of maps) {
    const drops = (Array.isArray(map.drops) ? map.drops : []).filter((drop) => drop && byId.item.has(Number(drop.item_id)));
    if (!drops.length) continue;
    const itemIds = drops.map((drop) => Number(drop.item_id));
    const rates = {};
    drops.forEach((drop) => { rates[String(Number(drop.item_id))] = drop.rate_pct; });
    for (const mon of map.monsters || []) {
      const mid = Number(mon.monster_id);
      let mob = byId.monster.get(mid) || byId.monster.get(String(mid));
      if (!mob) continue;
      mob.drops = itemIds.slice();
      mob.drop_rates = Object.assign({}, rates);
      mob.zero_loot = false;
      mob.drop_source = SOURCE_TYPE;
      mob.drop_index = map.drop_index != null ? map.drop_index : null;
      mob.native_drop_index = map.drop_index != null ? map.drop_index : null;
      mob.native_spawn_world_key = map.world_key;
      const lookup = MONSTER_MAP_LOOKUP[mid];
      if (lookup) lookup.drops = itemIds.slice();
      monsterCount++;
      drops.forEach((drop) => {
        const itemId = Number(drop.item_id);
        if (!rionSources.has(itemId)) rionSources.set(itemId, []);
        rionSources.get(itemId).push({
          id: mob.id, name: mob.name || mob.name_en || "", level: mob.level, grade: mob.grade, rate: drop.rate_pct,
          source_type: SOURCE_TYPE,
        });
      });
    }
  }
  for (const [itemId, sources] of rionSources.entries()) {
    const item = byId.item.get(itemId);
    if (!item) continue;
    if (!Array.isArray(item.drops_from)) item.drops_from = [];
    const seen = new Set(item.drops_from.map((src) => (src && src.id != null ? String(src.id) : "")));
    sources.forEach((src) => {
      if (seen.has(String(src.id))) return;
      item.drops_from.push(src);
      seen.add(String(src.id));
    });
    item.total_sources = item.drops_from.length;
  }
  applyRionFarmFinderOverlay();
  if (typeof MONSTER_REGION_INFO !== "undefined" && MONSTER_REGION_INFO.clear) MONSTER_REGION_INFO.clear();
  return { maps: maps.length, monsters: monsterCount, itemsAdded };
}

/* Data-notes block for a weekly hall's native drop check. */
function weeklyDropAuditHtml(day) {
  const drops = weeklyHallDrops(day);
  if (!drops.length) return "";
  const summary = day.drop_summary || {};
  const native = NATIVE_MAP_SPAWNS[day.world_key] || null;
  const mobCount = native && Array.isArray(native.monsters) ? native.monsters.length : 0;
  const dropNames = weeklyHallDropNames(day);
  const rows = summary.rows != null ? summary.rows : day.drops.length;
  const unit = drops.length === 1 ? "drop" : "drops";
  return `<div class="map-weekly-drop-audit">
      <div class="k50-section-title">Weekly dungeon drop check</div>
      <div class="k50-section-sub">cMonsterBasicTable Drop_Index ${esc(day.drop_index)} → cDropTable · ${esc(rows)} rows · ${esc(drops.length)} hall ${unit} · ${esc(mobCount)} monsters on this map</div>
      <div class="map-weekly-drop-audit-body">Drops: ${esc(dropNames.join(", "))}. Only hall drops are shown. No equipment drops and no Magic Mineral Ore. The old CSV drop rows for these monsters are replaced by the native cDropTable pool.</div>
    </div>`;
}

function weeklyOpenHourUtc() {
  const hourRaw = WEEKLY_DUNGEONS.open_hour_utc;
  if (hourRaw != null && Number.isFinite(Number(hourRaw))) return Number(hourRaw);
  const summaryHour = WEEKLY_DUNGEONS.summary ? Number(WEEKLY_DUNGEONS.summary.open_hour_utc) : NaN;
  return Number.isFinite(summaryHour) ? summaryHour : 4;
}

/* Game day for the weekly dungeon. The game day changes at open_hour_utc
   (04:00 UTC in the native descriptions), so subtract those hours from UTC
   time and take the weekday. */
function weeklyDungeonClock(now) {
  const date = now instanceof Date ? now : new Date();
  const hour = weeklyOpenHourUtc();
  const shifted = new Date(date.getTime() - hour * 3600000);
  const dayIndex = (shifted.getUTCDay() + 6) % 7;
  const days = Array.isArray(WEEKLY_DUNGEONS.days) ? WEEKLY_DUNGEONS.days : [];
  const today = days.find((d) => d && Number(d.day_index) === dayIndex + 1) || null;
  const next = new Date(Date.UTC(date.getUTCFullYear(), date.getUTCMonth(), date.getUTCDate(), hour, 0, 0, 0));
  if (next.getTime() <= date.getTime()) next.setUTCDate(next.getUTCDate() + 1);
  return {
    dayIndex,
    dayKey: WEEKLY_DAY_KEYS[dayIndex],
    dayName: (today && today.day_name) || WEEKLY_DAY_NAMES[dayIndex],
    today,
    msUntilChange: next.getTime() - date.getTime(),
    resetAt: next.getTime(),
  };
}

function weeklyDurationText(ms) {
  const totalMin = Math.max(0, Math.floor(ms / 60000));
  const d = Math.floor(totalMin / 1440);
  const h = Math.floor((totalMin % 1440) / 60);
  const m = totalMin % 60;
  if (d > 0) return `${d}d ${h}h`;
  if (h > 0) return `${h}h ${m}m`;
  return `${m}m`;
}

function weeklyHeroChipHtml(hero) {
  if (!hero || !hero.id || !hero.name) return "";
  const known = (DB.characters || []).find((c) => c && (String(c.id) === String(hero.id) || String(c.code) === String(hero.id)));
  const icon = known && known.icon
    ? `<img src="${esc(known.icon)}" alt="" loading="lazy" onerror="this.style.display='none'">`
    : "";
  return `<button type="button" class="map-weekly-hero" data-act="character" data-id="${esc(hero.id)}" title="Open ${esc(hero.name)} hero details">${icon}<span>${esc(hero.name)}</span></button>`;
}

/* Reset time in the viewer's local time plus the native 04:00 UTC time.
   In winter (EST, UTC-5) 04:00 UTC is 11:00 PM EST; in summer (EDT) it is 12:00 AM EDT. */
function weeklyResetTimeText(clock) {
  const hour = weeklyOpenHourUtc();
  const utc = `${String(hour).padStart(2, "0")}:00 UTC`;
  const at = new Date(clock && clock.resetAt != null ? clock.resetAt : Date.now());
  let local = "";
  try {
    if (typeof Intl !== "undefined" && Intl.DateTimeFormat) {
      local = new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit", timeZoneName: "short" }).format(at);
    }
  } catch (e) { local = ""; }
  local = String(local || "").replace(/\s+/g, " ").trim();
  return local && local !== utc ? `${local} (${utc})` : utc;
}

function weeklyDungeonHtml(worldKey, now) {
  const days = Array.isArray(WEEKLY_DUNGEONS.days) ? WEEKLY_DUNGEONS.days : [];
  const current = weeklyDungeonForWorld(worldKey);
  if (!days.length || !current) return "";
  const clock = weeklyDungeonClock(now);
  const resetText = weeklyResetTimeText(clock);
  const nextDayIndex = (clock.dayIndex + 1) % 7;
  const nextDay = days.find((d) => d && Number(d.day_index) === nextDayIndex + 1) || null;
  const nextDayName = nextDay ? nextDay.day_name : WEEKLY_DAY_NAMES[nextDayIndex];
  const summary = WEEKLY_DUNGEONS.summary || {};
  const ruleBits = [];
  if (summary.family_level != null) ruleBits.push(`Family Lv ${Number(summary.family_level).toLocaleString("en-US")}`);
  if (summary.encourage_power != null) ruleBits.push(`Recommended Battle Power ${Number(summary.encourage_power).toLocaleString("en-US")}`);
  if (summary.free_minutes_per_week != null) ruleBits.push(`${Number(summary.free_minutes_per_week).toLocaleString("en-US")} min free each week`);
  if (summary.max_reserve_hours != null) ruleBits.push(`up to ${summary.max_reserve_hours} h reserve`);
  let todayHtml = "";
  if (clock.today) {
    const todayDest = GEM_MAP_BY_WK.get(clock.today.world_key);
    const label = `${clock.today.dungeon_label} · ${clock.today.hall_name}`;
    todayHtml = todayDest
      ? `<button type="button" class="map-weekly-open map-weekly-open--today" data-act="map-exit" data-id="${esc(todayDest.id)}" title="Open the ${esc(clock.today.hall_name)} map">${esc(label)} <span aria-hidden="true">→</span></button>`
      : `<span class="map-weekly-now-hall">${esc(label)}</span>`;
  }
  // Only the selected map's hall is shown here. Its weekday, open day, drop pool
  // and allowed heroes stay in one card. The today banner still links to the
  // current Hero Trials hall so the daily shortcut stays on every weekly map.
  const isToday = clock.dayIndex + 1 === Number(current.day_index);
  const badges = [
    isToday ? '<span class="badge map-weekly-badge map-weekly-badge--today">Today · open now</span>' : "",
    '<span class="badge map-weekly-badge map-weekly-badge--current">This map</span>',
  ].join("");
  const heroes = (Array.isArray(current.heroes) ? current.heroes : []).map(weeklyHeroChipHtml).join("");
  const heroCount = Array.isArray(current.heroes) ? current.heroes.length : 0;
  const dropText = weeklyDropPoolText(current);
  const dayCard = `<li class="map-weekly-day${isToday ? " is-today" : ""} is-current" data-weekly-day="${esc(current.day_key || "")}">
      <div class="map-weekly-day-head">
        <div class="map-weekly-day-title"><span class="map-weekly-day-name">${esc(current.day_name || "")}</span>${badges}</div>
        <span class="map-weekly-hall">${esc(current.hall_name || "")}</span>
      </div>
      <div class="map-weekly-day-sub">${esc(current.dungeon_label || "")} · ${esc(current.map_name || "")} · Open only on ${esc(current.day_name || "")}</div>
      <p class="map-weekly-day-desc">${esc(current.description || "")}</p>
      ${dropText ? `<div class="map-weekly-day-drops"><span>Drop pool:</span> ${esc(dropText)}</div>` : ""}
      <div class="map-weekly-heroes"><span class="map-weekly-heroes-label">Allowed heroes (${heroCount})</span>${heroes}</div>
    </li>`;
  return `<details class="k50-collapsible-section map-weekly-section" id="map-weekly-section" data-weekly-clock-day="${esc(clock.dayKey)}" open>
      <summary class="k50-section-head">
        <span class="k50-section-title">Hero Trials weekly dungeon · ${esc(current.day_name || "")}</span>
        <span class="k50-section-sub">Open only on ${esc(current.day_name || "")} · day changes at ${esc(resetText)}</span>
      </summary>
      <div class="map-weekly-body">
        <div class="map-weekly-now" role="status">
          <span class="map-weekly-now-label">Today in game</span>
          <strong class="map-weekly-now-day">${esc(clock.dayName)}</strong>
          ${todayHtml}
          <span class="map-weekly-now-when" data-weekly-next-day="${esc(nextDayName)}" data-weekly-next-at="${esc(resetText)}" data-until="${clock.resetAt}">Game day changes to ${esc(nextDayName)} at ${esc(resetText)} · in ${weeklyDurationText(clock.msUntilChange)}</span>
        </div>
        ${ruleBits.length ? `<div class="map-weekly-rules">${ruleBits.map((b) => `<span class="map-weekly-rule">${esc(b)}</span>`).join("")}</div>` : ""}
        <ol class="map-weekly-days">${dayCard}</ol>
        <div class="map-weekly-source">Open days, requirements and heroes come from cMapLimitTable, cMapLimitKeyTable and cCharLimitTable. Drop pools come from cDropTable for each hall's drop index (= map index); the old CSV equipment and Magic Mineral Ore rows are not in the current table. This panel shows only this map's hall, open day and allowed heroes. Use the today link above to open today's hall.</div>
      </div>
    </details>`;
}

/* Refresh the weekly dungeon banner, day highlight and Maps card badges when
   the UTC game day changes (04:00 UTC) or the countdown ticks down. */
function refreshWeeklyTodayDom(clock) {
  if (typeof document.querySelectorAll !== "function") return;
  const badges = Array.from(document.querySelectorAll(".map-weekly-day-badge[data-weekly-day]"));
  badges.forEach((badge) => {
    const isToday = badge.getAttribute("data-weekly-day") === clock.dayKey;
    const name = badge.getAttribute("data-weekly-day-name") || "";
    if (badge.classList && typeof badge.classList.toggle === "function") badge.classList.toggle("is-today", isToday);
    badge.textContent = name + (isToday ? " · Today" : "");
    if (badge.setAttribute) badge.setAttribute("title", isToday ? "Today's weekly dungeon" : `Weekly dungeon open on ${name}`);
  });
  const cards = Array.from(document.querySelectorAll(".map-card[data-weekly-card]"));
  cards.forEach((card) => {
    const isToday = card.getAttribute("data-weekly-card") === clock.dayKey;
    if (card.classList && typeof card.classList.toggle === "function") card.classList.toggle("map-weekly-today", isToday);
  });
}

function weeklyTick() {
  const clock = weeklyDungeonClock();
  const sec = document.getElementById("map-weekly-section");
  if (sec && sec.getAttribute("data-weekly-clock-day") !== clock.dayKey) {
    const panel = document.getElementById("modal-panel");
    const map = currentMapId ? byId.map.get(currentMapId) : null;
    const html = map ? weeklyDungeonHtml(map.world_key, new Date()) : "";
    if (html) {
      const top = panel && typeof panel.scrollTop === "number" ? panel.scrollTop : 0;
      sec.outerHTML = html;
      if (panel && typeof panel.scrollTop === "number") panel.scrollTop = top;
    }
  }
  const countdowns = typeof document.querySelectorAll === "function"
    ? Array.from(document.querySelectorAll(".map-weekly-now-when[data-until]"))
    : [];
  countdowns.forEach((el) => {
    const until = Number(el.getAttribute("data-until"));
    if (!Number.isFinite(until)) return;
    const nextDay = el.getAttribute("data-weekly-next-day") || "";
    const nextAt = el.getAttribute("data-weekly-next-at") || "";
    el.textContent = `Game day changes to ${nextDay} at ${nextAt} · in ${weeklyDurationText(until - Date.now())}`;
  });
  if (clock.dayKey !== weeklyShownDayKey) {
    weeklyShownDayKey = clock.dayKey;
    refreshWeeklyTodayDom(clock);
  }
}

function startWeeklyClock() {
  if (typeof setInterval !== "function") return;
  weeklyShownDayKey = weeklyDungeonClock().dayKey;
  if (weeklyClockTimer) clearInterval(weeklyClockTimer);
  weeklyClockTimer = setInterval(weeklyTick, 30000);
  weeklyTick();
}

function openMapExit(id) {
  const dest = byId.map.get(id);
  if (!dest) return;
  openMap(id, "exit");
}

function mapGoBack() {
  while (mapTrail.length) {
    const prev = mapTrail.pop();
    if (byId.map.get(prev)) { openMap(prev, "back"); return; }
  }
}

function openMap(id, nav) {
  const map = byId.map.get(id); if (!map) return;
  if (nav === "exit") {
    if (currentMapId && currentMapId !== id) mapTrail.push(currentMapId);
  } else if (nav !== "back") {
    mapTrail = [];
  }
  currentMapId = id;
  const s = mapStats(map);
  const worldKey = s.worldKey;
  const weeklyDay = s.weekly ? weeklyDungeonForWorld(worldKey) : null;
  const k68 = K68_BY_WORLD_KEY[worldKey] || null;
  const native = NATIVE_MAP_SPAWNS[worldKey] || null;
  const spawnPoints = (k68 && k68.spawns) || [];
  const name = mapDisplayName(map);
  const fieldBossTag = mapFieldBossTagHtml(map);
  const pvpBadge = mapPvpTagBadge(map);
  const region = weeklyDay ? "Hero Trials" : (map.region || map.area || map.area_en || "");
  const subRegion = weeklyDay && weeklyDay.hall_name ? `${region} · ${weeklyDay.hall_name}` : region;
  const floor = !weeklyDay && map.floor ? ` · ${esc(map.floor)}` : "";
  const artSrc = mapArtSrc(map);
  const overlay = buildNativeSpawnOverlay(worldKey, map.id);
  const locMarkers = artSrc && ZONE_ART[s.worldKey]
    ? mapMarkerOverlayHtml(worldKey, map.id)
    : { html: "", count: 0, exitCount: 0, waypointCount: 0, bossCount: 0, movedCount: 0 };
  const previewArt = artSrc
    ? `<div class="map-artbox map-artbox--detail${ZONE_ART[s.worldKey] ? " map-artbox--zone" : ""}"><img class="map-artimg" src="${artSrc}" alt="${esc(name)}" onerror="mapArtError(this)"><div class="map-spawn-overlay" id="map-spawn-overlay" data-world-key="${esc(worldKey)}">${overlay.html}${locMarkers.html}</div></div>`
    : `<div class="map-artbox map-artbox--detail map-artbox--empty"><span class="map-art-placeholder">Map preview unavailable${native ? " · no zone map image in local bundles" : (map.image ? ` · art: ${esc(map.image)}` : "")}</span><div class="map-spawn-overlay" id="map-spawn-overlay" data-world-key="${esc(worldKey)}">${overlay.html}</div></div>`;
  let markerNote;
  if (native) {
    const hasNativeArt = !!(native.zone_art && native.zone_art.available);
    const base = hasNativeArt
      ? `Native spawn regions from PatchTable K77: ${native.monster_count} monsters, ${native.spawn_point_rows} spawn point rows, ${native.spawn_point_references} monster-point links, ${native.division_count} divisions. Positions use the client minimap formula and are clipped to the zone-art land mask.`
      : `Native K77 spawn table: ${native.monster_count} monsters, ${native.spawn_point_rows} spawn point rows, ${native.spawn_point_references} monster-point links, ${native.division_count} divisions. No zone map image exists in local bundles, so spawn regions cannot be drawn.`;
    const notes = (native.notes || []).filter((n) => !(hasNativeArt && /^No zone map image/.test(n)));
    markerNote = `<div class="map-spawn-note">${esc(base)}${notes.length ? `<br>${notes.map(esc).join("<br>")}` : ""}</div>`;
  } else if (s.hasIds) {
    markerNote = '<div class="map-spawn-note">No native K77 spawn table row matches this map. Legacy app roster metadata is shown; no native spawn regions are drawn.</div>';
  } else {
    markerNote = '<div class="map-spawn-note">No native K77 spawn table row is linked to this map, so no spawn regions are drawn.</div>';
  }
  const waypointCardHtml = locMarkers.waypointCount
    ? '<div class="map-waypoint-card" id="map-waypoint-card" role="status" aria-live="polite" hidden></div>'
    : "";
  const previewPanel = `<aside class="map-preview-panel">
    <div class="map-stage">${previewArt}</div>
    <div class="map-region-monsters" id="map-region-monsters" role="region" aria-label="Monsters in this area" aria-live="polite" hidden></div>
    ${mapMarkerLegendHtml(locMarkers)}
    ${waypointCardHtml}
    <div class="map-marker-head"><span class="k50-section-title">Spawn regions</span><span id="map-highlight-status">All monsters</span></div>
    <div class="map-spawn-legend" id="map-spawn-legend"><span class="legend-swatch legend-swatch--normal"></span> Spawn region <span class="map-spawn-legend-normal"><span class="legend-swatch legend-swatch--highlight"></span> Highlighted</span><span class="map-spawn-legend-boss"><img src="${FIELD_BOSS_MARKER_SRC}" alt="" width="60" height="60" aria-hidden="true"> Field boss icon highlighted</span> <button type="button" id="map-clear-highlight" class="btn sm map-clear-highlight" data-act="clear-map-highlight" hidden>Clear highlight</button></div>
  </aside>`;

  // ---- Build data (read-only, no mutation of source files) ----
  const roster = buildMapMonsterRoster(worldKey);
  const itemGrid = buildMapItemGrid(worldKey);
  const lvRange = mapLevelRange(worldKey);
  const verifiedCount = roster.filter((e) => e.evidence === EVIDENCE_LABEL.RAW_SPAWN_VERIFIED || e.evidence === EVIDENCE_LABEL.SCREENSHOT_VERIFIED || e.evidence === EVIDENCE_LABEL.MAP_IDENTITY_VERIFIED).length;
  const inferredCount = roster.filter((e) => e.evidence === EVIDENCE_LABEL.PATCH_INFERRED).length;
  const unresolvedCount = roster.filter((e) => e.evidence === EVIDENCE_LABEL.UNRESOLVED).length;
  const withLootCount = roster.filter((e) => e.hasLoot).length;
  const zeroLootCount = roster.filter((e) => e.zeroLoot).length;

  // ---- Monster cards: native spawn regions highlight + expandable drop details ----
  // Only the first MAP_LIST_PREVIEW cards show by default; "Show all" reveals the rest.
  const mapBossIds = new Set(mapFieldBossEntries(map).map(({ boss }) => String(boss.id)));
  const monsterCards = roster.map((entry, index) => {
    const m = entry.monster;
    const nm = entry.native || null;
    const isMapFieldBoss = mapBossIds.has(String(m.id));
    const drops = m.drops || [];
    const zeroLoot = m.zero_loot === true;
    const hasLoot = drops.length > 0 && !zeroLoot;
    const isUnidentified = !!(nm && nm.drop_status === "unidentified_no_monster_definition");
    const spawnCount = nm ? nm.spawn_point_count : k68SpawnRecordsForMonster(k68, m).length;
    const visibleRegions = nm ? (nm.visible_region_count || 0) : spawnCount;
    const hasNativeArt = !!(nm && nm.land_check_available);
    const rateBadge = isUnidentified
      ? '<span class="badge loot-data-unavailable" title="No monster identity in gem_loot_finder / gem_entities; drops cannot be resolved">unidentified spawn</span>'
      : (zeroLoot
        ? '<span class="badge loot-confirmed-empty" title="No drops recorded in the local full drop CSV for this monster ID — not proof that it drops nothing">no recorded drops</span>'
        : (drops.length === 0
          ? '<span class="badge loot-data-unavailable" title="Loot data not yet available">loot n/a</span>'
          : `<span class="badge">${drops.length} drop${drops.length === 1 ? "" : "s"}</span>`));
    // Inline expandable drop details (collapsed by default)
    let dropDetails = "";
    const detailIdHtml = `<div class="k50-detail-id">Monster ID ${m.id}</div>`;
    if (hasLoot) {
      const dropRows = drops.map((itemId) => {
        const it = byId.item.get(itemId);
        if (!it) return "";
        const rv = (m.drop_rates || {})[String(itemId)];
        return `<div class="k50-drop-row" data-act="item" data-id="${itemId}" style="cursor:pointer">
          <div class="k50-drop-thumb">${iconInner("item", itemId, false)}</div>
          <div class="k50-drop-info">
            <div class="k50-drop-name">${esc(it.name)}</div>
            <div class="k50-drop-meta">${esc(it.type)} · ${esc(it.category)} · ID ${it.id}</div>
          </div>
          <span class="badge rarity ${esc(it.rarity)}">${esc(it.rarity)}</span>
          ${dropRateBadgeHtml(rv, isNativeDropSource(m.drop_source))}
        </div>`;
      }).join("");
      dropDetails = `
        <div class="k50-monster-detail-panel" id="k50-monster-detail-${m.id}" hidden>
          <div class="k50-section-title">Drops (${drops.length})</div>
          ${detailIdHtml}
          <div class="k50-drop-list">${dropRows}</div>
        </div>`;
    } else if (isUnidentified) {
      dropDetails = `
        <div class="k50-monster-detail-panel" id="k50-monster-detail-${m.id}" hidden>
          <div class="k50-section-title">Drops</div>
          ${detailIdHtml}
          <div class="k50-map-empty">This native spawn row has no monster identity or drop table entry in local data; drops cannot be resolved.</div>
        </div>`;
    } else if (zeroLoot) {
      const rawCsvRows = nm ? Number(nm.raw_csv_rows || 0) : 0;
      const rawPieceRows = nm ? Number(nm.raw_csv_monster_piece_rows || 0) : 0;
      let nativeDropNote = "";
      if (nm && nm.drop_status === "no_recorded_drops_native_drop_index_0") {
        nativeDropNote = rawCsvRows > 0
          ? ` No usable direct drop rows remain after codex-piece filtering: GEM_monster_drops_full.csv has ${rawCsvRows} raw rows under m${m.id} (${rawPieceRows} Monster Piece rows) that are removed because the piece names do not match this monster. The native cMonsterBasicTable record has Drop_Index 0 (no direct drop-table link), so direct drop data cannot be recovered from the drop table.`
          : " No drop rows exist for this monster ID in the local full drop CSV. The native cMonsterBasicTable record has Drop_Index 0 (no direct drop-table link), so direct drop data cannot be recovered from the drop table.";
      } else if (nm && nm.drop_status === "no_recorded_drops_native_record_present") {
        nativeDropNote = rawCsvRows > 0
          ? ` No usable direct drop rows remain after codex-piece filtering: GEM_monster_drops_full.csv has ${rawCsvRows} raw rows under m${m.id} (${rawPieceRows} Monster Piece rows) that are removed because the piece names do not match this monster. The native record has Drop_Index ${nm.native_drop_index} (custom group ${nm.native_custom_group_drop}); level-drop/custom-group resolution is not decoded by this pass.`
          : ` No usable direct drop rows exist in the local full CSV, although the native record has a non-zero Drop_Index (${nm.native_drop_index}); level-drop/custom-group resolution is not decoded by this pass.`;
      }
      const emptyText = nativeDropNote
        ? esc(nativeDropNote.trim())
        : "No drops recorded in the local full drop CSV for this monster ID. This is not proof that the monster drops nothing.";
      dropDetails = `
        <div class="k50-monster-detail-panel" id="k50-monster-detail-${m.id}" hidden>
          <div class="k50-section-title">Drops</div>
          ${detailIdHtml}
          <div class="k50-map-empty">${emptyText}</div>
        </div>`;
    } else {
      dropDetails = `
        <div class="k50-monster-detail-panel" id="k50-monster-detail-${m.id}" hidden>
          <div class="k50-section-title">Drops</div>
          ${detailIdHtml}
          <div class="k50-map-empty">Loot data not yet available — not confirmed empty.</div>
        </div>`;
    }
    const nativeBadges = nm ? [
      (nm.flags || []).includes("field_boss") ? '<span class="badge map-field-boss" title="Field boss / chief (single native spawn point)">Field boss</span>' : "",
      (nm.flags || []).includes("quest_target") ? '<span class="badge map-quest-target" title="Scout quest target: normal field absence fits a quest-only target">Quest target</span>' : "",
      (nm.flags || []).includes("single_point_special") && !(nm.flags || []).includes("field_boss") && !(nm.flags || []).includes("quest_target") ? '<span class="badge map-single-spawn" title="Single spawn point in the native spawn table (rare / unique / special)">Single-point rare</span>' : "",
      (nm.flags || []).includes("field_check_conflict") ? '<span class="badge map-conflict" title="Native table has 1 spawn point, but the user field check did not observe this monster">Field-check conflict</span>' : "",
      ((nm.flags || []).includes("quest_target") || (nm.flags || []).includes("field_check_conflict")) && nm.native_grade && m.grade && monsterGradeLabel(m.grade) !== monsterGradeLabel(nm.native_grade) ? `<span class="badge" title="Dataset grade ${esc(monsterGradeLabel(m.grade))} vs native cMonsterBasicTable rank ${esc(nm.native_grade)}">Native rank: ${esc(nm.native_grade)}</span>` : "",
    ].join("") : "";
    let actionHtml;
    if (nm) {
      const ptWord = spawnCount === 1 ? "point" : "points";
      const highlightIcon = isMapFieldBoss
        ? `<img class="map-highlight-btn-icon" src="${FIELD_BOSS_MARKER_SRC}" alt="" width="60" height="60" aria-hidden="true">`
        : "◎";
      const highlightCls = `btn sm map-highlight-btn${isMapFieldBoss ? " map-highlight-btn--fieldboss" : ""}`;
      if (!hasNativeArt) {
        actionHtml = `<span class="map-no-spawn-note">No zone map image — region highlight unavailable (${spawnCount} native ${ptWord})</span>`;
      } else if (visibleRegions > 0) {
        const offNote = nm.off_land_points > 0 ? `<span class="map-off-land-note">${nm.off_land_points} of ${spawnCount} spawn ${ptWord} outside map art</span>` : "";
        const regionTitle = `Highlight ${visibleRegions} map region${visibleRegions === 1 ? "" : "s"} drawn from ${spawnCount} native ${ptWord}`;
        actionHtml = `<button type="button" class="${highlightCls}" data-act="highlight-map-monster" data-id="${m.id}" title="${regionTitle}">${highlightIcon} Highlight on map (${visibleRegions} region${visibleRegions === 1 ? "" : "s"})</button>${offNote}`;
      } else if (isMapFieldBoss) {
        const offNote = nm.off_land_points > 0 ? `<span class="map-off-land-note">${nm.off_land_points} of ${spawnCount} spawn ${ptWord} outside map art</span>` : "";
        actionHtml = `<button type="button" class="${highlightCls}" data-act="highlight-map-monster" data-id="${m.id}" title="Highlight the Field boss monster icon on the map">${highlightIcon} Highlight on map</button>${offNote}`;
      } else {
        actionHtml = `<span class="map-no-spawn-note">Native spawn ${ptWord} project outside visible map art — no region on map</span>`;
      }
    } else if (spawnCount) {
      actionHtml = `<button type="button" class="btn sm map-highlight-btn" data-act="highlight-map-monster" data-id="${m.id}">◎ Highlight on map (${spawnCount})</button>`;
    } else {
      actionHtml = '<span class="map-no-spawn-note">No spawn points</span>';
    }
    const shortNote = nm && nm.short_note ? `<div class="map-monster-audit-note">${esc(nm.short_note)}</div>` : "";
    const extraCls = index >= MAP_LIST_PREVIEW ? " map-list-extra" : "";
    const extraHidden = index >= MAP_LIST_PREVIEW ? " hidden" : "";
    const statsButton = `<button type="button" class="btn sm map-stats-btn" data-act="monster" data-id="${m.id}" title="Open ${esc(m.name)} stats and details" aria-label="Open stats for ${esc(m.name)}">Monster stats</button>`;
    return `<div class="k50-monster-card map-roster-card g-${monsterGradeKey(m.grade)}${isMapFieldBoss ? " map-roster-card--fieldboss" : ""}${extraCls}" data-monster-id="${m.id}"${extraHidden}>
      <button type="button" class="k50-monster-toggle" data-act="toggle-k50-monster" data-id="${m.id}" aria-expanded="false" aria-controls="k50-monster-detail-${m.id}" style="width:100%;border:none;background:inherit;padding:0;text-align:left;cursor:pointer;display:flex;align-items:center;gap:8px">
        <div class="k50-monster-thumb">${iconInner("monster", m.id, false)}</div>
        <div class="k50-monster-info" style="flex:1;min-width:0">
          <div class="k50-monster-name">${esc(m.name)}</div>
          <div class="k50-monster-meta"><span>Lv ${esc(m.level ?? "—")}</span>${monsterGradeTagHtml(m.grade)}</div>
          <div class="map-roster-badges">${evidenceBadgeHtml(entry.evidence)}${spawnCount ? `<span class="badge map-spawn-count">${spawnCount} spawn point${spawnCount === 1 ? "" : "s"}</span>` : ""}${nativeBadges}${rateBadge}${isUnreleasedMonster(m) ? '<span class="badge unreleased" style="font-size:10px">Future Update</span>' : ""}</div>
        </div>
        <span class="k50-disclosure" aria-hidden="true">▸</span>
      </button>
      <div class="map-roster-actions">${statsButton}${actionHtml}</div>
      ${shortNote}
      ${dropDetails}
    </div>`;
  }).join("");

  // ---- Item tiles: compact, each expandable to show inline drop sources ----
  const itemTiles = itemGrid.map((entry, index) => {
    const it = entry.item;
    const rateSummary = k50ItemRateSummary(entry.sources);
    const sourceCount = rateSummary.sourceCount;
    const isExtra = index >= MAP_LIST_PREVIEW;
    const itemSearch = [it.name, it.type, mapItemMetaText(it), mapItemTypeLabel(it.type), it.category, it.rarity, it.id].filter(Boolean).join(" ").toLowerCase();
    // Inline expandable drop sources (collapsed by default)
    const sourceRows = entry.sources.map((src) => {
      const m = src.monster;
      const p = src.rate != null ? fmtPct(src.rate) : null;
      return `<div class="k50-drop-row" data-act="monster" data-id="${m.id}" style="cursor:pointer">
        <div class="k50-drop-thumb">${iconInner("monster", m.id, false)}</div>
        <div class="k50-drop-info">
          <div class="k50-drop-name">${esc(m.name)}</div>
          <div class="k50-drop-meta"><span>Lv ${esc(m.level)}</span>${monsterGradeTagHtml(m.grade)}<span>ID ${m.id}</span></div>
        </div>
        <span class="badge ${provenanceBadgeClass(src.provenance)}" title="${src.provenance}">${src.display}</span>
      </div>`;
    }).join("");
    return `<div class="k50-item-tile${isExtra ? " map-list-extra" : ""}" data-item-index="${index}" data-item-type="${esc(it.type || "Other")}" data-item-search="${esc(itemSearch)}"${isExtra ? " hidden" : ""}>
      <button type="button" class="k50-item-toggle" data-act="toggle-k50-item" data-id="${it.id}" aria-expanded="false" aria-controls="k50-item-detail-${it.id}" style="width:100%;border:none;background:inherit;padding:0;text-align:left;cursor:pointer;display:flex;align-items:center;gap:8px">
        <div class="k50-item-thumb">${iconInner("item", it.id, false)}</div>
        <div class="k50-item-info" style="flex:1;min-width:0">
          <div class="k50-item-name">${esc(it.name)}</div>
          <div class="k50-item-meta">${esc(mapItemMetaText(it))}</div>
          <div class="k50-item-badges">
            <span class="badge rarity ${esc(it.rarity)}">${esc(it.rarity)}</span>
            <span class="badge">${sourceCount} source${sourceCount === 1 ? "" : "s"}</span>
            <span class="badge ${rateSummary.cls}" title="${esc(rateSummary.title)}">${esc(rateSummary.text)}</span>
          </div>
        </div>
        <span class="k50-disclosure" aria-hidden="true">▸</span>
      </button>
      <div class="k50-item-detail-panel" id="k50-item-detail-${it.id}" hidden>
        <div class="k50-section-title">Drop sources (${sourceCount})</div>
        <div class="k50-detail-id">Item ID ${it.id}</div>
        <div class="k50-drop-list">${sourceRows}</div>
      </div>
    </div>`;
  }).join("");

  // ---- Item search and type chips (shown when the map has more items than the preview) ----
  const itemTypeCounts = new Map();
  itemGrid.forEach((entry) => {
    const type = (entry.item && entry.item.type) || "Other";
    itemTypeCounts.set(type, (itemTypeCounts.get(type) || 0) + 1);
  });
  const itemTypes = [...itemTypeCounts.entries()].sort((a, b) => mapItemTypeRank(a[0]) - mapItemTypeRank(b[0]) || b[1] - a[1] || a[0].localeCompare(b[0]));
  const itemToolsHtml = itemGrid.length > MAP_LIST_PREVIEW
    ? `<div class="map-item-tools">
        <input type="search" id="map-item-search" class="input map-item-search" data-act="map-item-search" placeholder="Search items on this map" aria-label="Search items on this map" aria-controls="map-item-grid" autocomplete="off" enterkeyhint="search" />
        <div class="map-item-chips" id="map-item-chips" role="group" aria-label="Item types">
          <button type="button" class="map-chip is-active" data-act="map-item-type" data-type="all" aria-controls="map-item-grid" aria-pressed="true">All (${itemGrid.length})</button>
          ${itemTypes.map(([type, count]) => `<button type="button" class="map-chip" data-act="map-item-type" data-type="${esc(type)}" aria-controls="map-item-grid" aria-pressed="false">${esc(mapItemTypeLabel(type))} (${count})</button>`).join("")}
        </div>
        <div class="map-item-result" id="map-item-result" role="status" aria-live="polite" aria-atomic="true"></div>
      </div>`
    : "";

  // ---- Data coverage (summary counts live in the map summary panel) ----
  const coverageHtml = native
    ? `
    <div class="k50-coverage" aria-label="Data coverage">
      <div class="k50-coverage-stat"><div class="k50-coverage-value">${withLootCount}</div><div class="k50-coverage-label">with loot data</div></div>
      <div class="k50-coverage-stat"><div class="k50-coverage-value">${native.land_check_available ? native.off_land_count : "—"}</div><div class="k50-coverage-label">${native.land_check_available ? "points off map art" : "no map art"}</div></div>
    </div>`
    : `
    <div class="k50-coverage" aria-label="Data coverage">
      <div class="k50-coverage-stat"><div class="k50-coverage-value">${withLootCount}</div><div class="k50-coverage-label">with loot data</div></div>
      <div class="k50-coverage-stat"><div class="k50-coverage-value">${verifiedCount}</div><div class="k50-coverage-label">verified spawns</div></div>
      <div class="k50-coverage-stat"><div class="k50-coverage-value">${inferredCount}</div><div class="k50-coverage-label">inferred spawns</div></div>
    </div>`;

  const variant = mapVariantLabel(map);
  const hidden = isHiddenTestMap(map);

  // ---- Native K77 per-monster spawn audit table (PatchTable spawn lists + points) ----
  let nativeAuditHtml = "";
  if (native) {
    const flagLabel = {
      single_point_special: "single-point rare",
      field_boss: "field boss",
      quest_target: "quest target",
      field_check_conflict: "field-check conflict",
      native_grade_differs: "native rank differs",
      land_check_unavailable: "no map art",
    };
    const rows = native.monsters.map((nm) => {
      const idxs = nm.spawn_list_indices || [];
      const sl = `${nm.spawn_list_row_count} row${nm.spawn_list_row_count === 1 ? "" : "s"}${idxs.length ? ` · #${idxs.slice(0, 6).join(", #")}${idxs.length > 6 ? "…" : ""}` : ""}`;
      const m = byId.monster.get(Number(nm.monster_id)) || byId.monster.get(String(nm.monster_id)) || null;
      const liveDropCount = m && Array.isArray(m.drops) ? m.drops.length : null;
      const dropCell = weeklyDay && liveDropCount != null
        ? `${liveDropCount} native drop${liveDropCount === 1 ? "" : "s"}`
        : (nm.drop_count > 0
          ? `${nm.drop_count} drop${nm.drop_count === 1 ? "" : "s"}`
          : (nm.drop_status === "unidentified_no_monster_definition" ? "unidentified" : "no recorded drops"));
      const datasetGrade = (m && m.grade) || nm.grade || "";
      const nativeGrade = nm.native_grade || "";
      // The K77 audit snapshot can carry a pre-fix "native_grade_differs" flag;
      // recompute it from the current dataset grade so the table stays truthful.
      const flags = (nm.flags || []).filter((f) => f !== "native_grade_differs");
      if (datasetGrade && nativeGrade && monsterGradeLabel(datasetGrade) !== monsterGradeLabel(nativeGrade)) {
        flags.push("native_grade_differs");
      }
      const noteCell = weeklyDay
        ? esc(`Native cDropTable ${weeklyDay.drop_index}: ${weeklyHallDropNames(weeklyDay).join(", ")} only.`)
        : ((nm.notes && nm.notes.length)
          ? nm.notes.map(esc).join("<br>")
          : (flags.map((f) => esc(flagLabel[f] || f)).join(", ") || "—"));
      const rankGrade = nativeGrade || datasetGrade;
      return `<tr>
        <td>${esc(monsterDisplayName(nm.monster_id, nm.name))}</td>
        <td>${nm.monster_id}</td>
        <td>${esc(nm.level ?? "?")}</td>
        <td>${rankGrade ? monsterGradeTagHtml(rankGrade) : "?"}</td>
        <td>${esc(sl)}</td>
        <td>${esc((nm.divisions || []).join(", "))}</td>
        <td>${esc(`${nm.spawn_point_count} (${nm.land_check_available ? `${nm.on_land_points} on art` : "no map art"})`)}</td>
        <td>${esc(dropCell)}</td>
        <td class="native-audit-note">${noteCell}</td>
      </tr>`;
    }).join("");
    const legacyDiff = native.legacy_roster || {};
    const legacyText = legacyDiff.matches_native
      ? "Legacy app roster matched the native roster."
      : `Legacy app roster differed: ${((legacyDiff.only_native_ids || []).length)} native-only IDs, ${((legacyDiff.only_legacy_ids || []).length)} legacy-only IDs (native roster is authoritative).`;
    const onLandText = native.land_check_available ? `${native.on_land_count}/${native.spawn_point_rows} on visible map art` : "map art unavailable";
    nativeAuditHtml = `
      <details class="k50-collapsible-section native-spawn-section">
        <summary class="k50-section-head">
          <span class="k50-section-title">Native spawn audit (${native.monster_count} monsters)</span>
          <span class="k50-section-sub">PatchTable K77 spawn lists + points · ${native.spawn_point_rows} points · ${esc(onLandText)}</span>
        </summary>
        <div class="native-spawn-wrap">
          <div class="native-spawn-provenance"><span class="badge evidence-native">NATIVE SPAWN TABLE</span> Native rosters and point coordinates are read from the local PatchTable cMonsterSpawnListTable/cMonsterSpawnPointTable. ${esc(legacyText)}</div>
          <table class="native-spawn-table">
            <thead><tr><th>Monster</th><th>ID</th><th>Lv</th><th>Native rank</th><th>Spawn-list rows</th><th>Divisions</th><th>Points</th><th>Drops</th><th>Audit note</th></tr></thead>
            <tbody>${rows}</tbody>
          </table>
        </div>
      </details>`;
  }

  // ---- K68: legacy wiki-verified subset for this world_key (superseded) ----
  let k68Html = "";
  if (k68 && k68.spawns && k68.spawns.length) {
    const provLabel = k68.authority === "MAP_VIEW_VERIFIED" ? "MAP_VIEW_VERIFIED (in-game observed)" : "PARSED_VERIFIED (wiki cross-referenced)";
    const provCls = k68.authority === "MAP_VIEW_VERIFIED" ? "prov-native" : "prov-crossref";
    const rows = k68.spawns.map((sp) => {
      return `<tr>
        <td>${esc(sp.monster_name || "?")}</td>
        <td>${esc(sp.monster_level ?? "?")}</td>
        <td>${esc(sp.monster_grade || "?")}</td>
        <td>${esc(sp.spawn_list_index ?? "?")}</td>
        <td>${esc(sp.division_index ?? "?")}</td>
        <td>${esc(sp.monster_index ?? "?")}</td>
      </tr>`;
    }).join("");
    k68Html = `
      <details class="k50-collapsible-section">
        <summary class="k50-section-head">
          <span class="k50-section-title">K68 verified spawns (legacy subset, ${k68.total_verified})</span>
          <span class="k50-section-sub">${esc(provLabel)} · PatchTable cMonsterSpawnListTable · wiki cross-referenced</span>
        </summary>
        <div class="k68-spawn-wrap">
          <div class="k68-provenance"><span class="badge ${provCls}">${esc(k68.authority)}</span> Legacy K68 wiki-verified subset — superseded by the native K77 spawn table above. Wiki-unmatched records are missing from this subset.</div>
          <table class="k68-spawn-table">
            <thead><tr><th>Monster</th><th>Lv</th><th>Grade</th><th>Spawn list</th><th>Division</th><th>Monster index</th></tr></thead>
            <tbody>${rows}</tbody>
          </table>
        </div>
      </details>`;
  }

  // ---- Empty / no-data states ----
  let bodyHtml;
  if (s.noMonsters) {
    bodyHtml = `
      <div class="k50-map-empty"><span class="badge no-monsters">NO_MONSTERS</span>
      <span style="color:var(--muted)">Town / safe zone — no monster spawns on this map.</span></div>`;
  } else if (roster.length === 0 && s.weekly) {
    bodyHtml = `
      <div class="k50-map-empty"><span class="badge weekly">Weekly Dungeon</span>
      <span style="color:var(--muted)">Weekly dungeon — no native spawn data linked to this map yet.</span></div>`;
  } else if (roster.length === 0 && s.pending) {
    bodyHtml = `
      <div class="k50-map-empty"><span class="badge pending">${s.gemCount} monsters (IDs pending)</span>
      <span style="color:var(--muted)">Monster IDs not available in the local dataset yet.</span></div>`;
  } else if (roster.length === 0 && s.unconfirmed) {
    bodyHtml = `
      <div class="k50-map-empty"><span class="badge unconfirmed">UNCONFIRMED</span>
      <span style="color:var(--muted)">No verified spawn data yet.</span></div>`;
  } else if (roster.length === 0) {
    bodyHtml = `
      <div class="k50-map-empty"><span class="badge evidence-unresolved">No spawn data</span>
      <span style="color:var(--muted)">No verified or inferred spawn records linked to this map yet.</span></div>`;
  } else {
    const sectionSub = native
      ? `${native.monster_count} native monsters · ${native.spawn_point_rows} native spawn points${native.land_check_available ? (native.off_land_count ? ` · ${native.off_land_count} off map art` : " · all points on visible map art") : " · no map art"}`
      : `${verifiedCount} verified · ${inferredCount} inferred · ${unresolvedCount} unresolved`;
    const monsterMoreHtml = roster.length > MAP_LIST_PREVIEW
      ? `<div class="map-list-more"><button type="button" class="btn sm map-show-all" data-act="show-all-map-monsters" data-total="${roster.length}" data-preview="${MAP_LIST_PREVIEW}" aria-controls="map-monster-grid" aria-expanded="false">Show all ${roster.length} monsters</button></div>`
      : "";
    const itemMoreHtml = itemGrid.length > MAP_LIST_PREVIEW
      ? `<div class="map-list-more" id="map-item-more"><button type="button" class="btn sm map-show-all" data-act="show-all-map-items" data-total="${itemGrid.length}" data-preview="${MAP_LIST_PREVIEW}" aria-controls="map-item-grid" aria-expanded="false">Show all ${itemGrid.length} items</button></div>`
      : "";
    bodyHtml = `
      <details class="k50-collapsible-section map-monsters-section" id="map-monsters-section" open>
        <summary class="k50-section-head">
          <span class="k50-section-title">Monsters here (${roster.length})</span>
          <span class="k50-section-sub">${esc(sectionSub)}</span>
        </summary>
        <div class="k50-monster-grid" id="map-monster-grid" data-show-all="false">${monsterCards}</div>
        ${monsterMoreHtml}
      </details>
      <details class="k50-collapsible-section map-items-section" id="map-items-section" open>
        <summary class="k50-section-head">
          <span class="k50-section-title">Obtainable items (${itemGrid.length})</span>
          <span class="k50-section-sub">Drops from monsters on this map · each item shown once</span>
        </summary>
        ${itemToolsHtml}
        <div class="k50-item-grid" id="map-item-grid" data-show-all="false">${itemTiles}</div>
        <div class="k50-map-empty map-item-empty" id="map-item-empty"${itemGrid.length ? " hidden" : ""}>${itemGrid.length ? "No items match your search." : "No obtainable items recorded for the monsters on this map."}</div>
        ${itemMoreHtml}
      </details>`;
  }

  // ---- Data notes: coverage, technical spawn notes, source names and audit tables (closed by default) ----
  const dataNotesParts = [];
  if (map.name_ko) {
    dataNotesParts.push(`<div class="map-source-name"><span class="map-fact-label">Source map name</span><span lang="ko">${esc(map.name_ko)}</span></div>`);
  }
  if (roster.length > 0) dataNotesParts.push(coverageHtml);
  dataNotesParts.push(markerNote);
  if (weeklyDay && weeklyHallDrops(weeklyDay).length) dataNotesParts.push(weeklyDropAuditHtml(weeklyDay));
  if (nativeAuditHtml) dataNotesParts.push(nativeAuditHtml);
  if (k68Html) dataNotesParts.push(k68Html);
  const dataNotesHtml = dataNotesParts.length
    ? `<details class="k50-collapsible-section map-data-notes" id="map-data-notes">
        <summary class="k50-section-head">
          <span class="k50-section-title">Data notes &amp; source details</span>
          <span class="k50-section-sub">Coverage · spawn data · verification</span>
        </summary>
        <div class="map-data-notes-body">${dataNotesParts.join("")}</div>
      </details>`
    : "";
  const connectionsHtml = mapConnectionsHtml(worldKey);
  const weeklyHtml = weeklyDungeonHtml(worldKey);
  const mapDescriptionHtml = `${map.description_en ? `<div class="map-description">${esc(map.description_en)}</div>` : ""}${hidden ? '<div class="map-hidden-note">Hidden test map — excluded from the Maps grid/search.</div>' : ""}`;
  const jumpLinks = [];
  if (weeklyHtml) jumpLinks.push(`<button type="button" class="map-jump-btn" data-act="map-jump" data-target="map-weekly-section" aria-controls="map-weekly-section">Weekly dungeon</button>`);
  if (connectionsHtml) jumpLinks.push(`<button type="button" class="map-jump-btn" data-act="map-jump" data-target="map-connections" aria-controls="map-connections">Connections</button>`);
  if (roster.length > 0) jumpLinks.push(`<button type="button" class="map-jump-btn" data-act="map-jump" data-target="map-monsters-section" aria-controls="map-monsters-section">Monsters (${roster.length})</button>`);
  if (itemGrid.length > 0) jumpLinks.push(`<button type="button" class="map-jump-btn" data-act="map-jump" data-target="map-items-section" aria-controls="map-items-section">Items (${itemGrid.length})</button>`);
  if (dataNotesHtml) jumpLinks.push(`<button type="button" class="map-jump-btn" data-act="map-jump" data-target="map-data-notes" aria-controls="map-data-notes">Data notes</button>`);
  const jumpBarHtml = jumpLinks.length >= 2 ? `<nav class="map-jump-bar" aria-label="Map sections">${jumpLinks.join("")}</nav>` : "";

  const backId = mapTrail.length ? mapTrail[mapTrail.length - 1] : null;
  const backMap = backId ? byId.map.get(backId) : null;
  const backHtml = backMap
    ? `<div class="map-back-row"><button type="button" class="btn sm map-back-btn" data-act="map-back">← Back to ${esc(mapDisplayName(backMap))}</button></div>`
    : "";
  const html = `
    <button class="btn sm modal-close" data-close aria-label="Close">×</button>
    ${backHtml}
    <div class="m-head">
      <div class="m-thumb"><span style="font-size:30px">🗺️</span></div>
      <div>
        <div class="m-title" tabindex="-1">${esc(name)}${fieldBossTag ? ` ${fieldBossTag}` : ""}${pvpBadge ? ` ${pvpBadge}` : ""}${variant ? ` <span class="badge ${s.weekly ? "weekly" : "variant"}">${variant}</span>` : ""}${hidden ? ' <span class="badge hidden-test">Hidden test map</span>' : ""}</div>
        <div class="m-sub">${subRegion ? esc(subRegion) : ""}${floor}</div>
      </div>
    </div>
    ${jumpBarHtml}
    <div class="map-detail-layout">
      <div class="map-detail-top">
        ${mapDescriptionHtml}
        ${mapSummaryHtml(map, roster.length, itemGrid.length, lvRange, s.native ? Number(s.native.spawn_point_rows || 0) : spawnPoints.length)}
      </div>
      ${previewPanel}
      <div class="map-detail-main">
        ${weeklyHtml}
        ${connectionsHtml}
        ${mapBossSectionHtml(mapFieldBossEntries(map))}
        ${bodyHtml}
        ${dataNotesHtml}
        <div class="m-actions"><button class="btn sm" data-act="goto" data-id="monsters">Browse all monsters</button><button class="btn sm" data-act="goto" data-id="items">Browse all items</button></div>
      </div>
    </div>`;
  openModal(html, "modal-panel--map");
  // After an exit or Back hop, focus the map title so keyboard and screen-reader
  // users hear which map opened instead of landing back on the Close button.
  if (nav === "exit" || nav === "back") {
    const panel = document.getElementById("modal-panel");
    const heading = panel && typeof panel.querySelector === "function" ? panel.querySelector(".m-title") : null;
    if (heading && typeof heading.focus === "function") heading.focus();
  }
}

function toggleMapMonster(button) {
  const expanded = button.getAttribute("aria-expanded") === "true";
  const panel = document.getElementById(button.getAttribute("aria-controls"));
  if (!panel) return;
  button.setAttribute("aria-expanded", String(!expanded));
  panel.hidden = expanded;
  const disclosure = button.querySelector(".map-monster-disclosure");
  if (disclosure) disclosure.textContent = expanded ? "+" : "−";
}

function toggleK50Monster(button) {
  const expanded = button.getAttribute("aria-expanded") === "true";
  const panel = document.getElementById(button.getAttribute("aria-controls"));
  if (!panel) return;
  button.setAttribute("aria-expanded", String(!expanded));
  panel.hidden = expanded;
  const disclosure = button.querySelector(".k50-disclosure");
  if (disclosure) disclosure.textContent = (!expanded) ? "▾" : "▸";
  if (!expanded) highlightMapMonster(button.getAttribute("data-id"));
}

function toggleK50Item(button) {
  const expanded = button.getAttribute("aria-expanded") === "true";
  const panel = document.getElementById(button.getAttribute("aria-controls"));
  if (!panel) return;
  button.setAttribute("aria-expanded", String(!expanded));
  panel.hidden = expanded;
  const tile = button.closest ? button.closest(".k50-item-tile") : null;
  if (tile && tile.classList) tile.classList.toggle("is-open", !expanded);
  const disclosure = button.querySelector(".k50-disclosure");
  if (disclosure) disclosure.textContent = (!expanded) ? "▾" : "▸";
}

function mapMonsterEntries(map) {
  const s = mapStats(map);
  const found = new Map();
  const ids = new Set([
    ...(s.canonicalIds || []), ...(s.verifiedIds || []), ...(s.inferredIds || []),
  ].map(Number));
  if (!s.native) {
    for (const vm of map.verified_monsters || []) {
      const id = vm && vm.id != null ? vm.id : vm;
      ids.add(Number(id));
    }
  }
  ids.forEach((id) => {
    const monster = byId.monster.get(id) || byId.monster.get(String(id));
    if (monster) found.set(String(monster.id), monster);
  });
  return [...found.values()];
}

/* ---------------- K50: Map-centric monster & loot explorer helpers ---------------- */

/* Evidence classification labels per monster on a specific map. */
const NATIVE_MAP_SPAWNS = {};
/* Native map exits and zone points (data/map_locations.json), keyed by world key. */
const MAP_LOCATIONS = {};
/* Hero Trials weekly dungeon schedule and allowed heroes (data/weekly_dungeons.json). */
const WEEKLY_DUNGEONS = { days: [], summary: {}, rules: {}, open_hour_utc: 4 };
let weeklyClockTimer = null;
let weeklyShownDayKey = "";

const EVIDENCE_LABEL = {
  RAW_SPAWN_VERIFIED: "RAW_SPAWN_VERIFIED",
  SCREENSHOT_VERIFIED: "SCREENSHOT_VERIFIED",
  MAP_IDENTITY_VERIFIED: "MAP_IDENTITY_VERIFIED",
  PATCH_INFERRED: "PATCH_INFERRED",
  NATIVE_SPAWN_TABLE: "NATIVE_SPAWN_TABLE",
  UNRESOLVED: "UNRESOLVED",
};

/* Drop-rate provenance labels. */
const PROVENANCE_LABEL = {
  CSV_RECORDED: "CSV Recorded",
  NATIVE_DROP_TABLE: "Native cDropTable",
  NATIVE_VERIFIED: "Native Verified",
  UNRESOLVED: "Unresolved",
};

/* Determine the evidence classification for a monster on a specific map.
   Priority: RAW_SPAWN_VERIFIED > SCREENSHOT_VERIFIED > MAP_IDENTITY_VERIFIED > PATCH_INFERRED > UNRESOLVED. */
function getMonsterEvidenceOnMap(monsterId, worldKey) {
  const native = NATIVE_MAP_SPAWNS[worldKey] || null;
  if (native && (native.monsters || []).some((nm) => Number(nm.monster_id) === Number(monsterId))) {
    return EVIDENCE_LABEL.NATIVE_SPAWN_TABLE;
  }
  const meta = MAP_META[worldKey] || {};
  const mmEntry = MONSTER_MAP_LOOKUP[monsterId] || {};
  const verifiedLocs = mmEntry.verified_locations || [];
  const inferredLocs = mmEntry.inferred_locations || [];
  const monster = byId.monster.get(monsterId);
  const vMapLocs = monster ? (monster.verified_map_locations || []) : [];

  // RAW_SPAWN_VERIFIED: patchtable_records_full.json map_index records (monster_map_exact.json)
  const verifiedOnThisMap = verifiedLocs.some((loc) => loc.world_key === worldKey);
  if (verifiedOnThisMap) return EVIDENCE_LABEL.RAW_SPAWN_VERIFIED;

  // SCREENSHOT_VERIFIED: verified_map_locations with source_image (Monster Collection screenshot)
  const screenshotOnThisMap = vMapLocs.some((loc) => loc.map_world_key === worldKey && loc.source_image);
  if (screenshotOnThisMap) return EVIDENCE_LABEL.SCREENSHOT_VERIFIED;

  // MAP_IDENTITY_VERIFIED: listed in the map's verified_monster_ids
  const identityVerifiedIds = new Set((meta.verified_monster_ids || []).map(Number));
  if (identityVerifiedIds.has(Number(monsterId))) return EVIDENCE_LABEL.MAP_IDENTITY_VERIFIED;

  // PATCH_INFERRED: listed in patch_inferred_monster_ids
  const inferredIds = new Set((meta.patch_inferred_monster_ids || []).map(Number));
  if (inferredIds.has(Number(monsterId))) return EVIDENCE_LABEL.PATCH_INFERRED;

  return EVIDENCE_LABEL.UNRESOLVED;
}

/* Human-readable evidence badge HTML. */
function evidenceBadgeHtml(classification) {
  const cls = {
    [EVIDENCE_LABEL.RAW_SPAWN_VERIFIED]: "evidence-verified",
    [EVIDENCE_LABEL.SCREENSHOT_VERIFIED]: "evidence-verified",
    [EVIDENCE_LABEL.MAP_IDENTITY_VERIFIED]: "evidence-verified",
    [EVIDENCE_LABEL.NATIVE_SPAWN_TABLE]: "evidence-native",
    [EVIDENCE_LABEL.PATCH_INFERRED]: "evidence-inferred",
    [EVIDENCE_LABEL.UNRESOLVED]: "evidence-unresolved",
  }[classification] || "evidence-unresolved";
  const title = {
    [EVIDENCE_LABEL.RAW_SPAWN_VERIFIED]: "Spawn record verified in patch table (map_index)",
    [EVIDENCE_LABEL.SCREENSHOT_VERIFIED]: "Confirmed by Monster Collection screenshot",
    [EVIDENCE_LABEL.MAP_IDENTITY_VERIFIED]: "Monster listed in verified_monster_ids for this map",
    [EVIDENCE_LABEL.NATIVE_SPAWN_TABLE]: "Native PatchTable K77 spawn-list row and spawn point (map audit data)",
    [EVIDENCE_LABEL.PATCH_INFERRED]: "Patch table join; medium/low confidence",
    [EVIDENCE_LABEL.UNRESOLVED]: "No verified or inferred location data",
  }[classification] || "Location unconfirmed";
  const label = classification === EVIDENCE_LABEL.NATIVE_SPAWN_TABLE ? "Native spawn" : classification;
  return `<span class="badge ${cls}" title="${esc(title)}">${esc(label)}</span>`;
}

/* Drop-rate provenance label.
   gem_loot_finder drop_rates originate from CSV-derived datasets (CSV Recorded).
   Hero Trials weekly rates come from the native cDropTable (Native cDropTable).
   Missing rates show "Rate unavailable" — never 0%. */
function dropRateProvenance(rate, nativeSource) {
  if (rate == null) return { label: PROVENANCE_LABEL.UNRESOLVED, display: "Rate unavailable" };
  const n = Number(rate);
  if (!Number.isFinite(n)) return { label: PROVENANCE_LABEL.UNRESOLVED, display: "Rate unavailable" };
  if (nativeSource) return { label: PROVENANCE_LABEL.NATIVE_DROP_TABLE, display: fmtPct(n) };
  return { label: PROVENANCE_LABEL.CSV_RECORDED, display: fmtPct(n) };
}

function provenanceBadgeClass(label) {
  if (label === PROVENANCE_LABEL.NATIVE_DROP_TABLE) return "prov-native";
  if (label === PROVENANCE_LABEL.CSV_RECORDED) return "prov-csv";
  return "prov-unresolved";
}

/* One helper for the drop-rate badge on item, monster and map drop rows.
   Missing or invalid rates always show "Rate unavailable" with the unresolved style. */
function dropRateBadgeHtml(rate, nativeSource) {
  const prov = dropRateProvenance(rate, nativeSource);
  if (prov.label === PROVENANCE_LABEL.UNRESOLVED) {
    return '<span class="badge prov-unresolved" title="Unresolved">Rate unavailable</span>';
  }
  return `<span class="badge ${provenanceBadgeClass(prov.label)}" title="${esc(prov.label)}">${prov.display}</span>`;
}

/* Summarize the drop rates for one obtainable item tile.
   Equal rates show one number; mixed rates show a min-max range. */
function k50ItemRateSummary(sources) {
  const list = Array.isArray(sources) ? sources : [];
  const sourceCount = list.length;
  const rated = list.filter((src) => src && src.rate != null && src.rate !== "" && Number.isFinite(Number(src.rate)));
  const rates = rated.map((src) => Number(src.rate));
  const nativeCount = rated.filter((src) => src.provenance === PROVENANCE_LABEL.NATIVE_DROP_TABLE).length;
  const allNative = rated.length > 0 && nativeCount === rated.length;
  const minRate = rates.length ? Math.min(...rates) : null;
  const maxRate = rates.length ? Math.max(...rates) : null;
  const isRange = minRate != null && maxRate != null && minRate !== maxRate;
  const text = minRate == null
    ? "Rate unavailable"
    : (isRange ? `${fmtPct(minRate)}–${fmtPct(maxRate)}` : fmtPct(minRate));
  const label = allNative ? "Native cDropTable" : "CSV";
  const title = minRate == null
    ? `No ${label === "CSV" ? "CSV" : "native cDropTable"} drop rate recorded for ${sourceCount} source${sourceCount === 1 ? "" : "s"}`
    : `${isRange ? "Drop rate range" : "Drop rate"} across ${rates.length} of ${sourceCount} source${sourceCount === 1 ? "" : "s"} · ${allNative ? "Native cDropTable recorded" : "CSV recorded"} · open to see sources`;
  return { sourceCount, ratedCount: rates.length, minRate, maxRate, isRange, text, title, available: minRate != null, cls: minRate == null ? "prov-unresolved" : (allNative ? "prov-native" : "prov-csv") };
}

/* Build the complete monster roster for a map.
   Returns array of {monster, evidence, hasLoot, zeroLoot} for each distinct monster ID. */
function buildMapMonsterRoster(worldKey) {
  const native = NATIVE_MAP_SPAWNS[worldKey] || null;
  if (native) {
    const found = new Map();
    (native.monsters || []).forEach((nm) => {
      const id = Number(nm.monster_id);
      let m = byId.monster.get(id) || byId.monster.get(String(id));
      if (!m) {
        const profile = monsterProfileFor(id);
        m = {
          id, name: monsterDisplayName(id, nm.name), level: nm.level,
          grade: (profile && profile.grade) || nm.native_grade || nm.grade || "Unknown",
          drops: [], drop_rates: {}, zero_loot: true, _nativeFallback: true,
        };
      }
      found.set(String(id), m);
    });
    const nativeById = new Map((native.monsters || []).map((nm) => [String(nm.monster_id), nm]));
    const roster = [];
    for (const [key, m] of found.entries()) {
      const nm = nativeById.get(key) || null;
      const evidence = EVIDENCE_LABEL.NATIVE_SPAWN_TABLE;
      const drops = m.drops || [];
      const zeroLoot = m.zero_loot === true;
      const hasLoot = drops.length > 0 && !zeroLoot;
      roster.push({ monster: m, evidence, native: nm, hasLoot, zeroLoot });
    }
    roster.sort((a, b) => {
      if (a.native && b.native) {
        return (Number(a.monster.level) || 0) - (Number(b.monster.level) || 0)
          || String(a.monster.name || "").localeCompare(String(b.monster.name || ""))
          || Number(a.monster.id) - Number(b.monster.id);
      }
      if (a.native !== b.native) return a.native ? -1 : 1;
      return Number(a.monster.id) - Number(b.monster.id);
    });
    return roster;
  }
  const meta = MAP_META[worldKey] || {};
  const canonicalIds = new Set([
    ...(meta.monster_ids || []), ...(meta.verified_monster_ids || []),
    ...(meta.patch_inferred_monster_ids || []),
  ].map(Number));
  const found = new Map();

  // Canonical IDs plus confirmed/patch-inferred IDs only; do not add
  // name-only matches, because duplicate map names can link wrong monsters.
  canonicalIds.forEach((id) => {
    const m = byId.monster.get(id) || byId.monster.get(String(id));
    if (m) found.set(String(m.id), m);
  });

  // Also include from map's verified_monsters array (gem_loot_finder maps)
  const gfMap = GEM_MAP_BY_WK.get(worldKey) || DB.maps.find((x) => x.world_key === worldKey);
  if (gfMap && gfMap.verified_monsters) {
    gfMap.verified_monsters.forEach((vm) => {
      const id = vm && vm.id != null ? vm.id : vm;
      const m = byId.monster.get(Number(id)) || byId.monster.get(id);
      if (m && !found.has(String(m.id))) found.set(String(m.id), m);
    });
  }
  const roster = [];
  for (const m of found.values()) {
    const evidence = getMonsterEvidenceOnMap(m.id, worldKey);
    const drops = m.drops || [];
    const zeroLoot = m.zero_loot === true;
    const hasLoot = drops.length > 0 && !zeroLoot;
    roster.push({ monster: m, evidence, hasLoot, zeroLoot });
  }
  roster.sort((a, b) => {
    const evOrder = {
      [EVIDENCE_LABEL.RAW_SPAWN_VERIFIED]: 0,
      [EVIDENCE_LABEL.SCREENSHOT_VERIFIED]: 1,
      [EVIDENCE_LABEL.MAP_IDENTITY_VERIFIED]: 2,
      [EVIDENCE_LABEL.PATCH_INFERRED]: 3,
      [EVIDENCE_LABEL.UNRESOLVED]: 4,
    };
    return evOrder[a.evidence] - evOrder[b.evidence]
      || a.monster.name.localeCompare(b.monster.name)
      || Number(a.monster.id) - Number(b.monster.id);
  });
  return roster;
}

/* Build the distinct obtainable-item grid for a map.
   Each distinct item appears once, with all drop-source relationships preserved. */
function buildMapItemGrid(worldKey) {
  const roster = buildMapMonsterRoster(worldKey);
  const itemMap = new Map(); // itemId -> {item, sources: [{monster, rate, provenance}]}

  for (const entry of roster) {
    const m = entry.monster;
    const rates = m.drop_rates || {};
    (m.drops || []).forEach((itemId) => {
      const it = byId.item.get(itemId);
      if (!it) return;
      if (!itemMap.has(itemId)) {
        itemMap.set(itemId, { item: it, sources: [] });
      }
      const rate = rates[String(itemId)] != null ? rates[String(itemId)] : null;
      const prov = dropRateProvenance(rate, isNativeDropSource(m.drop_source));
      itemMap.get(itemId).sources.push({
        monster: m,
        rate: rate,
        provenance: prov.label,
        display: prov.display,
        level: m.level,
        grade: m.grade,
      });
    });
  }

  const grid = [...itemMap.values()];
  grid.sort((a, b) => mapItemCategoryRank(a.item) - mapItemCategoryRank(b.item)
    || String(a.item.category || "").localeCompare(String(b.item.category || ""))
    || String(a.item.name || "").localeCompare(String(b.item.name || "")));
  return grid;
}

/* Player-first item rules: one table owns row order, chip order and player-facing labels. */
const MAP_ITEM_TYPE_RULES = {
  Etc: { typeRank: 0, defaultRank: 3, label: "Materials and pieces", categoryRanks: { Material: 0, "Monster Piece": 2 } },
  Consumable: { typeRank: 1, defaultRank: 1, label: "Consumables" },
  Equipment: { typeRank: 3, defaultRank: 4, label: "Equipment" },
};
function mapItemCategoryRank(item) {
  const type = (item && item.type) || "";
  const category = String((item && item.category) || "");
  const rule = MAP_ITEM_TYPE_RULES[type];
  if (!rule) return 3;
  if (rule.categoryRanks && Object.prototype.hasOwnProperty.call(rule.categoryRanks, category)) return rule.categoryRanks[category];
  return rule.defaultRank;
}
function mapItemTypeRank(type) {
  const rule = MAP_ITEM_TYPE_RULES[type];
  return rule ? rule.typeRank : 2;
}
function mapItemTypeLabel(type) {
  const rule = MAP_ITEM_TYPE_RULES[type];
  return rule ? rule.label : (type || "Other");
}
/* Rows show the item category instead of the raw Etc type. */
function mapItemMetaText(item) {
  const type = (item && item.type) || "";
  const category = String((item && item.category) || "");
  if (type === "Etc") return category || "Other item";
  if (!type) return category || "Other";
  return category ? `${type} · ${category}` : type;
}

/* Level range across all monsters on a map. */
function mapLevelRange(worldKey) {
  const roster = buildMapMonsterRoster(worldKey);
  if (!roster.length) return null;
  let min = Infinity, max = -Infinity;
  for (const e of roster) {
    const lv = Number(e.monster.level);
    if (Number.isFinite(lv)) {
      if (lv < min) min = lv;
      if (lv > max) max = lv;
    }
  }
  if (min === Infinity) return null;
  return { min, max };
}

/* Recommended Level from local monster levels; no invented values. */
function mapRecommendedLevel(worldKey) {
  const range = mapLevelRange(worldKey);
  if (!range) return null;
  return {
    min: range.min,
    max: range.max,
    text: range.min === range.max ? `Lv ${range.min}` : `Lv ${range.min}–${range.max}`,
  };
}
function mapRecommendedLevelForMap(map) {
  if (!map) return null;
  return mapRecommendedLevel(mapStats(map).worldKey);
}

/* Map type from local map classification and weekly flag only. */
function mapTypeInfo(map) {
  const s = mapStats(map);
  const cls = s.effective && s.effective.classification ? s.effective.classification : "";
  if (s.noMonsters || cls === "town_safe_zone") {
    return { key: "town", label: "Town / safe zone", cls: "map-type--town" };
  }
  if (s.weekly) {
    return { key: "weekly", label: "Weekly dungeon", cls: "map-type--weekly" };
  }
  if (s.unconfirmed || cls === "unconfirmed") {
    return { key: "unconfirmed", label: "Unconfirmed", cls: "map-type--unconfirmed" };
  }
  if (cls === "combat_zone" || s.hasIds || s.native || s.pending || s.gemCount > 0) {
    return { key: "field", label: "Field / combat zone", cls: "map-type--field" };
  }
  return { key: "unconfirmed", label: "Unconfirmed", cls: "map-type--unconfirmed" };
}

function mapFilterLevelValue(raw) {
  const text = String(raw == null ? "" : raw).trim();
  if (!text) return null;
  const n = Number(text);
  if (!Number.isFinite(n)) return null;
  return Math.min(200, Math.max(1, n));
}

/* Field boss rows from local K88 data that belong to this map. */
function mapFieldBossEntries(map) {
  if (!map) return [];
  return bossEntriesForMap(map.world_key, map.id);
}

function mapFieldBossTagHtml(map) {
  const entries = mapFieldBossEntries(map);
  if (!entries.length) return "";
  const names = [...new Set(entries.map(({ boss }) => boss && boss.name).filter(Boolean))];
  const count = entries.length;
  const title = count === 1
    ? `Field boss on this map${names.length ? `: ${names.join(", ")}` : ""}`
    : `${count} field bosses on this map${names.length ? `: ${names.join(", ")}` : ""}`;
  return `<span class="badge map-field-boss-tag" data-field-boss="${count}" title="${esc(title)}"><img class="map-field-boss-tag-icon" src="${FIELD_BOSS_MARKER_SRC}" alt="" width="60" height="60" aria-hidden="true">Field boss${count > 1 ? ` ×${count}` : ""}</span>`;
}

function regionFieldBossSummaryHtml(maps) {
  const bossMaps = [];
  const names = new Set();
  for (const map of maps || []) {
    const entries = mapFieldBossEntries(map);
    if (!entries.length) continue;
    bossMaps.push(map);
    for (const { boss } of entries) {
      if (boss && boss.name) names.add(boss.name);
    }
  }
  if (!bossMaps.length) return "";
  const count = bossMaps.length;
  const title = `${count} map${count === 1 ? "" : "s"} with a field boss${names.size ? `: ${[...names].join(", ")}` : ""}`;
  return `<div class="region-field-boss-summary"><span class="badge map-field-boss-tag" data-region-field-boss="${count}" title="${esc(title)}"><img class="map-field-boss-tag-icon" src="${FIELD_BOSS_MARKER_SRC}" alt="" width="60" height="60" aria-hidden="true">Field boss · ${count} map${count === 1 ? "" : "s"}</span></div>`;
}

function mapBossSectionHtml(entries) {
  if (!entries.length) return "";
  const totalPoints = entries.reduce((sum, item) => sum + Number(item.entry.spawn_point_count || 0), 0);
  const rows = entries.map(({ boss, entry }) => {
    const pts = Number(entry.spawn_point_count || 0);
    const divs = (entry.divisions || []).length
      ? ` · division${(entry.divisions || []).length === 1 ? "" : "s"} ${esc((entry.divisions || []).join(", "))}`
      : "";
    return `<div class="map-boss-row">
      <button type="button" class="map-boss-main" data-act="monster" data-id="${esc(boss.id)}" title="Open ${esc(boss.name)}">
        <span class="map-boss-name">${esc(boss.name)}</span>
        <span class="badge">Lv ${esc(boss.level ?? "—")}</span>
      </button>
      <span class="map-boss-points"><b>${pts}</b> spawn point${pts === 1 ? "" : "s"}${divs}</span>
      <button type="button" class="btn sm map-boss-highlight-btn map-highlight-btn--fieldboss" data-act="highlight-map-monster" data-id="${esc(boss.id)}" title="Highlight ${esc(boss.name)} spawn icon on map"><img class="map-highlight-btn-icon" src="${FIELD_BOSS_MARKER_SRC}" alt="" width="60" height="60" aria-hidden="true"> Highlight spawn</button>
      <button type="button" class="btn sm ghost" data-act="monster" data-id="${esc(boss.id)}">Open boss</button>
    </div>`;
  }).join("");
  return `<details class="k50-collapsible-section map-boss-section" open>
    <summary class="k50-section-head">
      <span class="k50-section-title">Field bosses &amp; spawn points (${entries.length})</span>
      <span class="k50-section-sub">Local Field Boss data · ${totalPoints} spawn point${totalPoints === 1 ? "" : "s"}</span>
    </summary>
    <div class="map-boss-list">${rows}</div>
  </details>`;
}

function mapSummaryHtml(map, rosterCount, itemCount, rec, spawnPoints) {
  const type = mapTypeInfo(map);
  const bossCount = mapFieldBossEntries(map).length;
  const recText = rec
    ? (rec.text != null ? rec.text : (rec.min === rec.max ? `Lv ${rec.min}` : `Lv ${rec.min}–${rec.max}`))
    : "Not available";
  const recNote = rec
    ? "Recommended Level is based on local monster levels on this map."
    : "No local monster levels are linked to this map.";
  const pvpEntry = mapPvpEntry(map);
  const pvpTag = mapPvpTagLabel(map);
  const pvpDetail = pvpEntry
    ? [pvpEntry.pk_zone_label, `PK_TYPE ${pvpEntry.pk_type}`].filter(Boolean).join(" · ")
    : "";
  const pvpFact = pvpEntry && pvpTag
    ? `<div class="map-fact"><span class="map-fact-label">Zone tag</span><span class="map-fact-value">${mapPvpTagBadge(map)} <span class="map-pvp-detail">${esc(pvpDetail)}</span></span></div>`
    : "";
  return `<div class="map-summary" aria-label="Map summary">
    <div class="map-summary-facts">
      <div class="map-fact"><span class="map-fact-label">Region</span><span class="map-fact-value">${esc(mapGroupName(map))}</span></div>
      <div class="map-fact"><span class="map-fact-label">Map type</span><span class="badge map-type-badge ${type.cls}">${esc(type.label)}</span></div>
      ${pvpFact}
      <div class="map-fact"><span class="map-fact-label">Recommended Level</span><b class="map-fact-value map-rec-level">${esc(recText)}</b></div>
    </div>
    <div class="map-summary-counts" aria-label="Map counts">
      <div class="map-count" title="Monsters linked to this map"><b>${rosterCount}</b><span>Monsters</span></div>
      <div class="map-count" title="Unique items from recorded drops of this map's monsters"><b>${itemCount}</b><span>Obtainable items</span></div>
      <div class="map-count" title="Field bosses on this map"><b>${bossCount}</b><span>Field bosses</span></div>
      <div class="map-count" title="Spawn point rows in the map data; one map region can hold several points"><b>${spawnPoints}</b><span>Spawn points</span></div>
    </div>
    <div class="map-summary-actions">
      <div class="map-summary-notes">
        <span class="map-rec-note">${esc(recNote)}</span>
      </div>
    </div>
  </div>`;
}

function mapIdByWorldKey(wk) {
  const entry = GEM_MAP_BY_WK.get(wk);
  return entry ? entry.id : null;
}

/* Resolve map IDs from a display name (case-insensitive). Duplicate names are ambiguous. */
function mapIdsByName(name) {
  if (!name) return [];
  const needle = String(name).toLowerCase();
  return DB.maps
    .filter((x) => !isHiddenTestMap(x) && (x.name_en || x.name || "").toLowerCase() === needle)
    .map((x) => x.id);
}
function mapIdByName(name) {
  const ids = mapIdsByName(name);
  return ids.length === 1 ? ids[0] : null;
}
function mapIdForLocation(loc) {
  if (!loc) return null;
  const byWk = mapIdByWorldKey(loc.map_world_key || loc.world_key);
  if (byWk) return byWk;
  if (loc.map_id && byId.map.has(loc.map_id)) return loc.map_id;
  return null;
}

/* Build a clickable map location row. Resolves world_key to a map id when possible. */
function mapLocationRowHtml(loc, m, kind) {
  const cls = MAP_CLASSIFICATION[loc.world_key] || {};
  const isNoMonsters = cls.classification === "town_safe_zone";
  const isUnconfirmed = cls.classification === "unconfirmed";
  const zoneBadge = isNoMonsters
    ? '<span class="badge no-monsters" title="Town / safe zone — no monster spawns">NO_MONSTERS</span>'
    : isUnconfirmed
    ? '<span class="badge evidence-unresolved" title="No verified or inferred spawn data">Unresolved</span>'
    : `<span class="badge zone">${esc(loc.region_name || loc.world_key)}</span>`;
  const divInfo = loc.spawn_table ? `<span style="font-size:11px;color:var(--muted);margin-left:6px">${esc(loc.spawn_table)} · Lv ${esc(loc.level)}</span>` : "";
  const mapId = mapIdByWorldKey(loc.world_key);
  const clickable = mapId ? ` data-act="map" data-id="${mapId}" style="cursor:pointer"` : "";
  return `<div class="map-location-row"${clickable} style="display:flex;align-items:center;gap:8px;margin:4px 0">
    ${zoneBadge}<span class="d-name" style="flex:1">${esc(loc.name_en || m.name)}</span>${divInfo}
  </div>`;
}

function nativeMapLocationsFrom(store, monsterId) {
  const id = Number(monsterId);
  const out = [];
  Object.values(store || {}).forEach((nm) => {
    const hit = (nm.monsters || []).find((mon) => Number(mon.monster_id) === id);
    if (!hit) return;
    const appMap = GEM_MAP_BY_WK.get(nm.world_key);
    out.push({
      worldKey: nm.world_key,
      mapName: (nm.label && nm.label.display_name) || (appMap ? (appMap.name_en || appMap.name) : nm.world_key),
      variant: (nm.label && nm.label.variant) || "",
      mapId: appMap ? appMap.id : null,
      hit, native: nm,
    });
  });
  return out;
}

function nativeMapsForMonster(monsterId) {
  const out = [];
  const seen = new Set();
  for (const loc of [
    ...nativeMapLocationsFrom(NATIVE_MAP_SPAWNS, monsterId),
    ...nativeMapLocationsFrom(NATIVE_EXTRA_MAPS, monsterId),
  ]) {
    if (seen.has(loc.worldKey)) continue;
    seen.add(loc.worldKey);
    out.push(loc);
  }
  return out.sort((a, b) => String(a.mapName).localeCompare(String(b.mapName)) || a.worldKey.localeCompare(b.worldKey));
}

/* ---------------- Monster region browsing (default Monsters view) ---------------- */
const MONSTER_REGION_UNKNOWN = "Location unknown";
const MONSTER_REGION_INFO = new Map();

function monsterAreaForWorldKey(wk) {
  if (!wk) return "";
  const appMap = GEM_MAP_BY_WK.get(wk);
  if (appMap) return mapGroupName(appMap);
  const meta = MAP_META[wk] || {};
  return String(meta.area_name_en || "").trim();
}

function monsterRegionInfo(m) {
  const key = String(m.id);
  const hit = MONSTER_REGION_INFO.get(key);
  if (hit) return hit;
  const native = nativeMapsForMonster(m.id);
  const mm = MONSTER_MAP_LOOKUP[m.id] || {};
  const verifiedLocs = mm.verified_locations || [];
  const inferredLocs = mm.inferred_locations || [];
  const areas = new Set();
  for (const loc of native) {
    const appMap = loc.mapId ? byId.map.get(loc.mapId) : GEM_MAP_BY_WK.get(loc.worldKey);
    const area = appMap ? mapGroupName(appMap) : monsterAreaForWorldKey(loc.worldKey);
    if (area) areas.add(area);
  }
  if (!areas.size) {
    for (const loc of [...verifiedLocs, ...inferredLocs]) {
      const area = monsterAreaForWorldKey(loc.world_key || loc.map_world_key);
      if (area) areas.add(area);
    }
  }
  if (!areas.size) {
    for (const loc of m.verified_map_locations || []) {
      const area = monsterAreaForWorldKey(loc.map_world_key || loc.world_key);
      if (area) areas.add(area);
    }
  }
  const info = {
    areas: [...areas].sort((a, b) => a.localeCompare(b)),
    hasVerified: native.length > 0 || (m.verified_map_locations || []).length > 0 || verifiedLocs.length > 0,
    hasInferred: inferredLocs.length > 0,
  };
  MONSTER_REGION_INFO.set(key, info);
  return info;
}

function monsterAreas(m) {
  return monsterRegionInfo(m).areas;
}

function monsterRegionOf(m) {
  const areas = monsterAreas(m);
  return areas.length ? areas : [MONSTER_REGION_UNKNOWN];
}

function monsterRegionActive() {
  return currentSection === "monsters" && monsterSubView === "monsters"
    && !filters.search.trim() && !filters.f1 && !filters.f2 && !filters.verifiedSpawnsOnly;
}

function monsterInRegion(m, area) {
  const areas = monsterAreas(m);
  if (area === MONSTER_REGION_UNKNOWN) return areas.length === 0;
  return areas.includes(area);
}

function monsterRegionGroups(list) {
  const groups = new Map();
  for (const m of list) {
    for (const area of monsterRegionOf(m)) {
      if (!groups.has(area)) groups.set(area, []);
      groups.get(area).push(m);
    }
  }
  return [...groups.entries()]
    .map(([area, monsters]) => ({ area, monsters }))
    .sort((a, b) => {
      if (a.area === MONSTER_REGION_UNKNOWN) return 1;
      if (b.area === MONSTER_REGION_UNKNOWN) return -1;
      return b.monsters.length - a.monsters.length || a.area.localeCompare(b.area);
    });
}

function monsterRegionCardHtml(group) {
  const { area, monsters } = group;
  const unknown = area === MONSTER_REGION_UNKNOWN;
  const firstMap = unknown ? null : DB.maps.find((mp) => mapGroupName(mp) === area);
  const artSrc = firstMap ? mapArtSrc(firstMap) : null;
  const art = artSrc
    ? `<img class="region-artimg" src="${artSrc}" alt="" loading="lazy" onerror="this.style.display='none'">`
    : `<span class="map-art-placeholder">${unknown ? "No confirmed map location" : "Region preview unavailable"}</span>`;
  const count = monsters.length;
  return `<div class="card region-card monster-region-card" data-act="monster-region" data-area="${esc(area)}" role="button" tabindex="0" aria-label="Open ${esc(area)} monsters">
    <div class="region-artbox">${art}<div class="region-art-shade"></div><div class="region-art-title">${esc(area)}</div></div>
    <div class="region-card-body">
      <div class="region-card-stats"><span><b>${count}</b> monster${count === 1 ? "" : "s"}</span></div>
      <div class="region-card-foot"><span>Open region</span><span>${unknown ? "No map location" : "Grouped by area"}</span></div>
    </div>
  </div>`;
}

function monsterBrowseBarHtml(label, opts = {}) {
  const buttons = [];
  if (opts.showRegions) buttons.push('<button type="button" class="btn sm ghost" data-act="monster-regions">← Regions</button>');
  if (opts.showAll) buttons.push(`<button type="button" class="btn sm ghost" data-act="monster-all">All monsters (${opts.allCount})</button>`);
  return `<div class="browse-bar"><span class="browse-bar-label">${esc(label)}</span>${buttons.length ? `<span class="browse-bar-actions">${buttons.join("")}</span>` : ""}</div>`;
}

function clearMonsterBrowseFilters() {
  filters.search = ""; filters.f1 = ""; filters.f2 = ""; filters.verifiedSpawnsOnly = false;
  const s = document.getElementById("search"); if (s) s.value = "";
  const f1 = document.getElementById("f1"); if (f1) f1.value = "";
  const f2 = document.getElementById("f2"); if (f2) f2.value = "";
  const vst = document.getElementById("verified-spawns-toggle"); if (vst) vst.checked = false;
  _clearFilterCache();
}

function openMonsterRegion(area) {
  if (!area) return;
  monsterRegion = area;
  monsterShowAll = false;
  clearMonsterBrowseFilters();
  render();
  const sv = document.getElementById("section-view");
  if (sv) sv.scrollTop = 0;
}

function showMonsterRegions() {
  monsterRegion = null;
  monsterShowAll = false;
  clearMonsterBrowseFilters();
  render();
  const sv = document.getElementById("section-view");
  if (sv) sv.scrollTop = 0;
}

function showAllMonsters() {
  monsterRegion = null;
  monsterShowAll = true;
  clearMonsterBrowseFilters();
  render();
  const sv = document.getElementById("section-view");
  if (sv) sv.scrollTop = 0;
}

function openMonster(id, mergedView) {
  const m = (mergedView && MERGED_MONSTER_BY_ID.get(Number(id))) || byId.monster.get(id) || byId.monster.get(String(id));
  if (!m) return;
  const rates = m.drop_rates || {};
  const nativeDropSource = isNativeDropSource(m.drop_source);
  const drops = (m.drops || []).map((iid) => {
    const it = byId.item.get(iid); if (!it) return "";
    const rv = rates[String(iid)] != null ? rates[String(iid)] : null;
    const provBadge = dropRateBadgeHtml(rv, nativeDropSource);
    const highlights = itemDropHighlights(it);
    const planningBadges = owned.has(Number(iid)) ? '<span class="badge wishlist-badge">★ Wishlist</span>' : "";
    const highlighted = highlights ? " drop-row--high-value" : "";
    return `<div class="drop-row${highlighted}" data-act="item" data-id="${iid}" style="cursor:pointer">
      <div class="d-thumb">${iconInner("item", iid, false)}</div>
      <div class="drop-item-info">
        <div class="d-name">${esc(it.name)}</div>
        ${(highlights || planningBadges) ? `<div class="drop-context">${highlights}${planningBadges}</div>` : ""}
      </div>
      <span class="badge rarity ${esc(it.rarity)}">${esc(it.rarity)}</span>
      ${provBadge}
    </div>`;
  }).join("");
  const mergedIds = mergedView && Array.isArray(m.merged_ids) && m.merged_ids.length ? m.merged_ids : [id];
  const rawNativeLocs = mergedIds.length > 1
    ? mergedIds.flatMap((mid) => nativeMapsForMonster(mid))
    : nativeMapsForMonster(id);
  // One native map row per world key; merged variants share a map and add
  // their spawn points and division ranges to that row.
  const nativeMapLocs = [];
  const nativeLocByKey = new Map();
  rawNativeLocs.forEach((loc) => {
    const key = loc.worldKey || "";
    const existing = key ? nativeLocByKey.get(key) : null;
    if (!existing) {
      const copy = Object.assign({}, loc, { hit: Object.assign({}, loc.hit) });
      copy.hit.divisions = Array.isArray(loc.hit && loc.hit.divisions) ? loc.hit.divisions.slice() : [];
      if (key) nativeLocByKey.set(key, copy);
      nativeMapLocs.push(copy);
      return;
    }
    existing.hit.spawn_point_count = (Number(existing.hit.spawn_point_count) || 0) + (Number(loc.hit && loc.hit.spawn_point_count) || 0);
    const divs = new Set([...(existing.hit.divisions || []), ...((loc.hit && loc.hit.divisions) || [])].map(Number));
    existing.hit.divisions = [...divs].sort((a, b) => a - b);
  });
  const mergedNote = mergedView && mergedIds.length > 1
    ? `<div class="location-unconfirmed">Merged view: drops and spawn locations cover all ${mergedIds.length} monster IDs with this name, level and grade. Open a map page to see one hall's own drops.</div>`
    : "";
  const combinedMapLocations = nativeMapLocs.length ? [] : [...new Set(m.map_locations || [])];
  const maps = combinedMapLocations.map((x) => {
    const mapId = mapIdByName(x);
    const clickable = mapId ? ` data-act="map" data-id="${mapId}" style="cursor:pointer"` : "";
    const ambiguous = !mapId && mapIdsByName(x).length > 1;
    const title = ambiguous ? ' title="Ambiguous map name — open Maps to choose the exact map"' : "";
    return `<span class="badge" style="margin:0 6px 4px 0"${clickable}${title}>${esc(x)}</span>`;
  }).join("");
  const verifiedMaps = (nativeMapLocs.length ? [] : (m.verified_map_locations || [])).map((loc) => {
    const progress = loc.collection_progress;
    const label = `${loc.map_name_en}${progress ? ` (${progress.join("/")})` : ""}`;
    const mapId = mapIdForLocation(loc) || mapIdByName(loc.map_name_en);
    const clickable = mapId ? ` data-act="map" data-id="${mapId}" style="cursor:pointer"` : "";
    return `<span class="badge evidence-verified" title="Confirmed by Monster Collection screenshot">Verified</span><span class="badge" style="margin:0 6px 4px 0"${clickable}>${esc(label)}</span>`;
  }).join("");

  // --- Verified map/zone wiring from monster_map_complete.json ----------------
  const lookupEntries = mergedIds.map((mid) => MONSTER_MAP_LOOKUP[mid] || {});
  const mmEntry = {
    verified_locations: lookupEntries.flatMap((e) => e.verified_locations || []),
    inferred_locations: lookupEntries.flatMap((e) => e.inferred_locations || []),
  };
  const mmLocations = mmEntry.verified_locations || [];
  const mmLocationRows = mmLocations.map((loc) => mapLocationRowHtml(loc, m, "verified")).join("");
  const nativeLocationRows = nativeMapLocs.map((loc) => {
    const label = `${loc.mapName}${loc.variant ? ` (${loc.variant})` : ""}`;
    const hitMonsterId = loc.hit && loc.hit.monster_id != null ? loc.hit.monster_id : m.id;
    const clickable = loc.mapId ? ` data-act="map" data-id="${loc.mapId}" data-highlight-monster="${hitMonsterId}" style="cursor:pointer"` : "";
    const conflict = (loc.hit.flags || []).includes("field_check_conflict") ? ' <span class="badge map-conflict" title="User field check did not observe this monster; native row is kept with a conflict flag">Field-check conflict</span>' : "";
    const questTarget = (loc.hit.flags || []).includes("quest_target") ? ' <span class="badge map-quest-target" title="Scout quest target: normal field absence fits a quest-only target">Quest target</span>' : "";
    return `<div class="map-location-row"${clickable} style="display:flex;align-items:center;gap:8px;margin:4px 0">
      <span class="badge evidence-native">Native spawn</span><span class="d-name" style="flex:1">${esc(label)}</span><span style="font-size:11px;color:var(--muted)">${loc.hit.spawn_point_count} pt${loc.hit.spawn_point_count === 1 ? "" : "s"} · div ${esc((loc.hit.divisions || []).join(", "))}</span>${questTarget}${conflict}
    </div>`;
  }).join("");
  const nativeLocationBlock = nativeLocationRows.length
    ? `<div class="section-title">Native Map Spawn Locations</div><div class="map-locations-list">${nativeLocationRows}</div>`
    : "";
  const mmLocationBlock = mmLocationRows.length
    ? `<div class="section-title">Verified Map Locations</div><div class="map-locations-list">${mmLocationRows}</div>`
    : "";
  const mmInferredLocations = mmEntry.inferred_locations || [];
  const mmInferredRows = mmInferredLocations.map((loc) => {
    const source = loc.map_index != null ? `Patch map ${loc.map_index}` : "Patch table";
    const div = loc.division_index != null ? ` div ${loc.division_index}` : "";
    const detail = `${source}${div}${loc.spawn_table ? ` · ${esc(loc.spawn_table)}` : ""}${loc.confidence ? ` · ${esc(loc.confidence)}` : ""}`;
    const mapId = mapIdByWorldKey(loc.world_key);
    const clickable = mapId ? ` data-act="map" data-id="${mapId}" style="cursor:pointer"` : "";
    return `<div class="map-location-row"${clickable} style="display:flex;align-items:center;gap:8px;margin:4px 0">
      <span class="badge evidence-inferred" title="Patch table join; medium/low confidence">Inferred</span><span class="d-name" style="flex:1">${esc(loc.region_name || m.name)}</span><span style="font-size:11px;color:var(--muted)">${esc(detail)}</span>
    </div>`;
  }).join("");
  const mmInferredBlock = mmInferredRows.length
    ? `<div class="section-title">Patch-Inferred Map Locations</div><div class="map-locations-list">${mmInferredRows}</div>`
    : "";
  // Location Unconfirmed fallback: live mob with no map entry anywhere.
  const locationUnconfirmed = !isUnreleasedMonster(m)
    && !nativeMapLocs.length
    && !mmLocationRows.length
    && !mmInferredRows.length
    && !(m.verified_map_locations || []).length
    && !(m.map_locations || []).length
    ? `<div class="section-title">Map Location</div><div class="location-unconfirmed">Location Unconfirmed — no verified map or spawn data for this mob at the current Lv.80 cap.</div>`
    : "";
  // ---------------------------------------------------------------------------

  const tracked = Object.keys(rates).length;
  const lootNote = m.zero_loot
    ? `<div class="location-unconfirmed">No drops recorded in the local full drop CSV for this monster ID. This is not proof that the monster drops nothing.</div>`
    : (drops === 0
    ? `<div class="location-unconfirmed">Loot data not yet available for this monster — not confirmed empty. Drops are never copied from similarly named monsters or shared Drop_Group_ID values.</div>`
    : "");
  const profileCardHtml = monsterProfileCardHtml(id, m);
  const html = `
    <button class="btn sm modal-close" data-close aria-label="Close">×</button>
    <div class="monster-card">${profileCardHtml}</div>
    ${mergedNote}
    ${maps ? `<div class="monster-map-row">${maps}</div>` : ""}
    ${verifiedMaps ? `<div class="monster-map-row">${verifiedMaps}</div>` : ""}
    ${nativeLocationBlock}${nativeMapLocs.length ? "" : mmLocationBlock + mmInferredBlock}
    ${lootNote}
    ${!m.zero_loot && drops === 0 ? locationUnconfirmed : ""}
    <div class="section-title">Loot drops (${(m.drops || []).length})${tracked ? ` · ${tracked} with tracked rate` : ""}</div>
    ${drops ? `<div class="drops-list">${drops}</div>` : `<div style="color:var(--muted);font-size:13px">No drops recorded.</div>`}`;
  openModal(html);
}

function fmtK78Number(value) {
  if (value === null || value === undefined) return "—";
  const n = Number(value);
  if (!Number.isFinite(n)) return esc(value);
  if (Number.isInteger(n)) return String(n);
  return String(Number(n.toFixed(3)));
}

function fmtK78Cooldown(ms) {
  const n = Number(ms);
  if (!Number.isFinite(n)) return "—";
  return `${Number((n / 1000).toFixed(3))}s`;
}

function k78SkillHtml(skill, opts) {
  const name = skill.name
    ? esc(skill.name)
    : `Unnamed skill — ${esc(skill.code || skill.index || "?")}`;
  const idText = [skill.index, skill.code]
    .filter((x) => x !== null && x !== undefined && x !== "")
    .map((x) => esc(x)).join(" · ");
  const detail = opts && opts.detail !== undefined ? opts.detail : k84SkillEntry(skill);
  const metaParts = [
    ["Cooldown", fmtK78Cooldown(skill.cooldown_ms)],
    ["SP", fmtK78Number(skill.sp)],
    ["Range", fmtK78Number(skill.range)],
    ["Targets", fmtK78Number(skill.targets)],
    ["Gate Lv", fmtK78Number(skill.gate)],
  ].map(([label, value]) => `<span class="k78-stat"><span>${label}</span><b>${value}</b></span>`);
  const pieceSummary = k84SkillPiecesToMax(detail);
  if (pieceSummary) {
    const breakdown = k84SkillPiecesBreakdown(pieceSummary);
    const pieceTitle = pieceSummary.pieces > 0
      ? `Hero pieces needed to max this skill from Lv 1 to Lv ${pieceSummary.maxLevel}: ${breakdown} = ${pieceSummary.pieces} hero pieces. Local cSkillUpgradeTable values.`
      : `No hero pieces are needed to max this skill from Lv 1 to Lv ${pieceSummary.maxLevel} in the local cSkillUpgradeTable.`;
    metaParts.push(`<span class="k78-stat k84-piece-stat" title="${esc(pieceTitle)}"><span>Hero pieces to max (from Lv 1)</span><b data-k84-pieces-to-max="${pieceSummary.pieces}">${fmtGrouped(pieceSummary.pieces)}</b></span>`);
  }
  const meta = metaParts.join("");
  const abilities = (skill.abilities || []).length
    ? esc((skill.abilities || []).join("; "))
    : "—";
  const firstLevel = detail && Array.isArray(detail.levels) && detail.levels.length ? detail.levels[0].level : 1;
  const readableHtml = detail && detail.readable
    ? `<div class="k84-readable-block">
        <div class="k84-readable-head">
          <span class="k84-readable-title">Skill effect <b data-k84-readable-level>Lv ${esc(firstLevel)}</b></span>
          <span class="k84-readable-note" title="Raw local table values substituted from the selected skill level row; no damage formula is added">raw table values</span>
        </div>
        <p class="k84-skill-readable" data-k84-readable>${k84ReadableHtml(detail.readable)}</p>
        <div data-k84-chips>${k84ValueChipsHtml(detail)}</div>
        <div data-k84-unresolved>${k84UnresolvedHtml(detail.unresolved, "base")}</div>
      </div>`
    : (detail && detail.desc_missing
      ? '<p class="k84-skill-readable k84-missing-line" data-k84-readable>No English description is available for this skill.</p><details class="profile-source"><summary>Data note</summary>No readable English text row for this skill in local K78/K84 skill data.</details>'
      : "");
  return `<article class="k78-skill-card">
    <div class="k78-skill-head">
      <span class="k78-skill-slot" aria-hidden="true">${esc(skill.slot || "—")}</span>
      <div class="k78-skill-title-wrap">
        <div class="k78-skill-name">${name}${skill.name_missing ? ' <span class="k78-missing-inline">name missing</span>' : ""}${k78ElementTagsHtml(k78SkillElements(skill))}</div>
        <div class="k78-id">${idText}${skill.level_count ? ` · ${esc(skill.level_count)} levels` : ""}</div>
      </div>
    </div>
    <div class="k78-skill-stats">${meta}</div>
    ${readableHtml}
    <div class="k78-raw"><span class="k78-raw-label">Raw Lv1</span><code>${abilities}</code></div>
    ${k84LevelSliderHtml(detail, skill.index)}
  </article>`;
}

function k78StanceHtml(stance) {
  const stanceName = stance.name
    ? esc(stance.name)
    : `Unnamed stance — ${esc(stance.code || stance.index || "?")}`;
  const stanceIcon = stance.icon
    ? `<div class="k78-stance-glyph k78-stance-glyph--img" aria-hidden="true"><img src="${esc(stance.icon)}" alt="" loading="lazy" onerror="this.style.display='none';this.nextElementSibling.style.display='block'"><span class="k78-stance-glyph-fallback" style="display:none">✦</span></div>`
    : '<div class="k78-stance-glyph" aria-hidden="true">✦</div>';
  const desc = stance.desc
    ? `<p class="k78-stance-desc">${esc(stance.desc)}</p>`
    : `<p class="k78-stance-desc k78-missing-inline">No description is available for this stance.</p><details class="profile-source"><summary>Data note</summary>${stance.desc_key ? `Text key <code>${esc(stance.desc_key)}</code> is absent from the local text data.` : "No description text row exists in local data."}</details>`;
  const flags = [];
  if (stance.name_missing) flags.push('<span class="badge k78-missing-badge">Name missing</span>');
  if (stance.icon_missing) flags.push('<span class="badge k78-missing-badge" title="No matching stance icon image in static/images/characters/stances">Icon missing</span>');
  if (stance.resource_missing) flags.push('<span class="badge k78-missing-badge" title="No raw cStanceResourceTable row in the local K78 data">Resource data missing</span>');
  const roleRows = stance.role_ratings
    ? [["ATK", stance.role_ratings.atk], ["DEF", stance.role_ratings.def], ["Range", stance.role_ratings.range], ["Support", stance.role_ratings.support], ["CC", stance.role_ratings.cc]]
      .filter(([, value]) => value != null)
    : [];
  const roleHtml = roleRows.length
    ? `<div class="k78-stance-meta k78-role-ratings" title="Role ratings from local cCharacterBasicStatus">${roleRows.map(([label, value]) => `<span>${label} <b>${fmtK78Number(value)}</b></span>`).join("")}</div>`
    : "";
  const passiveDetail = stance.passive ? k84SkillEntry(stance.passive) : null;
  const passiveReadable = passiveDetail && passiveDetail.readable
    ? `<div class="k84-passive-desc">${k84ReadableHtml(passiveDetail.readable)}</div>`
    : "";
  const passive = stance.passive
    ? `<div class="k78-passive"><span>Passive skill</span> <strong>${esc(stance.passive.name || stance.passive.code || "Unnamed")}</strong>${stance.passive.index ? ` <span class="k78-id">(${esc(stance.passive.index)})</span>` : ""}${k78ElementTagsHtml(k78SkillElements(stance.passive))}${passiveReadable}</div>`
    : "";
  const skills = (stance.skills || []).length
    ? `<div class="k78-skill-list">${(stance.skills || []).map((s) => k78SkillHtml(s, { detail: k84SkillEntry(s) })).join("")}</div>`
    : '<div class="k78-empty-note">No active skills are listed for this stance.</div>';
  return `<article class="k78-stance-card">
    <div class="k78-stance-head">
      ${stanceIcon}
      <div class="k78-stance-title-wrap">
        <h4 class="k78-stance-title">${stanceName}${stance.name_missing ? ' <span class="k78-missing-inline">name missing</span>' : ""} <span class="k78-stance-index">${esc(stance.index ?? "—")}</span></h4>
        <div class="k78-stance-meta">
          <span>Range <b>${fmtK78Number(stance.range)}</b></span>
          <span>ASPD <b>${fmtK78Number(stance.aspd)}</b></span>
          <span>MSPD <b>${fmtK78Number(stance.mspd)}</b></span>
          <span>Stance cooldown <b>${fmtK78Number(stance.cooldown)}</b></span>
        </div>
      </div>
    </div>
    ${roleHtml}
    ${desc}
    ${flags.length ? `<div class="k78-stance-flags">${flags.join("")}</div>` : ""}
    ${passive}
    ${skills}
  </article>`;
}

// One stance card is shown at a time. The chosen stance is shared with the compare tool.
function k78StanceBodyHtml(character, stances) {
  const list = Array.isArray(stances) ? stances : [];
  if (!list.length) {
    return `<div class="k78-empty-note"><strong>No stances or skills are available for this hero.</strong> No stance or skill is shown for it.<details class="profile-source"><summary>Data note</summary>No stance or skill rows exist in local K78 data for hero code ${esc(character && character.code)}.</details></div>`;
  }
  const selectedIndex = heroStanceIndex(character, list);
  const stance = list.find((st) => String(st.index) === String(selectedIndex)) || list[0];
  const selector = list.length > 1
    ? `<div class="k78-stance-tabs" role="group" aria-label="Choose a stance">${list.map((st) => {
      const on = String(st.index) === String(selectedIndex);
      const label = st.name ? esc(st.name) : `Unnamed stance — ${esc(st.code || st.index || "?")}`;
      return `<button type="button" class="k78-stance-tab${on ? " active" : ""}" data-act="hero-stance" data-hero-id="${esc(character && character.id)}" data-stance-index="${esc(st.index)}" aria-pressed="${on ? "true" : "false"}" title="Show ${label} skills"><span class="k78-stance-tab-name">${label}</span>${k78ElementTagsHtml(k78StanceElements(st), { titleNote: "element in this stance's local skill text" })}</button>`;
    }).join("")}</div>`
    : "";
  return `${selector}${k78StanceHtml(stance)}`;
}
function selectHeroStance(btn) {
  if (!btn || typeof document === "undefined" || typeof document.querySelector !== "function") return;
  const host = document.querySelector("[data-k78-stance-body]");
  const heroId = btn.getAttribute("data-hero-id") || (host && host.getAttribute ? host.getAttribute("data-hero-id") : "");
  const index = btn.getAttribute("data-stance-index");
  const ch = (DB.characters || []).find((c) => String(c.id) === String(heroId));
  if (!ch) return;
  heroStancePick[heroStanceKey(ch)] = String(index);
  if (host) {
    host.innerHTML = k78StanceBodyHtml(ch, ch.stances || []);
    const next = host.querySelector ? host.querySelector(`[data-act="hero-stance"][data-stance-index="${String(index).replace(/"/g, "\\\"")}"]`) : null;
    if (next && next.focus) next.focus();
  }
}

// aria-expanded owns the profile fold; CSS shows the toggle and hides the body only on phone portrait.
function toggleHeroProfileMore(btn) {
  if (!btn) return;
  btn.setAttribute("aria-expanded", btn.getAttribute("aria-expanded") === "true" ? "false" : "true");
}

function openK78Character(character) {
  const groupKey = characterGroupKey(character);
  const variants = DB.characters
    .filter((c) => characterGroupKey(c) === groupKey)
    .sort(sortCharacterVariants);
  const active = variants.find((v) => String(v.id) === String(character.id)) || character;
  const stances = active.stances || [];
  const gaps = active.gaps || {};
  const heroDetail = DB.heroDetails && DB.heroDetails.heroes ? DB.heroDetails.heroes[active.code] || null : null;
  const heroCostumes = k91HeroCostumesFor(active.code);
  const defaultHeroTab = k84DefaultTab(heroDetail);
  const activeCat = heroCategory(active);
  const catKey = esc(activeCat.key);
  const activeRoster = rosterBadgeText(active);
  const rosterBadge = activeRoster
    ? `<span class="badge k78-roster">${esc(activeRoster)}</span>`
    : '<span class="badge k78-hidden" title="No roster number in the local evidence">Hidden</span>';
  const variantStrip = variants.length > 1
    ? `<div class="k78-variants">
        <div class="k78-variants-head">Variants <span class="k78-variants-count">${variants.length}</span></div>
        <div class="k78-variant-strip">${variants.map((v) => {
          const sel = String(v.id) === String(active.id);
          const vCat = heroCategory(v);
          const vTitle = vCat.label ? `${v.name} · ${vCat.label}` : v.name;
          return `<button type="button" class="k78-variant-btn${sel ? " active" : ""}" data-act="switch-variant" data-id="${esc(v.id)}" title="${esc(vTitle)}" aria-pressed="${sel}">
            <span class="k78-variant-thumb">${characterPortraitHtml(v)}</span>
            <span class="k78-variant-text">
              <span class="k78-variant-name">${esc(v.name)}</span>
              ${vCat.label ? `<span class="k78-variant-cat k78-variant-cat--${esc(vCat.key)}">${esc(vCat.label)}</span>` : ""}
            </span>
          </button>`;
        }).join("")}</div>
      </div>`
    : "";
  const chips = [["Job", active.job], ["Attack", active.attack], ["Gender", active.gender]]
    .map(([label, value]) => `<div class="k78-chip"><div class="k78-chip-label">${label}</div><div class="k78-chip-val${value ? "" : " k78-chip-val--missing"}">${esc(value || "—")}</div></div>`)
    .join("");
  const roleParts = [active.job, active.attack].filter(Boolean);
  let lede;
  if (roleParts.length || active.create_level != null) {
    const unlockText = active.create_level != null ? `unlocks at Lv ${active.create_level}` : "unlock level missing";
    lede = `${roleParts.length ? roleParts.join(" · ") + " · " : ""}${unlockText}`;
  } else {
    lede = "No basic profile row — role and unlock data are missing";
  }
  const bio = active.bio
    ? `<blockquote class="k78-bio">${esc(active.bio).replace(/\n/g, "<br>")}</blockquote>`
    : `<div class="k78-missing-box"><strong>Bio missing.</strong> No English biography text is available for this hero.${active.bio_strkey ? ` <details class="profile-source"><summary>Data note</summary>No text for key <code>${esc(active.bio_strkey)}</code> in local data.</details>` : ""}</div>`;
  const rosterLine = active.roster_number != null
    ? `${activeRoster} ${activeCat.label || "Hero"}; visible in the screenshot roster (#001–#117)`
    : `${activeCat.label || "Hero"}; hidden from the screenshot roster (no roster number in evidence)`;
  const collections = (active.collection_sources || []).length
    ? esc((active.collection_sources || []).join("; "))
    : "—";
  let progressionText = "— (no basic row)";
  if (active.progression) {
    const levels = active.progression.max_levels || [];
    progressionText = levels.length ? `tier max levels ${levels.join(" / ")}` : "present";
    if (active.progression.awakening_group) progressionText += `; awakening group ${active.progression.awakening_group}`;
  }
  const passiveCount = stances.filter((st) => st.passive).length;
  const totals = stances.length
    ? `${stances.length} stance${stances.length === 1 ? "" : "s"} · ${gaps.slots || 0} active skill slot${gaps.slots === 1 ? "" : "s"}${passiveCount ? ` · ${passiveCount} passive skill${passiveCount === 1 ? "" : "s"}` : ""}`
    : "0 stances · 0 active skill slots";
  const gapParts = [];
  const stanceIconGap = Number(gaps.stance_icon ?? 0);
  const stanceResourceGap = Number(gaps.stance_resource ?? 0);
  if (gaps.stances_missing) {
    gapParts.push("no stances or skills are available for this hero");
  } else if (stances.length) {
    if (gaps.stance_desc) gapParts.push(`${gaps.stance_desc} of ${stances.length} stance description${gaps.stance_desc === 1 ? "" : "s"} missing`);
    if (stanceIconGap) gapParts.push(`${stanceIconGap} of ${stances.length} stance icon${stanceIconGap === 1 ? "" : "s"} missing`);
    if (stanceResourceGap) gapParts.push(`${stanceResourceGap} of ${stances.length} resource data row${stanceResourceGap === 1 ? "" : "s"} missing`);
    if (gaps.stance_name) gapParts.push(`${gaps.stance_name} of ${stances.length} stance name${gaps.stance_name === 1 ? "" : "s"} missing`);
    if (gaps.skill_name) gapParts.push(`${gaps.skill_name} of ${gaps.slots || 0} skill name${gaps.skill_name === 1 ? "" : "s"} missing`);
  }
  const gapBanner = gapParts.length
    ? `<div class="k78-gap-banner"><strong>Missing data:</strong> ${esc(gapParts.join("; "))}. Missing does not prove the game has none.</div>`
    : "";
  const heroPieces = k84HeroSkillPiecesSummary(stances);
  const heroPiecesHtml = heroPieces && (heroPieces.skills || heroPieces.skipped)
    ? `<div class="k84-card-note" data-k84-hero-pieces="${heroPieces.pieces}" title="Unique active skills only: a skill shared by two stances is counted once. Passive skills have 1 level and need 0 hero pieces. Local cSkillUpgradeTable values.">${heroPieces.skills
      ? `Hero pieces to max all active skills (from Lv 1): <b>${esc(fmtGrouped(heroPieces.pieces))}</b> (${heroPieces.skills} unique active skill${heroPieces.skills === 1 ? "" : "s"}; passive skills need 0).`
      : "Hero pieces to max all active skills: unavailable."}${heroPieces.skipped ? ` Not counted: ${heroPieces.skipped} active skill${heroPieces.skipped === 1 ? "" : "s"} without local level rows.` : ""}</div>`
    : "";
  const stanceHtml = k78StanceBodyHtml(active, stances);
  const hasArt = Boolean(active.portrait || active.icon);
  const artKey = active.portrait ? active.portrait_asset_key : active.asset_key;
  const artLabel = active.portrait ? "Portrait asset (512×512 local texture)" : "Preview icon asset";
  const assetHtml = hasArt
    ? `<div class="k78-asset"><span>${artLabel}</span> <code>${esc(artKey || "—")}</code></div>`
    : `<div class="k78-missing-box"><strong>No preview portrait.</strong> <code>character_assets_preview.json</code> has no entry for <code>${esc(active.code)}</code>${active.asset_key ? ` (K78 asset key <code>${esc(active.asset_key)}</code>)` : ""}.</div>`;
  const html = `
    <button class="btn sm modal-close" data-close aria-label="Close hero details">×</button>
    <div class="k78-hero-layout">
      <aside class="k78-hero-side">
        <div class="k78-hero-head">
          <div class="char-portrait k78-hero-portrait">${characterPortraitHtml(active)}</div>
          <div class="k78-hero-id">
            <div class="k78-hero-tags">
              <span class="badge k78-cat k78-cat--${catKey}">${esc(activeCat.label || "Hero")}</span>
              ${rosterBadge}
              <span class="badge char-code">${esc(active.code)}</span>
              ${scoutVariantBadgeHtml(variants)}
              ${k78ElementTagsHtml(k78HeroElements(active), { titleNote: "element in this hero's local skill text" })}
            </div>
            <h2 class="k78-hero-name">${esc(active.name)}</h2>
            <div class="k78-hero-lede">${esc(lede)}</div>
          </div>
        </div>
        <div class="k78-hero-more">
          <button type="button" class="k78-hero-more-toggle" data-act="hero-profile-toggle" aria-expanded="false" aria-controls="k78-hero-more-body">Hero profile details</button>
          <div class="k78-hero-more-body" id="k78-hero-more-body">
            ${hasArt ? "" : assetHtml}
            <div class="k78-chips">${chips}</div>
            ${bio}
            <dl class="k78-facts">
              <div><dt>Roster</dt><dd>${esc(rosterLine)}</dd></div>
              <div><dt>Collection source</dt><dd>${collections}</dd></div>
              <div><dt>Progression</dt><dd>${esc(progressionText)}</dd></div>
              <div><dt>Totals</dt><dd>${esc(totals)}</dd></div>
            </dl>
            ${hasArt ? assetHtml : ""}
          </div>
        </div>
      </aside>
      <section class="k78-hero-main">
        ${variantStrip}
        <div class="k84-tabs" role="tablist" aria-label="Hero details">
          ${[["overview", "Overview"], ["stats", "Stats &amp; growth"], ["stances", "Stances &amp; skills"], ...(heroCostumes ? [["costumes", `Costumes <span class="k84-tab-count">${heroCostumes.costumes.length}</span>`]] : [])].map(([tabId, label]) => `<button type="button" class="k84-tab${tabId === defaultHeroTab ? " active" : ""}" role="tab" data-act="hero-tab" data-tab="${tabId}" aria-selected="${tabId === defaultHeroTab ? "true" : "false"}">${label}</button>`).join("")}
        </div>
        <div class="k84-panel" data-panel="overview" role="tabpanel"${defaultHeroTab === "overview" ? "" : " hidden"}>
          ${k84OverviewHtml(active, heroDetail, stances)}
        </div>
        <div class="k84-panel" data-panel="stats" role="tabpanel"${defaultHeroTab === "stats" ? "" : " hidden"}>
          ${k84StatsHtml(active, heroDetail)}
        </div>
        <div class="k84-panel" data-panel="stances" role="tabpanel"${defaultHeroTab === "stances" ? "" : " hidden"}>
          <div class="k78-main-head">
            <h3 class="k78-section-heading">Stances &amp; skills</h3>
            <span class="k78-main-meta">Level slider · readable text · hero pieces</span>
          </div>
          ${heroPiecesHtml}
          ${gapBanner}
          <div class="k78-stance-body" data-k78-stance-body data-hero-id="${esc(active.id)}">${stanceHtml}</div>
        </div>
        ${heroCostumes ? `<div class="k84-panel" data-panel="costumes" role="tabpanel"${defaultHeroTab === "costumes" ? "" : " hidden"}>
          ${k91CostumesPanelHtml(heroCostumes)}
        </div>` : ""}
      </section>
      <div class="k78-source-note">
        Skill cards show readable text for the selected skill level. Move the slider to recalculate substituted values, gate level, SP cost, range, targets and hero pieces from each local skill level row; cooldowns are shown in seconds. Hero pieces start at skill Lv 6; the card total sums upgrade costs from Lv 1 to the skill's max level from local cSkillUpgradeTable. Passive skills have 1 level and need 0 hero pieces.
        Stats, growth, promotion and awakening rows come from local K78/K84 outputs; readable text uses Lv 1 values by default, replaces them with that level's raw local values when the slider moves, and converts ms to seconds only when the template says "seconds". No damage formula is added.
        Hero portraits use local 512×512 <code>IMG_Portrait_PC_*</code> textures; stance icons use exact stance-code matches from local atlas exports. Costume outfits, portrait images and ticket costs come from local K91 outputs when the Costumes tab is shown.
        Full skill levels remain in <code>outputs/k84_hero_details.json</code> and <code>outputs/k78_heroes.json</code>. Missing items mean absent from this local data or asset set, not proof the game has none.
        Element tags come from element words in the local skill text (Fire, Ice, Lightning, Psychic), not from a separate element table. Stance tabs show one stance at a time; the chosen stance also opens in the hero compare tool.
        Source code: <code>${esc(active.code)}</code>.
      </div>
    </div>`;
  openModal(html);
  const panel = $("#modal-panel");
  if (panel) panel.classList.add("modal-panel--hero");
}

function openCharacter(id) {
  const character = DB.characters.find((entry) => String(entry.id) === String(id));
  if (!character) return;
  if (Array.isArray(character.stances)) { openK78Character(character); return; }
  const groupKey = characterGroupKey(character);
  const variants = DB.characters
    .filter((c) => characterGroupKey(c) === groupKey)
    .sort(sortCharacterVariants);
  const active = variants.find((v) => String(v.id) === String(id)) || variants[0];
  const variantCards = variants.map((v) => {
    const sel = String(v.id) === String(active.id);
    return `<button class="variant-card${sel ? " active" : ""}" data-act="switch-variant" data-id="${esc(v.id)}" title="${esc(v.name)}">
      <div class="variant-card-thumb"><img src="${esc(v.icon)}" alt="${esc(v.name)}" loading="lazy" onerror="this.style.display='none'; this.nextElementSibling.style.display='flex'"><span class="portrait-fallback">♙</span></div>
      <div class="variant-card-name">${esc(v.name)}</div>
    </button>`;
  }).join("");
  const html = `
    <button class="btn sm modal-close" data-close aria-label="Close">×</button>
    <div class="m-head">
      <div class="m-thumb char-portrait">
        <img class="portrait" src="${esc(active.icon)}" alt="${esc(active.name)}" loading="lazy" onerror="this.style.display='none'; this.nextElementSibling.style.display='flex'">
        <span class="portrait-fallback">♙</span>
      </div>
      <div>
        <div class="m-title">${esc(active.name)}</div>
        <div class="m-sub">
          <span class="char-code-badge">${esc(active.code)}</span>
          <span class="acq-tag">Pending Cline Data</span>
        </div>
      </div>
    </div>
    <div class="section-title">Variants</div>
    <div class="variant-cards">${variantCards}</div>
    <div class="source-note pending-note">Portrait, code, and client asset reference shown above. Stance, skill, and base-stats data are not yet extracted from the client; recruitment eligibility and character details are pending Cline data.</div>
    <div class="section-title">Client asset reference</div>
    <div class="source-note"><code>${esc(active.asset_key)}</code></div>`;
  openModal(html);
}

function openGameSet(id) {
  const s = gameSetById(id);
  if (!s) return;
  const labelNote = s.label_source === "derived_common_words_from_member_names"
    ? `Name derived from shared member-name words (“${s.label_basis}”, found in ${s.label_coverage}/${s.piece_count} pieces). Local tables have no official set-name field.`
    : s.label_source === "single_member_item_name"
      ? "Single-member set; label is the member item name. Local tables have no official set-name field."
      : "Name derived from the first member item; local tables have no official set-name field.";
  const piecesHtml = (s.pieces || []).map((piece) => {
    const iid = piece.primary_item_id;
    const inDataset = Boolean(byId.item.get(iid) || byId.item.get(String(iid)));
    const ids = (piece.item_ids || []).map((x) => `#${x}`).join(" · ");
    const inner = `<div class="d-thumb">${iconInner("item", iid, true)}</div>
      <div class="d-name">${esc(piece.name)}<div class="gset-piece-ids">${esc(ids)} · ${esc(piece.category || "Equipment")}</div>${equipmentBaseStatsForPieceHtml(piece)}</div>
      ${inDataset ? '<span class="badge">Item details</span>' : '<span class="badge">Not in item dataset</span>'}`;
    return inDataset
      ? `<div class="member-row gset-member" data-act="item" data-id="${esc(iid)}" role="button" tabindex="0" aria-label="Open item details for ${esc(piece.name)}" style="cursor:pointer">${inner}</div>`
      : `<div class="member-row gset-member" title="Item record exists in cItemEquipTable; it is not in gem_loot_finder.json, so no item modal is available.">${inner}</div>`;
  }).join("");
  const bonusHtml = (s.bonuses || []).map((bonus) => {
    const effects = (bonus.effects || []).map((e) => e.display_text || e.hud_text || "").join(" · ");
    const warn = bonus.reachable_by_unique_pieces === false
      ? ` <span class="badge gset-warning-badge" title="This tier is above the ${esc(s.piece_count)} unique piece name${s.piece_count === 1 ? "" : "s"} in cItemEquipTable for this SET_INDEX.">above unique pieces</span>`
      : "";
    return `<div class="set-bonus-row gset-bonus-row"><span class="gset-bonus-tier">${esc(bonus.prefix || `${bonus.set_key} Set -`)}</span> <span class="set-bonus-txt">${esc(effects)}${warn}</span></div>`;
  }).join("");
  const headerTitle = (DB.gameSets && DB.gameSets.labels && DB.gameSets.labels.set_title) || "Set information";
  const effectTitle = (DB.gameSets && DB.gameSets.labels && DB.gameSets.labels.set_effect_title) || "Set effect";
  const rarity = gameSetRarity(s);
  const gradeBadge = rarity
    ? `<span class="badge rarity gset-modal-grade r-${esc(gameSetRarityKey(s))}" title="Gear grade of the pieces in this set">${esc(rarity)}</span> `
    : "";
  const html = `
    <button class="btn sm modal-close" data-close aria-label="Close">×</button>
    <div class="m-head"><div>
      <div class="m-title">${esc(headerTitle)}: ${esc(s.label)} ${gameSetDerivedBadge(s)}</div>
      <div class="m-sub">${gradeBadge}Set ${esc(s.set_index)} · ${esc(s.piece_count)} piece${s.piece_count === 1 ? "" : "s"} · ${esc(s.equip_row_count)} item row${s.equip_row_count === 1 ? "" : "s"}</div>
    </div></div>
    <div class="gset-note">${esc(labelNote)}</div>
    <div class="section-title">Pieces (${esc(s.piece_count)}) · unique item names</div>
    <div class="set-members gset-members">${piecesHtml || '<div style="color:var(--muted);font-size:13px">No member rows in cItemEquipTable.</div>'}</div>
    <div class="section-title">${esc(effectTitle)}</div>
    ${bonusHtml || '<div style="color:var(--muted);font-size:13px">No rows in cItemSetEffectTable for this SET_INDEX.</div>'}
    <div class="source-note">Source: <code>PatchTable_latest.bin</code> · <code>cItemEquipTable</code> SET_INDEX ${esc(s.set_index)} + <code>cItemSetEffectTable</code> SET_KEY ${esc((s.bonus_keys || []).join(" / "))}. Base stats: <code>cItemEquipTable</code> main + static minor slots (K82). Paired item IDs share a name (base + variant); if their stats differ, both variants are shown. Values are raw table values; labels and tier text use local UI strings.</div>
    <div class="m-actions">${gameSetWishlistButton(s)}</div>
  `;
  openModal(html);
}

function syncOpenWishlistButtons() {
  const modal = $("#modal");
  if (!modal || modal.hidden) return;
  const panel = $("#modal-panel");
  if (!panel) return;
  const selector = '[data-act="own"], [data-act="unown"], [data-act="gset-own"], [data-act="gset-unown"]';
  const buttons = typeof panel.querySelectorAll === "function"
    ? [...panel.querySelectorAll(selector)]
    : [panel.querySelector(selector)].filter(Boolean);
  for (const btn of buttons) {
    const act = btn.getAttribute("data-act") || "";
    const isSet = act === "gset-own" || act === "gset-unown";
    const rawId = Number(btn.getAttribute("data-id"));
    const storedId = isSet ? gameSetWishlistStoredId(rawId) : rawId;
    const wished = storedId != null && owned.has(storedId);
    const view = wishlistButtonView(isSet, wished);
    btn.className = view.cls;
    btn.setAttribute("data-act", view.act);
    btn.textContent = view.text;
    btn.setAttribute("aria-pressed", wished ? "true" : "false");
  }
}

function focusWishlistButtonIfGrid(storedId) {
  const modal = $("#modal");
  if (modal && !modal.hidden) return;
  const grid = $("#grid");
  if (!grid || typeof grid.querySelectorAll !== "function") return;
  const setIndex = gameSetWishlistSetIndex(storedId);
  const isSet = setIndex != null;
  const selector = isSet ? '[data-act="gset-own"], [data-act="gset-unown"]' : '[data-act="own"], [data-act="unown"]';
  const displayId = String(isSet ? setIndex : storedId);
  const btn = [...grid.querySelectorAll(selector)].find((el) => String(el.getAttribute("data-id")) === displayId);
  if (btn && typeof btn.focus === "function") btn.focus();
}

async function toggleWishlistValue(storedId) {
  try {
    await api(`/api/state/owned/${storedId}/toggle`, { method: "POST" });
    await refreshState();
    showToast(owned.has(storedId) ? "Added to wishlist" : "Removed from wishlist");
    syncOpenWishlistButtons();
    focusWishlistButtonIfGrid(storedId);
  } catch (e) { showToast("Error: " + e.message, "err"); }
}

async function toggleOwned(id) {
  await toggleWishlistValue(Number(id));
}

async function toggleGameSetWishlist(setId) {
  const storedId = gameSetWishlistStoredId(setId);
  if (storedId == null) return;
  await toggleWishlistValue(storedId);
}

function showToast(msg, type = "ok") {
  const t = $("#toast");
  t.textContent = msg;
  t.className = "toast " + type;
  t.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { t.hidden = true; }, 2600);
}

/* ---------------- App updates (GitHub releases: APK / EXE) ---------------- */
const UPDATE_STATE = {
  runtime: null,
  phase: "idle",
  currentVersion: "",
  result: null,
  downloaded: null,
  progress: null,
  error: "",
  notice: "",
  progressHooked: false,
};

function updateCoreApi() {
  if (typeof window !== "undefined" && window.GemUpdateCore) return window.GemUpdateCore;
  if (typeof GemUpdateCore !== "undefined") return GemUpdateCore;
  return null;
}

function updateWebAssetPlatform() {
  const ua = typeof navigator !== "undefined" && navigator.userAgent ? String(navigator.userAgent) : "";
  return /Android/i.test(ua) ? "android" : "windows";
}

function updateWebAppVersion() {
  const meta = typeof document !== "undefined" && typeof document.querySelector === "function"
    ? document.querySelector('meta[name="app-version"]')
    : null;
  const text = meta && typeof meta.getAttribute === "function" ? meta.getAttribute("content") : "";
  return String(text || "1.2.1").trim();
}

function detectUpdateRuntime() {
  const em = typeof window !== "undefined" ? window.gemminer : null;
  if (em && typeof em.checkForUpdate === "function" && typeof em.downloadUpdate === "function" && typeof em.installUpdate === "function") {
    return {
      platform: "windows",
      getVersion: () => String(em.version || "0.0.0"),
      check: async () => {
        const response = await em.checkForUpdate();
        if (!response || !response.ok) throw new Error((response && response.error) || "Update check failed.");
        return response;
      },
      download: async (asset) => {
        const response = await em.downloadUpdate({ name: asset.name, downloadUrl: asset.downloadUrl, size: asset.size, digest: asset.digest || "" });
        if (!response || !response.ok) throw new Error((response && response.error) || "Update download failed.");
        return response;
      },
      install: async (downloaded) => {
        const response = await em.installUpdate(downloaded.path);
        if (!response || !response.ok) throw new Error((response && response.error) || "Could not open the installer.");
        return response;
      },
    };
  }
  const gem = typeof window !== "undefined" ? window.GemAndroid : null;
  const core = updateCoreApi();
  if (gem && core && typeof gem.getVersionName === "function" && typeof window.__gemAndroidUpdateRequest === "function") {
    return {
      platform: "android",
      getVersion: () => String(gem.getVersionName() || "0.0.0"),
      check: async () => {
        const payload = await window.__gemAndroidUpdateRequest("checkUpdate", [], null, 20000);
        if (payload && payload.status === 404) return core.evaluateRelease(gem.getVersionName(), null, "android");
        if (!payload || !payload.ok) throw new Error((payload && payload.error) || "Update check failed.");
        let release;
        try { release = JSON.parse(payload.body); } catch (e) { throw new Error("GitHub returned an unreadable response."); }
        return core.evaluateRelease(gem.getVersionName(), release, "android");
      },
      download: async (asset, onProgress) => {
        const expectedSize = String(Number(asset.size) || 0);
        const expectedDigest = String(asset.digest || "").replace(/^sha256:/i, "");
        const payload = await window.__gemAndroidUpdateRequest(
          "downloadUpdate",
          [asset.downloadUrl, asset.name, expectedSize, expectedDigest],
          onProgress,
          15 * 60 * 1000
        );
        if (!payload || !payload.ok) throw new Error((payload && payload.error) || "Update download failed.");
        if (Number(asset.size) > 0 && Number(payload.bytes) !== Number(asset.size)) {
          throw new Error("Downloaded file size does not match the release asset.");
        }
        return { path: payload.path || "", fileName: payload.fileName || asset.name, size: Number(payload.bytes) || 0 };
      },
      install: async () => {
        let response;
        try { response = JSON.parse(gem.installUpdate()); } catch (e) { throw new Error("Could not start the Android installer."); }
        if (response && response.permissionRequired) {
          return { permissionRequired: true, message: response.message || "Allow installs from GEM Index, then tap Install update again." };
        }
        if (!response || !response.ok) throw new Error((response && (response.message || response.error)) || "Could not start the Android installer.");
        return response;
      },
    };
  }
  if (core && typeof core.fetchLatestRelease === "function" && typeof fetch === "function") {
    const assetPlatform = updateWebAssetPlatform();
    return {
      platform: "web",
      assetPlatform,
      getVersion: updateWebAppVersion,
      check: async () => {
        const release = await core.fetchLatestRelease({ fetchImpl: fetch });
        const result = core.evaluateRelease(updateWebAppVersion(), release, assetPlatform);
        if (result && result.asset && typeof core.validateAssetUrl === "function") {
          result.asset.downloadUrl = core.validateAssetUrl(result.asset.downloadUrl, assetPlatform);
        }
        result.platform = "web";
        result.assetPlatform = assetPlatform;
        return result;
      },
    };
  }
  return null;
}

function updateVersionText(runtime) {
  try {
    const value = String(runtime.getVersion() || "").replace(/^v/i, "").trim();
    return value || "unknown";
  } catch (e) {
    return "unknown";
  }
}

function formatUpdateBytes(bytes) {
  const core = updateCoreApi();
  if (core && typeof core.formatBytes === "function") return core.formatBytes(bytes);
  const value = Number(bytes) || 0;
  return value > 0 ? (value / (1024 * 1024)).toFixed(1) + " MB" : "0 B";
}

function formatUpdateDate(value) {
  if (!value) return "";
  const date = new Date(value);
  if (isNaN(date.getTime())) return "";
  try { return date.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" }); }
  catch (e) { return date.toISOString().slice(0, 10); }
}

function updatePlatformName(platform) {
  if (platform === "web") return "Web app";
  const core = updateCoreApi();
  if (core && typeof core.platformLabel === "function") return core.platformLabel(platform);
  if (platform === "windows") return "Windows desktop";
  if (platform === "android") return "Android";
  return "App";
}

function appVersionLabel(runtime) {
  const clean = (value) => String(value || "").replace(/^v/i, "").trim();
  if (runtime && typeof runtime.getVersion === "function") {
    const runtimeVersion = clean(updateVersionText(runtime));
    if (runtimeVersion && runtimeVersion !== "unknown" && runtimeVersion !== "0.0.0") return runtimeVersion;
  }
  const em = typeof window !== "undefined" ? window.gemminer : null;
  const emVersion = clean(em && em.version);
  if (emVersion) return emVersion;
  const gem = typeof window !== "undefined" ? window.GemAndroid : null;
  if (gem && typeof gem.getVersionName === "function") {
    try {
      const gemVersion = clean(gem.getVersionName());
      if (gemVersion) return gemVersion;
    } catch (e) { /* use meta fallback */ }
  }
  return updateWebAppVersion();
}

function updateAppVersionDisplay(version) {
  const value = String(version || appVersionLabel()).replace(/^v/i, "").trim() || "unknown";
  if (typeof document === "undefined" || typeof document.querySelectorAll !== "function") return value;
  const nodes = document.querySelectorAll("[data-app-version]");
  for (let i = 0; nodes && i < nodes.length; i++) {
    const node = nodes[i];
    if (!node) continue;
    node.textContent = value;
    if (typeof node.setAttribute === "function") node.setAttribute("title", "App version " + value);
  }
  return value;
}

function initVersionDisplay(runtime) {
  return updateAppVersionDisplay(appVersionLabel(runtime || detectUpdateRuntime()));
}

function initUpdateUi() {
  const btn = document.getElementById("update-btn");
  const runtime = detectUpdateRuntime();
  UPDATE_STATE.runtime = runtime;
  const version = appVersionLabel(runtime);
  if (!btn) return;
  if (!runtime) {
    btn.hidden = true;
    return;
  }
  btn.hidden = false;
  btn.title = `Check for updates (current v${version})`;
  btn.setAttribute("aria-label", `Check for updates, current version ${version}`);
  if (!UPDATE_STATE.progressHooked && typeof window !== "undefined" && window.gemminer && typeof window.gemminer.onUpdateProgress === "function") {
    UPDATE_STATE.progressHooked = true;
    try {
      window.gemminer.onUpdateProgress((progress) => {
        if (UPDATE_STATE.phase !== "downloading" || !progress) return;
        UPDATE_STATE.progress = {
          received: Number(progress.received) || 0,
          total: Number(progress.total) || Number(UPDATE_STATE.result && UPDATE_STATE.result.asset && UPDATE_STATE.result.asset.size) || 0,
        };
        renderUpdateModal();
      });
    } catch (e) { /* progress events are optional */ }
  }
}

function openUpdateModal() {
  const runtime = UPDATE_STATE.runtime || detectUpdateRuntime();
  if (!runtime) return;
  UPDATE_STATE.runtime = runtime;
  if (UPDATE_STATE.phase === "downloading") {
    openModal(updateModalHtml(), "modal-panel--update");
    return;
  }
  UPDATE_STATE.currentVersion = updateVersionText(runtime);
  UPDATE_STATE.result = null;
  UPDATE_STATE.phase = "checking";
  UPDATE_STATE.error = "";
  UPDATE_STATE.notice = "";
  UPDATE_STATE.progress = null;
  openModal(updateModalHtml(), "modal-panel--update");
  runUpdateCheck();
}

function renderUpdateModal() {
  const modal = document.getElementById("modal");
  const panel = document.getElementById("modal-panel");
  if (!modal || modal.hidden || !panel) return;
  if (!panel.querySelector("#update-modal-body")) return;
  panel.innerHTML = updateModalHtml();
}

async function runUpdateCheck() {
  const runtime = UPDATE_STATE.runtime;
  if (!runtime) return;
  UPDATE_STATE.phase = "checking";
  UPDATE_STATE.error = "";
  UPDATE_STATE.notice = "";
  UPDATE_STATE.progress = null;
  renderUpdateModal();
  try {
    const version = updateVersionText(runtime);
    UPDATE_STATE.currentVersion = version;
    const result = await runtime.check();
    if (!result || typeof result !== "object") throw new Error("Update check returned no data.");
    const normalized = Object.assign({}, result);
    normalized.currentVersion = String(normalized.currentVersion || version).replace(/^v/i, "");
    if (normalized.release && normalized.release.version) {
      normalized.release.version = String(normalized.release.version).replace(/^v/i, "");
    }
    UPDATE_STATE.result = normalized;
    UPDATE_STATE.currentVersion = normalized.currentVersion;
    const latest = normalized.release ? normalized.release.version : null;
    if (UPDATE_STATE.downloaded && UPDATE_STATE.downloaded.version !== latest) UPDATE_STATE.downloaded = null;
    UPDATE_STATE.phase = "result";
    renderUpdateModal();
  } catch (e) {
    UPDATE_STATE.error = e && e.message ? e.message : "Update check failed.";
    UPDATE_STATE.result = null;
    UPDATE_STATE.phase = "error";
    renderUpdateModal();
  }
}

function updateProgressInfo(progress, fallbackTotal) {
  const received = Number(progress && progress.received) || 0;
  const total = Number(progress && progress.total) || Number(fallbackTotal) || 0;
  const pct = total > 0 ? Math.max(0, Math.min(100, Math.round((received / total) * 100))) : null;
  if (pct == null) return { pct: null, text: received > 0 ? `${formatUpdateBytes(received)} downloaded` : "Starting download…" };
  return { pct, text: `${pct}% (${formatUpdateBytes(received)} of ${formatUpdateBytes(total)})` };
}

async function startUpdateDownload() {
  const st = UPDATE_STATE;
  const runtime = st.runtime;
  if (!runtime || !st.result || !st.result.release || !st.result.asset) return;
  if (st.phase === "downloading") return;
  const asset = st.result.asset;
  const version = st.result.release.version;
  st.phase = "downloading";
  st.error = "";
  st.notice = "";
  st.progress = { received: 0, total: Number(asset.size) || 0 };
  renderUpdateModal();
  try {
    const downloaded = await runtime.download(asset, (progress) => {
      if (st.phase !== "downloading" || !progress) return;
      st.progress = { received: Number(progress.received) || 0, total: Number(progress.total) || Number(asset.size) || 0 };
      renderUpdateModal();
    });
    st.downloaded = {
      version,
      path: (downloaded && downloaded.path) || "",
      fileName: (downloaded && downloaded.fileName) || asset.name,
      size: (downloaded && downloaded.size) || Number(asset.size) || 0,
    };
    st.progress = null;
    st.phase = "result";
    renderUpdateModal();
    showToast("Update downloaded");
  } catch (e) {
    st.progress = null;
    st.phase = "result";
    st.error = e && e.message ? e.message : "Update download failed.";
    renderUpdateModal();
  }
}

async function startUpdateInstall() {
  const st = UPDATE_STATE;
  const runtime = st.runtime;
  if (!runtime || !st.downloaded) return;
  st.phase = "installing";
  st.error = "";
  st.notice = "";
  renderUpdateModal();
  try {
    const response = await runtime.install(st.downloaded);
    st.phase = "result";
    if (response && response.permissionRequired) {
      st.notice = response.message || "Allow installs from GEM Index, then tap Install update again.";
    } else if (runtime.platform === "windows") {
      st.notice = "The installer is opening. GEM Index will close so the update can finish.";
    } else {
      st.notice = "The Android installer is opening. Follow the on-screen steps to finish the update.";
    }
    renderUpdateModal();
  } catch (e) {
    st.phase = "result";
    st.error = e && e.message ? e.message : "Could not start the installer.";
    renderUpdateModal();
  }
}

function updateNotesText(notes) {
  const text = String(notes || "").trim();
  if (!text) return "No release notes.";
  return text.length > 6000 ? text.slice(0, 6000) + "\n…" : text;
}

function updateNotesInline(escaped) {
  return escaped
    .replace(/`([^`\n]+)`/g, "<code>$1</code>")
    .replace(/\*\*([^*\n]+)\*\*/g, "<strong>$1</strong>");
}

function updateNotesHtml(notes, releaseName) {
  const text = updateNotesText(notes);
  if (text === "No release notes.") return esc(text);
  const lines = text.split(/\r?\n/);
  let start = 0;
  while (start < lines.length && !lines[start].trim()) start++;
  const firstHeading = /^#{1,6}\s+(.*)$/.exec((lines[start] || "").trim());
  if (firstHeading) {
    const id = (value) => String(value || "").trim().replace(/^gem index\s+/i, "").toLowerCase();
    if (id(firstHeading[1]) === id(releaseName)) start++;
  }
  const html = [];
  let inList = false;
  for (let i = start; i < lines.length; i++) {
    const trimmed = lines[i].trim();
    if (!trimmed) {
      if (inList) { html.push("</ul>"); inList = false; }
      continue;
    }
    const heading = /^#{1,6}\s+(.*)$/.exec(trimmed);
    if (heading) {
      if (inList) { html.push("</ul>"); inList = false; }
      html.push(`<div class="update-notes-heading">${updateNotesInline(esc(heading[1]))}</div>`);
      continue;
    }
    const bullet = /^[-*]\s+(.*)$/.exec(trimmed);
    if (bullet) {
      if (!inList) { html.push("<ul class=\"update-notes-list\">"); inList = true; }
      html.push(`<li>${updateNotesInline(esc(bullet[1]))}</li>`);
      continue;
    }
    if (inList) { html.push("</ul>"); inList = false; }
    html.push(`<p>${updateNotesInline(esc(trimmed))}</p>`);
  }
  if (inList) html.push("</ul>");
  return html.join("");
}

function updateModalHtml() {
  const st = UPDATE_STATE;
  const runtime = st.runtime || { platform: "unknown", getVersion: () => "" };
  const platformName = updatePlatformName(runtime.platform);
  const current = st.currentVersion || updateVersionText(runtime) || "unknown";
  const result = st.result;
  const release = result && result.release;
  const asset = result && result.asset;
  const assetPlatform = runtime.assetPlatform || runtime.platform;
  const isWindows = assetPlatform === "windows";
  const isWeb = runtime.platform === "web";
  let html = `<button class="btn sm modal-close" data-close aria-label="Close">×</button><div id="update-modal-body">`;
  html += `<div class="update-head"><div><h3>App Update</h3><p class="update-sub">${esc(platformName)} · current version v${esc(current)}</p></div></div>`;

  if (st.phase === "checking") {
    html += `<div class="update-checking">Checking GitHub for the latest release…</div>`;
  } else if (st.phase === "error") {
    html += `<div class="update-error">${esc(st.error || "Update check failed.")}</div>`;
    html += `<div class="update-actions"><button class="btn sm" type="button" data-act="update-retry">Try again</button><button class="btn sm ghost" type="button" data-close>Close</button></div>`;
  } else if (st.phase === "downloading") {
    const info = updateProgressInfo(st.progress, asset && asset.size);
    html += `<div class="update-status">Downloading ${esc(asset ? asset.name : "update")}…</div>`;
    html += `<div class="update-progress-track"><div class="update-progress-fill" style="width:${info.pct == null ? 8 : info.pct}%"></div></div>`;
    html += `<div class="update-progress-text">${esc(info.text)}</div>`;
  } else if (st.phase === "installing") {
    html += `<div class="update-checking">Opening the installer…</div>`;
  } else if (result) {
    if (!release) {
      html += `<div class="update-status">No release has been published on GitHub yet.</div>`;
      html += `<div class="update-actions"><button class="btn sm" type="button" data-act="update-retry">Try again</button><button class="btn sm ghost" type="button" data-close>Close</button></div>`;
    } else {
      if (result.updateAvailable) {
        html += `<div class="update-status update-status--warn">Version ${esc(release.version)} is available. You have v${esc(current)}.</div>`;
      } else {
        html += `<div class="update-status update-status--ok">You have the latest version (v${esc(current)}).</div>`;
      }
      if (st.notice) html += `<div class="update-status update-status--warn">${esc(st.notice)}</div>`;
      if (st.error) html += `<div class="update-error">${esc(st.error)}</div>`;
      const published = formatUpdateDate(release.publishedAt);
      html += `<dl class="update-meta-grid"><dt>Latest release</dt><dd>v${esc(release.version)}</dd>${published ? `<dt>Published</dt><dd>${esc(published)}</dd>` : ""}</dl>`;
      if (result.updateAvailable) {
        if (!asset) {
          html += `<div class="update-error">This release has no ${isWindows ? "Windows installer (.exe)" : "Android APK (.apk)"} asset yet.</div>`;
          html += `<div class="update-actions"><button class="btn sm" type="button" data-act="update-retry">Check again</button><button class="btn sm ghost" type="button" data-close>Close</button></div>`;
        } else {
          const downloaded = st.downloaded && st.downloaded.version === release.version ? st.downloaded : null;
          html += `<dl class="update-meta-grid"><dt>${isWindows ? "Installer" : "APK"}</dt><dd>${esc(asset.name)}${asset.size ? ` · ${esc(formatUpdateBytes(asset.size))}` : ""}</dd></dl>`;
          if (isWeb) {
            html += `<div class="update-status">Download the ${isWindows ? "Windows installer" : "Android APK"} from GitHub, then run the file to update.</div>`;
            html += `<div class="update-actions"><a class="btn sm update-download-link" href="${esc(asset.downloadUrl)}" target="_blank" rel="noopener">Download ${isWindows ? "installer" : "APK"}</a><button class="btn sm ghost" type="button" data-act="update-retry">Check again</button></div>`;
          } else if (downloaded) {
            html += `<div class="update-status update-status--ok">Update downloaded: ${esc(downloaded.fileName || asset.name)}. Tap Install update to finish.</div>`;
            html += `<div class="update-actions"><button class="btn sm" type="button" data-act="update-install">Install update</button><button class="btn sm ghost" type="button" data-act="update-retry">Check again</button></div>`;
            if (isWindows && downloaded.path) html += `<div class="update-downloaded">Saved to ${esc(downloaded.path)}</div>`;
          } else {
            html += `<div class="update-actions"><button class="btn sm" type="button" data-act="update-download">${st.error ? "Try download again" : "Download update"}</button><button class="btn sm ghost" type="button" data-act="update-retry">Check again</button></div>`;
          }
        }
      } else {
        html += `<div class="update-actions"><button class="btn sm" type="button" data-act="update-retry">Check again</button><button class="btn sm ghost" type="button" data-close>Close</button></div>`;
      }
      if (release.name || release.notes) {
        html += `<div class="update-release-heading">Release notes</div>`;
        html += `<div class="update-release-name">${esc(release.name || "v" + release.version)}</div>`;
        html += `<div class="update-notes">${updateNotesHtml(release.notes, release.name)}</div>`;
      }
    }
  } else {
    html += `<div class="update-status">Press Check for updates to look for a new release.</div>`;
  }
  html += `</div>`;
  return html;
}

/* ---------------- Changelog (shown one time after install) ---------------- */
const APP_CHANGELOG = {
  date: "1 Jan 2027",
  title: "What's new in GEM Index",
  items: [
    "<strong>Hero compare tool:</strong> each stat now shows <span class=\"k84-cmp-eq\">=</span> (blue, equal), <span class=\"k84-cmp-up\">▲</span> (green, higher) or <span class=\"k84-cmp-down\">▼</span> (red, lower) against the other hero. The new Skills &amp; damage section compares one stance per hero, with min and max damage, DPS and slot-by-slot markers.",
    "<strong>DPS footnote:</strong> compare DPS is skill damage ÷ cooldown seconds, with no bonuses, no cooldown reductions, no buffs, no critical hits, no cast time and no extra hits. Skills without a local damage number show a dash.",
    "<strong>Hero sheet and element tags:</strong> stance tabs show one stance at a time, the chosen stance opens in the compare tool, skill level sliders keep their level across stance switches, and Fire, Ice, Lightning and Psychic tags mark elemental skills on cards, sheets and compare.",
    "<strong>Live monster drops:</strong> 537 monsters now use live PatchTable drop pools: 12,808 drop rows across 702 items, and 28 missing drops are added when the app opens.",
    "<strong>Gear rarity colors:</strong> item and gear badges now use six rarity colors: Normal, Magic, Rare, Epic, Legendary and Mythic.",
  ],
  note: "This notice opens once on the first launch after install. Open it again with What's new on the home screen.",
};
let changelogSeenSaved = false; // true after the saved user state records the first-launch notice
let changelogCheckedThisOpen = false;
function changelogModalHtml() {
  return `<button class="btn sm modal-close" data-close aria-label="Close changelog">×</button>
    <div class="m-title">${esc(APP_CHANGELOG.title)}</div>
    <div class="m-sub">GEM Index ${esc(appVersionLabel())} · ${esc(APP_CHANGELOG.date)}</div>
    <ul class="changelog-list">${APP_CHANGELOG.items.map((item) => `<li>${item}</li>`).join("")}</ul>
    <p class="changelog-note">${esc(APP_CHANGELOG.note)}</p>
    <div class="changelog-actions"><button type="button" class="btn sm" data-close>Close</button></div>`;
}
function openChangelog() {
  if (typeof closeShellPanels === "function") closeShellPanels();
  openModal(changelogModalHtml(), "modal-panel--changelog");
}
function markChangelogSeen() {
  return api("/api/state/changelog-seen", { method: "POST" }).then((s) => {
    if (s && s.changelog_seen === true) changelogSeenSaved = true;
  }).catch(() => {});
}
// The seen flag is saved in user state, so the notice opens only on the first launch after install.
// A failed save leaves the flag unset, so the notice shows again on the next launch.
function maybeShowChangelogOnOpen() {
  if (changelogCheckedThisOpen) return;
  changelogCheckedThisOpen = true;
  if (changelogSeenSaved) return;
  openChangelog();
  markChangelogSeen();
}

/* ---------------- Global click and keyboard delegation ---------------- */
function closeFavoritesForModal() {
  closeShellPanels();
  const favBtn = document.getElementById("top-owned");
  if (favBtn && typeof favBtn.focus === "function") favBtn.focus();
}

function onKeydownDelegate(e) {
  if (handleHeroCompareSearchKeydown(e)) return;
  if (e.key === "Tab") {
    const trapIn = (panel) => {
      if (!panel || typeof panel.querySelectorAll !== "function") return false;
      const items = [...panel.querySelectorAll("button:not([tabindex='-1']), [href], input:not([type='hidden']), select, textarea, [tabindex]:not([tabindex='-1'])")]
        .filter((el) => !el.disabled && el.getAttribute("tabindex") !== "-1" && el.offsetParent !== null);
      if (!items.length) return false;
      const first = items[0], last = items[items.length - 1];
      const active = document.activeElement;
      const inside = typeof panel.contains === "function" && active ? panel.contains(active) : false;
      if (e.shiftKey && (active === first || !inside)) {
        e.preventDefault(); last.focus();
      } else if (!e.shiftKey && (active === last || !inside)) {
        e.preventDefault(); first.focus();
      }
      return true;
    };
    const overlay = document.getElementById("global-search-overlay");
    if (overlay) {
      trapIn(typeof overlay.querySelector === "function" ? overlay.querySelector(".global-search-panel") : null);
      return;
    }
    const modal = $("#modal");
    if (!modal || modal.hidden) return;
    trapIn($("#modal-panel"));
    return;
  }
  if (e.key !== "Enter" && e.key !== " ") return;
  const act = e.target && e.target.closest ? e.target.closest("[data-act]") : null;
  if (!act) return;
  if (act.matches && act.matches("button, a, input, select, textarea, [contenteditable='true']")) return;
  e.preventDefault();
  if (typeof act.click === "function") act.click();
  else if (typeof act.dispatchEvent === "function" && typeof MouseEvent === "function") {
    act.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true }));
  } else onClickDelegate({ target: act, preventDefault() {} });
}

function onClickDelegate(e) {
  const closeBtn = e.target.closest("[data-close]");
  if (closeBtn) { closeModal(); return; }
  if (!(e.target.closest && e.target.closest(".k84-compare-combo"))) closeHeroCompareLists();
  const act = e.target.closest("[data-act]");
  if (!act) return;
  const kind = act.getAttribute("data-act");
  if (kind === "close-global-search") { closeGlobalSearch(); return; }
  if (kind === "open-tools") { openToolsModal(); return; }
  if (kind === "open-changelog") { openChangelog(); return; }
  if (kind === "check-update") { openUpdateModal(); return; }
  if (kind === "update-download") { startUpdateDownload(); return; }
  if (kind === "update-install") { startUpdateInstall(); return; }
  if (kind === "update-retry") { runUpdateCheck(); return; }
  const id = act.getAttribute("data-id");
  if (kind === "clear-filter") clearFilterChip(act.getAttribute("data-filter"));
  else if (kind === "home") navigate("home");
  else if (kind === "home-tool") openHomeTool(act.getAttribute("data-tool") || "");
  else if (kind === "section") navigate(act.getAttribute("data-section"));
  else if (kind === "subview") {
    const subName = act.getAttribute("data-sub");
    if (currentSection === "characters") {
      characterSubView = subName === "collection" ? "collection" : "characters";
      heroCompare.picking = false; heroCompare.picked = [];
    } else if (currentSection === "monsters") monsterSubView = subName;
    else { itemSubView = subName; craftMode = "recipes"; }
    monsterRegion = null;
    monsterShowAll = false;
    clearTopSearch();
    resetFilters();
    if (currentSection === "monsters" && monsterSubView === "farm") filters.sort = "ratio";
    if (currentSection === "monsters" && monsterSubView === "bosses") filters.sort = "level";
    configureToolbar(currentSection);
    render();
  }
  else if (kind === "coll-hero-tab") {
    heroCollectionTab = act.getAttribute("data-tab") === "pets" ? "pets" : "hero";
    render();
  }
  else if (kind === "coll-stat-total") {
    openCollectionStatTotal();
  }
  else if (kind === "open-reference") { openReference(act.getAttribute("data-tab") || ""); }
  else if (kind === "reference-tab") { setReferenceTab(act.getAttribute("data-tab") || ""); }
  else if (kind === "reference-filter") { setReferenceFilter(act.getAttribute("data-filter") || "all"); }
  else if (kind === "reference-show-more") {
    referenceState.limit = referenceLimit() + REFERENCE_PAGE_SIZE;
    refreshReferenceBody();
    const more = document.querySelector('#ref-body [data-act="reference-show-more"]');
    if (more && more.focus) more.focus();
  }
  else if (kind === "coll-pet") {
    openPetDetail(parseInt(id, 10));
  }
  else if (kind === "coll-pet-grade") {
    petGradeFilter = act.getAttribute("data-grade") || "all";
    render();
  }
  else if (kind === "coll-item-tab") {
    itemCollectionTab = act.getAttribute("data-tab") || "attack";
    render();
  }
  else if (kind === "coll-monster-area") selectMonsterArea(act.getAttribute("data-area"));
  else if (kind === "coll-item-status") {
    itemCollectionStatus = act.getAttribute("data-status") === "expired" ? "expired" : "active";
    render();
  }
  else if (kind === "coll-item-craftable") {
    itemCollectionCraftable = !itemCollectionCraftable;
    render();
  }
  else if (kind === "coll-bookmarks-only") {
    collectionBookmarksOnly = !collectionBookmarksOnly;
    render();
  }
  else if (kind === "coll-hide-completed") {
    collectionHideCompleted = !collectionHideCompleted;
    render();
  }
  else if (kind === "coll-reset-progress") { resetCollectionProgress(); }
  else if (kind === "coll-hero-grow-clear") { setHeroGrowValue(act.getAttribute("data-key") || "", 0, 0); }
  else if (kind === "coll-monster-level") {
    const target = monsterCollectionNode(act.getAttribute("data-group"), act.getAttribute("data-monster"));
    if (target.g && target.m) setMonsterLevelPrefix(target.g, target.m, parseInt(act.getAttribute("data-level"), 10));
  }
  else if (kind === "coll-monster-done") {
    const target = monsterCollectionNode(act.getAttribute("data-group"), act.getAttribute("data-monster"));
    if (target.g && target.m) setMonsterAllLevels(target.g, target.m);
  }
  else if (kind === "coll-toggle") {
    toggleCollection(act.getAttribute("data-list") || "owned", act.getAttribute("data-key") || "", act.getAttribute("data-reopen-pet"));
  }
  else if (kind === "item") {
    if (act.closest && act.closest("#favorites-panel")) closeFavoritesForModal();
    openItem(parseInt(id, 10));
  }
  else if (kind === "craft") openCraft(id);
  else if (kind === "crafted-item") openCraftedItem(id);
  else if (kind === "craft-mode") {
    craftMode = act.getAttribute("data-mode") === "items" ? "items" : "recipes";
    clearTopSearch();
    resetFilters();
    configureToolbar("items");
    render();
  }
  else if (kind === "monster") openMonster(parseInt(id, 10), act.getAttribute("data-merged") === "1");
  else if (kind === "character") {
    if (currentSection === "characters" && heroCompare.picking) pickHeroForCompare(id);
    else openCharacter(id);
  }
  else if (kind === "hero-compare-toggle") toggleHeroCompareMode();
  else if (kind === "hero-compare-select") pickHeroForCompare(id);
  else if (kind === "hero-compare-pick-clear") clearHeroComparePick(id);
  else if (kind === "hero-compare-open-list") {
    const input = k84CompareComboInput(k84CompareComboFrom(act));
    if (input) {
      if (document.activeElement === input) openHeroCompareList(input);
      if (input.focus) input.focus();
    }
  }
  else if (kind === "hero-compare-option") chooseHeroCompareOption(act);
  else if (kind === "hero-compare-mode") setHeroCompareMode(act.getAttribute("data-mode"));
  else if (kind === "hero-compare-swap") swapHeroCompare();
  else if (kind === "hero-compare-stance") setHeroCompareStance(act.getAttribute("data-slot"), act.getAttribute("data-index"));
  else if (kind === "hero-stance") selectHeroStance(act);
  else if (kind === "hero-profile-toggle") toggleHeroProfileMore(act);
  else if (kind === "hero-tab") switchHeroTab(act);
  else if (kind === "toggle-ladder") toggleK85Ladder(act);
  else if (kind === "k85-tab") setK85EnhanceTab(act.getAttribute("data-tab") || "");
  else if (kind === "goto-enhance") {
    closeModal();
    const tab = act.getAttribute("data-tab");
    navigate("items", () => {
      itemSubView = "enhance";
      k85EnhanceTab = K85_ENHANCE_TABS.includes(tab) ? tab : "ladders";
    });
    if (typeof window !== "undefined" && typeof window.scrollTo === "function") window.scrollTo(0, 0);
    focusSectionHeading();
  }
  else if (kind === "switch-variant") openCharacter(id);
  else if (kind === "map") {
    openMap(id);
    const highlightMonster = act.getAttribute("data-highlight-monster");
    if (highlightMonster) highlightMapMonster(highlightMonster);
  }
  else if (kind === "region") openRegion(act.getAttribute("data-area"));
  else if (kind === "monster-region") openMonsterRegion(act.getAttribute("data-area"));
  else if (kind === "monster-regions") showMonsterRegions();
  else if (kind === "monster-all") showAllMonsters();
  else if (kind === "items-show-more") {
    itemPageLimit += ITEM_PAGE_SIZE;
    render();
    const more = document.querySelector('#grid [data-act="items-show-more"]');
    if (more && more.focus) more.focus();
    else focusSectionHeading();
  }
  else if (kind === "item-cat") {
    filters.f1 = act.getAttribute("data-f1") || "";
    filters.f2 = act.getAttribute("data-f2") || "";
    const f1El = document.getElementById("f1"); if (f1El) f1El.value = filters.f1;
    const f2El = document.getElementById("f2"); if (f2El) f2El.value = filters.f2;
    render();
  }
  else if (kind === "toggle-map-monster") toggleMapMonster(act);
  else if (kind === "toggle-k50-monster") toggleK50Monster(act);
  else if (kind === "highlight-map-monster") { highlightMapMonster(act.getAttribute("data-id")); revealMapPreview(); }
  else if (kind === "map-jump") jumpToMapSection(act.getAttribute("data-target"));
  else if (kind === "map-exit") openMapExit(id);
  else if (kind === "map-waypoint") toggleMapWaypoint(act);
  else if (kind === "map-waypoint-close") clearMapWaypoint(true);
  else if (kind === "map-back") mapGoBack();
  else if (kind === "highlight-map-marker") {
    const regionLabel = act.getAttribute("data-label") || "";
    if (regionLabel) highlightMapMonsterIds(act.getAttribute("data-monster-ids"), regionLabel);
    else highlightMapMonster(act.getAttribute("data-monster-ids"));
    revealMapPreview();
  }
  else if (kind === "clear-map-highlight") clearMapHighlight();
  else if (kind === "toggle-k50-item") toggleK50Item(act);
  else if (kind === "show-all-map-monsters") toggleMapShowAll("monsters", act);
  else if (kind === "show-all-map-items") toggleMapShowAll("items", act);
  else if (kind === "map-item-type") setMapItemType(act.getAttribute("data-type") || "all");
  else if (kind === "gset") {
    if (act.closest && act.closest("#favorites-panel")) closeFavoritesForModal();
    openGameSet(id);
  }
  else if (kind === "own" || kind === "unown") toggleOwned(parseInt(id, 10));
  else if (kind === "gset-own" || kind === "gset-unown") toggleGameSetWishlist(parseInt(id, 10));
  else if (kind === "farm-here") { showFarmForMap(id); }
  else if (kind === "clear-farm-map") { clearFarmMapFilter(); }
  else if (kind === "farm-mode") {
    farmMode = act.getAttribute("data-mode") === "item" ? "item" : "exp";
    filters.sort = farmMode === "item" ? "drop" : "ratio";
    _clearFilterCache();
    configureToolbar("monsters");
    render();
    refreshFilterUi();
  }
  else if (kind === "farm-window-radius") {
    const radius = parseInt(act.getAttribute("data-radius"), 10);
    if (FARM_WINDOW_RADII.includes(radius)) farmWindowRadius = radius;
    _clearFilterCache();
    render();
    refreshFilterUi();
  }
  else if (kind === "goto") { closeModal(); navigate(id); }
}

function onInputDelegate(e) {
  const el = e && e.target;
  if (!el || !el.getAttribute) return;
  const kind = el.getAttribute("data-act");
  if (el.getAttribute("data-k84-level-input") != null) updateK84HeroLevelCalc(el);
  else if (el.getAttribute("data-k78-exp-input") != null) updateK78ExpCalculator(el);
  else if (el.getAttribute("data-k84-compare-level-input") != null) updateHeroCompareLevel(el);
  if (kind === "k85-slider") updateK85Slider(el);
  else if (kind === "k84-slider") updateK84Slider(el);
  else if (kind === "coll-hero-grow-hero") updateCollHeroGrowSlider(el);
  else if (kind === "hero-compare-search") filterHeroCompareCombo(el, false);
  else if (kind === "map-item-search") applyMapItemFilter();
  else if (kind === "reference-search") filterReferenceSearch(el.value);
}

function updateK85Slider(input) {
  const wrap = input && input.closest ? input.closest(".k85-slider") : null;
  if (!wrap) return;
  const stepNo = Math.max(0, Number(input.value) || 0);
  const valueText = stepNo <= 0 ? "Base" : `+${stepNo}`;
  const valueEl = wrap.querySelector("[data-k85-value]");
  if (valueEl) valueEl.textContent = valueText;
  if (input.setAttribute) input.setAttribute("aria-valuetext", valueText);
  const panel = wrap.querySelector("[data-k85-panel]");
  if (!panel) return;
  const data = k85Data();
  const ladder = data ? (data.ladders || {})[String(wrap.getAttribute("data-rein"))] : null;
  const proIndex = Number(wrap.getAttribute("data-rate")) || 0;
  const priceIndex = Number(wrap.getAttribute("data-price")) || 0;
  panel.innerHTML = k85StepPanelHtml(ladder, proIndex, stepNo, priceIndex);
}

function updateK84Slider(input) {
  const wrap = input && input.closest ? input.closest(".k84-level-slider") : null;
  if (!wrap) return;
  const level = Number(input.value) || 1;
  const valueEl = wrap.querySelector("[data-k84-value]");
  if (valueEl) valueEl.textContent = `Lv ${level}`;
  wrap.querySelectorAll("[data-k84-level-pane]").forEach((pane) => {
    pane.hidden = Number(pane.getAttribute("data-k84-level-pane")) !== level;
  });
  const skillIndex = wrap.getAttribute ? wrap.getAttribute("data-skill-index") : null;
  if (skillIndex) heroSkillLevelPick[String(skillIndex)] = level;
  const detail = skillIndex ? k84SkillEntry({ index: skillIndex }) : null;
  const lv = detail ? k84LevelByNumber(detail, level) : null;
  const first = detail && Array.isArray(detail.levels) && detail.levels.length ? detail.levels[0] : null;
  if (input.setAttribute) {
    const pieces = lv ? k84SkillPiecesAtLevel(level) : null;
    const aria = lv
      ? `Level ${level}, gate level ${lv.req}, SP cost ${lv.sp}, range ${lv.range}, targets ${lv.targets}${pieces === null ? "" : `, hero pieces ${pieces}`}`
      : `Level ${level}`;
    input.setAttribute("aria-valuetext", aria);
  }
  const card = wrap.closest ? wrap.closest(".k78-skill-card") : null;
  if (!card || !detail || !lv || !first) return;
  const levelLabel = card.querySelector("[data-k84-readable-level]");
  if (levelLabel) levelLabel.textContent = `Lv ${level}`;
  const readableEl = card.querySelector("[data-k84-readable]");
  if (readableEl) {
    if (lv.readable) {
      readableEl.classList.remove("k84-missing-line");
      readableEl.innerHTML = k84ReadableHtml(lv.readable);
    } else if (detail.desc_missing) {
      readableEl.innerHTML = "No English description for this skill in local K78/K84 text data.";
    }
  }
  const chipsEl = card.querySelector("[data-k84-chips]");
  if (chipsEl) {
    chipsEl.innerHTML = k84ValueChipsHtml(
      { substitutions: lv.substitutions || [] },
      { baseline: first.substitutions || [], compare: true }
    );
  }
  const unresolvedEl = card.querySelector("[data-k84-unresolved]");
  if (unresolvedEl) unresolvedEl.innerHTML = k84UnresolvedHtml(lv.unresolved || [], "level");
}

/* ---------------- K74 search, adapters and favorites ---------------- */
// Search, adapters, reduced motion and favorites UI live in static/js/search.js
// (loaded after this file).

/* ---------------- K74: Angelus Ring regression fixture ---------------- */
// Angelus Ring (Item_ID 4010840003) is used as a targeted item-detail test fixture.
// No special-casing needed; standard item detail handles it.
// Test: verify item exists in dataset and opens correctly.

