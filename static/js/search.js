/* GEM Index module: K74 search and adapters, K86 search suggestions and favorites UI.
   Loaded after static/js/app.js; shares globals with app.js at call time. */

/* ---------------- K74: Data Adapter Layer ---------------- */
function adaptItem(raw) {
  if (!raw) return null;
  return {
    id: raw.id != null ? raw.id : null,
    name: raw.name_en || raw.name || "",
    name_ko: raw.name_ko || null,
    type: raw.type || "",
    category: raw.category || "",
    rarity: raw.rarity || "Normal",
    stats: raw.stats || null,
    set_bonuses: raw.set_bonuses || null,
    drops_from: Array.isArray(raw.drops_from) ? raw.drops_from : [],
    source_verified: raw.source_verified === true,
    source_note: raw.source_note || null,
    source_type: raw.source_type || null,
    is_codex_piece: raw.is_codex_piece === true,
    total_sources: raw.total_sources || 0,
    stat_provenance: raw.stat_provenance || null,
  };
}

function adaptMonster(raw) {
  if (!raw) return null;
  return {
    id: raw.id != null ? raw.id : null,
    name: raw.name_en || raw.name || "",
    level: raw.level != null ? raw.level : null,
    grade: raw.grade || "Normal",
    model_key: raw.model_key || null,
    drop_group_id: raw.drop_group_id || null,
    drops: Array.isArray(raw.drops) ? raw.drops : [],
    drop_rates: raw.drop_rates || {},
    zero_loot: raw.zero_loot === true,
    map_locations: Array.isArray(raw.map_locations) ? raw.map_locations : [],
    verified_map_locations: Array.isArray(raw.verified_map_locations) ? raw.verified_map_locations : [],
  };
}

function adaptMap(raw) {
  if (!raw) return null;
  return {
    id: raw.id != null ? raw.id : null,
    name: raw.name_en || raw.name || "",
    name_ko: raw.name_ko || null,
    area: raw.area_en || raw.area || "",
    region: raw.region || "",
    floor: raw.floor || null,
    description: raw.description_en || null,
    world_key: raw.world_key || null,
    image: raw.image || null,
    map_image: raw.map_image || null,
    monsters: Array.isArray(raw.monsters) ? raw.monsters : [],
    verified_monsters: Array.isArray(raw.verified_monsters) ? raw.verified_monsters : [],
    monster_count: raw.monster_count || 0,
    has_spawn_records: raw.has_spawn_records === true,
    no_spawn_data: raw.no_spawn_data === true,
  };
}

function adaptCharacter(raw) {
  if (!raw) return null;
  return {
    id: raw.id != null ? raw.id : null,
    name: raw.name || raw.name_en || "",
    code: raw.code || null,
    icon: raw.icon || null,
    asset_key: raw.asset_key || null,
    variants: Array.isArray(raw.variants) ? raw.variants : [],
  };
}

/* ---------------- K74: Evidence Presentation System ---------------- */
const EVIDENCE_LABELS = {
  NATIVE_ROW_VERIFIED: "Verified",
  MAP_VIEW_VERIFIED: "Verified (in-game)",
  CSV_DERIVED: "CSV-derived",
  WIKI_DERIVED: "Wiki reference",
  EXTERNAL_CORROBORATED: "Corroborated",
  STRUCTURAL_CANDIDATE: "Candidate",
  UNRESOLVED: "Unresolved",
};

function evidenceBadge(type, technical) {
  const label = EVIDENCE_LABELS[type] || type || "Unknown";
  const cls = (type || "").toLowerCase().replace(/_/g, "-");
  const techDetail = technical
    ? `<details class="evidence-tech-details"><summary>Technical details</summary><code>${esc(JSON.stringify(technical))}</code></details>`
    : "";
  return `<span class="badge evidence-${cls}" title="${esc(label)}">${esc(label)}</span>${techDetail}`;
}

/* ---------------- K74: Search Index ---------------- */
const SEARCH_INDEX_K74 = { items: [], monsters: [], characters: [], maps: [] };

function buildSearchIndex() {
  SEARCH_INDEX_K74.items = (DB.items || []).map((it) => ({
    type: "item",
    id: it.id,
    name: (it.name || it.name_en || "").toLowerCase(),
    category: (it.category || "").toLowerCase(),
    rarity: (it.rarity || "").toLowerCase(),
    ref: it,
  }));
  SEARCH_INDEX_K74.monsters = (DB.monsters || []).map((m) => ({
    type: "monster",
    id: m.id,
    name: (m.name || m.name_en || "").toLowerCase(),
    level: m.level,
    grade: (m.grade || "").toLowerCase(),
    ref: m,
  }));
  SEARCH_INDEX_K74.characters = (DB.characters || []).map((c) => ({
    type: "character",
    id: c.id,
    name: (c.name || c.name_en || "").toLowerCase(),
    code: (c.code || "").toLowerCase(),
    job: (c.job || "").toLowerCase(),
    attack: (c.attack || "").toLowerCase(),
    ref: c,
  }));
  SEARCH_INDEX_K74.maps = (DB.maps || [])
    .filter((mp) => !isHiddenTestMap(mp))
    .map((mp) => ({
      type: "map",
      id: mp.id,
      name: (mp.name || mp.name_en || "").toLowerCase(),
      area: mapGroupName(mp).toLowerCase(),
      ref: mp,
    }));
}

function globalSearch(query) {
  if (!query || !query.trim()) return { items: [], monsters: [], characters: [], maps: [], total: 0 };
  if (SEARCH_INDEX_K74.items.length === 0 && (DB.items.length || DB.monsters.length || DB.characters.length || DB.maps.length)) {
    buildSearchIndex();
  }
  const q = query.trim().toLowerCase();
  const isNumeric = /^\d+$/.test(q);
  const results = { items: [], monsters: [], characters: [], maps: [], total: 0 };
  const index = SEARCH_INDEX_K74;

  if (isNumeric) {
    const numId = parseInt(q, 10);
    results.items = index.items.filter((e) => e.id === numId || String(e.id) === q);
    results.monsters = index.monsters.filter((e) => e.id === numId || String(e.id) === q);
    results.characters = index.characters.filter((e) => e.id === numId || String(e.id) === q);
    results.maps = index.maps.filter((e) => e.id === numId || String(e.id) === q);
  } else {
    results.items = index.items.filter((e) => e.name.includes(q) || e.category.includes(q) || e.rarity.includes(q));
    results.monsters = index.monsters.filter((e) => e.name.includes(q) || e.grade.includes(q));
    results.characters = index.characters.filter((e) => e.name.includes(q) || e.code.includes(q) || e.job.includes(q) || e.attack.includes(q));
    results.maps = index.maps.filter((e) => e.name.includes(q) || e.area.includes(q));
  }

  results.total = results.items.length + results.monsters.length + results.characters.length + results.maps.length;
  return results;
}

/* ---------------- K74: Reduced Motion CSS injection ---------------- */
function injectReducedMotionCSS() {
  const style = document.createElement("style");
  style.textContent = "@media (prefers-reduced-motion: reduce) { *, *::before, *::after { animation-duration: 0.01ms !important; animation-iteration-count: 1 !important; transition-duration: 0.01ms !important; scroll-behavior: auto !important; } }";
  document.head.appendChild(style);
}

/* Reduced motion CSS is inserted at load; boot() builds the search index after data loads. */
injectReducedMotionCSS();

/* ---------------- K86: Persistent search and Favorites ---------------- */
let topSearchSuggestTimer = null;
let topSearchSuggestQuery = "";

function hideTopSearchResults() {
  if (topSearchSuggestTimer) { clearTimeout(topSearchSuggestTimer); topSearchSuggestTimer = null; }
  const box = document.getElementById("top-search-results");
  if (!box) return;
  box.hidden = true;
  box.innerHTML = "";
}

function clearTopSearch() {
  const input = document.getElementById("top-search-input");
  if (input) input.value = "";
  hideTopSearchResults();
}

function closeShellPanels() {
  hideTopSearchResults();
  const favPanel = document.getElementById("favorites-panel");
  const favBtn = document.getElementById("top-owned");
  if (favPanel) favPanel.hidden = true;
  if (favBtn) favBtn.setAttribute("aria-expanded", "false");
}

function renderTopSearchSuggestions(rawQuery) {
  const box = document.getElementById("top-search-results");
  if (!box) return;
  const q = (rawQuery || "").trim();
  if (!q) { hideTopSearchResults(); return; }
  topSearchSuggestQuery = q;
  const r = globalSearch(q);
  const groups = [
    { key: "items", label: "Items", type: "Item", icon: "◈" },
    { key: "monsters", label: "Monsters", type: "Monster", icon: "☠" },
    { key: "characters", label: "Heroes", type: "Hero", icon: "♙" },
    { key: "maps", label: "Maps", type: "Map", icon: "🗺️" },
  ];
  const perGroup = 3;
  let shown = 0;
  let html = "";
  for (const g of groups) {
    const list = r[g.key] || [];
    if (!list.length) continue;
    html += `<div class="ts-group"><div class="ts-group-title"><span>${g.icon} ${g.label}</span><span class="ts-count">${list.length}</span></div>`;
    for (const e of list.slice(0, perGroup)) {
      const name = e.ref.name || e.ref.name_en || e.ref.baseName || "Unknown";
      html += `<button type="button" class="ts-row" role="option" data-ts-type="${g.key}" data-ts-id="${esc(e.id)}"><span class="ts-icon" aria-hidden="true">${g.icon}</span><span class="ts-name">${esc(name)}</span><span class="ts-meta"><span class="ts-type">${g.type}</span> ID ${esc(e.id)}</span></button>`;
      shown++;
    }
    html += "</div>";
  }
  if (!shown) html = '<div class="ts-empty">No results found.</div>';
  else html += `<button type="button" class="ts-all" data-ts-all="1">See all ${r.total} result${r.total === 1 ? "" : "s"} →</button>`;
  box.innerHTML = html;
  box.hidden = false;
}

function openTopSearchResult(type, id, query) {
  rememberRecentSearch(query);
  if (type === "items") openItem(parseInt(id, 10));
  else if (type === "monsters") openMonster(parseInt(id, 10));
  else if (type === "characters") openCharacter(id);
  else if (type === "maps") openMap(id);
}

function openGlobalSearchResult(type, id, query) {
  rememberRecentSearch(query);
  closeGlobalSearch();
  if (type === "items") openItem(parseInt(id, 10));
  else if (type === "monsters") openMonster(parseInt(id, 10));
  else if (type === "characters") openCharacter(id);
  else if (type === "maps") openMap(id);
}

function openGlobalSearchWithQuery(query) {
  openGlobalSearch();
  const input = document.getElementById("global-search-input");
  if (input) {
    input.value = query;
    renderGlobalSearchResults(query);
    input.focus();
  }
}

function favoritesGameSets() {
  return [...owned]
    .map((id) => gameSetWishlistSetIndex(id))
    .filter((id) => id != null)
    .map((id) => gameSetById(id))
    .filter(Boolean)
    .sort((a, b) => String(a.label || "").localeCompare(String(b.label || "")));
}

function renderFavoritesPanel() {
  const panel = document.getElementById("favorites-panel");
  if (!panel) return;
  const items = [...owned]
    .filter((id) => gameSetWishlistSetIndex(id) == null)
    .map((id) => byId.item.get(Number(id)))
    .filter(Boolean)
    .sort((a, b) => String(a.name || "").localeCompare(String(b.name || "")));
  const sets = favoritesGameSets();
  const total = items.length + sets.length;
  if (!total) {
    panel.innerHTML = `<div class="fav-head"><strong>Favorites</strong><span>0 favorites</span></div><div class="fav-empty"><div class="fav-empty-icon" aria-hidden="true">☆</div><div><strong>No favorites yet.</strong><br>Open an item or equipment set and choose <b>★ Add to wishlist</b> to save it here.</div></div>`;
    return;
  }
  const itemGroup = items.length
    ? `<div class="fav-group-title">◈ Items (${items.length})</div><div class="fav-list">${items.map((it) => `<button type="button" class="fav-row" data-act="item" data-id="${esc(it.id)}" title="Open ${esc(it.name)}"><span class="fav-thumb">${iconInner("item", it.id, true)}</span><span class="fav-info"><span class="fav-name">${esc(it.name || `Item ${it.id}`)}</span><span class="fav-meta">${esc(it.type || "")}${it.category ? ` · ${esc(it.category)}` : ""}</span></span></button>`).join("")}</div>`
    : "";
  const setGroup = sets.length
    ? `<div class="fav-group-title">⚔ Equipment sets (${sets.length})</div><div class="fav-list">${sets.map((s) => `<button type="button" class="fav-row fav-row--set" data-act="gset" data-id="${esc(s.set_index)}" title="Open ${esc(s.label)}"><span class="fav-thumb fav-thumb--set r-${esc(gameSetRarityKey(s))}" aria-hidden="true">⚔</span><span class="fav-info"><span class="fav-name">${esc(s.label || `Set ${s.set_index}`)}</span><span class="fav-meta">Set ${esc(s.set_index)}${s.rarity ? ` · ${esc(s.rarity)}` : ""} · ${esc(s.piece_count)} piece${s.piece_count === 1 ? "" : "s"}</span></span></button>`).join("")}</div>`
    : "";
  panel.innerHTML = `<div class="fav-head"><strong>Favorites</strong><span>${total} favorite${total === 1 ? "" : "s"}</span></div>${itemGroup}${setGroup}`;
}

function syncTopSearchPlaceholder() {
  const input = document.getElementById("top-search-input");
  if (!input) return;
  const narrow = typeof window !== "undefined" && Number(window.innerWidth) > 0 && Number(window.innerWidth) <= 600;
  input.placeholder = narrow ? "Search" : "Search everything";
}

function initShellControls() {
  syncTopSearchPlaceholder();
  if (typeof window !== "undefined" && typeof window.addEventListener === "function") {
    window.addEventListener("resize", syncTopSearchPlaceholder);
  }
  const topInput = document.getElementById("top-search-input");
  const results = document.getElementById("top-search-results");
  const favBtn = document.getElementById("top-owned");
  const favPanel = document.getElementById("favorites-panel");
  if (topInput && results) {
    topInput.addEventListener("input", () => {
      if (topSearchSuggestTimer) clearTimeout(topSearchSuggestTimer);
      const value = topInput.value;
      topSearchSuggestTimer = setTimeout(() => {
        topSearchSuggestTimer = null;
        if (topInput.value !== value) return;
        renderTopSearchSuggestions(value);
      }, 120);
    });
    topInput.addEventListener("focus", () => {
      if (topInput.value.trim()) renderTopSearchSuggestions(topInput.value);
    });
    topInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        const q = topInput.value.trim();
        if (q) { hideTopSearchResults(); openGlobalSearchWithQuery(q); }
      } else if (e.key === "Escape") {
        hideTopSearchResults();
      }
    });
    results.addEventListener("click", (e) => {
      const allBtn = e.target.closest("[data-ts-all]");
      if (allBtn) {
        const q = topInput.value.trim();
        hideTopSearchResults();
        if (q) openGlobalSearchWithQuery(q);
        return;
      }
      const row = e.target.closest(".ts-row");
      if (!row) return;
      const type = row.getAttribute("data-ts-type");
      const id = row.getAttribute("data-ts-id");
      const query = topSearchSuggestQuery || topInput.value.trim();
      hideTopSearchResults();
      openTopSearchResult(type, id, query);
    });
  }
  if (favBtn && favPanel) {
    favBtn.addEventListener("click", () => {
      const willOpen = favPanel.hidden;
      closeShellPanels();
      if (willOpen) {
        renderFavoritesPanel();
        favPanel.hidden = false;
        favBtn.setAttribute("aria-expanded", "true");
      }
    });
  }
  const filterToggle = document.getElementById("filter-toggle");
  const filterBar = document.getElementById("collection-toolbar");
  if (filterToggle && filterBar) {
    filterToggle.addEventListener("click", () => {
      const willOpen = !filterBar.classList.contains("filters-open");
      filterBar.classList.toggle("filters-open", willOpen);
      filterToggle.setAttribute("aria-expanded", String(willOpen));
    });
  }
  document.addEventListener("click", (e) => {
    if (!e.target.closest(".top-search") && !e.target.closest(".top-end")) closeShellPanels();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    const favOpen = favPanel && !favPanel.hidden;
    const resultsOpen = results && !results.hidden;
    if (favOpen || resultsOpen) closeShellPanels();
  });
}

/* ---------------- K74: Global Search Overlay ---------------- */
function globalSearchResultRows(container) {
  if (!container || typeof container.querySelectorAll !== "function") return [];
  return [...container.querySelectorAll(".search-result-row")];
}

function globalSearchNextIndex(current, count, delta) {
  if (!count) return -1;
  if (current < 0 || current >= count) return delta > 0 ? 0 : count - 1;
  return (current + delta + count) % count;
}

function setGlobalSearchActiveRow(rows, index) {
  rows.forEach((row, i) => {
    const on = i === index;
    if (row.classList) row.classList.toggle("search-result-row--active", on);
    if (typeof row.setAttribute === "function") row.setAttribute("aria-current", on ? "true" : "false");
  });
  const active = rows[index] || null;
  if (active && typeof active.scrollIntoView === "function") active.scrollIntoView({ block: "nearest" });
  return active;
}

function handleGlobalSearchInputKey(e, input, container) {
  const key = e && e.key;
  if (key !== "ArrowDown" && key !== "ArrowUp" && key !== "Enter") return false;
  const rows = globalSearchResultRows(container);
  if (!rows.length) return false;
  const current = rows.findIndex((row) => row.classList && row.classList.contains("search-result-row--active"));
  if (key === "Enter") {
    const active = current >= 0 ? rows[current] : null;
    if (!active) return false;
    if (typeof e.preventDefault === "function") e.preventDefault();
    if (typeof active.click === "function") active.click();
    return true;
  }
  if (typeof e.preventDefault === "function") e.preventDefault();
  const next = globalSearchNextIndex(current, rows.length, key === "ArrowDown" ? 1 : -1);
  const active = setGlobalSearchActiveRow(rows, next);
  if (input && active && typeof input.setAttribute === "function") input.setAttribute("aria-activedescendant", active.id || "");
  return true;
}

/* Recent searches are kept in memory for this session only (no browser storage). */
const RECENT_SEARCH_MAX = 5;
let recentSearchQueries = [];

function rememberRecentSearch(query) {
  const q = String(query || "").trim();
  if (!q) return;
  const key = q.toLowerCase();
  recentSearchQueries = [q, ...recentSearchQueries.filter((item) => item.toLowerCase() !== key)].slice(0, RECENT_SEARCH_MAX);
}

function recentSearchHtml() {
  if (!recentSearchQueries.length) return "";
  const chips = recentSearchQueries.map((q) => `<button type="button" class="search-recent-chip" data-query="${esc(q)}">${esc(q)}</button>`).join("");
  return `<div class="search-recent" role="group" aria-label="Recent searches"><div class="search-group-title">Recent searches</div><div class="search-recent-chips">${chips}</div></div>`;
}

function openGlobalSearch() {
  const existing = document.getElementById("global-search-overlay");
  if (existing) { existing.remove(); return; }
  const overlay = document.createElement("div");
  overlay.id = "global-search-overlay";
  overlay.className = "global-search-overlay";
  overlay.innerHTML = `
    <div class="global-search-backdrop" data-act="close-global-search"></div>
    <div class="global-search-panel" role="dialog" aria-modal="true" aria-label="Global search">
      <div class="global-search-header">
        <input id="global-search-input" class="input" type="text" placeholder="Search items, monsters, characters, maps..." autofocus />
        <button class="btn sm" data-act="close-global-search">Close</button>
      </div>
      <div id="global-search-results" class="global-search-results"></div>
    </div>`;
  document.body.appendChild(overlay);
  const input = document.getElementById("global-search-input");
  let debounceTimer = null;
  input.addEventListener("input", () => {
    if (debounceTimer) clearTimeout(debounceTimer);
    debounceTimer = setTimeout(() => renderGlobalSearchResults(input.value), 150);
  });
  input.addEventListener("keydown", (e) => {
    if (e.key === "Escape") { closeGlobalSearch(); return; }
    handleGlobalSearchInputKey(e, input, document.getElementById("global-search-results"));
  });
  renderGlobalSearchResults("");
  input.focus();
}

function closeGlobalSearch() {
  const overlay = document.getElementById("global-search-overlay");
  if (overlay) overlay.remove();
}

function renderGlobalSearchResults(query) {
  const container = document.getElementById("global-search-results");
  if (!container) return;
  if (!query || !query.trim()) {
    container.innerHTML = recentSearchHtml() + '<div class="empty-state"><div class="big">🔍</div><div>Type to search across all collections.</div></div>';
    container.querySelectorAll(".search-recent-chip").forEach((chip) => {
      chip.addEventListener("click", () => {
        const q = chip.getAttribute("data-query") || "";
        const input = document.getElementById("global-search-input");
        if (input) { input.value = q; input.focus(); }
        rememberRecentSearch(q);
        renderGlobalSearchResults(q);
      });
    });
    return;
  }
  const renderedQuery = String(query).trim();
  const r = globalSearch(renderedQuery);
  if (r.total === 0) {
    container.innerHTML = '<div class="empty-state"><div class="big">🔍</div><div>No results found.</div></div>';
    return;
  }
  let html = `<div class="search-result-count">${r.total} result${r.total === 1 ? "" : "s"}</div>`;
  let rowIndex = 0;
  const sections = [
    { key: "items", label: "Items", icon: "◈", open: (e) => openItem(e.id) },
    { key: "monsters", label: "Monsters", icon: "☠", open: (e) => openMonster(e.id) },
    { key: "characters", label: "Characters", icon: "♙", open: (e) => openCharacter(e.id) },
    { key: "maps", label: "Maps", icon: "🗺️", open: (e) => openMap(e.id) },
  ];
  for (const sec of sections) {
    const list = r[sec.key];
    if (!list.length) continue;
    html += `<div class="search-group"><div class="search-group-title">${sec.icon} ${sec.label} (${list.length})</div>`;
    for (const e of list.slice(0, 20)) {
      const name = e.ref.name || e.ref.name_en || e.ref.baseName || "Unknown";
      html += `<div class="search-result-row" id="gs-result-${rowIndex}" role="button" tabindex="0" aria-label="Open ${esc(name)}" data-gs-type="${sec.key}" data-gs-id="${e.id}">
        <span class="search-result-icon">${sec.icon}</span>
        <span class="search-result-name">${esc(name)}</span>
        <span class="search-result-id">ID ${e.id}</span>
      </div>`;
      rowIndex++;
    }
    if (list.length > 20) html += `<div class="search-result-more">+${list.length - 20} more</div>`;
    html += `</div>`;
  }
  container.innerHTML = html;
  // Wire click handlers
  container.querySelectorAll(".search-result-row").forEach((row) => {
    const openResult = () => {
      const type = row.getAttribute("data-gs-type");
      const id = row.getAttribute("data-gs-id");
      openGlobalSearchResult(type, id, renderedQuery);
    };
    row.addEventListener("click", openResult);
    row.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") { e.preventDefault(); openResult(); }
    });
  });
}

// Hero growth fields: apply on change. Range sliders already fire change, so
// Enter only saves the older number inputs (kept for saved combined-total keys).
document.addEventListener("change", (e) => {
  const target = e && e.target && typeof e.target.closest === "function" ? e.target.closest('[data-act="coll-hero-grow"], [data-act="coll-hero-grow-hero"]') : null;
  if (target) handleHeroGrowChange(target);
});
document.addEventListener("keydown", (e) => {
  if (!e || e.key !== "Enter") return;
  const target = e.target && typeof e.target.closest === "function" ? e.target.closest('[data-act="coll-hero-grow"], [data-act="coll-hero-grow-hero"]') : null;
  if (!target) return;
  if (target.getAttribute && target.getAttribute("type") === "range") return;
  e.preventDefault();
  handleHeroGrowChange(target);
});

// Keyboard shortcut for global search
document.addEventListener("keydown", (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key === "k") {
    e.preventDefault();
    openGlobalSearch();
  }
});

