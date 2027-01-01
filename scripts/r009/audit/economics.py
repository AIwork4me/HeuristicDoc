"""Offline opportunity, cost and ledger reconciliation for R009-REVISE-01."""
from __future__ import annotations

from collections import Counter, defaultdict
import hashlib
import math
import pathlib
import sqlite3
import sys

from .validators import net_saving, partial_model_net_upper_bound


COST_KINDS = ("whole", "regional", "equal")
W_GROUPS = {"Z": {"Z"}, "Adapt": {"Adapt"}, "H": {"H"}, "L": {"L"}, "X": {"X"},
            "DISC": {"Z", "Adapt"}, "HL": {"H", "L"},
            "MAIN": {"Z", "Adapt", "H", "L"}, "ALL": {"Z", "Adapt", "H", "L", "X"}}
CAPS = {
    "probe": 256, "synthetic": 5160, "whole": 4887, "equal": 19548,
    "regional": 44116, "score_smoke": 3, "score_T": 2, "score_RM": 2,
    "page_T": 68, "page_RM": 68, "v4_T": 68, "v4_RM": 68, "teacher_T": 4096,
    "teacher_RM": 4096, "live_small": 8192,
}


def _read_json(path):
    import json
    return json.loads(pathlib.Path(path).read_text("utf-8-sig"))


def _read_jsonl(path):
    import json
    return [json.loads(x) for x in pathlib.Path(path).read_text("utf-8-sig").splitlines()
            if x.strip()]


def _percentile(values, fraction):
    values = sorted(values)
    if not values:
        return None
    pos = (len(values) - 1) * fraction
    low, high = math.floor(pos), math.ceil(pos)
    return values[low] + (values[high] - values[low]) * (pos - low)


def stats(values):
    if not values:
        return None
    values = list(values)
    return {
        "n": len(values), "sum": sum(values), "mean": sum(values) / len(values),
        "p50": _percentile(values, .5), "p95": _percentile(values, .95),
        "p95_nearest_rank": sorted(values)[max(0, math.ceil(.95 * len(values)) - 1)],
        "min": min(values), "max": max(values),
    }


def _load_parse():
    root = pathlib.Path(__file__).resolve().parents[3]
    support = root / "task" / "R008" / "support"
    if str(support) not in sys.path:
        sys.path.insert(0, str(support))
    from opportunity import parse  # noqa: PLC0415  pure opportunity parser
    return parse


def strict_weights(r008_private):
    """Compute per-slot robust W_i from the sealed R008 group rows."""
    r008_private = pathlib.Path(r008_private)
    parse = _load_parse()
    credits = {}
    pages = 0
    wall_ns = 0
    for group in ("Z", "Adapt", "H", "L", "X"):
        for row in _read_jsonl(r008_private / (group + ".jsonl")):
            pages += 1
            wall_ns += row["wall_ns"]
            earns, _ = parse(row)
            for slot, (plain, robust) in earns.items():
                credits[(row["page"], slot)] = robust
    return credits, {"pages": pages, "wall_ns": wall_ns, "credits": len(credits)}


def _w_for_work(work, credits):
    out = {}
    for row in work:
        out[row["slot"]] = credits.get((row["page"], row["original_slot"]), 0) / 1e6
    return out


def _view_rows(preds, names):
    return [p for p in preds if p["group"] in names]


def _cost_metrics(rows, preds, teacher, refs, W):
    slots = [r["slot"] for r in rows]
    accepted = [s for s in slots if preds[s]["arms"]["RM"]["state"] == "accept"]
    rejected = [s for s in slots if preds[s]["arms"]["RM"]["state"] != "accept"]
    candidates = [s for s in slots if preds[s]["plan"].get("boxes")]
    ms_accept = [s for s in slots if preds[s]["arms"]["M_split"]["state"] == "accept"]
    ms_reject = [s for s in slots if preds[s]["arms"]["M_split"]["state"] != "accept"]

    def rm(slot):
        return sum(d.get("run_ms") or 0.0 for d in preds[slot]["decoded"])

    def ms(slot):
        return sum(d.get("run_ms") or 0.0 for d in preds[slot]["arms"]["M_split"].get("decoded", []))

    rmc_all = [rm(s) for s in slots]
    msc_all = [ms(s) for s in slots]
    rm_lines = [d["run_ms"] for s in slots for d in preds[s]["decoded"]]
    ms_lines = [d["run_ms"] for s in slots for d in preds[s]["arms"]["M_split"].get("decoded", [])]
    waccepted = [W[s] for s in accepted]
    a_q = [s for s in accepted if refs[s]["reference_state"] == "accept"]
    unbound = [s for s in accepted if refs[s]["reference_state"] != "accept"]
    return {
        "N": len(slots), "A_RM": len(accepted), "R_RM": len(rejected), "A_q": len(a_q),
        "A_M": sum(preds[s]["arms"]["M"]["state"] == "accept" for s in slots),
        "A_RM_open": sum(preds[s]["arms"]["RM_open"]["state"] == "accept" for s in slots),
        "A_Msplit": len(ms_accept),
        "N_lines_RM": len(rm_lines), "N_lines_Msplit": len(ms_lines),
        "N_cand_RM": len(candidates),
        "RM_cost_all": stats(rmc_all), "RM_cost_accepted": stats([rm(s) for s in accepted]),
        "RM_cost_rejected": stats([rm(s) for s in rejected]),
        "RM_cost_candidate": stats([rm(s) for s in candidates]),
        "RM_cost_accept_ref": stats([rm(s) for s in a_q]),
        "RM_cost_unbound": stats([rm(s) for s in unbound]),
        "RM_line_cost": stats(rm_lines),
        "Msplit_cost_all": stats(msc_all),
        "Msplit_cost_accepted": stats([ms(s) for s in ms_accept]),
        "Msplit_cost_rejected": stats([ms(s) for s in ms_reject]),
        "Msplit_line_cost": stats(ms_lines),
        "W_accepted": stats(waccepted),
        "W_accept_ref": stats([W[s] for s in a_q]),
        "W_unbound": stats([W[s] for s in unbound]),
        "gross_Waccepted_ms": sum(waccepted),
        "known_RM_cost_ms": sum(rmc_all),
        "takeover_rate": len(accepted) / len(slots) if slots else None,
    }


def _derive_cost_summary(metrics, view_names, preds, refs):
    out = dict(metrics)
    out["partial_gross_ms"] = {str(p): p / 100 * metrics["gross_Waccepted_ms"]
                               for p in (50, 75, 100)}
    out["partial_gap_ms"] = {
        str(p): p / 100 * metrics["gross_Waccepted_ms"] - metrics["known_RM_cost_ms"]
        for p in (50, 75, 100)}
    out["required_share_known_pct"] = (
        100 * metrics["known_RM_cost_ms"] / metrics["gross_Waccepted_ms"]
        if metrics["gross_Waccepted_ms"] else None)
    out["mean_W_accepted"] = (metrics["gross_Waccepted_ms"] / metrics["A_RM"]
                              if metrics["A_RM"] else None)
    out["req_W_per_accepted_known_ms"] = (
        metrics["known_RM_cost_ms"] / metrics["A_RM"] if metrics["A_RM"] else None)
    out["be_rate_known_pct"] = {}
    for p in (50, 75, 100):
        denom = p / 100 * metrics["N"] * out["mean_W_accepted"] if out["mean_W_accepted"] else 0
        out["be_rate_known_pct"][str(p)] = (
            100 * metrics["known_RM_cost_ms"] / denom if denom else None)
    out["net_saving"] = {}
    for p in (50, 75, 100):
        gross = out["partial_gross_ms"][str(p)]
        costs = {"cpu_screening": None, "candidate_cutting": None,
                 "rm_recognition": metrics["known_RM_cost_ms"],
                 "assembly_validation": None, "fallback_switching": None}
        ns = net_saving(gross, costs)
        ns["optimistic_partial_gap_ms"] = partial_model_net_upper_bound(
            gross, metrics["known_RM_cost_ms"])
        out["net_saving"][str(p)] = ns
    # M_split is a separate ablation.  Its measured forward cost must not be
    # charged to the RM deployment path.
    out["Msplit_preforward_errors_Q"] = sum(
        refs[p["slot"]]["reference_state"] == "accept"
        and p["arms"]["M_split"].get("reason") == "model_ValueError"
        for p in preds if p["group"] in view_names)
    out["Msplit_preforward_errors"] = sum(
        p["arms"]["M_split"].get("reason") == "model_ValueError"
        for p in preds if p["group"] in view_names)
    out["Msplit_failed_before_forward"] = out["Msplit_preforward_errors"]
    out["M_timing"] = None
    return out


def _ledger_rows(path):
    connection = sqlite3.connect("file:" + pathlib.Path(path).as_posix() + "?mode=ro", uri=True)
    try:
        return [{"kind": a, "result": b if b is not None else "inflight",
                 "calls": c, "units": d}
                for a, b, c, d in connection.execute(
                    "select kind,result,count(*),sum(units) from calls "
                    "group by kind,result order by kind,result")]
    finally:
        connection.close()


def _synth_key(index, run_tag, line_index=None):
    return f"synthetic|{run_tag}|{index:04d}|line|{line_index}" if line_index is not None \
        else f"synthetic|{run_tag}|{index:04d}|whole"


def _token(key, tag):
    return hashlib.sha256((key + "|" + tag).encode("utf-8")).hexdigest()


def budget_audit(ledger_path, test_ledger_path, cases, predictions):
    uses = _ledger_rows(ledger_path)
    usage = Counter()
    errors = Counter()
    by_kind_result = Counter()
    for row in uses:
        usage[row["kind"]] += row["units"]
        by_kind_result[(row["kind"], row["result"])] += row["units"]
        if row["result"] == "error":
            errors[row["kind"]] += row["units"]
    rows = []
    for kind, cap in CAPS.items():
        used = usage.get(kind, 0)
        rows.append({"kind": kind, "cap": cap, "used": used, "ok": used - errors.get(kind, 0),
                     "error": errors.get(kind, 0), "balance": cap - used})
    # Map successful synthetic keys to the audit run tags.  The first failed
    # round predates run tags and is reconstructed from the untagged keys.
    connection = sqlite3.connect("file:" + pathlib.Path(ledger_path).as_posix() + "?mode=ro",
                                 uri=True)
    main_slots = {r[0] for r in connection.execute(
        "select slot from calls where kind='synthetic' and result='ok'")}
    main_error_slots = {r[0] for r in connection.execute(
        "select slot from calls where kind='synthetic' and result='error'")}
    connection.close()
    by_run = {}
    for tag in ("r2", "r3", "r4"):
        whole = line = 0
        for case in cases:
            idx = case["index"]
            if _token(_synth_key(idx, tag), "whole") in main_slots:
                whole += 1
            for bi in range(5):
                if _token(_synth_key(idx, tag, bi), "line") in main_slots:
                    line += 1
        by_run[tag] = {"whole": whole, "line": line, "total": whole + line, "ok": whole + line,
                       "error": 0}
    legacy_whole = legacy_line = 0
    for case in cases:
        idx = case["index"]
        if _token(f"synthetic|{idx:04d}|whole", "whole") in main_error_slots:
            legacy_whole += 1
        for bi in range(5):
            if _token(f"synthetic|{idx:04d}|line|{bi}", "line") in main_error_slots:
                legacy_line += 1
    legacy_total = sum(errors.values())
    by_run = {"legacy_failed_untagged": {
        "whole": legacy_whole, "line": legacy_line, "total": legacy_whole + legacy_line,
        "ok": 0, "error": legacy_total}, **by_run}
    # Budget status of the debug ledger: never merged into main usage.
    test_rows = []
    if test_ledger_path and pathlib.Path(test_ledger_path).exists():
        test_rows = _ledger_rows(test_ledger_path)
    # Structural error counts from the sealed prediction JSON, not ledger.
    m_pre = sum(p["arms"]["M_split"].get("reason") == "model_ValueError" for p in predictions)
    rm_pre = sum(p["arms"]["RM"].get("reason") == "model_ValueError" for p in predictions)
    m_errors = sum(p["arms"]["M"]["state"] == "error" for p in predictions)
    return {
        "usage": uses,
        "usage_by_kind": {k: sum(v for (kind, _), v in by_kind_result.items() if kind == k)
                          for k in sorted({k for k, _ in by_kind_result})},
        "usage_rows": uses,
        "total_units": sum(usage.values()),
        "limits": rows,
        "synthetic_by_run": by_run,
        "test_ledger": test_rows,
        "predict_summary_errors": m_pre + m_errors,
        "preforward_errors": {"M_split": m_pre, "RM": rm_pre, "M": m_errors},
        "real_model_inputs": usage.get("whole", 0) + usage.get("regional", 0) + usage.get("equal", 0),
        "forward_calls": usage.get("whole", 0) + usage.get("regional", 0) + usage.get("equal", 0),
        "batch_count": usage.get("whole", 0) + usage.get("regional", 0) + usage.get("equal", 0),
        "ledger_sha256": hashlib.sha256(pathlib.Path(ledger_path).read_bytes()).hexdigest(),
        "test_ledger_sha256": (hashlib.sha256(pathlib.Path(test_ledger_path).read_bytes()).hexdigest()
                                if test_ledger_path and pathlib.Path(test_ledger_path).exists() else None),
    }


def build(work, refs, teacher, preds, r008_private, strict_clock_path=None,
          ledger_path=None, test_ledger_path=None, cases=None, predictions=None):
    credits, info = strict_weights(r008_private)
    W = _w_for_work(work, credits)
    out = {"r008_parser": info}
    preds_by_slot = {p["slot"]: p for p in preds}
    if strict_clock_path:
        clock = _read_json(strict_clock_path)
        out["strict_clock"] = {
            "schema": clock.get("schema"), "decision": clock.get("decision"),
            "historical_sum_ns": clock.get("historical_sum_ns"),
            "e_reconciled": clock.get("e_reconciled"),
            "strict_first_is_c5": clock.get("strict_first_is_c5"),
            "views": {view: {
                "E_ms": values.get("strict", {}).get("wall_ms"),
                "F_ms": values.get("strict", {}).get("screen_ms"),
                "W_ms": next((r.get("W_ms") for r in values.get("strict", {}).get("rows", [])
                              if r.get("code") == "C5"), None),
                "hits": next((r.get("hits") for r in values.get("strict", {}).get("rows", [])
                              if r.get("code") == "C5"), None),
                "clean": next((r.get("clean") for r in values.get("strict", {}).get("rows", [])
                               if r.get("code") == "C5"), None),
                "c_star_ms": next((r.get("break_even_ms") for r in values.get("strict", {}).get("rows", [])
                                   if r.get("code") == "C5"), None),
                "ideal_c_star_ms": next((r.get("ideal_break_even_ms") for r in values.get("strict", {}).get("rows", [])
                                         if r.get("code") == "C5"), None),
                "W_over_E": values.get("strict_on_real_E", {}).get("W_over_E"),
            } for view, values in clock.get("views", {}).items()},
        }
        c5 = out["strict_clock"]["views"]["ALL"]["W_ms"]
        out["strict_clock"]["computed_C5_W_ms"] = sum(W.values())
        out["strict_clock"]["matches_computed_C5_W"] = (
            c5 is not None and abs(c5 - sum(W.values())) < 1e-6)
    out["W_total_ms"] = {view: sum(W[r["slot"]] for r in work if r["group"] in groups)
                         for view, groups in W_GROUPS.items()}
    # Accepted-set historical values.
    accepted = [p["slot"] for p in preds if p["group"] in ("H", "L")
                and p["arms"]["RM"]["state"] == "accept"]
    aq = [s for s in accepted if refs[s]["reference_state"] == "accept"]
    unbound = [s for s in accepted if refs[s]["reference_state"] != "accept"]
    out["accepted_HL"] = {
        "A": len(accepted), "A_q": len(aq), "unbound": len(unbound),
        "unbound_reasons": dict(Counter(refs[s]["reference_reason"] for s in unbound)),
        "W_total_ms": sum(W[s] for s in accepted),
        "W_accept_ref_ms": sum(W[s] for s in aq),
        "W_unbound_ms": sum(W[s] for s in unbound),
        "realizable_ms": {str(p): p / 100 * sum(W[s] for s in accepted) for p in (50, 75, 100)},
        "realizable_H": {str(p): p / 100 * sum(W[s] for s in accepted if preds_by_slot[s]["group"] == "H")
                         for p in (50, 75, 100)},
        "realizable_L": {str(p): p / 100 * sum(W[s] for s in accepted if preds_by_slot[s]["group"] == "L")
                         for p in (50, 75, 100)},
        "W_stats": stats([W[s] for s in accepted]),
    }
    out["accepted_HL"]["realizable_ms"] = {k: round(v, 6) for k, v in out["accepted_HL"]["realizable_ms"].items()}
    out["accepted_HL"]["realizable_H"] = {k: round(v, 6) for k, v in out["accepted_HL"]["realizable_H"].items()}
    out["accepted_HL"]["realizable_L"] = {k: round(v, 6) for k, v in out["accepted_HL"]["realizable_L"].items()}
    teacher_by_slot = {t["slot"]: t for t in teacher}
    costs = {}
    for view in ("HL", "ALL"):
        groups = W_GROUPS[view]
        rows = _view_rows(preds, groups)
        costs[view] = _derive_cost_summary(
            _cost_metrics(rows, preds_by_slot, teacher_by_slot, refs, W), groups, preds, refs)
    out["cost_views"] = costs
    out["net_saving"] = costs["HL"]["net_saving"]
    out["net_saving_all"] = costs["ALL"]["net_saving"]
    if ledger_path:
        out["budget"] = budget_audit(ledger_path, test_ledger_path,
                                      cases or [], predictions or preds)
    out["missing_costs"] = [
        "R009 full CPU screening", "rule segmentation and equal slicing",
        "crop and PNG encoding", "join/validation/decision", "route switching/fallback",
        "model load/warmup", "end-to-end online assembly", "M whole-region forward timing",
    ]
    return out
