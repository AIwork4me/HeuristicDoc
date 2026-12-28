"""Offline tests only. No copyrighted pages, GPU, network or Docker needed."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from scripts import omni_eval as omni


class TestOmniEval(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.pred = self.root / "model output"
        self.pred.mkdir()
        self.gt = self.root / "gt.json"
        self.out = self.root / "eval"
        self.image = omni.IMAGE + "@sha256:" + "a" * 64
        self.gt.write_bytes(self.ground_truth(["images/a.v2.jpg", "图.png"]))
        for name in ("a.v2.md", "图.md"):
            (self.pred / name).write_text("example", encoding="utf-8")
        self.enterContext(patch.multiple(omni, PAGE_COUNT=2, GT_SHA256=omni.sha(self.gt.read_bytes())))

    @staticmethod
    def ground_truth(images):
        return json.dumps([{"page_info": {"image_path": img}} for img in images]).encode()

    def test_exact_names_and_count(self):
        self.assertEqual(omni.expected_names(self.gt.read_bytes()), {"a.v2.md", "图.md"})
        for names in (["a.jpg"], ["x/a.jpg", "y/A.png"], ["a.jpg", "a.png"]):
            with self.subTest(names=names), self.assertRaises(ValueError):
                omni.expected_names(self.ground_truth(names))

    def test_wrong_gt_hash(self):
        self.gt.write_bytes(self.gt.read_bytes() + b" ")
        with self.assertRaisesRegex(ValueError, "pinned"):
            omni.manifest(self.gt, self.pred)

    def test_bad_predictions(self):
        stray = self.pred / "old.md"
        stray.write_bytes(b"stale")
        with self.assertRaisesRegex(ValueError, "extra 1"):
            omni.manifest(self.gt, self.pred)
        stray.unlink()
        p = self.pred / "a.v2.md"
        p.unlink()
        with self.assertRaisesRegex(ValueError, "missing 1"):
            omni.manifest(self.gt, self.pred)
        for value in (b"", b" \r\n", b"\xff", b"\0x"):
            p.write_bytes(value)
            with self.subTest(value=value), self.assertRaises(ValueError):
                omni.manifest(self.gt, self.pred)

    def test_no_reuse_and_stale_hash(self):
        with patch.object(omni, "execute") as mock:
            rec = omni.evaluate(self.gt, self.pred, self.out)
            mock.assert_not_called()
        self.assertEqual(rec["status"], "prepared")
        self.assertEqual(rec["predictions_sha256"], omni.sha((self.out / "predictions.json").read_bytes()))
        for path in (self.out, self.pred / "output"):
            with self.assertRaises(ValueError):
                omni.evaluate(self.gt, self.pred, path)
        (self.pred / "图.md").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "reviewed"):
            omni.evaluate(self.gt, self.pred, self.root / "next",
                          expect_predictions=rec["predictions_sha256"])

    def test_cannot_run_unpinned(self):
        for image in (None, omni.IMAGE + ":latest", "other@sha256:" + "0" * 64):
            with self.subTest(image=image), self.assertRaisesRegex(ValueError, "digest"):
                omni.evaluate(self.gt, self.pred, self.out, image, run=True)

    def test_runtime_check_failure_stops_execution(self):
        with patch.object(omni, "execute", side_effect=subprocess.CalledProcessError(1, "verify")) as mock:
            with self.assertRaises(subprocess.CalledProcessError):
                omni.evaluate(self.gt, self.pred, self.out, self.image, run=True)
            self.assertEqual(mock.call_count, 1)
        self.assertEqual(json.loads((self.out / "receipt.json").read_bytes())["status"], "failed")

    def test_pinned_run_arguments_and_raw_receipt(self):
        def stub(cmd, log):
            if log.name == "evaluation.log":
                (self.out / "result" / "raw.json").write_bytes(b"{}")
        with patch.object(omni, "execute", side_effect=stub) as mock:
            rec = omni.evaluate(self.gt, self.pred, self.out, self.image, run=True)
        verify, score = [call.args[0] for call in mock.call_args_list]
        self.assertIn("verify_repro_runtime.sh", verify[-1])
        self.assertIn(self.image, verify)
        self.assertNotIn("--mount", verify)
        self.assertIn(self.image, score)
        self.assertIn("pdf_validation.py", score[-1])
        self.assertEqual(sum(x.endswith(",readonly") for x in score), 3)
        self.assertEqual(rec["status"], "completed_needs_review")
        self.assertEqual(rec["artifacts_sha256"]["result/raw.json"], omni.sha(b"{}"))
        self.assertIn("Edit_dist, CDM", omni.CONFIG)
        self.assertNotIn("filter:", omni.CONFIG)

    def test_missing_outputs_rejected(self):
        with patch.object(omni, "execute"):
            with self.assertRaisesRegex(ValueError, "no JSON"):
                omni.evaluate(self.gt, self.pred, self.out, self.image, run=True)

    def test_modified_during_run_rejected(self):
        def change(cmd, log):
            (self.pred / "图.md").write_bytes(b"different")
        with patch.object(omni, "execute", side_effect=change):
            with self.assertRaisesRegex(ValueError, "during evaluation"):
                omni.evaluate(self.gt, self.pred, self.out, self.image, run=True)


if __name__ == "__main__":
    unittest.main()
