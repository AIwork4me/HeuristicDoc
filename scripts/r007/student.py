"""R007 pixel-only layout student. It never reads GT, source names or V4 outputs."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image


def _bands(active):
    out = []
    start = None
    for i, flag in enumerate(active):
        if flag and start is None:
            start = i
        elif not flag and start is not None:
            out.append((start, i))
            start = None
    if start is not None:
        out.append((start, len(active)))
    return out


def _poly(x0, y0, x1, y1):
    return [[float(x0), float(y0)], [float(x1), float(y0)], [float(x1), float(y1)], [float(x0), float(y1)]]


def _median(values):
    return float(np.median(values)) if values else 0.0


@dataclass
class Analysis:
    image_size: tuple
    ink: np.ndarray
    bands: list
    line_rows: list
    blocks: list
    features: dict


def analyse(image, gray_threshold=230):
    if isinstance(image, (str, Path)):
        image = Image.open(image).convert("RGB")
    else:
        image = image.convert("RGB")
    W, H = image.size
    gray = np.asarray(image.convert("L"), dtype=np.uint8)
    ink = gray < gray_threshold
    row_counts = ink.sum(axis=1)
    row_active = row_counts >= max(2, int(W * 0.0015))
    raw_bands = _bands(row_active)
    min_band = max(2, int(H * 0.002))
    bands = [(y0, y1) for y0, y1 in raw_bands if (y1 - y0) >= 1]
    line_rows = []
    for y0, y1 in bands:
        cols = np.where(ink[y0:y1].any(axis=0))[0]
        if len(cols) == 0:
            continue
        line_rows.append((y0, y1, int(cols[0]), int(cols[-1]), int(cols[-1] - cols[0] + 1)))
    heights = [y1 - y0 for y0, y1, *_ in line_rows]
    gaps = [line_rows[i + 1][0] - line_rows[i][1] for i in range(len(line_rows) - 1)]
    med_h = _median(heights)
    med_gap = _median([g for g in gaps if g >= 0])
    blocks = []
    if line_rows:
        start = 0
        for i in range(1, len(line_rows) + 1):
            split = i == len(line_rows)
            if not split:
                gap = line_rows[i][0] - line_rows[i - 1][1]
                split = (med_gap > 0 and gap > 1.8 * med_gap) or (med_gap == 0 and gap > max(8, med_h * 0.4))
            if split:
                part = line_rows[start:i]
                if part:
                    x0 = min(p[2] for p in part)
                    y0 = min(p[0] for p in part)
                    x1 = max(p[3] for p in part)
                    y1 = max(p[1] for p in part)
                    blocks.append({"polygon": _poly(x0, y0, x1, y1),
                                   "bbox": [x0, y0, x1, y1], "category": "text_block",
                                   "order": len(blocks), "lines": len(part),
                                   "x0": x0, "x1": x1, "y0": y0, "y1": y1})
                start = i
    total_ink = int(ink.sum())
    covered = np.zeros_like(ink, dtype=bool)
    for b in blocks:
        x0, y0, x1, y1 = b["bbox"]
        covered[y0:y1 + 1, x0:x1 + 1] = True
    uncovered = int((ink & ~covered).sum())
    col_occ = ink.any(axis=0)
    zero_cols = np.where(~col_occ)[0]
    raw_gaps = _bands(~col_occ)
    internal_gaps = [(a, b) for a, b in raw_gaps if a > 0 and b < W]
    # Only gaps with ink on both sides and enough width are structural separators.
    big_gaps = [(a, b) for a, b in internal_gaps if (b - a) >= max(8, int(W * 0.025))]
    left_edges = [p[2] for p in line_rows]
    right_edges = [p[3] for p in line_rows]
    med_left = _median(left_edges)
    med_right = _median(right_edges)
    features = {
        "width": W, "height": H, "line_count": len(line_rows), "block_count": len(blocks),
        "median_line_height": med_h, "max_line_height": max(heights) if heights else None,
        "median_gap": med_gap, "max_gap": max(gaps) if gaps else None,
        "total_ink": total_ink, "uncovered_ink": uncovered,
        "ink_density": total_ink / float(W * H),
        "big_vertical_gaps": len(big_gaps), "big_vertical_gap_widths": [b - a for a, b in big_gaps],
        "median_left": med_left, "median_right": med_right,
        "left_range": (max(left_edges) - min(left_edges)) if left_edges else 0,
        "right_range": (max(right_edges) - min(right_edges)) if right_edges else 0,
        "first_rel_height": (heights[0] / med_h) if heights and med_h else None,
        "last_rel_height": (heights[-1] / med_h) if heights and med_h else None,
        "first_gap": gaps[0] if gaps else None,
        "last_gap": gaps[-1] if gaps else None,
        "bands": [[int(a), int(b)] for a, b in bands],
        "line_rows": [[int(a), int(b), int(c), int(d), int(e)] for a, b, c, d, e in line_rows],
        "block_rows": [[b["x0"], b["y0"], b["x1"], b["y1"], b["lines"], b["order"]] for b in blocks],
    }
    return Analysis((W, H), ink, bands, line_rows, blocks, features)


def decide(image):
    """R rule policy: hard-safe single-column body-only acceptance or whole-page defer."""
    if isinstance(image, (str, Path)):
        path = Path(image)
        if not path.is_file():
            return {"take": False, "reason": "missing_image", "blocks": [], "risk": ["missing_image"], "geometry": "identity"}
    a = analyse(image)
    f = a.features
    W, H = a.image_size
    reasons = []
    if not a.line_rows or f["line_count"] < 3:
        reasons.append("too_few_text_lines")
    # Strong ruled separators or large solid regions.
    h_rules = 0
    for y0, y1 in a.bands:
        if y1 - y0 <= 4:
            cols = np.where(a.ink[y0:y1].any(axis=0))[0]
            if len(cols) and (cols[-1] - cols[0]) > 0.45 * W and len(cols) > 0.35 * W:
                h_rules += 1
    if h_rules:
        reasons.append("horizontal_rule_table")
    v_rules = 0
    for x in range(W):
        col = a.ink[:, x]
        runs = _bands(col)
        if any((b - a0) > 0.18 * H for a0, b in runs):
            v_rules += 1
    if v_rules > 2:
        reasons.append("vertical_rule_table")
    # Large filled/image regions: rows or columns with sustained heavy ink.
    if a.ink.any(axis=1).sum() > 0:
        dense_rows = (a.ink.mean(axis=1) > 0.32)
        if any((b - a0) > 0.12 * H for a0, b in _bands(dense_rows)):
            reasons.append("large_foreground_or_image")
    # Column separators: multiple structural white columns or a central gutter.
    big = f["big_vertical_gaps"]
    if big >= 2:
        reasons.append("multiple_column_gaps")
    elif big == 1:
        gap_width = f["big_vertical_gap_widths"][0]
        if gap_width >= 0.055 * W:
            reasons.append("column_gutter")
    # Irregular merged bands (skew/overlap) and titles.
    if f["max_line_height"] and f["median_line_height"] and f["max_line_height"] > 1.85 * f["median_line_height"]:
        reasons.append("irregular_line_bands")
    if f["median_line_height"] and f["median_line_height"] > 0.05 * H:
        reasons.append("line_height_bands_merged_or_large_type")
    heights = [b - a0 for a0, b in a.bands]
    if heights and f["median_line_height"]:
        med_h = f["median_line_height"]
        first_h, last_h = heights[0], heights[-1]
        first_gap = f["first_gap"]
        last_gap = f["last_gap"]
        med_gap = f["median_gap"]
        if med_gap > 0 and (first_gap is not None and first_gap > 2.4 * med_gap and first_h < 0.9 * med_h):
            reasons.append("isolated_header")
        if med_gap > 0 and (last_gap is not None and last_gap > 2.4 * med_gap and last_h < 0.9 * med_h):
            reasons.append("isolated_footer_or_page_number")
        if last_h < 0.65 * med_h and len(a.line_rows) >= 3:
            reasons.append("small_terminal_line")
        if any(h > 1.55 * med_h for h in heights):
            reasons.append("oversized_title_line")
    # Isolated strongly off-left centered lines (display formula/centered heading).
    if a.line_rows and f["median_left"] >= 0:
        for y0, y1, x0, x1, width in a.line_rows:
            if x0 > f["median_left"] + 0.12 * W and width < 0.65 * W:
                reasons.append("isolated_centered_line")
                break
    if f["uncovered_ink"] > max(30, int(f["total_ink"] * 0.01)):
        reasons.append("uncovered_foreground")
    if not a.blocks:
        reasons.append("no_safe_blocks")
    reason = reasons[0] if reasons else "clean_single_column_body"
    if reasons:
        return {"take": False, "reason": reason, "blocks": [], "risk": reasons,
                "geometry": "identity", "features": f}
    # All emitted blocks are axis-aligned, ordered top-to-bottom, inside page bounds.
    blocks = []
    for i, b in enumerate(sorted(a.blocks, key=lambda z: (z["y0"], z["x0"]))):
        x0, y0, x1, y1 = b["bbox"]
        if not (0 <= x0 < x1 <= W and 0 <= y0 < y1 <= H):
            return {"take": False, "reason": "invalid_geometry", "blocks": [], "risk": ["invalid_geometry"],
                    "geometry": "identity", "features": f}
        blocks.append({"polygon": b["polygon"], "category": "text_block", "order": i})
    return {"take": True, "reason": "clean_single_column_body", "blocks": blocks, "risk": [],
            "geometry": "identity", "features": f}


def r0_decide(image):
    """Naive baseline: horizontal bands only, always take if any text band."""
    a = analyse(image)
    if not a.line_rows:
        return {"take": False, "reason": "no_text_lines", "blocks": [], "risk": ["no_text_lines"], "geometry": "identity"}
    blocks = []
    for i, b in enumerate(sorted(a.blocks, key=lambda z: (z["y0"], z["x0"]))):
        blocks.append({"polygon": b["polygon"], "category": "text_block", "order": i})
    return {"take": True, "reason": "naive_horizontal_projection", "blocks": blocks, "risk": [],
            "geometry": "identity"}


def feature_vector(page_features):
    f = page_features
    return [
        float(f["line_count"]), float(f["block_count"]), float(f["ink_density"]),
        float(f["big_vertical_gaps"]), float(f["median_line_height"] or 0),
        float(f["max_line_height"] or 0), float(f["left_range"]), float(f["right_range"]),
        float(f["first_rel_height"] or 0), float(f["last_rel_height"] or 0),
    ]


def fit_m(rows):
    """Fit a small ridge page-level body safety discriminator on Dev only."""
    X = np.asarray([feature_vector(r) for r in rows], dtype=np.float64)
    y = np.asarray([1.0 if r["expected_take"] else 0.0 for r in rows], dtype=np.float64)
    mu = X.mean(axis=0)
    sd = X.std(axis=0)
    sd[sd == 0] = 1.0
    Z = (X - mu) / sd
    A = np.hstack([Z, np.ones((len(Z), 1))])
    lam = 1.0
    penalty = np.eye(A.shape[1]) * lam
    penalty[-1, -1] = 0.0
    w = np.linalg.solve(A.T @ A + penalty, A.T @ y)
    return {"mu": mu.tolist(), "sd": sd.tolist(), "w": w.tolist(), "rows": len(rows)}


def m_score(model, page_features):
    x = (np.asarray(feature_vector(page_features), dtype=np.float64) - np.asarray(model["mu"])) / np.asarray(model["sd"])
    w = np.asarray(model["w"])
    return float(np.append(x, 1.0) @ w)


def decide_rm(image, model, threshold=0.5):
    """R+M: preserve every R hard reject; M may only veto a normally safe page."""
    result = decide(image)
    if not result["take"]:
        return result
    score = m_score(model, result["features"])
    if score < threshold:
        return {"take": False, "reason": "m_safety_veto", "blocks": [], "risk": ["m_safety_veto"],
                "geometry": "identity", "m_score": score}
    result = dict(result)
    result["m_score"] = score
    return result
