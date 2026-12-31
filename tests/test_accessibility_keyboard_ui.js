// Keyboard accessibility tests: global search arrow-key selection and modal
// and global-search focus trapping. Run: node tests/test_accessibility_keyboard_ui.js
"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ROOT = path.join(__dirname, "..");
const APP_JS = path.join(ROOT, "static", "js", "app.js");
const SEARCH_JS = path.join(ROOT, "static", "js", "search.js");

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
vm.runInContext(fs.readFileSync(SEARCH_JS, "utf8"), sandbox, { filename: "static/js/search.js" });

function run(code) { return vm.runInContext(code, sandbox); }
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

// ---- Global search arrow-key selection helpers ----
assertEqual(run("globalSearchNextIndex(0, 3, 1)"), 1, "down moves to the next result");
assertEqual(run("globalSearchNextIndex(2, 3, 1)"), 0, "down wraps to the first result");
assertEqual(run("globalSearchNextIndex(0, 3, -1)"), 2, "up wraps to the last result");
assertEqual(run("globalSearchNextIndex(-1, 3, 1)"), 0, "down starts at the first result");
assertEqual(run("globalSearchNextIndex(-1, 3, -1)"), 2, "up starts at the last result");
assertEqual(run("globalSearchNextIndex(0, 0, 1)"), -1, "empty result list has no index");

run(`
  function __mkRow(id) {
    const on = new Set();
    return {
      id, clicked: 0, attrs: {}, scrolled: false,
      classList: {
        contains: (c) => on.has(c),
        toggle: (c, v) => { if (v) on.add(c); else on.delete(c); },
      },
      setAttribute(k, v) { this.attrs[k] = v; },
      scrollIntoView() { this.scrolled = true; },
      click() { this.clicked++; },
    };
  }
  var __rows = [__mkRow("gs-0"), __mkRow("gs-1"), __mkRow("gs-2")];
  var __container = { querySelectorAll: () => __rows };
  var __input = { attrs: {}, setAttribute(k, v) { this.attrs[k] = v; } };
  var __key = (key) => ({ key, prevented: false, preventDefault() { this.prevented = true; } });
`);

assertEqual(run('handleGlobalSearchInputKey(__key("ArrowDown"), __input, __container)'), true, "ArrowDown is handled");
assertEqual(run('__rows.map((r) => r.classList.contains("search-result-row--active")).join(",")'), "true,false,false", "first result is active after ArrowDown");
assertEqual(run("__input.attrs['aria-activedescendant']"), "gs-0", "input points to the active result");
assertEqual(run("__rows[0].attrs['aria-current']"), "true", "active row marks aria-current");
assertEqual(run("__rows[0].scrolled"), true, "active row scrolls into view");

run('handleGlobalSearchInputKey(__key("ArrowDown"), __input, __container);');
assertEqual(run('__rows.findIndex((r) => r.classList.contains("search-result-row--active"))'), 1, "second ArrowDown moves to the next result");
run('handleGlobalSearchInputKey(__key("ArrowDown"), __input, __container);');
assertEqual(run('__rows.findIndex((r) => r.classList.contains("search-result-row--active"))'), 2, "third ArrowDown moves to the last result");
run('handleGlobalSearchInputKey(__key("ArrowDown"), __input, __container);');
assertEqual(run('__rows.findIndex((r) => r.classList.contains("search-result-row--active"))'), 0, "ArrowDown wraps after the last result");
run('handleGlobalSearchInputKey(__key("ArrowUp"), __input, __container);');
assertEqual(run('__rows.findIndex((r) => r.classList.contains("search-result-row--active"))'), 2, "ArrowUp wraps to the last result");
assertEqual(run('__rows.map((r) => r.classList.contains("search-result-row--active")).join(",")'), "false,false,true", "only one result stays active");

assertEqual(run('handleGlobalSearchInputKey(__key("Enter"), __input, __container)'), true, "Enter is handled when a result is active");
assertEqual(run("__rows[2].clicked"), 1, "Enter opens the active result");
assertEqual(run("__rows[0].clicked + __rows[1].clicked"), 0, "Enter opens only the active result");
run('__rows = [];');
assertEqual(run('handleGlobalSearchInputKey(__key("ArrowDown"), __input, __container)'), false, "empty results leave keys unhandled");
assertEqual(run('handleGlobalSearchInputKey(__key("Enter"), __input, __container)'), false, "Enter without results is unhandled");

// ---- Modal focus trap ----
run(`
  function __mkFocus(name) {
    return {
      name, disabled: false, offsetParent: {},
      getAttribute() { return null; },
      focus() { document.activeElement = this; },
    };
  }
  var __close = __mkFocus("close"), __mid = __mkFocus("mid"), __last = __mkFocus("ok");
  var __panelItems = [__close, __mid, __last];
  var __panel = {
    querySelectorAll: () => __panelItems,
    contains: (el) => __panelItems.indexOf(el) >= 0,
  };
  var __modalEl = { hidden: false };
  var __gsOverlay = null;
  document.querySelector = (sel) => sel === "#modal" ? __modalEl : (sel === "#modal-panel" ? __panel : null);
  document.getElementById = (id) => id === "global-search-overlay" ? __gsOverlay : (id === "modal" ? __modalEl : (id === "modal-panel" ? __panel : null));
  var __tab = (shift) => ({ key: "Tab", shiftKey: !!shift, prevented: false, preventDefault() { this.prevented = true; } });
`);
run("document.activeElement = __last; var __t1 = __tab(false); onKeydownDelegate(__t1);");
assertEqual(run("document.activeElement.name"), "close", "Tab from the last modal control wraps to the first");
assertEqual(run("__t1.prevented"), true, "wrapping Tab calls preventDefault");
run("document.activeElement = __close; var __t2 = __tab(true); onKeydownDelegate(__t2);");
assertEqual(run("document.activeElement.name"), "ok", "Shift+Tab from the first modal control wraps to the last");
assertEqual(run("__t2.prevented"), true, "wrapping Shift+Tab calls preventDefault");
run("document.activeElement = __mid; var __t3 = __tab(false); onKeydownDelegate(__t3);");
assertEqual(run("document.activeElement.name"), "mid", "Tab inside the modal keeps normal order");
assertEqual(run("__t3.prevented"), false, "Tab inside the modal is not prevented");
run("document.activeElement = document.body; var __t3b = __tab(false); onKeydownDelegate(__t3b);");
assertEqual(run("document.activeElement.name"), "close", "Tab from outside the modal moves focus inside the modal");

// ---- Global search overlay focus trap ----
run(`
  var __gsInput = __mkFocus("gs-input"), __gsClose = __mkFocus("gs-close"), __gsRow = __mkFocus("gs-row");
  var __gsItems = [__gsInput, __gsClose, __gsRow];
  var __gsPanel = { querySelectorAll: () => __gsItems, contains: (el) => __gsItems.indexOf(el) >= 0 };
  __gsOverlay = { querySelector: (sel) => sel === ".global-search-panel" ? __gsPanel : null };
  document.activeElement = __gsRow;
  var __t4 = __tab(false); onKeydownDelegate(__t4);
`);
assertEqual(run("document.activeElement.name"), "gs-input", "Tab from the last search result wraps to the search input");
assertEqual(run("__t4.prevented"), true, "global search Tab wrap calls preventDefault");
run("document.activeElement = __gsInput; var __t5 = __tab(true); onKeydownDelegate(__t5);");
assertEqual(run("document.activeElement.name"), "gs-row", "Shift+Tab from the search input wraps to the last result");
run("document.activeElement = __gsClose; var __t6 = __tab(false); onKeydownDelegate(__t6);");
assertEqual(run("document.activeElement.name"), "gs-close", "Tab inside global search keeps normal order");
assertEqual(run("__t6.prevented"), false, "Tab inside global search is not prevented");

// ---- Recent searches (in-memory session list) ----
run('rememberRecentSearch("sword"); rememberRecentSearch("ring"); rememberRecentSearch("SWORD");');
assertEqual(run('recentSearchQueries.join(",")'), "SWORD,ring", "recent searches dedupe case-insensitively and keep the newest first");
run('rememberRecentSearch("a"); rememberRecentSearch("b"); rememberRecentSearch("c"); rememberRecentSearch("d");');
assertEqual(run('recentSearchQueries.length'), 5, "recent searches keep at most five entries");
const recentHtml = run("recentSearchHtml()");
assert(recentHtml.includes('class="search-recent-chip" data-query="d"') && recentHtml.includes("Recent searches"), "recent search chips render as buttons");
assert(!recentHtml.includes('data-act="recent-search"'), "recent search chips do not carry a dead action attribute");
run('rememberRecentSearch("   ");');
assertEqual(run('recentSearchQueries[0]'), "d", "blank recent searches are ignored");
run('recentSearchQueries = [];');
assertEqual(run("recentSearchHtml()"), "", "no recent searches renders no block");
assert(!fs.readFileSync(SEARCH_JS, "utf8").includes("localStorage.setItem"), "recent searches stay in memory only");

// ---- Recent searches: real open and chip-click flows ----
run(`
  var __recentOpened = null, __recentClosed = 0;
  var __fakeInput = { value: "sword extra", focused: false, focus() { this.focused = true; } };
  var __rowAttrs = { "data-gs-type": "items", "data-gs-id": "101" };
  var __rowClick = null;
  var __fakeRow = {
    getAttribute(k) { return __rowAttrs[k] || null; },
    addEventListener(type, fn) { if (type === "click") __rowClick = fn; },
  };
  var __fakeResults = { innerHTML: "", querySelectorAll(sel) { return sel === ".search-result-row" ? [__fakeRow] : []; } };
  document.getElementById = (id) => id === "global-search-results" ? __fakeResults : (id === "global-search-input" ? __fakeInput : null);
  globalSearch = () => ({ total: 1, items: [{ id: 101, ref: { name: "Test Sword" } }], monsters: [], characters: [], maps: [] });
  openItem = (id) => { __recentOpened = ["item", id]; };
  closeGlobalSearch = () => { __recentClosed++; };
  recentSearchQueries = [];
  renderGlobalSearchResults("sword");
  __fakeInput.value = "sword extra";
  __rowClick();
`);
assertEqual(run('recentSearchQueries.join(",")'), "sword", "opening an overlay result records the rendered query, not later edits");
assertEqual(run("JSON.stringify(__recentOpened)"), '["item",101]', "opening an overlay result opens the selected item");
assertEqual(run("__recentClosed"), 1, "opening an overlay result closes global search");

run(`
  var __topOpened = null;
  openMap = (id) => { __topOpened = ["map", id]; };
  recentSearchQueries = [];
  openTopSearchResult("maps", "map::WORLD_STARTONIABATTLE_01", "katovic");
`);
assertEqual(run('recentSearchQueries.join(",")'), "katovic", "opening a top-bar suggestion records the suggestion query");
assertEqual(run("JSON.stringify(__topOpened)"), '["map","map::WORLD_STARTONIABATTLE_01"]', "opening a top-bar suggestion opens the selected map");

run(`
  var __chipAttrs = { "data-query": "sword" };
  var __chipClick = null;
  var __fakeChip = { getAttribute(k) { return __chipAttrs[k] || null; }, addEventListener(type, fn) { if (type === "click") __chipClick = fn; } };
  var __fakeResults2 = { innerHTML: "", querySelectorAll(sel) { return sel === ".search-recent-chip" ? [__fakeChip] : []; } };
  var __chipInput = { value: "", focused: false, focus() { this.focused = true; } };
  document.getElementById = (id) => id === "global-search-results" ? __fakeResults2 : (id === "global-search-input" ? __chipInput : null);
  recentSearchQueries = ["sword"];
  renderGlobalSearchResults("");
`);
assert(run("__fakeResults2.innerHTML.includes('Recent searches')"), "empty global search shows recent searches");
assert(run("__chipInput.value") === "", "recent chip does not prefill the input before click");
run("__chipClick();");
assertEqual(run("__chipInput.value"), "sword", "clicking a recent chip puts its query in the search input");
assertEqual(run("__chipInput.focused"), true, "clicking a recent chip focuses the search input");
assertEqual(run("recentSearchQueries[0]"), "sword", "clicking a recent chip keeps it as the newest query");
assert(run("__fakeResults2.innerHTML.includes('Test Sword')"), "clicking a recent chip runs the search again");
run("recentSearchQueries = [];");

// ---- Shell panels close together (Favorites + top suggestions) ----
run(`
  var __favPanel = { hidden: false };
  var __favBtn = { attrs: {}, setAttribute(k, v) { this.attrs[k] = v; } };
  var __topBox = { hidden: false, innerHTML: "rows" };
  document.getElementById = (id) => ({
    "favorites-panel": __favPanel,
    "top-owned": __favBtn, "top-search-results": __topBox,
  }[id] || null);
  closeShellPanels();
`);
assertEqual(run("__favPanel.hidden"), true, "closing shell panels hides the Favorites panel");
assertEqual(run("__favBtn.attrs['aria-expanded']"), "false", "closing shell panels resets the Favorites button state");
assertEqual(run("__topBox.hidden"), true, "closing shell panels hides top-bar suggestions");

console.log("\nKeyboard accessibility UI tests: " + passed + " passed, " + failed + " failed");
process.exit(failed > 0 ? 1 : 0);
