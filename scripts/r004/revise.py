"""R004 · second-round offline re-check (REVISE): the statistics the first report collapsed.

Reads the sealed capture and the simulator GT only — no model, no network, no pixel change.
Everything here separates what the first report reported as one number:

  block verdicts      geometric match ≠ correct: a block is "correct" only when its own content
                      check passes (text / key fields / table topology / formula / image binding);
  key-field items     sign, decimal, value, unit and header→cell binding per E0–E3, with
                      should / correct / wrong / missing / cannot / false-addition columns;
  table divergence    the first visible error of the four table regions: crop pixels → raw
                      response → conversion → final Markdown, read with an independent OTSL reader;
  cache ledger        every client request joined to its server task and classified as first pass,
                      full prompt-cache hit (proven by an identical earlier crop digest), prefix
                      reuse or unknown;
  time budget         the page-time sum decomposed on the event clock (layout, crop, requests,
                      gaps, post-processing, between pages) — only what the recorder timed;
  white border        O vs T (record shift only), O vs W (real padding), T vs W, each with raw
                      bytes / declared image normalisation / semantic verdict / both-correct;
  text slice          what is visible before the 0.9B call for text regions (crop shape, ink) and
                      the post-hoc content class that needs the recognition result.
"""
from __future__ import annotations

import hashlib
import io
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from scripts.r004 import judge as J

# ---------------------------------------------------------------------------------------------
# 1. block verdicts: matched is not correct
# ---------------------------------------------------------------------------------------------

NO_CONTENT_CHECK = ("header", "footer")          # classes the judge never compares (nothing to evaluate)


def block_rows(gt, output, verdict=None, inverse=None):
    """One row per GT node (and per unmatched block) of a page: matched / correct / wrong / missing /
    extra / n/a with the reason. ``verdict`` may be passed to avoid re-running the judge."""
    v = verdict or J.evaluate(gt, output, inverse)
    nodes, blocks = gt["nodes"], output.get("blocks", [])
    e = v["errors"]
    al = v.get("align")
    text_bad = set(e["text"])
    kf_bad = {k["id"] for k in e["key_field"] if isinstance(k, dict)}
    trunc_bad = set(e["truncated"])
    formula_bad = {f["id"] for f in e["formula"]}
    table_reason = ("table_topology" if any(isinstance(t, dict) and "expected" in t for t in e["table"])
                    else "table_cells" if e["table"] else None)
    image_bad = bool(e["image"])
    rows = []
    if al is None:                                             # blank output: every node is missing
        for n in nodes:
            rows.append({"node": n["id"], "type": n["type"], "class": J.LABEL_CLASS.get(n["label"]), "label": n["label"],
                         "block": None, "verdict": "missing", "reasons": ["missing"] if n.get("bbox") else ["no_box"]})
        return rows
    for gi, bi, iou in al["matches"]:
        n = nodes[gi]
        reasons = [r for r, bad in (("text", n["id"] in text_bad), ("key_field", n["id"] in kf_bad),
                                    ("truncated", n["id"] in trunc_bad), ("formula", n["id"] in formula_bad),
                                    (table_reason, n["type"] == "table" and table_reason is not None),
                                    ("image_binding", n["type"] == "figure" and image_bad)) if bad]
        verdict_ = "n/a" if n["type"] in NO_CONTENT_CHECK else ("wrong" if reasons else "correct")
        rows.append({"node": n["id"], "type": n["type"], "class": J.LABEL_CLASS.get(n["label"]), "label": n["label"],
                     "block": bi, "iou": round(iou, 3), "verdict": verdict_, "reasons": reasons})
    for gi in al["unmatched_gt"]:
        n = nodes[gi]
        rows.append({"node": n["id"], "type": n["type"], "class": J.LABEL_CLASS.get(n["label"]), "label": n["label"],
                     "block": None, "verdict": "missing", "reasons": ["missing"]})
    for bi in al["unmatched_blocks"]:
        b = blocks[bi]
        rows.append({"node": None, "type": None, "class": J.LABEL_CLASS.get(b["label"]), "label": b["label"],
                     "block": bi, "verdict": "extra", "reasons": ["extra"]})
    return rows


VERDICT_KEYS = ("matched", "correct", "wrong", "missing", "extra", "n/a")


def block_counts(rows):
    """{matched, correct, wrong, missing, extra, n/a, unknown} — matched = correct + wrong + n/a."""
    c = Counter(r["verdict"] for r in rows)
    out = {"matched": c["correct"] + c["wrong"] + c["n/a"], "correct": c["correct"], "wrong": c["wrong"],
           "missing": c["missing"], "extra": c["extra"], "n/a": c["n/a"], "unknown": 0}
    assert out["matched"] + out["missing"] == len([r for r in rows if r["node"] is not None]), "GT nodes must partition"
    return out


def block_table(rows_by_page):
    """Per class and total, with the sum checks the first report left implicit."""
    per_class = defaultdict(lambda: dict.fromkeys(VERDICT_KEYS, 0))
    reasons = Counter()
    for rows in rows_by_page.values():
        for r in rows:
            cls = r["class"] or "unknown"
            cc = block_counts([r])
            for k in VERDICT_KEYS:
                per_class[cls][k] += cc[k]
            for reason in r["reasons"]:
                reasons[reason] += 1
    total = {k: sum(v[k] for v in per_class.values()) for k in VERDICT_KEYS}
    total["gt_nodes"] = total["matched"] + total["missing"]
    total["blocks"] = total["matched"] + total["extra"]
    return {"per_class": dict(sorted(per_class.items())), "total": total, "reasons": dict(sorted(reasons.items()))}


# ---------------------------------------------------------------------------------------------
# 2. key-field items from the real annotations
# ---------------------------------------------------------------------------------------------

ITEM_TYPES = ("sign", "decimal", "value", "unit", "header")


def _split_amount(s, d):
    return {"sign": s, "int": d.split(".")[0], "dec": d.split(".")[1] if "." in d else ""}


def _amount_node_ids(gt):
    """GT nodes that carry annotated amounts: direct ``amounts[node]`` entries."""
    return {nid for nid in gt["amounts"] if "/" not in nid}


def html_grid(md):
    """Expanded grid {(row, col): (text, is_start)} of the first <table>; a colspan fills every
    covered column with the same text (only the first is a start)."""
    rows = J.parse_html_table(md)
    grid = {}
    if rows is None:
        return None
    for r, cells in enumerate(rows):
        col = 0
        for text, span in cells:
            for k in range(span):
                grid[(r, col + k)] = (text, k == 0)
            col += span
    return grid


def _gt_headers(gt):
    """{col: header text above that column} — the deepest header row's cell covering the column."""
    t = gt["table"]
    out = {}
    for c in t["cells"]:
        if c["header"]:
            for k in range(c["span"]):
                out[c["col"] + k] = (c["row"], c["text"])
    return {col: txt for col, (row, txt) in out.items()}


def key_field_items(gt, output, verdict=None, inverse=None):
    """Item-level table for one page. Every GT amount (paragraph nodes with an annotated amount,
    table price / quantity / unit cells) yields sign / decimal / value / unit items as applicable;
    every GT body cell yields one header-binding item (header text above the column + cell text at
    the same grid position). Status: correct / wrong / missing (block or position absent) /
    cannot (block present, content unreadable). False additions: amounts beyond the GT count in a
    block, negative signs beyond the GT count, non-empty output cells at grid positions the GT
    grid does not have."""
    v = verdict or J.evaluate(gt, output, inverse)
    rows = block_rows(gt, output, v, inverse)
    node_of = {r["node"]: r for r in rows if r["node"] is not None}
    blocks = output.get("blocks", [])
    al = v.get("align")
    matched = {gi: bi for gi, bi, _ in al["matches"]} if al else {}
    items = []                                            # (type, status, where, expected, got)
    false_add = Counter()
    # ---- paragraph amounts (annotated by node id)
    for i, n in enumerate(gt["nodes"]):
        if n["id"] not in gt["amounts"] or "/" in n["id"] or n["type"] == "table":
            continue
        ga = J.amounts(n["text"])
        r = node_of.get(n["id"])
        if r is None or r["block"] is None:
            for k, (s, d, u) in enumerate(ga):
                for t in _applicable(s, d, u):
                    items.append((t, "missing", f"{n['id']}#{k}", _exp(s, d, u, t), None))
            continue
        oa = J.amounts(blocks[r["block"]].get("content", ""))
        for k in range(max(len(ga), len(oa))):
            if k >= len(oa):
                for t in _applicable(*ga[k]):
                    items.append((t, "missing", f"{n['id']}#{k}", _exp(*ga[k], t), None))
                continue
            if k >= len(ga):
                false_add["amount"] += 1
                false_add["sign"] += oa[k][0] == "-"
                continue
            s, d, u = ga[k]
            os_, od, ou = oa[k]
            gs, os2 = _split_amount(s, d), _split_amount(os_, od)
            for t in _applicable(s, d, u):
                exp, got = _exp(s, d, u, t), _exp(os_, od, ou, t)
                items.append((t, "correct" if exp == got else "wrong", f"{n['id']}#{k}", exp, got))
    # ---- table cells (annotated by the GT cell list)
    if gt.get("table"):
        t = gt["table"]
        tbl_row = next((r for r in rows if r["type"] == "table"), None)
        grid = html_grid(output.get("markdown", "")) if tbl_row is not None and tbl_row["block"] is not None else None
        headers = _gt_headers(gt)
        body = [c for c in t["cells"] if not c["header"]]
        unit_col = t["grid_cols"] - 1
        for c in body:
            key = (c["row"], c["col"])
            where = f"r{c['row']}c{c['col']}"
            if tbl_row is None or tbl_row["block"] is None:
                for ty in ("header",):
                    items.append((ty, "missing", where, (headers.get(c["col"]), c["text"]), None))
                continue
            if grid is None:
                items.append(("header", "cannot", where, (headers.get(c["col"]), c["text"]), None))
                continue
            got = grid.get(key, (None, False))[0]
            # the binding item asks "is this value under this header": header and cell text are compared
            # with the semantic key (the sign itself is a separate item), so −4294.69 ≡ -4294.69 here
            exp_hdr = (J.norm(headers.get(c["col"]) or ""), J.norm(c["text"]))
            got_hdr = (None, None) if got is None else (J.norm(_grid_header(grid, c["row"], c["col"], t["header_rows"]) or ""), J.norm(got))
            status = "missing" if got is None else ("correct" if got_hdr == exp_hdr else "wrong")
            items.append(("header", status, where, exp_hdr, got_hdr))
            if got is None:
                continue
            if c["col"] == unit_col:
                items.append(("unit", "correct" if J.norm(c["text"]) == J.norm(got) else "wrong", where, c["text"], got))
            else:
                ga, oa = J.amounts(c["text"]), J.amounts(got)
                if not ga:
                    continue
                if not oa:
                    for ty in _applicable(*ga[0]):
                        items.append((ty, "missing", where, _exp(*ga[0], ty), None))
                    continue
                for ty in _applicable(*ga[0]):
                    items.append((ty, "correct" if _exp(*ga[0], ty) == _exp(*oa[0], ty) else "wrong", where,
                                  _exp(*ga[0], ty), _exp(*oa[0], ty)))
        # false additions in the output grid: non-empty cells at positions the GT grid does not have
        if grid is not None:
            gt_pos = {(c["row"], c["col"]) for c in t["cells"]}
            n_gt_cols = t["grid_cols"]
            for (r_, c_), (txt, start) in grid.items():
                if (r_, c_) not in gt_pos and (c_ >= n_gt_cols or r_ >= t["grid_rows"]) and txt.strip():
                    false_add["cell"] += 1
    # ---- the sum linkage item
    if gt.get("table"):
        sum_ok = any(J.norm(gt["table"]["sum_text"]) in J.norm(b.get("content", "")) for b in blocks)
        items.append(("sum", "correct" if sum_ok else ("wrong" if blocks else "missing"), "sum", gt["table"]["sum_text"], sum_ok))
    return items, dict(false_add)


def _grid_header(grid, row, col, header_rows):
    """Header text above a body cell: the deepest header row's cell covering the column (a colspan
    fills every covered column in ``html_grid``), so a merged header is reported once per column."""
    return grid.get((header_rows - 1, col), (None, False))[0]


def _applicable(s, d, u):
    out = ["value"]
    if s == "-":
        out.append("sign")
    if "." in d:
        out.append("decimal")
    if u:
        out.append("unit")
    return out


def _exp(s, d, u, t):
    a = _split_amount(s, d)
    return {"sign": a["sign"], "decimal": a["dec"], "value": a["int"], "unit": u}[t]


def item_table(items_by_page):
    """{type: {should, correct, wrong, missing, cannot}} + false additions; N/A (should = 0) is left to the report."""
    out = {t: {"should": 0, "correct": 0, "wrong": 0, "missing": 0, "cannot": 0} for t in ITEM_TYPES + ("sum",)}
    fa = Counter()
    for items, false_add in items_by_page.values():
        for (t, status, _where, _e, _g) in items:
            out[t]["should"] += 1
            out[t][status] += 1
        for k, n in false_add.items():
            fa[k] += n
    for t in out.values():
        assert t["correct"] + t["wrong"] + t["missing"] + t["cannot"] == t["should"], "items must partition"
    return {"per_type": out, "false_additions": dict(fa)}


# ---------------------------------------------------------------------------------------------
# 3. table first divergence: crop pixels → raw response → conversion → final Markdown
# ---------------------------------------------------------------------------------------------

INK = 128


def _ink_structure(png):
    """Row bands and, per body text band, the x-ranges of its cells (gaps ≥ 14 px split cells)."""
    import numpy as np
    from PIL import Image
    im = np.array(Image.open(io.BytesIO(png)).convert("L"))
    H, W = im.shape
    ink = im < INK
    rows = ink.sum(1)
    bands, inb = [], False
    for y, val in enumerate(rows):
        if val > 0 and not inb:
            start, inb = y, True
        if val == 0 and inb:
            bands.append((start, y - 1))
            inb = False
    if inb:
        bands.append((start, H - 1))
    out = {"width": W, "height": H, "ink_pixels": int(ink.sum()), "bands": [], "rules": [],
           "touches_edge": bool(ink[0].any() or ink[-1].any() or ink[:, 0].any() or ink[:, -1].any())}
    for y0, y1 in bands:
        seg = ink[y0:y1 + 1]
        if (seg.any(0)).sum() >= 0.9 * W and (seg.any(1)).sum() <= 4:
            out["rules"].append([y0, y1])
            continue
        col = seg.any(0)
        xs, ins = [], False
        for x, val in enumerate(col):
            if val and not ins:
                x0, ins = x, True
            if not val and ins:
                xs.append((x0, x - 1))
                ins = False
        if ins:
            xs.append((x0, W - 1))
        merged = []
        for a, b in xs:
            if merged and a - merged[-1][1] < 14:
                merged[-1] = (merged[-1][0], b)
            else:
                merged.append((a, b))
        out["bands"].append({"y": [y0, y1], "cells_x": [list(m) for m in merged]})
    return out


def _events(run_dir):
    """The sealed event log as a list (read once, handle closed)."""
    return [json.loads(l) for l in (Path(run_dir) / "events.jsonl").read_bytes().splitlines() if l.strip()]


def _crop_objects(run_dir, page_id):
    """{region: {'png_sha', 'png', 'box', 'crop_shape', 'label'}} from the sealed crop event."""
    ev = _events(run_dir)
    out, boxes = {}, None
    for e in ev:
        if e["page_id"] != page_id or e["stage"] != "crop" or e["state"] != "ok":
            continue
        for o in e["objects"]:
            if o["role"] == "transform":
                tr = json.loads((Path(run_dir) / "objects" / o["sha256"]).read_text(encoding="utf8"))
                boxes = {f"r{j}": m for j, m in enumerate(tr["post_merge_blocks"])}
        pngs = [o for o in e["objects"] if o["role"] == "crop" and o["format"] == "png"]
        if pngs and boxes:
            for j, o in enumerate(pngs):                      # crop objects come in region order
                key = f"r{j}"
                data = (Path(run_dir) / "objects" / o["sha256"]).read_bytes()
                out[key] = {"png_sha": o["sha256"], "png": data, "box": boxes[key]["box"],
                            "crop_shape": boxes[key]["crop_shape"], "label": boxes[key].get("label")}
    return out


def _raw_responses(run_dir, page_id):
    """{region: {'text', 'sha', 'request_id', 'prompt', 'image_sha', 'usage'}} from the sealed request/response events."""
    ev = _events(run_dir)
    out, begins = {}, {}
    for e in ev:
        if e["page_id"] != page_id:
            continue
        if e["stage"] == "request" and e["state"] == "begin":
            req = json.loads((Path(run_dir) / "objects" / e["objects"][0]["sha256"]).read_text(encoding="utf8"))
            prompt = next((p["text"] for m in req["messages"] for p in m["content"] if p.get("type") == "text"), None)
            img = next((o for o in e["objects"] if o["role"] == "encoded_image"), None)
            begins[e["request_id"]] = {"request_id": e["request_id"], "prompt": prompt, "image_sha": img["sha256"] if img else None,
                                       "attempt": e["attempt"]}
        if e["stage"] == "response" and e["state"] == "ok":
            b = begins[e["request_id"]]
            txt = next(o for o in e["objects"] if o["role"] == "raw_response" and o["format"] == "utf8")
            js = next(o for o in e["objects"] if o["role"] == "raw_response" and o["format"] == "json")
            usage = json.loads((Path(run_dir) / "objects" / js["sha256"]).read_text(encoding="utf8")).get("usage")
            out[e["regions"][0]] = {**b, "text": (Path(run_dir) / "objects" / txt["sha256"]).read_bytes().decode("utf8"),
                                   "sha": txt["sha256"], "usage": usage}
    return out


def _parsed_blocks(run_dir, page_id):
    """The production parsed block list of one page from the sealed parse event."""
    for e in _events(run_dir):
        if e["page_id"] == page_id and e["stage"] == "parse" and e["state"] == "ok":
            d = json.loads((Path(run_dir) / "objects" / next(o["sha256"] for o in e["objects"] if o["role"] == "parsed_blocks")).read_text(encoding="utf8"))
            pl = d["parsing_res_list"]
            return pl[0] if pl and isinstance(pl[0], list) else pl
    return None


def table_divergence(run_dir, sim_dir, pages, cache=None):
    """Four rows (two sources × original / padded). ``cache`` = the per-request ledger from
    ``cache_ledger`` (optional, adds the server-side evidence). Read-only on the sealed trace."""
    rows = []
    for p in pages:
        stem = p["page"][:-4]
        cat, var = stem.split("__")
        gt = json.loads((Path(sim_dir) / "locked/dev/D1/gt" / f"{stem}.json").read_text(encoding="utf8"))
        if not gt.get("table"):
            continue
        inv = gt["inverse"] if var != "orig" else None
        crops = _crop_objects(run_dir, p["page_id"])
        resp = _raw_responses(run_dir, p["page_id"])
        region = next(r for r, c in crops.items() if c["label"] == "table")
        crop, raw = crops[region], resp[region]
        t = gt["table"]
        # ---- 1. render / crop: how many columns are in the pixels, is every GT cell's ink inside the crop
        # the detector box is in page coordinates; map its corners back to original coordinates
        cb = crop["box"]
        corner = lambda x, y: J.inverse_project({"bbox": [x, y, x, y]}, inv)
        ox1, oy1 = corner(cb[0], cb[1])[:2]
        ox2, oy2 = corner(cb[2], cb[3])[:2]
        ink = _ink_structure(crop["png"])
        scale_x = ink["width"] / (cb[2] - cb[0])          # crop pixels per page pixel (1.0 here)
        scale_y = ink["height"] / (cb[3] - cb[1])
        dx, dy = ox1 - cb[0], oy1 - cb[1]                  # original minus page coordinates (0 or the padding)
        # a GT cell is "visible" when the crop carries ink inside the cell's interior (cell box shrunk
        # by 6 px: the box is the layout cell, the ink is the text); "text cut" when ink inside a cell
        # interior reaches the crop border. A cell box partly outside the crop is padding only.
        import numpy as np
        from PIL import Image
        arr = np.array(Image.open(io.BytesIO(crop["png"])).convert("L")) < INK
        cells_with_ink, cells_cut, boxes_outside = 0, 0, 0
        for c in t["cells"]:
            if not c["text"]:
                continue
            gx1, gy1, gx2, gy2 = c["bbox"]
            rx1, ry1 = int(round((gx1 - dx - cb[0]) * scale_x)) + 6, int(round((gy1 - dy - cb[1]) * scale_y)) + 6
            rx2, ry2 = int(round((gx2 - dx - cb[0]) * scale_x)) - 6, int(round((gy2 - dy - cb[1]) * scale_y)) - 6
            ix1, iy1, ix2, iy2 = max(0, rx1), max(0, ry1), min(arr.shape[1], rx2), min(arr.shape[0], ry2)
            boxes_outside += not (0 <= rx1 and 0 <= ry1 and rx2 <= arr.shape[1] and ry2 <= arr.shape[0])
            if ix2 <= ix1 or iy2 <= iy1:
                cells_cut += 1
                continue
            sub = arr[iy1:iy2, ix1:ix2]
            has = bool(sub.any())
            cells_with_ink += has
            H_, W_ = arr.shape                                  # text ink on the crop border inside this cell = cut
            edge = ((iy1 == 0 and bool(arr[0, ix1:ix2].any())) or (iy2 == H_ and bool(arr[H_ - 1, ix1:ix2].any())) or
                    (ix1 == 0 and bool(arr[iy1:iy2, 0].any())) or (ix2 == W_ and bool(arr[iy1:iy2, W_ - 1].any())))
            cells_cut += edge
        n_text_cells = sum(1 for c in t["cells"] if c["text"])
        qty_col = t["grid_cols"] - 2
        qty = [c for c in t["cells"] if c["col"] == qty_col and not c["header"]]
        body_bands = [b for b in ink["bands"] if b["cells_x"]]
        n_cols_body = Counter(len(b["cells_x"]) for b in body_bands)   # text cells per ink row (header + body rows)
        # where the quantity column's ink sits, read from the ink rows that resolve into grid_cols cells
        qty_ink = ([min(b["cells_x"][qty_col][0] for b in body_bands if len(b["cells_x"]) == t["grid_cols"]),
                    max(b["cells_x"][qty_col][1] for b in body_bands if len(b["cells_x"]) == t["grid_cols"])]
                   if any(len(b["cells_x"]) == t["grid_cols"] for b in body_bands) else None)
        # ---- 2. raw response: independent OTSL read
        otsl = J.parse_otsl(raw["text"])
        # ---- 3. conversion: production parsed block vs independent read of the same markup
        plist = _parsed_blocks(run_dir, p["page_id"])
        prod_html = plist[int(region[1:])]["content"] if plist else None
        ind_rows = [[(c["text"], c["colspan"]) for c in sorted(otsl["cells"], key=lambda c: c["col"]) if c["row"] == r] for r in range(otsl["n_rows"])]
        conv_equal = (prod_html is not None and J.parse_html_table(prod_html) == ind_rows
                      and J.table_topology(J.parse_html_table(prod_html))[:2] == (otsl["n_rows"], otsl["n_cols"])
                      and J.table_topology(J.parse_html_table(prod_html))[2] == tuple((r_, c_, s_) for r_, c_, s_, _ in otsl["merged"] if s_ > 1))
        # ---- 4. final Markdown: structure, texts, which column the quantities sit in
        live = (Path(run_dir) / "md" / f"{stem}.md").read_text(encoding="utf8")
        grid = html_grid(live)
        hdr = _gt_headers(gt)
        qty_col_out = Counter(next((col for (r_, col), (txt, _s) in grid.items() if r_ == c["row"] and J.norm(txt) == J.norm(c["text"])), None)
                              for c in qty)                       # the column each quantity value actually sits in
        qty_col_actual = [next((col for (r_, col), (txt, _s) in grid.items() if r_ == c["row"] and J.norm(txt) == J.norm(c["text"])), None) for c in qty]
        qty_header_out = sorted({_grid_header(grid, c["row"], col, t["header_rows"]) for c, col in zip(qty, qty_col_actual) if col is not None})
        exp_top = (t["grid_rows"], t["grid_cols"], tuple((c["row"], c["col"], c["span"]) for c in t["cells"] if c["span"] > 1 and c["header"]))
        got_top = J.table_topology(J.parse_html_table(live))
        out_texts = {J.norm(g[0]) for g in grid.values()} if grid else set()
        values_present = sum(1 for c in t["cells"] if c["text"] and J.norm(c["text"]) in out_texts)
        qty_at_expected = sum(1 for c in qty if grid and grid.get((c["row"], c["col"]), (None,))[0] is not None
                              and J.norm(grid[(c["row"], c["col"])][0]) == J.norm(c["text"]))
        crop_ok = cells_with_ink == n_text_cells and cells_cut == 0
        otsl_merged = tuple((r_, c_, s_) for r_, c_, s_, _rs in otsl["merged"] if s_ > 1)
        gt_merged = tuple((c["row"], c["col"], c["span"]) for c in t["cells"] if c["span"] > 1 and c["header"])
        first_div = ("crop" if not crop_ok else
                     "raw_response" if (otsl["n_rows"], otsl["n_cols"]) != (t["grid_rows"], t["grid_cols"]) or otsl_merged != gt_merged else
                     "conversion" if not conv_equal else "final" if got_top != exp_top else "none")
        row = {"category": cat, "variant": var, "page": p["page_id"], "region": region,
               "crop": {"width": ink["width"], "height": ink["height"], "crop_shape_hwc": list(crop["crop_shape"]),
                        "png_sha256": crop["png_sha"], "encoded_image_sha256": raw["image_sha"],
                        "box_in_original_coords": [round(ox1, 1), round(oy1, 1), round(ox2, 1), round(oy2, 1)],
                        "gt_table_bbox": next(n["bbox"] for n in gt["nodes"] if n["type"] == "table"),
                        "text_cells_per_ink_row": dict(n_cols_body), "rule_lines": len(ink["rules"]), "any_ink_on_crop_border": ink["touches_edge"],
                        "gt_text_cells": n_text_cells, "gt_cells_with_ink_inside": cells_with_ink, "gt_cells_text_cut": cells_cut,
                        "gt_cell_boxes_partly_outside": boxes_outside, "qty_values": [c["text"] for c in qty], "qty_ink_x_range": qty_ink,
                        "ink_rows": [{"y": b["y"], "cells_x": b["cells_x"]} for b in body_bands],
                        "stage_ok": crop_ok},
               "request": {"request_id": raw["request_id"], "prompt": raw["prompt"], "completion_tokens": (raw["usage"] or {}).get("completion_tokens"),
                           "prompt_tokens": (raw["usage"] or {}).get("prompt_tokens"), "cached_tokens": ((raw["usage"] or {}).get("prompt_tokens_details") or {}).get("cached_tokens")},
               "raw_response": {"sha256": raw["sha"], "n_rows": otsl["n_rows"], "n_cols": otsl["n_cols"], "row_widths": otsl["row_widths"],
                                "merged": otsl["merged"], "empty_cells": otsl["empty_cells"], "tags": otsl["tags"],
                                "header_row": [c["text"] for c in sorted(otsl["cells"], key=lambda c: c["col"]) if c["row"] == 0]},
               "conversion": {"production_html_equals_independent_read": conv_equal, "production_html": prod_html},
               "final": {"topology_expected": exp_top, "topology_got": got_top,
                         "qty_values_found_at_columns": dict(qty_col_out), "header_above_qty_positions": qty_header_out,
                         "expected_qty_header": hdr.get(qty_col), "gt_cell_texts_present": values_present,
                         "gt_cells_with_text": sum(1 for c in t["cells"] if c["text"]), "qty_cells_at_expected_position": qty_at_expected,
                         "qty_cells_total": len(qty)},
               "first_visible_divergence": first_div}
        if cache:
            cr = next((r for r in cache["requests"] if r["page"] == p["page_id"] and r["region"] == region), None)
            if cr:
                row["cache"] = {k: cr[k] for k in ("class", "server_cached_tokens", "server_image_encoded", "server_full_hit", "reuses_request", "ms")}
        rows.append(row)
    return rows


# ---------------------------------------------------------------------------------------------
# 4. cache ledger: every request joined to its server task
# ---------------------------------------------------------------------------------------------

PREFIX_ONLY = 5        # tokens of the shared system prefix; seen as `cached n_tokens = 5` on every non-first request


def server_ledger(path):
    """Per-request rows from llama-server's own markers (read-only reuse of the R003 audit regexes).
    No request body is logged; the join to client requests is by ordinal (concurrency 1, no retries)."""
    from scripts.r003 import audit as A
    rows, cur = [], None
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            if "update:" in line[:60] or " update:" in line:
                continue
            m = A.TS.match(line)
            t = A.ts_seconds(m) if m else None
            if "chat format:" in line:
                cur = {"ordinal": len(rows) + 1, "t_start": t, "id_task": None, "n_tokens": None, "cached_n_tokens": None,
                       "image_encoded": False, "full_hit": False, "n_past": None, "peval_ms": None, "peval_tokens": None,
                       "eval_ms": None, "eval_tokens": None, "t_end": None, "outcome": None}
                rows.append(cur)
            elif cur is None:
                continue
            elif "processing task, is_child" in line:
                mt = A.R_TASKID.search(line)
                if mt:
                    cur["id_task"] = int(mt.group(1))
            elif "new prompt" in line:
                mt = A.R_NEWTOK.search(line)
                if mt:
                    cur["n_tokens"] = int(mt.group(1))
            elif "cached n_tokens" in line:
                mc = A.R_CACHED.search(line)
                if mc:
                    cur["cached_n_tokens"] = int(mc.group(1))
            elif "process_mtmd" in line:
                cur["image_encoded"] = True
            elif "need to evaluate at least" in line:
                mh = A.R_HIT.search(line)
                cur["full_hit"] = True
                if mh:
                    cur["n_past"] = int(mh.group(2))
            elif "print_timing" in line:
                for rx, name in ((A.R_PEVAL, "peval"), (A.R_EVAL, "eval")):
                    mm = rx.search(line)
                    if mm:
                        ms, tok = float(mm.group(1)), int(mm.group(2))
                        if name == "peval":
                            cur["peval_ms"], cur["peval_tokens"] = ms, tok
                        else:
                            cur["eval_ms"], cur["eval_tokens"] = ms, tok
            elif "release:" in line and "stop processing" in line:
                cur["t_end"] = t
                if cur["outcome"] is None:
                    cur["outcome"] = "release"
            elif "got exception" in line:
                cur["outcome"] = "exception"
                if cur["t_end"] is None:
                    cur["t_end"] = t
    return rows


def cache_ledger(run_dir, judge_block_ok=None):
    """Join client requests (events.jsonl) with server tasks (server.log) by ordinal.
    ``judge_block_ok`` = {page_id: set(block_index)} of blocks whose own content check passed.
    Class per request: first_pass | full_hit | prefix_reuse | unknown. A full hit is *proven* when
    an earlier request sent the byte-identical encoded image (same sha256) and the server reports
    n_past = n_tokens with no image encoding; otherwise it is 'unproven'."""
    run_dir = Path(run_dir)
    ev = _events(run_dir)
    labels, begins, ok = {}, {}, {}
    for e in ev:
        if e["stage"] == "crop" and e["state"] == "ok":
            for o in e["objects"]:
                if o["role"] == "transform":
                    for j, m in enumerate(json.loads((run_dir / "objects" / o["sha256"]).read_text(encoding="utf8"))["post_merge_blocks"]):
                        labels[(e["page_id"], f"r{j}")] = m.get("label")
        if e["stage"] == "request" and e["state"] == "begin":
            img = next((o for o in e["objects"] if o["role"] == "encoded_image"), None)
            begins[e["request_id"]] = {"page": e["page_id"], "region": e["regions"][0], "begin_ns": e["mono_ns"], "attempt": e["attempt"],
                                       "image_sha": img["sha256"] if img else None}
        if e["stage"] == "response" and e["state"] == "ok":
            ok[e["request_id"]] = (e["mono_ns"], e["attempt"])
    reqs = []
    for rid, b in begins.items():
        if rid in ok:
            reqs.append({**b, "request_id": rid, "end_ns": ok[rid][0], "ms": (ok[rid][0] - b["begin_ns"]) / 1e6})
    reqs.sort(key=lambda r: r["begin_ns"])
    server = server_ledger(run_dir / "server.log") if (run_dir / "server.log").is_file() else []
    rows, seen_image = [], {}
    for k, r in enumerate(reqs):
        s = server[k] if k < len(server) else {}
        from scripts.r004 import cost as _C
        cls = _C._class(labels.get((r["page"], r["region"])))        # the cost table's key: the pipeline label
        cached, enc, hit = s.get("cached_n_tokens"), s.get("image_encoded"), s.get("full_hit")
        if hit and not enc and s.get("n_past") == s.get("n_tokens"):
            kind = "full_hit"
        elif enc and (cached is None or cached <= PREFIX_ONLY):
            kind = "first_pass"
        elif enc and cached and cached < (s.get("n_tokens") or 0) - 1:
            kind = "prefix_reuse"
        else:
            kind = "unknown"
        reuse = seen_image.get(r["image_sha"]) if r["image_sha"] else None
        if r["image_sha"]:
            seen_image.setdefault(r["image_sha"], r["request_id"])
        proven = (kind == "full_hit" and reuse is not None and
                  next((q for q in rows if q["request_id"] == reuse), {}).get("server_n_tokens") == s.get("n_tokens"))
        rows.append({"page": r["page"], "region": r["region"], "request_id": r["request_id"], "class": cls, "label": labels.get((r["page"], r["region"])),
                     "ms": round(r["ms"], 1), "kind": kind, "hit_proven": bool(proven), "reuses_request": reuse if kind == "full_hit" else None,
                     "same_image_sha_earlier": reuse, "server_id_task": s.get("id_task"), "server_n_tokens": s.get("n_tokens"),
                     "server_cached_tokens": cached, "server_image_encoded": bool(enc), "server_full_hit": bool(hit), "server_n_past": s.get("n_past"),
                     "server_peval_ms": s.get("peval_ms"), "server_eval_ms": s.get("eval_ms"), "server_outcome": s.get("outcome"),
                     "server_ms": round((s["t_end"] - s["t_start"]) * 1000, 1) if s.get("t_start") is not None and s.get("t_end") is not None else None,
                     "image_sha256": r["image_sha"]})
    for r in rows:
        r["block_ok"] = bool((judge_block_ok or {}).get(r["page"]) and int(r["region"][1:]) in judge_block_ok[r["page"]])
    by_class = defaultdict(lambda: {"regions": 0, "requests": 0, "first_pass": 0, "full_hit": 0, "full_hit_proven": 0, "prefix_reuse": 0, "unknown": 0,
                                    "ms_first_pass": 0.0, "ms_full_hit": 0.0, "block_ok": 0})
    for r in rows:
        c = by_class[r["class"]]
        c["requests"] += 1
        c[r["kind"]] += 1
        c["full_hit_proven"] += r["kind"] == "full_hit" and r["hit_proven"]
        c["ms_first_pass" if r["kind"] == "first_pass" else "ms_full_hit"] += r["ms"]
        c["block_ok"] += r["block_ok"]
    per_page = defaultdict(lambda: {"requests": 0, "first_pass": 0, "full_hit": 0})
    for r in rows:
        per_page[r["page"]]["requests"] += 1
        per_page[r["page"]][r["kind"]] += 1
    return {"requests": rows,
            "by_class": {k: {kk: (round(vv, 1) if isinstance(vv, float) else vv) for kk, vv in v.items()} for k, v in sorted(by_class.items())},
            "per_page": dict(sorted(per_page.items())),
            "totals": {"client_requests": len(reqs), "server_tasks": len(server), "joined": len(rows),
                       "first_pass": sum(1 for r in rows if r["kind"] == "first_pass"), "full_hit": sum(1 for r in rows if r["kind"] == "full_hit"),
                       "full_hit_proven": sum(1 for r in rows if r["kind"] == "full_hit" and r["hit_proven"]),
                       "prefix_reuse": sum(1 for r in rows if r["kind"] == "prefix_reuse"), "unknown": sum(1 for r in rows if r["kind"] == "unknown"),
                       "same_image_earlier_not_hit": sum(1 for r in rows if r["same_image_sha_earlier"] and r["kind"] != "full_hit"),
                       "ms_first_pass": round(sum(r["ms"] for r in rows if r["kind"] == "first_pass"), 1),
                       "ms_full_hit": round(sum(r["ms"] for r in rows if r["kind"] == "full_hit"), 1),
                       "client_minus_server_ms_max": max((r["ms"] - r["server_ms"] for r in rows if r["server_ms"] is not None), default=None),
                       "client_minus_server_ms_min": min((r["ms"] - r["server_ms"] for r in rows if r["server_ms"] is not None), default=None)},
            "cache_type": "llama-server prompt cache (KV reuse of an identical prefix incl. image embeds; generation still runs; "
                          "client-side the only cache is PaddleX's own image skip, not observed here)"}


# ---------------------------------------------------------------------------------------------
# 5. time budget of the page-time sum on the event clock
# ---------------------------------------------------------------------------------------------

def time_budget(run_dir):
    """Per page: load, layout, select+crop+encode, requests (first pass / hit), gaps between requests,
    post-processing, event window, page_ms (perf_counter boundary) and the residual; plus the
    capture milestones from run.json decomposed on their common origin."""
    run_dir = Path(run_dir)
    ev = _events(run_dir)
    page_rows = [json.loads(l) for l in (run_dir / "pages.jsonl").read_text(encoding="utf8").splitlines() if l.strip()]
    pages = {p["page_id"]: p for p in page_rows}
    run = json.loads((run_dir / "run.json").read_text(encoding="utf8"))
    by_page = defaultdict(list)
    for e in ev:
        by_page[e["page_id"]].append(e)
    cache = cache_ledger(run_dir)
    kind_of = {r["request_id"]: r["kind"] for r in cache["requests"]}
    out = {}
    for pid, es in sorted(by_page.items()):
        t = {(e["stage"], e["state"]): e["mono_ns"] for e in es}
        first_req = min((e["mono_ns"] for e in es if e["stage"] == "request" and e["state"] == "begin"), default=None)
        last_resp = max((e["mono_ns"] for e in es if e["stage"] == "response" and e["state"] == "ok"), default=None)
        d = lambda a, b: (t[b] - t[a]) / 1e6 if a in t and b in t else None
        req_fp = req_hit = 0.0
        begins = sorted((e for e in es if e["stage"] == "request" and e["state"] == "begin"), key=lambda e: e["mono_ns"])
        for b in begins:
            r = next(e for e in es if e["stage"] == "response" and e["state"] == "ok" and e["request_id"] == b["request_id"])
            ms = (r["mono_ns"] - b["mono_ns"]) / 1e6
            if kind_of.get(b["request_id"]) == "full_hit":
                req_hit += ms
            else:
                req_fp += ms
        gaps = 0.0
        seq = sorted((e for e in es if e["stage"] in ("request", "response")), key=lambda e: e["mono_ns"])
        for a, b in zip(seq, seq[1:]):
            if a["stage"] == "response" and b["stage"] == "request":
                gaps += (b["mono_ns"] - a["mono_ns"]) / 1e6
        out[pid] = {"load_ms": d(("input", "begin"), ("layout", "begin")), "layout_ms": d(("layout", "begin"), ("layout", "ok")),
                    "select_crop_encode_ms": (first_req - t[("layout", "ok")]) / 1e6 if first_req and ("layout", "ok") in t else None,
                    "requests_first_pass_ms": round(req_fp, 1), "requests_full_hit_ms": round(req_hit, 1), "between_requests_ms": round(gaps, 1),
                    "post_ms": (t[("terminal", "ok")] - last_resp) / 1e6 if last_resp else None,
                    "event_window_ms": d(("input", "begin"), ("terminal", "ok")), "page_ms": pages[pid]["ms"],
                    "residual_ms": round(pages[pid]["ms"] - d(("input", "begin"), ("terminal", "ok")), 1) if d(("input", "begin"), ("terminal", "ok")) is not None else None}
    # between pages: terminal(k) → input begin(k+1)
    order = [p["page_id"] for p in page_rows]
    inter = []
    for a, b in zip(order, order[1:]):
        ta = next((e["mono_ns"] for e in by_page[a] if e["stage"] == "terminal"), None)
        tb = next((e["mono_ns"] for e in by_page[b] if e["stage"] == "input" and e["state"] == "begin"), None)
        if ta and tb:
            inter.append((tb - ta) / 1e6)
    sums = {k: round(sum(v[k] for v in out.values()), 1) for k in ("load_ms", "layout_ms", "select_crop_encode_ms", "requests_first_pass_ms",
                                                                   "requests_full_hit_ms", "between_requests_ms", "post_ms", "event_window_ms", "page_ms", "residual_ms")}
    first_begin = min(e["mono_ns"] for e in ev if e["stage"] == "input")
    last_terminal = max(e["mono_ns"] for e in ev if e["stage"] == "terminal")
    m = run
    milestones = {"origin": "time.perf_counter() taken before the server process starts (capture.py: `start`); all three values are cumulative from this origin",
                  "server_ready_s": m.get("server_ready_s"), "pipeline_ready_s_cumulative": m.get("pipeline_ready_s"), "cold_first_output_s_cumulative": m.get("cold_first_output_s"),
                  "segment_server_start_to_ready_s": round(m["server_ready_s"], 3),
                  "segment_pipeline_build_s": round(m["pipeline_ready_s"] - m["server_ready_s"], 3),
                  "segment_first_page_incl_ledger_s": round(m["cold_first_output_s"] - m["pipeline_ready_s"], 3),
                  "first_page_ms_boundary": pages[order[0]]["ms"],
                  "first_page_outside_boundary_ms": round((m["cold_first_output_s"] - m["pipeline_ready_s"]) * 1000 - pages[order[0]]["ms"], 1),
                  "outside_boundary_content": "ledger.reserve + ledger.settle + bookkeeping between the pipeline-ready mark and the first-output mark (code reading; not instrumented further)",
                  "sum_of_milestones_wrong_formula_s": round(m["server_ready_s"] + m["pipeline_ready_s"] + pages[order[0]]["ms"] / 1000, 2)}
    return {"per_page": out, "sums": sums, "between_pages_ms": [round(x, 1) for x in inter], "between_pages_sum_ms": round(sum(inter), 1),
            "processing_window_first_input_to_last_terminal_ms": round((last_terminal - first_begin) / 1e6, 1),
            "page_time_sum_ms": round(sum(p["ms"] for p in pages.values()), 1),
            "non_request_ms": round(sums["page_ms"] - sums["requests_first_pass_ms"] - sums["requests_full_hit_ms"], 1),
            "non_request_decomposed_ms": round(sums["load_ms"] + sums["layout_ms"] + sums["select_crop_encode_ms"] + sums["between_requests_ms"] + sums["post_ms"] + sums["residual_ms"], 1),
            "batch_wall_clock_s": None, "batch_wall_clock_note": "not recorded by the capture driver; only the per-page sums, the perf_counter milestones and the event-clock window are on record",
            "milestones": milestones,
            "clocks": {"event_clock": "time.monotonic_ns() of the R003 recorder = GetTickCount64 on this host, resolution 15.625 ms (time.get_clock_info('monotonic'))",
                       "page_clock": "time.perf_counter_ns() in attempt(): sub-millisecond (pages.jsonl ms)",
                       "quantisation": "every event interval is a multiple of ~15.6 ms (15/16/31/32/62/63 ms); one request window carries ±15.6 ms, a stage boundary ±15.6 ms; the sums over 12 pages / 68 windows average down to a few ms; the residual row is this quantisation, not work"}}


# ---------------------------------------------------------------------------------------------
# 6. white border, three ways: O vs T, O vs W, T vs W
# ---------------------------------------------------------------------------------------------

def img_normalise(md):
    """The one pre-declared normalisation: image file-name coordinates and width % are functions of
    the box and page width; the tag itself is kept."""
    return re.sub(r'<img src="imgs/img_in_image_box_\d+_\d+_\d+_\d+\.jpg" alt="Image" width="\d+%" />', '<img alt="Image" />', md)


def _sem_key(v):
    """Semantic fingerprint of a verdict: status, all-correct flag, every error list and the inversion
    count (the raw-text counters are a separate standard and do not enter)."""
    if v is None:
        return None
    e = v["errors"]
    return (v["status"], v["all_correct"], tuple(len(e[k]) if isinstance(e[k], list) else e[k] for k in ("missing", "text", "key_field", "table", "formula", "image", "truncated", "category")),
            e["order"]["inversions"] if isinstance(e.get("order"), dict) else 0)


def white_border(pairs, judge_fn=None):
    """``pairs`` = [{category, O_md, W_md, T_md, O_verdict, W_verdict, T_verdict}] → per source and totals
    for the three comparisons. ``verdict_fingerprint_equal`` = both verdicts carry the same fingerprint
    (``_sem_key``: status, all-correct flag, error-list lengths, inversion count). That is equality of
    the judge's *verdict*, not word-level semantic equivalence of the two Markdown files; raw-byte and
    normalised-byte equality are reported separately and must not be read as semantics. both-correct =
    both all_correct."""
    rows = []
    for p in pairs:
        O, W, T = p["O_md"], p["W_md"], p["T_md"]
        row = {"category": p["category"]}
        for name, a, b, va, vb in (("O_vs_T", O, T, p["O_verdict"], p["T_verdict"]), ("O_vs_W", O, W, p["O_verdict"], p["W_verdict"]),
                                   ("T_vs_W", T, W, p["T_verdict"], p["W_verdict"])):
            row[name] = {"raw_identical": a == b, "normalised_identical": img_normalise(a) == img_normalise(b),
                         "verdict_fingerprint_equal": (_sem_key(va) == _sem_key(vb)) if va is not None and vb is not None else None,
                         "both_correct": bool(va and vb and va["all_correct"] and vb["all_correct"]),
                         "first_differing_line": next((i for i, (x, y) in enumerate(zip(a.splitlines(), b.splitlines())) if x != y), None)}
        rows.append(row)
    summary = {}
    for name in ("O_vs_T", "O_vs_W", "T_vs_W"):
        summary[name] = {k: sum(1 for r in rows if r[name][k] is True) for k in ("raw_identical", "normalised_identical", "verdict_fingerprint_equal", "both_correct")}
        summary[name]["pairs"] = len(rows)
    return {"per_source": rows, "summary": summary,
            "caveat": "verdict_fingerprint_equal compares the judge's verdict (status, all-correct flag, error-list lengths, inversion count); equal counts are NOT word-level semantic equivalence of the two files",
            "O_T_W": "O = original page Markdown; W = real left +10 % white page Markdown (same source); T = the original's record with boxes shifted by the same 100 px and the canvas widened, pixels unchanged, re-sealed and replayed (A)"}


# ---------------------------------------------------------------------------------------------
# 7. text regions: what is visible before the 0.9B call, and the post-hoc content class
# ---------------------------------------------------------------------------------------------

RISK = re.compile(r"[0-9%°−\-]|\$|m³|m²|kg|mm|kWh|mg|元|°C")


def text_slice(run_dir, cache, block_rows_by_page):
    """``cache`` from cache_ledger; ``block_rows_by_page`` = {page_id: block rows} of E0. Pre-0.9B
    features: crop shape (single line = height ≤ 40 px), ink ratio, width. Post-hoc (needs the
    recognition result): plain text vs text carrying digits / units / signs / math markup."""
    run_dir = Path(run_dir)
    import numpy as np
    from PIL import Image
    out = []
    for r in cache["requests"]:
        if r["class"] != "text":
            continue
        png = _crop_png(run_dir, r["page"], r["region"])
        arr = np.array(Image.open(io.BytesIO(png)).convert("L"))
        h, w = arr.shape
        resp = _raw_responses(run_dir, r["page"])[r["region"]]["text"]
        row = next((b for b in block_rows_by_page.get(r["page"], []) if b.get("block") == int(r["region"][1:])), None)
        out.append({"page": r["page"], "region": r["region"], "ms": r["ms"], "kind": r["kind"],
                    "block_verdict": row["verdict"] if row else "unmatched", "block_reasons": row["reasons"] if row else ["unmatched"],
                    "height_px": h, "width_px": w, "single_line": h <= 40, "ink_ratio": round(float((arr < INK).mean()), 4),
                    "chars": len(resp), "risk_content": bool(RISK.search(resp)), "digits": bool(re.search(r"\d", resp)),
                    "unit_or_symbol": bool(re.search(r"[%°−\-]|\$|m³|m²|kg|mm|kWh|mg|元|°C", resp))})
    def agg(sel):
        return {"requests": len(sel), "confirmed_correct": sum(1 for x in sel if x["block_verdict"] == "correct"),
                "wrong": sum(1 for x in sel if x["block_verdict"] == "wrong"), "ms": round(sum(x["ms"] for x in sel), 1),
                "full_hits": sum(1 for x in sel if x["kind"] == "full_hit")}
    return {"rows": out,
            "pre_0_9b": {"single_line": agg([x for x in out if x["single_line"]]), "multi_line": agg([x for x in out if not x["single_line"]])},
            "post_hoc_server": {"full_hit": agg([x for x in out if x["kind"] == "full_hit"]), "first_pass": agg([x for x in out if x["kind"] == "first_pass"])},
            "post_hoc": {"plain_text": agg([x for x in out if not x["digits"] and not x["unit_or_symbol"]]),
                         "digits_or_units": agg([x for x in out if x["digits"] or x["unit_or_symbol"]]),
                         "digits": agg([x for x in out if x["digits"]]), "unit_or_symbol": agg([x for x in out if x["unit_or_symbol"]])},
            "note": "pre-0.9B features are visible before the call (label, crop shape, ink ratio). The cache class "
                    "(full_hit / first_pass) is a server-side classification read from the llama-server log after the response; "
                    "the content class needs the recognition result. Both are post-hoc slices: neither can select a request "
                    "before it is made, and the second report wrongly listed full_hit / first_pass under 'visible before the call'"}


def _crop_png(run_dir, page_id, region):
    return _crop_objects(run_dir, page_id)[region]["png"]


# ---------------------------------------------------------------------------------------------
# 8. traceability from git: capture → measured, full SHAs, what each commit touched
# ---------------------------------------------------------------------------------------------

def raw_difference_classes(run_dir, sim_dir, pages):
    """Every matched text block whose raw bytes differ from the GT, classified by what makes the
    semantic key equal: whitespace (pre-registered norm), full-width / Unicode minus (pre-registered
    translate), inline-math markup (added after the first results), formula stand-in (not compared
    as text), or other."""
    from scripts.r004 import experiments as X
    run_dir, sim_dir = Path(run_dir), Path(sim_dir)
    rows, counts = [], Counter()
    for p in pages:
        stem = p["page"][:-4]
        cat, var = stem.split("__")
        gt = json.loads((sim_dir / "locked/dev/D1/gt" / f"{stem}.json").read_text(encoding="utf8"))
        inv = gt["inverse"] if var != "orig" else None
        blocks = X.judge_blocks(json.loads((run_dir / "trace" / f"{stem}.json").read_text(encoding="utf8"))["res"])
        for gi, bi, _ in J.align(gt["nodes"], blocks, inv)["matches"]:
            n = gt["nodes"][gi]
            if n["type"] in ("table", "figure", "header", "footer") or not n["text"]:
                continue
            out = blocks[bi].get("content", "")
            if J.raw_key(n["text"]) == J.raw_key(out):
                continue
            if n["type"] == "formula":
                cls = "formula_stand_in"
            elif "$" in out or "^{" in out:
                cls = "inline_math_markup"
            elif re.sub(r"\s+", "", n["text"]) == re.sub(r"\s+", "", out):
                cls = "whitespace"
            elif re.sub(r"\s+", "", n["text"].translate(J.FULLWIDTH)) == re.sub(r"\s+", "", out.translate(J.FULLWIDTH)):
                cls = "fullwidth_or_minus"                       # full-width → ASCII and / or the Unicode minus (both pre-registered)
            else:
                cls = "other"
            rows.append({"page": p["page_id"], "node": n["id"], "type": n["type"], "class": cls, "semantic_equal": J.norm(n["text"]) == J.norm(out)})
            counts[cls] += 1
    return {"rows": rows, "counts": dict(sorted(counts.items())), "total": len(rows)}


def selfmade_variants(sources, rule):
    """S · self-made blocks of D2/D3/D4 on all five variants: the block boxes are projected through
    each variant's forward map, P0/P1 are applied to the projected geometry, the real assembly runs
    on the variant canvas and the judge projects back. CPU only; closes the variant-coverage gap of
    the first round (which exercised the original page only)."""
    import numpy as np
    from scripts.r004 import experiments as X, sim, rules
    out = {}
    verdicts = {"E0": [], "E3": []}
    for cat in sim.CATEGORIES:
        for src in sources:
            sim.guard("dev", src, None)
            doc, ordered, relations = sim.build("dev", cat, src)
            img, boxes, cells, cell = sim.render(doc)
            gt = {"schema": sim.SCHEMA, "split": "dev", "category": cat, "source": src, "family": doc.family,
                  "canvas": {"width": img.size[0], "height": img.size[1]}, "font": sim.font_record("".join(n["text"] for n in doc.nodes)),
                  **sim.reference(doc, ordered, relations, boxes, cells, cell)}
            specs = sim.variant_specs(*img.size)
            for v in sim.VARIANTS:
                spec = specs[v]
                M = spec["M"]
                W, H = spec["size"]
                if v == "scale_75pct":                              # nominal 0.75; the recorded size is rounded
                    M = [[W / img.size[0], 0, 0], [0, H / img.size[1], 0], [0, 0, 1]]
                inv = sim.inverse(M)
                for mode in ("gt", "ysorted"):
                    blocks = X.blocks_from_gt(gt, mode)
                    vb = [b if v == "orig" else {**b, "bbox": sim.project(b["bbox"], M)} for b in blocks]
                    ordered_blocks = rules.apply(rule, vb, page_width=W)
                    md, res = X.assemble(ordered_blocks, W, H, X.model_settings())
                    verdict = J.evaluate(gt, {"blocks": X.judge_blocks(res), "markdown": md}, inv)
                    verdicts["E3"].append(verdict)
                    md0, res0 = X.assemble(vb, W, H, X.model_settings())
                    verdicts["E0"].append(J.evaluate(gt, {"blocks": X.judge_blocks(res0), "markdown": md0}, inv))
                    out.setdefault(v, {"pages": 0, "E0_ok": 0, "E3_ok": 0, "E0_inv": 0, "E3_inv": 0, "E0_pages_with_missing": 0, "E3_pages_with_missing": 0})
                    out[v]["pages"] += 1
                    out[v]["E0_ok"] += verdicts["E0"][-1]["all_correct"]
                    out[v]["E3_ok"] += verdict["all_correct"]
                    out[v]["E0_inv"] += verdicts["E0"][-1]["errors"]["order"]["inversions"]
                    out[v]["E3_inv"] += verdict["errors"]["order"]["inversions"]
                    out[v]["E0_pages_with_missing"] += bool(verdicts["E0"][-1]["errors"]["missing"])
                    out[v]["E3_pages_with_missing"] += bool(verdict["errors"]["missing"])
    buckets = J.paired(verdicts["E0"], verdicts["E3"])
    return {"per_variant": out, "buckets_E0_to_E3": buckets, "sources": list(sources), "rule": rule,
            "note": "boxes projected through each variant's forward map (scale / rotation give a cover box), same content, real assembly on the variant canvas; judge projects back with the variant inverse; "
                    "a rotated cover box is larger than the original, so on the rotated variant some short blocks fall below IoU 0.5 and the page counts a missing node under E0 and E3 alike (a geometry limit of the self-made experiment, not a rule effect; real traces carry quads)"}


def traceability(base_capture, head, capture_paths):
    """Commits after ``base_capture`` up to ``head`` with full SHA, subject and the top-level paths
    each touched; ``capture_paths`` are the paths whose emptiness proves the capture path untouched."""
    import subprocess
    log = subprocess.check_output(["git", "log", "--reverse", "--format=%H%x1f%s", f"{base_capture}..{head}"], encoding="utf8").strip()
    rows = []
    for line in log.splitlines():
        sha, subject = line.split("\x1f")
        files = subprocess.check_output(["git", "show", "--name-only", "--format=", sha], encoding="utf8").strip().splitlines()
        rows.append({"sha": sha, "subject": subject, "files": sorted(set(files))})
    diff = subprocess.check_output(["git", "diff", "--stat", base_capture, head, "--", *capture_paths], encoding="utf8").strip()
    return {"capture_commit": base_capture, "head": head, "commits_after_capture": rows, "count": len(rows),
            "capture_paths": capture_paths, "capture_paths_diff_stat": diff or "(empty)",
            "capture_path_untouched": not diff}
