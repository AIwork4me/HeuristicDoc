"""Build the R009-REVISE-02 private aggregate from raw sealed artifacts."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

from . import build as base_build
from . import revise02, synthetic
from .validators import AuditInvariantError


def _jsonl(path):
    return [json.loads(line) for line in Path(path).read_text("utf-8-sig").splitlines()
            if line.strip()]


def build_final(*, state, r008_private, audit_dir, base_sha, measured_sha,
                full2, gt, font_dir=None, test_receipt=None, skip_reference=False):
    state, r008_private, audit_dir = Path(state), Path(r008_private), Path(audit_dir)
    aggregate = base_build.build(
        state=state, r008_private=r008_private, audit_dir=audit_dir,
        base_sha=base_sha, measured_sha=measured_sha, full2=full2, gt=gt,
        font_dir=font_dir, test_receipt=test_receipt, skip_reference=skip_reference)
    cases = _jsonl(state / "synthetic2/cases.jsonl")
    predictions = _jsonl(state / "synthetic2_eval.predictions.jsonl")
    refs = _jsonl(state / "index/c5_reference_private.jsonl")
    teacher = _jsonl(state / "index/c5_teacher_private.jsonl")
    preds = _jsonl(state / "predict_v0.jsonl")
    qrows = [r for r in refs if r.get("reference_state") == "accept"
             and r.get("group") in ("H", "L")]
    _, quality = synthetic.load_frozen_modules()
    audits = revise02.build_revise02(
        state=state, cases=cases, predictions=predictions, qrows=qrows, refs=refs,
        teacher=teacher, preds=preds, quality=quality,
        economics=aggregate["economics"],
        ocr_metadata=aggregate["ocr_implementation"].get("metadata"),
        ocr_summary=aggregate["ocr_implementation"].get("summary"),
        font_dir=font_dir)
    aggregate["schema"] = "hd.r009.revise.aggregate.v2"
    aggregate["revision"] = "R009-REVISE-02"
    aggregate["status"] = "PARTIAL"
    aggregate["decision"] = "QUALITY_HOLD"
    aggregate["flags"] = [
        "QUALITY_HOLD", "COST_HOLD", "EVIDENCE_LIMITATIONS",
        "PROTOCOL_NONCOMPLIANT", "HOLDOUT_CONTAMINATED",
        "VSTAR_FREEZE_UNCERTIFIED", "B1_SMOKE_EVIDENCE_GAP",
    ]
    aggregate["generated_utc"] = datetime.now(timezone.utc).isoformat()
    aggregate["new_training_runs"] = 0
    aggregate["new_gpu_inference"] = 0
    aggregate["new_npu_inference"] = 0
    aggregate["new_external_model_calls"] = 0
    aggregate["revise_02"] = audits
    r006_path = Path(__file__).resolve().parents[3] / "reports" / "r006" / "results.json"
    if r006_path.is_file():
        r006 = json.loads(r006_path.read_text("utf-8-sig"))
        perf = r006.get("full2_performance_observed") or {}
        aggregate["historical_r006_baseline"] = {
            "label": "HISTORICAL R006 / NOT A NEW R009 MEASUREMENT",
            "pages": (r006.get("official_full") or {}).get("pages"),
            "overall": aggregate["forensics"]["replay"]["r006_official"]["overall"],
            "page_seconds_sum": perf.get("page_seconds_sum"),
            "page_seconds_mean": perf.get("page_seconds_mean"),
            "peak_dedicated_mib": perf.get("peak_dedicated_mib"),
            "source": "reports/r006/results.json",
        }
    aggregate["limitations"] = list(aggregate.get("limitations") or []) + [
        "R009 remains PARTIAL / QUALITY_HOLD with COST_HOLD and EVIDENCE_LIMITATIONS; "
        "this revision adds no model inference or official score.",
        "P1/P2 attribution is limited to sealed images, fonts and texts; the real set has "
        "no independent per-line GT and the model logs do not contain CTC timestep counts.",
        "P4's 42 rows are arithmetic COUNTERFACTUAL / NOT MEASURED scenarios, not hardware timings.",
    ]
    body = json.dumps(aggregate, ensure_ascii=False, allow_nan=False)
    for token in ("\\\\Users\\\\", "/Users/", "AppData", "C:\\\\Windows"):
        if token in body:
            raise AuditInvariantError("private path token leaked into R009 aggregate")
    return aggregate


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--r008-private", type=Path, required=True)
    parser.add_argument("--audit-dir", type=Path, required=True)
    parser.add_argument("--full2", type=Path)
    parser.add_argument("--gt", type=Path)
    parser.add_argument("--font-dir", type=Path)
    parser.add_argument("--test-receipt", type=Path)
    parser.add_argument("--base-sha", required=True)
    parser.add_argument("--measured-sha", required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--skip-reference", action="store_true")
    args = parser.parse_args(argv)
    try:
        result = build_final(
            state=args.state, r008_private=args.r008_private, audit_dir=args.audit_dir,
            base_sha=args.base_sha, measured_sha=args.measured_sha,
            full2=args.full2, gt=args.gt, font_dir=args.font_dir,
            test_receipt=args.test_receipt, skip_reference=args.skip_reference)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(
            json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2) + "\n",
            encoding="utf-8", newline="\n")
        print("R009_FINAL_AGGREGATE", json.dumps({
            "revision": result["revision"], "status": result["status"],
            "decision": result["decision"], "measured_sha": result["measured_sha"],
            "coverage": result["revise_02"]["P0_report_consistency"]["character_coverage"],
            "rm_open": result["revise_02"]["P0_report_consistency"]["rm_open"]["new_accept"],
            "scenarios": result["revise_02"]["P4_economics_boundary"]["scenario_count"],
        }, ensure_ascii=False))
        return 0
    except Exception as exc:
        print("R009_FINAL_BUILD_STOP", type(exc).__name__, str(exc)[:700], file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
