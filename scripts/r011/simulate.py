"""Generate the R011 synthetic worlds through the non-refundable budget ledger."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
import gzip
import json
from pathlib import Path

from heuristicdoc.reading_order import simulator
from heuristicdoc.reading_order.ledger import BudgetLedger, sha256_file
from .common import state_dir, write_json


GENERATION_CAP = 30000
SPLIT_PLAN = {
    "synthetic_dev": (10000, 400),
    "synthetic_regression": (2000, 100),
    "synthetic_holdout": (5000, 100),
    "synthetic_stress": (2000, 0),
}
FAULT_CYCLE = [
    "bbox_jitter", "height_variation", "missing_box", "duplicate_box",
    "split_box", "merge_box", "misclassified_type", "insert_region",
    "local_rotation", "narrow_gap", "geometry_conflict", "title_offset",
]


def generate_split(split, attempts, *, state=None, seed=20270112, w2_count=0,
                   force=False):
    state = Path(state or state_dir())
    out_dir = state / "synthetic" / split
    out_path = out_dir / "manifest.jsonl.gz"
    if out_path.is_file() and not force:
        summary = __import__("json").loads(
            (out_dir / "summary.json").read_text("utf-8-sig"))
        return summary
    ledger = BudgetLedger(state / "budget.jsonl")
    reservation = ledger.reserve(
        "synthetic_generation", attempts, GENERATION_CAP,
        reason="generate " + split,
        metadata={"split": split, "seed": seed, "attempts": attempts,
                  "w2_count": w2_count})
    out_dir.mkdir(parents=True, exist_ok=True)
    failures = []
    families = Counter()
    regions = []
    w2_pages = 0
    with gzip.open(out_path, "wt", encoding="utf-8", newline="\n") as handle:
        for index in range(attempts):
            try:
                faults = []
                if split == "synthetic_stress":
                    faults = [FAULT_CYCLE[index % len(FAULT_CYCLE)]]
                record = simulator.generate_page(
                    index, split, seed,
                    faults=faults, w2=(index < w2_count))
                families[record["template_family"]] += 1
                regions.append(len(record["candidate_regions"]))
                w2_pages += int("W2" in record["world_variants"])
                handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
            except Exception as exc:
                failures.append({
                    "attempt_index": index, "error": type(exc).__name__,
                    "message": str(exc)[:300],
                })
    summary = {
        "schema": "hd.r011.synthetic.summary.v1",
        "split": split, "seed": seed, "attempts": attempts,
        "generated": attempts - len(failures), "failures": len(failures),
        "failure_examples": failures[:20],
        "unique_logical_pages": attempts - len(failures),
        "w2_variant_pages": w2_pages,
        "world_variants": {"W0": attempts - len(failures),
                           "W1": attempts - len(failures), "W2": w2_pages},
        "regions_total": sum(regions), "regions_min": min(regions) if regions else None,
        "regions_max": max(regions) if regions else None,
        "unique_template_families": len(families),
        "template_families": dict(sorted(families.items())),
        "budget_reservation": reservation,
        "manifest_sha256": sha256_file(out_path),
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "source_code_sha": __import__("hashlib").sha256(
            Path(__import__("heuristicdoc.reading_order.simulator", fromlist=["x"]).__file__)
            .read_bytes()).hexdigest(),
    }
    write_json(out_dir / "summary.json", summary)
    write_json(out_dir / "failures.json", {
        "split": split, "attempts": attempts, "failures": failures,
    })
    return summary


def generate_ambiguity(*, state=None):
    state = Path(state or state_dir())
    out_dir = state / "synthetic" / "synthetic_ambiguity"
    out_path = out_dir / "manifest.jsonl.gz"
    if out_path.is_file():
        return __import__("json").loads((out_dir / "summary.json").read_text("utf-8-sig"))
    pairs = simulator.ambiguity_pairs(count=10)
    ledger = BudgetLedger(state / "budget.jsonl")
    reservation = ledger.reserve(
        "synthetic_generation", len(pairs), GENERATION_CAP,
        reason="generate ambiguity pairs",
        metadata={"split": "synthetic_ambiguity", "pages": len(pairs)})
    out_dir.mkdir(parents=True, exist_ok=True)
    with gzip.open(out_path, "wt", encoding="utf-8", newline="\n") as handle:
        for record in pairs:
            handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
    summary = {
        "schema": "hd.r011.synthetic.summary.v1",
        "split": "synthetic_ambiguity", "attempts": len(pairs),
        "generated": len(pairs), "failures": 0,
        "unique_logical_pages": len(pairs), "pairs": len(pairs) // 2,
        "world_variants": {"W0": len(pairs), "W1": len(pairs), "W2": len(pairs)},
        "unique_template_families": len({r["template_family"] for r in pairs}),
        "budget_reservation": reservation, "manifest_sha256": sha256_file(out_path),
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "indistinguishable_definition": "same W0/W1/W2 observation and different legal GT order",
    }
    write_json(out_dir / "summary.json", summary)
    return summary


def load_records(split, *, state=None, limit=None):
    state = Path(state or state_dir())
    path = state / "synthetic" / split / "manifest.jsonl.gz"
    with gzip.open(path, "rt", encoding="utf-8") as handle:
        for index, line in enumerate(handle):
            if limit is not None and index >= limit:
                break
            yield json.loads(line)


def run_all(*, state=None, force=False):
    summaries = []
    for split, (attempts, w2) in SPLIT_PLAN.items():
        summaries.append(generate_split(
            split, attempts, state=state, w2_count=w2, force=force))
    summaries.append(generate_ambiguity(state=state))
    return summaries
