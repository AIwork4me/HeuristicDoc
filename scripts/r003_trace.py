"""R003 · trajectory replay and failure attribution on an R002 B0 run.

    python -m scripts.r003_trace audit   --run runs/b0-full --out runs/r003/audit
    python -m scripts.r003_trace capture @Common --images $Examples --repeats 3 --out runs/r003/b1
    python -m scripts.r003_trace verify  --run runs/r003/b1
    python -m scripts.r003_trace replay  --mode assembly --input runs/r003/b1 --out runs/r003/a
    python -m scripts.r003_trace replay  --mode response --input runs/r003/b1 --out runs/r003/b
    python -m scripts.r003_trace compare --reference runs/r003/b1 --assembly runs/r003/a --response runs/r003/b

`capture` takes the same arguments as scripts.r002_baseline plus --mode b0|b1 and --source.
`fault` drives the real pipeline against a loopback stub that answers with scripted VLM-service faults.
`pad`, `shift`, `variants` and `shifted` build and judge the same-source padding variants (robustness).
`damage` and `amend` build independent copies for the integrity and anti-cheat checks.
`summarize` turns the artifacts of one cycle into reports/r003/results.json (counts and digests only).
"""
import argparse
import json
import shutil
import sys
from pathlib import Path

from scripts.r003 import audit as audit_mod
from scripts.r003 import capture as capture_mod
from scripts.r003 import compare as compare_mod
from scripts.r003 import replay as replay_mod
from scripts.r003 import summarize as summarize_mod
from scripts.r003 import verify as verify_mod
from scripts.r003 import worker_fault as worker_fault_mod
from scripts.r003.trace import load_schema, write


def cmd_audit(a):
    report = audit_mod.audit(a.run)
    if a.out:
        a.out.mkdir(parents=True, exist_ok=True)
        write(a.out / "audit.json", report)
    slim = {k: v for k, v in report.items() if k not in ("log", "vram", "attribution", "blocks")}
    print(json.dumps(slim, ensure_ascii=False, indent=1)[:3000])
    if report.get("log"):
        print("log:", json.dumps({k: v for k, v in report["log"].items() if k not in ("exception_episodes",)}, ensure_ascii=False)[:2500])
    return 0


def cmd_capture(a):
    capture_mod.main(a)
    return 0


def cmd_verify(a):
    schema = load_schema()
    report = verify_mod.verify(a.run, schema)
    if a.out:
        write(a.out, report)
    print(json.dumps({k: v for k, v in report.items() if k != "counts"}, ensure_ascii=False, indent=1)[:2500])
    print("counts:", json.dumps(report["counts"]))
    return 0 if report["ok"] else 1


def cmd_replay(a):
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=False)
    prepared = replay_mod.prepare(a.input, out, a.mode, a.source)
    runs = []
    for i in range(a.times):
        run_dir = out / f"process-{i+1}"
        run_dir.mkdir()
        summary, rc, err = replay_mod.spawn(out / "input", run_dir, a.mode)
        runs.append({"dir": run_dir.name, "pid": summary["pid"], "elapsed_s": summary["elapsed_s"],
                     "guard": summary["guard"], "import_failed": summary["import_failed"],
                     "states": {s: sum(1 for r in summary["rows"] if r["state"] == s) for s in {r["state"] for r in summary["rows"]}}})
    consistent, diffs = compare_mod.twice_consistent(out / "process-1", out / "process-2") if a.times >= 2 else (None, [])
    result = {"mode": a.mode, "prepared": prepared, "runs": runs, "two_processes_identical": consistent, "differences": diffs[:20]}
    write(out / "replay-summary.json", result)
    print(json.dumps(result, ensure_ascii=False, indent=1)[:3000])
    return 0


def cmd_compare(a):
    report = compare_mod.compare(a.reference, a.assembly, a.response)
    if a.out:
        write(a.out, report)
    slim = {m: {k: v for k, v in d.items() if k != "pages"} for m, d in report["modes"].items()}
    print(json.dumps(slim, ensure_ascii=False, indent=1)[:4000])
    return 0


def cmd_damage(a):
    from scripts.r003.tamper import damage
    dst = damage(a.run, a.out, a.what, a.page)
    print("damaged", a.what, "->", dst)
    return 0


def cmd_amend(a):
    from scripts.r003.tamper import amend
    dst, hits = amend(a.run, a.out, a.page, a.trial, a.region, a.find, a.replace)
    print("amended", dst, "hits", hits)
    return 0


def cmd_pad(a):
    from scripts.r003 import robust
    table = robust.pad_folder(a.images, a.out)
    print("padded", len(table), "pages ->", a.out, "e.g.", next(iter(table.values()))["left"])
    return 0


def cmd_shift(a):
    from scripts.r003 import robust
    dst, n = robust.shift_run(a.run, a.out, a.side)
    print("shifted", a.side, "->", dst, "objects", n)
    return 0


def cmd_variants(a):
    from scripts.r003 import robust
    report = robust.variants_report(a.orig_run, a.variant_run)
    write(a.out, report)
    print(json.dumps(report["summary"], ensure_ascii=False, indent=1))
    return 0


def cmd_shifted(a):
    from scripts.r003 import robust
    report = robust.shifted_report(a.reference, a.shifted, a.assembly, a.response)
    write(a.out, report)
    print(json.dumps({m: {k: v for k, v in d.items() if k != "pages"} for m, d in report["modes"].items()},
                     ensure_ascii=False, indent=1))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("audit"); p.add_argument("--run", type=Path, required=True); p.add_argument("--out", type=Path); p.set_defaults(fn=cmd_audit)
    p = capture_mod.add_arguments(sub.add_parser("capture", help=capture_mod.__doc__.splitlines()[0]))
    p.set_defaults(fn=cmd_capture)
    p = sub.add_parser("verify"); p.add_argument("--run", type=Path, required=True); p.add_argument("--out", type=Path); p.set_defaults(fn=cmd_verify)
    p = sub.add_parser("replay"); p.add_argument("--mode", choices=("assembly", "response"), required=True)
    p.add_argument("--input", type=Path, required=True); p.add_argument("--out", type=Path, required=True); p.add_argument("--source")
    p.add_argument("--times", type=int, default=2); p.set_defaults(fn=cmd_replay)
    p = sub.add_parser("compare"); p.add_argument("--reference", type=Path, required=True); p.add_argument("--assembly", type=Path)
    p.add_argument("--response", type=Path); p.add_argument("--out", type=Path); p.set_defaults(fn=cmd_compare)
    p = sub.add_parser("damage"); p.add_argument("--run", type=Path, required=True); p.add_argument("--out", type=Path, required=True)
    p.add_argument("--what", required=True, choices=("delete-object", "corrupt-object", "swap-responses", "truncate-events",
                                                      "truncate-failure", "duplicate-id", "cross-page-ref", "tamper-seal", "tamper-manifest"))
    p.add_argument("--page"); p.set_defaults(fn=cmd_damage)
    p = sub.add_parser("amend"); p.add_argument("--run", type=Path, required=True); p.add_argument("--out", type=Path, required=True)
    p.add_argument("--trial", type=int, required=True)
    for arg in ("page", "region", "find", "replace"):
        p.add_argument("--" + arg, required=True)
    p.set_defaults(fn=cmd_amend)
    p = worker_fault_mod.add_arguments(sub.add_parser("fault", help=worker_fault_mod.__doc__.splitlines()[0]))
    p.set_defaults(fn=lambda a: worker_fault_mod.main(a))
    p = sub.add_parser("pad"); p.add_argument("--images", type=Path, required=True); p.add_argument("--out", type=Path, required=True)
    p.set_defaults(fn=cmd_pad)
    p = sub.add_parser("shift"); p.add_argument("--run", type=Path, required=True); p.add_argument("--side", choices=("left", "right"), required=True)
    p.add_argument("--out", type=Path, required=True); p.set_defaults(fn=cmd_shift)
    p = sub.add_parser("variants"); p.add_argument("--orig-run", type=Path, required=True); p.add_argument("--variant-run", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True); p.set_defaults(fn=cmd_variants)
    p = sub.add_parser("shifted"); p.add_argument("--reference", type=Path, required=True); p.add_argument("--shifted", type=Path, required=True)
    p.add_argument("--assembly", type=Path); p.add_argument("--response", type=Path); p.add_argument("--out", type=Path, required=True)
    p.set_defaults(fn=cmd_shifted)
    p = sub.add_parser("summarize", help="build reports/r003/results.json from the artifacts under --runs")
    summarize_mod.add_arguments(p)
    p.set_defaults(fn=lambda a: summarize_mod._main(a))
    a = ap.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except (ValueError, KeyError, OSError, RuntimeError) as exc:
        raise SystemExit(f"r003_trace failed: {type(exc).__name__}: {exc}") from None
