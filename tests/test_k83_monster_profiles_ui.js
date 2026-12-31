// Behavior tests for the K83 monster profile cards + item descriptions.
// Run: node tests/test_k83_monster_profiles_ui.js

"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ROOT = path.join(__dirname, "..");
const APP_JS = path.join(ROOT, "static", "js", "app.js");
const PROFILES_JSON = path.join(
  ROOT, "data", "research", "k83_monster_profiles_pipeline", "web", "k83_monster_profiles_web.json"
);
const LOOT_JSON = path.join(ROOT, "data", "gem_loot_finder.json");
const CSS_FILE = path.join(ROOT, "static", "css", "styles.css");
const profilesPayload = JSON.parse(fs.readFileSync(PROFILES_JSON, "utf8"));
const lootPayload = JSON.parse(fs.readFileSync(LOOT_JSON, "utf8"));
const cssText = fs.readFileSync(CSS_FILE, "utf8");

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
  __profilesPayload: profilesPayload,
  __lootPayload: lootPayload,
};
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(APP_JS, "utf8"), sandbox, {
  filename: "static/js/app.js",
});

function run(code) {
  return vm.runInContext(code, sandbox);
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

run(`
  DB.monsterProfiles = __profilesPayload;
  DB.monsters = __lootPayload.monsters || [];
  DB.items = __lootPayload.items || [];
  DB.monsters.forEach((x) => { if (x.name == null) x.name = x.name_en || ""; byId.monster.set(x.id, x); });
  DB.items.forEach((x) => { if (x.name == null) x.name = x.name_en || ""; byId.item.set(x.id, x); });
  var __modalHtml = "";
  openModal = function(html) { __modalHtml = html; };
`);

// ---- Payload lookup ----
assertEqual(run("Object.keys(DB.monsterProfiles.profiles).length"), 1298, "1298 native monster profiles loaded");
assertEqual(run("Object.keys(DB.monsterProfiles.items).length"), 1105, "1105 dataset item profiles loaded");
assertEqual(run("DB.monsterProfiles.counts.aggressive"), 618, "618 aggressive native rows");
assertEqual(run("DB.monsterProfiles.counts.non_aggressive"), 680, "680 non-aggressive native rows");
assertEqual(run("monsterProfileFor(999999)"), null, "unknown monster has no profile");
assertEqual(run('monsterProfileFor("10116").name_en'), "Wolf", "string monster ID lookup works");

// ---- Wolf card ----
run("openMonster(10116);");
let modal = run("__modalHtml");
let text = plain(modal);
assert(modal.includes("monster-card"), "Wolf modal uses monster-card layout");
assert(modal.includes("monster-stat-grid"), "Wolf modal has stat tile grid");
assert(text.includes("Wolf") && text.includes("Lv 1") && text.includes("Normal"), "Wolf card shows name, level and grade");
assert(text.includes("Max HP 26") && text.includes("ATK 2") && text.includes("DEF 0"), "Wolf card shows HP/ATK/DEF");
assert(text.includes("EXP 82") && text.includes("HIT 34") && text.includes("EVA 1"), "Wolf card shows EXP/HIT/EVA");
assert(text.includes("Attack type Melee"), "Wolf card shows Melee attack type");
assert(text.includes("Aggro range 8 m") && text.includes("Sight range 8 m"), "Wolf card shows 8 m aggro/sight ranges");
assert(text.includes("Non-aggressive · AI flag"), "Wolf card shows local-AI Non-aggressive tag");
assert(!modal.includes("aggro-badge--aggressive"), "Wolf card does not use red Aggressive badge");
assert(text.includes("No description is available for this monster") && text.includes("No separate monster description in local data"), "Wolf card shows a plain missing description with the data note");
assert(modal.includes('<details class="profile-source">'), "Wolf card collapses provenance into a details control");
assert(text.includes("cMonsterBasicTable @ offset 41751238"), "Wolf card details show table provenance");
assert(text.includes("Behaviour is the local table flag; in-game aggression is not verified"), "Wolf card scopes behaviour as a local AI flag");

// ---- Muertos Chief card ----
run("openMonster(220022);");
modal = run("__modalHtml");
text = plain(modal);
assert(text.includes("Muertos Chief") && text.includes("Lv 90") && text.includes("Field Boss"), "Muertos Chief card shows name, level and grade");
assert(text.includes("Max HP 21,075,840") && text.includes("EXP 5,989"), "Muertos Chief card formats large HP and EXP");
assert(text.includes("ATK 463") && text.includes("DEF 69") && text.includes("HIT 210") && text.includes("EVA 139") && text.includes("CRI 375"), "Muertos Chief card shows reference-sheet stats");
assert(text.includes("Attack type Magic"), "Muertos Chief card shows Magic attack type");
assert(text.includes("Aggro range 50 m") && text.includes("Sight range 50 m"), "Muertos Chief card shows 50 m ranges");
assert(text.includes("Status immunity mask 4,087"), "Muertos Chief card shows raw immunity mask");
assert(text.includes("AICommonTable AGGRESSIVE_TYPE=1") || text.includes("cAICommonTable AGGRESSIVE_TYPE=1"), "Muertos Chief card shows local behaviour source");
assert(text.includes("Non-aggressive · AI flag"), "Muertos Chief card uses local AGGRESSIVE_TYPE=1 (Non-aggressive)");
assert(text.includes("Local AI table flag: Field Boss rows use AI 1 and read Non-aggressive"), "Field Boss card shows behaviour caveat");
assert(!modal.includes("Future Update") && !modal.includes("unreleased"), "Muertos Chief Field Boss is not tagged Future Update");
assert(modal.includes('<div class="v v--long">21,075,840</div>'), "large HP value gets the compact long-number class");
assert(run("isUnreleasedMonster(byId.monster.get(220022))") === false, "Muertos Chief Lv 90 Field Boss is not unreleased");
assert(run("isUnreleasedMonster(byId.monster.get(220014))") === true, "legacy dataset-only Field Boss Gevars stays unreleased");
assert(run("isUnreleasedMonster(byId.monster.get(10452))") === true, "Lv 90 Normal monster stays unreleased");
assert(run("isUnreleasedItem(byId.item.get(4070720021))") === false, "Muertos Chief monster piece sourced from a current Field Boss is not unreleased");
assert(run("isUnreleasedItem(byId.item.get(4010150005))") === true, "Fiat Lux sourced only from legacy Field Bosses stays unreleased");
assert(run("isUnreleasedItem(byId.item.get(4010440008))") === false, "Blue Serpent Gloves sourced only from Hollow Footman Captain is not unreleased");

// ---- Aggressive boss with linked lore description ----
run("openMonster(240016);");
modal = run("__modalHtml");
text = plain(modal);
assert(modal.includes("aggro-badge--aggressive"), "Abyss card uses aggressive badge class");
assert(text.includes("Aggressive · AI flag") && text.includes("Abyss"), "Abyss card shows red Aggressive tag with local AI flag wording");
assert(!text.includes("Field Boss rows use AI 1"), "Non-Field-Boss aggressive card has no Field Boss caveat");
assert(text.includes("Abyss, the incarnation of hell"), "Abyss card shows direct-linked lore description");
assert(text.includes("MONSTER_DESC_INFINITO_ABYSS") === false, "Abyss card does not expose internal description key as body");
assert(run("monsterAggroBadgeHtml(monsterProfileFor(240016)).includes('aggro-badge--aggressive')"), "aggressive helper returns aggressive badge");
assert(run("monsterAggroBadgeHtml(monsterProfileFor(240016)).includes('AI flag')"), "aggressive badge identifies the local AI flag");
assert(run("monsterAggroBadgeHtml(monsterProfileFor(10116)).includes('aggro-badge--nonaggressive')"), "non-aggressive helper returns neutral badge");
assert(run("monsterAggroBadgeHtml(monsterProfileFor(10116)).includes('not a verified in-game aggression label')"), "badge title scopes behaviour semantics");
assert(run("monsterProfileFor(10116).name_en") === "Wolf", "compact profile keeps name_en");

// ---- Hound retains stats and existing loot sections ----
run("openMonster(210015);");
modal = run("__modalHtml");
text = plain(modal);
assert(text.includes("Inferno Hound") && text.includes("Elite"), "Hound card shows native Elite rank");
assert(text.includes("Max HP 11,662") && text.includes("ATK 49"), "Hound card shows native stats");
assert(text.includes("Loot drops"), "Hound card keeps Loot drops section");
assert(modal.includes('<details class="profile-source">'), "Hound card keeps provenance in details");

// ---- Dataset monster without a local cMonsterBasicTable row ----
run("openMonster(10427);");
modal = run("__modalHtml");
text = plain(modal);
assert(text.includes("Jacquin Wild Dog"), "Missing-profile monster still opens from dataset");
assert(text.includes("No profile data is available for this monster") && text.includes("No row for this monster ID in the local cMonsterBasicTable") && modal.includes("<summary>Data note</summary>"), "Missing-profile monster reports stats unavailable with a collapsed data note");
assert(text.includes("Behaviour unknown"), "Missing-profile monster shows unknown behaviour badge");
assert(!modal.includes("monster-stat-grid"), "Missing-profile monster has no fabricated stat tiles");

// ---- Grade tags and color-coding classes ----
const gradeFacts = run(`(() => {
  const out = {};
  DB.monsters.forEach((m) => { out[m.id] = m.grade; });
  return out;
})()`);
assertEqual(gradeFacts[220011], "Field Boss", "Balanche is graded Field Boss");
assertEqual(gradeFacts[220007], "Field Boss", "Castor is graded Field Boss");
assertEqual(gradeFacts[220019], "Field Boss", "Captain Scharffenberger is graded Field Boss");
assertEqual(gradeFacts[220002], "Field Boss", "Cerbera is graded Field Boss");
assertEqual(gradeFacts[290012], "Field Boss", "legacy Captain Scharffenberger ID 290012 is graded Field Boss");
assertEqual(gradeFacts[290013], "Field Boss", "legacy Mighty Victor ID 290013 is graded Field Boss");
assertEqual(gradeFacts[310002], "Boss Instance", "Demon of Destruction 310002 is graded Boss Instance");
assertEqual(gradeFacts[10005], "Elite", "Elite Sabre Boar is graded Elite");
assert(!Object.values(gradeFacts).some((g) => g === "FieldBoss"), "no legacy FieldBoss grade label remains");
assertEqual(run('monsterGradeLabel("FieldBoss")'), "Field Boss", "legacy FieldBoss label normalizes for display");
assertEqual(run('monsterGradeKey("Field Boss")'), "field-boss", "Field Boss grade maps to CSS key");

const bossRow = run("monsterRow(DB.monsters.find((m) => m.id === 220011))");
assert(bossRow.includes('c-row--monster g-field-boss') && bossRow.includes('grade-tag g-field-boss') && plain(bossRow).includes("Field Boss"), "Field Boss monster row has grade color class and tag");
const eliteRow = run("monsterRow(DB.monsters.find((m) => m.id === 10005))");
assert(eliteRow.includes('c-row--monster g-elite') && eliteRow.includes('grade-tag g-elite') && plain(eliteRow).includes("Elite"), "Elite monster row has elite grade color class and tag");
const normalRow = run("monsterRow(DB.monsters.find((m) => m.id === 10116))");
assert(normalRow.includes('c-row--monster g-normal') && normalRow.includes('grade-tag g-normal'), "Normal monster row has normal grade class and tag");
const bossCardHtml = run("monsterCard(DB.monsters.find((m) => m.id === 220011))");
assert(bossCardHtml.includes('card g-field-boss') && bossCardHtml.includes('grade-badge g-field-boss'), "Field Boss monster card has grade color class and badge");
run("openMonster(220019);");
modal = run("__modalHtml");
assert(modal.includes('grade-badge g-field-boss'), "Field Boss profile header grade badge carries Field Boss class");
run("openMonster(10116);");
modal = run("__modalHtml");
assert(modal.includes('grade-badge g-normal'), "Normal profile header grade badge carries Normal class");
assert(cssText.includes(".grade-tag.g-field-boss") && cssText.includes(".card.g-field-boss") && cssText.includes(".c-row.g-field-boss") && cssText.includes(".k50-monster-card.g-field-boss"), "monster grade color classes exist for rows, cards and map rosters");

// ---- Item descriptions ----
run("openItem(4020110001);");
modal = run("__modalHtml");
text = plain(modal);
assert(modal.includes("item-desc"), "Item modal uses item-desc block");
assert(text.includes("Description") && text.includes("Medication that slightly recovers the team’s HP"), "Small HP Potion shows English description");
assert(text.includes("Base stats"), "Item modal keeps Base stats section");

run("openItem(4010110001);");
modal = run("__modalHtml");
text = plain(modal);
assert(text.includes("no English string"), "Light Sword reports description key without English text");
assert(text.includes("No matching cItemEquipTable row"), "Light Sword keeps missing equipment base-stat fallback");

run("openItem(4010910003);");
modal = run("__modalHtml");
text = plain(modal);
assert(text.includes("Glass Brooch"), "Glass Brooch item modal opens");
assert(text.includes("No cItemBasicTable row exists for this item ID"), "Glass Brooch reports missing item table row");
assert(text.includes("No matching cItemEquipTable row"), "Glass Brooch reports missing equipment base stats");

run("openItem(4070710002);");
modal = run("__modalHtml");
text = plain(modal);
assert(text.includes("points to a name string"), "Monster piece item explains name-key description gap");

run("openItem(4020510003);");
modal = run("__modalHtml");
text = plain(modal);
assert(text.includes("Raw template text; placeholders not filled"), "Rootbeer shows raw template placeholder note");

// ---- Missing K83 payload keeps old behavior ----
run("DB.monsterProfiles = null;");
assertEqual(run("itemDescriptionSectionHtml(4020110001)"), "", "missing K83 payload omits item description section");
run("openItem(4020110001);");
modal = run("__modalHtml");
assert(!modal.includes("item-desc"), "missing K83 payload keeps old item modal");
run("openMonster(10116);");
modal = run("__modalHtml");
text = plain(modal);
assert(text.includes("Monster profile export is not loaded"), "missing K83 payload shows fallback note on monster card");
assert(text.includes("Loot drops"), "missing K83 payload keeps monster loot section");
run("DB.monsterProfiles = __profilesPayload;");

// ---- CSS: aggressive badge is red ----
assert(cssText.includes(".badge.aggro-badge--aggressive"), "CSS defines aggressive badge");
const aggressiveBlock = cssText.split(".badge.aggro-badge--aggressive")[1].split("}")[0];
assert(aggressiveBlock.includes("rgba(220, 38, 38"), "aggressive badge uses red background");
assert(aggressiveBlock.includes("#ff6b6b"), "aggressive badge uses red border");
assert(cssText.includes(".monster-card") && cssText.includes(".monster-stat-tile"), "CSS defines monster card tiles");
assert(cssText.includes(".monster-stat-tile .v--long") && cssText.includes("overflow-wrap: anywhere") && cssText.includes("font-variant-numeric: tabular-nums"), "CSS keeps long stat values inside their tiles");
const statTileBlock = cssText.split(".monster-stat-tile {")[1].split("}")[0];
assert(statTileBlock.includes("min-width: 0;"), "CSS lets stat tiles shrink inside the grid");
assert(cssText.includes("minmax(min(100px, 100%), 1fr)") && !cssText.includes("minmax(80px, 1fr)"), "mobile stat grid uses two safe columns");
assert(cssText.includes(".profile-caveat"), "CSS defines behaviour caveat");
assert(cssText.includes(".profile-source summary"), "CSS defines collapsible provenance summary");
assert(cssText.includes(".item-desc"), "CSS defines item description block");

console.log(`K83 monster profiles UI tests: ${passed} passed, ${failed} failed`);
if (failed) process.exit(1);
