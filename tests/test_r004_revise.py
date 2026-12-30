"""R004 second-round re-check · judge, per-item key fields, OTSL reader, block verdicts, E1/E2 regression,
normalisation, cache ledger, time budget, judge versions, report consistency and the ledger protection matrix.

Pages are built in memory through scripts.r004.sim.build (no locked directory is read). Tests that
need the sealed capture skip when it is not on this machine (it is never published).
"""
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts.r004 import experiments as X
from scripts.r004 import judge as J
from scripts.r004 import revise as R
from scripts.r004 import sim
from scripts.r004 import ledger

ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT / "runs/r004/b1-check"
SIM = ROOT / "runs/r004/sim"
SEALED = RUN.is_dir() and SIM.is_dir()


def gt_of(split, cat, src):
    doc, ordered, relations = sim.build(split, cat, src)
    img, boxes, cells, cell = sim.render(doc)
    ref = sim.reference(doc, ordered, relations, boxes, cells, cell)
    return {"schema": sim.SCHEMA, "split": split, "category": cat, "source": src, "family": doc.family,
            "canvas": {"width": img.size[0], "height": img.size[1]}, "font": sim.font_record("".join(n["text"] for n in doc.nodes)), **ref}


def with_minus():
    return next((split, cat, src) for split, cat, src in [("dev", c, s) for c in sim.CATEGORIES for s in ("D2", "D3", "D4")]
                 if any(a.get("minor", 0) < 0 for a in gt_of(split, cat, src)["amounts"].values() if isinstance(a, dict)))


# ---------------------------------------------------------------------------------------------
# judge: amount parser, OTSL reader, normalisation
# ---------------------------------------------------------------------------------------------

class AmountParserTests(unittest.TestCase):
    def test_four_digit_numbers_are_not_split(self):
        self.assertEqual(J.amounts("注：合计 10083.65 元，数据截至 7 月。"), [("+", "10083.65", "元"), ("+", "7", "")])
        self.assertEqual(J.amounts("本项金额为 −2107.49 kg。"), [("-", "2107.49", "kg")])
        self.assertEqual(J.amounts("本项金额为 -2107.49 kg。"), [("-", "2107.49", "kg")])       # ASCII hyphen is a sign too
        self.assertEqual(J.amounts("净重 1,234,567.89 kg"), [("+", "1234567.89", "kg")])        # thousand groups
        self.assertEqual(J.amounts("区间 7-9 天"), [("+", "7", ""), ("+", "9", "")])            # a range hyphen is not a sign
        self.assertEqual(J.amounts("较上季度下降 22%"), [("+", "22", "%")])

    def test_units_after_canonicalisation(self):
        self.assertEqual(J.amounts("浓度低于 29 $ mg/m^{3} $"), [("+", "29", "mg/m³")])
        self.assertEqual(J.amounts("浓度低于 29 mg/m³"), [("+", "29", "mg/m³")])
        self.assertEqual(J.amounts("湿度 1590 %"), [("+", "1590", "%")])
        self.assertEqual(J.amounts("面积 5 m²"), [("+", "5", "m²")])


class OtslReaderTests(unittest.TestCase):
    def test_independent_reader_matches_the_production_html(self):
        raw = "<fcel>材料<fcel>单价<fcel>库存<fcel>单位<lcel><nl><fcel>铜芯电缆<fcel>3349.31<ecel><fcel>198<fcel>kg<nl>"
        o = J.parse_otsl(raw)
        self.assertEqual((o["n_rows"], o["n_cols"]), (2, 5))
        self.assertEqual(o["merged"], [(0, 3, 2, 1)])
        self.assertEqual(o["empty_cells"], [(1, 2)])
        html = "<table><tr><td>材料</td><td>单价</td><td>库存</td><td colspan=\"2\">单位</td></tr><tr><td>铜芯电缆</td><td>3349.31</td><td></td><td>198</td><td>kg</td></tr></table>"
        ind = [[(c["text"], c["colspan"]) for c in sorted(o["cells"], key=lambda c: c["col"]) if c["row"] == r] for r in range(o["n_rows"])]
        self.assertEqual(J.parse_html_table(html), ind)

    def test_trailing_newline_ucel_xcel(self):
        o = J.parse_otsl("<fcel>a<fcel>b<nl><fcel>c<fcel>d<nl>")
        self.assertEqual((o["n_rows"], o["n_cols"]), (2, 2))
        o = J.parse_otsl("<fcel>h<fcel>x<nl><ucel><fcel>y<nl>")            # a ucel below a cell extends it downward
        self.assertEqual((o["n_rows"], o["n_cols"], o["row_widths"]), (2, 2, [2, 2]))
        self.assertEqual(o["merged"], [(0, 0, 1, 2)])
        prod = "<table><tr><td rowspan=\"2\">h</td><td>x</td></tr><tr><td>y</td></tr></table>"
        self.assertEqual(J.table_topology(J.parse_html_table(prod)), (2, 2, ()))   # rowspan is not part of the topology key
        self.assertEqual([(c["text"], c["colspan"]) for c in sorted(o["cells"], key=lambda c: (c["row"], c["col"])) if c["row"] == 0], [("h", 1), ("x", 1)])


class NormalisationTests(unittest.TestCase):
    """Safe representation differences are equal; every digit / sign / unit change is a difference."""

    def test_safe_superscript_and_whitespace_are_equal(self):
        for a, b in (("5455.09 m³", "5455.09  $ m^{3} $"), ("面积 5 m²", "面积 5 $ m^{2} $"), ("湿度 1590%", "湿度 1590 %"),
                     ("车间温度控制在 22 °C，湿度", "车间温度控制在 22 °C，湿度"), ("图 2\u3000工艺流程", "图 2 工艺流程"),
                     ("（一）背景说明", "(一) 背景说明"), ("本项金额为 −2107.49 kg", "本项金额为 -2107.49 kg")):
            self.assertEqual(J.norm(a), J.norm(b), (a, b))
            self.assertEqual(J.amounts(a), J.amounts(b), (a, b))

    def test_dropped_minus_m2_to_m3_dropped_percent_wrong_header_are_wrong(self):
        self.assertNotEqual(J.amounts("本项金额为 −2107.49 kg"), J.amounts("本项金额为 2107.49 kg"))
        self.assertNotEqual(J.amounts("面积 5 m²"), J.amounts("面积 5 m³"))
        self.assertNotEqual(J.amounts("湿度 1590%"), J.amounts("湿度 1590"))
        self.assertNotEqual(J.norm("本项金额为 −2107.49 kg"), J.norm("本项金额为 2107.49 kg"))

        gt = gt_of("dev", "numeric_right_aligned", "D2")          # a single header row: a swapped header is a plain cell swap
        oracle = J.oracle_output(gt)
        out = dict(oracle, markdown=oracle["markdown"])
        swapped = out["markdown"]
        first = J.parse_html_table(swapped)[0]
        swapped = swapped.replace(f"<td>{first[0][0]}</td><td>{first[1][0]}</td>", f"<td>{first[1][0]}</td><td>{first[0][0]}</td>", 1)
        out["markdown"] = swapped
        v = J.evaluate(gt, out)
        self.assertFalse(v["all_correct"], "a swapped header must fail the page")
        rows = R.block_rows(gt, out, v)
        tbl = next(r for r in rows if r["type"] == "table")
        self.assertEqual((tbl["verdict"], tbl["reasons"][0]), ("wrong", "table_cells"))


# ---------------------------------------------------------------------------------------------
# block verdicts and per-item key fields
# ---------------------------------------------------------------------------------------------

class BlockVerdictTests(unittest.TestCase):
    def test_every_oracle_block_is_correct_and_counts_partition(self):
        for cat in sim.CATEGORIES:
            for src in ("S0", "D2"):
                gt = gt_of("smoke" if src == "S0" else "dev", cat, src)
                out = J.oracle_output(gt)
                rows = R.block_rows(gt, out)
                c = R.block_counts(rows)
                self.assertTrue(all(r["verdict"] == "correct" for r in rows), (cat, src, rows))
                self.assertEqual(c["matched"] + c["missing"], len(gt["nodes"]))
                self.assertEqual(c["matched"], c["correct"] + c["wrong"] + c["n/a"])

    def test_matched_table_with_wrong_topology_is_matched_but_not_correct(self):
        for cat in ("numeric_right_aligned", "table_bordered_merged_header"):
            gt = gt_of("dev", cat, "D2")
            oracle = J.oracle_output(gt)
            # the real failure pattern: 4 columns read as 5 with an empty cell and a merged header
            bad_html = ("<table><tr><td colspan=\"2\">H</td><td colspan=\"3\">I</td></tr>" if gt["table"]["header_rows"] == 2 else "<table><tr><td>H</td><td>H</td><td>H</td><td colspan=\"2\">I</td></tr>") + "</table>"
            out = dict(oracle, markdown=oracle["markdown"].replace(gt["node_md"][gt["table"]["cells"][0]["text"] and next(n["id"] for n in gt["nodes"] if n["type"] == "table")], bad_html))
            v = J.evaluate(gt, out)
            self.assertFalse(v["all_correct"])
            rows = R.block_rows(gt, out, v)
            tbl = next(r for r in rows if r["type"] == "table")
            self.assertEqual(tbl["verdict"], "wrong")
            self.assertEqual(tbl["reasons"], ["table_topology"])
            self.assertIsNotNone(tbl["block"])                        # geometrically matched …
            c = R.block_counts(rows)
            self.assertEqual(c["matched"], len(gt["nodes"]))            # … but counted as correct + wrong
            self.assertEqual(c["correct"], len(gt["nodes"]) - 1)
            self.assertEqual(c["wrong"], 1)

    def test_dropped_minus_counts_as_wrong_key_field_item(self):
        split, cat, src = with_minus()
        gt = gt_of(split, cat, src)
        out = J.oracle_output(gt)
        target = next(i for i, n in enumerate(gt["nodes"]) if n["id"] in gt["amounts"] and "/" not in n["id"] and "−" in n["text"])
        blocks = [dict(b) for b in out["blocks"]]
        blocks[target]["content"] = blocks[target]["content"].replace("−", "", 1)
        v = J.evaluate(gt, {"blocks": blocks, "markdown": out["markdown"]})
        self.assertFalse(v["all_correct"])
        self.assertTrue(v["errors"]["key_field"])
        items, fa = R.key_field_items(gt, {"blocks": blocks, "markdown": out["markdown"]}, v)
        signs = [s for (t, s, _w, _e, _g) in items if t == "sign"]
        self.assertEqual((len(signs), signs.count("wrong")), (2, 1))   # one corrupted sign item, the other negative amount untouched


class KeyFieldItemTests(unittest.TestCase):
    def test_oracle_items_all_correct_and_partition(self):
        for cat in sim.CATEGORIES:
            gt = gt_of("dev", cat, "D2")
            out = J.oracle_output(gt)
            items, fa = R.key_field_items(gt, out)
            for (t, status, where, _e, _g) in items:
                self.assertEqual(status, "correct", (cat, t, status, where))
            self.assertEqual(fa, {})
            tab = R.item_table({cat: (items, fa)})
            for t, c in tab["per_type"].items():
                self.assertEqual(c["should"], c["correct"] + c["wrong"] + c["missing"] + c["cannot"])

    def test_wrong_header_binding_is_a_wrong_item_not_a_correct_one(self):
        gt = gt_of("dev", "numeric_right_aligned", "D2")
        out = J.oracle_output(gt)
        cells = gt["table"]["cells"]
        h = [c["text"] for c in cells if c["header"]]
        md = out["markdown"].replace(f"<td>{h[1]}</td><td>{h[2]}</td>", f"<td>{h[2]}</td><td>{h[1]}</td>", 1)
        self.assertNotEqual(md, out["markdown"])
        out2 = dict(out, markdown=md)
        v = J.evaluate(gt, out2)
        items, _fa = R.key_field_items(gt, out2, v)
        headers = [s for (t, s, _w, _e, _g) in items if t == "header"]
        self.assertEqual(headers.count("wrong"), len(gt["table"]["rows"]) * 2)   # two columns now sit under the wrong header
        self.assertFalse(v["all_correct"])


class E1E2RegressionTests(unittest.TestCase):
    """Isolated self-made blocks: E1 corrects a known wrong order and touches no text; E2 corrects a
    known wrong character and touches no order."""

    def test_e1_corrects_known_wrong_order_and_changes_no_text(self):
        gt = gt_of("dev", "twocol_span_title", "D2")
        blocks = X.blocks_from_gt(gt, "ysorted")
        md0, res0 = X.assemble(blocks, gt["canvas"]["width"], gt["canvas"]["height"], X.model_settings())
        v0 = J.evaluate(gt, {"blocks": X.judge_blocks(res0), "markdown": md0})
        self.assertFalse(v0["all_correct"])
        self.assertGreater(v0["errors"]["order"]["inversions"], 0)
        v1 = X.e1_selfmade(gt, "ysorted")
        self.assertTrue(v1["all_correct"])
        self.assertEqual(v1["errors"]["order"]["inversions"], 0)
        # the same (box, text) pairs before and after: only the order changed
        rank = {nid: i for i, nid in enumerate(gt["reading_order"])}
        ordered = sorted([b for b in blocks if b["id"] in rank], key=lambda b: rank[b["id"]])
        self.assertEqual(sorted((tuple(b["bbox"]), b["content"]) for b in ordered), sorted((tuple(b["bbox"]), b["content"]) for b in blocks))
        self.assertEqual([b["content"] for b in ordered], [b["content"] for b in sorted(blocks, key=lambda b: rank.get(b["id"], 10**9))])

    def test_e2_corrects_known_wrong_char_and_changes_no_order(self):
        split, cat, src = with_minus()
        gt = gt_of(split, cat, src)
        blocks = X.blocks_from_gt(gt, "gt")
        target = next(i for i, b in enumerate(blocks) if "−" in b["content"])
        corrupted = [dict(b) for b in blocks]
        corrupted[target]["content"] = corrupted[target]["content"].replace("−", "", 1)   # known wrong character
        W, H = gt["canvas"]["width"], gt["canvas"]["height"]
        md0, res0 = X.assemble(corrupted, W, H, X.model_settings())
        v0 = J.evaluate(gt, {"blocks": X.judge_blocks(res0), "markdown": md0})
        self.assertFalse(v0["all_correct"])
        self.assertTrue(v0["errors"]["key_field"])
        restored = [dict(b) for b in corrupted]
        restored[target]["content"] = blocks[target]["content"]                    # the GT text at the response boundary
        md2, res2 = X.assemble(restored, W, H, X.model_settings())
        v2 = J.evaluate(gt, {"blocks": X.judge_blocks(res2), "markdown": md2})
        self.assertTrue(v2["all_correct"])
        self.assertEqual([b["bbox"] for b in restored], [b["bbox"] for b in corrupted])   # order (positions) unchanged
        self.assertTrue(md2 != md0)                                                       # the intervention reached the Markdown


class WhiteBorderTests(unittest.TestCase):
    def test_three_way_summary_counts(self):
        def verdict(ok, text_errors=0):
            return {"status": "ok", "all_correct": ok, "errors": {"missing": [], "text": [1] * text_errors, "key_field": [], "table": [], "formula": [],
                                                                 "image": [], "truncated": [], "category": 0, "order": {"inversions": 0, "wrong": False},
                                                                 "raw_text_identical": 9 - int(not ok), "raw_text_compared": 9}}
        a, b = verdict(True), verdict(False, 1)
        pairs = [{"category": "c1", "O_md": "A", "T_md": "A", "W_md": "A", "O_verdict": a, "T_verdict": a, "W_verdict": a},
                 {"category": "c2", "O_md": '<img src="imgs/img_in_image_box_1_2_3_4.jpg" alt="Image" width="50%" />', "T_md": '<img src="imgs/img_in_image_box_5_2_7_4.jpg" alt="Image" width="50%" />',
                  "W_md": "B", "O_verdict": a, "T_verdict": a, "W_verdict": b}]
        wb = R.white_border(pairs)
        s = wb["summary"]
        self.assertEqual((s["O_vs_T"]["raw_identical"], s["O_vs_T"]["normalised_identical"], s["O_vs_T"]["verdict_fingerprint_equal"], s["O_vs_T"]["both_correct"]), (1, 2, 2, 2))
        self.assertEqual((s["O_vs_W"]["raw_identical"], s["O_vs_W"]["normalised_identical"], s["O_vs_W"]["verdict_fingerprint_equal"], s["O_vs_W"]["both_correct"]), (1, 1, 1, 1))
        self.assertEqual((s["T_vs_W"]["raw_identical"], s["T_vs_W"]["normalised_identical"], s["T_vs_W"]["verdict_fingerprint_equal"], s["T_vs_W"]["both_correct"]), (1, 1, 1, 1))
        self.assertNotIn("semantic_equivalent", s["O_vs_T"])


# ---------------------------------------------------------------------------------------------
# the sealed capture (local only)
# ---------------------------------------------------------------------------------------------

@unittest.skipUnless(SEALED, "sealed capture not on this machine")
class SealedTraceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pages = [json.loads(l) for l in (RUN / "pages.jsonl").read_text(encoding="utf8").splitlines() if l.strip()]

    def test_cache_ledger_join_and_proven_hits(self):
        c = R.cache_ledger(RUN)
        t = c["totals"]
        self.assertEqual((t["client_requests"], t["server_tasks"], t["joined"]), (68, 68, 68))
        self.assertEqual((t["first_pass"], t["full_hit"], t["full_hit_proven"], t["prefix_reuse"], t["unknown"]), (59, 9, 9, 0, 0))
        self.assertEqual(t["same_image_earlier_not_hit"], 0)
        self.assertEqual({r["class"] for r in c["requests"] if r["kind"] == "full_hit"}, {"text", "paragraph_title", "display_formula"})
        self.assertEqual((c["by_class"]["text"]["full_hit"], c["by_class"]["paragraph_title"]["full_hit"], c["by_class"]["display_formula"]["full_hit"]), (3, 5, 1))
        self.assertEqual(c["by_class"]["other"]["requests"], 2)                     # vision_footnote regions carry the cost table's key

    def test_time_budget_closes(self):
        tb = R.time_budget(RUN)
        self.assertEqual(tb["non_request_ms"], tb["non_request_decomposed_ms"])
        self.assertAlmostEqual(tb["milestones"]["segment_server_start_to_ready_s"] + tb["milestones"]["segment_pipeline_build_s"] + tb["milestones"]["segment_first_page_incl_ledger_s"],
                               tb["milestones"]["cold_first_output_s_cumulative"], places=2)

    def test_table_divergence_first_visible_stage(self):
        cache = R.cache_ledger(RUN)
        rows = R.table_divergence(RUN, SIM, self.pages, cache)
        self.assertEqual(len(rows), 4)
        self.assertEqual([r["first_visible_divergence"] for r in rows], ["raw_response", "raw_response", "none", "none"])
        self.assertTrue(all(r["conversion"]["production_html_equals_independent_read"] for r in rows))
        self.assertTrue(all(r["crop"]["stage_ok"] for r in rows))
        self.assertEqual([r["raw_response"]["n_cols"] for r in rows], [5, 5, 4, 4])
        self.assertEqual(rows[0]["crop"]["encoded_image_sha256"] != rows[1]["crop"]["encoded_image_sha256"], True)

    def test_block_and_item_tables_on_the_sealed_pages(self):
        rows_by, items_by = {}, {}
        for p in self.pages:
            stem = p["page"][:-4]
            cat, var = stem.split("__")
            gt = json.loads((SIM / "locked/dev/D1/gt" / f"{stem}.json").read_text(encoding="utf8"))
            out = {"blocks": X.judge_blocks(json.loads((RUN / "trace" / f"{stem}.json").read_text(encoding="utf8"))["res"]),
                   "markdown": (RUN / "md" / f"{stem}.md").read_text(encoding="utf8")}
            v = J.evaluate(gt, out, gt["inverse"] if var != "orig" else None)
            rows_by[stem] = R.block_rows(gt, out, v)
            items_by[stem] = R.key_field_items(gt, out, v)
        bt = R.block_table(rows_by)
        self.assertEqual((bt["total"]["matched"], bt["total"]["correct"], bt["total"]["wrong"], bt["total"]["missing"], bt["total"]["extra"]), (70, 68, 2, 0, 0))
        self.assertEqual((bt["per_class"]["table"]["matched"], bt["per_class"]["table"]["correct"], bt["per_class"]["table"]["wrong"]), (4, 2, 2))
        it = R.item_table(items_by)["per_type"]
        self.assertEqual((it["sign"]["should"], it["sign"]["correct"]), (8, 8))
        self.assertEqual((it["header"]["should"], it["header"]["correct"], it["header"]["wrong"]), (56, 40, 16))


# ---------------------------------------------------------------------------------------------
# ledger protection matrix (isolated temporary ledger + fake entry; the real ledger is never touched)
# ---------------------------------------------------------------------------------------------

CATS = ["single_column", "twocol_span_title", "dialogue", "table_bordered_merged_header", "numeric_right_aligned", "text_image_formula"]


class LedgerProtectionTests(unittest.TestCase):
    """Lost after the first init, path redirect, repeated init, concurrent contention: every refusal
    leaves the fake entry's call count unchanged. Since the third review the loss → re-init path is
    closed at the ledger itself (never-reconciled, root binding, on-disk evidence) and at the
    capture entry by the committed seal (see tests/test_r004_seal.py)."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        slots = []
        for c in CATS:
            for v in ("orig", "pad_left_10pct"):
                img = self.tmp / f"{c}_{v}.png"
                img.write_bytes(f"px:{c}:{v}".encode())
                slots.append({"slot_key": f"{c}/D1/{v}", "category": c, "source": "D1", "variant": v, "role": "dev_check", "image_sha256": ledger.sha256_file(img)})
        self.slots_file = self.tmp / "slots.json"
        self.slots_file.write_text(json.dumps({"schema": ledger.SLOTS_SCHEMA, "limit_dev_attempts": 12, "slots": slots}), encoding="utf8")
        self.roots = [self.tmp / "scan"]
        self.roots[0].mkdir()
        self.led = self.tmp / "root" / "ledger" / "r004-budget.sqlite3"
        self.calls = []

    def init(self, led=None, roots=None):
        return ledger.init(led or self.led, self.slots_file, roots or self.roots)

    def entry(self, key):
        self.calls.append(key)                                   # the fake model entry point

    def attempt(self, key, led=None):
        c = ledger.open_ledger(led or self.led)
        try:
            t = ledger.reserve(c, key, self.tmp / (key.split("/")[0] + "_" + key.split("/")[2] + ".png"), "sha", "runs/x")
        finally:
            c.close()
        self.entry(key)
        c = ledger.open_ledger(led or self.led)
        ledger.settle(c, t, "ok", run_id="r")
        c.close()

    def refused(self, fn, kind):
        n = len(self.calls)
        with self.assertRaises(ledger.Refused) as cm:
            fn()
        self.assertEqual(cm.exception.kind, kind)
        self.assertEqual(len(self.calls), n, "a refusal must not reach the entry point")

    def sealed_run(self, keys, run_id="sealed"):
        run = self.roots[0] / "sealed-run"
        run.mkdir(parents=True, exist_ok=True)
        rows = []
        for k in keys:
            rows.append({"page": k.split("/")[0] + "__" + k.split("/")[2] + ".png", "trial": 1,
                         "image_sha256": ledger.sha256_file(self.tmp / (k.split("/")[0] + "_" + k.split("/")[2] + ".png")), "error": None})
        (run / "run.json").write_text(json.dumps({"schema": "hd.r004.capture.v1", "source": "dev_check", "run_id": run_id}), encoding="utf8")
        (run / "pages.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf8")

    def test_lost_after_first_init_disables_every_new_call(self):
        self.init(); ledger.reconcile(self.led, self.roots)
        for k in ("dialogue/D1/orig", "dialogue/D1/pad_left_10pct", "single_column/D1/orig"):
            self.attempt(k)
        self.led.unlink()                                          # lost after the first init
        self.refused(lambda: ledger.open_ledger(self.led), "ledger_missing")
        self.assertEqual(len(self.calls), 3)

    def test_reinit_after_loss_without_reconcile_is_refused(self):
        """The second-review gap (a fresh ledger on the same path showed 12 remaining) is closed."""
        self.init(); ledger.reconcile(self.led, self.roots)
        for k in ("dialogue/D1/orig", "dialogue/D1/pad_left_10pct", "single_column/D1/orig"):
            self.attempt(k)
        self.led.unlink()
        self.init()                                                # a fresh ledger on the same path is still accepted by init()
        with self.assertRaises(ledger.Refused) as cm:
            ledger.reconcile(self.led, [self.tmp / "empty"])       # reconciling against an empty, unpinned directory is refused
        self.assertEqual(cm.exception.kind, "scan_roots_mismatch")
        self.refused(lambda: self._reserve("twocol_span_title/D1/orig"), "unreconciled_ledger")
        self.assertEqual(len(self.calls), 3)

    def test_reinit_after_loss_with_reconcile_restores_the_count(self):
        self.init(); ledger.reconcile(self.led, self.roots)
        keys = ("dialogue/D1/orig", "dialogue/D1/pad_left_10pct", "single_column/D1/orig")
        for k in keys:
            self.attempt(k)
        self.sealed_run(keys)
        self.led.unlink()
        self.init()
        rec = ledger.reconcile(self.led, self.roots)
        self.assertEqual((rec["imported"], rec["unknown"]), (3, []))
        c = ledger.open_ledger(self.led)
        s = ledger.status(c)
        c.close()
        self.assertEqual((s["prior_dev_attempts"], s["remaining"]), (3, 9))
        self.refused(lambda: self._reserve("dialogue/D1/orig"), "duplicate")
        self.assertEqual(len(self.calls), 3)

    def test_path_redirect(self):
        self.init(); ledger.reconcile(self.led, self.roots)
        self.attempt("dialogue/D1/orig")
        self.refused(lambda: ledger.open_ledger(self.tmp / "elsewhere" / "r004-budget.sqlite3"), "ledger_missing")   # a redirected path that does not exist
        copy = self.tmp / "other-root" / "copy.sqlite3"                                                                                      # a byte copy at another path
        copy.parent.mkdir(parents=True)
        shutil.copyfile(self.led, copy)
        self.refused(lambda: self._reserve_on(copy, "dialogue/D1/orig"), "duplicate")                                                       # content-bound, not path-bound
        self.assertEqual(len(self.calls), 1)

    def _reserve(self, key):
        self._reserve_on(self.led, key)

    def _reserve_on(self, led, key):
        c = ledger.open_ledger(led)
        try:
            ledger.reserve(c, key, self.tmp / (key.split("/")[0] + "_" + key.split("/")[2] + ".png"), "sha", "runs/z")
        finally:
            c.close()

    def test_repeated_init_is_refused_and_concurrent_init_has_one_winner(self):
        self.assertEqual(self.init(), self.init(self.tmp / "second.sqlite3"))
        self.refused(lambda: self.init(), "ledger_exists")
        script = self.tmp / "init_race.py"
        script.write_text("import sys\nsys.path.insert(0, %r)\nfrom scripts.r004 import ledger\n"
                          "try:\n    ledger.init(sys.argv[1], sys.argv[2], [sys.argv[3]]); print('WON')\nexcept ledger.Refused as e:\n    print('REFUSED', e.kind)\n" % str(ROOT))
        env = dict(os.environ, PYTHONPATH=str(ROOT))
        procs = [subprocess.Popen([sys.executable, "-B", str(script), str(self.tmp / "race.sqlite3"), str(self.slots_file), str(self.roots[0])],
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, text=True) for _ in range(2)]
        outs = [(p.communicate(timeout=60)[0].strip().split() or ["CRASH"])[0] for p in procs]
        self.assertEqual(outs.count("WON"), 1, outs)            # exactly one init wins …
        self.assertEqual(self.calls, [])
        race = self.tmp / "race.sqlite3"
        if race.exists():                                        # … and the file is either a valid ledger or refused (fail-closed)
            try:
                c = ledger.open_ledger(race)
            except ledger.Refused as exc:
                self.assertIn(exc.kind, ("ledger_corrupt", "ledger_tampered"))
            else:
                try:
                    self.assertEqual(ledger.status(c)["remaining"], 12)
                    with self.assertRaises(ledger.Refused) as cm:   # a ledger that only exists cannot spend before its inventory
                        ledger.reserve(c, "dialogue/D1/orig", self.tmp / "dialogue_orig.png", "sha", "")
                    self.assertEqual(cm.exception.kind, "unreconciled_ledger")
                finally:
                    c.close()
                self.assertEqual(self.calls, [])
                self.refused(lambda: self.init(race), "ledger_exists")

    def test_concurrent_contention_never_exceeds_the_limit(self):
        self.init(); ledger.reconcile(self.led, self.roots)
        for c_ in CATS[:-1]:
            for v in ("orig", "pad_left_10pct"):
                self.attempt(f"{c_}/D1/{v}")
        last = f"{CATS[-1]}/D1/orig"
        self.assertEqual(len(self.calls), 10)
        script = self.tmp / "race.py"
        script.write_text("import sys\nsys.path.insert(0, %r)\nfrom scripts.r004 import ledger\nc = ledger.open_ledger(sys.argv[1])\n"
                          "try:\n    ledger.reserve(c, sys.argv[2], sys.argv[3], 'sha', 'runs/race-' + sys.argv[4]); print('WON')\n"
                          "except ledger.Refused as e:\n    print('REFUSED', e.kind)\nfinally:\n    c.close()\n" % str(ROOT))
        img = self.tmp / f"{CATS[-1]}_orig.png"
        env = dict(os.environ, PYTHONPATH=str(ROOT))
        procs = [subprocess.Popen([sys.executable, "-B", str(script), str(self.led), last, str(img), str(i)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, text=True) for i in range(3)]
        outs = [p.communicate(timeout=60)[0].strip().split()[0] for p in procs]
        self.assertEqual(sorted(outs), ["REFUSED", "REFUSED", "WON"], outs)
        c = ledger.open_ledger(self.led)
        s = ledger.status(c)
        c.close()
        self.assertEqual((s["new_dev_attempts"], s["remaining"]), (11, 1))


# ---------------------------------------------------------------------------------------------
# the report's tables are the ones generated from results.json
# ---------------------------------------------------------------------------------------------

class ReportConsistencyTests(unittest.TestCase):
    def test_every_generated_table_appears_verbatim_in_the_review(self):
        from scripts.r004 import report
        res = json.loads((ROOT / "reports/r004/results.json").read_text(encoding="utf8"))
        if "report_tables" not in res:
            self.skipTest("results.json predates the table generator (reports not regenerated yet)")
        review = (ROOT / "reports/r004/REVIEW.md").read_text(encoding="utf8")
        for name, md in report.tables(res).items():
            self.assertIn(md, review, f"table {name} in REVIEW.md differs from results.json")


if __name__ == "__main__":
    unittest.main()
