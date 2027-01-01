"""Synthetic tests for the R007 pixel student."""
import unittest

from scripts.r007 import student, synthetic


class StudentTests(unittest.TestCase):
    def _case(self, kind, source):
        img, truth = synthetic.make_page(kind, source, 0)
        return img, truth

    def test_clean_body_is_taken_with_ordered_bounded_blocks(self):
        img, truth = self._case("positive", "unit-pos")
        got = student.decide(img)
        self.assertTrue(got["take"], got["reason"])
        self.assertGreater(len(got["blocks"]), 0)
        for i, block in enumerate(got["blocks"]):
            self.assertEqual(block["category"], "text_block")
            self.assertEqual(block["order"], i)
            for x, y in block["polygon"]:
                self.assertTrue(0 <= x <= img.width and 0 <= y <= img.height)

    def test_complex_negative_pages_defer(self):
        for kind in ("double_column", "ruled_table", "title_header_footer", "page_number_trap"):
            img, truth = self._case(kind, "unit-neg-" + kind)
            got = student.decide(img)
            self.assertFalse(got["take"], (kind, got["reason"]))

    def test_naive_baseline_misaccepts_negative(self):
        img, truth = self._case("double_column", "unit-r0")
        self.assertTrue(student.r0_decide(img)["take"])
        self.assertFalse(student.decide(img)["take"])

    def test_m_fit_and_veto_interface(self):
        # Tiny synthetic feature rows only; real fitting is reported separately.
        rows = [
            dict(line_count=10, block_count=4, ink_density=0.05, big_vertical_gaps=0,
                 median_line_height=25, max_line_height=30, left_range=5, right_range=20,
                 first_rel_height=1.0, last_rel_height=1.0, expected_take=True),
            dict(line_count=2, block_count=1, ink_density=0.01, big_vertical_gaps=2,
                 median_line_height=25, max_line_height=30, left_range=5, right_range=20,
                 first_rel_height=1.0, last_rel_height=1.0, expected_take=False),
        ]
        model = student.fit_m(rows)
        score = student.m_score(model, rows[0])
        self.assertIsInstance(score, float)


if __name__ == "__main__":
    unittest.main()
