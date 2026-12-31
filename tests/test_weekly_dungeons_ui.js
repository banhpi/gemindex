// Behavior tests for the Hero Trials weekly dungeon panel in Maps.
// Run: node tests/test_weekly_dungeons_ui.js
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
const weekly = JSON.parse(fs.readFileSync(path.join(ROOT, "data", "weekly_dungeons.json"), "utf8"));
const k78web = JSON.parse(fs.readFileSync(path.join(ROOT, "data", "research", "k78_hero_pipeline", "web", "k78_heroes_web.json"), "utf8"));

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
  __weekly: weekly, __k78web: k78web,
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
  DB.characters = (__k78web.heroes || []).map((h) => Object.assign({}, h));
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
  Object.assign(WEEKLY_DUNGEONS, __weekly);
  applyWeeklyDungeonDrops();
  monsterView = dedupeMonsters();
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
function weeklyHtmlFor(worldKey, iso) {
  return run(`weeklyDungeonHtml(${JSON.stringify(worldKey)}, new Date(${JSON.stringify(iso)}))`);
}
function weeklyDayCard(html, key) {
  const marker = `data-weekly-day="${key}"`;
  const at = html.indexOf(marker);
  if (at < 0) return "";
  const start = html.lastIndexOf("<li", at);
  const end = html.indexOf("</li>", at);
  return start >= 0 && end > start ? html.slice(start, end + 5) : "";
}
function escHtml(s) {
  return String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

// ---- 1. Data wiring ----
assertEqual(run(`WEEKLY_DUNGEONS.days.length`), 7, "the app loads all seven weekly dungeon days");
assertEqual(run(`weeklyOpenHourUtc()`), 4, "the weekly dungeon opens at 04:00 UTC");
assertEqual(run(`weeklyDungeonForWorld("WORLD_WEEKLYDUNGEONWED_01").hall_name`), "Hall of Floods", "weeklyDungeonForWorld resolves Wednesday's hall");
assertEqual(run(`weeklyDungeonForWorld("WORLD_AUCHBATTLE_01")`), null, "weeklyDungeonForWorld returns null for a non-weekly map");
assert(weekly.days.every((d) => gem.maps.some((m) => m.world_key === d.world_key)), "every weekly dungeon world key exists in the Maps database");

// ---- 2. Game-day clock (04:00 UTC reset) ----
const monNoon = run(`weeklyDungeonClock(new Date("2026-01-05T12:00:00Z"))`);
assertEqual(monNoon.dayKey, "MON", "Monday noon UTC is the Monday game day");
assertEqual(monNoon.dayIndex, 0, "Monday indexes the first game day");
assertEqual(monNoon.dayName, "Monday", "the clock names Monday from the data");
assertEqual(monNoon.today.hall_name, "Hall of Ages", "Monday's clock entry points at the Hall of Ages");
assertEqual(monNoon.msUntilChange, 16 * 3600000, "Monday noon UTC counts 16 hours to the Tuesday 04:00 UTC change");

const monEarly = run(`weeklyDungeonClock(new Date("2026-01-05T00:00:00Z"))`);
assertEqual(monEarly.dayKey, "SUN", "Monday 00:00 UTC still belongs to the Sunday game day");
assertEqual(monEarly.dayName, "Sunday", "the early Monday clock names Sunday");
assertEqual(monEarly.msUntilChange, 4 * 3600000, "Monday 00:00 UTC counts 4 hours to the game-day change");

const tueBefore = run(`weeklyDungeonClock(new Date("2026-01-06T03:30:00Z"))`);
assertEqual(tueBefore.dayKey, "MON", "Tuesday 03:30 UTC is still the Monday game day");
assertEqual(tueBefore.dayName, "Monday", "the banner keeps Monday until 04:00 UTC");
assertEqual(tueBefore.msUntilChange, 30 * 60000, "Tuesday 03:30 UTC counts 30 minutes to the change");

const tueAt = run(`weeklyDungeonClock(new Date("2026-01-06T04:00:00Z"))`);
assertEqual(tueAt.dayKey, "TUE", "Tuesday 04:00 UTC starts the Tuesday game day");
assertEqual(tueAt.dayName, "Tuesday", "the banner switches to Tuesday at 04:00 UTC");
assertEqual(tueAt.msUntilChange, 24 * 3600000, "Tuesday 04:00 UTC counts 24 hours to the next change");

const sunLate = run(`weeklyDungeonClock(new Date("2026-01-11T20:00:00Z"))`);
assertEqual(sunLate.dayKey, "SUN", "Sunday 20:00 UTC is the Sunday game day");
assertEqual(sunLate.dayName, "Sunday", "the clock names Sunday from the data");
assertEqual(sunLate.msUntilChange, 8 * 3600000, "Sunday 20:00 UTC counts 8 hours to Monday 04:00 UTC");

assertEqual(run(`weeklyDurationText(30 * 60000)`), "30m", "durations under an hour show minutes");
assertEqual(run(`weeklyDurationText((5 * 60 + 12) * 60000)`), "5h 12m", "durations show hours and minutes");
assertEqual(run(`weeklyDurationText(0)`), "0m", "zero duration shows 0m");
assertEqual(run(`weeklyDurationText(-5000)`), "0m", "negative durations clamp to 0m");
assertEqual(run(`weeklyDurationText((2 * 24 + 3) * 3600000)`), "2d 3h", "durations over a day show days and hours");

run(`WEEKLY_DUNGEONS.open_hour_utc = 6;`);
const altBefore = run(`weeklyDungeonClock(new Date("2026-01-06T05:00:00Z"))`);
const altAt = run(`weeklyDungeonClock(new Date("2026-01-06T06:00:00Z"))`);
assertEqual(altBefore.dayKey, "MON", "the reset hour is driven by the data, not a fixed 04:00");
assertEqual(altAt.dayKey, "TUE", "the data-driven reset hour starts Tuesday at 06:00 UTC");
run(`WEEKLY_DUNGEONS.open_hour_utc = 4;`);

// ---- 3. Monday map viewed on Monday noon UTC: only Monday's hall data ----
const MON = "WORLD_WEEKLYDUNGEONMON_01";
const TUE = "WORLD_WEEKLYDUNGEONTUE_01";
const SUN = "WORLD_WEEKLYDUNGEONSUN_01";
const monDestId = run(`GEM_MAP_BY_WK.get("WORLD_WEEKLYDUNGEONMON_01").id`);
const monResetText = run(`weeklyResetTimeText(weeklyDungeonClock(new Date("2026-01-05T12:00:00Z")))`);
assert(monResetText.includes("04:00 UTC"), "the reset label keeps the native 04:00 UTC time");
assert(monResetText === "04:00 UTC" || monResetText.endsWith("(04:00 UTC)"), "the reset label puts the viewer's local time before 04:00 UTC");
const monHtml = weeklyHtmlFor(MON, "2026-01-05T12:00:00Z");
assert(monHtml.includes('<details class="k50-collapsible-section map-weekly-section" id="map-weekly-section" data-weekly-clock-day="MON" open>'), "the weekly panel is an open collapsible section tagged with its game day");
assert(monHtml.includes('data-weekly-next-day="Tuesday"') && monHtml.includes(`data-weekly-next-at="${monResetText}"`), "the weekly countdown carries the data hooks the rollover ticker uses");
assert(monHtml.includes(`data-until="${Date.parse("2026-01-06T04:00:00Z")}"`), "the countdown carries the exact UTC reset time");
assert(monHtml.includes("Hero Trials weekly dungeon · Monday") && monHtml.includes(`Open only on Monday · day changes at ${monResetText}`), "the weekly panel header states the selected hall's day and reset time");
assert(monHtml.includes("Today in game") && !monHtml.includes("Today in game (UTC)") && monHtml.includes('<strong class="map-weekly-now-day">Monday</strong>'), "the Today in game banner names the current game day");
assert(monHtml.includes("Monday Dungeon · Hall of Ages") && monHtml.includes('class="map-weekly-open map-weekly-open--today" data-act="map-exit"'), "the Today in game banner names today's hall and links to its map");
assert(monHtml.includes(`Game day changes to Tuesday at ${monResetText} · in 16h 0m`), "the banner counts down to the next game day in local time and UTC");
for (const rule of ["Family Lv 20", "Recommended Battle Power 148,000", "30 min free each week", "up to 20 h reserve"]) {
  assert(monHtml.includes(rule), "the rules strip shows " + rule);
}
assertEqual((monHtml.match(/data-weekly-day="/g) || []).length, 1, "the weekly panel lists only the selected map's day card");
assertEqual((monHtml.match(/<li class="map-weekly-day/g) || []).length, 1, "the selected weekly day is one list card");
assertEqual((monHtml.match(/data-act="map-exit"/g) || []).length, 1, "the Today in game shortcut is the only map link in the panel");
assert(monHtml.includes(`data-act="map-exit" data-id="${monDestId}"`), "the Today in game shortcut opens today's hall map");
assert(monHtml.includes('<li class="map-weekly-day is-today is-current" data-weekly-day="MON">'), "Monday's card is highlighted as today and as this map");
const monCard = weeklyDayCard(monHtml, "MON");
assert(monCard.includes("Today · open now") && monCard.includes("This map") && !monCard.includes('data-act="map-exit"'), "Monday's card carries Today and This map badges without a duplicate map link");
assertEqual(weeklyDayCard(monHtml, "TUE"), "", "Monday's panel does not render Tuesday's day card");
assert(monCard.includes("Monday Dungeon · Old Hall of Ages · Open only on Monday"), "Monday's card names its dungeon, native map and open day");
assert(monCard.includes("Allowed heroes (10)"), "Monday's card shows its allowed-hero count");
assert(monCard.includes("Drop pool:") && monCard.includes("3 items") && monCard.includes("Vis, Crystal, Hero Piece RandomBox of Ages") && !monCard.includes("Monster Piece"), "Monday's card lists the hall's three drops and leaves out Monster Pieces");
const friHtml = weeklyHtmlFor("WORLD_WEEKLYDUNGEONFRI_01", "2026-01-05T12:00:00Z");
const friCard = weeklyDayCard(friHtml, "FRI");
assertEqual((friHtml.match(/data-weekly-day="/g) || []).length, 1, "the Friday map page shows only the Friday day card");
assert(friCard.includes("Drop pool:") && friCard.includes("3 items") && friCard.includes("Vis, Crystal, Hero Piece RandomBox of Hearts") && !friCard.includes("Monster Piece"), "Friday's card lists the hall's three drops without Monster Pieces");
assert(friCard.includes("Gentle Hall of Hearts") && friCard.includes("Allowed heroes (10)"), "Friday's card shows its map name and allowed-hero count");

// ---- 4. Allowed heroes: each map shows only its own day's heroes ----
for (const day of weekly.days) {
  const html = weeklyHtmlFor(day.world_key, "2026-01-05T12:00:00Z");
  const card = weeklyDayCard(html, day.day_key);
  assertEqual((html.match(/class="map-weekly-hero" data-act="character"/g) || []).length, day.heroes.length, `the ${day.day_name} map page renders only ${day.day_name}'s ${day.heroes.length} hero buttons`);
  assertEqual((card.match(/class="map-weekly-hero"/g) || []).length, day.heroes.length, `the ${day.day_name} card holds every allowed hero for that day`);
  for (const hero of day.heroes) {
    assert(card.includes(`<span>${escHtml(hero.name)}</span>`), `the ${day.day_name} map page lists allowed hero ${hero.name}`);
  }
  for (const other of weekly.days) {
    if (other.day_key === day.day_key) continue;
    assertEqual(weeklyDayCard(html, other.day_key), "", `the ${day.day_name} map page hides ${other.day_name}'s card`);
  }
}
assert(monHtml.includes("Retiff") && monHtml.includes("Mercenary Calyce") && !monHtml.includes("Cutie Claire") && !monHtml.includes("Ganazu"), "Monday's panel lists only Monday's allowed heroes");
assert(friCard.includes("Echella") && friCard.includes("Lyndon") && !friCard.includes("Retiff") && !friCard.includes("Roizia"), "Friday's panel lists only Friday's allowed heroes");
const heroIdsWeb = new Set(k78web.heroes.map((h) => h.id));
const allWeekChipIds = [];
for (const day of weekly.days) {
  const html = weeklyHtmlFor(day.world_key, "2026-01-05T12:00:00Z");
  const ids = [...html.matchAll(/class="map-weekly-hero" data-act="character" data-id="([^"]+)"/g)].map((m) => m[1]);
  allWeekChipIds.push(...ids);
}
assertEqual(allWeekChipIds.length, 71, "all 71 weekly hero slots render across the seven maps");
assert(allWeekChipIds.every((id) => heroIdsWeb.has(id)), "every weekly hero button points at a real K78 hero id");
assert(monHtml.includes('data-act="character" data-id="RETIFF" title="Open Retiff hero details"><img src="/static/images/characters/retiff-01.webp" alt="" loading="lazy"'), "a weekly hero button shows the hero icon when the hero data has one");
const noIconChip = run(`(() => { const saved = DB.characters; DB.characters = []; try { return weeklyHeroChipHtml(WEEKLY_DUNGEONS.days[0].heroes[0]); } finally { DB.characters = saved; } })()`);
assert(noIconChip.includes('class="map-weekly-hero" data-act="character" data-id="RETIFF"') && !noIconChip.includes("<img"), "hero buttons still render without an icon when hero data is missing");

// ---- 5. Today in game versus this map on other days ----
const tueHtml = weeklyHtmlFor(TUE, "2026-01-05T12:00:00Z");
assert(tueHtml.includes('<strong class="map-weekly-now-day">Monday</strong>'), "Tuesday's page shows Monday as today on Monday");
assertEqual((tueHtml.match(/data-weekly-day="/g) || []).length, 1, "Tuesday's page shows only Tuesday's hall card");
assert(tueHtml.includes('<li class="map-weekly-day is-current" data-weekly-day="TUE">') && !tueHtml.includes('data-weekly-day="MON"'), "Tuesday's card is this map and is not marked today on Monday");
const tueCard = weeklyDayCard(tueHtml, "TUE");
assert(tueCard.includes("This map") && !tueCard.includes("Today · open now"), "Tuesday's card shows This map without the Today badge");
assert(tueCard.includes("Tuesday Dungeon · Burning Hall of Hellfire · Open only on Tuesday"), "Tuesday's card names its dungeon, native map and open day");
assert(tueCard.includes("The hall that forces you to face karma.") && tueCard.includes("Allowed heroes (10)"), "Tuesday's card shows its description and allowed-hero count");
assert(tueCard.includes("Henik") && tueCard.includes("Jane") && tueCard.includes("Designer Karjalainen") && !tueCard.includes("Retiff") && !tueCard.includes("Echella") && !tueCard.includes("Roizia"), "Tuesday's page lists only Tuesday's allowed heroes");
assert(tueHtml.includes("Today in game") && tueHtml.includes("Monday Dungeon · Hall of Ages") && tueHtml.includes(`data-act="map-exit" data-id="${monDestId}"`), "Tuesday's page keeps the Today in game link to Monday's hall");
const sunOnSun = weeklyHtmlFor(SUN, "2026-01-11T20:00:00Z");
const sunResetText = run(`weeklyResetTimeText(weeklyDungeonClock(new Date("2026-01-11T20:00:00Z")))`);
assert(sunOnSun.includes('<strong class="map-weekly-now-day">Sunday</strong>') && sunOnSun.includes(`Game day changes to Monday at ${sunResetText} · in 8h 0m`), "Sunday evening shows Sunday and counts to Monday 04:00 UTC");
assert(sunOnSun.includes('<li class="map-weekly-day is-today is-current" data-weekly-day="SUN">') && !sunOnSun.includes('data-weekly-day="MON"'), "Sunday's page shows only Sunday's card and marks it today and this map");
const tueAtReset = weeklyHtmlFor(TUE, "2026-01-06T04:00:00Z");
assert(tueAtReset.includes('<strong class="map-weekly-now-day">Tuesday</strong>') && tueAtReset.includes('<li class="map-weekly-day is-today is-current" data-weekly-day="TUE">'), "at Tuesday 04:00 UTC the Tuesday card becomes today");

// ---- 6. Empty state, escaping and guards ----
assertEqual(weeklyHtmlFor("WORLD_AUCHBATTLE_01", "2026-01-05T12:00:00Z"), "", "a non-weekly map gets no weekly dungeon panel");
const savedDays = run(`WEEKLY_DUNGEONS.days`);
run(`WEEKLY_DUNGEONS.days = []`);
assertEqual(run(`weeklyDungeonHtml("WORLD_WEEKLYDUNGEONMON_01", new Date("2026-01-05T12:00:00Z"))`), "", "empty weekly data renders no weekly dungeon panel");
const friId = run(`GEM_MAP_BY_WK.get("WORLD_WEEKLYDUNGEONFRI_01").id`);
const friNoData = openMapDetail("WORLD_WEEKLYDUNGEONFRI_01");
assert(!friNoData.html.includes("map-weekly-section") && !friNoData.html.includes(">Weekly dungeon</button>"), "a weekly map hides the weekly panel and jump link when weekly data is empty");
run(`WEEKLY_DUNGEONS.days = __weekly.days;`);
const escaped = run(`(() => { const day = WEEKLY_DUNGEONS.days[0]; const saved = day.hall_name; day.hall_name = '<img src=x onerror=1>'; try { return weeklyDungeonHtml("WORLD_WEEKLYDUNGEONMON_01", new Date("2026-01-05T12:00:00Z")); } finally { day.hall_name = saved; } })()`);
assert(escaped.includes("&lt;img src=x onerror=1&gt;") && !escaped.includes("<img src=x onerror=1>"), "weekly dungeon text is escaped before it reaches the page");

// ---- 6b. Maps grid card badges ----
const todayKeyForCards = run(`weeklyDungeonClock().dayKey`);
for (const day of weekly.days) {
  const cardHtml = run(`mapCard(byId.map.get(GEM_MAP_BY_WK.get(${JSON.stringify(day.world_key)}).id))`);
  const suffix = day.day_key === todayKeyForCards ? " · Today" : "";
  assert(cardHtml.includes('<span class="badge weekly">Weekly Dungeon</span>') && cardHtml.includes(`class="badge map-weekly-day-badge${suffix ? " is-today" : ""}" data-weekly-day="${day.day_key}" data-weekly-day-name="${day.day_name}"`) && cardHtml.includes(`>${day.day_name}${suffix}</span>`), `the Maps card for ${day.day_name}'s hall carries a Weekly Dungeon badge and ${day.day_name}${suffix ? " with Today" : ""}`);
}
assertEqual((run(`visibleMaps().map((m) => mapCard(m)).join("")`).match(/map-weekly-day-badge/g) || []).length, 7, "exactly the seven weekly map cards carry weekday badges");
assertEqual((run(`visibleMaps().map((m) => mapCard(m)).join("")`).match(/map-weekly-day-badge is-today/g) || []).length, 1, "exactly one Maps card shows today's weekly dungeon");
const nonWeeklyCard = run(`mapCard(byId.map.get(GEM_MAP_BY_WK.get("WORLD_AUCHBATTLE_01").id))`);
assert(!nonWeeklyCard.includes("map-weekly-day-badge") && !nonWeeklyCard.includes("Weekly Dungeon"), "a non-weekly Maps card gets no weekly dungeon badge");
const emptyCardBadge = run(`(() => { const saved = WEEKLY_DUNGEONS.days; WEEKLY_DUNGEONS.days = []; try { return mapCard(byId.map.get(GEM_MAP_BY_WK.get("WORLD_WEEKLYDUNGEONFRI_01").id)); } finally { WEEKLY_DUNGEONS.days = saved; } })()`);
assert(!emptyCardBadge.includes("map-weekly-day-badge"), "weekly Maps cards drop the weekday badge when weekly data is empty");

// ---- 6b2. Hero Trials category, weekday hall cards and allowed heroes ----
const allGroups = run(`groupMapsByArea(visibleMaps()).map((g) => ({ area: g.area, keys: g.maps.map((m) => m.world_key) }))`);
const heroTrialsGroups = allGroups.filter((g) => g.area === "Hero Trials");
assertEqual(heroTrialsGroups.length, 1, "weekly halls form one Hero Trials category under Maps");
assertEqual(heroTrialsGroups[0].keys.length, 7, "Hero Trials holds exactly the seven weekly hall maps");
assert(heroTrialsGroups[0].keys.every((k) => /WORLD_WEEKLYDUNGEON/.test(k)), "Hero Trials holds only weekly maps");
assert(run(`mapGroupName(byId.map.get(GEM_MAP_BY_WK.get("WORLD_WEEKLYDUNGEONFRI_01").id)) === "Hero Trials"`), "mapGroupName routes weekly maps to Hero Trials");
assert(run(`mapAreaName(byId.map.get(GEM_MAP_BY_WK.get("WORLD_WEEKLYDUNGEONFRI_01").id)) === "Dungeon"`), "mapAreaName keeps the native Dungeon area for raw map data");
assert(run(`monsterAreaForWorldKey("WORLD_WEEKLYDUNGEONFRI_01")`) === "Hero Trials" && run(`monsterRegionInfo(byId.monster.get(280103)).areas.includes("Hero Trials")`), "weekly monsters show Hero Trials as their region in monster browsing");
assert(run(`mapSearchText(byId.map.get(GEM_MAP_BY_WK.get("WORLD_WEEKLYDUNGEONSUN_01").id))`).includes("hero trials") && run(`mapSearchText(byId.map.get(GEM_MAP_BY_WK.get("WORLD_WEEKLYDUNGEONSUN_01").id))`).includes("hall of solitude"), "map search text finds weekly halls by category and hall name");
assert(!run(`mapSearchText(byId.map.get(GEM_MAP_BY_WK.get("WORLD_WEEKLYDUNGEONFRI_01").id))`).includes("dungeon"), "a free-text Maps search for Dungeon no longer matches a Hero Trials map");
assert(run(`mapSearchText(byId.map.get(GEM_MAP_BY_WK.get("WORLD_DEADMANGROUND_01").id))`).includes("dungeon"), "a real Dungeon map still matches a Dungeon search");
const dungeonGroups = allGroups.filter((g) => g.area === "Dungeon");
assert(dungeonGroups.every((g) => g.keys.every((k) => !/WORLD_WEEKLYDUNGEON/.test(k))), "the Dungeon region no longer lists any weekly hall map");
capturedModal = { html: "", panelClass: "" };
run(`openRegion("Hero Trials")`);
assert(capturedModal.panelClass.includes("modal-panel--region") && capturedModal.html.includes("Hero Trials · weekly dungeons · one hall each day"), "the Hero Trials category opens a region modal with its own subtitle");
assertEqual((capturedModal.html.match(/data-act="map"/g) || []).length, 7, "the Hero Trials category modal lists seven map cards");
assertEqual((capturedModal.html.match(/map-allowed-heroes/g) || []).length, 7, "every Hero Trials map card shows an allowed heroes line");
const clockDayKey = run(`weeklyDungeonClock().dayKey`);
assertEqual((capturedModal.html.match(/map-weekly-today/g) || []).length, 1, "the Hero Trials category modal highlights one map card for the current game day");
assert(new RegExp(`class="card map-card map-weekly-today" data-act="map" data-id="[^"]+" data-weekly-card="${clockDayKey}"`).test(capturedModal.html), "the highlighted card is the current game day's hall card");
assertEqual((capturedModal.html.match(/data-weekly-card="/g) || []).length, 7, "all seven Hero Trials cards keep a weekly card hook for the rollover ticker");
assert((capturedModal.html.match(/Drops:<\/span> 3 items/g) || []).length === 7 && !plain(capturedModal.html).includes("Monster Piece"), "every Hero Trials card counts only the 3 hall drops and shows no Monster Pieces");
assert(plain(capturedModal.html).includes("9 drops"), "the Hero Trials category summary counts the 9 unique hall drops");
for (const day of weekly.days) {
  const cardHtml = run(`mapCard(byId.map.get(GEM_MAP_BY_WK.get(${JSON.stringify(day.world_key)}).id))`);
  const cardText = plain(cardHtml);
  const heroNames = day.heroes.map((h) => h.name).join(", ");
  assert(cardText.includes(`Hero Trials · ${day.hall_name}`), `the ${day.day_name} hall card names the Hero Trials category and its hall`);
  assert(cardText.includes(`Allowed heroes: ${heroNames}`), `the ${day.day_name} hall card lists every allowed hero`);
}
const friCategoryCard = run(`mapCard(byId.map.get(GEM_MAP_BY_WK.get("WORLD_WEEKLYDUNGEONFRI_01").id))`);
assert(friCategoryCard.includes("map-allowed-heroes") && plain(friCategoryCard).includes("Allowed heroes: "), "weekly hall cards show allowed heroes from the native hero limit");
const nonWeeklyGroupCard = run(`mapCard(byId.map.get(GEM_MAP_BY_WK.get("WORLD_AUCHBATTLE_01").id))`);
assert(!nonWeeklyGroupCard.includes("Hero Trials") && !nonWeeklyGroupCard.includes("map-allowed-heroes") && !nonWeeklyGroupCard.includes("data-weekly-card") && !nonWeeklyGroupCard.includes("map-weekly-today"), "non-weekly map cards stay outside Hero Trials and show no allowed-heroes line or today highlight");

// ---- 6b3. Native cDropTable drops replace the old weekly CSV rows ----
const applyResult = run(`applyWeeklyDungeonDrops()`);
assertEqual(applyResult.monsters, 58, "the weekly drop pools apply to all 58 native hall monsters");
assert(run(`byId.item.get(4020714041) && byId.item.get(4020714041).source_type === "native_weekly_cDropTable"`) && run(`DB.items.filter((x) => x.source_type === "native_weekly_cDropTable").length`) === 7 && run(`DB.items.filter((x) => x.source_type === "native_weekly_cDropTable").every((x) => x.category === "Random Box")`), "only the seven Hero Piece RandomBoxes are added to the item index; Monster Pieces are left out");
const friPhobitanDrops = run(`byId.monster.get(280105)`);
assertEqual(friPhobitanDrops.zero_loot, false, "Friday Grassland Plain Phobitan is no longer flagged zero-loot");
assertEqual(friPhobitanDrops.drops.length, 3, "Friday Grassland Plain Phobitan drops the three native Friday items");
assertEqual(friPhobitanDrops.drop_rates["4020714041"], 0.0122, "Friday monsters keep the native Hero Piece RandomBox rate");
assertEqual(run(`JSON.stringify(byId.monster.get(280103).drops.map(Number).sort((a, b) => a - b))`), JSON.stringify([101, 4020714041, 4070110003]), "Friday Jacquin Bear has only Vis, Crystal and Hero Piece RandomBox of Hearts");
assertEqual(run(`byId.monster.get(280104).drops.length`), 3, "Friday Zehcos keeps the Friday drop pool");
assertEqual(run(`byId.monster.get(280152).drops.length`), 3, "Sunday Zehcos keeps the separate Sunday drop pool");
assertEqual(run(`byId.monster.get(280001).drops.length`), 3, "Monday Mandradora gets only the three Monday hall drops");
assertEqual(run(`JSON.stringify(byId.monster.get(280001).drops.map(Number).sort((a, b) => a - b))`), JSON.stringify([101, 4020714001, 4070110003]), "Monday Mandradora drops only Vis, Crystal and Hero Piece RandomBox of Ages");
assert(run(`__weekly.days.every((day) => (__regions.maps[day.world_key].monsters || []).every((nm) => { const mob = byId.monster.get(Number(nm.monster_id)); return mob && mob.drops.length === 3 && mob.drops.every((id) => byId.item.get(id).category !== "Monster Piece"); }))`), "every weekly hall monster keeps exactly its three hall drops with no Monster Pieces");
assertEqual(run(`__weekly.summary.drop_excluded_monster_piece_items`), 814, "the source data records the 814 shared Monster Piece rows that are kept out of the halls");
assertEqual(run(`Array.from(new Set(__weekly.days.flatMap((d) => d.drops.map((x) => (__weekly.drop_items[String(x.item_id)] || {}).category)))).filter((c) => c === "Equipment" || c === "Artifact" || c === "Weapon" || c === "Armor").length`), 0, "the raw weekly drop pools contain no equipment drops");
assert(run(`byId.item.get(4070710001) && byId.monster.get(280001).drops.includes(4070710001) === false && byId.item.get(4070710001).drops_from.every((src) => !__weekly.days.some((d) => (__regions.maps[d.world_key].monsters || []).some((nm) => Number(nm.monster_id) === Number(src.id))))`), "Monster Piece items are not linked to Hero Trials monsters as drop sources");
assert(!run(`byId.monster.get(280103).drops.includes(4070110035)`), "Magic Mineral Ore is removed from weekly monster drops");
assert(run(`byId.item.get(4020714041)` ) && run(`byId.item.get(4020714041).name_en`) === "Hero Piece RandomBox of Hearts", "native RandomBox items become clickable item records");
assertEqual(run(`byId.item.get(4020714041).drops_from.length`), 8, "the new Friday RandomBox lists its 8 Friday monster sources");
const friAudit = plain(run(`weeklyDropAuditHtml(__weekly.days[4])`));
assert(friAudit.includes("Drop_Index 6501") && friAudit.includes("3 hall drops") && friAudit.includes("Drops: Vis, Crystal, Hero Piece RandomBox of Hearts.") && friAudit.includes("Only hall drops are shown.") && !friAudit.includes("Monster Piece"), "the Friday drop audit lists only the three hall drops");
const monAudit = plain(run(`weeklyDropAuditHtml(__weekly.days[0])`));
assert(monAudit.includes("Drop_Index 6101") && monAudit.includes("3 hall drops") && monAudit.includes("Drops: Vis, Crystal, Hero Piece RandomBox of Ages.") && monAudit.includes("Only hall drops are shown.") && !monAudit.includes("Monster Piece"), "the Monday drop audit lists only the hall drops and has no Monster Piece text");
const mergedZehcos = run(`monsterView.find((m) => (m.merged_ids || [m.id]).map(Number).includes(280152) && m.name === "Zehcos")`);
assertEqual(mergedZehcos.drops.length, 4, "the Monsters-tab Zehcos card merges Friday's and Sunday's RandomBoxes with the shared Vis and Crystal");
assert(run(`monsterCard(monsterView.find((m) => (m.merged_ids || [m.id]).map(Number).includes(280152) && m.name === "Zehcos"))`).includes('data-merged="1"') && run(`monsterCard(monsterView.find((m) => (m.merged_ids || [m.id]).map(Number).includes(280152) && m.name === "Zehcos"))`).includes("4 loot items"), "the merged Zehcos card shows its merged drop count and carries the merged-view hook");
capturedModal = { html: "", panelClass: "" };
run(`openMonster(${Number(mergedZehcos.id)}, true)`);
assert(capturedModal.html.includes("Loot drops (4)") && capturedModal.html.includes("prov-native") && capturedModal.html.includes("Native cDropTable") && !capturedModal.html.includes("CSV Recorded"), "clicking the Monsters-tab Zehcos card opens the merged 4-drop record with native provenance");
assert(mergedZehcos.merged_ids.slice().sort((a, b) => a - b).join(",") === "280104,280152", "the merged Zehcos clone records both weekly monster IDs");
assert(capturedModal.html.includes("Merged view:") && capturedModal.html.includes("Native Map Spawn Locations") && capturedModal.html.includes("Gentle Hall of Hearts") && capturedModal.html.includes("Rugged Hall of Solitude") && capturedModal.html.includes('data-highlight-monster="280104"') && capturedModal.html.includes('data-highlight-monster="280152"'), "the merged Zehcos modal lists the native spawn locations for Friday and Sunday");
capturedModal = { html: "", panelClass: "" };
run(`openMonster(280152)`);
assert(capturedModal.html.includes("Loot drops (3)"), "a direct Sunday Zehcos open keeps Sunday's own 3 hall drops");
const panzer = run(`monsterView.find((m) => m.name === "Doggy Panzer" && Number(m.level) === 80)`);
assert(panzer && panzer.drops.length === 24 && panzer.merged_ids.length === 4, "the merged Doggy Panzer Lv 80 card holds its hall drops plus the drops from its regular maps");
assert(run(`hasType(${Number(panzer.id)}, "equipment")`) === true, "the Drops equipment filter uses the merged Monsters-tab record");
capturedModal = { html: "", panelClass: "" };
run(`openMonster(${Number(panzer.id)}, true)`);
assert(capturedModal.html.includes(`Loot drops (${panzer.drops.length})`), "the merged Doggy Panzer Lv 80 modal matches its card drop count");
capturedModal = { html: "", panelClass: "" };
run(`openMonster(280103)`);
assert(capturedModal.html.includes("prov-native") && capturedModal.html.includes("Native cDropTable") && !capturedModal.html.includes("CSV Recorded"), "a weekly monster modal labels its rates Native cDropTable");

// ---- 6c. Rollover ticker (04:00 UTC change and live countdown) ----
const clockNow = run(`weeklyDungeonClock()`);
const otherKey = clockNow.dayKey === "FRI" ? "MON" : "FRI";
const otherName = otherKey === "FRI" ? "Friday" : "Monday";
const fakeSection = makeEl("map-weekly-section");
fakeSection.setAttribute("data-weekly-clock-day", otherKey);
elements["map-weekly-section"] = fakeSection;
const fakePanel = elements["modal-panel"];
fakePanel.scrollTop = 123;
const countdownEl = makeEl("countdown");
countdownEl.setAttribute("data-until", String(Date.now() + (2 * 60 + 5) * 60000 + 30000));
countdownEl.setAttribute("data-weekly-next-day", "Tuesday");
countdownEl.setAttribute("data-weekly-next-at", "04:00 UTC");
countdownEl.textContent = "old text";
const staleBadge = makeEl("badge-stale");
staleBadge.setAttribute("data-weekly-day", otherKey);
staleBadge.setAttribute("data-weekly-day-name", otherName);
staleBadge.classList.add("is-today");
staleBadge.textContent = otherName + " · Today";
const freshBadge = makeEl("badge-fresh");
freshBadge.setAttribute("data-weekly-day", clockNow.dayKey);
freshBadge.setAttribute("data-weekly-day-name", clockNow.dayName);
freshBadge.textContent = clockNow.dayName;
const staleCard = makeEl("card-stale");
staleCard.setAttribute("data-weekly-card", otherKey);
staleCard.classList.add("map-weekly-today");
const freshCard = makeEl("card-fresh");
freshCard.setAttribute("data-weekly-card", clockNow.dayKey);
const tickQsa = sandbox.document.querySelectorAll;
sandbox.document.querySelectorAll = (sel) => {
  if (sel === ".map-weekly-now-when[data-until]") return [countdownEl];
  if (sel === ".map-weekly-day-badge[data-weekly-day]") return [staleBadge, freshBadge];
  if (sel === ".map-card[data-weekly-card]") return [staleCard, freshCard];
  return [];
};
run(`currentMapId = GEM_MAP_BY_WK.get("WORLD_WEEKLYDUNGEONFRI_01").id; weeklyShownDayKey = "";`);
run(`weeklyTick()`);
assert(fakeSection.outerHTML.includes(`id="map-weekly-section" data-weekly-clock-day="${clockNow.dayKey}"`) && fakeSection.outerHTML.includes(`<strong class="map-weekly-now-day">${clockNow.dayName}</strong>`), "the ticker rebuilds the weekly panel when the UTC game day changes");
assert(/<li class="map-weekly-day is-today is-current" data-weekly-day="FRI">/.test(fakeSection.outerHTML) === (clockNow.dayKey === "FRI") && /<li class="map-weekly-day[^"]*is-current" data-weekly-day="FRI">/.test(fakeSection.outerHTML), "the rebuilt Friday panel marks Friday today only when Friday is the game day");
assert((fakeSection.outerHTML.match(/data-weekly-day="/g) || []).length === 1, "the rebuilt weekly panel still shows only the selected map's day card");
assertEqual(fakePanel.scrollTop, 123, "the ticker keeps the modal scroll position after rebuilding the weekly panel");
assertEqual(countdownEl.textContent, "Game day changes to Tuesday at 04:00 UTC · in 2h 5m", "the ticker updates the countdown text");
assert(!staleBadge.classList.contains("is-today") && staleBadge.textContent === otherName && staleBadge.getAttribute("title") === `Weekly dungeon open on ${otherName}`, "the ticker clears the old Today badge from the Maps cards");
assert(freshBadge.classList.contains("is-today") && freshBadge.textContent === clockNow.dayName + " · Today" && freshBadge.getAttribute("title") === "Today's weekly dungeon", "the ticker moves the Today badge to the new day's Maps card");
assert(!staleCard.classList.contains("map-weekly-today") && freshCard.classList.contains("map-weekly-today"), "the ticker moves the current-day highlight between weekly map cards");
sandbox.document.querySelectorAll = tickQsa;
delete elements["map-weekly-section"];
run(`currentMapId = null;`);

// ---- 7. Map page integration ----
const friDetail = openMapDetail("WORLD_WEEKLYDUNGEONFRI_01");
assert(friDetail.html.includes('id="map-weekly-section"') && friDetail.html.includes('data-target="map-weekly-section"') && friDetail.html.includes(">Weekly dungeon</button>"), "a weekly dungeon map page shows the weekly panel and a jump button");
run(`MAP_LOCATIONS.WORLD_WEEKLYDUNGEONFRI_01 = { world_key: "WORLD_WEEKLYDUNGEONFRI_01", exits: [], waypoints: [{ name_en: "Test Point", price: 0, map_px: 100, map_py: 100 }] }`);
const friWithConnections = openMapDetail("WORLD_WEEKLYDUNGEONFRI_01");
assert(friWithConnections.html.includes('id="map-connections"') && friWithConnections.html.indexOf('id="map-weekly-section"') < friWithConnections.html.indexOf('id="map-connections"'), "the weekly dungeon panel sits above the Connections section");
run(`delete MAP_LOCATIONS.WORLD_WEEKLYDUNGEONFRI_01`);
const friDayData = weekly.days.find((d) => d.day_key === "FRI");
assertEqual((friDetail.html.match(/data-weekly-day="/g) || []).length, 1, "the opened weekly map page renders only its own day card");
assertEqual((friDetail.html.match(/class="map-weekly-hero" data-act="character"/g) || []).length, friDayData.heroes.length, "the opened Friday map page renders only Friday's hero buttons");
assertEqual((friDetail.html.match(/class="map-weekly-day[^"]*is-today/g) || []).length, clockNow.dayKey === "FRI" ? 1 : 0, "the opened Friday day card is marked as today only when Friday is the game day");
assert(friDetail.html.includes(`data-weekly-clock-day="${clockNow.dayKey}"`), "the opened Friday map page tags its panel with the current game day");
assert(friDetail.html.includes("Gentle Hall of Hearts") && friDetail.html.includes("Open only on Friday"), "the Friday map page keeps its map name and labels Friday as its open day");
assert(friDetail.html.includes("Hero Trials · Hall of Hearts") && friDetail.html.includes("<span class=\"map-fact-label\">Region</span><span class=\"map-fact-value\">Hero Trials</span>"), "the Friday map page shows Hero Trials as its category and region");
const friDetailItems = friDetail.html.split('id="map-items-section"')[1]?.split("</details>")[0] || "";
assert(friDetailItems.includes("Obtainable items (3)") && friDetailItems.includes("Hero Piece RandomBox of Hearts") && !friDetailItems.includes("Monster Piece") && !friDetailItems.includes("Magic Mineral Ore") && !friDetailItems.includes("Bloody Mary Staff"), "the Friday map page lists the 3 native drops and no Monster Pieces or old equipment rows");
assert(friDetail.html.includes("Weekly dungeon drop check") && friDetail.html.includes("Drop_Index 6501") && plain(friDetail.html).includes("Drops: Vis, Crystal, Hero Piece RandomBox of Hearts.") && plain(friDetail.html).includes("Only hall drops are shown.") && !plain(friDetail.html).includes("Monster Piece"), "the Friday map Data notes list only the hall drops");
capturedModal = { html: "", panelClass: "" };
run(`openItem(4020714041)`);
assert(capturedModal.html.includes("Hero Piece RandomBox of Hearts") && capturedModal.html.includes("Dropped by (8)") && capturedModal.html.includes("Jacquin Bear"), "the new Friday RandomBox opens a normal item modal with weekly drop sources");
const plainFri = plain(friDetail.html);
const clockTodayTitle = run(`(() => { const c = weeklyDungeonClock(); return c.today ? c.today.dungeon_label + " · " + c.today.hall_name : ""; })()`);
assert(plainFri.includes("Today in game") && !plainFri.includes("Today in game (UTC)") && /Game day changes to/.test(plainFri), "the opened weekly map page shows the Today in game banner and countdown");
assert(clockTodayTitle && plainFri.includes(clockTodayTitle), "the Today in game banner stays linked to the current Hero Trials hall");
assert(friDetailItems.includes("prov-native") && friDetailItems.includes("Native cDropTable") && !friDetailItems.includes("CSV Recorded"), "Friday map item rates show Native cDropTable provenance, not CSV Recorded");
assert(plainFri.includes("cMapLimitTable") && plainFri.includes("cMapLimitKeyTable") && plainFri.includes("cCharLimitTable"), "the panel names its native source tables");

const monDetail = openMapDetail(MON);
assert(monDetail.html.includes("Old Hall of Ages") && weeklyDayCard(monDetail.html, "MON").includes("This map") && weeklyDayCard(monDetail.html, "TUE") === "", "the Monday map page lists its own map and only Monday's day card");
const monDetailItems = monDetail.html.split('id="map-items-section"')[1]?.split("</details>")[0] || "";
assert(monDetailItems.includes("Obtainable items (3)") && monDetailItems.includes("Hero Piece RandomBox of Ages") && !monDetailItems.includes("Monster Piece") && !plain(monDetail.html).includes("107 Monster"), "the Monday map page lists its 3 hall drops and no shared Monster Pieces");
assert(plain(monDetail.html).includes("Drops: Vis, Crystal, Hero Piece RandomBox of Ages.") && plain(monDetail.html).includes("Only hall drops are shown.") && !plain(monDetail.html).includes("Monster Piece"), "the Monday map Data notes drop audit lists only the hall drops");
assert((monDetail.html.match(/data-weekly-day="/g) || []).length === 1, "the opened Monday map page hides the other six halls and their heroes");
assert(monDetail.html.includes("Today in game") && monDetail.html.includes(clockTodayTitle), "the Monday map page keeps the Today in game link to the current hall");

const monId = run(`GEM_MAP_BY_WK.get("WORLD_WEEKLYDUNGEONMON_01").id`);
run(`openMap(${JSON.stringify(friId)})`);
const afterDayLink = clickAction("map-exit", { "data-id": monId });
assert(afterDayLink.html.includes("Old Hall of Ages") && afterDayLink.html.includes("map-weekly-section"), "opening Monday's hall map from a map link shows the Monday panel");
assert(weeklyDayCard(afterDayLink.html, "MON").includes("This map") && weeklyDayCard(afterDayLink.html, "FRI") === "", "the opened Monday map page replaces Friday's day card with Monday's card");
const nonWeekly = openMapDetail("WORLD_AUCHBATTLE_01");
assert(!nonWeekly.html.includes("map-weekly-section") && !nonWeekly.html.includes(">Weekly dungeon</button>"), "a non-weekly map page keeps the weekly panel hidden");

// ---- 8. Styles and cache version ----
for (const sel of [".map-weekly-section", ".map-weekly-body", ".map-weekly-now", ".map-weekly-now-day",
  ".map-weekly-now-when", ".map-weekly-rules", ".map-weekly-rule", ".map-weekly-days", ".map-weekly-day",
  ".map-weekly-day.is-today", ".map-weekly-day.is-current", ".map-weekly-day-head", ".map-weekly-open",
  ".map-weekly-badge--today", ".map-weekly-badge--current", ".map-weekly-hero", ".map-weekly-hero img",
  ".map-weekly-heroes", ".map-weekly-source", ".map-weekly-day-drops", ".map-weekly-drop-audit",
  ".map-card.map-weekly-today", ".badge.prov-native", ".map-card .map-roster-line.map-allowed-heroes"]) {
  assert(CSS.includes(sel), "stylesheet has " + sel);
}
assert(CSS.includes(".map-weekly-open:hover, .map-weekly-open:focus-visible") && CSS.includes(".map-weekly-hero:hover, .map-weekly-hero:focus-visible"), "weekly hall and hero buttons show hover and focus feedback");
assert(CSS.includes("Consolidated touch rules") && CSS.includes(".map-weekly-open { min-height: 44px; }"), "weekly buttons keep 44px phone touch targets in the consolidated touch section");
assert(INDEX_HTML.includes("styles.css?v=51") && !INDEX_HTML.includes("styles.css?v=29"), "index bumps the stylesheet cache version to 49");

console.log("\nWeekly dungeon UI tests: " + passed + " passed, " + failed + " failed");
process.exit(failed > 0 ? 1 : 0);
