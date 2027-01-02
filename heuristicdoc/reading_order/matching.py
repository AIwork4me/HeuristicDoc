"""Order-independent geometric matching between detection boxes and GT boxes."""
from __future__ import annotations

from typing import Sequence


def iou(box, other):
    ix0, iy0 = max(box[0], other[0]), max(box[1], other[1])
    ix1, iy1 = min(box[2], other[2]), min(box[3], other[3])
    inter = max(0.0, ix1 - ix0) * max(0.0, iy1 - iy0)
    area = max(0.0, box[2] - box[0]) * max(0.0, box[3] - box[1])
    otherarea = max(0.0, other[2] - other[0]) * max(0.0, other[3] - other[1])
    return inter / (area + otherarea - inter) if inter else 0.0


def match_boxes(candidates: Sequence[dict], gt_regions: Sequence[dict], *,
                min_iou: float = 0.5):
    """Maximum-IoU one-to-one matching, independent of any reading order.

    ``candidates`` and ``gt_regions`` need unique ``id`` and bbox fields. The
    returned mapping uses candidate ids to GT ids only; no order field is read.
    """
    if not candidates or not gt_regions:
        return {"mapping": {}, "matches": [], "unmatched_candidates": [c["id"] for c in candidates],
                "unmatched_gt": [g["id"] for g in gt_regions], "min_iou": min_iou}
    try:
        from scipy.optimize import linear_sum_assignment
    except Exception as exc:  # pragma: no cover - scipy is a declared dependency
        raise RuntimeError("scipy is required for deterministic geometric matching") from exc
    matrix = [
        [
            iou((float(c["x0"]), float(c["y0"]), float(c["x1"]), float(c["y1"])),
                (float(g["x0"]), float(g["y0"]), float(g["x1"]), float(g["y1"])))
            for g in gt_regions
        ]
        for c in candidates
    ]
    # Hungarian minimises cost; maximise IoU with a large finite offset.
    costs = [[1.0 - value for value in row] for row in matrix]
    rows, cols = linear_sum_assignment(costs)
    mapping, matches = {}, []
    used_gt = set()
    for i, j in zip(rows.tolist(), cols.tolist()):
        value = matrix[i][j]
        if value >= min_iou:
            cid, gid = str(candidates[i]["id"]), str(gt_regions[j]["id"])
            mapping[cid] = gid
            used_gt.add(gid)
            matches.append({"candidate": cid, "gt": gid, "iou": value})
    return {
        "mapping": mapping, "matches": matches,
        "unmatched_candidates": [c["id"] for c in candidates if str(c["id"]) not in mapping],
        "unmatched_gt": [g["id"] for g in gt_regions if str(g["id"]) not in used_gt],
        "min_iou": min_iou,
    }
