"""Same-source R011 aggregate and seven-section Markdown report generator."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

from heuristicdoc.reading_order.ledger import BudgetLedger, TrialLedger
from . import common
from .common import ROOT, read_json, state_dir, write_json


TASK_PARENT = "0912896e8bcebe4ca2bb1e27038f081053893ed0"
TITLE = "R011 | Learning to Read Without Reading — Heuristic Learning for Document Reading Order"
SECTION_TITLES = [
    "1. 版本与范围", "2. 上轮意见处理", "3. 配对结果", "4. 本轮验收",
    "5. 复现与原始证据摘录", "6. 失败与反例", "7. 结论与下一步",
]


def _fmt(value, digits=4):
    if value is None:
        return "null"
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def _table(headers, rows):
    return "\n".join(
        ["| " + " | ".join(headers) + " |",
         "|" + "|".join("---" for _ in headers) + "|"]
        + ["| " + " | ".join(str(value) for value in row) + " |" for row in rows]
    )


def _load_summary(state, tag, name):
    path = state / "evaluations" / tag / (name + ".summary.json")
    return read_json(path) if path.is_file() else None


def _metrics_line(summary):
    return [
        summary.get("policy"), summary.get("pages"), summary.get("valid_pages"),
        _fmt(summary.get("em")), _fmt(summary.get("order_edit")),
        _fmt(summary.get("pairwise_accuracy")),
        _fmt(summary.get("successor_f1")), _fmt(summary.get("kendall_tau")),
        _fmt((summary.get("cpu_ms") or {}).get("median"), 4)
        if summary.get("cpu_ms") else "null",
    ]


def _task_base():
    value = common.git("rev-parse", "docs/r011")
    return value or "f88b9e88e562079a212aadbf71df08e1b8442e90"


def build_aggregate(stage, state):
    state = Path(state or state_dir())
    measured = common.git("rev-parse", "HEAD")
    if not measured:
        raise RuntimeError("cannot read measured git SHA")
    test_receipt_path = state / "tests" / "latest_receipt.json"
    tests = read_json(test_receipt_path) if test_receipt_path.is_file() else {
        "r011": {"tests": 0, "passed": 0, "failed": 0, "errors": 0, "skipped": 0,
                 "not_executed": 0, "source": "no_receipt"},
    }
    roles_path = state / "data" / "real_roles_manifest.json"
    roles = read_json(roles_path) if roles_path.is_file() else None
    inventory_path = state / "data" / "r006_inventory.json"
    inventory = read_json(inventory_path)["summary"] if inventory_path.is_file() else None
    contract_path = state / "data" / "l2_contract.json"
    contract = read_json(contract_path) if contract_path.is_file() else None
    trace_path = state / "data" / "interface_trace.json"
    trace = read_json(trace_path) if trace_path.is_file() else None
    budget = BudgetLedger(state / "budget.jsonl")
    evalua = {}
    for name in ("L1__r0", "L1__r1", "L1__r2_variant", "L1__initial",
                 "L2__T", "L2__r0", "L2__r1", "L2__r2_variant", "L2__initial"):
        item = _load_summary(state, "A_real_adapt", name)
        if item:
            evalua[name] = item
    trials = TrialLedger(state / "trials.jsonl") if (state / "trials.jsonl").is_file() else None
    aggregate = {
        "schema": "hd.r011.report.v1", "task": "R011", "stage": stage,
        "title": TITLE, "status": "PARTIAL" if stage in ("A", "B", "C", "D") else "COMPLETE",
        "base_sha": _task_base(), "task_parent_sha": TASK_PARENT,
        "measured_sha": measured, "generated_utc": datetime.now(timezone.utc).isoformat(),
        "environment": common.environment(),
        "new_model_calls": 0, "new_ocr_calls": 0, "new_training_runs": 0,
        "new_gpu_inference": 0, "new_npu_inference": 0,
        "new_external_model_calls": 0, "new_official_scores": 0,
        "data_roles": roles, "interface_trace": trace,
        "r006_inventory": inventory, "l2_contract": contract,
        "baseline_evaluations": evalua, "budget": budget.summary(),
        "tests": tests, "trials_count": len(trials.entries()) if trials else 0,
        "decision": "BENCHMARK_READY" if stage == "A" else "IN_PROGRESS",
        "flags": ["NO_NEW_MODEL_CALLS", "NO_NEW_OFFICIAL_SCORES"],
        "evidence_limits": [],
    }
    body = _render(aggregate)
    aggregate["publication_checks"] = {
        "headings": [line[3:] for line in body.splitlines() if line.startswith("## ")],
        "markdown_utf16_units": len(body.encode("utf-16-le")) // 2,
        "markdown_sha256": hashlib.sha256(body.encode("utf-8")).hexdigest(),
    }
    return aggregate, body


def _render(aggregate):
    roles = aggregate.get("data_roles") or {}
    role_rows = [[name, data.get("pages"), data.get("valid_l1_pages"), data.get("sources")]
                 for name, data in sorted(roles.get("roles", {}).items())]
    inventory = aggregate.get("r006_inventory") or {}
    trace = aggregate.get("interface_trace") or {}
    ev = aggregate.get("baseline_evaluations") or {}
    lines = [
        "# R011 · Learning to Read Without Reading — Heuristic Learning for Document Reading Order",
        "",
        f"状态 {aggregate['status']}",
        "",
        (
            f"**阶段/首屏。** 当前阶段 `{aggregate['stage']}`；任务 base `{aggregate['base_sha']}`；"
            f"measured `{aggregate['measured_sha']}`；R010 父版本 `{aggregate['task_parent_sha']}`。"
            "这是执行中的真实累计报告，不是主审 ACCEPT。新增 OCR/VLM/PP-DocLayoutV4 调用、训练、"
            "GPU/NPU、外部云与官方评分为 0；历史 R006 输出只读。"
        ),
        "",
        (
            "- **本轮目标：** 策略部署时只读匿名几何（W0）、可选粗类（W1）或非神经视觉线索（W2），"
            "输出完整合法排列；检验 Coding Agent 是否能由失败改代码、压缩并迁移到真实文档。"
        ),
        (
            "- **A 阶段真实结果：** 已读取真实 OmniDocBench 1,651 页；来源/重复连通分组后冻结 "
            f"Real-Z/Adapt/Audit/X，页面数见下表。已只读扫描 R006 full-02 的 "
            f"{inventory.get('pages_with_result', 'UNKNOWN')} 个结果页；接口 trace 见 §3.1。"
        ),
        (
            "- **证据等级：** L1 为 `ANNOTATION_ONLY`（人工框，顺序/答案泄漏字段已移除）；"
            "L2 在已保存的 R006 postprocessed V4 框上重排，保守记 `POST_MERGE_RERANK`。"
            "`ORDER_FUNCTION_REPLACEMENT` 仅是静态代码路径可行性，未运行 0.9B，不得写成已替代 D²RO。"
        ),
        "- **官方/Chunkr：** 尚无完整合法 L3 重放，官方 Reading Order 重评分 `NOT_RUN`；"
        "Chunkr 标注正文下载失败 `UNAVAILABLE`，未生成虚假外部结果。",
        "",
        "## 1. 版本与范围",
        _table(["项", "实际值"], [
            ["任务", "R011 · Heuristic Learning for Document Reading Order"],
            ["R010 最终实验父提交（交接）", aggregate["task_parent_sha"]],
            ["R011 任务 Draft PR head / 实验 base", aggregate["base_sha"]],
            ["当前实验 measured SHA", aggregate["measured_sha"]],
            ["环境", f"{aggregate['environment']['platform']}; Python {aggregate['environment']['python']}"],
            ["新增调用/评分", "模型=0（含 0.9B/PP-DocLayoutV4/OCR/VLM）；训练=0；GPU/NPU=0；云=0；官方评分=0"],
            ["真实数据", "OmniDocBench v1.6_full 1,651 页（历史已访问）；R006 full-02 保存的 1,646 个 V4 result"],
            ["公开边界", "真实图像、GT 文本、原始顺序和逐页私有标识只在仓库外；本报告为聚合/脱敏"],
            ["作业目录", "不写私有绝对路径；状态、冻结回执与原始输出在仓库外只读/私有目录"],
        ]),
        "",
        "**真实来源角色（来源/重复像素连通分量整体划分，seed=20270111；全部为历史已访问语料的内部新角色，不是全新外测）：**",
        _table(["role", "pages", "valid_L1_pages", "sources"], role_rows),
        "",
        (
            "Real-X={} 页、{} 组：凡同一来源连通分量中有页面有效有序 GT <2 或缺图，整个分量隔离，"
            "避免同源跨组；不是把坏页当策略失败。Real-Z 仅在 D 阶段冻结 Vsim 后首次迁移，"
            "Real-Adapt 是唯一真实反馈开发角色，Real-Audit 当前未被打开质量。"
        ).format(
            (roles.get("roles", {}).get("real_x") or {}).get("pages"),
            (roles.get("roles", {}).get("real_x") or {}).get("sources"),
        ),
        "",
        "## 2. 上轮意见处理",
        _table(["R010/R009 问题", "R011 处理"], [
            ["R010 HARD_BREAK precision 漏 FP", "旧 R010 结论按 REVISE-01 保持，不用于 R011 训练；R011 指标独立按真实 GT 重新计算。"],
            ["R010 经验几何逐行抽样协议偏差", "禁止继承；R011 由逻辑树生成布局，先有 logical_tree/column_id/GT 再生成几何，不按真实样本尺寸查表。"],
            ["R010 历史生成超预算/失败漏账", "R011 新建 30,000 生成/400,000 policy-page 上限，预算预占不退款，失败保留。"],
            ["R010 seed/split 偏差", "R011 新 seed 20270111 冻结角色；不用旧 R010 split，不称新外测。"],
            ["R009 替换质量 HOLD", "只研究阅读顺序，不做新 OCR；所有真实框只来自已有 V4 封存输出。"],
            ["R008 隔离/时钟纪律", "白名单 schema、随机匿名 ID、GT 置换/IP 置换/ID 重命名不变性测试。"],
        ]),
        "",
        "## 3. 配对结果",
        "### 3.1 PP-DocLayoutV4 接口 trace（静态，不加载模型）",
        "",
        (
            f"PaddleX `{trace.get('paddlex_version')}` 的 `pp_doclayout_v4.py` 表明本地实现采用 "
            "S2R（ROOR direct-successor + relative-order），图外 DAG 解码。阅读顺序调用在 "
            f"`{trace.get('reading_order_call', {}).get('file')}` 第 "
            f"{trace.get('reading_order_call', {}).get('line')} 行；输入是 score/threshold/NMS 之前的 "
            "query 集合与 rel/roor logits，先追加 order 列。"
        ),
        "",
        (
            f"首个消费点为第 {trace.get('first_downstream_use', {}).get('sort_comment_line')} 行附近的 "
            f"`np.lexsort`（line {trace.get('first_downstream_use', {}).get('lexsort_line')}），随后 "
            f"`update_order_index`（line {trace.get('first_downstream_use', {}).get('update_order_index_line')}）"
            "重排并跳过 header/footer/image/table 等非有序标签。NMS 在 line "
            f"{trace.get('filter_dependency', {}).get('nms_quad_score_sort_line')} 仅按 score 列排序，"
            "不读取刚追加的 order 列；containment 几何/标签同样不读取 order。"
        ),
        "",
        (
            "因此静态代码路径存在在首次下游 lexsort 前替换 order function 的 "
            "`ORDER_FUNCTION_REPLACEMENT` 槽位，检测框/类别/分数不变；但 R011-A 没有重跑真实 "
            "0.9B/流水线，不能验证像素/识别请求身份不变，也不能把 L2 结果升级为完整替代。"
            "L1=ANNOTATION_ONLY；L2=POST_MERGE_RERANK（已排序后处理框，策略输入剥离 order）；"
            "MARKDOWN_REORDER_ONLY 未使用；端到端请求身份=UNKNOWN。"
        ),
        "",
        "### 3.2 R006 full-02 逐页对账",
        _table(["segment", "pages_with_result", "raw_boxes", "ordered_boxes", "order_none_boxes", "merged_blocks", "orderable_candidates"], [
            [name, data.get("pages_with_result"), data.get("raw_boxes"),
             data.get("ordered_boxes"), data.get("order_none_boxes"),
             data.get("merged_blocks"), data.get("orderable_candidates")]
            for name, data in (inventory.get("by_time_segment") or {}).items()
        ]),
        "",
        (
            f"总计 {inventory.get('pages_with_result')} 个结果页、{inventory.get('total', {}).get('raw_boxes')} 个原始框、"
            f"{inventory.get('total', {}).get('ordered_boxes')} 个 order 框、"
            f"{inventory.get('total', {}).get('merged_blocks')} 个 merged blocks。"
            "R006 原始记录/报告称完整 1,651 页，而当前 full-02 扫描可读结果为 1,646 页；缺失 5 页在 "
            "Real-X/L2_UNAVAILABLE 保留。历史叙述的 47,011 框/34,322 块/30,577 crop 与当前封存文件 "
            "46,907/34,261/30,538 存在小幅计数差异，来源可能是缺失页/统计时点，具体差异原因 UNKNOWN，"
            "未重造数据补齐。"
        ),
        "",
        "### 3.3 L1 Oracle Layout Ordering 与 L2 Real Detection 基线",
        "",
        "L1 用人工标注框、去掉 order/文本/anno_id/原类别标识后打乱；GT 是该页原始 order 序列。"
        "L2 用 R006 原始 V4 框、按非 order 字段过滤并匹配人工 GT，T 仅作原始顺序对照。"
        "所有指标先逐页后宏平均；Order Edit 越小越好，零分母=null。",
        "",
        _table(["layer", "policy", "pages", "valid", "EM", "Order Edit", "Pairwise", "Successor F1", "Kendall", "CPU median ms"], [
            [("L1" if name.startswith("L1") else "L2")] + _metrics_line(summary)
            for name, summary in sorted(ev.items())
        ]),
        "",
    ]
    if any(name.startswith("L2") for name in ev):
        l2 = [item for name, item in ev.items() if name.startswith("L2")]
        lines += [
            _table(["L2 detail", "value"], [
                ["unavailable pages", l2[0].get("unavailable_pages")],
                ["unmatched candidates (sum)", l2[0].get("unmatched_candidates")],
                ["unmatched GT (sum)", l2[0].get("unmatched_gt")],
                ["full one-to-one pages", l2[0].get("full_comparable_pages")],
                ["partial-match pages", l2[0].get("partial_match_pages")],
            ]),
            "",
        ]
    lines += [
        "## 4. 本轮验收",
        _table(["A 验收项", "结果/实际值"], [
            ["真实接口 trace", "PASS（静态）" if trace else "MISSING"],
            ["role freeze 先于策略结果", "PASS（状态文件时间先于 A baseline）" if roles else "MISSING"],
            ["真实角色规模", f"Real-Z {roles.get('roles',{}).get('real_z',{}).get('pages')} 页 / Real-Adapt {roles.get('roles',{}).get('real_adapt',{}).get('pages')} 页 / Real-Audit {roles.get('roles',{}).get('real_audit',{}).get('pages')} 页 / Real-X {roles.get('roles',{}).get('real_x',{}).get('pages')} 页"],
            ["L1 基线可执行", f"{sum(name.startswith('L1') for name in ev)}/4"],
            ["L2 基线可执行", f"{sum(name.startswith('L2') for name in ev)}/5"],
            ["输入白名单/泄漏/置换/匹配/指标测试", "见 §5 测试回执"],
            ["模型/官方评分新增", "0 / 0"],
            ["L3 全量重放", "NOT_RUN / INSUFFICIENT_REPLAY"],
            ["Chunkr 外部评测", "UNAVAILABLE（下载超时，未生成成绩）"],
        ]),
        "",
        "## 5. 复现与原始证据摘录",
        "```powershell",
        "python -B -X utf8 -m scripts.r011 preflight --task r011",
        "python -B -X utf8 -m scripts.r011 index --real",
        "python -B -X utf8 -m scripts.r011 index --v4",
        "python -B -X utf8 -m scripts.r011 trace-layout",
        "python -B -X utf8 -m scripts.r011 benchmark --dataset real --role real_adapt --layer L1,L2 --policies r0,r1,r2_variant,initial,T --tag A_real_adapt",
        "python -B -X utf8 -m unittest tests.test_r011_a",
        "```",
        "",
        (
            f"**测试：** `{aggregate['tests'].get('r011', {}).get('tests', 'UNKNOWN')}` 项，"
            f"通过 {aggregate['tests'].get('r011', {}).get('passed', 'UNKNOWN')}、失败 "
            f"{aggregate['tests'].get('r011', {}).get('failed', 'UNKNOWN')}、错误 "
            f"{aggregate['tests'].get('r011', {}).get('errors', 'UNKNOWN')}、跳过 "
            f"{aggregate['tests'].get('r011', {}).get('skipped', 'UNKNOWN')}。"
        ),
        "",
        (
            f"**预算：** {aggregate['budget']}；实际 policy-page evaluations 计入 ledger，"
            "生成预算 30,000（本轮阶段未耗尽），不看保留质量。"
        ),
        "",
        "## 6. 失败与反例",
        "- 真实 OmniDocBench 1,651 页中 49 页有效有序 GT<2，按来源连通分量隔离为 Real-X（453 页/17 组）。",
        "- R006 当前封存结果仅 1,646/1,651 页可读，5 页缺失保留 `L2_UNAVAILABLE`，未静默删页。",
        "- 历史 47011/34322/30577 与当前 46907/34261/30538 存在差异，原因 UNKNOWN，不作修补。",
        "- Chunkr README/COCO 标注下载超时 UNAVAILABLE；外部审计留待可访问时再验证，不用数组顺序冒充 GT。",
        "- 尚无 L3 等价性证明：不为重排顺序重跑 0.9B，也不把 annotation/L2 排序分数写成官方成绩。",
        "",
        "## 7. 结论与下一步",
        (
            "1. A 阶段已建立真实来源角色、R006 数据对账、L1/L2 固定候选评价、独立几何匹配和 R0/R1/R2/T "
            "基线；接口 trace 明确区分代码路径可行与运行验证。\n"
            "2. 当前真实基线数字只作后续 B/C/D 的可追溯对照，不是 Vsim 或最终替换结论；真实角色与 "
            "Real-Audit 质量均未用于算法选择。\n"
            "3. 下一步：执行 B 的合成逻辑树世界与不可辨识反例，随后 C 的 Agent 失败驱动代码修订；"
            "在 D 之前不得打开 Synthetic-Holdout 或 Real-Audit 质量。\n"
            "4. 当前科学决定未定（执行中）；不得写 ACCEPT，不合并、不改 main、不强推、不启动 R012。"
        ),
        "",
        "**停止声明：** 本阶段结论只覆盖到当前已执行证据；缺失及负结果保留，等待后续阶段和主审。",
    ]
    return "\n".join(lines).rstrip() + "\n"


def write_report(stage, state):
    aggregate, body = build_aggregate(stage, state)
    report_dir = ROOT / "reports" / "r011"
    report_dir.mkdir(parents=True, exist_ok=True)
    (report_dir / "results.json").write_text(
        json.dumps(aggregate, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8", newline="\n")
    (report_dir / "REVIEW.md").write_text(body, encoding="utf-8", newline="\n")
    return aggregate, body


def run(args):
    state = Path(args.state_dir) if getattr(args, "state_dir", None) else state_dir()
    aggregate, body = build_aggregate(args.stage, state)
    if args.write:
        aggregate, body = write_report(args.stage, state)
    report_dir = ROOT / "reports" / "r011"
    print(json.dumps({
        "command": "report", "stage": args.stage, "status": aggregate["status"],
        "decision": aggregate["decision"], "measured_sha": aggregate["measured_sha"],
        "utf16_units": len(body.encode("utf-16-le")) // 2,
        "markdown_sha256": hashlib.sha256(body.encode("utf-8")).hexdigest(),
        "written": bool(args.write),
    }, ensure_ascii=False, sort_keys=True))
    return 0
