"""R011-D freeze/replay utilities and audit aggregation smoke tests."""
from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from heuristicdoc.reading_order import simulator
from scripts.r011 import audit, freeze
from scripts.r011.policy_loader import load_policy_at_commit


class FreezeTests(unittest.TestCase):
    def test_policy_loader_reads_frozen_git_source(self):
        policy, digest, source = load_policy_at_commit(
            "e705b0c71f69737f331dc29d4a8366c02c7c88b4",
            "heuristicdoc/reading_order/policies/candidate_d.py",
            "r011_test_frozen_d",
        )
        self.assertEqual(len(digest), 64)
        self.assertIn("candidate_d-v2-band-column-grammar", source)
        record = simulator.generate_page(0, "synthetic_dev", 20270112)
        output = policy(  # the policy needs the validated observation contract
            __import__("heuristicdoc.reading_order.observations", fromlist=["x"]).anonymize(
                record, "W0", permutation_seed=7)[0]
        )
        self.assertEqual(len(output), len(record["candidate_regions"]))
        self.assertEqual(len(set(output)), len(output))

    def test_readonly_receipt_cannot_be_overwritten(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "receipt.json"
            freeze._write_readonly(path, {"a": 1})
            self.assertEqual(path.read_text("utf-8"), "{\n  \"a\": 1\n}\n")
            with self.assertRaises(FileExistsError):
                freeze._write_readonly(path, {"a": 2})
            self.assertEqual(path.stat().st_size, len("{\n  \"a\": 1\n}\n"))


class AuditAggregationTests(unittest.TestCase):
    def test_paired_delta_reports_degenerate_draws(self):
        rows_a = [
            {"page_key": "p1", "valid": True, "order_edit": 0.2, "source": "s1", "template_family": "f"},
            {"page_key": "p2", "valid": True, "order_edit": 0.4, "source": "s2", "template_family": "f"},
        ]
        rows_b = [
            {"page_key": "p1", "valid": True, "order_edit": 0.5, "source": "s1", "template_family": "f"},
            {"page_key": "p2", "valid": True, "order_edit": 0.4, "source": "s2", "template_family": "f"},
        ]
        result = audit._paired_delta(rows_a, rows_b, cluster_key="source")
        self.assertEqual(result["paired_pages"], 2)
        self.assertEqual(result["valid_deltas"], 2)
        self.assertAlmostEqual(result["macro_order_edit_a"], 0.3)
        self.assertAlmostEqual(result["macro_order_edit_b"], 0.45)
        self.assertAlmostEqual(result["macro_delta_a_minus_b"], -0.15)
        self.assertEqual(result["bootstrap"]["draws"], 2000)
        self.assertEqual(result["bootstrap"]["seed"], 20270113)
        self.assertEqual(result["bootstrap"]["clusters"], 2)

    def test_full_comparable_em_drop_ignores_partial_pages(self):
        rows_a = [
            {"page_key": "p1", "full_comparable": True, "exact_match": 1},
            {"page_key": "p2", "full_comparable": True, "exact_match": 0},
            {"page_key": "p3", "full_comparable": False, "exact_match": 0},
        ]
        rows_t = [
            {"page_key": "p1", "full_comparable": True, "exact_match": 1},
            {"page_key": "p2", "full_comparable": True, "exact_match": 0},
            {"page_key": "p3", "full_comparable": False, "exact_match": 0},
        ]
        result = audit._full_em(rows_a, rows_t)
        self.assertEqual(result["full_comparable_pages"], 2)
        self.assertAlmostEqual(result["em_drop_pp"], 0.0)

if __name__ == "__main__":
    unittest.main()
