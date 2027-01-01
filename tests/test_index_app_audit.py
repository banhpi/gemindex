#!/usr/bin/env python3
"""Behavior and data checks for the GEM Index application audit."""
from __future__ import annotations

import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
STATE_FILE = ROOT / "user_state.json"


def zip_pack(state, *, snapshot=None, snapshot_raw=None):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        if isinstance(state, bytes):
            z.writestr("gemminer_user_state.json", state)
        else:
            z.writestr("gemminer_user_state.json", json.dumps(state))
        if snapshot is not None:
            z.writestr("data/monster_map_exact.json", json.dumps(snapshot))
        elif snapshot_raw is not None:
            z.writestr("data/monster_map_exact.json", snapshot_raw)
    return buf.getvalue()


class IndexAppAuditServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from fastapi.testclient import TestClient
        except Exception as exc:  # pragma: no cover
            raise unittest.SkipTest(f"TestClient unavailable: {exc}")
        if str(ROOT) not in __import__("sys").path:
            __import__("sys").path.insert(0, str(ROOT))
        import server
        cls.server = server
        cls.TestClient = TestClient

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        tmp = Path(self.tmp.name)
        self.state_file = tmp / "user_state.json"
        self.state_patch = mock.patch.object(self.server, "STATE_FILE", self.state_file)
        self.state_patch.start()
        self.client = self.TestClient(self.server.app)

    def tearDown(self):
        self.state_patch.stop()
        self.tmp.cleanup()

    def test_state_crud_and_unknown_set_404(self):
        r = self.client.get("/api/state")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {"sets": [], "owned": [], "collection_owned": [], "collection_bookmarks": [], "collection_hero_grow": [], "changelog_seen": False})

        r = self.client.post("/api/state/sets", json={"name": "Audit set", "item_ids": [4010210002, 4010210002]})
        self.assertEqual(r.status_code, 200)
        created = r.json()
        self.assertEqual(created["name"], "Audit set")
        self.assertEqual(created["item_ids"], [4010210002])
        set_id = created["id"]

        r = self.client.put(f"/api/state/sets/{set_id}", json={"name": "Renamed", "item_ids": [4010210002], "note": "n"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["sets"][0]["name"], "Renamed")

        r = self.client.put("/api/state/sets/does-not-exist", json={"name": "X", "item_ids": []})
        self.assertEqual(r.status_code, 404)
        r = self.client.delete("/api/state/sets/does-not-exist")
        self.assertEqual(r.status_code, 404)

        r = self.client.post("/api/state/owned/4010210002/toggle")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["owned"], [4010210002])
        r = self.client.post("/api/state/owned/0/toggle")
        self.assertEqual(r.status_code, 400)

        r = self.client.delete(f"/api/state/sets/{set_id}")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["sets"], [])

        on_disk = json.loads(self.state_file.read_text(encoding="utf-8"))
        self.assertEqual(on_disk, {"sets": [], "owned": [4010210002], "collection_owned": [], "collection_bookmarks": [], "collection_hero_grow": [], "changelog_seen": False})

    def test_import_validation_returns_400_not_500(self):
        bad_payloads = [
            zip_pack({"sets": "not-a-list", "owned": []}),
            zip_pack({"sets": [{"name": "Bad", "item_ids": ["abc"]}], "owned": []}),
            zip_pack({"sets": [{"name": "Bad", "item_ids": [True]}], "owned": []}),
            zip_pack({"sets": [], "owned": ["oops"]}),
            zip_pack(b"not json"),
            zip_pack({"sets": [123], "owned": []}),
        ]
        for payload in bad_payloads:
            r = self.client.post("/api/import", files={"file": ("pack.zip", payload, "application/zip")})
            self.assertEqual(r.status_code, 400, r.text)

        r = self.client.post("/api/import", files={"file": ("pack.txt", b"hello", "text/plain")})
        self.assertEqual(r.status_code, 400)

        valid = zip_pack({"state": {"sets": [{"id": "s1", "name": "Imported", "item_ids": [4010210002]}], "owned": [4010210002]}})
        r = self.client.post("/api/import", files={"file": ("pack.zip", valid, "application/zip")})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["sets"], 1)
        self.assertEqual(r.json()["owned"], 1)
        saved = json.loads(self.state_file.read_text(encoding="utf-8"))
        self.assertEqual(saved["sets"][0]["name"], "Imported")

    def test_import_rejects_oversized_member(self):
        huge = b"{" + b" " * (self.server.MAX_IMPORT_MEMBER_BYTES + 10) + b"}"
        payload = zip_pack(huge)
        r = self.client.post("/api/import", files={"file": ("pack.zip", payload, "application/zip")})
        self.assertEqual(r.status_code, 400)
        self.assertIn("too large", r.json()["detail"])

    def test_corrupt_state_is_preserved_not_silently_overwritten(self):
        self.state_file.write_text("{ broken json", encoding="utf-8")
        r = self.client.get("/api/state")
        self.assertEqual(r.status_code, 500)
        backups = list(self.state_file.parent.glob("user_state.json.corrupt-*.bak"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_text(encoding="utf-8"), "{ broken json")
        self.assertFalse(self.state_file.exists())

    def test_cors_is_local_only(self):
        evil = self.client.options(
            "/api/state",
            headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"},
        )
        self.assertNotEqual(evil.headers.get("access-control-allow-origin"), "https://evil.example")
        local = self.client.options(
            "/api/state",
            headers={"Origin": "http://127.0.0.1:8000", "Access-Control-Request-Method": "GET"},
        )
        self.assertEqual(local.headers.get("access-control-allow-origin"), "http://127.0.0.1:8000")
        electron = self.client.options(
            "/api/state",
            headers={"Origin": "null", "Access-Control-Request-Method": "GET"},
        )
        self.assertEqual(electron.headers.get("access-control-allow-origin"), "null")

    def test_custom_spawn_link_endpoint_is_removed(self):
        self.assertEqual(self.client.get("/api/spawns").status_code, 404)
        self.assertEqual(self.client.post("/api/spawns", json={"monster_id": 10117, "map_name": "Reboldoeux Quarry"}).status_code, 404)
        self.assertEqual(self.client.request("DELETE", "/api/spawns", json={"monster_id": 10117, "map_name": "Reboldoeux Quarry"}).status_code, 404)


class IndexAppAuditDataTests(unittest.TestCase):
    def test_validator_counts_k78_k79_and_passes(self):
        import sys
        if str(ROOT) not in sys.path:
            sys.path.insert(0, str(ROOT))
        import validate_gem_index as validator
        data = validator.load_json(ROOT / "data" / "gem_loot_finder.json")
        entities = validator.load_json(ROOT / "gem_entities.json")
        guide = validator.load_json(ROOT / "gem_loot_guide.json")
        exact = validator.load_json(ROOT / "data" / "monster_map_exact.json")
        report = validator.validate(data, entities, guide, exact)
        self.assertEqual(report["failure_count"], 0)
        inventory = {entry["domain"]: entry for entry in report["inventory"]}
        self.assertEqual(inventory["Characters"]["record_count"], 149)
        self.assertEqual(inventory["Stances"]["record_count"], 266)
        self.assertEqual(inventory["Skills"]["record_count"], 1028)
        self.assertEqual(inventory["Crafting"]["record_count"], 154)
        checks = {check["name"]: check for check in report["relationship_checks"]}
        self.assertEqual(checks["Character -> Stance (K78)"]["status"], "PASS")
        self.assertEqual(checks["Stance -> Skill (K78)"]["status"], "PASS")
        self.assertEqual(checks["Crafting Recipe -> Item (K79)"]["status"], "PASS")

    def test_map_metadata_has_verified_and_inferred_arrays(self):
        mm = json.loads((ROOT / "data" / "monster_map_complete.json").read_text(encoding="utf-8"))
        maps = list(mm["maps"].values())
        verified = [m for m in maps if m.get("verified_monster_ids")]
        inferred = [m for m in maps if m.get("patch_inferred_monster_ids")]
        self.assertEqual(len(maps), 63)
        self.assertEqual(len(verified), 29)
        self.assertEqual(len(inferred), 19)
        quarry = next(m for m in maps if m.get("map_name_en") == "Reboldoeux Quarry")
        self.assertEqual(len(quarry["verified_monster_ids"]), 11)
        self.assertEqual(len(quarry["monster_ids"]), 11)
        lost = next(m for m in maps if m.get("world_key") == "WORLD_LOSTOLDOSBATTLE_01")
        self.assertEqual(len(lost["verified_monster_ids"]), 24)
        self.assertEqual(lost["patch_inferred_monster_ids"], [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
