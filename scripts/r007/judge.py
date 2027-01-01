"""Evaluator-only strict metrics for R007 synthetic trials."""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path


def box(poly):
    xs = [float(p[0]) for p in poly]
    ys = [float(p[1]) for p in poly]
    return [min(xs), min(ys), max(xs), max(ys)]


def iou_box(a, b):
    x0, y0 = max(a[0], b[0]), max(a[1], b[1])
    x1, y1 = min(a[2], b[2]), min(a[3], b[3])
    if x1 <= x0 or y1 <= y0:
        return 0.0
    inter = (x1 - x0) * (y1 - y0)
    aa = max(0.0, (a[2] - a[0]) * (a[3] - a[1]))
    bb = max(0.0, (b[2] - b[0]) * (b[3] - b[1]))
    return inter / (aa + bb - inter) if aa + bb - inter > 0 else 0.0


def strict_page(pred, truth_objects):
    if not pred.get("take"):
        return False, "deferred"
    gt = [o for o in truth_objects if o.get("category_type") == "text_block" and not o.get("ignore")]
    other = [o for o in truth_objects if not o.get("ignore") and o.get("category_type") != "text_block"]
    if other:
        return False, "took_page_outside_scope"
    blocks = pred.get("blocks") or []
    if len(blocks) != len(gt):
        return False, f"block_count:{len(blocks)}!={len(gt)}"
    for i, (pb, g) in enumerate(zip(blocks, gt)):
        if pb.get("category") != "text_block" or pb.get("order") != i:
            return False, "category_or_order"
        if iou_box(box(pb["polygon"]), g["box"]) < 0.85:
            return False, "iou_below_0.85"
    return True, "strict"


def evaluate(truth, predictions):
    pred_by_id = {p["id"]: p for p in predictions}
    if len(pred_by_id) != len(predictions):
        raise ValueError("duplicate prediction ids")
    out = Counter()
    reasons = Counter()
    per_page = {}
    sources_all, sources_taken, sources_success = set(), set(), set()
    for t in truth:
        pid = t["id"]
        src = t["source"]
        sources_all.add(src)
        p = pred_by_id.get(pid)
        if p is None:
            out["missing_predictions"] += 1
            per_page[pid] = {"state": "missing"}
            continue
        if p.get("take"):
            sources_taken.add(src)
        pos = bool(t["expected_take"])
        if pos:
            out["positive_pages"] += 1
            if not p.get("take"):
                out["positive_wrongly_refused"] += 1
                per_page[pid] = {"state": "wrong_refusal", "reason": p.get("reason")}
            else:
                out["positive_taken"] += 1
                ok, why = strict_page(p, t["objects"])
                if ok:
                    out["positive_strict_correct"] += 1
                    sources_success.add(src)
                    per_page[pid] = {"state": "strict_correct"}
                else:
                    out["positive_wrong_accept"] += 1
                    reasons["positive:" + why] += 1
                    per_page[pid] = {"state": "wrong_accept", "reason": why}
        else:
            out["negative_pages"] += 1
            if p.get("take"):
                out["negative_bad_accept"] += 1
                reasons["negative:taken:" + str(t.get("kind"))] += 1
                per_page[pid] = {"state": "bad_accept"}
            else:
                out["negative_correct_reject"] += 1
                per_page[pid] = {"state": "correct_reject"}
    np_ = out["positive_pages"]
    nt = out["positive_taken"]
    real_sources = len(sources_all)
    return {
        "pages": len(truth), "sources": real_sources,
        "positive_pages": np_, "negative_pages": out["negative_pages"],
        "positive_strict_correct": out["positive_strict_correct"],
        "positive_taken": nt,
        "positive_wrong_accept": out["positive_wrong_accept"],
        "positive_wrongly_refused": out["positive_wrongly_refused"],
        "negative_bad_accept": out["negative_bad_accept"],
        "negative_correct_reject": out["negative_correct_reject"],
        "missing_predictions": out["missing_predictions"],
        "strict_success_rate_of_taken_positive": (out["positive_strict_correct"] / nt) if nt else None,
        "strict_success_rate_of_all_pages": out["positive_strict_correct"] / len(truth) if truth else None,
        "sources_with_strict_success": len(sources_success),
        "reasons": dict(reasons), "per_page": per_page,
    }


def read_jsonl(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]
