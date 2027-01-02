"""Agent-driven R011 heuristic-learning loop.

The CLI prepares locked failure evidence, reserves evaluation budget, scores
the committed policy on fixed synthetic development inputs, performs the
same-batch parent/child comparison, runs the pre-declared comprehensive
regression split on every promotion, and appends an immutable trial record.
It never calls a model or reads Synthetic-Holdout/Real-Audit quality.
"""
from __future__ import annotations

from collections import Counter, defaultdict
import hashlib
import importlib
import json
import math
from pathlib import Path
import shutil
import statistics
import subprocess
import time

import psutil

from heuristicdoc.reading_order import evaluator, failure_mining
from heuristicdoc.reading_order.ledger import BudgetLedger, TrialLedger
from . import common, simulate


ROUTES = {"A": "candidate_a", "B": "candidate_b", "C": "candidate_c", "D": "candidate_d"}
POLICY_PATHS = {
    "A": "heuristicdoc/reading_order/policies/candidate_a.py",
    "B": "heuristicdoc/reading_order/policies/candidate_b.py",
    "C": "heuristicdoc/reading_order/policies/candidate_c.py",
    "D": "heuristicdoc/reading_order/policies/candidate_d.py",
}
DEPENDENCY_PATHS = {
    "A": [], "B": [], "C": ["heuristicdoc/reading_order/baselines.py"], "D": [],
}
FAST_SPLIT = "synthetic_dev"
FAST_LIMIT = 1000
REGRESSION_SPLIT = "synthetic_regression"
REGRESSION_LIMIT = 2000
WORLDS = ["W0", "W1"]
SEED = 20270116
POLICY_CAP = 400000
EPS = 1e-12
AGENT_MODEL = "deepseek-flash (DeepSeek Harness); deployment version UNKNOWN"


def _git_text(args):
    completed = subprocess.run(
        ["git", "-C", str(common.ROOT), *args], capture_output=True, text=True,
        encoding="utf-8", errors="replace", check=True,
    )
    return completed.stdout


def _head():
    return common.git("rev-parse", "HEAD")


def _require_clean():
    dirty = _git_text(["status", "--porcelain"]).strip()
    if dirty:
        raise RuntimeError("R011 loop requires a clean committed tree: " + dirty[:400])


def _loop_root(state):
    return Path(state) / "loop"


def _state_path(state):
    return _loop_root(state) / "state.json"


def _pending_path(state):
    return _loop_root(state) / "pending_trial.json"


def _trial_dir(state, trial_id):
    return _loop_root(state) / "trials" / trial_id


def _rel(state, path):
    return Path(path).resolve().relative_to(Path(state).resolve()).as_posix()


def _write_rows(path, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def _read_rows(path):
    return [json.loads(line) for line in Path(path).read_text("utf-8-sig").splitlines()
            if line.strip()]


def _policy_source_info(route):
    files = [common.ROOT / POLICY_PATHS[route]] + [
        common.ROOT / item for item in DEPENDENCY_PATHS[route]
    ]
    hashes, bytes_total, lines = {}, 0, 0
    for path in files:
        if not path.is_file():
            raise FileNotFoundError("missing policy source " + str(path))
        relative = str(path.relative_to(common.ROOT)).replace("\\", "/")
        hashes[relative] = common.sha256_file(path)
        bytes_total += path.stat().st_size
        lines += sum(1 for line in path.read_text("utf-8-sig").splitlines()
                     if line.strip() and not line.lstrip().startswith("#"))
    return {
        "files": len(files), "bytes": bytes_total,
        "nonempty_noncomment_lines": lines, "hashes": hashes,
        "dependencies": list(DEPENDENCY_PATHS[route]), "auxiliary_bytes": 0,
    }


def _source_info_at(route, sha):
    files = [POLICY_PATHS[route]] + DEPENDENCY_PATHS[route]
    bytes_total, lines = 0, 0
    for relative in files:
        content = _git_text(["show", f"{sha}:{relative}"])
        bytes_total += len(content.encode("utf-8"))
        lines += sum(1 for line in content.splitlines()
                     if line.strip() and not line.lstrip().startswith("#"))
    return {"bytes": bytes_total, "nonempty_noncomment_lines": lines, "code_sha": sha}


def _policy_callable(route):
    module = importlib.import_module(
        "heuristicdoc.reading_order.policies." + ROUTES[route])
    return module.predict_order


def _family_equal(rows):
    groups = defaultdict(list)
    for row in rows:
        if row.get("order_edit") is None:
            continue
        family = row.get("template_family") or "UNKNOWN"
        groups[str(family)].append(float(row["order_edit"]))
    means = {family: sum(values) / len(values)
             for family, values in groups.items() if values}
    macro = sum(means.values()) / len(means) if means else None
    return {"families": len(means), "family_order_edit": dict(sorted(means.items())),
            "macro_order_edit": macro}


def _quantile(values, q):
    values = sorted(float(value) for value in values)
    if not values:
        return None
    position = (len(values) - 1) * q
    low, high = int(position), min(len(values) - 1, int(position) + 1)
    return values[low] + (values[high] - values[low]) * (position - low)


def _primary_metrics(rows):
    worlds = {}
    for world in sorted({row.get("world") for row in rows}):
        selected = [row for row in rows if row.get("world") == world]
        summary = evaluator.summarize(selected)
        family = _family_equal(selected)
        worlds[world] = {
            "pages": summary.get("pages"), "valid_pages": summary.get("valid_pages"),
            "invalid_pages": summary.get("invalid_pages"), "em": summary.get("em"),
            "order_edit": summary.get("order_edit"),
            "pairwise_accuracy": summary.get("pairwise_accuracy"),
            "successor_f1": summary.get("successor_f1"),
            "kendall_tau": summary.get("kendall_tau"),
            "cross_column_jump_error": summary.get("cross_column_jump_error"),
            "cpu_ms": summary.get("cpu_ms"),
            "family_equal": family,
        }
    world_primary = [item["family_equal"]["macro_order_edit"]
                     for item in worlds.values()
                     if item["family_equal"]["macro_order_edit"] is not None]
    ems = [item["em"] for item in worlds.values() if item["em"] is not None]
    cpus = [float(row.get("cpu_ms", 0.0)) for row in rows]
    return {
        "worlds": worlds,
        "primary_order_edit": (sum(world_primary) / len(world_primary)
                               if world_primary else None),
        "em_macro": (sum(ems) / len(ems) if ems else None),
        "cpu_ms_p95": _quantile(cpus, .95),
    }


def _input_manifest_sha(state, split, worlds, records):
    summary_path = Path(state) / "synthetic" / split / "summary.json"
    generation_manifest = (common.read_json(summary_path).get("manifest_sha256")
                           if summary_path.is_file() else None)
    return common.sha256_json({
        "split": split, "seed": SEED, "worlds": list(worlds),
        "records": len(records),
        "generation_manifest_sha256": generation_manifest,
        "sample_keys_sha256": common.sha256_json([record["sample_key"] for record in records]),
    })


def _load_records(state, split, limit):
    if split not in ("synthetic_dev", "synthetic_regression"):
        raise ValueError("R011 C/dev loop is not allowed to read split " + str(split))
    records = list(simulate.load_records(split, state=state, limit=limit))
    if not records:
        raise RuntimeError("no synthetic records for " + split)
    return records


def _probe_records(state, definition):
    if definition.get("split") != FAST_SPLIT:
        raise ValueError("a C residual probe may only use synthetic_dev")
    keys = list(definition.get("page_keys") or [])
    if not keys or len(keys) != len(set(keys)):
        raise ValueError("probe page keys must be nonempty and unique")
    available = {record["sample_key"]: record
                 for record in _load_records(state, FAST_SPLIT, 10000)}
    missing = [key for key in keys if key not in available]
    if missing:
        raise ValueError("probe pages not found in synthetic_dev: " + ", ".join(missing))
    return [available[key] for key in keys]


def _evaluate_probe_parent(state, ledger, route, records, dest_path, *, trial_id):
    """Seal parent predictions on the locked residual-probe pages before edits."""
    policy = _policy_callable(route)
    rows, reservations = [], []
    family_map = {record["sample_key"]: record.get("template_family") for record in records}
    for world in WORLDS:
        usable = [record for record in records
                  if world in record.get("world_variants", [])]
        reservation = ledger.reserve(
            "policy_page_eval", len(usable), POLICY_CAP,
            reason=f"C_probe_parent:{world}:{ROUTES[route]}",
            metadata={
                "policy": ROUTES[route], "route": route, "split": FAST_SPLIT,
                "world": world, "pages": len(usable), "seed": SEED,
                "trial_id": trial_id, "probe_parent": True, "code_sha": _head(),
            })
        reservations.append(reservation)
        scored = evaluator.score_records(
            policy, usable, world, seed=SEED, include_predictions=True)
        for row in scored:
            row["policy"] = ROUTES[route]
            row["template_family"] = row.get("template_family") or family_map.get(row["page_key"])
        rows.extend(scored)
    _write_rows(dest_path, rows)
    return rows, reservations


def _ensure_rows(state, ledger, dest_dir, route, records, worlds, split, *,
                 include_predictions=True, trial_id=None, tag=None):
    policy_name = ROUTES[route]
    policy = _policy_callable(route)
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    input_sha = _input_manifest_sha(state, split, worlds, records)
    family_map = {record["sample_key"]: record.get("template_family") for record in records}
    reservations, summaries = [], {}
    for world in worlds:
        rows_path = dest_dir / f"{world}.jsonl"
        summary_path = dest_dir / f"{world}.summary.json"
        if rows_path.is_file() and summary_path.is_file():
            cached = common.read_json(summary_path)
            if (cached.get("policy_size", {}).get("hashes")
                    != _policy_source_info(route)["hashes"]
                    or cached.get("input_manifest_sha256") != input_sha):
                raise RuntimeError(
                    "cached rows provenance does not match current policy/input: "
                    + str(summary_path))
            summaries[world] = cached
            continue
        usable = [record for record in records
                  if world in record.get("world_variants", [])]
        if not usable:
            raise RuntimeError(f"{split}/{world} has no usable pages")
        reservation = ledger.reserve(
            "policy_page_eval", len(usable), POLICY_CAP,
            reason=f"{(tag or 'C')}:{split}:{world}:{policy_name}",
            metadata={
                "policy": policy_name, "route": route, "split": split, "world": world,
                "pages": len(usable), "seed": SEED, "trial_id": trial_id,
                "code_sha": _head(), "input_manifest_sha256": input_sha,
            })
        reservations.append(reservation)
        rows = evaluator.score_records(
            policy, usable, world, seed=SEED, include_predictions=include_predictions)
        for row in rows:
            row["policy"] = policy_name
            row["template_family"] = row.get("template_family") or family_map.get(row["page_key"])
        summary = evaluator.summarize(rows)
        summary.update({
            "policy": policy_name, "world": world, "split": split, "seed": SEED,
            "evaluated_utc": common.utc_now(), "code_sha": _head(),
            "input_manifest_sha256": input_sha,
            "policy_size": _policy_source_info(route),
            "rows_private": _rel(state, rows_path),
        })
        _write_rows(rows_path, rows)
        common.write_json(summary_path, summary)
        summaries[world] = summary
    all_rows = []
    for world in worlds:
        all_rows.extend(_read_rows(dest_dir / f"{world}.jsonl"))
    return {
        "rows": all_rows, "summaries": summaries, "reservations": reservations,
        "dest_dir": dest_dir, "input_manifest_sha256": input_sha,
    }


def _baseline_dir(state, code_sha, policy_name, split_kind):
    return _loop_root(state) / "baselines" / code_sha / policy_name / split_kind


def _parent_rows(state, route_state, split_kind):
    if route_state.get("best_trial_id"):
        trial_id = route_state["best_trial_id"]
        rows_dir = _trial_dir(state, trial_id) / split_kind
        source = {"kind": "accepted_trial", "trial_id": trial_id,
                  "code_sha": route_state["best_code_sha"]}
    else:
        rows_dir = _baseline_dir(
            state, route_state["initial_code_sha"], route_state["policy"], split_kind)
        source = {"kind": "route_initial", "code_sha": route_state["initial_code_sha"]}
    if not rows_dir.is_dir():
        raise RuntimeError(f"missing parent rows for {split_kind}: {rows_dir}")
    rows = []
    for world in WORLDS:
        path = rows_dir / f"{world}.jsonl"
        if not path.is_file():
            raise RuntimeError("missing parent rows " + str(path))
        rows.extend(_read_rows(path))
    return rows, source, rows_dir


def _row_keys(rows):
    return {(row.get("world"), row.get("page_key")) for row in rows}


def _paired_stats(parent_rows, child_rows):
    parent = {(row["world"], row["page_key"]): row for row in parent_rows}
    child = {(row["world"], row["page_key"]): row for row in child_rows}
    if set(parent) != set(child):
        raise RuntimeError("paired rows do not share the same page set")
    fixed = lost = persistent_errors = persistent_correct = severe_lost = 0
    baseline_correct = 0
    by_world = defaultdict(lambda: {"fixed": 0, "lost": 0,
                                    "persistent_errors": 0, "persistent_correct": 0})
    for key in sorted(parent):
        before, after = parent[key], child[key]
        before_em = int(before.get("exact_match") or 0)
        after_em = int(after.get("exact_match") or 0)
        before_oe = float(before.get("order_edit") or 0.0)
        after_oe = float(after.get("order_edit") or 0.0)
        if before_em:
            baseline_correct += 1
        if not before_em and after_em:
            fixed += 1
            by_world[key[0]]["fixed"] += 1
        elif before_em and not after_em:
            lost += 1
            by_world[key[0]]["lost"] += 1
        elif not before_em and not after_em:
            persistent_errors += 1
            by_world[key[0]]["persistent_errors"] += 1
        else:
            persistent_correct += 1
            by_world[key[0]]["persistent_correct"] += 1
        if before_em and after_oe > before_oe + 0.25:
            severe_lost += 1
    return {
        "pairs": len(parent), "fixed": fixed, "lost": lost,
        "persistent_errors": persistent_errors,
        "persistent_correct": persistent_correct,
        "severe_lost": severe_lost,
        "regression_rate": (lost / baseline_correct) if baseline_correct else None,
        "by_world": {world: dict(values) for world, values in sorted(by_world.items())},
    }


def _predictions_equal(parent_rows, child_rows):
    parent = {(row["world"], row["page_key"]): row for row in parent_rows}
    child = {(row["world"], row["page_key"]): row for row in child_rows}
    if set(parent) != set(child):
        return False
    return all(parent[key].get("prediction") == child[key].get("prediction")
               for key in parent)


def _new_state(head):
    return {
        "schema": "hd.r011.loop_state.v1", "created_utc": common.utc_now(),
        "context": "SHARED_CONTEXT", "current_route": None,
        "initial_head_sha": head,
        "routes": {
            route: {
                "policy": policy_name, "initial_code_sha": head,
                "best_code_sha": head, "best_trial_id": None,
                "best_primary_fast": None, "best_primary_regression": None,
                "best_policy_hashes": _policy_source_info(route)["hashes"],
                "trials": [], "status": "not_started",
            }
            for route, policy_name in ROUTES.items()
        },
        "updated_utc": common.utc_now(),
    }


def _load_state(state):
    path = _state_path(state)
    if not path.is_file():
        raise RuntimeError("loop state missing; run loop init first")
    return common.read_json(path)


def _save_state(state, value):
    value["updated_utc"] = common.utc_now()
    common.write_json(_state_path(state), value)


def _validate_policy_equals_best(state, route_state):
    current = _policy_source_info(
        next(route for route in ROUTES if ROUTES[route] == route_state["policy"])
    )
    expected = route_state.get("best_policy_hashes")
    if expected is not None and current["hashes"] != expected:
        raise RuntimeError(
            "current policy files do not match the route best; restore the best "
            "commit before the next trial. expected=" + json.dumps(expected, sort_keys=True)
            + " current=" + json.dumps(current["hashes"], sort_keys=True)
        )
    return current


def _route_from_policy(policy_name):
    return next(route for route, value in ROUTES.items() if value == policy_name)


def _policy_diff(route, before, after):
    paths = [POLICY_PATHS[route]] + DEPENDENCY_PATHS[route]
    diff = _git_text(["diff", before, after, "--", *paths])
    return diff


def _load_pending(state):
    path = _pending_path(state)
    return common.read_json(path) if path.is_file() else None


def _write_pending(state, value):
    common.write_json(_pending_path(state), value)


def _pending_public(state, pending, path):
    result = dict(pending)
    result["pending_trial_path"] = str(path)
    result["budget"] = BudgetLedger(Path(state) / "budget.jsonl").summary()
    result["head_sha"] = _head()
    return result


def run_init(args):
    state = Path(args.state_dir) if getattr(args, "state_dir", None) else common.state_dir()
    state.mkdir(parents=True, exist_ok=True)
    _require_clean()
    head = _head()
    if _state_path(state).is_file():
        state_data = _load_state(state)
    else:
        state_data = _new_state(head)
        _save_state(state, state_data)
    ledger = BudgetLedger(state / "budget.jsonl")
    jobs = [("fast", FAST_SPLIT, FAST_LIMIT), ("regression", REGRESSION_SPLIT, REGRESSION_LIMIT)]
    datasets = {kind: _load_records(state, split, limit) for kind, split, limit in jobs}
    output = {}
    for route, route_state in state_data["routes"].items():
        _validate_policy_equals_best(state, route_state)
        output[route] = {}
        for kind, split, limit in jobs:
            result = _ensure_rows(
                state, ledger,
                _baseline_dir(state, route_state["initial_code_sha"], route_state["policy"], kind),
                route, datasets[kind], WORLDS, split, include_predictions=True,
                tag="C_initial_baseline")
            metrics = _primary_metrics(result["rows"])
            output[route][kind] = {
                "primary_order_edit": metrics["primary_order_edit"],
                "em_macro": metrics["em_macro"],
                "worlds": {
                    world: {
                        "em": value["em"], "order_edit": value["order_edit"],
                        "family_equal_macro": value["family_equal"]["macro_order_edit"],
                    }
                    for world, value in metrics["worlds"].items()
                },
                "rows": len(result["rows"]),
                "budget_reservations": result["reservations"],
            }
        route_state["initial_metrics_fast"] = output[route]["fast"]
        route_state["initial_metrics_regression"] = output[route]["regression"]
    _save_state(state, state_data)
    summary = BudgetLedger(state / "budget.jsonl").summary()
    print(json.dumps({
        "command": "loop.init", "head_sha": head, "routes": output,
        "budget": summary, "loops": "/".join(ROUTES),
    }, ensure_ascii=False, sort_keys=True))
    return 0


def run_next(args):
    state = Path(args.state_dir) if getattr(args, "state_dir", None) else common.state_dir()
    state_data = _load_state(state)
    route = getattr(args, "route", None) or state_data.get("current_route")
    if route not in ROUTES:
        raise ValueError("loop next requires --route A/B/C/D or an initialized current route")
    _require_clean()
    route_state = state_data["routes"][route]
    pending = _load_pending(state)
    if pending and pending.get("status") in ("awaiting_agent", "evaluated"):
        output = _pending_public(state, pending, _pending_path(state))
        output["command"] = "loop.next.existing"
        print(json.dumps(output, ensure_ascii=False, sort_keys=True))
        return 0
    _validate_policy_equals_best(state, route_state)
    state_data["current_route"] = route
    route_state["status"] = "in_progress"
    sequence = len(route_state["trials"]) + 1
    trial_id = f"C-{route}-{sequence:03d}"
    existing_ids = {row.get("trial_id") for row in
                    (TrialLedger(state / "trials.jsonl").entries()
                     if (state / "trials.jsonl").is_file() else [])}
    while trial_id in existing_ids or _trial_dir(state, trial_id).exists():
        sequence += 1
        trial_id = f"C-{route}-{sequence:03d}"
    probe_name = getattr(args, "probe", None)
    probe_definition = None
    probe_page_keys = None
    parent_probe_path = None
    probe_reservations = []
    ledger = BudgetLedger(state / "budget.jsonl")
    if probe_name:
        definition_path = _loop_root(state) / "probe_defs" / (probe_name + ".json")
        if not definition_path.is_file():
            raise FileNotFoundError("probe definition missing: " + str(definition_path))
        probe_definition = common.read_json(definition_path)
        if probe_definition.get("split") != FAST_SPLIT:
            raise ValueError("probe definition must use synthetic_dev")
        records = _probe_records(state, probe_definition)
        trial_dir = _trial_dir(state, trial_id)
        trial_dir.mkdir(parents=True, exist_ok=True)
        parent_probe_path = trial_dir / "parent_probe.jsonl"
        parent_rows, probe_reservations = _evaluate_probe_parent(
            state, ledger, route, records, parent_probe_path, trial_id=trial_id)
        parent_source = {
            "kind": "dev_residual_probe", "probe_name": probe_name,
            "code_sha": route_state["best_code_sha"],
        }
        parent_dir = parent_probe_path
        probe_page_keys = [record["sample_key"] for record in records]
        evaluation_kind = "dev_residual_probe"
    else:
        records = _load_records(state, FAST_SPLIT, FAST_LIMIT)
        parent_rows, parent_source, parent_dir = _parent_rows(state, route_state, "fast")
        evaluation_kind = "fixed_fast_set"
    records_by_key = {record["sample_key"]: record for record in records}
    parent_metrics = _primary_metrics(parent_rows)
    failure_summary = failure_mining.summarize_failures(parent_rows, records_by_key)
    evidence = failure_mining.lock_failure_evidence(parent_rows, records_by_key)
    input_dir = _loop_root(state) / "trial_inputs" / trial_id
    input_dir.mkdir(parents=True, exist_ok=True)
    evidence_path = input_dir / "failure_evidence.json"
    common.write_json(evidence_path, evidence)
    pending = {
        "schema": "hd.r011.pending_trial.v1", "trial_id": trial_id, "route": route,
        "policy_name": ROUTES[route], "stage": "C_synthetic_learning",
        "parent_trial_id": route_state.get("best_trial_id"),
        "parent_source": parent_source,
        "code_before_sha": route_state["best_code_sha"],
        "created_utc": common.utc_now(), "status": "awaiting_agent",
        "split": FAST_SPLIT, "worlds": list(WORLDS), "limit": len(records), "seed": SEED,
        "evaluation_kind": evaluation_kind, "probe_name": probe_name,
        "probe_page_keys": probe_page_keys, "probe_definition": probe_definition,
        "parent_probe_rows_relative": (_rel(state, parent_probe_path)
                                       if parent_probe_path is not None else None),
        "parent_probe_budget_reservations": probe_reservations,
        "input_manifest_sha256": _input_manifest_sha(state, FAST_SPLIT, WORLDS, records),
        "failure_evidence_sha": common.sha256_json(evidence),
        "failure_evidence_relative": _rel(state, evidence_path),
        "parent_metrics": parent_metrics, "failure_summary": failure_summary,
        "source_or_template_counts": dict(sorted(Counter(
            record.get("template_family") for record in records).items())),
        "required_fields": [
            "observed_failure", "similar_success", "hypothesis",
            "minimal_discriminating_test", "expected_behavior", "change_type",
        ],
        "observed_failure": "", "similar_success": "", "hypothesis": "",
        "minimal_discriminating_test": "", "expected_behavior": "",
        "change_type": "", "next_hypothesis": "", "agent_notes": "",
    }
    _write_pending(state, pending)
    _save_state(state, state_data)
    output = _pending_public(state, pending, _pending_path(state))
    output["command"] = "loop.next"
    output["parent_rows"] = _rel(state, parent_dir)
    print(json.dumps(output, ensure_ascii=False, sort_keys=True))
    return 0


def _validate_pending_fields(pending):
    required = pending.get("required_fields") or []
    missing = [field for field in required
               if not str(pending.get(field, "")).strip()]
    if missing:
        raise ValueError("pending trial fields missing: " + ", ".join(missing))
    if pending["change_type"] not in TrialLedger.CHANGE_TYPES:
        raise ValueError("invalid change_type")


def _evaluate_pending(state, pending, args=None):
    if pending.get("status") == "compared":
        raise RuntimeError("trial is already compared; run loop next for a new trial")
    if pending.get("status") == "evaluated":
        existing = _trial_dir(state, pending["trial_id"]) / "evaluation.json"
        if existing.is_file():
            print(json.dumps({
                "command": "loop.evaluate", "already_evaluated": True,
                "trial_id": pending["trial_id"],
                "evaluation": common.read_json(existing),
            }, ensure_ascii=False, sort_keys=True))
            return 0
    _validate_pending_fields(pending)
    _require_clean()
    route = pending["route"]
    state_data = _load_state(state)
    route_state = state_data["routes"][route]
    if pending.get("split") != FAST_SPLIT or pending.get("worlds") != WORLDS:
        raise RuntimeError("C loop only evaluates the fixed synthetic_dev fast set")
    current_info = _policy_source_info(route)
    if current_info["hashes"] == route_state.get("best_policy_hashes"):
        raise RuntimeError("current policy is identical to route best; a real policy code change is required")
    code_after = _head()
    if code_after == pending["code_before_sha"]:
        raise RuntimeError("measured commit equals parent code SHA")
    diff = _policy_diff(route, pending["code_before_sha"], code_after)
    if not diff.strip():
        raise RuntimeError("policy diff is empty between parent and measured commits")
    ledger = BudgetLedger(state / "budget.jsonl")
    trial_id = pending["trial_id"]
    trial_dir = _trial_dir(state, trial_id)
    (trial_dir / "fast").mkdir(parents=True, exist_ok=True)
    is_probe = pending.get("evaluation_kind") == "dev_residual_probe"
    if is_probe:
        records = _probe_records(state, {
            "split": FAST_SPLIT, "page_keys": pending.get("probe_page_keys") or []})
        parent_rows = _read_rows(trial_dir / "parent_probe.jsonl")
        parent_source = {
            "kind": "dev_residual_probe", "probe_name": pending.get("probe_name"),
            "code_sha": pending["code_before_sha"],
        }
        parent_dir = trial_dir / "parent_probe.jsonl"
    else:
        records = _load_records(state, FAST_SPLIT, FAST_LIMIT)
        parent_rows, parent_source, parent_dir = _parent_rows(state, route_state, "fast")
    records_by_key = {record["sample_key"]: record for record in records}
    started = time.monotonic()
    result = _ensure_rows(
        state, ledger, trial_dir / "fast", route, records, WORLDS, FAST_SPLIT,
        include_predictions=True, trial_id=trial_id,
        tag=("C_trial_probe" if is_probe else "C_trial_fast"))
    wall_time = time.monotonic() - started
    child_rows = result["rows"]
    if _row_keys(parent_rows) != _row_keys(child_rows):
        raise RuntimeError("fast parent/child page sets differ")
    parent_metrics = _primary_metrics(parent_rows)
    child_metrics = _primary_metrics(child_rows)
    output_sha = common.sha256_json([
        {"world": row.get("world"), "page_key": row.get("page_key"),
         "prediction": row.get("prediction"), "valid": row.get("valid")}
        for row in sorted(child_rows, key=lambda item: (item.get("world"), item.get("page_key")))
    ])
    evaluation = {
        "schema": "hd.r011.loop_evaluation.v1",
        "trial_id": trial_id, "route": route, "policy_name": ROUTES[route],
        "code_before_sha": pending["code_before_sha"], "code_after_sha": code_after,
        "split": FAST_SPLIT, "worlds": list(WORLDS), "limit": len(records), "seed": SEED,
        "evaluation_kind": pending.get("evaluation_kind"),
        "probe_name": pending.get("probe_name"),
        "probe_page_keys": pending.get("probe_page_keys"),
        "input_manifest_sha256": result["input_manifest_sha256"],
        "output_sha256": output_sha,
        "source": _policy_source_info(route),
        "parent_source": parent_source,
        "parent_rows_relative": _rel(state, parent_dir),
        "evaluated_pages": len(child_rows),
        "unique_pages": len({row.get("page_key") for row in child_rows}),
        "parent_metrics": parent_metrics, "child_metrics": child_metrics,
        "paired": _paired_stats(parent_rows, child_rows),
        "child_failure_summary": failure_mining.summarize_failures(
            child_rows, records_by_key),
        "wall_time_seconds": wall_time,
        "cpu_time_ms": sum(float(row.get("cpu_ms", 0.0)) for row in child_rows),
        "peak_rss_bytes": int(psutil.Process().memory_info().rss),
        "budget_reservations": result["reservations"],
        "evaluated_utc": common.utc_now(),
    }
    common.write_json(trial_dir / "evaluation.json", evaluation)
    pending["status"] = "evaluated"
    pending["code_after_sha"] = code_after
    pending["evaluation_relative"] = _rel(state, trial_dir / "evaluation.json")
    _write_pending(state, pending)
    print(json.dumps({
        "command": "loop.evaluate", "trial_id": trial_id, "route": route,
        "code_before_sha": pending["code_before_sha"], "code_after_sha": code_after,
        "parent_primary_order_edit": parent_metrics["primary_order_edit"],
        "child_primary_order_edit": child_metrics["primary_order_edit"],
        "parent_em_macro": parent_metrics["em_macro"],
        "child_em_macro": child_metrics["em_macro"],
        "paired": evaluation["paired"],
        "child_failure_summary": evaluation["child_failure_summary"],
        "budget": ledger.summary(),
        "evaluation": str(trial_dir / "evaluation.json"),
    }, ensure_ascii=False, sort_keys=True))
    return 0


def run_evaluate(args):
    state = Path(args.state_dir) if getattr(args, "state_dir", None) else common.state_dir()
    pending = _load_pending(state)
    if pending is None:
        raise RuntimeError("no pending trial; run loop next and edit the policy first")
    if getattr(args, "trial_id", None) and args.trial_id != pending.get("trial_id"):
        raise RuntimeError("trial id does not match pending trial")
    return _evaluate_pending(state, pending, args)


def run_compare(args):
    state = Path(args.state_dir) if getattr(args, "state_dir", None) else common.state_dir()
    pending = _load_pending(state)
    if pending is None:
        raise RuntimeError("no pending trial; run loop next/evaluate first")
    if getattr(args, "trial_id", None) and args.trial_id != pending.get("trial_id"):
        raise RuntimeError("trial id does not match pending trial")
    if pending.get("status") == "compared":
        decision_path = _trial_dir(state, pending["trial_id"]) / "decision.json"
        print(json.dumps({
            "command": "loop.compare", "already_compared": True,
            "decision": common.read_json(decision_path) if decision_path.is_file() else None,
        }, ensure_ascii=False, sort_keys=True))
        return 0
    if pending.get("status") != "evaluated":
        raise RuntimeError("pending trial is not evaluated")
    _require_clean()
    if _head() != pending.get("code_after_sha"):
        raise RuntimeError("HEAD changed after evaluation; re-run the trial from a clean commit")
    state_data = _load_state(state)
    route = pending["route"]
    route_state = state_data["routes"][route]
    trial_id = pending["trial_id"]
    trial_dir = _trial_dir(state, trial_id)
    evaluation = common.read_json(trial_dir / "evaluation.json")
    child_rows = []
    for world in WORLDS:
        child_rows.extend(_read_rows(trial_dir / "fast" / f"{world}.jsonl"))
    is_probe = pending.get("evaluation_kind") == "dev_residual_probe"
    if is_probe:
        parent_rows = _read_rows(trial_dir / "parent_probe.jsonl")
        parent_source = {
            "kind": "dev_residual_probe", "probe_name": pending.get("probe_name"),
            "code_sha": pending["code_before_sha"],
        }
        parent_dir = trial_dir / "parent_probe.jsonl"
    else:
        parent_rows, parent_source, parent_dir = _parent_rows(state, route_state, "fast")
    if _row_keys(child_rows) != _row_keys(parent_rows):
        raise RuntimeError("paired page sets differ during compare")
    paired = _paired_stats(parent_rows, child_rows)
    child_metrics = _primary_metrics(child_rows)
    parent_metrics = _primary_metrics(parent_rows)
    child_primary = child_metrics["primary_order_edit"]
    parent_primary = parent_metrics["primary_order_edit"]
    change_type = pending["change_type"]
    simplification = change_type == "POLICY_SIMPLIFICATION"
    predictions_identical = _predictions_equal(parent_rows, child_rows)
    parent_source_bytes = _source_info_at(route, route_state["best_code_sha"])["bytes"]
    current_source_bytes = _policy_source_info(route)["bytes"]
    if simplification:
        fast_improved = (
            all(bool(row.get("valid")) for row in child_rows)
            and predictions_identical
            and current_source_bytes < parent_source_bytes
        )
    else:
        fast_improved = (
            child_primary is not None and parent_primary is not None
            and child_primary < parent_primary - EPS
            and all(bool(row.get("valid")) for row in child_rows)
        )
    regression = None
    decision = "REJECT"
    if not fast_improved:
        if simplification:
            reason = (
                "simplification did not preserve every fast-set prediction with all outputs "
                f"valid and a strictly smaller source ({parent_source_bytes}->{current_source_bytes} bytes)"
            )
        else:
            reason = (
                f"fast-set primary Order Edit {child_primary} is not strictly lower than "
                f"parent {parent_primary} (or an invalid output exists)"
            )
    else:
        ledger = BudgetLedger(state / "budget.jsonl")
        (trial_dir / "regression").mkdir(parents=True, exist_ok=True)
        records = _load_records(state, REGRESSION_SPLIT, REGRESSION_LIMIT)
        started = time.monotonic()
        reg_child = _ensure_rows(
            state, ledger, trial_dir / "regression", route, records, WORLDS,
            REGRESSION_SPLIT, include_predictions=True, trial_id=trial_id,
            tag="C_trial_regression")
        reg_wall = time.monotonic() - started
        reg_parent_rows, reg_parent_source, reg_parent_dir = _parent_rows(
            state, route_state, "regression")
        if _row_keys(reg_parent_rows) != _row_keys(reg_child["rows"]):
            raise RuntimeError("regression parent/child page sets differ")
        child_reg_metrics = _primary_metrics(reg_child["rows"])
        parent_reg_metrics = _primary_metrics(reg_parent_rows)
        reg_paired = _paired_stats(reg_parent_rows, reg_child["rows"])
        regression = {
            "parent_source": reg_parent_source,
            "parent_metrics": parent_reg_metrics, "child_metrics": child_reg_metrics,
            "paired": reg_paired, "wall_time_seconds": reg_wall,
            "cpu_time_ms": sum(float(row.get("cpu_ms", 0.0))
                               for row in reg_child["rows"]),
            "budget_reservations": reg_child["reservations"],
            "input_manifest_sha256": reg_child["input_manifest_sha256"],
        }
        common.write_json(trial_dir / "regression.json", regression)
        child_reg_primary = child_reg_metrics["primary_order_edit"]
        parent_reg_primary = parent_reg_metrics["primary_order_edit"]
        regression_ok = (
            child_reg_primary is not None and parent_reg_primary is not None
            and child_reg_primary <= parent_reg_primary + EPS
            and all(bool(row.get("valid")) for row in reg_child["rows"])
        )
        if simplification:
            regression_ok = (regression_ok and
                             _predictions_equal(reg_parent_rows, reg_child["rows"]))
        if not regression_ok:
            reason = (
                f"fast improved {parent_primary:.6f}->{child_primary:.6f}, but comprehensive "
                f"regression primary {parent_reg_primary}->{child_reg_primary} is worse or invalid"
            )
        else:
            decision = "KEEP"
            if simplification:
                reason = (
                    "simplification preserved identical predictions on fast and comprehensive "
                    f"regression sets; source {parent_source_bytes}->{current_source_bytes} bytes"
                )
            else:
                reason = (
                    f"fast primary {parent_primary:.6f}->{child_primary:.6f}; "
                    f"comprehensive regression primary {parent_reg_primary:.6f}->{child_reg_primary:.6f} "
                    "is non-regressing; all outputs valid"
                )
        eval_patch = {
            "regression": regression,
        }
        evaluation.update(eval_patch)
        common.write_json(trial_dir / "evaluation.json", evaluation)
    diff = _policy_diff(route, pending["code_before_sha"], pending["code_after_sha"])
    (trial_dir / "diff.patch").write_text(diff, encoding="utf-8", newline="\n")
    ledger = TrialLedger(state / "trials.jsonl")
    existing = next((row for row in ledger.entries()
                     if row.get("trial_id") == trial_id), None)
    if existing is not None:
        trial_entry = existing
        decision = existing["decision"]
    else:
        cumulative = BudgetLedger(state / "budget.jsonl").summary().get(
            "policy_page_eval", {}).get("used", 0)
        score_before = {
            "fast": {"primary_order_edit": parent_primary,
                     "em_macro": parent_metrics["em_macro"]},
            "regression": ((regression or {}).get("parent_metrics") or {}).get("primary_order_edit"),
        }
        score_after = {
            "fast": {"primary_order_edit": child_primary,
                     "em_macro": child_metrics["em_macro"]},
            "regression": ((regression or {}).get("child_metrics") or {}).get("primary_order_edit"),
        }
        source = _policy_source_info(route)
        wall_time = float(evaluation.get("wall_time_seconds", 0.0)) + float(
            (regression or {}).get("wall_time_seconds", 0.0))
        cpu_time = (float(evaluation.get("cpu_time_ms", 0.0)) + float(
            (regression or {}).get("cpu_time_ms", 0.0))) / 1000.0
        trial_entry = {
            "trial_id": trial_id,
            "parent_trial_id": pending.get("parent_trial_id"),
            "agent_or_route": f"route-{route}/SHARED_CONTEXT",
            "stage": "C_synthetic_learning",
            "world": ",".join(WORLDS),
            "timestamp_utc": common.utc_now(),
            "policy_name": ROUTES[route],
            "change_type": pending["change_type"],
            "failure_evidence_sha": pending["failure_evidence_sha"],
            "observed_failure": pending["observed_failure"],
            "similar_success": pending["similar_success"],
            "hypothesis": pending["hypothesis"],
            "minimal_discriminating_test": pending["minimal_discriminating_test"],
            "expected_behavior": pending["expected_behavior"],
            "code_before_sha": pending["code_before_sha"],
            "code_after_sha": pending["code_after_sha"],
            "diff_sha256": hashlib.sha256(diff.encode("utf-8")).hexdigest(),
            "input_manifest_sha256": evaluation["input_manifest_sha256"],
            "output_sha256": evaluation["output_sha256"],
            "seed": SEED,
            "source_or_template_counts": pending.get("source_or_template_counts") or {},
            "evaluated_pages": evaluation["evaluated_pages"],
            "unique_pages": evaluation.get("unique_pages"),
            "evaluation_kind": evaluation.get("evaluation_kind"),
            "probe_name": evaluation.get("probe_name"),
            "probe_page_keys": evaluation.get("probe_page_keys"),
            "cumulative_policy_page_evaluations": cumulative,
            "score_before": score_before, "score_after": score_after,
            "fixed": paired["fixed"], "lost": paired["lost"],
            "persistent_errors": paired["persistent_errors"],
            "persistent_correct": paired["persistent_correct"],
            "severe_lost": paired["severe_lost"],
            "regression_rate": paired["regression_rate"],
            "wall_time": wall_time,
            "wall_time_unit": "seconds",
            "cpu_time": cpu_time,
            "cpu_time_unit": "seconds_sum_over_page_evaluations",
            "peak_rss": evaluation.get("peak_rss_bytes"),
            "source_bytes": source["bytes"],
            "source_nonempty_noncomment_lines": source["nonempty_noncomment_lines"],
            "source_files": source["hashes"],
            "auxiliary_bytes": 0,
            "decision": decision, "decision_reason": reason,
            "next_hypothesis": pending.get("next_hypothesis") or
            "inspect remaining failures via loop next",
            "agent_model": AGENT_MODEL,
            "agent_cost_if_available": "UNKNOWN",
            "regression_comparison": regression,
            "code_diff": diff,
            "agent_notes": pending.get("agent_notes") or "",
        }
        trial_entry = ledger.append(trial_entry)
    latest = _load_state(state)
    latest_route = latest["routes"][route]
    if trial_id not in latest_route["trials"]:
        latest_route["trials"].append(trial_id)
    if decision == "KEEP":
        latest_route["best_trial_id"] = trial_id
        latest_route["best_code_sha"] = pending["code_after_sha"]
        latest_route["best_policy_hashes"] = _policy_source_info(route)["hashes"]
        if is_probe:
            latest_route["best_probe_primary"] = child_metrics["primary_order_edit"]
        else:
            latest_route["best_primary_fast"] = child_metrics["primary_order_edit"]
        latest_route["best_primary_regression"] = (
            (regression or {}).get("child_metrics", {}).get("primary_order_edit"))
    latest_route["status"] = "in_progress"
    latest["current_route"] = route
    _save_state(state, latest)
    pending["status"] = "compared"
    pending["decision"] = decision
    pending["decision_reason"] = reason
    _write_pending(state, pending)
    decision_record = {
        "schema": "hd.r011.loop_decision.v1", "trial_id": trial_id,
        "route": route, "decision": decision, "decision_reason": reason,
        "paired_fast": paired, "parent_metrics": parent_metrics,
        "child_metrics": child_metrics, "regression": regression,
        "trial": trial_entry, "decided_utc": common.utc_now(),
        "rollback_required": (decision == "REJECT" and
                              _policy_source_info(route)["hashes"] !=
                              latest_route["best_policy_hashes"]),
        "best_code_sha": latest_route["best_code_sha"],
        "best_trial_id": latest_route["best_trial_id"],
    }
    common.write_json(trial_dir / "decision.json", decision_record)
    shutil.copyfile(_pending_path(state), trial_dir / "pending_trial.json")
    print(json.dumps({
        "command": "loop.compare", "trial_id": trial_id, "route": route,
        "decision": decision, "decision_reason": reason,
        "paired": paired, "best_trial_id": latest_route["best_trial_id"],
        "best_code_sha": latest_route["best_code_sha"],
        "rollback_required": decision_record["rollback_required"],
        "budget": BudgetLedger(state / "budget.jsonl").summary(),
    }, ensure_ascii=False, sort_keys=True))
    return 0


def run_status(args):
    state = Path(args.state_dir) if getattr(args, "state_dir", None) else common.state_dir()
    state_data = _load_state(state)
    pending = _load_pending(state)
    ledger = TrialLedger(state / "trials.jsonl") if (state / "trials.jsonl").is_file() else None
    trials = ledger.entries() if ledger else []
    output = {
        "command": "loop.status", "head_sha": _head(),
        "branch": common.git("branch", "--show-current"),
        "clean": _git_text(["status", "--porcelain"]).strip() == "",
        "context": state_data.get("context"), "current_route": state_data.get("current_route"),
        "budget": BudgetLedger(state / "budget.jsonl").summary(),
        "trials_total": len(trials),
        "trials": [{
            "trial_id": row["trial_id"], "route": row["agent_or_route"],
            "policy": row["policy_name"], "change_type": row["change_type"],
            "decision": row["decision"],
            "score_before": row.get("score_before"), "score_after": row.get("score_after"),
            "fixed": row.get("fixed"), "lost": row.get("lost"),
        } for row in trials],
        "routes": {
            route: {
                "policy": value["policy"], "status": value["status"],
                "best_trial_id": value.get("best_trial_id"),
                "best_code_sha": value.get("best_code_sha"),
                "trials": value.get("trials") or [],
                "best_primary_fast": value.get("best_primary_fast"),
                "best_primary_regression": value.get("best_primary_regression"),
                "initial_metrics_fast": value.get("initial_metrics_fast"),
                "initial_metrics_regression": value.get("initial_metrics_regression"),
            } for route, value in state_data["routes"].items()
        },
        "pending": ({key: pending.get(key) for key in (
            "trial_id", "route", "policy_name", "status", "decision",
            "code_before_sha", "code_after_sha")} if pending else None),
    }
    print(json.dumps(output, ensure_ascii=False, sort_keys=True))
    return 0


def run_resume(args):
    state = Path(args.state_dir) if getattr(args, "state_dir", None) else common.state_dir()
    pending = _load_pending(state)
    if pending is None:
        print(json.dumps({"command": "loop.resume", "action": "no_pending_trial",
                          "next": "python -B -X utf8 -m scripts.r011 loop next --route A"},
                         ensure_ascii=False, sort_keys=True))
        return 0
    if pending["status"] == "awaiting_agent":
        missing = [field for field in pending.get("required_fields", [])
                   if not str(pending.get(field, "")).strip()]
        if missing:
            print(json.dumps({"command": "loop.resume", "action": "awaiting_agent",
                              "trial_id": pending["trial_id"], "missing_fields": missing},
                             ensure_ascii=False, sort_keys=True))
            return 0
        if _git_text(["status", "--porcelain"]).strip():
            raise RuntimeError("resume cannot evaluate a dirty tree")
        route_state = _load_state(state)["routes"][pending["route"]]
        if _policy_source_info(pending["route"])["hashes"] == route_state["best_policy_hashes"]:
            print(json.dumps({"command": "loop.resume", "action": "awaiting_agent",
                              "trial_id": pending["trial_id"],
                              "note": "policy code has not changed yet"},
                             ensure_ascii=False, sort_keys=True))
            return 0
        return _evaluate_pending(state, pending, args)
    if pending["status"] == "evaluated":
        return run_compare(args)
    if pending["status"] == "compared":
        print(json.dumps({"command": "loop.resume", "action": "trial_compared",
                          "trial_id": pending["trial_id"],
                          "decision": pending.get("decision"),
                          "next": "python -B -X utf8 -m scripts.r011 loop next --route " +
                                  pending["route"]},
                         ensure_ascii=False, sort_keys=True))
        return 0
    raise RuntimeError("unknown pending status " + str(pending.get("status")))


def run_select(args):
    state = Path(args.state_dir) if getattr(args, "state_dir", None) else common.state_dir()
    state_data = _load_state(state)
    _require_clean()
    ledger = BudgetLedger(state / "budget.jsonl")
    records = _load_records(state, FAST_SPLIT, 10000)
    worlds = WORLDS
    input_sha = _input_manifest_sha(state, FAST_SPLIT, worlds, records)
    candidates = {}
    for route, route_state in state_data["routes"].items():
        _validate_policy_equals_best(state, route_state)
        source = _policy_source_info(route)
        version = hashlib.sha256(json.dumps(
            source["hashes"], sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()[:12]
        dest = _loop_root(state) / "selection" / route / version
        result = _ensure_rows(
            state, ledger, dest, route, records, worlds, FAST_SPLIT,
            include_predictions=False, trial_id="selection", tag="C_Vsim_selection")
        metrics = _primary_metrics(result["rows"])
        if route_state.get("best_trial_id"):
            regression_rows, _, _ = _parent_rows(state, route_state, "regression")
        else:
            regression_rows = _parent_rows(state, route_state, "regression")[0]
        initial_reg_rows, _, _ = _parent_rows(
            state, {
                "best_trial_id": None,
                "best_code_sha": route_state["initial_code_sha"],
                "initial_code_sha": route_state["initial_code_sha"],
                "policy": route_state["policy"],
            }, "regression")
        regression_paired = _paired_stats(initial_reg_rows, regression_rows)
        candidates[route] = {
            "route": route, "policy": route_state["policy"],
            "best_trial_id": route_state.get("best_trial_id"),
            "best_code_sha": route_state.get("best_code_sha"),
            "trials_on_route": len(route_state.get("trials") or []),
            "version_index": ((route_state["trials"].index(route_state["best_trial_id"]) + 1)
                              if route_state.get("best_trial_id") else 0),
            "metrics": metrics,
            "primary_order_edit": metrics["primary_order_edit"],
            "em_macro": metrics["em_macro"],
            "cpu_ms_p95": metrics["cpu_ms_p95"],
            "source": source,
            "selection_evaluation_version": version,
            "regression_severe_lost_vs_route_initial": regression_paired["severe_lost"],
            "regression_lost_vs_route_initial": regression_paired["lost"],
            "input_manifest_sha256": result["input_manifest_sha256"],
        }
    valid_routes = [route for route, item in candidates.items()
                    if item["primary_order_edit"] is not None
                    and all(value["invalid_pages"] == 0
                            for value in item["metrics"]["worlds"].values())]
    ranked = sorted(
        candidates,
        key=lambda route: (
            route not in valid_routes,
            candidates[route]["primary_order_edit"]
            if candidates[route]["primary_order_edit"] is not None else float("inf"),
            -(candidates[route]["em_macro"]
              if candidates[route]["em_macro"] is not None else float("-inf")),
            candidates[route]["regression_severe_lost_vs_route_initial"],
            candidates[route]["cpu_ms_p95"]
            if candidates[route]["cpu_ms_p95"] is not None else float("inf"),
            candidates[route]["source"]["bytes"],
            candidates[route]["version_index"],
            route,
        ),
    )
    selected = ranked[0]
    selection = {
        "schema": "hd.r011.loop_selection.v1", "created_utc": common.utc_now(),
        "split": FAST_SPLIT, "worlds": list(worlds), "records": len(records),
        "seed": SEED, "input_manifest_sha256": input_sha,
        "selection_rule": [
            "legal complete permutation and no input leakage",
            "lower macro mean across W0,W1 of per-template-family equal-weight Normalized Order Edit",
            "higher macro page EM",
            "fewer severe regressions against route-initial baseline on Synthetic-Regression",
            "lower CPU p95",
            "smaller deployed source bytes",
            "earlier version",
        ],
        "primary_metric_definition": (
            "For each world, average page Normalized Order Edit within each template family, "
            "then macro-average families; finally average the W0 and W1 world values equally."
        ),
        "candidates": candidates, "ranking": ranked, "selected_route": selected,
        "selected_policy": candidates[selected]["policy"],
        "selected_code_sha": _head(),
        "selected_route_best_code_sha": candidates[selected]["best_code_sha"],
        "selected_policy_hashes": candidates[selected]["source"]["hashes"],
        "is_synthetic_only": True,
        "holdout_or_real_audit_quality_read": False,
        "all_trials_appended": True,
        "budget": ledger.summary(),
    }
    selection_path = _loop_root(state) / "selection.json"
    if selection_path.is_file():
        previous = common.read_json(selection_path)
        history = _loop_root(state) / "selection_history"
        history.mkdir(parents=True, exist_ok=True)
        history_name = str(previous.get("selected_code_sha") or "unknown")[:12] + ".json"
        if not (history / history_name).is_file():
            common.write_json(history / history_name, previous)
    common.write_json(selection_path, selection)
    print(json.dumps({
        "command": "loop.select", "selected_route": selected,
        "selected_policy": selection["selected_policy"],
        "ranking": ranked,
        "candidates": {
            route: {
                "primary_order_edit": item["primary_order_edit"],
                "em_macro": item["em_macro"],
                "cpu_ms_p95": item["cpu_ms_p95"],
                "source_bytes": item["source"]["bytes"],
                "best_trial_id": item["best_trial_id"],
            } for route, item in candidates.items()
        },
        "budget": ledger.summary(),
    }, ensure_ascii=False, sort_keys=True))
    return 0


def run(args):
    action = args.action
    if action == "init":
        return run_init(args)
    if action == "next":
        return run_next(args)
    if action == "evaluate":
        return run_evaluate(args)
    if action == "compare":
        return run_compare(args)
    if action == "status":
        return run_status(args)
    if action == "resume":
        return run_resume(args)
    if action == "select":
        return run_select(args)
    if action == "adapt-real":
        raise RuntimeError("adapt-real belongs to the R011-D stage and is not enabled in C")
    raise ValueError("unknown loop action " + str(action))
