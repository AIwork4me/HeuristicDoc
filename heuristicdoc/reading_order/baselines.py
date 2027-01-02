"""Order-independent geometric baselines for R011.

R0 is a naive top-to-bottom/left-to-right sort. R1 is recursive XY-Cut
implemented independently. R2 is an independently written hierarchical
whitespace variant inspired by published XY-Cut++ ideas, not a copy of that
paper's code; it uses only geometry and is labelled as a variant everywhere.
No baseline reads ids for ordering or any truth-side field.
"""
from __future__ import annotations

from typing import Iterable

from .schema import PageObservation, RegionObservation


def _geom_key(region: RegionObservation):
    # The id is intentionally absent: exact geometry ties fall back to type,
    # then tuple comparison in the caller. Equal-geometry regions are handled
    # by the benchmark's equivalence-group diagnostics.
    return (
        region.y0, region.x0, region.y1, region.x1,
        region.coarse_type or "", tuple(region.visual), region.quad or (),
    )


def _ordered(regions, key):
    return sorted(regions, key=lambda r: (key(r), _geom_key(r)))


def policy_r0(observation: PageObservation) -> list[str]:
    """Naive full-page top-to-bottom, left-to-right baseline."""
    return [region.id for region in _ordered(observation.regions, lambda r: (r.y0, r.x0))]


def policy_initial(observation: PageObservation) -> list[str]:
    """Simple initial policy: top-left anchor order; no whitespace reasoning."""
    return [region.id for region in _ordered(observation.regions, lambda r: (r.y0, r.x0))]


def _gaps(regions: Iterable[RegionObservation], axis: str, tolerance: float):
    intervals = sorted(
        ((r.y0, r.y1) if axis == "y" else (r.x0, r.x1)) for r in regions
    )
    if len(intervals) < 2:
        return []
    merged = []
    start, end = intervals[0]
    for next_start, next_end in intervals[1:]:
        if next_start > end:
            merged.append((start, end))
            start, end = next_start, next_end
        else:
            end = max(end, next_end)
    merged.append((start, end))
    return [
        (merged[i][1], merged[i + 1][0], merged[i + 1][0] - merged[i][1])
        for i in range(len(merged) - 1)
        if merged[i + 1][0] - merged[i][1] > tolerance
    ]


def _partition(regions, axis, split):
    if axis == "x":
        return ([r for r in regions if (r.x0 + r.x1) / 2 <= split],
                [r for r in regions if (r.x0 + r.x1) / 2 > split])
    return ([r for r in regions if (r.y0 + r.y1) / 2 <= split],
            [r for r in regions if (r.y0 + r.y1) / 2 > split])


def _xycut(regions, page_width, page_height, *, horizontal_first=False):
    if len(regions) <= 1:
        return list(regions)
    tol_x = max(0.5, page_width * 0.004)
    tol_y = max(0.5, page_height * 0.004)
    x_gaps = _gaps(regions, "x", tol_x)
    y_gaps = _gaps(regions, "y", tol_y)
    if not x_gaps and not y_gaps:
        return _ordered(regions, lambda r: (r.y0 + r.y1, r.x0))
    if horizontal_first:
        axis = "y" if y_gaps else "x"
        gaps = y_gaps if y_gaps else x_gaps
        # Prefer the largest horizontal band gap, otherwise the largest vertical
        # gutter. Recurse after every cut; this is the hierarchical variant.
        split = max(gaps, key=lambda g: g[2])[0] + max(gaps, key=lambda g: g[2])[2] / 2
    else:
        if x_gaps and y_gaps:
            x_best = max(x_gaps, key=lambda g: g[2])
            y_best = max(y_gaps, key=lambda g: g[2])
            axis = "x" if x_best[2] / page_width >= y_best[2] / page_height else "y"
            gap = x_best if axis == "x" else y_best
        elif x_gaps:
            axis, gap = "x", max(x_gaps, key=lambda g: g[2])
        else:
            axis, gap = "y", max(y_gaps, key=lambda g: g[2])
        split = gap[0] + gap[2] / 2
    first, second = _partition(regions, axis, split)
    if not first or not second:
        return _ordered(regions, lambda r: (r.y0 + r.y1, r.x0))
    return (
        _xycut(first, page_width, page_height, horizontal_first=horizontal_first)
        + _xycut(second, page_width, page_height, horizontal_first=horizontal_first)
    )


def policy_r1(observation: PageObservation) -> list[str]:
    """Independent standard Recursive XY-Cut baseline."""
    return [r.id for r in _xycut(
        list(observation.regions), observation.page_width, observation.page_height)]


def policy_r2_variant(observation: PageObservation) -> list[str]:
    """Independent hierarchical whitespace variant; not claimed as paper code."""
    return [r.id for r in _xycut(
        list(observation.regions), observation.page_width, observation.page_height,
        horizontal_first=True)]
