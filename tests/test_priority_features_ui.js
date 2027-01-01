// Behavior tests for the 2026-12-28 GEM Index improvement pass:
// Collection Book tools, visible backup/restore, item filters, hero level +
// character EXP calculators, and Farm finder presets / item-drop mode.
// Run: node tests/test_priority_features_ui.js
"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ROOT = path.join(__dirname, "..");
const APP_JS = path.join(ROOT, "static", "js", "app.js");
const REFERENCE_JS = path.join(ROOT, "static", "js", "reference.js");
const SEARCH_JS = path.join(ROOT, "static", "js", "search.js");
const INDEX_HTML = fs.readFileSync(path.join(ROOT, "static", "index.html"), "utf8");
const CSS = fs.readFileSync(path.join(ROOT, "static", "css", "styles.css"), "utf8");
const readJson = (rel) => JSON.parse(fs.readFileSync(path.join(ROOT, rel), "utf8"));

const lootPayload = readJson("data/gem_loot_finder.json");
const collPayload = readJson("data/collection_data.json");
const k84Payload = readJson("data/research/k84_hero_details_pipeline/web/k84_hero_details_web.json");
const setsPayload = readJson("data/research/k81_equipment_sets_pipeline/web/k81_equipment_sets_web.json");
const craftPayload = readJson("data/research/k78_crafting_pipeline/web/k78_crafting_web.json");
const k85Payload = readJson("data/research/k85_enhancement_pipeline/web/k85_enhancement_web.json");
const farmPayload = readJson("data/research/k87_farm_finder_pipeline/web/k87_farm_finder_web.json");
const weeklyPayload = readJson("data/weekly_dungeons.json");
const rionPayload = readJson("data/rion_dungeon_audit.json");
const progressionPayload = readJson("data/research/k78_hero_pipeline/outputs/k78_progression.json");
const expPayload = {
  schema: "k78_exp_table_web_v1",
  rows: progressionPayload.exp_table.map((r) => ({
    level: r.CHARACTER_LEVEL,
    tier_type: r.TIER_TYPE,
    tier_level: r.TIER_LEVEL,
    character_exp: r.CHARACTER_EXP,
    family_exp: r.FAMILY_EXP,
  })),
};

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
    click() { this._clicked = true; },
  };
}
const elementIds = [
  "collection-toolbar", "filter-chips", "filter-toggle", "toolbar-filters", "f1", "f2", "f3", "fSort",
  "zero-loot-wrap", "zero-loot-toggle", "codex-wrap", "codex-toggle", "droppable-wrap", "droppable-toggle",
  "set-filter-wrap", "set-filter-toggle", "craftable-filter-wrap", "craftable-filter-toggle",
  "enhance-filter-wrap", "enhance-filter-toggle", "verified-spawns-wrap", "verified-spawns-toggle",
  "map-level-wrap", "map-level-min", "map-level-max", "map-boss-wrap", "map-boss-toggle",
  "search", "grid", "app", "home-hub", "section-view", "home-btn", "section-title", "section-sub",
  "modal", "modal-panel", "toast", "top-owned", "top-owned-count", "favorites-panel",
];
const elements = {};
elementIds.forEach((id) => { elements[id] = makeEl(id); });
elements["modal"].hidden = true;
elements["favorites-panel"].hidden = true;
elements["toast"].hidden = true;

let confirmResult = true;
let fetchCalls = [];
let fetchImpl = async () => ({ ok: false, status: 404, json: async () => ({}) });

class FakeFormData {
  constructor() { this.entries = []; }
  append(name, value) { this.entries.push([name, value]); }
}

const sandbox = {
  console,
  performance: { now: () => 0 },
  setTimeout: () => 0,
  clearTimeout: () => {},
  window: {
    scrollTo() {},
    confirm() { return confirmResult; },
  },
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
  FormData: FakeFormData,
  fetch: (...args) => fetchImpl(...args),
  __loot: lootPayload,
  __coll: collPayload,
  __k84: k84Payload,
  __sets: setsPayload,
  __craft: craftPayload,
  __k85: k85Payload,
  __farm: farmPayload,
  __weekly: weeklyPayload,
  __rion: rionPayload,
  __exp: expPayload,
  __capture(html) { sandbox.__modalHtml = String(html || ""); },
  __renderCalls: 0,
  __toast: null,
};
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(REFERENCE_JS, "utf8"), sandbox, { filename: "static/js/reference.js" });
vm.runInContext(fs.readFileSync(APP_JS, "utf8"), sandbox, { filename: "static/js/app.js" });
vm.runInContext(fs.readFileSync(SEARCH_JS, "utf8"), sandbox, { filename: "static/js/search.js" });

function run(code) { return vm.runInContext(code, sandbox); }
function plain(html) {
  return String(html).replace(/<[^>]*>/g, " ").replace(/&#39;/g, "'").replace(/&amp;/g, "&").replace(/&quot;/g, "\"").replace(/\s+/g, " ");
}
function count(html, pattern) { return (String(html).match(pattern) || []).length; }
function jsonResponse(body, status = 200) {
  return { ok: status >= 200 && status < 300, status, json: async () => body };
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
function clickAct(kind, extra) {
  sandbox.__clickAttrs = Object.assign({ "data-act": kind }, extra || {});
  run(`onClickDelegate({ target: { closest(sel) { if (sel === "[data-act]") return { getAttribute(k) { return __clickAttrs[k] != null ? __clickAttrs[k] : null; } }; return null; } } });`);
}

run(`
  DB.items = __loot.items || [];
  DB.monsters = __loot.monsters || [];
  DB.items.forEach((x) => { if (x.name == null) x.name = x.name_en || ""; byId.item.set(x.id, x); });
  // Mirror boot: the weekly dungeon and Rion overlays add native drop items that are not in the base dataset.
  (function () {
    const addItem = (id, meta, sourceType) => {
      if (byId.item.has(id) || !meta) return;
      const item = {
        id, name_en: meta.name_en || ("Item " + id), name: meta.name_en || ("Item " + id),
        type: meta.type || "Etc", category: meta.category || "", rarity: meta.rarity || "Normal",
        is_codex_piece: (meta.category || "") === "Monster Piece", source_type: sourceType,
      };
      DB.items.push(item); byId.item.set(id, item);
    };
    const used = new Set();
    (__weekly.days || []).forEach((day) => (day.drops || []).forEach((drop) => {
      const meta = (__weekly.drop_items || {})[String(drop.item_id)] || {};
      if (meta.category === "Monster Piece") return;
      used.add(Number(drop.item_id));
    }));
    used.forEach((id) => addItem(id, (__weekly.drop_items || {})[String(id)], "native_weekly_cDropTable"));
    Object.entries(__rion.drop_items || {}).forEach(([id, meta]) => addItem(Number(id), meta, "native_rion_cDropTable"));
  })();
  DB.monsters.forEach((x) => { if (x.name == null) x.name = x.name_en || ""; byId.monster.set(x.id, x); });
  DB.collections = __coll;
  DB.heroDetails = __k84;
  DB.heroExpTable = __exp;
  DB.gameSets = __sets;
  DB.crafting = __craft;
  DB.enhancement = __k85;
  DB.farmFinder = __farm;
  openModal = function(html) { __capture(html); };
  __realRenderForTitles = render;
  render = function() { __renderCalls++; };
`);

(async () => {
// ---- Static wiring + older feature regression checks ----
assert(INDEX_HTML.includes("styles.css?v=51"), "index bumps the stylesheet cache version to 49");
assert(!INDEX_HTML.includes('id="backup-btn"') && !INDEX_HTML.includes('id="backup-panel"') && INDEX_HTML.includes('id="tools-btn"') && INDEX_HTML.includes('data-act="open-tools"'), "index replaces backup/reference chips with a Tools button");
assert(INDEX_HTML.includes('id="set-filter-toggle"') && INDEX_HTML.includes('id="craftable-filter-toggle"') && INDEX_HTML.includes('id="enhance-filter-toggle"'), "index has item set/craftable/enhanceable filters");
assert(CSS.includes(".tools-modal-grid") && CSS.includes(".k87-mode") && CSS.includes(".k87-presets") && CSS.includes(".k78-exp-answer") && CSS.includes(".coll-tool-btn--danger"), "new styles are present");
const appSource = fs.readFileSync(APP_JS, "utf8") + fs.readFileSync(SEARCH_JS, "utf8");
assert(appSource.includes('kind === "coll-hide-completed"') && appSource.includes('kind === "coll-reset-progress"') && appSource.includes('kind === "open-tools"') && appSource.includes('kind === "farm-mode"') && appSource.includes('kind === "farm-window-radius"'), "new click actions are wired");
assert(appSource.includes('fetch("/data/k78_exp_table.json")') && appSource.includes('"/api/state/collection/reset"'), "new frontend data endpoints are wired");
// Layout pass: Tools modal with five tools, clearer labels, five top tabs stay.
assert(!INDEX_HTML.includes('id="home-tools"') && count(INDEX_HTML, /data-act="home-tool"/g) === 0, "Home no longer has a Tools row");
assert(appSource.includes('data-act="home-tool" data-tool="hero-collections"') && appSource.includes('data-act="home-tool" data-tool="pet-collections"') && appSource.includes('data-act="home-tool" data-tool="item-collections"') && appSource.includes('data-act="home-tool" data-tool="monster-collections"') && appSource.includes('data-act="home-tool" data-tool="reference"'), "Tools modal lists Hero, Pet, Item and Monster Collections and Game Reference");
assert(!appSource.includes('data-tool="enhance"') && !appSource.includes('data-tool="farm"') && !appSource.includes('data-tool="collections"'), "Enhancement calculator, Farm finder and the single Collections entry are removed from Tools");
assert(appSource.includes("<b>Hero Collections</b>") && appSource.includes("<b>Pet Collection</b>") && appSource.includes("<b>Item Collections</b>") && appSource.includes("<b>Monster Collections</b>") && appSource.includes("<b>Game Reference</b>"), "Tools modal uses the clear labels");
assert(INDEX_HTML.includes("Tools</span>") && !INDEX_HTML.includes(">Reference</span>") && !INDEX_HTML.includes(">Collection Book<") && !INDEX_HTML.includes('id="reference-btn"'), "Top bar has one Tools entry and no duplicate Game Reference");
assertEqual(count(INDEX_HTML, /class="top-pill/g), 5, "top navigation keeps Home plus the four tabs");
for (const sec of ["characters", "items", "monsters", "maps"]) assert(INDEX_HTML.includes('class="top-pill" data-act="section" data-section="' + sec + '"') || INDEX_HTML.includes('class="top-pill active" data-act="section" data-section="home"') || INDEX_HTML.includes('data-section="' + sec + '"'), "top tab " + sec + " is present");
assertEqual(run("SECTIONS.maps"), "Maps", "Maps section title uses the short label");
assert(appSource.includes("function openHomeTool(tool)") && appSource.includes('kind === "home-tool"'), "Home tool clicks are wired to openHomeTool");
assert(appSource.includes("function setK85EnhanceTab(tab)") && appSource.includes('kind === "k85-tab"'), "Enhancement tab clicks are wired");
assert(CSS.includes(".tools-modal-grid") && CSS.includes(".home-tool-btn") && !CSS.includes(".home-tools-row"), "Tools modal styles replace the Home Tools row styles");
assert(appSource.includes("<small>Hero groups and hero growth</small>") && appSource.includes("<small>Pets by grade and collection tiers</small>") && !INDEX_HTML.includes("Hero, pet, item and monster sets"), "Tools Hero Collections and Pet Collection copy are clear");
assert(CSS.includes("@media (min-width: 901px) and (max-width: 1439px)") && !CSS.includes("max-width: 1180px)"), "narrow desktop header rules cover 901-1439 px without a label-overlap gap");
assert(appSource.includes("[data-k85-tab-panel]") && appSource.includes('class="k85-step-panel" data-k85-panel>') && appSource.includes("function focusSectionHeading()"), "tab panels and ladder step panels use separate markers and Home tools move focus");
// Older collection helpers stay intact.
assert(run("typeof collToggleToolButton === 'function' && typeof collStarButton === 'function'"), "existing collection bookmark helpers are still present");
assert(run("document.getElementById('favorites-panel') && typeof renderFavoritesPanel === 'function' && typeof initShellControls === 'function'"), "existing favorites panel wiring is intact");

// ---- Collection Book: hide completed + reset progress ----
const heroInfo = run(`(() => {
  currentSection = "characters"; characterSubView = "collection"; heroCollectionTab = "hero";
  collectionOwned.clear(); collectionBookmarks.clear(); collectionBookmarksOnly = false; collectionHideCompleted = false;
  filters.search = "";
  const g = DB.collections.heroes.groups[0];
  g.heroes.forEach((h) => collectionOwned.add(heroOwnedKey(g, h)));
  collectionBookmarks.add("hero-group:1111");
  return { groups: DB.collections.heroes.groups.length, name: g.name, key: "hero-group:1111" };
})()`);
assertEqual(count(run("renderHeroGroupsView()"), /class="coll-card coll-hero-card/g), heroInfo.groups, "all hero groups render when Hide completed is off");
const heroHidden = run("collectionHideCompleted = true; renderHeroGroupsView()");
assertEqual(count(heroHidden, /class="coll-card coll-hero-card/g), heroInfo.groups - 1, "Hide completed removes a fully checked hero group");
assert(heroHidden.includes('data-act="coll-hide-completed" aria-pressed="true"'), "Hide completed button shows its pressed state");
assert(heroHidden.includes('data-act="coll-reset-progress"'), "hero collection view has Reset progress");
const heroAll = run(`(() => {
  const g = DB.collections.heroes.groups[0];
  collectionOwned.clear();
  g.heroes.forEach((h) => collectionOwned.add(heroOwnedKey(g, h)));
  DB.collections.heroes.groups.forEach((grp) => grp.heroes.forEach((h) => collectionOwned.add(heroOwnedKey(grp, h))));
  return renderHeroGroupsView();
})()`);
assert(plain(heroAll).includes("No incomplete hero collection groups match") && plain(heroAll).includes("Turn off Hide completed"), "Hide completed shows a clear empty message when every hero group is complete");

const itemInfo = run(`(() => {
  currentSection = "items"; itemSubView = "collection"; itemCollectionTab = "attack"; itemCollectionStatus = "active";
  itemCollectionCraftable = false; collectionHideCompleted = false; collectionBookmarksOnly = false; filters.search = "";
  collectionOwned.clear(); collectionBookmarks.clear();
  const groups = DB.collections.items.groups.filter((g) => g.active && g.tab === "attack");
  const g = groups.find((x) => x.rows.length);
  g.rows.forEach((r) => collectionOwned.add(itemOwnedKey(g, r)));
  return { total: groups.length, name: g.name };
})()`);
assertEqual(count(run("renderItemCollectionView()"), /class="coll-card coll-item-card/g), itemInfo.total, "all active Attack item groups render before hiding completed");
const itemHidden = run("collectionHideCompleted = true; renderItemCollectionView()");
assertEqual(count(itemHidden, /class="coll-card coll-item-card/g), itemInfo.total - 1, "Hide completed removes a fully checked item group");
assert(itemHidden.includes('data-act="coll-hide-completed"') && itemHidden.includes('data-act="coll-reset-progress"'), "item collection view shows Hide completed and Reset progress");

const monsterInfo = run(`(() => {
  currentSection = "monsters"; monsterSubView = "collection";
  collectionOwned.clear(); collectionBookmarks.clear(); collectionHideCompleted = false; collectionBookmarksOnly = false; filters.search = "";
  const grouped = monsterCollectionAreaGroups(DB.collections.monsters.groups);
  const area = grouped.areas[0];
  const areaGroups = grouped.byArea.get(area);
  const g = areaGroups[0];
  for (const m of g.monsters) for (const l of m.levels) collectionOwned.add(monsterOwnedKey(g, m, l.level));
  monsterCollectionAreaFilter = area;
  return { area, total: areaGroups.length };
})()`);
const monsterBefore = run("renderMonsterCollectionView()");
assertEqual(count(monsterBefore, /class="coll-card coll-monster-card/g), monsterInfo.total, "all monster regions in the area render before hiding completed");
const monsterHidden = run("collectionHideCompleted = true; renderMonsterCollectionView()");
assertEqual(count(monsterHidden, /class="coll-card coll-monster-card/g), monsterInfo.total - 1, "Hide completed removes a fully checked monster region");
assert(monsterHidden.includes('data-act="coll-hide-completed"') && monsterHidden.includes('data-act="coll-reset-progress"'), "monster codex view shows Hide completed and Reset progress");
const petHtml = run("collectionHideCompleted = false; renderPetCollectionView()");
assert(petHtml.includes('data-act="coll-reset-progress"') && !petHtml.includes('data-act="coll-hide-completed"'), "pet collection has Reset progress but no ambiguous group Hide completed");

// Reset progress: cancel keeps state; confirm calls the server and keeps bookmarks.
const resetState = run(`(() => {
  collectionOwned.clear(); collectionBookmarks.clear(); collectionHeroGrow.clear();
  collectionOwned.add("p:3"); collectionOwned.add("p:4"); collectionBookmarks.add("pet:3"); collectionHeroGrow.set("11111:0", 30);
  currentSection = "characters"; characterSubView = "collection"; heroCollectionTab = "pets";
  return { owned: collectionOwned.size, bookmarks: collectionBookmarks.size, grow: collectionHeroGrow.size };
})()`);
fetchCalls = [];
fetchImpl = async (url, opts = {}) => {
  fetchCalls.push({ url, method: opts.method || "GET" });
  return jsonResponse({ sets: [], owned: [], collection_owned: [], collection_bookmarks: ["pet:3"], collection_hero_grow: [] });
};
confirmResult = false;
await run("resetCollectionProgress()");
assertEqual(fetchCalls.length, 0, "Reset progress makes no request when the user cancels");
assertEqual(run("collectionOwned.size"), resetState.owned, "cancelled reset keeps collection progress");
confirmResult = true;
await run("resetCollectionProgress()");
assert(fetchCalls.length === 1 && fetchCalls[0].url === "/api/state/collection/reset" && fetchCalls[0].method === "POST", "confirmed reset posts to the collection reset endpoint");
assertEqual(run("collectionOwned.size"), 0, "confirmed reset clears local collection progress");
assertEqual(run("collectionHeroGrow.size"), 0, "confirmed reset clears saved hero growth totals");
assert(run("collectionBookmarks.has('pet:3')"), "reset progress keeps collection bookmarks");
assert(elements["toast"].textContent.includes("Collection progress reset."), "reset progress shows a toast");
// Saved hero growth totals alone still count as progress to reset.
fetchCalls = [];
run(`collectionOwned.clear(); collectionHeroGrow.clear(); collectionHeroGrow.set("11111:1", 40); collectionBookmarks.add("pet:3");`);
confirmResult = true;
await run("resetCollectionProgress()");
assertEqual(fetchCalls.length, 1, "Reset progress runs when only saved hero growth totals exist");
assertEqual(run("collectionHeroGrow.size"), 0, "growth-only reset clears saved hero growth totals");
assert(run("collectionBookmarks.has('pet:3')"), "growth-only reset keeps collection bookmarks");

// ---- Item filters backed by local data ----
run(`
  currentSection = "items"; itemSubView = "items";
  filters.search = ""; filters.f1 = ""; filters.f2 = ""; filters.f3 = "";
  filters.showCodex = true; filters.droppableOnly = false;
  filters.itemSetOnly = false; filters.itemCraftableOnly = false; filters.itemEnhanceableOnly = false;
  filters.sort = "name"; _clearFilterCache();
`);
assertEqual(run("DB.items.length"), 1113, "boot-added weekly Hero Piece RandomBoxes and the Rion item bring the live item list to 1,113; Monster Pieces are left out");
assertEqual(run("DB.items.filter((x) => itemSetIdSet().has(String(x.id))).length"), 79, "local equipment set membership covers 79 live items");
assert(run("itemCraftableIdSet().has('4020714041')"), "weekly-added Hero Piece RandomBox of Hearts is a recipe output");
assertEqual(run("DB.items.filter((x) => itemCraftableIdSet().has(String(x.id))).length"), 26, "local crafting recipes produce 26 live craftable items (19 base + 7 weekly)");
assertEqual(run("DB.items.filter((x) => itemEnhanceableIdSet().has(String(x.id))).length"), 376, "local enhancement tables link 376 live items");
run("filters.itemSetOnly = true; _clearFilterCache();");
assertEqual(run("currentList().length"), 79, "In an equipment set filters the item list to 79");
run("filters.itemSetOnly = false; filters.itemCraftableOnly = true; _clearFilterCache();");
assertEqual(run("currentList().length"), 26, "Craftable only filters the live item list to 26");
run("filters.itemCraftableOnly = false; filters.itemEnhanceableOnly = true; _clearFilterCache();");
assertEqual(run("currentList().length"), 376, "Enhanceable only filters the item list to 376");
run("filters.itemEnhanceableOnly = false; filters.itemSetOnly = true; _clearFilterCache(); configureToolbar('items');");
assert(elements["set-filter-wrap"].hidden === false && elements["craftable-filter-wrap"].hidden === false && elements["enhance-filter-wrap"].hidden === false, "configureToolbar reveals the three item filters when local data exists");
elements["set-filter-toggle"].checked = true;
elements["set-filter-wrap"].hidden = false;
run("refreshFilterUi();");
assert(elements["filter-chips"].innerHTML.includes("In an equipment set"), "active filter chips include In an equipment set");
run("clearFilterChip('item-set');");
assert(run("filters.itemSetOnly") === false && elements["set-filter-toggle"].checked === false, "clearing the chip turns off the item set filter");
assert(!elements["filter-chips"].innerHTML.includes("In an equipment set"), "cleared item set chip is removed");
run("filters.search = ''; filters.showCodex = false; filters.itemCraftableOnly = false; filters.itemEnhanceableOnly = false; filters.itemSetOnly = false; _clearFilterCache();");
const baselineItems = run("currentList().length");
assertEqual(baselineItems, run(`DB.items.filter((x) => !x.is_codex_piece && x.category !== "Monster Piece").length`), "default item list keeps its existing codex-hiding behavior");

// Toolbar search placeholder follows the active view and resets when leaving Farm finder.
run("monsterSubView = 'farm'; farmMode = 'item'; configureToolbar('monsters');");
assertEqual(elements["search"].placeholder, "Search item drops...", "Farm finder keeps its item-drop search placeholder");
run("itemSubView = 'items'; configureToolbar('items');");
assertEqual(elements["search"].placeholder, "Filter this collection...", "leaving Farm finder restores the default search placeholder");
run("monsterSubView = 'monsters'; farmMode = 'exp'; configureToolbar('items');");

// ---- Hero level stats + character EXP calculator ----
assertEqual(run("k84HeroStatsAtLevel(DB.heroDetails.heroes.RETIFF, 1).stats.ATK"), 8, "level 1 ATK matches tier 1 table base");
assertEqual(run("k84HeroStatsAtLevel(DB.heroDetails.heroes.RETIFF, 1).stats.MHP"), 223, "level 1 Max HP matches tier 1 table base");
assertEqual(run("k84HeroStatsAtLevel(DB.heroDetails.heroes.RETIFF, 60).stats.ATK"), 67, "level 60 uses tier 1 growth: 8 + 1 × 59");
assertEqual(run("k84HeroStatsAtLevel(DB.heroDetails.heroes.RETIFF, 61).stats.ATK"), 69, "level 61 switches to tier 2 base and growth: 9 + 1 × 60");
assertEqual(run("k84HeroStatsAtLevel(DB.heroDetails.heroes.RETIFF, 80).stats.ATK"), 88, "level 80 uses tier 2 growth: 9 + 1 × 79");
assertEqual(run("k84HeroStatsAtLevel(DB.heroDetails.heroes.RETIFF, 80).stats.MHP"), run("289 + 33 * 79"), "level 80 Max HP uses tier 2 growth");
assertEqual(run("k84HeroStatsAtLevel(DB.heroDetails.heroes.RETIFF, 999).level"), 80, "level input clamps above the hero max level");
assert(run("k84HeroStatsAtLevel((() => { const h = JSON.parse(JSON.stringify(DB.heroDetails.heroes.RETIFF)); h.promotion = []; return h; })(), 10)") === null, "level stats return null without a promotion max-level row");
const retiffDetail = "DB.heroDetails.heroes.RETIFF";
const levelHtml = run(`k84HeroLevelCalcHtml({ code: 'RETIFF' }, ${retiffDetail})`);
assert(levelHtml.includes('data-k84-level-calc') && levelHtml.includes('id="k84-level-input"') && levelHtml.includes('max="80"') && levelHtml.includes('value="80"'), "hero level calculator renders the level input with local range");
assert(plain(levelHtml).includes("Tier 2") && plain(levelHtml).includes("Awakening bonus is not included"), "hero level calculator labels tier and excludes awakening");
assert(plain(levelHtml).includes("exact in-game formula is not verified"), "hero level calculator carries the local-data formula caveat");
const k84Stats = run(`k84StatsHtml({ code: 'RETIFF' }, ${retiffDetail})`);
assert(k84Stats.includes('data-k84-level-calc') && k84Stats.includes('data-k78-exp-calc') && k84Stats.includes("Base stats &amp; growth"), "hero stats tab includes level stats, EXP calculator and existing base stats");
assert(k84Stats.includes('k84-stat-value">8<'), "existing tier 1 base stat cards stay rendered");

assertEqual(run("k78ExpBetween(1, 2).required"), 4700, "1 → 2 uses the level 1 cumulative threshold");
assertEqual(run("k78ExpBetween(2, 3).required"), 12700, "2 → 3 uses the difference between rows 2 and 1");
assertEqual(run("k78ExpBetween(79, 80).required"), 82708500, "79 → 80 uses the local row difference");
assertEqual(run("k78ExpBetween(1, 80).required"), 1042731600, "1 → 80 uses the local cumulative threshold for level 79");
assertEqual(run("k78ExpBetween(80, 80).ok"), false, "target level must be higher than current level");
assert(plain(run("k78ExpResultHtml()")).includes("1,042,731,600"), "EXP calculator result formats the needed EXP");
const expHtml = run("k78ExpCalculatorHtml()");
assert(expHtml.includes('data-k78-exp-calc') && expHtml.includes('data-k78-exp-input="from"') && expHtml.includes('data-k78-exp-input="to"') && expHtml.includes("cCharacterExpTable"), "EXP calculator renders inputs and data note");
assert(expHtml.includes("exact in-game formula is not verified") && !expHtml.includes("Awakening is not included"), "EXP note states the local-data formula caveat without an unrelated awakening note");
run("const __prevHD = DB.heroDetails; DB.heroDetails = null; __noExportStats = k84StatsHtml({ code: 'RETIFF' }, null); DB.heroDetails = __prevHD;");
assert(run("__noExportStats").includes("Hero details export not loaded") && run("__noExportStats").includes("data-k78-exp-calc"), "EXP calculator is still reachable when the K84 export is missing");
const noHeroStats = run("k84StatsHtml({ code: 'GARCIA' }, null)");
assert(noHeroStats.includes("Base stats and growth unavailable") && noHeroStats.includes("data-k78-exp-calc"), "EXP calculator stays reachable for heroes without stat rows");
run("const __prevExp = DB.heroExpTable; DB.heroExpTable = null; __noExpResult = k78ExpBetween(1, 2); __noExpHtml = k78ExpCalculatorHtml(); DB.heroExpTable = __prevExp;");
assertEqual(run("__noExpResult.ok"), false, "EXP calculator reports missing table data");
assertEqual(run("__noExpHtml"), "", "EXP calculator hides when table data is missing");

const levelUpdate = run(`(() => {
  const result = { innerHTML: "" };
  const wrap = { querySelector: (sel) => sel === "[data-k84-level-result]" ? result : null };
  const input = { value: "61", getAttribute: (k) => k === "data-k84-level-input" ? "RETIFF" : null, closest: (sel) => sel === "[data-k84-level-calc]" ? wrap : null };
  updateK84HeroLevelCalc(input);
  return { inputValue: input.value, html: result.innerHTML };
})()`);
assert(levelUpdate.html.includes("2,269") && levelUpdate.inputValue === "61", "level input handler recalculates the displayed stats");
const blankLevel = run(`(() => {
  const result = { innerHTML: "" };
  const wrap = { querySelector: (sel) => sel === "[data-k84-level-result]" ? result : null };
  const input = { value: "", getAttribute: (k) => k === "data-k84-level-input" ? "RETIFF" : null, closest: (sel) => sel === "[data-k84-level-calc]" ? wrap : null };
  updateK84HeroLevelCalc(input);
  return { inputValue: input.value, html: result.innerHTML };
})()`);
assert(blankLevel.inputValue === "" && blankLevel.html.includes("Enter a level from 1 to 80."), "blank hero level input shows an error instead of a stale result");
const expUpdate = run(`(() => {
  const result = { innerHTML: "" };
  const fromEl = { value: "60" }; const toEl = { value: "61" };
  const wrap = { querySelector: (sel) => sel === "[data-k78-exp-result]" ? result : (sel === '[data-k78-exp-input="from"]' ? fromEl : (sel === '[data-k78-exp-input="to"]' ? toEl : null)) };
  const input = { closest: (sel) => sel === "[data-k78-exp-calc]" ? wrap : null };
  updateK78ExpCalculator(input);
  return { html: result.innerHTML, from: heroExpCalc.from, to: heroExpCalc.to };
})()`);
assert(expUpdate.html.includes("17,649,500") && expUpdate.from === 60 && expUpdate.to === 61, "EXP input handler recalculates character EXP");
const expClamp = run(`(() => {
  const result = { innerHTML: "" };
  const fromEl = { value: "100" }; const toEl = { value: "61" };
  const wrap = { querySelector: (sel) => sel === "[data-k78-exp-result]" ? result : (sel === '[data-k78-exp-input="from"]' ? fromEl : (sel === '[data-k78-exp-input="to"]' ? toEl : null)) };
  const input = { closest: (sel) => sel === "[data-k78-exp-calc]" ? wrap : null };
  heroExpCalc = { from: 1, to: 80 };
  updateK78ExpCalculator(input);
  const clamped = { fromEl: fromEl.value, toEl: toEl.value, from: heroExpCalc.from, to: heroExpCalc.to, html: result.innerHTML };
  fromEl.value = "";
  updateK78ExpCalculator(input);
  return { clamped, blankHtml: result.innerHTML, stateAfterBlank: heroExpCalc.from };
})()`);
assert(expClamp.clamped.fromEl === "80" && expClamp.clamped.from === 80 && expClamp.clamped.toEl === "61", "out-of-range EXP input is clamped in both field and state");
assert(expClamp.clamped.html.includes("Target level must be higher than current level"), "clamped EXP inputs show the matching validation result");
assert(expClamp.blankHtml.includes("Enter a current level and a target level.") && expClamp.stateAfterBlank === 80, "blank EXP input shows an error instead of a stale result");
run("heroExpCalc = { from: 1, to: 80 };");
// ---- Hero comparison Level mode ----
run("heroCompare = { a: null, b: null, mode: 'base', picking: false, picked: [], level: 80 };");
const compareLevel61 = run("k84CompareStatsHtml(DB.heroDetails.heroes.RETIFF, 'level', 61)");
assert(compareLevel61.includes("Level 61 · Tier 2") && compareLevel61.includes("k84-compare-stat-value\">69<") && compareLevel61.includes("2,269") && compareLevel61.includes("no awakening"), "comparison Level mode calculates chosen-level stats without awakening");
assert(compareLevel61.includes("exact game formula not verified"), "comparison Level mode carries the local-data formula caveat");
const compareButtons = run("k84CompareModeButtonsHtml()");
assert(compareButtons.includes('data-mode="base"') && compareButtons.includes('data-mode="max"') && compareButtons.includes('data-mode="level"') && compareButtons.includes("Level</button>"), "comparison mode group offers Base, Max and Level");
assertEqual(run("k84CompareLevelValue(999)"), 80, "comparison level clamps above 80");
assertEqual(run("k84CompareLevelValue('')"), 80, "comparison level falls back to 80 on blank input");
run("heroCompare = { a: null, b: null, mode: 'base', picking: false, picked: [], level: 61 }; openHeroCompare();");
const compareModalLevel = run("__modalHtml");
assert(compareModalLevel.includes('data-mode="level"') && compareModalLevel.includes('data-k84-compare-level-wrap hidden') && compareModalLevel.includes('value="61" data-k84-compare-level-input'), "comparison modal renders the Level button and hidden level input");
assert(run("k84CompareNoteHtml()").includes("<strong>Level</strong> shows calculated Lv 1–80 stats") && run("k84CompareNoteHtml()").includes("game's exact formula is not verified"), "comparison note explains Level mode and its limit");
run("heroCompare = { a: null, b: null, mode: 'base', picking: false, picked: [], level: 80 };");

// ---- Farm finder: level presets, item mode, top listed map ----
run(`
  currentSection = "monsters"; monsterSubView = "farm";
  farmLevel = 1; farmWindowRadius = 5; farmMode = "exp"; farmMapFilter = null;
  filters.search = ""; filters.sort = "ratio"; _clearFilterCache();
`);
run("farmWindowRadius = 3;");
assertEqual(JSON.stringify(run("farmWindow(1)")), JSON.stringify({ center: 1, min: 1, max: 4, radius: 3 }), "±3 preset clamps the lower bound to 1");
run("farmWindowRadius = 10;");
assertEqual(JSON.stringify(run("farmWindow(80)")), JSON.stringify({ center: 80, min: 70, max: 90, radius: 10 }), "±10 preset gives Lv 70–90 around 80");
run("farmWindowRadius = 3; _clearFilterCache();");
assertEqual(run("currentList().length"), 11, "±3 preset changes the Lv 1 window result count");
run("farmWindowRadius = 5; _clearFilterCache();");
assertEqual(run("currentList().length"), 13, "±5 preset matches the old default Lv 1 window");
run("farmWindowRadius = 10; _clearFilterCache();");
assertEqual(run("currentList().length"), 27, "±10 preset widens the Lv 1 window");
const farmControls = run("farmControlsHtml()");
assert(farmControls.includes('data-act="farm-mode" data-mode="exp"') && farmControls.includes('data-act="farm-mode" data-mode="item"'), "farm controls render EXP and Item mode buttons");
assert(farmControls.includes('data-act="farm-window-radius" data-radius="3"') && farmControls.includes('data-act="farm-window-radius" data-radius="10"') && farmControls.includes('data-act="farm-window-radius" data-radius="10" aria-pressed="true"'), "farm controls render level window presets with pressed state");
assert(plain(farmControls).includes("Lv 1–11") && plain(farmControls).includes("±10 around Lv 1"), "farm window box follows the selected preset");
assert(plain(farmControls).includes("base EXP ÷ max HP only"), "EXP mode keeps the original ranking note");

run(`
  farmWindowRadius = 3; farmLevel = 1; farmMode = "item";
  filters.search = "Experimental Magic Belt"; filters.sort = "drop"; _clearFilterCache();
`);
const itemFarmList = run("currentList().map((r) => r.id)");
assertEqual(JSON.stringify(itemFarmList), JSON.stringify([10115]), "Item mode filters to monsters that drop the searched item");
assertEqual(run("farmBestDropRate(farmRows().find((r) => r.id === 10115), 'Experimental Magic Belt')"), 0.2, "Item mode ranks by the matching drop rate");
const itemModeSub = run('subFor("monsters", 1, [])');
assert(itemModeSub.includes("Normal monster matching “Experimental Magic Belt”") && itemModeSub.includes("ranked by best drop rate"), "farm subtitle explains item-search ranking");
const itemControls = run("farmControlsHtml()");
assert(plain(itemControls).includes("1 monster with drops in window") && plain(itemControls).includes("monsters with recorded drops only"), "Item mode controls show drop-aware count and ranking note");
const itemControlsText = itemControls.includes('data-act="farm-mode" data-mode="item" aria-pressed="true"');
assert(itemControlsText, "Item mode button shows its active state");
const itemCard = run("farmCard(farmRows().find((r) => r.id === 10115))");
const itemCardText = plain(itemCard);
assert(itemCard.includes("k87-ratio--drop") && itemCardText.includes("0.2%") && itemCardText.includes("Best drop"), "Item mode farm card shows the matching drop rate");
assert(itemCardText.includes("Experimental Magic Belt") && itemCardText.includes("0.2%"), "Item mode drop chips show item names and rates");
assert(!itemCardText.includes("Pioneer Magic Ring"), "Item mode drop chips hide drops that do not match the search");
assert(itemCardText.includes("top listed: Startonia (4 pts)"), "farm card names the map with the most listed spawn points");

run(`
  farmLevel = 80; farmWindowRadius = 5; farmMode = "item";
  filters.search = ""; filters.sort = "drop"; _clearFilterCache();
`);
const bestDropWindow = run("currentList()");
assertEqual(bestDropWindow.length, 116, "Item mode Lv 75–85 keeps 116 ranked monsters that have drops");
assert(bestDropWindow.every((r) => Array.isArray(r.drops) && r.drops.length > 0), "Item mode keeps only monsters with recorded drops");
assert(bestDropWindow.every((r, i) => i === 0 || run("farmBestDropRate")(bestDropWindow[i - 1], "") >= run("farmBestDropRate")(r, "")), "Item mode sorts by best recorded drop rate");
assertEqual(run("farmBestDropRate(currentList()[0], '')"), 100, "Lv 75–85 item mode top row has the highest recorded drop rate (100%)");
assertEqual(bestDropWindow[0].name, "Tiger Hornet", "highest-rate ties break by drop count then name (Tiger Hornet first)");
const bestCard = run("farmCard(currentList()[0])");
assert(bestCard.includes("k87-ratio--drop") && plain(bestCard).includes("100%"), "Item mode card shows 100% best drop rate");
run(`filters.search = "no-such-drop-xyz"; _clearFilterCache();`);
assertEqual(run("currentList().length"), 0, "Item mode search with no matching drop returns no rows");
assert(plain(run("farmViewHtml([])")).includes("No ranked Normal monsters with matching drops"), "Item mode empty state explains the drop filter");

run(`
  farmLevel = 80; farmWindowRadius = 5; farmMode = "exp"; farmMapFilter = null;
  filters.search = ""; filters.sort = "ratio"; _clearFilterCache();
`);
const expRegression = run("currentList()");
assertEqual(expRegression.length, 123, "EXP mode keeps the original Lv 75–85 result count");
assertEqual(expRegression[0].id, 280127, "EXP mode keeps the original ranking top row");
assert(plain(run("farmControlsHtml()")).includes("Ranking: base EXP ÷ max HP only."), "EXP mode keeps the original note and helper behavior");

// ---- Backup / restore UI removed (backend endpoints stay) ----
assert(!INDEX_HTML.includes('id="backup-btn"') && !INDEX_HTML.includes('id="backup-panel"'), "backup UI is removed from the shell");
assert(!appSource.includes("backupPanelHtml") && !appSource.includes("importBackupFile") && !appSource.includes("backup-import-pick") && !appSource.includes("backup-import-file"), "backup panel code is removed from the frontend");
assert(!CSS.includes(".backup-panel") && !CSS.includes(".backup-chip") && !CSS.includes(".backup-download"), "backup styles are removed");

// ---- Android native bridge routes ----

const bridgeFile = fs.readFileSync(path.join(ROOT, "android/android-bridge.js"), "utf8");
const mainJavaFile = fs.readFileSync(path.join(ROOT, "android/java/com/ian/gemindex/MainActivity.java"), "utf8");
const nativeState = { sets: [], owned: [], collection_owned: [], collection_bookmarks: [], collection_hero_grow: [], changelog_seen: false };
const nativeBridge = {
  getState() { return JSON.stringify(nativeState); },
  toggleOwned(id) { nativeCalls.push(["owned", id]); return JSON.stringify(nativeState); },
  toggleCollection(list, key) {
    nativeCalls.push(["toggle", list, key]);
    if (list !== "owned" && list !== "bookmarks") return JSON.stringify({ error: "list must be 'owned' or 'bookmarks'" });
    const field = list === "owned" ? "collection_owned" : "collection_bookmarks";
    const current = nativeState[field];
    nativeState[field] = current.includes(key) ? current.filter((x) => x !== key) : current.concat([key]);
    return JSON.stringify(nativeState);
  },
  setCollectionHeroGrow(key, value) {
    nativeCalls.push(["hero-grow", key, value]);
    if (!/^(?:\d+|h:\d+):[012]$/.test(key) || value < 0) return JSON.stringify({ error: "Invalid hero growth" });
    const prefix = key + ":";
    nativeState.collection_hero_grow = nativeState.collection_hero_grow.filter((x) => !x.startsWith(prefix));
    if (value > 0) nativeState.collection_hero_grow.push(prefix + value);
    return JSON.stringify(nativeState);
  },
  resetCollection() { nativeCalls.push(["reset"]); nativeState.collection_owned = []; nativeState.collection_hero_grow = []; return JSON.stringify(nativeState); },
  setChangelogSeen() { nativeCalls.push(["changelog-seen"]); nativeState.changelog_seen = true; return JSON.stringify(nativeState); },
};
const nativeCalls = [];
const androidWindow = {
  location: { href: "https://gemindex.local/index.html", origin: "https://gemindex.local" },
  fetch: async () => new Response("{}"),
  GemAndroid: nativeBridge,
};
const bridgeSandbox = { window: androidWindow, URL, Response, Promise, JSON, console, setTimeout, clearTimeout };
vm.createContext(bridgeSandbox);
vm.runInContext(bridgeFile, bridgeSandbox, { filename: "android/android-bridge.js" });
const nativeGet = await androidWindow.fetch("https://gemindex.local/api/state");
const nativeGetBody = await nativeGet.json();
assert(nativeGetBody.collection_owned && nativeGetBody.collection_bookmarks && nativeGetBody.collection_hero_grow, "Android bridge state includes collection arrays and hero growth totals");
assert(nativeGetBody.changelog_seen === false, "Android bridge state starts with the changelog unseen");
const nativeToggle = await androidWindow.fetch("https://gemindex.local/api/state/collection/toggle", { method: "POST", body: JSON.stringify({ list: "owned", key: "h:11111:1000100100" }) });
const nativeToggleBody = await nativeToggle.json();
assert(nativeToggle.status === 200 && nativeToggleBody.collection_owned.includes("h:11111:1000100100"), "Android collection toggle persists collection progress");
await androidWindow.fetch("https://gemindex.local/api/state/collection/toggle", { method: "POST", body: JSON.stringify({ list: "bookmarks", key: "hero-group:1111" }) });
const nativeGrow = await androidWindow.fetch("https://gemindex.local/api/state/collection/hero-grow", { method: "POST", body: JSON.stringify({ key: "11111:0", value: 30 }) });
const nativeGrowBody = await nativeGrow.json();
assert(nativeGrow.status === 200 && nativeGrowBody.collection_hero_grow.includes("11111:0:30"), "Android bridge saves hero growth totals");
const nativeHeroGrow = await androidWindow.fetch("https://gemindex.local/api/state/collection/hero-grow", { method: "POST", body: JSON.stringify({ key: "h:1000100100:0", value: 20 }) });
const nativeHeroGrowBody = await nativeHeroGrow.json();
assert(nativeHeroGrow.status === 200 && nativeHeroGrowBody.collection_hero_grow.includes("h:1000100100:0:20"), "Android bridge saves per-hero growth values");
const nativeGrowBad = await androidWindow.fetch("https://gemindex.local/api/state/collection/hero-grow", { method: "POST", body: JSON.stringify({ key: "11111:3", value: 30 }) });
assert(nativeGrowBad.status === 400 && (await nativeGrowBad.json()).detail, "Android bridge rejects invalid hero growth keys");
const nativeReset = await androidWindow.fetch("https://gemindex.local/api/state/collection/reset", { method: "POST" });
const nativeResetBody = await nativeReset.json();
assert(nativeReset.status === 200 && nativeResetBody.collection_owned.length === 0 && nativeResetBody.collection_hero_grow.length === 0 && nativeResetBody.collection_bookmarks.includes("hero-group:1111"), "Android collection reset clears progress and growth totals and keeps bookmarks");
const nativeBad = await androidWindow.fetch("https://gemindex.local/api/state/collection/toggle", { method: "POST", body: JSON.stringify({ list: "bad", key: "x" }) });
assert(nativeBad.status === 400 && (await nativeBad.json()).detail, "Android collection toggle rejects invalid lists");
const nativeChangelog = await androidWindow.fetch("https://gemindex.local/api/state/changelog-seen", { method: "POST" });
const nativeChangelogBody = await nativeChangelog.json();
assert(nativeChangelog.status === 200 && nativeChangelogBody.changelog_seen === true, "Android bridge saves the changelog seen flag");
const nativeResetAfter = await androidWindow.fetch("https://gemindex.local/api/state/collection/reset", { method: "POST" });
assert((await nativeResetAfter.json()).changelog_seen === true, "Android collection reset keeps the changelog seen flag");
assert(mainJavaFile.includes("toggleCollection") && mainJavaFile.includes("setCollectionHeroGrow") && mainJavaFile.includes("resetCollection") && mainJavaFile.includes("setChangelogSeen") && mainJavaFile.includes("collection_owned") && mainJavaFile.includes("collection_bookmarks") && mainJavaFile.includes("collection_hero_grow") && mainJavaFile.includes("changelog_seen"), "Android native store implements collection toggle, hero growth, reset, changelog seen and state fields");

// ---- Tools modal opens the right view or modal ----
const toolsModal = run(`toolsModalHtml()`);
assert(toolsModal.includes('data-act="home-tool" data-tool="pet-collections"') && toolsModal.includes("<b>Pet Collection</b>") && toolsModal.includes("Pets by grade and collection tiers"), "Tools modal shows a Pet Collection button");
assertEqual(count(toolsModal, /data-act="home-tool"/g), 5, "Tools modal has five entries");
const homeToolResult = run(`
  (() => {
    const saved = { navigate, closeShellPanels, openReference };
    const out = { renders: 0 };
    closeShellPanels = function() { out.closed = true; };
    openReference = function(tab) { out.reference = tab || ""; };
    navigate = function(section, setup) {
      out.section = section; currentSection = section;
      itemSubView = "items"; monsterSubView = "monsters"; characterSubView = "characters"; heroCollectionTab = "hero"; k85EnhanceTab = "ladders";
      filters.search = ""; filters.sort = "name";
      if (typeof setup === "function") setup();
      out.toolbar = section;
      out.renders += 1;
    };
    openHomeTool("reference");
    out.refSection = out.section || "";
    openHomeTool("enhance");
    openHomeTool("farm");
    out.removedRenders = out.renders;
    openHomeTool("hero-collections");
    out.collections = [out.section, characterSubView, heroCollectionTab];
    petGradeFilter = "5";
    openHomeTool("pet-collections");
    out.petCollections = [out.section, characterSubView, heroCollectionTab, petGradeFilter];
    openHomeTool("item-collections");
    out.itemCollections = [out.section, itemSubView];
    openHomeTool("monster-collections");
    out.monsterCollections = [out.section, monsterSubView];
    openHomeTool("bogus");
    out.badRenderCount = out.renders;
    navigate = saved.navigate; closeShellPanels = saved.closeShellPanels; openReference = saved.openReference;
    currentSection = "home"; itemSubView = "items"; monsterSubView = "monsters"; characterSubView = "characters"; heroCollectionTab = "hero"; petGradeFilter = "all"; k85EnhanceTab = "ladders"; filters.sort = "name";
    return JSON.stringify(out);
  })()
`);
const homeTools = JSON.parse(homeToolResult);
assert(homeTools.closed && homeTools.reference === "", "Tools Game Reference opens the reference modal");
assertEqual(homeTools.refSection, "", "Tools reference does not navigate away");
assertEqual(homeTools.removedRenders, 0, "Removed enhancement and farm tools do nothing");
assertEqual(JSON.stringify(homeTools.collections), '["characters","collection","hero"]', "Tools Hero Collections opens the hero collection view");
assertEqual(JSON.stringify(homeTools.petCollections), '["characters","collection","pets","all"]', "Tools Pet Collection opens the pet tab and clears the grade filter");
assertEqual(JSON.stringify(homeTools.itemCollections), '["items","collection"]', "Tools Item Collections opens the item collection view");
assertEqual(JSON.stringify(homeTools.monsterCollections), '["monsters","collection"]', "Tools Monster Collections opens the monster collection view");
assertEqual(homeTools.toolbar, "monsters", "Tools collections rebuild the toolbar for the target section");
assertEqual(homeTools.renders, 4, "The four collection tools render once each; unknown tools do nothing");

// ---- Titles follow the active Pet Collection tab through real navigation and render ----
run(`render = __realRenderForTitles; openHomeTool("pet-collections");`);
assertEqual(elements["section-title"].textContent, "Pet Collection", "Tools Pet Collection updates the page heading");
assertEqual(sandbox.document.title, "Pet Collection · GEM Index by BanhPi", "Tools Pet Collection updates the window title");
assertEqual(elements["search"].placeholder, "Search pets, bonuses or sources...", "Tools Pet Collection sets the pet search placeholder");
clickAct("coll-hero-tab", { "data-tab": "hero" });
assertEqual(elements["section-title"].textContent, "Hero Collections", "Hero Collection tab restores the Hero Collections heading");
assertEqual(sandbox.document.title, "GEM Index by BanhPi", "Hero Collection tab restores the window title");
clickAct("coll-hero-tab", { "data-tab": "pets" });
assertEqual(elements["section-title"].textContent, "Pet Collection", "Pet Collection tab sets the Pet Collection heading");
assertEqual(sandbox.document.title, "Pet Collection · GEM Index by BanhPi", "Pet Collection tab sets the Pet Collection window title");

console.log("\nPriority features UI tests: " + passed + " passed, " + failed + " failed");
process.exit(failed > 0 ? 1 : 0);
})().catch((err) => {
  console.error(err && err.stack ? err.stack : err);
  process.exit(1);
});
