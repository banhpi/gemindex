// Behavior tests for the native Collection Book UI (Hero, Item, Pet, Monster).
// Run: node tests/test_collection_book_ui.js
"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ROOT = path.join(__dirname, "..");
const APP_JS = path.join(ROOT, "static", "js", "app.js");
const INDEX_HTML = fs.readFileSync(path.join(ROOT, "static", "index.html"), "utf8");
const CSS = fs.readFileSync(path.join(ROOT, "static", "css", "styles.css"), "utf8");
const coll = JSON.parse(fs.readFileSync(path.join(ROOT, "data", "collection_data.json"), "utf8"));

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
    _listeners: {}, focus() {}, scrollIntoView() {},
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
elements["modal"].hidden = true;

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
  __coll: coll,
  __capture(html, panelClass) { capturedModal = { html: String(html), panelClass: String(panelClass || "") }; },
  __renderCalls: 0,
  __toast: null,
};
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(APP_JS, "utf8"), sandbox, { filename: "static/js/app.js" });

function run(code) { return vm.runInContext(code, sandbox); }
function plain(html) {
  return String(html).replace(/<[^>]*>/g, " ").replace(/&#39;/g, "'").replace(/&amp;/g, "&").replace(/&quot;/g, "\"").replace(/\s+/g, " ");
}
function count(html, pattern) { return (String(html).match(pattern) || []).length; }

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

const firstHeroGroup = coll.heroes.groups[0];
const firstHeroKeys = firstHeroGroup.heroes.map((h) => `h:${firstHeroGroup.connect_index}:${h.hero_index}`);
const elLago = coll.monsters.groups.find((g) => g.collection_index === 7030);
const elLagoMonster = elLago.monsters[0];
const elLagoLevelKeys = elLagoMonster.levels.map((l) => `m:${elLago.collection_index}:${elLagoMonster.monster_index}:${l.level}`);

run(`
  DB.collections = __coll;
  DB.crafting = { recipes: [{ craft_index: 1061001, outputs: [] }] };
  byId.item.set(4010610010, { id: 4010610010, name: "Colorless Earring" });
  byId.item.set(4070610001, { id: 4070610001, name: "Multi-Purpose Hand Tools (Normal)" });
  byId.monster.set(${elLagoMonster.monster_index}, { id: ${elLagoMonster.monster_index}, name: ${JSON.stringify(elLagoMonster.monster_name)} });
  byId.map.set("map::WORLD_AUCHBATTLE2_01", { id: "map::WORLD_AUCHBATTLE2_01", name: "El Lago de Tres Hermanas" });
  openModal = function(html, panelClass) { __capture(html, panelClass); };
  render = function() { __renderCalls++; };
  showToast = function(msg, type) { __toast = { msg: msg, type: type || "ok" }; };
`);

// ---- 1. Navigation and view structure ----
assert(INDEX_HTML.includes('id="character-sub-nav"'), "Heroes has its own sub-navigation");
assertEqual(count(INDEX_HTML, /data-act="subview" data-sub="collection"/g), 3, "Collection Book sub-view exists in Heroes, Items and Monsters");
assert(INDEX_HTML.includes('data-act="subview" data-sub="characters"'), "Heroes roster sub-tab remains");
assert(CSS.includes(".coll-pet-grid") && CSS.includes(".coll-lvl-buttons") && CSS.includes(".coll-pet-modal-img"), "Collection Book styles are present");

run(`currentSection = "characters"; characterSubView = "collection"; heroCollectionTab = "hero"; itemSubView = "items"; monsterSubView = "monsters";`);
assert(run(`isCollectionView()`), "characters collection subview is active");
assertEqual(run(`collectionBookTitle()`), "Hero Collection Book", "Heroes collection title");
run(`itemSubView = "collection";`); run(`currentSection = "items";`);
assert(run(`isCollectionView()`), "items collection subview is active");
assertEqual(run(`collectionBookTitle()`), "Item Collection Book", "Items collection title");
run(`monsterSubView = "collection";`); run(`currentSection = "monsters";`);
assert(run(`isCollectionView()`), "monsters collection subview is active");
assertEqual(run(`collectionBookTitle()`), "Monster Collection Book", "Monsters collection title");
run(`characterSubView = "characters"; itemSubView = "items"; monsterSubView = "monsters";`);

// ---- 2. Hero Collection view ----
run(`currentSection = "characters"; characterSubView = "collection"; heroCollectionTab = "hero";`);
let html = run(`collectionViewHtml()`);
let text = plain(html);
assert(text.includes("Hero Collection") && text.includes("Pet Collection"), "Hero Collection Book has Hero Collection and Pet Collection tabs");
assertEqual(count(html, /class="coll-card coll-hero-card/g), 25, "25 hero collection group cards render");
assertEqual(count(html, /data-key="h:/g), 71, "71 hero check-off buttons render");
assert(html.includes(`data-key="${firstHeroKeys[0]}"`), "Retiff check-off uses the stable h:connect:hero key");
assert(text.includes("The Beginning of a New History") && text.includes("Retiff"), "Hero group and hero names render");
assert(text.includes("Max HP +70") && text.includes("Attack +6") && text.includes("Cooldown -30"), "Hero collection bonus shows raw native values");
assert(text.includes("Basic"), "Hero source label renders");
assert(html.includes('data-act="coll-hero-tab" data-tab="pets"'), "Pet Collection tab button is wired");
assert(html.includes('data-act="coll-toggle" data-list="bookmarks" data-key="hero-group:1111"'), "Hero group bookmark button exists");
run(`${JSON.stringify(firstHeroKeys)}.forEach((k) => collectionOwned.add(k));`);
html = run(`renderHeroGroupsView()`);
text = plain(html);
assert(text.includes("6/6 heroes · Complete"), "Hero group completes when all heroes are checked");
assert(text.includes("6/71"), "Hero summary counts checked heroes");
assert(html.includes("coll-hero-row is-owned"), "Checked hero rows get the collected style");
run(`${JSON.stringify(firstHeroKeys)}.forEach((k) => collectionOwned.delete(k));`);

run(`collectionOwned.add("h:${firstHeroGroup.connect_index}:${firstHeroGroup.heroes[0].hero_index}");`);
html = run(`renderHeroGroupsView()`);
assert(plain(html).includes("1/71"), "Hero summary updates for a single checked hero");
run(`collectionOwned.delete("h:${firstHeroGroup.connect_index}:${firstHeroGroup.heroes[0].hero_index}");`);

// Bookmarked-only filter and search.
run(`collectionBookmarks.add("hero-group:1111"); collectionBookmarksOnly = true;`);
html = run(`renderHeroGroupsView()`);
assertEqual(count(html, /class="coll-card coll-hero-card/g), 1, "Bookmarked-only shows only bookmarked hero groups");
assert(plain(html).includes("The Beginning of a New History"), "Bookmarked hero group is shown");
run(`collectionBookmarksOnly = false; collectionBookmarks.delete("hero-group:1111"); filters.search = "Cultist";`);
html = run(`renderHeroGroupsView()`);
assert(!html.includes("The Beginning of a New History"), "Hero search filters non-matching groups");
run(`filters.search = "";`);

// ---- 3. Pet Collection view ----
run(`heroCollectionTab = "pets";`);
html = run(`collectionViewHtml()`);
text = plain(html);
assertEqual(count(html, /class="coll-pet-tile/g), 44, "All 44 pet tiles render (43 collectible + 1 event)");
assertEqual(count(html, /data-key="p:/g), 43, "43 collectible pets have check-off buttons");
assertEqual(count(html, /class="coll-pet-tier-card/g), 5, "Five grade collection tier cards render");
assert(html.includes("/static/images/pets/3.png") && html.includes("/static/images/pets/4002.png"), "Pet tiles use extracted pet images");
assert(html.includes("Normal Pet Koko") === false, "Pet tile does not dump raw skill names");
assert(text.includes("Hero EXP Gain +4%") && text.includes("Vis Gain +12%"), "Koko tile previews pet bonuses");
assert(html.includes("Santa Graver") && html.includes('class="coll-event-badge"'), "Event pet tile renders with Event marker");
assert(html.includes("Not in standard pets"), "Event pet is marked as outside the standard 43 pets");
assert(html.includes("Collectible pets checked"), "Pet summary appears");
assert(text.includes("0/43"), "Pet summary starts at 0/43");
assert(html.includes('data-act="coll-pet-grade" data-grade="5"'), "Pet grade filters render");
assert(html.includes('data-act="coll-toggle" data-list="bookmarks" data-key="pet:3"'), "Pet bookmark button exists");

// Check one pet and verify grade counts/tier states.
run(`collectionOwned.add("p:3");`);
html = run(`renderPetCollectionView()`);
text = plain(html);
assert(text.includes("1/43"), "Pet summary updates after checking Koko");
assert(text.includes("1/8 collected"), "Normal tier card updates its collected count");
assert(html.includes("coll-tier-row is-done") === false, "No tier unlocks at 1 of 8 Normal pets");
assert(html.includes('class="coll-pet-tile is-owned"'), "Checked pet tile gets the owned style");
run(`collectionOwned.add("p:1"); collectionOwned.add("p:2");`);
html = run(`renderPetCollectionView()`);
assert(html.includes("coll-tier-row is-done"), "Normal tier unlocks at 2 collected pets");
assert(plain(html).includes("Defense +2"), "Normal tier bonus is shown");
run(`collectionOwned.clear();`);

// Grade filters, bookmarks filter and search.
run(`petGradeFilter = "5";`);
assertEqual(count(run(`renderPetCollectionView()`), /class="coll-pet-tile/g), 5, "Legendary filter shows 5 pets");
run(`petGradeFilter = "event";`);
html = run(`renderPetCollectionView()`);
assertEqual(count(html, /class="coll-pet-tile/g), 1, "Event filter shows the event pet only");
assert(html.includes("Santa Graver") && !html.includes('data-key="p:3011"'), "Event pet has no standard check-off");
run(`petGradeFilter = "all"; collectionBookmarks.add("pet:3"); collectionBookmarksOnly = true;`);
html = run(`renderPetCollectionView()`);
assertEqual(count(html, /class="coll-pet-tile/g), 1, "Bookmarked-only shows only bookmarked pets");
assert(html.includes("Koko"), "Bookmarked pet renders");
run(`collectionBookmarksOnly = false; collectionBookmarks.delete("pet:3"); filters.search = "Koko";`);
html = run(`renderPetCollectionView()`);
assertEqual(count(html, /class="coll-pet-tile/g), 1, "Pet search finds Koko");
run(`filters.search = "";`);

// ---- 4. Pet detail modal ----
const groupedBonuses = run(`petBonusGroups([
  { name: "Same Passive", effects: [{ display_text: "Attack +1" }] },
  { name: "Same Passive", effects: [{ display_text: "Attack +1" }, { display_text: "Block +2" }] },
  { name: "Other Passive", effects: [{ display_text: "Hit +3" }] }
])`);
assertEqual(groupedBonuses.length, 2, "Pet bonus panels group by passive name");
assertEqual(groupedBonuses[0].name, "Same Passive", "Merged pet panel keeps the passive name");
assertEqual(groupedBonuses[0].effects.length, 2, "Duplicate effects are removed when merging a passive");
assertEqual(groupedBonuses[1].effects.length, 1, "Different passive names stay in separate panels");
assertEqual(run(`petBonusGroups(null).length`), 0, "Missing pet skill list returns no bonus panels");
const defaultGroup = run(`petBonusGroups([{ name: "  ", effects: [] }, { name: "", effects: [{ label: "Only label +1" }] }])`);
assertEqual(defaultGroup.length, 1, "Blank passive names merge into one default panel");
assertEqual(defaultGroup[0].name, "Pet passive", "Blank passive name uses a readable fallback");
assertEqual(defaultGroup[0].effects.length, 1, "Label-only effects survive grouping");

run(`openPetDetail(3);`);
let modal = capturedModal.html;
text = plain(modal);
assertEqual(capturedModal.panelClass, "modal-panel--pet", "Pet detail opens in the pet modal panel");
assert(modal.includes('src="/static/images/pets/3.png"'), "Pet modal shows the pet image");
assert(text.includes("Koko") && text.includes("Normal") && text.includes("Collectible pet"), "Pet modal shows name, grade and collectible badge");
assert(text.includes("Pet bonuses") && text.includes("Normal Pet Koko's Passive"), "Pet modal shows passive skill");
assert(text.includes("Hero EXP Gain +4%") && text.includes("Vis Gain +12%") && text.includes("Max HP +70") && text.includes("Max Number of HP Potions +100"), "Pet modal shows all Koko bonuses");
assert(text.includes("Collection reward tiers · Normal"), "Pet modal shows grade collection tiers");
assert(text.includes("Defense +2") && text.includes("Max Number of HP Potions +50"), "Pet modal shows tier rewards");
assert(text.includes("Acquisition") && text.includes("Named source") && text.includes("Pet 1-Time Summon Ticket") && text.includes("A Normal Pet, Koko can be acquired."), "Pet modal shows Koko's named ticket source");
assert(text.includes("Lupino's Egg") && text.includes("Basic Pet Summon Ticket"), "Pet modal lists grade egg and ticket pools");
assert(modal.includes('data-reopen-pet="3"'), "Pet modal toggle buttons can refresh the modal");
assert(modal.includes('data-list="owned"') && modal.includes('data-key="p:3"'), "Pet modal has a collected check-off");
assert(modal.includes('data-list="bookmarks"') && modal.includes('data-key="pet:3"'), "Pet modal has a bookmark button");

// A Legendary pet shows named pool sources without inventing a per-pet source.
run(`openPetDetail(4002);`);
modal = capturedModal.html;
text = plain(modal);
assert(text.includes("Black Dragon") && text.includes("Legendary"), "Legendary pet detail renders");
assert(text.includes("No egg or ticket description names this pet directly"), "Unnamed pets state that exact source is not listed");
assert(text.includes("Mysterious Lupino's Egg") && text.includes("Legendary Pet Retry Ticket"), "Legendary pet lists its egg and ticket pools");
assert(text.includes("Block +180") && text.includes("PvP Attack +17"), "Legendary tier bonuses render");
assert(text.includes("Hero EXP Gain +4%") === false, "Other pet bonuses do not leak into Black Dragon");
assertEqual(count(modal, /class="coll-skill-row"/g), 1, "Black Dragon shows one combined pet bonus panel");
assertEqual(count(plain(modal), /Legendary Pet Black Dragon's Passive/g), 1, "Black Dragon passive title appears once");
assertEqual(count(modal, /class="coll-effect-pill"/g), 7, "Black Dragon shows all seven bonus pills in the one panel");
assert(text.includes("Hero EXP Gain +200%") && text.includes("Vis Gain +120%") && text.includes("Attack +25") && text.includes("Critical +384") && text.includes("Critical Damage +636") && text.includes("Block +500") && text.includes("Max Number of HP Potions +800"), "Black Dragon combined panel shows every passive bonus");

// Every pet combines duplicate passive records into one window and keeps each bonus once.
for (const p of coll.pets.pets) {
  run(`openPetDetail(${p.pet_index});`);
  const m = capturedModal.html;
  const names = new Set((p.skills || []).map((s) => String(s.name || "").trim().toLowerCase()));
  const effectTexts = new Set((p.skills || []).flatMap((s) => (s.effects || []).map((e) => e.display_text || e.label)));
  assertEqual(count(m, /class="coll-skill-row"/g), names.size, `${p.name} renders one pet bonus window per passive name`);
  assertEqual(count(m, /class="coll-effect-pill"/g), effectTexts.size, `${p.name} renders every pet bonus once`);
}

// Event pet detail: event tickets only, no standard collection check-off.
run(`openPetDetail(3011);`);
modal = capturedModal.html;
text = plain(modal);
assert(text.includes("Santa Graver") && text.includes("Event pet") && text.includes("not counted in the 43"), "Event pet modal explains exclusion");
assert(text.includes("Event summon tickets") && text.includes("X-mas Commemorative Epic Pet Guaranteed Ticket"), "Event pet modal lists event tickets");
assert(!modal.includes('data-key="p:3011"'), "Event pet modal has no standard collected check-off");
assert(modal.includes('data-key="pet:3011"'), "Event pet modal still supports bookmarking");

// ---- 5. Toggle persistence (mocked API) ----
run(`
  api = async function(url, opts) {
    __lastApi = { url: url, opts: opts };
    if (opts && opts.body && opts.body.list === "bookmarks") {
      return { collection_owned: ["p:3"], collection_bookmarks: [opts.body.key] };
    }
    return { collection_owned: [opts.body.key], collection_bookmarks: ["pet:3"] };
  };
`);
// Boot and refresh share the same state applier; it must load persisted keys.
run(`collectionOwned.clear(); collectionBookmarks.clear();`);
run(`applyCollectionState({ owned: [], collection_owned: ["h:11111:1000100100", "p:3"], collection_bookmarks: ["hero-group:1111", "pet:3"] });`);
assert(run(`collectionOwned.has("h:11111:1000100100") && collectionOwned.has("p:3")`), "state applier loads collection_owned keys");
assert(run(`collectionBookmarks.has("hero-group:1111") && collectionBookmarks.has("pet:3")`), "state applier loads collection_bookmarks keys");
run(`applyCollectionState({ collection_owned: null, collection_bookmarks: undefined });`);
assertEqual(run(`collectionOwned.size + collectionBookmarks.size`), 0, "state applier tolerates missing collection arrays");
run(`collectionOwned.clear(); collectionBookmarks.clear(); __renderCalls = 0; __toast = null;`);
(async () => {
  await run(`toggleCollection("owned", "p:3", "3")`);
  assertEqual(run(`__lastApi.url`), "/api/state/collection/toggle", "toggle posts to the collection state endpoint");
  assertEqual(run(`__lastApi.opts.method`), "POST", "toggle uses POST");
  assertEqual(run(`__lastApi.opts.body.list`), "owned", "toggle sends the list name");
  assertEqual(run(`__lastApi.opts.body.key`), "p:3", "toggle sends the collection key");
  assert(run(`collectionOwned.has("p:3")`), "toggle response updates collectionOwned");
  assert(run(`collectionBookmarks.has("pet:3")`), "toggle response updates collectionBookmarks");
  assert(run(`__renderCalls`) >= 1, "toggle re-renders the view");
  assertEqual(run(`__toast.msg`), "Marked as collected", "toggle shows a toast");
  // Reopen the modal after a check-off inside the pet modal.
  elements["modal"].hidden = false;
  run(`__renderCalls = 0;`);
  await run(`toggleCollection("owned", "p:3", "3")`);
  assertEqual(capturedModal.panelClass, "modal-panel--pet", "pet modal refreshes after check-off");
  assert(plain(capturedModal.html).includes("Koko"), "refreshed pet modal shows the same pet");
  elements["modal"].hidden = true;
  run(`collectionBookmarks.clear();`);
  await run(`toggleCollection("bookmarks", "pet:3", "")`);
  assertEqual(run(`__lastApi.opts.body.list`), "bookmarks", "bookmark toggle sends bookmarks list");
  assert(run(`collectionBookmarks.has("pet:3")`), "bookmark response updates bookmarks");
  assertEqual(run(`__toast.msg`), "Bookmark added", "bookmark toggle shows a toast");

  // ---- 6. Item Collection Book ----
  run(`currentSection = "items"; itemSubView = "collection"; itemCollectionStatus = "active"; itemCollectionTab = "attack"; itemCollectionCraftable = false; collectionBookmarksOnly = false; filters.search = ""; collectionOwned.clear(); collectionBookmarks.clear();`);
  html = run(`collectionViewHtml()`);
  text = plain(html);
  assertEqual(count(html, /class="coll-card coll-item-card/g), 246, "Active Attack tab renders 246 groups");
  assert(text.includes("538 active / 558 total groups"), "Item summary shows active/total group counts");
  assert(html.includes('data-act="coll-item-craftable"'), "Craftable filter control exists");
  assert(html.includes('data-act="coll-item-status" data-status="active"') && html.includes('data-act="coll-item-status" data-status="expired"'), "Active/Expired status controls exist");
  assert(text.includes("Cultist's Cry") && text.includes("Colorless Earring"), "Item collection group and item names render");
  assert(html.includes('data-act="item" data-id="4010610010"'), "Item name links to the existing item detail modal");
  assert(text.includes("Multi-Purpose Hand Tools (Normal)"), "Substitute item is shown");
  assert(html.includes('data-key="i:2001:1"'), "Item row check-off key uses i:group:row");
  assert(html.includes('data-act="craft" data-id="1061001"'), "Craftable row links to the recipe");
  assert(html.includes("Craftable"), "Craftable badge renders");

  // Craftable filter count matches the data.
  const attackCraftable = coll.items.groups.filter((g) => g.active && g.tab === "attack" && g.craftable_count).length;
  run(`itemCollectionCraftable = true;`);
  html = run(`renderItemCollectionView()`);
  assertEqual(count(html, /class="coll-card coll-item-card/g), attackCraftable, "Craftable filter shows only groups with a craftable item");
  assert(html.includes('data-act="coll-item-craftable" aria-pressed="true"'), "Craftable filter reports pressed state");
  run(`itemCollectionCraftable = false;`);

  // Tab and status counts.
  run(`itemCollectionTab = "defense";`);
  assertEqual(count(run(`renderItemCollectionView()`), /class="coll-card coll-item-card/g), 165, "Active Defense tab renders 165 groups");
  run(`itemCollectionTab = "event";`);
  html = run(`renderItemCollectionView()`);
  assertEqual(count(html, /class="coll-card coll-item-card/g), 8, "Active Event tab renders 8 groups");
  assert(text.includes("Battle Pass") || html.includes("Battle Pass - General"), "Active Battle Pass collection renders");
  assert(html.includes("Battle Pass Season 2 Collection Registration Item"), "Battle Pass registration item has a readable name");
  assert(plain(html).includes("Ends 2027-01-07"), "Active collection shows its end date");
  run(`itemCollectionStatus = "expired";`);
  html = run(`renderItemCollectionView()`);
  assertEqual(count(html, /class="coll-card coll-item-card/g), 20, "Expired Event tab renders 20 groups");
  assert(html.includes("Infinite Breakthrough"), "Expired seasonal collection renders");
  assert(html.includes("Ended 2026-") || html.includes("coll-date is-expired"), "Expired collection marks its end date");
  run(`itemCollectionStatus = "active"; itemCollectionTab = "attack";`);

  // Search and bookmarked-only filter.
  run(`filters.search = "Colorless";`);
  html = run(`renderItemCollectionView()`);
  assertEqual(count(html, /class="coll-card coll-item-card/g), 1, "Item search matches the Colorless Earring group");
  run(`filters.search = ""; collectionBookmarks.add("item-group:2001"); collectionBookmarksOnly = true;`);
  html = run(`renderItemCollectionView()`);
  assertEqual(count(html, /class="coll-card coll-item-card/g), 1, "Bookmarked-only shows one item collection group");
  assert(html.includes('data-act="coll-toggle" data-list="bookmarks" data-key="item-group:2001"'), "Bookmarked item group keeps its star button");
  run(`collectionBookmarksOnly = false; collectionBookmarks.delete("item-group:2001");`);

  // ---- 7. Monster Collection Book ----
  const monsterAreaOf = (g) => (g.map && g.map.area) ? g.map.area : "Other regions";
  const monsterAreaGroups = (area) => coll.monsters.groups.filter((g) => monsterAreaOf(g) === area);
  const monsterAreaLevels = (area) => monsterAreaGroups(area).reduce((n, g) => n + g.total_levels, 0);
  run(`currentSection = "monsters"; monsterSubView = "collection"; filters.search = ""; collectionBookmarksOnly = false; monsterCollectionAreaFilter = ""; collectionOwned.clear(); collectionBookmarks.clear();`);
  html = run(`collectionViewHtml()`);
  text = plain(html);
  assertEqual(count(html, /class="coll-card coll-monster-card/g), 13, "Monster codex starts with the first area and its 13 region cards");
  assertEqual(count(html, /class="coll-monster-region"/g), 1, "Monster codex shows one area section at a time");
  assertEqual(count(html, /class="coll-monster-grid"/g), 1, "The selected area has one region card grid");
  assertEqual(count(html, /data-act="coll-monster-area"/g), 4, "Four region tabs render");
  assert(!html.includes('data-area="all"'), "Monster codex has no all-regions control");
  assert(html.includes('class="coll-tabs coll-tabs--sub coll-region-tabs" role="group" aria-label="Monster codex areas"'), "Region tabs use pressed-button group semantics");
  assert(html.includes('class="coll-tab active" data-act="coll-monster-area" data-area="Cite de Reboldoeux" aria-pressed="true"'), "Cite de Reboldoeux tab is active by default");
  assert(html.includes('data-area="Cite de Reboldoeux" aria-pressed="true">Cite de Reboldoeux <span class="coll-tab-count">13</span>'), "Cite de Reboldoeux tab shows its 13 regions");
  assert(html.includes('data-act="coll-monster-area" data-area="The Port of Coimbra" aria-pressed="false">The Port of Coimbra <span class="coll-tab-count">17</span>'), "The Port of Coimbra tab shows its 17 regions");
  assert(html.includes('data-act="coll-monster-area" data-area="City of Auch" aria-pressed="false">City of Auch <span class="coll-tab-count">9</span>'), "City of Auch tab shows its 9 regions");
  assert(html.includes('data-act="coll-monster-area" data-area="Los Toldos" aria-pressed="false">Los Toldos <span class="coll-tab-count">2</span>'), "Los Toldos tab shows its 2 regions");
  assert(text.includes("Pick one area to keep the codex small."), "Summary note names the area picker");
  assert(html.includes('data-area="Cite de Reboldoeux" aria-label="Cite de Reboldoeux collection regions"'), "Selected region section is labeled with the active area");
  assert(text.includes("13 regions · 95 monsters · 0/475 levels"), "Cite de Reboldoeux heading shows its region, monster and level totals");
  assert(text.includes("13/13 regions shown"), "Selected tab shows the visible region count");
  assert(CSS.includes(".coll-monster-region") && CSS.includes(".coll-region-head") && CSS.includes("columns: 390px"), "Region section and balanced card columns are styled");
  assert(CSS.includes(".coll-empty .coll-pills"), "Empty-state area jump links are centered");
  assertEqual(count(html, /data-key="m:/g), monsterAreaLevels("Cite de Reboldoeux"), "Only the selected area's monster level check-off buttons render");
  assertEqual(count(html, /data-key="m:/g), 475, "Cite de Reboldoeux renders its 475 level check-offs");
  assert(text.includes("0/299") && text.includes("0/1,495"), "Monster summary counts all regions");
  assert(!text.includes("El Lago de Tres Hermanas"), "Regions from other areas are hidden on the default tab");

  // Region tab click switches the visible area and keeps focus on the active tab.
  run(`__focused = null; __scrolled = null; __origQuerySelector = document.querySelector; document.querySelector = function (sel) { if (String(sel).indexOf('data-area="City of Auch"') !== -1) return { focus(opts) { __focused = opts; }, scrollIntoView(opts) { __scrolled = opts; } }; return __origQuerySelector.call(document, sel); };`);
  run(`__renderCalls = 0;`);
  run(`onClickDelegate({ target: { closest(sel) { if (sel === "[data-act]") return { getAttribute(k) { return k === "data-act" ? "coll-monster-area" : k === "data-area" ? "City of Auch" : null; } }; return null; } } });`);
  assertEqual(run(`monsterCollectionAreaFilter`), "City of Auch", "Region tab click selects the clicked area");
  assert(run(`__renderCalls`) >= 1, "Region tab click re-renders the codex");
  assertEqual(run(`__focused && __focused.preventScroll`), true, "Area switch restores focus to the active tab without vertical scroll");
  assertEqual(run(`__scrolled && __scrolled.inline`), "nearest", "Area switch scrolls the active tab into view");
  run(`document.querySelector = __origQuerySelector;`);
  html = run(`renderMonsterCollectionView()`);
  text = plain(html);
  assertEqual(count(html, /class="coll-card coll-monster-card/g), 9, "City of Auch tab shows its 9 region cards");
  assertEqual(count(html, /class="coll-monster-region"/g), 1, "City of Auch tab shows one area section");
  assert(html.includes('class="coll-tab active" data-act="coll-monster-area" data-area="City of Auch" aria-pressed="true"'), "City of Auch tab is marked active");
  assert(text.includes("9 regions · 73 monsters · 0/365 levels"), "City of Auch heading shows its region, monster and level totals");
  assertEqual(count(html, /data-key="m:/g), 365, "City of Auch renders its 365 level check-offs");
  assert(text.includes("El Lago de Tres Hermanas"), "El Lago de Tres Hermanas region renders in its own area tab");
  assert(html.includes('data-act="map" data-id="map::WORLD_AUCHBATTLE2_01"'), "Region links to the app map modal");
  assertEqual(count(html, /data-key="m:7030:/g), 45, "El Lago region has 45 level check-offs");
  assert(text.includes("Status Effect Resistance +5") && text.includes("Critical Resistance +4") && text.includes("Critical Damage +22") && text.includes("Cooldown -5"), "Monster bonus tiers render native values");

  // Each remaining tab shows only its own area.
  run(`monsterCollectionAreaFilter = "The Port of Coimbra";`);
  html = run(`renderMonsterCollectionView()`);
  text = plain(html);
  assertEqual(count(html, /class="coll-card coll-monster-card/g), 17, "The Port of Coimbra tab shows its 17 regions");
  assertEqual(count(html, /class="coll-monster-region"/g), 1, "Coimbra tab shows one area section");
  assert(html.includes('data-act="coll-monster-area" data-area="The Port of Coimbra" aria-pressed="true"'), "Selected Coimbra tab is marked pressed");
  assert(text.includes("17 regions · 110 monsters · 0/550 levels"), "Coimbra heading shows its region, monster and level totals");
  assert(text.includes("The Port of Coimbra") && !text.includes("El Lago de Tres Hermanas"), "Coimbra tab hides regions from other areas");
  run(`monsterCollectionAreaFilter = "Los Toldos";`);
  html = run(`renderMonsterCollectionView()`);
  assertEqual(count(html, /class="coll-card coll-monster-card/g), 2, "Los Toldos tab shows its 2 regions");
  run(`monsterCollectionAreaFilter = "No Such Area";`);
  html = run(`renderMonsterCollectionView()`);
  text = plain(html);
  assertEqual(count(html, /class="coll-card coll-monster-card/g), 13, "Unknown region filter falls back to the first area");
  assert(html.includes('data-area="Cite de Reboldoeux" aria-pressed="true"'), "Fallback marks the first area tab pressed");

  // Search filters inside the selected area.
  run(`monsterCollectionAreaFilter = "City of Auch"; filters.search = "El Lago";`);
  html = run(`renderMonsterCollectionView()`);
  assertEqual(count(html, /class="coll-card coll-monster-card/g), 1, "Monster search filters the selected area to El Lago");
  assertEqual(count(html, /data-key="m:7030:/g), 45, "Filtered El Lago region still shows its 45 levels");
  run(`monsterCollectionAreaFilter = "Cite de Reboldoeux";`);
  html = run(`renderMonsterCollectionView()`);
  text = plain(html);
  assertEqual(count(html, /class="coll-card coll-monster-card/g), 0, "Search stays inside the selected area");
  assert(text.includes("No monster regions match your search in Cite de Reboldoeux."), "Empty search state names the selected area limit");
  assert(text.includes("Search matches in other areas:"), "Empty search state points to other areas");
  assert(html.includes('class="coll-pill" data-act="coll-monster-area" data-area="City of Auch">City of Auch <span class="coll-pill-count">1</span>'), "Empty search state offers a jump to the area with the match");
  run(`filters.search = "";`);

  // Check one full monster: maxed count and level count update.
  run(`monsterCollectionAreaFilter = "City of Auch"; ${JSON.stringify(elLagoLevelKeys)}.forEach((k) => collectionOwned.add(k));`);
  html = run(`renderMonsterCollectionView()`);
  text = plain(html);
  assert(text.includes("1/299") && text.includes("5/1,495"), "Monster top summary updates after maxing one monster");
  assert(text.includes("1/9 monsters maxed") && text.includes("5/45 levels"), "El Lago region card shows its own maxed/level counts");
  assert(html.includes("coll-monster-row is-complete"), "Maxed monster row gets the complete style");

  // Bookmark filter stays inside the selected area.
  run(`collectionBookmarks.add("monster-group:7030"); collectionBookmarksOnly = true;`);
  html = run(`renderMonsterCollectionView()`);
  assertEqual(count(html, /class="coll-card coll-monster-card/g), 1, "Bookmarked-only shows only the bookmarked monster region");
  assert(html.includes('data-key="monster-group:7030"'), "Bookmarked monster region keeps its star button");
  run(`monsterCollectionAreaFilter = "Cite de Reboldoeux";`);
  html = run(`renderMonsterCollectionView()`);
  text = plain(html);
  assertEqual(count(html, /class="coll-card coll-monster-card/g), 0, "Bookmarked-only hides areas with no bookmarks");
  assert(text.includes("No bookmarked monster regions in Cite de Reboldoeux."), "Empty bookmark state names the selected area limit");
  assert(text.includes("Bookmarked regions in other areas:"), "Empty bookmark state points to other areas");
  assert(html.includes('class="coll-pill" data-act="coll-monster-area" data-area="City of Auch">City of Auch <span class="coll-pill-count">1</span>'), "Empty bookmark state offers a jump to the bookmarked area");
  run(`collectionBookmarksOnly = false; collectionBookmarks.delete("monster-group:7030"); collectionOwned.clear(); monsterCollectionAreaFilter = "";`);

  console.log(`\nCollection Book UI tests: ${passed} passed, ${failed} failed`);
  if (failed) process.exit(1);
})();
