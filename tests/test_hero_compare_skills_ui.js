// Behavior tests for hero compare stat markers, skill/damage compare, stance tabs and element tags.
// Run: node tests/test_hero_compare_skills_ui.js

"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ROOT = path.join(__dirname, "..");
const APP_JS = path.join(ROOT, "static", "js", "app.js");
const CSS_FILE = path.join(ROOT, "static", "css", "styles.css");
const HEROES_JSON = path.join(ROOT, "data", "research", "k78_hero_pipeline", "web", "k78_heroes_web.json");
const K84_JSON = path.join(ROOT, "data", "research", "k84_hero_details_pipeline", "web", "k84_hero_details_web.json");
const K85_JSON = path.join(ROOT, "data", "research", "k85_enhancement_pipeline", "web", "k85_enhancement_web.json");
const heroesPayload = JSON.parse(fs.readFileSync(HEROES_JSON, "utf8"));
const k84Payload = JSON.parse(fs.readFileSync(K84_JSON, "utf8"));
const k85Payload = JSON.parse(fs.readFileSync(K85_JSON, "utf8"));
const appSrc = fs.readFileSync(APP_JS, "utf8");
const cssSrc = fs.readFileSync(CSS_FILE, "utf8");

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
vm.runInContext(appSrc, sandbox, { filename: "static/js/app.js" });

function run(code) {
  return vm.runInContext(code, sandbox);
}
function plain(html) {
  return String(html).replace(/<[^>]*>/g, " ").replace(/&#39;/g, "'").replace(/&amp;/g, "&").replace(/\s+/g, " ");
}
function count(haystack, needle) {
  return String(haystack).split(needle).length - 1;
}
function skillRow(html, name) {
  const chunks = String(html).split('<div class="k84-cmp-skill-row">');
  const chunk = chunks.find(function (c) { return c.includes('k84-cmp-skill-name">' + name + "<"); }) || "";
  return chunk.split('<div class="k84-cmp-totals">')[0];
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

// ---- Element detection (text-derived, no false positives on speed wording) ----
assertEqual(JSON.stringify(run("k78SkillElementKeys('Deals 120 fire damage to the enemy.')")), '["fire"]', "fire damage text tags Fire");
assertEqual(JSON.stringify(run("k78SkillElementKeys('Reduces frost damage taken by 20%.')")), '["ice"]', "frost damage text tags Ice");
assertEqual(JSON.stringify(run("k78SkillElementKeys('Deals 70 lightning damage.')")), '["lightning"]', "lightning damage text tags Lightning");
assertEqual(JSON.stringify(run("k78SkillElementKeys('Deals 50 psychic damage and grants a psychic shield.')")), '["psychic"]', "psychic damage text tags Psychic");
assertEqual(JSON.stringify(run("k78SkillElementKeys('A rapid-fire attack, dealing basic attack damage plus an additional 250 damage.')")), "[]", "rapid-fire wording is not an element");
assertEqual(JSON.stringify(run("k78SkillElementKeys('Erratic covering fire, dealing basic attack damage plus an additional 50 damage.')")), "[]", "covering fire wording is not an element");
assertEqual(JSON.stringify(run("k78SkillElementKeys('Dashes through enemy lines like lightning, dealing 215 additional damage.')")), "[]", "like lightning wording is not an element");
assertEqual(JSON.stringify(run("k78SkillElementKeys('Maintains a cold, icy mindset, increasing critical hit chance.')")), "[]", "cold mindset wording is not an element");
assertEqual(JSON.stringify(run("k78SkillElementKeys('Fires a barrage of flame shots forward.')")), '["fire"]', "flame shots text tags Fire");
assertEqual(JSON.stringify(run("k78SkillElementKeys('An electric attribute attack stance.')")), '["lightning"]', "electric attribute text tags Lightning");
assertEqual(JSON.stringify(run("k78NameElementKeys(\"Master's Book of the Fire\")")), '["fire"]', "element word in a stance name tags Fire");
assertEqual(JSON.stringify(run("k78SkillElements({ index: '3100300600' })")), '["fire","ice","lightning"]', "Anti Magic Shell names Fire, Ice and Lightning");
assertEqual(JSON.stringify(run("k78SkillElements({ index: '3100100100' })")), "[]", "Deep-Straight has no element text");
assertEqual(JSON.stringify(run("k78SkillElements({ index: '4100100600' })")), '["fire"]', "Wavering Fire with no readable text is tagged from its name");
assertEqual(JSON.stringify(run("k78SkillElements({ index: '3102100800' })")), '["lightning"]', "Electric Punisher Construction with no readable text is tagged from its name");
assertEqual(JSON.stringify(run("k78SkillElements({ index: '3101100300' })")), "[]", "Ciento-Penetrar (lightning speed wording) has no element tag");
const tagHtml = run("k78ElementTagsHtml(['fire', 'psychic'], { titleNote: 'test note' })");
assert(tagHtml.includes('class="k78-elem-tag k78-elem-tag--fire"') && tagHtml.includes(">Fire<") && tagHtml.includes('class="k78-elem-tag k78-elem-tag--psychic"') && tagHtml.includes(">Psychic<"), "element tags render color-coded spans in fixed order");
assert(tagHtml.indexOf("Fire") < tagHtml.indexOf("Psychic"), "element tags follow Fire, Ice, Lightning, Psychic order");
assertEqual(run("k78ElementTagsHtml([])"), "", "no element keys renders no tag markup");

// ---- Hero elements and card tags ----
const elemHeroes = run(`DB.characters.filter(function(c){ return (c.stances || []).length && k78HeroElements(c).length; }).map(function(c){ return { code: c.code, elems: k78HeroElements(c) }; })`);
assert(elemHeroes.length >= 40, "at least 40 roster heroes have element-tagged skills (got " + elemHeroes.length + ")");
const elemLabelsOk = elemHeroes.every((h) => h.elems.every((e) => ["fire", "ice", "lightning", "psychic"].includes(e)));
assert(elemLabelsOk, "hero element keys are limited to Fire, Ice, Lightning and Psychic");
assertEqual(JSON.stringify(run("k78HeroElements(DB.characters.find(c => c.code === 'RETIFF'))")), "[]", "Retiff has no element-tagged skills");
const henCard = run("k78CharacterCard({ characters: [DB.characters.find(c => c.code === 'HENIK')], baseName: 'Henik', variantCount: 1 }, DB.characters.find(c => c.code === 'HENIK'))");
assert(henCard.includes("k78-elem-tag--lightning") && henCard.includes(">Lightning<"), "Henik roster card shows a Lightning tag");
const retiffCard = run("k78CharacterCard({ characters: [DB.characters.find(c => c.code === 'RETIFF')], baseName: 'Retiff', variantCount: 1 }, DB.characters.find(c => c.code === 'RETIFF'))");
assert(!retiffCard.includes("k78-elem-tag") && !retiffCard.includes("k78-card-elems"), "Retiff roster card has no element tags or wrapper");
assert(henCard.includes('<div class="k78-card-elems">'), "element tags on a roster card sit in the k78-card-elems wrapper");
const firstElemHero = elemHeroes.find((h) => (DBCHARHave(h.code)));
function DBCHARHave(code) { return run(`!!DB.characters.find(c => c.code === ${JSON.stringify(code)})`); }
run(`openK78Character(DB.characters.find(c => c.code === ${JSON.stringify(firstElemHero.code)}));`);
const elemModal = run("__modalHtml");
assert(elemModal.includes('class="k78-hero-tags"') && /k78-hero-tags[\s\S]*?k78-elem-tag--/.test(elemModal), "hero sheet header shows element tags for a hero with elemental skills");

// ---- Skill damage and DPS summaries ----
const deep = run("k84SkillDamageSummary(DB.heroDetails.skills['3100100100'])");
assertEqual(deep.minDamage, 185, "Deep-Straight Lv 1 bonus damage is 185");
assertEqual(deep.maxDamage, 358, "Deep-Straight Lv 15 bonus damage is 358");
assertEqual(deep.cooldownMs, 11000, "Deep-Straight cooldown is 11000 ms");
assert(Math.abs(deep.dpsMin - 185 / 11) < 1e-9 && Math.abs(deep.dpsMax - 358 / 11) < 1e-9, "Deep-Straight DPS is damage divided by cooldown seconds");
assert(deep.hasDamage && deep.dpsApplicable, "Deep-Straight has damage and DPS");
const deepText = run("k84CompareDpsText(185 / 11) + '|' + k84CompareDpsText(358 / 11) + '|' + k84CompareSkillDamageText(1234)");
assertEqual(deepText, "16.8|32.5|1,234", "DPS shows one decimal and damage uses grouped numbers");
assertEqual(run("k84CompareDpsText(null) + '|' + k84CompareSkillDamageText(null)"), "—|—", "missing damage or DPS shows a dash");
const sniper = run("k84SkillDamageSummary(k84SkillEntry(DB.characters.find(c => c.code === 'HELLGATEHUNTER').stances[0].skills.find(s => s.name === 'Sniper Mode')))");
assertEqual(sniper.minDamage, 1550, "Sniper Mode Lv 1 damage is 1550");
assertEqual(sniper.maxDamage, 3058, "Sniper Mode max damage is 3058");
assert(Math.abs(sniper.dpsMax - 3058 / 35) < 1e-9, "Sniper Mode DPS uses its 35 second cooldown");
const napalm = run("k84SkillDamageSummary(k84SkillEntry(DB.characters.find(c => c.code === 'HELLGATEHUNTER').stances[0].skills.find(s => s.name === 'Napalm Strike')))");
assert(napalm && !napalm.hasDamage && !napalm.dpsApplicable && napalm.minDamage === null && napalm.maxDamage === null, "Napalm Strike has no direct damage number, so DPS is not applicable");
const damageSweep = run(`(function() {
  var withDamage = 0, without = 0, missingMax = 0, readableOk = 0, readableChecked = 0;
  Object.keys(DB.heroDetails.skills).forEach(function(id) {
    var d = DB.heroDetails.skills[id];
    if (!d || d.kind !== "active") return;
    var s = k84SkillDamageSummary(d);
    if (!s) return;
    if (!s.hasDamage) { without++; return; }
    withDamage++;
    if (s.maxDamage === null) missingMax++;
    var text = String(d.readable || "");
    if (!text) return;
    readableChecked++;
    var raw = String(s.minDamage);
    var grouped = fmtGrouped(s.minDamage);
    if (text.indexOf(raw) !== -1 || text.indexOf(grouped) !== -1) readableOk++;
  });
  return { withDamage: withDamage, without: without, missingMax: missingMax, readableChecked: readableChecked, readableOk: readableOk };
})()`);
assert(damageSweep.withDamage >= 600 && damageSweep.without >= 350, "damage summaries cover direct-damage skills and keep no-damage skills apart (got " + JSON.stringify(damageSweep) + ")");
assertEqual(damageSweep.missingMax, 0, "every active skill with Lv 1 damage also has max-level damage");
assert(damageSweep.readableOk >= damageSweep.readableChecked - 2, "Lv 1 damage matches the number in the readable text for active skills (" + damageSweep.readableOk + "/" + damageSweep.readableChecked + ")");

// ---- Stat comparison markers: = blue, up green, down red ----
const eq = run("k84CompareStatMarkerHtml(10, 10, 'Other')");
const up = run("k84CompareStatMarkerHtml(12, 10, 'Other')");
const down = run("k84CompareStatMarkerHtml(8, 10, 'Other')");
assert(eq.includes('class="k84-cmp-marker k84-cmp-eq"') && eq.includes(">=</span>"), "equal values show a blue = marker");
assert(up.includes('k84-cmp-up') && up.includes(">▲<") && up.includes("Higher than Other"), "higher values show a green up arrow");
assert(down.includes('k84-cmp-down') && down.includes(">▼<") && down.includes("Lower than Other"), "lower values show a red down arrow");
assertEqual(run("k84CompareStatMarkerHtml(null, 10, 'Other') + k84CompareStatMarkerHtml(10, null, 'Other')"), "", "missing values show no marker");
assertEqual(run("k84CompareStatMarkerHtml(undefined, undefined, '') "), "", "two missing values show no marker");
assert(!run("k84CompareStatsHtml(DB.heroDetails.heroes.RETIFF, 'base')").includes("k84-cmp-marker"), "two-argument stats HTML stays free of markers");
run('heroCompare = { a: "RETIFF", b: "RETIFF", mode: "base", picking: false, picked: [], level: 80 };');
const sameGrid = run("k84CompareGridHtml()");
assertEqual(count(sameGrid, "k84-cmp-eq"), 20, "Retiff compared with Retiff shows = on all 10 stats in both cards");
assertEqual(count(sameGrid, "k84-cmp-up") + count(sameGrid, "k84-cmp-down"), 0, "same hero shows no up or down markers");
run('heroCompare = { a: "RETIFF", b: "HELLGATEHUNTER", mode: "base", picking: false, picked: [], level: 80 };');
const diffGrid = run("k84CompareGridHtml()");
const statsA = run("k84HeroBaseStats(DB.heroDetails.heroes.RETIFF).stats");
const statsB = run("k84HeroBaseStats(DB.heroDetails.heroes.HELLGATEHUNTER).stats");
const diffKey = Object.keys(statsA).find((k) => statsA[k] !== statsB[k]);
assert(Boolean(diffKey), "Retiff and Hellgate differ on at least one base stat");
const aBigger = statsA[diffKey] > statsB[diffKey];
const cardA = run("k84CompareCardHtml(k84CompareHeroById('RETIFF'), 'base', 'A')");
const cardB = run("k84CompareCardHtml(k84CompareHeroById('HELLGATEHUNTER'), 'base', 'B')");
const markerA = `<b class="k84-compare-stat-value">${statsA[diffKey]}</b><span class="k84-cmp-marker ${aBigger ? "k84-cmp-up" : "k84-cmp-down"}"`;
const markerB = `<b class="k84-compare-stat-value">${statsB[diffKey]}</b><span class="k84-cmp-marker ${aBigger ? "k84-cmp-down" : "k84-cmp-up"}"`;
assert(cardA.includes(markerA), "Hero A stat marker sits after the value and shows higher (green) or lower (red) than Hero B");
assert(cardB.includes(markerB), "Hero B shows the opposite marker for the same stat");
assertEqual(count(diffGrid, "k84-cmp-marker"), 20, "both compare cards show one marker per stat");
assert(diffGrid.includes("k84-cmp-up") && diffGrid.includes("k84-cmp-down"), "Retiff vs Hellgate shows both higher and lower markers");
run('heroCompare = { a: "RETIFF", b: "HELLGATEHUNTER", mode: "level", picking: false, picked: [], level: 80 };');
assertEqual(count(run("k84CompareGridHtml()"), "k84-cmp-marker"), 20, "Level mode also marks every stat");
run('heroCompare = { a: "RETIFF", b: "HELLGATEHUNTER", mode: "max", picking: false, picked: [], level: 80 };');
assertEqual(count(run("k84CompareGridHtml()"), "k84-cmp-marker"), 20, "Max mode also marks every stat");
const noteHtml = run("k84CompareNoteHtml()");
assert(noteHtml.includes("k84-cmp-eq") && noteHtml.includes(")") && noteHtml.includes("equal (blue)") && noteHtml.includes("higher (green)") && noteHtml.includes("lower (red)"), "compare note explains = blue, up green and down red");
assert(noteHtml.includes("Base</strong> shows Lv 1 tier 1 base stats"), "compare note keeps its existing explanation");

// ---- Character sheet: one stance at a time with a stance selector ----
run("heroStancePick = {};");
run("openK78Character(DB.characters.find(c => c.code === 'RETIFF'));");
const retiffModal = run("__modalHtml");
const retiffStances = run("DB.characters.find(c => c.code === 'RETIFF').stances.map(st => ({ index: String(st.index), name: st.name }))");
assert(retiffStances.length >= 2, "Retiff has at least two stances in local data");
const retiffIndex0 = retiffStances[0].index;
const retiffIndex1 = retiffStances[1].index;
const retiffSkill0Name = run("DB.characters.find(c => c.code === 'RETIFF').stances[0].skills[0].name");
const retiffSkill1Name = run("DB.characters.find(c => c.code === 'RETIFF').stances[1].skills[0].name");
assert(retiffModal.includes("data-k78-stance-body"), "hero sheet wraps the stance area in a stance body");
assert(retiffModal.includes("k78-stance-tabs") && retiffModal.includes('data-act="hero-stance"'), "multi-stance hero shows stance selector buttons");
assertEqual(count(retiffModal, 'data-act="hero-stance"'), retiffStances.length, "stance selector has one button per stance");
assert(retiffModal.includes(`data-stance-index="${retiffIndex0}"`) && retiffModal.includes(`data-stance-index="${retiffIndex1}"`), "stance buttons carry the stance index");
assert(retiffModal.includes('aria-pressed="true"') && retiffModal.includes('aria-pressed="false"'), "stance selector marks the current stance");
assertEqual(count(retiffModal, 'class="k78-stance-card"'), 1, "hero sheet shows only one stance card at a time");
const retiffStanceArea = retiffModal.slice(retiffModal.indexOf("data-k78-stance-body"));
assert(retiffStanceArea.includes(retiffSkill0Name) && !retiffStanceArea.includes(retiffSkill1Name), "sheet shows the first stance card and hides the other stance skills");
assert(!retiffModal.includes('aria-selected="true" data-act="hero-stance"'), "stance buttons do not reuse tab aria-selected");
assert(!/<select/i.test(retiffModal), "stance selector has no native select");
run(`
  __host = { innerHTML: "", getAttribute: function() { return null; } };
  document.querySelector = function(sel) { return sel === "[data-k78-stance-body]" ? __host : null; };
  __retiffId = DB.characters.find(c => c.code === "RETIFF").id;
  __stanceBtn = { getAttribute: function(k) { return k === "data-hero-id" ? String(__retiffId) : (k === "data-stance-index" ? String(${JSON.stringify(retiffIndex1)}) : null); } };
  selectHeroStance(__stanceBtn);
`);
assertEqual(run("String(heroStancePick.RETIFF)"), String(retiffIndex1), "stance click stores the chosen stance for the hero");
const switchedHtml = run("__host.innerHTML");
assert(switchedHtml.includes(retiffSkill1Name) && !switchedHtml.includes(retiffSkill0Name), "stance click swaps the visible stance card");
assert(switchedHtml.includes(`data-stance-index="${retiffIndex1}" aria-pressed="true"`), "stance click marks the new stance button active");
run("document.querySelector = function() { return null; };");
run("openK78Character(DB.characters.find(c => c.code === 'RETIFF'));");
const retiffReopened = run("__modalHtml");
const reopenedArea = retiffReopened.slice(retiffReopened.indexOf("data-k78-stance-body"));
assert(reopenedArea.includes(retiffSkill1Name) && !reopenedArea.includes(retiffSkill0Name), "reopened sheet keeps the chosen stance");
run("heroStancePick = {};");
const singleStanceHero = run(`(function() {
  var c = DB.characters.find(function(x){ return (x.stances || []).length === 1; });
  return c ? c.code : "";
})()`);
assert(Boolean(singleStanceHero), "roster has a single-stance hero for the selector test");
if (singleStanceHero) {
  run(`openK78Character(DB.characters.find(c => c.code === ${JSON.stringify(singleStanceHero)}));`);
  const singleModal = run("__modalHtml");
  assert(!singleModal.includes("k78-stance-tabs"), "single-stance hero shows no stance selector");
  assertEqual(count(singleModal, 'class="k78-stance-card"'), 1, "single-stance hero shows its one stance card");
}
const stanceSelectorCount = run(`(function() {
  var total = 0;
  DB.characters.forEach(function(c) {
    if ((c.stances || []).length > 1) {
      var html = k78StanceBodyHtml(c, c.stances);
      if (html.includes("k78-stance-tabs")) total++;
    }
  });
  return total;
})()`);
assert(stanceSelectorCount >= 20, "stance selector appears for multi-stance heroes (" + stanceSelectorCount + ")");

// Delegated click path for sheet stance buttons.
run(`
  __host = { innerHTML: "", focused: null, getAttribute: function() { return null; }, querySelector: function(sel) { return { focus: function() { __host.focused = sel; } }; } };
  document.querySelector = function(sel) { return sel === "[data-k78-stance-body]" ? __host : null; };
  __clickAttrs = { "data-act": "hero-stance", "data-hero-id": String(DB.characters.find(c => c.code === "RETIFF").id), "data-stance-index": String(${JSON.stringify(retiffIndex0)}) };
  onClickDelegate({ target: { closest: function(sel) { return sel === "[data-act]" ? { getAttribute: function(k) { return __clickAttrs[k] != null ? __clickAttrs[k] : null; } } : null; } } });
`);
assertEqual(run("String(heroStancePick.RETIFF)"), String(retiffIndex0), "delegated click on a stance button stores the stance");
assert(run("__host.innerHTML").includes(retiffSkill0Name) && !run("__host.innerHTML").includes(retiffSkill1Name), "delegated click on a stance button swaps the stance card");
assert(String(run("__host.focused") || "").includes(`data-stance-index="${retiffIndex0}"`), "stance switch restores focus to the chosen stance button");
run("document.querySelector = function() { return null; };");

// Skill level slider state survives a stance switch.
const sliderResume = run(`(function() {
  heroSkillLevelPick = {};
  const detail = k84SkillEntry({ index: "3100100100" });
  const before = k84LevelSliderHtml(detail, "3100100100");
  heroSkillLevelPick["3100100100"] = 6;
  const after = k84LevelSliderHtml(detail, "3100100100");
  const plainText = function(html) { return html.replace(/<[^>]*>/g, " "); };
  return { before, after, detail };
})()`);
assert(sliderResume.before.includes('data-k84-level-pane="1">') && sliderResume.before.includes('value="1"') && sliderResume.before.includes("Lv 1</b>"), "skill level slider starts at Lv 1 without a stored pick");
assert(sliderResume.after.includes('data-k84-level-pane="6">') && sliderResume.after.includes('data-k84-level-pane="1" hidden') && sliderResume.after.includes('value="6"') && sliderResume.after.includes("Lv 6</b>"), "skill level slider resumes the stored skill level");
run("updateK84Slider = updateK84Slider; heroSkillLevelPick = {};");
const sliderRecord = run(`(function() {
  const panes = [];
  const wrap = {
    getAttribute: function(k) { return k === "data-skill-index" ? "3100100100" : null; },
    querySelector: function() { return { textContent: "" }; },
    querySelectorAll: function() { return panes; },
    closest: function() { return null; },
  };
  updateK84Slider({ value: "9", closest: function(sel) { return sel === ".k84-level-slider" ? wrap : null; }, setAttribute: function() {} });
  return { pick: heroSkillLevelPick["3100100100"], html: k84LevelSliderHtml(k84SkillEntry({ index: "3100100100" }), "3100100100") };
})()`);
assertEqual(sliderRecord.pick, 9, "moving the skill level slider stores the level for that skill");
assert(sliderRecord.html.includes('value="9"') && sliderRecord.html.includes("Lv 9</b>"), "re-rendered skill card resumes the slider level after a stance switch");
run("heroSkillLevelPick = {};");
run("openK78Character(DB.characters.find(c => c.code === 'GARCIA'));");
const garciaModal = run("__modalHtml");
assert(garciaModal.includes("No stances or skills are available for this hero.") && garciaModal.includes("data-k78-stance-body"), "hero without stances keeps its empty stance note");

// ---- Compare modal: skills and damage section ----
run("heroStancePick = {};");
run('heroCompare = { a: "RETIFF", b: "HELLGATEHUNTER", mode: "base", picking: false, picked: [], level: 80 }; openHeroCompare();');
const compareModal = run("__modalHtml");
assert(compareModal.includes('data-k84-compare-skills') && compareModal.includes("Skills &amp; damage"), "compare modal adds a skills and damage section");
assert(compareModal.includes("One stance per hero"), "skills section explains the stance choice");
assert(compareModal.includes('data-act="hero-compare-stance" data-slot="a"') && compareModal.includes('data-act="hero-compare-stance" data-slot="b"'), "compare skills section has stance buttons for both heroes");
assert(compareModal.includes(`data-index="${retiffIndex0}"`) && compareModal.includes(`data-index="${retiffIndex1}"`), "compare stance buttons carry the stance indexes");
const skillsSection = compareModal.slice(compareModal.indexOf("data-k84-compare-skills"));
assert(skillsSection.includes("Deep-Straight") && skillsSection.includes("Sniper Mode"), "compare skills section shows both heroes' stance skills");
const deepRow = skillRow(skillsSection, "Deep-Straight");
assert(deepRow.includes("<b>185</b>") && deepRow.includes("<b>358</b>") && deepRow.includes("<b>16.8</b>") && deepRow.includes("<b>32.5</b>"), "compare skills section shows min and max damage and DPS for Deep-Straight");
assertEqual(count(deepRow, "k84-cmp-marker k84-cmp-up"), 4, "Deep-Straight marks min/max damage and DPS as higher than Chain Flash in slot 1");
assertEqual(count(deepRow, "k84-cmp-down") + count(deepRow, "k84-cmp-eq"), 0, "Deep-Straight has no lower or equal markers against Chain Flash");
assert(deepRow.includes('<b>185</b><span class="k84-cmp-marker k84-cmp-up" title="Higher than Hellgate Crocker"') && deepRow.includes("</span> dmg ·") && deepRow.includes("</span> DPS"), "each skill value has its marker directly after the number");
const chainRow = skillRow(skillsSection, "Chain Flash");
assert(chainRow.includes("<b>60</b>") && chainRow.includes("<b>111</b>") && chainRow.includes("<b>1.1</b>") && chainRow.includes("<b>2</b>"), "Chain Flash shows min and max damage and DPS");
assertEqual(count(chainRow, "k84-cmp-marker k84-cmp-down"), 4, "Chain Flash marks all four values as lower than Deep-Straight in slot 1");
assert(chainRow.includes("Lower than Retiff"), "Chain Flash markers name Retiff as the other hero");
const sniperRow = skillRow(skillsSection, "Sniper Mode");
assert(sniperRow.includes("<b>1,550</b>") && sniperRow.includes("<b>3,058</b>") && sniperRow.includes("<b>87.4</b>"), "compare skills section shows Sniper Mode min/max damage and DPS");
assertEqual(count(sniperRow, "k84-cmp-marker k84-cmp-up"), 4, "Sniper Mode marks all four values as higher than Vortex Slash in slot 4");
assert(sniperRow.includes("Higher than Retiff"), "Sniper Mode markers name Retiff as the other hero");
const earthRow = skillRow(skillsSection, "Earthtremor");
assert(earthRow.includes("<b>400</b>") && earthRow.includes("<b>786</b>"), "Earthtremor shows min and max damage");
assertEqual(count(earthRow, "k84-cmp-marker"), 0, "slot 2 skill has no markers when the other hero's slot 2 skill has no damage value");
const napalmRow = skillRow(skillsSection, "Napalm Strike");
assert(napalmRow.includes("No damage number in local skill rows — DPS not applicable") && !napalmRow.includes("k84-cmp-marker"), "Napalm Strike row has no values and no markers");
assert(skillsSection.includes("Lv 1 (min):") && skillsSection.includes("Lv 15 (max):"), "damage rows label the min and max skill levels");
assert(skillsSection.includes("No damage number in local skill rows — DPS not applicable"), "skill without a damage number shows a no-DPS note");
assert(skillsSection.includes("Stance min damage (Lv 1)") && skillsSection.includes("Stance max damage (max Lv)") && skillsSection.includes("Stance min DPS") && skillsSection.includes("Stance max DPS"), "compare skills section shows stance totals for min/max damage and DPS");
assert(skillsSection.includes("k84-cmp-marker") || skillsSection.includes("k84-cmp-eq") || skillsSection.includes("k84-cmp-up") || skillsSection.includes("k84-cmp-down"), "stance totals use the compare markers");
assert(skillsSection.includes("no bonuses, no cooldown reductions, no buffs, no critical hits, no cast time and no extra hits"), "skills section footnote lists what DPS leaves out");
assert(skillsSection.includes("DPS = skill damage ÷ cooldown (seconds)"), "skills section footnote gives the DPS basis");
assert(skillsSection.includes("basic attack part of each hit is not included"), "skills section footnote excludes the basic attack part");
assert(skillsSection.includes("Element tags come from element words in the local skill text"), "skills section footnote explains the element tag source");
assert(skillsSection.includes("Skill markers match by slot (slot 1 vs slot 1, and so on), not by name"), "skills footnote says markers match by slot, not name");
assert(skillsSection.includes('class="k84-cmp-slot-note"') && skillsSection.includes("marked against the other hero's skill in the same slot, not by name"), "skills section has a small note that skills are matched by slot, not name");
const elemCol = run(`k84CompareSkillColumnHtml(DB.characters.find(c => c.code === ${JSON.stringify(firstElemHero.code)}), 'a', null)`);
assert(elemCol.includes("k78-elem-tag--"), "compare skills column shows element tags for a hero with elemental skills");
const retiffTotal = run(`(function() {
  var hero = DB.characters.find(c => c.code === "RETIFF");
  var rows = k84CompareSkillRows(hero.stances[0]);
  return k84CompareSkillTotals(rows);
})()`);
assertEqual(retiffTotal.minDamage, 905, "Retiff Back-Guard Lv 1 damage total is 905");
assertEqual(retiffTotal.maxDamage, 1760, "Retiff Back-Guard max damage total is 1760");
assert(skillsSection.includes("<b>" + run("k84CompareSkillDamageText(" + retiffTotal.maxDamage + ")") + "</b>"), "compare skills section shows the Retiff stance max damage total");

// ---- Stance choice passes between sheet and compare tool ----
run(`setHeroCompareStance("a", ${JSON.stringify(retiffIndex1)});`);
assertEqual(run("String(heroStancePick.RETIFF)"), String(retiffIndex1), "compare stance button stores the chosen stance");
const compareAfterSwitch = run("k84CompareSkillsHtml()");
assert(compareAfterSwitch.includes(retiffSkill1Name) && !compareAfterSwitch.includes(retiffSkill0Name), "compare skills section switches to the chosen stance");
assert(compareAfterSwitch.includes(`data-act="hero-compare-stance" data-slot="a" data-index="${retiffIndex1}" aria-pressed="true"`), "compare stance button is marked active after the switch");
run("openK78Character(DB.characters.find(c => c.code === 'RETIFF'));");
const sheetAfterCompare = run("__modalHtml");
const sheetAfterCompareArea = sheetAfterCompare.slice(sheetAfterCompare.indexOf("data-k78-stance-body"));
assert(sheetAfterCompareArea.includes(retiffSkill1Name) && !sheetAfterCompareArea.includes(retiffSkill0Name), "stance chosen in the compare tool shows in the hero sheet");
run("heroStancePick = {};");

// ---- Compare section edge cases ----
run('heroCompare = { a: "RETIFF", b: null, mode: "base", picking: false, picked: [], level: 80 };');
const oneSide = run("k84CompareSkillColumnHtml(k84CompareHeroById('RETIFF'), 'a', null)");
assert(oneSide.includes("Deep-Straight") && !oneSide.includes("k84-cmp-marker"), "hero column without an opponent shows skills but no markers");
const partial = run("k84CompareSkillsHtml()");
assert(partial.includes("data-compare-slot=\"a\"") && partial.includes("data-compare-slot=\"b\"") && partial.includes("Deep-Straight"), "skills section renders columns when heroCompare has one hero set");
const garciaCol = run("k84CompareSkillColumnHtml(DB.characters.find(c => c.code === 'GARCIA'), 'a', k84CompareHeroById('RETIFF'))");
assert(garciaCol.includes("No stances or skills are available for this hero."), "hero without stances shows an honest empty column in compare skills");

// Delegated click path for compare stance buttons refreshes the skills pane.
run(`(function() {
  var store = { grid: { innerHTML: "" }, skills: { innerHTML: "" } };
  __cmpClickStore = store;
  document.getElementById = function(id) {
    if (id !== "modal-panel") return null;
    return {
      querySelector: function(sel) {
        if (sel === "[data-k84-compare-grid]") return store.grid;
        if (sel === "[data-k84-compare-skills]") return store.skills;
        return null;
      },
      querySelectorAll: function() { return []; },
    };
  };
  document.querySelectorAll = function() { return []; };
  document.querySelector = function() { return null; };
  heroStancePick = {};
  heroCompare = { a: "RETIFF", b: "HELLGATEHUNTER", mode: "base", picking: false, picked: [], level: 80 };
  __cmpClickAttrs = { "data-act": "hero-compare-stance", "data-slot": "a", "data-index": String(${JSON.stringify(retiffIndex1)}) };
  onClickDelegate({ target: { closest: function(sel) { return sel === "[data-act]" ? { getAttribute: function(k) { return __cmpClickAttrs[k] != null ? __cmpClickAttrs[k] : null; } } : null; } } });
})()`);
assertEqual(run("String(heroStancePick.RETIFF)"), String(retiffIndex1), "delegated click on a compare stance button stores the stance");
assert(run("__cmpClickStore.skills.innerHTML").includes(retiffSkill1Name) && !run("__cmpClickStore.skills.innerHTML").includes(retiffSkill0Name), "delegated click on a compare stance button refreshes the skills pane");
assert(run("__cmpClickStore.grid.innerHTML").includes("k84-compare-stat-value"), "compare stance refresh also keeps the stat grid current");
run("document.getElementById = function() { return null; }; heroStancePick = {};");
run('heroCompare = { a: "RETIFF", b: "HELLGATEHUNTER", mode: "base", picking: false, picked: [], level: 80 };');
const noDmgOnly = run("k84CompareSkillColumnHtml(DB.characters.find(c => c.code === 'GARCIA'), 'b', k84CompareHeroById('RETIFF'))");
assert(!noDmgOnly.includes("Stance max DPS"), "hero without a stance shows no stance totals");
run('heroCompare = { a: "RETIFF", b: "RETIFF", mode: "base", picking: false, picked: [], level: 80 };');
const sameSkills = run("k84CompareSkillsHtml()");
assertEqual(count(sameSkills, "k84-cmp-eq"), 40, "same hero in both slots marks all 32 skill values and 8 totals as equal");
assertEqual(count(sameSkills, "k84-cmp-up") + count(sameSkills, "k84-cmp-down"), 0, "same hero shows no up or down skill markers");
run('heroCompare = { a: "RETIFF", b: "HELLGATEHUNTER", mode: "base", picking: false, picked: [], level: 80 };');

// Slot-not-name matching and slot key normalization.
run("heroStancePick = {};");
const nolVsLisa = run(`(function() {
  var nol = DB.characters.find(function(c){ return c.code === "NOLETTE"; });
  var lisa = DB.characters.find(function(c){ return c.code === "LISA"; });
  return { a: k84CompareSkillColumnHtml(nol, "a", lisa), b: k84CompareSkillColumnHtml(lisa, "b", nol) };
})()`);
const nolBaile = skillRow(nolVsLisa.a, "Baile Soleares");
assert(nolBaile.includes(">02<") && !nolBaile.includes("k84-cmp-marker"), "same skill name in a different slot does not create markers (NOLETTE slot 02 Baile Soleares vs LISA slot 03)");
assertEqual(count(skillRow(nolVsLisa.a, "Ligera Ventaja"), "k84-cmp-marker"), 4, "NOLETTE slot 03 Ligera Ventaja is marked against LISA slot 03 Baile Soleares (different name, same slot)");
assertEqual(count(skillRow(nolVsLisa.b, "Baile Soleares"), "k84-cmp-marker"), 4, "LISA slot 03 Baile Soleares is marked against NOLETTE slot 03 Ligera Ventaja");
assertEqual(run("k84CompareSlotKey('01') + '|' + k84CompareSlotKey(1) + '|' + k84CompareSlotKey(' 04 ') + '|' + k84CompareSlotKey(null) + '|' + k84CompareSlotKey('')"), "1|1|4||", "slot keys normalize padded strings and numbers to the same value");
const numericSlots = run(`(function() {
  heroStancePick = {};
  var retiff = DB.characters.find(function(c){ return c.code === "RETIFF"; });
  var fake = JSON.parse(JSON.stringify(retiff));
  fake.stances[0].skills.forEach(function(s){ s.slot = Number(s.slot); });
  var html = k84CompareSkillColumnHtml(fake, "a", retiff);
  return { eq: (html.match(/k84-cmp-marker k84-cmp-eq/g) || []).length, up: (html.match(/k84-cmp-marker k84-cmp-up/g) || []).length, down: (html.match(/k84-cmp-marker k84-cmp-down/g) || []).length };
})()`);
assertEqual(numericSlots.eq, 20, "numeric slot 1 matches padded slot 01 (16 skill values + 4 totals equal)");
assertEqual(numericSlots.up + numericSlots.down, 0, "numeric slots produce no false higher or lower markers");
// Stance with fewer skills leaves the other hero's unmatched slot unmarked.
const nixShort = run(`(function() {
  heroStancePick = {};
  var nix = DB.characters.find(function(c){ return c.code === "NIX"; });
  var retiff = DB.characters.find(function(c){ return c.code === "RETIFF"; });
  heroStancePick[heroStanceKey(nix)] = "1007102";
  return { nixHtml: k84CompareSkillColumnHtml(nix, "a", retiff), retHtml: k84CompareSkillColumnHtml(retiff, "b", nix), rows: (k84CompareSkillColumnHtml(nix, "a", retiff).match(/k84-cmp-skill-row/g) || []).length };
})()`);
assertEqual(nixShort.rows, 3, "NIX Freestyle Shot stance has three skills");
assert(nixShort.retHtml.includes("Vortex Slash") && !skillRow(nixShort.retHtml, "Vortex Slash").includes("k84-cmp-marker"), "Retiff slot 04 has no markers when the other stance has no slot 04 skill");
assert(nixShort.retHtml.includes("Earthtremor") && !skillRow(nixShort.retHtml, "Earthtremor").includes("k84-cmp-marker"), "Retiff slot 02 has no markers when the other stance slot 02 skill has no damage value");
assertEqual(count(skillRow(nixShort.retHtml, "Penta-Train"), "k84-cmp-marker"), 4, "Retiff slot 03 is marked against the other stance's slot 03 skill");
assertEqual(count(skillRow(nixShort.nixHtml, "Quick &amp; Dead"), "k84-cmp-marker"), 4, "NIX slot 03 Quick & Dead is marked against Retiff slot 03 Penta-Train");
run("heroStancePick = {};");

// ---- Modal refresh keeps the skills section in sync ----
run(`(function() {
  var store = { grid: { innerHTML: "" }, skills: { innerHTML: "" }, buttons: [] };
  __compareStore2 = store;
  document.getElementById = function(id) {
    if (id !== "modal-panel") return null;
    return {
      querySelector: function(sel) {
        if (sel === "[data-k84-compare-grid]") return store.grid;
        if (sel === "[data-k84-compare-skills]") return store.skills;
        return null;
      },
      querySelectorAll: function() { return []; },
    };
  };
  document.querySelectorAll = function() { return []; };
})()`);
run('setHeroCompareMode("base");');
assert(run("__compareStore2.grid.innerHTML").includes("k84-compare-stat-value") && run("__compareStore2.grid.innerHTML").includes("Base · Lv 1 · Tier 1"), "refresh updates the compare grid");
assert(run("__compareStore2.skills.innerHTML").includes("Deep-Straight") && run("__compareStore2.skills.innerHTML").includes("Skills &amp; damage"), "refresh also updates the compare skills section");
run("document.getElementById = function() { return null; };");

// ---- CSS and static wiring ----
assert(cssSrc.includes(".k84-cmp-eq") && cssSrc.includes(".k84-cmp-up") && cssSrc.includes(".k84-cmp-down"), "CSS defines equal, higher and lower marker classes");
assert(/\.k84-cmp-eq[^{]*\{[^}]*color:\s*#4aa8ff/i.test(cssSrc), "= marker is blue");
assert(/\.k84-cmp-up[^{]*\{[^}]*color:\s*#3ecf8e/i.test(cssSrc), "up marker is green");
assert(/\.k84-cmp-down[^{]*\{[^}]*color:\s*#ff5d5d/i.test(cssSrc), "down marker is red");
assert(cssSrc.includes(".k78-elem-tag--fire") && cssSrc.includes(".k78-elem-tag--ice") && cssSrc.includes(".k78-elem-tag--lightning") && cssSrc.includes(".k78-elem-tag--psychic"), "CSS defines four element tag colors");
assert(cssSrc.includes(".k78-stance-tabs") && cssSrc.includes(".k84-cmp-stance-btn") && cssSrc.includes(".k84-compare-skills"), "CSS defines stance tabs and compare skills styles");
assert(cssSrc.includes(".k84-cmp-skills-grid"), "CSS defines the compare skills grid");
assert(cssSrc.includes(".k84-cmp-slot-note"), "CSS defines the slot-match note style");
assert(appSrc.includes('data-act="hero-stance"') && appSrc.includes('data-act="hero-compare-stance"') && appSrc.includes("data-k78-stance-body"), "app wires the stance selector in the sheet and compare tool");
assert(appSrc.includes("function k78StanceBodyHtml(") && appSrc.includes("function selectHeroStance(") && appSrc.includes("function setHeroCompareStance(") && appSrc.includes("function k84CompareSkillsHtml("), "app defines the stance and compare skill helpers");
assert(!compareModal.includes("<select"), "compare modal with the skills section has no native select pickers");
assert(!appSrc.includes('data-act="hero-compare-stance-pick"'), "stance controls use their own data-act, not the compact pick control");

console.log("\nHero compare skills UI: " + passed + " passed, " + failed + " failed");
if (failed) process.exit(1);
