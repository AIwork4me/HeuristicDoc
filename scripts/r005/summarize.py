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
        ("10 CPU P50 / P95 耗时", lambda o: f"{o['ms_p50']:.1f} / {o['ms_p95']:.1f} ms / 表"),
        ("11 峰值 RAM", lambda o: f"{o['peak_ram_mib']} MiB"),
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
                                   if r["bucket"] in ("right_to_wrong", "wrong_to_other_wrong")][:60]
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
                         "scope": "synthetic injected faults (A) and four exposed real regions (B) only; no claim about real-model accuracy"}}
    out = {
        "task": "R005", "schema": "hd.r005.results.v1", "base_sha": a.base, "measured_sha": a.measured, "freeze_commit": prereg["frozen"]["commit"] if prereg else None,
        "status": a.status, "decision": decision, "submission": {"number": 1, "kind": "first submission"},
        "environment": {"os": platform.platform(), "python": platform.python_version(), "pillow": __import__("PIL").__version__, "numpy": __import__("numpy").__version__,
                        "cpu_count": __import__("os").cpu_count(), "gpu": "none used (R005 is CPU-only)", "model_calls": 0, "network": 0},
        "datasets": datasets, "final_evaluation_marker": final_marker,
        "runs": runs_slim,
        "final_first_evaluation": {alg: {"overall": j["overall"], "note": "first single evaluation, before the span-encoding fix of the dataset (kept, disclosed)"} for alg, j in eval1.items() if j},
        "r004_traces": {alg: ({"summary": t["summary"], "rows": [{k: r[k] for k in ("page", "category", "variant", "input_shape", "pred_shape", "bucket", "binding", "cell_pos", "text_fidelity", "changed", "abstain", "exposure", "structure_exact", "input_exact")} for r in t["rows"]]} if t else None) for alg, t in r004.items()},
        "demo": demo, "tests": ({k: v for k, v in tests.items() if k not in ("ledger_tests", "revise_tests", "seal_tests", "per_module")} if tests else None),
        "prereg": prereg,
        "r006": {"direction": decision["module"] or "layout detection off the CPU (PP-DocLayoutV4 → ONNX Runtime DirectML on the XTX) — recommended, see docs/R006_PERF_ANALYSIS.md",
                 "evidence": {"layout_ms": 19516, "layout_share": 0.5774, "select_crop_encode_ms": 6094, "requests_ms": 7361, "pure_text_ms": 705, "pages": 12,
                              "layout_per_page_ms": [2063, 1656, 1610, 1562, 1547, 1594, 1547, 1562, 1593, 1578, 1610, 1594],
                              "layout_model": "PP-DocLayoutV4, arch DETR, input 800×800, run_mode paddle, device cpu"}},
        "iteration_log": a.iteration_log,
        "limits": prereg.get("known_limits_declared_before_the_final_set") if prereg else [],
        "groups": {"A_injected_synthetic": "dev / challenge / final (faults injected by faults.py)", "B_real_model_error_exposed": "4 authorised R004 table regions",
                   "C_independent_synthetic_check": "final set, generated after the freeze, evaluated once", "D_public_exploratory": "none in R005"},
        "report_tables": ["datasets", "versions_dev", "versions_challenge", "final_metrics", "final_by_template", "final_by_fault", "final_by_variant",
                          "final_abstain_reasons", "r004_regions", "eval1_vs_eval2"],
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
           "header_levels": "2–3 级表头：不支持", "clusters_mismatch": "多数行的文字簇数与格数不符", "header_count": "删列后表头数与列数不符"}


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
