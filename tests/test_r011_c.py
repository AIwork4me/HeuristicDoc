"""R011-C loop helpers, failure mining, budget reuse and holdout guards."""
from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from heuristicdoc.reading_order import baselines, failure_mining, observations, simulator
from heuristicdoc.reading_order.ledger import BudgetLedger
from scripts.r011 import loop


def _metric_row(world, key, order_edit, exact_match, family, *, valid=True, cpu=1.0):
    return {
        "world": world, "page_key": key, "valid": valid, "exact_match": exact_match,
        "order_edit": order_edit, "n_regions": 2, "cpu_ms": cpu,
        "template_family": family, "pairwise_accuracy": 1.0, "kendall_tau": 1.0,
        "successor_matched": 1, "successor_predicted": 1, "successor_expected": 1,
        "cross_column_jump_error": None, "prediction": [], "gt_order": [],
    }


class MetricTests(unittest.TestCase):
    def test_family_equal_macro_is_not_page_weighted(self):
        rows = [
            _metric_row("W0", "a1", 0.0, 1, "big"),
            _metric_row("W0", "a2", 0.0, 1, "big"),
            _metric_row("W0", "a3", 0.0, 1, "big"),
            _metric_row("W0", "b1", 1.0, 0, "small"),
        ]
        family = loop._family_equal(rows)
        self.assertEqual(family["families"], 2)
        self.assertAlmostEqual(family["macro_order_edit"], 0.5)
        self.assertAlmostEqual(family["family_order_edit"]["big"], 0.0)
        self.assertAlmostEqual(family["family_order_edit"]["small"], 1.0)

    def test_primary_metric_averages_worlds_equally(self):
        rows = [
            _metric_row("W0", "a1", 0.2, 1, "f"),
            _metric_row("W0", "a2", 0.4, 0, "f"),
            _metric_row("W1", "a1", 0.1, 1, "f"),
            _metric_row("W1", "a2", 0.3, 0, "f"),
        ]
        metrics = loop._primary_metrics(rows)
        self.assertAlmostEqual(metrics["worlds"]["W0"]["family_equal"]["macro_order_edit"], 0.3)
        self.assertAlmostEqual(metrics["worlds"]["W1"]["family_equal"]["macro_order_edit"], 0.2)
        self.assertAlmostEqual(metrics["primary_order_edit"], 0.25)
        self.assertAlmostEqual(metrics["em_macro"], 0.5)

    def test_paired_stats_fixed_lost_persistent_and_severe(self):
        parent = [
            _metric_row("W0", "a", 0.2, 0, "f"),
            _metric_row("W0", "b", 0.1, 1, "f"),
            _metric_row("W0", "c", 0.3, 0, "f"),
            _metric_row("W0", "d", 0.1, 1, "f"),
            _metric_row("W1", "a", 0.2, 0, "f"),
            _metric_row("W1", "b", 0.1, 1, "f"),
        ]
        child = [
            _metric_row("W0", "a", 0.0, 1, "f"),
            _metric_row("W0", "b", 0.1, 1, "f"),
            _metric_row("W0", "c", 0.4, 0, "f"),
            _metric_row("W0", "d", 0.6, 0, "f"),
            _metric_row("W1", "a", 0.0, 1, "f"),
            _metric_row("W1", "b", 0.2, 1, "f"),
        ]
        stats = loop._paired_stats(parent, child)
        self.assertEqual(stats["pairs"], 6)
        self.assertEqual(stats["fixed"], 2)
        self.assertEqual(stats["lost"], 1)
        self.assertEqual(stats["persistent_errors"], 1)
        self.assertEqual(stats["persistent_correct"], 2)
        self.assertEqual(stats["severe_lost"], 1)
        self.assertAlmostEqual(stats["regression_rate"], 1 / 3)
        self.assertEqual(stats["by_world"]["W0"]["fixed"], 1)
        self.assertEqual(stats["by_world"]["W1"]["lost"], 0)

    def test_paired_stats_requires_same_pages(self):
        parent = [_metric_row("W0", "a", 0.0, 1, "f")]
        child = [_metric_row("W0", "b", 0.0, 1, "f")]
        with self.assertRaises(RuntimeError):
            loop._paired_stats(parent, child)

    def test_prediction_equality_requires_exact_orders(self):
        parent = [
            {"world": "W0", "page_key": "a", "prediction": ["a", "b"]},
            {"world": "W0", "page_key": "b", "prediction": ["b", "a"]},
        ]
        same = [
            {"world": "W0", "page_key": "a", "prediction": ["a", "b"]},
            {"world": "W0", "page_key": "b", "prediction": ["b", "a"]},
        ]
        changed = [
            {"world": "W0", "page_key": "a", "prediction": ["b", "a"]},
            {"world": "W0", "page_key": "b", "prediction": ["b", "a"]},
        ]
        self.assertTrue(loop._predictions_equal(parent, same))
        self.assertFalse(loop._predictions_equal(parent, changed))


class FailureMiningTests(unittest.TestCase):
    def test_page_number_after_title_is_diagnosed(self):
        record = simulator.generate_page(0, "synthetic_dev", 20270112, family="single_column")
        truth = list(record["gt_order"])
        page_number = next(r["id"] for r in record["candidate_regions"]
                           if r["coarse_type"] == "page_number")
        title = next(r["id"] for r in record["candidate_regions"]
                     if r["coarse_type"] == "title")
        assert truth.index(page_number) < truth.index(title)
        prediction = [rid for rid in truth if rid != page_number]
        prediction.insert(prediction.index(title) + 1, page_number)
        diagnosis = failure_mining.classify_page(record, prediction)
        self.assertEqual(diagnosis["primary"], "PAGE_NUMBER_AFTER_TITLE")
        self.assertNotEqual(diagnosis["primary"], "EXACT")

    def test_row_major_columns_are_diagnosed_as_interleaving(self):
        record = simulator.generate_page(0, "synthetic_dev", 20270112, family="two_column")
        observation, mapping = observations.anonymize(
            record, "W0", permutation_seed=12345)
        output = baselines.policy_r0(observation)
        reverse = {value: key for key, value in mapping["original_to_anon"].items()}
        prediction = [reverse[token] for token in output]
        diagnosis = failure_mining.classify_page(record, prediction)
        self.assertIn("COLUMN_INTERLEAVING", diagnosis["mechanisms"])

    def test_reversed_rtl_column_order_is_diagnosed(self):
        record = simulator.generate_page(
            0, "synthetic_dev", 20270112, family="vertical_rtl")
        truth = list(record["gt_order"])
        columns = record["column_by_region"]
        groups = {}
        for rid in truth:
            if columns.get(rid) is not None:
                groups.setdefault(columns[rid], []).append(rid)
        assert len(groups) >= 2
        replacement = []
        for column in sorted(groups):
            replacement.extend(groups[column])
        iterator = iter(replacement)
        prediction = [rid if columns.get(rid) is None else next(iterator) for rid in truth]
        diagnosis = failure_mining.classify_page(record, prediction)
        self.assertEqual(diagnosis["primary"], "COLUMN_ORDER_REVERSED")

    def test_invalid_prediction_is_never_called_exact(self):
        record = simulator.generate_page(1, "synthetic_dev", 20270112)
        diagnosis = failure_mining.classify_page(record, ["bad"])
        self.assertEqual(diagnosis["primary"], "INVALID_OR_INCOMPLETE")

    def test_failure_summary_and_locked_evidence(self):
        record_ok = simulator.generate_page(0, "synthetic_dev", 20270112)
        record_bad = simulator.generate_page(1, "synthetic_dev", 20270112)
        rows = [
            {"world": "W0", "page_key": record_ok["sample_key"],
             "exact_match": 1, "valid": True, "order_edit": 0.0,
             "prediction": list(record_ok["gt_order"]), "template_family": "f"},
            {"world": "W0", "page_key": record_bad["sample_key"],
             "exact_match": 0, "valid": True, "order_edit": 1.0,
             "prediction": [], "template_family": "f"},
        ]
        records = {record_ok["sample_key"]: record_ok, record_bad["sample_key"]: record_bad}
        summary = failure_mining.summarize_failures(rows, records)
        self.assertEqual(summary["W0"]["failed_pages"], 1)
        self.assertEqual(summary["W0"]["mechanism_counts"].get("INVALID_OR_INCOMPLETE"), 1)
        evidence = failure_mining.lock_failure_evidence(rows, records)
        self.assertEqual(evidence["total_failures"], 1)
        self.assertEqual(evidence["pages"][0]["page_key"], record_bad["sample_key"])


class LoopGuardTests(unittest.TestCase):
    def test_holdout_and_real_splits_are_rejected_in_c(self):
        with tempfile.TemporaryDirectory() as temp:
            for split in ("synthetic_holdout", "synthetic_stress", "real_audit", "real_z"):
                with self.assertRaises(ValueError):
                    loop._load_records(Path(temp), split, 10)

    def test_existing_rows_are_reused_without_extra_budget(self):
        with tempfile.TemporaryDirectory() as temp:
            state = Path(temp)
            record = simulator.generate_page(0, "synthetic_dev", 20270112)
            ledger = BudgetLedger(state / "budget.jsonl")
            first = loop._ensure_rows(
                state, ledger, state / "rows", "A", [record], ["W0"],
                "synthetic_dev", include_predictions=True, trial_id="T-test",
                tag="unit")
            self.assertEqual(ledger.used("policy_page_eval"), 1)
            self.assertEqual(len(first["reservations"]), 1)
            self.assertEqual(first["rows"][0]["template_family"], record["template_family"])
            self.assertIn("prediction", first["rows"][0])
            second = loop._ensure_rows(
                state, ledger, state / "rows", "A", [record], ["W0"],
                "synthetic_dev", include_predictions=True, trial_id="T-test",
                tag="unit")
            self.assertEqual(ledger.used("policy_page_eval"), 1)
            self.assertEqual(second["reservations"], [])
            self.assertEqual(len(second["rows"]), 1)

    def test_loop_state_contains_four_isolated_routes(self):
        state = loop._new_state("0" * 40)
        self.assertEqual(set(state["routes"]), {"A", "B", "C", "D"})
        self.assertEqual(state["context"], "SHARED_CONTEXT")
        self.assertEqual(len({value["policy"] for value in state["routes"].values()}), 4)


if __name__ == "__main__":
    unittest.main()
