// Behavior tests for the K87 farm finder view helpers.
// Run: node tests/test_k87_farm_finder_ui.js
"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ROOT = path.join(__dirname, "..");
const APP_JS = path.join(ROOT, "static", "js", "app.js");
const FARM_JSON = path.join(ROOT, "data", "research", "k87_farm_finder_pipeline", "web", "k87_farm_finder_web.json");
const LOOT_JSON = path.join(ROOT, "data", "gem_loot_finder.json");
const farmPayload = JSON.parse(fs.readFileSync(FARM_JSON, "utf8"));
const lootPayload = JSON.parse(fs.readFileSync(LOOT_JSON, "utf8"));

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
    createElement() { return { textContent: "", style: {}, setAttribute() {}, appendChild() {} }; },
    head: { appendChild() {} },
    body: { style: {}, appendChild() {} },
  },
  localStorage: { getItem() { return null; }, setItem() {}, removeItem() {} },
  __farmPayload: farmPayload,
  __lootPayload: lootPayload,
};
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(APP_JS, "utf8"), sandbox, { filename: "static/js/app.js" });

function run(code) { return vm.runInContext(code, sandbox); }
function plain(html) {
  return String(html).replace(/<[^>]*>/g, " ").replace(/&#39;/g, "'").replace(/&amp;/g, "&").replace(/&divide;/g, "÷").replace(/\s+/g, " ");
}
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
  DB.farmFinder = __farmPayload;
  DB.monsters = __lootPayload.monsters || [];
  DB.items = __lootPayload.items || [];
  DB.monsters.forEach((x) => { if (x.name == null) x.name = x.name_en || ""; byId.monster.set(x.id, x); });
  DB.items.forEach((x) => { if (x.name == null) x.name = x.name_en || ""; byId.item.set(x.id, x); });
  currentSection = "monsters";
  monsterSubView = "farm";
  farmLevel = 80;
  filters.sort = "ratio";
`);

// ---- Payload lookup ----
assertEqual(run("farmRows().length"), 384, "384 ranked farm rows loaded");
assertEqual(run("DB.farmFinder.counts.dataset_normal_monsters"), 882, "882 dataset Normal monsters recorded");
assertEqual(run("DB.farmFinder.counts.exp_zero_excluded"), 498, "498 Normal monsters with EXP 0 excluded");
assertEqual(run("DB.farmFinder.counts.eligible_without_native_map"), 80, "80 ranked rows without native map");
assertEqual(run("DB.farmFinder.window.radius"), 5, "window radius is 5");

// ---- Window + ranking ----
assertEqual(JSON.stringify(run("farmWindow(80)")), JSON.stringify({ center: 80, min: 75, max: 85, radius: 5 }), "level 80 gives Lv 75-85");
assertEqual(JSON.stringify(run("farmWindow(2)")), JSON.stringify({ center: 2, min: 1, max: 7, radius: 5 }), "level 2 clamps window lower bound to 1");
assertEqual(run("currentList().length"), 123, "default level 80 window has 123 ranked rows");
const windowList = run("currentList()");
assert(windowList.every((r) => r.level >= 75 && r.level <= 85 && r.grade === "Normal"), "window list is Normal and inside Lv 75-85");
assert(windowList.every((r, i) => i === 0 || windowList[i - 1].exp_per_hp >= r.exp_per_hp), "window list sorted by EXP/HP descending");
assertEqual(windowList[0].id, 280127, "window top row is Angry Komodo");
assert(windowList.filter((r) => r.future).length === 17, "window keeps 17 future rows (Lv 81-85)");

run("farmLevel = 1;");
const lowList = run("currentList()");
assertEqual(lowList.length, 13, "level 1 window Lv 1-6 has 13 rows");
assertEqual(lowList[0].name, "Corrupted Stoneshell Turtle", "top Lv 1-6 row");
assertEqual(lowList[0].exp_per_hp, 3.153846, "ratio is EXP divided by HP");
const wolf = lowList.find((r) => r.id === 10116);
assert(Boolean(wolf) && wolf.exp_per_hp === 3.153846, "Wolf 10116 is in the Lv 1-6 window");

run('filters.search = "startonia";');
assert(run("currentList()").some((r) => r.id === 10115), "search matches map name");
run('filters.search = "experimental magic belt";');
assert(run("currentList()").some((r) => r.id === 10115), "search matches drop name");
run('filters.search = ""; filters.sort = "exp";');
const byExp = run("currentList()");
assert(byExp.every((r, i) => i === 0 || byExp[i - 1].exp >= r.exp), "sort EXP works");
run('filters.sort = "hp";');
const byHp = run("currentList()");
assert(byHp.every((r, i) => i === 0 || byHp[i - 1].max_hp >= r.max_hp), "sort HP works");
run('filters.sort = "ratio";');

// ---- Controls + cards ----
const controls = run("farmControlsHtml()");
const controlsText = plain(controls);
assert(controls.includes('id="farm-level"') && controls.includes('value="1"'), "level input present with current value");
assert(controlsText.includes("Level window Lv 1–6"), "controls show level window");
assert(controlsText.includes("±5 around Lv 1"), "controls show window radius");
assert(controlsText.includes("384 Normal monsters ranked"), "controls show coverage");
assert(controlsText.includes("498 Normal monsters with EXP 0 are not ranked"), "controls show EXP 0 coverage");
assert(controlsText.includes("80 ranked rows have no native map row"), "controls show missing map coverage");
assert(controlsText.includes("Ranking: base EXP ÷ max HP only. Spawn density, respawn speed, travel time and EXP buffs are not included."), "controls include required exclusion note");
run('filters.search = "hornet";');
const nSearched = run("currentList().length");
const searchedControls = plain(run("farmControlsHtml()"));
assert(nSearched > 0 && nSearched < 13, "search narrows the farm level window");
assert(searchedControls.includes(nSearched + " monster"), "farm header count follows search filter");
run('filters.search = ""; filters.sort = "ratio";');

const turtle = lowList.find((r) => r.id === 10115);
const card = run("farmCard(farmRows().find((r) => r.id === 10115))");
const cardText = plain(card);
assert(card.includes('data-act="monster" data-id="10115"'), "farm card opens monster modal");
assert(cardText.includes("Corrupted Stoneshell Turtle") && cardText.includes("Lv 1") && cardText.includes("Normal"), "farm card shows name/level/grade");
assert(card.includes('k87-farm-card g-normal') && card.includes('grade-badge g-normal'), "farm card carries Normal grade color class and badge");
assert(cardText.includes("3.1538") && cardText.includes("EXP ÷ HP"), "farm card shows EXP ÷ HP");
assert(cardText.includes("EXP 82") && cardText.includes("HP 26"), "farm card shows base EXP and HP");
assert(cardText.includes("Map & spawn points") && cardText.includes("Startonia") && cardText.includes("4 pts"), "farm card shows map and spawn points");
assert(card.includes('data-act="map" data-id="map::WORLD_STARTONIABATTLE_01"'), "farm card map chip links to map");
assert(card.includes('k87-open-map') && card.includes('>Open map →</button>'), "farm card offers a direct Open map button");
assert(cardText.includes("Drops") && card.includes('data-act="item" data-id="4070710190"') && cardText.includes("Experimental Magic Belt"), "farm card shows drop chips linked to items");
assert(cardText.includes("+2 more drops"), "farm card collapses extra drops");

const noMap = run("farmCard(farmRows().find((r) => r.id === 260040))");
assert(plain(noMap).includes("No native spawn map row in local data."), "no-map row states missing native map");
assert(!noMap.includes("k87-open-map"), "no-map row has no Open map button");
assert(plain(noMap).includes("3.2587"), "overall top ratio row formats ratio");

assert(plain(run("farmViewHtml([])")).includes("No ranked Normal monsters in this level window match your filters."), "empty farm window message");
run("const __savedFarm = DB.farmFinder; DB.farmFinder = null;");
assert(plain(run("farmViewHtml([])")).includes("Farm finder export is not loaded"), "missing farm export message");
run("DB.farmFinder = __savedFarm;");

// ---- subFor ----
assert(run('subFor("monsters", 13, [])').includes("13 Normal monsters in Lv 1–6 · ranked by EXP ÷ HP"), "farm subFor shows window and ranking");

// ---- Section heading follows the active subview ----
assertEqual(run('sectionViewTitle()'), "Farm finder", "farm subview heading names the active view");
run('monsterSubView = "bosses";');
assertEqual(run('sectionViewTitle()'), "Field Bosses", "boss subview heading names the active view");
run('currentSection = "items"; itemSubView = "enhance";');
assertEqual(run('sectionViewTitle()'), "Enhancement", "enhance subview heading names the active view");
run('currentSection = "items"; itemSubView = "sets";');
assertEqual(run('sectionViewTitle()'), "Equipment Sets", "sets subview heading names the active view");
run('currentSection = "characters"; characterSubView = "characters";');
assertEqual(run('sectionViewTitle()'), "Heroes", "hero roster heading matches the Heroes tab");
run('currentSection = "items"; itemSubView = "items";');
assertEqual(run('sectionViewTitle()'), "Items", "items heading matches the Items tab");
run('currentSection = "items"; itemSubView = "crafting";');
assertEqual(run('sectionViewTitle()'), "Crafting", "crafting heading matches the Crafting tab");
run('currentSection = "monsters"; monsterSubView = "monsters";');
assertEqual(run('sectionViewTitle()'), "Monsters", "monsters heading matches the Monsters tab");
run('currentSection = "maps";');
assertEqual(run('sectionViewTitle()'), "Maps", "maps heading stays Maps");
assertEqual(run('Object.keys(SUBVIEW_LABELS.items).length'), 4, "item sub-view labels live in one shared map");
assertEqual(run('Object.keys(SUBVIEW_LABELS.monsters).length'), 3, "monster sub-view labels live in one shared map");
assertEqual(run('Object.keys(SUBVIEW_LABELS.characters).length'), 2, "hero sub-view labels live in one shared map");
run('currentSection = "monsters"; monsterSubView = "farm";');

console.log("\nK87 farm UI tests: " + passed + " passed, " + failed + " failed");
process.exit(failed > 0 ? 1 : 0);
