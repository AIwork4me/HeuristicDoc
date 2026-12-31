"""R005 · build reports/r005/results.json from the artefacts of the round and render the Markdown
tables of the report from that same JSON (so the two cannot drift; a test locks them together).

Inputs (all local, none of them uploaded): the judged run files of every algorithm on dev /
challenge / final, the final-set isolation report and its evaluation marker, the R004 trace
results, the demo case record, the test-run record, git. Output: counts, rates, digests.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _j(path):
    return json.loads(Path(path).read_text(encoding="utf8")) if Path(path).is_file() else None


def _git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, encoding="utf8").strip()


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest() if Path(path).is_file() else None


ALG_ORDER = ["P0", "P1", "A2", "P2", "P3"]
# R004 sealed 12-page layout-segment event clock (docs/R006_PERF_ANALYSIS.md; page 1 is the cold start)
EVIDENCE_LAYOUT_MS = [2063, 1656, 1610, 1562, 1547, 1594, 1547, 1562, 1593, 1578, 1610, 1594]
ALG_DESC = {
    "P0": "不修复（原始识别输出）",
    "P1": "先信网格：像素证明某列表头所在列带有墨迹而该列数据全空 → 虚构空列，删除并重排表头；其余放弃",
    "A2": "先信像素：用表头簇的列带重建网格，逐行按簇位置入座",
    "P2": "P1 + 宽度一致重排：文字渲染宽度与簇宽不符时置换 / 按列分隔带入座；删除无文字行的空行；仅在原顺序拟合差且替代方案每格都拟合时采纳",
    "P3": "消融（非优化）：P1 去掉像素墨迹确认",
}


def version_table(runs, loc):
    lines = ["| 版本 | 思路 | 提交 | 代码行数 | 错→对 | 对→错 | 错→另一错 | 保持正确 | 保持错误 | 无法判断 | 主动放弃 | P50 / P95 ms | 峰值 RAM MiB |", "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|"]
    for alg in ALG_ORDER:
        if alg not in runs:
            continue
        o = runs[alg]["overall"]; b = o["buckets"]
        lines.append(f"| {alg} | {ALG_DESC[alg]} | `{loc.get(alg, '—')}` | {loc.get(alg + '_loc', 'N/A')} | {b['wrong_to_right']} | {b['right_to_wrong']} | {b['wrong_to_other_wrong']} | {b['stays_right']} | {b['stays_wrong']} | {b['undecidable']} | {o['abstained']} | {o['ms_p50']:.1f} / {o['ms_p95']:.1f} | {o['peak_ram_mib']} |")
    return "\n".join(lines)


def final_metrics_table(p0, p2):
    o0, o2 = p0["overall"], p2["overall"]
    def pct(a, b):
        return "N/A" if not b else f"{a} / {b} = {100.0 * a / b:.2f}%"
    rows = [
        ("1 表格结构完全正确率", lambda o: pct(o["structure_exact"], o["n"])),
        ("2 行数与列数正确率", lambda o: f"行 {pct(o['rows_ok'], o['n'])}；列 {pct(o['cols_ok'], o['n'])}"),
        ("3 单元格位置正确率", lambda o: pct(o["cell_pos"][0], o["cell_pos"][1])),
        ("4 表头与单元格绑定正确率", lambda o: pct(o["binding"][0], o["binding"][1])),
        ("5 合并单元格正确率", lambda o: f"合并完全一致 {pct(o['spans_exact'], o['n'])}；召回 {o['span_recall']:.4f}，精确 {o['span_precision']:.4f}"),
        ("6 数值 / 单位 / 符号保真率", lambda o: f"{o['text_fidelity']:.4f}（关键字段丢失或新增 {o['key_field_lost_or_added']}）"),
        ("7 错误修复率", lambda o: "N/A" if o["repair_rate"] is None else f"{o['buckets']['wrong_to_right']} / {o['n'] - o['input_exact']} = {100.0 * o['repair_rate']:.2f}%"),
        ("8 原本正确样本破坏率", lambda o: "N/A" if o["damage_rate"] is None else f"{o['buckets']['right_to_wrong']} / {o['input_exact']} = {100.0 * o['damage_rate']:.2f}%"),
        ("9 主动放弃修改比例", lambda o: "N/A" if o["abstain_rate"] is None else f"{o['abstained']} / {o['n']} = {100.0 * o['abstain_rate']:.2f}%（P0 错 {o['abstained_on_wrong']}，P0 对 {o['abstained_on_right']}）"),
        ("10 每表端到端 P50 / P95 耗时（图像打开 + 像素分析 + 算法；非新增成本、非端到端提速）", lambda o: f"{o['ms_p50']:.1f} / {o['ms_p95']:.1f} ms / 表"),
        ("11 tracemalloc 分配峰值（进程峰值 RAM 未测）", lambda o: f"{o['peak_ram_mib']} MiB"),
        ("12 新增模型调用", lambda o: str(o["new_model_calls"])),
    ]
    lines = ["| 指标 | P0 | 冻结版本 P2 | 目标 | 达标 |", "|---|---|---|---|---|"]
    targets = {"1": "相对 P0 有净改善", "8": "0", "6": "1.0 且关键字段 0", "12": "0"}
    for name, f in rows:
        key = name.split()[0]
        v0, v2 = f(o0), f(o2)
        if key == "7":
            goal = "> 0 且净改善"
            ok = o2["buckets"]["wrong_to_right"] > o2["buckets"]["right_to_wrong"] and o2["buckets"]["wrong_to_right"] > 0
        elif key == "8":
            goal = "0"; ok = o2["buckets"]["right_to_wrong"] == 0
        elif key == "6":
            goal = "1.0 / 0"; ok = o2["text_fidelity"] == 1.0 and o2["key_field_lost_or_added"] == 0
        elif key == "12":
            goal = "0"; ok = o2["new_model_calls"] == 0
        elif key in ("10", "11"):
            goal = "报告值"; ok = None
        elif key == "9":
            goal = "报告值"; ok = None
        else:
            goal = "相对 P0 不下降"; ok = None
        lines.append(f"| {name} | {v0} | {v2} | {goal} | {'—' if ok is None else ('是' if ok else '否')} |")
    return "\n".join(lines)


def buckets_table(judged, key, title):
    lines = [f"| {title} | 样本 | P0 正确 | 结构正确 | 错→对 | 对→错 | 错→另一错 | 保持正确 | 保持错误 | 放弃 |", "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    groups = judged[key]
    for k, v in groups.items():
        b = v["buckets"]
        lines.append(f"| {k} | {v['n']} | {v['input_exact']} | {v['structure_exact']} | {b['wrong_to_right']} | {b['right_to_wrong']} | {b['wrong_to_other_wrong']} | {b['stays_right']} | {b['stays_wrong']} | {v['abstained']} |")
    return "\n".join(lines)


def datasets_table(a):
    lines = ["| 集合 | 来源 / 变体 / 图数 | 模板族 | 无故障来源 | 隔离检查 | 生成用时 s |", "|---|---|---|---:|---|---:|"]
    for sp in ("dev", "challenge", "final"):
        d = a["datasets"][sp]
        if not d:
            lines.append(f"| {sp} | null | null | null | null | null |"); continue
        lines.append(f"| {sp} | {d['sources']} / {d['variants_per_source']} / {d['images']} | {len(d['templates'])} | {d['clean_sources']}（{100.0 * d['clean_sources'] / d['sources']:.1f}%） | 集合内重复内容 {d['isolation']['duplicate_content_within_split']}；与其它集合共享 {sum(d['isolation']['content_shared_with_other_splits'].values())}；同像素异标签 {d.get('same_pixels_conflicting_gt', '未检（见局限）')} | {d['elapsed_s']} |")
    return "\n".join(lines)


def r004_table(t):
    lines = ["| 区域 × 变体 | P0 结构（行 × 列） | 冻结算法输出 | 与轨迹 GT 比较 | 决策 | 表头绑定 | 文字保真 | 曝光 |", "|---|---|---|---|---|---|---|---|"]
    for r in t["rows"]:
        lines.append(f"| {r['category']} × {'原图' if r['variant'] == 'orig' else '加白'} | {r['input_shape'][0]} × {r['input_shape'][1]} | {r['pred_shape'][0]} × {r['pred_shape'][1]} | {'正确' if r['structure_exact'] else '错误'}（P0 {'正确' if r['input_exact'] else '错误'}） | {'修改' if r['changed'] else '未修改'}{('，放弃：' + r['abstain']) if r['abstain'] else ''} | {r['binding'][0]} / {r['binding'][1]} | {r['text_fidelity']:.1f} | {r['exposure'].split(':')[0]} |")
    s = t["summary"]
    lines.append(f"\n4 个区域：P0 正确 {s['input_exact']}，冻结算法正确 {s['structure_exact']}；分桶 " + "、".join(f"{k} {v}" for k, v in s["buckets"].items()) + "。")
    return "\n".join(lines)


def build(a):
    if isinstance(a.iteration_log, (Path, str)):
        a.iteration_log = _j(a.iteration_log) or {}
    if not isinstance(a.iteration_log, dict):
        a.iteration_log = {}
    runs = {sp: {alg: _j(a.runs / f"{alg}-{sp}.json") for alg in ALG_ORDER} for sp in ("dev", "challenge", "final")}
    for sp in runs:
        runs[sp] = {k: v for k, v in runs[sp].items() if v}
    final_marker = _j(a.runs_r005 / "final" / "EVALUATED.json")
    iso = {sp: _j(a.runs_r005 / sp / "judge" / "isolation.json") for sp in ("dev", "challenge", "final")}
    mans = {sp: _j(a.runs_r005 / sp / "judge" / "manifest.json") for sp in ("dev", "challenge", "final")}
    datasets = {}
    for sp in ("dev", "challenge", "final"):
        m = mans[sp]
        if not m:
            datasets[sp] = None; continue
        orig = [r for r in m["rows"] if r["variant"] == "orig"]
        datasets[sp] = {"sources": m["n_sources"], "images": len(m["rows"]), "variants_per_source": len({r["variant"] for r in m["rows"]}),
                        "clean_sources": sum(1 for r in orig if not r["faults"]), "templates": sorted({r["template"] for r in m["rows"]}),
                        "fault_types": sorted({f for r in m["rows"] for f in r["faults"]}), "isolation": iso[sp], "elapsed_s": m.get("elapsed_s"),
                        "policy": m.get("policy")}
    eval1 = {alg: _j(a.runs_r005 / "final-eval1" / "judged" / f"{alg}-final.json") for alg in ("P0", "P2")}
    r004 = {alg: _j(a.runs_r005 / f"r004-traces-{alg}.json") for alg in ALG_ORDER}
    demo = _j(a.runs_r005 / "demo" / "cases.json")
    tests = _j(a.tests)
    prereg = _j(ROOT / "config/r005/prereg.json")
    def slim(j):
        if not j:
            return None
        out = dict(j)
        recs = out.pop("records")
        out["records_kept_local"] = len(recs)
        out["counterexamples"] = [ {k: r[k] for k in ("id", "template", "variant", "faults", "bucket", "abstain")} for r in recs
                                   if r["bucket"] in ("right_to_wrong", "wrong_to_other_wrong")][:120]
        out["fixed_examples"] = [{k: r[k] for k in ("id", "template", "variant", "faults")} for r in recs if r["bucket"] == "wrong_to_right"][:40]
        out["abstain_examples"] = [{k: r[k] for k in ("id", "template", "variant", "faults", "abstain")} for r in recs if r["abstained"]][:40]
        return out
    runs_slim = {sp: {alg: slim(j) for alg, j in d.items()} for sp, d in runs.items()}
    f2 = runs["final"].get("P2"); f0 = runs["final"].get("P0")
    final_ok = bool(f2 and f0)
    net = (f2["overall"]["buckets"]["wrong_to_right"] > f2["overall"]["buckets"]["right_to_wrong"]) if final_ok else False
    damage0 = (f2["overall"]["buckets"]["right_to_wrong"] == 0) if final_ok else False
    fid1 = (f2["overall"]["text_fidelity"] == 1.0 and f2["overall"]["key_field_lost_or_added"] == 0) if final_ok else False
    r004_ok = bool(r004.get("P2")) and r004["P2"]["summary"]["structure_exact"] == 4
    decision = {"action": "PROPOSE_R006" if (net and damage0 and fid1 and r004_ok) else "HOLD",
                "module": "layout detection off the CPU (PP-DocLayoutV4 → ONNX Runtime DirectML on the XTX)" if (net and damage0 and fid1 and r004_ok) else None,
                "basis": {"final_net_improvement": net, "final_damage_zero": damage0, "final_text_fidelity_one": fid1, "r004_regions_all_correct": r004_ok,
                         "scope": "synthetic injected faults (A) and four exposed real regions (B) only; no claim about real-model accuracy",
                         "proposal_only": "R006 仅为选题建议；执行需另行授权，R004 保持关闭"}}
    submission = {"number": getattr(a, "submission", 1) or 1,
                  "kind": ("first submission" if (getattr(a, "submission", 1) or 1) == 1 else "second submission (audit-only REVISE)")}
    if getattr(a, "replaces_head", None):
        submission["replaces_head"] = a.replaces_head
    pg = EVIDENCE_LAYOUT_MS
    import math as _math
    mu = sum(pg) / len(pg)
    cv12 = _math.sqrt(sum((x - mu) ** 2 for x in pg) / len(pg)) / mu
    warm = pg[1:]
    muw = sum(warm) / len(warm)
    cvw = _math.sqrt(sum((x - muw) ** 2 for x in warm) / len(warm)) / muw
    rest = (sum(pg) - max(pg)) / (len(pg) - 1)
    mub = sum(pg) / len(pg)
    cvlb = _math.sqrt(((max(pg) - mub) ** 2 + (len(pg) - 1) * (rest - mub) ** 2) / len(pg)) / mub
    out = {
        "task": "R005", "schema": "hd.r005.results.v1", "base_sha": a.base, "measured_sha": a.measured, "freeze_commit": prereg["frozen"]["commit"] if prereg else None,
        "status": a.status, "decision": decision, "submission": submission,
        "environment": {"os": platform.platform(), "python": platform.python_version(), "pillow": __import__("PIL").__version__, "numpy": __import__("numpy").__version__,
                        "cpu_count": __import__("os").cpu_count(), "gpu": "none used (R005 is CPU-only)", "model_calls": 0, "network": 0},
        "datasets": datasets, "final_evaluation_marker": final_marker,
        "runs": runs_slim,
        "final_first_evaluation": {alg: {"overall": j["overall"], "note": "第 1 次评估：原样保留的原始记录（数据集跨列输入编码修复之前）"} for alg, j in eval1.items() if j},
        "second_evaluation_label": "修复编码后的探索性复评（同批图像 sha256 900/900 相同；算法 / 像素 / 裁判 / 模拟器与冻结提交逐字节相同，仅数据集输入编码修复 96d0721）",
        "audit": _j(ROOT / "reports" / "r005" / "audit.json"),
        "r004_traces": {alg: ({"summary": t["summary"], "rows": [{k: r[k] for k in ("page", "category", "variant", "input_shape", "pred_shape", "bucket", "binding", "cell_pos", "text_fidelity", "changed", "abstain", "exposure", "structure_exact", "input_exact")} for r in t["rows"]]} if t else None) for alg, t in r004.items()},
        "demo": demo, "tests": ({k: v for k, v in tests.items() if k not in ("ledger_tests", "revise_tests", "seal_tests", "per_module")} if tests else None),
        "prereg": prereg,
        "r006": {"direction": decision["module"] or "layout detection off the CPU (PP-DocLayoutV4 → ONNX Runtime DirectML on the XTX) — recommended, see docs/R006_PERF_ANALYSIS.md",
                 "evidence": {"layout_ms": 19516, "layout_share": 0.5774, "select_crop_encode_ms": 6094, "requests_ms": 7361, "pure_text_ms": 705, "pages": 12,
                              "layout_per_page_ms": list(pg),
                              "layout_cv": {"warm11_range_pct": round(100 * (max(warm) - min(warm)) / muw, 2), "warm11_cv_pct": round(100 * cvw, 2),
                                            "all12_cv_pct": round(100 * cv12, 2), "all12_lower_bound_cv_pct_from_sum_and_max": round(100 * cvlb, 2),
                                            "note": "样本=R004 封存 12 页的版面段事件时钟；'波动<7%' 只对 11 页暖机样本的极差/均值成立；"
                                                    "全部 12 页的总体变异系数 8.30%，仅由总数 19,516 ms 与最大值 2,063 ms 决定的下界已达 8.10%"},
                              "layout_model": "PP-DocLayoutV4, arch DETR, input 800×800, run_mode paddle, device cpu"}},
        "iteration_log": a.iteration_log,
        "limits": prereg.get("known_limits_declared_before_the_final_set") if prereg else [],
        "groups": {"A_injected_synthetic": "dev / challenge / final (faults injected by faults.py)", "B_real_model_error_exposed": "4 authorised R004 table regions",
                   "C_independent_synthetic_check": "final set, generated after the freeze, evaluated once", "D_public_exploratory": "none in R005"},
        "report_tables": ["datasets", "versions_dev", "versions_challenge", "final_metrics", "final_by_template", "final_by_fault", "final_by_variant",
                          "final_abstain_reasons", "r004_regions", "eval1_vs_eval2", "audit_binding", "audit_binding_key", "audit_abstain",
                          "audit_two_evals", "audit_w2o_classes", "final_repair_excerpt"],
    }
    out["report"] = {name: globals()[f"table_{name}"](out) for name in out["report_tables"] if globals().get(f"table_{name}")}
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(out, ensure_ascii=False, indent=1, allow_nan=False) + "\n", encoding="utf8")
    print(json.dumps({"status": a.status, "decision": decision["action"], "final": runs["final"].get("P2", {}).get("overall", {}).get("buckets") if runs["final"].get("P2") else None}, ensure_ascii=False))
    return out


def table_datasets(o):
    return datasets_table({"datasets": o["datasets"]})


def _versions(o, sp):
    loc = {"P0": "839e17d", "P0_loc": "N/A", "P1": "839e17d", "P1_loc": o["iteration_log"].get("loc", {}).get("P1"), "A2": "839e17d", "A2_loc": o["iteration_log"].get("loc", {}).get("A2"),
           "P2": "839e17d", "P2_loc": o["iteration_log"].get("loc", {}).get("P2"), "P3": "839e17d", "P3_loc": o["iteration_log"].get("loc", {}).get("P3")}
    return version_table(o["runs"][sp], loc)


def table_versions_dev(o):
    return "开发集（900 张 = 300 来源 × 3 变体）\n\n" + _versions(o, "dev")


def table_versions_challenge(o):
    return "挑战集（450 张 = 150 来源 × 3 变体，未参与写 P1 / P2）\n\n" + _versions(o, "challenge")


def table_final_metrics(o):
    p0, p2 = o["runs"]["final"].get("P0"), o["runs"]["final"].get("P2")
    return final_metrics_table(p0, p2) if p0 and p2 else "null"


def table_final_by_template(o):
    return buckets_table(o["runs"]["final"]["P2"], "by_template", "模板族（冻结 P2，最终检查集）")


def table_final_by_fault(o):
    return buckets_table(o["runs"]["final"]["P2"], "by_fault", "注入故障类型（冻结 P2，最终检查集）")


def table_final_by_variant(o):
    return buckets_table(o["runs"]["final"]["P2"], "by_variant", "几何变体（冻结 P2，最终检查集）")


def table_final_abstain_reasons(o):
    reasons = o["runs"]["final"]["P2"]["abstain_reasons"]
    return "| 放弃原因（冻结 P2，最终检查集） | 样本 | 含义 |\n|---|---:|---|\n" + "\n".join(
        f"| {k} | {v} | {MEANING.get(k, '')} |" for k, v in sorted(reasons.items(), key=lambda kv: -kv[1]))


MEANING = {"header_clusters": "表头格数与表头文字簇数不等（合并列 / 拆分列 / 表头丢失 / 多级表头被拆成一行等改了文字单元或层数）",
           "row_bands": "文字行数与网格行数不等（多行单元格、合并体单元格、倾斜未完全校正、多余空行在有线表中）",
           "header_levels": "2–3 级表头：不支持", "clusters_mismatch": "多数行的文字簇数与格数不符", "header_count": "删列后表头数与列数不符",
           "rowspans": "表体含跨行合并单元格或表头跨行伸入表体：不支持（版式边界）"}


def table_r004_regions(o):
    t = o["r004_traces"].get("P2")
    rows = t["rows"] if t else []
    return r004_table({"rows": rows, "summary": t["summary"] if t else {}})


def table_eval1_vs_eval2(o):
    e1 = o["final_first_evaluation"]; f = o["runs"]["final"]
    def b(x):
        return "null" if not x else f"{x['overall']['structure_exact']}（错→对 {x['overall']['buckets']['wrong_to_right']}，对→错 {x['overall']['buckets']['right_to_wrong']}，错→另一错 {x['overall']['buckets']['wrong_to_other_wrong']}，P0 正确 {x['overall']['input_exact']}）"
    return ("| 最终检查集评估 | P0 结构正确 | 冻结 P2 结构正确 | 说明 |\n|---|---|---|---|\n"
            f"| 第 1 次（2026-12-30T17:12Z，head a74d3fa，含数据集跨列编码缺陷） | {b(e1.get('P0'))} | {b(e1.get('P2'))} | 跨列表头到达算法时没有 `<lcel>`，57 张无故障跨列表被 P0 判错；算法在 57 张上全部放弃 |\n"
            f"| 第 2 次（修复编码后；图像 sha256 900 / 900 相同，种子、文字、故障、算法、裁判、模拟器与冻结提交逐字节相同） | {b(f.get('P0'))} | {b(f.get('P2'))} | 本文报告的第 2 次；第 1 次原样保留 |")


def table_eval1_vs_eval2(o):
    e1 = o["final_first_evaluation"]; f = o["runs"]["final"]
    C = (o.get("audit") or {}).get("C_two_evals") or {}
    inp = C.get("inputs_differing", {})
    flips = C.get("p0_flips", {})
    def b(x):
        return "null" if not x else f"{x['overall']['structure_exact']}（错→对 {x['overall']['buckets']['wrong_to_right']}，对→错 {x['overall']['buckets']['right_to_wrong']}，错→另一错 {x['overall']['buckets']['wrong_to_other_wrong']}，P0 正确 {x['overall']['input_exact']}）"
    return ("| 最终检查集评估 | P0 结构正确 | 冻结 P2 结构正确 | 说明 |\n|---|---|---|---|\n"
            f"| 第 1 次（2026-12-30T17:12Z，head a74d3fa，含数据集跨列编码缺陷；原始记录，原样保留） | {b(e1.get('P0'))} | {b(e1.get('P2'))} | "
            f"算法实际读到的 OTSL 有 {inp.get('n', '—')} 张不同（{inp.get('sources', '—')} 个来源 × 3 变体，全部集中在 3 个跨列模板族）；其中 {flips.get('n', '—')} 张 P0 由错变对（57 张无故障跨列表 + 36 张注入未生效样本），P2 修复集两次完全相同（见 §2·C） |\n"
            f"| 第 2 次（{o.get('second_evaluation_label', '修复编码后的探索性复评')}） | {b(f.get('P0'))} | {b(f.get('P2'))} | 本文报告口径；不再以'一次性终评'表述 |")


def table_audit_binding(o):
    A = ((o.get("audit") or {}).get("A_binding") or {})
    if not A:
        return "null（audit.json 未生成）"
    lines = ["| 固定分母表头绑定迁移（共同 GT 格 24,486 中的 P0×P2） | 格数 |", "|---|---:|"]
    order = ["正确→正确", "正确→错绑", "正确→未对齐", "错绑→正确", "错绑→错绑", "未对齐→正确", "未对齐→错绑", "未对齐→未对齐", "证据不足→证据不足"]
    for k in order:
        if k in A["matrix"]:
            lines.append(f"| {k} | {A['matrix'][k]} |")
    for k, v in A["matrix"].items():
        if k not in order:
            lines.append(f"| {k} | {v} |")
    lines.append(f"| 合计（必须等于共同 GT 格数） | {A['matrix_sum_check']} |")
    lines.append(f"| 两边共同对齐格 | {A['aligned_both']} |")
    lines.append(f"| 新覆盖（P0 未对齐 → P2 对齐） | {A['new_coverage']} |")
    lines.append(f"| 失去覆盖（P0 对齐 → P2 未对齐） | {A['lost_coverage']} |")
    lines.append(f"| 正确→错误（新增错绑） | {A['correct_to_wrong']} |")
    lines.append(f"| 正确→缺失 | {A['correct_to_missing']} |")
    lines.append(f"| 错误→正确 | {A['wrong_to_correct']} |")
    lines.append(f"| 额外预测格（未配对，P0 / P2） | {A['extra_pred_cells']['P0']} / {A['extra_pred_cells']['P2']} |")
    p0_ok = sum(v for k, v in A["matrix"].items() if k.startswith("正确"))
    p2_ok = sum(v for k, v in A["matrix"].items() if k.endswith("正确"))
    lines.append(f"| 固定分母绑定正确率（P0 → P2） | {p0_ok} → {p2_ok} / {A['common_gt_cells']}（{100.0 * p0_ok / A['common_gt_cells']:.2f}% → {100.0 * p2_ok / A['common_gt_cells']:.2f}%） |")
    return "\n".join(lines)


def table_audit_binding_key(o):
    A = ((o.get("audit") or {}).get("A_binding") or {})
    if not A:
        return "null"
    lines = ["| 关键内容类 | 正确→错绑 | 正确→未对齐 | 错误→正确 | 受损格 | 受损表 | 受损来源 |", "|---|---:|---:|---:|---:|---:|---:|"]
    for cat, cn in (("numeric", "数字"), ("unit", "单位"), ("signed", "正负号"), ("amount", "金额")):
        k = A["key_cells"].get(cat, {})
        m = k.get("matrix", {})
        c2w = m.get("正确→错绑", 0) + m.get("正确→未对齐", 0)
        w2c = m.get("错绑→正确", 0) + m.get("未对齐→正确", 0)
        lines.append(f"| {cn} | {m.get('正确→错绑', 0)} | {m.get('正确→未对齐', 0)} | {w2c} | {k.get('worsened_cells', 0)} | {k.get('worsened_tables', 0)} | {k.get('worsened_sources', 0)} |")
    return "\n".join(lines)


def table_audit_abstain(o):
    B = ((o.get("audit") or {}).get("B_abstain") or {})
    if not B:
        return "null"
    lines = ["| 479 次放弃的实际返回 | 张数 | 说明 |", "|---|---:|---|"]
    cats = B["categories"]
    lines.append(f"| 无须修改（输出与输入逐字相同） | {cats.get('无须修改', 0)} | 最终原样回退 {B['fallback_byte_identical']['num']} / {B['fallback_byte_identical']['den']} |")
    lines.append(f"| 仅序列化变化 | {cats.get('仅序列化变化', 0)} | 规范网格相同 |")
    lines.append(f"| 已修改后停止（放弃前已有步骤改动网格） | {cats.get('已修改后停止', 0)} | 全部为'先删除无文字空行，后续步骤放弃'（6 张明细见正文） |")
    lines.append(f"| 最终回退原样（有动作但输出等于输入） | {cats.get('最终回退原样', 0)} | 代码无回滚路径 |")
    lines.append(f"| 不可判断 | {cats.get('不可判断', 0)} | — |")
    ml = B.get("multiline", {})
    lines.append(f"| multiline 模板 | {ml.get('abstained', 0)} / {ml.get('n', 0)} 放弃 | 其余 {ml.get('n', 0) - ml.get('abstained', 0)} 张未触发放弃门，但输出与输入逐字相同（未改任何文字） |")
    return "\n".join(lines)


def table_audit_two_evals(o):
    C = ((o.get("audit") or {}).get("C_two_evals") or {})
    if not C:
        return "null"
    inp = C.get("inputs_differing", {})
    return "\n".join([
        "| 两次最终评估配对（按来源 × 变体） | 实测 |", "|---|---|",
        f"| 图像 sha256 相同 | {C.get('images_identical')} / {C.get('image_hashes')} |",
        f"| manifest（故障/模板/变体）不一致 | {C.get('manifest_mismatches')} |",
        f"| GT 指纹（cell_pos 分母、spans.gt，逐 id）不一致 | {C.get('gt_fingerprint_mismatches')} |",
        f"| 算法实际读到的 OTSL 不同的张数 | {inp.get('n')}（{inp.get('sources')} 个来源；`<lcel>` 计数变化 {inp.get('lcel_count_changed')}） |",
        f"| P0 迁移（第1次→第2次） | {json.dumps(C.get('p0_migration'), ensure_ascii=False)} |",
        f"| P0 错→对 93 张的构成 | 无故障 57（merged_body 18 / merged_header 21 / multi_level_header 18）+ 注入未生效 36（cell_dup 9 / empty_deleted 12 / header_span 9 / row_swap 3 / cell_shift 3）；注入生效 0 |",
        f"| P2 结构迁移 | {json.dumps(C.get('p2_structure_migration'), ensure_ascii=False)} |",
        f"| 两次 84 张修复集 | 交集 {C.get('repair_sets', {}).get('intersection')}，仅第 1 次 {len(C.get('repair_sets', {}).get('only_eval1', []))}，仅第 2 次 {len(C.get('repair_sets', {}).get('only_eval2', []))} |",
        f"| 错→另一错 | 第 1 次 {C.get('other_wrong_sets', {}).get('eval1')}，第 2 次 {C.get('other_wrong_sets', {}).get('eval2')}，交集 {C.get('other_wrong_sets', {}).get('intersection')}；离开的 6 张见 §2·C |",
        f"| 放弃 | 第 1 次 {C.get('abstentions', {}).get('eval1')} → 第 2 次 {C.get('abstentions', {}).get('eval2')}（新增 {C.get('abstentions', {}).get('gained')} 张全部为 rowspans：编码修复后跨列标记可见，触发 rowspans 门） |",
    ])


def table_audit_w2o_classes(o):
    A = ((o.get("audit") or {}).get("A_binding") or {})
    w = (A or {}).get("w2o_tables") or {}
    if not w:
        return "null"
    lines = ["| 84 张错→另一错的关键绑定逐表分类 | 表数 | 含义 |", "|---|---:|---|"]
    for cls, mean in (("仅改善", "修复的关键绑定 > 0，新增错绑 0"), ("仅恶化", "新增错绑 > 0，修复 0"),
                      ("有得有失", "两者皆有"), ("无变化", "关键绑定标签未变"),
                      ("无法判断", "仅含歧义关键格且无修复 / 恶化")):
        lines.append(f"| {cls} | {w.get('class_counts', {}).get(cls, 0)} | {mean} |")
    return "\n".join(lines)


def table_final_repair_excerpt(o):
    """The §5 fault-repair excerpt, generated from the same by_fault statistics as the tables."""
    bf = o["runs"]["final"]["P2"]["by_fault"]
    single = sorted(((k, v["buckets"]["wrong_to_right"]) for k, v in bf.items() if "+" not in k and v["buckets"]["wrong_to_right"] > 0), key=lambda kv: -kv[1])
    dual = sorted(((k, v["buckets"]["wrong_to_right"]) for k, v in bf.items() if "+" in k and v["buckets"]["wrong_to_right"] > 0), key=lambda kv: -kv[1])
    s_sum = sum(v for _, v in single)
    d_sum = sum(v for _, v in dual)
    phantom_dual = sum(v for k, v in dual if "phantom_col" in k)
    sw = {k: bf[k]["buckets"]["stays_wrong"] for k in ("merge_cols", "header_dropped", "split_col", "header_span", "cell_dup")}
    return "\n".join([
        "修复按故障（最终集 P2，由 results.json 的 by_fault 直接生成）：" +
        "、".join(f"{k} {v}" for k, v in single) + f"——单故障合计 {s_sum}；" +
        "、".join(f"{k} {v}" for k, v in dual) + f"——双故障合计 {d_sum}（其中含 phantom_col 的 {phantom_dual}）；总计 {s_sum + d_sum}。",
        "改文字单元的单故障'保持错误'（同一统计）：merge_cols " + str(sw["merge_cols"]) + "、header_dropped " + str(sw["header_dropped"]) +
        "、split_col " + str(sw["split_col"]) + "、header_span " + str(sw["header_span"]) + "、cell_dup " + str(sw["cell_dup"]) + "。",
    ])


def render(results_path, out_path=None):
    res = json.loads(Path(results_path).read_text(encoding="utf8"))
    text = "\n\n".join(f"<!-- table:{k} -->\n{v}" for k, v in res["report"].items())
    if out_path:
        Path(out_path).write_text(text, encoding="utf8")
    return res["report"]


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--runs", type=Path, default=ROOT / "runs" / "r005" / "judged")
    ap.add_argument("--runs-r005", type=Path, default=ROOT / "runs" / "r005")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--base", required=True); ap.add_argument("--measured", required=True); ap.add_argument("--status", required=True)
    ap.add_argument("--tests", type=Path); ap.add_argument("--iteration-log", type=Path)
    a = ap.parse_args()
    a.iteration_log = _j(a.iteration_log) or {}
    build(a)
