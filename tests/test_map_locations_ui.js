// Behavior tests for map exits, zone points and the map back button.
// Run: node tests/test_map_locations_ui.js
"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ROOT = path.join(__dirname, "..");
const APP_JS = path.join(ROOT, "static", "js", "app.js");
const SEARCH_JS = path.join(ROOT, "static", "js", "search.js");
const CSS = fs.readFileSync(path.join(ROOT, "static", "css", "styles.css"), "utf8") + "\n" + fs.readFileSync(path.join(ROOT, "static", "css", "touch.css"), "utf8");
const INDEX_HTML = fs.readFileSync(path.join(ROOT, "static", "index.html"), "utf8");
const gem = JSON.parse(fs.readFileSync(path.join(ROOT, "data", "gem_loot_finder.json"), "utf8"));
const mm = JSON.parse(fs.readFileSync(path.join(ROOT, "data", "monster_map_complete.json"), "utf8"));
const regions = JSON.parse(fs.readFileSync(path.join(ROOT, "data", "map_spawn_regions.json"), "utf8"));
const zoneArt = JSON.parse(fs.readFileSync(path.join(ROOT, "static", "images", "maps", "zone_maps.json"), "utf8"));
const bossPayload = JSON.parse(fs.readFileSync(path.join(ROOT, "data", "research", "k88_field_bosses_pipeline", "web", "k88_field_bosses_web.json"), "utf8"));
const farmPayload = JSON.parse(fs.readFileSync(path.join(ROOT, "data", "research", "k87_farm_finder_pipeline", "web", "k87_farm_finder_web.json"), "utf8"));
const locations = JSON.parse(fs.readFileSync(path.join(ROOT, "data", "map_locations.json"), "utf8"));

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
  __gem: gem, __mm: mm, __regions: regions, __zoneArt: zoneArt,
  __bossPayload: bossPayload, __farmPayload: farmPayload, __locations: locations,
  __capture(html, panelClass) { capturedModal = { html: String(html), panelClass: String(panelClass || "") }; },
};
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(APP_JS, "utf8"), sandbox, { filename: "static/js/app.js" });
vm.runInContext(fs.readFileSync(SEARCH_JS, "utf8"), sandbox, { filename: "static/js/search.js" });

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
  DB.items = __gem.items || [];
  DB.monsters = __gem.monsters || [];
  DB.maps = __gem.maps || [];
  DB.monster_codex = __gem.monster_codex || [];
  DB.fieldBosses = __bossPayload;
  DB.farmFinder = __farmPayload;
  DB.items.forEach((x) => { if (x.name == null) x.name = x.name_en || ""; byId.item.set(x.id, x); });
  DB.monsters.forEach((x) => { if (x.name == null) x.name = x.name_en || ""; byId.monster.set(x.id, x); });
  DB.maps.forEach((x) => {
    if (x.name == null) x.name = x.name_en || "";
    if (x.area == null) x.area = x.area_en || "";
    byId.map.set(x.id, x);
    if (x.world_key) GEM_MAP_BY_WK.set(x.world_key, x);
  });
  monsterView = dedupeMonsters();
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
    const monsterIds = (map.monster_ids || []).map(Number);
    MAP_META[map.world_key] = {
      world_key: map.world_key,
      no_monsters: map.no_monsters === true,
      classification: map.classification || "",
      map_name_en: map.map_name_en || "",
      area_name_en: map.area_name_en || "",
      display_name: map.display_name || "",
      monster_ids: monsterIds,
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
  _buildSearchIndexes();
  buildSearchIndex();
  openModal = function(html, panelClass) { __capture(html, panelClass); };
`);

function openMapDetail(worldKey) {
  capturedModal = { html: "", panelClass: "" };
  run(`openMap(DB.maps.find((m) => m.world_key === ${JSON.stringify(worldKey)}).id)`);
  return capturedModal;
}
function clickAction(actName, attrs) {
  const act = Object.assign({ "data-act": actName }, attrs || {});
  run(`onClickDelegate({ target: { closest: (sel) => {
    if (sel === "[data-close]") return null;
    if (sel === "[data-act]") return { getAttribute: (k) => (${JSON.stringify(act)}[k] != null ? ${JSON.stringify(act)}[k] : null) };
    return null;
  } } });`);
  return capturedModal;
}
function exitButtonHtml(html, destId) {
  const marker = `class="map-exit-btn" data-act="map-exit" data-id="${destId}"`;
  const at = html.indexOf(marker);
  if (at < 0) return "";
  const start = html.lastIndexOf("<button", at);
  const end = html.indexOf("</button>", at);
  return start >= 0 && end > start ? html.slice(start, end + 9) : "";
}

// ---- 1. Exported data ----
const maps = locations.maps || {};
const appWorldKeys = new Set((gem.maps || []).map((m) => m.world_key).filter(Boolean));
const allExits = Object.values(maps).flatMap((m) => (m.exits || []).map((e) => Object.assign({ from: m.world_key }, e)));
const allWaypoints = Object.values(maps).flatMap((m) => m.waypoints || []);

assertEqual(locations.schema, "gem_index.map_locations.v1", "map locations export uses the documented schema");
assertEqual(locations.summary.maps_exported, Object.keys(maps).length, "summary map count matches the exported maps");
assertEqual(locations.summary.exits_exported, allExits.length, "summary exit count matches exported exits");
assertEqual(locations.summary.waypoints_exported, allWaypoints.length, "summary waypoint count matches exported waypoints");
assertEqual(allExits.length, 82, "82 visible map exits are exported");
assertEqual(allWaypoints.length, 129, "129 named zone points are exported");
assertEqual(allExits.filter((e) => e.quest_required).length, 3, "exactly three exits are marked quest required");
assert(allExits.every((e) => appWorldKeys.has(e.to_world_key)), "every exported exit points to a map page that exists in the app");
assert(allExits.every((e) => e.to_world_key !== e.from), "no exported exit links a map to itself");
assert(allExits.every((e) => !e.to_world_key.startsWith("WORLD_QUEST")), "hidden scripted portals to quest maps are not exported as exits");
assert(allExits.every((e) => e.to_name_en && e.to_title_key && e.to_map_index > 0), "every exit carries a destination name, title key and map index");
assert(allExits.every((e) => [e.req_family_level, e.req_battle_power, e.req_quest_index, e.cost_money, e.cost_item_index, e.cost_item_count].every((v) => Number.isInteger(v) && v >= 0)), "every exit carries every native gate and cost field as a non-negative integer");
assert(allExits.every((e) => ["pos_x", "pos_z", "map_px", "map_py"].every((k) => typeof e[k] === "number" && Number.isFinite(e[k]))), "every exit carries its world position and a 512 map pixel");
assert(allExits.every((e) => e.map_px >= 0 && e.map_px <= 512 && e.map_py >= 0 && e.map_py <= 512), "every exit map pixel lies inside the 512x512 zone map image");
assert(allWaypoints.every((w) => ["pos_x", "pos_z", "map_px", "map_py"].every((k) => typeof w[k] === "number" && Number.isFinite(w[k]))), "every zone point carries its world position and a 512 map pixel");
assert(allWaypoints.every((w) => w.map_px >= 0 && w.map_px <= 512 && w.map_py >= 0 && w.map_py <= 512), "every zone point map pixel lies inside the 512x512 zone map image");
assert(allExits.every((e) => e.quest_required ? e.req_quest_index > 0 : (e.req_family_level === 0 && e.req_battle_power === 0 && e.req_quest_index === 0 && e.cost_money === 0 && e.cost_item_index === 0 && e.cost_item_count === 0)), "quest exits carry a quest index and no other native gate or cost is set on this build");
assertEqual(locations.summary.non_quest_gated_exits, 0, "summary reports zero non-quest gated exits on this build");
assert(allWaypoints.every((w) => w.name_en && Number.isFinite(w.price) && w.price >= 0), "every zone point has a name and a non-negative price");
const duplicateWaypoints = Object.values(maps).flatMap((m) => {
  const names = (m.waypoints || []).map((w) => w.name_en.toLowerCase());
  return names.filter((n, i) => names.indexOf(n) !== i);
});
assertEqual(duplicateWaypoints.length, 0, "a map never lists the same zone point name twice");
const duplicateExits = Object.values(maps).flatMap((m) => {
  const keys = (m.exits || []).map((e) => e.to_world_key);
  return keys.filter((k, i) => keys.indexOf(k) !== i);
});
assertEqual(duplicateExits.length, 0, "a map never lists the same exit destination twice");

const thueringenwald = maps.WORLD_AUCHBATTLE_01;
assert(thueringenwald && thueringenwald.map_index === 33 && thueringenwald.title_key === "MAP_NAME_33", "Thueringenwald maps to native map 33 / MAP_NAME_33");
assertEqual(JSON.stringify(thueringenwald.exits.map((e) => [e.portal_index, e.to_map_index, e.to_world_key, e.to_title_key, e.to_name_en, e.quest_required])),
  JSON.stringify([[66, 29, "WORLD_AUCHFIELD_01", "MAP_NAME_29", "Thueringen Lakeside", false]]),
  "Thueringenwald has one visible exit, to Thueringen Lakeside (portal 66 -> 65)");
assertEqual(JSON.stringify(thueringenwald.waypoints.map((w) => [w.name_en, w.price])),
  JSON.stringify([["Thueringen Lakeside Entrance", 4300], ["Thueringenwald Center", 4300], ["Steep Road", 4300]]),
  "Thueringenwald zone points match the in-game Zone list names and fees");
const lakeside = maps.WORLD_AUCHFIELD_01;
assertEqual(JSON.stringify(lakeside.exits.map((e) => e.to_world_key)),
  JSON.stringify(["WORLD_PORTOBELLOBATTLE_01", "WORLD_AUCHCITY_01", "WORLD_AUCHBATTLE2_01", "WORLD_AUCHBATTLE_01", "WORLD_AUCHBATTLE3_01"]),
  "Thueringen Lakeside exits match the five native portal links");
assertEqual(JSON.stringify(lakeside.waypoints.map((w) => w.name_en)),
  JSON.stringify(["Porto Bello Ruins", "El Lago de Tres Hermanas Bridge", "City of Auch Entrance"]),
  "Thueringen Lakeside zone point names are decoded from the localization table");
assert(thueringenwald.exits.every((e) => lakeside.exits.some((b) => b.to_world_key === thueringenwald.world_key)) &&
  lakeside.exits.some((e) => e.to_world_key === "WORLD_AUCHBATTLE_01") && lakeside.exits.every((e) => e.quest_required === false),
  "Thueringen Lakeside links back to Thueringenwald without a quest gate");
const gated = allExits.filter((e) => e.quest_required);
assertEqual(JSON.stringify(gated.map((e) => [e.from, e.to_world_key]).sort()),
  JSON.stringify([
    ["WORLD_ALQUELTMOREZABATTLE_01", "WORLD_TETRABATTLE2_01"],
    ["WORLD_PORTOBELLOBATTLE_01", "WORLD_AUCHFIELD_01"],
    ["WORLD_TORSCHEDUNGEON2_01", "WORLD_TORSCHELAB_01"],
  ]),
  "quest-gated exits come from the three native portal links with a quest requirement");

// ---- 2. Map detail Connections section ----
const lakesideId = run(`GEM_MAP_BY_WK.get("WORLD_AUCHFIELD_01").id`);
const cityId = run(`GEM_MAP_BY_WK.get("WORLD_AUCHCITY_01").id`);
const twId = run(`GEM_MAP_BY_WK.get("WORLD_AUCHBATTLE_01").id`);
const twDetail = openMapDetail("WORLD_AUCHBATTLE_01");
const twHtml = twDetail.html;
const twText = plain(twHtml);
assert(twHtml.includes('<div class="m-title" tabindex="-1">Thueringenwald'), "map title is a programmatic focus target for exit and Back hops");
assert(twHtml.includes('<details class="k50-collapsible-section map-connections" id="map-connections" open>'), "map detail shows an open Connections section");
assert(twHtml.includes('data-act="map-jump" data-target="map-connections" aria-controls="map-connections">Connections</button>'), "jump bar has a Connections control");
assert(twHtml.includes("Exits (1)") && twHtml.includes("Zone points (3)"), "Connections lists exit and zone point counts");
assert(exitButtonHtml(twHtml, lakesideId).includes("Thueringen Lakeside") && exitButtonHtml(twHtml, lakesideId).includes("→"), "the Thueringen Lakeside exit is a button with the destination name and arrow");
assert(exitButtonHtml(twHtml, lakesideId).includes('title="Open the Thueringen Lakeside map"'), "the exit button names the destination in its title");
assert(twText.includes("Thueringen Lakeside Entrance") && twText.includes("Thueringenwald Center") && twText.includes("Steep Road"), "Thueringenwald zone points use the in-game names");
assertEqual((twHtml.match(/class="map-waypoint-fee">Fee 4,300</g) || []).length, 3, "Thueringenwald zone points show the 4,300 travel fee");
assert(!twHtml.includes("map-exit-quest") && !twHtml.includes("Quest required"), "plain exits carry no quest badge");
assert(!twHtml.includes("map-back-btn") && !twHtml.includes("← Back to"), "a map opened from the list has no Back button");
assert(twHtml.indexOf('id="map-connections"') > twHtml.indexOf('class="map-detail-main"') && twHtml.indexOf('id="map-connections"') < twHtml.indexOf('id="map-monsters-section"'), "Connections sits at the top of the map detail column before the monster list");

// ---- 2b. Exits and zone points drawn on the map ----
assert(twHtml.includes('<div class="map-marker-layer"><div class="map-marker-frame">'), "the map preview draws the marker layer on the zone map");
assert(twHtml.indexOf('id="map-spawn-overlay"') >= 0 && twHtml.indexOf('id="map-spawn-overlay"') < twHtml.indexOf('class="map-marker-layer"'), "the marker layer sits inside the map preview overlay");
const twExitAt = twHtml.indexOf('class="map-loc-marker map-loc-marker--exit');
const twExitTag = twExitAt >= 0 ? twHtml.slice(twHtml.lastIndexOf("<button", twExitAt), twHtml.indexOf(">", twExitAt) + 1) : "";
assert(twExitTag.includes(`data-act="map-exit" data-id="${lakesideId}"`), "the exit marker on the map opens the linked map");
assert(twExitTag.includes('data-map-px="300.18"') && twExitTag.includes('data-map-py="17.76"'), "the Thueringen Lakeside exit marker uses its projected portal pixel");
assert(twExitTag.includes('data-tip="Exit to Thueringen Lakeside"') && twExitTag.includes('aria-label="Exit to Thueringen Lakeside"'), "the exit marker names its destination");
assert(twExitTag.includes('style="left:clamp(15px, 58.63%, calc(100% - 15px));top:clamp(15px, 3.47%, calc(100% - 15px))"'), "the exit marker position is clamped inside the map edges");
assertEqual((twHtml.match(/class="map-loc-marker map-loc-marker--waypoint/g) || []).length, 3, "all three Thueringenwald zone points have a marker on the map");
assert(twHtml.includes('data-tip="Zone point: Thueringen Lakeside Entrance · Fee 4,300"') && twHtml.includes('data-tip="Zone point: Thueringenwald Center · Fee 4,300"') && twHtml.includes('data-tip="Zone point: Steep Road · Fee 4,300"'), "zone point markers name the point and its fee");
assert(twHtml.includes('<button type="button" class="map-loc-marker map-loc-marker--waypoint"') && twHtml.includes('aria-expanded="false" data-act="map-waypoint" data-wp="0"'), "zone point markers are native buttons that open their detail card");
assertEqual((twHtml.match(/class="map-waypoint-btn" data-act="map-waypoint"/g) || []).length, 3, "all three Connections-list zone points are buttons for the same selection");
assert(twHtml.includes('id="map-waypoint-card" role="status" aria-live="polite" hidden'), "the map preview carries a hidden zone point detail card");
assert(twHtml.includes('aria-expanded="false" aria-controls="map-waypoint-card"'), "Connections-list zone point buttons report their expanded state and control the card");
assert(twHtml.includes('class="map-loc-legend"') && twHtml.includes("Exit (1)") && twHtml.includes("Zone points (3)"), "the map legend explains the exit and zone point markers");
assert(twHtml.includes('id="map-loc-hint"') && twHtml.includes("Select an exit marker to open its map."), "the legend carries a marker hint");
assert(twHtml.indexOf('class="map-marker-layer"') < twHtml.indexOf('class="map-loc-legend"') && twHtml.indexOf('class="map-loc-legend"') < twHtml.indexOf('class="map-marker-head"'), "the marker legend sits directly below the map preview");

const lakesideDetail = openMapDetail("WORLD_AUCHFIELD_01");
const lakesideHtml = lakesideDetail.html;
assert(lakesideHtml.includes("Exits (5)") && lakesideHtml.includes("Zone points (3)"), "Thueringen Lakeside lists five exits and three zone points");
assertEqual((lakesideHtml.match(/class="map-loc-marker map-loc-marker--exit/g) || []).length, 5, "all five Thueringen Lakeside exits have a marker on the map");
assert(lakesideHtml.includes('data-tip="Exit to Porto Bello, Deserted Quay"') && lakesideHtml.includes('data-map-px="492.96"'), "a marker near the right map edge keeps its native map pixel");
assert(lakesideHtml.includes('onerror="mapArtError(this)"'), "a map image error uses the map art handler that hides markers");
const lakesideExitButtons = lakesideHtml.match(/class="map-exit-btn"/g) || [];
assertEqual(lakesideExitButtons.length, 5, "all five Thueringen Lakeside exits are clickable buttons");
assertEqual((lakesideHtml.match(/data-act="map-exit"/g) || []).length, 10, "the five exits also have five clickable markers on the map");
for (const wk of ["WORLD_PORTOBELLOBATTLE_01", "WORLD_AUCHCITY_01", "WORLD_AUCHBATTLE2_01", "WORLD_AUCHBATTLE_01", "WORLD_AUCHBATTLE3_01"]) {
  const destId = run(`GEM_MAP_BY_WK.get(${JSON.stringify(wk)}).id`);
  assert(Boolean(exitButtonHtml(lakesideHtml, destId)), "Thueringen Lakeside has a clickable exit to " + wk);
}

const cityDetail = openMapDetail("WORLD_AUCHCITY_01");
assert(cityDetail.html.includes("Zone points (1)") && cityDetail.html.includes("City of Auch Square") && cityDetail.html.includes("Free"), "a zero-price zone point is labelled Free");
assert(cityDetail.html.includes("Exits (1)") && Boolean(exitButtonHtml(cityDetail.html, lakesideId)), "City of Auch links back to Thueringen Lakeside");
assert(cityDetail.html.includes('data-tip="Exit to Thueringen Lakeside"') && cityDetail.html.includes("Exit (1)") && cityDetail.html.includes("Zone point (1)"), "City of Auch draws its exit and zone point markers");

const questMap = openMapDetail("WORLD_PORTOBELLOBATTLE_01");
const questButton = exitButtonHtml(questMap.html, lakesideId);
assert(questMap.html.includes("Quest required") && questButton.includes("map-exit-quest") && questButton.includes("Quest required"), "a quest-gated exit shows a Quest required badge inside its button");
assert(questButton.includes("Thueringen Lakeside"), "the quest-gated exit names its destination");
assert(questMap.html.includes('data-tip="Exit to Thueringen Lakeside · Quest required"'), "a quest-gated exit marker shows the quest requirement in its label");

// ---- 2b. Field boss minimap icon markers ----
const FIELD_BOSS_ICON = path.join(ROOT, "static", "images", "maps", "marker_field_boss.webp");
assert(fs.existsSync(FIELD_BOSS_ICON), "the Field boss map marker icon file exists");
const fieldBossIconBuf = fs.readFileSync(FIELD_BOSS_ICON);
function webpSize(buf) {
  let offset = 12;
  while (offset + 8 <= buf.length) {
    const fourcc = buf.toString("ascii", offset, offset + 4);
    const size = buf.readUInt32LE(offset + 4);
    const dataOffset = offset + 8;
    if (fourcc === "VP8X") return [1 + buf.readUIntLE(dataOffset + 4, 3), 1 + buf.readUIntLE(dataOffset + 7, 3)];
    if (fourcc === "VP8 ") return [buf.readUInt16LE(dataOffset + 6) & 0x3fff, buf.readUInt16LE(dataOffset + 8) & 0x3fff];
    if (fourcc === "VP8L") {
      const bits = buf.readUInt32LE(dataOffset + 1);
      return [(bits & 0x3fff) + 1, ((bits >> 14) & 0x3fff) + 1];
    }
    offset = dataOffset + size + (size & 1);
  }
  return [0, 0];
}
const fieldBossIconSize = webpSize(fieldBossIconBuf);
assert(fieldBossIconBuf.slice(0, 4).toString("ascii") === "RIFF" && fieldBossIconBuf.slice(8, 12).toString("ascii") === "WEBP" && fieldBossIconSize[0] === 60 && fieldBossIconSize[1] === 60, "the Field boss marker icon is the 60x60 SPR_Icon_FieldBoss sprite extract");
const hillMapDetail = openMapDetail("WORLD_REBOLDOEUXBATTLE4_01");
assert(hillMapDetail.html.includes('class="map-loc-marker map-loc-marker--fieldboss map-loc-marker--offland"'), "the Hill Giant spawn point draws the Field boss icon with a dashed off-land style");
assert(hillMapDetail.html.includes('src="static/images/maps/marker_field_boss.webp"') && hillMapDetail.html.includes('alt="" width="60" height="60"'), "the Field boss marker uses the minimap monster icon");
assert(hillMapDetail.html.includes('data-act="monster" data-id="220001"'), "clicking a Field boss marker opens the boss monster");
assert(hillMapDetail.html.includes('data-map-px="121.63"') && hillMapDetail.html.includes('data-map-py="386.01"'), "the Field boss marker keeps its true native map pixel");
assert(hillMapDetail.html.includes('data-tip="Field boss: Hill Giant · Lv 13 · div 49 · projected position off visible map art"'), "an off-land Field boss marker says its projected position is off visible map art");
assert(hillMapDetail.html.includes("Field boss (1)") && hillMapDetail.html.includes("map-loc-legend-icon--fieldboss") && hillMapDetail.html.includes("Monster icon = Field boss spawn point."), "the map legend explains the Field boss monster icon");
const muertosMapDetail = openMapDetail("WORLD_LOSTOLDOSBATTLE_01");
const muertosAt = muertosMapDetail.html.indexOf('data-tip="Field boss: Muertos Chief');
const muertosTag = muertosAt >= 0 ? muertosMapDetail.html.slice(muertosMapDetail.html.lastIndexOf("<", muertosAt), muertosMapDetail.html.indexOf(">", muertosAt) + 1) : "";
assert(muertosTag.startsWith("<button") && muertosTag.includes("map-loc-marker--fieldboss") && !muertosTag.includes("map-loc-marker--offland"), "an on-land Field boss spawn point draws a solid Field boss marker");
assert(muertosMapDetail.html.includes('data-tip="Field boss: Muertos Chief · Lv 90 · div 22"'), "the Field boss marker names the boss, level and division");
const noBossMapDetail = openMapDetail("WORLD_AUCHCITY_01");
assert(!noBossMapDetail.html.includes("map-loc-marker--fieldboss") && !noBossMapDetail.html.includes("map-loc-legend-icon--fieldboss"), "a map without a Field boss draws no Field boss marker or legend item");

// ---- 3. Clicking exits and the Back button ----
const titleFocus = { calls: 0, focus() { titleFocus.calls++; } };
elements["modal-panel"].querySelector = (sel) => (sel === ".m-title" ? titleFocus : null);
run(`openMap(${JSON.stringify(twId)})`);
assertEqual(titleFocus.calls, 0, "a map opened from the list does not move focus to the map title");
const atLakeside = clickAction("map-exit", { "data-id": lakesideId });
assert(atLakeside.html.includes("Thueringen Lakeside") && atLakeside.html.includes("Exits (5)"), "clicking the exit opens the destination map page in the same panel");
assert(atLakeside.html.includes('data-act="map-back"') && atLakeside.html.includes("← Back to Thueringenwald"), "the destination map shows a Back button naming the previous map");
assertEqual(titleFocus.calls, 1, "opening a map through an exit moves focus to the new map title");
const atCity = clickAction("map-exit", { "data-id": cityId });
assert(atCity.html.includes("City of Auch") && atCity.html.includes("← Back to Thueringen Lakeside"), "a second exit hop shows a Back button to the previous map");
assertEqual(titleFocus.calls, 2, "each exit hop moves focus to the newly opened map title");
const backOne = clickAction("map-back", {});
assert(backOne.html.includes("Thueringen Lakeside") && backOne.html.includes("← Back to Thueringenwald"), "Back returns one map and keeps the earlier map on the trail");
assertEqual(titleFocus.calls, 3, "Back moves focus to the map title it returns to");
const backTwo = clickAction("map-back", {});
assert(backTwo.html.includes("Thueringenwald") && !backTwo.html.includes("← Back to"), "Back at the first map removes the Back button");

const reopenedFromList = openMapDetail("WORLD_AUCHCITY_01");
assert(!reopenedFromList.html.includes("← Back to"), "opening a map from the list resets the Back trail");

run(`openMap(${JSON.stringify(twId)})`);
clickAction("map-exit", { "data-id": lakesideId });
elements["modal"].hidden = false;
run(`closeModal()`);
const afterClose = openMapDetail("WORLD_AUCHCITY_01");
assert(!afterClose.html.includes("← Back to"), "closing the map panel clears the Back trail");

// ---- 4. Honest fallbacks ----
run(`(() => {
  MAP_LOCATIONS.__TEST__ = { world_key: "__TEST__", exits: [
    { to_world_key: "WORLD_NOT_A_REAL_MAP", to_name_en: "Nowhere Land", quest_required: false },
    { to_world_key: "WORLD_AUCHFIELD_01", to_name_en: "Thueringen Lakeside", quest_required: true },
    { to_world_key: "WORLD_AUCHCITY_01", to_name_en: "City of Auch", quest_required: false,
      req_family_level: 5, req_battle_power: 1200, cost_money: 1000, cost_item_count: 2 },
  ], waypoints: [] };
})()`);
const fallbackHtml = run(`mapConnectionsHtml("__TEST__")`);
assert(fallbackHtml.includes("Exits (3)") && fallbackHtml.includes("map-exit-plain") && fallbackHtml.includes("Nowhere Land"), "an exit without an app map page stays as plain text");
assert(!fallbackHtml.includes("Zone points ("), "a map with no zone points hides the zone points group");
assert(!exitButtonHtml(fallbackHtml, "WORLD_NOT_A_REAL_MAP").includes("<button"), "a missing destination is never rendered as a dead button");
assert(fallbackHtml.includes("Quest required") && fallbackHtml.includes("map-exit-plain"), "a quest badge is kept on a plain-text exit");
const gateButton = exitButtonHtml(fallbackHtml, cityId);
assert(gateButton.includes("map-exit-gate") && gateButton.includes("Family Lv 5") && gateButton.includes("Battle Power 1,200") && gateButton.includes("Cost 1,000") && gateButton.includes("Item cost ×2"), "non-quest link gates and costs render as badges on the exit");
assert(!gateButton.includes("Quest required"), "a non-quest gated exit does not claim a quest requirement");
run(`delete MAP_LOCATIONS.__TEST__`);

// Marker fallbacks: a missing destination stays plain; zone points nudge aside; no art hides markers.
run(`MAP_LOCATIONS.__TEST_MARKER__ = { world_key: "__TEST_MARKER__", exits: [
  { to_world_key: "WORLD_NOT_A_REAL_MAP", to_name_en: "Nowhere Land", quest_required: false, map_px: 256, map_py: 128 },
  { to_world_key: "WORLD_AUCHFIELD_01", to_name_en: "Thueringen Lakeside", quest_required: false, map_px: 100, map_py: 100 },
], waypoints: [
  { name_en: "Test Point", price: 0, map_px: 110, map_py: 100 },
  { name_en: "Off-map Point", price: 0, map_px: 400, map_py: 480 },
] }`);
const testOverlay = run(`mapMarkerOverlayHtml("__TEST_MARKER__")`);
assertEqual(testOverlay.count, 4, "the marker overlay counts exits and zone points");
assertEqual(testOverlay.exitCount, 2, "the marker overlay counts exit markers");
assertEqual(testOverlay.waypointCount, 2, "the marker overlay counts zone point markers");
assertEqual(testOverlay.movedCount, 1, "the marker overlay counts markers moved aside");
assert(testOverlay.html.includes("map-loc-marker--static") && testOverlay.html.includes('aria-label="Exit to Nowhere Land"') && testOverlay.html.includes("<span class=\"map-loc-marker map-loc-marker--exit"), "an exit marker without a map page stays a plain marker");
assert(testOverlay.html.includes(`data-id="${lakesideId}"`) && testOverlay.html.includes("<button"), "an exit marker with a map page is a button");
assert(testOverlay.html.includes('data-tip="Zone point: Test Point · Free"'), "a free zone point marker shows Free in its label");
const tpAt = testOverlay.html.indexOf('data-tip="Zone point: Test Point');
const tpTag = testOverlay.html.slice(testOverlay.html.lastIndexOf("<", tpAt), testOverlay.html.indexOf(">", tpAt) + 1);
assert(tpTag.startsWith("<button") && tpTag.includes('data-act="map-waypoint"'), "a zone point marker on the map is a button, not a plain marker");
assert(tpTag.includes('data-map-px="110"') && tpTag.includes('data-map-py="100"'), "a zone point marker keeps its true map pixel in data attributes");
assert(!tpTag.includes("21.48%") && tpTag.includes("33.20%"), "a zone point marker next to an exit is nudged aside so both stay visible");
assert(tpTag.includes("left:clamp(15px, "), "a nudged zone point marker still clamps inside the map edges");
assert(testOverlay.html.includes('<svg class="map-loc-links" viewBox="0 0 512 512" preserveAspectRatio="xMidYMid meet" aria-hidden="true">') && testOverlay.html.includes('<line x1="110.00" y1="100.00" x2="170.00" y2="100.00"/><circle cx="110.00" cy="100.00" r="3"/>'), "a moved marker gets a dashed line back to its true map pixel");
run(`delete MAP_LOCATIONS.__TEST_MARKER__`);

const artErrLayer = { style: {} };
const artErrLegend = { style: {} };
const artErrCard = { style: {}, hidden: false, innerHTML: "open card" };
let artErrInserted = "";
const artErrImg = {
  style: { display: "block" },
  insertAdjacentHTML(pos, html) { artErrInserted = html; },
  closest(sel) {
    if (sel === ".map-artbox") return { querySelector: (q) => (q === ".map-marker-layer" ? artErrLayer : null) };
    if (sel === ".map-preview-panel") return { querySelector: (q) => (q === ".map-loc-legend" ? artErrLegend : q === "#map-waypoint-card" ? artErrCard : null) };
    return null;
  },
};
sandbox.__artErrImg = artErrImg;
run(`mapArtError(__artErrImg)`);
assert(artErrImg.style.display === "none" && artErrInserted.includes("Map preview unavailable") && artErrLayer.style.display === "none" && artErrLegend.style.display === "none", "a failed map image hides the markers and legend with the art");
assert(artErrCard.style.display === "none" && artErrCard.hidden === true && artErrCard.innerHTML === "", "a failed map image also hides and clears the zone point card");

const hintEl = makeEl("map-loc-hint");
hintEl.setAttribute("data-default", "Positions from native map tables. Select an exit marker to open its map.");
hintEl.textContent = "Positions from native map tables. Select an exit marker to open its map.";
elements["map-loc-hint"] = hintEl;
run(`updateMapLocHint({ closest: (sel) => (sel === ".map-loc-marker" ? { getAttribute: (k) => (k === "data-tip" ? "Zone point: Thueringenwald Center · Fee 4,300" : null) } : null) }, false);`);
assertEqual(hintEl.textContent, "Zone point: Thueringenwald Center · Fee 4,300", "hovering or focusing a marker shows its label in the legend hint");
run(`updateMapLocHint(null, true);`);
assertEqual(hintEl.textContent, "Positions from native map tables. Select an exit marker to open its map.", "leaving a marker restores the legend hint");

// ---- 3c. Zone point selection card (markers and Connections list) ----
const wpOverlay = makeEl("map-spawn-overlay");
wpOverlay.setAttribute("data-world-key", "WORLD_AUCHBATTLE_01");
elements["map-spawn-overlay"] = wpOverlay;
const wpCard = makeEl("map-waypoint-card");
wpCard.hidden = true;
elements["map-waypoint-card"] = wpCard;
function waypointMarker(wp, tip) {
  const m = makeEl("wp-marker-" + wp);
  m.classList.add("map-loc-marker");
  m.classList.add("map-loc-marker--waypoint");
  m.setAttribute("data-wp", String(wp));
  m.setAttribute("data-tip", tip);
  m.setAttribute("aria-expanded", "false");
  return m;
}
const wpMarker0 = waypointMarker(0, "Zone point: Thueringen Lakeside Entrance · Fee 4,300");
const wpMarker1 = waypointMarker(1, "Zone point: Thueringenwald Center · Fee 4,300");
const wpMarkers = [wpMarker0, wpMarker1];
sandbox.__wpMarkers = wpMarkers;
const wpListBtn = makeEl("wp-list-1");
wpListBtn.classList.add("map-waypoint-btn");
wpListBtn.setAttribute("data-wp", "1");
wpListBtn.setAttribute("aria-expanded", "false");
sandbox.__wpListBtn = wpListBtn;
const originalQsa = sandbox.document.querySelectorAll;
const originalQs = sandbox.document.querySelector;
sandbox.document.querySelectorAll = (sel) => {
  if (sel === "#map-spawn-overlay .map-loc-marker--waypoint") return wpMarkers;
  if (sel === ".map-waypoint-btn") return [wpListBtn];
  return [];
};
sandbox.document.querySelector = (sel) => {
  if (sel === "#map-spawn-overlay .map-loc-marker--waypoint.is-selected") return wpMarkers.find((m) => m.classList.contains("is-selected")) || null;
  return originalQs(sel);
};
run(`toggleMapWaypoint(__wpMarkers[0])`);
assert(wpMarker0.classList.contains("is-selected") && wpMarker0.getAttribute("aria-expanded") === "true" && !wpMarker1.classList.contains("is-selected") && wpCard.hidden === false, "clicking a zone point marker highlights it and opens the detail card");
assert(wpListBtn.getAttribute("aria-expanded") === "false", "a map marker selection keeps the Connections-list button collapsed");
assert(wpCard.innerHTML.includes("Thueringen Lakeside Entrance") && wpCard.innerHTML.includes("Fee 4,300") && wpCard.innerHTML.includes("warps you to another spot on this map") && wpCard.innerHTML.includes("does not open a different map") && wpCard.innerHTML.includes('data-act="map-waypoint-close"'), "the zone point card names the point and fee, explains that it does not open another map, and has a close button");
assert(!wpCard.innerHTML.includes('data-act="map-exit"'), "the zone point card never renders a map-exit action");
assertEqual(hintEl.textContent, "Zone point: Thueringen Lakeside Entrance · Fee 4,300", "selecting a zone point shows its label in the legend hint");
run(`toggleMapWaypoint(__wpMarkers[0])`);
assert(!wpMarker0.classList.contains("is-selected") && wpMarker0.getAttribute("aria-expanded") === "false" && wpCard.hidden === true && wpCard.innerHTML === "", "clicking the selected zone point again closes the card");
run(`toggleMapWaypoint(__wpListBtn)`);
assert(wpMarker1.classList.contains("is-selected") && !wpMarker0.classList.contains("is-selected") && wpCard.hidden === false && wpCard.innerHTML.includes("Thueringenwald Center"), "clicking a zone point in the Connections list selects its map marker and opens the card");
assert(wpListBtn.getAttribute("aria-expanded") === "true", "the chosen Connections-list zone point reports itself expanded");
run(`toggleMapWaypoint(__wpMarkers[1])`);
assert(wpCard.hidden === true && !wpMarker1.classList.contains("is-selected") && wpListBtn.getAttribute("aria-expanded") === "false", "clicking the selected map marker closes the card opened from the list");
let wpFocusCalls = 0;
wpMarker1.focus = () => { wpFocusCalls++; };
run(`toggleMapWaypoint(__wpListBtn)`);
run(`onClickDelegate({ preventDefault() {}, target: { closest: (sel) => (sel === "[data-act]" ? { getAttribute: (k) => ({ "data-act": "map-waypoint-close" })[k] ?? null } : null) } })`);
assert(wpCard.hidden === true && wpCard.innerHTML === "" && !wpMarker1.classList.contains("is-selected") && wpMarker1.getAttribute("aria-expanded") === "false", "the close button clears the zone point selection and card");
assertEqual(wpFocusCalls, 1, "closing the card from its close button returns focus to the selected zone point marker");
assert(wpListBtn.getAttribute("aria-expanded") === "false", "closing the card collapses the Connections-list zone point button");
assertEqual(hintEl.textContent, "Positions from native map tables. Select an exit marker to open its map.", "closing the card restores the legend hint");
wpMarkers.push(waypointMarker(2, "Zone point: Steep Road · Fee 4,300"));
run(`toggleMapWaypoint(__wpMarkers[2])`);
assert(wpCard.innerHTML.includes("Steep Road") && !wpMarker0.classList.contains("is-selected") && !wpMarker1.classList.contains("is-selected") && wpMarkers[2].classList.contains("is-selected"), "selecting another zone point moves the highlight and replaces the card");
run(`clearMapWaypoint()`);
sandbox.document.querySelectorAll = originalQsa;
sandbox.document.querySelector = originalQs;
delete elements["map-loc-hint"];
delete elements["map-spawn-overlay"];
delete elements["map-waypoint-card"];

run(`var __savedTwLoc = MAP_LOCATIONS.WORLD_AUCHBATTLE_01; delete MAP_LOCATIONS.WORLD_AUCHBATTLE_01;`);
const withoutLocations = openMapDetail("WORLD_AUCHBATTLE_01");
assert(!withoutLocations.html.includes("map-connections") && !withoutLocations.html.includes("Exits (") && !withoutLocations.html.includes(">Connections</button>"), "a map without location data hides the Connections section and jump control");
assert(!withoutLocations.html.includes("map-marker-layer") && !withoutLocations.html.includes("map-loc-legend"), "a map without location data hides the map markers and legend");
run(`MAP_LOCATIONS.WORLD_AUCHBATTLE_01 = __savedTwLoc;`);
assertEqual(run(`mapConnectionsHtml("WORLD_AUCHBATTLE_01")`).includes("Thueringen Lakeside"), true, "restoring the location data restores the Connections section");

run(`var __savedTwZone = ZONE_ART.WORLD_AUCHBATTLE_01; delete ZONE_ART.WORLD_AUCHBATTLE_01;`);
const withoutZoneArt = openMapDetail("WORLD_AUCHBATTLE_01");
assert(!withoutZoneArt.html.includes("map-marker-layer") && !withoutZoneArt.html.includes("map-loc-legend"), "a map without zone art does not draw markers");
run(`ZONE_ART.WORLD_AUCHBATTLE_01 = __savedTwZone;`);
const withZoneArt = openMapDetail("WORLD_AUCHBATTLE_01");
assert(withZoneArt.html.includes("map-marker-layer") && withZoneArt.html.includes("map-loc-legend"), "restoring the zone art restores the map markers");

// ---- 4b. Marker spacing across every map and rendered map width ----
const MAP_WIDTHS = [170, 204, 210, 218, 250, 280, 378, 402, 516, 525];
let markerTotal = 0;
const spacingBad = [];
const markerWorldKeys = new Set(Object.keys(maps));
for (const boss of bossPayload.bosses || []) {
  for (const entry of boss.maps || []) if (entry.world_key) markerWorldKeys.add(entry.world_key);
}
const bossSpawnCount = (bossPayload.bosses || []).flatMap((boss) => boss.maps || []).reduce((sum, entry) => sum + (entry.spawn_points || []).length, 0);
assertEqual(bossSpawnCount, 19, "K88 data carries 19 Field boss spawn points");
for (const worldKey of markerWorldKeys) {
  const overlay = run(`mapMarkerOverlayHtml(${JSON.stringify(worldKey)})`);
  const tags = overlay.html.match(/<(?:button|span)[^>]*class="map-loc-marker[^"]*"[^>]*>/g) || [];
  markerTotal += overlay.count;
  if (overlay.count !== tags.length) spacingBad.push([worldKey, 0, "count"]);
  for (const width of MAP_WIDTHS) {
    const pts = tags.map((tag) => {
      const sm = tag.match(/left:clamp\(15px, ([\d.]+)%, calc\(100% - 15px\)\);top:clamp\(15px, ([\d.]+)%, calc\(100% - 15px\)\)/);
      if (!sm) return null;
      const size = tag.includes("map-loc-marker--fieldboss")
        ? Math.min(36, Math.max(24, 0.07 * width))
        : Math.min(32, Math.max(22, 0.06 * width));
      return {
        x: Math.min(width - 15, Math.max(15, Number(sm[1]) / 100 * width)),
        y: Math.min(width - 15, Math.max(15, Number(sm[2]) / 100 * width)),
        size,
      };
    });
    if (pts.some((p) => !p)) { spacingBad.push([worldKey, width, "style"]); continue; }
    for (let i = 0; i < pts.length; i++) {
      for (let j = i + 1; j < pts.length; j++) {
        const gap = Math.hypot(pts[i].x - pts[j].x, pts[i].y - pts[j].y) - (pts[i].size + pts[j].size) / 2;
        if (gap < -0.05) spacingBad.push([worldKey, width, Math.round(gap * 10) / 10]);
      }
    }
  }
}
assertEqual(markerTotal, allExits.length + allWaypoints.length + bossSpawnCount, "every exported exit, zone point and Field boss spawn point draws one marker");
assertEqual(spacingBad.length, 0, "no markers overlap on any map from a 170px to a 525px map square (" + JSON.stringify(spacingBad.slice(0, 3)) + ")");

// ---- 5. Styles and asset version ----
for (const sel of [".map-connections-body", ".map-conn-group", ".map-exit-btn", ".map-exit-plain", ".map-exit-quest", ".map-exit-gate", ".map-waypoint-list", ".map-waypoint-fee", ".map-back-row", ".map-back-btn", ".map-marker-layer", ".map-marker-frame", ".map-loc-marker", ".map-loc-marker--waypoint", ".map-loc-marker--static", ".map-loc-marker--fieldboss", ".map-loc-marker--offland", ".map-loc-marker-img", ".map-loc-icon", ".map-loc-links", ".map-loc-legend", ".map-loc-legend-icon", ".map-loc-legend-icon--fieldboss", ".map-loc-legend-hint"]) {
  assert(CSS.includes(sel), "stylesheet has " + sel);
}
assert(CSS.includes("width: clamp(24px, 7%, 36px)") && CSS.includes(".map-loc-marker--fieldboss.map-loc-marker--offland { border-style: dashed; opacity: .88; }"), "Field boss markers have their own size and an off-land style");
assert(CSS.includes("button.map-loc-marker { min-height: 0; }") && CSS.includes("width: 100%; height: max(100%, 44px);"), "touch rules keep map markers square/circular with a transparent 44px tall tap box");
assert(CSS.includes("width: clamp(22px, 6%, 32px)") && CSS.includes("aspect-ratio: 1 / 1"), "map markers keep a readable square size on phones and desktop");
assert(CSS.includes(".map-artbox--detail { width: min(100%, clamp(170px, calc(100vh - 182px), 303px)); max-height: none; margin: 0 auto; }") && CSS.includes(".map-preview-panel { position: sticky; top: 0; }"), "short landscape screens keep a clear square map and fit the sticky preview inside the modal");
assert(CSS.includes(".map-marker-frame {") && CSS.includes("height: 100%; aspect-ratio: 1 / 1") && CSS.includes("transform: translate(-50%, -50%)"), "the marker frame stays square and centered on the zone art");
assert(CSS.includes(".map-loc-marker:hover, .map-loc-marker:focus, .map-loc-marker:focus-visible"), "map markers show hover and focus feedback");
assert(CSS.includes(".map-exit-quest, .map-exit-gate {"), "gate badges share one style rule");
assert(CSS.includes(".modal-panel--map .m-title:focus-visible"), "focusing the map title after a hop shows a visible focus ring");
assert(CSS.includes(".map-exit-btn, .map-exit-plain, .map-back-btn, .map-waypoint-btn { min-height: 44px; }"), "exit, Back and zone point buttons keep 44px touch targets on phones");
for (const sel of [".map-waypoint-btn", ".map-loc-marker--waypoint.is-selected", ".map-waypoint-card", ".map-waypoint-card-close"]) {
  assert(CSS.includes(sel), "stylesheet has " + sel);
}
assert(CSS.includes(".map-exit-btn:hover, .map-exit-btn:focus-visible") && CSS.includes(".map-exit-btn, .map-exit-plain { flex: 1 1 100%; justify-content: space-between; }"), "exit buttons have hover/focus feedback and go full width on phones");
assert(INDEX_HTML.includes("styles.css?v=51"), "index bumps the stylesheet cache version for the landscape layout fixes");
assert(INDEX_HTML.includes("touch.css?v=40") && INDEX_HTML.includes("app.js?v=58"), "index bumps the touch stylesheet and app script versions")

console.log("\nMap locations UI tests: " + passed + " passed, " + failed + " failed");
process.exit(failed > 0 ? 1 : 0);
