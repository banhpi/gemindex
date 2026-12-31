// Behavior tests for the K82 equipment base stats UI helpers in static/js/app.js.
// Run: node tests/test_k82_equipment_base_stats_ui.js

"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ROOT = path.join(__dirname, "..");
const APP_JS = path.join(ROOT, "static", "js", "app.js");
const SETS_JSON = path.join(
  ROOT, "data", "research", "k81_equipment_sets_pipeline", "web", "k81_equipment_sets_web.json"
);
const STATS_JSON = path.join(
  ROOT, "data", "research", "k82_equipment_base_stats_pipeline", "web", "k82_equipment_base_stats_web.json"
);
const setsPayload = JSON.parse(fs.readFileSync(SETS_JSON, "utf8"));
const statsPayload = JSON.parse(fs.readFileSync(STATS_JSON, "utf8"));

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
  __setsPayload: setsPayload,
  __statsPayload: statsPayload,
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
function plain(html) {
  return String(html).replace(/<[^>]*>/g, " ").replace(/&#39;/g, "'").replace(/&amp;/g, "&").replace(/\s+/g, " ");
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

run('DB.gameSets = __setsPayload; DB.equipmentBaseStats = __statsPayload; currentSection = "items"; itemSubView = "sets";');
reset();

// ---- Loaded payload and lookup helpers ----
assertEqual(run("Object.keys(DB.equipmentBaseStats.rows_by_item_id).length"), 1350, "1350 base-stat rows loaded");
assertEqual(run("DB.equipmentBaseStats.set_base_stats.length"), 28, "28 sets in base-stat export");
assertEqual(
  run('equipmentBaseStatsRow(4010140002).base_stat_lines.join(" | ")'),
  "Attack Power 66 | Critical Damage +8% | Evasion +10",
  "Tyrant Crossbow base stats resolve"
);
assertEqual(run("equipmentBaseStatsRow(999999)"), null, "unknown item has no base stats row");
assertEqual(run('equipmentBaseStatsRow("4010140002").name'), "Tyrant Crossbow", "string item ID lookup works");

// ---- Item cards ----
const tyrantCard = run(`itemCard({
  id: 4010140002, name: "Tyrant Crossbow", rarity: "Epic",
  type: "Equipment", category: "Weapon", drops_from: []
})`);
assert(tyrantCard.includes("Attack Power 66"), "Tyrant card shows primary base stat");
assert(tyrantCard.includes("+2 stats"), "Tyrant card shows extra stat count");
assert(tyrantCard.includes("card-base-stat"), "Tyrant card uses base-stat line class");
assert(!tyrantCard.includes("gset-badge"), "non-set Tyrant card has no set badge");
assertEqual(run('equipmentBaseStatsCardLine(999999)'), "", "unknown item card line is empty");

// ---- Item modal ----
run('var __modalHtml = ""; openModal = function(html) { __modalHtml = html; };');
run('byId.item.set(4010140002, { id: 4010140002, name: "Tyrant Crossbow", rarity: "Epic", type: "Equipment", category: "Weapon", drops_from: [] });');
run('byId.item.set(4010170006, { id: 4010170006, name: "Wrath of the Dead", rarity: "Epic", type: "Equipment", category: "Weapon", drops_from: [] });');
run('byId.item.set(999999, { id: 999999, name: "No Stat Item", rarity: "Normal", type: "Consumable", category: "Other", drops_from: [] });');

run("openItem(4010140002);");
let modal = run("__modalHtml");
assert(modal.includes("Base stats"), "item modal keeps Base stats heading");
assert(plain(modal).includes("Attack Power 66"), "item modal shows main stat");
assert(plain(modal).includes("Critical Damage +8%"), "item modal shows first minor stat");
assert(plain(modal).includes("Evasion +10"), "item modal shows verified Evasion line");
assert(modal.includes("base-stat-panel"), "item modal uses K82 base-stat panel");
assert(!modal.includes("No base stats in the local dataset"), "item modal does not show missing-stats fallback for Tyrant");
assert(!plain(modal).includes("Base stats ATK"), "legacy stat boxes are not mixed with K82 stats");

run("openItem(4010170006);");
modal = run("__modalHtml");
assert(plain(modal).includes("Attack Power 68"), "Wrath item modal shows Attack Power 68");
assert(plain(modal).includes("Fire Damage +10%"), "Wrath item modal shows Fire Damage +10%");
assert(plain(modal).includes("Cooldown -2%"), "Wrath item modal shows Cooldown -2%");
assert(modal.includes("Equipment set"), "Wrath item modal keeps K81 Equipment set section");

run("openItem(999999);");
modal = run("__modalHtml");
assert(plain(modal).includes("Base stats are not available for this item.") && !plain(modal).includes("local dataset"), "non-equipment item keeps a plain missing-stats fallback");

// ---- Set modal: every set piece has stats ----
run("openGameSet(40025);");
modal = run("__modalHtml");
assert(modal.includes("gset-piece-stats"), "Dead set modal shows piece base stats");
assert(plain(modal).includes("Attack Power 68"), "Dead set modal shows Wrath main stat");
assert(plain(modal).includes("Fire Damage +10%"), "Dead set modal shows Wrath Fire Damage");
assert(plain(modal).includes("Cooldown -2%"), "Dead set modal shows Wrath Cooldown");
assert(plain(modal).includes("Defense Power 60"), "Dead set modal shows armor Defense Power");
assert(plain(modal).includes("Evasion +7"), "Dead set modal shows verified Evasion stat");
assert(plain(modal).includes("HP Potion Recovery Increase +7%"), "Dead set modal shows HP potion fallback");
assert(plain(modal).includes("Status Effect Resistance +3%"), "Dead set modal shows Remains resist");
assert(plain(modal).includes("Max HP 242"), "Dead set modal shows Remains main stat without plus sign");
assert(!modal.includes("Variant stats differ"), "Dead set variants are identical");

const missingPieceCount = run(`
  gameSetList().flatMap((s) => s.pieces).filter((p) => equipmentBaseStatsForPieceHtml(p).includes("base-stat-row")).length
`);
assertEqual(missingPieceCount, 113, "all 113 K81 set pieces render base stats");

// ---- Variant differences are shown per item ID ----
run("openGameSet(40009);");
modal = run("__modalHtml");
assert(plain(modal).includes("Variant stats differ"), "Ancient Ruler set flags differing variant stats");
assert(modal.includes("#4010230017"), "Ancient Ruler modal shows base variant ID");
assert(modal.includes("#4010235017"), "Ancient Ruler modal shows +5000 variant ID");
assert(plain(modal).includes("Critical Resistance +1%"), "Ancient Ruler modal shows base variant stat");
assert(plain(modal).includes("Critical Resistance +35%"), "Ancient Ruler modal shows +5000 variant stat");
assert(plain(modal).includes("Ancient Ruler's Plate"), "Ancient Ruler modal shows piece name");

// ---- Outlier and duplicate-minor warnings stay visible ----
run("openGameSet(40000);");
modal = run("__modalHtml");
assert(plain(modal).includes("Attack Power 99999999"), "outlier main value is preserved raw");
assert(plain(modal).includes("outlier"), "outlier row gets a warning badge");
assert(run("equipmentBaseStatsHtml(4010340001)").includes("duplicate minor"), "duplicate minor slots get a warning badge");

// ---- Search includes base-stat lines ----
const deadSearch = run("gameSetSearchText(gameSetById(40025)).toLowerCase()");
assert(deadSearch.includes("fire damage +10%"), "set search includes Fire Damage line");
assert(deadSearch.includes("attack power 68"), "set search includes Attack Power line");
assert(deadSearch.includes("hp potion recovery increase +7%"), "set search includes fallback stat line");
reset();
run('filters.search = "fire damage +10%";');
assert(run("currentList().map((s) => s.set_index)").includes(40025), "search finds Dead set by base-stat value");
reset();
run('filters.search = "critical resistance +35%";');
assert(run("currentList().map((s) => s.set_index)").includes(40009), "search finds set by variant stat");

// ---- Missing K82 payload keeps K81 behavior ----
run("DB.equipmentBaseStats = null;");
assertEqual(run("equipmentBaseStatsRow(4010140002)"), null, "missing K82 data returns null row");
assertEqual(run("equipmentBaseStatsCardLine(4010140002)"), "", "missing K82 data omits card line");
run("openGameSet(40025);");
modal = run("__modalHtml");
assert(!modal.includes("gset-piece-stats"), "missing K82 data omits set piece stats");
assert(modal.includes("Dead Set"), "K81 set modal still works without K82 data");
run("DB.equipmentBaseStats = __statsPayload;");

console.log(`K82 equipment base stats UI tests: ${passed} passed, ${failed} failed`);
if (failed) process.exit(1);
