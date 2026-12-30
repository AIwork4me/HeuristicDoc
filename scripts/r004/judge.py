"""R004 · independent judge: alignment, semantic verdicts, paired buckets, negative controls.

The judge never renders pixels. It takes a ground-truth semantic tree (``hd.sim.doc.v1``) and a
pipeline output — a list of blocks ``[{label, bbox, content, order}]`` in output order plus the
final Markdown — and returns a verdict. It is a separate implementation from the simulator: text
normalisation, amount extraction, table topology, formula symbols and reading-order recovery are
all re-derived here (``recover``) and cross-checked against the simulator's reference outputs.

Alignment (frozen before any result was seen): a GT node and an output block match only when they
carry the same label class, the block's box (inverse-projected to original coordinates for
variants) overlaps the node's box with IoU ≥ 0.5, the pairing is one-to-one, and ties are broken
by the smaller centre distance. Content is never used to pick a block, so a block can never be
chosen because its text "looks like" the answer. Unmatched GT nodes count as missing and stay in
the page denominator; unmatched blocks count as extra.

Primary metric: whole-page semantic all-correct (no missing node, no text / key-field / order /
table / formula / image error). Secondary: key fields, order relations, table topology, formulas,
image references.
"""
from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from itertools import combinations

IOU_MIN = 0.5
LABEL_CLASS = {  # GT label → judge class (several pipeline labels collapse into one class)
    "paragraph_title": "title", "text": "text", "display_formula": "formula", "formula_number": "formula",
    "table": "table", "image": "image", "figure_title": "caption", "header": "header", "footer": "footer",
    "footnote": "footnote", "number": "page_number", "aside_text": "aside", "vision_footnote": "footnote",
    "chart": "image", "figure": "image", "header_image": "header", "footer_image": "footer",
}
ORDERED_CLASSES = {"title", "text", "formula"}
FAULTS = ("drop_minus", "decimal_shift", "wrong_unit", "header_cross_bind", "cross_column_order",
          "drop_last_para", "drop_image", "wrong_image_bind", "blank", "constant", "copy_previous", "mismatched_page")


# ---------------------------------------------------------------------------------------------
# normalisation and extraction (independent of the simulator)
# ---------------------------------------------------------------------------------------------

FULLWIDTH = str.maketrans({"％": "%", "，": ",", "：": ":", "（": "(", "）": ")", "；": ";", "．": ".", "－": "-",
                           "—": "-", "–": "-", "−": "-", "～": "~", "＋": "+", "＝": "=", "×": "x"})


def norm(s):
    """Semantic text key: NFKC, full-width → ASCII, math representation canonicalised, whitespace removed."""
    s = unicodedata.normalize("NFKC", _canonical_math(s or ""))
    s = s.translate(FULLWIDTH)
    return re.sub(r"\s+", "", s)


def raw_key(s):
    """Raw byte-level key for the separate 'original bytes' standard (only line endings unified)."""
    return (s or "").replace("\r\n", "\n")


# A sign counts only when it starts the number (not a range hyphen such as 7-9); thousand-separated
# groups are tried before plain digits. Before the second-round fix the plain-digit alternative was
# \d{1,3}(?:,\d{3})* without the "at least one group" requirement, so 10083.65 was read as 100 and
# 83.65 and a leading − attached itself to the wrong digits (found while building the per-item
# key-field table; both sides of a comparison were parsed alike, so no page verdict depended on it).
AMOUNT = re.compile(r"(?<![\dA-Za-z])(-?)(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?")
UNIT = re.compile(r"\s*(kg|mm|m3|m³|m²|m\^\{3\}|kWh|mg/kg|mg/m³|°C|元|%)")


def _canonical_math(text):
    """Representation-only normalisation, pre-declared: inline-math delimiters ``$ … $`` are
    removed, ``X^{n}`` becomes ``Xⁿ``, ``X_{n}`` becomes ``Xₙ`` (so ``$ m^{3} $`` ≡ ``m³``), and
    the space the pipeline puts before ``%`` / ``°C`` / a unit is removed. Digits, signs, decimal
    points and the unit letters themselves are never touched."""
    t = text or ""
    t = re.sub(r"\$\s*([^$]*?)\s*\$", r"\1", t)                      # $ m^{3} $ -> m^{3}
    sup = str.maketrans("0123456789+-", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻")
    sub = str.maketrans("0123456789+-", "₀₁₂₃₄₅₆₇₈₉₊₋")
    t = re.sub(r"\^\{([^{}]*)\}", lambda m: m.group(1).translate(sup), t)
    t = re.sub(r"\^(\w)", lambda m: m.group(1).translate(sup), t)           # bare x^2 ≡ x²
    t = re.sub(r"_\{([^{}]*)\}", lambda m: m.group(1).translate(sub), t)
    t = re.sub(r"_(\w)", lambda m: m.group(1).translate(sub), t)
    t = re.sub(r"\s+(?=%|°C|kg|mm|kWh|mg|元|m³)", "", t)
    return t


def amounts(text):
    """[(sign, digits_without_separators, unit)] in order of appearance; '' unit when none follows.
    Every Unicode minus / dash counts as a negative sign; units are canonicalised (m^{3} ≡ m³)."""
    out = []
    text = _canonical_math(text).translate(FULLWIDTH)                 # − – — - all become '-'
    for m in AMOUNT.finditer(text):
        sign = "-" if m.group(1) else "+"
        digits = m.group(2).replace(",", "") + (m.group(3) or "")
        tail = text[m.end():m.end() + 8]
        unit = UNIT.match(tail)
        out.append((sign, digits, unit.group(1) if unit else ""))
    return out


FORMULA_TOKENS = re.compile(r"\\frac|\\sqrt|\\sum|\\int|\\partial|\\nabla|\\pm|\\alpha|\\beta|\\theta|\\lambda|\\mu|\\pi|\\sigma|\\omega|[\^_+\-=]|\\[a-zA-Z]+")


def formula_symbols(latex):
    toks = FORMULA_TOKENS.findall(latex or "")
    return sorted(set(toks))


def iou(a, b):
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    ua = max(0.0, a[2] - a[0]) * max(0.0, a[3] - a[1]) + max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1]) - inter
    return inter / ua if ua > 0 else 0.0


def block_corners(block):
    """Four corners of an output block: its quad when the pipeline recorded one, else the bbox corners."""
    q = block.get("quad")
    if q and len(q) == 4:
        return [(float(p[0]), float(p[1])) for p in q]
    b = block["bbox"]
    return [(b[0], b[1]), (b[2], b[1]), (b[2], b[3]), (b[0], b[3])]


def inverse_project(block, Inv):
    """Map an output block back to original coordinates with the variant's inverse affine.

    The four corners are mapped individually (a rotated box stays a box, so the inverse of its
    AABB would be too large); the result is the axis-aligned cover of the four mapped corners.
    Corner error is zero for the white-border maps and within one original pixel after rounding
    for the others."""
    pts = block_corners(block) if isinstance(block, dict) else block
    if Inv is None:
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        return [min(xs), min(ys), max(xs), max(ys)]
    xs, ys = [], []
    for x, y in pts:
        xs.append(Inv[0][0] * x + Inv[0][1] * y + Inv[0][2])
        ys.append(Inv[1][0] * x + Inv[1][1] * y + Inv[1][2])
    return [min(xs), min(ys), max(xs), max(ys)]


# ---------------------------------------------------------------------------------------------
# alignment
# ---------------------------------------------------------------------------------------------

def align(gt_nodes, blocks, inverse=None):
    """One-to-one GT node ↔ block pairing by class + IoU ≥ 0.5; ties by centre distance.

    Returns matches [(gt_index, block_index, iou)], unmatched_gt, unmatched_blocks, and the
    geometric-only check (ignoring class) for category changes.
    """
    cands = []
    for gi, g in enumerate(gt_nodes):
        gb = g.get("bbox")
        if not gb:
            continue
        for bi, b in enumerate(blocks):
            bb = inverse_project(b, inverse)
            v = iou(gb, bb)
            if v < IOU_MIN:
                continue
            same_class = LABEL_CLASS.get(g["label"]) == LABEL_CLASS.get(b["label"])
            dc = (((gb[0] + gb[2]) / 2 - (bb[0] + bb[2]) / 2) ** 2 + ((gb[1] + gb[3]) / 2 - (bb[1] + bb[3]) / 2) ** 2) ** 0.5
            cands.append((same_class, -v, dc, gi, bi, v))
    cands.sort(key=lambda c: (not c[0], c[1], c[2], c[3], c[4]))
    used_g, used_b, matches = set(), set(), []
    for same_class, _, _, gi, bi, v in cands:
        if not same_class:
            break                                   # class-compatible candidates are exhausted
        if gi in used_g or bi in used_b:
            continue
        used_g.add(gi); used_b.add(bi)
        matches.append((gi, bi, v))
    matches.sort()
    geo_only = [(gi, bi, v) for same_class, _, _, gi, bi, v in cands if gi not in used_g and bi not in used_b]
    category_changed = [(gi, bi, v) for gi, bi, v in geo_only if LABEL_CLASS.get(gt_nodes[gi]["label"]) != LABEL_CLASS.get(blocks[bi]["label"])]
    return {"matches": matches,
            "unmatched_gt": [i for i, g in enumerate(gt_nodes) if g.get("bbox") and i not in used_g],
            "unmatched_blocks": [i for i in range(len(blocks)) if i not in used_b],
            "category_changed": category_changed[:20],
            "many_to_many": sum(1 for gi, bi, _ in geo_only)}


# ---------------------------------------------------------------------------------------------
# table / image parsing from Markdown
# ---------------------------------------------------------------------------------------------

def parse_html_table(md):
    """Rows of cell texts from the first <table> in Markdown, with colspan expanded."""
    m = re.search(r"<table.*?</table>", md or "", re.S)
    if not m:
        return None
    rows = []
    for tr in re.findall(r"<tr.*?</tr>", m.group(0), re.S):
        cells = []
        for cm in re.finditer(r"<t[dh]([^>]*)>(.*?)</t[dh]>", tr, re.S):
            span = re.search(r'colspan="?(\d+)', cm.group(1))
            n = int(span.group(1)) if span else 1
            cells.append((cm.group(2).strip(), n))
        rows.append(cells)
    return rows


def table_topology(rows):
    """(n_rows, n_cols, merged_cells) where merged cells are (row, col, span) with span > 1."""
    if rows is None:
        return None
    merged, ncols = [], 0
    for r, cells in enumerate(rows):
        col = 0
        for text, span in cells:
            if span > 1:
                merged.append((r, col, span))
            col += span
        ncols = max(ncols, col)
    return (len(rows), ncols, tuple(merged))


OTSL_SPLIT = re.compile(r"(<nl>|<fcel>|<ecel>|<lcel>|<ucel>|<xcel>)")


def parse_otsl(text):
    """Independent OTSL reader (written here, shares no code with the production converter).

    ``<fcel>text`` starts a cell, ``<ecel>`` an empty one, ``<lcel>`` / ``<ucel>`` extend the cell to
    the left / above by one column / row (``<xcel>`` extends the cell above), ``<nl>`` starts a new
    row. Returns the cells with their start position and spans, the grid size, the merged cells,
    the empty cells and the tag counts. Short rows are reported, never padded."""
    parts = OTSL_SPLIT.split(text or "")
    items = [(parts[i], parts[i + 1] if i + 1 < len(parts) else "") for i in range(1, len(parts), 2)]
    cells, tags, r, c = [], {}, 0, 0
    for tag, txt in items:
        tags[tag] = tags.get(tag, 0) + 1
        if tag == "<nl>":
            r, c = r + 1, 0
        elif tag in ("<fcel>", "<ecel>"):
            cells.append({"row": r, "col": c, "text": "" if tag == "<ecel>" else txt.strip(), "colspan": 1, "rowspan": 1})
            c += 1
        elif tag == "<lcel>":
            left = next((x for x in reversed(cells) if x["row"] == r and x["col"] + x["colspan"] - 1 == c - 1), None)
            if left is not None:
                left["colspan"] += 1
            c += 1
        else:                                                  # <ucel> / <xcel>: the cell above covers this position
            above = next((x for x in reversed(cells) if x["col"] <= c < x["col"] + x["colspan"]
                          and x["row"] + x["rowspan"] - 1 == r - 1), None)
            if above is not None:
                above["rowspan"] += 1
            c += 1
    widths = [0] * (r + 1)
    for x in cells:
        widths[x["row"]] = max(widths[x["row"]], x["col"] + x["colspan"])
    while len(widths) > 1 and widths[-1] == 0:                # a trailing <nl> opens no row
        widths.pop()
    return {"n_rows": len(widths), "n_cols": max(widths) if widths else 0, "row_widths": widths, "cells": cells,
            "merged": [(x["row"], x["col"], x["colspan"], x["rowspan"]) for x in cells if x["colspan"] > 1 or x["rowspan"] > 1],
            "empty_cells": [(x["row"], x["col"]) for x in cells if not x["text"]], "tags": tags}


def img_tags(md):
    return re.findall(r'<img\s+src="([^"]+)"[^>]*?(?:width="(\d+)%")?[^>]*/?>', md or "")


# ---------------------------------------------------------------------------------------------
# verdict
# ---------------------------------------------------------------------------------------------

def evaluate(gt, output, inverse=None):
    """Semantic verdict of one page. ``output`` = {"blocks": [...], "markdown": str}."""
    blocks = output.get("blocks", [])
    md = output.get("markdown", "")
    nodes = gt["nodes"]
    errors = {"missing": [], "extra": 0, "text": [], "key_field": [], "order": [], "table": [], "formula": [],
              "image": [], "category": 0, "truncated": [], "raw_text_identical": 0, "raw_text_compared": 0}
    if not md.strip() or not blocks:
        return _verdict(errors, nodes, blocks, status="blank_output")
    al = align(nodes, blocks, inverse)
    matched = {gi: (bi, k) for k, (gi, bi, _) in enumerate(al["matches"])}
    for gi in al["unmatched_gt"]:
        errors["missing"].append(nodes[gi]["id"])
    errors["extra"] = len(al["unmatched_blocks"])
    errors["category"] = len(al["category_changed"])
    # --- text and key fields on matched nodes
    for gi, (bi, _) in matched.items():
        g, b = nodes[gi], blocks[bi]
        if g["type"] == "table":
            continue
        if g["type"] in ("figure", "header", "footer"):
            continue
        gt_txt, out_txt = norm(g["text"]), norm(b.get("content", ""))
        if g["text"]:
            errors["raw_text_compared"] += 1
            if raw_key(g["text"]) == raw_key(b.get("content", "")):
                errors["raw_text_identical"] += 1
        if gt_txt and gt_txt != out_txt:
            # A formula node's GT text is a visual stand-in; compare LaTeX symbols instead.
            if g["type"] != "formula":
                errors["text"].append(g["id"])
        if gi in {i for i, n in enumerate(nodes) if n["id"] in gt["amounts"]}:
            ga = amounts(g["text"])
            oa = amounts(b.get("content", ""))
            if ga != oa:
                errors["key_field"].append({"id": g["id"], "expected": ga, "got": oa})
    # --- reading order among matched ordered nodes: inversions against GT reading order
    ordered_nodes = [n["id"] for n in nodes if n.get("ordered")]
    rank = {nid: i for i, nid in enumerate(ordered_nodes)}
    seq = [(rank[nodes[gi]["id"]], bi) for gi, (bi, _) in matched.items() if nodes[gi]["id"] in rank]
    seq.sort(key=lambda t: blocks[t[1]].get("order") if blocks[t[1]].get("order") is not None else t[1])
    inversions = 0
    for (ra, _), (rb, _) in combinations(seq, 2):
        if ra > rb:
            inversions += 1
    relations = len(gt["order_relations"])
    errors["order"] = {"inversions": inversions, "relations": relations,
                       "wrong": inversions > 0}
    # --- table
    if gt.get("table"):
        out_rows = parse_html_table(md)
        out_top = table_topology(out_rows)
        gtbl = gt["table"]
        exp_top = (gtbl["grid_rows"], gtbl["grid_cols"],
                   tuple((c["row"], c["col"], c["span"]) for c in gtbl["cells"] if c["span"] > 1 and c["header"]))
        if out_top != exp_top:
            errors["table"].append({"expected": exp_top, "got": out_top})
        else:
            # cell texts with amounts
            gcells = {(c["row"], c["col"]): c["text"] for c in gtbl["cells"]}
            bad = 0
            for r, cells in enumerate(out_rows):
                col = 0
                for text, span in cells:
                    key = (r, col)
                    if key in gcells and norm(gcells[key]) != norm(text):
                        if amounts(gcells[key]) != amounts(text) or not amounts(gcells[key]):
                            bad += 1
                    col += span
            if bad:
                errors["table"].append({"cells_wrong": bad})
        # sum linkage
        if gtbl["rows"]:
            got_sum = any(norm(gtbl["sum_text"]) in norm(b.get("content", "")) for b in blocks)
            if not got_sum:
                errors["key_field"].append({"id": "sum", "expected": gtbl["sum_text"], "got": None})
    # --- formulas
    for f in gt.get("formulas", []):
        gi = next((i for i, n in enumerate(nodes) if n["id"] == f["node"]), None)
        exp = formula_symbols(f["latex"])
        got = None
        if gi in matched:
            got = formula_symbols(blocks[matched[gi][0]].get("content", ""))
        elif "$" in md:
            got = formula_symbols(md)
        if got is None or set(exp) - set(got):
            errors["formula"].append({"id": f["node"], "expected": exp, "got": got})
    # --- image
    if gt.get("image"):
        tags = img_tags(md)
        if not tags:
            errors["image"].append({"missing_reference": True})
        else:
            gi = next((i for i, n in enumerate(nodes) if n["id"] == gt["image"]["node"]), None)
            if gi not in matched:
                errors["image"].append({"figure_block_unmatched": True})
            else:
                fb = inverse_project(blocks[matched[gi][0]], inverse)
                if iou(nodes[gi]["bbox"], fb) < IOU_MIN:
                    errors["image"].append({"wrong_binding": True})
    # --- truncation: an output text that is a strict prefix of the GT text (≥ 60 % kept)
    for gi, (bi, _) in matched.items():
        g, b = nodes[gi], blocks[bi]
        if g["type"] in ("para", "utterance") and g["text"]:
            a, o = norm(g["text"]), norm(b.get("content", ""))
            if o and a != o and a.startswith(o) and len(o) / len(a) >= 0.6:
                errors["truncated"].append(g["id"])
    return _verdict(errors, nodes, blocks, align_info=al)


def _verdict(errors, nodes, blocks, status="ok", align_info=None):
    counts = {k: (len(v) if isinstance(v, (list, dict)) else v) for k, v in errors.items()}
    raw = {"identical": errors.get("raw_text_identical", 0), "compared": errors.get("raw_text_compared", 0)}
    counts["order"] = errors["order"]["inversions"] if isinstance(errors.get("order"), dict) else 0
    wrong = (status != "ok" or errors["missing"] or errors["text"] or errors["key_field"] or errors["table"]
             or errors["formula"] or errors["image"] or (isinstance(errors["order"], dict) and errors["order"]["wrong"])
             or errors["truncated"])
    return {"status": status, "all_correct": not wrong, "errors": errors, "counts": counts, "raw_text": raw,
            "n_nodes": len(nodes), "n_blocks": len(blocks), "align": align_info}


# oracle output (judge self-test only; never used to score a real run)
# ---------------------------------------------------------------------------------------------

def oracle_output(gt, inverse=None):
    """The ideal pipeline output for a GT page: one block per node with exact box, label and text.

    Used only to prove the judge accepts a perfect answer and detects every injected fault. The
    Markdown is the simulator's reference. ``inverse`` (the variant's inverse map) is inverted
    again so the boxes are projected into variant coordinates and the judge's own inverse
    projection is exercised.
    """
    M = None
    if inverse is not None:
        a, b, c = inverse[0]
        d, e, f = inverse[1]
        det = a * e - b * d
        M = [[e / det, -b / det, (b * f - c * e) / det], [-d / det, a / det, (c * d - a * f) / det]]
    latex_of = {f["node"]: f["latex"] for f in gt.get("formulas", [])}
    ordered = {nid: i for i, nid in enumerate(gt["reading_order"])}
    blocks = []
    for n in gt["nodes"]:
        bb = list(n["bbox"])
        quad = None
        if M is not None and bb:
            pts = [(bb[0], bb[1]), (bb[2], bb[1]), (bb[2], bb[3]), (bb[0], bb[3])]      # clockwise from top-left
            quad = [[M[0][0] * x + M[0][1] * y + M[0][2], M[1][0] * x + M[1][1] * y + M[1][2]] for x, y in pts]
            xs, ys = [p[0] for p in quad], [p[1] for p in quad]
            bb = [min(xs), min(ys), max(xs), max(ys)]
        b = {"label": n["label"], "bbox": bb, "content": latex_of.get(n["id"], n["text"]), "order": ordered.get(n["id"])}
        if quad is not None:
            b["quad"] = quad
        blocks.append(b)
    md = gt["markdown"]
    if gt.get("image"):
        md = md.replace(f'<img src="{gt["image"]["node"]}.png"', '<img src="imgs/img_in_image_box_0_0_1_1.jpg"')
    return {"blocks": blocks, "markdown": md}


# ---------------------------------------------------------------------------------------------
# ---------------------------------------------------------------------------------------------
# paired buckets
# -----------------------------------------------------------------------------

def paired(verdicts_a, verdicts_b):
    """Mutually exclusive buckets over the same inputs: A→B."""
    b = {"wrong_to_right": 0, "right_to_wrong": 0, "wrong_to_other_wrong": 0, "unchanged": 0, "unknown": 0}
    for a, c in zip(verdicts_a, verdicts_b):
        if a["status"] != "ok" or c["status"] != "ok" and (a["status"] == "blank_output" or c["status"] == "blank_output"):
            if a["status"] == c["status"] == "blank_output":
                b["unchanged"] += 1
            else:
                b["unknown"] += 1
            continue
        if a["all_correct"] and c["all_correct"]:
            b["unchanged"] += 1
        elif a["all_correct"] and not c["all_correct"]:
            b["right_to_wrong"] += 1
        elif not a["all_correct"] and c["all_correct"]:
            b["wrong_to_right"] += 1
        else:
            if a["errors"] == c["errors"]:
                b["unchanged"] += 1
            else:
                b["wrong_to_other_wrong"] += 1
    b["total"] = sum(b.values())
    assert b["total"] == len(verdicts_a), "buckets must sum to attempts"
    return b


def cross_perturbation(verdict_orig, verdict_var):
    """Same strategy, original vs variant: both right / only orig / only variant / both wrong / unknown."""
    pairs = {"both_right": 0, "orig_only": 0, "variant_only": 0, "both_wrong": 0, "unknown": 0}
    for a, c in zip(verdict_orig, verdict_var):
        if a["status"] != "ok" or c["status"] != "ok":
            pairs["unknown"] += 1
        elif a["all_correct"] and c["all_correct"]:
            pairs["both_right"] += 1
        elif a["all_correct"]:
            pairs["orig_only"] += 1
        elif c["all_correct"]:
            pairs["variant_only"] += 1
        else:
            pairs["both_wrong"] += 1
    return pairs


# ---------------------------------------------------------------------------------------------
# negative controls: deliberate errors must be detected
# ---------------------------------------------------------------------------------------------

def inject(output, fault, gt=None, previous_md=None, rng=None):
    """Return a deliberately faulty copy of ``output``. Each fault targets one judge check."""
    out = {"blocks": [dict(b) for b in output["blocks"]], "markdown": output["markdown"]}
    blocks = out["blocks"]
    text_blocks = [b for b in blocks if LABEL_CLASS.get(b["label"]) == "text" and b.get("content")]
    if fault == "drop_minus" and text_blocks:
        for b in text_blocks:
            if "-" in b["content"] or "−" in b["content"]:
                b["content"] = b["content"].replace("−", "", 1).replace("-", "", 1)
                out["markdown"] = out["markdown"].replace("−", "", 1)
                break
    elif fault == "decimal_shift" and text_blocks:
        for b in text_blocks:
            m = re.search(r"(\d)\.(\d)", b["content"])
            if m:
                b["content"] = b["content"][:m.start()] + m.group(1) + m.group(2) + "." + b["content"][m.end():]
                break
    elif fault == "wrong_unit" and text_blocks:
        for b in text_blocks:
            if re.search(r"\d\s*(元|kg|mm|%|°C)", b["content"]):
                b["content"] = re.sub(r"(\d\s*)元", r"\1kg", b["content"], count=1)
                break
    elif fault == "header_cross_bind" and gt and gt.get("table"):
        # Swap the texts of the first two body cells in the first body row of the output table.
        out["markdown"] = re.sub(r"(<tr><td>)([^<]+)(</td><td>)([^<]+)(</td>)", r"\1\4\3\2\5", out["markdown"], count=1)
    elif fault == "cross_column_order" and len(blocks) >= 2:
        ordered = [i for i, b in enumerate(blocks) if b.get("order") is not None]
        if len(ordered) >= 2:
            i, j = ordered[len(ordered) // 2], ordered[-1]
            blocks[i]["order"], blocks[j]["order"] = blocks[j]["order"], blocks[i]["order"]
    elif fault == "drop_last_para":
        paras = [i for i, b in enumerate(blocks) if b["label"] == "text"]
        if paras:
            blocks.pop(paras[-1])
    elif fault == "drop_image":
        out["markdown"] = re.sub(r'<div[^>]*><img[^>]*></div>', "", out["markdown"])
        for b in blocks:
            if b["label"] == "image":
                b["bbox"] = [b["bbox"][0] + 500, b["bbox"][1], b["bbox"][2] + 500, b["bbox"][3]]
    elif fault == "wrong_image_bind":
        for b in blocks:
            if b["label"] == "image":
                b["bbox"] = [b["bbox"][0] + 300, b["bbox"][1] + 300, b["bbox"][2] + 300, b["bbox"][3] + 300]
    elif fault == "blank":
        out["markdown"] = ""
        out["blocks"] = []
    elif fault == "constant":
        out["markdown"] = "## 标题\n\n正文。\n"
        out["blocks"] = [{"label": "paragraph_title", "bbox": [0, 0, 10, 10], "content": "标题", "order": 1},
                         {"label": "text", "bbox": [0, 20, 10, 30], "content": "正文。", "order": 2}]
    elif fault == "copy_previous" and previous_md is not None:
        out["markdown"] = previous_md
        out["blocks"] = []
    elif fault == "mismatched_page" and gt is not None:
        out["blocks"] = [dict(b, bbox=[b["bbox"][0] + 2000, b["bbox"][1] + 2000, b["bbox"][2] + 2000, b["bbox"][3] + 2000])
                         for b in output["blocks"]]
    return out


# ---------------------------------------------------------------------------------------------
# independent re-check from annotation (different implementation from the renderer)
# ---------------------------------------------------------------------------------------------

def recover(gt):
    """Rebuild text relations, amounts and table topology from the annotation only.

    Returns a dict that must equal the simulator's own reference fields when the annotation is
    self-consistent: reading order recovered from the relation graph (topological), amounts
    recomputed from row minors, table topology recomputed from the cell list, reference text
    rebuilt from nodes. Any disagreement is an annotation defect.
    """
    problems = []
    # reading order by topological sort of the relation graph
    succ, indeg, nodes = {}, {}, set()
    for a, b in gt["order_relations"]:
        succ.setdefault(a, []).append(b)
        indeg[b] = indeg.get(b, 0) + 1
        nodes.add(a)
        nodes.add(b)
    for n in gt["reading_order"]:
        nodes.add(n)
        indeg.setdefault(n, 0)
    queue = [n for n in nodes if indeg.get(n, 0) == 0]
    order = []
    while queue:
        queue.sort()
        n = queue.pop(0)
        order.append(n)
        for m in succ.get(n, []):
            indeg[m] -= 1
            if indeg[m] == 0:
                queue.append(m)
    if len(order) != len(nodes):
        problems.append("order_cycle")
    if order != gt["reading_order"]:
        problems.append("order_recovery_mismatch")
    # amounts: sum of row minors must equal sum_minor; sum_text must render the sign and decimals
    if gt.get("table"):
        total = sum(r["minor"] for r in gt["table"]["rows"])
        if total != gt["table"]["sum_minor"]:
            problems.append("sum_minor_mismatch")
        text = ("−" if total < 0 else "") + f"{abs(total) // 100}.{abs(total) % 100:02d}"
        if text != gt["table"]["sum_text"]:
            problems.append("sum_text_mismatch")
        for r in gt["table"]["rows"]:
            t = ("−" if r["minor"] < 0 else "") + f"{abs(r['minor']) // 100}.{abs(r['minor']) % 100:02d}"
            if t != r["visible"]:
                problems.append("row_visible_mismatch")
        # table topology from the cell list
        cells = gt["table"]["cells"]
        rows = {c["row"] for c in cells}
        cols = {c["col"] for c in cells}
        merged = tuple(sorted((c["row"], c["col"], c["span"]) for c in cells if c["span"] > 1 and c["header"]))
        if (len(rows), max(cols) + 1) != (gt["table"]["grid_rows"], gt["table"]["grid_cols"]) and not gt["table"].get("vertical"):
            problems.append("topology_mismatch")
        if merged != tuple(sorted((c["row"], c["col"], c["span"]) for c in cells if c["span"] > 1 and c["header"])):
            problems.append("merged_mismatch")
        # every row must cover every column exactly once (no holes, no double occupation)
        for r in rows:
            cover = [0] * gt["table"]["grid_cols"]
            for c in cells:
                if c["row"] == r:
                    for k in range(c["span"]):
                        cover[c["col"] + k] += 1
            if any(v != 1 for v in cover):
                problems.append(f"row_{r}_hole_or_overlap")
    # amount nodes: sign ↔ value linkage
    for nid, a in gt["amounts"].items():
        if ("/" in nid) or not isinstance(a, dict):
            continue
        exp = ("−" if a["minor"] < 0 else "") + f"{abs(a['minor']) // 100}.{abs(a['minor']) % 100:02d}"
        if exp != a["visible"]:
            problems.append(f"amount_{nid}_sign_or_value")
    # reference text rebuilt from nodes
    rebuilt = []
    for n in gt["nodes"]:
        if n["type"] == "table":
            rebuilt.append("\n".join(" | ".join(str(v) for v in (r["name"], r["visible"], r["qty"], r["unit"])) for r in gt["table"]["rows"]))
        else:
            rebuilt.append(n["text"])
    if "\n".join(rebuilt) != gt["reference_text"]:
        problems.append("reference_text_mismatch")
    return {"order": order, "problems": sorted(set(problems))}


def qc_gt(gt):
    """Structural quality of one annotation: truncation, out-of-bounds, overlaps, cycles, table holes."""
    problems = []
    W, H = gt["canvas"]["width"], gt["canvas"]["height"]
    boxes = [(n["id"], n["bbox"]) for n in gt["nodes"] if n.get("bbox")]
    for nid, b in boxes:
        if b[0] < 0 or b[1] < 0 or b[2] > W or b[3] > H:
            problems.append(f"out_of_bounds:{nid}")
        if b[2] - b[0] < 2 or b[3] - b[1] < 2:
            problems.append(f"degenerate:{nid}")
    # overlaps among sibling boxes (same column), ignoring container relations
    sib = [(nid, b) for nid, b in boxes if next(n for n in gt["nodes"] if n["id"] == nid)["type"] != "table"]
    for (a, ba), (c, bc) in combinations(sib, 2):
        na = next(n for n in gt["nodes"] if n["id"] == a)
        nc = next(n for n in gt["nodes"] if n["id"] == c)
        if na.get("column") != nc.get("column"):
            continue
        if "caption" in (na["type"], nc["type"]) or "figure" in (na["type"], nc["type"]):
            continue
        if iou(ba, bc) > 0.3:
            problems.append(f"overlap:{a}:{c}")
    # tightness: a node's bbox is its actual render box and must lie inside the layout cell it
    # was placed in; a short text in a wide cell must not inherit the cell's width (a detector
    # reports the ink box, so a cell-wide box would never align).
    for n in gt["nodes"]:
        b, c = n.get("bbox"), n.get("cell_bbox")
        if b and c:
            if not (c[0] - 0.5 <= b[0] and c[1] - 0.5 <= b[1] and b[2] <= c[2] + 0.5 and b[3] <= c[3] + 0.5):
                problems.append(f"bbox_outside_cell:{n['id']}")
    rec = recover(gt)
    problems.extend(rec["problems"])
    if gt["font"]["glyph_coverage"]["missing"]:
        problems.append("missing_glyphs:" + ",".join(gt["font"]["glyph_coverage"]["missing"]))
    return sorted(set(problems))


# ---------------------------------------------------------------------------------------------
# cross-set duplicate and ambiguity checks
# ---------------------------------------------------------------------------------------------

def content_digest(gt):
    return hashlib.sha256(json.dumps([[n["type"], n["text"]] for n in gt["nodes"]], ensure_ascii=False).encode()).hexdigest()


def cross_set(rows):
    """rows = manifest rows. Flags identical pixels with different GT, near-duplicate layout signatures across splits, duplicate content."""
    px, by_sig, by_content = {}, {}, {}
    flags = {"same_pixels_conflicting_gt": [], "near_duplicate_across_splits": [], "duplicate_content": []}
    for r in rows:
        if r["image_sha256"] in px and px[r["image_sha256"]]["gt_sha256"] != r["gt_sha256"]:
            flags["same_pixels_conflicting_gt"].append((px[r["image_sha256"]]["image"], r["image"]))
        px.setdefault(r["image_sha256"], r)
        by_sig.setdefault(r["layout_signature"], []).append(r)
        by_content.setdefault(r["content_sha256"], []).append(r)
    for sig, grp in by_sig.items():
        splits = {g["split"] for g in grp}
        if len(splits) > 1 and len({(g["category"], g["variant"]) for g in grp}) < len(grp):
            flags["near_duplicate_across_splits"].append([g["image"] for g in grp])
    for c, grp in by_content.items():
        if len({g["source"] for g in grp}) > 1:
            flags["duplicate_content"].append([g["image"] for g in grp])
    return flags
