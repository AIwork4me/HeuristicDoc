"""R007 post-review offline revision audit. No model, student prediction, or scoring calls.

The audit reads only sealed R007 artifacts, the private GT/manifest used by the existing
evaluator-only judges, and R006 historical aggregates. It emits aggregate counts and
digests; it never emits page identities, per-page rows, GT text, or private paths.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

from scripts.r007 import judge, real_judge

SCHEMA = "hd.r007.revision_audit.v1"
CATEGORY_ORDER = ("candidate_not_generated", "geometry_reject", "risk_reject",
                  "out_of_scope_miss", "unknown")
CANDIDATE_GATES = ("too_few_text_lines", "no_safe_blocks", "missing_image")
MISSING_REASONS = {
    "R0": "not run on S or real C; only Dev baseline comparisons were executed",
    "M": "M is a veto after R accepts; no standalone M-only arm was run",
    "R+M": "R selected; R+M not run on S or real C",
}


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path):
    return sha256_bytes(Path(path).read_bytes())


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def load_jsonl(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines()
            if line.strip()]


def utc_iso(value):
    return datetime.fromtimestamp(float(value), timezone.utc).isoformat()


def file_times(path):
    st = Path(path).stat()
    return {"mtime_utc": utc_iso(st.st_mtime), "ctime_utc": utc_iso(st.st_ctime)}


def file_digest_facts(path):
    return {"sha256": sha256_file(path), "bytes": Path(path).stat().st_size}


def git_commits(repo, paths):
    proc = subprocess.run(
        ["git", "-C", str(repo), "log", "--reverse", "--format=%H|%cI|%s", "--", *paths],
        capture_output=True, text=True, check=True)
    out = []
    for line in proc.stdout.splitlines():
        if not line.strip():
            continue
        sha, date, subject = line.split("|", 2)
        dt = datetime.fromisoformat(date).astimezone(timezone.utc)
        out.append({"sha": sha, "committer_utc": dt.isoformat(), "subject": subject})
    return out


def aggregate_prediction(truth, predictions):
    got = judge.evaluate(truth, predictions)
    keys = ("pages", "sources", "positive_pages", "negative_pages",
            "positive_strict_correct", "positive_taken", "positive_wrong_accept",
            "positive_wrongly_refused", "negative_bad_accept", "negative_correct_reject",
            "missing_predictions", "strict_success_rate_of_taken_positive",
            "strict_success_rate_of_all_pages", "sources_with_strict_success")
    out = {k: got.get(k) for k in keys}
    out["reasons"] = dict(sorted((got.get("reasons") or {}).items()))
    return out


def classify_refusal(reason, risk, blocks):
    """Map an eligible sealed refusal to the first locatable failure category."""
    blocks = blocks or []
    if reason in CANDIDATE_GATES and not blocks:
        return "candidate_not_generated"
    if not blocks and (reason == "invalid_geometry" or "invalid_geometry" in (risk or [])):
        return "geometry_reject"
    if reason and not blocks:
        return "risk_reject"
    return "unknown"


def _holdout(truth):
    wanted = {f"dev-pos-{i:03d}" for i in range(15, 20)} | {
        f"dev-neg-{i:03d}" for i in range(15, 20)}
    return [t for t in truth if t["source"] in wanted]


def generator_audit(repo, dev_truth, s_truth):
    text = (repo / "scripts/r007/synthetic.py").read_text(encoding="utf-8")
    sig = re.search(r"def template_signature\(.*?\n(?=\n\ndef |\Z)", text, re.S)
    sig_text = sig.group(0) if sig else ""
    fonts = Counter([r["style"]["font"] for r in dev_truth + s_truth])
    kinds = {"dev": dict(Counter(r["kind"] for r in dev_truth)),
             "S": dict(Counter(r["kind"] for r in s_truth))}
    style_keys = ("font_size", "line_gap", "paragraph_gap", "indent_em", "paragraphs",
                  "margin_left", "margin_right")
    dev_pos = {tuple(r["style"][k] for k in style_keys)
               for r in dev_truth if r["expected_take"]}
    s_pos = {tuple(r["style"][k] for k in style_keys)
             for r in s_truth if r["expected_take"]}
    def sources(rows):
        return {r["source"] for r in rows}
    def templates(rows):
        return {r["template_sha256"] for r in rows}
    def contents(rows):
        return {r["content_sha256"] for r in rows}
    return {
        "pages": {"dev": len(dev_truth), "S": len(s_truth)},
        "claimed_sources": {"dev": len(sources(dev_truth)), "S": len(sources(s_truth))},
        "source_overlap": len(sources(dev_truth) & sources(s_truth)),
        "template_hash_overlap": len(templates(dev_truth) & templates(s_truth)),
        "content_hash_overlap": len(contents(dev_truth) & contents(s_truth)),
        "single_font_family_for_all_pages": len(fonts) == 1,
        "fonts": dict(fonts),
        "positive_style_tuple_count": {"dev": len(dev_pos), "S": len(s_pos)},
        "positive_style_tuple_overlap": len(dev_pos & s_pos),
        "kind_counts": kinds,
        "one_positive_renderer": len(re.findall(r"^def render_positive\(", text, re.M)) == 1,
        "one_negative_renderer": len(re.findall(r"^def make_negative\(", text, re.M)) == 1,
        "fixed_canvas_1200x1700": bool(re.search(r"^W, H = 1200, 1700$", text, re.M)),
        "template_signature_source_salted": ("source_family" in sig_text
                                             and 'family:' in sig_text
                                             and "source" in sig_text),
        "negative_branch_count": len({r["kind"] for r in s_truth if not r["expected_take"]}),
        "source_used_for_seed": "def new_rng(" in text and "source" in text,
        "near_duplicate_audit_evidence": None,
        "near_duplicate_reason": "no sealed result computes pixel or structural near-duplicates; "
                                 "only salted exact source/template/content hashes exist",
        "independent_source_requirement_met": False,
        "independence_note": "Dev and S share one procedural generator, one font family, and the "
                             "same positive renderer and eight negative branches. The template "
                             "signature embeds a source-specific family hash, so hashes are "
                             "disjoint by construction. S's 120 sources are 120 seeded pages, "
                             "not 120 independent parent templates or source families.",
    }


def b_audit(repo, private, gt_path):
    dev_truth = load_jsonl(private / "synthetic/dev/truth.jsonl")
    s_truth = load_jsonl(private / "synthetic/S/truth.jsonl")
    pred = {name: load_jsonl(private / f"{name}.jsonl")
            for name in ("dev-pred-R0", "dev-pred-R", "dev-pred-RM", "S-pred-R")}
    b_stage = load_json(private / "b-stage.json")
    dev_hold = _holdout(dev_truth)
    dev_hold_ids = {r["id"] for r in dev_hold}
    res = {
        "dev": {
            "R0": aggregate_prediction(dev_truth, pred["dev-pred-R0"]),
            "R": aggregate_prediction(dev_truth, pred["dev-pred-R"]),
            "R+M": aggregate_prediction(dev_truth, pred["dev-pred-RM"]),
        },
        "dev_holdout_60": {
            "R0": aggregate_prediction(dev_hold, [p for p in pred["dev-pred-R0"] if p["id"] in dev_hold_ids]),
            "R": aggregate_prediction(dev_hold, [p for p in pred["dev-pred-R"] if p["id"] in dev_hold_ids]),
            "R+M": aggregate_prediction(dev_hold, [p for p in pred["dev-pred-RM"] if p["id"] in dev_hold_ids]),
        },
        "S": {"R": aggregate_prediction(s_truth, pred["S-pred-R"])},
        "teacher": {
            "Dev": judge.teacher_metrics(dev_truth, load_jsonl(private / "teacher/dev-teacher.jsonl")),
            "S": judge.teacher_metrics(s_truth, load_jsonl(private / "teacher/S-teacher.jsonl")),
        },
    }
    r_pred = pred["dev-pred-R"]
    rm_pred = pred["dev-pred-RM"]
    scores = [p["m_score"] for p in rm_pred if "m_score" in p]
    r_taken = {p["id"] for p in r_pred if p["take"]}
    scored = {p["id"] for p in rm_pred if "m_score" in p}
    m = load_json(private / "m-model.json")
    threshold = float(m.get("threshold", 0.5))
    res["M"] = {
        "model_sha256": sha256_file(private / "m-model.json"),
        "algorithm": "standardized ridge on 10 page-level features",
        "threshold": threshold,
        "score_is_probability": False,
        "training_pages": b_stage.get("M", {}).get("training_pages"),
        "training_sources": b_stage.get("M", {}).get("training_sources"),
        "training_split": b_stage.get("M", {}).get("training_split"),
        "action_denominator_pages": len(scored),
        "action_denominator_definition": "pages R takes; M is never consulted after an R reject",
        "scored_on_exactly_R_taken": scored == r_taken,
        "score_count": len(scores),
        "score_min": min(scores) if scores else None,
        "score_max": max(scores) if scores else None,
        "below_threshold": sum(1 for s in scores if s < threshold),
        "at_or_above_threshold": sum(1 for s in scores if s >= threshold),
        "veto_count": sum(1 for p in rm_pred if p.get("reason") == "m_safety_veto"),
        "veto_rule": "only when score < threshold after R accepts; one-way veto",
        "R_equals_RM_on_Dev": all(a.get("take") == b.get("take")
                                 and a.get("blocks") == b.get("blocks")
                                 and a.get("reason") == b.get("reason")
                                 for a, b in zip(r_pred, rm_pred)),
        "selected": False,
        "S_or_C_scores": None,
        "missing_reason": "M was evaluated only on Dev; S and real C used frozen R, not R+M",
    }
    res["not_run"] = {
        "M_only_Dev_S_C": {"status": "N/A", "reason": "M is defined only as a post-R veto"},
        "R+M_on_S": {"status": "N/A", "reason": "R selected; S evaluated frozen R only"},
        "R+M_on_real_C": {"status": "N/A", "reason": "R selected; C used frozen V0 (R)"},
        "ablation_27_or_feature_drop": {"status": "N/A", "reason": "not run; no post-hoc runs"},
        "official_detection_evaluation": {"status": "N/A", "reason": "no official detection/mAP run in R007"},
        "regression_matrix_for_variants": {"status": "N/A", "reason": "only frozen R reached C/D0"},
    }
    res["candidate_matrix"] = {
        "Dev": {"R0": res["dev"]["R0"], "R": res["dev"]["R"], "M": {"available": False, "reason": MISSING_REASONS["M"]},
                 "R+M": res["dev"]["R+M"]},
        "S": {"R0": {"available": False, "reason": MISSING_REASONS["R0"]},
              "R": res["S"]["R"], "M": {"available": False, "reason": MISSING_REASONS["M"]},
              "R+M": {"available": False, "reason": MISSING_REASONS["R+M"]}},
    }
    res["teacher_calls"] = {"formal_V4": 360, "teacher_smoke_V4": 4, "actual_V4": 364,
                            "paddleocr_vl_0_9B": 0, "official_score": 0}
    res["teacher_positive_strict"] = {
        "Dev": [res["teacher"]["Dev"]["positive_teacher_strict_pages"],
                res["teacher"]["Dev"]["positive_pages"]],
        "S": [res["teacher"]["S"]["positive_teacher_strict_pages"],
              res["teacher"]["S"]["positive_pages"]],
        "note": "V4 is a comparison on the same procedural synthetic generator; one page is not a superiority claim.",
    }
    res["chronology"] = {
        "commits": git_commits(repo, ["scripts/r007/student.py", "scripts/r007/synthetic.py",
                                      "scripts/r007/teacher.py", "scripts/r007/train_m.py"]),
        "artifact_times": {
            "synthetic_dev_truth": file_times(private / "synthetic/dev/truth.jsonl"),
            "synthetic_S_truth": file_times(private / "synthetic/S/truth.jsonl"),
            "dev_pred_R0": file_times(private / "dev-pred-R0.jsonl"),
            "dev_pred_R": file_times(private / "dev-pred-R.jsonl"),
            "dev_pred_RM": file_times(private / "dev-pred-RM.jsonl"),
            "m_model": file_times(private / "m-model.json"),
            "S_pred_R": file_times(private / "S-pred-R.jsonl"),
            "policy_v0": file_times(private / "policy-v0.json"),
            "teacher_dev_smoke": file_times(private / "teacher-smoke/dev-smoke.jsonl"),
            "teacher_dev_smoke2": file_times(private / "teacher-smoke/dev-smoke2.jsonl"),
            "teacher_dev_formal": file_times(private / "teacher/dev-teacher.jsonl"),
            "teacher_S_formal": file_times(private / "teacher/S-teacher.jsonl"),
        },
        "prediction_ms_sums": {
            "dev_R0": sum(p["ms"] for p in pred["dev-pred-R0"]),
            "dev_R": sum(p["ms"] for p in pred["dev-pred-R"]),
            "dev_RM": sum(p["ms"] for p in pred["dev-pred-RM"]),
            "S_R": sum(p["ms"] for p in pred["S-pred-R"]),
        },
        "r0_behavior": {"take_pages": sum(1 for p in pred["dev-pred-R0"] if p["take"]),
                        "reason_counts": dict(Counter(p["reason"] for p in pred["dev-pred-R0"]))},
        "r_policy_reason_counts": dict(Counter(p["reason"] for p in pred["dev-pred-R"] if not p["take"])),
        "separate_r0_r_commits": 0,
        "shared_student_commit": next((c["sha"] for c in git_commits(
            repo, ["scripts/r007/student.py"]) if c["sha"].startswith("284c043")), None),
        "feedback_note_from_sealed_stage": next(
            (x for x in b_stage.get("limitations", []) if "initial aggregate Dev feedback" in x), None),
        "rule_edit_cpu_wall_seconds": None,
        "rule_edit_reason": "no timestamped intermediate R0/R rule-edit log or pre-fix R artifact; "
                            "one final R file exists in the same implementation commit",
        "training_cpu_wall_seconds": None,
        "training_reason": "train_m.py records no CPU or wall time; only sealed model bytes exist",
        "r_prediction_written_before_r0_file": (
            file_times(private / "dev-pred-R.jsonl")["mtime_utc"] <
            file_times(private / "dev-pred-R0.jsonl")["mtime_utc"]),
        "code_commit_after_prediction_files": {
            "student_commit_utc": next((c["committer_utc"] for c in git_commits(
                repo, ["scripts/r007/student.py"]) if c["sha"].startswith("284c043")), None),
            "note": "commit chronology and artifact chronology do not establish a staged R0-to-R loop",
        },
        "teacher_used_by_student_or_predict": any(
            ("teacher" in (repo / p).read_text(encoding="utf-8").lower())
            for p in ("scripts/r007/student.py", "scripts/r007/predict.py", "scripts/r007/train_m.py")),
        "teacher_as_comparison_only": True,
        "distillation_contribution_verified": False,
        "distillation_note": "Student/predict/train_m have no teacher-output input path; teacher "
                             "outputs are consumed by the evaluator-only judge. No direct V4 "
                             "distillation evidence; contribution is unverified.",
    }
    res["source_independence"] = generator_audit(repo, dev_truth, s_truth)
    res["artifact_hashes"] = {
        "policy_v0": file_digest_facts(private / "policy-v0.json"),
        "m_model": file_digest_facts(private / "m-model.json"),
        "dev_truth": file_digest_facts(private / "synthetic/dev/truth.jsonl"),
        "S_truth": file_digest_facts(private / "synthetic/S/truth.jsonl"),
    }
    return res


def c_audit(private, gt_path, gt, manifest, old_r007_head):
    pred = load_jsonl(private / "C-pred-V0-restored.jsonl")
    pred_by_uid = {p["id"]: p for p in pred}
    pred_sha = sha256_file(private / "C-pred-V0-restored.jsonl")
    seal_lines = [x.strip() for x in (private / "c-seal.txt").read_text(encoding="utf-8-sig").splitlines()
                  if x.strip()]
    anon_sha = seal_lines[0]
    restored_sha = seal_lines[1]
    seal_rows = int(next(x for x in seal_lines if x.startswith("rows=")).split("=", 1)[1])
    anon_sha_actual = sha256_file(private / "c-stage/pred-anon.jsonl")

    split_names = ("Z", "Adapt", "H", "L", "X")
    views = {name: {"pages": 0, "sources": set(), "eligible_raw_A_pages": 0,
                    "take_pages": 0, "outside_scope_accept": 0,
                    "strict_correct_pages": 0, "wrong_accept_eligible": 0,
                    "wrong_refusal_eligible": 0, "correct_reject_pages": 0,
                    "missing_predictions": 0, "sources_with_take": set(),
                    "sources_with_strict_success": set()} for name in split_names + ("HL", "ALL")}
    categories = {name: {"pages": 0, "sources": set(), "reasons": Counter(),
                         "first_evidence_fields": set()}
                  for name in CATEGORY_ORDER}
    missed_ids, wrong_ids = set(), set()
    missed_unknown_geometry = wrong_unknown_geometry = 0
    for row in manifest:
        uid, split, source = row["uid"], row["split"], row["group"]
        gt_row = gt[row["name"]]
        p = pred_by_uid.get(uid)
        eligible = real_judge.raw_a_scope(gt_row)
        targets = [views[split], views["ALL"]]
        if split in ("H", "L"):
            targets.append(views["HL"])
        for v in targets:
            v["pages"] += 1
            v["sources"].add(source)
            if eligible:
                v["eligible_raw_A_pages"] += 1
        if p is None:
            for v in targets:
                v["missing_predictions"] += 1
            categories["unknown"]["pages"] += 1
            categories["unknown"]["sources"].add(source)
            categories["unknown"]["reasons"]["missing_prediction"] += 1
            categories["unknown"]["first_evidence_fields"].add("prediction missing")
            continue
        if p.get("take"):
            for v in targets:
                v["take_pages"] += 1
                v["sources_with_take"].add(source)
            if not eligible:
                for v in targets:
                    v["outside_scope_accept"] += 1
                wrong_ids.add(uid)
                m = categories["out_of_scope_miss"]
                m["pages"] += 1
                m["sources"].add(source)
                m["reasons"][str(p.get("reason"))] += 1
                m["first_evidence_fields"].add("take=true; judge raw-A scope=false")
                wrong_unknown_geometry += 1
            else:
                ok, why = real_judge.strict_matches(p, gt_row.get("layout_dets") or [])
                if ok:
                    for v in targets:
                        v["strict_correct_pages"] += 1
                        v["sources_with_strict_success"].add(source)
                else:
                    for v in targets:
                        v["wrong_accept_eligible"] += 1
                    # This branch is empty in the sealed result; keep it separate from 11 refusals.
                    categories["unknown"]["pages"] += 1
                    categories["unknown"]["sources"].add(source)
                    categories["unknown"]["reasons"]["eligible_take_failed:" + why] += 1
        else:
            if eligible:
                missed_ids.add(uid)
                for v in targets:
                    v["wrong_refusal_eligible"] += 1
                reason = p.get("reason")
                risk = p.get("risk") or []
                cat = classify_refusal(reason, risk, p.get("blocks") or [])
                c = categories[cat]
                c["pages"] += 1
                c["sources"].add(source)
                c["reasons"][str(reason)] += 1
                c["first_evidence_fields"].add(
                    "take=false; reason; risk; blocks=[]" if cat != "unknown" else "missing reason")
                missed_unknown_geometry += 1
            else:
                for v in targets:
                    v["correct_reject_pages"] += 1
    views_out = {}
    for name, v in views.items():
        views_out[name] = {
            "pages": v["pages"],
            "sources": len(v["sources"]),
            "eligible_raw_A_pages": v["eligible_raw_A_pages"],
            "take_pages": v["take_pages"],
            "outside_scope_accept": v["outside_scope_accept"],
            "strict_correct_pages": v["strict_correct_pages"],
            "wrong_accept_eligible": v["wrong_accept_eligible"],
            "wrong_refusal_eligible": v["wrong_refusal_eligible"],
            "correct_reject_pages": v["correct_reject_pages"],
            "missing_predictions": v["missing_predictions"],
            "sources_with_take": len(v["sources_with_take"]),
            "sources_with_strict_success": len(v["sources_with_strict_success"]),
            "strict_success_rate_of_taken": (
                v["strict_correct_pages"] / v["take_pages"] if v["take_pages"] else None),
            "strict_success_rate_of_all_pages": (
                v["strict_correct_pages"] / v["pages"] if v["pages"] else None),
            "strict_success_rate_of_eligible": (
                v["strict_correct_pages"] / v["eligible_raw_A_pages"]
                if v["eligible_raw_A_pages"] else None),
        }
    cats_out = []
    for name in CATEGORY_ORDER:
        c = categories[name]
        cats_out.append({
            "category": name,
            "pages": c["pages"],
            "sources": len(c["sources"]),
            "reason_counts": dict(sorted(c["reasons"].items())),
            "first_evidence_fields": sorted(c["first_evidence_fields"]),
            "proved": ("sealed decision refusal/acceptance plus evaluator raw-A scope"
                       if name not in ("unknown",) else "not fully locatable"),
            "unknown": ("geometry correctness and severe-harm status not judgeable: "
                        "no eligible candidate emitted" if name in ("candidate_not_generated",
                                                                     "geometry_reject", "risk_reject")
                        else ("no teacher geometry comparison on real C; D0 final geometry missing"
                              if name == "out_of_scope_miss" else "none located")),
        })
    z = views_out["Z"]
    adapt = views_out["Adapt"]
    hl = views_out["HL"]
    all_v = views_out["ALL"]
    wrong_total = sum(categories[n]["pages"] for n in CATEGORY_ORDER if n == "out_of_scope_miss")
    missed_total = sum(categories[n]["pages"] for n in ("candidate_not_generated", "geometry_reject",
                                                         "risk_reject", "unknown"))
    lock = load_json(private / "c-vstar-lock.json")
    z_judge = load_json(private / "c-Z.json")
    all_judge = load_json(private / "c-ALL.json")
    timing = {}
    for label, rel in (("anon_prediction", "c-stage/pred-anon.jsonl"),
                       ("restored_prediction", "C-pred-V0-restored.jsonl"),
                       ("seal_file", "c-seal.txt"),
                       ("Z", "c-Z.json"), ("Adapt", "c-Adapt.json"),
                       ("vstar_lock", "c-vstar-lock.json"),
                       ("H_dedicated", "c-H.json"), ("L_dedicated", "c-L.json"),
                       ("HL", "c-HL.json"), ("X", "c-X.json"), ("ALL", "c-ALL.json")):
        timing[label] = file_times(private / rel)
    migration = {
        "Z": {
            "pages": z["pages"], "sources": z["sources"],
            "raw_A_positive_pages": z["eligible_raw_A_pages"],
            "positive_strict_success_rate": None,
            "positive_strict_reason": "no raw-A positive pages in Z; N/A (null), not 0/0",
            "S_to_Z_positive_gap": None,
            "S_to_Z_gap_reason": "Z raw-A positives = 0; different denominator from S positives",
            "outside_scope_false_take_pages": z["outside_scope_accept"],
            "outside_scope_false_take_rate": z["outside_scope_accept"] / z["pages"],
            "outside_scope_false_take_sources": z["sources_with_take"],
        },
        "S_negative_separate": {"false_accept_pages": 0, "denominator": 60,
                                 "note": "S 0/60 is a separate synthetic observation, not a Z denominator"},
        "Adapt": {
            "pages": adapt["pages"], "sources": adapt["sources"],
            "raw_A_positive_pages": adapt["eligible_raw_A_pages"],
            "takes": adapt["take_pages"], "strict_correct": adapt["strict_correct_pages"],
            "strategy_modifications": lock.get("strategy_modifications"),
            "feedback_sources_seen": lock.get("feedback_sources_seen"),
            "feedback_positive_examples": lock.get("feedback_positive_examples"),
            "adapt_wall_seconds": lock.get("adapt_wall_seconds"),
            "vstar": lock.get("vstar"),
            "adaptation_benefit": None,
            "adaptation_reason": "no eligible positive page and zero actionable feedback; "
                                 "V*=V0 with zero modifications; benefit not estimable",
        },
        "HL": {
            "pages": hl["pages"], "sources": hl["sources"],
            "eligible_raw_A_pages": hl["eligible_raw_A_pages"],
            "strict_correct_pages": hl["strict_correct_pages"],
            "strict_success_rate_of_eligible": hl["strict_success_rate_of_eligible"],
            "reading": "retained-group coverage observation, not an overall real-page rate",
        },
        "ALL": {"pages": all_v["pages"], "sources": all_v["sources"],
                "strict_correct_pages": all_v["strict_correct_pages"],
                "strict_success_rate_of_all_pages": all_v["strict_success_rate_of_all_pages"]},
        "prohibited": [
            "Do not subtract S 60/60 from all-real 0/1651; different datasets, denominators and targets.",
            "Do not use S positive rate as Z zero-shot positive rate or as a Z denominator.",
            "Do not rewrite the locked A scope using the wider C scope after seeing real results.",
        ],
        "v0_seal": {
            "anonymous_sha256": anon_sha_actual,
            "restored_sha256": pred_sha,
            "seal_declared_anonymous_sha256": anon_sha,
            "seal_declared_restored_sha256": restored_sha,
            "seal_rows": seal_rows,
            "matches_seal": anon_sha_actual == anon_sha and pred_sha == restored_sha
                            and len(pred) == seal_rows == len(manifest),
        },
        "vstar_lock": {
            "locked_utc": lock.get("locked_utc"),
            "policy": lock.get("policy"), "policy_sha256": lock.get("policy_sha256"),
            "vstar": lock.get("vstar"), "modifications": lock.get("strategy_modifications"),
            "decision": lock.get("decision"),
        },
        "times": timing,
        "ordering_checks": {
            "v0_sealed_before_first_judge": timing["seal_file"]["mtime_utc"] < timing["Z"]["mtime_utc"],
            "Z_before_Adapt": timing["Z"]["mtime_utc"] < timing["Adapt"]["mtime_utc"],
            "Adapt_before_vstar_lock": timing["Adapt"]["mtime_utc"] < timing["vstar_lock"]["mtime_utc"],
            "vstar_locked_utc_before_HL_X_ALL": (
                datetime.fromisoformat(str(lock.get("locked_utc"))) <
                datetime.fromisoformat(timing["HL"]["mtime_utc"])),
            "HL_before_X_before_ALL": timing["HL"]["mtime_utc"] < timing["X"]["mtime_utc"] < timing["ALL"]["mtime_utc"],
            "dedicated_H_L_after_HL_X_ALL": (timing["H_dedicated"]["mtime_utc"] > timing["ALL"]["mtime_utc"]
                                             and timing["L_dedicated"]["mtime_utc"] > timing["ALL"]["mtime_utc"]),
            "basis": "filesystem mtime/ctime of sealed files; not a tamper-evident audit clock",
            "first_visible": {
                "Z": timing["Z"]["mtime_utc"],
                "Adapt": timing["Adapt"]["mtime_utc"],
                "Vstar_lock": timing["vstar_lock"]["mtime_utc"],
                "H_and_L": timing["HL"]["mtime_utc"],
                "H_dedicated": timing["H_dedicated"]["mtime_utc"],
                "L_dedicated": timing["L_dedicated"]["mtime_utc"],
                "HL": timing["HL"]["mtime_utc"],
                "X": timing["X"]["mtime_utc"],
                "ALL": timing["ALL"]["mtime_utc"],
            },
            "mtime_limit": "H/L dedicated files were rewritten/written after HL/X/ALL; first H/L "
                           "visibility is via HL at 00:47:51.2549Z. The order does not remove the "
                           "R006 Z-01 historical exposure or certify isolation.",
        },
        "r006_isolation": {
            "isolation_certified": False,
            "z01_exposure_utc": "2026-12-31T12:16:06.762627+00:00",
            "note": "R006 historical Z-01 early visibility and post-exposure judge change remain; "
                    "R007 cannot restore isolation by sealing its own prediction.",
        },
        "view_order": ["Z", "Adapt", "V*_lock", "H/L via HL", "X", "ALL"],
    }
    result = {
        "seal": {"anonymous_sha256": anon_sha_actual, "restored_sha256": pred_sha,
                 "rows": len(pred), "matches_seal": migration["v0_seal"]["matches_seal"],
                 "seal_times": timing},
        "views": views_out,
        "sealed_judge_match": {
            "c_Z_totals_match": z["take_pages"] == z_judge["totals"].get("take_pages")
                                and z["pages"] == z_judge["totals"].get("pages"),
            "c_ALL_totals_match": all_v["take_pages"] == all_judge["totals"].get("take_pages")
                                  and all_v["pages"] == all_judge["totals"].get("pages")
                                  and all_v["outside_scope_accept"] == all_judge["totals"].get("outside_scope_accept")
                                  and all_v["wrong_refusal_eligible"] == all_judge["totals"].get("wrong_refusal_eligible"),
        },
        "failure_categories": {
            "order": list(CATEGORY_ORDER), "categories": cats_out,
            "missed_total_pages": missed_total,
            "missed_total_deduplicated_sources": len({manifest_row["group"] for manifest_row in manifest
                                                      if manifest_row["uid"] in missed_ids}),
            "wrong_total_pages": wrong_total,
            "wrong_total_deduplicated_sources": len({manifest_row["group"] for manifest_row in manifest
                                                     if manifest_row["uid"] in wrong_ids}),
            "source_note": "category source counts can overlap when one source has pages in more than one category",
            "missed_geometry_or_severe_harm_unknown": missed_unknown_geometry,
            "wrong_geometry_or_severe_harm_unknown": wrong_unknown_geometry,
            "geometry_harm_unknown_reason": "eligible refusals emitted no candidate; outside-scope C takes "
                                            "were tagged without a teacher comparison and D0 did not save final geometry",
        },
        "migration": migration,
        "prediction_sha256": pred_sha,
    }
    matrix_c = {"R0": {"available": False, "reason": MISSING_REASONS["R0"]},
                "M": {"available": False, "reason": MISSING_REASONS["M"]},
                "R+M": {"available": False, "reason": MISSING_REASONS["R+M"]},
                "R": {"available": True, "pages": all_v["pages"], "sources": all_v["sources"],
                      "take_pages": all_v["take_pages"],
                      "strict_correct_pages": all_v["strict_correct_pages"],
                      "outside_scope_accept": all_v["outside_scope_accept"],
                      "wrong_refusal_eligible": all_v["wrong_refusal_eligible"],
                      "correct_reject_pages": all_v["correct_reject_pages"]}}
    return result, matrix_c, views_out


def crop_audit(private, r006_judge, manifest, gt, timing_pair):
    t_rows = load_jsonl(private / "d0/T.jsonl")
    h_rows = load_jsonl(private / "d0/H.jsonl")
    by_uid = {r["uid"]: r for r in manifest}
    t_by = {r["uid"]: r for r in t_rows}
    h_by = {r["uid"]: r for r in h_rows}
    errors = lambda r: str(r.get("status", "")).startswith("error:")
    def status_counts(rows):
        return dict(Counter(r["status"] for r in rows))
    def status_by_group(rows):
        out = defaultdict(Counter)
        for r in rows:
            out[by_uid[r["uid"]]["split"]][r["status"]] += 1
        return {k: dict(v) for k, v in sorted(out.items())}
    error_messages = Counter(r.get("error") for r in t_rows + h_rows if errors(r))
    error_rows = [r for r in t_rows if errors(r)]
    ok_rows = [r for r in t_rows if r["status"] == "ok"]
    no_crop_rows = [r for r in t_rows + h_rows if r["status"] == "no_crop"]
    t_err = {r["uid"] for r in t_rows if errors(r)}
    h_err = {r["uid"] for r in h_rows if errors(r)}
    h_take = {r["uid"] for r in h_rows if r["take"]}
    t_noc = {r["uid"] for r in t_rows if r["status"] == "no_crop"}
    h_noc = {r["uid"] for r in h_rows if r["status"] == "no_crop"}
    def direct_v4(rows):
        return sum(int(r.get("v4_calls") or 0) for r in rows)
    def confirmed_v4(r):
        if r.get("v4_calls") == 1:
            return 1
        if errors(r) and r.get("error") == "empty crop block":
            return 1
        return 0
    warm = {}
    for arm in ("T", "H"):
        rows = load_json(private / f"d0/{arm}.warmup.json")
        warm[arm] = {"pages": len(rows), "v4_calls": sum(r.get("v4_calls", 0) for r in rows),
                     "take_pages": sum(1 for r in rows if r.get("take")),
                     "student_decisions": sum(1 for r in rows if r.get("take") is not None)}
    # No-crop: compare the private key with R006's two natural-empty proof keys, but never output it.
    proof = load_json(r006_judge / "empty-proof-full2/proof.json")
    r006_nat = set(proof.get("pages", {}).keys())
    noc_uid = next(iter(t_noc | h_noc)) if (t_noc | h_noc) else None
    r006_case = None
    trace = r006_judge / "full-02" / str(noc_uid) / "trace.json"
    if noc_uid and trace.is_file():
        tr = load_json(trace)
        r006_case = tr.get("case")
    judge_file = r006_judge / "empty-proof-full2" / f"{noc_uid}.judge.json"
    r006_eval_counts = load_json(judge_file).get("evaluable_counts") if noc_uid and judge_file.is_file() else None
    noc_gt = Counter()
    noc_ignore = Counter()
    noc_gt_all = Counter()
    if noc_uid:
        gt_row = gt[by_uid[noc_uid]["name"]]
        for d in gt_row.get("layout_dets") or []:
            cat = d.get("category_type")
            noc_gt_all[cat] += 1
            (noc_ignore if d.get("ignore") else noc_gt)[cat] += 1
    nocrop_fact = {
        "pages_both_arms": len(t_noc & h_noc),
        "same_key_T_and_H": t_noc == h_noc,
        "same_key_as_R006_natural_empty": bool(noc_uid in r006_nat),
        "R006_case_count_2": len(r006_nat),
        "R006_case": r006_case,
        "R006_proof_scope": proof.get("scope"),
        "R006_evaluable_counts": r006_eval_counts,
        "D0_group": by_uid[noc_uid]["split"] if noc_uid else None,
        "D0_v4_boxes": [t_by[noc_uid].get("v4_boxes"), h_by[noc_uid].get("v4_boxes")]
                        if noc_uid else None,
        "D0_post_merge_blocks": [t_by[noc_uid].get("post_merge_blocks"),
                                 h_by[noc_uid].get("post_merge_blocks")] if noc_uid else None,
        "D0_crop_count": [t_by[noc_uid].get("crop_count"), h_by[noc_uid].get("crop_count")]
                          if noc_uid else None,
        "GT_nonignore_labels": dict(noc_gt),
        "GT_ignore_labels": dict(noc_ignore),
        "GT_all_labels": dict(noc_gt_all),
        "GT_nonignore_total": sum(noc_gt.values()),
        "GT_ignore_total": sum(noc_ignore.values()),
        "textual_or_formula_or_table_nonignore": sum(noc_gt[k] for k in
                                                     ("text_block", "table", "display_formula", "title",
                                                      "header", "footer", "page_number")),
    }
    a_audit = load_json(private / "a-audit.json")
    tf = a_audit.get("teacher_fields") or {}
    r006_hist = {
        "raw_boxes": tf.get("raw_boxes_total"),
        "post_merge_blocks": tf.get("post_merge_blocks_total"),
        "crop_entries": tf.get("crop_entries_total"),
        "raw_minus_merged": (tf.get("raw_boxes_total") or 0) - (tf.get("post_merge_blocks_total") or 0),
        "merged_minus_crops": (tf.get("post_merge_blocks_total") or 0) - (tf.get("crop_entries_total") or 0),
        "order_blocks": tf.get("order_blocks_total"),
        "raw_orders": (tf.get("raw_field_counts") or {}).get("orders"),
        "raw_boxes_without_order": (tf.get("raw_boxes_total") or 0) - ((tf.get("raw_field_counts") or {}).get("orders") or 0),
        "pages_missing_order_event": (tf.get("missing_fields_pages") or {}).get("order_blocks"),
        "raw_zero_box_pages": tf.get("raw_zero_box_pages"),
        "merged_zero_block_pages": tf.get("merged_zero_block_pages"),
        "pages": tf.get("pages"),
        "ratio_merged_minus_crops_per_493_pages": ((tf.get("post_merge_blocks_total") or 0) -
                                                  (tf.get("crop_entries_total") or 0)) / 493.0,
        "note": "R006 historical field totals are corroboration only; they are not D0 final geometry and "
                "3,745 crop-candidate differences are not 493 pages.",
    }
    ok_rows_h = [r for r in h_rows if r["status"] == "ok"]
    def sums(rows):
        return {
            "v4_boxes": sum(r.get("v4_boxes") or 0 for r in rows),
            "post_merge_blocks": sum(r.get("post_merge_blocks") or 0 for r in rows),
            "crop_count": sum(r.get("crop_count") or 0 for r in rows),
            "read_ms": sum(r.get("read_ms") or 0 for r in rows),
            "v4_ms": sum(r.get("v4_ms") or 0 for r in rows),
            "prep_ms": sum(r.get("prep_ms") or 0 for r in rows),
        }
    timing = {
        "T_sum_ms": sum(r["total_ms"] for r in t_rows),
        "H_sum_ms": sum(r["total_ms"] for r in h_rows),
        "T_student_ms": sum(r["student_ms"] for r in t_rows),
        "H_student_ms": sum(r["student_ms"] for r in h_rows),
        "T_detail": sums(t_rows),
        "H_detail": sums(h_rows),
        "T_subtimer_rows": {"read": sum(1 for r in t_rows if r.get("read_ms") is not None),
                            "v4": sum(1 for r in t_rows if r.get("v4_ms") is not None),
                            "prep": sum(1 for r in t_rows if r.get("prep_ms") is not None)},
        "H_subtimer_rows": {"read": sum(1 for r in h_rows if r.get("read_ms") is not None),
                            "v4": sum(1 for r in h_rows if r.get("v4_ms") is not None),
                            "prep": sum(1 for r in h_rows if r.get("prep_ms") is not None)},
        "raw_net_saved_ms": sum(r["total_ms"] for r in t_rows) - sum(r["total_ms"] for r in h_rows),
        "raw_speedup": sum(r["total_ms"] for r in t_rows) / sum(r["total_ms"] for r in h_rows),
        "adjusted_T_ms": sum(r["total_ms"] for r in t_rows) - sum(r["student_ms"] for r in t_rows),
        "adjusted_net_saved_ms": (sum(r["total_ms"] for r in t_rows) - sum(r["student_ms"] for r in t_rows)
                                   - sum(r["total_ms"] for r in h_rows)),
        "adjusted_speedup": (sum(r["total_ms"] for r in t_rows) - sum(r["student_ms"] for r in t_rows))
                            / sum(r["total_ms"] for r in h_rows),
        "call_reduction": 1.0 - (sum(confirmed_v4(r) for r in h_rows) /
                                 sum(confirmed_v4(r) for r in t_rows)),
        "formal_v4_calls": {"T": sum(confirmed_v4(r) for r in t_rows),
                            "H": sum(confirmed_v4(r) for r in h_rows)},
        "timer_definitions": {
            "net_saved": "sum(T total_ms) - sum(H total_ms)",
            "speedup": "sum(T total_ms) / sum(H total_ms)",
            "call_reduction": "1 - H formal V4 calls / T formal V4 calls",
            "timer_start": "before student.decide and before v4_prepare img_reader; includes image read/decode",
            "protocol_start": "decode-complete original image entering layout through final ordered crop list",
            "D0_conforms_to_protocol_start": False,
            "T_student_overhead_included": True,
            "H_student_overhead_included": True,
            "read_included": True,
            "read_ms_available_only_on_successful_rows": True,
            "H_fallback_rereads_image": True,
            "note": "Both rows below retain the review-prescribed prescriptions. T-direct is a "
                    "diagnostic subtraction of measured T student_ms only; it does not remove "
                    "image read/decode or restore cache/order/valid crop costs. Raw interval crosses zero.",
        },
        "pair": timing_pair,
    }
    normal_sums = sums(ok_rows)
    normal_h_sums = sums(ok_rows_h)
    crop = {
        "T_status": status_counts(t_rows), "H_status": status_counts(h_rows),
        "T_status_by_group": status_by_group(t_rows), "H_status_by_group": status_by_group(h_rows),
        "status_identical_T_H": sum(1 for uid in t_by if t_by[uid]["status"] == h_by[uid]["status"]),
        "pages": len(t_rows),
        "error_union_pages": len(t_err | h_err),
        "error_intersection_pages": len(t_err & h_err),
        "no_crop_intersection_pages": len(t_noc & h_noc),
        "error_and_no_crop_overlap": len((t_err | h_err) & (t_noc | h_noc)),
        "error_strings": {"T": dict(Counter(r.get("error") for r in t_rows if errors(r))),
                          "H": dict(Counter(r.get("error") for r in h_rows if errors(r)))},
        "H_take_pages": len(h_take),
        "H_take_status": dict(Counter(h_by[uid]["status"] for uid in h_take)),
        "error_rows_logged_v4_calls_zero": sum(1 for r in error_rows if r.get("v4_calls") == 0),
        "error_rows_v4_fields_null": sum(1 for r in error_rows if r.get("v4_boxes") is None),
        "error_rows_count": len(error_rows),
        "direct_logged_v4": {"T_formal": direct_v4(t_rows), "H_formal": direct_v4(h_rows)},
        "exception_path_v4": {"T": len(t_err), "H": len(h_err)},
        "confirmed_v4": {"T": sum(confirmed_v4(r) for r in t_rows),
                         "H": sum(confirmed_v4(r) for r in h_rows)},
        "unknown_v4_residual": {"T": len(t_rows) - sum(confirmed_v4(r) for r in t_rows),
                                "H": len(h_rows) - sum(confirmed_v4(r) for r in h_rows)},
        "warmup": warm,
        "no_crop": nocrop_fact,
        "normal_pages": {"count": len(ok_rows), "T_sums": normal_sums, "H_sums": normal_h_sums,
                         "T_zero_post_merge_blocks": sum(1 for r in ok_rows if (r.get("post_merge_blocks") or 0) == 0),
                         "T_zero_crops": sum(1 for r in ok_rows if (r.get("crop_count") or 0) == 0),
                         "H_zero_post_merge_blocks": sum(1 for r in ok_rows_h if (r.get("post_merge_blocks") or 0) == 0),
                         "H_zero_crops": sum(1 for r in ok_rows_h if (r.get("crop_count") or 0) == 0)},
        "crop_categories": [
            {"category": "empty_crop_trigger", "pages_per_arm": len(t_err),
             "pages_union": len(t_err | h_err), "status": "proved_trigger",
             "evidence": "all 493 error rows per arm have error='empty crop block'; code trigger is "
                         "img is None or img.size==0 after V4 forward and pipeline prepare"},
            {"category": "read_error", "pages_per_arm": 0, "status": "proved_zero",
             "evidence": "no read-error message; error path is inside v4_prepare after img_reader"},
            {"category": "legal_no_recognition_blocks", "pages_per_arm": None,
             "status": "not_recorded", "evidence": "no per-block labels/ignore flags saved"},
            {"category": "filtered_or_ignored", "pages_per_arm": None,
             "status": "not_recorded", "evidence": "no ignore/filter disposition saved"},
            {"category": "missing_geometry", "pages_per_arm": None,
             "status": "not_recorded", "evidence": "V4 boxes/blocks are not persisted on error rows"},
            {"category": "degenerate_or_out_of_bounds", "pages_per_arm": None,
             "status": "not_recorded", "evidence": "no raw/deformed polygons saved"},
            {"category": "coordinate_transform", "pages_per_arm": None,
             "status": "not_recorded", "evidence": "deform is on, but warp/per-block coordinates are not saved"},
            {"category": "unknown_root_cause", "pages_per_arm": len(t_err),
             "status": "unknown", "evidence": "the empty-image trigger is proved; why it is empty cannot be "
                                                "assigned from retained page-level evidence"},
        ],
        "multi_factor": {
            "page_level_intersections": {"error_T_and_error_H": len(t_err & h_err),
                                         "error_and_no_crop": len((t_err | h_err) & (t_noc | h_noc)),
                                         "H_take_and_error": len(h_take & h_err)},
            "per_block_intersections": None,
            "reason": "per-block records are absent on the 493 error rows; no intersection can be claimed",
        },
        "R006_history": r006_hist,
        "timing": timing,
        "code_path": {
            "trigger_after_v4_forward": True,
            "trigger": "layout_runner.v4_prepare: layout_det_model then prepare, then blocks with "
                       "img is None or size==0 -> ValueError('empty crop block')",
            "saved_before_raise": False,
            "runner_status": "error:ValueError, v4_calls remains 0 because increment occurs after v4_prepare returns",
        },
    }
    return crop


def budget_audit(private, repo, crop):
    events = load_json(private / "budget-events.json")
    dev_teacher = load_jsonl(private / "teacher/dev-teacher.jsonl")
    s_teacher = load_jsonl(private / "teacher/S-teacher.jsonl")
    smoke1 = load_jsonl(private / "teacher-smoke/dev-smoke.jsonl")
    smoke2 = load_jsonl(private / "teacher-smoke/dev-smoke2.jsonl")
    d0_t = load_jsonl(private / "d0/T.jsonl")
    d0_h = load_jsonl(private / "d0/H.jsonl")
    def confirmed(r):
        if r.get("v4_calls") == 1:
            return 1
        if str(r.get("status", "")).startswith("error:") and r.get("error") == "empty crop block":
            return 1
        return 0
    formal_t = sum(confirmed(r) for r in d0_t)
    formal_h = sum(confirmed(r) for r in d0_h)
    d0_extras = events["D0_extra"]
    warm = {a: load_json(private / f"d0/{a}.warmup.json") for a in ("T", "H")}
    warm_v4 = {a: sum(r.get("v4_calls", 0) for r in warm[a]) for a in ("T", "H")}
    d0_extra_v4 = int(d0_extras["total_extra_v4_calls"])
    d0_extra_pages_t = int(d0_extras.get("total_extra_real_slots_T", 0))
    d0_extra_pages_h = int(d0_extras.get("total_extra_real_slots_H", 0))
    b_formal = len(dev_teacher) + len(s_teacher)
    b_smoke = len(smoke1) + len(smoke2)
    smoke_ids = {r["id"] for r in smoke1 + smoke2}
    formal_ids = {r["id"] for r in dev_teacher + s_teacher}
    return {
        "B": {
            "formal_dev_pages": len(dev_teacher), "formal_S_pages": len(s_teacher),
            "formal_V4": b_formal, "smoke_V4": b_smoke, "actual_V4": b_formal + b_smoke,
            "cap_V4": 360, "over_cap": b_formal + b_smoke - 360,
            "smoke_pages": len(smoke_ids), "smoke_pages_also_in_formal": len(smoke_ids & formal_ids),
            "formal_v4_direct": b_formal, "smoke_v4_direct": b_smoke,
            "note": "two synthetic Dev pages run once in each of two smoke files plus again in formal Dev",
        },
        "D0": {
            "formal_V4": {"T": formal_t, "H": formal_h, "sum": formal_t + formal_h},
            "warmup_pages": {a: len(warm[a]) for a in warm},
            "warmup_V4": warm_v4,
            "extra_real_V4": d0_extra_v4,
            "extra_real_slots": {"T": d0_extra_pages_t, "H": d0_extra_pages_h},
            "actual_V4": formal_t + formal_h + sum(warm_v4.values()) + d0_extra_v4,
            "real_page_slots": {"formal_each": 1651, "T": 1651 + d0_extra_pages_t,
                                "H": 1651 + d0_extra_pages_h,
                                "sum": 3302 + d0_extra_pages_t + d0_extra_pages_h},
            "per_arm_over": {"T": d0_extra_pages_t, "H": d0_extra_pages_h},
            "extra_evidence": {
                "smoke2_rows": {a: len(load_jsonl(private / f"d0-smoke2/{a}2.jsonl"))
                                for a in ("T", "H")},
                "failed_smoke_rows": len(load_jsonl(private / "d0-smoke/T2.jsonl")),
                "failed_smoke_note": d0_extras.get("first_failed_smoke"),
                "interactive_prototype_note": d0_extras.get("interactive_prototype"),
                "note": "smoke2 has direct rows; failed smoke and interactive prototype are recorded "
                        "only in the sealed budget-event note (no raw row); they remain disclosed.",
            },
            "within_total_cap": formal_t + formal_h + sum(warm_v4.values()) + d0_extra_v4 <= 3308,
            "within_per_arm_real_slot_cap": (1651 + d0_extra_pages_t <= 1651
                                             and 1651 + d0_extra_pages_h <= 1651),
        },
        "total_R007_actual_V4": b_formal + b_smoke + formal_t + formal_h + sum(warm_v4.values()) + d0_extra_v4,
        "nominal_B_plus_D0_V4_cap": 360 + 3308,
        "D1_used_V4": 0,
        "D1_page_attempts_used": 0,
        "historical_budget_locked": False,
        "no_persistent_ledger": True,
        "note": "Aggregate equality does not offset per-stage/per-arm overruns. These counts are "
                "historical disclosures; the new offline guard tests do not retroactively qualify them.",
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--private", type=Path, required=True)
    ap.add_argument("--r006-judge", type=Path, required=True)
    ap.add_argument("--gt", type=Path, required=True)
    ap.add_argument("--repo-root", type=Path, default=Path("."))
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--r006-old-head")
    ap.add_argument("--r006-new-head")
    ap.add_argument("--d0-measured", default="ded5dc614927b175fd26df683615d642557a5e47")
    ap.add_argument("--c-first", default="62935f8fe0a903645b3e483a9baf91b1eddb1a9c")
    ap.add_argument("--historical-d0-audit", default="8c739e48de16954d942efae1d967b4fe48f02e8c")
    args = ap.parse_args()
    private, r006 = args.private, args.r006_judge
    gt = real_judge.gt_by_name(args.gt)
    manifest = load_json(r006 / "plan/private.json")
    b = b_audit(args.repo_root, private, args.gt)
    c, c_matrix, c_views = c_audit(private, args.gt, gt, manifest, None)
    b["candidate_matrix"]["real_C"] = c_matrix
    d0_eval = load_json(private / "d0/d0-eval.json")
    crop = crop_audit(private, r006, manifest, gt, d0_eval.get("pair", {}))
    budget = budget_audit(private, args.repo_root, crop)
    gate_file = private / "d0/d0-gate.json"
    facts_file = private / "d0/d0_facts.json"
    gate = load_json(gate_file)
    facts = load_json(facts_file)
    historical = {
        "D0_measured_sha_from_results": args.d0_measured,
        "C_first_measured_sha": args.c_first,
        "historical_D0_audit_sha": args.historical_d0_audit,
        "D0_gate_exit": (private / "d0/d0-gate-exit.txt").read_text(encoding="utf-8").strip(),
        "gate_file_sha256": sha256_file(gate_file),
        "facts_file_sha256": sha256_file(facts_file),
        "d0_eval_file_sha256": sha256_file(private / "d0/d0-eval.json"),
        "rows_sha256": d0_eval.get("rows_sha256"),
        "facts": facts,
        "gate": gate,
        "gate_failed": gate.get("failed"),
        "unresolved_new_risk": facts.get("D0_unresolved_new_risk"),
        "new_critical": facts.get("D0_new_critical"),
        "D0_complete": facts.get("D0_complete"),
        "C_final_safe": facts.get("C_final_safe"),
        "budget_locked_false_preserved": facts.get("budget_locked") is False,
        "preserved_negatives": {
            "D0_T_calls": facts.get("D0_T_calls"), "D0_H_calls": facts.get("D0_H_calls"),
            "D0_rescues": facts.get("D0_rescues"),
            "D0_technical_failures": facts.get("D0_technical_failures"),
            "D0_unresolved_new_risk": facts.get("D0_unresolved_new_risk"),
            "D0_new_critical": facts.get("D0_new_critical"),
            "D1": d0_eval.get("D1"), "D1_V4_calls": 0,
            "C_qualification": d0_eval.get("c_qualification"),
        },
    }
    artifact_hashes = {
        "T_log": file_digest_facts(private / "d0/T.jsonl"),
        "H_log": file_digest_facts(private / "d0/H.jsonl"),
        "C_pred_restored": file_digest_facts(private / "C-pred-V0-restored.jsonl"),
        "C_seal": file_digest_facts(private / "c-seal.txt"),
        "C_ALL_judge": file_digest_facts(private / "c-ALL.json"),
        "budget_events": file_digest_facts(private / "budget-events.json"),
        "b_stage": file_digest_facts(private / "b-stage.json"),
    }
    out = {
        "schema": SCHEMA,
        "scope": "offline read-only aggregation; no model, no student real-page recomputation, "
                 "no training, no tuning, no official scoring, no D0/D1 rerun",
        "inputs": {
            "gt_sha256": sha256_file(args.gt),
            "manifest_rows": len(manifest),
            "manifest_sources": len({r["group"] for r in manifest}),
            "r006_old_head": args.r006_old_head,
            "r006_new_head": args.r006_new_head,
            "artifact_hashes": artifact_hashes,
        },
        "b_learning": b,
        "c_failure_categories": c["failure_categories"],
        "b_candidate_matrix": b["candidate_matrix"],
        "c_migration": c["migration"],
        "c_views": c_views,
        "crop_and_timing": crop,
        "timing": crop["timing"],
        "budget": budget,
        "historical_integrity": historical,
        "explicit_zero_counts": {
            "new_model_calls": 0, "real_page_student_retest": 0,
            "official_scoring_calls": 0, "D0_reruns": 0, "D1_runs": 0,
            "training_or_tuning": 0,
        },
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(out, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    summary = {
        "schema": SCHEMA,
        "b_independence": b["source_independence"]["independent_source_requirement_met"],
        "b_actual_V4": b["teacher_calls"]["actual_V4"],
        "M_veto_count": b["M"]["veto_count"],
        "M_score_range": [b["M"]["score_min"], b["M"]["score_max"]],
        "missed_pages": c["failure_categories"]["missed_total_pages"],
        "missed_sources": c["failure_categories"]["missed_total_deduplicated_sources"],
        "wrong_pages": c["failure_categories"]["wrong_total_pages"],
        "wrong_sources": c["failure_categories"]["wrong_total_deduplicated_sources"],
        "crop_error_union": crop["error_union_pages"],
        "no_crop_same_R006_natural_empty": crop["no_crop"]["same_key_as_R006_natural_empty"],
        "raw_net_saved_ms": crop["timing"]["raw_net_saved_ms"],
        "adjusted_net_saved_ms": crop["timing"]["adjusted_net_saved_ms"],
        "R007_actual_V4": budget["total_R007_actual_V4"],
        "budget_overruns": {"B": budget["B"]["over_cap"], "D0_T": budget["D0"]["per_arm_over"]["T"],
                            "D0_H": budget["D0"]["per_arm_over"]["H"]},
    }
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
