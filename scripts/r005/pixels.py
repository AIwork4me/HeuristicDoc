"""R005 · pixel analysis of a table crop — everything the repair algorithms may derive from the image.

All functions take a binary ink mask (True = ink). Nothing here knows the ground truth.

* ``rules`` — long horizontal / vertical ink runs (table ruling); they are removed before text
  analysis and reported (a ruled table is a different regime for the recogniser).
* ``row_bands`` — text line bands from the horizontal projection of the text mask.
* ``clusters`` — within one band, x-intervals of ink separated by gaps wider than ``tau`` (a
  "text cluster" is what a reader would call one cell's ink on that line).
* ``char_width`` — an estimate of the mean glyph advance, from the bands' heights and the ink
  density, used to make ``tau`` and width checks scale-free.
"""
from __future__ import annotations

import numpy as np


def ink_mask(img, threshold=150):
    """True where the greyscale pixel is darker than ``threshold`` (text is black on white)."""
    g = np.asarray(img.convert("L"))
    return g < threshold


def _runs(bool_row):
    """[(start, end)] of True runs in a 1-D boolean array (end exclusive)."""
    out, start = [], None
    for i, v in enumerate(bool_row):
        if v and start is None:
            start = i
        elif not v and start is not None:
            out.append((start, i)); start = None
    if start is not None:
        out.append((start, len(bool_row)))
    return out


def rules(mask, min_frac=0.5, min_px=40):
    """Horizontal and vertical ruling lines: rows / columns whose ink covers ≥ ``min_frac`` of the
    table's extent. Returns (text_mask_without_rules, h_rules, v_rules)."""
    H, W = mask.shape
    h = [r for r in range(H) if mask[r].mean() >= min_frac and mask[r].sum() >= min_px]
    v = [c for c in range(W) if mask[:, c].mean() >= min_frac and mask[:, c].sum() >= min_px]
    # merge adjacent rule rows/cols into lines
    def merge(idx):
        out = []
        for i in idx:
            if out and i - out[-1][1] <= 1:
                out[-1][1] = i + 1
            else:
                out.append([i, i + 1])
        return [tuple(x) for x in out]
    h_lines, v_lines = merge(h), merge(v)
    text = mask.copy()
    for a, b in h_lines:
        text[max(0, a - 1):b + 1, :] = False
    for a, b in v_lines:
        text[:, max(0, a - 1):b + 1] = False
    return text, h_lines, v_lines


def row_bands(text, min_gap=None):
    """Text line bands [(y0, y1)] from the horizontal projection; gaps smaller than ``min_gap``
    (default 25 % of the median band height) are bridge-joined (diacritics, minus signs)."""
    proj = text.sum(axis=1) > 0
    bands = _runs(proj)
    if not bands:
        return []
    heights = [b - a for a, b in bands]
    med = float(np.median(heights))
    gap = min_gap if min_gap is not None else max(1, int(round(0.25 * med)))
    merged = []
    for a, b in bands:
        if merged and a - merged[-1][1] <= gap:
            merged[-1][1] = b
        else:
            merged.append([a, b])
    return [tuple(x) for x in merged]


def clusters(text, band, tau=None, min_px=2):
    """Ink clusters (x-intervals) inside one band: vertical projection runs, joined across gaps
    narrower than ``tau`` (default 0.35 × band height). Very short runs are dropped."""
    y0, y1 = band
    proj = text[y0:y1].sum(axis=0) > 0
    runs = [r for r in _runs(proj) if r[1] - r[0] >= min_px]
    if not runs:
        return []
    h = y1 - y0
    if tau is None:
        tau = max(3, int(round(0.7 * h)))          # wider than a word space (~0.45–0.55 h), narrower than a cell gap (≥ 1.5 h)
    out = []
    for a, b in runs:
        if out and a - out[-1][1] < tau:
            out[-1][1] = b
        else:
            out.append([a, b])
    return [tuple(x) for x in out]


def char_width(text, bands):
    """Estimate the mean glyph advance (px) from ink density: total ink width of all clusters
    divided by an estimate of the glyph count (band height ~ 0.72 × em for this renderer's fonts;
    CJK glyphs are ~1 em, digits ~0.55 em; the mix is estimated from the mean cluster height)."""
    if not bands:
        return 10.0
    h = float(np.median([b - a for a, b in bands]))
    return max(3.0, 0.6 * h)


def _sharpness(text):
    """Variance of the horizontal projection: high when text lines are horizontal and separated."""
    proj = text.sum(axis=1).astype(float)
    return float(((proj - proj.mean()) ** 2).mean()) if proj.size else 0.0


def deskew(mask, max_deg=2.5, step=0.5):
    """Rotate the ink mask by the angle that maximises the row-projection sharpness. The angle
    search runs on a 2× downsampled mask (coarse ``step``, then ±step at step/5); the full mask is
    rotated once at the chosen angle. Returns (mask, angle). Deterministic; no GT involved."""
    from PIL import Image
    H, W = mask.shape
    small = mask[::2, ::2]
    im = Image.fromarray((small * 255).astype(np.uint8))

    def score(a):
        m2 = np.asarray(im.rotate(a, resample=Image.BILINEAR, expand=True, fillcolor=0)) > 127
        return _sharpness(m2)

    best, best_a = score(0.0), 0.0
    a = -max_deg
    while a <= max_deg + 1e-9:
        sc = score(a)
        if sc > best:
            best, best_a = sc, a
        a += step
    if best_a != 0.0:
        a = best_a - step
        while a <= best_a + step + 1e-9:
            sc = score(a)
            if sc > best:
                best, best_a = sc, a
            a += step / 5
    if best_a == 0.0:
        return mask, 0.0
    full = Image.fromarray((mask * 255).astype(np.uint8))
    m2 = np.asarray(full.rotate(best_a, resample=Image.BILINEAR, expand=True, fillcolor=0)) > 127
    return m2, best_a


def split_bands(text, bands, target):
    """Split bands at the deepest interior projection valleys until ``target`` bands exist; every
    resulting band must stay at least half the median height. Returns the new list or the input."""
    if len(bands) >= target:
        return bands
    proj = text.sum(axis=1)
    med = float(np.median([b - a for a, b in bands])) if bands else 0.0
    cands = []
    for bi, (a, b) in enumerate(bands):
        if b - a < 1.8 * med:
            continue
        for y in range(a + int(0.45 * med), b - int(0.45 * med)):
            v = int(proj[y])
            if v <= proj[y - 1] and v <= proj[y + 1]:
                cands.append((v, y, bi))
    cands.sort(key=lambda t: (t[0], t[1]))
    cuts = {}
    for v, y, bi in cands:
        a, b = bands[bi]
        pts = sorted([a] + cuts.get(bi, []) + [y, b])
        if min(pts[i + 1] - pts[i] for i in range(len(pts) - 1)) < 0.5 * med:
            continue
        cuts.setdefault(bi, []).append(y)
        if len(bands) + sum(len(x) for x in cuts.values()) >= target:
            break
    new = []
    for bi, (a, b) in enumerate(bands):
        prev = a
        for y in sorted(cuts.get(bi, [])):
            new.append((prev, y)); prev = y
        new.append((prev, b))
    return new if len(new) == target else bands


def analyse(img, target_rows=None, deskew_enabled=True):
    """The whole pixel context of one table crop (what an algorithm receives).
    ``target_rows`` (the grid's row count, a legitimate input) enables deskew + band splitting."""
    mask = ink_mask(img)
    text, h_lines, v_lines = rules(mask)
    angle = 0.0
    if deskew_enabled and target_rows is not None:
        bands0 = row_bands(text)
        if len(bands0) != target_rows:
            text2, ang = deskew(text)
            if ang != 0.0:
                text, angle = text2, ang
                text, h_lines, v_lines = rules(text2 * 1)
    bands = row_bands(text)
    if target_rows is not None and len(bands) != target_rows:
        bands = split_bands(text, bands, target_rows)
    cw = char_width(text, bands)
    cl = [clusters(text, b) for b in bands]
    return {"mask": mask, "text": text, "h_rules": h_lines, "v_rules": v_lines, "bands": bands, "clusters": cl,
            "char_w": cw, "size": (mask.shape[1], mask.shape[0]), "deskew_deg": round(angle, 3),
            "ruled": bool(len(v_lines) >= 2 or len(h_lines) >= 3)}   # a grid / hline table; a mere header rule does not count
