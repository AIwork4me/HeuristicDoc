"""Route B: local precedence constraints lifted into a global DAG.

v2 replaces the v1 greedy successor walk (which backtracked through columns
and displaced page numbers). Nodes are ordered by a partial order: a region
with a smaller top edge precedes any region below it with significant
horizontal overlap. Kahn topological emission uses a front-matter phase up
to the first full-width separator, then continues down the current column.
Bottom micro-regions are final sinks. Only geometry is read.
"""
from __future__ import annotations


def _geom(region):
    return (region.y0, region.x0, region.y1, region.x1,
            region.coarse_type or "", tuple(region.visual), region.quad or ())


def _x_overlap(a, b):
    return max(0.0, min(a.x1, b.x1) - max(a.x0, b.x0))


def _spanning(region, width):
    return ((region.x1 - region.x0) >= width * 0.6
            and region.x0 <= width * 0.15 and region.x1 >= width * 0.85)


def _is_bottom_micro(region, width, height):
    area = (region.x1 - region.x0) * (region.y1 - region.y0)
    return region.y0 >= height * 0.9 and area < width * height * 0.003


def _build_graph(regions, width, height):
    total = len(regions)
    bottom = {index for index, region in enumerate(regions)
              if _is_bottom_micro(region, width, height)}
    active = [index for index in range(total) if index not in bottom]
    edges = [set() for _ in range(total)]
    indegree = [0] * total
    for i in active:
        a = regions[i]
        for j in active:
            if i == j:
                continue
            b = regions[j]
            if a.y0 + 1e-12 >= b.y0:
                continue
            overlap = _x_overlap(a, b)
            if overlap > 0.5 * min(a.x1 - a.x0, b.x1 - b.x0):
                if j not in edges[i]:
                    edges[i].add(j)
                    indegree[j] += 1
    return edges, indegree, active, bottom


def _topological_order(regions, width, height):
    total = len(regions)
    edges, indegree, active, bottom = _build_graph(regions, width, height)
    wide = {index for index in active if _spanning(regions[index], width)}
    top_separator = (min(wide, key=lambda i: (regions[i].y0, regions[i].x0, _geom(regions[i])))
                     if wide else None)
    front_mode = top_separator is not None
    ready = {index for index in active if indegree[index] == 0}
    order = []
    previous = None
    cycle_remainder = 0

    def min_yx(indices):
        return min(indices, key=lambda i: (regions[i].y0, regions[i].x0, _geom(regions[i])))

    def min_xy(indices):
        return min(indices, key=lambda i: (regions[i].x0, regions[i].y0, _geom(regions[i])))

    while ready:
        if front_mode:
            current = min_yx(ready)
        elif previous is None:
            current = min_yx(ready)
        elif _spanning(regions[previous], width):
            current = min_xy(ready)
        else:
            successors = [index for index in ready if index in edges[previous]]
            current = min_yx(successors) if successors else min_xy(ready)
        ready.remove(current)
        order.append(current)
        previous = current
        if front_mode and current == top_separator:
            front_mode = False
        for target in edges[current]:
            indegree[target] -= 1
            if indegree[target] == 0:
                ready.add(target)
    if len(order) < len(active):
        remaining = [index for index in active if index not in set(order)]
        cycle_remainder = len(remaining)
        order.extend(sorted(remaining,
                            key=lambda i: (regions[i].y0, regions[i].x0, _geom(regions[i]))))
    bottom_order = sorted(bottom,
                          key=lambda i: (regions[i].y0, regions[i].x0, _geom(regions[i])))
    order.extend(bottom_order)
    return order, cycle_remainder


def predict_order(observation):
    regions = sorted(observation.regions, key=_geom)
    if len(regions) <= 1:
        return [region.id for region in regions]
    order, _ = _topological_order(
        regions, observation.page_width, observation.page_height)
    return [regions[index].id for index in order]


def decision_trace(observation):
    regions = sorted(observation.regions, key=_geom)
    if len(regions) <= 1:
        order = list(range(len(regions)))
        cycles = 0
    else:
        order, cycles = _topological_order(
            regions, observation.page_width, observation.page_height)
    return {
        "policy": "candidate_b-v2-global-precedence-dag",
        "rule": "vertical-precedence DAG + Kahn; front-matter y-order to first full-width separator; column-continuation then leftmost flow; bottom micro sinks",
        "node_count": len(regions), "cycle_remainder": cycles,
        "order": [regions[index].id for index in order],
    }
