"""R004 capture driver · the refusals that must happen before any GPU or model import.

Since the third review the committed seal is checked first (R004 is sealed; see
tests/test_r004_seal.py). The ledger / directory refusals here are exercised with a temporary
'open' seal so that each gate is tested on its own."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.r004 import capture, seal

OPEN_SEAL = None


def open_seal_file(tmp):
    """A temporary seal with capture = open (consumed 0 of 12): lifts only the first gate."""
    good = json.loads(seal.SEAL_FILE.read_text(encoding="utf8"))
    f = Path(tmp) / "seal-open.json"
    f.write_text(json.dumps(dict(good, capture="open", consumed_dev_attempts=0, remaining=12, reason=None, evidence={})), encoding="utf8")
    return f


class CaptureRefusalTests(unittest.TestCase):
    def args(self, **over):
        base = dict(rocm_repo=Path("x"), server=Path("s.exe"), assets=Path("a"), images=Path("i"), out=Path("o"),
                    slots=Path("config/r004/slots.json"), ledger=None, luid="L", hip_device="ROCm0", driver="d", bench_id="b", port=8118,
                    i_confirm_no_warmup=True)
        base.update(over)
        return type("A", (), base)()

    def test_acknowledgement_flag_is_required(self):
        import argparse
        ap = argparse.ArgumentParser()
        capture.add_arguments(ap)
        with self.assertRaises(SystemExit):
            ap.parse_args(["--rocm-repo", "x", "--server", "s", "--assets", "a", "--images", "i", "--out", "o",
                           "--luid", "L", "--hip-device", "R", "--driver", "d", "--bench-id", "b"])
        a = ap.parse_args(["--rocm-repo", "x", "--server", "s", "--assets", "a", "--images", "i", "--out", "o",
                           "--luid", "L", "--hip-device", "R", "--driver", "d", "--bench-id", "b", "--i-confirm-no-warmup"])
        self.assertTrue(a.i_confirm_no_warmup)

    def test_committed_seal_refuses_first(self):
        with self.assertRaises(SystemExit) as cm:
            capture.main(self.args(ledger="x.sqlite3"))
        self.assertIn("capture_sealed", str(cm.exception))

    def test_missing_ledger_refused_before_any_device_or_model(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = {k: v for k, v in os.environ.items() if k != "HD_LEDGER"}
        with patch.dict(os.environ, env, clear=True), patch.object(capture, "ROOT", Path.cwd().resolve()), \
                patch.object(seal, "SEAL_FILE", open_seal_file(tmp.name)):
            with self.assertRaises(SystemExit) as cm:
                capture.main(self.args(ledger=None))
        self.assertIn("Refused", str(cm.exception))
        self.assertIn("HD_LEDGER", str(cm.exception))

    def test_missing_ledger_file_refused_with_a_stable_code(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        with patch.object(capture, "ROOT", Path.cwd().resolve()), patch.object(seal, "SEAL_FILE", open_seal_file(tmp.name)):
            with self.assertRaises(SystemExit) as cm:
                capture.main(self.args(ledger=str(Path(tmp.name) / "lost.sqlite3")))
        self.assertIn("Refused: ledger_missing", str(cm.exception))

    def test_wrong_directory_refused(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        with patch.object(capture, "ROOT", Path("Z:/nowhere")), patch.object(seal, "SEAL_FILE", open_seal_file(tmp.name)):
            with self.assertRaises(SystemExit) as cm:
                capture.main(self.args(ledger="x.sqlite3"))
        self.assertIn("repository root", str(cm.exception))


if __name__ == "__main__":
    unittest.main()


class CliSummarizeParserTests(unittest.TestCase):
    """The CLI dispatcher must declare every argument summarize.py accepts (round 3 lost a pipeline
    step to an undeclared --submission)."""

    def test_summarize_dispatch_accepts_the_round3_arguments(self):
        from scripts.r004 import __main__ as CLI
        from unittest.mock import MagicMock
        fake = MagicMock(name="cmd_summarize")
        with patch.object(CLI, "cmd_summarize", fake):
            rc = CLI.main(["summarize", "--sim", "s", "--runs", "r", "--out", "o", "--base", "b", "--measured", "m", "--status", "PARTIAL",
                           "--p1-freeze", "p", "--candidate-lock", "c", "--submission", "3", "--ledger-sha-before", "x",
                           "--reserve-audit", "a.json", "--reviewer-decision", "REVISE", "--supersedes", "h"])
        self.assertEqual(rc, fake.return_value)
        a = fake.call_args[0][0]
        self.assertEqual((a.submission, a.ledger_sha_before, a.reviewer_decision, a.supersedes), (3, "x", "REVISE", "h"))
        self.assertEqual(a.reserve_audit, Path("a.json"))
