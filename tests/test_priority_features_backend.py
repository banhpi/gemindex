#!/usr/bin/env python3
"""Backend tests for the 2026-12-28 improvement pass.

Covers the Collection Book reset endpoint and the K78 character EXP table
projection used by the hero EXP calculator.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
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


class PriorityFeatureBackendTests(unittest.TestCase):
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

    def test_collection_reset_clears_only_progress(self):
        self.client.post("/api/state/owned/4010610010/toggle")
        self.client.post("/api/state/collection/toggle", json={"list": "owned", "key": "h:11111:1000100100"})
        self.client.post("/api/state/collection/toggle", json={"list": "owned", "key": "p:3"})
        self.client.post("/api/state/collection/toggle", json={"list": "bookmarks", "key": "hero-group:1111"})
        self.client.post("/api/state/collection/hero-grow", json={"key": "11111:0", "value": 30})

        response = self.client.post("/api/state/collection/reset")
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["collection_owned"], [])
        self.assertEqual(body["collection_hero_grow"], [])
        self.assertEqual(body["collection_bookmarks"], ["hero-group:1111"])
        self.assertEqual(body["owned"], [4010610010])
        saved = json.loads(self.state_file.read_text(encoding="utf-8"))
        self.assertEqual(saved["collection_owned"], [])
        self.assertEqual(saved["collection_hero_grow"], [])
        self.assertEqual(saved["collection_bookmarks"], ["hero-group:1111"])
        self.assertEqual(saved["owned"], [4010610010])

        # Repeat reset is idempotent and still keeps bookmarks and wishlist.
        again = self.client.post("/api/state/collection/reset")
        self.assertEqual(again.status_code, 200)
        self.assertEqual(again.json()["collection_bookmarks"], ["hero-group:1111"])
        self.assertEqual(again.json()["owned"], [4010610010])

    def test_collection_reset_keeps_saved_sets(self):
        created = self.client.post("/api/state/sets", json={
            "name": "My set",
            "item_ids": [4010610010],
            "note": "keep me",
        })
        self.assertEqual(created.status_code, 200, created.text)
        self.client.post("/api/state/collection/toggle", json={"list": "owned", "key": "p:3"})

        response = self.client.post("/api/state/collection/reset")
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["collection_owned"], [])
        self.assertEqual(len(body["sets"]), 1)
        self.assertEqual(body["sets"][0]["name"], "My set")
        self.assertEqual(body["sets"][0]["note"], "keep me")

    def test_k78_exp_table_web_matches_progression_source(self):
        import importlib.util

        builder_path = ROOT / "data" / "research" / "k78_hero_pipeline" / "build_k78_exp_table_web.py"
        source_path = ROOT / "data" / "research" / "k78_hero_pipeline" / "outputs" / "k78_progression.json"
        web_path = ROOT / "data" / "research" / "k78_hero_pipeline" / "web" / "k78_exp_table_web.json"
        spec = importlib.util.spec_from_file_location("build_k78_exp_table_web", builder_path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertEqual(json.loads(web_path.read_text(encoding="utf-8")), module.build_payload(source_path))

    def test_k78_exp_table_allow_content_drift_accepts_extra_row(self):
        import importlib.util

        builder_path = ROOT / "data" / "research" / "k78_hero_pipeline" / "build_k78_exp_table_web.py"
        source_path = ROOT / "data" / "research" / "k78_hero_pipeline" / "outputs" / "k78_progression.json"
        spec = importlib.util.spec_from_file_location("build_k78_exp_table_web", builder_path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        source = json.loads(source_path.read_text(encoding="utf-8"))
        last = dict(source["exp_table"][-1])
        last["CHARACTER_LEVEL"] = 81
        source["exp_table"].append(last)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "k78_progression.json"
            path.write_text(json.dumps(source), encoding="utf-8")
            with self.assertRaises(ValueError):
                module.build_payload(path)
            payload = module.build_payload(path, allow_content_drift=True)
        self.assertEqual(payload["row_count"], 81)
        self.assertEqual(payload["rows"][-1]["level"], 81)

    def test_k78_exp_table_web_is_wired_into_packages_and_updater(self):
        web_rel = "data/research/k78_hero_pipeline/web/k78_exp_table_web.json"
        self.assertTrue((ROOT / web_rel).is_file())
        package = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
        self.assertIn(web_rel, package["build"]["files"])
        self.assertIn(web_rel, (ROOT / "android" / "build_apk.py").read_text(encoding="utf-8"))
        self.assertIn(web_rel, (ROOT / "tools" / "release_package.py").read_text(encoding="utf-8"))
        if not (ROOT / "updater" / "manifest.py").is_file():
            return
        from updater.manifest import production_manifest

        manifest = production_manifest()
        step = next((s for s in manifest.steps if s.id == "k78_exp_table_web"), None)
        self.assertIsNotNone(step, "updater manifest must declare k78_exp_table_web")
        self.assertEqual(step.script, "data/research/k78_hero_pipeline/build_k78_exp_table_web.py")
        self.assertIn(web_rel, step.outputs)
        self.assertTrue((ROOT / step.script).is_file())

    def test_k78_exp_table_endpoint(self):
        response = self.client.get("/data/k78_exp_table.json")
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["schema"], "k78_exp_table_web_v1")
        self.assertEqual(len(body["rows"]), 80)
        first = body["rows"][0]
        self.assertEqual(first["level"], 1)
        self.assertEqual(first["tier_type"], 0)
        self.assertEqual(first["tier_level"], 1)
        self.assertEqual(first["character_exp"], 4700)
        self.assertEqual(first["family_exp"], 100)
        last = body["rows"][-1]
        self.assertEqual(last["level"], 80)
        self.assertEqual(last["tier_type"], 1)
        self.assertEqual(last["tier_level"], 20)
        self.assertEqual(last["character_exp"], 1132124000)
        # 2 -> 3 and 1 -> 80 values used by the UI calculator.
        by_level = {row["level"]: row for row in body["rows"]}
        self.assertEqual(by_level[2]["character_exp"] - by_level[1]["character_exp"], 12700)
        self.assertEqual(by_level[79]["character_exp"], 1042731600)
        self.assertEqual(by_level[79]["character_exp"] - by_level[78]["character_exp"], 82708500)


if __name__ == "__main__":
    unittest.main()
