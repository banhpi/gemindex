// Behavior tests for the K81 equipment sets UI helpers in static/js/app.js.
// Run: node tests/test_k81_equipment_sets_ui.js

"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ROOT = path.join(__dirname, "..");
const APP_JS = path.join(ROOT, "static", "js", "app.js");
const WEB_JSON = path.join(
  ROOT, "data", "research", "k81_equipment_sets_pipeline", "web", "k81_equipment_sets_web.json"
);
const payload = JSON.parse(fs.readFileSync(WEB_JSON, "utf8"));

const sandbox = {
  console,
  performance: { now: () => 0 },
  setTimeout,
  clearTimeout,
  window: {},
  document: {
    addEventListener() {},
    getElementById() { return null; },
    querySelector() { return null; },
    querySelectorAll() { return []; },
    createElement() {
      return { textContent: "", style: {}, setAttribute() {}, appendChild() {} };
    },
    head: { appendChild() {} },
    body: { style: {}, appendChild() {} },
  },
  localStorage: { getItem() { return null; }, setItem() {}, removeItem() {} },
  __payload: payload,
};
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(APP_JS, "utf8"), sandbox, {
  filename: "static/js/app.js",
});

function run(code) {
  return vm.runInContext(code, sandbox);
}
function reset() {
  run('filters.search = ""; filters.f1 = ""; filters.f2 = ""; filters.f3 = ""; filters.sort = "name"; resetFilters(); _clearFilterCache();');
}
function ids(list) {
  return list.map((s) => s.set_index);
}
function plain(html) {
  return String(html).replace(/<[^>]*>/g, " ").replace(/\s+/g, " ");
}
function equalJson(actual, expected, msg) {
  assertEqual(JSON.stringify(actual), JSON.stringify(expected), msg);
}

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
    console.error(
      "FAIL: " + msg + " (expected " + JSON.stringify(expected) + ", got " + JSON.stringify(actual) + ")"
    );
  }
}

run('DB.gameSets = __payload; currentSection = "items"; itemSubView = "sets";');
reset();

// ---- Loaded counts and lookup helpers ----
assertEqual(run("gameSetList().length"), 28, "28 game sets loaded");
assertEqual(run("gameSetById(40025).label"), "Dead Set", "gameSetById returns Dead Set");
assertEqual(run("gameSetForItem(4010170006).set_index"), 40025, "base item maps to Dead Set");
assertEqual(run("gameSetForItem(4010175006).set_index"), 40025, "variant item maps to Dead Set");
assertEqual(run("gameSetForItem(4010270006).set_index"), 40025, "armor item maps to Dead Set");
assertEqual(run("gameSetForItem(999999)"), null, "non-set item returns null");
assert(run('gameSetBadge(4010170006)').includes("gset-badge"), "item badge uses gset-badge");
assert(run('gameSetBadge(4010170006)').includes("Dead Set"), "item badge names Dead Set");
assert(run('gameSetBadge(4010170006)').includes("(derived)"), "item badge marks derived label");
assertEqual(run("gameSetBadge(999999)"), "", "non-set item has no game-set badge");

// ---- Equipment Sets grid list ----
assertEqual(run("currentList().length"), 28, "Equipment Sets grid lists 28 game sets");
assert(run("subFor('items', 28, currentList())").includes("game equipment set"), "subFor labels game sets");
assert(ids(run("currentList()")).includes(40025), "grid includes Dead Set");

reset();
run('filters.search = "dead";');
equalJson(ids(run("currentList()")), [40025], "search 'dead' returns Dead Set");
reset();
run('filters.search = "Wrath of the Dead";');
equalJson(ids(run("currentList()")), [40025], "search member name returns Dead Set");
reset();
run('filters.search = "4010175006";');
equalJson(ids(run("currentList()")), [40025], "search paired item ID returns Dead Set");
reset();
run('filters.search = "1040035";');
equalJson(ids(run("currentList()")), [1040035], "search by set index returns Overlord Set");
reset();
run('filters.search = "pvp damage";');
const searchTextPvp = run(`
  filters.search = "pvp damage";
  currentList().map((s) => s.set_index)
`);
const expectedPvp = payload.sets
  .filter((s) => run(`gameSetSearchText(__payload.sets.find((x) => x.set_index === ${s.set_index}))`).includes("pvp damage"))
  .map((s) => s.set_index);
equalJson(
  searchTextPvp.slice().sort((a, b) => a - b),
  expectedPvp.slice().sort((a, b) => a - b),
  "search 'pvp damage' matches only matching sets"
);
assert(expectedPvp.includes(40025), "search 'pvp damage' includes Dead Set");

reset();
run('filters.sort = "pieces"; _clearFilterCache();');
const byPieces = run("currentList().map((s) => s.piece_count)");
assertEqual(byPieces[0], 8, "piece-count sort starts at 8 pieces");
assert(byPieces.every((n, i) => i === 0 || byPieces[i - 1] >= n), "piece-count sort is descending");
reset();
run('filters.sort = "index"; _clearFilterCache();');
const byIndex = ids(run("currentList()"));
assertEqual(byIndex[0], 40000, "set-index sort starts at 40000");
assertEqual(byIndex[byIndex.length - 1], 1040035, "set-index sort ends at 1040035");

// ---- Set cards and item-modal section ----
const cardHtml = run("gameSetCard(gameSetById(40025))");
assert(cardHtml.includes('data-act="gset"'), "game set card opens gset modal");
assert(cardHtml.includes("Dead Set"), "game set card shows Dead Set");
assert(cardHtml.includes('role="button"'), "game set card is keyboard focusable");
assert(cardHtml.includes('tabindex="0"'), "game set card has tabindex 0");
assert(cardHtml.includes("Derived name"), "game set card shows derived-name badge");
assert(!cardHtml.includes("tiers outside 2/4/6"), "Dead Set uses standard 2/4/6 tiers");
const wallonCard = run("gameSetCard(gameSetById(40004))");
assert(wallonCard.includes("tiers outside 2/4/6"), "Wallon Set card flags off-rule tier");
const paladinoCard = run("gameSetCard(gameSetById(40037))");
assert(paladinoCard.includes("single piece"), "single-piece set card flags single piece");
assert(paladinoCard.includes("tier above pieces"), "single-piece set card flags tier above pieces");
assert(cardHtml.includes("8 pieces"), "game set card shows piece count");
assert(cardHtml.includes("16 item rows"), "game set card shows row count");
assert(plain(cardHtml).includes("2 Set - PvP Damage +4%"), "game set card shows 2-set bonus");
assert(plain(cardHtml).includes("4 Set - Receiving PvP Damage Resistance +4%"), "game set card shows 4-set bonus");
assert(plain(cardHtml).includes("6 Set - Attack Power +7"), "game set card shows 6-set bonus");

const sectionHtml = run("gameSetSectionHtml(4010170006)");
assert(sectionHtml.includes("Equipment set"), "item section has Equipment set title");
assert(sectionHtml.includes('data-act="gset" data-id="40025"'), "item section links to Dead Set");
assert(sectionHtml.includes('role="button" tabindex="0"'), "item section set link is keyboard focusable");
assert(sectionHtml.includes("Derived name"), "item section marks derived label");
assert(plain(sectionHtml).includes("2 Set - PvP Damage +4%"), "item section shows Dead bonuses");
assertEqual(run("gameSetSectionHtml(999999)"), "", "non-set item has no equipment set section");

// ---- Game set modal ----
run('var __modalHtml = ""; openModal = function(html) { __modalHtml = html; };');
run('byId.item.set(4010170006, { id: 4010170006, name: "Wrath of the Dead" });');
run("openGameSet(40025);");
let modal = run("__modalHtml");
assert(modal.includes("Set information"), "game set modal title comes from local string");
assert(modal.includes("Dead Set"), "game set modal shows Dead Set label");
assert(modal.includes("Set 40025"), "game set modal shows set index");
assert(modal.includes("Set effect"), "game set modal shows Set effect heading");
assert(plain(modal).includes("2 Set - PvP Damage +4%"), "game set modal shows 2-set bonus");
assert(plain(modal).includes("4 Set - Receiving PvP Damage Resistance +4%"), "game set modal shows 4-set bonus");
assert(plain(modal).includes("6 Set - Attack Power +7"), "game set modal shows 6-set bonus");
for (const name of [
  "Wrath of the Dead", "Binge of the Dead", "Memory of the Dead",
  "Remains of the Dead", "Soul of the Dead", "Curse of the Dead",
  "Touch of the Dead", "Steps of the Dead",
]) {
  assert(modal.includes(name), "game set modal lists " + name);
}
assert(modal.includes("4010170006"), "game set modal lists base item ID");
assert(modal.includes("4010175006"), "game set modal lists paired variant ID");
assert(modal.includes("Name derived"), "game set modal marks label as derived");
assert(modal.includes("Derived name"), "game set modal shows derived-name badge");
assert(modal.includes('data-act="item"'), "game set modal links dataset items to item modal");
assert(modal.includes('role="button" tabindex="0"'), "game set modal member rows are keyboard focusable");

run("openGameSet(40037);");
modal = run("__modalHtml");
assert(modal.includes("Paladino Spellbook"), "single-member set uses item name");
assert(modal.includes("above unique pieces"), "unreachable tier is marked");
assert(plain(modal).includes("2 Set - Cooldown -100"), "cooldown tier uses local HUD prefix");

// ---- Personal sets and import/export are retired; item cards show game-set badges only ----
const itemHtml = run(`itemCard({
  id: 4010170006, name: "Wrath of the Dead", rarity: "Epic",
  type: "Equipment", category: "Weapon", drops_from: []
})`);
assert(itemHtml.includes("gset-badge"), "item card shows game-set badge");
assert(!itemHtml.includes("user-set-badge"), "item card has no personal-set badge");
assertEqual(run('typeof openMySets'), "undefined", "personal sets modal is removed");
assertEqual(run('typeof setCard'), "undefined", "personal set card is removed");
assertEqual(run('typeof openSetEditor'), "undefined", "personal set editor is removed");
assertEqual(run('typeof doExport'), "undefined", "export handler is removed");
assertEqual(run('typeof doImport'), "undefined", "import handler is removed");

// ---- Keyboard activation for non-native data-act controls ----
run(`
  var __kbClicks = 0;
  var __kbAct = { matches: function() { return false; }, click: function() { __kbClicks++; } };
  function __kbEvt(key, el) {
    return { key: key, target: { closest: function() { return el; } }, preventDefault: function() {} };
  }
  onKeydownDelegate(__kbEvt("Enter", __kbAct));
  onKeydownDelegate(__kbEvt(" ", __kbAct));
  onKeydownDelegate(__kbEvt("a", __kbAct));
  var __kbNative = { matches: function() { return true; }, click: function() { __kbClicks += 100; } };
  onKeydownDelegate(__kbEvt("Enter", __kbNative));
`);
assertEqual(run("__kbClicks"), 2, "keyboard delegate activates non-native data-act on Enter/Space only");

console.log(`K81 equipment sets UI tests: ${passed} passed, ${failed} failed`);
process.exit(failed ? 1 : 0);
