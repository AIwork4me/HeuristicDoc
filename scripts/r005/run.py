"""R005 · run an algorithm over a split and judge the predictions — never in the same process step.

``run``  reads images + inputs only (the algorithm side) and writes predictions (OTSL) plus the
         algorithm's own decision record and timing per sample.
``judge`` reads the predictions and the judge-side ground truth and writes the metrics.
"""
from __future__ import annotations

import json
import time
import tracemalloc
from collections import Counter
from pathlib import Path

from PIL import Image

from scripts.r005 import dataset, faults, judge as J, otsl, pixels, repair

ROOT = Path(__file__).resolve().parents[2]


def run_one(alg, image_path, otsl_text, params=None):
    """(dense prediction, decision, ms) for one sample. The algorithm gets the image and the OTSL only."""
    img = Image.open(image_path)
    parsed = otsl.from_otsl(otsl_text)
    M = J.dense_from_cells([c for row in parsed["grid"] for c in row], parsed["n_rows"], parsed["n_cols"])
    ctx = pixels.analyse(img, target_rows=len(M))
    t0 = time.perf_counter()
    N, dec = repair.ALGORITHMS[alg](M, ctx, params)
    ms = (time.perf_counter() - t0) * 1000.0
    return N, dec, ms, ctx


def run(alg, split_dir, out, unlock=None, params=None, log=print):
    split_dir = Path(split_dir)
    inputs = dataset.load_inputs(split_dir, unlock=unlock)
    rows = []
    t_all = time.perf_counter()
    tracemalloc.start()
    peak = 0
    for sid, img_path, otsl_text in inputs:
        t0 = time.perf_counter()
        N, dec, ms_alg, ctx = run_one(alg, img_path, otsl_text, params)
        ms_total = (time.perf_counter() - t0) * 1000.0
        _, cur = tracemalloc.get_traced_memory()
        peak = max(peak, cur)
        rows.append({"id": sid, "otsl": otsl.to_otsl(faults.anchors(N)),
                     "changed": dec.get("changed", False), "abstain": dec.get("abstain"), "actions": dec.get("actions", []),
                     "ms_algorithm": round(ms_alg, 3), "ms_total": round(ms_total, 3),
                     "ctx": {"ruled": ctx["ruled"], "bands": len(ctx["bands"]), "size": list(ctx["size"]), "h_rules": len(ctx["h_rules"])}})
    tracemalloc.stop()
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    res = {"schema": "hd.r005.run.v1", "algorithm": alg, "params": params or {}, "split_dir": str(split_dir), "n": len(rows),
           "wall_s": round(time.perf_counter() - t_all, 2), "peak_ram_mib": round(peak / (1 << 20), 1), "rows": rows}
    out.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf8")
    log(json.dumps({"algorithm": alg, "n": len(rows), "wall_s": res["wall_s"], "peak_ram_mib": res["peak_ram_mib"],
                    "changed": sum(1 for r in rows if r["changed"]), "abstained": sum(1 for r in rows if r["abstain"])}))
    return res


def judge(run_file, split_dir, out, log=print):
    """Join the predictions with the judge-side ground truth and aggregate."""
    split_dir = Path(split_dir)
    run_res = json.loads(Path(run_file).read_text(encoding="utf8"))
    alg = run_res["algorithm"]
    man = json.loads((split_dir / "judge" / "manifest.json").read_text(encoding="utf8"))
    meta = {r["id"]: r for r in man["rows"]}
    records = []
    for row in run_res["rows"]:
        sid = row["id"]
        gt = json.loads((split_dir / "judge" / f"{sid}.json").read_text(encoding="utf8"))
        M_gt = J.dense_from_grid(otsl.from_otsl(otsl.to_otsl(gt["grid"]))["grid"])
        M_in = J.dense_from_grid(otsl.from_otsl(gt["recognized_otsl"])["grid"])
        M_pred = J.dense_from_grid(otsl.from_otsl(row["otsl"])["grid"])
        rec = J.judge_one(M_in, M_pred, M_gt, gt["header_rows"], gt["header_paths"],
                          decision={"changed": row["changed"], "abstain": row["abstain"], "actions": row["actions"]})
        m = meta[sid]
        rec.update({"id": sid, "template": m["template"], "variant": m["variant"], "faults": m["faults"], "lang": m["lang"],
                    "ms_total": row["ms_total"], "ms_algorithm": row["ms_algorithm"], "abstain": row["abstain"],
                    "input_rows": J.shape(M_in)[0], "input_cols": J.shape(M_in)[1], "pred_rows": J.shape(M_pred)[0], "pred_cols": J.shape(M_pred)[1]})
        records.append(rec)
    def pct(vals, q):
        vals = sorted(vals)
        if not vals:
            return None
        k = max(0, min(len(vals) - 1, int(round(q * (len(vals) - 1)))))
        return vals[k]
    times = [r["ms_total"] for r in records]
    overall = J.aggregate(records)
    overall.update({"ms_p50": round(pct(times, 0.5), 3), "ms_p95": round(pct(times, 0.95), 3), "ms_max": round(max(times), 3),
                    "peak_ram_mib": run_res["peak_ram_mib"], "wall_s": run_res["wall_s"], "new_model_calls": 0})
    res = {"schema": "hd.r005.judge.v1", "algorithm": alg, "run_file": str(run_file), "split_dir": str(split_dir),
           "overall": overall, "by_template": J.aggregate(records, key=lambda r: r["template"]),
           "by_fault": J.aggregate(records, key=lambda r: "+".join(r["faults"]) or "clean"),
           "by_variant": J.aggregate(records, key=lambda r: r["variant"]), "by_lang": J.aggregate(records, key=lambda r: r["lang"]),
           "abstain_reasons": dict(Counter((r["abstain"] or "").split(":")[0] for r in records if r["abstain"]).most_common()),
           "records": records}
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str), encoding="utf8")
    o = overall
    log(json.dumps({"algorithm": alg, "n": o["n"], "structure_exact": o["structure_exact"], "input_exact": o["input_exact"],
                    "buckets": o["buckets"], "abstained": o["abstained"], "ms_p50": o["ms_p50"], "ms_p95": o["ms_p95"],
                    "peak_ram_mib": o["peak_ram_mib"]}, ensure_ascii=False))
    return res
