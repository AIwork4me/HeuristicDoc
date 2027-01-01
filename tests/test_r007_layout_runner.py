"""Non-model checks for R007-D0 layout runner configuration."""
import unittest

from scripts.r007 import layout_runner


class LayoutRunnerConfig(unittest.TestCase):
    def test_visible_layout_config_matches_r006(self):
        c = layout_runner.PREP_CFG
        self.assertFalse(c["use_chart_recognition"])
        self.assertFalse(c["use_seal_recognition"])
        self.assertTrue(c["use_layout_deform"])
        self.assertTrue(c["merge_layout_blocks"])
        self.assertEqual(c["layout_shape_mode"], "auto")
        self.assertEqual(c["image_labels"], ["image", "header_image", "footer_image", "chart", "seal"])


if __name__ == "__main__":
    unittest.main()
