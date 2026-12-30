"""R004 · the one-shot check on sealed real traces: E0–E4, shift vs real padding, cost.

Runs offline (no model, no network) on a sealed R004 capture. Every page of the capture is bound
to its simulator GT by the ledger slot (category + variant), never by reading the image. The
candidate rule runs inside a guarded subprocess whose only read root is the pruned trace.

Three tables, never mixed:
  S · self-made blocks (see experiments.run_selfmade; written by ``selfmade``)
  R · the 12 sealed real traces (this module)
  H · historical public pages (``historical``): no GT, differences only
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from scripts.r004 import cost
from scripts.r004 import experiments as X
from scripts.r004 import judge as J


def _img_normalise(md):
    """Pre-declared, geometry-derived normalisation of image tags only: keep the tag, drop the
    absolute coordinates embedded in the file name and the width percentage (both are functions
    of the box and the page width). Never deletes an image tag."""
    return re.sub(r'<img src="imgs/img_in_image_box_\d+_\d+_\d+_\d+\.jpg" alt="Image" width="\d+%" />',
                  '<img alt="Image" />', md)


def page_gt(sim_dir, category, variant):
    p = Path(sim_dir) / "locked" / "dev" / "D1" / "gt" / f"{category}__{variant}.json"
    return json.loads(p.read_text(encoding="utf8"))


def check(run_dir, sim_dir, out_dir, rule="P1", candidate_commit=None):
    run_dir, sim_dir, out_dir = Path(run_dir), Path(sim_dir), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    run = json.loads((run_dir / "run.json").read_text(encoding="utf8"))
    slots = {s["slot_key"]: s for s in json.loads((Path(__file__).resolve().parents[2] / "config" / "r004" / "slots.json").read_text(encoding="utf8"))["slots"]}
    # ---- E0: V, then A and B in two fresh guarded processes each, then byte comparison with the live output
    e0 = {"verify_ok": None, "assembly": None, "response": None, "live_identical": 0, "pages": 0}
    from scripts.r003 import verify as V
    from scripts.r003.trace import load_schema
    rep = V.verify(run_dir, load_schema())
    e0["verify_ok"] = rep["ok"]
    if not rep["ok"]:
        raise SystemExit("V refused the capture: " + "; ".join(rep["problems"][:3]))
    a = X.replay_guards(run_dir, out_dir / "replay-a", "assembly")
    b = X.replay_guards(run_dir, out_dir / "replay-b", "response")
    e0["assembly"] = {"rows": len(a["rows"]), "ok": sum(1 for r in a["rows"] if r["state"] == "ok"),
                      "model_calls": a["model_calls"], "network_calls": a["network_calls"], "guard": a["guard"]}
    e0["response"] = {"rows": len(b["rows"]), "ok": sum(1 for r in b["rows"] if r["state"] == "ok"),
                      "model_calls": b["model_calls"], "network_calls": b["network_calls"], "guard": b["guard"]}
    live_md = {p.stem: p.read_bytes() for p in (run_dir / "md").glob("*.md")}
    # map page ids to slots through pages.jsonl (page name = <category>__<variant>.png)
    pages = [json.loads(l) for l in (run_dir / "pages.jsonl").read_text(encoding="utf8").splitlines() if l.strip()]
    for p in pages:
        stem = p["page"][:-4]
        got = (out_dir / "replay-a" / "process-1" / "out" / f"{p['page_id']}-t1.md")
        if got.is_file() and got.read_bytes() == live_md.get(stem):
            e0["live_identical"] += 1
        e0["pages"] += 1
    e0["b_live_identical"] = sum(1 for p in pages if (out_dir / "replay-b" / "process-1" / "out" / f"{p['page_id']}-t1.md").is_file()
                                 and (out_dir / "replay-b" / "process-1" / "out" / f"{p['page_id']}-t1.md").read_bytes() == live_md.get(p["page"][:-4]))
    # ---- per page: E0 verdict, E1, E2, E3 (guarded), E4
    results = {}
    for p in pages:
        if p["error"]:
            results[p["page"]] = {"status": "live_error", "error": p["error"]}
            continue
        stem = p["page"][:-4]
        category, variant = stem.split("__")
        gt = page_gt(sim_dir, category, variant)
        inv = gt["inverse"] if variant != "orig" else None
        bundle_a = X.load_bundle(out_dir / "replay-a" / "input", p["page_id"], 1)
        bundle_b = X.load_bundle(out_dir / "replay-b" / "input", p["page_id"], 1)
        live_blocks = X.judge_blocks(json.loads((run_dir / "trace" / f"{stem}.json").read_text(encoding="utf8"))["res"])
        v0 = J.evaluate(gt, {"blocks": live_blocks, "markdown": live_md[stem].decode("utf8")}, inv)
        v1, md1 = X.e1_real(bundle_a, gt, inv)
        v2, md2 = X.e2_real(bundle_a, bundle_b, gt, inv)
        e3 = X.e3_guarded(out_dir / "replay-a" / "input", out_dir / "e3" / stem, p["page_id"], 1, rule)
        v3 = J.evaluate(gt, {"blocks": e3["blocks"], "markdown": e3["markdown"]}, inv)
        e4 = X.e4_real(bundle_a, gt, inv)
        results[stem] = {"category": category, "variant": variant, "cold": p.get("cold", False),
                         "E0": v0, "E1": v1, "E2": v2, "E3": v3, "E3_moved": e3["moved"], "E3_guard": e3["guard"], "E4": e4,
                         "live_md_sha": _sha(live_md[stem]), "e1_moved": v1.get("e1_moved"), "e2_replaced": v1.get("e2_replaced", v2.get("e2_replaced")),
                         "bytes_changed_E3": e3["markdown"].encode("utf8") != live_md[stem],
                         "semantics_changed_E3": v0["all_correct"] != v3["all_correct"] or v0["errors"]["order"] != v3["errors"]["order"]}
    # ---- paired buckets by category and variant
    pairs = {}
    for stem, r in results.items():
        if "E0" not in r:
            continue
        pairs.setdefault(r["category"], {})[r["variant"]] = r
    buckets = {}
    for cat, vs in pairs.items():
        for var, r in vs.items():
            buckets[f"{cat}/{var}"] = {"E0_to_E3": J.paired([r["E0"]], [r["E3"]]), "E0_to_E1": J.paired([r["E0"]], [r["E1"]]), "E0_to_E2": J.paired([r["E0"]], [r["E2"]])}
    # ---- cross-perturbation per strategy (orig vs pad_left), by source
    cross = {"P0": {}, "P1": {}}
    for cat, vs in pairs.items():
        if "orig" in vs and "pad_left_10pct" in vs:
            cross["P0"][cat] = J.cross_perturbation([vs["orig"]["E0"]], [vs["pad_left_10pct"]["E0"]])
            cross["P1"][cat] = J.cross_perturbation([vs["orig"]["E3"]], [vs["pad_left_10pct"]["E3"]])
    # ---- controlled shift (coordinates only, no pixel change) vs the real left-padded capture
    shift = {"pages": {}, "objects": None, "verify": None}
    try:
        from scripts.r003.robust import shift_run
        from scripts.r003 import verify as V2
        shifted = out_dir / "shift-left"
        if not shifted.exists():
            dst, n = shift_run(run_dir, shifted, "left")
            shift["objects"] = n
        rep2 = V2.verify(shifted, load_schema())
        shift["verify"] = rep2["ok"]
        sa = X.replay_guards(shifted, out_dir / "replay-a-shift", "assembly")
        for cat, vs in pairs.items():
            if "orig" not in vs or "pad_left_10pct" not in vs:
                continue
            orig_stem = f"{cat}__orig"
            pad_stem = f"{cat}__pad_left_10pct"
            orig_pid = next((p["page_id"] for p in pages if p["page"][:-4] == orig_stem), None)
            shifted_md = (out_dir / "replay-a-shift" / "process-1" / "out" / f"{orig_pid}-t1.md")
            if not shifted_md.is_file():
                shift["pages"][cat] = {"state": "shifted replay missing"}
                continue
            a_md = _img_normalise(shifted_md.read_text(encoding="utf8"))
            b_md = _img_normalise(live_md[pad_stem].decode("utf8"))
            first = next((i for i, (x, y) in enumerate(zip(a_md.splitlines(), b_md.splitlines())) if x != y), None)
            shift["pages"][cat] = {"identical_after_img_normalisation": a_md == b_md,
                                   "bytes_identical_raw": shifted_md.read_bytes() == live_md[pad_stem],
                                   "first_differing_line": first,
                                   "lines_shifted": len(a_md.splitlines()), "lines_real_pad": len(b_md.splitlines())}
    except Exception as exc:
        shift["error"] = f"{type(exc).__name__}: {exc}"[:300]
    # ---- cost attribution: blocks the judge aligned with no text / key-field error (from E0)
    confirmed = {}
    for p in pages:
        r = results.get(p["page"][:-4])
        if not r or "E0" not in r or r["E0"]["status"] != "ok":
            continue
        v = r["E0"]
        bad = set(v["errors"]["text"]) | {k["id"] if isinstance(k, dict) else k for k in v["errors"]["key_field"]}
        confirmed[p["page_id"]] = {bi for gi, bi, _ in v["align"]["matches"] if r["E0"]["n_nodes"] and _node_id(sim_dir, r, gi) not in bad}
    costs = cost.attribute(run_dir, confirmed)
    top, n_conf = cost.expensive_correct_regions(run_dir, confirmed)
    return {"schema": "hd.r004.check.v1", "run_id": run["run_id"], "run_commit": run.get("commit"), "rule": rule,
            "candidate_commit": candidate_commit, "E0": e0, "pages": results, "buckets": buckets, "cross_perturbation": cross,
            "controlled_shift": shift, "cost": costs, "expensive_correct": top, "confirmed_correct_total": n_conf,
            "img_normalisation": "pre-declared: img file-name coordinates and width % are geometry-derived and normalised before any byte comparison; tags are never deleted"}


def _sha(b):
    import hashlib
    return hashlib.sha256(b).hexdigest()


_NODE_CACHE = {}


def _node_id(sim_dir, r, gi):
    key = (sim_dir, r["category"], r["variant"])
    if key not in _NODE_CACHE:
        _NODE_CACHE[key] = page_gt(sim_dir, r["category"], r["variant"])["nodes"]
    return _NODE_CACHE[key][gi]["id"]


def historical(run_dir, out_dir):
    """H · public R003 pages: V + A replay, detector-order diagnostics, no GT → differences only."""
    run_dir, out_dir = Path(run_dir), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    from scripts.r003 import verify as V
    from scripts.r003.trace import load_schema
    rep = V.verify(run_dir, load_schema())
    a = X.replay_guards(run_dir, out_dir / "replay-a", "assembly")
    rows = []
    for r in a["rows"]:
        if r["source"] != "examples" or not r["page_id"].endswith("-t1"):
            continue
        pid = r["page_id"].split("-t")[0]
        res = json.loads((out_dir / "replay-a" / "process-1" / "out" / f"{r['page_id']}.json").read_text(encoding="utf8"))
        blocks = X.judge_blocks(res["res"])
        ordered = [b for b in blocks if b["order"] is not None]
        ys = [b["bbox"][1] for b in ordered]
        xs = [b["bbox"][0] for b in ordered]
        # geometric column structure among ordered blocks: x-gap clustering as in P1
        from scripts.r004.rules import order_p1
        perm = order_p1(ordered, res["res"]["width"])
        moved = sum(1 for i, j in enumerate(perm) if i != j)
        rows.append({"page": pid, "ordered_blocks": len(ordered), "y_monotonic": ys == sorted(ys), "x_range": [min(xs), max(xs)] if xs else None,
                     "P1_would_move": moved, "md_sha": r.get("md_sha256")})
    return {"schema": "hd.r004.historical.v1", "verify_ok": rep["ok"], "replay_ok": a["rows"] and all(r["state"] == "ok" for r in a["rows"]),
            "model_calls": a["model_calls"], "network_calls": a["network_calls"], "pages": rows,
            "note": "no GT: these are differences and geometric descriptions, not accuracy"}
