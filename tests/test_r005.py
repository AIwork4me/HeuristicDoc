"""R005 · tests: simulator reproducibility, fault injector, judge negative controls, final-set guard,
algorithm invariants. Everything runs on small generated samples in a temporary directory; nothing
reads runs/r005/final or any real trace."""
import copy
import json
import random
import tempfile
import unittest
from pathlib import Path

from scripts.r005 import dataset, faults, judge as J, otsl, pixels, repair, tsim

ROOT = Path(__file__).resolve().parents[1]


def _render(split, index, variant="orig"):
    spec = tsim.build(split, index)
    rng = random.Random(tsim.stable_seed(split, index, "content"))
    img, gt = tsim.render(spec, rng)
    im, _ = tsim.apply_variant(img, variant, random.Random(1))
    return spec, img, gt, im


class SimulatorTests(unittest.TestCase):
    def test_same_seed_same_pixels_and_truth(self):
        for idx in (0, 7, 23):
            _, img1, gt1, _ = _render("dev", idx)
            _, img2, gt2, _ = _render("dev", idx)
            self.assertEqual(img1.tobytes(), img2.tobytes())
            self.assertEqual(gt1["grid"], gt2["grid"])
            self.assertEqual(gt1["header_paths"], gt2["header_paths"])

    def test_every_template_renders_a_tiling_grid_with_header_paths(self):
        seen = set()
        for idx in range(120):
            spec = tsim.build("dev", idx)
            seen.add(spec.template)
            _, img, gt, _ = _render("dev", idx)
            n_cols = gt["n_cols"]
            for row in gt["grid"]:
                self.assertEqual(sum(c["colspan"] for c in row), n_cols, (idx, spec.template))
            self.assertEqual(len(gt["header_paths"]), n_cols)
            for p in gt["header_paths"]:
                self.assertEqual(len(p), spec.header_levels)
            for cell in gt["cell_boxes"]:
                self.assertTrue(0 <= cell["box"][0] <= cell["box"][2] <= img.size[0])
                self.assertTrue(0 <= cell["box"][1] <= cell["box"][3] <= img.size[1])
            back = otsl.from_otsl(otsl.to_otsl(gt["grid"]))
            self.assertEqual((back["n_rows"], back["n_cols"]), (gt["n_rows"], gt["n_cols"]))
        self.assertEqual(seen, set(tsim.TEMPLATES))

    def test_variants_change_pixels_not_structure(self):
        base = None
        for v in tsim.VARIANTS:
            _, img, gt, im = _render("dev", 5, v)
            if base is None:
                base = (gt["grid"], img.tobytes())
            self.assertEqual(gt["grid"], base[0])
            if v != "orig":
                self.assertNotEqual(im.tobytes(), base[1])

    def test_coverage_families_map_to_templates(self):
        for fam, tpls in tsim.FAMILIES.items():
            self.assertTrue(tpls, fam)
            for t in tpls:
                self.assertTrue(t == "*" or t in tsim.TEMPLATES, (fam, t))


class DenseSpanTests(unittest.TestCase):
    def test_to_dense_keeps_spans_and_a_clean_table_round_trips(self):
        """Regression: the first version copied each spanned cell per position, so every merged header
        reached the algorithms without its <lcel> tags and P0 was judged wrong on clean spanned tables."""
        for idx in range(60):
            spec, img, gt, _ = _render("dev", idx)
            if spec.template not in ("merged_header", "multi_level_header", "merged_body"):
                continue
            M = faults.to_dense(gt["grid"])
            for row in M:
                seen = set()
                for c in range(1, len(row)):
                    if row[c] is row[c - 1]:
                        seen.add(id(row[c]))
            self.assertTrue(J.anchors_set(M), idx)
            N, rec = faults.inject(M, random.Random(0), policy={"p_clean": 1.0, "p_two": 0.0, "n_header": 1})
            self.assertEqual(rec, [])
            self.assertEqual(otsl.to_otsl(faults.anchors(N)), otsl.to_otsl(gt["grid"]), (idx, spec.template))
            self.assertEqual(sorted(otsl.from_otsl(otsl.to_otsl(faults.anchors(N)))["merged"]),
                             sorted((r, c, x["colspan"], x["rowspan"]) for r, row in enumerate(gt["grid"]) for c, x in _anchors_with_cols(row) if x["colspan"] > 1 or x["rowspan"] > 1))


def _anchors_with_cols(row):
    c = 0
    for cell in row:
        if cell.get("rowspan", 1) == 0:
            c += 1
            continue
        yield c, cell
        c += cell.get("colspan", 1)


class OtslTests(unittest.TestCase):
    def test_round_trip_with_spans_and_rowspans(self):
        grid = [[{"text": "A", "colspan": 2, "rowspan": 1}, {"text": "B", "colspan": 1, "rowspan": 1}],
                [{"text": "x", "colspan": 1, "rowspan": 2}, {"text": "y", "colspan": 1, "rowspan": 1}, {"text": "", "colspan": 1, "rowspan": 1}],
                [{"text": "", "colspan": 1, "rowspan": 0}, {"text": "z", "colspan": 1, "rowspan": 1}, {"text": "w", "colspan": 1, "rowspan": 1}]]
        text = otsl.to_otsl(grid)
        self.assertEqual(text, "<fcel>A<lcel><fcel>B<nl><fcel>x<fcel>y<ecel><nl><ucel><fcel>z<fcel>w<nl>")
        back = otsl.from_otsl(text)
        self.assertEqual(sorted(back["merged"]), [(0, 0, 2, 1), (1, 0, 1, 2)])


class FaultTests(unittest.TestCase):
    def setUp(self):
        self.spec, self.img, self.gt, _ = _render("dev", 8)
        self.M = faults.to_dense(self.gt["grid"])
        self.rng = random.Random(3)

    def test_every_fault_round_trips_and_keeps_its_record(self):
        for t in faults.TYPES:
            N, rec = faults.inject(self.M, self.rng, forced=[(t, None)])
            self.assertEqual(len(rec), 1)
            self.assertEqual(rec[0]["type"], t)
            back = otsl.from_otsl(otsl.to_otsl(faults.anchors(N)))
            self.assertEqual((back["n_rows"], back["n_cols"]), faults.shape(N), t)
            self.assertEqual(tuple(rec[0]["shape_after"]), tuple(faults.shape(N)))

    def test_structure_only_faults_preserve_every_text_unit(self):
        for t in ("phantom_col", "cell_shift", "wrong_header", "empty_deleted", "row_swap", "col_swap", "extra_row"):
            N, rec = faults.inject(self.M, self.rng, forced=[(t, None)])
            self.assertEqual(faults.text_units(N), faults.text_units(self.M), t)

    def test_text_changing_faults_are_the_declared_ones_only(self):
        changed = set()
        for t in faults.TYPES:
            N, _ = faults.inject(self.M, self.rng, forced=[(t, None)])
            if faults.text_units(N) != faults.text_units(self.M):
                changed.add(t)
        self.assertTrue(changed <= {"split_col", "merge_cols", "header_span", "header_dropped", "cell_dup"}, changed)

    def test_phantom_compensations(self):
        R, C = faults.shape(self.M)
        N, _ = faults.inject(self.M, self.rng, forced=[("phantom_col", {"k": 2, "header": "stretch_last", "n_header": 1})])
        self.assertEqual(faults.shape(N), (R, C + 1))
        hdr = faults.anchors(N)[0]
        self.assertEqual(hdr[-1]["colspan"], 2)                       # the last header stretches over the new column
        for r in range(1, R):
            self.assertFalse(N[r][2]["text"])                         # the hole sits at column 2 in every data row
        text = otsl.to_otsl(faults.anchors(N))
        self.assertIn("<lcel>", text)
        N2, _ = faults.inject(self.M, self.rng, forced=[("phantom_col", {"k": 2, "header": "shift", "n_header": 1})])
        self.assertIn("<fcel>Qty<ecel><fcel>", otsl.to_otsl(faults.anchors(N2)))

    def test_two_faults_sample_positions_against_the_current_shape(self):
        for idx in range(60):
            spec, img, gt, _ = _render("dev", idx)
            M = faults.to_dense(gt["grid"])
            rng = random.Random(idx)
            N, rec = faults.inject(M, rng, policy={"p_clean": 0.0, "p_two": 1.0, "n_header": 1})
            self.assertEqual(len(rec), 2)
            self.assertEqual(rec[1]["shape_before"], rec[0]["shape_after"])

    def test_inject_is_deterministic_and_clean_rate_is_recorded(self):
        a = faults.inject(self.M, random.Random(11))[1]
        b = faults.inject(self.M, random.Random(11))[1]
        self.assertEqual(a, b)
        N, rec = faults.inject(self.M, random.Random(5), forced=[])
        self.assertEqual(rec, [])


class JudgeNegativeControlTests(unittest.TestCase):
    """Every intended error must be caught by the metric that is supposed to catch it."""

    def setUp(self):
        self.spec, self.img, self.gt, self.im = _render("dev", 8)
        self.M_gt = faults.to_dense(self.gt["grid"])
        self.H = self.gt["header_rows"]
        self.paths = self.gt["header_paths"]

    def j(self, M_pred, M_in=None, decision=None):
        return J.judge_one(M_in or self.M_gt, M_pred, self.M_gt, self.H, self.paths, decision)

    def test_identical_prediction_is_stays_right(self):
        r = self.j(self.M_gt)
        self.assertTrue(r["structure_exact"] and r["rows_ok"] and r["cols_ok"] and r["spans"]["exact"])
        self.assertEqual(r["cell_pos"][0], r["cell_pos"][1])
        self.assertEqual(r["binding"][0], r["binding"][1])
        self.assertEqual(r["fidelity"]["fidelity"], 1.0)
        self.assertEqual(r["bucket"], "stays_right")

    def test_structure_right_but_binding_wrong(self):
        """Header texts permuted in place: every body cell keeps its position, none keeps its header."""
        M = [list(row) for row in self.M_gt]
        M[0] = [dict(c) for c in reversed(M[0])]
        r = self.j(M)
        self.assertFalse(r["structure_exact"])
        self.assertEqual(r["cell_pos"][0], r["cell_pos"][1])
        self.assertLess(r["binding"][0], r["binding"][1])
        self.assertEqual(r["bucket"], "right_to_wrong")

    def test_legitimate_empty_column_deleted(self):
        M, _ = faults.inject(self.M_gt, random.Random(1), forced=[("empty_deleted", {"r": 1, "c": 0})])
        # make a real legit empty column first
        spec, img, gt, im = _render("dev", 4)
        if not any(not c["text"] for c in gt["grid"][1]):
            self.skipTest("template has no empty cell")
        Mg = faults.to_dense(gt["grid"])
        c_empty = next(c for c, cell in enumerate(Mg[1]) if not cell["text"])
        N = [row[:c_empty] + row[c_empty + 1:] for row in Mg]
        r = J.judge_one(Mg, N, Mg, gt["header_rows"], gt["header_paths"])
        self.assertFalse(r["structure_exact"])
        self.assertFalse(r["cols_ok"])
        self.assertLess(r["cell_pos"][0], r["cell_pos"][1])
        self.assertEqual(r["bucket"], "right_to_wrong")

    def test_text_alteration_is_counted_as_a_key_field_loss(self):
        M = [list(row) for row in self.M_gt]
        r0 = next(c for c, cell in enumerate(M[1]) if cell["text"] and any(ch.isdigit() for ch in cell["text"]))
        M[1] = list(M[1]); M[1][r0] = {"text": M[1][r0]["text"].replace("−", "") if "−" in M[1][r0]["text"] else M[1][r0]["text"] + "0"}
        r = self.j(M)
        self.assertLess(r["fidelity"]["fidelity"], 1.0)
        self.assertGreaterEqual(r["fidelity"]["key_field_lost_or_added"], 1)
        self.assertEqual(r["bucket"], "right_to_wrong")

    def test_p0_on_faulted_input_is_stays_wrong(self):
        M_in, _ = faults.inject(self.M_gt, random.Random(2), forced=[("phantom_col", {"k": 1, "header": "stretch_last", "n_header": 1})])
        r = self.j(M_in, M_in)
        self.assertFalse(r["input_exact"])
        self.assertEqual(r["bucket"], "stays_wrong")

    def test_repair_bucket_and_other_wrong(self):
        M_in, _ = faults.inject(self.M_gt, random.Random(2), forced=[("phantom_col", {"k": 1, "header": "stretch_last", "n_header": 1})])
        self.assertEqual(self.j(self.M_gt, M_in)["bucket"], "wrong_to_right")
        other, _ = faults.inject(M_in, random.Random(2), forced=[("row_swap", {"r1": 1, "r2": 2, "n_header": 1})])
        self.assertEqual(self.j(other, M_in)["bucket"], "wrong_to_other_wrong")

    def test_ragged_prediction_is_undecidable(self):
        M = [list(row) for row in self.M_gt]
        M[1] = M[1][:-1]
        r = self.j(M)
        self.assertEqual(r["bucket"], "undecidable")

    def test_abstain_is_recorded_from_the_decision(self):
        r = self.j(self.M_gt, decision={"abstain": "ruled_table", "changed": False})
        self.assertTrue(r["abstained"])
        self.assertEqual(r["abstain_reason"], "ruled_table")

    def test_aggregate_rates(self):
        recs = [{"structure_exact": True, "input_exact": True, "rows_ok": True, "cols_ok": True, "cell_pos": [3, 3], "binding": [3, 3],
                 "spans": {"exact": True, "recall": 1.0, "precision": 1.0}, "fidelity": {"fidelity": 1.0, "key_field_lost_or_added": 0},
                 "bucket": "stays_right", "abstained": False},
                {"structure_exact": True, "input_exact": False, "rows_ok": True, "cols_ok": True, "cell_pos": [3, 3], "binding": [3, 3],
                 "spans": {"exact": True, "recall": 1.0, "precision": 1.0}, "fidelity": {"fidelity": 1.0, "key_field_lost_or_added": 0},
                 "bucket": "wrong_to_right", "abstained": False},
                {"structure_exact": False, "input_exact": True, "rows_ok": True, "cols_ok": True, "cell_pos": [2, 3], "binding": [2, 3],
                 "spans": {"exact": True, "recall": 1.0, "precision": 1.0}, "fidelity": {"fidelity": 1.0, "key_field_lost_or_added": 0},
                 "bucket": "right_to_wrong", "abstained": False},
                {"structure_exact": False, "input_exact": False, "rows_ok": True, "cols_ok": True, "cell_pos": [2, 3], "binding": [2, 3],
                 "spans": {"exact": True, "recall": 1.0, "precision": 1.0}, "fidelity": {"fidelity": 1.0, "key_field_lost_or_added": 0},
                 "bucket": "stays_wrong", "abstained": True}]
        a = J.aggregate(recs)
        self.assertEqual(a["n"], 4)
        self.assertEqual(a["repair_rate"], 0.5)
        self.assertEqual(a["damage_rate"], 0.5)
        self.assertEqual(a["abstain_rate"], 0.25)
        self.assertEqual(sum(a["buckets"].values()), 4)


class FinalSetGuardTests(unittest.TestCase):
    def test_final_refuses_without_unlock_or_freeze(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp, patch.object(dataset, "PREREG", Path(tmp) / "no-prereg.json"):
            with self.assertRaises(dataset.LockedSplit):
                dataset.generate("final", Path(tmp) / "f", n=1)
            with self.assertRaises(dataset.LockedSplit):
                dataset.generate("final", Path(tmp) / "f", n=1, unlock="final-after-freeze")
            self.assertFalse((Path(tmp) / "f" / "images").exists() and any((Path(tmp) / "f" / "images").iterdir()))
        # with a recorded freeze the unlock is still required
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(dataset.LockedSplit):
                dataset.generate("final", Path(tmp) / "f", n=1)

    def test_dev_and_challenge_generate_and_inputs_carry_only_otsl(self):
        with tempfile.TemporaryDirectory() as tmp:
            dataset.generate("dev", Path(tmp) / "dev", n=4, log=lambda *a: None)
            man = json.loads((Path(tmp) / "dev" / "inputs" / "manifest.json").read_text(encoding="utf8"))
            self.assertEqual({k for k in man["rows"][0]}, {"id", "image", "input"})
            for r in man["rows"]:
                self.assertEqual(set(json.loads((Path(tmp) / "dev" / r["input"]).read_text(encoding="utf8"))), {"otsl"})
            ids = dataset.load_inputs(Path(tmp) / "dev")
            self.assertEqual(len(ids), 4 * len(tsim.VARIANTS))
            self.assertEqual(len({i for i, _, _ in ids}), len(ids))

    def test_load_inputs_refuses_a_final_directory_without_unlock(self):
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp, patch.object(dataset, "PREREG", Path(tmp) / "no-prereg.json"):
            d = Path(tmp) / "finaldir"
            (d / "inputs").mkdir(parents=True)
            (d / "inputs" / "manifest.json").write_text(json.dumps({"split": "final", "rows": []}), encoding="utf8")
            with self.assertRaises(dataset.LockedSplit):
                dataset.load_inputs(d)
            with self.assertRaises(dataset.LockedSplit):
                dataset.load_inputs(d, unlock="final-after-freeze")      # no freeze recorded → still refused

    def test_input_with_extra_fields_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            dataset.generate("dev", Path(tmp) / "dev", n=1, log=lambda *a: None)
            p = Path(tmp) / "dev" / "inputs" / "dev-0000-orig.json"
            p.write_text(json.dumps({"otsl": "<fcel>a<nl>", "template": "x"}), encoding="utf8")
            with self.assertRaises(dataset.LockedSplit):
                dataset.load_inputs(Path(tmp) / "dev")


class AlgorithmInvariantTests(unittest.TestCase):
    """P0 is the identity; no algorithm ever changes a text unit; P1 / P2 repair the R004 pattern and
    keep a legitimate empty column; the equal-width-header counterexample is not re-ordered."""

    def _inputs(self, n=12):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        out = []
        dataset.generate("dev", Path(tmp.name) / "dev", n=n, log=lambda *a: None)
        for sid, img, text in dataset.load_inputs(Path(tmp.name) / "dev"):
            gt = json.loads((Path(tmp.name) / "dev" / "judge" / f"{sid}.json").read_text(encoding="utf8"))
            out.append((sid, str(img), text, gt))
        return out

    def _dense(self, text):
        p = otsl.from_otsl(text)
        return J.dense_from_cells([c for row in p["grid"] for c in row], p["n_rows"], p["n_cols"])

    def test_p0_is_the_identity(self):
        from PIL import Image
        for sid, img, text, gt in self._inputs(4):
            M = self._dense(text)
            ctx = pixels.analyse(Image.open(img), target_rows=len(M))
            N, dec = repair.repair_P0(M, ctx)
            self.assertFalse(dec["changed"])
            self.assertEqual(J.anchors_set(N), J.anchors_set(M))      # the OTSL reader strips cell text; compare grids

    def test_no_algorithm_changes_a_text_unit(self):
        from PIL import Image
        for sid, img, text, gt in self._inputs(12):
            M = self._dense(text)
            units = faults.text_units(M)
            ctx = pixels.analyse(Image.open(img), target_rows=len(M))
            for alg in ("P1", "A2", "P2", "P3"):
                N, dec = repair.ALGORITHMS[alg](M, ctx)
                self.assertEqual(faults.text_units(N), units, (alg, sid))

    def test_r004_pattern_is_repaired_and_a_legitimate_empty_column_is_kept(self):
        from PIL import Image
        cols = [tsim.Column("name", "材料"), tsim.Column("dec", "单价", width=1.6), tsim.Column("int", "库存", width=1.6), tsim.Column("unit", "单位")]
        spec = tsim.Spec("borderless_right_numeric", cols, 4, border="header_line")
        rng = random.Random(42)
        img, gt = tsim.render(spec, rng)
        M_gt = faults.to_dense(gt["grid"])
        M_in, _ = faults.inject(M_gt, rng, forced=[("phantom_col", {"k": 2, "header": "stretch_last", "n_header": 1})])
        ctx = pixels.analyse(img, target_rows=len(M_in))
        self.assertEqual(len(ctx["bands"]), len(M_in))
        for alg in ("P1", "P2"):
            N, dec = repair.ALGORITHMS[alg](copy.deepcopy(M_in), ctx)
            self.assertTrue(dec["changed"], alg)
            self.assertTrue(J.structure_exact(N, M_gt), alg)
        # the same table with a legitimate all-empty column and no compensation is left alone
        cols2 = cols + [tsim.Column("note", "备注", empty_prob=1.0)]
        spec2 = tsim.Spec("borderless_right_numeric", cols2, 4, border="header_line")
        img2, gt2 = tsim.render(spec2, random.Random(42))
        M2 = faults.to_dense(gt2["grid"])
        ctx2 = pixels.analyse(img2, target_rows=len(M2))
        for alg in ("P1", "P2"):
            N, dec = repair.ALGORITHMS[alg](copy.deepcopy(M2), ctx2)
            self.assertTrue(J.structure_exact(N, M2), (alg, dec))

    def test_equal_width_headers_are_not_reordered(self):
        """The counterexample that broke the first P2: three headers of near-identical width."""
        from PIL import Image
        cols = [tsim.Column("en", "Material", lang="en"), tsim.Column("int", "Qty"), tsim.Column("int", "Quantity"), tsim.Column("note", "Remarks", lang="en")]
        spec = tsim.Spec("mixed_lang", cols, 4, border="none", lang="en")
        img, gt = tsim.render(spec, random.Random(7))
        M = faults.to_dense(gt["grid"])
        ctx = pixels.analyse(img, target_rows=len(M))
        for alg in ("P1", "P2", "A2"):
            N, dec = repair.ALGORITHMS[alg](copy.deepcopy(M), ctx)
            self.assertTrue(J.structure_exact(N, M), (alg, dec))

    def test_algorithms_abstain_on_rowspans_and_multiline(self):
        from PIL import Image
        seen = set()
        for idx in range(40):
            spec, img, gt, _ = _render("dev", idx)
            if spec.template not in ("merged_body", "multiline"):
                continue
            seen.add(spec.template)
            M = faults.to_dense(gt["grid"])
            ctx = pixels.analyse(img, target_rows=len(M))
            for alg in ("P1", "P2"):
                N, dec = repair.ALGORITHMS[alg](copy.deepcopy(M), ctx)
                self.assertTrue(dec["abstain"] or J.structure_exact(N, M), (alg, idx, dec))
        self.assertEqual(seen, {"merged_body", "multiline"})


class IsolationReportTests(unittest.TestCase):
    def test_generated_splits_are_isolated(self):
        for sp in ("dev", "challenge"):
            d = ROOT / "runs" / "r005" / sp / "judge" / "isolation.json"
            if not d.is_file():
                self.skipTest(f"{sp} not generated")
            iso = json.loads(d.read_text(encoding="utf8"))
            self.assertEqual(iso["duplicate_content_within_split"], 0)
            self.assertTrue(all(v == 0 for v in iso["content_shared_with_other_splits"].values()))
            self.assertEqual(iso["variants_per_source"], 3)


class ReportConsistencyTests(unittest.TestCase):
    def test_every_generated_table_appears_verbatim_in_the_review(self):
        """The Markdown tables of reports/r005/REVIEW.md are rendered from results.json; they must match verbatim."""
        from scripts.r005 import summarize
        rp = ROOT / "reports" / "r005" / "results.json"
        if not rp.is_file():
            self.skipTest("results.json not generated yet")
        res = json.loads(rp.read_text(encoding="utf8"))
        if "report" not in res:
            self.skipTest("results.json predates the table renderer")
        review = (ROOT / "reports" / "r005" / "REVIEW.md").read_text(encoding="utf8")
        for name, md in summarize.render(rp).items():
            self.assertIn(md, review, f"table {name} in REVIEW.md differs from results.json")

    def test_decision_rule_matches_the_numbers(self):
        rp = ROOT / "reports" / "r005" / "results.json"
        if not rp.is_file():
            self.skipTest("results.json not generated yet")
        res = json.loads(rp.read_text(encoding="utf8"))
        if "decision" not in res:
            self.skipTest("old results.json")
        d = res["decision"]; b = res["runs"]["final"]["P2"]["overall"]["buckets"]
        expect_propose = (b["wrong_to_right"] > b["right_to_wrong"] and b["right_to_wrong"] == 0
                          and res["runs"]["final"]["P2"]["overall"]["text_fidelity"] == 1.0 and d["basis"]["r004_regions_all_correct"])
        self.assertEqual(d["action"], "PROPOSE_R006" if expect_propose else "HOLD")


if __name__ == "__main__":
    unittest.main()
