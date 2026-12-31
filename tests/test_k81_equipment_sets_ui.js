// Behavior tests for the K81 equipment sets UI helpers in static/js/app.js.
// Run: node tests/test_k81_equipment_sets_ui.js

"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ROOT = path.join(__dirname, "..");
const APP_JS = path.join(ROOT, "static", "js", "app.js");
const SEARCH_JS = path.join(ROOT, "static", "js", "search.js");
const WEB_JSON = path.join(
  ROOT, "data", "research", "k81_equipment_sets_pipeline", "web", "k81_equipment_sets_web.json"
);
const payload = JSON.parse(fs.readFileSync(WEB_JSON, "utf8"));

const elements = {
  "favorites-panel": { hidden: true, innerHTML: "" },
  "top-owned": { hidden: true, setAttribute() {}, getAttribute() { return null; }, focus() { sandbox.__favFocusCount = (sandbox.__favFocusCount || 0) + 1; } },
  "top-owned-count": { textContent: "0" },
  "grid": { innerHTML: "", querySelectorAll() { return []; } },
  "modal": { hidden: true, setAttribute() {}, removeAttribute() {}, querySelectorAll() { return []; } },
  "modal-panel": { innerHTML: "", className: "", querySelectorAll() { return []; }, querySelector() { return null; } },
  "toast": { hidden: true, textContent: "", className: "" },
};

const sandbox = {
  console,
  performance: { now: () => 0 },
  setTimeout,
  clearTimeout,
  window: {},
  document: {
    addEventListener() {},
    getElementById(id) { return elements[id] || null; },
    querySelector(sel) { return sel && sel[0] === "#" ? (elements[sel.slice(1)] || null) : null; },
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
vm.runInContext(fs.readFileSync(SEARCH_JS, "utf8"), sandbox, {
  filename: "static/js/search.js",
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
assert(run('gameSetBadge(4010170006)').includes("r-Epic"), "item set badge carries the set grade color class");
assertEqual(run("gameSetBadge(999999)"), "", "non-set item has no game-set badge");
assertEqual(run("gameSetRarity(gameSetById(40025))"), "Epic", "Dead Set grade is Epic");
assertEqual(run("gameSetRarityKey(gameSetById(40039))"), "Elder", "Chronoveil Sword uses Elder grade key");

// ---- Equipment set wishlist helpers ----
const storedDead = run("gameSetWishlistStoredId(40025)");
assert(storedDead > 4071111014, "set wishlist key is above the item ID range");
assertEqual(run("gameSetWishlistSetIndex(" + storedDead + ")"), 40025, "set wishlist key maps back to the set index");
assertEqual(run("gameSetWishlistStoredId(0)"), null, "set wishlist key rejects zero");
assertEqual(run("gameSetWishlistStoredId(-1)"), null, "set wishlist key rejects negative values");
assertEqual(run("gameSetWishlistSetIndex(4010170006)"), null, "item IDs are not set wishlist keys");
assertEqual(run("gameSetIsWishlisted(gameSetById(40025))"), false, "Dead Set is not wishlisted at first");

// ---- Set grade data and histogram ----
const gradeCounts = {};
for (const s of payload.sets) {
  assert(typeof s.rarity === "string" && s.rarity.length > 0, "set " + s.set_index + " has a rarity label");
  assert(Number.isInteger(s.grade_value) && s.grade_value >= 1, "set " + s.set_index + " has a grade value");
  gradeCounts[s.rarity] = (gradeCounts[s.rarity] || 0) + 1;
  for (const p of s.pieces) {
    assertEqual(p.rarity, s.rarity, "set " + s.set_index + " piece grade matches set grade");
    assertEqual(p.grade_value, s.grade_value, "set " + s.set_index + " piece grade value matches set");
  }
}
for (const [grade, count] of Object.entries({ Normal: 1, Magic: 3, Rare: 10, Epic: 9, Legendary: 1, Mythic: 3, Elder: 1 })) {
  assertEqual(gradeCounts[grade], count, "set grade count for " + grade);
}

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
run('filters.search = "mythic";');
assertEqual(run("currentList().length"), 3, "search 'mythic' returns the three Mythic sets");
reset();
run('filters.f3 = "Epic"; _clearFilterCache();');
const epicSets = ids(run("currentList()"));
assertEqual(epicSets.length, 9, "grade filter Epic returns 9 sets");
assert(epicSets.includes(40025) && !epicSets.includes(40026), "Epic grade filter groups Dead Set and excludes Immortal Set");
assert(ids(run("currentList()")).every((id) => run('gameSetRarity(gameSetById(' + id + '))') === "Epic"), "Epic grade filter only returns Epic sets");
reset();
run('filters.f3 = "Elder"; _clearFilterCache();');
equalJson(ids(run("currentList()")), [40039], "grade filter Elder returns Chronoveil Sword only");
reset();
run('filters.f3 = "Normal"; _clearFilterCache();');
equalJson(ids(run("currentList()")), [40001], "grade filter Normal returns Mass-produced Set only");
reset();
run('filters.sort = "rarity"; _clearFilterCache();');
const byGrade = run("currentList().map((s) => RARITY_RANK[gameSetRarity(s)] || 0)");
assert(byGrade.every((n, i) => i === 0 || byGrade[i - 1] >= n), "grade sort is descending");
assertEqual(run("currentList()[0].set_index"), 40039, "grade sort starts with Elder set");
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
assert(cardHtml.includes("r-Epic"), "Dead Set card carries the Epic grade class");
assert(cardHtml.includes("gset-grade-badge") && cardHtml.includes(">Epic<"), "Dead Set card shows an Epic grade badge");
assert(!cardHtml.includes("tiers outside 2/4/6"), "Dead Set uses standard 2/4/6 tiers");
const normalCard = run("gameSetCard(gameSetById(40001))");
assert(normalCard.includes("r-Normal") && normalCard.includes(">Normal<"), "Mass-produced Set card uses Normal grade color and badge");
const elderCard = run("gameSetCard(gameSetById(40039))");
assert(elderCard.includes("r-Elder") && elderCard.includes(">Elder<"), "Chronoveil Sword card uses Elder grade color and badge");
const mythicCard = run("gameSetCard(gameSetById(40000))");
assert(mythicCard.includes("r-Mythic") && mythicCard.includes(">Mythic<"), "Light Sword card uses Mythic grade color and badge");
const wallonCard = run("gameSetCard(gameSetById(40004))");
assert(wallonCard.includes("tiers outside 2/4/6"), "Wallon Set card flags off-rule tier");
const paladinoCard = run("gameSetCard(gameSetById(40037))");
assert(paladinoCard.includes("single piece"), "single-piece set card flags single piece");
assert(paladinoCard.includes("tier above pieces"), "single-piece set card flags tier above pieces");
assert(cardHtml.includes("8 pieces"), "game set card shows piece count");
assert(cardHtml.includes("16 item rows"), "game set card shows row count");
assert(cardHtml.includes('class="gset-card-open"'), "game set card has a separate open area");
assert(cardHtml.includes('data-act="gset-own"') && cardHtml.includes('data-id="40025"'), "game set card has an add-wishlist button");
assert(cardHtml.includes("★ Add to wishlist") && cardHtml.includes('aria-pressed="false"'), "set card wishlist button starts unpressed");
run("owned.add(gameSetWishlistStoredId(40025));");
const wishedCard = run("gameSetCard(gameSetById(40025))");
assert(wishedCard.includes('data-act="gset-unown"') && !wishedCard.includes('data-act="gset-own"'), "wished set card shows remove button");
assert(wishedCard.includes("− Remove from wishlist") && wishedCard.includes('aria-pressed="true"'), "wished set card button shows pressed state");
run("owned.delete(gameSetWishlistStoredId(40025));");
assert(plain(cardHtml).includes("2 Set - PvP Damage +4%"), "game set card shows 2-set bonus");
assert(plain(cardHtml).includes("4 Set - Receiving PvP Damage Resistance +4%"), "game set card shows 4-set bonus");
assert(plain(cardHtml).includes("6 Set - Attack Power +7"), "game set card shows 6-set bonus");

const sectionHtml = run("gameSetSectionHtml(4010170006)");
assert(sectionHtml.includes("Equipment set"), "item section has Equipment set title");
assert(sectionHtml.includes('data-act="gset" data-id="40025"'), "item section links to Dead Set");
assert(sectionHtml.includes('role="button" tabindex="0"'), "item section set link is keyboard focusable");
assert(sectionHtml.includes("r-Epic") && sectionHtml.includes(">Epic<"), "item section set link carries Epic grade class and badge");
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
assert(modal.includes("gset-modal-grade") && modal.includes(">Epic<"), "game set modal shows Epic grade badge");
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
assert(modal.includes('data-act="gset-own"') && modal.includes('data-id="40025"'), "game set modal has an add-wishlist button");
assert(modal.includes("m-actions") && modal.includes("★ Add to wishlist"), "game set modal wishlist button sits in the action row");
run("owned.add(gameSetWishlistStoredId(40025)); openGameSet(40025);");
const wishedModal = run("__modalHtml");
assert(wishedModal.includes('data-act="gset-unown"') && wishedModal.includes("− Remove from wishlist"), "wished set modal shows remove button");
assert(wishedModal.includes('aria-pressed="true"'), "wished set modal button shows pressed state");
run("owned.delete(gameSetWishlistStoredId(40025));");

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

(async () => {
// ---- Set wishlist uses the existing favorites flow ----
run(`
  __lastApi = null;
  __apiCalls = [];
  __apiOwned = [];
  api = async function(url, opts) {
    __lastApi = { url: url, opts: opts || {} };
    __apiCalls.push(__lastApi);
    const match = /^\\/api\\/state\\/owned\\/(\\d+)\\/toggle$/.exec(url);
    if (match) {
      const id = Number(match[1]);
      __apiOwned = __apiOwned.includes(id) ? __apiOwned.filter((x) => x !== id) : __apiOwned.concat([id]);
      return { owned: __apiOwned.slice() };
    }
    if (url === "/api/state") return { owned: __apiOwned.slice() };
    return {};
  };
  render = function() {};
  owned.clear();
  __modalBtns = [];
`);

const setId = 40025;
const storedKey = run(`gameSetWishlistStoredId(${setId})`);
await run(`toggleGameSetWishlist(${setId})`);
assertEqual(run("__apiCalls[0].url"), `/api/state/owned/${storedKey}/toggle`, "set wishlist uses the owned toggle endpoint");
assertEqual(run("__apiCalls[0].opts.method"), "POST", "set wishlist toggle uses POST");
assertEqual(run("__apiCalls[1].url"), "/api/state", "set wishlist refreshes shared state after toggle");
assertEqual(run("__apiCalls[0].url").startsWith("/api/state/owned/"), true, "set wishlist uses the existing owned route");
assertEqual(run(`owned.has(${storedKey})`), true, "set favorite is stored in owned");
assertEqual(run(`gameSetIsWishlisted(gameSetById(${setId}))`), true, "set reports wishlisted after toggle");
assertEqual(run("document.getElementById('top-owned-count').textContent"), "1", "top favorites count includes sets");
assertEqual(run("document.getElementById('toast').textContent"), "Added to wishlist", "set wishlist shows added toast");
let favHtml = elements["favorites-panel"].innerHTML;
assert(favHtml.includes("2 favorites") === false && favHtml.includes("1 favorite"), "favorites header counts the set once");
assert(favHtml.includes("Equipment sets (1)"), "favorites panel has an equipment sets group");
assert(favHtml.includes("Dead Set") && favHtml.includes('data-act="gset" data-id="40025"'), "favorites panel lists the wishlisted set");
assert(favHtml.includes("fav-thumb--set r-Epic") && favHtml.includes("Set 40025 · Epic · 8 pieces"), "favorites set row shows grade and pieces");
assertEqual(run(`gameSetCard(gameSetById(${setId})).includes('data-act="gset-unown"')`), true, "card shows remove after wishlist add");

// Both items and sets share the Favorites panel, with separate groups.
run("byId.item.set(4010170006, { id: 4010170006, name: \"Wrath of the Dead\", type: \"Equipment\", category: \"Weapon\" }); owned.add(4010170006); __apiOwned.push(4010170006); renderFavoritesPanel();");
favHtml = elements["favorites-panel"].innerHTML;
assert(favHtml.includes("2 favorites") && favHtml.includes("Items (1)") && favHtml.includes("Equipment sets (1)"), "favorites panel groups items and equipment sets");
assert(favHtml.includes("Wrath of the Dead") && favHtml.includes('data-act="item"'), "favorites panel keeps item rows");

// Removing a set while its modal is open flips the modal button in place.
run(`
  __modalBtns = [{
    attrs: { "data-act": "gset-unown", "data-id": "40025" },
    className: "btn danger sm gset-wish-btn",
    textContent: "− Remove from wishlist",
    getAttribute(k) { return this.attrs[k] != null ? this.attrs[k] : null; },
    setAttribute(k, v) { this.attrs[k] = String(v); },
  }];
`);
elements["modal"].hidden = false;
elements["modal-panel"].querySelectorAll = () => sandbox.__modalBtns || [];
await run(`toggleGameSetWishlist(${setId})`);
assertEqual(run("__modalBtns[0].attrs['data-act']"), "gset-own", "open set modal button flips to add after removal");
assertEqual(run("__modalBtns[0].textContent"), "★ Add to wishlist", "open set modal button text updates after removal");
assertEqual(run("__modalBtns[0].attrs['aria-pressed']"), "false", "open set modal button pressed state updates after removal");
assertEqual(run("document.getElementById('toast').textContent"), "Removed from wishlist", "set wishlist shows removed toast");
assertEqual(run("document.getElementById('top-owned-count').textContent"), "1", "top favorites count keeps the remaining item after set removal");
favHtml = elements["favorites-panel"].innerHTML;
assert(!favHtml.includes("Equipment sets ("), "favorites panel hides the empty equipment sets group");
assert(favHtml.includes("Items (1)") && favHtml.includes("Wrath of the Dead"), "favorites panel keeps items after set removal");
elements["modal"].hidden = true;
elements["modal-panel"].querySelectorAll = () => [];

// Clicking a set in the Favorites panel opens the set modal and closes the panel.
run(`
  __openedGset = null;
  __openedAfterFocus = false;
  __favFocusCount = 0;
  __closedShell = 0;
  __realOpenGameSet = openGameSet;
  __realCloseShellPanels = closeShellPanels;
  openGameSet = function(id) { __openedGset = id; __openedAfterFocus = __favFocusCount > 0; };
  closeShellPanels = function() { __closedShell++; };
  __favAct = {
    getAttribute(k) { return { "data-act": "gset", "data-id": "40025" }[k] || null; },
    closest(sel) { return sel === "#favorites-panel" ? {} : null; },
  };
  onClickDelegate({ target: { closest(sel) { return sel === "[data-act]" ? __favAct : null; } } });
  openGameSet = __realOpenGameSet;
  closeShellPanels = __realCloseShellPanels;
`);
assertEqual(run("__openedGset"), "40025", "favorites panel set row opens the set modal");
assertEqual(run("__closedShell"), 1, "favorites panel set row closes the Favorites panel");
assertEqual(run("__openedAfterFocus"), true, "focus moves to the Favorites button before the modal records its return target");

run(`
  __toggledSet = null;
  __realToggleGset = toggleGameSetWishlist;
  toggleGameSetWishlist = function(id) { __toggledSet = id; };
  __ownAct = {
    getAttribute(k) { return { "data-act": "gset-own", "data-id": "40025" }[k] || null; },
    closest() { return null; },
  };
  onClickDelegate({ target: { closest(sel) { return sel === "[data-act]" ? __ownAct : null; } } });
  toggleGameSetWishlist = __realToggleGset;
`);
assertEqual(run("__toggledSet"), 40025, "set wishlist button action calls the set wishlist toggle");

// Empty Favorites panel explains both favorite types.
run("owned.clear(); __apiOwned = []; renderFavoritesPanel();");
favHtml = elements["favorites-panel"].innerHTML;
assert(favHtml.includes("0 favorites") && favHtml.includes("No favorites yet"), "empty favorites panel shows zero favorites");
assert(favHtml.includes("Open an item or equipment set"), "empty favorites panel mentions items and equipment sets");

console.log(`K81 equipment sets UI tests: ${passed} passed, ${failed} failed`);
process.exit(failed ? 1 : 0);
})();
