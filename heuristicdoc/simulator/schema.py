"""R010 simulator data contracts.

Only small immutable geometry/value objects live here.  The module has no model,
OCR, network or real-data dependency.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
import hashlib
import json
from typing import Any


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_json(value: Any) -> str:
    return sha256_bytes(json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8"))


@dataclass(frozen=True)
class BoundingBox:
    x0: float
    y0: float
    x1: float
    y1: float

    def validate(self):
        if not (self.x1 > self.x0 and self.y1 > self.y0):
            raise ValueError("bounding box must have positive area")
        return self

    def as_list(self):
        return [round(self.x0, 4), round(self.y0, 4), round(self.x1, 4), round(self.y1, 4)]

    def contained_in(self, other: "BoundingBox", tolerance: float = 1e-6) -> bool:
        return (self.x0 >= other.x0 - tolerance and self.y0 >= other.y0 - tolerance
                and self.x1 <= other.x1 + tolerance and self.y1 <= other.y1 + tolerance)

    def transform(self, matrix: list[list[float]]) -> "BoundingBox":
        points = [(self.x0, self.y0), (self.x1, self.y0),
                  (self.x1, self.y1), (self.x0, self.y1)]
        moved = []
        for x, y in points:
            nx = matrix[0][0] * x + matrix[0][1] * y + matrix[0][2]
            ny = matrix[1][0] * x + matrix[1][1] * y + matrix[1][2]
            moved.append((nx, ny))
        return BoundingBox(min(x for x, _ in moved), min(y for _, y in moved),
                           max(x for x, _ in moved), max(y for _, y in moved))


@dataclass
class Transform:
    matrix: list[list[float]]
    page_bbox: list[float] | None = None
    crop_offset: list[float] = field(default_factory=lambda: [0.0, 0.0])
    rotation_deg: float = 0.0
    scale: float = 1.0
    context: str = "direct_region"

    def as_dict(self):
        return asdict(self)


@dataclass
class Degradation:
    name: str
    params: dict[str, Any] = field(default_factory=dict)

    def as_dict(self):
        return asdict(self)


@dataclass
class Reference:
    logical_text: str
    visual_lines: list[str]
    boundary_types: list[str]
    logical_sha256: str

    @classmethod
    def make(cls, logical_text, visual_lines, boundary_types):
        payload = {"logical_text": logical_text, "visual_lines": visual_lines,
                   "boundary_types": boundary_types}
        return cls(logical_text=logical_text, visual_lines=list(visual_lines),
                   boundary_types=list(boundary_types), logical_sha256=sha256_json(payload))

    def as_dict(self):
        return asdict(self)


@dataclass
class Evidence:
    generator_version: str
    source_code_sha: str
    checks: dict[str, Any] = field(default_factory=dict)
    failure_reason: str | None = None

    def as_dict(self):
        return asdict(self)


@dataclass
class Region:
    region_bbox: list[float]
    line_bboxes: list[list[float]]
    glyph_or_cluster_bboxes: list[list[list[float]]]
    transform: Transform | None = None

    def as_dict(self):
        return asdict(self)


def canonical_reference(logical_text, visual_lines, boundary_types) -> dict:
    return {"logical_text": logical_text, "visual_lines": list(visual_lines),
            "boundary_types": list(boundary_types)}


def record_digest(record: dict) -> str:
    """Digest the record without any manifest or self-referential field."""
    payload = {k: v for k, v in record.items()
               if k not in ("manifest_sha256", "manifest_binding", "record_sha256")}
    return sha256_json(payload)
