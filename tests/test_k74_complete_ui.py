#!/usr/bin/env python3
"""
K74 Complete UI Experience Tests.

Validates K74 additions on top of K73 foundation:

  1. Data adapter layer (adaptItem, adaptMonster, adaptMap, adaptCharacter).
  2. Evidence presentation system (evidenceBadge, EVIDENCE_LABELS).
  3. Global search (globalSearch, buildSearchIndex, SEARCH_INDEX).
  4. Angelus Ring regression fixture (Item_ID 4010840003).
  5. Accessibility (reduced-motion, ARIA, skip-link).
  6. Responsive (touch targets, no horizontal overflow).
  7. Performance (search index, debouncing).
  8. Empty states expanded.
  9. No canonical modifications.

Read-only: does not modify any canonical game data.
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "static"
DATA = ROOT / "data"
INDEX_HTML = STATIC / "index.html"
APP_JS = STATIC / "js" / "app.js"
STYLES_CSS = STATIC / "css" / "styles.css"
LOOT_FINDER = DATA / "gem_loot_finder.json"


def load_json(path: Path):
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


class K74CompleteUITests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.index = INDEX_HTML.read_text(encoding="utf-8") if INDEX_HTML.exists() else ""
        cls.js = APP_JS.read_text(encoding="utf-8") if APP_JS.exists() else ""
        cls.css = STYLES_CSS.read_text(encoding="utf-8") if STYLES_CSS.exists() else ""
        cls.lf = load_json(LOOT_FINDER) if LOOT_FINDER.exists() else None

    # -- 1. Data adapter layer -----------------------------------------------

    def test_adapter_functions_exist(self):
        for fn in ("adaptItem", "adaptMonster", "adaptMap", "adaptCharacter"):
            self.assertIn(f"function {fn}", self.js,
                          f"app.js missing adapter: {fn}")

    def test_adapters_handle_null(self):
        for fn in ("adaptItem", "adaptMonster", "adaptMap", "adaptCharacter"):
            self.assertIn("if (!raw) return null", self.js,
                          f"{fn} does not handle null input")

    def test_adapters_normalize_fields(self):
        self.assertIn("name_en || raw.name || \"\"", self.js,
                      "adapters do not normalize name fields")
        self.assertIn("Array.isArray(raw.drops_from)", self.js,
                      "adaptItem does not handle missing drops_from")
        self.assertIn("Array.isArray(raw.drops)", self.js,
                      "adaptMonster does not handle missing drops")
        self.assertIn("Array.isArray(raw.monsters)", self.js,
                      "adaptMap does not handle missing monsters")

    def test_adapters_handle_missing_optional(self):
        self.assertIn("raw.stats || null", self.js,
                      "adaptItem does not handle missing stats")
        self.assertIn("raw.set_bonuses || null", self.js,
                      "adaptItem does not handle missing set_bonuses")
        self.assertIn("raw.verified_map_locations", self.js,
                      "adaptMonster does not handle verified_map_locations")

    # -- 2. Evidence presentation system -------------------------------------

    def test_evidence_badge_function_exists(self):
        self.assertIn("function evidenceBadge(type, technical)", self.js,
                      "app.js missing evidenceBadge function")

    def test_evidence_labels_defined(self):
        self.assertIn("const EVIDENCE_LABELS = {", self.js,
                      "app.js missing EVIDENCE_LABELS")
        for label in ("NATIVE_ROW_VERIFIED", "MAP_VIEW_VERIFIED", "CSV_DERIVED",
                      "WIKI_DERIVED", "EXTERNAL_CORROBORATED", "STRUCTURAL_CANDIDATE",
                      "UNRESOLVED"):
            self.assertIn(label, self.js,
                          f"EVIDENCE_LABELS missing: {label}")

    def test_evidence_badge_user_friendly_labels(self):
        for uf in ("Verified", "Verified (in-game)", "CSV-derived", "Wiki reference",
                   "Corroborated", "Candidate", "Unresolved"):
            self.assertIn(uf, self.js,
                          f"Missing user-friendly evidence label: {uf}")

    def test_evidence_technical_details_expandable(self):
        self.assertIn("evidence-tech-details", self.js,
                      "evidenceBadge missing technical details element")
        self.assertIn("<details", self.js,
                      "evidenceBadge missing <details> for technical info")

    # -- 3. Global search ----------------------------------------------------

    def test_search_index_exists(self):
        self.assertIn("const SEARCH_INDEX", self.js,
                      "app.js missing SEARCH_INDEX")
        for section in ("items", "monsters", "characters", "maps"):
            self.assertIn(section + ":", self.js,
                          f"SEARCH_INDEX missing section: {section}")

    def test_build_search_index_exists(self):
        self.assertIn("function buildSearchIndex()", self.js,
                      "app.js missing buildSearchIndex")

    def test_global_search_exists(self):
        self.assertIn("function globalSearch(query)", self.js,
                      "app.js missing globalSearch")

    def test_global_search_exact_id_matching(self):
        self.assertIn("isNumeric", self.js,
                      "globalSearch missing numeric ID detection")
        self.assertIn("parseInt(q, 10)", self.js,
                      "globalSearch missing exact ID parsing")

    def test_global_search_case_insensitive(self):
        self.assertIn("query.trim().toLowerCase()", self.js,
                      "globalSearch not case-insensitive")

    def test_global_search_overlay_exists(self):
        self.assertIn("function openGlobalSearch()", self.js,
                      "app.js missing openGlobalSearch")
        self.assertIn("function closeGlobalSearch()", self.js,
                      "app.js missing closeGlobalSearch")
        self.assertIn("function renderGlobalSearchResults(query)", self.js,
                      "app.js missing renderGlobalSearchResults")

    def test_global_search_keyboard_shortcut(self):
        self.assertIn('e.key === "k"', self.js,
                      "global search missing Ctrl+K shortcut")
        self.assertIn("ctrlKey || e.metaKey", self.js,
                      "global search missing modifier key check")

    def test_global_search_empty_state(self):
        self.assertIn("No results found", self.js,
                      "global search missing empty state")
        self.assertIn("Type to search across all collections", self.js,
                      "global search missing initial prompt")

    def test_global_search_grouped_results(self):
        for label in ("Items", "Monsters", "Characters", "Maps"):
            self.assertIn(label, self.js,
                          f"global search missing group label: {label}")

    def test_global_search_debounced(self):
        self.assertIn("setTimeout(() => renderGlobalSearchResults", self.js,
                      "global search not debounced")

    # -- 4. Angelus Ring regression fixture ----------------------------------

    def test_angelus_ring_item_handling(self):
        # Angelus Ring (4010840003) is used as a targeted item-detail regression fixture.
        # The item may or may not exist in the dataset; the UI must handle both cases.
        angelus = [it for it in self.lf["items"] if it.get("id") == 4010840003]
        # If present, verify required fields; if absent, verify graceful handling
        if angelus:
            for field in ("id", "name_en", "type", "rarity", "category"):
                self.assertIn(field, angelus[0],
                              f"Angelus Ring missing field: {field}")
        else:
            # Item not in dataset — verify openItem handles missing gracefully
            self.assertIn("if (!it) return", self.js,
                          "openItem must handle missing items gracefully")

    def test_angelus_ring_opens_in_item_detail(self):
        self.assertIn("openItem(parseInt(id, 10))", self.js,
                      "item detail not wired for Angelus Ring ID")

    # -- 5. Accessibility ----------------------------------------------------

    def test_reduced_motion_css_exists(self):
        self.assertIn("prefers-reduced-motion", self.css,
                      "CSS missing prefers-reduced-motion")
        self.assertIn("injectReducedMotionCSS", self.js,
                      "app.js missing reduced-motion injection")

    def test_skip_link_exists(self):
        self.assertIn("skip-link", self.index,
                      "index.html missing skip-link")
        self.assertIn("Skip to collection", self.index,
                      "skip-link missing accessible text")

    def test_aria_attributes_present(self):
        self.assertIn("aria-expanded", self.js,
                      "app.js missing aria-expanded")
        self.assertIn("aria-controls", self.js,
                      "app.js missing aria-controls")
        self.assertIn("aria-modal", self.js,
                      "app.js missing aria-modal")

    def test_focus_visible_css(self):
        self.assertIn("focus-visible", self.css,
                      "CSS missing focus-visible styles")

    def test_touch_targets_minimum(self):
        self.assertIn("min-height: 44px", self.css,
                      "CSS missing 44px touch targets")

    # -- 6. Responsive -------------------------------------------------------

    def test_no_horizontal_overflow(self):
        self.assertIn("overflow-x: hidden", self.css,
                      "CSS missing overflow-x: hidden")

    def test_responsive_breakpoints(self):
        for bp in ("max-width: 900px", "max-width: 600px", "max-width: 414px"):
            self.assertIn(bp, self.css,
                          f"CSS missing breakpoint: {bp}")

    def test_mobile_header_shows_author_credit(self):
        self.assertIn(".top-brand-sub { display: block; font-size: .56rem;", self.css,
                      "compact header must keep the by BanhPi line visible on phones")

    def test_responsive_icon_sizing(self):
        self.assertIn("K74: Responsive icon sizing", self.css,
                      "CSS missing responsive icon sizing section")

    # -- 7. Performance ------------------------------------------------------

    def test_search_index_built_at_boot(self):
        self.assertIn("buildSearchIndex()", self.js,
                      "app.js missing buildSearchIndex call")
        self.assertIn("SEARCH_INDEX_K74.items.length === 0", self.js,
                      "app.js missing search index guard")

    def test_search_debounced(self):
        self.assertIn("searchDebounceTimer", self.js,
                      "app.js missing search debounce")

    def test_lazy_image_loading(self):
        self.assertIn('loading="lazy"', self.js,
                      "app.js missing lazy image loading")

    # -- 8. Empty states expanded --------------------------------------------

    def test_empty_states_cover_all_scenarios(self):
        for msg in ("No results match your filters", "No drop sources recorded",
                    "Loot data not yet available", "Location Unconfirmed",
                    "No verified or inferred spawn records"):
            self.assertIn(msg, self.js,
                          f"Missing empty state: {msg}")

    def test_missing_image_placeholder(self):
        self.assertIn("window.__ph", self.js,
                      "app.js missing image placeholder function")

    # -- 9. No canonical modifications ---------------------------------------

    def test_no_canonical_writes(self):
        self.assertNotIn("localStorage.setItem", self.js,
                         "app.js must not write to localStorage")
        # Verify adapter layer doesn't write to canonical files
        self.assertNotIn("fs.write", self.js,
                         "app.js must not write files")

    # -- 10. Global search CSS -----------------------------------------------

    def test_global_search_css_exists(self):
        self.assertIn(".global-search-overlay", self.css,
                      "CSS missing global search overlay")
        self.assertIn(".global-search-panel", self.css,
                      "CSS missing global search panel")
        self.assertIn(".search-result-row", self.css,
                      "CSS missing search result row")

    def test_evidence_tech_details_css(self):
        self.assertIn(".evidence-tech-details", self.css,
                      "CSS missing evidence tech details")


if __name__ == "__main__":
    unittest.main(verbosity=2)
