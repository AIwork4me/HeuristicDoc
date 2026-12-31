"""Synthetic tests for R006 P0/P2/A/B table arms (no real data or model)."""
import copy
import io
import random
import unittest

from scripts.r005 import faults, otsl, pixels, repair, tsim, judge as J
from scripts.r006 import table_arms


def _png(img):
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _case(fault=False):
    cols = [tsim.Column("name", "材料"), tsim.Column("dec", "单价", width=1.6),
            tsim.Column("int", "库存", width=1.6), tsim.Column("unit", "单位")]
    spec = tsim.Spec("borderless_right_numeric", cols, 4, border="header_line")
    rng = random.Random(42)
    img, gt = tsim.render(spec, rng)
    M_gt = faults.to_dense(gt["grid"])
    M_in = M_gt
    if fault:
        M_in, _ = faults.inject(M_gt, rng, forced=[("phantom_col", {"k": 2, "header": "stretch_last", "n_header": 1})])
    return otsl.to_otsl(faults.anchors(M_in)), _png(img), M_in, M_gt


class Arms(unittest.TestCase):
    def test_phantom_repair_p2_a_b_and_p0_identity(self):
        text, png, M_in, M_gt = _case(fault=True)
        p0 = table_arms.run_arm("P0", text, png)
        self.assertFalse(p0["changed"])
        self.assertEqual(p0["output_otsl"], text)
        p2 = table_arms.run_arm("P2", text, png)
        a = table_arms.run_arm("A", text, png)
        b = table_arms.run_arm("B", text, png)
        self.assertTrue(p2["changed"])
        self.assertIsNone(p2["exception"])
        self.assertEqual(a["changed"], p2["changed"])
        self.assertEqual(a["output_otsl"], p2["output_otsl"])
        self.assertTrue(b["changed"])
        self.assertEqual(b["output_otsl"], p2["output_otsl"])
        M_out = J.dense_from_grid(otsl.from_otsl(p2["output_otsl"])["grid"])
        self.assertTrue(J.structure_exact(M_out, M_gt))
        self.assertEqual(faults.text_units(M_in), faults.text_units(M_out))
        self.assertEqual(b["b_checks"], {"ok": True, "reasons": []})

    def test_clean_table_is_unchanged_by_all_arms(self):
        text, png, M_in, M_gt = _case(fault=False)
        for arm in ("P0", "P2", "A", "B"):
            record = table_arms.run_arm(arm, text, png)
            self.assertFalse(record["changed"], arm)
            self.assertEqual(record["output_otsl"], text, arm)

    def test_b_rejects_changed_text_and_arm_errors_return_original(self):
        text, png, M_in, M_gt = _case(fault=False)
        from PIL import Image
        ctx = pixels.analyse(Image.open(io.BytesIO(png)), target_rows=len(M_in))
        N = copy.deepcopy(M_in)
        cell = next(c for row in N for c in row if c and c.get("text"))
        cell["text"] = cell["text"] + "X"
        ok, reasons = table_arms.b_checks(M_in, N, ctx)
        self.assertFalse(ok)
        self.assertIn("text_units", reasons)
        bad = table_arms.run_arm("P2", "not-an-otsl-table", b"not-a-png")
        self.assertFalse(bad["changed"])
        self.assertEqual(bad["output_otsl"], "not-an-otsl-table")
        self.assertIsNotNone(bad["exception"])


if __name__ == "__main__":
    unittest.main()
