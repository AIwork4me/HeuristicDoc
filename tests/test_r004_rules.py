"""R004 rules and experiments · P0/P1 on self-made blocks, guarded E3, verify-first replay entry.

PaddleX is required for the real assembly; those tests skip when it is not importable. The
verify-first replay tests build a sealed synthetic trace through the R003 test helper and damage
it with the R003 tamper tool, so no local run directory is read.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.r004 import judge as J
from scripts.r004 import rules
from scripts.r004 import sim

try:
    import paddlex  # noqa: F401
    HAVE_PADDLEX = True
except Exception:  # pragma: no cover
    HAVE_PADDLEX = False

ROOT = Path(__file__).resolve().parents[1]


def gt_of(split, cat, src):
    doc, ordered, relations = sim.build(split, cat, src)
    img, boxes, cells, _cell = sim.render(doc)
    return {"schema": sim.SCHEMA, "split": split, "category": cat, "source": src, "family": doc.family,
            "canvas": {"width": img.size[0], "height": img.size[1]}, "font": sim.font_record("".join(n["text"] for n in doc.nodes)),
            **sim.reference(doc, ordered, relations, boxes, cells, _cell)}


def box(x1, y1, x2, y2, label="text"):
    return {"label": label, "bbox": [x1, y1, x2, y2], "content": ""}


class RuleUnitTests(unittest.TestCase):
    def test_p0_is_identity_and_rules_return_permutations(self):
        blocks = [box(0, 0, 10, 10), box(0, 20, 10, 30), box(100, 0, 110, 10)]
        self.assertEqual(rules.apply("P0", blocks), blocks)
        for rule in ("P0", "P1"):
            perm = rules.RULES[rule](blocks) if rule == "P0" else rules.RULES[rule](blocks, 1000)
            self.assertEqual(sorted(perm), [0, 1, 2])

    def test_p1_two_columns_with_spanning_title(self):
        blocks = [box(0, 0, 800, 50, "paragraph_title"),        # spanning title = separator
                  box(0, 100, 370, 140), box(420, 100, 780, 140),  # row 1: left, right (gutter 50 / 800)
                  box(0, 200, 370, 240), box(420, 200, 780, 240)]  # row 2: left, right
        out = rules.apply("P1", blocks, 800)
        self.assertEqual([b["bbox"][1] for b in out], [0, 100, 200, 100, 200])   # title, L1, L2, R1, R2
        self.assertEqual([b["bbox"][0] for b in out], [0, 0, 0, 420, 420])

    def test_p1_single_column_unchanged(self):
        blocks = [box(0, 0, 800, 50, "paragraph_title")] + [box(0, 100 * i, 800, 100 * i + 40) for i in range(1, 4)]
        self.assertEqual(rules.apply("P1", blocks, 800), blocks)

    def test_p1_breaks_side_by_side_bubbles_with_wide_gap(self):
        # Predicted failure: alternating turns that are not columns but have a wide horizontal gap.
        blocks = [box(0, 0, 780, 50, "paragraph_title"),
                  box(0, 100, 300, 180), box(480, 200, 780, 280), box(0, 300, 300, 380), box(480, 400, 780, 480)]
        out = rules.apply("P1", blocks, 780)
        ys = [b["bbox"][1] for b in out]
        self.assertNotEqual(ys, sorted(ys))                 # P1 groups the left turns before the right turns
        self.assertEqual(ys, [0, 100, 300, 200, 400])

    def test_p1_only_reorders_ordered_labels(self):
        blocks = [box(0, 0, 370, 40), box(0, 500, 370, 520, "footer"), box(420, 0, 780, 40), box(0, 100, 370, 140)]
        out = rules.apply("P1", blocks, 800)
        self.assertEqual(out[1]["label"], "footer")          # the footer keeps its slot
        self.assertEqual([b["bbox"] for b in out if b["label"] == "text"], [[0, 0, 370, 40], [0, 100, 370, 140], [420, 0, 780, 40]])


@unittest.skipUnless(HAVE_PADDLEX, "PaddleX required for the real assembly")
class SelfMadeTests(unittest.TestCase):
    def test_p0_reproduces_gt_on_reading_order_detector(self):
        for cat in sim.CATEGORIES:
            gt = gt_of("smoke", cat, "S0")
            v, md, res = self.run_rule(gt, "P0", "gt")
            self.assertTrue(v["all_correct"], (cat, v["errors"]))

    def test_p1_fixes_ysorted_two_column_and_is_noop_elsewhere(self):
        for cat in sim.CATEGORIES:
            gt = gt_of("dev", cat, "D2")
            v0, _, _ = self.run_rule(gt, "P0", "ysorted")
            v1, _, _ = self.run_rule(gt, "P1", "ysorted")
            if cat == "twocol_span_title":
                self.assertFalse(v0["all_correct"]); self.assertTrue(v0["errors"]["order"]["inversions"] > 0)
                self.assertTrue(v1["all_correct"], v1["errors"])
            else:
                self.assertEqual(v1["errors"]["order"]["inversions"], v0["errors"]["order"]["inversions"], cat)

    def test_p1_never_moves_blocks_when_the_detector_is_already_right(self):
        for cat in sim.CATEGORIES:
            for src in ("D2", "D3"):
                gt = gt_of("dev", cat, src)
                v1, _, _ = self.run_rule(gt, "P1", "gt")
                self.assertTrue(v1["all_correct"], (cat, src, v1["errors"]))

    def test_e1_order_oracle_on_self_made_blocks(self):
        gt = gt_of("dev", "twocol_span_title", "D3")
        from scripts.r004 import experiments as X
        v = X.e1_selfmade(gt, "ysorted")
        self.assertTrue(v["all_correct"])
        self.assertEqual(v["errors"]["order"]["inversions"], 0)

    def test_rule_reads_geometry_only(self):
        from scripts.r004 import experiments as X
        gt = gt_of("dev", "twocol_span_title", "D2")
        blocks = X.blocks_from_gt(gt, "ysorted")
        blinded = [dict(b, content="", id=None) for b in blocks]           # no text, no identity
        a = rules.apply("P1", blocks, 1000)
        b = rules.apply("P1", blinded, 1000)
        self.assertEqual([x["bbox"] for x in a], [x["bbox"] for x in b])   # same permutation
        self.assertNotEqual([x["bbox"] for x in a], [x["bbox"] for x in blocks])

    @staticmethod
    def run_rule(gt, rule, mode):
        from scripts.r004 import experiments as X
        return X.run_selfmade(gt, rule, mode)


class ReplayEntryTests(unittest.TestCase):
    """A damaged trajectory must be refused before any parsing, through the normal replay entry."""

    def setUp(self):
        from tests.test_r003_trace import build_run
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.run = self.root / "run"
        build_run(self.run)                                   # one healthy page + one failing at response

    def entry(self, run_dir):
        from scripts.r004 import experiments as X
        X.PREPARE_CALLS["count"] = 0
        out = self.root / "out"
        try:
            X.replay_entry(run_dir, out, "assembly")
            return None, X.PREPARE_CALLS["count"]
        except X.DamagedTrace as exc:
            return exc.problems, X.PREPARE_CALLS["count"]

    def test_healthy_trace_is_prepared(self):
        problems, calls = self.entry(self.run)
        self.assertIsNone(problems)
        self.assertEqual(calls, 1)

    def test_every_r003_damage_is_refused_before_parsing(self):
        from scripts.r003.tamper import damage
        kinds = ("corrupt-object", "cross-page-ref", "delete-object", "duplicate-id", "swap-responses",
                 "tamper-manifest", "tamper-seal", "truncate-events")
        results = {}
        for k in kinds:
            dst = self.root / f"dmg-{k}"
            damage(self.run, dst, k)
            problems, calls = self.entry(dst)
            results[k] = (bool(problems), calls)
        self.assertTrue(all(refused for refused, _ in results.values()), results)
        self.assertTrue(all(calls == 0 for _, calls in results.values()), results)

    def test_r003_entry_alone_does_not_verify_first(self):
        """Disclosure: the R003 replay command trusts its caller; it does not run V itself."""
        from scripts.r003 import replay as R3
        from scripts.r003.tamper import damage
        from scripts.r004 import experiments as X
        dst = self.root / "dmg-corrupt"
        damage(self.run, dst, "corrupt-object")
        out = self.root / "r3out"
        out.mkdir()
        with patch.object(R3, "prepare", wraps=R3.prepare) as spy:
            try:
                R3.prepare(dst, out, "assembly")
                reached = True
            except Exception:
                reached = True                         # it may crash inside prepare — still "reached"
            self.assertTrue(spy.called)                 # prepare WAS called on a damaged trace
        X.PREPARE_CALLS["count"] = 0
        with self.assertRaises(X.DamagedTrace):
            X.replay_entry(dst, self.root / "r4out", "assembly")
        self.assertEqual(X.PREPARE_CALLS["count"], 0)   # R004 entry never reached prepare


if __name__ == "__main__":
    unittest.main()


class FollowupChallengeTests(unittest.TestCase):
    """followup.txt §1–§2 locked as tests: the D4 challenge and the explicit break case."""

    @unittest.skipUnless(HAVE_PADDLEX, "PaddleX required for the real assembly")
    def test_d4_buckets_p0_to_p1(self):
        from scripts.r004 import experiments as X
        a, b = [], []
        for cat in sim.CATEGORIES:
            gt = gt_of("dev", cat, "D4")
            for mode in ("gt", "ysorted"):
                a.append(X.run_selfmade(gt, "P0", mode)[0])
                b.append(X.run_selfmade(gt, "P1", mode)[0])
        buckets = J.paired(a, b)
        self.assertEqual((buckets["wrong_to_right"], buckets["right_to_wrong"], buckets["unchanged"], buckets["total"]), (1, 0, 11, 12))

    @unittest.skipUnless(HAVE_PADDLEX, "PaddleX required for the real assembly")
    def test_explicit_break_side_by_side_dialogue_is_right_to_wrong(self):
        import copy
        from scripts.r004 import experiments as X
        gt = gt_of("dev", "dialogue", "D4")
        W = gt["canvas"]["width"]
        turn_of = {n["id"]: n.get("turn") for n in gt["nodes"]}
        shifted = []
        for blk in X.blocks_from_gt(gt, "gt"):
            t, blk = turn_of.get(blk["id"]), dict(blk)
            w = blk["bbox"][2] - blk["bbox"][0]
            if t is None:
                pass
            elif t % 2:
                blk["bbox"] = [blk["bbox"][0] + 0.5 * W, blk["bbox"][1], blk["bbox"][0] + 0.5 * W + 0.45 * w, blk["bbox"][3]]
            else:
                blk["bbox"] = [blk["bbox"][0], blk["bbox"][1], blk["bbox"][0] + 0.45 * w, blk["bbox"][3]]
            shifted.append(blk)
        gt2 = copy.deepcopy(gt)
        for n in gt2["nodes"]:
            t = turn_of.get(n["id"])
            if t is None:
                continue
            w = n["bbox"][2] - n["bbox"][0]
            n["bbox"] = ([n["bbox"][0] + 0.5 * W, n["bbox"][1], n["bbox"][0] + 0.5 * W + 0.45 * w, n["bbox"][3]] if t % 2
                         else [n["bbox"][0], n["bbox"][1], n["bbox"][0] + 0.45 * w, n["bbox"][3]])
        verdicts = {}
        for rule in ("P0", "P1"):
            ordered = rules.apply(rule, shifted, W)
            md, res = X.assemble(ordered, W, gt["canvas"]["height"], X.model_settings())
            verdicts[rule] = J.evaluate(gt2, {"blocks": X.judge_blocks(res), "markdown": md})
        self.assertTrue(verdicts["P0"]["all_correct"])
        self.assertFalse(verdicts["P1"]["all_correct"])
        self.assertEqual(verdicts["P1"]["errors"]["order"]["inversions"], 12)
        self.assertEqual(J.paired([verdicts["P0"]], [verdicts["P1"]])["right_to_wrong"], 1)

    def test_constant_output_is_stable_but_wrong(self):
        gt = gt_of("dev", "single_column", "D4")
        c = J.inject(J.oracle_output(gt), "constant")
        self.assertEqual(c, J.inject(J.oracle_output(gt), "constant"))            # deterministic / stable
        self.assertFalse(J.evaluate(gt, c)["all_correct"])                          # and wrong
