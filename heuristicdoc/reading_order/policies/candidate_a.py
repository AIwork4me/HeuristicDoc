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


def _wide_separator_order(regions, width, height):
    """Order around page-spanning separators, then recurse inside narrow bands."""
    wide = sorted(
        [region for region in regions if (region.x1 - region.x0) >= width * 0.6],
        key=_geom,
    )
    if not wide:
        return None
    wide_ids = {id(region) for region in wide}
    narrow = [region for region in regions if id(region) not in wide_ids]
    buckets = [[] for _ in range(len(wide) + 1)]
    for region in narrow:
        center = (region.y0 + region.y1) / 2
        bucket = sum(1 for separator in wide if center > separator.y0)
        buckets[bucket].append(region)
    result = []
    for index, separator in enumerate(wide):
        if buckets[index]:
            result.extend(_decompose(buckets[index], width, height))
        result.append(separator)
    if buckets[-1]:
        result.extend(_decompose(buckets[-1], width, height))
    return result


def _decompose(regions, width, height):
    if len(regions) <= 1:
        return list(regions)
    separated = _wide_separator_order(regions, width, height)
    if separated is not None:
        return separated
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


def _bubble_top_micro(order, width, height):
    """Move page-number-like top micro boxes to their top-edge position.

    The rule uses only geometry: a very small box in the top band must not be
    displaced below a taller box that starts lower. This restores the local
    prefix order that recursive gap cuts can lose when a competing x gap wins.
    """
    page_area = width * height
    result = list(order)
    micro = sorted(
        [region for region in order
         if (region.x1 - region.x0) * (region.y1 - region.y0) < page_area * 0.001
         and region.y0 < height * 0.15 and (region.y1 - region.y0) < height * 0.05],
        key=_geom,
    )
    for region in micro:
        if region not in result:
            continue
        result.remove(region)
        insert_at = len(result)
        for index, other in enumerate(result):
            if other.y0 > region.y0:
                insert_at = index
                break
        result.insert(insert_at, region)
    return result


def predict_order(observation):
    order = _decompose(
        list(observation.regions), observation.page_width, observation.page_height)
    order = _bubble_top_micro(order, observation.page_width, observation.page_height)
    return [region.id for region in order]


def decision_trace(observation):
    return {
        "policy": "candidate_a-v4-wide-separators-plus-recursive-gaps",
        "rule": "wide (>=60% page width) separators define horizontal bands; recurse on gaps inside bands; then bubble tiny top-band boxes to their top-edge position",
        "order": predict_order(observation),
    }
