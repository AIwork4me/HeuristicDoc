"""One-time Real-Z first-transfer run for the frozen Vsim (no tuning)."""
from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import stat

from heuristicdoc.reading_order import evaluator, realdata
from heuristicdoc.reading_order.ledger import BudgetLedger
from . import common, loop
from .common import freeze_dir, read_json, utc_now, write_json
from .policy_loader import load_policy_at_commit


POLICY_CAP = 400000
SEED = 20270116
WORLD = "W0"


def _write_rows(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def _case_manifest_sha(cases):
    return common.sha256_json([
        {"sample_key": case["sample_key"], "source": case["source"]}
        for case in sorted(cases, key=lambda item: item["sample_key"])
    ])


def _summarise(rows, *, policy, layer, world, sources):
    summary = evaluator.summarize(rows)
    summary.update({"policy": policy, "layer": layer, "world": world,
                    "sources": sources, "seed": SEED})
    return summary


def run(args):
    state = Path(args.state_dir) if getattr(args, "state_dir", None) else common.state_dir()
    if common.git("status", "--porcelain"):
        raise RuntimeError("Real-Z first transfer requires a clean committed tree")
    receipt_path = state / "real_z" / "first_transfer.json"
    if receipt_path.exists():
        raise RuntimeError("Real-Z first-transfer receipt already exists; refusing to rerun")
    vsim_path = freeze_dir() / "vsim.json"
    if not vsim_path.is_file():
        raise RuntimeError("freeze --kind vsim --write must run before Real-Z transfer")
    vsim = read_json(vsim_path)
    started = utc_now()
    policy_vsim, policy_sha, _ = load_policy_at_commit(
        vsim["selected_commit_sha"], vsim["selected_policy_path"], "r011_frozen_vsim")
    if policy_sha != vsim["selected_policy_sha256"]:
        raise RuntimeError("recovered Vsim source hash mismatch")
    registry = common.policy_map()
    registry["vsim"] = policy_vsim
    l1_cases = realdata.real_cases("real_z", state_dir=state)
    l2_cases, l2_unavailable = realdata.real_l2_cases("real_z", state_dir=state)
    if not l1_cases or not l2_cases:
        raise RuntimeError("Real-Z cases unavailable")
    l1_sources = len({case["source"] for case in l1_cases})
    l2_sources = len({case["source"] for case in l2_cases})
    ledger = BudgetLedger(state / "budget.jsonl")
    artifact_dir = state / "real_z" / "first_transfer_artifacts"
    artifact_dir.mkdir(parents=True, exist_ok=True)
    layers = {"L1": {}, "L2": {}}
    raw_rows = {}
    reservations = []
    for layer, cases, policies in (
        ("L1", l1_cases, ["vsim", "r0", "r1", "r2_variant"]),
        ("L2", l2_cases, ["vsim", "r0", "r1", "r2_variant", "T"]),
    ):
        for policy_name in policies:
            reservation = ledger.reserve(
                "policy_page_eval", len(cases), POLICY_CAP,
                reason=f"D_real_z:{layer}:{WORLD}:{policy_name}",
                metadata={"policy": policy_name, "role": "real_z", "layer": layer,
                          "world": WORLD, "pages": len(cases), "seed": SEED,
                          "first_transfer": True, "code_sha": common.git("rev-parse", "HEAD")})
            reservations.append(reservation)
            if layer == "L1":
                rows = evaluator.score_records(
                    registry[policy_name], cases, WORLD, seed=SEED, include_predictions=True)
            else:
                rows = evaluator.score_l2(
                    None if policy_name == "T" else registry[policy_name],
                    cases, WORLD, seed=SEED, teacher=(policy_name == "T"))
            for row in rows:
                row["policy"] = policy_name
            _write_rows(artifact_dir / layer / f"{policy_name}.jsonl", rows)
            summary = _summarise(
                rows, policy=policy_name, layer=layer, world=WORLD,
                sources=l1_sources if layer == "L1" else l2_sources)
            if layer == "L2":
                summary["unavailable_pages"] = len(l2_unavailable)
            write_json(artifact_dir / layer / f"{policy_name}.summary.json", summary)
            layers[layer][policy_name] = summary
            raw_rows[(layer, policy_name)] = rows
    paired_l1 = loop._paired_stats(raw_rows[("L1", "r1")], raw_rows[("L1", "vsim")])
    paired_l2_vs_r1 = loop._paired_stats(raw_rows[("L2", "r1")], raw_rows[("L2", "vsim")])
    paired_l2_vs_t = loop._paired_stats(raw_rows[("L2", "T")], raw_rows[("L2", "vsim")])
    receipt = {
        "schema": "hd.r011.transfer.real_z.v1", "role": "real_z",
        "started_utc": started, "finished_utc": utc_now(),
        "first_transfer_locked": True, "feedback_visibility": "EXPOSED",
        "vsim_freeze_sha256": common.sha256_file(vsim_path),
        "vsim_commit_sha": vsim["selected_commit_sha"],
        "vsim_policy_sha256": vsim["selected_policy_sha256"],
        "git_head_sha": common.git("rev-parse", "HEAD"),
        "policy_source_hashes": loop._policy_source_info("D")["hashes"],
        "layers": {
            "L1": {"pages": len(l1_cases), "sources": l1_sources,
                   "input_manifest_sha256": _case_manifest_sha(l1_cases),
                   "policies": layers["L1"]},
            "L2": {"pages": len(l2_cases), "sources": l2_sources,
                   "unavailable_pages": len(l2_unavailable),
                   "input_manifest_sha256": _case_manifest_sha(l2_cases),
                   "policies": layers["L2"]},
        },
        "paired_vs_r1_l1": paired_l1,
        "paired_vs_r1_l2": paired_l2_vs_r1,
        "paired_vs_T_l2": paired_l2_vs_t,
        "budget_reservations": reservations,
        "budget_after": ledger.summary(),
        "model_calls_new": 0, "official_scoring_calls_new": 0,
        "tuning_after_transfer": False,
    }
    receipt_path.parent.mkdir(parents=True, exist_ok=True)
    with receipt_path.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(receipt, ensure_ascii=False, sort_keys=True, indent=2) + "\n")
        handle.flush(); os.fsync(handle.fileno())
    os.chmod(receipt_path, stat.S_IREAD)
    print(json.dumps({
        "command": "transfer.real_z", "receipt": str(receipt_path),
        "vsim_commit": vsim["selected_commit_sha"],
        "L1": {name: {"em": s.get("em"), "order_edit": s.get("order_edit"),
                      "pairwise": s.get("pairwise_accuracy"), "cpu": s.get("cpu_ms")}
               for name, s in layers["L1"].items()},
        "L2": {name: {"em": s.get("em"), "order_edit": s.get("order_edit"),
                      "pairwise": s.get("pairwise_accuracy"), "cpu": s.get("cpu_ms")}
               for name, s in layers["L2"].items()},
        "paired_vs_r1_l1": paired_l1, "paired_vs_r1_l2": paired_l2_vs_r1,
        "paired_vs_T_l2": paired_l2_vs_t,
        "budget": ledger.summary(),
    }, ensure_ascii=False, sort_keys=True)[:12000])
    return 0
