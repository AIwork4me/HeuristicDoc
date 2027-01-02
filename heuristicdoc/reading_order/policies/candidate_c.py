"""Route C initial: type anchors around an independent XY-Cut body."""
from __future__ import annotations

from ..baselines import _xycut


def predict_order(observation):
    regions = list(observation.regions)
    if observation.world == "W0":
        # Without types this route has no type signal; keep a deterministic
        # geometry-only fallback so the observation contract is preserved.
        return [r.id for r in _xycut(regions, observation.page_width, observation.page_height)]
    header = sorted([r for r in regions if r.coarse_type == "header"],
                    key=lambda r: (r.y0, r.x0, r.y1, r.x1))
    footer = sorted([r for r in regions if r.coarse_type == "footer"],
                    key=lambda r: (r.y0, r.x0, r.y1, r.x1))
    body = [r for r in regions if r.coarse_type not in ("header", "footer")]
    return [r.id for r in header + _xycut(body, observation.page_width, observation.page_height) + footer]


def decision_trace(observation):
    return {"policy": "candidate_c-v1-type-anchors-xycut",
            "rule": "header first, footer last, body by XY-Cut; no type access in W0",
            "order": predict_order(observation)}
