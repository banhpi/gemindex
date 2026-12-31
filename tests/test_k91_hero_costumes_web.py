#!/usr/bin/env python3
"""Integration tests for the K91 hero costumes web export, route and UI wiring."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PIPELINE = ROOT / "data" / "research" / "k91_hero_costumes_pipeline"
WEB_FILE = PIPELINE / "web" / "k91_hero_costumes_web.json"
FULL_FILE = PIPELINE / "outputs" / "k91_hero_costumes.json"
VALIDATION_FILE = PIPELINE / "outputs" / "k91_validation.json"
APP_JS = ROOT / "static" / "js" / "app.js"
STYLES = ROOT / "static" / "css" / "styles.css"
TOUCH = ROOT / "static" / "css" / "touch.css"
INDEX_HTML = ROOT / "static" / "index.html"
SERVER = ROOT / "server.py"
COSTUME_IMAGES = ROOT / "static" / "images" / "costumes"


class K91HeroCostumesWebTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.payload = json.loads(WEB_FILE.read_text(encoding="utf-8"))
        cls.full = json.loads(FULL_FILE.read_text(encoding="utf-8"))
        cls.validation = json.loads(VALIDATION_FILE.read_text(encoding="utf-8"))
        cls.js = "\n".join((APP_JS.parent / name).read_text(encoding="utf-8") for name in ("reference.js", "app.js", "search.js"))
        cls.css = "\n".join((ROOT / "static" / "css" / name).read_text(encoding="utf-8") for name in ("reference.css", "styles.css", "touch.css"))
        cls.index = INDEX_HTML.read_text(encoding="utf-8")
        cls.server = SERVER.read_text(encoding="utf-8")

    def test_web_schema_and_counts(self):
        self.assertEqual(self.payload["schema"], "k91.hero_costumes.web.v1")
        self.assertTrue(self.payload["validated"])
        self.assertTrue(self.validation["all_checks_pass"])
        self.assertEqual(len(self.validation["checks"]), 22)
        counts = self.payload["counts"]
        self.assertEqual(counts["heroes_with_costumes"], 75)
        self.assertEqual(counts["heroes_with_weapon_costumes"], 75)
        self.assertEqual(counts["costumes"], 259)
        self.assertEqual(counts["outfits"], 129)
        self.assertEqual(counts["weapon_costumes"], 130)
        self.assertEqual(counts["default_costumes"], 150)
        self.assertEqual(counts["default_outfits"], 75)
        self.assertEqual(counts["default_weapons"], 75)
        self.assertEqual(counts["purchaseable"], 109)
        self.assertEqual(counts["purchaseable_outfits"], 54)
        self.assertEqual(counts["purchaseable_weapons"], 55)
        self.assertEqual(counts["priced"], 109)
        self.assertEqual(counts["with_images"], 259)
        self.assertEqual(counts["missing_english_names"], 0)
        self.assertEqual(counts["currencies"], 3)
        self.assertEqual(counts["currency_usage"], {"4022310001": 80, "4022410001": 27, "4022413001": 2})
        self.assertEqual(counts["costume_table_rows"], 592)
        self.assertEqual(counts["shop_table_rows"], 341)
        self.assertEqual(counts["item_costume_map_rows"], 461)
        self.assertEqual(counts["item_costume_map_runs"], 7)
        self.assertEqual(counts["shop_costume_rows"], 109)
        self.assertEqual(len(self.payload["heroes"]), 75)
        self.assertEqual(len(self.payload["currencies"]), 3)

    def test_costume_samples_and_costs(self):
        clair = {c["index"]: c for c in self.payload["heroes"]["CLAIR2"]["costumes"]}
        self.assertEqual(len(clair), 4)
        self.assertEqual((clair[1069000]["name"], clair[1069000]["kind"], clair[1069000]["default"], clair[1069000]["cost"]), ("Newly Attired Cannon Shooter Claire", "outfit", True, None))
        self.assertEqual((clair[2069000]["name"], clair[2069000]["kind"], clair[2069000]["default"], clair[2069000]["cost"]), ("Shooting Cannon", "weapon", True, None))
        self.assertEqual(clair[2069000]["image"], "/static/images/costumes/clair2_2069000.webp")
        sunset = clair[1069001]
        self.assertEqual((sunset["name"], sunset["purchase_able"], sunset["cost"]["amount"]), ("Sunset Rouge", True, 9))
        self.assertEqual(sunset["cost"]["currency_item_id"], 4022310001)
        self.assertEqual(sunset["cost"]["currency_name"], "Normal Costume Ticket")
        school = clair[1069003]
        self.assertEqual((school["name"], school["cost"]["amount"]), ("Shooter School Outfit", 6))
        self.assertEqual(school["cost"]["currency_item_id"], 4022410001)
        self.assertEqual(school["cost"]["currency_name"], "Special Costume Ticket")
        self.assertEqual(school["image"], "/static/images/costumes/clair2_1069003.webp")

        jaina = {c["index"]: c for c in self.payload["heroes"]["JAINA"]["costumes"]}
        self.assertEqual(len(jaina), 4)
        self.assertEqual(jaina[1081001]["cost"]["currency_item_id"], 4022413001)
        self.assertEqual(jaina[1081001]["cost"]["currency_name"], "Jaina Exclusive Costume Ticket")
        self.assertEqual(jaina[1081001]["cost"]["amount"], 5)
        self.assertEqual(jaina[1081001]["cost"]["currency_icon"], "/static/images/costumes/currency_4022413001.webp")
        self.assertEqual((jaina[2081000]["name"], jaina[2081000]["default"], jaina[2081000]["cost"]), ("Divine Shotgun", True, None))
        self.assertEqual((jaina[2081002]["name"], jaina[2081002]["kind"], jaina[2081002]["cost"]["currency_item_id"], jaina[2081002]["cost"]["amount"]), ("Black Dragonic Shotgun", "weapon", 4022413001, 5))
        self.assertEqual(jaina[2081002]["image"], "/static/images/costumes/jaina_2081002.webp")

        retiff = {c["index"]: c for c in self.payload["heroes"]["RETIFF"]["costumes"]}
        self.assertEqual(len(retiff), 5)
        self.assertEqual((retiff[1001001]["cost"]["amount"], retiff[1001003]["cost"]["amount"]), (7, 9))
        self.assertEqual((retiff[2001000]["name"], retiff[2001000]["kind"], retiff[2001000]["default"], retiff[2001000]["cost"]), ("Iron Sword & Tower Shield", "weapon", True, None))
        self.assertEqual((retiff[2001002]["name"], retiff[2001002]["cost"]["amount"], retiff[2001002]["cost"]["currency_item_id"]), ("Black Dragonic Sword & Black Dragonic Shield", 5, 4022310001))

        # Weapons whose shop links live outside the old 378-record run.
        lisa = {c["index"]: c for c in self.payload["heroes"]["LISA"]["costumes"]}
        self.assertEqual((lisa[2025003]["name"], lisa[2025003]["kind"], lisa[2025003]["cost"]["amount"], lisa[2025003]["cost"]["currency_item_id"]), ("Sharpened Spade", "weapon", 6, 4022410001))
        backho = {c["index"]: c for c in self.payload["heroes"]["BACKHO"]["costumes"]}
        self.assertEqual((backho[2041002]["name"], backho[2041002]["kind"], backho[2041002]["cost"]["amount"], backho[2041002]["cost"]["currency_item_id"]), ("Emperor", "weapon", 6, 4022410001))

        currency_names = {cur["name"] for cur in self.payload["currencies"].values()}
        self.assertEqual(currency_names, {"Normal Costume Ticket", "Special Costume Ticket", "Jaina Exclusive Costume Ticket"})
        self.assertNotIn("GARCIA", self.payload["heroes"])

    def test_all_images_exist_and_small(self):
        images = []
        for hero in self.payload["heroes"].values():
            for costume in hero["costumes"]:
                self.assertTrue(costume["image"].startswith("/static/images/costumes/"), costume["image"])
                path = ROOT / costume["image"].lstrip("/")
                self.assertTrue(path.is_file(), costume["image"])
                self.assertLess(path.stat().st_size, 80_000, costume["image"])
                images.append(path)
        self.assertEqual(len(images), 259)
        for cur in self.payload["currencies"].values():
            self.assertTrue((ROOT / cur["icon"].lstrip("/")).is_file(), cur["icon"])

    def test_source_evidence_and_notes(self):
        source = self.full["source"]
        self.assertEqual(source["costume_table"], {"name": "cCostumeBasicTable", "count_offset": 51055429, "rows": 592})
        self.assertEqual(source["shop_table"], {"name": "cShopBasicTable", "count_offset": 50198263, "rows": 341})
        self.assertEqual(source["item_costume_map"], {
            "offset": 45881346, "record_size": 34, "rows": 461, "runs": 7,
            "run_offsets": [45881346, 45914802, 45915482, 45916026, 45916944, 45917930, 45919800],
        })
        self.assertEqual(source["catalog_pairs"], 9290)
        notes = " ".join(self.payload["notes"])
        self.assertIn("not checked in game", notes)
        self.assertIn("no costume shop row has an active discount", notes)
        self.assertIn("COSTUME_TYPE 1", notes)
        self.assertIn("COSTUME_TYPE 2", notes)
        self.assertIn("pose packages are excluded", notes)

    def test_app_boot_and_helpers_wired(self):
        self.assertIn("heroCostumes: null", self.js)
        self.assertIn('fetch("/data/k91_hero_costumes.json")', self.js)
        self.assertIn("DB.heroCostumes = heroCostumes", self.js)
        for fn in (
            "function k91HeroCostumesFor(code)",
            "function k91CurrencyFor(data, cost)",
            "function k91CostHtml(data, costume)",
            "function k91CostumeCardHtml(data, costume)",
            "function k91CostumesPanelHtml(entry)",
        ):
            self.assertIn(fn, self.js)
        self.assertIn("Default weapon · not sold", self.js)
        self.assertIn("Weapon costumes <span class=\"k91-costume-group-count\">", self.js)
        self.assertIn('["costumes", `Costumes <span class="k84-tab-count">', self.js)
        self.assertIn('data-tab="${tabId}"', self.js)
        self.assertIn('data-panel="costumes"', self.js)
        self.assertIn("k91-costume-card", self.js)
        self.assertIn("k91-currency-legend", self.js)
        self.assertIn("k84OverviewHtml(active, heroDetail, stances)", self.js)
        self.assertIn("k91CostumesPanelHtml(heroCostumes)", self.js)

    def test_css_and_cache_version(self):
        base_start = self.css.find("/* ---------------- K91 hero costumes tab ---------------- */")
        self.assertGreater(base_start, 0, "K91 base CSS block must exist")
        for cls in (
            ".k91-costume-grid", ".k91-costume-card", ".k91-costume-img",
            ".k91-costume-body", ".k91-costume-title", ".k91-costume-meta",
            ".k91-costume-costline", ".k91-costume-note", ".k91-badge",
            ".k91-badge--default", ".k91-badge--warn", ".k91-badge--weapon",
            ".k91-costume-img--weapon", ".k91-costume-group-head", ".k91-costume-group-count",
            ".k91-currency-legend",
            ".k91-legend-item", ".k91-cost", ".k91-cost-icon", ".k91-cost-amount",
            ".k91-cost-label", ".k84-tab-count", ".k84-tab-link",
            ".coll-hero-grow-row.is-locked", ".coll-growth-locked",
        ):
            self.assertIn(cls, self.css)
        self.assertIn("styles.css?v=51", self.index)
        self.assertIn("touch.css?v=40", self.index)
        self.assertIn("app.js?v=58", self.index)
        self.assertIn(".k91-costume-grid", self.css[base_start:])
        self.assertIn(".coll-hero-grow-range { min-height: 44px; }", self.css)

    def test_server_route_serves_export_and_images(self):
        self.assertIn('@app.get("/data/k91_hero_costumes.json")', self.server)
        self.assertIn("k91_hero_costumes_web.json", self.server)
        try:
            from fastapi.testclient import TestClient
        except Exception as exc:  # pragma: no cover
            self.skipTest(f"TestClient unavailable: {exc}")
        if str(ROOT) not in sys.path:
            sys.path.insert(0, str(ROOT))
        try:
            import server
        except Exception as exc:  # pragma: no cover
            self.skipTest(f"server import unavailable: {exc}")
        client = TestClient(server.app)
        response = client.get("/data/k91_hero_costumes.json")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["schema"], "k91.hero_costumes.web.v1")
        self.assertEqual(len(payload["heroes"]), 75)
        self.assertEqual(payload["heroes"]["CLAIR2"]["costumes"][1]["cost"]["amount"], 9)
        self.assertEqual((payload["heroes"]["CLAIR2"]["costumes"][3]["name"], payload["heroes"]["CLAIR2"]["costumes"][3]["kind"]), ("Shooting Cannon", "weapon"))
        image = client.get("/static/images/costumes/clair2_1069001.webp")
        self.assertEqual(image.status_code, 200)
        self.assertEqual(image.headers.get("content-type"), "image/webp")
        weapon_image = client.get("/static/images/costumes/clair2_2069000.webp")
        self.assertEqual(weapon_image.status_code, 200)
        self.assertEqual(weapon_image.headers.get("content-type"), "image/webp")
        icon = client.get("/static/images/costumes/currency_4022413001.webp")
        self.assertEqual(icon.status_code, 200)
        self.assertEqual(icon.headers.get("content-type"), "image/webp")

    def test_packaging_and_updater_wiring(self):
        web_rel = "data/research/k91_hero_costumes_pipeline/web/k91_hero_costumes_web.json"
        full_rel = "data/research/k91_hero_costumes_pipeline/outputs/k91_hero_costumes.json"
        package = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
        self.assertIn(web_rel, package["build"]["files"])
        android = (ROOT / "android" / "build_apk.py").read_text(encoding="utf-8")
        self.assertIn('"data/k91_hero_costumes.json": "data/research/k91_hero_costumes_pipeline/web/k91_hero_costumes_web.json"', android)
        release = (ROOT / "tools" / "release_package.py").read_text(encoding="utf-8")
        self.assertIn(web_rel, release)
        self.assertIn('"static/images/costumes/**"', release)
        if not (ROOT / "updater" / "manifest.py").is_file():
            return
        if str(ROOT) not in sys.path:
            sys.path.insert(0, str(ROOT))
        from updater.manifest import production_manifest

        manifest = production_manifest()
        steps = {s.id: s for s in manifest.steps}
        self.assertIn("k91_hero_costumes", steps)
        self.assertIn("k91_hero_costumes_web", steps)
        self.assertEqual(steps["k91_hero_costumes"].script, "data/research/k91_hero_costumes_pipeline/build_k91_hero_costumes.py")
        self.assertEqual(steps["k91_hero_costumes_web"].script, "data/research/k91_hero_costumes_pipeline/build_k91_web.py")
        self.assertIn(full_rel, steps["k91_hero_costumes"].outputs)
        self.assertIn("data/research/k91_hero_costumes_pipeline/outputs/k91_validation.json", steps["k91_hero_costumes"].outputs)
        self.assertIn(web_rel, steps["k91_hero_costumes_web"].outputs)
        self.assertIn(full_rel, manifest.outputs())
        self.assertIn(web_rel, manifest.outputs())
        order = [s.id for s in manifest.steps]
        self.assertLess(order.index("k78_heroes"), order.index("k91_hero_costumes"))
        self.assertLess(order.index("k91_hero_costumes"), order.index("k91_hero_costumes_web"))


if __name__ == "__main__":
    unittest.main()
