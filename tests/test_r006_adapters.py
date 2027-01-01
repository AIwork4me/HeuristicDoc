"""Offline tests for duplicate-request attribution in the R003 bypass adapters."""
import asyncio
import base64
import json
import types
import unittest

import numpy as np

from scripts.r003 import adapters


class FakeRecorder:
    def __init__(self):
        self.ctx = {"page_id": "p1", "trial": 1}
        self.events = []
        self.requests = {}

    @property
    def closed(self):
        return self.ctx is None or self.ctx.get("closed", False)

    def set_stage(self, stage):
        if self.ctx is not None:
            self.ctx["stage"] = stage

    def event(self, stage, state, regions=None, request_id=None, attempt=None, reason=None,
              failure_stage=None, objects=(), duration_ns=None, parents=None):
        eid = "e%d" % (len(self.events) + 1)
        if stage == "request":
            self.requests.setdefault((request_id, attempt), (eid, state))
        elif stage == "response":
            parent = (parents or [None])[0]
            self.requests[(request_id, attempt)] = (parent, state)
        self.events.append({"event_id": eid, "stage": stage, "state": state,
                            "regions": list(regions or []), "request_id": request_id,
                            "attempt": attempt, "reason": reason,
                            "parents": list(parents) if parents is not None else None,
                            "objects": list(objects)})
        return eid

    def request_parent(self, rid, attempt):
        item = self.requests.get((rid, attempt))
        return item[0] if item else None


class FakePred:
    def __init__(self, http):
        self.genai_client = types.SimpleNamespace(
            _client=types.SimpleNamespace(_client=http))

    def process(self, data, **kwargs):
        return data

    def _doc_vlm_genai_build_request_specs(self, client, data, image_format, max_new_tokens,
                                           skip_special_tokens, repetition_penalty, temperature,
                                           top_p, min_pixels, max_pixels):
        specs = []
        for item in data:
            png = adapters.encoded_png(item["image"])
            url = "data:image/%s;base64,%s" % (
                image_format.lower(), base64.b64encode(png).decode("ascii"))
            messages = [{"role": "user", "content": [
                {"type": "image_url", "image_url": {"url": url}},
                {"type": "text", "text": item["query"]}]}]
            specs.append((messages, {"temperature": 0}))
        return specs


class FakeHttp:
    def __init__(self):
        self.event_hooks = {"request": [], "response": []}
        self._transport = None


class FakeResponse:
    def __init__(self, request, status_code=200, content=None):
        self.request = request
        self.status_code = status_code
        payload = {"choices": [{"message": {"content": content or "ok"}}]}
        self.content = json.dumps(payload).encode("utf8")

    async def aread(self):
        return self.content


def _img(seed):
    arr = np.zeros((4, 4, 3), dtype=np.uint8)
    arr[..., 0] = seed
    return arr


def _request(messages):
    return types.SimpleNamespace(
        content=json.dumps({"messages": messages}).encode("utf8"), extensions={})


class AdapterHelpers(unittest.TestCase):
    def test_region_queue_is_fifo_and_scope_reset(self):
        state = {}
        adapters._reset_region_queue(state, ("p1", 1))
        key = ("same-sha", "OCR:")
        adapters._region_queue_add(state, key, "r1")
        adapters._region_queue_add(state, key, "r2")
        self.assertEqual(adapters._region_queue_take(state, key), "r1")
        self.assertEqual(adapters._region_queue_take(state, key), "r2")
        self.assertIsNone(adapters._region_queue_take(state, key))
        adapters._reset_region_queue(state, ("p1", 1))
        self.assertIsNone(adapters._region_queue_take(state, key))
        adapters._region_queue_add(state, key, "r9")
        adapters._reset_region_queue(state, ("p2", 1))
        self.assertIsNone(adapters._region_queue_take(state, key))

    def test_pending_registered_claim_and_retry(self):
        pending = {}
        key = (("p1", 1), b"img", "OCR:")
        adapters._pending_add(pending, key, "q1")
        adapters._pending_add(pending, key, "q2")
        e1, retry1 = adapters._pending_claim_request(pending, key, lambda *a: None)
        e2, retry2 = adapters._pending_claim_request(pending, key, lambda *a: None)
        self.assertEqual((e1[0], e1[1], e1[2], retry1), ("q1", 1, "open", False))
        self.assertEqual((e2[0], e2[1], e2[2], retry2), ("q2", 1, "open", False))
        self.assertIsNone(adapters._pending_claim_request(pending, key, lambda *a: None)[0])
        e1[2] = "error"
        retry, is_retry = adapters._pending_claim_request(pending, key, lambda *a: None)
        self.assertEqual((retry[0], retry[1], retry[2], is_retry), ("q1", 2, "open", True))
        self.assertEqual(adapters._pending_claim_response(pending, key, "q2", 1), e2)
        e2[2] = "ok"
        self.assertEqual(adapters._pending_claim_response(pending, key), retry)

    def test_request_token_scope_and_fallback(self):
        request = types.SimpleNamespace(extensions={})
        entry = ["q7", 2, "open"]
        adapters._set_request_token(request, {"scope": ("p1", 1), "entry": entry})
        token = adapters._get_request_token(request)
        self.assertEqual(token["scope"], ("p1", 1))
        self.assertIs(adapters._entry_for_token(token, ("p1", 1)), entry)
        self.assertIsNone(adapters._entry_for_token(token, ("p2", 1)))
        self.assertIsNone(adapters._entry_for_token("junk", ("p1", 1)))
        self.assertEqual(adapters._get_request_token(types.SimpleNamespace(extensions={})), None)


class AdapterIntegration(unittest.TestCase):
    def make_harness(self):
        http = FakeHttp()
        pred = FakePred(http)

        def collect_original(i, blocks_for_img, imgs_in_doc, cfg):
            entries = []
            for j, block in enumerate(blocks_for_img):
                entries.append((i, j, block["img"], block.get("query", "OCR:"),
                                (112896, 1003520), {}))
            return entries, False, set()

        px = types.SimpleNamespace(
            layout_det_model=lambda images, **kw: [],
            _paddleocr_vl_filter_overlap_boxes=lambda res, mode: res,
            _paddleocr_vl_merge_adjacent_blocks=lambda blocks, cfg, correction=None: blocks,
            _paddleocr_vl_collect_block_vlm_inputs=collect_original,
            crop_by_boxes=lambda image, boxes, mode, **kw: [],
            _paddleocr_vl_aggregate_vlm_batches=lambda page_results: page_results,
            _paddleocr_vl_assemble_parsing_results=lambda *a, **k: None,
            vl_rec_model=pred)
        rec = FakeRecorder()
        uninstall, state = adapters.install(types.SimpleNamespace(paddlex_pipeline=px), rec)
        return types.SimpleNamespace(http=http, pred=pred, px=px, rec=rec,
                                     uninstall=uninstall, state=state)

    def register(self, h, blocks):
        entries, _, _ = h.px._paddleocr_vl_collect_block_vlm_inputs(
            0, blocks, [], {"image_labels": []})
        client = types.SimpleNamespace(_model_name="m")
        specs = []
        for item in entries:
            specs.extend(h.pred._doc_vlm_genai_build_request_specs(
                client, [{"image": item[2], "query": item[3]}], "PNG", 4096,
                False, None, None, None, None, None))
        return specs

    def send(self, h, requests):
        async def go():
            for request in requests:
                await h.http.event_hooks["request"][0](request)
        asyncio.run(go())

    def respond(self, h, responses):
        async def go():
            for response in responses:
                await h.http.event_hooks["response"][0](response)
        asyncio.run(go())

    def test_duplicate_crops_get_distinct_regions_and_tokens(self):
        h = self.make_harness()
        try:
            a, b, c = _img(10), _img(20), _img(30)
            specs = self.register(h, [{"img": a}, {"img": b}, {"img": b}, {"img": c}])
            requests = [_request(spec[0]) for spec in specs]
            self.send(h, [requests[1], requests[0], requests[2], requests[3]])
            begins = [e for e in h.rec.events if e["stage"] == "request" and e["state"] == "begin"]
            self.assertEqual([e["request_id"] for e in begins], ["q2", "q1", "q3", "q4"])
            self.assertEqual([e["regions"] for e in begins], [["r1"], ["r0"], ["r2"], ["r3"]])
            self.assertEqual(len({e["request_id"] for e in begins}), 4)
            self.respond(h, [FakeResponse(requests[3]), FakeResponse(requests[2]),
                             FakeResponse(requests[0]), FakeResponse(requests[1])])
            responses = [e for e in h.rec.events if e["stage"] == "response"]
            self.assertEqual([e["request_id"] for e in responses], ["q4", "q3", "q1", "q2"])
            self.assertEqual([e["regions"] for e in responses], [["r3"], ["r2"], ["r0"], ["r1"]])
            self.assertTrue(all(e["state"] == "ok" for e in responses))
            before = len(h.rec.events)
            h.state["flush_requests"](None)
            self.assertEqual(len(h.rec.events), before)
        finally:
            h.uninstall()

    def test_flush_settles_registered_and_open_entries(self):
        h = self.make_harness()
        try:
            specs = self.register(h, [{"img": _img(1)}])
            h.state["flush_requests"](None)
            skipped = [e for e in h.rec.events if e["stage"] == "request" and e["state"] == "skipped"]
            self.assertEqual(len(skipped), 1)
            self.assertEqual(skipped[0]["request_id"], "q1")
            self.assertEqual(skipped[0]["regions"], ["r0"])
            self.assertTrue(skipped[0]["reason"].startswith("aborted_before_send"))
            before = len(h.rec.events)
            h.state["flush_requests"](None)
            self.assertEqual(len(h.rec.events), before)
        finally:
            h.uninstall()

        h = self.make_harness()
        try:
            specs = self.register(h, [{"img": _img(1)}])
            request = _request(specs[0][0])
            self.send(h, [request])
            h.state["flush_requests"](None)
            errors = [e for e in h.rec.events if e["stage"] == "response" and e["state"] == "error"]
            self.assertEqual(len(errors), 1)
            self.assertEqual(errors[0]["request_id"], "q1")
            self.assertEqual(errors[0]["attempt"], 1)
            self.assertTrue(errors[0]["reason"].startswith("aborted_in_flight"))
            self.assertEqual(errors[0]["parents"], ["e2"])
        finally:
            h.uninstall()

    def test_http_error_retry_gets_second_attempt(self):
        h = self.make_harness()
        try:
            specs = self.register(h, [{"img": _img(7)}])
            first = _request(specs[0][0])
            self.send(h, [first])
            self.respond(h, [FakeResponse(first, status_code=500, content="err")])
            second = _request(specs[0][0])
            self.send(h, [second])
            self.respond(h, [FakeResponse(second, status_code=200, content="ok")])
            begins = [e for e in h.rec.events if e["stage"] == "request" and e["state"] == "begin"]
            self.assertEqual([(e["request_id"], e["attempt"]) for e in begins],
                             [("q1", 1), ("q1", 2)])
            responses = [e for e in h.rec.events if e["stage"] == "response"]
            self.assertEqual([(e["request_id"], e["attempt"], e["state"]) for e in responses],
                             [("q1", 1, "error"), ("q1", 2, "ok")])
            self.assertTrue(responses[0]["reason"].startswith("http 500"))
            self.assertEqual(responses[1]["parents"], ["e4"])
        finally:
            h.uninstall()


if __name__ == "__main__":
    unittest.main()
