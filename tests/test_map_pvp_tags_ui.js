// Behavior tests for native map Peace / PvP tags (cMapBasicTable PK_TYPE).
// Run: node tests/test_map_pvp_tags_ui.js
"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ROOT = path.join(__dirname, "..");
const APP_JS = path.join(ROOT, "static", "js", "app.js");
const SEARCH_JS = path.join(ROOT, "static", "js", "search.js");
const CSS = fs.readFileSync(path.join(ROOT, "static", "css", "styles.css"), "utf8");
const gem = JSON.parse(fs.readFileSync(path.join(ROOT, "data", "gem_loot_finder.json"), "utf8"));
const mm = JSON.parse(fs.readFileSync(path.join(ROOT, "data", "monster_map_complete.json"), "utf8"));
const regions = JSON.parse(fs.readFileSync(path.join(ROOT, "data", "map_spawn_regions.json"), "utf8"));
const rion = JSON.parse(fs.readFileSync(path.join(ROOT, "data", "rion_dungeon_audit.json"), "utf8"));
const pvpTags = JSON.parse(fs.readFileSync(path.join(ROOT, "data", "map_pvp_tags.json"), "utf8"));
const zoneArt = JSON.parse(fs.readFileSync(path.join(ROOT, "static", "images", "maps", "zone_maps.json"), "utf8"));
const locations = JSON.parse(fs.readFileSync(path.join(ROOT, "data", "map_locations.json"), "utf8"));
const weekly = JSON.parse(fs.readFileSync(path.join(ROOT, "data", "weekly_dungeons.json"), "utf8"));

function makeClassList() {
  const set = new Set();
  return {
    add(...names) { names.forEach((n) => set.add(n)); },
    remove(...names) { names.forEach((n) => set.delete(n)); },
    toggle(name, force) {
      if (force === undefined) { set.has(name) ? set.delete(name) : set.add(name); }
      else if (force) set.add(name); else set.delete(name);
    },
    contains(name) { return set.has(name); },
  };
}
function makeEl(id) {
  return {
    id, hidden: false, innerHTML: "", textContent: "", value: "", checked: false,
    selectedIndex: -1, options: [], className: "", attrs: {}, classList: makeClassList(),
    setAttribute(k, v) { this.attrs[k] = String(v); },
    removeAttribute(k) { delete this.attrs[k]; },
    getAttribute(k) { return this.attrs[k] != null ? this.attrs[k] : null; },
    _listeners: {}, focus() {}, scrollIntoView() {},
    addEventListener(type, fn) { (this._listeners[type] || (this._listeners[type] = [])).push(fn); },
  };
}
const elementIds = [
  "collection-toolbar", "filter-chips", "filter-toggle", "toolbar-filters", "f1", "f2", "f3", "fSort",
  "zero-loot-wrap", "zero-loot-toggle", "codex-wrap", "codex-toggle", "droppable-wrap", "droppable-toggle",
  "verified-spawns-wrap", "verified-spawns-toggle", "map-level-wrap", "map-level-min", "map-level-max",
  "map-boss-wrap", "map-boss-toggle", "search", "grid", "section-sub", "modal", "modal-panel",
];
const elements = {};
elementIds.forEach((id) => { elements[id] = makeEl(id); });
elements["toolbar-filters"].hidden = true;
elements["modal"].hidden = true;
["zero-loot-wrap", "codex-wrap", "droppable-wrap", "verified-spawns-wrap", "map-level-wrap", "map-boss-wrap"].forEach((id) => { elements[id].hidden = true; });

let capturedModal = { html: "", panelClass: "" };
const sandbox = {
  console,
  performance: { now: () => 0 },
  setTimeout: () => 0,
  clearTimeout: () => {},
  window: { scrollTo() {} },
  document: {
    activeElement: null,
    addEventListener() {},
    getElementById(id) { return elements[id] || null; },
    querySelector(sel) { return sel && sel.startsWith("#") ? (elements[sel.slice(1)] || null) : null; },
    querySelectorAll() { return []; },
    createElement() { return { textContent: "", style: {}, setAttribute() {}, appendChild() {}, remove() {}, click() {} }; },
    head: { appendChild() {} },
    body: { style: {}, appendChild() {} },
  },
  localStorage: { getItem() { return null; }, setItem() {}, removeItem() {} },
  __gem: gem, __mm: mm, __regions: regions, __rion: rion, __pvp: pvpTags,
  __zoneArt: zoneArt, __locations: locations, __weekly: weekly,
  __capture(html, panelClass) { capturedModal = { html: String(html), panelClass: String(panelClass || "") }; },
};
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(APP_JS, "utf8"), sandbox, { filename: "static/js/app.js" });
vm.runInContext(fs.readFileSync(SEARCH_JS, "utf8"), sandbox, { filename: "static/js/search.js" });

function run(code) { return vm.runInContext(code, sandbox); }
function plain(html) {
  return String(html).replace(/<[^>]*>/g, " ").replace(/&#39;/g, "'").replace(/&amp;/g, "&").replace(/&quot;/g, "\"").replace(/\s+/g, " ");
}
let passed = 0;
let failed = 0;
function assert(condition, msg) {
  if (condition) passed++;
  else { failed++; console.error("FAIL: " + msg); }
}
function assertEqual(actual, expected, msg) {
  if (actual === expected) passed++;
  else { failed++; console.error("FAIL: " + msg + " (expected " + JSON.stringify(expected) + ", got " + JSON.stringify(actual) + ")"); }
}

run(`
  DB.items = __gem.items || [];
  DB.monsters = __gem.monsters || [];
  DB.maps = __gem.maps || [];
  DB.monster_codex = __gem.monster_codex || [];
  DB.monsterProfiles = null;
  DB.characters = [];
  DB.items.forEach((x) => { if (x.name == null) x.name = x.name_en || ""; byId.item.set(x.id, x); });
  DB.monsters.forEach((x) => {
    if (x.name == null) x.name = x.name_en || "";
    byId.monster.set(x.id, x);
    if (x.name && !monstersByName.has(x.name)) monstersByName.set(x.name, []);
    if (x.name) monstersByName.get(x.name).push(x);
  });
  DB.maps.forEach((x) => {
    if (x.name == null) x.name = x.name_en || "";
    if (x.area == null) x.area = x.area_en || "";
    byId.map.set(x.id, x);
    if (x.world_key) GEM_MAP_BY_WK.set(x.world_key, x);
  });
  Object.entries(__mm.monsters || {}).forEach(([idStr, m]) => {
    MONSTER_MAP_LOOKUP[Number(idStr)] = {
      verified_locations: m.verified_locations || [],
      inferred_locations: m.inferred_locations || [],
      drops: m.drops || [],
      level: m.level,
      is_target: m.is_target,
      verified: m.verified,
    };
  });
  Object.values(__mm.maps || {}).forEach((map) => {
    if (!map.world_key) return;
    MAP_META[map.world_key] = {
      world_key: map.world_key,
      no_monsters: map.no_monsters === true,
      classification: map.classification || "",
      map_name_en: map.map_name_en || "",
      area_name_en: map.area_name_en || "",
      display_name: map.display_name || "",
      monster_ids: (map.monster_ids || []).map(Number),
      base_monster_ids: (map.base_monster_ids || []).map(Number),
      verified_monster_ids: (map.verified_monster_ids || []).map(Number),
      patch_inferred_monster_ids: (map.patch_inferred_monster_ids || []).map(Number),
      patch_map_indices: map.patch_map_indices || [],
      patch_zones: map.patch_zones || [],
      variant: map.variant || "",
      parent_world_key: map.parent_world_key || "",
      thumbnail_world_key: map.thumbnail_world_key || "",
      hidden_test: map.hidden_test === true,
      is_weekly_dungeon: map.is_weekly_dungeon === true,
    };
  });
  Object.assign(ZONE_ART, __zoneArt || {});
  Object.entries(__regions.maps || {}).forEach(([wk, m]) => { NATIVE_MAP_SPAWNS[wk] = m; });
  Object.entries(__locations.maps || {}).forEach(([wk, m]) => { MAP_LOCATIONS[wk] = m; });
  Object.assign(WEEKLY_DUNGEONS, __weekly);
  applyWeeklyDungeonDrops();
  Object.assign(RION_DUNGEON_AUDIT, __rion);
  applyRionDungeonAudit();
  Object.assign(MAP_PVP_TAGS, __pvp);
  monsterView = dedupeMonsters();
  _buildSearchIndexes();
  buildSearchIndex();
  openModal = function(html, panelClass) { __capture(html, panelClass); };
`);

function mapByKey(worldKey) {
  return run(`DB.maps.find((m) => m.world_key === ${JSON.stringify(worldKey)})`);
}
function mapCardHtml(worldKey) {
  return run(`mapCard(DB.maps.find((m) => m.world_key === ${JSON.stringify(worldKey)}))`);
}
function openMapHtml(worldKey) {
  const m = mapByKey(worldKey);
  capturedModal = { html: "", panelClass: "" };
  run(`openMap(${JSON.stringify(m.id)})`);
  return capturedModal.html;
}

// ---- 1. Every visible and hidden app map gets exactly one Peace or PvP tag ----
const allMapKeys = run(`DB.maps.map((m) => m.world_key)`);
assertEqual(allMapKeys.length, 66, "app has 66 maps after the Rion overlay");
assertEqual(new Set(allMapKeys).size, 66, "app map world keys are unique");
for (const wk of allMapKeys) {
  const card = mapCardHtml(wk);
  const matches = card.match(/data-map-pvp="(peace|pvp)"/g) || [];
  assertEqual(matches.length, 1, `${wk} map card has one PvP/Peace badge`);
  const expected = pvpTags.maps[wk].tag;
  assert(card.includes(`>${expected}</span>`), `${wk} card tag text is ${expected}`);
  assert(card.includes(`map-pvp-badge--${expected === "Peace" ? "peace" : "pvp"}`), `${wk} card badge class matches ${expected}`);
  assert(card.includes(`title="Map trigger: PK_TYPE ${pvpTags.maps[wk].pk_type}`), `${wk} card tooltip shows the native PK_TYPE trigger`);
}

// ---- 2. Hero Trials halls show Peace and the dove (Peace) icon asset source ----
const heroTrials = run(`groupMapsByArea(visibleMaps()).find((g) => g.area === "Hero Trials")`);
assert(heroTrials && heroTrials.maps.length === 7, "Hero Trials category has 7 halls");
for (const m of heroTrials.maps) {
  const card = mapCardHtml(m.world_key);
  assert(card.includes("map-pvp-badge--peace") && card.includes(">Peace</span>"), `${m.world_key} Hero Trials card is tagged Peace`);
  assert(card.includes("Map trigger: PK_TYPE SAFE · Safe Zone · map "), "card tooltip names PK_TYPE SAFE and Safe Zone");
  const tag = pvpTags.maps[m.world_key];
  assertEqual(tag.pk_icon_asset, "SPR_Icon_Zone_Peace", `${m.world_key} uses the game's Peace icon asset`);
}
capturedModal = { html: "", panelClass: "" };
run(`openRegion("Hero Trials")`);
const regionHtml = capturedModal.html;
assert(regionHtml.includes("Hero Trials") && regionHtml.includes("map-pvp-badge--peace"), "Hero Trials region modal lists Peace-tagged hall cards");
assertEqual((regionHtml.match(/map-pvp-badge--pvp/g) || []).length, 0, "Hero Trials region modal has no PvP-tagged hall cards");

// ---- 2b. Maps hub region cards summarize map tags ----
function regionCardHtml(area) {
  return run(`mapRegionCard(groupMapsByArea(visibleMaps()).find((g) => g.area === ${JSON.stringify(area)}))`);
}
const hubGroups = run(`groupMapsByArea(visibleMaps())`);
assertEqual(hubGroups.length, 7, "Maps hub has 7 region cards");
const heroHub = regionCardHtml("Hero Trials");
assert(heroHub.includes('class="region-pvp-summary"') && heroHub.includes('data-region-pvp="peace"'), "Hero Trials hub card has a Peace summary");
assert(heroHub.includes(">Peace</span>") && !heroHub.includes("map-pvp-count"), "Hero Trials hub card shows one uniform Peace tag");
assert(heroHub.includes('title="All 7 maps tagged Peace"'), "Hero Trials hub card explains all 7 maps are Peace");
const katovicHub = regionCardHtml("Katovic Snowfield");
assert(katovicHub.includes('data-region-pvp="pvp"') && katovicHub.includes(">PvP</span>"), "Katovic hub card shows a uniform PvP tag");
assert(katovicHub.includes('title="1 map tagged PvP"'), "single-map hub card uses singular wording");
for (const [area, peace, pvp] of [
  ["Cite de Reboldoeux", 14, 1],
  ["City of Auch", 2, 9],
  ["Dungeon", 3, 4],
  ["Los Toldos", 1, 1],
  ["The Port of Coimbra", 4, 15],
]) {
  const card = regionCardHtml(area);
  assert(card.includes("region-pvp-summary"), `${area} hub card has a tag summary`);
  assert(card.includes(`map-pvp-count--peace" title="${peace} map${peace === 1 ? "" : "s"} tagged Peace">Peace ${peace}</span>`), `${area} hub card shows Peace ${peace}`);
  assert(card.includes(`map-pvp-count--pvp" title="${pvp} map${pvp === 1 ? "" : "s"} tagged PvP">PvP ${pvp}</span>`), `${area} hub card shows PvP ${pvp}`);
  assert(!card.includes("data-region-pvp"), `${area} mixed hub card does not claim a single tag`);
}
assertEqual(run(`regionPvpSummaryHtml([{ world_key: "WORLD_UNKNOWN_MAP" }])`), "", "region summary hides when no map has a tag");
assertEqual(run(`regionPvpSummaryHtml([])`), "", "empty region summary is empty");

// ---- 3. Key map cards: cities/fields, Rion, Land of the Dead, Arena, RvR ----
const expectedCards = {
  WORLD_COIMBRACITY_01: "Peace",
  WORLD_REBOLDOEUXFIELD_01: "Peace",
  WORLD_RIONDUNGEON_01: "Peace",
  WORLD_RIONDUNGEON_02: "Peace",
  WORLD_RIONDUNGEON_03: "Peace",
  WORLD_COIMBRAFIELD_01: "PvP",
  WORLD_LOSTOLDOSBATTLE_01: "PvP",
  WORLD_ARENABATTLE_01: "PvP",
  WORLD_DEADMANGROUND_01: "PvP",
  WORLD_DEADMANGROUND_04: "PvP",
  WORLD_KATOVICBATTLE2_01: "PvP",
  WORLD_COLONYWAR_01: "PvP",
};
for (const [wk, tag] of Object.entries(expectedCards)) {
  const card = mapCardHtml(wk);
  assert(card.includes(`>${tag}</span>`), `${wk} card is tagged ${tag}`);
}
const rionCard = mapCardHtml("WORLD_RIONDUNGEON_01");
const weeklyCard = mapCardHtml("WORLD_WEEKLYDUNGEONMON_01");
assert(rionCard.includes(">Peace</span>") && !rionCard.includes("map-pvp-badge--pvp"), "Rion Dungeon card is only tagged Peace");
assert(weeklyCard.includes(">Peace</span>") && weeklyCard.includes("weekly"), "Hero Trials card keeps its weekly badge beside Peace");

// ---- 4. Map detail modal: title badge and summary fact with raw trigger ----
for (const [wk, tag, detail] of [
  ["WORLD_WEEKLYDUNGEONFRI_01", "Peace", "Safe Zone · PK_TYPE SAFE"],
  ["WORLD_RIONDUNGEON_03", "Peace", "Safe Zone · PK_TYPE SAFE"],
  ["WORLD_REBOLDOEUXBATTLE3_01", "Peace", "Safe Zone · PK_TYPE SAFE"],
  ["WORLD_COIMBRACITY_01", "Peace", "Safe Zone · PK_TYPE SAFE"],
  ["WORLD_LOSTOLDOSBATTLE_01", "PvP", "Lawless Zone · PK_TYPE FREE_PK"],
  ["WORLD_ARENABATTLE_01", "PvP", "Lawless Zone · PK_TYPE FREE_PK"],
  ["WORLD_DEADMANGROUND_02", "PvP", "Brawl Zone · PK_TYPE FREE_PK_ALL"],
  ["WORLD_COIMBRAFIELD_01", "PvP", "Conflict Zone · PK_TYPE PK"],
  ["WORLD_TETRAFIELD_01", "PvP", "Conflict Zone · PK_TYPE PK"],
  ["WORLD_KATOVICBATTLE2_01", "PvP", "PK_TYPE RVR"],
  ["WORLD_COLONYWAR_01", "PvP", "PK_TYPE RVR"],
]) {
  const html = openMapHtml(wk);
  const text = plain(html);
  assert(html.includes(`m-title`) && html.includes(`>${tag}</span>`), `${wk} detail modal title shows ${tag}`);
  assert(text.includes("Zone tag"), `${wk} detail summary has a Zone tag fact`);
  assert(text.includes(detail), `${wk} Zone tag shows ${detail}`);
}

// ---- 5. Rion Plains resolves to base record 44, not the RvR event record 9044 ----
const plains = openMapHtml("WORLD_REBOLDOEUXBATTLE3_01");
assert(plain(plains).includes("Safe Zone · PK_TYPE SAFE"), "Rion Plains shows base SAFE trigger");
assert(!plain(plains).includes("PK_TYPE RVR"), "Rion Plains modal does not show the alternate RvR event trigger");
assertEqual(pvpTags.maps.WORLD_REBOLDOEUXBATTLE3_01.alternate_records[0].map_index, 9044, "Rion Plains keeps the RvR event as an alternate record");

// ---- 6. Tag helper fallbacks and missing data behavior ----
assertEqual(run(`mapPvpTagLabel({ world_key: "WORLD_UNKNOWN_MAP" })`), "", "unknown map has no tag");
assertEqual(run(`mapPvpTagBadge({ world_key: "WORLD_UNKNOWN_MAP" })`), "", "unknown map renders no tag badge");
assertEqual(run(`mapPvpEntry({ world_key: "WORLD_UNKNOWN_MAP" })`), null, "unknown map has no tag entry");
run(`Object.assign(MAP_META, { WORLD_PARENT_FALLBACK_TEST: { parent_world_key: "WORLD_COIMBRACITY_01" } })`);
assertEqual(run(`mapPvpTagLabel({ world_key: "WORLD_PARENT_FALLBACK_TEST" })`), "Peace", "tag lookup falls back to a parent world key");
run(`MAP_PVP_TAGS.maps = {}`);
assertEqual(run(`mapPvpTagBadge({ world_key: "WORLD_COIMBRACITY_01" })`), "", "missing tag data hides badges without errors");
assert(!mapCardHtml("WORLD_COIMBRACITY_01").includes("map-pvp-badge"), "map card still renders when tag data is missing");
run(`MAP_PVP_TAGS.maps = __pvp.maps`);
// Missing entry for maps with NONE tag never emits an invalid tag.
assertEqual(run(`mapPvpTagBadge({ world_key: "WORLD_UNKNOWN_MAP" })`), "", "no fallback text is invented for untagged maps");

// ---- 7. CSS hooks exist for both tag colors and summary detail ----
assert(CSS.includes(".badge.map-pvp-badge") && CSS.includes(".badge.map-pvp-badge--peace") && CSS.includes(".badge.map-pvp-badge--pvp"), "Peace and PvP badge styles exist");
assert(CSS.includes(".badge.map-pvp-count--peace") && CSS.includes(".badge.map-pvp-count--pvp") && CSS.includes(".region-pvp-summary"), "region tag summary styles exist");
assert(CSS.includes(".map-pvp-detail"), "map summary detail style exists");
assert(!/map-pvp-badge--peace[^}]*color:\s*#ff/i.test(CSS), "Peace badge uses the green style");

console.log(`\nMap PvP tag UI tests: ${passed} passed, ${failed} failed`);
if (failed) process.exit(1);
