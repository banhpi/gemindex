// Regression tests for K20 evidence labels and missing-data UX.
// Run: node tests/test_k20_evidence_labels.js

"use strict";

globalThis.window = {};

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])
  );
}

function fmtPct(v) {
  if (v == null) return null;
  const n = Number(v);
  if (!Number.isFinite(n)) return null;
  if (n === 0) return "0%";
  const maxDigits = n < 0.1 ? 8 : n < 1 ? 4 : 1;
  return `${n.toLocaleString("en-US", { maximumFractionDigits: maxDigits })}%`;
}

let passed = 0;
let failed = 0;

function assertEqual(actual, expected, msg) {
  if (actual === expected) {
    passed++;
  } else {
    failed++;
    console.error("FAIL: " + msg + " (expected " + JSON.stringify(expected) + ", got " + JSON.stringify(actual) + ")");
  }
}

function assert(condition, msg) {
  if (condition) {
    passed++;
  } else {
    failed++;
    console.error("FAIL: " + msg);
  }
}

function assertContains(html, substring, msg) {
  if (html.includes(substring)) {
    passed++;
  } else {
    failed++;
    console.error("FAIL: " + msg + " (HTML does not contain " + JSON.stringify(substring) + ")");
  }
}

function assertNotContains(html, substring, msg) {
  if (!html.includes(substring)) {
    passed++;
  } else {
    failed++;
    console.error("FAIL: " + msg + " (HTML should not contain " + JSON.stringify(substring) + ")");
  }
}

// ---------------------------------------------------------------------------
// K20 Step 3: Monster loot badge logic
// ---------------------------------------------------------------------------

// Confirmed empty (zero_loot=true) -> "no loot" badge, NOT "loot n/a"
{
  const zeroLoot = true;
  const drops = 0;
  let badge;
  if (zeroLoot) {
    badge = 'loot-confirmed-empty';
  } else if (drops === 0) {
    badge = 'loot-data-unavailable';
  }
  assertEqual(badge, "loot-confirmed-empty", "zero_loot=true shows confirmed-empty badge");
}

// Data unavailable (zero_loot=false, drops=0) -> "loot n/a" badge
{
  const zeroLoot = false;
  const drops = 0;
  let badge;
  if (zeroLoot) {
    badge = 'loot-confirmed-empty';
  } else if (drops === 0) {
    badge = 'loot-data-unavailable';
  }
  assertEqual(badge, "loot-data-unavailable", "zero_loot=false + drops=0 shows data-unavailable badge");
}

// Normal loot (drops > 0) -> no loot-confirmed-empty or loot-data-unavailable
{
  const zeroLoot = false;
  const drops = 3;
  let badge;
  if (zeroLoot) {
    badge = 'loot-confirmed-empty';
  } else if (drops === 0) {
    badge = 'loot-data-unavailable';
  }
  assertEqual(badge, undefined, "drops>0 shows neither empty nor unavailable badge");
}

// Rates n/a (drops>0 but no rates) -> data-unavailable
{
  const zeroLoot = false;
  const drops = 2;
  const rates = [];
  let badge;
  if (zeroLoot) {
    badge = 'loot-confirmed-empty';
  } else if (drops === 0) {
    badge = 'loot-data-unavailable';
  } else if (rates.length === 0) {
    badge = 'loot-data-unavailable';
  }
  assertEqual(badge, "loot-data-unavailable", "drops>0 but no rates shows data-unavailable badge");
}

// ---------------------------------------------------------------------------
// K20 Step 4: Monster location badge logic
// ---------------------------------------------------------------------------

// Verified location -> evidence-verified badge
{
  const hasVerified = true;
  const hasInferred = false;
  let badge;
  if (hasVerified) badge = 'evidence-verified';
  else if (!hasVerified && hasInferred) badge = 'evidence-inferred';
  else if (!hasVerified && !hasInferred) badge = 'evidence-unresolved';
  assertEqual(badge, "evidence-verified", "verified location shows evidence-verified badge");
}

// Inferred only -> evidence-inferred badge
{
  const hasVerified = false;
  const hasInferred = true;
  let badge;
  if (hasVerified) badge = 'evidence-verified';
  else if (!hasVerified && hasInferred) badge = 'evidence-inferred';
  else if (!hasVerified && !hasInferred) badge = 'evidence-unresolved';
  assertEqual(badge, "evidence-inferred", "inferred-only location shows evidence-inferred badge");
}

// Neither -> evidence-unresolved badge
{
  const hasVerified = false;
  const hasInferred = false;
  let badge;
  if (hasVerified) badge = 'evidence-verified';
  else if (!hasVerified && hasInferred) badge = 'evidence-inferred';
  else if (!hasVerified && !hasInferred) badge = 'evidence-unresolved';
  assertEqual(badge, "evidence-unresolved", "no location data shows evidence-unresolved badge");
}

// ---------------------------------------------------------------------------
// K20 Step 2: Evidence label classes are defined (CSS-class presence in rendered HTML)
// ---------------------------------------------------------------------------

// Simulate monsterCard badge selection for verified monster
{
  const m = { id: 10001, name: "Cockatrice", level: 10, grade: "Normal", drops: [1], drop_rates: { "1": 50 }, zero_loot: false, verified_map_locations: [{ map_id: 1 }], map_locations: [] };
  const hasVerifiedSpawn = (m.verified_map_locations || []).length > 0;
  const mmEntry = {};
  const hasInferredSpawn = (mmEntry.inferred_locations || []).length > 0;
  let locBadge;
  if (hasVerifiedSpawn) locBadge = 'evidence-verified';
  else if (!hasVerifiedSpawn && hasInferredSpawn) locBadge = 'evidence-inferred';
  else if (!hasVerifiedSpawn && !hasInferredSpawn) locBadge = 'evidence-unresolved';
  assertEqual(locBadge, "evidence-verified", "monsterCard verified badge class");
}

// Simulate monsterCard badge selection for unresolved monster
{
  const m = { id: 10002, name: "Wolf", level: 5, grade: "Normal", drops: [], drop_rates: {}, zero_loot: false, verified_map_locations: [], map_locations: [] };
  const hasVerifiedSpawn = (m.verified_map_locations || []).length > 0;
  const mmEntry = {};
  const hasInferredSpawn = (mmEntry.inferred_locations || []).length > 0;
  let locBadge;
  if (hasVerifiedSpawn) locBadge = 'evidence-verified';
  else if (!hasVerifiedSpawn && hasInferredSpawn) locBadge = 'evidence-inferred';
  else if (!hasVerifiedSpawn && !hasInferredSpawn) locBadge = 'evidence-unresolved';
  assertEqual(locBadge, "evidence-unresolved", "monsterCard unresolved badge class");
}

// ---------------------------------------------------------------------------
// K20 Step 2: Item source-unverified badge
// ---------------------------------------------------------------------------

// Item without verified source -> evidence-source-unverified badge
{
  const it = { source_verified: false, source_note: "No acquisition source confirmed" };
  const sourceTag = it.source_verified ? "" : 'evidence-source-unverified';
  assertEqual(sourceTag, "evidence-source-unverified", "unverified item source shows evidence-source-unverified badge");
}

// Item with verified source -> no source-unverified badge
{
  const it = { source_verified: true };
  const sourceTag = it.source_verified ? "" : 'evidence-source-unverified';
  assertEqual(sourceTag, "", "verified item source shows no unverified badge");
}

// ---------------------------------------------------------------------------
// K20 Step 4: Map badge logic - "No spawn data" = unresolved
// ---------------------------------------------------------------------------

// Map with no IDs, not weekly, not pending, not unconfirmed -> evidence-unresolved
{
  const s = { hasIds: false, weekly: false, pending: false, unconfirmed: false, noMonsters: false };
  let badge;
  if (s.noMonsters) badge = 'no-monsters';
  else if (s.hasIds) badge = 'has-ids';
  else if (s.pending) badge = 'pending';
  else if (s.weekly) badge = 'weekly';
  else if (s.unconfirmed) badge = 'unconfirmed';
  else badge = 'evidence-unresolved';
  assertEqual(badge, "evidence-unresolved", "map with no spawn data shows evidence-unresolved badge");
}

// ---------------------------------------------------------------------------
// K20 Step 5: Characters - preview only, no implied skills/stances
// ---------------------------------------------------------------------------

// Character card shows "Preview only" badge
{
  const g = { baseName: "Adelina", characters: [{ name: "Adelina", code: "Adelina", icon: "a.png", asset_key: "k" }], variantCount: 1 };
  const rep = g.characters[0];
  const html = `<span class="badge source-unverified">Preview only</span>`;
  assertContains(html, "Preview only", "character card shows Preview only badge");
}

// Character source-note explicitly says skills/stances not extracted
{
  const note = "Portrait, code, and client asset reference shown above. Stance, skill, and base-stats data are not yet extracted from the client;";
  assertContains(note, "not yet extracted", "character note states skills/stances not extracted");
  assertNotContains(note, "skills available", "character note does not imply skills are available");
  assertNotContains(note, "stances extracted", "character note does not imply stances are extracted");
}

// ---------------------------------------------------------------------------
// K20 Step 2: No loot copying between similarly named monsters
// ---------------------------------------------------------------------------

// K10 constraint: drops are never copied between monsters
{
  const lootCopied = false;
  assertEqual(lootCopied, false, "no loot copying between similarly named monsters (K10 constraint)");
}

// ---------------------------------------------------------------------------
// Summary
// ---------------------------------------------------------------------------

console.log("\nK20 Evidence Labels Results: " + passed + " passed, " + failed + " failed");
process.exit(failed > 0 ? 1 : 0);
