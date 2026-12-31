"""R005 · Heuristic Table Structure Recovery — command line. Every command is CPU-only and offline.

    python -m scripts.r005 gen      --split dev|challenge|final --out runs/r005/<split> [--unlock final-after-freeze]
    python -m scripts.r005 run      --algorithm P0|P1|A2|P2|P3 --split-dir runs/r005/dev --out runs/r005/runs/<alg>-dev.json
    python -m scripts.r005 judge    --run runs/r005/runs/<alg>-dev.json --split-dir runs/r005/dev --out runs/r005/judged/<alg>-dev.json
    python -m scripts.r005 r004     --run <b1-check dir> --algorithm <alg> --out runs/r005/r004-traces.json
    python -m scripts.r005 demo     --out docs/r005-demo
    python -m scripts.r005 summarize …

Exit codes: 0 ok; 2 refused (final set before the freeze / second evaluation); 3 usage.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from scripts.r005 import dataset, run as R


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("gen"); p.add_argument("--split", choices=list(dataset.SPLITS), required=True); p.add_argument("--out", type=Path, required=True)
    p.add_argument("--n", type=int); p.add_argument("--unlock")
    p = sub.add_parser("run"); p.add_argument("--algorithm", required=True); p.add_argument("--split-dir", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True); p.add_argument("--unlock"); p.add_argument("--params", help="JSON overrides")
    p = sub.add_parser("judge"); p.add_argument("--run", type=Path, required=True); p.add_argument("--split-dir", type=Path, required=True); p.add_argument("--out", type=Path, required=True)
    p = sub.add_parser("r004"); p.add_argument("--run", type=Path, required=True); p.add_argument("--algorithm", required=True); p.add_argument("--out", type=Path, required=True)
    p = sub.add_parser("demo"); p.add_argument("--out", type=Path, required=True); p.add_argument("--algorithm", default="P2")
    p = sub.add_parser("summarize"); p.add_argument("--out", type=Path, required=True); p.add_argument("--base", required=True); p.add_argument("--measured", required=True)
    p.add_argument("--status", required=True); p.add_argument("--tests", type=Path); p.add_argument("--iteration-log", type=Path)
    p.add_argument("--runs", type=Path, default=Path("runs/r005/judged")); p.add_argument("--runs-r005", type=Path, default=Path("runs/r005"))
    p.add_argument("--submission", type=int, default=1); p.add_argument("--replaces-head")
    p = sub.add_parser("audit"); p.add_argument("--runs-r005", type=Path, default=Path("runs/r005"))
    p.add_argument("--out", type=Path, default=Path("reports/r005/audit.json")); p.add_argument("--parts", default="ABC")
    p.add_argument("--examples", type=int, default=4)
    a = ap.parse_args(argv)
    try:
        if a.cmd == "gen":
            dataset.generate(a.split, a.out, a.n, a.unlock)
            return 0
        if a.cmd == "run":
            params = json.loads(a.params) if a.params else None
            R.run(a.algorithm, a.split_dir, a.out, unlock=a.unlock, params=params)
            return 0
        if a.cmd == "judge":
            R.judge(a.run, a.split_dir, a.out)
            return 0
        if a.cmd == "r004":
            from scripts.r005 import r004traces
            r004traces.run(a.run, a.algorithm, a.out)
            return 0
        if a.cmd == "demo":
            from scripts.r005 import demo
            demo.build(a.out, a.algorithm)
            return 0
        if a.cmd == "summarize":
            from scripts.r005 import summarize
            kw = {k: getattr(a, k) for k in ("out", "base", "measured", "status", "tests", "iteration_log", "submission", "replaces_head") if getattr(a, k) is not None}
            if a.runs:
                kw["runs"] = a.runs
            if a.runs_r005:
                kw["runs_r005"] = a.runs_r005
            summarize.build(argparse.Namespace(**kw))
            return 0
        if a.cmd == "audit":
            from scripts.r005 import audit
            return audit.main(["--runs-r005", str(a.runs_r005), "--out", str(a.out), "--parts", a.parts, "--examples", str(a.examples)])
    except dataset.LockedSplit as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2
    return 3


if __name__ == "__main__":
    sys.exit(main())
