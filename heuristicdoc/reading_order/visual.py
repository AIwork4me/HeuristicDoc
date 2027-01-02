"""Non-neural visual cues shared by synthetic and real-region observations."""
from __future__ import annotations

import math

import numpy as np
from PIL import Image, ImageDraw


def _crop_bbox(image, bbox):
    width, height = image.size
    x0 = max(0, min(width - 1, int(round(bbox[0]))))
    y0 = max(0, min(height - 1, int(round(bbox[1]))))
    x1 = max(x0 + 1, min(width, int(round(bbox[2]))))
    y1 = max(y0 + 1, min(height, int(round(bbox[3]))))
    return image.crop((x0, y0, x1, y1))


def extract_visual_cues(image_rgb, bbox):
    """Compute only transparent grayscale statistics, never text or OCR."""
    crop = _crop_bbox(image_rgb.convert("RGB"), bbox)
    gray = np.asarray(crop.convert("L"), dtype=np.uint8).astype(np.float32)
    if gray.size == 0:
        gray = np.zeros((1, 1), dtype=np.float32)
    # Otsu-like fixed threshold is sufficient as a deterministic ink proxy.
    threshold = min(200.0, max(30.0, float(gray.min() + 0.5 * (gray.max() - gray.min()))))
    ink = gray < threshold
    ink_ratio = float(ink.mean())
    contrast = float((gray.max() - gray.min()) / 255.0) if gray.size else 0.0
    row_has_ink = ink.any(axis=1)
    bands = 0
    for value in row_has_ink:
        if value and (bands == 0 or not previous):
            bands += 1
        previous = value
    if not row_has_ink.any():
        bands = 0
    h, w = ink.shape
    ink_x = ink.any(axis=0)
    ink_y = row_has_ink
    nonempty_x = np.flatnonzero(ink_x)
    nonempty_y = np.flatnonzero(ink_y)
    if nonempty_x.size:
        left = nonempty_x[0] / max(1, w)
        right = (w - 1 - nonempty_x[-1]) / max(1, w)
    else:
        left = right = 1.0
    if nonempty_y.size:
        top = nonempty_y[0] / max(1, h)
        bottom = (h - 1 - nonempty_y[-1]) / max(1, h)
    else:
        top = bottom = 1.0
    # Ink touching all four crop borders is an edge-clipping proxy.
    edge_clipped = float(ink[0, :].mean() + ink[-1, :].mean()
                         + ink[:, 0].mean() + ink[:, -1].mean())
    # Median horizontal run length relative to crop width, no semantics.
    runs = []
    for row in ink:
        run = 0
        for value in row:
            if value:
                run += 1
            elif run:
                runs.append(run)
                run = 0
        if run:
            runs.append(run)
    line_width = float(np.median(runs) / max(1, w)) if runs else 0.0
    return {
        "ink_ratio": float(ink_ratio),
        "contrast": float(contrast),
        "ink_band_count": float(bands),
        "left_margin_ratio": float(left), "right_margin_ratio": float(right),
        "top_margin_ratio": float(top), "bottom_margin_ratio": float(bottom),
        "edge_clipped": float(edge_clipped), "line_width_proxy": line_width,
    }


def render_synthetic_page(record, *, width=240, height=320):
    """Render a simplified non-textual proxy page for W2 features only."""
    page_w, page_h = float(record["page_width"]), float(record["page_height"])
    sx, sy = width / page_w, height / page_h
    image = Image.new("RGB", (width, height), (252, 251, 247))
    draw = ImageDraw.Draw(image)
    for region in record["candidate_regions"]:
        x0, y0, x1, y1 = (region["x0"] * sx, region["y0"] * sy,
                           region["x1"] * sx, region["y1"] * sy)
        typ = region.get("coarse_type", "other")
        shade = 20 if typ in ("text", "title") else (90 if typ in ("figure", "table") else 55)
        if typ in ("figure", "table"):
            draw.rectangle([x0, y0, x1, y1], fill=(185, 185, 180), outline=(95, 95, 95))
            if typ == "table":
                for frac in (0.33, 0.66):
                    yy = y0 + (y1 - y0) * frac
                    draw.line([x0, yy, x1, yy], fill=(70, 70, 70), width=1)
        elif typ == "formula":
            cy = (y0 + y1) / 2
            draw.line([x0, cy, x1, cy], fill=(shade, shade, shade), width=1)
            draw.line([(x0 + x1) / 2, y0, (x0 + x1) / 2, y1], fill=(shade, shade, shade), width=1)
        else:
            gap = max(2.0, (y1 - y0) / max(2.0, 2.5 * ((y1 - y0) / max(4.0, 10.0))))
            y = y0 + 1
            while y < y1 - 1:
                draw.line([x0 + 1, y, max(x0 + 2, x1 - 1), y],
                          fill=(shade, shade, shade), width=1)
                y += max(2.5, round((y1 - y0) / 6.0, 1))
    record["_w2_image"] = image
    return image


def ensure_visual(record):
    """Populate W2 statistics using the rendered synthetic page or an image."""
    image = record.get("_w2_image")
    if image is None:
        image = render_synthetic_page(record)
    observation_image = image
    for region in record["candidate_regions"]:
        region["visual"] = extract_visual_cues(
            observation_image,
            (region["x0"], region["y0"], region["x1"], region["y1"]),
        )
    return record
