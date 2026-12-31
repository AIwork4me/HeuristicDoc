"""Synthetic-only checks for rocm_metrics. No model, Docker or benchmark pages."""
from copy import deepcopy
import unittest

from rocm_metrics import evaluate


def fixture():
    fake_metric = {
        "text_block": {"all": {"Edit_dist": {"ALL_page_avg": .04, "ALL": .99}}},
        "reading_order": {"all": {"Edit_dist": {"ALL_page_avg": .23, "ALL": .01}}},
        "display_formula": {"page": {"CDM": {"ALL": .95}}, "all": {"CDM": {"ALL": .1}}},
        "table": {
            "page": {"TEDS": {"ALL": .91}, "TEDS_structure_only": {"ALL": .96}},
            "all": {"TEDS": {"ALL": .2}, "TEDS_structure_only": {"ALL": .3}},
        },
    }
    counters = dict(timeout_case_count=0, error_case_count=0, exception_case_count=0)
    fake_stage = {
        "page_match": {"page_count": 4, "fallbacks": {"quick_match_timeout": {"count": 0}}},
        "metrics": {
            "display_formula": {"CDM": dict(counters, sample_count=7)},
            "table": {"TEDS": dict(counters, sample_count=3)},
        },
    }
    return fake_metric, fake_stage, {"notebook_metric_summary": {"overall_notebook": 94}}


class RocmMetricsTests(unittest.TestCase):
    def test_reported_units_correct_aggregates_and_no_mutation(self):
        data = fixture()
        original = deepcopy(data)
        result = evaluate(*data, pages=4)
        self.assertEqual(data, original)
        self.assertEqual(result["six_metrics"], dict(overall=94, text_edit=.04, order_edit=.23,
                                                    cdm=95, teds=91, teds_s=96))
        self.assertEqual(result["overall_source"], "reported")
        self.assertEqual(result["sample_counts"], {"cdm": 7, "teds": 3})
        self.assertEqual(result["page_count"], 4)
        self.assertEqual(result["quick_match_timeout_count"], 0)
        self.assertEqual(result["warnings"], [])

    def test_missing_overall_derives_only_from_components(self):
        metric, stage, _ = fixture()
        for summary in (None, {}, {"notebook_metric_summary": {}}):
            result = evaluate(metric, stage, summary, 4)
            self.assertEqual(result["six_metrics"]["overall"], 94)
            self.assertEqual(result["overall_source"], "derived")

    def test_reported_rounding_and_invalid_present_overall(self):
        metric, stage, summary = fixture()
        metric["table"]["page"]["TEDS"]["ALL"] = .92
        for value in (94.33, 94 + 1 / 3):
            summary["notebook_metric_summary"]["overall_notebook"] = value
            result = evaluate(metric, stage, summary, 4)
            self.assertEqual(result["six_metrics"]["overall"], value)
            self.assertAlmostEqual(result["computed_overall"], 94 + 1 / 3)
        for value in (None, 94.34, .9433, 105, -1, True, "94.33", float("nan"), float("inf")):
            summary["notebook_metric_summary"]["overall_notebook"] = value
            with self.assertRaises(ValueError):
                evaluate(metric, stage, summary, 4)

    def test_no_pooled_substitution_and_invalid_numbers(self):
        paths = [("display_formula", "page", "CDM", "ALL"),
                 ("table", "page", "TEDS", "ALL"),
                 ("table", "page", "TEDS_structure_only", "ALL"),
                 ("text_block", "all", "Edit_dist", "ALL_page_avg"),
                 ("reading_order", "all", "Edit_dist", "ALL_page_avg")]
        for path in paths:
            metric, stage, _ = fixture()
            node = metric[path[0]][path[1]][path[2]]
            del node[path[-1]]
            with self.assertRaises(ValueError):
                evaluate(metric, stage, None, 4)
            for value in (None, True, "0.5", 1.001, -1, 92, float("nan"), float("inf")):
                node[path[-1]] = value
                with self.assertRaises(ValueError):
                    evaluate(metric, stage, None, 4)

    def test_page_count_is_strict(self):
        for bad in (True, None, "4", 4.0, 0, -1, 5):
            metric, stage, summary = fixture()
            with self.assertRaises(ValueError):
                evaluate(metric, stage, summary, bad)
            stage["page_match"]["page_count"] = bad
            with self.assertRaises(ValueError):
                evaluate(metric, stage, summary, 4)

    def test_stage_counts_are_required_for_both_metrics(self):
        for kind, name in (("display_formula", "CDM"), ("table", "TEDS")):
            for key in ("sample_count", "timeout_case_count", "error_case_count", "exception_case_count"):
                metric, stage, summary = fixture()
                counters = stage["metrics"][kind][name]
                del counters[key]
                with self.assertRaises(ValueError):
                    evaluate(metric, stage, summary, 4)
                for bad in (None, False, "0", -1, 0.0, 0 if key == "sample_count" else 1):
                    counters[key] = bad
                    with self.assertRaises(ValueError):
                        evaluate(metric, stage, summary, 4)

    def test_match_timeout_is_separate_from_metric_timeouts(self):
        metric, stage, summary = fixture()
        node = stage["page_match"]["fallbacks"]["quick_match_timeout"]
        node["count"] = 2
        reported = evaluate(metric, stage, summary, 4)
        self.assertEqual(reported["quick_match_timeout_count"], 2)
        self.assertIn("quick_match_timeout.count=2", reported["warnings"][0])
        del node["count"]
        missing = evaluate(metric, stage, summary, 4)
        self.assertIsNone(missing["quick_match_timeout_count"])
        self.assertTrue(missing["warnings"])
        for bad in (None, False, -1, 1.0, "0"):
            node["count"] = bad
            with self.assertRaises(ValueError):
                evaluate(metric, stage, summary, 4)

    def test_malformed_nested_objects(self):
        metric, stage, summary = fixture()
        for args in (([], stage, summary), (metric, None, summary), (metric, stage, []),
                     (metric, stage, {"notebook_metric_summary": None})):
            with self.assertRaises(ValueError):
                evaluate(*args, pages=4)
        stage["page_match"]["fallbacks"] = []
        with self.assertRaises(ValueError):
            evaluate(metric, stage, summary, 4)


if __name__ == "__main__":
    unittest.main()
