"""Read reviewed OmniDocBench aggregate JSON objects. No model, I/O or score estimation.

Field contract: opendatalab/OmniDocBench, skills/SKILL.md, lines 459–475.
Callers must check provenance, input identities, rendering logs and artifact hashes
separately. A valid page count alone cannot establish a complete prediction set.
"""
from __future__ import annotations

_MISSING = object()
_METRICS = {
    "text_edit": "text_block.all.Edit_dist.ALL_page_avg",
    "order_edit": "reading_order.all.Edit_dist.ALL_page_avg",
    "cdm": "display_formula.page.CDM.ALL",
    "teds": "table.page.TEDS.ALL",
    "teds_s": "table.page.TEDS_structure_only.ALL",
}
_STAGES = {"cdm": "metrics.display_formula.CDM", "teds": "metrics.table.TEDS"}
_ERRORS = ("timeout_case_count", "error_case_count", "exception_case_count")
_OVERALL = "notebook_metric_summary.overall_notebook"
_FALLBACK = "page_match.fallbacks.quick_match_timeout.count"
_OVERALL_TOL = 0.00500001  # Half a unit at two decimal places, as in scripts/scorecard.py.


def _field(root: dict, path: str, *, optional: bool = False):
    current = root
    for field in path.split("."):
        if type(current) is not dict:
            raise ValueError(f"Malformed object on path {path}")
        if field not in current:
            if optional:
                return _MISSING
            raise ValueError(f"Missing required field {path}")
        current = current[field]
    return current


def _count(value, path: str, minimum: int = 0) -> int:
    if type(value) is not int or value < minimum:
        raise ValueError(f"Invalid integer count {path}")
    return value


def _number(value, path: str, maximum: int) -> float:
    # A positive range check rejects NaN and infinity without coercing strings or bools.
    if type(value) not in (float, int) or not (0 <= value <= maximum):
        raise ValueError(f"Expected {path} in [0, {maximum}]")
    return float(value)


def evaluate(metric: dict, stage: dict, summary: dict | None, pages: int) -> dict:
    """Validate page-level metrics, CDM/TEDS stage counters and notebook Overall.

    Both edit distances remain in [0, 1]. CDM, TEDS and TEDS-S are converted from
    fractions to percentages exactly once. A missing optional fallback counter is
    unknown and flagged for review. A present but invalid field always fails.
    """
    _count(pages, "pages", 1)
    actual = _count(_field(stage, "page_match.page_count"), "page_match.page_count", 1)
    if actual != pages:
        raise ValueError("page_match.page_count differs from the locked page count")
    sample_counts = {}
    for name, prefix in _STAGES.items():
        key = prefix + ".sample_count"
        sample_counts[name] = _count(_field(stage, key), key, 1)
        for counter in _ERRORS:
            key = prefix + "." + counter
            if _count(_field(stage, key), key) != 0:
                raise ValueError(f"Nonzero failure count {key}")

    warnings = []
    fallback = _field(stage, _FALLBACK, optional=True)
    if fallback is _MISSING:
        fallback = None
        warnings.append("Missing " + _FALLBACK + ", inspect matching logs")
    else:
        _count(fallback, _FALLBACK)
        if fallback:
            warnings.append(f"{_FALLBACK}={fallback}, inspect matching logs")

    values = {}
    for name, key in _METRICS.items():
        fraction = _number(_field(metric, key), key, 1)
        values[name] = fraction if name.endswith("_edit") else fraction * 100
    computed = ((1 - values["text_edit"]) * 100 + values["teds"] + values["cdm"]) / 3
    reported = _MISSING if summary is None else _field(summary, _OVERALL, optional=True)
    if reported is _MISSING:
        source = "derived"
        values["overall"] = computed
    else:
        source = "reported"
        values["overall"] = _number(reported, _OVERALL, 100)
        if abs(values["overall"] - computed) > _OVERALL_TOL:
            raise ValueError("Reported Overall disagrees with page-level components")

    return {
        "six_metrics": values,
        "computed_overall": computed,
        "overall_source": source,
        "page_count": actual,
        "sample_counts": sample_counts,
        "quick_match_timeout_count": fallback,
        "warnings": warnings,
    }
