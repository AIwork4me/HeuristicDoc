"""Independent R006 offline glyph template backend (no model, no network, no external package)."""
from __future__ import annotations

import math
import os
import string
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

FONT_NAMES = ("msyh.ttc", "msyhbd.ttc", "arial.ttf", "arialbd.ttf", "times.ttf",
              "timesbd.ttf", "consola.ttf", "calibri.ttf", "segoeui.ttf", "tahoma.ttf")
FONT_SIZES = (18, 22, 26, 30)
CHARS = string.digits + string.ascii_letters + ".,-+%()/:"
SIZE = 32
INNER = 24


def _font_dir():
    return Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"


def glyph_feature(mask):
    """Normalized gradient histogram + foreground density for one glyph image."""
    m = np.asarray(mask, dtype=np.float32)
    if m.ndim == 3:
        m = m.max(axis=2)
    m = (m > 0.04).astype(np.float32)
    ys, xs = np.where(m)
    if len(xs) == 0:
        return None
    crop = m[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    h, w = crop.shape
    scale = INNER / max(h, w)
    nw = max(1, int(round(w * scale)))
    nh = max(1, int(round(h * scale)))
    arr = np.asarray(Image.fromarray((crop * 255).astype(np.uint8)).resize((nw, nh), Image.BILINEAR), dtype=np.float32) / 255.0
    canvas = np.zeros((SIZE, SIZE), dtype=np.float32)
    ox, oy = (SIZE - nw) // 2, (SIZE - nh) // 2
    canvas[oy:oy + nh, ox:ox + nw] = arr
    gy, gx = np.gradient(canvas)
    mag = np.hypot(gx, gy)
    bins = np.clip(((np.arctan2(gy, gx) + math.pi) / (2 * math.pi) * 8).astype(int), 0, 7)
    cells = 4
    step = SIZE // cells
    grad = np.zeros((cells, cells, 8), dtype=np.float32)
    for i in range(cells):
        for j in range(cells):
            mm = mag[i * step:(i + 1) * step, j * step:(j + 1) * step]
            bb = bins[i * step:(i + 1) * step, j * step:(j + 1) * step]
            for k in range(8):
                grad[i, j, k] = mm[bb == k].sum()
    dens = canvas.reshape(8, SIZE // 8, 8, SIZE // 8).mean(axis=(1, 3))
    v = np.concatenate([grad.ravel(), dens.ravel() * 2.0])
    n = np.linalg.norm(v)
    return v / (n + 1e-8)


def _render_char(ch, font_path, size):
    font = ImageFont.truetype(str(font_path), size)
    im = Image.new("L", (80, 80), 255)
    ImageDraw.Draw(im).text((8, 8), ch, font=font, fill=0)
    mask = np.asarray(im) < 128
    return glyph_feature(mask)


class TemplateBank:
    def __init__(self, fonts=None, sizes=None, chars=None):
        self.fonts = tuple(fonts or FONT_NAMES)
        self.sizes = tuple(sizes or FONT_SIZES)
        self.chars = chars or CHARS
        self.by_char = {}
        self.font_records = []
        for name in self.fonts:
            p = _font_dir() / name
            if not p.is_file():
                continue
            self.font_records.append({"name": name, "bytes": p.stat().st_size})
            for size in self.sizes:
                for ch in self.chars:
                    try:
                        v = _render_char(ch, p, size)
                    except Exception:
                        v = None
                    if v is not None:
                        self.by_char.setdefault(ch, []).append(v)
        self.by_char = {c: np.stack(v) for c, v in self.by_char.items() if v}

    def score_dict(self, feature):
        if feature is None:
            return {}
        return {c: float((m @ feature).max()) for c, m in self.by_char.items()}

    def best(self, feature):
        scores = self.score_dict(feature)
        if not scores:
            return None, None, []
        ordered = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
        return ordered[0][0], ordered[0][1], ordered

    def score_char(self, ch, feature):
        m = self.by_char.get(ch)
        if m is None or feature is None:
            return None
        return float((m @ feature).max())


_BANK = None


def get_bank():
    global _BANK
    if _BANK is None:
        _BANK = TemplateBank()
    return _BANK


class SegmentSet:
    """Vertical ink runs of one table cell, with helpers for merged character edges."""
    def __init__(self, mask):
        self.mask = np.asarray(mask, dtype=bool)
        proj = self.mask.any(axis=0)
        runs = []
        start = None
        for i, v in enumerate(proj):
            if v and start is None:
                start = i
            elif not v and start is not None:
                runs.append((start, i))
                start = None
        if start is not None:
            runs.append((start, len(proj)))
        self.segments = []
        for x0, x1 in runs:
            ys = np.where(self.mask[:, x0:x1].any(axis=1))[0]
            if len(ys) == 0:
                continue
            y0, y1 = int(ys.min()), int(ys.max()) + 1
            self.segments.append({"x0": x0, "x1": x1, "y0": y0, "y1": y1})

    def __len__(self):
        return len(self.segments)

    def feature(self, i, j):
        s0, s1 = self.segments[i], self.segments[j]
        y0 = min(s["y0"] for s in self.segments[i:j + 1])
        y1 = max(s["y1"] for s in self.segments[i:j + 1])
        return glyph_feature(self.mask[y0:y1, s0["x0"]:s1["x1"]])

    def aspect(self, i, j):
        s0, s1 = self.segments[i], self.segments[j]
        h = max(s["y1"] for s in self.segments[i:j + 1]) - min(s["y0"] for s in self.segments[i:j + 1])
        w = s1["x1"] - s0["x0"]
        return w / max(1, h)


def _group_feature(seg, i, j):
    return seg.feature(i, j) if seg.aspect(i, j) <= 1.75 else None


def free_decode(seg, bank, max_group=3, merge_penalty=0.04):
    """Free maximum-score path; edges may merge 1..max_group adjacent runs into one glyph."""
    n = len(seg)
    if n == 0:
        return {"text": "", "score": 0.0, "path": [], "scores": [], "edges": []}
    best = [None] * (n + 1)
    best[0] = (0.0, "", [], [], [])
    for i in range(n):
        if best[i] is None:
            continue
        for j in range(i, min(n, i + max_group)):
            v = _group_feature(seg, i, j)
            if v is None:
                continue
            ch, score, ordered = bank.best(v)
            if ch is None:
                continue
            cand = best[i][0] + score - merge_penalty * (j - i)
            if best[j + 1] is None or cand > best[j + 1][0]:
                best[j + 1] = (cand, best[i][1] + ch, best[i][2] + [(i, j)],
                               best[i][3] + [score], best[i][4] + [ordered[:2]])
    if best[n] is None:
        return {"text": None, "score": None, "path": [], "scores": [], "edges": []}
    score, text, path, scores, edges = best[n]
    return {"text": text, "score": float(score), "path": path,
            "scores": [float(x) for x in scores], "edges": edges}


def constrained_decode(seg, text, bank, max_group=3, merge_penalty=0.04, length_penalty=0.02):
    """Path that must consume every segment and every character of ``text``."""
    if not text or not all(c in CHARS for c in text):
        return None
    n, m = len(seg), len(text)
    if n == 0:
        return None
    dp = {(0, 0): 0.0}
    parent = {}
    for k in range(m):
        for i in range(n):
            cur = dp.get((i, k))
            if cur is None:
                continue
            for j in range(i, min(n, i + max_group)):
                v = _group_feature(seg, i, j)
                if v is None:
                    continue
                score = bank.score_char(text[k], v)
                if score is None:
                    continue
                cand = cur + score - merge_penalty * (j - i)
                key = (j + 1, k + 1)
                if cand > dp.get(key, -1e9):
                    dp[key] = cand
                    parent[key] = (i, k)
    if (n, m) not in dp:
        return None
    raw = float(dp[(n, m)])
    return {"score": float(raw - length_penalty * m), "raw_score": raw, "text": text,
            "mean_similarity": float(raw / max(1, m))}
