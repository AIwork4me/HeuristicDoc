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


LABEL_MAP = {
    "text": "text_block", "paragraph_title": "title", "doc_title": "title", "title": "title",
    "page_number": "page_number", "number": "page_number", "header": "header", "footer": "footer",
    "table": "table", "display_formula": "display_formula", "formula": "display_formula",
    "image": "image", "figure": "image", "chart": "chart", "seal": "seal",
}


def map_label(label):
    return LABEL_MAP.get(label, "other:" + str(label))


def teacher_metrics(truth, teacher):
    t_by_id = {t["id"]: t for t in teacher}
    out = {"pages": 0, "pages_with_boxes": 0, "raw_boxes": 0, "mapped_label_counts": {},
           "gt_blocks": 0, "matched_gt_blocks": 0, "extra_teacher_boxes": 0,
           "teacher_order_exact_pages": 0, "positive_pages": 0, "positive_teacher_strict_pages": 0}
    labels = {}
    missing = 0
    for rec in truth:
        t = t_by_id.get(rec["id"])
        out["pages"] += 1
        if t is None:
            missing += 1
            continue
        boxes = []
        for b in t.get("boxes") or []:
            mapped = map_label(b.get("label"))
            labels[mapped] = labels.get(mapped, 0) + 1
            boxes.append({"class": mapped, "box": b.get("coordinate"), "order": b.get("order")})
        out["raw_boxes"] += len(boxes)
        if boxes:
            out["pages_with_boxes"] += 1
        gt = [{"class": o.get("category_type"), "box": o.get("box")} for o in rec.get("objects", []) if not o.get("ignore")]
        out["gt_blocks"] += len(gt)
        used = set()
        matched_gt = 0
        for g in gt:
            best = None
            best_iou = 0.0
            for i, b in enumerate(boxes):
                if i in used or b["class"] != g["class"]:
                    continue
                iou = iou_box(g.get("box"), b.get("box"))
                if iou > best_iou:
                    best_iou, best = iou, i
            if best is not None and best_iou >= 0.5:
                used.add(best)
                matched_gt += 1
        out["matched_gt_blocks"] += matched_gt
        out["extra_teacher_boxes"] += max(0, len(boxes) - len(used))
        # Order only when every GT block is uniquely matched and no extra box exists.
        strict = (matched_gt == len(gt) and len(boxes) == len(used))
        if strict:
            # Compare GT/teacher classes in their reading order (GT is generated top-to-bottom;
            # teacher order field is the model's order).
            gt_seq = [g["class"] for g in sorted(gt, key=lambda z: (z["box"][1], z["box"][0]))]
            te_seq = [boxes[i]["class"] for i in sorted(used, key=lambda j: (boxes[j].get("order") if boxes[j].get("order") is not None else 10**9, j))]
            if gt_seq == te_seq:
                out["teacher_order_exact_pages"] += 1
        if rec.get("expected_take"):
            out["positive_pages"] += 1
            if strict:
                gt_seq = [g["class"] for g in sorted(gt, key=lambda z: (z["box"][1], z["box"][0]))]
                te_seq = [boxes[i]["class"] for i in sorted(used, key=lambda j: (boxes[j].get("order") if boxes[j].get("order") is not None else 10**9, j))]
                if gt_seq == te_seq:
                    out["positive_teacher_strict_pages"] += 1
    out["mapped_label_counts"] = dict(sorted(labels.items()))
    out["missing_teacher_pages"] = missing
    out["block_match_iou_0_50_recall"] = out["matched_gt_blocks"] / out["gt_blocks"] if out["gt_blocks"] else None
    out["block_match_iou_0_50_precision"] = out["matched_gt_blocks"] / out["raw_boxes"] if out["raw_boxes"] else None
    out["positive_teacher_strict_rate"] = out["positive_teacher_strict_pages"] / out["positive_pages"] if out["positive_pages"] else None
    return out
