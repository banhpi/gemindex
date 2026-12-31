// Behavior checks for region map cards, fitted map preview, and spawn-area
// highlight markers in static/js/app.js.
// Run: node tests/test_maps_spawns_pass.js

"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ROOT = path.join(__dirname, "..");
const APP_JS = path.join(ROOT, "static", "js", "app.js");
const SEARCH_JS = path.join(ROOT, "static", "js", "search.js");
const CSS = fs.readFileSync(path.join(ROOT, "static", "css", "styles.css"), "utf8");
const INDEX_HTML = fs.readFileSync(path.join(ROOT, "static", "index.html"), "utf8");
const appSrc = fs.readFileSync(APP_JS, "utf8");
const gem = JSON.parse(fs.readFileSync(path.join(ROOT, "data", "gem_loot_finder.json"), "utf8"));
const mm = JSON.parse(fs.readFileSync(path.join(ROOT, "data", "monster_map_complete.json"), "utf8"));
const k68 = JSON.parse(fs.readFileSync(path.join(ROOT, "data", "monster_map_spawn_drop_verified.json"), "utf8"));
const nativeRegions = JSON.parse(fs.readFileSync(path.join(ROOT, "data", "map_spawn_regions.json"), "utf8"));
const nativeAudit = JSON.parse(fs.readFileSync(path.join(ROOT, "data", "map_monster_spawn_audit.json"), "utf8"));
const zoneArt = JSON.parse(fs.readFileSync(path.join(ROOT, "static", "images", "maps", "zone_maps.json"), "utf8"));
const weekly = JSON.parse(fs.readFileSync(path.join(ROOT, "data", "weekly_dungeons.json"), "utf8"));
const k88FieldBosses = JSON.parse(fs.readFileSync(path.join(ROOT, "data", "research", "k88_field_bosses_pipeline", "web", "k88_field_bosses_web.json"), "utf8"));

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
const legend = fakeEl();
const regionMonsters = fakeEl();
regionMonsters.hidden = true;
clearBtn.hidden = true;
let regions = [];
let cards = [];
let bossMarkers = [];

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
      if (sel === "#map-spawn-legend") return legend;
      if (sel === "#map-region-monsters") return regionMonsters;
      return null;
    },
    querySelectorAll(sel) {
      if (sel.includes("spawn-region")) return regions;
      if (sel.includes("k50-monster-card")) return cards;
      if (sel.includes("map-loc-marker--fieldboss")) return bossMarkers;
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
  __weekly: weekly,
  __k88FieldBosses: k88FieldBosses,
};
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(APP_JS, "utf8"), sandbox, { filename: "static/js/app.js" });
vm.runInContext(fs.readFileSync(SEARCH_JS, "utf8"), sandbox, { filename: "static/js/search.js" });

function run(code) { return vm.runInContext(code, sandbox); }

run(`
  DB.items = __gem.items || [];
  DB.monsters = __gem.monsters || [];
  DB.maps = __gem.maps || [];
  DB.monster_codex = __gem.monster_codex || [];
  DB.fieldBosses = __k88FieldBosses;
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
  Object.assign(WEEKLY_DUNGEONS, __weekly);
  applyWeeklyDungeonDrops();
  monsterView = dedupeMonsters();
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
const heroTrialsGroup = groups.find((g) => g.area === "Hero Trials");
check(Boolean(heroTrialsGroup) && heroTrialsGroup.maps.length === 7 && heroTrialsGroup.maps.every((m) => /WORLD_WEEKLYDUNGEON/.test(m.world_key)), "the seven weekly halls group under the Hero Trials category");
const dungeonGroup = groups.find((g) => g.area === "Dungeon");
check(!dungeonGroup || dungeonGroup.maps.every((m) => !/WORLD_WEEKLYDUNGEON/.test(m.world_key)), "the Dungeon region no longer lists weekly hall maps");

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
check(panel.innerHTML.includes("data-act=\"highlight-map-monster\""), "monster roster includes a highlight-on-map button");
check(panel.innerHTML.includes('class="map-region-monsters" id="map-region-monsters" role="region" aria-label="Monsters in this area" aria-live="polite" hidden'), "map preview has a hidden, announced spawn-region monster list");
const previewOrder = ['class="map-stage"', 'id="map-region-monsters"', 'id="map-spawn-legend"'].map((s) => panel.innerHTML.indexOf(s));
check(previewOrder.every((i) => i >= 0) && previewOrder[0] < previewOrder[1] && previewOrder[1] < previewOrder[2], "spawn-region monster list sits directly under the map art, above the spawn legend");
check(panel.innerHTML.includes('class="btn sm map-stats-btn" data-act="monster" data-id="210015"') && panel.innerHTML.includes(">Monster stats</button>"), "each map monster card has a Monster stats button that opens the monster details");
check(panel.innerHTML.includes('<nav class="map-jump-bar" aria-label="Map sections">') && panel.innerHTML.includes('data-target="map-monsters-section"') && panel.innerHTML.includes('data-target="map-items-section"') && panel.innerHTML.includes('data-target="map-data-notes"'), "map detail has jump controls for monsters, items and data notes");
check(panel.innerHTML.includes(">◎ Highlight on map (") && /title="Highlight \d+ map regions? drawn from \d+ native points?"/.test(panel.innerHTML), "monster highlight buttons label map regions separately from native spawn points");
check(panel.innerHTML.includes("map-roster-card g-elite") && panel.innerHTML.includes("grade-tag g-elite"), "map roster cards show grade color classes");
check(panel.innerHTML.includes("native-spawn-table") && panel.innerHTML.includes("Native spawn audit (10 monsters)"), "native per-monster spawn audit table is in map detail");
check(panel.innerHTML.includes('onerror="mapArtError(this)"'), "map preview uses the shared map art error handler");
check(appSrc.includes("function mapArtError(img)") && appSrc.includes('<span class="map-art-placeholder">Map preview unavailable</span>') && appSrc.includes("box.querySelector(\".map-marker-layer\")"), "map art error handler shows the placeholder and hides the marker layer");
const dataNotesPos = panel.innerHTML.indexOf('id="map-data-notes"');
check(dataNotesPos > panel.innerHTML.indexOf("Monsters here (") && dataNotesPos > panel.innerHTML.indexOf("Obtainable items ("), "data notes sit below the monster and item lists");
check(panel.innerHTML.includes('<details class="k50-collapsible-section map-data-notes" id="map-data-notes">'), "data notes are closed by default");
const dataNotesHtml = panel.innerHTML.slice(dataNotesPos);
check(dataNotesHtml.includes("Native spawn audit (10 monsters)") && dataNotesHtml.includes("k68-spawn-table") && dataNotesHtml.includes('aria-label="Data coverage"') && dataNotesHtml.includes("Native spawn regions from PatchTable K77"), "data notes hold coverage, spawn source note, native spawn audit and legacy K68 table");
check(panel.innerHTML.includes('data-act="show-all-map-monsters"') && panel.innerHTML.includes("Show all 10 monsters"), "monster list has a Show all 10 monsters control");
check(panel.innerHTML.includes('data-act="show-all-map-items"') && panel.innerHTML.includes("Show all 129 items"), "item list has a Show all 129 items control");
const extraMonsters = (panel.innerHTML.match(/class="k50-monster-card map-roster-card[^"]*map-list-extra"[^>]* hidden>/g) || []).length;
check(extraMonsters === 5, "Al Quelt shows 5 monster cards by default and hides the other 5");
const extraItems = (panel.innerHTML.match(/class="k50-item-tile map-list-extra"[^>]* hidden>/g) || []).length;
check(extraItems === 124, "Al Quelt shows 5 item tiles by default and hides the other 124");
const visiblePreviewMonsters = (panel.innerHTML.match(/class="k50-monster-card map-roster-card[^"]*"[^>]*>/g) || []).filter((tag) => !tag.includes(" hidden")).length;
check(visiblePreviewMonsters === 5, "only the first five monster cards are visible in the default state");
check(panel.innerHTML.includes('id="map-item-search"') && panel.innerHTML.includes('data-act="map-item-type"'), "large item lists have a search field and type chips");
const chipOrder = [">All (129)<", ">Materials and pieces (17)<", ">Consumables (10)<", ">Equipment (102)<"].map((s) => panel.innerHTML.indexOf(s));
check(chipOrder.every((i) => i > 0) && chipOrder.every((i, k) => k === 0 || i > chipOrder[k - 1]), "item type chips list practical types first with player-facing labels and local counts");
const rosterMetas = [...panel.innerHTML.matchAll(/<div class="k50-monster-meta">([\s\S]*?)<\/div>/g)].map((m) => m[1]);
const itemMetas = [...panel.innerHTML.matchAll(/<div class="k50-item-meta">([\s\S]*?)<\/div>/g)].map((m) => m[1]);
check(rosterMetas.length === 10 && rosterMetas.every((b) => !b.includes("ID ")) && itemMetas.length === 129 && itemMetas.every((b) => !b.includes("ID ")), "default monster and item rows hide IDs");
check(itemMetas.slice(0, 5).every((b) => b === "Material") && itemMetas.every((b) => !b.includes("Etc")) && itemMetas.includes("Monster Piece"), "default item rows show player-facing categories instead of the raw Etc type");
check(panel.innerHTML.includes('<div class="k50-detail-id">Monster ID 210015</div>') && /class="k50-detail-id">Item ID \d+</.test(panel.innerHTML), "IDs stay in the expanded monster and item detail panels");
const koreanMap = run(`DB.maps.find((m) => m.name_ko && !(MAP_META[m.world_key] && MAP_META[m.world_key].hidden_test))`);
check(Boolean(koreanMap && koreanMap.name_ko), "found a map with a Korean source name");
const koreanCard = run(`mapCard(${JSON.stringify(koreanMap)})`);
check(!koreanCard.includes("ko-name"), "map cards hide the Korean source name by default");
run(`openMap(${JSON.stringify(koreanMap.id)})`);
const koreanTitle = panel.innerHTML.split('class="m-title"')[1]?.split("</div>")[0] || "";
check(!koreanTitle.includes("ko-name"), "map detail title hides the Korean source name");
const koreanNotes = panel.innerHTML.slice(panel.innerHTML.indexOf('id="map-data-notes"'));
check(koreanNotes.includes('lang="ko"') && koreanNotes.includes("Source map name"), "Korean source name is kept inside Data notes");
run(`openMap(DB.maps.find((m) => m.world_key === ${JSON.stringify(nativeWk)}).id)`);
check(!appSrc.includes("${mapCount} zones") && appSrc.includes("${mapCount} maps") && !appSrc.includes("patch-inferred · zones"), "Home map card says maps, not zones");
const zeroItemsMap = run(`visibleMaps().find((m) => { const wk = mapStats(m).worldKey; return buildMapMonsterRoster(wk).length > 0 && buildMapItemGrid(wk).length === 0; })`);
check(Boolean(zeroItemsMap), "found a map with monsters but no recorded items");
if (zeroItemsMap) {
  run(`openMap(${JSON.stringify(zeroItemsMap.id)})`);
  const zeroSection = panel.innerHTML.split('id="map-items-section"')[1]?.split("</details>")[0] || "";
  check(zeroSection.includes("Obtainable items (0)") && zeroSection.includes("No obtainable items recorded for the monsters on this map.") && !zeroSection.includes('id="map-item-empty" hidden'), "zero-item maps show an items empty message instead of a blank box");
  check(!zeroSection.includes("map-item-search") && !zeroSection.includes("show-all-map-items"), "zero-item maps have no item search or Show all controls");
  run(`openMap(DB.maps.find((m) => m.world_key === ${JSON.stringify(nativeWk)}).id)`);
}
check(panel.innerHTML.includes("k68-spawn-table") && panel.innerHTML.includes("legacy subset"), "legacy K68 table remains collapsed and marked legacy");
check(CSS.includes(".map-artbox--detail") && /object-fit:\s*contain/.test(CSS), "detail preview uses object-fit contain");
check(/\.map-artbox--card \.map-artimg\s*\{[^}]*position:\s*absolute[^}]*height:\s*100%/.test(CSS), "map card art is pinned inside its art box");
check(/\.map-artbox--detail \.map-artimg\s*\{[^}]*position:\s*absolute[^}]*inset:\s*0/.test(CSS), "map detail art is pinned inside its art box");
check(/\.map-artbox--zone \.map-artimg\s*\{[^}]*inset:\s*8px[^}]*width:\s*calc\(100% - 16px\)/.test(CSS), "zone map art inset matches the spawn overlay");
check(CSS.includes(".map-detail-layout") && CSS.includes(".spawn-region.is-highlighted") && CSS.includes(".map-region-layer"), "map detail and region highlight/mask styles exist");
check(CSS.includes(".map-stats-btn") && CSS.includes(".map-region-monster-btn") && CSS.includes(".map-region-monsters[hidden]"), "monster stats and spawn-region monster list styles exist");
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
run(`byId.monster.set(101, { id: 101, name: "Alpha Wolf", level: 5 }); byId.monster.set(102, { id: 102, name: "Beta Wolf", level: 5 });`);
run(`highlightMapMonsterIds("102", "Beta Wolf · Lv 5")`);
check(regions[0].classList.contains("is-highlighted") && !regions[0].classList.contains("is-dimmed"), "matching spawn region is highlighted");
check(regions[1].classList.contains("is-dimmed"), "non-matching spawn region is dimmed");
check(cards[1].classList.contains("is-map-highlighted") && !cards[0].classList.contains("is-map-highlighted"), "matching roster card is highlighted");
check(status.textContent === "Highlighted: Beta Wolf · Lv 5 · shared with Alpha Wolf", "highlight status names monsters that share the region");
check(regionMonsters.hidden === false && regionMonsters.innerHTML.includes("Monster in this area") && regionMonsters.innerHTML.includes('data-act="monster" data-id="102"') && regionMonsters.innerHTML.includes("Beta Wolf") && regionMonsters.innerHTML.includes("Lv 5"), "selecting a spawn region shows a tappable button for its monster");
const multiArea = run(`mapRegionMonstersHtml("101,102")`);
check(multiArea.includes("Monsters in this area (2)") && multiArea.includes('data-act="monster" data-id="101"') && multiArea.includes('data-act="monster" data-id="102"'), "a shared spawn region lists every monster in it as its own stats button");
run(`byId.monster.set(999, { id: 999, name: "<b>Bad</b> Wolf", level: 1 });`);
const escapedArea = run(`mapRegionMonstersHtml("999")`);
check(escapedArea.includes("&lt;b&gt;Bad&lt;/b&gt; Wolf") && !escapedArea.includes("<b>Bad</b>"), "spawn-region monster names are escaped in button markup");
run(`byId.monster.delete(999);`);
check(clearBtn.hidden === false, "clear highlight button becomes visible");
run("clearMapHighlight()");
check(!regions[0].classList.contains("is-highlighted") && !regions[1].classList.contains("is-dimmed"), "clear removes region highlight states");
check(!cards[0].classList.contains("is-map-highlighted") && !cards[1].classList.contains("is-map-highlighted"), "clear removes roster highlight state");
check(clearBtn.hidden === true, "clear hides the clear-highlight button");
check(status.textContent === "All monsters", "clear resets status text");
check(regionMonsters.hidden === true && regionMonsters.innerHTML === "", "clear hides the spawn-region monster list");
run(`byId.monster.delete(101); byId.monster.delete(102);`);
// Shared names stop at three and add a count.
regions = [fakeToken({ "data-monster-ids": "101,102,103,104,105" })];
cards = [fakeToken({ "data-monster-id": "101" })];
run(`byId.monster.set(101, { id: 101, name: "Alpha", level: 5 }); [102,103,104,105].forEach((id, i) => byId.monster.set(id, { id, name: "Share " + (i + 1), level: 5 }));`);
run(`highlightMapMonsterIds("101", "Alpha")`);
check(status.textContent === "Highlighted: Alpha · shared with Share 1, Share 2, Share 3 +1 more", "shared monster names stop at three and add a count");
run(`[101,102,103,104,105].forEach((id) => byId.monster.delete(id));`);
run("clearMapHighlight()");

// ---- 4b. Field boss spawn highlight uses the monster icon, not a green region ----
bossMarkers = [fakeToken({ "data-boss-id": "220022" })];
regions = [
  fakeToken({ "data-monster-ids": "220022", "data-boss-id": "220022", "data-boss-name": "Muertos Chief" }),
  fakeToken({ "data-monster-ids": "260091" }),
];
cards = [fakeToken({ "data-monster-id": "220022" }), fakeToken({ "data-monster-id": "260091" })];
run(`highlightMapMonsterIds("220022", "Spawn region div 22")`);
check(regions[0].classList.contains("is-boss-highlighted") && !regions[0].classList.contains("is-highlighted"), "a highlighted Field boss region avoids the green highlight class");
check(regions[1].classList.contains("is-dimmed") && !regions[1].classList.contains("is-highlighted"), "other spawn regions dim when a Field boss is highlighted");
check(bossMarkers[0].classList.contains("is-boss-highlighted"), "the Field boss monster icon receives the highlight");
check(status.textContent === "Field boss: Muertos Chief · Lv 90" && status.classList.contains("is-boss-highlighted"), "highlight status names the Field boss and switches off green");
check(clearBtn.classList.contains("is-boss-highlighted") && clearBtn.hidden === false, "clear highlight button uses the Field boss highlight style");
check(legend.classList.contains("is-boss-highlighted"), "the spawn legend switches from the green swatch to the Field boss icon");
check(cards[0].classList.contains("is-map-highlighted") && !cards[1].classList.contains("is-map-highlighted"), "the Field boss roster card is highlighted");
run("clearMapHighlight()");
check(!regions[0].classList.contains("is-boss-highlighted") && !regions[1].classList.contains("is-dimmed") && !bossMarkers[0].classList.contains("is-boss-highlighted"), "clear removes the Field boss region and icon highlight");
check(status.textContent === "All monsters" && !status.classList.contains("is-boss-highlighted") && clearBtn.hidden === true && !clearBtn.classList.contains("is-boss-highlighted") && !legend.classList.contains("is-boss-highlighted"), "clear resets the Field boss status, clear button and legend");
run(`highlightMapMonsterIds("260091", "Demonio")`);
check(regions[1].classList.contains("is-highlighted") && !regions[0].classList.contains("is-highlighted") && regions[0].classList.contains("is-dimmed"), "normal monsters keep the green region highlight");
check(!bossMarkers[0].classList.contains("is-boss-highlighted") && status.textContent === "Highlighted: Demonio" && !status.classList.contains("is-boss-highlighted") && !clearBtn.classList.contains("is-boss-highlighted") && !legend.classList.contains("is-boss-highlighted"), "normal monster highlight does not light the Field boss icon or use boss colors");
run("clearMapHighlight()");
regions = [];
cards = [fakeToken({ "data-monster-id": "220001" })];
bossMarkers = [fakeToken({ "data-boss-id": "220001" })];
run(`highlightMapMonsterIds("220001", "Spawn region div 49")`);
check(bossMarkers[0].classList.contains("is-boss-highlighted"), "an off-land Field boss still highlights its icon without a region");
check(status.textContent === "Field boss: Hill Giant · Lv 13 · spawn point off visible map art", "off-land Field boss highlight explains the off-art icon");
run("clearMapHighlight()");
regions = []; cards = []; bossMarkers = [];

// ---- 4c. Field boss map markup and region tagging ----
const bossRegionCounts = run(`(function(){ var tagged = 0, offLand = 0; (DB.fieldBosses.bosses || []).forEach(function(b){ (b.maps || []).forEach(function(e){ var o = buildNativeSpawnOverlay(e.world_key, e.app_map_id); var n = (o.html.match(/spawn-region--fieldboss/g) || []).length; if (n === 1) tagged++; if (n === 0) offLand++; }); }); return { tagged: tagged, offLand: offLand }; })()`);
check(bossRegionCounts.tagged === 16 && bossRegionCounts.offLand === 3, "16 on-land Field boss regions are tagged for icon highlighting and 3 off-land entries have no region");
run(`openMap(DB.maps.find((m) => m.world_key === "WORLD_LOSTOLDOSBATTLE_01").id)`);
const muertosHtml = panel.innerHTML;
check(muertosHtml.includes('class="spawn-region spawn-region--fieldboss"') && muertosHtml.includes('data-boss-id="220022"') && !muertosHtml.includes("data-boss-name="), "Muertos Chief's spawn region carries only the Field boss id needed for icon highlighting");
const muertosBossSection = (muertosHtml.match(/<details class="k50-collapsible-section map-boss-section"[\s\S]*?<\/details>/) || [""])[0];
check(muertosBossSection.includes("map-boss-highlight-btn") && muertosBossSection.includes('data-act="highlight-map-monster" data-id="220022"') && muertosBossSection.includes("map-highlight-btn-icon") && muertosBossSection.includes("Highlight spawn") && muertosBossSection.includes("Open boss"), "the always-visible Field bosses section has an icon Highlight spawn action beside Open boss");
check(muertosHtml.includes("map-roster-card--fieldboss") && muertosHtml.includes("map-highlight-btn--fieldboss") && muertosHtml.includes("map-highlight-btn-icon") && muertosHtml.includes('src="static/images/maps/marker_field_boss.webp"'), "the Field boss roster card uses the monster icon in its map highlight button");
const muertosRosterButton = (muertosHtml.match(/<button[^>]*class="btn sm map-highlight-btn map-highlight-btn--fieldboss"[^>]*>[\s\S]*?<\/button>/) || [""])[0];
check(muertosRosterButton.includes("map-highlight-btn-icon") && muertosRosterButton.includes("> Highlight on map (1 region)</button>") && !muertosRosterButton.includes("◎"), "the Field boss highlight button keeps its region count and replaces the green ◎ icon");
run(`openMap(DB.maps.find((m) => m.world_key === "WORLD_REBOLDOEUXBATTLE4_01").id)`);
const hillHtml = panel.innerHTML;
check(!hillHtml.includes("spawn-region--fieldboss") && hillHtml.includes("map-loc-marker map-loc-marker--fieldboss map-loc-marker--offland"), "Hill Giant's off-land map has the icon marker but no visible boss region");
check(hillHtml.includes("map-roster-card--fieldboss") && hillHtml.includes('title="Highlight the Field boss monster icon on the map"') && hillHtml.includes("1 of 1 spawn point outside map art"), "Hill Giant's card can highlight the off-land Field boss icon and notes the off-art spawn");
check(CSS.includes(".spawn-region.is-boss-highlighted") && CSS.includes(".map-loc-marker--fieldboss.is-boss-highlighted") && CSS.includes("field-boss-marker-ring") && CSS.includes("prefers-reduced-motion: reduce"), "Field boss icon highlight, pulse ring and reduced-motion rule exist");
const bossRegionCss = CSS.slice(CSS.indexOf(".spawn-region.is-boss-highlighted"), CSS.indexOf("}", CSS.indexOf(".spawn-region.is-boss-highlighted")));
check(!bossRegionCss.includes("62, 230, 168"), "the Field boss region highlight has no green fill");
check(CSS.includes(".map-roster-card--fieldboss.is-map-highlighted") && CSS.includes(".map-highlight-btn--fieldboss") && CSS.includes("#map-highlight-status.is-boss-highlighted") && CSS.includes(".map-clear-highlight.is-boss-highlighted"), "Field boss card, button, status and clear controls use gold icon styling");
check(muertosHtml.includes('id="map-spawn-legend"') && muertosHtml.includes("map-spawn-legend-boss") && muertosHtml.includes("Field boss icon highlighted") && CSS.includes(".map-spawn-legend.is-boss-highlighted .map-spawn-legend-boss { display: inline-flex; }"), "the spawn legend swaps the green Highlighted key for the Field boss icon key");
const keyNav = run(`(function(){
  var evt = null;
  globalThis.MouseEvent = function(type, opts) { this.type = type; this.opts = opts; };
  var act = { matches: function() { return false; }, closest: function(sel) { return sel === "[data-act]" ? act : null; }, getAttribute: function() { return null; }, dispatchEvent: function(e) { evt = e; } };
  var prevented = false;
  onKeydownDelegate({ key: "Enter", target: act, preventDefault: function() { prevented = true; } });
  var out = { prevented: prevented, type: evt && evt.type, bubbles: !!(evt && evt.opts && evt.opts.bubbles) };
  delete globalThis.MouseEvent;
  return out;
})()`);
check(keyNav.prevented && keyNav.type === "click" && keyNav.bubbles, "Enter on an SVG spawn region dispatches a bubbling click instead of throwing");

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
const cardSlice = (html, id) => {
  const rest = html.split(`data-monster-id="${id}"`)[1] || "";
  return rest.split('<div class="map-list-more"')[0].split('data-monster-id="')[0].split('<details class="k50-collapsible-section map-items-section"')[0];
};
const infernoCard = cardSlice(panel.innerHTML, "210015");
check(infernoCard.includes("Quest target") && infernoCard.includes("grade-tag g-elite") && !infernoCard.includes("Native rank: Elite") && infernoCard.includes("Drop_Index 0") && !infernoCard.includes("Field-check conflict") && !infernoCard.includes("Single-point rare"), "Inferno Hound card shows quest target and Drop_Index 0 evidence with Elite grade color, without a stale native-rank difference badge, conflict or single-point badges");
check(infernoCard.includes("Highlight on map (1 region)") && infernoCard.includes('title="Highlight 1 map region drawn from 1 native point"'), "Inferno Hound button states its one map region and one native point");
const infernoHeader = infernoCard.split('class="k50-monster-detail-panel"')[0] || "";
check(infernoHeader.includes("k50-monster-meta") && !infernoHeader.includes("ID 210015"), "Inferno Hound default row hides the monster ID");
check(infernoCard.includes("The open-field check saw no Inferno Hound") && infernoCard.includes("Way to Purification") && infernoCard.includes("targets it here, which fits a quest-only target"), "Inferno Hound card shows a short quest-target note");
check(!infernoCard.includes("cMonsterSpawnListTable") && !infernoCard.includes("cQuestPlayHuntTable") && !infernoCard.includes("cQuestAutomoveTable") && !infernoCard.includes("Division 17 contains only this spawn"), "Inferno Hound card does not show the long technical spawn note");
const infernoDataNotes = panel.innerHTML.slice(panel.innerHTML.indexOf('id="map-data-notes"'));
check(infernoDataNotes.includes("Scout quest Way to Purification") && infernoDataNotes.includes("waypoint 501") && infernoDataNotes.includes("Al Quelt Moreza Crossroads") && infernoDataNotes.includes("cQuestAutomoveTable") && infernoDataNotes.includes("spawn point 47"), "Inferno Hound technical spawn evidence stays in Data notes");
const shortNoteEntries = Object.values(nativeRegions.maps).flatMap((m) => (m.monsters || []).filter((nm) => nm.short_note).map((nm) => ({ id: nm.monster_id, flags: nm.flags || [], short: nm.short_note })));
check(shortNoteEntries.length === 1 && shortNoteEntries[0].id === 210015 && shortNoteEntries[0].flags.includes("quest_target") && shortNoteEntries[0].short.length < 200, "only the Inferno Hound has a player-facing short note");
check(infernoEntry.native.on_land_points === 1 && infernoEntry.native.spawn_points[0].px === 214.96 && infernoEntry.native.spawn_points[0].py === 302.53, "Inferno Hound single point projects onto visible land") ;

// ---- 6d. Weekly maps have real zone art and all points on visible land ----
check(Boolean(zoneArt.WORLD_WEEKLYDUNGEONFRI_01 && zoneArt.WORLD_WEEKLYDUNGEONFRI_01.file.includes("jaquindungeon5")), "Friday weekly map uses the extracted JaquinDungeon5 zone tile");
check(Boolean(zoneArt.WORLD_WEEKLYDUNGEONSAT_01 && zoneArt.WORLD_WEEKLYDUNGEONSAT_01.file.includes("jaquindungeon6")), "Saturday weekly map uses the extracted JaquinDungeon6 zone tile");
run(`openMap(DB.maps.find((m) => m.world_key === "WORLD_WEEKLYDUNGEONFRI_01").id)`);
check(panel.innerHTML.includes("Gentle Hall of Hearts") && panel.innerHTML.includes("spawn-region") && panel.innerHTML.includes("All 101 native spawn-point rows project onto visible map art"), "Friday weekly map shows real spawn regions with all 101 points on visible art");
const friItemsSection = panel.innerHTML.split('id="map-items-section"')[1]?.split("</details>")[0] || "";
check(friItemsSection.includes("Obtainable items (3)") && friItemsSection.includes("Hero Piece RandomBox of Hearts") && !friItemsSection.includes("Magic Mineral Ore") && !friItemsSection.includes("Bloody Mary Staff"), "Friday weekly map shows the 3 native cDropTable items and no old equipment rows");
const phobitanCard = cardSlice(panel.innerHTML, "280105");
check(!phobitanCard.includes("no recorded drops") && phobitanCard.includes("3 drops") && !phobitanCard.includes("map-monster-audit-note"), "weekly Phobitan card shows its native drops instead of the old zero-drop gap");
check((panel.innerHTML.match(/class="btn sm map-stats-btn"/g) || []).length === 8 && panel.innerHTML.includes('data-act="monster" data-id="280105"'), "all eight Friday Hero Trials monsters have a Monster stats button");
const weeklyDataNotes = panel.innerHTML.slice(panel.innerHTML.indexOf('id="map-data-notes"'));
check(weeklyDataNotes.includes("Weekly dungeon drop check") && weeklyDataNotes.includes("Drop_Index 6501") && weeklyDataNotes.includes("Drops: Vis, Crystal, Hero Piece RandomBox of Hearts.") && weeklyDataNotes.includes("Only hall drops are shown.") && !weeklyDataNotes.includes("Monster Piece") && !weeklyDataNotes.includes("filter_nonmatching_codex_drops"), "weekly drop check in Data notes lists only the hall drops and no Monster Pieces");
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

// ---- 6i. Map monster stats buttons open the same details modal as a Field boss icon ----
const statsClick = run(`(() => {
  let opened = null;
  const originalOpenMonster = openMonster;
  openMonster = function(id) { opened = id; };
  try {
    onClickDelegate({ target: { closest: (sel) => {
      if (sel === "[data-close]") return null;
      if (sel === "[data-act]") return { getAttribute: (k) => (k === "data-act" ? "monster" : (k === "data-id" ? "280105" : null)) };
      return null;
    } } });
  } finally {
    openMonster = originalOpenMonster;
  }
  return opened;
})()`);
check(statsClick === 280105, "tapping a map monster stats button opens that monster details modal");
const regionReveal = run(`(() => {
  const calls = [];
  const originalHighlight = highlightMapMonsterIds;
  const originalReveal = revealMapPreview;
  highlightMapMonsterIds = function(ids, label) { calls.push("highlight:" + ids + ":" + label); };
  revealMapPreview = function() { calls.push("reveal"); };
  try {
    const attrs = { "data-act": "highlight-map-marker", "data-label": "Spawn region div 1", "data-monster-ids": "101,102" };
    onClickDelegate({ target: { closest: (sel) => {
      if (sel === "[data-close]") return null;
      if (sel === "[data-act]") return { getAttribute: (k) => (k in attrs ? attrs[k] : null) };
      return null;
    } } });
  } finally {
    highlightMapMonsterIds = originalHighlight;
    revealMapPreview = originalReveal;
  }
  return calls;
})()`);
check(regionReveal.length === 2 && regionReveal[0] === "highlight:101,102:Spawn region div 1" && regionReveal[1] === "reveal", "tapping a spawn region shows its monster list and brings the map preview into view");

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
