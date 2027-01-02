"""R011-A contract, matching, leakage and baseline tests."""
from __future__ import annotations

import os
from pathlib import Path
import random
import tempfile
import unittest

from heuristicdoc.reading_order import baselines, matching, metrics, observations, schema, simulator
from heuristicdoc.reading_order.ledger import BudgetExceeded, BudgetLedger, TrialLedger


def _page(world="W0"):
    raw = {
        "schema": "hd.r011.page.v1", "page_width": 400, "page_height": 500,
        "world": world, "meta": {"n_regions": 2},
        "regions": [
            {"id": "a", "x0": 20, "y0": 20, "x1": 180, "y1": 120},
            {"id": "b", "x0": 220, "y0": 20, "x1": 380, "y1": 120},
        ],
    }
    if world in ("W1", "W2"):
        for item in raw["regions"]:
            item["coarse_type"] = "text"
    if world == "W2":
        for item in raw["regions"]:
            item["visual"] = {"ink_ratio": .1}
    return raw


class ContractTests(unittest.TestCase):
    def test_w0_whitelist_rejects_type_and_extra_truth(self):
        raw = _page("W0")
        raw["regions"][0]["coarse_type"] = "text"
        with self.assertRaises(ValueError):
            schema.validate_policy_input(raw)
        raw2 = _page("W0")
        raw2["regions"][0]["gt_order"] = 0
        with self.assertRaises(ValueError):
            schema.validate_policy_input(raw2)
        raw3 = _page("W0")
        raw3["raw_order"] = [1, 0]
        with self.assertRaises(ValueError):
            schema.validate_policy_input(raw3)

    def test_w1_w2_levels_are_exact(self):
        self.assertEqual(schema.validate_policy_input(_page("W1")).world, "W1")
        self.assertEqual(schema.validate_policy_input(_page("W2")).world, "W2")
        raw = _page("W1")
        raw["regions"][0]["visual"] = {"ink_ratio": .1}
        with self.assertRaises(ValueError):
            schema.validate_policy_input(raw)
        raw = _page("W2")
        del raw["regions"][0]["visual"]
        with self.assertRaises(ValueError):
            schema.validate_policy_input(raw)

    def test_invalid_coordinates_and_ids_rejected(self):
        raw = _page("W0")
        raw["regions"][0]["x1"] = 10
        with self.assertRaises(ValueError):
            schema.validate_policy_input(raw)
        raw = _page("W0")
        raw["regions"][1]["id"] = "a"
        with self.assertRaises(ValueError):
            schema.validate_policy_input(raw)
        raw = _page("W0")
        raw["regions"][0]["x0"] = float("nan")
        with self.assertRaises(ValueError):
            schema.validate_policy_input(raw)

    def test_illegal_permutation_rejected(self):
        observation = schema.validate_policy_input(_page("W0"))
        for bad in (["a"], ["a", "a"], ["a", "c"], "ab", None):
            with self.assertRaises(ValueError):
                schema.validate_policy_output(bad, observation)
        self.assertEqual(schema.validate_policy_output(["b", "a"], observation), ["b", "a"])

    def test_empty_and_single_pages(self):
        for regions in ([], [{"id": "only", "x0": 1, "y0": 1, "x1": 2, "y1": 2}]):
            raw = {"schema": "hd.r011.page.v1", "page_width": 10, "page_height": 10,
                   "world": "W0", "regions": regions,
                   "meta": {"n_regions": len(regions)}}
            obs = schema.validate_policy_input(raw)
            self.assertEqual(baselines.policy_r1(obs), [r["id"] for r in regions])


class InvarianceTests(unittest.TestCase):
    def test_permutation_and_id_rename_invariance(self):
        record = simulator.generate_page(3, "synthetic_dev", 20270112)
        for policy in (baselines.policy_r0, baselines.policy_r1, baselines.policy_r2_variant):
            mapped_results = []
            for seed in range(5):
                obs, mapping = observations.anonymize(
                    record, "W0", permutation_seed=20270114 + seed)
                output = policy(obs)
                reverse = mapping["anon_to_original"]
                mapped_results.append([reverse[token] for token in output])
            self.assertTrue(all(result == mapped_results[0] for result in mapped_results))
        obs, mapping = observations.anonymize(record, "W1", permutation_seed=123)
        output = baselines.policy_r1(obs)
        rename = {region.id: f"renamed-{i}" for i, region in enumerate(reversed(obs.regions))}
        transformed = observations.transform_observation(
            obs, rename=rename, permutation=list(reversed(range(len(obs.regions)))))
        renamed_output = baselines.policy_r1(transformed)
        self.assertEqual([rename[x] for x in output], renamed_output)

    def test_gt_change_does_not_change_observation_or_prediction(self):
        record = simulator.generate_page(4, "synthetic_dev", 20270112)
        record2 = dict(record)
        record2["gt_order"] = list(reversed(record["gt_order"]))
        obs1, map1 = observations.anonymize(record, "W0", permutation_seed=99)
        obs2, map2 = observations.anonymize(record2, "W0", permutation_seed=99)
        self.assertEqual(obs1.as_dict(), obs2.as_dict())
        out1 = baselines.policy_r1(obs1)
        out2 = baselines.policy_r1(obs2)
        self.assertEqual([map1["anon_to_original"][x] for x in out1],
                         [map2["anon_to_original"][x] for x in out2])

    def test_duplicate_geometry_is_flagged_not_silently_dropped(self):
        record = simulator.generate_page(5, "synthetic_dev", 20270112)
        from heuristicdoc.reading_order.simulator import _fault_duplicate
        _fault_duplicate(record, random.Random(1))
        self.assertTrue(record["equivalence_groups"])
        self.assertTrue(any("duplicate_box" in item for item in record["faults"]))
        # Pairwise denominator excludes the indistinguishable duplicate pair.
        pair = metrics.pairwise_accuracy(["a", "b"], ["b", "a"], [["a", "b"]])
        self.assertEqual(pair["total"], 0)
        self.assertIsNone(pair["accuracy"])


class MatchingAndMetricTests(unittest.TestCase):
    def test_matching_independent_of_input_order(self):
        gt = [
            {"id": "g1", "x0": 0, "y0": 0, "x1": 10, "y1": 10},
            {"id": "g2", "x0": 20, "y0": 0, "x1": 30, "y1": 10},
        ]
        candidates = [
            {"id": "c2", "x0": 20, "y0": 0, "x1": 30, "y1": 10},
            {"id": "c1", "x0": 0, "y0": 0, "x1": 10, "y1": 10},
        ]
        a = matching.match_boxes(candidates, gt)
        b = matching.match_boxes(list(reversed(candidates)), list(reversed(gt)))
        self.assertEqual(a["mapping"], {"c2": "g2", "c1": "g1"})
        self.assertEqual(a["mapping"], b["mapping"])

    def test_hand_edit_distance_and_successors(self):
        self.assertEqual(metrics.levenshtein("abc", "acb"), 2)
        self.assertAlmostEqual(metrics.normalized_order_edit([1, 2, 3], [1, 3, 2]), 2 / 3)
        succ = metrics.successor_counts([1, 2, 3], [1, 3, 2])
        self.assertEqual((succ["matched"], succ["predicted"], succ["expected"]), (0, 2, 2))
        self.assertEqual(succ["precision"], 0.0)
        self.assertEqual(succ["recall"], 0.0)

    def test_kendall_reverse_and_pairwise_disagreement(self):
        rows = [
            metrics.evaluate_page([3, 2, 1], [1, 2, 3]),
            metrics.evaluate_page([1, 2, 3], [1, 2, 3]),
        ]
        self.assertEqual(rows[0]["kendall_tau"], -1.0)
        self.assertEqual(rows[0]["exact_match"], 0)
        self.assertEqual(rows[0]["pairwise_accuracy"], 0.0)
        summary = metrics.aggregate_page_metrics(rows)
        self.assertEqual(summary["em"], 0.5)
        self.assertAlmostEqual(summary["pairwise_accuracy"], 0.5)
        self.assertIsNone(metrics.kendall_tau([1], [1]))

    def test_region_pairs_different_from_em_and_zero_denominator(self):
        row = metrics.evaluate_page([1, 2, 4, 3], [1, 2, 3, 4])
        self.assertEqual(row["exact_match"], 0)
        self.assertAlmostEqual(row["pairwise_accuracy"], 5 / 6)
        self.assertAlmostEqual(row["order_edit"], 0.5)
        self.assertIsNone(metrics.evaluate_page([], [])["order_edit"])

    def test_invalid_output_is_penalized_not_removed(self):
        row = metrics.evaluate_page([], [1, 2, 3], valid=False)
        self.assertFalse(row["valid"])
        self.assertEqual(row["exact_match"], 0)
        self.assertEqual(row["order_edit"], 1.0)
        self.assertEqual(row["pairwise_accuracy"], 0.0)


class GeneratorAndLedgerTests(unittest.TestCase):
    def test_template_family_holdout_disjoint_and_all_families_generate(self):
        dev_names = set()
        for family in simulator.DEV_TEMPLATES:
            record = simulator.generate_page(0, "synthetic_dev", 20270112, family=family)
            dev_names.add(record["template_family"])
            self.assertGreaterEqual(len(record["candidate_regions"]), 2)
        holdout_names = set()
        for family in simulator.HOLDOUT_TEMPLATES:
            record = simulator.generate_page(0, "synthetic_holdout", 20270112, family=family)
            holdout_names.add(record["template_family"])
            self.assertGreaterEqual(len(record["candidate_regions"]), 2)
        self.assertTrue(dev_names.isdisjoint(holdout_names))

    def test_ten_ambiguity_pairs_same_observation_different_order(self):
        pairs = simulator.ambiguity_pairs(count=10)
        self.assertEqual(len(pairs), 20)
        for i in range(0, 20, 2):
            a, b = pairs[i], pairs[i + 1]
            self.assertEqual(
                [(r["x0"], r["y0"], r["x1"], r["y1"]) for r in a["candidate_regions"]],
                [(r["x0"], r["y0"], r["x1"], r["y1"]) for r in b["candidate_regions"]],
            )
            self.assertEqual(
                [r["coarse_type"] for r in a["candidate_regions"]],
                [r["coarse_type"] for r in b["candidate_regions"]],
            )
            self.assertNotEqual(a["gt_order"], b["gt_order"])
        # W0 observations remain byte-identical apart from shuffle randomness.
        obs_a, map_a = observations.anonymize(pairs[0], "W0", permutation_seed=7)
        obs_b, map_b = observations.anonymize(pairs[1], "W0", permutation_seed=7)
        self.assertEqual(obs_a.as_dict(), obs_b.as_dict())

    def test_budget_reserve_nonrefundable_and_cap(self):
        with tempfile.TemporaryDirectory() as temp:
            ledger = BudgetLedger(Path(temp) / "budget.jsonl")
            self.assertEqual(ledger.reserve("x", 3, 5, reason="first")["remaining"], 2)
            with self.assertRaises(BudgetExceeded):
                ledger.reserve("x", 3, 5, reason="over")
            self.assertEqual(ledger.used("x"), 3)
            self.assertEqual(ledger.reserve("x", 2, 5, reason="second")["remaining"], 0)
            self.assertEqual(ledger.used("x"), 5)
            self.assertEqual(len(ledger.entries()), 2)

    def test_trial_ledger_append_only(self):
        with tempfile.TemporaryDirectory() as temp:
            ledger = TrialLedger(Path(temp) / "trials.jsonl")
            base = {field: None for field in TrialLedger.REQUIRED}
            base.update({"trial_id": "t1", "change_type": "STRUCTURAL_EDIT"})
            ledger.append(base)
            with self.assertRaises(ValueError):
                ledger.append(base)
            self.assertEqual(len(ledger.entries()), 1)


if __name__ == "__main__":
    unittest.main()
