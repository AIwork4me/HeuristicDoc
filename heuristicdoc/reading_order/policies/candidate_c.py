"""Route C: coarse-type front/back matter around an XY-Cut body."""
from __future__ import annotations

from ..baselines import _xycut


def _key(region):
    return (region.y0, region.x0, region.y1, region.x1,
            region.coarse_type or "", tuple(region.visual), region.quad or ())


def _typed_bands(regions, width, height):
    separators = sorted(
        [r for r in regions if r.coarse_type == "title"
         and (r.x1 - r.x0) >= width * 0.6],
        key=_key,
    )
    if not separators:
        return _xycut(regions, width, height)
    separator_ids = {id(region) for region in separators}
    buckets = [[] for _ in range(len(separators) + 1)]
    for region in regions:
        if id(region) in separator_ids:
            continue
        center = (region.y0 + region.y1) / 2
        bucket = sum(1 for separator in separators if center > separator.y0)
        buckets[bucket].append(region)
    result = []
    for index, separator in enumerate(separators):
        if buckets[index]:
            result.extend(_xycut(buckets[index], width, height))
        result.append(separator)
    if buckets[-1]:
        result.extend(_xycut(buckets[-1], width, height))
    return result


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
            front + _typed_bands(body, observation.page_width, observation.page_height) + back]


def decision_trace(observation):
    return {
        "policy": "candidate_c-v3-typed-front-back-and-title-bands",
        "rule": "typed header/top page_number front matter, footer/bottom page_number back matter, wide title regions as band separators, XY-Cut inside bands; no type access in W0",
        "order": predict_order(observation),
    }
