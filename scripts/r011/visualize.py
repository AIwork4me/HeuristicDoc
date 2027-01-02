"""Offline CPU-only figures, interactive HTML and animation for R011."""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
import random
import shutil

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, Rectangle
import numpy as np

from heuristicdoc.reading_order import evaluator, observations, simulator
from heuristicdoc.reading_order.ledger import BudgetLedger
from . import common, loop
from .common import ROOT, read_json, utc_now, write_json
from .policy_loader import load_policy_at_commit


TYPE_COLORS = {
    "title": "#d9a441", "text": "#7aa6c2", "figure": "#7cae7a",
    "table": "#9d7bb5", "caption": "#cf8f5e", "formula": "#c96b6b",
    "header": "#8c8c8c", "footer": "#8c8c8c", "page_number": "#5f5f5f",
    "other": "#b5b5b5",
}


def _sealed_or_generated_page(state, index=74):
    state = Path(state)
    path = state / "synthetic" / "synthetic_dev" / "manifest.jsonl.gz"
    if path.is_file():
        import gzip
        with gzip.open(path, "rt", encoding="utf-8") as handle:
            for current, line in enumerate(handle):
                if current == index:
                    return json.loads(line)
    return simulator.generate_page(index, "synthetic_dev", 20270112, w2=True)


def _order_for(policy, record, world, seed=20270116):
    rows = evaluator.score_records(policy, [record], world, seed=seed, include_predictions=True)
    return rows[0]


def _draw_page(ax, record, order, title, *, gt_order=None):
    width, height = float(record["page_width"]), float(record["page_height"])
    regions = {region["id"]: region for region in record["candidate_regions"]}
    type_by_id = {region["id"]: region.get("coarse_type", "other")
                  for region in record["candidate_regions"]}
    for rid, region in regions.items():
        color = TYPE_COLORS.get(type_by_id[rid], TYPE_COLORS["other"])
        rect = Rectangle((region["x0"], region["y0"]),
                         region["x1"] - region["x0"], region["y1"] - region["y0"],
                         facecolor=color, edgecolor="#303030", alpha=0.72, linewidth=0.8)
        ax.add_patch(rect)
    if order:
        positions = []
        for position, rid in enumerate(order):
            region = regions[rid]
            cx, cy = (region["x0"] + region["x1"]) / 2, (region["y0"] + region["y1"]) / 2
            positions.append((position + 1, rid, cx, cy))
            ax.text(cx, cy, str(position + 1), ha="center", va="center", fontsize=5.2,
                    color="black", bbox=dict(facecolor="white", edgecolor="none",
                                             alpha=0.65, pad=0.25))
        for (p1, rid1, x1, y1), (p2, rid2, x2, y2) in zip(positions, positions[1:]):
            wrong = (gt_order is not None and
                     p2 <= len(gt_order) and p1 <= len(gt_order) and
                     gt_order.index(rid2) != gt_order.index(rid1) + 1)
            color = "#d62728" if wrong else "#1f77b4"
            arrow = FancyArrowPatch((x1, y1), (x2, y2), arrowstyle="-|>",
                                    mutation_scale=6.5, linewidth=0.8, color=color, alpha=0.8)
            ax.add_patch(arrow)
    ax.set_xlim(0, width)
    ax.set_ylim(height, 0)
    ax.set_xticks([]); ax.set_yticks([])
    ax.set_title(title, fontsize=8.3, pad=4)
    for spine in ax.spines.values():
        spine.set_visible(True); spine.set_color("#777777")


def _cross_column_jumps(record, order):
    columns = record.get("column_by_region") or {}
    positions = {rid: index for index, rid in enumerate(order)}
    last = {}
    for rid in order:
        column = columns.get(rid)
        if column is not None:
            last[column] = positions[rid]
    errors = 0
    for index in range(len(order) - 1):
        current, following = order[index], order[index + 1]
        current_col, next_col = columns.get(current), columns.get(following)
        if current_col is None or next_col is None or current_col == next_col:
            continue
        if last.get(current_col, index) > index + 1:
            errors += 1
    return errors


def _comparison_data(state):
    record = _sealed_or_generated_page(state, 74)
    ledger = BudgetLedger(Path(state) / "budget.jsonl")
    initial_d_policy, initial_sha, _ = load_policy_at_commit(
        "5a6b03a1228b8d5d67ba9e45eb2311b3c20a8dd8",
        "heuristicdoc/reading_order/policies/candidate_d.py",
        "r011_vis_initial_d")
    policies = {
        "r0": common.policy_map()["r0"],
        "r1": common.policy_map()["r1"],
        "initial_d": initial_d_policy,
        "final": common.policy_map()["candidate_d"],
    }
    ledger.reserve("policy_page_eval", len(policies), 400000,
                   reason="E_visualize comparison page policies",
                   metadata={"pages": len(policies), "world": "W1", "seed": 20270116,
                             "policies": sorted(policies)})
    results = {}
    gt_order = list(record["gt_order"])
    gt_consecutive = set(zip(gt_order, gt_order[1:]))
    for name, policy in policies.items():
        row = _order_for(policy, record, "W1")
        order = row.get("prediction") or []
        results[name] = {
            "order": order, "order_edit": row.get("order_edit"),
            "exact_match": row.get("exact_match"), "pairwise_accuracy": row.get("pairwise_accuracy"),
            "cross_column_jump_error": _cross_column_jumps(record, row.get("prediction") or []),
            "successor_errors": sum(1 for pair in zip(order, order[1:])
                                    if pair not in gt_consecutive),
        }
    input_ids = [region["id"] for region in record["candidate_regions"]]
    random.Random(20270116).shuffle(input_ids)
    results["random_input"] = {
        "order": input_ids, "order_edit": None, "exact_match": None,
        "successor_errors": sum(1 for pair in zip(input_ids, input_ids[1:])
                                if pair not in gt_consecutive),
    }
    results["gt"] = {"order": gt_order, "order_edit": 0.0, "exact_match": 1,
                     "cross_column_jump_error": 0, "successor_errors": 0}
    trace_module = __import__("importlib").import_module(
        "heuristicdoc.reading_order.policies.candidate_d")
    observation, _ = observations.anonymize(record, "W1", permutation_seed=20270116)
    trace = trace_module.decision_trace(observation)
    fixed = int(results["r1"]["exact_match"] == 0 and results["final"]["exact_match"] == 1)
    lost = int(results["r1"]["exact_match"] == 1 and results["final"]["exact_match"] == 0)
    return {
        "record": record, "results": results,
        "meta": {"sample_key": record["sample_key"], "template_family": record["template_family"],
                 "final_policy_trace": trace, "fixed_vs_xycut": fixed, "lost_vs_xycut": lost,
                 "initial_d_commit": "5a6b03a1228b8d5d67ba9e45eb2311b3c20a8dd8",
                 "initial_d_sha256": initial_sha},
    }


def _static_comparison(data, out_dir):
    record = data["record"]
    results = data["results"]
    gt = results["gt"]["order"]
    fig, axes = plt.subplots(2, 4, figsize=(19.5, 10.0), dpi=170)
    axes = axes.flatten()
    _draw_page(axes[0], record, None, "Observed geometry (no text)\ntype-coloured boxes = W1 input")
    _draw_page(axes[1], record, gt, "Ground truth reading order\nblue arrows = GT successors")
    _draw_page(axes[2], record, results["random_input"]["order"],
               "Random input order\n(no visual order intended)", gt_order=gt)
    for ax, key, label in (
        (axes[3], "r0", "Simple rule R0\nrow-major"),
        (axes[4], "r1", "XY-Cut R1\nsimple recursive baseline"),
        (axes[5], "initial_d", "Initial route-D HL (v1)\nx-major anchor"),
        (axes[6], "final", "Final V* HL\ntrained/updated band-column grammar"),
    ):
        item = results[key]
        subtitle = (f"{label}\nOE={item['order_edit']:.3f}  EM={item['exact_match']}  "
                    f"non-GT successor links={item.get('successor_errors', 'n/a')}")
        _draw_page(ax, record, item["order"], subtitle, gt_order=gt)
    axes[7].axis("off")
    trace = data["meta"]["final_policy_trace"]
    text = (
        "Decision basis\n"
        "--------------------\n"
        "Final policy: candidate_d v3\n"
        "band-column grammar + row clustering\n\n"
        f"Observed: {len(record['candidate_regions'])} regions, "
        f"{record['template_family']}\n"
        f"GT: {len(gt)} regions; Final: {results['final']['order'] == gt}\n"
        f"XY-Cut EM: {results['r1']['exact_match']}  "
        f"Initial D EM: {results['initial_d']['exact_match']}\n"
        f"Fixed vs XY-Cut: {data['meta']['fixed_vs_xycut']}  "
        f"Lost: {data['meta']['lost_vs_xycut']}\n\n"
        "Rule (live trace):\n"
        + "\n".join(_wrap(trace["rule"], 44)) + "\n\n"
        "All panels use the same recorded synthetic page.\n"
        "No real document image, text, OCR or model was used.\n"
        "Red arrows: predicted successor not equal to GT successor (includes cross-column jumps)."
    )
    axes[7].text(0.0, 1.0, text, va="top", ha="left", fontsize=8.2, family="DejaVu Sans")
    fig.suptitle("HeuristicDoc R011 — Learning to read without reading: one synthetic page across "
                 "orderings", fontsize=13)
    fig.tight_layout(rect=[0, 0, 1, 0.96])
    fig.savefig(out_dir / "comparison.png", dpi=180)
    fig.savefig(out_dir / "comparison.svg")
    plt.close(fig)


def _wrap(text, width):
    words = str(text).split()
    lines, line = [], ""
    for word in words:
        if len(line) + len(word) + 1 > width:
            lines.append(line)
            line = word
        else:
            line = (line + " " + word).strip()
    if line:
        lines.append(line)
    return lines


def _learning_figures(state, out_dir):
    entries = [json.loads(line) for line in (Path(state) / "trials.jsonl").read_text(
        "utf-8").splitlines() if line.strip()]
    loop_state = read_json(Path(state) / "loop" / "state.json")
    fig, ax = plt.subplots(figsize=(9.0, 5.8), dpi=170)
    colors = {"A": "#1f77b4", "B": "#2ca02c", "C": "#d62728", "D": "#9467bd"}
    accepted_by_route = {}
    for entry in entries:
        if entry.get("evaluation_kind") == "dev_residual_probe":
            continue
        if entry.get("decision") != "KEEP":
            continue
        route = entry.get("agent_or_route", "route-?")[6:7]
        accepted_by_route.setdefault(route, []).append(entry)
    for route in sorted(loop_state["routes"]):
        points = [(0, loop_state["routes"][route]["initial_metrics_fast"]["primary_order_edit"])]
        for index, entry in enumerate(accepted_by_route.get(route, []), 1):
            points.append((index, entry.get("score_after", {}).get("fast", {}).get("primary_order_edit")))
        if points:
            ax.plot([p[0] for p in points], [p[1] for p in points], marker="o",
                    label=f"route {route}", color=colors.get(route, "#333333"), linewidth=1.8)
    ax.set_xlabel("Accepted trial index on route (0 = route initial policy)")
    ax.set_ylabel("Fast-set primary Order Edit (lower is better)")
    ax.set_title("R011 learning curve — actual append-only trial ledger points")
    ax.grid(alpha=0.25); ax.legend(fontsize=8)
    fig.tight_layout(); fig.savefig(out_dir / "learning_curve.png", dpi=180); plt.close(fig)

    fig, ax = plt.subplots(figsize=(9.0, 5.8), dpi=170)
    for route in sorted(accepted_by_route):
        xs, ys, labels = [], [], []
        for entry in accepted_by_route[route]:
            xs.append(entry.get("cumulative_policy_page_evaluations"))
            ys.append(entry.get("score_after", {}).get("fast", {}).get("primary_order_edit"))
            labels.append(entry.get("trial_id"))
        if xs:
            ax.plot(xs, ys, marker="o", label=f"route {route}", color=colors.get(route, "#333333"))
            for x, y, label in zip(xs, ys, labels):
                ax.annotate(label, (x, y), fontsize=6.4, alpha=0.8,
                            xytext=(3, 3), textcoords="offset points")
    ax.set_xlabel("Cumulative policy-page evaluations at trial completion")
    ax.set_ylabel("Fast-set primary Order Edit (lower is better)")
    ax.set_title("Sample efficiency — quality vs actual reserved policy-page budget")
    ax.grid(alpha=0.25); ax.legend(fontsize=8)
    fig.tight_layout(); fig.savefig(out_dir / "sample_efficiency.png", dpi=180); plt.close(fig)


def _quality_size_figure(state, out_dir):
    selection = read_json(Path(state) / "loop" / "selection.json")
    candidates = selection.get("candidates") or {}
    fig, ax = plt.subplots(figsize=(9.0, 5.8), dpi=170)
    for route, item in sorted(candidates.items()):
        ax.scatter(item.get("source", {}).get("bytes"), item.get("primary_order_edit"),
                   s=70, label=f"route {route} ({item.get('policy')})")
        ax.annotate(route, (item.get("source", {}).get("bytes"),
                            item.get("primary_order_edit")),
                    fontsize=8, xytext=(4, 4), textcoords="offset points")
    ax.set_xlabel("Deployed source bytes (policy + explicit dependency)")
    ax.set_ylabel("Full Synthetic-Dev primary Order Edit (lower is better)")
    ax.set_title("Complexity–quality trade-off — route champions, frozen selection")
    ax.grid(alpha=0.25); ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(out_dir / "complexity_quality.png", dpi=180)
    fig.savefig(out_dir / "quality_vs_size.png", dpi=180)
    plt.close(fig)


def _failure_figure(state, out_dir):
    from heuristicdoc.reading_order import failure_mining
    from . import simulate
    state = Path(state)
    loop_state = read_json(state / "loop" / "state.json")
    records = list(simulate.load_records("synthetic_dev", state=state, limit=1000))
    records_by_key = {record["sample_key"]: record for record in records}
    initial_path = (state / "loop" / "baselines" /
                    loop_state["routes"]["A"]["initial_code_sha"] / "candidate_a" / "fast" / "W0.jsonl")
    final_path = state / "loop" / "trials" / "C-D-002" / "fast" / "W0.jsonl"
    initial_summary = {}
    final_summary = {}
    if initial_path.is_file():
        initial_rows = [json.loads(line) for line in initial_path.read_text("utf-8").splitlines()]
        initial_summary = failure_mining.summarize_failures(initial_rows, records_by_key)["W0"]
    if final_path.is_file():
        final_rows = [json.loads(line) for line in final_path.read_text("utf-8").splitlines()]
        final_summary = failure_mining.summarize_failures(final_rows, records_by_key)["W0"]
    mechanisms = sorted(set(initial_summary.get("mechanism_counts", {})) |
                        set(final_summary.get("mechanism_counts", {})))
    x = np.arange(len(mechanisms))
    width = 0.38
    fig, ax = plt.subplots(figsize=(10.0, 5.8), dpi=170)
    initial_counts = [initial_summary.get("mechanism_counts", {}).get(m, 0) for m in mechanisms]
    final_counts = [final_summary.get("mechanism_counts", {}).get(m, 0) for m in mechanisms]
    ax.bar(x - width / 2, initial_counts, width, label="initial route A (row-major)")
    ax.bar(x + width / 2, final_counts, width, label="final Vsim (C-D-002 sealed rows)")
    ax.set_xticks(x); ax.set_xticklabels(mechanisms, rotation=25, ha="right", fontsize=8)
    ax.set_ylabel("Failed pages (out of 1,000, W0 fast set)")
    ax.set_title("Failure mechanism distribution before and after learning")
    ax.legend(fontsize=8); ax.grid(axis="y", alpha=0.25)
    fig.tight_layout(); fig.savefig(out_dir / "failure_distribution.png", dpi=180); plt.close(fig)


def _interactive_html(data, out_dir):
    record = data["record"]
    results = data["results"]
    gt = results["gt"]["order"]
    payload = {
        "sample_key": data["meta"]["sample_key"],
        "template_family": data["meta"]["template_family"],
        "width": record["page_width"], "height": record["page_height"],
        "regions": [{"id": region["id"], "x0": region["x0"], "y0": region["y0"],
                     "x1": region["x1"], "y1": region["y1"],
                     "type": region.get("coarse_type", "other")}
                    for region in record["candidate_regions"]],
        "gt": gt,
        "orders": {name: item.get("order") for name, item in results.items()},
        "metrics": {name: {"order_edit": item.get("order_edit"),
                           "exact_match": item.get("exact_match"),
                           "successor_errors": item.get("successor_errors")}
                    for name, item in results.items()},
        "rule": data["meta"]["final_policy_trace"]["rule"],
    }
    html = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>HeuristicDoc R011 — Read Without Reading</title>
<style>
body{font-family:system-ui,-apple-system,"Segoe UI",sans-serif;margin:24px;background:#f7f7f4;color:#202020}
h1{font-size:22px;margin:0 0 6px} .sub{color:#555;margin-bottom:14px}
.controls{display:flex;gap:8px;flex-wrap:wrap;margin:10px 0}
button{padding:8px 12px;border:1px solid #888;border-radius:6px;background:#fff;cursor:pointer}
button.active{background:#203864;color:#fff}
.wrap{display:flex;gap:20px;flex-wrap:wrap;align-items:flex-start}
#stage{border:1px solid #aaa;background:#fff;border-radius:8px}
#side{max-width:360px;line-height:1.45} code{background:#e8e8e2;padding:1px 4px;border-radius:3px}
.bar{height:10px;background:#ddd;border-radius:5px;overflow:hidden;margin:8px 0}
.bar>i{display:block;height:100%;background:#2f6f9f;width:0%}
.legend{font-size:12px;color:#444}
</style></head><body>
<h1>Learning to Read Without Reading — offline interactive demo</h1>
<div class="sub">Synthetic page <code id="key"></code>; no text, image, OCR, model or network. All orders are actual policy outputs.</div>
<div class="controls">
<button data-view="gt">Ground truth</button>
<button data-view="r0">Simple R0</button>
<button data-view="r1">XY-Cut R1</button>
<button data-view="initial_d">Initial HL</button>
<button data-view="final">Final HL</button>
<button id="play">Auto-play 35 s</button>
</div>
<div class="wrap"><div><svg id="stage" width="620" height="620" viewBox="0 0 100 100"></svg>
<div class="bar"><i id="progress"></i></div></div>
<div id="side"><h3 id="title"></h3><p id="metric"></p><p class="legend" id="legend"></p>
<p><b>Rule basis:</b> <span id="rule"></span></p>
<p>Blue arrows follow the selected policy's order. Red arrows mark transitions that are not GT successors. The final HL policy recovers this synthetic page; in the frozen audit it fails the real-document replacement criteria — see <code>reports/r011/REVIEW.md</code>.</p></div></div>
<script>
const P = __PAYLOAD__;
const colors={title:"#d9a441",text:"#7aa6c2",figure:"#7cae7a",table:"#9d7bb5",caption:"#cf8f5e",formula:"#c96b6b",header:"#8c8c8c",footer:"#8c8c8c",page_number:"#5f5f5f",other:"#b5b5b5"};
const regs={}; P.regions.forEach(r=>regs[r.id]=r);
let view="final", timer=null, stepIndex=-1;
const svg=document.getElementById("stage"), W=P.width, H=P.height;
function draw(){
  const order=P.orders[view]; const gtIndex={}; P.gt.forEach((id,i)=>gtIndex[id]=i);
  svg.innerHTML=""; svg.setAttribute("viewBox","0 0 "+W+" "+H);
  const ns="http://www.w3.org/2000/svg";
  P.regions.forEach(r=>{const rect=document.createElementNS(ns,"rect");
    rect.setAttribute("x",r.x0); rect.setAttribute("y",r.y0);
    rect.setAttribute("width",r.x1-r.x0); rect.setAttribute("height",r.y1-r.y0);
    rect.setAttribute("fill",colors[r.type]||"#bbb"); rect.setAttribute("fill-opacity","0.72");
    rect.setAttribute("stroke","#333"); rect.setAttribute("stroke-width","0.4"); svg.appendChild(rect);});
  const centers={}; order.forEach((id,i)=>{const r=regs[id]; centers[id]=[(r.x0+r.x1)/2,(r.y0+r.y1)/2];
    const t=document.createElementNS(ns,"text"); t.setAttribute("x",(r.x0+r.x1)/2); t.setAttribute("y",(r.y0+r.y1)/2);
    t.setAttribute("text-anchor","middle"); t.setAttribute("dominant-baseline","middle");
    t.setAttribute("font-size", Math.max(W,H)/48); t.setAttribute("fill","#111"); t.textContent=i+1; svg.appendChild(t);});
  for(let i=0;i<order.length-1;i++){const a=centers[order[i]],b=centers[order[i+1]];
    const wrong = view!=="random_input" && (gtIndex[order[i+1]]!==gtIndex[order[i]]+1);
    const line=document.createElementNS(ns,"line"); line.setAttribute("x1",a[0]);line.setAttribute("y1",a[1]);
    line.setAttribute("x2",b[0]);line.setAttribute("y2",b[1]); line.setAttribute("stroke",wrong?"#d62728":"#1f77b4");
    line.setAttribute("stroke-width","0.7"); line.setAttribute("stroke-opacity","0.75"); svg.appendChild(line);}
  if(stepIndex>=0 && stepIndex<order.length){const r=regs[order[stepIndex]];
    const hi=document.createElementNS(ns,"rect"); hi.setAttribute("x",r.x0-2);hi.setAttribute("y",r.y0-2);
    hi.setAttribute("width",r.x1-r.x0+4);hi.setAttribute("height",r.y1-r.y0+4); hi.setAttribute("fill","none");
    hi.setAttribute("stroke","#ff9800");hi.setAttribute("stroke-width","2"); svg.appendChild(hi);}
  const m=P.metrics[view]||{};
  document.getElementById("title").textContent="View: "+view;
  document.getElementById("metric").textContent = view==="random_input" ? "Arbitrary random input order" :
    `Order Edit=${m.order_edit} · EM=${m.exact_match} · non-GT successor links=${m.successor_errors}`;
  document.getElementById("progress").style.width = (stepIndex<0?0:(stepIndex+1)/order.length*100)+"%";
  document.querySelectorAll("button[data-view]").forEach(b=>b.classList.toggle("active",b.dataset.view===view));
}
document.getElementById("key").textContent=P.sample_key+" · "+P.template_family;
document.getElementById("rule").textContent=P.rule;
document.getElementById("legend").textContent="Types: "+Object.keys(colors).join(", ");
document.querySelectorAll("button[data-view]").forEach(b=>b.onclick=()=>{if(timer){clearInterval(timer);timer=null;} view=b.dataset.view; stepIndex=-1; draw();});
document.getElementById("play").onclick=()=>{
  if(timer){clearInterval(timer);timer=null;return;} view="final"; stepIndex=-1; draw();
  const order=P.orders[view]; const interval=Math.max(700, Math.round(35000/order.length));
  timer=setInterval(()=>{stepIndex++; if(stepIndex>=order.length){clearInterval(timer);timer=null;return;} draw();}, interval);
};
draw();
</script></body></html>
"""
    (out_dir / "interactive.html").write_text(
        html.replace("__PAYLOAD__", json.dumps(payload, ensure_ascii=False)), encoding="utf-8")


def run(args):
    state = Path(args.state_dir) if getattr(args, "state_dir", None) else common.state_dir()
    out_dir = Path(args.output) if getattr(args, "output", None) else (ROOT / "reports" / "r011" / "assets")
    out_dir.mkdir(parents=True, exist_ok=True)
    data = _comparison_data(state)
    _static_comparison(data, out_dir)
    _learning_figures(state, out_dir)
    _quality_size_figure(state, out_dir)
    _failure_figure(state, out_dir)
    _interactive_html(data, out_dir)
    manifest = {
        "schema": "hd.r011.visuals.v1", "created_utc": utc_now(),
        "source_page": data["meta"]["sample_key"], "template_family": data["meta"]["template_family"],
        "files": {},
        "synthetic_scope": True, "real_images_used": False, "external_network": False,
    }
    for path in sorted(out_dir.glob("*")):
        if path.is_file() and path.name != "manifest.json":
            manifest["files"][path.name] = common.sha256_file(path)
    write_json(out_dir / "manifest.json", manifest)
    docs_assets = ROOT / "docs" / "reading-order" / "assets"
    if out_dir.resolve() == (ROOT / "reports" / "r011" / "assets").resolve():
        docs_assets.mkdir(parents=True, exist_ok=True)
        for path in sorted(out_dir.glob("*")):
            if path.is_file():
                shutil.copy2(path, docs_assets / path.name)
    print(json.dumps({
        "command": "visualize", "output": str(out_dir),
        "files": sorted(manifest["files"]), "manifest_sha256": common.sha256_file(out_dir / "manifest.json"),
        "source_page": data["meta"]["sample_key"],
        "final_order_edit": data["results"]["final"]["order_edit"],
        "final_exact_match": data["results"]["final"]["exact_match"],
        "final_order_equals_gt": data["results"]["final"]["order"] == data["results"]["gt"]["order"],
        "budget": BudgetLedger(state / "budget.jsonl").summary(),
    }, ensure_ascii=False, sort_keys=True))
    return 0
