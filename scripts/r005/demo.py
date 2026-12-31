"""R005 · synthetic, reproducible demo: original table → recognised (faulted) structure → repaired.

Three panels per case drawn with PIL: the crop as the recogniser saw it, the recognised grid
re-drawn as a table (text placed where the recogniser put it), and the grid after the chosen
algorithm. Two repairs and one abstention are produced from fixed seeds; everything is synthetic
and public (no real document, no model output)."""
from __future__ import annotations

import json
import random
from pathlib import Path

from PIL import Image, ImageDraw

from scripts.r005 import faults, judge as J, otsl, pixels, repair, tsim
from scripts.r004.sim import FontSpec


def _draw_grid(M, title, w=760, fs=18):
    """Draw a dense grid as a plain table picture (cells with light rules) under a title."""
    R, C = J.shape(M)
    row_h, pad, top = int(fs * 2.0), 14, 44
    f = FontSpec(fs)
    tmp = Image.new("RGB", (10, 10)); d = ImageDraw.Draw(tmp)
    col_w = []
    for c in range(C):
        wmax = f.width(d, title) * 0
        for r in range(R):
            cell = M[r][c] if c < len(M[r]) else None
            txt = (cell or {}).get("text", "")
            if txt and (r == 0 or M[r - 1][c] is not cell):
                wmax = max(wmax, f.width(d, txt))
        col_w.append(max(wmax + 2 * pad, 60))
    img = Image.new("RGB", (max(w, sum(col_w) + 20), top + row_h * R + 16), "white")
    d = ImageDraw.Draw(img)
    FontSpec(fs, bold=True).draw(d, (10, 10), title, (20, 20, 20))
    xs = [10]
    for cw in col_w[:-1]:
        xs.append(xs[-1] + cw)
    for r in range(R):
        for c in range(C):
            x0, x1 = xs[c], xs[c] + col_w[c]
            y0, y1 = top + r * row_h, top + (r + 1) * row_h
            d.rectangle([x0, y0, x1, y1], outline=(170, 170, 170), width=1)
            cell = M[r][c] if c < len(M[r]) else None
            if cell is not None and (r == 0 or M[r - 1][c] is not cell) and (c == 0 or M[r][c - 1] is not cell):
                txt = cell.get("text", "")
                span_w = sum(col_w[c:c + _span(M, r, c)])
                d.rectangle([x0, y0, x0 + span_w - 1, y1], outline=(120, 120, 120), width=1)
                if txt:
                    f.draw(d, (x0 + pad, y0 + (row_h - fs) // 2), txt, "black")
    return img


def _span(M, r, c):
    cell = M[r][c]
    n = 1
    while c + n < len(M[r]) and M[r][c + n] is cell:
        n += 1
    return n


def _strip(panels, out, captions):
    W = sum(p.size[0] for p in panels) + 20 * (len(panels) + 1)
    H = max(p.size[1] for p in panels) + 90
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    f = FontSpec(20, bold=True)
    x = 20
    for p, cap in zip(panels, captions):
        img.paste(p, (x, 70))
        f.draw(d, (x, 20), cap, (10, 10, 10))
        x += p.size[0] + 20
    img.save(out)
    return out


def _case(spec, seed, fault, alg, out_prefix, captions, gt_note):
    rng = random.Random(seed)
    img, gt = tsim.render(spec, rng)
    M_gt = faults.to_dense(gt["grid"])
    M_in, rec = faults.inject(M_gt, rng, forced=[fault] if fault else [])
    ctx = pixels.analyse(img, target_rows=len(M_in))
    N, dec = repair.ALGORITHMS[alg](M_in, ctx)
    path = _strip([img, _draw_grid(M_in, f"recognised: {J.shape(M_in)[0]} × {J.shape(M_in)[1]}" + (f"  (injected {rec[0]['type']})" if rec else "  (no fault)")),
                   _draw_grid(N, f"after {alg}: {J.shape(N)[0]} × {J.shape(N)[1]}" + ("  — changed" if dec.get("changed") else "  — unchanged"))],
                  out_prefix, captions)
    return {"path": str(path), "fault": rec[0]["type"] if rec else None, "gt_shape": list(J.shape(M_gt)), "input_shape": list(J.shape(M_in)),
            "pred_shape": list(J.shape(N)), "structure_exact": J.structure_exact(N, M_gt), "input_exact": J.structure_exact(M_in, M_gt),
            "changed": dec.get("changed", False), "abstain": dec.get("abstain"), "actions": dec.get("actions", []), "note": gt_note,
            "input_grid": [[(x or {}).get("text", "") for x in row] for row in M_in], "pred_grid": [[(x or {}).get("text", "") for x in row] for row in N],
            "gt_grid": [[(x or {}).get("text", "") for x in row] for row in M_gt]}


def build(out, algorithm="P2"):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    caps = ["① table crop (synthetic)", "② recognised structure", f"③ after {algorithm}"]
    cases = []
    # 1 · the R004 situation, generalised: borderless, right-aligned numbers, a phantom empty column under its own header
    cols = [tsim.Column("name", "材料"), tsim.Column("dec", "单价", width=1.7), tsim.Column("int", "库存", width=1.7), tsim.Column("unit", "单位")]
    cases.append(_case(tsim.Spec("borderless_right_numeric", cols, 4, border="header_line"), 42,
                       ("phantom_col", {"k": 2, "header": "stretch_last", "n_header": 1}), algorithm, out / "case1_phantom_column.png", caps,
                       "phantom empty column at 2 compensated by stretching the last header; the pixels show 4 ink clusters per row"))
    # 2 · a legitimate all-empty column must survive
    cols2 = cols + [tsim.Column("note", "备注", empty_prob=1.0)]
    cases.append(_case(tsim.Spec("borderless_right_numeric", cols2, 4, border="header_line"), 7, None, algorithm,
                       out / "case2_legitimate_empty_column.png", caps, "legitimate empty column (备注) with no compensation: kept"))
    # 3 · a fault that cannot be repaired without altering text: two columns read as one → abstain / unchanged
    cols3 = [tsim.Column("name", "项目"), tsim.Column("amount", "金额"), tsim.Column("unit", "单位"), tsim.Column("date", "日期")]
    cases.append(_case(tsim.Spec("borderless_right_numeric", cols3, 3, border="header_line"), 11,
                       ("merge_cols", {"c": 1, "n_header": 1}), algorithm, out / "case3_abstain_merged_columns.png", caps,
                       "merged columns: the text units themselves changed; no text-preserving repair exists → unchanged (abstain)"))
    (out / "cases.json").write_text(json.dumps({"algorithm": algorithm, "cases": cases}, ensure_ascii=False, indent=1), encoding="utf8")
    return cases
