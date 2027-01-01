"""D stage private judge: score sealed arms on the frozen geometric reference."""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import sys

from .common import read_jsonl, text_ok, write_json

VIEWS = {"Z": ("Z",), "Adapt": ("Adapt",), "H": ("H",), "L": ("L",),
         "X": ("X",), "DISC": ("Z", "Adapt"), "HL": ("H", "L"),
         "MAIN": ("Z", "Adapt", "H", "L"),
         "ALL": ("Z", "Adapt", "H", "L", "X")}


def decisions(teacher, pred, arm, producer):
    t = teacher[pred["slot"]]
    p = pred["arms"][arm]
    if p["state"] == "accept":
        return ({"state": "accept", "producer": producer, "text": p["text"]}
                if text_ok(p.get("text")) else
                {"state": "error", "producer": None, "text": None})
    if p["state"] == "error":
        return {"state": "error", "producer": None, "text": None}
    return {"state": "abstain", "producer": None, "text": None}


def build_arms(teacher, preds, rm_arm="RM", m_arm="M"):
    arms = {"T": [], "R": [], "M": [], "RM": []}
    for slot, pred in preds.items():
        t = teacher[slot]
        if t["state"] == "accept" and text_ok(t.get("text")):
            arms["T"].append({"slot": slot, "page": pred["page"], "source": pred["source"],
                              "state": "accept", "producer": "T", "text": t["text"]})
        else:
            arms["T"].append({"slot": slot, "page": pred["page"], "source": pred["source"],
                              "state": "error", "producer": None, "text": None})
        arms["R"].append({"slot": slot, "page": pred["page"], "source": pred["source"],
                          "state": "abstain", "producer": None, "text": None})
        for key, route, producer in (("M", m_arm, "M"), ("RM", rm_arm, "RM")):
            arms[key].append({"slot": slot, "page": pred["page"], "source": pred["source"],
                              **decisions(teacher, pred, route, producer)})
    return arms


def score_view(quality, work, refs, teacher, preds, names, strata_name="group"):
    subset = {r["slot"] for r in work if r["group"] in names}
    qrows = [r for r in refs if r["slot"] in subset and r["reference_state"] == "accept"]
    if not qrows:
        return None
    manifest = [{"slot": r["slot"], "page": r["page"], "source": r["source"]} for r in qrows]
    qrefs = [{"slot": r["slot"], "page": r["page"], "source": r["source"], "gt": r["gt"]}
             for r in qrows]
    qpreds = {r["slot"]: preds[r["slot"]] for r in qrows}
    arms = build_arms(teacher, qpreds)
    strata = {r["source"]: r[strata_name] for r in qrows}
    result = quality.score(manifest, qrefs, arms, strata=strata, draws=2000, seed=20270101)
    open_arms = build_arms(teacher, qpreds, rm_arm="RM_open")
    ms_arms = build_arms(teacher, qpreds, m_arm="M_split")
    result["RM_open"] = quality.score(manifest, qrefs, open_arms, strata=strata,
                                      draws=2000, seed=20270101)["arms"]["RM"]
    result["M_split"] = quality.score(manifest, qrefs, ms_arms, strata=strata,
                                      draws=2000, seed=20270101)["arms"]["M"]
    # Coverage denominators for the full C5 view, not just Q.
    full = [r for r in work if r["group"] in names]
    counts = {"N": len(full), "Q": len(qrows),
              "Q_sources": len({r["source"] for r in qrows}),
              "N_pages": len({r["page"] for r in full})}
    for label, route in (("T", None), ("R", "R"), ("M", "M"),
                         ("RM", "RM"), ("RM_open", "RM_open"),
                         ("M_split", "M_split")):
        if route is None:
            accepts = [r for r in full if teacher[r["slot"]]["state"] == "accept"
                       and text_ok(teacher[r["slot"]].get("text"))]
        else:
            accepts = [r for r in full if preds[r["slot"]]["arms"][route]["state"] == "accept"]
        q_accept = [r for r in accepts if r["slot"] in {x["slot"] for x in qrows}]
        counts[label] = {"A": len(accepts), "A_q": len(q_accept)}
    return {"counts": counts, "quality": result}


def run(work_path, reference_path, teacher_path, predictions_path, out):
    work = read_jsonl(work_path)
    refs = read_jsonl(reference_path)
    teacher = {r["slot"]: r for r in read_jsonl(teacher_path)}
    preds = {r["slot"]: r for r in read_jsonl(predictions_path)}
    if len(work) != 4887 or len(refs) != 4887 or len(teacher) != 4887 or len(preds) != 4887:
        raise ValueError("sealed C5 table sizes differ")
    support = Path(__file__).resolve().parents[2] / "task" / "R009" / "support"
    if str(support) not in sys.path:
        sys.path.insert(0, str(support))
    import quality
    views = {}
    for name, groups in VIEWS.items():
        views[name] = score_view(quality, work, refs, teacher, preds, groups)
    report = {"schema": "hd.r009.evaluate.v1", "versions": sorted({r["version"] for r in preds.values()}),
              "slots": len(work), "reference_accept": sum(r["reference_state"] == "accept" for r in refs),
              "views": views}
    write_json(out, report)
    return report


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--work", type=Path, required=True)
    p.add_argument("--reference", type=Path, required=True)
    p.add_argument("--teacher", type=Path, required=True)
    p.add_argument("--predictions", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args(argv)
    try:
        rep = run(a.work, a.reference, a.teacher, a.predictions, a.out)
        print("R009_EVALUATE", {k: (v["counts"] if v else None) for k, v in rep["views"].items()})
        return 0
    except Exception as exc:
        print("R009_EVALUATE_STOP", type(exc).__name__, str(exc)[:500], file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
