"""Synthetic fixtures only. These are not GPU measurements."""
from dataclasses import asdict
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from PIL import Image
from heuristicdoc.dev import digest, export_crops, save
from heuristicdoc.engine import POLICIES, Span
from heuristicdoc.replay import replay
from scripts.rec_dml import CPU, audit_profile


class ReplayTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.dev = self.root / "dev"
        self.rec = self.root / "rec.json"
        self.out = self.root / "out"
        for d in ("images", "cases", "crops"):
            (self.dev / d).mkdir(parents=True)
        page = Image.new("RGB", (100, 100), "white")
        page.putpixel((30, 20), (0, 0, 0))
        self.image = self.dev / "images" / "p.png"
        page.save(self.image)
        words = [Span(20, 10, 30, 20, "wrong", .2), Span(20, 60, 30, 20, "tail", .9)]
        self.crops = export_crops(page, words, self.dev / "crops", "p")
        target = "private\ntail"
        row = dict(id="p", input_sha256=digest(self.image.read_bytes()),
                   target_sha256=digest(target.encode()))
        save(self.dev / "summary.json", dict(scope="synthetic_development_only",
                                              pages=[row], all={"n": 1}))
        self.case = self.dev / "cases" / "p.json"
        save(self.case, dict(**row, words=[asdict(s) for s in words],
                            crops=self.crops, target=target))
        self.lines = [dict(id=c["id"], sha256=c["sha256"], text=t, confidence=.9)
                      for c, t in zip(self.crops, ("private", "tail"))][::-1]
        trace = self.root / "cpu.json"
        events = [{"cat": "Node", "name": "Conv_kernel_time",
                   "args": {"provider": CPU, "op_name": "Conv"}}]
        save(trace, events)
        cpu = dict(lines=self.lines, target=CPU, audit=audit_profile(events, CPU),
                   trace=trace.name, trace_sha256=digest(trace.read_bytes()))
        self.report = dict(scope="line_recognition_only", crop_count=2, exit_code=0,
                           providers={"cpu": cpu}, model_sha256="f"*64, charset_sha256="0"*64)

    def run_once(self):
        save(self.rec, self.report)
        return replay(self.dev, self.rec, self.out)

    def test_all_policies_join_by_id_and_privacy(self):
        self.report["providers"]["dml"] = {"lines": [dict(r, text="") for r in self.lines]}
        s = self.run_once()
        self.assertEqual(s["profile_status"], {"cpu": "target_only", "dml": "unverified"})
        self.assertEqual(set(s["mean_loss"]["cpu"]), set(POLICIES))
        for policy in POLICIES:
            self.assertEqual(s["mean_loss"]["cpu"][policy], 0)
            self.assertEqual(s["vs_tesseract_grouped"]["cpu"][policy]["better"], 1)
            self.assertEqual(s["vs_tesseract_grouped"]["dml"][policy]["worse"], 1)
        for sensitive in ("private", "wrong", "tail"):
            self.assertNotIn(sensitive, (self.out / "summary.json").read_text(encoding="utf8"))
        with self.assertRaises(FileExistsError):
            self.run_once()

    def test_incomplete_duplicate_bad_hash(self):
        a, b = self.lines
        for lines in [[a], [a, a], [a, b, b], [a, dict(b, sha256="a" * 64)],
                      [a, dict(b, id="another")], [a, dict(b, confidence=float("inf"))]]:
            self.report["providers"]["cpu"]["lines"] = lines
            with self.assertRaises(ValueError):
                self.run_once()
        self.assertFalse(self.out.exists())

    def test_modified_image(self):
        self.image.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "Image hash"):
            self.run_once()

    def test_forged_crop_consistent_hash(self):
        crop = self.dev / "crops" / "p_000_000.png"
        Image.new("RGB", (44, 30), "white").save(crop)
        updated = digest(crop.read_bytes())
        self.lines[1]["sha256"] = updated
        case = json.loads(self.case.read_bytes())
        case["crops"][0]["sha256"] = updated
        save(self.case, case)
        with self.assertRaisesRegex(ValueError, "Crop pixels"):
            self.run_once()

    def test_invalid_trace_and_failed_provider(self):
        self.report["providers"]["dml"] = {"error": "private data"}
        (self.root / "cpu.json").unlink()
        s = self.run_once()
        self.assertEqual(s["profile_status"], {"cpu": "unverified", "dml": "failed"})
        self.assertNotIn("private", json.dumps(s))

    def test_reject_external_scope(self):
        summary = self.dev / "summary.json"
        save(summary, {"scope": "official"})
        with self.assertRaisesRegex(ValueError, "synthetic dev"):
            self.run_once()


if __name__ == "__main__":
    unittest.main()
