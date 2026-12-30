"""R004 · E0–E4 experiments on three separately reported input groups.

  S · self-made blocks   — blocks built from a simulator GT page (box, label, text) in a *simulated*
                           detector order. No pipeline, no model, no trace. Clearly labelled
                           synthetic; used to develop P1 on dev sources D2/D3 and to challenge it on D4.
  R · sealed real traces — B1 captures of the six check pairs (original + left +10 % white per
                           category), replayed offline through the real PaddleX assembly code.
  H · historical public traces — R003 public example pages (authorised, read-only); no GT, so
                           only differences are reported, never accuracy.

Paths (task/R004/TASK.md §4):
  E0  original trace, original policy (P0): must rebuild the live output byte for byte.
  E1  judge only: reorder the *uniquely matched* blocks to the GT reading order (unmatched stay in
      place), re-run the real assembly from the parsed-blocks boundary. Upper bound of an order fix.
  E2  judge only: replace the text of *uniquely matched* blocks with the GT text, re-run from the
      raw-response boundary. Upper bound of a text fix. Never added to E1.
  E3  P1 (or P2): apply the deployable rule with geometry only, inside a guarded subprocess whose
      only read root is the pruned trace (GT is physically unreachable), then assemble.
  E4  upstream diagnosis: missing / extra boxes, wrong merge, category change, truncation,
      many-to-many, unresolved — counted against the GT, whole-page denominator preserved.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

from scripts.r004 import judge as J
from scripts.r004 import rules

ROOT = Path(__file__).resolve().parents[2]
TEMPLATE = ROOT / "config" / "r004" / "assembly_template.json"


# ---------------------------------------------------------------------------------------------
# real assembly (PaddleX code, unchanged) from a block list
# ---------------------------------------------------------------------------------------------

def real_modules():
    from paddlex.inference.pipelines.paddleocr_vl import pipeline as P, result as R
    return P, R


def assemble(blocks, page_w, page_h, model_settings):
    """Run the real PaddleOCRVLResult on a block list → (markdown, json res). Blocks are dicts with
    label, bbox, content, optional quad / polygon_points / group_id / image_path."""
    _, R = real_modules()
    parsed = []
    for b in blocks:
        blk = R.PaddleOCRVLBlock(label=b["label"], bbox=list(b["bbox"]), content=b.get("content") or "",
                                 group_id=b.get("group_id"), polygon_points=b.get("polygon_points"), quad=b.get("quad"))
        if b.get("image_path"):
            blk.image = {"path": b["image_path"], "img": None}
        parsed.append(blk)
    res = {"input_path": None, "page_index": None, "page_count": None, "width": page_w, "height": page_h,
           "doc_preprocessor_res": {}, "layout_det_res": {"boxes": [], "warp_params": None}, "table_res_list": [],
           "parsing_res_list": parsed, "spotting_res": {}, "imgs_in_doc": [], "model_settings": model_settings}
    result = R.PaddleOCRVLResult(res)
    return result.markdown["markdown_texts"], result.json["res"]


def judge_blocks(json_res):
    out = []
    for b in json_res["parsing_res_list"]:
        bb = b["block_bbox"]
        bb = json.loads(bb) if isinstance(bb, str) else bb
        q = b.get("block_quad")
        q = json.loads(q) if isinstance(q, str) else q
        o = b.get("block_order")
        rec = {"label": b["block_label"], "bbox": list(bb), "content": b["block_content"], "order": int(o) if o not in (None, "None") else None}
        if q:
            rec["quad"] = q
        out.append(rec)
    return out


def model_settings():
    return json.loads(TEMPLATE.read_text(encoding="utf8"))["model_settings"]


# ---------------------------------------------------------------------------------------------
# S · self-made blocks
# ---------------------------------------------------------------------------------------------

def blocks_from_gt(gt, order_mode="gt"):
    """One block per GT node (exact box, label, text; LaTeX for formulas) in a simulated detector
    order. 'gt' = the detector emits reading order; 'ysorted' = the detector emits top-to-bottom by
    centre y with ties by x — the order a geometry-blind detector would produce on a multi-column
    page. Image blocks carry the pipeline's image_path naming so the real assembly emits <img>."""
    latex_of = {f["node"]: f["latex"] for f in gt.get("formulas", [])}
    rank = {nid: i for i, nid in enumerate(gt["reading_order"])}
    blocks = []
    for n in gt["nodes"]:
        content = latex_of.get(n["id"], n["text"])
        if n["type"] == "table":                       # the pipeline carries a table as HTML in the block content
            content = gt["node_md"][n["id"]]
        b = {"id": n["id"], "label": n["label"], "bbox": list(n["bbox"]), "content": content,
             "group_id": None, "order": rank.get(n["id"])}
        if n["type"] == "figure":
            x1, y1, x2, y2 = [int(round(v)) for v in n["bbox"]]
            b["image_path"] = f"imgs/img_in_image_box_{x1}_{y1}_{x2}_{y2}.jpg"
        blocks.append(b)
    if order_mode == "ysorted":
        cx = lambda b: (b["bbox"][0] + b["bbox"][2]) / 2
        cy = lambda b: (b["bbox"][1] + b["bbox"][3]) / 2
        blocks.sort(key=lambda b: (round(cy(b) / 6), cx(b)))     # 6-px rows tolerate baseline jitter
    return blocks


def run_selfmade(gt, rule, order_mode="gt"):
    """Assemble self-made blocks through the real PaddleX code under a rule; judge against GT."""
    blocks = blocks_from_gt(gt, order_mode)
    ordered_blocks = rules.apply(rule, blocks, page_width=gt["canvas"]["width"])
    md, res = assemble(ordered_blocks, gt["canvas"]["width"], gt["canvas"]["height"], model_settings())
    return J.evaluate(gt, {"blocks": judge_blocks(res), "markdown": md}), md, res


def e1_selfmade(gt, order_mode="gt"):
    """Judge-only order oracle on self-made blocks: put the blocks in GT reading order."""
    blocks = blocks_from_gt(gt, order_mode)
    rank = {nid: i for i, nid in enumerate(gt["reading_order"])}
    pos = [i for i, b in enumerate(blocks) if b["id"] in rank]
    ordered = sorted([b for b in blocks if b["id"] in rank], key=lambda b: rank[b["id"]])
    for p, b in zip(pos, ordered):
        blocks[p] = b
    md, res = assemble(blocks, gt["canvas"]["width"], gt["canvas"]["height"], model_settings())
    return J.evaluate(gt, {"blocks": judge_blocks(res), "markdown": md})


# ---------------------------------------------------------------------------------------------
# R · sealed real traces (via the R003 replay machinery; no model, no network)
# ---------------------------------------------------------------------------------------------

def load_bundle(pruned_dir, page_id, trial):
    """Read one page's pruned bundle for both modes (A and B inputs) from a prepared replay input."""
    trace = json.loads((pruned_dir / "trace.json").read_text(encoding="utf8"))
    b = next(p for p in trace["pages"] if p["page_id"] == page_id and p["trial"] == trial)
    objs = pruned_dir / "objects"
    load = lambda sha: json.loads((objs / sha).read_text(encoding="utf8")) if sha else None
    return {"bundle": b, "load": load, "objs": objs}


def parsed_blocks_of(bundle):
    d = bundle["load"](bundle["bundle"]["parsed_blocks_sha"])
    parsed = d["parsing_res_list"]
    return parsed[0] if parsed and isinstance(parsed[0], list) else parsed


def to_blocks(parsed):
    out = []
    for b in parsed:
        out.append({"label": b["label"], "bbox": list(b["bbox"]), "content": b["content"], "group_id": b.get("group_id"),
                    "quad": b.get("quad"), "polygon_points": b.get("polygon_points"), "image_path": b.get("image_path")})
    return out


def assemble_a(bundle, blocks):
    """Real assembly from the parsed-blocks boundary (A), with the block list given explicitly."""
    from scripts.r003.replay import _emit
    header = bundle["load"](bundle["bundle"]["header_sha"])
    layout = bundle["load"](bundle["bundle"]["layout_result_sha"])["result"]
    imgs = bundle["load"](bundle["bundle"]["imgs_sha"])["imgs_in_doc"]
    _, R = real_modules()
    parsed = []
    for b in blocks:
        blk = R.PaddleOCRVLBlock(label=b["label"], bbox=list(b["bbox"]), content=b.get("content") or "",
                                 group_id=b.get("group_id"), polygon_points=b.get("polygon_points"), quad=b.get("quad"))
        if b.get("image_path"):
            blk.image = {"path": b["image_path"], "img": None}
        parsed.append(blk)
    res = dict(header["header"], doc_preprocessor_res={}, layout_det_res=layout, table_res_list=[],
               parsing_res_list=parsed, spotting_res={},
               imgs_in_doc=[{"path": d["path"], "img": None} for d in imgs], model_settings=header["model_settings"])
    result = R.PaddleOCRVLResult(res)
    return result.markdown["markdown_texts"], result.json["res"]


def assemble_b(bundle, responses_override=None):
    """Real assembly from the raw-response boundary (B). ``responses_override`` = {region: text}."""
    import numpy as np
    from scripts.r003.replay import _emit
    P, R = real_modules()
    b = bundle["bundle"]
    header = bundle["load"](b["header_sha"])
    settings = bundle["load"](b["settings_sha"])
    transform = bundle["load"](b["transform_sha"])
    layout = bundle["load"](b["layout_result_sha"])["result"]
    blocks = [{"img": np.zeros(m["crop_shape"], dtype=np.uint8) if m.get("crop_shape") else None, "box": m["box"],
               "label": m["label"], "group_id": m.get("group_id"), "quad": m.get("quad"), "polygon_points": m.get("polygon_points")}
              for m in transform["post_merge_blocks"]]
    batch, id2pixel = {}, {}
    for e in settings["entries"]:
        key = tuple(e["pixel_key"])
        info = batch.setdefault(key, {"images": [], "queries": [], "figure_token_maps": [], "vlm_block_ids": [], "curr_vlm_block_idx": 0, "vlm_results": []})
        info["queries"].append(e["prompt"])
        info["figure_token_maps"].append(e.get("figure_token_map") or {})
        info["vlm_block_ids"].append((0, e["j"]))
        id2pixel[(0, e["j"])] = key
        region = f"r{e['j']}"
        if responses_override is not None and region in responses_override:
            text = responses_override[region]
        else:
            sha = b["responses"].get(region)
            text = "" if sha is None else (bundle["objs"] / sha).read_bytes().decode("utf8")
        info["vlm_results"].append({"result": text})
        info["images"].append(None)
    cfg = settings["layout_prep_cfg"]
    vis = ["image", "header_image", "footer_image", "seal"] + ([] if cfg["use_chart_recognition"] else ["chart"])
    parsing, _, _ = P._PaddleOCRVLPipeline._paddleocr_vl_assemble_parsing_results(
        None, [blocks], batch, id2pixel, set(settings.get("drop_figures", [])), vis)
    res = dict(header["header"], doc_preprocessor_res={}, layout_det_res=layout, table_res_list=[], parsing_res_list=parsing[0],
               spotting_res={}, imgs_in_doc=[], model_settings=header["model_settings"])
    result = R.PaddleOCRVLResult(res)
    return result.markdown["markdown_texts"], result.json["res"], transform


def matched_pairs(gt, blocks, inverse):
    """Unique GT-node ↔ block pairs under the frozen alignment: [(gt_index, block_index)]."""
    al = J.align(gt["nodes"], blocks, inverse)
    return al["matches"], al


def e1_real(bundle, gt, inverse):
    """Judge-only: reorder uniquely matched blocks into GT reading order; unmatched keep their slots."""
    blocks = to_blocks(parsed_blocks_of(bundle))
    matches, al = matched_pairs(gt, blocks, inverse)
    rank = {nid: i for i, nid in enumerate(gt["reading_order"])}
    # only blocks whose GT node is in the reading order are re-placed (in GT order, into the very
    # positions they already occupy); unordered blocks (table, image, …) and unmatched blocks keep
    # their indices — E1 changes nothing but the order of the ordered, uniquely matched blocks.
    ordered_pairs = [(gi, bi) for gi, bi, _ in matches if gt["nodes"][gi]["id"] in rank]
    matched_positions = sorted(bi for _, bi in ordered_pairs)
    ordered_matched = [bi for _, bi in sorted(ordered_pairs, key=lambda t: rank[gt["nodes"][t[0]]["id"]])]
    new = list(blocks)
    for pos, bi in zip(matched_positions, ordered_matched):
        new[pos] = blocks[bi]
    md, res = assemble_a(bundle, new)
    v = J.evaluate(gt, {"blocks": judge_blocks(res), "markdown": md}, inverse)
    v["out_blocks"] = judge_blocks(res)                      # for block-level verdicts downstream
    v["e1_moved"] = sum(1 for a, b in zip(blocks, new) if a is not b)
    v["e1_pairs"] = len(matches)
    return v, md


def e2_real(bundle_a, bundle_b, gt, inverse):
    """Judge-only: replace the text of uniquely matched blocks with the GT text at the raw-response
    boundary. Matching uses the A bundle (parsed blocks are visible there); the replacement is applied
    through the B bundle, where parsed blocks are invisible by design."""
    blocks = to_blocks(parsed_blocks_of(bundle_a))
    matches, al = matched_pairs(gt, blocks, inverse)
    override = {}
    latex_of = {f["node"]: f["latex"] for f in gt.get("formulas", [])}
    # post-merge region r{j} ↔ parsed block j (same index in the recorded order)
    for gi, bi, _ in matches:
        n = gt["nodes"][gi]
        if n["type"] in ("table", "figure", "header", "footer"):
            continue
        override[f"r{bi}"] = latex_of.get(n["id"], n["text"])
    md, res, transform = assemble_b(bundle_b, responses_override=override)
    v = J.evaluate(gt, {"blocks": judge_blocks(res), "markdown": md}, inverse)
    v["out_blocks"] = judge_blocks(res)
    v["e2_replaced"] = len(override)
    return v, md


def e3_real(bundle, rule, page_width):
    """Deployable rule: P1 reorders the parsed blocks with geometry only, then real assembly.
    Runs in-process here; the guarded-subprocess variant (``e3_guarded``) proves GT is unreachable."""
    blocks = to_blocks(parsed_blocks_of(bundle))
    ordered = rules.apply(rule, blocks, page_width)
    md, res = assemble_a(bundle, ordered)
    out = {"blocks": judge_blocks(res), "markdown": md}
    out["moved"] = sum(1 for a, b in zip(blocks, ordered) if a is not b)
    return out


def e4_real(bundle, gt, inverse):
    """Upstream diagnosis against GT: what the post-processing could never fix."""
    blocks = to_blocks(parsed_blocks_of(bundle))
    al = J.align(gt["nodes"], blocks, inverse)
    nodes = gt["nodes"]
    missing = [nodes[i]["id"] for i in al["unmatched_gt"]]
    extra = len(al["unmatched_blocks"])
    category = len(al["category_changed"])
    # wrong merge: one block whose box covers ≥ 2 GT nodes with IoU ≥ 0.5 each
    merged = 0
    for bi in al["unmatched_blocks"]:
        bb = J.inverse_project(blocks[bi], inverse)
        hits = sum(1 for n in nodes if n.get("bbox") and J.iou(n["bbox"], bb) >= 0.5)
        if hits >= 2:
            merged += 1
    return {"missing": missing, "missing_count": len(missing), "extra": extra, "category_changed": category,
            "wrong_merge": merged, "many_to_many": al["many_to_many"], "matched": len(al["matches"]),
            "gt_nodes": len(nodes), "blocks": len(blocks)}


# ---------------------------------------------------------------------------------------------
# guarded E3 subprocess: GT is physically unreachable
# ---------------------------------------------------------------------------------------------

E3_CHILD = r'''
import json, sys
sys.path.insert(0, sys.argv[5])
from scripts.r003 import guard
pruned, out, page_id, trial, rule = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4]), sys.argv[6]
g = guard.activate([pruned], [out])              # read only the pruned trace; write only the out dir
from scripts.r004 import experiments as X, rules
b = X.load_bundle(__import__("pathlib").Path(pruned), page_id, trial)
blocks = X.to_blocks(X.parsed_blocks_of(b))
page_w = X.load_page_width(b)
ordered = rules.apply(rule, blocks, page_w)
md, res = X.assemble_a(b, ordered)
__import__("pathlib").Path(out, "e3.json").write_text(json.dumps({"blocks": X.judge_blocks(res), "markdown": md, "moved": sum(1 for a, c in zip(blocks, ordered) if a is not c), "guard": dict(g.counts), "blocked": g.blocked_names}, ensure_ascii=False), encoding="utf8")
'''


def load_page_width(bundle):
    header = bundle["load"](bundle["bundle"]["header_sha"])
    return header["header"]["width"]


def e3_guarded(pruned_dir, out_dir, page_id, trial, rule):
    """Run E3 in a fresh interpreter whose only read root is the pruned trace directory."""
    pruned_dir, out_dir = Path(pruned_dir).resolve(), Path(out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    script = out_dir / "_e3_child.py"
    script.write_text(E3_CHILD, encoding="utf8")
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")
    proc = subprocess.run([sys.executable, "-B", "-X", "utf8", str(script), str(pruned_dir), str(out_dir), page_id, str(trial), str(ROOT), rule],
                          env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=ROOT)
    if proc.returncode != 0:
        raise RuntimeError(f"E3 child failed rc={proc.returncode}: {proc.stderr[-1200:]}")
    return json.loads((out_dir / "e3.json").read_text(encoding="utf8"))


def sha256_bytes(b):
    return hashlib.sha256(b).hexdigest()


def derived_record(parent_sha, where, before_sha, after_sha, ok, note=""):
    """Provenance of every derived copy: parent digest, change site, before/after digests, own check."""
    return {"parent_sha256": parent_sha, "changed_at": where, "before_sha256": before_sha, "after_sha256": after_sha,
            "verified": ok, "note": note}


# ---------------------------------------------------------------------------------------------
# replay entry with integrity first: a damaged trace is refused BEFORE any parsing
# ---------------------------------------------------------------------------------------------

class DamagedTrace(RuntimeError):
    def __init__(self, problems):
        super().__init__(f"damaged trace refused before parsing: {problems[:3]}")
        self.problems = problems


PREPARE_CALLS = {"count": 0}      # test hook: proves the parser was never reached on a refused trace


def replay_entry(run_dir, out_dir, mode, source=None):
    """R004 A/B replay entry: run the independent verifier (V) first and refuse a damaged trace
    before ``r003.replay.prepare`` reads a single event. The R003 ``replay`` command itself does
    not verify first (it trusts the caller); this entry closes that gap for R004."""
    from scripts.r003 import replay as R3, verify as V
    from scripts.r003.trace import load_schema
    report = V.verify(run_dir, load_schema())
    if not report["ok"]:
        raise DamagedTrace(report["problems"])
    PREPARE_CALLS["count"] += 1
    return R3.prepare(run_dir, out_dir, mode, source)


def replay_guards(run_dir, out_dir, mode):
    """Normal A/B replay on a verified trace: two fresh processes through the R003 spawner."""
    from scripts.r003 import replay as R3
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=False)
    prepared = replay_entry(run_dir, out_dir, mode)
    summary, rc, err = R3.spawn(out_dir / "input", out_dir / "process-1", mode)
    return {"prepared": prepared, "rows": summary["rows"], "guard": summary["guard"],
            "model_calls": summary["model_calls"], "network_calls": summary["network_calls"], "rc": rc}
