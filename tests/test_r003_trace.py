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
    run = {"schema": RUN_SCHEMA, "run_id": "b1-test0001", "stage": "B1", "commit": "0" * 40, "rocm_commit": "1" * 40,
           "source": "examples", "status": "failed_pages", "terminals": [], "timing_boundary": "synthetic-v0",
           "instrumentation": "bypass-adapters-v1", "mode_definition": "synthetic", "server_sha256": "2" * 64,
           "software": {}, "device": {"adapter": "synthetic"}, "dxgi_enumeration": [], "pipeline": {"x": 1},
           "protocol": {"scope": "smoke", "passes": 1, "machine": {}, "images": [["a.png", "0" * 64], ["b.png", "0" * 64]],
                        "warmup": [["w.png", "0" * 64]], "batch": 1, "concurrency": 1},
           "memory": {"interval_ms": 100, "warnings": []}}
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

    def block(j, label, box):
        return {"label": label, "box": box, "quad": None, "polygon_points": None, "group_id": None,
                "crop_shape": [box[3] - box[1], box[2] - box[0], 3]}

    TEXT_BLOCKS = [block(0, "text", [0, 0, 10, 10]), block(1, "text", [0, 20, 30, 40])]

    def page_prefix(pid, metas):
        rec.begin_page(pid, 1, "examples", pixels, 800, 600, 3, "uint8")
        rec.event("layout", "ok", regions=[f"b{i}" for i in range(len(metas))], objects=[(layout, "layout", "json")])
        rec.event("select", "ok", regions=[f"b{i}" for i in range(len(metas))], objects=[({"result": layout}, "layout", "json")])
        rec.know_regions([f"r{j}" for j in range(len(metas))])
        rec.event("crop", "ok", regions=[f"r{j}" for j in range(len(metas))], objects=[({"post_merge_blocks": metas,
            "block_crops": [{"j": j, "crop_sha256": str(j) * 64} for j in range(len(metas))]}, "transform", "json")])
        rec.event("select", "ok", regions=[f"r{j}" for j in range(len(metas))], objects=[({"entries": [
            {"j": j, "prompt": "OCR:", "pixel_key": [112896, 1003520], "figure_token_map": {}, "crop_sha256": str(j) * 64}
            for j in range(len(metas))],
            "skipped": [], "drop_figures": [],
            "layout_prep_cfg": {"use_chart_recognition": False, "image_labels": ["image", "chart", "seal"]}}, "assembly_settings", "json")])

    def exchange(pid, j, text):
        rid = f"q{j + 1}"
        rec.event("request", "begin", regions=[f"r{j}"], request_id=rid, attempt=1,
                  objects=[({"model": "m", "messages": []}, "request", "json")])
        begin_id = rec.ctx["last"]
        rec.event("response", "ok", regions=[f"r{j}"], request_id=rid, attempt=1, parents=[begin_id],
                  objects=[({"choices": [{"message": {"content": text}}]}, "raw_response", "json"),
                           (text.encode(), "raw_response", "utf8")])          # same order as the real adapter

    rec.begin_page("w00", 1, "warmup", pixels, 10, 10, 3, "uint8")
    rec.event("layout", "ok", regions=["b0"], objects=[({"boxes": [{"label": "text"}], "input_path": None}, "layout", "json")])
    rec.terminal("ok", final_md=b"warm", final_json=b"{}")
    rec.end_page()
    for index, kind in enumerate(pages):
        pid = f"p{index:03d}"
        page_prefix(pid, [block(0, "header", [0, 0, 10, 10])] if kind == "blank" else
                    TEXT_BLOCKS + [block(2, "text", [0, 50, 30, 60]), block(3, "text", [0, 70, 30, 80])] if kind == "peg"
                    else TEXT_BLOCKS)
        if kind == "ok":
            texts = ["Total -42 items", "Second block"]
            for j, text in enumerate(texts):
                exchange(pid, j, text)
            rec.event("parse", "ok", regions=["r0", "r1"], objects=[({"raw_results": {"r0": texts[0], "r1": texts[1]}},
                                                                "raw_response", "json"),
                                                                 ({"parsing_res_list": [
                {"j": 0, "label": "text", "bbox": [0, 0, 10, 10], "content": texts[0], "group_id": None, "quad": None,
                 "polygon_points": None, "image_path": None},
                {"j": 1, "label": "text", "bbox": [0, 20, 30, 40], "content": texts[1], "group_id": None, "quad": None,
                 "polygon_points": None, "image_path": None}]}, "parsed_blocks", "json")])
            md = NL.join(texts).encode()
            js = canonical({"res": {"input_path": "X:/synthetic.png", "width": 800, "height": 600, "parsing_res_list": [
                {"block_label": "text", "block_bbox": [0, 0, 10, 10], "block_content": texts[0]},
                {"block_label": "text", "block_bbox": [0, 20, 30, 40], "block_content": texts[1]}]}})
            rec.event("assemble", "ok", objects=[(md, "final_md", "utf8"), ({"markdown_keys": ["markdown_texts"]}, "order", "json"),
                                                  (header, "assembly_settings", "json"), ({"imgs_in_doc": []}, "order", "json")])
            rec.event("order", "ok", objects=[({"blocks": [[0, 1, 0], [1, None, 1]]}, "order", "json")])
            rec.event("serialize", "ok", objects=[(js, "final_json", "utf8")])
            rec.terminal("ok", final_md=md, final_json=js)
            rec.end_page()
            (judge / f"{pid}-t1.md").write_bytes(md)
            (judge / f"{pid}-t1.json").write_bytes(js)
            rows.append({"page": f"{pid}.png", "image_sha256": "0" * 64, "trial": 1, "ms": 100.0, "error": None,
                         "md_sha256": digest(md), "page_id": pid})
        elif kind == "blank":
            # one header block: recognised, then dropped by markdown_ignore_labels → empty Markdown
            exchange(pid, 0, "Chapter 1")
            rec.event("parse", "ok", regions=["r0"], objects=[({"raw_results": {"r0": "Chapter 1"}}, "raw_response", "json"),
                                                           ({"parsing_res_list": [
                {"j": 0, "label": "header", "bbox": [0, 0, 10, 10], "content": "Chapter 1", "group_id": None,
                 "quad": None, "polygon_points": None, "image_path": None}]}, "parsed_blocks", "json")])
            rec.event("assemble", "ok", objects=[(b"", "final_md", "utf8"), ({"markdown_keys": ["markdown_texts"]}, "order", "json"),
                                                  (header, "assembly_settings", "json"), ({"imgs_in_doc": []}, "order", "json")])
            rec.event("assemble", "error", reason="ValueError: Blank Markdown", failure_stage="assemble")
            rec.terminal("error", reason="ValueError: Blank Markdown", failure_stage="assemble",
                         objects=[(b"ValueError('Blank Markdown')", "error", "utf8")])
            rec.end_page()
            rows.append({"page": f"{pid}.png", "image_sha256": "0" * 64, "trial": 1, "ms": 2100.0, "error": "ValueError",
                         "md_sha256": None, "page_id": pid})
            errors.append(f"1 {pid}.png ValueError")
        else:
            # PEG-500 page: two blocks recognised, the third fails on every attempt, the fourth is
            # registered but never sent. No parse event: the page dies at the response stage.
            exchange(pid, 0, "First block")
            exchange(pid, 1, "Second block")
            for attempt in (1, 2, 3):
                rec.event("request", "begin", regions=["r2"], request_id="q3", attempt=attempt,
                          objects=[({"model": "m", "messages": []}, "request", "json")])
                rec.event("response", "error", regions=["r2"], request_id="q3", attempt=attempt,
                          reason="http 500: The model produced output that does not match the expected peg-native format",
                          failure_stage="response", objects=[(b"500", "error", "utf8")])
            rec.event("request", "skipped", regions=["r3"], request_id="q4", attempt=1,
                      reason="aborted_before_send: InternalServerError")        # registered, never sent
            rec.terminal("error", reason="RuntimeError: Exception from the 'vlm' worker: Error code: 500",
                         failure_stage="response", objects=[(b"RuntimeError('...')", "error", "utf8")])
            rec.end_page()
            rows.append({"page": f"{pid}.png", "image_sha256": "0" * 64, "trial": 1, "ms": 3674.0, "error": "RuntimeError",
                         "md_sha256": None, "page_id": pid})
            errors.append(f"1 {pid}.png RuntimeError('x')")
    run["terminals"] = rec.terminals
    run["timing"] = {"elapsed_s": 1.0, "failures": len(errors), "attempts": len(rows), "recorder_overhead_s": 0.01}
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
            self.assertEqual(report["counts"]["http_attempts"], 7)       # 2 + 2 recognised, 3 failed attempts
            self.assertEqual(report["counts"]["retried_requests"], 1)
            self.assertEqual(report["counts"]["parse_bindings"], 2)
            self.assertEqual(report["counts"]["response_bindings"], 4)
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
                self.assertFalse(rec.closed)
                rec.terminal("ok", final_md=b"a", final_json=b"{}")
                self.assertTrue(rec.closed)                                 # nothing may follow the terminal
                with self.assertRaises(RecorderError):
                    rec.event("request", "skipped", request_id="q1", attempt=1, reason="late")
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
                 "swap-responses": "not the text consumed at parse", "truncate-failure": "no terminal",
                 "duplicate-id": "duplicate event_id", "cross-page-ref": "cross-page",
                 "tamper-seal": "events digest mismatch", "tamper-manifest": "object not in manifest"}
        for what, signal in cases.items():
            with self.subTest(what=what):
                dst = tamper.damage(self.run, Path(self.tmp.name) / ("s-" + what), what)
                report = vf.verify(dst, SCHEMA)
                self.assertTrue(any(signal in p for p in report["problems"]), (what, report["problems"][:4]))

    def test_resealed_swap_is_caught_by_binding_not_by_digest(self):
        dst = tamper.damage(self.run, Path(self.tmp.name) / "swap", "swap-responses")
        report = vf.verify(dst, SCHEMA)
        self.assertFalse(report["ok"])
        kinds = ["parse" if "consumed at parse" in p else "payload" for p in report["problems"]]
        self.assertEqual(sorted(kinds), ["parse", "parse", "payload", "payload"])   # both bindings, both directions
        self.assertNotIn("amended", json.loads((self.run / "manifest.json").read_text(encoding="utf8")))

    def test_resealed_swap_on_a_page_without_parse(self):
        """A page that died at the response stage has no consumer record; the payload↔text pair still holds."""
        with tempfile.TemporaryDirectory() as tmp:
            run, _ = build_run(Path(tmp) / "peg", pages=("peg",))
            dst = tamper.damage(run, Path(tmp) / "swap", "swap-responses")
            report = vf.verify(dst, SCHEMA)
            self.assertFalse(report["ok"])
            self.assertEqual(len(report["problems"]), 2, report["problems"])
            self.assertTrue(all("payload content differs" in p for p in report["problems"]))

    def test_amendment_reseals_and_leaves_original(self):
        """A legitimate amendment rebinds every record V checks, so the copy passes V; an inconsistent
        edit (only the text) is still named; the original run is untouched."""
        dst, hits = tamper.amend(self.run, Path(self.tmp.name) / "amend", "p000", 1, "r0", "-42", "42")
        self.assertEqual(hits, 1)
        report = vf.verify(dst, SCHEMA)
        self.assertTrue(report["ok"], report["problems"])
        note = json.loads((dst / "manifest.json").read_text(encoding="utf8"))["amended"]
        self.assertEqual(note["records_rebound"], {"response_payload": 1, "parse_raw_results": 1, "parsed_block_content": 1})
        self.assertNotEqual(digest((dst / "events.jsonl").read_bytes()), digest((self.run / "events.jsonl").read_bytes()))
        self.assertNotEqual(digest((dst / "seal.json").read_bytes()), digest((self.run / "seal.json").read_bytes()))
        self.assertEqual((dst / "judge" / "p000-t1.md").read_bytes(), (self.run / "judge" / "p000-t1.md").read_bytes())
        self.assertTrue(vf.verify(self.run, SCHEMA)["ok"])
        # negative control: the first-round style edit (text only, payload left alone) must still fail
        broken = tamper.copy_run(dst, Path(self.tmp.name) / "amend-broken")
        events = tamper._events(broken)
        e = next(x for x in events if x["page_id"] == "p000" and x["stage"] == "response" and x["state"] == "ok")
        ref = next(o for o in e["objects"] if o["role"] == "raw_response" and o["format"] == "utf8")
        old = next(o for x in tamper._events(self.run) if x["page_id"] == "p000" and x["stage"] == "response"
                   and x["state"] == "ok" for o in x["objects"] if o["role"] == "raw_response" and o["format"] == "utf8")
        (broken / "objects" / old["sha256"]).write_bytes((self.run / "objects" / old["sha256"]).read_bytes())
        ref.update(sha256=old["sha256"], bytes=old["bytes"])
        tamper._write_events(broken, events)
        tamper._reseal(broken, events, {"damage": "text-only edit"})
        bad = vf.verify(broken, SCHEMA)
        self.assertFalse(bad["ok"])
        self.assertTrue(any("payload content differs" in p for p in bad["problems"]), bad["problems"])
        self.assertTrue(any("not the text consumed at parse" in p for p in bad["problems"]), bad["problems"])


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
            ignored = set(self.data.get("model_settings", {}).get("markdown_ignore_labels") or [])
            texts = [b.content for b in self.data["parsing_res_list"] if b.content and b.label not in ignored]
            return {"markdown_texts": "\n\n".join(texts), "markdown_images": {}}

        @property
        def json(self):
            return {"res": {"input_path": self.data["input_path"], "width": self.data.get("width"),
                            "height": self.data.get("height"), "parsing_res_list": [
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
        self.assertEqual(rows_b["p001-t1"]["failure_origin"], "error_events")
        # rebuilt from the granted error events in the SDK's own message format; the body here is not JSON,
        # so the SDK text is the bare "Error code: 500" — identical to the live terminal's reason
        self.assertEqual(rows_b["p001-t1"]["reason"], "RuntimeError: Exception from the 'vlm' worker: Error code: 500")
        trace_b = json.loads((Path(self.tmp.name) / "response/input/trace.json").read_text())
        self.assertNotIn("reason", trace_b["pages"][1]["terminal"])        # the live terminal text never reached B
        self.assertEqual((sa["model_calls"], sa["network_calls"]), (0, 0))

    def test_assemble_stage_failure_is_reproduced(self):
        """A page whose recognised blocks yield empty Markdown: A and B must fail where it failed."""
        run, _ = build_run(Path(self.tmp.name) / "blank", pages=("ok", "blank"))
        from scripts.r003 import compare as cmp
        outs = {}
        for mode in ("assembly", "response"):
            out = Path(self.tmp.name) / ("blank-" + mode)
            rp.prepare(run, out, mode)
            summary = rp.execute(out / "input", out / "out", mode, self.real, sandbox=False)
            rows = {r["page_id"]: r for r in summary["rows"]}
            self.assertEqual((rows["p001-t1"]["state"], rows["p001-t1"]["failure_stage"]), ("failed", "assemble"), rows["p001-t1"])
            self.assertEqual(rows["p001-t1"]["reason"], "ValueError: Blank Markdown")
            outs[mode] = out / "out"
        report = cmp.compare(run, outs["assembly"], outs["response"])
        for mode, m in report["modes"].items():
            self.assertEqual((m["eligible"], m["matched"], m["mismatched"], m["unresolved"]), (2, 2, 0, 0), m["pages"])
            self.assertEqual((m["reference_failures"], m["reference_failures_reproduced"], m["replay_failed"]), (1, 1, 1))
            # the matched count is two different things: a byte-identical rebuild and a reproduced failure
            self.assertEqual((m["rebuilt_identical"], m["failure_reproduced_replayed_path"],
                              m["failure_rebuilt_from_error_events"], m["failure_reason_identical"]), (1, 1, 0, 1))
            failed = next(p for p in m["pages"] if p["reference"] == "error")
            self.assertEqual((failed["failure_origin"], failed["reason_identical"]), ("replayed_path", True))

    def test_amended_copy_changes_output(self):
        """Anti-cheat: one digit of one response changed legitimately → V passes and the replayed output changes."""
        dst, hits = tamper.amend(self.run, Path(self.tmp.name) / "amended", "p000", 1, "r0", "-42", "42")
        self.assertEqual(hits, 1)
        self.assertTrue(vf.verify(dst, SCHEMA)["ok"])                     # a legal new input, not a damaged copy
        self._replay("response", name="base")
        self._replay("response", run=dst, name="am")
        self.assertEqual((Path(self.tmp.name) / "base/out/out/p000-t1.md").read_bytes(), ("Total -42 items" + NL + "Second block").encode())
        self.assertEqual((Path(self.tmp.name) / "am/out/out/p000-t1.md").read_bytes(), ("Total 42 items" + NL + "Second block").encode())
        from scripts.r003 import compare as cmp
        report = cmp.compare(self.run, response_out=Path(self.tmp.name) / "am/out")   # original reference vs amended replay
        b = report["modes"]["response"]
        self.assertEqual((b["matched"], b["mismatched"], b["unresolved"]), (1, 1, 0), b["pages"])
        self.assertEqual([p["result"] for p in b["pages"] if p["page_id"] == "p000-t1"], ["parse"])
        # A replays from the rebound parsed block and must change the same way
        self._replay("assembly", run=dst, name="am-a")
        self.assertEqual((Path(self.tmp.name) / "am-a/out/out/p000-t1.md").read_bytes(), ("Total 42 items" + NL + "Second block").encode())

    def test_sdk_error_text_formats(self):
        """The replay rebuilds openai 3.76.1's message from the recorded body; nothing else is needed."""
        body = json.dumps({"error": {"code": 500, "message": "The model produced output that does not match the "
                                                               "expected peg-native format", "type": "server_error"}}).encode()
        self.assertEqual(rp.sdk_status_error_text(500, body),
                         "Error code: 500 - The model produced output that does not match the expected peg-native format")
        self.assertEqual(rp.sdk_status_error_text(503, b"Service Unavailable"), "Error code: 503")   # not JSON → bare code
        self.assertEqual(rp.sdk_status_error_text(500, b'{"message": "x"}'), "Error code: 500 - x")      # body is the error
        self.assertEqual(rp.sdk_transport_error_text("ReadTimeout"), "Request timed out.")
        self.assertEqual(rp.sdk_transport_error_text("ConnectError"), "Connection error.")

    def test_compare_judge(self):
        from scripts.r003 import compare as cmp
        self._replay("assembly")
        self._replay("response")
        report = cmp.compare(self.run, Path(self.tmp.name) / "assembly/out", Path(self.tmp.name) / "response/out")
        a, b = report["modes"]["assembly"], report["modes"]["response"]
        self.assertEqual((a["matched"], a["mismatched"], a["unresolved"], a["ineligible_reference"]), (1, 0, 0, 1), a)
        self.assertEqual((b["matched"], b["mismatched"], b["unresolved"]), (2, 0, 0), b)
        self.assertEqual(b["reference_failures_reproduced"], 1)
        self.assertEqual((b["rebuilt_identical"], b["failure_rebuilt_from_error_events"], b["failure_reason_identical"]), (1, 1, 1))
        ok, diffs = cmp.twice_consistent(Path(self.tmp.name) / "assembly/out", Path(self.tmp.name) / "assembly/out")
        self.assertTrue(ok, diffs)

    def test_summarize_from_artifacts(self):
        """results.json is generated from the artifacts alone: V/A/B groups per source, counts only."""
        import argparse
        from scripts.r003 import summarize as sm
        runs = Path(self.tmp.name) / "runs"
        run, _ = build_run(runs / "b1-failures", pages=("ok", "blank", "peg"))
        write(runs / "verify-b1-failures.json", vf.verify(run, SCHEMA))
        outs = {}
        for mode, letter in (("assembly", "a"), ("response", "b")):
            out = runs / f"replay-{letter}-b1-failures"
            rp.prepare(run, out, mode)
            summary = rp.execute(out / "input", out / "out", mode, self.real, sandbox=False)
            write(out / "replay-summary.json", {"mode": mode, "two_processes_identical": True, "differences": [],
                                                "runs": [{"pid": summary["pid"], "guard": summary["guard"]}]})
            outs[mode] = out / "out"
        from scripts.r003 import compare as cmp
        write(runs / "compare-b1-failures.json", cmp.compare(run, outs["assembly"], outs["response"]))
        (runs / "damage").mkdir()
        tamper.damage(run, runs / "damage" / "b1-failures-tamper-seal", "tamper-seal")
        write(runs / "damage" / "b1-failures-tamper-seal.verify.json", vf.verify(runs / "damage" / "b1-failures-tamper-seal", SCHEMA))
        args = sm.add_arguments(argparse.ArgumentParser()).parse_args(
            ["--runs", str(runs), "--out", str(Path(self.tmp.name) / "results.json"), "--base", "0" * 40, "--measured", "0" * 40,
             "--status", "PARTIAL", "--captures", "b1-failures", "--replayed", "b1-failures", "--environment-run", "b1-failures",
             "--failures-run", "b1-failures", "--q1", "已定位", "--q2", "已定位", "--q3", "证据不足", "--q4", "已定位"])
        self.assertEqual(sm._main(args), 0)
        results = json.loads((Path(self.tmp.name) / "results.json").read_text(encoding="utf8"))
        self.assertEqual((results["base_sha"], results["measured_sha"], results["status"]), ("0" * 40, "0" * 40, "PARTIAL"))
        modes = {g["mode"]: g for g in results["replay"]}
        self.assertEqual(sorted(modes), ["A", "B", "V"])
        self.assertEqual((modes["V"]["eligible"], modes["V"]["unresolved"]), (4, 0))       # 3 formal attempts + 1 warmup
        self.assertEqual((modes["A"]["eligible"], modes["A"]["matched"], modes["A"]["reference_failures_reproduced"],
                          modes["A"]["not_attempted"]), (2, 2, 1, 0))                       # the 500 page is before A's boundary
        self.assertEqual((modes["B"]["eligible"], modes["B"]["matched"], modes["B"]["reference_failures_reproduced"]), (3, 3, 2))
        self.assertEqual((modes["A"]["model_calls"], modes["A"]["network_calls"]), (0, 0))
        self.assertEqual(results["negative_controls"]["damages_rejected"], 1)
        self.assertEqual([q["label"] for q in results["questions"]], ["已定位", "已定位", "证据不足", "已定位"])
        self.assertEqual((len(results["questions"][0]["facts"]), len(results["questions"][1]["facts"])), (1, 1))  # blank / 500
        self.assertEqual(results["questions"][0]["facts"][0]["final_md_bytes"], 0)
        self.assertEqual(results["questions"][1]["facts"][0]["responses_error"], 3)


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
