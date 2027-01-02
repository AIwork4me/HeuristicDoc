"""Deterministic paired evaluation of policies on fixed candidate sets."""
from __future__ import annotations

from collections import defaultdict
import time

from .metrics import aggregate_page_metrics, evaluate_page
from .observations import anonymize, map_truth, stable_seed
from .schema import validate_policy_output


def _mapped_columns(record, mapping):
    return {
        mapping["original_to_anon"][rid]: column
        for rid, column in (record.get("column_by_region") or {}).items()
        if column is not None and rid in mapping["original_to_anon"]
    }


def _mapped_groups(record, mapping):
    return [
        [mapping["original_to_anon"].get(rid, rid) for rid in group]
        for group in (record.get("equivalence_groups") or [])
    ]


def _run_policy(policy, observation):
    try:
        output = validate_policy_output(policy(observation), observation)
        return output, True, None
    except Exception as exc:
        return [], False, type(exc).__name__ + ": " + str(exc)[:220]


def score_records(policy, records, world, *, seed=20270116, slice_fields=(),
                  include_predictions=False):
    """Evaluate one policy on in-memory synthetic/L1 cases with paired keys."""
    rows = []
    for record in records:
        key = str(record["sample_key"])
        start = time.perf_counter_ns()
        observation, mapping = anonymize(
            record, world, permutation_seed=stable_seed(seed, world, key))
        output, valid, error = _run_policy(policy, observation)
        elapsed_ms = (time.perf_counter_ns() - start) / 1e6
        truth = map_truth(record["gt_order"], mapping["original_to_anon"])
        page = evaluate_page(
            output, truth, valid=valid,
            equivalence_groups=_mapped_groups(record, mapping),
            column_by_id=_mapped_columns(record, mapping),
        )
        row = {
            "page_key": key, "source": str(record.get("source", record.get("sample_key"))),
            "layer": record.get("layer", "synthetic"), "world": world,
            "valid": valid, "error": error, "cpu_ms": elapsed_ms,
            **page,
            "candidate_count": len(record["candidate_regions"]),
        }
        if include_predictions:
            # Private development evidence only. Synthetic records are public
            # by construction; real callers keep this disabled unless the
            # private state is the destination.
            reverse = {value: key for key, value in mapping["original_to_anon"].items()}
            row["prediction"] = ([reverse[token] for token in output]
                                 if valid else [])
            row["gt_order"] = list(record["gt_order"])
            row["template_family"] = record.get("template_family")
        for field in slice_fields:
            row["slice_" + field] = record.get(field)
        rows.append(row)
    return rows


def score_l2(policy, cases, world, *, seed=20270116, teacher=False):
    """Evaluate T or a policy on L2 cases with a fixed geometric GT mapping."""
    rows = []
    for case in cases:
        key = str(case["sample_key"])
        start = time.perf_counter_ns()
        observation, mapping = anonymize(
            case, world, permutation_seed=stable_seed(seed, world, key))
        if teacher:
            raw_order = list(case["raw_t_order"])
            candidate_ids = {str(region["id"]) for region in case["candidate_regions"]}
            output_candidate_ids = list(raw_order)
            # T is defined on original candidate ids; map through the same
            # anonymous observation only for identity validation.
            valid = (len(output_candidate_ids) == len(candidate_ids)
                     and set(output_candidate_ids) == candidate_ids)
            accepted_anon = [mapping["original_to_anon"][rid] for rid in output_candidate_ids]
            error = None
        else:
            accepted_anon, valid, error = _run_policy(policy, observation)
            reverse = {value: key for key, value in mapping["original_to_anon"].items()}
            output_candidate_ids = [reverse[token] for token in accepted_anon]
        mapped_pred = [
            case["candidate_to_gt"][rid] for rid in output_candidate_ids
            if rid in case["candidate_to_gt"]
        ]
        expected = list(case["gt_order"])
        # Filtering unmatched candidates is explicit partial-match evaluation;
        # full-page strict EM is forced to zero unless the one-to-one candidate
        # and orderable GT sets are complete.
        partial = len(mapped_pred) != len(output_candidate_ids) or bool(case["unmatched_gt"])
        page = evaluate_page(mapped_pred, expected, valid=valid and not partial)
        if valid and partial:
            # Ranking quality on the matched subset remains available, while
            # strict full-page EM cannot be awarded.
            page = evaluate_page(mapped_pred, expected, valid=True)
            page["exact_match"] = 0
            page["partial_match_order_quality"] = True
        else:
            page["partial_match_order_quality"] = False
        elapsed_ms = (time.perf_counter_ns() - start) / 1e6
        rows.append({
            "page_key": key, "source": str(case["source"]), "layer": "L2",
            "world": world, "valid": valid,
            "permutation_valid": valid,
            "error": error, "cpu_ms": elapsed_ms,
            **page,
            "candidate_count": len(case["candidate_regions"]),
            "matched_candidates": len(case["candidate_to_gt"]),
            "unmatched_candidates": case["unmatched_candidates"],
            "unmatched_gt": case["unmatched_gt"],
            "full_comparable": bool(case["full_comparable"]),
            "orderable_gt": case["gt_orderable_total"],
            "raw_boxes": case["raw_boxes"], "merged_blocks": case["merged_blocks"],
        })
    return rows


def summarize(rows, *, by_slices=False):
    rows = list(rows)
    summary = aggregate_page_metrics(rows)
    summary["invalid_permutations"] = sum(not bool(row.get("valid")) for row in rows)
    summary["matched_candidates"] = sum(row.get("matched_candidates", row.get("candidate_count", 0)) for row in rows)
    summary["candidate_count"] = sum(row.get("candidate_count", 0) for row in rows)
    summary["unmatched_candidates"] = sum(row.get("unmatched_candidates", 0) for row in rows)
    summary["unmatched_gt"] = sum(row.get("unmatched_gt", 0) for row in rows)
    summary["full_comparable_pages"] = sum(bool(row.get("full_comparable")) for row in rows)
    summary["partial_match_pages"] = sum(bool(row.get("partial_match_order_quality")) for row in rows)
    times = sorted(float(row.get("cpu_ms", 0.0)) for row in rows)
    if times:
        def quantile(q):
            pos = (len(times) - 1) * q
            lo, hi = int(pos), min(len(times) - 1, int(pos) + 1)
            return times[lo] + (times[hi] - times[lo]) * (pos - lo)
        summary["cpu_ms"] = {
            "n": len(times), "total": sum(times), "mean": sum(times) / len(times),
            "median": quantile(.5), "p95": quantile(.95), "p99": quantile(.99),
        }
    else:
        summary["cpu_ms"] = None
    if by_slices:
        groups = {}
        for row in rows:
            for field, value in row.items():
                if field.startswith("slice_"):
                    groups.setdefault(field[6:], {}).setdefault(str(value), []).append(row)
        summary["slices"] = {
            name: {value: aggregate_page_metrics(items) for value, items in sorted(by_value.items())}
            for name, by_value in groups.items()
        }
    return summary
