/* =========================================================================
   Loot Companion - front-end logic
   Loads the static loot dataset + user state from the FastAPI backend,
   renders the 4-card Collection Home hub and the Hero / Item / Monster /
   World & Maps section views and detail modals. No frameworks.
   ========================================================================= */
"use strict";

const DB = { items: [], monsters: [], characters: [], maps: [], monster_codex: [], stats: {}, monsterMap: null, heroDataMode: "preview", crafting: null, gameSets: null, equipmentBaseStats: null, monsterProfiles: null, heroDetails: null, enhancement: null, farmFinder: null, fieldBosses: null, craftedItems: null };
const byId = { item: new Map(), monster: new Map(), map: new Map() };
const monsterByName = new Map(); // name -> first monster (drop sources reference by name)
const monstersByName = new Map(); // name -> [monster, ...] for accurate per-item drop rates
let monsterView = [];            // deduped + merged monster list for the Monsters tab
const owned = new Set();
let currentSection = "home";     // home | characters | items | monsters | maps
let itemSubView = "items";       // items | crafting | sets | enhance (inside Item Collection)
let monsterSubView = "monsters"; // monsters | farm | bosses (inside Monsters)
let farmLevel = 80;              // Farm finder level input; level window is ±5
let farmMapFilter = null;        // { id, worldKey, name } set by "Farm here" on a map
let craftMode = "recipes";       // recipes | items (inside Crafting)
let toastTimer = null;
const ZONE_ART = {}; // world_key -> {file,...}  per-zone 512x512 map tiles (zone_maps.json)
let lastFocused = null;          // element that had focus before modal opened
let searchDebounceTimer = null;  // debounce timer for search input
let monsterRegion = null;        // selected monster region group; null = region index
let monsterShowAll = false;      // true = all monsters flat list (secondary choice)
let ICON_AVAILABILITY = null;    // {items:Set, monsters:Set} from icon_availability.json
let heroCompare = { a: null, b: null, mode: "base", picking: false, picked: [] }; // compared hero ids, Base/Max toggle, and compare-mode card selection

// monster_map_complete.json lookups (built at boot, never mutates source files)
const MONSTER_MAP_LOOKUP = {};   // monster_id -> { verified_locations[], drops[], level, is_target, ... }
const MAP_CLASSIFICATION = {};   // world_key -> { no_monsters, classification, map_name_en, area_name_en, ... }
const MAP_META = {};             // world_key -> flat map metadata incl. canonical monster_ids/variants
const WORLD_MONSTER_IDS = {};    // world_key -> Set(canonical monster ids)
const GEM_MAP_BY_WK = new Map(); // world_key -> gem_loot_finder map entry (counts/images)
const K68_BY_WORLD_KEY = {};     // world_key -> { map_index, authority, total_verified, spawns[] } (K68 PatchTable verified spawns)

const filters = {
  search: "", f1: "", f2: "", f3: "", sort: "name",
  showZero: false, showCodex: true, verifiedSpawnsOnly: false, droppableOnly: false,
  mapLevelMin: "", mapLevelMax: "", hasBoss: false,
};
const RARITY_RANK = { Normal: 1, Magic: 2, Rare: 3, Epic: 4, Legendary: 5, Mythic: 6 };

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
    showZero: filters.showZero, showCodex: filters.showCodex,
    verifiedSpawnsOnly: filters.verifiedSpawnsOnly, droppableOnly: filters.droppableOnly,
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
  maps: "World & Maps",
};

// English display-name overrides for maps whose localized name is missing or
// untranslated in the source data. Kept out of the canonical JSON files.
const MAP_NAME_OVERRIDES = {
  WORLD_COLONYWAR_01: "Colony War",
};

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
  const src = kind === "monster" ? `/boss_icons/${id}.png` : `/loot_icons/items/${id}.png`;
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
    ...(s.piece_names || (s.pieces || []).map((p) => p.name)),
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
  return `<span class="badge gset-badge" title="Set ${esc(gs.set_index)} · ${esc(gs.official_name ? "official name" : "derived label; no official set-name field")}">${esc(gs.label)}${derived} · ${esc(gs.piece_count)}pc</span>`;
}

function gameSetSectionHtml(itemId) {
  const gs = gameSetForItem(itemId);
  if (!gs) return "";
  const rows = (gs.bonuses || []).map((bonus) =>
    `<div class="gset-bonus-row"><span class="gset-bonus-tier">${esc(bonus.prefix || `${bonus.set_key} Set -`)}</span> <span>${esc((bonus.effects || []).map((e) => e.display_text || e.hud_text || "").join(" · "))}</span></div>`
  ).join("");
  return `<div class="section-title">Equipment set</div>
    <div class="gset-inline" data-act="gset" data-id="${esc(gs.set_index)}" role="button" tabindex="0" aria-label="Open set ${esc(gs.set_index)} ${esc(gs.label)}">
      <div class="gset-inline-head"><span class="d-name">Set ${esc(gs.set_index)} · ${esc(gs.label)} ${gameSetDerivedBadge(gs)}</span><span class="badge">${esc(gs.piece_count)} piece${gs.piece_count === 1 ? "" : "s"}</span></div>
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
  const firstAbilities = first.abilities || [];
  const panes = levels.map((lv, idx) => {
    const values = (lv.abilities || []).map((a) => {
      const slot = a[0];
      const code = a[1];
      const vals = (a[2] || []).map((x) => (x === null || x === undefined ? "—" : fmtGrouped(x))).join(" / ");
      const delta = idx === 0 || String(code || "").toUpperCase() === "NONE" ? "" : k84AbilityDeltaHtml(a, firstAbilities, first.level, lv.level);
      return `<div class="k84-level-ability"><span class="k84-level-slot">S${esc(slot)}</span> ${esc(code || "—")} <span class="k84-level-vals">${esc(vals)}</span>${delta}</div>`;
    }).join("");
    return `<div class="k84-level-pane" data-k84-level-pane="${esc(lv.level)}"${idx === 0 ? "" : " hidden"}>
      <div class="k84-level-facts">
        <span>Level <b>${esc(lv.level)}</b></span>
        <span title="Character level needed to unlock this skill level">Gate Lv <b>${esc(lv.req)}</b>${k84FactDeltaHtml("Gate Lv", first.level, first.req, lv.req)}</span>
        <span title="Skill points spent at this level">SP cost <b>${esc(lv.sp)}</b>${k84FactDeltaHtml("SP cost", first.level, first.sp, lv.sp)}</span>
        <span>Range <b>${esc(lv.range)}</b>${k84FactDeltaHtml("Range", first.level, first.range, lv.range)}</span>
        <span>Targets <b>${esc(lv.targets)}</b>${k84FactDeltaHtml("Targets", first.level, first.targets, lv.targets)}</span>
      </div>
      <div class="k84-level-abilities">${values || '<span class="k84-level-vals">—</span>'}</div>
    </div>`;
  }).join("");
  const skillAttr = skillIndex !== null && skillIndex !== undefined ? ` data-skill-index="${esc(skillIndex)}"` : "";
  const firstAria = `Level ${first.level}, gate level ${first.req}, SP cost ${first.sp}, range ${first.range}, targets ${first.targets}`;
  return `<div class="k84-levels k84-level-slider" data-k84-slider${skillAttr}>
    <div class="k84-slider-head">
      <span class="k84-slider-label" title="Move the slider to recalculate the readable values and level costs from local skill level rows">Skill level growth</span>
      <b class="k84-slider-value" data-k84-value>Lv ${esc(first.level)}</b>
    </div>
    <input class="k84-range" type="range" min="${esc(first.level)}" max="${esc(last.level)}" step="1" value="${esc(first.level)}" data-act="k84-slider" aria-label="Skill level from ${esc(first.level)} to ${esc(last.level)}" aria-valuetext="${esc(firstAria)}">
    <div class="k84-range-scale" aria-hidden="true"><span>Lv ${esc(first.level)}</span><span>Lv ${esc(last.level)}</span></div>
    <div class="k84-level-panel">${panes}</div>
  </div>`;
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
      ${firstTier && statTiles ? `<div class="k84-mini-stats">${statTiles}</div><div class="k84-card-note">Lv 1 table values for tier 1.${tiers > 1 ? " Tier 2 base stats and growth are in Stats &amp; growth." : ""}</div>` : '<div class="k84-missing-line">No cCharacterLevelTable stats exist for this hero in local data.</div>'}
      <button type="button" class="btn sm ghost k84-tab-link" data-act="hero-tab" data-tab="stats">Open Stats &amp; growth →</button>
    </section>
    <section class="k84-overview-card">
      <div class="k84-card-head"><h4>Stances &amp; skills</h4><span class="badge">${esc(stances.length)} stance${stances.length === 1 ? "" : "s"}</span></div>
      <div class="k84-mini-stats">
        <div class="k84-mini-stat"><span>Active slots</span><b>${esc(gaps.slots || 0)}</b></div>
        <div class="k84-mini-stat"><span>Passive skills</span><b>${esc(passiveCount)}</b></div>
        <div class="k84-mini-stat"><span>Readable skills</span><b>${esc(readableCount)}</b></div>
      </div>
      <div class="k84-card-note">Readable text uses raw local ability values (Lv 1 by default; move a skill's level slider to recalculate it and the level costs). Time converts ms → seconds only when the template says “seconds”.</div>
      <button type="button" class="btn sm ghost k84-tab-link" data-act="hero-tab" data-tab="stances">Open Stances &amp; skills →</button>
    </section>
    <section class="k84-overview-card">
      <div class="k84-card-head"><h4>Progression</h4><span class="badge">${maxLevels.length ? `Max Lv ${esc(maxLevels.join(" / "))}` : "No stat rows"}</span></div>
      <div class="k84-kv"><span>Max levels</span><b>${maxLevels.length ? esc(maxLevels.join(" / ")) : "—"}</b></div>
      <div class="k84-kv"><span>Awakening group</span><b>${heroDetail && heroDetail.awakening_group != null ? esc(heroDetail.awakening_group) : "—"}</b></div>
      <div class="k84-kv"><span>Profile unlock</span><b>${active.create_level != null ? `Lv ${esc(active.create_level)}` : "—"}</b></div>
      <div class="k84-kv"><span>Roster</span><b>${esc(rosterBadgeText(active) || "Hidden / no roster row")}</b></div>
      <div class="k84-card-note">${heroDetail ? "Progression rows come from local K78/K84 tables." : "No progression rows exist for this hero code; no values were copied from another hero."}</div>
    </section>
  </div>`;
}

function k84StatsHtml(active, heroDetail) {
  if (!DB.heroDetails) {
    return `<div class="k84-missing-box"><strong>Hero details export not loaded.</strong> Run <code>data/research/k84_hero_details_pipeline/build_k84_hero_details.py</code> and <code>build_k84_web.py</code>; base stats and readable skills stay unavailable until then.</div>`;
  }
  if (!heroDetail || !Array.isArray(heroDetail.tiers) || !heroDetail.tiers.length) {
    return `<div class="k84-missing-box"><strong>Base stats and growth unavailable.</strong> No <code>cCharacterLevelTable</code> row exists for hero code <code>${esc(active.code)}</code>${active.character_index != null ? ` (character index ${esc(active.character_index)})` : ""} in local data. Missing does not prove the game has none; no values were copied from another hero.</div>`;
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
    : '<div class="k84-card-note">No awakening add-stat rows in local data for this hero.</div>';
  return `<div class="k84-stats-head"><div><h3 class="k78-section-heading">Base stats &amp; growth</h3><div class="k78-main-meta">cCharacterLevelTable tier rows · raw values · growth = LEVELUP_* per level</div></div><button type="button" class="btn sm ghost" data-act="hero-tab" data-tab="stances">Stances &amp; skills →</button></div>
    ${tierCards}
    <section class="k84-tier-card">
      <div class="k84-card-head"><h4>Promotion</h4><span class="badge">${(heroDetail.promotion || []).length} row${(heroDetail.promotion || []).length === 1 ? "" : "s"}</span></div>
      <div class="k84-promo-list">${promoRows || '<div class="k84-card-note">No cCharacterPromotionTable rows for this hero type.</div>'}</div>
    </section>
    <section class="k84-tier-card">
      <div class="k84-card-head"><h4>Awakening add stats</h4><span class="badge">Group ${esc(heroDetail.awakening_group ?? "—")}</span></div>
      ${awakenHtml}
    </section>
    <div class="k78-source-note">Base stats, growth, promotion and awakening rows come from local K78 progression tables joined by CHARACTER_INDEX / CHARACTER_TYPE / group. Missing values mean no local row exists; they are not invented zeros. <button type="button" class="k85-linklike" data-act="hero-tab" data-tab="stances">Show stances &amp; skills</button>.</div>`;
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
  if (bar) bar.hidden = currentSection !== "characters";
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
  if (grid) grid.classList.toggle("grid--compare-mode", currentSection === "characters" && Boolean(heroCompare.picking));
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

function k84CompareStatsHtml(heroDetail, mode) {
  if (!DB.heroDetails) {
    return '<div class="k84-missing-box"><strong>Hero details export not loaded.</strong> Stats are unavailable until the K84 builders run.</div>';
  }
  const base = k84HeroBaseStats(heroDetail);
  if (!base) {
    return '<div class="k84-missing-box"><strong>No local cCharacterLevelTable stats.</strong> No values were copied from another hero.</div>';
  }
  const current = mode === "max" ? k84HeroMaxStats(heroDetail) : base;
  if (!current) {
    return '<div class="k84-missing-box"><strong>Max-level calculation unavailable.</strong> No local promotion max-level row exists for this hero.</div>';
  }
  const tiles = k84StatFields().map((f) => {
    const val = current.stats ? current.stats[f.key] : null;
    const baseVal = base.stats ? base.stats[f.key] : null;
    let sub = "Lv 1 base";
    let title = `${f.label || f.key}: Lv 1 base value from cCharacterLevelTable tier ${Number(current.tier) + 1}`;
    if (mode === "max") {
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
      <b class="k84-compare-stat-value">${fmtGrouped(val)}</b>
      <span class="k84-compare-stat-sub">${esc(sub)}</span>
    </div>`;
  }).join("");
  const tierNo = Number(current.tier) + 1;
  const basis = mode === "max"
    ? `Max Lv ${esc(current.maxLevel)} · Tier ${esc(tierNo)} advanced`
    : `Base · Lv 1 · Tier ${esc(tierNo)}`;
  const formula = mode === "max"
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
  const modeLabel = mode === "max" ? "Max" : "Base";
  return `<article class="k84-compare-card" data-compare-hero="${esc(hero.code)}" data-compare-mode="${esc(modeLabel.toLowerCase())}">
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
    ${k84CompareStatsHtml(detail, mode)}
  </article>`;
}

function k84CompareGridHtml() {
  const sel = k84CompareEnsureSelection();
  const mode = heroCompare.mode === "max" ? "max" : "base";
  if (!sel.a && !sel.b) return '<div class="k84-missing-box">No heroes are loaded.</div>';
  return [sel.a, sel.b].map((hero, idx) => {
    const side = idx === 0 ? "A" : "B";
    return hero
      ? k84CompareCardHtml(hero, mode, side)
      : `<article class="k84-compare-card k84-compare-card--empty"><div class="k84-missing-box">Choose a hero for slot ${side}.</div></article>`;
  }).join("");
}

function k84CompareModeButtonsHtml() {
  const mode = heroCompare.mode === "max" ? "max" : "base";
  return [["base", "Base"], ["max", "Max"]].map(([id, label]) => `<button type="button" class="k84-compare-mode-btn${mode === id ? " active" : ""}" data-act="hero-compare-mode" data-mode="${id}" aria-pressed="${mode === id ? "true" : "false"}" title="${id === "max" ? "Max level with advancement, growth and awakening" : "Lv 1 base stats"}">${label}</button>`).join("");
}

function k84CompareNoteHtml() {
  return "<strong>Base</strong> shows Lv 1 tier 1 base stats. <strong>Max</strong> includes tier 2 advancement, level growth to the promotion max level, and the highest awakening stat row. Awakening rows are treated as stored level totals and are not summed. Max is calculated from local K84 rows; the game's exact formula is not verified.";
}

function openHeroCompare() {
  const sel = k84CompareEnsureSelection();
  const html = `
    <button class="btn sm modal-close" data-close aria-label="Close hero comparison">×</button>
    <div class="k84-compare-modal">
      <div class="k84-compare-head">
        <div>
          <h2 class="k78-hero-name k84-compare-title">Hero comparison</h2>
          <div class="k78-main-meta">Local K84 stats · Base / Max toggle</div>
        </div>
        <div class="k84-compare-actions">
          <div class="k84-compare-mode" role="group" aria-label="Stat level" data-k84-compare-mode-group>${k84CompareModeButtonsHtml()}</div>
          <button type="button" class="btn sm ghost k84-compare-swap" data-act="hero-compare-swap" title="Swap Hero A and Hero B">Swap A/B</button>
        </div>
      </div>
      <div class="k84-compare-pickers">
        ${k84CompareComboHtml("a", sel.a ? sel.a.id : "")}
        ${k84CompareComboHtml("b", sel.b ? sel.b.id : "")}
      </div>
      <div class="k84-compare-note" data-k84-compare-note>${k84CompareNoteHtml()}</div>
      <div class="k84-compare-grid" data-k84-compare-grid>${k84CompareGridHtml()}</div>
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
  grid.innerHTML = k84CompareGridHtml();
  const mode = heroCompare.mode === "max" ? "max" : "base";
  panel.querySelectorAll('[data-act="hero-compare-mode"]').forEach((btn) => {
    const on = btn.getAttribute("data-mode") === mode;
    btn.classList.toggle("active", on);
    btn.setAttribute("aria-pressed", on ? "true" : "false");
  });
  syncHeroCompareInputs();
}

function setHeroCompareMode(mode) {
  heroCompare.mode = String(mode || "").toLowerCase() === "max" ? "max" : "base";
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
  return `${Number(n.toFixed(2))}%`;
}

function k85RateSummaryHtml(rate) {
  if (!rate) return "";
  const parts = [
    `<span class="k85-rate k85-rate--success" title="REIN_PRO ${fmtGrouped(rate.successUnits)} rate units">Success <b>${k85PctText(rate.successPct)}</b></span>`,
    `<span class="k85-rate" title="REIN_DOUBLE_PRO ${fmtGrouped(rate.doubleUnits)} rate units">×2 <b>${k85PctText(rate.doublePct)}</b></span>`,
    `<span class="k85-rate" title="REIN_TRIPLE_PRO ${fmtGrouped(rate.tripleUnits)} rate units">×3 <b>${k85PctText(rate.triplePct)}</b></span>`,
  ];
  if (Number(rate.downUnits) > 0 || Number(rate.doubleDownUnits) > 0) {
    parts.push(`<span class="k85-rate k85-rate--down" title="REIN_DOWN_PRO ${fmtGrouped(rate.downUnits)} · REIN_DOUBLE_DOWN_PRO ${fmtGrouped(rate.doubleDownUnits)} rate units; failure destroys the item">Destroy <b>${k85PctText(rate.downPct)}</b>${Number(rate.doubleDownUnits) > 0 ? ` · ×2 destroy <b>${k85PctText(rate.doubleDownPct)}</b>` : ""}</span>`);
  }
  return `<div class="k85-rates">${parts.join("")}</div>`;
}

function k85StepCardHtml(step, proIndex) {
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
  const hasDestroyRate = rate ? (Number(rate.downUnits) > 0 || Number(rate.doubleDownUnits) > 0) : false;
  const safetyHtml = rate
    ? (hasDestroyRate
      ? '<div class="k85-step-risk">Failure destroys the item.</div>'
      : '<div class="k85-step-safe">Safe step: no destroy rate in this rate set.</div>')
    : "";
  return `<div class="k85-step-card">
      <div class="k85-step-head"><span class="k85-step-no">+${esc(step.step)}</span>${bonusHtml ? `<span class="k85-step-bonus">${bonusHtml}</span>` : ""}</div>
      <div class="k85-step-main">${mainText}</div>
      ${outputsHtml ? `<div class="k85-step-outputs">${outputsHtml}</div>` : '<div class="k85-step-outputs k85-muted">No output item</div>'}
      ${rate ? k85RateSummaryHtml(rate) : ""}
      ${safetyHtml}
    </div>`;
}

function k85BasePanelHtml(ladder) {
  const label = ladder && (ladder.main_label || ladder.main_enum) ? esc(ladder.main_label || ladder.main_enum) : "Main stat";
  return `<div class="k85-step-card k85-step-card--base">
      <div class="k85-step-head"><span class="k85-step-no">Base</span><span class="badge">No enhancement</span></div>
      <div class="k85-step-main">Base item · ${label} gain starts at +1.</div>
      <div class="k85-step-outputs k85-muted">Move the slider from +1 to +15 to see stat gains, materials and rates.</div>
    </div>`;
}

function k85StepPanelHtml(ladder, proIndex, stepNo) {
  if (!ladder || !Array.isArray(ladder.steps) || !ladder.steps.length) return "";
  const n = Number(stepNo);
  if (!n || n <= 0) return k85BasePanelHtml(ladder);
  const row = ladder.steps.find((s) => Number(s.step) === n) || ladder.steps[n - 1];
  return row ? k85StepCardHtml(row, proIndex) : k85BasePanelHtml(ladder);
}

function k85SafeUpTo(proIndex, maxStep) {
  const limit = Math.min(5, Math.max(0, Number(maxStep) || 0));
  if (!Number(proIndex)) return limit;
  const data = k85Data();
  const rates = data ? (data.pro_rates || {})[String(proIndex)] : null;
  if (!rates || !Array.isArray(rates.steps)) return limit;
  for (let n = 1; n <= limit; n++) {
    const rate = k85RateStep(proIndex, n);
    if (rate && (Number(rate.downUnits) > 0 || Number(rate.doubleDownUnits) > 0)) return n - 1;
  }
  return limit;
}

function k85SliderHtml(ladder, proIndex, selectedStep) {
  if (!ladder || !Array.isArray(ladder.steps) || !ladder.steps.length) return "";
  const maxStep = ladder.steps.reduce((m, s) => Math.max(m, Number(s.step) || 0), 0);
  const raw = selectedStep === null || selectedStep === undefined ? 1 : Number(selectedStep);
  const initial = Number.isFinite(raw) ? Math.min(maxStep, Math.max(0, raw)) : 1;
  const initialText = initial <= 0 ? "Base" : `+${initial}`;
  const safeLimit = Math.min(5, maxStep);
  const safeUntil = k85SafeUpTo(proIndex, maxStep);
  const safeScaleText = safeUntil >= safeLimit
    ? `+1 to +${safeLimit} safe`
    : (safeUntil > 0 ? `+1 to +${safeUntil} safe` : "Destroy odds from +1");
  const safeNote = safeUntil >= safeLimit
    ? `Enhancement is safe up to +${safeLimit}. At +${safeLimit + 1} and above, a failed enhancement can destroy the item.`
    : (safeUntil > 0
      ? `Enhancement is safe up to +${safeUntil}. At +${safeUntil + 1} and above, a failed enhancement can destroy the item.`
      : "This rate set has destroy odds from +1. A failed enhancement can destroy the item at any step.");
  return `<div class="k85-slider" data-k85-slider data-rein="${esc(ladder.index)}" data-rate="${esc(proIndex || 0)}">
    <div class="k85-slider-head">
      <span class="k85-slider-label">Enhancement level</span>
      <b class="k85-slider-value" data-k85-value>${esc(initialText)}</b>
    </div>
    <input class="k85-range" type="range" min="0" max="${esc(maxStep)}" step="1" value="${esc(initial)}" data-act="k85-slider" aria-label="Enhancement level from base to +${esc(maxStep)}" aria-valuetext="${esc(initialText)}">
    <div class="k85-range-scale" aria-hidden="true"><span>Base</span><span>${esc(safeScaleText)}</span><span>+${esc(maxStep)}</span></div>
    <div class="k85-step-panel" data-k85-panel>${k85StepPanelHtml(ladder, proIndex, initial)}</div>
    <div class="k85-slider-note">${esc(safeNote)}</div>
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
    box.innerHTML = k85SliderHtml(ladder, Number(act.getAttribute("data-rate")) || 0, 1);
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
    <details class="k85-raw-details"><summary>Local row details</summary>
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
  const mainLabel = ladder.main_label || ladder.main_enum || "Main stat";
  const values = ladder.main_values || [];
  const rateSets = ladder.pro_indexes || [];
  return `<div class="k85-section-head">
      <div class="section-title">Enhancement (+1 to +15)</div>
      <button type="button" class="btn sm ghost k85-all-ladders-btn" data-act="goto-enhance">All ladders →</button>
    </div>
    <div class="k85-item-summary">
      <div class="k85-item-summary-card"><span>Main stat</span><b>${esc(mainLabel)} ${values.length ? `+${fmtGrouped(values[0])} → +${fmtGrouped(values[values.length - 1])}` : "—"}</b></div>
      <div class="k85-item-summary-card"><span>Ladder</span><b>${esc(ladder.index)} · 15 steps</b></div>
      <div class="k85-item-summary-card"><span>Rate set</span><b>${esc(proIndex || "—")}${rateSets.length > 1 ? " (item-specific)" : ""}</b></div>
    </div>
    <div class="k85-item-note">Values are raw cReinAbilityTable numbers. Rates show raw units as percent (1,000,000 units = 100%, scale inferred). <button type="button" class="k85-linklike" data-act="goto-enhance">Browse all ladders and artifact upgrades</button>.</div>
    ${k85SliderHtml(ladder, proIndex, 1)}
    <div class="k85-note">Artifact upgrade recipes from cUpgradeTable are listed separately in the Enhancement view; they are not regular equipment enhancement steps.</div>`;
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

function enhanceGridHtml(list) {
  const ladders = list.filter((e) => e.kind === "ladder");
  const upgrades = list.filter((e) => e.kind === "upgrade");
  const parts = [];
  if (ladders.length) {
    parts.push(`<div class="k85-group-head"><div><h3>Enhancement ladders (+1 to +15)</h3><p class="muted">cReinTable main stat gain, bonus abilities, output materials and rate rows from local PatchTable data.</p></div><span class="badge">${ladders.length} ladder${ladders.length === 1 ? "" : "s"}</span></div>`);
    parts.push(...ladders.map(enhanceEntryCard));
  }
  if (upgrades.length) {
    parts.push(`<div class="k85-group-head"><div><h3>Artifact upgrade recipes</h3><p class="muted">cUpgradeTable rows: base artifact at +15 + materials + currency → result item. Not regular gear enhancement steps.</p></div><span class="badge">${upgrades.length} recipe${upgrades.length === 1 ? "" : "s"}</span></div>`);
    parts.push(...upgrades.map(enhanceEntryCard));
  }
  return parts.join("");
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
  const note = (profile && profile.description_note)
    || "No separate description in local monster data.";
  return `<div class="m-desc m-desc--missing">${esc(note)}</div>`;
}

function monsterProfileCardHtml(id, m) {
  const p = monsterProfileFor(id);
  const active = DB.monsterProfiles;
  if (!p) {
    const level = m && m.level != null ? esc(m.level) : "—";
    const grade = m && m.grade ? esc(m.grade) : "—";
    const note = active
      ? "No local cMonsterBasicTable row exists for this monster ID in PatchTable_latest.bin; stats and description are unavailable."
      : "Monster profile export is not loaded; stats and description are unavailable.";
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
        <details class="profile-source"><summary>Local data source</summary><div>Stats: not available in local cMonsterBasicTable row.</div></details>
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
    <details class="profile-source"><summary>Local data source</summary><div>${esc(source)}</div></details>`;
}

function itemDescriptionSectionHtml(id) {
  if (!DB.monsterProfiles) return "";
  const p = itemProfileFor(id);
  if (!p) {
    return `<div class="section-title">Description</div><div class="item-desc item-desc--missing">No local item profile row exists for this item ID.</div>`;
  }
  if (p.description) {
    const placeholders = (p.placeholder_tokens || []).length
      ? ` <span class="desc-template-note">Raw template text; placeholders not filled (${esc((p.placeholder_tokens || []).join(", "))}).</span>`
      : "";
    return `<div class="section-title">Description</div><div class="item-desc">${esc(p.description).replace(/\n/g, "<br>")}${placeholders}</div>`;
  }
  return `<div class="section-title">Description</div><div class="item-desc item-desc--missing">${esc(p.description_note || "No description in local data.")}</div>`;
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

async function refreshState() {
  const s = await api("/api/state");
  owned.clear();
  (s.owned || []).forEach((id) => owned.add(id));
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
  filters.mapLevelMin = ""; filters.mapLevelMax = ""; filters.hasBoss = false;
  farmMapFilter = null;
  const bar = document.getElementById("collection-toolbar");
  if (bar) bar.classList.remove("filters-open");
  const filterToggle = document.getElementById("filter-toggle");
  if (filterToggle) filterToggle.setAttribute("aria-expanded", "false");
  const search = $("#search"); if (search) search.value = "";
  ["f1", "f2", "f3"].forEach((id) => { const el = document.getElementById(id); if (el) el.value = ""; });
  const zt = $("#zero-loot-toggle"); if (zt) zt.checked = false;
  const ct = $("#codex-toggle"); if (ct) ct.checked = true; filters.showCodex = true;
  const dt = $("#droppable-toggle"); if (dt) dt.checked = false;
  const vst = $("#verified-spawns-toggle"); if (vst) vst.checked = false;
  const mlMin = $("#map-level-min"); if (mlMin) mlMin.value = "";
  const mlMax = $("#map-level-max"); if (mlMax) mlMax.value = "";
  const mbt = $("#map-boss-toggle"); if (mbt) mbt.checked = false;
  _clearFilterCache();
}

// Navigate between Home and the four collection sections. One tap anywhere.
function navigate(section) {
  if (!(section in SECTIONS)) section = "home";
  currentSection = section;
  if (section !== "characters") {
    heroCompare.picking = false;
    heroCompare.picked = [];
  }
  if (section !== "home") { itemSubView = "items"; monsterSubView = "monsters"; craftMode = "recipes"; }
  monsterRegion = null;
  monsterShowAll = false;
  clearTopSearch();
  resetFilters();
  const app = $("#app"); if (app) app.classList.toggle("app--home", section === "home");
  $("#home-hub").hidden = section !== "home";
  $("#section-view").hidden = section === "home";
  const homeBtn = $("#home-btn"); if (homeBtn) homeBtn.hidden = section === "home";
  const title = $("#top-title"); if (title) title.textContent = SECTIONS[section];
  document.querySelectorAll(".top-pill").forEach((p) => {
    const isActive = p.dataset.section === section;
    p.classList.toggle("active", isActive);
    p.setAttribute("aria-pressed", String(isActive));
  });
  configureToolbar(section);
  syncHeroCompareUi();
  render();
}

async function boot() {
  bindStatic();
  initShellControls();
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
    // K87 farm finder, K88 Field Bosses and K89 crafted-item pages: best-effort
    // local web exports. Missing exports leave the related views and links empty
    // without breaking the rest of the index.
    try {
      const farmRes = await fetch("/data/k87_farm_finder.json");
      if (farmRes.ok) {
        const farmFinder = await farmRes.json();
        if (farmFinder && Array.isArray(farmFinder.rows)) DB.farmFinder = farmFinder;
      }
    } catch (e) { /* K87 farm finder export unavailable */ }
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
            verified_locations: m.verified_locations || [],
            inferred_locations: m.inferred_locations || [],
            drops: m.drops || [],
            level: m.level,
            is_target: m.is_target,
            verified: m.verified,
          };
        });
        Object.values(flatMaps).forEach((map) => {
          if (!map.world_key) return;
          const monsterIds = (map.monster_ids || []).map(Number);
          const meta = {
            world_key: map.world_key,
            no_monsters: map.no_monsters === true,
            classification: map.classification || "",
            map_name_en: map.map_name_en || "",
            area_name_en: map.area_name_en || "",
            spawn_list_table: map.spawn_list_table || "",
            string_key: map.string_key || "",
            monster_ids: monsterIds,
            monster_count: Number.isInteger(map.monster_count) ? map.monster_count : monsterIds.length,
            variant: map.variant || "",
            parent_world_key: map.parent_world_key || "",
            thumbnail_world_key: map.thumbnail_world_key || "",
            is_weekly_dungeon: map.is_weekly_dungeon === true,
            hidden_test: map.hidden_test === true,
            display_name: map.display_name || "",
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
                region_name: map.map_name_en || "",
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
          const n = map.map_name_en || "";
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
    const topOwnedCount = $("#top-owned-count"); if (topOwnedCount) topOwnedCount.textContent = owned.size ? `${owned.size}` : "0";
    renderFavoritesPanel();

    $("#loading").hidden = true;
    _buildSearchIndexes();
    buildSearchIndex();
    navigate("home");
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
  const heroPrimary = "/static/img/hub_heroes.png";
  const heroFallback = (DB.characters[0] && DB.characters[0].icon) || "/static/images/characters/adelina-01.png";
  const itemPrimary = "/static/img/hub_items.png";
  const itemFallback = "/loot_icons/items/4070710002.png";
  const monsterPrimary = "/static/img/hub_monsters.png";
  const monsterFallback = "/boss_icons/10115.png";
  const mapPrimary = "/static/img/hub_maps.png";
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
    <div class="home-card" data-act="section" data-section="maps" role="button" tabindex="0" aria-label="Open World and Maps">
      <div class="home-card-art">
        ${hubImg(mapPrimary, mapFallback, "🗺️")}
        <span class="home-card-count">${mapCount} zones</span>
      </div>
      <div class="home-card-cap">
        <h3 class="home-card-title">World &amp; Maps</h3>
        <p class="home-card-sub">Verified · patch-inferred · zones</p>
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
  [f1, f2, f3].forEach((s) => (s.hidden = true));
  const zw = $("#zero-loot-wrap"); if (zw) zw.hidden = !(section === "monsters" && monsterSubView === "monsters");
  const cw = $("#codex-wrap"); if (cw) cw.hidden = section !== "items" || itemSubView !== "items";
  const dw = $("#droppable-wrap"); if (dw) dw.hidden = section !== "items" || itemSubView !== "items";
  const vsw = $("#verified-spawns-wrap");
  if (vsw) vsw.hidden = !((section === "monsters" && monsterSubView === "monsters") || section === "maps");
  const mlw = $("#map-level-wrap"); if (mlw) mlw.hidden = true;
  const mbw = $("#map-boss-wrap"); if (mbw) mbw.hidden = true;
  if (section === "items" && itemSubView === "items") {
    const types = [...new Set(DB.items.map((x) => x.type))].filter(Boolean).sort();
    const cats = [...new Set(DB.items.map((x) => x.category))].filter(Boolean).sort();
    const rars = ["Normal", "Magic", "Rare", "Epic", "Legendary", "Mythic"].filter((r) => DB.items.some((x) => x.rarity === r));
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
    const setSort = ["name", "pieces", "index"].includes(filters.sort) ? filters.sort : "name";
    setSelect("fSort", [["name", "Sort: Name"], ["pieces", "Sort: Piece count"], ["index", "Sort: Set index"]], setSort);
  } else if (section === "items" && itemSubView === "enhance") {
    const entries = enhanceEntries();
    const hasUpgrades = entries.some((e) => e.kind === "upgrade");
    setSelect("f1", [["", "All enhancement entries"], ["ladders", "Enhancement ladders (+1 to +15)"], ["linked", "Ladders linked to gear"], ...(hasUpgrades ? [["upgrades", "Artifact upgrades"]] : [])], filters.f1 || ""); f1.hidden = false;
    const enhanceSort = ["name", "items", "index"].includes(filters.sort) ? filters.sort : "name";
    setSelect("fSort", [["name", "Sort: Name"], ["items", "Sort: Most linked gear"], ["index", "Sort: Ladder / recipe index"]], enhanceSort);
  } else if (section === "monsters" && monsterSubView === "farm") {
    const farmSort = ["ratio", "exp", "hp", "level", "name"].includes(filters.sort) ? filters.sort : "ratio";
    setSelect("fSort", [["ratio", "Sort: EXP ÷ HP"], ["exp", "Sort: EXP"], ["hp", "Sort: HP"], ["level", "Sort: Level"], ["name", "Sort: Name"]], farmSort);
  } else if (section === "monsters" && monsterSubView === "bosses") {
    const bossSort = ["level", "name", "hp", "exp"].includes(filters.sort) ? filters.sort : "level";
    setSelect("fSort", [["level", "Sort: Level"], ["name", "Sort: Name"], ["hp", "Sort: HP"], ["exp", "Sort: EXP"]], bossSort);
  } else if (section === "monsters") {
    const grades = [...new Set(DB.monsters.map((x) => x.grade))].filter(Boolean).sort();
    setSelect("f1", [["", "All grades"], ...grades.map((g) => [g, g])], ""); f1.hidden = false;
    setSelect("f2", [["", "All loot"], ["equipment", "Drops equipment"], ["codex", "Drops codex"]], ""); f2.hidden = false;
    setSelect("fSort", [["name", "Sort: Name"], ["level", "Sort: Level"], ["drops", "Sort: Most loot"]], filters.sort || "name");
  } else if (section === "maps") {
    const areas = [...new Set(DB.maps.map((x) => x.area_en || x.area).filter(Boolean))].sort();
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
  return (byId.monster.get(monsterId)?.drops || []).some((iid) => {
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
      if ((m.drops || []).length > (g.rep.drops || []).length) g.rep = m; // richest record wins
    }
    (m.verified_map_locations || []).forEach((loc) => {
      g.verifiedLocations.set(`${loc.map_id}|${loc.collection_region_id}`, loc);
    });
  }
  const out = [];
  for (const g of groups.values()) {
    g.rep.drops = [...g.drops];
    g.rep.drop_rates = g.rates;
    g.rep.map_locations = [...g.locs];
    g.rep.verified_map_locations = [...g.verifiedLocations.values()];
    out.push(g.rep);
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
      if (appMap) parts.push(appMap.name_en, appMap.name, appMap.area_en, appMap.area);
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
  const parts = [
    mp.id, mp.name, mp.name_en, mp.name_ko, mp.area, mp.area_en, mp.region,
    mp.floor, mp.world_key, mp.description_en,
  ];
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
  const cached = _getCachedList();
  if (cached) {
    SEARCH_BENCHMARK.record("filter", performance.now() - t0);
    return cached;
  }

  if (currentSection === "monsters" && monsterSubView === "farm") {
    let list = farmFilteredRows();
    const fs = filters.sort;
    if (fs === "exp") list = [...list].sort((a, b) => b.exp - a.exp || a.name.localeCompare(b.name));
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
    if (filters.f1) list = list.filter((x) => (x.area_en || x.area) === filters.f1);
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
    if (s === "pieces") list = [...list].sort((a, b) => (b.piece_count || 0) - (a.piece_count || 0) || String(a.label || "").localeCompare(String(b.label || "")));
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
    if (s === "area") list = [...list].sort((a, b) => (a.area_en || a.area || "").localeCompare(b.area_en || b.area || "") || a.name.localeCompare(b.name));
    else list = [...list].sort((a, b) => a.name.localeCompare(b.name));
  } else if (currentSection === "characters") {
    list = [...list].sort((a, b) => a.baseName.localeCompare(b.baseName));
  }
  _setCachedList(list);
  SEARCH_BENCHMARK.record("filter", performance.now() - t0);
  return list;
}

function subFor(section, n, list) {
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

function render() {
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
  const sortSel = document.getElementById("fSort");
  if (sortSel) sortSel.hidden = monsterRegionIndex;
  const displayList = monsterBrowse && monsterRegion ? list.filter((m) => monsterInRegion(m, monsterRegion)) : list;
  grid.classList.remove("grid--characters", "grid--regions", "grid--rows", "grid--monster-regions");
  grid.classList.toggle("grid--characters", currentSection === "characters");
  grid.classList.toggle("grid--regions", currentSection === "maps");
  grid.classList.toggle("grid--rows", (currentSection === "items" && itemSubView === "items")
    || (currentSection === "monsters" && monsterSubView === "monsters" && !monsterRegionIndex));
  grid.classList.toggle("grid--monster-regions", monsterRegionIndex);
  grid.classList.toggle("grid--compare-mode", currentSection === "characters" && Boolean(heroCompare.picking));
  syncHeroCompareUi();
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
  const title = $("#section-title"); if (title) title.textContent = SECTIONS[currentSection];
  const sub = $("#section-sub"); if (sub) sub.textContent = subFor(currentSection, displayList.length, displayList);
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
  const isGameSetsView = currentSection === "items" && itemSubView === "sets";
  if (!list.length) {
    if (currentSection === "items" && itemSubView === "enhance" && !k85Data()) {
      grid.innerHTML = '<div class="empty-state" style="grid-column:1/-1"><div class="big">⚒</div><div>Enhancement export not loaded. Run the K85 pipeline builders.</div></div>';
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
    grid.innerHTML = list.map(itemRow).join("");
    return;
  }
  if (currentSection === "maps") {
    grid.innerHTML = groupMapsByArea(list).map(mapRegionCard).join("");
    return;
  }
  if (currentSection === "items" && itemSubView === "enhance") {
    grid.innerHTML = enhanceGridHtml(list);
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
      ${unreleased ? '<span class="c-status c-status--future" title="Future Update (Lv.80+ content — all drop sources are above the current Lv.80 cap)">Future update</span>' : ""}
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
  if (isUnreleasedMonster(m)) status = '<span class="c-status c-status--future" title="Future Update (Lv.80+ content — not available at the current Lv.80 cap)">Future update</span>';
  else if (info.hasVerified) status = '<span class="c-status c-status--verified" title="Verified map or spawn data">Verified</span>';
  else if (info.hasInferred) status = '<span class="c-status c-status--inferred" title="Patch table join; medium/low confidence">Inferred</span>';
  else status = '<span class="c-status c-status--unresolved" title="No verified or inferred map location">Unresolved</span>';
  return `<div class="c-row c-row--monster g-${monsterGradeKey(m.grade)}" data-act="monster" data-id="${esc(m.id)}" role="button" tabindex="0" title="${esc(m.name)} · ID ${esc(m.id)}">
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
  const hasVerifiedSpawn = (m.verified_map_locations || []).length > 0 || (mmEntry.verified_locations || []).length > 0;
  const hasInferredSpawn = (mmEntry.inferred_locations || []).length > 0;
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
  return `<div class="card g-${monsterGradeKey(m.grade)}" data-act="monster" data-id="${m.id}">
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
  return `<div class="card gset-card" data-act="gset" data-id="${esc(s.set_index)}" role="button" tabindex="0" aria-label="Open set ${esc(s.set_index)} ${esc(s.label)}">
    <div class="gset-card-head">
      <div class="card-name">${esc(s.label)}</div>
      <span class="badge gset-code">Set ${esc(s.set_index)}</span>
    </div>
    <div class="card-tags">
      <span class="badge">${esc(s.piece_count)} piece${s.piece_count === 1 ? "" : "s"}</span>
      <span class="badge">${esc(s.equip_row_count)} item rows</span>
      ${gameSetDerivedBadge(s)}
      ${tierBadges}
      ${anomalyBadges}
    </div>
    <div class="gset-card-bonuses">${bonuses || '<div class="gset-card-empty">No bonus rows in cItemSetEffectTable.</div>'}</div>
    <div class="gset-card-members">${esc(preview)}</div>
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
function farmData() {
  return DB.farmFinder && Array.isArray(DB.farmFinder.rows) ? DB.farmFinder : null;
}
function farmWindow(level) {
  const center = Math.min(200, Math.max(1, parseInt(level, 10) || 80));
  return { center, min: Math.max(1, center - 5), max: center + 5, radius: 5 };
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
  return farmRows().filter((r) => farmMapFilterMatches(r)
    && (farmMapFilter || (r.level >= w.min && r.level <= w.max))
    && (!fq || farmSearchText(r).includes(fq)));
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
  const countLabel = farmMapFilter
    ? `${inWindow.length} monster${inWindow.length === 1 ? "" : "s"} on this map`
    : `${inWindow.length} monster${inWindow.length === 1 ? "" : "s"} in window`;
  const mapFilterHtml = farmMapFilter
    ? `<div class="k87-map-filter" role="status"><span><b>Map filter:</b> ${esc(farmMapFilter.name)} · all levels shown</span><button type="button" class="btn sm ghost" data-act="clear-farm-map">Clear map filter</button></div>`
    : "";
  return `<div class="k87-head">
    <div class="k87-head-top">
      <label class="k87-level-field" for="farm-level">Your level
        <input id="farm-level" class="input k87-level-input" type="number" min="1" max="200" step="1" value="${esc(farmLevel)}" inputmode="numeric" />
      </label>
      ${windowHtml}
      <div class="k87-head-count">${countLabel}</div>
    </div>
    ${mapFilterHtml}
    <div class="k87-ranking-note"><b>Ranking:</b> base EXP ÷ max HP only. Spawn density, respawn speed, travel time and EXP buffs are not included.</div>
    <div class="k87-coverage-note">${esc(coverage)}</div>
  </div>`;
}
function farmCard(row) {
  const maps = (row.maps || []).map((m) => {
    const text = `${esc(m.map_name)} <span class="k87-pt">· ${esc(m.spawn_points)} pt${m.spawn_points === 1 ? "" : "s"}</span>`;
    return m.app_map_id
      ? `<button type="button" class="k87-chip k87-chip--link" data-act="map" data-id="${esc(m.app_map_id)}" title="Open map and native spawn table">${text}</button>`
      : `<span class="k87-chip">${text}</span>`;
  }).join("");
  const extraMaps = (row.maps || []).length > 3 ? `<span class="k87-more">+${row.maps.length - 3} more map${row.maps.length - 3 === 1 ? "" : "s"}</span>` : "";
  const drops = (row.drops || []).slice(0, 4).map((d) =>
    `<button type="button" class="k87-chip k87-chip--drop" data-act="item" data-id="${esc(d.id)}" title="Open item details">${esc(d.name)}</button>`
  ).join("");
  const extraDrops = (row.drop_count || 0) > 4 ? `<span class="k87-more">+${row.drop_count - 4} more drop${row.drop_count - 4 === 1 ? "" : "s"}</span>` : "";
  const ratio = Number(row.exp_per_hp || 0);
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
      <div class="k87-ratio" title="Base EXP ÷ max HP = ${esc(row.exp)} ÷ ${esc(row.max_hp)}"><b>${ratio.toFixed(4)}</b><small>EXP ÷ HP</small></div>
    </div>
    <div class="k87-stat-line">
      <span><b>EXP</b> ${k83Number(row.exp)}</span>
      <span><b>HP</b> ${k83Number(row.max_hp)}</span>
      <span><b>Drops</b> ${esc(row.drop_count || 0)}</span>
    </div>
    <div class="k87-row-label">Map &amp; spawn points</div>
    <div class="k87-chip-row">${maps || '<span class="k87-missing">No native spawn map row in local data.</span>'}${extraMaps}</div>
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
    : "No ranked Normal monsters in this level window match your filters.";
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
  return `<div class="k89-gap-note"><span class="badge base-stat-warning">K89 gap audit</span> No cItemBasicTable or cItemEquipTable row exists for this ID in local PatchTable data (${k89Counts().gapItems}-item gap list).${candText}</div>`;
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
    : '<div class="card-base-stat k89-base-missing">No cItemEquipTable row in local data</div>';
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
    : (statsLines.length ? equipmentBaseStatsLinesHtml(statsLines) : `<div class="item-desc item-desc--missing">No cItemEquipTable row exists for this item ID in local data, so base stats are unavailable.${equipmentGapData(it.id) ? ` This ID is in the K89 ${k89GapCount()}-item equipment gap audit.` : ""}</div>`);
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
  const native = NATIVE_MAP_SPAWNS[map.world_key];
  const label = native && native.label && native.label.display_name;
  if (label) return label;
  const s = mapMetaFor(map);
  return s.effective.display_name || MAP_NAME_OVERRIDES[map.world_key] || map.name_en || map.name || "Map";
}

function mapGemFor(map) {
  const { effective } = mapMetaFor(map);
  return GEM_MAP_BY_WK.get(effective.world_key) || map;
}

function mapAreaName(map) {
  return (map.area_en || map.area || map.region || "Other areas").trim() || "Other areas";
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
  if (native && native.label && native.label.variant) return esc(native.label.variant);
  const meta = MAP_META[map.world_key] || {};
  if (meta.variant) return esc(meta.variant);
  const name = map.name_en || map.name || "";
  const area = map.area_en || map.area || "";
  if (!window.__DUPLICATE_MAP_NAMES || !window.__DUPLICATE_MAP_NAMES.has(name)) return "";
  if (area && area !== name) return esc(area);
  const wk = map.world_key || "";
  const tail = wk.replace(/^WORLD_/, "").replace(/_0\d*$/, "").replace(/_/g, " ");
  return tail ? esc(tail) : "";
}

function mapCard(m) {
  const s = mapStats(m);
  const name = mapDisplayName(m);
  const region = m.region || m.area || m.area_en || "";
  const entries = mapMonsterEntries(m);
  const positiveLootCount = entries.filter((monster) => (monster.drops || []).length > 0).length;
  const floor = m.floor ? ` · ${esc(m.floor)}` : "";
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
  return `<div class="card map-card" data-act="map" data-id="${m.id}">
    ${artBlock}
    <div class="card-name" title="${esc(name)}">${esc(name)}</div>
    ${m.name_ko ? `<div class="ko-name">${esc(m.name_ko)}</div>` : ""}
    <div class="map-meta">${region ? esc(region) + floor : ""}</div>
    ${rosterLine}
    <div class="card-tags">
      ${badge}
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
    const area = mapAreaName(map);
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
  const first = group.maps[0];
  const artSrc = first ? mapArtSrc(first) : null;
  const artContent = artSrc
    ? `<img class="region-artimg" src="${artSrc}" alt="${esc(group.area)} region map" loading="lazy" onerror="this.style.display='none'">`
    : '<span class="map-art-placeholder">Region preview unavailable</span>';
  return `<div class="card region-card" data-act="region" data-area="${esc(group.area)}" tabindex="0" role="button" aria-label="Open ${esc(group.area)} maps">
    <div class="region-artbox">${artContent}<div class="region-art-shade"></div><div class="region-art-title">${esc(group.area)}</div></div>
    <div class="region-card-body">
      <div class="region-card-stats">
        <span><b>${summary.mapCount}</b> map${summary.mapCount === 1 ? "" : "s"}</span>
        <span><b>${summary.monsterCount}</b> monster${summary.monsterCount === 1 ? "" : "s"}</span>
        <span><b>${summary.itemCount}</b> drop${summary.itemCount === 1 ? "" : "s"}</span>
      </div>
      <div class="region-progress" title="Maps with spawn or safe-zone data: ${summary.pct}%"><div class="region-progress-fill" style="width:${summary.pct}%"></div></div>
      <div class="region-card-foot"><span>Open region</span><span>${summary.pct}% mapped</span></div>
    </div>
  </div>`;
}

function openRegion(area) {
  let maps = DB.maps
    .filter((m) => mapAreaName(m) === area && !isHiddenTestMap(m));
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
      <div class="m-sub">Region maps · open a map for monsters, drops and spawn locations</div></div>
    </div>
    ${metrics}
    <div class="grid region-map-grid">${maps.map(mapCard).join("")}</div>
    <div class="m-actions"><button class="btn sm" data-act="goto" data-id="maps">← All regions</button></div>`;
  openModal(html, "modal-panel--region");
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
    ? "No matching cItemEquipTable row in local data for this item."
    : "No base stats in the local dataset for this item.";
  const baseStatsSectionHtml = baseStatsRow
    ? equipmentBaseStatsHtml(id)
    : (statBoxes ? `<div class="stat-grid">${statBoxes}</div>` : `<div style="color:var(--muted);font-size:13px">${baseStatsEmptyText}</div>`) + equipmentGapNoteHtml(it.type === "Equipment" ? id : null);
  const sb = it.set_bonuses;
  const bonuses = sb && (sb["2piece"] || sb["4piece"] || sb["6piece"])
    ? ["2piece", "4piece", "6piece"]
        .filter((pc) => sb[pc])
        .map((pc) => `<div class="set-bonus-row"><span class="set-bonus-pc">${pc.replace("piece", "pc")}</span><span class="set-bonus-txt">${esc(sb[pc])}</span></div>`)
        .join("")
    : "";
  const srcRows = (it.drops_from || []).map((row) =>
    typeof row === "string"
      ? { id: null, name: row, rate: null, level: null, grade: null }
      : { id: row.id != null ? row.id : null,
          name: row.name || row.monster || "",
          rate: row.rate != null ? row.rate : null,
          level: row.level != null ? row.level : null,
          grade: row.grade || null }
  ).filter((r) => r.name);
  // Dedup by monster id (or name) keeping the best rate for that monster.
  const bySrc = new Map();
  for (const r of srcRows) {
    const key = r.id != null ? "id:" + r.id : "nm:" + r.name;
    const e = bySrc.get(key);
    if (!e) bySrc.set(key, { id: r.id, name: r.name, rate: r.rate, level: r.level, grade: r.grade });
    else if (r.rate != null && (e.rate == null || r.rate > e.rate)) e.rate = r.rate;
  }
  const uniqueSrcs = [...bySrc.values()];
  const drops = uniqueSrcs.flatMap((e) => {
    const ms = monstersForDropSource(e);
    if (ms.length === 0) {
      const p = e.rate != null ? fmtPct(e.rate) : null;
      const prov = dropRateProvenance(e.rate);
      const provBadge = p ? `<span class="badge prov-${prov.label === PROVENANCE_LABEL.CSV_RECORDED ? "csv" : "unresolved"}" title="${prov.label}">${prov.display}</span>` : `<span class="badge prov-unresolved" title="Unresolved">Rate unavailable</span>`;
      return `<div class="drop-row"><div class="d-name">${esc(e.name)}</div><span class="drop-pct ${p ? "" : "none"}">${p || "rate n/a"}</span>${provBadge}</div>`;
    }
    return ms.map((m) => {
      const p = e.rate != null ? fmtPct(e.rate) : null;
      const prov = dropRateProvenance(e.rate);
      const provBadge = p ? `<span class="badge prov-${prov.label === PROVENANCE_LABEL.CSV_RECORDED ? "csv" : "unresolved"}" title="${prov.label}">${prov.display}</span>` : `<span class="badge prov-unresolved" title="Unresolved">Rate unavailable</span>`;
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
      const idBadge = ms.length > 1 ? `<span class="badge monster-id">ID ${m.id}</span>` : "";
      return `<div class="drop-row" data-act="monster" data-id="${m.id}" style="cursor:pointer">
          <div class="d-thumb">${iconInner("monster", m.id, false)}</div>
          <div class="drop-item-info">
            <div class="d-name">${esc(e.name)}${idBadge}${unreleasedBadge}</div>
            <div style="font-size:11px;color:var(--muted)">Lv ${esc(lv)} · ${esc(gr)}</div>
            ${mapHintHtml}
          </div>
          <span class="drop-pct ${p ? "" : "none"}">${p || "rate n/a"}</span>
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

function buildNativeSpawnOverlay(worldKey) {
  const native = NATIVE_MAP_SPAWNS[worldKey] || null;
  const art = ZONE_ART[worldKey] || null;
  const hasArt = !!(native && native.zone_art && native.zone_art.available && art && art.file);
  if (!native || !hasArt) return { html: "", count: 0, divisions: 0, visibleRegions: 0 };
  const regions = (native.regions || []).filter((r) => r.visible_on_land && r.path);
  const paths = regions.map((r) => {
    const ids = (r.monster_ids || []).join(",");
    const names = (r.monster_names || []).slice(0, 5).join(", ");
    const more = (r.monster_names || []).length > 5 ? ` +${r.monster_names.length - 5} more` : "";
    const label = `Spawn region div ${r.division_index}`;
    const title = `Spawn region (division ${r.division_index}) · ${r.point_count} point${r.point_count === 1 ? "" : "s"} · ${names}${more}`;
    return `<path class="spawn-region" d="${esc(r.path)}" data-act="highlight-map-marker" data-division="${r.division_index}" data-monster-ids="${esc(ids)}" data-label="${esc(label)}" tabindex="0" role="button" aria-label="${esc(title)}"><title>${esc(title)}</title></path>`;
  }).join("");
  const maskUrl = String(art.file).replace(/'/g, "%27");
  const html = `<div class="map-region-layer" style="-webkit-mask-image:url('${maskUrl}');mask-image:url('${maskUrl}')"><svg class="map-region-svg" viewBox="0 0 512 512" preserveAspectRatio="xMidYMid meet" aria-label="Native spawn regions">${paths}</svg></div>`;
  return { html, count: native.spawn_point_rows, divisions: native.division_count, visibleRegions: regions.length };
}

function highlightMapMonsterIds(rawIds, label) {
  const ids = new Set((Array.isArray(rawIds) ? rawIds : String(rawIds || "").split(","))
    .map((x) => String(x).trim()).filter(Boolean));
  if (!ids.size) { clearMapHighlight(); return; }
  const regions = Array.from(document.querySelectorAll("#map-spawn-overlay .spawn-region"));
  const anyHit = regions.some((region) => String(region.getAttribute("data-monster-ids") || "")
    .split(",").filter(Boolean).some((id) => ids.has(id)));
  const cards = Array.from(document.querySelectorAll("#modal .k50-monster-card"));
  const anyCard = cards.some((card) => ids.has(String(card.getAttribute("data-monster-id") || "")));
  if (!regions.length && !anyCard) { clearMapHighlight(); return; }
  if (anyHit) {
    regions.forEach((region) => {
      const regionIds = String(region.getAttribute("data-monster-ids") || "").split(",").filter(Boolean);
      const hit = regionIds.some((id) => ids.has(id));
      region.classList.toggle("is-highlighted", hit);
      region.classList.toggle("is-dimmed", !hit);
    });
  } else {
    regions.forEach((region) => region.classList.remove("is-highlighted", "is-dimmed"));
  }
  const status = $("#map-highlight-status");
  if (status) {
    const suffix = (regions.length && !anyHit) ? " · no visible spawn region on map art" : "";
    status.textContent = `Highlighted: ${label || "spawn region"}${suffix}`;
  }
  cards.forEach((card) => {
    const hit = ids.has(String(card.getAttribute("data-monster-id") || ""));
    card.classList.toggle("is-map-highlighted", hit);
  });
  const clearBtn = $("#map-clear-highlight");
  if (clearBtn) clearBtn.hidden = false;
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
  const status = $("#map-highlight-status");
  if (status) status.textContent = "All monsters";
  document.querySelectorAll("#map-spawn-overlay .spawn-region").forEach((region) => {
    region.classList.remove("is-highlighted", "is-dimmed");
  });
  document.querySelectorAll("#modal .k50-monster-card").forEach((card) => {
    card.classList.remove("is-map-highlighted");
  });
  const clearBtn = $("#map-clear-highlight");
  if (clearBtn) clearBtn.hidden = true;
}

function openMap(id) {
  const map = byId.map.get(id); if (!map) return;
  const s = mapStats(map);
  const worldKey = s.worldKey;
  const k68 = K68_BY_WORLD_KEY[worldKey] || null;
  const native = NATIVE_MAP_SPAWNS[worldKey] || null;
  const spawnPoints = (k68 && k68.spawns) || [];
  const name = mapDisplayName(map);
  const region = map.region || map.area || map.area_en || "";
  const floor = map.floor ? ` · ${esc(map.floor)}` : "";
  const artSrc = mapArtSrc(map);
  const overlay = buildNativeSpawnOverlay(worldKey);
  const previewArt = artSrc
    ? `<div class="map-artbox map-artbox--detail${ZONE_ART[s.worldKey] ? " map-artbox--zone" : ""}"><img class="map-artimg" src="${artSrc}" alt="${esc(name)}" onerror="this.style.display='none';this.insertAdjacentHTML('afterend','<span class=&quot;map-art-placeholder&quot;>Map preview unavailable</span>')"><div class="map-spawn-overlay" id="map-spawn-overlay" data-world-key="${esc(worldKey)}">${overlay.html}</div></div>`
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
  const previewPanel = `<aside class="map-preview-panel">
    <div class="map-stage">${previewArt}</div>
    <div class="map-marker-head"><span class="k50-section-title">Spawn regions</span><span id="map-highlight-status">All monsters</span></div>
    <div class="map-spawn-legend"><span class="legend-swatch legend-swatch--normal"></span> Spawn region <span class="legend-swatch legend-swatch--highlight"></span> Highlighted <button type="button" id="map-clear-highlight" class="btn sm map-clear-highlight" data-act="clear-map-highlight" hidden>Clear highlight</button></div>
    ${markerNote}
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
  const monsterCards = roster.map((entry) => {
    const m = entry.monster;
    const nm = entry.native || null;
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
    if (hasLoot) {
      const dropRows = drops.map((itemId) => {
        const it = byId.item.get(itemId);
        if (!it) return "";
        const rv = (m.drop_rates || {})[String(itemId)];
        const prov = dropRateProvenance(rv);
        const provCls = prov.label === PROVENANCE_LABEL.CSV_RECORDED ? "prov-csv" : "prov-unresolved";
        const p = rv != null ? fmtPct(rv) : null;
        return `<div class="k50-drop-row" data-act="item" data-id="${itemId}" style="cursor:pointer">
          <div class="k50-drop-thumb">${iconInner("item", itemId, false)}</div>
          <div class="k50-drop-info">
            <div class="k50-drop-name">${esc(it.name)}</div>
            <div class="k50-drop-meta">${esc(it.type)} · ${esc(it.category)} · ID ${it.id}</div>
          </div>
          <span class="badge rarity ${esc(it.rarity)}">${esc(it.rarity)}</span>
          <span class="badge ${provCls}" title="${prov.label}">${prov.display}</span>
        </div>`;
      }).join("");
      dropDetails = `
        <div class="k50-monster-detail-panel" id="k50-monster-detail-${m.id}" hidden>
          <div class="k50-section-title">Drops (${drops.length})</div>
          <div class="k50-drop-list">${dropRows}</div>
        </div>`;
    } else if (isUnidentified) {
      dropDetails = `
        <div class="k50-monster-detail-panel" id="k50-monster-detail-${m.id}" hidden>
          <div class="k50-section-title">Drops</div>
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
          <div class="k50-map-empty">${emptyText}</div>
        </div>`;
    } else {
      dropDetails = `
        <div class="k50-monster-detail-panel" id="k50-monster-detail-${m.id}" hidden>
          <div class="k50-section-title">Drops</div>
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
      if (!hasNativeArt) {
        actionHtml = `<span class="map-no-spawn-note">No zone map image — region highlight unavailable (${spawnCount} native ${ptWord})</span>`;
      } else if (visibleRegions > 0) {
        const offNote = nm.off_land_points > 0 ? `<span class="map-off-land-note">${nm.off_land_points} of ${spawnCount} ${ptWord} outside map art</span>` : "";
        actionHtml = `<button type="button" class="btn sm map-highlight-btn" data-act="highlight-map-monster" data-id="${m.id}">◎ Highlight spawn region${visibleRegions === 1 ? "" : "s"} (${visibleRegions})</button>${offNote}`;
      } else {
        actionHtml = `<span class="map-no-spawn-note">Native spawn ${ptWord} project outside visible map art — no region on map</span>`;
      }
    } else if (spawnCount) {
      actionHtml = `<button type="button" class="btn sm map-highlight-btn" data-act="highlight-map-monster" data-id="${m.id}">◎ Highlight spawn regions (${spawnCount})</button>`;
    } else {
      actionHtml = '<span class="map-no-spawn-note">No spawn points</span>';
    }
    const auditNote = nm && (nm.notes || []).length ? `<div class="map-monster-audit-note">${nm.notes.map(esc).join("<br>")}</div>` : "";
    return `<div class="k50-monster-card map-roster-card g-${monsterGradeKey(m.grade)}" data-monster-id="${m.id}">
      <button type="button" class="k50-monster-toggle" data-act="toggle-k50-monster" data-id="${m.id}" aria-expanded="false" aria-controls="k50-monster-detail-${m.id}" style="width:100%;border:none;background:inherit;padding:0;text-align:left;cursor:pointer;display:flex;align-items:center;gap:8px">
        <div class="k50-monster-thumb">${iconInner("monster", m.id, false)}</div>
        <div class="k50-monster-info" style="flex:1;min-width:0">
          <div class="k50-monster-name">${esc(m.name)}</div>
          <div class="k50-monster-meta"><span>Lv ${esc(m.level ?? "—")}</span>${monsterGradeTagHtml(m.grade)}<span>ID ${m.id}</span></div>
          <div class="map-roster-badges">${evidenceBadgeHtml(entry.evidence)}${spawnCount ? `<span class="badge map-spawn-count">${spawnCount} spawn point${spawnCount === 1 ? "" : "s"}</span>` : ""}${nativeBadges}${rateBadge}${isUnreleasedMonster(m) ? '<span class="badge unreleased" style="font-size:10px">Future Update</span>' : ""}</div>
        </div>
        <span class="k50-disclosure" aria-hidden="true">▸</span>
      </button>
      <div class="map-roster-actions">${actionHtml}</div>
      ${auditNote}
      ${dropDetails}
    </div>`;
  }).join("");

  // ---- Item tiles: compact, each expandable to show inline drop sources ----
  const itemTiles = itemGrid.map((entry) => {
    const it = entry.item;
    const rateSummary = k50ItemRateSummary(entry.sources);
    const sourceCount = rateSummary.sourceCount;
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
        <span class="badge ${src.provenance === PROVENANCE_LABEL.CSV_RECORDED ? "prov-csv" : "prov-unresolved"}" title="${src.provenance}">${src.display}</span>
      </div>`;
    }).join("");
    return `<div class="k50-item-tile">
      <button type="button" class="k50-item-toggle" data-act="toggle-k50-item" data-id="${it.id}" aria-expanded="false" aria-controls="k50-item-detail-${it.id}" style="width:100%;border:none;background:inherit;padding:0;text-align:left;cursor:pointer;display:flex;align-items:center;gap:8px">
        <div class="k50-item-thumb">${iconInner("item", it.id, false)}</div>
        <div class="k50-item-info" style="flex:1;min-width:0">
          <div class="k50-item-name">${esc(it.name)}</div>
          <div class="k50-item-meta">${esc(it.type)} · ${esc(it.category)} · ID ${it.id}</div>
          <div class="k50-item-badges">
            <span class="badge rarity ${esc(it.rarity)}">${esc(it.rarity)}</span>
            <span class="badge">${sourceCount} source${sourceCount === 1 ? "" : "s"}</span>
            <span class="badge ${rateSummary.available ? "prov-csv" : "prov-unresolved"}" title="${esc(rateSummary.title)}">${esc(rateSummary.text)}</span>
          </div>
        </div>
        <span class="k50-disclosure" aria-hidden="true">▸</span>
      </button>
      <div class="k50-item-detail-panel" id="k50-item-detail-${it.id}" hidden>
        <div class="k50-section-title">Drop sources (${sourceCount})</div>
        <div class="k50-drop-list">${sourceRows}</div>
      </div>
    </div>`;
  }).join("");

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
      const dropCell = nm.drop_count > 0
        ? `${nm.drop_count} drop${nm.drop_count === 1 ? "" : "s"}`
        : (nm.drop_status === "unidentified_no_monster_definition" ? "unidentified" : "no recorded drops");
      const m = byId.monster.get(Number(nm.monster_id)) || byId.monster.get(String(nm.monster_id)) || null;
      const datasetGrade = (m && m.grade) || nm.grade || "";
      const nativeGrade = nm.native_grade || "";
      // The K77 audit snapshot can carry a pre-fix "native_grade_differs" flag;
      // recompute it from the current dataset grade so the table stays truthful.
      const flags = (nm.flags || []).filter((f) => f !== "native_grade_differs");
      if (datasetGrade && nativeGrade && monsterGradeLabel(datasetGrade) !== monsterGradeLabel(nativeGrade)) {
        flags.push("native_grade_differs");
      }
      const noteCell = (nm.notes && nm.notes.length)
        ? nm.notes.map(esc).join("<br>")
        : (flags.map((f) => esc(flagLabel[f] || f)).join(", ") || "—");
      const rankGrade = nativeGrade || datasetGrade;
      return `<tr>
        <td>${esc(nm.name || `Monster ${nm.monster_id}`)}</td>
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
    bodyHtml = `
      ${coverageHtml}
      ${nativeAuditHtml}
      <details class="k50-collapsible-section" open>
        <summary class="k50-section-head">
          <span class="k50-section-title">Monsters here (${roster.length})</span>
          <span class="k50-section-sub">${esc(sectionSub)}</span>
        </summary>
        <div class="k50-monster-grid">${monsterCards}</div>
      </details>
      <details class="k50-collapsible-section" open>
        <summary class="k50-section-head">
          <span class="k50-section-title">Obtainable items (${itemGrid.length})</span>
          <span class="k50-section-sub">Drops from monsters on this map · each item shown once</span>
        </summary>
        <div class="k50-item-grid">${itemTiles}</div>
      </details>`;
  }

  const html = `
    <button class="btn sm modal-close" data-close aria-label="Close">×</button>
    <div class="m-head">
      <div class="m-thumb"><span style="font-size:30px">🗺️</span></div>
      <div>
        <div class="m-title">${esc(name)}${map.name_ko ? ` <span class="ko-name">${esc(map.name_ko)}</span>` : ""}${variant ? ` <span class="badge ${s.weekly ? "weekly" : "variant"}">${variant}</span>` : ""}${hidden ? ' <span class="badge hidden-test">Hidden test map</span>' : ""}</div>
        <div class="m-sub">${region ? esc(region) : ""}${floor}</div>
      </div>
    </div>
    <div class="map-detail-layout">
      ${previewPanel}
      <div class="map-detail-main">
        ${map.description_en ? `<div style="color:var(--muted);font-size:13px;margin:0 0 10px">${esc(map.description_en)}</div>` : ""}
        ${hidden ? '<div style="color:var(--muted);font-size:12px;margin:0 0 8px">Hidden test map — excluded from the Maps grid/search.</div>' : ""}
        ${mapSummaryHtml(map, roster.length, itemGrid.length, lvRange, s.native ? Number(s.native.spawn_point_rows || 0) : spawnPoints.length)}
        ${mapBossSectionHtml(mapFieldBossEntries(map))}
        ${bodyHtml}
        ${k68Html}
        <div class="m-actions"><button class="btn sm" data-act="goto" data-id="monsters">Browse all monsters</button><button class="btn sm" data-act="goto" data-id="items">Browse all items</button></div>
      </div>
    </div>`;
  openModal(html, "modal-panel--map");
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
   Native Verified requires independent native game-data evidence (not present in local artifacts).
   Missing rates show "Rate unavailable" — never 0%. */
function dropRateProvenance(rate) {
  if (rate == null) return { label: PROVENANCE_LABEL.UNRESOLVED, display: "Rate unavailable" };
  const n = Number(rate);
  if (!Number.isFinite(n)) return { label: PROVENANCE_LABEL.UNRESOLVED, display: "Rate unavailable" };
  return { label: PROVENANCE_LABEL.CSV_RECORDED, display: fmtPct(n) };
}

/* Summarize the CSV drop rates for one obtainable item tile.
   Equal rates show one number; mixed rates show a min-max range. */
function k50ItemRateSummary(sources) {
  const list = Array.isArray(sources) ? sources : [];
  const sourceCount = list.length;
  const rates = list
    .map((src) => (src ? src.rate : null))
    .filter((v) => v != null && v !== "" && Number.isFinite(Number(v)))
    .map(Number);
  const minRate = rates.length ? Math.min(...rates) : null;
  const maxRate = rates.length ? Math.max(...rates) : null;
  const isRange = minRate != null && maxRate != null && minRate !== maxRate;
  const text = minRate == null
    ? "Rate unavailable"
    : (isRange ? `${fmtPct(minRate)}–${fmtPct(maxRate)}` : fmtPct(minRate));
  const title = minRate == null
    ? `No CSV drop rate recorded for ${sourceCount} source${sourceCount === 1 ? "" : "s"}`
    : `${isRange ? "Drop rate range" : "Drop rate"} across ${rates.length} of ${sourceCount} source${sourceCount === 1 ? "" : "s"} · CSV recorded · open to see sources`;
  return { sourceCount, ratedCount: rates.length, minRate, maxRate, isRange, text, title, available: minRate != null };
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
          id, name: nm.name || `Monster ${id}`, level: nm.level,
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
      const prov = dropRateProvenance(rate);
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
  grid.sort((a, b) => a.item.name.localeCompare(b.item.name));
  return grid;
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
  const out = [];
  if (!map) return out;
  const id = map.id != null ? String(map.id) : "";
  const wk = map.world_key || "";
  for (const boss of bossList()) {
    for (const entry of boss.maps || []) {
      const match = entry.app_map_id
        ? (id && String(entry.app_map_id) === id)
        : (wk && entry.world_key === wk);
      if (match) out.push({ boss, entry });
    }
  }
  return out.sort((a, b) => (a.boss.level || 0) - (b.boss.level || 0) || String(a.boss.name || "").localeCompare(String(b.boss.name || "")));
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
  const farmLoaded = Boolean(farmData());
  const farmCount = farmRowsForMap(map).length;
  const recText = rec
    ? (rec.text != null ? rec.text : (rec.min === rec.max ? `Lv ${rec.min}` : `Lv ${rec.min}–${rec.max}`))
    : "Not available";
  const recNote = rec
    ? "Recommended Level is based on local monster levels on this map."
    : "No local monster levels are linked to this map.";
  const farmNote = !farmLoaded
    ? "Farm Finder data is not loaded."
    : farmCount
      ? `${farmCount} ranked Normal monster${farmCount === 1 ? "" : "s"} in Farm Finder.`
      : "No ranked Normal monsters in Farm Finder for this map.";
  const farmCls = farmLoaded && farmCount ? "primary" : "ghost";
  const farmTitle = farmLoaded && farmCount
    ? "Open Farm Finder filtered to this map"
    : "Opens Farm Finder with no ranked rows for this map";
  return `<div class="map-summary" aria-label="Map summary">
    <div class="map-summary-facts">
      <div class="map-fact"><span class="map-fact-label">Region</span><span class="map-fact-value">${esc(mapAreaName(map))}</span></div>
      <div class="map-fact"><span class="map-fact-label">Map type</span><span class="badge map-type-badge ${type.cls}">${esc(type.label)}</span></div>
      <div class="map-fact"><span class="map-fact-label">Recommended Level</span><b class="map-fact-value map-rec-level">${esc(recText)}</b></div>
    </div>
    <div class="map-summary-counts" aria-label="Map counts">
      <div class="map-count"><b>${rosterCount}</b><span>Monsters</span></div>
      <div class="map-count"><b>${itemCount}</b><span>Items</span></div>
      <div class="map-count"><b>${bossCount}</b><span>Field bosses</span></div>
      <div class="map-count"><b>${spawnPoints}</b><span>Spawn points</span></div>
    </div>
    <div class="map-summary-actions">
      <button type="button" class="btn sm ${farmCls} map-farm-btn" data-act="farm-here" data-id="${esc(map.id)}" title="${esc(farmTitle)}">Farm here</button>
      <div class="map-summary-notes">
        <span class="map-farm-note">${esc(farmNote)}</span>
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

function nativeMapsForMonster(monsterId) {
  const id = Number(monsterId);
  const out = [];
  Object.values(NATIVE_MAP_SPAWNS).forEach((nm) => {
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
  return out.sort((a, b) => String(a.mapName).localeCompare(String(b.mapName)) || a.worldKey.localeCompare(b.worldKey));
}

/* ---------------- Monster region browsing (default Monsters view) ---------------- */
const MONSTER_REGION_UNKNOWN = "Location unknown";
const MONSTER_REGION_INFO = new Map();

function monsterAreaForWorldKey(wk) {
  if (!wk) return "";
  const appMap = GEM_MAP_BY_WK.get(wk);
  if (appMap) return mapAreaName(appMap);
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
    const area = appMap ? mapAreaName(appMap) : monsterAreaForWorldKey(loc.worldKey);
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
  const firstMap = unknown ? null : DB.maps.find((mp) => mapAreaName(mp) === area);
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

function openMonster(id) {
  const m = byId.monster.get(id); if (!m) return;
  const rates = m.drop_rates || {};
  const drops = (m.drops || []).map((iid) => {
    const it = byId.item.get(iid); if (!it) return "";
    const rv = rates[String(iid)] != null ? rates[String(iid)] : null;
    const p = rv != null ? fmtPct(rv) : null;
    const prov = dropRateProvenance(rv);
    const provBadge = rv != null ? `<span class="badge prov-${prov.label === PROVENANCE_LABEL.CSV_RECORDED ? "csv" : "unresolved"}" title="${prov.label}">${prov.display}</span>` : `<span class="badge prov-unresolved" title="Unresolved">Rate unavailable</span>`;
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
      <span class="drop-pct ${p ? "" : "none"}">${p || "rate n/a"}</span>
      ${provBadge}
    </div>`;
  }).join("");
  const nativeMapLocs = nativeMapsForMonster(id);
  const combinedMapLocations = nativeMapLocs.length ? [] : [...new Set(m.map_locations || [])];
  const maps = combinedMapLocations.map((x) => {
    const mapId = mapIdByName(x);
    const clickable = mapId ? ` data-act="map" data-id="${mapId}" style="cursor:pointer"` : "";
    const ambiguous = !mapId && mapIdsByName(x).length > 1;
    const title = ambiguous ? ' title="Ambiguous map name — open World & Maps to choose the exact map"' : "";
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
  const mmEntry = MONSTER_MAP_LOOKUP[id] || {};
  const mmLocations = mmEntry.verified_locations || [];
  const mmLocationRows = mmLocations.map((loc) => mapLocationRowHtml(loc, m, "verified")).join("");
  const nativeLocationRows = nativeMapLocs.map((loc) => {
    const label = `${loc.mapName}${loc.variant ? ` (${loc.variant})` : ""}`;
    const clickable = loc.mapId ? ` data-act="map" data-id="${loc.mapId}" data-highlight-monster="${m.id}" style="cursor:pointer"` : "";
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
  const meta = [
    ["Cooldown", fmtK78Cooldown(skill.cooldown_ms)],
    ["SP", fmtK78Number(skill.sp)],
    ["Range", fmtK78Number(skill.range)],
    ["Targets", fmtK78Number(skill.targets)],
    ["Gate Lv", fmtK78Number(skill.gate)],
  ].map(([label, value]) => `<span class="k78-stat"><span>${label}</span><b>${value}</b></span>`).join("");
  const abilities = (skill.abilities || []).length
    ? esc((skill.abilities || []).join("; "))
    : "—";
  const detail = opts && opts.detail !== undefined ? opts.detail : k84SkillEntry(skill);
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
      ? '<p class="k84-skill-readable k84-missing-line" data-k84-readable>No English description for this skill in local K78/K84 text data.</p>'
      : "");
  return `<article class="k78-skill-card">
    <div class="k78-skill-head">
      <span class="k78-skill-slot" aria-hidden="true">${esc(skill.slot || "—")}</span>
      <div class="k78-skill-title-wrap">
        <div class="k78-skill-name">${name}${skill.name_missing ? ' <span class="k78-missing-inline">name missing</span>' : ""}</div>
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
    : `<p class="k78-stance-desc k78-missing-inline">Description missing${stance.desc_key ? ` — <code>${esc(stance.desc_key)}</code> is absent from the local text data` : " — no description text in local data"}.</p>`;
  const flags = [];
  if (stance.name_missing) flags.push('<span class="badge k78-missing-badge">Stance name missing</span>');
  if (stance.icon_missing) flags.push('<span class="badge k78-missing-badge" title="No matching local stance icon PNG in static/images/characters/stances">Stance icon missing</span>');
  if (stance.resource_missing) flags.push('<span class="badge k78-missing-badge" title="No raw cStanceResourceTable row in the local K78 data">Stance resource row missing</span>');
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
    ? `<div class="k78-passive"><span>Passive skill</span> <strong>${esc(stance.passive.name || stance.passive.code || "Unnamed")}</strong>${stance.passive.index ? ` <span class="k78-id">(${esc(stance.passive.index)})</span>` : ""}${passiveReadable}</div>`
    : "";
  const skills = (stance.skills || []).length
    ? `<div class="k78-skill-list">${(stance.skills || []).map((s) => k78SkillHtml(s, { detail: k84SkillEntry(s) })).join("")}</div>`
    : '<div class="k78-empty-note">No active skill slots in the local rows for this stance.</div>';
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

function openK78Character(character) {
  const groupKey = characterGroupKey(character);
  const variants = DB.characters
    .filter((c) => characterGroupKey(c) === groupKey)
    .sort(sortCharacterVariants);
  const active = variants.find((v) => String(v.id) === String(character.id)) || character;
  const stances = active.stances || [];
  const gaps = active.gaps || {};
  const heroDetail = DB.heroDetails && DB.heroDetails.heroes ? DB.heroDetails.heroes[active.code] || null : null;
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
    : `<div class="k78-missing-box"><strong>Bio missing.</strong> No English description text${active.bio_strkey ? ` for <code>${esc(active.bio_strkey)}</code>` : ""} in the local data.</div>`;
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
    gapParts.push("no local stance or skill rows for this hero code");
  } else if (stances.length) {
    if (gaps.stance_desc) gapParts.push(`${gaps.stance_desc} of ${stances.length} stance description${gaps.stance_desc === 1 ? "" : "s"} missing`);
    if (stanceIconGap) gapParts.push(`${stanceIconGap} of ${stances.length} stance icon${stanceIconGap === 1 ? "" : "s"} missing`);
    if (stanceResourceGap) gapParts.push(`${stanceResourceGap} of ${stances.length} raw stance resource row${stanceResourceGap === 1 ? "" : "s"} missing`);
    if (gaps.stance_name) gapParts.push(`${gaps.stance_name} of ${stances.length} stance name${gaps.stance_name === 1 ? "" : "s"} missing`);
    if (gaps.skill_name) gapParts.push(`${gaps.skill_name} of ${gaps.slots || 0} skill name${gaps.skill_name === 1 ? "" : "s"} missing`);
  }
  const gapBanner = gapParts.length
    ? `<div class="k78-gap-banner"><strong>Missing local data:</strong> ${esc(gapParts.join("; "))}. Missing does not prove the game has none.</div>`
    : "";
  const stanceHtml = stances.length
    ? stances.map(k78StanceHtml).join("")
    : '<div class="k78-empty-note"><strong>No local stance or skill rows.</strong> No stance was invented or force-joined for this hero code.</div>';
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
        <div class="char-portrait k78-hero-portrait">${characterPortraitHtml(active)}</div>
        ${hasArt ? "" : assetHtml}
        <div class="k78-hero-tags">
          <span class="badge k78-cat k78-cat--${catKey}">${esc(activeCat.label || "Hero")}</span>
          ${rosterBadge}
          <span class="badge char-code">${esc(active.code)}</span>
          ${scoutVariantBadgeHtml(variants)}
        </div>
        <h2 class="k78-hero-name">${esc(active.name)}</h2>
        <div class="k78-hero-lede">${esc(lede)}</div>
        <div class="k78-chips">${chips}</div>
        ${bio}
        <dl class="k78-facts">
          <div><dt>Roster</dt><dd>${esc(rosterLine)}</dd></div>
          <div><dt>Collection source</dt><dd>${collections}</dd></div>
          <div><dt>Progression</dt><dd>${esc(progressionText)}</dd></div>
          <div><dt>Totals</dt><dd>${esc(totals)}</dd></div>
        </dl>
        ${hasArt ? assetHtml : ""}
      </aside>
      <section class="k78-hero-main">
        ${variantStrip}
        <div class="k84-tabs" role="tablist" aria-label="Hero details">
          ${[["overview", "Overview"], ["stats", "Stats &amp; growth"], ["stances", "Stances &amp; skills"]].map(([tabId, label]) => `<button type="button" class="k84-tab${tabId === defaultHeroTab ? " active" : ""}" role="tab" data-act="hero-tab" data-tab="${tabId}" aria-selected="${tabId === defaultHeroTab ? "true" : "false"}">${label}</button>`).join("")}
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
            <span class="k78-main-meta">Level slider · readable text · local table values</span>
          </div>
          ${gapBanner}
          ${stanceHtml}
        </div>
      </section>
      <div class="k78-source-note">
        Skill cards show readable text for the selected skill level. Move the slider to recalculate substituted values, gate level, SP cost, range and targets from each local skill level row; cooldowns are shown in seconds.
        Stats, growth, promotion and awakening rows come from local K78/K84 outputs; readable text uses Lv 1 values by default, replaces them with that level's raw local values when the slider moves, and converts ms to seconds only when the template says "seconds". No damage formula is added.
        Hero portraits use local 512×512 <code>IMG_Portrait_PC_*</code> textures; stance icons use exact stance-code matches from local atlas exports.
        Full skill levels remain in <code>outputs/k84_hero_details.json</code> and <code>outputs/k78_heroes.json</code>. Missing items mean absent from this local data or asset set, not proof the game has none.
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
  const html = `
    <button class="btn sm modal-close" data-close aria-label="Close">×</button>
    <div class="m-head"><div>
      <div class="m-title">${esc(headerTitle)}: ${esc(s.label)} ${gameSetDerivedBadge(s)}</div>
      <div class="m-sub">Set ${esc(s.set_index)} · ${esc(s.piece_count)} piece${s.piece_count === 1 ? "" : "s"} · ${esc(s.equip_row_count)} item row${s.equip_row_count === 1 ? "" : "s"}</div>
    </div></div>
    <div class="gset-note">${esc(labelNote)}</div>
    <div class="section-title">Pieces (${esc(s.piece_count)}) · unique item names</div>
    <div class="set-members gset-members">${piecesHtml || '<div style="color:var(--muted);font-size:13px">No member rows in cItemEquipTable.</div>'}</div>
    <div class="section-title">${esc(effectTitle)}</div>
    ${bonusHtml || '<div style="color:var(--muted);font-size:13px">No rows in cItemSetEffectTable for this SET_INDEX.</div>'}
    <div class="source-note">Source: <code>PatchTable_latest.bin</code> · <code>cItemEquipTable</code> SET_INDEX ${esc(s.set_index)} + <code>cItemSetEffectTable</code> SET_KEY ${esc((s.bonus_keys || []).join(" / "))}. Base stats: <code>cItemEquipTable</code> main + static minor slots (K82). Paired item IDs share a name (base + variant); if their stats differ, both variants are shown. Values are raw table values; labels and tier text use local UI strings.</div>`;
  openModal(html);
}

async function toggleOwned(id) {
  try {
    await api(`/api/state/owned/${id}/toggle`, { method: "POST" });
    await refreshState();
    showToast(owned.has(id) ? "Added to wishlist" : "Removed from wishlist");
    // keep the detail modal in sync if it was open for this item
    if (!$("#modal").hidden) {
      const btn = $("#modal-panel").querySelector('[data-act="own"], [data-act="unown"]');
      if (btn && String(btn.getAttribute("data-id")) === String(id)) {
        const isOwn = btn.getAttribute("data-act") === "own";
        btn.className = isOwn ? "btn danger sm" : "btn primary sm";
        btn.setAttribute("data-act", isOwn ? "unown" : "own");
        btn.textContent = isOwn ? "− Remove from wishlist" : "★ Add to wishlist";
      }
    }
  } catch (e) { showToast("Error: " + e.message, "err"); }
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
        const response = await em.downloadUpdate({ name: asset.name, downloadUrl: asset.downloadUrl, size: asset.size });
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
  const core = updateCoreApi();
  if (core && typeof core.platformLabel === "function") return core.platformLabel(platform);
  if (platform === "windows") return "Windows desktop";
  if (platform === "android") return "Android";
  return "App";
}

function initUpdateUi() {
  const btn = document.getElementById("update-btn");
  const runtime = detectUpdateRuntime();
  UPDATE_STATE.runtime = runtime;
  if (!btn) return;
  if (!runtime) {
    btn.hidden = true;
    return;
  }
  btn.hidden = false;
  const version = updateVersionText(runtime);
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
  const isWindows = runtime.platform === "windows";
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
          if (downloaded) {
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

/* ---------------- Global click and keyboard delegation ---------------- */
function onKeydownDelegate(e) {
  if (handleHeroCompareSearchKeydown(e)) return;
  if (e.key === "Tab") {
    const modal = $("#modal");
    if (!modal || modal.hidden) return;
    const panel = $("#modal-panel");
    if (!panel) return;
    const items = [...panel.querySelectorAll("button:not([tabindex='-1']), [href], input, select, textarea, [tabindex]:not([tabindex='-1'])")]
      .filter((el) => !el.disabled && el.getAttribute("tabindex") !== "-1" && el.offsetParent !== null);
    if (!items.length) return;
    const first = items[0], last = items[items.length - 1];
    if (e.shiftKey && document.activeElement === first) {
      e.preventDefault(); last.focus();
    } else if (!e.shiftKey && document.activeElement === last) {
      e.preventDefault(); first.focus();
    }
    return;
  }
  if (e.key !== "Enter" && e.key !== " ") return;
  const act = e.target && e.target.closest ? e.target.closest("[data-act]") : null;
  if (!act) return;
  if (act.matches && act.matches("button, a, input, select, textarea, [contenteditable='true']")) return;
  e.preventDefault();
  act.click();
}

function onClickDelegate(e) {
  const closeBtn = e.target.closest("[data-close]");
  if (closeBtn) { closeModal(); return; }
  if (!(e.target.closest && e.target.closest(".k84-compare-combo"))) closeHeroCompareLists();
  const act = e.target.closest("[data-act]");
  if (!act) return;
  const kind = act.getAttribute("data-act");
  if (kind === "close-global-search") { closeGlobalSearch(); return; }
  if (kind === "check-update") { openUpdateModal(); return; }
  if (kind === "update-download") { startUpdateDownload(); return; }
  if (kind === "update-install") { startUpdateInstall(); return; }
  if (kind === "update-retry") { runUpdateCheck(); return; }
  const id = act.getAttribute("data-id");
  if (kind === "clear-filter") clearFilterChip(act.getAttribute("data-filter"));
  else if (kind === "home") navigate("home");
  else if (kind === "section") navigate(act.getAttribute("data-section"));
  else if (kind === "subview") {
    const subName = act.getAttribute("data-sub");
    if (currentSection === "monsters") monsterSubView = subName; else { itemSubView = subName; craftMode = "recipes"; }
    monsterRegion = null;
    monsterShowAll = false;
    clearTopSearch();
    resetFilters();
    if (currentSection === "monsters" && monsterSubView === "farm") filters.sort = "ratio";
    if (currentSection === "monsters" && monsterSubView === "bosses") filters.sort = "level";
    configureToolbar(currentSection);
    render();
  }
  else if (kind === "item") {
    if (act.closest && act.closest("#favorites-panel")) closeShellPanels();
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
  else if (kind === "monster") openMonster(parseInt(id, 10));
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
  else if (kind === "hero-tab") switchHeroTab(act);
  else if (kind === "toggle-ladder") toggleK85Ladder(act);
  else if (kind === "goto-enhance") {
    closeModal();
    navigate("items");
    itemSubView = "enhance";
    resetFilters();
    configureToolbar("items");
    render();
    if (typeof window !== "undefined" && typeof window.scrollTo === "function") window.scrollTo(0, 0);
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
  else if (kind === "toggle-map-monster") toggleMapMonster(act);
  else if (kind === "toggle-k50-monster") toggleK50Monster(act);
  else if (kind === "highlight-map-monster") highlightMapMonster(act.getAttribute("data-id"));
  else if (kind === "highlight-map-marker") {
    const regionLabel = act.getAttribute("data-label") || "";
    if (regionLabel) highlightMapMonsterIds(act.getAttribute("data-monster-ids"), regionLabel);
    else highlightMapMonster(act.getAttribute("data-monster-ids"));
  }
  else if (kind === "clear-map-highlight") clearMapHighlight();
  else if (kind === "toggle-k50-item") toggleK50Item(act);
  else if (kind === "gset") openGameSet(id);
  else if (kind === "own" || kind === "unown") toggleOwned(parseInt(id, 10));
  else if (kind === "farm-here") { showFarmForMap(id); }
  else if (kind === "clear-farm-map") { clearFarmMapFilter(); }
  else if (kind === "goto") { closeModal(); navigate(id); }
}

function onInputDelegate(e) {
  const el = e && e.target;
  if (!el || !el.getAttribute) return;
  const kind = el.getAttribute("data-act");
  if (kind === "k85-slider") updateK85Slider(el);
  else if (kind === "k84-slider") updateK84Slider(el);
  else if (kind === "hero-compare-search") filterHeroCompareCombo(el, false);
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
  panel.innerHTML = k85StepPanelHtml(ladder, proIndex, stepNo);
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
  const detail = skillIndex ? k84SkillEntry({ index: skillIndex }) : null;
  const lv = detail ? k84LevelByNumber(detail, level) : null;
  const first = detail && Array.isArray(detail.levels) && detail.levels.length ? detail.levels[0] : null;
  if (input.setAttribute) {
    const aria = lv
      ? `Level ${level}, gate level ${lv.req}, SP cost ${lv.sp}, range ${lv.range}, targets ${lv.targets}`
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

/* ---------------- K74: Data Adapter Layer ---------------- */
function adaptItem(raw) {
  if (!raw) return null;
  return {
    id: raw.id != null ? raw.id : null,
    name: raw.name_en || raw.name || "",
    name_ko: raw.name_ko || null,
    type: raw.type || "",
    category: raw.category || "",
    rarity: raw.rarity || "Normal",
    stats: raw.stats || null,
    set_bonuses: raw.set_bonuses || null,
    drops_from: Array.isArray(raw.drops_from) ? raw.drops_from : [],
    source_verified: raw.source_verified === true,
    source_note: raw.source_note || null,
    source_type: raw.source_type || null,
    is_codex_piece: raw.is_codex_piece === true,
    total_sources: raw.total_sources || 0,
    stat_provenance: raw.stat_provenance || null,
  };
}

function adaptMonster(raw) {
  if (!raw) return null;
  return {
    id: raw.id != null ? raw.id : null,
    name: raw.name_en || raw.name || "",
    level: raw.level != null ? raw.level : null,
    grade: raw.grade || "Normal",
    model_key: raw.model_key || null,
    drop_group_id: raw.drop_group_id || null,
    drops: Array.isArray(raw.drops) ? raw.drops : [],
    drop_rates: raw.drop_rates || {},
    zero_loot: raw.zero_loot === true,
    map_locations: Array.isArray(raw.map_locations) ? raw.map_locations : [],
    verified_map_locations: Array.isArray(raw.verified_map_locations) ? raw.verified_map_locations : [],
  };
}

function adaptMap(raw) {
  if (!raw) return null;
  return {
    id: raw.id != null ? raw.id : null,
    name: raw.name_en || raw.name || "",
    name_ko: raw.name_ko || null,
    area: raw.area_en || raw.area || "",
    region: raw.region || "",
    floor: raw.floor || null,
    description: raw.description_en || null,
    world_key: raw.world_key || null,
    image: raw.image || null,
    map_image: raw.map_image || null,
    monsters: Array.isArray(raw.monsters) ? raw.monsters : [],
    verified_monsters: Array.isArray(raw.verified_monsters) ? raw.verified_monsters : [],
    monster_count: raw.monster_count || 0,
    has_spawn_records: raw.has_spawn_records === true,
    no_spawn_data: raw.no_spawn_data === true,
  };
}

function adaptCharacter(raw) {
  if (!raw) return null;
  return {
    id: raw.id != null ? raw.id : null,
    name: raw.name || raw.name_en || "",
    code: raw.code || null,
    icon: raw.icon || null,
    asset_key: raw.asset_key || null,
    variants: Array.isArray(raw.variants) ? raw.variants : [],
  };
}

/* ---------------- K74: Evidence Presentation System ---------------- */
const EVIDENCE_LABELS = {
  NATIVE_ROW_VERIFIED: "Verified",
  MAP_VIEW_VERIFIED: "Verified (in-game)",
  CSV_DERIVED: "CSV-derived",
  WIKI_DERIVED: "Wiki reference",
  EXTERNAL_CORROBORATED: "Corroborated",
  STRUCTURAL_CANDIDATE: "Candidate",
  UNRESOLVED: "Unresolved",
};

function evidenceBadge(type, technical) {
  const label = EVIDENCE_LABELS[type] || type || "Unknown";
  const cls = (type || "").toLowerCase().replace(/_/g, "-");
  const techDetail = technical
    ? `<details class="evidence-tech-details"><summary>Technical details</summary><code>${esc(JSON.stringify(technical))}</code></details>`
    : "";
  return `<span class="badge evidence-${cls}" title="${esc(label)}">${esc(label)}</span>${techDetail}`;
}

/* ---------------- K74: Search Index ---------------- */
const SEARCH_INDEX_K74 = { items: [], monsters: [], characters: [], maps: [] };

function buildSearchIndex() {
  SEARCH_INDEX_K74.items = (DB.items || []).map((it) => ({
    type: "item",
    id: it.id,
    name: (it.name || it.name_en || "").toLowerCase(),
    category: (it.category || "").toLowerCase(),
    rarity: (it.rarity || "").toLowerCase(),
    ref: it,
  }));
  SEARCH_INDEX_K74.monsters = (DB.monsters || []).map((m) => ({
    type: "monster",
    id: m.id,
    name: (m.name || m.name_en || "").toLowerCase(),
    level: m.level,
    grade: (m.grade || "").toLowerCase(),
    ref: m,
  }));
  SEARCH_INDEX_K74.characters = (DB.characters || []).map((c) => ({
    type: "character",
    id: c.id,
    name: (c.name || c.name_en || "").toLowerCase(),
    code: (c.code || "").toLowerCase(),
    job: (c.job || "").toLowerCase(),
    attack: (c.attack || "").toLowerCase(),
    ref: c,
  }));
  SEARCH_INDEX_K74.maps = (DB.maps || [])
    .filter((mp) => !isHiddenTestMap(mp))
    .map((mp) => ({
      type: "map",
      id: mp.id,
      name: (mp.name || mp.name_en || "").toLowerCase(),
      area: (mp.area_en || mp.area || "").toLowerCase(),
      ref: mp,
    }));
}

function globalSearch(query) {
  if (!query || !query.trim()) return { items: [], monsters: [], characters: [], maps: [], total: 0 };
  if (SEARCH_INDEX_K74.items.length === 0 && (DB.items.length || DB.monsters.length || DB.characters.length || DB.maps.length)) {
    buildSearchIndex();
  }
  const q = query.trim().toLowerCase();
  const isNumeric = /^\d+$/.test(q);
  const results = { items: [], monsters: [], characters: [], maps: [], total: 0 };
  const index = SEARCH_INDEX_K74;

  if (isNumeric) {
    const numId = parseInt(q, 10);
    results.items = index.items.filter((e) => e.id === numId || String(e.id) === q);
    results.monsters = index.monsters.filter((e) => e.id === numId || String(e.id) === q);
    results.characters = index.characters.filter((e) => e.id === numId || String(e.id) === q);
    results.maps = index.maps.filter((e) => e.id === numId || String(e.id) === q);
  } else {
    results.items = index.items.filter((e) => e.name.includes(q) || e.category.includes(q) || e.rarity.includes(q));
    results.monsters = index.monsters.filter((e) => e.name.includes(q) || e.grade.includes(q));
    results.characters = index.characters.filter((e) => e.name.includes(q) || e.code.includes(q) || e.job.includes(q) || e.attack.includes(q));
    results.maps = index.maps.filter((e) => e.name.includes(q) || e.area.includes(q));
  }

  results.total = results.items.length + results.monsters.length + results.characters.length + results.maps.length;
  return results;
}

/* ---------------- K74: Reduced Motion CSS injection ---------------- */
function injectReducedMotionCSS() {
  const style = document.createElement("style");
  style.textContent = "@media (prefers-reduced-motion: reduce) { *, *::before, *::after { animation-duration: 0.01ms !important; animation-iteration-count: 1 !important; transition-duration: 0.01ms !important; scroll-behavior: auto !important; } }";
  document.head.appendChild(style);
}

/* Initialize K74 features after boot */
const _origBoot = boot;
// We'll hook into boot by wrapping the navigate call at end of boot
// Instead, patch boot to call buildSearchIndex and injectReducedMotionCSS
const _k74BootPatch = () => {
  try { buildSearchIndex(); } catch (e) { /* ignore */ }
  try { injectReducedMotionCSS(); } catch (e) { /* ignore */ }
};
// Patch: override the end of boot by monkey-patching navigate
const _origNavigate = navigate;
navigate = function(section) {
  _origNavigate(section);
  // Rebuild search index if data changed (no-op if already built)
  if (SEARCH_INDEX_K74.items.length === 0 && DB.items.length > 0) buildSearchIndex();
};

// Build index after initial load
setTimeout(() => { try { buildSearchIndex(); } catch (e) {} }, 0);
injectReducedMotionCSS();

/* ---------------- K86: Persistent search and Favorites ---------------- */
let topSearchSuggestTimer = null;

function hideTopSearchResults() {
  if (topSearchSuggestTimer) { clearTimeout(topSearchSuggestTimer); topSearchSuggestTimer = null; }
  const box = document.getElementById("top-search-results");
  if (!box) return;
  box.hidden = true;
  box.innerHTML = "";
}

function clearTopSearch() {
  const input = document.getElementById("top-search-input");
  if (input) input.value = "";
  hideTopSearchResults();
}

function closeShellPanels() {
  hideTopSearchResults();
  const favPanel = document.getElementById("favorites-panel");
  const favBtn = document.getElementById("top-owned");
  if (favPanel) favPanel.hidden = true;
  if (favBtn) favBtn.setAttribute("aria-expanded", "false");
}

function renderTopSearchSuggestions(rawQuery) {
  const box = document.getElementById("top-search-results");
  if (!box) return;
  const q = (rawQuery || "").trim();
  if (!q) { hideTopSearchResults(); return; }
  const r = globalSearch(q);
  const groups = [
    { key: "items", label: "Items", type: "Item", icon: "◈" },
    { key: "monsters", label: "Monsters", type: "Monster", icon: "☠" },
    { key: "characters", label: "Heroes", type: "Hero", icon: "♙" },
    { key: "maps", label: "Maps", type: "Map", icon: "🗺️" },
  ];
  const perGroup = 3;
  let shown = 0;
  let html = "";
  for (const g of groups) {
    const list = r[g.key] || [];
    if (!list.length) continue;
    html += `<div class="ts-group"><div class="ts-group-title"><span>${g.icon} ${g.label}</span><span class="ts-count">${list.length}</span></div>`;
    for (const e of list.slice(0, perGroup)) {
      const name = e.ref.name || e.ref.name_en || e.ref.baseName || "Unknown";
      html += `<button type="button" class="ts-row" role="option" data-ts-type="${g.key}" data-ts-id="${esc(e.id)}"><span class="ts-icon" aria-hidden="true">${g.icon}</span><span class="ts-name">${esc(name)}</span><span class="ts-meta"><span class="ts-type">${g.type}</span> ID ${esc(e.id)}</span></button>`;
      shown++;
    }
    html += "</div>";
  }
  if (!shown) html = '<div class="ts-empty">No results found.</div>';
  else html += `<button type="button" class="ts-all" data-ts-all="1">See all ${r.total} result${r.total === 1 ? "" : "s"} →</button>`;
  box.innerHTML = html;
  box.hidden = false;
}

function openTopSearchResult(type, id) {
  if (type === "items") openItem(parseInt(id, 10));
  else if (type === "monsters") openMonster(parseInt(id, 10));
  else if (type === "characters") openCharacter(id);
  else if (type === "maps") openMap(id);
}

function openGlobalSearchWithQuery(query) {
  openGlobalSearch();
  const input = document.getElementById("global-search-input");
  if (input) {
    input.value = query;
    renderGlobalSearchResults(query);
    input.focus();
  }
}

function renderFavoritesPanel() {
  const panel = document.getElementById("favorites-panel");
  if (!panel) return;
  const items = [...owned]
    .map((id) => byId.item.get(Number(id)))
    .filter(Boolean)
    .sort((a, b) => String(a.name || "").localeCompare(String(b.name || "")));
  if (!items.length) {
    panel.innerHTML = `<div class="fav-head"><strong>Favorites</strong><span>0 items</span></div><div class="fav-empty"><div class="fav-empty-icon" aria-hidden="true">☆</div><div><strong>No favorites yet.</strong><br>Open an item and choose <b>★ Add to wishlist</b> to save it here.</div></div>`;
    return;
  }
  panel.innerHTML = `<div class="fav-head"><strong>Favorites</strong><span>${items.length} item${items.length === 1 ? "" : "s"}</span></div><div class="fav-group-title">◈ Items (${items.length})</div><div class="fav-list">${items.map((it) => `<button type="button" class="fav-row" data-act="item" data-id="${esc(it.id)}" title="Open ${esc(it.name)}"><span class="fav-thumb">${iconInner("item", it.id, true)}</span><span class="fav-info"><span class="fav-name">${esc(it.name || `Item ${it.id}`)}</span><span class="fav-meta">${esc(it.type || "")}${it.category ? ` · ${esc(it.category)}` : ""}</span></span></button>`).join("")}</div>`;
}

function initShellControls() {
  const topInput = document.getElementById("top-search-input");
  const results = document.getElementById("top-search-results");
  const favBtn = document.getElementById("top-owned");
  const favPanel = document.getElementById("favorites-panel");
  if (topInput && results) {
    topInput.addEventListener("input", () => {
      if (topSearchSuggestTimer) clearTimeout(topSearchSuggestTimer);
      const value = topInput.value;
      topSearchSuggestTimer = setTimeout(() => {
        topSearchSuggestTimer = null;
        if (topInput.value !== value) return;
        renderTopSearchSuggestions(value);
      }, 120);
    });
    topInput.addEventListener("focus", () => {
      if (topInput.value.trim()) renderTopSearchSuggestions(topInput.value);
    });
    topInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        const q = topInput.value.trim();
        if (q) { hideTopSearchResults(); openGlobalSearchWithQuery(q); }
      } else if (e.key === "Escape") {
        hideTopSearchResults();
      }
    });
    results.addEventListener("click", (e) => {
      const allBtn = e.target.closest("[data-ts-all]");
      if (allBtn) {
        const q = topInput.value.trim();
        hideTopSearchResults();
        if (q) openGlobalSearchWithQuery(q);
        return;
      }
      const row = e.target.closest(".ts-row");
      if (!row) return;
      const type = row.getAttribute("data-ts-type");
      const id = row.getAttribute("data-ts-id");
      hideTopSearchResults();
      openTopSearchResult(type, id);
    });
  }
  if (favBtn && favPanel) {
    favBtn.addEventListener("click", () => {
      const willOpen = favPanel.hidden;
      closeShellPanels();
      if (willOpen) {
        renderFavoritesPanel();
        favPanel.hidden = false;
        favBtn.setAttribute("aria-expanded", "true");
      }
    });
  }
  const filterToggle = document.getElementById("filter-toggle");
  const filterBar = document.getElementById("collection-toolbar");
  if (filterToggle && filterBar) {
    filterToggle.addEventListener("click", () => {
      const willOpen = !filterBar.classList.contains("filters-open");
      filterBar.classList.toggle("filters-open", willOpen);
      filterToggle.setAttribute("aria-expanded", String(willOpen));
    });
  }
  document.addEventListener("click", (e) => {
    if (!e.target.closest(".top-search") && !e.target.closest(".top-end")) closeShellPanels();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    const favOpen = favPanel && !favPanel.hidden;
    const resultsOpen = results && !results.hidden;
    if (favOpen || resultsOpen) closeShellPanels();
  });
}

/* ---------------- K74: Global Search Overlay ---------------- */
function openGlobalSearch() {
  const existing = document.getElementById("global-search-overlay");
  if (existing) { existing.remove(); return; }
  const overlay = document.createElement("div");
  overlay.id = "global-search-overlay";
  overlay.className = "global-search-overlay";
  overlay.innerHTML = `
    <div class="global-search-backdrop" data-act="close-global-search"></div>
    <div class="global-search-panel" role="dialog" aria-modal="true" aria-label="Global search">
      <div class="global-search-header">
        <input id="global-search-input" class="input" type="text" placeholder="Search items, monsters, characters, maps..." autofocus />
        <button class="btn sm" data-act="close-global-search">Close</button>
      </div>
      <div id="global-search-results" class="global-search-results"></div>
    </div>`;
  document.body.appendChild(overlay);
  const input = document.getElementById("global-search-input");
  let debounceTimer = null;
  input.addEventListener("input", () => {
    if (debounceTimer) clearTimeout(debounceTimer);
    debounceTimer = setTimeout(() => renderGlobalSearchResults(input.value), 150);
  });
  input.addEventListener("keydown", (e) => {
    if (e.key === "Escape") { closeGlobalSearch(); }
  });
  renderGlobalSearchResults("");
  input.focus();
}

function closeGlobalSearch() {
  const overlay = document.getElementById("global-search-overlay");
  if (overlay) overlay.remove();
}

function renderGlobalSearchResults(query) {
  const container = document.getElementById("global-search-results");
  if (!container) return;
  if (!query || !query.trim()) {
    container.innerHTML = '<div class="empty-state"><div class="big">🔍</div><div>Type to search across all collections.</div></div>';
    return;
  }
  const r = globalSearch(query);
  if (r.total === 0) {
    container.innerHTML = '<div class="empty-state"><div class="big">🔍</div><div>No results found.</div></div>';
    return;
  }
  let html = `<div class="search-result-count">${r.total} result${r.total === 1 ? "" : "s"}</div>`;
  const sections = [
    { key: "items", label: "Items", icon: "◈", open: (e) => openItem(e.id) },
    { key: "monsters", label: "Monsters", icon: "☠", open: (e) => openMonster(e.id) },
    { key: "characters", label: "Characters", icon: "♙", open: (e) => openCharacter(e.id) },
    { key: "maps", label: "Maps", icon: "🗺️", open: (e) => openMap(e.id) },
  ];
  for (const sec of sections) {
    const list = r[sec.key];
    if (!list.length) continue;
    html += `<div class="search-group"><div class="search-group-title">${sec.icon} ${sec.label} (${list.length})</div>`;
    for (const e of list.slice(0, 20)) {
      const name = e.ref.name || e.ref.name_en || e.ref.baseName || "Unknown";
      html += `<div class="search-result-row" role="button" tabindex="0" aria-label="Open ${esc(name)}" data-gs-type="${sec.key}" data-gs-id="${e.id}">
        <span class="search-result-icon">${sec.icon}</span>
        <span class="search-result-name">${esc(name)}</span>
        <span class="search-result-id">ID ${e.id}</span>
      </div>`;
    }
    if (list.length > 20) html += `<div class="search-result-more">+${list.length - 20} more</div>`;
    html += `</div>`;
  }
  container.innerHTML = html;
  // Wire click handlers
  container.querySelectorAll(".search-result-row").forEach((row) => {
    const openResult = () => {
      const type = row.getAttribute("data-gs-type");
      const id = row.getAttribute("data-gs-id");
      closeGlobalSearch();
      if (type === "items") openItem(parseInt(id, 10));
      else if (type === "monsters") openMonster(parseInt(id, 10));
      else if (type === "characters") openCharacter(id);
      else if (type === "maps") openMap(id);
    };
    row.addEventListener("click", openResult);
    row.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") { e.preventDefault(); openResult(); }
    });
  });
}

// Keyboard shortcut for global search
document.addEventListener("keydown", (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key === "k") {
    e.preventDefault();
    openGlobalSearch();
  }
});

/* ---------------- K74: Angelus Ring regression fixture ---------------- */
// Angelus Ring (Item_ID 4010840003) is used as a targeted item-detail test fixture.
// No special-casing needed; standard item detail handles it.
// Test: verify item exists in dataset and opens correctly.

