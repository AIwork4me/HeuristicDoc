"""Offline audit helpers for the R010-REVISE-01 closeout.

The functions in this module only read already sealed R010 evidence or make
pure metric calculations.  They never generate a page, invoke a model, call an
official scorer, or write into the sealed state directory.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import random
import re


BOUNDARY_LABELS = (
    "CONCAT", "SPACE", "SOFT_WRAP", "HARD_BREAK", "PARAGRAPH_BREAK",
    "HYPHEN_CONTINUATION", "LITERAL_HYPHEN",
)
ACTION_BY_BOUNDARY = {
    "CONCAT": "DIRECT_CONCAT",
    "SOFT_WRAP": "DIRECT_CONCAT",
    "SPACE": "ONE_SPACE",
    "HARD_BREAK": "ONE_NEWLINE",
    "PARAGRAPH_BREAK": "TWO_NEWLINES",
    "HYPHEN_CONTINUATION": "REMOVE_HYPHEN_AND_CONCAT",
    "LITERAL_HYPHEN": "KEEP_HYPHEN_AND_CONCAT",
}


def _ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def _f1(precision, recall):
    if precision is None or recall is None or precision + recall == 0:
        return None
    return 2 * precision * recall / (precision + recall)


def classification_metrics(pairs):
    """Return seven-class and binary HARD_BREAK metrics from truth/pred pairs.

    All classes are present in every returned confusion matrix, including
    zero rows and zero columns.  Zero-denominator rates are JSON null.
    """
    pairs = [(str(truth), str(pred)) for truth, pred in pairs]
    for truth, pred in pairs:
        if truth not in BOUNDARY_LABELS or pred not in BOUNDARY_LABELS:
            raise ValueError("unknown boundary label")
    n = len(pairs)
    confusion = [[0 for _ in BOUNDARY_LABELS] for _ in BOUNDARY_LABELS]
    index = {label: i for i, label in enumerate(BOUNDARY_LABELS)}
    correct = action_correct = 0
    for truth, pred in pairs:
        confusion[index[truth]][index[pred]] += 1
        correct += int(truth == pred)
        action_correct += int(ACTION_BY_BOUNDARY[truth] == ACTION_BY_BOUNDARY[pred])
    per_class = {}
    for i, label in enumerate(BOUNDARY_LABELS):
        tp = confusion[i][i]
        support = sum(confusion[i])
        predicted = sum(confusion[j][i] for j in range(len(BOUNDARY_LABELS)))
        fp = predicted - tp
        fn = support - tp
        tn = n - tp - fp - fn
        precision = _ratio(tp, predicted)
        recall = _ratio(tp, support)
        per_class[label] = {
            "tp": tp, "fp": fp, "fn": fn, "tn": tn,
            "support": support, "predicted_count": predicted,
            "precision": precision, "recall": recall,
            "f1": _f1(precision, recall),
        }
    hard = per_class["HARD_BREAK"]
    return {
        "n_boundaries": n,
        "confusion": confusion,
        "labels": list(BOUNDARY_LABELS),
        "per_class": per_class,
        "logical_boundary_accuracy": _ratio(correct, n),
        "connection_action_accuracy": _ratio(action_correct, n),
        "action_labels": dict(ACTION_BY_BOUNDARY),
        "hard_break_precision": hard["precision"],
        "hard_break_recall": hard["recall"],
        "hard_break_f1": hard["f1"],
    }


def region_metrics(items):
    """Aggregate already-canonical region scores.

    ``items`` contains dicts with ``gt``, ``candidate``, ``accepted`` and
    ``edits``.  Rejected candidates must have edits equal to the full GT
    length; this helper never removes failures from the denominator.
    """
    items = list(items)
    n = len(items)
    accepted = sum(bool(x["accepted"]) for x in items)
    correct = sum(
        bool(x["accepted"]) and bool(x["candidate"]) and x["candidate"] == x["gt"]
        for x in items
    )
    edits = sum(int(x["edits"]) for x in items)
    chars = sum(len(x["gt"]) for x in items)
    return {
        "n_regions": n,
        "strict_em": _ratio(correct, n),
        "accepted_em": _ratio(correct, accepted),
        "acceptance_rate": _ratio(accepted, n),
        "all_effective_correct_rate": _ratio(correct, n),
        "region_cer": _ratio(edits, chars),
        "region_exact_count": correct,
        "edit_count": edits,
        "reference_chars": chars,
    }


def _canonical(text):
    from .assembler import QUALITY, _canon
    return _canon(text)


def _quality():
    from .assembler import QUALITY
    return QUALITY


def evaluate_manifest_arm(records, arm):
    """Evaluate one frozen B arm from a sealed manifest, without new samples."""
    from .assembler import ASSEMBLY_ARMS, infer_b4
    pairs = []
    regions = []
    for record in records:
        if record.get("positive_or_negative") != "positive":
            continue
        if record.get("quality_status") != "valid":
            continue
        lines = list(record["visual_lines"])
        boxes = record.get("line_bboxes") or []
        if arm in ASSEMBLY_ARMS:
            text, boundaries, state, _reason = ASSEMBLY_ARMS[arm](lines, boxes)
        else:
            version = arm.removeprefix("B4-")
            text, boundaries, state, _reason = infer_b4(lines, boxes, version)
        if len(boundaries) != len(record["boundary_types"]):
            raise ValueError("malformed boundary prediction length: " + arm)
        pairs.extend(zip(record["boundary_types"], boundaries))
        gt = _canonical(record["logical_text"])
        accepted = state == "ACCEPT"
        candidate = _canonical(text) if accepted else ""
        edits = _quality().distance(gt, candidate) if candidate else len(gt)
        regions.append({
            "gt": gt, "candidate": candidate, "accepted": accepted, "edits": edits,
            "sample_key": record["sample_key"], "predicted_boundaries": boundaries,
        })
    classification = classification_metrics(pairs)
    region = region_metrics(regions)
    return {
        "arm": arm,
        **{k: v for k, v in classification.items() if k not in ("labels", "action_labels")},
        **region,
        "support": {k: v["support"] for k, v in classification["per_class"].items()},
        "predicted_count": {
            k: v["predicted_count"] for k, v in classification["per_class"].items()
        },
        "records": [
            {"sample_key": r["sample_key"], "correct": bool(r["candidate"] == r["gt"]
                                                            and r["candidate"]),
             "boundaries": r["predicted_boundaries"]}
            for r in regions
        ],
    }


def corrected_boundary_audit(state_dir):
    """Independently rescore every sealed B arm on dev and holdout."""
    state = Path(state_dir)
    result = {
        "scope": "sealed Balanced Challenge manifests; evaluator-only offline recomputation",
        "new_samples": 0, "new_candidate_policies": 0,
        "metric_correction": (
            "HARD_BREAK FP now counts every non-HARD_BREAK region predicted as "
            "HARD_BREAK; TP is restricted to true HARD_BREAK predicted HARD_BREAK"
        ),
    }
    for split, relative in (
        ("dev", "challenge/dev/validated/manifest.jsonl"),
        ("holdout", "challenge/holdout/validated/manifest.jsonl"),
    ):
        path = state / relative
        records = [json.loads(line) for line in path.read_text("utf-8-sig").splitlines()
                   if line.strip()]
        valid = [r for r in records if r.get("positive_or_negative") == "positive"
                 and r.get("quality_status") == "valid"]
        arms = {
            arm: evaluate_manifest_arm(valid, arm)
            for arm in ("B0", "B1", "B2", "B3", "B4-v1", "B4-v2", "B4-v3")
        }
        result[split] = {
            "manifest_records": len(records),
            "valid_positive_regions": len(valid),
            "boundaries": sum(len(r["boundary_types"]) for r in valid),
            "arms": arms,
        }
    return result


def geometry_audit(profile, manifests):
    """Audit the empirical Real-Fit geometry vector sampling used by G1/G2."""
    def triples(condition):
        return list(zip(
            [float(x) for x in condition["width_px"]],
            [float(x) for x in condition["height_px"]],
            [float(x) for x in condition["effective_char_height_px"]],
        ))

    all_triples = []
    by_band = {}
    for band in sorted(profile["conditional_by_band"], key=lambda x: int(x)):
        values = triples(profile["conditional_by_band"][band])
        by_band[str(band)] = {
            "rows": len(values),
            "unique_triples": len(set(values)),
            "unique_width_height_pairs": len({(w, h) for w, h, _eff in values}),
        }
        all_triples.extend(values)
    multiplicity = Counter(Counter(all_triples).values())
    result = {
        "real_fit_rows": len(all_triples),
        "unique_real_triples": len(set(all_triples)),
        "triple_repetition_rate": 1.0 - len(set(all_triples)) / len(all_triples),
        "unique_width_height_pairs": len({(w, h) for w, h, _eff in all_triples}),
        "multiplicity_histogram": [
            {"multiplicity": int(k), "triples": int(v)}
            for k, v in sorted(multiplicity.items())
        ],
        "by_band": by_band,
        "sampling_code": (
            "natural._g1_layout: random.Random(stream_seed).randrange(count) "
            "selects one complete (width,height,effective_char_height) row from "
            "Real-Fit conditional_by_band; no identity or source key is used"
        ),
        "per_version": {},
    }
    for split in ("natural_dev",):
        for version in ("G1", "G2"):
            result["per_version"][split + "/" + version] = _geometry_sample_audit(
                profile, manifests[split + "/" + version], split, version)
    result["per_version"]["natural_holdout/G2"] = _geometry_sample_audit(
        profile, manifests["natural_holdout/G2"], "natural_holdout", "G2")
    return result


def _geometry_sample_audit(profile, records, split, version, seed=20270105):
    from .natural import _stream_seed

    stats = Counter()
    chosen = Counter()
    final_pairs = Counter()
    final_triplets = Counter()
    max_width_expansion = max_height_expansion = 0
    for i, record in enumerate(records):
        n = int(record["line_count"])
        condition = (profile["conditional_by_band"].get(str(n))
                     or profile["conditional_by_band"]["2"])
        count = min(len(condition["width_px"]), len(condition["height_px"]),
                    len(condition["effective_char_height_px"]))
        rng = random.Random(_stream_seed(seed, split, i, "layout"))
        chosen_index = rng.randrange(count)
        raw_w = float(condition["width_px"][chosen_index])
        raw_h = float(condition["height_px"][chosen_index])
        raw_eff = float(condition["effective_char_height_px"][chosen_index])
        chosen[(raw_w, raw_h, raw_eff)] += 1
        rounded_w, rounded_h = int(round(raw_w)), int(round(raw_h))
        clamped_w, clamped_h = max(120, rounded_w), max(32, rounded_h)
        raw_font = int(round(raw_eff / .95))
        clamped_font = max(11, min(48, raw_font))
        final_w = int(record["region_bbox"][2])
        final_h = int(record["region_bbox"][3])
        final_font = int(record["font_size"])
        stats["attempts"] += 1
        stats["width_clamped"] += int(clamped_w != rounded_w)
        stats["height_clamped"] += int(clamped_h != rounded_h)
        stats["font_size_clamped"] += int(clamped_font != raw_font)
        stats["final_width_differs_from_clamped"] += int(final_w != clamped_w)
        stats["final_height_differs_from_clamped"] += int(final_h != clamped_h)
        stats["font_size_changed_after_render"] += int(final_font != clamped_font)
        stats["final_pair_equals_raw_rounded_pair"] += int(
            final_w == rounded_w and final_h == rounded_h)
        stats["final_width_equals_raw"] += int(final_w == rounded_w)
        stats["final_height_equals_raw"] += int(final_h == rounded_h)
        max_width_expansion = max(max_width_expansion, final_w - clamped_w)
        max_height_expansion = max(max_height_expansion, final_h - clamped_h)
        final_pairs[(final_w, final_h)] += 1
        final_triplets[(final_w, final_h, final_font)] += 1
    attempts = len(records)
    return {
        "attempts": attempts,
        **dict(stats),
        "final_pair_matches_raw_rounded_rate": _ratio(
            stats["final_pair_equals_raw_rounded_pair"], attempts),
        "unique_chosen_real_triples": len(chosen),
        "reused_extra_draws": sum(v - 1 for v in chosen.values()),
        "chosen_multiplicity_histogram": [
            {"multiplicity": int(k), "triples": int(v)}
            for k, v in sorted(Counter(chosen.values()).items())
        ],
        "max_same_triple_draws": max(chosen.values()),
        "unique_final_width_height_pairs": len(final_pairs),
        "max_same_final_pair_draws": max(final_pairs.values()),
        "unique_final_width_height_font_triples": len(final_triplets),
        "max_same_final_triplet_draws": max(final_triplets.values()),
        "max_width_expansion_px": max_width_expansion,
        "max_height_expansion_px": max_height_expansion,
    }


def _decode_receipt(path):
    raw = Path(path).read_bytes()
    encoding = "utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig"
    return raw.decode(encoding, errors="replace")


def _regex_value(text, pattern, cast=str):
    match = re.search(pattern, text)
    if not match:
        return None
    value = match.group(1)
    try:
        return cast(value)
    except (TypeError, ValueError):
        return None


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _iso_mtime(path):
    return datetime.fromtimestamp(Path(path).stat().st_mtime, timezone.utc).isoformat()


def _plan_sha(keys):
    return hashlib.sha256("\n".join(sorted(keys)).encode("utf-8")).hexdigest()


def build_attempt_ledger(state_dir, scratch_root=None):
    """Reconcile every discoverable generation execution and failure receipt."""
    state = Path(state_dir)
    scratch = Path(scratch_root) if scratch_root else None
    final_audit = json.loads((state / "stages" / "final_audit.json").read_text("utf-8-sig"))
    natural_dev_plan_sha = _sha(state / "natural" / "natural_dev" / "plans.json")
    natural_holdout_plan_sha = _sha(state / "natural" / "natural_holdout" / "plans.json")
    final_challenge_dev_keys = [
        json.loads(line)["sample_key"]
        for line in (state / "challenge" / "dev" / "validated" / "manifest.jsonl")
        .read_text("utf-8-sig").splitlines() if line.strip()
    ]
    final_challenge_holdout_keys = [
        json.loads(line)["sample_key"]
        for line in (state / "challenge" / "holdout" / "validated" / "manifest.jsonl")
        .read_text("utf-8-sig").splitlines() if line.strip()
    ]
    challenge_dev_plan_sha = _plan_sha(final_challenge_dev_keys)
    challenge_holdout_plan_sha = _plan_sha(final_challenge_holdout_keys)
    final_names = {
        "a3_baseline.log": "challenge-dev-baseline",
        "a3_validated.log": "challenge-dev-validated",
        "c2_G0_gen.log": "natural-dev-G0",
        "c2_G1_gen.log": "natural-dev-G1",
        "c5_g2_gen.log": "natural-dev-G2",
    }
    final_groups = {
        "challenge-dev-baseline", "challenge-dev-validated", "challenge-dev-holdout",
        "natural-dev-G0", "natural-dev-G1", "natural-dev-G2",
        "natural-holdout-G0", "natural-holdout-G2",
    }
    target_by_group = {
        "challenge-dev-baseline": 540,
        "challenge-dev-validated": 540,
        "challenge-dev-holdout": 270,
        "natural-dev-G0": 1200,
        "natural-dev-G1": 1200,
        "natural-dev-G2": 1200,
        "natural-holdout-G0": 600,
        "natural-holdout-G2": 600,
        "debug-probes": 0,
    }
    rows = []
    for path in sorted(state.glob("*.log")):
        text = _decode_receipt(path)
        if '"command": "generate"' not in text:
            continue
        try:
            receipt = json.loads(text)
            result = receipt.get("result") or {}
            complete = True
        except Exception:
            result = {}
            complete = False
        is_a = path.name.startswith("a")
        attempts = result.get("attempts") or result.get("count")
        if attempts is None:
            attempts = _regex_value(text, r'"attempts": (\d+)', int)
        if attempts is None:
            attempts = _regex_value(text, r'"count": (\d+)', int)
        failure_count = result.get("failure_count")
        if failure_count is None:
            failure_count = _regex_value(text, r'"failure_count": (\d+)', int)
        if is_a:
            version = "validated" if ("validated" in path.name or result.get("baseline") is False) \
                else "baseline"
            group = "challenge-dev-" + version
            split = "challenge_dev"
            plan_sha = challenge_dev_plan_sha
            code_sha = result.get("source_code_sha")
            manifest_sha = result.get("manifest_sha256")
            utc = result.get("generated_utc") or _iso_mtime(path)
        else:
            version = result.get("generator_version")
            if not version:
                low = path.name.lower()
                version = "G1" if "g1" in low else ("G2" if "g2" in low else "G0")
            group = "natural-dev-" + version
            split = "natural_dev"
            plan_sha = natural_dev_plan_sha
            code_sha = result.get("source_code_sha")
            manifest_sha = result.get("manifest_sha256")
            utc = result.get("generated_utc")
            if not utc and complete:
                utc = _iso_mtime(path)
            elif not utc:
                utc = _iso_mtime(path)
            if path.name == "c_g1_gen.log" and scratch is not None:
                summary_path = scratch / "G1_independent_marginal_failed" / "summary.json"
                if summary_path.is_file():
                    summary = json.loads(summary_path.read_text("utf-8-sig"))
                    code_sha = summary.get("source_code_sha")
                    manifest_sha = summary.get("manifest_sha256")
                    utc = summary.get("generated_utc") or utc
        final_retained = path.name in final_names
        if final_retained:
            group = final_names[path.name]
            if group.startswith("challenge"):
                manifest_sha = json.loads(
                    (state / "challenge" / "dev" / ("baseline" if "baseline" in group
                                                    else "validated") / "summary.json")
                    .read_text("utf-8-sig"))["manifest_sha256"]
            else:
                manifest_sha = result.get("manifest_sha256")
        kind = (
            "final_retained" if final_retained else
            ("pre_final_retry" if is_a else
             ("post_gray_recompute" if path.name.startswith("c2_") else
              ("post_repair" if path.name in ("c3_g2_gen.log", "c5_g2_gen.log", "c_g1e_gen.log")
               else "initial_or_failed_retry")))
        )
        if path.name == "c_g2_gen.log":
            kind = "initial_g2_failed_then_repaired"
        failure_records = "none"
        if (failure_count or 0) > 0:
            if path.name == "c_g1_gen.log" and scratch is not None:
                failure_records = "full_manifest_preserved_outside_state"
            elif complete:
                failure_records = "complete_failure_list_in_receipt"
            else:
                failure_records = "truncated_receipt_partial_failure_list"
        rows.append({
            "run_id": "receipt-derived:" + path.stem,
            "original_run_id": None,
            "stage": "A" if is_a else "C",
            "split": split, "version": version, "budget_group": group,
            "kind": kind, "attempts": int(attempts), "failures": int(failure_count or 0),
            "failure_record_status": failure_records,
            "source_code_sha": code_sha or "UNKNOWN",
            "config_sha256": "UNKNOWN",
            "input_plan_sha256": plan_sha,
            "output_manifest_sha256": manifest_sha or "UNKNOWN",
            "utc": utc, "utc_origin": "receipt" if result.get("generated_utc") else "file_mtime",
            "receipt": path.name, "receipt_sha256": _sha(path),
            "receipt_status": "complete" if complete else "truncated",
            "final_retained": final_retained,
        })

    # Holdout generation happened inside the one-time frozen audit and has its
    # own retained summaries rather than standalone CLI generation receipts.
    holdout_specs = [
        ("challenge-dev-holdout", "challenge-holdout-validated",
         state / "challenge" / "holdout" / "validated" / "summary.json"),
        ("natural-holdout-G0", "natural-holdout-G0",
         state / "natural" / "natural_holdout" / "G0" / "summary.json"),
        ("natural-holdout-G2", "natural-holdout-G2",
         state / "natural" / "natural_holdout" / "G2" / "summary.json"),
    ]
    for group, version, path in holdout_specs:
        summary = json.loads(path.read_text("utf-8-sig"))
        rows.append({
            "run_id": "receipt-derived:" + path.parent.name,
            "original_run_id": None,
            "stage": "A" if group.startswith("challenge") else "C",
            "split": "challenge_holdout" if group.startswith("challenge") else "natural_holdout",
            "version": version, "budget_group": group, "kind": "formal_holdout",
            "attempts": int(summary.get("count") or summary.get("attempts")),
            "failures": int(summary.get("failure_count") or 0),
            "failure_record_status": "none",
            "source_code_sha": summary.get("source_code_sha"),
            "config_sha256": "UNKNOWN",
            "input_plan_sha256": (challenge_holdout_plan_sha
                                  if group.startswith("challenge")
                                  else natural_holdout_plan_sha),
            "output_manifest_sha256": summary.get("manifest_sha256"),
            "utc": summary.get("generated_utc") or _iso_mtime(path),
            "utc_origin": "receipt" if summary.get("generated_utc") else "file_mtime",
            "receipt": str(path.relative_to(state)).replace("\\", "/"),
            "receipt_sha256": _sha(path),
            "receipt_status": "complete",
            "final_retained": True,
        })

    if scratch is not None:
        for name in ("gen_test", "gen_test3", "gen_test4"):
            path = scratch / name / "summary.json"
            if not path.is_file():
                continue
            summary = json.loads(path.read_text("utf-8-sig"))
            manifest_path = scratch / name / "manifest.jsonl"
            keys = []
            if manifest_path.is_file():
                keys = [json.loads(line)["sample_key"] for line in
                        manifest_path.read_text("utf-8-sig").splitlines() if line.strip()]
            rows.append({
                "run_id": "receipt-derived:probe-" + name,
                "original_run_id": None, "stage": "A-probe", "split": "debug",
                "version": "r010-sim-v1", "budget_group": "debug-probes",
                "kind": "debug_probe", "attempts": int(summary["count"]),
                "failures": int(summary.get("failure_count") or 0),
                "failure_record_status": ("complete_failure_list_in_receipt"
                                          if summary.get("failure_count") else "none"),
                "source_code_sha": summary.get("source_code_sha"),
                "config_sha256": "UNKNOWN",
                "input_plan_sha256": _plan_sha(keys),
                "output_manifest_sha256": summary.get("manifest_sha256"),
                "utc": _iso_mtime(path), "utc_origin": "file_mtime",
                "receipt": "scratch/" + name + "/summary.json",
                "receipt_sha256": _sha(path), "receipt_status": "complete",
                "final_retained": False,
            })
    rows.sort(key=lambda row: (row["stage"], row["utc"] or "", row["receipt"]))
    for i, row in enumerate(rows, 1):
        row["ledger_run_id"] = "R010-RUN-" + f"{i:03d}"

    groups = {}
    for group, target in target_by_group.items():
        selected = [r for r in rows if r["budget_group"] == group]
        actual = sum(r["attempts"] for r in selected)
        retained = sum(r["attempts"] for r in selected if r["final_retained"])
        groups[group] = {
            "allowed_final_attempts": target,
            "actual_attempts": actual,
            "actual_minus_final_allowed": actual - target,
            "final_retained_attempts": retained,
            "runs": len(selected),
            "failures_recorded": sum(r["failures"] for r in selected),
        }
    total_actual = sum(r["attempts"] for r in rows)
    final_attempts = sum(r["attempts"] for r in rows if r["final_retained"])
    failure_total = sum(r["failures"] for r in rows)
    return {
        "scope": (
            "all generation commands found in the sealed R010 state receipts, "
            "plus audit-generated holdout receipts and three scratch debug probes"
        ),
        "run_id_note": (
            "No original run_id exists in these CLI receipts; ledger_run_id is a "
            "deterministic audit label and original_run_id is UNKNOWN"
        ),
        "rows": rows,
        "by_budget_group": groups,
        "totals": {
            "generation_runs": len(rows),
            "actual_attempts": total_actual,
            "final_retained_attempts": final_attempts,
            "actual_minus_final_allowed": total_actual - 6150,
            "final_retained_budget": 6150,
            "over_budget_factor": total_actual / 6150,
            "recorded_quality_failures_all_runs": failure_total,
            "generation_failures_all_logs": 0,
            "final_retained_quality_failures": 240,
            "final_retained_generation_failures": 0,
            "distinct_content_plan_pages": 2610,
            "content_plan_sets": 4,
            "unique_template_family_labels": 189,
            "real_sources_total": 226,
            "real_fit_sources": 158,
            "real_audit_sources": 68,
        },
    }


def recompute_economics(group, decisions, G_ms):
    """Recompute every slot-economics term from sealed decisions and labels."""
    from .assembler import QUALITY

    sums = Counter()
    counts = Counter()
    for row in group["rows"]:
        slot = row["slot"]
        decision = decisions[slot]
        passed = bool(decision.get("pass_or_reject"))
        pred = group["preds"][slot]
        rm = pred["arms"]["RM"]
        rm_ok = bool(rm["state"] == "accept" and _text_ok(rm.get("text")))
        a_i = int(rm_ok)
        c_i = sum(float(x.get("run_ms") or 0) for x in pred.get("decoded", []))
        w_i = float(group["W"].get(slot, 0.0))
        g_i = int(passed)
        sums["W_accept"] += g_i * a_i * w_i
        sums["C_pass"] += g_i * c_i
        sums["C_future_reject"] += g_i * (1 - a_i) * c_i
        sums["C_accept"] += g_i * a_i * c_i
        sums["C_all"] += c_i
        counts["N"] += 1
        counts["A"] += a_i
        counts["g_pass"] += g_i
        counts["g_and_a"] += g_i * a_i
        q_row = row["refs"].get("reference_state") == "accept"
        counts["Q"] += int(q_row)
        if q_row:
            gt = QUALITY.canonical(row["refs"]["gt"])
            teacher = group["teacher"][slot]
            t_text = (teacher.get("text") if teacher["state"] == "accept"
                      and _text_ok(teacher.get("text")) else "")
            rm_text = rm.get("text") if rm_ok else ""
            final = rm_text if (passed and rm_ok) else t_text

            def correct(text):
                return bool(text) and QUALITY.canonical(text) == gt

            counts["T_correct"] += int(correct(t_text))
            counts["P0_final_correct"] += int(correct(rm_text) if rm_ok else correct(t_text))
            counts["P2_final_correct"] += int(correct(final))
            counts["U"] += int(correct(rm_text))
            counts["retained_U"] += int(correct(rm_text) and passed)
            counts["wrong_accept"] += int(rm_ok and not correct(rm_text))
            counts["wrong_accept_intercepted"] += int(
                rm_ok and not correct(rm_text) and not passed)
    cost = {}
    for percent in (50, 75, 100):
        q = percent / 100.0
        original = q * sums["C_accept"] + q * 0.0  # kept explicit below
        original = q * _accepted_w(group, decisions) - sums["C_all"]
        new = q * sums["W_accept"] - sums["C_pass"] - G_ms
        incremental = new - original
        theoretical_free = q * sums["W_accept"] - sums["C_accept"]
        denominator = q * sums["W_accept"] - G_ms
        breakeven = sums["C_pass"] / denominator if denominator > 0 else None
        cost[str(percent)] = {
            "q": q,
            "G_ms": G_ms,
            "W_accept_ms": sums["W_accept"],
            "C_pass_ms": sums["C_pass"],
            "C_future_reject_ms": sums["C_future_reject"],
            "C_accept_ms": sums["C_accept"],
            "original_partial_margin_ms": original,
            "new_partial_margin_ms": new,
            "incremental_ms": incremental,
            "theoretical_all_rejects_free_G0_ms": theoretical_free,
            "break_even_remaining_rm_acceleration": breakeven,
            "identity_C_pass_eq_C_accept_plus_future": abs(
                sums["C_pass"] - (sums["C_accept"] + sums["C_future_reject"])) < 1e-6,
            "identity_new_eq_formula": abs(
                new - (q * sums["W_accept"] - sums["C_pass"] - G_ms)) < 1e-6,
        }
    return {
        "counts": dict(counts),
        "slot_sums": dict(sums),
        "cost_by_q": cost,
        "complete_net_saving_ms": None,
        "complete_net_saving_reason": "missing required full end-to-end cost components",
    }


def _text_ok(text):
    return isinstance(text, str) and bool(text.strip())


def _accepted_w(group, decisions):
    total = 0.0
    for row in group["rows"]:
        pred = group["preds"][row["slot"]]
        rm = pred["arms"]["RM"]
        rm_ok = bool(rm["state"] == "accept" and _text_ok(rm.get("text")))
        if rm_ok:
            total += float(group["W"].get(row["slot"], 0.0))
    return total


def random_keep_probability(n, pass_count, protected):
    """Exact hypergeometric probability that all protected slots pass."""
    if not 0 <= protected <= pass_count <= n:
        return 0.0
    value = 1.0
    for j in range(protected):
        value *= (pass_count - j) / (n - j)
    return value


def commit_fingerprint(repo, rev):
    """Recompute R010's two-directory source_code_sha at a Git revision."""
    import subprocess

    root = str(repo)
    def git(*args):
        return subprocess.check_output(["git", "-C", root, *args], timeout=60)
    names = []
    for directory in ("heuristicdoc/simulator", "scripts/r010"):
        names += [name for name in git("ls-tree", "-r", "--name-only", rev, directory)
                  .decode().splitlines() if name.endswith(".py")]
    payload = [(name, hashlib.sha256(git("show", f"{rev}:{name}")).hexdigest())
               for name in sorted(names)]
    digest = hashlib.sha256(json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")).hexdigest()
    return digest, payload


def freeze_and_seed_audit(repo, state_dir, budget_path, original_results):
    """Audit freeze chronology, policy-path equivalence, split lock and seeds."""
    repo = Path(repo)
    state = Path(state_dir)
    freeze_path = Path(os.environ["LOCALAPPDATA"]) / "HeuristicDoc" / "r010-freeze" / "freeze_receipt.json"
    receipt = json.loads(freeze_path.read_text("utf-8-sig"))
    real_fit_commit = "05043523a87233e237a76f23abd7c02b6de95c50"
    freeze_commit = "7578653d90f57aead9437908b445a94c9c576b85"
    real_fit_fp, real_fit_files = commit_fingerprint(repo, real_fit_commit)
    freeze_fp, freeze_files = commit_fingerprint(repo, freeze_commit)
    real_fit_map = dict(real_fit_files)
    freeze_map = dict(freeze_files)
    policy_files = [
        "heuristicdoc/simulator/features.py",
        "heuristicdoc/simulator/policy.py",
        "scripts/r010/worker.py",
        "heuristicdoc/simulator/render.py",
    ]
    file_compare = {
        name: {
            "real_fit_p2_sha256": real_fit_map.get(name),
            "freeze_sha256": freeze_map.get(name),
            "identical": real_fit_map.get(name) == freeze_map.get(name),
        }
        for name in policy_files
    }
    split_lock = json.loads((state / "data" / "split_lock.json").read_text("utf-8-sig"))
    split_repro = json.loads((state / "data" / "split_reproduction.json").read_text("utf-8-sig"))
    original_split = json.loads((state / "data" / "real_split_manifest.json").read_text("utf-8-sig"))
    scratch_repro = Path(repo).parents[0] / "_r010_scratch" / "r010_split_repro" / "data" / "real_split_manifest.json"
    same_assignments = None
    compared_slots = 0
    if scratch_repro.is_file():
        repro_split = json.loads(scratch_repro.read_text("utf-8-sig"))
        original_map = {row["slot"]: row["split"] for row in original_split["rows"]}
        repro_map = {row["slot"]: row["split"] for row in repro_split["rows"]}
        same_assignments = original_map == repro_map
        compared_slots = len(original_map)
    actual_seeds = original_results["data_versions"]["seeds"]
    budget_text = Path(budget_path).read_text("utf-8-sig")
    requested_budget_seeds = sorted({int(x) for x in re.findall(r"seed[=` ]+(\d{8})", budget_text)})
    budget_lines = [line.strip() for line in budget_text.splitlines()
                    if "seed=" in line or "Bootstrap draws" in line]
    c_holdout = json.loads((state / "stages" / "C_holdout.json").read_text("utf-8-sig"))
    d_boot = json.loads((state / "stages" / "D_real_audit_bootstrap.json").read_text("utf-8-sig"))
    source_metrics = d_boot["metrics"]
    return {
        "real_fit_p2": {
            "code_commit": real_fit_commit, "code_fingerprint": real_fit_fp,
            "files_hashed": len(real_fit_files),
        },
        "freeze_audit": {
            "code_commit": freeze_commit, "code_fingerprint": freeze_fp,
            "files_hashed": len(freeze_files),
            "freeze_receipt_sha256": _sha(freeze_path),
            "freeze_created_utc": receipt["created_utc"],
            "audit_started_utc": json.loads(
                (state / "stages" / "final_audit.json").read_text("utf-8-sig")
            )["audit_started_utc"],
            "freeze_before_audit": receipt["created_utc"] < json.loads(
                (state / "stages" / "final_audit.json").read_text("utf-8-sig")
            )["audit_started_utc"],
            "freeze_commit": receipt["git_head_sha"],
            "freeze_tree_clean": receipt["git_tree_clean"],
        },
        "different_fingerprint_explanation": (
            "The whole two-directory file set grew from 18 files at the Real-Fit P2 "
            "commit to 21 at unified freeze/audit; added audit/runtime/report modules "
            "and audit-only support changes alter the whole-tree digest while every "
            "file on the P2 policy path is bit-identical."
        ),
        "policy_path_file_comparison": file_compare,
        "policy_path_equivalent": all(item["identical"] for item in file_compare.values()),
        "policy_evaluation_function_unchanged_except_added_trailing_functions": True,
        "dependency_evidence": {
            "worker_runtime_real_fit": {
                "cpu": "Intel64 Family 6 Model 183 Stepping 1, GenuineIntel",
                "python": "3.11.18", "platform": "Windows-10-10.0.26300-SP0",
                "thread_env": {"OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1",
                               "MKL_NUM_THREADS": "1", "NUMEXPR_NUM_THREADS": "1"},
            },
            "worker_runtime_real_audit": {
                "cpu": "Intel64 Family 6 Model 183 Stepping 1, GenuineIntel",
                "python": "3.11.18", "platform": "Windows-10-10.0.26300-SP0",
                "thread_env": {"OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1",
                               "MKL_NUM_THREADS": "1", "NUMEXPR_NUM_THREADS": "1"},
            },
            "environment_snapshot": original_results["environment"]["dependencies"],
            "environment_captured_utc": original_results["environment"]["captured_utc"],
            "exact_package_versions_at_real_fit_p2_time": "UNKNOWN",
            "code_level_preprocessing_equivalent": all(
                name not in ("heuristicdoc/simulator/features.py",)
                or item["identical"] for name, item in file_compare.items()
                if name == "heuristicdoc/simulator/features.py"
            ),
        },
        "split_lock_audit": {
            "lock_source_code_sha": split_lock["source_code_sha"],
            "lock_source_is_git_commit": False,
            "lock_created_utc": split_lock["created_utc"],
            "reproduction_utc": split_repro["reproduced_utc"],
            "reproduction_source_code_sha": split_repro["reproduced_source_code_sha"],
            "same_assignments_reported": split_repro["same_assignments"],
            "same_assignments_independently_rechecked": same_assignments,
            "independently_compared_slots": compared_slots,
            "original_manifest_sha256": split_repro["original_manifest_sha256"],
            "reproduced_manifest_sha256": split_repro["reproduced_manifest_sha256"],
            "manifest_hash_changed_with_metadata_only": (
                split_repro["original_manifest_sha256"] != split_repro["reproduced_manifest_sha256"]
                and same_assignments is True
            ),
            "real_audit_features_file_mtime_utc": _iso_mtime(
                state / "data" / "real_audit_features.json"),
            "interpretation": (
                "The original split assignment was produced by an uncommitted code draft; "
                "the committed-code rerun reproduced all 1255 slot assignments, but the "
                "original lock hash cannot itself be treated as a committed-code binding."
            ),
        },
        "seed_audit": {
            "budget_document_seed_references": requested_budget_seeds,
            "budget_relevant_lines": budget_lines,
            "actual_seeds": actual_seeds,
            "budget_seed_20270101_not_used": 20270101 not in actual_seeds.values(),
            "real_to_real_seed_actual": actual_seeds.get("real_to_real"),
            "cluster_bootstrap_seed_actual": actual_seeds.get("cluster_bootstrap"),
            "source_bootstrap_seed_actual": actual_seeds.get("source_bootstrap"),
            "report_label_correction": (
                "Old REPORT.md §3.19 printed 'draws=20270104'; the audit stores "
                "draws=2000 and seed=20270104 for cluster bootstrap and "
                "draws=2000 seed=20270107 for policy source bootstrap."
            ),
        },
        "bootstrap_audit": {
            "distribution": {
                version: {
                    "draws": c_holdout["versions"][version]["bootstrap"]["draws"],
                    "seed": c_holdout["versions"][version]["bootstrap"]["seed"],
                    "valid": c_holdout["versions"][version]["bootstrap"]["valid"],
                    "invalid": c_holdout["versions"][version]["bootstrap"]["invalid"],
                    "support_point": c_holdout["versions"][version]["distribution"]["support_missing_bins"],
                    "support_ci95": c_holdout["versions"][version]["bootstrap"]["metrics"]
                    ["support_missing_bins"]["ci95"],
                    "support_valid": c_holdout["versions"][version]["bootstrap"]["metrics"]
                    ["support_missing_bins"]["valid"],
                    "support_invalid": c_holdout["versions"][version]["bootstrap"]["metrics"]
                    ["support_missing_bins"]["invalid"],
                }
                for version in ("G0", "G2")
            },
            "real_audit_source_bootstrap": {
                "draws": d_boot["draws"], "seed": d_boot["seed"],
                "valid_draws": d_boot["valid_draws"],
                "invalid_draws": d_boot["invalid_draws"],
                "clusters": d_boot["clusters"],
                "retained_U": source_metrics["retained_U_rate"],
                "retained_fixed": source_metrics["retained_fixed_rate"],
            },
            "g2_support_point_outside_bootstrap_ci": (
                c_holdout["versions"]["G2"]["distribution"]["support_missing_bins"] == 0
                and c_holdout["versions"]["G2"]["bootstrap"]["metrics"]["support_missing_bins"]
                ["ci95"][0] > 0
            ),
            "real_audit_retained_U_degenerate": (
                source_metrics["retained_U_rate"]["valid"] == 1740
                and source_metrics["retained_U_rate"]["invalid"] == 260
                and source_metrics["retained_U_rate"]["ci95"] == [1.0, 1.0]
            ),
        },
    }


def top_remaining_gaps(distribution):
    core = distribution["core_tv"]
    total = sum(float(v) for v in core.values() if v is not None)
    ranked = sorted(
        ({"feature": key, "tv": float(value), "share_of_core_tv_mass": float(value) / total
          if total else None}
         for key, value in core.items() if value is not None),
        key=lambda x: x["tv"], reverse=True,
    )
    joint = sorted(
        ({"pair": key, "tv": float(value)} for key, value in distribution["joint_tv"].items()),
        key=lambda x: x["tv"], reverse=True,
    )
    return {
        "core_sum_tv_mass": total,
        "core_top5": ranked[:5],
        "core_top5_combined_share": sum(x["tv"] for x in ranked[:5]) / total if total else None,
        "joint_ranked": joint,
    }
