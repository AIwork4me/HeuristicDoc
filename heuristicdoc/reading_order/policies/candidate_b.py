"""Route B initial: local successor selection over geometry."""
from __future__ import annotations


def _geom(region):
    return (region.y0, region.x0, region.y1, region.x1,
            region.coarse_type or "", tuple(region.visual), region.quad or ())


def _overlap(a0, a1, b0, b1):
    return max(0.0, min(a1, b1) - max(a0, b0))


def predict_order(observation):
    remaining = list(observation.regions)
    if not remaining:
        return []
    current = min(remaining, key=_geom)
    remaining.remove(current)
    output = [current.id]
    while remaining:
        best = None
        best_score = None
        for candidate in remaining:
            overlap_x = _overlap(current.x0, current.x1, candidate.x0, candidate.x1)
            overlap_y = _overlap(current.y0, current.y1, candidate.y0, candidate.y1)
            if candidate.y0 >= current.y0 and overlap_x > 0:
                # below in the same visual column
                score = (0, max(0.0, candidate.y0 - current.y1), abs(candidate.x0 - current.x0))
            elif candidate.x0 >= current.x0 and overlap_y > 0:
                score = (1, max(0.0, candidate.x0 - current.x1), abs(candidate.y0 - current.y0))
            else:
                score = (2, abs(candidate.x0 - current.x0) + abs(candidate.y0 - current.y0),
                         abs(candidate.y0 - current.y0))
            key = (score, _geom(candidate))
            if best_score is None or key < best_score:
                best, best_score = candidate, key
        output.append(best.id)
        remaining.remove(best)
        current = best
    return output


def decision_trace(observation):
    return {"policy": "candidate_b-v1-greedy-successor",
            "rule": "current successor: below in overlapping column, else right in overlapping row, else nearest",
            "order": predict_order(observation)}
