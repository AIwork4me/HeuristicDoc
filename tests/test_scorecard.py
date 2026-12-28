"""Synthetic receipts exercise the gate. No actual benchmark is computed here."""
import json
from pathlib import Path
import tempfile
import unittest

from scripts import omni_eval as omni
from scripts import scorecard as sc


class ScorecardTests(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(tmp)
        self.mapping = self.root / "map.json"
        self.artifact = self.root / "result" / "stats.json"
        self.artifact.parent.mkdir()
        for log in ("verify.log", "evaluation.log"):
            (self.root / log).write_text("mock")
        data = omni.encode({f"{n}.md": "f" * 64 for n in range(omni.PAGE_COUNT)})
        (self.root / "predictions.json").write_bytes(data)
        (self.root / "config.yaml").write_bytes(omni.CONFIG.encode())
        self.receipt = {"protocol": "OmniDocBench/v1.6_full", "dataset_revision": omni.DATA_REVISION,
                        "gt_sha256": omni.GT_SHA256, "pages": omni.PAGE_COUNT,
                        "predictions_sha256": omni.sha(data), "config_sha256": omni.sha(omni.CONFIG.encode()),
                        "wrapper_sha256": omni.sha(Path(omni.__file__).read_bytes()),
                        "image": omni.IMAGE + "@sha256:" + "b" * 64,
                        "status": "completed_needs_review"}
        self.spec = {"reviewed_by": "synthetic",
                     "checks": dict.fromkeys(("all_pages", "real_cdm", "aggregate_fields", "logs_clean"), True),
                     "sources": {k: {"file": "result/stats.json", "pointer": "/all/" + k,
                                     "unit": "distance" if k.endswith("_edit") else "percent"}
                                 for k in sc.BOARD}}
        self.save(sc.BOARD)

    def save(self, values):
        data = omni.encode({"all": values})
        self.artifact.write_bytes(data)
        self.receipt["artifacts_sha256"] = {"result/stats.json": omni.sha(data)}
        receipt = omni.encode(self.receipt)
        (self.root / "receipt.json").write_bytes(receipt)
        self.spec["receipt_sha256"] = omni.sha(receipt)

    def score(self):
        self.mapping.write_text(json.dumps(self.spec))
        return sc.score(self.root, self.mapping)

    def test_full_paper_profile_with_derived_overall(self):
        metrics={k:v[0] for k,v in sc.PROFILE.items()}
        del metrics["overall"]
        self.save(metrics)
        del self.spec["sources"]["overall"]
        out=self.score()
        self.assertEqual(out["overall_source"],"derived")
        self.assertTrue(out["complete_profile_at_display_precision"])
        self.assertFalse(out["author_numerically_eligible"])

    def test_board_not_author(self):
        out = self.score()
        self.assertEqual(out["status"], "requires_review")
        self.assertTrue(out["board_numerically_eligible"])
        self.assertFalse(out["author_numerically_eligible"])

    def test_units_and_separate_profiles(self):
        self.save(dict(sc.BOARD, cdm=0.99, overall=97.68, order_edit=0.113))
        self.spec["sources"]["cdm"]["unit"] = "fraction"
        out = self.score()
        self.assertEqual(out["values"]["cdm"], 99)
        self.assertTrue(out["author_numerically_eligible"])
        self.assertFalse(out["board_numerically_eligible"])

    def test_missing_fields_are_unknown(self):
        del self.spec["sources"]["overall"]
        out = self.score()
        self.assertEqual(out["unknown_metrics"], ["overall"])
        self.assertFalse(out["board_numerically_eligible"])
        self.assertIsNone(out["author_thresholds_met"]["overall"])

    def test_coverage_and_provenance(self):
        self.spec["checks"]["real_cdm"] = False
        with self.assertRaises(ValueError):
            self.score()
        self.spec["checks"]["real_cdm"] = True
        self.spec["sources"]["cdm"]["file"] = "../proxy.json"
        with self.assertRaises(ValueError):
            self.score()

    def test_tamper(self):
        for path in (self.artifact, self.root / "receipt.json", self.root / "config.yaml",
                     self.root / "predictions.json"):
            saved = path.read_bytes()
            path.write_bytes(saved + b" ")
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.score()
            path.write_bytes(saved)
        self.receipt["status"] = "prepared"
        self.save(sc.BOARD)
        with self.assertRaises(ValueError):
            self.score()

    def test_invalid_units_or_inconsistent_scores(self):
        for error in ({"cdm": float("nan")}, {"teds": True}, {"overall": 99}, {"text_edit": 2.3}):
            self.save(dict(sc.BOARD, **error))
            with self.subTest(error=error), self.assertRaises(ValueError):
                self.score()
        self.save(sc.BOARD)
        self.spec["sources"]["teds"]["pointer"] = "/all/cdm"
        with self.assertRaises(ValueError):
            self.score()


if __name__ == "__main__":
    unittest.main()
