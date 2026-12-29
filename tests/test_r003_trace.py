"""R003 offline tests: schema, recorder, integrity faults, role pruning, replay plumbing, sandbox.

No model, server or GPU. Replay plumbing is exercised with a tiny stand-in assembler; the sandbox
and the real PaddleX import are each checked in a fresh interpreter.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts.r003 import replay as rp
from scripts.r003 import tamper
from scripts.r003 import verify as vf
from scripts.r003.schema import SchemaError, validate
from scripts.r003.trace import Recorder, RecorderError, RUN_SCHEMA, canonical, digest, load_schema, write

SCHEMA = load_schema()
NL = chr(10) * 2
ROOT = Path(__file__).resolve().parents[1]


def base_event(**over):
    ev = {"schema": "hd.trace.event.v1", "run_id": "t-run", "page_id": "p000", "trial": 1, "seq": 1,
          "event_id": "p000t1s1", "parents": [], "stage": "input", "state": "begin", "mono_ns": 1,
          "regions": [], "objects": []}
    ev.update(over)
    return ev


class SchemaTests(unittest.TestCase):
    def test_contract(self):
        validate(base_event(), SCHEMA)
        validate(base_event(stage="request", request_id="q1", attempt=1), SCHEMA)
        with self.assertRaises(SchemaError):
            validate(base_event(stage="request"), SCHEMA)                 # request needs request_id+attempt
        with self.assertRaises(SchemaError):
            validate(base_event(state="error"), SCHEMA)                   # error needs reason + failure_stage
        with self.assertRaises(SchemaError):
            validate(base_event(stage="terminal", state="begin"), SCHEMA)
        with self.assertRaises(SchemaError):
            validate(base_event(extra=1), SCHEMA)                         # additionalProperties false
        with self.assertRaises(SchemaError):
            validate(base_event(page_id="C:/x/y.png"), SCHEMA)            # ids stay anonymous
        with self.assertRaises(SchemaError):
            validate(base_event(stage="terminal", state="ok", objects=[
                {"role": "final_md", "sha256": "0" * 64, "bytes": 0, "format": "utf8"}]), SCHEMA)
        with self.assertRaises(SchemaError):
            validate(base_event(stage="response", state="ok", request_id="q1", attempt=1), SCHEMA)
        validate(base_event(stage="response", state="ok", request_id="q1", attempt=1, objects=[
            {"role": "raw_response", "sha256": "0" * 64, "bytes": 1, "format": "utf8"}]), SCHEMA)


def build_run(root, pages=("ok", "peg")):
    """A sealed synthetic run: one healthy page and one that fails at the response stage."""
    root = Path(root)
    root.mkdir(parents=True)
    run = {"schema": RUN_SCHEMA, "run_id": "b1-test0001", "stage": "B1", "commit": "0" * 40, "terminals": []}
    write(root / "run.json", run)
    rec = Recorder(root, SCHEMA)
    rec.run_meta = run
    try:
        return _fill_run(root, run, rec, pages)
    except BaseException:
        rec.close()
        raise


def _fill_run(root, run, rec, pages):
    judge = root / "judge"
    judge.mkdir()
    rows, errors = [], []
    pixels = b"\x89PNG synthetic"
    layout = {"boxes": [{"label": "text", "coordinate": [0, 0, 10, 10], "score": 0.9, "cls_id": 0}],
              "input_path": None, "warp_params": None}
    header = {"header": {"input_path": "X:/synthetic.png", "page_index": None, "page_count": None,
                         "width": 800, "height": 600},
              "model_settings": {"use_doc_preprocessor": False, "use_layout_detection": True,
                                 "use_chart_recognition": False, "use_seal_recognition": False,
                                 "use_ocr_for_image_block": False, "format_block_content": False,
                                 "merge_layout_blocks": True, "use_layout_deform": True,
                                 "markdown_ignore_labels": ["number", "footnote", "header", "footer"],
                                 "return_layout_polygon_points": True}}

    def page_prefix(pid):
        rec.begin_page(pid, 1, "examples", pixels, 800, 600, 3, "uint8")
        rec.event("layout", "ok", regions=["b0", "b1"], objects=[(layout, "layout", "json")])
        rec.event("select", "ok", regions=["b0", "b1"], objects=[(layout, "layout", "json")])
        rec.know_regions(["r0", "r1"])
        rec.event("crop", "ok", regions=["r0", "r1"], objects=[({"post_merge_blocks": [
            {"label": "text", "box": [0, 0, 10, 10], "quad": None, "polygon_points": None, "group_id": None, "crop_shape": [10, 10, 3]},
            {"label": "text", "box": [0, 20, 30, 40], "quad": None, "polygon_points": None, "group_id": None, "crop_shape": [20, 30, 3]}],
            "block_crops": [{"j": 0, "crop_sha256": "0" * 64}, {"j": 1, "crop_sha256": "1" * 64}]}, "transform", "json")])
        rec.event("select", "ok", regions=["r0", "r1"], objects=[({"entries": [
            {"j": 0, "prompt": "OCR:", "pixel_key": [112896, 1003520], "figure_token_map": {}, "crop_sha256": "0" * 64},
            {"j": 1, "prompt": "OCR:", "pixel_key": [112896, 1003520], "figure_token_map": {}, "crop_sha256": "1" * 64}],
            "skipped": [], "drop_figures": [],
            "layout_prep_cfg": {"use_chart_recognition": False, "image_labels": ["image", "chart", "seal"]}}, "assembly_settings", "json")])

    rec.begin_page("w00", 1, "warmup", pixels, 10, 10, 3, "uint8")
    rec.event("layout", "ok", regions=["b0"], objects=[({"boxes": [{"label": "text"}], "input_path": None}, "layout", "json")])
    rec.terminal("ok", final_md=b"warm", final_json=b"{}")
    rec.end_page()
    for index, kind in enumerate(pages):
        pid = f"p{index:03d}"
        page_prefix(pid)
        if kind == "ok":
            texts = ["Total -42 items", "Second block"]
            for j, text in enumerate(texts):
                rid = f"q{j + 1}"
                rec.event("request", "begin", regions=[f"r{j}"], request_id=rid, attempt=1,
                          objects=[({"model": "m", "messages": []}, "request", "json")])
                begin_id = rec.ctx["last"]
                rec.event("response", "ok", regions=[f"r{j}"], request_id=rid, attempt=1, parents=[begin_id],
                          objects=[(text.encode(), "raw_response", "utf8")])
            rec.event("parse", "ok", regions=["r0", "r1"], objects=[({"parsing_res_list": [
                {"j": 0, "label": "text", "bbox": [0, 0, 10, 10], "content": texts[0], "group_id": None, "quad": None,
                 "polygon_points": None, "image_path": None},
                {"j": 1, "label": "text", "bbox": [0, 20, 30, 40], "content": texts[1], "group_id": None, "quad": None,
                 "polygon_points": None, "image_path": None}]}, "parsed_blocks", "json")])
            md = NL.join(texts).encode()
            js = canonical({"res": {"input_path": "X:/synthetic.png", "parsing_res_list": [
                {"block_label": "text", "block_bbox": [0, 0, 10, 10], "block_content": texts[0]},
                {"block_label": "text", "block_bbox": [0, 20, 30, 40], "block_content": texts[1]}]}})
            rec.event("order", "ok", objects=[(header, "assembly_settings", "json"),
                                              ({"imgs_in_doc": [], "blocks": [[0, 1, 0], [1, None, 1]]}, "order", "json")])
            rec.terminal("ok", final_md=md, final_json=js)
            rec.end_page()
            (judge / f"{pid}-t1.md").write_bytes(md)
            (judge / f"{pid}-t1.json").write_bytes(js)
            rows.append({"page": f"{pid}.png", "image_sha256": "0" * 64, "trial": 1, "ms": 100.0, "error": None,
                         "md_sha256": digest(md), "page_id": pid})
        else:
            for attempt in (1, 2, 3):
                rec.event("request", "begin", regions=["r0"], request_id="q1", attempt=attempt,
                          objects=[({"model": "m", "messages": []}, "request", "json")])
                rec.event("response", "error", regions=["r0"], request_id="q1", attempt=attempt,
                          reason="http 500: The model produced output that does not match the expected peg-native format",
                          failure_stage="response", objects=[(b"500", "error", "utf8")])
            rec.event("request", "skipped", regions=["r1"], request_id="q3", attempt=1,
                      reason="aborted_before_send: InternalServerError")        # registered, never sent
            rec.terminal("error", reason="RuntimeError: Exception from the 'vlm' worker: Error code: 500",
                         failure_stage="response", objects=[(b"RuntimeError('...')", "error", "utf8")])
            rec.end_page()
            rows.append({"page": f"{pid}.png", "image_sha256": "0" * 64, "trial": 1, "ms": 3674.0, "error": "RuntimeError",
                         "md_sha256": None, "page_id": pid})
            errors.append(f"1 {pid}.png RuntimeError('x')")
    run["terminals"] = rec.terminals
    run["timing"] = {"elapsed_s": 1.0, "failures": len(errors), "attempts": len(rows)}
    write(root / "run.json", run)
    seal = rec.seal()
    run["seal_sha256"] = seal
    (root / "pages.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf8")
    (root / "errors.log").write_text("\n".join(errors) + ("\n" if errors else ""), encoding="utf8")
    return root, seal


class RecorderTests(unittest.TestCase):
    def test_seal_and_verify(self):
        with tempfile.TemporaryDirectory() as tmp:
            run, seal = build_run(Path(tmp) / "run")
            report = vf.verify(run, SCHEMA)
            self.assertTrue(report["ok"], report["problems"])
            self.assertEqual(report["counts"]["page_attempts"], 3)
            self.assertEqual(report["counts"]["http_attempts"], 5)
            self.assertEqual(report["counts"]["retried_requests"], 1)
            self.assertEqual(report["counts"]["terminal_ok"], 2)
            self.assertEqual(report["counts"]["terminal_error"], 1)
            self.assertEqual(report["seal"]["manifest_sha256"], digest((run / "manifest.json").read_bytes()))

    def test_recorder_refuses_bad_events(self):
        with tempfile.TemporaryDirectory() as tmp:
            rec = Recorder(Path(tmp) / "r", SCHEMA)
            rec.run_meta = {"run_id": "t"}
            try:
                rec.begin_page("p000", 1, "examples", b"x", 1, 1, 3, "uint8")
                with self.assertRaises(RecorderError):
                    rec.event("crop", "ok", regions=["r0"])             # region never declared
                with self.assertRaises(RecorderError):
                    rec.event("request", "begin", regions=[])              # schema violation → recorder error
                with self.assertRaises(RecorderError):
                    rec.event("layout", "error", failure_stage="layout")   # error without reason
                rec.terminal("ok", final_md=b"a", final_json=b"{}")
                rec.end_page()
                with self.assertRaises(RecorderError):
                    rec.event("layout", "ok")                               # outside a page attempt
            finally:
                rec.close()


class IntegrityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.run, _ = build_run(Path(self.tmp.name) / "run")

    def tearDown(self):
        self.tmp.cleanup()

    def test_every_damage_is_rejected(self):
        for what in tamper.DAMAGES:
            with self.subTest(what=what):
                dst = tamper.damage(self.run, Path(self.tmp.name) / ("d-" + what), what)
                report = vf.verify(dst, SCHEMA)
                self.assertFalse(report["ok"], f"{what} was not rejected")

    def test_damage_specific_signals(self):
        cases = {"delete-object": "object missing", "corrupt-object": "object corrupted",
                 "swap-responses": "digest/size mismatch", "truncate-failure": "no terminal",
                 "duplicate-id": "duplicate event_id", "cross-page-ref": "cross-page",
                 "tamper-seal": "events digest mismatch", "tamper-manifest": "object not in manifest"}
        for what, signal in cases.items():
            with self.subTest(what=what):
                dst = tamper.damage(self.run, Path(self.tmp.name) / ("s-" + what), what)
                report = vf.verify(dst, SCHEMA)
                self.assertTrue(any(signal in p for p in report["problems"]), (what, report["problems"][:4]))

    def test_amendment_reseals_and_leaves_original(self):
        dst, hits = tamper.amend(self.run, Path(self.tmp.name) / "amend", "p000", 1, "r0", "-42", "42")
        self.assertEqual(hits, 1)
        self.assertTrue(vf.verify(dst, SCHEMA)["ok"], vf.verify(dst, SCHEMA)["problems"])
        self.assertNotEqual(digest((dst / "events.jsonl").read_bytes()), digest((self.run / "events.jsonl").read_bytes()))
        self.assertTrue(vf.verify(self.run, SCHEMA)["ok"])


class FakeReal:
    """Stand-in for (pipeline module, result module) with the same assembly contract."""

    class Block:
        def __init__(self, label, bbox, content="", group_id=None, polygon_points=None, quad=None):
            self.label, self.bbox, self.content, self.group_id = label, list(bbox), content, group_id
            self.polygon_points, self.quad, self.image = polygon_points, quad, None

    class Result:
        def __init__(self, data):
            self.data = data

        @property
        def markdown(self):
            return {"markdown_texts": "\n\n".join(b.content for b in self.data["parsing_res_list"] if b.content),
                    "markdown_images": {}}

        @property
        def json(self):
            return {"res": {"input_path": self.data["input_path"], "parsing_res_list": [
                {"block_label": b.label, "block_bbox": list(b.bbox), "block_content": b.content}
                for b in self.data["parsing_res_list"]]}}

    class _PaddleOCRVLPipeline:
        @staticmethod
        def _paddleocr_vl_assemble_parsing_results(self, blocks, batch, id2pixel, drop, vis):
            pages_out = []
            for i, blocks_for_img in enumerate(blocks):          # same shape as the real function: list of pages
                parsing = []
                for j, block in enumerate(blocks_for_img):
                    content = ""
                    if (i, j) in id2pixel:
                        info = batch[id2pixel[(i, j)]]
                        content = info["vlm_results"][info["curr_vlm_block_idx"]]["result"]
                        info["curr_vlm_block_idx"] += 1
                    parsing.append(FakeReal.Block(block["label"], block["box"], content, block.get("group_id")))
                pages_out.append(parsing)
            return pages_out, [[] for _ in blocks], [{} for _ in blocks]


    PaddleOCRVLBlock = Block
    PaddleOCRVLResult = Result


FakeReal.Pipeline = type("Pipeline", (), {"_PaddleOCRVLPipeline": FakeReal._PaddleOCRVLPipeline})


class ReplayTests(unittest.TestCase):
    """Plumbing with the stand-in assembler and no sandbox (the sandbox has its own subprocess test)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.run, _ = build_run(Path(self.tmp.name) / "run")
        self.real = (FakeReal.Pipeline, FakeReal)

    def tearDown(self):
        self.tmp.cleanup()

    def _replay(self, mode, run=None, name=None):
        out = Path(self.tmp.name) / (name or mode)
        prepared = rp.prepare(run or self.run, out, mode)
        summary = rp.execute(out / "input", out / "out", mode, self.real, sandbox=False)
        return out, prepared, summary

    def test_pruning_grants_only_mode_roles(self):
        _, a, _ = self._replay("assembly")
        _, b, _ = self._replay("response")
        self.assertEqual(a["granted_roles"], sorted(rp.MODE_ROLES["assembly"]))
        trace_a = json.loads((Path(self.tmp.name) / "assembly/input/trace.json").read_text())
        trace_b = json.loads((Path(self.tmp.name) / "response/input/trace.json").read_text())
        granted_a = {o["role"] for o in trace_a["objects"].values()}
        granted_b = {o["role"] for o in trace_b["objects"].values()}
        self.assertFalse(granted_a & {"raw_response", "final_md", "final_json", "crop", "request", "pixels"})
        self.assertFalse(granted_b & {"parsed_blocks", "order", "final_md", "final_json", "crop", "request", "pixels"})
        for d in ("assembly", "response"):
            self.assertFalse((Path(self.tmp.name) / d / "input" / "judge").exists())
            self.assertFalse((Path(self.tmp.name) / d / "input" / "md").exists())
        self.assertEqual((a["pages"], b["pages"]), (2, 2))
        self.assertTrue(a["excluded_role_refs"])

    def test_assembly_and_response_replay(self):
        _, _, sa = self._replay("assembly")
        _, _, sb = self._replay("response")
        rows_a = {r["page_id"]: r for r in sa["rows"]}
        rows_b = {r["page_id"]: r for r in sb["rows"]}
        self.assertEqual(rows_a["p000-t1"]["state"], "ok", rows_a["p000-t1"])
        self.assertEqual(rows_b["p000-t1"]["state"], "ok", rows_b["p000-t1"])
        self.assertEqual((Path(self.tmp.name) / "assembly/out/out/p000-t1.md").read_bytes(), ("Total -42 items" + NL + "Second block").encode())
        self.assertEqual((Path(self.tmp.name) / "response/out/out/p000-t1.md").read_bytes(), ("Total -42 items" + NL + "Second block").encode())
        self.assertEqual(rows_a["p001-t1"]["state"], "not_applicable")     # A cannot replay a response-stage failure
        self.assertEqual(rows_b["p001-t1"]["state"], "failed")
        self.assertEqual(rows_b["p001-t1"]["failure_stage"], "response")
        self.assertIn("Error code: 500", rows_b["p001-t1"]["reason"])
        self.assertEqual((sa["model_calls"], sa["network_calls"]), (0, 0))

    def test_amended_copy_changes_output(self):
        dst, hits = tamper.amend(self.run, Path(self.tmp.name) / "amended", "p000", 1, "r0", "-42", "42")
        self.assertEqual(hits, 1)
        self._replay("response", name="base")
        self._replay("response", run=dst, name="am")
        self.assertEqual((Path(self.tmp.name) / "base/out/out/p000-t1.md").read_bytes(), ("Total -42 items" + NL + "Second block").encode())
        self.assertEqual((Path(self.tmp.name) / "am/out/out/p000-t1.md").read_bytes(), ("Total 42 items" + NL + "Second block").encode())

    def test_compare_judge(self):
        from scripts.r003 import compare as cmp
        self._replay("assembly")
        self._replay("response")
        report = cmp.compare(self.run, Path(self.tmp.name) / "assembly/out", Path(self.tmp.name) / "response/out")
        a, b = report["modes"]["assembly"], report["modes"]["response"]
        self.assertEqual((a["matched"], a["mismatched"], a["unresolved"], a["ineligible_reference"]), (1, 0, 0, 1), a)
        self.assertEqual((b["matched"], b["mismatched"], b["unresolved"]), (2, 0, 0), b)
        self.assertEqual(b["reference_failures_reproduced"], 1)
        ok, diffs = cmp.twice_consistent(Path(self.tmp.name) / "assembly/out", Path(self.tmp.name) / "assembly/out")
        self.assertTrue(ok, diffs)


class SandboxSubprocess(unittest.TestCase):
    """The real guard, and the real PaddleX import under it, each in a fresh interpreter."""

    def _run(self, code):
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")
        return subprocess.run([sys.executable, "-B", "-X", "utf8", "-c", code], capture_output=True, text=True,
                              encoding="utf-8", errors="replace", env=env, cwd=str(ROOT))

    def test_sandbox_blocks_and_replays(self):
        with tempfile.TemporaryDirectory() as tmp:
            run, _ = build_run(Path(tmp) / "run")
            out = Path(tmp) / "b"
            rp.prepare(run, out, "response")
            code = ("import sys, json, socket\n"
                    f"sys.path.insert(0, {str(ROOT)!r})\n"
                    "from pathlib import Path\n"
                    "from scripts.r003 import replay, guard\n"
                    "from tests.test_r003_trace import FakeReal\n"
                    f"g = guard.activate([Path({str(out / 'input')!r})], [Path({str(out / 'out')!r})])\n"
                    "hits = {}\n"
                    "for name, fn in [('network', lambda: socket.socket().connect(('127.0.0.1', 8118))),"
                    f" ('judge', lambda: open(Path({str(run / 'judge' / 'p000-t1.md')!r}), 'rb')),"
                    f" ('weight', lambda: open(Path({str(Path(tmp))!r}) / 'm.gguf', 'rb')),"
                    " ('paddle', lambda: __import__('paddle').device.get_device()), ('openai', lambda: __import__('openai').OpenAI())]:\n"
                    "    try:\n        fn(); hits[name] = 'NOT BLOCKED'\n"
                    "    except (guard.Blocked, ModuleNotFoundError):\n        hits[name] = 'blocked'\n"
                    f"s = replay.execute(Path({str(out / 'input')!r}), Path({str(out / 'out')!r}), 'response', (FakeReal.Pipeline, FakeReal))\n"
                    "print(json.dumps({'hits': hits, 'guard': s['guard'], 'rows': [(r['page_id'], r['state']) for r in s['rows']]}))\n")
            proc = self._run(code)
            self.assertEqual(proc.returncode, 0, proc.stderr[-1500:])
            summary = json.loads(proc.stdout.strip().splitlines()[-1])
            self.assertEqual(summary["hits"], {k: "blocked" for k in ("network", "judge", "weight", "paddle", "openai")})
            for key in ("network_attempts", "judge_opens", "weight_opens", "model_lib_import_attempts"):
                self.assertGreaterEqual(summary["guard"][key], 1, key)
            self.assertEqual([tuple(r) for r in sorted(summary["rows"])], [("p000-t1", "ok"), ("p001-t1", "failed")])

    @unittest.skipUnless(any((Path(p) / "paddlex").is_dir() for p in sys.path), "PaddleX not installed")
    def test_real_paddlex_imports_under_sandbox(self):
        with tempfile.TemporaryDirectory() as tmp:
            run, _ = build_run(Path(tmp) / "run")
            out = Path(tmp) / "b"
            rp.prepare(run, out, "response")
            code = ("import sys, json\n"
                    f"sys.path.insert(0, {str(ROOT)!r})\n"
                    "from pathlib import Path\n"
                    "from scripts.r003 import replay\n"
                    f"s = replay.execute(Path({str(out / 'input')!r}), Path({str(out / 'out')!r}), 'response')\n"
                    "print(json.dumps({'import_failed': s['import_failed'], 'guard': s['guard'], "
                    "'guard_import': s['guard_import'], 'model_libs_loaded': s['model_libs_loaded'], "
                    "'rows': [(r['page_id'], r['state'], r.get('reason', '')[:90]) for r in s['rows']]}))\n")
            proc = self._run(code)
            self.assertEqual(proc.returncode, 0, proc.stderr[-1500:])
            summary = json.loads(proc.stdout.strip().splitlines()[-1])
            self.assertIsNone(summary["import_failed"], summary)
            self.assertEqual(summary["model_libs_loaded"], [])
            self.assertEqual(summary["guard"]["network_attempts"], 0, summary["guard_import"])
            self.assertGreaterEqual(summary["guard_import"]["model_lib_probes"], 1)
            self.assertEqual(summary["model_libs_loaded"], [])
            self.assertEqual([r[1] for r in summary["rows"]], ["ok", "failed"], summary)


if __name__ == "__main__":
    unittest.main()
