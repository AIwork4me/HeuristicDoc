"""Strict immutable policy input and output contracts for R011."""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
import math
from typing import Any, Iterable, Mapping, Sequence


COARSE_TYPES = (
    "title", "text", "figure", "table", "caption", "formula",
    "header", "footer", "page_number", "other",
)
VISUAL_KEYS = (
    "ink_ratio", "contrast", "ink_band_count", "left_margin_ratio",
    "right_margin_ratio", "top_margin_ratio", "bottom_margin_ratio",
    "edge_clipped", "line_width_proxy",
)
PAGE_KEYS = {"schema", "page_width", "page_height", "world", "regions", "meta"}
REGION_COMMON_KEYS = {"id", "x0", "y0", "x1", "y1"}


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256_json(value: Any) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def _finite(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(name + " must be a finite number")
    value = float(value)
    if not math.isfinite(value):
        raise ValueError(name + " must be finite")
    return value


@dataclass(frozen=True)
class RegionObservation:
    id: str
    x0: float
    y0: float
    x1: float
    y1: float
    quad: tuple[tuple[float, float], ...] | None = None
    coarse_type: str | None = None
    visual: tuple[tuple[str, float], ...] = ()

    def bbox(self) -> tuple[float, float, float, float]:
        return (self.x0, self.y0, self.x1, self.y1)

    def visual_dict(self) -> dict[str, float]:
        return dict(self.visual)

    def as_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = {
            "id": self.id, "x0": self.x0, "y0": self.y0,
            "x1": self.x1, "y1": self.y1,
        }
        if self.quad is not None:
            result["quad"] = [list(point) for point in self.quad]
        if self.coarse_type is not None:
            result["coarse_type"] = self.coarse_type
        if self.visual:
            result["visual"] = dict(self.visual)
        return result


@dataclass(frozen=True)
class PageObservation:
    schema: str
    page_width: float
    page_height: float
    world: str
    regions: tuple[RegionObservation, ...]
    meta: Mapping[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "schema": self.schema, "page_width": self.page_width,
            "page_height": self.page_height, "world": self.world,
            "regions": [region.as_dict() for region in self.regions],
            "meta": dict(self.meta),
        }

    def by_id(self) -> dict[str, RegionObservation]:
        return {region.id: region for region in self.regions}


def validate_policy_input(value: Mapping[str, Any]) -> PageObservation:
    """Validate the exact allow-list; unknown or forbidden fields raise."""
    if not isinstance(value, Mapping):
        raise ValueError("page observation must be a mapping")
    extra_page = set(value) - PAGE_KEYS
    missing_page = PAGE_KEYS - set(value)
    if extra_page or missing_page:
        raise ValueError(f"page schema mismatch extra={sorted(extra_page)} missing={sorted(missing_page)}")
    if value["schema"] != "hd.r011.page.v1":
        raise ValueError("wrong page schema")
    world = value["world"]
    if world not in ("W0", "W1", "W2"):
        raise ValueError("world must be W0/W1/W2")
    width = _finite(value["page_width"], "page_width")
    height = _finite(value["page_height"], "page_height")
    if width <= 0 or height <= 0:
        raise ValueError("page dimensions must be positive")
    meta = value["meta"]
    if not isinstance(meta, Mapping) or set(meta) - {"n_regions"}:
        raise ValueError("meta may contain only n_regions")
    regions_raw = value["regions"]
    if not isinstance(regions_raw, Sequence) or isinstance(regions_raw, (str, bytes)):
        raise ValueError("regions must be a sequence")
    if "n_regions" in meta and int(meta["n_regions"]) != len(regions_raw):
        raise ValueError("meta.n_regions mismatch")
    allowed = set(REGION_COMMON_KEYS)
    region_fields = (
        {"quad"} if world == "W0" else
        {"quad", "coarse_type"} if world == "W1" else
        {"quad", "coarse_type", "visual"}
    )
    allowed |= region_fields
    regions = []
    ids = set()
    for raw in regions_raw:
        if not isinstance(raw, Mapping):
            raise ValueError("region must be a mapping")
        extras = set(raw) - allowed
        missing = REGION_COMMON_KEYS - set(raw)
        if extras or missing:
            raise ValueError(f"region schema mismatch extra={sorted(extras)} missing={sorted(missing)}")
        rid = raw["id"]
        if not isinstance(rid, str) or not rid or rid in ids:
            raise ValueError("region id must be unique nonempty string")
        ids.add(rid)
        x0 = _finite(raw["x0"], "x0")
        y0 = _finite(raw["y0"], "y0")
        x1 = _finite(raw["x1"], "x1")
        y1 = _finite(raw["y1"], "y1")
        if not (0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height):
            raise ValueError("region bbox must be finite, positive area and inside page")
        quad = None
        if "quad" in raw:
            raw_quad = raw["quad"]
            if not isinstance(raw_quad, (list, tuple)) or len(raw_quad) != 4:
                raise ValueError("quad must contain four points")
            points = []
            for point in raw_quad:
                if not isinstance(point, (list, tuple)) or len(point) != 2:
                    raise ValueError("bad quad point")
                qx, qy = _finite(point[0], "quad_x"), _finite(point[1], "quad_y")
                if not (0 <= qx <= width and 0 <= qy <= height):
                    raise ValueError("quad point outside page")
                points.append((qx, qy))
            quad = tuple(points)
        coarse_type = None
        if world in ("W1", "W2"):
            if "coarse_type" not in raw or raw["coarse_type"] not in COARSE_TYPES:
                raise ValueError("W1/W2 require allowed coarse_type")
            coarse_type = raw["coarse_type"]
        visual: tuple[tuple[str, float], ...] = ()
        if world == "W2":
            if "visual" not in raw or not isinstance(raw["visual"], Mapping):
                raise ValueError("W2 requires visual mapping")
            if set(raw["visual"]) - set(VISUAL_KEYS):
                raise ValueError("unknown visual field")
            if not raw["visual"]:
                raise ValueError("W2 visual mapping cannot be empty")
            visual = tuple(sorted((str(k), _finite(v, k)) for k, v in raw["visual"].items()))
        regions.append(RegionObservation(rid, x0, y0, x1, y1, quad, coarse_type, visual))
    return PageObservation("hd.r011.page.v1", width, height, world, tuple(regions), {"n_regions": len(regions)})


def validate_policy_output(output: Any, observation: PageObservation) -> list[str]:
    """Return a full legal permutation or raise ValueError."""
    if not isinstance(output, (list, tuple)):
        raise ValueError("policy output must be a list/tuple of ids")
    ids = list(output)
    if any(not isinstance(rid, str) for rid in ids):
        raise ValueError("policy output ids must be strings")
    expected = [region.id for region in observation.regions]
    if len(ids) != len(expected) or len(set(ids)) != len(ids) or set(ids) != set(expected):
        raise ValueError("policy output is not a complete permutation of candidate ids")
    return ids
