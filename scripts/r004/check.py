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
import subprocess
from pathlib import Path

from scripts.r004 import cost
from scripts.r004 import experiments as X
from scripts.r004 import judge as J
from scripts.r004 import revise as R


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
    # ---- per page: E0 verdict, E1, E2, E3 (guarded), E4, block verdicts and key-field items for E0–E3
    results = {}
    block_rows = {k: {} for k in ("E0", "E1", "E2", "E3")}
    key_items = {k: {} for k in ("E0", "E1", "E2", "E3")}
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
        live_out = {"blocks": live_blocks, "markdown": live_md[stem].decode("utf8")}
        v0 = J.evaluate(gt, live_out, inv)
        v1, md1 = X.e1_real(bundle_a, gt, inv)
        v2, md2 = X.e2_real(bundle_a, bundle_b, gt, inv)
        e3 = X.e3_guarded(out_dir / "replay-a" / "input", out_dir / "e3" / stem, p["page_id"], 1, rule)
        e3_out = {"blocks": e3["blocks"], "markdown": e3["markdown"]}
        v3 = J.evaluate(gt, e3_out, inv)
        e4 = X.e4_real(bundle_a, gt, inv)
        # block verdicts (matched ≠ correct) and per-item key fields for every path
        outs = {"E0": live_out, "E1": {"blocks": v1["out_blocks"], "markdown": md1},
                "E2": {"blocks": v2["out_blocks"], "markdown": md2}, "E3": e3_out}
        for k, v in (("E0", v0), ("E1", v1), ("E2", v2), ("E3", v3)):
            block_rows[k][stem] = R.block_rows(gt, outs[k], v, inv)
            key_items[k][stem] = R.key_field_items(gt, outs[k], v, inv)
        results[stem] = {"category": category, "variant": variant, "cold": p.get("cold", False),
                         "E0": v0, "E1": v1, "E2": v2, "E3": v3, "E3_moved": e3["moved"], "E3_guard": e3["guard"], "E4": e4,
                         "live_md_sha": _sha(live_md[stem]), "e1_moved": v1.get("e1_moved"), "e2_replaced": v1.get("e2_replaced", v2.get("e2_replaced")),
                         "E1_md_bytes_differ": md1.encode("utf8") != live_md[stem], "E2_md_bytes_differ": md2.encode("utf8") != live_md[stem],
                         "bytes_changed_E3": e3["markdown"].encode("utf8") != live_md[stem],
                         "semantics_changed_E3": v0["all_correct"] != v3["all_correct"] or v0["errors"]["order"] != v3["errors"]["order"]}
    block_tables = {k: R.block_table(v) for k, v in block_rows.items()}
    item_tables = {k: R.item_table(v) for k, v in key_items.items()}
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
    # ---- cost attribution: "confirmed correct" = blocks whose OWN content check passed (E0 block verdicts);
    # a matched table with a wrong topology is matched but not correct
    confirmed = {p["page_id"]: {r["block"] for r in block_rows["E0"].get(p["page"][:-4], []) if r["verdict"] == "correct"} for p in pages}
    wrong = {p["page_id"]: {r["block"] for r in block_rows["E0"].get(p["page"][:-4], []) if r["verdict"] == "wrong"} for p in pages}
    n_confirmed = sum(len(s) for s in confirmed.values())
    cache = R.cache_ledger(run_dir, confirmed)
    costs = cost.attribute(run_dir, confirmed, wrong)
    costs["confirmed_correct"] = n_confirmed
    top, n_conf = cost.expensive_correct_regions(run_dir, confirmed)
    # ---- the second-round re-checks on the same sealed trace (read-only)
    table_div = R.table_divergence(run_dir, sim_dir, pages, cache)
    budget = R.time_budget(run_dir)
    raw_diffs = R.raw_difference_classes(run_dir, sim_dir, pages)
    text_slice = R.text_slice(run_dir, cache, {p["page_id"]: block_rows["E0"].get(p["page"][:-4], []) for p in pages})
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=Path(__file__).resolve().parents[2], encoding="utf8").strip()
    trace = R.traceability(run.get("commit"), head, CAPTURE_PATHS)
    # ---- white border three ways: O (original) vs T (record shift only) vs W (real padding)
    wb_pairs = []
    for cat, vs in pairs.items():
        if "orig" not in vs or "pad_left_10pct" not in vs:
            continue
        orig_stem, pad_stem = f"{cat}__orig", f"{cat}__pad_left_10pct"
        orig_pid = next((p["page_id"] for p in pages if p["page"][:-4] == orig_stem), None)
        gt_pad = page_gt(sim_dir, cat, "pad_left_10pct")
        t_md = t_v = None
        t_json = out_dir / "replay-a-shift" / "process-1" / "out" / f"{orig_pid}-t1.json"
        t_md_path = out_dir / "replay-a-shift" / "process-1" / "out" / f"{orig_pid}-t1.md"
        if t_md_path.is_file() and t_json.is_file():
            t_md = t_md_path.read_text(encoding="utf8")
            t_v = J.evaluate(gt_pad, {"blocks": X.judge_blocks(json.loads(t_json.read_text(encoding="utf8"))["res"]), "markdown": t_md}, gt_pad["inverse"])
        wb_pairs.append({"category": cat, "O_md": live_md[orig_stem].decode("utf8"), "W_md": live_md[pad_stem].decode("utf8"),
                         "T_md": t_md or "", "O_verdict": vs["orig"]["E0"], "W_verdict": vs["pad_left_10pct"]["E0"], "T_verdict": t_v})
    white = R.white_border(wb_pairs)
    return {"schema": "hd.r004.check.v2", "run_id": run["run_id"], "run_commit": run.get("commit"), "rule": rule,
            "candidate_commit": candidate_commit, "E0": e0, "pages": results, "buckets": buckets, "cross_perturbation": cross,
            "controlled_shift": shift, "cost": costs, "expensive_correct": top, "confirmed_correct_total": n_confirmed,
            "block_verdicts": block_tables, "key_fields": item_tables, "cache_ledger": {k: v for k, v in cache.items() if k != "requests"},
            "cache_requests": cache["requests"], "table_divergence": table_div, "time_budget": budget, "white_border": white,
            "raw_differences": raw_diffs, "text_slice": text_slice, "traceability": trace,
            "E1_E2_downstream": {k: {"pages_md_bytes_differ_from_live": sum(1 for r in results.values() if "E0" in r and r[f"{k}_md_bytes_differ"]),
                                     "moved" if k == "E1" else "replaced": sum(r.get("e1_moved") if k == "E1" else r.get("e2_replaced") or 0 for r in results.values() if "E0" in r)}
                                 for k in ("E1", "E2")},
            "img_normalisation": "pre-declared: img file-name coordinates and width % are geometry-derived and normalised before any byte comparison; tags are never deleted"}


CAPTURE_PATHS = ("scripts/r004/capture.py", "scripts/r003", "scripts/r002_baseline.py", "scripts/r002_memory.py",
                 "scripts/r004/rules.py", "scripts/r004/ledger.py", "config/r004/slots.json", "config/r004/prereg.json",
                 "config/r004/candidate.json", "config/r004/assembly_template.json", "prompts")


def _sha(b):
    import hashlib
    return hashlib.sha256(b).hexdigest()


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
