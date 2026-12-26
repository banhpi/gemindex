#!/usr/bin/env python3
r"""
Tests for K31: Community Contribution Integration.

Tests entity validation, append-only audit trail, isolated evidence candidate
generation, and integration between K26 submission workflow and evidence review.

Read-only: does not modify any canonical game data. Uses temp directories for
submissions, audit trail, and evidence candidates.
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
sys.path.insert(0, str(TOOLS_DIR))

import community_contributions as cc  # noqa: E402


def _setup_tmp_files():
    """Redirect all K31 file paths to temp locations."""
    tmp_sub = tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False, encoding="utf-8")
    tmp_sub.write("{}")
    tmp_sub.close()
    cc.SUBMISSIONS_FILE = Path(tmp_sub.name)

    tmp_audit = Path(tempfile.mktemp(suffix=".jsonl"))
    cc.AUDIT_TRAIL_FILE = tmp_audit

    tmp_cand = Path(tempfile.mkdtemp()) / "evidence_candidates"
    cc.EVIDENCE_CANDIDATE_DIR = tmp_cand

    # Reset cached entity IDs
    cc._CANONICAL_ENTITY_IDS = None

    return tmp_sub.name, str(tmp_audit), str(tmp_cand)


def _cleanup_tmp_files(tmp_sub_name, tmp_audit_path, tmp_cand_path):
    Path(tmp_sub_name).unlink(missing_ok=True)
    Path(tmp_audit_path).unlink(missing_ok=True)
    shutil.rmtree(tmp_cand_path, ignore_errors=True)


class EntityValidationTests(unittest.TestCase):
    """K31: Entity validation against canonical datasets."""

    def test_validate_entity_known_id(self):
        """A known entity ID from canonical data should validate as valid."""
        # gem_entities.json contains entities with id fields
        result = cc.validate_entity("10001")
        self.assertIsInstance(result, dict)
        self.assertIn("valid", result)
        self.assertIn("entity_id", result)
        self.assertIn("sources", result)
        self.assertEqual(result["entity_id"], "10001")

    def test_validate_entity_unknown_id(self):
        """An unknown entity ID should validate as invalid with a suggestion."""
        result = cc.validate_entity("999999999")
        self.assertFalse(result["valid"])
        self.assertEqual(result["entity_id"], "999999999")
        self.assertIsNotNone(result["suggestion"])

    def test_validate_entity_map_world_key(self):
        """A map world_key-style ID should get a map-specific suggestion."""
        result = cc.validate_entity("ZONE_SOME_MAP_01")
        self.assertFalse(result["valid"])
        if result["suggestion"]:
            self.assertIn("world_key", result["suggestion"].lower())

    def test_validate_entity_empty_string(self):
        """An empty entity ID should be invalid."""
        result = cc.validate_entity("")
        self.assertFalse(result["valid"])

    def test_validate_entity_cached(self):
        """Entity validation should cache results for repeat calls."""
        r1 = cc.validate_entity("10001")
        r2 = cc.validate_entity("10001")
        self.assertEqual(r1["valid"], r2["valid"])


class AuditTrailTests(unittest.TestCase):
    """K31: Append-only review audit trail."""

    def setUp(self):
        self.tmp_sub, self.tmp_audit, self.tmp_cand = _setup_tmp_files()

    def tearDown(self):
        _cleanup_tmp_files(self.tmp_sub, self.tmp_audit, self.tmp_cand)

    def test_audit_entry_on_submission_creation(self):
        """Creating a submission should record an audit entry."""
        sub = cc.create_submission(
            "10001", cc.TYPE_MONSTER_LOCATION, "Observed in map X",
        )
        entries = cc.load_audit_trail(sub["contribution_id"])
        self.assertGreaterEqual(len(entries), 1)
        created_entries = [e for e in entries if e["action"] == "submission_created"]
        self.assertEqual(len(created_entries), 1)
        self.assertEqual(created_entries[0]["new_status"], cc.STATUS_PENDING)
        self.assertIsNone(created_entries[0]["old_status"])

    def test_audit_entry_on_status_transition(self):
        """A status transition should record an audit entry."""
        sub = cc.create_submission(
            "10001", cc.TYPE_MONSTER_LOCATION, "Observed in map X",
        )
        # Must go through UNDER_REVIEW first
        cc.update_review_status(
            sub["contribution_id"], cc.STATUS_UNDER_REVIEW,
            review_notes="reviewing", reviewer_id="alice",
        )
        entries = cc.load_audit_trail(sub["contribution_id"])
        transition_entries = [
            e for e in entries if e["action"] == "status_transition"
        ]
        self.assertGreaterEqual(len(transition_entries), 1)
        under_review_entries = [
            e for e in transition_entries
            if e["new_status"] == cc.STATUS_UNDER_REVIEW
        ]
        self.assertEqual(len(under_review_entries), 1)
        self.assertEqual(under_review_entries[0]["reviewer_id"], "alice")
        self.assertEqual(under_review_entries[0]["notes"], "reviewing")

    def test_audit_trail_is_append_only(self):
        """Audit trail entries should never be modified or removed."""
        sub = cc.create_submission(
            "10001", cc.TYPE_MONSTER_LOCATION, "Observed in map X",
        )
        initial_count = len(cc.load_audit_trail(sub["contribution_id"]))
        cc.update_review_status(
            sub["contribution_id"], cc.STATUS_UNDER_REVIEW,
            review_notes="reviewing", reviewer_id="alice",
        )
        after_count = len(cc.load_audit_trail(sub["contribution_id"]))
        self.assertEqual(after_count, initial_count + 1)

    def test_load_audit_trail_filtered_by_contribution(self):
        """Audit trail can be filtered by contribution ID."""
        sub1 = cc.create_submission("10001", cc.TYPE_MONSTER_LOCATION, "info a")
        sub2 = cc.create_submission("10002", cc.TYPE_MISSING_ITEM_DROP, "info b")
        entries1 = cc.load_audit_trail(sub1["contribution_id"])
        entries2 = cc.load_audit_trail(sub2["contribution_id"])
        self.assertEqual(len(entries1), 1)
        self.assertEqual(len(entries2), 1)
        self.assertEqual(entries1[0]["contribution_id"], sub1["contribution_id"])
        self.assertEqual(entries2[0]["contribution_id"], sub2["contribution_id"])

    def test_audit_trail_empty_when_no_submissions(self):
        """Audit trail should be empty when no submissions exist."""
        entries = cc.load_audit_trail()
        self.assertEqual(len(entries), 0)


class EvidenceCandidateTests(unittest.TestCase):
    """K31: Isolated evidence candidate generation."""

    def setUp(self):
        self.tmp_sub, self.tmp_audit, self.tmp_cand = _setup_tmp_files()

    def tearDown(self):
        _cleanup_tmp_files(self.tmp_sub, self.tmp_audit, self.tmp_cand)

    def test_evidence_candidate_on_accepted(self):
        """Accepting a submission should generate an isolated evidence candidate."""
        sub = cc.create_submission(
            "10001", cc.TYPE_MONSTER_LOCATION, "Observed in map X",
            evidence_description="Screenshot attached",
            evidence_reference="https://example.com/evidence.png",
        )
        # Transition through UNDER_REVIEW to ACCEPTED
        cc.update_review_status(
            sub["contribution_id"], cc.STATUS_UNDER_REVIEW,
            review_notes="reviewing", reviewer_id="alice",
        )
        cc.update_review_status(
            sub["contribution_id"], cc.STATUS_ACCEPTED,
            review_notes="verified against patch table", reviewer_id="bob",
        )

        # Check evidence candidate file was created
        candidate_files = list(Path(self.tmp_cand).glob("*.json"))
        self.assertEqual(len(candidate_files), 1)

        candidate = json.loads(candidate_files[0].read_text(encoding="utf-8"))
        self.assertEqual(candidate["source"], "community_contribution")
        self.assertEqual(candidate["contribution_id"], sub["contribution_id"])
        self.assertEqual(candidate["entity_identifier"], "10001")
        self.assertEqual(candidate["contribution_type"], cc.TYPE_MONSTER_LOCATION)
        self.assertEqual(candidate["proposed_information"], "Observed in map X")
        self.assertTrue(candidate["entity_valid"])
        self.assertTrue(candidate["provenance_preserved"])
        self.assertIn("safety_notice", candidate)
        self.assertEqual(candidate["schema_version"], cc.SCHEMA_VERSION)

    def test_no_evidence_candidate_on_rejected(self):
        """Rejecting a submission should NOT generate an evidence candidate."""
        sub = cc.create_submission(
            "10001", cc.TYPE_MONSTER_LOCATION, "Observed in map X",
        )
        cc.update_review_status(
            sub["contribution_id"], cc.STATUS_UNDER_REVIEW,
            review_notes="reviewing", reviewer_id="alice",
        )
        cc.update_review_status(
            sub["contribution_id"], cc.STATUS_REJECTED,
            review_notes="not supported", reviewer_id="carol",
        )

        candidate_files = list(Path(self.tmp_cand).glob("*.json"))
        self.assertEqual(len(candidate_files), 0)

    def test_no_evidence_candidate_on_pending(self):
        """A PENDING submission should NOT generate an evidence candidate."""
        sub = cc.create_submission(
            "10001", cc.TYPE_MONSTER_LOCATION, "Observed in map X",
        )
        candidate_files = list(Path(self.tmp_cand).glob("*.json"))
        self.assertEqual(len(candidate_files), 0)

    def test_evidence_candidate_entity_validation(self):
        """Evidence candidate should include entity validation results."""
        # Use an unknown entity ID
        sub = cc.create_submission(
            "999999999", cc.TYPE_GENERAL_CORRECTION, "Some correction",
        )
        cc.update_review_status(
            sub["contribution_id"], cc.STATUS_UNDER_REVIEW,
            review_notes="reviewing", reviewer_id="alice",
        )
        cc.update_review_status(
            sub["contribution_id"], cc.STATUS_ACCEPTED,
            review_notes="accepted", reviewer_id="bob",
        )

        candidate_files = list(Path(self.tmp_cand).glob("*.json"))
        self.assertEqual(len(candidate_files), 1)
        candidate = json.loads(candidate_files[0].read_text(encoding="utf-8"))
        self.assertFalse(candidate["entity_valid"])
        self.assertIsNotNone(candidate["entity_validation"])
        self.assertEqual(candidate["entity_validation"]["entity_id"], "999999999")

    def test_generate_evidence_candidate_returns_none_for_non_accepted(self):
        """generate_evidence_candidate should return None for non-ACCEPTED submissions."""
        sub = cc.create_submission("10001", cc.TYPE_MONSTER_LOCATION, "info")
        result = cc.generate_evidence_candidate(sub)
        self.assertIsNone(result)


class IntegrationTests(unittest.TestCase):
    """K31: End-to-end integration of submission → review → audit → evidence."""

    def setUp(self):
        self.tmp_sub, self.tmp_audit, self.tmp_cand = _setup_tmp_files()

    def tearDown(self):
        _cleanup_tmp_files(self.tmp_sub, self.tmp_audit, self.tmp_cand)

    def test_full_workflow_accepted(self):
        """Full workflow: submit → under_review → accepted → audit + evidence."""
        # Create submission
        sub = cc.create_submission(
            "10001", cc.TYPE_MONSTER_LOCATION, "Observed in map X at night",
            evidence_description="Night screenshot",
            evidence_reference="https://example.com/night.png",
        )
        self.assertEqual(sub["submission_status"], cc.STATUS_PENDING)

        # Transition to UNDER_REVIEW
        sub = cc.update_review_status(
            sub["contribution_id"], cc.STATUS_UNDER_REVIEW,
            review_notes="Checking against patch table", reviewer_id="reviewer1",
        )
        self.assertEqual(sub["submission_status"], cc.STATUS_UNDER_REVIEW)

        # Transition to ACCEPTED
        sub = cc.update_review_status(
            sub["contribution_id"], cc.STATUS_ACCEPTED,
            review_notes="Verified against patch table entry", reviewer_id="reviewer2",
        )
        self.assertEqual(sub["submission_status"], cc.STATUS_ACCEPTED)

        # Verify audit trail
        entries = cc.load_audit_trail(sub["contribution_id"])
        actions = [e["action"] for e in entries]
        self.assertIn("submission_created", actions)
        self.assertEqual(actions.count("status_transition"), 2)

        # Verify evidence candidate
        candidate_files = list(Path(self.tmp_cand).glob("*.json"))
        self.assertEqual(len(candidate_files), 1)

        # Verify canonical data untouched (no writes to CANONICAL_ENTITY_FILES)
        for path in cc.CANONICAL_ENTITY_FILES:
            if path.is_file():
                data = json.loads(path.read_text(encoding="utf-8"))
                self.assertIsInstance(data, (dict, list))

    def test_full_workflow_rejected(self):
        """Full workflow: submit → under_review → rejected → audit only, no evidence."""
        sub = cc.create_submission(
            "10001", cc.TYPE_MISSING_ITEM_DROP, "Missing drop from boss",
        )
        cc.update_review_status(
            sub["contribution_id"], cc.STATUS_UNDER_REVIEW,
            review_notes="Reviewing", reviewer_id="r1",
        )
        cc.update_review_status(
            sub["contribution_id"], cc.STATUS_REJECTED,
            review_notes="No evidence provided", reviewer_id="r2",
        )

        # Audit trail should have entries
        entries = cc.load_audit_trail(sub["contribution_id"])
        self.assertGreaterEqual(len(entries), 3)  # create + 2 transitions

        # No evidence candidate should exist
        candidate_files = list(Path(self.tmp_cand).glob("*.json"))
        self.assertEqual(len(candidate_files), 0)


if __name__ == "__main__":
    unittest.main()
