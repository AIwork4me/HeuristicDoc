"""R003 round-2 offline tests: record shift, padding geometry, box matching, the loopback fault stub.

No model, server or GPU. The shift replay is exercised with the stand-in assembler from
tests.test_r003_trace (FakeReal) on a synthetic sealed run.
"""
import json
import tempfile
import unittest
import urllib.request
from pathlib import Path

from PIL import Image

from scripts.r003 import replay as rp
from scripts.r003 import robust
from scripts.r003 import verify as vf
from scripts.r003 import worker_fault as wf
from tests.test_r003_trace import SCHEMA, FakeReal, build_run


class GeometryTests(unittest.TestCase):
    def test_padding_offsets(self):
        self.assertEqual(robust.padded_width(467), 514)          # round(1.1 × 467) = round(513.7)
        self.assertEqual((robust.offset("left", 467), robust.offset("right", 467)), (47, 0))
        self.assertEqual(robust.padded_width(1000), 1100)

    def test_shift_moves_only_x_and_width(self):
        box = {"coordinate": [10, 20, 30, 40], "quad": [[10.5, 20.5], [30.5, 20.5], [30.5, 40.5], [10.5, 40.5]],
              "label": "text", "score": 0.9, "order": 1}
        obj = {"boxes": [box], "result": {"boxes": [dict(box)]}, "image_shape": [600, 467, 3],
               "post_merge_blocks": [{"box": [10, 20, 30, 40], "quad": [[10, 20], [30, 20], [30, 40], [10, 40]], "crop_shape": [20, 20, 3]}],
               "parsing_res_list": [{"j": 0, "bbox": [10, 20, 30, 40], "content": "x", "quad": None}],
               "res": {"width": 467, "height": 600, "parsing_res_list": [{"block_bbox": [10, 20, 30, 40], "block_content": "x"}],
                       "layout_det_res": {"boxes": [dict(box)]}}}
        robust.shift_layout(obj, 47, 514)
        self.assertEqual(obj["boxes"][0]["coordinate"], [57, 20, 77, 40])
        self.assertEqual(obj["boxes"][0]["quad"][0], [57.5, 20.5])
        self.assertEqual(obj["result"]["boxes"][0]["coordinate"], [57, 20, 77, 40])
        self.assertEqual(obj["image_shape"], [600, 514, 3])
        self.assertEqual(obj["post_merge_blocks"][0]["box"], [57, 20, 77, 40])
        self.assertEqual(obj["post_merge_blocks"][0]["crop_shape"], [20, 20, 3])      # the crop itself is untouched
        self.assertEqual(obj["parsing_res_list"][0]["bbox"], [57, 20, 77, 40])
        self.assertEqual(obj["res"]["width"], 514)
        self.assertEqual(obj["res"]["parsing_res_list"][0]["block_bbox"], [57, 20, 77, 40])
        self.assertEqual(obj["res"]["layout_det_res"]["boxes"][0]["coordinate"], [57, 20, 77, 40])

    def test_match_boxes_pre_declared_rule(self):
        def box(x1, y1, x2, y2, label="text", score=0.9):
            return {"coordinate": [x1, y1, x2, y2], "label": label, "score": score, "order": 1}
        orig = [box(0, 0, 10, 10, score=0.9), box(0, 20, 10, 30, score=0.8), box(0, 40, 10, 50, score=0.7)]
        var = [box(47, 0, 57, 10), box(47, 20, 57, 30, label="title"), box(300, 300, 310, 310)]   # third original missing, one extra
        m = robust.match_boxes(orig, var, 47)
        self.assertEqual((m["matched"], m["missing"], m["extra"], m["label_changed"]), (2, 1, 1, 1))
        shifted = [dict(b, coordinate=[b["coordinate"][0] + 47, b["coordinate"][1], b["coordinate"][2] + 47, b["coordinate"][3]])
                   for b in orig]
        same = robust.match_boxes(orig, shifted, 47)
        self.assertEqual((same["matched"], same["missing"], same["extra"], same["label_changed"]), (3, 0, 0, 0))
        # below the IoU threshold nothing matches
        far = robust.match_boxes(orig, [box(100, 0, 110, 10)], 47)
        self.assertEqual((far["matched"], far["extra"]), (0, 1))

    def test_pad_image_places_page_at_offset(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            src = tmp / "page.png"
            Image.new("RGB", (100, 40), (0, 0, 0)).save(src)
            (tmp / "in").mkdir()
            src = tmp / "in" / "page.png"
            Image.new("RGB", (100, 40), (0, 0, 0)).save(src)
            table = robust.pad_folder(tmp / "in", tmp / "out")
            self.assertEqual(sorted(p.name for p in (tmp / "out").iterdir() if p.suffix == ".png"),
                             ["page__left.png", "page__orig.png", "page__right.png"])
            self.assertEqual(table["page"]["left"], {"width": 100, "height": 40, "padded_width": 110, "offset_x": 10})
            self.assertEqual([p.name for p in (tmp / "out").iterdir()], ["page__left.png", "page__orig.png", "page__right.png"])
            self.assertTrue((tmp / "out.pad-table.json").is_file())
            with Image.open(tmp / "out" / "page__left.png") as im:
                self.assertEqual(im.size, (110, 40))
                self.assertEqual(im.getpixel((5, 20)), (255, 255, 255))        # left pad is white
                self.assertEqual(im.getpixel((15, 20)), (0, 0, 0))             # the page, shifted by 10
            with Image.open(tmp / "out" / "page__right.png") as im:
                self.assertEqual(im.getpixel((5, 20)), (0, 0, 0))
                self.assertEqual(im.getpixel((105, 20)), (255, 255, 255))


class ShiftReplayTests(unittest.TestCase):
    """Record shift of a sealed synthetic run: V passes, A and B reproduce the translated output."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.run, _ = build_run(Path(self.tmp.name) / "base", pages=("ok",))

    def tearDown(self):
        self.tmp.cleanup()

    def test_shift_passes_v_and_replays_translated(self):
        dst, n = robust.shift_run(self.run, Path(self.tmp.name) / "left", "left")
        self.assertGreater(n, 0)
        self.assertTrue(vf.verify(dst, SCHEMA)["ok"])
        note = json.loads((dst / "manifest.json").read_text(encoding="utf8"))["amended"]
        self.assertEqual(note["record_shift"], "left")
        outs = {}
        for mode in ("assembly", "response"):
            out = Path(self.tmp.name) / ("replay-" + mode)
            rp.prepare(dst, out, mode)
            rp.execute(out / "input", out / "out", mode, (FakeReal.Pipeline, FakeReal), sandbox=False)
            outs[mode] = out / "out"
        report = robust.shifted_report(self.run, dst, outs["assembly"], outs["response"])
        for mode in ("assembly", "response"):
            m = report["modes"][mode]
            self.assertEqual((m["reference_ok"], m["identical"], m["md_identical"], m["json_identical"]), (1, 1, 1, 1), m)
            self.assertEqual(m["pages"][0]["verdict"], "identical")
        # the coordinates really moved: block_bbox in the replayed JSON is translated by W' − W = 80
        js = json.loads((outs["response"] / "out" / "p000-t1.json").read_text(encoding="utf8"))
        self.assertEqual(js["res"]["parsing_res_list"][0]["block_bbox"], [80, 0, 90, 10])
        right, _ = robust.shift_run(self.run, Path(self.tmp.name) / "right", "right")
        self.assertTrue(vf.verify(right, SCHEMA)["ok"])


class StubTests(unittest.TestCase):
    """The loopback stub answers the OpenAI-compatible API with the scripted fault."""

    def _post(self, port, body=b"{}"):
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        req = urllib.request.Request(f"http://127.0.0.1:{port}/v1/chat/completions", data=body,
                                     headers={"Content-Type": "application/json"}, method="POST")
        try:
            with opener.open(req, timeout=5) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_none_http500_disconnect(self):
        for fault, expect in (("none", 200), ("http500", 500)):
            with self.subTest(fault=fault):
                stub = wf.Stub(fault).start()
                try:
                    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(
                            f"http://127.0.0.1:{stub.port}/v1/models", timeout=5) as r:
                        self.assertEqual(json.load(r)["data"][0]["id"], wf.b0.ALIAS)
                    status, payload = self._post(stub.port)
                    self.assertEqual(status, expect)
                    if fault == "none":
                        self.assertIn("synthetic block 1", payload["choices"][0]["message"]["content"])
                    else:
                        self.assertEqual(payload, wf.LLAMA_500)
                    self.assertEqual(stub.summary()["chat_requests"], 1)
                finally:
                    stub.stop()
        stub = wf.Stub("disconnect").start()
        try:
            with self.assertRaises(OSError):                   # closed without a response
                self._post(stub.port)
            self.assertEqual(stub.summary()["chat_failed"], 1)
        finally:
            stub.stop()
        stub = wf.Stub("http500", fail_every=2).start()
        try:
            self.assertEqual(self._post(stub.port)[0], 200)    # every second request fails
            self.assertEqual(self._post(stub.port)[0], 500)
        finally:
            stub.stop()


if __name__ == "__main__":
    unittest.main()
