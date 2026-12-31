// Behavior tests for the K90 reference modal (status effects, family traits, damage types).
// Run: node tests/test_k90_reference_ui.js
"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ROOT = path.join(__dirname, "..");
const APP_JS = path.join(ROOT, "static", "js", "app.js");
const REFERENCE_JS = path.join(ROOT, "static", "js", "reference.js");
const K90_JSON = path.join(ROOT, "data", "research", "k90_status_reference_pipeline", "web", "k90_reference_web.json");
const payload = JSON.parse(fs.readFileSync(K90_JSON, "utf8"));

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
    createElement() { return { textContent: "", style: {}, setAttribute() {}, appendChild() {} }; },
    head: { appendChild() {} },
    body: { style: {}, appendChild() {} },
  },
  localStorage: { getItem() { return null; }, setItem() {}, removeItem() {} },
  __k90Payload: payload,
};
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(REFERENCE_JS, "utf8"), sandbox, { filename: "static/js/reference.js" });
vm.runInContext(fs.readFileSync(APP_JS, "utf8"), sandbox, { filename: "static/js/app.js" });

function run(code) { return vm.runInContext(code, sandbox); }
function plain(html) {
  return String(html).replace(/<[^>]*>/g, " ").replace(/&#39;/g, "'").replace(/&quot;/g, '"').replace(/&amp;/g, "&").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/\s+/g, " ");
}
function count(html, needle) { return String(html).split(needle).length - 1; }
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
  DB.reference = __k90Payload;
  var __modalHtml = "";
  var __modalClass = "";
  var __toast = null;
  openModal = function(html, cls) { __modalHtml = html; __modalClass = cls || ""; };
  showToast = function(msg, type) { __toast = { msg: msg, type: type || "" }; };
`);

// ---- Open default status tab ----
run("openReference();");
let modal = run("__modalHtml");
assertEqual(run("__modalClass"), "modal-panel--reference", "reference opens the reference modal panel class");
assert(modal.includes('<div class="m-title">Game Reference</div>'), "reference modal uses the clearer Game Reference title");
assert(modal.includes("data-tab=\"status\" aria-pressed=\"true\""), "status tab is active by default");
assert(!modal.includes('role="tab"') && modal.includes('class="ref-tabs" role="group"'), "tabs use pressed buttons, not partial tab roles");
assert(modal.includes("Status effects <span class=\"ref-tab-count\">225</span>"), "status tab shows 225");
assert(modal.includes("Family traits <span class=\"ref-tab-count\">39</span>"), "traits tab shows 39");
assert(modal.includes("Damage types <span class=\"ref-tab-count\">11</span>"), "damage tab shows 11");
assertEqual(count(modal, "ref-card--status"), 60, "status tab renders the first page of 60 status cards");
assert(modal.includes('data-act="reference-show-more"') && plain(modal).includes("Showing 60 of 225") && plain(modal).includes("Show more (165 more)"), "status tab offers Show more for the remaining cards");
const fullStatus = run("referenceState.limit = 9999; referenceBodyHtml()");
assertEqual(count(fullStatus, "ref-card--status"), 225, "raising the page limit renders all 225 status cards");
assertEqual(count(fullStatus, "ref-chip--hero"), 95, "95 status cards carry the Hero skill badge");
assert(!fullStatus.includes('data-act="reference-show-more"'), "no Show more button when every row is shown");
assertEqual(run("referenceShowMoreHtml(225, 60)"), '<div class="ref-more"><span class="ref-more-note">Showing 60 of 225</span><button type="button" class="btn sm ghost" data-act="reference-show-more">Show more (165 more)</button></div>', "Show more helper reports the shown and remaining counts");
assertEqual(run("referenceShowMoreHtml(10, 10)"), "", "Show more helper returns nothing when all rows fit");
run("referenceState.limit = REFERENCE_PAGE_SIZE;");
assert(modal.includes("ref-val\">N</span>"), "status template placeholder renders as highlighted N");
assert(plain(modal).includes("Attack Power: + N"), "attack power status template is present");
assert(plain(modal).includes("Fire Damage: + N"), "non-hero-skill local status entry is present");
assert(plain(modal).includes("Buffs 114") && plain(modal).includes("Debuffs 107") && plain(modal).includes("Crowd control 4") && plain(modal).includes("Hero skills 95"), "status filter chips show category and hero-skill counts");
assert(plain(modal).includes("Crowd-control immunity bits 12"), "status tab shows 12 crowd-control immunity bits");
assert(plain(modal).includes("Knockback bit 1") && plain(modal).includes("Taming bit 2048"), "crowd-control immunity rows show names and bits");
assert(plain(modal).includes("225 of 225"), "status count reads 225 of 225");
assert(plain(modal).includes("5 local status HUD keys have no English text"), "limits state the 5 untranslated HUD keys");
assert(plain(modal).includes("Max points: 150") && plain(modal).includes("maxing all traits costs 290"), "limits state local max and total cost");
assert(plain(modal).includes("not checked in game"), "limits state values are not checked in game");

// ---- Trait tab ----
run("openReference(\"traits\");");
modal = run("__modalHtml");
assert(modal.includes("data-tab=\"traits\" aria-pressed=\"true\""), "traits tab is active");
assertEqual(count(modal, "ref-card--trait"), 39, "traits tab renders 39 trait cards");
const traitText = plain(modal);
assert(traitText.includes("Attack Power Increase"), "trait name is rendered");
assert(traitText.includes("Attack Power +2") && traitText.includes("Attack Power +10"), "all trait level values are rendered");
assert(traitText.includes("Stage 1") && traitText.includes("1 point per level") && traitText.includes("5 points to max"), "trait meta shows stage and cost");
assert(traitText.includes("Defense Power +8") && traitText.includes("Defense Power +40"), "defense trait level values are rendered");
assert(traitText.includes("Critical +50") && traitText.includes("Critical +300"), "raw critical values are rendered without conversion");
assert(traitText.includes("150 Max points") && traitText.includes("290 Points to max all"), "trait stats show max and total cost");
assert(traitText.includes("39 of 39"), "trait count reads 39 of 39");
assert(traitText.includes("36 of 39 traits have the local requirement text (Lv. MAX of Family Attribute Stage {0} is required.)"), "requirement template note is rendered without a stage number");
assert(!/Family Attribute Stage \d/.test(traitText), "no invented requirement stage number is rendered");
assert(traitText.includes("Attack 14") && traitText.includes("Defense 14") && traitText.includes("Utility 11"), "trait filter chips show category counts");

// ---- Damage tab ----
run("openReference(\"damage\");");
modal = run("__modalHtml");
assert(modal.includes("data-tab=\"damage\" aria-pressed=\"true\""), "damage tab is active");
assertEqual(count(modal, "ref-card--damage"), 11, "damage tab renders 11 damage cards");
assertEqual(count(modal, "ref-attack-box"), 3, "damage tab renders 3 attack-type enum boxes");
const damageText = plain(modal);
assert(damageText.includes("Fire Damage + N") && damageText.includes("Fire Damage Resistance + N"), "fire damage and resistance labels render");
assert(damageText.includes("Lightning Damage + N") && damageText.includes("Psychic Damage + N"), "lightning and psychic labels render");
assert(damageText.includes("Melee Attack Power + N") && damageText.includes("Melee Defense + N"), "melee attack and defense labels render");
assert(damageText.includes("Damage to Boss + N") && damageText.includes("PvP Damage + N") && damageText.includes("Skill Damage + N"), "boss, PvP and skill labels render");
assert(damageText.includes("PvP Skill Damage + N") && damageText.includes("PvP Skill Damage Resistance + N"), "PvP Skill labels render");
assert(damageText.includes("Melee = 1") && damageText.includes("Heal = 4"), "character attack enum values render");
assert(damageText.includes("Melee = 0") && damageText.includes("Ranged = 2"), "monster attack enum values render");
assert(damageText.includes("Normal = 1") && damageText.includes("Skill = 2"), "skill attack enum values render");
assert(damageText.includes("11 of 11"), "damage count reads 11 of 11");

// ---- Filters and search helpers ----
run("referenceState = { tab: \"status\", filter: \"buff\", query: \"\" };");
let body = run("referenceBodyHtml()");
assertEqual(run("referenceCountText()"), "114 of 225", "buff filter count reads 114 of 225");
assertEqual(count(body, "ref-card--status"), 60, "buff filter pages the first 60 cards");
assert(body.includes('data-act="reference-show-more"') && plain(body).includes("Show more (54 more)"), "buff filter pages the rest behind Show more");
run("referenceState.limit = 9999;");
body = run("referenceBodyHtml()");
assertEqual(count(body, "ref-card--status"), 114, "raising the limit renders all 114 buff cards");
assert(!body.includes("Crowd-control immunity bits"), "buff filter hides the crowd-control block");
run("referenceState.filter = \"crowd_control\";");
body = run("referenceBodyHtml()");
assertEqual(count(body, "ref-card--status"), 4, "crowd-control filter renders 4 cards");
assert(body.includes("Crowd-control immunity bits"), "crowd-control filter shows the immunity block");
run("referenceState.filter = \"hero_skill\"; referenceState.limit = 9999;");
body = run("referenceBodyHtml()");
assertEqual(run("referenceCountText()"), "95 of 225", "hero-skill filter count reads 95 of 225");
assertEqual(count(body, "ref-card--status"), 95, "hero-skill filter renders 95 cards with a high limit");
assertEqual(count(body, "ref-chip--hero"), 95, "hero-skill filter cards all carry the badge");
assert(!body.includes("Crowd-control immunity bits"), "hero-skill filter hides the crowd-control block");
run("referenceState.filter = \"debuff\"; referenceState.query = \"attack\";");
body = run("referenceBodyHtml()");
const debuffAttack = run("referenceStatusRows(referenceData()).length");
assert(debuffAttack > 0 && debuffAttack < 107, "debuff search narrows results");
assertEqual(count(body, "ref-card--status"), debuffAttack, "debuff search count matches rendered cards");
assert(run("referenceBodyHtml()").includes("Attack Power: -"), "debuff search includes Attack Power debuff");
run("referenceState = { tab: \"status\", filter: \"all\", query: \"SKILL_HUD_BUFF_FIRE_ATK_IN_RATE\" };");
assertEqual(run("referenceStatusRows(referenceData()).length"), 1, "HUD key search returns one status row");
assertEqual(run("referenceStatusRows(referenceData())[0].hud_key"), "SKILL_HUD_BUFF_FIRE_ATK_IN_RATE", "HUD key search finds the expected row");
run("referenceState = { tab: \"status\", filter: \"all\", query: \"def_de def_de_rate\" };");
assertEqual(run("referenceStatusRows(referenceData()).length"), 1, "ability code search finds the two-code status row");
assertEqual(run("referenceStatusRows(referenceData())[0].hud_key"), "SKILL_HUD_BUFF_DEF_DE", "ability code search maps to its HUD key");
run("referenceState = { tab: \"status\", filter: \"all\", query: \"hero skill\" };");
assertEqual(run("referenceStatusRows(referenceData()).length"), 95, "hero skill search returns the 95 marked rows");

run("referenceState = { tab: \"status\", filter: \"all\", query: \"stun\" };");
body = run("referenceBodyHtml()");
assert(body.includes("Stun Immunity") && body.includes("Stun"), "status search matches Stun entries");
assert(body.includes("Crowd-control immunity bits"), "status search keeps matching crowd-control immunity rows");

run("referenceState = { tab: \"traits\", filter: \"attack\", query: \"\" };");
assertEqual(run("referenceTraitRows(referenceData()).length"), 14, "attack trait filter returns 14");
run("referenceState.query = \"psychic\";");
assertEqual(run("referenceTraitRows(referenceData()).length"), 1, "attack psychic search returns one trait");
assert(run("referenceTraitRows(referenceData())[0].name").includes("Psychic Damage Increase"), "psychic attack trait is found");
run("referenceState = { tab: \"traits\", filter: \"all\", query: \"stage 6\" };");
assertEqual(run("referenceTraitRows(referenceData()).length"), 7, "stage 6 search returns seven traits");
run("referenceState = { tab: \"traits\", filter: \"all\", query: \"critical damage\" };");
assert(run('referenceTraitRows(referenceData()).some((t) => t.index === 102002)'), "critical damage search finds the critical damage trait");

run("referenceState = { tab: \"damage\", filter: \"element\", query: \"\" };");
assertEqual(run("referenceDamageRows(referenceData()).length"), 4, "element damage filter returns four rows");
run("referenceState = { tab: \"damage\", filter: \"all\", query: \"lightning\" };");
body = run("referenceBodyHtml()");
assertEqual(run("referenceDamageRows(referenceData()).length"), 1, "lightning search returns one damage row");
assertEqual(run("referenceDamageRows(referenceData())[0].key"), "lightning", "lightning damage row is found");
assert(body.includes("Lightning Damage") && body.includes("Lightning Damage Resistance"), "lightning card labels are rendered");
run("referenceState = { tab: \"damage\", filter: \"all\", query: \"heal\" };");
body = run("referenceBodyHtml()");
assertEqual(run("referenceDamageRows(referenceData()).length"), 0, "heal is not a damage bonus row");
assert(body.includes("Heal = 4"), "heal search still finds the attack-type enum field");
assertEqual(count(body, "ref-card--damage"), 0, "heal search renders no damage cards");
run("referenceState = { tab: \"damage\", filter: \"all\", query: \"pvp\" };");
assertEqual(run("referenceDamageRows(referenceData()).length"), 2, "PvP search returns PvP and PvP Skill rows");
assert(run("referenceDamageRows(referenceData()).map((r) => r.key).join(\",\")") === "pvp,pvp_skill", "PvP search returns both PvP rows");
run("referenceState.query = \"pvp skill\";");
body = run("referenceBodyHtml()");
assertEqual(run("referenceDamageRows(referenceData()).length"), 1, "PvP Skill search returns one damage row");
assertEqual(run("referenceDamageRows(referenceData())[0].key"), "pvp_skill", "PvP Skill damage row is found");
assert(body.includes("PvP Skill Damage") && body.includes("PvP Skill Damage Resistance"), "PvP Skill card labels are rendered");
run("referenceState = { tab: \"damage\", filter: \"modifier\", query: \"\" };");
assertEqual(run("referenceDamageRows(referenceData()).length"), 4, "modifier damage filter returns four rows");

run("referenceState = { tab: \"status\", filter: \"all\", query: \"\" };");
const filters = run("referenceFiltersHtml()");
assert(filters.includes("data-act=\"reference-filter\" data-filter=\"all\" aria-pressed=\"true\""), "active filter chip is marked pressed");
assert(filters.includes("Buffs <span>114</span>") && filters.includes("Debuffs <span>107</span>") && filters.includes("Crowd control <span>4</span>") && filters.includes("Hero skills <span>95</span>"), "filter chips carry category and hero-skill counts");
const traitFilters = run("referenceState = { tab: \"traits\", filter: \"defense\", query: \"\" }; referenceFiltersHtml()");
assert(traitFilters.includes("data-filter=\"defense\" aria-pressed=\"true\""), "trait filter chip is marked pressed");
const damageFilters = run("referenceState = { tab: \"damage\", filter: \"element\", query: \"\" }; referenceFiltersHtml()");
assert(damageFilters.includes("Element <span>4</span>") && damageFilters.includes("Target or source <span>4</span>"), "damage filter chips carry group counts");

// ---- Escaping ----
const tpl = run("refTemplateHtml(\"A < B +{0}\")");
assert(tpl.includes("A &lt; B +<span class=\"ref-val\">N</span>"), "template text is escaped before adding the value span");

// ---- Paging resets on open, tab, filter and query changes ----
run('referenceState = { tab: "status", filter: "buff", query: "attack", limit: 9999 };');
run('setReferenceTab("traits");');
assertEqual(run("referenceState.limit"), 60, "changing the reference tab resets paging to the first page");
assertEqual(run("referenceState.query"), "", "changing the reference tab clears the query");
run('referenceState.limit = 9999; setReferenceFilter("defense");');
assertEqual(run("referenceState.limit"), 60, "changing the reference filter resets paging");
run('referenceState.limit = 9999; filterReferenceSearch("power");');
assertEqual(run("referenceState.limit"), 60, "changing the reference search resets paging");
run('referenceState.limit = 9999; referenceState.tab = "damage"; openReference("status");');
assertEqual(run("referenceState.limit"), 60, "opening Game Reference resets paging");
assertEqual(run("referenceState.filter"), "all", "opening Game Reference resets the filter");
assertEqual(run("referenceState.query"), "", "opening Game Reference clears the query");

// ---- Missing data ----
run(`
  DB.reference = null;
  referenceState = { tab: "status", filter: "all", query: "" };
  __modalHtml = "NONE";
  __toast = null;
  openReference();
`);
assertEqual(run("__modalHtml"), "NONE", "missing reference data does not open the modal");
const missingToast = run("__toast");
assert(missingToast && missingToast.type === "warn" && missingToast.msg.includes("Game Reference data is not loaded"), "missing reference data shows a warning toast");
run("DB.reference = __k90Payload;");

if (failed) {
  console.error(`${failed} failed, ${passed} passed`);
  process.exit(1);
}
console.log(`${passed} reference UI checks passed`);
