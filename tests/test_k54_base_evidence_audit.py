#!/usr/bin/env python3
r"""
Tests for K54: Base Monster Evidence Audit.

Regression guard: base_monster_ids / verified_monster_ids must NOT be treated as
proof of CURRENT_GAMEPLAY_VERIFIED. Relationships are classified by actual
evidence strength (DIRECT_SCREENSHOT / PATCH_RAW_SOURCE / ... / BASE_ROSTER_IMPORTED).

Read-only with respect to canonical game data; builds the registry in a temp dir.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))

import build_evidence_registry as R  # noqa: E402


def load(name):
    return json.loads((ROOT / "data" / name).read_text(encoding="utf-8"))


class BaseEvidenceClassificationTests(unittest.TestCase):
    """Unit tests for the evidence-based classifier."""

    @classmethod
    def setUpClass(cls):
        cls.indexes = R._build_monster_evidence_indexes()
        cls.mmc = load("monster_map_complete.json")
        cls.maps = cls.mmc["maps"]

    def _base_only_ids(self):
        """IDs in base_monster_ids but NOT screenshot-verified (per exact+lf)."""
        exact = self.indexes["exact_verified"]
        lf = self.indexes["lf_verified"]
        out = []
        for wk, m in self.maps.items():
            base = set(m.get("base_monster_ids") or [])
            direct = exact.get(wk, set()) | lf.get(wk, set())
            for mid in base - direct:
                out.append((wk, mid))
        return out

    def test_base_only_ids_total_25(self):
        only = self._base_only_ids()
        self.assertEqual(len(only), 25, f"expected 25 base-only IDs, got {len(only)}")

    def test_base_only_ids_never_direct_screenshot_or_verified(self):
        """K54 core: base_monster_ids must not imply CURRENT_GAMEPLAY_VERIFIED."""
        for wk, mid in self._base_only_ids():
            cls, strength, _ = R._classify_map_monster(mid, wk, self.maps[wk], self.indexes)
            self.assertNotEqual(
                strength, R.STRENGTH_DIRECT_SCREENSHOT,
                f"{wk}/{mid} is base-only but classified DIRECT_SCREENSHOT",
            )
            self.assertNotEqual(
                cls, R.CLASS_VERIFIED,
                f"{wk}/{mid} is base-only but classified VERIFIED",
            )

    def test_base_only_split_23_patch_baseroster_2_imported(self):
        only = self._base_only_ids()
        patch_baseroster = []
        imported = []
        for wk, mid in only:
            cls, strength, _ = R._classify_map_monster(mid, wk, self.maps[wk], self.indexes)
            if strength == R.STRENGTH_PATCH_RAW_SOURCE_BASEROSTER:
                patch_baseroster.append((wk, mid))
            elif strength == R.STRENGTH_BASE_ROSTER_IMPORTED:
                imported.append((wk, mid))
        self.assertEqual(len(patch_baseroster), 23, f"expected 23 patch-baseroster, got {len(patch_baseroster)}")
        self.assertEqual(len(imported), 2, f"expected 2 imported, got {len(imported)}")
        # Known specific IDs
        self.assertIn(("WORLD_PORTOBELLODUNGEON2_01", 10374), imported)
        self.assertIn(("WORLD_PORTOBELLODUNGEON2_01", 220020), imported)
        self.assertIn(("WORLD_REBOLDOEUXBATTLE_01", 10002), patch_baseroster)
        self.assertIn(("WORLD_REBOLDOEUXBATTLE_01", 210001), patch_baseroster)

    def test_screenshot_verified_base_slots_are_direct(self):
        """109 base slots that ARE screenshot-verified must be DIRECT_SCREENSHOT/VERIFIED."""
        exact = self.indexes["exact_verified"]
        lf = self.indexes["lf_verified"]
        shot_base = 0
        for wk, m in self.maps.items():
            base = set(m.get("base_monster_ids") or [])
            direct = exact.get(wk, set()) | lf.get(wk, set())
            for mid in base & direct:
                cls, strength, _ = R._classify_map_monster(mid, wk, m, self.indexes)
                self.assertEqual((cls, strength), (R.CLASS_VERIFIED, R.STRENGTH_DIRECT_SCREENSHOT),
                                 f"{wk}/{mid} base+screenshot not DIRECT/VERIFIED")
                shot_base += 1
        self.assertEqual(shot_base, 109, f"expected 109 base screenshot slots, got {shot_base}")

    def test_total_direct_screenshot_edges_115(self):
        """Registry-wide DIRECT_SCREENSHOT monster->map edges == 115."""
        with tempfile.TemporaryDirectory() as td:
            registry, _ = R.build_registry(Path(td))
            cm = [r for r in registry["evidence_records"]
                  if r.get("source_dataset") == "monster_map_complete"]
            direct = [r for r in cm if r.get("evidence_strength") == R.STRENGTH_DIRECT_SCREENSHOT]
            self.assertEqual(len(direct), 115)
            self.assertEqual(len(cm), 632, "monster_map_complete record count must not change")


class RegistryK54Tests(unittest.TestCase):
    """Integration tests on the built registry."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.registry, cls.path = R.build_registry(Path(cls._tmp.name))
        cls.records = cls.registry["evidence_records"]

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_classification_summary_consistent(self):
        cs = self.registry["classification_summary"]
        self.assertEqual(sum(cs.values()), self.registry["total_evidence_records"])
        self.assertIn(R.CLASS_BASE_ROSTER, cs)
        self.assertEqual(cs[R.CLASS_BASE_ROSTER], 2)
        self.assertEqual(cs.get("UNRESOLVED", 0), 0)
        self.assertEqual(cs.get("CONFLICT", 0), 0)

    def test_evidence_strength_summary_present(self):
        ss = self.registry["evidence_strength_summary"]
        self.assertEqual(sum(ss.values()), self.registry["total_evidence_records"])
        self.assertEqual(ss.get(R.STRENGTH_DIRECT_SCREENSHOT), 115)
        self.assertEqual(ss.get(R.STRENGTH_BASE_ROSTER_IMPORTED), 2)
        self.assertEqual(ss.get(R.STRENGTH_PATCH_RAW_SOURCE_BASEROSTER), 23)

    def test_base_roster_records_have_imported_strength(self):
        br = [r for r in self.records if r["relationship_classification"] == R.CLASS_BASE_ROSTER]
        self.assertEqual(len(br), 2)
        for r in br:
            self.assertEqual(r.get("evidence_strength"), R.STRENGTH_BASE_ROSTER_IMPORTED)
            self.assertTrue(r.get("verification_limitations"))

    def test_integrity_valid(self):
        v = R.validate_registry_integrity(self.registry)
        self.assertTrue(v["integrity_valid"])
        self.assertEqual(v["issue_count"], 0)

    def test_reconciliation_keeps_high_conf_verified_demonic_candidate(self):
        wk394046 = {"WORLD_TORSCHEDUNGEON4_01", "WORLD_TORSCHEBOSS_01", "WORLD_LOSTOLDOSBATTLE_01"}
        for r in self.records:
            if r.get("source_dataset") != "unknown_patch_map_candidates":
                continue
            if r.get("entity_id") in wk394046:
                self.assertEqual(r["relationship_classification"], R.CLASS_VERIFIED)
                self.assertEqual(r.get("evidence_strength"), R.STRENGTH_PATCH_RAW_SOURCE)
            elif "_DEMONIC" in (r.get("entity_id") or "") or r.get("entity_id") == "WORLD_ALQUELTMOREZADUNGEON4_01":
                self.assertEqual(r["relationship_classification"], R.CLASS_CANDIDATE)


class CanonicalDataIntegrityTests(unittest.TestCase):
    """K54 constraint: do not modify canonical game data / reduce counts."""

    def test_monster_map_complete_rosters_intact(self):
        mmc = load("monster_map_complete.json")
        self.assertEqual(len(mmc["maps"]), 63)
        f = mmc["maps"]["WORLD_REBOLDOEUXBATTLE4_01"]
        self.assertEqual(len(f["base_monster_ids"]), 18)
        self.assertEqual(len(f["monster_ids"]), 26)
        r = mmc["maps"]["WORLD_REBOLDOEUXBATTLE_01"]
        self.assertEqual(len(r["base_monster_ids"]), 9)
        p = mmc["maps"]["WORLD_PORTOBELLODUNGEON2_01"]
        self.assertEqual(len(p["base_monster_ids"]), 23)

    def test_exact_screenshots_preserved(self):
        mme = load("monster_map_exact.json")
        self.assertEqual(len(mme["regions"]), 17)
        verified = sum(1 for region in mme["regions"]
                       for m in region.get("monsters") or []
                       if m.get("status") == "verified")
        self.assertEqual(verified, 115, "monster_map_exact.json verified count changed")

    def test_gem_entities_count_unchanged(self):
        # gem_entities.json lives at the repo root, not data/
        ge = json.loads((ROOT / "gem_entities.json").read_text(encoding="utf-8"))
        monsters = ge.get("monsters") if isinstance(ge, dict) else ge
        if isinstance(monsters, dict):
            monsters = monsters.get("monsters", [])
        self.assertEqual(len(monsters), 1202)


if __name__ == "__main__":
    unittest.main()
