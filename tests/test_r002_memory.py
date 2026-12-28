"""Synthetic adapter and timing data only. No GPU required."""
from argparse import Namespace
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts import r002_memory as mem

LUID = "0x00000000_0x00001234"
GPU = dict(adapter="AMD Radeon RX 7900 XTX", luid=LUID, vendor_id=0x1002)


class Clock:
    now = 0

    def perf_counter_ns(self):
        return self.now

    def time_ns(self):
        return self.now + 1_750_000_000_000_000_000

    def sleep(self, seconds):
        self.now += round(seconds * 1e9)


def rows():
    return [dict(phase="idle" if i < 3 else "active", dedicated_bytes=x,
                 wall_ns=i * 100_000_000, mono_ns=i * 100_000_000, luid=LUID)
            for i, x in enumerate([10, 17, 11, 50, 23])]


class TestMemory(unittest.TestCase):
    def test_adapter_filter(self):
        self.assertEqual(mem.target([GPU], LUID.upper()), GPU)
        for choices in ([], [GPU, GPU], [dict(GPU, vendor_id=0)],
                        [dict(GPU, adapter="AMD Radeon RX 7900 XT")]):
            with self.assertRaises(ValueError):
                mem.target(choices, LUID)

    def test_localized_counter_exact_luid(self):
        cn = rf"\GPU 适配器内存(luid_{LUID}_phys_0)\专用使用量"
        other = cn.replace("1234", "1235")
        self.assertEqual(mem.match_path([cn, other], LUID), cn)
        for paths in ([other], [cn, cn.replace("phys_0", "phys_1")],
                      [cn, cn.replace("phys_0", "phys_0#1")]):
            with self.assertRaises(ValueError):
                mem.match_path(paths, LUID)

    def test_single_adapter_peak_and_signed_delta(self):
        data = rows()
        stats = mem.summarize(data, 100)
        self.assertEqual(stats["idle_median_bytes"], 11)
        self.assertEqual(stats["peak_dedicated_bytes"], 50)
        self.assertEqual(stats["peak_delta_bytes"], 39)
        self.assertEqual(stats["warnings"], [])
        for row in data[3:]:
            row["dedicated_bytes"] = 9
        under = mem.summarize(data, 100)
        self.assertEqual(under["peak_delta_bytes"], -2)
        self.assertIn("peak_below_idle", under["warnings"])

    def test_invalid_samples_rejected(self):
        for update in (dict(luid="other"), dict(dedicated_bytes=-1),
                       dict(dedicated_bytes=None), dict(phase="idle"), dict(mono_ns=0)):
            data = rows()
            data[-1].update(update)
            with self.assertRaises(ValueError):
                mem.summarize(data, 100)
        for data in ([], rows()[:-1], rows()[1:]):
            with self.assertRaises(ValueError):
                mem.summarize(data, 100)

    def test_warnings(self):
        data = rows()
        data[-1]["mono_ns"] += 300_000_000
        data[0]["dedicated_bytes"] = 100 * 1024**2
        stats = mem.summarize(data, 100)
        self.assertEqual(stats["max_gap_ms"], 400)
        self.assertEqual(set(stats["warnings"]),
                         {"sampling_gap", "wall_clock_discontinuity", "variable_idle"})
        for row in data:
            row["dedicated_bytes"] = 0
        self.assertIn("all_zero", mem.summarize(data, 100)["warnings"])

    def test_lifecycle(self):
        with TemporaryDirectory() as tmp:
            out, stop = Path(tmp)/"trace", Path(tmp)/"done"
            out.mkdir()
            clock = Clock()

            def read():
                if (out/"ready.json").exists():
                    stop.touch()
                    return 20
                return 10

            summary = mem.capture(out, stop, GPU, read, 100, 1, clock)
            raw = (out/"samples.jsonl").read_bytes()
            data = [json.loads(line) for line in raw.splitlines()]
            self.assertEqual(summary["status"], "completed")
            self.assertEqual(summary["samples_sha256"], hashlib.sha256(raw).hexdigest())
            self.assertEqual(summary["idle_samples"], 10)
            self.assertEqual(summary["active_samples"], 3)
            self.assertEqual(summary["peak_delta_bytes"], 10)
            self.assertEqual(summary["median_interval_ms"], 100)
            ready = json.loads((out/"ready.json").read_text(encoding="utf8"))
            self.assertEqual(ready["wall_ns"], data[10]["wall_ns"])
            self.assertEqual(data[-1]["wall_ns"], clock.time_ns())

    def test_failure_and_collision(self):
        with TemporaryDirectory() as tmp:
            out = Path(tmp)/"trace"
            args = Namespace(out=out, stop=out/"stop", luid=LUID,
                             interval_ms=100, idle_seconds=5)
            with self.assertRaises(ValueError):
                mem.sample(args)
            args.stop = Path(tmp)/"stop"
            with patch.object(mem, "dxgi_adapters", side_effect=OSError("no GPU")):
                with self.assertRaises(OSError):
                    mem.sample(args)
            result = json.loads((out/"summary.json").read_text(encoding="utf8"))
            self.assertEqual(result, {"status": "failed", "error": "no GPU"})
            self.assertFalse((out/"ready.json").exists())
            with self.assertRaises(FileExistsError):
                mem.sample(args)
            args.stop.touch()
            with self.assertRaises(ValueError):
                mem.sample(args)


if __name__ == "__main__":
    unittest.main()
