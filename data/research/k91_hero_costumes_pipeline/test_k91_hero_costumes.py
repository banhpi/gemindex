#!/usr/bin/env python3
"""Self-checks for the K91 hero costume tables, joins, costs and web export."""
from __future__ import annotations

import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(HERE))

import build_k91_hero_costumes as builder  # noqa: E402
import build_k91_web as web  # noqa: E402

OUT_DIR = HERE / "outputs"
WEB_FILE = HERE / "web" / "k91_hero_costumes_web.json"


class K91HeroCostumeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = builder.DEFAULT_PATCH.read_bytes()
        cls.payload, _ = builder.build_dataset(cls.raw, builder.DEFAULT_K78)
        cls.full = json.loads((OUT_DIR / "k91_hero_costumes.json").read_text(encoding="utf-8"))
        cls.validation = json.loads((OUT_DIR / "k91_validation.json").read_text(encoding="utf-8"))
        cls.web = json.loads(WEB_FILE.read_text(encoding="utf-8"))

    def test_table_anchors_and_row_counts(self):
        costumes = builder.parse_costume_rows(self.raw)
        shops = builder.parse_shop_rows(self.raw)
        links = builder.find_item_costume_map(self.raw)
        self.assertEqual(len(costumes), 592)
        self.assertEqual(len(shops), 341)
        self.assertEqual(len(links), 461)
        self.assertEqual(builder.COSTUME_COUNT_OFFSET, 51055429)
        self.assertEqual(builder.SHOP_COUNT_OFFSET, 50198263)
        self.assertEqual(self.full["source"]["item_costume_map"], {
            "offset": 45881346, "record_size": 34, "rows": 461, "runs": 7,
            "run_offsets": [45881346, 45914802, 45915482, 45916026, 45916944, 45917930, 45919800],
        })
        self.assertEqual(self.full["source"]["catalog_pairs"], 9290)

    def test_hero_roster_and_counts(self):
        counts = self.payload["counts"]
        self.assertEqual(len(self.payload["heroes"]), 75)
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
        self.assertEqual(counts["missing_english_names"], 0)
        self.assertEqual(counts["currencies"], 3)
        self.assertEqual(counts["currency_usage"], {"4022310001": 80, "4022410001": 27, "4022413001": 2})
        self.assertEqual(counts["item_costume_map_rows"], 461)
        self.assertEqual(counts["item_costume_map_runs"], 7)
        for code, hero in self.payload["heroes"].items():
            self.assertTrue(hero["costumes"], code)
            defaults = [c for c in hero["costumes"] if c["default"]]
            self.assertEqual(sorted(c["kind"] for c in defaults), ["outfit", "weapon"], code)
            self.assertTrue(all(c["kind"] in ("outfit", "weapon") for c in hero["costumes"]), code)
            weapons = [c for c in hero["costumes"] if c["kind"] == "weapon"]
            self.assertEqual(sum(1 for c in weapons if c["default"]), 1, code)
            self.assertTrue(all(c["purchase_able"] for c in weapons if not c["default"]), code)
            for costume in defaults:
                self.assertIsNone(costume["cost"], code)

    def test_clair2_and_jaina_costs(self):
        clair = {c["index"]: c for c in self.payload["heroes"]["CLAIR2"]["costumes"]}
        self.assertEqual(clair[1069001]["name"], "Sunset Rouge")
        self.assertEqual(clair[1069001]["cost"]["currency_item_id"], 4022310001)
        self.assertEqual(clair[1069001]["cost"]["amount"], 9)
        self.assertEqual(clair[1069001]["cost"]["currency_name"], "Normal Costume Ticket")
        self.assertEqual(clair[1069003]["name"], "Shooter School Outfit")
        self.assertEqual(clair[1069003]["cost"]["currency_item_id"], 4022410001)
        self.assertEqual(clair[1069003]["cost"]["amount"], 6)
        self.assertEqual(clair[1069003]["cost"]["currency_name"], "Special Costume Ticket")

        jaina = {c["index"]: c for c in self.payload["heroes"]["JAINA"]["costumes"]}
        self.assertEqual(jaina[1081001]["name"], "Enfermera Jaina")
        self.assertEqual(jaina[1081001]["cost"]["currency_item_id"], 4022413001)
        self.assertEqual(jaina[1081001]["cost"]["amount"], 5)
        self.assertEqual(jaina[1081001]["cost"]["currency_name"], "Jaina Exclusive Costume Ticket")

        self.assertEqual((clair[2069000]["name"], clair[2069000]["kind"], clair[2069000]["default"], clair[2069000]["cost"]), ("Shooting Cannon", "weapon", True, None))
        self.assertEqual((clair[1069000]["kind"], clair[1069001]["kind"]), ("outfit", "outfit"))

        self.assertEqual((jaina[2081000]["name"], jaina[2081000]["default"], jaina[2081000]["cost"]), ("Divine Shotgun", True, None))
        self.assertEqual((jaina[2081002]["name"], jaina[2081002]["kind"], jaina[2081002]["cost"]["amount"]), ("Black Dragonic Shotgun", "weapon", 5))
        self.assertEqual(jaina[2081002]["cost"]["currency_item_id"], 4022413001)
        self.assertEqual(jaina[2081002]["cost"]["currency_name"], "Jaina Exclusive Costume Ticket")

        retiff = {c["index"]: c for c in self.payload["heroes"]["RETIFF"]["costumes"]}
        self.assertEqual(retiff[1001001]["cost"]["amount"], 7)
        self.assertEqual(retiff[1001003]["cost"]["amount"], 9)
        self.assertEqual((retiff[2001000]["name"], retiff[2001000]["default"], retiff[2001000]["cost"]), ("Iron Sword & Tower Shield", True, None))
        self.assertEqual((retiff[2001002]["name"], retiff[2001002]["cost"]["amount"]), ("Black Dragonic Sword & Black Dragonic Shield", 5))
        self.assertEqual(retiff[2001002]["cost"]["currency_item_id"], 4022310001)

        lisa = {c["index"]: c for c in self.payload["heroes"]["LISA"]["costumes"]}
        self.assertEqual((lisa[2025003]["name"], lisa[2025003]["cost"]["amount"], lisa[2025003]["cost"]["currency_item_id"]), ("Sharpened Spade", 6, 4022410001))
        backho = {c["index"]: c for c in self.payload["heroes"]["BACKHO"]["costumes"]}
        self.assertEqual((backho[2041002]["name"], backho[2041002]["cost"]["amount"], backho[2041002]["cost"]["currency_item_id"]), ("Emperor", 6, 4022410001))

    def test_content_drift_flag_reports_missing_images_as_warnings(self):
        missing_dir = HERE / "outputs" / "__missing_images_for_test__"
        strict = builder.validate_payload(self.payload, missing_dir)
        self.assertFalse(strict["all_checks_pass"])
        drift = builder.validate_payload(self.payload, missing_dir, allow_content_drift=True)
        self.assertFalse(drift["all_checks_pass"])
        self.assertEqual(len(drift["checks"]), 22)
        failed = [c["name"] for c in drift["checks"] if not c["pass"]]
        self.assertEqual(
            failed,
            ["all costume WebP images exist", "all currency icons exist"],
        )
        detail = next(c["detail"] for c in drift["checks"] if c["name"] == "all costume WebP images exist")
        self.assertIn("allowed content drift", detail)
        flags = {c["name"]: c["drift_tolerated"] for c in drift["checks"]}
        self.assertTrue(flags["all costume WebP images exist"])
        self.assertTrue(flags["roster clothing costumes = 129"])
        self.assertTrue(flags["roster weapon costumes = 130"])
        self.assertFalse(flags["all purchaseable costumes have a shop cost"])

    def test_validation_status_keeps_structural_failures_blocking(self):
        structural = {"checks": [{
            "name": "all purchaseable costumes have a shop cost",
            "pass": False,
            "drift_tolerated": False,
        }]}
        snapshot = {"checks": [{
            "name": "roster clothing costumes = 129",
            "pass": False,
            "drift_tolerated": True,
        }]}
        mixed = {"checks": structural["checks"] + snapshot["checks"]}
        ok = {"checks": [{"name": "ok", "pass": True, "drift_tolerated": False}]}
        self.assertEqual(builder.validation_status(ok, allow_content_drift=True), "ok")
        self.assertEqual(builder.validation_status(structural, allow_content_drift=True), "failed")
        self.assertEqual(builder.validation_status(structural, allow_content_drift=False), "failed")
        self.assertEqual(builder.validation_status(snapshot, allow_content_drift=True), "warning")
        self.assertEqual(builder.validation_status(snapshot, allow_content_drift=False), "failed")
        self.assertEqual(builder.validation_status(mixed, allow_content_drift=True), "failed")

    def test_main_structural_failure_returns_one_under_drift(self):
        payload = {
            "heroes": {},
            "currencies": {},
            "counts": {"heroes_with_costumes": 0, "costumes": 0, "outfits": 0, "weapon_costumes": 0, "priced": 0, "currencies": 0},
        }
        invalid = {
            "schema": "k91.hero_costumes.validation.v1",
            "checks": [{
                "name": "all purchaseable costumes have a shop cost",
                "pass": False,
                "detail": "",
                "drift_tolerated": False,
            }],
            "all_checks_pass": False,
        }
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "out"
            argv = [
                "build_k91_hero_costumes.py",
                "--patch", str(builder.DEFAULT_PATCH),
                "--k78", str(builder.DEFAULT_K78),
                "--out-dir", str(out_dir),
                "--no-convert",
                "--allow-content-drift",
            ]
            with mock.patch.object(builder, "build_dataset", return_value=(payload, {})), \
                    mock.patch.object(builder, "validate_payload", return_value=invalid), \
                    mock.patch.object(sys, "argv", argv), \
                    contextlib.redirect_stdout(io.StringIO()) as out:
                code = builder.main()
            self.assertEqual(code, 1)
            self.assertIn("VALIDATION FAILED", out.getvalue())
            self.assertTrue((out_dir / "k91_validation.json").exists())

    def test_main_drift_mode_writes_outputs_and_returns_zero(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "out"
            missing_images = Path(tmp) / "no_images"
            proc = subprocess.run(
                [
                    sys.executable,
                    str(HERE / "build_k91_hero_costumes.py"),
                    "--patch", str(builder.DEFAULT_PATCH),
                    "--k78", str(builder.DEFAULT_K78),
                    "--out-dir", str(out_dir),
                    "--static-images", str(missing_images),
                    "--allow-content-drift",
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            validation = json.loads((out_dir / "k91_validation.json").read_text(encoding="utf-8"))
            self.assertFalse(validation["all_checks_pass"])
            failed = [c["name"] for c in validation["checks"] if not c["pass"]]
            self.assertEqual(
                failed,
                ["all costume WebP images exist", "all currency icons exist"],
            )
            self.assertIn("VALIDATION WARNINGS (content drift allowed)", proc.stdout)

    def test_validation_and_web_export(self):
        self.assertTrue(self.validation["all_checks_pass"])
        self.assertEqual(len(self.validation["checks"]), 22)
        self.assertTrue(all(c["pass"] for c in self.validation["checks"]))
        self.assertEqual(self.validation, self.full["validation"])
        expected_web = web.build_payload(OUT_DIR)
        self.assertEqual(self.web, expected_web)
        self.assertEqual(self.web["schema"], "k91.hero_costumes.web.v1")
        self.assertTrue(self.web["validated"])
        notes = " ".join(self.web["notes"])
        self.assertIn("not checked in game", notes)
        self.assertIn("no costume shop row has an active discount", notes)
        self.assertIn("COSTUME_TYPE 2", notes)
        self.assertIn("pose packages are excluded", notes)
        self.assertEqual(sum(1 for h in self.web["heroes"].values() for c in h["costumes"] if c["kind"] == "weapon"), 130)
        self.assertEqual(sum(1 for h in self.web["heroes"].values() for c in h["costumes"] if c["kind"] == "outfit"), 129)
        for cur in self.web["currencies"].values():
            self.assertTrue((ROOT / cur["icon"].lstrip("/")).is_file(), cur["icon"])
        for hero in self.web["heroes"].values():
            for costume in hero["costumes"]:
                self.assertTrue((ROOT / costume["image"].lstrip("/")).is_file(), costume["image"])


if __name__ == "__main__":
    unittest.main()
