"""R004 capture driver · the refusals that must happen before any GPU or model import."""
import os
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.r004 import capture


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

    def test_missing_ledger_refused_before_any_device_or_model(self):
        env = {k: v for k, v in os.environ.items() if k != "HD_LEDGER"}
        with patch.dict(os.environ, env, clear=True), patch.object(capture, "ROOT", Path.cwd().resolve()):
            with self.assertRaises(SystemExit) as cm:
                capture.main(self.args(ledger=None))
        self.assertIn("Refused", str(cm.exception))
        self.assertIn("HD_LEDGER", str(cm.exception))

    def test_wrong_directory_refused(self):
        with patch.object(capture, "ROOT", Path("Z:/nowhere")):
            with self.assertRaises(SystemExit) as cm:
                capture.main(self.args(ledger="x.sqlite3"))
        self.assertIn("repository root", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
