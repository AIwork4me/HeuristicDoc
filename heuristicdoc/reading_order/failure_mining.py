"""CPU-only failure classification for R011 development observations.

The classifier reads the private synthetic record (types/columns/GT) and the
policy's original-id prediction. It is a diagnostic tool only; policies never
receive these fields.
"""
from __future__ import annotations

from collections import Counter, defaultdict


MECHANISMS = (
    "INVALID_OR_INCOMPLETE",
    "PAGE_NUMBER_AFTER_TITLE",
    "COLUMN_ORDER_REVERSED",
    "COLUMN_INTERLEAVING",
    "CAPTION_PARENT_SEPARATED",
    "HEADER_FOOTER_DISPLACED",
    "OTHER_ORDER_MISMATCH",
)


def classify_page(record, prediction):
    """Return the earliest diagnostic mechanism set for one page."""
    truth = list(record.get("gt_order") or [])
    predicted = list(prediction or [])
    identifiers = [region["id"] for region in record.get("candidate_regions", [])]
    if (len(predicted) != len(truth) or set(predicted) != set(truth)
            or len(set(predicted)) != len(predicted) or set(truth) != set(identifiers)):
        return {
            "primary": "INVALID_OR_INCOMPLETE", "mechanisms": ["INVALID_OR_INCOMPLETE"],
            "first_divergence_index": None, "prediction": predicted, "gt_order": truth,
        }
    if predicted == truth:
        return {
            "primary": "EXACT", "mechanisms": ["EXACT"],
            "first_divergence_index": None, "prediction": predicted, "gt_order": truth,
        }
    first = next(index for index, (left, right) in enumerate(zip(predicted, truth))
                 if left != right)
    pred_pos = {rid: index for index, rid in enumerate(predicted)}
    gt_pos = {rid: index for index, rid in enumerate(truth)}
    type_by_id = {region["id"]: region.get("coarse_type")
                  for region in record.get("candidate_regions", [])}
    mechanisms = []
    page_numbers = [rid for rid in truth if type_by_id.get(rid) == "page_number"]
    titles = [rid for rid in truth if type_by_id.get(rid) == "title"]
    if any(gt_pos[pn] < gt_pos[title] and pred_pos[pn] > pred_pos[title]
           for pn in page_numbers for title in titles):
        mechanisms.append("PAGE_NUMBER_AFTER_TITLE")
    columns = record.get("column_by_region") or {}

    def column_order(sequence):
        seen = []
        for rid in sequence:
            column = columns.get(rid)
            if column is not None and column not in seen:
                seen.append(column)
        return seen

    gt_columns = column_order(truth)
    pred_columns = column_order(predicted)
    if len(gt_columns) >= 2 and pred_columns == list(reversed(gt_columns)):
        mechanisms.append("COLUMN_ORDER_REVERSED")
    elif len(gt_columns) >= 2:
        column_rank = {column: rank for rank, column in enumerate(gt_columns)}
        column_sequence = [column_rank[columns[rid]] for rid in predicted
                           if columns.get(rid) in column_rank]
        inversions = sum(
            1 for i in range(len(column_sequence))
            for j in range(i + 1, len(column_sequence))
            if column_sequence[i] > column_sequence[j]
        )
        if inversions:
            mechanisms.append("COLUMN_INTERLEAVING")
    caption_pairs = set()
    for index, rid in enumerate(truth):
        if type_by_id.get(rid) != "caption":
            continue
        for neighbor in (index - 1, index + 1):
            if 0 <= neighbor < len(truth):
                other = truth[neighbor]
                if type_by_id.get(other) in ("figure", "table"):
                    caption_pairs.add(frozenset((rid, other)))
    if caption_pairs:
        predicted_adjacent = {frozenset((predicted[i], predicted[i + 1]))
                              for i in range(len(predicted) - 1)}
        if any(pair not in predicted_adjacent for pair in caption_pairs):
            mechanisms.append("CAPTION_PARENT_SEPARATED")
    headers = [rid for rid in truth if type_by_id.get(rid) == "header"]
    footers = [rid for rid in truth if type_by_id.get(rid) == "footer"]
    if any(pred_pos[rid] != gt_pos[rid] for rid in headers + footers):
        mechanisms.append("HEADER_FOOTER_DISPLACED")
    if not mechanisms:
        mechanisms.append("OTHER_ORDER_MISMATCH")
    return {
        "primary": mechanisms[0], "mechanisms": mechanisms,
        "first_divergence_index": first,
        "first_divergence_predicted": predicted[first],
        "first_divergence_truth": truth[first],
        "prediction": predicted, "gt_order": truth,
    }


def summarize_failures(rows, records_by_key, *, max_samples=8):
    """Aggregate failure mechanisms over scored rows with saved predictions."""
    by_world = {}
    for world in sorted({row.get("world") for row in rows}):
        counts = Counter()
        samples = defaultdict(list)
        failed = 0
        for row in rows:
            if row.get("world") != world:
                continue
            if row.get("exact_match") == 1 and row.get("valid"):
                continue
            failed += 1
            record = records_by_key.get(row["page_key"])
            if record is None or "prediction" not in row:
                mechanism = "UNCLASSIFIED_NO_PREDICTION"
                diagnostics = {}
            else:
                diagnostics = classify_page(record, row["prediction"])
                mechanism = diagnostics["primary"]
            counts[mechanism] += 1
            if len(samples[mechanism]) < max_samples:
                samples[mechanism].append(row["page_key"])
        by_world[world] = {
            "failed_pages": failed,
            "mechanism_counts": dict(sorted(counts.items())),
            "samples": {key: value for key, value in sorted(samples.items())},
        }
    return by_world


def lock_failure_evidence(rows, records_by_key, *, max_pages=200):
    """Deterministic per-page evidence object used for the failure hash."""
    failures = []
    for row in sorted(rows, key=lambda item: (item.get("world") or "", item.get("page_key") or "")):
        if row.get("exact_match") == 1 and row.get("valid"):
            continue
        record = records_by_key.get(row["page_key"])
        diagnostics = (classify_page(record, row.get("prediction", []))
                       if record is not None else {"primary": "UNCLASSIFIED_NO_PREDICTION"})
        failures.append({
            "world": row.get("world"), "page_key": row.get("page_key"),
            "template_family": row.get("template_family"),
            "order_edit": row.get("order_edit"), "successor_f1": row.get("successor_f1"),
            "exact_match": row.get("exact_match"), "mechanism": diagnostics["primary"],
        })
    return {
        "total_failures": len(failures),
        "pages": failures[:max_pages],
        "pages_truncated": max(0, len(failures) - max_pages),
    }
