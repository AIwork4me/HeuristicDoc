"""Synthetic tests for the R008 adapter. No private crops or model calls."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import tempfile
import unittest

import numpy as np

from scripts.r008 import adapter, config, controls, evidence
from scripts.r008.pixels import reference_gray, rgb_to_gray, route_rgb


def sha(data):
    return hashlib.sha256(data).hexdigest()


def write_obj(root, data):
    digest = sha(data)
    (Path(root) / "objects").mkdir(parents=True, exist_ok=True)
    (Path(root) / "objects" / digest).write_bytes(data)
    return digest


def ref(data, role, fmt):
    return {"role": role, "format": fmt, "bytes": len(data), "sha256": sha(data)}


class ConfigTests(unittest.TestCase):
    def test_mapping_is_frozen_and_conservative(self):
        self.assertEqual(config.coarse_label("text"), "body")
        self.assertEqual(config.coarse_label("paragraph_title"), "heading")
        self.assertEqual(config.coarse_label("figure_title"), "caption")
        self.assertEqual(config.coarse_label("number"), "folio")
        self.assertEqual(config.coarse_label("header"), "header")
        self.assertEqual(config.coarse_label("footer"), "footer")
        self.assertEqual(config.coarse_label("display_formula"), "display_math")
        for raw in ("table", "footnote", "formula_number", "inline_formula",
                    "aside_text", "vertical_text", "reference_content", "vision_footnote"):
            self.assertEqual(config.coarse_label(raw), "other")
        self.assertEqual(config.coarse_label("unknown_new_label"), "unknown")
        self.assertEqual(config.coarse_label(None), "unknown")

    def test_prompt_contract(self):
        self.assertEqual(config.expected_prompt("table"), config.PROMPT_TABLE)
        self.assertEqual(config.expected_prompt("display_formula"), config.PROMPT_FORMULA)
        self.assertEqual(config.expected_prompt("inline_formula"), config.PROMPT_FORMULA)
        self.assertEqual(config.expected_prompt("formula_number"), config.PROMPT_OCR)
        self.assertEqual(config.expected_prompt("text"), config.PROMPT_OCR)
        self.assertEqual(config.expected_prompt("image"), None)


class PixelTests(unittest.TestCase):
    def test_gray_formula_matches_wide_integer_reference(self):
        rng = np.random.default_rng(3)
        rgb = rng.integers(0, 256, size=(5, 7, 3), dtype=np.uint8).tobytes()
        self.assertEqual(rgb_to_gray(rgb, 7, 5), reference_gray(rgb, 7, 5))

    def test_route_positive_six_buckets(self):
        for expected, kwargs in [
                ("C1", dict(n=1, w=60, h=40, label="body")),
                ("C2", dict(n=1, w=340, h=40, label="body")),
                ("C3", dict(n=1, w=60, h=40, label="heading")),
                ("C4", dict(n=1, w=60, h=40, label="footer")),
                ("C5", dict(n=3, w=60, h=40, label="body")),
                ("C6", dict(n=1, w=60, h=40, label="display_math"))]:
            self.assertEqual(route_rgb(**controls.make_stripe(**kwargs)).code, expected)

    def test_no_side_channel(self):
        with self.assertRaises(TypeError):
            route_rgb(**controls.make_stripe(), filename="private", group="H")


class ClockTests(unittest.TestCase):
    def test_tick_pattern_returns_conservative_16ms(self):
        times = [0, 16_000_000, 31_000_000, 47_000_000, 62_000_000, 94_000_000]
        info = evidence.detect_quantum({"p": [{"mono_ns": x} for x in times]})
        self.assertEqual(info["q_ns"], 16_000_000)
        self.assertTrue(info["gap_distribution_checked"])
        self.assertEqual(info["min_positive_gap_ns"], 15_000_000)
        self.assertEqual(info["max_positive_gap_ns"], 32_000_000)

    def test_irregular_clock_unknown(self):
        times = [0, 3_000_000, 7_000_000]
        self.assertIsNone(evidence.detect_quantum({"p": [{"mono_ns": x} for x in times]})["q_ns"])
        times = [0, 15_100_000, 30_200_000]
        self.assertIsNone(evidence.detect_quantum({"p": [{"mono_ns": x} for x in times]})["q_ns"])

    def test_median3(self):
        self.assertEqual(adapter.median3([9, 2, 5]), 5)


class AttemptPairTests(unittest.TestCase):
    def event(self, eid, stage, state, mono, parent=None, request_id="q1", attempt=1,
              regions=("r0",), trial=1):
        return {"event_id": eid, "stage": stage, "state": state, "mono_ns": mono,
                "parents": [parent] if parent else [], "request_id": request_id,
                "attempt": attempt, "regions": list(regions), "trial": trial,
                "objects": []}

    def test_parent_pairing_handles_duplicate_request_id(self):
        events = [
            self.event("b1", "request", "begin", 100, "s1", "q1", 1),
            self.event("r1", "response", "ok", 200, "b1", "q1", 1),
            self.event("b2", "request", "begin", 300, "s1", "q1", 1),
            self.event("r2", "response", "ok", 400, "b2", "q1", 1),
        ]
        paired = evidence.pair_attempts(events)
        self.assertEqual(len(paired["attempts"]), 2)
        self.assertEqual([a["begin_event"] for a in paired["attempts"]], ["b1", "b2"])
        self.assertEqual(paired["attempts"][1]["response_event"], "r2")
        self.assertEqual(paired["unpaired_begins"], [])

    def test_unpaired_and_orphan_detected(self):
        events = [
            self.event("b1", "request", "begin", 100, "s1", "q1", 1),
            self.event("r2", "response", "ok", 300, "missing-parent", "q2", 1),
        ]
        paired = evidence.pair_attempts(events)
        self.assertEqual(paired["unpaired_begins"], ["b1"])
        self.assertEqual(paired["orphan_responses"], ["r2"])

    def test_sealed_pair_override_repairs_duplicate_parent(self):
        events = [
            self.event("b1", "request", "begin", 100, "s1", "q1", 1),
            self.event("b2", "request", "begin", 200, "s1", "q1", 1),
            self.event("r1", "response", "ok", 150, "b1", "q1", 1),
            self.event("r2", "response", "ok", 250, "b1", "q1", 1),
        ]
        normal = evidence.pair_attempts(events)
        self.assertEqual(normal["unpaired_begins"], ["b2"])
        fixed = evidence.pair_attempts(events, {"b1": "r1", "b2": "r2"})
        self.assertEqual(len(fixed["attempts"]), 2)
        self.assertEqual(fixed["unpaired_begins"], [])
        self.assertEqual(fixed["attempts"][1]["response_event"], "r2")
        self.assertEqual(fixed["repair_pair_overrides"], 2)


class RepairTests(unittest.TestCase):
    def test_sealed_reattribution_is_read_without_adding_requests(self):
        root = Path(tempfile.mkdtemp(prefix="r008-repair-"))
        try:
            page = root / "page"
            page.mkdir()
            repaired = [{"event_id": "p1t1s33", "stage": "request", "state": "begin",
                         "regions": ["r12"], "request_id": "q1116", "attempt": 1, "trial": 1}]
            raw = ("".join(json.dumps(e) + "\n" for e in repaired)).encode()
            (page / "repaired-events.jsonl").write_bytes(raw)
            trace_raw = b"{}\n"
            (page / "trace.json").write_bytes(trace_raw)
            proposal = {"schema": "hd.r006.repair-proposal.v1",
                        "status": "PROPOSAL_ONLY_NOT_APPLIED",
                        "evidence_modified": False, "no_model_calls": True}
            proposal_raw = json.dumps(proposal).encode()
            (page / "repair-receipt.json").write_bytes(proposal_raw)
            receipt = {"schema": "hd.r006.repair-apply.v1", "status": "APPLIED",
                       "confirmation": "APPLY_OFFLINE_ATTRIBUTION_REPAIR",
                       "events_jsonl_modified": False, "model_calls": 0,
                       "proposal_receipt_sha256": sha(proposal_raw),
                       "proposal_trace_sha256": sha(trace_raw),
                       "written_files": {"repaired-events.jsonl": sha(raw)}}
            (page / "apply-receipt.json").write_text(json.dumps(receipt), encoding="utf-8")
            result = evidence.repair_binding(page)
            self.assertEqual(result["binding"], {"p1t1s33": ["r12"]})
            self.assertEqual(result["written_files"], 1)
        finally:
            shutil.rmtree(root)


class AssociationTests(unittest.TestCase):
    def test_classes(self):
        self.assertEqual(adapter.association_class(1, 1), "1:1")
        self.assertEqual(adapter.association_class(1, 0), "1:0")
        self.assertEqual(adapter.association_class(0, 1), "0:1")
        self.assertEqual(adapter.association_class(3, 1), "N:1")
        self.assertEqual(adapter.association_class(1, 3), "1:N")
        self.assertEqual(adapter.association_class(2, 3), "N:M")


class CleanTests(unittest.TestCase):
    def make_fake(self, content=b"abc", retry=False):
        root = Path(tempfile.mkdtemp(prefix="r008-clean-"))
        uid = "p" * 64
        page = root / uid
        page.mkdir()
        raw = json.dumps({"choices": [{"finish_reason": "stop",
                                        "message": {"role": "assistant", "content": "text"}}]}).encode()
        raw_sha = write_obj(root, raw)
        utf8 = b"text"
        utf8_sha = write_obj(root, utf8)
        encoded = b"PNG-DATA"
        enc_sha = write_obj(root, encoded)
        spec = json.dumps({"region": "r0", "attempt": 1}).encode()
        spec_sha = write_obj(root, spec)
        (page / "P0.md").write_bytes(b"md")
        (page / "P0R.md").write_bytes(b"md")
        (page / f"response-r0.json").write_bytes(raw)
        md_sha = sha(b"md")
        entry = {"slot": "r0", "coarse": "body", "prompt_ok": True,
                 "crop_sha256": enc_sha, "clean_blockers": [], "clean": False}
        attempt = {"attempt": "t1s9", "trial": 1, "attempt_no": 1, "state": "ok",
                   "same_key": True, "valid_time": True, "slot": "r0",
                   "bound_regions": ["r0"],
                   "begin_event": "p1t1s9", "response_event": "p1t1s10",
                   "begin_objects": [ref(spec, "request", "json"),
                                     ref(encoded, "encoded_image", "png")],
                   "response_objects": [{"role": "raw_response", "format": "json",
                                         "bytes": len(raw), "sha256": raw_sha},
                                        {"role": "raw_response", "format": "utf8",
                                         "bytes": len(utf8), "sha256": utf8_sha}]}
        attempts = [attempt]
        if retry:
            attempts.append({**attempt, "attempt": "t1s11", "attempt_no": 2,
                             "begin_event": "p1t1s11", "response_event": "p1t1s12"})
        info = {"row": {"case": "OK", "action": "identity", "terminal": "ok",
                        "md_sha256": md_sha},
                "trace": {"action": "identity", "case": "OK", "terminal": "ok",
                          "all_regions_accounted": True, "omitted_regions": [], "errors": [],
                          "md_sha256": md_sha,
                          "primary": {"terminal": "ok", "responses": {"r0": raw_sha},
                                      "obligation_count": 1},
                          "resolved": {"r0": {"response_sha256": raw_sha,
                                              "nonempty": True, "method": "reuse"}},
                          "extra": {}},
                "slots": {"r0": entry}, "attempts": attempts, "entries": 1,
                "region_details": {}, "clock_ok": True, "skipped_events": 0,
                "repair": None, "_skipped_regions": [], "_page_dir": str(page)}
        return root, info, entry

    def test_clean_positive(self):
        root, info, entry = self.make_fake()
        try:
            self.assertEqual(adapter.clean_checks(info, "r0", entry, True, root), [])
        finally:
            shutil.rmtree(root)

    def test_retry_and_empty_response_are_blocked(self):
        root, info, entry = self.make_fake(retry=True)
        try:
            blockers = adapter.clean_checks(info, "r0", entry, True, root)
            self.assertIn("attempt_count_2", blockers)
        finally:
            shutil.rmtree(root)
        root, info, entry = self.make_fake(content=b"")
        try:
            bad = json.dumps({"choices": [{"finish_reason": "stop",
                                           "message": {"role": "assistant", "content": ""}}]}).encode()
            sha_bad = sha(bad)
            (root / "objects" / sha_bad).write_bytes(bad)
            empty = b""
            empty_sha = sha(empty)
            (root / "objects" / empty_sha).write_bytes(empty)
            (Path(info["_page_dir"]) / "response-r0.json").write_bytes(bad)
            info["trace"]["primary"]["responses"]["r0"] = sha_bad
            info["trace"]["resolved"]["r0"]["response_sha256"] = sha_bad
            info["attempts"][0]["response_objects"][0]["sha256"] = sha_bad
            info["attempts"][0]["response_objects"][0]["bytes"] = len(bad)
            info["attempts"][0]["response_objects"][1]["sha256"] = empty_sha
            info["attempts"][0]["response_objects"][1]["bytes"] = 0
            blockers = adapter.clean_checks(info, "r0", entry, True, root)
            self.assertIn("empty_response_content", blockers)
        finally:
            shutil.rmtree(root)


class ControlTests(unittest.TestCase):
    def test_all_synthetic_controls_pass(self):
        result = controls.run_controls()
        self.assertTrue(result["passed"], [r for r in result["receipts"] if not r["passed"]])
        self.assertEqual(result["passed_count"], result["tests"])


if __name__ == "__main__":
    unittest.main()
