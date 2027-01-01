"""Evaluator-only strict GT comparison for the sealed R007-C real prediction."""
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from scripts.r007.judge import box, iou_box


def gt_by_name(gt_path):
    rows = json.loads(Path(gt_path).read_text(encoding="utf-8"))
    return {Path(r["page_info"]["image_path"].replace("\\", "/")).name: r for r in rows}


def raw_a_scope(row):
    attr = (row.get("page_info") or {}).get("page_attribute") or {}
    if attr.get("layout") != "single_column":
        return False
    labels = [d.get("category_type") for d in row.get("layout_dets") or [] if isinstance(d.get("category_type"), str)]
    return "text_block" in labels and set(labels) <= {"text_block"}


def strict_matches(pred, gt_objects):
    if not pred.get("take"):
        return False, "deferred"
    gt = [o for o in gt_objects if o.get("category_type") == "text_block" and not o.get("ignore")]
    other = [o for o in gt_objects if not o.get("ignore") and o.get("category_type") != "text_block"]
    if other:
        return False, "outside_scope_nonbody"
    blocks = pred.get("blocks") or []
    if not blocks:
        return False, "empty_take"
    if len(blocks) != len(gt):
        return False, "block_count"
    # Single-column body ordering: top-to-bottom (ties left-to-right).
    gt_sorted = sorted(gt, key=lambda o: (o.get("box") or [0, 0, 0, 0])[1], reverse=False)
    # GT boxes come from poly, not a precomputed box field.
    def gbox(o):
        poly = o.get("poly") or o.get("box")
        if poly and isinstance(poly[0], (dict, list)) and isinstance(poly[0], list) and len(poly[0]) >= 2:
            return box(poly)
        if isinstance(poly, list) and len(poly) == 4 and all(isinstance(x, (int, float)) for x in poly):
            return poly
        if isinstance(o.get("box"), list):
            return o["box"]
        return [0, 0, 0, 0]
    # Use normalized box helper over GT dets directly.
    gboxes = []
    for o in gt:
        pts = o.get("poly")
        if isinstance(pts, list) and len(pts) >= 3 and all(isinstance(p, (list, tuple)) and len(p) >= 2 for p in pts):
            b = box(pts)
        elif isinstance(pts, list) and len(pts) == 4 and all(isinstance(x, (int, float)) for x in pts):
            b = pts
        else:
            b = [0, 0, 0, 0]
        gboxes.append(b)
    order = sorted(range(len(gt)), key=lambda i: (gboxes[i][1], gboxes[i][0]))
    for k, gi in enumerate(order):
        pb = blocks[k]
        if pb.get("category") != "text_block" or pb.get("order") != k:
            return False, "category_or_order"
        if iou_box(box(pb["polygon"]), gboxes[gi]) < 0.85:
            return False, "iou_below_0.85"
    return True, "strict"


def evaluate(manifest, gt, predictions, splits):
    pred_by_uid = {p["id"]: p for p in predictions}
    out = Counter()
    reasons = Counter()
    sources_all, sources_take, sources_strict = set(), set(), set()
    by_split = {}
    for split in splits:
        by_split[split] = {"pages": 0, "take": 0, "strict_correct": 0, "outside_scope_accept": 0,
                           "wrong_accept_eligible": 0, "wrong_refusal_eligible": 0,
                           "correct_reject": 0, "eligible_raw_A": 0, "missing": 0}
    for row in manifest:
        split = row["split"]
        if split not in splits:
            continue
        src = row["group"]
        uid = row["uid"]
        gt_row = gt.get(row["name"])
        if gt_row is None:
            raise ValueError("GT missing for manifest page")
        p = pred_by_uid.get(uid)
        b = by_split[split]
        b["pages"] += 1
        sources_all.add(src)
        if p is None:
            b["missing"] += 1
            out["missing"] += 1
            continue
        eligible = raw_a_scope(gt_row)
        if eligible:
            b["eligible_raw_A"] += 1
            out["eligible_raw_A_pages"] += 1
        if p.get("take"):
            b["take"] += 1
            out["take_pages"] += 1
            sources_take.add(src)
            if not eligible:
                b["outside_scope_accept"] += 1
                out["outside_scope_accept"] += 1
            else:
                ok, why = strict_matches(p, gt_row.get("layout_dets") or [])
                if ok:
                    b["strict_correct"] += 1
                    out["strict_correct_pages"] += 1
                    sources_strict.add(src)
                else:
                    b["wrong_accept_eligible"] += 1
                    out["wrong_accept_eligible"] += 1
                    reasons["eligible:" + why] += 1
        else:
            if eligible:
                b["wrong_refusal_eligible"] += 1
                out["wrong_refusal_eligible"] += 1
            else:
                b["correct_reject"] += 1
                out["correct_reject"] += 1
    out["pages"] = sum(b["pages"] for b in by_split.values())
    out["sources"] = len(sources_all)
    out["sources_with_take"] = len(sources_take)
    out["sources_with_strict_success"] = len(sources_strict)
    out["take_rate"] = out["take_pages"] / out["pages"] if out["pages"] else None
    out["strict_success_rate_of_taken"] = out["strict_correct_pages"] / out["take_pages"] if out["take_pages"] else None
    out["strict_success_rate_of_all_pages"] = out["strict_correct_pages"] / out["pages"] if out["pages"] else None
    out["strict_success_rate_of_eligible"] = out["strict_correct_pages"] / out["eligible_raw_A_pages"] if out["eligible_raw_A_pages"] else None
    return {"views": by_split, "totals": dict(out), "reasons": dict(reasons)}


def read_jsonl(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--manifest", type=Path, required=True)
    ap.add_argument("--gt", type=Path, required=True)
    ap.add_argument("--predictions", type=Path, required=True)
    ap.add_argument("--view", choices=("Z", "Adapt", "HL", "X", "ALL"), required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    manifest = json.loads(a.manifest.read_text(encoding="utf-8"))
    splits = {"Z": {"Z"}, "Adapt": {"Adapt"}, "HL": {"H", "L"}, "X": {"X"}, "ALL": {"X", "Adapt", "Z", "H", "L"}}[a.view]
    result = evaluate(manifest, gt_by_name(a.gt), read_jsonl(a.predictions), splits)
    result["view"] = a.view
    result["prediction_sha256"] = __import__("hashlib").sha256(a.predictions.read_bytes()).hexdigest()
    result["manifest_source_count"] = len({r["group"] for r in manifest})
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print("wrote", a.out, "pages", result["totals"]["pages"], "take", result["totals"].get("take_pages"))


if __name__ == "__main__":
    main()
