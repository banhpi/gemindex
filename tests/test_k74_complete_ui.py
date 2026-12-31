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
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "static"
DATA = ROOT / "data"
INDEX_HTML = STATIC / "index.html"
APP_JS = STATIC / "js" / "app.js"
SEARCH_JS = STATIC / "js" / "search.js"
REFERENCE_JS = STATIC / "js" / "reference.js"
STYLES_CSS = STATIC / "css" / "styles.css"
REFERENCE_CSS = STATIC / "css" / "reference.css"
TOUCH_CSS = STATIC / "css" / "touch.css"
JS_FILES = (REFERENCE_JS, APP_JS, SEARCH_JS)
CSS_FILES = (REFERENCE_CSS, STYLES_CSS, TOUCH_CSS)
LOOT_FINDER = DATA / "gem_loot_finder.json"


def load_json(path: Path):
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def _css_media_matches(query: str, width: int, height: int) -> bool:
    """Evaluate the simple width/height/orientation media queries used by the UI."""
    for alternative in query.split(","):
        features = re.findall(r"\(([^()]+)\)", alternative)
        if not features:
            continue
        matched = True
        for raw in features:
            feature = raw.strip().lower()
            bounds = re.match(r"(min|max)-(width|height)\s*:\s*([0-9.]+)px$", feature)
            if bounds:
                limit = float(bounds.group(3))
                actual = width if bounds.group(2) == "width" else height
                matched = matched and (actual >= limit if bounds.group(1) == "min" else actual <= limit)
            elif feature.startswith("orientation:"):
                orient = feature.split(":", 1)[1].strip()
                matched = matched and (
                    (orient == "landscape" and width > height) or
                    (orient == "portrait" and height >= width)
                )
            else:
                matched = False
        if matched:
            return True
    return False


def _css_specificity(selector: str) -> tuple[int, int, int]:
    ids = len(re.findall(r"#[A-Za-z0-9_-]+", selector))
    classes = len(re.findall(r"\.[A-Za-z0-9_-]+|\[[^\]]+\]|::?[A-Za-z-]+(?:\([^)]*\))?", selector))
    rest = re.sub(r"#[A-Za-z0-9_-]+|\.[A-Za-z0-9_-]+|\[[^\]]+\]|::?[A-Za-z-]+(?:\([^)]*\))?", " ", selector)
    elements = len([token for token in re.split(r"[\s>+~]+", rest) if token and token != "*"])
    return (ids, classes, elements)


def _css_value(css: str, selectors: tuple[str, ...], prop: str, width: int, height: int) -> str | None:
    """Resolve one CSS property for elements matching any selector at a viewport size.

    Follows source order, media queries and selector specificity like a browser, so a
    later override (the cause of the landscape bugs) fails this check directly.
    """
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    wanted = { " ".join(selector.split()) for selector in selectors }
    found: list[tuple[tuple[int, int, int], int, str]] = []
    order = 0

    def walk(text: str, media_ok: bool) -> None:
        nonlocal order
        index = 0
        length = len(text)
        while index < length:
            while index < length and text[index].isspace():
                index += 1
            if index >= length:
                break
            if text[index] == "@":
                head = index
                while head < length and text[head] not in "{;":
                    head += 1
                prelude = text[index:head].strip()
                if head >= length:
                    break
                if text[head] == ";":
                    index = head + 1
                    continue
                depth = 0
                end = head
                while end < length:
                    if text[end] == "{":
                        depth += 1
                    elif text[end] == "}":
                        depth -= 1
                        if depth == 0:
                            break
                    end += 1
                inner = text[head + 1:end]
                if prelude.lower().startswith("@media"):
                    walk(inner, media_ok and _css_media_matches(prelude[6:].strip(), width, height))
                elif prelude.lower().startswith("@supports"):
                    walk(inner, media_ok)
                index = end + 1
                continue
            brace = text.find("{", index)
            if brace == -1:
                break
            end = text.find("}", brace)
            if end == -1:
                break
            selector_text = text[index:brace]
            body = text[brace + 1:end]
            if media_ok:
                for selector in selector_text.split(","):
                    normalized = " ".join(selector.split())
                    if normalized not in wanted:
                        continue
                    for declaration in body.split(";"):
                        if ":" not in declaration:
                            continue
                        name, value = declaration.split(":", 1)
                        if name.strip().lower() == prop:
                            found.append((_css_specificity(normalized), order, value.strip()))
                            order += 1
            index = end + 1

    walk(css, True)
    if not found:
        return None
    found.sort(key=lambda item: (item[0], item[1]))
    return found[-1][2]


class K74CompleteUITests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.index = INDEX_HTML.read_text(encoding="utf-8") if INDEX_HTML.exists() else ""
        cls.js = "\n".join(p.read_text(encoding="utf-8") for p in JS_FILES if p.exists())
        cls.css = "\n".join(p.read_text(encoding="utf-8") for p in CSS_FILES if p.exists())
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

    def test_shared_drop_rate_helper(self):
        self.assertIn("function dropRateBadgeHtml(rate, nativeSource)", self.js)
        self.assertIn("Rate unavailable", self.js)
        self.assertNotIn("const provCls = provenanceBadgeClass(prov.label);", self.js)
        self.assertGreaterEqual(self.js.count("dropRateBadgeHtml("), 4, "shared drop-rate badge helper is reused")
        self.assertIn("static/js/reference.js", self.index)
        self.assertIn("static/js/search.js", self.index)
        self.assertLess(self.index.index("static/js/reference.js"), self.index.index("static/js/app.js"))
        self.assertGreater(self.index.index("static/js/search.js"), self.index.index("static/js/app.js"))
        self.assertIn("static/css/touch.css?v=40", self.index)
        self.assertIn("static/css/reference.css?v=36", self.index)

    def test_large_list_paging(self):
        self.assertIn("const ITEM_PAGE_SIZE = 120;", self.js)
        self.assertIn('data-act="items-show-more"', self.js)
        self.assertIn('kind === "items-show-more"', self.js)
        self.assertIn("const REFERENCE_PAGE_SIZE = 60;", self.js)
        self.assertIn("function referenceShowMoreHtml(total, shown)", self.js)
        self.assertIn('data-act="reference-show-more"', self.js)
        self.assertIn('kind === "reference-show-more"', self.js)
        self.assertIn("Showing ${shown.length} of ${list.length} items", self.js)
        self.assertIn(".list-more, .ref-more", self.css)

    def test_keyboard_search_and_focus_trap(self):
        self.assertIn("function handleGlobalSearchInputKey(", self.js)
        self.assertIn("function globalSearchNextIndex(", self.js)
        self.assertIn("aria-activedescendant", self.js)
        self.assertIn("function globalSearchResultRows(", self.js)
        node = shutil.which("node")
        if not node:
            self.skipTest("node unavailable")
        result = subprocess.run(
            [node, str(ROOT / "tests" / "test_accessibility_keyboard_ui.js")],
            capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_consolidated_touch_rules(self):
        marker = "Consolidated touch rules (<=900 px and short landscape phones)"
        self.assertIn(marker, self.css, "consolidated touch section exists")
        tail = self.css[self.css.index(marker):]
        head = self.css[:self.css.index(marker)]
        for rule in (
            "button:not([hidden]),",
            ".btn.sm { min-height: 44px; }",
            ".btn.modal-close { min-width: 44px; min-height: 44px; font-size: 20px; }",
            ".home-btn { width: 44px; height: 44px; }",
            ".sub-nav { flex-wrap: wrap; overflow-x: visible;",
            ".sub-btn { flex: 0 0 auto; min-height: 44px; padding: 8px 12px; }",
            ".grid.grid--farm, .grid.grid--bosses { grid-template-columns: 1fr; }",
            ".k87-chip, button.k87-chip { min-height: 44px; }",
            ".map-item-search, .map-chip, .map-show-all, .map-jump-btn, .map-stats-btn, .map-region-monster-btn { min-height: 44px; }",
            ".map-exit-btn, .map-exit-plain, .map-back-btn, .map-waypoint-btn { min-height: 44px; }",
            ".ref-tab, .ref-filter { min-height: 44px; }",
            ".coll-star, .coll-pet-actions .coll-star { width: 44px; height: 44px; min-width: 44px; }",
            ".coll-check--compact, .coll-check--icon { min-width: 44px; }",
            ".k87-preset { min-width: 44px; }",
            ".browse-bar .btn { min-height: 44px; }",
            ".profile-source summary, .k84-details > summary, .k85-raw-details > summary, .k85-excl-select > summary, .k85-excl-random > summary, .k50-collapsible-section summary, details > summary { min-height: 44px; }",
            ".coll-check, .coll-check--compact { min-height: 44px; }",
            ".coll-inline-link.coll-hero-name { min-width: 44px; min-height: 44px; }",
            ".coll-hero-grow-range { min-height: 44px; }",
            "@media (max-height: 480px) and (orientation: landscape)",
        ):
            self.assertIn(rule, tail, f"consolidated touch section owns: {rule}")
        # Touch target sizing stays here; heading, modal and Collection layout stays with its components.
        self.assertNotIn(".section-head", tail)
        self.assertNotIn(".coll-hero-grow-field", tail)
        self.assertNotIn("flex: 1 0 100%", tail)
        # Old duplicate touch blocks are gone from the general rules.
        self.assertNotIn("K74: Touch targets", self.css)
        self.assertNotIn(".btn, .top-pill, .sub-btn { min-height: 44px; }", head)
        self.assertNotIn(".home-btn { width: 40px; height: 40px; }", head)
        self.assertNotIn(".update-chip { width: 40px; min-width: 40px; height: 40px; min-height: 40px;", head)
        # Desktop controls raised to 40 px (mouse-sized controls get more room).
        self.assertIn("min-height: 40px;", head)
        self.assertIn(".sub-btn { display: inline-flex; align-items: center; justify-content: center;", head)
        self.assertIn(".top-search-input { flex: 1; min-width: 0; width: 100%; height: 40px;", head)

    def test_short_landscape_cascade(self):
        def value(selector, prop, width, height, *also):
            return _css_value(self.css, (selector, *also), prop, width, height)

        # Map preview stays pinned in short landscape and fits the modal; portrait keeps its static flow.
        self.assertEqual(value(".map-preview-panel", "position", 844, 390), "sticky")
        self.assertEqual(value(".map-preview-panel", "top", 844, 390), "0")
        self.assertIn("clamp(170px, calc(100vh - 182px), 303px)", value(".map-artbox--detail", "width", 844, 390))
        self.assertEqual(value(".map-artbox--detail", "max-height", 844, 390), "none")
        self.assertEqual(value(".map-preview-panel", "position", 390, 844), "static")

        # Section headings keep a readable title beside an inline sub-nav only in short landscape.
        self.assertEqual(value(".section-head", "flex-wrap", 844, 390), "wrap")
        self.assertEqual(value(".section-head > div:first-child", "flex", 844, 390), "1 1 150px")
        self.assertEqual(value(".sub-nav", "flex", 844, 390), "0 1 auto")
        self.assertEqual(value(".sub-nav", "width", 844, 390), "auto")
        self.assertEqual(value(".sub-nav", "flex", 390, 844), "1 0 100%")
        self.assertEqual(value(".sub-nav", "width", 390, 844), "100%")

        # Hero modal stacks the portrait above the identity in short landscape; portrait keeps the row layout.
        self.assertEqual(value(".k78-hero-head", "flex-direction", 844, 390), "column")
        self.assertEqual(value(".k78-hero-head", "gap", 844, 390), "7px")
        self.assertEqual(value(".k78-hero-id", "padding-right", 844, 390), "0")
        self.assertEqual(value(".k78-hero-side .k78-facts", "display", 844, 390), "block")
        self.assertEqual(value(".k78-hero-head", "flex-direction", 390, 844), "row")
        self.assertEqual(value(".k78-hero-id", "padding-right", 390, 844), "38px")
        self.assertEqual(value(".k78-hero-side .k78-facts", "display", 768, 1024), "grid")
        self.assertEqual(value(".modal-panel--hero .k84-tabs", "flex-wrap", 844, 390), "nowrap")
        self.assertEqual(value(".modal-panel--hero .k84-tab", "font-size", 844, 390), "11.5px")
        self.assertEqual(value(".k84-tabs", "flex-wrap", 390, 844), "wrap")
        # Phone portrait folds profile copy behind a summary so tab content starts in view.
        self.assertEqual(value(".modal-panel--hero .k78-hero-name", "font-size", 390, 844), "1.45rem")
        more_toggle = (".k78-hero-more-toggle", ".modal-panel--hero .k78-hero-more-toggle")
        self.assertEqual(value(".k78-hero-more-toggle", "display", 390, 844, *more_toggle), "flex")
        self.assertEqual(value(".k78-hero-more-toggle", "display", 844, 390, *more_toggle), "none")
        # aria-expanded owns the fold; portrait CSS hides the closed body, wide layouts always show it.
        more_body = (".k78-hero-more-body", '.modal-panel--hero .k78-hero-more-toggle[aria-expanded="false"] + .k78-hero-more-body')
        self.assertEqual(value(".k78-hero-more-body", "display", 390, 844, *more_body), "none")
        self.assertEqual(value(".k78-hero-more-body", "display", 844, 390, *more_body), "flex")
        self.assertIn("minmax(170px, 200px)", value(".k78-hero-layout", "grid-template-columns", 568, 320))
        self.assertIn("minmax(170px, 200px)", value(".k78-hero-layout", "grid-template-columns", 640, 360))
        self.assertIn("minmax(170px, 200px)", value(".k78-hero-layout", "grid-template-columns", 667, 375))
        self.assertIn("minmax(170px, 200px)", value(".k78-hero-layout", "grid-template-columns", 700, 375))
        self.assertIn("minmax(200px, 250px)", value(".k78-hero-layout", "grid-template-columns", 701, 360))
        self.assertIn("minmax(200px, 250px)", value(".k78-hero-layout", "grid-template-columns", 844, 390))
        self.assertEqual(value(".k78-hero-side .char-portrait", "width", 568, 320), "88px")
        self.assertEqual(value(".k78-hero-side .char-portrait", "width", 667, 375), "88px")
        self.assertEqual(value(".k78-hero-side .char-portrait", "width", 701, 360), "104px")
        self.assertEqual(value(".k78-hero-side .char-portrait", "width", 844, 390), "104px")

        # Local search is visible in phone toolbars; short landscape keeps Filter, search and Sort on one row.
        self.assertEqual(value(".toolbar > #search", "display", 390, 844), "block")
        self.assertEqual(value(".toolbar > #search", "grid-row", 390, 844), "2")
        self.assertEqual(value(".toolbar > #search", "display", 844, 390), "block")
        self.assertEqual(value(".toolbar > #search", "grid-column", 844, 390), "2")
        self.assertEqual(value(".toolbar > #search", "grid-row", 844, 390), "1")
        self.assertEqual(value(".toolbar-sort", "grid-column", 844, 390), "3")
        self.assertEqual(value(".toolbar > #search", "display", 568, 320), "block")
        self.assertEqual(value(".top-search-input", "padding", 320, 640), "8px 8px")
        self.assertEqual(value(".top-search-input", "padding", 390, 844), "8px 12px")

        # Hero costume cards use two compact columns in short landscape; desktop keeps auto-fill.
        self.assertEqual(value(".modal-panel--hero .k91-costume-grid", "grid-template-columns", 568, 320), "repeat(2, minmax(0, 1fr))")
        self.assertEqual(value(".modal-panel--hero .k91-costume-grid", "grid-template-columns", 844, 390), "repeat(2, minmax(0, 1fr))")
        self.assertEqual(value(".modal-panel--hero .k91-currency-legend", "padding", 568, 320), "4px 7px")
        self.assertEqual(value(".k91-costume-grid", "grid-template-columns", 1360, 950), "repeat(auto-fill, minmax(190px, 1fr))")

        # Very short landscape screens hide the map hint so the sticky preview fits; taller screens keep it.
        self.assertEqual(value(".map-loc-legend-hint", "display", 568, 320), "none")
        self.assertEqual(value(".map-loc-legend-hint", "display", 1360, 320), "none")
        self.assertNotEqual(value(".map-loc-legend-hint", "display", 844, 390), "none")
        self.assertNotEqual(value(".map-loc-legend-hint", "display", 1360, 341), "none")

        # Reference width uses the modal hook: full width on phones, 980 px cap on desktop, 340 px portrait cap.
        ref = ".modal-panel--reference"
        self.assertEqual(value(ref, "--modal-width", 568, 320), "100%")
        self.assertEqual(value(ref, "--modal-width", 844, 390), "100%")
        self.assertEqual(value(ref, "--modal-width", 1360, 950), "min(980px, 96vw)")
        self.assertEqual(value(".modal-panel", "width", 1360, 950, ref), "var(--modal-width, clamp(340px, 60vw, 1000px))")
        self.assertEqual(value(".modal-panel", "width", 390, 844, ref), "min(92vw, 340px)")

        # Collection summaries stay compact in short landscape but stack in portrait.
        self.assertEqual(value(".coll-view", "gap", 844, 390), "8px")
        self.assertEqual(value(".coll-summary", "flex-direction", 844, 390), "row")
        self.assertEqual(value(".coll-summary", "flex-direction", 390, 844), "column")
        self.assertEqual(value(".coll-inline-link.coll-hero-name", "min-width", 390, 844), "44px")
        self.assertIsNone(value(".coll-inline-link.coll-hero-name", "min-width", 1360, 950))

        # Phone row names wrap to two lines (three at 320 px) instead of one-line ellipsis.
        self.assertEqual(value(".c-row-name", "-webkit-line-clamp", 390, 844), "2")
        self.assertEqual(value(".c-row-name", "-webkit-line-clamp", 844, 390), "2")
        self.assertEqual(value(".c-row-name", "-webkit-line-clamp", 320, 640), "3")
        self.assertIsNone(value(".c-row-name", "-webkit-line-clamp", 1360, 950))

        # Locked Collection rows hide their disabled sliders on phones but keep them on desktop.
        locked = (".coll-hero-grow-field", ".coll-hero-grow-row.is-locked .coll-hero-grow-field")
        self.assertEqual(value(".coll-hero-grow-field", "display", 844, 390, *locked[1:]), "none")
        self.assertEqual(value(".coll-hero-grow-field", "display", 390, 844, *locked[1:]), "none")
        self.assertEqual(value(".coll-hero-grow-field", "display", 1360, 950, *locked[1:]), "flex")


if __name__ == "__main__":
    unittest.main(verbosity=2)
