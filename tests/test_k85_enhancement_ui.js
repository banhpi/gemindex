// Behavior tests for the K85 enhancement UI (item enhancement section, Enhancement sub-view, artifact upgrades).
// Run: node tests/test_k85_enhancement_ui.js

"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ROOT = path.join(__dirname, "..");
const APP_JS = path.join(ROOT, "static", "js", "app.js");
const K85_JSON = path.join(ROOT, "data", "research", "k85_enhancement_pipeline", "web", "k85_enhancement_web.json");
const LOOT_JSON = path.join(ROOT, "data", "gem_loot_finder.json");
const k85Payload = JSON.parse(fs.readFileSync(K85_JSON, "utf8"));
const lootPayload = JSON.parse(fs.readFileSync(LOOT_JSON, "utf8"));

const sandbox = {
  console,
  performance: { now: () => 0 },
  setTimeout,
  clearTimeout,
  window: { scrollTo() {} },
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
  __k85Payload: k85Payload,
  __lootPayload: lootPayload,
};
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(APP_JS, "utf8"), sandbox, { filename: "static/js/app.js" });

function run(code) {
  return vm.runInContext(code, sandbox);
}
function plain(html) {
  return String(html).replace(/<[^>]*>/g, " ").replace(/&#39;/g, "'").replace(/&amp;/g, "&").replace(/&times;/g, "x").replace(/\s+/g, " ");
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
    console.error("FAIL: " + msg + " (expected " + JSON.stringify(expected) + ", got " + JSON.stringify(actual) + ")");
  }
}

run(`
  DB.enhancement = __k85Payload;
  DB.items = __lootPayload.items || [];
  DB.items.forEach((x) => { if (x.name == null) x.name = x.name_en || ""; byId.item.set(x.id, x); });
  var __modalHtml = "";
  openModal = function(html) { __modalHtml = html; };
  currentSection = "items";
  itemSubView = "items";
`);

// ---- Payload helpers ----
assertEqual(run("Object.keys(k85Data().ladders).length"), 156, "156 ladders available");
assertEqual(run("Object.keys(k85Data().item_to_ladder).length"), 1266, "1266 item-to-ladder links available");
assertEqual(run("k85CurrencyLabel(103)"), "VIS", "currency code 103 maps to VIS");
assertEqual(run("k85PctText(85)"), "85%", "percent value 85 shows as 85%");
assertEqual(run("k85PctText(100)"), "100%", "percent value 100 shows as 100%");
assertEqual(run("k85PctText(k85RateStep(111001, 6).successPct)"), "85%", "step 6 rate row percent is 85%");

// ---- Item modal: Light Sword 4010110001 (ladder 111001, rate set 111001) ----
run("openItem(4010110001);");
let modal = run("__modalHtml");
let text = plain(modal);
assert(text.includes("Light Sword"), "Light Sword modal still shows the item name");
assert(text.includes("Enhancement (+1 to +15)"), "item modal has Enhancement (+1 to +15) section");
assert(modal.includes("k85-item-summary"), "item modal enhancement has summary cards");
assert(text.includes("Ladder 111001"), "item modal summary names ladder 111001");
assert(text.includes("Rate set 111001"), "item modal summary names rate set 111001");
assert(text.includes("Attack Power") && text.includes("+1 → +48"), "item modal summary shows main stat range +1 to +48");
assert(text.includes("15 steps"), "item modal says 15 steps");
assert(modal.includes('class="k85-slider"') && modal.includes('data-act="k85-slider"'), "item modal renders the enhancement slider");
assert(modal.includes('min="0" max="15"'), "enhancement slider runs from base to +15");
assert((modal.match(/class="k85-step-card"/g) || []).length === 1, "item modal shows one selected step panel");
assert(text.includes("Enhancement is safe up to +5") && text.includes("At +6 and above, a failed enhancement can destroy the item."), "slider explains the +5 safe range and destroy risk");
assert(text.includes("+1 Attack Power +1"), "step 1 shows Attack Power +1");
assert(text.includes("Abrasive ×1"), "step 1 shows output Abrasive x1");
assert(text.includes("Shiny Weapon Enhance Stone ×0–1"), "step 1 shows Shiny Weapon Enhance Stone range");
assert(text.includes("Success 100%"), "step 1 shows Success 100%");
assert(text.includes("Safe step: no destroy rate in this rate set."), "step 1 shows the safe-step note");
const basePanel = plain(run("k85StepPanelHtml(k85Data().ladders['111001'], 111001, 0)"));
assert(basePanel.includes("Base") && basePanel.includes("No enhancement"), "slider base step shows the unenhanced item");
const step6Panel = plain(run("k85StepPanelHtml(k85Data().ladders['111001'], 111001, 6)"));
assert(step6Panel.includes("+6 FIX: Accuracy +1 Attack Power +7"), "step 6 shows FIX Accuracy +1 and Attack Power +7");
assert(step6Panel.includes("FIX: Accuracy +1"), "step 6 shows FIX Accuracy +1 bonus");
assert(step6Panel.includes("Success 85%") && step6Panel.includes("Destroy 25%") && step6Panel.includes("×2 destroy 50%"), "step 6 shows 85% success and destroy rates");
assert(step6Panel.includes("Failure destroys the item."), "step 6 warns that failure destroys the item");
const step15Panel = plain(run("k85StepPanelHtml(k85Data().ladders['111001'], 111001, 15)"));
assert(step15Panel.includes("+15 FIX: Accuracy +10 Attack Power +48"), "step 15 shows FIX Accuracy +10 and Attack Power +48");
assert(step15Panel.includes("FIX: Accuracy +10"), "step 15 shows FIX Accuracy +10 bonus");
assert(step15Panel.includes("Shiny Weapon Enhance Stone ×3–5"), "step 15 shows Shiny Weapon Enhance Stone range");
assert(step15Panel.includes("Success 20%") && step15Panel.includes("Destroy 45%") && step15Panel.includes("×2 destroy 50%"), "step 15 shows 20% success and 45% destroy rate");
assert(modal.includes("k85-rates"), "rate chips use k85 styling");

// ---- Safe range is data-driven for each rate set ----
assertEqual(run("k85SafeUpTo(111001, 15)"), 5, "rate set 111001 has 5 safe steps");
assertEqual(run("k85SafeUpTo(117001, 15)"), 0, "rate set 117001 has destroy odds from +1");
assertEqual(run("k85SafeUpTo(12060001, 15)"), 0, "rate set 12060001 has destroy odds from +1");
assertEqual(run("k85SafeUpTo(0, 15)"), 5, "no rate set uses the standard +5 safe rule");
const earlySliderText = plain(run("k85SliderHtml(k85Data().ladders['171001'], 117001, 1)"));
assert(earlySliderText.includes("Destroy odds from +1"), "early-destroy rate set slider scale shows destroy odds from +1");
assert(earlySliderText.includes("This rate set has destroy odds from +1. A failed enhancement can destroy the item at any step."), "early-destroy rate set note replaces the +5 safe note");
assert(!earlySliderText.includes("safe up to +5") && !earlySliderText.includes("+1 to +5 safe"), "early-destroy slider does not claim a +5 safe range");
assert(earlySliderText.includes("Destroy 25%") && earlySliderText.includes("Failure destroys the item."), "early-destroy step shows the real Destroy rate and warning");
assert(run("k85SliderHtml(k85Data().ladders['111001'], 111001, 1)").includes("+1 to +5 safe"), "standard rate set slider keeps the +5 safe scale");
const noRateSliderText = plain(run("k85SliderHtml(k85Data().ladders['451001'], 0, 1)"));
assert(noRateSliderText.includes("Enhancement is safe up to +5. At +6 and above, a failed enhancement can destroy the item."), "slider without a single rate set shows the standard +5 safe note");
assert(text.includes("Rates show raw units as percent (1,000,000 units = 100%, scale inferred)"), "item modal shows the percent-scale note");
assert(modal.includes("data-act=\"goto-enhance\""), "item modal has a button to open the Enhancement list");
assert(modal.includes("Base stats") && text.includes("Light Sword Equipment"), "item modal keeps existing sections");
assert(modal.includes("Abrasive"), "item modal names output items from cItemBasicTable");

// ---- Multi-rate-set ladder uses the item's own rate set ----
run("currentSection = 'characters';");
text = plain(run('itemEnhancementSectionHtml("5010910006", "Equipment")'));
assert(text.includes("Rate set 411001 (item-specific)"), "multi-rate ladder item uses its own rate set 411001");
assert(!text.includes("411001 / 421001"), "multi-rate ladder item does not show both rate sets in the item summary");
text = plain(run('itemEnhancementSectionHtml("5010910007", "Equipment")'));
assert(text.includes("Rate set 411001 (item-specific)"), "second item on multi-rate ladder also uses 411001");
run("currentSection = 'items';");

// ---- Equipment without K82 row ----
run("openItem(4010910003);");
modal = run("__modalHtml");
text = plain(modal);
assert(text.includes("No cReinTable enhancement ladder is linked to this item"), "equipment without K82 row shows honest note");
assert(modal.includes("k85-missing-note"), "no-ladder note uses missing-note style");

// ---- Consumable has no Enhancement section ----
run("openItem(4020110001);");
modal = run("__modalHtml");
assert(!modal.includes('<div class="section-title">Enhancement</div>'), "consumable item has no Enhancement section");
assert(!modal.includes("No cReinTable enhancement ladder"), "consumable item has no ladder note noise");

// ---- K85 export missing: equipment fallback, consumable unchanged ----
run("DB.enhancement = null; openItem(4010110001);");
modal = run("__modalHtml");
assert(modal.includes("K85 enhancement export is not loaded"), "missing K85 export shows fallback note for gear");
run("openItem(4020110001);");
modal = run("__modalHtml");
assert(!modal.includes("K85 enhancement export is not loaded"), "missing K85 export adds no note to consumables");
run("DB.enhancement = __k85Payload;");

// ---- Enhancement sub-view list, search, filters ----
run("currentSection = 'items'; itemSubView = 'enhance'; resetFilters();");
assertEqual(run("currentList().length"), 354, "Enhancement list has 354 entries (156 ladders + 198 upgrades)");
assertEqual(run("subFor('items', currentList().length, currentList())"), "354 enhancement entries · 156 ladders + 198 artifact upgrades", "Enhancement subtitle shows counts");
run("filters.f1 = 'upgrades';");
assertEqual(run("currentList().length"), 198, "upgrades filter returns 198 cUpgradeTable recipes");
run("filters.f1 = 'ladders';");
assertEqual(run("currentList().length"), 156, "ladders filter returns 156 ladders");
run("filters.f1 = 'linked';");
assertEqual(run("currentList().length"), 75, "linked filter returns 75 linked ladders");
run("resetFilters(); filters.search = 'Abrasive';");
let list = run("currentList()");
assert(list.some((e) => e.kind === "ladder" && String(e.index) === "111001"), "search Abrasive finds ladder 111001");
run("resetFilters(); filters.search = 'Black Half-Cape';");
list = run("currentList()");
assert(list.some((e) => e.kind === "upgrade" && e.index === 110910001), "search Black Half-Cape finds upgrade recipe 110910001");

// Grid rendering.
run("resetFilters();");
let grid = run("enhanceGridHtml(currentList())");
text = plain(grid);
assert((grid.match(/class="card k85-ladder-card"/g) || []).length === 156, "grid renders 156 ladder cards");
assert((grid.match(/class="card k85-upgrade-card"/g) || []).length === 198, "grid renders 198 upgrade cards");
assert((grid.match(/class="k85-group-head"/g) || []).length === 2, "grid has two group headers");
assert(text.includes("Enhancement ladders (+1 to +15)"), "ladders group header is present");
assert(text.includes("Artifact upgrade recipes"), "upgrades group header is present");
assert(text.includes("Not regular gear enhancement steps"), "upgrades group header scopes artifact upgrades");
assert(text.includes("Ladder 111001") && text.includes("+1 → +48"), "ladder card shows index and main stat range");
assert(text.includes("Show +1 to +15 steps"), "ladder card has a show-steps button");
const ladderCardHtml = run("k85LadderCard(k85Data().ladders['111001'])");
assert(ladderCardHtml.includes('class="k85-gear-chip k85-gear-link" data-act="item" data-id="4010110001"'), "ladder gear chip links to dataset item 4010110001");
assert(ladderCardHtml.includes('title="Open Light Sword item details"'), "ladder gear link has an accessible title");
assert(ladderCardHtml.includes('data-act="item" data-id="4010110002"'), "ladder gear link covers the second dataset item too");
assert(grid.includes('class="k85-ladder-steps" data-steps-for="111001" hidden'), "ladder step box is collapsed and empty until toggled");
assert(!grid.includes('class="k85-step-card"'), "ladder step cards are not rendered until toggle");
assert(grid.indexOf("k85-ladder-card") < grid.indexOf("k85-upgrade-card"), "ladders group comes before upgrades group");
assert(grid.includes("data-act=\"toggle-ladder\""), "toggle-ladder buttons are wired");

// Ladder card for a multi-rate ladder shows rate note.
assert(text.includes("Rate set depends on the item: 411001 / 421001"), "multi-rate ladder card scopes rate sets");

// Upgrade card content.
const upCard = run("k85UpgradeCard(k85Data().upgrades.find((u) => u.index === 110910001))");
text = plain(upCard);
assert(text.includes("Black Half-Cape → Black Half-Cape"), "upgrade card shows base -> result names");
assert(text.includes("Artifact upgrade"), "upgrade card has Artifact upgrade badge");
assert(text.includes("Recipe 110910001"), "upgrade card shows recipe index");
assert(text.includes("Base item at +15 (REIN_NUMBER)"), "upgrade card shows the +15 requirement");
assert(text.includes("2,000 VIS"), "upgrade card shows VIS price 2,000");
assert(text.includes("Slot 1") && text.includes("Black Half-Cape ×1") && text.includes("Base item at +15 (REIN_NUMBER)"), "slot 1 material + requirement shown");
assert(text.includes("General Artifact Piece ×5"), "slot 2 General Artifact Piece x5 shown");
assert(text.includes("General Artifact Dust ×10"), "slot 3 General Artifact Dust x10 shown");
assert(upCard.includes("(no local name)") === false, "named recipe 110910001 has no missing-name markers");
const missingUp = run("k85UpgradeCard(k85Data().upgrades.find((u) => u.index === 110931001))");
text = plain(missingUp);
assert(text.includes("Item 5010931001 (no local name)") && text.includes("Item 5010941001 (no local name)"), "missing-item-table upgrade names show ID and no-local-name marker");
assert(text.includes("→"), "missing-name upgrade arrow is kept");
const linkedUp = run("(() => { DB.items.push({ id: 999991, name: 'Fake Base', type: 'Equipment' }); byId.item.set(999991, DB.items[DB.items.length - 1]); return k85UpgradeCard({ index: 1, family: 'x', category: 'artifact_upgrade', base: { id: 999991, name: 'Fake Base', name_found: true }, result: { id: 999992, name: null, name_found: false }, requirement: { type: 2, enum: 'REIN_NUMBER', value: 15, text: 'Base item at +15 (REIN_NUMBER)' }, price: { type: 103, enum: 'VIS', value: 1200 }, materials: [], result_rein: 0, flags: {} }); })()");
assert(linkedUp.includes('class="k85-linklike" data-act="item" data-id="999991"'), "upgrade base item is clickable when it exists in the local dataset");
assert(!linkedUp.includes('data-act="item" data-id="999992"'), "upgrade result without a dataset item stays plain text");

// ---- Lazy toggle ----
run("resetFilters();");
sandbox.__toggled = {};
run(`
  var __act = {
    attrs: { "data-rein": "111001", "data-rate": "111001" },
    textContent: "Show +1 to +15 steps",
    getAttribute(k) { return this.attrs[k]; },
    setAttribute(k, v) { this.attrs[k] = String(v); },
    closest(sel) { return sel === ".k85-ladder-card" ? __card : null; },
  };
  var __box = { hidden: true, innerHTML: "" };
  var __card = { querySelector(sel) { return sel === ".k85-ladder-steps" ? __box : null; } };
  toggleK85Ladder(__act);
  __toggled = { hidden: __box.hidden, html: __box.innerHTML, label: __act.textContent, expanded: __act.attrs["aria-expanded"] };
  toggleK85Ladder(__act);
  __toggled.again = { hidden: __box.hidden, label: __act.textContent, expanded: __act.attrs["aria-expanded"], calls: 0 };
`);
let toggled = run("__toggled");
assertEqual(toggled.hidden, false, "first toggle opens the ladder step box");
assert(toggled.html.includes("k85-slider") && toggled.html.includes('data-act="k85-slider"'), "first toggle hydrates the enhancement slider");
assert((toggled.html.match(/class="k85-step-card"/g) || []).length === 1, "first toggle shows one selected step panel");
assert(toggled.html.includes('max="15"') && plain(toggled.html).includes("Attack Power +1"), "hydrated slider covers through +15 and shows the step 1 gain");
assert(plain(toggled.html).includes("Success 100%"), "hydrated slider shows rate rows for proIndex 111001");
assertEqual(toggled.label, "Hide +1 to +15 steps", "open toggle labels Hide");
assertEqual(toggled.expanded, "true", "open toggle sets aria-expanded true");
assertEqual(toggled.again.hidden, true, "second toggle closes the step box");
assertEqual(toggled.again.label, "Show +1 to +15 steps", "closed toggle labels Show");
assertEqual(toggled.again.expanded, "false", "closed toggle sets aria-expanded false");

// Toggle on a ladder without a linked rate set still shows steps and main gains.
sandbox.__noRate = {};
run(`
  var __act2 = {
    attrs: { "data-rein": "451001", "data-rate": "0" },
    textContent: "Show +1 to +15 steps",
    getAttribute(k) { return this.attrs[k]; },
    setAttribute(k, v) { this.attrs[k] = String(v); },
    closest() { return __card2; },
  };
  var __box2 = { hidden: true, innerHTML: "" };
  var __card2 = { querySelector() { return __box2; } };
  toggleK85Ladder(__act2);
  __noRate = { html: __box2.innerHTML };
`);
assert(run("__noRate.html").includes("k85-slider"), "ladder without linked rate set still shows the enhancement slider");
assert(!run("__noRate.html").includes("Success 100%"), "ladder without linked rate set shows no invented rate row");
assert(plain(run("__noRate.html")).includes("Enhancement is safe up to +5. At +6 and above, a failed enhancement can destroy the item."), "ladder without linked rate set shows the standard +5 safe note");

// ---- Ladder gear link opens the item modal ----
run("openModal = function(html) { __modalHtml = html; }; onClickDelegate({ target: { closest: (sel) => sel === '[data-act]' ? { getAttribute: (k) => (k === 'data-act' ? 'item' : (k === 'data-id' ? '4010110001' : null)) } : null, tagName: 'BUTTON' }, preventDefault() {} });");
modal = run("__modalHtml");
assert(modal.includes("Light Sword") && modal.includes("Enhancement (+1 to +15)"), "clicking a ladder gear link opens the item modal with its Enhancement section");

// ---- Missing K85 export in Enhancement sub-view ----
run("DB.enhancement = null; currentSection = 'items'; itemSubView = 'enhance'; resetFilters();");
assertEqual(run("currentList().length"), 0, "Enhancement list is empty when K85 export is missing");
assert(run("document.getElementById('grid')") === null, "sandbox has no real grid element (render is DOM-bound)");
run("DB.enhancement = __k85Payload;");

// ---- goto-enhance click handler switches section and sub-view ----
sandbox.__goto = {};
run(`
  closeModal = function() { __goto.closed = true; };
  navigate = function(sec) { __goto.navigated = sec; currentSection = sec; };
  render = function() { __goto.rendered = true; };
  configureToolbar = function() { __goto.toolbar = true; };
  currentSection = "home";
  itemSubView = "items";
  filters.search = "something";
  onClickDelegate({
    target: {
      closest: (sel) => {
        if (sel === '[data-act]') return { getAttribute: (k) => (k === "data-act" ? "goto-enhance" : null) };
        return null;
      },
      tagName: "BUTTON",
    },
    preventDefault() {},
  });
  __goto.section = currentSection;
  __goto.sub = itemSubView;
  __goto.search = filters.search;
`);
const go = run("__goto");
assertEqual(go.closed, true, "goto-enhance closes the modal");
assertEqual(go.navigated, "items", "goto-enhance calls navigate('items') so the collection view is shown");
assertEqual(go.section, "items", "goto-enhance sets section to items");
assertEqual(go.sub, "enhance", "goto-enhance sets enhancement sub-view");
assertEqual(go.search, "", "goto-enhance clears the search filter");
assertEqual(go.rendered, true, "goto-enhance re-renders the grid");
assertEqual(go.toolbar, true, "goto-enhance rebuilds the toolbar");

console.log(`K85 enhancement UI tests: ${passed} passed, ${failed} failed`);
if (failed) process.exit(1);
