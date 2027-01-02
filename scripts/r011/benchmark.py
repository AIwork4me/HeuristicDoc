"""Run fixed-candidate benchmarks and persist private page rows + aggregates."""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path

from heuristicdoc.reading_order import evaluator, realdata
from heuristicdoc.reading_order.ledger import BudgetLedger
from . import simulate
from .common import policy_map, source_bytes, state_dir, write_json


POLICY_CAP = 400000


def _write_rows(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def run_synthetic(*, split, worlds, policies, limit=None, state=None, tag=None,
                  seed=20270116, write=True):
    state = Path(state or state_dir())
    records = list(simulate.load_records(split, state=state, limit=limit))
    ledger = BudgetLedger(state / "budget.jsonl")
    registry = policy_map()
    results = {}
    for world in worlds:
        usable = [record for record in records if world in record.get("world_variants", [])]
        for name in policies:
            policy = registry[name]
            ledger.reserve(
                "policy_page_eval", len(usable), POLICY_CAP,
                reason=f"{tag or split}:{world}:{name}",
                metadata={"policy": name, "split": split, "world": world,
                          "pages": len(usable), "seed": seed})
            rows = evaluator.score_records(policy, usable, world, seed=seed)
            for row in rows:
                row["policy"] = name
            summary = evaluator.summarize(rows)
            summary.update({
                "policy": name, "world": world, "split": split,
                "policy_size": source_bytes(name),
                "rows_private": f"evaluations/{tag or split}/{world}/{name}.jsonl",
                "evaluated_utc": datetime.now(timezone.utc).isoformat(),
                "seed": seed,
            })
            if write:
                _write_rows(state / summary["rows_private"], rows)
                write_json(state / "evaluations" / (tag or split) /
                           f"{world}__{name}.summary.json", summary)
            results[f"{world}:{name}"] = summary
    return results


def run_real_l1(*, role, policies, state=None, tag=None, seed=20270116, write=True):
    state = Path(state or state_dir())
    cases = realdata.real_cases(role, state_dir=state)
    ledger = BudgetLedger(state / "budget.jsonl")
    registry = policy_map()
    results = {}
    for name in policies:
        ledger.reserve(
            "policy_page_eval", len(cases), POLICY_CAP,
            reason=f"{tag or role}:L1:W0:{name}",
            metadata={"policy": name, "role": role, "layer": "L1",
                      "pages": len(cases), "seed": seed})
        rows = evaluator.score_records(registry[name], cases, "W0", seed=seed)
        for row in rows:
            row["policy"] = name
        summary = evaluator.summarize(rows)
        summary.update({
            "policy": name, "world": "W0", "split": role, "layer": "L1",
            "policy_size": source_bytes(name),
            "rows_private": f"evaluations/{tag or role}/L1__{name}.jsonl",
            "evaluated_utc": datetime.now(timezone.utc).isoformat(),
            "seed": seed,
        })
        if write:
            _write_rows(state / summary["rows_private"], rows)
            write_json(state / "evaluations" / (tag or role) /
                       f"L1__{name}.summary.json", summary)
        results[f"L1:{name}"] = summary
    return results


def run_real_l2(*, role, policies, state=None, tag=None, seed=20270116, write=True):
    state = Path(state or state_dir())
    cases, unavailable = realdata.real_l2_cases(role, state_dir=state)
    ledger = BudgetLedger(state / "budget.jsonl")
    registry = policy_map()
    results = {}
    for name in policies:
        ledger.reserve(
            "policy_page_eval", len(cases), POLICY_CAP,
            reason=f"{tag or role}:L2:W0:{name}",
            metadata={"policy": name, "role": role, "layer": "L2",
                      "pages": len(cases), "seed": seed})
        teacher = name == "T"
        policy = None if teacher else registry[name]
        rows = evaluator.score_l2(policy, cases, "W0", seed=seed, teacher=teacher)
        for row in rows:
            row["policy"] = name
        summary = evaluator.summarize(rows)
        summary.update({
            "policy": name, "world": "W0", "split": role, "layer": "L2",
            "unavailable_pages": len(unavailable),
            "unavailable_reasons": {
                reason: sum(item["reason"] == reason for item in unavailable)
                for reason in sorted({item["reason"] for item in unavailable})
            },
            "policy_size": source_bytes(name) if not teacher else {
                "files": 0, "bytes": 0, "note": "T is frozen teacher order, not a deployable program"},
            "rows_private": f"evaluations/{tag or role}/L2__{name}.jsonl",
            "evaluated_utc": datetime.now(timezone.utc).isoformat(),
            "seed": seed,
        })
        if write:
            _write_rows(state / summary["rows_private"], rows)
            write_json(state / "evaluations" / (tag or role) /
                       f"L2__{name}.summary.json", summary)
        results[f"L2:{name}"] = summary
    return results


def run(args):
    state = Path(args.state_dir) if getattr(args, "state_dir", None) else state_dir()
    policies = [name.strip() for name in args.policies.split(",") if name.strip()]
    if args.dataset == "synthetic":
        worlds = [name.strip() for name in args.worlds.split(",") if name.strip()]
        result = run_synthetic(
            split=args.split, worlds=worlds, policies=policies,
            limit=args.limit, state=state, tag=args.tag, seed=args.seed)
    elif args.dataset == "real":
        layers = [name.strip() for name in args.layer.split(",") if name.strip()]
        result = {}
        if "L1" in layers:
            result.update(run_real_l1(role=args.role, policies=policies,
                                      state=state, tag=args.tag, seed=args.seed))
        if "L2" in layers:
            result.update(run_real_l2(role=args.role, policies=policies,
                                      state=state, tag=args.tag, seed=args.seed))
    else:
        raise ValueError("dataset must be synthetic or real")
    print(json.dumps({"command": "benchmark", "result": {
        name: {key: value for key, value in summary.items()
               if key in ("pages", "valid_pages", "invalid_pages", "em", "order_edit",
                          "pairwise_accuracy", "successor_f1", "kendall_tau",
                          "cross_column_jump_error", "unavailable_pages",
                          "unmatched_candidates", "unmatched_gt",
                          "full_comparable_pages", "partial_match_pages",
                          "cpu_ms", "policy_size")}
        for name, summary in result.items()
    }}, ensure_ascii=False, sort_keys=True)[:4000])
    return 0
