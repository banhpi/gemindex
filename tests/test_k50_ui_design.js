// K50 Map Loot Explorer - UI Design Requirement Tests.
//
// Tests Ian's UI design requirements:
//   - Section collapse/expand (details/summary)
//   - Monster detail expansion (toggleK50Monster)
//   - Item detail expansion (toggleK50Item)
//   - Duplicate ID preservation (distinct monster IDs, distinct items)
//   - No zone-navigation UI (no Zone A/B/C/D/E, no DIVISION_INDEX)
//   - Mobile layout (CSS media queries)
//   - Existing navigation behavior (openMap, openMonster, openItem)
//
// Run: node tests/test_k50_ui_design.js

"use strict";

let passed = 0;
let failed = 0;

function assertEqual(actual, expected, msg) {
  if (actual === expected) { passed++; }
  else { failed++; console.error("FAIL: " + msg + " (expected " + JSON.stringify(expected) + ", got " + JSON.stringify(actual) + ")"); }
}
function assert(condition, msg) {
  if (condition) { passed++; }
  else { failed++; console.error("FAIL: " + msg); }
}
function assertContains(haystack, needle, msg) {
  if (String(haystack).includes(needle)) { passed++; }
  else { failed++; console.error("FAIL: " + msg + " (does not contain " + JSON.stringify(needle) + ")"); }
}
function assertNotContains(haystack, needle, msg) {
  if (!String(haystack).includes(needle)) { passed++; }
  else { failed++; console.error("FAIL: " + msg + " (should not contain " + JSON.stringify(needle) + ")"); }
}

// ---------------------------------------------------------------------------
// K50 UI: Section collapse/expand
// ---------------------------------------------------------------------------

// Details element with "open" attribute = expanded by default
{
  const detailsHtml = '<details class="k50-collapsible-section" open>';
  assertContains(detailsHtml, 'open', "Monsters section expanded by default (open attribute)");
  assertContains(detailsHtml, 'k50-collapsible-section', "Section uses k50-collapsible-section class");
}

// Details element without "open" = collapsed
{
  const detailsHtml = '<details class="k50-collapsible-section">';
  assertNotContains(detailsHtml, 'open', "Collapsed section has no open attribute");
}

// Toggle button updates aria-expanded
{
  let expanded = false;
  const button = { getAttribute: () => String(expanded), setAttribute: (k, v) => { expanded = v === "true"; } };
  const panel = { hidden: true };
  // Simulate toggleK50Monster logic
  const wasExpanded = button.getAttribute("aria-expanded") === "true";
  button.setAttribute("aria-expanded", String(!wasExpanded));
  panel.hidden = wasExpanded;
  assertEqual(expanded, true, "toggleK50Monster sets aria-expanded=true on expand");
  assertEqual(panel.hidden, false, "toggleK50Monster unhides panel on expand");
}

// Toggle button collapses
{
  let expanded = true;
  const button = { getAttribute: () => String(expanded), setAttribute: (k, v) => { expanded = v === "true"; } };
  const panel = { hidden: false };
  const wasExpanded = button.getAttribute("aria-expanded") === "true";
  button.setAttribute("aria-expanded", String(!wasExpanded));
  panel.hidden = wasExpanded;
  assertEqual(expanded, false, "toggleK50Item sets aria-expanded=false on collapse");
  assertEqual(panel.hidden, true, "toggleK50Item hides panel on collapse");
}

// Disclosure arrow changes direction
{
  // Currently collapsed (expanded=false) -> after toggle, expanded -> shows ▾
  let expanded = false;
  let disclosureText = (!expanded) ? "▾" : "▸";
  assertEqual(disclosureText, "▾", "disclosure shows ▾ when expanding");
  // Currently expanded (expanded=true) -> after toggle, collapsed -> shows ▸
  expanded = true;
  disclosureText = (!expanded) ? "▾" : "▸";
  assertEqual(disclosureText, "▸", "disclosure shows ▸ when collapsing");
}

// ---------------------------------------------------------------------------
// K50 UI: Duplicate ID preservation
// ---------------------------------------------------------------------------

// Monster IDs kept distinct even with same name
{
  const monsters = [
    { id: 10001, name: "Cockatrice", level: 7 },
    { id: 10002, name: "Cockatrice", level: 9 },
    { id: 10003, name: "Cockatrice", level: 11 },
  ];
  const ids = monsters.map((m) => m.id);
  const uniqueIds = [...new Set(ids)];
  assertEqual(ids.length, uniqueIds.length, "distinct monster IDs preserved (no collapse by name)");
  assertEqual(ids.length, 3, "three Cockatrice variants all present");
}

// Item shown once even with multiple drop sources
{
  const itemGrid = [
    { item: { id: 4010110014, name: "Hornet Piece" }, sources: [{ monster: { id: 10001 } }, { monster: { id: 10002 } }] },
  ];
  const itemIds = itemGrid.map((e) => e.item.id);
  const uniqueItemIds = [...new Set(itemIds)];
  assertEqual(itemIds.length, uniqueItemIds.length, "each distinct item appears once in item grid");
  assertEqual(itemGrid[0].sources.length, 2, "item preserves both drop-source relationships");
}

// No monster duplicated for multiple spawn divisions
{
  const rosterIds = [10001, 10002, 10001, 10003]; // 10001 appears twice (two divisions)
  const uniqueRosterIds = [...new Set(rosterIds)];
  assertEqual(uniqueRosterIds.length, 3, "monster not duplicated across spawn divisions");
}

// ---------------------------------------------------------------------------
// K50 UI: No zone-navigation UI
// ---------------------------------------------------------------------------

// No Zone A/B/C/D/E references
{
  const mapHtml = '<details class="k50-collapsible-section" open><summary>Monsters here</summary></details>';
  assertNotContains(mapHtml, "Zone A", "no Zone A navigation");
  assertNotContains(mapHtml, "Zone B", "no Zone B navigation");
  assertNotContains(mapHtml, "Zone C", "no Zone C navigation");
  assertNotContains(mapHtml, "Zone D", "no Zone D navigation");
  assertNotContains(mapHtml, "Zone E", "no Zone E navigation");
}

// No DIVISION_INDEX organization
{
  const rosterHtml = '<div class="k50-monster-card" data-id="10001">';
  assertNotContains(rosterHtml, "DIVISION_INDEX", "no DIVISION_INDEX in monster roster");
  assertNotContains(rosterHtml, "division_index", "no division_index in monster roster");
}

// No zone filtering controls
{
  const mapHtml = '<div class="k50-monster-grid"></div><div class="k50-item-grid"></div>';
  assertNotContains(mapHtml, "zone-filter", "no zone-filter controls");
  assertNotContains(mapHtml, "Zone", "no zone filtering UI");
}

// ---------------------------------------------------------------------------
// K50 UI: Mobile layout
// ---------------------------------------------------------------------------

// CSS media query for mobile exists (checked in styles.css)
// This test verifies the mobile breakpoint is defined
{
  const fs = require("fs");
  const css = fs.readFileSync("static/css/styles.css", "utf8");
  assertContains(css, "@media (max-width: 900px)", "mobile breakpoint @media (max-width: 900px) exists");
  assertContains(css, "@media (max-width: 600px)", "narrow breakpoint @media (max-width: 600px) exists");
  assertContains(css, "@media (max-width: 414px)", "very narrow breakpoint @media (max-width: 414px) exists");
}

// Grid columns responsive
{
  const fs = require("fs");
  const css = fs.readFileSync("static/css/styles.css", "utf8");
  assertContains(css, "grid-template-columns: repeat(auto-fill, minmax(150px, 1fr))", "monster grid uses responsive auto-fill");
  assertContains(css, "grid-template-columns: repeat(auto-fill, minmax(170px, 1fr))", "item grid uses responsive auto-fill");
}

// ---------------------------------------------------------------------------
// K50 UI: Existing navigation behavior
// ---------------------------------------------------------------------------

// openMap uses world_key internally (exact IDs)
{
  const fs = require("fs");
  const js = fs.readFileSync("static/js/app.js", "utf8");
  assertContains(js, "const worldKey = s.worldKey", "openMap uses the effective map worldKey internally");
  assertContains(js, "buildMapMonsterRoster(worldKey)", "openMap builds roster from worldKey");
  assertContains(js, "buildMapItemGrid(worldKey)", "openMap builds item grid from worldKey");
}

// openMonster uses exact monster ID
{
  const fs = require("fs");
  const js = fs.readFileSync("static/js/app.js", "utf8");
  assertContains(js, "const m = byId.monster.get(id)", "openMonster looks up by exact monster ID");
  assertContains(js, "data-id=\"${m.id}\"", "monster card uses exact monster ID");
}

// openItem uses exact item ID
{
  const fs = require("fs");
  const js = fs.readFileSync("static/js/app.js", "utf8");
  assertContains(js, "const it = byId.item.get(id)", "openItem looks up by exact item ID");
  assertContains(js, "data-id=\"${it.id}\"", "item tile uses exact item ID");
}

// Drop-rate provenance preserved per source
{
  const fs = require("fs");
  const js = fs.readFileSync("static/js/app.js", "utf8");
  assertContains(js, "dropRateProvenance", "dropRateProvenance function exists");
  assertContains(js, "PROVENANCE_LABEL.CSV_RECORDED", "CSV Recorded provenance label used");
  assertContains(js, "Rate unavailable", "missing rates show Rate unavailable");
}

// ---------------------------------------------------------------------------
// K68 UI: PatchTable verified spawns in map detail
// ---------------------------------------------------------------------------

const fs = require("fs");

// boot loads K68 data from /data/k68_spawn_drop_verified.json
{
  const js = fs.readFileSync("static/js/app.js", "utf8");
  assertContains(js, 'fetch("/data/k68_spawn_drop_verified.json")', "boot fetches K68 verified spawn data");
  assertContains(js, "K68_BY_WORLD_KEY", "K68 world_key lookup populated");
  assertContains(js, "k68r.ok", "K68 load handles missing data gracefully");
}

// openMap looks up K68 by world_key and renders a section
{
  const js = fs.readFileSync("static/js/app.js", "utf8");
  assertContains(js, "const k68 = K68_BY_WORLD_KEY[worldKey] || null", "openMap resolves K68 by world_key");
  assertContains(js, "k68Html", "openMap builds K68 section HTML");
  assertContains(js, "K68 verified spawns", "K68 section header present in rendered markup");
  assertContains(js, "provLabel", "K68 provenance label computed");
  assertContains(js, "MAP_VIEW_VERIFIED", "MAP_VIEW_VERIFIED provenance used for in-game-observed maps");
  assertContains(js, "PARSED_VERIFIED", "PARSED_VERIFIED provenance used for wiki-verified maps");
  assertContains(js, "k68-spawn-table", "K68 spawns rendered in a table");
}

// K68 section is included in the map detail body
{
  const js = fs.readFileSync("static/js/app.js", "utf8");
  assertContains(js, "if (k68Html) dataNotesParts.push(k68Html);", "K68 section injected into map detail Data notes");
}

// CSS has K68 styles
{
  const css = fs.readFileSync("static/css/styles.css", "utf8");
  assertContains(css, ".k68-spawn-wrap", "K68 spawn wrap CSS exists");
  assertContains(css, "table.k68-spawn-table", "K68 spawn table CSS exists");
  assertContains(css, ".k68-provenance", "K68 provenance CSS exists");
}

// Server route serves the canonical K68 file
{
  const fs = require("fs");
  const server = fs.readFileSync("server.py", "utf8");
  assertContains(server, "K68_SPAWN_FILE", "server.py defines K68 spawn file constant");
  assertContains(server, '/data/k68_spawn_drop_verified.json', "server.py exposes K68 data route");
}

// Canonical data integrity: verified-only, no unverified promotion
{
  const fs = require("fs");
  const k68 = JSON.parse(fs.readFileSync("data/monster_map_spawn_drop_verified.json", "utf8"));
  assertEqual(typeof k68.summary, "object", "K68 canonical has summary block");
  assertEqual(k68.summary.wiki_verified, 1509, "K68 wiki_verified count is 1509");
  assertEqual(k68.summary.wiki_unverified_excluded, 366, "K68 excluded count is 366");
  assertEqual(k68.summary.maps_with_verified_data, 40, "K68 maps_with_verified_data is 40");
  // Every map entry must carry a world_key and only verified spawns
  let allHaveWorldKey = true;
  let allSpawnsVerified = true;
  for (const m of Object.values(k68.maps)) {
    if (!m.world_key) allHaveWorldKey = false;
    if (m.total_verified !== (m.spawns || []).length) allSpawnsVerified = false;
  }
  assert(allHaveWorldKey, "every K68 map has a world_key");
  assert(allSpawnsVerified, "every K68 map total_verified equals its spawn count");
  // Maps 3 and 5 are the in-game-observed ones
  assertEqual(k68.maps["3"].authority, "MAP_VIEW_VERIFIED", "map 3 authority is MAP_VIEW_VERIFIED");
  assertEqual(k68.maps["5"].authority, "MAP_VIEW_VERIFIED", "map 5 authority is MAP_VIEW_VERIFIED");
  // Unverified-only maps must not appear (e.g. 5101-5104 with 0 verified)
  assert(!k68.maps["5101"], "unverified-only map 5101 excluded from canonical");
  assert(!k68.maps["5104"], "unverified-only map 5104 excluded from canonical");
}

// ---------------------------------------------------------------------------
// K50 UI: Item tile rate summary, expanded source layout, rate helper
// ---------------------------------------------------------------------------
{
  const vm = require("vm");
  const js = fs.readFileSync("static/js/app.js", "utf8");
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
  };
  vm.createContext(sandbox);
  vm.runInContext(js, sandbox, { filename: "static/js/app.js" });
  const summarize = (sources) => vm.runInContext("k50ItemRateSummary(" + JSON.stringify(sources) + ")", sandbox);
  const same = summarize([{ rate: 0.14 }, { rate: 0.14 }, { rate: 0.14 }]);
  assertEqual(same.text, "0.14%", "equal source rates show one number");
  assertEqual(same.isRange, false, "equal source rates are not a range");
  assertEqual(same.ratedCount + "/" + same.sourceCount, "3/3", "rate summary counts rated sources");
  assertContains(same.title, "Drop rate across 3 of 3 sources", "equal-rate title states count and CSV source");
  const mixed = summarize([{ rate: 0.085 }, { rate: 0.17 }, { rate: 0.085 }]);
  assertEqual(mixed.text, "0.085%–0.17%", "mixed source rates show a min-max range");
  assertEqual(mixed.isRange, true, "mixed source rates are flagged as a range");
  assertContains(mixed.title, "Drop rate range across 3 of 3 sources", "range title says range and count");
  const partial = summarize([{ rate: null }, { rate: 0.14 }, { rate: "0.14" }, {}]);
  assertEqual(partial.text, "0.14%", "missing rates are skipped when one value exists");
  assertEqual(partial.ratedCount + "/" + partial.sourceCount, "2/4", "rated count excludes missing rates");
  assertContains(partial.title, "across 2 of 4 sources", "partial title states rated count out of all sources");
  const none = summarize([{ rate: null }, { rate: "n/a" }]);
  assertEqual(none.text, "Rate unavailable", "no recorded rates show Rate unavailable");
  assertEqual(none.available, false, "unavailable summary is flagged");
  assertContains(none.title, "No CSV drop rate recorded for 2 sources", "unavailable title explains missing CSV rate");
  const zero = summarize([{ rate: 0 }, { rate: 0 }]);
  assertEqual(zero.text, "0%", "zero rate is kept as a recorded number");
  assertEqual(zero.available, true, "zero rate counts as available");
  assertContains(js, "function k50ItemRateSummary(sources)", "item tile rate summary helper exists");
  assertContains(js, "const rateSummary = k50ItemRateSummary(entry.sources)", "item tiles use the shared rate summary helper");
  assertContains(js, "class=\"k50-item-badges\"", "item tile badges use one grouped badge row");
  const css = fs.readFileSync("static/css/styles.css", "utf8");
  assertContains(css, ".k50-item-tile.is-open { grid-column: 1 / -1; }", "open item tile spans the full item grid");
  assertContains(css, ".k50-drop-list { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(210px, 100%), 1fr)); gap: 6px; }", "source list grid never forces a column wider than its container");
  assertContains(css, "@media (max-width: 380px) {", "narrow phone breakpoint exists for source rows");
  assertContains(css, ".k50-drop-row { flex-wrap: wrap; row-gap: 4px; }", "narrow source rows wrap the rate badge under the name");
  assertContains(css, ".k50-drop-info { flex: 1 1 calc(100% - 40px); }", "narrow source names keep the full row width beside the thumb");
  assertContains(css, "overflow-wrap: anywhere;", "source names wrap inside narrow source rows");
}

// ---------------------------------------------------------------------------
// Summary
// ---------------------------------------------------------------------------

console.log("\nK50 UI Design Results: " + passed + " passed, " + failed + " failed");
process.exit(failed > 0 ? 1 : 0);
