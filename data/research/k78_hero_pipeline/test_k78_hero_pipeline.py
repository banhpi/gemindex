#!/usr/bin/env python3
"""Focused tests for the K78 hero pipeline and generated dataset.

Run from the project root:
    PYTHONDONTWRITEBYTECODE=1 python data/research/k78_hero_pipeline/test_k78_hero_pipeline.py
"""
from __future__ import annotations

import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_k78_hero_pipeline as builder  # noqa: E402

INPUT = HERE.parents[2] / "PatchTable_latest.bin"


class K78HeroPipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out = Path(cls.tmp.name)
        cls.validation, cls.summary = builder.run(INPUT, cls.out, quiet=True)
        cls.data = json.loads((cls.out / "k78_heroes.json").read_text(encoding="utf-8"))
        cls.heroes = cls.data["heroes"]
        cls.by_code = {h["code"]: h for h in cls.heroes}
        cls.tlv = json.loads((cls.out / "k78_localization_hero.json").read_text(encoding="utf-8"))["keys"]
        cls.persuasion = json.loads((cls.out / "k78_persuasion_keys.json").read_text(encoding="utf-8"))
        cls.non_roster = json.loads((cls.out / "k78_non_roster_characters.json").read_text(encoding="utf-8"))["characters"]
        cls.progression = json.loads((cls.out / "k78_progression.json").read_text(encoding="utf-8"))
        cls.stance_ids = {s["STANCE_INDEX"] for s in json.loads((HERE / "probes" / "probe_stances.json").read_text(encoding="utf-8"))["stances"]}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_source_and_table_counts(self):
        src = self.validation["source"]
        self.assertEqual(src["bytes"], 53_619_518)
        self.assertEqual(src["sha256"], builder.REFERENCE_SHA256)
        self.assertTrue(src["matches_reference_sha256"])
        counts = self.validation["table_counts"]
        for name, expected in builder.EXPECTED_TABLE_COUNTS.items():
            self.assertEqual(counts[name], expected, name)
        self.assertEqual(self.validation["asset_catalog"]["pairs"], 22_062)
        tlv_counts = self.validation["tlv_key_counts"]
        for prefix, expected in builder.EXPECTED_TLV_COUNTS.items():
            self.assertEqual(tlv_counts[prefix], expected, prefix)

    def test_roster_classification_and_persuasion(self):
        r = self.validation["roster"]
        self.assertEqual(r["total"], 149)
        self.assertEqual((r["starter"], r["recruit"], r["scout"]), (10, 63, 76))
        self.assertEqual(sum(1 for h in self.heroes if h["category"] == "starter"), 10)
        self.assertEqual(sum(1 for h in self.heroes if h["category"] == "recruit"), 63)
        self.assertEqual(sum(1 for h in self.heroes if h["category"] == "scout"), 76)
        self.assertEqual(r["non_roster_localized_codes"], 15)
        self.assertNotIn("HELLGATEHUNTER", r["non_roster_codes"])
        self.assertNotIn("GRANDIES2", r["non_roster_codes"])
        self.assertEqual(r["extra_collect_codes"], ["GRANDIES2", "HELLGATEHUNTER"])
        self.assertEqual(r["scout_with_persuasion_keys"], 74)
        self.assertEqual(sorted(r["scout_without_persuasion_keys"]), ["GRANDIES2", "HELLGATEHUNTER"])
        self.assertEqual(r["recruit_or_starter_with_persuasion_keys"], [])
        self.assertEqual(r["persuasion_keys"], 3539)
        self.assertEqual(r["persuasion_leftover_keys"], 0)
        self.assertEqual(len(r["extra_recruit_codes"]), 24)
        self.assertTrue(all(self.by_code[c]["persuasion"]["has_persuasion_keys"] for c in self.by_code if self.by_code[c]["category"] == "scout" and c not in builder.EXTRA_COLLECT_CODES))
        self.assertTrue(all(not self.by_code[c]["persuasion"]["has_persuasion_keys"] for c in builder.EXTRA_COLLECT_CODES))
        self.assertTrue(all(not self.by_code[c]["persuasion"]["has_persuasion_keys"] for c in self.by_code if self.by_code[c]["category"] != "scout"))
        for code in ("HELLGATEHUNTER", "GRANDIES2"):
            hero = self.by_code[code]
            self.assertEqual(hero["category"], "scout")
            self.assertEqual(hero["category_label_en"], "Scout")
            self.assertEqual(hero["stance_count"], 2)
            self.assertEqual(hero["unique_skill_count"], 10)
            self.assertIsNone(hero["roster_number"])
            self.assertFalse(hero["coverage"]["has_persuasion_keys"])
        self.assertTrue(self.by_code["HELLGATEHUNTER"]["coverage"]["has_basic_row"])
        self.assertEqual(self.by_code["HELLGATEHUNTER"]["basic_row"]["CHARACTER_INDEX"], 1014400100)
        self.assertTrue(self.by_code["HELLGATEHUNTER"]["progression"]["levels"])
        self.assertEqual(self.by_code["HELLGATEHUNTER"]["collection_sources"], ["Event - Attendance Event Reward"])
        self.assertFalse(self.by_code["GRANDIES2"]["coverage"]["has_basic_row"])
        self.assertEqual(self.by_code["GRANDIES2"]["name"], "Berserker Grandis")
        self.assertEqual(len(self.persuasion["keys_by_character_code"]), 74)
        self.assertTrue(all(self.persuasion["keys_by_character_code"][c] for c in self.persuasion["keys_by_character_code"]))

    def test_visible_roster_mapping(self):
        v = self.validation["visible_roster"]
        self.assertEqual(v["screenshot_visible"], 117)
        self.assertEqual(v["mapped"], 117)
        self.assertEqual(v["unmapped"], [])
        self.assertEqual(v["category_mismatches"], [])
        self.assertEqual(v["hidden_scout_count"], 32)
        visible = [h for h in self.heroes if h["in_screenshot_visible_roster"]]
        self.assertEqual(len(visible), 117)
        self.assertEqual(sorted(h["roster_number"] for h in visible), list(range(1, 118)))
        # Screenshot spellings that differ from TLV English.
        self.assertEqual(self.by_code["BERNELI"]["name"], "Bernelli")
        self.assertEqual(self.by_code["JACKY"]["name"], "Jackie")
        self.assertEqual(self.by_code["LUDIN"]["name"], "Rudin")
        self.assertEqual(self.by_code["LUDIN"]["roster_number"], 66)
        self.assertEqual(self.by_code["JACKY"]["roster_number"], 68)
        self.assertEqual(self.by_code["BERNELI"]["roster_number"], 24)
        # 32 hidden Scouts (30 PERSUATION-key Scouts + 2 EXTRA_COLLECT_CODES) have no invented roster number.
        hidden = [h for h in self.heroes if h["category"] == "scout" and not h["in_screenshot_visible_roster"]]
        self.assertEqual(len(hidden), 32)
        self.assertIn("HELLGATEHUNTER", {h["code"] for h in hidden})
        self.assertIn("GRANDIES2", {h["code"] for h in hidden})
        self.assertTrue(all(h["roster_number"] is None for h in hidden))
        for code in ("FREESIA", "LIUNG", "MONTORO", "ADRIANA2", "ANIA2", "ELISA2"):
            self.assertIn(code, {h["code"] for h in hidden})

    def test_join_checks_and_coverage(self):
        j = self.validation["join_checks"]
        c = self.validation["coverage"]
        self.assertEqual(j["basic_rows_joined_to_resources"], 75)
        self.assertEqual(j["basic_rows_joined_to_levels"], 75)
        self.assertEqual(j["basic_rows_joined_to_collection"], 71)
        self.assertEqual(j["basic_rows_joined_to_poses"], 67)
        self.assertEqual(j["basic_status_rows"], 60)
        self.assertEqual(j["basic_status_stances_resolved"], 60)
        self.assertEqual(j["basic_status_chars_not_in_basic"], [])
        self.assertEqual(j["stances_missing_from_stance_table"], [])
        self.assertEqual(j["skills_missing_levels"], [])
        self.assertEqual(j["ability_value_refs_missing"], [])
        self.assertEqual(j["ability_refs_missing"], [])
        self.assertEqual(j["extra_recruits_without_stances"], ["CATHERINE2", "GARCIA", "GRANDMA", "GURTRUDE", "HELLENA", "ROMINA", "SERTH", "VALLERIA"])
        self.assertEqual(j["extra_scouts_without_stances"], ["GRANDMA2", "ROMINA2"])
        self.assertEqual(j["heroes_with_basic_row"], 75)
        self.assertEqual(j["heroes_without_basic_row"], 74)
        self.assertEqual(j["heroes_with_stances"], 139)
        self.assertEqual(j["heroes_without_stances"], ["CATHERINE2", "GARCIA", "GRANDMA", "GRANDMA2", "GURTRUDE", "HELLENA", "ROMINA", "ROMINA2", "SERTH", "VALLERIA"])
        self.assertEqual(j["stances_used"], 266)
        self.assertEqual(j["skill_icon_catalog_entries"], 298)
        self.assertEqual(j["skill_icon_catalog_matched_hero_skill_codes"], 105)
        self.assertEqual(j["hero_skill_codes_total"], 945)
        self.assertEqual(j["skill_upgrade_rows"], 60)
        self.assertEqual(j["unresolved_hero_skill_refs"], [])
        self.assertEqual(self.validation["critical_join_failures"], [])
        app = self.validation["non_roster_appendix"]
        self.assertEqual(app["count"], 15)
        self.assertEqual(app["with_stances"], 10)
        self.assertEqual(app["with_skills"], 10)
        self.assertEqual(app["without_stances_codes"], ["LEONA", "NATALE2", "REBOLD_DRUKENCARL", "REBOLD_SOLDIER", "REBOLD_WANIDA"])
        prog = self.validation["progression"]
        self.assertEqual((prog["exp_rows"], prog["character_level_rows"], prog["promotion_rows"],
                          prog["awakening_add_stat_rows"], prog["skill_upgrade_rows"],
                          prog["heroes_with_basic_progression"]), (80, 150, 6, 30, 60, 75))
        self.assertEqual(c["heroes_with_basic_row"], 75)
        self.assertEqual(c["heroes_with_resource_row"], 75)
        self.assertEqual(c["heroes_with_character_desc_en"], 149)
        self.assertEqual(c["heroes_without_character_desc_en"], [])
        self.assertEqual(c["heroes_with_stances"], 139)
        self.assertEqual(c["stances_used_unique"], 266)
        self.assertEqual(c["stances_used_with_resource"], 77)
        self.assertEqual(c["stances_used_missing_desc_key"], 45)
        self.assertEqual(c["heroes_with_catalog_icon_sprite"], 0)
        self.assertEqual(c["heroes_with_existing_preview_entry"], 148)
        self.assertEqual(c["heroes_without_existing_preview_entry"], ["WANIDA"])

    def test_irawan_join_matches_screenshot_metadata(self):
        ir = self.by_code["IRAWAN"]
        self.assertEqual(ir["name"], "Irawan")
        self.assertEqual(ir["category"], "recruit")
        self.assertEqual(ir["roster_number"], 28)
        self.assertEqual(ir["create_level"], 30)
        self.assertEqual(ir["job"], {"type": 1, "code": "FIGHTER", "name": "Fighter"})
        self.assertEqual(ir["attack_type"]["name"], "Melee")
        self.assertEqual(ir["gender"]["name"], "Male")
        self.assertIn("fighter from Ciam", ir["desc_en"])
        self.assertEqual(ir["collection"][0]["source_en"], "Recruit - The Port of Coimbra")
        self.assertEqual(ir["icon_assetkey"], "UI_ICON_IRAWAN_01")
        self.assertEqual(ir["image_assetkey"], "UI_IMAGE_PC_IRAWAN_01")
        self.assertEqual(ir["resource"]["CV_VOICE_01"], "VOICE_PC_Irawan_Select_01")
        self.assertEqual(len(ir["poses"]), 3)
        self.assertEqual([st["stance_index"] for st in ir["stances"]], [1028101, 1028102])
        self.assertEqual(len(ir["progression"]["levels"]), 2)
        self.assertEqual([r["TIER_TYPE"] for r in ir["progression"]["levels"]], [0, 1])
        self.assertEqual([r["MAX_LEVEL"] for r in ir["progression"]["promotion"]], [60, 80])
        self.assertEqual(ir["progression"]["awakening_group"], 2)
        self.assertEqual(len(ir["progression"]["awakening_add_stats"]), 10)

        earth, fire = ir["stances"]
        self.assertEqual(earth["name_en"], "Master’s Book of Earth")
        self.assertEqual(fire["name_en"], "Master's Book of the Fire")
        self.assertEqual((earth["attack_range"], round(earth["aspd"], 3), earth["mspd"]), (1.0, 1.3, 6.0))
        self.assertEqual((fire["attack_range"], round(fire["aspd"], 3), fire["mspd"]), (1.0, 1.3, 6.0))
        self.assertIn("close-range combat", earth["desc_en"])
        self.assertTrue(fire["desc_key_present_in_tlv"])
        self.assertIn("physical resilience", fire["desc_en"])
        self.assertTrue(fire["desc_en"])

        def skill(stance, slot):
            return next(s for s in stance["skills"] if s["slot"] == slot)

        expected_earth = [
            ("01", "Eagle Ascension", 3102800100, 12500, 1, 19, 2.5, 1, "Active_Hit", 250),
            ("02", "Lionheart", 3102800200, 25000, 10, 24, 2.5, 5, "Active_Hit", 550),
            ("03", "Atomic Phoenix-Bomber", 3102800300, 37000, 20, 29, 2.5, 1, "Active_Hit", 120),
        ]
        for slot, name, idx, cool, req_lv, sp, dist, targets, ab_code, value in expected_earth:
            sk = skill(earth, slot)["skill"]
            self.assertEqual(sk["skill_index"], idx)
            self.assertEqual(sk["name_en"], name)
            self.assertEqual(sk["cooldown"], cool)
            self.assertEqual(sk["level_count"], 15)
            lv = sk["levels"][0]
            self.assertEqual(lv["require_character_level"], req_lv)
            self.assertEqual((lv["spend_sp"], lv["skill_use_distance"], lv["skill_target_count"]), (sp, dist, targets))
            hit = lv["abilities"][0]
            self.assertEqual((hit["ability_code"], hit["ability_type_value_01"]), (ab_code, value))

        lion = skill(earth, "02")["skill"]["levels"][0]["abilities"]
        stun = next(a for a in lion if a["ability_code"] == "Mez_Stun")
        self.assertEqual((stun["ability_type_value_04"], stun["ability_type_value_05"]), (63, 2000))
        phoenix = skill(earth, "03")["skill"]["levels"][0]["abilities"]
        self.assertEqual(phoenix[0]["ability_type_value_01"], 120)
        self.assertEqual((phoenix[0]["ability_type_value_05"]), 3000)
        aspd_debuff = next(a for a in phoenix if a["ability_code"] == "DeBuff_AttackSpeedDecrease")
        atk_debuff = next(a for a in phoenix if a["ability_code"] == "DeBuff_AttackDecrease")
        self.assertEqual((aspd_debuff["ability_type_value_01"], aspd_debuff["ability_type_value_05"]), (38, 3000))
        self.assertEqual((atk_debuff["ability_type_value_01"], atk_debuff["ability_type_value_05"]), (5, 3000))

        expected_fire = [
            ("01", "Elbow Flash", 3102800500, 12500, 1, 19, 2.5, 1, "Active_Hit", 65),
            ("02", "Intense Soaring", 3102800600, 20500, 10, 24, 2.5, 2, "Active_Hit", 700),
            ("04", "Atomic Tiger Smash", 3102800800, 32000, 30, 34, 2.5, 1, "Active_Hit", 120),
        ]
        for slot, name, idx, cool, req_lv, sp, dist, targets, ab_code, value in expected_fire:
            sk = skill(fire, slot)["skill"]
            self.assertEqual(sk["skill_index"], idx)
            self.assertEqual(sk["name_en"], name)
            self.assertEqual(sk["cooldown"], cool)
            self.assertEqual(sk["level_count"], 15)
            lv = sk["levels"][0]
            self.assertEqual(lv["require_character_level"], req_lv)
            self.assertEqual((lv["spend_sp"], lv["skill_use_distance"], lv["skill_target_count"]), (sp, dist, targets))
            hit = lv["abilities"][0]
            self.assertEqual((hit["ability_code"], hit["ability_type_value_01"]), (ab_code, value))

        will = skill(fire, "03")["skill"]
        self.assertEqual((will["skill_index"], will["name_en"], will["cooldown"]), (3102800700, "Will of Warrior", 45000))
        lv = will["levels"][0]
        self.assertEqual((lv["require_character_level"], lv["spend_sp"], lv["skill_use_distance"], lv["skill_target_count"]), (20, 29, 2.5, 1))
        buff = lv["abilities"][0]
        self.assertEqual(buff["ability_code"], "Buff_MaxHpIncrease")
        self.assertEqual((buff["ability_type_value_01"], buff["ability_type_value_05"]), (3, 30000))
        self.assertEqual(buff["ability_hud_name_en"], "Attack Power: +{0}%")
        self.assertEqual(self.validation["tlv_key_counts"]["SKILL_HUD_"], 309)

    def test_non_roster_appendix(self):
        self.assertEqual(len(self.non_roster), 15)
        by_code = {h["code"]: h for h in self.non_roster}
        self.assertEqual(sorted(by_code), self.validation["roster"]["non_roster_codes"])
        self.assertTrue(all(h["category"] == "non_roster" for h in self.non_roster))
        self.assertEqual(by_code["AJITAE"]["name"], "Ajitae")
        self.assertEqual(by_code["AJITAE"]["stance_count"], 2)
        self.assertEqual(by_code["AJITAE"]["unique_skill_count"], 10)
        self.assertNotIn("HELLGATEHUNTER", by_code)
        self.assertNotIn("GRANDIES2", by_code)
        self.assertEqual(by_code["LEONA"]["stance_count"], 0)
        roster_codes = {h["code"] for h in self.heroes}
        self.assertTrue(all(c["code"] not in roster_codes for c in self.non_roster))
        self.assertTrue(all(c["persuasion"]["key_count"] == 0 for c in self.non_roster))
        for hero in self.non_roster:
            for st in hero["stances"]:
                for s in st["skills"]:
                    self.assertFalse(s["skill"].get("unresolved"))
                    self.assertGreaterEqual(len(s["skill"]["levels"]), 1)
        self.assertEqual(len(self.progression["exp_table"]), 80)
        self.assertEqual(len(self.progression["character_levels"]), 150)
        self.assertEqual(len(self.progression["promotion"]), 6)
        self.assertEqual(len(self.progression["awakening_add_stats"]), 30)
        self.assertEqual(len(self.progression["skill_upgrade_costs"]), 60)

    def test_committed_outputs_match_fresh_build(self):
        committed = HERE / "outputs"
        fresh_files = {p.name for p in self.out.iterdir() if p.is_file()}
        committed_files = {p.name for p in committed.iterdir() if p.is_file()}
        self.assertEqual(fresh_files, committed_files)
        for name in sorted(fresh_files):
            self.assertEqual((self.out / name).read_bytes(), (committed / name).read_bytes(), name)

    def test_reference_sheets(self):
        import re
        import build_k78_hero_sheets as sheets

        with tempfile.TemporaryDirectory() as td:
            out = Path(td)
            summary = sheets.build(self.out / "k78_heroes.json", out)
            self.assertEqual(summary["hero_sheets"], 149)
            self.assertEqual(summary["heroes_without_stances"], 10)
            self.assertEqual(summary["heroes_without_bio"], 0)
            self.assertEqual(summary["heroes_missing_stance_description"], 45)
            self.assertEqual(summary["stances_missing_local_icon"], 45)
            expected = {f"{h['code']}.md" for h in self.heroes} | {"README.md"}
            fresh = {p.name for p in out.iterdir() if p.is_file()}
            self.assertEqual(fresh, expected)

            index = (out / "README.md").read_text(encoding="utf-8")
            linked = set(re.findall(r"\]\(([A-Z0-9_]+)\.md\)", index))
            self.assertEqual(linked, {h["code"] for h in self.heroes})
            self.assertIn("No local stance/skill rows (10)", index)
            self.assertIn("No English bio text (0):** (none).", index)
            self.assertIn("At least one stance description missing:** 45 heroes.", index)
            self.assertIn("At least one local stance icon missing:** 45 heroes.", index)
            self.assertIn("At least one raw stance resource row missing:** 99 heroes.", index)
            self.assertIn("At least one stance name missing:** 44 heroes.", index)
            self.assertIn("At least one skill name missing:** 45 heroes (176 of 1,028 active skill slots).", index)
            self.assertIn("generated by `../build_k78_hero_sheets.py`", index)
            self.assertNotIn("icons/resources", index)

            calyce = (out / "CALYCE.md").read_text(encoding="utf-8")
            self.assertIn("> **Bio:** present.", calyce)
            self.assertIn("The youngest elite mercenary of the Pegadilla Mercenaries", calyce)
            self.assertNotIn("> **Bio:** **missing**", calyce)
            roizia = (out / "ROIZIA.md").read_text(encoding="utf-8")
            self.assertIn("> **Bio:** present.", roizia)
            self.assertNotIn("> **Bio:** **missing**", roizia)
            catherine = (out / "CATHERINE2.md").read_text(encoding="utf-8")
            self.assertIn("> **Stances:** **missing**", catherine)
            self.assertIn("No local stance or skill rows.", catherine)
            retiff = (out / "RETIFF.md").read_text(encoding="utf-8")
            self.assertIn("- **Role ratings:** ATK 2 · DEF 3 · Range 1 · Support 1 · CC 2", retiff)
            self.assertIn("- **Role ratings:** ATK 3 · DEF 3 · Range 1 · Support 1 · CC 2", retiff)
            irawan = (out / "IRAWAN.md").read_text(encoding="utf-8")
            self.assertNotIn("- **Role ratings:**", irawan)
            self.assertIn("## Profile", irawan)
            self.assertIn("**Fighter · Melee** · unlocks at character level 30", irawan)
            self.assertIn("| Job | Attack | Gender |", irawan)
            self.assertIn("| Fighter | Melee | Male |", irawan)
            self.assertIn("Master’s Book of Earth", irawan)
            self.assertIn("Master's Book of the Fire", irawan)
            self.assertIn("- **Description:** A melee stance where Irawan uses physical resilience", irawan)
            self.assertNotIn("**Description:** **missing**", irawan)
            self.assertIn("- **Local icon:** present (`SPR_Icon_Stance_MartialArtsEarth.webp`).", irawan)
            self.assertIn("- **Local icon:** present (`SPR_Icon_Stance_MartialArtsFire.webp`).", irawan)
            self.assertIn("- **Resource row:** **missing** — no `cStanceResourceTable` row for this stance.", irawan)
            self.assertIn("2 of 2 raw stance resource rows", irawan)
            self.assertNotIn("local stance icons", irawan)
            self.assertNotIn("Icon/resource", irawan)
            self.assertIn("#### 01 · Eagle Ascension (3102800100)", irawan)
            self.assertIn("Cooldown **12.5s** · SP **19** · Range **2.5** · Targets **1** · Gate Lv **1**", irawan)
            self.assertIn("Cooldown **37s** · SP **29**", irawan)
            self.assertIn("Raw Lv1: `Active_Hit [v1=250, v2=250]`", irawan)
            self.assertNotIn("| Slot | Skill (code) |", irawan)
            nena = (out / "NENA.md").read_text(encoding="utf-8")
            self.assertIn("**No basic profile row.**", nena)
            wanida = (out / "WANIDA.md").read_text(encoding="utf-8")
            self.assertIn("- **Totals:** 1 stance · 4 active skill slots · 1 passive skill", wanida)
            total_skills = 0
            total_role_ratings = 0
            for hero in self.heroes:
                text = (out / f"{hero['code']}.md").read_text(encoding="utf-8")
                self.assertIn("> **Bio:**", text, hero["code"])
                self.assertIn("> **Stances:**", text, hero["code"])
                self.assertIn("## Profile", text, hero["code"])
                self.assertIn("| Job | Attack | Gender |", text, hero["code"])
                skills = [sw for st in hero["stances"] for sw in st["skills"]]
                self.assertEqual(len(re.findall(r"^### ", text, re.M)), len(hero["stances"]), hero["code"])
                self.assertEqual(len(re.findall(r"^#### ", text, re.M)), len(skills), hero["code"])
                self.assertEqual(text.count("- **Local icon:**"), len(hero["stances"]), hero["code"])
                self.assertEqual(text.count("- **Resource row:**"), len(hero["stances"]), hero["code"])
                self.assertEqual(text.count("Raw Lv1:"), len(skills), hero["code"])
                self.assertNotIn("1 stances", text, hero["code"])
                self.assertNotIn("1 active skill slots", text, hero["code"])
                self.assertNotIn("1 passive skills", text, hero["code"])
                total_skills += len(skills)
                total_role_ratings += text.count("- **Role ratings:**")
            self.assertEqual(total_skills, 1028)
            self.assertEqual(total_role_ratings, 60)

            # Committed sheets must match a fresh build byte for byte.
            committed = HERE / "reference_sheets"
            committed_files = {p.name for p in committed.iterdir() if p.is_file()}
            self.assertEqual(fresh, committed_files)
            for name in sorted(expected):
                self.assertEqual((out / name).read_bytes(), (committed / name).read_bytes(), name)

    def test_localization_and_outputs(self):
        self.assertEqual(builder.en_value(self.tlv, "UI_CHARACTER_TYPE_RECRUIT"), "Recruit")
        self.assertEqual(builder.en_value(self.tlv, "UI_CHARACTER_TYPE_COLLECT"), "Scout")
        self.assertEqual(builder.en_value(self.tlv, "JOB_NAME_FIGHTER"), "Fighter")
        self.assertEqual(builder.en_value(self.tlv, "UI_HERO_COLLECTION_POPUP_BASIC"), "Basic")
        self.assertEqual(builder.en_value(self.tlv, "UI_HERO_COLLECTION_POPUP_RECRUIT_COIMBRA"), "Recruit - The Port of Coimbra")
        self.assertEqual(builder.en_value(self.tlv, "UI_HERO_COLLECTION_POPUP_SCOUT_REBOLDOEUX"), "Scout - Cite de Reboldoeux")
        self.assertEqual(len(self.tlv["CHARACTER_NAME_IRAWAN"]), 9)
        for h in self.heroes:
            self.assertTrue(h["name"])
            self.assertTrue(h["name_strkey"] in self.tlv)
            self.assertTrue(h["code"] not in self.validation["roster"]["non_roster_codes"])
            for st in h["stances"]:
                self.assertIn(st["stance_index"], self.stance_ids)
                for s in st["skills"]:
                    self.assertFalse(s["skill"].get("unresolved"))
                    self.assertGreaterEqual(len(s["skill"]["levels"]), 1)
                    for lv in s["skill"]["levels"]:
                        for a in lv["abilities"]:
                            self.assertFalse(a.get("unresolved"))
                            self.assertIn("ability_type_value_01", a)
        # CSV and JSON outputs exist with expected rows.
        for name in ("k78_heroes.json", "k78_heroes.csv", "k78_stances.csv", "k78_skills.csv",
                     "k78_skill_levels.csv", "k78_localization_hero.json", "k78_persuasion_keys.json",
                     "k78_progression.json", "k78_non_roster_characters.json", "validation_k78.json"):
            self.assertTrue((self.out / name).exists(), name)
        for name, expected in (("k78_heroes.csv", 149), ("k78_stances.csv", 266),
                               ("k78_skills.csv", 1028), ("k78_skill_levels.csv", 15420)):
            with open(self.out / name, encoding="utf-8", newline="") as f:
                rows = list(csv.DictReader(f))
            self.assertEqual(len(rows), expected, name)
        self.assertEqual(len({h["code"] for h in self.heroes}), 149)


if __name__ == "__main__":
    unittest.main(verbosity=2)
