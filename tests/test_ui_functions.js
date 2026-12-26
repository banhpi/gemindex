// Regression tests for pure UI functions extracted from static/js/app.js
// Run: node tests/test_ui_functions.js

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

function baseCharName(name) {
  return String(name).replace(/\s+\d+$/, "");
}

function isCurrentFieldBoss(id) {
  if (id == null || !window.__monsterProfiles) return false;
  const p = window.__monsterProfiles[String(id)];
  const grade = p && String(p.grade == null ? "" : p.grade).trim().toLowerCase().replace(/[^a-z0-9]+/g, "");
  return grade === "fieldboss";
}

function isUnreleasedMonster(m) {
  return m != null && Number(m.level) > 80 && !isCurrentFieldBoss(m.id);
}

function isUnreleasedItem(it) {
  const drops = it.drops_from || [];
  if (!drops.length) return false;
  return drops.every((d) => d.level != null && Number(d.level) > 80 && !isCurrentFieldBoss(d.id));
}

function mapVariantLabel(map) {
  const meta = {};
  if (meta.variant) return esc(meta.variant);
  const name = map.name_en || map.name || "";
  const area = map.area_en || map.area || "";
  if (!window.__DUPLICATE_MAP_NAMES || !window.__DUPLICATE_MAP_NAMES.has(name)) return "";
  if (area && area !== name) return esc(area);
  const wk = map.world_key || "";
  const tail = wk.replace(/^WORLD_/, "").replace(/_0\d*$/, "").replace(/_/g, " ");
  return tail ? esc(tail) : "";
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

// ---- esc() ----
assertEqual(esc("Hello"), "Hello", "esc plain text");
assertEqual(esc("A&B"), "A&amp;B", "esc ampersand");
assertEqual(esc("<script>"), "&lt;script&gt;", "esc angle brackets");
assertEqual(esc('"quoted"'), "&quot;quoted&quot;", "esc double quotes");
assertEqual(esc("it's"), "it&#39;s", "esc single quote");
assertEqual(esc(null), "", "esc null");
assertEqual(esc(undefined), "", "esc undefined");
assertEqual(esc(42), "42", "esc number");

// ---- fmtPct() ----
assertEqual(fmtPct(null), null, "fmtPct null");
assertEqual(fmtPct(undefined), null, "fmtPct undefined");
assertEqual(fmtPct(0), "0%", "fmtPct zero");
assertEqual(fmtPct(50), "50%", "fmtPct 50");
assertEqual(fmtPct(100), "100%", "fmtPct 100");
assertEqual(fmtPct(0.5), "0.5%", "fmtPct 0.5");
assertEqual(fmtPct(0.05), "0.05%", "fmtPct 0.05");
assertEqual(fmtPct(0.005), "0.005%", "fmtPct 0.005");
assertEqual(fmtPct(0.0005), "0.0005%", "fmtPct 0.0005");
assertEqual(fmtPct("abc"), null, "fmtPct non-numeric string");

// ---- baseCharName() ----
assertEqual(baseCharName("Adelina"), "Adelina", "baseCharName no suffix");
assertEqual(baseCharName("Adelina 2"), "Adelina", "baseCharName trailing 2");
assertEqual(baseCharName("Adelina 10"), "Adelina", "baseCharName trailing 10");
assertEqual(baseCharName("Hellgate Crocker"), "Hellgate Crocker", "baseCharName multi-word no suffix");
assertEqual(baseCharName("Adelina 2 3"), "Adelina 2", "baseCharName only trailing digits stripped");

// ---- isUnreleasedMonster() ----
window.__monsterProfiles = {
  "220022": { grade: "Field Boss" },
  "220001": { grade: "Field Boss" },
  "10452": { grade: "Normal" },
};
assertEqual(isUnreleasedMonster(null), false, "isUnreleasedMonster null");
assertEqual(isUnreleasedMonster({ level: 80 }), false, "isUnreleasedMonster level 80");
assertEqual(isUnreleasedMonster({ level: 81 }), true, "isUnreleasedMonster level 81");
assertEqual(isUnreleasedMonster({ level: "85" }), true, "isUnreleasedMonster string level 85");
assertEqual(isUnreleasedMonster({ level: 1 }), false, "isUnreleasedMonster level 1");
assertEqual(isUnreleasedMonster({ id: 220022, level: 90, grade: "Field Boss" }), false, "isUnreleasedMonster current K83 Field Boss is live content");
assertEqual(isUnreleasedMonster({ id: 220014, level: 100, grade: "Field Boss" }), true, "isUnreleasedMonster legacy dataset-only Field Boss stays future content");
assertEqual(isUnreleasedMonster({ id: 10452, level: 90, grade: "Normal" }), true, "isUnreleasedMonster Lv 90 Normal stays future content");

// ---- isUnreleasedItem() ----
assertEqual(isUnreleasedItem({ drops_from: [] }), false, "isUnreleasedItem no drops");
assertEqual(isUnreleasedItem({ drops_from: [{ level: 80 }] }), false, "isUnreleasedItem level 80 drop");
assertEqual(isUnreleasedItem({ drops_from: [{ level: 81 }] }), true, "isUnreleasedItem level 81 drop");
assertEqual(isUnreleasedItem({ drops_from: [{ level: 81 }, { level: 85 }] }), true, "isUnreleasedItem all drops >80");
assertEqual(isUnreleasedItem({ drops_from: [{ level: 81 }, { level: 80 }] }), false, "isUnreleasedItem mixed drops");
assertEqual(isUnreleasedItem({ drops_from: [{ name: "Ghost" }] }), false, "isUnreleasedItem no level field");
assertEqual(isUnreleasedItem({ drops_from: [{ id: 220022, level: 90, grade: "Field Boss" }] }), false, "isUnreleasedItem current Field Boss source is live content");
assertEqual(isUnreleasedItem({ drops_from: [{ id: 220014, level: 100, grade: "Field Boss" }] }), true, "isUnreleasedItem legacy Field Boss source stays future content");
assertEqual(isUnreleasedItem({ drops_from: [{ id: 10452, level: 90, grade: "Normal" }] }), true, "isUnreleasedItem Normal Lv 90 source stays future content");

// ---- mapVariantLabel() ----
window.__DUPLICATE_MAP_NAMES = new Set(["Auch City", "Plain of Vanhil"]);
assertEqual(mapVariantLabel({ name_en: "Unique Map", area_en: "Somewhere", world_key: "WORLD_UNIQUE_01" }), "", "mapVariantLabel non-duplicate name");
assertEqual(mapVariantLabel({ name_en: "Auch City", area_en: "Ainfield", world_key: "WORLD_AUCHCITY_01" }), "Ainfield", "mapVariantLabel duplicate name with different area");
assertEqual(mapVariantLabel({ name_en: "Plain of Vanhil", area_en: "Plain of Vanhil", world_key: "WORLD_VANHIL_01" }), "VANHIL", "mapVariantLabel duplicate name same area tail from world_key");

// ---- dedupeMonsters() ----
function dedupeMonsters(DB) {
  const groups = new Map();
  for (const m of DB.monsters) {
    if (!m.name) continue;
    const hasVerifiedLocations = (m.verified_map_locations || []).length > 0;
    const key = m.name + "|" + m.level + "|" + m.grade + (hasVerifiedLocations ? "|verified:" + m.id : "");
    let g = groups.get(key);
    if (!g) {
      g = { rep: m, drops: new Set(m.drops || []), rates: Object.fromEntries(Object.entries(m.drop_rates || {}).map(([id, rate]) => [String(id), rate])), locs: new Set((m.map_locations || []).map(String)), verifiedLocations: new Map() };
      groups.set(key, g);
    } else {
      (m.drops || []).forEach((iid) => g.drops.add(iid));
      if (m.drop_rates) { for (const [k, v] of Object.entries(m.drop_rates)) { const kk = String(k); if (g.rates[kk] == null || v > g.rates[kk]) g.rates[kk] = v; } }
      (m.map_locations || []).forEach((l) => g.locs.add(String(l)));
      if ((m.drops || []).length > (g.rep.drops || []).length) g.rep = m;
    }
    (m.verified_map_locations || []).forEach((loc) => { g.verifiedLocations.set(`${loc.map_id}|${loc.collection_region_id}`, loc); });
  }
  const out = [];
  for (const g of groups.values()) {
    g.rep.drops = [...g.drops];
    g.rep.drop_rates = g.rates;
    g.rep.map_locations = [...g.locs];
    g.rep.verified_map_locations = [...g.verifiedLocations.values()];
    out.push(g.rep);
  }
  return out;
}

const testDB = {
  monsters: [
    { id: 1, name: "Slime", level: 10, grade: "Normal", drops: [100], drop_rates: { "100": 50 }, map_locations: ["Map A"], verified_map_locations: [] },
    { id: 2, name: "Slime", level: 10, grade: "Normal", drops: [200], drop_rates: { "200": 30 }, map_locations: ["Map B"], verified_map_locations: [] },
    { id: 3, name: "Orc", level: 20, grade: "Rare", drops: [300], drop_rates: { "300": 25 }, map_locations: [], verified_map_locations: [] },
    { id: 4, name: "Orc", level: 20, grade: "Rare", drops: [300], drop_rates: { "300": 40 }, map_locations: [], verified_map_locations: [] },
  ],
};
const deduped = dedupeMonsters(testDB);
assertEqual(deduped.length, 2, "dedupeMonsters merges same-name+level+grade");
const slime = deduped.find((m) => m.name === "Slime");
assertEqual(slime.drops.length, 2, "dedupeMonsters merges drops");
assertEqual(slime.drop_rates["100"], 50, "dedupeMonsters keeps rate 50");
assertEqual(slime.drop_rates["200"], 30, "dedupeMonsters keeps rate 30");
const orc = deduped.find((m) => m.name === "Orc");
assertEqual(orc.drops.length, 1, "dedupeMonsters dedupes same drop id");
assertEqual(orc.drop_rates["300"], 40, "dedupeMonsters keeps max rate 40");

// ---- groupCharactersByBase() ----
function groupCharactersByBase(characters) {
  const groups = new Map();
  for (const c of characters) {
    const base = baseCharName(c.name);
    if (!groups.has(base)) groups.set(base, []);
    groups.get(base).push(c);
  }
  return [...groups.values()].map((chars) => {
    chars.sort((a, b) => {
      const aSuffix = a.name.match(/\s+(\d+)$/);
      const bSuffix = b.name.match(/\s+(\d+)$/);
      if (!aSuffix && !bSuffix) return a.name.localeCompare(b.name);
      if (!aSuffix) return -1;
      if (!bSuffix) return 1;
      return Number(aSuffix[1]) - Number(bSuffix[1]);
    });
    const rep = chars[0];
    return { baseName: baseCharName(rep.name), name: rep.name, code: rep.code, icon: rep.icon, asset_key: rep.asset_key, id: rep.id, characters: chars, variantCount: chars.length };
  }).sort((a, b) => a.baseName.localeCompare(b.baseName));
}

const testChars = [
  { id: "Adelina2", name: "Adelina 2", code: "Adelina2", icon: "a2.png", asset_key: "k2" },
  { id: "Adelina", name: "Adelina", code: "Adelina", icon: "a1.png", asset_key: "k1" },
  { id: "Adriana", name: "Adriana", code: "Adriana", icon: "ad1.png", asset_key: "kd1" },
];
const grouped = groupCharactersByBase(testChars);
assertEqual(grouped.length, 2, "groupCharactersByBase two groups");
const adelinaGroup = grouped.find((g) => g.baseName === "Adelina");
assertEqual(adelinaGroup.variantCount, 2, "groupCharactersByBase Adelina has 2 variants");
assertEqual(adelinaGroup.characters[0].name, "Adelina", "groupCharactersByBase unsuffixed first");
assertEqual(adelinaGroup.characters[1].name, "Adelina 2", "groupCharactersByBase suffixed second");

console.log("\nResults: " + passed + " passed, " + failed + " failed");
process.exit(failed > 0 ? 1 : 0);
