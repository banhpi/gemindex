// Behavior tests for the Rion Dungeon map-label and drop audit overlay.
// Run: node tests/test_rion_dungeon_audit_ui.js
"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ROOT = path.join(__dirname, "..");
const APP_JS = path.join(ROOT, "static", "js", "app.js");
const SEARCH_JS = path.join(ROOT, "static", "js", "search.js");
const gem = JSON.parse(fs.readFileSync(path.join(ROOT, "data", "gem_loot_finder.json"), "utf8"));
const mm = JSON.parse(fs.readFileSync(path.join(ROOT, "data", "monster_map_complete.json"), "utf8"));
const regions = JSON.parse(fs.readFileSync(path.join(ROOT, "data", "map_spawn_regions.json"), "utf8"));
const audit = JSON.parse(fs.readFileSync(path.join(ROOT, "data", "rion_dungeon_audit.json"), "utf8"));
const zoneArt = JSON.parse(fs.readFileSync(path.join(ROOT, "static", "images", "maps", "zone_maps.json"), "utf8"));
const locations = JSON.parse(fs.readFileSync(path.join(ROOT, "data", "map_locations.json"), "utf8"));
const farmFinder = JSON.parse(fs.readFileSync(path.join(ROOT, "data", "research", "k87_farm_finder_pipeline", "web", "k87_farm_finder_web.json"), "utf8"));

function makeClassList() {
  const set = new Set();
  return {
    add(...names) { names.forEach((n) => set.add(n)); },
    remove(...names) { names.forEach((n) => set.delete(n)); },
    toggle(name, force) {
      if (force === undefined) { set.has(name) ? set.delete(name) : set.add(name); }
      else if (force) set.add(name); else set.delete(name);
    },
    contains(name) { return set.has(name); },
  };
}
function makeEl(id) {
  return {
    id, hidden: false, innerHTML: "", textContent: "", value: "", checked: false,
    selectedIndex: -1, options: [], className: "", attrs: {}, classList: makeClassList(),
    setAttribute(k, v) { this.attrs[k] = String(v); },
    removeAttribute(k) { delete this.attrs[k]; },
    getAttribute(k) { return this.attrs[k] != null ? this.attrs[k] : null; },
    _listeners: {}, focus() {},
    addEventListener(type, fn) { (this._listeners[type] || (this._listeners[type] = [])).push(fn); },
  };
}
const elementIds = [
  "collection-toolbar", "filter-chips", "filter-toggle", "toolbar-filters", "f1", "f2", "f3", "fSort",
  "zero-loot-wrap", "zero-loot-toggle", "codex-wrap", "codex-toggle", "droppable-wrap", "droppable-toggle",
  "verified-spawns-wrap", "verified-spawns-toggle", "map-level-wrap", "map-level-min", "map-level-max",
  "map-boss-wrap", "map-boss-toggle", "search", "grid", "section-sub", "modal", "modal-panel",
];
const elements = {};
elementIds.forEach((id) => { elements[id] = makeEl(id); });
elements["toolbar-filters"].hidden = true;
elements["modal"].hidden = true;
["zero-loot-wrap", "codex-wrap", "droppable-wrap", "verified-spawns-wrap", "map-level-wrap", "map-boss-wrap"].forEach((id) => { elements[id].hidden = true; });

let capturedModal = { html: "", panelClass: "" };
const sandbox = {
  console,
  performance: { now: () => 0 },
  setTimeout: () => 0,
  clearTimeout: () => {},
  window: { scrollTo() {} },
  document: {
    activeElement: null,
    addEventListener() {},
    getElementById(id) { return elements[id] || null; },
    querySelector(sel) { return sel && sel.startsWith("#") ? (elements[sel.slice(1)] || null) : null; },
    querySelectorAll() { return []; },
    createElement() { return { textContent: "", style: {}, setAttribute() {}, appendChild() {}, remove() {}, click() {} }; },
    head: { appendChild() {} },
    body: { style: {}, appendChild() {} },
  },
  localStorage: { getItem() { return null; }, setItem() {}, removeItem() {} },
  __gem: gem, __mm: mm, __regions: regions, __audit: audit, __zoneArt: zoneArt, __locations: locations, __farm: farmFinder,
  __capture(html, panelClass) { capturedModal = { html: String(html), panelClass: String(panelClass || "") }; },
};
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(APP_JS, "utf8"), sandbox, { filename: "static/js/app.js" });
vm.runInContext(fs.readFileSync(SEARCH_JS, "utf8"), sandbox, { filename: "static/js/search.js" });

function run(code) { return vm.runInContext(code, sandbox); }
function plain(html) {
  return String(html).replace(/<[^>]*>/g, " ").replace(/&#39;/g, "'").replace(/&amp;/g, "&").replace(/&quot;/g, "\"").replace(/\s+/g, " ");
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
  DB.items = __gem.items || [];
  DB.monsters = __gem.monsters || [];
  DB.maps = __gem.maps || [];
  DB.monster_codex = __gem.monster_codex || [];
  DB.monsterProfiles = null;
  DB.characters = [];
  DB.farmFinder = __farm;
  DB.items.forEach((x) => { if (x.name == null) x.name = x.name_en || ""; byId.item.set(x.id, x); });
  DB.monsters.forEach((x) => {
    if (x.name == null) x.name = x.name_en || "";
    byId.monster.set(x.id, x);
    if (x.name && !monstersByName.has(x.name)) monstersByName.set(x.name, []);
    if (x.name) monstersByName.get(x.name).push(x);
  });
  DB.maps.forEach((x) => {
    if (x.name == null) x.name = x.name_en || "";
    if (x.area == null) x.area = x.area_en || "";
    byId.map.set(x.id, x);
    if (x.world_key) GEM_MAP_BY_WK.set(x.world_key, x);
  });
  Object.entries(__mm.monsters || {}).forEach(([idStr, m]) => {
    MONSTER_MAP_LOOKUP[Number(idStr)] = {
      verified_locations: m.verified_locations || [],
      inferred_locations: m.inferred_locations || [],
      drops: m.drops || [],
      level: m.level,
      is_target: m.is_target,
      verified: m.verified,
    };
  });
  Object.values(__mm.maps || {}).forEach((map) => {
    if (!map.world_key) return;
    MAP_META[map.world_key] = {
      world_key: map.world_key,
      no_monsters: map.no_monsters === true,
      classification: map.classification || "",
      map_name_en: map.map_name_en || "",
      area_name_en: map.area_name_en || "",
      display_name: map.display_name || "",
      monster_ids: (map.monster_ids || []).map(Number),
      base_monster_ids: (map.base_monster_ids || []).map(Number),
      verified_monster_ids: (map.verified_monster_ids || []).map(Number),
      patch_inferred_monster_ids: (map.patch_inferred_monster_ids || []).map(Number),
      patch_map_indices: map.patch_map_indices || [],
      patch_zones: map.patch_zones || [],
      variant: map.variant || "",
      parent_world_key: map.parent_world_key || "",
      thumbnail_world_key: map.thumbnail_world_key || "",
      hidden_test: map.hidden_test === true,
      is_weekly_dungeon: map.is_weekly_dungeon === true,
    };
  });
  Object.assign(ZONE_ART, __zoneArt || {});
  Object.entries(__regions.maps || {}).forEach(([wk, m]) => { NATIVE_MAP_SPAWNS[wk] = m; });
  Object.entries(__locations.maps || {}).forEach(([wk, m]) => { MAP_LOCATIONS[wk] = m; });
  // Simulate the legacy patch_zones inference that produced the wrong label.
  Object.values(__mm.maps || {}).forEach((map) => {
    (map.patch_zones || []).forEach((zone) => {
      (zone.monster_ids || []).forEach((rawId) => {
        const existing = MONSTER_MAP_LOOKUP[Number(rawId)];
        if (!existing) return;
        if (!existing.inferred_locations) existing.inferred_locations = [];
        existing.inferred_locations.push({
          world_key: map.world_key,
          region_name: map.map_name_en || "",
          spawn_table: map.spawn_list_table || "",
          map_index: zone.map_index,
        });
      });
    });
  });
  Object.assign(RION_DUNGEON_AUDIT, __audit);
  const __applied = applyRionDungeonAudit();
  monsterView = dedupeMonsters();
  _buildSearchIndexes();
  buildSearchIndex();
  openModal = function(html, panelClass) { __capture(html, panelClass); };
`);

function openItem(id) {
  capturedModal = { html: "", panelClass: "" };
  run(`openItem(${Number(id)})`);
  return capturedModal.html;
}
function openMonster(id, merged) {
  capturedModal = { html: "", panelClass: "" };
  run(`openMonster(${Number(id)}, ${merged ? "true" : "false"})`);
  return capturedModal.html;
}
function farmRow(id) {
  return run(`DB.farmFinder.rows.find(r => Number(r.id) === ${Number(id)})`);
}

// ---- 1. Overlay loading and map correction ----
assertEqual(run(`__applied.maps`), 3, "overlay applies three Rion maps");
assertEqual(run(`__applied.monsters`), 20, "overlay applies 20 Rion monsters");
assertEqual(run(`__applied.itemsAdded`), 1, "overlay adds the missing Pioneer Support Ticket item");
assertEqual(run(`Object.keys(NATIVE_EXTRA_MAPS).length`), 3, "three native Rion maps are registered");
assertEqual(run(`nativeMapsForMonster(260081).map(x => x.mapName).join("|")`), "Rion Dungeon Hollow", "Extreme Cockatrice moves to Rion Dungeon Hollow");
assertEqual(run(`nativeMapsForMonster(260065).map(x => x.mapName).join("|")`), "Rion Dungeon, Corridor", "Corridor Mekos gets its native map");
assertEqual(run(`nativeMapsForMonster(260074).map(x => x.mapName).join("|")`), "Rion Dungeon, Cursed Corridor", "Corridor Czechos gets Cursed Corridor");
assertEqual(run(`nativeMapsForMonster(260079)[0].hit.spawn_point_count`), 61, "native spawn point count is shown");
assertEqual(run(`nativeMapsForMonster(260079).length`), 1, "Rion native map is not duplicated across the two stores");
assertEqual(run(`DB.maps.filter(m => ["WORLD_RIONDUNGEON_01", "WORLD_RIONDUNGEON_02", "WORLD_RIONDUNGEON_03"].includes(m.world_key)).length`), 3, "three Rion maps are added to DB.maps");
assertEqual(run(`byId.map.get("map::WORLD_RIONDUNGEON_03").name_en`), "Rion Dungeon Hollow", "Rion Dungeon Hollow is a clickable map");
assertEqual(run(`mapStats(byId.map.get("map::WORLD_RIONDUNGEON_03")).native.monster_count`), 6, "Rion Dungeon Hollow map stats use the six native monsters");
assertEqual(run(`mapDisplayName(byId.map.get("map::WORLD_RIONDUNGEON_02"))`), "Rion Dungeon, Cursed Corridor", "Rion map display name is correct");
assertEqual(run(`buildMapMonsterRoster("WORLD_RIONDUNGEON_03").length`), 6, "Rion map detail roster has six monsters");
assert(run(`mapSearchText(byId.map.get("map::WORLD_RIONDUNGEON_03")).includes("extreme cockatrice")`), "map search finds Extreme Cockatrice on Rion Dungeon Hollow");
assert(run(`nativeMapsForMonster(260081)[0].mapId === "map::WORLD_RIONDUNGEON_03"`), "Extreme Cockatrice's native location links to the Rion Dungeon Hollow map");
const deadMeta = run(`({ ids: MAP_META["WORLD_DEADMANGROUND_01"].monster_ids, count: MAP_META["WORLD_DEADMANGROUND_01"].monster_count, zones: MAP_META["WORLD_DEADMANGROUND_01"].patch_zones.length, table: MAP_META["WORLD_DEADMANGROUND_01"].spawn_list_table, worldIds: Array.from(WORLD_MONSTER_IDS["WORLD_DEADMANGROUND_01"] || []) })`);
assert(deadMeta.ids.length === 20 && deadMeta.count === 20, "Land of the Dead metadata keeps its 20 native monsters");
assert(deadMeta.ids.every((id) => !(id >= 260079 && id <= 260084)), "Land of the Dead metadata no longer lists any Rion monster");
assert(deadMeta.zones === 0, "Land of the Dead metadata no longer carries the wrong map-5007 zones");
assert(!String(deadMeta.table).includes("5007"), "Land of the Dead metadata no longer points at MonsterSpawnListTable_5007");
assert(deadMeta.worldIds.length === 20 && deadMeta.worldIds.every((id) => !(id >= 260079 && id <= 260084)), "WORLD_MONSTER_IDS for Land of the Dead is scrubbed of Rion monsters");
assertEqual(run(`JSON.stringify(MONSTER_MAP_LOOKUP[260081].drops.slice().sort((a, b) => a - b))`), run(`JSON.stringify(byId.monster.get(260081).drops.slice().sort((a, b) => a - b))`), "legacy monster lookup drops match the corrected native drops");
assertEqual(run(`(MONSTER_MAP_LOOKUP[260081].inferred_locations || []).length`), 0, "wrong Land of the Dead inferred location is removed");
assert(run(`MONSTER_MAP_LOOKUP[260045].inferred_locations.some(l => l.world_key === "WORLD_DEADMANGROUND_02")`), "unrelated Land of the Dead inferred locations stay");
assertEqual(run(`monsterRegionInfo(byId.monster.get(260081)).areas.join("|")`), "Dungeon", "Rion monsters group under Dungeon region");
assert(run(`monsterSearchText(byId.monster.get(260081)).includes("rion dungeon hollow")`), "monster search finds Rion Dungeon Hollow");
assert(!run(`monsterSearchText(byId.monster.get(260081)).includes("land of the dead")`), "monster search no longer finds Land of the Dead for Extreme Cockatrice");
assert(run(`monsterCard(byId.monster.get(260081)).includes("Verified")`), "monster card shows Verified for native Rion spawn");
assert(!run(`monsterCard(byId.monster.get(260081)).includes("Inferred")`), "monster card no longer shows Inferred for Extreme Cockatrice");

// ---- 1b. Farm Finder rows - dry run ----
const farm81 = farmRow(260081);
assertEqual(farm81.drop_count, 20, "Farm Finder Extreme Cockatrice shows 20 drops");
assertEqual(farm81.maps.length, 1, "Farm Finder Extreme Cockatrice shows one native map");
assertEqual(farm81.maps[0].world_key, "WORLD_RIONDUNGEON_03", "Farm Finder Extreme Cockatrice map is Rion Dungeon Hollow");
assertEqual(farm81.maps[0].map_name, "Rion Dungeon Hollow", "Farm Finder map name is Rion Dungeon Hollow");
assertEqual(farm81.maps[0].spawn_points, 59, "Farm Finder map shows 59 spawn points");
assertEqual(farm81.maps[0].app_map_id, "map::WORLD_RIONDUNGEON_03", "Farm Finder map chip is clickable");
assert(farm81.drops.some((d) => d.id === 4070111005 && d.name === "Pioneer Support Ticket"), "Farm Finder drops include Pioneer Support Ticket");
assert(!farm81.drops.some((d) => d.id === 4070110703), "Farm Finder drops exclude Scout Page Promotion Scroll Piece");
assert(!run(`farmSearchText(farmRows().find(r => Number(r.id) === 260081)).includes("scout page promotion scroll piece")`), "Farm Finder search text excludes Scout Page Promotion Scroll Piece");
assert(!run(`farmSearchText(farmRows().find(r => Number(r.id) === 260081)).includes("land of the dead")`), "Farm Finder search text excludes Land of the Dead");
run(`farmLevel = 70; filters.search = "scout page promotion scroll piece"; _clearFilterCache();`);
assertEqual(run(`farmFilteredRows().filter(r => Number(r.id) >= 260065 && Number(r.id) <= 260084).length`), 0, "Lv 70 Farm Finder search for Scout Page Promotion Scroll Piece returns no Rion monsters");
run(`filters.search = "pioneer support ticket";`);
assertEqual(run(`farmFilteredRows().filter(r => Number(r.id) >= 260065 && Number(r.id) <= 260084).length`), 6, "Lv 70 Farm Finder search for Pioneer Support Ticket returns the six Hollow monsters");
run(`filters.search = "";`);
const farm81Html = run(`farmCard(farmRows().find(r => Number(r.id) === 260081))`);
const farm81Text = plain(farm81Html);
assert(farm81Text.includes("Rion Dungeon Hollow"), "Farm Finder card shows Rion Dungeon Hollow");
assert(farm81Text.includes("Drops 20"), "Farm Finder card shows Drops 20");
assert(farm81Text.includes("Pioneer Support Ticket"), "Farm Finder card shows Pioneer Support Ticket");
assert(!farm81Text.includes("Scout Page Promotion Scroll Piece"), "Farm Finder card excludes Scout Page Promotion Scroll Piece");
assert(!farm81Text.includes("Leon's"), "Farm Finder card excludes old Leon's box names");
// ---- 2. Drops and provenance ----
assertEqual(run(`byId.monster.get(260081).drops.length`), 20, "Extreme Cockatrice gets 20 native drops");
assertEqual(run(`byId.monster.get(260081).drop_source`), "native_rion_cDropTable", "Extreme Cockatrice drops use native Rion provenance");
assertEqual(run(`byId.monster.get(260081).drop_index`), 153, "Extreme Cockatrice drop index is 153");
assertEqual(run(`byId.monster.get(260081).drop_rates["4070111005"]`), 6, "Pioneer Support Ticket rate is 6%");
assertEqual(run(`byId.monster.get(260065).drops.length`), 12, "Corridor Mekos gets 12 native drops");
assertEqual(run(`byId.monster.get(260074).drops.length`), 18, "Corridor Czechos gets 18 native drops");
assert(!run(`byId.monster.get(260081).drops.includes(4070110703)`), "Scout Page Promotion Scroll Piece is no longer an Extreme Cockatrice drop");
assert(!run(`byId.monster.get(260080).drops.includes(4070110703)`), "Scout Page Promotion Scroll Piece is no longer a Rion Croc drop");
assert(!run(`byId.monster.get(260079).drops.includes(4070110703)`), "Scout Page Promotion Scroll Piece is no longer an Extreme Flame Cockatrice drop");
assertEqual(run(`byId.item.get(4070110703).drops_from.length`), 0, "Scout Page Promotion Scroll Piece has no drop sources");
assertEqual(run(`byId.item.get(4070110701).drops_from.length`), 0, "Normal Page Promotion Scroll Piece has no drop sources");
assertEqual(run(`byId.item.get(4070110702).drops_from.length`), 0, "Recruit Page Promotion Scroll Piece has no drop sources");
assertEqual(run(`byId.item.get(4070111005).name`), "Pioneer Support Ticket", "Pioneer Support Ticket is added");
assertEqual(run(`byId.item.get(4070111005).drops_from.length`), 20, "Pioneer Support Ticket lists all 20 Rion monsters");
assert(run(`byId.item.get(4070111005).drops_from.every(s => s.source_type === "native_rion_cDropTable" && s.rate === 6)`), "Pioneer sources carry native provenance and 6% rate");
assertEqual(run(`byId.item.get(4020713008).name_en`), "Rion's Valuable Material Bundle Box", "bundle box uses native Rion name");
assertEqual(run(`byId.item.get(4020713006).name_en`), "Rion's Ordinary Material Bundle Box", "ordinary box uses native Rion name");
assertEqual(run(`byId.item.get(4020713007).name_en`), "Rion's Rare Material Bundle Box", "rare box uses native Rion name");
assertEqual(run(`byId.item.get(4020713008).drops_from.map(s => s.id).sort((a,b) => a-b).join(",")`), "260079,260080,260081,260082,260083,260084", "Valuable box sources are exactly the six Hollow monsters");
assert(run(`byId.item.get(4070110703).drops_from.every(s => ![260079,260080,260081].includes(Number(s.id)))`), "no stale page-scroll source remains");
assert(run(`byId.item.get(4020713104).drops_from.every(s => !(Number(s.id) >= 260065 && Number(s.id) <= 260084))`), "no Rion monster remains on Leon's Ordinary Blueprint Bundle Box");
assert(run(`byId.item.get(4020713009).drops_from.every(s => ![260079,260081,260082,260084].includes(Number(s.id)))`), "Hollow monsters removed from Leon's Exclusive Material Bundle Box");
assert(run(`DB.items.every(it => !Array.isArray(it.drops_from) || it.drops_from.every((s, i, a) => s == null || s.id == null || a.findIndex(x => x && x.id === s.id) === i))`), "item drop source lists have no duplicate monster IDs");
assert(run(`DB.items.every(it => !Array.isArray(it.drops_from) || !it.drops_from.some(s => s && s.source_type === "native_rion_cDropTable") || it.total_sources === it.drops_from.length)`), "Rion item total_sources stay in sync");
assertEqual(run(`byId.item.get(4070110703).total_sources`), 0, "Scout item total_sources is updated to 0");
assertEqual(run(`byId.item.get(4020713009).total_sources`), run(`byId.item.get(4020713009).drops_from.length`), "Leon's Exclusive Material Bundle Box total_sources follows its reduced list");
assertEqual(run(`byId.item.get(4020713104).total_sources`), run(`byId.item.get(4020713104).drops_from.length`), "Leon's Ordinary Blueprint Bundle Box total_sources follows its reduced list");
assert(run(`isNativeDropSource("native_weekly_cDropTable") && isNativeDropSource("native_rion_cDropTable") && !isNativeDropSource("csv")`), "native provenance helper covers both native overlays");

// ---- 3. Item modal: Scout Page Promotion Scroll Piece ----
const scout = openItem(4070110703);
const scoutText = plain(scout);
assert(/Dropped by \(0\)/i.test(scoutText), "Scout item modal shows Dropped by (0)");
assert(scoutText.includes("No drop sources recorded."), "Scout item modal says no drop sources recorded");
assert(!scoutText.includes("Land of the Dead"), "Scout item modal no longer mentions Land of the Dead");
assert(!scoutText.includes("Extreme Cockatrice"), "Scout item modal no longer lists Extreme Cockatrice");

// ---- 4. Monster modal: Extreme Cockatrice ----
const cock = openMonster(260081);
const cockText = plain(cock);
assert(cockText.includes("Extreme Cockatrice"), "Extreme Cockatrice modal opens");
assert(cockText.includes("Rion Dungeon Hollow (Dungeon)"), "Extreme Cockatrice modal lists Rion Dungeon Hollow");
assert(!cockText.includes("Land of the Dead"), "Extreme Cockatrice modal no longer mentions Land of the Dead");
assert(/Native spawn/i.test(cockText), "Extreme Cockatrice shows Native spawn");
assert(/Loot drops \(20\)/i.test(cockText), "Extreme Cockatrice modal lists 20 drops");
assert(cockText.includes("Pioneer Support Ticket"), "Extreme Cockatrice drops include Pioneer Support Ticket");
assert(cockText.includes("Hatching Tonic"), "Extreme Cockatrice drops include Hatching Tonic");
assert(cockText.includes("Silver Bar"), "Extreme Cockatrice drops include Silver Bar");
assert(cockText.includes("Rion's Valuable Material Bundle Box"), "Extreme Cockatrice drops include Rion's Valuable Material Bundle Box");
assert(!cockText.includes("Scout Page Promotion Scroll Piece"), "Extreme Cockatrice modal no longer lists Scout Page Promotion Scroll Piece");
assert(!cockText.includes("Large HP Potion"), "Extreme Cockatrice modal no longer lists Large HP Potion");
assert(cock.includes("Native cDropTable"), "Extreme Cockatrice drops carry Native cDropTable badges");
assert(!cock.includes("Patch-Inferred Map Locations"), "Extreme Cockatrice modal has no Patch-Inferred block");

// ---- 5. Monster modal: Rion Croc and Corridor Mekos ----
const mergedCz = openMonster(260072, true);
const mergedCzText = plain(mergedCz);
assertEqual((mergedCzText.match(/Rion Dungeon, Cursed Corridor/g) || []).length, 1, "merged Corridor Czechos shows one map row");
assert(mergedCzText.includes("66 pts") && mergedCzText.includes("div 1, 2, 3, 4, 5, 6, 7, 8"), "merged Corridor Czechos merges both variants' spawn points and divisions");

const crocText = plain(openMonster(260080));
assert(crocText.includes("Rion Dungeon Hollow (Dungeon)"), "Rion Croc modal lists Rion Dungeon Hollow");
assert(!crocText.includes("Land of the Dead"), "Rion Croc modal no longer mentions Land of the Dead");
assert(/Loot drops \(20\)/i.test(crocText), "Rion Croc modal lists 20 drops");
assert(crocText.includes("Pioneer Support Ticket"), "Rion Croc drops include Pioneer Support Ticket");

const mekos = openMonster(260065);
const mekosText = plain(mekos);
assert(mekosText.includes("Rion Dungeon, Corridor (Dungeon)"), "Corridor Mekos modal lists Rion Dungeon, Corridor");
assert(/Loot drops \(12\)/i.test(mekosText), "Corridor Mekos modal lists 12 drops");
assert(mekosText.includes("Rion's Ordinary Material Bundle Box"), "Corridor Mekos drops include Rion's Ordinary Material Bundle Box");
assert(!mekosText.includes("Leon's Ordinary Material Bundle Box"), "Corridor Mekos no longer lists the old Leon box name");
assert(mekos.includes("Native cDropTable"), "Corridor Mekos drops carry Native cDropTable badges");

// ---- 6. Item modal: Pioneer Support Ticket ----
const ticket = openItem(4070111005);
const ticketText = plain(ticket);
assert(ticketText.includes("Pioneer Support Ticket"), "Pioneer Support Ticket modal opens");
assert(/Dropped by \(20\)/i.test(ticketText), "Pioneer Support Ticket modal lists 20 drop sources");
assert(ticketText.includes("Rion Dungeon, Corridor (Dungeon)"), "Pioneer Support Ticket modal lists Rion Dungeon, Corridor");
assert(ticketText.includes("Rion Dungeon Hollow (Dungeon)"), "Pioneer Support Ticket modal lists Rion Dungeon Hollow");
assert(!ticketText.includes("Land of the Dead"), "Pioneer Support Ticket modal no longer mentions Land of the Dead");
assert(ticketText.includes("6%") && ticket.includes("Native cDropTable"), "Pioneer Support Ticket shows 6% and Native cDropTable");
assert(/Native spawn/i.test(ticketText), "Pioneer Support Ticket sources show Native spawn");
assertEqual(run(`byId.item.get(4070111005).total_sources`), 20, "Pioneer Support Ticket total_sources is 20");

// ---- 7. Item modal: Rion's Valuable Material Bundle Box ----
const box = openItem(4020713008);
const boxText = plain(box);
assert(boxText.includes("Rion's Valuable Material Bundle Box"), "Valuable box modal uses native name");
assert(/Dropped by \(6\)/i.test(boxText), "Valuable box modal lists 6 drop sources");
assert(!boxText.includes("Leon's"), "Valuable box modal no longer uses the old Leon name");
assert(boxText.includes("Rion Dungeon Hollow (Dungeon)"), "Valuable box modal lists Rion Dungeon Hollow");
const rareBox = openItem(4020713007);
const rareBoxText = plain(rareBox);
assert(rareBox.includes("ID 260072") && rareBox.includes("ID 260074"), "duplicate-named Corridor Czechos drop rows show their monster IDs");
assert(box.includes("0.5212%") && box.includes("Native cDropTable"), "Valuable box shows native rate badge");

console.log(`\nRion Dungeon audit UI tests: ${passed} passed, ${failed} failed`);
if (failed) process.exit(1);
