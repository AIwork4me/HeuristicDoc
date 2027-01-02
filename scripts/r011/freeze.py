"""Read-only freeze receipts for R011 Vsim and the final audit manifest."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import stat

from heuristicdoc.reading_order.ledger import BudgetLedger
from . import common, loop
from .common import ROOT, freeze_dir, read_json, utc_now, write_json


def _file_sha(path):
    path = Path(path)
    return common.sha256_file(path) if path.is_file() else None


def _code_fingerprint():
    files = []
    for base in ("heuristicdoc/reading_order", "scripts/r011"):
        directory = ROOT / base
        if directory.is_dir():
            files.extend(sorted(directory.rglob("*.py")))
    tests = ROOT / "tests"
    if tests.is_dir():
        files.extend(sorted(tests.glob("test_r011_*.py")))
    for name in ("pyproject.toml", "requirements.txt", "requirements.lock"):
        path = ROOT / name
        if path.is_file():
            files.append(path)
    hashes = {
        str(path.relative_to(ROOT)).replace("\\", "/"): common.sha256_file(path)
        for path in files
    }
    return {"digest": common.sha256_json(hashes), "files": hashes}


def _dependency_versions():
    versions = {}
    for name in ("numpy", "scipy", "Pillow", "psutil", "matplotlib", "lxml", "fontTools"):
        try:
            versions[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            versions[name] = None
    return versions


def _require_clean():
    status = common.git("status", "--porcelain")
    if status is None or status.strip():
        raise RuntimeError("freeze requires a clean committed tree")


def _receipt_path(kind, directory=None):
    directory = Path(directory or freeze_dir())
    return directory / ("vsim.json" if kind == "vsim" else "audit_freeze.json")


def _write_readonly(path, payload):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.chmod(path, stat.S_IREAD)
    return path


def _selection_data(state):
    path = Path(state) / "loop" / "selection.json"
    if not path.is_file():
        raise RuntimeError("Vsim selection record is missing; run loop select first")
    return path, read_json(path)


def _common_manifest(state):
    state = Path(state)
    roles_path = state / "data" / "real_roles_manifest.json"
    l2_path = state / "data" / "l2_contract.json"
    trace_path = state / "data" / "interface_trace.json"
    ledger_path = state / "budget.jsonl"
    if not roles_path.is_file() or not l2_path.is_file():
        raise RuntimeError("A-stage frozen real roles or L2 contract missing")
    summary = {}
    for split in ("synthetic_dev", "synthetic_regression", "synthetic_holdout",
                  "synthetic_stress", "synthetic_ambiguity"):
        path = state / "synthetic" / split / "summary.json"
        if path.is_file():
            item = read_json(path)
            summary[split] = {
                "summary_sha256": _file_sha(path),
                "manifest_sha256": item.get("manifest_sha256"),
                "attempts": item.get("attempts"),
                "generated": item.get("generated"),
                "unique_logical_pages": item.get("unique_logical_pages"),
                "seed": item.get("seed", loop.SEED if split.startswith("synthetic_") else None),
            }
    return {
        "real_roles_manifest_sha256": _file_sha(roles_path),
        "l2_contract_sha256": _file_sha(l2_path),
        "interface_trace_sha256": _file_sha(trace_path),
        "budget_ledger_sha256": _file_sha(ledger_path),
        "budget": BudgetLedger(ledger_path).summary() if ledger_path.is_file() else None,
        "synthetic": summary,
    }


def make_vsim_receipt(state=None, directory=None):
    state = Path(state or common.state_dir())
    _require_clean()
    selection_path, selection = _selection_data(state)
    selected_route = selection.get("selected_route")
    selected_policy = selection.get("selected_policy")
    if selected_route not in loop.ROUTES:
        raise RuntimeError("selection has no valid selected route")
    source = loop._policy_source_info(selected_route)
    if source["hashes"] != selection.get("selected_policy_hashes"):
        raise RuntimeError("current selected policy hashes do not match the frozen selection")
    selected_code_sha = selection.get("selected_code_sha")
    policy_path = loop.POLICY_PATHS[selected_route]
    policy_source = common.git("show", f"{selected_code_sha}:{policy_path}")
    if policy_source is None:
        raise RuntimeError("cannot recover selected policy source from git")
    policy_sha = hashlib.sha256(policy_source.encode("utf-8")).hexdigest()
    if policy_sha != source["hashes"].get(policy_path):
        raise RuntimeError("historical selected policy source differs from selection hashes")
    manifest = _common_manifest(state)
    receipt = {
        "schema": "hd.r011.freeze.vsim.v1", "kind": "vsim",
        "created_utc": utc_now(), "read_only": True,
        "git_head_sha": common.git("rev-parse", "HEAD"),
        "git_branch": common.git("branch", "--show-current"),
        "git_tree_clean": True,
        "task_base_sha": loop._git_text(["rev-parse", "docs/r011"]).strip(),
        "task_parent_sha": "0912896e8bcebe4ca2bb1e27038f081053893ed0",
        "code_fingerprint": _code_fingerprint(),
        "dependencies": {"python": common.environment()["python"],
                         "packages": _dependency_versions(),
                         "platform": common.environment()["platform"]},
        "judge_code_hashes": {
            name: _file_sha(ROOT / "heuristicdoc" / "reading_order" / name)
            for name in ("schema.py", "observations.py", "metrics.py", "matching.py",
                         "evaluator.py", "realdata.py", "regression.py", "failure_mining.py",
                         "simulator.py", "baselines.py")
        },
        "selected_route": selected_route, "selected_policy": selected_policy,
        "selected_commit_sha": selected_code_sha,
        "selected_policy_path": policy_path,
        "selected_policy_sha256": policy_sha,
        "selected_policy_source_hashes": source["hashes"],
        "selection_sha256": _file_sha(selection_path),
        "selection_rule": selection.get("selection_rule"),
        "selection_primary_metric": selection.get("primary_metric_definition"),
        "selection_split": selection.get("split"),
        "selection_worlds": selection.get("worlds"),
        "selection_input_manifest_sha256": selection.get("input_manifest_sha256"),
        "route_champions": {
            route: {
                "policy": route_state.get("policy"),
                "best_trial_id": route_state.get("best_trial_id"),
                "best_code_sha": route_state.get("best_code_sha"),
                "best_policy_hashes": route_state.get("best_policy_hashes"),
                "best_primary_fast": route_state.get("best_primary_fast"),
                "best_primary_regression": route_state.get("best_primary_regression"),
            } for route, route_state in (read_json(
                state / "loop" / "state.json").get("routes") or {}).items()
        },
        "data_manifest": manifest,
        "model_calls_new": 0, "official_scoring_calls_new": 0,
        "remote_model_calls": 0, "training_runs": 0,
        "synthetic_holdout_quality_read": False,
        "real_audit_quality_read": False,
    }
    return receipt


def make_audit_receipt(state=None, directory=None):
    state = Path(state or common.state_dir())
    _require_clean()
    directory = Path(directory or freeze_dir())
    vsim_path = directory / "vsim.json"
    if not vsim_path.is_file():
        raise RuntimeError("Vsim freeze receipt missing")
    vsim = read_json(vsim_path)
    if (directory / "audit_reveal.json").is_file():
        raise RuntimeError("audit reveal already exists; cannot change a frozen audit manifest")
    transfer_path = state / "real_z" / "first_transfer.json"
    if not transfer_path.is_file():
        raise RuntimeError("Real-Z first-transfer receipt missing")
    transfer = read_json(transfer_path)
    adopted_path = state / "real_adapt" / "adopted.json"
    adopted = read_json(adopted_path) if adopted_path.is_file() else None
    vsim_policy = loop.POLICY_PATHS[loop.ROUTES[vsim["selected_route"]]]
    vsim_policy_sha = _file_sha(ROOT / vsim_policy)
    if vsim_policy_sha is None:
        # If a real-adapt update changed candidate_d, recover Vsim from git.
        source = common.git("show", f"{vsim['selected_commit_sha']}:{vsim_policy}")
        if source is None:
            raise RuntimeError("cannot recover frozen Vsim source")
        vsim_policy_sha = hashlib.sha256(source.encode("utf-8")).hexdigest()
    if vsim_policy_sha != vsim["selected_policy_sha256"]:
        raise RuntimeError("Vsim source hash no longer matches receipt")
    candidates = {
        "vsim": {
            "kind": "frozen_history", "policy_name": "candidate_d",
            "commit_sha": vsim["selected_commit_sha"], "policy_path": vsim_policy,
            "policy_sha256": vsim["selected_policy_sha256"],
            "source_hashes": vsim["selected_policy_source_hashes"],
        },
    }
    if adopted and adopted.get("accepted"):
        vstar_policy = adopted.get("policy_path", vsim_policy)
        current_sha = _file_sha(ROOT / vstar_policy)
        if current_sha != adopted.get("vstar_policy_hashes", {}).get(vstar_policy):
            raise RuntimeError("current V* policy does not match the accepted real-feedback version")
        candidates["vstar"] = {
            "kind": "current_adopted", "policy_name": adopted.get("policy_name", "candidate_d"),
            "commit_sha": adopted.get("vstar_code_sha"), "policy_path": vstar_policy,
            "policy_sha256": current_sha,
            "source_hashes": adopted.get("vstar_policy_hashes"),
            "real_feedback_revisions": adopted.get("real_feedback_revisions"),
        }
    else:
        candidates["vstar"] = dict(candidates["vsim"], kind="same_as_vsim")
    for route in ("A", "B", "C"):
        info = loop._policy_source_info(route)
        state_data = read_json(state / "loop" / "state.json")
        expected = state_data["routes"][route].get("best_policy_hashes")
        if expected != info["hashes"]:
            raise RuntimeError(f"route {route} current policy differs from its frozen champion")
        candidates[f"route_{route.lower()}"] = {
            "kind": "current_champion", "policy_name": loop.ROUTES[route],
            "commit_sha": state_data["routes"][route].get("best_code_sha"),
            "policy_path": loop.POLICY_PATHS[route],
            "policy_sha256": info["hashes"].get(loop.POLICY_PATHS[route]),
            "source_hashes": info["hashes"],
        }
    baseline_info = loop._policy_source_info("D")
    candidates["vstar_current_d"] = {
        "kind": "current_policy", "policy_name": "candidate_d",
        "policy_path": loop.POLICY_PATHS["D"],
        "policy_sha256": baseline_info["hashes"].get(loop.POLICY_PATHS["D"]),
        "source_hashes": baseline_info["hashes"],
    }
    candidates["r0_minimal"] = {"kind": "baseline", "policy_name": "r0",
                                 "source_hashes": {"heuristicdoc/reading_order/baselines.py":
                                                   _file_sha(ROOT / "heuristicdoc/reading_order/baselines.py")}}
    for name in ("r1", "r2_variant"):
        candidates[name] = {"kind": "baseline", "policy_name": name,
                            "source_hashes": {"heuristicdoc/reading_order/baselines.py":
                                              _file_sha(ROOT / "heuristicdoc/reading_order/baselines.py")}}
    candidates["T_v4_teacher_order"] = {
        "kind": "teacher_order", "definition": "original PP-DocLayoutV4 order from R006 full-02; not deployable",
        "evaluator_sha256": _file_sha(ROOT / "heuristicdoc/reading_order/evaluator.py"),
    }
    state_data = read_json(state / "loop" / "state.json")
    receipt = {
        "schema": "hd.r011.freeze.audit.v1", "kind": "audit_freeze",
        "created_utc": utc_now(), "read_only": True,
        "git_head_sha": common.git("rev-parse", "HEAD"),
        "git_branch": common.git("branch", "--show-current"),
        "git_tree_clean": True,
        "code_fingerprint": _code_fingerprint(),
        "dependencies": {"python": common.environment()["python"],
                         "packages": _dependency_versions(),
                         "platform": common.environment()["platform"]},
        "vsim_receipt_sha256": _file_sha(vsim_path),
        "vsim_commit_sha": vsim["selected_commit_sha"],
        "vsim_policy_sha256": vsim["selected_policy_sha256"],
        "real_z_first_transfer_sha256": _file_sha(transfer_path),
        "real_adapt_adopted": adopted,
        "real_adapt_ledger_sha256": _file_sha(state / "real_adapt" / "ledger.jsonl"),
        "vstar_code_sha": (adopted or {}).get("vstar_code_sha", vsim["selected_commit_sha"]),
        "vstar_policy_hashes": (adopted or {}).get(
            "vstar_policy_hashes", vsim["selected_policy_source_hashes"]),
        "candidates": candidates,
        "worlds": ["W0", "W1", "W2"],
        "layers": ["L1", "L2", "L3"],
        "real_roles": {
            name: {"pages": data.get("pages"), "sources": data.get("sources")}
            for name, data in (read_json(state / "data" / "real_roles_manifest.json").get("roles") or {}).items()
        },
        "audit_plan": {
            "synthetic_holdout": {"split": "synthetic_holdout", "worlds_W0_W1": 5000,
                                   "worlds_W2_controlled": 100},
            "real_audit": {
                "role": "real_audit", "layers": ["L1", "L2"],
                "L1_worlds": ["W0"],
                "L2_worlds": ["W0", "W1"],
                "L2_primary_world": "W1",
                "primary_hl_for_criteria": (
                    "vstar" if adopted and adopted.get("accepted") else "vsim"),
            },
            "bootstrap": {"draws": 2000, "seed": 20270113,
                          "real_cluster": "source", "synthetic_cluster": "template_family"},
            "chunkr": "UNAVAILABLE unless labels/licence verified before audit",
            "official_reading_order": "NOT_RUN unless full legal request-equivalent replay exists",
            "L3": "INSUFFICIENT_REPLAY/NOT_RUN unless R006 region/crop/OCR request identity is proven",
        },
        "data_manifest": _common_manifest(state),
        "budget": BudgetLedger(state / "budget.jsonl").summary(),
        "route_champions": {
            route: {"best_trial_id": value.get("best_trial_id"),
                    "best_code_sha": value.get("best_code_sha"),
                    "best_policy_hashes": value.get("best_policy_hashes")}
            for route, value in (state_data.get("routes") or {}).items()
        },
        "model_calls_new": 0, "official_scoring_calls_new": 0,
        "synthetic_holdout_quality_read": False, "real_audit_quality_read": False,
    }
    return receipt


def run(args):
    state = Path(args.state_dir) if getattr(args, "state_dir", None) else common.state_dir()
    directory = freeze_dir()
    results = {}
    if args.kind in ("vsim", "all"):
        receipt = make_vsim_receipt(state, directory)
        path = _receipt_path("vsim", directory)
        if args.write:
            if path.exists():
                raise RuntimeError("refusing to overwrite existing Vsim freeze receipt")
            _write_readonly(path, receipt)
        results["vsim"] = {"written": bool(args.write), "path": str(path) if args.write else None,
                           "sha256": _file_sha(path) if args.write else None,
                           "schema": receipt["schema"]}
    if args.kind in ("audit", "all"):
        receipt = make_audit_receipt(state, directory)
        path = _receipt_path("audit", directory)
        if args.write:
            if path.exists():
                raise RuntimeError("refusing to overwrite existing audit freeze receipt")
            _write_readonly(path, receipt)
        results["audit"] = {"written": bool(args.write), "path": str(path) if args.write else None,
                            "sha256": _file_sha(path) if args.write else None,
                            "schema": receipt["schema"]}
    print(json.dumps({"command": "freeze", "kind": args.kind, "write": bool(args.write),
                      "results": results}, ensure_ascii=False, sort_keys=True))
    return 0
