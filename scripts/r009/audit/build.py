"""Build the private revision aggregate used by both public report artifacts."""
from __future__ import annotations

import argparse
from copy import deepcopy
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import sys

from . import economics, facts, real, reference, synthetic
from .validators import AuditInvariantError


def _read_json(path):
    return json.loads(Path(path).read_text("utf-8-sig"))


def _read_jsonl(path):
    return [json.loads(line) for line in Path(path).read_text("utf-8-sig").splitlines()
            if line.strip()]


def _strip_private(value):
    if isinstance(value, dict):
        return {k: _strip_private(v) for k, v in value.items()
                if k not in ("model_dir", "private_path", "source_path")}
    if isinstance(value, list):
        return [_strip_private(v) for v in value]
    return value


def _gates(real_result):
    hl = real_result["views"]["HL"]
    arms = {a["arm"]: a for a in hl["arms"]}
    rm, t = arms["RM"], arms["T"]
    q = hl["Q"]
    a = rm["A_all"]
    aq = rm["accept_q"]
    u = rm["correct_accept"]
    em_drop = t["replay_em"] - rm["replay_em"]
    cer_delta = rm["replay_cer"] - t["replay_cer"]
    gate = {
        "Q>=100": {"threshold": ">=100", "actual": q, "passed": q >= 100},
        "Q_sources>=30": {"threshold": ">=30", "actual": hl["Q_sources"],
                          "passed": hl["Q_sources"] >= 30},
        "HL_each_evaluable": {
            "threshold": "H and L both have Q>0",
            "actual": {"H_Q": real_result["views"]["H"]["Q"],
                       "L_Q": real_result["views"]["L"]["Q"]},
            "passed": real_result["views"]["H"]["Q"] > 0 and real_result["views"]["L"]["Q"] > 0,
        },
        "A_q>=30": {"threshold": ">=30", "actual": aq, "passed": aq >= 30},
        "A_q_sources>=10": {"threshold": ">=10", "actual": hl["A_q_sources"],
                            "passed": hl["A_q_sources"] >= 10},
        "U/Q>=5%": {"threshold": ">=0.05", "numerator": u, "denominator": q,
                    "actual": u / q if q else None, "passed": bool(q and u / q >= .05)},
        "accepted_T_correct>=20": {"threshold": ">=20", "actual": rm["accepted_t_correct"],
                                   "passed": rm["accepted_t_correct"] >= 20},
        "A_q/A>=50%": {"threshold": ">=0.5", "numerator": aq, "denominator": a,
                       "actual": aq / a if a else None, "passed": bool(a and aq / a >= .5)},
        "RM_replay_EM_drop<=1pp": {
            "threshold": "<=0.01", "actual": em_drop, "T": t["replay_em"],
            "RM": rm["replay_em"], "passed": em_drop <= .01},
        "RM_replay_CER_delta<=0.002": {
            "threshold": "<=0.002", "actual": cer_delta, "T": t["replay_cer"],
            "RM": rm["replay_cer"], "passed": cer_delta <= .002},
        "lost/t_correct<=1%": {
            "threshold": "<=0.01", "numerator": rm["lost"], "denominator": rm["t_correct"],
            "actual": rm["lost"] / rm["t_correct"] if rm["t_correct"] else None,
            "passed": bool(rm["t_correct"] and rm["lost"] / rm["t_correct"] <= .01)},
        "critical_lost==0": {"threshold": "==0", "actual": rm["critical_lost"],
                             "passed": rm["critical_lost"] == 0},
        "official_quality_check": {"threshold": "required", "actual": "NOT_RUN",
                                   "passed": False, "reason": "no full replacement official replay"},
        "75pct_net_space_positive": {"threshold": ">0", "actual": "unknown; known-forward upper bound negative",
                                     "passed": False, "reason": "required cost components not timed"},
        "D_injection_verified": {"threshold": "required", "actual": "NOT_RUN",
                                  "passed": False},
    }
    passed_except_official = all(v["passed"] for k, v in gate.items()
                                  if k not in ("official_quality_check", "75pct_net_space_positive",
                                               "D_injection_verified"))
    gate["passed_except_official"] = passed_except_official
    gate["all_required"] = all(v["passed"] for v in gate.values()
                               if isinstance(v, dict) and "passed" in v)
    return gate


def build(*, state, r008_private, audit_dir, base_sha, measured_sha,
          full2=None, gt=None, font_dir=None, test_receipt=None,
          skip_reference=False):
    state, r008_private, audit_dir = Path(state), Path(r008_private), Path(audit_dir)
    cases = _read_jsonl(state / "synthetic2/cases.jsonl")
    synth_preds = _read_jsonl(state / "synthetic2_eval.predictions.jsonl")
    trim_preds = _read_jsonl(state / "synthetic2_eval_trim.predictions.jsonl")
    work = _read_jsonl(state / "index/c5_work.jsonl")
    refs_list = _read_jsonl(state / "index/c5_reference_private.jsonl")
    teacher = _read_jsonl(state / "index/c5_teacher_private.jsonl")
    preds = _read_jsonl(state / "predict_v0.jsonl")
    pages = _read_jsonl(state / "index/pages_manifest.jsonl")
    refs = {r["slot"]: r for r in refs_list}
    # The model path is not part of a public aggregate.
    accepted_summary = {}
    for key, name in (("r2_old", "synthetic_eval.json"),
                      ("r3_final", "synthetic2_eval.json"),
                      ("r4_trim", "synthetic2_eval_trim.json")):
        path = state / name
        if path.exists():
            accepted_summary[key] = _strip_private(_read_json(path))
    failed_report = audit_dir / "r009_synthetic_eval_failed_round1.json"
    if failed_report.exists():
        accepted_summary["r1_failed"] = _strip_private(_read_json(failed_report))
    synth = synthetic.build(cases, synth_preds, trim_predictions=trim_preds,
                            images_dir=state / "synthetic2/images", font_dir=font_dir,
                            acceptance_report=accepted_summary)
    synth["protocol"] = facts.SYNTHETIC_PROTOCOL
    real_result = real.build(work, refs_list, teacher, preds, pages)
    economics_result = economics.build(
        work, refs, teacher, preds, r008_private, audit_dir / "strict_clock.json",
        state / "ledger.sqlite3", state / "ledger_test.sqlite3", cases, preds)
    synth["ledger"] = economics_result["budget"]
    geometry = {"status": "NOT_RUN"}
    if not skip_reference and full2 and gt:
        geometry = {"status": "RECOMPUTED", **reference.audit(r008_private, full2, gt)}
    tests = _read_json(test_receipt) if test_receipt and Path(test_receipt).exists() else None
    gates = _gates(real_result)
    aggregate = {
        "schema": "hd.r009.revise.aggregate.v1",
        "task": "R009", "revision": "R009-REVISE-01",
        "status": "PARTIAL", "decision": "QUALITY_HOLD",
        "flags": [
            "QUALITY_HOLD", "PROTOCOL_NONCOMPLIANT", "HOLDOUT_CONTAMINATED",
            "VSTAR_FREEZE_UNCERTIFIED", "COST_NEGATIVE_UPPER_BOUND",
            "B1_SMOKE_EVIDENCE_GAP",
        ],
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "base_sha": base_sha, "measured_sha": measured_sha,
        "new_model_calls": 0, "new_official_scores": 0,
        "merge": False, "start_r010": False,
        "versions": facts.VERSIONS,
        "original_artifacts": facts.ORIGINAL_ARTIFACT_HASHES,
        "original_experiment": {
            "base_sha": facts.VERSIONS["original_task_base"],
            "head": facts.VERSIONS["original_experiment_head"],
            "measured_claim": facts.VERSIONS["original_measured_claim"],
            "pipeline_nodes": {
                "index": "2d0a03c99403d9fa670bb4dbb479d901886a1a4d",
                "ledger_replay_r2": "3c6744bf693a72c12c1782c119ab5acc2b75db1a",
                "r3_s2": "60e28e7ce4edca8bccb966fe4537763e7ce1c937",
                "r4_trim": "f755572cb6807f3f6f21af7d5364c19957fe067a",
                "final_v0_prediction": "2175f07fac568c9adcf7c5d777df2301d9743ba0",
                "evaluation_start": "2f4483a8ff9b7f3daa3c82ddccd7224fd021da48",
                "report_generation": "17b4fb860a7ab0d9d5f7574bc6ac6076184fd293",
            },
            "results_sha256": facts.VERSIONS["original_results_sha256"],
            "review_sha256_normalized": facts.VERSIONS["original_review_sha256_normalized"],
            "review_sha256_raw": facts.VERSIONS["original_review_sha256_raw"],
        },
        "timeline": {
            "stages": facts.STAGES,
            **facts.TIMELINE_FACTS,
        },
        "p0_1_conflict": facts.P0_CONFLICT,
        "synthetic": synth,
        "real": real_result,
        "ocr_implementation": facts.OCR_IMPLEMENTATION,
        "economics": economics_result,
        "reference_geometry": geometry,
        "forensics": {
            "replay": facts.REPLAY_FACTS,
            "r008_legacy": facts.R008_LEGACY,
        },
        "gates": gates,
        "tests": tests,
        "limitations": [
            "R006 official cache has complete 1,651-page P0R, but XP-3/XP-5 original primary never completed; U+FFFD remains.",
            "R009 has no full-page replacement Markdown and no new official score; no E live run.",
            "Real H+L reference has no frozen per-line GT, so line-level EM and assembly-vs-OCR attribution remain unknown.",
            "The V* freeze and the R008 read order are not independently certified; file mtime and code order are insufficient.",
            "CPU screening, cutting, assembly, fallback and M whole-region timing were not recorded; full net saving is null.",
            "The five fallback pages are recoverable as P0R, but two have no clean original primary output.",
            "B1 smoke and some debug-probe execution are unknown; the main ledger has no probe row.",
            "The official cv2/floor preprocessing fix and any rerun with it are future work; this revision has zero new inference.",
        ],
    }
    # Avoid private paths and unstable NaN in the shared aggregate.
    body = json.dumps(aggregate, ensure_ascii=False, allow_nan=False)
    if any(token in body for token in ("\\\\Users\\\\", "/Users/", "AppData")):
        raise AuditInvariantError("aggregate appears to contain a private path")
    return aggregate


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--r008-private", type=Path, required=True)
    parser.add_argument("--audit-dir", type=Path, required=True)
    parser.add_argument("--base-sha", required=True)
    parser.add_argument("--measured-sha", required=True)
    parser.add_argument("--full2", type=Path)
    parser.add_argument("--gt", type=Path)
    parser.add_argument("--font-dir", type=Path)
    parser.add_argument("--test-receipt", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--skip-reference", action="store_true")
    args = parser.parse_args(argv)
    try:
        result = build(
            state=args.state, r008_private=args.r008_private, audit_dir=args.audit_dir,
            base_sha=args.base_sha, measured_sha=args.measured_sha,
            full2=args.full2, gt=args.gt, font_dir=args.font_dir,
            test_receipt=args.test_receipt, skip_reference=args.skip_reference,
        )
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2)
                            + "\n", encoding="utf-8", newline="\n")
        print("R009_AUDIT_AGGREGATE", json.dumps({
            "status": result["status"], "decision": result["decision"],
            "base_sha": result["base_sha"], "measured_sha": result["measured_sha"],
            "synthetic": result["synthetic"]["accepted88_attribution"]["primary"],
            "real_HL": result["real"]["reference"]["groups"]["HL"],
            "new_model_calls": result["new_model_calls"],
        }, ensure_ascii=False))
        return 0
    except Exception as exc:
        print("R009_AUDIT_BUILD_STOP", type(exc).__name__, str(exc)[:500], file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
