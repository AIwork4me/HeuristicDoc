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

    def _moved_case(self, seed, c1, c2):
        spec = tsim.Spec("mixed_lang",
                         [tsim.Column("name", "Material", lang="en"), tsim.Column("int", "Qty"),
                          tsim.Column("dec", "Price", width=1.6), tsim.Column("unit", "Unit")],
                         4, border="none", lang="en")
        img, gt = tsim.render(spec, random.Random(seed))
        M_gt = faults.to_dense(gt["grid"])
        M_in, _ = faults.inject(M_gt, random.Random(seed), forced=[("wrong_header",
                               {"c1": c1, "c2": c2, "n_header": 1})])
        return otsl.to_otsl(faults.anchors(M_in)), _png(img), M_in, M_gt

    def test_fv_accept_numeric_text_move_and_negative_proposal(self):
        from PIL import Image
        from scripts.r006 import glyph_backend as gb
        text, png, M_in, M_gt = self._moved_case(50, 1, 2)
        p2 = table_arms.run_arm("P2", text, png)
        self.assertTrue(p2["changed"])
        for arm in ("F", "V", "F+recheck", "V0"):
            rec = table_arms.run_arm(arm, text, png)
            self.assertTrue(rec["changed"], (arm, rec["reject_reason"]))
            self.assertTrue(rec["glyph_checks"]["ok"], arm)
            self.assertEqual(rec["output_otsl"], p2["output_otsl"], arm)
        N = J.dense_from_grid(otsl.from_otsl(p2["output_otsl"])["grid"])
        ctx = pixels.analyse(Image.open(io.BytesIO(png)), target_rows=len(M_in))
        moves = table_arms._moved_cells(M_in, N)
        self.assertEqual(len(moves), 1)
        bad = copy.deepcopy(moves[0])
        bad["texts"] = list(reversed(bad["texts"]))
        segs = [table_arms._cell_segment(ctx, bad["row"], k) for k in bad["nonempty_indices"]]
        bank = gb.get_bank()
        self.assertFalse(table_arms._verify_free(bad, segs, bank, table_arms.GLYPH_PARAMS)[0])
        self.assertFalse(table_arms._verify_v(bad, segs, bank, table_arms.GLYPH_PARAMS)[0])

    def test_fv_reject_unsupported_chars(self):
        text, png, M_in, M_gt = self._moved_case(0, 0, 1)
        for arm in ("F", "V", "F+recheck", "V0"):
            rec = table_arms.run_arm(arm, text, png)
            self.assertFalse(rec["changed"])
            self.assertEqual(rec["reject_reason"], "glyph:unsupported_chars", arm)

    def test_recheck_branch_executes_at_most_once(self):
        from PIL import Image
        from scripts.r006 import glyph_backend as gb
        text, png, M_in, M_gt = self._moved_case(50, 1, 2)
        p2 = table_arms.run_arm("P2", text, png)
        N = J.dense_from_grid(otsl.from_otsl(p2["output_otsl"])["grid"])
        ctx = pixels.analyse(Image.open(io.BytesIO(png)), target_rows=len(M_in))
        ok, reasons, recovered, details = table_arms._verify_moves(
            M_in, N, ctx, gb.get_bank(), "constrained", True, {"min_mean_similarity": 1.1})
        self.assertFalse(ok)
        self.assertFalse(recovered)
        self.assertTrue(details[0]["recheck"]["used"])
        self.assertIn("low_mean_similarity", details[0]["recheck"]["first_reasons"])

    def test_d_unique_proposal_and_clean_unsupported_rejection(self):
        text, png, M_in, M_gt = self._moved_case(50, 1, 2)
        d = table_arms.run_arm("D", text, png)
        p2 = table_arms.run_arm("P2", text, png)
        self.assertTrue(d["changed"])
        self.assertEqual(len(d["decision"]["accepted"]), 1)
        self.assertEqual(d["output_otsl"], p2["output_otsl"])
        clean_text, clean_png, _min, _mgt = _case(fault=False)
        self.assertFalse(table_arms.run_arm("D", clean_text, clean_png)["changed"])
        unsupported_text, unsupported_png, _min, _mgt = self._moved_case(0, 0, 1)
        self.assertFalse(table_arms.run_arm("D", unsupported_text, unsupported_png)["changed"])


if __name__ == "__main__":
    unittest.main()
