"""R010 independent one-time holdout and Real-Audit audit.

This is the only R010 entry that opens Balanced/Natural holdout or Real-Audit
quality.  It first verifies the repository-external freeze receipt and logs a
one-time reveal.  It performs no fitting or policy modification.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
import time

from PIL import Image

from heuristicdoc.simulator import assembler, distributions, features, generate, natural, realdata, runtime
from heuristicdoc.simulator.generate import load_manifest
from heuristicdoc.simulator.policy import P2_V1
from scripts.r010 import dstudy, pipeline

ROOT = Path(__file__).resolve().parents[2]


def _json(path):
    return json.loads(Path(path).read_text("utf-8-sig"))


def _write(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
                    encoding="utf-8", newline="\n")


def _int_jsonl(path):
    return [json.loads(x) for x in Path(path).read_text("utf-8-sig").splitlines() if x.strip()]


def _real_audit_features(state):
    r9 = realdata.DEFAULT_R009_STATE
    split = realdata.load_split_manifest(state)
    refs = {r["slot"]: r for r in _int_jsonl(r9 / "index" / "c5_reference_private.jsonl")}
    rows = []
    for row in split["rows"]:
        if row["split"] != "real_audit":
            continue
        path = r9 / "index" / "crops" / row["image"]
        with Image.open(path) as image:
            f = features.extract_features(image.convert("RGB"))
        f.update({"slot": row["slot"], "source": row["source"], "group": row["group"],
                  "split": row["split"], "crop_sha256": row["crop_sha256"],
                  "language": None, "logical_len": None})
        ref = refs.get(row["slot"]) or {}
        if ref.get("reference_state") == "accept" and isinstance(ref.get("gt"), str):
            text = ref["gt"]
            f["language"] = realdata._language(text)
            f["logical_len"] = len(text)
            f["reference_state"] = "accept"
        else:
            f["reference_state"] = ref.get("reference_state")
        rows.append(f)
    out = {"schema": "hd.r010.real_audit_features.v1",
           "split_manifest_sha256": runtime.sha_file(state / "data" / "real_split_manifest.json"),
           "rows": rows}
    _write(state / "data" / "real_audit_features.json", out)
    return out


def audit(state_dir=None, receipt_path=None, resume=False):
    state = Path(state_dir or realdata.DEFAULT_R010_STATE)
    local_root = Path(os.environ.get("LOCALAPPDATA") or
                      (Path.home() / "AppData" / "Local")) / "HeuristicDoc"
    receipt_path = Path(receipt_path or os.environ.get(
        "R010_FREEZE_RECEIPT", str(local_root / "r010-freeze" / "freeze_receipt.json")))
    guard = runtime.HoldoutAccessGuard(state, receipt_path)
    receipt = guard.receipt()
    identity = runtime.git_identity()
    if not identity["git_tree_clean"]:
        raise runtime.AccessViolation("audit requires a clean tree at the frozen commit")
    if identity["git_head_sha"] != receipt.get("git_head_sha"):
        raise runtime.AccessViolation("checked-out commit differs from the frozen commit")
    reveal_state_path = state / "reveal_state.json"
    already = reveal_state_path.is_file() and "unified_holdout" in _json(reveal_state_path).get("revealed", {})
    if already and not resume:
        guard.reveal_once("unified_holdout")  # blocks and logs duplicate
    if not already:
        guard.reveal_once("unified_holdout")
    started = datetime.now(timezone.utc).isoformat()

    # A: Balanced Challenge holdout (recipe locked before freeze).
    a_dir = state / "challenge" / "holdout" / "validated"
    if not (a_dir / "summary.json").is_file():
        generate.generate_challenge("holdout", a_dir, root=ROOT,
                                    generator_version="r010-sim-v1", baseline=False)
    a_validation = pipeline.validate_stage(split="holdout", variant="validated", state_dir=state)
    a_summary = _json(a_dir / "summary.json")
    a_manifest = load_manifest(a_dir / "manifest.jsonl")

    # B: final B4-v3 on Balanced holdout.
    b_holdout = assembler.evaluate_assembly(a_manifest, versions=("v1", "v2", "v3"))
    b_payload = dict(b_holdout)
    b_payload.pop("schema", None)
    _write(state / "stages" / "B_holdout.json", {
        "schema": "hd.r010.b.holdout.v1", "split": "holdout",
        "measured_code_sha": runtime.source_code_sha(), **b_payload,
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "resume_of_already_revealed": already,
    })

    # C: Natural Distribution holdout for G0 and G* (G2).
    profile = _json(state / "data" / "real_fit_profile.json")
    plans_path = state / "natural" / "natural_holdout" / "plans.json"
    if not plans_path.is_file():
        plans = natural.make_plans("natural_holdout", natural.NATURAL_HOLDOUT_ATTEMPTS,
                                   profile, out_path=plans_path)
    else:
        plans = _json(plans_path)
    natural_holdout = {}
    for version in ("G0", "G2"):
        out = state / "natural" / "natural_holdout" / version
        if not (out / "summary.json").is_file():
            natural.generate_natural("natural_holdout", version, profile, plans, out, root=ROOT)
        natural_holdout[version] = _json(out / "summary.json")

    # Real-Audit may be opened only after the reveal receipt check above.
    real_audit_features = _real_audit_features(state)
    spec = _json(state / "data" / "distribution_spec.json")
    spec_sha = runtime.sha256_json(spec)
    real_rows = real_audit_features["rows"]
    real_q = [r for r in real_rows if r.get("language") is not None and r.get("logical_len") is not None]
    c_holdout = {}
    for version in ("G0", "G2"):
        rows, summary = __import__("scripts.r010.stages", fromlist=["_synthetic_feature_rows"])._synthetic_feature_rows(
            state, "natural_holdout", version)
        dist = distributions.feature_distance(real_rows, rows, spec, include_language_joint=False)
        if real_q and rows:
            p = distributions._joint_hist(real_q, "language", "logical_len", spec)
            q = distributions._joint_hist(rows, "language", "logical_len", spec)
            dist["joint_tv"]["language__x__logical_len"] = distributions._tv_matrix(p, q)
            dist["max_joint_tv"] = max(dist["joint_tv"].values()) if dist["joint_tv"] else None
        boot = distributions.cluster_bootstrap(real_rows, rows, spec, draws=2000,
                                               seed=20270104, max_rows=300)
        c_holdout[version] = {"summary": summary, "distribution": dist, "bootstrap": boot,
                              "c5_feature_rows": len(rows),
                              "generation_cost_ms": summary.get("generation_time_ms_total"),
                              "hard_quality_all_pass": (
                                  summary.get("generation_failed", 1) == 0
                                  and summary.get("quality_failed", 1) == 0
                                  and summary.get("valid_positives") == summary.get("attempts"))}
    _write(state / "stages" / "C_holdout.json", {
        "schema": "hd.r010.c.holdout.v1", "scope": "Real-Audit once; previously exposed data with a newly locked internal audit split",
        "real_audit_n": len(real_rows), "real_audit_q": len(real_q),
        "versions": c_holdout, "spec_sha256": spec_sha,
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "resume_of_already_revealed": already,
    })

    # D: final P2 policy on Real-Audit (workers and judges only, no new inference).
    d_payload = dstudy.run_policy_worker_eval(
        split="real_audit", policy_version=P2_V1, state_dir=state, repeat=5, warmup=1,
        tag="P2-final-real-audit", out_name="P2-v1-enhanced-visual-final")
    group = dstudy.load_private_group(state, "real_audit")
    p2_metrics = d_payload["policy"]["metrics"]
    worker_dir = state / "policy" / "real_audit" / "P2-v1-enhanced-visual-final"
    decisions = dstudy.decisions_from_worker_dir(worker_dir, "P2-final-real-audit")
    pass_count = len(group["rows"]) - sum(
        1 for d in decisions.values() if not d.get("pass_or_reject"))
    random_result = dstudy.random_filter(group, pass_count, draws=1000, seed=20270106)
    G_ms = float(d_payload["worker"].get("median_full_pass_ms") or 0.0)
    source_boot = dstudy.source_bootstrap(group, decisions, G_ms=G_ms,
                                         draws=2000, seed=20270107)
    boot_observed = source_boot["metrics"]
    point_pairs = {
        "U": p2_metrics["U"],
        "early_reject_rate": p2_metrics["early_reject_rate"],
        "retained_U_rate": p2_metrics["retained_U_rate"],
        "invalid_cost_avoidance_rate": p2_metrics["invalid_cost_avoidance_rate"],
        "incremental75_ms": p2_metrics["cost"]["75"]["incremental_ms"],
        "new_partial_margin75_ms": p2_metrics["cost"]["75"]["new_partial_margin_ms"],
    }
    for key, expected in point_pairs.items():
        actual = boot_observed[key]["observed"]
        if actual is None and expected is None:
            continue
        if actual is None or expected is None or abs(float(actual) - float(expected)) > 1e-6:
            raise RuntimeError("source bootstrap point mismatch: " + key)
    _write(state / "stages" / "D_real_audit_random.json", random_result)
    _write(state / "stages" / "D_real_audit_bootstrap.json", source_boot)
    _write(state / "stages" / "D_holdout.json", {
        "schema": "hd.r010.d.holdout.v1", "scope": "Real-Audit once",
        "policy_evaluation": d_payload, "random_filter": random_result,
        "source_bootstrap": source_boot, "pass_count": pass_count,
        "resume_of_already_revealed": already,
    })

    audit_result = {
        "schema": "hd.r010.final_audit.v1",
        "status": "COMPLETE",
        "scope": "One-time independent audit after A-D unified freeze",
        "freeze_receipt_sha256": runtime.sha_file(receipt_path),
        "freeze_receipt_code_fingerprint": receipt["code_fingerprint"],
        "freeze_created_utc": receipt["created_utc"],
        "measured_git_commit": receipt.get("git_head_sha"),
        "git_tree_clean_at_audit": identity["git_tree_clean"],
        "freeze_version": receipt.get("version"),
        "freeze_selection": receipt.get("selection"),
        "freeze_input_hashes": receipt.get("input_hashes"),
        "audit_started_utc": started,
        "audit_finished_utc": datetime.now(timezone.utc).isoformat(),
        "resume_of_already_revealed": already,
        "already_partially_or_fully_revealed": already,
        "balanced_holdout": {"summary": a_summary, "validation": a_validation,
                              "already_revealed": already},
        "B_holdout": b_holdout,
        "natural_holdout": natural_holdout,
        "C_holdout": c_holdout,
        "D_holdout": {"policy_evaluation": d_payload, "random_filter": random_result,
                      "source_bootstrap": source_boot},
        "new_model_calls": 0, "new_training_runs": 0, "new_gpu_inference": 0,
        "new_npu_inference": 0, "new_external_model_calls": 0, "new_official_scores": 0,
    }
    _write(state / "stages" / "final_audit.json", audit_result)
    return audit_result


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-dir", type=Path)
    parser.add_argument("--receipt", type=Path)
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args(argv)
    try:
        result = audit(args.state_dir, args.receipt, args.resume)
        print("R010_AUDIT", json.dumps({
            "status": result["status"], "receipt": result["freeze_receipt_sha256"],
            "resume": result["resume_of_already_revealed"],
            "real_audit_n": result["C_holdout"]["real_audit_n"],
        }, ensure_ascii=False))
        return 0
    except Exception as exc:
        print("R010_AUDIT_STOP", type(exc).__name__, str(exc)[:900], file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
