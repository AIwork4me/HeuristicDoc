"""Synthetic unit checks for the R009 policy and geometry helpers."""
from pathlib import Path
import unittest

from scripts.r009 import policy_s0, policy_v1, policy_v2, policy_open
from scripts.r009.common import sha, text_ok, tight_vertical_box
from scripts.r009.predict import equal_slices

ROOT = Path(__file__).resolve().parents[1]


class PolicyTests(unittest.TestCase):
    def test_s0_is_exact_copy_of_frozen_start(self):
        source = (ROOT / "task/R009/support/policy0.py").read_bytes()
        copy = (ROOT / "scripts/r009/policy_s0.py").read_bytes()
        self.assertEqual(copy, source)
        self.assertEqual(sha(copy), sha(source))

    def test_variants_change_only_confidence_gate(self):
        s0 = (ROOT / "scripts/r009/policy_s0.py").read_text("utf-8")
        v1 = (ROOT / "scripts/r009/policy_v1.py").read_text("utf-8")
        op = (ROOT / "scripts/r009/policy_open.py").read_text("utf-8")
        self.assertEqual(v1, s0.replace("not .97<=p<=1", "not .90<=p<=1"))
        v2 = (ROOT / "scripts/r009/policy_v2.py").read_text("utf-8")
        self.assertEqual(v2, s0.replace("not .97<=p<=1", "not .50<=p<=1"))
        self.assertEqual(op, s0.replace(
            "if type(p) not in (int,float) or not math.isfinite(p) or not .97<=p<=1:\n"
            '            return None,"low_confidence"',
            "if type(p) not in (int,float) or not math.isfinite(p) or not 0<=p<=1:\n"
            '            return None,"invalid_confidence"'))

    def test_decide_low_confidence_and_open(self):
        plan = policy_s0.Plan(((0, 0, 100, 20), (0, 20, 100, 40)), "propose")
        decoded = [("abc", 0.90), ("def", 0.95)]
        self.assertEqual(policy_s0.decide(plan, decoded), (None, "low_confidence"))
        self.assertEqual(policy_v1.decide(plan, decoded)[0], "abc def")
        self.assertEqual(policy_v2.decide(plan, decoded)[0], "abc def")
        self.assertEqual(policy_open.decide(plan, decoded)[0], "abc def")
        # Hard checks remain active in the open variant.
        bad = policy_open.decide(plan, [("a=b", 0.99), ("def", 0.99)])
        self.assertEqual(bad, (None, "math_or_structure"))

    def test_equal_slices_uses_pixel_bands(self):
        w, h = 80, 40
        pixels = bytes(20 if (8 <= y < 16 or 24 <= y < 32) else 255
                       for y in range(h) for _ in range(w))
        box = equal_slices(pixels, w, h)
        self.assertEqual(len(box), 2)
        self.assertEqual(box[0], (0, 0, 80, 20))
        self.assertEqual(box[1], (0, 20, 80, 40))
        self.assertIsNone(equal_slices(bytes([255]) * w * h, w, h))
        self.assertEqual(tight_vertical_box(pixels, w, h, (0, 0, w, 40)), (0, 5, w, 35))

    def test_text_ok(self):
        self.assertTrue(text_ok("净重 3.0 kg"))
        for bad in (None, "", "   ", "a\x00b", "a\ufffdb", 3):
            self.assertFalse(text_ok(bad))


if __name__ == "__main__":
    unittest.main()
