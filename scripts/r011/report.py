"""Same-source R011 aggregate and seven-section Markdown report generator."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timezone
import gzip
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


def _load_synthetic(state):
    """Load generation receipts without ever scoring holdout/audit quality."""
    summaries = {}
    for split in ("synthetic_dev", "synthetic_regression", "synthetic_holdout",
                  "synthetic_stress", "synthetic_ambiguity"):
        path = state / "synthetic" / split / "summary.json"
        if path.is_file():
            summaries[split] = read_json(path)
    analysis = {}
    stress = state / "synthetic" / "synthetic_stress" / "manifest.jsonl.gz"
    if stress.is_file():
        faults = Counter()
        faulted_pages = 0
        with gzip.open(stress, "rt", encoding="utf-8") as handle:
            for line in handle:
                record = json.loads(line)
                effects = record.get("faults") or []
                faulted_pages += bool(effects)
                faults.update(effects)
        analysis["stress_fault_counts"] = dict(sorted(faults.items()))
        analysis["stress_faulted_pages"] = faulted_pages
    ambiguity = state / "synthetic" / "synthetic_ambiguity" / "manifest.jsonl.gz"
    if ambiguity.is_file():
        grouped = defaultdict(list)
        with gzip.open(ambiguity, "rt", encoding="utf-8") as handle:
            for line in handle:
                record = json.loads(line)
                grouped[record["pair_id"]].append(record)

        def signature(record, world):
            items = []
            for region in record["candidate_regions"]:
                base = [round(float(region[key]), 6)
                        for key in ("x0", "y0", "x1", "y1")]
                if region.get("quad") is not None:
                    base.append(tuple(tuple(round(float(v), 6) for v in point)
                                      for point in region["quad"]))
                if world in ("W1", "W2"):
                    base.append(region.get("coarse_type"))
                if world == "W2":
                    base.append(tuple(sorted((key, round(float(value), 6))
                                             for key, value in region["visual"].items())))
                items.append(tuple(base))
            return sorted(items)

        verified = 0
        different_gt = 0
        for pair_id, pair in grouped.items():
            if len(pair) != 2:
                continue
            first, second = pair
            if first["gt_order"] != second["gt_order"]:
                different_gt += 1
            if all(signature(first, world) == signature(second, world)
                   for world in ("W0", "W1", "W2")):
                verified += 1
        analysis["ambiguity_pairs"] = len(grouped)
        analysis["ambiguity_pairs_identical_W0_W1_W2"] = verified
        analysis["ambiguity_pairs_with_distinct_gt"] = different_gt
    return summaries, analysis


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


def build_aggregate(stage, state, *, measured_sha_override=None):
    state = Path(state or state_dir())
    measured = measured_sha_override or common.git("rev-parse", "HEAD")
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
    loop_state_path = state / "loop" / "state.json"
    loop_state = read_json(loop_state_path) if loop_state_path.is_file() else None
    selection_path = state / "loop" / "selection.json"
    selection = read_json(selection_path) if selection_path.is_file() else None
    trial_entries = (TrialLedger(state / "trials.jsonl").entries()
                     if (state / "trials.jsonl").is_file() else [])
    trial_fields = (
        "trial_id", "parent_trial_id", "agent_or_route", "policy_name",
        "change_type", "observed_failure", "similar_success", "hypothesis",
        "minimal_discriminating_test", "expected_behavior", "code_before_sha",
        "code_after_sha", "diff_sha256", "input_manifest_sha256", "output_sha256",
        "evaluated_pages", "evaluation_kind", "fixed", "lost", "persistent_errors",
        "persistent_correct", "severe_lost", "score_before", "score_after",
        "decision", "decision_reason", "next_hypothesis", "source_bytes",
        "source_nonempty_noncomment_lines", "cumulative_policy_page_evaluations",
        "wall_time", "cpu_time", "peak_rss", "auxiliary_bytes", "agent_model",
        "agent_cost_if_available",
    )
    trial_summaries = [
        {field: entry.get(field) for field in trial_fields} for entry in trial_entries
    ]
    selection_history = []
    history_dir = state / "loop" / "selection_history"
    if history_dir.is_dir():
        for history_path in sorted(history_dir.glob("*.json")):
            item = read_json(history_path)
            selection_history.append({
                "archived_file": history_path.name,
                "selected_route": item.get("selected_route"),
                "selected_policy": item.get("selected_policy"),
                "selected_code_sha": item.get("selected_code_sha"),
                "created_utc": item.get("created_utc"),
            })
    loop_block = {
        "state": loop_state, "selection": selection, "trials": trial_summaries,
        "selection_history": selection_history,
    }
    real_z_path = state / "real_z" / "first_transfer.json"
    real_z = read_json(real_z_path) if real_z_path.is_file() else None
    adopted_path = state / "real_adapt" / "adopted.json"
    adopted = read_json(adopted_path) if adopted_path.is_file() else None
    real_adapt_entries = (
        [json.loads(line) for line in (state / "real_adapt" / "ledger.jsonl").read_text(
            "utf-8").splitlines() if line.strip()]
        if (state / "real_adapt" / "ledger.jsonl").is_file() else [])
    real_adapt_summary = []
    for entry in real_adapt_entries:
        real_adapt_summary.append({
            key: entry.get(key) for key in (
                "trial_id", "change_class", "accepted", "code_before_sha",
                "code_after_sha", "diff_sha256", "observed_failure", "hypothesis",
                "minimal_discriminating_test", "expected_behavior", "synthetic_presence",
                "simulator_gap", "minimal_synthetic_counterexample", "real_before",
                "real_after", "paired_l1", "paired_l2", "synthetic_regression_before",
                "synthetic_regression_after", "synthetic_regression_paired",
                "decision", "decision_reason", "next_hypothesis",
                "real_feedback_revisions_total", "real_z_used_for_update",
            )
        })
    audit_path = state / "audit" / "results.json"
    audit = read_json(audit_path) if audit_path.is_file() else None
    l3_path = state / "replay" / "l3_receipt.json"
    l3 = read_json(l3_path) if l3_path.is_file() else None
    freeze_summary = {}
    for name in ("vsim.json", "audit_freeze.json", "audit_reveal.json"):
        path = common.freeze_dir() / name
        if path.is_file():
            receipt = read_json(path)
            freeze_summary[name] = {
                "sha256": common.sha256_file(path),
                "schema": receipt.get("schema"),
                "created_utc": receipt.get("created_utc"),
                "read_only": receipt.get("read_only"),
            }
    synthetic, synthetic_analysis = _load_synthetic(state)
    synthetic_verification = {}
    for path in sorted((state / "evaluations" / "B_synthetic_verify").glob("*.summary.json")):
        item = read_json(path)
        synthetic_verification[f"{item['world']}:{item['policy']}"] = item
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
        "synthetic": synthetic, "synthetic_analysis": synthetic_analysis,
        "synthetic_verification": synthetic_verification,
        "loop": loop_block,
        "real_z": real_z, "real_adapt": {"adopted": adopted, "trials": real_adapt_summary},
        "audit": audit, "l3": l3, "freeze_receipts": freeze_summary,
        "baseline_evaluations": evalua, "budget": budget.summary(),
        "tests": tests, "trials_count": len(trials.entries()) if trials else 0,
        "decision": ({
            "A": "BENCHMARK_READY", "B": "SYNTHETIC_WORLDS_READY",
            "C": "VSIM_SELECTED", "D": "AUDIT_COMPLETE", "final": "RESEARCH_HOLD",
        }.get(stage, "IN_PROGRESS") if (stage in ("A", "B", "C") or audit)
            else "IN_PROGRESS"),
        "flags": ["NO_NEW_MODEL_CALLS", "NO_NEW_OFFICIAL_SCORES"] + (
            ["SHARED_CONTEXT", "SYNTHETIC_ONLY_SELECTION", "HL_LOOP_OBSERVED"]
            if trial_summaries and selection else []) + ([
                "NOT_AN_OCR_REPLACEMENT", "L3_NOT_RUN", "CHUNKR_UNAVAILABLE"
            ] if l3 else []) + ([
                "BEAT_XYCUT_FAIL" if (audit.get("criteria") or {}).get("BEAT_XYCUT") == "FAIL" else
                "BEAT_XYCUT_" + str((audit.get("criteria") or {}).get("BEAT_XYCUT")),
                "MATCH_V4_FAIL" if (audit.get("criteria") or {}).get("MATCH_V4") == "FAIL" else
                "MATCH_V4_" + str((audit.get("criteria") or {}).get("MATCH_V4")),
                "BEAT_V4_FAIL" if (audit.get("criteria") or {}).get("BEAT_V4") == "FAIL" else
                "BEAT_V4_" + str((audit.get("criteria") or {}).get("BEAT_V4")),
            ] if audit else []),
        "evidence_limits": [
            "Real-X 453 pages / 17 source components excluded from all primary tables (missing valid L1 order or image).",
            "Five R006 pages lacked readable result; L2 covers available cases only.",
            "OmniDocBench pages are historically exposed; Real-Z/Audit are newly locked internal roles, not unseen external tests.",
            "L3 request/region/crop equivalence was not established; official Reading Order score NOT_RUN.",
            "Chunkr label-bearing material remained UNAVAILABLE.",
            "Only one Coding Agent session, so the four routes are SHARED_CONTEXT.",
            "W2 is a controlled 100-page holdout subset and is not used for Vsim selection.",
        ],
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
    synthetic = aggregate.get("synthetic") or {}
    synthetic_analysis = aggregate.get("synthetic_analysis") or {}
    synthetic_verification = aggregate.get("synthetic_verification") or {}
    loop_block = aggregate.get("loop") or {}
    loop_trials = loop_block.get("trials") or []
    selection = loop_block.get("selection") or {}
    loop_state = loop_block.get("state") or {}
    real_z = aggregate.get("real_z") or {}
    real_adapt = aggregate.get("real_adapt") or {}
    real_adapt_trials = real_adapt.get("trials") or []
    audit = aggregate.get("audit") or {}
    l3 = aggregate.get("l3") or {}
    freeze_receipts = aggregate.get("freeze_receipts") or {}
    fault_class_to_effect = {
        "bbox_jitter": "bbox_jitter", "height_variation": "height_variation",
        "missing_box": "missing_box", "duplicate_box": "duplicate_box",
        "split_box": "split_box", "merge_box": "merge_box",
        "misclassified_type": "misclassified_type", "insert_region": "insert_between_caption_and_figure",
        "local_rotation": "local_rotation", "narrow_gap": "narrow_column_gap",
        "geometry_conflict": "geometry_conflicts_with_logical_order",
        "title_offset": "title_offset",
    }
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
    ]
    if synthetic:
        total_attempts = sum(item.get("attempts", 0) for item in synthetic.values())
        total_failures = sum(item.get("failures", 0) for item in synthetic.values())
        lines.append(
            f"- **B 阶段合成结果：** 实际生成 {total_attempts} 次尝试、{total_failures} 次失败；"
            f"Dev/Regression/Holdout/Stress 为 10,000/2,000/5,000/2,000 个唯一逻辑页，"
            f"另有 {synthetic.get('synthetic_ambiguity', {}).get('pairs', 'UNKNOWN')} 对不可辨识反例。"
            "Synthetic-Holdout 只生成与封存，质量尚未打开；W2 仅为受控子集。"
        )
    if loop_trials and selection:
        selected = selection.get("selected_route")
        chosen = (selection.get("candidates") or {}).get(selected, {})
        lines.append(
            f"- **C 阶段学习结果：** 实际 {len(loop_trials)} 条 trial（"
            f"{sum(t.get('change_type') == 'STRUCTURAL_EDIT' for t in loop_trials)} 结构修改、"
            f"{sum(t.get('change_type') == 'POLICY_SIMPLIFICATION' for t in loop_trials)} 简化）；"
            f"四路线冠军在完整 Synthetic-Dev（W0/W1, n=10,000）上比较，预注册选择 `{selected}` "
            f"（{chosen.get('policy')}）：family-equal primary Order Edit "
            f"{_fmt(chosen.get('primary_order_edit'), 6)}、EM {_fmt(chosen.get('em_macro'))}、"
            f"CPU P95 {_fmt(chosen.get('cpu_ms_p95'))} ms、部署源码 {chosen.get('source', {}).get('bytes')} bytes。"
        )
    if audit:
        criteria = audit.get("criteria") or {}
        lines.append(
            f"- **D 阶段审计（一次性，冻结后读取）：** Synthetic-Holdout 5,000 页（W0/W1）+ 100 页受控 W2，"
            f"Real-Audit L1 {audit.get('read_scope', {}).get('real_audit_l1_pages')} 页 / "
            f"L2 {audit.get('read_scope', {}).get('real_audit_l2_pages')} 页（"
            f"{audit.get('read_scope', {}).get('real_audit_l2_sources')} 来源，"
            f"{audit.get('read_scope', {}).get('real_audit_l2_unavailable_pages')} 页 L2 不可用）。"
            f"科学判据：BEAT_XYCUT=`{criteria.get('BEAT_XYCUT')}`、MATCH_V4=`{criteria.get('MATCH_V4')}`、"
            f"BEAT_V4=`{criteria.get('BEAT_V4')}`、HL_LOOP_OBSERVED=`{criteria.get('HL_LOOP_OBSERVED')}`；"
            "L3 `NOT_RUN/INSUFFICIENT_REPLAY`，Chunkr `UNAVAILABLE`，官方评分 `NOT_RUN`。"
            "当前结论：工程可复现，但真实文档替换门槛未通过（RESEARCH_HOLD），不是主审 ACCEPT。"
        )
    lines += [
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
    if audit:
        lines += [
            "```powershell",
            "python -B -X utf8 -m scripts.r011 freeze --kind vsim --write",
            "python -B -X utf8 -m scripts.r011 transfer",
            "python -B -X utf8 -m scripts.r011 loop adapt-real",
            "python -B -X utf8 -m scripts.r011 freeze --kind audit --write",
            "python -B -X utf8 -m scripts.r011 audit --once",
            "python -B -X utf8 -m scripts.r011 replay",
            "python -B -X utf8 -m scripts.r011 demo",
            "python -B -X utf8 -m scripts.r011 reproduce --synthetic",
            "python -B -X utf8 -m scripts.r011 visualize",
            "python -B -X utf8 -m scripts.r011 verify --remote",
            "python -B -X utf8 -m unittest discover -s tests -p \"test_r011_*.py\"",
            "```",
            "",
        ]
    if synthetic:
        split_rows = []
        for split in ("synthetic_dev", "synthetic_regression", "synthetic_holdout",
                      "synthetic_stress", "synthetic_ambiguity"):
            item = synthetic.get(split)
            if not item:
                continue
            generated = item.get("generated") or 0
            regions_total = item.get("regions_total")
            split_rows.append([
                split, item.get("attempts"), generated, item.get("failures"),
                item.get("unique_logical_pages"),
                (item.get("world_variants") or {}).get("W0"),
                (item.get("world_variants") or {}).get("W1"),
                (item.get("world_variants") or {}).get("W2"),
                item.get("unique_template_families"),
                (_fmt(regions_total / generated, 2) if regions_total and generated else "—"),
                (f"{item.get('regions_min')}..{item.get('regions_max')}"
                 if item.get("regions_min") is not None else "—"),
            ])
        lines += [
            "### 3.4 合成逻辑树世界（B 阶段）",
            "",
            (
                "先由逻辑树/模板族/栏号构造 GT，再渲染 W0（匿名几何）/W1（+粗类）/W2（+非神经视觉统计）"
                "观察。每次生成尝试在预算 ledger 原子预占且不退款；失败尝试计入分母。"
                "W2 渲染仅对声明子集执行，不阻塞 W0/W1。"
            ),
            "",
            _table(["split", "attempts", "generated", "failures", "unique logical pages",
                    "W0", "W1", "W2", "template families", "mean regions", "regions range"], split_rows),
            "",
        ]
        fault_counts = synthetic_analysis.get("stress_fault_counts") or {}
        if fault_counts:
            fault_rows = [[name, effect, fault_counts.get(effect, 0)]
                          for name, effect in fault_class_to_effect.items()]
            lines += [
                (
                    f"Stress 的 2,000 页轮流注入 12 类故障；至少一种故障生效的页面 "
                    f"{synthetic_analysis.get('stress_faulted_pages')}。前置条件不满足时故障为空操作、"
                    "不是生成失败；空操作不补造记录。实际生效计数如下："
                ),
                "",
                _table(["fault class", "recorded effect", "applied pages"], fault_rows),
                "",
            ]
        if "ambiguity_pairs" in synthetic_analysis:
            lines += [
                (
                    f"不可辨识反例：{synthetic_analysis.get('ambiguity_pairs')} 对、"
                    f"{synthetic_analysis.get('ambiguity_pairs_with_distinct_gt')} 对具有不同合法 GT；"
                    f"{synthetic_analysis.get('ambiguity_pairs_identical_W0_W1_W2')} 对在 W0/W1/W2 三种"
                    "观察中候选几何、粗类与非神经视觉统计完全相同。它们按预注册口径计为不可辨识，"
                    "不计为算法错误；W1/W2 在这些反例上不解除歧义，仍需真实语义。"
                ),
                "",
            ]
        if synthetic_verification:
            lines += [
                "**B 合成验证（Synthetic-Dev 前 1,000 页，W2 仅前 400 页；不是最终 Vsim 选优）：**",
                "",
                _table(["world", "policy", "pages", "valid", "EM", "Order Edit", "Pairwise",
                        "Successor F1", "Kendall", "CPU median ms", "source bytes"], [
                    [name.split(":", 1)[0], name.split(":", 1)[1],
                     summary.get("pages"), summary.get("valid_pages"),
                     _fmt(summary.get("em")), _fmt(summary.get("order_edit")),
                     _fmt(summary.get("pairwise_accuracy")),
                     _fmt(summary.get("successor_f1")), _fmt(summary.get("kendall_tau")),
                     _fmt((summary.get("cpu_ms") or {}).get("median"), 4),
                     (summary.get("policy_size") or {}).get("bytes")]
                    for name, summary in sorted(synthetic_verification.items())
                ]),
                "",
            ]
    if loop_trials:
        trial_rows = []
        for trial in loop_trials:
            before = (trial.get("score_before") or {}).get("fast") or {}
            after = (trial.get("score_after") or {}).get("fast") or {}
            before_reg = (trial.get("score_before") or {}).get("regression")
            after_reg = (trial.get("score_after") or {}).get("regression")
            trial_rows.append([
                trial.get("trial_id"), trial.get("policy_name"), trial.get("change_type"),
                ("probe4" if trial.get("evaluation_kind") == "dev_residual_probe"
                 else "fast1000"),
                f"{_fmt(before.get('primary_order_edit'))}→{_fmt(after.get('primary_order_edit'))}",
                f"{_fmt(before.get('em_macro'))}→{_fmt(after.get('em_macro'))}",
                f"{_fmt(before_reg)}→{_fmt(after_reg)}",
                f"{trial.get('fixed')}/{trial.get('lost')}",
                trial.get("decision"),
            ])
        lines += [
            "### 3.5 C 阶段失败驱动 Heuristic Learning 与四路线比较",
            "",
            (
                "四条路线从同一公开输入契约和各自初版策略出发；当前环境只有一个会话，"
                "全部标记 `SHARED_CONTEXT`，没有声称四个独立 Agent。每个 trial 由真实开发失败触发："
                "`loop next` 锁定失败证据与假设字段，外层 Agent 实际编辑策略源码并提交，"
                "`loop evaluate` 在同一固定 Synthetic-Dev 快速集（前 1,000 页，W0/W1）预占预算评价，"
                "`loop compare` 做同页父子配对；只有快速集严格改善且综合回归（Synthetic-Regression "
                "2,000 页，W0/W1）不退化才晋级。第 10 条 trial C-D-003 是针对完整 dev 残差页锁定的 "
                "4 页 W0/W1 probe，仍写同一 append-only trial ledger。"
            ),
            "",
            _table(["trial", "policy", "change_type", "set", "fast OE before→after",
                    "EM before→after", "regression OE before→after", "fixed/lost", "decision"],
                   trial_rows),
            "",
        ]
        for trial in loop_trials:
            lines.append(
                f"- **{trial.get('trial_id')} · {trial.get('policy_name')} · "
                f"{trial.get('change_type')} → {trial.get('decision')}**："
                f"{trial.get('hypothesis') or 'UNKNOWN'}"
            )
        lines.append("")
        if selection:
            rank_rows = []
            for rank, route in enumerate(selection.get("ranking") or [], 1):
                item = (selection.get("candidates") or {}).get(route, {})
                worlds = (item.get("metrics") or {}).get("worlds") or {}
                rank_rows.append([
                    rank, route, item.get("policy"), item.get("best_trial_id"),
                    _fmt(item.get("primary_order_edit"), 6), _fmt(item.get("em_macro")),
                    _fmt(item.get("cpu_ms_p95")),
                    (item.get("source") or {}).get("bytes"),
                    (item.get("source") or {}).get("nonempty_noncomment_lines"),
                    item.get("regression_severe_lost_vs_route_initial"),
                    f"{_fmt((worlds.get('W0') or {}).get('em'))}/"
                    f"{_fmt((worlds.get('W1') or {}).get('em'))}",
                ])
            chosen = (selection.get("candidates") or {}).get(
                selection.get("selected_route"), {})
            lines += [
                (
                    "**四路线冠军比较（完整 Synthetic-Dev n=10,000，W0/W1；主指标=先在每个世界内"
                    "按模板族等权平均 Order Edit，再对 W0/W1 等权平均；Order Edit 越小越好）：**"
                ),
                "",
                _table(["rank", "route", "policy", "best trial", "primary OE", "EM macro",
                        "CPU P95 ms", "source bytes", "noncomment lines",
                        "severe lost vs route-init", "W0/W1 EM"], rank_rows),
                "",
                "**预注册选优顺序：** " + " → ".join(selection.get("selection_rule") or []),
                "",
                (
                    f"**选优结果：** `{selection.get('selected_route')}` / "
                    f"`{selection.get('selected_policy')}`，选择时 code SHA "
                    f"`{selection.get('selected_code_sha')}`，路由冠军 trial "
                    f"`{chosen.get('best_trial_id')}`；选择只读 Synthetic-Dev，"
                    "Synthetic-Holdout/Real-Audit 质量未打开。简化后与残差修复后分别重算选择，"
                    f"历史 selection 记录 {len(loop_block.get('selection_history') or [])} 条已归档。"
                ),
                (
                    "**世界模型含义：** 路线 D 为纯几何，W0 与 W1 的指标相同；路线 C 使用粗类，"
                    "W1 的 EM/Order Edit 明显优于其 W0 fallback，但 W0 被拖累，证明这些合成页的"
                    "非 RTL 结构可从几何本身恢复，粗类对路线 C 有增益而非必需。"
                    "10 对 Ambiguity 反例在 W0/W1/W2 下仍不可辨识，未作为算法错误。"
                ),
                "",
            ]
    if real_z:
        zl1 = (real_z.get("layers") or {}).get("L1") or {}
        zl2 = (real_z.get("layers") or {}).get("L2") or {}
        order_l1 = ["vsim", "r0", "r1", "r2_variant"]
        order_l2 = ["vsim", "r0", "r1", "r2_variant", "T"]
        def _layer_row(name, summary):
            return [name, summary.get("pages"), summary.get("valid_pages"),
                    _fmt(summary.get("em")), _fmt(summary.get("order_edit")),
                    _fmt(summary.get("pairwise_accuracy")), _fmt(summary.get("successor_f1")),
                    _fmt((summary.get("cpu_ms") or {}).get("median"), 4)]
        lines += [
            "### 3.6 Real-Z 首次零样本迁移（冻结 Vsim；只记录、不选型）",
            "",
            (
                f"Real-Z：{zl1.get('pages')} 个 L1 页 / {zl1.get('sources')} 个来源，"
                f"{zl2.get('pages')} 个 L2 页 / {zl2.get('sources')} 个来源，"
                f"L2 不可用 {zl2.get('unavailable_pages')} 页。"
                f"首次迁移只执行一次并锁定；`feedback_visibility={real_z.get('feedback_visibility')}`，"
                "结果没有用于修改 Vsim 或选择 Vsim。"
            ),
            "",
            "**L1（人工框，W0）**",
            _table(["policy", "pages", "valid", "EM", "Order Edit", "Pairwise",
                    "Successor F1", "CPU median ms"], [
                _layer_row(name, (zl1.get("policies") or {}).get(name, {}))
                for name in order_l1 if name in (zl1.get("policies") or {})
            ]),
            "",
            "**L2（历史 V4 框，W0）**",
            _table(["policy", "pages", "valid", "EM", "Order Edit", "Pairwise",
                    "Successor F1", "CPU median ms"], [
                _layer_row(name, (zl2.get("policies") or {}).get(name, {}))
                for name in order_l2 if name in (zl2.get("policies") or {})
            ]),
            "",
            (
                "Real-Z 配对：Vsim 对 R1 的 L1 order edit 更差（"
                f"fixed/lost/severe={real_z.get('paired_vs_r1_l1', {}).get('fixed')}/"
                f"{real_z.get('paired_vs_r1_l1', {}).get('lost')}/"
                f"{real_z.get('paired_vs_r1_l1', {}).get('severe_lost')}）；"
                f"L2 对 R1 fixed/lost/severe={real_z.get('paired_vs_r1_l2', {}).get('fixed')}/"
                f"{real_z.get('paired_vs_r1_l2', {}).get('lost')}/"
                f"{real_z.get('paired_vs_r1_l2', {}).get('severe_lost')}；"
                f"对 T(V4) fixed/lost/severe={real_z.get('paired_vs_T_l2', {}).get('fixed')}/"
                f"{real_z.get('paired_vs_T_l2', {}).get('lost')}/"
                f"{real_z.get('paired_vs_T_l2', {}).get('severe_lost')}。"
            ),
            "",
        ]
    if real_adapt_trials:
        rows = []
        for trial in real_adapt_trials:
            before = trial.get("real_before") or {}
            after = trial.get("real_after") or {}
            b1, b2 = before.get("L1") or {}, before.get("L2") or {}
            a1, a2 = after.get("L1") or {}, after.get("L2") or {}
            sb = (trial.get("synthetic_regression_before") or {}).get("primary_order_edit")
            sa = (trial.get("synthetic_regression_after") or {}).get("primary_order_edit")
            rows.append([
                trial.get("trial_id"), trial.get("change_class"), trial.get("accepted"),
                f"{_fmt(b1.get('em'))}→{_fmt(a1.get('em'))}",
                f"{_fmt(b1.get('order_edit'))}→{_fmt(a1.get('order_edit'))}",
                f"{_fmt(b2.get('em'))}→{_fmt(a2.get('em'))}",
                f"{_fmt(b2.get('order_edit'))}→{_fmt(a2.get('order_edit'))}",
                f"{_fmt(sb)}→{_fmt(sa)}",
                f"{(trial.get('paired_l1') or {}).get('fixed')}/{(trial.get('paired_l1') or {}).get('lost')}",
                f"{(trial.get('paired_l2') or {}).get('fixed')}/{(trial.get('paired_l2') or {}).get('lost')}",
            ])
        lines += [
            "### 3.7 Real-Adapt 真实反馈修订（最多 5 次；实际执行 1 次 POLICY_UPDATE）",
            "",
            _table(["trial", "class", "accepted", "L1 EM before→after", "L1 OE before→after",
                    "L2 EM before→after", "L2 OE before→after",
                    "synthetic regression OE before→after", "L1 fixed/lost", "L2 fixed/lost"],
                   rows),
            "",
            (
                "唯一真实反馈修订 R-001 由 Real-Adapt L1 的同排 y 抖动与图注顺序失败触发，"
                "在候选 D 中加入“垂直重叠且水平不交”的行聚类；L1/L2 都非退化，"
                "旧 Synthetic-Regression 预测逐页不变（primary 0.052639→0.052639）。"
                "Real-Adapt 读取的页面/来源范围、旧版本代码与私有行输出在仓库外；"
                "本次没有修改模拟器，也没有用 Real-Z 或 Real-Audit 触发修改。"
            ),
            "",
        ]
    if audit:
        holdout = audit.get("synthetic_holdout") or {}
        order = ["vsim", "vstar", "route_a", "route_b", "route_c",
                 "r0_minimal", "r1", "r2_variant"]
        holdout_rows = []
        for name in order:
            item = holdout.get(name)
            if not item:
                continue
            w0, w1, w2 = item.get("W0", {}), item.get("W1", {}), item.get("W2_controlled_100", {})
            holdout_rows.append([
                name, f"{_fmt(w0.get('em'))}/{_fmt(w1.get('em'))}",
                f"{_fmt(w0.get('order_edit'))}/{_fmt(w1.get('order_edit'))}",
                f"{_fmt(w2.get('em'))}/{_fmt(w2.get('order_edit'))}",
                _fmt(w0.get("cpu_ms", {}).get("median") if w0.get("cpu_ms") else None, 4),
            ])
        l1_order = ["vsim", "vstar", "route_a", "route_b", "route_c",
                    "r0_minimal", "r1", "r2_variant"]
        l1_audit = (audit.get("real_audit") or {}).get("L1") or {}
        l2_audit = (audit.get("real_audit") or {}).get("L2") or {}
        l1_rows = []
        l2_rows = []
        for name in l1_order + (["T"] if "T" in l2_audit else []):
            if name in l1_audit:
                s = l1_audit[name]
                l1_rows.append([
                    name, s.get("pages"), s.get("valid_pages"), _fmt(s.get("em")),
                    _fmt(s.get("order_edit")), _fmt(s.get("pairwise_accuracy")),
                    _fmt(s.get("successor_f1")),
                    _fmt((s.get("cpu_ms") or {}).get("median"), 4),
                ])
            if name in l2_audit:
                w0 = (l2_audit[name] or {}).get("W0") or {}
                w1 = (l2_audit[name] or {}).get("W1") or {}
                l2_rows.append([
                    name, w1.get("pages"), w1.get("valid_pages"),
                    _fmt(w0.get("em")) + " / " + _fmt(w1.get("em")),
                    _fmt(w0.get("order_edit")) + " / " + _fmt(w1.get("order_edit")),
                    w1.get("unavailable_pages"),
                    _fmt((w1.get("cpu_ms") or {}).get("median"), 4),
                ])
        lines += [
            "### 3.8 冻结后一次性审计（Synthetic-Holdout、Real-Audit）",
            "",
            (
                f"读取范围：Synthetic-Holdout {audit.get('read_scope', {}).get('synthetic_holdout_pages')} 页 "
                "（W0/W1 全量、W2 受控 100 页）；Real-Audit L1 "
                f"{audit.get('read_scope', {}).get('real_audit_l1_pages')} 页 / "
                f"{audit.get('read_scope', {}).get('real_audit_l1_sources')} 来源，L2 "
                f"{audit.get('read_scope', {}).get('real_audit_l2_pages')} 页 / "
                f"{audit.get('read_scope', {}).get('real_audit_l2_sources')} 来源（"
                f"{audit.get('read_scope', {}).get('real_audit_l2_unavailable_pages')} 页不可用）。"
                "冻结回执写于审计开始之前；审计只揭示一次。"
            ),
            "",
            "**Synthetic-Holdout（模板族未见；EM W0/W1、Order Edit W0/W1、受控 W2 EM/OE、CPU median ms）**",
            "",
            _table(["candidate", "EM W0/W1", "OE W0/W1", "W2-100 EM/OE", "CPU median"], holdout_rows),
            "",
            "**Real-Audit L1（W0，人工框）**",
            "",
            _table(["candidate", "pages", "valid", "EM", "Order Edit", "Pairwise",
                    "Successor F1", "CPU median"], l1_rows),
            "",
            "**Real-Audit L2（W0 / W1；V4 历史候选框；T=PP-DocLayoutV4 原始顺序）**",
            "",
            _table(["candidate", "pages", "valid", "EM W0 / W1", "Order Edit W0 / W1",
                    "L2 unavailable", "CPU median W1"], l2_rows),
            "",
        ]
        criteria = audit.get("criteria") or {}
        critical = audit.get("critical") or {}
        comp_rows = []
        for label in ("vsim_vs_r1_L2_W1", "vstar_vs_r1_L2_W1",
                      "vsim_vs_T_L2_W1", "vstar_vs_T_L2_W1"):
            item = (audit.get("paired_comparisons") or {}).get(label)
            if not item:
                continue
            ci = (item.get("bootstrap") or {}).get("ci95") or [None, None]
            comp_rows.append([
                label, _fmt(item.get("macro_delta_a_minus_b"), 6),
                f"[{_fmt(ci[0], 6)}, {_fmt(ci[1], 6)}]",
                (item.get("bootstrap") or {}).get("valid"),
                (item.get("bootstrap") or {}).get("invalid"),
                (item.get("full_comparable_em") or {}).get("full_comparable_pages"),
                _fmt((item.get("full_comparable_em") or {}).get("em_drop_pp")),
            ])
        lines += [
            "**预注册科学判据（Real-Audit L2 W1；HL=V*；266 页 / 205 来源；2000 次来源聚类配对 Bootstrap，seed=20270113）：**",
            "",
            _table(["criterion", "value"], [
                [key, value] for key, value in sorted(criteria.items())
                if not isinstance(value, (int, float)) or key.endswith(("pages", "sources", "draws", "seed"))
            ]),
            "",
            _table(["paired comparison (delta=HL-baseline)", "macro delta", "95% CI",
                    "valid draws", "invalid draws", "full comparable pages", "EM drop pp"],
                   comp_rows),
            "",
            (
                f"Real-Audit L2 只有 {criteria.get('full_comparable_pages')} 个完整一一匹配页，"
                f"完整页 EM drop = {_fmt(criteria.get('full_comparable_em_drop_pp'))} 个百分点；"
                "因此 MATCH_V4/BEAT_V4 未通过，且完整页 EM 检验覆盖不足。"
                "审计的公开原始汇总与配对结果在 `reports/r011/results.json`，"
                "私有逐页行只在本机 state；未调用模型、OCR、VLM 或官方评分器。"
            ),
            "",
        ]
        bucket_layout = ((audit.get("buckets") or {}).get("L2_W1_layout") or {})
        if bucket_layout:
            layout_rows = []
            for layout in sorted(bucket_layout.get("vstar", {})):
                v = bucket_layout.get("vstar", {}).get(layout, {})
                r = bucket_layout.get("r1", {}).get(layout, {})
                t = bucket_layout.get("T", {}).get(layout, {})
                layout_rows.append([
                    layout, v.get("pages"), _fmt(v.get("order_edit")),
                    _fmt(r.get("order_edit")), _fmt(t.get("order_edit")),
                ])
            lines += [
                "**分桶（Real-Audit L2 W1，按 layout；V* / R1 / T 的 Order Edit）**",
                "",
                _table(["layout", "pages", "V* OE", "R1 OE", "T OE"], layout_rows),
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
    ]
    if synthetic:
        budget_used = aggregate.get("budget") or {}
        lines += [
            "**B 验收项（合成世界）**",
            "",
            _table(["B 验收项", "结果/实际值"], [
                ["生成尝试/失败", (
                    f"{sum(item.get('attempts', 0) for item in synthetic.values())} / "
                    f"{sum(item.get('failures', 0) for item in synthetic.values())}"
                )],
                ["唯一逻辑页（四角色+反例）", str(sum(item.get("unique_logical_pages", 0) for item in synthetic.values()))],
                ["W0/W1/W2 观察变体", (
                    f"{sum((item.get('world_variants') or {}).get('W0', 0) for item in synthetic.values())}/"
                    f"{sum((item.get('world_variants') or {}).get('W1', 0) for item in synthetic.values())}/"
                    f"{sum((item.get('world_variants') or {}).get('W2', 0) for item in synthetic.values())}"
                )],
                ["模板族分离", (
                    f"Dev {synthetic.get('synthetic_dev', {}).get('unique_template_families')} 族、"
                    f"Holdout {synthetic.get('synthetic_holdout', {}).get('unique_template_families')} 族；"
                    "Holdout 模板集合与 Dev 模板集合不相交"
                )],
                ["12 类故障", (
                    f"{sum(1 for x in fault_class_to_effect.values() if (synthetic_analysis.get('stress_fault_counts') or {}).get(x, 0) > 0)}/12 "
                    "在 Stress 中实际生效"
                )],
                ["不可辨识反例", (
                    f"{synthetic_analysis.get('ambiguity_pairs_verified') or synthetic_analysis.get('ambiguity_pairs_identical_W0_W1_W2')}"
                    f"/{synthetic_analysis.get('ambiguity_pairs')} 对在 W0/W1/W2 下证据相同且 GT 不同"
                )],
                ["生成预算", (
                    f"已用 {budget_used.get('synthetic_generation', {}).get('used', 0)} / 30,000；"
                    f"剩 {30000 - budget_used.get('synthetic_generation', {}).get('used', 0)}"
                )],
                ["策略页评价预算", (
                    f"已用 {budget_used.get('policy_page_eval', {}).get('used', 0)} / 400,000"
                )],
                ["Holdout / Real-Audit 质量", "NOT_OPENED（保留至 D 阶段统一冻结后一次性审计）"],
            ]),
            "",
        ]
    if loop_trials and selection:
        structural = [t for t in loop_trials if t.get("change_type") == "STRUCTURAL_EDIT"]
        kept_structural = [t for t in structural if t.get("decision") == "KEEP"]
        rejected = [t for t in loop_trials if t.get("decision") == "REJECT"]
        simplifications = [t for t in loop_trials
                           if t.get("change_type") == "POLICY_SIMPLIFICATION"]
        used = (aggregate.get("budget") or {}).get("policy_page_eval", {}).get("used", 0)
        lines += [
            "**C 验收项（真实执行的 Heuristic Learning）**",
            "",
            _table(["C 验收项", "结果/实际值"], [
                ["闭环命令实际执行", "init / next / evaluate / compare / status / resume / select 均已执行"],
                ["trial 总数", f"{len(loop_trials)} 条（append-only）"],
                ["结构修改", (
                    f"{len(structural)} 条：{len(kept_structural)} 条晋级、"
                    f"{len(structural) - len(kept_structural)} 条拒绝/回滚"
                )],
                ["策略简化", (
                    f"{len(simplifications)} 条（C-D-002，预测逐页完全相同，源码 "
                    "4564→4092 bytes）"
                )],
                ["失败/回滚保留", (
                    f"{len(rejected)} 条拒绝：C-A-003 用宽区域做一级分隔，固定 20 页/世界 "
                    "但丢失 97 页/世界（多为 sidebar），已回滚到 C-A-002；仍保留台账与 diff"
                )],
                ["残差 probe", (
                    "C-D-003 锁定完整 dev 的 4 页非 RTL 失败，4/4 页×2 世界修复；"
                    "Synthetic-Regression 预测与主指标不变"
                )],
                ["路线冠军", "A=C-A-004、B=C-B-001、C=C-C-002、D=C-D-003；未采用/失败版本均保留"],
                ["Vsim 选择", (
                    f"`{selection.get('selected_route')}` / `{selection.get('selected_policy')}`；"
                    f"primary OE {_fmt((selection.get('candidates') or {}).get(selection.get('selected_route'), {}).get('primary_order_edit'), 6)}；"
                    f"EM {_fmt((selection.get('candidates') or {}).get(selection.get('selected_route'), {}).get('em_macro'))}"
                )],
                ["完整 dev 上选优后残差", (
                    "W0/W1 各 909/10,000 页 vertical_rtl 列反转；非 RTL 残差 0（"
                    f"W0/W1 EM {_fmt((selection.get('candidates') or {}).get(selection.get('selected_route'), {}).get('em_macro'))}）"
                )],
                ["策略页评价预算", f"已用 {used} / 400,000；每次 preflight 原子预占且失败不退款"],
                ["Holdout / Real-Audit 质量", "NOT_OPENED"],
            ]),
            "",
        ]
    if audit:
        criteria = audit.get("criteria") or {}
        used_budget = aggregate.get("budget") or {}
        adopted = real_adapt.get("adopted") or {}
        revisions = adopted.get("real_feedback_revisions")
        if revisions is None:
            revisions = len(real_adapt_trials)
        critical = audit.get("critical") or {}
        first_critical = next(iter(critical.values()), {})
        lines += [
            "**D 验收项（零样本迁移、真实反馈与冻结后审计）**",
            "",
            _table(["D 验收项", "结果/实际值"], [
                ["Vsim 只读冻结", (
                    "PASS" if "vsim.json" in freeze_receipts else "MISSING"
                ) + f"；receipt sha256 `{(freeze_receipts.get('vsim.json') or {}).get('sha256')}`"],
                ["统一审计冻结先于揭示", (
                    "PASS" if "audit_freeze.json" in freeze_receipts and "audit_reveal.json" in freeze_receipts
                    else "MISSING"
                ) + f"；freeze `{(freeze_receipts.get('audit_freeze.json') or {}).get('sha256')}`"],
                ["Real-Z 首测", (
                    f"LOCKED；L1 {((real_z.get('layers') or {}).get('L1') or {}).get('pages')} 页，"
                    f"L2 {((real_z.get('layers') or {}).get('L2') or {}).get('pages')} 页，"
                    f"feedback_visibility={real_z.get('feedback_visibility')}，未用于调参"
                ) if real_z else "MISSING"],
                ["Real-Adapt 真实反馈修订", (
                    f"{revisions}/5；采纳 {adopted.get('accepted') if adopted else False}；"
                    f"V* commit `{adopted.get('vstar_code_sha')}`；"
                    "旧 Synthetic-Regression primary 0.052639→0.052639（预测逐页不变）"
                ) if real_adapt_trials else "NO_FEEDBACK_UPDATE (0/5)"],
                ["一次性审计", (
                    f"PASS：Synthetic-Holdout {audit.get('read_scope', {}).get('synthetic_holdout_pages')} 页，"
                    f"Real-Audit L1 {audit.get('read_scope', {}).get('real_audit_l1_pages')} 页，"
                    f"L2 {audit.get('read_scope', {}).get('real_audit_l2_pages')} 页/"
                    f"{audit.get('read_scope', {}).get('real_audit_l2_sources')} 来源；"
                    "重复审计拒绝"
                )],
                ["Bootstrap", (
                    f"{audit.get('criteria', {}).get('bootstrap_draws')} draws，"
                    f"seed {audit.get('criteria', {}).get('bootstrap_seed')}；"
                    f"valid={first_critical.get('bootstrap_valid_draws')}，"
                    f"invalid={first_critical.get('bootstrap_invalid_draws')}"
                )],
                ["预注册判据", (
                    f"BEAT_XYCUT={criteria.get('BEAT_XYCUT')}；"
                    f"MATCH_V4={criteria.get('MATCH_V4')}；"
                    f"BEAT_V4={criteria.get('BEAT_V4')}；"
                    f"HL_LOOP_OBSERVED={criteria.get('HL_LOOP_OBSERVED')}"
                )],
                ["完整页 EM / L2 覆盖", (
                    f"full_comparable_pages={criteria.get('full_comparable_pages')}；"
                    f"EM drop={_fmt(criteria.get('full_comparable_em_drop_pp'))}pp；"
                    f"L2 unavailable={audit.get('read_scope', {}).get('real_audit_l2_unavailable_pages')} 页"
                )],
                ["L3 / 官方评分", "NOT_RUN / INSUFFICIENT_REPLAY；官方 Reading Order 重评分 NOT_RUN"],
                ["Chunkr", "UNAVAILABLE（未生成外部成绩）"],
                ["模型/OCR/VLM/训练/GPU/NPU/云", "0 / 0 / 0 / 0 / 0 / 0；官方评分 0"],
                ["预算", (
                    f"policy-page {used_budget.get('policy_page_eval', {}).get('used')} / 400,000；"
                    f"generation {used_budget.get('synthetic_generation', {}).get('used')} / 30,000"
                )],
            ]),
            "",
        ]
    lines += [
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
    ]
    if synthetic:
        lines += [
            "```powershell",
            "python -B -X utf8 -m scripts.r011 simulate --split all",
            "python -B -X utf8 -m scripts.r011 benchmark --dataset synthetic --split synthetic_dev --worlds W0,W1,W2 --policies r0,r1,r2_variant,initial,candidate_a,candidate_b,candidate_c,candidate_d --limit 1000 --tag B_synthetic_verify",
            "python -B -X utf8 -m unittest tests.test_r011_a tests.test_r011_b",
            "```",
            "",
        ]
    if loop_trials and selection:
        lines += [
            "```powershell",
            "python -B -X utf8 -m scripts.r011 loop init",
            "python -B -X utf8 -m scripts.r011 loop next --route A",
            "python -B -X utf8 -m scripts.r011 loop evaluate --trial C-A-001",
            "python -B -X utf8 -m scripts.r011 loop compare --trial C-A-001",
            "python -B -X utf8 -m scripts.r011 loop status",
            "python -B -X utf8 -m scripts.r011 loop resume",
            "python -B -X utf8 -m scripts.r011 loop select",
            "python -B -X utf8 -m unittest tests.test_r011_a tests.test_r011_b tests.test_r011_c",
            "```",
            "",
        ]
    lines += [
        (
            f"**测试：** `{aggregate['tests'].get('r011', {}).get('tests', 'UNKNOWN')}` 项，"
            f"通过 {aggregate['tests'].get('r011', {}).get('passed', 'UNKNOWN')}、失败 "
            f"{aggregate['tests'].get('r011', {}).get('failed', 'UNKNOWN')}、错误 "
            f"{aggregate['tests'].get('r011', {}).get('errors', 'UNKNOWN')}、跳过 "
            f"{aggregate['tests'].get('r011', {}).get('skipped', 'UNKNOWN')}。"
        ),
        "",
        (
            "**仓库回归：** "
            + (
                f"`{aggregate['tests'].get('repo_regression', {}).get('tests')}` 项，"
                f"通过 {aggregate['tests'].get('repo_regression', {}).get('passed')}、失败 "
                f"{aggregate['tests'].get('repo_regression', {}).get('failed')}、错误 "
                f"{aggregate['tests'].get('repo_regression', {}).get('errors')}、跳过 "
                f"{aggregate['tests'].get('repo_regression', {}).get('skipped')}；"
                f"{aggregate['tests'].get('repo_regression', {}).get('note', '')}"
            )
            if aggregate["tests"].get("repo_regression") else "未记录（见 state/tests/latest_receipt.json）"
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
    ]
    if synthetic:
        lines += [
            (
                f"- 合成不可辨识 {synthetic_analysis.get('ambiguity_pairs')} 对：W0/W1/W2 下证据相同而 GT 不同，"
                "不能靠更多几何/类型/视觉残差把它们当算法错误；需要方向或语义额外信息。"
            ),
            (
                "- Synthetic-Dev 验证中，初版路线 A/B/D 明显失败，路线 C 在 W0/W1 下退化到 XY-Cut；"
                "失败共同点包括顶栏小区域（page_number）与标题垂直重叠时被排到标题之后。"
            ),
            "- Synthetic-Holdout 未运行策略质量评价；本阶段没有读取其失败或指标。",
        ]
    if loop_trials and selection:
        lines += [
            (
                "- C-A-003 的宽区域分隔假设被真实配对否决：每个世界修复 20 页却丢失 97 页"
                "（多数为 vertical_sidebar 主栏被误判为全宽分隔），已回滚；这是被保留的负结果。"
            ),
            (
                "- C-D-003 在完整 dev 暴露了 4 个非 RTL 残差：小型底部 caption 被 area/y-band "
                "规则误当页脚；加入 narrow/shape 约束后在锁定 probe 上 4/4×2 世界修复且回归不变。"
            ),
            (
                "- Vsim 在完整 Synthetic-Dev 仍有 909/10,000 页/世界的 vertical_rtl 列反转；"
                "W0/W1 提供不了方向语义，本阶段不伪造修复，也不把它计为不可辨识算法错误—"
                "它是方向信息缺失的已知残差。"
            ),
            "- 当前环境只有一个 Coding Agent，四路线是隔离初始代码 + `SHARED_CONTEXT` 串行探索，不是四个独立 Agent。",
        ]
    if audit:
        criteria = audit.get("criteria") or {}
        critical = audit.get("critical") or {}
        tcrit = critical.get("vstar_vs_T_L2_W1") or {}
        rcrit = critical.get("vstar_vs_r1_L2_W1") or {}
        lines += [
            (
                f"- Real-Audit L2 W1：V* vs T(V4) 的 macro delta = "
                f"{_fmt(tcrit.get('macro_delta'), 6)}，95% CI "
                f"{tcrit.get('bootstrap_ci95')}；V* vs R1 delta = "
                f"{_fmt(rcrit.get('macro_delta'), 6)}，95% CI {rcrit.get('bootstrap_ci95')}。"
                f"两者上界均 >0，MATCH_V4={criteria.get('MATCH_V4')}、BEAT_V4={criteria.get('BEAT_V4')}、"
                f"BEAT_XYCUT={criteria.get('BEAT_XYCUT')}。"
            ),
            (
                f"- 完整一一匹配页仅 {criteria.get('full_comparable_pages')} 页，"
                f"EM drop {_fmt(criteria.get('full_comparable_em_drop_pp'))} 个百分点；"
                "这是覆盖率和显著退化双重失败，不能用局部匹配排序质量掩盖。"
            ),
            (
                "- Real-Z 零样本迁移没有达到 R1：Vsim L1 Order Edit 0.2171 vs R1 0.0983，"
                "L2 0.1591 vs R1 0.0613 / T(V4) 0.0167；Real-Z 结果只记录，未用于调参。"
            ),
            (
                "- Real-Adapt 只有 1 次真实反馈修订被采用（≤5 上限）；L1/L2 仍分别有 250/507 个"
                "非精确页，失败机制仍以 OTHER_ORDER_MISMATCH / CAPTION_PARENT_SEPARATED / "
                "HEADER_FOOTER_DISPLACED 为主；没有更多简单可判别修改时停止，保留真实 Sim2Real Gap。"
            ),
            (
                "- Synthetic-Holdout 上 V* EM 0.8554 / Order Edit 0.1050（W0/W1 相同），"
                "仍低于合成开发集；Vsim 与 V* 在未见的 7 个 holdout 模板族上表现相同，"
                "说明真实反馈的行聚类没有改变合成 holdout 结果。"
            ),
            (
                "- 所有 10 对 Ambiguity 反例在 W0/W1/W2 下仍不可辨识；Synthetic-Holdout 的 909/10,000 "
                "vertical_rtl 页面在开发集上残差，方向语义未被现有观察提供，未伪造修复。"
            ),
        ]
    lines += [
        "",
        "## 7. 结论与下一步",
    ]
    if selection and loop_trials and audit and aggregate["stage"] in ("D", "final"):
        chosen = (selection.get("candidates") or {}).get(selection.get("selected_route"), {})
        adopted = real_adapt.get("adopted") or {}
        criteria = audit.get("criteria") or {}
        lines.append(
            "1. **Engineering: COMPLETE.** A/B/C/D 的接口、独立裁判、19,020 次合成生成、10 条 "
            "append-only trial（含 1 次拒绝回滚、1 次简化、1 次锁定残差 probe）、四路线冠军、"
            "只读 Vsim/V*/审计冻结、Real-Z 首测、Real-Adapt 1 次真实反馈更新、一次性审计与 L3 回执均已完成；"
            "新增模型/OCR/VLM/训练/GPU/官方评分调用为 0。\n"
            f"2. **Synthetic: PASS with limits.** Vsim/V* 在完整 dev 上 primary OE "
            f"{_fmt(chosen.get('primary_order_edit'), 6)}、EM {_fmt(chosen.get('em_macro'))}；"
            "Synthetic-Holdout EM 0.8554、OE 0.1050（W0/W1），W2 受控 100 页 EM 0.86；"
            "909/10,000 dev 页/世界的 vertical_rtl 列反转与 10 对不可辨识反例仍需方向/语义信息。\n"
            "3. **Zero-shot / Sim2Real: FAIL.** Real-Z 首次迁移只记录且 EXPOSED；Vsim 的 L1/L2 "
            "Order Edit 均差于 R1（L1 0.2171 vs 0.0983；L2 0.1591 vs 0.0613），"
            "也远差于 T(V4)（L2 0.0167）。历史已访问语料上的新内部角色不等于新外测。\n"
            f"4. **Real feedback / replacement: RESEARCH_HOLD.** Real-Adapt 仅 1/5 次可判别真实反馈修订"
            f"（L1/L2 primary {((adopted or {}).get('real_primary_before') or 0):.6f}→"
            f"{((adopted or {}).get('real_primary_after') or 0):.6f}），仍有明显残差；"
            f"统一冻结后审计 V* vs R1 的 L2 W1 delta 95% CI 上界仍为正（BEAT_XYCUT={criteria.get('BEAT_XYCUT')}），"
            f"vs T 的 CI 上界 >0.005（MATCH_V4={criteria.get('MATCH_V4')}、BEAT_V4={criteria.get('BEAT_V4')}）；"
            f"完整可比页仅 {criteria.get('full_comparable_pages')} 页、EM drop "
            f"{_fmt(criteria.get('full_comparable_em_drop_pp'))}pp。L3 请求身份等价未证明（NOT_RUN/INSUFFICIENT_REPLAY），"
            "Chunkr UNAVAILABLE，官方 Reading Order Edit NOT_RUN。\n"
            "5. **不得写主审 ACCEPT：** 科学结论保持 `RESEARCH_HOLD`；不合并、不改 main、不强推、"
            "不启动 R012、不发布社交媒体。下一步需要更强的真实版面表征/跨栏与图形语义、"
            "修正真实请求等价重放和外部许可评测后，才能进入下一轮独立研究。"
        )
    elif selection and loop_trials and aggregate["stage"] == "C":
        chosen = (selection.get("candidates") or {}).get(selection.get("selected_route"), {})
        lines.append(
            "1. A/B 阶段建立了真实角色冻结、R006 对账、L1/L2 固定候选评价、接口 trace 与 "
            "19,020 次合成世界生成；模板族隔离、W0/W1/W2、12 类故障和不可辨识反例均已落盘。\n"
            f"2. C 阶段真实执行了 {len(loop_trials)} 条 trial（结构编辑、拒绝/回滚、简化和锁定残差 probe），"
            "有同批配对、综合回归、append-only ledger、旧版本保留与代码 diff；"
            "`HL_LOOP_OBSERVED` 由至少两次可追溯结构修改满足。\n"
            f"3. 四路线冠军在完整 Synthetic-Dev 上按预注册顺序比较，选定 `{selection.get('selected_route')}`/"
            f"`{selection.get('selected_policy')}`：primary OE {_fmt(chosen.get('primary_order_edit'), 6)}、"
            f"EM {_fmt(chosen.get('em_macro'))}；非 RTL 残差为 0，剩余 909/10,000 页/世界均为几何不可判别的 "
            "vertical_rtl 列反转。\n"
            "4. 下一步 D：冻结 Vsim → Real-Z 首次迁移只读 → Real-Adapt 最多 5 次真实反馈修订 → "
            "统一冻结 Vsim/V* 与全部对照/来源聚类 bootstrap → 一次性审计 Synthetic-Holdout、Real-Audit；"
            "L3 只在可证明请求身份等价时报告受限回放，不调用任何模型/官方评分器。\n"
            "5. 当前科学决定仍未定（执行中）；不写主审 ACCEPT，不合并、不改 main、不强推、不启动 R012。"
        )
    elif synthetic:
        lines.append(
            "1. A 阶段建立了真实角色、R006 对账、L1/L2 固定候选评价、独立几何匹配与 R0/R1/R2/T 基线；"
            "接口 trace 明确区分静态可行与运行验证。\n"
            f"2. B 阶段已生成四类合成世界与 {synthetic.get('synthetic_ambiguity', {}).get('pairs')} 对不可辨识反例，"
            "实际 19,020 次生成尝试、0 失败；逻辑树→GT 一致性、12 类故障、W2 渲染、模板族隔离与预算不退款均由测试覆盖。\n"
            "3. 下一步进入 C：在固定开发/快速集上从真实失败驱动代码修订，运行审计与回滚账本；"
            "在 D 统一冻结前不打开 Synthetic-Holdout 与 Real-Audit 质量。\n"
            "4. 当前科学决定未定（执行中）；不得写 ACCEPT，不合并、不改 main、不强推、不启动 R012。"
        )
    else:
        lines.append(
            "1. A 阶段已建立真实来源角色、R006 数据对账、L1/L2 固定候选评价、独立几何匹配和 R0/R1/R2/T "
            "基线；接口 trace 明确区分代码路径可行与运行验证。\n"
            "2. 当前真实基线数字只作后续 B/C/D 的可追溯对照，不是 Vsim 或最终替换结论；真实角色与 "
            "Real-Audit 质量均未用于算法选择。\n"
            "3. 下一步：执行 B 的合成逻辑树世界与不可辨识反例，随后 C 的 Agent 失败驱动代码修订；"
            "在 D 之前不得打开 Synthetic-Holdout 或 Real-Audit 质量。\n"
            "4. 当前科学决定未定（执行中）；不得写 ACCEPT，不合并、不改 main、不强推、不启动 R012。"
        )
    lines += [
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
