#!/usr/bin/env python3
"""Tests for Collection Book persistence, toggles, import and data route."""
from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:
    from fastapi.testclient import TestClient
except Exception as exc:  # pragma: no cover
    TestClient = None
    IMPORT_ERROR = exc
else:
    IMPORT_ERROR = None


class CollectionStateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if TestClient is None:
            raise unittest.SkipTest(f"TestClient unavailable: {IMPORT_ERROR}")
        import server
        cls.server = server
        cls.TestClient = TestClient

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.state_file = Path(self.tmp.name) / "user_state.json"
        self.state_patch = mock.patch.object(self.server, "STATE_FILE", self.state_file)
        self.state_patch.start()
        self.addCleanup(self.state_patch.stop)
        self.client = self.TestClient(self.server.app)

    def test_state_file_env_override(self):
        override = str(self.state_file)
        with mock.patch.dict(os.environ, {"GEM_INDEX_STATE_FILE": override}, clear=False):
            self.assertEqual(self.server.resolve_state_file(), self.state_file)
        self.assertEqual(
            self.server.resolve_state_file(root=Path(self.tmp.name), env={}),
            Path(self.tmp.name) / "user_state.json",
        )

    def test_default_state_has_collection_arrays(self):
        response = self.client.get("/api/state")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["sets"], [])
        self.assertEqual(body["owned"], [])
        self.assertEqual(body["collection_owned"], [])
        self.assertEqual(body["collection_bookmarks"], [])
        self.assertEqual(body["collection_hero_grow"], [])
        self.assertIs(body["changelog_seen"], False)

    def test_legacy_state_file_loads_with_empty_collection_arrays(self):
        self.state_file.write_text(json.dumps({"sets": [], "owned": [4010610010]}), encoding="utf-8")
        response = self.client.get("/api/state")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["owned"], [4010610010])
        self.assertEqual(body["collection_owned"], [])
        self.assertEqual(body["collection_bookmarks"], [])
        self.assertEqual(body["collection_hero_grow"], [])
        self.assertIs(body["changelog_seen"], False)

    def test_changelog_seen_round_trip_and_reset_keeps_it(self):
        url = "/api/state/changelog-seen"
        response = self.client.post(url)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIs(response.json()["changelog_seen"], True)
        saved = json.loads(self.state_file.read_text(encoding="utf-8"))
        self.assertIs(saved["changelog_seen"], True)
        again = self.client.post(url)
        self.assertEqual(again.status_code, 200, again.text)
        self.assertIs(again.json()["changelog_seen"], True)
        reset = self.client.post("/api/state/collection/reset")
        self.assertEqual(reset.status_code, 200, reset.text)
        self.assertIs(reset.json()["changelog_seen"], True)
        self.assertIs(self.client.get("/api/state").json()["changelog_seen"], True)
        normalized = self.server._normalize_import_state({"sets": [], "owned": [], "changelog_seen": True})
        self.assertIs(normalized["changelog_seen"], True)
        with self.assertRaises(ValueError):
            self.server._normalize_import_state({"sets": [], "owned": [], "changelog_seen": "yes"})

    def test_invalid_changelog_seen_is_reported(self):
        self.state_file.write_text(json.dumps({"sets": [], "owned": [], "changelog_seen": "yes"}), encoding="utf-8")
        response = self.client.get("/api/state")
        self.assertEqual(response.status_code, 500)
        self.assertIn("unreadable", response.json()["detail"])
        backups = list(Path(self.tmp.name).glob("user_state.json.corrupt-*.bak"))
        self.assertEqual(len(backups), 1)

    def test_hero_grow_round_trip_and_validation(self):
        url = "/api/state/collection/hero-grow"
        response = self.client.post(url, json={"key": "11111:0", "value": 30})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["collection_hero_grow"], ["11111:0:30"])
        response = self.client.post(url, json={"key": "11111:0", "value": 60})
        self.assertEqual(response.json()["collection_hero_grow"], ["11111:0:60"])
        response = self.client.post(url, json={"key": "11111:1", "value": 40})
        self.assertEqual(response.json()["collection_hero_grow"], ["11111:0:60", "11111:1:40"])
        response = self.client.post(url, json={"key": "11111:0", "value": 0})
        self.assertEqual(response.json()["collection_hero_grow"], ["11111:1:40"])
        for payload in (
            {"key": "11111:3", "value": 10},
            {"key": "11111", "value": 10},
            {"key": "x:0", "value": 10},
            {"key": "", "value": 10},
            {"key": "11111:0", "value": -1},
            {"key": "11111:0", "value": 100000},
        ):
            bad = self.client.post(url, json=payload)
            self.assertEqual(bad.status_code, 400, payload)
        self.assertEqual(self.client.get("/api/state").json()["collection_hero_grow"], ["11111:1:40"])
        saved = json.loads(self.state_file.read_text(encoding="utf-8"))
        self.assertEqual(saved["collection_hero_grow"], ["11111:1:40"])

    def test_hero_grow_hero_keys_round_trip_and_validation(self):
        url = "/api/state/collection/hero-grow"
        response = self.client.post(url, json={"key": "h:1000100100:0", "value": 30})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["collection_hero_grow"], ["h:1000100100:0:30"])
        response = self.client.post(url, json={"key": "h:1000100100:2", "value": 2})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(
            response.json()["collection_hero_grow"],
            ["h:1000100100:0:30", "h:1000100100:2:2"],
        )
        for payload in (
            {"key": "h:abc:0", "value": 10},
            {"key": "h:1000100100:5", "value": 10},
            {"key": "h::0", "value": 10},
            {"key": "h:1000100100", "value": 10},
        ):
            bad = self.client.post(url, json=payload)
            self.assertEqual(bad.status_code, 400, payload)
        normalized = self.server._normalize_import_state(
            {"sets": [], "owned": [], "collection_hero_grow": ["h:1000100100:0:30", "11111:2:4"]}
        )
        self.assertEqual(
            normalized["collection_hero_grow"],
            ["h:1000100100:0:30", "11111:2:4"],
        )

    def test_toggle_owned_and_bookmarks_round_trip(self):
        for list_name, key in (
            ("owned", "h:11111:1000100100"),
            ("owned", "i:2001:1"),
            ("owned", "p:3"),
            ("owned", "m:7030:10233:5"),
            ("bookmarks", "hero-group:1111"),
            ("bookmarks", "item-group:2001"),
            ("bookmarks", "pet:3"),
            ("bookmarks", "monster-group:7030"),
        ):
            response = self.client.post("/api/state/collection/toggle", json={"list": list_name, "key": key})
            self.assertEqual(response.status_code, 200, response.text)
            body = response.json()
            self.assertIn(key, body["collection_owned" if list_name == "owned" else "collection_bookmarks"])
        saved = json.loads(self.state_file.read_text(encoding="utf-8"))
        self.assertEqual(saved["collection_owned"], ["h:11111:1000100100", "i:2001:1", "p:3", "m:7030:10233:5"])
        self.assertEqual(saved["collection_bookmarks"], ["hero-group:1111", "item-group:2001", "pet:3", "monster-group:7030"])
        # Toggling the same key removes it and keeps the other list intact.
        response = self.client.post("/api/state/collection/toggle", json={"list": "owned", "key": "p:3"})
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertNotIn("p:3", body["collection_owned"])
        self.assertIn("pet:3", body["collection_bookmarks"])
        self.assertEqual(body["owned"], [])

    def test_toggle_rejects_invalid_inputs(self):
        bad = [
            {"list": "owned", "key": "x:1"},
            {"list": "owned", "key": "hero-group:1111"},
            {"list": "owned", "key": "p:abc"},
            {"list": "owned", "key": ""},
            {"list": "bookmarks", "key": "p:3"},
            {"list": "bookmarks", "key": "i:2001:1"},
            {"list": "wishlist", "key": "p:3"},
            {"list": "owned", "key": "p:" + "9" * 90},
        ]
        for payload in bad:
            response = self.client.post("/api/state/collection/toggle", json=payload)
            self.assertEqual(response.status_code, 400, payload)
        # Nothing invalid was written to state.
        body = self.client.get("/api/state").json()
        self.assertEqual(body["collection_owned"], [])
        self.assertEqual(body["collection_bookmarks"], [])
        self.assertFalse(self.state_file.exists())

    def test_corrupt_collection_state_is_reported(self):
        self.state_file.write_text(json.dumps({
            "sets": [], "owned": [], "collection_owned": ["bad-key"], "collection_bookmarks": [],
        }), encoding="utf-8")
        response = self.client.get("/api/state")
        self.assertEqual(response.status_code, 500)
        self.assertIn("unreadable", response.json()["detail"])
        # The unreadable state is backed up rather than overwritten.
        backups = list(Path(self.tmp.name).glob("user_state.json.corrupt-*.bak"))
        self.assertEqual(len(backups), 1)

    def test_import_preserves_collection_arrays_and_rejects_invalid_keys(self):
        state = {
            "sets": [],
            "owned": [4010610010],
            "collection_owned": ["h:11111:1000100100", "p:3"],
            "collection_bookmarks": ["hero-group:1111", "pet:3"],
            "collection_hero_grow": ["11111:0:30", "11111:2:4"],
            "changelog_seen": True,
        }
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("gemminer_user_state.json", json.dumps({"schema": "gemminer.user_state", "version": 2, "state": state}))
        response = self.client.post("/api/import", files={"file": ("pack.zip", buf.getvalue(), "application/zip")})
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["collection_owned"], 2)
        self.assertEqual(body["collection_bookmarks"], 2)
        self.assertEqual(body["collection_hero_grow"], 2)
        current = self.client.get("/api/state").json()
        self.assertEqual(current["collection_owned"], ["h:11111:1000100100", "p:3"])
        self.assertEqual(current["collection_bookmarks"], ["hero-group:1111", "pet:3"])
        self.assertEqual(current["collection_hero_grow"], ["11111:0:30", "11111:2:4"])
        self.assertEqual(current["owned"], [4010610010])
        self.assertIs(current["changelog_seen"], True)
        # Invalid key in an imported pack is rejected without changing current state.
        bad_state = {**state, "collection_owned": ["not-a-key"]}
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("gemminer_user_state.json", json.dumps({"schema": "gemminer.user_state", "version": 2, "state": bad_state}))
        response = self.client.post("/api/import", files={"file": ("pack.zip", buf.getvalue(), "application/zip")})
        self.assertEqual(response.status_code, 400)
        current = self.client.get("/api/state").json()
        self.assertEqual(current["collection_owned"], ["h:11111:1000100100", "p:3"])

    def test_import_old_pack_defaults_collection_arrays_empty(self):
        normalized = self.server._normalize_import_state({"sets": [], "owned": [4010610010]})
        self.assertEqual(normalized["collection_owned"], [])
        self.assertEqual(normalized["collection_bookmarks"], [])
        self.assertEqual(normalized["collection_hero_grow"], [])
        self.assertIs(normalized["changelog_seen"], False)
        normalized = self.server._normalize_import_state({
            "sets": [], "owned": [],
            "collection_owned": ["p:3", "p:3"],
            "collection_bookmarks": ["pet:3"],
        })
        self.assertEqual(normalized["collection_owned"], ["p:3"])
        for bad_grow in (
            ["not-a-key"],
            ["11111:3:10"],
            ["11111:0:100000"],
            ["11111:0:30", "11111:0:40"],
        ):
            with self.assertRaises(ValueError):
                self.server._normalize_import_state({"sets": [], "owned": [], "collection_hero_grow": bad_grow})

    def test_collection_data_route_serves_native_dataset(self):
        response = self.client.get("/data/collection_data.json")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["schema"], "gem_index.collections.v1")
        self.assertEqual(body["summary"]["heroes"], 71)
        self.assertEqual(body["summary"]["pets_collectible"], 43)
        self.assertEqual(body["summary"]["monsters"], 299)
        self.assertEqual(body["summary"]["item_rows"], 1635)


if __name__ == "__main__":
    unittest.main(verbosity=2)
