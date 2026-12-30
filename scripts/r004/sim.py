"""R004 · CPU document simulator with an independent semantic ground truth.

Six document categories (single column, two-column with a spanning title, alternating dialogue,
bordered table with a merged header, right-aligned numeric table without borders, mixed
text / image / formula). Each category has a development template family and a structurally
different reserve family; each family has four seeded content sources with different text lengths
and densities. Every page carries visible minus signs, units, decimal points, header binding and
fraction / sub- and superscript symbols where the category allows.

The answer is defined before any pixel exists: a semantic tree (nodes with type, visible text,
reading-order relations, key values, image ownership, formula symbols, table rows / columns /
header spans, amounts as minor-unit integers with sign ↔ sum linkage) is built first; the
renderer only draws it. The simulator never reads anything from B0 / B1.

Variants are each derived independently from the original (never cascaded) and computed on the
actual rounded sizes: original, left +10 % white, right +10 % white, scale to 75 %, rotate 1.5°
with an expanded canvas. Each variant records the forward affine map (source → render pixels) and
its inverse, pixel-edge coordinates with a top-left origin.

Isolation: the first development source (D1, whose original and left-padded images are the six
real-model check pairs) and the whole reserve family are written under ``locked/``; development
commands refuse to read them (see ``guard``).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

SCHEMA = "hd.sim.doc.v1"
MANIFEST = "hd.sim.manifest.v1"
CATEGORIES = ["single_column", "twocol_span_title", "dialogue", "table_bordered_merged_header",
              "numeric_right_aligned", "text_image_formula"]
VARIANTS = ["orig", "pad_left_10pct", "pad_right_10pct", "scale_75pct", "rotate_1.5deg"]
SOURCES = {"smoke": ["S0"], "dev": ["D1", "D2", "D3", "D4"], "reserve": ["R1", "R2", "R3", "R4"]}
SPLIT_PLAN = {"smoke": (6, 1, ["orig", "pad_left_10pct"]), "dev": (6, 4, VARIANTS), "reserve": (6, 4, VARIANTS)}
LOCKED = {("dev", "D1"), ("reserve", "R1"), ("reserve", "R2"), ("reserve", "R3"), ("reserve", "R4")}
FONT_NAME = "msyh.ttc"
PAGE = (1000, 1400)
MARGIN = 70
LABELS = {"title": "paragraph_title", "subtitle": "paragraph_title", "para": "text", "speaker": "text",
          "utterance": "text", "table": "table", "formula": "display_formula", "formula_number": "formula_number",
          "figure": "image", "caption": "figure_title", "header": "header", "footer": "footer", "note": "footnote"}
ORDERED = {"paragraph_title", "text", "display_formula", "formula_number"}   # PaddleOCRVL SKIP_ORDER_LABELS complement
SEED_SALT = "heuristicdoc-r004-sim-v1"

# ---------------------------------------------------------------------------------------------
# content pools (public, synthetic; no private text)
# ---------------------------------------------------------------------------------------------
TITLES = ["季度经营分析摘要", "供应链成本核算说明", "设备巡检记录汇总", "项目预算执行情况", "材料入库验收台账",
          "客户服务对话纪要", "实验数据处理方法", "区域销售对比报告", "生产工艺参数说明", "年度能耗统计简报",
          "质量抽检结果通报", "物流时效改进方案", "采购合同履行情况", "研发投入产出分析", "库存周转监测报告"]
SUBTITLES = ["一、总体情况", "二、主要发现", "三、数据明细", "四、改进措施", "五、结论与建议", "（一）背景说明"]
SENTENCES = [
    "本季度原材料价格较上季度下降 {a}%，其中钢材均价为 {b} 元/吨，较去年同期减少 {c} 元。",
    "仓储部门报告库存周转天数为 {a} 天，较目标值 {b} 天多出 {c} 天，需要重点关注。",
    "实验室在 {a} °C 至 {b} °C 范围内完成了三组对照试验，相对误差均小于 {c}%。",
    "表中合计金额为 {a} 元，与财务系统核对后差异为 {b} 元，原因正在排查。",
    "该批次样品净重 {a} kg，扣除包装后实际重量为 {b} kg，损耗率 {c}%。",
    "运输环节平均耗时 {a} 小时，峰值时段达到 {b} 小时，已超过合同约定的 {c} 小时上限。",
    "报告期内共处理订单 {a} 笔，退回 {b} 笔，退回率 {c}%，低于行业平均水平。",
    "设备 A 的功率因数为 {a}，设备 B 为 {b}，两者相差 {c}，建议统一校准。",
    "根据抽样检测结果，微生物指标合格率 {a}%，重金属残留量低于 {b} mg/kg 的限量标准。",
    "本月应收账款余额 {a} 元，坏账准备计提比例 {b}%，实际核销 {c} 元。",
    "车间温度控制在 {a} °C，湿度保持在 {b}% 左右，粉尘浓度低于 {c} mg/m³。",
    "新工艺使单位产品能耗下降 {a} kWh，按当前电价计算每月可节约 {b} 元。",
    "供应商交付准时率为 {a}%，其中华东地区最高，达到 {b}%，西北地区最低，仅为 {c}%。",
    "本阶段累计投入研发费用 {a} 万元，形成专利 {b} 项，技术秘密 {c} 项。",
    "客户满意度评分为 {a} 分（满分 {b} 分），较上一周期提升 {c} 分。",
    "各部门培训完成情况：生产部 {a}%，质量部 {b}%，物流部 {c}%。",
]
SPEAKERS = ["张工", "李经理", "王主管", "刘工程师", "陈博士", "赵会计", "周主任", "吴技术员"]
UTTERANCES = [
    "关于第三批物料的到货时间，能否确认一下具体日期？",
    "系统显示预计 {a} 日到达，比原计划延迟 {b} 天。",
    "延迟的原因是什么？是运输问题还是供应商备货不足？",
    "主要是供应商备货问题，他们原料入库晚了 {a} 天。",
    "那么验收标准需要调整吗？",
    "不需要，仍按原标准执行，合格率必须达到 {a}% 以上。",
    "好的，我会同步给质量部门。另外检验报告什么时候能出？",
    "预计 {a} 个工作日内，最迟不超过 {b} 个工作日。",
    "明白了，谢谢。",
]
ITEMS = ["服务费", "运输费", "包装费", "检测费", "保险费", "仓储费", "安装费", "培训费", "维护费", "差旅费"]
MATERIALS = ["冷轧钢板", "铝合金型材", "聚碳酸酯板", "不锈钢管件", "铜芯电缆", "环氧树脂", "丁腈橡胶", "硼硅玻璃",
             "碳纤维板材", "钛合金棒材", "陶瓷绝缘子", "镍氢电池组"]
UNITS = ["元", "kg", "mm", "%", "°C", "kWh", "mg/kg", "m³"]
FORMULAS = [
    # Structured runs: sub- and superscripts are typeset (small font, shifted baseline) instead of
    # relying on Unicode sub/superscript glyphs, which the CJK font does not carry.
    # Each: {"latex": GT LaTeX, "runs": [(text, size, dy), ...], "frac": optional (numerator, denominator)}.
    {"latex": r"\frac{-b \pm \sqrt{b^2 - 4ac}}{2a}", "frac": ("−b ± √(b² − 4ac)", "2a"), "runs": [("x = ", 22, 0)]},
    {"latex": r"E = mc^2", "runs": [("E = mc", 22, 0), ("2", 15, -8)]},
    {"latex": r"\sum_{i=1}^{n} x_i", "runs": [("∑", 26, 0), ("i=1", 13, 12), ("n", 13, -12), (" x", 22, 0), ("i", 15, 6)]},
    {"latex": r"\int_0^T f(t)\,dt", "runs": [("∫", 26, 0), ("0", 13, 12), ("T", 13, -12), (" f(t) dt", 22, 0)]},
    {"latex": r"\frac{\partial u}{\partial t} = \alpha \nabla^2 u", "frac": ("∂u", "∂t"),
     "runs": [(" = α ∇", 22, 0), ("2", 15, -8), (" u", 22, 0)]},
    {"latex": r"y = a_0 + a_1 x + a_2 x^2", "runs": [("y = a", 22, 0), ("0", 15, 6), (" + a", 22, 0), ("1", 15, 6),
                                                       (" x + a", 22, 0), ("2", 15, 6), (" x", 22, 0), ("2", 15, -8)]},
]
CAPTIONS = ["图 1　实验装置示意", "图 2　工艺流程", "图 3　样品显微照片", "图 4　现场布局", "图 5　检测结果对比"]


def stable_seed(*parts):
    h = hashlib.sha256((SEED_SALT + "|" + "|".join(parts)).encode("utf8")).digest()
    return int.from_bytes(h[:8], "big")


def seed_for(split, category, source):
    return stable_seed(split, category, source)


def pick_amount(rng, signed=False, minor=True):
    """An amount as a minor-unit integer (cents) with its visible text; sign is linked to the value."""
    cents = rng.randrange(1250, 9_999_00 if minor else 999)
    if signed and rng.random() < 0.5:
        cents = -cents
    text = ("−" if cents < 0 else "") + f"{abs(cents) // 100}.{abs(cents) % 100:02d}"
    return cents, text


# ---------------------------------------------------------------------------------------------
# semantic tree
# ---------------------------------------------------------------------------------------------

class Doc:
    """Builds the semantic tree first; the renderer draws it afterwards."""

    def __init__(self, split, category, source, family):
        self.split, self.category, self.source, self.family = split, category, source, family
        self.rng = random.Random(seed_for(split, category, source))
        self.nodes = []          # ordered by id
        self.by_id = {}
        self.amounts = {}        # node id → {"minor": int, "visible": str, "unit": str}
        self.table = None
        self.formulas = []       # {"node": id, "latex": str, "symbols": [...]}
        self.image = None        # {"node": id, "caption": id}
        self.length = {"S0": "short", "D1": "short", "D2": "medium", "D3": "long", "D4": "mixed",
                       "R1": "short", "R2": "medium", "R3": "long", "R4": "mixed"}[source]

    def node(self, ntype, text, column=None, level=0, parent=None, **extra):
        nid = f"n{len(self.nodes):02d}"
        n = {"id": nid, "type": ntype, "label": LABELS[ntype], "text": text, "column": column, "level": level,
             "parent": parent, "ordered": LABELS[ntype] in ORDERED}
        n.update(extra)
        self.nodes.append(n)
        self.by_id[nid] = n
        return nid

    def sentence(self):
        s = self.rng.choice(SENTENCES)
        return s.format(a=self.rng.randrange(2, 99), b=self.rng.randrange(100, 9999), c=self.rng.randrange(1, 50))


def _n_paras(doc):
    return {"short": 3, "medium": 5, "long": 8, "mixed": 6}[doc.length]


def build_single_column(doc):
    if doc.family == "reserve":   # landscape, header + footer, title left-aligned small, indented paragraphs
        doc.page = (1400, 1000)
        doc.node("header", f"{doc.rng.choice(TITLES)} · 内部资料", level=0)
    else:
        doc.page = PAGE
    doc.node("title", doc.rng.choice(TITLES), level=0)
    n = _n_paras(doc)
    for i in range(n):
        if i % 3 == 0 and i > 0:
            doc.node("subtitle", doc.rng.choice(SUBTITLES), level=1, parent="n00")
        cents, text = pick_amount(doc.rng, signed=True)
        unit = doc.rng.choice(UNITS)
        body = doc.sentence() + f" 本项金额为 {text} {unit}。"
        nid = doc.node("para", body, level=1, parent="n00")
        doc.amounts[nid] = {"minor": cents, "visible": text, "unit": unit}
    if doc.family == "reserve":
        doc.node("footer", f"第 {doc.rng.randrange(1, 40)} 页 / 共 {doc.rng.randrange(40, 120)} 页", level=0)


def build_twocol_span_title(doc):
    doc.page = PAGE
    per = {"short": 2, "medium": 3, "long": 4, "mixed": 3}[doc.length]
    if doc.family == "reserve":
        # Asymmetric 60 / 40 columns; the title sits inside the left column (no spanning title),
        # and the narrow right column carries a short note list.
        doc.column_ratio = [0.6, 0.4]
        doc.node("title", doc.rng.choice(TITLES), column=0, level=0)
        doc.node("subtitle", doc.rng.choice(SUBTITLES), column=0, level=1, parent="n00")
        for i in range(per):
            cents, text = pick_amount(doc.rng, signed=False)
            unit = doc.rng.choice(UNITS)
            nid = doc.node("para", doc.sentence() + f" 本项 {text} {unit}。", column=0, level=2, parent="n00")
            doc.amounts[nid] = {"minor": cents, "visible": text, "unit": unit}
        doc.node("subtitle", doc.rng.choice(SUBTITLES), column=1, level=1)
        for i in range(per + 1):
            cents, text = pick_amount(doc.rng, signed=True)
            unit = doc.rng.choice(UNITS)
            nid = doc.node("para", f"备注 {i+1}：{doc.sentence()} 调整 {text} {unit}。", column=1, level=2)
            doc.amounts[nid] = {"minor": cents, "visible": text, "unit": unit}
    else:
        # Spanning title across the whole width, then two equal independent column bodies.
        doc.column_ratio = [0.5, 0.5]
        doc.node("title", doc.rng.choice(TITLES), column="span", level=0)
        for col in (0, 1):
            doc.node("subtitle", doc.rng.choice(SUBTITLES), column=col, level=1, parent="n00")
            for i in range(per):
                cents, text = pick_amount(doc.rng, signed=(col == 1))
                unit = doc.rng.choice(UNITS)
                body = doc.sentence() + (f" 调整后为 {text} {unit}。" if (i + col) % 2 == 0 else "")
                nid = doc.node("para", body, column=col, level=2, parent=None)
                doc.amounts[nid] = {"minor": cents, "visible": text, "unit": unit}
    doc.column_reading = [0, 1]   # left column fully, then right column


def build_dialogue(doc):
    doc.page = PAGE
    doc.node("title", doc.rng.choice(TITLES) if doc.rng.random() < 0.5 else "对话纪要", level=0)
    turns = {"short": 4, "medium": 6, "long": 8, "mixed": 6}[doc.length]
    speakers = doc.rng.sample(SPEAKERS, 2)
    style = "bubbles" if doc.family == "reserve" else "labels"
    for t in range(turns):
        spk = speakers[t % 2]
        u = doc.rng.choice(UTTERANCES).format(a=doc.rng.randrange(1, 30), b=doc.rng.randrange(1, 10))
        # One node per turn: "speaker：utterance" (labels) or two stacked nodes (bubbles).
        if style == "labels":
            nid = doc.node("speaker", f"{spk}：", level=1, turn=t, side="left")
            doc.node("utterance", u, level=2, turn=t, parent=nid)
        else:
            side = "left" if t % 2 == 0 else "right"
            nid = doc.node("speaker", spk, level=1, turn=t, side=side)
            doc.node("utterance", u, level=2, turn=t, parent=nid, side=side)


def _table_content(doc, n_rows):
    headers = ["项目", "金额（元）", "数量", "单位"]
    rows = []
    total = 0
    names = doc.rng.sample(ITEMS, n_rows)
    for name in names:
        cents, text = pick_amount(doc.rng, signed=True)
        qty = doc.rng.randrange(1, 500)
        unit = doc.rng.choice(UNITS)
        rows.append({"id": f"item_{len(rows)+1}", "name": name, "minor": cents, "visible": text, "qty": qty, "unit": unit})
        total += cents
    total_text = ("−" if total < 0 else "") + f"{abs(total) // 100}.{abs(total) % 100:02d}"
    return {"headers": headers, "rows": rows, "sum_minor": total, "sum_text": total_text}


def build_table_bordered_merged_header(doc):
    doc.page = PAGE
    doc.node("title", doc.rng.choice(TITLES), level=0)
    doc.node("para", doc.sentence(), level=1, parent="n00")
    n_rows = {"short": 3, "medium": 5, "long": 7, "mixed": 5}[doc.length]
    content = _table_content(doc, n_rows)
    if doc.family == "reserve":
        # Vertical layout: the first column holds the attribute names, one column per record,
        # and the first body row (names) is a merged header over the record columns.
        content["vertical"] = True
        content["attr_names"] = ["项目", "金额（元）", "数量", "单位", "合计"]
        content["header_spans"] = [{"row": 0, "col": 1, "span": n_rows, "text": "各批次记录"}]
    else:
        # Merged header: the first header cell spans two columns over (项目, 金额（元）).
        content["header_spans"] = [{"row": 0, "col": 0, "span": 2, "text": "费用明细"},
                                   {"row": 0, "col": 2, "span": 2, "text": "计量信息"}]
        content["second_header_row"] = ["项目", "金额（元）", "数量", "单位"]
    content["border"] = True
    content["align"] = "left"
    doc.table = content
    nid = doc.node("table", "", level=1, parent="n00")
    doc.table_node = nid
    for i, r in enumerate(content["rows"]):
        doc.amounts[f"{nid}/item_{i+1}"] = {"minor": r["minor"], "visible": r["visible"], "unit": r["unit"]}
    doc.node("para", f"合计 {content['sum_text']} 元。" + doc.sentence(), level=1, parent="n00")


def build_numeric_right_aligned(doc):
    doc.page = PAGE
    if doc.family == "reserve":
        doc.page = (1200, 1000)
    doc.node("title", doc.rng.choice(TITLES), level=0)
    n_rows = {"short": 4, "medium": 6, "long": 9, "mixed": 6}[doc.length]
    content = _table_content(doc, n_rows)
    # No borders, numbers right-aligned, header bound to the numeric column.
    content["headers"] = ["材料", "单价", "库存", "单位"]
    for r, m in zip(content["rows"], doc.rng.sample(MATERIALS, n_rows)):
        r["name"] = m
    content["header_spans"] = []
    content["border"] = False
    content["align"] = "right"
    if doc.family == "reserve":
        # A group label row spanning every column splits the records into two blocks.
        content["group_row_after"] = max(1, n_rows // 2)
        content["group_text"] = "—— 第二组 ——"
    doc.table = content
    nid = doc.node("table", "", level=1, parent="n00")
    doc.table_node = nid
    for i, r in enumerate(content["rows"]):
        doc.amounts[f"{nid}/item_{i+1}"] = {"minor": r["minor"], "visible": r["visible"], "unit": r["unit"]}
    doc.node("note", f"注：合计 {content['sum_text']} 元，数据截至 {doc.rng.randrange(1, 13)} 月。", level=1, parent="n00")


def build_text_image_formula(doc):
    doc.page = PAGE
    doc.node("title", doc.rng.choice(TITLES), level=0)
    doc.node("para", doc.sentence(), level=1, parent="n00")
    k = {"short": 1, "medium": 2, "long": 3, "mixed": 2}[doc.length]
    chosen = doc.rng.sample(FORMULAS, k)
    if doc.family != "reserve":
        fig = doc.node("figure", "", level=1, parent="n00")
        cap = doc.node("caption", doc.rng.choice(CAPTIONS), level=2, parent=fig)
        doc.image = {"node": fig, "caption": cap}
    for i, f in enumerate(chosen):
        shown = "".join(r[0] for r in f["runs"]) + (f" [{f['frac'][0]} / {f['frac'][1]}]" if f.get("frac") else "")
        nid = doc.node("formula", shown, level=1, parent="n00")
        doc.node("formula_number", f"({i+1})", level=2, parent=nid)
        doc.formulas.append({"node": nid, "latex": f["latex"], "runs": f["runs"], "frac": f.get("frac"),
                             "symbols": sorted(set(c for c in f["latex"] if c in "\\^_{}+-±√∑∫∂∇α"))})
        doc.node("para", doc.sentence(), level=1, parent="n00")
    if doc.family == "reserve":
        fig = doc.node("figure", "", level=1, parent="n00")
        cap = doc.node("caption", doc.rng.choice(CAPTIONS), level=2, parent=fig)
        doc.image = {"node": fig, "caption": cap}
    cents, text = pick_amount(doc.rng, signed=True)
    nid = doc.node("para", f"根据上述公式计算，最终结果为 {text} {doc.rng.choice(UNITS)}。", level=1, parent="n00")
    doc.amounts[nid] = {"minor": cents, "visible": text, "unit": doc.rng.choice(UNITS)}


BUILDERS = {"single_column": build_single_column, "twocol_span_title": build_twocol_span_title,
            "dialogue": build_dialogue, "table_bordered_merged_header": build_table_bordered_merged_header,
            "numeric_right_aligned": build_numeric_right_aligned, "text_image_formula": build_text_image_formula}


def build(split, category, source):
    family = "dev" if split in ("smoke", "dev") else "reserve"
    doc = Doc(split, category, source, family)
    doc.page = PAGE
    BUILDERS[category](doc)
    # Reading order = node order for ordered nodes (builders emit nodes in reading order).
    ordered = [n["id"] for n in doc.nodes if n["ordered"]]
    relations = [[a, b] for a, b in zip(ordered, ordered[1:])]
    return doc, ordered, relations


# ---------------------------------------------------------------------------------------------
# renderer
# ---------------------------------------------------------------------------------------------

FONT_FALLBACK = "cambria.ttc"          # covers the math symbols the CJK font lacks (e.g. ∇)
_FONT_CACHE, _TOFU, _MISSING = {}, {}, {}


def _font_file(name):
    root = os.environ.get("WINDIR", r"C:\Windows")
    return os.path.join(root, "Fonts", name)


def _glyph_bytes(fnt, ch):
    im = Image.new("L", (48, 48), 0)
    ImageDraw.Draw(im).text((4, 4), ch, font=fnt, fill=255)
    return im.tobytes()


def _lacks(fnt, name, ch):
    """True when ``fnt`` has no glyph for ``ch`` (renders the .notdef box)."""
    key = (name, ch)
    if key not in _MISSING:
        if name not in _TOFU:
            _TOFU[name] = _glyph_bytes(fnt, "\u0378")
        _MISSING[key] = _glyph_bytes(fnt, ch) == _TOFU[name]
    return _MISSING[key]


def font(size, bold=False, name=None):
    name = name or ("msyhbd.ttc" if bold else FONT_NAME)
    key = (name, size)
    if key not in _FONT_CACHE:
        _FONT_CACHE[key] = ImageFont.truetype(_font_file(name), size)
    return _FONT_CACHE[key], name


class FontSpec:
    """A font at a size with per-character fallback: characters the primary font lacks are drawn
    with FONT_FALLBACK so no page ever shows a .notdef box (QC checks this)."""

    def __init__(self, size, bold=False):
        self.size, self.bold, self.name = size, bold, "msyhbd.ttc" if bold else FONT_NAME
        self.primary, _ = font(size, bold)
        self.fallback, self.fallback_name = font(size, False, FONT_FALLBACK)

    def for_char(self, ch):
        return self.fallback if _lacks(self.primary, self.name, ch) else self.primary

    def width(self, d, text):
        return sum(d.textlength(ch, font=self.for_char(ch)) for ch in text)

    def draw(self, d, xy, text, fill="black"):
        x, y = xy
        for ch in text:
            f = self.for_char(ch)
            d.text((x, y), ch, font=f, fill=fill)
            x += d.textlength(ch, font=f)

    def fonts_used(self, text):
        return sorted({self.fallback_name if _lacks(self.primary, self.name, ch) else self.name for ch in text})


def font_record(chars):
    """Font identity and glyph coverage for every character the page uses."""
    root = os.environ.get("WINDIR", r"C:\Windows")
    rec = {"name": FONT_NAME, "bold_name": "msyhbd.ttc", "fallback": FONT_FALLBACK, "pillow": Image.__version__,
           "sha256": hashlib.sha256(Path(root, "Fonts", FONT_NAME).read_bytes()).hexdigest(),
           "fallback_sha256": hashlib.sha256(Path(root, "Fonts", FONT_FALLBACK).read_bytes()).hexdigest()}
    spec = FontSpec(20)
    unique = sorted(set(chars) - {"\n", " "})
    fallback_chars = sorted({c for c in unique if _lacks(spec.primary, spec.name, c)})
    still_missing = sorted({c for c in fallback_chars if _lacks(spec.fallback, spec.fallback_name, c)})
    rec["glyph_coverage"] = {"checked": len(unique), "missing": still_missing, "from_fallback": fallback_chars}
    return rec


def _wrap(draw, text, spec, max_w):
    lines, cur, w = [], "", 0.0
    for ch in text:
        cw = spec.width(draw, ch)
        if w + cw > max_w and cur:
            lines.append(cur)
            cur, w = ch, cw
        else:
            cur += ch
            w += cw
    if cur:
        lines.append(cur)
    return lines


def render(doc):
    """Draw the semantic tree on the dev-family canvas; returns (PIL image, node bboxes, cells)."""
    W, H = doc.page
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    f_title, f_sub, f_body, f_small, f_num = FontSpec(40, True), FontSpec(28, True), FontSpec(22), FontSpec(18), FontSpec(22)
    boxes, cells, lines, cell_boxes = {}, [], 1, {}
    y = MARGIN
    ratio = getattr(doc, "column_ratio", [0.5, 0.5])
    gap = 40
    usable = W - 2 * MARGIN - gap
    col_w = {0: usable * ratio[0], 1: usable * ratio[1], "span": W - 2 * MARGIN}
    col_x = {0: MARGIN, 1: MARGIN + col_w[0] + gap, "span": MARGIN}
    col_y = {0: None, 1: None}
    lh_body, lh_sub = 34, 40

    def draw_in_column(nid, text, fnt, c, lh, fill="black", advance=10):
        """Draw text inside column c starting at that column's running y; returns nothing."""
        nonlocal lines
        if col_y[c] is None:
            col_y[c] = y
        x, yy, top = col_x[c], col_y[c], col_y[c]
        wrapped = _wrap(d, text, fnt, col_w[c])
        for ln in wrapped:
            fnt.draw(d, (x, yy), ln, fill)
            yy += lh
        tight = max((fnt.width(d, ln) for ln in wrapped), default=0.0)
        boxes[nid] = [x, top, x + tight, yy - lh + int(lh * 0.85)]          # actual render box (tight)
        cell_boxes[nid] = [x, top, x + col_w[c], yy - lh + int(lh * 0.85)]  # layout cell it was placed in
        col_y[c] = yy + advance
        lines += len(wrapped)

    def put(nid, text, fnt, x, max_w, lh, fill="black"):
        nonlocal lines, y
        wrapped = _wrap(d, text, fnt, max_w)
        top = y
        for ln in wrapped:
            fnt.draw(d, (x, y), ln, fill)
            y += lh
        tight = max((fnt.width(d, ln) for ln in wrapped), default=0.0)
        boxes[nid] = [x, top, x + tight, y - lh + int(lh * 0.85)]            # actual render box (tight)
        cell_boxes[nid] = [x, top, x + max_w, y - lh + int(lh * 0.85)]       # layout cell it was placed in
        lines += len(wrapped)
        return wrapped

    for n in doc.nodes:
        t = n["type"]
        if t == "header":
            y = MARGIN // 2
            put(n["id"], n["text"], f_small, MARGIN, W - 2 * MARGIN, 24, fill=(70, 70, 70))
            y = MARGIN + 20
        elif t == "footer":
            boxes[n["id"]] = [MARGIN, H - MARGIN // 2 - 10, W - MARGIN, H - MARGIN // 2 + 16]
        elif t == "title" and n.get("column") in (0, 1):
            draw_in_column(n["id"], n["text"], f_title, n["column"], 52, advance=14)
        elif t == "title" and n.get("column") == "span":
            put(n["id"], n["text"], f_title, MARGIN, W - 2 * MARGIN, 52)
            y += 14
        elif t == "title":
            put(n["id"], n["text"], f_title, MARGIN, W - 2 * MARGIN, 52)
            y += 14
        elif t == "subtitle" and n.get("column") in (0, 1):
            draw_in_column(n["id"], n["text"], f_sub, n["column"], lh_sub, advance=6)
        elif t == "subtitle":
            put(n["id"], n["text"], f_sub, MARGIN, W - 2 * MARGIN, lh_sub)
            y += 6
        elif t in ("para", "note") and n.get("column") in (0, 1):
            fnt = f_small if t == "note" else f_body
            lh = 28 if t == "note" else lh_body
            draw_in_column(n["id"], n["text"], fnt, n["column"], lh)
        elif t in ("para", "note", "speaker", "utterance"):
            fnt = f_small if t == "note" else f_body
            lh = 28 if t == "note" else lh_body
            if t == "speaker":
                fnt, lh = f_sub, 36
            side = n.get("side", "left")
            x = MARGIN + (240 if side == "right" else 0)
            max_w = W - 2 * MARGIN - (240 if side == "right" else 0)
            if t == "speaker" and doc.category == "dialogue":
                # speaker label on its own line, utterance below (labels style) or in a bubble (bubbles style)
                if doc.family == "dev":
                    top = y
                    wrapped = _wrap(d, n["text"], f_sub, max_w)
                    for ln in wrapped:
                        f_sub.draw(d, (x, y), ln, (20, 60, 140))
                        y += lh
                    tight = max((f_sub.width(d, ln) for ln in wrapped), default=0.0)
                    boxes[n["id"]] = [x, top, x + tight, y - lh + int(lh * 0.85)]          # actual render box
                    cell_boxes[n["id"]] = [x, top, x + max_w, y - lh + int(lh * 0.85)]
                else:
                    top = y
                    tw = f_sub.width(d, n["text"])
                    bx1 = x + tw + 24
                    d.rounded_rectangle([x, y, bx1, y + 36], radius=10, fill=(225, 235, 250), outline=(90, 120, 190))
                    f_sub.draw(d, (x + 12, y + 4), n["text"], (20, 60, 140))
                    boxes[n["id"]] = [x, y, bx1, y + 36]
                    y += 44
                continue
            if t == "utterance" and doc.family == "reserve" and doc.category == "dialogue":
                top = y
                wrapped = _wrap(d, n["text"], f_body, max_w - 24)
                bh = len(wrapped) * lh_body + 16
                d.rounded_rectangle([x, y, x + max_w, y + bh], radius=14, fill=(235, 235, 235), outline=(160, 160, 160))
                yy = y + 8
                for ln in wrapped:
                    f_body.draw(d, (x + 12, yy), ln)
                    yy += lh_body
                boxes[n["id"]] = [x, y, x + max_w, y + bh]
                y += bh + 12
                continue
            put(n["id"], n["text"], fnt, x, max_w, lh)
            y += 10
        elif t == "table":
            tbl = doc.table
            x = MARGIN
            tw = W - 2 * MARGIN
            rh = 40
            top = y
            grid, header_rows = [], 0
            if tbl.get("vertical"):
                # Reserve family: attribute names in column 0, one column per record.
                ncol = 1 + len(tbl["rows"])
                cw = tw / ncol
                grid.append([[0, 1, "属性"]] + [[1 + i, 1, r["name"]] for i, r in enumerate(tbl["rows"])])
                attrs = tbl["attr_names"]
                getters = [lambda r: None, lambda r: r["visible"], lambda r: str(r["qty"]), lambda r: r["unit"], lambda r: None]
                for a, (attr, get) in enumerate(zip(attrs, getters)):
                    row = [[0, 1, attr]]
                    for i, r in enumerate(tbl["rows"]):
                        v = attr if a == 0 else (tbl["sum_text"] if a == 4 else get(r))
                        row.append([1 + i, 1, v])
                    grid.append(row)
                header_rows = 1
            else:
                ncol = len(tbl["headers"])
                cw = tw / ncol
                has_merged = bool(tbl.get("header_spans"))
                header_rows = 2 if has_merged else 1
                for r in range(header_rows):
                    if has_merged and r == 0:
                        grid.append([[sp["col"], sp["span"], sp["text"]] for sp in tbl["header_spans"]])
                    elif has_merged:
                        grid.append([[c, 1, h] for c, h in enumerate(tbl["second_header_row"])])
                    else:
                        grid.append([[c, 1, h] for c, h in enumerate(tbl["headers"])])
                for k, r in enumerate(tbl["rows"]):
                    if tbl.get("group_row_after") is not None and k == tbl["group_row_after"]:
                        grid.append([[0, ncol, tbl["group_text"]]])
                    grid.append([[0, 1, r["name"]], [1, 1, r["visible"]], [2, 1, str(r["qty"])], [3, 1, r["unit"]]])
            total_rows = len(grid)
            numeric_rows = {ri for ri, row in enumerate(grid) if any(c[0] in (1, 2) for c in row)}
            for ri, row in enumerate(grid):
                y0 = top + ri * rh
                is_header = ri < header_rows or (len(row) == 1 and row[0][1] == ncol)   # header or group row
                for col, span, text in row:
                    x0 = x + col * cw
                    x1 = x + (col + span) * cw
                    cells.append({"row": ri, "col": col, "span": span, "text": text, "bbox": [x0, y0, x1, y0 + rh],
                                  "header": is_header})
                    fnt = f_sub if is_header else f_num
                    if tbl["align"] == "right" and not is_header and col in (1, 2):
                        tw_ = fnt.width(d, text)
                        fnt.draw(d, (x1 - 12 - tw_, y0 + 7), text, "black")
                    else:
                        fnt.draw(d, (x0 + 12, y0 + 7), text, "black")
                    if tbl["border"]:
                        d.rectangle([x0, y0, x1, y0 + rh], outline="black", width=2)
            if not tbl["border"]:
                d.line([x, top + header_rows * rh - 2, x + tw, top + header_rows * rh - 2], fill="black", width=2)
                d.line([x, top + total_rows * rh, x + tw, top + total_rows * rh], fill="black", width=2)
            boxes[n["id"]] = [x, top, x + tw, top + total_rows * rh]
            tbl["grid_rows"] = total_rows
            tbl["grid_cols"] = ncol
            tbl["header_rows"] = header_rows
            y = top + total_rows * rh + 16
        elif t == "figure":
            fh = 260
            x0, x1 = MARGIN, W - MARGIN
            # A synthetic figure: a few shapes, deterministic.
            d.rectangle([x0, y, x1, y + fh], outline=(60, 60, 60), width=2)
            rr = random.Random(stable_seed("fig", doc.split, doc.category, doc.source))
            for i in range(6):
                ax = x0 + 20 + i * (x1 - x0 - 40) / 6
                hgt = rr.randrange(40, fh - 40)
                d.rectangle([ax, y + fh - 20 - hgt, ax + (x1 - x0 - 40) / 6 - 16, y + fh - 20], fill=(120, 150, 200))
            d.line([x0 + 10, y + 20, x1 - 10, y + fh - 30], fill=(200, 60, 60), width=3)
            boxes[n["id"]] = [x0, y, x1, y + fh]
            y += fh + 8
        elif t == "caption":
            tw_ = f_small.width(d, n["text"])
            put(n["id"], n["text"], f_small, (W - tw_) / 2, tw_ + 4, 28)
            y += 10
        elif t == "formula":
            f = next(fm for fm in doc.formulas if fm["node"] == n["id"])
            frac_w = 0
            if f.get("frac"):
                frac_w = max(f_num.width(d, part) for part in f["frac"]) + 16
            width = frac_w + sum(FontSpec(int(r[1])).width(d, r[0]) for r in f["runs"])
            x = MARGIN if doc.family == "reserve" else (W - width) / 2
            top = y
            cx = x
            if f.get("frac"):
                num, den = f["frac"]
                mid = y + 26
                f_num.draw(d, (cx + (frac_w - f_num.width(d, num)) / 2, mid - 30), num)
                d.line([cx + 4, mid - 2, cx + frac_w - 4, mid - 2], fill="black", width=2)
                f_num.draw(d, (cx + (frac_w - f_num.width(d, den)) / 2, mid + 4), den)
                cx += frac_w + 10
            for text, size, dy in f["runs"]:
                spec = FontSpec(size)
                spec.draw(d, (cx, y + 12 + dy), text)
                cx += spec.width(d, text)
            boxes[n["id"]] = [x, top, cx, top + 60]
            y = top + 60 + 6
        elif t == "formula_number":
            put(n["id"], n["text"], f_body, W - MARGIN - 80, 80, 30)
            y += 10
    # Column pages: the page bottom is the max of both columns; finalise after the loop.
    if doc.category == "twocol_span_title":
        # Two-column bodies were drawn side by side from col_y; nothing else to do.
        pass
    return img, boxes, cells, cell_boxes


# ---------------------------------------------------------------------------------------------
# variants
# ---------------------------------------------------------------------------------------------

def variant_specs(W, H):
    """Independent affine maps from the original (W×H) to each variant; rounded actual sizes."""
    Wp = round(1.1 * W)
    sw, sh = round(0.75 * W), round(0.75 * H)
    theta = np.deg2rad(1.5)
    # Rotate about the image centre, then shift so every corner lands at ≥ 0 (expanded canvas).
    c = np.array([W / 2, H / 2])
    R = np.array([[np.cos(theta), -np.sin(theta)], [np.sin(theta), np.cos(theta)]])
    corners = np.array([[0, 0], [W, 0], [0, H], [W, H]]) - c
    rc = corners @ R.T
    lo = rc.min(axis=0)
    rw, rh = int(np.ceil(rc[:, 0].max() - lo[0])), int(np.ceil(rc[:, 1].max() - lo[1]))
    shift = -lo
    return {
        "orig": {"size": [W, H], "M": [[1, 0, 0], [0, 1, 0], [0, 0, 1]]},
        "pad_left_10pct": {"size": [Wp, H], "M": [[1, 0, Wp - W], [0, 1, 0], [0, 0, 1]]},
        "pad_right_10pct": {"size": [Wp, H], "M": [[1, 0, 0], [0, 1, 0], [0, 0, 1]]},
        "scale_75pct": {"size": [sw, sh], "M": [[0.75, 0, 0], [0, 0.75, 0], [0, 0, 1]],
                        "note": "M is nominal; the recorded size is the rounded actual size and the per-axis scale is size/W, size/H"},
        "rotate_1.5deg": {"size": [rw, rh], "M": [[float(R[0, 0]), float(R[0, 1]), float(c[0] + shift[0] - (R @ c)[0])],
                                                  [float(R[1, 0]), float(R[1, 1]), float(c[1] + shift[1] - (R @ c)[1])], [0, 0, 1]],
                          "angle_deg": 1.5, "canvas": "expanded"},
    }


def apply_variant(img, spec, name):
    W, H = img.size
    if name == "orig":
        return img.copy()
    if name == "pad_left_10pct":
        out = Image.new("RGB", tuple(spec["size"]), "white")
        out.paste(img, (spec["size"][0] - W, 0))
        return out
    if name == "pad_right_10pct":
        out = Image.new("RGB", tuple(spec["size"]), "white")
        out.paste(img, (0, 0))
        return out
    if name == "scale_75pct":
        return img.resize(tuple(spec["size"]), Image.LANCZOS)
    if name == "rotate_1.5deg":
        # PIL rotates counter-clockwise for positive angles with the image centre as pivot and
        # expand=True; this matches the matrix above (R applied about the centre, then shifted).
        return img.rotate(1.5, resample=Image.BICUBIC, expand=True, fillcolor="white")
    raise ValueError(name)


def project(bbox, M):
    """Forward-project a bbox [x1,y1,x2,y2] through affine M; returns the axis-aligned cover.
    Pixel-edge convention: a box [x1,y1,x2,y2] covers pixels x1..x2-1 and y1..y2-1, so the
    continuous extent is x1..x2, y1..y2 and the four corners are projected as continuous points."""
    corners = np.array([[bbox[0], bbox[1], 1.0], [bbox[2], bbox[1], 1.0], [bbox[0], bbox[3], 1.0], [bbox[2], bbox[3], 1.0]])
    A = np.array(M)[:2, :3]              # 2×3
    out = corners @ A.T                  # 4×2
    return [float(out[:, 0].min()), float(out[:, 1].min()), float(out[:, 0].max()), float(out[:, 1].max())]


def inverse(M):
    a, b, c = M[0]; d, e, f = M[1]
    det = a * e - b * d
    return [[e / det, -b / det, (b * f - c * e) / det], [-d / det, a / det, (c * d - a * f) / det], [0, 0, 1]]


# ---------------------------------------------------------------------------------------------
# reference outputs (text, structure JSON, Markdown, table HTML, formula LaTeX)
# ---------------------------------------------------------------------------------------------

def reference(doc, ordered, relations, boxes, cells, cell_boxes=None):
    def md_of(n):
        t = n["type"]
        if t in ("title", "subtitle"):
            return f"## {n['text']}"
        if t == "table":
            tbl = doc.table
            out = ["<table>"]
            if tbl.get("vertical"):
                out.append("<tr>" + "".join(f"<td>{v}</td>" for v in ["属性"] + [r["name"] for r in tbl["rows"]]) + "</tr>")
                for a, attr in enumerate(tbl["attr_names"]):
                    if a == 0:
                        vals = [attr] + [r["name"] for r in tbl["rows"]]
                    elif a == 4:
                        vals = [attr] + [tbl["sum_text"]] * len(tbl["rows"])
                    else:
                        vals = [attr] + [[r["visible"], str(r["qty"]), r["unit"]][a - 1] for r in tbl["rows"]]
                    out.append("<tr>" + "".join(f"<td>{v}</td>" for v in vals) + "</tr>")
            else:
                if tbl.get("header_spans"):
                    out.append("<tr>" + "".join(f'<td colspan="{sp["span"]}">{sp["text"]}</td>' for sp in tbl["header_spans"]) + "</tr>")
                    out.append("<tr>" + "".join(f"<td>{h}</td>" for h in tbl["second_header_row"]) + "</tr>")
                else:
                    out.append("<tr>" + "".join(f"<td>{h}</td>" for h in tbl["headers"]) + "</tr>")
                for k, r in enumerate(tbl["rows"]):
                    if tbl.get("group_row_after") is not None and k == tbl["group_row_after"]:
                        out.append(f'<tr><td colspan="{len(tbl["headers"])}">{tbl["group_text"]}</td></tr>')
                    out.append("<tr>" + "".join(f"<td>{v}</td>" for v in (r["name"], r["visible"], str(r["qty"]), r["unit"])) + "</tr>")
            out.append("</table>")
            return "\n".join(out)
        if t == "formula":
            return f"$${next(f['latex'] for f in doc.formulas if f['node'] == n['id'])}$$"
        if t == "formula_number":
            return n["text"]
        if t == "figure":
            return f'<div style="text-align: center;"><img src="{doc.image["node"]}.png" alt="Image" width="100%" /></div>'
        if t == "caption":
            return f"<div style=\"text-align: center;\">{n['text']}</div>"
        return n["text"]

    md = []
    ref_text = []
    node_md = {}
    for n in doc.nodes:
        node_md[n["id"]] = md_of(n)
        md.append(md_of(n))
        if n["type"] == "table":
            ref_text.append("\n".join(" | ".join(str(v) for v in (r["name"], r["visible"], r["qty"], r["unit"]))
                                      for r in doc.table["rows"]))
        else:
            ref_text.append(n["text"])
    nodes_gt = []
    for n in doc.nodes:
        g = {k: n[k] for k in ("id", "type", "label", "text", "column", "level", "parent", "ordered", "turn", "side") if k in n}
        g["bbox"] = [round(v, 2) for v in boxes[n["id"]]] if n["id"] in boxes else None          # actual render box
        if cell_boxes and n["id"] in cell_boxes:
            g["cell_bbox"] = [round(v, 2) for v in cell_boxes[n["id"]]]                           # layout cell
        if n["id"] in doc.amounts:
            g["amount"] = doc.amounts[n["id"]]
        nodes_gt.append(g)
    table_gt = None
    if doc.table:
        t = dict(doc.table)
        t["cells"] = cells
        table_gt = t
    return {
        "markdown": "\n\n".join(m for m in md if m),
        "node_md": node_md,
        "reference_text": "\n".join(ref_text),
        "nodes": nodes_gt, "reading_order": ordered, "order_relations": relations,
        "amounts": {k: v for k, v in doc.amounts.items()},
        "table": table_gt, "formulas": doc.formulas, "image": doc.image,
        "column_reading": getattr(doc, "column_reading", None),
    }


# ---------------------------------------------------------------------------------------------
# isolation guard
# ---------------------------------------------------------------------------------------------

class LockedSplit(PermissionError):
    pass


def guard(split, source, unlock=None):
    """Development commands may not read the check source or the reserve family without an explicit unlock."""
    if (split, source) in LOCKED and not unlock:
        raise LockedSplit(f"{split}/{source} is locked until the candidate is frozen (pass --unlock <reason> only at the check stage)")
    if split == "reserve" and not unlock:
        raise LockedSplit("reserve is generated and quality-checked by the judge process only")


# ---------------------------------------------------------------------------------------------
# generate
# ---------------------------------------------------------------------------------------------

def sha256_bytes(b):
    return hashlib.sha256(b).hexdigest()


def generate(split, out, category=None, source=None, unlock=None):
    """Render one split (or one category/source). Returns manifest rows."""
    out = Path(out)
    rows = []
    cats = [category] if category else CATEGORIES
    srcs = [source] if source else SOURCES[split]
    _, _, variants = SPLIT_PLAN[split]
    t0 = time.perf_counter()
    for cat in cats:
        for src in srcs:
            guard(split, src, unlock)
            doc, ordered, relations = build(split, cat, src)
            img, boxes, cells, cell_boxes = render(doc)
            if img.size != doc.page:
                raise ValueError(f"canvas {img.size} != planned {doc.page}")
            gt = {"schema": SCHEMA, "split": split, "category": cat, "source": src, "family": doc.family,
                  "seed": seed_for(split, cat, src), "canvas": {"width": img.size[0], "height": img.size[1],
                  "coordinates": "pixel_edges", "origin": "top-left"},
                  "font": font_record("".join(n["text"] for n in doc.nodes) + "".join(c["text"] for c in cells)),
                  "length": doc.length, **reference(doc, ordered, relations, boxes, cells, cell_boxes)}
            specs = variant_specs(*img.size)
            base = out / ("locked" if (split, src) in LOCKED else "open") / split / src
            (base / "images").mkdir(parents=True, exist_ok=True)
            (base / "gt").mkdir(parents=True, exist_ok=True)
            gt_bytes = json.dumps(gt, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf8")
            gt_sha = sha256_bytes(gt_bytes)
            (base / "gt" / f"{cat}.json").write_bytes(gt_bytes)
            for v in variants:
                if v == "pad_left_10pct" and split == "smoke" and cat != cats[0]:
                    pass
                vim = apply_variant(img, specs[v], v) if v != "orig" else img
                name = f"{cat}__{v}"
                path = base / "images" / f"{name}.png"
                vim.save(path, format="PNG", optimize=False)
                px = np.asarray(vim.convert("L").resize((64, 64), Image.BILINEAR), dtype=np.int16)
                sig = sha256_bytes(px.tobytes())
                M = specs[v]["M"]
                if v == "scale_75pct":
                    M = [[vim.size[0] / img.size[0], 0, 0], [0, vim.size[1] / img.size[1], 0], [0, 0, 1]]
                vgt = dict(gt, variant=v, variant_size=list(vim.size), forward=M, inverse=inverse(M),
                           variant_image_sha256=None, projected_boxes={k: project(b, M) for k, b in boxes.items()})
                vgt_bytes = json.dumps(vgt, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf8")
                (base / "gt" / f"{name}.json").write_bytes(vgt_bytes)
                rows.append({"split": split, "category": cat, "source": src, "variant": v, "image": str(path.relative_to(out)).replace(os.sep, "/"),
                             "image_sha256": sha256_bytes(path.read_bytes()), "gt_sha256": sha256_bytes(vgt_bytes),
                             "layout_signature": sig, "content_sha256": sha256_bytes(canonical_content(doc)),
                             "size": list(vim.size), "nodes": len(doc.nodes), "gt_sha": gt_sha})
    return {"rows": rows, "elapsed_s": round(time.perf_counter() - t0, 3)}


def canonical_content(doc):
    return json.dumps([[n["type"], n["text"]] for n in doc.nodes] + [[c["text"] for c in (doc.table or {}).get("cells", [])]],
                      ensure_ascii=False, sort_keys=True).encode("utf8")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--split", choices=list(SOURCES), required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--category", choices=CATEGORIES)
    ap.add_argument("--source")
    ap.add_argument("--unlock", help="reason recorded in the manifest; only for the check stage after the candidate is frozen")
    ap.add_argument("--regen-check", action="store_true", help="re-render smoke in a temp dir and compare pixels + canonical GT")
    a = ap.parse_args(argv)
    if a.regen_check:
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            first = generate(a.split, Path(tmp) / "a", a.category, a.source, a.unlock)
            second = generate(a.split, Path(tmp) / "b", a.category, a.source, a.unlock)
            same_px = sum(1 for r, s in zip(first["rows"], second["rows"]) if r["image_sha256"] == s["image_sha256"])
            same_gt = sum(1 for r, s in zip(first["rows"], second["rows"]) if r["gt_sha256"] == s["gt_sha256"])
            print(json.dumps({"regen": {"rows": len(first["rows"]), "pixels_identical": same_px, "gt_identical": same_gt}}))
            return 0 if same_px == same_gt == len(first["rows"]) else 1
    res = generate(a.split, a.out, a.category, a.source, a.unlock)
    man = {"schema": MANIFEST, "split": a.split, "rows": res["rows"], "elapsed_s": res["elapsed_s"], "unlock": a.unlock}
    name = f"manifest-{a.split}{'-' + a.source if a.source else ''}{'-' + a.category if a.category else ''}.json"
    (a.out / name).write_text(json.dumps(man, ensure_ascii=False, indent=1), encoding="utf8")
    print(json.dumps({"split": a.split, "rows": len(res["rows"]), "elapsed_s": res["elapsed_s"], "manifest": name}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
