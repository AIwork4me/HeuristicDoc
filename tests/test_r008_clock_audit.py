"""Synthetic-only tests for the R008 strict-clock evidence adapter.

No real run-04 file, full-02 page, pixels, GT or model is touched.
"""
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest

from scripts.r008 import clock_audit as C


def hexkey(text):
    return sha256(text.encode("utf-8")).hexdigest()


def canonical(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def event(uid, trial, seq, stage, state, mono, *, parents=(), regions=(),
          request_id=None, attempt=None):
    return {
        "schema": "hd.trace.event.v1", "run_id": RUN_ID, "page_id": uid,
        "trial": trial, "seq": seq, "event_id": f"{uid}t{trial}s{seq}",
        "parents": list(parents), "stage": stage, "state": state,
        "mono_ns": mono, "regions": list(regions), "objects": [],
        **({"request_id": request_id} if request_id is not None else {}),
        **({"attempt": attempt} if attempt is not None else {}),
    }


RUN_ID = "1" * 64
ADAPTER_SHA = "2" * 64


class Fixture:
    def __init__(self, root, *, overlap=False, missing=False):
        self.root = Path(root)
        self.support = self.root / "support"
        self.private = self.root / "private"
        self.full2 = self.root / "full2"
        self.out = self.root / "out"
        for p in (self.support, self.private, self.full2):
            p.mkdir(parents=True)
        self.kernel = {}
        for name in ("assess", "opportunity", "resample", "screen"):
            data = f"# synthetic kernel {name}\n".encode()
            (self.support / (name + ".py")).write_bytes(data)
            self.kernel[name] = sha256(data.replace(b"\r\n", b"\n")).hexdigest()
        self.overlap = overlap
        self.missing = missing
        self.group = "Z"
        self.pages = [hexkey("page-one"), hexkey("page-two"), hexkey("page-three")]
        self.sources = [hexkey("source-one"), hexkey("source-two"), hexkey("source-three")]
        self.bases = [1_000_000_000, 2_000_000_000, 3_000_000_000]
        if overlap:
            self.bases[2] = 2_001_500_000
        self.traces = []
        self.page_events = []
        self.group_rows = []
        self._build()

    def _page_events(self, uid, base, ms=10.0, recovery=0.0):
        input_id = f"{uid}t1s1"
        begin_id = f"{uid}t1s2"
        response_id = f"{uid}t1s3"
        events = [
            event(uid, 1, 1, "input", "begin", base),
            event(uid, 1, 2, "request", "begin", base + 1_000_000,
                  parents=[input_id], regions=["r0"], request_id="q0", attempt=1),
            event(uid, 1, 3, "response", "ok", base + 3_000_000,
                  parents=[begin_id], regions=["r0"], request_id="q0", attempt=1),
            event(uid, 1, 4, "terminal", "ok", base + 4_000_000,
                  parents=[response_id]),
        ]
        trace = {"uid": uid, "ms": ms, "recovery_ms": recovery, "case": "OK",
                 "action": "identity", "terminal": "ok", "extra": {}}
        if self.missing and uid == self.pages[0]:
            trace["extra"] = {"recovery": {"region_details": {"r9": {"ok": True}}}}
            trace["recovery_ms"] = 1.0
        trace_bytes = (json.dumps(trace, ensure_ascii=False, sort_keys=True,
                                  separators=(",", ":")) + "\n").encode("utf-8")
        (self.full2 / uid).mkdir()
        (self.full2 / uid / "trace.json").write_bytes(trace_bytes)
        row = {
            "page": uid, "source": self.sources[self.pages.index(uid)],
            "group": self.group, "part": "first", "scan_ns": 1_000_000,
            "wall_ns": 11_000_000, "clock_ok": True, "quantum_ns": 16_000_000,
            "crops": [{"slot": "r0", "code": "C5", "clean": True}],
            "windows": [{"attempt": "t1s2", "slot": "r0",
                         "start_ns": 1_000_000, "end_ns": 3_000_000}],
        }
        return events, trace_bytes, row

    def _event_order(self, all_page_events):
        if not self.overlap:
            return [e for events in all_page_events for e in events]
        # Prefix is page one only; pages two and three interleave while each
        # keeps its own nondecreasing event order and the global log stays
        # monotonic.  Their request windows overlap on purpose.
        p1, p2, p3 = all_page_events
        return p1 + sorted(p2 + p3, key=lambda e: e["mono_ns"])

    def _build(self):
        for i, uid in enumerate(self.pages):
            events, trace_bytes, row = self._page_events(
                uid, self.bases[i], ms=10.0,
                recovery=0.0 if not (self.missing and i == 0) else 1.0)
            self.page_events.append(events)
            self.traces.append(trace_bytes)
            self.group_rows.append(row)
        ordered = self._event_order(self.page_events)
        event_bytes = b"".join((json.dumps(e, ensure_ascii=False, sort_keys=True,
                                          separators=(",", ":")) + "\n").encode()
                               for e in ordered)
        (self.full2 / "events.jsonl").write_bytes(event_bytes)
        pages_bytes = b"".join((json.dumps({"uid": u, "ms": 10.0, "recovery_ms": 0.0},
                                          sort_keys=True) + "\n").encode()
                               for u in self.pages)
        (self.full2 / "pages.jsonl").write_bytes(pages_bytes)
        index = {u: sha256(t).hexdigest() for u, t in zip(self.pages, self.traces)}
        (self.full2 / "index.json").write_text(
            json.dumps(index, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
        prefix_events = self.page_events[0]
        prefix = b"".join((json.dumps(e, ensure_ascii=False, sort_keys=True,
                                      separators=(",", ":")) + "\n").encode()
                          for e in prefix_events)
        run = {
            "run_id": RUN_ID, "status": "recorded", "stage": "full2",
            "pages": len(self.pages), "failures": 0,
            "events": {"count": len(ordered), "bytes": len(event_bytes)},
            "protocol": {"concurrency": 1, "batch": 1, "order": "plan.order"},
            "config_description": {"pipeline": {"vl_rec_max_concurrency": 1}},
            "command": ["llama-server.exe", "--parallel", "1", "--device", "ROCm0"],
            "continuations": [{
                "run_id": RUN_ID, "pages_reused": 1,
                "pages_this_continuation": len(self.pages) - 1,
                "initial_events_bytes": len(prefix),
                "initial_events_sha256": sha256(prefix).hexdigest(),
                "events_after": {"count": len(ordered), "bytes": len(event_bytes)},
            }],
        }
        (self.full2 / "run.json").write_text(
            json.dumps(run, sort_keys=True, indent=2) + "\n",
            encoding="utf-8", newline="\n")
        rows = b"".join((json.dumps(r, ensure_ascii=False, sort_keys=True,
                                    separators=(",", ":")) + "\n").encode()
                        for r in self.group_rows)
        (self.private / "Z.jsonl").write_bytes(rows)
        for g in ("Adapt", "H", "L", "X"):
            (self.private / (g + ".jsonl")).write_bytes(b"")
        manifest = {
            "schema": "hd.r008.evidence.v1", "run_id": RUN_ID,
            "raw": {"run_id": RUN_ID, **{
                name: {"sha256": sha256((self.full2 / name).read_bytes()).hexdigest(),
                       "bytes": (self.full2 / name).stat().st_size}
                for name in ("events.jsonl", "pages.jsonl", "run.json", "index.json")
            }},
        }
        (self.private / "evidence_manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
            encoding="utf-8", newline="\n")
        manifest_read = json.loads((self.private / "evidence_manifest.json").read_text("utf-8"))
        evidence_sha = sha256(json.dumps(
            manifest_read, ensure_ascii=False, sort_keys=False,
            separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()
        (self.private / "discovery.json").write_bytes(b'{"stage":"DISC"}\n')
        (self.private / "confirmation.json").write_bytes(b'{"stage":"CONFIRM"}\n')
        inputs = {
            "schema": "r008.1",
            "files": {g: sha256((self.private / (g + ".jsonl")).read_bytes()).hexdigest()
                      for g in ("Z", "Adapt", "H", "L", "X")},
            "adapter_sha": ADAPTER_SHA, "evidence_sha": evidence_sha,
            "checks": {"reconciled": True, "screen_verified": True,
                       "controls_passed": True},
        }
        (self.private / "inputs.json").write_text(
            json.dumps(inputs, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
            encoding="utf-8", newline="\n")
        self.pins = {
            "inputs_sha": sha256((self.private / "inputs.json").read_bytes()).hexdigest(),
            "discovery_sha": sha256((self.private / "discovery.json").read_bytes()).hexdigest(),
            "confirmation_sha": sha256((self.private / "confirmation.json").read_bytes()).hexdigest(),
            "evidence_sha": evidence_sha, "adapter_sha": ADAPTER_SHA,
            "run_id": RUN_ID, "kernel": self.kernel, "expected_pages": len(self.pages),
            "expected_groups": None, "expected_crops": len(self.pages),
        }


class ClockAuditTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_decimal_conversion_half_up_and_rejects_bad_values(self):
        e_ns, exact, residual, ms, recovery = C.page_e_ns(
            {"ms": 1.0000005, "recovery_ms": 0.0})
        self.assertEqual(e_ns, 1_000_001)
        self.assertEqual(exact, C.Decimal("1000000.5"))
        self.assertEqual(residual, C.Decimal("-0.5"))
        self.assertEqual(str(ms), "1.0000005")
        self.assertEqual(str(recovery), "0")
        for bad in ({"ms": -1, "recovery_ms": 0}, {"ms": True, "recovery_ms": 0},
                    {"ms": 0, "recovery_ms": 0}, {"ms": float("nan"), "recovery_ms": 0}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                C.page_e_ns(bad)

    def test_synthetic_build_binds_boundary_and_concurrency_evidence(self):
        f = Fixture(self.root)
        audit = C.build_clock_evidence(f.support, f.private, f.full2, f.out, f.pins)
        self.assertEqual(audit["pages"], 3)
        self.assertEqual(audit["windows"], 3)
        self.assertTrue(audit["outputs_verified"])
        self.assertEqual(audit["required_failures"], [])
        rows = [json.loads(x) for x in (f.out / "clock_proof.jsonl").read_text("utf-8").splitlines()]
        self.assertTrue(all(set(r) == C.FIELDS for r in rows))
        self.assertTrue(all(r["concurrency"] == "checked" for r in rows))
        self.assertEqual(len({r["bound_sha"] for r in rows}), 3)
        self.assertEqual(len({r["concurrency_sha"] for r in rows}), 1)
        self.assertEqual(len(rows[0]["concurrency_sha"]), 64)
        self.assertEqual(sha256((f.out / "clock_concurrency_evidence.json").read_bytes()).hexdigest(),
                         rows[0]["concurrency_sha"])
        self.assertEqual(audit["boundary"]["start_events"], 3)
        self.assertEqual(audit["boundary"]["terminal_events"], 3)
        self.assertEqual(audit["e"]["sum_ns"], 30_000_000)

    def test_missing_recovery_attempts_stay_unknown_not_credited(self):
        f = Fixture(self.root, missing=True)
        audit = C.build_clock_evidence(f.support, f.private, f.full2, f.out, f.pins)
        rows = [json.loads(x) for x in (f.out / "clock_proof.jsonl").read_text("utf-8").splitlines()]
        unknown = [r for r in rows if r["concurrency"] == "unknown"]
        self.assertEqual(len(unknown), 1)
        self.assertIsNone(unknown[0]["concurrency_sha"])
        self.assertEqual(unknown[0]["page"], f.pages[0])
        self.assertEqual(audit["concurrency"]["unknown_pages"][0]["missing_attempts"], 1)
        self.assertTrue(all(r["concurrency"] == "checked" for r in rows if r is not unknown[0]))

    def test_known_overlap_marks_both_pages(self):
        f = Fixture(self.root, overlap=True)
        audit = C.build_clock_evidence(f.support, f.private, f.full2, f.out, f.pins)
        rows = {r["page"]: r for r in
                (json.loads(x) for x in (f.out / "clock_proof.jsonl").read_text("utf-8").splitlines())}
        self.assertEqual(rows[f.pages[0]]["concurrency"], "checked")
        for uid in f.pages[1:]:
            self.assertEqual(rows[uid]["concurrency"], "overlap")
            self.assertIsNotNone(rows[uid]["concurrency_sha"])
        self.assertEqual(audit["concurrency"]["overlap_pairs"], 1)
        self.assertEqual(audit["concurrency"]["pages_with_overlap"], 2)

    def test_sealed_window_mismatch_stops_generation(self):
        f = Fixture(self.root)
        rows = (f.private / "Z.jsonl").read_text("utf-8").splitlines()
        first = json.loads(rows[0])
        first["windows"][0]["end_ns"] += 1
        rows[0] = json.dumps(first, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        (f.private / "Z.jsonl").write_text("\n".join(rows) + "\n", encoding="utf-8", newline="\n")
        inputs = json.loads((f.private / "inputs.json").read_text("utf-8"))
        inputs["files"]["Z"] = sha256((f.private / "Z.jsonl").read_bytes()).hexdigest()
        (f.private / "inputs.json").write_text(
            json.dumps(inputs, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
            encoding="utf-8", newline="\n")
        f.pins["inputs_sha"] = sha256((f.private / "inputs.json").read_bytes()).hexdigest()
        with self.assertRaisesRegex(ValueError, "sealed windows differ"):
            C.build_clock_evidence(f.support, f.private, f.full2, f.out, f.pins)

    def test_production_pins_are_fixed_hex(self):
        for value in (C.DIGESTS["inputs"], C.DIGESTS["discovery"],
                      C.DIGESTS["confirmation"], C.ADAPTER_SHA):
            self.assertRegex(value, r"^[0-9a-f]{64}$")
        self.assertEqual(set(C.KERNEL), {"assess", "opportunity", "resample", "screen"})
        self.assertEqual(C.REAL_PINS["expected_pages"], 1651)
        self.assertEqual(C.REAL_PINS["expected_crops"], 30577)


if __name__ == "__main__":
    unittest.main()
