// Behavior tests for Maps summary, Recommended Level, field boss section,
// Farm here map filter, and local-data Maps browse filters.
// Run: node tests/test_maps_details_ui.js
"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ROOT = path.join(__dirname, "..");
const APP_JS = path.join(ROOT, "static", "js", "app.js");
const SEARCH_JS = path.join(ROOT, "static", "js", "search.js");
const CSS = fs.readFileSync(path.join(ROOT, "static", "css", "styles.css"), "utf8") + "\n" + fs.readFileSync(path.join(ROOT, "static", "css", "touch.css"), "utf8");
const INDEX_HTML = fs.readFileSync(path.join(ROOT, "static", "index.html"), "utf8");
const gem = JSON.parse(fs.readFileSync(path.join(ROOT, "data", "gem_loot_finder.json"), "utf8"));
const mm = JSON.parse(fs.readFileSync(path.join(ROOT, "data", "monster_map_complete.json"), "utf8"));
const regions = JSON.parse(fs.readFileSync(path.join(ROOT, "data", "map_spawn_regions.json"), "utf8"));
const zoneArt = JSON.parse(fs.readFileSync(path.join(ROOT, "static", "images", "maps", "zone_maps.json"), "utf8"));
const bossPayload = JSON.parse(fs.readFileSync(path.join(ROOT, "data", "research", "k88_field_bosses_pipeline", "web", "k88_field_bosses_web.json"), "utf8"));
const farmPayload = JSON.parse(fs.readFileSync(path.join(ROOT, "data", "research", "k87_farm_finder_pipeline", "web", "k87_farm_finder_web.json"), "utf8"));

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
    getAttribute(k) { return this.attrs[k] != null ? this.attrs[k] : null; },
    _listeners: {}, focus() {},
    addEventListener(type, fn) { (this._listeners[type] || (this._listeners[type] = [])).push(fn); },
  };
}
const elementIds = [
  "collection-toolbar", "filter-chips", "filter-toggle", "toolbar-filters", "f1", "f2", "f3", "fSort",
  "zero-loot-wrap", "zero-loot-toggle", "codex-wrap", "codex-toggle", "droppable-wrap", "droppable-toggle",
  "verified-spawns-wrap", "verified-spawns-toggle", "map-level-wrap", "map-level-min", "map-level-max",
  "map-boss-wrap", "map-boss-toggle", "search", "grid", "section-sub",
];
const elements = {};
elementIds.forEach((id) => { elements[id] = makeEl(id); });
elements["toolbar-filters"].hidden = true;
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
  __gem: gem, __mm: mm, __regions: regions, __zoneArt: zoneArt,
  __bossPayload: bossPayload, __farmPayload: farmPayload,
  __capture(html, panelClass) { capturedModal = { html: String(html), panelClass: String(panelClass || "") }; },
};
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(APP_JS, "utf8"), sandbox, { filename: "static/js/app.js" });
vm.runInContext(fs.readFileSync(SEARCH_JS, "utf8"), sandbox, { filename: "static/js/search.js" });

function run(code) { return vm.runInContext(code, sandbox); }
function fire(el, type, extra) {
  const handlers = (el && el._listeners && el._listeners[type]) || [];
  handlers.forEach((fn) => fn(Object.assign({ target: el, preventDefault() {}, key: "Enter" }, extra || {})));
}
function plain(html) {
  return String(html).replace(/<[^>]*>/g, " ").replace(/&#39;/g, "'").replace(/&amp;/g, "&").replace(/÷/g, "÷").replace(/\s+/g, " ");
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
  DB.fieldBosses = __bossPayload;
  DB.farmFinder = __farmPayload;
  DB.items.forEach((x) => { if (x.name == null) x.name = x.name_en || ""; byId.item.set(x.id, x); });
  DB.monsters.forEach((x) => { if (x.name == null) x.name = x.name_en || ""; byId.monster.set(x.id, x); });
  DB.maps.forEach((x) => {
    if (x.name == null) x.name = x.name_en || "";
    if (x.area == null) x.area = x.area_en || "";
    byId.map.set(x.id, x);
    if (x.world_key) GEM_MAP_BY_WK.set(x.world_key, x);
  });
  monsterView = dedupeMonsters();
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
  _buildSearchIndexes();
  buildSearchIndex();
  openModal = function(html, panelClass) { __capture(html, panelClass); };
`);

function openMapDetail(worldKey) {
  capturedModal = { html: "", panelClass: "" };
  run(`openMap(DB.maps.find((m) => m.world_key === ${JSON.stringify(worldKey)}).id)`);
  return capturedModal;
}

// ---- 1. Local map type classification and Recommended Level ----
const typeCounts = run(`(() => {
  const out = { field: 0, town: 0, weekly: 0, unconfirmed: 0, total: visibleMaps().length };
  visibleMaps().forEach((m) => { out[mapTypeInfo(m).key]++; });
  return out;
})()`);
assertEqual(typeCounts.total, 59, "59 visible maps use local classification data");
assertEqual(typeCounts.field, 42, "42 visible maps are field / combat zones");
assertEqual(typeCounts.weekly, 7, "7 visible maps are weekly dungeons");
assertEqual(typeCounts.town, 4, "4 visible maps are towns / safe zones");
assertEqual(typeCounts.unconfirmed, 6, "6 visible maps are unconfirmed");
assert(run(`visibleMaps().every((m) => ["Field / combat zone", "Town / safe zone", "Weekly dungeon", "Unconfirmed"].includes(mapTypeInfo(m).label))`), "every map type label uses the agreed local wording");

const alqRec = run(`mapRecommendedLevel("WORLD_ALQUELTMOREZAFIELD_01")`);
assert(alqRec && alqRec.text === "Lv 12–18" && alqRec.min === 12 && alqRec.max === 18, "Al Quelt Moreza Recommended Level matches its local monster levels Lv 12–18");
assertEqual(run(`mapRecommendedLevel("WORLD_REBOLDOEUXCITY_01")`), null, "town map with no monsters has no invented Recommended Level");

// ---- 2. Map detail summary, boss section, Farm here and skipped sections ----
const alqDetail = openMapDetail("WORLD_ALQUELTMOREZAFIELD_01");
const alqHtml = alqDetail.html;
const alqInfo = run(`(() => {
  const m = DB.maps.find((x) => x.world_key === "WORLD_ALQUELTMOREZAFIELD_01");
  return {
    id: m.id,
    roster: buildMapMonsterRoster(m.world_key).length,
    items: buildMapItemGrid(m.world_key).length,
    bosses: mapFieldBossEntries(m).length,
    spawns: mapStats(m).native ? mapStats(m).native.spawn_point_rows : 0,
  };
})()`);
assert(alqHtml.includes("map-summary") && alqHtml.includes("aria-label=\"Map summary\""), "map detail starts with a structured summary panel");
assert(alqHtml.includes("Recommended Level") && alqHtml.includes(`map-rec-level">${alqRec.text}<`), "summary shows the Recommended Level range with the agreed label");
assert(alqHtml.includes("Recommended Level is based on local monster levels on this map."), "summary explains where Recommended Level comes from");
assert(alqHtml.includes("Map type") && alqHtml.includes("Field / combat zone"), "summary shows the local map type");
assert(alqHtml.includes(`<b>${alqInfo.roster}</b><span>Monsters</span>`) && alqHtml.includes(`<b>${alqInfo.items}</b><span>Obtainable items</span>`) && alqHtml.includes(`title="Unique items from recorded drops of this map's monsters"`), "summary counts obtainable items and explains the count");
assert(alqHtml.includes(`<b>${alqInfo.bosses}</b><span>Field bosses</span>`) && alqHtml.includes(`<b>${alqInfo.spawns}</b><span>Spawn points</span>`), "summary counts field bosses and spawn points");
assert(!alqHtml.includes('data-act="farm-here"') && !alqHtml.includes(">Farm here<"), "map summary has no Farm here button");
assert(alqHtml.includes("aria-label=\"Data coverage\"") && !alqHtml.includes(">level range<") && !alqHtml.includes("level range</div>"), "legacy level range coverage tile is removed so Recommended Level has one label");
assert(!alqHtml.includes("map-farm-note") && !alqHtml.includes("map-farm-btn") && !alqHtml.includes("Farm Finder"), "map summary no longer mentions Farm Finder");
assert(alqHtml.includes("Monsters here (") && alqHtml.includes("Obtainable items ("), "existing monster and item sections remain in map detail");
assert(alqHtml.includes('class="k50-collapsible-section map-monsters-section" id="map-monsters-section"') && alqHtml.includes('class="k50-collapsible-section map-items-section" id="map-items-section"'), "monster and item sections have jump targets");
assert(alqHtml.includes('<nav class="map-jump-bar" aria-label="Map sections">') && alqHtml.includes('data-act="map-jump" data-target="map-monsters-section"') && alqHtml.includes('data-act="map-jump" data-target="map-items-section"') && alqHtml.includes('data-act="map-jump" data-target="map-data-notes"'), "map detail has jump controls for monsters, items and data notes");
const jumpPos = alqHtml.indexOf('class="map-jump-bar"');
assert(jumpPos > alqHtml.indexOf('class="m-head"') && jumpPos < alqHtml.indexOf('class="map-detail-layout"'), "jump controls sit after the map header and before the layout");
assert(alqHtml.includes(`>Monsters (${alqInfo.roster})</button>`) && alqHtml.includes(`>Items (${alqInfo.items})</button>`) && alqHtml.includes(">Data notes</button>"), "jump controls show section counts and the notes label");
assert(alqHtml.includes('data-act="show-all-map-monsters"') && alqHtml.includes('data-act="show-all-map-items"'), "map detail has Show all controls for monsters and items");
assert(alqHtml.includes('id="map-item-search"') && alqHtml.includes('data-act="map-item-type"'), "map detail has item search and type chips");
assert(alqHtml.includes('aria-controls="map-monster-grid"') && alqHtml.includes('aria-controls="map-item-grid"'), "Show all buttons, search and chips link to the grids they control");
assert(alqHtml.includes('aria-live="polite" aria-atomic="true"'), "item result count is an atomic live region");
assert(/class="k50-collapsible-section map-data-notes" id="map-data-notes">/.test(alqHtml) && alqHtml.indexOf('id="map-data-notes"') > alqHtml.indexOf("Obtainable items ("), "data notes are closed by default and sit after the monster and item lists");
assert(alqHtml.indexOf('class="map-detail-top"') > 0 && alqHtml.indexOf('class="map-detail-top"') < alqHtml.indexOf('class="map-preview-panel"') && alqHtml.indexOf('class="map-preview-panel"') < alqHtml.indexOf('class="map-detail-main"'), "summary block comes before the map and detail lists in the map layout");
assert(!alqHtml.includes("Connected maps") && !alqHtml.includes("Exits (") && !alqHtml.includes("Quests (") && !alqHtml.includes("NPCs ("), "exits, connected maps, quests and NPCs are skipped when no local link data exists");

const alqOrder = run(`buildMapItemGrid("WORLD_ALQUELTMOREZAFIELD_01").map((e) => e.item.type + "/" + e.item.category)`);
const firstConsumable = alqOrder.findIndex((x) => x.startsWith("Consumable/"));
const firstPiece = alqOrder.indexOf("Etc/Monster Piece");
const firstEquip = alqOrder.findIndex((x) => x.startsWith("Equipment/"));
assert(alqOrder.slice(0, 5).every((x) => x === "Etc/Material"), "Al Quelt item preview starts with crafting materials instead of equipment");
assert(firstConsumable > 4 && firstPiece > firstConsumable && firstEquip > firstPiece && alqOrder.slice(firstEquip).every((x) => x.startsWith("Equipment/")), "materials, consumables and monster pieces sort before equipment");
const chipAll = alqHtml.indexOf(">All (129)<");
const chipEtc = alqHtml.indexOf(">Materials and pieces (17)<");
const chipConsumable = alqHtml.indexOf(">Consumables (10)<");
const chipEquipment = alqHtml.indexOf(">Equipment (102)<");
assert(chipAll > 0 && chipAll < chipEtc && chipEtc < chipConsumable && chipConsumable < chipEquipment, "item chips list practical types before equipment with player-facing labels");
const rowMetaBlocks = Array.from(alqHtml.matchAll(/<div class="k50-(?:monster|item)-meta">([\s\S]*?)<\/div>/g)).map((m) => m[1]);
assert(rowMetaBlocks.length >= 10 && rowMetaBlocks.every((b) => !b.includes("ID ")), "default monster and item rows hide IDs");
const itemMetaTexts = Array.from(alqHtml.matchAll(/<div class="k50-item-meta">([\s\S]*?)<\/div>/g)).map((m) => m[1]);
assert(itemMetaTexts.length === alqInfo.items && itemMetaTexts.every((t) => !t.includes("Etc")) && itemMetaTexts.slice(0, 5).every((t) => t === "Material") && itemMetaTexts.includes("Monster Piece"), "default item rows show player-facing categories, not the raw Etc type");
assert(alqHtml.includes('<div class="k50-detail-id">Monster ID 210015</div>') && /class="k50-detail-id">Item ID \d+</.test(alqHtml), "IDs move into the expanded monster and item detail panels");
assert(alqHtml.includes(">◎ Highlight on map (") && /title="Highlight \d+ map regions? drawn from \d+ native points?"/.test(alqHtml), "monster highlight buttons name map regions and keep native point counts separate");

const bossMapInfo = run(`(() => {
  const m = visibleMaps().find((x) => mapTypeInfo(x).key === "field" && mapFieldBossEntries(x).length > 0);
  const entry = mapFieldBossEntries(m)[0];
  return { id: m.id, wk: m.world_key, bossId: entry.boss.id, bossName: entry.boss.name, count: mapFieldBossEntries(m).length, points: entry.entry.spawn_point_count };
})()`);
const bossDetail = openMapDetail(bossMapInfo.wk);
assert(bossDetail.html.includes("Field bosses &amp; spawn points (" + bossMapInfo.count + ")"), "map with a field boss shows the Field bosses & spawn points section");
assert(bossDetail.html.includes(bossMapInfo.bossName) && bossDetail.html.includes(`data-act="monster" data-id="${bossMapInfo.bossId}"`) && bossDetail.html.includes("Open boss"), "boss section names the boss and links to the boss details");
assert(bossDetail.html.includes(`<b>${bossMapInfo.points}</b> spawn point`), "boss section shows the local boss spawn point count");
const nonBossMap = run(`(() => {
  const m = visibleMaps().find((x) => mapTypeInfo(x).key === "field" && mapFieldBossEntries(x).length === 0);
  return { wk: m.world_key };
})()`);
const nonBossDetail = openMapDetail(nonBossMap.wk);
assert(!nonBossDetail.html.includes("Field bosses &amp; spawn points") && nonBossDetail.html.includes("<b>0</b><span>Field bosses</span>"), "map without a field boss shows count 0 and no empty boss section");

// ---- 2a. Field boss map tags (map cards, region cards, detail title) ----
const bossCardHtml = run(`mapCard(DB.maps.find((x) => x.world_key === ${JSON.stringify(bossMapInfo.wk)}))`);
assert(bossCardHtml.includes("map-field-boss-tag") && bossCardHtml.includes('data-field-boss="1"') && plain(bossCardHtml).includes("Field boss") && bossCardHtml.includes("marker_field_boss.webp"), "map card with a field boss carries a Field boss tag with the monster icon");
assert(bossCardHtml.includes(`title="Field boss on this map: ${bossMapInfo.bossName}"`) && bossCardHtml.includes("map-has-field-boss"), "field boss map card tag names the boss and marks the card");
const nonBossCardHtml = run(`mapCard(DB.maps.find((x) => x.world_key === ${JSON.stringify(nonBossMap.wk)}))`);
assert(!nonBossCardHtml.includes("map-field-boss-tag") && !nonBossCardHtml.includes("map-has-field-boss"), "map card without a field boss has no Field boss tag");
const bossDetailTitle = bossDetail.html.split('class="m-title"')[1]?.split("</div>")[0] || "";
assert(bossDetailTitle.includes("map-field-boss-tag") && bossDetailTitle.includes(bossMapInfo.bossName), "map detail title carries the Field boss tag");
assert(!nonBossDetail.html.includes("map-field-boss-tag"), "map detail without a field boss has no Field boss tag");
const toldosRegion = run(`mapRegionCard(groupMapsByArea(visibleMaps()).find((g) => g.area === "Los Toldos"))`);
assert(toldosRegion.includes("region-field-boss-summary") && toldosRegion.includes('data-region-field-boss="1"') && plain(toldosRegion).includes("Field boss · 1 map") && toldosRegion.includes("Muertos Chief"), "region card with a field boss map shows the Field boss tag with count and boss name tooltip");
const heroTrialsRegion = run(`mapRegionCard(groupMapsByArea(visibleMaps()).find((g) => g.area === "Hero Trials"))`);
assert(!heroTrialsRegion.includes("map-field-boss-tag"), "region card without field boss maps has no Field boss tag");
assertEqual(run(`visibleMaps().filter((m) => mapFieldBossTagHtml(m)).length`), 19, "all 19 field boss maps carry the Field boss tag");
assertEqual(run(`visibleMaps().filter((m) => mapCard(m).includes("map-field-boss-tag")).length`), 19, "19 map cards render the Field boss tag");

const townInfo = run(`(() => { const m = visibleMaps().find((x) => mapTypeInfo(x).key === "town"); return { wk: m.world_key, id: m.id }; })()`);
const townDetail = openMapDetail(townInfo.wk);
assert(townDetail.html.includes("Town / safe zone") && townDetail.html.includes(`map-rec-level">Not available<`), "town map shows Town / safe zone and Not available for Recommended Level");
assert(townDetail.html.includes("No local monster levels are linked to this map.") && townDetail.html.includes("map-rec-note"), "town map keeps an honest Recommended Level note");
assert(!townDetail.html.includes('data-act="farm-here"') && !townDetail.html.includes("Farm Finder"), "town map has no Farm here button or Farm Finder note");
assert(!townDetail.html.includes("map-jump-bar"), "town map with fewer than two content sections has no jump bar");
const weeklyInfo = run(`(() => { const m = visibleMaps().find((x) => mapTypeInfo(x).key === "weekly"); return { wk: m.world_key }; })()`);
assert(openMapDetail(weeklyInfo.wk).html.includes("Weekly dungeon"), "weekly map shows Weekly dungeon");
const unconfirmedInfo = run(`(() => { const m = visibleMaps().find((x) => mapTypeInfo(x).key === "unconfirmed"); return { wk: m.world_key }; })()`);
assert(openMapDetail(unconfirmedInfo.wk).html.includes("Unconfirmed"), "unconfirmed map shows Unconfirmed");

// ---- 2b. Compact map lists, item search and type chips ----
{
  const monsterGrid = makeEl("map-monster-grid");
  const extraMonsters = [makeEl("extra-1"), makeEl("extra-2")];
  extraMonsters.forEach((el) => { el.hidden = true; });
  monsterGrid.querySelectorAll = (sel) => (sel === ".map-list-extra" ? extraMonsters : []);
  monsterGrid.setAttribute("data-show-all", "false");

  const itemGrid = makeEl("map-item-grid");
  itemGrid.setAttribute("data-show-all", "false");
  const specs = [
    ["0", "Equipment", "iron sword weapon", false],
    ["1", "Equipment", "iron armor armor", false],
    ["2", "Equipment", "iron ring ring", false],
    ["3", "Equipment", "iron shield shield", false],
    ["4", "Equipment", "iron belt belt", false],
    ["5", "Equipment", "steel sword weapon", true],
    ["6", "Consumable", "healing potion potion", true],
    ["7", "Etc", "hornet piece monster piece", true],
  ];
  const itemTiles = specs.map(([idx, type, search, hidden]) => {
    const tile = makeEl("item-" + idx);
    tile.setAttribute("data-item-index", idx);
    tile.setAttribute("data-item-type", type);
    tile.setAttribute("data-item-search", search);
    tile.hidden = hidden;
    return tile;
  });
  itemGrid.querySelectorAll = (sel) => (sel === ".k50-item-tile" ? itemTiles : []);
  const searchInput = makeEl("map-item-search");
  const chipsGroup = makeEl("map-item-chips");
  const allChip = makeEl("chip-all");
  allChip.setAttribute("data-type", "all");
  allChip.setAttribute("aria-pressed", "true");
  allChip.classList.add("is-active");
  const equipChip = makeEl("chip-equipment");
  equipChip.setAttribute("data-type", "Equipment");
  equipChip.setAttribute("aria-pressed", "false");
  const chips = [allChip, equipChip];
  chipsGroup.querySelectorAll = (sel) => (sel === ".map-chip" ? chips : []);
  const emptyEl = makeEl("map-item-empty"); emptyEl.hidden = true;
  const resultEl = makeEl("map-item-result");
  const moreEl = makeEl("map-item-more");
  const monsterMore = makeEl("show-monsters");
  monsterMore.setAttribute("data-total", "7");
  monsterMore.setAttribute("data-preview", "5");
  const itemMore = makeEl("show-items");
  itemMore.setAttribute("data-total", "8");
  itemMore.setAttribute("data-preview", "5");
  Object.assign(elements, {
    "map-monster-grid": monsterGrid, "map-item-grid": itemGrid, "map-item-search": searchInput,
    "map-item-chips": chipsGroup, "map-item-empty": emptyEl, "map-item-result": resultEl, "map-item-more": moreEl,
  });
  const originalQuerySelector = sandbox.document.querySelector;
  sandbox.document.querySelector = (sel) => {
    if (sel === '[data-act="show-all-map-monsters"]') return monsterMore;
    if (sel === '[data-act="show-all-map-items"]') return itemMore;
    if (sel === "#map-item-chips .map-chip.is-active") return chips.find((c) => c.classList.contains("is-active")) || null;
    return originalQuerySelector(sel);
  };

  run(`toggleMapShowAll("monsters");`);
  assert(extraMonsters.every((el) => el.hidden === false) && monsterGrid.getAttribute("data-show-all") === "true", "Show all monsters reveals hidden preview cards");
  assertEqual(monsterMore.textContent, "Show top 5 monsters", "Show all monsters label switches to Show top 5 monsters");
  run(`toggleMapShowAll("monsters");`);
  assert(extraMonsters.every((el) => el.hidden === true) && monsterGrid.getAttribute("data-show-all") === "false", "Show top 5 hides extra monster cards again");

  run(`toggleMapShowAll("items");`);
  assert(itemTiles.every((el) => el.hidden === false), "Show all items reveals every item row");
  assertEqual(itemMore.textContent, "Show top 5 items", "Show all items label switches to Show top 5 items");
  run(`toggleMapShowAll("items");`);
  assert(itemTiles.slice(0, 5).every((el) => !el.hidden) && itemTiles.slice(5).every((el) => el.hidden), "items return to the five-row preview");

  searchInput.value = "sword";
  run(`applyMapItemFilter();`);
  assertEqual(itemTiles.filter((el) => !el.hidden).map((el) => el.getAttribute("data-item-index")).join(","), "0,5", "item search shows every match, including rows past the preview");
  assertEqual(resultEl.textContent, "2 of 8 items match", "item search reports the match count");
  assertEqual(moreEl.hidden, true, "Show all button hides while an item search is active");

  searchInput.value = "zzzz";
  run(`applyMapItemFilter();`);
  assert(emptyEl.hidden === false && resultEl.textContent === "0 of 8 items match", "empty item search shows the no-match message");

  searchInput.value = "";
  run(`applyMapItemFilter();`);
  assert(emptyEl.hidden === true && moreEl.hidden === false && itemTiles.slice(5).every((el) => el.hidden), "clearing item search returns to the preview");

  run(`setMapItemType("Equipment");`);
  assert(equipChip.classList.contains("is-active") && !allChip.classList.contains("is-active") && equipChip.getAttribute("aria-pressed") === "true", "item type chip becomes active and updates aria-pressed");
  assertEqual(itemTiles.filter((el) => !el.hidden).map((el) => el.getAttribute("data-item-index")).join(","), "0,1,2,3,4,5", "Equipment chip shows all six equipment items");
  assertEqual(resultEl.textContent, "6 of 8 items match", "item type filter reports the match count");

  sandbox.__clickTarget = { closest: (sel) => (sel === "[data-act]" ? { getAttribute: (k) => (k === "data-act" ? "map-item-type" : (k === "data-type" ? "all" : null)) } : null) };
  run(`onClickDelegate({ target: __clickTarget });`);
  assert(allChip.classList.contains("is-active") && !equipChip.classList.contains("is-active"), "map item chip click restores the All filter");
  assert(itemTiles.slice(5).every((el) => el.hidden), "All filter returns to the five-row preview");

  searchInput.value = "sword";
  run(`onInputDelegate({ target: { getAttribute: (k) => (k === "data-act" ? "map-item-search" : null) } });`);
  assertEqual(resultEl.textContent, "2 of 8 items match", "map item search input event triggers the filter");

  // Highlighting a monster past the five-row preview must reveal the monster list.
  const hiddenCard = makeEl("hidden-card");
  hiddenCard.setAttribute("data-monster-id", "210015");
  hiddenCard.hidden = true;
  const originalQuerySelectorAll = sandbox.document.querySelectorAll;
  sandbox.document.querySelectorAll = (sel) => (sel.includes("k50-monster-card") ? [hiddenCard] : originalQuerySelectorAll(sel));
  run(`highlightMapMonsterIds("210015", "Hidden Monster")`);
  assert(extraMonsters.every((el) => el.hidden === false) && monsterGrid.getAttribute("data-show-all") === "true", "highlighting a monster past the preview reveals the hidden monster cards");
  assert(hiddenCard.classList.contains("is-map-highlighted"), "highlighting a hidden monster marks its card");
  assertEqual(monsterMore.textContent, "Show top 5 monsters", "hidden monster highlight updates the Show all button label");
  sandbox.document.querySelectorAll = originalQuerySelectorAll;

  sandbox.document.querySelector = originalQuerySelector;
  ["map-monster-grid", "map-item-grid", "map-item-search", "map-item-chips", "map-item-empty", "map-item-result", "map-item-more"].forEach((id) => { delete elements[id]; });
  delete sandbox.__clickTarget;
}

// ---- 2c. Jump links and highlight map reveal helpers ----
{
  const panelEl = makeEl("modal-panel");
  const targetEl = makeEl("map-items-section");
  const previewEl = makeEl("map-preview");
  const barEl = { offsetHeight: 44 };
  panelEl.scrollTop = 2400;
  panelEl.getBoundingClientRect = () => ({ top: 100, bottom: 800 });
  panelEl.querySelector = (sel) => {
    if (sel === ".map-jump-bar") return barEl;
    if (sel === ".map-preview-panel") return previewEl;
    return null;
  };
  const scrollCalls = [];
  panelEl.scrollTo = (arg) => { scrollCalls.push(arg); };
  targetEl.getBoundingClientRect = () => ({ top: 900, bottom: 1200 });
  previewEl.getBoundingClientRect = () => ({ top: -500, bottom: -100 });
  Object.assign(elements, { "modal-panel": panelEl, "map-items-section": targetEl });
  run(`jumpToMapSection("map-items-section");`);
  assert(scrollCalls.length === 1 && scrollCalls[0].top === 3148 && scrollCalls[0].behavior === "smooth", "jump link scrolls the modal so the section clears the sticky jump bar");
  const notesEl = makeEl("map-data-notes");
  notesEl.tagName = "DETAILS";
  notesEl.open = false;
  notesEl.getBoundingClientRect = () => ({ top: 1500, bottom: 1800 });
  elements["map-data-notes"] = notesEl;
  run(`jumpToMapSection("map-data-notes");`);
  assert(notesEl.open === true && scrollCalls[1].top === 1500 - 100 + 2400 - 52, "jump to Data notes opens the disclosure and scrolls to it");
  sandbox.window.getComputedStyle = () => ({ position: "sticky" });
  previewEl.getBoundingClientRect = () => ({ top: 150, bottom: 560 });
  run(`revealMapPreview();`);
  assert(scrollCalls.length === 2, "sticky desktop preview fully visible is not scrolled on highlight");
  previewEl.getBoundingClientRect = () => ({ top: 300, bottom: 900 });
  run(`revealMapPreview();`);
  assert(scrollCalls.length === 3 && scrollCalls[2].top === 300 - 100 + 2400 - 52, "sticky desktop preview cut off at the panel bottom scrolls into view when the region monster list opens");
  sandbox.window.getComputedStyle = () => ({ position: "static" });
  previewEl.getBoundingClientRect = () => ({ top: -500, bottom: -100 });
  run(`revealMapPreview();`);
  assert(scrollCalls.length === 4 && scrollCalls[3].top === -500 - 100 + 2400 - 52, "hidden mobile preview scrolls into view after Highlight on map");
  barEl.getBoundingClientRect = () => ({ top: 100, bottom: 144 });
  previewEl.getBoundingClientRect = () => ({ top: 120, bottom: 520 });
  run(`revealMapPreview();`);
  assert(scrollCalls.length === 5 && scrollCalls[4].top === 120 - 100 + 2400 - 52, "preview partly behind the sticky jump bar scrolls into view");
  previewEl.getBoundingClientRect = () => ({ top: 150, bottom: 560 });
  run(`revealMapPreview();`);
  assert(scrollCalls.length === 5, "preview fully visible below the sticky bar is not scrolled again");
  previewEl.getBoundingClientRect = () => ({ top: 300, bottom: 900 });
  run(`revealMapPreview();`);
  assert(scrollCalls.length === 6 && scrollCalls[5].top === 300 - 100 + 2400 - 52, "preview cut off at the panel bottom scrolls into view");
  delete sandbox.window.getComputedStyle;
  delete elements["modal-panel"];
  delete elements["map-items-section"];
  delete elements["map-data-notes"];
}

// ---- 3. Maps Stage 2 filters use only local data ----
run(`currentSection = "maps"; resetFilters(); _clearFilterCache();`);
assertEqual(run(`currentList().length`), 59, "unfiltered Maps list shows 59 visible maps");
run(`filters.f2 = "field"; _clearFilterCache();`);
assertEqual(run(`currentList().length`), 42, "map type filter field / combat zone returns 42 maps");
run(`filters.f2 = "weekly"; _clearFilterCache();`);
assertEqual(run(`currentList().length`), 7, "map type filter weekly dungeon returns 7 maps");
run(`filters.f2 = "town"; _clearFilterCache();`);
assertEqual(run(`currentList().length`), 4, "map type filter town / safe zone returns 4 maps");
run(`filters.f2 = "unconfirmed"; _clearFilterCache();`);
assertEqual(run(`currentList().length`), 6, "map type filter unconfirmed returns 6 maps");

run(`resetFilters(); filters.mapLevelMin = "12"; filters.mapLevelMax = "15"; _clearFilterCache();`);
const levelFiltered = run(`currentList().map((m) => m.world_key)`);
const levelExpected = run(`visibleMaps().filter((m) => { const r = mapRecommendedLevelForMap(m); return r && r.max >= 12 && r.min <= 15; }).map((m) => m.world_key)`);
assertEqual(levelFiltered.length, levelExpected.length, "Recommended Level filter returns the expected overlapping maps");
assert(levelFiltered.includes("WORLD_ALQUELTMOREZAFIELD_01"), "Recommended Level filter keeps Al Quelt Moreza for Lv 12–15");
assert(levelFiltered.every((wk) => run(`mapRecommendedLevelForMap(DB.maps.find((x) => x.world_key === ${JSON.stringify(wk)})) != null`)), "Recommended Level filter excludes maps without local monster levels");
run(`resetFilters(); filters.mapLevelMin = "1"; filters.mapLevelMax = ""; _clearFilterCache();`);
const minOnly = run(`currentList().map((m) => m.world_key)`);
const minOnlyExpected = run(`visibleMaps().filter((m) => { const r = mapRecommendedLevelForMap(m); return r && r.max >= 1; }).map((m) => m.world_key)`);
assertEqual(minOnly.length, minOnlyExpected.length, "Recommended Level min-only filter works");
run(`resetFilters(); filters.mapLevelMax = "1"; _clearFilterCache();`);
const maxOnly = run(`currentList().map((m) => m.world_key)`);
assert(maxOnly.length > 0 && maxOnly.every((wk) => run(`(() => { const m = DB.maps.find((x) => x.world_key === ${JSON.stringify(wk)}); const r = mapRecommendedLevelForMap(m); return r && r.min <= 1; })()`)), "Recommended Level max-only filter keeps maps that start at or below Lv 1");

run(`resetFilters(); filters.hasBoss = true; _clearFilterCache();`);
const bossFiltered = run(`currentList()`);
assertEqual(bossFiltered.length, 19, "Has field boss filter returns the 19 maps with local field boss entries");
assert(bossFiltered.every((m) => run(`mapFieldBossEntries(DB.maps.find((x) => x.id === ${JSON.stringify(m.id)})).length`) > 0), "Has field boss returns only maps with local field boss entries");
run(`resetFilters(); filters.f2 = "weekly"; filters.hasBoss = true; _clearFilterCache();`);
const weeklyBoss = run(`currentList()`);
const weeklyBossExpected = run(`visibleMaps().filter((m) => mapTypeInfo(m).key === "weekly" && mapFieldBossEntries(m).length > 0).length`);
assertEqual(weeklyBoss.length, weeklyBossExpected, "map type and Has field boss filters combine");
run(`resetFilters(); filters.f2 = "town"; filters.hasBoss = true; _clearFilterCache();`);
assertEqual(run(`currentList().length`), 0, "town maps with Has field boss returns no results");

// Cache keys include the new filter state.
run(`resetFilters(); filters.hasBoss = true; _clearFilterCache(); const __a = currentList().length; filters.hasBoss = false; const __b = currentList().length;`);
assertEqual(run(`__a`), 19, "cached list for Has field boss is correct");
assertEqual(run(`__b`), 59, "changing Has field boss does not return the stale cached list");
run(`resetFilters(); _clearFilterCache();`);

// ---- 4. Toolbar controls, chips and reset ----
elements["map-boss-toggle"].checked = true;
run(`currentSection = "maps"; filters.f2 = "weekly"; filters.mapLevelMin = "1"; filters.mapLevelMax = "10"; filters.hasBoss = true; configureToolbar("maps");`);
assertEqual(elements["f2"].hidden, false, "Maps shows the map type select");
assertEqual(elements["map-level-wrap"].hidden, false, "Maps shows the Recommended Level inputs");
assertEqual(elements["map-boss-wrap"].hidden, false, "Maps shows the Has field boss checkbox");
assert(elements["filter-chips"].innerHTML.includes("Recommended Level: 1–10"), "Recommended Level filter has a removable chip");
assert(elements["filter-chips"].innerHTML.includes("Has field boss"), "Has field boss filter has a removable chip");
assert(elements["filter-chips"].hidden === false, "active map filters show the filter chips row");
run(`var __origRender = render; render = function() {}; clearFilterChip("map-level");`);
assertEqual(run(`filters.mapLevelMin`), "", "clearing the Recommended Level chip clears the min value");
assertEqual(elements["map-level-min"].value, "", "clearing the Recommended Level chip clears the min input");
run(`clearFilterChip("map-boss");`);
assertEqual(run(`filters.hasBoss`), false, "clearing the Has field boss chip clears the checkbox state");
assertEqual(elements["map-boss-toggle"].checked, false, "clearing the Has field boss chip unchecks the checkbox");
run(`render = __origRender; itemSubView = "items"; configureToolbar("items");`);
assertEqual(elements["map-level-wrap"].hidden, true, "leaving Maps hides the Recommended Level inputs");
assertEqual(elements["map-boss-wrap"].hidden, true, "leaving Maps hides the Has field boss checkbox");

// bindStatic wiring normalizes values and updates filters from DOM events.
run(`currentSection = "maps"; configureToolbar("maps"); var __origRenderForBind = render; __renderCalls = 0; render = function() { __renderCalls++; }; bindStatic();`);
elements["map-level-min"].value = "0";
elements["map-level-max"].value = "999";
fire(elements["map-level-min"], "change");
assertEqual(run(`filters.mapLevelMin`), "1", "bindStatic change event normalizes min to 1");
assertEqual(run(`filters.mapLevelMax`), "200", "bindStatic change event normalizes max to 200");
assertEqual(elements["map-level-min"].value, "1", "normalized min is written back to the input");
assertEqual(elements["map-level-max"].value, "200", "normalized max is written back to the input");
assert(elements["filter-chips"].innerHTML.includes("Recommended Level: 1–200"), "filter chip shows normalized level values");
assert(run(`__renderCalls`) >= 1, "map level change event triggers render");
elements["map-boss-toggle"].checked = true;
fire(elements["map-boss-toggle"], "change");
assertEqual(run(`filters.hasBoss`), true, "bindStatic change event updates Has field boss");
assert(elements["filter-chips"].innerHTML.includes("Has field boss"), "Has field boss chip appears after the checkbox change event");
elements["f2"].value = "weekly";
fire(elements["f2"], "change");
assertEqual(run(`filters.f2`), "weekly", "bindStatic change event updates the map type select");
elements["map-level-max"].value = "";
fire(elements["map-level-max"], "keydown", { key: "Enter" });
assertEqual(run(`filters.mapLevelMax`), "", "Enter on a Recommended Level input applies the filter");
run(`render = __origRenderForBind; resetFilters();`);
assertEqual(run(`filters.f2`), "", "resetFilters clears the map type filter");
assertEqual(run(`filters.mapLevelMin + "|" + filters.mapLevelMax`), "|", "resetFilters clears Recommended Level inputs state");
assertEqual(run(`filters.hasBoss`), false, "resetFilters clears Has field boss state");
assertEqual(elements["map-level-min"].value + "|" + elements["map-level-max"].value, "|", "resetFilters clears Recommended Level DOM inputs");
assertEqual(elements["f2"].value, "", "resetFilters clears the map type select");
assertEqual(elements["map-boss-toggle"].checked, false, "resetFilters unchecks the Has field boss input");

// ---- 5. Farm here carries the map into Farm Finder ----
run(`
  var __navCalls = [];
  var __origNavigate = navigate;
  var __origConfigure = configureToolbar;
  var __origRender = render;
  var __origClose = closeModal;
  closeModal = function() { __navCalls.push("close"); };
  navigate = function(section) { __navCalls.push("navigate:" + section); currentSection = section; monsterSubView = "monsters"; itemSubView = "items"; craftMode = "recipes"; resetFilters(); };
  configureToolbar = function(section) { __navCalls.push("toolbar:" + section); };
  render = function() { __navCalls.push("render"); };
  farmLevel = 80;
  filters.sort = "ratio";
  filters.search = "";
  showFarmForMap("map::WORLD_ALQUELTMOREZAFIELD_01");
`);
assertEqual(JSON.stringify(run(`__navCalls`)), JSON.stringify(["close", "navigate:monsters", "toolbar:monsters", "render"]), "Farm here closes the modal, opens Monsters and renders");
assertEqual(run(`farmMapFilter && farmMapFilter.id`), "map::WORLD_ALQUELTMOREZAFIELD_01", "Farm here stores the map ID filter");
assertEqual(run(`farmMapFilter && farmMapFilter.worldKey`), "WORLD_ALQUELTMOREZAFIELD_01", "Farm here stores the map world key filter");
assertEqual(run(`currentSection`), "monsters", "Farm here switches to Monsters");
assertEqual(run(`monsterSubView`), "farm", "Farm here opens the Farm finder sub-view");
assertEqual(run(`filters.sort`), "ratio", "Farm here resets sorting to EXP ÷ HP");
const alqFarmCount = run(`currentList().length`);
const expectedAlqFarm = farmPayload.rows.filter((r) => (r.maps || []).some((m) => m.app_map_id === "map::WORLD_ALQUELTMOREZAFIELD_01")).length;
assertEqual(alqFarmCount, expectedAlqFarm, "Farm here shows the ranked Normal monsters on that map");
assertEqual(alqFarmCount, 7, "Al Quelt Moreza Farm here shows 7 ranked rows");
assert(run(`currentList().every((r) => (r.maps || []).some((m) => m.app_map_id === "map::WORLD_ALQUELTMOREZAFIELD_01"))`), "every Farm here row belongs to the selected map");
assert(run(`currentList().every((r) => r.level >= 12 && r.level <= 15)`), "Farm here ignores the ±5 level window so all map levels show");
const farmControls = run(`farmControlsHtml()`);
const farmControlsText = plain(farmControls);
assert(farmControls.includes("k87-map-filter") && farmControlsText.includes("Map filter:") && farmControlsText.includes("all levels shown"), "Farm toolbar shows the active map filter banner");
assert(farmControlsText.includes("All levels") && farmControlsText.includes("Level window paused for this map"), "Farm toolbar explains the level window is paused for the map");
assert(farmControlsText.includes("7 monsters on this map"), "Farm toolbar count uses the map rows");
assert(farmControls.includes('data-act="clear-farm-map"'), "Farm toolbar has a Clear map filter button");
assert(!farmControlsText.includes("Level window Lv 75–85"), "Farm toolbar does not show the hidden level window as active");
assert(run(`subFor("monsters", 7, currentList())`).includes("on Al Quelt Moreza · all levels"), "farm subheader names the map filter and all levels");

run(`showFarmForMap("map::WORLD_REBOLDOEUXCITY_01");`);
assertEqual(run(`currentList().length`), 0, "Farm here on a map with no ranked rows returns zero rows honestly");
const noFarmHtml = plain(run(`farmViewHtml([])`));
assert(noFarmHtml.includes("No ranked Normal monsters on this map match your current filters."), "empty Farm here map state explains there are no ranked rows on this map");
assert(noFarmHtml.includes("Map filter:") && noFarmHtml.includes("Cite de Reboldoeux"), "empty Farm here map state still shows the map filter");

run(`clearFarmMapFilter();`);
assertEqual(run(`farmMapFilter`), null, "Clear map filter clears the map filter");
assertEqual(run(`currentList().length`), 123, "after clearing the map filter the normal Lv 75–85 farm window returns");
const normalControlsText = plain(run(`farmControlsHtml()`));
assert(normalControlsText.includes("Level window Lv 75–85") && !normalControlsText.includes("Map filter:"), "normal Farm controls return after clearing the map filter");

run(`showFarmForMap("map::WORLD_ALQUELTMOREZAFIELD_01"); resetFilters();`);
assertEqual(run(`farmMapFilter`), null, "resetFilters clears a Farm here map filter");

run(`
  var __farmClick = null;
  var __origShowFarm = showFarmForMap;
  showFarmForMap = function(id) { __farmClick = id; };
  onClickDelegate({ target: { closest: (sel) => {
    if (sel === "[data-close]") return null;
    if (sel === "[data-act]") return { getAttribute: (k) => (k === "data-act" ? "farm-here" : (k === "data-id" ? "map::WORLD_STARTONIABATTLE_01" : null)) };
    return null;
  } } });
  showFarmForMap = __origShowFarm;
  navigate = __origNavigate;
  configureToolbar = __origConfigure;
  render = __origRender;
  closeModal = __origClose;
`);
assertEqual(run(`__farmClick`), "map::WORLD_STARTONIABATTLE_01", "the Farm here click action calls showFarmForMap with the map ID");

// ---- 6. Markup and style wiring ----
assert(INDEX_HTML.includes('id="f2"') && INDEX_HTML.includes('id="map-level-min"') && INDEX_HTML.includes('id="map-level-max"') && INDEX_HTML.includes('id="map-boss-toggle"'), "index has map type, Recommended Level and Has field boss controls");
assert(INDEX_HTML.includes("Recommended Level") && INDEX_HTML.includes("Has field boss"), "index labels the new map filters");
assert(INDEX_HTML.includes("styles.css?v=51") && !INDEX_HTML.includes("styles.css?v=29"), "index bumps the stylesheet cache version to 49");
assert(CSS.includes('grid-template-areas: "preview top" "preview main"'), "desktop map layout keeps the map left and the summary top-right");
assert(CSS.includes('grid-template-areas: "top" "preview" "main"'), "mobile map layout puts the summary before the map and detail lists");
assert(CSS.includes(".map-detail-layout [hidden]") && CSS.includes(".map-show-all") && CSS.includes(".map-item-tools") && CSS.includes(".map-data-notes-body"), "compact map list, hidden rows, item search and data notes styles exist");
assert(CSS.includes(".map-jump-bar") && /\.map-jump-bar\s*\{[^}]*position:\s*sticky/.test(CSS) && CSS.includes(".map-jump-btn") && CSS.includes(".k50-detail-id"), "map jump bar, jump buttons and detail ID styles exist");
assert(CSS.includes("--modal-pad-top: calc(clamp(16px, 2vw, 32px) + 32px)") && CSS.includes("top: calc(-1 * var(--modal-pad-top) - 1px)") && CSS.includes("top: calc(52px - var(--modal-pad-top) - 1px)"), "sticky jump bar and preview positions derive from the modal top padding");
assert(!/\.map-jump-btn:hover[^{]*\{[^}]*outline:\s*none/.test(CSS), "jump buttons keep the global keyboard focus outline");
assert(CSS.includes(".map-item-search, .map-chip, .map-show-all, .map-jump-btn, .map-stats-btn, .map-region-monster-btn { min-height: 44px; }"), "map jump buttons and monster stats controls keep 44px touch targets on mobile");
assert(CSS.includes("@media (max-width: 374px)") && CSS.includes(".map-jump-btn { padding: 5px 8px; font-size: 11px; }") && CSS.includes("@media (max-width: 340px)") && CSS.includes(".map-jump-btn { padding: 4px 5px; font-size: 10px; }"), "very narrow phones compact the jump buttons");
assert(CSS.includes(".map-item-result:empty { height: 0;") && !CSS.includes(".map-item-result:empty { display: none"), "empty item result stays rendered for screen readers");
assert(CSS.includes(".modal-panel--map { --modal-pad-top: 24px; padding-top: var(--modal-pad-top); }") && CSS.includes(".modal-panel--map .map-farm-btn { min-height: 44px; }") && CSS.includes("Consolidated touch rules"), "short landscape map modal compacts its header and keeps a 44px primary action");
assert(CSS.includes(".map-summary") && CSS.includes(".map-boss-row") && CSS.includes(".map-level-filter") && CSS.includes(".k87-map-filter") && CSS.includes(".map-farm-note"), "new map summary, boss row, map filter and farm filter styles exist");
assert(CSS.includes(".badge.map-field-boss-tag") && CSS.includes(".map-field-boss-tag-icon") && CSS.includes(".region-field-boss-summary") && CSS.includes(".map-card.map-has-field-boss"), "Field boss map tag styles exist");

console.log("\nMaps details UI tests: " + passed + " passed, " + failed + " failed");
process.exit(failed > 0 ? 1 : 0);
