"""Paired page regression diagnostics and source-cluster bootstrap."""
from __future__ import annotations

import math
import random
from collections import defaultdict


def compare_pages(before_rows, after_rows):
    """Compare exact-match status page-by-page on the same fixed manifest."""
    before = {row["page_key"]: row for row in before_rows}
    after = {row["page_key"]: row for row in after_rows}
    if set(before) != set(after):
        raise ValueError("paired comparison requires the same page set")
    fixed = lost = neither = both = severe_lost = 0
    for key in before:
        b = before[key]
        a = after[key]
        b_ok = bool(b.get("exact_match")) and bool(b.get("valid"))
        a_ok = bool(a.get("exact_match")) and bool(a.get("valid"))
        if b_ok and a_ok:
            both += 1
        elif b_ok and not a_ok:
            lost += 1
        elif (not b_ok) and a_ok:
            fixed += 1
        else:
            neither += 1
        if b_ok and not a_ok:
            before_edit = float(b.get("order_edit") or 0.0)
            after_edit = float(a.get("order_edit") or 1.0)
            severe_lost += int(after_edit - before_edit > 0.25)
    baseline_correct = both + lost
    return {
        "pages": len(before), "fixed": fixed, "lost": lost,
        "both_correct": both, "neither_correct": neither,
        "persistent_errors": neither, "persistent_correct": both,
        "severe_lost": severe_lost,
        "regression_rate": lost / baseline_correct if baseline_correct else None,
    }


def percentile(values, fraction):
    values = sorted(float(v) for v in values)
    if not values:
        return None
    pos = (len(values) - 1) * fraction
    lo, hi = int(pos), min(len(values) - 1, int(pos) + 1)
    return values[lo] + (values[hi] - values[lo]) * (pos - lo)


def cluster_bootstrap(rows, pages, *, draws=2000, seed=20270113,
                      source_key="source", value_key="order_edit"):
    """Paired source cluster bootstrap of a per-page delta.

    ``rows`` are dicts with page key, source key and a numeric delta. Missing
    page keys do not enter; zero-denominator draws are reported as invalid.
    """
    by_source = defaultdict(list)
    for row in rows:
        value = row.get(value_key)
        if value is None or (isinstance(value, float) and math.isnan(value)):
            continue
        by_source[str(row[source_key])].append(float(value))
    sources = sorted(by_source)
    if not sources:
        return {"draws": draws, "seed": seed, "valid": 0, "invalid": draws,
                "ci95": None, "point": None, "clusters": 0, "pages": pages}
    point = sum(sum(values) for values in by_source.values()) / sum(
        len(values) for values in by_source.values())
    rng = random.Random(seed)
    values = []
    invalid = 0
    for _ in range(draws):
        chosen = [rng.choice(sources) for _ in sources]
        sample = [v for source in chosen for v in by_source[source]]
        if not sample:
            invalid += 1
            continue
        values.append(sum(sample) / len(sample))
    values.sort()
    if not values:
        return {"draws": draws, "seed": seed, "valid": 0, "invalid": draws,
                "ci95": None, "point": point, "clusters": len(sources), "pages": pages}
    def quantile(q):
        pos = (len(values) - 1) * q
        lo, hi = int(pos), min(len(values) - 1, int(pos) + 1)
        return values[lo] + (values[hi] - values[lo]) * (pos - lo)
    return {
        "draws": draws, "seed": seed, "valid": len(values), "invalid": invalid,
        "ci95": [quantile(.025), quantile(.975)], "point": point,
        "clusters": len(sources), "pages": pages,
    }
