"""Synthetic tests for the R006 offline closeout audit helpers."""
import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from scripts.r006 import closeout


class Closeout(unittest.TestCase):
    def test_slot_prefixes_keep_full_and_full2_apart(self):
        names = ["warmup-1.json", "five-1.json", "retry-5.json", "five-extra-5.json",
                 "full-0001.json", "full2-0001.json"]
        self.assertEqual([closeout.slot_prefix(n) for n in names],
                         ["warmup", "five", "retry", "five-extra", "full", "full2"])

    def test_ledger_counts_and_unique_claims(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "slots").mkdir()
            (root / "results").mkdir()
            (root / "slots" / "warmup-1.json").write_text("{}")
            (root / "slots" / "full2-0001.json").write_text("{}")
            (root / "results" / "warmup-1.json").write_text("{}")
            events = [{"event": "claim", "slot": "warmup-1", "meta": {"stage": "warmup"}},
                      {"event": "claim", "slot": "full2-0001", "meta": {"stage": "full2"}},
                      {"event": "finish", "slot": "warmup-1"}]
            (root / "events.jsonl").write_text("\n".join(json.dumps(e) for e in events) + "\n")
            got = closeout.ledger_summary(root)
            self.assertEqual(got["total_claimed"], 2)
            self.assertEqual(got["total_finished"], 1)
            self.assertEqual(got["claimed_by_prefix"], {"full2": 1, "warmup": 1})
            self.assertEqual(got["claim_events"], 2)

    def test_group_summary_uses_original_correct_and_exact_sources(self):
        rows = [
            {"source": "a", "table": "a:t0", "a": "C", "exact_a": True, "exact_b": True},
            {"source": "a", "table": "a:t0", "a": "C", "exact_a": True, "exact_b": True},
            {"source": "b", "table": "b:t0", "a": "W", "exact_a": False, "exact_b": False},
            {"source": "c", "table": "c:t0", "a": "C", "exact_a": False, "exact_b": False},
        ]
        got = closeout.group_summary(rows)
        self.assertEqual(got["source_groups_total"], 3)
        self.assertEqual(got["source_groups_with_original_correct_cells"], 2)
        self.assertEqual(got["source_groups_with_original_exact_tables"], 1)
        self.assertAlmostEqual(got["one_sided_95_cell_sources"], 1 - 0.05 ** 0.5)
        self.assertAlmostEqual(got["one_sided_95_table_sources"], 0.95)

    def test_multiset_extra_is_an_upper_bound_not_a_promise(self):
        got = closeout.multiset_extra(Counter({"a": 2, "b": 1}), Counter({"a": 1, "b": 1, "c": 1}), 1)
        self.assertEqual(got["pairs"], 2)
        self.assertEqual(got["extra"], 1)
        self.assertEqual(got["ambiguous_pairs"], 1)

    def test_trace_case_is_aggregate_only(self):
        tr = {"case": "PEG_500", "terminal": "ok", "action": "compat_resume",
              "primary": {"boxes": 3, "obligation_count": 2, "regions": {"r0": "ok", "r1": "peg500"}},
              "resolved": {"r0": {"method": "reuse", "nonempty": True},
                           "r1": {"method": "compat", "nonempty": True}},
              "extra": {"recovery": {"region_details": {"r1": {"method": "compat", "cli_generated_tokens": 7, "replacement_chars": 1}}}}}
        got = closeout.trace_case(tr)
        self.assertEqual(got["primary_states"], {"ok": 1, "peg500": 1})
        self.assertEqual(got["resolved_methods"], {"compat": 1, "reuse": 1})
        self.assertEqual(got["compat_generated_tokens"], 7)
        self.assertEqual(got["compat_replacement_chars"], 1)


if __name__ == "__main__":
    unittest.main()
