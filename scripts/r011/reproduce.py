"""Reproduce a fixed-seed synthetic subset and hash the generated worlds."""
from __future__ import annotations

import gzip
import json
from pathlib import Path

from heuristicdoc.reading_order import evaluator, simulator
from heuristicdoc.reading_order.ledger import BudgetLedger
from . import common
from .common import write_json
from .simulate import FAULT_CYCLE


SEED = 20270112
POLICIES = ("r0", "r1", "r2_variant", "candidate_a", "candidate_b",
            "candidate_c", "candidate_d")


def _sealed_first(state, split, count):
    path = Path(state) / "synthetic" / split / "manifest.jsonl.gz"
    if not path.is_file():
        return None
    values = []
    with gzip.open(path, "rt", encoding="utf-8") as handle:
        for index, line in enumerate(handle):
            if index >= count:
                break
            values.append(json.loads(line))
    return values


def run(args):
    state = Path(args.state_dir) if getattr(args, "state_dir", None) else common.state_dir()
    ledger = BudgetLedger(state / "budget.jsonl")
    generated = {}
    generated_records = []
    for split, count, w2_count in (
        ("synthetic_dev", 5, 400), ("synthetic_regression", 2, 100),
        ("synthetic_holdout", 2, 100),
    ):
        records = [simulator.generate_page(
            index, split, SEED, w2=(index < w2_count)) for index in range(count)]
        generated[split] = records
        generated_records.extend(records)
    stress = [simulator.generate_page(
        index, "synthetic_stress", SEED, faults=[FAULT_CYCLE[index % len(FAULT_CYCLE)]],
        w2=False) for index in range(3)]
    generated["synthetic_stress"] = stress
    generated_records.extend(stress)
    ambiguity = simulator.ambiguity_pairs(seed=SEED, count=2)
    generated["synthetic_ambiguity"] = ambiguity
    generated_records.extend(ambiguity)
    generation_attempts = len(generated_records)
    reserve = ledger.reserve(
        "synthetic_generation", generation_attempts, 30000,
        reason="E_reproduce synthetic fixture regeneration",
        metadata={"split_counts": {key: len(value) for key, value in generated.items()},
                  "seed": SEED})
    sealed_checks = {}
    for split, records in generated.items():
        sealed = _sealed_first(state, split, len(records))
        if sealed is None:
            sealed_checks[split] = {"sealed_available": False}
            continue
        expected = [common.sha256_json(record) for record in sealed]
        actual = [common.sha256_json(record) for record in records]
        sealed_checks[split] = {
            "sealed_available": True, "pages_compared": len(records),
            "all_hashes_match": expected == actual,
            "expected_sha256": expected, "actual_sha256": actual,
        }
    dev_records = generated["synthetic_dev"]
    registry = common.policy_map()
    ledger.reserve(
        "policy_page_eval", len(POLICIES) * len(dev_records) * 2, 400000,
        reason="E_reproduce fixed-seed synthetic subset evaluation",
        metadata={"policies": list(POLICIES), "pages": len(dev_records),
                  "worlds": ["W0", "W1"], "seed": 20270116})
    metrics = {}
    for name in POLICIES:
        metrics[name] = {}
        for world in ("W0", "W1"):
            rows = evaluator.score_records(
                registry[name], dev_records, world, seed=20270116,
                include_predictions=False)
            summary = evaluator.summarize(rows)
            metrics[name][world] = {
                "pages": summary.get("pages"), "em": summary.get("em"),
                "order_edit": summary.get("order_edit"),
                "pairwise_accuracy": summary.get("pairwise_accuracy"),
                "successor_f1": summary.get("successor_f1"),
            }
    record_hashes = {
        split: [common.sha256_json(record) for record in records]
        for split, records in generated.items()
    }
    payload = {
        "schema": "hd.r011.reproduce.synthetic.v1", "seed": SEED,
        "scope": "fixed-seed synthetic subset only; no real data, no model, no network",
        "generation_attempts": generation_attempts,
        "generated_record_hashes": record_hashes,
        "sealed_match": sealed_checks,
        "evaluated_split": "synthetic_dev",
        "evaluated_pages": len(dev_records), "worlds": ["W0", "W1"],
        "policies": metrics,
        "budget": ledger.summary(),
        "model_calls_new": 0,
    }
    if getattr(args, "output", None):
        write_json(args.output, payload)
    print(json.dumps({
        "command": "reproduce", "synthetic": True,
        "generation_attempts": generation_attempts,
        "sealed_match_all": all(
            item.get("all_hashes_match", True) for item in sealed_checks.values()),
        "policies": {name: {world: {"em": values["em"], "order_edit": values["order_edit"]}
                            for world, values in worlds.items()}
                     for name, worlds in metrics.items()},
        "output": str(args.output) if getattr(args, "output", None) else None,
        "budget": ledger.summary(),
    }, ensure_ascii=False, sort_keys=True)[:10000])
    return 0
