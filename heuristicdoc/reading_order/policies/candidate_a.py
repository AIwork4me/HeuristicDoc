"""Route A initial: pure geometry, naive top-left anchor order."""
from __future__ import annotations


def _geom(region):
    return (region.y0, region.x0, region.y1, region.x1,
            region.coarse_type or "", tuple(region.visual), region.quad or ())


def predict_order(observation):
    return [region.id for region in sorted(observation.regions, key=_geom)]


def decision_trace(observation):
    ordered = sorted(observation.regions, key=_geom)
    return {
        "policy": "candidate_a-v1-row-anchor",
        "rule": "sort anonymous regions by (y0,x0,y1,x1); ids never used",
        "order": [region.id for region in ordered],
    }
