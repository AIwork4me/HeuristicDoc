"""Offline tests for proposal-only R006 page repair logic. No private data."""
import copy
import hashlib
import unittest

from scripts.r006 import repair_page


def sha(data):
    return hashlib.sha256(data).hexdigest()


class Fixture:
    def __init__(self):
        self.objects = {}
        self.uid = "p1"
        self.crop_dup = sha(b"duplicate-crop")
        self.crop_0 = sha(b"crop-0")
        self.crop_3 = sha(b"crop-3")
        self.spec_dup = self.spec("r1")
        self.spec_0 = self.spec("r0")
        self.spec_3 = self.spec("r3")
        self.resp_ok_0 = self.response("one", "A")
        self.resp_ok_3 = self.response("three", "C")
        self.resp_dup_1 = self.response("dup-one", "Prove that")
        self.resp_dup_2 = self.response("dup-two", "Prove that")
        self.events = self.build()

    def add(self, raw):
        digest = sha(raw)
        self.objects[digest] = raw
        return digest

    def spec(self, region):
        import json
        obj = {"model": "m", "messages": [{"role": "user", "content": [
            {"type": "image_url", "image_url": {"url": "sha256:" + self.crop_dup}},
            {"type": "text", "text": "OCR:"}]}],
            "request_kwargs": {"temperature": 0}, "image_format": "PNG",
            "region": region, "attempt": 1}
        return self.add(json.dumps(obj, ensure_ascii=False).encode("utf8"))

    def response(self, rid, text):
        import json
        obj = {"id": rid, "choices": [{"message": {"content": text}}]}
        return self.add(json.dumps(obj, ensure_ascii=False).encode("utf8"))

    def ref(self, digest, role, fmt):
        raw = self.objects.get(digest, b"")
        return {"role": role, "sha256": digest, "bytes": len(raw), "format": fmt}

    def event(self, seq, stage, state, **kwargs):
        event = {"schema": "hd.trace.event.v1", "page_id": self.uid, "trial": 1,
                 "seq": seq, "event_id": self.uid + "t1s" + str(seq),
                 "stage": stage, "state": state, "regions": [], "objects": []}
        event.update(kwargs)
        return event

    def begin(self, seq, rid, region, spec, crop, parents=None):
        return self.event(seq, "request", "begin", request_id=rid, attempt=1,
                          regions=[region], parents=parents or [self.uid + "t1s" + str(seq - 1)],
                          objects=[self.ref(spec, "request", "json"),
                                   self.ref(crop, "encoded_image", "png")])

    def response_event(self, seq, rid, region, raw, parents):
        return self.event(seq, "response", "ok", request_id=rid, attempt=1,
                          regions=[region], parents=parents,
                          objects=[self.ref(raw, "raw_response", "json")])

    def build(self):
        first_dup = self.uid + "t1s3"
        return [
            self.begin(1, "q10", "r0", self.spec_0, self.crop_0, parents=[]),
            self.response_event(2, "q10", "r0", self.resp_ok_0, [self.uid + "t1s1"]),
            self.begin(3, "q2", "r1", self.spec_dup, self.crop_dup),
            self.response_event(4, "q2", "r1", self.resp_dup_1, [first_dup]),
            self.begin(5, "q3", "r3", self.spec_3, self.crop_3, parents=[self.uid + "t1s4"]),
            self.response_event(6, "q3", "r3", self.resp_ok_3, [self.uid + "t1s5"]),
            self.begin(7, "q2", "r1", self.spec_dup, self.crop_dup, parents=[self.uid + "t1s6"]),
            self.response_event(8, "q2", "r1", self.resp_dup_2, [first_dup]),
            self.event(9, "request", "skipped", request_id="q1", attempt=1,
                       regions=["r1"], parents=[self.uid + "t1s8"], reason="aborted_before_send: page attempt ended"),
            self.event(10, "terminal", "ok", parents=[self.uid + "t1s9"])
        ]

    def entries(self):
        return {
            0: {"j": 0, "crop_sha256": self.crop_0, "prompt": "OCR:", "pixel_key": [112896, 1003520]},
            1: {"j": 1, "crop_sha256": self.crop_dup, "prompt": "OCR:", "pixel_key": [112896, 1003520]},
            2: {"j": 2, "crop_sha256": self.crop_dup, "prompt": "OCR:", "pixel_key": [112896, 1003520]},
            3: {"j": 3, "crop_sha256": self.crop_3, "prompt": "OCR:", "pixel_key": [112896, 1003520]},
        }

    def raw_results(self):
        return {"r0": "A", "r1": "Prove that", "r2": "Prove that", "r3": "C"}

    def get(self, ref):
        return self.objects[ref["sha256"]]


class RepairCorrection(unittest.TestCase):
    def test_detects_and_corrects_single_duplicate_collision(self):
        f = Fixture()
        correction = repair_page.plan_correction(f.events, f.entries(), f.raw_results(), f.get)
        self.assertEqual(correction["duplicate_request_id"], "q2")
        self.assertEqual(correction["missing_request_id"], "q1")
        self.assertEqual(correction["duplicate_region"], "r1")
        self.assertEqual(correction["missing_region"], "r2")
        self.assertEqual([p["begin_seq"] for p in correction["pairs"]], [3, 7])
        self.assertEqual([p["response_seq"] for p in correction["pairs"]], [4, 8])
        self.assertEqual(correction["skipped_event"]["seq"], 9)
        original = copy.deepcopy(f.events)
        kept = repair_page.apply_correction(f.events, correction)
        self.assertEqual(f.events, original)
        self.assertEqual(len(f.events), 10)
        self.assertEqual(len(kept), 9)
        by_seq = {e["seq"]: e for e in kept}
        self.assertNotIn(9, by_seq)
        self.assertEqual((by_seq[3]["request_id"], by_seq[3]["regions"]), ("q1", ["r2"]))
        self.assertEqual((by_seq[4]["request_id"], by_seq[4]["regions"]), ("q1", ["r2"]))
        self.assertEqual(by_seq[4]["parents"], [by_seq[3]["event_id"]])
        self.assertEqual((by_seq[7]["request_id"], by_seq[7]["regions"]), ("q2", ["r1"]))
        self.assertEqual(by_seq[8]["parents"], [by_seq[7]["event_id"]])
        self.assertEqual(by_seq[10]["parents"], [by_seq[8]["event_id"]])

    def test_rejects_different_response_text(self):
        f = Fixture()
        f.events[7] = f.response_event(8, "q2", "r1", f.response("dup-two", "Other"),
                                       [f.uid + "t1s3"])
        with self.assertRaisesRegex(ValueError, "response contents differ"):
            repair_page.plan_correction(f.events, f.entries(), f.raw_results(), f.get)

    def test_rejects_different_missing_crop(self):
        f = Fixture()
        entries = f.entries()
        entries[2]["crop_sha256"] = sha(b"different")
        with self.assertRaisesRegex(ValueError, "entry crop differs"):
            repair_page.plan_correction(f.events, entries, f.raw_results(), f.get)

    def test_rejects_different_raw_results(self):
        f = Fixture()
        raw = f.raw_results()
        raw["r2"] = "different"
        with self.assertRaisesRegex(ValueError, "raw_results for the two regions differ"):
            repair_page.plan_correction(f.events, f.entries(), raw, f.get)

    def test_rejects_second_collision(self):
        f = Fixture()
        extra = f.events[4]  # begin q3 at seq 5 is already there; duplicate it as q3 begin
        clone = copy.deepcopy(f.events[4])
        clone["seq"] = 11
        clone["event_id"] = f.uid + "t1s11"
        f.events.append(clone)
        with self.assertRaisesRegex(ValueError, "exactly one duplicated request id"):
            repair_page.plan_correction(f.events, f.entries(), f.raw_results(), f.get)

    def test_rejects_missing_skipped_event(self):
        f = Fixture()
        f.events = [e for e in f.events if not (e["stage"] == "request" and e["state"] == "skipped")]
        with self.assertRaisesRegex(ValueError, "expected one attempt-1 duplicate and one skipped request"):
            repair_page.plan_correction(f.events, f.entries(), f.raw_results(), f.get)


if __name__ == "__main__":
    unittest.main()
