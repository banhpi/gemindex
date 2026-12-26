// Behavior checks for region map cards, fitted map preview, and spawn-area
// highlight markers in static/js/app.js.
// Run: node tests/test_maps_spawns_pass.js

"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ROOT = path.join(__dirname, "..");
const APP_JS = path.join(ROOT, "static", "js", "app.js");
const CSS = fs.readFileSync(path.join(ROOT, "static", "css", "styles.css"), "utf8");
const INDEX_HTML = fs.readFileSync(path.join(ROOT, "static", "index.html"), "utf8");
const appSrc = fs.readFileSync(APP_JS, "utf8");
const gem = JSON.parse(fs.readFileSync(path.join(ROOT, "data", "gem_loot_finder.json"), "utf8"));
const mm = JSON.parse(fs.readFileSync(path.join(ROOT, "data", "monster_map_complete.json"), "utf8"));
const k68 = JSON.parse(fs.readFileSync(path.join(ROOT, "data", "monster_map_spawn_drop_verified.json"), "utf8"));
const nativeRegions = JSON.parse(fs.readFileSync(path.join(ROOT, "data", "map_spawn_regions.json"), "utf8"));
const nativeAudit = JSON.parse(fs.readFileSync(path.join(ROOT, "data", "map_monster_spawn_audit.json"), "utf8"));
const zoneArt = JSON.parse(fs.readFileSync(path.join(ROOT, "static", "images", "maps", "zone_maps.json"), "utf8"));

function fakeEl() {
  const classes = new Set();
  return {
    hidden: false,
    innerHTML: "",
    className: "",
    textContent: "",
    style: {},
    classList: {
      toggle(name, force) {
        if (force === undefined) { classes.has(name) ? classes.delete(name) : classes.add(name); }
        else if (force) classes.add(name); else classes.delete(name);
      },
      add(...names) { names.forEach((n) => classes.add(n)); },
      remove(...names) { names.forEach((n) => classes.delete(n)); },
      contains(name) { return classes.has(name); },
    },
    setAttribute() {},
    removeAttribute() {},
    getAttribute() { return null; },
    querySelector() { return null; },
  };
}

const modal = fakeEl();
const panel = fakeEl();
const status = fakeEl();
const clearBtn = fakeEl();
clearBtn.hidden = true;
let regions = [];
let cards = [];

const sandbox = {
  console,
  performance: { now: () => 0 },
  setTimeout: () => 0,
  clearTimeout: () => {},
  window: {},
  document: {
    activeElement: null,
    addEventListener() {},
    getElementById() { return null; },
    querySelector(sel) {
      if (sel === "#modal") return modal;
      if (sel === "#modal-panel") return panel;
      if (sel === "#map-highlight-status") return status;
      if (sel === "#map-clear-highlight") return clearBtn;
      return null;
    },
    querySelectorAll(sel) {
      if (sel.includes("spawn-region")) return regions;
      if (sel.includes("k50-monster-card")) return cards;
      return [];
    },
    createElement() { return { textContent: "", style: {}, setAttribute() {}, appendChild() {}, remove() {}, click() {} }; },
    head: { appendChild() {} },
    body: { style: {}, appendChild() {} },
  },
  localStorage: { getItem() { return null; }, setItem() {}, removeItem() {} },
  __gem: gem,
  __mm: mm,
  __k68: k68,
  __nativeRegions: nativeRegions,
  __nativeAudit: nativeAudit,
  __zoneArt: zoneArt,
};
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(APP_JS, "utf8"), sandbox, { filename: "static/js/app.js" });

function run(code) { return vm.runInContext(code, sandbox); }

run(`
  DB.items = __gem.items || [];
  DB.monsters = __gem.monsters || [];
  DB.maps = __gem.maps || [];
  DB.monster_codex = __gem.monster_codex || [];
  DB.characters = [];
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
  Object.entries(__nativeRegions.maps || {}).forEach(([wk, m]) => { NATIVE_MAP_SPAWNS[wk] = m; });
  Object.values(__k68.maps || {}).forEach((m) => {
    if (!m.world_key || m.world_key === "UNKNOWN") return;
    const existing = K68_BY_WORLD_KEY[m.world_key];
    if (!existing) {
      K68_BY_WORLD_KEY[m.world_key] = {
        map_index: m.map_index,
        authority: m.authority,
        total_verified: m.total_verified,
        spawns: m.spawns || [],
      };
    } else {
      existing.total_verified += m.total_verified;
      existing.spawns = existing.spawns.concat(m.spawns || []);
    }
  });
  _buildSearchIndexes();
  buildSearchIndex();
`);

let passed = 0;
let failed = 0;
function check(condition, msg) {
  if (condition) { passed++; } else { failed++; console.error("FAIL: " + msg); }
}

// ---- 1. Region cards group maps by area ----
const groups = run("groupMapsByArea(DB.maps.filter((m) => !(MAP_META[m.world_key] && MAP_META[m.world_key].hidden_test)))");
check(Array.isArray(groups) && groups.length > 1, "maps are grouped into multiple region cards");
check(groups.every((g) => g.area && g.maps.length > 0), "every region group has an area and maps");
const regionHtml = run("mapRegionCard(groupMapsByArea(DB.maps.filter((m) => !(MAP_META[m.world_key] && MAP_META[m.world_key].hidden_test)))[0])");
check(regionHtml.includes('data-act="region"'), "region card routes to region action");
check(regionHtml.includes("region-card-stats") && regionHtml.includes("region-progress-fill"), "region card shows map/monster/drop counts and progress");
check(regionHtml.includes("region-artimg"), "region card shows a region preview image");

// ---- 2. Region modal lists map cards ----
const area = run("mapAreaName(DB.maps.find((m) => !(MAP_META[m.world_key] && MAP_META[m.world_key].hidden_test)))");
const regionMap = run(`DB.maps.find((m) => mapAreaName(m) === ${JSON.stringify(area)})`);
run(`openRegion(${JSON.stringify(area)})`);
check(panel.className.includes("modal-panel--region"), "region modal uses wide panel class");
check(panel.innerHTML.includes("region-modal-head") && panel.innerHTML.includes("region-map-grid"), "region modal renders header and map card grid");
check(panel.innerHTML.includes(`data-act="map"`), "region modal map cards open map detail");
check(panel.innerHTML.includes("region-artimg") || panel.innerHTML.includes("region-modal-art"), "region modal shows a fitted region preview");

// ---- 2b. Filtered map results stay consistent inside the region modal ----
const filteredRegion = run(`(() => {
  currentSection = "maps";
  resetFilters();
  const area = ${JSON.stringify(area)};
  const areaMaps = DB.maps.filter((m) => mapAreaName(m) === area && !(MAP_META[m.world_key] && MAP_META[m.world_key].hidden_test));
  const allCount = areaMaps.length;
  let sample = "";
  let expected = allCount;
  for (const m of areaMaps) {
    const name = m.name_en || m.name || "";
    filters.search = name;
    _clearFilterCache();
    const count = currentList().filter((x) => mapAreaName(x) === area).length;
    if (count > 0 && count < allCount) { sample = name; expected = count; break; }
  }
  filters.search = sample;
  _clearFilterCache();
  openRegion(area);
  const cards = (document.querySelector("#modal-panel").innerHTML.match(/data-act="map"/g) || []).length;
  resetFilters();
  _clearFilterCache();
  currentSection = "home";
  return { allCount, expected, cards };
})()`);
check(filteredRegion.expected > 0 && filteredRegion.expected < filteredRegion.allCount && filteredRegion.cards === filteredRegion.expected, "region modal shows only the filtered maps shown on its region card");
const gotoBehavior = run(`(() => {
  const origClose = closeModal;
  const origNavigate = navigate;
  let closed = false;
  let nav = null;
  closeModal = function() { closed = true; };
  navigate = function(section) { nav = section; };
  try {
    onClickDelegate({ target: { closest: (sel) => {
      if (sel === "[data-close]") return null;
      if (sel === "[data-act]") return { getAttribute: (k) => (k === "data-act" ? "goto" : (k === "data-id" ? "monsters" : null)) };
      return null;
    } } });
  } finally {
    closeModal = origClose;
    navigate = origNavigate;
  }
  return { closed, nav };
})()`);
check(gotoBehavior.closed === true && gotoBehavior.nav === "monsters", "goto actions close the open modal before navigating");

// ---- 2c. Global map search hides internal test maps ----
const mapSearchHits = run('globalSearch("ferruccio").maps.map((e) => ({ id: e.id, hidden: Boolean(MAP_META[e.ref.world_key] && MAP_META[e.ref.world_key].hidden_test) }))');
check(mapSearchHits.length === 1 && mapSearchHits[0].id === "map::WORLD_REBOLDOEUXBATTLE4_01" && !mapSearchHits[0].hidden, "global map search excludes hidden test maps and duplicate names");
const hiddenMapState = run(`(() => {
  const all = DB.maps.length;
  const hidden = DB.maps.filter(isHiddenTestMap).length;
  const visible = visibleMaps().length;
  const byName = mapIdsByName("Ferruccio Junction");
  const legacy = (SEARCH_INDEX.byName.get("ferruccio junction") || []).length;
  return { all, hidden, visible, byName, legacy };
})()`);
check(hiddenMapState.hidden === 4 && hiddenMapState.visible === hiddenMapState.all - 4, "one visibleMaps rule excludes all hidden test maps");
check(hiddenMapState.byName.length === 1 && hiddenMapState.byName[0] === "map::WORLD_REBOLDOEUXBATTLE4_01" && hiddenMapState.legacy === 1, "plain-name and legacy map indexes ignore hidden test maps");
check(INDEX_HTML.indexOf('id="search"') > INDEX_HTML.indexOf('id="collection-toolbar"') && INDEX_HTML.indexOf('id="search"') < INDEX_HTML.indexOf('id="toolbar-filters"'), "collection search stays outside the collapsible filter panel");
check(/\.toolbar > #search\s*\{/.test(CSS), "mobile toolbar keeps the collection search visible");

// ---- 3. Native map detail: fitted preview, real spawn regions, audit table ----
const nativeWk = "WORLD_ALQUELTMOREZAFIELD_01";
const mapForNative = run(`DB.maps.find((m) => m.world_key === ${JSON.stringify(nativeWk)})`);
check(Boolean(mapForNative), "found a native matched map for map detail test");
run(`openMap(${JSON.stringify(mapForNative.id)})`);
check(panel.className.includes("modal-panel--map"), "map modal uses wide panel class");
check(panel.innerHTML.includes("map-detail-layout") && panel.innerHTML.includes("map-preview-panel"), "map modal uses two-column layout with preview panel");
check(panel.innerHTML.includes("map-spawn-overlay") && panel.innerHTML.includes("spawn-region"), "map preview includes native spawn-region polygons");
check(panel.innerHTML.includes("map-region-layer") && panel.innerHTML.includes("mask-image:url("), "spawn regions are clipped with a zone-art alpha mask");
check(panel.innerHTML.includes("Native spawn regions from PatchTable K77"), "map preview labels native spawn regions and source");
check(!panel.innerHTML.includes("spawn-marker") && !panel.innerHTML.includes("Schematic spawn areas"), "fake schematic dotted marker grid is removed");
check(panel.innerHTML.includes("data-act=\"highlight-map-monster\""), "monster roster includes highlight spawn regions button");
check(panel.innerHTML.includes("map-roster-card g-elite") && panel.innerHTML.includes("grade-tag g-elite"), "map roster cards show grade color classes");
check(panel.innerHTML.includes("native-spawn-table") && panel.innerHTML.includes("Native spawn audit (10 monsters)"), "native per-monster spawn audit table is in map detail");
check(!panel.innerHTML.includes("insertAdjacentHTML('afterend','<span class=\"map-art-placeholder\">"), "map preview fallback has no raw quotes inside onerror attribute");
check(panel.innerHTML.includes("class=&quot;map-art-placeholder&quot;"), "map preview fallback uses escaped attribute quotes");
check(panel.innerHTML.indexOf("native-spawn-section") < panel.innerHTML.indexOf("Monsters here ("), "native spawn audit appears above the monster roster");
check(panel.innerHTML.indexOf("native-spawn-section") < panel.innerHTML.indexOf("Obtainable items ("), "native spawn audit appears above Obtainable items");
check(panel.innerHTML.includes("k68-spawn-table") && panel.innerHTML.includes("legacy subset"), "legacy K68 table remains collapsed and marked legacy");
check(CSS.includes(".map-artbox--detail") && /object-fit:\s*contain/.test(CSS), "detail preview uses object-fit contain");
check(/\.map-artbox--card \.map-artimg\s*\{[^}]*position:\s*absolute[^}]*height:\s*100%/.test(CSS), "map card art is pinned inside its art box");
check(/\.map-artbox--detail \.map-artimg\s*\{[^}]*position:\s*absolute[^}]*inset:\s*0/.test(CSS), "map detail art is pinned inside its art box");
check(/\.map-artbox--zone \.map-artimg\s*\{[^}]*inset:\s*8px[^}]*width:\s*calc\(100% - 16px\)/.test(CSS), "zone map art inset matches the spawn overlay");
check(CSS.includes(".map-detail-layout") && CSS.includes(".spawn-region.is-highlighted") && CSS.includes(".map-region-layer"), "map detail and region highlight/mask styles exist");
check(/mask-size:\s*contain/.test(CSS), "region mask uses contain sizing to match the fitted map art");
check(CSS.includes("#3ee6a8") && CSS.includes(".region-card"), "region and mint highlight styles exist");
check(/\.region-artimg\s*\{[^}]*object-fit:\s*contain/.test(CSS), "region card preview is fitted with contain");
check(/\.region-modal-art img\s*\{[^}]*object-fit:\s*contain/.test(CSS), "region modal preview is fitted with contain");
check(!appSrc.includes("Confirmed empty — this monster drops nothing"), "main monster cards no longer claim confirmed empty");
check(!appSrc.includes("buildMapSpawnOverlay") && !appSrc.includes("spawn-marker"), "schematic spawn overlay code is retired");

// ---- 4. Highlight region behavior ----
function fakeToken(attrs) {
  const set = new Set();
  return {
    classList: {
      toggle(name, force) { force ? set.add(name) : set.delete(name); },
      remove(...names) { names.forEach((n) => set.delete(n)); },
      contains(name) { return set.has(name); },
    },
    getAttribute(name) { return attrs[name] || null; },
  };
}
regions = [fakeToken({ "data-monster-ids": "101,102" }), fakeToken({ "data-monster-ids": "103" })];
cards = [fakeToken({ "data-monster-id": "101" }), fakeToken({ "data-monster-id": "102" })];
status.textContent = "";
clearBtn.hidden = true;
run(`highlightMapMonsterIds("102", "Test Monster")`);
check(regions[0].classList.contains("is-highlighted") && !regions[0].classList.contains("is-dimmed"), "matching spawn region is highlighted");
check(regions[1].classList.contains("is-dimmed"), "non-matching spawn region is dimmed");
check(cards[1].classList.contains("is-map-highlighted") && !cards[0].classList.contains("is-map-highlighted"), "matching roster card is highlighted");
check(status.textContent === "Highlighted: Test Monster", "highlight status updates");
check(clearBtn.hidden === false, "clear highlight button becomes visible");
run("clearMapHighlight()");
check(!regions[0].classList.contains("is-highlighted") && !regions[1].classList.contains("is-dimmed"), "clear removes region highlight states");
check(!cards[0].classList.contains("is-map-highlighted") && !cards[1].classList.contains("is-map-highlighted"), "clear removes roster highlight state");
check(clearBtn.hidden === true, "clear hides the clear-highlight button");
check(status.textContent === "All monsters", "clear resets status text");

// ---- 5. Custom spawn link picker is removed ----
check(!INDEX_HTML.includes("spawn-btn") && !INDEX_HTML.includes("Add spawn link"), "toolbar has no add spawn link button");
check(!appSrc.includes("spawn-btn") && !appSrc.includes("openSpawnPicker") && !appSrc.includes("loadSpawns") && !appSrc.includes("/api/spawns"), "custom spawn link picker and API calls are removed from the app");
check(!appSrc.includes("CUSTOM_SPAWN") && !CSS.includes("evidence-custom") && !CSS.includes("spawn-link-badge") && !CSS.includes("spawn-legacy-note"), "custom spawn badge and picker styles are removed");
check(run('typeof SPAWNS === "undefined" && typeof openSpawnPicker === "undefined" && typeof loadSpawns === "undefined" && typeof customMonsterIdsForMap === "undefined" && typeof EVIDENCE_LABEL.CUSTOM_SPAWN === "undefined"'), "custom spawn globals, functions and evidence label are gone at runtime");
check(run('EVIDENCE_LABEL.NATIVE_SPAWN_TABLE === "NATIVE_SPAWN_TABLE"'), "native spawn evidence label is defined");
check(appSrc.includes("legend-swatch--highlight") && appSrc.includes("Spawn region <span"), "highlight legend swatch and region labels exist");
check(appSrc.includes("no recorded drops") && !appSrc.includes('title="Confirmed empty'), "zero-drop wording is consistent in app");

// ---- 6b. Native rosters fix Al Quelt and Land of the Dead ----
const alqRoster = run(`buildMapMonsterRoster(${JSON.stringify(nativeWk)}).map((e) => Number(e.monster.id)).sort((a,b) => a - b)`);
check(JSON.stringify(alqRoster) === JSON.stringify([10008,10035,10040,10041,10044,10093,10094,10290,10291,210015]), "Al Quelt Moreza roster exactly matches the native 10 monster IDs");
check(!run(`buildMapMonsterRoster("WORLD_ALQUELTMOREZAFIELD_01").some((e) => Number(e.monster.id) === 10003 || Number(e.monster.id) === 10014)`), "legacy extra Al Quelt monsters 10003/10014 are excluded");
const dead01Roster = run(`buildMapMonsterRoster("WORLD_DEADMANGROUND_01").map((e) => Number(e.monster.id))`);
check(dead01Roster.length === 20 && dead01Roster.every((id) => id >= 260045 && id <= 260064), "Land of the Dead Twilight (5101) uses its native Vistia roster");
check(!dead01Roster.some((id) => id >= 260079 && id <= 260084), "wrong Rion dungeon monsters 260079-260084 are removed from 5101");
const dead03Roster = run(`buildMapMonsterRoster("WORLD_DEADMANGROUND_03").map((e) => Number(e.monster.id))`);
check(dead03Roster.length === 21 && dead03Roster.includes(220024) && dead03Roster.includes(260091) && !dead03Roster.includes(260045), "Land of the Dead Night (5103) uses its native Demonio roster + Demonio Chief");
const deadMeta = run(`mapMetaFor(DB.maps.find((m) => m.world_key === "WORLD_DEADMANGROUND_03"))`);
check(deadMeta.worldKey === "WORLD_DEADMANGROUND_03", "a native Land of the Dead variant never inherits its parent map roster/art key");
run(`openMap(DB.maps.find((m) => m.world_key === "WORLD_DEADMANGROUND_01").id)`);
check(panel.innerHTML.includes("Land of the Dead, Twilight") && panel.innerHTML.includes("Twilight · A (Timed-Daily)"), "Twilight variant label is explicit and disambiguated");
check(panel.innerHTML.includes("Twilight roster (Vistia undead)") && !panel.innerHTML.includes("Rion Croc"), "Twilight map audit note explains shared layout and excludes wrong Rion roster");
run(`openMap(DB.maps.find((m) => m.world_key === "WORLD_DEADMANGROUND_03").id)`);
check(panel.innerHTML.includes("Night roster (Demonio undead)") && panel.innerHTML.includes("Demonio Chief") && panel.innerHTML.includes("Field boss"), "Night map note names Demonio Chief and its different boss location");
check(panel.innerHTML.includes("156 locations are common to all Land of the Dead variants") || panel.innerHTML.includes("all 156 locations are shared") || panel.innerHTML.includes("157 native spawn-point rows"), "Night map note reports shared Land of the Dead spawn locations");
const chiefCard = panel.innerHTML.split('data-monster-id="220024"')[1]?.split('data-monster-id="')[0] || "";
check(chiefCard.includes("Field boss") && !chiefCard.includes("Single-point rare"), "field boss card does not also show the Single-point rare badge");

// ---- 6c. Inferno Hound is a quest-linked target with native evidence and drop reason ----
run(`openMap(DB.maps.find((m) => m.world_key === "WORLD_ALQUELTMOREZAFIELD_01").id)`);
const infernoEntry = run(`buildMapMonsterRoster("WORLD_ALQUELTMOREZAFIELD_01").find((e) => Number(e.monster.id) === 210015)`);
check(Boolean(infernoEntry && infernoEntry.native), "Inferno Hound is in the native Al Quelt roster with native audit data");
check(infernoEntry.native.flags.includes("quest_target") && infernoEntry.native.flags.includes("single_point_special") && !infernoEntry.native.flags.includes("field_check_conflict"), "Inferno Hound has quest-target and single-point special flags, without a field-check conflict");
const infernoCard = panel.innerHTML.split('data-monster-id="210015"')[1]?.split('data-monster-id="')[0] || "";
check(infernoCard.includes("Quest target") && infernoCard.includes("grade-tag g-elite") && !infernoCard.includes("Native rank: Elite") && infernoCard.includes("Drop_Index 0") && !infernoCard.includes("Field-check conflict") && !infernoCard.includes("Single-point rare"), "Inferno Hound card shows quest target and Drop_Index 0 evidence with Elite grade color, without a stale native-rank difference badge, conflict or single-point badges");
check(infernoCard.includes("Scout quest Way to Purification") && infernoCard.includes("waypoint 501") && infernoCard.includes("Al Quelt Moreza Crossroads") && infernoCard.includes("cQuestAutomoveTable") && infernoCard.includes("spawn point 47"), "Inferno Hound audit note records the quest link, waypoint, auto-move match and spawn point");
check(infernoEntry.native.on_land_points === 1 && infernoEntry.native.spawn_points[0].px === 214.96 && infernoEntry.native.spawn_points[0].py === 302.53, "Inferno Hound single point projects onto visible land") ;

// ---- 6d. Weekly maps have real zone art and all points on visible land ----
check(Boolean(zoneArt.WORLD_WEEKLYDUNGEONFRI_01 && zoneArt.WORLD_WEEKLYDUNGEONFRI_01.file.includes("jaquindungeon5")), "Friday weekly map uses the extracted JaquinDungeon5 zone tile");
check(Boolean(zoneArt.WORLD_WEEKLYDUNGEONSAT_01 && zoneArt.WORLD_WEEKLYDUNGEONSAT_01.file.includes("jaquindungeon6")), "Saturday weekly map uses the extracted JaquinDungeon6 zone tile");
run(`openMap(DB.maps.find((m) => m.world_key === "WORLD_WEEKLYDUNGEONFRI_01").id)`);
check(panel.innerHTML.includes("Gentle Hall of Hearts") && panel.innerHTML.includes("spawn-region") && panel.innerHTML.includes("All 101 native spawn-point rows project onto visible map art"), "Friday weekly map shows real spawn regions with all 101 points on visible art");
check(panel.innerHTML.includes("120 raw rows under m280105") && panel.innerHTML.includes("Monster Piece rows"), "weekly zero-drop note reports raw Monster Piece rows filtered out, not zero CSV rows");
check(!panel.innerHTML.includes("spawn data not yet verified") && !panel.innerHTML.includes("Spawn data pending"), "weekly dungeon is not shown as spawn-data pending");

// ---- 6e. Colony War is honest about missing zone art ----
run(`openMap(DB.maps.find((m) => m.world_key === "WORLD_COLONYWAR_01").id)`);
check(panel.innerHTML.includes("No zone map image") && panel.innerHTML.includes("Colony War"), "Colony War reports missing zone art instead of drawing fake regions");
check(!panel.innerHTML.includes("class=\"spawn-region\""), "Colony War draws no region polygons without map art");
check(panel.innerHTML.includes("4000001") && panel.innerHTML.includes("unidentified spawn"), "Colony War native roster is shown with unidentified IDs flagged");

// ---- 6f. Native monster detail uses native map memberships, not wrong legacy maps ----
run(`openMonster(210015)`);
check(panel.innerHTML.includes("Native Map Spawn Locations") && panel.innerHTML.includes("Al Quelt Moreza") && panel.innerHTML.includes("Quest target") && !panel.innerHTML.includes("Field-check conflict"), "Inferno Hound monster detail shows native map location with quest target badge");

// ---- 6g. Native rosters drive map and monster search, and monster detail hides legacy map badges ----
check(!run(`mapSearchText(DB.maps.find((m) => m.world_key === "WORLD_DEADMANGROUND_01")).includes("rion croc")`), "map search for Rion Croc no longer matches Land of the Dead Twilight");
check(run(`mapSearchText(DB.maps.find((m) => m.world_key === "WORLD_DEADMANGROUND_01")).includes("vistia undead gunner")`), "map search matches native Vistia undead names on Twilight");
check(run(`monsterSearchText(DB.monsters.find((m) => Number(m.id) === 260046)).includes("land of the dead, twilight")`), "monster search matches native Land of the Dead Twilight membership");
check(!run(`monsterSearchText(DB.monsters.find((m) => Number(m.id) === 260046)).includes("rion")`), "native monster search does not expose unrelated legacy map names");
run(`openMonster(260046)`);
check(panel.innerHTML.includes("Native Map Spawn Locations") && panel.innerHTML.includes("Land of the Dead, Twilight") && !panel.innerHTML.includes("Rion"), "monster detail shows native map rows and hides legacy map badges for a native monster");

// ---- 6h. Native spawn tap opens the map and highlights that monster ----
run(`openMonster(220019)`);
check(panel.innerHTML.includes("Native Map Spawn Locations") && panel.innerHTML.includes('data-highlight-monster="220019"'), "native spawn row passes the monster ID for auto-highlight");
run(`openMap(DB.maps.find((m) => m.world_key === "WORLD_PORTOBELLOBATTLE2_01").id)`);
check(panel.innerHTML.includes("map-roster-card g-field-boss") && panel.innerHTML.includes("grade-tag g-field-boss"), "map roster cards show Field Boss grade color classes");
const capAuditRow = panel.innerHTML.split("<td>220019</td>")[1]?.split("</tr>")[0] || "";
check(capAuditRow.includes("grade-tag g-field-boss") && capAuditRow.includes("single-point rare") && !capAuditRow.includes("native rank differs"), "native spawn audit row recomputes the grade flag from the corrected Field Boss grade");
check(panel.innerHTML.includes('<div class="k50-drop-meta"><span>Lv 69</span><span class="grade-tag g-field-boss">Field Boss</span>'), "map item drop sources show colored grade tags");
const spawnTap = run(`(() => {
  const calls = [];
  const origOpenMap = openMap;
  const origHighlight = highlightMapMonster;
  openMap = function(id) { calls.push("open:" + id); };
  highlightMapMonster = function(id) { calls.push("highlight:" + id); };
  const fire = (attrs) => onClickDelegate({ target: { closest: (sel) => {
    if (sel === "[data-close]") return null;
    if (sel === "[data-act]") return { getAttribute: (k) => (k in attrs ? attrs[k] : null) };
    return null;
  } } });
  try {
    fire({ "data-act": "map", "data-id": "map::WORLD_PORTOBELLOBATTLE2_01", "data-highlight-monster": "220019" });
    fire({ "data-act": "map", "data-id": "map::WORLD_PORTOBELLOBATTLE2_01" });
  } finally {
    openMap = origOpenMap;
    highlightMapMonster = origHighlight;
  }
  return calls;
})()`);
check(spawnTap.length === 3 && spawnTap[0] === "open:map::WORLD_PORTOBELLOBATTLE2_01" && spawnTap[1] === "highlight:220019" && spawnTap[2] === "open:map::WORLD_PORTOBELLOBATTLE2_01", "tapping a native spawn opens the map and highlights that monster; plain map links do not auto-highlight");

// ---- 7. K68 matching is ID-strict (Lloyd 10267 vs 280080 collision) ----
const collision = run(`(() => {
  const k68 = { spawns: [{ monster_index: 280080, monster_name: "Lloyd", monster_level: 80, division_index: 3 }] };
  const newer = k68SpawnRecordsForMonster(k68, { id: 10267, name: "Lloyd", level: 80 });
  const exact = k68SpawnRecordsForMonster(k68, { id: 280080, name: "Lloyd", level: 80 });
  return { newer: newer.length, exact: exact.length };
})()`);
check(collision.newer === 0, "name+level collision does not assign spawn points to a different monster ID");
check(collision.exact === 1, "ID-strict K68 matching finds the exact monster ID");

// ---- 8. Native audit data consistency checks ----
check(nativeAudit.summary.native_matched_maps === 52 && nativeAudit.summary.unmatched_app_maps === 11, "audit covers 52 native-matched app maps and 11 unmatched app maps");
check(nativeAudit.deadman_common_points_all_variants === 156, "audit records 156 common Land of the Dead spatial locations");
check(nativeAudit.inferno_hound_investigation.monster_id === 210015 && nativeAudit.inferno_hound_investigation.native_character_record.drop_index === 0, "audit records Inferno Hound native Drop_Index 0 investigation");
const houndQuest = nativeAudit.inferno_hound_investigation.quest_link;
check(Boolean(houndQuest) && houndQuest.quest_index === 30301016340 && houndQuest.quest_title_en === "Way to Purification" && houndQuest.quest_type_enum === "SCOUT" && houndQuest.start_type_enum === "REMOTE" && houndQuest.start_map_index === 5 && houndQuest.play_type_enum === "HUNT", "audit records the Scout quest Way to Purification link on map 5");
check(houndQuest.hunt_record.hunt_target_type === 2 && houndQuest.hunt_record.hunt_target_index === 210015 && houndQuest.hunt_record.hunt_count === 1 && houndQuest.hunt_record.waypoint_index === 501 && houndQuest.hunt_records_targeting_this_monster === 1 && houndQuest.hunt_table_record_count === 559, "audit records the single cQuestPlayHuntTable record targeting Inferno Hound");
check(houndQuest.waypoint.name_en === "Al Quelt Moreza Crossroads" && houndQuest.waypoint.map_index === 5 && houndQuest.waypoint.distance_to_spawn_xz === 4.008 && houndQuest.automove.matches_spawn_point === true && houndQuest.automove.map_index === 5 && houndQuest.map5_division_17.monster_count === 1 && houndQuest.map5_division_17.spawn_list_rows === 1 && nativeAudit.inferno_hound_investigation.decision.includes("quest_target"), "audit records the waypoint, matching auto-move point and hound-only division 17");
check(nativeAudit.off_land_maps.length === 14 && nativeAudit.off_land_maps.every((m) => m.off_land_points > 0), "audit lists the 14 maps with off-art points");

if (failed) {
  console.error(`\nmaps/spawns pass UI checks: ${passed} passed, ${failed} failed`);
  process.exit(1);
}
console.log(`\nmaps/spawns pass UI checks: ${passed} passed, 0 failed`);
