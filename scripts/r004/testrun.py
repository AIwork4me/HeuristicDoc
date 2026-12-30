"""R004 · run the whole unittest suite in-process and write a JSON record of every test's outcome.

The report cites test counts; this command makes the count reproducible from one command whose
output is read back by ``summarize`` (``results.json`` → ``tests``). Nothing is executed beyond
``unittest discover``; the real-model entry is never reached (its refusal is itself a test).

    python -m scripts.r004.testrun --out runs/r004/tests.json
"""
from __future__ import annotations

import argparse
import io
import json
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class Record(unittest.result.TestResult):
    def __init__(self):
        super().__init__()
        self.outcomes = []

    def addSuccess(self, test):
        super().addSuccess(test)
        self.outcomes.append((test.id(), "passed"))

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self.outcomes.append((test.id(), "failed"))

    def addError(self, test, err):
        super().addError(test, err)
        self.outcomes.append((test.id(), "error"))

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        self.outcomes.append((test.id(), f"skipped: {reason}"))

    def addSubTest(self, test, subtest, err):
        super().addSubTest(test, subtest, err)
        if err is not None:
            self.outcomes.append((f"{test.id()} [{subtest}]", "failed" if issubclass(err[0], test.failureException) else "error"))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--pattern", default="test_*.py")
    a = ap.parse_args(argv)
    sys.path.insert(0, str(ROOT))
    suite = unittest.defaultTestLoader.discover(str(ROOT / "tests"), pattern=a.pattern, top_level_dir=str(ROOT))
    names = [t.id() for t in _flatten(suite)]
    result = Record()
    t0 = time.perf_counter()
    stream = io.StringIO()
    unittest.TextTestRunner(stream=stream, verbosity=0, resultclass=Record).run(suite) if False else None
    suite.run(result)
    elapsed = round(time.perf_counter() - t0, 1)
    outcomes = dict(result.outcomes)
    per_module = {}
    for tid, status in result.outcomes:
        mod = tid.split(".")[1] if tid.startswith("tests.") else tid.split(".")[0]
        per_module.setdefault(mod, {"passed": 0, "failed": 0, "error": 0, "skipped": 0})
        per_module[mod][status.split(":")[0]] += 1
    out = {"schema": "hd.r004.tests.v1", "command": "python -B -X utf8 -m scripts.r004.testrun --out <out>  (unittest discover -s tests -p test_*.py)",
           "tests_discovered": len(names), "passed": sum(1 for s in outcomes.values() if s == "passed"),
           "failed": sum(1 for s in outcomes.values() if s == "failed"), "errors": sum(1 for s in outcomes.values() if s == "error"),
           "skipped": sum(1 for s in outcomes.values() if s.startswith("skipped")), "elapsed_s": elapsed,
           "per_module": per_module, "not_run": sorted(set(names) - set(outcomes)),
           "ledger_tests": sorted(t for t in outcomes if "ledger" in t and "r004" in t),
           "revise_tests": sorted(t for t in outcomes if "r004_revise" in t or "r004_versions" in t),
           "seal_tests": sorted(t for t in outcomes if "r004_seal" in t or "r004_capture" in t),
           "failed_or_error": sorted(t for t, s in outcomes.items() if s in ("failed", "error")),
           "skipped_tests": sorted(t for t, s in outcomes.items() if s.startswith("skipped"))}
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf8")
    print(json.dumps({k: v for k, v in out.items() if k not in ("ledger_tests", "revise_tests", "seal_tests", "per_module")}, ensure_ascii=False))
    return 0 if out["failed"] == 0 and out["errors"] == 0 else 1


def _flatten(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from _flatten(item)
        else:
            yield item


if __name__ == "__main__":
    sys.exit(main())
