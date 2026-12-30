"""R004 · build reports/r004/results.json from the artefacts of the round (counts and digests only).

Reads: the three simulator manifests and their QC reports, the self-made experiment, the ledger
status, the check on the sealed capture (optional when the budget allowed no new call), the
historical public-page diagnostics, and the pre-registration / candidate files. Writes the
required top-level fields ``base_sha``, ``measured_sha``, ``status``, ``budget`` and ``decision``
plus environment, stage SHAs, splits, quality, E0–E4, cost, counterexamples, tests and digests.
Unknown quantities are null; never NaN.
"""
from __future__ import annotations

import argparse
import json
import platform
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _j(path):
    return json.loads(Path(path).read_text(encoding="utf8")) if Path(path).is_file() else None


def _git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, encoding="utf8").strip()


def _slim_check(check):
    """Keep counts, buckets, E4 diagnosis, shift and cost; drop per-page expected/got values and
    error detail so no per-page prediction or ground-truth text travels in results.json."""
    if not check:
        return check
    out = dict(check)
    pages = {}
    for stem, r in (check.get("pages") or {}).items():
        if "E0" not in r:
            pages[stem] = {"status": r.get("status")}
            continue
        pages[stem] = {"category": r["category"], "variant": r["variant"], "cold": r.get("cold"),
                       "E0": {"all_correct": r["E0"]["all_correct"], "status": r["E0"]["status"], "counts": r["E0"]["counts"], "raw_text": r["E0"].get("raw_text")},
                       "E1": {"all_correct": r["E1"]["all_correct"], "counts": r["E1"]["counts"], "moved": r["E1"].get("e1_moved"), "pairs": r["E1"].get("e1_pairs")},
                       "E2": {"all_correct": r["E2"]["all_correct"], "counts": r["E2"]["counts"], "replaced": r["E2"].get("e2_replaced")},
                       "E3": {"all_correct": r["E3"]["all_correct"], "counts": r["E3"]["counts"], "moved": r["E3_moved"],
                              "guard": r["E3_guard"], "bytes_changed": r["bytes_changed_E3"], "semantics_changed": r["semantics_changed_E3"]},
                       "E4": {k: v for k, v in r["E4"].items() if k != "missing"}}
    out["pages"] = pages
    out["cost"]["per_class"] = {k: v for k, v in out["cost"]["per_class"].items() if v["unique_regions"]}
    return out


def _count(rows, split, variant=None):
    return sum(1 for r in rows if r["split"] == split and (variant is None or r["variant"] == variant))


def main(a):
    sys.path.insert(0, str(ROOT))
    from scripts.r004 import ledger as L
    sim_rows = []
    for sp in ("smoke", "dev", "reserve"):
        m = _j(a.sim / f"manifest-{sp}.json")
        if m:
            sim_rows += m["rows"]
    qc = {sp: _j(a.runs / f"qc-{sp}.json") for sp in ("smoke", "dev", "reserve")}
    selfmade = {"D2,D3": _j(a.runs / "selfmade-p1.json"), "D4": _j(a.runs / "selfmade-p1-d4.json")}
    check = _j(a.capture / "check.json") if a.capture else None
    hist = _j(a.historical / "historical.json") if a.historical else None
    prereg = _j(ROOT / "config/r004/prereg.json")
    candidate = _j(ROOT / "config/r004/candidate.json")
    budget = dict.fromkeys(("prior_dev_attempts", "new_dev_attempts", "official_attempts", "reserve_attempts",
                            "extra_warmup_attempts", "smoke_attempts"), 0)
    budget.update(failed=0, refused=0, remaining=12, reused=0, anomalies=None, ledger=None, prior_unknown=False)
    if a.ledger:
        conn = L.open_ledger(a.ledger)
        try:
            st = L.status(conn)
        finally:
            conn.close()
        budget.update(prior_dev_attempts=st["prior_dev_attempts"], new_dev_attempts=st["new_dev_attempts"],
                      official_attempts=st["official_attempts"], reserve_attempts=st["reserve_attempts"],
                      extra_warmup_attempts=st["extra_warmup_attempts"], smoke_attempts=st["smoke_attempts"],
                      failed=st["failed"], refused=sum(st["refused"].values()), refusals_by_kind=st["refused"],
                      remaining=st["remaining"], reserved_unsettled=st["reserved_unsettled"], anomalies=st["anomalies"],
                      ledger={"kind": "sqlite", "location": "one authoritative ledger per controlled experiment root, outside every Git worktree (path bound through $HD_LEDGER)",
                              "slots_sha256": st["slots_sha256"], "basename": Path(a.ledger).name},
                      r003_history=st["r003_history"])
    else:
        budget["prior_dev_attempts"] = None
    # ---- decision
    e03 = check["buckets"] if check else {}
    right_to_wrong = sum(b["E0_to_E3"]["right_to_wrong"] for b in e03.values()) if e03 else 0
    wrong_to_right = sum(b["E0_to_E3"]["wrong_to_right"] for b in e03.values()) if e03 else 0
    unchanged = sum(b["E0_to_E3"]["unchanged"] for b in e03.values()) if e03 else 0
    synthetic_only = bool(check) and wrong_to_right == 0 and right_to_wrong == 0
    budget_ok = budget["prior_dev_attempts"] is not None and budget["official_attempts"] == 0 and budget["reserve_attempts"] == 0 and budget["extra_warmup_attempts"] == 0 and budget["smoke_attempts"] == 0
    if (not budget_ok) or right_to_wrong > 0 or synthetic_only or not check:
        decision = {"action": "HOLD", "module": None}
    else:
        decision = {"action": "PROPOSE_R005", "module": "reading-order reassembly (column-aware post-merge block ordering)"}
    status = a.status
    # ---- splits and quality
    splits = {}
    for sp, (plan, srcs, variants) in {"smoke": (12, 1, ["orig", "pad_left_10pct"]), "dev": (120, 4, None), "reserve": (120, 4, None)}.items():
        rows = [r for r in sim_rows if r["split"] == sp]
        q = qc[sp] or {}
        splits[sp] = {"planned": plan, "generated": len(rows), "families": sorted({r["source"] for r in rows}), "categories": sorted({r["category"] for r in rows}),
                      "variants": sorted({r["variant"] for r in rows}),
                      "qc": {"annotations_checked": q.get("annotations_checked"), "problem_pages": q.get("problem_pages"),
                             "same_pixels_conflicting_gt": len((q.get("cross_set") or {}).get("same_pixels_conflicting_gt", [])),
                             "near_duplicate_across_splits": len((q.get("cross_set") or {}).get("near_duplicate_across_splits", [])),
                             "duplicate_content": len((q.get("cross_set") or {}).get("duplicate_content", [])),
                             "independence": q.get("independence")},
                      "regen_identical": _j(a.runs / "regen.json") if sp == "smoke" else None}
    out = {
        "task": "R004", "schema": "hd.r004.results.v1", "base_sha": a.base, "measured_sha": a.measured, "status": status,
        "budget": budget, "decision": decision,
        "decision_basis": {"check_pairs_right_to_wrong": right_to_wrong, "check_pairs_wrong_to_right": wrong_to_right, "check_pairs_unchanged": unchanged,
                           "synthetic_only_gain": synthetic_only, "budget_ok": budget_ok, "check_available": bool(check)},
        "stages": {"p1_freeze": a.p1_freeze, "candidate_lock": a.candidate_lock, "measured": a.measured,
                   "git_head": _git("rev-parse", "HEAD"), "code_commits_since_base": int(_git("rev-list", "--count", f"{a.base}..HEAD"))},
        "environment": {"os": platform.platform(), "python": platform.python_version(), "pillow": __import__("PIL").__version__,
                        "numpy": __import__("numpy").__version__, "font": "msyh.ttc (sha256 recorded per page)",
                        "gpu": (check or {}).get("E0") and (check.get("run_commit") and "RX 7900 XTX (LUID-selected, see capture run.json)") or None},
        "prereg": prereg, "candidate": candidate,
        "splits": splits,
        "selfmade": selfmade,
        "check": _slim_check(check), "historical": hist,
        "disclosure": a.disclosure or None,
    }
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(out, ensure_ascii=False, indent=1, allow_nan=False) + "\n", encoding="utf8")
    print(json.dumps({"status": status, "decision": decision, "budget": {k: v for k, v in budget.items() if not isinstance(v, (dict, list))}}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sim", type=Path, required=True); ap.add_argument("--runs", type=Path, required=True); ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--base", required=True); ap.add_argument("--measured", required=True); ap.add_argument("--status", required=True)
    ap.add_argument("--p1-freeze", required=True); ap.add_argument("--candidate-lock", required=True)
    ap.add_argument("--ledger", type=Path); ap.add_argument("--capture", type=Path); ap.add_argument("--historical", type=Path); ap.add_argument("--disclosure", default="")
    sys.exit(main(ap.parse_args()))
