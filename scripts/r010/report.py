"""R010 final aggregate and seven-section Markdown report generator.

One machine-readable aggregate feeds both reports/r010/results.json and
reports/r010/REVIEW.md.  Only final aggregate values are written publicly;
private state paths and raw real images/text are never serialized here.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re

from heuristicdoc.simulator import assembler, runtime
from heuristicdoc.simulator.features import CORE_KEYS

ROOT = Path(__file__).resolve().parents[2]
REPORT_DIR = ROOT / "reports" / "r010"
R010_BASE_SHA = "cc78828657b33b29291a8574ed3e51e3d328f45f"
R009_FINAL_HEAD = "6e83b3916c2e0071d2bd6ce94bc49fbfc3a3ed2a"
SECTION_TITLES = [
    "1. 版本与范围", "2. 上轮意见处理", "3. 配对结果", "4. 本轮验收",
    "5. 复现与原始证据摘录", "6. 失败与反例", "7. 结论与下一步",
]
FEATURE_LABELS = {
    "width_px": "区域宽", "height_px": "区域高", "aspect_ratio": "宽高比",
    "ink_band_count": "水平墨迹带数", "ink_ratio": "墨迹占比",
    "effective_char_height_px": "有效字高代理", "line_gap_ratio": "行间空白比例",
    "lr_whitespace_ratio": "左右留白比例", "tb_whitespace_ratio": "上下留白比例",
    "contrast": "前景背景对比度", "component_size_distribution": "连通域尺寸分布",
    "char_density_proxy": "归一化字符密度代理",
}
JOINT_LABELS = {
    "effective_char_height_px__x__aspect_ratio": "有效字高×宽高比",
    "ink_band_count__x__ink_ratio": "墨迹带数×墨迹占比",
    "line_gap_ratio__x__effective_char_height_px": "行间空白×有效字高",
    "aspect_ratio__x__lr_whitespace_ratio": "宽高比×左右留白",
    "language__x__logical_len": "语言类型×文本长度（Q 可比）",
}
THRESHOLDS = {
    "mean_core_tv_max": .10, "single_core_tv_max": .20, "joint_tv_max": .25,
    "retained_U_min": .95, "invalid_cost_avoided_min": .25,
    "incremental75_min_exclusive": 0.0,
}
SEEDS = {
    "real_split": 20270102, "real_to_real": 20270103,
    "cluster_bootstrap": 20270104, "natural_content": 20270105,
    "random_filter": 20270106, "source_bootstrap": 20270107,
}


def _json(path):
    return json.loads(Path(path).read_text("utf-8-sig"))


def _jsonl(path):
    return [json.loads(line) for line in Path(path).read_text("utf-8-sig").splitlines()
            if line.strip()]


def _sha_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _ratio(n, d):
    return None if not d else n / d


def _wilson(k, n, z=1.959963984540054):
    if not n:
        return None
    p = k / n
    den = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / den
    half = z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n) / den
    return [max(0.0, centre - half), min(1.0, centre + half)]


def _fmt(value, nd=4):
    if value is None:
        return "null"
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, int):
        return str(value)
    try:
        return f"{float(value):.{nd}f}"
    except (TypeError, ValueError):
        return str(value)


def _pct(value, nd=2):
    return "null" if value is None else f"{100.0 * float(value):.{nd}f}%"


def _ci(value, nd=4):
    if not value or len(value) != 2 or value[0] is None or value[1] is None:
        return "N/A"
    return f"[{float(value[0]):.{nd}f}, {float(value[1]):.{nd}f}]"


def _short(sha, n=7):
    return str(sha)[:n] if sha else "null"


def _table(headers, rows):
    def cell(value):
        return str(value).replace("|", "/").replace("\n", "<br>")
    out = ["| " + " | ".join(cell(h) for h in headers) + " |",
           "|" + "|".join("---" for _ in headers) + "|"]
    for row in rows:
        out.append("| " + " | ".join(cell(v) for v in row) + " |")
    return "\n".join(out)


def _default_state():
    base = Path(os.environ.get("LOCALAPPDATA") or
                (Path.home() / "AppData" / "Local")) / "HeuristicDoc"
    return Path(os.environ.get("R010_STATE", str(base / "r010-state")))


def _default_receipt():
    base = Path(os.environ.get("LOCALAPPDATA") or
                (Path.home() / "AppData" / "Local")) / "HeuristicDoc"
    return Path(os.environ.get("R010_FREEZE_RECEIPT",
                               str(base / "r010-freeze" / "freeze_receipt.json")))


def _glyph_stats(rows):
    positives = [r for r in rows if r.get("positive_or_negative") == "positive"]
    negatives = [r for r in rows if r.get("positive_or_negative") == "negative"]
    s = {
        "positives": len(positives), "negatives": len(negatives),
        "expected_glyph_boxes": 0, "glyph_ink_count": 0,
        "intended_visible_samples": 0, "font_coverage_samples": 0,
        "line_boxes_samples": 0, "serialization_exact_samples": 0,
        "unexpected_truncation_samples": 0, "cmap_missing_occurrences": 0,
        "notdef_occurrences": 0, "blank_occurrences": 0,
        "min_glyph_coverage": None, "valid_positives": 0,
    }
    for rec in positives:
        checks = rec.get("checks") or {}
        s["expected_glyph_boxes"] += int(checks.get("expected_glyph_boxes") or 0)
        s["glyph_ink_count"] += int(checks.get("glyph_ink_count") or 0)
        s["intended_visible_samples"] += int(checks.get("intended_glyph_visible") is True)
        s["font_coverage_samples"] += int(checks.get("font_coverage_ok") is True)
        s["line_boxes_samples"] += int(checks.get("line_boxes_in_canvas") is True)
        s["serialization_exact_samples"] += int(checks.get("serialization_exact") is True)
        s["unexpected_truncation_samples"] += int(checks.get("unexpected_truncation") is True)
        s["valid_positives"] += int(rec.get("quality_status") == "valid")
        coverage = checks.get("glyph_coverage")
        if isinstance(coverage, (int, float)):
            s["min_glyph_coverage"] = (coverage if s["min_glyph_coverage"] is None
                                       else min(s["min_glyph_coverage"], coverage))
        for fc in checks.get("font_checks") or []:
            s["cmap_missing_occurrences"] += len(fc.get("cmap_missing") or [])
            s["notdef_occurrences"] += len(fc.get("notdef_rendered") or [])
            s["blank_occurrences"] += len(fc.get("blank_rendered") or [])
    s["glyph_ink_coverage"] = _ratio(s["glyph_ink_count"], s["expected_glyph_boxes"])
    s["intended_visible_rate"] = _ratio(s["intended_visible_samples"], len(positives))
    s["font_coverage_rate"] = _ratio(s["font_coverage_samples"], len(positives))
    s["line_boxes_rate"] = _ratio(s["line_boxes_samples"], len(positives))
    s["serialization_exact_rate"] = _ratio(s["serialization_exact_samples"], len(positives))
    return s


def _dataset_entry(state, rel, label, kind, role):
    directory = state / rel
    summary = _json(directory / "summary.json")
    rows = _jsonl(directory / "manifest.jsonl")
    positives = [r for r in rows if r.get("positive_or_negative") == "positive"]
    negatives = [r for r in rows if r.get("positive_or_negative") == "negative"]
    glyph = _glyph_stats(rows)
    screen = dict(summary.get("screen") or {})
    c5 = summary.get("c5", summary.get("entered_c5"))
    generated = summary.get("generated", summary.get("count", len(rows)))
    if c5 is None:
        c5 = int(screen.get("C5", 0))
    entry = {
        "label": label, "rel": rel, "kind": kind, "role": role,
        "attempts": summary.get("attempts", summary.get("count", len(rows))),
        "generated": generated,
        "positives": len(positives), "negatives": len(negatives),
        "valid_positives": summary.get("valid_positives"),
        "quality_failed": summary.get("quality_failures", summary.get("quality_failed", 0)),
        "generation_failed": summary.get("generation_failed", 0),
        "entered_c5": c5,
        "non_c5": generated - c5 if generated is not None and c5 is not None else None,
        "screen": screen,
        "positive_group_counts": dict(Counter(
            f"{r.get('language')}:{r.get('line_count')}" for r in positives)),
        "negative_type_counts": dict(Counter(r.get("negative_type") for r in negatives)),
        "boundary_types": dict(Counter(
            b for r in positives for b in (r.get("boundary_types") or []))),
        "font_families": dict(Counter(r.get("font_family") for r in positives)),
        "glyph": glyph,
        "manifest_sha256": summary.get("manifest_sha256"),
        "source_code_sha": summary.get("source_code_sha"),
        "generated_utc": summary.get("generated_utc"),
        "validation": (_json(directory / "validation.json")
                       if (directory / "validation.json").is_file() else None),
    }
    return entry


def dataset_totals(entries):
    keys = ("attempts", "generated", "positives", "valid_positives", "negatives",
            "quality_failed", "generation_failed", "entered_c5", "non_c5")
    out = {}
    for key in keys:
        vals = [e.get(key) for e in entries]
        out[key] = sum(v for v in vals if isinstance(v, (int, float))) if vals else 0
    screen = Counter()
    for entry in entries:
        screen.update(entry.get("screen") or {})
    out["screen"] = dict(screen)
    glyph_keys = ("expected_glyph_boxes", "glyph_ink_count", "intended_visible_samples",
                  "font_coverage_samples", "line_boxes_samples",
                  "serialization_exact_samples", "unexpected_truncation_samples",
                  "cmap_missing_occurrences", "notdef_occurrences", "blank_occurrences")
    g = {key: sum((e.get("glyph") or {}).get(key, 0) for e in entries) for key in glyph_keys}
    g["glyph_ink_coverage"] = _ratio(g["glyph_ink_count"], g["expected_glyph_boxes"])
    out["glyph"] = g
    return out


def dataset_table_rows(entries):
    rows = []
    for e in entries:
        rows.append([e["label"], _int(e["attempts"]), _int(e["generated"]), e["positives"],
                     e["valid_positives"], e["negatives"], _int(e["quality_failed"]),
                     _int(e["generation_failed"]), _int(e["entered_c5"]), _int(e["non_c5"])])
    return rows


def _valid_b_records(rows):
    return [r for r in rows if r.get("positive_or_negative") == "positive"
            and r.get("quality_status") == "valid"]


def _b_arm(records, arm, version=None):
    return assembler._score_arm(records, arm, version)


def _b_slices(records, version="v3"):
    out = []
    for language in ("zh", "en", "mixed"):
        for line_count in (2, 3, 4):
            subset = [r for r in records if r.get("language") == language
                      and r.get("line_count") == line_count]
            arm = _b_arm(subset, "B4", version)
            out.append({
                "language": language, "line_count": line_count,
                "n": arm["n"], "strict_em": arm["all_effective_correct_rate"],
                "boundary_accuracy": arm["boundary_accuracy"],
                "region_cer": arm["region_cer"],
                "acceptance_rate": arm["acceptance_rate"],
            })
    return out


def _b_correct_sets(records, version):
    return {row["sample_key"] for row in _b_arm(records, "B4", version)["records"]
            if row["correct"]}


def _b_consistency(records, stored_arm, version="v3"):
    recomputed = _b_arm(records, "B4", version)
    keys = ("all_effective_correct_rate", "boundary_accuracy", "acceptance_rate",
            "accepted_em", "region_cer")
    mismatches = {}
    for key in keys:
        a, b = recomputed.get(key), stored_arm.get(key)
        if a is None or b is None:
            if a is not b:
                mismatches[key] = [a, b]
        elif abs(float(a) - float(b)) > 1e-12:
            mismatches[key] = [a, b]
    return {"equal": not mismatches, "mismatches": mismatches}


def _dist_check(dist, hard_quality):
    checks = {
        "mean_core_tv_le_0.10": (dist.get("mean_core_tv") is not None
                                 and dist["mean_core_tv"] <= THRESHOLDS["mean_core_tv_max"]),
        "single_core_tv_le_0.20": (dist.get("max_core_tv") is not None
                                   and dist["max_core_tv"] <= THRESHOLDS["single_core_tv_max"]),
        "joint_tv_le_0.25": (dist.get("max_joint_tv") is not None
                             and dist["max_joint_tv"] <= THRESHOLDS["joint_tv_max"]),
        "support_missing_bins_zero": dist.get("support_missing_bins") == 0,
        "hard_quality_all_pass": bool(hard_quality),
    }
    core = dist.get("core_tv") or {}
    joint = dist.get("joint_tv") or {}
    worst_feature = max(core, key=core.get) if core else None
    worst_joint = max(joint, key=joint.get) if joint else None
    return {"checks": checks, "passed_checks": sum(bool(v) for v in checks.values()),
            "checks_total": len(checks), "passed": all(checks.values()),
            "worst_feature": worst_feature,
            "worst_feature_tv": core.get(worst_feature) if worst_feature else None,
            "worst_joint": worst_joint, "worst_joint_tv": joint.get(worst_joint) if worst_joint else None}


def _prefilter_checks(ev):
    m = ev["policy"]["metrics"]
    p0 = ev["baselines"]["P0"]["metrics"]
    bg = ev.get("baseline_gates") or {}
    quality = {
        "retained_U_ge_95pct": (m.get("retained_U_rate") is not None
                                and m["retained_U_rate"] >= THRESHOLDS["retained_U_min"]),
        "fixed_not_reduced": (m.get("retained_fixed") is not None
                              and m["retained_fixed"] >= m.get("original_fixed", 0)),
        "lost_not_increased_vs_P0": m.get("lost") is not None and m["lost"] <= p0["lost"],
        "critical_lost_not_increased_vs_P0": (
            m.get("critical_lost") is not None and m["critical_lost"] <= p0["critical_lost"]),
        "not_all_reject": m.get("A", 0) > 0 and (m.get("early_reject_rate") or 0) < 1,
        "P0_reproduces_RM": bg.get("P0_reproduces_RM") is True,
        "all_reject_reproduces_T": (bg.get("all_reject_U_zero") is True
                                    and bg.get("all_reject_reproduces_T_fixed") is True),
    }
    cost = {
        "invalid_cost_avoided_ge_25pct": (
            m.get("invalid_cost_avoidance_rate") is not None
            and m["invalid_cost_avoidance_rate"] >= THRESHOLDS["invalid_cost_avoided_min"]),
        "incremental75_positive": (
            m["cost"]["75"].get("incremental_ms") is not None
            and m["cost"]["75"]["incremental_ms"] > THRESHOLDS["incremental75_min_exclusive"]),
        "cost_denominator_nonzero": (m.get("invalid_cost_total_ms") or 0) > 0,
        "cpu_measured_5_repeats": (
            ev["worker"].get("repeat", 0) >= 5 and ev["worker"].get("warmup", 0) >= 1
            and ev["worker"].get("failed_decisions") == 0
            and ev["worker"].get("median_full_pass_ms") is not None),
    }
    return {"quality_checks": quality, "cost_checks": cost,
            "quality_passed": all(quality.values()), "cost_passed": all(cost.values())}


def _policy_counts(ev):
    m = ev["policy"]["metrics"]
    p0 = ev["baselines"]["P0"]["metrics"]
    n = m["N"]
    rejected = round((m.get("early_reject_rate") or 0.0) * n)
    passed = n - rejected
    original_accepts = p0["A"]
    rejected_rm_accepts = p0["A"] - m["A"]
    missed_original_rejects = passed - m["A"]
    return {
        "N": n, "rejected": rejected, "passed": passed,
        "original_rm_accepts": original_accepts,
        "original_rm_rejects": n - original_accepts,
        "rejected_rm_accepts": rejected_rm_accepts,
        "missed_original_rejects": missed_original_rejects,
        "correct_retained_U": m.get("retained_U"),
        "retained_U": m.get("retained_U"),
        "original_U": m.get("original_U"),
        "retained_fixed": m.get("retained_fixed"),
        "original_fixed": m.get("original_fixed"),
        "U_lost_to_gate": m.get("original_U", 0) - m.get("retained_U", 0),
        "fixed_lost_to_gate": m.get("original_fixed", 0) - m.get("retained_fixed", 0),
    }


def _ledger(source):
    return source


def _feedback_counts(ledger):
    counts = {"G": 0, "B": 0, "P": 0}
    for row in ledger.get("revisions", []):
        if row.get("feedback_source", "").startswith("initial"):
            continue
        counts[row.get("stage", "?")] = counts.get(row.get("stage", "?"), 0) + 1
    return counts


def build_aggregate(state_dir=None, receipt_path=None):
    state = Path(state_dir or _default_state())
    receipt_path = Path(receipt_path or _default_receipt())
    guard = runtime.HoldoutAccessGuard(state, receipt_path)
    receipt = guard.receipt()
    final_audit = _json(state / "stages" / "final_audit.json")
    if final_audit.get("schema") != "hd.r010.final_audit.v1":
        raise ValueError("wrong final audit schema")
    if final_audit.get("freeze_receipt_sha256") != _sha_file(receipt_path):
        raise ValueError("final audit does not bind the current freeze receipt")
    if final_audit.get("freeze_receipt_code_fingerprint") != receipt.get("code_fingerprint"):
        raise ValueError("final audit/freeze code fingerprint mismatch")
    if receipt.get("task_base_sha") != R010_BASE_SHA or receipt.get("r009_final_head") != R009_FINAL_HEAD:
        raise ValueError("base/parent commit mismatch")
    measured_sha = final_audit.get("measured_git_commit") or receipt.get("git_head_sha")
    test_receipt_path = receipt_path.parent / "test_receipt.json"
    test_receipt = _json(test_receipt_path)
    if test_receipt.get("exit_code") != 0 or test_receipt.get("all_passed") is not True:
        raise ValueError("final test receipt is not completely passing")
    split_summary = _json(state / "data" / "split_summary.json")
    split_reproduction = _json(state / "data" / "split_reproduction.json")
    stage_meta = _json(state / "data" / "stage_commits.json")
    environment = _json(state / "data" / "environment.json")

    datasets = [
        _dataset_entry(state, "challenge/dev/baseline",
                       "Balanced Challenge dev · baseline（保留失败变体）", "balanced", "baseline"),
        _dataset_entry(state, "challenge/dev/validated",
                       "Balanced Challenge dev · validated", "balanced", "final_dev"),
        _dataset_entry(state, "challenge/holdout/validated",
                       "Balanced Challenge holdout · validated", "balanced", "final_holdout"),
        _dataset_entry(state, "natural/natural_dev/G0",
                       "Natural Distribution dev · G0", "natural", "final_dev"),
        _dataset_entry(state, "natural/natural_dev/G1",
                       "Natural Distribution dev · G1", "natural", "final_dev"),
        _dataset_entry(state, "natural/natural_dev/G2",
                       "Natural Distribution dev · G2 / G*", "natural", "final_dev"),
        _dataset_entry(state, "natural/natural_holdout/G0",
                       "Natural Distribution holdout · G0", "natural", "final_holdout"),
        _dataset_entry(state, "natural/natural_holdout/G2",
                       "Natural Distribution holdout · G2 / G*", "natural", "final_holdout"),
    ]
    all_totals = dataset_totals(datasets)
    final_entries = [e for e in datasets if e["role"] != "baseline"]
    final_totals = dataset_totals(final_entries)
    baseline_entry = datasets[0]

    # B: reversible assembly, B0-B4/B*.
    b_dev = _json(state / "stages" / "B_align.json")
    b_holdout = final_audit["B_holdout"]
    dev_rows = _jsonl(state / "challenge" / "dev" / "validated" / "manifest.jsonl")
    hold_rows = _jsonl(state / "challenge" / "holdout" / "validated" / "manifest.jsonl")
    valid_dev = _valid_b_records(dev_rows)
    valid_hold = _valid_b_records(hold_rows)
    dev_consistency = _b_consistency(valid_dev, b_dev["arms"]["B4-v3"])
    hold_consistency = _b_consistency(valid_hold, b_holdout["arms"]["B4-v3"])
    dev_v1 = _b_correct_sets(valid_dev, "v1")
    dev_v3 = _b_correct_sets(valid_dev, "v3")
    hold_v1 = _b_correct_sets(valid_hold, "v1")
    hold_v3 = _b_correct_sets(valid_hold, "v3")
    assembly = {
        "dev": {
            "manifest_sha256": b_dev.get("manifest_sha256")
            or _json(state / "challenge/dev/validated/summary.json").get("manifest_sha256"),
            "oracle1": b_dev["oracle1"], "arms": b_dev["arms"],
            "comparisons": b_dev["comparisons"],
            "v1_v3": {"fixed": len(dev_v3 - dev_v1), "new_damage": len(dev_v1 - dev_v3),
                      "correct_before": len(dev_v1), "correct_after": len(dev_v3)},
            "slices_bstar": _b_slices(valid_dev),
            "recompute_check": dev_consistency,
        },
        "holdout": {
            "oracle1": b_holdout["oracle1"], "arms": b_holdout["arms"],
            "comparisons": b_holdout["comparisons"],
            "v1_v3": {"fixed": len(hold_v3 - hold_v1), "new_damage": len(hold_v1 - hold_v3),
                      "correct_before": len(hold_v1), "correct_after": len(hold_v3)},
            "slices_bstar": _b_slices(valid_hold),
            "recompute_check": hold_consistency,
        },
        "r009_replication": b_dev["r009_replication"],
        "ambiguity": b_dev.get("ambiguity") or b_holdout.get("ambiguity"),
        "measured_code_sha": b_dev.get("measured_code_sha"),
        "holdout_measured_code_sha": final_audit.get("freeze_receipt_code_fingerprint"),
    }
    if not dev_consistency["equal"] or not hold_consistency["equal"]:
        raise RuntimeError("B evidence does not reproduce the sealed development/holdout metrics")

    # C: natural generator versions and distribution alignment.
    c_dev = {}
    measured_code = {}
    for version in ("G0", "G1", "G2"):
        payload = _json(state / "stages" / f"C_align_{version}.json")
        row = dict(payload["results"][version])
        row["dist_check"] = _dist_check(row["distribution"], row.get("hard_quality_all_pass"))
        c_dev[version] = row
        measured_code[version] = payload.get("measured_code_sha")
    c_holdout = dict(final_audit["C_holdout"])
    c_holdout_versions = {}
    for version, row in c_holdout["versions"].items():
        row = dict(row)
        row["dist_check"] = _dist_check(row["distribution"], row.get("hard_quality_all_pass"))
        c_holdout_versions[version] = row
    c_holdout["versions"] = c_holdout_versions
    real_to_real = _json(state / "stages" / "C_real_to_real.json")
    selection = _json(state / "data" / "final_selection.json")
    c_selection = selection["G"]

    # D: policy replay, baselines, random control and source bootstrap.
    p1 = _json(state / "policy/real_fit/P1-v1-cheap-geometry/policy_evaluation.json")
    p2 = _json(state / "policy/real_fit/P2-v1-enhanced-visual/policy_evaluation.json")
    d_random_fit = _json(state / "stages" / "D_random.json")
    d_bootstrap_fit = _json(state / "stages" / "D_bootstrap_real_fit.json")
    d_empty = _json(state / "stages" / "D_empty_path.json")
    d_replay = _json(state / "stages" / "D_replay_real_fit_P2-v1-enhanced-visual.json")
    d_holdout = final_audit["D_holdout"]
    p_audit = d_holdout["policy_evaluation"]
    p_audit_random = d_holdout["random_filter"]
    p_audit_boot = d_holdout["source_bootstrap"]
    p_selection = selection["P"]

    def pack_policy(ev, name, boot=None, extra=None):
        return {
            "policy_version": name, "evaluation": ev,
            "metrics": ev["policy"]["metrics"],
            "P0": ev["baselines"]["P0"]["metrics"],
            "AllReject": ev["baselines"]["P-AllReject"]["metrics"],
            "baseline_gates": ev.get("baseline_gates"),
            "worker": ev["worker"], "input_sha256": ev.get("worker_input_manifest_sha256"),
            "decisions_sha256": ev.get("decisions_sha256"),
            "measured_code_sha": ev.get("measured_code_sha"),
            "counts": _policy_counts(ev),
            "prefilter_checks": _prefilter_checks(ev),
            "bootstrap": boot,
            "extra": extra or {},
        }

    policy = {
        "real_fit": {
            "P1": pack_policy(p1, "P1-v1-cheap-geometry",
                              (d_bootstrap_fit.get("by_policy") or {}).get("P1-v1-cheap-geometry")),
            "P2": pack_policy(p2, "P2-v1-enhanced-visual",
                              (d_bootstrap_fit.get("by_policy") or {}).get("P2-v1-enhanced-visual")),
            "random": d_random_fit, "empty_path": d_empty, "replay": d_replay,
        },
        "real_audit": {
            "P2": pack_policy(p_audit, "P2-v1-enhanced-visual", p_audit_boot),
            "random": p_audit_random,
        },
        "selection": p_selection,
        "input_contract": _worker_contract(),
    }

    # Simulator, serialization, boundary, distribution and prefilter gates.
    sim_checks = {
        "positive_valid_all": all(e["valid_positives"] == e["positives"]
                                  for e in final_entries),
        "quality_failed_zero": final_totals["quality_failed"] == 0,
        "generation_failed_zero": final_totals["generation_failed"] == 0,
        "glyph_ink_coverage_100pct": (
            final_totals["glyph"]["glyph_ink_count"]
            == final_totals["glyph"]["expected_glyph_boxes"]),
        "intended_visible_all": all(
            e["glyph"]["intended_visible_samples"] == e["glyph"]["positives"]
            for e in final_entries),
        "font_cmap_coverage_all": all(
            e["glyph"]["font_coverage_samples"] == e["glyph"]["positives"]
            and e["glyph"]["cmap_missing_occurrences"] == 0
            and e["glyph"]["notdef_occurrences"] == 0
            and e["glyph"]["blank_occurrences"] == 0 for e in final_entries),
        "line_boxes_in_canvas_all": all(
            e["glyph"]["line_boxes_samples"] == e["glyph"]["positives"]
            and e["glyph"]["unexpected_truncation_samples"] == 0 for e in final_entries),
        "gt_serialization_exact_all": all(
            e["glyph"]["serialization_exact_samples"] == e["glyph"]["positives"]
            for e in final_entries),
    }
    sim_passed = all(sim_checks.values())
    sim_n = final_totals["valid_positives"]
    sim_d = final_totals["positives"]
    sim_gate = {
        "threshold": "最终保留正例有效、字体 cmap、可见墨迹、画布、GT 序列化全部 100%；失败与截断为 0",
        "numerator": sim_n, "denominator": sim_d,
        "result": "PASS" if sim_passed else "FAIL", "passed": sim_passed,
        "ci95": _wilson(sim_n, sim_d),
        "checks": sim_checks, "evidence_level": "synthetic/measured",
        "evidence_limit": (f"最终保留的 {len(final_entries)} 个数据集，不含 {baseline_entry['attempts']} 次基线失败变体；"
                           "合成契约不等于 OCR 性能"),
        "impact": ("字体、字形、画布和 GT 序列化契约可作为后续实验入口；"
                   "不证明真实分布或真实 OCR 质量"),
    }

    o_dev, o_hold = b_dev["oracle1"], b_holdout["oracle1"]
    ser_n = int(o_dev["correct"]) + int(o_hold["correct"])
    ser_d = int(o_dev["n"]) + int(o_hold["n"])
    ser_passed = (o_dev["strict_em"] == 1.0 and o_hold["strict_em"] == 1.0
                  and sim_checks["gt_serialization_exact_all"])
    sim_gate["checks"]["oracle1_serialization_only"] = True
    serialization_gate = {
        "threshold": "Oracle 1 在所有有效开发正例与保留正例上 Strict EM=100%、CER=0、关键序列损坏=0",
        "numerator": ser_n, "denominator": ser_d,
        "result": "PASS" if ser_passed else "FAIL", "passed": ser_passed,
        "ci95": _wilson(ser_n, ser_d),
        "detail": {"dev": o_dev, "holdout": o_hold},
        "evidence_level": "synthetic/contract; not autonomous OCR",
        "evidence_limit": "只验证给定正确逐行文本/边界类型后的可逆序列化",
        "impact": "Oracle 1 不是 OCR 自主性能；B4 仍是负结果需要单独判断",
    }

    bstar_dev = b_dev["arms"]["B4-v3"]
    bstar_hold = b_holdout["arms"]["B4-v3"]
    literal_total = int(sum(bstar_dev["confusion"].get("LITERAL_HYPHEN", {}).values()))
    literal_ok = int(bstar_dev["confusion"].get("LITERAL_HYPHEN", {}).get("LITERAL_HYPHEN", 0))
    ambiguity_pairs = len((b_dev.get("ambiguity") or b_holdout.get("ambiguity") or {}).get("pairs") or [])
    boundary_passed = bool(
        bstar_dev.get("all_effective_correct_rate") == 1.0
        and bstar_hold.get("all_effective_correct_rate") == 1.0
        and (ambiguity_pairs == 0 or (bstar_dev.get("acceptance_rate") or 0) < 1.0))
    boundary_gate = {
        "threshold": ("B 任务没有给 B4 预注册数值门槛；Oracle 1=100% 只验证序列化；"
                      "本轮可靠性必要条件=dev/holdout 全体 EM 100%、存在歧义时允许拒绝；"
                      "这是对 B 任务退出条件的独立审阅判定，不是新增数值调参门槛"),
        "numerator": int(round((bstar_dev.get("all_effective_correct_rate") or 0.0)
                               * (bstar_dev.get("n") or 0))),
        "denominator": bstar_dev.get("n"),
        "result": "FAIL / BOUNDARY_POLICY_HOLD", "passed": boundary_passed,
        "ci95": _wilson(int(round((bstar_dev.get("all_effective_correct_rate") or 0.0)
                                  * (bstar_dev.get("n") or 0))), bstar_dev.get("n")),
        "detail": {
            "dev": {"n": bstar_dev["n"], "strict_em": bstar_dev["all_effective_correct_rate"],
                    "boundary_accuracy": bstar_dev["boundary_accuracy"],
                    "acceptance_rate": bstar_dev["acceptance_rate"],
                    "accepted_em": bstar_dev["accepted_em"],
                    "hard_precision": bstar_dev["hard_break_precision"],
                    "hard_recall": bstar_dev["hard_break_recall"],
                    "soft_wrap": bstar_dev["soft_wrap_accuracy"],
                    "hyphen_recovery": bstar_dev["hyphen_recovery_accuracy"],
                    "literal_hyphen_correct": literal_ok, "literal_hyphen_total": literal_total},
            "holdout": {"n": bstar_hold["n"], "strict_em": bstar_hold["all_effective_correct_rate"],
                        "boundary_accuracy": bstar_hold["boundary_accuracy"],
                        "acceptance_rate": bstar_hold["acceptance_rate"],
                        "accepted_em": bstar_hold["accepted_em"]},
        },
        "evidence_level": "synthetic dev + synthetic holdout",
        "evidence_limit": (f"B4 对所有正例 ACCEPT；{ambiguity_pairs} 个视觉相同但逻辑合法的歧义对无法区分；"
                           "LITERAL_HYPHEN 与 HYPHEN_CONTINUATION 的语义歧义未解决"),
        "impact": "不能把 B4/B* 当成可靠自主行界策略；保留为负结果，不进入替换主张",
    }

    dev_g2 = c_dev["G2"]
    hold_g2 = c_holdout["versions"]["G2"]
    dev_g0 = c_dev["G0"]
    hold_g0 = c_holdout["versions"]["G0"]
    dist_n = (dev_g2["dist_check"]["passed_checks"]
              + hold_g2["dist_check"]["passed_checks"])
    dist_d = dev_g2["dist_check"]["checks_total"] + hold_g2["dist_check"]["checks_total"]
    dist_passed = dev_g2["dist_check"]["passed"] and hold_g2["dist_check"]["passed"]
    hold_boot_metrics = (hold_g2.get("bootstrap") or {}).get("metrics") or {}
    dist_ci = (hold_boot_metrics.get("mean_core_tv") or {}).get("ci95")
    distribution_gate = {
        "threshold": ("核心平均 TV<=0.10；单核心 TV<=0.20；预注册联合 TV<=0.25；"
                      "真实>=5%重要分桶不在合成中完全缺失；字体/GT 硬质量全通过"),
        "numerator": dist_n, "denominator": dist_d,
        "result": "FAIL / DISTRIBUTION_HOLD" if not dist_passed else "PASS",
        "passed": dist_passed, "ci95": dist_ci,
        "detail": {
            "dev_G2": dev_g2["dist_check"],
            "holdout_G2": hold_g2["dist_check"],
            "dev": {"G0": dev_g0["distribution"]["mean_core_tv"],
                    "G2": dev_g2["distribution"]["mean_core_tv"],
                    "G0_joint": dev_g0["distribution"]["max_joint_tv"],
                    "G2_joint": dev_g2["distribution"]["max_joint_tv"]},
            "holdout": {"G0": hold_g0["distribution"]["mean_core_tv"],
                        "G2": hold_g2["distribution"]["mean_core_tv"],
                        "G0_joint": hold_g0["distribution"]["max_joint_tv"],
                        "G2_joint": hold_g2["distribution"]["max_joint_tv"]},
        },
        "evidence_level": "Real-Fit dev + Real-Audit one-time (previously exposed, newly locked split)",
        "evidence_limit": "G* 由预注册顺序在未达阈值时仍必须选择；Real-Audit 不是全新外测",
        "impact": ("G2 只能作为可追溯开发画像，不应被当成真实 C5 的无偏替代；"
                   "不据此宣称 OCR 提升；下一轮仍需新的分布机制"),
    }

    revision_ledger = _json(state / "data" / "revision_ledger.json")
    engineering_incidents = _json(state / "data" / "engineering_incidents.json")
    feedback_counts = _feedback_counts(revision_ledger)
    feedback_rows = [r for r in revision_ledger.get("revisions", [])
                     if not str(r.get("feedback_source", "")).startswith("initial")]
    feedback_complete = all(
        r.get("feedback_time_utc") and r.get("hypothesis")
        and r.get("failure_type") and r.get("code_before_sha")
        and r.get("code_after_sha") and r.get("input_manifest_sha")
        and r.get("output_before_sha") and r.get("output_after_sha") is not None
        for r in feedback_rows)
    caps_ok = (feedback_counts.get("G", 0) <= 2 and feedback_counts.get("B", 0) <= 2
               and feedback_counts.get("P", 0) <= 2)
    heuristic_passed = bool(feedback_complete and caps_ok
                            and revision_ledger.get("engineering_repair_count") is not None)
    heuristic_gate = {
        "threshold": "生成器≤2、边界策略≤2、前置门控≤2 次反馈修订；每次单机制且有更早失败证据；工程修复与策略学习分开计",
        "numerator": len(feedback_rows), "denominator": len(feedback_rows),
        "result": "PASS" if heuristic_passed else "FAIL", "passed": heuristic_passed,
        "ci95": None,
        "detail": {"feedback_revision_counts": feedback_counts,
                   "caps": {"G": 2, "B": 2, "P": 2},
                   "engineering_repair_count": revision_ledger.get("engineering_repair_count"),
                   "feedback_rows_complete": feedback_complete},
        "evidence_level": "revision ledger / Git history",
        "evidence_limit": "反馈时间来自本机封存日志；G1/G2 合并了若干工程修复但未增加反馈修订计数",
        "impact": f"{len(feedback_rows)} 次反馈修订可追溯；工程修复不构成策略学习证据，失败版本保留",
    }

    q_fit = policy["real_fit"]["P2"]["prefilter_checks"]
    q_audit = policy["real_audit"]["P2"]["prefilter_checks"]
    quality_checks = {"real_fit": q_fit["quality_checks"], "real_audit": q_audit["quality_checks"]}
    cost_checks = {"real_fit": q_fit["cost_checks"], "real_audit": q_audit["cost_checks"]}
    q_total = sum(len(v) for v in quality_checks.values())
    q_pass = sum(bool(x) for checks in quality_checks.values() for x in checks.values())
    c_total = sum(len(v) for v in cost_checks.values())
    c_pass = sum(bool(x) for checks in cost_checks.values() for x in checks.values())
    quality_passed = q_fit["quality_passed"] and q_audit["quality_passed"]
    cost_passed = q_fit["cost_passed"] and q_audit["cost_passed"]
    audit_boot = p_audit_boot.get("metrics") or {}
    quality_gate = {
        "threshold": ("保留原正确接管>=95%；fixed 不减少；lost 不增加；critical_lost 不增加；"
                      "不得全拒绝；P0 复现 RM 且 AllReject 复现 T"),
        "numerator": q_pass, "denominator": q_total,
        "result": "PASS" if quality_passed else "FAIL / POLICY_HOLD", "passed": quality_passed,
        "ci95": (audit_boot.get("retained_U_rate") or {}).get("ci95"),
        "detail": {
            "real_fit": q_fit["quality_checks"], "real_audit": q_audit["quality_checks"],
            "real_fit_counts": policy["real_fit"]["P2"]["counts"],
            "real_audit_counts": policy["real_audit"]["P2"]["counts"],
            "real_audit_source_bootstrap": audit_boot,
        },
        "evidence_level": "offline counterfactual replay of R009 V0 + real CPU worker",
        "evidence_limit": ("Real-Fit/Real-Audit 分别报告；Real-Audit 来源较少且不是全新外测；"
                           "本结果不证明新模型上的实际质量"),
        "impact": ("P* 是否保留正确接管；未过则标记 POLICY_HOLD，不应进入小模型重验"),
    }
    cost_gate = {
        "threshold": ("原最终拒绝的已计小模型时间至少提前避免 25%；"
                      "75% 情景相对原 RM Incremental>0；真实 CPU 可测且非空路径；不得全拒绝"),
        "numerator": c_pass, "denominator": c_total,
        "result": "PASS" if cost_passed else "FAIL / COST_HOLD", "passed": cost_passed,
        "ci95": (audit_boot.get("invalid_cost_avoidance_rate") or {}).get("ci95"),
        "detail": {
            "real_fit": q_fit["cost_checks"], "real_audit": q_audit["cost_checks"],
            "real_fit_cost75": policy["real_fit"]["P2"]["metrics"]["cost"]["75"],
            "real_audit_cost75": policy["real_audit"]["P2"]["metrics"]["cost"]["75"],
            "real_fit_worker": p2["worker"], "real_audit_worker": p_audit["worker"],
            "empty_path": d_empty,
            "real_fit_replay": d_replay.get("saved_match"),
        },
        "evidence_level": "real CPU timing + offline counterfactual cost",
        "evidence_limit": (f"G 是 {p2['worker'].get('repeat')} 次完整遍历的中位墙钟，不含进程加载；"
                           "历史 W_i 为 R008 严格可归属，未重测旧模型；"
                           "完整 Net Saving 因缺少全部组件保持 null"),
        "impact": ("前置过滤是否值得继续研究；相对 T/PaddleOCR-VL 无正收益证据，"
                   "不得写成实际加速或替换成功"),
    }

    reveal_path = state / "reveal_state.json"
    reveal_state = _json(reveal_path) if reveal_path.is_file() else {}
    revealed = reveal_state.get("revealed") or {}
    new_calls = {
        "new_model_calls": final_audit.get("new_model_calls"),
        "new_training_runs": final_audit.get("new_training_runs"),
        "new_gpu_inference": final_audit.get("new_gpu_inference"),
        "new_npu_inference": final_audit.get("new_npu_inference"),
        "new_external_model_calls": final_audit.get("new_external_model_calls"),
        "new_official_scores": final_audit.get("new_official_scores"),
    }
    freeze_utc = final_audit.get("freeze_created_utc")
    audit_start_utc = final_audit.get("audit_started_utc")
    evidence_checks = {
        "freeze_receipt_is_read_only": receipt.get("read_only") is True,
        "freeze_receipt_sha_matches_final_audit": (
            final_audit.get("freeze_receipt_sha256") == _sha_file(receipt_path)),
        "code_fingerprint_matches_current_source": (
            receipt.get("code_fingerprint") == runtime.source_code_sha()),
        "freeze_before_audit": bool(freeze_utc and audit_start_utc and freeze_utc < audit_start_utc),
        "frozen_commit_matches_audit_commit": (
            receipt.get("git_head_sha") == final_audit.get("measured_git_commit")),
        "clean_tree_at_freeze": receipt.get("git_tree_clean") is True,
        "clean_tree_at_audit": final_audit.get("git_tree_clean_at_audit") is True,
        "single_reveal": list(revealed) == ["unified_holdout"] and not reveal_state.get("violations"),
        "no_resume_or_duplicate": final_audit.get("resume_of_already_revealed") is False
        and final_audit.get("already_partially_or_fully_revealed") is False,
        "tests_all_pass": test_receipt.get("all_passed") is True
        and test_receipt.get("exit_code") == 0,
        "zero_new_model_training_gpu_npu_external_official": all(v == 0 for v in new_calls.values()),
    }
    evidence_passed = all(evidence_checks.values())
    evidence_gate = {
        "threshold": ("统一冻结早于任何保留组/Real-Audit 读取；仓库外只读回执与代码/提交绑定；"
                      "一次性揭示；测试全过；新模型/训练/GPU/NPU/外部/官方评分=0；无泄漏"),
        "numerator": sum(bool(v) for v in evidence_checks.values()),
        "denominator": len(evidence_checks),
        "result": "PASS" if evidence_passed else "FAIL / EVIDENCE_HOLD",
        "passed": evidence_passed, "ci95": None,
        "detail": {"checks": evidence_checks, "revealed": list(revealed),
                   "reveal_violations": len(reveal_state.get("violations") or []),
                   "new_call_counters": new_calls},
        "evidence_level": "repository-external receipt + sealed audit state",
        "evidence_limit": ("Real-Audit 是先前已暴露的 Z+Adapt 上新锁定的内部审计划分；"
                           f"split lock 的旧 source_code_sha 来自未提交草稿，已用提交代码复现并保留全部 {split_summary['total']['N']} 个槽位归属"),
        "impact": "证据完整性通过才允许发布；不代表质量或替换门槛通过",
    }

    gates = {
        "SIMULATOR_VALIDITY": sim_gate,
        "SERIALIZATION_VALIDITY": serialization_gate,
        "BOUNDARY_POLICY": boundary_gate,
        "DISTRIBUTION_ALIGNMENT": distribution_gate,
        "HEURISTIC_ITERATION": heuristic_gate,
        "PRE_FILTER_QUALITY": quality_gate,
        "PRE_FILTER_COST": cost_gate,
        "EVIDENCE_INTEGRITY": evidence_gate,
    }
    flags = []
    flags.append("SIMULATOR_READY" if (sim_passed and ser_passed) else "SIMULATOR_HOLD")
    if not boundary_passed:
        flags.append("BOUNDARY_POLICY_HOLD")
    if not dist_passed:
        flags.append("DISTRIBUTION_HOLD")
    if not quality_passed:
        flags.append("POLICY_HOLD")
    if not cost_passed:
        flags.append("COST_HOLD")
    if not evidence_passed:
        flags.append("EVIDENCE_HOLD")
    status = ("COMPLETE"
              if (final_audit.get("status") == "COMPLETE" and evidence_passed
                  and test_receipt.get("all_passed") is True)
              else "PARTIAL")
    decision = "RESEARCH_HOLD" if any(str(f).endswith("HOLD") for f in flags) else "RESEARCH_READY"
    model_retest = bool(sim_passed and ser_passed and evidence_passed
                        and quality_passed and cost_passed)
    next_priority = (
        "在另行授权与新预注册下，以 P2-v1-enhanced-visual 作为唯一前置门控，"
        "对 PP-OCRv5_mobile_rec 做真实小模型端到端受控重验；仍须保留分布差距和负 Partial Margin 作为限制。"
        if model_retest else
        "先修复 Real-Audit 上未通过的前置门控/成本机制并重新预注册；暂不进入小模型重验。"
    )
    selection = _json(state / "data" / "final_selection.json")
    stage_commits = list(stage_meta.get("stage_commits") or [])
    stage_commits.append({
        "role": "code_freeze_and_independent_audit",
        "description": "A-D unified freeze code and one-time independent audit",
        "sha": measured_sha, "short": _short(measured_sha),
    })
    r009 = _json(ROOT / "reports" / "r009" / "results.json")
    r009_rm = next((arm for arm in r009["real"]["views"]["HL"]["arms"]
                    if arm.get("arm") == "RM"), {})
    r009_history = {
        "status": r009["status"], "decision": r009["decision"], "flags": r009["flags"],
        "base_sha": r009.get("base_sha"), "measured_sha": r009.get("measured_sha"),
        "glyph": r009["synthetic"]["glyph_audit"],
        "p1_deletions": r009["revise_02"]["P1_character_deletions"]["totals"],
        "p2_chinese": {
            k: r009["revise_02"]["P2_chinese_damage"].get(k)
            for k in ("t_correct_total", "final_correct_total", "net_loss_total",
                      "lost_total", "chinese_lost", "chinese_share_of_net_loss",
                      "gross_lost_by_language", "fixed_by_language",
                      "net_loss_by_language", "t_correct_by_language",
                      "final_correct_by_language_including_fixed")
        },
        "p1_attribution": r009["revise_02"]["P1_character_deletions"].get("attribution"),
        "p2_classification": r009["revise_02"]["P2_chinese_damage"].get("classification"),
        "p4": {
            "scenario_count": r009["revise_02"]["P4_economics_boundary"].get("scenario_count"),
            "rejected_cost_share": r009["revise_02"]["P4_economics_boundary"].get("rejected_cost_share"),
            "required_speedup": r009["revise_02"]["P4_economics_boundary"].get("required_speedup_at_zero_prefilter"),
            "note": r009["revise_02"]["P4_economics_boundary"].get("note"),
        },
        "real_RM": {"Q": r009_rm.get("Q"), "A": r009_rm.get("A_all", r009_rm.get("accept_q")),
                    "U": r009_rm.get("correct_accept"), "T": r009_rm.get("t_correct"),
                    "final_correct": r009_rm.get("final_correct"),
                    "lost": r009_rm.get("lost"), "critical_lost": r009_rm.get("critical_lost")},
        "synthetic_assembly": r009["synthetic"].get("assembly"),
        "results_sha256": _sha_file(ROOT / "reports" / "r009" / "results.json"),
    }

    incidents_by_id = {x["id"]: x for x in engineering_incidents["incidents"]}
    b12 = b_dev["comparisons"]["v1->v2"]
    failures = [
        (f"B4-v2 未采用：严格 EM {b12['correct_before']}->{b12['correct_after']}，"
         f"new damage {b12['new_damage']}；B4-v3 相对 v1 仍有 "
         f"{assembly['dev']['v1_v3']['new_damage']} 个新的严格 EM 损坏。"),
        f"P1-v1-cheap-geometry 未选为 P*：无效计算时间避免 {_pct(p1['policy']['metrics'].get('invalid_cost_avoidance_rate'))} < 25%；"
        "其几何门规则保留在 P2 中。",
        "分布未对齐：G2（G*）开发/保留两套门槛均未全通过；最终科学标记保留 DISTRIBUTION_HOLD。",
        (f"B4-v3 始终 ACCEPT，不能区分 {ambiguity_pairs} 组视觉相同但逻辑合法的歧义；"
         f"LITERAL_HYPHEN 在开发集 {literal_ok}/{literal_total} 被分为 HYPHEN_CONTINUATION。"),
        (f"初始生成实现曾产生 {incidents_by_id['E02']['quality_failed']}/"
         f"{incidents_by_id['E03']['quality_failed']} 与 "
         f"{incidents_by_id['E04']['quality_failed']} 个工程质量失败样本，另记录 "
         f"{baseline_entry['quality_failed']} 个基线字体失败；均已保留，非策略反馈修订。"),
        "所有 P* 结果只来自离线反事实回放；没有新模型调用或官方评分。",
    ]
    limitations = [
        "Real-Audit 是先前已暴露的 Z+Adapt 数据上新锁定的内部审计划分，不是完全未见的外测；只用 Real-Fit 做新拟合/选择。",
        (f"原始 split lock 的 source_code_sha 来自未提交草稿；提交代码在独立目录复现了 "
         f"{split_summary['total']['N']} 个槽位的完全一致归属，记录在 split_reproduction.json。"),
        "G* 按预注册顺序在阈值失败时仍必须选择；G2 仍保留平均/单特征/联合分布差距。",
        (f"Real-Audit 只有 {split_summary['splits']['real_audit']['sources']} 个来源；"
         "分布 Bootstrap 和策略 Bootstrap 可能因来源少而不稳定；保留有效/无效抽样计数。"),
        "策略质量/成本是离线反事实，不是新的真实小模型测量；W_i 来自 R008 严格历史可归属，未重测旧耗时。",
        "P2 的 New Partial Margin 仍为负：相对原 T/PaddleOCR-VL 没有正收益证据；完整 Net Saving 因缺少必要成本组件为 null。",
        (f"G 是 {p2['worker'].get('repeat')} 次完整 worker 遍历的中位墙钟，不含进程加载；"
         "空路径只测了零记录控制。"),
        "SIMULATOR_READY 仅指合成契约、字形/画布和序列化；不指 OCR 质量或真实分布匹配。",
        "R009 的真实字符删除/中文损坏根因仍未解决；本轮没有新 OCR，不声称真实 OCR 改善。",
        "字体只在本机用于渲染，字体文件未上传；dev 与 holdout 使用不同字族，字体覆盖结论限定到所用字族。",
    ]
    freeze_payload = {
        "task_base_sha": receipt.get("task_base_sha"),
        "r009_final_head": receipt.get("r009_final_head"),
        "created_utc": final_audit.get("freeze_created_utc"),
        "version": final_audit.get("freeze_version") or receipt.get("version"),
        "selection": final_audit.get("freeze_selection") or receipt.get("selection"),
        "receipt_sha256": final_audit.get("freeze_receipt_sha256"),
        "receipt_version_digest": receipt.get("version_digest"),
        "git_head_sha": receipt.get("git_head_sha"),
        "git_tree_clean": receipt.get("git_tree_clean"),
        "git_branch": receipt.get("git_branch"),
        "code_fingerprint": receipt.get("code_fingerprint"),
        "read_only": receipt.get("read_only"),
        "input_hashes": final_audit.get("freeze_input_hashes") or receipt.get("input_hashes"),
    }
    aggregate = {
        "schema": "hd.r010.report.v1", "task": "R010",
        "revision": "R010-FINAL-01", "status": status, "decision": decision,
        "flags": flags, "replacement_status": "NOT_AN_OCR_REPLACEMENT",
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "base_sha": receipt["task_base_sha"], "r009_final_head": receipt["r009_final_head"],
        "measured_sha": measured_sha, "new_model_calls": new_calls["new_model_calls"],
        "new_official_scores": new_calls["new_official_scores"],
        "new_training_runs": new_calls["new_training_runs"],
        "new_gpu_inference": new_calls["new_gpu_inference"],
        "new_npu_inference": new_calls["new_npu_inference"],
        "new_external_model_calls": new_calls["new_external_model_calls"],
        "stage_commits": stage_commits, "environment": environment,
        "data_versions": {
            "scope": "R008 frozen C5; R009 sealed history; R010 Z+Adapt only",
            "split": split_summary, "split_reproduction": split_reproduction,
            "real_audit_scope": "Previously exposed data with a newly locked internal audit split",
            "seeds": SEEDS,
        },
        "freeze": freeze_payload,
        "audit": {
            "status": final_audit.get("status"),
            "scope": final_audit.get("scope"),
            "started_utc": final_audit.get("audit_started_utc"),
            "finished_utc": final_audit.get("audit_finished_utc"),
            "resume_of_already_revealed": final_audit.get("resume_of_already_revealed"),
            "already_partially_or_fully_revealed": final_audit.get("already_partially_or_fully_revealed"),
            "measured_git_commit": final_audit.get("measured_git_commit"),
            "git_tree_clean_at_audit": final_audit.get("git_tree_clean_at_audit"),
            "freeze_receipt_sha256": final_audit.get("freeze_receipt_sha256"),
            "single_reveal": list(revealed) == ["unified_holdout"]
            and not reveal_state.get("violations"),
            "reveal_at_utc": (revealed.get("unified_holdout") or {}).get("at_utc"),
            "reveal_violations": len(reveal_state.get("violations") or []),
        },
        "simulator": {
            "datasets": datasets, "totals": all_totals, "totals_final_only": final_totals,
            "baseline_retained_failure": baseline_entry,
        },
        "assembly": assembly,
        "generation": {
            "dev": c_dev, "holdout": c_holdout, "real_to_real": real_to_real,
            "selection": selection, "measured_code_fingerprints": measured_code,
            "real_fit_n": split_summary["splits"]["real_fit"]["N"],
            "real_fit_q_n": split_summary["splits"]["real_fit"]["Q"],
            "real_audit_n": c_holdout.get("real_audit_n"),
            "real_audit_q": c_holdout.get("real_audit_q"),
        },
        "policy": policy,
        "revisions": revision_ledger,
        "engineering_incidents": engineering_incidents,
        "r009_history": r009_history,
        "gates": gates,
        "tests": test_receipt,
        "failures": failures, "limitations": limitations,
        "worth_model_retest": model_retest, "next_priority": next_priority,
        "evidence": {
            "final_audit": final_audit,
            "split_reproduction": split_reproduction,
            "cis": {
                "real_fit_p2_source_bootstrap_seed": SEEDS["source_bootstrap"],
                "real_audit_p2_source_bootstrap_seed": SEEDS["source_bootstrap"],
                "distribution_holdout_cluster_bootstrap_seed": SEEDS["cluster_bootstrap"],
            },
        },
    }
    return aggregate


def _worker_contract():
    from .worker import ALLOWED_KEYS, FORBIDDEN_KEYS
    return {"allowed_keys": sorted(ALLOWED_KEYS), "forbidden_keys": sorted(FORBIDDEN_KEYS),
            "schema": "exact whitelist; worker rejects unknown keys"}


def _int(value):
    return "null" if value is None else f"{int(value):,}"


def _find_dataset(aggregate, rel):
    for entry in aggregate["simulator"]["datasets"]:
        if entry.get("rel") == rel:
            return entry
    raise KeyError(rel)


def _arm_row(name, arm):
    cpu = arm.get("cpu_ms_per_region") or {}
    return [
        name, arm.get("n"), _fmt(arm.get("all_effective_correct_rate")),
        _fmt(arm.get("accepted_em")), _fmt(arm.get("acceptance_rate"), 3),
        _fmt(arm.get("boundary_accuracy")),
        f"{_fmt(arm.get('hard_break_precision'), 3)}/{_fmt(arm.get('hard_break_recall'), 3)}",
        _fmt(arm.get("soft_wrap_accuracy"), 3),
        _fmt(arm.get("hyphen_recovery_accuracy"), 3),
        _fmt(arm.get("region_cer"), 5), _fmt(cpu.get("mean"), 4),
    ]


def _arm_table(arms, holdout=False):
    order = ["B0", "B1", "B2", "B3", "B4-v1", "B4-v2", "B4-v3"]
    rows = [_arm_row(name, arms[name]) for name in order if name in arms]
    return _table(["版本", "n", "全体 Strict EM", "接受内 EM", "接受率",
                   "Boundary Accuracy", "Hard P/R", "Soft Wrap", "Hyphen Recovery",
                   "CER", "CPU 均值 ms/区域"], rows)


def _confusion_table(arm):
    labels = ["CONCAT", "SPACE", "SOFT_WRAP", "HARD_BREAK", "PARAGRAPH_BREAK",
              "HYPHEN_CONTINUATION", "LITERAL_HYPHEN"]
    confusion = arm.get("confusion") or {}
    rows = []
    for true in labels:
        row = confusion.get(true) or {}
        rows.append([true] + [row.get(pred, 0) for pred in labels])
    return _table(["真值 \\ 预测"] + labels, rows)


def _b_slice_pairs(dev, holdout):
    by_key = {(x["language"], x["line_count"]): x for x in dev}
    h_by_key = {(x["language"], x["line_count"]): x for x in holdout}
    rows = []
    for key in sorted(set(by_key) | set(h_by_key)):
        a, b = by_key.get(key, {}), h_by_key.get(key, {})
        rows.append([
            f"{key[0]}:{key[1]}", a.get("n"), _fmt(a.get("strict_em")),
            _fmt(a.get("boundary_accuracy")), _fmt(a.get("region_cer"), 5),
            b.get("n"), _fmt(b.get("strict_em")), _fmt(b.get("boundary_accuracy")),
            _fmt(b.get("region_cer"), 5),
        ])
    return _table(["语言:行数", "dev n", "dev Strict EM", "dev boundary", "dev CER",
                   "holdout n", "holdout Strict EM", "holdout boundary", "holdout CER"], rows)


def document_header(aggregate):
    return ("# R010 · Real-World-Aligned Document Simulator and Heuristic Learning for "
            "Regional OCR\n\n状态 " + aggregate["status"] + "\n\n")


def render_headline(aggregate):
    sim = aggregate["simulator"]
    all_t, final_t = sim["totals"], sim["totals_final_only"]
    base = sim["baseline_retained_failure"]
    arms_d = aggregate["assembly"]["dev"]["arms"]
    arms_h = aggregate["assembly"]["holdout"]["arms"]
    bd, bh = arms_d["B4-v3"], arms_h["B4-v3"]
    oracle_d = aggregate["assembly"]["dev"]["oracle1"]
    oracle_h = aggregate["assembly"]["holdout"]["oracle1"]
    cdev = aggregate["generation"]["dev"]
    chold = aggregate["generation"]["holdout"]["versions"]
    p_fit, p_audit = aggregate["policy"]["real_fit"]["P2"], aggregate["policy"]["real_audit"]["P2"]
    mf, ma = p_fit["metrics"], p_audit["metrics"]
    cf, ca = p_fit["counts"], p_audit["counts"]
    cf75, ca75 = mf["cost"]["75"], ma["cost"]["75"]
    ledger = aggregate["revisions"]
    r9 = aggregate["r009_history"]
    lit_total = sum((arms_d["B4-v3"].get("confusion") or {}).get("LITERAL_HYPHEN", {}).values())
    lit_ok = (arms_d["B4-v3"].get("confusion") or {}).get(
        "LITERAL_HYPHEN", {}).get("LITERAL_HYPHEN", 0)
    amb = len((aggregate["assembly"].get("ambiguity") or {}).get("pairs") or [])
    g0, g2 = cdev["G0"], cdev["G2"]
    hg0, hg2 = chold["G0"], chold["G2"]
    glyph = final_t["glyph"]
    lines = [
        "**决策与首屏。** 本稿为 R010 最终累计七节首帖（A–D 全部阶段与一次独立统一审计之后）；"
        f"工程状态 `{aggregate['status']}`，科学决定 `{aggregate['decision']}`，flags "
        f"`{', '.join(aggregate['flags'])}`；replacement status "
        f"`{aggregate['replacement_status']}`。任务 base `{aggregate['base_sha']}`，"
        f"measured（冻结代码）`{aggregate['measured_sha']}`；本报告提交的 head 由发布同步器回读时追加，不在正文自报。"
        "最重要的发现是：**合成字体/字形与可逆序列化契约通过，但真实边界推断、真实分布对齐、"
        "以及相对原 T/PaddleOCR-VL 的正收益均未通过；不能宣称有效替换。**",
        "",
        f"- **R009 主要失败是否解决：** 合成缺字（R009 {r9['glyph']['positive_tofu_cases']}/"
        f"{r9['glyph']['positive_cases']} 正例、{r9['glyph']['positive_tofu_lines']}/"
        f"{r9['glyph']['positive_lines']} 行）和真值换行契约（R009 理想行 0/240 Strict EM）在 R010 "
        f"由验证字体和 Oracle 1 修复：最终保留正例 {_int(final_t['valid_positives'])}/"
        f"{_int(final_t['positives'])} 有效、Oracle 1 {oracle_d['correct']}/{oracle_d['n']} + "
        f"{oracle_h['correct']}/{oracle_h['n']} Strict EM；但 R009 的真实 OCR 删除/中文损坏与成本问题没有因本轮零新模型研究而解决。",
        f"- **实际生成量与分母：** 最终保留合成证据 {_int(all_t['attempts'])} 次尝试（含基线失败变体 "
        f"{_int(base['attempts'])} 次；只数最终合格版本为 {_int(final_t['attempts'])} 次），"
        f"正例 {_int(all_t['positives'])}、有效正例 {_int(all_t['valid_positives'])}、负例 "
        f"{_int(all_t['negatives'])}、入 C5 {_int(all_t['entered_c5'])}；最终版本正例有效 "
        f"{_int(final_t['valid_positives'])}/{_int(final_t['positives'])}（100%），"
        f"基线变体仍保留 {_int(base['quality_failed'])} 个质量失败。",
        f"- **字体/渲染：** 最终保留正例的有效字形墨迹 {_int(glyph['glyph_ink_count'])}/"
        f"{_int(glyph['expected_glyph_boxes'])}（{_pct(glyph['glyph_ink_coverage'])}），"
        f"字体 cmap 缺失 {glyph['cmap_missing_occurrences']}、notdef {glyph['notdef_occurrences']}、"
        f"意外截断 {glyph['unexpected_truncation_samples']}；保留的基线字体失败 {_int(base['quality_failed'])} 个未删除。",
        f"- **Oracle 1 / Oracle 2：** Oracle 1 是序列化契约，开发+保留 {oracle_d['correct'] + oracle_h['correct']}/"
        f"{oracle_d['n'] + oracle_h['n']}（100%），不是 OCR；Oracle 2（B4-v3 启发式）开发 Strict EM "
        f"{_fmt(bd.get('all_effective_correct_rate'))}、保留 {_fmt(bh.get('all_effective_correct_rate'))}，"
        f"边界准确率 {_fmt(bd.get('boundary_accuracy'))}/{_fmt(bh.get('boundary_accuracy'))}，"
        f"接受率 {_fmt(bd.get('acceptance_rate'), 3)}/{_fmt(bh.get('acceptance_rate'), 3)}，"
        f"且 {amb} 组视觉相同但逻辑合法的歧义未区分、LITERAL_HYPHEN 开发 {lit_ok}/{lit_total} 被误分为续行。",
        f"- **G0→G*：** 预注册顺序选 G*=G2；开发 mean core TV {_fmt(g0['distribution']['mean_core_tv'])}→"
        f"{_fmt(g2['distribution']['mean_core_tv'])}，max joint TV "
        f"{_fmt(g0['distribution']['max_joint_tv'])}→{_fmt(g2['distribution']['max_joint_tv'])}，"
        f"但未达 mean≤0.10 / 单特征≤0.20 / 联合≤0.25（支持缺失 {g2['distribution']['support_missing_bins']}）；"
        f"Real-Audit 上 G0→G2 mean TV {_fmt(hg0['distribution']['mean_core_tv'])}→"
        f"{_fmt(hg2['distribution']['mean_core_tv'])}，max joint TV "
        f"{_fmt(hg0['distribution']['max_joint_tv'])}→{_fmt(hg2['distribution']['max_joint_tv'])}。",
        f"- **Agent 修改记录：** 实际反馈修订 {len([r for r in ledger['revisions'] if not str(r.get('feedback_source','')).startswith('initial')])} 次"
        f"（G {ledger['feedback_revision_counts'].get('G', 0)}、B {ledger['feedback_revision_counts'].get('B', 0)}、"
        f"P {ledger['feedback_revision_counts'].get('P', 0)}；上限 2/2/2），另有 "
        f"{ledger['engineering_repair_count']} 次工程修复单列；G1/G2 降低了分布 TV，B4-v3 将 EM 从 B4-v2 的 "
        f"{arms_d['B4-v2']['all_effective_correct_rate']:.4f} 提升到 {bd['all_effective_correct_rate']:.4f}，"
        f"P2 将无效时间避免从 P1 的 {_pct(aggregate['policy']['real_fit']['P1']['metrics']['invalid_cost_avoidance_rate'])} 提升到 {_pct(mf['invalid_cost_avoidance_rate'])}。",
        f"- **新门控提前避免的无效小模型计算：** Real-Fit P2 拒绝 {cf['rejected']}/{cf['N']}（{_pct(mf['early_reject_rate'])}），"
        f"原最终拒绝的已计 RM 时间避免 {_int(mf['invalid_cost_avoided_ms'])}/{_int(mf['invalid_cost_total_ms'])} ms"
        f"（{_pct(mf['invalid_cost_avoidance_rate'])}）；Real-Audit P2 拒绝 {ca['rejected']}/{ca['N']}"
        f"（{_pct(ma['early_reject_rate'])}），时间避免 {_int(ma['invalid_cost_avoided_ms'])}/"
        f"{_int(ma['invalid_cost_total_ms'])} ms（{_pct(ma['invalid_cost_avoidance_rate'])}）。",
        f"- **正确接管保留与费用：** Real-Fit P2 保留原正确接管 {mf['retained_U']}/{mf['original_U']}、"
        f"retained fixed {mf['retained_fixed']}/{mf['original_fixed']}、新门控造成 U 丢失 "
        f"{cf['original_U'] - cf['retained_U']}；Real-Audit P2 {ma['retained_U']}/{ma['original_U']}、"
        f"retained fixed {ma['retained_fixed']}/{ma['original_fixed']}、U 丢失 "
        f"{ca['original_U'] - ca['retained_U']}。新增 CPU G：Real-Fit {_fmt(p_fit['worker'].get('median_full_pass_ms'), 2)} ms，"
        f"Real-Audit {_fmt(p_audit['worker'].get('median_full_pass_ms'), 2)} ms；75% Incremental："
        f"Real-Fit {_int(round(cf75['incremental_ms']))} ms、Real-Audit {_int(round(ca75['incremental_ms']))} ms。",
        f"- **Partial Margin / PaddleOCR-VL：** 75% 情景 New Partial Margin 为 Real-Fit "
        f"{_int(round(cf75['new_partial_margin_ms']))} ms、Real-Audit {_int(round(ca75['new_partial_margin_ms']))} ms；"
        "它们相对原 RM 的增量不等于相对 T/PaddleOCR-VL 的正收益；完整 Net Saving=null，且无新模型调用、"
        f"训练、GPU/NPU、外部云或官方评分（全部 0）。",
        f"- **下一轮与未测：** 模型重验条件（两项冻结 gate 均过且证据完整）={'是' if aggregate['worth_model_retest'] else '否'}；"
        f"唯一优先方向见 §7。官方整页成绩、真实小模型端到端加速和完整 Net Saving 为 UNKNOWN/null。",
    ]
    return "\n".join(lines)


def render_section1(aggregate):
    freeze = aggregate["freeze"]
    split = aggregate["data_versions"]["split"]
    env = aggregate["environment"]
    audit = aggregate["audit"]
    totals = aggregate["simulator"]["totals"]
    constraints = aggregate["data_versions"]
    commits = aggregate["stage_commits"]
    rows = [
        ["父版本 / 任务 base / 代码 measured / 报告 head",
         f"R009 最终父提交 {aggregate['r009_final_head']}；任务 base {aggregate['base_sha']}；"
         f"代码 measured（冻结提交）{aggregate['measured_sha']}；实验报告 head 由同步器回读时追加。"],
        ["任务状态 / 科学决定 / flags",
         f"{aggregate['status']} / {aggregate['decision']} / {', '.join(aggregate['flags'])}；"
         f"replacement_status={aggregate['replacement_status']}"],
        ["数据版本、split、冻结摘要",
         f"R008 C5 + R009 历史只读 + R010 Z+Adapt；N={_int(split['total']['N'])}、Q={_int(split['total']['Q'])}、"
         f"来源={split['total']['sources']}；Real-Fit {split['splits']['real_fit']['N']} 槽/"
         f"{split['splits']['real_fit']['sources']} 源、Real-Audit {split['splits']['real_audit']['N']} 槽/"
         f"{split['splits']['real_audit']['sources']} 源；seed={split['seed']}；"
         f"Real-Fit 来源占比 {_pct(split['total']['fit_source_share'])}；manifest SHA "
         f"{split['manifest_sha256']}；冻结版本 {freeze['version']}、seed/口径见 results.json。"],
        ["Real-Audit 限定语",
         f"{constraints['real_audit_scope']}；分桶和模型可见性约束见 §3.13、§4 与限制。"],
        ["环境",
         f"{env['platform']}；CPU {env['cpu']}；逻辑处理器 {env.get('logical_processors')}；Python {env['python']}；"
         f"依赖 {env['dependencies']}；电源方案 {env.get('power_plan_zh')}（GUID {env.get('power_plan_guid')}）；"
         f"单进程单线程 {env.get('threads')}；GPU/NPU 推理=0。"],
        ["预算与实际调用",
         f"新模型推理={aggregate['new_model_calls']}、训练={aggregate['new_training_runs']}、GPU={aggregate['new_gpu_inference']}、"
         f"NPU={aggregate['new_npu_inference']}、外部云模型={aggregate['new_external_model_calls']}、官方评分="
         f"{aggregate['new_official_scores']}；合成生成尝试 {_int(totals['attempts'])}；CPU 成本按 D 实测，不覆盖历史耗时。"],
        ["证据等级与保留组访问记录",
         f"合成/历史离线回放/反事实/真实 CPU 计时/官方分数：官方分数=0，全部 D 结果=offline counterfactual；"
         f"冻结回执 UTC={freeze['created_utc']}，审计开始 UTC={audit['started_utc']}、结束 UTC={audit['finished_utc']}；"
         f"最终审计 resume={audit['resume_of_already_revealed']}，一次性揭示（无重复）={audit.get('single_reveal', '见 §4')}。"],
    ]
    out = ["## 1. 版本与范围", _table(["项", "实测记录"], rows), ""]
    out.append("**阶段 commits（真实 Git SHA，不把最后报告提交当成所有阶段 measured SHA）。**")
    out.append("")
    out.append(_table(["角色", "说明", "完整 SHA"],
                      [[x.get("role"), x.get("description"), x.get("sha")] for x in commits]))
    out.append("")
    out.append(f"代码冻结与独立审计入口的实测指纹为 `{freeze.get('receipt_version_digest')}`（版本摘要），"
               f"冻结回执 SHA-256 为 `{freeze['receipt_sha256']}`；"
               f"输入哈希共 {len(freeze.get('input_hashes') or {})} 项，完整值在 results.json.freeze.input_hashes。"
               "所有阶段先提交实现、记录真实 measured SHA，再运行并封存；报告提交只改 reports/r010。")
    return "\n".join(out)


def _fmt_change(before, after):
    if before is None or after is None:
        return "null"
    return f"{_fmt(before)}→{_fmt(after)}"


def render_section2(aggregate):
    r9 = aggregate["r009_history"]
    g9 = r9["glyph"]
    d9 = r9["p1_deletions"]
    c9 = r9["p2_chinese"]
    p49 = r9["p4"]
    r9rep = aggregate["assembly"]["r009_replication"]
    sim = aggregate["simulator"]
    base = sim["baseline_retained_failure"]
    final_t = sim["totals_final_only"]
    base_g = base["glyph"]
    oracle = aggregate["assembly"]["dev"]["oracle1"]
    oracle_h = aggregate["assembly"]["holdout"]["oracle1"]
    split = aggregate["data_versions"]["split"]
    p_fit = aggregate["policy"]["real_fit"]["P2"]
    rows = [
        ["R009 合成缺字",
         f"R009 字体/字形审计：{g9['positive_tofu_cases']}/{g9['positive_cases']} 正例、"
         f"{g9['positive_tofu_lines']}/{g9['positive_lines']} 行含缺字；R010 基线字体失败 {base['quality_failed']}。",
         "R010-A 字体族验证、cmap/notdef/方框/空白/截断/画布检查；正例 ink/字形可见性与序列化绑定。"
         f"最终保留正例 {final_t['glyph']['glyph_ink_count']}/{final_t['glyph']['expected_glyph_boxes']} 有效字形墨迹，"
         f"字体覆盖 {final_t['glyph']['font_coverage_samples']}/{final_t['positives']}；基线失败保留。",
         f"最终正例有效/总正例={sim['totals_final_only']['valid_positives']}/"
         f"{sim['totals_final_only']['positives']}；cmap_missing={final_t['glyph']['cmap_missing_occurrences']}。",
         "部分解决（合成契约）；真实 OCR 缺字未重测", "R009 缺字是真实模型侧历史事实，R010 不新跑模型。"],
        ["R009 真值换行",
         f"R009 理想逐行输入 Strict EM={r9rep['strict_em']}/{r9rep['ideal_line_inputs']}；"
         f"封存 S2 接受正例 {r9rep['s2_accepted_positives']}、接受负例 {r9rep['s2_accepted_negative']}。",
         "R010-B 定义 7 类边界与可逆序列化；Oracle 1 只给序列化正确性；B0–B4 在相同新开发正例比较，保留 B4 v2 负结果。",
         f"Oracle 1 dev {oracle['correct']}/{oracle['n']}、holdout {oracle_h['correct']}/{oracle_h['n']}；"
         f"B4-v3 dev EM={aggregate['assembly']['dev']['arms']['B4-v3']['all_effective_correct_rate']:.4f}。",
         "是（序列化 Oracle）；否（自主行界策略）", "B4 的接受内 EM 不能替代全体 EM；本轮保留 BOUNDARY_POLICY_HOLD。"],
        ["R009 开发/保留混杂",
         "R009 历史报告承认保留组提前曝光、V* 独立冻结证据缺失、证据限制未修复。",
         "R010 先冻结真实来源划分再拟合；只用 Real-Fit 选择 G*/B*/P*；Real-Audit 一次性由独立审计脚本打开。",
         f"总 {split['total']['N']} 槽/{split['total']['Q']} Q/{split['total']['sources']} 源；"
         f"Real-Fit 来源 {split['splits']['real_fit']['sources']}、Real-Audit {split['splits']['real_audit']['sources']}；"
         f"源占比 {_pct(split['total']['fit_source_share'])}；重复槽位按连通分量不跨组。",
         "是（新划分/新审计）", "Real-Audit 不是全新外测；原 split lock 的旧 source_code_sha 来自未提交草稿，"
         f"提交代码复现 {split['total']['N']} 个槽位归属完全一致，详见 split_reproduction.json。"],
        ["R009 历史硬编码报告",
         "旧 renderer/正文存在多处手工数值、日期和状态，产生了 100%/6.805% 冲突。",
         "R010 单个 build_aggregate 同时生成 results.json 与 REVIEW.md；产物、七节标题、状态/计划、SHA 和关键数值均做自动检查。",
         aggregate["tests"].get("r010", {}).get("tests_run") and f"测试回执通过={aggregate['tests'].get('all_passed')}；"
         f"报告检查见 results.json.publication_checks。",
         "是（本轮报告）", "旧 R009 报告与历史证据未改。"],
        ["R009 历史调用账本",
         "R009 封存新模型调用 0/官方评分 0，但保留组、V* 独立冻结证据与 B1 调试调用有未解决限制。",
         "R010 新增模型推理/训练/GPU/NPU/外部云/官方评分全为 0；preflight 禁止模型模块，审计重算新调用计数；离线回放不加载模型。",
         f"new_model_calls={aggregate['new_model_calls']}、official={aggregate['new_official_scores']}；"
         f"所有阶段测试通过={aggregate['tests'].get('all_passed')}。",
         "是（R010 预算）；R009 历史限制保留", "不做模型冒烟、不借用 R009 未用预算。"],
        ["R009 删除错误",
         f"R009 P1 字符对齐删除={d9['deletions']}、替换={d9['substitutions']}、插入={d9['insertions']}；"
         f"归因边界：{r9['p1_attribution'].get('unknown')}",
         "R010 没有新 OCR；新增合成字形/画布验证与 B4 组装，但不把真实 OCR 删除归因重写成已解决。",
         f"P1 事实/可能/证实/未知分层已从 R009 封存结果读取；R010 新 OCR 调用=0。",
         "未解决（超出 R010 无模型能力）", "只能提供可验证 Simulator 与前置过滤，不声称修复 PaddleOCR-VL 删除。"],
        ["中文损坏",
         f"R009 P2：中文净损失 {c9.get('net_loss_by_language', {}).get('chinese')}、占净损失 "
         f"{_pct(c9.get('chinese_share_of_net_loss'))}；中文毛丢失 {c9.get('gross_lost_by_language', {}).get('chinese')}、"
         f"修复 {c9.get('fixed_by_language', {}).get('chinese')}。",
         "R010 无真实 OCR 新推理；C/D 只做图像分布、边界序列化与离线前置过滤。B4 的英文连字符/中文连接失败作为负结果保留。",
         f"B 开发 HYPHEN_RECOVERY={aggregate['assembly']['dev']['arms']['B4-v3']['hyphen_recovery_accuracy']:.3f}；"
         f"中文直接 CONCAT 行在 B4-v3 仍有误分；没有中文真实 OCR 新结果。",
         "未解决（本轮无新 OCR）", "不得把合成分布或空白控制视为真实中文损坏修复。"],
        ["CPU 经济性",
         f"R009 P4 {p49.get('scenario_count')} 个情景全部为反事实；拒绝项历史成本占比 "
         f"{_pct(p49.get('rejected_cost_share'))}，零过滤要求加速 {_fmt(p49.get('required_speedup'), 3)}×。",
         "R010-D 真实计时 P1/P2 隔离 worker（单进程单线程、预热/5 repeats、中位墙钟、per-region P95/P99、RSS、失败数）；成本公式按 50/75/100% 并报告相对 T。",
         f"Real-Fit P2 G={_fmt(p_fit['worker'].get('median_full_pass_ms'), 2)} ms；"
         f"75% Incremental={_fmt(p_fit['metrics']['cost']['75']['incremental_ms'], 2)} ms；"
         f"New Partial Margin={_fmt(p_fit['metrics']['cost']['75']['new_partial_margin_ms'], 2)} ms。",
         "部分（真实 CPU 已测；相对 T 未正收益）", "完整 Net Saving=null；G 与历史 W_i 不冒充实际加速。"],
        ["历史曝光与泄漏风险",
         "R009 历史保留组提前曝光、V* 独立冻结证据缺失与调用账本限制未修复，作为历史失败保留。",
         "R010 使用仓库外只读冻结回执、白名单 worker、GT/教师/历史时间/顺序负控；Real-Audit 只在冻结后一次性打开；split 以来源/重复像素/页面连通分量划分。",
         f"Real-Audit 范围={split['splits']['real_audit']['N']} 槽/{split['splits']['real_audit']['sources']} 源；"
         f"新模型调用={aggregate['new_model_calls']}；冻结时间早于审计；Real-Audit 来源占比 "
         f"{_pct(1 - split['total']['fit_source_share'])}。",
         "受限接受（新分层可审计；旧限制保留）", "Real-Audit 是先前已暴露数据上新锁的内部审计，不是完全未见外测。"],
    ]
    out = [
        "## 2. 上轮意见处理",
        _table(["问题", "R009 根因/事实", "R010 改动与测试", "证据", "是否解决", "剩余限制"], rows),
        "",
        "### 2.1 统一 Policy Revision Ledger",
        "",
    ]
    counts = aggregate["revisions"]["feedback_revision_counts"]
    out.append(
        f"反馈修订计数：G={counts.get('G', 0)}、B={counts.get('B', 0)}、P={counts.get('P', 0)}，"
        f"合计 {counts.get('total', sum(counts.values()))}；上限 G/B/P=2/2/2；"
        f"工程修复单列 {aggregate['revisions']['engineering_repair_count']} 次（不计入策略反馈修订）。"
        "G1/G2 与 B4-v2/v3 分别属于真实开发分布反馈和合成开发反馈；P1→P2 为 Real-Fit 真实开发回放反馈。"
        "完整 40 位 SHA 与字段在 results.json.revisions。"
    )
    out.append("")
    for row in aggregate["revisions"]["revisions"]:
        out.append(
            f"- **{row['revision_id']}**（stage={row['stage']}, {row['policy_name']}, parent={row['parent_version']}）"
            f" 反馈来源={row['feedback_source']} @ {row['feedback_time_utc']}；"
            f" 看到失败={row['failure_type']}；假设={row['hypothesis']}；"
            f" 反例={row.get('minimal_counterexample') or '初始版本无更早反馈'}；"
            f" 代码={_short(row['code_before_sha'], 12)}→{_short(row['code_after_sha'], 12)}；"
            f" 输入manifest={_short(row['input_manifest_sha'], 12)}；"
            f" 输出before={_short(row['output_before_sha'], 12)}、after={_short(row['output_after_sha'], 12)}；"
            f" correct {row['correct_before']}→{row['correct_after']}、fixed={row['fixed']}、new_damage={row['new_damage']}；"
            f" cost {_fmt(row['cost_before'])}→{_fmt(row['cost_after'])}；adopted={row['adopted']}；{row['reason']}"
        )
    out.append("")
    out.append("**工程修复（不是策略反馈修订；保留原失败，不占用 2/2/2 上限）。**")
    out.append("")
    for row in aggregate["revisions"]["engineering_repairs"]:
        out.append(f"- `{row['code_after_sha']}` [{row['stage']}] {row['policy_name']}："
                   f"{row['failure_type']}；处理={row['hypothesis']}。")
    infra = aggregate["revisions"].get("governance_infrastructure") or []
    if infra:
        out.append("")
        out.append("**治理/证据基础设施提交（非策略修订）：** "
                   + "、".join(f"`{x['code_after_sha']}` {x['policy_name']}" for x in infra) + "。")
    return "\n".join(out)


def render_section3(aggregate):
    sim = aggregate["simulator"]
    datasets = sim["datasets"]
    all_t, final_t = sim["totals"], sim["totals_final_only"]
    base = sim["baseline_retained_failure"]
    assembly = aggregate["assembly"]
    arms_d, arms_h = assembly["dev"]["arms"], assembly["holdout"]["arms"]
    bd, bh = arms_d["B4-v3"], arms_h["B4-v3"]
    cdev = aggregate["generation"]["dev"]
    genhold = aggregate["generation"]["holdout"]
    chold = genhold["versions"]
    test_bundle = aggregate["tests"]
    incidents_by_id = {x["id"]: x for x in aggregate["engineering_incidents"]["incidents"]}
    out = ["## 3. 配对结果"]

    # 3.1
    out += ["### 3.1 数据生成与分母", ""]
    rows = dataset_table_rows(datasets)
    out.append(_table(["数据集", "尝试", "生成", "正例", "有效正例", "负例", "质量失败",
                       "生成失败", "入 C5", "非 C5"], rows))
    out.append("")
    out.append(
        f"最终保留合成证据共 {_int(all_t['attempts'])} 次生成尝试/{_int(all_t['generated'])} 张图像，"
        f"其中最终合格版本 {_int(final_t['attempts'])} 次、基线失败变体 {_int(base['attempts'])} 次；"
        f"最终合格版本正例有效 {_int(final_t['valid_positives'])}/{_int(final_t['positives'])}，"
        f"质量失败 {_int(final_t['quality_failed'])}、生成失败 {_int(final_t['generation_failed'])}；"
        f"全部证据（含基线）正例有效 {_int(all_t['valid_positives'])}/{_int(all_t['positives'])}，"
        f"负例 {_int(all_t['negatives'])}（均按构造隔离，不计作 OCR 正例）。"
    )
    devs = _find_dataset(aggregate, "challenge/dev/validated")
    holds = _find_dataset(aggregate, "challenge/holdout/validated")
    out.append(
        f"Balanced Challenge dev 为 {devs['positives']} 正例（3 语言×3 行数×"
        f"{sorted(set(devs['positive_group_counts'].values()))}）+{devs['negatives']} 负例（6 类×"
        f"{sorted(set(devs['negative_type_counts'].values()))}）；保留组为 {holds['positives']} 正例"
        f"（每格 {sorted(set(holds['positive_group_counts'].values()))}）+{holds['negatives']} 负例"
        f"（每类 {sorted(set(holds['negative_type_counts'].values()))}）；9 个语言×行数格与 6 个负类完整保留。"
    )
    natural_screen = "；".join(
        f"{e['label'].split('·')[-1].strip()} {e['screen']}"
        for e in datasets if e["kind"] == "natural")
    out.append(f"Natural screen 分桶（含 C5/其他/失败外桶）：{natural_screen}。"
               "失败与拒绝均按原样保留，不将质量失败样本从分母删除。")
    out.append("")

    # 3.2
    out += ["### 3.2 字体覆盖与可见墨迹", ""]
    rows = []
    for e in datasets:
        g = e["glyph"]
        rows.append([e["label"], f"{e['valid_positives']}/{e['positives']}",
                     f"{g['glyph_ink_count']}/{g['expected_glyph_boxes']}",
                     _pct(g["glyph_ink_coverage"]), f"{g['font_coverage_samples']}/{g['positives']}",
                     f"{g['intended_visible_samples']}/{g['positives']}",
                     f"{g['line_boxes_samples']}/{g['positives']}",
                     g["unexpected_truncation_samples"], g["cmap_missing_occurrences"],
                     g["notdef_occurrences"]])
    out.append(_table(["数据集", "正例有效", "字形墨迹/预期字形", "字形覆盖率", "字体 cmap 覆盖",
                       "可见样本", "画布内行框", "意外截断", "cmap 缺失字符次数", "notdef 次数"], rows))
    dev_fonts = sorted({k for e in datasets if e["role"] == "final_dev"
                        for k in e["font_families"]})
    hold_fonts = sorted({k for e in datasets if e["role"] == "final_holdout"
                         for k in e["font_families"]})
    out.append("")
    out.append(
        f"开发正例字族={dev_fonts}，保留正例字族={hold_fonts}；字体只在 Windows 本机用于渲染，字体文件未上传。"
        "验证不是只数墨迹：先用 fontTools cmap/notdef/空字形检查，再用渲染后墨迹可见性、行/字形框在画布内、"
        "意外截断和 GT 严格序列化判定；最终正例的字体、字形、画布和序列化契约全部通过。"
        f"最终保留正例有效 {final_t['valid_positives']}/{final_t['positives']}。"
    )
    out.append("")
    out.append("**保留的工程失败样本（非策略反馈修订，未从分母静默删除）：**")
    out.append("")
    for inc in aggregate["engineering_incidents"]["incidents"]:
        if inc.get("quality_failed"):
            out.append(f"- {inc['id']} [{inc['stage']}/{inc['version']}] attempts={inc.get('attempts')}，"
                       f"valid={inc.get('valid_positives')}，质量失败={inc.get('quality_failed')}"
                       + (f"，入 C5={inc.get('entered_c5')}" if inc.get("entered_c5") is not None else "")
                       + f"；{inc.get('finding')} 处理：{inc.get('resolution')}")
    out.append("")

    # 3.3
    out += ["### 3.3 逻辑文本与视觉行", ""]
    semantics = [
        ["CONCAT", "直接连接，不插入任何字符"],
        ["SPACE", "连接一个 ASCII 空格"],
        ["SOFT_WRAP", "只表示视觉换行，不增加字符"],
        ["HARD_BREAK", "插入一个 `\\n`"],
        ["PARAGRAPH_BREAK", "插入段落换行（两个 `\\n`）"],
        ["HYPHEN_CONTINUATION", "去掉左行末尾连接符后连接"],
        ["LITERAL_HYPHEN", "保留左行真实连接符"],
    ]
    out.append(_table(["边界类型", "序列化语义"], semantics))
    out.append("")
    out.append(
        "GT 的 `logical_text` 保留大小写、标点、空白和换行；评价先按 `quality.py` 做 CRLF→LF、Unicode NFC，"
        "再按严格 Unicode 字符计算 Levenshtein/Strict EM，不使用空白归一化替代主指标。"
        f"Oracle 1 在开发与保留有效正例上分别严格恢复 {assembly['dev']['oracle1']['correct']}/"
        f"{assembly['dev']['oracle1']['n']} 与 {assembly['holdout']['oracle1']['correct']}/"
        f"{assembly['holdout']['oracle1']['n']}。"
    )
    amb = (assembly.get("ambiguity") or {}).get("pairs") or []
    out.append(
        f"视觉相同但逻辑合法的歧义共 {len(amb)} 组；例如："
        + "；".join(f"视觉行 {p['visible_lines']} 既可为 `{p['literal_logical']}` 又可为 "
                   f"`{p['continuation_logical']}`" for p in amb)
        + "。B4 对正例全部 ACCEPT，不能据此区分语义；正确行为需要额外词法/注释或拒绝。"
    )
    out.append("")

    # 3.4
    out += ["### 3.4 Balanced Challenge Set", ""]
    out.append(
        "开发/保留均按 3 语言×3 行数和 6 个视觉负类报告；B0–B4/B* 使用同一有效正例分母。"
        "下表同时给出全体 EM、接受内 EM、接受率、边界与 CER；拒绝/失败不计为正确。"
    )
    out.append("")
    out.append("**开发集 (n=360 valid positives)**")
    out.append("")
    out.append(_arm_table(arms_d))
    out.append("")
    out.append("**保留组 (n=180 valid positives)**")
    out.append("")
    out.append(_arm_table(arms_h))
    out.append("")
    dev_cmp, hold_cmp = assembly["dev"]["comparisons"], assembly["holdout"]["comparisons"]
    out.append(
        "修复/新增损坏（同一分母）："
        f"dev v1→v2 {dev_cmp.get('v1->v2', {})}；v2→v3 {dev_cmp.get('v2->v3', {})}；"
        f"dev v1→v3 {assembly['dev']['v1_v3']}；holdout v1→v2 {hold_cmp.get('v1->v2', {})}；"
        f"holdout v2→v3 {hold_cmp.get('v2->v3', {})}；holdout v1→v3 {assembly['holdout']['v1_v3']}。"
        f"B* = B4-v3：dev 接受率 {bd.get('acceptance_rate')}、接受内 EM {bd.get('accepted_em')}、"
        f"全体有效正确率 {bd.get('all_effective_correct_rate')}；holdout 分别为 {bh.get('acceptance_rate')}/"
        f"{bh.get('accepted_em')}/{bh.get('all_effective_correct_rate')}。接受内与全体值相同，未用拒绝抬高接受内指标。"
    )
    out.append("")
    out.append(
        f"**B4-v3 开发混淆矩阵（行=真值，列=预测；n={bd.get('n')}）**"
    )
    out.append("")
    out.append(_confusion_table(bd))
    out.append("")
    out.append(
        f"**B4-v3 保留混淆矩阵（行=真值，列=预测；n={bh.get('n')}）**"
    )
    out.append("")
    out.append(_confusion_table(bh))
    out.append("")
    out.append("**B4-v3 分桶：语言×行数（开发 + 保留）**")
    out.append("")
    out.append(_b_slice_pairs(assembly["dev"]["slices_bstar"], assembly["holdout"]["slices_bstar"]))
    out.append("")
    out.append(
        f"B4-v3 dev Hard P/R={_fmt(bd.get('hard_break_precision'), 3)}/{_fmt(bd.get('hard_break_recall'), 3)}，"
        f"Soft Wrap Accuracy={_fmt(bd.get('soft_wrap_accuracy'), 3)}，Hyphen Recovery Accuracy={_fmt(bd.get('hyphen_recovery_accuracy'), 3)}，"
        f"CPU 均值={_fmt((bd.get('cpu_ms_per_region') or {}).get('mean'), 4)} ms/区域；"
        f"holdout Hard P/R={_fmt(bh.get('hard_break_precision'), 3)}/{_fmt(bh.get('hard_break_recall'), 3)}，"
        f"Soft Wrap={_fmt(bh.get('soft_wrap_accuracy'), 3)}，Hyphen={_fmt(bh.get('hyphen_recovery_accuracy'), 3)}。"
        "开发/保留的每格 n 与 CER 见上表；负类覆盖在 §3.1。"
    )
    out.append("")

    # 3.5
    out += ["### 3.5 Natural Distribution Set", ""]
    rows = []
    for version in ("G0", "G1", "G2"):
        row = cdev[version]
        s = row["summary"]
        d = row["distribution"]
        rows.append([version, s.get("attempts"), s.get("valid_positives"), s.get("quality_failed"),
                     s.get("generation_failed"), s.get("entered_c5"),
                     s.get("rejected_or_other", s.get("attempts", 0) - s.get("entered_c5", 0)),
                     _fmt(d["mean_core_tv"]), _fmt(d["max_core_tv"]),
                     _fmt(d["max_joint_tv"]), d["support_missing_bins"],
                     row["hard_quality_all_pass"], _fmt(row.get("generation_cost_ms"), 2)])
    out.append(_table(["版本", "尝试", "有效正例", "质量失败", "生成失败", "入 C5", "非 C5",
                       "mean core TV", "max core TV", "max joint TV", "支持缺失箱", "硬质量全过", "生成 ms"], rows))
    out.append("")
    rows = []
    for version in ("G2",):
        row = chold[version]
        s = row["summary"]
        d = row["distribution"]
        rows.append([version, s.get("attempts"), s.get("valid_positives"), s.get("quality_failed"),
                     s.get("generation_failed"), s.get("entered_c5"),
                     s.get("rejected_or_other", s.get("attempts", 0) - s.get("entered_c5", 0)),
                     _fmt(d["mean_core_tv"]), _fmt(d["max_core_tv"]),
                     _fmt(d["max_joint_tv"]), d["support_missing_bins"],
                     row["hard_quality_all_pass"], _fmt(row.get("generation_cost_ms"), 2)])
    out.append("**独立保留组 Natural holdout（G0/G*，各 600 次；Real-Audit 尚未在开发中使用）：**")
    out.append("")
    out.append(_table(["版本", "尝试", "有效正例", "质量失败", "生成失败", "入 C5", "非 C5",
                       "mean core TV vs Real-Audit", "max core TV", "max joint TV", "支持缺失箱",
                       "硬质量全过", "生成 ms"], rows))
    out.append("")
    out.append(
        f"G* 按预注册顺序（硬质量→平均 TV→最大联合 TV→支持缺失→成本→更早）从 G0/G1/G2 中选择，"
        f"实数选择结果为 `{aggregate['generation']['selection']['G']['selected']}`；"
        "选择规则和全部候选见 results.json.generation.selection。中间工程修复的失败记录保留，"
        "不把它们伪装成额外反馈修订。"
    )
    out.append("")

    # 3.6
    out += ["### 3.6 Oracle 1", ""]
    od, oh = assembly["dev"]["oracle1"], assembly["holdout"]["oracle1"]
    out.append(_table(["split", "n", "Strict EM 正确", "Strict EM", "CER", "关键序列损坏"],
                      [["dev", od["n"], od["correct"], _fmt(od["strict_em"]), "0（严格全等推出）", "0（严格全等推出）"],
                       ["holdout", oh["n"], oh["correct"], _fmt(oh["strict_em"]), "0（严格全等推出）", "0（严格全等推出）"]]))
    out.append("")
    out.append(
        "Oracle 1 只接收正确的逐行文本、真实边界类型和连接符语义；它验证 Simulator 的 GT 与序列化字典可逆，"
        "不读取图像、不构成任何 OCR 自主性能。开发与保留的严格 EM 均为 100%。"
    )
    out.append("")

    # 3.7
    out += ["### 3.7 Oracle 2", ""]
    out.append(
        "Oracle 2 的接口是“正确物理行文本 + 可见行框/图像特征→逻辑文本或 ACCEPT/ABSTAIN/ERROR”；"
        "本轮实现的是 B4 可解释启发式（不是神经模型）。B0–B4 全部正例均 ACCEPT，因而不能靠拒绝抬高接受内准确率。"
        f"B4-v3 开发 Strict EM={_fmt(bd.get('all_effective_correct_rate'))}、边界准确率={_fmt(bd.get('boundary_accuracy'))}、"
        f"保留 Strict EM={_fmt(bh.get('all_effective_correct_rate'))}、边界准确率={_fmt(bh.get('boundary_accuracy'))}；"
        f"hyphen recovery={_fmt(bd.get('hyphen_recovery_accuracy'), 3)}，refusal/abstain=0。"
    )
    out.append(
        f"B4 的确切失败：视觉相同逻辑歧义 {len(amb)} 组全部未拒绝；LITERAL_HYPHEN 开发 "
        f"{(bd.get('confusion') or {}).get('LITERAL_HYPHEN', {}).get('HYPHEN_CONTINUATION', 0)}/"
        f"{sum(((bd.get('confusion') or {}).get('LITERAL_HYPHEN') or {}).values())} 被分为 HYPHEN_CONTINUATION；"
        f"CONCAT 行只有 {(bd.get('confusion') or {}).get('CONCAT', {}).get('CONCAT', 0)} 个正确，"
        f"PARAGRAPH_BREAK 行只有 {(bd.get('confusion') or {}).get('PARAGRAPH_BREAK', {}).get('PARAGRAPH_BREAK', 0)}/"
        f"{sum(((bd.get('confusion') or {}).get('PARAGRAPH_BREAK') or {}).values())} 正确。"
        "因此 Oracle 2 是有效负结果，不是可靠组装器。"
    )
    out.append("")

    # 3.8
    out += ["### 3.8 原始组装与新组装", ""]
    old = assembly["r009_replication"]
    b0 = arms_d["B0"]
    out.append(_table(["组合", "样本", "Strict EM", "其他读出"], [
        ["旧 Simulator + 旧组装（R009 sealed）",
         f"{old['ideal_line_inputs']} 个理想逐行输入", f"{old['strict_em']}/{old['ideal_line_inputs']}",
         f"封存 S2 接受正例 {old['s2_accepted_positives']}、接受负例 {old['s2_accepted_negative']}；"
         f"缺字（tofu）{old['glyph_audit']['positive_tofu_cases']}/{old['glyph_audit']['positive_cases']} 例、"
         f"{old['glyph_audit']['positive_tofu_lines']}/{old['glyph_audit']['positive_lines']} 行。"],
        ["新 Simulator + 旧组装（B0 原 join_lines）", f"{arms_d['B0']['n']} 个新开发正例",
         f"{round(b0['all_effective_correct_rate'] * b0['n'])}/{b0['n']}",
         f"率={_fmt(b0['all_effective_correct_rate'])}、CER={_fmt(b0['region_cer'], 5)}"],
        ["新 Simulator + Oracle 1", f"{od['n']} 个新开发正例", f"{od['correct']}/{od['n']}", "率=1.0000"],
        ["新 Simulator + 新启发式（B4-v3）", f"{bd['n']} 个新开发正例",
         f"{round(bd['all_effective_correct_rate'] * bd['n'])}/{bd['n']}",
         f"率={_fmt(bd['all_effective_correct_rate'])}、边界={_fmt(bd['boundary_accuracy'])}"],
    ]))
    out.append("")
    old_cases = old.get("minimal_counterexamples") or []
    out.append(
        "R009 五个最小反例复算："
        f"{len(old_cases)} 个，全部接受；最终严格正确 {sum(1 for x in old_cases if x.get('final_exact'))}/"
        f"{len(old_cases)}，失去换行 {sum(1 for x in old_cases if x.get('gt_has_newline') and not x.get('final_exact'))}，"
        f"严格错误 {sum(1 for x in old_cases if not x.get('final_exact'))}。"
        f"旧、新四组不是同一批样本：旧组是 R009 的 {old['ideal_line_inputs']} 个封存案例，"
        f"新组是 R010 的 {arms_d['B0']['n']} 个新开发正例；"
        "两者只共享协议/指标，不能逐样本配对；新模拟器+旧组装与新模拟器+Oracle 1/新启发式则共享同一 360 个新正例。"
    )
    out.append("")

    # 3.9
    out += ["### 3.9 真实 Real-Fit 分布", ""]
    g2dist = cdev["G2"]["distribution"]
    rows = []
    for key in CORE_KEYS:
        feature = g2dist["features"].get(key, {})
        kind = feature.get("kind")
        if kind == "continuous":
            p = feature.get("real_percentiles") or {}
            per = "/".join(_fmt(p.get(k)) for k in ("p5", "p25", "p50", "p75", "p95"))
            ks, wd, js = _fmt(feature.get("ks")), _fmt(feature.get("wasserstein_normalized")), _fmt(feature.get("js"))
            support = (f"缺R{feature.get('missing_real')}/S{feature.get('missing_synth')}；"
                       f"缺箱{feature.get('support_missing_bins_real_ge_5pct')}；外{feature.get('support_outside_synth')}")
        elif kind == "categorical":
            per = f"类别计数 {feature.get('real_counts')}"
            ks = wd = "不适用"
            js = _fmt(feature.get("js"))
            support = (f"缺R/S=0；缺箱{feature.get('support_missing_bins_real_ge_5pct')}")
        else:
            per = f"直方图（real components {feature.get('real_component_count')} / synth {feature.get('synth_component_count')}）"
            ks = wd = "不适用"
            js = _fmt(feature.get("js"))
            support = "面积分箱，无连续分位"
        rows.append([FEATURE_LABELS.get(key, key), per, _fmt(feature.get("tv")), ks, wd, js, support])
    out.append(
        f"Real-Fit N={aggregate['generation']['real_fit_n']}、Q={aggregate['generation']['real_fit_q_n']}；"
        "下表为冻结 Real-Fit 分布对 G2 的 12 个核心特征。连续特征列 P5/P25/P50/P75/P95，"
        "KS、IQR 归一化 Wasserstein（IQR=0 时使用预注册回退，测试 33）、TV、Jensen-Shannon（自然对数）。"
        "TV/JS 使用冻结的 Real-Fit 五分位箱，不在本轮重分箱。"
    )
    out.append("")
    out.append(_table(["特征", "Real-Fit P5/P25/P50/P75/P95", "G2 TV", "KS D", "IQR-WD",
                       "JS", "缺失/支持外/缺失箱"], rows))
    out.append("")
    out.append(
        "同一 `extract_features` 代码同时处理真实和合成；使用的灰度为全通道 uint16，"
        "旧 uint16 溢出 spec 已废弃并保留在仓库外 scratch，不作为最终证据。"
        f"G2 支持缺失箱合计 {g2dist['support_missing_bins']}，"
        f"合成样本超出冻结支持范围总计 {sum((f.get('support_outside_synth') or 0) for f in g2dist['features'].values())}。"
        "补充 7 项特征（边缘截断、倾斜、模糊、噪声、背景不均匀、行宽相对比例、归一化内容宽度）的分布和距离在 results.json 中；"
        "本轮 12 项核心之外不改变门槛。"
    )
    out.append("")

    # 3.10
    out += ["### 3.10 Real-to-Real 基线", ""]
    r2r = aggregate["generation"]["real_to_real"]
    rows = []
    for key in CORE_KEYS:
        rows.append([FEATURE_LABELS.get(key, key), _fmt((r2r.get("per_feature_median") or {}).get(key)),
                     _fmt((r2r.get("per_feature_p95") or {}).get(key))])
    out.append(
        f"Real-Fit 内按来源独立拆分 {r2r.get('runs')} 次（请求 {r2r.get('splits_requested')}、"
        f"seed={r2r.get('seed')}、来源 {r2r.get('sources')}），每次左右等规模、来源不相交；"
        f"mean core TV 中位/P95={_fmt((r2r.get('median') or {}).get('mean_core_tv'))}/"
        f"{_fmt((r2r.get('p95') or {}).get('mean_core_tv'))}；"
        f"max joint TV 中位/P95={_fmt((r2r.get('median') or {}).get('max_joint_tv'))}/"
        f"{_fmt((r2r.get('p95') or {}).get('max_joint_tv'))}。"
        "这是真实来源自然波动，不能全部归因于 Simulator；不足特征="
        f"{r2r.get('insufficient_features')}。max joint 为该基线的 4 个视觉联合对（语言×长度仅 Q 可比，按协议分开）。"
    )
    out.append("")
    out.append(_table(["核心特征", "Real-to-Real 中位 TV", "P95 TV"], rows))
    out.append("")

    # 3.11
    out += ["### 3.11 G0/G1/G2/G* 特征距离", ""]
    rows = []
    for version in ("G0", "G1", "G2"):
        row = cdev[version]
        d = row["distribution"]
        rows.append([version + (" / G*" if version == "G2" else ""), _fmt(d["mean_core_tv"]),
                     _fmt(d["max_core_tv"]), _fmt(d["max_joint_tv"]), d["support_missing_bins"],
                     _fmt(row.get("generation_cost_ms"), 2), row["hard_quality_all_pass"],
                     row["dist_check"]["passed"]])
    out.append(_table(["版本", "mean core TV", "max single TV", "max joint TV", "支持缺失箱",
                       "生成总 ms（1200 尝试）", "硬质量全过", "过门槛"], rows))
    out.append("")
    rows = []
    for key in CORE_KEYS:
        rows.append([FEATURE_LABELS.get(key, key)] + [_fmt((cdev[v]["distribution"]["core_tv"] or {}).get(key))
                                                      for v in ("G0", "G1", "G2")])
    out.append(_table(["核心特征 TV", "G0", "G1", "G2"], rows))
    out.append("")
    out.append(
        f"G2 相对 G0 的 mean core TV 变化 {_fmt(cdev['G2']['distribution']['mean_core_tv']) } − "
        f"{_fmt(cdev['G0']['distribution']['mean_core_tv'])} = "
        f"{_fmt(cdev['G2']['distribution']['mean_core_tv'] - cdev['G0']['distribution']['mean_core_tv'])}；"
        f"G1 相对 G0 = {_fmt(cdev['G1']['distribution']['mean_core_tv'] - cdev['G0']['distribution']['mean_core_tv'])}。"
        f"工程门槛：mean core TV≤0.10、单核心≤0.20、预注册联合≤0.25、支持缺失=0；G2 的 "
        f"{cdev['G2']['dist_check']['passed_checks']}/{cdev['G2']['dist_check']['checks_total']} 项通过，"
        f"未通过={', '.join(k for k, v in cdev['G2']['dist_check']['checks'].items() if not v)}。"
        "所以 G*=G2 只代表预注册顺序最优，仍为 DISTRIBUTION_HOLD；相对 G0 平均 TV 下降不构成真实 OCR 提升。"
    )
    out.append("")

    # 3.12
    out += ["### 3.12 联合分布", ""]
    rows = []
    keys = ["effective_char_height_px__x__aspect_ratio",
            "ink_band_count__x__ink_ratio",
            "line_gap_ratio__x__effective_char_height_px",
            "aspect_ratio__x__lr_whitespace_ratio",
            "language__x__logical_len"]
    for key in keys:
        row = [JOINT_LABELS.get(key, key)]
        for version in ("G0", "G1", "G2"):
            row.append(_fmt((cdev[version]["distribution"]["joint_tv"] or {}).get(key)))
        for version in ("G0", "G2"):
            row.append(_fmt((chold[version]["distribution"]["joint_tv"] or {}).get(key)))
        rows.append(row)
    out.append(_table(["联合对", "dev G0", "dev G1", "dev G2", "Real-Audit G0", "Real-Audit G2"], rows))
    out.append("")
    out.append(
        "联合表使用 Real-Fit 冻结边界（语言×长度只用可比 Q 行），方向/类别固定；"
        f"dev 最大联合 TV：G0={_fmt(cdev['G0']['distribution']['max_joint_tv'])}、"
        f"G1={_fmt(cdev['G1']['distribution']['max_joint_tv'])}、"
        f"G2={_fmt(cdev['G2']['distribution']['max_joint_tv'])}；"
        f"Real-Audit G0/G2 最大联合 TV={_fmt(chold['G0']['distribution']['max_joint_tv'])}/"
        f"{_fmt(chold['G2']['distribution']['max_joint_tv'])}。模板/页面聚类 Bootstrap 见 §3.19。"
    )
    out.append("")

    # 3.13
    out += ["### 3.13 保留组与 Real-Audit", ""]
    hold = _find_dataset(aggregate, "challenge/holdout/validated")
    out.append(
        f"Balanced holdout：{hold['attempts']} 次尝试、{hold['positives']} 正例、{hold['negatives']} 负例、"
        f"有效正例 {hold['valid_positives']}/{hold['positives']}、质量失败 {hold['quality_failed']}、"
        f"入 C5 {hold['entered_c5']}；B4-v3 全体 EM={_fmt(bh.get('all_effective_correct_rate'))}、"
        f"边界准确率={_fmt(bh.get('boundary_accuracy'))}、Oracle 1={oh['correct']}/{oh['n']}。"
    )
    out.append("")
    out.append(
        f"Real-Audit：{split_for_report(aggregate)['splits']['real_audit']['N']} 槽、"
        f"{split_for_report(aggregate)['splits']['real_audit']['Q']} Q、"
        f"{split_for_report(aggregate)['splits']['real_audit']['sources']} 来源；实际审计特征 "
        f"{aggregate['generation']['real_audit_n']} 行、Q={aggregate['generation']['real_audit_q']}。"
        f"冻结回执时间={aggregate['freeze']['created_utc']}，审计开始/结束="
        f"{aggregate['audit']['started_utc']}/{aggregate['audit']['finished_utc']}；"
        f"resume={aggregate['audit']['resume_of_already_revealed']}、"
        f"已部分/完全揭示={aggregate['audit']['already_partially_or_fully_revealed']}；"
        "Real-Audit 仅由一次性冻结审计打开，并用限定语 Previously exposed data with a newly locked internal audit split。"
    )
    boot2 = chold["G2"].get("bootstrap") or {}
    bm = boot2.get("metrics") or {}
    out.append(
        f"G0/G2 Natural holdout 的有效正例/尝试={chold['G0']['summary'].get('valid_positives')}/"
        f"{chold['G0']['summary'].get('attempts')}、{chold['G2']['summary'].get('valid_positives')}/"
        f"{chold['G2']['summary'].get('attempts')}；对 Real-Audit 的来源聚类 Bootstrap "
        f"{boot2.get('draws')} 次（seed={boot2.get('seed')}、source clusters={boot2.get('real_clusters')}、"
        f"template clusters={boot2.get('synth_clusters')}、每边最多 {boot2.get('max_rows_per_side')} 行）。"
        f"G0 mean core TV={_fmt(chold['G0']['distribution']['mean_core_tv'])}、"
        f"G2={_fmt(chold['G2']['distribution']['mean_core_tv'])}；G2 max core TV="
        f"{_fmt(chold['G2']['distribution']['max_core_tv'])}、max joint TV="
        f"{_fmt(chold['G2']['distribution']['max_joint_tv'])}。"
        f"G2 的 mean_core_tv 95%CI={_ci((bm.get('mean_core_tv') or {}).get('ci95'))}、"
        f"max_core 95%CI={_ci((bm.get('max_core_tv') or {}).get('ci95'))}、"
        f"max_joint 95%CI={_ci((bm.get('max_joint_tv') or {}).get('ci95'))}；"
        f"有效/无效 draws={boot2.get('valid')}/{boot2.get('invalid')}。"
        f"最大剩余单特征偏差={chold['G2']['dist_check']['worst_feature']}("
        f"{_fmt(chold['G2']['dist_check']['worst_feature_tv'])})，"
        f"最大联合={chold['G2']['dist_check']['worst_joint']}("
        f"{_fmt(chold['G2']['dist_check']['worst_joint_tv'])})；"
        f"预注册门槛 {chold['G2']['dist_check']['passed_checks']}/"
        f"{chold['G2']['dist_check']['checks_total']} 项通过，未过={', '.join(k for k, v in chold['G2']['dist_check']['checks'].items() if not v)}。"
    )
    out.append("")
    out.append(
        f"结论：保留组分布对齐{'通过' if aggregate['gates']['DISTRIBUTION_ALIGNMENT']['passed'] else '未通过'}；"
        "Real-Audit 是先前已暴露的 Z+Adapt 上新锁内部审计，不是全新外部测试；不重新调参或重开。"
    )
    out.append("")

    # 3.14
    out += ["### 3.14 Agent 修改记录", ""]
    feedback = [r for r in aggregate["revisions"]["revisions"]
                if not str(r.get("feedback_source", "")).startswith("initial")]
    out.append(
        "以下只列有更早失败日志和独立代码提交的 5 次反馈修订；G0/B4-v1/P1 是初始实现，不计为反馈修订。"
        f"另有 {aggregate['revisions']['engineering_repair_count']} 次工程修复、"
        f"{len(aggregate['revisions'].get('governance_infrastructure') or [])} 次治理基础设施提交，"
        "工程修复不进入策略学习计数。"
    )
    out.append("")
    for row in feedback:
        out.append(
            f"- **{row['revision_id']}**：{row['feedback_source']} @ {row['feedback_time_utc']}；"
            f"失败={row['failure_type']}；改动 {_short(row['code_before_sha'], 12)}→"
            f"{_short(row['code_after_sha'], 12)}；"
            f"correct {row['correct_before']}→{row['correct_after']}、fixed={row['fixed']}、"
            f"new_damage={row['new_damage']}、cost {_fmt(row['cost_before'])}→{_fmt(row['cost_after'])} ms；"
            f"adopted={row['adopted']}；假设/反例/全 SHA 见 §2.1 与 results.json。"
        )
    out.append("")

    # 3.15
    out += ["### 3.15 前置过滤器", ""]
    out.append(
        f"质量口径：N、Q、A、A_q、U、U/Q、U/A_q、T_correct、accepted_T_correct、lost、fixed、"
        "critical_lost、fallback、unknown。P0 Always Pass 逐槽复现原 RM；P-AllReject 复现原 T 的自主接管=0；"
        f"P-Random 固定 seed={SEEDS['random_filter']}、同覆盖量重复抽样，不挑最好。"
        "以下 P0/AllReject 基线来自同一 Real-Fit/Real-Audit 组。"
    )
    out.append("")

    out.append("**策略质量（Real-Fit 与 Real-Audit 分报；A/A_q/U 为离线反事实）**")
    out.append("")
    qrows = []
    for split_name, pack in (("Real-Fit", aggregate["policy"]["real_fit"]),
                             ("Real-Audit", aggregate["policy"]["real_audit"])):
        eval0 = pack["P2"]["evaluation"]
        for label, key in ([("P0 Always Pass", "P0"), ("P-AllReject", "P-AllReject")]
                           + ([("P1-v1-cheap-geometry", "P1")] if split_name == "Real-Fit" else [])
                           + [("P2-v1-enhanced-visual", "P2")]):
            m = pack[key]["metrics"] if key in ("P1", "P2") else eval0["baselines"][key]["metrics"]
            qrows.append([split_name, label, m.get("N"), m.get("Q"), m.get("A"), m.get("A_q"),
                          m.get("U"), _fmt(m.get("U_over_Q")), _fmt(m.get("T_correct")),
                          m.get("lost"), m.get("fixed"), m.get("critical_lost"), _fmt(m.get("fallback"))])
    out.append(_table(["数据", "策略", "N", "Q", "A", "A_q", "U", "U/Q", "T_correct",
                       "lost", "fixed", "critical_lost", "fallback"], qrows))
    out.append("")
    out.append("**前置否决覆盖、保留与成本（P*=P2；P1 为未采用对照）**")
    out.append("")
    crows = []
    for split_name, pack in (("Real-Fit", aggregate["policy"]["real_fit"]),
                             ("Real-Audit", aggregate["policy"]["real_audit"])):
        eval0 = pack["P2"]["evaluation"]
        for label, key in ([("P0 Always Pass", "P0"), ("P-AllReject", "P-AllReject")]
                           + ([("P1-v1-cheap-geometry", "P1")] if split_name == "Real-Fit" else [])
                           + [("P2/P*", "P2")]):
            if key in ("P1", "P2"):
                obj = pack[key]
            else:
                obj = {"metrics": eval0["baselines"][key]["metrics"],
                       "counts": _policy_counts({"policy": {"metrics": eval0["baselines"][key]["metrics"]},
                                                 "baselines": eval0["baselines"]})}
            m = obj["metrics"]
            c = obj["counts"]
            crows.append([split_name, label, f"{c['rejected']}/{c['N']}",
                          _fmt(m.get("early_reject_rate")), f"{m.get('retained_U')}/{m.get('original_U')}",
                          f"{m.get('retained_fixed')}/{m.get('original_fixed')}",
                          f"{c['missed_original_rejects']}/{c['original_rm_rejects']}",
                          _pct(m.get("invalid_cost_avoidance_rate")),
                          _fmt(m.get("invalid_cost_avoided_ms"), 2), _fmt(m.get("invalid_cost_total_ms"), 2),
                          _fmt(m.get("invalid_cost_avoidance_rate"))])
    out.append(_table(["数据", "策略", "拒绝/全部", "提前拒绝率", "retained U", "retained fixed",
                       "漏拒原拒绝槽", "无效时间避免率", "避免 ms", "原无效 ms", "audit rate"], crows))
    out.append("")
    out.append(
        "P-Random 的完整分布（同覆盖量重复抽样，mean [P5,P95]）："
    )
    rrows = []
    for split_name, random in (("Real-Fit", aggregate["policy"]["real_fit"]["random"]),
                               ("Real-Audit", aggregate["policy"]["real_audit"]["random"])):
        dist = random.get("distribution") or {}
        def cell(metric):
            d = dist.get(metric) or {}
            return f"{_fmt(d.get('mean'), 2)} {_ci([d.get('p05'), d.get('p95')], 2)}"
        rrows.append([split_name, cell("U_retained"), cell("fixed_retained"), cell("lost"),
                      cell("critical_lost"), cell("cost_avoided_ms"), cell("incremental75_ms")])
    out.append(_table(["数据", "U_retained mean [P5,P95]", "fixed_retained", "lost",
                       "critical_lost", "cost_avoided_ms", "incremental75_ms"], rrows))
    out.append(
        f"P-Random 覆盖量：Real-Fit pass={aggregate['policy']['real_fit']['random'].get('pass_count')}、"
        f"draws={aggregate['policy']['real_fit']['random'].get('draws')}；"
        f"Real-Audit pass={aggregate['policy']['real_audit']['random'].get('pass_count')}、"
        f"draws={aggregate['policy']['real_audit']['random'].get('draws')}。"
        "没有挑最好抽样；P-Random 不是成功方案。"
    )
    out.append("")
    contract = aggregate["policy"]["input_contract"]
    out.append(
        f"隔离合约：worker 输入闭集={contract['allowed_keys']}；禁止字段={contract['forbidden_keys']}；"
        "策略只看当前区域像素、宽高、调用前 coarse_class/scheduled 与匿名 token，"
        "GT、教师、来源、样本号、路径、组别、历史置信度/时间、成本、参考绑定和未来结果均不得输入。"
        "独立进程/白名单、GT/教师/历史时间/来源/顺序交换负控与 worker 禁止字段拒绝由测试覆盖；"
        "D 结果全部是离线反事实，不是实际新模型调用。"
    )
    out.append("")

    # 3.16
    out += ["### 3.16 正确接管保留率", ""]
    out.append(
        "Retained U/Original U 与 retained fixed/orig fixed 用同一固定分母；"
        "新门控导致的正确 U 丢失 = original_U − retained_U；零分母返回 null，U 很小时不用大分母制造假稳定。"
    )
    out.append("")
    rows = []
    for split_name, pack in (("Real-Fit", aggregate["policy"]["real_fit"]["P2"]),
                             ("Real-Audit", aggregate["policy"]["real_audit"]["P2"])):
        m = pack["metrics"]
        c = pack["counts"]
        b = pack.get("bootstrap") or {}
        mb = (b.get("metrics") or {})
        rows.append([split_name, f"{m.get('retained_U')}/{m.get('original_U')}",
                     _fmt(m.get("retained_U_rate")), _ci((mb.get("retained_U_rate") or {}).get("ci95")),
                     f"{m.get('retained_fixed')}/{m.get('original_fixed')}",
                     _fmt(m.get("wrong_accept_interception_rate"), 4),
                     f"{c['rejected']}/{c['N']}（{_pct(m.get('early_reject_rate'))}）",
                     _fmt(m.get("model_input_avoidance_rate"), 4),
                     f"{_fmt(m.get('invalid_cost_avoided_ms'), 2)}/{_fmt(m.get('invalid_cost_total_ms'), 2)} ms（{_pct(m.get('invalid_cost_avoidance_rate'))}）",
                     f"{c['original_U'] - c['retained_U']}/"
                     f"{max(0, c['original_fixed'] - c['retained_fixed'])}",
                     _fmt(m.get("misreject_loss_ms", {}).get("75"), 2) if m.get("misreject_loss_ms") else "null"])
    out.append(_table(["数据", "Retained U/Orig U", "U 保留率", "source bootstrap 95%CI",
                       "retained fixed", "错误接管拦截率", "提前拒绝", "小模型输入避免",
                       "无效时间避免", "U 丢失/fixed 丢失", "75% 误拒绝 W ms"], rows))
    out.append("")
    out.append(
        "Real-Fit/Real-Audit 均按同样公式计算；Real-Audit 只由冻结后一次性审计读取。"
        "source bootstrap CI 固定 G 的实测值，只反映来源/槽位抽样，不反映计时噪声；"
        "当 retained U 为全保留且原始 U 很小时，来源重采样 CI 可为 [1,1]，"
        "这是小样本自举的保守性限制，须结合原始分母和小样本解释。"
    )
    out.append("")

    # 3.17
    out += ["### 3.17 错误和损坏", ""]
    for split_name, pack in (("Real-Fit", aggregate["policy"]["real_fit"]),
                             ("Real-Audit", aggregate["policy"]["real_audit"])):
        p0 = pack["P2"]["evaluation"]["baselines"]["P0"]["metrics"]
        p2 = pack["P2"]["metrics"]
        c = pack["P2"]["counts"]
        out.append(
            f"- **{split_name}：** P0 final EM={_fmt(p0.get('EM'))}、lost={p0.get('lost')}、"
            f"fixed={p0.get('fixed')}、critical_lost={p0.get('critical_lost')}；P2 final EM={_fmt(p2.get('EM'))}、"
            f"lost={p2.get('lost')}、fixed={p2.get('fixed')}、critical_lost={p2.get('critical_lost')}；"
            f"新门控拒绝原 RM 接受 {c['rejected_rm_accepts']} 个、原正确接管丢失 "
            f"{c['original_U'] - c['retained_U']} 个；仍放行原拒绝槽 {c['missed_original_rejects']} 个，"
            f"原 RM 错误接受中拦截 {p2.get('wrong_accept_intercepted_q')}/{p2.get('wrong_accepts_q')}；"
            f"source 最大拒绝集中度={_fmt((p2.get('source_contribution') or {}).get('max_source_rejected_share'))}。"
        )
    bd_conf = bd.get("confusion") or {}
    out.append(
        f"- **B4-v3 原始边界错误（不是新门控造成）：** 开发真 CONCAT 正确 "
        f"{(bd_conf.get('CONCAT') or {}).get('CONCAT', 0)}/{sum((bd_conf.get('CONCAT') or {}).values())}，"
        f"真 PARAGRAPH_BREAK 正确 {(bd_conf.get('PARAGRAPH_BREAK') or {}).get('PARAGRAPH_BREAK', 0)}/"
        f"{sum((bd_conf.get('PARAGRAPH_BREAK') or {}).values())}，真 LITERAL_HYPHEN 正确 "
        f"{(bd_conf.get('LITERAL_HYPHEN') or {}).get('LITERAL_HYPHEN', 0)}/"
        f"{sum((bd_conf.get('LITERAL_HYPHEN') or {}).values())}；"
        f"开发实际接受率={_fmt(bd.get('acceptance_rate'), 3)}，接受内 EM={_fmt(bd.get('accepted_em'))}。"
        "这些是合成 GT 上的组装错误，不能解释成真实 OCR 错误。"
    )
    out.append(
        "- **未采用/失败版本：** B4-v1 与 B4-v2、G0/G1、P1-v1-cheap-geometry 全部保留；"
        "B4-v2 的 0.75 段落阈值被 v3 1.30 取代，P1 未达 25% 无效时间避免而由 P2 取代；"
        f"G1/G2 的工程修复和中间失败日志（G1 {incidents_by_id['E02']['quality_failed']}/"
        f"{incidents_by_id['E03']['quality_failed']}、G2 "
        f"{incidents_by_id['E04']['quality_failed']} 个质量失败）没有被删除。"
    )
    out.append(
        "- **证据等级：** B/C 为合成开发/保留与真实图像分布；D 为历史离线反事实 + 真实 CPU 计时；"
        "没有官方整页分数、真实小模型调用或替换声明。"
    )
    out.append("")

    # 3.18
    out += ["### 3.18 CPU 耗时及成本", ""]
    cpu_rows = []
    for label, pack in (("Real-Fit/P1", aggregate["policy"]["real_fit"]["P1"]),
                        ("Real-Fit/P2", aggregate["policy"]["real_fit"]["P2"]),
                        ("Real-Audit/P2", aggregate["policy"]["real_audit"]["P2"])):
        w = pack["worker"]
        cpu_rows.append([label, w.get("records"), f"{w.get('repeat')}+{w.get('warmup')}",
                         _fmt(w.get("median_full_pass_ms"), 4), _fmt(w.get("mean_per_region_ms"), 4),
                         _fmt(w.get("median_per_region_ms"), 4), _fmt(w.get("p95_per_region_ms"), 4),
                         _fmt(w.get("p99_per_region_ms"), 4), w.get("failed_decisions"),
                         _fmt(w.get("peak_rss_mib"), 2), _fmt(w.get("load_ms"), 2),
                         _fmt(w.get("cold_start_ms"), 2), _fmt(w.get("feature_time_sum_ms"), 2),
                         _fmt(w.get("decision_time_sum_ms"), 4)])
    out.append(_table(["数据/策略", "records", "repeat+warmup", "全量中位 ms", "均值 ms/区域",
                       "中位 ms/区域", "P95 ms/区域", "P99 ms/区域", "失败", "峰值 RSS MiB",
                       "加载 ms", "冷启动 ms", "特征合计 ms", "决策合计 ms"], cpu_rows))
    out.append("")
    empty = aggregate["policy"]["real_fit"]["empty_path"]
    out.append(
        f"空路径零记录控制：median_full_pass_ms={_fmt(empty.get('median_full_pass_ms'), 4)}，"
        f"load/cold={_fmt(empty.get('load_ms'), 2)}/{_fmt(empty.get('cold_start_ms'), 2)} ms，"
        f"RSS={_fmt(empty.get('peak_rss_mib'), 2)} MiB；单进程单线程 OMP/OPENBLAS/MKL/NUMEXPR=1，"
        "默认含图像解码、无缓冲复用；加载/冷启动不计入 G，G 用完整遍历中位墙钟。"
    )
    out.append("")
    cost_rows = []
    for label, pack in (("Real-Fit/P1", aggregate["policy"]["real_fit"]["P1"]),
                        ("Real-Fit/P2", aggregate["policy"]["real_fit"]["P2"]),
                        ("Real-Audit/P2", aggregate["policy"]["real_audit"]["P2"])):
        G_ms = pack["worker"].get("median_full_pass_ms")
        for q in ("50", "75", "100"):
            c = pack["metrics"]["cost"][q]
            cost_rows.append([label, q + "%", _fmt(G_ms, 4), _fmt(c.get("original_partial_margin_ms"), 2),
                              _fmt(c.get("new_partial_margin_ms"), 2), _fmt(c.get("incremental_ms"), 2),
                              _fmt(c.get("rejected_identity_before_G_ms"), 2),
                              _fmt(c.get("identity_after_G_ms"), 2), c.get("identity_ok")])
    out.append(_table(["数据/策略", "q", "G ms", "Original Partial Margin ms",
                       "New Partial Margin ms", "Incremental ms", "rejected identity before G",
                       "identity after G", "identity_ok"], cost_rows))
    out.append("")
    out.append(
        "公式：Original = q×Σ(a_i W_i)−Σc_i；New = q×Σ(g_i a_i W_i)−Σ(g_i c_i)−G；"
        "Incremental=New−Original。W_i 是 R008 严格历史可归属，未重测旧模型；"
        "原未执行槽 c_i=0，不造虚假节省；完整 Net Saving 因缺少必要成本组件为 null。"
        "New Partial Margin 相对 T 方向为负时，不能把相对 RM 的增量写成替换收益。"
    )
    out.append("")

    # 3.19
    out += ["### 3.19 Bootstrap 置信区间", ""]
    out.append(
        f"分布端使用来源聚类/模板家族 Bootstrap（draws={SEEDS['cluster_bootstrap']}、"
        f"seed={SEEDS['cluster_bootstrap']}；开发 Real-to-Real 另行 seed={SEEDS['real_to_real']}）；"
        "策略端使用真实来源聚类 Bootstrap（draws=2000、seed=20270107，保留 G 的实测墙钟固定）。"
    )
    out.append("")
    rows = []
    for version in ("G0", "G2"):
        d = chold[version]["distribution"]
        bm = ((chold[version].get("bootstrap") or {}).get("metrics") or {})
        for key in ("mean_core_tv", "max_core_tv", "max_joint_tv", "support_missing_bins"):
            point = d.get(key)
            if point is None and key == "support_missing_bins":
                point = d.get("support_missing_bins")
            ci = (bm.get(key) or {}).get("ci95")
            rows.append([version, key, _fmt(point), _ci(ci),
                         (bm.get(key) or {}).get("valid"), (bm.get(key) or {}).get("invalid")])
    out.append(_table(["版本", "指标", "点估计", "95%CI", "有效 draws", "无效 draws"], rows))
    out.append("")
    rows = []
    for version in ("G0", "G2"):
        d = chold[version]["distribution"]
        fb = ((chold[version].get("bootstrap") or {}).get("metrics") or {})
        for key, label in (("feature_tv", "core"), ("joint_tv", "joint")):
            for name, ci in (fb.get(key) or {}).items():
                rows.append([label, name, _fmt((d.get("core_tv") if label == "core" else (d.get("joint_tv") or {})).get(name)),
                             _ci((ci or {}).get("ci95")), (ci or {}).get("valid"), (ci or {}).get("invalid")])
    out.append("**Real-Audit G2 各核心/联合指标的 95%CI（点估计来自冻结 holdout 分布）**")
    out.append("")
    out.append(_table(["类别", "特征/联合", "点估计", "95%CI", "有效 draws", "无效 draws"], rows))
    out.append("")
    rows = []
    for label, pack in (("Real-Fit/P2", aggregate["policy"]["real_fit"]["P2"]),
                        ("Real-Audit/P2", aggregate["policy"]["real_audit"]["P2"])):
        b = pack.get("bootstrap") or {}
        for key in ("retained_U_rate", "early_reject_rate", "invalid_cost_avoidance_rate",
                    "incremental75_ms", "new_partial_margin75_ms"):
            row = (b.get("metrics") or {}).get(key) or {}
            rows.append([label, key, _fmt(row.get("observed")), _ci(row.get("ci95")),
                         row.get("valid"), row.get("invalid")])
    out.append(
        _table(["数据/策略", "策略指标", "点估计", "95%CI", "有效 draws", "无效 draws"], rows)
    )
    out.append("")
    out.append(
        "退化/限制：Real-Audit 来源仅 "
        f"{split_for_report(aggregate)['splits']['real_audit']['sources']} 个，来源重采样会重复整源；"
        "当 retained U 为全保留且原始 U 很小时，来源 CI 可为 [1,1]，不代表总体保证了 95% 保留；"
        "Bootstrap 不替代模型实际推理、官方整页评分或完整成本测量。"
    )
    out.append("")

    # 3.20
    out += ["### 3.20 Sim2Real Gap", ""]
    worse01 = [k for k in CORE_KEYS if (cdev["G1"]["distribution"]["core_tv"].get(k) or 0)
               > (cdev["G0"]["distribution"]["core_tv"].get(k) or 0)]
    worse12 = [k for k in CORE_KEYS if (cdev["G2"]["distribution"]["core_tv"].get(k) or 0)
               > (cdev["G1"]["distribution"]["core_tv"].get(k) or 0)]
    out.append(
        "G0 是首次真实分布质量前的 zero-shot 起点（无 Real-Fit 反馈），其开发 mean core TV="
        f"{_fmt(cdev['G0']['distribution']['mean_core_tv'])}、max joint TV="
        f"{_fmt(cdev['G0']['distribution']['max_joint_tv'])}，对比真实 Real-Fit；"
        "G1（几何条件分布）和 G2（色调）由真实聚合反馈驱动，共 2 次反馈修订，"
        "G0→G1 的 mean TV 改善 "
        f"{_fmt(cdev['G0']['distribution']['mean_core_tv'] - cdev['G1']['distribution']['mean_core_tv'])}、"
        "G1→G2 改善 "
        f"{_fmt(cdev['G1']['distribution']['mean_core_tv'] - cdev['G2']['distribution']['mean_core_tv'])}。"
    )
    out.append(
        f"但每次修订也伴随未跨越门槛的特征退步：G0→G1 变差的核心特征={worse01 or '无'}；"
        f"G1→G2 变差的核心特征={worse12 or '无'}；"
        "工程修复（条件行采样、font shrink、rounding、box expansion、uint16 gray、tone clamp）"
        "单列而不算 Agent 反馈修订。Real-Audit 上最终 mean core TV="
        f"{_fmt(chold['G2']['distribution']['mean_core_tv'])}（G0 为 "
        f"{_fmt(chold['G0']['distribution']['mean_core_tv'])}），"
        "与真实分布的距离仍未达预注册门槛。Sim2Real 迁移没有被证明：本轮没有真实新模型质量或 OCR 准确率读数；"
        "以上只是合成视觉分布与离线反事实，不能推出真实 OCR 改善。"
    )
    out.append("")
    return "\n".join(out)


def split_for_report(aggregate):
    return aggregate["data_versions"]["split"]


def render_section4(aggregate):
    gates = aggregate["gates"]
    definitions = {
        "SIMULATOR_VALIDITY": "最终保留正例的有效性、字体 cmap、可见墨迹、画布与 GT 序列化契约（不含 OCR 精度）。",
        "SERIALIZATION_VALIDITY": "Oracle 1 对真实给定逐行文本/边界语义的 Strict EM；CER/关键损坏由严格全等推出。",
        "BOUNDARY_POLICY": "B4/B* 在 Balanced dev/holdout 的全体 Strict EM、边界错误、接受/拒绝和歧义处理；不把接受内指标当主指标。",
        "DISTRIBUTION_ALIGNMENT": "G*=G2 的 12 核心特征平均/单特征 TV、5 个预注册联合 TV、支持缺失与硬质量，开发与 Real-Audit 均须满足。",
        "HEURISTIC_ITERATION": "每次反馈修订的单机制性、更早失败证据、前后 SHA、修复/损坏、上限与工程修复分离。",
        "PRE_FILTER_QUALITY": "P0/AllReject 对照、Retained U≥95%、fixed 不减、lost/critical_lost 不增、不得全拒绝；Real-Fit/Real-Audit 分报。",
        "PRE_FILTER_COST": "无效小模型时间至少避免 25%、75% 相对原 RM Incremental>0、真实 CPU 可测且非空路径；分报两组。",
        "EVIDENCE_INTEGRITY": "冻结早于揭示、只读回执绑定代码/提交、一次性揭示、测试全过、零新模型/评分调用和公开文件无泄漏。",
    }
    rows = []
    for name in ("SIMULATOR_VALIDITY", "SERIALIZATION_VALIDITY", "BOUNDARY_POLICY",
                 "DISTRIBUTION_ALIGNMENT", "HEURISTIC_ITERATION", "PRE_FILTER_QUALITY",
                 "PRE_FILTER_COST", "EVIDENCE_INTEGRITY"):
        g = gates[name]
        actual = f"{g.get('numerator')}/{g.get('denominator')}"
        if name == "BOUNDARY_POLICY":
            actual += (f"（dev={_fmt(g['detail']['dev']['strict_em'])}，holdout="
                       f"{_fmt(g['detail']['holdout']['strict_em'])}）")
        elif name == "DISTRIBUTION_ALIGNMENT":
            actual += (f"（dev G2 {g['detail']['dev_G2']['passed_checks']}/"
                       f"{g['detail']['dev_G2']['checks_total']}，holdout G2 "
                       f"{g['detail']['holdout_G2']['passed_checks']}/"
                       f"{g['detail']['holdout_G2']['checks_total']}）")
        elif name == "HEURISTIC_ITERATION":
            actual = (f"{g['detail']['feedback_revision_counts']}；工程修复 "
                      f"{g['detail']['engineering_repair_count']} 次（单列）")
        elif name in ("PRE_FILTER_QUALITY", "PRE_FILTER_COST"):
            actual += "（Real-Fit + Real-Audit 两组的检查项合计）"
        result = g.get("result")
        ci = _ci(g.get("ci95")) if g.get("ci95") else "N/A"
        reason = f"{g.get('evidence_limit')}；后续影响：{g.get('impact')}"
        rows.append([f"**{name}**：{definitions[name]}", g.get("threshold"), actual, result, ci, reason])
    out = [
        "## 4. 本轮验收",
        "下表每行含指标定义、预注册阈值、实际分子/分母、结果、95%区间、证据不足原因和后续影响。"
        "工程 `COMPLETE` 只说明授权步骤完成，不等于研究门槛通过；拒绝/失败不删除。",
        "",
        _table(["判据与定义", "预注册阈值", "实际分子/分母", "结果", "95%区间", "证据不足原因/后续影响"], rows),
        "",
        f"最终 flags：`{', '.join(aggregate['flags'])}`；primary decision=`{aggregate['decision']}`。"
        f"其中 SIMULATOR_VALIDITY 与 SERIALIZATION_VALIDITY 通过；BOUNDARY_POLICY 明确为负结果，"
        f"DISTRIBUTION_ALIGNMENT={gates['DISTRIBUTION_ALIGNMENT']['result']}，"
        f"PRE_FILTER_QUALITY={gates['PRE_FILTER_QUALITY']['result']}，"
        f"PRE_FILTER_COST={gates['PRE_FILTER_COST']['result']}，"
        f"EVIDENCE_INTEGRITY={gates['EVIDENCE_INTEGRITY']['result']}。",
        "",
        "区间说明：模拟器/序列化/B4 为槽位二项 Wilson 区间（非来源聚类）；分布为 Real-Audit "
        "source-cluster Bootstrap（seed=20270104）；策略质量/成本为来源聚类 Bootstrap（seed=20270107，"
        "固定 G 的实测墙钟）；HEURISTIC_ITERATION 和 EVIDENCE_INTEGRITY 是计数/审计结论，不适用抽样区间。"
    ]
    return "\n".join(out)


def render_section5(aggregate):
    tests = aggregate["tests"]
    r010 = tests.get("r010") or {}
    repo = tests.get("repository") or {}
    freeze = aggregate["freeze"]
    split = aggregate["data_versions"]["split"]
    c_hold = aggregate["generation"]["holdout"]
    code_rows = []
    if aggregate["assembly"].get("measured_code_sha"):
        code_rows.append(["B 最终开发证据指纹", aggregate["assembly"]["measured_code_sha"]])
    for version, value in (aggregate["generation"].get("measured_code_fingerprints") or {}).items():
        if value:
            code_rows.append([f"C {version} 证据代码指纹", value])
    for label, pack in (("D Real-Fit P1", aggregate["policy"]["real_fit"]["P1"]),
                        ("D Real-Fit P2", aggregate["policy"]["real_fit"]["P2"]),
                        ("D Real-Audit P2", aggregate["policy"]["real_audit"]["P2"])):
        if pack.get("measured_code_sha"):
            code_rows.append([label, pack["measured_code_sha"]])
    code_rows.append(["最终冻结代码（审计读取）", freeze.get("code_fingerprint")])

    commands = "\n".join([
        "python -B -X utf8 -m scripts.r010 preflight",
        "python -B -X utf8 -m scripts.r010 profile-real",
        "python -B -X utf8 -m scripts.r010 generate --dataset challenge --split dev --variant baseline",
        "python -B -X utf8 -m scripts.r010 generate --dataset challenge --split dev --variant validated",
        "python -B -X utf8 -m scripts.r010 generate --dataset natural --split natural_dev --version G0",
        "python -B -X utf8 -m scripts.r010 validate --dataset challenge --split dev --variant validated",
        "python -B -X utf8 -m scripts.r010 validate --dataset natural --split natural_dev --version G2",
        "python -B -X utf8 -m scripts.r010 oracle --split dev",
        "python -B -X utf8 -m scripts.r010 align --split dev",
        "python -B -X utf8 -m scripts.r010 align --version G2",
        "# G1/G2 生成、G0/G1 align 与各版本 validate：同一入口仅替换 --version",
        "python -B -X utf8 -m scripts.r010 policy --split real_fit --version P1-v1-cheap-geometry --repeat 5 --warmup 1",
        "python -B -X utf8 -m scripts.r010 policy --split real_fit --version P2-v1-enhanced-visual --repeat 5 --warmup 1",
        "python -B -X utf8 -m scripts.r010 replay --split real_fit --version P2-v1-enhanced-visual",
        "python -B -X utf8 -m scripts.r010 freeze --write",
        "python -B -X utf8 -m scripts.r010 evaluate",
        "python -B -X utf8 -m scripts.r010 report --write",
        "python -B -X utf8 -m unittest tests.test_r010_simulator",
        "python -B -X utf8 -m unittest discover -s tests",
        "python task/sync_pr_body.py --pr 17 --write",
    ])
    out = [
        "## 5. 复现与原始证据摘录",
        "以下命令为本次实际入口（状态目录由本机 `R010_STATE`/LOCALAPPDATA 解析，公开报告不记录私有路径；"
        "生成/验证循环对 G0/G1/G2 使用相同参数）。`evaluate` 是唯一在冻结后一次性生成 holdout 并读取 "
        "Balanced holdout、Natural holdout 和 Real-Audit 的入口；未在冻结前运行任何 holdout。",
        "",
        "```powershell",
        commands,
        "```",
        "",
        f"**测试回执。** R010 套件：{r010.get('tests_run')} tests，passed={r010.get('passed')}，"
        f"failed={r010.get('failed')}，errors={r010.get('errors')}，skipped={r010.get('skipped')}，"
        f"not_executed={r010.get('not_executed')}，exit_code={r010.get('exit_code')}。"
        f"仓库回归：{repo.get('tests_run')} tests，passed={repo.get('passed')}，failed={repo.get('failed')}，"
        f"errors={repo.get('errors')}，skipped={repo.get('skipped')}，not_executed={repo.get('not_executed')}，"
        f"exit_code={repo.get('exit_code')}。回执 all_passed={tests.get('all_passed')}。"
        "未执行项和跳过项不从分母消失；测试文件未为隐藏失败改弱。",
        "",
        f"**提交与冻结。** 任务 base={aggregate['base_sha']}；代码 measured/冻结 head={aggregate['measured_sha']}；"
        f"R009 父提交={aggregate['r009_final_head']}；冻结回执只读={freeze.get('read_only')}、"
        f"git_tree_clean={freeze.get('git_tree_clean')}、审计时干净={aggregate['audit'].get('git_tree_clean_at_audit')}；"
        f"冻结 UTC={freeze['created_utc']} 早于审计开始 UTC={aggregate['audit'].get('started_utc')}，"
        f"审计结束 UTC={aggregate['audit'].get('finished_utc')}；"
        f"freeze receipt SHA-256={freeze['receipt_sha256']}；输入哈希项数={len(freeze.get('input_hashes') or {})}。",
        "",
        f"**核心输入/输出摘要。** Real-Fit/Real-Audit manifest SHA={split['manifest_sha256']}；"
        f"split seed={split['seed']}；split reproduction same_assignments="
        f"{aggregate['data_versions']['split_reproduction'].get('same_assignments')}；"
        f"分布 spec SHA={c_hold.get('spec_sha256')}；"
        f"测试回执 all_passed={tests.get('all_passed')}。完整 SHA 清单在 results.json.evidence 与 freeze.input_hashes。",
        "",
        "**阶段代码指纹。**",
        _table(["阶段", "代码指纹（SHA-256）"], [[a, b] for a, b in code_rows]),
        "",
        f"**共享随机种子/口径。** {SEEDS}；Real-Audit 一次性揭示；冻结后不调参、不重开。"
        "所有 D 成本口径为 q=50/75/100%；完整 Net Saving 缺少全部成本组件时为 null。"
        "本轮新模型调用、训练、GPU/NPU、外部云模型和官方评分均为 0；所有历史 W_i/R009 输出只读，未重新加载模型。",
        "",
        "**故障与资源记录。** 工程失败记录保留在工程 incidents（§3.2）；最终证据中基线 {0} 个质量失败、"
        "G1/G2 的中间失败日志和所有未采用版本均保留。CPU 资源/峰值 RSS/加载/空路径见 §3.18；"
        "审计前置条件、reveal 状态和测试回执的完整值见 results.json.".format(aggregate["simulator"]["baseline_retained_failure"]["quality_failed"]),
    ]
    return "\n".join(out)


def render_section6(aggregate):
    r9 = aggregate["r009_history"]
    sim = aggregate["simulator"]
    final_t = sim["totals_final_only"]
    base = sim["baseline_retained_failure"]
    arms = aggregate["assembly"]["dev"]["arms"]
    lo = aggregate["assembly"]["holdout"]["arms"]
    bd, bh = arms["B4-v3"], lo["B4-v3"]
    conf = bd.get("confusion") or {}
    amb = (aggregate["assembly"].get("ambiguity") or {}).get("pairs") or []
    cdev = aggregate["generation"]["dev"]
    chold = aggregate["generation"]["holdout"]["versions"]
    incidents = {x["id"]: x for x in aggregate["engineering_incidents"]["incidents"]}
    out = ["## 6. 失败与反例", ""]
    out.append(
        f"- **字体缺字：** R009 封存 {r9['glyph']['positive_tofu_cases']}/{r9['glyph']['positive_cases']} 正例、"
        f"{r9['glyph']['positive_tofu_lines']}/{r9['glyph']['positive_lines']} 行含 tofu；R010 基线 "
        f"{base['quality_failed']} 个正例因 Arial 缺字失败（cmap 缺失 {base['glyph']['cmap_missing_occurrences']} 次），"
        f"最终保留版本缺失 {final_t['glyph']['cmap_missing_occurrences']}、notdef {final_t['glyph']['notdef_occurrences']}。"
    )
    out.append(
        f"- **画布截断：** 最终保留正例画布外行框=0、意外截断={final_t['glyph']['unexpected_truncation_samples']}；"
        f"工程中间 G1 曾出现 {incidents['E02']['quality_failed']}/{incidents['E03']['quality_failed']} 个质量失败"
        f"（后者含画布外框），G2 第一次曾有 {incidents['E04']['quality_failed']} 个；失败样本/日志保留。"
    )
    out.append(
        f"- **错误换行/错误切行：** B4-v3 开发把真 PARAGRAPH_BREAK 的 "
        f"{sum((conf.get('PARAGRAPH_BREAK') or {}).values()) - (conf.get('PARAGRAPH_BREAK') or {}).get('PARAGRAPH_BREAK', 0)}"
        f" 个判成其他边界，把真 HARD_BREAK 错判为 PARAGRAPH_BREAK "
        f"{(conf.get('HARD_BREAK') or {}).get('PARAGRAPH_BREAK', 0)} 个；"
        f"开发边界准确率只有 {_fmt(bd.get('boundary_accuracy'))}，保留为 {_fmt(bh.get('boundary_accuracy'))}。"
    )
    out.append(
        f"- **英文连字符：** B4-v3 的 Hyphen Recovery Accuracy={_fmt(bd.get('hyphen_recovery_accuracy'), 3)}；"
        f"真 LITERAL_HYPHEN 被错误分为 HYPHEN_CONTINUATION "
        f"{(conf.get('LITERAL_HYPHEN') or {}).get('HYPHEN_CONTINUATION', 0)}/"
        f"{sum((conf.get('LITERAL_HYPHEN') or {}).values())}；视觉相同但语义不同的断词无法靠像素消歧。"
    )
    out.append(
        f"- **中文直接连接：** B4-v3 开发真 CONCAT 的正确数为 "
        f"{(conf.get('CONCAT') or {}).get('CONCAT', 0)}/{sum((conf.get('CONCAT') or {}).values())}，"
        f"边界准确率与 EM 在 3.4；Oracle 1 的正确仅依赖真值边界，不等于自动恢复。"
    )
    out.append(
        f"- **相同视觉逻辑歧义：** 构造 {len(amb)} 组（`real-`/`time`、`informa-`/`tion` 类）；"
        "B4 全部 ACCEPT、没有 ABSTAIN；这是有效负结果，不能把标签不可恢复性当成程序缺陷。"
    )
    out.append(
        f"- **特征分布未对齐：** G2 开发 mean core TV={_fmt(cdev['G2']['distribution']['mean_core_tv'])}、"
        f"max single={_fmt(cdev['G2']['distribution']['max_core_tv'])}、max joint="
        f"{_fmt(cdev['G2']['distribution']['max_joint_tv'])}、支持缺失 {cdev['G2']['distribution']['support_missing_bins']}；"
        f"Real-Audit G2 mean={_fmt(chold['G2']['distribution']['mean_core_tv'])}、max joint="
        f"{_fmt(chold['G2']['distribution']['max_joint_tv'])}；预注册门槛未过。"
    )
    for split_name, pack in (("Real-Fit", aggregate["policy"]["real_fit"]),
                             ("Real-Audit", aggregate["policy"]["real_audit"])):
        m = pack["P2"]["metrics"]
        c = pack["P2"]["counts"]
        out.append(
            f"- **{split_name} 前置误拒与漏拒：** Retained U={m.get('retained_U')}/{m.get('original_U')}、"
            f"retained fixed={m.get('retained_fixed')}/{m.get('original_fixed')}，"
            f"U 丢失={c['original_U'] - c['retained_U']}；提前拒绝 {c['rejected']}/{c['N']}，"
            f"漏拒原 RM 拒绝槽 {c['missed_original_rejects']}/{c['original_rm_rejects']}，"
            f"无效时间避免 {_pct(m.get('invalid_cost_avoidance_rate'))}；"
            f"错误接管拦截 {m.get('wrong_accept_intercepted_q')}/{m.get('wrong_accepts_q')}。"
        )
    mf = aggregate["policy"]["real_fit"]["P2"]["metrics"]
    ma = aggregate["policy"]["real_audit"]["P2"]["metrics"]
    out.append(
        f"- **成本高于收益/Partial Margin：** Real-Fit 75% 原/新 Partial Margin="
        f"{_fmt(mf['cost']['75']['original_partial_margin_ms'], 2)}/"
        f"{_fmt(mf['cost']['75']['new_partial_margin_ms'], 2)} ms；"
        f"Real-Audit={_fmt(ma['cost']['75']['original_partial_margin_ms'], 2)}/"
        f"{_fmt(ma['cost']['75']['new_partial_margin_ms'], 2)} ms；"
        "即使相对原 RM 的 Incremental 为正，New Partial Margin 仍为负时不构成相对 T/PaddleOCR-VL 正收益。"
    )
    out.append(
        "- **未采用版本：** B4-v2、P1-v1-cheap-geometry、G0/G1（保留为开发/基线版本）、"
        "各中间工程修复版本和失败日志全部保留；没有删除或改写为成功。"
    )
    out.append(
        "- **未测/UNKNOWN：** 无真实新模型调用、无官方整页评分、无实际加速；"
        "R009 真实删除/中文损坏的逐条根因和 CTC 上限仍为 UNKNOWN（与本轮合成结果分开）。"
    )
    out.append("")
    return "\n".join(out)


def render_section7(aggregate):
    gates = aggregate["gates"]
    sim = aggregate["simulator"]
    arms_d = aggregate["assembly"]["dev"]["arms"]
    arms_h = aggregate["assembly"]["holdout"]["arms"]
    bd, bh = arms_d["B4-v3"], arms_h["B4-v3"]
    cdev = aggregate["generation"]["dev"]
    chold = aggregate["generation"]["holdout"]["versions"]
    p_fit = aggregate["policy"]["real_fit"]["P2"]
    p_audit = aggregate["policy"]["real_audit"]["P2"]
    mf, ma = p_fit["metrics"], p_audit["metrics"]
    fit_counts, audit_counts = p_fit["counts"], p_audit["counts"]
    total_slots = aggregate["data_versions"]["split"]["total"]["N"]
    out = [
        "## 7. 结论与下一步",
        "",
        f"1. **Simulator 是否可靠：** 合成可用性契约可靠（最终保留正例 "
        f"{sim['totals_final_only']['valid_positives']}/{sim['totals_final_only']['positives']} 有效、字形/字体/画布/Oracle 1 通过），"
        "但分布对齐未通过，所以不能把“SIMULATOR_READY”误读成真实 OCR 或真实分布已解决。",
        f"2. **相比 R009 解决什么：** 合成缺字和真值换行契约被修复；Oracle 1 100%。"
        "真实中文损坏、删除错误、真实 OCR 质量和 CPU/成本替换均未解决；R009 旧报告与失败保持不动。",
        f"3. **最大剩余分布差距：** G2 开发 {cdev['G2']['dist_check']['worst_feature']}="
        f"{_fmt(cdev['G2']['dist_check']['worst_feature_tv'])}、联合 {cdev['G2']['dist_check']['worst_joint']}="
        f"{_fmt(cdev['G2']['dist_check']['worst_joint_tv'])}；Real-Audit 单特征/联合最大="
        f"{chold['G2']['dist_check']['worst_feature']}({_fmt(chold['G2']['dist_check']['worst_feature_tv'])})/"
        f"{chold['G2']['dist_check']['worst_joint']}({_fmt(chold['G2']['dist_check']['worst_joint_tv'])})。"
        "真实反馈修订改善了平均距离但没有跨过阈值，不能伪称已验证真实分布。",
        f"4. **是否观察到反馈修改并改善：** 观察到 {aggregate['revisions']['feedback_revision_counts'].get('total', 5)} 次真实记录反馈修订"
        f"（G/B/P={aggregate['revisions']['feedback_revision_counts'].get('G')}/"
        f"{aggregate['revisions']['feedback_revision_counts'].get('B')}/"
        f"{aggregate['revisions']['feedback_revision_counts'].get('P')}）；G0→G2 mean TV "
        f"{_fmt(cdev['G0']['distribution']['mean_core_tv'])}→{_fmt(cdev['G2']['distribution']['mean_core_tv'])}，"
        f"B4-v3 dev EM={_fmt(bd.get('all_effective_correct_rate'))}，P2 无效时间避免="
        f"{_pct(mf.get('invalid_cost_avoidance_rate'))}；同时保留负结果与工程修复。",
        f"5. **规则能否恢复逻辑边界：** 不能作为可靠自主策略；B4-v3 dev/holdout EM="
        f"{_fmt(bd.get('all_effective_correct_rate'))}/{_fmt(bh.get('all_effective_correct_rate'))}，"
        f"接受率={_fmt(bd.get('acceptance_rate'), 3)}/{_fmt(bh.get('acceptance_rate'), 3)}，"
        "歧义未拒绝；Oracle 1 只在真值边界输入下 100%。",
        f"6. **是否已证明小模型前可识别无效候选：** Real-Fit P2 提前拒绝 {fit_counts['rejected']}/{fit_counts['N']}，"
        f"Real-Audit P2 {audit_counts['rejected']}/{audit_counts['N']}，原拒绝槽漏拒 "
        f"{fit_counts['missed_original_rejects']}/{fit_counts['original_rm_rejects']}、"
        f"{audit_counts['missed_original_rejects']}/{audit_counts['original_rm_rejects']}；"
        f"质量 gate={'通过' if gates['PRE_FILTER_QUALITY']['passed'] else '未通过'}，"
        f"成本 gate={'通过' if gates['PRE_FILTER_COST']['passed'] else '未通过'}。"
        "这是离线反事实证据，不是新模型调用。",
        f"7. **CPU 规则经济性：** G 实测 Real-Fit/P2={_fmt(p_fit['worker'].get('median_full_pass_ms'), 2)} ms、"
        f"Real-Audit/P2={_fmt(p_audit['worker'].get('median_full_pass_ms'), 2)} ms；"
        f"75% Incremental={_fmt(mf['cost']['75']['incremental_ms'], 2)}/"
        f"{_fmt(ma['cost']['75']['incremental_ms'], 2)} ms；"
        f"New Partial Margin={_fmt(mf['cost']['75']['new_partial_margin_ms'], 2)}/"
        f"{_fmt(ma['cost']['75']['new_partial_margin_ms'], 2)} ms。"
        "相对原 RM 的增量不等于相对 T/PaddleOCR-VL 正收益；完整 Net Saving=null。",
        f"8. **误拒正确接管：** Real-Fit U 丢失={fit_counts['original_U'] - fit_counts['retained_U']}、"
        f"fixed 丢失={fit_counts['original_fixed'] - fit_counts['retained_fixed']}；"
        f"Real-Audit U 丢失={audit_counts['original_U'] - audit_counts['retained_U']}、"
        f"fixed 丢失={audit_counts['original_fixed'] - audit_counts['retained_fixed']}；"
        "U/fixed 的分母很小，须结合来源 bootstrap 和小样本限制。",
        "9. **哪些仅离线估计：** P0/AllReject/Random/P1/P2 的质量、W_i 成本、Partial Margin、反事实节省和 "
        "Bootstrap 全部是历史离线回放；“真实 CPU 计时”只指新规则像素特征计算。"
        "没有新 OCR、没有官方整页分数、没有实际模型端到端加速。",
        f"10. **是否具备重验 PP-OCRv5_mobile_rec 的实验条件：** "
        + ("离线质量/成本 gates 与证据完整性均通过，具备在**另行授权、新预注册**下做受控重验的条件；"
           "这仍不等于替换通过，也不能把分布差距写消失。"
           if aggregate["worth_model_retest"] else
           "当前不具备；有冻结质量/成本或证据 gate 未过，先修复失败机制，不进入模型重验。"),
        f"11. **下一轮唯一优先方向：** {aggregate['next_priority']}",
        "",
    ]
    if aggregate["worth_model_retest"]:
        out.append(
            f"下一轮最小设计可以是在新的用户授权与预算下，以 PP-OCRv5_mobile_rec 为拟用模型，"
            f"使用冻结的 Z+Adapt {total_slots} 个槽位、Real-Fit/Real-Audit 原划分，P0 Always Pass 与 P2/P* 两臂，"
            f"加 P-AllReject、P-Random 和原 T 对照；最小名义区域调用上限约 {2 * total_slots} 次（{total_slots}×2 臂），"
            "失败/跳过单列。需另批预算；当前新增模型调用仍为 0。预注册验收沿用保留原正确接管≥95%、"
            "fixed 不减、lost/critical_lost 不增、无效时间避免≥25%、75% Incremental>0，并要求独立区域裁判和"
            "官方/独立质量口径另行说明；不因结果改阈值。"
        )
    else:
        out.append(
            "下一轮最小设计应先针对未通过的 Real-Audit 质量/成本 gate 建立新预注册诊断、单机制假设和独立对照，"
            "暂不申请新模型调用；预算和新模型选择留待新授权。"
        )
    out += [
        "",
        "**停止声明：** 本轮工程结束，科学结论保持 HOLD；不修改 main、不合并 PR、不强推、不启动 R011。"
        "本报告不是有效替换声明，也不构成 PaddleOCR-VL 的官方成绩或正经济收益证据。",
    ]
    return "\n".join(out)


def aggregate_consistency(aggregate):
    errors = []
    required = ("schema", "status", "decision", "flags", "base_sha", "measured_sha",
                "freeze", "simulator", "gates", "evidence", "new_model_calls", "new_official_scores")
    for key in required:
        if key not in aggregate:
            errors.append("missing aggregate key: " + key)
    if errors:
        return errors
    freeze = aggregate.get("freeze") or {}
    if aggregate.get("base_sha") != freeze.get("task_base_sha"):
        errors.append("base_sha conflicts with freeze.task_base_sha")
    if aggregate.get("measured_sha") != freeze.get("git_head_sha"):
        errors.append("measured_sha conflicts with freeze.git_head_sha")
    audit_ev = ((aggregate.get("evidence") or {}).get("final_audit") or {})
    if "new_model_calls" in audit_ev and aggregate.get("new_model_calls") != audit_ev.get("new_model_calls"):
        errors.append("new_model_calls conflicts with final audit")
    if "new_official_scores" in audit_ev and aggregate.get("new_official_scores") != audit_ev.get("new_official_scores"):
        errors.append("new_official_scores conflicts with final audit")
    sim = aggregate.get("simulator") or {}
    if "datasets" in sim and "totals" in sim:
        recomputed = dataset_totals(sim["datasets"])
        for key, value in recomputed.items():
            if key == "glyph":
                for gkey, gvalue in value.items():
                    if (sim.get("totals", {}).get("glyph", {}) or {}).get(gkey) != gvalue:
                        errors.append("simulator glyph total conflict: " + gkey)
            elif (sim.get("totals") or {}).get(key) != value:
                errors.append("simulator total conflict: " + key)
    gates = aggregate.get("gates") or {}
    for name in ("SIMULATOR_VALIDITY", "SERIALIZATION_VALIDITY", "BOUNDARY_POLICY",
                 "DISTRIBUTION_ALIGNMENT", "HEURISTIC_ITERATION", "PRE_FILTER_QUALITY",
                 "PRE_FILTER_COST", "EVIDENCE_INTEGRITY"):
        if name not in gates:
            errors.append("missing gate: " + name)
    if all(name in gates for name in ("SIMULATOR_VALIDITY", "SERIALIZATION_VALIDITY",
                                      "BOUNDARY_POLICY", "DISTRIBUTION_ALIGNMENT",
                                      "PRE_FILTER_QUALITY", "PRE_FILTER_COST",
                                      "EVIDENCE_INTEGRITY")):
        flags = set(aggregate.get("flags") or [])
        expected = set()
        expected.add("SIMULATOR_READY" if (gates["SIMULATOR_VALIDITY"].get("passed")
                                            and gates["SERIALIZATION_VALIDITY"].get("passed"))
                     else "SIMULATOR_HOLD")
        for gate_name, flag in (("BOUNDARY_POLICY", "BOUNDARY_POLICY_HOLD"),
                                ("DISTRIBUTION_ALIGNMENT", "DISTRIBUTION_HOLD"),
                                ("PRE_FILTER_QUALITY", "POLICY_HOLD"),
                                ("PRE_FILTER_COST", "COST_HOLD"),
                                ("EVIDENCE_INTEGRITY", "EVIDENCE_HOLD")):
            if not gates[gate_name].get("passed"):
                expected.add(flag)
        if flags != expected:
            errors.append("flags conflict with gates: expected " + repr(sorted(expected))
                          + " got " + repr(sorted(flags)))
    if "stage_commits" in aggregate and aggregate.get("measured_sha"):
        if not any(x.get("sha") == aggregate["measured_sha"] for x in aggregate["stage_commits"]):
            errors.append("stage_commits lacks measured_sha")
    return errors


def publication_checks(aggregate, markdown):
    errors = []
    if not markdown.startswith("# R010 "):
        errors.append("Markdown must start with '# R010 '")
    headings = re.findall(r"^## ([^\n]+)$", markdown, re.M)
    if headings != SECTION_TITLES:
        errors.append("Seven PR_BODY headings mismatch: " + repr(headings))
    if f"\n状态 {aggregate.get('status')}\n" not in markdown:
        errors.append("status line conflicts with aggregate status")
    if aggregate.get("base_sha") not in markdown or aggregate.get("measured_sha") not in markdown:
        errors.append("base or measured SHA not present in Markdown")
    if "〔" in markdown or "提交校验" in markdown:
        errors.append("placeholder or forbidden self-check marker present")
    sections = re.split(r"^## [^\n]+\n", markdown, flags=re.M)[1:]
    if len(sections) != len(SECTION_TITLES) or any(not s.strip() for s in sections):
        errors.append("an empty or missing section")
    try:
        raw = json.dumps(aggregate, ensure_ascii=False, sort_keys=True, indent=2).encode("utf-8")
    except (TypeError, ValueError) as exc:
        errors.append("aggregate not JSON serializable: " + str(exc))
        raw = b""
    body = markdown.encode("utf-8")
    for label, data in (("markdown", body), ("results", raw)):
        if len(data) > 5_000_000 or b"\x00" in data:
            errors.append(label + " size or binary check failed")
        if runtime.public_leak(data.decode("utf-8", errors="replace")):
            errors.append(label + " contains a private path pattern")
        try:
            from scripts.pack_review import SENSITIVE
            if SENSITIVE.search(data):
                errors.append(label + " contains sensitive credential/path pattern")
        except Exception as exc:
            errors.append("publication sensitive scan unavailable: " + str(exc))
    if len(markdown.encode("utf-16-le")) // 2 > 60000:
        errors.append("Markdown exceeds the PR body length limit")
    return {"passed": not errors, "errors": errors,
            "headings": headings, "markdown_sha256": hashlib.sha256(body).hexdigest(),
            "markdown_utf16_units": len(markdown.encode("utf-16-le")) // 2}


def render_markdown(aggregate):
    parts = [document_header(aggregate), render_headline(aggregate), "",
             render_section1(aggregate), "", render_section2(aggregate), "",
             render_section3(aggregate), "", render_section4(aggregate), "",
             render_section5(aggregate), "", render_section6(aggregate), "",
             render_section7(aggregate)]
    return "\n".join(parts).rstrip() + "\n"


def build_report(state_dir=None, receipt_path=None, write=False, out_dir=None):
    aggregate = build_aggregate(state_dir=state_dir, receipt_path=receipt_path)
    errors = aggregate_consistency(aggregate)
    if errors:
        raise ValueError("R010 aggregate consistency failed: " + "; ".join(errors))
    markdown = render_markdown(aggregate)
    checks = publication_checks(aggregate, markdown)
    if not checks["passed"]:
        raise ValueError("R010 report publication checks failed: " + "; ".join(checks["errors"]))
    aggregate["publication_checks"] = checks
    markdown = render_markdown(aggregate)
    checks = publication_checks(aggregate, markdown)
    if not checks["passed"]:
        raise ValueError("R010 report publication checks failed after finalization: "
                         + "; ".join(checks["errors"]))
    aggregate["publication_checks"] = checks
    results_bytes = (json.dumps(aggregate, ensure_ascii=False, sort_keys=True, indent=2)
                     + "\n").encode("utf-8")
    markdown_bytes = markdown.encode("utf-8")
    destination = Path(out_dir or REPORT_DIR)
    if write:
        destination.mkdir(parents=True, exist_ok=True)
        (destination / "results.json").write_bytes(results_bytes)
        (destination / "REVIEW.md").write_bytes(markdown_bytes)
    return {
        "status": aggregate["status"], "decision": aggregate["decision"],
        "flags": aggregate["flags"], "out_dir": str(destination),
        "wrote": bool(write),
        "results_sha256": hashlib.sha256(results_bytes).hexdigest(),
        "review_sha256": hashlib.sha256(markdown_bytes).hexdigest(),
        "entry_count": len(aggregate["simulator"]["datasets"]),
        "publication": checks,
    }
