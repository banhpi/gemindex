// Regression tests for K14: Monster Location Search Improvements
// Tests: monster ID display, duplicate monster handling, clickable map locations, cross-reference search
// Run: node tests/test_k14_monster_location.js

"use strict";

// --- Mock global state (mirrors app.js globals) ---
const byId = { monster: new Map(), map: new Map() };
const monstersByName = new Map(); // name -> [monster, ...]
const GEM_MAP_BY_WK = new Map();  // world_key -> {id, name_en, ...}
const MAP_META = {};              // world_key -> {monster_ids[], classification, ...}
const MONSTER_MAP_LOOKUP = {};    // monster_id -> {verified_locations[], inferred_locations[], ...}
const DB = { maps: [], monsters: [] };

// esc (from app.js)
function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])
  );
}

// --- Copies of app.js functions under test ---

function mapIdByWorldKey(wk) {
  const entry = GEM_MAP_BY_WK.get(wk);
  return entry ? entry.id : null;
}

function mapIdByName(name) {
  if (!name) return null;
  const found = DB.maps.find((x) => (x.name_en || x.name || "").toLowerCase() === String(name).toLowerCase());
  return found ? found.id : null;
}

function mapLocationRowHtml(loc, m, kind) {
  const cls = MAP_META[loc.world_key] || {};
  const isNoMonsters = cls.classification === "town_safe_zone";
  const isUnconfirmed = cls.classification === "unconfirmed";
  const zoneBadge = isNoMonsters
    ? '<span class="badge no-monsters" title="Town / safe zone — no monster spawns">NO_MONSTERS</span>'
    : isUnconfirmed
    ? '<span class="badge unconfirmed" title="No verified spawn data yet">UNCONFIRMED</span>'
    : `<span class="badge zone">${esc(loc.region_name || loc.world_key)}</span>`;
  const divInfo = loc.spawn_table ? `<span style="font-size:11px;color:var(--muted);margin-left:6px">${esc(loc.spawn_table)} · Lv ${esc(loc.level)}</span>` : "";
  const mapId = mapIdByWorldKey(loc.world_key);
  const clickable = mapId ? ` data-act="map" data-id="${mapId}" style="cursor:pointer"` : "";
  return `<div class="map-location-row"${clickable} style="display:flex;align-items:center;gap:8px;margin:4px 0">
    ${zoneBadge}<span class="d-name" style="flex:1">${esc(loc.name_en || m.name)}</span>${divInfo}
  </div>`;
}

function monstersForDropSource(e) {
  if (e.id != null) {
    const m = byId.monster.get(e.id);
    return m ? [m] : [];
  }
  if (e.name) {
    return (monstersByName.get(e.name) || []).slice();
  }
  return [];
}

// Cross-reference search filter (copy of logic from app.js currentList())
function monsterMatchesSearch(x, qLower) {
  if ((x.name || "").toLowerCase().includes(qLower)) return true;
  if (String(x.id).includes(qLower)) return true;
  const vLocs = x.verified_map_locations || [];
  if (vLocs.some((loc) => (loc.region_name || "").toLowerCase().includes(qLower) || (loc.world_key || "").toLowerCase().includes(qLower))) return true;
  const mm = MONSTER_MAP_LOOKUP[x.id];
  const iLocs = mm && mm.inferred_locations ? mm.inferred_locations : [];
  if (iLocs.some((loc) => (loc.region_name || "").toLowerCase().includes(qLower) || (loc.world_key || "").toLowerCase().includes(qLower))) return true;
  return false;
}

function mapMatchesSearch(x, qLower, byIdMonster) {
  if ((x.name_en || x.name || "").toLowerCase().includes(qLower)) return true;
  if (String(x.id).includes(qLower)) return true;
  const monsterIds = MAP_META[x.world_key]?.monster_ids || [];
  if (monsterIds.some((mid) => {
    const mon = byIdMonster.get(mid);
    return mon && (mon.name || "").toLowerCase().includes(qLower);
  })) return true;
  return false;
}

// --- Test runner ---
let passed = 0;
let failed = 0;

function assertEqual(actual, expected, msg) {
  if (actual === expected) { passed++; }
  else { failed++; console.error("FAIL: " + msg + " (expected " + JSON.stringify(expected) + ", got " + JSON.stringify(actual) + ")"); }
}
function assertTrue(val, msg) { if (val) { passed++; } else { failed++; console.error("FAIL: " + msg); } }
function assertFalse(val, msg) { if (!val) { passed++; } else { failed++; console.error("FAIL: " + msg); } }
function assertContains(haystack, needle, msg) {
  if (haystack.includes(needle)) { passed++; }
  else { failed++; console.error("FAIL: " + msg + " (expected to contain " + JSON.stringify(needle) + ")"); }
}
function assertNotContains(haystack, needle, msg) {
  if (!haystack.includes(needle)) { passed++; }
  else { failed++; console.error("FAIL: " + msg + " (expected NOT to contain " + JSON.stringify(needle) + ")"); }
}

// --- Setup mock data ---
function setup() {
  byId.monster.clear();
  monstersByName.clear();
  GEM_MAP_BY_WK.clear();
  Object.keys(MAP_META).forEach((k) => delete MAP_META[k]);
  Object.keys(MONSTER_MAP_LOOKUP).forEach((k) => delete MONSTER_MAP_LOOKUP[k]);
  DB.maps = [];
  DB.monsters = [];

  // Two maps
  DB.maps.push({ id: "map::WORLD_REBOLDOEUXCITY_01", name_en: "Cite de Reboldoeux", world_key: "WORLD_REBOLDOEUXCITY_01" });
  DB.maps.push({ id: "map::WORLD_REBOLDOEUXBATTLE_01", name_en: "Reboldoeux Quarry", world_key: "WORLD_REBOLDOEUXBATTLE_01" });
  byId.map.set("map::WORLD_REBOLDOEUXCITY_01", DB.maps[0]);
  byId.map.set("map::WORLD_REBOLDOEUXBATTLE_01", DB.maps[1]);
  GEM_MAP_BY_WK.set("WORLD_REBOLDOEUXCITY_01", { id: "map::WORLD_REBOLDOEUXCITY_01", name_en: "Cite de Reboldoeux" });
  GEM_MAP_BY_WK.set("WORLD_REBOLDOEUXBATTLE_01", { id: "map::WORLD_REBOLDOEUXBATTLE_01", name_en: "Reboldoeux Quarry" });

  // MAP_META with monster_ids for cross-reference search
  MAP_META["WORLD_REBOLDOEUXCITY_01"] = { classification: "city", monster_ids: [10115, 10117] };
  MAP_META["WORLD_REBOLDOEUXBATTLE_01"] = { classification: "battle", monster_ids: [10117, 10118] };

  // Duplicate-named monsters: "Cockatrice" with IDs 10001 and 250038
  const cockatrice1 = { id: 10001, name: "Cockatrice", level: 2, grade: "Normal" };
  const cockatrice2 = { id: 250038, name: "Cockatrice", level: 1, grade: "Normal" };
  const cockatrice3 = { id: 10117, name: "Cockatrice", level: 5, grade: "Elite" };
  const uniqueMon = { id: 10115, name: "Corrupted Stoneshell Turtle", level: 1, grade: "Normal" };

  byId.monster.set(10001, cockatrice1);
  byId.monster.set(250038, cockatrice2);
  byId.monster.set(10117, cockatrice3);
  byId.monster.set(10115, uniqueMon);

  monstersByName.set("Cockatrice", [cockatrice1, cockatrice2, cockatrice3]);
  monstersByName.set("Corrupted Stoneshell Turtle", [uniqueMon]);

  DB.monsters = [cockatrice1, cockatrice2, cockatrice3, uniqueMon];

  // Monster 10117 has verified + inferred locations
  MONSTER_MAP_LOOKUP[10117] = {
    verified_locations: [
      { world_key: "WORLD_REBOLDOEUXBATTLE_01", region_name: "Reboldoeux Quarry", spawn_table: "MonsterSpawnListTable_2", level: 5 },
      { world_key: "WORLD_REBOLDOEUXCITY_01", region_name: "Cite de Reboldoeux", spawn_table: null, level: 1 },
    ],
    inferred_locations: [
      { world_key: "WORLD_REBOLDOEUXBATTLE_01", region_name: "Reboldoeux Quarry", map_index: 3, division_index: 1, spawn_table: "MonsterSpawnListTable_3", confidence: "medium" },
    ],
  };
}

// --- Tests ---

setup();

console.log("=== K14: mapIdByWorldKey ===");
assertEqual(mapIdByWorldKey("WORLD_REBOLDOEUXCITY_01"), "map::WORLD_REBOLDOEUXCITY_01", "resolves known world_key to map id");
assertEqual(mapIdByWorldKey("NONEXISTENT_KEY"), null, "returns null for unknown world_key");
assertEqual(mapIdByWorldKey(null), null, "returns null for null input");

console.log("=== K14: mapIdByName ===");
assertEqual(mapIdByName("Cite de Reboldoeux"), "map::WORLD_REBOLDOEUXCITY_01", "resolves map name to id");
assertEqual(mapIdByName("cite de reboldoeux"), "map::WORLD_REBOLDOEUXCITY_01", "case-insensitive name match");
assertEqual(mapIdByName("Nonexistent Map"), null, "returns null for unknown map name");
assertEqual(mapIdByName(""), null, "returns null for empty string");
assertEqual(mapIdByName(null), null, "returns null for null input");

console.log("=== K14: monstersForDropSource ===");
// By ID: single monster
const byIdResult = monstersForDropSource({ id: 10001, name: "Cockatrice" });
assertEqual(byIdResult.length, 1, "by ID returns exactly one monster");
assertEqual(byIdResult[0].id, 10001, "by ID returns the correct monster");

// By name with duplicates: returns ALL monsters
const byNameResult = monstersForDropSource({ id: null, name: "Cockatrice" });
assertEqual(byNameResult.length, 3, "by name with duplicates returns ALL monsters (not just first)");
const idSet = new Set(byNameResult.map((m) => m.id));
assertTrue(idSet.has(10001), "includes ID 10001");
assertTrue(idSet.has(10117), "includes ID 10117");
assertTrue(idSet.has(250038), "includes ID 250038");

// By name unique: returns one
const uniqueResult = monstersForDropSource({ id: null, name: "Corrupted Stoneshell Turtle" });
assertEqual(uniqueResult.length, 1, "unique name returns exactly one monster");
assertEqual(uniqueResult[0].id, 10115, "unique name returns the correct monster");

// Empty / no match
assertEqual(monstersForDropSource({ id: 99999, name: "Ghost" }).length, 0, "unknown ID returns empty");
assertEqual(monstersForDropSource({ id: null, name: "Ghost" }).length, 0, "unknown name returns empty");
assertEqual(monstersForDropSource({}).length, 0, "empty source returns empty");

console.log("=== K14: mapLocationRowHtml ===");
const locResolvable = { world_key: "WORLD_REBOLDOEUXBATTLE_01", region_name: "Reboldoeux Quarry", spawn_table: "MonsterSpawnListTable_2", level: 5 };
const locUnresolvable = { world_key: "UNKNOWN_KEY", region_name: "Unknown Zone" };
const m = { name: "Cockatrice" };

const htmlResolvable = mapLocationRowHtml(locResolvable, m, "verified");
assertContains(htmlResolvable, 'data-act="map"', "resolvable location gets data-act='map'");
assertContains(htmlResolvable, 'data-id="map::WORLD_REBOLDOEUXBATTLE_01"', "resolvable location gets correct map id");
assertContains(htmlResolvable, "Reboldoeux Quarry", "shows region name");

const htmlUnresolvable = mapLocationRowHtml(locUnresolvable, m, "verified");
assertNotContains(htmlUnresolvable, "data-act=", "unresolvable location has no data-act");
assertContains(htmlUnresolvable, "Unknown Zone", "shows region name for unresolvable location");

console.log("=== K14: Monster cross-reference search ===");
// Search by map region name should find monsters on that map
const qReboldoeux = monsterMatchesSearch({ id: 10117, name: "Cockatrice", verified_map_locations: [{ region_name: "Reboldoeux Quarry", world_key: "WORLD_REBOLDOEUXBATTLE_01" }], inferred_locations: [] }, "reboldoeux quarry");
assertTrue(qReboldoeux, "monster matches search by verified map region name");

const qWorldKey = monsterMatchesSearch({ id: 10117, name: "Other", verified_map_locations: [], inferred_locations: [] }, "world_reboldoeuxbattle_01");
assertTrue(qWorldKey, "monster matches search by world_key (case-insensitive)");

const qInferred = monsterMatchesSearch({ id: 10117, name: "Other", verified_map_locations: [], inferred_locations: [{ region_name: "Reboldoeux Quarry", world_key: "WORLD_REBOLDOEUXBATTLE_01" }] }, "reboldoeux quarry");
assertTrue(qInferred, "monster matches search by inferred map location");

const qNoMatch = monsterMatchesSearch({ id: 10117, name: "Cockatrice", verified_map_locations: [], inferred_locations: [] }, "nonexistent map");
assertFalse(qNoMatch, "monster does not match unrelated search query");

console.log("=== K14: Map cross-reference search ===");
const mapMatchMonster = mapMatchesSearch({ id: "map::WORLD_REBOLDOEUXBATTLE_01", name_en: "Reboldoeux Quarry", world_key: "WORLD_REBOLDOEUXBATTLE_01" }, "cockatrice", byId.monster);
assertTrue(mapMatchMonster, "map matches search by monster name present on map");

const mapMatchName = mapMatchesSearch({ id: "map::WORLD_REBOLDOEUXBATTLE_01", name_en: "Reboldoeux Quarry", world_key: "WORLD_REBOLDOEUXBATTLE_01" }, "reboldoeux quarry", byId.monster);
assertTrue(mapMatchName, "map matches search by its own name");

const mapNoMatch = mapMatchesSearch({ id: "map::WORLD_REBOLDOEUXCITY_01", name_en: "Cite de Reboldoeux", world_key: "WORLD_REBOLDOEUXCITY_01" }, "nonexistent monster", byId.monster);
assertFalse(mapNoMatch, "map does not match monster not present on that map");

console.log("=== K14: Duplicate monsters preserved ===");
// Verify both Cockatrice entries remain distinct
assertEqual(byId.monster.size, 4, "all 4 monsters are indexed by ID");
assertEqual(monstersByName.get("Cockatrice").length, 3, "duplicate-named monsters are NOT merged");
const cockIds = new Set(monstersByName.get("Cockatrice").map((m) => m.id));
assertTrue(cockIds.has(10001), "Cockatrice group includes ID 10001");
assertTrue(cockIds.has(10117), "Cockatrice group includes ID 10117");
assertTrue(cockIds.has(250038), "Cockatrice group includes ID 250038");

// --- Summary ---
console.log(`\nResults: ${passed} passed, ${failed} failed`);
process.exit(failed > 0 ? 1 : 0);
