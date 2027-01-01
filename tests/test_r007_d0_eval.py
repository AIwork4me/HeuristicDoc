"""Unit checks for the private R007-D0 reconciliation helpers."""
import unittest

from scripts.r007 import d0_eval


class D0EvalHelperTests(unittest.TestCase):
    def test_percentile_is_nearest_rank(self):
        values = [5.0, 1.0, 4.0, 2.0, 3.0]
        self.assertEqual(d0_eval.pct(values, 0.5), 3.0)
        self.assertEqual(d0_eval.pct(values, 0.95), 5.0)

    def test_post_forward_error_is_counted_but_logged_call_is_not_trusted(self):
        self.assertEqual(d0_eval.confirmed_v4({"v4_calls": 1}), 1)
        self.assertEqual(d0_eval.confirmed_v4({
            "v4_calls": 0, "status": "error:ValueError", "error": "empty crop block"}), 1)
        self.assertEqual(d0_eval.confirmed_v4({
            "v4_calls": 0, "status": "error:ValueError", "error": "missing image"}), 0)

    def test_timing_summary_uses_all_pages_and_keeps_missing_subtimers(self):
        rows = [
            {"total_ms": 100.0, "student_ms": 20.0, "read_ms": 1.0, "v4_ms": 80.0, "prep_ms": 2.0},
            {"total_ms": 200.0, "student_ms": 30.0, "read_ms": 2.0, "v4_ms": 150.0, "prep_ms": 5.0},
            {"total_ms": 300.0, "student_ms": 40.0, "read_ms": None, "v4_ms": None, "prep_ms": None},
        ]
        out = d0_eval.timing_summary(rows)
        self.assertEqual(out["pages"], 3)
        self.assertEqual(out["sum_ms"], 600.0)
        self.assertEqual(out["p50_ms"], 200.0)
        self.assertEqual(out["student_sum_ms"], 90.0)
        self.assertEqual(out["v4_ms_available"], 2)
        self.assertEqual(out["v4_ms_sum_ms"], 230.0)

    def test_source_cluster_bootstrap_is_deterministic(self):
        keys = [{"group": "a"}, {"group": "a"}, {"group": "b"}]
        t = [{"total_ms": 10.0, "student_ms": 1.0},
             {"total_ms": 20.0, "student_ms": 2.0},
             {"total_ms": 30.0, "student_ms": 3.0}]
        h = [{"total_ms": 9.0}, {"total_ms": 19.0}, {"total_ms": 29.0}]
        x = d0_eval.cluster_bootstrap(keys, t, h, reps=1000)
        y = d0_eval.cluster_bootstrap(keys, t, h, reps=1000)
        self.assertEqual(x, y)
        self.assertEqual(x["reps"], 1000)
        self.assertEqual(x["sources"], 2)
        self.assertEqual(x["invalid_reps"], 0)
        self.assertGreater(x["raw_measured_net_saved_ms"]["mean"], 0)


if __name__ == "__main__":
    unittest.main()
