"""R004 · the capture entry is permanently closed (third review).

Two independent layers, each tested with a temporary ledger and fake entry points (never the real
ledger, never a device, never a model):

* the committed seal (``config/r004/seal.json`` + ``scripts.r004.seal``): ``capture.main`` and the
  CLI dispatch refuse before device enumeration, asset verification, model loading, the server or
  inference — whatever state the ledger is in;
* the ledger itself (``scripts.r004.ledger``): a ledger that was never reconciled, a legacy copy
  without pinned roots, or a ledger that disagrees with the sealed runs on disk cannot reserve.

Every refusal test asserts the call counts of the fake device / asset / model / server / inference
entries are unchanged (zero where nothing ran before).
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from scripts.r004 import __main__ as CLI
from scripts.r004 import capture, ledger, seal
from tests.test_r004_ledger import CATS, make_slots

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable


class SealFileTests(unittest.TestCase):
    """The committed seal and the fail-closed validator."""

    def test_committed_seal_is_sealed_with_the_expected_evidence(self):
        spec = seal.load()
        self.assertEqual((spec["capture"], spec["consumed_dev_attempts"], spec["remaining"]), ("sealed", 12, 0))
        self.assertEqual(spec["evidence"]["run_id"], "b1r4-6c8f3b9800")
        self.assertEqual(spec["evidence"]["run_seal_sha256"], "9202aad3e641a1946a4e097f7f023bd6fe1f39704b0037df0652adde97b7902f")
        self.assertTrue(spec["ledger_independent"])
        with self.assertRaises(ledger.Refused) as cm:
            seal.assert_capture_open()
        self.assertEqual(cm.exception.kind, "capture_sealed")
        self.assertEqual(seal.digest(spec), seal.digest(seal.load()))          # stable digest

    def test_validator_is_fail_closed(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        d = Path(tmp.name)
        good = json.loads(seal.SEAL_FILE.read_text(encoding="utf8"))
        self.assertEqual(seal.validate(good)["capture"], "sealed")
        open_spec = dict(good, capture="open", consumed_dev_attempts=0, remaining=12, reason=None, evidence={})
        self.assertEqual(seal.validate(open_spec)["capture"], "open")
        cases = {
            "not json": b"{nope",
            "not an object": b"[1, 2]",
            "wrong schema": json.dumps(dict(good, schema="x")).encode(),
            "unknown state": json.dumps(dict(good, capture="maybe")).encode(),
            "counts do not add up": json.dumps(dict(good, remaining=1)).encode(),
            "consumed above limit": json.dumps(dict(good, consumed_dev_attempts=13, remaining=0)).encode(),
            "limit is not the locked 12": json.dumps(dict(good, limit_dev_attempts=13)).encode(),
            "bool as count": json.dumps(dict(good, consumed_dev_attempts=True, remaining=12)).encode(),
            "sealed without reason": json.dumps(dict(good, reason=" ")).encode(),
            "sealed without evidence": json.dumps(dict(good, evidence={})).encode(),
        }
        for name, raw in cases.items():
            f = d / "seal.json"
            f.write_bytes(raw)
            with self.assertRaises(ledger.Refused, msg=name) as cm:
                seal.load(f)
            self.assertEqual(cm.exception.kind, "seal_invalid", name)
            with patch.object(seal, "SEAL_FILE", f):
                with self.assertRaises(SystemExit) as cm2:
                    capture.main(CaptureSealedTests.args(ledger=str(d / "none.sqlite3")))
            self.assertIn("seal_invalid", str(cm2.exception), name)
        with self.assertRaises(ledger.Refused) as cm:
            seal.load(d / "missing.json")
        self.assertEqual(cm.exception.kind, "seal_missing")


class CaptureSealedTests(unittest.TestCase):
    """Direct function call and CLI dispatch against the committed (sealed) seal."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.slots, _ = make_slots(self.tmp)
        self.roots = [self.tmp / "runs"]
        self.roots[0].mkdir()
        self.led = self.tmp / "ledger" / "r004-budget.sqlite3"
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        # ---- fake entries: every one of these counts a call that must stay at zero
        mem = types_module = MagicMock(name="scripts.r002_memory")
        self.stack.enter_context(patch.dict(sys.modules, {"scripts.r002_memory": types_module}))
        paddle = MagicMock(name="paddleocr")
        self.stack.enter_context(patch.dict(sys.modules, {"paddleocr": paddle}))
        self.fakes = {
            "device_enumeration": mem.dxgi_adapters,
            "device_target": mem.target,
            "asset_verify": self.stack.enter_context(patch.object(capture.b0, "verify", MagicMock(name="b0.verify"))),
            "pipeline_options": self.stack.enter_context(patch.object(capture.b0, "pipeline_options", MagicMock(name="b0.pipeline_options"))),
            "server_args": self.stack.enter_context(patch.object(capture.b0, "server_args", MagicMock(name="b0.server_args"))),
            "server_start": self.stack.enter_context(patch.object(capture.b0, "server", MagicMock(name="b0.server"))),
            "vram_sampler": self.stack.enter_context(patch.object(capture.b0, "sampler", MagicMock(name="b0.sampler"))),
            "tree_commit": self.stack.enter_context(patch.object(capture.b0, "commit", MagicMock(name="b0.commit"))),
            "model_load": paddle.PaddleOCRVL,
            "inference": self.stack.enter_context(patch.object(capture, "attempt", MagicMock(name="attempt"))),
            "ledger_open": self.stack.enter_context(patch.object(ledger, "open_ledger", wraps=ledger.open_ledger)),
        }

    @staticmethod
    def args(**over):
        base = dict(rocm_repo=Path("x"), server=Path("llama-server.exe"), assets=Path("a"), images=Path("i"), out=Path("o"),
                    slots=ROOT / "config/r004/slots.json", ledger=None, luid="L", hip_device="ROCm0", driver="d", bench_id="b", port=8118,
                    i_confirm_no_warmup=True)
        base.update(over)
        return SimpleNamespace(**base)

    def counts(self):
        return {k: v.call_count for k, v in self.fakes.items()}

    def assert_no_device_model_or_server(self):
        c = self.counts()
        for k in ("device_enumeration", "device_target", "asset_verify", "pipeline_options", "server_args", "server_start",
                  "vram_sampler", "tree_commit", "model_load", "inference"):
            self.assertEqual(c[k], 0, f"{k} was reached")

    def fresh_ledger(self, name="fresh.sqlite3", roots=None, reconcile=True):
        led = self.tmp / "ledger" / name
        ledger.init(led, self.slots, roots or self.roots)
        if reconcile:
            ledger.reconcile(led, roots or self.roots)
        return led

    def sealed_run(self, keys, run_id="b1r4-test"):
        run = self.roots[0] / "b1-check"
        run.mkdir(parents=True, exist_ok=True)
        rows = [{"page": k.replace("/", "_") + ".png", "trial": 1, "image_sha256": ledger.sha256_file(self.tmp / (k.replace("/", "_") + ".png")),
                 "error": None} for k in keys]
        (run / "run.json").write_text(json.dumps({"schema": "hd.r004.capture.v1", "source": "dev_check", "run_id": run_id}), encoding="utf8")
        (run / "pages.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf8")

    def test_direct_call_is_refused_by_the_seal_before_everything(self):
        led = self.fresh_ledger()                                   # a perfectly valid ledger with 12 remaining …
        opened = self.fakes["ledger_open"].call_count
        with self.assertRaises(SystemExit) as cm:
            capture.main(self.args(ledger=str(led)))                 # … changes nothing: the seal refuses first
        self.assertIn("capture_sealed", str(cm.exception))
        self.assertIn("12 of 12", str(cm.exception))
        self.assert_no_device_model_or_server()
        self.assertEqual(self.fakes["ledger_open"].call_count, opened)   # the ledger is not even opened

    def test_cli_dispatch_refuses_with_exit_code_2(self):
        argv = ["capture", "--rocm-repo", "x", "--server", "llama-server.exe", "--assets", "a", "--images", "i", "--out", "o",
                "--luid", "L", "--hip-device", "ROCm0", "--driver", "d", "--bench-id", "b", "--i-confirm-no-warmup", "--ledger", str(self.led)]
        env = {k: v for k, v in os.environ.items() if k != ledger.ENV}
        with patch.dict(os.environ, env, clear=True), patch("sys.stderr") as err:
            rc = CLI.main(argv)
        self.assertEqual(rc, 2)
        self.assertIn("REFUSED: capture_sealed", "".join(str(c) for c in err.write.call_args_list))
        self.assert_no_device_model_or_server()
        self.assertEqual(self.fakes["ledger_open"].call_count, 0)

    LEDGER_STATES = ("lost", "reinit_unreconciled", "reinit_reconciled_real_roots", "reinit_reconciled_empty_roots", "path_switch_fresh",
                     "restored_old_copy", "legacy_copy", "exhausted_like_the_real_one", "no_path_bound", "repeated_calls")

    def test_every_ledger_state_is_refused_by_the_seal(self):
        """The seal's decision does not depend on the ledger: each state below would let a capture
        start (or refuse later) under the old code; now none reaches a device."""
        keys = [f"{c}/D1/{v}" for c in CATS for v in ("orig", "pad_left_10pct")]
        for state in self.LEDGER_STATES:
            with self.subTest(state=state):
                led = None
                if state == "lost":
                    led = self.fresh_ledger("lost.sqlite3")
                    led.unlink()
                elif state == "reinit_unreconciled":
                    led = self.fresh_ledger("lost2.sqlite3")
                    led.unlink()
                    led = self.fresh_ledger("lost2.sqlite3", reconcile=False)
                elif state == "reinit_reconciled_real_roots":
                    self.sealed_run(keys)
                    led = self.fresh_ledger("lost3.sqlite3")
                    led.unlink()
                    led = self.fresh_ledger("lost3.sqlite3")        # reconcile imports the 12 sealed attempts
                elif state == "reinit_reconciled_empty_roots":
                    empty = self.tmp / "empty-elsewhere"
                    empty.mkdir()
                    led = self.fresh_ledger("empty.sqlite3", roots=[empty])   # the documented ledger-level residual …
                elif state == "path_switch_fresh":
                    led = self.fresh_ledger("other-name.sqlite3")
                elif state == "restored_old_copy":
                    led = self.fresh_ledger("restored.sqlite3")
                    backup = self.tmp / "backup.sqlite3"
                    backup.write_bytes(led.read_bytes())
                    self.sealed_run(keys)
                    led.write_bytes(backup.read_bytes())
                elif state == "legacy_copy":
                    led = self.fresh_ledger("legacy.sqlite3")
                    c = ledger.open_ledger(led)
                    try:
                        c.execute("BEGIN IMMEDIATE")
                        c.execute("DELETE FROM meta WHERE key IN ('scan_roots_json', 'scan_roots_sha256', 'reconciled_ns')")
                        c.execute("COMMIT")
                    finally:
                        c.close()
                elif state == "exhausted_like_the_real_one":
                    self.sealed_run(keys)
                    led = self.fresh_ledger("exhausted.sqlite3")
                    c = ledger.open_ledger(led)
                    try:
                        s = ledger.status(c)
                        self.assertEqual((s["prior_dev_attempts"], s["remaining"]), (12, 0))
                    finally:
                        c.close()
                elif state == "no_path_bound":
                    led = self.tmp / "ledger" / "never-created.sqlite3"
                repeats = 5 if state == "repeated_calls" else 1
                led = led or self.fresh_ledger("repeat.sqlite3")
                opened_before = self.fakes["ledger_open"].call_count   # after the test's own ledger setup
                for _ in range(repeats):
                    with self.assertRaises(SystemExit) as cm:
                        capture.main(self.args(ledger=str(led)))
                    self.assertIn("capture_sealed", str(cm.exception))
                self.assert_no_device_model_or_server()
                self.assertEqual(self.fakes["ledger_open"].call_count, opened_before, "capture.main opened the ledger")

    def test_three_processes_racing_the_entry_all_refuse(self):
        """Multi-process: three concurrent direct calls share one counter file; it must stay empty."""
        counter = self.tmp / "model-calls.txt"
        script = self.tmp / "race_capture.py"
        script.write_text(
            "import sys, types\nfrom pathlib import Path\nsys.path.insert(0, %r)\n"
            "from unittest.mock import MagicMock, patch\nfrom scripts.r004 import capture, ledger\n"
            "counter = Path(sys.argv[1])\n"
            "def hit(name):\n    counter.open('a').write(name + '\\n')\n"
            "mem = MagicMock(name='scripts.r002_memory'); mem.dxgi_adapters.side_effect = lambda: hit('device')\n"
            "paddle = MagicMock(name='paddleocr'); paddle.PaddleOCRVL.side_effect = lambda **k: hit('model')\n"
            "with patch.dict(sys.modules, {'scripts.r002_memory': mem, 'paddleocr': paddle}), \\\n"
            "     patch.object(capture.b0, 'server', MagicMock(side_effect=lambda *a, **k: hit('server'))), \\\n"
            "     patch.object(capture.b0, 'verify', MagicMock(side_effect=lambda *a, **k: hit('assets'))), \\\n"
            "     patch.object(capture, 'attempt', MagicMock(side_effect=lambda *a, **k: hit('inference'))), \\\n"
            "     patch.object(ledger, 'open_ledger', MagicMock(side_effect=lambda *a, **k: hit('ledger'))):\n"
            "    from types import SimpleNamespace\n    from pathlib import Path as _P\n"
            "    ns = SimpleNamespace(rocm_repo=_P('x'), server=_P('llama-server.exe'), assets=_P('a'), images=_P('i'), out=_P('o'), "
            "slots=_P('config/r004/slots.json'), ledger=sys.argv[2], luid='L', hip_device='ROCm0', driver='d', bench_id='b', port=8118, "
            "i_confirm_no_warmup=True)\n"
            "    try:\n        capture.main(ns)\n        print('REACHED')\n"
            "    except SystemExit as e:\n        print('REFUSED' if 'capture_sealed' in str(e) else 'OTHER ' + str(e))\n" % str(ROOT))
        env = dict(os.environ, PYTHONPATH=str(ROOT))
        procs = [subprocess.Popen([PY, "-B", str(script), str(counter), str(self.led)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, text=True)
                 for _ in range(3)]
        outs = [p.communicate(timeout=120)[0].strip().split()[-1] for p in procs]
        self.assertEqual(outs, ["REFUSED"] * 3, outs)
        self.assertFalse(counter.exists(), "a device / model / server / inference / ledger call happened in a racing process")


class OpenSealTests(unittest.TestCase):
    """With the seal lifted (a temporary 'open' seal), the ledger gate now sits BEFORE device work."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.slots, _ = make_slots(self.tmp)
        self.roots = [self.tmp / "runs"]
        self.roots[0].mkdir()
        self.led = self.tmp / "ledger" / "r004-budget.sqlite3"
        ledger.init(self.led, self.slots, self.roots)
        ledger.reconcile(self.led, self.roots)
        self.open_seal = self.tmp / "seal-open.json"
        good = json.loads(seal.SEAL_FILE.read_text(encoding="utf8"))
        self.open_seal.write_text(json.dumps(dict(good, capture="open", consumed_dev_attempts=0, remaining=12, reason=None, evidence={})), encoding="utf8")
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(patch.object(capture, "ROOT", Path.cwd().resolve()))
        import scripts.r002_memory as mem                        # the real module is imported inside _capture
        self.dev = self.stack.enter_context(patch.object(mem, "dxgi_adapters", MagicMock(name="dxgi_adapters", return_value=[])))
        self.verify = self.stack.enter_context(patch.object(capture.b0, "verify", MagicMock(name="b0.verify")))
        self.server = self.stack.enter_context(patch.object(capture.b0, "server", MagicMock(name="b0.server")))
        self.attempt = self.stack.enter_context(patch.object(capture, "attempt", MagicMock(name="attempt")))
        self.model = self.stack.enter_context(patch.dict(sys.modules, {"paddleocr": MagicMock(name="paddleocr")}))

    def zero(self):
        self.assertEqual(self.dev.call_count, 0, "device enumerated")
        self.assertEqual(self.verify.call_count, 0, "assets verified")
        self.assertEqual(self.server.call_count, 0, "server started")
        self.assertEqual(self.attempt.call_count, 0, "inference")
        self.assertEqual(sys.modules["paddleocr"].PaddleOCRVL.call_count, 0, "model constructed")

    def test_missing_ledger_refused_before_device_enumeration(self):
        with patch.object(seal, "SEAL_FILE", self.open_seal):
            with self.assertRaises(SystemExit) as cm:
                capture.main(CaptureSealedTests.args(ledger=str(self.tmp / "nowhere.sqlite3")))
        self.assertIn("ledger_missing", str(cm.exception))
        self.zero()

    def test_tampered_ledger_refused_before_device_enumeration(self):
        c = ledger.open_ledger(self.led)
        try:
            c.execute("BEGIN IMMEDIATE")
            c.execute("UPDATE slots SET image_sha256='0' WHERE ord=0")
            c.execute("COMMIT")
        finally:
            c.close()
        with patch.object(seal, "SEAL_FILE", self.open_seal):
            with self.assertRaises(SystemExit) as cm:
                capture.main(CaptureSealedTests.args(ledger=str(self.led)))
        self.assertIn("ledger_tampered", str(cm.exception))
        self.zero()

    def test_no_ledger_path_refused_before_device_enumeration(self):
        env = {k: v for k, v in os.environ.items() if k != ledger.ENV}
        with patch.dict(os.environ, env, clear=True), patch.object(seal, "SEAL_FILE", self.open_seal):
            with self.assertRaises(SystemExit) as cm:
                capture.main(CaptureSealedTests.args(ledger=None))
        self.assertIn("HD_LEDGER", str(cm.exception))
        self.zero()


class LedgerResidualTests(unittest.TestCase):
    """What the ledger can and cannot see, stated plainly."""

    def test_residual_a_fresh_ledger_pinned_to_empty_roots_passes_the_ledger_checks(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        d = Path(tmp.name)
        slots, spec = make_slots(d)
        real = d / "real-runs"
        real.mkdir()
        led = d / "ledger.sqlite3"
        ledger.init(led, slots, [real])
        ledger.reconcile(led, [real])
        keys = [f"{c}/D1/orig" for c in CATS]
        run = real / "b1-check"
        run.mkdir()
        rows = [{"page": k.replace("/", "_") + ".png", "trial": 1, "image_sha256": ledger.sha256_file(d / (k.replace("/", "_") + ".png")), "error": None} for k in keys]
        (run / "run.json").write_text(json.dumps({"schema": "hd.r004.capture.v1", "source": "dev_check", "run_id": "b1r4-x"}), encoding="utf8")
        (run / "pages.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf8")
        c = ledger.open_ledger(led)
        try:
            with self.assertRaises(ledger.Refused) as cm:        # the ledger that saw the spending refuses
                ledger.reserve(c, "dialogue/D1/orig", d / "dialogue_D1_orig.png", "sha", "")
            self.assertEqual(cm.exception.kind, "ledger_out_of_sync")
        finally:
            c.close()
        empty = d / "empty"
        empty.mkdir()
        other = d / "other-ledger.sqlite3"
        ledger.init(other, slots, [empty])
        ledger.reconcile(other, [empty])
        c = ledger.open_ledger(other)
        try:
            token = ledger.reserve(c, "dialogue/D1/orig", d / "dialogue_D1_orig.png", "sha", "")   # ← residual: passes the ledger layer
        finally:
            c.close()
        self.assertTrue(token)
        # … and is stopped only by the committed seal, which is why the seal — not the ledger — is the authority for R004.
        with self.assertRaises(SystemExit) as cm:
            capture.main(CaptureSealedTests.args(ledger=str(other)))
        self.assertIn("capture_sealed", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
