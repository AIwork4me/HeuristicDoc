"""Minimal CPU-only, private-data-free R011 demo."""
from __future__ import annotations

import json
from pathlib import Path

from heuristicdoc.reading_order import baselines, evaluator, simulator
from heuristicdoc.reading_order.ledger import BudgetLedger
from . import common
from .common import write_json
from .policy_loader import load_policy_at_commit


def run(args):
    state = Path(args.state_dir) if getattr(args, "state_dir", None) else common.state_dir()
    ledger = BudgetLedger(state / "budget.jsonl")
    ledger.reserve("synthetic_generation", 1, 30000, reason="E_demo synthetic page",
                   metadata={"demo": True, "seed": 20270112, "index": 0, "split": "synthetic_dev"})
    record = simulator.generate_page(0, "synthetic_dev", 20270112, w2=True)
    initial_d, initial_sha, _ = load_policy_at_commit(
        "5a6b03a1228b8d5d67ba9e45eb2311b3c20a8dd8",
        "heuristicdoc/reading_order/policies/candidate_d.py",
        "r011_demo_initial_d")
    policies = {
        "r0": baselines.policy_r0,
        "r1_xycut": baselines.policy_r1,
        "r2_variant": baselines.policy_r2_variant,
        "initial_route_d": initial_d,
    }
    current = common.policy_map()
    for name in ("candidate_a", "candidate_b", "candidate_c", "candidate_d"):
        policies[name] = current[name]
    ledger.reserve("policy_page_eval", len(policies), 400000,
                   reason="E_demo synthetic page evaluation",
                   metadata={"pages": len(policies), "world": "W1", "seed": 20270116,
                             "policies": sorted(policies)})
    results = {}
    for name, policy in policies.items():
        scored = evaluator.score_records(
            policy, [record], "W1", seed=20270116, include_predictions=True)
        row = scored[0]
        results[name] = {
            "order": row.get("prediction"),
            "order_edit": row.get("order_edit"), "exact_match": row.get("exact_match"),
            "pairwise_accuracy": row.get("pairwise_accuracy"),
            "successor_f1": row.get("successor_f1"),
        }
    from heuristicdoc.reading_order import observations
    observation, _ = observations.anonymize(record, "W1", permutation_seed=20270116)
    import importlib
    trace_module = importlib.import_module("heuristicdoc.reading_order.policies.candidate_d")
    payload = {
        "schema": "hd.r011.demo.v1",
        "scope": "one deterministic simulated non-textual page; no real document/GT/image, no model, no network",
        "seed": 20270112, "world": "W1",
        "page": {
            "sample_key": record["sample_key"], "template_family": record["template_family"],
            "regions": len(record["candidate_regions"]), "page_width": record["page_width"],
            "page_height": record["page_height"], "gt_order": record["gt_order"],
            "candidate_regions": record["candidate_regions"],
        },
        "initial_route_d_commit": "5a6b03a1228b8d5d67ba9e45eb2311b3c20a8dd8",
        "initial_route_d_policy_sha256": initial_sha,
        "policies": results,
        "final_route_d_decision_trace": trace_module.decision_trace(observation),
        "budget": ledger.summary(),
        "model_calls_new": 0,
    }
    if getattr(args, "output", None):
        write_json(args.output, payload)
    print(json.dumps({
        "command": "demo", "page": payload["page"]["sample_key"],
        "template_family": payload["page"]["template_family"],
        "policies": {name: {"em": value["exact_match"], "order_edit": value["order_edit"]}
                     for name, value in results.items()},
        "output": str(args.output) if getattr(args, "output", None) else None,
    }, ensure_ascii=False, sort_keys=True))
    return 0
