"""Synthetic tests for R007-A inventory helpers."""
import unittest

from scripts.r007 import inventory


class InventoryTests(unittest.TestCase):
    def test_nested_scopes_and_layout_gate(self):
        def page(cats, layout="single_column"):
            return {"page_info": {"image_path": "synthetic.png", "page_attribute": {"layout": layout}},
                    "layout_dets": [{"category_type": c, "ignore": False} for c in cats]}
        a = inventory.classify_page(page(["text_block"]))
        b = inventory.classify_page(page(["text_block", "page_number"]))
        c = inventory.classify_page(page(["text_block", "page_number", "header"]))
        self.assertEqual(a["qualifies"][0], [True, True, True])
        self.assertEqual(b["qualifies"][0], [False, True, True])
        self.assertEqual(c["qualifies"][0], [False, False, True])
        self.assertEqual(inventory.classify_page(page(["text_block"], "double_column"))["qualifies"][0],
                         [False, False, False])

    def test_ignore_variants_are_separate(self):
        raw = {"page_info": {"image_path": "synthetic.png",
                             "page_attribute": {"layout": "single_column"}},
               "layout_dets": [{"category_type": "text_block", "ignore": False},
                               {"category_type": "table", "ignore": True}]}
        got = inventory.classify_page(raw)
        self.assertEqual(got["qualifies"][0], [False, False, False])
        self.assertEqual(got["qualifies"][1], [True, True, True])
        del raw["layout_dets"][0]["ignore"]
        got2 = inventory.classify_page(raw)
        self.assertEqual(got2["qualifies"][1], [False, False, False])

    def test_nearest_rank_and_percentiles(self):
        self.assertEqual(inventory.nearest_rank([1, 2, 3, 4, 5], .5), 3)
        self.assertEqual(inventory.nearest_rank([1, 2, 3, 4, 5], .95), 5)
        self.assertEqual(inventory.p50_p95([]), (None, None))


if __name__ == "__main__":
    unittest.main()
