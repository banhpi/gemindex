import unittest

from validate_gem_index import canonical_id, composite_check, id_check


class IdentifierValidationTests(unittest.TestCase):
    def test_canonical_id_accepts_numeric_strings_but_not_booleans(self):
        self.assertEqual(canonical_id("4010210002"), 4010210002)
        self.assertIsNone(canonical_id(True))
        self.assertIsNone(canonical_id("not-an-id"))

    def test_duplicate_and_conflicting_ids_are_reported(self):
        result = id_check(
            "ITEM_INDEX",
            [{"id": 1, "name": "A"}, {"id": 1, "name": "B"}],
            ("id",),
        )
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["duplicate_ids"], [1])
        self.assertEqual(result["conflicting_ids"], [1])

    def test_partial_empty_domain_is_not_testable(self):
        result = id_check("CHARACTER_INDEX", [], ("CHARACTER_INDEX",))
        self.assertEqual(result["status"], "NOT_TESTABLE")

    def test_null_composite_fields_are_not_testable(self):
        result = composite_check(
            "Item set key",
            [{"set_index": None, "set_key": None}],
            ("set_index", "set_key"),
        )
        self.assertEqual(result["status"], "NOT_TESTABLE")


if __name__ == "__main__":
    unittest.main()
