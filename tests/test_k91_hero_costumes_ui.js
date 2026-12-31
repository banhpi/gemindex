// Behavior tests for the K91 hero costumes tab and the per-hero collection growth lock.
// Run: node tests/test_k91_hero_costumes_ui.js
"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ROOT = path.join(__dirname, "..");
const APP_JS = path.join(ROOT, "static", "js", "app.js");
const HEROES_JSON = path.join(ROOT, "data", "research", "k78_hero_pipeline", "web", "k78_heroes_web.json");
const K84_JSON = path.join(ROOT, "data", "research", "k84_hero_details_pipeline", "web", "k84_hero_details_web.json");
const K91_JSON = path.join(ROOT, "data", "research", "k91_hero_costumes_pipeline", "web", "k91_hero_costumes_web.json");
const heroesPayload = JSON.parse(fs.readFileSync(HEROES_JSON, "utf8"));
const k84Payload = JSON.parse(fs.readFileSync(K84_JSON, "utf8"));
const k91Payload = JSON.parse(fs.readFileSync(K91_JSON, "utf8"));
const legacyClair = JSON.parse(JSON.stringify(k91Payload.heroes.CLAIR2));
for (const costume of legacyClair.costumes) delete costume.kind;
const outfitOnlyClair = { ...k91Payload.heroes.CLAIR2, costumes: k91Payload.heroes.CLAIR2.costumes.filter((c) => c.kind !== "weapon") };
const weaponOnlyClair = { ...k91Payload.heroes.CLAIR2, costumes: k91Payload.heroes.CLAIR2.costumes.filter((c) => c.kind === "weapon") };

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
  __heroesPayload: heroesPayload,
  __k84Payload: k84Payload,
  __k91Payload: k91Payload,
  __legacyClair: legacyClair,
  __outfitOnlyClair: outfitOnlyClair,
  __weaponOnlyClair: weaponOnlyClair,
};
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(APP_JS, "utf8"), sandbox, { filename: "static/js/app.js" });

function run(code) { return vm.runInContext(code, sandbox); }
function plain(html) {
  return String(html).replace(/<[^>]*>/g, " ").replace(/&#39;/g, "'").replace(/&amp;/g, "&").replace(/&quot;/g, '"').replace(/\s+/g, " ");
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
  DB.characters = __heroesPayload.heroes;
  DB.heroDetails = __k84Payload;
  DB.heroCostumes = __k91Payload;
  var __modalHtml = "";
  openModal = function(html) { __modalHtml = html; };
  currentSection = "characters";
`);

// ---- Helpers and data wiring ----
assertEqual(run(`k91HeroCostumesFor("CLAIR2").costumes.length`), 4, "Clair2 has 4 local costumes (3 outfits + 1 weapon)");
assertEqual(run(`k91HeroCostumesFor("CLAIR2").costumes.filter((c) => c.kind === "weapon").length`), 1, "Clair2 has 1 weapon costume");
assertEqual(run(`k91HeroCostumesFor("GARCIA")`), null, "Garcia has no costume tab data");
assertEqual(run(`k91HeroCostumesFor("MISSING")`), null, "Unknown hero has no costume data");

// ---- Cannon Shooter Claire: 4 tabs, card images and two ticket currencies ----
run(`openK78Character(DB.characters.find((c) => c.code === "CLAIR2"));`);
let modal = run("__modalHtml");
let text = plain(modal);
assert(modal.includes('class="k84-tab active" role="tab" data-act="hero-tab" data-tab="stats"'), "Clair2 still defaults to the stats tab");
assert(modal.includes('data-tab="costumes"') && modal.includes('Costumes <span class="k84-tab-count">4</span>'), "Clair2 has a Costumes tab with a count of 4");
assert(modal.includes('data-panel="costumes" role="tabpanel" hidden'), "Costumes panel is hidden until clicked");
assertEqual(count(modal, 'class="k91-costume-card'), 4, "Clair2 renders 4 costume cards");
assertEqual(count(modal, 'class="k91-costume-card k91-costume-card--weapon"'), 1, "Clair2 renders 1 weapon costume card");
assert(plain(modal).includes("Newly Attired Cannon Shooter Claire") && plain(modal).includes("Sunset Rouge") && plain(modal).includes("Shooter School Outfit") && plain(modal).includes("Shooting Cannon"), "Clair2 outfit and weapon names render");
assert(modal.includes('src="/static/images/costumes/clair2_1069000.webp"') && modal.includes('src="/static/images/costumes/clair2_1069001.webp"') && modal.includes('src="/static/images/costumes/clair2_1069003.webp"') && modal.includes('src="/static/images/costumes/clair2_2069000.webp"'), "Clair2 costume and weapon card images use local WebP files");
assert(modal.includes('class="k91-badge k91-badge--default">Default</span>') && plain(modal).includes("Default outfit · not sold"), "Default outfit is marked and has no ticket cost");
assert(modal.includes('class="k91-badge k91-badge--weapon">Weapon</span>') && modal.includes('data-costume-kind="weapon"'), "Weapon costume card carries a Weapon badge and kind");
assert(plain(modal).includes("Default weapon · not sold"), "Default weapon has its own label and no ticket cost");
assert(plain(modal).includes("Outfits 3") && plain(modal).includes("Weapon costumes 1"), "Clair2 panel groups outfits and weapon costumes with counts");
assert(!modal.includes("pose packages") || plain(modal).includes("pose packages are excluded"), "Costumes note explains that pose packages are excluded");
assert(modal.includes('src="/static/images/costumes/currency_4022310001.webp"') && plain(modal).includes("9 Normal Costume Ticket"), "Sunset Rouge shows 9 Normal Costume Tickets with its icon");
assert(modal.includes('src="/static/images/costumes/currency_4022410001.webp"') && plain(modal).includes("6 Special Costume Ticket"), "Shooter School Outfit shows 6 Special Costume Tickets with its icon");
assertEqual(count(modal, 'class="k91-legend-item"'), 2, "Clair2 legend lists only the two currencies she uses");
assert(plain(modal).includes("4 costumes · 3 outfits · 1 weapon · 2 sold in the Dress Room"), "Costumes header reports costume, outfit, weapon and paid counts");
assert(modal.includes('data-costume-index="1069001"') && modal.includes('data-costume-index="1069003"') && modal.includes('data-costume-index="2069000"'), "Costume cards keep costume indexes");
assert(text.includes("cCostumeBasicTable") && text.includes("cShopBasicTable") && text.includes("no sale discount is active"), "Costumes panel names local tables");
assert(!modal.includes("Jaina Exclusive Costume Ticket"), "Clair2 panel does not show other heroes' currencies");

// ---- Retiff: two Normal-ticket costs ----
run(`openK78Character(DB.characters.find((c) => c.code === "RETIFF"));`);
modal = run("__modalHtml");
text = plain(modal);
assert(modal.includes('Costumes <span class="k84-tab-count">5</span>'), "Retiff has 5 costumes (3 outfits + 2 weapons)");
assertEqual(count(modal, 'class="k91-costume-card'), 5, "Retiff renders 5 costume cards");
assert(text.includes("7 Normal Costume Ticket") && text.includes("9 Normal Costume Ticket") && text.includes("5 Normal Costume Ticket"), "Retiff shows 7 and 9 outfit tickets plus the 5-ticket weapon");
assert(!text.includes("Special Costume Ticket"), "Retiff has no Special ticket cost");
assert(text.includes("Zephyranthes Retiff") && text.includes("Hong Gildong") && text.includes("Iron Sword & Tower Shield") && text.includes("Black Dragonic Sword & Black Dragonic Shield"), "Retiff outfit and weapon names render");
assert(plain(modal).includes("5 costumes · 3 outfits · 2 weapons · 3 sold in the Dress Room"), "Retiff header counts outfits, weapons and paid items");

// ---- Jaina: exclusive ticket currency and icon ----
run(`openK78Character(DB.characters.find((c) => c.code === "JAINA"));`);
modal = run("__modalHtml");
text = plain(modal);
assert(modal.includes('Costumes <span class="k84-tab-count">4</span>'), "Jaina has 4 costumes (2 outfits + 2 weapons)");
assert(text.includes("Enfermera Jaina") && text.includes("Chief Maid Jaina") && text.includes("Divine Shotgun") && text.includes("Black Dragonic Shotgun"), "Jaina outfit and weapon names render");
assertEqual(count(plain(modal), "5 Jaina Exclusive Costume Ticket"), 2, "Jaina outfit and weapon both show 5 exclusive tickets");
assert(modal.includes('src="/static/images/costumes/currency_4022413001.webp"'), "Jaina card uses the exclusive ticket icon");
assertEqual(count(modal, 'class="k91-legend-item"'), 1, "Jaina legend lists one currency");

// ---- Hero with no costume rows keeps 3 tabs ----
run(`openK78Character(DB.characters.find((c) => c.code === "GARCIA"));`);
modal = run("__modalHtml");
assert(!modal.includes('data-tab="costumes"') && !modal.includes('data-panel="costumes"'), "Garcia has no Costumes tab");
assert(modal.includes('data-tab="overview"') && modal.includes('data-tab="stats"') && modal.includes('data-tab="stances"'), "Garcia keeps the three original tabs");
assert(!modal.includes("k91-costume-card"), "Garcia modal has no costume cards");

// ---- Hero with only default items still gets the tab, without a legend ----
const defaultOnly = Object.values(k91Payload.heroes).find((h) => h.costumes.length && h.costumes.every((c) => c.default));
assert(Boolean(defaultOnly), "fixture has a hero with only default items");
const defaultOnlyCount = defaultOnly.costumes.length;
assertEqual(defaultOnlyCount, 2, "default-only hero has a default outfit and a default weapon");
run(`openK78Character(DB.characters.find((c) => c.code === ${JSON.stringify(defaultOnly.code)}));`);
modal = run("__modalHtml");
text = plain(modal);
assert(modal.includes(`Costumes <span class="k84-tab-count">${defaultOnlyCount}</span>`), "Default-only hero has a Costumes tab with both default items");
assertEqual(count(modal, 'class="k91-legend-item"'), 0, "Default-only hero shows no currency legend");
assert(text.includes("Default outfit · not sold") && text.includes("Default weapon · not sold") && plain(modal).includes("0 sold in the Dress Room"), "Default-only hero has no paid cost");

// ---- Missing K91 export leaves existing hero modal at 3 tabs ----
run(`DB.heroCostumes = null; openK78Character(DB.characters.find((c) => c.code === "CLAIR2"));`);
modal = run("__modalHtml");
assert(!modal.includes('data-tab="costumes"'), "Missing K91 export removes the Costumes tab");
assert(modal.includes('data-tab="overview"') && modal.includes('data-tab="stats"') && modal.includes('data-tab="stances"'), "Missing K91 export keeps the 3 original tabs");
assert(modal.includes("Hero details export not loaded") === false, "Missing K91 export does not affect K84 stats");
run(`DB.heroCostumes = __k91Payload;`);

// ---- Four-tab DOM switch includes the Costumes panel ----
run(`
  var __k91Tabs = ["overview", "stats", "stances", "costumes"].map((t) => ({
    attrs: { "data-tab": t },
    active: t === "stats",
    selected: t === "stats" ? "true" : "false",
    getAttribute(k) { return k === "data-tab" ? t : null; },
    setAttribute(k, v) { if (k === "aria-selected") this.selected = String(v); },
    classList: { toggle(cls, on) { if (cls === "active") this._owner.active = !!on; } },
  }));
  __k91Tabs.forEach((b) => { b.classList._owner = b; });
  var __k91Panels = ["overview", "stats", "stances", "costumes"].map((p) => ({
    hidden: p !== "stats",
    getAttribute(k) { return k === "data-panel" ? p : null; },
  }));
  __k91OrigGet = document.getElementById;
  document.getElementById = function(id) {
    if (id !== "modal-panel") return null;
    return {
      querySelectorAll(sel) { return sel === ".k84-tab" ? __k91Tabs : (sel === ".k84-panel" ? __k91Panels : []); },
    };
  };
  switchHeroTab({ getAttribute: (k) => (k === "data-tab" ? "costumes" : null) });
`);
assertEqual(run("__k91Tabs.map((b) => b.active).join(',')"), "false,false,false,true", "4-tab switch marks only Costumes active");
assertEqual(run("__k91Tabs.map((b) => b.selected).join(',')"), "false,false,false,true", "4-tab switch updates aria-selected");
assertEqual(run("__k91Panels.map((p) => p.hidden).join(',')"), "true,true,true,false", "4-tab switch shows only the Costumes panel");
run("switchHeroTab({ getAttribute: (k) => (k === 'data-tab' ? 'overview' : null) });");
assertEqual(run("__k91Panels.map((p) => p.hidden).join(',')"), "false,true,true,true", "4-tab switch back to Overview hides the Costumes panel");
run("document.getElementById = __k91OrigGet;");

// ---- Legacy kind-less export and single-kind heroes still render ----
const legacyHtml = run("k91CostumesPanelHtml(__legacyClair)");
assertEqual(count(legacyHtml, 'class="k91-costume-card'), 4, "Legacy kind-less export renders all 4 Clair2 cards");
assert(legacyHtml.includes('data-costume-kind="outfit"') && plain(legacyHtml).includes("Outfits 4") && !legacyHtml.includes("Weapon costumes") && !legacyHtml.includes("k91-badge--weapon"), "Legacy kind-less costumes stay in the Outfits group with no weapon badge");
assert(plain(legacyHtml).includes("4 costumes · 4 outfits · 2 sold in the Dress Room"), "Legacy kind-less header has no weapon count");
const outfitOnlyHtml = run("k91CostumesPanelHtml(__outfitOnlyClair)");
assertEqual(count(outfitOnlyHtml, 'class="k91-costume-card'), 3, "Outfit-only hero renders 3 outfit cards");
assert(plain(outfitOnlyHtml).includes("Outfits 3") && !outfitOnlyHtml.includes("Weapon costumes"), "Outfit-only hero omits the weapon group");
assert(plain(outfitOnlyHtml).includes("3 costumes · 3 outfits · 2 sold in the Dress Room"), "Outfit-only header omits the weapon count");
const weaponOnlyHtml = run("k91CostumesPanelHtml(__weaponOnlyClair)");
assertEqual(count(weaponOnlyHtml, 'class="k91-costume-card'), 1, "Weapon-only hero renders 1 weapon card");
assert(plain(weaponOnlyHtml).includes("Weapon costumes 1") && !plain(weaponOnlyHtml).includes("Outfits ") && plain(weaponOnlyHtml).includes("Default weapon · not sold"), "Weapon-only hero shows only the weapon group and default weapon label");
assert(plain(weaponOnlyHtml).includes("1 costume · 1 weapon · 0 sold in the Dress Room"), "Weapon-only header reports the weapon count only");

// ---- Cost helper fallbacks ----
assertEqual(run(`k91CostHtml({}, { name: "Test", default: false, cost: null })`), '<span class="k91-cost k91-cost--missing">No shop price in local tables</span>', "Missing non-default price has an honest fallback");
assertEqual(run(`k91CostHtml({}, { kind: "weapon", default: true, cost: null })`), '<span class="k91-cost k91-cost--default">Default weapon · not sold</span>', "Default weapon has its own fallback label");
const chip = run(`k91CostHtml(DB.heroCostumes, DB.heroCostumes.heroes.CLAIR2.costumes[1])`);
assert(chip.includes('title="9 Normal Costume Ticket"') && chip.includes("k91-cost-amount") && chip.includes("k91-cost-label"), "Cost chip has tooltip, amount and label");

console.log(`\nK91 hero costumes UI tests: ${passed} passed, ${failed} failed`);
process.exit(failed ? 1 : 0);
