// Behavior tests for the K78 crafting UI helpers in static/js/app.js.
// Run: node tests/test_k78_crafting_ui.js

"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ROOT = path.join(__dirname, "..");
const APP_JS = path.join(ROOT, "static", "js", "app.js");
const WEB_JSON = path.join(
  ROOT, "data", "research", "k78_crafting_pipeline", "web", "k78_crafting_web.json"
);
const payload = JSON.parse(fs.readFileSync(WEB_JSON, "utf8"));
const items = payload.items;
const recipes = payload.recipes;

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
  run('filters.search = ""; filters.f1 = ""; filters.f2 = ""; filters.f3 = ""; filters.sort = "name"; resetFilters();');
}
function ids(list) {
  return list.map((r) => r.craft_index);
}
function itemName(id) {
  const it = items[String(id)];
  return it && it.name ? it.name : `Unnamed item (ID ${id})`;
}
function hasName(r, needle) {
  const all = [
    ...(r.outputs || []).map((o) => itemName(o.item_id)),
    ...(r.materials || []).flatMap((m) => (m.item_ids || []).map(itemName)),
  ];
  return all.some((n) => n.toLowerCase().includes(needle));
}
function hasUnbound(r) {
  const all = [
    ...(r.outputs || []).map((o) => items[String(o.item_id)]),
    ...(r.materials || []).flatMap((m) => (m.item_ids || []).map((id) => items[String(id)])),
  ];
  return all.some((it) => it && it.bound_type !== "BOUND");
}
const RESULT_ORDER = { SUCCESS: 0, GREAT: 1, FAIL: 2 };
function primaryName(r) {
  const outs = [...(r.outputs || [])].sort(
    (a, b) => RESULT_ORDER[a.result_type] - RESULT_ORDER[b.result_type]
  );
  return outs.length ? itemName(outs[0].item_id) : `Craft #${r.craft_index}`;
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

run('DB.crafting = __payload; currentSection = "items"; itemSubView = "crafting";');

// ---- Loaded counts and variant labels ----
assertEqual(run("DB.crafting.recipes.length"), 154, "154 recipes loaded");
assertEqual(run("Object.keys(DB.crafting.items).length"), 366, "366 craft items loaded");
assertEqual(run("craftVariant(4010110006).label"), "Bound", "success output is Bound");
assertEqual(run("craftVariant(4010115006).label"), "Unbound", "great output is Unbound");
assertEqual(run("craftVariant(4010115006).slug"), "unbound", "unbound slug");
assertEqual(run("craftVariant(4070115004).label"), "Unbound", "alternate Talt is Unbound");
assertEqual(run("craftVariant(4022310001).label"), "Bound", "bound pair item_01 is Bound");
assertEqual(run("craftVariant(4022315001).label"), "Bound", "bound pair item_02 is Bound");
assert(
  run("craftVariantBadge(4010110006)").includes("craft-variant--bound"),
  "Bound badge uses bound class"
);
assert(
  run("craftVariantBadge(4010110006)").includes("bound_type BOUND"),
  "variant badge tooltip shows bound_type"
);
assert(
  run("craftVariantBadge(4070115004)").includes("auction_on true"),
  "variant badge tooltip shows auction_on"
);

// ---- Search ----
reset();
assertEqual(run("currentList().length"), 154, "default crafting list has 154 recipes");

run('filters.search = "4020756001";');
const unnamedExpected = recipes
  .filter((r) => (r.outputs || []).some((o) => o.item_id === 4020756001))
  .map((r) => r.craft_index);
assertEqual(unnamedExpected.length, 1, "one recipe outputs unnamed item 4020756001");
assertEqual(
  JSON.stringify(ids(run("currentList()"))),
  JSON.stringify(unnamedExpected),
  "search by unnamed item ID returns its recipe"
);

reset();
run('filters.search = "talt";');
const taltExpected = recipes.filter((r) => hasName(r, "talt")).map((r) => r.craft_index);
assertEqual(taltExpected.length, 19, "19 recipes mention a Talt variant");
assertEqual(
  JSON.stringify(ids(run("currentList()")).sort()),
  JSON.stringify(taltExpected.sort()),
  "search 'talt' matches Talt material names"
);

reset();
run('filters.search = "unbound";');
const unboundExpected = recipes.filter(hasUnbound).map((r) => r.craft_index);
assert(unboundExpected.length > 100, "most recipes have an unbound output or material");
assertEqual(
  JSON.stringify(ids(run("currentList()")).sort()),
  JSON.stringify(unboundExpected.sort()),
  "search 'unbound' matches variant labels"
);

// ---- Filters ----
reset();
run('filters.f1 = "DEFENSE";');
let list = run("currentList()");
assertEqual(list.length, 48, "DEFENSE filter returns 48 recipes");
assert(list.every((r) => r.main_type === "DEFENSE"), "DEFENSE filter keeps main_type");

reset();
run('filters.f1 = "GUILD";');
list = run("currentList()");
assertEqual(list.length, 2, "GUILD filter returns 2 recipes");
assert(list.every((r) => r.category === "GUILD"), "GUILD filter keeps category");

reset();
run('filters.f2 = "MATERIAL";');
list = run("currentList()");
assertEqual(list.length, 25, "MATERIAL subtype filter returns 25 recipes");
assert(list.every((r) => r.sub_type === "MATERIAL"), "subtype filter keeps sub_type");

reset();
run('filters.search = "talt"; filters.f1 = "ETC"; filters.f2 = "MATERIAL";');
list = run("currentList()");
const combinedExpected = recipes
  .filter((r) => hasName(r, "talt") && r.main_type === "ETC" && r.sub_type === "MATERIAL")
  .map((r) => r.craft_index);
assert(combinedExpected.length > 0, "combined filter has matches");
assertEqual(
  JSON.stringify(ids(list).sort()),
  JSON.stringify(combinedExpected.sort()),
  "combined search/type/subtype filter matches"
);

// ---- Sort ----
reset();
const nameExpected = [...recipes]
  .sort((a, b) => primaryName(a).localeCompare(primaryName(b)) || a.craft_index - b.craft_index)
  .map((r) => r.craft_index);
assertEqual(
  JSON.stringify(ids(run("currentList()"))),
  JSON.stringify(nameExpected),
  "default name sort orders by output name"
);

reset();
run('filters.sort = "sequence";');
const seqExpected = [...recipes]
  .sort((a, b) => a.sequence - b.sequence || a.craft_index - b.craft_index)
  .map((r) => r.craft_index);
assertEqual(
  JSON.stringify(ids(run("currentList()"))),
  JSON.stringify(seqExpected),
  "sequence sort orders by sequence then craft index"
);

reset();
run('filters.sort = "cost";');
const costList = run("currentList()");
const costExpected = [...recipes]
  .sort((a, b) => (b.price_value || 0) - (a.price_value || 0))
  .map((r) => r.craft_index);
assertEqual(costList.length, 154, "cost sort keeps all recipes");
assertEqual(costList[0].price_value, 300000000, "cost sort starts at 300,000,000 VIS");
assert(
  costList.every((r, i) => i === 0 || (costList[i - 1].price_value || 0) >= (r.price_value || 0)),
  "cost sort is non-increasing"
);
assertEqual(
  new Set(ids(costList)).size,
  new Set(costExpected).size,
  "cost sort keeps each recipe once"
);

// ---- Filter reset ----
run('filters.search = "talt"; filters.f1 = "DEFENSE"; filters.f2 = "MATERIAL"; filters.sort = "cost"; resetFilters();');
assertEqual(run("filters.search"), "", "resetFilters clears search");
assertEqual(run("filters.f1"), "", "resetFilters clears f1");
assertEqual(run("filters.f2"), "", "resetFilters clears f2");
assertEqual(run("currentList().length"), 154, "list returns to 154 recipes after reset");

// ---- Card ----
reset();
const cardHtml = run("craftCard(DB.crafting.recipes.find((r) => r.craft_index === 1011001))");
assert(cardHtml.includes('data-act="craft"'), "craft card has craft action");
assert(cardHtml.includes("Practice Sword &amp; Shield"), "craft card shows output name");
assert(cardHtml.includes("Talt ×5"), "craft card shows Talt x5");
assert(cardHtml.includes("Abrasive ×2"), "craft card shows Abrasive x2");
assert(cardHtml.includes("1,000 VIS"), "craft card shows VIS cost");
assert(cardHtml.includes("Success 90%"), "craft card shows Success 90%");
assert(cardHtml.includes("Great Success 10%"), "craft card shows Great Success 10%");

// ---- Recipe modal ----
run("openModal = function (html) { globalThis.__modalHtml = html; };");
run("openCraft(1011001);");
let modalHtml = sandbox.__modalHtml || "";
assert(modalHtml.includes("Results &amp; chances (2)"), "recipe modal has 2 outcome rows");
assert(modalHtml.includes("Materials needed (2 slots)"), "recipe modal has 2 material slots");
assert(
  modalHtml.includes('craft-variant--bound" title="bound_type BOUND · auction_on false">Bound</span> <span class="craft-id">ID 4010110006'),
  "success outcome row shows Bound badge and ID"
);
assert(
  modalHtml.includes('craft-variant--unbound" title="bound_type NONE · auction_on true">Unbound</span> <span class="craft-id">ID 4010115006'),
  "great outcome row shows Unbound badge and ID"
);
assert(
  modalHtml.includes('craft-variant--bound" title="bound_type BOUND · auction_on false">Bound</span> <span class="craft-id">ID 4070110004'),
  "primary Talt material shows Bound badge"
);
assert(modalHtml.includes("or Talt (ID 4070115004) · Unbound"), "Talt alternate shows Unbound label");
assert(modalHtml.includes("or Abrasive (ID 4070115001) · Unbound"), "Abrasive alternate shows Unbound label");
assert(modalHtml.includes("Success · 90% · ×1"), "recipe modal shows Success 90% x1");
assert(modalHtml.includes("Great Success · 10% · ×1"), "recipe modal shows Great Success 10% x1");
assert(modalHtml.includes("1,000 VIS"), "recipe modal shows VIS cost");
assert(modalHtml.includes("Craft #1011001"), "recipe modal shows craft index");

run("openCraft(200000011);");
modalHtml = sandbox.__modalHtml || "";
assert(modalHtml.includes("Declare Hostility Ticket"), "guild recipe modal shows output");
assert(modalHtml.includes("Guild level 5"), "guild recipe modal shows guild level 5 requirement");
assert(modalHtml.includes("No currency cost"), "guild recipe modal shows no currency cost");

const failRecipe = recipes.find((r) => (r.outputs || []).some((o) => o.result_type === "FAIL"));
assert(Boolean(failRecipe), "a FAIL outcome recipe exists");
run(`openCraft(${failRecipe.craft_index});`);
modalHtml = sandbox.__modalHtml || "";
assert(modalHtml.includes("Failure ·"), "failure recipe modal shows Failure row");
assert(modalHtml.includes("craft-variant--"), "failure recipe outcomes show variant badges");

// ---- Item modal cross-links ----
run(`byId.item.set(4070110004, { id: 4070110004, name: "Talt", type: "Etc", category: "Material", rarity: "Normal", drops_from: [], stats: null });
byId.item.set(4010110006, { id: 4010110006, name: "Practice Sword & Shield", type: "Equipment", category: "Weapon", rarity: "Normal", drops_from: [], stats: null });`);
sandbox.__modalHtml = "";
run("openItem(4070110004);");
modalHtml = sandbox.__modalHtml || "";
assert(modalHtml.includes("Used to craft ("), "item modal has Used to craft section");
assert(modalHtml.includes("Practice Sword &amp; Shield") && modalHtml.includes(">#1011001</span>"), "Talt modal links to Practice Sword & Shield recipe");
assert(modalHtml.includes('data-act="craft" data-id="1011001"'), "Talt modal recipe row has craft action");
assert(modalHtml.includes("Crafted by (0)"), "Talt modal has no Crafted by recipes");
assert(modalHtml.includes("No crafting recipe produces this item."), "Talt modal shows no crafted-by message");

sandbox.__modalHtml = "";
run("openItem(4010110006);");
modalHtml = sandbox.__modalHtml || "";
assert(modalHtml.includes("Crafted by (1)"), "Practice Sword modal has one Crafted by recipe");
assert(modalHtml.includes("Success 90%"), "Crafted by row shows success chance");
assert(modalHtml.includes("Used to craft (0)"), "Practice Sword modal has no Used to craft recipes");
assert(modalHtml.includes("Not a material in any recipe."), "Practice Sword modal shows no used-to-craft message");

// ---- craftSearchText includes variant labels ----
assert(
  run('craftSearchText(DB.crafting.recipes.find((r) => r.craft_index === 1011001))').includes("unbound"),
  "craft search text includes unbound variant label"
);
assert(
  run('craftSearchText(DB.crafting.recipes.find((r) => r.craft_index === 1011001))').includes("bound"),
  "craft search text includes bound variant label"
);

console.log("\nResults: " + passed + " passed, " + failed + " failed");
process.exit(failed > 0 ? 1 : 0);
