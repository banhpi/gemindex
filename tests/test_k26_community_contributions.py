#!/usr/bin/env python3
r"""
Tests for tools/community_contributions.py (Task K26).

Read-only: does not modify any canonical game data or UI files.
All operations use a temporary submissions file under the system temp dir.
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"
sys.path.insert(0, str(TOOLS_DIR))

import community_contributions as cc  # noqa: E402


class SubmissionTests(unittest.TestCase):
    """Tests for submission creation and validation (Phases 1, 2, 5)."""

    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False, encoding="utf-8"
        )
        self.tmp.write("{}")
        self.tmp.close()
        cc.SUBMISSIONS_FILE = Path(self.tmp.name)

    def tearDown(self):
        Path(self.tmp.name).unlink(missing_ok=True)

    def test_create_valid_submission_all_types(self):
        for ctype in cc.CONTRIBUTION_TYPES:
            sub = cc.create_submission(
                entity_identifier="10001",
                contribution_type=ctype,
                proposed_information="Observed in map X at level 5.",
                evidence_description="Screenshot attached.",
                evidence_reference="https://example.com/evidence.png",
            )
            self.assertIsNotNone(sub["contribution_id"])
            self.assertEqual(sub["entity_identifier"], "10001")
            self.assertEqual(sub["contribution_type"], ctype)
            self.assertEqual(sub["proposed_information"], "Observed in map X at level 5.")
            self.assertEqual(sub["evidence_description"], "Screenshot attached.")
            self.assertEqual(sub["evidence_reference"], "https://example.com/evidence.png")
            self.assertEqual(sub["submission_status"], cc.STATUS_PENDING)
            self.assertIsNone(sub["review_notes"])
            self.assertIsNone(sub["reviewer_id"])
            self.assertIsNone(sub["reviewed_at"])
            self.assertIsNotNone(sub["created_at"])
            self.assertEqual(sub["updated_at"], sub["created_at"])
            self.assertEqual(sub["schema_version"], cc.SCHEMA_VERSION)

    def test_create_submission_minimal_fields(self):
        sub = cc.create_submission(
            entity_identifier="WORLD_REBOLDOEUXCITY_01",
            contribution_type=cc.TYPE_GENERAL_CORRECTION,
            proposed_information="Map name is misspelled.",
        )
        self.assertEqual(sub["submission_status"], cc.STATUS_PENDING)
        self.assertIsNone(sub["evidence_description"])
        self.assertIsNone(sub["evidence_reference"])
        self.assertIsNone(sub["review_notes"])

    def test_create_submission_empty_entity_rejected(self):
        with self.assertRaises(ValueError):
            cc.create_submission(
                entity_identifier="",
                contribution_type=cc.TYPE_MONSTER_LOCATION,
                proposed_information="info",
            )

    def test_create_submission_invalid_type_rejected(self):
        with self.assertRaises(ValueError):
            cc.create_submission(
                entity_identifier="10001",
                contribution_type="not_a_real_type",
                proposed_information="info",
            )

    def test_create_submission_empty_info_rejected(self):
        with self.assertRaises(ValueError):
            cc.create_submission(
                entity_identifier="10001",
                contribution_type=cc.TYPE_MONSTER_LOCATION,
                proposed_information="   ",
            )

    def test_create_submission_path_like_entity_rejected(self):
        for bad in ["C:\\Windows\\system32", "/etc/passwd", "../secret.json", "..\\data\\x.json"]:
            with self.assertRaises(ValueError):
                cc.create_submission(
                    entity_identifier=bad,
                    contribution_type=cc.TYPE_MONSTER_LOCATION,
                    proposed_information="info",
                )

    def test_create_submission_evidence_ref_local_path_rejected(self):
        for bad in ["C:\\evidence.png", "/etc/passwd", "../evidence.jpg"]:
            with self.assertRaises(ValueError):
                cc.create_submission(
                    entity_identifier="10001",
                    contribution_type=cc.TYPE_MONSTER_LOCATION,
                    proposed_information="info",
                    evidence_reference=bad,
                )

    def test_create_submission_evidence_ref_must_be_http(self):
        with self.assertRaises(ValueError):
            cc.create_submission(
                entity_identifier="10001",
                contribution_type=cc.TYPE_MONSTER_LOCATION,
                proposed_information="info",
                evidence_reference="ftp://example.com/x",
            )
        # http and https should be accepted
        sub = cc.create_submission(
            entity_identifier="10001",
            contribution_type=cc.TYPE_MONSTER_LOCATION,
            proposed_information="info",
            evidence_reference="https://example.com/x",
        )
        self.assertEqual(sub["evidence_reference"], "https://example.com/x")

    def test_get_submission_by_id(self):
        sub = cc.create_submission(
            entity_identifier="10001",
            contribution_type=cc.TYPE_MONSTER_LOCATION,
            proposed_information="info",
        )
        fetched = cc.get_submission(sub["contribution_id"])
        self.assertIsNotNone(fetched)
        self.assertEqual(fetched["contribution_id"], sub["contribution_id"])
        self.assertIsNone(cc.get_submission("contrib-nonexistent"))

    def test_list_submissions(self):
        cc.create_submission("10001", cc.TYPE_MONSTER_LOCATION, "info a")
        cc.create_submission("10002", cc.TYPE_MISSING_ITEM_DROP, "info b")
        cc.create_submission("10003", cc.TYPE_GENERAL_CORRECTION, "info c")
        all_subs = cc.list_submissions()
        self.assertEqual(len(all_subs), 3)
        pending = cc.list_submissions(status=cc.STATUS_PENDING)
        self.assertEqual(len(pending), 3)

    def test_duplicate_submissions_get_distinct_ids(self):
        sub1 = cc.create_submission(
            entity_identifier="10001",
            contribution_type=cc.TYPE_MONSTER_LOCATION,
            proposed_information="same info",
        )
        sub2 = cc.create_submission(
            entity_identifier="10001",
            contribution_type=cc.TYPE_MONSTER_LOCATION,
            proposed_information="same info",
        )
        self.assertNotEqual(sub1["contribution_id"], sub2["contribution_id"])


class ReviewWorkflowTests(unittest.TestCase):
    """Tests for review status transitions (Phase 3)."""

    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False, encoding="utf-8"
        )
        self.tmp.write("{}")
        self.tmp.close()
        cc.SUBMISSIONS_FILE = Path(self.tmp.name)

    def tearDown(self):
        Path(self.tmp.name).unlink(missing_ok=True)

    def _make_sub(self, status=cc.STATUS_PENDING):
        sub = cc.create_submission(
            "10001", cc.TYPE_MONSTER_LOCATION, "info"
        )
        if status == cc.STATUS_PENDING:
            return cc.get_submission(sub["contribution_id"])
        # Chain through UNDER_REVIEW to reach terminal states (PENDING cannot
        # transition directly to ACCEPTED/REJECTED).
        cc.update_review_status(
            sub["contribution_id"], cc.STATUS_UNDER_REVIEW, review_notes="n", reviewer_id="r"
        )
        if status != cc.STATUS_UNDER_REVIEW:
            cc.update_review_status(
                sub["contribution_id"], status, review_notes="n2", reviewer_id="r"
            )
        return cc.get_submission(sub["contribution_id"])

    def test_pending_to_under_review(self):
        sub = self._make_sub()
        updated = cc.update_review_status(
            sub["contribution_id"], cc.STATUS_UNDER_REVIEW, review_notes="looking", reviewer_id="alice"
        )
        self.assertIsNotNone(updated)
        self.assertEqual(updated["submission_status"], cc.STATUS_UNDER_REVIEW)
        self.assertEqual(updated["review_notes"], "looking")
        self.assertEqual(updated["reviewer_id"], "alice")
        self.assertIsNotNone(updated["reviewed_at"])

    def test_under_review_to_accepted(self):
        sub = self._make_sub(cc.STATUS_UNDER_REVIEW)
        updated = cc.update_review_status(
            sub["contribution_id"], cc.STATUS_ACCEPTED, review_notes="verified", reviewer_id="bob"
        )
        self.assertEqual(updated["submission_status"], cc.STATUS_ACCEPTED)

    def test_under_review_to_rejected(self):
        sub = self._make_sub(cc.STATUS_UNDER_REVIEW)
        updated = cc.update_review_status(
            sub["contribution_id"], cc.STATUS_REJECTED, review_notes="unsupported", reviewer_id="bob"
        )
        self.assertEqual(updated["submission_status"], cc.STATUS_REJECTED)

    def test_pending_to_needs_evidence(self):
        sub = self._make_sub()
        updated = cc.update_review_status(
            sub["contribution_id"], cc.STATUS_NEEDS_EVIDENCE, review_notes="need proof"
        )
        self.assertEqual(updated["submission_status"], cc.STATUS_NEEDS_EVIDENCE)

    def test_needs_evidence_to_under_review(self):
        sub = self._make_sub(cc.STATUS_NEEDS_EVIDENCE)
        updated = cc.update_review_status(
            sub["contribution_id"], cc.STATUS_UNDER_REVIEW, review_notes="got proof"
        )
        self.assertEqual(updated["submission_status"], cc.STATUS_UNDER_REVIEW)

    def test_invalid_transition_rejected(self):
        sub = self._make_sub(cc.STATUS_PENDING)
        with self.assertRaises(ValueError):
            cc.update_review_status(
                sub["contribution_id"], cc.STATUS_ACCEPTED, review_notes="x"
            )
        # Must remain pending
        self.assertEqual(cc.get_submission(sub["contribution_id"])["submission_status"], cc.STATUS_PENDING)

    def test_terminal_status_no_outgoing(self):
        sub = self._make_sub(cc.STATUS_ACCEPTED)
        with self.assertRaises(ValueError):
            cc.update_review_status(
                sub["contribution_id"], cc.STATUS_REJECTED, review_notes="x"
            )
        sub = self._make_sub(cc.STATUS_REJECTED)
        with self.assertRaises(ValueError):
            cc.update_review_status(
                sub["contribution_id"], cc.STATUS_PENDING, review_notes="x"
            )

    def test_reject_requires_notes(self):
        sub = self._make_sub()
        with self.assertRaises(ValueError):
            cc.reject_submission(sub["contribution_id"], review_notes="")
        with self.assertRaises(ValueError):
            cc.reject_submission(sub["contribution_id"], review_notes=None)

    def test_reject_sets_status_and_notes(self):
        sub = self._make_sub()
        updated = cc.reject_submission(
            sub["contribution_id"], review_notes="not supported by patch table", reviewer_id="carol"
        )
        self.assertEqual(updated["submission_status"], cc.STATUS_REJECTED)
        self.assertEqual(updated["review_notes"], "not supported by patch table")
        self.assertEqual(updated["reviewer_id"], "carol")

    def test_unknown_submission_review_returns_none(self):
        result = cc.update_review_status("contrib-missing", cc.STATUS_ACCEPTED, review_notes="x")
        self.assertIsNone(result)


class ExportTests(unittest.TestCase):
    """Tests for export behavior (Phase 4)."""

    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False, encoding="utf-8"
        )
        self.tmp.write("{}")
        self.tmp.close()
        cc.SUBMISSIONS_FILE = Path(self.tmp.name)
        self.outdir = tempfile.mkdtemp()

    def tearDown(self):
        Path(self.tmp.name).unlink(missing_ok=True)
        import shutil
        shutil.rmtree(self.outdir, ignore_errors=True)

    def test_export_default_statuses(self):
        cc.create_submission("10001", cc.TYPE_MONSTER_LOCATION, "a")
        cc.create_submission("10002", cc.TYPE_MISSING_ITEM_DROP, "b")
        sub_a = cc.list_submissions()[0]["contribution_id"]
        sub_r = cc.list_submissions()[1]["contribution_id"]
        cc.update_review_status(sub_a, cc.STATUS_UNDER_REVIEW, review_notes="ok", reviewer_id="r")
        cc.update_review_status(sub_a, cc.STATUS_ACCEPTED, review_notes="ok", reviewer_id="r")
        cc.update_review_status(sub_r, cc.STATUS_UNDER_REVIEW, review_notes="no", reviewer_id="r")
        cc.update_review_status(sub_r, cc.STATUS_REJECTED, review_notes="no", reviewer_id="r")
        out_path = Path(self.outdir) / "export.json"
        reviewed = cc.export_reviewed(out_path)
        self.assertEqual(len(reviewed), 2)
        self.assertTrue(out_path.is_file())
        data = json.loads(out_path.read_text(encoding="utf-8"))
        self.assertEqual(data["count"], 2)
        self.assertEqual(data["schema_version"], cc.SCHEMA_VERSION)
        self.assertIn("exported_at", data)
        statuses = {s["submission_status"] for s in data["submissions"]}
        self.assertEqual(statuses, {cc.STATUS_ACCEPTED, cc.STATUS_REJECTED})

    def test_export_custom_statuses(self):
        cc.create_submission("10001", cc.TYPE_MONSTER_LOCATION, "a")
        cc.update_review_status(
            cc.list_submissions()[0]["contribution_id"],
            cc.STATUS_NEEDS_EVIDENCE, review_notes="need more",
        )
        out_path = Path(self.outdir) / "export2.json"
        reviewed = cc.export_reviewed(out_path, statuses=(cc.STATUS_NEEDS_EVIDENCE,))
        self.assertEqual(len(reviewed), 1)
        self.assertEqual(reviewed[0]["submission_status"], cc.STATUS_NEEDS_EVIDENCE)

    def test_export_creates_parent_directory(self):
        cc.create_submission("10001", cc.TYPE_MONSTER_LOCATION, "a")
        out_path = Path(self.outdir) / "nested" / "dir" / "export.json"
        cc.export_reviewed(out_path, statuses=(cc.STATUS_PENDING,))
        self.assertTrue(out_path.is_file())


class SecurityTests(unittest.TestCase):
    """Tests for security measures (Phase 5)."""

    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False, encoding="utf-8"
        )
        self.tmp.write("{}")
        self.tmp.close()
        cc.SUBMISSIONS_FILE = Path(self.tmp.name)

    def tearDown(self):
        Path(self.tmp.name).unlink(missing_ok=True)

    def test_html_escape_prevents_unsafe_rendering(self):
        malicious = "<script>alert('xss')</script>"
        sub = cc.create_submission(
            entity_identifier="10001",
            contribution_type=cc.TYPE_GENERAL_CORRECTION,
            proposed_information=malicious,
            evidence_description=malicious,
        )
        rendered = cc.render_submission_row(sub)
        self.assertNotIn("<script>", rendered)
        self.assertIn("&lt;script&gt;", rendered)

    def test_no_credentials_collected(self):
        sub = cc.create_submission(
            entity_identifier="10001",
            contribution_type=cc.TYPE_GENERAL_CORRECTION,
            proposed_information="info",
        )
        for field in ("password", "email", "username", "token", "credential"):
            self.assertNotIn(field, sub)


if __name__ == "__main__":
    unittest.main()
