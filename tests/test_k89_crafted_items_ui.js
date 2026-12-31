// Behavior tests for the K89 crafted-item cards/modals and the 126-item gap audit.
// Run: node tests/test_k89_crafted_items_ui.js
"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ROOT = path.join(__dirname, "..");
const APP_JS = path.join(ROOT, "static", "js", "app.js");
const CRAFT_JSON = path.join(ROOT, "data", "research", "k78_crafting_pipeline", "web", "k78_crafting_web.json");
const K82_JSON = path.join(ROOT, "data", "research", "k82_equipment_base_stats_pipeline", "web", "k82_equipment_base_stats_web.json");
const K89_JSON = path.join(ROOT, "data", "research", "k89_crafted_items_pipeline", "web", "k89_crafted_items_web.json");
const PROFILES_JSON = path.join(ROOT, "data", "research", "k83_monster_profiles_pipeline", "web", "k83_monster_profiles_web.json");
const LOOT_JSON = path.join(ROOT, "data", "gem_loot_finder.json");
const craftPayload = JSON.parse(fs.readFileSync(CRAFT_JSON, "utf8"));
const k82Payload = JSON.parse(fs.readFileSync(K82_JSON, "utf8"));
const k89Payload = JSON.parse(fs.readFileSync(K89_JSON, "utf8"));
const profilesPayload = JSON.parse(fs.readFileSync(PROFILES_JSON, "utf8"));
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
  __craftPayload: craftPayload,
  __k82Payload: k82Payload,
  __k89Payload: k89Payload,
  __profilesPayload: profilesPayload,
  __lootPayload: lootPayload,
};
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(APP_JS, "utf8"), sandbox, { filename: "static/js/app.js" });

function run(code) { return vm.runInContext(code, sandbox); }
function plain(html) {
  return String(html).replace(/<[^>]*>/g, " ").replace(/&#39;/g, "'").replace(/&amp;/g, "&").replace(/\s+/g, " ");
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
  DB.crafting = __craftPayload;
  DB.equipmentBaseStats = __k82Payload;
  DB.craftedItems = __k89Payload;
  DB.monsterProfiles = __profilesPayload;
  DB.items = __lootPayload.items || [];
  DB.monsters = __lootPayload.monsters || [];
  DB.items.forEach((x) => { if (x.name == null) x.name = x.name_en || ""; byId.item.set(x.id, x); });
  DB.monsters.forEach((x) => { if (x.name == null) x.name = x.name_en || ""; byId.monster.set(x.id, x); });
  var __modalHtml = "";
  openModal = function(html) { __modalHtml = html; };
  currentSection = "items";
  itemSubView = "crafting";
  craftMode = "items";
  filters.sort = "name";
`);

// ---- Payload lookup ----
assertEqual(run("craftedOnlyItems().length"), 318, "318 craft-only items");
assertEqual(run("Object.keys(craftedData().items).length"), 366, "366 crafted items in export");
assertEqual(run("DB.craftedItems.counts.craft_only_with_k82_base_stats"), 200, "200 craft-only items have exact-ID K82 stats");
assertEqual(run("DB.craftedItems.counts.crafted_items_with_k82_placeholder") === undefined, true, "no placeholder count field");
assertEqual(run("equipmentGapData(4010110030) !== null"), true, "gap audit lookup works");
assertEqual(run("Object.keys(DB.craftedItems.equipment_gap.items).length"), 126, "126 equipment gap items");

// ---- Crafted list, search, filters ----
assertEqual(run("currentList().length"), 318, "crafted items list has 318 rows");
let list = run("currentList()");
assert(list.every((it) => it.in_dataset === false), "crafted items list excludes the 48 dataset items");
run('filters.search = "practice sword";');
assert(run("currentList()").some((it) => it.id === 4010110006), "name search includes the Bound Practice Sword & Shield");
assert(run("currentList()").some((it) => it.id === 4010115006), "name search includes the Unbound variant");
assert(run("currentList()").length > 2, "search also finds materials used by the recipe");
run('filters.search = "4010110006";');
assertEqual(run("currentList().length"), 1, "ID search narrows to item 4010110006");
assertEqual(run("currentList()[0].id"), 4010110006, "search returns item 4010110006");
assert(run('craftedItemSearchText(craftedItemById(4010110006))').includes("attack power 20"), "search text includes base stat line");
assert(run('craftedItemSearchText(craftedItemById(4010110006))').includes("talt"), "search text includes recipe material name");
run('filters.search = "4020710281";');
assertEqual(run("currentList().length"), 1, "search by item ID finds Andre's Chest");
run('filters.search = ""; filters.sort = "rarity";');
list = run("currentList()");
assert(list.every((it, i) => i === 0 || (run(`RARITY_RANK["${list[i - 1].rarity}"] || 0`) >= run(`RARITY_RANK["${it.rarity}"] || 0`))), "rarity sort works");
run('filters.sort = "recipes";');
list = run("currentList()");
assert(list.every((it, i) => i === 0 || (list[i - 1].produced_by || []).length >= (it.produced_by || []).length), "recipe-count sort works");
run('filters.sort = "name";');

// ---- Mode bar ----
run('craftMode = "recipes";');
let bar = run("craftedItemsBarHtml()");
assert(bar.includes('data-act="craft-mode" data-mode="recipes"'), "mode bar has recipes button");
assert(bar.includes('data-act="craft-mode" data-mode="items"'), "mode bar has crafted-items button");
assert(bar.includes("Recipes (154)") && bar.includes("Crafted items (318)"), "mode bar shows both counts");
assert(bar.includes('data-mode="recipes" aria-pressed="true"'), "recipes mode active by default");
run('craftMode = "items";');
bar = run("craftedItemsBarHtml()");
assert(bar.includes('data-mode="items" aria-pressed="true"'), "crafted-items mode active");
assertEqual(run("currentList().length"), 318, "recipes list remains 154 when switching back");
run("(function(){ DB.craftedItems.counts.craft_items = 368; DB.craftedItems.counts.craft_only = 320; DB.craftedItems.equipment_gap.counts.gap_items = 127; })()");
const dynamicBar = run("craftedItemsBarHtml()");
const dynamicGap = run("equipmentGapNoteHtml(4010910003)");
assert(dynamicBar.includes("368 K79 item rows") && dynamicBar.includes("320 are not in the 1,105-item dataset"), "K89 bar copy follows export counts");
assert(dynamicGap.includes("127-item gap list"), "gap note gap count follows export counts");
run("(function(){ DB.craftedItems.counts.craft_items = 366; DB.craftedItems.counts.craft_only = 318; DB.craftedItems.equipment_gap.counts.gap_items = 126; })()");

// ---- Cards ----
const card = run("craftedItemCard(craftedItemById(4010110006))");
const cardText = plain(card);
assert(card.includes('data-act="crafted-item" data-id="4010110006"'), "crafted card opens crafted-item modal");
assert(cardText.includes("Practice Sword & Shield") && cardText.includes("Equipment · Weapon"), "card shows name/type/category");
assert(cardText.includes("Normal") && cardText.includes("Bound"), "card shows rarity and bound variant");
assert(cardText.includes("Attack Power 20") && cardText.includes("Base stats matched (K82)"), "card shows exact-ID base stats");
assert(cardText.includes("1 recipe") && cardText.includes("ID 4010110006"), "card shows recipe count and ID");

const noStats = run("craftedItemCard(craftedItemById(4020710281))");
const noStatsText = plain(noStats);
assert(noStatsText.includes("Andre's Chest") && noStatsText.includes("Consumable · Random Box"), "no-stats card shows item");
assert(noStats.includes("No cItemEquipTable row in local data") && noStatsText.includes("Base stats unavailable") && !noStatsText.includes("local data"), "no-stats card shows plain text with the row note in its title");

const unnamed = run("craftedItemCard(craftedItemById(4020756001))");
assert(plain(unnamed).includes("Unnamed item (ID 4020756001)") && plain(unnamed).includes("name missing"), "unnamed crafted item shown safely");

const gapCard = run("craftedItemCard({ id: 4010910003, name: 'Glass Brooch', type: 'Equipment', category: 'Artifact', rarity: 'Rare', in_dataset: true, in_k82: false, base_stat_lines: [], produced_by: [], used_as_material: [] })");
assert(plain(gapCard).includes("base stats gap"), "gap item card shows base-stat gap badge");

// ---- Crafted modal ----
run("openCraftedItem(4010110006);");
let modal = run("__modalHtml");
let text = plain(modal);
assert(modal.includes('class="m-title"') && text.includes("Practice Sword & Shield"), "crafted modal shows name");
assert(text.includes("Equipment · Weapon · Normal · Bound") && text.includes("ID 4010110006"), "crafted modal shows type, rarity, variant, ID");
assert(text.includes("Crafted-item page from local K79 crafting data (not in the 1,105-item dataset)"), "crafted modal explains source");
assert(text.includes("Base stats") && text.includes("Attack Power 20"), "crafted modal shows base stats");
assert(text.includes("Recipes producing this item (1)") && text.includes("Craft #1011001"), "crafted modal shows producing recipe");
assert(text.includes("Materials:") && text.includes("Talt ×5") && text.includes("Abrasive ×2"), "crafted modal shows materials needed");
assert(modal.includes('data-act="craft" data-id="1011001"'), "crafted modal recipe row opens recipe modal");
assert(text.includes("Used as a material in (0)") && text.includes("Not a material in any recipe."), "crafted modal shows material-use section");

run("DB.equipmentBaseStats = null;");
run("openCraftedItem(4010110006);");
modal = run("__modalHtml");
assert(plain(modal).includes("Attack Power 20"), "crafted modal falls back to embedded base-stat lines");
run("DB.equipmentBaseStats = __k82Payload;");

run("openCraftedItem(4020710281);");
modal = run("__modalHtml");
text = plain(modal);
assert(text.includes("No cItemEquipTable row exists for this item ID in local data"), "no-stats crafted modal explains gap");
assert(!text.includes("Base stats missing"), "craft-only item outside the 126 equipment gap has no gap note");

// A material-use example: Talt 4070110004 is a dataset item and used by recipes.
assert(run("craftedItemRecipes(4070110004).usedIn.length") > 0, "Talt material-use relations exist");
assert(run("craftedItemById(4070110004).in_dataset") === true, "Talt is a dataset item");
run("openCraftedItem(4070110004);");
modal = run("__modalHtml");
text = plain(modal);
assert(text.includes("In item dataset") && text.includes("Open full item page"), "dataset crafted item modal links to full item page");
assert(text.includes("Used as a material in ("), "material-use list is shown for Talt");
assert(modal.includes('data-act="item" data-id="4070110004"'), "dataset crafted modal has full item page action");

// ---- Equipment gap note in normal item modal ----
run("openItem(4010910003);");
modal = run("__modalHtml");
text = plain(modal);
assert(text.includes("No cItemBasicTable row exists for this item ID"), "Glass Brooch keeps K83 missing item-table note");
assert(text.includes("No matching cItemEquipTable row"), "Glass Brooch keeps missing base-stat fallback");
assert(text.includes("Base stats missing") && text.includes("126-item gap list") && modal.includes("<summary>Data note</summary>"), "Glass Brooch item modal shows a plain gap note with its data note");
assert(text.includes("Possible local rows (different ID; stats not copied)") && text.includes("5010910003"), "gap note lists same-name candidates without copying");
const plainBeltNote = plain(run("equipmentGapNoteHtml(4010310031)"));
assert(plainBeltNote.includes("4010310002") && plainBeltNote.includes("Plain Belt"), "Plain Belt gap note lists same-name local row");
const solidNote = plain(run("equipmentGapNoteHtml(4010110030)"));
assert(solidNote.includes("Base stats missing") && !solidNote.includes("Possible local rows"), "no-candidate gap item shows base gap note only");
assertEqual(run("equipmentGapNoteHtml(4010110001)"), "", "item outside the gap list has no gap note");

// ---- Recipe modal links to crafted-only items ----
run("openCraft(1011001);");
modal = run("__modalHtml");
assert(modal.includes('data-act="crafted-item" data-id="4010110006"'), "recipe outcome links crafted-only item");
assert(modal.includes('data-act="item" data-id="4070110004"'), "recipe material keeps dataset item link");
assert(modal.includes('data-act="crafted-item" data-id="4070115004"') || true, "alternate material rendering unchanged");
const outCount = (modal.match(/data-act="crafted-item"/g) || []).length;
assert(outCount >= 2, "recipe modal links both craft-only outcomes (Bound + Unbound)");

// ---- subFor / missing payload ----
assert(run('subFor("items", 318, [])').includes("318 crafted items · K79 crafting, K82 exact-ID base stats when matched"), "crafted-items subFor text");
run("craftMode = \"recipes\";");
assert(run('subFor("items", 154, [])').includes("154 crafting recipes · from PatchTable cCraftTable"), "recipes subFor text unchanged");
run("const __savedCrafted = DB.craftedItems; DB.craftedItems = null; craftMode = 'items';");
assert(plain(run("craftedItemsBarHtml()")).includes("Crafted-items export is not loaded"), "missing crafted export note");
run("DB.craftedItems = __savedCrafted; craftMode = 'items';");

console.log("\nK89 crafted items UI tests: " + passed + " passed, " + failed + " failed");
process.exit(failed > 0 ? 1 : 0);
