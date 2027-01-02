"""Two-phase real-Adapt feedback loop (max five revisions, policy updates only)."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import time

from heuristicdoc.reading_order import evaluator, failure_mining, realdata
from heuristicdoc.reading_order.ledger import BudgetLedger
from . import common, loop, simulate
from .common import read_json, utc_now, write_json


POLICY_CAP = 400000
SEED = 20270116
WORLD = "W0"
REAL_ROLE = "real_adapt"
POLICY_PATH = loop.POLICY_PATHS["D"]
CHANGE_CLASSES = ("POLICY_UPDATE", "SIMULATOR_UPDATE", "CALIBRATION", "ENGINEERING_FIX")
REQUIRED_FIELDS = (
    "observed_failure", "similar_success", "hypothesis", "minimal_discriminating_test",
    "expected_behavior", "synthetic_presence", "simulator_gap",
    "minimal_synthetic_counterexample", "change_class",
)


def _write_rows(path, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def _read_rows(path):
    return [json.loads(line) for line in Path(path).read_text("utf-8-sig").splitlines()
            if line.strip()]


def _paths(state):
    base = Path(state) / "real_adapt"
    return {
        "base": base, "pending": base / "pending.json", "ledger": base / "ledger.jsonl",
        "adopted": base / "adopted.json",
    }


def _ledger_entries(state):
    path = _paths(state)["ledger"]
    return [json.loads(line) for line in path.read_text("utf-8").splitlines()
            if line.strip()] if path.is_file() else []


def _append_jsonl(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(value, ensure_ascii=False, sort_keys=True) + "\n")
        handle.flush(); os.fsync(handle.fileno())


def _require_clean():
    if common.git("status", "--porcelain"):
        raise RuntimeError("real-Adapt feedback requires a clean committed tree")


def _failure_evidence(l1_rows, l1_cases):
    records = {case["sample_key"]: case for case in l1_cases}
    return {
        "summary": failure_mining.summarize_failures(l1_rows, records, max_samples=10),
        "locked": failure_mining.lock_failure_evidence(l1_rows, records, max_pages=200),
    }


def _real_rows(state, policy_name, policy, trial_dir, phase):
    ledger = BudgetLedger(Path(state) / "budget.jsonl")
    l1_cases = realdata.real_cases(REAL_ROLE, state_dir=state)
    l2_cases, l2_unavailable = realdata.real_l2_cases(REAL_ROLE, state_dir=state)
    reservations = []
    for layer, cases in (("L1", l1_cases), ("L2", l2_cases)):
        meta = {"policy": policy_name, "role": REAL_ROLE, "layer": layer,
                "world": WORLD, "pages": len(cases), "seed": SEED,
                "trial_id": trial_dir.name, "phase": phase, "code_sha": common.git("rev-parse", "HEAD")}
        reservations.append(ledger.reserve(
            "policy_page_eval", len(cases), POLICY_CAP,
            reason=f"D_real_adapt:{phase}:{layer}:{policy_name}", metadata=meta))
        if layer == "L1":
            rows = evaluator.score_records(
                policy, cases, WORLD, seed=SEED, include_predictions=True)
        else:
            rows = evaluator.score_l2(policy, cases, WORLD, seed=SEED)
        for row in rows:
            row["policy"] = policy_name
        _write_rows(trial_dir / f"{phase}_l1.jsonl" if layer == "L1"
                    else trial_dir / f"{phase}_l2.jsonl", rows)
        summary = evaluator.summarize(rows)
        summary.update({"policy": policy_name, "role": REAL_ROLE, "layer": layer,
                        "world": WORLD, "seed": SEED, "sources": len({c["source"] for c in cases}),
                        "pages_available": len(cases), "code_sha": common.git("rev-parse", "HEAD")})
        if layer == "L2":
            summary["unavailable_pages"] = len(l2_unavailable)
        write_json(trial_dir / f"{phase}_{layer.lower()}.summary.json", summary)
    return l1_cases, l2_cases, reservations


def _parent_synthetic_regression(state, adopted):
    if adopted and adopted.get("accepted"):
        base = Path(state) / adopted["synthetic_regression_rows"]
    else:
        base = Path(state) / "loop" / "trials" / "C-D-003" / "regression"
    rows = []
    for world in loop.WORLDS:
        rows.extend(_read_rows(base / f"{world}.jsonl"))
    return rows, base


def _child_synthetic_regression(state, policy_name, policy, trial_dir):
    ledger = BudgetLedger(Path(state) / "budget.jsonl")
    records = list(simulate.load_records(
        "synthetic_regression", state=state, limit=loop.REGRESSION_LIMIT))
    reservations = []
    rows = []
    for world in loop.WORLDS:
        usable = [record for record in records if world in record.get("world_variants", [])]
        reservations.append(ledger.reserve(
            "policy_page_eval", len(usable), POLICY_CAP,
            reason=f"D_real_adapt:regression:{world}:{policy_name}",
            metadata={"policy": policy_name, "role": "synthetic_regression", "world": world,
                      "pages": len(usable), "seed": SEED, "trial_id": trial_dir.name,
                      "phase": "child_regression", "code_sha": common.git("rev-parse", "HEAD")}))
        worlds_rows = evaluator.score_records(
            policy, usable, world, seed=SEED, include_predictions=True)
        for row in worlds_rows:
            row["policy"] = policy_name
        rows.extend(worlds_rows)
        _write_rows(trial_dir / "regression" / f"{world}.jsonl", worlds_rows)
    summary = evaluator.summarize(rows)
    summary["policy"] = policy_name
    write_json(trial_dir / "regression_summary.json", summary)
    return rows, reservations, summary


def _start_phase(state, args):
    paths = _paths(state)
    state.mkdir(parents=True, exist_ok=True)
    _require_clean()
    vsim = read_json(common.freeze_dir() / "vsim.json")
    if not (state / "real_z" / "first_transfer.json").is_file():
        raise RuntimeError("Real-Z first transfer must complete before Real-Adapt feedback")
    adopted = read_json(paths["adopted"]) if paths["adopted"].is_file() else None
    current = loop._policy_source_info("D")
    expected = (adopted or {}).get("vstar_policy_hashes") if adopted else vsim["selected_policy_source_hashes"]
    if current["hashes"] != expected:
        raise RuntimeError("current candidate_d is neither frozen Vsim nor accepted V*; restore before adapting")
    entries = _ledger_entries(state)
    if len(entries) >= 5:
        raise RuntimeError("real-Adapt feedback revision limit (5) reached")
    trial_id = args.trial_id or f"R-{len(entries)+1:03d}"
    if any(entry.get("trial_id") == trial_id for entry in entries):
        raise RuntimeError("trial id already used in real_adapt ledger")
    trial_dir = paths["base"] / "trials" / trial_id
    trial_dir.mkdir(parents=True, exist_ok=True)
    policy_name = "candidate_d"
    policy = common.policy_map()[policy_name]
    started = utc_now()
    l1_cases, l2_cases, reservations = _real_rows(
        state, policy_name, policy, trial_dir, "parent")
    l1_rows = _read_rows(trial_dir / "parent_l1.jsonl")
    l1_summary = read_json(trial_dir / "parent_l1.summary.json")
    l2_summary = read_json(trial_dir / "parent_l2.summary.json")
    evidence = _failure_evidence(l1_rows, l1_cases)
    evidence_path = trial_dir / "failure_evidence.json"
    write_json(evidence_path, evidence)
    pending = {
        "schema": "hd.r011.real_adapt.pending.v1", "trial_id": trial_id,
        "status": "awaiting_agent", "created_utc": started,
        "parent_code_sha": common.git("rev-parse", "HEAD"),
        "parent_policy_hashes": current["hashes"],
        "parent_policy_source": current, "adopted_parent": adopted,
        "policy_name": policy_name, "policy_path": POLICY_PATH,
        "real_z_feedback_visibility": "EXPOSED",
        "real_adapt_baseline": {"L1": l1_summary, "L2": l2_summary},
        "real_primary_before": (float(l1_summary["order_edit"]) +
                                float(l2_summary["order_edit"])) / 2,
        "failure_evidence_sha": common.sha256_json(evidence),
        "failure_evidence_relative": str(evidence_path.relative_to(state)).replace("\\", "/"),
        "failure_summary": evidence["summary"],
        "required_fields": list(REQUIRED_FIELDS) + ["change_class"],
        "observed_failure": "", "similar_success": "", "hypothesis": "",
        "minimal_discriminating_test": "", "expected_behavior": "",
        "synthetic_presence": "", "simulator_gap": "",
        "minimal_synthetic_counterexample": "", "change_class": "POLICY_UPDATE",
        "next_hypothesis": "", "agent_notes": "",
        "parent_budget_reservations": reservations,
        "code_before_sha": common.git("rev-parse", "HEAD"),
        "revision_index": len(entries) + 1,
    }
    write_json(paths["pending"], pending)
    print(json.dumps({
        "command": "loop.adapt-real", "phase": "awaiting_agent", "trial_id": trial_id,
        "parent_code_sha": pending["parent_code_sha"],
        "L1": {"pages": l1_summary.get("pages"), "valid": l1_summary.get("valid_pages"),
               "em": l1_summary.get("em"), "order_edit": l1_summary.get("order_edit"),
               "pairwise": l1_summary.get("pairwise_accuracy")},
        "L2": {"pages": l2_summary.get("pages"), "valid": l2_summary.get("valid_pages"),
               "em": l2_summary.get("em"), "order_edit": l2_summary.get("order_edit"),
               "unavailable": l2_summary.get("unavailable_pages")},
        "real_primary_before": pending["real_primary_before"],
        "failure_summary_l1": evidence["summary"],
        "pending_path": str(paths["pending"]),
        "budget": BudgetLedger(state / "budget.jsonl").summary(),
    }, ensure_ascii=False, sort_keys=True)[:12000])
    return 0


def _finish_phase(state, args, pending):
    paths = _paths(state)
    _require_clean()
    missing = [field for field in pending.get("required_fields", [])
               if not str(pending.get(field, "")).strip()]
    if missing:
        raise ValueError("pending real-feedback fields missing: " + ", ".join(missing))
    if pending.get("change_class") not in CHANGE_CLASSES:
        raise ValueError("invalid change_class")
    current_info = loop._policy_source_info("D")
    if current_info["hashes"] == pending.get("parent_policy_hashes"):
        raise RuntimeError("no policy code change for this real-feedback trial")
    code_after = common.git("rev-parse", "HEAD")
    diff = loop._policy_diff("D", pending["parent_code_sha"], code_after)
    if not diff.strip():
        raise RuntimeError("empty policy diff in real feedback update")
    trial_id = pending["trial_id"]
    trial_dir = paths["base"] / "trials" / trial_id
    policy_name = "candidate_d"
    policy = common.policy_map()[policy_name]
    ledger = BudgetLedger(state / "budget.jsonl")
    started = time.monotonic()
    _, _, child_real_reservations = _real_rows(
        state, policy_name, policy, trial_dir, "child")
    child_l1_summary = read_json(trial_dir / "child_l1.summary.json")
    child_l2_summary = read_json(trial_dir / "child_l2.summary.json")
    parent_l1_rows = _read_rows(trial_dir / "parent_l1.jsonl")
    child_l1_rows = _read_rows(trial_dir / "child_l1.jsonl")
    parent_l2_rows = _read_rows(trial_dir / "parent_l2.jsonl")
    child_l2_rows = _read_rows(trial_dir / "child_l2.jsonl")
    paired_l1 = loop._paired_stats(parent_l1_rows, child_l1_rows)
    paired_l2 = loop._paired_stats(parent_l2_rows, child_l2_rows)
    primary_before = float(pending["real_primary_before"])
    primary_after = (float(child_l1_summary["order_edit"]) +
                     float(child_l2_summary["order_edit"])) / 2
    adopted = pending.get("adopted_parent")
    parent_reg_rows, parent_reg_base = _parent_synthetic_regression(state, adopted)
    child_reg_rows, reg_reservations, reg_summary = _child_synthetic_regression(
        state, policy_name, policy, trial_dir)
    parent_reg_metrics = loop._primary_metrics(parent_reg_rows)
    child_reg_metrics = loop._primary_metrics(child_reg_rows)
    reg_paired = loop._paired_stats(parent_reg_rows, child_reg_rows)
    valid_all = (int(child_l1_summary.get("invalid_pages") or 0) == 0
                 and int(child_l2_summary.get("invalid_pages") or 0) == 0
                 and int(reg_summary.get("invalid_pages") or 0) == 0)
    layer_nonworse = (
        float(child_l1_summary["order_edit"]) <= float(pending["real_adapt_baseline"]["L1"]["order_edit"]) + loop.EPS
        and float(child_l2_summary["order_edit"]) <= float(pending["real_adapt_baseline"]["L2"]["order_edit"]) + loop.EPS
    )
    real_improved = primary_after < primary_before - loop.EPS
    regression_ok = (
        child_reg_metrics["primary_order_edit"] is not None
        and parent_reg_metrics["primary_order_edit"] is not None
        and child_reg_metrics["primary_order_edit"] <= parent_reg_metrics["primary_order_edit"] + loop.EPS
    )
    accepted = bool(valid_all and layer_nonworse and real_improved and regression_ok)
    if accepted:
        reason = (
            f"Real-Adapt primary {primary_before:.6f}->{primary_after:.6f}, both layers non-worse, "
            f"synthetic regression primary {parent_reg_metrics['primary_order_edit']:.6f}->"
            f"{child_reg_metrics['primary_order_edit']:.6f}; all outputs valid"
        )
    else:
        reason = (
            f"real primary {primary_before:.6f}->{primary_after:.6f}; layer_nonworse={layer_nonworse}; "
            f"valid_all={valid_all}; synthetic regression non-regressing={regression_ok}"
        )
    entries = _ledger_entries(state)
    entry = {
        "schema": "hd.r011.real_adapt.trial.v1", "trial_id": trial_id,
        "timestamp_utc": utc_now(), "real_feedback_revision_index": len(entries) + 1,
        "change_class": pending["change_class"], "accepted": accepted,
        "policy_name": policy_name, "policy_path": POLICY_PATH,
        "code_before_sha": pending["parent_code_sha"], "code_after_sha": code_after,
        "diff_sha256": hashlib.sha256(diff.encode("utf-8")).hexdigest(),
        "parent_policy_hashes": pending["parent_policy_hashes"],
        "child_policy_hashes": current_info["hashes"],
        "code_diff": diff,
        "observed_failure": pending["observed_failure"],
        "similar_success": pending["similar_success"],
        "hypothesis": pending["hypothesis"],
        "minimal_discriminating_test": pending["minimal_discriminating_test"],
        "expected_behavior": pending["expected_behavior"],
        "synthetic_presence": pending["synthetic_presence"],
        "simulator_gap": pending["simulator_gap"],
        "minimal_synthetic_counterexample": pending["minimal_synthetic_counterexample"],
        "failure_evidence_sha": pending["failure_evidence_sha"],
        "real_before": {"L1": pending["real_adapt_baseline"]["L1"],
                        "L2": pending["real_adapt_baseline"]["L2"],
                        "primary_order_edit": primary_before},
        "real_after": {"L1": child_l1_summary, "L2": child_l2_summary,
                       "primary_order_edit": primary_after},
        "paired_l1": paired_l1, "paired_l2": paired_l2,
        "synthetic_regression_before": {
            "primary_order_edit": parent_reg_metrics["primary_order_edit"],
            "rows": len(parent_reg_rows), "source": str(parent_reg_base.relative_to(state)).replace("\\", "/"),
        },
        "synthetic_regression_after": {
            "primary_order_edit": child_reg_metrics["primary_order_edit"],
            "em": child_reg_metrics.get("em_macro"), "rows": len(child_reg_rows),
        },
        "synthetic_regression_paired": reg_paired,
        "decision": "ACCEPT_POLICY_UPDATE" if accepted else "REJECT",
        "decision_reason": reason, "next_hypothesis": pending.get("next_hypothesis") or "",
        "agent_model": "deepseek-flash (DeepSeek Harness); deployment version UNKNOWN",
        "agent_cost_if_available": "UNKNOWN",
        "wall_time_seconds": time.monotonic() - started,
        "real_feedback_revisions_total": len(entries) + 1,
        "trigger_mode": "REAL_ADAPT_AGGREGATE_AND_FAILURE_MECHANISMS",
        "model_calls_new": 0, "official_scores_new": 0,
        "real_z_used_for_update": False,
        "budget_reservations": child_real_reservations + reg_reservations,
        "agent_notes": pending.get("agent_notes") or "",
    }
    _append_jsonl(paths["ledger"], entry)
    if accepted:
        adopted_record = {
            "accepted": True, "trial_id": trial_id, "vstar_code_sha": code_after,
            "policy_name": policy_name, "policy_path": POLICY_PATH,
            "vstar_policy_hashes": current_info["hashes"],
            "real_feedback_revisions": len(entries) + 1,
            "adopted_utc": utc_now(),
            "real_primary_before": primary_before, "real_primary_after": primary_after,
            "real_accuracy_before": {"L1": pending["real_adapt_baseline"]["L1"],
                                     "L2": pending["real_adapt_baseline"]["L2"]},
            "real_accuracy_after": {"L1": child_l1_summary, "L2": child_l2_summary},
            "synthetic_regression_primary_before": parent_reg_metrics["primary_order_edit"],
            "synthetic_regression_primary_after": child_reg_metrics["primary_order_edit"],
            "synthetic_regression_rows": str(
                (trial_dir / "regression").relative_to(state)).replace("\\", "/"),
            "vsim_commit_sha": read_json(common.freeze_dir() / "vsim.json")["selected_commit_sha"],
            "vsim_freeze_receipt_sha256": common.sha256_file(common.freeze_dir() / "vsim.json"),
        }
        write_json(paths["adopted"], adopted_record)
    pending["status"] = "compared"
    pending["decision"] = entry["decision"]
    pending["decision_reason"] = reason
    pending["child_code_sha"] = code_after
    pending["real_after_primary"] = primary_after
    pending["evaluation_ledger_entry_sha256"] = common.sha256_json(entry)
    write_json(paths["pending"], pending)
    shutil.copyfile(paths["pending"], trial_dir / "pending_completed.json")
    print(json.dumps({
        "command": "loop.adapt-real", "phase": "compared", "trial_id": trial_id,
        "decision": entry["decision"], "decision_reason": reason,
        "real_primary_before": primary_before, "real_primary_after": primary_after,
        "paired_l1": paired_l1, "paired_l2": paired_l2,
        "synthetic_regression_primary_before": parent_reg_metrics["primary_order_edit"],
        "synthetic_regression_primary_after": child_reg_metrics["primary_order_edit"],
        "adopted": accepted, "vstar_code_sha": code_after if accepted else None,
        "real_feedback_revisions_total": entry["real_feedback_revisions_total"],
        "rollback_required": not accepted,
        "budget": ledger.summary(),
    }, ensure_ascii=False, sort_keys=True)[:12000])
    return 0


def run(args):
    state = Path(args.state_dir) if getattr(args, "state_dir", None) else common.state_dir()
    paths = _paths(state)
    pending = read_json(paths["pending"]) if paths["pending"].is_file() else None
    if pending and pending.get("status") == "awaiting_agent":
        return _finish_phase(state, args, pending)
    if pending and pending.get("status") in ("evaluated",):
        raise RuntimeError("pending Real-Adapt trial is evaluated but not compared; restore pending or rerun")
    if pending and pending.get("status") == "compared":
        # completed trial; starting another requires explicit new call after rollback/best validation
        pass
    return _start_phase(state, args)
