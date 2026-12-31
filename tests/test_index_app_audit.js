// Behavior checks for the GEM Index audit fixes in static/js/app.js.
// Loads the real app.js in a VM and hydrates it with the committed local data.
// Run: node tests/test_index_app_audit.js

"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ROOT = path.join(__dirname, "..");
const APP_JS = path.join(ROOT, "static", "js", "app.js");
const SEARCH_JS = path.join(ROOT, "static", "js", "search.js");
const GEM_JSON = path.join(ROOT, "data", "gem_loot_finder.json");
const MM_JSON = path.join(ROOT, "data", "monster_map_complete.json");
const HEROES_JSON = path.join(ROOT, "data", "research", "k78_hero_pipeline", "web", "k78_heroes_web.json");

const gem = JSON.parse(fs.readFileSync(GEM_JSON, "utf8"));
const mm = JSON.parse(fs.readFileSync(MM_JSON, "utf8"));
const heroes = JSON.parse(fs.readFileSync(HEROES_JSON, "utf8"));

const sandbox = {
  console,
  performance: { now: () => 0 },
  setTimeout: () => 0,
  clearTimeout: () => {},
  window: {},
  document: {
    activeElement: null,
    addEventListener() {},
    getElementById() { return null; },
    querySelector() { return null; },
    querySelectorAll() { return []; },
    createElement() { return { textContent: "", style: {}, setAttribute() {}, appendChild() {}, remove() {}, click() {} }; },
    head: { appendChild() {} },
    body: { style: {}, appendChild() {} },
  },
  localStorage: { getItem() { return null; }, setItem() {}, removeItem() {} },
  __gem: gem,
  __mm: mm,
  __heroes: heroes,
};
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(APP_JS, "utf8"), sandbox, { filename: "static/js/app.js" });
vm.runInContext(fs.readFileSync(SEARCH_JS, "utf8"), sandbox, { filename: "static/js/search.js" });

function run(code) {
  return vm.runInContext(code, sandbox);
}

// Hydrate the real data the same way boot() does, without DOM/fetch boot.
run(`
  DB.items = __gem.items || [];
  DB.monsters = __gem.monsters || [];
  DB.maps = __gem.maps || [];
  DB.monster_codex = __gem.monster_codex || [];
  DB.characters = __heroes.heroes || [];
  DB.heroDataMode = "k78";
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
  const flatMaps = __mm.maps || {};
  const nameCounts = {};
  Object.values(flatMaps).forEach((map) => {
    if (!map.world_key) return;
    const meta = {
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
    MAP_META[map.world_key] = meta;
    MAP_CLASSIFICATION[map.world_key] = meta;
    WORLD_MONSTER_IDS[map.world_key] = new Set(meta.monster_ids);
    const name = map.map_name_en || "";
    nameCounts[name] = (nameCounts[name] || 0) + 1;
  });
  window.__DUPLICATE_MAP_NAMES = new Set(Object.entries(nameCounts).filter(([, c]) => c > 1).map(([n]) => n));
  _buildSearchIndexes();
  buildSearchIndex();
`);

let passed = 0;
let failed = 0;
function assert(condition, msg) {
  if (condition) {
    passed++;
  } else {
    failed++;
    console.error("FAIL: " + msg);
  }
}
function assertEqual(actual, expected, msg) {
  if (actual === expected) {
    passed++;
  } else {
    failed++;
    console.error("FAIL: " + msg + " (expected " + JSON.stringify(expected) + ", got " + JSON.stringify(actual) + ")");
  }
}
function resetSection(section, subView) {
  run(`currentSection = ${JSON.stringify(section)}; itemSubView = ${JSON.stringify(subView || "items")}; resetFilters();`);
}

// ---- Partial and cross-reference section search ----
resetSection("items");
run('filters.search = "sword";');
let list = run("currentList()");
assert(list.length > 0, "partial item name search finds items");
assert(list.some((x) => (x.name || "").toLowerCase().includes("sword")), "partial item search result includes matching name");

resetSection("monsters");
run('filters.search = "Reboldoeux Quarry";');
list = run("currentList()");
assert(list.length > 0, "monster search finds monsters by map location name");
assert(list.some((m) => (m.map_locations || []).includes("Reboldoeux Quarry") || (m.verified_map_locations || []).some((loc) => loc.map_name_en === "Reboldoeux Quarry")), "monster map cross-reference matches a real location");

resetSection("maps");
run('filters.search = "Reboldoeux Quarry";');
list = run("currentList()");
assert(list.some((m) => (m.name_en || m.name) === "Reboldoeux Quarry"), "map search finds map by its own name");

const quarryWk = run('DB.maps.find((m) => (m.name_en || m.name) === "Reboldoeux Quarry").world_key');
const quarryMonsterName = run(`(() => { const meta = MAP_META[${JSON.stringify(quarryWk)}]; const id = meta && meta.monster_ids && meta.monster_ids[0]; const mon = id && byId.monster.get(id); return mon ? mon.name : null; })()`);
assert(Boolean(quarryMonsterName), "quarry has a canonical monster for reverse map search");
resetSection("maps");
run(`filters.search = ${JSON.stringify(quarryMonsterName)};`);
list = run("currentList()");
assert(list.some((m) => m.world_key === quarryWk), "map search finds maps by monster name on the map");

resetSection("characters");
run('filters.search = "Fighter";');
list = run("currentList()");
assert(list.some((g) => g.characters.some((c) => c.code === "IRAWAN")), "hero search matches job Fighter");
run('filters.search = "#028";');
list = run("currentList()");
assert(list.some((g) => g.characters.some((c) => c.code === "IRAWAN")), "hero search matches roster label #028");
run('filters.search = "Psychokinesis";');
list = run("currentList()");
assert(list.some((g) => g.characters.some((c) => c.code === "CANABEL")), "hero search matches stance name");
run('filters.search = "Eagle Ascension";');
list = run("currentList()");
assert(list.some((g) => g.characters.some((c) => c.code === "IRAWAN")), "hero search matches skill name");

// ---- Sort reset and verified-spawn filter ----
resetSection("items");
run('filters.sort = "rarity"; filters.search = "sword"; resetFilters();');
assertEqual(run("filters.sort"), "name", "resetFilters resets sort to name");
assertEqual(run("filters.search"), "", "resetFilters clears search");

resetSection("monsters");
run("filters.showZero = true; filters.verifiedSpawnsOnly = true;");
const verifiedMonsters = run("currentList()");
const expectedMonsterVerified = run(`monsterView.filter((m) => (m.verified_map_locations || []).length > 0 || ((MONSTER_MAP_LOOKUP[m.id] || {}).verified_locations || []).length > 0).length`);
assert(verifiedMonsters.length > 0, "verified-spawn monster filter returns rows");
assertEqual(verifiedMonsters.length, expectedMonsterVerified, "verified-spawn monster filter uses both verified sources");

resetSection("maps");
run("filters.verifiedSpawnsOnly = true;");
const verifiedMaps = run("currentList()");
assert(verifiedMaps.length > 14, "verified-spawn map filter includes metadata-verified maps beyond screenshot-only maps");
assert(verifiedMaps.some((m) => m.world_key === quarryWk), "verified-spawn map filter includes Reboldoeux Quarry");

// ---- Global search uses SEARCH_INDEX_K74 and does not throw ----
const globalSword = run('globalSearch("sword")');
assert(globalSword.total > 0 && globalSword.items.length > 0, "globalSearch returns item results for sword");
const firstItemId = run("DB.items[0].id");
const globalId = run(`globalSearch(${JSON.stringify(String(firstItemId))})`);
assert(globalId.items.length > 0, "globalSearch finds an item by numeric ID");
const globalHero = run('globalSearch("irawan")');
assert(globalHero.characters.length > 0, "globalSearch finds a hero by name");
assert(run('SEARCH_INDEX_K74.items.length > 0'), "global search index K74 is populated");

let closeCalled = false;
run("closeGlobalSearch = function () { globalThis.__auditClosed = true; };");
run(`onClickDelegate({
  target: {
    closest(sel) {
      if (sel === "[data-act]") return { getAttribute(name) { return name === "data-act" ? "close-global-search" : null; } };
      return null;
    }
  }
});`);
closeCalled = run("Boolean(globalThis.__auditClosed)");
assert(closeCalled, "onClickDelegate handles close-global-search");

// ---- Hero modal: role ratings and separate icon/resource gaps ----
run("openModal = function (html) { globalThis.__auditModal = html; };");
const retiffHtml = run('openK78Character(DB.characters.find((c) => c.code === "RETIFF")); globalThis.__auditModal');
assert(retiffHtml.includes("cCharacterBasicStatus"), "Retiff modal shows role ratings source");
assert(retiffHtml.includes("ATK <b>2</b>") || retiffHtml.includes("ATK <b>3</b>"), "Retiff modal shows ATK role rating");
assert(retiffHtml.includes("Support <b>1</b>"), "Retiff modal shows Support role rating");

const irawanHtml = run('openK78Character(DB.characters.find((c) => c.code === "IRAWAN")); globalThis.__auditModal');
assert(irawanHtml.includes("resource data row"), "Irawan modal reports resource data gap");
assert(irawanHtml.includes("2 of 2 resource data rows missing"), "Irawan modal shows 2 missing resource rows");
assert(!irawanHtml.includes("of 2 stance icon"), "Irawan modal does not mislabel resource gap as missing icons");

const seolhwaHtml = run('openK78Character(DB.characters.find((c) => c.code === "SEOLHWA")); globalThis.__auditModal');
assert(seolhwaHtml.includes("1 of 2 stance icon"), "Seolhwa modal reports missing local stance icon");
assert(!seolhwaHtml.includes("raw stance resource row"), "Seolhwa modal does not report a resource gap when none exists");

const stanceHtml = run("k78StanceHtml({ index: 1, name: 'Test Stance', icon_missing: true, resource_missing: true, role_ratings: { atk: 2, def: 3, range: 1, support: 1, cc: 2 } })");
assert(stanceHtml.includes("Icon missing"), "stance card flags missing icon");
assert(stanceHtml.includes("Resource data missing"), "stance card flags missing resource data");
assert(stanceHtml.includes("Role ratings from local cCharacterBasicStatus"), "stance card shows role ratings");
assert(stanceHtml.includes("CC <b>2</b>"), "stance card shows CC role rating");

// ---- Map evidence classification and canonical roster ----
const mapStatsActual = run(`(() => { const m = DB.maps.find((x) => x.world_key === ${JSON.stringify(quarryWk)}); const s = mapStats(m); return { verifiedCount: s.verifiedCount, inferredCount: s.inferredCount, metaVerified: MAP_META[m.world_key].verified_monster_ids.length, metaInferred: MAP_META[m.world_key].patch_inferred_monster_ids.length }; })()`);
assertEqual(mapStatsActual.verifiedCount, mapStatsActual.metaVerified, "mapStats verified count uses verified_monster_ids");
assertEqual(mapStatsActual.inferredCount, mapStatsActual.metaInferred, "mapStats inferred count uses patch_inferred_monster_ids");
assert(mapStatsActual.verifiedCount > 0, "Reboldoeux Quarry has verified monster IDs");

run(`
  MAP_META.__AUDIT_TEST_MAP__ = {
    world_key: "__AUDIT_TEST_MAP__",
    monster_ids: [900001, 900002, 900003],
    base_monster_ids: [900003],
    verified_monster_ids: [900001],
    patch_inferred_monster_ids: [900002],
  };
`);
assertEqual(run('getMonsterEvidenceOnMap(900001, "__AUDIT_TEST_MAP__")'), "MAP_IDENTITY_VERIFIED", "verified_monster_ids classifies as MAP_IDENTITY_VERIFIED");
assertEqual(run('getMonsterEvidenceOnMap(900002, "__AUDIT_TEST_MAP__")'), "PATCH_INFERRED", "patch_inferred_monster_ids classifies as PATCH_INFERRED");
assertEqual(run('getMonsterEvidenceOnMap(900003, "__AUDIT_TEST_MAP__")'), "UNRESOLVED", "base-only monster is not promoted to verified");
const syntheticStats = run('mapStats({ world_key: "__AUDIT_TEST_MAP__" })');
assertEqual(syntheticStats.verifiedCount, 1, "synthetic map verified count");
assertEqual(syntheticStats.inferredCount, 1, "synthetic map inferred count");

const rosterIds = run(`buildMapMonsterRoster(${JSON.stringify(quarryWk)}).map((e) => String(e.monster.id))`);
const expectedRosterIds = run(`(() => {
  const meta = MAP_META[${JSON.stringify(quarryWk)}];
  const gemMap = GEM_MAP_BY_WK.get(${JSON.stringify(quarryWk)});
  const ids = new Set([...(meta.monster_ids || []), ...(meta.verified_monster_ids || []), ...(meta.patch_inferred_monster_ids || [])].map(Number));
  for (const vm of (gemMap && gemMap.verified_monsters) || []) ids.add(Number(vm && vm.id != null ? vm.id : vm));
  return [...ids].filter((id) => byId.monster.has(id) || byId.monster.has(String(id))).map(String).sort();
})()`);
assertEqual(JSON.stringify([...rosterIds].sort()), JSON.stringify(expectedRosterIds), "map roster includes only canonical/verified IDs, with no name-only extras");
assert(run('buildMapMonsterRoster(' + JSON.stringify(quarryWk) + ').length > 0'), "map roster is not empty");

// ---- Duplicate map links are resolved by world key or blocked when ambiguous ----
assertEqual(run('mapIdByName("Land of the Dead")'), null, "duplicate map name is ambiguous");
assertEqual(run('mapIdsByName("Land of the Dead").length'), 3, "all duplicate maps are found by name");
assertEqual(run('mapIdByName("Reboldoeux Quarry") !== null'), true, "unique map name resolves");
const lostWk = "WORLD_LOSTOLDOSBATTLE_01";
const lostMapId = run(`mapIdForLocation({ map_world_key: ${JSON.stringify(lostWk)} })`);
assertEqual(run(`byId.map.get(${JSON.stringify(lostMapId)}).world_key`), lostWk, "verified location links by world key, not duplicate display name");

// ---- Section navigation resets the section scroll position ----
const fakeSectionView = { hidden: false, scrollTop: 420 };
const fakeHomeHub = { hidden: true };
const originalQuerySelector = sandbox.document.querySelector;
sandbox.document.querySelector = (sel) => (sel === "#section-view" ? fakeSectionView : sel === "#home-hub" ? fakeHomeHub : null);
run('render = function() {}; configureToolbar = function() {}; syncHeroCompareUi = function() {}; clearTopSearch = function() {}; resetFilters = function() {};');
run('navigate("items");');
assertEqual(fakeSectionView.scrollTop, 0, "navigate() resets the section scroll position when switching sections");
assertEqual(run('currentSection'), "items", "navigate() switches to the requested section");
sandbox.document.querySelector = originalQuerySelector;

console.log(`index app audit UI checks: ${passed} passed, ${failed} failed`);
process.exit(failed ? 1 : 0);
