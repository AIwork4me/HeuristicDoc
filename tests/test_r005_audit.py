"""R005 second-submission audit tests.

Two kinds, both offline:

1. unit tests on hand-built grids and contexts (no images, no datasets): the two abstain-return
   paths the review asked to verify ("delete an empty row first, then a later step abstains" and
   "abstain before anything is modified"), and the audit's labelling / classification helpers;
2. consistency of the committed evidence (reports/r005/audit.json) with the committed scoring
   (reports/r005/results.json) — the fault-repair sums, the 479-abstention breakdown, the
   fixed-denominator matrix sum and the layout-CV figures.
"""
import copy
import json
import math
import unittest
from pathlib import Path

from scripts.r005 import audit as AU, faults, judge as J, otsl, repair

ROOT = Path(__file__).resolve().parents[1]


def _ctx(bands, clusters, w=1000, h=400, ruled=False):
    return {"ruled": ruled, "bands": bands, "clusters": clusters, "size": (w, h), "h_rules": []}


def _grid(rows):
    return [[{"text": t} for t in row] for row in rows]


def _rb(M):
    return otsl.to_otsl(faults.anchors(M))


class AbstainReturnPathTests(unittest.TestCase):
    """The review asked to verify both paths on self-made samples; the frozen code is not modified."""

    def test_full_abstain_returns_the_input_byte_identical(self):
        M = _grid([["A", "B", "C"], ["1", "2", "3"], ["4", "5", "6"]])
        ctx = _ctx(bands=[0, 100], clusters=[[(0, 10)]])          # 1 text line for 3 grid rows
        N, dec = repair.repair_P2(copy.deepcopy(M), ctx)
        self.assertTrue(dec["abstain"])                            # row_bands …
        self.assertFalse(dec["changed"])
        self.assertEqual(_rb(N), _rb(M))                           # nothing was modified
        self.assertEqual(faults.text_units(N), faults.text_units(M))

    def test_empty_row_deleted_first_then_a_later_step_abstains(self):
        """The unguarded early step keeps its deletion; the abstain flags the LATER failure only."""
        M = _grid([["12", "3.5", "7"], ["", "", ""], ["13", "4.5", "8"]])
        ctx = _ctx(bands=[0, 100], clusters=[[(0, 10)]])           # 2 text lines for 3 grid rows
        N, dec = repair.repair_P2(copy.deepcopy(M), ctx)
        self.assertEqual(dec["abstain"], "no_header_row")          # the post-deletion inference fails
        self.assertFalse(dec["changed"])                           # 'changed' means "a repair was adopted"
        self.assertNotEqual(_rb(N), _rb(M))                        # … but the returned grid IS modified
        self.assertEqual(len(N), 2)                                # the empty row is gone
        self.assertEqual(faults.text_units(N), faults.text_units(M))
        # and the deletion is exactly the documented partial modification: both numeric rows survive
        self.assertEqual([c["text"] for c in N[0]], ["12", "3.5", "7"])
        self.assertEqual([c["text"] for c in N[1]], ["13", "4.5", "8"])


class AuditHelperTests(unittest.TestCase):
    def test_kind_of_content_classes(self):
        self.assertEqual(sorted(AU.kind_of("1,234.56元")), ["amount", "numeric", "unit"])
        self.assertEqual(sorted(AU.kind_of("−47,509.09")), ["amount", "numeric", "signed"])
        self.assertEqual(sorted(AU.kind_of("−259.54")), ["numeric", "signed"])
        self.assertEqual(sorted(AU.kind_of("85.8%")), ["numeric", "unit"])
        self.assertEqual(sorted(AU.kind_of("丙酮")), [])
        self.assertIn("signed", AU.kind_of("-5"))

    def _dense(self, rows):
        p = otsl.from_otsl(_rb(_grid(rows)))
        return J.dense_from_grid(p["grid"])

    def test_label_sample_labels_correct_misbound_unaligned_ambiguous(self):
        M_gt = self._dense([["H1", "H2", "H3"], ["a", "b", "c"], ["d", "d", "e"]])
        paths = [["H1"], ["H2"], ["H3"]]
        # swapped b/c: the monotone matching pairs a and c; b loses its seat, c lands under H2
        M_pred = self._dense([["H1", "H2", "H3"], ["a", "c", "b"], ["d", "d", "e"]])
        labels, extras = AU.label_sample(M_pred, M_gt, 1, paths)
        self.assertEqual(labels[(1, 0)], "correct")
        self.assertEqual(labels[(1, 1)], "unaligned")              # b is not matched in the swapped row
        self.assertEqual(labels[(1, 2)], "misbound")               # c pairs under the H2 column
        self.assertEqual(labels[(2, 0)], "ambiguous")              # duplicate text in the GT row
        self.assertEqual(labels[(2, 1)], "ambiguous")
        self.assertEqual(labels[(2, 2)], "correct")
        self.assertEqual(extras, 1)                                # only the unseated 'b'; the d's are ambiguity-bound
        # a lost cell and an extra predicted cell
        M_pred2 = self._dense([["H1", "H2", "H3"], ["a", "b", "x"]])
        labels2, extras2 = AU.label_sample(M_pred2, M_gt, 1, paths)
        self.assertEqual(labels2[(1, 0)], "correct")
        self.assertEqual(labels2[(1, 1)], "correct")
        self.assertEqual(labels2[(1, 2)], "unaligned")             # 'c' is gone from the row
        self.assertEqual(extras2, 1)                               # 'x' pairs with nothing
        self.assertEqual(len(labels2), 6)                          # the matrix must cover the whole GT row set

    def test_table_migration_classification(self):
        sid, kinds = "s", {("s", 1, 0): ["numeric"], ("s", 1, 1): ["numeric"], ("s", 1, 2): []}
        lab0 = {(1, 0): "misbound", (1, 1): "correct", (1, 2): "correct"}
        lab2 = {(1, 0): "correct", (1, 1): "misbound", (1, 2): "correct"}
        t = AU._table_binding_migration(sid, {"template": "t", "variant": "orig", "faults": []}, lab0, lab2, kinds)
        self.assertEqual((t["repaired"], t["broken"], t["class"]), (1, 1, "有得有失"))
        lab2_b = {(1, 0): "misbound", (1, 1): "unaligned", (1, 2): "correct"}
        t2 = AU._table_binding_migration(sid, {"template": "t", "variant": "orig", "faults": []}, lab0, lab2_b, kinds)
        self.assertEqual((t2["repaired"], t2["broken"], t2["class"]), (0, 1, "仅恶化"))


class AuditEvidenceConsistencyTests(unittest.TestCase):
    """The committed audit.json must agree with the committed results.json."""

    def _load(self):
        ap, rp = ROOT / "reports" / "r005" / "audit.json", ROOT / "reports" / "r005" / "results.json"
        if not ap.is_file() or not rp.is_file():
            self.skipTest("audit.json / results.json not generated yet")
        return json.loads(ap.read_text(encoding="utf8")), json.loads(rp.read_text(encoding="utf8"))

    def test_fixed_denominator_matrix_sums_to_the_common_gt(self):
        a, res = self._load()
        A = a["A_binding"]
        self.assertEqual(A["matrix_sum_check"], A["common_gt_cells"])
        self.assertEqual(sum(A["matrix"].values()), A["common_gt_cells"])
        # the common GT count is the frozen cell-position denominator
        self.assertEqual(A["common_gt_cells"], res["runs"]["final"]["P2"]["overall"]["cell_pos"][1])
        # every migration is labelled with one of the four labels on both sides
        for k in A["matrix"]:
            a0, a1 = k.split("→")
            self.assertIn(a0, set(AU.LABEL_CN.values()))
            self.assertIn(a1, set(AU.LABEL_CN.values()))

    def test_abstention_breakdown_matches_the_scoring(self):
        a, res = self._load()
        B = a["B_abstain"]
        o = res["runs"]["final"]["P2"]["overall"]
        self.assertEqual(B["abstained_total"], o["abstained"])
        self.assertEqual(sum(B["categories"].values()), o["abstained"])
        self.assertTrue(B["text_multiset_preserved"])
        # the modified-then-stopped records are exactly the extra_row+split_col family that the
        # scoring counts BOTH as abstained and as wrong_to_other_wrong
        mod = {d["id"] for d in B["modified_detail"]}
        self.assertEqual(len(mod), 6)
        w2o = {c["id"]: c["faults"] for c in res["runs"]["final"]["P2"]["counterexamples"]}
        from collections import Counter
        fam = {i for i, f in w2o.items() if sorted(f) == ["extra_row", "split_col"]}
        self.assertEqual(len(fam), 6)
        self.assertEqual(mod, fam)
        for d in B["modified_detail"]:
            self.assertFalse(d["changed_flag"])                    # the flag means "a repair was adopted"
            self.assertEqual(d["bucket"], "wrong_to_other_wrong")
            self.assertEqual(d["pred_rows"], d["input_rows"] - 1)  # exactly the empty-row deletion

    def test_fault_repair_sums_used_in_the_report(self):
        _, res = self._load()
        bf = res["runs"]["final"]["P2"]["by_fault"]
        single = sum(v["buckets"]["wrong_to_right"] for k, v in bf.items() if "+" not in k)
        dual = sum(v["buckets"]["wrong_to_right"] for k, v in bf.items() if "+" in k)
        self.assertEqual((single, dual, single + dual), (76, 8, 84))
        self.assertEqual(bf["split_col"]["buckets"]["stays_wrong"], 25)
        self.assertEqual(bf["header_span"]["buckets"]["stays_wrong"], 9)
        self.assertEqual(bf["cell_dup"]["buckets"]["stays_wrong"], 0)

    def test_two_evaluation_sets_and_cv_figures(self):
        a, res = self._load()
        C = a["C_two_evals"]
        self.assertEqual(C["images_identical"], 900)
        self.assertEqual(C["repair_sets"]["intersection"], 84)
        self.assertEqual(C["repair_sets"]["only_eval1"], [])
        self.assertEqual(C["repair_sets"]["only_eval2"], [])
        self.assertEqual(C["p0_flips"]["n"], 93)
        self.assertEqual(C["abstentions"]["gained_reasons"], {"rowspans": 39})
        # the encoding of every delivered set is the fixed one: no clean spanned input lost its markers
        for sp in ("dev", "challenge", "final"):
            e = C["encoding_version_per_set"][sp]
            self.assertEqual(e["clean_samples_p0_wrong"], 0, sp)
            self.assertEqual(e["clean_spanned_inputs_without_span_marker"], 0, sp)
        self.assertEqual(C["encoding_version_per_set"]["final_eval1_kept_runs"]["clean_spanned_inputs_without_span_marker"],
                         C["encoding_version_per_set"]["final"]["clean_spanned_sources_with_spans_in_gt"] * 3)
        # the layout-CV numbers recompute from the committed per-page data
        cv = C["timing_and_memory"]["layout_cv"]
        pg = res["r006"]["evidence"]["layout_per_page_ms"]
        self.assertEqual(cv["pages"], len(pg))
        mu = sum(pg) / len(pg)
        cv12 = math.sqrt(sum((x - mu) ** 2 for x in pg) / len(pg)) / mu
        self.assertEqual(cv["all12_cv_pct"], round(100 * cv12, 2))
        warm = pg[1:]
        muw = sum(warm) / len(warm)
        self.assertEqual(cv["warm11_range_pct"], round(100 * (max(warm) - min(warm)) / muw, 2))


if __name__ == "__main__":
    unittest.main()
