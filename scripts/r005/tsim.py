"""R005 · Table Simulator — the semantic structure is defined first, the pixels are drawn afterwards.

A ``Spec`` describes a table completely: the grid (rows × columns with colspans / rowspans), the
header levels, every column's content class and alignment, widths, gaps, borders, font and row
heights. ``render`` turns it into a PNG plus a ground-truth record: the grid, the header path that
binds every body cell, the numeric annotations (value / unit / sign) of every cell, the pixel boxes
of every cell and the column / row boundaries. The boxes are for the judge and the demo only —
the repair algorithms never see them (they get the pixels, the raw OTSL and nothing else).

Twelve template families cover the situations named in task/R005/TASK.md §3.2; geometric variants
(scale, white padding, skew + light noise) are applied to the rendered image, the structure is
untouched. Fonts come from the R004 renderer (``scripts.r004.sim.FontSpec``) so glyph fallback and
font identity are identical to the previous round.
"""
from __future__ import annotations

import hashlib
import json
import random
import re
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from scripts.r004.sim import FontSpec, font_record

SCHEMA = "hd.r005.tablesim.v1"
SEED_SALT = "heuristicdoc-r005-tsim-v1"
TEMPLATES = ["borderless_right_numeric", "ruled_full", "merged_header", "multi_level_header", "legit_empty_col",
             "sparse", "irregular_widths", "multiline", "numeric_formats", "mixed_lang", "size_density",
             "merged_body"]
FAMILIES = {                      # the 12 coverage situations of TASK §3.2 → templates that carry them
    "borderless_right_aligned_numeric": ["borderless_right_numeric", "irregular_widths"],
    "ruled": ["ruled_full", "merged_body"],
    "merged_header": ["merged_header"],
    "multi_level_header": ["multi_level_header"],
    "legit_empty_column": ["legit_empty_col"],
    "sparse_partial_empty": ["sparse", "legit_empty_col"],
    "irregular_widths_gaps": ["irregular_widths", "borderless_right_numeric"],
    "multiline_cells": ["multiline"],
    "negative_decimal_percent_amount_unit": ["numeric_formats", "borderless_right_numeric"],
    "mixed_language": ["mixed_lang"],
    "size_density": ["size_density", "sparse"],
    "geometry": ["*"],
}
VARIANTS = ["orig", "scale_pad", "skew_noise"]

CJK_NAMES = ["冷轧钢板", "铝合金型材", "聚碳酸酯板", "不锈钢管件", "铜芯电缆", "环氧树脂", "丁腈橡胶", "硼硅玻璃", "碳纤维板材",
             "钛合金棒材", "陶瓷绝缘子", "镍氢电池组", "轴承钢球", "石墨垫片", "硅胶密封圈", "聚丙烯薄膜", "氧化铝陶瓷", "钨丝",
             "镀锌铁丝", "ABS 外壳", "尼龙齿轮", "石英晶振", "钕铁硼磁体", "钛白粉", "纯碱", "甲醇", "丙酮", "乙酸乙酯"]
EN_NAMES = ["Cold-rolled steel", "Aluminium profile", "Polycarbonate sheet", "Stainless tube", "Copper cable", "Epoxy resin",
            "Nitrile rubber", "Borosilicate glass", "Carbon fibre panel", "Titanium rod", "Ceramic insulator", "NiMH pack",
            "Bearing ball", "Graphite gasket", "Seal ring", "PP film", "Alumina ceramic", "Tungsten wire", "Galvanised wire",
            "ABS housing", "Nylon gear", "Quartz crystal", "NdFeB magnet", "Titanium dioxide", "Soda ash", "Methanol", "Acetone"]
EN_HEADERS = ["Item", "Material", "Description", "Qty", "Quantity", "Unit price", "Price", "Amount", "Total", "Stock", "Unit",
              "Rate", "Share", "Delta", "Balance", "Note", "Remarks", "Code", "Batch", "Date", "Discount", "Net", "Gross"]
CN_HEADERS = ["项目", "材料", "规格", "数量", "单价", "金额", "合计", "库存", "单位", "比率", "占比", "增减", "余额", "备注", "编号",
              "批次", "日期", "折扣", "净重", "毛重", "产地", "型号"]
UNITS = ["kg", "mm", "m", "L", "%", "°C", "kWh", "mg", "t", "件", "套", "台", "m²", "m³", "g/cm³", "MPa", "h"]
PLACES = ["华东", "华南", "华北", "西南", "东北", "西北", "华中", "海外"]
MONTHS = ["2025-01", "2025-02", "2025-03", "2025-04", "2025-05", "2025-06", "2025-07", "2025-08", "2025-09", "2025-10", "2025-11", "2025-12"]
BATCHES = ["B24A", "B24B", "B25A", "B25B", "B25C", "C24A", "C25A", "D24A", "D25A", "E25A"]


def stable_seed(*parts):
    return int.from_bytes(hashlib.sha256((SEED_SALT + "|" + "|".join(str(p) for p in parts)).encode("utf8")).digest()[:8], "big")


# ---------------------------------------------------------------------------------------------
# content classes
# ---------------------------------------------------------------------------------------------

class Column:
    """One column: content class, alignment, relative width."""

    def __init__(self, kind, header, align=None, width=1.0, empty_prob=0.0, lang="cn"):
        self.kind, self.header, self.width, self.empty_prob, self.lang = kind, header, width, empty_prob, lang
        self.align = align or {"int": "r", "dec": "r", "neg": "r", "pct": "r", "amount": "r", "unit": "c", "name": "l", "desc": "l",
                               "en": "l", "date": "c", "code": "l", "note": "l", "place": "l", "int_unit": "r"}[kind]

    def value(self, rng):
        """(text, annotation) for one body cell."""
        k = self.kind
        if k == "int":
            v = rng.randrange(0, 5000); return f"{v:,}", {"value": v, "unit": "", "sign": 1 if v >= 0 else -1}
        if k == "dec":
            nd = rng.choice([1, 2, 3])
            v = round(rng.uniform(0, 1000), nd)
            return f"{v:.{nd}f}", {"value": v, "unit": "", "sign": 1}
        if k == "neg":
            v = round(rng.uniform(-500, 500), 2); return ("−" if v < 0 else "") + f"{abs(v):.2f}", {"value": v, "unit": "", "sign": -1 if v < 0 else 1}
        if k == "pct":
            v = round(rng.uniform(0, 100), 1); return f"{v}%", {"value": v, "unit": "%", "sign": 1}
        if k == "amount":
            cents = rng.randrange(1250, 9_999_999); sign = -1 if rng.random() < 0.25 else 1; cents *= sign
            t = ("−" if cents < 0 else "") + f"{abs(cents) // 100:,}.{abs(cents) % 100:02d}"
            return t, {"value": cents / 100, "unit": "元", "sign": sign}
        if k == "unit":
            u = rng.choice(UNITS); return u, {"value": None, "unit": u, "sign": 0}
        if k == "int_unit":
            v = rng.randrange(1, 999); u = rng.choice(UNITS[:8]); return f"{v} {u}", {"value": v, "unit": u, "sign": 1}
        if k == "name":
            pool = CJK_NAMES if self.lang == "cn" else EN_NAMES; v = rng.choice(pool); return v, {"value": None, "unit": "", "sign": 0}
        if k == "desc":
            if self.lang == "en":
                v = " ".join(rng.sample(EN_NAMES, 2)) + " " + rng.choice(["for line A", "grade II", "(Q3)", "per pallet", "with certificate", "revised"])
            else:
                v = rng.choice(CJK_NAMES) + " " + rng.choice(["高碳铬", "食品级", "工业级", "ASTM A276", "GB/T 1220", "表面阳极氧化"]) + " " + rng.choice(["5 mm", "12 × 24", "批次一致", "含证书"])
            return v, {"value": None, "unit": "", "sign": 0}
        if k == "en":
            v = rng.choice(EN_NAMES); return v, {"value": None, "unit": "", "sign": 0}
        if k == "date":
            v = rng.choice(MONTHS); return v, {"value": None, "unit": "", "sign": 0}
        if k == "code":
            v = rng.choice(BATCHES); return v, {"value": None, "unit": "", "sign": 0}
        if k == "place":
            v = rng.choice(PLACES); return v, {"value": None, "unit": "", "sign": 0}
        if k == "note":
            v = rng.choice(["合格", "待检", "已复核", "紧急", "正常", "OK", "待定", "退回", "—"]); return v, {"value": None, "unit": "", "sign": 0}
        raise ValueError(k)


class Spec:
    """A complete table: columns, body rows, header tree (levels), spans, style."""

    def __init__(self, template, columns, n_rows, header_levels=1, groups=None, border="hlines", lang="cn",
                 col_gap=28, font_size=22, row_h=None, pad=12, lines_in_cell=1, body_rowspans=None, header_align="l"):
        self.template, self.columns, self.n_rows = template, columns, n_rows
        self.split, self.index = None, None                  # filled by build()
        self.header_levels, self.groups, self.border, self.lang = header_levels, groups, border, lang
        self.col_gap, self.font_size, self.pad = col_gap, font_size, pad
        self.row_h = row_h or int(font_size * 1.75)
        self.lines_in_cell, self.body_rowspans, self.header_align = lines_in_cell, body_rowspans or [], header_align

    # ---- header tree -----------------------------------------------------------------------
    def header_rows(self):
        """Header rows as cell lists [{text, colspan}] that tile the columns; top levels come from ``groups``."""
        cols = self.columns
        leaf = [{"text": c.header, "colspan": 1} for c in cols]
        if self.header_levels == 1:
            return [leaf]
        # groups: [(start, span, text), ...] for level 1 (and nested for level 3 via a second list)
        top = [{"text": g[2], "colspan": g[1]} for g in self.groups]
        rows = [top]
        if self.header_levels == 3:
            mid = []
            for start, span, text in self.groups:
                inner = max(1, span // 2)
                mid.append({"text": f"{text} A", "colspan": inner})
                if span - inner > 0:
                    mid.append({"text": f"{text} B", "colspan": span - inner})
            rows.append(mid)
        rows.append(leaf)
        return rows

    def header_path(self, col):
        """Binding of a body column: the header texts from the top level down to the leaf."""
        path = []
        rows = self.header_rows()
        for row in rows[:-1]:
            c = 0
            for cell in row:
                if c <= col < c + cell["colspan"]:
                    path.append(cell["text"]); break
                c += cell["colspan"]
        path.append(self.columns[col].header)
        return path

    # ---- body -------------------------------------------------------------------------------
    def body_rows(self, rng):
        rows, ann = [], []
        for r in range(self.n_rows):
            row, a = [], []
            for c, col in enumerate(self.columns):
                text, an = col.value(rng)
                if col.empty_prob and rng.random() < col.empty_prob:
                    text, an = "", {"value": None, "unit": "", "sign": 0}
                row.append({"text": text, "colspan": 1, "rowspan": 1}); a.append(an)
            rows.append(row); ann.append(a)
        # body rowspans: merge the first column over consecutive rows where requested
        for (r0, span) in self.body_rowspans:
            if r0 + span <= len(rows):
                rows[r0][0]["rowspan"] = span
                for k in range(1, span):
                    rows[r0 + k][0]["text"], rows[r0 + k][0]["rowspan"] = "", 0
        return rows, ann


# ---------------------------------------------------------------------------------------------
# the twelve templates
# ---------------------------------------------------------------------------------------------

def _pick_headers(lang, k, rng, pool_extra=()):
    pool = list(dict.fromkeys(list(EN_HEADERS if lang == "en" else CN_HEADERS) + list(pool_extra)))
    return rng.sample(pool, k)


def t_borderless_right_numeric(rng, lang="cn"):
    """The R004 situation, generalised: no vertical rules, numbers right-aligned with left-aligned
    headers, one rule under the header and one at the bottom; 3–6 columns."""
    k = rng.choice([3, 4, 4, 5, 6])
    kinds = ["name"] + [rng.choice(["int", "dec", "neg", "amount", "pct"]) for _ in range(k - 2)] + [rng.choice(["unit", "int_unit", "note", "place"])]
    hs = _pick_headers(lang, k, rng)
    cols = []
    for i, (kd, h) in enumerate(zip(kinds, hs)):
        cols.append(Column(kd, h, width=rng.uniform(1.4, 2.4) if kd in ("int", "dec", "neg", "amount", "pct") and rng.random() < 0.6 else rng.uniform(0.9, 1.3), lang=lang))
    return Spec("borderless_right_numeric", cols, rng.randrange(3, 10), border="header_line", lang=lang, col_gap=rng.uniform(20, 44))


def t_ruled_full(rng, lang="cn"):
    k = rng.choice([3, 4, 5, 6])
    kinds = ["name"] + [rng.choice(["int", "dec", "neg", "pct", "amount", "unit", "date", "note"]) for _ in range(k - 1)]
    hs = _pick_headers(lang, k, rng)
    cols = [Column(kd, h, width=rng.uniform(1.0, 1.8), lang=lang) for kd, h in zip(kinds, hs)]
    return Spec("ruled_full", cols, rng.randrange(3, 11), border="full", lang=lang, col_gap=rng.uniform(18, 30))


def _grouped(rng, levels, lang):
    k = rng.choice([4, 5, 6])
    kinds = ["name"] + [rng.choice(["int", "dec", "neg", "pct", "amount"]) for _ in range(k - 2)] + ["unit"]
    hs = _pick_headers(lang, k, rng)
    cols = [Column(kd, h, width=rng.uniform(1.0, 1.7), lang=lang) for kd, h in zip(kinds, hs)]
    split = rng.randint(2, k - 2)
    groups = [(1, split, rng.choice(["计量信息", "Measurement", "本期", "Current"]) if lang == "cn" or rng.random() < 0.5 else "Group A"),
              (1 + split, k - 1 - split, rng.choice(["金额信息", "Amounts", "上期", "Previous"]) if lang == "cn" or rng.random() < 0.5 else "Group B")]
    groups = [g for g in groups if g[1] > 0]
    # the first column gets its own top cell spanning the remaining columns
    used = sum(g[1] for g in groups)
    if used < k:
        groups.insert(0, (0, 1, cols[0].header + "类"))
    return Spec("merged_header" if levels == 2 else "multi_level_header", cols, rng.randrange(3, 9), header_levels=levels, groups=groups,
                border=rng.choice(["full", "hlines"]), lang=lang, body_rowspans=[(0, 2)] if rng.random() < 0.3 and rng.randrange(3, 9) >= 3 else [])


def t_merged_header(rng, lang="cn"):
    return _grouped(rng, 2, lang)


def t_multi_level_header(rng, lang="cn"):
    return _grouped(rng, 3, lang)


def t_legit_empty_col(rng, lang="cn"):
    """A column that is legitimately empty in every data row (or in most of them): must be preserved."""
    base = t_ruled_full(rng, lang) if rng.random() < 0.5 else t_borderless_right_numeric(rng, lang)
    c = rng.randrange(1, len(base.columns))
    base.columns[c] = Column("note", rng.choice(["备注", "Remarks", "批注", "Comments", "复核", "Checked"]), empty_prob=1.0 if rng.random() < 0.7 else 0.85, lang=lang)
    base.template = "legit_empty_col"
    return base


def t_sparse(rng, lang="cn"):
    k = rng.choice([3, 4, 5, 6])
    kinds = ["name"] + [rng.choice(["int", "dec", "neg", "pct", "amount", "unit", "date", "note", "place"]) for _ in range(k - 1)]
    hs = _pick_headers(lang, k, rng)
    cols = [Column(kd, h, width=rng.uniform(1.0, 1.7), empty_prob=0.0 if i == 0 else rng.uniform(0.2, 0.5), lang=lang) for i, (kd, h) in enumerate(zip(kinds, hs))]
    return Spec("sparse", cols, rng.randrange(4, 11), border=rng.choice(["full", "hlines", "header_line", "none"]), lang=lang)


def t_irregular_widths(rng, lang="cn"):
    k = rng.choice([3, 4, 5, 6, 7])
    kinds = ["name"] + [rng.choice(["int", "dec", "neg", "amount", "pct", "unit", "date"]) for _ in range(k - 1)]
    hs = _pick_headers(lang, k, rng)
    cols = [Column(kd, h, width=rng.uniform(0.7, 3.2), lang=lang) for kd, h in zip(kinds, hs)]
    return Spec("irregular_widths", cols, rng.randrange(3, 9), border=rng.choice(["none", "header_line", "hlines"]), lang=lang,
                col_gap=rng.uniform(10, 70), header_align=rng.choice(["l", "c"]))


def t_multiline(rng, lang="cn"):
    k = rng.choice([3, 4])
    kinds = ["name", "desc"] + [rng.choice(["int", "dec", "amount", "note", "place"]) for _ in range(k - 2)]
    hs = _pick_headers(lang, k, rng)
    cols = [Column(kd, h, width=rng.uniform(1.2, 1.8), lang=lang) for kd, h in zip(kinds, hs)]
    cols[1] = Column("desc", hs[1], width=1.0, lang=lang)
    return Spec("multiline", cols, rng.randrange(3, 7), border=rng.choice(["full", "hlines"]), lang=lang, lines_in_cell=2,
                row_h=int(22 * 2.6), col_gap=rng.uniform(18, 30))


def t_numeric_formats(rng, lang="cn"):
    k = rng.choice([4, 5, 6])
    kinds = ["name"] + [rng.choice(["neg", "pct", "amount", "dec", "int"]) for _ in range(k - 1)]
    hs = _pick_headers(lang, k, rng)
    cols = [Column(kd, h, width=rng.uniform(1.3, 2.2), lang=lang) for kd, h in zip(kinds, hs)]
    return Spec("numeric_formats", cols, rng.randrange(3, 9), border=rng.choice(["header_line", "hlines", "full"]), lang=lang)


def t_mixed_lang(rng, lang="cn"):
    k = rng.choice([4, 5])
    kinds = ["name", "en", "int", "amount", "unit", "date", "pct"][:k]
    hs = _pick_headers("en", k, rng)
    cols = []
    for kd, h in zip(kinds, hs):
        c = Column(kd, h, width=rng.uniform(1.2, 2.0), lang="cn" if kd == "name" else "en")
        cols.append(c)
    return Spec("mixed_lang", cols, rng.randrange(3, 9), border=rng.choice(["full", "hlines", "header_line", "none"]), lang="mixed")


def t_size_density(rng, lang="cn"):
    k = rng.choice([2, 3, 7, 8, 10])
    kinds = ["name"] + [rng.choice(["int", "dec", "unit", "note", "date", "code", "place", "pct"]) for _ in range(k - 1)]
    hs = _pick_headers(lang, k, rng)
    fs = rng.choice([16, 18, 22, 26])
    cols = [Column(kd, h, width=rng.uniform(0.8, 1.5), lang=lang) for kd, h in zip(kinds, hs)]
    return Spec("size_density", cols, rng.randrange(2, 13), border=rng.choice(["full", "hlines", "none", "header_line"]), lang=lang,
                font_size=fs, col_gap=rng.uniform(12, 40))


def t_merged_body(rng, lang="cn"):
    """A ruled table whose first column has vertically merged cells (rowspan)."""
    base = t_ruled_full(rng, lang)
    base.template = "merged_body"
    base.body_rowspans = [(0, 2), (2, 3)][: 2 if base.n_rows >= 5 else 1]
    return base


GENERATORS = {t.__name__[2:]: t for t in (t_borderless_right_numeric, t_ruled_full, t_merged_header, t_multi_level_header, t_legit_empty_col,
                                          t_sparse, t_irregular_widths, t_multiline, t_numeric_formats, t_mixed_lang, t_size_density, t_merged_body)}


def build(split, index):
    """The spec of one source: template and language chosen by a seeded RNG; content filled in render()."""
    rng = random.Random(stable_seed(split, index, "spec"))
    template = TEMPLATES[index % len(TEMPLATES)] if rng.random() < 0.7 else rng.choice(TEMPLATES)
    lang = "en" if rng.random() < 0.3 else "cn"
    spec = GENERATORS[template](rng, lang)
    spec.split, spec.index = split, index
    return spec


# ---------------------------------------------------------------------------------------------
# rendering
# ---------------------------------------------------------------------------------------------

def _wrap(draw, text, fnt, max_w):
    lines, cur, w = [], "", 0.0
    for ch in text:
        cw = fnt.width(draw, ch)
        if w + cw > max_w and cur:
            lines.append(cur); cur, w = ch, cw
        else:
            cur += ch; w += cw
    if cur:
        lines.append(cur)
    return lines or [""]


def render(spec, rng):
    """Draw the spec on a white canvas. Returns (image, gt).

    Column widths: the natural width (widest text in the column, header included) plus padding,
    plus extra room for columns with width factor > 1 (right-aligned numeric columns get that room
    on the left, which is the whitespace that fooled the recogniser in R004). Group header cells
    must fit their span, so the last column of a narrow span is widened.
    """
    fs = spec.font_size
    f_body, f_head = FontSpec(fs), FontSpec(fs, bold=True)
    pad = spec.pad
    hdr_rows = spec.header_rows()
    body_rows, ann = spec.body_rows(rng)
    n_cols = len(spec.columns)
    line_h = int(fs * 1.3)

    def cell_lines(text, fnt, d, avail):
        if not text:
            return [""]
        if spec.lines_in_cell > 1:
            return _wrap(d, text, fnt, avail)
        return [text]

    # ---- natural widths on a scratch canvas
    W, H = 3200, 2600
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    nat = [0.0] * n_cols
    for row in hdr_rows:
        c = 0
        for cell in row:
            w = f_head.width(d, cell["text"]) if cell["text"] else 0.0
            if cell["colspan"] == 1:
                nat[c] = max(nat[c], w)
            c += cell["colspan"]
    for row in body_rows:
        for c, cell in enumerate(row):
            if cell["text"]:
                nat[c] = max(nat[c], f_body.width(d, cell["text"]))
    col_w = []
    for c in range(n_cols):
        w = nat[c] + 2 * pad
        f = spec.columns[c].width
        if f > 1.0:
            w += (f - 1.0) * max(nat[c], fs)
        if spec.lines_in_cell > 1 and spec.columns[c].kind == "desc":
            w = 0.5 * nat[c] + 2 * pad                      # deliberately narrow: the text wraps onto 2–3 lines
        col_w.append(max(w, 3 * fs))
    # group header cells must fit
    for row in hdr_rows[:-1]:
        c = 0
        for cell in row:
            need = (f_head.width(d, cell["text"]) + 2 * pad if cell["text"] else 0.0) - sum(col_w[c:c + cell["colspan"]]) - spec.col_gap * (cell["colspan"] - 1)
            if need > 0:
                col_w[c + cell["colspan"] - 1] += need
            c += cell["colspan"]
    gap = spec.col_gap
    table_w = sum(col_w) + gap * (n_cols - 1)
    x0 = 20
    xs = [x0]
    for w in col_w[:-1]:
        xs.append(xs[-1] + w + gap)
    # ---- row heights depend on wrapped lines
    all_rows = hdr_rows + body_rows
    row_hs = []
    for r, row in enumerate(all_rows):
        lines = 1
        c = 0
        for cell in row:
            if cell.get("rowspan", 1) == 0:
                c += 1; continue
            avail = sum(col_w[c:c + cell["colspan"]]) + gap * (cell["colspan"] - 1) - 2 * pad
            lines = max(lines, len(cell_lines(cell["text"], f_head if r < len(hdr_rows) else f_body, d, avail)))
            c += cell["colspan"]
        row_hs.append(max(spec.row_h, line_h * lines))
    y = 20
    ys = []
    for h in row_hs[:-1]:
        ys.append(y); y += h
    ys.append(y)
    table_h = sum(row_hs)
    # ---- draw
    cells_out = []
    for r, row in enumerate(all_rows):
        c = 0
        for cell in row:
            if cell.get("rowspan", 1) == 0:
                c += 1; continue
            rs, cs = cell.get("rowspan", 1), cell["colspan"]
            bx0 = xs[c]; bx1 = xs[c + cs - 1] + col_w[c + cs - 1]
            by0 = ys[r]; by1 = ys[r + rs - 1] + row_hs[r + rs - 1]
            is_head = r < len(hdr_rows)
            fnt = f_head if is_head else f_body
            align = spec.header_align if is_head else spec.columns[c].align
            if cell["text"]:
                avail = bx1 - bx0 - 2 * pad
                lines = cell_lines(cell["text"], fnt, d, avail)
                total = line_h * len(lines)
                ty = by0 + (by1 - by0 - total) // 2 + int(fs * 0.12)
                for ln in lines:
                    tw = fnt.width(d, ln)
                    tx = bx1 - pad - tw if align == "r" else (bx0 + bx1 - tw) // 2 if align == "c" else bx0 + pad
                    fnt.draw(d, (tx, ty), ln, "black")
                    cells_out.append({"row": r, "col": c, "text": ln, "box": [tx, ty, tx + tw, ty + fs], "align": align, "header": is_head})
                    ty += line_h
            if spec.border == "full":
                d.rectangle([bx0, by0, bx1, by1], outline="black", width=2)
            c += cs
        if spec.border == "hlines" and r > 0:
            d.line([x0, ys[r], x0 + table_w, ys[r]], fill="black", width=2)
    hdr_bottom = ys[len(hdr_rows) - 1] + row_hs[len(hdr_rows) - 1]
    if spec.border in ("hlines", "header_line"):
        d.line([x0, hdr_bottom, x0 + table_w, hdr_bottom], fill="black", width=2)
    if spec.border in ("hlines", "header_line"):
        d.line([x0, ys[-1] + row_hs[-1], x0 + table_w, ys[-1] + row_hs[-1]], fill="black", width=2)
    # ---- crop to the table with a margin
    m = 14
    ox, oy = max(0, x0 - m), max(0, 20 - m)
    img = img.crop((ox, oy, min(W, x0 + table_w + m), min(H, 20 + table_h + m)))
    for c in cells_out:
        c["box"] = [c["box"][0] - ox, c["box"][1] - oy, c["box"][2] - ox, c["box"][3] - oy]
    # ---- ground truth
    grid = [[{"text": cell["text"], "colspan": cell["colspan"], "rowspan": cell.get("rowspan", 1)} for cell in row] for row in all_rows]
    n_body = len(body_rows)
    annot = [{"row": len(hdr_rows) + r, "col": c, **ann[r][c]} for r in range(n_body) for c in range(n_cols)]
    gt = {"schema": SCHEMA, "split": spec.split, "index": spec.index, "template": spec.template, "lang": spec.lang,
          "n_rows": len(grid), "n_cols": n_cols, "header_levels": spec.header_levels, "header_rows": len(hdr_rows),
          "border": spec.border, "align": [c.align for c in spec.columns], "col_kind": [c.kind for c in spec.columns],
          "grid": grid, "header_paths": [spec.header_path(c) for c in range(n_cols)], "annotations": annot,
          "column_x": [[a - ox, b - ox] for a, b in zip(xs, [x + w for x, w in zip(xs, col_w)])],
          "row_y": [[ys[r] - oy, ys[r] + row_hs[r] - oy] for r in range(len(row_hs))],
          "cell_boxes": cells_out, "font": font_record("".join(c["text"] for row in grid for c in row)),
          "size": [img.size[0], img.size[1]]}
    return img, gt


def apply_variant(img, name, rng):
    """Geometric variant applied to the rendered image; the structure (GT) is untouched.
    Returns the new image and a short description. Scale / pad / skew are computed on the rounded
    actual size, never cascaded from another variant."""
    if name == "orig":
        return img, "original render"
    if name == "scale_pad":
        s = rng.uniform(0.7, 0.85)
        w, h = img.size
        im2 = img.resize((max(1, int(round(w * s))), max(1, int(round(h * s)))), Image.LANCZOS)
        pw = int(round(im2.size[0] * rng.uniform(0.1, 0.2)))
        canvas = Image.new("RGB", (im2.size[0] + pw, im2.size[1]), "white")
        canvas.paste(im2, (pw if rng.random() < 0.5 else 0, 0))
        return canvas, f"scale {s:.2f} + white pad {pw}px"
    if name == "skew_noise":
        ang = rng.uniform(-1.5, 1.5)
        ang = ang if abs(ang) >= 0.4 else 0.6 * (1 if ang >= 0 else -1)
        w, h = img.size
        im2 = img.rotate(ang, resample=Image.BICUBIC, expand=True, fillcolor="white")
        arr = np.asarray(im2).astype(np.int16)
        noise = np.random.default_rng(rng.randrange(1 << 30)).normal(0, rng.uniform(3, 9), arr.shape[:2])[:, :, None]
        arr = np.clip(arr + noise, 0, 255).astype(np.uint8)
        im3 = Image.fromarray(arr).filter(ImageFilter.GaussianBlur(rng.uniform(0.3, 0.8)))
        return im3, f"rotate {ang:.2f}°, gaussian noise, blur"
    raise ValueError(name)


# ---------------------------------------------------------------------------------------------
# a sample = spec -> gt -> (clean grid | faulted grid) -> otsl -> image variants
# ---------------------------------------------------------------------------------------------

def sample(split, index, rng_seed=None):
    """Build one source: structure, ground truth, rendered original image and its variants."""
    spec = build(split, index)
    rng = random.Random(stable_seed(split, index, "content"))
    img, gt = render(spec, rng)
    vrng = random.Random(stable_seed(split, index, "variants"))
    variants = {}
    for v in VARIANTS:
        im, desc = apply_variant(img, v, vrng)
        variants[v] = {"image": im, "desc": desc}
    return {"spec": spec, "gt": gt, "image": img, "variants": variants}


def clean_otsl(gt):
    """The structure exactly as a perfect recogniser would emit it (no fault)."""
    from scripts.r005.otsl import to_otsl
    return to_otsl(gt["grid"])


if __name__ == "__main__":
    import sys
    sp = sample("dev", 0)
    print(json.dumps({k: v for k, v in sp["gt"].items() if k not in ("cell_boxes", "font", "annotations", "grid")}, ensure_ascii=False))
