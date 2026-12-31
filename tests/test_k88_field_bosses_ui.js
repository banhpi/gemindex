// Behavior tests for the K88 Field Boss shortcut, immunity decode and AI-flag wording.
// Run: node tests/test_k88_field_bosses_ui.js
"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ROOT = path.join(__dirname, "..");
const APP_JS = path.join(ROOT, "static", "js", "app.js");
const BOSS_JSON = path.join(ROOT, "data", "research", "k88_field_bosses_pipeline", "web", "k88_field_bosses_web.json");
const PROFILES_JSON = path.join(ROOT, "data", "research", "k83_monster_profiles_pipeline", "web", "k83_monster_profiles_web.json");
const LOOT_JSON = path.join(ROOT, "data", "gem_loot_finder.json");
const bossPayload = JSON.parse(fs.readFileSync(BOSS_JSON, "utf8"));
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
  __bossPayload: bossPayload,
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
  DB.fieldBosses = __bossPayload;
  DB.monsterProfiles = __profilesPayload;
  DB.monsters = __lootPayload.monsters || [];
  DB.items = __lootPayload.items || [];
  DB.maps = __lootPayload.maps || [];
  DB.monsters.forEach((x) => { if (x.name == null) x.name = x.name_en || ""; byId.monster.set(x.id, x); });
  DB.items.forEach((x) => { if (x.name == null) x.name = x.name_en || ""; byId.item.set(x.id, x); });
  DB.maps.forEach((x) => { if (x.name == null) x.name = x.name_en || ""; byId.map.set(x.id, x); });
  var __modalHtml = "";
  openModal = function(html) { __modalHtml = html; };
  currentSection = "monsters";
  monsterSubView = "bosses";
  filters.sort = "level";
`);

// ---- Payload + list ----
assertEqual(run("bossList().length"), 18, "18 Field Bosses loaded");
assertEqual(run("DB.fieldBosses.counts.map_entries"), 19, "19 native boss-map entries");
assertEqual(run("DB.fieldBosses.counts.total_spawn_points"), 19, "19 boss spawn points");
assertEqual(run("DB.fieldBosses.counts.timer_fields"), 0, "no timer fields in export");
assertEqual(run("DB.fieldBosses.aggression_check.settled_in_game"), false, "aggression not marked settled");
assertEqual(run("currentList().length"), 18, "boss view lists all 18");
const list = run("currentList()");
assert(list.every((b, i) => i === 0 || list[i - 1].level <= b.level), "boss list sorted by level");
assertEqual(list[0].id, 220001, "lowest-level Field Boss is Hill Giant");
assertEqual(list[list.length - 1].level, 90, "highest-level Field Bosses are level 90");
assert(list.some((b) => b.id === 220024) && list.some((b) => b.id === 220022), "both level 90 Field Bosses are listed");
run('filters.search = "muertos";');
assertEqual(run("currentList().length"), 1, "search narrows to Muertos Chief");
assertEqual(run("currentList()[0].id"), 220022, "search returns Muertos Chief");
run('filters.search = "taunt";');
assertEqual(run("currentList().length"), 18, "search matches immunity text on all 18");
run('filters.search = "land of the dead";');
assert(run("currentList()").some((b) => b.id === 220022) && run("currentList()").some((b) => b.id === 220024), "search matches map name");
run('filters.search = "";');

// ---- Immunity decode ----
assertEqual(run("immunityBits().length"), 12, "12 immunity bits loaded from local enum");
assertEqual(run("DB.fieldBosses.immunity.all_bits_mask"), 4095, "all-bits mask is 4095");
const decoded = run("immunityDecode(4087)");
assertEqual(decoded.rawHex, "0xFF7", "4087 hex is 0xFF7");
assertEqual(decoded.immune.length, 11, "4087 sets 11 immunity bits");
assertEqual(decoded.immune[0], "Knockback", "first immunity is Knockback");
assertEqual(decoded.immune[decoded.immune.length - 1], "Taming", "last immunity is Taming");
assertEqual(JSON.stringify(decoded.notImmune), JSON.stringify(["Taunt"]), "4087 is not immune to Taunt");
assertEqual(decoded.unknownBits, 0, "4087 has no unknown bits");
const d1539 = run("immunityDecode(1539)");
assertEqual(d1539.rawHex, "0x603", "1539 hex is 0x603");
assertEqual(JSON.stringify(d1539.immune), JSON.stringify(["Knockback", "Knockdown", "Fear", "Grab"]), "1539 decodes four immunity bits");
const d2050 = run("immunityDecode(2050)");
assertEqual(JSON.stringify(d2050.immune), JSON.stringify(["Knockdown", "Taming"]), "2050 decodes Knockdown and Taming");
assertEqual(run("immunityDecode(0).immune.length"), 0, "mask 0 sets no immunity bits");

// ---- Boss cards ----
const hill = run("bossCard(bossList().find((b) => b.id === 220001))");
const hillText = plain(hill);
assert(hill.includes('data-act="monster" data-id="220001"'), "boss card opens monster detail");
assert(hillText.includes("Hill Giant") && hillText.includes("Lv 13") && hillText.includes("Field Boss"), "Hill Giant card shows name/level/grade");
assert(hill.includes('k88-boss-card g-field-boss') && hill.includes('grade-badge g-field-boss'), "boss card carries Field Boss grade color class and badge");
assert(hillText.includes("HP 1,070,016") && hillText.includes("EXP 144"), "Hill Giant card shows HP/EXP stats");
assert(hillText.includes("Non-aggressive · AI flag"), "boss card keeps AI-flag wording");
assert(hillText.includes("Status immunity") && hillText.includes("mask 4,087"), "boss card shows raw mask");
assert(hillText.includes("Immune to Knockback") && hillText.includes("Not immune to Taunt."), "boss card shows decoded immunity");
assert(hillText.includes("Ferruccio Junction") && hillText.includes("1 spawn pt") && hillText.includes("div 49"), "boss card shows native map, spawn count and division");
assert(hill.includes('data-act="map" data-id="map::WORLD_REBOLDOEUXBATTLE4_01"'), "boss card links to spawn table map");
assert(hillText.includes("Loot (19)"), "boss card shows loot count");
assert(hill.includes('data-act="item" data-id="'), "boss card loot links to items");
assert(hillText.includes("Open spawn table (map)"), "boss card has spawn table link button");
assert(hillText.includes("No boss timer is shown"), "boss card states no timer");
assert(!/respawn time|spawn time|next spawn|countdown/i.test(hillText), "boss card has no timer text");

const muertos = run("bossCard(bossList().find((b) => b.id === 220022))");
const muertosText = plain(muertos);
assert(muertosText.includes("Muertos Chief") && muertosText.includes("Lv 90"), "Muertos Chief card shows name/level");
assert(muertosText.includes("Land of the Dead") && muertosText.includes("1 spawn pt") && muertosText.includes("div 22"), "Muertos Chief card shows map and spawn point");
assert(muertosText.includes("Not immune to Taunt."), "Muertos Chief card decodes mask 4087");

const demonio = run("bossCard(bossList().find((b) => b.id === 220024))");
assert(demonio.includes('data-id="map::WORLD_DEADMANGROUND_03"') && demonio.includes('data-id="map::WORLD_DEADMANGROUND_04"'), "Demonio Chief card shows both native maps");
const hollow = run("bossCard(bossList().find((b) => b.id === 220015))");
const hollowText = plain(hollow);
assert(hollowText.includes("Hollow Footman Captain") && hollowText.includes("Lv 82"), "new boss Hollow Footman Captain card shows name/level");
assert(hollowText.includes("Reception Hall") && hollowText.includes("1 spawn pt") && hollowText.includes("div 14"), "Hollow Footman Captain card shows map and spawn point");
assert(hollow.includes('data-id="map::WORLD_TORSCHEDUNGEON_01"'), "Hollow Footman Captain card links to the right map");
assert(hollowText.includes("Loot (16)"), "Hollow Footman Captain card shows loot count");
const mighty = run("bossCard(bossList().find((b) => b.id === 220016))");
const mightyText = plain(mighty);
assert(mightyText.includes("Mighty Victor") && mightyText.includes("Lv 84"), "new boss Mighty Victor card shows name/level");
assert(mightyText.includes("Annex") && mightyText.includes("1 spawn pt") && mightyText.includes("div 20"), "Mighty Victor card shows map and spawn point");
assert(mighty.includes('data-id="map::WORLD_TORSCHEDUNGEON4_01"'), "Mighty Victor card links to the right map");
assert(mightyText.includes("Loot (18)"), "Mighty Victor card shows loot count");

const view = run("bossViewHtml(bossList())");
const viewText = plain(view);
assert(viewText.includes("18 bosses") && viewText.includes("19 native map entries") && viewText.includes("19 spawn points"), "boss view header shows counts");
assert(viewText.includes("No boss timer, respawn time or schedule is included."), "boss view states no timer");
assert(viewText.includes("AGGRESSIVE_TYPE stays an AI flag until an in-game check is done."), "boss view keeps AI flag scope note");
assert(plain(run("bossViewHtml([])")).includes("No Field Bosses match your search."), "boss view empty search message");
run("const __savedBosses = DB.fieldBosses; DB.fieldBosses = null;");
assert(plain(run("bossViewHtml([])")).includes("Field Boss export is not loaded"), "missing boss export message");
run("DB.fieldBosses = __savedBosses;");

// ---- Monster modal immunity block + existing raw mask ----
run("openMonster(220022);");
let modal = run("__modalHtml");
let text = plain(modal);
assert(modal.includes("monster-info-grid"), "monster modal keeps info grid");
assert(text.includes("Status immunity mask 4,087"), "monster modal keeps raw immunity mask chip");
assert(text.includes("Status immunities") && text.includes("mask 4,087 = 0xFF7"), "monster modal shows decoded immunity block");
assert(text.includes("Immune to Knockback, Knockdown, Stun, Hold, Frozen, Stone, Sleep, Paralyzed, Fear, Grab, Taming."), "monster modal lists all 11 immunities");
assert(text.includes("Not immune to Taunt."), "monster modal lists missing Taunt immunity");
assert(text.includes("a set bit = immunity is INFERRED"), "monster modal labels bit-set meaning as inferred");
assert(text.includes("Local AI table flag: Field Boss rows use AI 1 and read Non-aggressive"), "Field Boss caveat stays");
assert(text.includes("Non-aggressive · AI flag"), "AI-flag wording stays on the monster card");
assert(text.includes("Field Boss") && !modal.includes("Future Update") && !modal.includes("badge unreleased"), "Muertos Chief modal shows Field Boss and no Future Update tag");
assertEqual(run("isUnreleasedMonster(DB.monsters.find((m) => m.id === 220022))"), false, "Muertos Chief is existing Field Boss content");
assert(run("bossList().every((b) => !isUnreleasedMonster(byId.monster.get(b.id)))"), "all 18 current K88 Field Bosses are existing content");
assertEqual(run("isUnreleasedMonster(DB.monsters.find((m) => m.id === 220014))"), true, "legacy dataset-only Field Boss Gevars keeps Future Update");
assertEqual(run("isUnreleasedMonster(DB.monsters.find((m) => m.id === 10452))"), true, "Lv 90 Normal Cold-blooded Komodo stays future content");
assertEqual(run("isUnreleasedItem(DB.items.find((it) => String(it.id) === '4070720021'))"), false, "Muertos Chief monster piece is not tagged Future Update");
assertEqual(run("isUnreleasedItem(DB.items.find((it) => String(it.id) === '4010150005'))"), true, "Fiat Lux from legacy Field Bosses keeps Future Update");
assertEqual(run("isUnreleasedItem(DB.items.find((it) => String(it.id) === '4010440008'))"), false, "Blue Serpent Gloves from Hollow Footman Captain are not Future Update");
const unreleasedItemRow = run("itemRow(DB.items.find((it) => String(it.id) === '4010150005'))");
assert(unreleasedItemRow.includes('c-status--future') && unreleasedItemRow.includes('>Future</span>') && unreleasedItemRow.includes('aria-label="Future update (Lv.80+ content)"') && !unreleasedItemRow.includes('>Future update</span>'), "unreleased item row uses a compact Future badge with the full label");
const unreleasedMonsterRow = run("monsterRow(DB.monsters.find((m) => m.id === 220014))");
assert(unreleasedMonsterRow.includes('>Future</span>') && unreleasedMonsterRow.includes('aria-label="Future update (Lv.80+ content)"') && !unreleasedMonsterRow.includes('>Future update</span>'), "unreleased monster row uses a compact Future badge with the full label");
run("openMonster(10452);");
modal = run("__modalHtml");
text = plain(modal);
assert(modal.includes("Future Update (Lv.80+)"), "Lv 90 Normal monster modal keeps Future Update tag");
run("openMonster(220014);");
modal = run("__modalHtml");
text = plain(modal);
assert(text.includes("Gevars") && modal.includes("Future Update (Lv.80+)"), "legacy dataset-only Field Boss modal keeps Future Update tag");
run(`NATIVE_MAP_SPAWNS["WORLD_LOSTOLDOSBATTLE_01"] = { world_key: "WORLD_LOSTOLDOSBATTLE_01", label: { display_name: "Land of the Dead" }, monsters: [{ monster_id: 220022, spawn_point_count: 1, divisions: [22] }] };`);
run("openItem(4070720021);");
modal = run("__modalHtml");
text = plain(modal);
assert(text.includes("Dropped by (1)") && text.includes("Muertos Chief") && text.includes("Native spawn") && text.includes("Land of the Dead") && text.includes("1 pt") && text.includes("div 22"), "item drop source shows Muertos Chief native map, spawn point and division");
assert(!text.includes("Location unconfirmed"), "item drop source no longer says Location unconfirmed for Muertos Chief");
assert(!modal.includes("Future Update"), "Muertos Chief item drop source has no Future Update tag");

run("openMonster(210015);");
modal = run("__modalHtml");
text = plain(modal);
assert(text.includes("Inferno Hound"), "non-boss monster still opens");
assert(!modal.includes("k88-immunity--profile"), "mask 0 shows no immunity block");
run("openMonster(240016);");
modal = run("__modalHtml");
text = plain(modal);
assert(modal.includes("k88-immunity--profile") && text.includes("Not immune to Taunt."), "non-boss monster with mask 4087 also gets decoded immunity");

// ---- subFor / static wiring ----
run('currentSection = "monsters"; monsterSubView = "bosses";');
assert(run('subFor("monsters", 18, [])').includes("18 Field Bosses · native map, spawn point, loot and stats"), "boss subFor text");

// ---- Field boss minimap icon markers on map pages ----
const hillOverlay = run(`mapMarkerOverlayHtml("WORLD_REBOLDOEUXBATTLE4_01")`);
assertEqual(hillOverlay.bossCount, 1, "Ferruccio Junction draws one Field boss marker");
assertEqual(hillOverlay.count, 1, "the Field boss marker is counted in the marker overlay");
assert(hillOverlay.html.includes('class="map-loc-marker map-loc-marker--fieldboss map-loc-marker--offland"'), "Hill Giant draws the off-land Field boss marker style");
assert(hillOverlay.html.includes('src="static/images/maps/marker_field_boss.webp"'), "the Field boss marker uses the extracted minimap icon");
assert(hillOverlay.html.includes('data-act="monster" data-id="220001"'), "the Field boss marker opens Hill Giant");
assert(hillOverlay.html.includes('data-tip="Field boss: Hill Giant · Lv 13 · div 49 · projected position off visible map art"'), "the off-land marker label names the boss, level, division and off-map projection");
const hillLegend = run(`mapMarkerLegendHtml(mapMarkerOverlayHtml("WORLD_REBOLDOEUXBATTLE4_01"))`);
assert(hillLegend.includes("Field boss (1)") && hillLegend.includes("map-loc-legend-icon--fieldboss") && hillLegend.includes("Monster icon = Field boss spawn point."), "the map legend explains the Field boss monster icon");
const muertosOverlay = run(`mapMarkerOverlayHtml("WORLD_LOSTOLDOSBATTLE_01")`);
assert(muertosOverlay.html.includes('class="map-loc-marker map-loc-marker--fieldboss"') && !muertosOverlay.html.includes("map-loc-marker--offland"), "an on-land Field boss draws a solid marker");
assert(muertosOverlay.html.includes('data-boss-id="220022"'), "the Field boss marker carries data-boss-id so map highlights can light the icon");
assert(muertosOverlay.html.includes('data-tip="Field boss: Muertos Chief · Lv 90 · div 22"'), "the on-land marker label names Muertos Chief, level and division");
const demonio3 = run(`mapMarkerOverlayHtml("WORLD_DEADMANGROUND_03", "map::WORLD_DEADMANGROUND_03")`);
const demonio4 = run(`mapMarkerOverlayHtml("WORLD_DEADMANGROUND_04", "map::WORLD_DEADMANGROUND_04")`);
assert(demonio3.bossCount === 1 && demonio3.html.includes('data-id="220024"') && demonio4.bossCount === 1 && demonio4.html.includes('data-id="220024"'), "Demonio Chief draws its marker on both night maps");
assertEqual(run(`mapMarkerOverlayHtml("WORLD_AUCHCITY_01").count`), 0, "a map without a Field boss adds no marker");
const totalBossMarkers = run(`(function(){ var seen = {}; (DB.fieldBosses.bosses || []).forEach(function(b){ (b.maps || []).forEach(function(e){ if (!seen[e.world_key]) seen[e.world_key] = mapMarkerOverlayHtml(e.world_key, e.app_map_id).bossCount; }); }); return Object.values(seen).reduce(function(a,b){ return a + b; }, 0); })()`);
assertEqual(totalBossMarkers, 19, "all 19 native Field boss map entries draw one marker");

console.log("\nK88 Field Boss UI tests: " + passed + " passed, " + failed + " failed");
process.exit(failed > 0 ? 1 : 0);
