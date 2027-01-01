"""Tests for the live cDropTable monster-drop overlay (data/monster_live_drops.json).

The canonical dataset (data/gem_loot_finder.json) is not changed: the web app
overlays the live cDropTable pools at boot, the same way the weekly dungeon and
Rion Dungeon overlays work.
"""
import csv
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "monster_live_drops.json"
APP = ROOT / "data" / "gem_loot_finder.json"
COMBINED = ROOT / "data" / "research" / "native_drop_pipeline" / "combined_drop_research.csv"
PATCHTABLE = ROOT / "PatchTable_latest.bin"
CSS = ROOT / "static" / "css" / "styles.css"
APP_JS = ROOT / "static" / "js" / "app.js"
SERVER = ROOT / "server.py"
BUILDER = ROOT / "tools" / "build_live_monster_drops.py"

ELITE_MUERTOS_DROPS = {
    4070711422: 100.0,
    4010110011: 0.15,
    4010120006: 0.03,
    4010130005: 0.015,
    4070130004: 0.0106,
    4070140005: 0.01,
    4021230001: 0.008,
    5022210004: 0.0061,
    5022110004: 0.0031,
    4010170006: 0.003,
    4010670006: 0.001,
    4010770006: 0.001,
    4010870006: 0.001,
    4010370006: 0.00075,
    4010270006: 0.00075,
    4010570006: 0.00075,
    4010470006: 0.00075,
}


def load_data():
    return json.loads(DATA.read_text(encoding="utf-8"))


def read_combined():
    raw = COMBINED.read_bytes()
    text = None
    for enc in ("cp949", "utf-8-sig", "utf-8"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    return list(csv.DictReader(io.StringIO(text)))


class LiveMonsterDropsDataTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = load_data()
        cls.app = json.loads(APP.read_text(encoding="utf-8"))
        cls.app_monsters = {str(m["id"]): m for m in cls.app["monsters"]}
        cls.app_items = {str(it["id"]) for it in cls.app["items"]}

    def test_schema_and_counts(self):
        d = self.data
        self.assertEqual(d["schema"], "gem_index.monster_live_drops.v1")
        self.assertEqual(d["generated_by"], "tools/build_live_monster_drops.py")
        counts = d["counts"]
        self.assertEqual(counts["app_monsters"], 1303)
        self.assertEqual(counts["live_csv_monsters"], 304)
        self.assertEqual(counts["overlay_monsters"], 537)
        self.assertEqual(counts["overlay_monsters_by_native_mid"], 233)
        self.assertEqual(counts["overlay_rows"], 12808)
        self.assertEqual(counts["drop_items"], 702)
        self.assertEqual(counts["drop_items_missing_from_catalog"], 28)
        self.assertEqual(len(d["monsters"]), 537)
        self.assertEqual(len(d["drop_items"]), 702)
        self.assertEqual(sum(len(m["drops"]) for m in d["monsters"].values()), 12808)
        self.assertTrue(d["checks"]["overlay_monsters_in_app"])
        self.assertTrue(d["checks"]["combined_csv_matches"])
        self.assertEqual(d["checks"]["combined_csv_rows"], 12293)
        self.assertEqual(len(d["checks"]["drop_item_ids_missing_from_catalog"]), 28)
        self.assertEqual(d["sources"]["native_drop_records"],
                         "data/research/native_drop_pipeline/native_drop_records.json")
        self.assertIn(4070111005, [int(x) for x in d["checks"]["drop_item_ids_missing_from_catalog"]])

    def test_patchtable_rows_match_used_drop_keys(self):
        if not PATCHTABLE.is_file():
            self.skipTest("PatchTable_latest.bin not present")
        checks = self.data["checks"]
        self.assertTrue(checks["patchtable_present"])
        self.assertEqual(checks["keys_checked"], 417)
        self.assertEqual(checks["mismatched_keys"], [])

    def test_canonical_dataset_untouched(self):
        self.assertEqual(len(self.app["items"]), 1105)
        self.assertEqual(len(self.app["monsters"]), 1303)
        legacy = self.app_monsters["10422"]
        self.assertEqual(sorted(legacy["drops"]), [4010110011, 4010120006, 4010130005, 4070711422])
        self.assertNotIn("4070111005", self.app_items)

    def test_elite_muertos_el_scout_live_pool(self):
        entry = self.data["monsters"]["10422"]
        self.assertEqual(entry["live_monster_id"], "m10422")
        self.assertEqual(entry["drop_keys"], [10422])
        self.assertEqual(entry["native_mids"], [10422])
        got = {d["item_id"]: d["rate_pct"] for d in entry["drops"]}
        self.assertEqual(got, ELITE_MUERTOS_DROPS)
        self.assertEqual(len(entry["drops"]), 17)
        by_id = {d["item_id"]: d for d in entry["drops"]}
        self.assertEqual(by_id[4010170006]["name_en"], "Wrath of the Dead")
        self.assertEqual(by_id[4010170006]["rarity"], "Epic")
        self.assertEqual(by_id[4010130005]["rarity"], "Rare")
        self.assertEqual(by_id[4010120006]["rarity"], "Magic")
        self.assertEqual(by_id[4070711422]["category"], "Monster Piece")
        rates = [d["rate_pct"] for d in entry["drops"]]
        self.assertEqual(rates, sorted(rates, reverse=True))

    def test_native_mid_monsters_share_the_live_block(self):
        for mid in ("10001", "250038", "10287", "280003"):
            entry = self.data["monsters"][mid]
            self.assertEqual(entry["live_monster_id"], "m250038")
            self.assertEqual(len(entry["drops"]), 13)
            self.assertIn(4070710001, [d["item_id"] for d in entry["drops"]])
        self.assertNotIn("10426", self.data["monsters"])  # Jacquin Grizzly keeps legacy drops

    def test_former_zero_loot_world_monsters(self):
        for mid in ("280105", "280132"):
            entry = self.data["monsters"][mid]
            ids = {d["item_id"]: d for d in entry["drops"]}
            self.assertEqual(len(ids), 4)
            self.assertEqual(ids[101]["rate_pct"], 100.0)
            self.assertEqual(ids[4070110003]["rate_pct"], 5.808)

    def test_overlay_invariants(self):
        d = self.data
        combined = read_combined()
        live = [
            r for r in combined
            if (r.get("Data source") or "").strip() in ("Live", "Live + Historical")
        ]
        live_ids = {r["Monster ID"].strip().lstrip("m") for r in live}
        name_bylive = {}
        for r in live:
            name_bylive.setdefault(r["Monster ID"].strip().lstrip("m"), (r.get("Monster") or "").strip())
        for mid, entry in d["monsters"].items():
            self.assertIn(mid, self.app_monsters, f"overlay monster {mid} is not in the app dataset")
            live_id = entry["live_monster_id"].lstrip("m")
            self.assertIn(live_id, live_ids)
            item_ids = [drop["item_id"] for drop in entry["drops"]]
            self.assertEqual(len(item_ids), len(set(item_ids)), f"duplicate drop item on monster {mid}")
            rates = [drop["rate_pct"] for drop in entry["drops"]]
            self.assertEqual(rates, sorted(rates, reverse=True), f"drops of {mid} are not sorted by rate")
            self.assertTrue(entry["drop_keys"], f"monster {mid} has no drop key")
            own = name_bylive[live_id].casefold()
            for drop in entry["drops"]:
                meta = d["drop_items"][str(drop["item_id"])]
                self.assertEqual(meta["name_en"], drop["name_en"])
                self.assertEqual(meta["rarity"], drop["rarity"])
                self.assertEqual(meta["category"], drop["category"])
                if drop["category"] == "Monster Piece":
                    self.assertEqual(drop["name_en"].casefold(), own, f"monster {mid} carries a foreign codex piece")
        missing = sorted(i for i in d["drop_items"] if i not in self.app_items)
        self.assertEqual([int(x) for x in missing], d["checks"]["drop_item_ids_missing_from_catalog"])

    def test_builder_reproduces_committed_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "preview.json"
            result = subprocess.run(
                [sys.executable, str(BUILDER), "--out", str(out)],
                cwd=str(ROOT), capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            built = json.loads(out.read_text(encoding="utf-8"))
        committed = load_data()
        self.assertEqual(built["counts"], committed["counts"])
        self.assertEqual(built["monsters"], committed["monsters"])
        self.assertEqual(built["drop_items"], committed["drop_items"])
        # Volatile metadata and optional local-only input checks are not compared.
        for volatile in (
            "patchtable_present", "patchtable_sha256", "keys_checked", "mismatched_keys",
            "combined_csv_present", "combined_csv_rows", "combined_csv_matches",
        ):
            built["checks"].pop(volatile, None)
            committed["checks"].pop(volatile, None)
        self.assertEqual(built["checks"], committed["checks"])

    def test_builder_runs_without_optional_inputs(self):
        """A clean checkout has no research CSV and no PatchTable_latest.bin."""
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "preview.json"
            missing = Path(tmp) / "missing_input"
            result = subprocess.run(
                [
                    sys.executable, str(BUILDER),
                    "--combined", str(missing), "--patchtable", str(missing),
                    "--out", str(out),
                ],
                cwd=str(ROOT), capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            built = json.loads(out.read_text(encoding="utf-8"))
        self.assertFalse(built["checks"]["patchtable_present"])
        self.assertEqual(built["checks"]["keys_checked"], 0)
        self.assertFalse(built["checks"]["combined_csv_present"])
        self.assertIsNone(built["checks"]["combined_csv_matches"])
        self.assertIsNone(built["sources"]["patchtable"])
        self.assertIsNone(built["sources"]["combined_drop_research"])
        self.assertEqual(built["monsters"], self.data["monsters"])
        self.assertEqual(built["drop_items"], self.data["drop_items"])


class LiveMonsterDropsWiringTest(unittest.TestCase):
    def test_server_route(self):
        server = SERVER.read_text(encoding="utf-8")
        self.assertIn('LIVE_MONSTER_DROPS_FILE = ROOT / "data" / "monster_live_drops.json"', server)
        self.assertIn('@app.get("/data/monster_live_drops.json")', server)
        self.assertIn("def get_live_monster_drops():", server)

    def test_app_fetch_and_overlay(self):
        js = APP_JS.read_text(encoding="utf-8")
        self.assertIn('fetch("/data/monster_live_drops.json")', js)
        self.assertIn("const LIVE_MONSTER_DROPS = ", js)
        self.assertIn("function applyLiveMonsterDrops()", js)
        self.assertIn("applyLiveMonsterDrops();", js)
        self.assertIn('sourceType === "native_live_cDropTable"', js)
        self.assertLess(
            js.index('fetch("/data/monster_live_drops.json")'),
            js.index('fetch("/data/weekly_dungeons.json")'),
            "live overlay must load before the weekly dungeon overlay",
        )
        self.assertLess(
            js.index('fetch("/data/monster_live_drops.json")'),
            js.index('fetch("/data/rion_dungeon_audit.json")'),
            "live overlay must load before the Rion Dungeon overlay",
        )

    def test_packaging_lists_the_data_file(self):
        package = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
        self.assertIn("data/monster_live_drops.json", package["build"]["files"])
        android_src = (ROOT / "android" / "build_apk.py").read_text(encoding="utf-8")
        self.assertIn('"data/monster_live_drops.json": "data/monster_live_drops.json"', android_src)
        gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
        self.assertIn("!/data/monster_live_drops.json", gitignore)

    def test_rarity_colors(self):
        css = CSS.read_text(encoding="utf-8")
        # Drop rarity palette: Normal grey, Magic green, Rare blue, Epic purple,
        # Legendary gold, Mythic bright red.
        for line in (
            "--r-normal: #9aa4b8;",
            "--r-magic: #3fbf6f;",
            "--r-rare: #3b8bf0;",
            "--r-epic: #a259e6;",
            "--r-legendary: #f5a623;",
            "--r-mythic: #ff2b2b;",
            ".badge.rarity.Normal { background: #4a5266; }",
            ".badge.rarity.Magic { background: #1e8047; }",
            ".badge.rarity.Rare { background: #2f6fb0; }",
            ".badge.rarity.Epic { background: #7a4bb0; }",
            ".badge.rarity.Legendary { background: #c9820f; }",
            ".badge.rarity.Mythic { background: #e02424; }",
            ".badge.rarity.Elder { background: #17757a; }",
        ):
            self.assertIn(line, css)
        # Old Magic blue / Rare purple / Epic magenta / Mythic dark red must be gone.
        for old in (
            ".badge.rarity.Magic { background: #2f6fb0; }",
            ".badge.rarity.Rare { background: #7a4bb0; }",
            ".badge.rarity.Epic { background: #b53d97; }",
            ".badge.rarity.Mythic { background: #c53434; }",
            "--r-magic: #4a9fe8;",
            "--r-rare: #b07bf0;",
            "--r-epic: #e85fd0;",
            "--r-mythic: #f25454;",
        ):
            self.assertNotIn(old, css)
        self.assertIn(".r-Magic { --rarity-accent: var(--r-magic); --rarity-ink: #9fe8b4;", css)
        self.assertIn(".r-Rare { --rarity-accent: var(--r-rare); --rarity-ink: #a8d2ff;", css)
        self.assertIn(".r-Epic { --rarity-accent: var(--r-epic); --rarity-ink: #d8b6ff;", css)
        self.assertIn(".r-Mythic { --rarity-accent: var(--r-mythic); --rarity-ink: #ff9c9c;", css)


if __name__ == "__main__":
    unittest.main()
