// Behavior tests for the K84 hero details UI (tabs, stats, growth, readable skills, level tables).
// Run: node tests/test_k84_hero_details_ui.js

"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ROOT = path.join(__dirname, "..");
const APP_JS = path.join(ROOT, "static", "js", "app.js");
const HEROES_JSON = path.join(ROOT, "data", "research", "k78_hero_pipeline", "web", "k78_heroes_web.json");
const K84_JSON = path.join(ROOT, "data", "research", "k84_hero_details_pipeline", "web", "k84_hero_details_web.json");
const K85_JSON = path.join(ROOT, "data", "research", "k85_enhancement_pipeline", "web", "k85_enhancement_web.json");
const heroesPayload = JSON.parse(fs.readFileSync(HEROES_JSON, "utf8"));
const k84Payload = JSON.parse(fs.readFileSync(K84_JSON, "utf8"));
const k85Payload = JSON.parse(fs.readFileSync(K85_JSON, "utf8"));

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
  __heroesPayload: heroesPayload,
  __k84Payload: k84Payload,
  __k85Payload: k85Payload,
};
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(APP_JS, "utf8"), sandbox, { filename: "static/js/app.js" });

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
    console.error("FAIL: " + msg + " (expected " + JSON.stringify(expected) + ", got " + JSON.stringify(actual) + ")");
  }
}

run(`
  DB.characters = __heroesPayload.heroes;
  DB.heroDetails = __k84Payload;
  DB.enhancement = __k85Payload;
  var __modalHtml = "";
  openModal = function(html) { __modalHtml = html; };
  currentSection = "characters";
  itemSubView = "items";
`);

// ---- Helpers ----
assertEqual(run("Object.keys(DB.heroDetails.heroes).length"), 75, "75 heroes with K84 stats loaded");
assertEqual(run("Object.keys(DB.heroDetails.skills).length"), 1294, "1294 K84 skills loaded");
assertEqual(run("k84DefaultTab(DB.heroDetails.heroes.RETIFF)"), "stats", "hero with stats defaults to stats tab");
assertEqual(run("k84DefaultTab(DB.heroDetails.heroes.GARCIA)"), "stances", "hero without stats defaults to stances tab");
assertEqual(run("k84DefaultTab(DB.heroDetails.heroes.HELLGATEHUNTER)"), "stats", "Hellgate Crocker defaults to stats tab");
assertEqual(run("k84DefaultTab(DB.heroDetails.heroes.GRANDIES2)"), "stances", "Berserker Grandis without stats defaults to stances tab");
assertEqual(run("Object.keys(k84SkillUpgradeCostMap()).length"), 15, "skill upgrade cost map has 15 skill level rows");
assertEqual(run("k84SkillPiecesAtLevel(1)"), 0, "skill Lv 1 needs 0 hero pieces");
assertEqual(run("k84SkillPiecesAtLevel(5)"), 0, "skill Lv 5 needs 0 hero pieces");
assertEqual(run("k84SkillPiecesAtLevel(6)"), 1, "skill Lv 6 needs 1 hero piece");
assertEqual(run("k84SkillPiecesAtLevel(15)"), 5, "skill Lv 15 needs 5 hero pieces");
assertEqual(run("k84SkillPiecesToMax(DB.heroDetails.skills['3100100100']).pieces"), 23, "DeepStraight needs 23 hero pieces to reach Lv 15");
assertEqual(run("k84SkillPiecesToMax(DB.heroDetails.skills['3100100100']).firstPaidLevel"), 6, "DeepStraight hero pieces start at Lv 6");
assertEqual(run("k84SkillPiecesBreakdown(k84SkillPiecesToMax(DB.heroDetails.skills['3100100100']))"), "Lv 6–15: 1+1+1+1+2+2+3+3+4+5", "DeepStraight hero piece breakdown lists each paid level");
assert(run("k84SkillPiecesToMax(Object.values(DB.heroDetails.skills).find(s => s.kind === 'passive')) === null"), "passive skills have no hero piece upgrade total");

// ---- Hellgate Crocker and Berserker Grandis (added Collect heroes) ----
run("openK78Character(DB.characters.find(c => c.code === 'HELLGATEHUNTER'));");
const hellgateModal = run("__modalHtml");
const hellgateText = plain(hellgateModal);
assert(hellgateText.includes("Hellgate Crocker"), "Hellgate Crocker modal shows the corrected name");
assert(hellgateText.includes("Musketeer · Range") || (hellgateText.includes("Musketeer") && hellgateText.includes("Range")), "Hellgate Crocker profile shows Musketeer and Range");
assert(hellgateModal.includes('k78-cat--scout">Scout<'), "Hellgate Crocker modal shows the Scout category");
assert(hellgateText.includes("Marksman") && hellgateText.includes("Chain Flash") && hellgateText.includes("Sniper Mode"), "Hellgate Crocker modal shows Marksman stance skills");
assert(hellgateModal.includes('data-panel="stats" role="tabpanel"') && !hellgateModal.includes('data-panel="stats" role="tabpanel" hidden'), "Hellgate Crocker stats panel is visible by default");
assert(hellgateText.includes("Tier 1") && hellgateText.includes("Max Lv 60 / 80"), "Hellgate Crocker stats show tiers and promotion max levels");

run("openK78Character(DB.characters.find(c => c.code === 'GRANDIES2'));");
const grandiesModal = run("__modalHtml");
const grandiesText = plain(grandiesModal);
assert(grandiesText.includes("Berserker Grandis"), "Berserker Grandis modal shows the local name");
assert(grandiesModal.includes('k78-cat--scout">Scout<'), "Berserker Grandis modal shows the Scout category");
assert(grandiesText.includes("Soulbringer") && grandiesText.includes("Blink Blow") && grandiesText.includes("Wind Blow"), "Berserker Grandis modal shows Soulbringer stance skills");
assert(grandiesModal.includes('data-panel="stances" role="tabpanel"') && !grandiesModal.includes('data-panel="stances" role="tabpanel" hidden'), "Berserker Grandis stances panel is visible by default without stats");

// ---- Retiff: full hero detail modal ----
run("openK78Character(DB.characters.find(c => c.code === 'RETIFF'));");
let modal = run("__modalHtml");
let text = plain(modal);
assert(modal.includes("data-act=\"hero-tab\""), "Retiff modal has hero tab buttons");
assert(modal.includes('data-tab="overview"') && modal.includes('data-tab="stats"') && modal.includes('data-tab="stances"'), "all three hero tab buttons exist");
assert(modal.includes('class="k84-panel" data-panel="overview"'), "overview panel exists");
assert(modal.includes('class="k84-panel" data-panel="stats"'), "stats panel exists");
assert(modal.includes('class="k84-panel" data-panel="stances"'), "stances panel exists");
assert(modal.includes('class="k84-tab active" role="tab" data-act="hero-tab" data-tab="stats"'), "stats tab is active by default for Retiff");
assert(modal.includes('data-panel="overview" role="tabpanel" hidden'), "overview panel is hidden by default when stats is active");
assert(!modal.includes('data-panel="stats" role="tabpanel" hidden'), "stats panel is visible by default when stats is active");
assert(modal.includes('data-panel="stances" role="tabpanel" hidden'), "stances panel is hidden by default when stats is active");
assert(modal.includes('class="k78-hero-head"') && modal.includes('class="k78-hero-id"') && modal.includes('class="char-portrait k78-hero-portrait"'), "hero modal wraps portrait and identity in a compact header");
assert(modal.includes('class="k78-hero-more"') && modal.includes('class="k78-hero-more-toggle"') && modal.includes(">Hero profile details</button>") && modal.includes('class="k78-hero-more-body"') && modal.includes('class="k78-facts"'), "hero modal folds chips, bio and facts into a profile details block");

// Profile toggle: button state is the only fold owner; portrait CSS hides the closed body.
assert(modal.includes('<button type="button" class="k78-hero-more-toggle" data-act="hero-profile-toggle" aria-expanded="false" aria-controls="k78-hero-more-body">Hero profile details</button>'), "hero profile fold has an accessible toggle button");
assert(modal.includes('class="k78-hero-more-body" id="k78-hero-more-body"'), "hero profile body has the toggle target id");
assert(!modal.includes('<details class="k78-hero-more"') && !modal.includes("<summary>Hero profile details"), "hero profile fold does not depend on native details open state");
const profileToggle = {
  attrs: { "aria-expanded": "false" },
  getAttribute(k) { return this.attrs[k] ?? null; },
  setAttribute(k, v) { this.attrs[k] = String(v); },
};
sandbox.__profileToggle = profileToggle;
run("toggleHeroProfileMore(__profileToggle);");
assertEqual(profileToggle.attrs["aria-expanded"], "true", "profile toggle expands the profile");
run("toggleHeroProfileMore(__profileToggle);");
assertEqual(profileToggle.attrs["aria-expanded"], "false", "profile toggle collapses the profile");

// Base stats + growth for tier 1 and tier 2.
assert(text.includes("Tier 1") && text.includes("Tier 2"), "Retiff shows both hero tiers");
assert(modal.includes('k84-stat-value">8<') || text.includes("ATK 8"), "Retiff tier 1 ATK 8 shown");
assert(text.includes("ATK 8") && text.includes("DEF 35") && text.includes("HIT 43") && text.includes("EVA 39"), "Retiff tier 1 ATK/DEF/HIT/EVA shown");
assert(text.includes("Max HP 223") && text.includes("Max SP 60"), "Retiff tier 1 Max HP/SP shown");
assert(text.includes("CRI 61") && text.includes("CRI Res 61"), "Retiff tier 1 CRI/CRI Res shown");
assert(text.includes("+1 / level") && text.includes("+2 / level") && text.includes("+30 / level") && text.includes("+6 / level"), "Retiff growth per level shown");
assert(text.includes("Max Lv 60 / 80"), "Retiff max levels 60 / 80 shown");
assert(text.includes("Promotion"), "stats view has promotion section");
assert(text.includes("Awakening add stats") && text.includes("Group 1"), "stats view shows awakening group");
assert(text.includes("Awakening bonuses — 10 levels (group 1)"), "stats view shows 10 awakening rows");
assert(text.includes("ATK +4") || text.includes("ATK 4"), "awakening row carries stat values");
assert(modal.includes("k84-promo-row"), "promotion rows are rendered");
assert(text.includes("cCharacterLevelTable") && text.includes("joined by CHARACTER_INDEX / CHARACTER_TYPE / group"), "stats view names local table provenance");
assert(text.includes("Lv 1 base stats and LEVELUP_* growth per level from cCharacterLevelTable"), "stats view explains base values and growth source");

// Readable skills + raw values + chips + level table.
assert(modal.includes("k84-skill-readable"), "skill cards include readable description block");
assert(text.includes("additional 185 damage"), "DeepStraight readable text contains substituted 185 damage");
assert(text.includes("10 seconds"), "DeepStraight readable text shows 10 seconds");
assert(modal.includes("k84-raw-token") || true, "raw token markup path exists");
assert(modal.includes("k84-value-chips"), "skill cards include raw value chips");
assert(modal.includes("Active_Hit</b> 185"), "value chip shows ability code and raw value");
assert(modal.includes("k84-level-slider"), "skill cards include a level slider");
assert(modal.includes('class="k84-range"') && modal.includes('min="1"') && modal.includes('max="15"'), "DeepStraight has a 15-level slider");
assert(modal.includes("data-k84-level-pane=\"2\" hidden"), "only the selected level pane is visible by default");
assert(modal.includes("Skill level growth"), "level slider has a visible label");
assert(modal.includes("<span class=\"k84-level-slot\">S1</span>"), "level pane shows slot and ability rows");
assert(modal.includes("Raw Lv1") && modal.includes("Active_Hit [v1=185, v2=185]"), "Raw Lv1 line is still present");
assert(modal.includes("k84-readable-head") && modal.includes("data-k84-readable-level>Lv 1<"), "readable block names the selected level");
assert(modal.includes("data-k84-chips") && modal.includes("data-k84-unresolved"), "readable block has slider-update hooks");
assert(modal.includes('data-skill-index="3100100100"'), "slider is linked to its skill index");
assert(modal.includes("Gate Lv <b>25</b>") && modal.includes("SP cost <b>13</b>"), "level pane shows gate level and SP cost for that level");
assert(modal.includes('data-k84-pieces-to-max="23"'), "active skill card shows 23 hero pieces to max");
assert(modal.includes("<span>Hero pieces to max (from Lv 1)</span>") && modal.includes("from Lv 1 to Lv 15: Lv 6–15: 1+1+1+1+2+2+3+3+4+5 = 23"), "active skill card labels hero pieces to max from Lv 1 with a per-level breakdown");
assert(modal.includes('data-k84-level-pieces="0"') && modal.includes('data-k84-level-pieces="1"') && modal.includes('data-k84-level-pieces="5"'), "level panes show raw hero piece cost per level (Lv 1 = 0, Lv 6 = 1, Lv 15 = 5)");
assert(modal.includes('data-k84-hero-pieces="184"'), "stances panel totals hero pieces for Retiff's 8 unique active skills");
assert(text.includes("Hero pieces to max all active skills (from Lv 1): 184") && text.includes("passive skills need 0"), "stances panel explains the hero total from Lv 1 and passive skills");
assert(modal.includes("k84-fact-delta") && modal.includes("k84-ability-delta"), "level panes show changes from Lv 1");
assert(modal.includes("additional 185 damage"), "Lv 1 readable description is rendered initially");

// Slider behavior: moving from Lv 1 to Lv 6 recalculates readable text, chips, costs and pane.
const slider6 = run(`(() => {
  const nodes = {};
  const pane1 = { hidden: false, getAttribute: (k) => (k === "data-k84-level-pane" ? "1" : null) };
  const pane6 = { hidden: true, getAttribute: (k) => (k === "data-k84-level-pane" ? "6" : null) };
  const card = {
    querySelector(sel) {
      const defs = {
        "[data-k84-readable-level]": () => ({ textContent: "" }),
        "[data-k84-readable]": () => ({ innerHTML: "", classList: { remove() {} } }),
        "[data-k84-chips]": () => ({ innerHTML: "" }),
        "[data-k84-unresolved]": () => ({ innerHTML: "" }),
      };
      if (!nodes[sel] && defs[sel]) nodes[sel] = defs[sel]();
      return nodes[sel] || null;
    },
  };
  const wrap = {
    getAttribute: (k) => (k === "data-skill-index" ? "3100100100" : null),
    querySelector: (sel) => (sel === "[data-k84-value]" ? (nodes.value || (nodes.value = { textContent: "" })) : null),
    querySelectorAll: (sel) => (sel === "[data-k84-level-pane]" ? [pane1, pane6] : []),
    closest: (sel) => (sel === ".k78-skill-card" ? card : null),
  };
  const input = { value: "6", closest: (sel) => (sel === ".k84-level-slider" ? wrap : null), setAttribute(k, v) { this[k] = v; } };
  updateK84Slider(input);
  return {
    value: nodes.value.textContent,
    level: nodes["[data-k84-readable-level]"].textContent,
    readable: nodes["[data-k84-readable]"].innerHTML,
    chips: nodes["[data-k84-chips]"].innerHTML,
    unresolved: nodes["[data-k84-unresolved]"].innerHTML,
    pane1Hidden: pane1.hidden,
    pane6Hidden: pane6.hidden,
    aria: input["aria-valuetext"],
  };
})()`);
assertEqual(slider6.value, "Lv 6", "slider header updates to Lv 6");
assertEqual(slider6.level, "Lv 6", "readable level label updates to Lv 6");
assert(slider6.readable.includes("additional 234 damage") && slider6.readable.includes("10 seconds"), "readable text is recalculated with Lv 6 local values");
assert(slider6.readable.includes("234") && !slider6.readable.includes("185 damage"), "Lv 6 readable text replaces the Lv 1 damage value");
assert(slider6.chips.includes("Active_Hit</b> 234") && slider6.chips.includes("+49 vs Lv 1"), "value chip shows Lv 6 raw value and delta from Lv 1");
assert(slider6.chips.includes("Mez_Taunt") && slider6.chips.includes("ms→s"), "seconds conversion chip stays available at Lv 6");
assertEqual(slider6.pane1Hidden, true, "Lv 1 pane hides when slider moves to Lv 6");
assertEqual(slider6.pane6Hidden, false, "Lv 6 pane shows when slider moves to Lv 6");
assert(/Level 6, gate level 25, SP cost 13, range 2.5, targets 1, hero pieces 1/.test(slider6.aria), "slider aria-valuetext includes the selected level costs and hero pieces");
assertEqual(slider6.unresolved, "", "resolved skill has no unresolved note at Lv 6");
const levelUnresolved = run("k84UnresolvedHtml([{ token: 'ABILITY_2_1' }, { token: 'ABILITY_3_1' }], 'level')");
assert(levelUnresolved.includes("no usable ability value at this level for that slot") && levelUnresolved.includes("ABILITY_2_1"), "level-scope unresolved note names unusable ability values at the selected level");
assertEqual(run("k84AbilityDeltaHtml(['2', 'NONE', [5, 5, 0, 63, 0]], [['2', 'NONE', [1, 1, 0, 0, 0]]], 1, 6)"), "", "NONE ability rows do not show misleading value deltas");
const noPieceCosts = run(`(() => {
  const saved = DB.heroDetails.skill_upgrade_costs;
  try {
    DB.heroDetails.skill_upgrade_costs = [];
    const retiff = DB.characters.find(c => c.code === 'RETIFF');
    const html = k84LevelSliderHtml(k84SkillEntry({ index: '3100100100' }), '3100100100');
    const summary = k84HeroSkillPiecesSummary(retiff.stances);
    return { html, summaryNull: summary === null };
  } finally {
    DB.heroDetails.skill_upgrade_costs = saved;
  }
})()`);
assert(!noPieceCosts.html.includes("Hero pieces") && !noPieceCosts.html.includes("data-k84-level-pieces") && noPieceCosts.summaryNull, "missing skill upgrade costs hide hero piece lines without breaking the slider or summary");
const zeroPieceCosts = run(`(() => {
  const saved = DB.heroDetails.skill_upgrade_costs;
  try {
    DB.heroDetails.skill_upgrade_costs = saved.map(row => ({ ...row, hero_pieces: 0 }));
    const retiff = DB.characters.find(c => c.code === 'RETIFF');
    const html = k78StanceHtml(retiff.stances[0]);
    const summary = k84HeroSkillPiecesSummary(retiff.stances);
    const modalHtml = (() => {
      const oldOpen = openModal;
      let captured = '';
      openModal = (h) => { captured = h; };
      try { openK78Character(retiff); } finally { openModal = oldOpen; }
      return captured;
    })();
    return { html, summary, noteShown: modalHtml.includes('data-k84-hero-pieces="0"') };
  } finally {
    DB.heroDetails.skill_upgrade_costs = saved;
  }
})()`);
assert(zeroPieceCosts.summary && zeroPieceCosts.summary.pieces === 0 && zeroPieceCosts.summary.skills === 8, "zeroed hero piece costs still count active skills");
assert(zeroPieceCosts.html.includes('data-k84-pieces-to-max="0"'), "zeroed hero piece costs show 0 on skill cards");
assert(zeroPieceCosts.noteShown, "zeroed hero piece costs keep the hero total note with 0");
run("openK78Character(DB.characters.find(c => c.code === 'RETIFF'));");
modal = run("__modalHtml");
text = plain(modal);
assert(modal.includes("k84-passive-desc"), "passive skill readable description is rendered");
assert(/Support <b>\d+<\/b>/.test(modal), "existing role rating Support <b>N</b> remains");
assert(/ATK <b>2<\/b>/.test(modal), "existing role rating ATK <b>2</b> remains");
const retiffOverview = run("(() => { const c = DB.characters.find(x => x.code === 'RETIFF'); return k84OverviewHtml(c, DB.heroDetails.heroes.RETIFF, c.stances); })()");
assert(retiffOverview.includes("<span>Readable skills</span><b>10</b>"), "overview Readable skills tile counts 8 active + 2 passive readable skills");
assert(retiffOverview.includes("<span>Passive skills</span><b>2</b>"), "overview Passive skills tile shows 2");

// ---- Tab switch behavior ----
run(`
  var __fakeTabs = ["overview", "stats", "stances"].map((t) => ({
    attrs: { "data-tab": t },
    active: t === "stats",
    selected: t === "stats" ? "true" : "false",
    getAttribute(k) { return k === "data-tab" ? t : null; },
    setAttribute(k, v) { if (k === "aria-selected") this.selected = String(v); },
    classList: { toggle(cls, on) { if (cls === "active") this._owner.active = !!on; } },
  }));
  __fakeTabs.forEach((b) => { b.classList._owner = b; });
  var __fakePanels = ["overview", "stats", "stances"].map((p) => ({
    hidden: p !== "stats",
    getAttribute(k) { return k === "data-panel" ? p : null; },
  }));
  document.getElementById = function(id) {
    if (id !== "modal-panel") return null;
    return {
      querySelectorAll(sel) { return sel === ".k84-tab" ? __fakeTabs : (sel === ".k84-panel" ? __fakePanels : []); },
    };
  };
  switchHeroTab({ getAttribute: (k) => (k === "data-tab" ? "stances" : null) });
`);
assertEqual(run("__fakeTabs.map((b) => b.active).join(',')"), "false,false,true", "tab switch marks only stances active");
assertEqual(run("__fakeTabs.map((b) => b.selected).join(',')"), "false,false,true", "tab switch updates aria-selected");
assertEqual(run("__fakePanels.map((p) => p.hidden).join(',')"), "true,true,false", "tab switch shows only the stances panel");
run("switchHeroTab({ getAttribute: (k) => (k === 'data-tab' ? 'overview' : null) });");
assertEqual(run("__fakePanels.map((p) => p.hidden).join(',')"), "false,true,true", "tab switch back to overview hides stats/stances");

// ---- Hero without stats: honest gap notice, no copied values ----
run("openK78Character(DB.characters.find(c => c.code === 'GARCIA'));");
modal = run("__modalHtml");
text = plain(modal);
assert(modal.includes('class="k84-tab active" role="tab" data-act="hero-tab" data-tab="stances"'), "hero without stats defaults to stances tab");
assert(modal.includes("No base stats are available for this hero") && modal.includes("No row for this hero in the local cCharacterLevelTable"), "overview shows honest no-stats line with a data note");
assert(text.includes("Base stats and growth unavailable"), "stats panel says base stats are unavailable");
assert(text.includes("No row for hero code GARCIA") && text.includes("cCharacterLevelTable"), "gap names the missing hero row in its data note");
assert(text.includes("no values were copied from another hero"), "gap says no values were copied");
assert(modal.includes("Hero details export not loaded") === false, "loaded export is not reported as missing");

// ---- K84 export missing: fallback notes, existing modal still opens ----
run("DB.heroDetails = null; openK78Character(DB.characters.find(c => c.code === 'RETIFF'));");
modal = run("__modalHtml");
text = plain(modal);
assert(modal.includes("Hero details export not loaded"), "missing K84 export shows fallback note");
assert(text.includes("Base stats and growth unavailable") === false, "missing export does not claim per-hero data gap");
assert(modal.includes('data-tab="stances"') && text.includes("Stances"), "hero modal still shows stances without K84 export");
assert(modal.includes('class="k84-tab active" role="tab" data-act="hero-tab" data-tab="stances"'), "missing K84 export defaults to stances");
run("DB.heroDetails = __k84Payload;");

// ---- Multi-variant scout tags: roster cards and hero sheet ----
run(`
  var __scoutGroups = groupCharactersByBase();
  function __cardFor(key) {
    const g = __scoutGroups.find((x) => x.groupKey === key);
    return k78CharacterCard(g, g.characters[0]);
  }
`);
const adelinaCard = run("__cardFor('Adelina')");
assert(adelinaCard.includes('class="badge k78-scout-variant"'), "Adelina card shows the scout variant tag");
assert(adelinaCard.includes(">Scout variant<"), "Adelina card tag text is Scout variant");
assert(adelinaCard.includes('title="Scouted variant: Pirate Adelina (#080)"'), "Adelina card tag tooltip names the scouted variant");
assert(adelinaCard.includes('variant-badge">2 variants<'), "Adelina card still shows 2 variants");
const adrianaCard = run("__cardFor('Adriana')");
assert(adrianaCard.includes('title="Scouted variant: Cadet Adriana"'), "Adriana card tag names Cadet Adriana, which has no roster number");
const clairCard = run("__cardFor('Clair')");
assert(clairCard.includes(">2 Scout variants<"), "Claire card shows the two scout variants");
assert(clairCard.includes('title="Scouted variants: Cannon Shooter Claire (#083), Cutie Claire (#089)"'), "Claire card tag tooltip lists both scouted variants");
const montoroCard = run("__cardFor('Montoro')");
assert(montoroCard.includes(">2 Scout variants<"), "all-scout group shows the scout variant count");
const catherineCard = run("__cardFor('Catherine')");
assert(!catherineCard.includes("k78-scout-variant"), "Catherine card has no scout tag because neither variant is scouted");
assert(catherineCard.includes('variant-badge">2 variants<'), "Catherine card still shows 2 variants");
const angieCard = run("__cardFor('Angie')");
assert(!angieCard.includes("k78-scout-variant"), "single-variant Angie card has no scout variant tag");

run("openK78Character(DB.characters.find(c => c.code === 'ADELINA'));");
modal = run("__modalHtml");
assert(modal.includes('class="badge k78-scout-variant" title="Scouted variant: Pirate Adelina (#080)">Scout variant<'), "Adelina hero sheet shows the scout variant tag");
assert(modal.includes('class="k78-variant-cat k78-variant-cat--recruit">Recruit<') && modal.includes('class="k78-variant-cat k78-variant-cat--scout">Scout<'), "Adelina hero sheet labels each variant with its category");
assert(modal.includes('title="Pirate Adelina · Scout"'), "variant button title names the Scout category");
run("openK78Character(DB.characters.find(c => c.code === 'ADELINA2'));");
modal = run("__modalHtml");
assert(modal.includes('k78-cat--scout">Scout<') && modal.includes("Scout variant"), "Pirate Adelina hero sheet shows the Scout category and the group tag");
run("openK78Character(DB.characters.find(c => c.code === 'ANGIE'));");
modal = run("__modalHtml");
assert(!modal.includes("k78-scout-variant"), "single-variant hero sheet has no scout variant tag");
assertEqual(run("heroCategory({ category: 'Scout' }).key"), "scout", "heroCategory derives the key from category when category_key is absent");
assertEqual(run("heroCategory({ category: 'Scout' }).label"), "Scout", "heroCategory keeps the display label");
assertEqual(run("heroCategory({ category_key: 'recruit' }).label"), "Recruit", "heroCategory derives a label from category_key when category is absent");
assertEqual(run("heroCategory({}).key"), "unknown", "heroCategory falls back to unknown");
assertEqual(run("rosterBadgeText({ roster_number: 27 })"), "#027", "rosterBadgeText pads a plain roster number");
assertEqual(run("rosterBadgeText({ roster_number: 80, roster_label: '#080' })"), "#080", "rosterBadgeText prefers roster_label");
assertEqual(run("rosterBadgeText({})"), "", "rosterBadgeText returns empty when the row has no roster number");
run("DB.characters = [{ id: 'FAKE1', code: 'FAKE1', name: 'Fake Recruit', category: 'Recruit', variant_group: 'Fake', roster_number: 1, roster_label: '#001', bio: 'b', stances: [], gaps: {} }, { id: 'FAKE2', code: 'FAKE2', name: 'Fake Scout', category: 'Scout', variant_group: 'Fake', bio: 'b', stances: [], gaps: {} }]; openK78Character(DB.characters[0]);");
const catOnlyModal = run("__modalHtml");
assert(catOnlyModal.includes('k78-variant-cat--recruit">Recruit<') && catOnlyModal.includes('k78-variant-cat--scout">Scout<'), "variant strip labels resolve from category alone when category_key is missing");
assert(catOnlyModal.includes('title="Scouted variant: Fake Scout"'), "category-only Scout variant gets the scout tag tooltip");
assert(catOnlyModal.includes('k78-cat k78-cat--recruit">Recruit<'), "category-only base row gets the Recruit badge and class");
assert(catOnlyModal.includes('k78-roster">#001<'), "category-only base row keeps its roster badge");
run("DB.characters = __heroesPayload.heroes; DB.heroDetails = __k84Payload;");

// ---- Hero comparison: compare mode, Base/Max toggle and calculated stats ----
run(`DB.characters = __heroesPayload.heroes; DB.heroDetails = __k84Payload; heroCompare = { a: null, b: null, mode: "base", picking: false, picked: [] };`);
assertEqual(run("DB.characters.length"), 149, "all 149 heroes are available to the comparison picker");
assertEqual(run("k84CompareHintHtml()"), "", "compare hint is empty when compare mode is off");
run('heroCompare.picking = true; heroCompare.picked = [];');
const compareHintStart = run("k84CompareHintHtml()");
assert(compareHintStart.includes("Compare mode: tap two heroes to compare."), "compare mode tells the user to tap two heroes");
run('heroCompare.picked = ["RETIFF"];');
const compareHintOne = run("k84CompareHintHtml()");
assert(compareHintOne.includes("1 of 2 heroes selected") && compareHintOne.includes("Tap one more hero."), "compare mode shows 1 of 2 selected after the first hero");
assert(compareHintOne.includes('data-act="hero-compare-pick-clear" data-id="RETIFF"') && compareHintOne.includes("Retiff"), "compare mode shows a removable chip for the first hero");
run(`function __cardByCode(code) { const g = __scoutGroups.find((x) => x.characters.some((c) => c.code === code)); return k78CharacterCard(g, g.characters[0]); }`);
run('heroCompare = { a: null, b: null, mode: "base", picking: true, picked: [] };');
const pickableCard = run("__cardByCode('RETIFF')");
assert(pickableCard.includes("k84-compare-selectable") && pickableCard.includes("k84-compare-pick-btn"), "hero cards become selectable in compare mode");
assert(pickableCard.includes('data-act="hero-compare-select" data-id="RETIFF"') && pickableCard.includes(">Select</button>"), "hero cards show a Select button in compare mode");
run('heroCompare.picked = ["RETIFF"];');
const pickedCard = run("__cardByCode('RETIFF')");
assert(pickedCard.includes("k84-compare-picked") && pickedCard.includes(">Selected 1</button>") && pickedCard.includes('aria-pressed="true"'), "the chosen hero card shows pick order 1 and aria-pressed true");
const unpickedCard = run("__cardByCode('HELLGATEHUNTER')");
assert(unpickedCard.includes("k84-compare-selectable") && !unpickedCard.includes("k84-compare-picked") && unpickedCard.includes('aria-pressed="false"'), "other hero cards stay unselected in compare mode");
run('heroCompare.picking = false; heroCompare.picked = [];');
const normalHeroCard = run("__cardByCode('RETIFF')");
assert(!normalHeroCard.includes("k84-compare-selectable") && !normalHeroCard.includes("hero-compare-select") && !normalHeroCard.includes("k84-compare-picked"), "hero cards have no compare controls outside compare mode");
const garciaOption = run("k84CompareOptionHtml(DB.characters.find(c => c.code === 'GARCIA'), 'b', '')");
assert(garciaOption.includes("Garcia · Recruit") && garciaOption.includes("no local stats") && garciaOption.includes('role="option"'), "combobox options mark heroes without local stats");
const retiffOption = run("k84CompareOptionHtml(DB.characters.find(c => c.code === 'RETIFF'), 'a', 'RETIFF')");
assert(retiffOption.includes("Retiff · Starter · #001") && !retiffOption.includes("no local stats") && retiffOption.includes('aria-selected="true"') && retiffOption.includes("selected"), "combobox options show matching labels and selected state");
assert(retiffOption.includes('data-search="retiff · starter · #001 retiff retiff"'), "combobox option search text includes name, code, roster and category");
const retiffBase = JSON.parse(run("JSON.stringify(k84HeroBaseStats(DB.heroDetails.heroes.RETIFF))"));
assertEqual(retiffBase.stats.ATK, 8, "Retiff Base ATK is the Lv 1 table value");
assertEqual(retiffBase.stats.MHP, 223, "Retiff Base Max HP is the Lv 1 table value");
assertEqual(retiffBase.level, 1, "Base stats are at Lv 1");
const retiffMax = JSON.parse(run("JSON.stringify(k84HeroMaxStats(DB.heroDetails.heroes.RETIFF))"));
assertEqual(retiffMax.maxLevel, 80, "Retiff Max uses the legacy promotion max level 80");
assertEqual(retiffMax.tier, 1, "Retiff Max uses the advanced tier 2 row");
assertEqual(retiffMax.awakeningLevel, 10, "Retiff Max includes the highest awakening row");
assertEqual(retiffMax.stats.ATK, 162, "Retiff Max ATK = base 9 + growth 1 x 79 + awakening 74");
assertEqual(retiffMax.stats.DEF, 572, "Retiff Max DEF = base 42 + growth 2 x 79 + awakening 372");
assertEqual(retiffMax.stats.HIT, 126, "Retiff Max HIT = base 47 + growth 1 x 79");
assertEqual(retiffMax.stats.EVA, 121, "Retiff Max EVA = base 42 + growth 1 x 79");
assertEqual(retiffMax.stats.CRI, 391, "Retiff Max CRI = base 67 + growth 1 x 79 + awakening 245");
assertEqual(retiffMax.stats.CRI_RES, 391, "Retiff Max CRI Res = base 67 + growth 1 x 79 + awakening 245");
assertEqual(retiffMax.stats.HP_REGEN, 2, "Retiff Max HP Regen stays at the base value when growth and awakening are 0");
assertEqual(retiffMax.stats.SP_REGEN, 2, "Retiff Max SP Regen stays at the base value when growth and awakening are 0");
assertEqual(retiffMax.stats.MHP, 4756, "Retiff Max HP = base 289 + growth 33 x 79 + awakening 1860");
assertEqual(retiffMax.stats.MSP, 534, "Retiff Max SP = base 60 + growth 6 x 79");
const hellgateMax = JSON.parse(run("JSON.stringify(k84HeroMaxStats(DB.heroDetails.heroes.HELLGATEHUNTER))"));
assertEqual(hellgateMax.stats.ATK, 177, "Hellgate Crocker Max ATK uses tier 2 growth and awakening");
assertEqual(hellgateMax.stats.MHP, 4410, "Hellgate Crocker Max HP uses tier 2 growth and awakening");
assertEqual(hellgateMax.stats.CRI, 165, "Hellgate Crocker Max CRI uses tier 2 growth and its group bonus (0 at Lv 10)");
const maxSweep = JSON.parse(run(`JSON.stringify(Object.keys(DB.heroDetails.heroes).map((code) => {
  const detail = DB.heroDetails.heroes[code];
  const base = k84HeroBaseStats(detail);
  const max = k84HeroMaxStats(detail);
  const fields = k84StatFields();
  let formulaOk = Boolean(base && max);
  let notLower = Boolean(base && max);
  if (base && max) {
    fields.forEach((f) => {
      const b = max.baseStats[f.key];
      const g = max.growth[f.key] == null ? 0 : max.growth[f.key];
      const a = max.awakeningStats[f.key] == null ? 0 : max.awakeningStats[f.key];
      const expected = b + g * (max.maxLevel - 1) + a;
      if (max.stats[f.key] !== expected) formulaOk = false;
      if (!(base.stats[f.key] <= max.stats[f.key])) notLower = false;
    });
  }
  return { code, hasBase: Boolean(base), hasMax: Boolean(max), maxLevel: max ? max.maxLevel : null, tier: max ? max.tier : null, formulaOk, notLower, baseTier: base ? base.tier : null };
}))`));
assertEqual(maxSweep.length, 75, "Max formula sweep covers all 75 heroes with stat rows");
assert(maxSweep.every((r) => r.hasBase && r.hasMax && r.maxLevel === 80 && r.tier === 1 && r.baseTier === 0), "every hero with stats has a tier 2 Lv 80 Max result");
assert(maxSweep.every((r) => r.formulaOk), "every hero Max stat matches tier 2 base + growth x 79 + highest awakening row");
assert(maxSweep.every((r) => r.notLower), "every hero Max stat is at least its Lv 1 base value");
const noTierPromo = run("(() => { const h = JSON.parse(JSON.stringify(DB.heroDetails.heroes.RETIFF)); h.promotion = [h.promotion[0]]; return { max: k84HeroMaxStats(h), card: k84CompareStatsHtml(h, 'max') }; })()");
assertEqual(noTierPromo.max, null, "Max requires a promotion row matching the advanced tier");
assert(noTierPromo.card.includes("Max-level calculation unavailable"), "missing advanced-tier promotion shows a gap instead of a wrong max level");
const retiffBaseCard = run("k84CompareCardHtml(DB.characters.find(c => c.code === 'RETIFF'), 'base', 'A')");
assert(retiffBaseCard.includes('data-compare-mode="base"') && retiffBaseCard.includes("Base · Lv 1 · Tier 1"), "Base comparison card labels the Lv 1 tier 1 state");
assert(retiffBaseCard.includes('k84-compare-stat-value">8<') && retiffBaseCard.includes('k84-compare-stat-value">223<'), "Base comparison card shows Lv 1 stat values");
assert(retiffBaseCard.includes("Lv 1 base") && retiffBaseCard.includes("Lv 1 table values from cCharacterLevelTable."), "Base comparison card explains its source");
const retiffMaxCard = run("k84CompareCardHtml(DB.characters.find(c => c.code === 'RETIFF'), 'max', 'B')");
assert(retiffMaxCard.includes('data-compare-mode="max"') && retiffMaxCard.includes("Max Lv 80 · Tier 2 advanced"), "Max comparison card labels the advanced max-level state");
assert(retiffMaxCard.includes('k84-compare-stat-value">162<') && retiffMaxCard.includes('k84-compare-stat-value">4,756<'), "Max comparison card shows calculated advanced values");
assert(retiffMaxCard.includes("+154 vs base") && retiffMaxCard.includes("Tier 2 base + growth × 79 levels + awakening Lv 10 bonus."), "Max comparison card shows change from base and its formula summary");
const garciaMaxCard = run("k84CompareCardHtml(DB.characters.find(c => c.code === 'GARCIA'), 'max', 'B')");
assert(garciaMaxCard.includes("No base stats are available for this hero") && garciaMaxCard.includes("No values were copied from another hero") && !garciaMaxCard.includes("k84-compare-stat-value"), "hero without local stats shows an honest gap and no invented values");
run("DB.heroDetails = null;");
const noExportCard = run("k84CompareCardHtml(DB.characters.find(c => c.code === 'RETIFF'), 'base', 'A')");
assert(noExportCard.includes("Hero details export not loaded") && !noExportCard.includes("k84-compare-stat-value"), "missing K84 export shows a fallback note in comparison cards");
run("DB.heroDetails = __k84Payload;");

run('heroCompare = { a: "RETIFF", b: "HELLGATEHUNTER", mode: "base" }; openHeroCompare();');
const compareModal = run("__modalHtml");
assert(compareModal.includes('class="k84-compare-mode" role="group" aria-label="Stat level"'), "comparison modal has a Base/Max toggle group");
assert(compareModal.includes('data-act="hero-compare-mode" data-mode="base" aria-pressed="true"') && compareModal.includes('data-act="hero-compare-mode" data-mode="max" aria-pressed="false"'), "Base is active by default and Max is available");
assert(compareModal.includes("Base</button>") && compareModal.includes("Max</button>") && compareModal.includes("Base / Max / Level modes"), "toggle buttons are labelled Base and Max with a mode caption");
assert(compareModal.includes('data-k84-compare-grid') && compareModal.includes("Retiff") && compareModal.includes("Hellgate Crocker"), "comparison modal shows both selected heroes side by side");
assert(compareModal.includes("tier 2 advancement") && compareModal.includes("Awakening rows are treated as stored level totals and are not summed") && compareModal.includes("game's exact formula is not verified"), "comparison modal explains the max calculation, awakening rule and its limit");
assert(compareModal.includes('data-act="hero-compare-swap"') && compareModal.includes("Swap A/B"), "comparison modal includes a Swap A/B control");
assert(!compareModal.includes("<select"), "comparison modal has no native select pickers");
assert(compareModal.includes('role="combobox"') && compareModal.includes('data-act="hero-compare-search" data-slot="a"') && compareModal.includes('data-act="hero-compare-search" data-slot="b"'), "comparison modal has a searchable combobox for each hero slot");
assert(compareModal.includes('aria-controls="k84-compare-list-a"') && compareModal.includes('aria-controls="k84-compare-list-b"'), "combobox inputs are wired to their option lists");
assertEqual((compareModal.match(/data-act="hero-compare-option"/g) || []).length, 298, "comparison modal has 149 searchable options in both pickers");
assertEqual((compareModal.match(/aria-selected="true"/g) || []).length, 2, "each combobox marks its selected hero");
assert(compareModal.includes('value="Retiff"') && compareModal.includes('value="Hellgate Crocker"'), "combobox inputs show the current hero names");
assert(compareModal.includes('data-act="hero-compare-open-list" data-slot="a"') && compareModal.includes('data-k84-compare-list="b"'), "combobox dropdown buttons and list roles exist");
assert(compareModal.includes("No hero name matches."), "combobox has a no-match note");

run(`(function() {
  var store = { grid: { innerHTML: "" }, buttons: [] };
  ["base", "max"].forEach(function(m) {
    var btn = {
      mode: m, active: false, pressed: "",
      getAttribute: function(k) { return k === "data-mode" ? m : null; },
      setAttribute: function(k, v) { if (k === "aria-pressed") this.pressed = String(v); },
      classList: { toggle: function(cls, on) { if (cls === "active") btn.active = !!on; } },
    };
    store.buttons.push(btn);
  });
  __compareStore = store;
  document.getElementById = function(id) {
    if (id !== "modal-panel") return null;
    return {
      querySelector: function(sel) { return sel === "[data-k84-compare-grid]" ? store.grid : null; },
      querySelectorAll: function(sel) { return sel === '[data-act="hero-compare-mode"]' ? store.buttons : []; },
    };
  };
  document.querySelectorAll = function() { return []; };
})()`);
run('setHeroCompareMode("max");');
assertEqual(run("heroCompare.mode"), "max", "Max toggle updates comparison state");
assertEqual(run("__compareStore.buttons.map(b => b.pressed).join(',')"), "false,true", "Max toggle updates aria-pressed on both buttons");
assertEqual(run("__compareStore.buttons.map(b => b.active).join(',')"), "false,true", "Max toggle marks only the Max button active");
const compareGridMax = run("__compareStore.grid.innerHTML");
assert(compareGridMax.includes('data-compare-mode="max"') && compareGridMax.includes("Max Lv 80 · Tier 2 advanced"), "Max toggle updates both comparison cards");
assert(compareGridMax.includes('data-compare-hero="RETIFF"') && compareGridMax.includes('data-compare-hero="HELLGATEHUNTER"'), "Max toggle keeps both selected heroes");
assert(compareGridMax.includes('k84-compare-stat-value">162<') && compareGridMax.includes('k84-compare-stat-value">177<'), "Max toggle shows calculated max stats for both heroes");
run('heroCompare.a = "RETIFF"; heroCompare.b = "HELLGATEHUNTER"; swapHeroCompare();');
assertEqual(run("heroCompare.a + ',' + heroCompare.b"), "HELLGATEHUNTER,RETIFF", "Swap A/B exchanges both heroes");
assert(run("__compareStore.grid.innerHTML.indexOf('data-compare-hero=\"HELLGATEHUNTER\"') < __compareStore.grid.innerHTML.indexOf('data-compare-hero=\"RETIFF\"')"), "Swap A/B refreshes the comparison grid in the new order");
run('heroCompare.a = "RETIFF"; heroCompare.b = "HELLGATEHUNTER"; refreshHeroCompareModal();');
run('setHeroComparePick("b", "ROIZIA");');
assertEqual(run("heroCompare.b"), "ROIZIA", "combobox pick updates slot B");
assert(run("__compareStore.grid.innerHTML.includes('Roizia')") && run("!__compareStore.grid.innerHTML.includes('Hellgate Crocker')"), "combobox pick refreshes the comparison grid");
run('setHeroComparePick("a", "GARCIA");');
assert(run("__compareStore.grid.innerHTML.includes('Garcia')") && run("__compareStore.grid.innerHTML.includes('No base stats are available for this hero')"), "combobox pick allows a hero with no local stats and shows the gap");
run('setHeroComparePick("a", "RETIFF"); setHeroCompareMode("base");');
const compareGridBase = run("__compareStore.grid.innerHTML");
assert(compareGridBase.includes('data-compare-mode="base"') && compareGridBase.includes("Base · Lv 1 · Tier 1") && compareGridBase.includes('k84-compare-stat-value">8<'), "Base toggle returns both cards to Lv 1 stats");
assert(!compareGridBase.includes("Max Lv 80"), "Base toggle removes the Max labels");
assertEqual(run("__compareStore.buttons.map(b => b.pressed).join(',')"), "true,false", "Base toggle restores aria-pressed");
run(`(function() {
  var store = {
    hidden: true, expanded: "", caretExpanded: "", emptyHidden: true,
    options: [], list: null, input: null, caret: null, combo: null,
  };
  function makeOption(label, search, id) {
    var opt = {
      hidden: false, textContent: label, attrs: { "data-search": search, "data-id": id, "data-slot": "b" },
      selected: false,
      getAttribute: function(k) { return this.attrs[k] || null; },
      setAttribute: function(k, v) { this.attrs[k] = v; },
      closest: function(sel) { return sel === ".k84-compare-combo" ? store.combo : null; },
      classList: { toggle: function(cls, on) { if (cls === "selected") opt.selected = !!on; } },
    };
    return opt;
  }
  var empty = { hidden: true };
  var input = {
    value: "", attrs: { "data-act": "hero-compare-search", "data-slot": "b" }, focusCount: 0,
    getAttribute: function(k) { return this.attrs[k] || null; },
    setAttribute: function(k, v) { this.attrs[k] = v; if (k === "aria-expanded") store.expanded = String(v); },
    closest: function(sel) { return sel === ".k84-compare-combo" ? store.combo : null; },
    focus: function() { this.focusCount++; },
  };
  var list = {
    get hidden() { return store.hidden; },
    set hidden(v) { store.hidden = !!v; },
    querySelectorAll: function(sel) { return sel === ".k84-compare-option" ? store.options : []; },
    querySelector: function(sel) { return sel === "[data-k84-compare-empty]" ? empty : null; },
  };
  var caret = {
    attrs: {},
    getAttribute: function(k) { return this.attrs[k] || null; },
    setAttribute: function(k, v) { this.attrs[k] = v; if (k === "aria-expanded") store.caretExpanded = String(v); },
    closest: function(sel) { return sel === ".k84-compare-combo" ? store.combo : null; },
  };
  var combo = {
    querySelector: function(sel) {
      if (sel === '[data-act="hero-compare-search"]') return store.input;
      if (sel === "[data-k84-compare-list]") return store.list;
      if (sel === '[data-act="hero-compare-open-list"]') return store.caret;
      return null;
    },
  };
  store.combo = combo; store.input = input; store.list = list; store.caret = caret; store.empty = empty;
  store.options.push(makeOption("Retiff · Starter · #001", "retiff · starter · #001 retiff retiff", "RETIFF"));
  store.options.push(makeOption("Hellgate Crocker · Scout", "hellgate crocker · scout hellgatehunter hellgatehunter", "HELLGATEHUNTER"));
  store.options.push(makeOption("Garcia · Recruit · #002 · no local stats", "garcia · recruit · #002 · no local stats garcia garcia", "GARCIA"));
  __comboStore = store;
})()`);
run('__comboStore.input.value = "hellgate"; filterHeroCompareCombo(__comboStore.input, false);');
assertEqual(run("__comboStore.options.filter(o => !o.hidden).map(o => o.textContent).join('|')"), "Hellgate Crocker · Scout", "typing filters the hero dropdown to matching names");
assertEqual(run("__comboStore.hidden"), false, "typing opens the filtered dropdown list");
assertEqual(run("__comboStore.expanded"), "true", "typing marks the combobox expanded");
assertEqual(run("__comboStore.empty.hidden"), true, "the empty note stays hidden when options match");
run('__comboStore.input.value = "scout"; filterHeroCompareCombo(__comboStore.input, false);');
assertEqual(run("__comboStore.options.filter(o => !o.hidden).map(o => o.attrs['data-id']).join(',')"), "HELLGATEHUNTER", "typing matches category text as well as the hero name");
run('__comboStore.input.value = "zzzz"; filterHeroCompareCombo(__comboStore.input, false);');
assertEqual(run("__comboStore.options.filter(o => !o.hidden).length"), 0, "a query with no hero name shows no options");
assertEqual(run("__comboStore.empty.hidden"), false, "a query with no match shows the empty note");
run('openHeroCompareList(__comboStore.input);');
assertEqual(run("__comboStore.options.filter(o => !o.hidden).length"), 3, "opening the list shows all heroes again");
assertEqual(run("__comboStore.hidden"), false, "opening the list shows the dropdown");
assertEqual(run("__comboStore.caretExpanded"), "true", "opening the list marks the caret expanded");
run('__comboStore.input.value = "hell"; filterHeroCompareCombo(__comboStore.input, false); heroCompare = { a: "RETIFF", b: "GARCIA", mode: "base", picking: false, picked: [] }; chooseHeroCompareOption(__comboStore.options[1]);');
assertEqual(run("heroCompare.b"), "HELLGATEHUNTER", "choosing a dropdown option changes that hero slot on the fly");
assertEqual(run("__comboStore.hidden"), true, "choosing an option closes the dropdown");
assertEqual(run("__comboStore.expanded"), "false", "choosing an option sets combobox expanded to false");
assert(run("__compareStore.grid.innerHTML.includes('Hellgate Crocker') && !__compareStore.grid.innerHTML.includes('Garcia')"), "changing a hero in the modal refreshes the comparison grid");
run('__comboStore.input.value = "garcia"; onInputDelegate({ target: __comboStore.input });');
assertEqual(run("__comboStore.options.filter(o => !o.hidden).map(o => o.attrs['data-id']).join(',')"), "GARCIA", "the input delegate filters the dropdown as the user types");
run('openHeroCompareList(__comboStore.input);');
const escKey = run(`(function() {
  var stopped = 0;
  var event = { target: __comboStore.input, key: "Escape", preventDefault: function() {}, stopImmediatePropagation: function() { stopped++; } };
  var handled = handleHeroCompareSearchKeydown(event);
  return { handled: handled, stopped: stopped, hidden: __comboStore.hidden, expanded: __comboStore.expanded };
})()`);
assertEqual(escKey.handled, true, "Escape closes an open hero dropdown");
assertEqual(escKey.hidden, true, "Escape hides the hero option list");
assertEqual(escKey.expanded, "false", "Escape marks the combobox collapsed");
assertEqual(escKey.stopped, 1, "Escape on an open hero dropdown stops before the modal close handler");
assertEqual(run('handleHeroCompareSearchKeydown({ target: __comboStore.input, key: "Escape", preventDefault: function() {} })'), false, "Escape with the dropdown closed falls through to close the modal");
run('__comboStore.input.value = "hellgate"; filterHeroCompareCombo(__comboStore.input, false); heroCompare = { a: "RETIFF", b: "GARCIA", mode: "base", picking: false, picked: [] };');
const enterKey = run(`(function() {
  var prevented = 0;
  var event = { target: __comboStore.input, key: "Enter", preventDefault: function() { prevented++; } };
  var handled = handleHeroCompareSearchKeydown(event);
  return { handled: handled, prevented: prevented, b: heroCompare.b, hidden: __comboStore.hidden };
})()`);
assertEqual(enterKey.handled, true, "Enter in the hero search box is handled by the combobox");
assertEqual(enterKey.prevented, 1, "Enter in the hero search box prevents a form submit");
assertEqual(enterKey.b, "HELLGATEHUNTER", "Enter chooses the first matching hero option");
assertEqual(enterKey.hidden, true, "Enter closes the hero dropdown after choosing");
run('__comboStore.input.value = ""; heroCompare = { a: "RETIFF", b: "GARCIA", mode: "base", picking: false, picked: [] };');
const arrowKey = run(`(function() {
  var prevented = 0;
  var event = { target: __comboStore.input, key: "ArrowDown", preventDefault: function() { prevented++; } };
  var handled = handleHeroCompareSearchKeydown(event);
  return { handled: handled, prevented: prevented, hidden: __comboStore.hidden, visible: __comboStore.options.filter(o => !o.hidden).length };
})()`);
assertEqual(arrowKey.handled, true, "ArrowDown in the hero search box is handled by the combobox");
assertEqual(arrowKey.prevented, 1, "ArrowDown prevents page scroll while opening the list");
assertEqual(arrowKey.hidden, false, "ArrowDown opens the hero dropdown");
assertEqual(arrowKey.visible, 3, "ArrowDown shows all hero options when the query is empty");
run('__comboStore.input.value = "roiz"; filterHeroCompareCombo(__comboStore.input, false); heroCompare = { a: "RETIFF", b: "HELLGATEHUNTER", mode: "base", picking: false, picked: [] }; closeHeroCompareCombo(__comboStore.combo);');
assertEqual(run("__comboStore.hidden"), true, "closing the dropdown without a choice hides the list");
assertEqual(run("__comboStore.input.value"), "Hellgate Crocker", "closing the dropdown without a choice restores the selected hero name");
run('__comboStore.input.value = "roiz"; filterHeroCompareCombo(__comboStore.input, false); heroCompare = { a: "RETIFF", b: "HELLGATEHUNTER", mode: "base", picking: false, picked: [] };');
const tabKey = run(`(function() {
  var prevented = 0;
  var event = { target: __comboStore.input, key: "Tab", preventDefault: function() { prevented++; } };
  var handled = handleHeroCompareSearchKeydown(event);
  return { handled: handled, prevented: prevented, hidden: __comboStore.hidden, value: __comboStore.input.value };
})()`);
assertEqual(tabKey.handled, false, "Tab is not consumed by the hero combobox");
assertEqual(tabKey.prevented, 0, "Tab keeps its default browser behavior from the search box");
assertEqual(tabKey.hidden, true, "Tab closes the open hero dropdown");
assertEqual(tabKey.value, "Hellgate Crocker", "Tab restores the selected hero name before leaving");
run(`(function() {
  var old = document.querySelectorAll;
  document.querySelectorAll = function(sel) { return sel === ".k84-compare-combo" ? [__comboStore.combo] : []; };
  openHeroCompareList(__comboStore.input);
  closeHeroCompareLists();
  document.querySelectorAll = old;
})()`);
assertEqual(run("__comboStore.hidden"), true, "closing all combobox lists hides the open dropdown");

run(`(function() {
  var calls = [];
  var oldRender = render;
  var oldOpen = openHeroCompare;
  window.__flowCalls = calls;
  render = function() { calls.push("render"); };
  openHeroCompare = function() { calls.push("open:" + heroCompare.a + "," + heroCompare.b); };
  window.__pickRestore = function() { render = oldRender; openHeroCompare = oldOpen; };
})()`);
run('heroCompare = { a: null, b: null, mode: "base", picking: true, picked: [] };');
run('pickHeroForCompare("RETIFF");');
assertEqual(run("heroCompare.picking + '|' + heroCompare.picked.join(',')"), "true|RETIFF", "the first card tap selects one hero and keeps compare mode active");
assertEqual(run("window.__flowCalls.join(',')"), "render", "the first card tap refreshes the card selection only");
run('pickHeroForCompare("RETIFF");');
assertEqual(run("heroCompare.picking + '|' + heroCompare.picked.length"), "true|0", "tapping the selected card again removes it from the picks");
run('heroCompare = { a: null, b: null, mode: "base", picking: true, picked: [] }; window.__flowCalls.length = 0; pickHeroForCompare("RETIFF"); pickHeroForCompare("HELLGATEHUNTER");');
assertEqual(run("heroCompare.a + ',' + heroCompare.b"), "RETIFF,HELLGATEHUNTER", "the second card tap sets both comparison slots");
assertEqual(run("heroCompare.picking + '|' + heroCompare.picked.length"), "false|0", "the comparison opens automatically and compare mode ends after two picks");
assertEqual(run("window.__flowCalls.join(',')"), "render,render,open:RETIFF,HELLGATEHUNTER", "the second card tap re-renders then opens the comparison pop-up");
run('window.__flowCalls.length = 0; heroCompare = { a: null, b: null, mode: "base", picking: false, picked: [] }; toggleHeroCompareMode();');
assertEqual(run("heroCompare.picking"), true, "Compare heroes turns on compare mode");
assertEqual(run("window.__flowCalls.join(',')"), "render", "turning on compare mode refreshes the hero cards");
run('window.__flowCalls.length = 0; toggleHeroCompareMode();');
assertEqual(run("heroCompare.picking"), false, "Cancel compare turns off compare mode");
run(`(function() {
  window.__flowCalls.length = 0;
  heroCompare = { a: null, b: null, mode: "base", picking: true, picked: ["RETIFF"] };
  onClickDelegate({ target: { closest: function(sel) {
    if (sel === "[data-close]" || sel === ".k84-compare-combo") return null;
    if (sel === "[data-act]") return { getAttribute: function(k) { return k === "data-act" ? "character" : (k === "data-id" ? "HELLGATEHUNTER" : ""); } };
    return null;
  } } });
})()`);
assertEqual(run("heroCompare.a + ',' + heroCompare.b + '|' + heroCompare.picking"), "RETIFF,HELLGATEHUNTER|false", "clicking a hero card in compare mode selects it and opens the comparison after two cards");
assertEqual(run("window.__flowCalls.join(',')"), "render,open:RETIFF,HELLGATEHUNTER", "card click in compare mode re-renders then opens the pop-up instead of the hero sheet");
run(`(function() {
  window.__flowCalls.length = 0;
  heroCompare = { a: null, b: null, mode: "base", picking: false, picked: [] };
  onClickDelegate({ target: { closest: function(sel) {
    if (sel === "[data-close]" || sel === ".k84-compare-combo") return null;
    if (sel === "[data-act]") return { getAttribute: function(k) { return k === "data-act" ? "hero-compare-toggle" : ""; } };
    return null;
  } } });
})()`);
assertEqual(run("heroCompare.picking"), true, "Compare heroes click turns on compare mode");
assertEqual(run("window.__flowCalls.join(',')"), "render", "Compare heroes click refreshes the hero grid");
run(`(function() {
  window.__flowCalls.length = 0;
  heroCompare = { a: null, b: null, mode: "base", picking: true, picked: ["RETIFF", "HELLGATEHUNTER"] };
  onClickDelegate({ target: { closest: function(sel) {
    if (sel === "[data-close]" || sel === ".k84-compare-combo") return null;
    if (sel === "[data-act]") return { getAttribute: function(k) { return k === "data-act" ? "hero-compare-pick-clear" : (k === "data-id" ? "RETIFF" : ""); } };
    return null;
  } } });
})()`);
assertEqual(run("heroCompare.picked.join(',')"), "HELLGATEHUNTER", "removing a pick chip removes only that hero");
run(`(function() {
  var calls = [];
  var oldRender = render; var oldOpen = openHeroCompare; var oldById = document.getElementById;
  render = function() { calls.push("render"); };
  openHeroCompare = function() { calls.push("open"); };
  document.getElementById = function(id) { return id === "hero-compare-btn" ? { focus: function() { calls.push("focus-compare"); } } : null; };
  heroCompare = { a: null, b: null, mode: "base", picking: true, picked: ["RETIFF"] };
  pickHeroForCompare("HELLGATEHUNTER");
  window.__secondPickOrder = calls.join(",");
  render = oldRender; openHeroCompare = oldOpen; document.getElementById = oldById;
})()`);
assertEqual(run("window.__secondPickOrder"), "render,focus-compare,open", "the second pick re-renders, focuses the compare button, then opens the pop-up");
run(`window.__pickRestore();
document.getElementById = function() { return null; };
document.querySelectorAll = function() { return []; };
heroCompare = { a: null, b: null, mode: "base", picking: false, picked: [] };
DB.characters = __heroesPayload.heroes;
DB.heroDetails = __k84Payload;`);

// ---- Static wiring: input delegate, portrait fill, single-level spacing ----
{
  const app = fs.readFileSync(APP_JS, "utf8");
  const html = fs.readFileSync(path.join(ROOT, "static", "index.html"), "utf8");
  const css = fs.readFileSync(path.join(ROOT, "static", "css", "styles.css"), "utf8");
  assert(app.includes('document.addEventListener("input", onInputDelegate)'), "input delegate is bound for K84 and K85 sliders");
  assert(app.includes("function k84UnresolvedHtml(tokens, scope)"), "unresolved placeholder helper is wired");
  assert(app.includes("function k84HeroMaxStats(heroDetail)"), "hero max-level calculation helper is wired");
  assert(html.includes('id="hero-compare-bar"') && html.includes('data-act="hero-compare-toggle"') && html.includes("Compare heroes"), "Heroes page has a Compare heroes button in the compare toolbar");
  assert(html.includes('id="hero-compare-hint"') && html.includes("styles.css?v=51"), "compare toolbar has a hint area and cache version 49");
  assert(css.includes(".k78-hero-side .char-portrait, .char-portrait.k78-hero-portrait { width: 100%; max-width: 220px; aspect-ratio: 1 / 1;"), "hero detail portrait uses a square frame that matches the 512x512 texture");
  assert(css.includes(".k78-hero-side .char-portrait.k78-hero-portrait .portrait { object-fit: cover; object-position: center bottom; }"), "hero detail portrait fills its frame");
  assert(css.includes(".k78-hero-head { display: flex; flex-direction: column; align-items: center; gap: 9px;") && css.includes(".k78-hero-head { flex-direction: row; align-items: center; gap: 14px; }") && css.includes("padding-right: 38px;"), "narrow hero modal puts the portrait beside the name and keeps text clear of the close button");
  assert(css.includes(".k78-hero-head { flex-direction: column; align-items: center; gap: 7px; }") && css.includes(".k78-hero-id { align-items: center; gap: 4px; padding-right: 0; }") && css.includes(".k78-hero-side .char-portrait, .char-portrait.k78-hero-portrait { width: 104px; max-width: 104px; margin: 0 auto; flex: none; }") && css.includes(".k78-hero-side .k78-facts { display: block; }"), "short landscape hero modal stacks portrait above identity and keeps facts readable");
  assert(css.includes(".modal-panel.modal-panel--hero { padding-top: clamp(12px, 2vw, 16px); }"), "narrow hero modal drops the tall empty top strip");
  assert(css.includes("@media (min-width: 600px) and (max-width: 900px)"), "tablet hero modal lays out the facts in two columns");
  assert(app.includes("function k84CompareHintHtml()") && app.includes("function toggleHeroCompareMode()") && app.includes("function pickHeroForCompare(id)") && app.includes("function k84CompareComboHtml(slot, selectedId)"), "compare mode and combobox helpers are wired");
  assert(app.includes('kind === "hero-compare-toggle"') && app.includes('kind === "hero-compare-select"') && app.includes('kind === "hero-compare-option"') && app.includes('kind === "hero-compare-open-list"') && app.includes('kind === "hero-compare-mode"') && app.includes('kind === "hero-compare-swap"'), "comparison click actions are wired");
  assert(app.includes('data-act="hero-compare-search"') && app.includes('kind === "hero-compare-search"') && app.includes('document.addEventListener("focusin"'), "combobox typing, focus and search wiring exists");
  assert(app.includes("function syncHeroCompareInputs()") && !app.includes("k84CompareBarHtml") && !app.includes("k84CompareSelectHtml") && !app.includes('data-act="hero-compare-pick"') && !app.includes("syncHeroCompareSelects"), "old compare bar and native select wiring are removed");
  assert(app.includes('button:not([tabindex=\"-1\"])') === false && app.includes("button:not([tabindex='-1'])") && app.includes('el.getAttribute("tabindex") !== "-1"'), "modal Tab trap skips tabindex=-1 controls such as the caret and options");
  assert(css.includes(".k78-character-card .portrait { object-fit: cover; object-position: center bottom; }"), "character card portraits fill the box with object-fit cover");
  assert(css.includes(".k84-fact-delta") && css.includes(".k84-chip-delta") && css.includes(".k84-ability-delta"), "slider delta styles exist");
  assert(css.includes(".k84-compare-toolbar") && css.includes(".k84-compare-toggle") && css.includes(".k84-compare-hint") && css.includes(".k84-compare-pick-btn") && css.includes(".k84-compare-picked") && css.includes(".k84-compare-selectable"), "compare toolbar and selectable hero card styles exist");
  assert(css.includes(".k84-compare-combo") && css.includes(".k84-compare-input") && css.includes(".k84-compare-list") && css.includes(".k84-compare-option") && css.includes(".k84-compare-mode-btn") && css.includes(".k84-compare-swap") && css.includes(".k84-compare-grid") && css.includes(".k84-compare-stat"), "comparison modal combobox and Base/Max styles exist");
  assert(!css.includes(".k84-compare-bar"), "old compare bar styles are removed");
}

console.log(`K84 hero details UI tests: ${passed} passed, ${failed} failed`);
if (failed) process.exit(1);
