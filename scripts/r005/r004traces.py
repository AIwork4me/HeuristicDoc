"""R005 · the frozen algorithm on the four authorised R004 table regions (read-only; exposed material).

The R004 sealed capture ``runs/r004/b1-check`` holds two table regions per variant of the D1 check
pages: the borderless right-aligned numeric table (read as 5 × 5 instead of 5 × 4) and the bordered
table with a merged header (read correctly). This module extracts each table crop and its raw OTSL
response through the R004 read-only helpers, runs the chosen algorithm, and compares with the GT of
that trace (the simulator's own ground truth for the D1 check pages, which R004 used as GT). The
numeric case was studied while the algorithms were designed: the result is marked EXPOSED and is not
an independent check (group B of TASK §3.4).
"""
from __future__ import annotations

import io
import json
from pathlib import Path

from PIL import Image

from scripts.r004 import revise as R4
from scripts.r005 import faults, judge as J, otsl, pixels, repair

PAGES = [("p002", "numeric_right_aligned", "orig"), ("p003", "numeric_right_aligned", "pad_left_10pct"),
         ("p006", "table_bordered_merged_header", "orig"), ("p007", "table_bordered_merged_header", "pad_left_10pct")]


def gt_grid(run_dir, sim_dir, category, variant):
    """Dense GT grid of the table on a D1 page, from the simulator's ground-truth file."""
    gt = json.loads((Path(sim_dir) / "locked" / "dev" / "D1" / "gt" / f"{category}__orig.json").read_text(encoding="utf8"))   # one annotation per source page
    t = gt["table"]
    n_rows, n_cols = t["grid_rows"], t["grid_cols"]
    M = [[None] * n_cols for _ in range(n_rows)]
    for c in t["cells"]:
        cell = {"text": c["text"]}
        for dc in range(c.get("span", 1)):
            M[c["row"]][c["col"] + dc] = cell
    header_rows = t["header_rows"]
    # header paths: for merged headers (2 levels) the path is [group, leaf]
    paths = []
    for col in range(n_cols):
        path = []
        for h in range(header_rows):
            cell = M[h][col]
            if cell is not None and (h == 0 or M[h - 1][col] is not cell):
                path.append(cell["text"])
        paths.append(path)
    return M, header_rows, paths


def table_regions(run_dir, page_id):
    crops = R4._crop_objects(run_dir, page_id)
    raw = R4._raw_responses(run_dir, page_id)
    out = []
    for key, c in crops.items():
        if c.get("label") != "table" or key not in raw:
            continue
        out.append({"region": key, "png": c["png"], "otsl": raw[key]["text"], "box": c["box"], "crop_shape": c["crop_shape"],
                    "raw_sha": raw[key]["sha"]})
    return out


def run(run_dir, algorithm, out, sim_dir=None, log=print):
    sim_dir = sim_dir or (Path(run_dir).parent / "sim")
    rows = []
    for page_id, category, variant in PAGES:
        M_gt, H, paths = gt_grid(run_dir, sim_dir, category, variant)
        for reg in table_regions(run_dir, page_id):
            img = Image.open(io.BytesIO(reg["png"]))
            p = otsl.from_otsl(reg["otsl"])
            M_in = J.dense_from_cells([c for row in p["grid"] for c in row], p["n_rows"], p["n_cols"])
            ctx = pixels.analyse(img, target_rows=len(M_in))
            N, dec = repair.ALGORITHMS[algorithm](M_in, ctx)
            rec = J.judge_one(M_in, N, M_gt, H, paths, decision=dec)
            rows.append({"page": page_id, "region": reg["region"], "category": category, "variant": variant, "crop_shape": reg["crop_shape"],
                         "raw_response_sha256": reg["raw_sha"], "input_shape": list(J.shape(M_in)), "gt_shape": list(J.shape(M_gt)),
                         "pred_shape": list(J.shape(N)), "input_otsl": reg["otsl"], "pred_otsl": otsl.to_otsl(faults.anchors(N)),
                         "gt_grid": [[(x or {}).get("text", "") for x in row] for row in M_gt],
                         "pred_grid": [[(x or {}).get("text", "") for x in row] for row in N],
                         "input_grid": [[(x or {}).get("text", "") for x in row] for row in M_in],
                         "input_exact": rec["input_exact"], "structure_exact": rec["structure_exact"], "bucket": rec["bucket"],
                         "binding": rec["binding"], "cell_pos": rec["cell_pos"], "text_fidelity": rec["fidelity"]["fidelity"],
                         "changed": dec.get("changed", False), "abstain": dec.get("abstain"), "actions": dec.get("actions", []),
                         "bands": len(ctx["bands"]), "clusters": [len(c) for c in ctx["clusters"]], "deskew_deg": ctx.get("deskew_deg"),
                         "exposure": "EXPOSED: this borderless case was studied while the algorithms were designed; not an independent check"})
    res = {"schema": "hd.r005.r004traces.v1", "algorithm": algorithm, "run_dir": str(run_dir), "group": "B (real model error, exposed)",
           "rows": rows, "summary": {"regions": len(rows), "input_exact": sum(1 for r in rows if r["input_exact"]),
                                     "structure_exact": sum(1 for r in rows if r["structure_exact"]),
                                     "buckets": {b: sum(1 for r in rows if r["bucket"] == b) for b in J.BUCKETS}}}
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf8")
    log(json.dumps({"algorithm": algorithm, **res["summary"]}, ensure_ascii=False))
    return res
