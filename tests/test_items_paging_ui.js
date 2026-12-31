// Behavior tests for Items quick category chips and list paging.
// Run: node tests/test_items_paging_ui.js
"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ROOT = path.join(__dirname, "..");
const APP_JS = path.join(ROOT, "static", "js", "app.js");

const sandbox = {
  console,
  performance: { now: () => 0 },
  setTimeout() { return 0; },
  clearTimeout() {},
  window: {},
  document: {
    addEventListener() {},
    getElementById() { return null; },
    querySelector() { return null; },
    querySelectorAll() { return []; },
    createElement() { return { textContent: "", style: {}, setAttribute() {}, appendChild() {} }; },
    head: { appendChild() {} },
    body: { style: {}, appendChild() {} },
    activeElement: null,
  },
  localStorage: { getItem() { return null; }, setItem() {}, removeItem() {} },
};
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(APP_JS, "utf8"), sandbox, { filename: "static/js/app.js" });

function run(code) { return vm.runInContext(code, sandbox); }
function plain(html) {
  return String(html).replace(/<[^>]*>/g, " ").replace(/&amp;/g, "&").replace(/&#39;/g, "'").replace(/\s+/g, " ");
}
function count(html, needle) { return String(html).split(needle).length - 1; }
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
  var __fakeItems = Array.from({ length: 130 }, (_, i) => ({
    id: 900000 + i, name: "Test Item " + (i + 1), type: "Etc", category: "Material",
    rarity: "Normal", drops_from: [],
  }));
  currentSection = "items";
  itemSubView = "items";
  filters.f1 = "";
  filters.f2 = "";
  itemPageSig = "";
  itemPageLimit = ITEM_PAGE_SIZE;
`);

// ---- Empty result keeps the quick chips visible ----
const emptyHtml = run("itemsListHtml([])");
assert(emptyHtml.includes('class="item-cat-chips"'), "Items empty state keeps the quick chip group");
assertEqual(count(emptyHtml, 'data-act="item-cat"'), 6, "Items empty state renders all six quick chips");
assert(plain(emptyHtml).includes("No results match your filters."), "Items empty state shows the empty message");
assertEqual(count(emptyHtml, 'data-act="item"'), 0, "Items empty state renders no item rows");
const allChip = run("itemQuickChipsHtml()");
assert(allChip.includes('class="item-cat-chip active" data-act="item-cat" data-f1="" data-f2="" aria-pressed="true">All</button>'), "All chip stays active in the empty state");

// ---- First page ----
const page1 = run("itemsListHtml(__fakeItems)");
assertEqual(count(page1, 'data-act="item"'), 120, "Items list renders 120 rows on the first page");
assert(plain(page1).includes("Showing 120 of 130 items"), "first page reports the shown and total count");
assert(page1.includes('data-act="items-show-more"') && plain(page1).includes("Show more items (10 remaining)"), "first page offers Show more with the remaining count");
assert(page1.includes('class="item-cat-chips"'), "paged list keeps the quick chips above the rows");

// ---- Filter signature resets paging ----
run("itemPageLimit = 240; filters.f1 = 'Equipment'; filters.f2 = 'Weapon';");
const filteredPage = run("itemsListHtml(__fakeItems)");
assertEqual(run("itemPageLimit"), 120, "changing filters resets the Items page limit");
assertEqual(count(filteredPage, 'data-act="item"'), 120, "filter change renders the first page again");
const weaponChip = run("itemQuickChipsHtml()");
assert(weaponChip.includes('class="item-cat-chip active" data-act="item-cat" data-f1="Equipment" data-f2="Weapon" aria-pressed="true">Weapons</button>'), "Weapons chip becomes active after the filter change");
assert(!weaponChip.includes('class="item-cat-chip active" data-act="item-cat" data-f1="" data-f2=""'), "All chip is not active when a category filter is set");

// ---- Chip click handler updates filters and selects ----
run(`
  filters.f1 = "";
  filters.f2 = "";
  itemPageLimit = 240;
  var __renderCount = 0;
  render = function() { __renderCount++; };
  closeHeroCompareLists = function() {};
  var __f1El = { value: "stale" }, __f2El = { value: "stale" };
  document.getElementById = (id) => id === "f1" ? __f1El : (id === "f2" ? __f2El : null);
  var __chipAttrs = { "data-act": "item-cat", "data-f1": "Etc", "data-f2": "Material" };
  var __chip = { getAttribute: (k) => __chipAttrs[k] !== undefined ? __chipAttrs[k] : null };
  onClickDelegate({ target: { closest: (sel) => sel === "[data-act]" ? __chip : null } });
`);
assertEqual(run("filters.f1"), "Etc", "Materials chip click sets the type filter");
assertEqual(run("filters.f2"), "Material", "Materials chip click sets the category filter");
assertEqual(run("__f1El.value"), "Etc", "Materials chip click keeps the type select in sync");
assertEqual(run("__f2El.value"), "Material", "Materials chip click keeps the category select in sync");
assertEqual(run("__renderCount"), 1, "Materials chip click re-renders the list");
assert(run("itemQuickChipsHtml()").includes('data-f1="Etc" data-f2="Material" aria-pressed="true">Materials</button>'), "Materials chip is active after the click");
const afterChipPage = run("itemsListHtml(__fakeItems)");
assertEqual(run("itemPageLimit"), 120, "next render after a chip click resets paging to the first page");
assertEqual(count(afterChipPage, 'data-act="item"'), 120, "chip click shows the first page of the filtered list");

// ---- Show more handler advances the page and keeps focus ----
run(`
  filters.f1 = "";
  filters.f2 = "";
  itemPageSig = "";
  itemPageLimit = ITEM_PAGE_SIZE;
  itemsListHtml(__fakeItems);
  var __renderCount = 0;
  var __moreFocus = 0;
  render = function() { __renderCount++; itemsListHtml(__fakeItems); };
  closeHeroCompareLists = function() {};
  var __moreBtn = { focus() { __moreFocus++; } };
  document.querySelector = (sel) => sel === '#grid [data-act="items-show-more"]' ? __moreBtn : null;
  var __moreAct = { getAttribute: (k) => k === "data-act" ? "items-show-more" : null };
  onClickDelegate({ target: { closest: (sel) => sel === "[data-act]" ? __moreAct : null } });
`);
assertEqual(run("itemPageLimit"), 240, "Show more adds one page to the limit");
assertEqual(run("__renderCount"), 1, "Show more re-renders the list");
assertEqual(run("__moreFocus"), 1, "Show more moves focus to the new Show more button");
const page2 = run("itemsListHtml(__fakeItems)");
assertEqual(count(page2, 'data-act="item"'), 130, "second page shows all remaining rows");
assert(!page2.includes('data-act="items-show-more"'), "no Show more button when every row is shown");

// ---- Last-page Show more falls back to the section heading ----
run(`
  itemPageSig = "";
  itemPageLimit = 120;
  var __headingFocus = 0;
  var __heading = { attrs: {}, setAttribute(k, v) { this.attrs[k] = v; }, hasAttribute(k) { return k in this.attrs; }, focus() { __headingFocus++; } };
  document.querySelector = () => null;
  document.getElementById = (id) => id === "section-title" ? __heading : null;
  closeHeroCompareLists = function() {};
  var __lastAct = { getAttribute: (k) => k === "data-act" ? "items-show-more" : null };
  onClickDelegate({ target: { closest: (sel) => sel === "[data-act]" ? __lastAct : null } });
`);
assertEqual(run("__headingFocus"), 1, "Show more with no further page moves focus to the section heading");

// ---- Source wiring checks ----
const appSource = fs.readFileSync(APP_JS, "utf8");
assert(appSource.includes('grid.innerHTML = itemsListHtml([]);'), "Items empty render branch keeps the chip row helper");
assert(appSource.includes("grid.innerHTML = itemsListHtml(list);"), "Items list render branch uses the paging helper");
assert(!appSource.includes("_k74BootPatch"), "dead K74 boot scaffold stays out of app.js");
const searchSource = fs.readFileSync(path.join(ROOT, "static", "js", "search.js"), "utf8");
assert(!searchSource.includes("_k74BootPatch") && !searchSource.includes("_origBoot") && !searchSource.includes("_origNavigate"), "dead K74 boot and navigate scaffold is removed from search.js");
assert(searchSource.includes("openGlobalSearchResult(type, id, renderedQuery)"), "overlay result clicks record the rendered query");
assert(searchSource.includes("openTopSearchResult(type, id, query)"), "top-bar suggestion clicks record the suggestion query");

if (failed) {
  console.error(`${failed} failed, ${passed} passed`);
  process.exit(1);
}
console.log(`${passed} Items paging and chip checks passed`);
