"""Reading-order metrics with explicit zero-denominator and invalid-output policy."""
from __future__ import annotations


def _mean(values):
    values = [value for value in values if value is not None]
    return sum(values) / len(values) if values else None


def _ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def levenshtein(left, right):
    left, right = list(left), list(right)
    if len(left) < len(right):
        left, right = right, left
    previous = list(range(len(right) + 1))
    for i, a in enumerate(left, 1):
        current = [i]
        for j, b in enumerate(right, 1):
            current.append(min(
                current[-1] + 1,
                previous[j] + 1,
                previous[j - 1] + (a != b),
            ))
        previous = current
    return previous[-1]


def normalized_order_edit(predicted, expected):
    predicted, expected = list(predicted), list(expected)
    denominator = max(len(predicted), len(expected))
    return None if denominator == 0 else levenshtein(predicted, expected) / denominator


def pairwise_accuracy(predicted, expected, equivalence_groups=()):
    predicted, expected = list(predicted), list(expected)
    if set(predicted) != set(expected):
        return {"accuracy": None, "correct": None, "total": None,
                "indistinguishable_pairs": 0}
    pos = {token: i for i, token in enumerate(predicted)}
    excluded = set()
    for group in equivalence_groups:
        tokens = [token for token in group if token in pos]
        for i in range(len(tokens)):
            for j in range(i + 1, len(tokens)):
                excluded.add(frozenset((tokens[i], tokens[j])))
    correct = total = 0
    for i in range(len(expected)):
        for j in range(i + 1, len(expected)):
            pair = frozenset((expected[i], expected[j]))
            if pair in excluded:
                continue
            total += 1
            correct += int(pos[expected[i]] < pos[expected[j]])
    return {"accuracy": _ratio(correct, total), "correct": correct, "total": total,
            "indistinguishable_pairs": len(excluded)}


def successor_counts(predicted, expected):
    predicted, expected = list(predicted), list(expected)
    pred_edges = [(predicted[i], predicted[i + 1]) for i in range(len(predicted) - 1)]
    true_edges = [(expected[i], expected[i + 1]) for i in range(len(expected) - 1)]
    pred_counts, true_counts = {}, {}
    for edge in pred_edges:
        pred_counts[edge] = pred_counts.get(edge, 0) + 1
    for edge in true_edges:
        true_counts[edge] = true_counts.get(edge, 0) + 1
    matched = sum(min(count, pred_counts.get(edge, 0)) for edge, count in true_counts.items())
    return {
        "matched": matched, "predicted": len(pred_edges), "expected": len(true_edges),
        "precision": _ratio(matched, len(pred_edges)),
        "recall": _ratio(matched, len(true_edges)),
        "f1": (2 * matched / (len(pred_edges) + len(true_edges))
               if len(pred_edges) + len(true_edges) else None),
    }


def kendall_tau(predicted, expected, equivalence_groups=()):
    predicted, expected = list(predicted), list(expected)
    if set(predicted) != set(expected):
        return None
    pos = {token: i for i, token in enumerate(predicted)}
    excluded = set()
    for group in equivalence_groups:
        tokens = [token for token in group if token in pos]
        for i in range(len(tokens)):
            for j in range(i + 1, len(tokens)):
                excluded.add(frozenset((tokens[i], tokens[j])))
    concordant = discordant = 0
    for i in range(len(expected)):
        for j in range(i + 1, len(expected)):
            if frozenset((expected[i], expected[j])) in excluded:
                continue
            if pos[expected[i]] < pos[expected[j]]:
                concordant += 1
            else:
                discordant += 1
    total = concordant + discordant
    return _ratio(concordant - discordant, total)


def cross_column_jump_error(predicted, expected, column_by_id=None):
    if not column_by_id:
        return None
    predicted, expected = list(predicted), list(expected)
    if set(predicted) != set(expected):
        return None
    last_position = {}
    for index, token in enumerate(predicted):
        last_position[token] = index
    errors = total = 0
    for index in range(len(predicted) - 1):
        current, nxt = predicted[index], predicted[index + 1]
        current_col = column_by_id.get(current)
        next_col = column_by_id.get(nxt)
        if current_col is None or next_col is None:
            continue
        total += 1
        if current_col != next_col:
            remaining_same = any(
                last_position.get(token, -1) > index + 1
                for token in expected if column_by_id.get(token) == current_col
            )
            if remaining_same:
                errors += 1
    return _ratio(errors, total)


def evaluate_page(predicted, expected, *, valid=True, equivalence_groups=(),
                  column_by_id=None):
    """Compute page metrics; invalid output receives explicit worst-case penalties."""
    predicted, expected = list(predicted), list(expected)
    n = len(expected)
    if not valid or len(predicted) != len(expected) or set(predicted) != set(expected):
        return {
            "valid": False, "n_regions": n, "exact_match": 0 if n else None,
            "order_edit": 0.0 if n == 0 else 1.0,
            "pairwise_accuracy": 0.0 if n >= 2 else None,
            "pairwise_correct": 0 if n >= 2 else None,
            "pairwise_total": n * (n - 1) // 2 if n >= 2 else None,
            "indistinguishable_pairs": 0,
            "successor_matched": 0, "successor_predicted": max(0, n - 1),
            "successor_expected": max(0, n - 1),
            "successor_precision": 0.0 if n >= 2 else None,
            "successor_recall": 0.0 if n >= 2 else None,
            "successor_f1": 0.0 if n >= 2 else None,
            "kendall_tau": -1.0 if n >= 2 else None,
            "cross_column_jump_error": 1.0 if column_by_id and n >= 2 else None,
        }
    if n == 0:
        return {
            "valid": True, "n_regions": 0, "exact_match": None, "order_edit": None,
            "pairwise_accuracy": None, "pairwise_correct": None, "pairwise_total": None,
            "indistinguishable_pairs": 0, "successor_matched": 0,
            "successor_predicted": 0, "successor_expected": 0,
            "successor_precision": None, "successor_recall": None,
            "successor_f1": None, "kendall_tau": None,
            "cross_column_jump_error": None,
        }
    pair = pairwise_accuracy(predicted, expected, equivalence_groups)
    succ = successor_counts(predicted, expected)
    return {
        "valid": True, "n_regions": n,
        "exact_match": int(predicted == expected),
        "order_edit": normalized_order_edit(predicted, expected),
        "pairwise_accuracy": pair["accuracy"],
        "pairwise_correct": pair["correct"], "pairwise_total": pair["total"],
        "indistinguishable_pairs": pair["indistinguishable_pairs"],
        "successor_matched": succ["matched"],
        "successor_predicted": succ["predicted"],
        "successor_expected": succ["expected"],
        "successor_precision": succ["precision"],
        "successor_recall": succ["recall"], "successor_f1": succ["f1"],
        "kendall_tau": kendall_tau(predicted, expected, equivalence_groups),
        "cross_column_jump_error": cross_column_jump_error(
            predicted, expected, column_by_id),
    }


def aggregate_page_metrics(rows):
    rows = list(rows)
    n = len(rows)
    valid = sum(bool(row.get("valid")) for row in rows)
    nonempty = [row for row in rows if row.get("n_regions", 0) > 0]
    matched = sum(row.get("successor_matched") or 0 for row in rows)
    predicted = sum(row.get("successor_predicted") or 0 for row in rows)
    expected = sum(row.get("successor_expected") or 0 for row in rows)
    precision = _ratio(matched, predicted)
    recall = _ratio(matched, expected)
    return {
        "pages": n, "valid_pages": valid, "invalid_pages": n - valid,
        "em": _mean([row.get("exact_match") for row in rows]),
        "order_edit": _mean([row.get("order_edit") for row in rows]),
        "pairwise_accuracy": _mean([row.get("pairwise_accuracy") for row in nonempty]),
        "kendall_tau": _mean([row.get("kendall_tau") for row in nonempty]),
        "successor_precision": precision,
        "successor_recall": recall,
        "successor_f1": (2 * precision * recall / (precision + recall)
                         if precision is not None and recall is not None and precision + recall else None),
        "cross_column_jump_error": _mean([row.get("cross_column_jump_error") for row in nonempty]),
        "mac_f1": _mean([row.get("successor_f1") for row in nonempty]),
        "indistinguishable_pairs": sum(row.get("indistinguishable_pairs") or 0 for row in rows),
    }
