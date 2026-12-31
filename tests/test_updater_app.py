#!/usr/bin/env python3
"""Focused tests for the standalone content updater.

All apply/rollback tests use temporary roots.  No live project data is edited.
Run from the project root:
    PYTHONDONTWRITEBYTECODE=1 python -m pytest tests/test_updater_app.py -q
or:
    PYTHONDONTWRITEBYTECODE=1 python tests/test_updater_app.py
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:
    from updater.__main__ import _print_check  # noqa: E402
    from updater.diffs import analyze, normalize_json, semantic_view, _compare_keyed  # noqa: E402
    from updater.engine import Updater, UpdaterError, _is_drift_tolerated_check, _valid_tlv_payload  # noqa: E402
    from updater.manifest import Domain, Manifest, Step, production_manifest  # noqa: E402
    from updater.server import create_app  # noqa: E402
except ModuleNotFoundError as exc:  # standalone content updater is not in release checkouts
    raise unittest.SkipTest("standalone PatchTable content updater is not part of this release") from exc

HERO_REL = "data/research/k78_hero_pipeline/outputs/k78_heroes.json"
EQUIP_REL = "data/research/k82_equipment_base_stats_pipeline/outputs/k82_equipment_base_stats.json"
MONSTER_REL = "data/research/k83_monster_profiles_pipeline/outputs/k83_monster_profiles.json"
ROSTER_REL = "data/research/k77_monster_map_pipeline/monster_map_roster_k77.json"
NOTES_REL = "data/research/k82_equipment_base_stats_pipeline/outputs/extra_notes.txt"
FARM_REL = "data/research/k87_farm_finder_pipeline/outputs/k87_farm_finder.json"

FAKE_BUILDER = r'''#!/usr/bin/env python3
import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

p = argparse.ArgumentParser()
p.add_argument("--input", type=Path, required=True)
p.add_argument("--root", type=Path, required=True)
p.add_argument("--out-root", type=Path, required=True)
args = p.parse_args()
spec = json.loads(args.input.read_text(encoding="utf-8"))
if spec.get("fail"):
    print("simulated pipeline failure", file=sys.stderr)
    raise SystemExit(3)

root = args.root
out = args.out_root

def write_text(rel, text):
    path = out / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")

def copy_live(rel):
    path = out / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((root / rel).read_bytes())

def write_json(rel, obj):
    write_text(rel, json.dumps(obj, ensure_ascii=False, indent=1) + "\n")

if "heroes" in spec:
    hero_doc = {"heroes": spec["heroes"]}
    if "hero_validation" in spec:
        hero_doc["validation"] = spec["hero_validation"]
    write_json("data/research/k78_hero_pipeline/outputs/k78_heroes.json", hero_doc)
else:
    copy_live("data/research/k78_hero_pipeline/outputs/k78_heroes.json")

if "equipment_rows" in spec:
    write_json(
        "data/research/k82_equipment_base_stats_pipeline/outputs/k82_equipment_base_stats.json",
        {"rows": spec["equipment_rows"]},
    )
else:
    copy_live("data/research/k82_equipment_base_stats_pipeline/outputs/k82_equipment_base_stats.json")

if "profiles" in spec:
    write_json(
        "data/research/k83_monster_profiles_pipeline/outputs/k83_monster_profiles.json",
        {"counts": {"native_monster_rows": len(spec["profiles"])}, "profiles": spec["profiles"]},
    )
else:
    copy_live("data/research/k83_monster_profiles_pipeline/outputs/k83_monster_profiles.json")

if "maps" in spec:
    write_json(
        "data/research/k77_monster_map_pipeline/monster_map_roster_k77.json",
        {
            "validation": {
                "cMonsterSpawnTable": {"count": spec.get("spawn_points", 10)},
                "spawn_list": {"rows": spec.get("spawn_rows", 2)},
                "join": {"expanded_monster_spawnpoint_links": spec.get("spawn_points", 10)},
            },
            "maps": spec["maps"],
        },
    )
else:
    copy_live("data/research/k77_monster_map_pipeline/monster_map_roster_k77.json")

if "extra_notes" in spec:
    write_text("data/research/k82_equipment_base_stats_pipeline/outputs/extra_notes.txt", spec["extra_notes"])
else:
    copy_live("data/research/k82_equipment_base_stats_pipeline/outputs/extra_notes.txt")

farm = json.loads((root / "data/research/k87_farm_finder_pipeline/outputs/k87_farm_finder.json").read_text(encoding="utf-8"))
farm["generated_at"] = datetime.now(timezone.utc).isoformat()
if "farm_rows" in spec:
    farm["rows"] = spec["farm_rows"]
write_json("data/research/k87_farm_finder_pipeline/outputs/k87_farm_finder.json", farm)
'''

FAKE_EXTRACTOR = r'''#!/usr/bin/env python3
import argparse
import sys
from pathlib import Path

p = argparse.ArgumentParser()
p.add_argument("--out", type=Path, required=True)
p.add_argument("--client", default=None)
p.add_argument("--bundle", default=None)
args = p.parse_args()
if args.client is not None and not Path(args.client).is_dir():
    print("client folder missing", file=sys.stderr)
    raise SystemExit(2)
candidate = Path(__file__).with_name("fake_extract_candidate.json").read_bytes()
if candidate.startswith(b"FAIL"):
    print("simulated extractor failure", file=sys.stderr)
    raise SystemExit(3)
args.out.write_bytes(candidate)
'''


def _live_fixture() -> dict[str, object]:
    return {
        HERO_REL: {
            "heroes": [
                {"code": "ALPHA", "name": "Alpha", "atk": 10, "stances": [{"id": 1, "value": 5}]},
            ]
        },
        EQUIP_REL: {
            "rows": [
                {"item_index": 401, "name": "Light Sword", "main_stat": {"label": "ATK", "value": 5}},
            ]
        },
        MONSTER_REL: {
            "counts": {"native_monster_rows": 1},
            "profiles": {"1": {"name_en": "Wolf", "stats": {"max_hp": 100, "atk": 5}}},
        },
        ROSTER_REL: {
            "validation": {
                "cMonsterSpawnTable": {"count": 10},
                "spawn_list": {"rows": 2},
                "join": {"expanded_monster_spawnpoint_links": 10},
            },
            "maps": [
                {
                    "map_index": 1,
                    "world_key_native": "WORLD_A",
                    "wiki_map_name": "Alpha Field",
                    "spawn_point_rows_native": 10,
                    "monsters": [
                        {"monster_id": 1, "monster_name": "Wolf", "spawn_point_count": 10},
                    ],
                }
            ],
        },
        NOTES_REL: "unchanged extra notes\n",
        FARM_REL: {
            "schema": "k87.farm_finder.v1",
            "generated_at": "2026-01-01T00:00:00+00:00",
            "rows": [{"id": 1, "name": "Wolf"}],
            "validation": {"all_checks_pass": True, "checks": []},
        },
    }


def _fixture_manifest() -> Manifest:
    return Manifest(
        version="test-1",
        patchtable_path="PatchTable_latest.bin",
        reference_sha256="0" * 64,
        reference_bytes=1,
        expected_magic_hex=None,
        default_client="",
        extract_script="extract_patch_table.py",
        rollback_dir="updater/rollbacks",
        domains=(
            Domain("heroes", "Heroes", "Hero data"),
            Domain("items", "Items", "Item data"),
            Domain("monsters", "Monsters", "Monster data"),
            Domain("maps_spawns", "Maps & spawns", "Map data"),
        ),
        steps=(
            Step(
                "heroes", "heroes", "fake_builder.py",
                ("--input", "{stage}/PatchTable_latest.bin", "--root", "{root}", "--out-root", "{stage}"),
                (HERO_REL,),
            ),
            Step(
                "items", "items", "fake_builder.py",
                ("--input", "{stage}/PatchTable_latest.bin", "--root", "{root}", "--out-root", "{stage}"),
                (EQUIP_REL, NOTES_REL),
            ),
            Step(
                "monsters", "monsters", "fake_builder.py",
                ("--input", "{stage}/PatchTable_latest.bin", "--root", "{root}", "--out-root", "{stage}"),
                (MONSTER_REL,),
            ),
            Step(
                "maps", "maps_spawns", "fake_builder.py",
                ("--input", "{stage}/PatchTable_latest.bin", "--root", "{root}", "--out-root", "{stage}"),
                (ROSTER_REL, FARM_REL),
            ),
        ),
    )


def _write_json(path: Path, obj: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def _change_spec() -> dict:
    return {
        "heroes": [
            {"code": "ALPHA", "name": "Alpha", "atk": 12, "stances": [{"id": 1, "value": 5}]},
            {"code": "BETA", "name": "Beta", "atk": 20, "stances": []},
        ],
        "equipment_rows": [
            {"item_index": 401, "name": "Light Sword", "main_stat": {"label": "ATK", "value": 7}},
            {"item_index": 402, "name": "New Bow", "main_stat": {"label": "ATK", "value": 9}},
        ],
        "profiles": {
            "1": {"name_en": "Wolf", "stats": {"max_hp": 150, "atk": 5}},
            "2": {"name_en": "Bear", "stats": {"max_hp": 200}},
        },
        "maps": [
            {
                "map_index": 1, "world_key_native": "WORLD_A", "wiki_map_name": "Alpha Field",
                "spawn_point_rows_native": 12,
                "monsters": [
                    {"monster_id": 1, "monster_name": "Wolf", "spawn_point_count": 12},
                    {"monster_id": 2, "monster_name": "Bear", "spawn_point_count": 3},
                ],
            },
            {
                "map_index": 2, "world_key_native": "WORLD_NEW", "wiki_map_name": "New Land",
                "spawn_point_rows_native": 4,
                "monsters": [{"monster_id": 2, "monster_name": "Bear", "spawn_point_count": 4}],
            },
        ],
        "spawn_points": 19,
        "spawn_rows": 3,
    }


class UpdaterFixture(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "project"
        self.state = Path(self.tmp.name) / "state"
        self.root.mkdir(parents=True, exist_ok=True)
        (self.root / "fake_builder.py").write_text(FAKE_BUILDER, encoding="utf-8")
        for rel, value in _live_fixture().items():
            target = self.root / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(value, str):
                target.write_text(value, encoding="utf-8")
            else:
                _write_json(target, value)
        self.manifest = _fixture_manifest()
        self.updater = Updater(
            root=self.root,
            manifest=self.manifest,
            state_dir=self.state,
            rollback_dir=self.root / "updater" / "rollbacks",
        )
        self.source = Path(self.tmp.name) / "candidate_patch.json"

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _write_source(self, spec: dict) -> Path:
        self.source.write_text(json.dumps(spec), encoding="utf-8")
        return self.source

    def _live_bytes(self) -> dict[str, bytes]:
        return {
            rel: (self.root / rel).read_bytes()
            for rel in (HERO_REL, EQUIP_REL, MONSTER_REL, ROSTER_REL, NOTES_REL, FARM_REL)
        }

    def _enable_default_source(
        self, expected_magic_hex: str | None = None, tlv_first_key: str = ""
    ) -> None:
        client = Path(self.tmp.name) / "client"
        client.mkdir(parents=True, exist_ok=True)
        self.default_client_dir = client
        (self.root / "fake_extract.py").write_text(FAKE_EXTRACTOR, encoding="utf-8")
        manifest = replace(
            self.manifest,
            default_client=str(client),
            extract_script="fake_extract.py",
            expected_magic_hex=expected_magic_hex,
            tlv_first_key=tlv_first_key,
        )
        self.updater = Updater(
            root=self.root,
            manifest=manifest,
            state_dir=self.state,
            rollback_dir=self.root / "updater" / "rollbacks",
        )

    def test_default_source_overwrites_root_patchfile_and_scans_it(self) -> None:
        self._enable_default_source()
        root_bin = self.root / "PatchTable_latest.bin"
        old_root = b'{"old": true}\n'
        root_bin.write_bytes(old_root)
        candidate = json.dumps(_change_spec()).encode("utf-8")
        (self.root / "fake_extract_candidate.json").write_bytes(candidate)

        report = self.updater.check()  # no source = default game client refresh
        self.assertEqual(report["status"], "update_available", report.get("errors"))
        self.assertEqual(root_bin.read_bytes(), candidate)
        self.assertTrue(report["source"]["root_patchfile_overwritten"])
        info = report["source"]["root_patchfile"]
        self.assertTrue(info["overwritten"])
        self.assertTrue(info["changed"])
        self.assertEqual(info["previous_sha256"], hashlib.sha256(old_root).hexdigest())
        self.assertEqual(info["sha256"], report["source"]["sha256"])
        self.assertTrue(info["backup_path"].startswith("updater/patchfile_backups/"))
        self.assertEqual((self.root / info["backup_path"]).read_bytes(), old_root)
        self.assertIn("restore-patchfile", info["restore_command"])

        # CLI report shows the overwrite and backup.
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            _print_check(report)
        printed = out.getvalue()
        self.assertIn("project patchfile: PatchTable_latest.bin overwritten (updated)", printed)
        self.assertIn("old patchfile backup:", printed)

        # Explicit file source stays read-only and must not touch the root patchfile.
        root_bin.write_bytes(old_root)
        explicit = Path(self.tmp.name) / "explicit_patch.json"
        explicit.write_bytes(candidate)
        second = self.updater.check(patchtable=explicit)
        self.assertEqual(second["status"], "update_available", second.get("errors"))
        self.assertEqual(root_bin.read_bytes(), old_root)
        self.assertFalse(second["source"]["root_patchfile_overwritten"])
        self.assertNotIn("root_patchfile", second["source"])

        # Default refresh with identical bytes still overwrites but reports no change.
        (self.root / "fake_extract_candidate.json").write_bytes(old_root)
        third = self.updater.check()
        self.assertEqual(third["status"], "up_to_date", third.get("errors"))
        self.assertTrue(third["source"]["root_patchfile_overwritten"])
        self.assertFalse(third["source"]["root_patchfile"]["changed"])
        self.assertIsNone(third["source"]["root_patchfile"]["backup_path"])

    def test_default_source_failure_keeps_old_root_patchfile(self) -> None:
        self._enable_default_source()
        root_bin = self.root / "PatchTable_latest.bin"
        old_root = b'{"old": true}\n'
        root_bin.write_bytes(old_root)
        (self.root / "fake_extract_candidate.json").write_bytes(b"FAIL")
        with self.assertRaises(UpdaterError):
            self.updater.check()
        self.assertEqual(root_bin.read_bytes(), old_root)
        self.assertEqual(list(root_bin.parent.glob(f".{root_bin.name}.updater-*.tmp")), [])

    def test_default_wrong_magic_keeps_old_root_patchfile(self) -> None:
        self._enable_default_source(expected_magic_hex="d3010000")
        root_bin = self.root / "PatchTable_latest.bin"
        old_root = b"OLD PATCHFILE"
        root_bin.write_bytes(old_root)
        (self.root / "fake_extract_candidate.json").write_bytes(b"BADMAGIC")
        with self.assertRaises(UpdaterError):
            self.updater.check()
        self.assertEqual(root_bin.read_bytes(), old_root)
        backup_dir = self.root / "updater" / "patchfile_backups"
        self.assertFalse(backup_dir.exists() and any(backup_dir.iterdir()))

    def test_default_invalid_tlv_header_keeps_old_root_patchfile(self) -> None:
        self._enable_default_source(tlv_first_key="PLAY_CHARACTER_SIGHT_RANGE")
        root_bin = self.root / "PatchTable_latest.bin"
        old_root = b"OLD PATCHFILE"
        root_bin.write_bytes(old_root)
        # An old bad slice starts with count d3 01 00 00 followed by zero bytes.
        (self.root / "fake_extract_candidate.json").write_bytes(
            b"\xd3\x01\x00\x00" + b"\x00" * 64
        )
        with self.assertRaises(UpdaterError) as ctx:
            self.updater.check()
        self.assertIn("PatchTable TLV", str(ctx.exception))
        self.assertEqual(root_bin.read_bytes(), old_root)
        backup_dir = self.root / "updater" / "patchfile_backups"
        self.assertFalse(backup_dir.exists() and any(backup_dir.iterdir()))

    def test_tlv_header_validator_accepts_entry_count_changes(self) -> None:
        key = b"PLAY_CHARACTER_SIGHT_RANGE"
        for count in (467, 468, 500):
            header = count.to_bytes(4, "little") + bytes([len(key)]) + key
            payload = header + b"\x06SINGLE" + b"\x00" * (1_000_000 - len(header) - 7)
            self.assertTrue(_valid_tlv_payload(payload, key.decode()))
            # Header-only, truncated and garbage-value payloads must fail.
            self.assertFalse(_valid_tlv_payload(header, key.decode()))
            self.assertFalse(_valid_tlv_payload(header + b"\x06SINGLE" + b"\x00" * 1000, key.decode()))
            self.assertFalse(_valid_tlv_payload(header + b"\x00" * (1_000_000 - len(header)), key.decode()))
            self.assertFalse(_valid_tlv_payload(header + b"\x06" + b"\x00" * (1_000_000 - len(header) - 1), key.decode()))
        old_bad_slice = b"\xd3\x01\x00\x00" + b"\x00" * 64
        self.assertFalse(_valid_tlv_payload(old_bad_slice, key.decode()))

    def test_default_pipeline_failure_backs_up_and_restore_patchfile(self) -> None:
        self._enable_default_source()
        root_bin = self.root / "PatchTable_latest.bin"
        old_root = b'{"old": true}\n'
        root_bin.write_bytes(old_root)
        candidate = json.dumps({"fail": True}).encode("utf-8")
        (self.root / "fake_extract_candidate.json").write_bytes(candidate)

        report = self.updater.check()
        self.assertEqual(report["status"], "blocked")
        self.assertEqual(root_bin.read_bytes(), candidate)
        info = report["source"]["root_patchfile"]
        self.assertTrue(info["backup_path"].startswith("updater/patchfile_backups/"))
        backup = self.root / info["backup_path"]
        self.assertEqual(backup.read_bytes(), old_root)
        self.assertIn("restore-patchfile", info["restore_command"])

        restored = self.updater.restore_patchfile(info["backup_path"])
        self.assertTrue(restored["restored"])
        self.assertEqual(root_bin.read_bytes(), old_root)
        with self.assertRaises(UpdaterError):
            self.updater.restore_patchfile("../outside.bin")

    def test_explicit_client_bundle_and_source_leave_root_patchfile_unchanged(self) -> None:
        self._enable_default_source()
        root_bin = self.root / "PatchTable_latest.bin"
        old_root = b'{"old": true}\n'
        candidate = json.dumps(_change_spec()).encode("utf-8")
        (self.root / "fake_extract_candidate.json").write_bytes(candidate)
        bundle_file = Path(self.tmp.name) / "game" / "__data"
        bundle_file.parent.mkdir(parents=True, exist_ok=True)
        bundle_file.write_bytes(b"bundle placeholder")

        cases = (
            {"client": str(self.default_client_dir)},
            {"bundle": str(bundle_file)},
            {"source_path": str(self.default_client_dir)},
            {"source_path": str(bundle_file)},
        )
        for kwargs in cases:
            root_bin.write_bytes(old_root)
            report = self.updater.check(**kwargs)
            self.assertEqual(report["status"], "update_available", report.get("errors"))
            self.assertEqual(root_bin.read_bytes(), old_root, kwargs)
            self.assertFalse(report["source"]["root_patchfile_overwritten"], kwargs)
            self.assertNotIn("root_patchfile", report["source"], kwargs)

    def test_no_change_is_up_to_date_and_apply_is_noop(self) -> None:
        self._write_source({})
        report = self.updater.check(patchtable=self.source)
        self.assertEqual(report["status"], "up_to_date", report.get("errors"))
        self.assertEqual(report["changed_file_count"], 0)
        self.assertEqual(report["file_changes"], [])
        self.assertEqual(report["source"]["sha256"], hashlib.sha256(self.source.read_bytes()).hexdigest())
        before = self._live_bytes()
        applied = self.updater.apply(report["plan_id"])
        self.assertFalse(applied["applied"])
        self.assertEqual(applied["status"], "up_to_date")
        self.assertEqual(self._live_bytes(), before)
        self.assertEqual(self.updater.list_rollbacks(), [])

    def test_check_reports_all_domains_and_apply_changes_only_different_files(self) -> None:
        self._write_source(_change_spec())
        before = self._live_bytes()
        notes_mtime = (self.root / NOTES_REL).stat().st_mtime_ns
        farm_mtime = (self.root / FARM_REL).stat().st_mtime_ns

        report = self.updater.check(patchtable=self.source)
        self.assertEqual(report["status"], "update_available", report.get("errors"))
        changed_paths = sorted(c["path"] for c in report["file_changes"])
        self.assertEqual(changed_paths, sorted([HERO_REL, EQUIP_REL, MONSTER_REL, ROSTER_REL]))
        # A timestamp-only change in the derived K87 file must not be applied.
        self.assertNotIn(FARM_REL, changed_paths)
        self.assertEqual(self._live_bytes(), before, "check must never modify live files")

        heroes = report["domains"]["heroes"]
        self.assertTrue(heroes["changed"])
        self.assertEqual(heroes["summary"]["heroes_added"], 1)
        self.assertEqual(heroes["summary"]["heroes_changed"], 1)
        self.assertTrue(heroes["summary"]["values_changed"])
        self.assertEqual(heroes["headline"], "New heroes: 1; Heroes with changed values: 1")
        changed_hero = heroes["details"]["k78_heroes"]["changed"][0]
        self.assertEqual(changed_hero["id"], "ALPHA")
        atk_change = next(f for f in changed_hero["fields"] if f["path"] == "atk")
        self.assertEqual((atk_change["old"], atk_change["new"]), (10, 12))

        items = report["domains"]["items"]
        self.assertEqual(items["summary"]["equipment_rows_added"], 1)
        self.assertEqual(items["summary"]["equipment_rows_changed"], 1)
        self.assertEqual(items["summary"]["new_item_ids"], ["402"])
        self.assertIn("402", items["details"]["k82_equipment_rows"]["added"])

        monsters = report["domains"]["monsters"]
        self.assertEqual(monsters["summary"]["monsters_added"], 1)
        self.assertEqual(monsters["summary"]["monsters_changed"], 1)
        self.assertIn("2", monsters["details"]["k83_monsters"]["added"])

        maps = report["domains"]["maps_spawns"]
        self.assertEqual(maps["summary"]["new_native_maps"], 1)
        self.assertEqual(maps["summary"]["map_monsters_added"], 2)
        self.assertEqual(maps["summary"]["map_spawn_points_delta"], 9)
        self.assertEqual(maps["summary"]["spawn_list_rows_delta"], 1)
        self.assertEqual(maps["details"]["k77_maps"]["added"][0]["world_key"], "WORLD_NEW")
        self.assertEqual(maps["details"]["k77_maps"]["added"][0]["monster_count"], 1)

        # Unchanged files keep their exact bytes and mtimes.
        self.assertEqual((self.root / NOTES_REL).stat().st_mtime_ns, notes_mtime)
        self.assertEqual((self.root / FARM_REL).stat().st_mtime_ns, farm_mtime)

        applied = self.updater.apply(report["plan_id"])
        self.assertTrue(applied["applied"])
        self.assertEqual(applied["file_count"], 4)
        self.assertEqual(sorted(applied["changed_files"]), changed_paths)
        self.assertEqual(self.updater.list_rollbacks()[0]["file_count"], 4)

        # Only the four declared differences changed in live files.
        self.assertEqual(
            json.loads((self.root / HERO_REL).read_text(encoding="utf-8"))["heroes"][1]["code"],
            "BETA",
        )
        self.assertEqual(
            json.loads((self.root / MONSTER_REL).read_text(encoding="utf-8"))["profiles"]["1"]["stats"]["max_hp"],
            150,
        )
        self.assertEqual((self.root / NOTES_REL).read_bytes(), before[NOTES_REL])
        self.assertEqual((self.root / NOTES_REL).stat().st_mtime_ns, notes_mtime)
        self.assertEqual((self.root / FARM_REL).read_bytes(), before[FARM_REL])
        self.assertEqual((self.root / FARM_REL).stat().st_mtime_ns, farm_mtime)

        restored = self.updater.restore(applied["rollback_id"])
        self.assertTrue(restored["restored"])
        self.assertEqual(sorted(restored["restored_files"]), changed_paths)
        self.assertEqual(self._live_bytes(), before)
        self.assertIsNotNone(self.updater.list_rollbacks()[0]["restored_at"])

    def test_structural_validation_failure_blocks_apply_but_snapshot_drift_warns(self) -> None:
        spec = _change_spec()
        spec["hero_validation"] = {
            "all_checks_pass": False,
            "checks": [{"name": "hero_rows_unique", "pass": False}],
        }
        self._write_source(spec)
        before = self._live_bytes()
        blocked = self.updater.check(patchtable=self.source)
        self.assertEqual(blocked["status"], "blocked", blocked.get("errors"))
        self.assertEqual(blocked["validation_blockers"][0]["failed_checks"], ["hero_rows_unique"])
        with self.assertRaises(UpdaterError):
            self.updater.apply(blocked["plan_id"])
        self.assertEqual(self._live_bytes(), before)

        spec["hero_validation"] = {
            "all_checks_pass": False,
            "checks": [{"name": "source_sha256_matches_reference", "pass": False}],
        }
        self._write_source(spec)
        allowed = self.updater.check(patchtable=self.source)
        self.assertEqual(allowed["status"], "update_available", allowed.get("errors"))
        self.assertEqual(allowed["validation_blockers"], [])
        self.assertTrue(allowed["validation_warnings"])
        applied = self.updater.apply(allowed["plan_id"])
        self.assertTrue(applied["applied"])
        self.assertTrue(self.updater.restore(applied["rollback_id"])["restored"])

        # An explicit marker overrides the legacy name heuristics in both directions.
        spec["hero_validation"] = {
            "all_checks_pass": False,
            "checks": [{"name": "field_bosses_18", "pass": False, "drift_tolerated": False}],
        }
        self._write_source(spec)
        explicit_block = self.updater.check(patchtable=self.source)
        self.assertEqual(explicit_block["status"], "blocked", explicit_block.get("errors"))
        self.assertEqual(
            explicit_block["validation_blockers"][0]["failed_checks"], ["field_bosses_18"]
        )
        spec["hero_validation"] = {
            "all_checks_pass": False,
            "checks": [
                {"name": "all costume WebP images exist", "pass": False, "drift_tolerated": True}
            ],
        }
        self._write_source(spec)
        explicit_warn = self.updater.check(patchtable=self.source)
        self.assertEqual(explicit_warn["status"], "update_available", explicit_warn.get("errors"))
        self.assertEqual(explicit_warn["validation_blockers"], [])
        self.assertEqual(
            explicit_warn["validation_warnings"][0]["failed_checks"],
            ["all costume WebP images exist"],
        )

    def test_validation_findings_deduplicate_embedded_and_standalone_checks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp)
            validation = {
                "all_checks_pass": False,
                "checks": [{
                    "name": "all costume WebP images exist",
                    "pass": False,
                    "drift_tolerated": True,
                }],
            }
            _write_json(stage / "data" / "k91_validation.json", validation)
            _write_json(stage / "data" / "k91_hero_costumes.json", {"validation": validation})
            warnings, blockers = self.updater._validation_findings(
                stage,
                [
                    {"path": "data/k91_hero_costumes.json"},
                    {"path": "data/k91_validation.json"},
                ],
            )
        self.assertEqual(blockers, [])
        self.assertEqual(len(warnings), 1)
        self.assertEqual(warnings[0]["file"], "data/k91_validation.json")
        self.assertEqual(warnings[0]["failed_checks"], ["all costume WebP images exist"])

    def test_pipeline_failure_blocks_update_and_leaves_live_files_alone(self) -> None:
        self._write_source({"fail": True})
        before = self._live_bytes()
        report = self.updater.check(patchtable=self.source)
        self.assertEqual(report["status"], "blocked")
        self.assertTrue(report["errors"])
        self.assertIn("simulated pipeline failure", report["errors"][0])
        self.assertEqual(report["file_changes"], [])
        self.assertEqual(self._live_bytes(), before)
        with self.assertRaises(UpdaterError):
            self.updater.apply(report["plan_id"])
        self.assertEqual(self.updater.list_rollbacks(), [])
        self.assertEqual(self._live_bytes(), before)

    def test_apply_refuses_when_live_file_changed_after_check(self) -> None:
        self._write_source(_change_spec())
        report = self.updater.check(patchtable=self.source)
        self.assertEqual(report["status"], "update_available")
        edited = (self.root / HERO_REL).read_text(encoding="utf-8") + "\n"
        (self.root / HERO_REL).write_text(edited, encoding="utf-8")
        with self.assertRaises(UpdaterError) as ctx:
            self.updater.apply(report["plan_id"])
        self.assertIn("Run check again", str(ctx.exception))
        self.assertEqual((self.root / HERO_REL).read_text(encoding="utf-8"), edited)
        self.assertEqual(self.updater.list_rollbacks(), [])
        # Other files were not partially written.
        self.assertEqual(
            json.loads((self.root / MONSTER_REL).read_text(encoding="utf-8"))["profiles"]["1"]["stats"]["max_hp"],
            100,
        )

    def test_new_file_apply_and_restore_removes_it(self) -> None:
        builder = self.root / "new_builder.py"
        builder.write_text(
            "import argparse, pathlib\n"
            "p=argparse.ArgumentParser(); p.add_argument('--out', type=pathlib.Path); a=p.parse_args()\n"
            "path=a.out/'created'/'new.json'; path.parent.mkdir(parents=True, exist_ok=True)\n"
            "path.write_text('{\"new\": true}\\n', encoding='utf-8')\n",
            encoding="utf-8",
        )
        manifest = Manifest(
            version="test-new",
            patchtable_path="PatchTable_latest.bin",
            reference_sha256="0" * 64,
            reference_bytes=1,
            expected_magic_hex=None,
            default_client="",
            extract_script="extract_patch_table.py",
            rollback_dir="updater/rollbacks",
            domains=(Domain("items", "Items", "Item data"),),
            steps=(
                Step(
                    "create", "items", "new_builder.py",
                    ("--out", "{stage}"), ("created/new.json",),
                ),
            ),
        )
        updater = Updater(
            root=self.root, manifest=manifest, state_dir=self.state,
            rollback_dir=self.root / "updater" / "rollbacks",
        )
        self._write_source({})
        report = updater.check(patchtable=self.source)
        self.assertEqual(report["status"], "update_available")
        self.assertEqual(report["file_changes"][0]["change"], "added")
        self.assertFalse((self.root / "created" / "new.json").exists())
        applied = updater.apply(report["plan_id"])
        self.assertTrue((self.root / "created" / "new.json").is_file())
        restored = updater.restore(applied["rollback_id"])
        self.assertEqual(restored["removed_files"], ["created/new.json"])
        self.assertFalse((self.root / "created" / "new.json").exists())

    def test_web_app_api_check_apply_rollback_flow(self) -> None:
        app = create_app(updater=self.updater)
        client = TestClient(app)
        home = client.get("/")
        self.assertEqual(home.status_code, 200)
        self.assertIn("Content Updater", home.text)
        self.assertEqual(client.get("/static/updater.js").status_code, 200)

        status = client.get("/api/status")
        self.assertEqual(status.status_code, 200)
        self.assertEqual(status.json()["manifest"]["managed_outputs"], 6)

        bad = client.post("/api/check", json={"patchtable": str(Path(self.tmp.name) / "missing.bin")})
        self.assertEqual(bad.status_code, 400)

        self._write_source(_change_spec())
        before = self._live_bytes()
        checked = client.post("/api/check", json={"patchtable": str(self.source)})
        self.assertEqual(checked.status_code, 200, checked.text)
        report = checked.json()
        self.assertEqual(report["status"], "update_available")

        applied = client.post("/api/apply", json={"plan_id": report["plan_id"]})
        self.assertEqual(applied.status_code, 200, applied.text)
        result = applied.json()
        self.assertTrue(result["applied"])
        run_id = result["rollback_id"]

        rollbacks = client.get("/api/rollbacks").json()["rollbacks"]
        self.assertEqual(rollbacks[0]["run_id"], run_id)

        restored = client.post("/api/rollback", json={"run_id": run_id})
        self.assertEqual(restored.status_code, 200, restored.text)
        self.assertTrue(restored.json()["restored"])
        self.assertEqual(self._live_bytes(), before)

        missing = client.post("/api/rollback", json={"run_id": "does-not-exist"})
        self.assertEqual(missing.status_code, 400)

    def test_semantic_comparator_ignores_volatile_dates(self) -> None:
        old = {"generated_at": "2026-01-01T00:00:00Z", "as_of": "2026-12-28", "active_as_of": "2026-12-28", "rows": [{"id": 1}]}
        new = {"generated_at": "2026-12-25T12:00:00Z", "as_of": "2026-12-29", "active_as_of": "2026-12-29", "rows": [{"id": 1}]}
        self.assertEqual(normalize_json(old), normalize_json(new))


class ProductionManifestTests(unittest.TestCase):
    def test_manifest_paths_steps_and_domains(self) -> None:
        manifest = production_manifest()
        self.assertEqual(
            {d.id for d in manifest.domains},
            {"heroes", "items", "monsters", "maps_spawns"},
        )
        outputs = manifest.outputs()
        self.assertEqual(len(manifest.steps), 32)
        self.assertEqual(len(outputs), 81)
        self.assertEqual(manifest.version, "1.2.0")
        step_ids = [s.id for s in manifest.steps]
        self.assertEqual(len(step_ids), len(set(step_ids)))
        for step in manifest.steps:
            self.assertTrue((ROOT / step.script).is_file(), f"missing script: {step.script}")
            for rel in step.outputs:
                self.assertTrue((ROOT / rel).is_file(), f"declared output missing on disk: {rel}")
        # Dependency order checks.
        index = {s.id: i for i, s in enumerate(manifest.steps)}
        self.assertLess(index["k78_heroes"], index["k84_hero_details"])
        self.assertLess(index["k81_sets"], index["k82_base_stats"])
        self.assertLess(index["k82_base_stats"], index["k83_monsters"])
        self.assertLess(index["k82_base_stats"], index["k85_enhancement"])
        self.assertLess(index["k83_monsters"], index["k89_crafted_items"])
        self.assertLess(index["k77_maps_spawns"], index["map_spawn_regions"])
        self.assertLess(index["map_spawn_regions"], index["k87_farm_finder"])
        self.assertLess(index["map_spawn_regions"], index["k88_field_bosses"])
        self.assertLess(index["k78_heroes"], index["k91_hero_costumes"])
        self.assertLess(index["k91_hero_costumes"], index["k91_hero_costumes_web"])
        self.assertLess(index["k78_heroes"], index["k90_reference"])
        self.assertLess(index["k90_reference"], index["k90_reference_web"])
        for step_id in (
            "map_locations", "weekly_dungeons", "rion_dungeon_audit",
            "map_pvp_tags", "k78_exp_table_web", "collection_data",
        ):
            self.assertIn(step_id, index)
        for step_id in ("k78_hero_web", "k78_exp_table_web", "collection_data"):
            step = next(s for s in manifest.steps if s.id == step_id)
            self.assertIn("--allow-content-drift", step.args, step_id)

        # The applied root patchfile can move ahead of the recorded reference
        # build, so validate its TLV payload independently of the reference SHA.
        self.assertRegex(manifest.reference_sha256, r"^[0-9a-f]{64}$")
        self.assertGreater(manifest.reference_bytes, 1_000_000)
        self.assertIsNone(manifest.expected_magic_hex)
        self.assertTrue((ROOT / manifest.extract_script).is_file())
        patchtable_path = ROOT / manifest.patchtable_path
        if patchtable_path.is_file():
            patchtable = patchtable_path.read_bytes()
            self.assertTrue(_valid_tlv_payload(patchtable, manifest.tlv_first_key))
            first_key = manifest.tlv_first_key.encode("ascii")
            self.assertGreaterEqual(int.from_bytes(patchtable[:4], "little"), 1)
            self.assertEqual(patchtable[4], len(first_key))
            self.assertEqual(patchtable[5:5 + len(first_key)], first_key)

    def test_production_analyzer_is_quiet_when_live_equals_live(self) -> None:
        # No changed paths means no semantic work and no false differences.
        self.assertEqual(analyze(ROOT, ROOT, []), {})

    def test_k90_reference_diff_reports_removals_and_immunity_changes(self) -> None:
        rel = "data/research/k90_status_reference_pipeline/outputs/k90_reference.json"
        old_doc = {
            "status_effects": [
                {"hud_key": "A", "template": "X +{0}"},
                {"hud_key": "B", "template": "Y +{0}"},
            ],
            "family_traits": [{"index": 101, "name": "A"}, {"index": 102, "name": "B"}],
            "damage_types": [{"key": "fire", "attack_flat": "Fire +{0}"}],
            "cc_immunity": [{"enum": "STUN", "bit": 4}],
        }
        new_doc = {
            "status_effects": [{"hud_key": "A", "template": "X +{0}"}],
            "family_traits": [{"index": 101, "name": "A"}],
            "damage_types": [{"key": "fire", "attack_flat": "Fire +2{0}"}],
            "cc_immunity": [{"enum": "STUN", "bit": 8}],
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "root"
            stage = Path(tmp) / "stage"
            for base, doc in ((root, old_doc), (stage, new_doc)):
                target = base / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                _write_json(target, doc)
            result = analyze(root, stage, [rel])
        self.assertIn("heroes", result)
        summary = result["heroes"]["summary"]
        self.assertEqual(summary["reference_status_removed"], 1)
        self.assertEqual(summary["reference_traits_removed"], 1)
        self.assertEqual(summary["reference_damage_changed"], 1)
        self.assertEqual(summary["reference_cc_changed"], 1)
        self.assertTrue(summary["values_changed"])
        details = result["heroes"]["details"]["k90_reference"]
        self.assertEqual(details["status_effects"]["removed"], ["B"])
        self.assertEqual(details["family_traits"]["removed"], ["102"])
        self.assertEqual(details["damage_types"]["changed"][0]["id"], "fire")
        self.assertEqual(details["cc_immunity"]["changed"][0]["id"], "STUN")
        headline = result["heroes"]["headline"]
        self.assertIn("Reference status effects removed: 1", headline)
        self.assertIn("Reference traits removed: 1", headline)
        self.assertIn("Reference damage types changed: 1", headline)
        self.assertIn("Reference immunity bits changed: 1", headline)

    def test_legacy_drift_check_name_heuristics(self) -> None:
        for name in (
            "source_sha256_matches_reference",
            "field_bosses_18",
            "exclusive_select_rows_41",
        ):
            self.assertTrue(_is_drift_tolerated_check(name), name)
        self.assertFalse(_is_drift_tolerated_check("hero_rows_unique"))
        self.assertFalse(_is_drift_tolerated_check("all purchaseable costumes have a shop cost"))
        self.assertFalse(_is_drift_tolerated_check("all costume WebP images exist"))

    def test_k91_costume_diff_reports_hero_changes_and_currencies(self) -> None:
        rel = "data/research/k91_hero_costumes_pipeline/web/k91_hero_costumes_web.json"
        old_doc = {
            "currencies": {
                "4022310001": {"item_id": 4022310001, "name": "Normal Costume Ticket"},
            },
            "heroes": {
                "CLAIR2": {
                    "costumes": [
                        # Older K91 rows have no `kind`; they must compare equal to outfit rows.
                        {"index": 1001000, "name": "Basic", "default": True, "cost": None},
                    ]
                }
            },
        }
        new_doc = {
            "currencies": {
                "4022310001": {"item_id": 4022310001, "name": "Normal Ticket"},
            },
            "heroes": {
                "CLAIR2": {
                    "costumes": [
                        {"index": 1001000, "name": "Basic", "kind": "outfit", "default": True, "cost": None},
                        {
                            "index": 1069001, "name": "Sunset Rouge", "kind": "weapon", "default": False,
                            "cost": {"amount": 9, "currency_item_id": 4022310001},
                        },
                    ]
                }
            },
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "root"
            stage = Path(tmp) / "stage"
            for base, doc in ((root, old_doc), (stage, new_doc)):
                _write_json(base / rel, doc)
            result = analyze(root, stage, [rel])
        self.assertIn("heroes", result)
        self.assertNotIn("maps_spawns", result)
        heroes = result["heroes"]
        self.assertEqual(heroes["summary"]["hero_costumes_added"], 1)
        self.assertEqual(heroes["summary"]["hero_costumes_changed"], 0)
        self.assertEqual(heroes["summary"]["hero_costume_currencies_changed"], 1)
        self.assertTrue(heroes["summary"]["values_changed"])
        self.assertEqual(heroes["details"]["k91_hero_costumes"]["added"], ["CLAIR2:1069001"])
        self.assertEqual(heroes["details"]["k91_hero_costume_currencies"]["changed_count"], 1)
        self.assertIn("Hero costumes added: 1", heroes["headline"])
        self.assertIn("Hero costume currencies changed: 1", heroes["headline"])

    def test_k85_exclusive_and_price_diffs(self) -> None:
        rel = "data/research/k85_enhancement_pipeline/outputs/k85_enhancement.json"
        old_doc = {
            "ladders": {}, "upgrades": [], "rules": {"success": "A"},
            "price_tables": {"1001": {"price_index": 1001, "exclusive_reoption_price": 1000000}},
            "pro_rates": {"111001": {"pro_index": 111001, "steps": [{"step": 1, "success_units": 500000}]}},
            "exclusive_options": [{"option_index": 101, "label": "A"}],
            "exclusive_selects": {"1": {"select_index": 1, "groups": []}},
            "exclusive_gear": {"401": {"item_id": 401, "price_index": 1001}},
        }
        new_doc = {
            "ladders": {}, "upgrades": [], "rules": {"success": "B"},
            "price_tables": {"1001": {"price_index": 1001, "exclusive_reoption_price": 2000000}},
            "pro_rates": {"111001": {"pro_index": 111001, "steps": [{"step": 1, "success_units": 1000000}]}},
            "exclusive_options": [
                {"option_index": 101, "label": "A"},
                {"option_index": 102, "label": "B"},
            ],
            "exclusive_selects": {"1": {"select_index": 1, "groups": [{"group": 1}]}},
            "exclusive_gear": {"401": {"item_id": 401, "price_index": 1002}},
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "root"
            stage = Path(tmp) / "stage"
            for base, doc in ((root, old_doc), (stage, new_doc)):
                _write_json(base / rel, doc)
            result = analyze(root, stage, [rel])
        self.assertIn("items", result)
        items = result["items"]
        summary = items["summary"]
        self.assertEqual(summary["enhancement_price_tables_changed"], 1)
        self.assertEqual(summary["enhancement_pro_rates_changed"], 1)
        self.assertEqual(summary["exclusive_options_added"], 1)
        self.assertEqual(summary["exclusive_selects_changed"], 1)
        self.assertEqual(summary["exclusive_gear_changed"], 1)
        self.assertTrue(summary["enhancement_rules_changed"])
        details = items["details"]
        self.assertEqual(details["k85_exclusive_options"]["added"], ["102"])
        self.assertIn("success", details["k85_rules"]["changed_keys"])
        self.assertIn("New exclusive options: 1", items["headline"])

    def test_weekly_drop_and_spawn_audit_diffs(self) -> None:
        weekly_rel = "data/weekly_dungeons.json"
        audit_rel = "data/map_monster_spawn_audit.json"
        old_weekly = {
            "days": [],
            "summary": {"drop_unique_items_total": 368},
            "drop_items": {
                "101": {"name_en": "Vis"},
                "4070710001": {"name_en": "Cockatrice", "category": "Monster Piece"},
            },
        }
        new_weekly = {
            "days": [],
            "summary": {"drop_unique_items_total": 9},
            "drop_items": {"101": {"name_en": "Vis"}},
        }
        old_audit = {
            "summary": {"spawn_point_references": 100},
            "maps": {"WORLD_A": {"monster_count": 1}},
        }
        new_audit = {
            "summary": {"spawn_point_references": 120},
            "maps": {"WORLD_A": {"monster_count": 2}},
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "root"
            stage = Path(tmp) / "stage"
            for base, docs in (
                (root, {weekly_rel: old_weekly, audit_rel: old_audit}),
                (stage, {weekly_rel: new_weekly, audit_rel: new_audit}),
            ):
                for rel, doc in docs.items():
                    _write_json(base / rel, doc)
            result = analyze(root, stage, [weekly_rel, audit_rel])
        self.assertIn("maps_spawns", result)
        maps = result["maps_spawns"]
        self.assertEqual(maps["details"]["weekly_dungeon_drop_items"]["removed"], ["4070710001"])
        self.assertEqual(maps["summary"]["weekly_drop_items_removed"], 1)
        self.assertEqual(maps["details"]["map_spawn_audit"]["maps"]["changed_count"], 1)
        self.assertEqual(maps["details"]["map_spawn_audit"]["summary_old"]["spawn_point_references"], 100)
        self.assertEqual(maps["details"]["map_spawn_audit"]["summary_new"]["spawn_point_references"], 120)
        self.assertIn("Weekly dungeon drop items removed: 1", maps["headline"])
        self.assertIn("Spawn audit maps changed: 1", maps["headline"])

    def test_semantic_comparison_ignores_positional_metadata(self) -> None:
        old = {
            "heroes": [
                {"code": "A", "name": "A", "basic_row": {"source_offset": 10, "atk": 5}},
            ]
        }
        new = {
            "heroes": [
                {"code": "A", "name": "A", "basic_row": {"source_offset": 99, "atk": 5}},
            ]
        }
        self.assertEqual(semantic_view(old), semantic_view(new))
        old_map = {str(h["code"]): h for h in old["heroes"]}
        new_map = {str(h["code"]): h for h in new["heroes"]}
        cmp = _compare_keyed(old_map, new_map)
        self.assertEqual(cmp["changed_count"], 0)
        new["heroes"][0]["basic_row"]["atk"] = 7
        new_map = {str(h["code"]): h for h in new["heroes"]}
        cmp = _compare_keyed(old_map, new_map)
        self.assertEqual(cmp["changed_count"], 1)
        self.assertNotIn("source_offset", json.dumps(cmp["changed"][0]["fields"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
