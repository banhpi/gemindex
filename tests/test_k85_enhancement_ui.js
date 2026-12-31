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
  return String(html).replace(/<[^>]*>/g, " ").replace(/&#39;/g, "'").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&amp;/g, "&").replace(/&times;/g, "x").replace(/\s+/g, " ");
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
assertEqual(run("k85PctText(0)"), "0%", "percent value 0 shows as 0%");
assertEqual(run("k85PctText(0.00149)"), "<0.01%", "tiny nonzero chance shows as <0.01%, not 0%");
assertEqual(run("k85PctText(0.0049)"), "<0.01%", "chance below 0.005% shows as <0.01%");
assertEqual(run("k85PctText(0.005)"), "0.01%", "chance from 0.005% rounds to 0.01%");
assertEqual(run("k85PctText(0.01)"), "0.01%", "chance 0.01% shows as 0.01%");
assertEqual(run("k85PctText(k85RateStep(111001, 6).successPct)"), "85%", "step 6 rate row percent is 85%");
assertEqual(run("k85VisStepPrice(1001, 1)"), 1000, "price row 1001 step 1 costs 1,000 VIS");
assertEqual(run("k85VisStepPrice(1007, 1)"), 2000000, "price row 1007 step 1 costs 2,000,000 VIS");
assertEqual(run("k85VisStepPrice(1007, 15)"), 60000000, "price row 1007 step 15 costs 60,000,000 VIS");
assertEqual(run("k85VisStepPrice(0, 1)"), null, "missing price index has no step VIS price");
assertEqual(run("k85VisRangeText(1001)"), "1,000 → 1,000 VIS", "price row 1001 range is shown");
assertEqual(run("k85VisRangeText(1007)"), "2,000,000 → 60,000,000 VIS", "price row 1007 range is shown");
const wrathShiny = run("k85AttemptOutcomes(k85RateStep(111001, 10), 'shiny')");
assertEqual(JSON.stringify([wrathShiny.plus1Pct, wrathShiny.plus2Pct, wrathShiny.plus3Pct, wrathShiny.destroyPct]), "[45,0,0,55]", "Wrath +9 -> +10 Shiny gives +1 45% and destroy 55%");
const wrathMysterious = run("k85AttemptOutcomes(k85RateStep(111001, 10), 'mysterious')");
assertEqual(JSON.stringify([wrathMysterious.plus3Pct, wrathMysterious.plus2Pct, wrathMysterious.plus1Pct, wrathMysterious.destroyPct]), "[0,4.5,40.5,55]", "Wrath +9 -> +10 Mysterious gives +2 4.5%, +1 40.5%, destroy 55%");
const wrathBlessed = run("k85AttemptOutcomes(k85RateStep(111001, 10), 'blessed')");
assertEqual(JSON.stringify([wrathBlessed.plus3Pct, wrathBlessed.plus2Pct, wrathBlessed.plus1Pct, wrathBlessed.destroyPct]), "[2.25,4.5,38.25,55]", "Wrath +9 -> +10 Blessed splits 45% success into +3/+2/+1 and keeps 55% destroy");
assert(run("typeof k85CalcItem === 'undefined' && typeof k85CalculatorItems === 'undefined' && typeof k85CalcPlan === 'undefined' && typeof k85CalcResultsHtml === 'undefined' && typeof k85CalculatorPanelHtml === 'undefined' && typeof updateK85Calc === 'undefined' && typeof k85ApplyCalcExample === 'undefined'"), "Enhancement calculator helpers are removed");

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
assert(text.includes("Enhancement is guaranteed up to +5") && text.includes("At +6 and above, a failed attempt destroys the item."), "slider explains the +5 guaranteed range and destroy risk");
assert(text.includes("+1 Attack Power +1"), "step 1 shows Attack Power +1");
assert(text.includes("Abrasive ×1"), "step 1 shows output Abrasive x1");
assert(text.includes("Shiny Weapon Enhance Stone ×0–1"), "step 1 shows Shiny Weapon Enhance Stone range");
assert(text.includes("Success 100%"), "step 1 shows Success 100%");
assert(text.includes("Shiny +1 100%") && text.includes("Mysterious +2 50% · +1 50%") && text.includes("Blessed +3 20% · +2 50% · +1 30%") && text.includes("Destroy 0%"), "step 1 shows explicit Shiny, Mysterious, Blessed and Destroy outcomes");
assert(text.includes("Guaranteed success on this step."), "step 1 shows the guaranteed-success note");
assert(text.includes("Cost: 1,000 VIS + 1 stone"), "step 1 shows VIS price and one stone cost");
assert(modal.includes('data-price="1001"'), "item modal slider carries the item price index");
const basePanel = plain(run("k85StepPanelHtml(k85Data().ladders['111001'], 111001, 0)"));
assert(basePanel.includes("Base") && basePanel.includes("No enhancement"), "slider base step shows the unenhanced item");
const step6Panel = plain(run("k85StepPanelHtml(k85Data().ladders['111001'], 111001, 6, 1001)"));
assert(step6Panel.includes("+6 FIX: Accuracy +1 Attack Power +7"), "step 6 shows FIX Accuracy +1 and Attack Power +7");
assert(step6Panel.includes("FIX: Accuracy +1"), "step 6 shows FIX Accuracy +1 bonus");
assert(step6Panel.includes("Success 85%") && step6Panel.includes("Shiny +1 85%") && step6Panel.includes("Mysterious +2 21.25% · +1 63.75%") && step6Panel.includes("Blessed +3 8.5% · +2 21.25% · +1 55.25%"), "step 6 shows 85% success and stone outcome splits");
assert(step6Panel.includes("Destroy 15%") && !step6Panel.includes("Destroy 25%" ) && !step6Panel.includes("×2 destroy"), "step 6 destroy is 100% - 85% = 15%, not the raw down columns");
assert(step6Panel.includes("Failure destroys the item (15%)."), "step 6 warns that failure destroys the item with 15%");
assert(step6Panel.includes("Cost: 1,000 VIS + 1 stone"), "step 6 shows VIS price and one stone cost");
const step15Panel = plain(run("k85StepPanelHtml(k85Data().ladders['111001'], 111001, 15, 1001)"));
assert(step15Panel.includes("+15 FIX: Accuracy +10 Attack Power +48"), "step 15 shows FIX Accuracy +10 and Attack Power +48");
assert(step15Panel.includes("FIX: Accuracy +10"), "step 15 shows FIX Accuracy +10 bonus");
assert(step15Panel.includes("Shiny Weapon Enhance Stone ×3–5"), "step 15 shows Shiny Weapon Enhance Stone range");
assert(step15Panel.includes("Success 20%") && step15Panel.includes("Destroy 80%") && !step15Panel.includes("Destroy 45%") && !step15Panel.includes("×2 destroy"), "step 15 shows 20% success and 80% destroy rate");
assert(step15Panel.includes("Mysterious +2 0% · +1 20%") && step15Panel.includes("Blessed +3 0% · +2 0% · +1 20%"), "step 15 has no double/triple share so all success is +1");
const wrathStep10 = plain(run("k85StepPanelHtml(k85Data().ladders['141001'], 111001, 10, 1001)"));
assert(wrathStep10.includes("Attack Power +71"), "Wrath of the Dead +10 step shows Attack Power +71");
assert(wrathStep10.includes("Success 45%") && wrathStep10.includes("Shiny +1 45%"), "Wrath +10 shows 45% success and Shiny +1 45%");
assert(wrathStep10.includes("Mysterious +2 4.5% · +1 40.5%"), "Wrath +10 shows Mysterious +2 4.5% and +1 40.5%");
assert(wrathStep10.includes("Blessed +3 2.25% · +2 4.5% · +1 38.25%"), "Wrath +10 shows Blessed +3 2.25%, +2 4.5% and +1 38.25%");
assert(wrathStep10.includes("Destroy 55%") && wrathStep10.includes("Failure destroys the item (55%)."), "Wrath +10 destroy is 55% (not the raw down/double-down columns)");
assert(wrathStep10.includes("Cost: 1,000 VIS + 1 stone"), "Wrath +10 shows the VIS price and one stone");
assert(modal.includes("k85-rates"), "rate chips use k85 styling");

// ---- Safe range is data-driven for each rate set ----
assertEqual(run("k85SafeUpTo(111001, 15)"), 5, "rate set 111001 has 5 safe steps");
assertEqual(run("k85SafeUpTo(117001, 15)"), 0, "rate set 117001 has destroy odds from +1");
assertEqual(run("k85SafeUpTo(12060001, 15)"), 0, "rate set 12060001 has destroy odds from +1");
assertEqual(run("k85SafeUpTo(511001, 15)"), 15, "rate set 511001 has 100% success at all 15 steps");
assertEqual(run("k85SafeUpTo(0, 15)"), 5, "no rate set uses the standard +5 safe rule");
const earlySliderText = plain(run("k85SliderHtml(k85Data().ladders['171001'], 117001, 1)"));
assert(earlySliderText.includes("Failure from +1"), "early-failure rate set slider scale shows failure from +1");
assert(earlySliderText.includes("Local rate set 117001 has a failure chance from +1. This differs from the general +1 to +5 guaranteed rule. A failed attempt destroys the item at any step."), "early-failure rate set note discloses the conflict with the general +5 guaranteed rule");
assert(!earlySliderText.includes("safe up to +5") && !earlySliderText.includes("+1 to +5 safe"), "early-failure slider does not claim a +5 safe range");
const allSafeSlider = plain(run("k85SliderHtml(k85Data().ladders['4011110001'], 511001, 6, 1003)"));
assert(allSafeSlider.includes("100% success all steps"), "all-safe rate set 511001 slider scale shows 100% success at all steps");
assert(allSafeSlider.includes("All 15 enhancement steps in rate set 511001 have 100% success. There is no failure or destroy chance in this rate set."), "all-safe rate set 511001 note does not claim a false +6 destroy risk");
assert(!allSafeSlider.includes("At +6 and above, a failed attempt destroys the item"), "all-safe rate set slider never contradicts its step card");
assert(allSafeSlider.includes("Guaranteed success on this step."), "all-safe rate set step card confirms guaranteed success");
const multiSlider = plain(run("k85SliderHtml(k85Data().ladders['421001'], 0, 1)"));
assert(multiSlider.includes("Item-specific rates") && multiSlider.includes("Rate set depends on the item (rate sets 411001 / 421001). Open an item to see its exact rates and failure chance."), "multi-rate ladder slider explains item-specific rate sets instead of claiming no rate set");
assert(!multiSlider.includes("No rate set is linked to this ladder"), "multi-rate ladder slider does not falsely say no rate set is linked");
const multiSlider2 = plain(run("k85SliderHtml(k85Data().ladders['9000000001'], 0, 1)"));
assert(multiSlider2.includes("rate sets 111001 / 311001"), "second multi-rate ladder lists both rate sets 111001 / 311001");
assert(earlySliderText.includes("Success 50%") && earlySliderText.includes("Destroy 50%") && earlySliderText.includes("Failure destroys the item (50%)."), "early-failure step shows 50% success, 50% destroy and warning");
assert(run("k85SliderHtml(k85Data().ladders['111001'], 111001, 1)").includes("+1 to +5 guaranteed"), "standard rate set slider keeps the +5 guaranteed scale");
const noRateSliderText = plain(run("k85SliderHtml(k85Data().ladders['451001'], 0, 1)"));
assert(noRateSliderText.includes("No rate set is linked to this ladder. Standard rule: +1 to +5 are guaranteed; at +6 and above, a failed attempt destroys the item."), "slider without a single rate set shows the standard +5 guaranteed note");
assert(text.includes("REIN_PRO is success; failure (100% - success) destroys the item."), "item modal shows the success/failure rule note");
assert(!modal.includes("×2 destroy") && !modal.includes("×3 destroy"), "item modal no longer shows misleading raw down-column destroy labels");
assert(modal.includes("data-act=\"goto-enhance\""), "item modal has a button to open the Enhancement list");
assert(modal.includes('data-act="goto-enhance" data-tab="ladders"'), "item modal All ladders button targets the ladders tab");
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
assert((grid.match(/class="k85-group-head"/g) || []).length === 2, "grid keeps two group headers for ladders and upgrades");
assert(grid.includes('class="k85-group-head k85-excl-head"'), "exclusive options has its own header");
assert(!text.includes("Enhancement calculator") && !grid.includes('data-k85-calc-panel') && !grid.includes('data-act="k85-calc-example"'), "grid no longer renders the enhancement calculator panel");
assert(text.includes("Exclusive options") && grid.includes('class="card k85-excl-panel"'), "grid renders the exclusive options panel");
assert(text.includes("25 selects · 38 gear rows"), "exclusive options header shows select and gear counts");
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

// Enhancement task tabs: three tabs, Enhancement ladders active by default.
assert(grid.includes('class="k85-tabs" role="group" aria-label="Enhancement sections"'), "Enhancement view has a tab bar");
assertEqual((grid.match(/data-act="k85-tab"/g) || []).length, 3, "Enhancement view has three task tabs");
assert(grid.includes('<button type="button" class="k85-tab is-active" data-act="k85-tab" data-tab="ladders" aria-pressed="true">Enhancement ladders</button>'), "Enhancement ladders tab is active by default");
for (const label of ["Exclusive options", "Enhancement ladders", "Upgrade recipes"]) {
  assert(grid.includes(`data-act="k85-tab"`) && grid.includes(`>${label}</button>`), `Enhancement tab "${label}" is present`);
}
assert(grid.includes('<button type="button" class="k85-tab" data-act="k85-tab" data-tab="exclusive" aria-pressed="false">Exclusive options</button>'), "Exclusive options tab is inactive by default");
assert(grid.includes('<button type="button" class="k85-tab" data-act="k85-tab" data-tab="upgrades" aria-pressed="false">Upgrade recipes</button>'), "Upgrade recipes tab is inactive by default");
assert(!grid.includes('data-tab="calculator"') && !grid.includes('data-k85-tab-panel="calculator"'), "Calculator tab and panel are removed");
assert(grid.includes('<section class="k85-tab-panel" data-k85-tab-panel="ladders" aria-label="Enhancement ladders">'), "Enhancement ladders panel is visible by default");
assert(grid.includes('<section class="k85-tab-panel" data-k85-tab-panel="exclusive" aria-label="Exclusive options" hidden>'), "Exclusive options panel starts hidden");
assert(grid.includes('<section class="k85-tab-panel" data-k85-tab-panel="upgrades" aria-label="Upgrade recipes" hidden>'), "Upgrade recipes panel starts hidden");
assertEqual(run("k85EnhanceTab"), "ladders", "Enhancement state starts on the Enhancement ladders tab");
const sliderMarker = run("k85SliderHtml(k85Data().ladders['141001'], 111001, 1, 1001)");
assert(sliderMarker.includes('class="k85-step-panel" data-k85-panel>'), "ladder step panel keeps its own data-k85-panel marker");
const tabSwitch = run(`(() => {
  const out = {};
  const made = { btns: [], panels: [] };
  for (const key of ["ladders", "exclusive", "upgrades"]) {
    made.btns.push({ tab: key, classList: { vals: {}, toggle(name, on) { this.vals[name] = on; } }, attrs: {}, getAttribute(k) { return k === "data-tab" ? this.tab : this.attrs[k]; }, setAttribute(k, v) { this.attrs[k] = v; } });
    made.panels.push({ tab: key, hidden: key !== "ladders", getAttribute(k) { return k === "data-k85-tab-panel" ? this.tab : null; } });
  }
  const oldQA = document.querySelectorAll;
  const queries = [];
  document.querySelectorAll = (sel) => { queries.push(sel); return sel === "[data-act='k85-tab']" ? made.btns : (sel === "[data-k85-tab-panel]" ? made.panels : []); };
  out.ok = setK85EnhanceTab("ladders");
  out.domHidden = made.panels.map((p) => p.hidden);
  out.domPressed = made.btns.map((b) => b.attrs["aria-pressed"]);
  out.domActive = made.btns.map((b) => b.classList.vals["is-active"]);
  document.querySelectorAll = oldQA;
  out.queries = queries;
  out.state = k85EnhanceTab;
  const html = enhanceGridHtml(currentList());
  out.laddersVisible = html.includes('<section class="k85-tab-panel" data-k85-tab-panel="ladders" aria-label="Enhancement ladders">');
  out.calcHidden = !html.includes('data-k85-tab-panel="calculator"');
  out.tabActive = html.includes('<button type="button" class="k85-tab is-active" data-act="k85-tab" data-tab="ladders" aria-pressed="true">Enhancement ladders</button>');
  out.bad = setK85EnhanceTab("bogus");
  out.afterBad = k85EnhanceTab;
  setK85EnhanceTab("exclusive");
  const exclHtml = enhanceGridHtml(currentList());
  out.exclVisible = exclHtml.includes('<section class="k85-tab-panel" data-k85-tab-panel="exclusive" aria-label="Exclusive options">');
  out.laddersHidden = exclHtml.includes('<section class="k85-tab-panel" data-k85-tab-panel="ladders" aria-label="Enhancement ladders" hidden>');
  setK85EnhanceTab("upgrades");
  const upHtml = enhanceGridHtml(currentList());
  out.upgradesVisible = upHtml.includes('<section class="k85-tab-panel" data-k85-tab-panel="upgrades" aria-label="Upgrade recipes">');
  setK85EnhanceTab("ladders");
  return out;
})()`);
assertEqual(tabSwitch.ok, true, "setK85EnhanceTab accepts a known tab");
assertEqual(JSON.stringify(tabSwitch.domHidden), "[false,true,true]", "tab switch hides all panels except the selected panel");
assertEqual(JSON.stringify(tabSwitch.domPressed), "[\"true\",\"false\",\"false\"]", "tab switch updates aria-pressed on all tab buttons");
assertEqual(JSON.stringify(tabSwitch.domActive), "[true,false,false]", "tab switch updates the active tab class");
assertEqual(tabSwitch.state, "ladders", "setK85EnhanceTab stores the selected tab");
assert(tabSwitch.queries.includes("[data-k85-tab-panel]") && !tabSwitch.queries.includes("[data-k85-panel]"), "setK85EnhanceTab owns only Enhancement tab panels, not ladder step panels");
assert(tabSwitch.laddersVisible && tabSwitch.calcHidden, "ladders tab renders the ladders panel and there is no Calculator panel");
assert(tabSwitch.tabActive, "re-rendered ladders tab marks the ladders button active");
assertEqual(tabSwitch.bad, false, "setK85EnhanceTab rejects an unknown tab");
assertEqual(tabSwitch.afterBad, "ladders", "unknown tab does not change the active tab");
assert(tabSwitch.exclVisible && tabSwitch.laddersHidden, "Exclusive options tab renders only its panel");
assert(tabSwitch.upgradesVisible, "Upgrade recipes tab renders only its panel");
assertEqual(run("k85EnhanceTab"), "ladders", "tab tests restore the default Enhancement ladders tab");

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
assert(plain(toggled.html).includes("Success 100%") && toggled.html.includes('data-price="0"'), "hydrated slider shows rate rows and marks ambiguous VIS price for ladder 111001");
assert(plain(toggled.html).includes("VIS price depends on the item (price indexes 1001 / 1002). Open an item for its exact step cost."), "multi-price ladder slider explains that VIS price depends on the item");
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
assert(plain(run("__noRate.html")).includes("No rate set is linked to this ladder. Standard rule: +1 to +5 are guaranteed; at +6 and above, a failed attempt destroys the item."), "ladder without linked rate set shows the standard +5 guaranteed note");

// ---- Ladder gear link opens the item modal ----
run("openModal = function(html) { __modalHtml = html; }; onClickDelegate({ target: { closest: (sel) => sel === '[data-act]' ? { getAttribute: (k) => (k === 'data-act' ? 'item' : (k === 'data-id' ? '4010110001' : null)) } : null, tagName: 'BUTTON' }, preventDefault() {} });");
modal = run("__modalHtml");
assert(modal.includes("Light Sword") && modal.includes("Enhancement (+1 to +15)"), "clicking a ladder gear link opens the item modal with its Enhancement section");

// ---- Missing K85 export in Enhancement sub-view ----
run("DB.enhancement = null; currentSection = 'items'; itemSubView = 'enhance'; resetFilters();");
assertEqual(run("currentList().length"), 0, "Enhancement list is empty when K85 export is missing");
assert(run("document.getElementById('grid')") === null, "sandbox has no real grid element (render is DOM-bound)");
run("DB.enhancement = __k85Payload;");

// ---- Enhancement calculator UI is removed ----
assert(run("typeof k85CalcPlan === 'undefined' && typeof k85CalcResultsHtml === 'undefined'"), "Enhancement calculator UI helpers are absent from the sandbox");
assert(!run("enhanceGridHtml(currentList())").includes("data-act=\"k85-calc-example\""), "Enhancement grid has no calculator example button");

// ---- Exclusive options ----
assertEqual(run("k85ExclusiveValues(1).length"), 16, "exclusive ladder 1 has 16 steps (+0 to +15)");
assertEqual(run("JSON.stringify(k85ExclusiveValues(1).slice(0, 4))"), "[1,1,1,2]", "exclusive ladder 1 starts 1,1,1,2");
assertEqual(run("k85ExclusiveValues(999)"), null, "missing exclusive ladder returns null");
const exclPanelHtml = run("k85ExclusiveOptionsPanelHtml()");
const exclPanelText = plain(exclPanelHtml);
assert((exclPanelHtml.match(/class="k85-excl-select"/g) || []).length === 25, "exclusive panel renders all 25 selects");
assert(exclPanelText.includes("25 selects · 38 gear rows"), "exclusive panel shows select and gear counts");
assert(exclPanelText.includes("CHECK_FIX_ABILITY=1") && exclPanelText.includes("cannot hold duplicate options"), "exclusive panel shows fixed-rule and no-duplicate notes");
assert(exclPanelText.includes("The tables do not state whether a fixed option uses an option slot"), "exclusive panel does not claim fixed slot accounting");
assert(exclPanelText.includes("394 of 399 option rows") && exclPanelText.includes("5 unreferenced rows are not shown"), "exclusive panel states referenced vs unreferenced option rows");
assert(exclPanelText.includes("Select 1") && exclPanelText.includes("Banshee Natalie · Ophelia Melissa") && exclPanelText.includes("Jaina · SKILL_ATK_IN") && exclPanelText.includes("Mertis · SKILL_ATK_IN"), "select 1 lists its fixed options");
assert((exclPanelHtml.match(/class="k85-excl-fixed-chip"/g) || []).length >= 26, "all fixed option rows render as fixed chips");
assert(exclPanelText.includes("Claude · SKILL_ATK_IN") && exclPanelText.includes("50% group weight"), "select 50011 shows fixed Claude picks and 50/50 group weights");
assert(exclPanelText.includes("Select 40001") && exclPanelText.includes("Melee") && exclPanelText.includes("1 → 16"), "select 40001 shows Melee options and ladder value range");
assert(exclPanelHtml.includes("Ladder 401 · steps 0-15: 1, 3, 4"), "exclusive option titles expose the full 16-step value ladder");
assert(exclPanelText.includes("Group 1") && exclPanelText.includes("Group 4") && exclPanelText.includes("No fixed option in this group."), "group labels and empty-fixed state are rendered");
assert(exclPanelHtml.includes('<summary>Random pool · 10 options · weights sum to 100%</summary>'), "random pools show option count and full weight total");
assert(exclPanelText.includes("Ganazu · Meteor Strike") && exclPanelText.includes("25%"), "random pool shows option labels and weights");
const excl50011 = run("k85ExclusiveGroupsHtml(k85Data().exclusive_selects['50011'])");
assert((excl50011.match(/class="k85-excl-fixed-chip"/g) || []).length === 2, "select 50011 has two fixed Claude option chips");
assert(plain(excl50011).includes("Claude · SKILL_ATK_IN")
  && excl50011.includes("50% group weight"), "select 50011 group weights 50% are shown");
assert(excl50011.indexOf("k85-excl-fixed-chip") < excl50011.indexOf("k85-excl-random"), "fixed options render before random pool details in a group");
const itemExcl = plain(run("itemExclusiveSectionHtml('4011150001')"));
assert(itemExcl.includes("Exclusive options") && itemExcl.includes("Gear select 1") && itemExcl.includes("K82 option slots 3"), "item exclusive section shows select and K82 slot count");
assert(itemExcl.includes("Banshee Natalie · Ophelia Melissa") && itemExcl.includes("Jaina · SKILL_ATK_IN") && itemExcl.includes("Mertis · SKILL_ATK_IN"), "item exclusive section shows fixed options for its select");
assert(itemExcl.includes("Group 4") && itemExcl.includes("Random pool") && itemExcl.includes("Ganazu · Meteor Strike"), "item exclusive section renders groups and random pools");
assert(run("itemExclusiveSectionHtml('4011150001')").includes('data-act="goto-enhance" data-tab="exclusive"'), "item exclusive section button targets the Exclusive options tab");
assertEqual(run("itemExclusiveSectionHtml('4010110001')"), "", "item without exclusive select gets no exclusive section");
assertEqual(run("itemExclusiveSectionHtml('4011150001').includes('data-act=\"item\"')"), false, "exclusive gear rows without dataset items are not clickable");
assert(exclPanelText.includes("Exclusive option tables are decoded") === false, "panel note avoids pipeline gap jargon");

// ---- goto-enhance click handler switches section and sub-view ----
sandbox.__goto = {};
run(`
  closeModal = function() { __goto.closed = true; };
  render = function() { __goto.rendered = true; };
  navigate = function(sec, setup) {
    __goto.navigated = sec; currentSection = sec;
    itemSubView = "items"; k85EnhanceTab = "ladders"; filters.search = "";
    if (typeof setup === "function") setup();
    __goto.toolbar = true;
    render();
  };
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

// goto-enhance data-tab opens the requested Enhancement tab; no data-tab opens Enhancement ladders.
sandbox.__gotoTab = {};
run(`
  closeModal = function() {};
  navigate = function(sec, setup) {
    currentSection = sec; itemSubView = "items"; k85EnhanceTab = "ladders"; filters.search = "";
    if (typeof setup === "function") setup();
  };
  render = function() {};
  itemSubView = "items";
  k85EnhanceTab = "ladders";
  onClickDelegate({
    target: {
      closest: (sel) => {
        if (sel === '[data-act]') return { getAttribute: (k) => (k === "data-act" ? "goto-enhance" : (k === "data-tab" ? "exclusive" : null)) };
        return null;
      },
      tagName: "BUTTON",
    },
    preventDefault() {},
  });
  __gotoTab.tab = k85EnhanceTab;
  __gotoTab.sub = itemSubView;
`);
assertEqual(run("__gotoTab.tab"), "exclusive", "goto-enhance data-tab opens the requested Enhancement tab");
assertEqual(run("__gotoTab.sub"), "enhance", "goto-enhance data-tab keeps the Enhancement sub-view");
console.log(`K85 enhancement UI tests: ${passed} passed, ${failed} failed`);
if (failed) process.exit(1);
