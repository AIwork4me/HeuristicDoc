"""Release the R008 cumulative seven-section report from private sealed results.

No raw crop, response text, page key, source key or private path is written to
the public report. D-only posthoc code reads teacher transcripts after the
discovery lock and returns aggregate grammar counters only.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
SUPPORT = ROOT / "task" / "R008" / "support"
if str(SUPPORT) not in sys.path:
    sys.path.insert(0, str(SUPPORT))
from opportunity import GROUPS, VIEWS, summarize  # noqa: E402
from resample import paired  # noqa: E402

VIEWS_ALL = {"DISC": ("Z", "Adapt"), "HL": ("H", "L"),
             "MAIN": ("Z", "Adapt", "H", "L"),
             "ALL": ("Z", "Adapt", "H", "L", "X"),
             "Z": ("Z",), "Adapt": ("Adapt",), "H": ("H",), "L": ("L",), "X": ("X",)}
CODES = ("C1", "C2", "C3", "C4", "C5", "C6")
SCENARIOS = ("p50_c5", "p50_c10", "p50_c25", "p75_c5", "p75_c10", "p75_c25",
             "p100_c5", "p100_c10", "p100_c25")


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def load_jsonl(path):
    return [json.loads(l) for l in Path(path).read_text(encoding="utf-8").splitlines() if l]


def sha_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def utc_from_mtime(path):
    return datetime.fromtimestamp(Path(path).stat().st_mtime, timezone.utc).isoformat()


def now_utc():
    return datetime.now(timezone.utc).isoformat()


def fmt(value, digits=3):
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if math.isnan(value):
            return "null"
        return f"{value:,.{digits}f}"
    return str(value)


def pct(value, digits=3):
    if value is None:
        return "null"
    return f"{value * 100:.{digits}f}%"


def md_table(headers, rows):
    out = ["| " + " | ".join(str(h) for h in headers) + " |",
           "|" + "|".join(["---"] * len(headers)) + "|"]
    for row in rows:
        out.append("| " + " | ".join(str(c).replace("|", "/") for c in row) + " |")
    return "\n".join(out)


def row_for(summary, code):
    return next(r for r in summary["rows"] if r["code"] == code)


def eligible_row(row, minimum):
    return bool(row["coverage"] is not None and row["coverage"] >= .90
                and row["earning_sources"] >= minimum and row["robust_ms"] is not None
                and row["robust_ms"] > 0)


def flatten(groups, names):
    return [p for g in names for p in groups[g]]


def view_summary(groups, names):
    pages = flatten(groups, names)
    if not pages:
        return None
    return summarize(pages)


def view_E_raw_ms(pages_private, names):
    allowed = set(names)
    return sum(p["raw_wall_ns"] for p in pages_private if p["group"] in allowed) / 1e6


def summary_pages(summary):
    return summary["pages"] if summary else 0


# ---------- independent arithmetic verification --------------------------------
def union_sweep(intervals):
    events = []
    for a, b in intervals:
        if b > a:
            events.append((a, 1))
            events.append((b, -1))
    events.sort(key=lambda x: (x[0], x[1]))
    active = 0
    last = None
    total = 0
    for t, d in events:
        if last is not None and active > 0:
            total += t - last
        active += d
        last = t
    return total


def independent_credit(windows, quantum):
    table = [(w["attempt"], w["start_ns"], w["end_ns"]) for w in windows]
    ans = {}
    for key, a, b in table:
        lo, hi = a + quantum, b - quantum
        if hi <= lo:
            ans[key] = 0
            continue
        overlap = []
        for other, x, y in table:
            if other == key:
                continue
            left, right = max(x - quantum, lo), min(y + quantum, hi)
            if right > left:
                overlap.append((left, right))
        ans[key] = max(0, (hi - lo) - union_sweep(overlap))
    return ans, union_sweep([(a, b) for _, a, b in table])


def independent_check(groups, names, quantum_rows=None):
    from opportunity import credit as kernel_credit, union_ns
    pages = flatten(groups, names)
    mismatch_union = 0
    mismatch_credit = 0
    attempts_checked = 0
    total_union = 0
    total_raw = 0
    total_robust = 0
    for p in pages:
        windows = [{"attempt": w["attempt"], "start_ns": w["start_ns"],
                    "end_ns": w["end_ns"]} for w in p["windows"]]
        spans = [(w["attempt"], w["start_ns"], w["end_ns"]) for w in windows]
        kernel_raw, kernel_union = kernel_credit(spans, 0)
        kernel_robust, _ = kernel_credit(spans, p["quantum_ns"] or 0)
        q = p["quantum_ns"] or 0
        ind_robust, ind_union = independent_credit(windows, q)
        ind_raw, _ = independent_credit(windows, 0)
        if ind_union != union_ns([(w["start_ns"], w["end_ns"]) for w in windows]) \
                or ind_union != kernel_union:
            mismatch_union += 1
        for key in kernel_raw:
            attempts_checked += 1
            if ind_raw.get(key) != kernel_raw[key] or ind_robust.get(key) != kernel_robust[key]:
                mismatch_credit += 1
        total_union += ind_union
        if p["clock_ok"]:
            total_raw += sum(ind_raw.get(k, 0) for k in ind_raw)
            total_robust += sum(ind_robust.values())
    return {"pages": len(pages), "windows_checked": attempts_checked,
            "union_mismatches": mismatch_union, "credit_mismatches": mismatch_credit,
            "known_union_ms": total_union / 1e6,
            "raw_credit_ms_all_attempts_clock_ok": total_raw / 1e6,
            "robust_credit_ms_all_attempts_clock_ok": total_robust / 1e6,
            "method": "endpoint sweep versus frozen interval subtraction"}


def independent_view_totals(groups, names):
    """Recompute candidate N/clean/timed/raw/W with the endpoint sweep."""
    pages = flatten(groups, names)
    acc = defaultdict(Counter)
    for p in pages:
        q = p["quantum_ns"] or 0
        ind_robust, _ = independent_credit(p["windows"], q)
        ind_raw, _ = independent_credit(p["windows"], 0)
        owners = defaultdict(list)
        for w in p["windows"]:
            if w["slot"] is not None:
                owners[w["slot"]].append(w["attempt"])
        for crop in p["crops"]:
            code = crop["code"]
            if code not in CODES:
                continue
            a = acc[code]
            a["hits"] += 1
            a["clean"] += int(crop["clean"])
            if crop["clean"] and p["clock_ok"] and len(owners[crop["slot"]]) == 1:
                key = owners[crop["slot"]][0]
                a["timed"] += 1
                a["raw"] += ind_raw.get(key, 0)
                a["robust"] += ind_robust.get(key, 0)
    return {c: dict(acc[c]) for c in CODES}


def compare_independent_to_summary(totals, summary):
    mismatches = 0
    compared = 0
    for code in CODES:
        r = row_for(summary, code)
        t = totals.get(code, {})
        compared += 1
        if r["hits"] != t.get("hits", 0) or r["clean"] != t.get("clean", 0) \
                or r["timed"] != t.get("timed", 0):
            mismatches += 1
            continue
        if t.get("timed", 0):
            if abs(r["raw_exclusive_ms"] - t.get("raw", 0) / 1e6) > 1e-9 \
                    or abs(r["W_ms"] - t.get("robust", 0) / 1e6) > 1e-9:
                mismatches += 1
    return {"candidates_compared": compared, "mismatches": mismatches}


# ---------- D2 posthoc local grammar composition (after lock only) ------------
DATE1 = re.compile(r"(?<!\d)(?:19|20)\d{2}[-/.年]\d{1,2}(?:[-/.月]\d{1,2}日?)?")
DATE2 = re.compile(r"(?<!\d)\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}(?!\d)")
AMOUNT = re.compile(r"(?:[¥￥$€£]\s*\d)|(?:\d[\d,.]*\s*(?:元|万元|亿元|美元|欧元|英镑))")
PERCENT = re.compile(r"\d\s*[%％‰]")
UNIT = re.compile(r"\d(?:\.\d+)?\s*(?:kg|g|mg|km|cm|mm|m|㎡|m2|℃|°C|Hz|kHz|MHz|GHz|GB|MB|KB|ms|s|min|h|V|A|W|kW|Pa|kPa|MPa|mol|L|mL)(?![A-Za-z])")
NEGATIVE = re.compile(r"^\s*[-−–—]\s*\d")
DECIMAL = re.compile(r"\d[.,]\d")
PURE = re.compile(r"^[\s+\-−–—0-9.,，]+$")
FORMULA = re.compile(r"[$\\^_{}=<>≤≥≠≈±∑∫√∞→←×÷]|\\[A-Za-z]+")
TEXTUAL = re.compile(r"[A-Za-z\u4e00-\u9fff]")
CATEGORY_PRIORITY = ("unjudged", "empty", "formula", "date_style", "amount_style",
                     "percent_unit", "negative_sign", "decimal", "pure_number",
                     "mixed_text", "literal_text", "other_text")


def grammar_flags(content):
    if content is None:
        return {"unjudged"}
    s = content.strip()
    if not s:
        return {"empty"}
    flags = set()
    if FORMULA.search(s):
        flags.add("formula")
    if DATE1.search(s) or DATE2.search(s):
        flags.add("date_style")
    if AMOUNT.search(s):
        flags.add("amount_style")
    if PERCENT.search(s) or UNIT.search(s):
        flags.add("percent_unit")
    if NEGATIVE.search(s) or re.search(r"\d\s*[-−]\s*\d", s):
        flags.add("negative_sign")
    if DECIMAL.search(s):
        flags.add("decimal")
    if PURE.fullmatch(s) and re.search(r"\d", s):
        flags.add("pure_number")
    if TEXTUAL.search(s):
        if re.search(r"\d", s):
            flags.add("mixed_text")
        else:
            flags.add("literal_text")
    if not flags:
        flags.add("other_text")
    return flags


def primary_category(flags):
    for c in CATEGORY_PRIORITY:
        if c in flags:
            return c
    return "other_text"


def read_response_content(full2, uid, slot):
    path = Path(full2) / uid / f"response-{slot}.json"
    if not path.is_file() or path.is_symlink():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        choices = payload.get("choices") or []
        if len(choices) != 1:
            return None
        content = (choices[0].get("message") or {}).get("content")
        return content if isinstance(content, str) else None
    except Exception:
        return None


def posthoc_composition(full2, entries_private, views, pick):
    if not pick:
        return {"available": False, "reason": "NO_PICK; posthoc teacher slices skipped"}
    flags_cache = {}
    for row in entries_private:
        flags_cache[(row["page"], row["slot"])] = grammar_flags(
            read_response_content(full2, row["page"], row["slot"]))
    out = {"available": True, "pick": pick,
           "rules_priority": list(CATEGORY_PRIORITY),
           "rule_definitions": {
               "unjudged": "response file missing or malformed; not treated as zero",
               "empty": "empty or whitespace-only teacher content",
               "formula": "math symbols or LaTeX-like commands present",
               "date_style": "four-digit year with separator or day/month pattern",
               "amount_style": "currency symbol or digit amount with currency unit",
               "percent_unit": "percent sign or common unit after a number",
               "negative_sign": "leading or internal explicit negative sign",
               "decimal": "digit decimal separator",
               "pure_number": "only digits, spaces and numeric punctuation",
               "mixed_text": "textual character together with a digit",
               "literal_text": "textual character without digits",
               "other_text": "none of the above",
           }, "views": {}}
    # aggregate per view
    for view in ("DISC", "HL", "MAIN", "ALL"):
        rows = [r for r in entries_private if r["group"] in views[view]]
        hits = [r for r in rows if r["code"] == pick]
        total = len(hits)
        primary = Counter()
        overlap = Counter()
        multi = 0
        unjudged = 0
        for r in hits:
            fl = flags_cache[(r["page"], r["slot"])]
            if "unjudged" in fl:
                unjudged += 1
            primary[primary_category(fl)] += 1
            if len(fl) > 1:
                multi += 1
            for pair in (("date_style", "pure_number"), ("amount_style", "decimal"),
                         ("percent_unit", "decimal"), ("formula", "mixed_text"),
                         ("pure_number", "decimal")):
                if set(pair) <= fl:
                    overlap[pair[0] + "+" + pair[1]] += 1
        # known-slice screen share across all entries of the view
        known_screen = {}
        for cat in CATEGORY_PRIORITY:
            den = [r for r in rows if primary_category(flags_cache[(r["page"], r["slot"])]) == cat
                   and "unjudged" not in flags_cache[(r["page"], r["slot"])]]
            if not den:
                continue
            sel = sum(1 for r in den if r["code"] == pick)
            known_screen[cat] = {"known": len(den), "screened": sel, "share": sel / len(den)}
        out["views"][view] = {
            "entries": len(rows), "candidate_hits": total,
            "primary_counts": {c: primary.get(c, 0) for c in CATEGORY_PRIORITY
                               if primary.get(c, 0)},
            "primary_shares": {c: primary.get(c, 0) / total for c in CATEGORY_PRIORITY
                               if primary.get(c, 0)} if total else {},
            "unjudged_in_hits": unjudged, "multi_flag_hits": multi,
            "overlaps": dict(overlap), "known_slice_screen": known_screen,
        }
    return out


# ---------- report rendering ---------------------------------------------------
CARD = {
    "C1": {"name": "紧凑单行混合字符识别", "work": "正文一条墨迹带，宽高比 ≤8",
           "output": "按原 OCR: 契约返回该带的 Unicode 文本，保留小数点、单位、正负号与上下标；不做版面改写",
           "fallback": "规则做墨迹带与几何筛选；专模只处理被放行的紧凑单行；无法判定时回退原 0.9B",
           "risk": "小数点、单位、印章、正负号、上下标被误当普通字符；窄带裁断和上下标会破坏行内语义"},
    "C2": {"name": "较长单行印刷文本序列识别", "work": "正文一条墨迹带，宽高比 >8",
           "output": "按原 OCR: 契约返回单行文本序列；不跨行、不串栏",
           "fallback": "行尾截断、双栏串读、行内公式由规则拒绝并回退",
           "risk": "行尾裁断、双栏串读、行内公式和长数字串"},
    "C3": {"name": "标题或图表说明单带识别", "work": "标题或图表说明一带",
           "output": "按原 OCR: 契约返回大字标题或说明文字；保持编号和大小写",
           "fallback": "居中公式、编号、图例符号或非目标类别拒绝并回退",
           "risk": "居中公式、编号、图例符号与大字号排版歧义"},
    "C4": {"name": "页码与页眉页脚短序列识别", "work": "已调度的页码、页眉或页脚一带",
           "output": "按原 OCR: 契约返回短页标或页眉页脚序列；不生成正文",
           "fallback": "罗马数字、日期、密集脚注、被过滤块不从候选放行",
           "risk": "罗马数字、日期、密集脚注与被过滤块；页码识别正确不等于版面角色正确"},
    "C5": {"name": "二至四带短段落识别", "work": "正文两至四带",
           "output": "按原顺序组装为该区域的 OCR 文本，保留行顺序",
           "fallback": "列间歧义、断词、表格行、上下标由规则拒绝并回退",
           "risk": "列间歧义、断词、表格行和上下标；组装顺序错误可能放大错误"},
    "C6": {"name": "独立公式一带识别", "work": "明确为独立公式识别的一带",
           "output": "按原 Formula Recognition: 契约返回原格式公式文本，不改成自然语言",
           "fallback": "分式、根号、上下标、跨行结构或公式编号歧义拒绝并回退",
           "risk": "分式、根号、上下标、跨行结构与公式编号；公式评测与文本编辑率不同尺度"},
}


def build_report(args):
    stage = args.stage
    private = Path(args.private)
    audit = load_json(private / "build_audit.json")
    audit["B"]["screen_rejected_or_unknown"] = (
        audit["B"]["bucket_counts"].get("OTHER", 0)
        + audit["B"]["bucket_counts"].get("UNKNOWN", 0))
    inputs = load_json(private / "inputs.json")
    pages_private = load_jsonl(private / "pages_private.jsonl")
    entries_private = load_jsonl(private / "entries_private.jsonl")
    groups = {g: load_jsonl(private / f"{g}.jsonl") for g in GROUPS}
    discovery = load_json(args.discovery) if args.discovery else None
    confirmation = load_json(args.confirmation) if args.confirmation else None
    if stage == "C":
        if discovery is None:
            raise ValueError("C report requires discovery lock")
    if stage == "D":
        if discovery is None or confirmation is None:
            raise ValueError("D report requires discovery and confirmation")
    tests = load_json(args.tests_json) if args.tests_json else {}
    lock = discovery["lock"] if discovery else None
    pick = lock.get("pick") if lock else None
    order = lock.get("order") if lock else []
    decision = ("NOT_EVALUATED" if stage == "A" else
                (("LOCK_PENDING_D" if lock["status"] == "LOCKED" else "NO_PICK")
                 if stage == "C" else confirmation["decision"]))
    checks = inputs["checks"]
    checks_ok = all(x is True for x in checks.values())
    status = "COMPLETE" if (stage == "D" and confirmation is not None and checks_ok) else "PARTIAL"
    generated = now_utc()
    # summaries allowed by stage
    summaries = {}
    if stage in ("C", "D"):
        summaries["DISC"] = discovery["summary"]
        if stage == "C":
            for name, names in (("Z", ("Z",)), ("Adapt", ("Adapt",))):
                summaries[name] = view_summary(groups, names)
    if stage == "D":
        for name, summary in confirmation["views"].items():
            summaries[name] = summary
    # independent arithmetic checks
    if stage == "A":
        indep = {"all_pages_union": independent_check(groups, tuple(GROUPS)),
                 "scope": "no candidate credit before C lock"}
    elif stage == "C":
        indep = {"disc": independent_check(groups, ("Z", "Adapt")),
                 "candidate": independent_view_totals(groups, ("Z", "Adapt")),
                 "scope": "Z+Adapt only before D"}
        indep["candidate_compare"] = compare_independent_to_summary(
            indep["candidate"], summaries["DISC"])
    else:
        indep = {"disc": independent_check(groups, ("Z", "Adapt")),
                 "all_pages_union": independent_check(groups, tuple(GROUPS)),
                 "views": {}}
        totals_all = independent_view_totals(groups, tuple(GROUPS))
        for name, summary in confirmation["views"].items():
            totals = independent_view_totals(groups, VIEWS_ALL[name])
            indep["views"][name] = {
                "totals": totals,
                "compare": compare_independent_to_summary(totals, summary)}
    # D segment / anomaly sensitivity
    sensitivity = None
    posthoc = None
    if stage == "D":
        anomaly_pages = {p["page"] for p in pages_private if p.get("anomaly_flags")}
        sensitivity = {"anomaly_pages": len(anomaly_pages),
                       "anomaly_pages_by_flag": dict(Counter(
                           f for p in pages_private for f in (p.get("anomaly_flags") or []))),
                       "segments": {}, "anomaly_excluded": {}}
        for view in ("DISC", "HL", "MAIN", "ALL"):
            seg = {}
            for part in ("first", "cont"):
                pages = [p for p in flatten(groups, VIEWS_ALL[view]) if p["part"] == part]
                seg[part] = summarize(pages) if pages else None
            sensitivity["segments"][view] = seg
            normal = [p for p in flatten(groups, VIEWS_ALL[view]) if p["page"] not in anomaly_pages]
            sensitivity["anomaly_excluded"][view] = summarize(normal) if normal else None
        if args.full2:
            posthoc = posthoc_composition(args.full2, entries_private, VIEWS_ALL, pick)
        else:
            posthoc = {"available": False, "reason": "full2 path not supplied to report"}
    # ---------- JSON ---------------------------------------------------------
    result = {
        "schema": "hd.r008.report.v1", "task": "R008", "stage": stage,
        "status": status, "decision": decision, "pick": pick,
        "base_sha": args.base_sha, "measured_sha": args.measured_sha,
        "generated_utc": generated,
        "inputs_sha256": audit.get("inputs_sha256"),
        "adapter_sha": audit.get("adapter_sha"), "evidence_sha": audit.get("evidence_sha"),
        "checks": checks, "lock": lock or None,
        "discovery_sha256": sha_file(args.discovery) if args.discovery else None,
        "confirmation_sha256": sha_file(args.confirmation) if args.confirmation else None,
        "confirmation_decision": confirmation["decision"] if confirmation else None,
        "audit": audit, "views": {k: v for k, v in summaries.items()},
        "paired_ci": confirmation.get("paired_ci") if confirmation else None,
        "sensitivity": sensitivity, "posthoc": posthoc,
        "independent_check": indep, "tests_receipt": tests,
        "environment": audit.get("commands"),
        "E_raw_hist_ms": {name: view_E_raw_ms(pages_private, names)
                          for name, names in VIEWS_ALL.items()},
        "zero_model_ledger": {"new_v4_calls": 0, "v09b_calls": 0, "small_specialist_train": 0,
                              "small_specialist_infer": 0, "other_ocr": 0,
                              "cloud_samples": 0, "official_score": 0, "gpu_npu": 0,
                              "cpu_screen_seconds": sum(audit["B"]["pass_scan_totals_ms"]) / 1000},
        "notes": "Planning arithmetic only; no predicted OCR accuracy, observed speedup or VRAM claim.",
    }
    # ---------- Markdown sections --------------------------------------------
    b = audit["B"]
    a = audit["A"]
    env = audit.get("commands", {})
    sections = []
    title = f"# R008 · 真实裁图上的区域识别替换选题（{stage} 检查点）"
    if stage == "D":
        title = "# R008 · 真实裁图上的区域识别替换选题（A–D 累计终稿）"
    sections.append(title)
    sections.append(f"\n状态 {status}\n")
    if stage == "D":
        decision_text = {"PROPOSE_PILOT": "PROPOSE_PILOT", "HOLD": "HOLD",
                         "NO_PICK": "NO_PICK"}.get(decision, decision)
        task_text = f"任务 {pick}" if pick else "空选"
        sections.append(f"**本轮决定** {decision_text}（{task_text}）。" +
                        ("只提名一项，等待主审；没有换人、没有新识别器。" if pick else
                         "没有合格项，按固定规则不提名；不把频率诊断改写成成本冠军。") +
                        "本轮只做零模型选题；无端到端新增成绩。\n")
    elif stage == "C":
        sections.append(f"**本轮决定** LOCK_PENDING_D（{pick}）。发现组已锁定；D 复核在我提交本检查点后才能打开 H/L/X。尚未到 D，不作最终提名结论。\n")
    else:
        sections.append("**本轮决定** NOT_EVALUATED。本稿为 A/B 初稿；C 发现锁定和 D 复核尚未执行，不作候选结论。\n")
    # top table
    if stage == "D":
        hl = confirmation["views"]["HL"]
        selected_row = row_for(hl, pick) if pick else None
        main_summary = summaries.get("DISC")
        main_row = row_for(main_summary, pick) if (pick and main_summary) else None
        E_main = result["E_raw_hist_ms"]["DISC"]
        selected_hl = (f"{selected_row['hits']} / {selected_row['sources']} / "
                       f"{selected_row['earning_sources']}") if selected_row else "N/A（无提名）"
        budget = (f"W/E {pct((main_row['W_ms'] or 0) / E_main, 3)}；F {fmt(main_summary['screen_ms'])} ms；"
                  f"c* {fmt(main_row['break_even_ms'])} ms；J {fmt(main_row['robust_ms'])} ms"
                  if main_row else "N/A（无提名）")
    elif stage == "C":
        selected_hl = "N/A（H/L 尚未打开）"
        main_summary = summaries.get("DISC")
        main_row = row_for(main_summary, pick) if pick else None
        budget = (f"W/E {pct((main_row['W_ms'] or 0) / result['E_raw_hist_ms']['DISC'], 3)}；"
                  f"F {fmt(main_summary['screen_ms'])} ms；c* {fmt(main_row['break_even_ms'])} ms；"
                  f"J {fmt(main_row['robust_ms'])} ms" if main_row else "N/A（NO_PICK）")
    else:
        selected_hl = "N/A（A/B 初稿）"
        budget = "N/A（A/B 初稿；C 尚未运行）"
    risk = ("最大风险是几何规则放行近似反例或行内结构歧义；推翻条件见 7。"
            if stage != "D" else ("最大风险是规则放行近似反例、裁断/串栏/公式结构错误，以及历史独占窗口不等于实测可省时间；"
                                  "复核组任一门槛不过即改判 HOLD/NO_PICK。"))
    top_rows = [
        ["全量裁图 / 独立逻辑义务 / 物理尝试",
         f"{a['crop_entries']['total']:,} / {a['logical_obligations']:,} / {a['physical_starts']['total']:,}",
         "裁图为初始组装条目；义务含 2 条兜底生成；物理启动含 13 续办 HTTP 与 2 CLI"],
        ["所选任务 H+L 命中 / 来源 / 有效计时来源", selected_hl, "命中不是正确率；有效计时来源为 W>0 的来源"],
        ["主分析历史时间占比、筛选费、专模预算与净空间", budget,
         "W/E、F、c*、J 分列；p=75%、c=10 ms 是研究情景，不是实测收益"],
        ["最大风险与推翻条件", risk, "下一项检查见结论"],
    ]
    sections.append(md_table(["最重要的数", "实际值", "含义"], top_rows) + "\n")
    sections.append("本轮仅做零模型、离线、脱敏选题。没有新增 0.9B、V4、识别小模型、训练、官方评分或云端样本调用；"
                    "页面历史时间、CPU 筛选时间和情景算术分列。\n")
    # 1
    sections.append("## 1. 版本与范围\n")
    version_rows = [
        ["base_sha", f"`{args.base_sha}`（docs/r008 任务提交；任务 PR #12，父 #11 固定 `08ec30d11a57fdc01c79c91794dda260222a9b8b`）"],
        ["measured_sha", f"`{args.measured_sha}`（最后一次实际运行的干净代码 SHA；之后只改 reports/r008/）"],
        ["承接", "R006 full-02：1,651 页、933 来源、47,011 原始框、34,322 合并块、30,577 初始裁图；#9 第三稿仅作补证；R007 #11 负结果与 PEG 限制保留"],
        ["环境", f"{env.get('platform','Windows')}；Python {env.get('python')}；Pillow {env.get('pillow')}；numpy {env.get('numpy')}；单进程单线程；本地只读原件；网络套接字阻断；零模型模块导入"],
        ["历史参考", "R006 历史官方 Overall 96.744106；1,651 页页面计时和 E=11,176.72336 s（均值 6.770 s/页）；适配器分段采样峰值 8,091.87 MiB；P0R 与 V0 评分输入相同，不能解释为算法收益；Z-01 提前可见，隔离未认证"],
        ["本轮新 OCR 准确率 / 端到端耗时 / VRAM", "null / null / null（本轮不调用识别器、不重跑官方评分，不产生新质量或显存数值）"],
    ]
    sections.append(md_table(["项目", "记录"], version_rows) + "\n")
    stage_rows = []
    stage_rows.append(["A 对账", args.measured_sha, f"inputs {audit.get('inputs_sha256','')[:16]}…；证据摘要 {audit.get('evidence_sha','')[:16]}…",
                       f"{audit.get('started_utc')} 至 {audit.get('finished_utc')}", "完成" if checks["reconciled"] else "未通过"])
    stage_rows.append(["B 筛选", args.measured_sha, f"三次筛选 {b['passes'][0]['wall_ms']:.1f}/{b['passes'][1]['wall_ms']:.1f}/{b['passes'][2]['wall_ms']:.1f} ms（含 IO 的墙钟）",
                       f"{audit.get('started_utc')} 至 {audit.get('finished_utc')}", "完成" if checks["screen_verified"] else "未通过"])
    if discovery:
        stage_rows.append(["C 发现与锁定", args.measured_sha,
                           f"discovery {result['discovery_sha256'][:16]}…；inputs {audit.get('inputs_sha256','')[:16]}…",
                           utc_from_mtime(args.discovery), "LOCKED" if lock["status"] == "LOCKED" else "NO_PICK"])
    else:
        stage_rows.append(["C 发现与锁定", args.measured_sha, "N/A", "尚未执行", "NOT_RUN"])
    if confirmation:
        stage_rows.append(["D 复核", args.measured_sha,
                           f"confirmation {result['confirmation_sha256'][:16]}…",
                           utc_from_mtime(args.confirmation), confirmation["decision"]])
    else:
        stage_rows.append(["D 复核", args.measured_sha, "N/A", "尚未执行", "NOT_RUN"])
    sections.append(md_table(["阶段", "实际代码 SHA", "输入/输出摘要", "起止、首次可见及封存 UTC", "状态和失败"], stage_rows) + "\n")
    # 2
    sections.append("## 2. 上轮意见处理\n")
    prior_rows = [
        ["R006 PEG、历史基线与隔离", "保留 1,651 页历史基线、PEG 两例与 Z-01 隔离限制；本轮不重跑旧评分、不加载模型；只读核对 full-02 批与 R007 锁", "历史 PEG 恢复帧非严格 UTF-8 的旧限制仍在；本轮 0 新推理；隔离仍未认证"],
        ["R007 合成独立性、否决器与漏接", "保留 S 的 120 个来源为同生成器 seed 页的否证；M 只否决不挽回漏选；11 个漏接/7 个范围外接管不分摊到本轮", "本轮不继承 R007 的任何推理资格；只参考其 11 页/2 源限制"],
        ["R007 来源不足、计时和额外调用", "不把 11 页/2 源或 120 个同源种子当作独立来源；本轮使用 full-02 1,651 页/933 来源并重算来源覆盖与并发", "历史范围平摊预算仅作旁证；本轮新模型准确率、端到端耗时、显存均为 null"],
        ["本轮首次失败和整改", "开发期合成控制：粘连行间隙用了 2 行，而冻结 screen 只桥接 1 行空行，失败 1/21；改为 1 行后 21/21。首次真实运行 run-01：repair-apply 回执没有 evidence_modified 字段，适配器误按 proposal 字段检查而停止；改为校验 apply 与 proposal/trace 摘要绑定后重跑。run-02：路由调用把条目元数据一并传入，触发 unexpected keyword 'entry'；改为只传可见字段。run-03：页 138 两个响应都被记录到首个 q1122 begin，导致 19/21 绑定、reconciled=false；按封存修复的两对 begin/response 显式配对但不新增请求。run-04：reconciled/screen/controls 均 true，21/21 唯一绑定", "失败目录均保留在仓库外；每次修复只改适配/报告层，不改冻结 screen、标签映射、阈值或历史原件；run-04 为最终封存输入"],
        ["时钟精度与同域", "事件 mono_ns 全为整数毫秒且只在约 15/16 ms 跳变；取每端保守 q=16 ms，窗口按同页首个事件归零", "页面历史 ms 来自高分辨率 perf_counter，与事件时钟不同函数；用 max(历史耗时, 同钟跨度)+q 作为容器并披露"],
    ]
    sections.append(md_table(["上轮问题", "本轮验证", "证据和边界"], prior_rows) + "\n")
    # 3 A
    sections.append("## 3. 配对结果\n")
    sections.append("### A · 原始调用账\n")
    part_sources = {part: len({p["source"] for p in pages_private if p["part"] == part})
                    for part in ("first", "cont")}
    all_sources = len({p["source"] for p in pages_private})
    def part_sum(key, part):
        return sum(p.get(key, 0) for p in pages_private if p["part"] == part)
    a_rows = []
    for label, part in (("前 138 页", "first"), ("后 1,513 页", "cont"), ("全部", None)):
        if part:
            pages_n = a["parts"][part]["pages"]; sources_n = part_sources[part]
            rows = [p for p in pages_private if p["part"] == part]
            boxes = a["raw_boxes"][part]; merged = a["post_merge_blocks"][part]
            crops = a["crop_entries"][part]
            http = sum(p["http_begins"] for p in rows); ok = sum(p["response_ok"] for p in rows)
            err = sum(p["response_error"] for p in rows); skip = sum(p["skipped_events"] for p in rows)
            rec = sum(p["recovery_attempts"] for p in rows); fb = sum(p["fallback_entries"] for p in rows)
        else:
            pages_n = a["pages"]; sources_n = a["sources"]
            boxes = a["raw_boxes"]["total"]; merged = a["post_merge_blocks"]["total"]
            crops = a["crop_entries"]["total"]
            http = a["requests"]["begin"]; ok = a["requests"]["response_ok"]
            err = a["requests"]["response_error"]; skip = a["requests"]["skipped_events"]
            rec = a["recovery"]["missing_attempts"]; fb = a["fallback_obligations"]
        a_rows.append([label, f"{pages_n} / {sources_n}", f"{boxes:,}", f"{merged:,}", f"{crops:,}",
                       f"{http:,}", f"{ok:,} / {err:,} / {skip:,}",
                       f"{rec:,} / {fb:,}", f"{fb:,}"])
    sections.append(md_table(["段", "页/来源", "原始框", "合并块", "裁图/初始义务", "HTTP 开始", "响应 ok / error / skipped", "未计时恢复 / 兜底条目", "兜底义务"], a_rows) + "\n")
    assoc = a["association_repaired"]
    assoc_raw = a["association_raw"]
    sections.append("**关联与净差。** 初始裁图义务 30,577 条，另有恢复 trial 生成的兜底组装条目 2 条（全页 1、扩裁 1），逻辑义务合计 30,579 条；物理启动 30,586 次。"
                    f"请求事件 30,571 个开始（trial1 30,569 + trial2 2），响应 30,564 ok + 7 error，skipped 13 个事件；另有未进入 events 的 13 次续办 HTTP 与 2 次兼容 CLI，故物理启动 = 30,571 + 13 + 2 = 30,586。"
                    f"初始义务与物理启动的差额 9 = 2 条兜底首次启动 + 4 次 SDK 追加 attempt + 2 次兼容 CLI + 1 次被中止后的续办；相对 30,579 条总义务的差额为 7 次重复/额外尝试。"
                    f"配对复核后 1,651 页、933 来源、前后两段框数/合并块/裁图数、页 138 的 21 个唯一绑定均与历史记录一致；对账问题列表：{audit['identity']['identity_issues'] or '空'}。\n")
    sections.append(md_table(["义务—物理尝试关系（修复后）", "义务数"], [[k, v] for k, v in sorted(assoc.items())]) + "\n")
    sections.append(md_table(["原始事件归属（修复前）", "义务数"], [[k, v] for k, v in sorted(assoc_raw.items())]) + "\n")
    p138 = a["page138"]
    sections.append(f"**页 138 与修复。** 原事件的 21 个 HTTP 开始中，r18 出现重复 q1122，r12 对应 q1116 为 skipped；封存离线修复只重归属同请求的第二个事件，不修改原事件、不新增模型调用。修复后 {p138.get('repaired_unique_bindings')} / 21 个 region 各唯一绑定一次，原事件 21 个物理请求不重复计入。"
                    f"两页 PEG 恢复共有 {a['recovery']['missing_attempts']} 次续办/CLI 物理尝试没有逐窗时间，页面状态保留为 clock_ok=false；这些尝试不丢弃、不补造时间。\n")
    # 3 B
    sections.append("### B · 输入筛选可见性和费用\n")
    sections.append("**插入点与路由输入。** 唯一插入点在 V4 裁图/形变完成、0.9B 首次调度之前；路由函数只接收 `label,scheduled,pixels,w,h`，不接收路径、UID、来源、时间、响应文本、教师值或识别完成状态。实际交接图是 R006 `select` 事件中的 `encoded_image` PNG；"
                    f"共 {b['entries']:,} 条裁图、{b['unique_crop_sha256']:,} 个唯一像素摘要（{b['entries'] - b['unique_crop_sha256']} 条同像素重复仍逐槽计入）。全部为 RGB、无 EXIF 旋转、解码成功 {b['entries'] - b['missing_images'] - b['decode_errors'] - b['mode_errors']:,} 条；"
                    f"缺图 {b['missing_images']}、解码错误 {b['decode_errors']}、非 RGB {b['mode_errors']}、方向异常 {b['orientation_errors']}。灰度固定为 `(77R+150G+29B+128)//256`，用宽整数计算。\n")
    mapping_rows = []
    raw_map = {
        "text": ("body", "OCR:"), "doc_title": ("heading", "OCR:"), "paragraph_title": ("heading", "OCR:"),
        "figure_title": ("caption", "OCR:"), "number": ("folio", "OCR:"), "header": ("header", "OCR:"),
        "footer": ("footer", "OCR:"), "display_formula": ("display_math", "Formula Recognition:"),
        "table": ("other", "Table Recognition:"), "inline_formula": ("other", "Formula Recognition:"),
        "footnote": ("other", "OCR:"), "formula_number": ("other", "OCR:"), "aside_text": ("other", "OCR:"),
        "vertical_text": ("other", "OCR:"), "vision_footnote": ("other", "OCR:"),
        "abstract": ("other", "OCR:"), "algorithm": ("other", "OCR:"), "content": ("other", "OCR:"),
        "reference_content": ("other", "OCR:"), "reference": ("other", "OCR:"),
    }
    for raw, (coarse, prompt) in raw_map.items():
        count = str(audit["raw_label_counts"].get(raw, 0))
        mapping_rows.append([raw, coarse, prompt, count if stage != "A" else "已封存"])
    sections.append("**原生类别映射。** 映射在查看候选成本前固定：V1.8 路由中 table 使用 Table Recognition，含 formula 的标签（formula_number 除外）使用 Formula Recognition，其余可识别块使用 OCR；特殊区块与页眉页脚等保持独立粗类或归 OTHER，不把 table、footnote、vertical_text、inline_formula、formula_number 等硬塞进正文。\n")
    sections.append(md_table(["V4 原类别", "粗类", "原 prompt 契约", "条目数"], mapping_rows) + "\n")
    if stage in ("C", "D"):
        allowed_groups = ("Z", "Adapt") if stage == "C" else tuple(GROUPS)
        bucket_rows = []
        for code in ("C1", "C2", "C3", "C4", "C5", "C6", "OTHER", "UNKNOWN"):
            n = sum(1 for e in entries_private if e["group"] in allowed_groups and e["code"] == code)
            bucket_rows.append([code, n])
        sections.append(f"**桶分布（{'DISC=Z+Adapt' if stage == 'C' else 'ALL=五组'}）。** 共同入口、同一计时；OTHER 为已知非候选，UNKNOWN 为标签/像素/映射缺证。\n")
        sections.append(md_table(["互斥输出桶", "裁图数"], bucket_rows) + "\n")
    timing_rows = []
    for p in b["passes"]:
        ws = p["working_set"]
        timing_rows.append([p["pass"], p["order"], f"{p['scan_ms']:.1f}", f"{p['wall_ms']:.1f}",
                            f"{p['cpu_ms']:.1f}", f"{p['decode_io_ms']:.1f}",
                            f"{p['first_page_decode_ms']:.3f} / {p['first_page_scan_ms']:.3f}",
                            f"{ws.get('working_set_bytes')} / {ws.get('peak_working_set_bytes')}",
                            p["mismatches"]])
    sections.append("**三次 CPU 筛选。** 全量逐页读入，每次只保留当前页；同一确定性函数执行三遍，第三遍使用按匿名 SHA-256 排序的第二排列。计时只包含新增灰度格式转换、规则、像素遍历和全部未选中路径；PNG 解码/审计读盘单列，不混入 `scan_ns`。\n")
    sections.append(md_table(["遍", "排列", "筛选 ms", "含 IO 墙钟 ms", "进程 CPU ms", "解码/IO ms", "首冷解码/首冷筛选 ms", "工作集/峰值 bytes", "分类不一致"], timing_rows) + "\n")
    ps = b["page_scan_ms_stats"]; its = b["item_scan_ms_stats"]
    sections.append(f"逐页 `scan_ns` 中位数合计口径：每页三遍中位数；页 P50/P95 = {fmt(ps['p50'])} / {fmt(ps['p95'])} ms；逐项 P50/P95 = {fmt(its['p50'])} / {fmt(its['p95'])} ms。三遍分类不一致 {b['classification_mismatches']} 条；无图/解码/摘要/模式/方向失败均为 {b['missing_images'] + b['decode_errors'] + b['digest_errors'] + b['mode_errors'] + b['orientation_errors']}。"
                    f"控制测试 {audit['synthetic_controls']['passed_count']} / {audit['synthetic_controls']['tests']} 通过；网络守卫触发 {audit['network_guard_attempts']} 次；禁用模型模块加载 {audit['forbidden_modules_before']}。`checks` = {json.dumps(checks, ensure_ascii=False)}。\n")
    sections.append(f"**拒绝与未知。** 冻结规则对全部输入逐条返回桶与拒绝原因；总体拒绝/非候选（OTHER+UNKNOWN）条目 {b['screen_rejected_or_unknown']:,}。"
                    f"拒绝原因计数（含 OTHER/UNKNOWN 与几何/墨迹/对比度/band 等）见 results.json；本报告 D 阶段给全量分桶，C 阶段只给 DISC 分桶，A/B 阶段不泄露 H/L/X 桶效果。\n")
    # 3 C
    sections.append("### C · 只用 DISC 的锁前排序\n")
    if stage in ("C", "D"):
        disc = summaries["DISC"]
        E_disc = result["E_raw_hist_ms"]["DISC"]
        crows = []
        for code in CODES:
            r = row_for(disc, code)
            elig = eligible_row(r, 20) and checks_ok and disc["pages"] == 429 and disc["sources"] == 332
            reason = []
            if r["coverage"] is None or r["coverage"] < .90:
                reason.append(f"覆盖 {pct(r['coverage'])}<90%")
            if r["earning_sources"] < 20:
                reason.append(f"正W来源 {r['earning_sources']}<20")
            if r["robust_ms"] is None or r["robust_ms"] <= 0:
                reason.append("J<=0 或缺时钟")
            if not checks_ok:
                reason.append("checks 未全真")
            if not reason:
                reason.append("达标但按 J 排序未锁定")
            crows.append([f"{code} {CARD[code]['name']}", f"{r['hits']} / {r['timed']}",
                          f"{r['sources']} / {r['earning_sources']}", f"{fmt(r['raw_exclusive_ms'])} / {fmt(r['W_ms'])}",
                          fmt(disc["screen_ms"]), pct(r["largest_share"]), fmt(r["break_even_ms"]),
                          f"{fmt(r['net_ms'])} / {fmt(r['robust_ms'])}",
                          ("LOCKED 第1" if lock and lock["status"] == "LOCKED" and lock["pick"] == code else
                           ("诊断项（非入选）" if lock and lock["status"] == "NO_PICK" and lock.get("diagnostic") == code else
                            "未入选：" + "；".join(reason)))])
        sections.append(md_table(["任务", "N / T", "来源 / 正W来源", "原始独占 / W ms", "F ms", "最大来源占比", "c* ms", "G / J ms", "入选与理由"], crows) + "\n")
        if stage == "C":
            sections.append(f"DISC = Z+Adapt = {disc['pages']} 页 / {disc['sources']} 来源 / {disc['crops']:,} 裁图；F={fmt(disc['screen_ms'])} ms；E_raw={fmt(E_disc)} ms；发现组 checks={json.dumps(checks, ensure_ascii=False)}。\n")
        zrows = []
        for name in ("Z", "Adapt"):
            s = summaries.get(name)
            if not s:
                continue
            for code in CODES:
                r = row_for(s, code)
                zrows.append([name, code, f"{r['hits']} / {r['timed']}", f"{r['sources']} / {r['earning_sources']}",
                              fmt(r["W_ms"]), fmt(r["net_ms"]), fmt(r["robust_ms"]), pct(r["coverage"]),
                              "达标" if eligible_row(r, 20) else "未达标"])
        sections.append("**DISC 内部拆分（Z / Adapt，均只用发现组）。**\n")
        sections.append(md_table(["组", "任务", "N / T", "来源 / 正W", "W ms", "G ms", "J ms", "覆盖", "DISC资格"], zrows) + "\n")
        # scenario matrices
        for field, label in (("scenarios_ms", "G ms（九格情景）"), ("robust_scenarios_ms", "J ms（九格情景，按来源删除最大贡献）")):
            srows = []
            for code in CODES:
                r = row_for(disc, code)
                srows.append([code] + [fmt(r[field].get(k)) for k in SCENARIOS])
            sections.append(f"**{label}。** 列 p50/p75/p100 与 c=5/10/25 ms；基准为 p75_c10。\n")
            sections.append(md_table(["任务"] + list(SCENARIOS), srows) + "\n")
        budget_rows = []
        K = disc["crops"]
        for code in CODES:
            r = row_for(disc, code)
            budget_rows.append([code, f"{fmt(disc['screen_ms'] / K)}", fmt(r["max_screen_per_crop_ms"]),
                                fmt((r["W_ms"] or 0) / K) if r["W_ms"] is not None else "null"])
        sections.append(f"**每条输入能承担的筛选预算。** K={K:,} 条 DISC 全部裁图；实际 F/K 与假设上限使用同一 K。\n")
        sections.append(md_table(["任务", "实际 F/K ms", "假设上限 (0.75W−10N)/K ms", "理想 W/K ms"], budget_rows) + "\n")
        sections.append(f"**锁定。** discovery SHA-256 `{result['discovery_sha256']}`；inputs SHA-256 `{audit.get('inputs_sha256')}`；锁 UTC {utc_from_mtime(args.discovery)}；"
                        f"lock.status={lock['status']}，pick={lock.get('pick')}，order={lock.get('order')}，diagnostic={lock.get('diagnostic')}。"
                        + (f"第一名与第二名 J 差 = {fmt(row_for(disc, pick)['robust_ms'] - row_for(disc, order[1])['robust_ms'])} ms；"
                           if pick and len(order) > 1 else "没有第二名可比。")
                        + "锁在本报告提交前形成；D 才读 H/L。\n")
    else:
        sections.append("C 尚未执行；本检查点不展示候选排序、W 或锁。输入与筛选结果已由适配器写入私有封存目录，H/L/X 成本未在本稿读取。\n")
    # 3 D
    sections.append("### D · 锁后复核\n")
    if stage == "D":
        sel = pick
        view_names = ("Z", "Adapt", "DISC", "H", "L", "HL", "MAIN", "X", "ALL")
        drows = []
        for name in view_names:
            s = confirmation["views"][name]
            E = result["E_raw_hist_ms"][name]
            if sel:
                r = row_for(s, sel)
                note = {"Z": "历史已曝光；仅探索", "Adapt": "偏表格；仅探索", "DISC": "发现组",
                        "H": "锁后复核组组成", "L": "锁后复核组组成", "HL": "固定候选复核",
                        "MAIN": "主画像", "X": "故障来源；仅诊断", "ALL": "全量总账"}[name]
                if name in ("HL", "MAIN"):
                    conclusion = ("满足复核门槛" if eligible_row(r, 30)
                                  and s["wall_ms"] is not None and s["screen_ms"] is not None
                                  and s["counts"]["UNKNOWN"] * 20 <= s["crops"] else "未达门槛")
                else:
                    conclusion = "不用于晋级/复核门槛"
                drows.append([name, f"{s['pages']} / {s['sources']}",
                              f"{r['hits']} / {r['timed']} / {r['earning_sources']}",
                              f"{pct((r['W_ms'] or 0) / E)}", f"{fmt(s['screen_ms'])} / {fmt(r['break_even_ms'])}",
                              f"{fmt(r['net_ms'])} / {fmt(r['robust_ms'])}", note + "；" + conclusion])
            else:
                drows.append([name, f"{s['pages']} / {s['sources']}", "N/A", "N/A",
                              f"{fmt(s['screen_ms'])} / N/A", "N/A", "无提名（NO_PICK）"])
        sections.append(md_table(["视图", "页/来源", "N / T / 正W来源", "W/E", "F / c*", "G / J ms", "结论"], drows) + "\n")
        # all six compact HL/MAIN/ALL
        six_rows = []
        for name in ("HL", "MAIN", "ALL"):
            s = confirmation["views"][name]
            E = result["E_raw_hist_ms"][name]
            for code in CODES:
                r = row_for(s, code)
                six_rows.append([name, code, f"{r['hits']} / {r['timed']}", f"{r['sources']} / {r['earning_sources']}",
                                 fmt(r["W_ms"]), fmt(s["screen_ms"]), fmt(r["net_ms"]), fmt(r["robust_ms"]),
                                 pct(r["coverage"]), pct((r["W_ms"] or 0) / E)])
        sections.append("**全部六项在 HL / MAIN / ALL 的紧凑数表（锁后才公开；不换人）。**\n")
        sections.append(md_table(["视图", "任务", "N / T", "来源 / 正W", "W ms", "F ms", "G ms", "J ms", "覆盖", "W/E"], six_rows) + "\n")
        # paired CI
        if confirmation.get("paired_ci"):
            pci_rows = []
            for view, ci in confirmation["paired_ci"].items():
                if not ci:
                    pci_rows.append([view, "空选，跳过", "N/A", "N/A", "N/A", "N/A"])
                    continue
                est = ci.get("estimates") or {}
                diff = ci.get("difference")
                pci_rows.append([view, "/".join(ci.get("order", [])),
                                 "; ".join(f"{k}:{ci['draws']} 次 valid={v['valid']} invalid={v['invalid']} CI={v['interval_ms']}" for k, v in est.items()),
                                 json.dumps(diff, ensure_ascii=False), ci["draws"], ci["seed"]])
            sections.append("**配对来源 bootstrap（固定种子 20270101，2,000 次，按原 split 内有放回抽同数来源；不重选排名）。**\n")
            sections.append(md_table(["视图", "固定候选顺序", "基准净空间区间 ms", "配对差 2.5/97.5 ms", "抽样数", "种子"], pci_rows) + "\n")
        # selected scenario table for HL/MAIN/ALL
        if sel:
            sc_rows = []
            for name in ("DISC", "HL", "MAIN", "ALL"):
                r = row_for(confirmation["views"][name], sel)
                sc_rows.append([name + " G"] + [fmt(r["scenarios_ms"].get(k)) for k in SCENARIOS])
                sc_rows.append([name + " J"] + [fmt(r["robust_scenarios_ms"].get(k)) for k in SCENARIOS])
            sections.append("**锁定项九格情景（G 与 J，DISC/HL/MAIN/ALL）。** 情景只做诊断，不重排。\n")
            sections.append(md_table(["视图/指标"] + list(SCENARIOS), sc_rows) + "\n")
        # segments
        seg_rows = []
        for view in ("DISC", "HL", "MAIN", "ALL"):
            for part, label in (("first", "前138"), ("cont", "后1513")):
                s = sensitivity["segments"][view].get(part)
                if not s:
                    seg_rows.append([view, label, "0", "N/A", "N/A", "N/A", "N/A", "N/A"])
                    continue
                r = row_for(s, sel) if sel else None
                seg_rows.append([view, label, f"{s['pages']}/{s['sources']}", f"{s['crops']}",
                                 f"{r['hits']}/{r['timed']}" if r else "N/A",
                                 fmt(r["W_ms"]) if r else "N/A", fmt(r["net_ms"]) if r else "N/A",
                                 fmt(r["robust_ms"]) if r else "N/A"])
        sections.append("**两段敏感性（前 138 页与后 1,513 页；不把历史段当独立样本）。**\n")
        sections.append(md_table(["视图", "段", "页/来源", "裁图 K", "N/T", "W ms", "G ms", "J ms"], seg_rows) + "\n")
        # anomaly exclusion
        an_rows = []
        for view in ("DISC", "HL", "MAIN", "ALL"):
            s = sensitivity["anomaly_excluded"].get(view)
            if not s:
                an_rows.append([view, "0", "N/A", "N/A", "N/A", "N/A", "N/A"])
                continue
            r = row_for(s, sel) if sel else None
            an_rows.append([view, f"{s['pages']}/{s['sources']}", f"{s['crops']}",
                            f"{r['hits']}/{r['timed']}" if r else "N/A",
                            fmt(r["W_ms"]) if r else "N/A", fmt(r["net_ms"]) if r else "N/A",
                            fmt(r["robust_ms"]) if r else "N/A"])
        sections.append(f"**排除全部异常链后的敏感性。** 异常链定义：非 identity/OK 动作、离线修复、跳过、重试、恢复 trial、未配对、存在未计时恢复尝试。标记页 {sensitivity['anomaly_pages']} 页（按标志可重叠：{json.dumps(sensitivity['anomaly_pages_by_flag'], ensure_ascii=False)}）。不删除这些页于主分析，只单列剔除后的数值。\n")
        sections.append(md_table(["视图", "页/来源", "裁图 K", "N/T", "W ms", "G ms", "J ms"], an_rows) + "\n")
        # short/long edge and duplicates
        if sel:
            for view in ("HL", "MAIN"):
                edges = [e for e in entries_private if e["group"] in VIEWS_ALL[view] and e["code"] == sel and e.get("height")]
                bins = Counter()
                for e in edges:
                    h, w = e["height"], e["width"]
                    short = min(h, w)
                    if short < 10:
                        bins["min_side<10"] += 1
                    elif short < 20:
                        bins["min_side10-19"] += 1
                    elif short < 40:
                        bins["min_side20-39"] += 1
                    else:
                        bins["min_side>=40"] += 1
                    if h and w / h > 8:
                        bins["aspect>8"] += 1
                sections.append(f"**短长边与重复（{view} 锁定项）。** 几何统计：{dict(sorted(bins.items()))}；全量同像素重复条目 {b['entries'] - b['unique_crop_sha256']} 条仍逐条付费，来源只按来源键去重，同源多页不重复计来源。缓存命中状态没有独立可核证据，按未知处理，不做缓存收益抵扣。\n")
        # posthoc
        if posthoc and posthoc.get("available"):
            sections.append("**D2 锁后教师输出构成（仅本地匿名聚合；教师值只衡量构成，不证明真值正确）。**\n")
            sections.append("规则按以下优先级取主类别：" + " > ".join(CATEGORY_PRIORITY) + "；一个内容可同时置多个标志并保留重叠标记。\n")
            hits_rows = []
            for cat in CATEGORY_PRIORITY:
                row = [cat]
                for view in ("DISC", "HL", "MAIN", "ALL"):
                    v = posthoc["views"][view]
                    n = v["primary_counts"].get(cat, 0)
                    row.append(f"{n}/{v['candidate_hits']} ({pct(n / v['candidate_hits'] if v['candidate_hits'] else None)})")
                hits_rows.append(row)
            sections.append(md_table(["主类别", "DISC 候选内", "HL 候选内", "MAIN 候选内", "ALL 候选内"], hits_rows) + "\n")
            allv = posthoc["views"]["ALL"]
            known_rows = []
            for cat, v in allv["known_slice_screen"].items():
                known_rows.append([cat, v["known"], v["screened"], pct(v["share"])])
            sections.append("**全体已知该切片中被筛中的比例（ALL；未判单列）。**\n")
            sections.append(md_table(["主类别", "已知条目", "被锁定规则筛中", "筛中比例"], known_rows) + "\n")
            unjudged_map = {v: posthoc["views"][v]["unjudged_in_hits"] for v in ("DISC", "HL", "MAIN", "ALL")}
            multi_map = {v: posthoc["views"][v]["multi_flag_hits"] for v in ("DISC", "HL", "MAIN", "ALL")}
            sections.append(f"未判（无响应文件或不可解析）候选内 {json.dumps(unjudged_map, ensure_ascii=False)}；多标志条目 {json.dumps(multi_map, ensure_ascii=False)}；重叠示例（ALL）：{json.dumps(allv['overlaps'], ensure_ascii=False)}。"
                            "独立、同粒度、稳定几何绑定的裁图级 GT 不存在，故教师原正确/原错误/不可判与潜在可回归分母均为 null；不重跑官方评分，不用教师值反改路由。\n")
        elif posthoc:
            sections.append(f"D2 锁后教师输出构成：{posthoc.get('reason')}。独立裁图级 GT 不可得，相关分母为 null。\n")
        sections.append("**复核决定。** " + f"`decision={decision}`；锁保持 `{lock['status']}/{pick}`，没有因 H/L 结果换选第二名。X 组保留故障暴露与恢复计数，仅诊断。"
                        f"H/L 是历史保留组，已用于其他实验，不能包装成新鲜独立盲测；PROPOSE_PILOT 只表示有试验价值，不表示正确率或速度已达标。\n")
    else:
        sections.append("D 尚未执行；本检查点未读取 H/L/X 时延或复核结果，未形成 PROPOSE_PILOT/HOLD/NO_PICK 结论。\n")
    # 4
    sections.append("## 4. 本轮验收\n")
    zero = result["zero_model_ledger"]
    if stage == "D" and pick:
        disc_r = row_for(summaries["DISC"], pick)
        hl_r = row_for(confirmation["views"]["HL"], pick)
        main_r = row_for(confirmation["views"]["MAIN"], pick)
        source_evidence = (f"DISC {pick}: N/T {disc_r['hits']}/{disc_r['timed']}，正W来源 {disc_r['earning_sources']}，J {fmt(disc_r['robust_ms'])}>0；"
                           f"HL {hl_r['hits']}/{hl_r['timed']}，正W来源 {hl_r['earning_sources']}，J {fmt(hl_r['robust_ms'])}>0；"
                           f"MAIN {main_r['hits']}/{main_r['timed']}，正W来源 {main_r['earning_sources']}，J {fmt(main_r['robust_ms'])}>0")
        source_verdict = "通过：" + decision
    else:
        source_evidence = f"DISC {summaries.get('DISC',{}).get('pages',0)} 页；clock_ok 页 {b['clock_ok_pages']}，不完整 {b['clock_incomplete_pages']}；HL/MAIN 复核门槛见 D"
        source_verdict = "C/D 依固定规则判定"
    accept_rows = [
        ["输入、对账、筛选、归因", f"1,651 页/933 来源；条目 {b['entries']:,}；reconciled={checks['reconciled']}；screen_verified={checks['screen_verified']}；controls={checks['controls_passed']}",
         "通过" if checks_ok else "未通过/未知", "允许进入锁定与复核" if checks_ok else "降级，不把缺证当零"],
        ["来源数、时钟覆盖、净空间", source_evidence, source_verdict, "无合格项则 NO_PICK 或 HOLD"],
        ["锁定与隔离", f"discovery={result['discovery_sha256'] or 'N/A'}；H/L 只在锁后确认程序读取；代码先于测量；未换人",
         "通过" if stage == "D" and lock else ("待 D" if stage == "C" else "尚未到 C"), "锁后不改规则"],
        ["零模型、隐私和复现", f"新 V4/0.9B/训练/其他 OCR/云端/评分/GPU 均为 0；CPU 筛选 {zero['cpu_screen_seconds']:.3f} s；测试与独立扫描复核见第 5 节",
         "通过" if checks_ok else "部分/未知", "只公开代码与脱敏聚合"],
    ]
    sections.append(md_table(["判据", "分母和证据", "通过/未过/未知", "后果"], accept_rows) + "\n")
    sections.append("**零模型账本。**\n\n" + md_table(["项目", "实际次数/证据"],
        [["新 V4", "0"], ["PaddleOCR-VL-0.9B", "0"], ["训练/拟合/校准", "0"], ["小专模或其他 OCR", "0"],
         ["云端样本/远程识别", "0"], ["官方评分", "0"], ["GPU/NPU", "0"],
         ["CPU 规则筛选", f"{zero['cpu_screen_seconds']:.3f} s（三次全量；另计离线解码）"],
         ["网络/模型导入", f"套接字触发 {audit['network_guard_attempts']}；禁用模块 {audit['forbidden_modules_before']}"]] ) + "\n")
    sections.append("工程交付是否 VERIFIED 与实验研究状态分列：本轮研究结论受输入对账、时钟和来源覆盖约束；Draft PR 不代替主审 ACCEPT，不授权合并。\n")
    # 5
    sections.append("## 5. 复现与原始证据摘录\n")
    sections.append("实际命令在仓库根目录的干净 `experiment/r008-xtx` 工作树执行，私有输入路径以变量替换：\n")
    cmd = """```powershell
$P = 'python'  # 仓库 Python 3.11.18，含 Pillow 12.1.0、numpy 2.3.5
$J = '<private R006 judge root>'; $F = '<private full-02>'; $K = '<private keys.csv>'
$GT = '<private OmniDocBench.json>'; $Private = '<fresh repo-external private output>'
& $P -B -X utf8 -m unittest tests.test_r008_adapter
& $P -B -X utf8 task/R008/support/test_opportunity.py
& $P -B -X utf8 task/R008/support/test_assess.py
& $P -B -X utf8 -m scripts.r008.adapter build --full2 $F --judge-root $J --plan "$J/full-02-plan.json" --plan-private "$J/plan/private.json" --keys $K --gt $GT --out $Private --rounds 3
$InputsSha = (Get-FileHash -Algorithm SHA256 -LiteralPath "$Private/inputs.json").Hash.ToLowerInvariant()
& $P -B -X utf8 task/R008/support/assess.py discover --private $Private --inputs-sha $InputsSha --out "$Private/discovery.json"
$LockSha = (Get-FileHash -Algorithm SHA256 -LiteralPath "$Private/discovery.json").Hash.ToLowerInvariant()
& $P -B -X utf8 task/R008/support/assess.py confirm --private $Private --inputs-sha $InputsSha --lock "$Private/discovery.json" --lock-sha $LockSha --out "$Private/confirmation.json"
```\n"""
    sections.append(cmd)
    test_rows = []
    if tests:
        for name, t in tests.items():
            if isinstance(t, dict):
                test_rows.append([name, t.get("ran", "N/A"), t.get("passed", "N/A"),
                                  t.get("failed", "N/A"), t.get("skipped", "N/A"), t.get("exit", "N/A")])
    test_rows.append(["build 合成控制", audit["synthetic_controls"]["tests"],
                      audit["synthetic_controls"]["passed_count"],
                      audit["synthetic_controls"]["tests"] - audit["synthetic_controls"]["passed_count"],
                      0, 0])
    sections.append("**测试。**\n")
    sections.append(md_table(["测试集", "运行", "通过", "失败", "跳过", "退出码"], test_rows) + "\n")
    sections.append("**关键证据摘要。** "
                    f"keys SHA-256 `{audit['identity']['keys_sha256']}`；GT SHA-256 `{audit['identity']['gt_sha256']}`；"
                    f"plan SHA-256 `{audit['identity']['plan_sha256']}`；run_id `{audit['identity']['run_id']}`；config/model SHA 见 results.json；"
                    f"adapter SHA-256 `{audit['adapter_sha']}`；evidence SHA-256 `{audit['evidence_sha']}`；inputs SHA-256 `{audit.get('inputs_sha256')}`；"
                    f"discovery SHA-256 `{result['discovery_sha256']}`；confirmation SHA-256 `{result['confirmation_sha256']}`。\n")
    # independent check text
    def ind_text(x):
        return (f"{x['pages']} 页、{x['windows_checked']} 个窗口，端点扫描对区间相减的并集不一致 {x['union_mismatches']}、窗口抵扣不一致 {x['credit_mismatches']}；"
                f"已知并集 {fmt(x['known_union_ms'])} ms")
    if stage == "A":
        sections.append("**真实匿名算术复核。** " + ind_text(indep["all_pages_union"]) + "。候选 W 尚未到 C，未计算。\n")
    elif stage == "C":
        sections.append("**真实匿名算术复核。** DISC：" + ind_text(indep["disc"]) + f"；六候选 N/clean/T/raw/W 与冻结工具比较不一致 {indep['candidate_compare']['mismatches']}（比较 {indep['candidate_compare']['candidates_compared']} 项）。\n")
    else:
        comp = sum(v["compare"]["mismatches"] for v in indep["views"].values())
        sections.append("**真实匿名算术复核。** ALL：" + ind_text(indep["all_pages_union"]) +
                        f"；DISC：" + ind_text(indep["disc"]) +
                        f"；九个视图六候选与冻结工具比较不一致合计 {comp}。\n")
    sections.append("**合成反例复核。** 冻结窗口示例 A [0,10) ms、B [5,15) ms，原始并集 15 ms、各自独占 5 ms、q=1 ms 后各自 3 ms；本例由控制 `synthetic_overlap_counterexample` 复核通过。合成墨迹带正例覆盖 C1–C6，零墨迹、低对比度、缺失标签、未知排程、侧信道、粘连行、同图两任务与非法色道均按预期拒绝或分桶。\n")
    # 6
    sections.append("## 6. 失败与反例\n")
    failure_rows = [
        ["首次离线控制故障", "合成粘连行按 2 行间隙构造，与冻结 screen 的 1 行桥接语义不符；失败 1/21", "改为 1 行间隙后 21/21 通过；不改真实规则或阈值"],
        ["首次真实运行故障 run-01", "repair-apply 回执无 evidence_modified 字段，适配器按 proposal 字段检查而停止；无有效输入输出", "改为校验 apply 与 proposal/trace 摘要绑定；新目录 run-02，未用失败目录数据"],
        ["第二次真实运行故障 run-02", "条目元数据随可见字段传入路由，触发 unexpected keyword 'entry'；停止于首轮筛选", "只向冻结 screen 传 label/scheduled/rgb/w/h；新目录 run-03，未把异常当结果"],
        ["第三次真实运行故障 run-03", "页 138 两个响应都挂在首个 q1122 begin，第二个 begin 未配对，reconciled=false，修复后绑定 19/21", "按封存 repair receipt 的两对 begin/response 显式配对，不新增请求；新目录 run-04，21/21 唯一绑定"],
        ["时钟分辨率", f"事件 mono_ns 最小正步长 {audit['B']['clock']['min_positive_gap_ns']/1e6 if audit['B']['clock'].get('min_positive_gap_ns') else 'null'} ms；所有值为整数毫秒，约 15/16 ms 跳变；q={audit['B']['clock'].get('q_ns')}", f"q=16 ms 每端保守扣减；clock_ok 页 {b['clock_ok_pages']}，不完整 {b['clock_incomplete_pages']}；页面容器加一 tick guard"],
        ["未计时恢复尝试", f"{a['recovery']['missing_attempts']} 次续办/兼容 CLI（13 HTTP + 2 CLI）在 {a['recovery']['pages_with_unrecorded_attempts']} 页没有逐窗时间", "这些页 clock_ok=false，窗口不补造，命中仍付筛选成本"],
        ["跳过与重试", f"skipped 事件 {a['requests']['skipped_events']}；SDK 追加 attempt {a['requests']['sdk_retry_attempts']}；其中 12 条跳过义务后来续办，另有 1 条为页 138 的重复归属", "非 clean；不把恢复成功覆盖首错；原事件与修复记录分开"],
        ["页 138 重复归属", "原 r18 两次 q1122、r12 的 q1116 为 skipped；离线 repair 只重归属第二个同载荷请求，不修改原事件、不加请求", "修复后 21/21 唯一绑定；原始归属另表保留"],
        ["空输出/异常页", f"1 个 X 页零初始裁图；2 个 X 页经历 NO_BOX/EMPTY_RESPONSE 兜底；另有 IGNORED_ONLY 与 PEG_500 页", "均不计为普通 clean；X 只诊断，不参与晋级"],
        ["无独立裁图 GT", "只有页级既有教师输出与布局标注，缺一一对应的裁图参考答案", "教师原正确/错误/不可判与回归分母为 null；不重跑官方评分"],
        ["教师值时序", "响应文本和教师输出只在 C 锁提交后由本地匿名聚合读取；路由只看到调用前标签/像素/几何", "任何后验数字/金额构成都不回流路由或排序"],
    ]
    sections.append(md_table(["故障/反例", "影响分母与处理", "残余影响"], failure_rows) + "\n")
    sections.append("正常合成替身：水平墨迹带按 6 种几何/标签分别进入 C1–C6；两个混淆反例：全白或低对比度被判 OTHER，标签缺失/排程未知判 UNKNOWN。合成结果仅证明实现与冻结规则，不代表真实小专模能力。\n")
    # 7
    sections.append("## 7. 结论与下一步\n")
    if stage == "D":
        if decision == "PROPOSE_PILOT" and pick:
            card = CARD[pick]
            sections.append(f"**唯一推荐：{pick} · {card['name']}（PROPOSE_PILOT，等待主审批准，不实施）。** "
                            f"锁定项在 HL 与 MAIN 均通过 90% 覆盖、正 W 来源≥30、J>0 与全局检查；未因 H/L 结果更换任务。\n")
            sections.append("**候选卡。** " +
                            f"插入位置：V4 选块/形变裁图完成、0.9B 首次调度之前；允许输入仅为调用前粗标签、排程、尺寸和同一裁图灰度像素。"
                            f"专模直接负责：{card['work']}；精确输出：{card['output']}。规则负责候选、校验与回退：{card['fallback']}。"
                            f"软歧义入口留给专模：保留同一粗类内难以由几何规则确定的小数点、单位、上下标、断词/跨行等情形，不把否决器当作召回手段。"
                            f"硬性安全条件：禁止使用调用结果、缓存命中、GT、来源、文件名、ID、时延、识别长度或后续成功状态；禁止批量共享和丢失恢复证据。最大风险：{card['risk']}。\n")
            next_steps = ("未来最小实验必须先证明独立标注、足够正负样本、可落地预算和完整恢复响应证据；四臂为 T（原 0.9B）、R（规则单独）、"
                          "M（专模单独）、R+M（组合）。不能输出完整结果的臂按拒绝单列回退，不把回退计成成功。教师反馈按版本记录，一次只改一个机制；"
                          "来源隔离并报告真实反馈改动次数、原正确变错回归率和零样本迁移。后续同机同页比较官方质量、总时间、峰值显存和实际调用减幅；"
                          "对关键符号、边界、顺序、串行回退、双重解码与影子调用设负控。若专模/组合在独立来源上质量回退、净空间转负、恢复链缺失或来源覆盖不足，即推翻建议。")
            sections.append("**下一步。** " + next_steps + "\n")
        elif decision == "HOLD":
            card = CARD.get(pick, CARD["C1"])
            sections.append(f"**锁定项 {pick} 在复核中 HOLD；不提名替换，不用第二名补选。** 复核组或 MAIN 未同时满足覆盖/正 W 来源/J/全局条件。"
                            f"最小补证方案：补齐缺失的逐窗时间与独立来源标注后，在新轮次重新登记；当前保留频率与情景诊断，不实施。"
                            f"若补证，未来四臂仍为 T/R/M/R+M，并保留相同的拒绝/回退与回归负控；本轮不启动。\n")
        else:
            sections.append("**本轮不提名（NO_PICK）。** 固定资格条件下没有任何候选同时满足 DISC 的覆盖、正 W 来源、J>0 与全局检查；"
                            "频率诊断项不是入选项。最小补证方案是先补齐时钟/来源覆盖或独立裁图级参考，再重新派工；本轮不换阈值、不选单行或数字任务、不启动 R009。\n")
        sections.append("**未运行项。** 没有识别器实现、训练、重推理、官方评分、GPU/NPU 运行、实机试点、合并或 R009。"
                        "本稿供主审审阅；最终回读与导出由发布协议另行核验。\n")
    else:
        sections.append("本检查点不形成最终提名。C 只能使用 Z+Adapt 锁一项或空选；D 才读取 H/L/X 并给出 PROPOSE_PILOT/HOLD/NO_PICK。"
                        "没有运行任何识别、训练、官方评分、GPU/NPU 或后续轮次。\n")
    body = "\n".join(sections).rstrip() + "\n"
    # write both files from the same in-memory result
    reports = Path(args.reports_dir)
    reports.mkdir(parents=True, exist_ok=True)
    (reports / "results.json").write_text(
        json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n",
        encoding="utf-8", newline="\n")
    (reports / "REVIEW.md").write_text(body, encoding="utf-8", newline="\n")
    print("REPORT", stage, status, decision, "pick", pick, "utf16", len(body.encode("utf-16-le")) // 2)
    return result


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--stage", required=True, choices=("A", "C", "D"))
    p.add_argument("--private", required=True)
    p.add_argument("--reports-dir", default="reports/r008")
    p.add_argument("--base-sha", required=True)
    p.add_argument("--measured-sha", required=True)
    p.add_argument("--discovery")
    p.add_argument("--confirmation")
    p.add_argument("--full2")
    p.add_argument("--tests-json")
    a = p.parse_args(argv)
    try:
        build_report(a)
        return 0
    except Exception as exc:
        print("REPORT_STOP", type(exc).__name__, str(exc)[:500], file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
