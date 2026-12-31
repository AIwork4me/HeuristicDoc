"""Run from HeuristicDoc with python -B task/R006/support/test_official_full.py.
Only synthetic inputs. Both the Docker context probe and container execution are mocked.
"""
from contextlib import redirect_stderr
from io import StringIO
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import official_full as full

omni = full.omni


class OfficialFull(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.gt, self.pred, self.gate, self.run_dir, self.metrics, self.out = (
            self.root / name for name in ("gt", "md", "pass", "run", "map", "card"))
        self.scored = self.run_dir / "scored"
        self.pred.mkdir()
        self.gt.write_bytes(omni.encode([{"page_info": {"image_path": "private.png"}}]))
        self.page = self.pred / "private.md"
        self.page.write_bytes(b"secret text")
        self.enterContext(patch.object(omni, "GT_SHA256", omni.sha(self.gt.read_bytes())))
        self.enterContext(patch.object(omni, "PAGE_COUNT", 1))
        self.enterContext(patch.dict(os.environ, {"DOCKER_CONTEXT": "fake", "DOCKER_HOST": ""}))
        self.endpoint = "npipe:////./pipe/dockerDesktopLinuxEngine"
        self.spec = dict(status="PASS", image=omni.IMAGE + "@sha256:" + "0" * 64,
                         wrapper_sha256=omni.sha(Path(omni.__file__).read_bytes()),
                         config_sha256=omni.sha(omni.CONFIG.encode()), docker_endpoint=self.endpoint)
        a = dict(text_edit=0, order_edit=0, teds=100, teds_s=100, cdm=100, overall=100)
        b = dict(text_edit=0.4, order_edit=0.5, teds=50, teds_s=60, cdm=40, overall=50)
        self.spec.update(scope="synthetic_only", smoke_only=True, metrics=dict(A1=a, A2=a, B=b),
                         s0_sha256="a"*64, review_sha256="b"*64,
                         doctor_sha256=omni.sha(Path(full.doctor.__file__).read_bytes()))
        self.gate.write_bytes(omni.encode(self.spec))
        self.probe = self.enterContext(patch.object(subprocess, "run"))
        self.probe.return_value.stdout = self.endpoint + "\n"
        self.execute = self.enterContext(patch.object(omni, "execute", side_effect=self.container))
        self.values = dict(text_edit=0.04, order_edit=0.15, teds=0.94, teds_s=0.97, cdm=0.95,
                           overall=95)

    def container(self, cmd, log):
        self.assertEqual(os.environ["DOCKER_HOST"], self.endpoint)
        self.assertIn("--pull=never", cmd)
        self.assertIn(self.spec["image"], cmd)
        self.assertEqual(cmd[cmd.index("--network") + 1], "none")
        log.write_bytes(b"mock")
        if log.name == "evaluation.log":
            (log.parent / "result/all.json").write_bytes(omni.encode(self.values))

    def capture(self, arm="P0R"):
        return full.run(self.gate, self.gt, self.pred, self.run_dir, arm)

    def mapping(self):
        src = {k: dict(file="result/all.json", pointer="/" + k,
                       unit="distance" if k.endswith("_edit") else
                            "percent" if k == "overall" else "fraction")
               for k in self.values}
        return dict(receipt_sha256=omni.sha((self.scored / "receipt.json").read_bytes()),
                    reviewed_by="synthetic test", checks=dict(all_pages=True, real_cdm=True,
                    aggregate_fields=True, logs_clean=True), sources=src)

    def review(self, mapping, arm="P0R"):
        self.metrics.write_bytes(omni.encode(mapping))
        return full.verify(self.gate, self.run_dir, self.metrics, self.out, arm)

    def test_all_six_with_reported_overall(self):
        self.gate.write_bytes(omni.encode(self.spec))
        run = self.capture("Vstar")
        self.assertEqual(run["status"], "completed_needs_review")
        self.assertEqual(self.execute.call_count, 2)
        self.assertEqual(os.environ["DOCKER_CONTEXT"], "fake")
        self.assertEqual(os.environ["DOCKER_HOST"], "")
        summary = self.review(self.mapping(), "Vstar")
        self.assertEqual(summary["overall_source"], "reported")
        self.assertEqual(summary["six_metrics"]["teds"], 94)
        self.assertEqual(summary["scorecard"]["status"], "requires_review")
        with self.assertRaises(FileExistsError):
            self.review(self.mapping(), "Vstar")
        with self.assertRaises(FileExistsError):
            self.capture("Vstar")
        self.assertEqual(self.execute.call_count, 2)

    def test_no_reported_overall(self):
        self.capture("V0")
        spec = self.mapping()
        del spec["sources"]["overall"]
        r = self.review(spec, "V0")
        self.assertEqual(r["six_metrics"]["overall"], 95)
        self.assertEqual(r["overall_source"], "derived")
        self.assertEqual(r["scorecard"]["unknown_metrics"], ["overall"])
        self.assertFalse(r["scorecard"]["author_numerically_eligible"])

    def test_gate_failures(self):
        for i, bad in enumerate(({"status": "FAIL"}, {"config_sha256": "bad"},
                                 {"wrapper_sha256": "bad"}, {"image": omni.IMAGE + ":latest"})):
            self.gate.write_bytes(omni.encode(self.spec | bad))
            self.run_dir = self.root / str(i)
            with self.assertRaises(ValueError):
                self.capture()
            self.assertEqual(full.load(self.run_dir / "status.json")[0]["stage"], "gate")
        self.probe.assert_not_called()
        self.execute.assert_not_called()

    def test_unsigned_or_invalid_control(self):
        self.spec["metrics"]["B"] = self.spec["metrics"]["A1"]
        self.gate.write_bytes(omni.encode(self.spec))
        with self.assertRaises(ValueError):
            self.capture()
        self.probe.assert_not_called()
        self.execute.assert_not_called()

    def test_endpoint_mismatch_remote_and_env(self):
        for i, endpoint in enumerate(("unix:///other", "tcp://example.invalid", self.endpoint)):
            self.run_dir = self.root / str(i)
            self.probe.return_value.stdout = endpoint
            if i == 2:
                os.environ["DOCKER_HOST"] = endpoint
            with self.assertRaises(ValueError):
                self.capture()
        self.execute.assert_not_called()

    def test_missing_and_blank_are_private(self):
        for i in (0, 1):
            if i == 0:
                self.page.unlink()
            else:
                self.page.write_bytes(b"  ")
            out = self.root / str(i)
            stream = StringIO()
            with redirect_stderr(stream):
                code = full.main(["run", "--arm", "P0R", "--gt", str(self.gt), "--pred",
                                  str(self.pred), "--gate", str(self.gate), "--out", str(out)])
            self.assertEqual(code, 1)
            self.assertNotIn("private", stream.getvalue() + (out / "status.json").read_text())
            self.assertEqual(full.load(out / "status.json")[0]["stage"], "preflight")
        self.probe.assert_not_called()
        self.execute.assert_not_called()

    def test_changed_after_preflight(self):
        def change(*args, **kwargs):
            self.page.write_bytes(b"changed")
            return subprocess.CompletedProcess([], 0, stdout=self.endpoint)
        self.probe.side_effect = change
        with self.assertRaisesRegex(ValueError, "Predictions changed"):
            self.capture()
        self.execute.assert_not_called()
        self.assertTrue((self.run_dir / "preflight/receipt.json").is_file())

    def test_failed_runtime_keeps_receipt(self):
        self.execute.side_effect = subprocess.CalledProcessError(1, "fake")
        with self.assertRaises(subprocess.CalledProcessError):
            self.capture()
        self.assertEqual(full.load(self.scored / "receipt.json")[0]["status"], "failed")
        self.assertEqual(full.load(self.run_dir / "status.json")[0]["stage"], "scoring")
        self.assertEqual(os.environ["DOCKER_CONTEXT"], "fake")

    def test_wrong_arm_incomplete_map_or_unreviewed(self):
        self.capture()
        with self.assertRaises(ValueError):
            self.review(self.mapping(), "V0")
        for key in full.SIX - {"overall"}:
            spec = self.mapping()
            del spec["sources"][key]
            with self.assertRaises(ValueError):
                self.review(spec)
        spec = self.mapping()
        spec["checks"]["real_cdm"] = False
        with self.assertRaises(ValueError):
            self.review(spec)
        with self.assertRaises(ValueError):
            self.review(self.mapping() | {"receipt_sha256": "a" * 64})
        self.assertFalse(self.out.exists())

    def test_drift(self):
        self.capture()
        spec = self.mapping()
        for path in (self.scored / "result/all.json", self.scored / "evaluation.log",
                     self.scored / "config.yaml", self.run_dir / "preflight/predictions.json",
                     self.gate, self.scored / "receipt.json"):
            frozen = path.read_bytes()
            path.write_bytes(frozen + b" ")
            with self.assertRaises(ValueError):
                self.review(spec)
            path.write_bytes(frozen)
        self.assertFalse(self.out.exists())

    def test_inconsistent_overall(self):
        self.values["overall"] = 99
        self.capture()
        with self.assertRaisesRegex(ValueError, "Overall crosscheck"):
            self.review(self.mapping())


if __name__ == "__main__":
    unittest.main()
