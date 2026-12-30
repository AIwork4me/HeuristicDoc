"""R004 · Document Simulator and rule experiments — command line.

Default is read-only: no subcommand starts inference. The only real-model entry (``capture``)
requires an open committed seal (``config/r004/seal.json``; R004 is SEALED, so the command refuses
with code 2 before any device work), an explicit acknowledgement flag and a valid, initialised,
reconciled and root-bound ledger.

    python -m scripts.r004 sim        --split dev --out runs/r004/sim [--unlock reason]
    python -m scripts.r004 ledger     init --slots … --scan-root <runs> [--r003-history …] | reconcile --scan-root <runs> | status
    python -m scripts.r004 qc         --split smoke|dev|reserve --sim runs/r004/sim --out runs/r004/qc-<split>.json
    python -m scripts.r004 selfmade   --sources D2,D3 --out runs/r004/selfmade-p1.json
    python -m scripts.r004 capture    … --i-confirm-no-warmup          (sealed for R004: refuses with 2; never reaches a device)
    python -m scripts.r004 check      --run runs/r004/b1-check --sim runs/r004/sim --out runs/r004/check
    python -m scripts.r004 versions   --run … --replay-a … --replay-b … --e3 … --scratch … --candidate-lock … --first-review …   (judge at three commits; offline)
    python -m scripts.r004 historical --run <r003 public run> --out runs/r004/historical
    python -m scripts.r004 summarize  … --out reports/r004/results.json
    python -m scripts.r004.report     --results reports/r004/results.json        (the Markdown tables of the report)
    python -m scripts.r004.testrun    --out runs/r004/tests.json                (unittest discover + a JSON record)

Exit codes: 0 success; 1 a check failed or a page failed; 2 refused (budget, lock, damaged trace);
3 usage.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from scripts.r004 import judge as J
from scripts.r004 import sim


def cmd_qc(a):
    """Quality-control one split from its manifest rows: annotation recovery, structural QC, cross-set
    duplicates, near-duplicates. For ``reserve`` this is an internal self-check by the same executor
    (no independent party), and the output says so."""
    rows = json.loads((a.sim / f"manifest-{a.split}.json").read_text(encoding="utf8"))["rows"]
    problems, checked, t0 = [], 0, time.perf_counter()
    for r in rows:
        if r["variant"] != "orig":
            continue                                  # one annotation per source page; variants share it
        try:
            sim.guard(r["split"], r["source"], a.unlock)
        except PermissionError:
            continue                                  # locked pages are not quality-controlled before the unlock
        gt_path = a.sim / Path(r["image"]).parent.parent / "gt" / f"{r['category']}__orig.json"
        gt = json.loads(gt_path.read_text(encoding="utf8"))
        rec = J.recover(gt)
        qc = J.qc_gt(gt)
        checked += 1
        if rec["problems"] or qc:
            problems.append({"category": r["category"], "source": r["source"], "recover": rec["problems"], "qc": qc})
    flags = J.cross_set(rows)
    out = {"schema": "hd.r004.qc.v1", "split": a.split, "rows": len(rows), "annotations_checked": checked,
           "problems": problems, "problem_pages": len(problems), "cross_set": flags,
           "elapsed_s": round(time.perf_counter() - t0, 3),
           "independence": "internal self-check by the executing agent; no independent annotator; not a blind test"
                           if a.split == "reserve" else "developer QC on open pages"}
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf8")
    print(json.dumps({k: v for k, v in out.items() if k != "problems"}, ensure_ascii=False)[:1500])
    return 0 if not problems and not flags["same_pixels_conflicting_gt"] else 1


def cmd_selfmade(a):
    """S · E0 (P0) and E3 (rule) on self-made blocks, plus the E1 order oracle, per source and order mode.
    ``--variants all`` additionally projects the blocks into every variant (second-round coverage)."""
    from scripts.r004 import experiments as X
    sources = [x for x in a.sources.split(",") if x]
    out = {"schema": "hd.r004.selfmade.v1", "rule": a.rule, "sources": sources, "pages": {}, "buckets": {}}
    verdicts = {"E0": [], "E3": [], "E1": []}
    labels = []
    for cat in sim.CATEGORIES:
        for src in sources:
            sim.guard("dev", src, a.unlock)                     # D1 and reserve stay locked here
            doc, ordered, relations = sim.build("dev", cat, src)
            img, boxes, cells, _cell = sim.render(doc)
            gt = {"schema": sim.SCHEMA, "split": "dev", "category": cat, "source": src, "family": doc.family,
                  "canvas": {"width": img.size[0], "height": img.size[1]},
                  "font": sim.font_record("".join(n["text"] for n in doc.nodes)),
                  **sim.reference(doc, ordered, relations, boxes, cells, _cell)}
            for mode in ("gt", "ysorted"):
                v0, md0, _ = X.run_selfmade(gt, "P0", mode)
                v3, md3, _ = X.run_selfmade(gt, a.rule, mode)
                v1 = X.e1_selfmade(gt, mode)
                key = f"{cat}/{src}/{mode}"
                out["pages"][key] = {"E0_ok": v0["all_correct"], "E3_ok": v3["all_correct"], "E1_ok": v1["all_correct"],
                                     "E0_inv": v0["errors"]["order"]["inversions"], "E3_inv": v3["errors"]["order"]["inversions"],
                                     "E1_inv": v1["errors"]["order"]["inversions"], "relations": v0["errors"]["order"]["relations"],
                                     "bytes_changed": md0 != md3}
                verdicts["E0"].append(v0); verdicts["E3"].append(v3); verdicts["E1"].append(v1)
                labels.append((cat, mode))
    out["buckets"]["E0_to_E3"] = J.paired(verdicts["E0"], verdicts["E3"])
    out["buckets"]["E0_to_E1"] = J.paired(verdicts["E0"], verdicts["E1"])
    by_cat = {}
    for (cat, mode), v0, v3 in zip(labels, verdicts["E0"], verdicts["E3"]):
        by_cat.setdefault(cat, {"E0": [], "E3": []})
        by_cat[cat]["E0"].append(v0); by_cat[cat]["E3"].append(v3)
    out["buckets"]["by_category_E0_to_E3"] = {c: J.paired(v["E0"], v["E3"]) for c, v in by_cat.items()}
    out["pages_total"] = len(labels)
    if a.variants == "all":
        from scripts.r004 import revise as R
        out["variants"] = R.selfmade_variants(sources, a.rule)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(out, ensure_ascii=False, indent=1, default=str), encoding="utf8")
    print(json.dumps({"pages": out["pages_total"], "E0_to_E3": out["buckets"]["E0_to_E3"], "E0_to_E1": out["buckets"]["E0_to_E1"],
                      "variants": (out.get("variants") or {}).get("buckets_E0_to_E3")}, ensure_ascii=False))
    return 0


def cmd_capture(a):
    """The only real-model entry. The committed seal is checked before the capture module is even
    imported: for a sealed round nothing below it runs (no device enumeration, no model, no server)."""
    from scripts.r004 import ledger, seal
    try:
        seal.assert_capture_open()
    except ledger.Refused as exc:
        print(f"REFUSED: {exc.kind}: {exc.detail}", file=sys.stderr)
        return 2
    from scripts.r004 import capture
    return capture.main(a)


def cmd_check(a):
    from scripts.r004 import check
    res = check.check(a.run, a.sim, a.out, a.rule, a.candidate_commit)
    (a.out / "check.json").write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str), encoding="utf8")
    slim = {"E0": res["E0"], "buckets": {k: v["E0_to_E3"] for k, v in res["buckets"].items()},
            "cost_total": res["cost"]["total"], "server": res["cost"]["server"]}
    print(json.dumps(slim, ensure_ascii=False, default=str)[:3000])
    return 0 if res["E0"]["verify_ok"] else 1


def cmd_historical(a):
    from scripts.r004 import check
    res = check.historical(a.run, a.out)
    (a.out / "historical.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf8")
    print(json.dumps(res, ensure_ascii=False)[:2500])
    return 0


def cmd_versions(a):
    """The judge at the candidate lock, the first-review measured commit and the working tree on the
    same sealed trace, each with its own GT (git show + the commit's simulator; CPU only)."""
    from scripts.r004 import versions
    commits = {"candidate_lock": a.candidate_lock, "first_review": a.first_review}
    res = versions.run(commits, a.run, a.replay_a, a.replay_b, a.e3, a.scratch, sim_dir=a.sim, head_commit=a.head)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str), encoding="utf8")
    print(json.dumps({k: {p: {kk: vv for kk, vv in v["summary"][p].items() if kk in ("pages", "all_correct", "matched", "text", "key_field", "table", "helper_errors", "moved", "replaced", "md_bytes_differ_from_live")}
                             for p in ("E0", "E1", "E2", "E3")} for k, v in res["versions"].items()}, ensure_ascii=False))
    return 0


def cmd_summarize(a):
    from scripts.r004 import summarize
    return summarize.main(a)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ledger", default=None, help=f"ledger path for every subcommand (default: ${__import__('scripts.r004.ledger', fromlist=['ENV']).ENV})")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("sim"); p.add_argument("--split", choices=list(sim.SOURCES), required=True); p.add_argument("--out", type=Path, required=True)
    p.add_argument("--category", choices=sim.CATEGORIES); p.add_argument("--source"); p.add_argument("--unlock"); p.add_argument("--regen-check", action="store_true")
    p.set_defaults(fn=lambda a: sim.main(["--split", a.split, "--out", str(a.out)] + (["--category", a.category] if a.category else []) +
                                         (["--source", a.source] if a.source else []) + (["--unlock", a.unlock] if a.unlock else []) + (["--regen-check"] if a.regen_check else [])))
    p = sub.add_parser("ledger"); p.add_argument("args", nargs=argparse.REMAINDER)
    p.set_defaults(fn=lambda a: __import__("scripts.r004.ledger", fromlist=["main"]).main(a.args))
    p = sub.add_parser("qc"); p.add_argument("--split", choices=list(sim.SOURCES), required=True); p.add_argument("--sim", type=Path, required=True)
    p.add_argument("--out", type=Path); p.add_argument("--unlock"); p.set_defaults(fn=cmd_qc)
    p = sub.add_parser("selfmade"); p.add_argument("--sources", default="D2,D3"); p.add_argument("--rule", default="P1"); p.add_argument("--out", type=Path, required=True)
    p.add_argument("--unlock"); p.add_argument("--variants", default="none", choices=["none", "all"]); p.set_defaults(fn=cmd_selfmade)
    p = sub.add_parser("capture", help="real model, one attempt per locked slot, no warm-up")
    from scripts.r004 import capture
    capture.add_arguments(p); p.set_defaults(fn=cmd_capture)
    p = sub.add_parser("check"); p.add_argument("--run", type=Path, required=True); p.add_argument("--sim", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True); p.add_argument("--rule", default="P1"); p.add_argument("--candidate-commit")
    p.set_defaults(fn=cmd_check)
    p = sub.add_parser("historical"); p.add_argument("--run", type=Path, required=True); p.add_argument("--out", type=Path, required=True); p.set_defaults(fn=cmd_historical)
    p = sub.add_parser("versions", help="judge at three commits on the sealed trace (offline; git show + old simulator)")
    p.add_argument("--run", type=Path, required=True); p.add_argument("--sim", type=Path, required=True)
    p.add_argument("--replay-a", type=Path, required=True); p.add_argument("--replay-b", type=Path, required=True); p.add_argument("--e3", type=Path, required=True)
    p.add_argument("--scratch", type=Path, required=True); p.add_argument("--out", type=Path, required=True)
    p.add_argument("--candidate-lock", required=True); p.add_argument("--first-review", required=True); p.add_argument("--head")
    p.set_defaults(fn=cmd_versions)
    p = sub.add_parser("summarize"); p.add_argument("--sim", type=Path, required=True); p.add_argument("--runs", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True); p.add_argument("--base", required=True); p.add_argument("--measured", required=True)
    p.add_argument("--status", required=True); p.add_argument("--p1-freeze", required=True); p.add_argument("--candidate-lock", required=True)
    p.add_argument("--ledger", default=None); p.add_argument("--capture", type=Path); p.add_argument("--historical", type=Path)
    p.add_argument("--versions", type=Path); p.add_argument("--selfmade-variants", type=Path); p.add_argument("--tests", type=Path)
    p.add_argument("--supersedes", default=""); p.add_argument("--first-review-measured", default="")
    p.add_argument("--disclosure", default=""); p.add_argument("--submission", type=int, default=3)
    p.add_argument("--reviewer-decision", default=""); p.add_argument("--reserve-audit", type=Path); p.add_argument("--ledger-sha-before", default="")
    p.set_defaults(fn=cmd_summarize)
    a = ap.parse_args(argv)
    if a.ledger and a.cmd != "ledger":
        import os
        os.environ.setdefault(__import__("scripts.r004.ledger", fromlist=["ENV"]).ENV, a.ledger)
    try:
        return a.fn(a)
    except PermissionError as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:
        if type(exc).__name__ in ("LockedSplit",):
            print(f"REFUSED: {exc}", file=sys.stderr)
            return 2
        raise


if __name__ == "__main__":
    sys.exit(main())
