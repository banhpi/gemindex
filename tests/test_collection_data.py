#!/usr/bin/env python3
"""Tests for the native Collection Book dataset (tools/build_collection_data.py).

Run: python -m pytest tests/test_collection_data.py -q
"""
from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from collections import defaultdict
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import build_collection_data as collection_module  # noqa: E402
from tools.build_collection_data import build_collection_data  # noqa: E402

DATA_PATH = ROOT / "data" / "collection_data.json"
PATCH_PATH = ROOT / "PatchTable_latest.bin"
ICON_DIR = ROOT / "static" / "images" / "pets"


class CollectionDataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads(DATA_PATH.read_text(encoding="utf-8"))
        cls.heroes = cls.data["heroes"]
        cls.items = cls.data["items"]
        cls.pets = cls.data["pets"]
        cls.monsters = cls.data["monsters"]

    def test_schema_source_and_summary(self):
        self.assertEqual(self.data["schema"], "gem_index.collections.v1")
        self.assertEqual(self.data["source"]["patch_table"], "PatchTable_latest.bin")
        if PATCH_PATH.is_file():
            digest = hashlib.sha256(PATCH_PATH.read_bytes()).hexdigest()
            self.assertEqual(self.data["source"]["patch_table_sha256"], digest)
        self.assertEqual(self.data["summary"], {
            "hero_groups": 25,
            "heroes": 71,
            "item_groups_total": 558,
            "item_groups_active": 538,
            "item_groups_expired": 20,
            "item_rows": 1635,
            "pets_collectible": 43,
            "pets_event": 1,
            "pet_tiers": 24,
            "monster_groups": 41,
            "monsters": 299,
            "monster_levels": 1495,
            "monster_bonus_tiers": 299,
        })

    def test_hero_collection_groups_and_bonuses(self):
        h = self.heroes
        self.assertEqual(len(h["groups"]), 25)
        self.assertEqual(h["summary"]["hero_join_matches"], 71)
        self.assertEqual(h["summary"]["hero_source_present"], 70)
        self.assertEqual(h["summary"]["grow_rows"], 331)
        first = h["groups"][0]
        self.assertEqual(first["collection_index"], 1111)
        self.assertEqual(first["connect_index"], 11111)
        self.assertEqual(first["name"], "The Beginning of a New History")
        self.assertEqual(first["hero_count"], 6)
        self.assertEqual(first["heroes"][0]["name"], "Retiff")
        self.assertEqual(first["heroes"][0]["source_en"], "Basic")
        effect = {b["ability"]: b["value"] for b in first["growth"]["effect"]}
        self.assertEqual(effect["MHP_IN"], 70)
        self.assertEqual(effect["MSP_IN"], 28)
        self.assertEqual(effect["ATK_IN"], 6)
        self.assertEqual(effect["IDEF_IN"], 8)
        self.assertEqual(effect["CRI_IN"], 2)
        self.assertEqual(effect["CRI_ATK_IN"], 36)
        self.assertEqual(effect["COOL_TIME_IN"], 30)  # raw native sum of all growth rows
        self.assertEqual(effect["CC_HIT_PROB_IN"], 14)
        self.assertEqual(effect["DEF_IN"], 12)
        self.assertEqual(effect["CRI_RES_IN"], 26)
        self.assertEqual(effect["CC_RES_PROB_IN"], 27)
        self.assertEqual(effect["IDEF_DEF_IN"], 20)
        self.assertEqual(effect["EVA_IN"], 10)
        self.assertEqual(effect["ICE_ATK_IN"], 30)
        self.assertEqual(effect["SP_REGEN_IN"], 2)
        self.assertEqual(effect["HIT_IN"], 10)
        self.assertIn("Level, Skill Level and Costume", first["growth"]["effect_note"])
        self.assertEqual({t["grow_type"] for t in first["growth"]["types"]}, {0, 1, 2})
        all_sources = "\n".join(hrow["source_label"] for g in h["groups"] for hrow in g["heroes"])
        self.assertIn("Event - Attendance Event Reward", all_sources)
        for g in h["groups"]:
            self.assertTrue(g["name"] and not g["name"].startswith("UI_"))
            for hero in g["heroes"]:
                self.assertTrue(hero["name"] and not hero["name"].startswith("UI_"))
                self.assertTrue(hero["collection_index"] == g["connect_index"])

    def test_item_collection_counts_filters_and_sources(self):
        it = self.items
        s = it["summary"]
        self.assertEqual(s["total_groups"], 558)
        self.assertEqual(s["active_groups"], 538)
        self.assertEqual(s["expired_groups"], 20)
        self.assertEqual(s["active_as_of"], "2026-12-28")
        self.assertEqual(s["active_by_tab"], {"attack": 246, "defense": 165, "etc": 119, "event": 8})
        self.assertEqual(s["all_by_tab"], {"attack": 246, "defense": 165, "etc": 119, "event": 28})
        self.assertEqual(s["total_rows"], 1635)
        self.assertEqual(s["distinct_primary_item_ids"], 559)
        self.assertEqual(s["distinct_substitute_item_ids"], 4)
        self.assertEqual(s["unresolved_item_names"], 0)
        self.assertEqual(s["active_groups_with_craftable_item"], 227)
        self.assertEqual(s["active_groups_all_items_craftable"], 55)
        self.assertEqual(s["primary_items_with_known_source"], 420)
        self.assertEqual(s["active_groups_all_sources_known"], 444)
        self.assertEqual(s["active_groups_with_source_gap"], 94)
        self.assertEqual(s["rows_with_icon"], 1360)
        by_index = {g["collection_index"]: g for g in it["groups"]}
        self.assertEqual(by_index[2001]["name"], "Cultist's Cry")
        self.assertEqual(by_index[2001]["tab"], "attack")
        self.assertTrue(by_index[2001]["active"])
        self.assertEqual(by_index[2001]["row_count"], 3)
        row = by_index[2001]["rows"][0]
        self.assertEqual(row["item_name"], "Colorless Earring")
        self.assertTrue(row["craftable"])
        self.assertIn(1061001, row["recipe_indices"])
        self.assertEqual(row["substitutes"][0]["item_id"], 4070610001)
        self.assertIn("Multi-Purpose Hand Tools", row["substitutes"][0]["name"])
        # Event collection: active Battle Pass groups and expired seasonal groups.
        event_active = [g for g in it["groups"] if g["active"] and g["tab"] == "event"]
        self.assertEqual(len(event_active), 8)
        bp = by_index[5026]
        self.assertEqual(bp["name"], "[Battle Pass - General] Pioneer\u2019s Wisdom")
        self.assertEqual(bp["rows"][0]["item_name"], "Battle Pass Season 2 Collection Registration Item")
        expired = [g for g in it["groups"] if not g["active"]]
        self.assertEqual(len(expired), 20)
        self.assertEqual(by_index[5093]["name"], "Infinite Breakthrough")
        self.assertTrue(by_index[5093]["rows"][0]["item_name"].endswith("Collection Registration Item"))
        # Tab and status semantics used by the UI.
        for tab, expected in (("attack", 246), ("defense", 165), ("etc", 119), ("event", 8)):
            active = [g for g in it["groups"] if g["active"] and g["tab"] == tab]
            self.assertEqual(len(active), expected)
            self.assertTrue(all(len(g["rows"]) == g["row_count"] for g in active))
            self.assertTrue(all(g["active"] for g in active))
        # No duplicate row keys inside a group, and primary item IDs resolve to real names.
        for g in it["groups"]:
            keys = [r["row_key"] for r in g["rows"]]
            self.assertEqual(len(keys), len(set(keys)))
            for r in g["rows"]:
                self.assertFalse(r["item_name"].startswith("Item "), r["item_name"])
                self.assertFalse(r["item_name"].startswith("ITEM_"), r["item_name"])
        self.assertEqual(sorted({g["tab"] for g in it["groups"]}), ["attack", "defense", "etc", "event"])

    def test_pet_collection_names_tiers_sources_and_bonuses(self):
        p = self.pets
        s = p["summary"]
        self.assertEqual(s["pets_total"], 44)
        self.assertEqual(s["pets_collectible"], 43)
        self.assertEqual(s["pets_event"], 1)
        self.assertEqual(s["collectible_by_grade"], {"Normal": 8, "Magic": 8, "Rare": 12, "Epic": 10, "Legendary": 5})
        self.assertEqual(s["collection_tiers"], 24)
        self.assertEqual(s["pet_skill_count"], 72)
        self.assertEqual(s["pets_with_icon_file"], 44)
        self.assertEqual(s["pets_with_specific_source"], 1)
        self.assertEqual(s["egg_source_types"], 7)
        self.assertEqual(s["summon_ticket_types"], 31)
        pets = {x["pet_index"]: x for x in p["pets"]}
        self.assertEqual(len(pets), 44)
        self.assertEqual(len(list(ICON_DIR.glob("*.webp"))), 44)
        for pet in p["pets"]:
            self.assertTrue(pet["icon_file_exists"])
            self.assertTrue((ROOT / "static" / "images" / "pets" / f"{pet['pet_index']}.webp").exists())
            self.assertNotIn(pet["name"], ("", None))
            self.assertFalse(pet["name"].startswith(("PET_", "UI_")))
            self.assertTrue(pet["skills"], pet["name"])
            for skill in pet["skills"]:
                self.assertTrue(skill["effects"], f"{pet['name']} {skill['name']}")
                self.assertIn("Passive", skill["name"])
            self.assertTrue(pet["desc"])
        # Event pet is excluded from standard collection progress.
        event = pets[3011]
        self.assertEqual(event["name"], "Santa Graver")
        self.assertTrue(event["event"])
        self.assertFalse(event["collectible"])
        self.assertEqual(len(event["acquisition"]["event_tickets"]), 6)
        self.assertEqual(event["acquisition"]["eggs"], [])
        self.assertEqual(event["acquisition"]["tickets"], [])
        self.assertTrue(any("X-mas" in s["name"] for s in event["acquisition"]["event_tickets"]))
        # Koko is the explicit named ticket source, with full passive bonuses.
        koko = pets[3]
        self.assertEqual(koko["name"], "Koko")
        self.assertEqual(koko["grade_label"], "Normal")
        self.assertEqual([s["item_id"] for s in koko["acquisition"]["specific"]], [4022110001])
        self.assertIn("Koko", koko["acquisition"]["specific"][0]["desc"])
        koko_effects = {b["ability"]: b["value"] for skill in koko["skills"] for b in skill["effects"]}
        self.assertEqual(koko_effects["EXP_RATE_IN_RATE"], 4)
        self.assertEqual(koko_effects["VIS_RATE_IN_RATE"], 12)
        self.assertEqual(koko_effects["MHP_IN"], 70)
        self.assertEqual(koko_effects["HP_POTION_QUANTITY_IN"], 100)
        koko_text = {b["display_text"] for skill in koko["skills"] for b in skill["effects"]}
        self.assertEqual(koko_text, {"Hero EXP Gain +4%", "Vis Gain +12%", "Max HP +70", "Max Number of HP Potions +100"})
        # Every standard pet has an egg pool and a ticket pool for its grade.
        for pet in p["pets"]:
            if pet["collectible"]:
                self.assertTrue(pet["acquisition"]["eggs"], pet["name"])
                self.assertTrue(pet["acquisition"]["tickets"], pet["name"])
                self.assertTrue(all(pet["grade"] in e["grades"] for e in pet["acquisition"]["eggs"]))
                self.assertTrue(all(pet["grade"] in t["grades"] for t in pet["acquisition"]["tickets"]))
        source_names = [s["name"] for s in p["sources"]["eggs"]]
        self.assertEqual(source_names, [
            "Lupino's Egg", "Shiny Lupino's Egg", "Gorgeous Lupino's Egg",
            "Brilliant Lupino's Egg", "Mysterious Lupino's Egg",
            "Ustiur's Egg (4-pack)", "Castilla Egg (6-Pack)",
        ])
        ticket_names = {t["name"] for t in p["sources"]["tickets"]}
        self.assertIn("Basic Pet Summon Ticket", ticket_names)
        self.assertIn("Legendary Pet Retry Ticket", ticket_names)
        self.assertFalse(any("1-Time" in n or "11-Time" in n for n in ticket_names))
        self.assertIn("Pet 1-Time Summon Ticket", [s["name"] for s in p["sources"]["specific_named"]])
        # Collection tiers: exact thresholds and bonuses from cPetCollectionTable.
        tiers = {x["grade"]: x for x in p["tiers"]}
        self.assertEqual([[t["threshold"] for t in tiers[g]["tiers"]] for g in (1, 2, 3, 4, 5)], [
            [2, 4, 6, 8], [2, 4, 6, 8], [2, 4, 6, 8, 10, 12], [2, 4, 6, 8, 10], [1, 2, 3, 4, 5],
        ])
        def texts(grade, threshold):
            tier = next(t for t in tiers[grade]["tiers"] if t["threshold"] == threshold)
            return [b["display_text"] for b in tier["bonuses"]]
        self.assertEqual(texts(1, 2), ["Defense +2"])
        self.assertEqual(texts(2, 2), ["Max SP +3"])
        self.assertEqual(texts(2, 4), ["HP Recovery +1"])
        self.assertEqual(texts(3, 2), ["HP Potion Recovery +1%", "Max HP +20"])
        self.assertEqual(texts(4, 2), ["Status Effect Resistance +31", "Attack +4"])
        self.assertEqual(texts(5, 5), ["Block +180", "PvP Attack +17"])
        # Raw label for % rate abilities was fixed (not "Mhp").
        rate = next(b for t in tiers[5]["tiers"] if t["threshold"] == 3 for b in t["bonuses"] if b["ability"] == "MHP_IN_RATE")
        self.assertEqual(rate["label"], "Max HP")
        self.assertEqual(rate["display_text"], "Max HP +4%")

    def test_monster_collection_regions_levels_and_bonuses(self):
        m = self.monsters
        s = m["summary"]
        self.assertEqual(s["groups"], 41)
        self.assertEqual(s["monsters"], 299)
        self.assertEqual(s["distinct_monsters"], 299)
        self.assertEqual(s["levels"], 1495)
        self.assertEqual(s["bonus_tiers"], 299)
        self.assertEqual(s["monster_join_matches"], 299)
        self.assertEqual(s["map_join_matches"], 41)
        self.assertEqual(s["boss_icon_coverage"], 299)
        self.assertEqual(s["distinct_piece_items"], 299)
        self.assertEqual(s["piece_explicit_name_count"], 221)
        self.assertEqual(s["duplicate_name_key_count"], 3)
        duplicates = {d["name_key"]: d for d in s["duplicate_name_groups"]}
        self.assertEqual(set(duplicates), {"MAP_NAME_4", "MAP_NAME_7", "MAP_NAME_46"})
        self.assertEqual(duplicates["MAP_NAME_46"]["map_name"], "Land of the Dead")
        for g in m["groups"]:
            self.assertEqual(g["total_levels"], g["monster_count"] * 5)
            self.assertEqual(len(g["bonus_tiers"]), g["monster_count"])
            for monster in g["monsters"]:
                self.assertEqual([l["level"] for l in monster["levels"]], [1, 2, 3, 4, 5])
                self.assertTrue(monster["monster_name"])
                self.assertTrue(monster["piece_name"])
                self.assertTrue(monster["icon_exists"])
                self.assertEqual(len(monster["levels"]), 5)
            if g["duplicate_name"]:
                self.assertIn(f"{g['duplicate_index']}/{g['duplicate_total']}", g["display_name"])
        el_lago = next(g for g in m["groups"] if g["name_key"] == "MAP_NAME_34")
        self.assertEqual(el_lago["display_name"], "El Lago de Tres Hermanas")
        self.assertEqual(el_lago["monster_count"], 9)
        self.assertEqual(el_lago["total_levels"], 45)
        self.assertEqual(el_lago["map"]["world_key"], "WORLD_AUCHBATTLE2_01")
        tiers = {t["level_value"]: [b["display_text"] for b in t["bonuses"]] for t in el_lago["bonus_tiers"]}
        self.assertEqual(tiers[5], ["Status Effect Resistance +5", "Critical Resistance +4"])
        self.assertEqual(tiers[10], ["Critical Damage +22", "Cooldown -5"])
        self.assertEqual(tiers[15], ["Max SP +9", "Attack +2"])
        self.assertEqual(tiers[20], ["Max HP +10", "Critical Damage +22"])
        self.assertEqual(tiers[25], ["Cooldown -5", "Status Effect Chance +10"])
        self.assertEqual(tiers[30], ["Max HP +20", "Critical Damage +22"])
        self.assertEqual(tiers[35], ["Status Effect Chance +10", "Cooldown -5"])
        self.assertEqual(tiers[40], ["Max SP +9", "Status Effect Resistance +5"])
        self.assertEqual(tiers[45], ["Attack +2", "Critical +4"])
        el_lago_costs = [l["item_value"] for mon in el_lago["monsters"] for l in mon["levels"]]
        self.assertTrue(all(isinstance(c, int) and c > 0 for c in el_lago_costs))
        all_costs = [l["item_value"] for g in m["groups"] for mon in g["monsters"] for l in mon["levels"]]
        self.assertTrue(all(isinstance(c, int) and c > 0 for c in all_costs))
        self.assertTrue({1, 75, 200, 800, 5000, 10000}.issubset(set(all_costs)))

    @unittest.skipUnless(
        PATCH_PATH.is_file() and (ROOT / "data" / "probes" / "patchtable_full_keys.json").is_file(),
        "needs local PatchTable_latest.bin and patchtable_full_keys.json",
    )
    def test_builder_reproduces_checked_in_dataset(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "collection_data.json"
            built = build_collection_data(as_of="2026-12-28", out_path=out)
            self.assertEqual(built["summary"], self.data["summary"])
            self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["summary"], self.data["summary"])
            self.assertEqual(built["source"]["patch_table_sha256"], self.data["source"]["patch_table_sha256"])
            # Deterministic summary and pet sources across a fresh build.
            self.assertEqual(len(built["pets"]["pets"]), 44)

    @unittest.skipUnless(PATCH_PATH.is_file(), "needs local PatchTable_latest.bin")
    def test_allow_content_drift_relocates_shifted_tables(self):
        raw = PATCH_PATH.read_bytes()
        expected = collection_module.parse_tables(raw)
        shifted = {
            name: (offset + 4096, count + 7)
            for name, (offset, count) in collection_module.TABLE_ANCHORS.items()
        }
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "collection_data.json"
            with mock.patch.dict(collection_module.TABLE_ANCHORS, shifted, clear=True):
                with self.assertRaises(ValueError):
                    collection_module.parse_tables(raw)
                located = collection_module.parse_tables(raw, allow_content_drift=True)
                self.assertEqual(located, expected)
                built = build_collection_data(
                    as_of="2026-12-28", out_path=out, allow_content_drift=True
                )
        self.assertEqual(built["summary"], self.data["summary"])
        self.assertEqual(len(built["pets"]["pets"]), 44)


if __name__ == "__main__":
    unittest.main(verbosity=2)
