"""Route C: coarse-type front/back matter around an XY-Cut body."""
from __future__ import annotations

from ..baselines import _xycut


def _key(region):
    return (region.y0, region.x0, region.y1, region.x1,
            region.coarse_type or "", tuple(region.visual), region.quad or ())


def predict_order(observation):
    regions = list(observation.regions)
    if observation.world == "W0":
        # Without types this route has no type signal; keep a deterministic
        # geometry-only fallback so the observation contract is preserved.
        return [r.id for r in _xycut(regions, observation.page_width, observation.page_height)]
    top_page_numbers = [r for r in regions if r.coarse_type == "page_number"
                        and (r.y0 + r.y1) / 2 < observation.page_height * 0.5]
    bottom_page_numbers = [r for r in regions if r.coarse_type == "page_number"
                           and (r.y0 + r.y1) / 2 >= observation.page_height * 0.5]
    front = sorted(
        [r for r in regions if r.coarse_type == "header"] + top_page_numbers, key=_key)
    back = sorted(
        [r for r in regions if r.coarse_type == "footer"] + bottom_page_numbers, key=_key)
    front_ids = {id(r) for r in front}
    back_ids = {id(r) for r in back}
    body = [r for r in regions if id(r) not in front_ids and id(r) not in back_ids]
    return [r.id for r in
            front + _xycut(body, observation.page_width, observation.page_height) + back]


def decision_trace(observation):
    return {
        "policy": "candidate_c-v2-type-page-number-anchors-xycut",
        "rule": "header and top page_number as front matter, footer and bottom page_number as back matter, sorted by top-left; rest by XY-Cut; no type access in W0",
        "order": predict_order(observation),
    }
