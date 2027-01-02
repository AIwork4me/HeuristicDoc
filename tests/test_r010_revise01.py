"""Focused regression tests for the R010-REVISE-01 offline audit."""
from __future__ import annotations

import json
import os
from pathlib import Path
import random
import tempfile
import unittest

from heuristicdoc.simulator import revision_audit
from heuristicdoc.simulator.assembler import _score_arm
from scripts.r010 import revise01


STATE = Path(os.environ.get(
    "R010_STATE",
    str(Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
        / "HeuristicDoc" / "r010-state"),
))
HAS_SEALED = (STATE / "challenge" / "dev" / "validated" / "manifest.jsonl").is_file()


class BoundaryMetricTests(unittest.TestCase):
    def test_seven_class_matrix_and_denominators(self):
        pairs = [(label, label) for label in revision_audit.BOUNDARY_LABELS]
        result = revision_audit.classification_metrics(pairs)
        self.assertEqual(result["n_boundaries"], 7)
        self.assertEqual(len(result["confusion"]), 7)
        self.assertTrue(all(len(row) == 7 for row in result["confusion"]))
        self.assertEqual(result["logical_boundary_accuracy"], 1.0)
        self.assertEqual(result["connection_action_accuracy"], 1.0)
        for label in revision_audit.BOUNDARY_LABELS:
            item = result["per_class"][label]
            self.assertEqual((item["tp"], item["fp"], item["fn"], item["tn"]), (1, 0, 0, 6))
            self.assertEqual((item["support"], item["predicted_count"]), (1, 1))

    def test_all_false_positives_and_zero_true_support(self):
        result = revision_audit.classification_metrics([("SPACE", "HARD_BREAK")] * 3)
        hard = result["per_class"]["HARD_BREAK"]
        self.assertEqual((hard["tp"], hard["fp"], hard["fn"], hard["support"]), (0, 3, 0, 0))
        self.assertEqual(hard["precision"], 0.0)
        self.assertIsNone(hard["recall"])
        self.assertIsNone(hard["f1"])

    def test_all_false_negatives_and_zero_denominator_precision(self):
        result = revision_audit.classification_metrics([("HARD_BREAK", "SPACE")] * 2)
        hard = result["per_class"]["HARD_BREAK"]
        self.assertEqual((hard["tp"], hard["fp"], hard["fn"], hard["predicted_count"]), (0, 0, 2, 0))
        self.assertIsNone(hard["precision"])
        self.assertEqual(hard["recall"], 0.0)
        self.assertIsNone(result["hard_break_precision"])

    def test_empty_matrix_returns_nulls(self):
        result = revision_audit.classification_metrics([])
        self.assertEqual(result["n_boundaries"], 0)
        self.assertIsNone(result["logical_boundary_accuracy"])
        self.assertIsNone(result["connection_action_accuracy"])
        self.assertIsNone(result["hard_break_precision"])
        self.assertIsNone(result["hard_break_recall"])

    def test_action_and_logical_boundary_accuracy_differ(self):
        result = revision_audit.classification_metrics([("CONCAT", "SOFT_WRAP")])
        self.assertEqual(result["logical_boundary_accuracy"], 0.0)
        self.assertEqual(result["connection_action_accuracy"], 1.0)

    def test_region_and_boundary_denominators_are_separate(self):
        classification = revision_audit.classification_metrics(
            [("HARD_BREAK", "HARD_BREAK"), ("SPACE", "SPACE")])
        regions = revision_audit.region_metrics([
            {"gt": "ab", "candidate": "ab", "accepted": True, "edits": 0},
            {"gt": "cd", "candidate": "cd", "accepted": True, "edits": 0},
        ])
        self.assertEqual(classification["n_boundaries"], 2)
        self.assertEqual(regions["n_regions"], 2)
        self.assertEqual(regions["strict_em"], 1.0)

    def test_region_exact_match_can_be_low_while_pairwise_boundaries_high(self):
        classification = revision_audit.classification_metrics([
            ("HARD_BREAK", "HARD_BREAK"), ("HARD_BREAK", "HARD_BREAK"),
            ("SPACE", "CONCAT"), ("SPACE", "CONCAT"),
        ])
        regions = revision_audit.region_metrics([
            {"gt": "a\\nb", "candidate": "a b", "accepted": True, "edits": 1},
            {"gt": "c d", "candidate": "cd", "accepted": True, "edits": 1},
        ])
        self.assertEqual(classification["logical_boundary_accuracy"], 0.5)
        self.assertEqual(regions["strict_em"], 0.0)
        self.assertGreater(regions["region_cer"], 0.0)

    def test_rejected_output_never_counts_as_correct(self):
        result = revision_audit.region_metrics([
            {"gt": "abc", "candidate": "", "accepted": False, "edits": 3},
            {"gt": "abc", "candidate": "abc", "accepted": True, "edits": 0},
        ])
        self.assertEqual(result["acceptance_rate"], 0.5)
        self.assertEqual(result["accepted_em"], 1.0)
        self.assertEqual(result["strict_em"], 0.5)
        self.assertEqual(result["region_cer"], 0.5)

    def test_assembler_hard_break_precision_counts_false_positive(self):
        record = {
            "sample_key": "fixture", "positive_or_negative": "positive",
            "quality_status": "valid", "visual_lines": ["Ends.", "next"],
            "boundary_types": ["SPACE"], "line_bboxes": [[0, 0, 10, 10], [0, 12, 10, 22]],
            "logical_text": "Ends. next",
        }
        result = _score_arm([record], "B4", "v1")
        self.assertEqual(result["hard_break_precision"], 0.0)
        self.assertIsNone(result["hard_break_recall"])
        self.assertEqual(result["boundary_pred"]["HARD_BREAK"], 1)


class EconomicsAndSamplingTests(unittest.TestCase):
    def test_random_same_coverage_probability_both_correct_candidates(self):
        probability = revision_audit.random_keep_probability(434, 238, 2)
        self.assertAlmostEqual(probability, 238 / 434 * 237 / 433, places=15)
        self.assertAlmostEqual(probability, 0.30015644788795354, places=12)
        self.assertEqual(revision_audit.random_keep_probability(4, 2, 3), 0.0)

    def test_slot_economics_identities_and_missing_net_saving(self):
        def row(slot, rm_text, rm_state, passed, run_ms, w_i, ref_state="accept", gt="a"):
            return {
                "slot": slot, "refs": {"reference_state": ref_state, "gt": gt},
                "preds": {slot: {"arms": {"RM": {"state": rm_state, "text": rm_text}},
                                  "decoded": [{"run_ms": run_ms}]}},
            }
        slots = [
            ("s1", "a", "accept", True, 10.0, 100.0),
            ("s2", "", "reject", True, 20.0, 200.0),
            ("s3", "b", "accept", True, 30.0, 50.0),
        ]
        group = {
            "rows": [row(*s) | {"teacher": None} for s in slots],
            "preds": {s[0]: row(*s)["preds"][s[0]] for s in slots},
            "teacher": {s[0]: {"state": "accept", "text": "a"} for s in slots[:2]}
                       | {"s3": {"state": "accept", "text": "b"}},
            "W": {s[0]: s[5] for s in slots},
        }
        decisions = {s[0]: {"pass_or_reject": True} for s in slots}
        result = revision_audit.recompute_economics(group, decisions, G_ms=5.0)
        sums = result["slot_sums"]
        self.assertAlmostEqual(sums["W_accept"], 150.0)
        self.assertAlmostEqual(sums["C_pass"], 60.0)
        self.assertAlmostEqual(sums["C_future_reject"], 20.0)
        self.assertAlmostEqual(sums["C_accept"], 40.0)
        self.assertAlmostEqual(sums["C_all"], 60.0)
        self.assertEqual(result["counts"]["A"], 2)
        self.assertEqual(result["counts"]["A_q"], 2)
        self.assertTrue(result["cost_by_q"]["75"]["identity_C_pass_eq_C_accept_plus_future"])
        self.assertAlmostEqual(
            result["cost_by_q"]["75"]["new_partial_margin_ms"],
            0.75 * 150.0 - 60.0 - 5.0,
        )
        self.assertAlmostEqual(
            result["cost_by_q"]["75"]["original_partial_margin_ms"],
            0.75 * 150.0 - 60.0,
        )
        self.assertIsNone(result["complete_net_saving_ms"])

    def test_geometry_sampling_counts_repeated_real_rows(self):
        condition = {
            "width_px": [100.0, 100.0, 200.0],
            "height_px": [40.0, 40.0, 50.0],
            "effective_char_height_px": [20.0, 20.0, 25.0],
        }
        profile = {"conditional_by_band": {"2": condition, "3": condition, "4": condition}}
        from heuristicdoc.simulator.natural import _stream_seed
        rng = random.Random(_stream_seed(20270105, "natural_dev", 0, "layout"))
        chosen = rng.randrange(3)
        width = int(round(condition["width_px"][chosen]))
        height = int(round(condition["height_px"][chosen]))
        manifest = [{
            "line_count": 2, "region_bbox": [0, 0, width, height],
            "font_size": 21,
            "render_parameters": {"width": width, "height": height, "font_size": 21},
        }]
        result = revision_audit._geometry_sample_audit(
            profile, manifest, "natural_dev", "G1", seed=20270105)
        self.assertEqual(result["attempts"], 1)
        self.assertEqual(result["final_pair_equals_raw_rounded_pair"], 1)
        self.assertEqual(result["unique_chosen_real_triples"], 1)
        self.assertEqual(result["unique_final_width_height_pairs"], 1)


@unittest.skipUnless(HAS_SEALED, "sealed R010 evidence is not present")
class SealedEvidenceIntegrationTests(unittest.TestCase):
    def test_independent_hard_break_assertions(self):
        result = revision_audit.corrected_boundary_audit(STATE)
        dev = result["dev"]["arms"]["B4-v3"]
        hold = result["holdout"]["arms"]["B4-v3"]
        self.assertEqual((dev["per_class"]["HARD_BREAK"]["tp"],
                          dev["per_class"]["HARD_BREAK"]["fp"],
                          dev["per_class"]["HARD_BREAK"]["fn"]), (194, 45, 10))
        self.assertEqual((hold["per_class"]["HARD_BREAK"]["tp"],
                          hold["per_class"]["HARD_BREAK"]["fp"],
                          hold["per_class"]["HARD_BREAK"]["fn"]), (97, 20, 5))
        self.assertAlmostEqual(dev["hard_break_precision"], 194 / 239)
        self.assertAlmostEqual(dev["hard_break_recall"], 194 / 204)
        self.assertAlmostEqual(hold["hard_break_precision"], 97 / 117)
        self.assertAlmostEqual(hold["hard_break_recall"], 97 / 102)
        self.assertAlmostEqual(result["dev"]["arms"]["B1"]["hard_break_precision"], 204 / 720)
        self.assertAlmostEqual(result["dev"]["arms"]["B0"]["region_cer"],
                               result["dev"]["arms"]["B3"]["region_cer"])
        self.assertEqual(result["dev"]["boundaries"], 720)
        self.assertEqual(result["holdout"]["boundaries"], 360)

    def test_budget_ledger_reconciles_all_discovered_runs(self):
        scratch = Path(__file__).resolve().parents[1].parent / "_r010_scratch"
        ledger = revision_audit.build_attempt_ledger(STATE, scratch)
        self.assertEqual(ledger["totals"]["generation_runs"], 26)
        self.assertEqual(ledger["totals"]["actual_attempts"], 20310)
        self.assertEqual(ledger["totals"]["final_retained_attempts"], 6150)
        self.assertEqual(ledger["totals"]["actual_minus_final_allowed"], 14160)
        self.assertEqual(ledger["totals"]["recorded_quality_failures_all_runs"], 2372)


if __name__ == "__main__":
    unittest.main()
