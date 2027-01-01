// Behavior tests for the live cDropTable monster-drop overlay.
// Run: node tests/test_live_monster_drops_ui.js
"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ROOT = path.join(__dirname, "..");
const APP_JS = path.join(ROOT, "static", "js", "app.js");
const SEARCH_JS = path.join(ROOT, "static", "js", "search.js");
const gem = JSON.parse(fs.readFileSync(path.join(ROOT, "data", "gem_loot_finder.json"), "utf8"));
const live = JSON.parse(fs.readFileSync(path.join(ROOT, "data", "monster_live_drops.json"), "utf8"));
const mm = JSON.parse(fs.readFileSync(path.join(ROOT, "data", "monster_map_complete.json"), "utf8"));
const farmFinder = JSON.parse(fs.readFileSync(path.join(ROOT, "data", "research", "k87_farm_finder_pipeline", "web", "k87_farm_finder_web.json"), "utf8"));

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
    _listeners: {}, focus() {},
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
  __gem: gem, __live: live, __mm: mm, __farm: farmFinder,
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
  DB.farmFinder = __farm;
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
  monsterView = dedupeMonsters();
  const __legacy10426 = JSON.stringify(byId.monster.get(10426));
  const __catalogLen = DB.items.length;
`);
const legacy10426 = run(`__legacy10426`);

run(`
  Object.assign(LIVE_MONSTER_DROPS, __live);
  const __applied = applyLiveMonsterDrops();
  monsterView = dedupeMonsters();
  _buildSearchIndexes();
  buildSearchIndex();
  openModal = function(html, panelClass) { __capture(html, panelClass); };
`);

function openItem(id) {
  capturedModal = { html: "", panelClass: "" };
  run(`openItem(${Number(id)})`);
  return capturedModal.html;
}
function openMonster(id, merged) {
  capturedModal = { html: "", panelClass: "" };
  run(`openMonster(${Number(id)}, ${merged ? "true" : "false"})`);
  return capturedModal.html;
}

// ---- 1. Overlay application ----
assertEqual(run(`__applied.monsters`), 537, "overlay applies 537 app monsters");
assertEqual(run(`__applied.itemsAdded`), 28, "overlay adds the 28 missing live drop items");
assertEqual(run(`__applied.links`), 12808, "overlay rebuilds all live drop links");
assertEqual(run(`__applied.farmRows`), 338, "overlay updates the 338 Farm Finder rows that have a live pool");
assert(run(`isNativeDropSource("native_live_cDropTable") && isNativeDropSource("native_weekly_cDropTable") && isNativeDropSource("native_rion_cDropTable") && !isNativeDropSource("csv")`), "native provenance helper covers the live overlay too");
assertEqual(run(`String(byId.monster.get(10426).name_en)`), "Jacquin Grizzly", "legacy sample monster exists");
assertEqual(run(`JSON.stringify(byId.monster.get(10426))`), legacy10426, "monster without a live pool keeps its legacy record");

// ---- 2. Elite Muertos El Scout: live pool replaces the 4 old CSV drops ----
assertEqual(run(`byId.monster.get(10422).drops.length`), 17, "Elite Muertos El Scout has 17 live drops");
assertEqual(run(`byId.monster.get(10422).drop_source`), "native_live_cDropTable", "Elite Muertos El Scout uses live cDropTable provenance");
assertEqual(run(`byId.monster.get(10422).zero_loot`), false, "Elite Muertos El Scout is not zero-loot");
assertEqual(run(`byId.monster.get(10422).drop_rates["4010110011"]`), 0.15, "Light Polearm rate is 0.15%");
assertEqual(run(`byId.monster.get(10422).drop_rates["4010130005"]`), 0.015, "Pioneer's Bracelet rate is 0.015%");
assertEqual(run(`byId.monster.get(10422).drop_rates["4070130004"]`), 0.0106, "Relic Piece rate is 0.0106%");
assertEqual(run(`byId.monster.get(10422).drop_rates["4010170006"]`), 0.003, "Wrath of the Dead rate is 0.003%");
assertEqual(run(`byId.monster.get(10422).drop_rates["4070711422"]`), 100, "own Monster Piece rate is 100%");
assert(run(`[4010110011, 4010120006, 4010130005, 4070130004, 4070140005, 4021230001, 5022210004, 5022110004, 4010170006, 4010670006, 4010770006, 4010870006, 4010370006, 4010270006, 4010570006, 4010470006, 4070711422].every((id) => byId.monster.get(10422).drops.includes(id))`), "Elite Muertos El Scout lists every live drop");

// ---- 3. Monster modal ----
const scout = openMonster(10422);
const scoutText = plain(scout);
assert(scoutText.includes("Elite Muertos El Scout"), "Elite Muertos El Scout modal opens");
assert(/Loot drops \(17\)/i.test(scoutText), "Elite Muertos El Scout modal lists 17 drops");
assert(!/Loot drops \(4\)/i.test(scoutText), "Elite Muertos El Scout modal no longer lists 4 drops");
assert(scoutText.includes("Light Polearm") && scoutText.includes("Broadsword") && scoutText.includes("Pioneer's Bracelet"), "Elite Muertos El Scout modal keeps the gear drops");
assert(scoutText.includes("Relic Piece") && scoutText.includes("Expert EXP Card"), "Elite Muertos El Scout modal shows Relic Piece and Expert EXP Card");
assert(scoutText.includes("Wrath of the Dead") && scoutText.includes("Touch of the Dead"), "Elite Muertos El Scout modal shows the Dead gear set");
assert(scoutText.includes("Basic Wing 1-Time Summon Ticket") && scoutText.includes("Basic Pet 1 - Time Summon Ticket"), "Elite Muertos El Scout modal shows the summon tickets");
assert(!scoutText.includes("No drops recorded"), "Elite Muertos El Scout modal has no empty-loot note");
assert(scout.includes("prov-native"), "Elite Muertos El Scout drop rates use native cDropTable badges");
assert(scout.includes('title="Native cDropTable"'), "Elite Muertos El Scout badges carry the native title");
assert(!scout.includes("prov-csv"), "Elite Muertos El Scout drop rates no longer use CSV badges");
assert(scoutText.includes("0.15%") && scoutText.includes("0.0106%"), "Elite Muertos El Scout modal shows the live rates");

// ---- 4. Added item and reverse drop links ----
assertEqual(run(`byId.item.get(5022210004).name`), "Basic Wing 1-Time Summon Ticket", "missing wing ticket item is added");
assertEqual(run(`byId.item.get(5022210004).category`), "Wing Summon Ticket", "added wing ticket keeps its category");
assertEqual(run(`byId.item.get(5022210004).rarity`), "Normal", "added wing ticket keeps its rarity");
assert(as(run(`byId.item.get(5022210004).drops_from.find((s) => Number(s.id) === 10422)`)), "wing ticket lists Elite Muertos El Scout");
assertEqual(run(`byId.item.get(5022210004).drops_from.find((s) => Number(s.id) === 10422).rate`), 0.0061, "wing ticket source rate is 0.0061%");
assertEqual(run(`byId.item.get(5022210004).drops_from.find((s) => Number(s.id) === 10422).source_type`), "native_live_cDropTable", "wing ticket source uses live provenance");
const wrath = openItem(4010170006);
const wrathText = plain(wrath);
assert(wrathText.includes("Wrath of the Dead"), "Wrath of the Dead modal opens");
assert(wrathText.includes("Elite Muertos El Scout"), "Wrath of the Dead lists Elite Muertos El Scout");
assert(wrathText.includes("0.003%") && wrath.includes("Native cDropTable"), "Wrath of the Dead shows 0.003% with a native badge");
assertEqual(run(`byId.item.get(4010170006).drops_from.filter((s) => Number(s.id) === 10422).length`), 1, "Wrath of the Dead has one Elite Muertos El Scout source");
assertEqual(run(`byId.item.get(4010170006).drops_from.find((s) => Number(s.id) === 10422).rate`), 0.003, "Wrath of the Dead source rate is 0.003%");

// ---- 5. Native monsters get their block's live pool ----
assertEqual(run(`byId.monster.get(10001).drop_source`), "native_live_cDropTable", "native-ID Cockatrice uses the live overlay");
assertEqual(run(`byId.monster.get(10001).drops.length`), 13, "native-ID Cockatrice has 13 live drops");
assertEqual(run(`byId.monster.get(250038).drops.length`), 13, "codex Cockatrice has the same 13 live drops");
assertEqual(run(`JSON.stringify(byId.monster.get(10001).drop_rates)`), run(`JSON.stringify(byId.monster.get(250038).drop_rates)`), "Cockatrice variants share the same live rates");
assertEqual(run(`byId.monster.get(10001).live_drop_source`), "m250038", "Cockatrice records its live CSV block");
assert(run(`byId.monster.get(10001).drops.includes(4070710001)`), "Cockatrice keeps its own Monster Piece");

// ---- 6. Former zero-loot world monsters ----
assertEqual(run(`byId.monster.get(280105).drops.length`), 4, "Grassland Plain Phobitan gets its live world drops");
assertEqual(run(`byId.monster.get(280105).zero_loot`), false, "Grassland Plain Phobitan is not zero-loot");
assertEqual(run(`byId.monster.get(280105).drop_rates["101"]`), 100, "Vis rate is 100%");
assert(!run(`byId.monster.get(280105).drops.some((iid) => { const it = byId.item.get(iid); return it && it.category === "Monster Piece"; })`), "Grassland Plain Phobitan has no other monster's codex piece");
assertEqual(run(`byId.monster.get(280132).drops.length`), 4, "Eygle Chevalier Attacker gets its live world drops");

// ---- 7. Dataset invariants after the overlay ----
assert(run(`Object.keys(LIVE_MONSTER_DROPS.monsters).every((id) => byId.monster.get(Number(id)) && byId.monster.get(Number(id)).drops.length > 0 && byId.monster.get(Number(id)).drops.every((iid) => byId.item.has(iid)))`), "every overlay monster resolves and every drop item exists in the item index");
assert(run(`Object.keys(LIVE_MONSTER_DROPS.monsters).every((id) => byId.monster.get(Number(id)).drop_source === "native_live_cDropTable" && byId.monster.get(Number(id)).zero_loot === false)`), "every overlay monster has live provenance and zero_loot false");
assert(run(`Object.keys(LIVE_MONSTER_DROPS.monsters).every((id) => { const m = byId.monster.get(Number(id)); return m.drops.every((iid) => { const it = byId.item.get(iid); return Array.isArray(it.drops_from) && it.drops_from.some((s) => Number(s.id) === Number(id) && s.source_type === "native_live_cDropTable" && s.rate === m.drop_rates[String(iid)]); }); })`), "every overlay drop has a matching reverse item source and rate");
assert(run(`DB.items.every((it) => !Array.isArray(it.drops_from) || it.drops_from.every((s, i, a) => s == null || s.id == null || a.findIndex((x) => x && x.id === s.id) === i))`), "item drop source lists have no duplicate monster IDs");
assert(run(`DB.items.every((it) => !Array.isArray(it.drops_from) || !it.drops_from.some((s) => s && s.source_type === "native_live_cDropTable") || it.total_sources === it.drops_from.length)`), "live overlay item total_sources stay in sync");
assert(run(`Object.keys(LIVE_MONSTER_DROPS.monsters).every((id) => { const m = byId.monster.get(Number(id)); const names = m.drops.map((iid) => byId.item.get(iid)); return names.every((it) => it.category !== "Monster Piece" || String(it.name_en).toLowerCase() === String(m.name).toLowerCase()); })`), "no overlay monster carries another monster's codex piece");
assert(run(`monsterView.some((m) => Number(m.id) === 10422 && m.drops.length === 17)`), "monster view uses the 17 live drops");
assert(run(`DB.monsters.find((m) => Number(m.id) === 10422).drops.length === 17`), "DB monster record uses the 17 live drops");
assertEqual(run(`DB.items.filter((x) => x.source_type === "native_live_cDropTable").length`), 28, "only the missing live drop items are added to the item index");
assert(run(`DB.items.length === __catalogLen + 28`), "overlay adds 28 items to the catalog");

// ---- 8. Farm Finder rows follow the live pools ----
assertEqual(run(`DB.farmFinder.rows.filter((r) => LIVE_MONSTER_DROPS.monsters[String(r.id)]).length`), 338, "338 Farm Finder rows belong to overlaid monsters");
assert(run(`DB.farmFinder.rows.filter((r) => LIVE_MONSTER_DROPS.monsters[String(r.id)]).every((r) => r.drop_count === r.drops.length && r.drop_count === byId.monster.get(Number(r.id)).drops.length)`), "every overlaid Farm Finder row has the live drop count");
assert(run(`DB.farmFinder.rows.filter((r) => LIVE_MONSTER_DROPS.monsters[String(r.id)]).every((r) => { const m = byId.monster.get(Number(r.id)); return r.drops.every((d) => m.drops.includes(d.id) && d.rate === m.drop_rates[String(d.id)] && d.name === byId.item.get(d.id).name_en); })`), "every overlaid Farm Finder drop has the live name and rate");
assertEqual(run(`DB.farmFinder.rows.find((r) => Number(r.id) === 260033).drop_count`), 25, "Farm Finder Dandelion Pond Monkey shows 25 live drops instead of 16");
assertEqual(run(`DB.farmFinder.rows.find((r) => Number(r.id) === 10406).drop_count`), 19, "Farm Finder Muertos El Fighter shows 19 live drops instead of 4");
assert(run(`DB.farmFinder.rows.find((r) => Number(r.id) === 10406).drops.some((d) => d.id === 4010170006 && d.rate === 0.003)`), "Farm Finder Muertos El Fighter lists Wrath of the Dead at 0.003%");
assert(run(`farmSearchText(DB.farmFinder.rows.find((r) => Number(r.id) === 10406)).includes("wrath of the dead")`), "Farm Finder search finds Wrath of the Dead on Muertos El Fighter");
assert(run(`farmSearchText(DB.farmFinder.rows.find((r) => Number(r.id) === 10406)).includes("touch of the dead")`), "Farm Finder search finds Touch of the Dead on Muertos El Fighter");

function as(v) { return !!v; }

console.log(`\nLive monster drops UI tests: ${passed} passed, ${failed} failed`);
if (failed) process.exit(1);
