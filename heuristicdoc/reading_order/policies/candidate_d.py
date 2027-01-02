"""Route D: free one-pass band/column grammar over anonymous geometry.

v2 replaces x-major sorting after every page failed. Full-width spanning
regions delimit horizontal bands; regions above the first separator form
top front matter; each band finds vertical projection gaps and is read column
by column; within front matter, gutter-free bands, columns and bottom
furniture, vertically overlapping horizontally-disjoint boxes are grouped
into rows and read left-to-right (v3, from real-Adapt feedback). Bottom
micro-regions are final sinks. It reads geometry only.
"""
from __future__ import annotations


def _key(region):
    return (region.y0, region.x0, region.y1, region.x1,
            region.coarse_type or "", tuple(region.visual), region.quad or ())


def _spanning(region, width):
    return ((region.x1 - region.x0) >= width * 0.6
            and region.x0 <= width * 0.15 and region.x1 >= width * 0.85)


def _bottom_micro(region, width, height):
    area = (region.x1 - region.x0) * (region.y1 - region.y0)
    return (region.y0 >= height * 0.9
            and (region.x1 - region.x0) < width * 0.2
            and (region.y1 - region.y0) < height * 0.05
            and area < width * height * 0.003)


def _column_boundaries(regions, width):
    intervals = sorted((region.x0, region.x1) for region in regions)
    merged = []
    start, end = intervals[0]
    for next_start, next_end in intervals[1:]:
        if next_start > end:
            merged.append((start, end))
            start, end = next_start, next_end
        else:
            end = max(end, next_end)
    merged.append((start, end))
    tolerance = max(0.5, width * 0.004)
    return [(merged[i][1] + merged[i + 1][0]) / 2
            for i in range(len(merged) - 1)
            if merged[i + 1][0] - merged[i][1] > tolerance]


def _read_band(regions, width):
    if not regions:
        return []
    boundaries = _column_boundaries(regions, width)
    if not boundaries:
        return _row_order(regions)
    columns = [[] for _ in range(len(boundaries) + 1)]
    for region in regions:
        center = (region.x0 + region.x1) / 2
        index = sum(1 for boundary in boundaries if center > boundary)
        columns[index].append(region)
    result = []
    for column in columns:
        result.extend(_row_order(column))
    return result


def _row_order(regions):
    """Rows by vertical overlap; within a row, horizontally disjoint boxes read left-to-right."""
    ordered = sorted(regions, key=_key)
    rows = []
    for region in ordered:
        if rows:
            row = rows[-1]
            vertical_overlap = min(row["bottom"], region.y1) > max(row["top"], region.y0)
            disjoint = True
            for member in row["members"]:
                overlap = max(0.0, min(region.x1, member.x1) - max(region.x0, member.x0))
                if overlap > 0.1 * min(region.x1 - region.x0, member.x1 - member.x0):
                    disjoint = False
                    break
            if vertical_overlap and disjoint:
                row["members"].append(region)
                row["bottom"] = max(row["bottom"], region.y1)
                continue
        rows.append({"top": region.y0, "bottom": region.y1, "members": [region]})
    result = []
    for row in rows:
        result.extend(sorted(row["members"], key=lambda r: (
            r.x0, r.y0, r.x1, r.y1, r.coarse_type or "", tuple(r.visual), r.quad or ())))
    return result


def _parse_page(regions, width, height):
    bottom = [region for region in regions if _bottom_micro(region, width, height)]
    bottom_ids = {id(region) for region in bottom}
    body = [region for region in regions if id(region) not in bottom_ids]
    separators = sorted([region for region in body if _spanning(region, width)], key=_key)
    separator_ids = {id(region) for region in separators}
    remaining = [region for region in body if id(region) not in separator_ids]
    if separators:
        first_separator_top = separators[0].y0
        front = _row_order(
            [region for region in remaining
             if (region.y0 + region.y1) / 2 < first_separator_top])
    else:
        front = []
    front_ids = {id(region) for region in front}
    flow = [region for region in remaining if id(region) not in front_ids]
    buckets = [[] for _ in range(len(separators) + 1)]
    for region in flow:
        center = (region.y0 + region.y1) / 2
        bucket = sum(1 for separator in separators if center > separator.y0)
        buckets[bucket].append(region)
    result = []
    for index, separator in enumerate(separators):
        result.extend(_read_band(buckets[index], width))
        result.append(separator)
    result.extend(_read_band(buckets[-1], width))
    result.extend(_row_order(bottom))
    return front + result


def predict_order(observation):
    regions = sorted(observation.regions, key=_key)
    if len(regions) <= 1:
        return [region.id for region in regions]
    order = _parse_page(regions, observation.page_width, observation.page_height)
    return [region.id for region in order]


def decision_trace(observation):
    return {
        "policy": "candidate_d-v3-band-column-grammar-with-rows",
        "rule": "spanning separators define bands; vertical projection gaps split bands into left-to-right columns; within front matter, gutter-free bands, columns and bottom furniture, overlapping-y disjoint-x boxes form left-to-right rows; bottom micro regions last",
        "order": predict_order(observation),
    }
