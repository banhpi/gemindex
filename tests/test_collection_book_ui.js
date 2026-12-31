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
  "map-boss-wrap", "map-boss-toggle", "search", "grid", "section-title", "section-sub", "modal", "modal-panel",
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
function clickAct(kind, extra) {
  sandbox.__clickAttrs = Object.assign({ "data-act": kind }, extra || {});
  run(`onClickDelegate({ target: { closest(sel) { if (sel === "[data-act]") return { getAttribute(k) { return __clickAttrs[k] != null ? __clickAttrs[k] : null; } }; return null; } } });`);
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
assert(CSS.includes(".coll-hero-grow-range") && CSS.includes(".coll-hero-grow-value") && CSS.includes(".coll-hero-grow-scale"), "Hero growth slider styles are present");
assert(CSS.includes("@media (max-width: 600px), (max-width: 900px) and (max-height: 480px) and (orientation: landscape)") && CSS.includes(".coll-hero-grow-row.is-locked .coll-hero-grow-field { display: none; }"), "Locked hero rows hide disabled sliders on phone portrait and short landscape");

run(`currentSection = "characters"; characterSubView = "collection"; heroCollectionTab = "hero"; itemSubView = "items"; monsterSubView = "monsters";`);
assert(run(`isCollectionView()`), "characters collection subview is active");
assertEqual(run(`collectionBookTitle()`), "Hero Collections", "Heroes collection title");
run(`heroCollectionTab = "pets"; syncViewTitles();`);
assert(run(`isPetCollectionView()`), "Pet tab is detected as the pet collection view");
assertEqual(run(`collectionBookTitle()`), "Pet Collection", "Pet tab title is Pet Collection");
assertEqual(run(`sectionViewTitle()`), "Pet Collection", "Pet tab heading names Pet Collection");
assertEqual(run(`collectionSearchPlaceholder()`), "Search pets, bonuses or sources...", "Pet tab search placeholder names pets");
assertEqual(elements["section-title"].textContent, "Pet Collection", "Pet tab updates the page heading");
assertEqual(sandbox.document.title, "Pet Collection · GEM Index by BanhPi", "Pet tab updates the window title");
run(`heroCollectionTab = "hero"; syncViewTitles();`);
assert(!run(`isPetCollectionView()`), "Hero tab is not the pet collection view");
assertEqual(elements["section-title"].textContent, "Hero Collections", "Hero tab keeps the Hero Collections heading");
assertEqual(sandbox.document.title, "GEM Index by BanhPi", "Hero tab restores the window title");
run(`itemSubView = "collection";`); run(`currentSection = "items";`);
assert(run(`isCollectionView()`), "items collection subview is active");
assertEqual(run(`collectionBookTitle()`), "Item Collections", "Items collection title");
run(`monsterSubView = "collection";`); run(`currentSection = "monsters";`);
assert(run(`isCollectionView()`), "monsters collection subview is active");
assertEqual(run(`collectionBookTitle()`), "Monster Collections", "Monsters collection title");
run(`characterSubView = "characters"; itemSubView = "items"; monsterSubView = "monsters";`);

// ---- 2. Hero Collection view ----
run(`currentSection = "characters"; characterSubView = "collection"; heroCollectionTab = "hero";`);
let html = run(`collectionViewHtml()`);
let text = plain(html);
assert(text.includes("Hero Collection") && text.includes("Pet Collection"), "Hero Collection Book has Hero Collection and Pet Collection tabs");
assert(html.includes('aria-label="Hero and Pet Collection tabs"'), "Hero and Pet Collection tabs share one named tab list");
assertEqual(count(html, /class="coll-card coll-hero-card/g), 25, "25 hero collection group cards render");
assertEqual(count(html, /data-key="h:/g), 71, "71 hero check-off buttons render");
assert(html.includes(`data-key="${firstHeroKeys[0]}"`), "Retiff check-off uses the stable h:connect:hero key");
assert(text.includes("The Beginning of a New History") && text.includes("Retiff"), "Hero group and hero names render");
assert(text.includes("Each hero counts once. A collection unlocks Level, Skill level and Costumes when all its heroes are checked.") && !text.includes("Group growth totals and tiers add up"), "Hero summary note is short and plain");
assertEqual(count(html, /class="coll-inline-link coll-hero-name"/g), 71, "Hero names are inline buttons");
assert(text.includes("Growth bonus") && text.includes("No growth tiers reached yet.") && !text.includes("Collection bonus"), "Hero growth bonus starts empty instead of showing the maximum sum");
assertEqual(count(html, /data-act="coll-hero-grow"/g), 0, "Old combined-total inputs are removed");
assertEqual(count(html, /class="coll-hero-grow-range"/g), 213, "Each hero has Level, Skill level and Costumes sliders");
assertEqual(count(html, /data-act="coll-hero-grow-hero"/g), 213, "Each hero has three growth sliders");
assertEqual(count(html, /<select|coll-hero-grow-select|type="number"/g), 0, "Old growth number inputs and costume dropdown are removed");
assert(html.includes('type="range" min="1" max="80" step="1" value="1"') && html.includes('type="range" min="0" max="40" step="1" value="0"') && html.includes('type="range" min="0" max="2" step="1" value="0"'), "Sliders use level, skill level and costume ranges");
assert(html.includes('aria-valuetext="Level 1"') && html.includes('aria-valuetext="Skill level 0"') && html.includes('aria-valuetext="Costumes 0"'), "Sliders include readable screen reader values");
assertEqual(count(html, /class="coll-hero-grow-row is-locked"/g), 71, "Hero growth rows stay locked until the collection is complete");
assertEqual(count(html, /class="coll-hero-grow-lock"/g), 71, "Each locked hero row explains how to unlock its fields");
assertEqual(count(html, /data-act="coll-hero-grow-hero"[^>]* disabled/g), 213, "Hero growth sliders are disabled while the collection is incomplete");
assertEqual(count(html, /class="coll-growth-panel[ "]/g), 0, "Growth tier panels stay locked until the collection is complete");
assert(text.includes("Unlocks when the collection is complete") && text.includes("Check all 6 heroes in this collection to unlock Level, Skill level and Costumes.") && !text.includes("Group total"), "Incomplete groups show lock text instead of growth totals");
assert(html.includes(`data-act="coll-hero-grow-hero" data-hero="${firstHeroGroup.heroes[0].hero_index}" data-grow-type="0"`), "Hero growth inputs use the hero index and grow type keys");
sandbox.__savedColl = coll;
run(`DB.collections = { heroes: { groups: [{ heroes: [{ hero_index: 1 }, { hero_index: 2 }], growth: { types: [{ grow_type: 1, rows: [{ value: 100 }] }] } }] } };`);
assertEqual(run(`collHeroGrowDataMax(collHeroGrowField(1))`), 50, "Skill slider max follows the local growth tiers per hero");
assertEqual(run(`collHeroGrowDataMax(collHeroGrowField(0))`), 80, "Level slider max keeps its fallback when tiers are missing");
run(`DB.collections = __savedColl;`);
assert(text.includes("Basic"), "Hero source label renders");
assert(html.includes('data-act="coll-hero-tab" data-tab="pets"'), "Pet Collection tab button is wired");
assert(html.includes('data-act="coll-toggle" data-list="bookmarks" data-key="hero-group:1111"'), "Hero group bookmark button exists");
run(`${JSON.stringify(firstHeroKeys)}.forEach((k) => collectionOwned.add(k));`);
html = run(`renderHeroGroupsView()`);
text = plain(html);
assert(text.includes("6/6 heroes · Complete"), "Hero group completes when all heroes are checked");
assert(text.includes("6/71"), "Hero summary counts checked heroes");
assert(html.includes("coll-hero-row is-owned"), "Checked hero rows get the collected style");
assert(text.includes("1/29 reached") && !text.includes("Minimum 6 (1 per checked hero)"), "Checked heroes unlock the first Level tier without the old minimum hint");
assert(text.includes("Level 6") && text.includes("Skill 40") && text.includes("Costume 2"), "Growth steps show accurate level, skill and costume thresholds after unlock");
assert(html.includes("Level tier list (17)") && html.includes("Skill Level tier list (6)") && html.includes("Costume tier list (6)"), "Each growth type has its own tier list");
const firstGroupCard = html.split('<article class="coll-card coll-hero-card')[1].split("</article>")[0];
assert(plain(firstGroupCard).includes("Attack +2") && !plain(firstGroupCard).includes("Attack +6"), "Growth bonus shows the reached tier only");
assert(!firstGroupCard.includes(" is-locked") && !firstGroupCard.includes(" disabled"), "Complete collection unlocks every hero growth field in the group");
assertEqual(count(html, /class="coll-hero-grow-row is-locked"/g), 65, "Other incomplete collections keep their growth fields locked");
assertEqual(count(html, /class="coll-growth-panel[ \"]/g), 3, "Complete collection shows its growth tier panels");
assert(firstGroupCard.indexOf('class="coll-hero-list"') >= 0 && firstGroupCard.indexOf('class="coll-hero-list"') < firstGroupCard.indexOf('coll-growth-tracker') && firstGroupCard.indexOf('class="coll-growth-head"') > firstGroupCard.indexOf('class="coll-hero-list"'), "Growth tier summary and panels sit below the hero list");
assert(plain(firstGroupCard).includes("Hero total 6 from hero values"), "Default Level hero total follows the six owned heroes (1 each)");
run(`collectionHeroGrow.set("h:${firstHeroGroup.heroes[0].hero_index}:0", 20); collectionHeroGrow.set("h:${firstHeroGroup.heroes[0].hero_index}:1", 60); collectionHeroGrow.set("h:${firstHeroGroup.heroes[0].hero_index}:2", 2); collectionHeroGrow.set("h:${firstHeroGroup.heroes[1].hero_index}:0", 10); collectionHeroGrow.set("h:${firstHeroGroup.heroes[1].hero_index}:2", 1);`);
html = run(`renderHeroGroupsView()`);
text = plain(html);
const enteredCard = html.split('<article class="coll-card coll-hero-card')[1].split("</article>")[0];
assert(plain(enteredCard).includes("Hero total 34 from hero values") && plain(enteredCard).includes("Hero total 60 from hero values") && plain(enteredCard).includes("Hero total 3 from hero values"), "Hero totals add up from individual hero values");
assert(plain(enteredCard).includes("4/29 reached"), "Hero totals unlock Level, Skill Level and Costume tiers");
assert(plain(enteredCard).includes("Attack +2") && plain(enteredCard).includes("Cooldown -8") && plain(enteredCard).includes("Status Effect Resistance +17"), "Growth bonus sums reached tiers by ability type");
assert(plain(enteredCard).includes("Next at 60:") && plain(enteredCard).includes("Next at 80:") && plain(enteredCard).includes("Next at 4:"), "Each growth panel shows its next tier");
assertEqual(count(enteredCard, /coll-growth-row is-reached/g), 4, "Reached tier rows get the reached style");
assertEqual(count(enteredCard, /coll-growth-row is-next/g), 3, "Each growth panel marks one next tier");
assertEqual(count(enteredCard, /coll-hero-grow-clear/g), 0, "Old combined-total clear buttons are removed");
assert(plain(enteredCard).includes("Costume ×2") && plain(enteredCard).includes("Costume ×1"), "Hero rows show which heroes have costumes owned");
const hero0Input = (type) => (enteredCard.match(new RegExp(`<input[^>]*data-hero="${firstHeroGroup.heroes[0].hero_index}"[^>]*data-grow-type="${type}"[^>]*>`)) || [""])[0];
assert(hero0Input(0).includes('value="20"') && hero0Input(0).includes('max="80"') && hero0Input(0).includes('aria-valuetext="Level 20"'), "Level slider keeps the saved level inside the normal range");
assert(hero0Input(1).includes('value="60"') && hero0Input(1).includes('max="60"') && hero0Input(1).includes('aria-valuetext="Skill level 60"'), "Skill slider keeps a saved value above 40 and extends its max");
assert(hero0Input(2).includes('value="2"') && hero0Input(2).includes('max="2"') && hero0Input(2).includes('aria-valuetext="Costumes 2"'), "Costume slider keeps the saved costume count");
assert(enteredCard.includes('data-coll-grow-value>20</b>') && enteredCard.includes('data-coll-grow-value>60</b>') && enteredCard.includes('data-coll-grow-value>2</b>'), "Sliders show the saved numbers beside their labels");
run(`collectionOwned.clear(); collectionHeroGrow.clear(); collectionHeroGrow.set("${firstHeroGroup.connect_index}:0", 30);`);
const legacyCard = run(`renderHeroGroupsView()`).split('<article class="coll-card coll-hero-card')[1].split("</article>")[0];
assert(!plain(legacyCard).includes("Hero total 30") && plain(legacyCard).includes("Unlocks when the collection is complete"), "Saved combined totals stay hidden while the group is incomplete");
assertEqual(count(legacyCard, /coll-hero-grow-clear/g), 0, "Incomplete groups show no old combined-total clear button");
run(`${JSON.stringify(firstHeroKeys)}.forEach((k) => collectionOwned.add(k));`);
const legacyCompleteCard = run(`renderHeroGroupsView()`).split('<article class="coll-card coll-hero-card')[1].split("</article>")[0];
assert(plain(legacyCompleteCard).includes("Hero total 30 saved combined total"), "Old combined totals still show for a complete group with no hero values");
assertEqual(count(legacyCompleteCard, /coll-hero-grow-clear/g), 1, "Old combined totals show one clear button on a complete group");
run(`collectionHeroGrow.clear(); collectionHeroGrow.set("${firstHeroGroup.connect_index}:0", 30); collectionHeroGrow.set("${firstHeroGroup.connect_index}:1", 40); collectionHeroGrow.set("h:${firstHeroGroup.heroes[0].hero_index}:0", 20);`);
const mixedCard = run(`renderHeroGroupsView()`).split('<article class="coll-card coll-hero-card')[1].split("</article>")[0];
assert(plain(mixedCard).includes("Hero total 25 from hero values") && plain(mixedCard).includes("Hero total 40 saved combined total"), "Legacy fallback is scoped per grow type");
run(`collectionHeroGrow.clear(); collectionOwned.clear();`);
sandbox.__focused = [];
run(`__origQuery = document.querySelector; document.querySelector = () => ({ focus() { __focused.push("focused"); } }); restoreCollectionFocus({ selector: "[data-act='coll-hero-grow-hero']", start: 1, end: 1 }); document.querySelector = __origQuery;`);
assert(run(`__focused.includes("focused")`), "collection focus restore refocuses the saved control");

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
const petCssRule = (selector) => {
  const at = CSS.indexOf(selector + " {");
  return at < 0 ? "" : CSS.slice(at, CSS.indexOf("}", at) + 1);
};
const petCssValue = (selector, prop) => {
  const rule = petCssRule(selector);
  const decl = rule.slice(rule.indexOf("{") + 1, rule.lastIndexOf("}")).split(";").map((s) => s.trim());
  const found = decl.find((s) => s.startsWith(prop + ":"));
  return found ? found.slice(prop.length + 1).trim() : "";
};
const colorRgb = (value) => value.startsWith("#")
  ? [1, 3, 5].map((i) => parseInt(value.slice(i, i + 2), 16))
  : (value.match(/[\d.]+/g) || []).slice(0, 3).map(Number);
const colorAlpha = (value) => value.startsWith("rgba(") ? Number((value.match(/[\d.]+/g) || [])[3] || 1) : 1;
const petBadgeContrast = (grade) => {
  const selector = `.coll-grade--${grade}`;
  const fg = colorRgb(petCssValue(selector, "color"));
  const fill = petCssValue(selector, "background-color");
  const alpha = colorAlpha(fill);
  const bg = colorRgb(fill).map((c, i) => alpha * c + (1 - alpha) * [20, 27, 46][i]);
  const lum = ([r, g, b]) => {
    const channel = (c) => { const n = c / 255; return n <= 0.04045 ? n / 12.92 : ((n + 0.055) / 1.055) ** 2.4; };
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b);
  };
  const [hi, lo] = [lum(fg), lum(bg)].sort((a, b) => b - a);
  return (hi + 0.05) / (lo + 0.05);
};
assert(petCssRule(".coll-grade--1").includes("rgba(74,82,102") && petCssRule(".coll-grade-border--1").includes("rgba(154,164,184"), "Normal pet grade uses grey");
assert(petCssRule(".coll-grade--2").includes("rgba(28,112,84") && petCssRule(".coll-grade--2").includes("rgba(67,197,158") && petCssRule(".coll-grade-border--2").includes("rgba(67,197,158"), "Magic pet grade uses green");
assert(petCssRule(".coll-grade--3").includes("rgba(47,111,176") && petCssRule(".coll-grade--3").includes("rgba(74,159,232") && petCssRule(".coll-grade-border--3").includes("rgba(74,159,232"), "Rare pet grade uses blue");
assert(petCssRule(".coll-grade--4").includes("rgba(104,63,168") && petCssRule(".coll-grade--4").includes("rgba(176,123,240") && petCssRule(".coll-grade-border--4").includes("rgba(176,123,240"), "Epic pet grade uses purple");
assert(petCssRule(".coll-grade--5").includes("rgba(158,94,8") && petCssRule(".coll-grade--5").includes("rgba(245,166,35") && petCssRule(".coll-grade-border--5").includes("rgba(245,166,35"), "Legendary pet grade uses gold");
for (const grade of [1, 2, 3, 4, 5]) {
  assert(html.includes(`coll-grade-border--${grade}`) && html.includes(`coll-grade coll-grade--${grade}`), `Pet view uses grade ${grade} color classes`);
  assert(petBadgeContrast(grade) >= 4.5, `Pet grade ${grade} badge text meets WCAG AA contrast`);
}
assert(html.includes("/static/images/pets/3.webp") && html.includes("/static/images/pets/4002.webp"), "Pet tiles use extracted pet images");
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
assert(modal.includes('src="/static/images/pets/3.webp"'), "Pet modal shows the pet image");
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
    await Promise.resolve();
    __lastApi = { url: url, opts: opts };
    if (url === "/api/state/collection/hero-grow") {
      const key = String(opts.body.key), value = Number(opts.body.value) || 0;
      const list = [];
      for (const entry of collectionHeroGrow.entries()) {
        if (entry[0] !== key && entry[1] > 0) list.push(entry[0] + ":" + entry[1]);
      }
      if (value > 0) list.push(key + ":" + value);
      return { collection_owned: [...collectionOwned], collection_bookmarks: [...collectionBookmarks], collection_hero_grow: list };
    }
    if (url === "/api/state/collection/toggle") {
      const target = opts.body.list === "bookmarks" ? collectionBookmarks : collectionOwned;
      if (target.has(opts.body.key)) target.delete(opts.body.key); else target.add(opts.body.key);
    }
    return {
      collection_owned: [...collectionOwned], collection_bookmarks: [...collectionBookmarks],
      collection_hero_grow: [...collectionHeroGrow.entries()].filter((entry) => entry[1] > 0).map((entry) => entry[0] + ":" + entry[1]),
    };
  };
`);
// Boot and refresh share the same state applier; it must load persisted keys.
run(`collectionOwned.clear(); collectionBookmarks.clear(); collectionHeroGrow.clear();`);
run(`applyCollectionState({ owned: [], collection_owned: ["h:11111:1000100100", "p:3"], collection_bookmarks: ["hero-group:1111", "pet:3"], collection_hero_grow: ["h:1000100100:0:30", "11111:2:4", "bad", "h:1000100100:1:0"] });`);
assert(run(`collectionOwned.has("h:11111:1000100100") && collectionOwned.has("p:3")`), "state applier loads collection_owned keys");
assert(run(`collectionBookmarks.has("hero-group:1111") && collectionBookmarks.has("pet:3")`), "state applier loads collection_bookmarks keys");
assert(run(`collectionHeroGrow.get("h:1000100100:0") === 30 && collectionHeroGrow.get("11111:2") === 4`), "state applier loads hero and legacy growth totals");
assertEqual(run(`collectionHeroGrow.size`), 2, "state applier ignores malformed and zero hero growth entries");
run(`applyCollectionState({ collection_owned: null, collection_bookmarks: undefined });`);
assertEqual(run(`collectionOwned.size + collectionBookmarks.size + collectionHeroGrow.size`), 0, "state applier tolerates missing collection arrays");
run(`collectionOwned.clear(); collectionBookmarks.clear(); collectionHeroGrow.clear(); collectionBookmarks.add("pet:3"); __renderCalls = 0; __toast = null;`);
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

  // Hero growth values stay locked until every hero in the collection is checked.
  run(`collectionOwned.clear(); collectionBookmarks.clear(); collectionHeroGrow.clear(); __renderCalls = 0; __toast = null; __lastApi = null;`);
  const blockedSave = await run(`setHeroHeroGrowValue("1000100100", 0, "30")`);
  assertEqual(blockedSave, false, "hero growth save returns false while the collection is incomplete");
  assertEqual(run(`__lastApi`), null, "hero growth save sends no request while the collection is incomplete");
  assertEqual(run(`__toast.msg`), "Check all heroes in this collection to unlock growth fields.", "blocked hero growth save explains the collection lock");
  run(`${JSON.stringify(firstHeroKeys)}.forEach((k) => collectionOwned.add(k)); __renderCalls = 0; __toast = null; __lastApi = null;`);
  await run(`setHeroHeroGrowValue("1000100100", 0, "30")`);
  assertEqual(run(`__lastApi.url`), "/api/state/collection/hero-grow", "hero growth posts to the hero growth endpoint");
  assertEqual(run(`__lastApi.opts.method`), "POST", "hero growth uses POST");
  assertEqual(run(`__lastApi.opts.body.key`), "h:1000100100:0", "hero growth sends the hero index and grow type key");
  assertEqual(run(`__lastApi.opts.body.value`), 30, "hero growth sends the number value");
  assertEqual(run(`collectionHeroGrow.get("h:1000100100:0")`), 30, "hero growth response updates local state");
  assert(run(`__renderCalls`) >= 1, "hero growth save re-renders the view");
  assertEqual(run(`__toast.msg`), "Hero level saved", "hero growth save shows a toast");
  await run(`setHeroHeroGrowValue("1000100100", 2, "5")`);
  assertEqual(run(`collectionHeroGrow.get("h:1000100100:2")`), 2, "costume count clamps to 2");
  await run(`setHeroHeroGrowValue("1000100100", 2, "0")`);
  assert(!run(`collectionHeroGrow.has("h:1000100100:2")`), "zero clears a saved hero costume count");
  assertEqual(run(`__toast.msg`), "Hero costumes cleared", "clearing a hero value shows a toast");
  await run(`setHeroHeroGrowValue("1000100100", 1, "999999")`);
  assertEqual(run(`collectionHeroGrow.get("h:1000100100:1")`), 40, "skill level clamps to the slider maximum");
  run(`collectionHeroGrow.set("h:1000100100:1", 60);`);
  await run(`setHeroHeroGrowValue("1000100100", 1, "50")`);
  assertEqual(run(`collectionHeroGrow.get("h:1000100100:1")`), 50, "saved skill above 40 allows lowering to 50");
  const loweredCard = run(`renderHeroGroupsView()`).split('<article class="coll-card coll-hero-card')[1].split("</article>")[0];
  const loweredSkill = (loweredCard.match(new RegExp(`<input[^>]*data-hero="${firstHeroGroup.heroes[0].hero_index}"[^>]*data-grow-type="1"[^>]*>`)) || [""])[0];
  assert(loweredSkill.includes('value="50"') && loweredSkill.includes('max="60"'), "a lowered legacy skill value keeps its larger slider max");
  await run(`setHeroHeroGrowValue("1000100100", 1, "")`);
  assert(!run(`collectionHeroGrow.has("h:1000100100:1")`), "blank clears a saved hero value");
  await run(`handleHeroGrowChange({ value: "40", getAttribute(k) { return { "data-act": "coll-hero-grow-hero", "data-hero": "1000100100", "data-grow-type": "1" }[k] || null; } })`);
  assertEqual(run(`collectionHeroGrow.get("h:1000100100:1")`), 40, "hero growth input change handler saves the entered value");
  run(`(() => {
    __sliderValueEl = { textContent: "" };
    __sliderInput = {
      value: "55",
      attrs: {},
      closest(sel) { return sel === ".coll-hero-grow-field" ? { querySelector(s) { return s === "[data-coll-grow-value]" ? __sliderValueEl : null; } } : null; },
      getAttribute(k) { return k === "data-act" ? "coll-hero-grow-hero" : k === "data-grow-type" ? "0" : null; },
      setAttribute(k, v) { this.attrs[k] = v; },
    };
    __lastApi = null;
    onInputDelegate({ target: __sliderInput });
  })()`);
  assertEqual(run(`__sliderValueEl.textContent`), "55", "moving a hero growth slider updates its value label");
  assertEqual(run(`__sliderInput.attrs["aria-valuetext"]`), "Level 55", "moving a hero growth slider updates its screen reader value");
  assertEqual(run(`__lastApi`), null, "dragging a hero growth slider does not send a save request");
  // Rapid saves must finish in click order even when an earlier request resolves later.
  run(`collectionHeroGrow.clear(); collectionOwned.clear(); collectionBookmarks.clear(); ${JSON.stringify(firstHeroKeys)}.forEach((k) => collectionOwned.add(k)); __heroBaseApi = api; api = async function(url, opts) {
    if (url === "/api/state/collection/hero-grow") {
      const waits = Number(opts.body.value) === 10 ? 5 : 1;
      for (let i = 0; i < waits; i++) await Promise.resolve();
    }
    return __heroBaseApi(url, opts);
  };`);
  await run(`(async () => {
    const first = setHeroHeroGrowValue("1000100100", 1, "10");
    const second = setHeroHeroGrowValue("1000100100", 1, "20");
    await Promise.all([first, second]);
  })()`);
  assertEqual(run(`collectionHeroGrow.get("h:1000100100:1")`), 20, "rapid hero growth saves finish in click order");
  run(`api = __heroBaseApi;`);
  assertEqual(run(`typeof setHeroGrowValue`), "function", "old combined-total handler stays available for saved keys");
  sandbox.__growCalls = [];
  sandbox.__origSetGrow = run(`setHeroGrowValue`);
  run(`setHeroGrowValue = function(key, raw, min) { __growCalls.push({ key: key, raw: raw, min: min }); return false; };`);
  clickAct("coll-hero-grow-clear", { "data-key": "11111:2" });
  assertEqual(run(`__growCalls[0].key`), "11111:2", "legacy clear button sends its saved combined-total key");
  assertEqual(run(`__growCalls[0].raw`), 0, "legacy clear button clears the saved combined total");
  run(`setHeroGrowValue = __origSetGrow; collectionHeroGrow.clear(); collectionOwned.clear(); collectionBookmarks.clear();`);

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
  assert(text.includes("Top progress counts all regions.") && !text.includes("shard costs use the raw native item values"), "Monster summary note stays short");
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

  // Prefix level clicks: level N marks 1..N; clicking the same prefix again removes N.
  const monsterNodeExpr = `monsterCollectionNode(${elLago.collection_index}, ${elLagoMonster.monster_index})`;
  const checkedLevelsExpr = `(() => { const n = ${monsterNodeExpr}; return monsterLevelNumbers(n.m).filter((lv) => collectionOwned.has(monsterOwnedKey(n.g, n.m, lv))); })()`;
  run(`collectionOwned.clear(); monsterCollectionAreaFilter = "City of Auch";`);
  await run(`(() => { const n = ${monsterNodeExpr}; return setMonsterLevelPrefix(n.g, n.m, 4); })()`);
  assertEqual(JSON.stringify(run(checkedLevelsExpr)), JSON.stringify([1, 2, 3, 4]), "Clicking level 4 marks levels 1 through 4");
  html = run(`renderMonsterCollectionView()`);
  assertEqual(count(html, /class="coll-lvl is-on"/g), 4, "Prefix click styles four checked levels");
  assert(html.includes(`data-act="coll-monster-done" data-group="${elLago.collection_index}" data-monster="${elLagoMonster.monster_index}" aria-pressed="false"`), "Monster Done toggle renders in its off state");
  assert(html.includes('class="coll-done-btn"'), "Done button shows the off style");
  await run(`(() => { const n = ${monsterNodeExpr}; return setMonsterLevelPrefix(n.g, n.m, 4); })()`);
  assertEqual(JSON.stringify(run(checkedLevelsExpr)), JSON.stringify([1, 2, 3]), "Clicking level 4 again removes level 4");
  await run(`(() => { const n = ${monsterNodeExpr}; return setMonsterLevelPrefix(n.g, n.m, 4); })()`);
  await run(`(() => { const n = ${monsterNodeExpr}; return setMonsterLevelPrefix(n.g, n.m, 2); })()`);
  assertEqual(JSON.stringify(run(checkedLevelsExpr)), JSON.stringify([1, 2]), "Clicking level 2 marks only levels 1 and 2");
  await run(`(() => { const n = ${monsterNodeExpr}; return setMonsterLevelPrefix(n.g, n.m, 5); })()`);
  assertEqual(JSON.stringify(run(checkedLevelsExpr)), JSON.stringify([1, 2, 3, 4, 5]), "Clicking level 5 marks all five levels");

  // Quick Done button fills the whole monster, and clicking again clears it.
  await run(`(() => { const n = ${monsterNodeExpr}; return setMonsterAllLevels(n.g, n.m); })()`);
  assertEqual(run(checkedLevelsExpr).length, 0, "Done toggle clears all levels when the monster is done");
  await run(`(() => { const n = ${monsterNodeExpr}; return setMonsterLevelPrefix(n.g, n.m, 3); })()`);
  await run(`(() => { const n = ${monsterNodeExpr}; return setMonsterAllLevels(n.g, n.m); })()`);
  assertEqual(JSON.stringify(run(checkedLevelsExpr)), JSON.stringify([1, 2, 3, 4, 5]), "Done toggle fills every level from a partial prefix");
  html = run(`renderMonsterCollectionView()`);
  text = plain(html);
  assert(html.includes('class="coll-done-btn is-on"') && html.includes(`aria-pressed="true" title="Clear all levels"`), "Done button shows its active state");
  assert(html.includes("coll-monster-row is-complete"), "Done toggle marks the monster row complete");
  assert(text.includes("1/299") && text.includes("5/1,495"), "Done toggle updates summary counts");
  await run(`(() => { const n = ${monsterNodeExpr}; return setMonsterAllLevels(n.g, n.m); })()`);
  assertEqual(run(checkedLevelsExpr).length, 0, "Clicking Done again clears the whole monster");

  // Rapid clicks must run in order, not as interleaved level requests.
  run(`collectionOwned.clear();`);
  await run(`(async () => {
    const n = ${monsterNodeExpr};
    await Promise.all([setMonsterLevelPrefix(n.g, n.m, 4), setMonsterLevelPrefix(n.g, n.m, 5)]);
  })()`);
  assertEqual(JSON.stringify(run(checkedLevelsExpr)), JSON.stringify([1, 2, 3, 4, 5]), "rapid Lv 4 then Lv 5 clicks settle on levels 1 through 5");
  run(`collectionOwned.clear();`);
  await run(`(async () => {
    const n = ${monsterNodeExpr};
    await Promise.all([setMonsterAllLevels(n.g, n.m), setMonsterLevelPrefix(n.g, n.m, 2)]);
  })()`);
  assertEqual(JSON.stringify(run(checkedLevelsExpr)), JSON.stringify([1, 2]), "rapid Done then Lv 2 clicks settle on levels 1 and 2");
  run(`collectionOwned.clear();`);
  await run(`(async () => {
    const n = ${monsterNodeExpr};
    await Promise.all([setMonsterLevelPrefix(n.g, n.m, 2), setMonsterLevelPrefix(n.g, n.m, 2)]);
  })()`);
  assertEqual(JSON.stringify(run(checkedLevelsExpr)), JSON.stringify([1]), "rapid double click on Lv 2 removes level 2 after marking 1 and 2");
  run(`collectionOwned.clear();`);

  // Click delegate wiring for prefix levels and Done.
  sandbox.__levelCalls = [];
  sandbox.__origPrefix = run(`setMonsterLevelPrefix`);
  sandbox.__origDone = run(`setMonsterAllLevels`);
  sandbox.__doneCalls = [];
  run(`setMonsterLevelPrefix = function(g, m, level) { __levelCalls.push([Number(g.collection_index), Number(m.monster_index), level]); return false; };`);
  run(`setMonsterAllLevels = function(g, m) { __doneCalls.push([Number(g.collection_index), Number(m.monster_index)]); return false; };`);
  clickAct("coll-monster-level", { "data-group": String(elLago.collection_index), "data-monster": String(elLagoMonster.monster_index), "data-level": "4" });
  assertEqual(JSON.stringify(run(`__levelCalls`)), JSON.stringify([[elLago.collection_index, elLagoMonster.monster_index, 4]]), "Level click action sends the group, monster and level");
  clickAct("coll-monster-done", { "data-group": String(elLago.collection_index), "data-monster": String(elLagoMonster.monster_index) });
  assertEqual(JSON.stringify(run(`__doneCalls`)), JSON.stringify([[elLago.collection_index, elLagoMonster.monster_index]]), "Done click action sends the group and monster");
  run(`setMonsterLevelPrefix = __origPrefix; setMonsterAllLevels = __origDone; collectionOwned.clear();`);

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

  // ---- 8. My Stat Total (collection bonus sum) ----
  assert(INDEX_HTML.includes("styles.css?v=51"), "index bumps the stylesheet cache version for the phone layout fixes");
  assert(CSS.includes(".coll-stat-total-grid") && CSS.includes(".modal-panel--stat-total") && CSS.includes(".coll-tool-btn--primary"), "My Stat Total modal styles are present");

  run(`collectionOwned.clear(); collectionBookmarks.clear(); collectionBookmarksOnly = false; collectionHideCompleted = false; filters.search = ""; itemCollectionCraftable = false; itemCollectionStatus = "active"; itemCollectionTab = "attack"; petGradeFilter = "all";`);
  run(`currentSection = "characters"; characterSubView = "collection"; heroCollectionTab = "hero";`);
  let statViewHtml = run(`renderHeroGroupsView()`);
  assert(statViewHtml.includes('data-act="coll-stat-total"'), "Hero Collection Book has My Stat Total");
  assert(statViewHtml.includes('data-act="coll-bookmarks-only"') && statViewHtml.includes('data-act="coll-hide-completed"') && statViewHtml.includes('data-act="coll-reset-progress"'), "Hero toolbar keeps older collection tools next to My Stat Total");
  statViewHtml = run(`heroCollectionTab = "pets"; renderPetCollectionView()`);
  assert(statViewHtml.includes('data-act="coll-stat-total"'), "Pet Collection has My Stat Total");
  assert(statViewHtml.includes('data-act="coll-bookmarks-only"') && statViewHtml.includes('data-act="coll-reset-progress"') && !statViewHtml.includes('data-act="coll-hide-completed"'), "Pet toolbar keeps older collection tools next to My Stat Total");
  run(`heroCollectionTab = "hero"; currentSection = "items"; itemSubView = "collection";`);
  statViewHtml = run(`renderItemCollectionView()`);
  assert(statViewHtml.includes('data-act="coll-stat-total"'), "Item Collection Book has My Stat Total");
  assert(statViewHtml.includes('data-act="coll-item-craftable"') && statViewHtml.includes('data-act="coll-item-status"') && statViewHtml.includes('data-act="coll-hide-completed"') && statViewHtml.includes('data-act="coll-bookmarks-only"') && statViewHtml.includes('data-act="coll-reset-progress"'), "Item toolbar keeps older collection tools next to My Stat Total");
  run(`currentSection = "monsters"; monsterSubView = "collection"; monsterCollectionAreaFilter = "";`);
  statViewHtml = run(`renderMonsterCollectionView()`);
  assert(statViewHtml.includes('data-act="coll-stat-total"'), "Monster Collection Book has My Stat Total");
  assert(statViewHtml.includes('data-act="coll-monster-area"') && statViewHtml.includes('data-act="coll-hide-completed"') && statViewHtml.includes('data-act="coll-bookmarks-only"') && statViewHtml.includes('data-act="coll-reset-progress"'), "Monster toolbar keeps older collection tools next to My Stat Total");

  // The button opens the modal through the real click delegate.
  capturedModal = { html: "", panelClass: "" };
  clickAct("coll-stat-total");
  assertEqual(capturedModal.panelClass, "modal-panel--stat-total", "My Stat Total opens in its own modal panel");
  let statModalText = plain(capturedModal.html);
  assert(statModalText.includes("My Stat Total") && statModalText.includes("No collection rewards are unlocked yet."), "Empty My Stat Total shows an empty state");
  assert(statModalText.includes("Sum rule and limits") && statModalText.includes("It is not verified in game."), "My Stat Total states its rules and limits");
  assert(statModalText.includes("each checked hero adds 1 level") && statModalText.includes("Event pets do not count."), "My Stat Total states the hero and pet limits");
  assert(statModalText.includes("Expired limited-term groups do not count.") && statModalText.includes("Item date windows use your local calendar date"), "My Stat Total states the item expiry rule and date limit");
  assert(statModalText.includes("values add by ability type") && statModalText.includes("Flat and percent bonuses stay separate."), "My Stat Total states the sum rule");
  let statTotals = run(`collectionStatTotals("2026-12-28")`);
  assertEqual(statTotals.stats.length, 0, "No stat rows when nothing is checked");
  assertEqual(statTotals.summary.bonusCount, 0, "No bonus instances when nothing is checked");

  // Small fixture: each family follows its own unlock rule and totals sum by ability type.
  const statFixture = {
    heroes: {
      groups: [
        {
          collection_index: 1, connect_index: 10, hero_count: 2,
          heroes: [{ hero_index: 101 }, { hero_index: 102 }],
          growth: { types: [
            { grow_type: 0, label: "Level", rows: [
              { sub_key: 1, value: 2, bonuses: [{ ability_type: 21, ability: "ATK_IN", label: "Attack", value: 5, percent: false }] },
              { sub_key: 2, value: 30, bonuses: [{ ability_type: 21, ability: "ATK_IN", label: "Attack", value: 99, percent: false }] },
            ] },
            { grow_type: 1, label: "Skill Level", rows: [{ sub_key: 1, value: 40, bonuses: [{ ability_type: 21, ability: "ATK_IN", label: "Attack", value: 88, percent: false }] }] },
            { grow_type: 2, label: "Costume", rows: [{ sub_key: 1, value: 2, bonuses: [{ ability_type: 21, ability: "ATK_IN", label: "Attack", value: 77, percent: false }] }] },
          ] },
        },
        {
          collection_index: 2, connect_index: 20, hero_count: 1,
          heroes: [{ hero_index: 201 }],
          growth: { types: [{ grow_type: 0, label: "Level", rows: [{ sub_key: 1, value: 1, bonuses: [{ ability_type: 21, ability: "ATK_IN", label: "Attack", value: 50, percent: false }] }] }] },
        },
      ],
    },
    items: {
      groups: [
        { collection_index: 1, row_count: 2, rows: [{ row_key: 1 }, { row_key: 2 }], active: true, date_start: "", date_end: "", bonuses: [
          { ability_type: 1, ability: "MHP_IN", label: "Max HP", value: 10, percent: false },
          { ability_type: 21, ability: "ATK_IN", label: "Attack", value: 3, percent: false },
        ] },
        { collection_index: 2, row_count: 1, rows: [{ row_key: 1 }], active: true, date_start: "", date_end: "", bonuses: [{ ability_type: 1, ability: "MHP_IN", label: "Max HP", value: 100, percent: false }] },
        { collection_index: 3, row_count: 1, rows: [{ row_key: 1 }], active: false, date_start: "2025-01-01", date_end: "2026-01-01", bonuses: [{ ability_type: 61, ability: "COOL_TIME_IN", label: "Cooldown", value: 4, percent: false }] },
        { collection_index: 4, row_count: 1, rows: [{ row_key: 1 }], active: true, date_start: "2026-12-01", date_end: "2027-01-07", bonuses: [{ ability_type: 61, ability: "COOL_TIME_IN", label: "Cooldown", value: 4, percent: false }] },
      ],
    },
    monsters: {
      groups: [
        { collection_index: 1, total_levels: 3, monsters: [{ monster_index: 1, levels: [{ level: 1 }, { level: 2 }, { level: 3 }] }], bonus_tiers: [
          { level_value: 2, bonuses: [{ ability_type: 21, ability: "ATK_IN", label: "Attack", value: 7, percent: false }] },
          { level_value: 3, bonuses: [{ ability_type: 2, ability: "MHP_IN_RATE", label: "Max HP", value: 4, percent: true }] },
          { level_value: 4, bonuses: [{ ability_type: 77, ability: "DEF_IN", label: "Defense", value: 50, percent: false }] },
        ] },
      ],
    },
    pets: {
      pets: [
        { pet_index: 1, grade: 1, collectible: true },
        { pet_index: 2, grade: 1, collectible: true },
        { pet_index: 3, grade: 1, collectible: true },
        { pet_index: 9, grade: 1, collectible: false, event: true },
      ],
      tiers: [
        { grade: 1, tiers: [
          { threshold: 2, bonuses: [{ ability_type: 77, ability: "DEF_IN", label: "Defense", value: 2, percent: false }] },
          { threshold: 3, bonuses: [{ ability_type: 21, ability: "ATK_IN", label: "Attack", value: 6, percent: false }] },
          { threshold: 4, bonuses: [{ ability_type: 1, ability: "MHP_IN", label: "Max HP", value: 100, percent: false }] },
        ] },
      ],
    },
  };
  sandbox.__fixture = statFixture;
  run(`DB.collections = __fixture; collectionOwned.clear(); ["h:10:101", "h:10:102", "i:1:1", "i:1:2", "i:3:1", "i:4:1", "m:1:1:1", "m:1:1:2", "p:1", "p:2", "p:3", "p:9"].forEach((k) => collectionOwned.add(k));`);
  statTotals = run(`collectionStatTotals("2026-12-28")`);
  assertEqual(statTotals.summary.bonusCount, 7, "Each unlocked reward adds its bonus once");
  assertEqual(statTotals.summary.heroes.tiers, 1, "A complete hero group counts only its Level-1 tier");
  assertEqual(statTotals.summary.items.total, 4, "All fixture item groups are counted in the total");
  assertEqual(statTotals.summary.items.active, 3, "Only item groups inside their date window are active");
  assertEqual(statTotals.summary.items.counted, 2, "Only active, complete item groups count; expired limited-term groups do not");
  assertEqual(statTotals.summary.monsters.tiers, 1, "Monster tiers count when checked levels reach the tier level");
  assertEqual(statTotals.summary.pets.tiers, 2, "Pet tiers count for checked collectible pets only");
  assertEqual(statTotals.summary.monsters.levelsChecked, 2, "Monster checked levels use the normal level keys");
  assertEqual(statTotals.summary.pets.checked, 3, "Event pets are not counted as collectible pets");
  let statAttack = statTotals.stats.find((r) => r.ability_type === 21);
  assertEqual(statAttack && statAttack.value, 21, "Attack adds hero, item, monster and pet bonuses by ability type");
  assertEqual(statAttack && statAttack.count, 4, "Attack reports how many rewards add to it");
  assertEqual(statAttack && statAttack.display_text, "Attack +21", "Attack total is readable");
  const statCooldown = statTotals.stats.find((r) => r.ability_type === 61);
  assertEqual(statCooldown && statCooldown.value, 4, "The expired item group does not add its Cooldown bonus");
  assertEqual(statCooldown && statCooldown.display_text, "Cooldown -4", "Cooldown keeps the native minus sign");
  assertEqual((statTotals.stats.find((r) => r.ability_type === 1) || {}).value, 10, "Only the completed item group adds flat Max HP");
  assertEqual(statTotals.stats.find((r) => r.ability_type === 2), undefined, "A locked percent Max HP tier does not add a stat");

  // Entered hero growth totals unlock tiers across Level, Skill Level and Costume.
  run(`collectionHeroGrow.set("10:0", 30); collectionHeroGrow.set("10:1", 40); collectionHeroGrow.set("10:2", 2);`);
  statTotals = run(`collectionStatTotals("2026-12-28")`);
  assertEqual(statTotals.summary.heroes.tiers, 4, "Saved combined totals unlock Level, Skill Level and Costume tiers for a complete group");
  assertEqual(statTotals.summary.bonusCount, 10, "Hero growth tiers add their bonuses once");
  statAttack = statTotals.stats.find((r) => r.ability_type === 21);
  assertEqual(statAttack && statAttack.value, 285, "Hero Level, Skill Level and Costume bonuses add to Attack");
  run(`collectionHeroGrow.clear(); collectionHeroGrow.set("h:101:0", 20); collectionHeroGrow.set("h:102:0", 10);`);
  statTotals = run(`collectionStatTotals("2026-12-28")`);
  assertEqual(statTotals.summary.heroes.tiers, 2, "Per-hero Level values add up to unlock higher tiers");
  assertEqual((statTotals.stats.find((r) => r.ability_type === 21) || {}).value, 120, "Per-hero Level values add their unlocked tier bonuses");
  run(`collectionHeroGrow.clear();`);

  // Partial hero groups stay locked even with saved combined totals.
  run(`collectionOwned.delete("h:10:102");`);
  statTotals = run(`collectionStatTotals("2026-12-28")`);
  assertEqual(statTotals.summary.heroes.tiers, 0, "A partial hero group adds no Level tier");
  assertEqual((statTotals.stats.find((r) => r.ability_type === 21) || {}).value, 16, "Removing the hero bonus lowers Attack by 5");
  run(`collectionHeroGrow.set("10:0", 30);`);
  statTotals = run(`collectionStatTotals("2026-12-28")`);
  assertEqual(statTotals.summary.heroes.tiers, 0, "A partial hero group stays locked even with a saved combined total");
  assertEqual((statTotals.stats.find((r) => r.ability_type === 21) || {}).value, 16, "A locked hero group adds no growth bonuses");
  run(`collectionHeroGrow.clear(); collectionOwned.add("h:10:102"); collectionOwned.add("m:1:1:3");`);
  statTotals = run(`collectionStatTotals("2026-12-28")`);
  assertEqual(statTotals.summary.monsters.tiers, 2, "The next monster tier unlocks at three checked levels");
  const statMaxHpPct = statTotals.stats.find((r) => r.ability_type === 2);
  assertEqual(statMaxHpPct && statMaxHpPct.value, 4, "Percent Max HP unlocks from the monster tier");
  assertEqual(statMaxHpPct && statMaxHpPct.display_text, "Max HP +4%", "Percent totals show the percent sign");
  assertEqual(statMaxHpPct && statMaxHpPct.percent, true, "Percent totals stay marked as percent");
  assertEqual((statTotals.stats.find((r) => r.ability_type === 1) || {}).value, 10, "Flat and percent Max HP do not merge");
  assertEqual((statTotals.stats.find((r) => r.ability_type === 77) || {}).value, 2, "The event pet does not unlock the next pet tier");

  // The modal renders the summed fixture values and rules.
  run(`openCollectionStatTotal("2026-12-28");`);
  statModalText = plain(capturedModal.html);
  assert(statModalText.includes("Attack +21") && statModalText.includes("Cooldown -4") && statModalText.includes("Max HP +10") && statModalText.includes("Max HP +4%"), "My Stat Total modal shows the summed bonuses");
  assert(statModalText.includes("8 bonuses counted across 5 stats."), "My Stat Total modal shows the counted bonus total");
  assert(statModalText.includes("Groups counted: 2 of 3 active") && statModalText.includes("Checked groups whose date window includes 2026-12-28."), "My Stat Total modal shows the active item count and date window");

  // A limited-term item group stops counting after its end date.
  const statTotalsLater = run(`collectionStatTotals("2027-01-08")`);
  assertEqual(statTotalsLater.summary.items.counted, 1, "A dated item group stops counting after its end date");
  assertEqual(statTotalsLater.summary.items.active, 2, "Only permanent item groups stay active after the end date");
  assertEqual(statTotalsLater.summary.bonusCount, 7, "The expired item group removes its bonus after the end date");
  assertEqual((statTotalsLater.stats.find((r) => r.ability_type === 61) || {}).value, undefined, "Cooldown is gone after the item group expires");
  assertEqual((statTotalsLater.stats.find((r) => r.ability_type === 2) || {}).value, 4, "Other families still count after the item group expires");

  // Real collection_data.json: an active completed item group feeds the total; an expired one does not.
  run(`DB.collections = __coll; collectionOwned.clear();`);
  statTotals = run(`collectionStatTotals("2026-12-28")`);
  assertEqual(statTotals.summary.items.active, coll.items.summary.active_groups, "Real active item group count matches the dated snapshot on 2026-12-28");
  const realItemGroup = coll.items.groups.find((g) => g.active && (g.bonuses || []).length && (g.rows || []).length);
  sandbox.__realItemKeys = realItemGroup.rows.map((r) => `i:${realItemGroup.collection_index}:${r.row_key}`);
  run(`__realItemKeys.forEach((k) => collectionOwned.add(k));`);
  statTotals = run(`collectionStatTotals("2026-12-28")`);
  assertEqual(statTotals.summary.items.counted, 1, "Real item group completion feeds My Stat Total");
  const realBonus = realItemGroup.bonuses[0];
  const realExpected = realItemGroup.bonuses
    .filter((b) => Number(b.ability_type) === Number(realBonus.ability_type))
    .reduce((n, b) => n + Number(b.value), 0);
  const realStat = statTotals.stats.find((r) => r.ability_type === Number(realBonus.ability_type));
  assertEqual(realStat && realStat.value, realExpected, "Real collection bonus value appears in My Stat Total");
  const realExpiredGroup = coll.items.groups.find((g) => !g.active && (g.bonuses || []).length && (g.rows || []).length);
  sandbox.__realExpiredKeys = realExpiredGroup.rows.map((r) => `i:${realExpiredGroup.collection_index}:${r.row_key}`);
  const statBeforeExpired = JSON.stringify(statTotals.stats);
  run(`__realExpiredKeys.forEach((k) => collectionOwned.add(k));`);
  const statTotalsExpired = run(`collectionStatTotals("2026-12-28")`);
  assertEqual(statTotalsExpired.summary.items.counted, 1, "A fully checked expired real item group is not counted");
  assertEqual(JSON.stringify(statTotalsExpired.stats), statBeforeExpired, "A fully checked expired real item group adds no stat");
  run(`collectionOwned.clear();`);

  // Two ability types with the same label stay separate and show their codes.
  sandbox.__dupFixture = {
    heroes: { groups: [] },
    items: { groups: [{
      collection_index: 1, row_count: 1, rows: [{ row_key: 1 }], active: true, date_start: "", date_end: "",
      bonuses: [
        { ability_type: 29, ability: "IDEF_IN", label: "Defense Negation", value: 4, percent: false },
        { ability_type: 85, ability: "IDEF_DEF_IN", label: "Defense Negation", value: 2, percent: false },
      ],
    }] },
    monsters: { groups: [] },
    pets: { pets: [], tiers: [] },
  };
  run(`DB.collections = __dupFixture; collectionOwned.clear(); collectionOwned.add("i:1:1");`);
  const statTotalsDup = run(`collectionStatTotals("2026-12-28")`);
  assertEqual(statTotalsDup.stats.length, 2, "Same-label ability types stay separate in the totals");
  assert(statTotalsDup.stats.every((r) => r.duplicate_label), "Same-label ability types are flagged for the ability code");
  run(`openCollectionStatTotal("2026-12-28");`);
  const statDupText = plain(capturedModal.html);
  assert(statDupText.includes("Defense Negation +4") && statDupText.includes("Defense Negation +2"), "Both same-label stat tiles render separately");
  assert(statDupText.includes("IDEF_IN") && statDupText.includes("IDEF_DEF_IN"), "Same-label stat tiles show their ability codes");
  run(`DB.collections = __coll; collectionOwned.clear();`);

  // Older collection tools still respond through the same click delegate.
  run(`collectionBookmarks.clear(); collectionHideCompleted = false; collectionBookmarksOnly = false; itemCollectionCraftable = false; itemCollectionStatus = "active"; itemCollectionTab = "attack"; petGradeFilter = "all"; filters.search = "";`);
  clickAct("coll-hide-completed");
  assertEqual(run(`collectionHideCompleted`), true, "Hide completed still toggles through the click delegate");
  run(`collectionHideCompleted = false;`);
  clickAct("coll-bookmarks-only");
  assertEqual(run(`collectionBookmarksOnly`), true, "Bookmarked-only still toggles through the click delegate");
  run(`collectionBookmarksOnly = false;`);
  clickAct("coll-item-craftable");
  assertEqual(run(`itemCollectionCraftable`), true, "Craftable-only still toggles through the click delegate");
  run(`itemCollectionCraftable = false;`);
  clickAct("coll-item-status", { "data-status": "expired" });
  assertEqual(run(`itemCollectionStatus`), "expired", "Item Active/Expired switch still works");
  run(`itemCollectionStatus = "active";`);
  clickAct("coll-item-tab", { "data-tab": "defense" });
  assertEqual(run(`itemCollectionTab`), "defense", "Item category tabs still work");
  run(`itemCollectionTab = "attack";`);
  clickAct("coll-pet-grade", { "data-grade": "5" });
  assertEqual(run(`petGradeFilter`), "5", "Pet grade filters still work");
  run(`petGradeFilter = "all";`);
  sandbox.__resetCalls = 0;
  sandbox.__origResetProgress = run(`resetCollectionProgress`);
  run(`resetCollectionProgress = function () { __resetCalls += 1; };`);
  clickAct("coll-reset-progress");
  assertEqual(sandbox.__resetCalls, 1, "Reset progress stays wired through the click delegate");
  run(`resetCollectionProgress = __origResetProgress;`);
  run(`currentSection = "characters"; characterSubView = "collection"; heroCollectionTab = "hero"; filters.search = ""; collectionOwned.clear(); collectionBookmarks.clear();`);
  assertEqual(run(`collectionSearchPlaceholder()`), "Search hero groups, heroes or bonuses...", "Hero collection search placeholder is unchanged");

  console.log(`\nCollection Book UI tests: ${passed} passed, ${failed} failed`);
  if (failed) process.exit(1);
})();
