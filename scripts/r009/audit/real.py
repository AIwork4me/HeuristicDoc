"""Read-only audit of the sealed R009 C5 references, arms and paired metrics."""
from __future__ import annotations

from collections import Counter, defaultdict
import math
import unicodedata

from .validators import require, ratio


VIEWS = {
    "Z": ("Z",), "Adapt": ("Adapt",), "H": ("H",), "L": ("L",), "X": ("X",),
    "DISC": ("Z", "Adapt"), "HL": ("H", "L"), "MAIN": ("Z", "Adapt", "H", "L"),
    "ALL": ("Z", "Adapt", "H", "L", "X"),
}
GROUPS = ("Z", "Adapt", "H", "L", "X")
ARMS = ("T", "R", "M", "RM", "RM_open", "M_split")
SUPERSCRIPTS = set("⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿⁱᵢⱼᵏᵐᵒᵖˣʸᶻ")
SUBSCRIPTS = set("₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎ₐₑₕᵢⱼₖₗₘₙₒₚᵣₛₜᵤᵥₓ")


def text_ok(value):
    if type(value) is not str or not value.strip():
        return False
    try:
        value.encode("utf-8")
    except UnicodeError:
        return False
    return "\x00" not in value and "\ufffd" not in value


def _canonical(text, quality):
    return quality.canonical(text) if text_ok(text) else ""


def _arm_decision(row, quality, arm_name, producer):
    state = row.get("state")
    if state == "accept":
        return ({"state": "accept", "producer": producer, "text": row["text"]}
                if text_ok(row.get("text")) else
                {"state": "error", "producer": None, "text": None})
    if state == "error":
        return {"state": "error", "producer": None, "text": None}
    return {"state": "abstain", "producer": None, "text": None}


def build_quality_arms(qrows, teacher, preds, rm_arm="RM", m_arm="M", quality=None):
    if quality is None:
        from .synthetic import load_frozen_modules
        _, quality = load_frozen_modules()
    arms = {"T": [], "R": [], "M": [], "RM": []}
    for q in qrows:
        slot = q["slot"]
        t = teacher[slot]
        if t["state"] == "accept" and text_ok(t.get("text")):
            arms["T"].append({"slot": slot, "page": q["page"], "source": q["source"],
                              "state": "accept", "producer": "T", "text": t["text"]})
        else:
            arms["T"].append({"slot": slot, "page": q["page"], "source": q["source"],
                              "state": "error", "producer": None, "text": None})
        arms["R"].append({"slot": slot, "page": q["page"], "source": q["source"],
                          "state": "abstain", "producer": None, "text": None})
        p = preds[slot]["arms"]
        arms["M"].append({"slot": slot, "page": q["page"], "source": q["source"],
                          **_arm_decision(p[m_arm], quality, "M", "M")})
        arms["RM"].append({"slot": slot, "page": q["page"], "source": q["source"],
                           **_arm_decision(p[rm_arm], quality, "RM", "RM")})
    return arms


def score_rows(qrows, teacher, preds, quality, *, rm_arm="RM", m_arm="M",
               draws=1, seed=20270101):
    manifest = [{"slot": r["slot"], "page": r["page"], "source": r["source"]} for r in qrows]
    refs = [{"slot": r["slot"], "page": r["page"], "source": r["source"], "gt": r["gt"]}
            for r in qrows]
    arms = build_quality_arms(qrows, teacher, preds, rm_arm=rm_arm, m_arm=m_arm,
                              quality=quality)
    strata = {r["source"]: r["group"] for r in qrows}
    return quality.score(manifest, refs, arms, strata=strata, draws=draws, seed=seed)


def _accept_all(arm, row, teacher_slot):
    if arm == "T":
        return teacher_slot["state"] == "accept" and text_ok(teacher_slot.get("text"))
    if arm == "R":
        return False
    return row["arms"][arm]["state"] == "accept"


def _metric_fields(report):
    c = report["counts"]
    return {
        "Q": c["n"], "accept_q": c["accept"], "correct_accept": c["correct"],
        "own_em": report["own_em"], "own_cer": report["own_cer"],
        "accepted_em": report["accepted_em"], "accepted_cer": report["accepted_cer"],
        "replay_em": report["replay_em"], "replay_cer": report["replay_cer"],
        "fallback_q": c["abstain"] + c["error"], "judge_error": c["error"],
        "abstain": c["abstain"], "lost": c["lost"], "fixed": c["fixed"],
        "recovered_failure": c["recovered_failure"], "critical_lost": c["critical_lost"],
        "t_correct": c["t_correct"], "accepted_t_correct": c["accepted_t_correct"],
        "accepted_chars": c["accepted_chars"], "total_chars": c["chars"],
        "lost_with_critical_change": c["lost_with_critical_change"],
        "counts": c,
    }


def _source_metrics(qrows, teacher, preds, refs, quality, arm="RM"):
    by_source = defaultdict(lambda: Counter())
    for q in qrows:
        slot = q["slot"]
        gt = quality.canonical(q["gt"])
        t = _canonical(teacher[slot].get("text") if teacher[slot]["state"] == "accept" else "", quality)
        p = preds[slot]["arms"][arm]
        v = _canonical(p.get("text") if p["state"] == "accept" else "", quality)
        final = v or t
        t_ok = t == gt
        final_ok = final == gt
        tcrit = bool(t) and quality.critical(t) == quality.critical(gt)
        fcrit = bool(final) and quality.critical(final) == quality.critical(gt)
        by_source[q["source"]].update({
            "q": 1, "t_correct": int(t_ok), "final_correct": int(final_ok),
            "fixed": int(bool(t) and not t_ok and final_ok),
            "recovered_failure": int(not t and final_ok),
            "lost": int(t_ok and not final_ok),
            "critical_lost": int(tcrit and not fcrit),
        })
    for value in by_source.values():
        value["net_correct"] = value["final_correct"] - value["t_correct"]
    return by_source


def _view_summary(work, qrows, refs, teacher, preds, quality, names):
    all_rows = [r for r in work if r["group"] in names]
    base = score_rows(qrows, teacher, preds, quality, draws=1)
    open_score = score_rows(qrows, teacher, preds, quality, rm_arm="RM_open", draws=1)
    ms_score = score_rows(qrows, teacher, preds, quality, m_arm="M_split", draws=1)
    reports = {
        "T": base["arms"]["T"], "R": base["arms"]["R"], "M": base["arms"]["M"],
        "RM": base["arms"]["RM"], "RM_open": open_score["arms"]["RM"],
        "M_split": ms_score["arms"]["M"],
    }
    # Ensure the same denominator and the judge's conservation identity.
    for arm in ("RM", "RM_open", "M_split"):
        counts = reports[arm]["counts"]
        expected = (counts["t_correct"] - counts["lost"] + counts["fixed"]
                    + counts["recovered_failure"])
        require(counts["final_correct"] == expected, f"{arm} conservation failed")
    arm_rows = []
    pre_by_arm = {a: 0 for a in ARMS}
    for arm in ARMS:
        report = reports[arm]
        fields = _metric_fields(report)
        a_all = sum(_accept_all(arm, preds[p["slot"]], teacher[p["slot"]])
                    for p in all_rows)
        pre = sum(preds[r["slot"]]["arms"]["M_split"].get("reason") == "model_ValueError"
                  for r in qrows) if arm == "M_split" else 0
        if arm == "M_split":
            pre_by_arm[arm] = pre
        fields.update({
            "arm": arm, "N": len(all_rows), "A_all": a_all,
            "Q": len(qrows), "Q_sources": len({r["source"] for r in qrows}),
            "preforward_errors_q": pre,
        })
        arm_rows.append(fields)
    accepted_unbound = Counter(
        refs[r["slot"]]["reference_reason"] for r in all_rows
        if refs[r["slot"]]["reference_state"] != "accept"
        and preds[r["slot"]]["arms"]["RM"]["state"] == "accept")
    q_sources = {r["source"] for r in qrows}
    a_q_rows = [r for r in qrows if preds[r["slot"]]["arms"]["RM"]["state"] == "accept"]
    return {
        "N": len(all_rows), "Q": len(qrows), "Q_sources": len(q_sources),
        "Q_pages": len({r["page"] for r in qrows}),
        "N_pages": len({r["page"] for r in all_rows}),
        "A_q_sources": len({r["source"] for r in a_q_rows}),
        "A_RM": sum(preds[r["slot"]]["arms"]["RM"]["state"] == "accept" for r in all_rows),
        "A_q_RM": len(a_q_rows),
        "accepted_unbound_reasons": {str(k): v for k, v in accepted_unbound.items()},
        "arms": arm_rows,
        "preforward_errors_Q": pre_by_arm["M_split"],
        "bootstrap_raw": base["paired"] if base["draws"] > 1 else None,
    }


def _length_bucket(text):
    n = len(text)
    if n <= 10:
        return "1-10"
    if n <= 20:
        return "11-20"
    if n <= 40:
        return "21-40"
    if n <= 80:
        return "41-80"
    if n <= 160:
        return "81-160"
    return ">160"


def _script(text):
    cjk = any("\u3400" <= ch <= "\u9fff" or "\uf900" <= ch <= "\ufaff" for ch in text)
    latin = any(ch.isascii() and ch.isalpha() for ch in text)
    if cjk and latin:
        return "mixed"
    if cjk:
        return "zh"
    return "en"


def _has_script(text):
    return any(ch in SUPERSCRIPTS or ch in SUBSCRIPTS or ch in "^_" for ch in text)


def _symbol_digit(text):
    digit = any(ch.isdigit() for ch in text)
    symbol = any(unicodedata.category(ch)[0] in "PS" for ch in text)
    if digit and symbol:
        return "digits+symbols"
    if digit:
        return "digits_only"
    if symbol:
        return "symbols_only"
    return "neither"


def _aspect_bucket(w, h):
    a = (w / h) if h else None
    if a is None:
        return "unknown"
    if a < 1:
        return "<1"
    if a < 2:
        return "1-2"
    if a < 4:
        return "2-4"
    if a < 8:
        return "4-8"
    return ">=8"


def _plan_bucket(pred):
    plan = pred.get("plan") or {}
    if plan.get("boxes") and plan.get("risk") == "propose":
        return str(len(plan["boxes"]))
    return "no_plan"


def _layout_risk(pred):
    risk = (pred.get("plan") or {}).get("risk")
    if risk in ("cell_gutters", "shared_gutter", "long_rule"):
        return "table_or_gutter_proxy"
    if risk == "propose":
        return "propose"
    return "other_reject"


def _summary_for_subset(qrows, refs, teacher, preds, quality):
    base = score_rows(qrows, teacher, preds, quality, draws=1)
    t, rm = base["arms"]["T"], base["arms"]["RM"]
    rm_c = rm["counts"]
    t_c = t["counts"]
    return {
        "Q": len(qrows),
        "Q_sources": len({r["source"] for r in qrows}),
        "T_em": t["own_em"], "T_correct": t_c["correct"],
        "T_chars": t_c["chars"], "T_cer": t["own_cer"],
        "RM_accept": rm_c["accept"], "RM_correct": rm_c["correct"],
        "RM_own_em": rm["own_em"], "RM_own_cer": rm["own_cer"],
        "RM_replay_em": rm["replay_em"], "RM_replay_cer": rm["replay_cer"],
        "accepted_chars": rm_c["accepted_chars"], "total_chars": rm_c["chars"],
        "accepted_char_ratio": ratio(rm_c["accepted_chars"], rm_c["chars"]),
        "lost": rm_c["lost"], "critical_lost": rm_c["critical_lost"],
    }


def _bootstrap_summary(quality, qrows, teacher, preds, *, rm_arm="RM", m_arm="M",
                       draws=2000, seed=20270101):
    result = score_rows(qrows, teacher, preds, quality, rm_arm=rm_arm, m_arm=m_arm,
                        draws=draws, seed=seed)
    return {"draws": draws, "seed": seed, "paired": result["paired"]}


def reference_summary(work, refs, teacher, preds, page_manifest):
    by_slot = {r["slot"]: r for r in refs}
    c5_pages = {r["page"] for r in work}
    c5_count = Counter(r["page"] for r in work)
    out = {
        "pages": len(page_manifest),
        "c5_pages": len(c5_pages),
        "pages_without_c5": sum(r.get("c5", 0) == 0 for r in page_manifest),
        "all_c5": len(work),
        "manifest_c5_sum": sum(r.get("c5", 0) for r in page_manifest),
        "manifest_ok": all(r.get("c5", 0) == c5_count.get(r["page"], 0) for r in page_manifest),
        "reference_reasons": dict(Counter(
            f"{r['reference_state']}:{r['reference_reason']}" for r in refs)),
        "narrow_accept": sum(r["reference_state"] == "accept" and r["narrow"] for r in refs),
    }
    q_all = [r for r in work if by_slot[r["slot"]]["reference_state"] == "accept"]
    out["Q"] = len(q_all)
    out["Q_sources"] = len({r["source"] for r in q_all})
    out["Q_narrow"] = sum(by_slot[r["slot"]]["narrow"] for r in q_all)
    out["Q_narrow_sources"] = len({r["source"] for r in q_all if by_slot[r["slot"]]["narrow"]})
    out["accepted_unbound_reasons"] = dict(Counter(
        by_slot[r["slot"]]["reference_reason"] for r in work
        if by_slot[r["slot"]]["reference_state"] != "accept"
        and preds[r["slot"]]["arms"]["RM"]["state"] == "accept"))
    out["groups"] = {}
    for name, names in VIEWS.items():
        rows = [r for r in work if r["group"] in names]
        qrows = [r for r in rows if by_slot[r["slot"]]["reference_state"] == "accept"]
        accepted = [r for r in rows if preds[r["slot"]]["arms"]["RM"]["state"] == "accept"]
        aq = [r for r in accepted if by_slot[r["slot"]]["reference_state"] == "accept"]
        out["groups"][name] = {
            "N": len(rows), "Q": len(qrows),
            "Q_sources": len({r["source"] for r in qrows}),
            "Q_pages": len({r["page"] for r in qrows}),
            "A": len(accepted), "A_q": len(aq),
            "A_sources": len({r["source"] for r in accepted}),
            "A_q_sources": len({r["source"] for r in aq}),
            "A_unbound": len(accepted) - len(aq),
            "unbound_reasons": dict(Counter(
                by_slot[r["slot"]]["reference_reason"] for r in accepted
                if by_slot[r["slot"]]["reference_state"] != "accept")),
        }
    return out


def sensitivity_analysis(qrows, refs, teacher, preds, quality, page_rows=None):
    """Narrow reference, cross-group duplicates, and drop-largest-positive-source."""
    out = {}
    narrow = [r for r in qrows if refs[r["slot"]]["narrow"]]
    if narrow:
        out["narrow"] = {"rows": len(narrow), "summary": _summary_for_subset(
            narrow, refs, teacher, preds, quality)}
    # Cross-group duplicate crop pixels.  Only drop identities that occur in >1 group.
    if page_rows is not None:
        groups_by_sha = defaultdict(set)
        for r in page_rows:
            groups_by_sha[r["crop_sha256"]].add(r["group"])
        dup = {h for h, gs in groups_by_sha.items() if len(gs) > 1}
        dup_q = [r for r in qrows if r["crop_sha256"] not in dup]
        out["cross_group_duplicate"] = {
            "duplicate_crop_hashes": len(dup),
            "duplicate_slots_all": sum(r["crop_sha256"] in dup for r in page_rows),
            "dropped_q": len(qrows) - len(dup_q),
            "summary": _summary_for_subset(dup_q, refs, teacher, preds, quality),
        }
    source_metrics = _source_metrics(qrows, teacher, preds, refs, quality)
    if source_metrics:
        top_source, top = max(
            source_metrics.items(),
            key=lambda pair: (pair[1]["net_correct"], pair[1]["fixed"],
                              pair[1]["critical_lost"] * -1, pair[0]))
        kept = [r for r in qrows if r["source"] != top_source]
        out["drop_largest_positive_source"] = {
            "definition": "source net_correct = final_correct - t_correct",
            "source_group": next(r["group"] for r in qrows if r["source"] == top_source),
            "source_q": top["q"], "source_t_correct": top["t_correct"],
            "source_final_correct": top["final_correct"],
            "source_fixed": top["fixed"], "source_recovered_failure": top["recovered_failure"],
            "source_lost": top["lost"], "source_net_correct": top["net_correct"],
            "source_critical_lost": top["critical_lost"],
            "dropped_q": len(qrows) - len(kept),
            "summary": _summary_for_subset(kept, refs, teacher, preds, quality),
        }
        out["source_top5"] = [
            {"group": next(r["group"] for r in qrows if r["source"] == s),
             "q": c["q"], "t_correct": c["t_correct"],
             "final_correct": c["final_correct"], "fixed": c["fixed"],
             "lost": c["lost"], "net_correct": c["net_correct"],
             "critical_lost": c["critical_lost"]}
            for s, c in sorted(source_metrics.items(),
                               key=lambda p: (-p[1]["net_correct"], -p[1]["fixed"], p[0]))[:5]
        ]
    return out


def _diag_compare(candidate, gt, quality, mode):
    if candidate is None or not text_ok(candidate) or not text_ok(gt):
        return False
    c, g = quality.canonical(candidate), quality.canonical(gt)
    if mode == "strict":
        return c == g
    if mode == "ignore_newline":
        return c.replace("\n", "") == g.replace("\n", "")
    if mode == "ignore_space":
        return c.replace(" ", "") == g.replace(" ", "")
    if mode == "normalize_whitespace":
        return "".join(c.split()) == "".join(g.split())
    raise ValueError(mode)


def assembly_diagnostics(qrows, teacher, preds, quality):
    """Real-data assembly diagnostics.  Strict metrics remain unchanged."""
    from .synthetic import load_frozen_modules
    policy0, _ = load_frozen_modules()
    n = len(qrows)
    out = {
        "scope": "H+L Q; strict metrics unchanged",
        "line_level_em": None,
        "line_level_reason": "no independent per-line truth in H+L reference",
        "all_lines_correct_region_wrong": "UNKNOWN",
        "all_lines_reason": "region GT is not a frozen line-level transcription",
        "accepted": {}, "T_and_RM": {}, "rejected": {},
    }
    accepted = [q for q in qrows if preds[q["slot"]]["arms"]["RM"]["state"] == "accept"]
    out["accepted"]["n"] = len(accepted)
    for mode in ("strict", "ignore_newline", "ignore_space", "normalize_whitespace"):
        out["accepted"][mode] = sum(
            _diag_compare(preds[q["slot"]]["arms"]["RM"].get("text"), q["gt"], quality, mode)
            for q in accepted)
    out["accepted"]["gt_has_newline"] = sum("\n" in q["gt"] for q in accepted)
    out["accepted"]["strict_correct_with_gt_newline"] = sum(
        preds[q["slot"]]["arms"]["RM"].get("text") == q["gt"] and "\n" in q["gt"] for q in accepted)
    out["accepted"]["newline_only_wrong"] = sum(
        _diag_compare(preds[q["slot"]]["arms"]["RM"].get("text"), q["gt"], quality, "ignore_newline")
        and not _diag_compare(preds[q["slot"]]["arms"]["RM"].get("text"), q["gt"], quality, "strict")
        for q in accepted)
    out["accepted"]["critical_agreement"] = sum(
        text_ok(preds[q["slot"]]["arms"]["RM"].get("text"))
        and quality.critical(quality.canonical(preds[q["slot"]]["arms"]["RM"]["text"]))
        == quality.critical(quality.canonical(q["gt"])) for q in accepted)
    # Candidate text before the final accept/reject rule.
    correct_rejected = 0
    wrong_accepted = 0
    join_space_accepted = 0
    join_space_only = 0
    order_swapped = 0
    for q in qrows:
        slot = q["slot"]
        arm = preds[slot]["arms"]["RM"]
        dec = [d.get("text") or "" for d in preds[slot].get("decoded", [])]
        candidate = policy0.join_lines(dec) if dec and all(t.strip() for t in dec) else None
        if arm["state"] == "accept" and candidate is not None:
            exact = candidate == q["gt"]
            wrong_accepted += int(not exact)
            raw_concat = "".join(dec)
            if candidate != raw_concat:
                join_space_accepted += 1
                if raw_concat == q["gt"].replace("\n", ""):
                    join_space_only += 1
            gt_lines = q["gt"].split("\n")
            if (len(dec) == len(gt_lines)
                    and sorted("".join(x.split()) for x in dec)
                    == sorted("".join(x.split()) for x in gt_lines)
                    and any("".join(a.split()) != "".join(b.split())
                            for a, b in zip(dec, gt_lines))):
                order_swapped += 1
        elif arm["state"] != "accept" and candidate is not None:
            correct_rejected += int(candidate == q["gt"])
    out["rejected"] = {
        "candidate_correct_but_rejected": correct_rejected,
        "candidate_wrong_but_accepted": wrong_accepted,
    }
    out["accepted"]["join_added_separator"] = join_space_accepted
    out["accepted"]["join_added_separator_only"] = join_space_only
    out["accepted"]["line_order_swap_detected"] = order_swapped
    # T and RM replay on the fixed Q denominator.
    for mode in ("strict", "ignore_newline", "ignore_space", "normalize_whitespace"):
        t_ok = 0
        rm_ok = 0
        t_acc_ok = 0
        for q in qrows:
            slot = q["slot"]
            t = teacher[slot]
            tv = t.get("text") if t["state"] == "accept" else None
            p = preds[slot]["arms"]["RM"]
            rv = p.get("text") if p["state"] == "accept" else None
            final = rv or tv
            t_ok += _diag_compare(tv, q["gt"], quality, mode)
            rm_ok += _diag_compare(final, q["gt"], quality, mode)
            if p["state"] == "accept":
                t_acc_ok += _diag_compare(rv, q["gt"], quality, mode)
        out["T_and_RM"][mode] = {"Q": n, "T": t_ok, "RM_replay": rm_ok,
                                 "RM_accepted": t_acc_ok}
    out["note"] = ("Diagnostics only. Hyphen, mixed-script boundary, digit, punctuation "
                   "and unit causes cannot be separated from OCR without line truth; "
                   "they remain UNKNOWN.")
    return out


def _critical_flags(t_text, final_text, quality):
    tc = quality.critical(quality.canonical(t_text)) if text_ok(t_text) else ""
    fc = quality.critical(quality.canonical(final_text)) if text_ok(final_text) else ""
    flags = {"pure_newline": tc != fc and tc.replace("\n", "") == fc.replace("\n", "")}
    sign = set("+−-")
    decimal = set(".．")
    percent = set("%％")
    currency = set("¥￥$€£")
    formula = set("=∑√∫^_{}|<>≤≥≠≈±×÷")
    units = ("mm", "cm", "km", "kg", "mg", "mL", "USD", "CNY", "RMB",
             "°C", "℃", "元", "毫米", "厘米", "千克", "公斤")
    def proj(chars):
        return "".join(ch for ch in tc if ch in chars), "".join(ch for ch in fc if ch in chars)
    flags["sign"] = proj(sign)[0] != proj(sign)[1]
    flags["decimal"] = proj(decimal)[0] != proj(decimal)[1]
    flags["percent"] = proj(percent)[0] != proj(percent)[1]
    flags["currency_amount"] = proj(currency)[0] != proj(currency)[1]
    flags["digit"] = "".join(ch for ch in tc if ch.isdigit()) != "".join(ch for ch in fc if ch.isdigit())
    flags["super_sub"] = ("".join(ch for ch in tc if ch in SUPERSCRIPTS or ch in SUBSCRIPTS)
                          != "".join(ch for ch in fc if ch in SUPERSCRIPTS or ch in SUBSCRIPTS))
    flags["formula"] = proj(formula)[0] != proj(formula)[1]
    flags["unit"] = any((u in tc) != (u in fc) for u in units)
    special = sign | decimal | percent | currency | formula | SUPERSCRIPTS | SUBSCRIPTS
    ordinary = "".join(ch for ch in tc if unicodedata.category(ch)[0] == "P" and ch not in special)
    ordinary_f = "".join(ch for ch in fc if unicodedata.category(ch)[0] == "P" and ch not in special)
    flags["punctuation"] = ordinary != ordinary_f
    # Whole-line omission proxy: final equals concatenation of a proper subset
    # of baseline lines (whitespace ignored).
    lines = [("".join(x.split())) for x in t_text.splitlines() if x.strip()]
    f = "".join(final_text.split())
    missing = False
    if len(lines) > 1:
        for mask in range(1, (1 << len(lines)) - 1):
            text = "".join(lines[i] for i in range(len(lines)) if mask & (1 << i))
            if text == f:
                missing = True
                break
    flags["missing_line"] = missing
    return flags


def critical_breakdown(qrows, teacher, preds, quality):
    counter = Counter()
    per = lambda: Counter()
    tot = per()
    lost_flags = per()
    crit_flags = Counter()
    for q in qrows:
        slot = q["slot"]
        gt = quality.canonical(q["gt"])
        t = teacher[slot]
        tv = quality.canonical(t["text"]) if t["state"] == "accept" and text_ok(t.get("text")) else ""
        p = preds[slot]["arms"]["RM"]
        rv = quality.canonical(p["text"]) if p["state"] == "accept" and text_ok(p.get("text")) else ""
        final = rv or tv
        t_ok = tv == gt
        final_ok = final == gt
        lost = t_ok and not final_ok
        tcrit = bool(tv) and quality.critical(tv) == quality.critical(gt)
        fcrit = bool(final) and quality.critical(final) == quality.critical(gt)
        critical_lost = tcrit and not fcrit
        if lost:
            counter["lost"] += 1
            for k, v in _critical_flags(tv, final, quality).items():
                lost_flags[k] += int(bool(v))
        if critical_lost:
            counter["critical_lost"] += 1
            for k, v in _critical_flags(tv, final, quality).items():
                crit_flags[k] += int(bool(v))
        if lost and critical_lost:
            counter["lost_and_critical_lost"] += 1
        if lost and t_ok and not fcrit:
            counter["lost_with_critical_change"] += 1
    t_correct = sum(
        teacher[q["slot"]]["state"] == "accept"
        and teacher[q["slot"]].get("text") == q["gt"] for q in qrows)
    tcrit_correct = sum(
        teacher[q["slot"]]["state"] == "accept" and text_ok(teacher[q["slot"]].get("text"))
        and quality.critical(quality.canonical(teacher[q["slot"]]["text"]))
        == quality.critical(quality.canonical(q["gt"])) for q in qrows)
    return {
        "counts": dict(counter),
        "t_correct": t_correct, "t_critical_correct": tcrit_correct,
        "lost_rate": ratio(counter["lost"], t_correct),
        "critical_lost_rate": ratio(counter["critical_lost"], tcrit_correct),
        "critical_lost_factors": dict(crit_flags),
        "lost_factors": {k: v for k, v in lost_flags.items()},
        "note": ("factors are non-exclusive string-difference diagnostics; pure_newline "
                 "and other flags may overlap. No semantic correctness claim is made."),
    }


def build(work, refs, teacher_rows, predictions, page_manifest, quality=None):
    if quality is None:
        from .synthetic import load_frozen_modules
        _, quality = load_frozen_modules()
    refs = {r["slot"]: r for r in refs}
    teacher = {r["slot"]: r for r in teacher_rows}
    preds = {r["slot"]: r for r in predictions}
    require(len(work) == len(refs) == len(teacher) == len(preds) == 4887, "sealed C5 table sizes")
    ref_summary = reference_summary(work, list(refs.values()), teacher, preds, page_manifest)
    views = {}
    for name, names in VIEWS.items():
        qrows = [{**r, "gt": refs[r["slot"]]["gt"]} for r in work
                 if r["group"] in names
                 and refs[r["slot"]]["reference_state"] == "accept"]
        views[name] = _view_summary(work, qrows, refs, teacher, preds, quality, names)
    hlq = [{**r, "gt": refs[r["slot"]]["gt"]} for r in work
           if r["group"] in ("H", "L")
           and refs[r["slot"]]["reference_state"] == "accept"]
    # Paired H+L bootstrap, including the rollback and ablation arms.
    boot = {
        "primary": _bootstrap_summary(quality, hlq, teacher, preds),
        "rm_open": _bootstrap_summary(quality, hlq, teacher, preds, rm_arm="RM_open"),
        "msplit": _bootstrap_summary(quality, hlq, teacher, preds, m_arm="M_split"),
    }
    # Stratified descriptive table for H+L (all Q with reference).
    strata = defaultdict(list)
    for q in hlq:
        slot = q["slot"]
        gt = refs[slot]["gt"]
        pred = preds[slot]
        strata["band"].append((_plan_bucket(pred), q))
        strata["script"].append((_script(gt), q))
        strata["aspect"].append((_aspect_bucket(q["width"], q["height"]), q))
        strata["symbols"].append((_symbol_digit(gt), q))
        strata["super_sub"].append(("yes" if _has_script(gt) else "no", q))
        strata["layout_proxy"].append((_layout_risk(pred), q))
        strata["length"].append((_length_bucket(gt), q))
    table = []
    for dimension, pairs in strata.items():
        grouped = defaultdict(list)
        for key, row in pairs:
            grouped[key].append(row)
        for key, rows in sorted(grouped.items()):
            if not rows:
                continue
            summary = _summary_for_subset(rows, refs, teacher, preds, quality)
            table.append({"dimension": dimension, "bucket": key, **summary})
    sensitivity = sensitivity_analysis(hlq, refs, teacher, preds, quality, work)

    # Arm intersection / union accounting on H+L Q and RM-open Oracle bound.
    slots = [r["slot"] for r in hlq]
    accepts = {a: {s for s in slots if preds[s]["arms"][a]["state"] == "accept"}
               for a in ("M", "M_split", "RM", "RM_open")}
    correct = {a: {s for s in slots if s in accepts[a]
                   and preds[s]["arms"][a].get("text") == refs[s]["gt"]}
               for a in accepts}
    pairs = {}
    for i, a in enumerate(accepts):
        for b in list(accepts)[i + 1:]:
            common = accepts[a] & accepts[b]
            pairs[f"{a}&{b}"] = {
                "both_accept": len(common),
                "both_correct": len(correct[a] & correct[b]),
                "only_first_correct": len(correct[a] - correct[b]),
                "only_second_correct": len(correct[b] - correct[a]),
                "common_accept_same_raw_text": sum(
                    preds[s]["arms"][a].get("text") == preds[s]["arms"][b].get("text")
                    for s in common),
                "common_accept_different_raw_text": sum(
                    preds[s]["arms"][a].get("text") != preds[s]["arms"][b].get("text")
                    for s in common),
            }
    patterns = Counter()
    for s in slots:
        patterns[tuple(int(s in correct[a]) for a in ("M", "M_split", "RM", "RM_open"))] += 1
    oracle_slots = correct["RM_open"]
    t_correct_set = {s for s in slots if teacher[s]["state"] == "accept"
                     and teacher[s].get("text") == refs[s]["gt"]}
    tcrit_correct = {s for s in slots if teacher[s]["state"] == "accept"
                     and text_ok(teacher[s].get("text"))
                     and quality.critical(quality.canonical(teacher[s]["text"]))
                     == quality.critical(quality.canonical(refs[s]["gt"]))}
    open_tcorrect = set(accepts["RM_open"]) & t_correct_set
    oracle = {
        "open_accept": len(accepts["RM_open"]), "open_correct": len(oracle_slots),
        "open_accepted_t_correct": len(open_tcorrect),
        "open_accepted_t_correct_and_final_correct": len(oracle_slots & t_correct_set),
        "open_accepted_t_correct_but_wrong": len(open_tcorrect - oracle_slots),
        "open_correct_but_t_wrong": len(oracle_slots - t_correct_set),
        "correct_sets": {k: len(v) for k, v in correct.items()},
        "correct_union": len(set().union(*correct.values())),
        "correct_intersection": len(set.intersection(*correct.values())),
        "patterns": {"".join(map(str, k)): v for k, v in sorted(patterns.items())},
        "pairwise": pairs,
        "rm_accept_subset_rm_open": len(accepts["RM"]) == len(accepts["RM"] & accepts["RM_open"]),
        "rm_new_q_candidates": len(accepts["RM_open"] - accepts["RM"]),
        "rm_new_q_correct": len(oracle_slots - correct["RM"]),
        "rm_new_q_correct_rate": ratio(len(oracle_slots - correct["RM"]),
                                       len(accepts["RM_open"] - accepts["RM"])),
        "targets": {
            "Q": len(slots), "min_U_for_5pct": math.ceil(.05 * len(slots)),
            "t_correct": len(t_correct_set),
            "max_lost_for_1pct": math.floor(.01 * len(t_correct_set)),
            "current_lost_rm": sum(
                s in t_correct_set and preds[s]["arms"]["RM"]["state"] == "accept"
                and preds[s]["arms"]["RM"].get("text") != refs[s]["gt"] for s in slots),
            "current_critical_lost_rm": sum(
                s in tcrit_correct and preds[s]["arms"]["RM"]["state"] == "accept"
                and quality.critical(quality.canonical(preds[s]["arms"]["RM"]["text"]))
                != quality.critical(quality.canonical(refs[s]["gt"])) for s in slots),
        },
    }
    oracle["targets"]["lost_to_eliminate"] = max(
        0, oracle["targets"]["current_lost_rm"] - oracle["targets"]["max_lost_for_1pct"])
    oracle["oracle_keep_correct_only"] = {
        "A_q": len(oracle_slots), "U": len(oracle_slots),
        "U_over_Q": ratio(len(oracle_slots), len(slots)),
        "lost": 0, "critical_lost": 0,
        "accepted_t_correct": len(oracle_slots & t_correct_set),
        "final_correct": len(t_correct_set | oracle_slots),
        "fixed": len(oracle_slots - t_correct_set),
    }
    return {
        "reference": ref_summary, "views": views, "bootstrap": boot,
        "strata_HL": table, "sensitivity_HL": sensitivity,
        "intersections_HL": oracle, "oracle_open_HL": oracle,
        "assembly_HL": assembly_diagnostics(hlq, teacher, preds, quality),
        "critical_breakdown_HL": critical_breakdown(hlq, teacher, preds, quality),
    }
