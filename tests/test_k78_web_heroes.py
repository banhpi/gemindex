#!/usr/bin/env python3
"""Focused checks for the K78 hero data used by the GEM Index web UI."""
from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import re
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PIPELINE = ROOT / "data" / "research" / "k78_hero_pipeline"
WEB_FILE = PIPELINE / "web" / "k78_heroes_web.json"
BUILDER = PIPELINE / "build_k78_hero_web.py"
PREVIEW_FILE = ROOT / "static" / "data" / "character_assets_preview.json"
PORTRAIT_MANIFEST = PIPELINE / "web" / "hero_portraits.json"
PORTRAIT_DIR = ROOT / "static" / "images" / "characters" / "portraits"
STANCE_ICON_DIR = ROOT / "static" / "images" / "characters" / "stances"
APP_JS = ROOT / "static" / "js" / "app.js"
STYLES_CSS = ROOT / "static" / "css" / "styles.css"
SERVER_PY = ROOT / "server.py"


def load_builder():
    spec = importlib.util.spec_from_file_location("build_k78_hero_web", BUILDER)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


class K78WebHeroTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.payload = json.loads(WEB_FILE.read_text(encoding="utf-8"))
        cls.heroes = {h["code"]: h for h in cls.payload["heroes"]}
        cls.preview = json.loads(PREVIEW_FILE.read_text(encoding="utf-8"))["characters"]

    def test_export_exists_and_matches_builder(self):
        builder = load_builder()
        fresh = builder.build_payload(
            PIPELINE / "outputs" / "k78_heroes.json", PREVIEW_FILE
        )
        self.assertEqual(self.payload, fresh)
        self.assertEqual(self.payload["schema"], "k78.hero.web.v1")
        self.assertEqual(self.payload["hero_count"], 149)
        self.assertEqual(self.payload["group_count"], 116)
        self.assertEqual(len(self.heroes), 149)
        self.assertEqual(
            self.payload["source_sha256"],
            hashlib.sha256(
                (PIPELINE / "outputs" / "k78_heroes.json").read_bytes()
            ).hexdigest(),
        )

    def test_roster_counts_and_variant_groups(self):
        cats = {}
        groups = {}
        for hero in self.payload["heroes"]:
            cats[hero["category"]] = cats.get(hero["category"], 0) + 1
            groups.setdefault(hero["variant_group"], []).append(hero)
        self.assertEqual(cats, {"Starter": 10, "Recruit": 63, "Scout": 76})
        self.assertEqual(len(groups), 116)
        multi = [g for g in groups.values() if len(g) > 1]
        self.assertEqual(len(multi), 31)
        with_scout = [g for g in multi if any(h["category_key"] == "scout" for h in g)]
        self.assertEqual(len(with_scout), 30)
        self.assertEqual(
            sorted(g[0]["variant_group"] for g in multi if not any(h["category_key"] == "scout" for h in g)),
            ["Catherine"],
        )
        self.assertEqual(sum(1 for h in self.payload["heroes"] if h["roster_number"] is None), 32)
        self.assertEqual(sum(len(h["stances"]) for h in self.payload["heroes"]), 266)
        self.assertEqual(sum(len(st["skills"]) for h in self.payload["heroes"] for st in h["stances"]), 1028)

        preview_by_code = {str(p["code"]).lower(): p for p in self.preview}
        for hero in self.payload["heroes"]:
            p = preview_by_code.get(hero["code"].lower())
            if p:
                expected = re.sub(r"\s+\d+$", "", p["name"])
                self.assertEqual(hero["variant_group"], expected, hero["code"])
                self.assertEqual(hero["icon"], p["icon"], hero["code"])
                self.assertTrue(hero["icon_missing"] is False, hero["code"])
            else:
                self.assertEqual(hero["code"], "WANIDA")

        self.assertEqual(sum(1 for h in self.payload["heroes"] if h["portrait"]), 149)
        self.assertEqual(
            [h["code"] for h in self.payload["heroes"] if h["portrait_missing"]],
            [],
        )
        for hero in self.payload["heroes"]:
            self.assertTrue(
                hero["portrait"].startswith("/static/images/characters/portraits/IMG_Portrait_PC_"),
                hero["code"],
            )
            self.assertEqual(hero["portrait_asset_key"], Path(hero["portrait"]).stem, hero["code"])
            self.assertEqual(hero["portrait_size"], [512, 512], hero["code"])
            self.assertTrue((ROOT / hero["portrait"].lstrip("/")).is_file(), hero["code"])

    def test_irawan_profile_and_raw_skill_values(self):
        h = self.heroes["IRAWAN"]
        self.assertEqual(
            (h["name"], h["roster_label"], h["category"], h["category_key"]),
            ("Irawan", "#028", "Recruit", "recruit"),
        )
        self.assertEqual((h["job"], h["attack"], h["gender"], h["create_level"]), ("Fighter", "Melee", "Male", 30))
        self.assertTrue(h["bio"].startswith("A fighter from Ciam"))
        self.assertEqual(h["progression"], {"max_levels": [60, 80], "awakening_group": 2})
        self.assertEqual(h["gaps"], {
            "stances_missing": False, "stance_desc": 0, "stance_resource": 2,
            "stance_icon": 0, "stance_name": 0, "skill_name": 0, "slots": 7, "passives": 2,
        })
        self.assertEqual(len(h["stances"]), 2)
        earth, fire = h["stances"]
        self.assertEqual((earth["index"], earth["name"]), (1028101, "Master’s Book of Earth"))
        self.assertTrue(earth["desc_missing"] is False)
        self.assertEqual(
            earth["desc"],
            "A melee stance focused on close-range combat, where Irawan delivers fast and powerful punches.",
        )
        self.assertTrue(earth["icon_missing"] is False)
        self.assertEqual(earth["icon"], "/static/images/characters/stances/SPR_Icon_Stance_MartialArtsEarth.webp")
        self.assertTrue((ROOT / earth["icon"].lstrip("/")).is_file())
        self.assertTrue(earth["resource_missing"] is True)
        self.assertEqual(earth["cooldown"], 20)
        self.assertEqual(earth["range"], 1)
        first = earth["skills"][0]
        self.assertEqual(first["slot"], "01")
        self.assertEqual(first["name"], "Eagle Ascension")
        self.assertEqual(first["index"], 3102800100)
        self.assertEqual(first["cooldown_ms"], 12500)
        self.assertEqual((first["gate"], first["sp"], first["range"], first["targets"]), (1, 19, 2.5, 1))
        self.assertEqual(first["level_count"], 15)
        self.assertEqual(first["abilities"], ["Active_Hit [v1=250, v2=250]"])
        self.assertEqual(fire["desc_key"], "STANCE_DESC_MARTIALARTSFIRE")
        self.assertTrue(fire["desc_key_present"] is True)
        self.assertTrue(fire["desc_missing"] is False)
        self.assertIn("physical resilience", fire["desc"])
        self.assertTrue(fire["icon_missing"] is False)
        self.assertEqual(fire["icon"], "/static/images/characters/stances/SPR_Icon_Stance_MartialArtsFire.webp")
        self.assertEqual(fire["skills"][0]["abilities"], ["Active_Hit [v1=65, v2=65]"])

    def test_canabel_profile_and_stances(self):
        h = self.heroes["CANABEL"]
        self.assertEqual(
            (h["name"], h["roster_label"], h["category"], h["job"], h["attack"]),
            ("Canabel", "#004", "Starter", "Wizard", "Magic"),
        )
        self.assertEqual([st["name"] for st in h["stances"]], ["Psychokinesis", "Levitation"])
        self.assertEqual(h["gaps"]["stance_desc"], 0)
        psychokinesis = h["stances"][0]
        self.assertTrue(psychokinesis["desc_missing"] is False)
        self.assertTrue(psychokinesis["desc"].startswith("It is a magical attack stance with psychic properties"))
        self.assertEqual(
            [st["icon"] for st in h["stances"]],
            [
                "/static/images/characters/stances/SPR_Icon_Stance_Psychokinesis.webp",
                "/static/images/characters/stances/SPR_Icon_Stance_Levitation.webp",
            ],
        )
        self.assertTrue(all(st["icon_missing"] is False for st in h["stances"]))
        self.assertEqual(psychokinesis["skills"][0]["name"], "Strike Back")
        self.assertEqual(psychokinesis["skills"][0]["cooldown_ms"], 11000)
        self.assertEqual(
            psychokinesis["skills"][0]["abilities"][0],
            "Active_Hit [v1=250, v2=250, v4=63]",
        )

    def test_added_collect_heroes_hellgate_and_grandies(self):
        hellgate = self.heroes["HELLGATEHUNTER"]
        self.assertEqual(
            (hellgate["name"], hellgate["roster_label"], hellgate["category"], hellgate["category_key"]),
            ("Hellgate Crocker", None, "Scout", "scout"),
        )
        self.assertEqual(
            (hellgate["preview_name"], hellgate["variant_group"]),
            ("Hellgate Crocker", "Hellgate Crocker"),
        )
        self.assertEqual(
            (hellgate["job"], hellgate["attack"], hellgate["gender"], hellgate["create_level"]),
            ("Musketeer", "Range", "Male", 1),
        )
        self.assertEqual(hellgate["collection_sources"], ["Event - Attendance Event Reward"])
        self.assertEqual(hellgate["progression"], {"max_levels": [60, 80], "awakening_group": 3})
        self.assertEqual(
            hellgate["portrait"],
            "/static/images/characters/portraits/IMG_Portrait_PC_HellgateHunter_01.webp",
        )
        self.assertFalse(hellgate["portrait_missing"])
        self.assertEqual([st["name"] for st in hellgate["stances"]], ["Marksman", ""])
        self.assertEqual(
            hellgate["stances"][0]["role_ratings"],
            {"atk": 3, "def": 3, "range": 5, "support": 3, "cc": 1},
        )
        self.assertEqual(
            [s["name"] for s in hellgate["stances"][0]["skills"]],
            ["Chain Flash", "Napalm Strike", "Elemental Shot", "Sniper Mode"],
        )
        self.assertEqual(len(hellgate["stances"][1]["skills"]), 4)
        self.assertTrue(all(s["name_missing"] for s in hellgate["stances"][1]["skills"]))
        self.assertEqual(hellgate["gaps"], {
            "stances_missing": False, "stance_desc": 1, "stance_resource": 2,
            "stance_icon": 1, "stance_name": 1, "skill_name": 4, "slots": 8, "passives": 2,
        })
        grandies = self.heroes["GRANDIES2"]
        self.assertEqual(
            (grandies["name"], grandies["roster_label"], grandies["category"],
             grandies["variant_group"], grandies["preview_name"]),
            ("Berserker Grandis", None, "Scout", "Grandies", "Grandies 2"),
        )
        self.assertIsNone(grandies["job"])
        self.assertIsNone(grandies["progression"])
        self.assertEqual(
            grandies["portrait"],
            "/static/images/characters/portraits/IMG_Portrait_PC_Grandies2_01.webp",
        )
        self.assertEqual([st["name"] for st in grandies["stances"]], ["Soulbringer", ""])
        self.assertEqual(
            [s["name"] for s in grandies["stances"][0]["skills"]],
            ["Blink Blow", "King Spirit", "Soul Crash", "Wind Blow"],
        )

    def test_missing_data_cases_are_explicit(self):
        no_bio = sorted(c for c, h in self.heroes.items() if h["bio_missing"])
        self.assertEqual(no_bio, [])
        self.assertTrue(all(h["bio"] for h in self.payload["heroes"]))
        calyce = self.heroes["CALYCE"]
        self.assertTrue(calyce["bio"].startswith("The youngest elite mercenary of the Pegadilla Mercenaries"))
        self.assertTrue(calyce["bio_missing"] is False)
        self.assertEqual(calyce["bio_strkey"], "CHARACTER_DESC_CALYCE")
        self.assertEqual(len(calyce["stances"]), 2)

        no_stances = sorted(c for c, h in self.heroes.items() if h["gaps"]["stances_missing"])
        self.assertEqual(
            no_stances,
            ["CATHERINE2", "GARCIA", "GRANDMA", "GRANDMA2", "GURTRUDE", "HELLENA",
             "ROMINA", "ROMINA2", "SERTH", "VALLERIA"],
        )
        for code in no_stances:
            self.assertEqual(self.heroes[code]["stances"], [], code)
            self.assertEqual(self.heroes[code]["gaps"]["slots"], 0, code)
        catherine = self.heroes["CATHERINE2"]
        self.assertEqual(
            (catherine["name"], catherine["roster_label"], catherine["preview_name"], catherine["variant_group"]),
            ("Catherine Torsche", "#049", "Catherine 2", "Catherine"),
        )
        self.assertIsNone(catherine["job"])
        self.assertIsNone(catherine["gender"])
        self.assertIsNone(catherine["progression"])

        wanida = self.heroes["WANIDA"]
        self.assertIsNone(wanida["icon"])
        self.assertTrue(wanida["icon_missing"] is True)
        self.assertIsNone(wanida["preview_name"])
        self.assertEqual((wanida["roster_label"], wanida["category"]), ("#103", "Scout"))
        self.assertTrue(wanida["bio"])
        self.assertEqual(wanida["portrait"], "/static/images/characters/portraits/IMG_Portrait_PC_Wanida_01.webp")
        self.assertEqual(wanida["portrait_asset_key"], "IMG_Portrait_PC_Wanida_01")
        self.assertTrue(wanida["portrait_missing"] is False)
        self.assertEqual(len(wanida["stances"]), 1)
        self.assertEqual(len(wanida["stances"][0]["skills"]), 4)
        self.assertEqual(
            wanida["stances"][0]["icon"],
            "/static/images/characters/stances/SPR_Icon_Stance_MysticBird.webp",
        )
        self.assertEqual(wanida["gaps"]["stance_resource"], 0)
        self.assertEqual(wanida["gaps"]["stance_icon"], 0)

        ion = self.heroes["ION"]
        self.assertEqual(ion["portrait"], "/static/images/characters/portraits/IMG_Portrait_PC_Ion_01.webp")
        self.assertEqual(ion["portrait_asset_key"], "IMG_Portrait_PC_Ion_01")
        self.assertEqual(ion["portrait_size"], [512, 512])
        self.assertFalse(ion["portrait_missing"])
        self.assertTrue(ion["icon"])
        self.assertFalse(ion["icon_missing"])

    def test_stance_icons_and_recovered_text(self):
        all_stances = [st for h in self.payload["heroes"] for st in h["stances"]]
        self.assertEqual(len(all_stances), 266)
        self.assertEqual(sum(1 for st in all_stances if st["icon"]), 221)
        self.assertEqual(sum(1 for st in all_stances if st["icon_missing"]), 45)
        self.assertEqual(
            sum(1 for st in all_stances if st["icon_missing"] != (st["icon"] is None)), 0
        )
        for st in all_stances:
            self.assertEqual(st["icon_missing"], not bool(st["icon"]), st["code"])
            if st["icon"]:
                self.assertTrue(st["icon"].startswith("/static/images/characters/stances/SPR_Icon_Stance_"))
                self.assertTrue((ROOT / st["icon"].lstrip("/")).is_file(), st["code"])
        self.assertEqual(
            Counter(st["code"] for st in all_stances if st["icon_missing"]),
            Counter({"Unknown": 34, "TwinBladesSpirit": 7, "SharpShooter": 2, "SeolhwaMagic": 1, "MartialArtsStream": 1}),
        )
        self.assertEqual(
            Counter(st["code"] for st in all_stances if st["name_missing"]),
            Counter({"Unknown": 34, "TwinBladesSpirit": 7, "SharpShooter": 2, "MartialArtsStream": 1}),
        )
        self.assertEqual(sum(1 for st in all_stances if st["desc_missing"]), 45)
        self.assertEqual(sum(h["gaps"]["stance_desc"] for h in self.payload["heroes"]), 45)
        self.assertEqual(sum(h["gaps"]["stance_icon"] for h in self.payload["heroes"]), 45)
        self.assertEqual(
            sum(h["gaps"]["stance_resource"] for h in self.payload["heroes"]),
            sum(1 for st in all_stances if st["resource_missing"]),
        )
        self.assertEqual(sum(1 for h in self.payload["heroes"] if h["bio_missing"]), 0)
        self.assertEqual(sum(1 for st in all_stances if st["desc"]), 221)
        self.assertEqual(sum(1 for st in all_stances if st.get("role_ratings")), 60)
        self.assertEqual(
            sum(1 for h in self.payload["heroes"] if any(st.get("role_ratings") for st in h["stances"])),
            36,
        )
        self.assertEqual(
            self.heroes["RETIFF"]["stances"][0]["role_ratings"],
            {"atk": 2, "def": 3, "range": 1, "support": 1, "cc": 2},
        )
        self.assertIsNone(self.heroes["IRAWAN"]["stances"][0]["role_ratings"])
        seolhwa = self.heroes["SEOLHWA"]
        self.assertEqual(seolhwa["gaps"]["stance_icon"], 1)
        self.assertEqual(seolhwa["gaps"]["stance_resource"], 0)
        self.assertTrue(seolhwa["stances"][1]["icon_missing"])
        self.assertFalse(seolhwa["stances"][1]["resource_missing"])

    def test_portrait_manifest_and_files(self):
        manifest = json.loads(PORTRAIT_MANIFEST.read_text(encoding="utf-8"))
        self.assertEqual(manifest["schema"], "k78.hero.portraits.v1")
        self.assertEqual(manifest["count"], 149)
        self.assertEqual(manifest["missing_roster_codes"], [])
        self.assertEqual(len(manifest["portraits"]), 149)
        self.assertEqual(len(list(PORTRAIT_DIR.glob("*.webp"))), 149)
        self.assertEqual(len(list(STANCE_ICON_DIR.glob("SPR_Icon_Stance_*.webp"))), 187)
        fallback = manifest["fallback_scan"]
        self.assertTrue(fallback["triggered"])
        self.assertEqual(fallback["missing_codes_before"], ["ION"])
        self.assertEqual(fallback["resolved_codes"], ["ION"])
        self.assertGreater(fallback["bundles_scanned"], 0)
        self.assertEqual(fallback["bundles_scanned"], len(fallback["scanned_bundles"]))
        self.assertGreaterEqual(fallback["bundles_available"], fallback["bundles_scanned"])
        self.assertGreaterEqual(fallback["stale_paths_skipped"], 0)
        ion_entry = next(e for e in manifest["portraits"] if e["hero_code"] == "ION")
        self.assertIn(ion_entry["source_container"], fallback["scanned_bundles"])
        self.assertEqual(ion_entry["sprite_name"], "IMG_Portrait_PC_Ion_01")
        self.assertEqual(ion_entry["ui_image_key"], "UI_IMAGE_PC_ION_01")
        self.assertGreater(ion_entry["source_size"], 10_000_000)
        from PIL import Image
        for entry in manifest["portraits"]:
            self.assertEqual((entry["width"], entry["height"]), (512, 512), entry["hero_code"])
            self.assertTrue(entry["output_path"].endswith(".webp"), entry["hero_code"])
            path = ROOT / entry["output_path"]
            self.assertTrue(path.is_file(), entry["hero_code"])
            data = path.read_bytes()
            self.assertEqual(data[:4], b"RIFF", entry["hero_code"])
            self.assertEqual(data[8:12], b"WEBP", entry["hero_code"])
            with Image.open(path) as image:
                self.assertEqual(image.size, (512, 512), entry["hero_code"])
            self.assertEqual(hashlib.sha256(data).hexdigest(), entry["sha256"], entry["hero_code"])
            self.assertIn(entry["sprite_name"], self.heroes[entry["hero_code"]]["portrait"])

    def test_app_server_and_styles_are_wired(self):
        js = APP_JS.read_text(encoding="utf-8") + (APP_JS.parent / "search.js").read_text(encoding="utf-8")
        server = SERVER_PY.read_text(encoding="utf-8")
        css = STYLES_CSS.read_text(encoding="utf-8")
        self.assertIn('fetch("/data/k78_heroes.json")', js)
        self.assertIn("function openK78Character(character)", js)
        self.assertIn("function k78CharacterCard(g, rep)", js)
        self.assertIn("Stances &amp; skills", js)
        self.assertIn("SEARCH_INDEX_K74.items.length === 0", js)
        self.assertNotIn("SEARCH_INDEX.items.length === 0", js)
        self.assertIn("Pending Cline Data", js)  # preview-only fallback still intact
        self.assertIn('K78_HERO_WEB_FILE', server)
        self.assertIn('@app.get("/data/k78_heroes.json")', server)
        self.assertIn("modal-panel--hero", css)
        self.assertIn(".k78-stance-card", css)
        self.assertIn(".k78-skill-card", css)
        self.assertIn("character.portrait || character.icon", js)
        self.assertIn("Number(gaps.stance_icon ?? 0)", js)
        self.assertIn("Number(gaps.stance_resource ?? 0)", js)
        self.assertNotIn("gaps.stance_icon ?? gaps.stance_resource", js)
        self.assertIn("Resource data missing", js)
        self.assertIn("role_ratings", js)
        self.assertIn("Portrait asset (512×512 local texture)", js)
        self.assertIn("k78-stance-glyph--img", js)
        self.assertIn("stance.icon", js)
        self.assertIn("Icon missing", js)
        self.assertIn(".k78-character-card .portrait", css)
        self.assertIn(".k78-character-card .portrait { object-fit: cover; object-position: center bottom; }", css)
        self.assertIn(".k78-stance-glyph--img", css)
        self.assertIn("function heroCategory(", js)
        self.assertIn("function rosterBadgeText(", js)
        self.assertIn("function isScoutCharacter(", js)
        self.assertIn("function scoutVariantBadgeHtml(", js)
        self.assertIn("k78-scout-variant", js)
        self.assertIn("Scout variant", js)
        self.assertIn("k78-variant-cat", js)
        self.assertIn("k78-variant-cat--scout", css)

    def test_server_route_serves_export(self):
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
        response = TestClient(server.app).get("/data/k78_heroes.json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["hero_count"], 149)

    def test_allow_content_drift_accepts_extra_hero_and_group(self):
        builder = load_builder()
        source = json.loads((PIPELINE / "outputs" / "k78_heroes.json").read_text(encoding="utf-8"))
        extra = copy.deepcopy(source["heroes"][0])
        extra["code"] = "NEWHERO"
        extra["name"] = "New Hero"
        source["heroes"].append(extra)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "k78_heroes.json"
            path.write_text(json.dumps(source), encoding="utf-8")
            with self.assertRaises(ValueError):
                builder.build_payload(path, PREVIEW_FILE)
            payload = builder.build_payload(path, PREVIEW_FILE, allow_content_drift=True)
        self.assertEqual(payload["hero_count"], 150)
        self.assertEqual(payload["group_count"], 117)
        self.assertIn("NEWHERO", {hero["code"] for hero in payload["heroes"]})


if __name__ == "__main__":
    unittest.main(verbosity=2)
