// Priority 4 follow-up tests: English display overrides for Korean-only local
// names and quick category chips on the Items list.
// Run: node tests/test_followups_ui.js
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
  },
  localStorage: { getItem() { return null; }, setItem() {}, removeItem() {} },
};
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(APP_JS, "utf8"), sandbox, { filename: "static/js/app.js" });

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

// ---- English names for Korean-only local data ----
assertEqual(run("monsterDisplayName(310001)"), "Knight Commander Hadeon", "Korean-only knight commander name uses the English override");
assertEqual(run("monsterDisplayName(310002, \"fallback\")"), "Demon of Destruction", "Korean-only field boss name uses the English override");
assertEqual(run("monsterDisplayName(999999, \"Plain Monster\")"), "Plain Monster", "unknown monster ids keep their data name");
assertEqual(run("monsterDisplayName(999999)"), "Monster 999999", "unknown monster ids get a safe fallback");

run(`
  DB.maps = [
    { id: "map::WORLD_COLONYWAR_01", world_key: "WORLD_COLONYWAR_01", name_en: "콜로니전", name: "콜로니전", area_en: "Cite de Reboldoeux", area: "Cite de Reboldoeux" },
    { id: "map::WORLD_KATOVICBATTLE2_01", world_key: "WORLD_KATOVICBATTLE2_01", name_en: "Oschu Faction War", name: "Oschu Faction War", area_en: "카토빅 설원", area: "카토빅 설원", region: "카토빅 설원" },
  ];
  DB.monsters = [
    { id: 310001, name_en: "기사단장 하데온", name: "기사단장 하데온" },
    { id: 310002, name_en: "파괴의 마인", name: "파괴의 마인" },
  ];
  applyDisplayNameOverrides();
`);
assertEqual(run("DB.maps[0].name"), "Colony War", "map name is rewritten to English");
assertEqual(run("DB.maps[0].name_en"), "Colony War", "map name_en is rewritten to English");
assertEqual(run("DB.maps[1].area"), "Katovic Snowfield", "Korean map area is rewritten to English");
assertEqual(run("DB.maps[1].region"), "Katovic Snowfield", "Korean map region is rewritten to English");
assertEqual(run("DB.monsters[0].name"), "Knight Commander Hadeon", "monster name is rewritten to English");
assertEqual(run("DB.monsters[1].name_en"), "Demon of Destruction", "monster name_en is rewritten to English");
assertEqual(run("mapDisplayName(DB.maps[0])"), "Colony War", "map display name prefers the English override");
assertEqual(run("mapDisplayName(DB.maps[1])"), "Oschu Faction War", "Katovic map keeps the Oschu Faction War name");
assertEqual(run("mapAreaName(DB.maps[1])"), "Katovic Snowfield", "map area name prefers the English override");
assertEqual(run("mapAreaName(DB.maps[0])"), "Cite de Reboldoeux", "maps without an area override keep their area");

const locs = run(`normalizeLocationNames([
  { world_key: "WORLD_COLONYWAR_01", region_name: "콜로니전", map_name_en: "콜로니전" },
  { world_key: "WORLD_KATOVICBATTLE2_01", region_name: "전면파벌전-오슈", area_name_en: "카토빅 설원" },
  { world_key: "WORLD_REBOLDOEUXCITY_01", region_name: "Cite de Reboldoeux" }
])`);
assertEqual(locs[0].region_name, "Colony War", "Colony War location rows use the English name");
assertEqual(locs[0].map_name_en, "Colony War", "Colony War location map_name_en uses English");
assertEqual(locs[1].region_name, "Oschu Faction War", "Katovic location rows use the English map name");
assertEqual(locs[1].area_name_en, "Katovic Snowfield", "Katovic location rows use the English area name");
assertEqual(locs[2].region_name, "Cite de Reboldoeux", "other location rows are unchanged");

// ---- Quick category chips on Items ----
assertEqual(run("ITEM_QUICK_CHIPS.length"), 6, "six quick category chips exist");
const allChips = run("itemQuickChipsHtml()");
assert(allChips.includes('class="item-cat-chip active" data-act="item-cat" data-f1="" data-f2="" aria-pressed="true">All</button>'), "All chip is active with no filters");
assert(allChips.includes('data-f1="Equipment" data-f2=""') && allChips.includes(">Equipment</button>"), "Equipment chip maps to the Equipment type filter");
assert(allChips.includes('data-f1="Equipment" data-f2="Weapon"') && allChips.includes(">Weapons</button>"), "Weapons chip maps to the Weapon category filter");
assert(allChips.includes('data-f1="Etc" data-f2="Material"') && allChips.includes(">Materials</button>"), "Materials chip maps to the Material category filter");
assert(allChips.includes('data-f1="Consumable" data-f2=""') && allChips.includes(">Consumables</button>"), "Consumables chip maps to the Consumable type filter");
run('filters.f1 = "Equipment"; filters.f2 = "Weapon";');
const weaponChips = run("itemQuickChipsHtml()");
assert(weaponChips.includes('class="item-cat-chip active" data-act="item-cat" data-f1="Equipment" data-f2="Weapon" aria-pressed="true">Weapons</button>'), "Weapons chip is active when its filters are set");
assert(!weaponChips.includes('class="item-cat-chip active" data-act="item-cat" data-f1="" data-f2=""'), "All chip is not active when a category filter is set");
run('filters.f1 = ""; filters.f2 = "";');

console.log("\nPriority 4 follow-up UI tests: " + passed + " passed, " + failed + " failed");
process.exit(failed > 0 ? 1 : 0);
