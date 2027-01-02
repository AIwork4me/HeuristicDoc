"""Shared CPU visual feature extractor for real and synthetic C5 regions."""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

CORE_CONTINUOUS = (
    "width_px", "height_px", "aspect_ratio", "ink_ratio",
    "effective_char_height_px", "line_gap_ratio", "lr_whitespace_ratio",
    "tb_whitespace_ratio", "contrast", "char_density_proxy",
)
CORE_CATEGORICAL = ("ink_band_count",)
CORE_COMPONENT = "component_size_distribution"
CORE_KEYS = CORE_CONTINUOUS + CORE_CATEGORICAL + (CORE_COMPONENT,)
SUPPLEMENTAL = (
    "edge_clipped", "skew_proxy", "blur_proxy", "noise_proxy",
    "background_nonuniformity", "line_width_relative", "normalized_content_width",
)
PHASES = (
    "valid", "preflight_failed", "generation_failed", "quality_failed",
    "screen_other", "screen_c5",
)


def _gray_array(rgb: np.ndarray) -> np.ndarray:
    a = rgb.astype(np.uint16)
    return ((77 * a[..., 0] + 150 * a[..., 1] + 29 * a[..., 2] + 128) >> 8).astype(np.uint8)


def _runs(values, gap=1):
    out = []
    for value in values:
        if not out or value > out[-1][1] + gap:
            out.append([value, value + 1])
        else:
            out[-1][1] = value + 1
    return out


def extract_features(image_rgb: np.ndarray | Image.Image) -> dict:
    """Extract the 12 core features and supplemental proxies from one image.

    The same code is used for Real-Fit/Real-Audit and every simulator version.
    No OCR, GT or model output is consulted.
    """
    if isinstance(image_rgb, Image.Image):
        rgb = np.asarray(image_rgb.convert("RGB"), dtype=np.uint8)
    else:
        rgb = np.asarray(image_rgb, dtype=np.uint8)
    if rgb.ndim != 3 or rgb.shape[2] != 3:
        raise ValueError("expected HxWx3 RGB pixels")
    h, w = rgb.shape[:2]
    gray = _gray_array(rgb)
    lo, hi = int(gray.min()), int(gray.max())
    contrast_range = hi - lo
    threshold = (lo + hi) // 2
    mask = gray <= threshold
    ink = int(mask.sum())
    rows = mask.sum(axis=1)
    min_ink_row = max(2, (w + 499) // 500)
    bands = _runs([y for y, value in enumerate(rows) if value >= min_ink_row], 1)
    band_heights = [b - a for a, b in bands]
    gaps = [bands[i + 1][0] - bands[i][1] for i in range(len(bands) - 1)]
    if len(bands) >= 2:
        line_gap_ratio = sum(gaps) / max(1, h)
    else:
        line_gap_ratio = 0.0
    if ink:
        ys, xs = np.nonzero(mask)
        iy0, iy1 = int(ys.min()), int(ys.max()) + 1
        ix0, ix1 = int(xs.min()), int(xs.max()) + 1
        lr = ((ix0) + (w - ix1)) / (2.0 * max(1, w))
        tb = ((iy0) + (h - iy1)) / (2.0 * max(1, h))
        content_w = (ix1 - ix0) / max(1, w)
        edge = float(((xs < 2) | (xs >= w - 2) | (ys < 2) | (ys >= h - 2)).sum()) / ink
    else:
        lr = tb = 1.0
        content_w = 0.0
        edge = 0.0
    # Connected components.
    labeled, count = ndimage.label(mask, structure=np.ones((3, 3), dtype=int))
    if count:
        areas = np.bincount(labeled.ravel())[1:]
        areas = areas[areas >= 2]
        component_count = int(len(areas))
        median_area = float(np.median(areas)) if len(areas) else 0.0
        comp_sizes = [int(x) for x in areas]
    else:
        component_count = 0
        median_area = 0.0
        comp_sizes = []
    eff_h = float(np.median(band_heights)) if band_heights else 0.0
    char_density = ((component_count * eff_h * eff_h) / ink) if ink else 0.0
    # Line relative widths and within-band column extent.
    widths = []
    for a, b in bands:
        cols = np.nonzero(mask[a:b].any(axis=0))[0]
        if cols.size:
            widths.append((int(cols.max()) - int(cols.min()) + 1) / max(1, w))
    line_width_relative = float(np.median(widths)) if widths else 0.0
    # Slope of band x-centroid versus y-centroid (small-angle proxy).
    skew = 0.0
    if len(bands) >= 2:
        xs_centers, ys_centers = [], []
        for a, b in bands:
            sub = mask[a:b]
            cols = np.nonzero(sub.any(axis=0))[0]
            ys2, xs2 = np.nonzero(sub)
            if xs2.size:
                xs_centers.append(float(xs2.mean()))
                ys_centers.append((a + b) / 2.0)
        if len(xs_centers) >= 2:
            x = np.array(xs_centers) / max(1, w)
            y = np.array(ys_centers) / max(1, h)
            if np.ptp(y) > 1e-6:
                slope = float(np.polyfit(y, x, 1)[0])
                skew = abs(slope)
    # Background and blur proxies.
    background = gray[~mask]
    noise = float(background.std() / 255.0) if background.size else 0.0
    q = []
    for qy in (slice(0, max(1, h // 2)), slice(max(1, h // 2), h)):
        for qx in (slice(0, max(1, w // 2)), slice(max(1, w // 2), w)):
            patch = gray[qy, qx]
            q.append(float(patch.mean()))
    bg_nonuniform = float(np.std(q) / 255.0) if q else 0.0
    try:
        import cv2
        blur = float(cv2.Laplacian(gray, cv2.CV_32F).var() / 255.0)
    except Exception:
        gx = np.diff(gray.astype(np.float32), axis=1)
        gy = np.diff(gray.astype(np.float32), axis=0)
        blur = float((gx.var() + gy.var()) / 255.0)
    return {
        "width_px": float(w), "height_px": float(h),
        "aspect_ratio": float(w / max(1, h)),
        "ink_band_count": int(len(bands)),
        "ink_ratio": float(ink / max(1, w * h)),
        "effective_char_height_px": float(eff_h),
        "line_gap_ratio": float(line_gap_ratio),
        "lr_whitespace_ratio": float(lr),
        "tb_whitespace_ratio": float(tb),
        "contrast": float(contrast_range / 255.0),
        "component_size_distribution": comp_sizes,
        "component_count": int(component_count),
        "component_median_area": median_area,
        "char_density_proxy": float(char_density),
        "edge_clipped": float(edge),
        "skew_proxy": float(skew),
        "blur_proxy": float(blur),
        "noise_proxy": float(noise),
        "background_nonuniformity": float(bg_nonuniform),
        "line_width_relative": float(line_width_relative),
        "normalized_content_width": float(content_w),
        "bands_px": [[int(a), int(b)] for a, b in bands],
        "band_heights_px": [int(x) for x in band_heights],
        "line_gaps_px": [int(x) for x in gaps],
    }


def extract_path(path: str | Path) -> dict:
    with Image.open(path) as image:
        return extract_features(image.convert("RGB"))


def extract_cheap_features(image_rgb: np.ndarray | Image.Image) -> dict:
    """P1 cheap geometry: no connected components, blur, skew or density extraction."""
    if isinstance(image_rgb, Image.Image):
        rgb = np.asarray(image_rgb.convert("RGB"), dtype=np.uint8)
    else:
        rgb = np.asarray(image_rgb, dtype=np.uint8)
    h, w = rgb.shape[:2]
    gray = _gray_array(rgb)
    lo, hi = int(gray.min()), int(gray.max())
    threshold = (lo + hi) // 2
    mask = gray <= threshold
    ink = int(mask.sum())
    rows = mask.sum(axis=1)
    min_ink_row = max(2, (w + 499) // 500)
    bands = _runs([y for y, value in enumerate(rows) if value >= min_ink_row], 1)
    band_heights = [b - a for a, b in bands]
    gaps = [bands[i + 1][0] - bands[i][1] for i in range(len(bands) - 1)]
    edge = 0.0
    if ink:
        ys, xs = np.nonzero(mask)
        edge = float(((xs < 2) | (xs >= w - 2) | (ys < 2) | (ys >= h - 2)).sum()) / ink
    return {
        "width_px": float(w), "height_px": float(h),
        "aspect_ratio": float(w / max(1, h)),
        "ink_band_count": int(len(bands)),
        "ink_ratio": float(ink / max(1, w * h)),
        "contrast": float((hi - lo) / 255.0),
        "effective_char_height_px": float(np.median(band_heights)) if band_heights else 0.0,
        "line_gap_ratio": float(sum(gaps) / max(1, h)) if len(bands) >= 2 else 0.0,
        "edge_clipped": float(edge),
    }
