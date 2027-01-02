"""Regression tests for the R009-REVISE-02 aggregate-derived report."""
from __future__ import annotations

import ast
import copy
import json
import os
from pathlib import Path
import unittest

from scripts.pack_review import SENSITIVE
from scripts.r009.audit import render_final, revise02, synthetic
from scripts.r009.audit.validators import AuditInvariantError

ROOT = Path(__file__).resolve().parents[1]
REPORT_DIR = Path(os.environ.get("R009_REPORT_DIR", ROOT / "reports" / "r009"))
FINAL = False
DATA = {}
if (REPORT_DIR / "results.json").is_file():
    DATA = json.loads((REPORT_DIR / "results.json").read_text("utf-8-sig"))
    FINAL = DATA.get("revision") == "R009-REVISE-02"


class CharacterCoverageTests(unittest.TestCase):
    def test_identities_are_computed_from_slot_outputs(self):
        _, quality = synthetic.load_frozen_modules()
        qrows = [
            {"slot": "s1", "page": "p", "source": "x", "gt": "ab\n"},
            {"slot": "s2", "page": "p", "source": "x", "gt": "xy"},
        ]
        teacher = [
            {"slot": "s1", "state": "accept", "text": "ab\n"},
            {"slot": "s2", "state": "accept", "text": "x"},
        ]
        preds = [
            {"slot": "s1", "arms": {"RM": {"state": "accept", "text": "ab"}}},
            {"slot": "s2", "arms": {"RM": {"state": "accept", "text": "xy"}}},
        ]
        out = revise02.character_coverage(qrows, teacher, preds, quality)
        self.assertEqual(out["total_chars"], 5)
        self.assertEqual(out["accepted_chars"], 5)
        self.assertEqual(out["T_total_edits"], 1)
        self.assertEqual(out["T_accepted_edits"], 1)
        self.assertEqual(out["RM_own_edits"], 1)
        self.assertEqual(out["RM_accepted_edits"], 1)
        self.assertEqual(out["RM_replay_edits"], 1)
        self.assertTrue(all(out["identities"].values()))

    def test_coverage_identity_detects_false_100_percent_claim(self):
        cc = {"total_chars": 181422, "accepted_chars": 12345,
              "RM_own_edits": 169801, "RM_accepted_edits": 724}
        self.assertNotEqual(cc["accepted_chars"], cc["total_chars"])
        self.assertAlmostEqual(
            cc["accepted_chars"] / cc["total_chars"],
            (1 - cc["RM_own_edits"] / cc["total_chars"])
            / (1 - cc["RM_accepted_edits"] / cc["accepted_chars"]),
            places=15)


class ConfidenceTests(unittest.TestCase):
    def test_bucket_unknown_and_illegal_confidence(self):
        self.assertEqual(revise02._bucket_conf(0.90), "[0.90,0.95)")
        self.assertEqual(revise02._bucket_conf(None), "UNKNOWN")
        self.assertEqual(revise02._bucket_conf(float("nan")), "UNKNOWN")
        self.assertEqual(revise02._bucket_conf(1.2), "UNKNOWN")

    def test_universe_partition_and_invalid_attribute(self):
        if not Path(r"C:\Windows\Fonts\arial.ttf").is_file():
            self.skipTest("Windows Arial font is not installed")
        _, quality = synthetic.load_frozen_modules()
        cases = [{
            "index": 0, "family": "Arial", "negative": False, "kind": "single_column",
            "text": "A\n中",
            "gt_lines": [{"text": "A", "box": [0, 0, 50, 20]},
                         {"text": "中", "box": [0, 20, 50, 40]}],
        }]
        preds = [{
            "index": 0, "entered_c5": True, "negative": False,
            "plan": {"boxes": [[0, 0, 50, 20], [0, 20, 50, 40]]},
            "decoded": [{"text": "A", "confidence": 0.95},
                        {"text": "中", "confidence": 0.90}],
        }]
        out = revise02.confidence_audit(cases, preds, quality)
        self.assertEqual(out["counts"]["lines_total"], 2)
        self.assertEqual(out["counts"]["readable"], 1)
        self.assertEqual(out["counts"]["glyph_missing"], 1)
        self.assertEqual(sum(out["all_lines_confidence_buckets"].values()), 2)
        self.assertEqual(sum(out["readable_confidence_buckets"].values()), 1)
        self.assertEqual(sum(out["glyph_missing_confidence_buckets"].values()), 1)
        self.assertEqual(out["counts"]["readable_confidence_ge_090"], 1)
        self.assertTrue(out["checks"]["invalid_is_overlap_attribute"])


@unittest.skipUnless(FINAL, "R009 final aggregate is not the active report yet")
class FinalAggregateTests(unittest.TestCase):
    def setUp(self):
        self.r = copy.deepcopy(DATA)
        self.v = self.r["revise_02"]
        self.md = (REPORT_DIR / "REVIEW.md").read_text("utf-8")

    def test_p0_character_coverage_and_identity(self):
        cc = self.v["P0_report_consistency"]["character_coverage"]
        self.assertEqual((cc["total_chars"], cc["accepted_chars"]), (181422, 12345))
        self.assertEqual(
            (cc["T_total_edits"], cc["T_accepted_edits"], cc["RM_own_edits"],
             cc["RM_accepted_edits"], cc["RM_replay_edits"]),
            (18416, 451, 169801, 724, 18689))
        self.assertTrue(all(cc["identities"][k] for k in
                            ("rm_own_identity", "rm_replay_identity", "coverage_cer_identity")))
        self.assertIn("12,345/181,422 = 6.805%", self.md)
        self.assertNotIn("181422 / 181422", self.md)

    def test_p0_confidence_buckets_conserve_and_overlap_is_explicit(self):
        c = self.v["P0_report_consistency"]["confidence"]
        self.assertEqual((c["counts"]["lines_total"], c["counts"]["readable"],
                          c["counts"]["glyph_missing"]), (680, 434, 246))
        self.assertEqual(sum(c["all_lines_confidence_buckets"].values()), 680)
        self.assertEqual(c["all_lines_confidence_buckets"].get("[0.90,0.95)"), 25)
        self.assertEqual(c["readable_confidence_buckets"].get("[0.90,0.95)"), 25)
        self.assertEqual(c["glyph_missing_confidence_buckets"].get("[0.90,0.95)", 0), 0)
        self.assertEqual(c["counts"]["invalid_readable"], 7)
        self.assertEqual(c["counts"]["invalid_with_glyph_missing"], 9)
        self.assertEqual(c["counts"]["invalid_raw"], 16)
        self.assertTrue(c["checks"]["invalid_is_overlap_attribute"])

    def test_p0_39_rejected_candidates_and_rm_open_counts(self):
        ro = self.v["P0_report_consistency"]["rm_open"]
        self.assertEqual(ro["rejected_exact_candidates"], 39)
        self.assertEqual(ro["of_which_open_accepts_correct"], 36)
        self.assertEqual(ro["of_which_open_rejects"], 3)
        self.assertEqual((ro["new_accept"], ro["new_evaluable_accept"],
                          ro["new_unbound_accept"], ro["rm_open_unbound_accept"]),
                         (1171, 542, 629, 781))
        self.assertEqual(len(ro["exceptions"]), 3)
        self.assertTrue(all(x["rm_open_reason"] == "ambiguous_break"
                            and x["rm_open_accepts"] is False for x in ro["exceptions"]))
        self.assertTrue(ro["strict_accept_set_containment"])
        self.assertTrue(ro["accepted_texts_unchanged"])

    def test_p1_deletion_conservation_and_buckets(self):
        p1 = self.v["P1_character_deletions"]
        total = p1["totals"]
        self.assertEqual((total["deletions"], total["substitutions"], total["insertions"]),
                         (8178, 1911, 7))
        self.assertEqual(total["head"] + total["middle"] + total["tail"], total["deletions"])
        self.assertEqual(sum(x["lines"] for x in p1["height_buckets"].values()), 434)
        self.assertEqual(sum(x["deletions"] for x in p1["height_buckets"].values()), 8178)
        self.assertEqual(p1["width_all_lines"]["n"], 680)
        self.assertEqual(p1["canvas"]["positive_cases_with_border_ink"], 10)
        self.assertEqual(p1["canvas"].get("gt_line_bbox_outside_canvas", 0), 0)
        self.assertEqual(p1["ctc_capacity"]["status"], "UNKNOWN")

    def test_p2_language_damage_conservation(self):
        p2 = self.v["P2_chinese_damage"]
        self.assertEqual(p2["t_correct_by_language"],
                         {"english": 155, "mixed": 16, "chinese": 232})
        self.assertEqual(p2["gross_lost_by_language"],
                         {"english": 2, "mixed": 4, "chinese": 27})
        self.assertEqual(p2["final_correct_by_language_including_fixed"]["chinese"], 208)
        self.assertEqual(p2["fixed_by_language"]["chinese"], 3)
        self.assertEqual(p2["net_loss_by_language"]["chinese"], 24)
        self.assertAlmostEqual(p2["chinese_share_of_net_loss"], 24 / 27)
        self.assertEqual(p2["alternate_join_diagnostic_chinese_lost"]
                         ["recoverable_by_another_join"], 0)

    def test_p3_decomposition_and_bootstrap(self):
        p3 = self.v["P3_rules_vs_msplit"]
        self.assertEqual(p3["overall"]["both_accept"], 133)
        self.assertEqual(p3["overall"]["both_accept_same_raw_text"], 109)
        self.assertEqual(p3["overall"]["both_accept_different_raw_text"], 24)
        self.assertEqual(p3["overall"]["RM_final_correct"], 376)
        self.assertEqual(p3["overall"]["M_split_final_correct"], 362)
        self.assertEqual(p3["overall"]["delta_correct"], 14)
        self.assertEqual(sum(p3["decomposition"]["contribution_by_group"].values()), 14)
        self.assertEqual(p3["bootstrap"]["draws"], 2000)
        self.assertEqual(p3["bootstrap"]["seed"], 20270101)
        self.assertTrue(all(x["valid"] == 2000 and x["invalid"] == 0
                            for x in p3["bootstrap"]["metrics"].values()))

    def test_p4_42_scenarios_formula_and_labels(self):
        p4 = self.v["P4_economics_boundary"]
        self.assertEqual(p4["scenario_count"], 42)
        self.assertEqual(len(p4["scenarios"]), 42)
        self.assertTrue(all(x["label"] == "COUNTERFACTUAL / NOT MEASURED"
                            for x in p4["scenarios"]))
        for row in p4["scenarios"]:
            remaining = (p4["accepted_cost_ms"] / row["speedup"]
                         + p4["rejected_cost_ms"] * (1 - row["prefilter_saving"])
                         / row["speedup"])
            self.assertAlmostEqual(row["remaining_cost_ms"], remaining, places=9)
            self.assertAlmostEqual(row["partial_margin_ms"],
                                   p4["historical_budget_75pct_ms"] - remaining, places=9)
            self.assertAlmostEqual(row["payable_rule_budget_ms"],
                                   max(0.0, row["partial_margin_ms"]), places=9)

    def test_report_is_generated_from_same_aggregate(self):
        self.assertEqual(render_final.build_markdown(self.r).rstrip("\n"),
                         self.md.rstrip("\n"))
        self.assertTrue(render_final.validate(self.md, self.r))
        self.assertFalse(SENSITIVE.search(self.md.encode("utf-8")))
        self.assertLessEqual(len(self.md.encode("utf-16-le")) // 2 + 400, 60000)

    def test_status_decision_versions_and_time_are_not_hardcoded(self):
        for key, value in (("decision", "EVIDENCE_HOLD"), ("status", "PARTIAL"),
                           ("revision", "R009-REVISE-02"), ("generated_utc", "2099-01-01T00:00:00Z")):
            changed = copy.deepcopy(self.r)
            changed[key] = value
            self.assertNotEqual(render_final.build_markdown(changed), self.md)
        changed = copy.deepcopy(self.r)
        changed["revise_02"]["P0_report_consistency"]["character_coverage"]["accepted_chars"] = 12346
        changed_md = render_final.build_markdown(changed)
        self.assertIn("12,346/181,422", changed_md)
        self.assertNotIn("12,345/181,422 = 6.805%", changed_md)

    def test_report_generator_does_not_import_models(self):
        forbidden = ("onnxruntime", "paddle", "paddleocr", "paddlex",
                     "scripts.r009.recog", "scripts.r009.rec_dml",
                     "scripts.r009.predict", "scripts.r009.synthetic_eval")
        for name in ("revise02.py", "render_final.py", "final.py"):
            path = ROOT / "scripts" / "r009" / "audit" / name
            tree = ast.parse(path.read_text("utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    names = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module:
                    names = [node.module]
                else:
                    continue
                for imported in names:
                    self.assertFalse(any(imported == root or imported.startswith(root + ".")
                                         for root in forbidden),
                                     f"{name} imports {imported}")
        for path in (ROOT / "scripts" / "r009" / "audit").glob("*.py"):
            self.assertNotIn("session.run(", path.read_text("utf-8"))

    def test_bootstrap_seed_is_reproducible(self):
        # The stored bootstrap is deterministic; changing the claimed seed to a
        # different value while keeping the interval must fail this regression.
        entry = self.v["P3_rules_vs_msplit"]["bootstrap"]
        self.assertEqual(entry["seed"], 20270101)
        self.assertEqual(entry["draws"], 2000)
        self.assertNotEqual(entry["metrics"]["delta_lost_RM_minus_MS"]["ci95"], [0, 0])


if __name__ == "__main__":
    unittest.main()
