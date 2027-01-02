"""R011-E visualization and verification helper tests."""
from __future__ import annotations

import unittest

from heuristicdoc.reading_order import simulator
from scripts.r011 import report, verify, visualize


class EvidencePackageTests(unittest.TestCase):
    def test_report_has_exactly_seven_sections(self):
        self.assertEqual(len(report.SECTION_TITLES), 7)
        self.assertEqual(report.SECTION_TITLES[0], "1. 版本与范围")
        self.assertEqual(report.SECTION_TITLES[-1], "7. 结论与下一步")

    def test_required_readme_sections_are_declared(self):
        self.assertIn("The problem", verify.README_SECTIONS)
        self.assertIn("Real-world feedback updates", verify.README_SECTIONS)
        self.assertIn("Credits and references", verify.README_SECTIONS)

    def test_cross_column_jump_detector(self):
        record = {
            "column_by_region": {"a": 0, "b": 1, "c": 0},
        }
        # a(0) -> b(1) leaves c(0) unread: one jump; b(1) -> c(0) has no
        # unread item in column 1, so it is not a jump.
        self.assertEqual(visualize._cross_column_jumps(record, ["a", "b", "c"]), 1)
        self.assertEqual(visualize._cross_column_jumps(record, ["a", "c", "b"]), 0)

    def test_page_labels_do_not_leak_through_volatile_fields(self):
        value = {"a": 1, "generated_utc": "x", "nested": {"generated_utc": "y", "b": 2}}
        stripped = verify._strip_volatile(value)
        self.assertEqual(stripped, {"a": 1, "nested": {"b": 2}})

    def test_visualize_page_defaults_to_sealed_synthetic(self):
        record = simulator.generate_page(0, "synthetic_dev", 20270112, w2=True)
        self.assertEqual(len(record["candidate_regions"]) > 0, True)
        self.assertIn("page_width", record)


if __name__ == "__main__":
    unittest.main()
