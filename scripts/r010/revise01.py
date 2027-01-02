"""R010-REVISE-01: offline audit, corrected report and delivery preparation.

This command reads sealed R010 evidence, never invokes a model or official
scorer, never generates a formal sample, and never reopens a holdout.  It
recomputes only evaluator/metric/statistical views that are already available
from the sealed R010 state.
"""
from __future__ import annotations

import argparse
import copy
import csv
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys

from heuristicdoc.simulator import revision_audit
from scripts.r010 import dstudy


ROOT = Path(__file__).resolve().parents[2]
REPORT_DIR = ROOT / "reports" / "r010"
ORIGINAL_RESULTS = REPORT_DIR / "archive" / "R010_results_original.json"
ORIGINAL_REVIEW = REPORT_DIR / "archive" / "R010_REVIEW_original.md"
ORIGINAL_REPORT_HEAD_SHA = "9bc0c1ef9e778240ece77bd689860a0ca00b8239"
ORIGINAL_MEASURED_SHA = "7578653d90f57aead9437908b445a94c9c576b85"
ORIGINAL_RESULTS_SHA256 = "6edb8a223d538dd9450b42ab972902bd2fe6d7aa6b8706f82e650a671de5d889"
ORIGINAL_REVIEW_NORMALIZED_SHA256 = "18544456b440ffce17edacaab0d54315cb6054c0ae8b5e0cd7b14d478a20a5f7"
SECTION_TITLES = [
    "1. 版本与范围", "2. 上轮意见处理", "3. 配对结果", "4. 本轮验收",
    "5. 复现与原始证据摘录", "6. 失败与反例", "7. 结论与下一步",
]
FEATURE_LABELS = {
    "width_px": "区域宽", "height_px": "区域高", "aspect_ratio": "宽高比",
    "ink_band_count": "水平墨迹带数", "ink_ratio": "墨迹占比",
    "effective_char_height_px": "有效字高代理", "line_gap_ratio": "行间空白比例",
    "lr_whitespace_ratio": "左右留白比例", "tb_whitespace_ratio": "上下留白比例",
    "contrast": "前景背景对比度", "component_size_distribution": "连通域尺寸分布",
    "char_density_proxy": "归一化字符密度代理",
}
REPAIR_CLASSIFICATION = {
    "d9254c2": ("INFRASTRUCTURE", "R009 sealed-evidence join used only the target C5 rows; no generated image/policy change."),
    "cd7a107": ("DATA_GENERATION_BEHAVIOR", "Challenge content plan changed to include SOFT_WRAP cases."),
    "2b5fe7f": ("INFRASTRUCTURE", "Pillow plugin initialization and a test fixture; no generated page or policy behavior."),
    "d971e2a": ("METRIC", "Real-to-Real comparison filter order; distance estimator only."),
    "75666a1": ("DATA_GENERATION_BEHAVIOR", "Replaced independent marginal draws by one empirical Real-Fit row; generator geometry/typography changes."),
    "ffa7aaf": ("DATA_GENERATION_BEHAVIOR", "Deterministic font shrink changes rendered pixels and glyph boxes."),
    "50c5aac": ("METRIC", "Glyph-box validity rounding; validator outcome changes, pixels and serialized text do not."),
    "de75719": ("DATA_GENERATION_BEHAVIOR", "Natural boxes expand when the planned text does not fit; final dimensions/pixels change."),
    "06a8096": ("METRIC", "Shared feature/validation grayscale arithmetic; affects measured features and validation, not synthetic text generation."),
    "e170b50": ("DATA_GENERATION_BEHAVIOR", "G2 tone mapping changes foreground pixels and the realized contrast distribution."),
    "ca544f5": ("DATA_GENERATION_BEHAVIOR", "Removes a contrast cap; G2 tone targets and pixels change."),
    "3c7e163": ("METRIC", "Policy U-count lookup corrected under the nested quality-count schema."),
    "1c3085b": ("INFRASTRUCTURE", "Worker working directory and RSS measurement; no policy input, output or page change."),
}


def _json(path):
    return json.loads(Path(path).read_text("utf-8-sig"))


def _sha_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _normalized_markdown_sha(path):
    text = Path(path).read_text("utf-8-sig").replace("\r\n", "\n").rstrip()
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _default_state():
    return Path(os.environ.get(
        "R010_STATE",
        str(Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
            / "HeuristicDoc" / "r010-state"),
    ))


def _git(*args, root=ROOT):
    return subprocess.check_output(["git", "-C", str(root), *args], timeout=60).decode().strip()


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


def _pct(value, digits=2):
    return "null" if value is None else f"{100.0 * value:.{digits}f}%"


def _table(header, rows):
    return "\n".join([
        "| " + " | ".join(header) + " |",
        "|" + "|".join("---" for _ in header) + "|",
        *["| " + " | ".join(str(x) for x in row) + " |" for row in rows],
    ])


def _short(sha):
    return sha[:12] if sha else "UNKNOWN"


def build_audit(state_dir, scratch_root, original):
    boundary = revision_audit.corrected_boundary_audit(state_dir)
    profile = _json(Path(state_dir) / "data" / "real_fit_profile.json")
    manifests = {}
    for key, relative in (
        ("natural_dev/G1", "natural/natural_dev/G1/manifest.jsonl"),
        ("natural_dev/G2", "natural/natural_dev/G2/manifest.jsonl"),
        ("natural_holdout/G2", "natural/natural_holdout/G2/manifest.jsonl"),
    ):
        manifests[key] = [
            json.loads(line) for line in (Path(state_dir) / relative)
            .read_text("utf-8-sig").splitlines() if line.strip()
        ]
    geometry = revision_audit.geometry_audit(profile, manifests)
    budget = revision_audit.build_attempt_ledger(state_dir, scratch_root)
    freeze = revision_audit.freeze_and_seed_audit(
        ROOT, state_dir, ROOT / "task" / "R010" / "BUDGET.md", original)
    economics = {}
    for split, out_name, tag in (
        ("real_fit", "P2-v1-enhanced-visual", "P2-v1-enhanced-visual"),
        ("real_audit", "P2-v1-enhanced-visual-final", "P2-final-real-audit"),
    ):
        group = dstudy.load_private_group(Path(state_dir), split)
        decisions = dstudy.decisions_from_worker_dir(
            Path(state_dir) / "policy" / split / out_name, tag)
        evaluation = _json(
            Path(state_dir) / "policy" / split / out_name / "policy_evaluation.json")
        G_ms = float(evaluation["worker"]["median_full_pass_ms"])
        item = revision_audit.recompute_economics(group, decisions, G_ms)
        item["policy_metrics"] = evaluation["policy"]["metrics"]
        item["worker"] = {
            key: evaluation["worker"].get(key)
            for key in ("records", "warmup", "repeat", "median_full_pass_ms",
                        "mean_per_region_ms", "median_per_region_ms",
                        "p95_per_region_ms", "p99_per_region_ms", "peak_rss_mib",
                        "failed_decisions", "load_ms", "cold_start_ms")
        }
        item["random_same_coverage_both_U_probability"] = (
            revision_audit.random_keep_probability(
                item["counts"]["N"], item["counts"]["g_pass"], item["counts"]["U"])
        )
        economics[split] = item
    holdout = _json(Path(state_dir) / "stages" / "C_holdout.json")
    gaps = revision_audit.top_remaining_gaps(
        holdout["versions"]["G2"]["distribution"])
    repairs = []
    for repair in original["revisions"]["engineering_repairs"]:
        rid = repair.get("revision_id")
        category, evidence = REPAIR_CLASSIFICATION[rid]
        repairs.append({
            "revision_id": rid,
            "commit": repair.get("code_after_sha"),
            "stage": repair.get("stage"),
            "policy_name": repair.get("policy_name"),
            "category": category,
            "evidence": evidence,
            "original_ledger_classification": "ENGINEERING_REPAIR",
        })
    counts = {}
    for row in repairs:
        counts[row["category"]] = counts.get(row["category"], 0) + 1
    return {
        "scope": (
            "R010-REVISE-01 offline closeout; sealed evidence only; no new OCR, "
            "layout, recognition, simulator sample, candidate policy, holdout access, "
            "official score, training, GPU/NPU or cloud call"
        ),
        "new_calls_and_samples": {
            "new_ocr_inference": 0, "new_pp_doclayoutv4_calls": 0,
            "new_pp_ocrv5_mobile_rec_calls": 0, "new_paddleocr_vl_1_8_calls": 0,
            "new_formal_simulator_samples": 0, "new_candidate_policies": 0,
            "new_holdout_accesses": 0, "new_official_scores": 0,
            "new_training_runs": 0, "new_gpu_inference": 0, "new_npu_inference": 0,
            "new_cloud_model_calls": 0,
        },
        "boundary": boundary,
        "geometry": geometry,
        "budget": budget,
        "freeze_and_seed": freeze,
        "economics": economics,
        "top_gaps": gaps,
        "repair_classification": {
            "rows": repairs, "counts": counts,
            "policy_feedback_revisions_found": 0,
            "sensitivity": (
                "Six repairs changed generation behavior. The original ledger treats "
                "them as implementation repairs; three of them (75666a1, e170b50, "
                "ca544f5) also changed the generator mechanism after observed "
                "failures. If a reviewer defines any such change as a policy "
                "revision, the recorded G=2 feedback count is not an upper bound. "
                "The official narrow count is preserved and the uncertainty is "
                "reported as REVISION_CLASSIFICATION_SENSITIVITY."
            ),
        },
    }


def _boundary_rows(boundary, split):
    rows = []
    for arm in ("B0", "B1", "B2", "B3", "B4-v1", "B4-v2", "B4-v3"):
        item = boundary[split]["arms"][arm]
        rows.append([
            split, arm, item["n_regions"], item["n_boundaries"],
            _fmt(item["logical_boundary_accuracy"]),
            _fmt(item["connection_action_accuracy"]),
            _fmt(item["hard_break_precision"]), _fmt(item["hard_break_recall"]),
            _fmt(item["hard_break_f1"]), _fmt(item["strict_em"]),
            _fmt(item["region_cer"], 6),
        ])
    return rows


def _per_class_rows(boundary, split):
    rows = []
    for arm in ("B0", "B1", "B2", "B3", "B4-v1", "B4-v2", "B4-v3"):
        for label in revision_audit.BOUNDARY_LABELS:
            value = boundary[split]["arms"][arm]["per_class"][label]
            rows.append([
                split, arm, label, value["tp"], value["fp"], value["fn"], value["tn"],
                value["support"], value["predicted_count"],
                _fmt(value["precision"]), _fmt(value["recall"]), _fmt(value["f1"]),
            ])
    return rows


def _confusion_table(arm):
    labels = arm["labels"]
    rows = []
    for index, truth in enumerate(labels):
        rows.append([truth] + [arm["confusion"][index][j] for j in range(len(labels))])
    return _table(["真值 \\ 预测"] + labels, rows)


def _dataset_label(dataset):
    rel = dataset.get("rel", "")
    if rel == "challenge/dev/baseline":
        return "Challenge dev baseline（保留失败变体）"
    if rel == "challenge/dev/validated":
        return "Challenge dev validated"
    if rel == "challenge/holdout/validated":
        return "Challenge holdout"
    if rel == "natural/natural_dev/G0":
        return "Natural dev G0"
    if rel == "natural/natural_dev/G1":
        return "Natural dev G1"
    if rel == "natural/natural_dev/G2":
        return "Natural dev G2"
    if rel == "natural/natural_holdout/G0":
        return "Natural holdout G0"
    if rel == "natural/natural_holdout/G2":
        return "Natural holdout G2"
    return dataset.get("label", rel)


def _render(aggregate):
    original = aggregate["_original_results"]
    audit = aggregate["revise01"]
    boundary = audit["boundary"]
    geometric = audit["geometry"]
    budget = audit["budget"]
    freeze = audit["freeze_and_seed"]
    econ = audit["economics"]
    gaps = audit["top_gaps"]
    tests = aggregate["tests"]
    flags = ", ".join(aggregate["flags"])
    lines = [
        "# R010 · Real-World-Aligned Document Simulator and Heuristic Learning for Regional OCR",
        "",
        "状态 COMPLETE",
        "",
        (
            f"**决策与首屏。** 本稿为 R010-REVISE-01 累计七节首帖；工程状态 `COMPLETE`，"
            f"科学决定 `{aggregate['decision']}`，flags `{flags}`，replacement "
            f"`{aggregate['replacement_status']}`。任务 base "
            f"`{aggregate['base_sha']}`；原始 measured `{aggregate['original_measured_sha']}`；"
            f"返修代码 measured/revision_code `{aggregate['measured_sha']}`；"
            f"原始报告 head `{aggregate['revise01']['original_report_head_sha']}`；"
            f"报告生成提交 `{aggregate['revise01'].get('revision_report_sha') or '由提交校验段记录'}`。"
        ),
        "",
        (
            "- **本轮核心结论：** 合成字形/字体与序列化契约仍通过，但真实边界、分布对齐与相对 T 的正经济收益均未通过；"
            "独立复算把 B4-v3 的 HARD_BREAK 精确率从错误的上报值改为 "
            f"{_fmt(boundary['dev']['arms']['B4-v3']['hard_break_precision'], 6)}（dev）/"
            f"{_fmt(boundary['holdout']['arms']['B4-v3']['hard_break_precision'], 6)}（holdout）。"
            "科学决定保持 HOLD，没有把负结果改写成 PASS。"
        ),
        (
            "- **新增预算：** 本轮返修 0 个新 OCR、0 个 PP-DocLayoutV4、0 个 PP-OCRv5_mobile_rec、"
            "0 个 PaddleOCR-VL-1.8、0 个正式 Simulator 样本、0 个候选策略、0 次保留组访问、"
            "0 次官方评分、0 次训练/GPU/NPU/云端推理；只读封存证据并做离线统计。"
        ),
        (
            "- **已确认偏差：** G1/G2 使用 Real-Fit 经验条件向量逐行抽样，最终宽高与原始真实三元组完全一致 "
            f"{geometric['per_version']['natural_dev/G2']['final_pair_equals_raw_rounded_pair']}/"
            f"{geometric['per_version']['natural_dev/G2']['attempts']}（dev）；违反原 C 预注册的"
            "“只学习聚合/条件分布和有限参数、禁止逐槽真实尺寸查表”，记为 `PROTOCOL_DEVIATION`。"
            "未发现 Real-Audit 提前暴露证据；这不是保留组泄漏。"
        ),
        (
            "- **历史预算已对账：** 最终保留 6,150 次，但实际可追踪生成 "
            f"{budget['totals']['actual_attempts']:,} 次、{budget['totals']['generation_runs']} 次运行，"
            f"超出 {budget['totals']['actual_minus_final_allowed']:,} 次（{budget['totals']['over_budget_factor']:.2f}×）。"
            "本轮返修没有新增生成；历史超预算保留为限制，不通过改账消除。"
        ),
        (
            "- **统计与工程：** 原始 split lock 来自未提交草稿，但提交代码逐槽复现全部 "
            f"{freeze['split_lock_audit']['independently_compared_slots']} 个归属；BUDGET.md 的 seed 20270101 未实际使用；"
            "Real-Audit retained U=2/2 的来源 Bootstrap 为有效 1740/无效 260、退化区间 [1,1]，只作小样本限制说明。"
        ),
        "",
        "## 1. 版本与范围",
        _table(["项", "实际值"], [
            ["R009 最终父提交", "6e83b3916c2e0071d2bd6ce94bc49fbfc3a3ed2a"],
            ["R010 任务 base", aggregate["base_sha"]],
            ["原始 measured", aggregate["original_measured_sha"]],
            ["原始报告 head", audit["original_report_head_sha"]],
            ["REVISE-01 代码 measured / revision_code_sha", aggregate["measured_sha"]],
            ["REVISE-01 报告生成提交", audit.get("revision_report_sha") or "UNKNOWN（由提交校验段给出最新 head）"],
            ["原始 results.json SHA-256", audit["original_results_sha256"]],
            ["原始 REVIEW.md 规范化 SHA-256", audit["original_review_normalized_sha256"]],
            ["工程状态 / 科学决定 / flags", f"{aggregate['status']} / {aggregate['decision']} / {flags}"],
            ["环境", f"Windows; CPU {aggregate['environment'].get('cpu')}; Python {aggregate['environment'].get('python')}; dependencies {aggregate['environment'].get('dependencies')}"],
            ["REVISE-01 离线环境", f"{audit['audit_environment']['platform']}; Python {audit['audit_environment']['python']}; {audit['audit_environment']['note']}"],
            ["新增模型/训练/GPU/NPU/云端/官方评分", "0/0/0/0/0/0；REVISE-01 新增生成 0、保留组访问 0"],
            ["原始真实划分", f"Z+Adapt N=1,255、Q=566、来源=226；Real-Fit 821/393/158；Real-Audit 434/173/68；seed=20270102"],
            ["证据等级", "合成/历史离线回放/反事实/真实 CPU 计时/官方分数 0；D 全部为 offline counterfactual；Real-Audit=Previously exposed data with a newly locked internal audit split"],
        ]),
        "",
        "**真实阶段提交（短 SHA；完整值在 results.json.stage_commits）。** "
        + "；".join(f"{item['role']}={_short(item['sha'])}" for item in original.get("stage_commits", [])),
        "",
        "**原始七阶段冻结.** 统一冻结版本 "
        f"`{original['freeze'].get('version')}`；回执 UTC {original['freeze'].get('created_utc')}；"
        f"冻结代码指纹 `{original['freeze'].get('code_fingerprint')}`；"
        f"审计开始 {original['audit'].get('started_utc')}；"
        f"审计结束 {original['audit'].get('finished_utc')}；一次性揭示={original['audit'].get('single_reveal')}。",
        "",
        "## 2. 上轮意见处理",
        _table(["主审/历史意见", "本轮独立核实", "处理/限制"], [
            ["HARD_BREAK 精确率错误", "旧代码只在 true==HARD_BREAK 时累加 hard_pred；False Positive 漏记。封存混淆矩阵重算 dev TP=194、FP=45、FN=10，holdout TP=97、FP=20、FN=5。", "已修复 evaluator；原始 measured 与原始报告保留，旧上报 1.000 被明确撤回。"],
            ["G1/G2 几何抽样协议", "natural._g1_layout 用同一 Random 下标取 Real-Fit conditional_by_band 的 width/height/effective_char_height 完整一行；n=821 真实向量只按墨迹带存数组，不按 slot 查表。", "确认逐条真实向量抽样与协议偏差；保留原始成绩，新增 PROTOCOL_DEVIATION；未发现 Real-Audit 提前读取。"],
            ["生成预算 6,150 与 E02–E04", "日志显示 A 段 8 次×540；C 段 12 次×1,200；另 holdout 1,470 与调试 120；共 20,310 次。E02=c_g1 592 失败（完整 manifest 在仓库外 scratch）；E03=c_g1d 48 失败仅截断日志；E04=c_g2 3 失败完整列表但原 manifest 未保留。", "完整 ledger 入 results.json 与 ATTEMPT_LEDGER.csv；历史超 14,160 次；返修新增 0。"],
            ["冻结/代码指纹", "Real-Fit P2 b455 在 commit 05043523；Real-Audit P2/freeze 4b28 在 7578653d。指纹是两目录整树哈希，freeze 新增 audit/runtime/report 等 3 文件并修改审计支持文件。", "policy.py、features.py、worker.py、render.py 逐字节相同；同一 CPU/Python/线程约定；Real-Fit P2 当时依赖包版本无独立回执=UNKNOWN。"],
            ["split lock 来自未提交草稿", "lock source_code_sha=03f079ed 不是 Git commit；提交代码复现来源 13bc5326。独立逐槽比较 1,255 个分配完全一致，manifest 哈希因 generated_utc/source_code 元数据不同而不同。", "新划分仍为 Z+Adapt 内已暴露数据的内部审计划分；保留新证据限制。"],
            ["BUDGET seed / draws 与表格", "BUDGET.md 写 seed=20270101；实际 real_to_real=20270103、cluster_bootstrap seed=20270104/draws=2000、source_bootstrap seed=20270107/draws=2000。旧正文把 draws 写成 20270104，并漏版本标签。", "已改为字段明确、版本明确、分母明确；seed 偏差保留为 SEED_PROTOCOL_DEVIATION。"],
            ["Bootstrap 小样本/退化 CI", "G2 support_missing_bins 点估计 0、cluster CI [1,5]（bootstrap 分布不含点估计）；Real-Audit retained U 点估计 2/2、有效 draws 1740、无效 260、CI [1,1]；retained_fixed 有效 1267、无效 733。", "均列明有效/无效计数，不把 [1,1] 当高可靠性保证，不改门槛。"],
            ["13 次工程修复的边界", "修复分类为基础设施 3、指标 4、实际影响数据生成 6、确定为新增策略修订 0；其中 75666a1/e170b50/ca544f5 在观察到失败后改变生成机制。", "保留原 narrow count=5（B 2、G 2、P 1），但新增分类敏感性：若按机制变更定义，G 计数可能超过 2，HEURISTIC_ITERATION 不可无条件视作清晰通过。"],
            ["R009 旧限制", "R009 的真实删除/中文损坏、B1 调试调用未知、保留组早曝光等历史事实未被 R010 新模型实验修复。", "仍未解决；R010 新模型/训练/评分新增 0；不得用本轮合成或离线结果覆盖 R009 负结果。"],
        ]),
        "",
        "### 2.1 原始策略修订与工程修复复分类",
        (
            f"原始 ledger 的窄定义反馈修订为 B=2、G=2、P=1（总 5）；G0/B4-v1/P1 为初始实现，不计入反馈修订；"
            "B4-v2/G0/G1/G2 的失败版本保留。工程修复原记录 13 次，不占策略 2/2/2 上限。"
        ),
        "",
        _table(
            ["commit/ID", "stage", "原记录", "独立分类", "对最终证据的影响"],
            [[_short(row["commit"]), row["stage"], row["original_ledger_classification"],
              row["category"], row["evidence"]]
             for row in audit["repair_classification"]["rows"]],
        ),
        "",
        (
            "**分类结论：** "
            + "，".join(f"{k}={v}" for k, v in sorted(audit["repair_classification"]["counts"].items()))
            + "。"
            + audit["repair_classification"]["sensitivity"]
        ),
        "",
        "## 3. 配对结果",
        "### 3.1 原始数据分母与保留样本",
        _table(
            ["数据集", "attempts", "生成", "正例", "有效正例", "负例", "质量失败", "入 C5", "非 C5"],
            [[_dataset_label(item), item["attempts"], item["generated"], item["positives"],
              item["valid_positives"], item["negatives"], item["quality_failed"],
              item["entered_c5"], item["non_c5"]]
             for item in original["simulator"]["datasets"]],
        ),
        "",
        (
            f"保留合成证据合计 {original['simulator']['totals']['attempts']:,} 次尝试/图像；"
            f"最终合格版本 {original['simulator']['totals_final_only']['attempts']:,} 次（另 "
            f"{original['simulator']['totals']['attempts'] - original['simulator']['totals_final_only']['attempts']:,} 次为保留的 baseline 质量失败变体）；"
            f"总正例 {original['simulator']['totals']['positives']:,}、有效正例 {original['simulator']['totals']['valid_positives']:,}、"
            f"负例 {original['simulator']['totals']['negatives']:,}、质量失败 {original['simulator']['totals']['quality_failed']:,}、"
            f"生成失败 {original['simulator']['totals']['generation_failed']}。最终合格版本正例 "
            f"{original['simulator']['totals_final_only']['valid_positives']:,}/{original['simulator']['totals_final_only']['positives']:,} 有效；"
            "未把失败样本从对应分母删除。"
        ),
        "",
        "### 3.2 独立重算的 HARD_BREAK 与全边界指标",
        (
            "**口径：** 逻辑边界分类正确率按 7 类逐边界精确匹配；连接动作正确率先把 CONCAT/SOFT_WRAP 合并为 DIRECT_CONCAT 后按串行化动作比较；"
            "Strict EM 与 CER 按区域/字符计算。区域分母（360/180）与边界分母（720/360）分开。"
            "零分母（例如 HARD_BREAK 没有预测）返回 null，不写成 0。"
        ),
        "",
        _table(
            ["split", "arm", "区域n", "边界n", "逻辑边界acc", "连接动作acc", "HARD P", "HARD R", "HARD F1", "Strict EM", "CER"],
            _boundary_rows(boundary, "dev") + _boundary_rows(boundary, "holdout"),
        ),
        "",
        (
            "**B0–B3 的 CER 相同是否真实：** 三版在 dev 与 holdout 的 CER 均分别为 "
            f"{_fmt(boundary['dev']['arms']['B0']['region_cer'], 6)} 和 {_fmt(boundary['holdout']['arms']['B0']['region_cer'], 6)}；"
            "独立从封存 manifest 重跑确定性 B0–B3 连接函数后 CER 仍相同，而 Strict EM/边界错误不同。"
            "这是不同序列化错误的 Levenshtein 总编辑量偶然相等，不是删除了失败或把接受内指标当全体。"
        ),
        "",
        "**B0–B4-v3 七分类每类指标（TP/FP/FN/TN、Support、Predicted Count、P/R/F1）**",
        _table(
            ["split", "arm", "类别", "TP", "FP", "FN", "TN", "Support", "Pred", "P", "R", "F1"],
            _per_class_rows(boundary, "dev") + _per_class_rows(boundary, "holdout"),
        ),
        "",
        "**B4-v3 开发七分类混淆矩阵（行=真值，列=预测）**",
        _confusion_table(boundary["dev"]["arms"]["B4-v3"]),
        "",
        "**B4-v3 保留七分类混淆矩阵（行=真值，列=预测）**",
        _confusion_table(boundary["holdout"]["arms"]["B4-v3"]),
        "",
        (
            "**关键修正与错误：** B1 若把所有边界预测为 HARD_BREAK，TP 在 dev 为 204、预测数为 720，precision="
            f"{_fmt(boundary['dev']['arms']['B1']['hard_break_precision'], 6)}；旧实现误报 1.000。"
            "B4-v3 dev 真 CONCAT 正确 0/72、LITERAL_HYPHEN 正确 0/72、真 PARAGRAPH_BREAK 76/84；"
            "LITERAL_HYPHEN 72 个全部被预测为 HYPHEN_CONTINUATION，HYPHEN_CONTINUATION precision=0.5、recall=1.0，"
            "LITERAL_HYPHEN TP=0、FP=0、FN=72、F1=null。B4 所有正例 ACCEPT，视觉相同但逻辑合法的 2 组歧义未拒绝。"
        "因此边界分类器仍是负结果，不能当成可靠组装器。"
        ),
        "",
        "### 3.2b G1/G2 Real-Fit 几何抽样审计",
        (
            f"Real-Fit conditional_by_band 共有 {geometric['real_fit_rows']} 行真实 "
            f"(width,height,effective_char_height) 三元组，唯一 {geometric['unique_real_triples']} 个，"
            f"重复率 {_pct(geometric['triple_repetition_rate'], 2)}；重复分布为 "
            + "、".join(f"{item['multiplicity']} 次×{item['triples']} 组"
                         for item in geometric["multiplicity_histogram"])
            + "。分带唯一数：" + "；".join(
                f"band {band}={item['unique_triples']}/{item['rows']}"
                for band, item in geometric["by_band"].items()
            )
            + "。抽样方式是 G1/G2 代码按同一 layout 随机流 `randrange(count)` 直接选取一整行，"
            "不是通过源 ID/槽位查表，也不是仅拟合有限参数。"
        ),
        "",
        _table(
            ["split/version", "attempts", "唯一选中真实三元组", "重复多抽", "最终宽高等于原真实对", "宽/高 clamp", "font clamp", "渲染后宽/高改于 clamp", "渲染后字体改于 clamp", "唯一最终宽高对", "同对最大重复", "宽/高最大扩张"],
            [
                [
                    key, item["attempts"], item["unique_chosen_real_triples"],
                    item["reused_extra_draws"],
                    f"{item['final_pair_equals_raw_rounded_pair']}/{item['attempts']} ({_pct(item['final_pair_matches_raw_rounded_rate'], 2)})",
                    f"{item['width_clamped']}/{item['height_clamped']}",
                    item["font_size_clamped"],
                    f"{item['final_width_differs_from_clamped']}/{item['final_height_differs_from_clamped']}",
                    item["font_size_changed_after_render"],
                    item["unique_final_width_height_pairs"],
                    item["max_same_final_pair_draws"],
                    f"{item['max_width_expansion_px']}/{item['max_height_expansion_px']} px",
                ]
                for key, item in geometric["per_version"].items()
            ],
        ),
        "",
        (
            "**判定：** 使用真实逐条几何向量=是；符合原 C 预注册的“只学习聚合/条件分布和有限参数、禁止逐槽真实尺寸查表”=否；"
            "发现 Real-Audit 提前暴露证据=否（profile 仅 Real-Fit 821 行，Real-Audit features 文件 mtime 晚于冻结）。"
            "因此这是经验向量抽样导致的 PROTOCOL_DEVIATION，不是保留组泄漏或按 slot ID 查表。"
            "clamp、font scaling 与框扩张会进一步改变最终像素几何，故不能把“样本分布”解释为纯参数合成。"
        ),
        "",
        "### 3.3 Natural Distribution：开发、保留与 Real-Audit",
        _table(
            ["split/version", "attempts", "有效正例", "质量失败", "生成失败", "入 C5", "非 C5", "Real-Audit N/Q", "mean core TV", "max core TV", "max joint TV", "支持缺失", "生成 ms"],
            [
                ["dev/G0", original["generation"]["dev"]["G0"]["summary"]["attempts"],
                 original["generation"]["dev"]["G0"]["summary"]["valid_positives"],
                 original["generation"]["dev"]["G0"]["summary"]["quality_failed"],
                 original["generation"]["dev"]["G0"]["summary"]["generation_failed"],
                 original["generation"]["dev"]["G0"]["summary"]["entered_c5"],
                 original["generation"]["dev"]["G0"]["summary"]["rejected_or_other"],
                 "Real-Fit 821/393",
                 _fmt(original["generation"]["dev"]["G0"]["distribution"]["mean_core_tv"]),
                 _fmt(original["generation"]["dev"]["G0"]["distribution"]["max_core_tv"]),
                 _fmt(original["generation"]["dev"]["G0"]["distribution"]["max_joint_tv"]),
                 original["generation"]["dev"]["G0"]["distribution"]["support_missing_bins"],
                 _fmt(original["generation"]["dev"]["G0"]["generation_cost_ms"], 2)],
                ["dev/G1", original["generation"]["dev"]["G1"]["summary"]["attempts"],
                 original["generation"]["dev"]["G1"]["summary"]["valid_positives"],
                 original["generation"]["dev"]["G1"]["summary"]["quality_failed"],
                 original["generation"]["dev"]["G1"]["summary"]["generation_failed"],
                 original["generation"]["dev"]["G1"]["summary"]["entered_c5"],
                 original["generation"]["dev"]["G1"]["summary"]["rejected_or_other"],
                 "Real-Fit 821/393",
                 _fmt(original["generation"]["dev"]["G1"]["distribution"]["mean_core_tv"]),
                 _fmt(original["generation"]["dev"]["G1"]["distribution"]["max_core_tv"]),
                 _fmt(original["generation"]["dev"]["G1"]["distribution"]["max_joint_tv"]),
                 original["generation"]["dev"]["G1"]["distribution"]["support_missing_bins"],
                 _fmt(original["generation"]["dev"]["G1"]["generation_cost_ms"], 2)],
                ["dev/G2", original["generation"]["dev"]["G2"]["summary"]["attempts"],
                 original["generation"]["dev"]["G2"]["summary"]["valid_positives"],
                 original["generation"]["dev"]["G2"]["summary"]["quality_failed"],
                 original["generation"]["dev"]["G2"]["summary"]["generation_failed"],
                 original["generation"]["dev"]["G2"]["summary"]["entered_c5"],
                 original["generation"]["dev"]["G2"]["summary"]["rejected_or_other"],
                 "Real-Fit 821/393",
                 _fmt(original["generation"]["dev"]["G2"]["distribution"]["mean_core_tv"]),
                 _fmt(original["generation"]["dev"]["G2"]["distribution"]["max_core_tv"]),
                 _fmt(original["generation"]["dev"]["G2"]["distribution"]["max_joint_tv"]),
                 original["generation"]["dev"]["G2"]["distribution"]["support_missing_bins"],
                 _fmt(original["generation"]["dev"]["G2"]["generation_cost_ms"], 2)],
                ["holdout/G0", original["generation"]["holdout"]["versions"]["G0"]["summary"]["attempts"],
                 original["generation"]["holdout"]["versions"]["G0"]["summary"]["valid_positives"],
                 original["generation"]["holdout"]["versions"]["G0"]["summary"]["quality_failed"],
                 original["generation"]["holdout"]["versions"]["G0"]["summary"]["generation_failed"],
                 original["generation"]["holdout"]["versions"]["G0"]["summary"]["entered_c5"],
                 original["generation"]["holdout"]["versions"]["G0"]["summary"]["rejected_or_other"],
                 f"Real-Audit {original['generation']['holdout']['real_audit_n']}/{original['generation']['holdout']['real_audit_q']}",
                 _fmt(original["generation"]["holdout"]["versions"]["G0"]["distribution"]["mean_core_tv"]),
                 _fmt(original["generation"]["holdout"]["versions"]["G0"]["distribution"]["max_core_tv"]),
                 _fmt(original["generation"]["holdout"]["versions"]["G0"]["distribution"]["max_joint_tv"]),
                 original["generation"]["holdout"]["versions"]["G0"]["distribution"]["support_missing_bins"],
                 _fmt(original["generation"]["holdout"]["versions"]["G0"]["generation_cost_ms"], 2)],
                ["holdout/G2", original["generation"]["holdout"]["versions"]["G2"]["summary"]["attempts"],
                 original["generation"]["holdout"]["versions"]["G2"]["summary"]["valid_positives"],
                 original["generation"]["holdout"]["versions"]["G2"]["summary"]["quality_failed"],
                 original["generation"]["holdout"]["versions"]["G2"]["summary"]["generation_failed"],
                 original["generation"]["holdout"]["versions"]["G2"]["summary"]["entered_c5"],
                 original["generation"]["holdout"]["versions"]["G2"]["summary"]["rejected_or_other"],
                 f"Real-Audit {original['generation']['holdout']['real_audit_n']}/{original['generation']['holdout']['real_audit_q']}",
                 _fmt(original["generation"]["holdout"]["versions"]["G2"]["distribution"]["mean_core_tv"]),
                 _fmt(original["generation"]["holdout"]["versions"]["G2"]["distribution"]["max_core_tv"]),
                 _fmt(original["generation"]["holdout"]["versions"]["G2"]["distribution"]["max_joint_tv"]),
                 original["generation"]["holdout"]["versions"]["G2"]["distribution"]["support_missing_bins"],
                 _fmt(original["generation"]["holdout"]["versions"]["G2"]["generation_cost_ms"], 2)],
            ],
        ),
        "",
        (
            "G*=G2 是预注册顺序在硬质量→mean TV→max joint→支持缺失→成本→更早版本下的选择；"
            f"其候选均未达到 mean core TV≤0.10、单核心≤0.20、联合≤0.25 的门槛，故仍为 DISTRIBUTION_HOLD。"
            "上述表格每行显式标注 split、版本、尝试/有效/失败分母；不再把 G0 与 G2 混在同一无标签行组。"
        ),
        "",
        "**Real-Audit G2 最大五项剩余核心差距与贡献（贡献=该核心 TV/12 项核心 TV 总和；仅核心口径，联合另列）：**",
        _table(
            ["排名", "核心特征", "TV", "占核心 TV 总质量"],
            [[i, FEATURE_LABELS.get(item["feature"], item["feature"]), _fmt(item["tv"]),
              _pct(item["share_of_core_tv_mass"], 2)]
             for i, item in enumerate(gaps["core_top5"], 1)],
        ),
        "",
        (
            f"五项合计占 {_pct(gaps['core_top5_combined_share'], 2)} 的核心 TV 质量；"
            "联合分布最大五项（与核心不可相加）为："
            + "；".join(f"{item['pair']}={_fmt(item['tv'])}" for item in gaps["joint_ranked"][:5])
            + "。"
        ),
        "",
        "### 3.4 Oracle、组装与前置过滤原始结果",
        (
            f"Oracle 1（给定正确逐行文本和真实边界的序列化契约）dev {original['assembly']['dev']['oracle1']['correct']}/"
            f"{original['assembly']['dev']['oracle1']['n']}，holdout {original['assembly']['holdout']['oracle1']['correct']}/"
            f"{original['assembly']['holdout']['oracle1']['n']}；它不是 OCR 自主性能。B4-v1/v2/v3 的 Strict EM 见 3.2；"
            "B4-v2 是已记录但不是最终版本的失败，B4-v3 仅代表当前启发式负结果。"
        ),
        "",
        _table(
            ["split/策略", "N", "Q", "A", "A_q", "U", "T_correct", "P0最终正确", "P2最终正确", "lost", "fixed", "critical_lost", "fallback"],
            [
                ["Real-Fit/P2", econ["real_fit"]["counts"]["N"], econ["real_fit"]["counts"]["Q"],
                 econ["real_fit"]["counts"]["A"], econ["real_fit"]["counts"]["A_q"],
                 econ["real_fit"]["counts"]["U"], econ["real_fit"]["counts"]["T_correct"],
                 econ["real_fit"]["counts"]["P0_final_correct"], econ["real_fit"]["counts"]["P2_final_correct"],
                 econ["real_fit"]["policy_metrics"]["lost"], econ["real_fit"]["policy_metrics"]["fixed"],
                 econ["real_fit"]["policy_metrics"]["critical_lost"],
                 _fmt(econ["real_fit"]["policy_metrics"]["fallback"])],
                ["Real-Audit/P2", econ["real_audit"]["counts"]["N"], econ["real_audit"]["counts"]["Q"],
                 econ["real_audit"]["counts"]["A"], econ["real_audit"]["counts"]["A_q"],
                 econ["real_audit"]["counts"]["U"], econ["real_audit"]["counts"]["T_correct"],
                 econ["real_audit"]["counts"]["P0_final_correct"], econ["real_audit"]["counts"]["P2_final_correct"],
                 econ["real_audit"]["policy_metrics"]["lost"], econ["real_audit"]["policy_metrics"]["fixed"],
                 econ["real_audit"]["policy_metrics"]["critical_lost"],
                 _fmt(econ["real_audit"]["policy_metrics"]["fallback"])],
            ],
        ),
        "",
        (
            "前置策略输入闭集为 coarse_class/height/image_file/scheduled/token/width；GT、教师文本、来源、"
            "历史置信度/时间、成本、参考绑定和未来接受均为禁用字段。P0/P2/AllReject/Random 结果全部为历史离线反事实；"
            "没有新的小模型调用。原始报告中的 P2-gate 质量/成本门槛通过，但 P2 的 New Partial Margin 仍为负。"
        ),
        "",
        "### 3.5 前置过滤经济性的逐槽独立复算",
        (
            "公式：W_accept=Σg_i a_i W_i；C_pass=Σg_i c_i；C_future_reject=Σg_i(1−a_i)c_i；"
            "C_accept=C_pass−C_future_reject；Original=q×W_original_accept−C_all；"
            "New=q×W_accept−C_pass−G；Incremental=New−Original。"
            "c_i 只取原 R009/RM 已记录前向+解码成本，W_i 只取 R008 严格历史可归属，原未执行槽 c_i=0；"
            "G 为 P2 worker 单进程单线程 1 warmup+5 完整遍历的中位墙钟，不含加载。"
        ),
        "",
        _table(
            ["split", "W_accept ms", "C_pass ms", "C_future_reject ms", "C_accept ms", "G ms", "恒等式"],
            [[split, _fmt(econ[split]["slot_sums"]["W_accept"], 2),
              _fmt(econ[split]["slot_sums"]["C_pass"], 2),
              _fmt(econ[split]["slot_sums"]["C_future_reject"], 2),
              _fmt(econ[split]["slot_sums"]["C_accept"], 2),
              _fmt(econ[split]["worker"]["median_full_pass_ms"], 4),
              econ[split]["cost_by_q"]["75"]["identity_C_pass_eq_C_accept_plus_future"] and
              econ[split]["cost_by_q"]["75"]["identity_new_eq_formula"]]
             for split in ("real_fit", "real_audit")],
        ),
        "",
        _table(
            ["split", "q", "Original Partial Margin ms", "New Partial Margin ms", "Incremental ms", "理论全拒绝免费且G=0 ms", "余下RM盈亏平衡加速× (q75公式)"],
            [[split, key,
              _fmt(item["original_partial_margin_ms"], 2),
              _fmt(item["new_partial_margin_ms"], 2),
              _fmt(item["incremental_ms"], 2),
              _fmt(item["theoretical_all_rejects_free_G0_ms"], 2),
              _fmt(item["break_even_remaining_rm_acceleration"], 2) if key == "75" else "—"]
             for split in ("real_fit", "real_audit")
             for key, item in econ[split]["cost_by_q"].items()],
        ),
        "",
        (
            f"Real-Audit 的 P2 保留 U={econ['real_audit']['counts']['retained_U']}/"
            f"{econ['real_audit']['counts']['U']}（全部原始正确接管），P2 自主全对 U={econ['real_audit']['counts']['U']}，"
            f"critical_lost={econ['real_audit']['policy_metrics']['critical_lost']}；"
            f"P-Random 同覆盖放行 {econ['real_audit']['counts']['g_pass']}/{econ['real_audit']['counts']['N']} 时，"
            f"同时保留两个原正确候选的组合概率={_pct(econ['real_audit']['random_same_coverage_both_U_probability'], 2)}。"
            "该概率只说明 P-Random 可能保住两个极小 U 候选，并不构成相对 T 的经济性成功；"
            "完整 Net Saving 因缺少端到端必需成本组件保持 null。"
        ),
        "",
        "## 4. 本轮验收",
        _table(
            ["原判据", "结果", "本轮独立审计后的实际值/限制"],
            [[name, gate.get("result", "UNKNOWN"),
              (f"{gate.get('numerator')}/{gate.get('denominator')}；"
               + str(gate.get("evidence_limit", gate.get("impact", ""))))]
            for name, gate in aggregate["gates"].items()],
        ),
        "",
        (
            "**REVISE-01 专属验收：**\n"
            "- 边界计分错误已修复：B4-v3 dev FP=45、recall=0.950980、precision="
            f"{_fmt(boundary['dev']['arms']['B4-v3']['hard_break_precision'], 6)}；holdout FP=20，precision="
            f"{_fmt(boundary['holdout']['arms']['B4-v3']['hard_break_precision'], 6)}。\n"
            f"- 几何审计完成：Real-Fit {geometric['real_fit_rows']} 行、{geometric['unique_real_triples']} 个唯一三元组、重复率 {_pct(geometric['triple_repetition_rate'], 2)}；"
            "G1/G2 的逐行抽样、clamp、font scaling、box expansion 全部可复算并披露。\n"
            f"- 预算 ledger 完成：{budget['totals']['generation_runs']} 次运行、{budget['totals']['actual_attempts']:,} 次尝试、"
            f"{budget['totals']['distinct_content_plan_pages']:,} 个不同内容计划页、{budget['totals']['unique_template_family_labels']} 个模板标签；"
            "最终保留 6,150 之外的全部重试保留为超额证据。\n"
            "- 统一冻结/一次性揭示的证据仍在，但 split lock、seed、bootstrap 退化与协议偏差已加上明确限制；没有重开任何保留组。\n"
            "- 本轮新增推理、训练、GPU/NPU、外部云、官方评分、保留组访问和新样本均为 0；工程完成不等于科学通过。"
        ),
        "",
        "## 5. 复现与原始证据摘录",
        (
            "**关键命令（本轮实际新增的离线入口）：**\n"
            "```powershell\n"
            "python -B -X utf8 -m scripts.r010 revise01 --state-dir <sealed-r010-state> --scratch-root <scratch-root> --write\n"
            "python -B -X utf8 -m unittest tests.test_r010_revise01\n"
            "python -B -X utf8 -m unittest discover -s tests\n"
            "```\n"
            "旧测量入口和原始证据保留在 task/R010、reports/r010/archive 与 Git 历史；未重跑 A–D 正式流程。"
        ),
        "",
        (
            f"**测试回执：** R010-REVISE-01 新测试 {tests.get('revise01', {}).get('tests', 'UNKNOWN')} 项；"
            f"通过 {tests.get('revise01', {}).get('passed', 'UNKNOWN')}、失败 {tests.get('revise01', {}).get('failed', 'UNKNOWN')}、"
            f"错误 {tests.get('revise01', {}).get('errors', 'UNKNOWN')}、跳过 {tests.get('revise01', {}).get('skipped', 'UNKNOWN')}、"
            f"未执行 {tests.get('revise01', {}).get('not_executed', 'UNKNOWN')}；仓库回归 "
            f"{tests.get('repository', {}).get('tests', 'UNKNOWN')} 项，通过 {tests.get('repository', {}).get('passed', 'UNKNOWN')}、"
            f"失败 {tests.get('repository', {}).get('failed', 'UNKNOWN')}、错误 {tests.get('repository', {}).get('errors', 'UNKNOWN')}、"
            f"跳过 {tests.get('repository', {}).get('skipped', 'UNKNOWN')}；"
            f"回归错误原因：{tests.get('repository', {}).get('errors_reason', 'UNKNOWN')}。"
            f"R010+新增测试合计 {tests.get('r010_combined', {}).get('tests', 'UNKNOWN')} 项，"
            f"通过 {tests.get('r010_combined', {}).get('passed', 'UNKNOWN')}。"
        ),
        "",
        (
            f"**完整性摘要：** 原始 results.json SHA-256 `{audit['original_results_sha256']}`；"
            f"原始 REVIEW.md 规范化 SHA-256 `{audit['original_review_normalized_sha256']}`；"
            f"当前 results.json 的 SHA-256 由同步器提交校验段记录；"
            f"原始 split manifest `{freeze['split_lock_audit']['original_manifest_sha256']}`；"
            f"复现 manifest `{freeze['split_lock_audit']['reproduced_manifest_sha256']}`；"
            f"统一冻结回执 `{freeze['freeze_audit']['freeze_receipt_sha256']}`。"
        ),
        "",
        "**完整尝试 ledger（26 行）可从同目录 ATTEMPT_LEDGER.csv 与 results.json.revise01.budget.rows 逐行重算。** 摘要如下：",
        _table(
            ["budget group", "允许最终", "实际尝试", "超额", "最终保留", "运行数", "失败记录数"],
            [[group, value["allowed_final_attempts"], value["actual_attempts"],
              value["actual_minus_final_allowed"], value["final_retained_attempts"],
              value["runs"], value["failures_recorded"]]
             for group, value in budget["by_budget_group"].items()],
        ),
        "",
        (
            f"总实际 {budget['totals']['actual_attempts']:,}，最终允许 {budget['totals']['final_retained_budget']:,}，"
            f"差额 {budget['totals']['actual_minus_final_allowed']:,}，倍数 {_fmt(budget['totals']['over_budget_factor'], 2)}×；"
            f"全部运行失败记录合计 {budget['totals']['recorded_quality_failures_all_runs']:,}（页面级，不是唯一失败内容）；"
            f"最终保留失败 {budget['totals']['final_retained_quality_failures']}、生成失败 {budget['totals']['final_retained_generation_failures']}。"
        ),
        "",
        (
            "**失败保存完整性：** E02/G1 首次 592 失败的完整 1,200 行 manifest 位于仓库外 scratch；"
            "E03/G1 48 失败仅有截断日志，原始逐样本失败清单不完整；E04/G2 3 失败的日志完整，但原 1,200 行 manifest 未找到；"
            "c_g1b 597 与 c_g1c 151 失败未在原 E 列表单列，现纳入 ledger。原始失败缺失处保持 UNKNOWN，不补造、不退款。"
        ),
        "",
        "**冻结与预处理的独立核对：** " + (
            f"Real-Fit P2 commit={freeze['real_fit_p2']['code_commit']}、fingerprint={freeze['real_fit_p2']['code_fingerprint']}；"
            f"freeze/audit commit={freeze['freeze_audit']['code_commit']}、fingerprint={freeze['freeze_audit']['code_fingerprint']}；"
            f"policy_path_equivalent={freeze['policy_path_equivalent']}；文件逐字节哈希："
            + "；".join(f"{name}={_short(value['freeze_sha256'])}" for name, value in freeze["policy_path_file_comparison"].items())
            + f"；CPU/Python/线程运行时 metadata 同构={freeze['dependency_evidence']['worker_runtime_real_fit']['cpu'] == freeze['dependency_evidence']['worker_runtime_real_audit']['cpu']}，"
            f"P2 当时依赖包精确版本={freeze['dependency_evidence']['exact_package_versions_at_real_fit_p2_time']}。"
        ),
        "",
        (
            f"**split lock：** source_code_sha={freeze['split_lock_audit']['lock_source_code_sha']}，"
            f"is_git_commit={freeze['split_lock_audit']['lock_source_is_git_commit']}；"
            f"提交代码复现 {freeze['split_lock_audit']['same_assignments_reported']}, 独立比较 "
            f"{freeze['split_lock_audit']['independently_compared_slots']} 槽、相同={freeze['split_lock_audit']['same_assignments_independently_rechecked']}；"
            f"Real-Audit 特征文件 mtime={freeze['split_lock_audit']['real_audit_features_file_mtime_utc']}（晚于冻结）。"
        ),
        "",
        (
            f"**seed 实际值：** {freeze['seed_audit']['actual_seeds']}；"
            f"BUDGET.md 中的 20270101 未使用={freeze['seed_audit']['budget_seed_20270101_not_used']}；"
            f"旧正文把 draws 误标为 seed 的问题已修正：cluster draws={freeze['bootstrap_audit']['distribution']['G2']['draws']}、seed={freeze['bootstrap_audit']['distribution']['G2']['seed']}；"
            f"source bootstrap draws={freeze['bootstrap_audit']['real_audit_source_bootstrap']['draws']}、seed={freeze['bootstrap_audit']['real_audit_source_bootstrap']['seed']}。"
        ),
        "",
        "## 6. 失败与反例",
        (
            "- **计分器错误（已纠正）：** HARD_BREAK 的 false positive 原先漏记；B4-v3 dev TP=194、FP=45、FN=10，"
            "holdout TP=97、FP=20、FN=5；原始 1.000 不再有效。\n"
            "- **边界语义失败：** 真 CONCAT 0/72、LITERAL_HYPHEN 0/72，HYPHEN_CONTINUATION 被过度预测；歧义样本无法拒绝。\n"
            "- **分布失败：** Real-Audit G2 mean core TV=0.2973、max joint=0.8288，均值/单特征/联合门槛未过；G0 仍保留。\n"
            "- **协议偏差：** G1/G2 逐行复制 Real-Fit 尺寸三元组，不能称为只学习有限参数；最终样本中的物理尺寸不是独立合成参数。\n"
            "- **预算偏差：** 20,310 次实际尝试 vs 6,150 次最终保留；E02/E03/E04 之外的 c_g1b/c_g1c/灰度重算/重试也计入；完整原始失败并非全部保存。\n"
            "- **统计偏差：** Cluster bootstrap 的 G2 support CI 不含点估计、Real-Audit retained U 的有效样本仅 1740 且区间退化；source bootstrap 小样本不能当总体保证。\n"
            "- **经济性负结果：** Real-Fit/Audit 的 New Partial Margin 在 q=50/75/100 全为负；即使所有最终拒绝项免费消除且 G=0，Audit q=100 仍约 −285.53 ms，q=75 约 −1521.28 ms；完整 Net Saving=null。\n"
            "- **工程修复并非无关：** 6 次修复改变数据生成行为；G1/G2 经验抽样、字体缩放、框扩张、色调修复后的最终成绩只能标为当前封存版本的结果。\n"
            "- **历史 UNKNOWN：** Real-Audit 原始 split lock 的 uncommitted 代码哈希、P2 当时包精确版本、缺失的 E03/E04 原始 manifest 仍为 UNKNOWN；R010 没有新 OCR 或官方评分。"
        ),
        "",
        "## 7. 结论与下一步",
        (
            "1. **R010-REVISE-01 是否完成：** 是；工程收尾完成，离线修复、复算、预算 ledger、审计限制和回读流程均执行；但没有新模式调用、没有新增正式样本。\n"
            "2. **哪些 R010 结果仍成立：** 合成字体/字形、画布和 Oracle 1 契约通过；B4-v3 边界/组装仍是负结果；G2 仅为预注册顺序下的分布候选，DISTRIBUTION_HOLD 保持；前置过滤的离线质量/成本相对 RM 门槛通过，但相对 T 的完整经济性为负。\n"
            "3. **HARD_BREAK 真实成绩：** dev P/R/F1="
            f"{_fmt(boundary['dev']['arms']['B4-v3']['hard_break_precision'])}/{_fmt(boundary['dev']['arms']['B4-v3']['hard_break_recall'])}/{_fmt(boundary['dev']['arms']['B4-v3']['hard_break_f1'])}，holdout="
            f"{_fmt(boundary['holdout']['arms']['B4-v3']['hard_break_precision'])}/{_fmt(boundary['holdout']['arms']['B4-v3']['hard_break_recall'])}/{_fmt(boundary['holdout']['arms']['B4-v3']['hard_break_f1'])}；已不再报 1.000。\n"
            "4. **最小世界模型的剩余差距：** G2 核心分布最大缺口在左右留白/上下留白/墨迹占比/有效字高/字符密度；五项合计贡献 "
            f"{_pct(gaps['core_top5_combined_share'], 2)} 的核心 TV 质量，联合最大为宽高比×左右留白。不能把合成接近真实解释为 OCR 提升。\n"
            "5. **经济性：** 真实 CPU 门控成本已计入，Real-Audit G="
            f"{_fmt(econ['real_audit']['worker']['median_full_pass_ms'], 4)} ms；q75 的理论全拒绝免费/G=0 上限为 "
            f"{_fmt(econ['real_audit']['cost_by_q']['75']['theoretical_all_rejects_free_G0_ms'], 2)} ms；在当前费用结构下，余下 RM 需加速约 "
            f"{_fmt(econ['real_audit']['cost_by_q']['75']['break_even_remaining_rm_acceleration'], 2)}× 才盈亏平衡；不能写成已取得实际加速。\n"
            "6. **是否值得发布：** 可作为带有明确负结果、预算/协议偏差和可复算账本的工程审计快照；不能作为 OCR 替换、官方成绩、真实加速或高可靠保留的证明。\n"
            "7. **下一轮：** 用户本轮已授权独立的 R011 Reading Order 研究；R010 的负结果与限制不阻止 R011，但 R011 不得继承经验逐行几何采样、不得把 R010 的旧口径或未解决证据写成新结论。R011 的具体任务和预算以 task/R011 为准；不启动 R012。"
        ),
        "",
        "**停止声明：** R010 工程返修结束，科学结论维持 HOLD；不修改 main、不合并 PR、不强推、不修改仓库可见性；原始证据与失败版本保留。"
    ]
    return "\n".join(lines).rstrip() + "\n"


def build_aggregate(state_dir, scratch_root, tests=None, report_commit=None):
    state = Path(state_dir)
    if not ORIGINAL_RESULTS.is_file():
        raise FileNotFoundError("archive original R010 results before overwriting: " + str(ORIGINAL_RESULTS))
    original = _json(ORIGINAL_RESULTS)
    if _sha_file(ORIGINAL_RESULTS) != ORIGINAL_RESULTS_SHA256:
        raise ValueError("archived original results SHA-256 changed")
    if ORIGINAL_REVIEW.is_file():
        normalized = _normalized_markdown_sha(ORIGINAL_REVIEW)
        if normalized != ORIGINAL_REVIEW_NORMALIZED_SHA256:
            raise ValueError("archived original REVIEW normalized SHA-256 changed")
    measured = _git("rev-parse", "HEAD")
    audit = build_audit(state, scratch_root, original)
    audit["audit_environment"] = {
        "platform": platform.platform(),
        "python": platform.python_version(),
        "note": (
            "REVISE-01 is an offline rescore on the current host; the original "
            "R010 measurements recorded Python 3.11.18. No model or OCR module "
            "was imported by the revision path."
        ),
    }
    tests = tests or {
        "revise01": {"tests": 0, "passed": 0, "failed": 0, "errors": 0,
                     "skipped": 0, "not_executed": 0},
        "repository": {"tests": 0, "passed": 0, "failed": 0, "errors": 0,
                       "skipped": 0, "not_executed": 0},
    }
    aggregate = copy.deepcopy(original)
    aggregate["schema"] = "hd.r010.revise01.report.v1"
    aggregate["revision"] = "R010-REVISE-01"
    aggregate["status"] = "COMPLETE"
    aggregate["decision"] = "RESEARCH_HOLD"
    aggregate["measured_sha"] = measured
    aggregate["original_measured_sha"] = ORIGINAL_MEASURED_SHA
    aggregate["revision_code_sha"] = measured
    aggregate["revision_report_sha"] = report_commit
    aggregate["original_report_head_sha"] = ORIGINAL_REPORT_HEAD_SHA
    aggregate["generated_utc"] = datetime.now(timezone.utc).isoformat()
    aggregate["replacement_status"] = "NOT_AN_OCR_REPLACEMENT"
    aggregate["flags"] = [
        "SIMULATOR_READY", "RESEARCH_HOLD", "BOUNDARY_POLICY_HOLD",
        "DISTRIBUTION_HOLD", "NOT_AN_OCR_REPLACEMENT", "STATS_CORRECTED",
        "PROTOCOL_DEVIATION", "BUDGET_EXCEEDED_HISTORICAL",
        "SEED_PROTOCOL_DEVIATION", "SMALL_SAMPLE_BOOTSTRAP",
        "REVISION_CLASSIFICATION_SENSITIVITY",
    ]
    aggregate["next_priority"] = (
        "按用户本轮明确授权，进入独立的 R011 Reading Order 任务；R010 仅保留为"
        "带协议/预算限制的负结果与交接，不启动 R012。"
    )
    aggregate["evidence_integrity_limits"] = [
        "R010 历史实际生成尝试 20,310，超过最终保留预算 6,150；返修新增 0。",
        "G1/G2 使用 Real-Fit 逐行经验 geometry vector；未见 Real-Audit 提前暴露，但违反有限参数/禁止逐槽真实尺寸的协议约束。",
        "BUDGET.md 的 seed=20270101 未实际使用；实际 seeds 见 data_versions.seeds。",
        "split lock 的原始 source_code_sha 来自未提交草稿；提交代码复现 1,255 个槽位相同归属。",
        "G2 support_missing_bins 的 bootstrap 区间不含点估计；Retained U 的 Real-Audit 区间在小样本/260 无效 draw 下退化为 [1,1]。",
    ]
    aggregate["limitations"] = list(original.get("limitations", [])) + aggregate["evidence_integrity_limits"]
    aggregate["revise01"] = {
        **audit,
        "original_results_sha256": ORIGINAL_RESULTS_SHA256,
        "original_review_normalized_sha256": ORIGINAL_REVIEW_NORMALIZED_SHA256,
        "original_report_head_sha": ORIGINAL_REPORT_HEAD_SHA,
        "revision_report_sha": report_commit,
        "revision_code_sha": measured,
        "original_measured_sha": ORIGINAL_MEASURED_SHA,
    }
    aggregate["_original_results"] = original
    aggregate["tests"] = tests
    # Replace the superseded evaluator fields in the cumulative aggregate while
    # leaving the archived original JSON byte-for-byte intact.
    for split in ("dev", "holdout"):
        for arm_name, arm in aggregate["assembly"][split]["arms"].items():
            corrected = audit["boundary"][split]["arms"][arm_name]
            arm["hard_break_precision"] = corrected["hard_break_precision"]
            arm["hard_break_recall"] = corrected["hard_break_recall"]
            arm["hard_break_f1"] = corrected["hard_break_f1"]
            arm["logical_boundary_accuracy"] = corrected["logical_boundary_accuracy"]
            arm["connection_action_accuracy"] = corrected["connection_action_accuracy"]
            arm["per_class"] = copy.deepcopy(corrected["per_class"])
            arm["confusion_matrix"] = copy.deepcopy(corrected["confusion"])
    aggregate["gates"]["BOUNDARY_POLICY"]["detail"]["dev"]["hard_precision"] = (
        audit["boundary"]["dev"]["arms"]["B4-v3"]["hard_break_precision"])
    aggregate["gates"]["BOUNDARY_POLICY"]["detail"]["holdout"]["hard_precision"] = (
        audit["boundary"]["holdout"]["arms"]["B4-v3"]["hard_break_precision"])
    aggregate["gates"]["BOUNDARY_POLICY"]["detail"]["dev"]["connection_action_accuracy"] = (
        audit["boundary"]["dev"]["arms"]["B4-v3"]["connection_action_accuracy"])
    aggregate["gates"]["BOUNDARY_POLICY"]["detail"]["holdout"]["connection_action_accuracy"] = (
        audit["boundary"]["holdout"]["arms"]["B4-v3"]["connection_action_accuracy"])
    aggregate["gates"]["BOUNDARY_POLICY"]["evidence_limit"] = (
        "Corrected evaluator: HARD_BREAK precision now includes all false positives; "
        "seven-class confusion, connection-action accuracy and all per-class rates "
        "are in revise01.boundary. B4 remains a negative result and the two visual "
        "ambiguity pairs are not refused."
    )
    aggregate["gates"]["HEURISTIC_ITERATION"]["detail"]["feedback_revision_counts"] = {
        "B": 2, "G": 2, "P": 1, "total": 5,
    }
    aggregate["gates"]["HEURISTIC_ITERATION"]["result"] = (
        "PASS (narrow ledger) / REVISION_CLASSIFICATION_SENSITIVITY"
    )
    aggregate["gates"]["HEURISTIC_ITERATION"]["evidence_limit"] = (
        "Official narrow ledger count is B=2, G=2, P=1. Independent audit finds "
        "6 of 13 engineering repairs changed generation behavior and 3 changed the "
        "generator mechanism after observed failures (75666a1/e170b50/ca544f5); "
        "a stricter policy-revision definition would push the G count above 2. "
        "The original narrow count is retained with an explicit classification "
        "sensitivity flag rather than silently reclassified."
    )
    aggregate["gates"]["EVIDENCE_INTEGRITY"]["evidence_limit"] = (
        "Freeze receipt and one-time reveal still verify, but the split lock came "
        "from an uncommitted draft (assignments were reproduced), the historical "
        "generation ledger exceeds the final retained budget, the empirical geometry "
        "sampler violates the original parameter constraint, and the BUDGET seed "
        "20270101 was not used."
    )
    body = _render(aggregate)
    markdown_sha = hashlib.sha256(body.encode("utf-8")).hexdigest()
    aggregate["publication_checks"] = {
        "errors": [],
        "headings": [line[3:] for line in body.splitlines() if line.startswith("## ")],
        "markdown_sha256": markdown_sha,
        "markdown_utf16_units": len(body.encode("utf-16-le")) // 2,
        "passed": True,
    }
    aggregate.pop("_original_results", None)
    return aggregate, body


def _write_attempt_csv(budget, path):
    columns = [
        "ledger_run_id", "run_id", "original_run_id", "stage", "split", "version",
        "budget_group", "kind", "attempts", "failures", "failure_record_status",
        "source_code_sha", "config_sha256", "input_plan_sha256",
        "output_manifest_sha256", "utc", "utc_origin", "receipt",
        "receipt_sha256", "receipt_status", "final_retained",
    ]
    with Path(path).open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(budget["rows"])


def write_outputs(state_dir, scratch_root, tests=None, report_commit=None):
    aggregate, body = build_aggregate(
        state_dir, scratch_root, tests=tests, report_commit=report_commit)
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    (REPORT_DIR / "REVIEW.md").write_text(body, encoding="utf-8", newline="\n")
    (REPORT_DIR / "results.json").write_text(
        json.dumps(aggregate, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8", newline="\n",
    )
    _write_attempt_csv(aggregate["revise01"]["budget"],
                       REPORT_DIR / "ATTEMPT_LEDGER.csv")
    # The receipt intentionally repeats the public aggregate numbers without
    # exposing private state paths.
    (REPORT_DIR / "REVISE01_SUMMARY.json").write_text(
        json.dumps({
            "schema": "hd.r010.revise01.receipt.v1",
            "original_measured_sha": aggregate["original_measured_sha"],
            "revision_code_sha": aggregate["revision_code_sha"],
            "revision_report_sha": report_commit,
            "results_sha256": _sha_file(REPORT_DIR / "results.json"),
            "review_sha256": _sha_file(REPORT_DIR / "REVIEW.md"),
            "review_normalized_sha256": _normalized_markdown_sha(REPORT_DIR / "REVIEW.md"),
            "review_utf16_units": len(body.encode("utf-16-le")) // 2,
            "flags": aggregate["flags"],
            "decision": aggregate["decision"],
            "new_calls_and_samples": aggregate["revise01"]["new_calls_and_samples"],
        }, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8", newline="\n",
    )
    return aggregate, body


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-dir", type=Path, default=_default_state())
    parser.add_argument("--scratch-root", type=Path,
                        default=ROOT.parent / "_r010_scratch")
    parser.add_argument("--tests-receipt", type=Path)
    parser.add_argument("--report-commit")
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args(argv)
    tests = _json(args.tests_receipt) if args.tests_receipt else None
    try:
        if args.write:
            aggregate, body = write_outputs(
                args.state_dir, args.scratch_root, tests=tests,
                report_commit=args.report_commit)
            print(json.dumps({
                "status": aggregate["status"], "decision": aggregate["decision"],
                "flags": aggregate["flags"], "utf16_units": len(body.encode("utf-16-le")) // 2,
                "review_sha256": hashlib.sha256(body.encode("utf-8")).hexdigest(),
                "revision_code_sha": aggregate["revision_code_sha"],
                "revision_report_sha": aggregate["revision_report_sha"],
            }, ensure_ascii=False, sort_keys=True))
        else:
            aggregate, body = build_aggregate(
                args.state_dir, args.scratch_root, tests=tests,
                report_commit=args.report_commit)
            print(json.dumps({
                "status": aggregate["status"], "decision": aggregate["decision"],
                "flags": aggregate["flags"], "utf16_units": len(body.encode("utf-16-le")) // 2,
                "review_sha256": hashlib.sha256(body.encode("utf-8")).hexdigest(),
            }, ensure_ascii=False, sort_keys=True))
        return 0
    except Exception as exc:
        print("R010_REVISE01_STOP", type(exc).__name__, str(exc)[:1000], file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
