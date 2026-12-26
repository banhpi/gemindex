import hashlib
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from monster_location_evidence_queue import validate_queue


def task(task_id="MONSTER-1", task_type="MONSTER_VERIFICATION", priority="HIGH", status="OPEN"):
    subject = {"MONSTER_INDEX": 1} if task_type == "MONSTER_VERIFICATION" else {"WORLD_KEY": "WORLD_TEST"}
    return {
        "task_id": task_id,
        "task_type": task_type,
        "priority": priority,
        "status": status,
        "subject": subject,
        "known_references": ["source.json"],
        "candidate_relationships": [],
        "impact": {"score": 10 if priority == "HIGH" else 1},
    }


class EvidenceQueueTests(unittest.TestCase):
    def test_valid_queue_has_priority_order(self):
        queue = {"tasks": [task("HIGH", priority="HIGH"), task("LOW", priority="LOW")], "source_snapshot": []}
        self.assertEqual(validate_queue(queue), [])

    def test_duplicate_task_ids_are_rejected(self):
        queue = {"tasks": [task(), task()], "source_snapshot": []}
        self.assertIn("duplicate task IDs", validate_queue(queue))

    def test_missing_identifiers_and_sources_are_rejected(self):
        bad = task()
        bad["subject"] = {}
        bad["known_references"] = []
        errors = validate_queue({"tasks": [bad], "source_snapshot": []})
        self.assertTrue(any("missing monster identifier" in error for error in errors))
        self.assertTrue(any("missing source references" in error for error in errors))

    def test_map_task_can_have_no_monster_association(self):
        queue = {"tasks": [task("MAP-WORLD_TEST", task_type="MAP_VERIFICATION")], "source_snapshot": []}
        self.assertEqual(validate_queue(queue), [])

    def test_screenshot_candidates_are_not_required_to_be_resolved(self):
        screenshot = task("SCREENSHOT-test-01", task_type="SCREENSHOT_IDENTITY_RESOLUTION")
        screenshot["subject"] = {"observed_monster_label": "Unknown", "WORLD_KEY": "WORLD_TEST"}
        screenshot["candidate_relationships"] = [{"MONSTER_INDEX": 10, "status": "CANDIDATE"}, {"MONSTER_INDEX": 11, "status": "CANDIDATE"}]
        self.assertEqual(validate_queue({"tasks": [screenshot], "source_snapshot": []}), [])

    def test_conflicting_evidence_cannot_be_marked_verified(self):
        item = task(status="VERIFIED")
        item["conflicting_evidence"] = [{"source": "a"}, {"source": "b"}]
        # The queue validator must reject an explicitly conflicting verified task.
        self.assertTrue(any("conflicting evidence marked VERIFIED" in error for error in validate_queue({"tasks": [item], "source_snapshot": []})))

    def test_source_changes_are_detected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "source.json"
            source.write_text("original", encoding="utf-8")
            digest = hashlib.sha256(source.read_bytes()).hexdigest()
            queue = {"tasks": [], "source_snapshot": [{"path": "source.json", "sha256": digest}]}
            source.write_text("changed", encoding="utf-8")
            self.assertTrue(any("unexpected source change" in error for error in validate_queue(queue, root)))


if __name__ == "__main__":
    unittest.main()
