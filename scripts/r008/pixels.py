"""Frozen RGB -> 8-bit gray conversion and PNG validation helpers.

The formula is exactly (77 R + 150 G + 29 B + 128) // 256 using wide integers.
Only local numpy and Pillow are used; no OCR or model module is imported.
"""
from __future__ import annotations

from io import BytesIO
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
SUPPORT = ROOT / "task" / "R008" / "support"
if str(SUPPORT) not in sys.path:
    sys.path.insert(0, str(SUPPORT))

from screen import classify  # noqa: E402  frozen task tool


def rgb_to_gray(rgb, w, h):
    """Convert row-major RGB bytes to the frozen 8-bit grayscale bytes."""
    if not isinstance(rgb, (bytes, bytearray, memoryview)):
        raise ValueError("rgb bytes required")
    if type(w) is not int or type(h) is not int or w < 1 or h < 1:
        raise ValueError("bad dimensions")
    raw = np.frombuffer(rgb, dtype=np.uint8)
    if raw.size != w * h * 3:
        raise ValueError("rgb length mismatch")
    a = raw.reshape(h, w, 3).astype(np.uint16)
    g = (77 * a[..., 0] + 150 * a[..., 1] + 29 * a[..., 2] + 128) >> 8
    return g.astype(np.uint8).tobytes()


def reference_gray(rgb, w, h):
    """Small pure-Python reference used only by tests/controls."""
    out = bytearray(w * h)
    for i in range(w * h):
        r, g, b = rgb[3 * i], rgb[3 * i + 1], rgb[3 * i + 2]
        out[i] = (77 * r + 150 * g + 29 * b + 128) // 256
    return bytes(out)


def route_rgb(*, label, scheduled, rgb, w, h):
    """Allowed precall inputs only; returns the frozen Screen dataclass."""
    gray = rgb_to_gray(rgb, w, h) if isinstance(rgb, (bytes, bytearray)) else None
    return classify(label=label, scheduled=scheduled, pixels=gray, w=w, h=h)


def decode_png_rgb(data):
    """Return (rgb_bytes, w, h) only for a plain opaque RGB PNG."""
    from PIL import Image
    try:
        im = Image.open(BytesIO(data))
        fmt, mode, size = im.format, im.mode, im.size
        exif = im.getexif()
        orientation = exif.get(274, 1) if exif else 1
        if fmt != "PNG" or mode != "RGB" or orientation != 1:
            return None, {"format": fmt, "mode": mode, "orientation": orientation}
        w, h = size
        if w < 1 or h < 1:
            return None, {"format": fmt, "mode": mode, "size": list(size)}
        rgb = im.tobytes()
        if len(rgb) != w * h * 3:
            return None, {"format": fmt, "mode": mode, "size": list(size), "bytes": len(rgb)}
        return (rgb, w, h), {"format": fmt, "mode": mode, "orientation": orientation,
                             "size": [w, h]}
    except Exception as exc:  # corrupt image is pixel evidence failure, not a crash
        return None, {"error": type(exc).__name__}
