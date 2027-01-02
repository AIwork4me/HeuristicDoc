"""Route A: recursive spatial projection-gap decomposition.

v2 replaces the row-major anchor order (v1) after column-interleaving was
identified as the dominant development failure. No whitespace baseline is
imported; ids, input order and truth-side fields are never read for sorting.
"""
from __future__ import annotations


def _geom(region):
    return (region.y0, region.x0, region.y1, region.x1,
            region.coarse_type or "", tuple(region.visual), region.quad or ())


def _intervals(regions, axis):
    return sorted(((r.y0, r.y1) if axis == "y" else (r.x0, r.x1)) for r in regions)


def _gaps(regions, axis, tolerance):
    intervals = _intervals(regions, axis)
    merged = []
    start, end = intervals[0]
    for next_start, next_end in intervals[1:]:
        if next_start > end:
            merged.append((start, end))
            start, end = next_start, next_end
        else:
            end = max(end, next_end)
    merged.append((start, end))
    return [(merged[i][1], merged[i + 1][0], merged[i + 1][0] - merged[i][1])
            for i in range(len(merged) - 1)
            if merged[i + 1][0] - merged[i][1] > tolerance]


def _split(regions, axis, boundary):
    if axis == "x":
        return ([r for r in regions if (r.x0 + r.x1) / 2 <= boundary],
                [r for r in regions if (r.x0 + r.x1) / 2 > boundary])
    return ([r for r in regions if (r.y0 + r.y1) / 2 <= boundary],
            [r for r in regions if (r.y0 + r.y1) / 2 > boundary])


def _decompose(regions, width, height):
    if len(regions) <= 1:
        return list(regions)
    x_gaps = _gaps(regions, "x", max(0.5, width * 0.004))
    y_gaps = _gaps(regions, "y", max(0.5, height * 0.004))
    if not x_gaps and not y_gaps:
        return sorted(regions, key=_geom)
    x_best = max(x_gaps, key=lambda gap: gap[2]) if x_gaps else None
    y_best = max(y_gaps, key=lambda gap: gap[2]) if y_gaps else None
    if x_best is not None and y_best is not None:
        use_x = x_best[2] / width >= y_best[2] / height
    else:
        use_x = x_best is not None
    axis, gap = ("x", x_best) if use_x else ("y", y_best)
    first, second = _split(regions, axis, gap[0] + gap[2] / 2)
    if not first or not second:
        return sorted(regions, key=_geom)
    return _decompose(first, width, height) + _decompose(second, width, height)


def predict_order(observation):
    return [region.id for region in _decompose(
        list(observation.regions), observation.page_width, observation.page_height)]


def decision_trace(observation):
    return {
        "policy": "candidate_a-v2-recursive-projection-gaps",
        "rule": "recursively cut on the largest page-normalized x/y projection gap; fall back to geometric y/x order",
        "order": predict_order(observation),
    }
