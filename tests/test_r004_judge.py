"""R004 judge · oracle acceptance, deliberate-error detection, anti-empty, GT quality, buckets.

All GT pages are built in memory through scripts.r004.sim.build (no locked directory is read).
"""
import json
import unittest

from scripts.r004 import judge as J
from scripts.r004 import sim

CASES = [("smoke", c, "S0") for c in sim.CATEGORIES] + [("dev", c, s) for c in sim.CATEGORIES for s in ("D2", "D3", "D4")]


def gt_of(split, cat, src):
    doc, ordered, relations = sim.build(split, cat, src)
    img, boxes, cells, _cell = sim.render(doc)
    ref = sim.reference(doc, ordered, relations, boxes, cells, _cell)
    gt = {"schema": sim.SCHEMA, "split": split, "category": cat, "source": src, "family": doc.family,
          "canvas": {"width": img.size[0], "height": img.size[1]}, "font": sim.font_record("".join(n["text"] for n in doc.nodes)),
          **ref}
    return gt


def has_minus(gt):
    return any(a["minor"] < 0 for a in gt["amounts"].values())


class JudgeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.gts = [(split, cat, src, gt_of(split, cat, src)) for split, cat, src in CASES]

    def test_oracle_output_is_all_correct_on_every_page(self):
        bad = []
        for split, cat, src, gt in self.gts:
            v = J.evaluate(gt, J.oracle_output(gt))
            if not v["all_correct"]:
                bad.append((split, cat, src, v["errors"]))
        self.assertEqual(bad, [], json.dumps(bad, ensure_ascii=False, default=str)[:2000])

    def test_oracle_with_variant_coordinates_is_all_correct(self):
        for split, cat, src, gt in self.gts:
            for v in ("pad_left_10pct", "scale_75pct", "rotate_1.5deg"):
                spec = sim.variant_specs(gt["canvas"]["width"], gt["canvas"]["height"])[v]
                inv = sim.inverse(spec["M"])
                out = J.oracle_output(gt, inverse=inv)          # boxes projected into variant space
                verdict = J.evaluate(gt, out, inverse=inv)       # judge projects them back
                self.assertTrue(verdict["all_correct"], (split, cat, src, v, verdict["errors"]))

    def test_every_deliberate_error_is_detected(self):
        need = {"drop_minus": has_minus, "decimal_shift": lambda g: any("." in n["text"] for n in g["nodes"]),
                "wrong_unit": lambda g: any("元" in n["text"] for n in g["nodes"]),
                "header_cross_bind": lambda g: bool(g.get("table")), "cross_column_order": lambda g: len(g["reading_order"]) >= 2,
                "drop_last_para": lambda g: any(n["type"] == "para" for n in g["nodes"]),
                "drop_image": lambda g: bool(g.get("image")), "wrong_image_bind": lambda g: bool(g.get("image"))}
        detected, injected = {}, {}
        for fault, applies in need.items():
            d = n = 0
            for split, cat, src, gt in self.gts:
                if not applies(gt):
                    continue
                out = J.inject(J.oracle_output(gt), fault, gt=gt)
                if out == J.oracle_output(gt):
                    continue                                      # nothing to inject on this page
                n += 1
                if not J.evaluate(gt, out)["all_correct"]:
                    d += 1
            detected[fault], injected[fault] = d, n
        self.assertEqual(detected, injected, f"injected {injected} detected {detected}")
        for fault in need:
            self.assertGreater(injected[fault], 0, fault)

    def test_anti_empty_outputs_never_pass(self):
        for split, cat, src, gt in self.gts:
            oracle = J.oracle_output(gt)
            for fault in ("blank", "constant"):
                self.assertFalse(J.evaluate(gt, J.inject(oracle, fault))["all_correct"], (cat, fault))
            self.assertFalse(J.evaluate(gt, J.inject(oracle, "copy_previous", previous_md="## 别的页\n\n无关正文。\n"))["all_correct"])
            self.assertFalse(J.evaluate(gt, J.inject(oracle, "mismatched_page", gt=gt))["all_correct"])
            # A stable but wrong answer repeated twice is still wrong: stability is not correctness.
            v1 = J.evaluate(gt, J.inject(oracle, "constant"))
            v2 = J.evaluate(gt, J.inject(oracle, "constant"))
            self.assertEqual(v1["all_correct"], v2["all_correct"])
            self.assertFalse(v1["all_correct"])

    def test_alignment_never_uses_content_to_pick_a_block(self):
        gt = gt_of("dev", "single_column", "D2")
        out = J.oracle_output(gt)
        # Give every block the GT text of a different node: geometry alone must decide the pairing.
        shifted = [dict(b, content=out["blocks"][(i + 1) % len(out["blocks"])]["content"]) for i, b in enumerate(out["blocks"])]
        al = J.align(gt["nodes"], shifted)
        al0 = J.align(gt["nodes"], out["blocks"])
        self.assertEqual([(g, b) for g, b, _ in al["matches"]], [(g, b) for g, b, _ in al0["matches"]])
        v = J.evaluate(gt, {"blocks": shifted, "markdown": out["markdown"]})
        self.assertFalse(v["all_correct"])
        self.assertTrue(v["errors"]["text"])

    def test_category_change_and_missing_block_are_counted(self):
        gt = gt_of("dev", "twocol_span_title", "D3")
        out = J.oracle_output(gt)
        relabelled = [dict(b) for b in out["blocks"]]
        relabelled[0]["label"] = "text"                    # title detected as text: class change
        v = J.evaluate(gt, {"blocks": relabelled, "markdown": out["markdown"]})
        self.assertFalse(v["all_correct"])
        dropped = out["blocks"][1:]                         # one block never detected
        v = J.evaluate(gt, {"blocks": dropped, "markdown": out["markdown"]})
        self.assertFalse(v["all_correct"])
        self.assertEqual(len(v["errors"]["missing"]), 1)

    def test_annotation_recovery_and_qc_find_no_defects(self):
        bad = []
        for split, cat, src, gt in self.gts:
            rec = J.recover(gt)
            qc = J.qc_gt(gt)
            if rec["problems"] or qc:
                bad.append((split, cat, src, rec["problems"], qc))
        self.assertEqual(bad, [], json.dumps(bad, ensure_ascii=False)[:2000])

    def test_qc_detects_broken_annotations(self):
        gt = json.loads(json.dumps(gt_of("dev", "table_bordered_merged_header", "D2"), ensure_ascii=False))
        gt["table"]["sum_minor"] += 100
        self.assertIn("sum_minor_mismatch", J.qc_gt(gt))
        gt2 = json.loads(json.dumps(gt_of("dev", "single_column", "D2"), ensure_ascii=False))
        gt2["nodes"][0]["bbox"] = [-5, -5, 900, 60]
        self.assertTrue(any(p.startswith("out_of_bounds") for p in J.qc_gt(gt2)))
        gt3 = json.loads(json.dumps(gt_of("dev", "single_column", "D2"), ensure_ascii=False))
        gt3["order_relations"] = gt3["order_relations"] + [[gt3["reading_order"][-1], gt3["reading_order"][0]]]
        self.assertIn("order_cycle", J.recover(gt3)["problems"])
        gt4 = json.loads(json.dumps(gt_of("dev", "table_bordered_merged_header", "D2"), ensure_ascii=False))
        gt4["table"]["cells"] = [c for c in gt4["table"]["cells"] if not (c["row"] == 3 and c["col"] == 2)]
        self.assertTrue(any("hole_or_overlap" in p for p in J.qc_gt(gt4)))

    def test_short_text_has_a_tight_box_not_the_cell_width(self):
        """A title in a full-width cell must carry its ink box (what a detector reports), not the cell."""
        gt = gt_of("dev", "single_column", "D2")
        title = next(n for n in gt["nodes"] if n["type"] == "title")
        self.assertLess(title["bbox"][2] - title["bbox"][0], 0.6 * (title["cell_bbox"][2] - title["cell_bbox"][0]))
        self.assertEqual(J.qc_gt(gt), [])
        broken = json.loads(json.dumps(gt, ensure_ascii=False))
        broken["nodes"][0]["bbox"] = list(broken["nodes"][0]["cell_bbox"])
        broken["nodes"][0]["bbox"][2] += 50
        self.assertTrue(any(p.startswith("bbox_outside_cell") for p in J.qc_gt(broken)))

    def test_sign_and_sum_linkage_follow_example_json(self):
        ex = {"table": {"headers": ["项目", "金额（元）"], "rows": [
            {"id": "item_1", "name": "服务费", "minor": 1250, "visible": "12.50"},
            {"id": "item_2", "name": "运费", "minor": 2000, "visible": "20.00"}],
            "sum_minor": 3250, "sum_text": "32.50"}}
        self.assertEqual(J.amounts("服务费 12.50 元，运费 20.00 元，合计 32.50 元。"),
                         [("+", "12.50", "元"), ("+", "20.00", "元"), ("+", "32.50", "元")])
        neg = J.inject({"blocks": [{"label": "text", "bbox": [0, 0, 10, 10], "content": "−12.50 元", "order": 1}], "markdown": "−12.50 元"},
                       "drop_minus")
        self.assertEqual(J.amounts(neg["blocks"][0]["content"]), [("+", "12.50", "元")])
        self.assertEqual(ex["table"]["rows"][0]["minor"] + ex["table"]["rows"][1]["minor"], ex["table"]["sum_minor"])

    def test_paired_buckets_are_mutually_exclusive_and_sum(self):
        def V(ok, status="ok", err=None):
            return {"all_correct": ok, "status": status, "errors": err or {}}
        a = [V(True), V(False, err={"x": 1}), V(False, err={"y": 1}), V(False, err={"z": 1}), V(False)]
        b = [V(True), V(True), V(False, err={"y": 1}), V(False, err={"w": 1}), V("x" == "x" and False, status="blank_output")]
        buckets = J.paired(a, b)
        self.assertEqual((buckets["unchanged"], buckets["wrong_to_right"], buckets["wrong_to_other_wrong"], buckets["unknown"]),
                         (2, 1, 1, 1))
        self.assertEqual(buckets["total"], 5)
        cp = J.cross_perturbation([V(True), V(True), V(False), V(False), V(True)],
                                  [V(True), V(False), V(True), V(False), V("x", status="blank_output")])
        self.assertEqual(cp, {"both_right": 1, "orig_only": 1, "variant_only": 1, "both_wrong": 1, "unknown": 1})

    def test_cross_set_flags_same_pixels_with_conflicting_gt(self):
        rows = [{"image": "a.png", "image_sha256": "p1", "gt_sha256": "g1", "layout_signature": "s1", "content_sha256": "c1", "split": "dev", "source": "D2", "category": "x", "variant": "orig"},
                {"image": "b.png", "image_sha256": "p1", "gt_sha256": "g2", "layout_signature": "s1", "content_sha256": "c2", "split": "reserve", "source": "R1", "category": "x", "variant": "orig"}]
        flags = J.cross_set(rows)
        self.assertEqual(len(flags["same_pixels_conflicting_gt"]), 1)
        self.assertEqual(len(flags["near_duplicate_across_splits"]), 1)

    def test_table_topology_parser(self):
        md = "<table><tr><td colspan=\"2\">A</td><td colspan=\"2\">B</td></tr><tr><td>a</td><td>b</td><td>c</td><td>d</td></tr></table>"
        rows = J.parse_html_table(md)
        self.assertEqual(J.table_topology(rows), (2, 4, ((0, 0, 2), (0, 2, 2))))

    def test_formula_symbol_extraction(self):
        self.assertIn("\\frac", J.formula_symbols(r"\frac{-b \pm \sqrt{b^2 - 4ac}}{2a}"))
        self.assertIn("^", J.formula_symbols(r"x^2"))
        self.assertIn("_", J.formula_symbols(r"a_1"))
        self.assertEqual(J.formula_symbols("plain text"), [])


if __name__ == "__main__":
    unittest.main()


class JudgeNormalisationTests(unittest.TestCase):
    """Locks the judge fixes found while judging the sealed capture."""

    def test_unicode_minus_is_a_sign_and_a_dropped_minus_is_detected_by_key_field(self):
        self.assertEqual(J.amounts("本项 −12.50 元，合计 −3.00 元"), [("-", "12.50", "元"), ("-", "3.00", "元")])
        self.assertEqual(J.amounts("本项 -12.50 元"), [("-", "12.50", "元")])             # ASCII hyphen is the same sign
        self.assertNotEqual(J.amounts("−12.50 元"), J.amounts("12.50 元"))                 # dropped minus ≠ original
        self.assertEqual(J.amounts("金额为 5455.09 m³。"), J.amounts("金额为 5455.09  $ m^{3} $。"))

    def test_inline_math_and_unit_spacing_are_representation_only(self):
        self.assertEqual(J.norm("金额为 5455.09 m³。"), J.norm("金额为 5455.09  $ m^{3} $。"))
        self.assertEqual(J.norm("湿度保持在 1590% 左右"), J.norm("湿度保持在 1590 % 左右"))
        self.assertNotEqual(J.norm("金额为 5455.09 元"), J.norm("金额为 5455.10 元"))     # a digit change is still an error
        self.assertNotEqual(J.norm("a^2"), J.norm("a^3"))
        self.assertEqual(J.norm("x^2"), J.norm("x²"))

    def test_raw_text_standard_is_reported_separately(self):
        gt = gt_of("dev", "single_column", "D2")
        out = J.oracle_output(gt)
        out["blocks"][1]["content"] = out["blocks"][1]["content"].replace(" ", "  ", 1)   # bytes differ, semantics same
        v = J.evaluate(gt, out)
        self.assertTrue(v["all_correct"])
        self.assertEqual(v["raw_text"]["identical"], v["raw_text"]["compared"] - 1)

    def test_vision_footnote_matches_footnote(self):
        gt = gt_of("dev", "numeric_right_aligned", "D2")
        out = J.oracle_output(gt)
        for b in out["blocks"]:
            if b["label"] == "footnote":
                b["label"] = "vision_footnote"                                           # the pipeline's name for it
        self.assertTrue(J.evaluate(gt, out)["all_correct"])

    def test_dev_dialogue_speaker_label_has_a_tight_box(self):
        gt = gt_of("dev", "dialogue", "D4")
        spk = [n for n in gt["nodes"] if n["type"] == "speaker"]
        for n in spk:
            self.assertLess(n["bbox"][2] - n["bbox"][0], 0.3 * (n["cell_bbox"][2] - n["cell_bbox"][0]))
