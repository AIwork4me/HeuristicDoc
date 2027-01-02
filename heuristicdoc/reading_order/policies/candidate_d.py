"""Route D initial: vertical stripe anchor baseline."""
from __future__ import annotations


def _geom(region):
    return (region.x0, region.y0, region.x1, region.y1,
            region.coarse_type or "", tuple(region.visual), region.quad or ())


def predict_order(observation):
    return [r.id for r in sorted(observation.regions, key=_geom)]


def decision_trace(observation):
    return {"policy": "candidate_d-v1-column-anchor",
            "rule": "sort by (x0,y0) column-first; ids/shuffles ignored",
            "order": predict_order(observation)}
