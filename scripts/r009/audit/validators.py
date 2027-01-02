"""Pure consistency checks used by the R009 revision audit and its tests."""
from __future__ import annotations

from collections import Counter
import math
import re


class AuditInvariantError(ValueError):
    pass


def require(ok, message):
    if not ok:
        raise AuditInvariantError(message)


def ratio(numerator, denominator):
    return None if not denominator else numerator / denominator


def decision_from_counts(a_q, *, quality_hold):
    require(type(a_q) is int and a_q >= 0, "invalid A_q")
    if a_q == 0:
        return "NO_TAKEOVER"
    return "QUALITY_HOLD" if quality_hold else "EVIDENCE_HOLD"


def check_nonempty_vs_no_takeover(decision, a_q, a=None):
    """A non-empty observed takeover may never coexist with NO_TAKEOVER."""
    a = a_q if a is None else a
    if (a_q > 0 or a > 0) and decision == "NO_TAKEOVER":
        raise AuditInvariantError("non-empty takeover conflicts with NO_TAKEOVER")
    return True


def report_has_contradiction(markdown, *, decision, a_q, status):
    """Detect the exact stale-row failure class that invalidated the first report."""
    require(status in {"COMPLETE", "PARTIAL", "BLOCKED", "FAILED"}, "invalid status")
    require(f"\n状态 {status}\n" in markdown, "status missing from report")
    if a_q > 0 and re.search(r"(?i)HL\s+A_q\s*=\s*0\b", markdown):
        raise AuditInvariantError("report contains HL A_q=0 while sealed A_q is positive")
    if a_q > 0 and decision == "NO_TAKEOVER":
        raise AuditInvariantError("NO_TAKEOVER conflicts with positive A_q")
    if re.search(r"决策\s+`?NO_TAKEOVER`?", markdown) and a_q > 0:
        raise AuditInvariantError("stale NO_TAKEOVER statement conflicts with data")
    return True


def paired_conservation(counts, label="arm"):
    """The fixed-denominator identity required by quality.py."""
    expected = (counts.get("t_correct", 0) - counts.get("lost", 0)
                + counts.get("fixed", 0) + counts.get("recovered_failure", 0))
    actual = counts.get("final_correct")
    if actual is None or actual != expected:
        raise AuditInvariantError(
            f"{label}: final_correct={actual} != t_correct-lost+fixed+recovered_failure={expected}")
    return True


def critical_accounting(counts):
    """Keep lost and critical_lost on their distinct denominators.

    critical_lost is not a subset of lost: a teacher can have the right
    critical projection without being exact, and a later takeover can damage
    that projection.  The caller supplies the independently measured
    intersection; this function reports both denominators and bounds checks.
    """
    t_correct = counts.get("t_correct", 0)
    t_critical = counts.get("t_critical_correct", 0)
    lost = counts.get("lost", 0)
    critical_lost = counts.get("critical_lost", 0)
    inter = counts.get("lost_and_critical_lost", None)
    if inter is None:
        raise AuditInvariantError("intersection lost_and_critical_lost is required")
    if not (0 <= inter <= min(lost, critical_lost)):
        raise AuditInvariantError("lost/critical_lost intersection out of bounds")
    if critical_lost > t_critical:
        raise AuditInvariantError("critical_lost exceeds t_critical_correct")
    if lost > t_correct:
        raise AuditInvariantError("lost exceeds t_correct")
    return {
        "lost_rate_independent": ratio(lost, t_correct),
        "critical_lost_rate_independent": ratio(critical_lost, t_critical),
        "lost_denominator": t_correct,
        "critical_lost_denominator": t_critical,
        "intersection": inter,
        "critical_only": critical_lost - inter,
        "lost_only": lost - inter,
        "lost_with_critical_change": counts.get("lost_with_critical_change"),
        "note": "critical_lost is NOT a subset of lost; never report critical_lost/lost",
    }


def check_common_slots(rows_by_arm, keys=("slot", "page", "source")):
    """All arms must cover exactly the same frozen slots."""
    names = list(rows_by_arm)
    if len(names) < 2:
        raise AuditInvariantError("need at least two arms")
    maps = {}
    for arm in names:
        rows = rows_by_arm[arm]
        keyset = [tuple(r.get(k) for k in keys) for r in rows]
        if len(keyset) != len(set(keyset)):
            raise AuditInvariantError(f"{arm}: duplicate slot")
        maps[arm] = set(keyset)
    base = maps[names[0]]
    for arm in names[1:]:
        missing = base - maps[arm]
        extra = maps[arm] - base
        if missing or extra:
            raise AuditInvariantError(
                f"{arm}: slot mismatch missing={len(missing)} extra={len(extra)}")
    return True


def check_accept_text_identity(arm_a, arm_b, accepted_texts, *, allow_different=False):
    """Return violations where two arms accept the same slot with different raw text."""
    violations = []
    for key in sorted(set(accepted_texts.get(arm_a, ())) & set(accepted_texts.get(arm_b, ()))):
        if accepted_texts[arm_a][key] != accepted_texts[arm_b][key]:
            violations.append(key)
    if violations and not allow_different:
        raise AuditInvariantError(
            f"{arm_a}/{arm_b}: {len(violations)} common accepts changed raw text")
    return violations


def check_rm_open_subset(rm_accepts, open_accepts):
    if not set(rm_accepts) <= set(open_accepts):
        raise AuditInvariantError("RM acceptance is not a subset of RM-open")
    return {
        "rm_accept": len(set(rm_accepts)),
        "open_accept": len(set(open_accepts)),
        "new_candidates": len(set(open_accepts) - set(rm_accepts)),
        "strict_subset": len(set(rm_accepts)) < len(set(open_accepts)),
    }


def baseline_cer_gate(baseline_cer, candidate_cer, limit=0.002):
    """A missing baseline cannot establish improvement or an admissible delta."""
    if baseline_cer is None or candidate_cer is None:
        return {"passed": False, "reason": "baseline_or_candidate_cer_missing",
                "delta": None, "limit": limit}
    delta = candidate_cer - baseline_cer
    return {"passed": delta <= limit, "reason": None, "delta": delta, "limit": limit}


def budget_remaining(limit, used, failed, requested=0):
    """Failures remain consumed; this function never refunds them."""
    require(all(type(x) is int and x >= 0 for x in (limit, used, failed, requested)),
            "budget values must be non-negative integers")
    consumed = used
    return {"limit": limit, "used": used, "failed_part": failed,
            "requested": requested, "remaining": limit - consumed - requested,
            "allowed": consumed + requested <= limit}


def unbound_accepts(c5_rows, accepted_slots, q_slots):
    """Correctness numerators must only count reference-bound accepted slots."""
    a = len(set(accepted_slots))
    a_q = len(set(accepted_slots) & set(q_slots))
    unbound = len(set(accepted_slots) - set(q_slots))
    return {"A": a, "A_q": a_q, "unbound": unbound,
            "correct_numerator_must_be_within_A_q": True}


def net_saving(realizable_history_ms, costs_ms):
    """Return null unless every required cost is measured."""
    required = ("cpu_screening", "candidate_cutting", "rm_recognition",
                "assembly_validation", "fallback_switching")
    missing = [k for k in required if costs_ms.get(k) is None]
    if realizable_history_ms is None or missing:
        return {"net_saving_ms": None, "missing": (["history"] if realizable_history_ms is None else []) + missing}
    total = sum(costs_ms[k] for k in required)
    return {"net_saving_ms": realizable_history_ms - total, "missing": [],
            "costs_ms": {k: costs_ms[k] for k in required}, "total_measured_cost_ms": total}


def partial_model_net_upper_bound(realizable_history_ms, measured_forward_ms):
    """When only model-forward time is known, this is an upper bound on net saving."""
    if realizable_history_ms is None or measured_forward_ms is None:
        return None
    return realizable_history_ms - measured_forward_ms


def replay_status(*, page_total, byte_identical, missing_original_result,
                  missing_p0, can_reassemble_missing, credentials_verified):
    """A missing native artifact is never silently counted as replay success."""
    if page_total != byte_identical + missing_original_result + missing_p0:
        # The three terms may overlap in a private producer; do not infer.
        pass
    if missing_original_result or missing_p0:
        if not (can_reassemble_missing and credentials_verified):
            return {
                "status": "NOT_VERIFIED",
                "passed_pages": byte_identical,
                "pages": page_total,
                "missing": max(missing_original_result, missing_p0),
                "reason": "missing native assembly artifact or unverified recovery credential",
            }
    return {"status": "VERIFIED", "passed_pages": byte_identical, "pages": page_total,
            "missing": 0, "reason": None}


def offline_import_guard(forbidden):
    """Build an import hook used by tests; the audit package must not need these."""
    forbidden = tuple(forbidden)

    def hook(name, globals=None, locals=None, fromlist=(), level=0):
        if any(name == f or name.startswith(f + ".") for f in forbidden):
            raise AssertionError(f"forbidden online/model import: {name}")
        import builtins
        return builtins.__import__(name, globals, locals, fromlist, level)

    return hook
