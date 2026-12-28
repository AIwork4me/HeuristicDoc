"""Summarize the same page workload against both B0 and the accepted parent.

python -m scripts.r002_compare --baseline RUN [--parent RUN --candidate RUN] [--dev-gt DIR]
Only the separate scorer reads Markdown references. No automatic promotion.
"""
import argparse
import json
import math
from pathlib import Path
from statistics import mean, median

from scripts.r002_baseline import sha
from scripts.r002_memory import summarize
from scripts.scorecard import score, require


def read(path):
    return json.loads(path.read_bytes())


def lines(path):
    return [json.loads(row) for row in path.read_bytes().splitlines()]


def memory(root, run):
    info = run.get("memory", {})
    empty = dict(idle_mib=None, resident_mib=None, peak_mib=None,
                 peak_minus_idle_mib=None, warm_peak_mib=None)
    if info.get("status") != "completed":
        return empty, ["memory_unavailable"]
    source = root/"vram"/"samples.jsonl"
    require(info["scope"] == "adapter_dedicated_sampled" and
            info["samples_sha256"] == sha(source), "Changed memory evidence")
    rows = lines(source)
    recalculated = summarize(rows, 100)
    require(all(info.get(k) == v for k, v in recalculated.items()) and
            info["interval_ms"] == 100 and info["luid"] == run["device"]["luid"],
            "Different device, timing or memory evidence")
    begin, end = run["warm_ready_ns"], run["warm_end_ns"]
    require(info["active_first_wall_ns"] <= begin < end <= info["active_last_wall_ns"],
            "Sampler did not span the complete workload")
    resident = [r["dedicated_bytes"] for r in rows if begin-800_000_000 <= r["wall_ns"] < begin]
    warm = [r["dedicated_bytes"] for r in rows if begin <= r["wall_ns"] <= end]
    warnings = list(info["warnings"])
    if not warm or len(resident) < 3:
        warnings.append("insufficient_warm_window")
    if warnings:
        return empty, warnings
    mib = 2**20
    return dict(idle_mib=info["idle_median_bytes"]/mib, resident_mib=median(resident)/mib,
                peak_mib=info["peak_dedicated_bytes"]/mib,
                peak_minus_idle_mib=info["peak_delta_bytes"]/mib,
                warm_peak_mib=max(warm)/mib), []


def quality(root, scope, preds, gt):
    if scope == "dev":
        from heuristicdoc.dev import loss
        require(gt is not None and {p.name for p in gt.iterdir()} == set(preds),
                "Need one independently labeled UTF-8 Markdown per dev page")
        scores = []
        for name in preds:
            truth = (gt/name).read_text(encoding="utf-8-sig")
            require(truth.strip(), "Blank reference")
            result = (root/"md"/name).read_text(encoding="utf8")
            scores.append(100*(1-loss(truth, result)))
        return {"dev_md_similarity":mean(scores)}, scores, None
    require(gt is None, "Dev labels forbidden outside dev scope")
    if scope == "smoke":
        return {}, [], None
    require(scope == "official" and len(preds) == 1651, "Invalid evaluation scope")
    d = root/"scored"
    proof = score(d,root/"metrics.json")
    require(read(d/"predictions.json") == preds, "Score is for a different set of outputs")
    values = dict(proof["values"])
    values.setdefault("overall", proof["computed_overall"])
    require(len(values) == 6 and None not in values.values(), "Incomplete official profile")
    return values, [], read(d/"receipt.json")["image"]


def inspect(root, gt, expected):
    run = read(root/"run.json")
    cfg = run["protocol"]
    require(run["schema"] == "hd.pages.v1" and run["status"] == "recorded",
            "Failed/incomplete stage. Report it separately")
    require(expected is None or cfg == expected, "Changed cohort, order, machine or protocol")
    passes = cfg["passes"]
    require(passes >= (3 if cfg["scope"]=="dev" else 1) and len(cfg["images"]) >= 3,
            "Too few passes/pages")
    rows = lines(root/"pages.jsonl")
    timing = run["timing"]
    require(timing["failures"] == 0 and timing["attempts"] == len(rows) ==
            len(cfg["images"])*passes and timing["log_sha256"] == sha(root/"pages.jsonl"),
            "Changed or incomplete trial")
    speeds, predictions, changed = [], {}, set()
    for i, row in enumerate(rows):
        trial, index = divmod(i, len(cfg["images"]))
        name, digest = cfg["images"][index]
        require(row["trial"] == trial+1 and row["page"] == name and not row["error"]
                and row["image_sha256"] == digest and row["ms"] > 0 and math.isfinite(row["ms"]),
                "Unmatched page or invalid time")
        file = Path(name).stem+".md"
        dst = (root if trial == 0 else root/f"pass-{trial+1}")/"md"/file
        require(sha(dst) == row["md_sha256"], "Prediction changed")
        if predictions.setdefault(file,row["md_sha256"]) != row["md_sha256"]:
            changed.add(file)
        speeds.append(row["ms"])
    require(len(predictions) == len(cfg["images"]), "Duplicate pages")
    speeds.sort()
    val, pairs, evaluator = quality(root,cfg["scope"],predictions,gt)
    vram, flags = memory(root,run)
    seconds = timing["elapsed_s"]
    require(math.isfinite(seconds) and seconds*1000 >= sum(speeds)-1e-4, "Invalid wall time")
    values = dict(**val, **vram, cold_s=run["cold_first_output_s"], p50_ms=median(speeds),
                  p95_ms=speeds[math.ceil(len(speeds)*.95)-1], pages_s=len(speeds)/seconds)
    record = dict(stage=run["stage"], commit=run["commit"], pages=len(predictions), passes=passes,
                  failures=0, unstable_pages=len(changed), metrics=values, warnings=flags)
    return record, pairs, evaluator, cfg


def compare(baseline, parent=None, candidate=None, gt=None):
    require(candidate is not None or parent is None, "Parent requires candidate")
    base, b_scores, ev, cfg = inspect(baseline,gt,None)
    require(base["stage"]=="B0", "First row must be B0")
    result = dict(scope=cfg["scope"], evaluator=ev, status="needs_review", baseline=base)
    if candidate is None:
        return result
    prev, p_scores, evp, _ = inspect(parent,gt,cfg) if parent else (base,b_scores,ev,cfg)
    current, c_scores, evc, _ = inspect(candidate,gt,cfg)
    require(ev == evp == evc, "Different evaluator image")
    result.update(parent=prev, candidate=current)
    for key, ref, paired in (("vs_B0",base,b_scores),("vs_parent",prev,p_scores)):
        delta = {}
        for k,v in current["metrics"].items():
            old = ref["metrics"][k]
            delta[k] = None if old is None or v is None else v-old
        if paired:
            diff = [a-b for a,b in zip(c_scores,paired,strict=True)]
            delta["dev_pages"] = dict(improved=sum(d>0 for d in diff),
                                      worse=sum(d<0 for d in diff), tied=diff.count(0))
        result[key] = delta
    return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--baseline",type=Path,required=True)
    p.add_argument("--parent",type=Path)
    p.add_argument("--candidate",type=Path)
    p.add_argument("--dev-gt",type=Path)
    p.add_argument("--out",type=Path)
    args = p.parse_args()
    result = compare(args.baseline,args.parent,args.candidate,args.dev_gt)
    text = json.dumps(result,indent=2,allow_nan=False)
    if args.out:
        with args.out.open("x",encoding="utf8") as dst:
            dst.write(text+"\n")
    print(text)
