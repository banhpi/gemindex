#!/usr/bin/env python3
"""
K73 UI Foundation Tests.

Validates the Loot Companion UI foundation:

  1. Canonical data integrity (gem_loot_finder.json loads, sections present,
     expected record counts, required fields on items/monsters/maps).
  2. Navigation structure (index.html has nav pills for Home/Heroes/Items/
     Monsters/Maps; app.js SECTIONS maps all five sections).
  3. Data presentation components exist (itemCard, monsterCard,
     characterCard, mapCard, openItem, openMonster, openCharacter, openMap).
  4. Evidence handling (evidence-verified, evidence-inferred,
     evidence-unresolved, evidence-source-unverified in app.js and CSS).
  5. Empty states (emptyState function; empty states for sets and no results).
  6. Search / filter / sort (filters object, currentList function,
     configureToolbar for each section).
  7. Collapsible details (toggleMapMonster, map-monster-accordion panels).
  8. Unreleased content tagging (isUnreleasedMonster, isUnreleasedItem).
  9. Mobile/desktop responsive CSS (grid classes, media queries).
  10. Data pipeline untouched (no writes to canonical JSON files).

Read-only: does not modify any canonical game data, data pipeline, or
Cline/Codex research.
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


class K73UIFoundationTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.index = INDEX_HTML.read_text(encoding="utf-8") if INDEX_HTML.exists() else ""
        cls.js = APP_JS.read_text(encoding="utf-8") if APP_JS.exists() else ""
        cls.css = STYLES_CSS.read_text(encoding="utf-8") if STYLES_CSS.exists() else ""
        cls.lf = load_json(LOOT_FINDER) if LOOT_FINDER.exists() else None

    # -- 1. Canonical data integrity -----------------------------------------

    def test_loot_finder_loads_and_has_sections(self):
        self.assertIsNotNone(self.lf, "gem_loot_finder.json missing or unreadable")
        for key in ("items", "monsters", "maps", "monster_codex", "stats", "sources"):
            self.assertIn(key, self.lf, f"gem_loot_finder.json missing section: {key}")

    def test_loot_finder_counts(self):
        self.assertGreater(len(self.lf["items"]), 0, "no items in loot finder")
        self.assertGreater(len(self.lf["monsters"]), 0, "no monsters in loot finder")
        self.assertGreater(len(self.lf["maps"]), 0, "no maps in loot finder")

    def test_items_have_required_fields(self):
        for it in self.lf["items"]:
            self.assertIn("id", it, "item missing id")
            self.assertIn("name_en", it, "item missing name_en")
            self.assertIn("type", it, "item missing type")
            self.assertIn("rarity", it, "item missing rarity")

    def test_monsters_have_required_fields(self):
        for m in self.lf["monsters"]:
            self.assertIn("id", m, "monster missing id")
            self.assertIn("name_en", m, "monster missing name_en")
            self.assertIn("level", m, "monster missing level")
            self.assertIn("grade", m, "monster missing grade")
            self.assertIn("drops", m, "monster missing drops")
            self.assertIn("zero_loot", m, "monster missing zero_loot")

    def test_maps_have_required_fields(self):
        for mp in self.lf["maps"]:
            self.assertIn("id", mp, "map missing id")
            self.assertIn("name_en", mp, "map missing name_en")
            self.assertIn("world_key", mp, "map missing world_key")

    # -- 2. Navigation structure ---------------------------------------------

    def test_index_has_nav_pills(self):
        for section in ("home", "characters", "items", "monsters", "maps"):
            self.assertIn(f'data-section="{section}"', self.index,
                          f"index.html missing nav pill for section: {section}")

    def test_index_has_section_view(self):
        self.assertIn('id="section-view"', self.index, "index.html missing section-view")
        self.assertIn('id="grid"', self.index, "index.html missing grid container")
        self.assertIn('id="modal"', self.index, "index.html missing modal")
        self.assertIn('id="search"', self.index, "index.html missing search input")

    def test_app_js_defines_all_sections(self):
        self.assertIn('const SECTIONS = {', self.js, "app.js missing SECTIONS constant")
        for section in ("home", "characters", "items", "monsters", "maps"):
            self.assertIn(f'"{section}"', self.js,
                          f"app.js SECTIONS missing entry: {section}")

    def test_navigate_function_exists(self):
        self.assertIn("function navigate(section, setup)", self.js,
                      "app.js missing navigate function")

    # -- 3. Data presentation components -------------------------------------

    def test_card_rendering_functions_exist(self):
        for fn in ("itemCard", "monsterCard", "characterCard", "mapCard"):
            self.assertIn(f"function {fn}", self.js,
                          f"app.js missing card function: {fn}")

    def test_detail_modal_functions_exist(self):
        for fn in ("openItem", "openMonster", "openCharacter", "openMap"):
            self.assertIn(f"function {fn}", self.js,
                          f"app.js missing modal function: {fn}")

    def test_modal_and_close_functions_exist(self):
        self.assertIn("function openModal(html)", self.js, "app.js missing openModal")
        self.assertIn("function closeModal()", self.js, "app.js missing closeModal")

    def test_click_delegate_routes_all_kinds(self):
        for kind in ("home", "section", "item", "monster", "character", "map", "goto"):
            self.assertIn(f'kind === "{kind}"', self.js,
                          f"click delegate missing route for: {kind}")

    # -- 4. Evidence handling ------------------------------------------------

    def test_evidence_badges_in_app_js(self):
        for badge in ("evidence-verified", "evidence-inferred", "evidence-unresolved",
                      "evidence-source-unverified"):
            self.assertIn(badge, self.js,
                          f"app.js missing evidence badge: {badge}")

    def test_evidence_badges_in_css(self):
        for badge in ("evidence-verified", "evidence-inferred", "evidence-unresolved",
                      "evidence-source-unverified"):
            self.assertIn(f".badge.{badge}", self.css,
                          f"styles.css missing evidence badge style: {badge}")

    def test_item_source_unverified_tag(self):
        self.assertIn("evidence-source-unverified", self.js,
                      "app.js missing item source-unverified tag")
        self.assertIn("No acquisition source confirmed in local data", self.js,
                      "app.js missing source-unverified message")

    # -- 5. Empty states -----------------------------------------------------

    def test_empty_state_function_exists(self):
        self.assertIn("function emptyState(tab)", self.js, "app.js missing emptyState")
        self.assertIn("No results match your filters", self.js,
                      "app.js missing no-results empty state")
        self.assertIn("No equipment sets are available in the loaded data", self.js,
                      "app.js missing no-sets empty state")

    def test_render_uses_empty_state(self):
        self.assertIn("emptyState(currentSection)", self.js,
                      "render() does not call emptyState")

    # -- 6. Search / filter / sort -------------------------------------------

    def test_filters_object_exists(self):
        self.assertIn("const filters = {", self.js, "app.js missing filters object")
        for key in ("search", "f1", "f2", "f3", "sort", "showZero", "showCodex", "verifiedSpawnsOnly"):
            self.assertIn(key, self.js, f"filters missing key: {key}")

    def test_current_list_function_exists(self):
        self.assertIn("function currentList()", self.js, "app.js missing currentList")

    def test_configure_toolbar_all_sections(self):
        for section in ("items", "monsters", "maps", "characters"):
            self.assertIn(f'section === "{section}"', self.js,
                          f"configureToolbar missing section: {section}")

    def test_search_input_wires_to_render(self):
        self.assertIn('filters.search = search.value', self.js,
                      "search input not wired to filters")
        self.assertIn("searchDebounceTimer", self.js,
                      "search debounce missing")

    # -- 7. Collapsible details ----------------------------------------------

    def test_toggle_map_monster_exists(self):
        self.assertIn("function toggleMapMonster(button)", self.js,
                      "app.js missing toggleMapMonster")
        self.assertIn("aria-expanded", self.js, "toggleMapMonster missing aria-expanded")
        self.assertIn("aria-controls", self.js,
                      "toggleMapMonster missing aria-controls")

    def test_map_monster_accordion_in_modal(self):
        self.assertIn("map-monster-disclosure", self.js,
                      "app.js missing map-monster-disclosure")

    # -- 8. Unreleased content tagging ---------------------------------------

    def test_unreleased_tagging_functions_exist(self):
        self.assertIn("function isUnreleasedMonster(m)", self.js,
                      "app.js missing isUnreleasedMonster")
        self.assertIn("function isUnreleasedItem(it)", self.js,
                      "app.js missing isUnreleasedItem")
        self.assertIn("Number(m.level) > 80", self.js,
                      "isUnreleasedMonster does not check Lv.80 cap")

    # -- 9. Mobile/desktop responsive CSS ------------------------------------

    def test_css_defines_grid_layout(self):
        self.assertIn(".grid", self.css, "CSS missing .grid")
        self.assertIn("display: grid", self.css, "CSS missing grid display")

    def test_css_has_media_queries(self):
        self.assertIn("@media", self.css, "CSS missing media queries")

    def test_css_defines_card_styles(self):
        for cls in (".card", ".home-card", ".map-artbox", ".drop-row"):
            self.assertIn(cls, self.css, f"CSS missing class: {cls}")

    # -- 10. Data pipeline untouched -----------------------------------------

    def test_no_file_writes_in_app_js(self):
        # app.js must only read data via fetch, never write canonical files.
        self.assertNotIn("localStorage.setItem", self.js,
                         "app.js must not write to localStorage")


if __name__ == "__main__":
    unittest.main(verbosity=2)
