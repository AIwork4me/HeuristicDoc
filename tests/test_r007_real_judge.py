"""Synthetic tests for R007-C evaluator helpers."""
import unittest

from scripts.r007 import real_judge


class RealJudgeTests(unittest.TestCase):
    def test_scope_and_strict_match(self):
        row = {"page_info": {"page_attribute": {"layout": "single_column"}},
               "layout_dets": [{"category_type": "text_block", "ignore": False}]}
        self.assertTrue(real_judge.raw_a_scope(row))
        poly = [[0, 0], [10, 0], [10, 10], [0, 10]]
        gt = [{"category_type": "text_block", "ignore": False, "poly": poly}]
        pred = {"take": True, "blocks": [{"category": "text_block", "order": 0, "polygon": poly}]}
        ok, why = real_judge.strict_matches(pred, gt)
        self.assertTrue(ok, why)
        pred2 = {"take": True, "blocks": [{"category": "text_block", "order": 0, "polygon": [[0, 0], [2, 0], [2, 2], [0, 2]]}]}
        ok2, why2 = real_judge.strict_matches(pred2, gt)
        self.assertFalse(ok2)


if __name__ == "__main__":
    unittest.main()
