"""R010 B/C/D/evaluation stage commands (offline; no model inference)."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import numpy as np
from PIL import Image

from heuristicdoc.simulator import assembler, fonts
from heuristicdoc.simulator.generate import load_manifest
from heuristicdoc.simulator.render import source_code_sha
from heuristicdoc.simulator.schema import sha256_json

ROOT = Path(__file__).resolve().parents[2]
R010_BASE_SHA = "cc78828657b33b29291a8574ed3e51e3d328f45f"
R009_FINAL_HEAD = "6e83b3916c2e0071d2bd6ce94bc49fbfc3a3ed2a"
_LOCAL_APP_ROOT = Path(os.environ.get("LOCALAPPDATA") or
                       (Path.home() / "AppData" / "Local")) / "HeuristicDoc"
FREEZE_RECEIPT_DEFAULT = Path(os.environ.get(
    "R010_FREEZE_RECEIPT", str(_LOCAL_APP_ROOT / "r010-freeze" / "freeze_receipt.json")))


def _state(state_dir=None):
    return Path(state_dir or os.environ.get(
        "R010_STATE", str(_LOCAL_APP_ROOT / "r010-state")))


def _write(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
                    encoding="utf-8", newline="\n")


def _json(path):
    return json.loads(Path(path).read_text("utf-8-sig"))


def _r009_state():
    return Path(os.environ.get(
        "R009_STATE", str(_LOCAL_APP_ROOT / "r009-state")))


def legacy_replication():
    """Recompute R009 synthetic failure counts from its sealed artifacts (read-only)."""
    from scripts.r009.audit import synthetic as r9s
    policy, quality = r9s.load_frozen_modules()
    state = _r009_state()
    cases = []
    preds = []
    for line in (state / "synthetic2" / "cases.jsonl").read_text("utf-8").splitlines():
        if line.strip():
            cases.append(json.loads(line))
    for line in (state / "synthetic2_eval.predictions.jsonl").read_text("utf-8").splitlines():
        if line.strip():
            preds.append(json.loads(line))
    by_index = {c["index"]: c for c in cases}
    positives = [c for c in cases if not c["negative"]]
    ideal_correct = 0
    edits = chars = 0
    for case in positives:
        lines = [g["text"] for g in case["gt_lines"]]
        joined = policy.join_lines(lines)
        gt = quality.canonical(case["text"])
        out = quality.canonical(joined) if joined.strip() else ""
        ideal_correct += int(out == gt)
        edits += quality.distance(gt, out)
        chars += len(gt)
    accepted_pos = [p for p in preds if not by_index[p["index"]]["negative"]
                    and p.get("v2", {}).get("state") == "accept"]
    accepted_neg = [p for p in preds if by_index[p["index"]]["negative"]
                    and p.get("v2", {}).get("state") == "accept"]
    glyph = r9s.glyph_audit(cases, {p["index"] for p in accepted_pos})
    minimal = r9s.minimal_counterexamples(policy, quality)
    return {
        "scope": "historical R009 read-only replication; ideal line inputs, not OCR",
        "sealed_positive_cases": len(positives),
        "ideal_line_inputs": len(positives),
        "strict_em": ideal_correct,
        "strict_em_rate": ideal_correct / len(positives) if positives else None,
        "cer": edits / chars if chars else None,
        "s2_accepted_positives": len(accepted_pos),
        "s2_accepted_negative": len(accepted_neg),
        "glyph_audit": glyph,
        "minimal_counterexamples": minimal,
        "all_positive_gt_has_newline": all("\n" in c["text"] for c in positives),
        "note": ("Old simulator+old assembly uses these 240 historical cases; the three "
                 "new-simulator arms use the same 360 new dev positives. The old and new "
                 "sample sets are not identical."),
    }


def oracle_stage(split="dev", state_dir=None):
    state = _state(state_dir)
    manifest = load_manifest(state / "challenge" / split / "validated" / "manifest.jsonl")
    result = assembler.evaluate_assembly(manifest, versions=("v1", "v2", "v3"))
    payload = {"schema": "hd.r010.b.oracle.v1", "split": split,
               "measured_code_sha": source_code_sha(),
               "oracle1": result["oracle1"], "ambiguity": result["ambiguity"],
               "generated_utc": datetime.now(timezone.utc).isoformat()}
    _write(state / "stages" / "B_oracle.json", payload)
    return payload


def align_stage(split="dev", state_dir=None):
    state = _state(state_dir)
    manifest = load_manifest(state / "challenge" / split / "validated" / "manifest.jsonl")
    result = assembler.evaluate_assembly(manifest, versions=("v1", "v2", "v3"))
    legacy = legacy_replication()
    payload = {"schema": "hd.r010.b.align.v1", "split": split,
               "measured_code_sha": source_code_sha(), **result,
               "r009_replication": legacy,
               "generated_utc": datetime.now(timezone.utc).isoformat()}
    _write(state / "stages" / "B_align.json", payload)
    return payload


def _synthetic_feature_rows(state: Path, split: str, version: str):
    from heuristicdoc.simulator import distributions, features
    out = state / "natural" / split / version
    manifest = load_manifest(out / "manifest.jsonl")
    summary = _json(out / "summary.json")
    rows = []
    for rec in manifest:
        code = (rec.get("screen") or {}).get("code")
        if code != "C5" or rec.get("image_file_sha256") is None:
            continue
        path = out / "images" / (rec["sample_key"] + ".png")
        with Image.open(path) as image:
            feat = features.extract_features(image.convert("RGB"))
        feat["sample_key"] = rec["sample_key"]
        feat["generator_version"] = version
        feat["template_family"] = rec.get("template_family")
        feat["language"] = rec.get("language")
        feat["logical_len"] = len(rec.get("logical_text") or "")
        rows.append(feat)
    return rows, summary


def c_evaluate(versions=("G0",), state_dir=None, write=True):
    from heuristicdoc.simulator import distributions
    state = _state(state_dir)
    real = _json(state / "data" / "real_fit_features.json")
    real_rows = real["rows"]
    spec = distributions.freeze_spec(real_rows)
    spec_path = state / "data" / "distribution_spec.json"
    if not spec_path.exists():
        _write(spec_path, spec)
    real_to_real = None
    if not (state / "stages" / "C_real_to_real.json").exists():
        real_to_real = distributions.real_to_real_baseline(real_rows, spec, splits=100,
                                                           seed=20270103)
        _write(state / "stages" / "C_real_to_real.json", real_to_real)
    else:
        real_to_real = _json(state / "stages" / "C_real_to_real.json")
    results = {}
    real_q = [r for r in real_rows if r.get("language") is not None
              and r.get("logical_len") is not None]
    for version in versions:
        rows, summary = _synthetic_feature_rows(state, "natural_dev", version)
        dist = distributions.feature_distance(real_rows, rows, spec,
                                              include_language_joint=False)
        # Language x length is restricted to the comparable Q range only.
        if real_q and rows:
            p = distributions._joint_hist(real_q, "language", "logical_len", spec)
            q = distributions._joint_hist(rows, "language", "logical_len", spec)
            dist["joint_tv"]["language__x__logical_len"] = distributions._tv_matrix(p, q)
            dist["max_joint_tv"] = max(dist["joint_tv"].values()) if dist["joint_tv"] else None
        results[version] = {
            "generator_version": version, "summary": summary,
            "c5_feature_rows": len(rows), "distribution": dist,
            "generation_cost_ms": summary.get("generation_time_ms_total"),
            "hard_quality_all_pass": (
                summary.get("generation_failed", 1) == 0
                and summary.get("quality_failed", 1) == 0
                and summary.get("valid_positives") == summary.get("attempts")),
        }
    spec["language_categories"] = sorted({str(r.get("language")) for r in real_q})
    payload = {"schema": "hd.r010.c.align.v1", "state": "Real-Fit only; Real-Audit not opened",
               "versions": list(versions), "real_fit_n": len(real_rows),
               "real_fit_q_n": len(real_q), "distribution_spec_sha256": sha256_json(spec),
               "real_to_real": real_to_real, "results": results,
               "measured_code_sha": source_code_sha(),
               "generated_utc": datetime.now(timezone.utc).isoformat()}
    if write:
        name = "C_align_" + "_".join(versions) + ".json"
        _write(state / "stages" / name, payload)
        _write(state / "stages" / "C_align.json", payload)
    return payload


def _version_rank(arm):
    return (
        -float(arm.get("all_effective_correct_rate") or 0.0),
        -float(arm.get("boundary_accuracy") or 0.0),
        str(arm.get("version")),
    )


def select_versions(state_dir=None):
    """Apply the pre-registered B/G/P development selection rules."""
    state = _state(state_dir)
    b_align = _json(state / "stages" / "B_align.json")
    b_arms = {k: v for k, v in b_align["arms"].items() if k.startswith("B4-")}
    if not b_arms:
        raise RuntimeError("B4 development arms missing")
    b_order = sorted(b_arms, key=lambda name: _version_rank(b_arms[name]))
    b_star = b_order[0]
    b_ranking = [{
        "version": b_arms[name].get("version"), "arm": name,
        "strict_em": b_arms[name].get("all_effective_correct_rate"),
        "boundary_accuracy": b_arms[name].get("boundary_accuracy"),
        "acceptance_rate": b_arms[name].get("acceptance_rate"),
        "cpu_mean_ms": (b_arms[name].get("cpu_ms_per_region") or {}).get("mean"),
    } for name in b_order]
    g_candidates = {}
    for version in ("G0", "G1", "G2"):
        payload = _json(state / "stages" / f"C_align_{version}.json")
        row = payload["results"][version]
        dist = row["distribution"]
        g_candidates[version] = {
            "hard_quality_all_pass": row.get("hard_quality_all_pass"),
            "mean_core_tv": dist.get("mean_core_tv"),
            "max_joint_tv": dist.get("max_joint_tv"),
            "support_missing_bins": dist.get("support_missing_bins"),
            "generation_cost_ms": row.get("generation_cost_ms"),
        }
    g_star, g_ranking = distributions_mod().select_generator(g_candidates)
    p_rows = {}
    for name in ("P1-v1-cheap-geometry", "P2-v1-enhanced-visual"):
        ev = _json(state / "policy" / "real_fit" / name / "policy_evaluation.json")
        m = ev["policy"]["metrics"]
        base = ev["baselines"]["P0"]["metrics"]
        checks = {
            "retained_U_ge_95pct": (m.get("retained_U_rate") is not None
                                    and m["retained_U_rate"] >= .95),
            "fixed_not_reduced": (m.get("retained_fixed") is not None
                                  and m["retained_fixed"] >= m.get("original_fixed", 0)),
            "lost_not_increased": m.get("lost") is not None and m["lost"] <= base["lost"],
            "critical_lost_not_increased": (m.get("critical_lost") is not None
                                            and m["critical_lost"] <= base["critical_lost"]),
            "invalid_cost_avoided_ge_25pct": (
                m.get("invalid_cost_avoidance_rate") is not None
                and m["invalid_cost_avoidance_rate"] >= .25),
            "incremental75_positive": (
                m["cost"]["75"].get("incremental_ms") is not None
                and m["cost"]["75"]["incremental_ms"] > 0),
            "cpu_measured": (
                ev["worker"].get("failed_decisions") == 0
                and ev["worker"].get("median_full_pass_ms") is not None),
            "not_all_reject": (m.get("A", 0) > 0 and (m.get("early_reject_rate") or 0) < 1),
        }
        p_rows[name] = {
            "checks": checks, "passed_all": all(checks.values()),
            "checks_passed": sum(bool(v) for v in checks.values()),
            "invalid_cost_avoidance_rate": m.get("invalid_cost_avoidance_rate"),
            "incremental75_ms": m["cost"]["75"].get("incremental_ms"),
        }
    p_order = sorted(
        p_rows, key=lambda name: (
            not p_rows[name]["passed_all"], -p_rows[name]["checks_passed"],
            -(p_rows[name]["invalid_cost_avoidance_rate"] if
              p_rows[name]["invalid_cost_avoidance_rate"] is not None else -1.0),
            name))
    p_star = p_order[0]
    selection = {
        "schema": "hd.r010.final_selection.v1",
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "B": {"selected": b_star, "rule": ("highest development all-effective correct rate; "
                                           "then boundary accuracy; then earlier version"),
              "ranking": b_ranking},
        "G": {"selected": g_star,
              "rule": ("hard quality all pass -> lower mean core TV -> lower max joint TV -> "
                       "fewer missing support bins -> lower cost -> earlier version"),
              "candidates": g_candidates, "ranking": g_ranking},
        "P": {"selected": p_star,
              "rule": ("Real-Fit pre-registered quality/cost gates; then more gates passed, "
                       "higher invalid-cost avoidance and measured timing"),
              "candidates": p_rows},
        "thresholds": {
            "distribution_mean_core_tv": .10, "distribution_single_core_tv": .20,
            "distribution_joint_tv": .25,
            "retained_U_rate": .95, "invalid_cost_avoided_rate": .25,
            "incremental75_ms": ">0", "paddleocr_positive_gain_required": False,
        },
        "seeds": {
            "real_split": 20270102, "real_to_real": 20270103,
            "cluster_bootstrap": 20270104, "natural_content": 20270105,
            "random_filter": 20270106, "source_bootstrap": 20270107,
        },
        "baselines": ["P0-ALWAYS-PASS", "P-ALL-REJECT", "P-RANDOM"],
        "policy_versions": ["P1-v1-cheap-geometry", "P2-v1-enhanced-visual"],
        "generator_versions": ["G0", "G1", "G2"],
        "assembly_versions": ["B0", "B1", "B2", "B3", "B4-v1", "B4-v2", "B4-v3"],
    }
    return selection


def distributions_mod():
    from heuristicdoc.simulator import distributions
    return distributions


def _freeze_input_paths(state):
    return [
        "data/real_split_manifest.json", "data/real_fit_features.json",
        "data/real_fit_profile.json", "data/distribution_spec.json",
        "data/final_selection.json", "data/split_summary.json",
        "data/split_lock.json", "data/split_reproduction.json",
        "data/environment.json", "data/revision_ledger.json",
        "data/engineering_incidents.json", "data/stage_commits.json",
        "stages/B_align.json", "stages/B_align_v1_initial.json",
        "stages/B_align_v2.json", "stages/B_oracle.json",
        "stages/C_align_G0.json", "stages/C_align_G1.json",
        "stages/C_align_G2.json", "stages/C_real_to_real.json",
        "stages/D_random.json", "stages/D_bootstrap_real_fit.json",
        "stages/D_empty_path.json",
        "stages/D_replay_real_fit_P2-v1-enhanced-visual.json",
        "challenge/dev/baseline/summary.json",
        "challenge/dev/baseline/manifest.jsonl",
        "challenge/dev/baseline/validation.json",
        "challenge/dev/validated/summary.json",
        "challenge/dev/validated/manifest.jsonl",
        "challenge/dev/validated/validation.json",
        "natural/natural_dev/plans.json",
        "natural/natural_dev/G0/summary.json",
        "natural/natural_dev/G0/manifest.jsonl",
        "natural/natural_dev/G1/summary.json",
        "natural/natural_dev/G1/manifest.jsonl",
        "natural/natural_dev/G2/summary.json",
        "natural/natural_dev/G2/manifest.jsonl",
        "policy/real_fit/P1-v1-cheap-geometry/policy_evaluation.json",
        "policy/real_fit/P1-v1-cheap-geometry/P1-v1-cheap-geometry.summary.json",
        "policy/real_fit/P1-v1-cheap-geometry/P1-v1-cheap-geometry.decisions.jsonl",
        "policy/real_fit/P2-v1-enhanced-visual/policy_evaluation.json",
        "policy/real_fit/P2-v1-enhanced-visual/P2-v1-enhanced-visual.summary.json",
        "policy/real_fit/P2-v1-enhanced-visual/P2-v1-enhanced-visual.decisions.jsonl",
        "c_g1_gen.log", "c_g1d_gen.log", "c_g1e_gen.log", "c_g2_gen.log",
        "c3_g2_gen.log", "c5_g2_gen.log", "c_g0_align2.log", "c_g1e_align.log",
        "d_p1_v1c.log", "d_p1_timed.log",
    ]


def freeze_stage(state_dir=None, *, receipt_path=None, write=False):
    from heuristicdoc.simulator import runtime
    state = _state(state_dir)
    receipt_path = Path(receipt_path or os.environ.get("R010_FREEZE_RECEIPT")
                        or FREEZE_RECEIPT_DEFAULT)
    reveal = state / "reveal_state.json"
    if reveal.is_file():
        revealed = _json(reveal).get("revealed") or {}
        if "unified_holdout" in revealed:
            raise RuntimeError("holdout already revealed; unified freeze is too late")
    existing_holdout = [rel for rel in (
        "challenge/holdout", "natural/natural_holdout", "data/real_audit_features.json")
        if (state / rel).exists()]
    if existing_holdout:
        raise RuntimeError("holdout artifacts already exist before freeze: "
                           + repr(existing_holdout))
    identity = runtime.git_identity()
    if not identity["git_tree_clean"]:
        raise RuntimeError("freeze requires a clean tree")
    if identity["git_branch"] != "experiment/r010-xtx":
        raise RuntimeError("freeze requires experiment/r010-xtx")
    selection = select_versions(state)
    current = _json(state / "data" / "final_selection.json")
    for key, value in (("B", selection["B"]["selected"]), ("G", selection["G"]["selected"]),
                       ("P", selection["P"]["selected"])):
        if current.get(key, {}).get("selected") != value:
            raise RuntimeError("final_selection.json no longer matches development evidence: " + key)
    test_receipt = receipt_path.parent / "test_receipt.json"
    if not test_receipt.is_file():
        raise RuntimeError("final test receipt missing before freeze")
    tests = _json(test_receipt)
    if tests.get("exit_code") != 0 or tests.get("all_passed") is not True:
        raise RuntimeError("final test receipt is not completely passing")
    hashes = {rel: runtime.sha_file(state / rel) for rel in _freeze_input_paths(state)
              if (state / rel).is_file()}
    missing = [rel for rel in _freeze_input_paths(state) if not (state / rel).is_file()]
    if missing:
        raise FileNotFoundError("freeze inputs missing: " + repr(missing))
    hashes["tests/final_test_receipt.json"] = runtime.sha_file(test_receipt)
    frozen_selection = {
        "B": selection["B"]["selected"], "G": selection["G"]["selected"],
        "P": selection["P"]["selected"],
        "B_rule": selection["B"]["rule"], "G_rule": selection["G"]["rule"],
        "P_rule": selection["P"]["rule"],
        "thresholds": selection["thresholds"], "seeds": selection["seeds"],
        "baselines": selection["baselines"],
        "policy_versions": selection["policy_versions"],
        "generator_versions": selection["generator_versions"],
        "assembly_versions": selection["assembly_versions"],
        "selection_file_sha256": runtime.sha_file(state / "data" / "final_selection.json"),
    }
    failures = [
        "G0/G1/G2 do not meet the pre-registered distribution thresholds on Real-Fit "
        "(mean core TV and max single/joint TV); DISTRIBUTION_HOLD.",
        "P1-v1-cheap-geometry avoids less than 25% of originally invalid RM cost on Real-Fit.",
        "P2-v1-enhanced-visual still has negative Partial Margin versus the T baseline; "
        "no positive PaddleOCR-VL economic claim is permitted.",
    ]
    notes = [
        "A-D unified freeze before any Balanced/Natural holdout or Real-Audit reveal.",
        "Frozen selection uses Real-Fit development evidence only; Real-Audit is a newly "
        "locked internal audit split of previously exposed Z+Adapt data.",
    ]
    payload = {
        "would_write": not write, "receipt_path_public": receipt_path.name,
        "git_head_sha": identity["git_head_sha"], "git_tree_clean": identity["git_tree_clean"],
        "selection": frozen_selection, "input_hashes": hashes,
        "tests": {"exit_code": tests.get("exit_code"), "all_passed": tests.get("all_passed")},
    }
    if not write:
        return payload
    if receipt_path.exists():
        raise FileExistsError("freeze receipt already exists; refusing to overwrite")
    receipt = runtime.freeze_receipt(
        state, receipt_path, task_base_sha=R010_BASE_SHA, r009_final_head=R009_FINAL_HEAD,
        version="R010-A-D-unified-freeze-v1", input_hashes=hashes,
        selection=frozen_selection, failures=failures, notes=notes)
    payload["receipt_sha256"] = runtime.sha_file(receipt_path)
    payload["created_utc"] = receipt["created_utc"]
    payload["would_write"] = False
    return payload


def evaluate_stage(state_dir=None, *, receipt_path=None, resume=False):
    from . import audit
    return audit.audit(state_dir, receipt_path, resume=resume)


def report_stage(state_dir=None, *, receipt_path=None, write=False, out_dir=None):
    from . import report
    return report.build_report(state_dir=state_dir, receipt_path=receipt_path,
                               write=write, out_dir=out_dir)


def dispatch(args):
    state = getattr(args, "state_dir", None)
    if args.command == "oracle":
        return oracle_stage(getattr(args, "split", None) or "dev", state)
    if args.command == "align":
        if getattr(args, "version", None) in ("G0", "G1", "G2"):
            return c_evaluate((args.version,), state)
        return align_stage(getattr(args, "split", None) or "dev", state)
    if args.command == "policy":
        from . import dstudy
        from heuristicdoc.simulator.policy import P1_V1
        return dstudy.run_policy_worker_eval(
            split=getattr(args, "split", None) or "real_fit",
            policy_version=getattr(args, "version", None) or P1_V1,
            state_dir=state, repeat=getattr(args, "repeat", 1),
            warmup=getattr(args, "warmup", 0),
            tag=getattr(args, "version", None) or P1_V1,
            out_name=getattr(args, "version", None) or P1_V1)
    if args.command == "replay":
        from . import dstudy
        from heuristicdoc.simulator.policy import P2_V1
        version = getattr(args, "version", None) or P2_V1
        return dstudy.replay_saved_evaluation(
            split=getattr(args, "split", None) or "real_fit",
            policy_version=version, out_name=version, tag=version, state_dir=state)
    if args.command == "freeze":
        return freeze_stage(state, write=getattr(args, "write", False))
    if args.command == "evaluate":
        return evaluate_stage(state)
    if args.command == "report":
        return report_stage(state, write=getattr(args, "write", False))
    raise NotImplementedError("stage command not implemented yet: " + args.command)
