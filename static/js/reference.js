/* GEM Index module: K90 Game Reference modal UI.
   Loaded before static/js/app.js; shares globals with app.js at call time. */

/* ---------------- K90 status effect, trait and damage-type reference ---------------- */
const REFERENCE_TABS = ["status", "traits", "damage"];
const REFERENCE_PAGE_SIZE = 60;

function referenceLimit() {
  const n = Number(referenceState.limit);
  return Number.isFinite(n) && n > 0 ? n : REFERENCE_PAGE_SIZE;
}

function referenceShowMoreHtml(total, shown) {
  if (total <= shown) return "";
  return `<div class="ref-more"><span class="ref-more-note">Showing ${shown} of ${total}</span><button type="button" class="btn sm ghost" data-act="reference-show-more">Show more (${total - shown} more)</button></div>`;
}

function referenceData() {
  const d = DB.reference;
  return d && Array.isArray(d.status_effects) && Array.isArray(d.family_traits) && Array.isArray(d.damage_types) ? d : null;
}

function refTemplateHtml(template) {
  return esc(template).split("{0}").join('<span class="ref-val">N</span>');
}

function referenceSearchPlaceholder() {
  if (referenceState.tab === "traits") return "Search traits or levels";
  if (referenceState.tab === "damage") return "Search damage types or codes";
  return "Search status effects";
}

function referenceStatusRows(data) {
  const q = String(referenceState.query || "").toLowerCase();
  const filter = referenceState.filter || "all";
  const cats = ["buff", "debuff", "crowd_control"];
  return (data.status_effects || []).filter((row) => {
    if (cats.includes(filter) && row.category !== filter) return false;
    if (filter === "hero_skill" && !row.hero_skill) return false;
    if (!q) return true;
    const codes = (row.ability_type_codes || []).join(" ");
    return [row.template, row.hud_key, row.category_label, row.category, codes, row.hero_skill ? "hero skill" : ""].join(" ").toLowerCase().includes(q);
  });
}

function referenceTraitRows(data) {
  const q = String(referenceState.query || "").toLowerCase();
  const filter = referenceState.filter || "all";
  const cats = ["attack", "defense", "utility"];
  return (data.family_traits || []).filter((row) => {
    if (cats.includes(filter) && row.category !== filter) return false;
    if (!q) return true;
    const levelText = (row.levels || []).map((lv) => lv.text).join(" ");
    return [row.name, row.description_template, row.category_label, row.category, "stage " + row.step, levelText].join(" ").toLowerCase().includes(q);
  });
}

function referenceDamageRows(data) {
  const q = String(referenceState.query || "").toLowerCase();
  const filter = referenceState.filter || "all";
  const groups = ["attack_style", "element", "modifier"];
  return (data.damage_types || []).filter((row) => {
    if (groups.includes(filter) && row.group !== filter) return false;
    if (!q) return true;
    const codes = Object.values(row.ability_type_codes || {}).join(" ");
    return [row.name, row.group_label, row.group, row.attack_flat, row.attack_rate, row.resistance_flat, row.resistance_rate, codes].join(" ").toLowerCase().includes(q);
  });
}

function referenceFilterDefs(data) {
  if (!data) return [];
  const tab = referenceState.tab;
  if (tab === "traits") {
    const counts = {};
    (data.family_traits || []).forEach((row) => { counts[row.category] = (counts[row.category] || 0) + 1; });
    return [
      ["all", "All", (data.family_traits || []).length],
      ["attack", "Attack", counts.attack || 0],
      ["defense", "Defense", counts.defense || 0],
      ["utility", "Utility", counts.utility || 0],
    ];
  }
  if (tab === "damage") {
    const counts = {};
    (data.damage_types || []).forEach((row) => { counts[row.group] = (counts[row.group] || 0) + 1; });
    return [
      ["all", "All", (data.damage_types || []).length],
      ["attack_style", "Attack style", counts.attack_style || 0],
      ["element", "Element", counts.element || 0],
      ["modifier", "Target or source", counts.modifier || 0],
    ];
  }
  const counts = {};
  (data.status_effects || []).forEach((row) => { counts[row.category] = (counts[row.category] || 0) + 1; });
  const heroCount = (data.status_effects || []).filter((row) => row.hero_skill).length;
  return [
    ["all", "All", (data.status_effects || []).length],
    ["buff", "Buffs", counts.buff || 0],
    ["debuff", "Debuffs", counts.debuff || 0],
    ["crowd_control", "Crowd control", counts.crowd_control || 0],
    ["hero_skill", "Hero skills", heroCount],
  ];
}

function referenceFiltersHtml() {
  const data = referenceData();
  if (!data) return "";
  return referenceFilterDefs(data).map(([key, label, count]) =>
    `<button type="button" class="ref-filter${referenceState.filter === key ? " active" : ""}" data-act="reference-filter" data-filter="${esc(key)}" aria-pressed="${referenceState.filter === key}">${esc(label)} <span>${esc(count)}</span></button>`
  ).join("");
}

function referenceCountText() {
  const data = referenceData();
  if (!data) return "";
  let total = 0;
  let shown = 0;
  if (referenceState.tab === "traits") {
    total = (data.family_traits || []).length;
    shown = referenceTraitRows(data).length;
  } else if (referenceState.tab === "damage") {
    total = (data.damage_types || []).length;
    shown = referenceDamageRows(data).length;
  } else {
    total = (data.status_effects || []).length;
    shown = referenceStatusRows(data).length;
  }
  return `${shown} of ${total}`;
}

function referenceStatusHtml(data) {
  const rows = referenceStatusRows(data);
  const shownRows = rows.slice(0, referenceLimit());
  const cards = shownRows.map((row) => {
    const cls = row.category === "crowd_control" ? "cc" : row.category;
    const hero = row.hero_skill ? '<span class="ref-chip ref-chip--hero">Hero skill</span>' : "";
    return `<div class="ref-card ref-card--status">
      <div class="ref-card-chips"><span class="ref-chip ref-chip--${esc(cls)}">${esc(row.category_label)}</span>${hero}</div>
      <div class="ref-effect">${refTemplateHtml(row.template)}</div>
    </div>`;
  }).join("");
  const empty = '<div class="ref-empty">No status effects match this search.</div>';
  const q = referenceState.query || "";
  const ccFilter = referenceState.filter === "all" || referenceState.filter === "crowd_control";
  const ccRows = ccFilter ? (data.cc_immunity || []).filter((row) =>
    !q || [row.name, row.enum, row.ability_type_code || "", "bit " + row.bit].join(" ").toLowerCase().includes(q)
  ) : [];
  const ccHtml = ccRows.length ? `<div class="ref-section-title">Crowd-control immunity bits <span class="ref-section-count">${esc(ccRows.length)}</span></div>
    <p class="ref-note">Bit values come from the local eNetMezImmunityType enum. A set bit is read as immunity; this reading is inferred from the enum name.</p>
    <div class="ref-cc-grid">${ccRows.map((row) => `<div class="ref-cc-row"><span class="ref-cc-name">${esc(row.name)}</span><span class="ref-cc-bit">bit ${esc(row.bit)}</span></div>`).join("")}</div>` : "";
  const counts = data.counts || {};
  const missing = counts.status_hud_keys_missing_english;
  const scopeNote = missing != null ? ` ${esc(missing)} entries have no English text and are not listed.` : "";
  return `<div class="ref-summary">Buffs, debuffs and crowd-control effects with English text in the local game data. N is the effect value.${scopeNote} "Hero skill" marks entries used by hero skills.</div>
    <div class="ref-grid ref-grid--status">${cards || empty}</div>${referenceShowMoreHtml(rows.length, shownRows.length)}${ccHtml}`;
}

function referenceTraitCardHtml(row) {
  const levels = (row.levels || []).map((lv) =>
    `<div class="ref-level"><span class="ref-level-lv">Lv ${esc(lv.level)}</span><span class="ref-level-text">${esc(lv.text)}</span></div>`
  ).join("");
  const cost = row.point_per_level != null
    ? `${esc(row.point_per_level)} point${Number(row.point_per_level) === 1 ? "" : "s"} per level`
    : "mixed point cost per level";
  return `<div class="ref-card ref-card--trait">
    <div class="ref-card-head"><div class="ref-card-title">${esc(row.name)}</div><span class="ref-chip">${esc(row.category_label)}</span></div>
    <div class="ref-card-meta">Stage ${esc(row.step)} · ${cost} · ${esc(row.points_to_max)} points to max</div>
    <div class="ref-levels">${levels}</div>
  </div>`;
}

function referenceTraitsHtml(data) {
  const rows = referenceTraitRows(data);
  const counts = data.counts || {};
  const maxPoints = data.config && data.config.family_ability_max_point != null ? data.config.family_ability_max_point : "?";
  const stats = [
    [String((data.family_traits || []).length), "Traits"],
    ["5", "Levels each"],
    [String(maxPoints), "Max points"],
    [String(counts.family_points_to_max_all ?? "?"), "Points to max all"],
  ].map(([value, label]) => `<div class="ref-stat"><span class="v">${esc(value)}</span><span class="k">${esc(label)}</span></div>`).join("");
  const shownRows = rows.slice(0, referenceLimit());
  const cards = shownRows.map(referenceTraitCardHtml).join("");
  const empty = '<div class="ref-empty">No traits match this search.</div>';
  const reqNote = data.family_requirement_template
    ? `<p class="ref-note">${esc(counts.family_requirements ?? 0)} of ${esc((data.family_traits || []).length)} traits have the local requirement text (${esc(data.family_requirement_template)}). The table does not store the stage number.</p>`
    : "";
  return `<div class="ref-summary">Family Attribute traits from local family ability tables. Values use the raw local numbers and template text; no unit conversion is applied.</div>
    <div class="ref-stats">${stats}</div>
    <div class="ref-grid ref-grid--traits">${cards || empty}</div>${referenceShowMoreHtml(rows.length, shownRows.length)}${reqNote}`;
}

function referenceDamageCardHtml(row) {
  return `<div class="ref-card ref-card--damage">
    <div class="ref-card-head"><div class="ref-card-title">${esc(row.name)}</div><span class="ref-chip">${esc(row.group_label)}</span></div>
    <div class="ref-dmg-row"><span class="ref-dmg-tag">Attack / damage</span><div class="ref-dmg-lines"><div>${refTemplateHtml(row.attack_flat)}</div><div>${refTemplateHtml(row.attack_rate)}</div></div></div>
    <div class="ref-dmg-row"><span class="ref-dmg-tag">Defense / resistance</span><div class="ref-dmg-lines"><div>${refTemplateHtml(row.resistance_flat)}</div><div>${refTemplateHtml(row.resistance_rate)}</div></div></div>
  </div>`;
}

function referenceDamageHtml(data) {
  const rows = referenceDamageRows(data);
  const q = referenceState.query || "";
  const groupLabels = {};
  (data.damage_types || []).forEach((row) => { groupLabels[row.group] = row.group_label; });
  const limit = referenceLimit();
  let shownCount = 0;
  const cards = ["attack_style", "element", "modifier"].map((group) => {
    const groupRows = rows.filter((row) => row.group === group);
    if (!groupRows.length) return "";
    const pageRows = groupRows.slice(0, Math.max(0, limit - shownCount));
    shownCount += pageRows.length;
    if (!pageRows.length) return "";
    return `<div class="ref-group-title">${esc(groupLabels[group] || group)}</div>
      <div class="ref-grid ref-grid--damage">${pageRows.map(referenceDamageCardHtml).join("")}</div>`;
  }).join("");
  const enums = referenceState.filter === "all" ? (data.attack_type_enums || []).filter((row) => {
    if (!q) return true;
    const values = (row.values || []).map((val) => `${val.name} ${val.enum} ${val.value}`).join(" ");
    return [row.label, row.enum, values].join(" ").toLowerCase().includes(q);
  }) : [];
  const enumHtml = enums.length ? `<div class="ref-section-title">Attack-type fields from local enums</div>
    <p class="ref-note">These enums tag attack type. They are separate from the damage bonus rows above.</p>
    <div class="ref-attack-grid">${enums.map((row) => `<div class="ref-attack-box"><div class="k">${esc(row.label)} <span class="ref-attack-enum">${esc(row.enum)}</span></div><div class="v">${(row.values || []).map((val) => `${esc(val.name)} = ${esc(val.value)}`).join(" · ")}</div></div>`).join("")}</div>` : "";
  const empty = '<div class="ref-empty">No damage types match this search.</div>';
  return `<div class="ref-summary">Damage and resistance stat groups from local eNetAbilityType codes and English UI labels, grouped by attack style, element and target or source (including PvP Skill). N is the effect value.</div>
    ${cards || (enums.length ? "" : empty)}${referenceShowMoreHtml(rows.length, shownCount)}${enumHtml}`;
}

function referenceBodyHtml() {
  const data = referenceData();
  if (!data) return '<div class="ref-empty">Game Reference data is not loaded.</div>';
  if (referenceState.tab === "traits") return referenceTraitsHtml(data);
  if (referenceState.tab === "damage") return referenceDamageHtml(data);
  return referenceStatusHtml(data);
}

function referenceModalHtml() {
  const data = referenceData();
  if (!data) {
    return `<button class="btn sm modal-close" data-close aria-label="Close">×</button>
      <div class="m-title">Game Reference</div>
      <div class="m-sub">Game Reference data is not loaded. Rebuild the local data files, then reload.</div>`;
  }
  const counts = data.counts || {};
  const tabDefs = [
    ["status", "Status effects", counts.status_effects ?? (data.status_effects || []).length],
    ["traits", "Family traits", counts.family_traits ?? (data.family_traits || []).length],
    ["damage", "Damage types", counts.damage_types ?? (data.damage_types || []).length],
  ];
  const tabs = tabDefs.map(([key, label, count]) =>
    `<button type="button" class="ref-tab${referenceState.tab === key ? " active" : ""}" data-act="reference-tab" data-tab="${esc(key)}" aria-pressed="${referenceState.tab === key}">${esc(label)} <span class="ref-tab-count">${esc(count)}</span></button>`
  ).join("");
  const maxPoints = data.config && data.config.family_ability_max_point != null ? data.config.family_ability_max_point : "?";
  const maxAll = counts.family_points_to_max_all ?? "?";
  const reqCount = counts.family_requirements ?? 0;
  const reqTemplate = data.family_requirement_template ? esc(data.family_requirement_template) : "";
  const missingStatus = counts.status_hud_keys_missing_english ?? "?";
  return `<button class="btn sm modal-close" data-close aria-label="Close">×</button>
    <div class="m-title">Game Reference</div>
    <div class="m-sub">Status effects, Family Attribute traits and damage types from local 1.0.1 data.</div>
    <div class="ref-tabs" role="group" aria-label="Game Reference tabs">${tabs}</div>
    <div class="ref-tools">
      <input id="ref-search" class="input ref-search" type="search" data-act="reference-search" placeholder="${esc(referenceSearchPlaceholder())}" aria-label="Search game reference" autocomplete="off" />
      <span id="ref-count" class="ref-count">${esc(referenceCountText())}</span>
    </div>
    <div id="ref-filters" class="ref-filters" role="group" aria-label="Game Reference filters">${referenceFiltersHtml()}</div>
    <div id="ref-body" class="ref-body">${referenceBodyHtml()}</div>
    <div class="ref-limits">
      <div class="section-title">Scope and limits</div>
      <ul class="ref-rules">
        <li><strong>Status effects:</strong> buff, debuff and crowd-control effects with English text in the local game data. ${esc(missingStatus)} local status HUD keys have no English text, and rows with a blank HUD key are not listed. Clear/remove and release rows are not listed. "Hero skill" marks entries used by hero skills.</li>
        <li><strong>Traits:</strong> Family Attribute traits with 5 levels each. Max points: ${esc(maxPoints)} from local config; maxing all traits costs ${esc(maxAll)} points. ${esc(reqCount)} traits have the requirement template (${reqTemplate}); the table does not store the stage number.</li>
        <li><strong>Damage types:</strong> all 11 damage and resistance stat groups from eNetAbilityType codes and local UI text, including PvP Skill. Attack-type enums are separate fields, not damage bonus rows.</li>
        <li><strong>Limits:</strong> values are local table values. They are not checked in game. No damage formula, stat cap, rounding or unit conversion is applied. Trait icon images are not shown.</li>
      </ul>
    </div>`;
}

function refreshReferenceBody() {
  const body = $("#ref-body");
  if (body) body.innerHTML = referenceBodyHtml();
  const count = $("#ref-count");
  if (count) count.textContent = referenceCountText();
}

function setReferenceTab(tab) {
  if (!REFERENCE_TABS.includes(tab)) return;
  referenceState.tab = tab;
  referenceState.filter = "all";
  referenceState.query = "";
  referenceState.limit = REFERENCE_PAGE_SIZE;
  const input = $("#ref-search");
  if (input) { input.value = ""; input.placeholder = referenceSearchPlaceholder(); }
  document.querySelectorAll(".ref-tab").forEach((btn) => {
    const active = btn.getAttribute("data-tab") === tab;
    btn.classList.toggle("active", active);
    btn.setAttribute("aria-pressed", active ? "true" : "false");
  });
  const filters = $("#ref-filters");
  if (filters) filters.innerHTML = referenceFiltersHtml();
  refreshReferenceBody();
}

function setReferenceFilter(filter) {
  referenceState.filter = filter || "all";
  referenceState.limit = REFERENCE_PAGE_SIZE;
  document.querySelectorAll(".ref-filter").forEach((btn) => {
    const active = btn.getAttribute("data-filter") === referenceState.filter;
    btn.classList.toggle("active", active);
    btn.setAttribute("aria-pressed", active ? "true" : "false");
  });
  refreshReferenceBody();
}

function filterReferenceSearch(value) {
  referenceState.query = String(value || "").trim().toLowerCase();
  referenceState.limit = REFERENCE_PAGE_SIZE;
  refreshReferenceBody();
}

function openReference(tab) {
  if (!referenceData()) {
    showToast("Game Reference data is not loaded. Rebuild the local data files, then reload.", "warn");
    return;
  }
  if (REFERENCE_TABS.includes(tab)) referenceState.tab = tab;
  if (!REFERENCE_TABS.includes(referenceState.tab)) referenceState.tab = "status";
  referenceState.filter = "all";
  referenceState.query = "";
  referenceState.limit = REFERENCE_PAGE_SIZE;
  openModal(referenceModalHtml(), "modal-panel--reference");
}

