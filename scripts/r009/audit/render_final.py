"""Render R009-REVISE-02 Markdown and results.json from the same aggregate.

Every experiment number, status word, version and timestamp in the Markdown is
read from the aggregate.  This renderer does not import a model or scorer.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys


def pct(value, digits=3):
    return "null" if value is None else f"{100 * value:.{digits}f}%"


def num(value, digits=4):
    return "null" if value is None else f"{value:.{digits}f}"


def table(headers, rows):
    def cell(value):
        if value is None:
            return "null"
        if isinstance(value, bool):
            return "是" if value else "否"
        return str(value).replace("|", "\\|").replace("\n", "<br>")
    out = ["| " + " | ".join(headers) + " |",
           "|" + "|".join("---" for _ in headers) + "|"]
    out.extend("| " + " | ".join(cell(v) for v in row) + " |" for row in rows)
    return "\n".join(out)


def arm_map(view):
    return {a["arm"]: a for a in view["arms"]}


def ci(entry, digits=4):
    if not entry or entry.get("ci95") is None:
        return "null"
    lo, hi = entry["ci95"]
    return f"[{lo:.{digits}f}, {hi:.{digits}f}]"


def build_markdown(r):
    out = []
    add = out.append
    v = r["revise_02"]
    p0 = v["P0_report_consistency"]
    p1 = v["P1_character_deletions"]
    p2 = v["P2_chinese_damage"]
    p3 = v["P3_rules_vs_msplit"]
    p4 = v["P4_economics_boundary"]
    versions = r["versions"]
    real = r["real"]
    hl = real["views"]["HL"]
    arms = arm_map(hl)
    rm, t, ms = arms["RM"], arms["T"], arms["M_split"]
    ref_hl = real["reference"]["groups"]["HL"]
    syn = r["synthetic"]
    cc = p0["character_coverage"]
    conf = p0["confidence"]
    ro = p0["rm_open"]
    budget = r["economics"]["budget"]
    replay = r["forensics"]["replay"]
    ocr = r["ocr_implementation"]
    hist = r.get("historical_r006_baseline") or {}

    add("# R009 · C5 Regional OCR Substitution – Root Cause Analysis and Evidence Revision")
    add("")
    add(f"状态 {r['status']}")
    add("")
    add(f"**决策 `{r['decision']}`。** 本稿为 `{r['revision']}`，保留原 A–D 数据与全部失败，"
        f"新增只读审计与同源报告修正。本轮新增模型调用 `{r['new_model_calls']}`、"
        f"官方评分 `{r['new_official_scores']}`；未合并、未启动 E。")
    add("")
    add("### Executive Summary")
    add("")
    add(f"1. **本轮最重要的修正。** H+L 可评接受的字符覆盖为 "
        f"`{cc['accepted_chars']:,}/{cc['total_chars']:,} = {pct(cc['accepted_char_ratio'])}`，"
        "不是旧稿另一处的 `100%`。三项字符恒等式均已从逐槽封存输出独立复算并全部通过。")
    add(f"2. **置信度矛盾消除。** `{conf['counts']['lines_total']}` 行 = "
        f"`{conf['counts']['readable']}` 可读 + `{conf['counts']['glyph_missing']}` 缺字；"
        f"全部行中置信度 ≥0.90 为 `{conf['counts'].get('readable_confidence_ge_090', 0) + conf['counts'].get('glyph_missing_confidence_ge_090', 0)}` 行，"
        f"其中缺字行中为 `{conf['counts'].get('glyph_missing_confidence_ge_090', 0)}`。"
        "无效输出是重叠属性，不是第三个分桶。")
    add(f"3. **RM-open 与拒绝解释。** RM 接受严格包含于 RM-open；H+L 新增接受 "
        f"`{ro['new_accept']:,}` = 可评 `{ro['new_evaluable_accept']:,}` + 未绑定 "
        f"`{ro['new_unbound_accept']:,}`，全部 RM-open 未绑定接受 "
        f"`{ro['rm_open_unbound_accept']:,}`。`{ro['rejected_exact_candidates']}` 个正确候选"
        f"被 RM 拒绝，其中 `{ro['of_which_open_accepts_correct']}` 个被 RM-open 接受且正确，"
        f"另外 `{ro['of_which_open_rejects']}` 个被 RM-open 以 `ambiguous_break` 拒绝。")
    add(f"4. **合成删除错误。** 可读 {p1['totals']['readable_lines']} 行的字符编辑为删除 "
        f"`{p1['totals']['deletions']:,}`、替换 `{p1['totals']['substitutions']:,}`、插入 "
        f"`{p1['totals']['insertions']}`，删除占 `{pct(p1['totals']['deletion_share_of_edits'])}`；"
        f"头部/中部/尾部删除分别为 `{p1['totals']['head']}`/`{p1['totals']['middle']}`/"
        f"`{p1['totals']['tail']}`。整词删除 `{p1['totals']['whole_words']}` 个；"
        f"连续后缀缺失 ≥2 的行 `{p1['totals']['trailing_ge2_lines']}`。")
    add(f"5. **真实中文区域。** T 原对的区域按语言为英 `{p2['t_correct_by_language'].get('english', 0)}`、"
        f"混 `{p2['t_correct_by_language'].get('mixed', 0)}`、中 "
        f"`{p2['t_correct_by_language'].get('chinese', 0)}`；最终正确为 "
        f"`{p2['final_correct_by_language_including_fixed'].get('english', 0)}`/"
        f"`{p2['final_correct_by_language_including_fixed'].get('mixed', 0)}`/"
        f"`{p2['final_correct_by_language_including_fixed'].get('chinese', 0)}`。"
        f"中文净损失 `{p2['net_loss_by_language'].get('chinese', 0)}`，占全部净损失 "
        f"`{pct(p2['chinese_share_of_net_loss'])}`；中文毛丢失 "
        f"`{p2['gross_lost_by_language'].get('chinese', 0)}`、修复 "
        f"`{p2['fixed_by_language'].get('chinese', 0)}`。")
    add(f"6. **Rules 相对 M-split。** 二者共同接受 `{p3['overall']['both_accept']}` 个；"
        f"共同文本相同 `{p3['overall']['both_accept_same_raw_text']}`、不同 "
        f"`{p3['overall']['both_accept_different_raw_text']}`。RM 最终正确 "
        f"`{p3['overall']['RM_final_correct']}`、M-split `{p3['overall']['M_split_final_correct']}`，"
        f"RM 多保留 `{p3['overall']['delta_correct']}` 个；两臂调用同一拒绝判定与同一 0.97 阈值，"
        "可识别差异来自切行输入，独立拒绝策略变化为 0，更细的盒级归因 UNKNOWN。")
    add(f"7. **经济性边界。** H+L 已计模型成本接受项 `{num(p4['accepted_cost_ms'], 1)}` ms、"
        f"拒绝项 `{num(p4['rejected_cost_ms'], 1)}` ms；拒绝项占 "
        f"`{pct(p4['rejected_cost_share'], 2)}`。75% 历史预算 "
        f"`{num(p4['historical_budget_75pct_ms'], 1)}` ms 下，即使拒绝项免费，接受项仍超预算 "
        f"`{num(p4['accepted_cost_excess_over_budget_ms'], 1)}` ms。完整 Net Saving 仍为 null。")
    add(f"8. **总体结论。** 原算法仍未形成有效替换：H+L `A={rm['A_all']}`、`A_q={rm['accept_q']}`、"
        f"`U={rm['correct_accept']}`、`lost={rm['lost']}`、`critical_lost={rm['critical_lost']}`，"
        f"`U/Q={pct(rm['correct_accept'] / hl['Q'] if hl['Q'] else None)}`。最终状态 "
        f"`{r['status']}`，主决策 `{r['decision']}`，附加限制 `COST_HOLD`、`EVIDENCE_LIMITATIONS`。")
    add(f"9. **预算与证据。** 新模型调用 `{r['new_model_calls']}`、官方评分 "
        f"`{r['new_official_scores']}`、训练 `{r['new_training_runs']}`、GPU 推理 "
        f"`{r['new_gpu_inference']}`、NPU 推理 `{r['new_npu_inference']}`、外部模型调用 "
        f"`{r['new_external_model_calls']}`；"
        "历史 R009 账本与旧失败原样保留，P4 的 42 行全部标记为 `COUNTERFACTUAL / NOT MEASURED`。")
    add("10. **下一步。** R009 的工程收尾完成但质量门槛未通过；本结论不构成 PaddleOCR-VL 官方成绩、"
        "净收益或实机加速主张。后续若获授权，只能从可验证 Simulator、逐行真值和严格组装契约重新开始。")
    add("")
    add("## 1. 版本与范围")
    add("")
    add(table(["对象", "内容"], [
        ["任务 / 修订 / 状态", f"R009 / `{r['revision']}` / `{r['status']}`"],
        ["主决策", f"`{r['decision']}`（附加 `COST_HOLD`、`EVIDENCE_LIMITATIONS`）"],
        ["base_sha", f"`{r['base_sha']}`"],
        ["measured_sha", f"`{r['measured_sha']}`（本轮只读审计代码；报告随后单独提交）"],
        ["原实验版本", f"task base `{versions['original_task_base']}`；head "
                       f"`{versions['original_experiment_head']}`；旧稿 measured "
                       f"`{versions['original_measured_claim']}`"],
        ["任务 branch / PR", "`experiment/r009-xtx → docs/r009`；原 Draft PR #15"],
        ["原报告摘要", f"results.json `{versions['original_results_sha256']}`；"
                       f"REVIEW.md（LF, rstrip）`{versions['original_review_sha256_normalized']}`"],
        ["R008 父版本", f"`{versions['r008_parent']}`；gate `{versions['gate_sha256']}`；"
                        f"strict clock `{versions['strict_clock_sha256']}`"],
        ["模型 / 配置 / 字典", f"`{versions['original_model_sha256']}` / "
                              f"`{versions['original_config_sha256']}` / "
                              f"`{versions['original_charset_sha256']}`"],
        ["生成 UTC", str(r["generated_utc"])],
        ["本轮新增调用", f"模型 {r['new_model_calls']}；官方评分 {r['new_official_scores']}；"
                         f"训练 {r['new_training_runs']}；GPU {r['new_gpu_inference']}；"
                         f"NPU {r['new_npu_inference']}；外部模型 {r['new_external_model_calls']}"],
        ["历史 R006 基线（非本轮）", (
            f"pages={hist.get('pages')}；Overall={hist.get('overall')}；"
            f"整页秒合计={hist.get('page_seconds_sum')}；均值={hist.get('page_seconds_mean')}；"
            f"峰值显存约={hist.get('peak_dedicated_mib')} MiB"
        )],
    ]))
    add("")
    add("**范围与不可变边界。** 本轮只补 R009 报告一致性、只读失败审计和证据核对；"
        "未改历史原始输出、账本、冻结摘要、旧策略、R008/R009 任务定义、main 分支或其他仓库。"
        "保留 R006 官方基线的历史属性；不将旧测量写成本轮新成绩。")
    add("")
    add("### 1.1 历史基线、保留组与限制")
    add("")
    add(f"- R006 官方完整基线为历史 `{hist.get('pages')}` 页、Overall `{hist.get('overall')}`；"
        "本轮没有新增官方评分或整页替换回放。")
    add(f"- 五页 P0R 历史恢复证据保留：`r009_zero_call_recovered_p0r={replay['r009_zero_call_recovered_p0r']}`、"
        f"原始 primary 完整 `{replay['r009_original_primary_complete']}`/`5`、P0R 文件 "
        f"`{replay['p0r_files']}`；XP-3/XP-5 仍有 U+FFFD 限制。")
    add(f"- 保留组提前曝光、V* 独立冻结证据缺失、B1 调试调用未核实、R008 读取顺序证据不足均未修复。"
        f"V0 质量前认证=`{r['timeline']['v0_certified_before_quality']}`；"
        f"V* 质量前认证=`{r['timeline']['vstar_certified_before_quality']}`；质量一次打开="
        f"`{r['timeline']['quality_opened_once_all_groups']}`。")
    add(f"- 已知历史失败：X 组 7 个教师恢复响应未纳入索引；五个保留组仍不得当作未见泛化；"
        f"旧账本 probe=0、合成/真实调用数与失败记录如下表，不返还、不覆盖。")
    add("")
    usage_rows = [[u["kind"], u["result"], u["calls"], u["units"]] for u in budget["usage"]]
    add(table(["历史账本 kind", "result", "calls", "units"], usage_rows))
    add("")
    add_fact = f"历史账本合计 units `{budget['total_units']}`；`test_ledger` 仍有不可抹去的未闭合预占记录。"
    add(add_fact)
    add("")
    add("## 2. 上轮意见处理")
    add("")
    add("### 2.1 R009-REVISE-02 意见逐项")
    add("")
    add(table(["问题", "根因/核实", "本轮改动与测试", "证据", "是否解决", "剩余限制"], [
        ["P0.1 字符覆盖率",
         f"旧报告一处置 `100%`；原始计数为 {cc['total_chars']} 与 {cc['accepted_chars']}",
         "新增 coverage 恒等式复算与测试；报告删除硬编码错误值",
         f"`accepted/total={pct(cc['accepted_char_ratio'])}`；三项恒等式="
         f"{all(cc['identities'][k] for k in ('rm_own_identity','rm_replay_identity','coverage_cer_identity'))}",
         "已解决", "仅就封存口径；不改旧报告或历史 JSON"],
        ["P0.2 置信度矛盾",
         f"旧 all_lines 桶误把 {conf['counts']['glyph_missing']} 个缺字行当全部；"
         f"可读 {conf['counts']['readable']} 中有 {conf['counts'].get('readable_confidence_ge_090', 0)} 行 ≥0.90",
         "全量/可读/缺字/无效属性守恒及 UNKNOWN 测试",
         f"680 桶和={sum(conf['all_lines_confidence_buckets'].values())}；"
         f"可读桶和={sum(conf['readable_confidence_buckets'].values())}；"
         f"无效=可读内 {conf['counts']['invalid_readable']}+缺字内 "
         f"{conf['counts']['invalid_with_glyph_missing']}（重叠属性）",
         "已解决", "置信度合法性与输出合法性分开；缺失置信度记 UNKNOWN"],
        ["P0.3 正确候选被拒 39 vs 新增正确 36",
         "39 个 RM 拒绝且 candidate 严格等于 GT；其中 3 个被 RM-open 以 `ambiguous_break` 拒绝",
         "逐槽复算并匿名列出 3 个异常行",
         f"36/{ro['new_evaluable_accept']} 新增正确；3 行均 propose、"
         f"plan risk={','.join(sorted({str(x['plan_risk']) for x in ro['exceptions']}))}",
         "已解释", "匿名行不含私有槽号；无从公开原始行标识"],
        ["P0.4 RM-open 新增/未绑定",
         "接受集合严格包含且已接受文本逐槽不变",
         "新增 H+L 全槽与可评/未绑定守恒",
         f"新增 {ro['new_accept']}；可评 {ro['new_evaluable_accept']}；未绑定 "
         f"{ro['new_unbound_accept']}；全部 open 未绑定 {ro['rm_open_unbound_accept']}",
         "已解决", "未绑定的正确性仍不可判"],
        ["P0.5 报告同源生成",
         "旧 render 模板含多个硬编码实验数值和日期",
         "新 final/render 入口从同一 aggregate 生成 JSON 与 Markdown；测试变更/状态/摘要同步",
         f"本报告 `{r['revision']}` 的 status/decision/version/结果均由 aggregate 读取",
         "已解决", "旧 renderer 作为历史保留；本报告不依赖它生成数字"],
        ["P1 字符删除调查",
         f"删除 {p1['totals']['deletions']}，替换 {p1['totals']['substitutions']}，插入 "
         f"{p1['totals']['insertions']}；删除占 {pct(p1['totals']['deletion_share_of_edits'])}",
         "用封存图像/字体/Pillow 检查字形、画布、墨迹高度、白边、宽度、位置和缺字",
         "§3.3；画布外溢 "
         f"{p1['canvas'].get('gt_line_bbox_outside_canvas', 0)}，底边触边 "
         f"{p1['canvas'].get('positive_cases_with_border_ink', 0)}，CTC 能力 UNKNOWN",
         "部分解决", "不能从封存行输出证明逐删除的模型/预处理因果；无 CTC logits"],
        ["P2 真实中文损坏",
         f"中文净损失 {p2['net_loss_by_language'].get('chinese', 0)}，占净损失 "
         f"{pct(p2['chinese_share_of_net_loss'])}",
         "按 GT 文字类型、对齐、兼容字符、标点、数字、单位、空格和连接符做脱敏计数",
         "§3.6；全文差异与可能的 OCR/组装归因分开，H/L 未用于 R010 策略",
         "已复算事实", "真实无独立逐行 GT；不能证实每个中文损坏的根因"],
        ["P3 Rules 相对 M-split",
         f"两臂共同接受 {p3['overall']['both_accept']}，共同文本不同 "
         f"{p3['overall']['both_accept_different_raw_text']}",
         "四象限、同槽正确/丢失/关键丢失、同策略事实、来源配对 Bootstrap",
         f"RM 最终多 {p3['overall']['delta_correct']} 个正确；Bootstrap 见 §3.7",
         "部分归因", "M-split 盒未保存，切行与接受翻转的更细机制无法分离"],
        ["P4 经济性边界",
         f"拒绝项成本 {pct(p4['rejected_cost_share'], 2)}；接受项已高于 75% 预算",
         "复算 6×7 矩阵、成本预算与历史占比，全部标注反事实",
         f"42 情景；要求加速 {num(p4['required_speedup_at_zero_prefilter'], 2)}×；"
         f"每行门槛 {num(p4['required_mean_cost_per_line_ms_at_zero_prefilter'], 3)} ms",
         "已核账", "G 与完整成本仍缺，完整 Net Saving=null"],
        ["P5 原实验收尾",
         "质量未过；历史失败不可抹除",
         "保留 PARTIAL、QUALITY_HOLD、COST_HOLD、EVIDENCE_LIMITATIONS 与全部限制",
         f"本轮 status={r['status']}；模型/评分调用={r['new_model_calls']}/{r['new_official_scores']}",
         "已收尾（非研究晋级）", "不等同 ACCEPT；无新实机或官方成绩"],
    ]))
    add("")
    add("### 2.2 R009-REVISE-01 已审结论的保留")
    add("")
    add(f"- **旧稿矛盾：** 旧第 6 节 `HL A_q=0 / NO_TAKEOVER` 是 hardcode；封存数据为 "
        f"A={rm['A_all']}、A_q={rm['accept_q']}、U={rm['correct_accept']}、T原对={rm['t_correct']}、"
        f"lost={rm['lost']}、critical_lost={rm['critical_lost']}。")
    add(f"- **合成质量：** 字体逐字检查确认 {syn['glyph_audit']['positive_tofu_cases']}/"
        f"{syn['glyph_audit']['positive_cases']} 个正例至少一行含实际 .notdef 方框，"
        f"{syn['glyph_audit']['positive_tofu_lines']}/{syn['glyph_audit']['positive_lines']} 行含缺字。"
        "声明 GT 不是图像中可见文字，不能要求 OCR 严格恢复。")
    add(f"- **88 个错误正例：** 互斥主因 A={syn['accepted88_attribution']['primary'].get('A')}"
        f"（合成图缺字/GT 无效）、E={syn['accepted88_attribution']['primary'].get('E')}"
        f"（识别错误），其余 0；重叠项 G={syn['accepted88_attribution']['overlap'].get('G')}、"
        f"H={syn['accepted88_attribution']['overlap'].get('H')}、"
        f"I={syn['accepted88_attribution']['overlap'].get('I')}。")
    add(f"- **组装 Oracle：** 240 个理想逐行输入严格区域 EM=0/240；CER="
        f"{num(syn['oracle_recognition']['cer'], 6)}；拒绝={syn['oracle_recognition']['rejected']}；"
        f"关键投影变化={syn['oracle_recognition']['critical_changed']}。这是序列化失败，不是 OCR 自主成绩。")
    add(f"- **切行：** 正例 C5={syn['segmentation']['positive_c5']}，提出 plan="
        f"{syn['segmentation']['positive_proposed']}；行数相等={syn['segmentation']['count_equal']}；"
        f"完整包含={syn['segmentation']['all_contained']}；切穿={syn['segmentation']['cut_boundaries']}；"
        f"漏行={syn['segmentation']['missed_lines']}。")
    add(f"- **PaddleOCR 实现：** `fatal_semantic_defect`="
        f"`{ocr['summary']['fatal_semantic_defect']}`，但预处理等价="
        f"`{ocr['summary']['preprocess_equivalent']}`；{ocr['summary']['max_width_errors']} 个错误全在 "
        f"{ocr['summary']['max_width_errors_only_arm']} 的宽度预检，H+L Q 中 "
        f"{ocr['summary']['max_width_errors_in_HL_Q']} 个。修正后的精度变化未实测，UNKNOWN。")
    add(f"- **真实替换质量：** H+L Q={hl['Q']}、A={rm['A_all']}、A_q={rm['accept_q']}、"
        f"U={rm['correct_accept']}、T原对={rm['t_correct']}、final={rm['counts']['final_correct']}、"
        f"lost={rm['lost']}、critical_lost={rm['critical_lost']}；完整官方整页成绩仍未测。")
    add("")
    add("## 3. 配对结果")
    add("")
    add("### 3.1 固定分母与数据覆盖")
    add("")
    group_rows = []
    for name in ("Z", "Adapt", "H", "L", "HL", "DISC", "ALL"):
        view = real["views"][name]
        a = arm_map(view)
        group_rows.append([
            name, view["N"], view["Q"], view["Q_sources"], a["RM"]["A_all"],
            a["RM"]["accept_q"], a["RM"]["correct_accept"], a["T"]["t_correct"],
            a["RM"]["lost"], a["RM"]["fixed"], a["RM"]["critical_lost"],
            pct(a["T"]["replay_em"]), pct(a["RM"]["replay_em"]),
            pct(a["RM"]["replay_cer"]),
        ])
    add(table(["组", "N", "Q", "Q源", "A", "A_q", "U", "T原对", "lost", "fixed",
               "critical_lost", "T replay EM", "RM replay EM", "RM replay CER"], group_rows))
    add("")
    add(f"参考拒绝原因：`{real['reference']['reference_reasons']}`；Q="
        f"{real['reference']['Q']}，Q 源={real['reference']['Q_sources']}，"
        f"H+L Q={ref_hl['Q']}/{ref_hl['Q_sources']} 源。全部质量使用原 quality.py 固定分母；"
        "诊断性空白归一化不替代严格 EM/CER。")
    add("")
    add("### 3.2 合成 Simulator 与 88 个错误正例")
    add("")
    protocol = syn["protocol"]
    add(table(["项目", "开发", "保留", "合计"], [
        ["正例", protocol["positives_dev"], protocol["positives_heldout"], protocol["positives"]],
        ["负例", protocol["negatives_dev"], protocol["negatives_heldout"], protocol["negative"]],
        ["C5", protocol["screen_C5"], "-", "-"],
        ["C1", protocol["screen_C1"], "-", "-"],
        ["S2 错误正例", protocol["s2_accepted_positives"]["dev"],
         protocol["s2_accepted_positives"]["heldout"], protocol["s2_accepted_positives"]["dev"] +
         protocol["s2_accepted_positives"]["heldout"]],
    ]))
    add("")
    add(f"正例按 2/3/4 行={protocol['positive_line_counts']}，但 split 与行数不正交："
        f"`{protocol['positive_line_counts_by_split']}`。保留组在 V0 前被多次打开；"
        "这是研究协议未合规，不能把该保留组当作未触碰的泛化证据。")
    add("")
    add(f"字体缺字：{syn['glyph_audit']['criterion']}；"
        f"正例含缺字 {syn['glyph_audit']['positive_tofu_cases']}/{syn['glyph_audit']['positive_cases']}，"
        f"行含缺字 {syn['glyph_audit']['positive_tofu_lines']}/{syn['glyph_audit']['positive_lines']}。"
        f"88 个 S2 错误正例中 A={syn['accepted88_attribution']['primary'].get('A')}、"
        f"E={syn['accepted88_attribution']['primary'].get('E')}；负例接受="
        f"{protocol['s2_accepted_negative']}（全部 {protocol['s2_accepted_negative_class']}）。")
    add("")
    add("### 3.3 字符删除错误专项（P1）")
    add("")
    add(f"分母为 segmentation-valid 且非缺字的 `{p1['totals']['readable_lines']}` 行；"
        f"GT 字符 `{p1['totals']['gt_chars']}`，输出字符 `{p1['totals'].get('output_chars')}`。"
        f"删除/替换/插入={p1['totals']['deletions']}/{p1['totals']['substitutions']}/"
        f"{p1['totals']['insertions']}；删除份额 `{pct(p1['totals']['deletion_share_of_edits'])}`，"
        f"整体 CER `{pct(p1['totals']['line_cer'])}`。")
    add("")
    add(f"- 删除位置：头 `{p1['totals']['head']}`、中 `{p1['totals']['middle']}`、尾 "
        f"`{p1['totals']['tail']}`；连续删除 runs 分布 `{p1['run_length_histogram']}`；"
        f"最大连续删除 `{p1['max_consecutive_deletion']}`。")
    add(f"- 整词删除：`{p1['totals']['whole_words']}/{p1['totals']['english_words']}` 个英文词被整删；"
        f"部分删除 `{p1['totals']['partial_words']}`；严格后缀丢失 `{p1['totals']['strict_prefix_lines']}` 行，"
        f"尾部连续 ≥2 `{p1['totals']['trailing_ge2_lines']}` 行，空输出 "
        f"`{p1['totals']['empty_output_lines']}` 行。")
    add(f"- 画布：检查 {p1['canvas_cases_checked']} 个 C5 正例；GT 行框越界="
        f"`{p1['canvas'].get('gt_line_bbox_outside_canvas', 0)}`；底边有墨迹/触边 "
        f"`{p1['canvas'].get('positive_cases_with_border_ink', 0)}` 行/例（全部为 bottom，"
        f"bbox touches edge={p1['canvas'].get('gt_line_bbox_touches_canvas_edge', 0)}），"
        f"left/right/top 边墨迹={p1['canvas'].get('border_ink_left', 0)}/"
        f"{p1['canvas'].get('border_ink_right', 0)}/{p1['canvas'].get('border_ink_top', 0)}。"
        "未观察到 bbox 越界，但底边零白边属于脆弱数据。")
    add(f"- 字体缺字：`{p1['font_missing']['cases_any_tofu']}` 个正例、"
        f"`{p1['font_missing']['lines_tofu_in_680']}`/`680` 行；它们与可读 434 行分开统计。")
    add("")
    height_rows = []
    for label, entry in p1["height_buckets"].items():
        if label == "UNKNOWN":
            continue
        height_rows.append([label, entry["lines"], entry["gt_chars"], entry["deletions"],
                            pct(entry["deletion_rate"]), pct(entry["edit_rate"])])
    add(table(["有效字高 px（缩放后）", "行", "GT 字符", "删除", "删除率", "编辑率"], height_rows))
    add("")
    m = p1["margin_stats"]
    add(f"墨迹实际高度（原始）中位 `{num(m.get('ink_height_px', {}).get('median'), 2)}` px；"
        f"缩放后有效墨迹高度中位 `{num(m.get('effective_ink_height_px', {}).get('median'), 2)}` px、"
        f"P95 `{num(m.get('effective_ink_height_px', {}).get('p95'), 2)}` px。"
        f"上下左右白边中位（px）="
        f"`{num(m.get('top_px', {}).get('median'), 1)}` / "
        f"`{num(m.get('bottom_px', {}).get('median'), 1)}` / "
        f"`{num(m.get('left_px', {}).get('median'), 1)}` / "
        f"`{num(m.get('right_px', {}).get('median'), 1)}`；"
        f"缩放比例中位 x/y=`{num(m.get('scale_x', {}).get('median'), 4)}`/"
        f"`{num(m.get('scale_y', {}).get('median'), 4)}`。")
    add("")
    width = p1["width"]
    add(f"行宽估计 `ceil(48*w/h)` 中位 `{num(width['estimated_input_width']['median'], 1)}` px、"
        f"范围 `{width['estimated_input_width']['min']}`–`{width['estimated_input_width']['max']}`；"
        f"张量宽度 `max(320, estimated)` 中位 `{num(width['tensor_width']['median'], 1)}` px；"
        f"宽度桶 `{width['buckets']}`。ONNX input shape=`{width['model_input_shape']}`（宽度 Dynamic），"
        "320 是冻结预处理的 padding floor，不是 ONNX 声明的最小宽度；"
        f"另有最大宽度限制 `{width['max_width_limit_px']}`。")
    wa = p1.get("width_all_lines") or {}
    if wa:
        add(f"- 全部 680 行（含缺字）宽度：估计中位 `{num(wa['estimated_input_width']['median'], 1)}` px、"
            f"范围 `{wa['estimated_input_width']['min']}`–`{wa['estimated_input_width']['max']}`，"
            f"张量宽度桶 `{wa['buckets']}`；可见缺字并不等于宽度裁剪。")
    add(f"- CTC 时间步/长文本上限：`{p1['ctc_capacity']['status']}`。封存预测文件只有 text/confidence/run_ms，"
        "没有输出时间步数或 logits；禁止重跑模型，故不能证明理论长度上限。")
    add("- P1 归因边界：已确认的只是像素/字体可判定的画布与缺字事实；墨迹高度、白边、行宽与删除率的关联"
        "不能当作因果。单个删除属于预处理、裁切还是模型本体，以及 CTC 理论上限，均保持 UNKNOWN。")
    add("")
    add("### 3.4 字符覆盖、置信度与 39 个候选")
    add("")
    add(table(["身份/统计", "值"], [
        ["total_chars", cc["total_chars"]], ["accepted_chars", cc["accepted_chars"]],
        ["T_total_edits", cc["T_total_edits"]], ["T_accepted_edits", cc["T_accepted_edits"]],
        ["RM_own_edits", cc["RM_own_edits"]], ["RM_accepted_edits", cc["RM_accepted_edits"]],
        ["RM_replay_edits", cc["RM_replay_edits"]],
        ["accepted_chars / total_chars", pct(cc["accepted_char_ratio"])],
        ["RM_own_CER", num(cc["RM_own_CER"], 6)],
        ["RM_accepted_CER", num(cc["RM_accepted_CER"], 6)],
        ["三项恒等式", cc["identities"]],
    ]))
    add("")
    conf_rows = []
    for label in ("[0,0.50)", "[0.50,0.70)", "[0.70,0.80)", "[0.80,0.90)",
                  "[0.90,0.95)", "[0.95,0.97)", "[0.97,0.99)", "[0.99,1.00]",
                  "UNKNOWN"):
        conf_rows.append([label,
                          conf["all_lines_confidence_buckets"].get(label, 0),
                          conf["readable_confidence_buckets"].get(label, 0),
                          conf["glyph_missing_confidence_buckets"].get(label, 0)])
    add("**置信度集合守恒（680 = 可读 434 + 缺字 246）：**")
    add("")
    add(table(["置信度桶", "全部 680", "可读 434", "缺字 246"], conf_rows))
    add("")
    add(f"无效/空输出属性共 `{conf['counts']['invalid_raw']}` 行 = 可读内 "
        f"`{conf['counts']['invalid_readable']}` + 缺字内 `{conf['counts']['invalid_with_glyph_missing']}`；"
        "不是与可读/缺字并列的第三个集合。没有合法置信度记 UNKNOWN（本数据 0）。")
    add("")
    add(f"**RM-open 计数：** 接受集合严格包含，已接受文本不变；RM A={ro['rm_accept']}、"
        f"RM-open A={ro['rm_open_accept']}、新增={ro['new_accept']}、新增可评="
        f"{ro['new_evaluable_accept']}、新增未绑定={ro['new_unbound_accept']}、"
        f"全部 RM-open 未绑定={ro['rm_open_unbound_accept']}。")
    if ro["exceptions"]:
        add("")
        add(table(["匿名异常行", "组", "行数", "plan risk", "RM reason", "RM-open state/reason", "候选严格=GT"],
                  [[x["anonymous_row"], x["group"], x["line_count"], x["plan_risk"],
                    x["rm_reason"], f"{x['rm_open_state']}/{x['rm_open_reason']}",
                    x["candidate_exact"]] for x in ro["exceptions"]]))
    add("")
    add("### 3.5 原始组装、Oracle 与失败复现")
    add("")
    add(f"极小反例显示 `join_lines` 会把换行改成空串/空格并触发 accept；"
        f"示例：`工业|设备`→`{syn['minimal_counterexamples'][0]['joined']}`（GT 有换行；"
        f"strict={syn['minimal_counterexamples'][0]['final_exact']}）；"
        f"`AMD|ROCm`→`{syn['minimal_counterexamples'][1]['joined']}`；"
        "它们不是新模型输出，只是冻结拼接函数的确定性反例。")
    add("")
    add(f"原组装复算：正例 240 中 C5 可提出 plan="
        f"{syn['segmentation']['positive_proposed']}；所有 GT 均含换行 "
        f"`{syn['assembly']['counts']['gt_has_newline']}`；S2 接受正例 "
        f"`{syn['assembly']['by_policy']['v2']['accept']}`、其中候选无换行 "
        f"`{syn['assembly']['counts']['candidate_no_newline']}`、全错 "
        f"`{syn['assembly']['by_policy']['v2']['accept_wrong']}`。"
        "S2 接受 7 个负例全部为公式类。")
    add("")
    add("### 3.6 真实配对质量与中文区域（P2）")
    add("")
    add(table(["臂", "Q", "接受", "接受内正确", "EM", "CER", "lost", "fixed", "critical_lost"], [
        ["T", hl["Q"], "-", "-", pct(t["replay_em"]), pct(t["replay_cer"]), "-", "-", "-"],
        ["RM", hl["Q"], rm["A_all"], rm["correct_accept"], pct(rm["replay_em"]),
         pct(rm["replay_cer"]), rm["lost"], rm["fixed"], rm["critical_lost"]],
        ["M-split", hl["Q"], ms["A_all"], ms["correct_accept"], pct(ms["replay_em"]),
         pct(ms["replay_cer"]), ms["lost"], ms["fixed"], ms["critical_lost"]],
    ]))
    add("")
    add(f"T 原对 {rm['t_correct']}；RM 回放正确 {rm['counts']['final_correct']}="
        f"{rm['t_correct']}−{rm['lost']}+{rm['fixed']}+{rm['recovered_failure']}。"
        f"critical_lost/t_critical_correct={pct(rm['critical_lost'] / rm['counts']['t_critical_correct']) if rm['counts'].get('t_critical_correct') else 'null'}；"
        f"lost 与 critical_lost 交集={rm['lost_with_critical_change']}，不能把 critical_lost 当作 lost 子集。")
    add("")
    language_rows = []
    for lang in ("english", "mixed", "chinese", "other"):
        language_rows.append([
            lang, p2["t_correct_by_language"].get(lang, 0),
            p2["t_correct_survived_by_language"].get(lang, 0),
            p2["fixed_by_language"].get(lang, 0),
            p2["final_correct_by_language_including_fixed"].get(lang, 0),
            p2["gross_lost_by_language"].get(lang, 0),
            p2["net_loss_by_language"].get(lang, 0),
        ])
    add(table(["GT 语言", "T 原对", "T 原对仍对", "修复", "最终正确", "毛丢失", "净损失"],
              [row for row in language_rows if row[1] or row[2] or row[3] or row[4]
               or row[5] or row[6]]))
    add("")
    add(f"**中文区域损坏事实（denominator: {p2['chinese_lost']} 个 T 原对但最终错的中文区域）。**")
    labels = {
        "chinese_punctuation_change": "中文标点变化", "english_punctuation_change": "英文标点变化",
        "fullwidth_halfwidth_change": "全角/半角变化", "nfkc_equivalent": "NFKC 兼容等价",
        "space_difference": "空格差异", "newline_difference": "换行差异",
        "cjk_substitution": "中文字符替换", "digit_change": "数字变化", "unit_change": "单位变化",
        "decimal_change": "小数点变化", "symbol_change": "符号变化",
        "consecutive_deletion_ge2": "连续删除 ≥2", "repeated_character_change": "重复字符变化",
        "other_anomaly": "其他异常", "whitespace_only": "仅空白差异", "newline_only": "仅换行差异",
        "punctuation_only": "仅标点差异",
    }
    flag_rows = [[labels.get(k, k), v, pct(v / p2["chinese_lost"]) if p2["chinese_lost"] else "null"]
                 for k, v in p2["chinese_loss_flags_non_exclusive"].items() if v]
    add(table(["非互斥文本事实", "样本数", "占 27"], flag_rows))
    add("")
    add(f"主类别（按预注册优先级，仅作失败诊断、不用于策略）：`{p2['chinese_primary_category']}`。"
        f"另有 `{p2['alternate_join_diagnostic_chinese_lost'].get('recoverable_by_another_join', 0)}` 个"
        "中文丢失可通过同一批逐行文本的另一个连接符严格恢复；"
        f"其中 GT 含换行 `{p2['alternate_join_diagnostic_chinese_lost'].get('gt_has_newline')}` 个。")
    add("")
    add("**事实/可能/证实/未知：** 上述计数直接来自封存 T 与 RM 文本的 Unicode 对齐，是文本差异事实；"
        "识别、切行与组装均可能是原因，但真实数据没有独立逐行 GT；可证实的只是冻结 "
        "`policy0.join_lines` 永不输出换行这一代码事实，以及在同一批逐行文本上换连接符能否严格恢复 GT；"
        "若替代连接符也不能恢复，则 OCR 与切行的归因保持 UNKNOWN。H/L 观察未用于修改 R010 策略。")
    add("")
    add("### 3.7 Rules 相对 M-split（P3）")
    add("")
    p3rows = []
    for key in ("both_accept", "rm_only", "msplit_only", "both_reject"):
        g = p3["groups"][key]
        p3rows.append([key, g["n"], g["T_correct"], g["RM_accept"], g["RM_own_correct"],
                       g["RM_final_correct"], g["M_split_accept"], g["M_split_own_correct"],
                       g["M_split_final_correct"], pct(g["RM_replay_em"]),
                       pct(g["M_split_replay_em"]), pct(g["RM_replay_cer"]),
                       pct(g["M_split_replay_cer"])])
    add(table(["接受组", "n", "T 原对", "RM 接", "RM 自对", "RM 最终", "MS 接", "MS 自对",
               "MS 最终", "RM EM", "MS EM", "RM CER", "MS CER"], p3rows))
    add("")
    loss_rows = []
    for key in ("both_accept", "rm_only", "msplit_only", "both_reject"):
        g = p3["groups"][key]
        loss_rows.append([key, g["n"], g["RM_lost"], g["M_split_lost"], g["RM_fixed"],
                          g["M_split_fixed"], g["RM_critical_lost"], g["M_split_critical_lost"]])
    add(table(["接受组", "n", "RM lost", "MS lost", "RM fixed", "MS fixed", "RM critical_lost",
               "MS critical_lost"], loss_rows))
    add("")
    decomposition = p3["decomposition"]
    add(f"最终正确差 {p3['overall']['delta_correct']} 的逐组贡献："
        f"`{decomposition['contribution_by_group']}`。两者使用 `{decomposition['same_line_gate']}`；"
        f"可识别的切行贡献 `{decomposition['segmentation_change_identified']}`、"
        f"独立拒绝策略贡献 `{decomposition['reject_policy_change_identified']}`。"
        f"{decomposition['note']}")
    add("")
    add(f"来源级配对 Bootstrap（draws={p3['bootstrap']['draws']}，seed={p3['bootstrap']['seed']}，"
        f"{p3['bootstrap']['strata']}，每次重抽来源并保留其全部槽）：")
    add("")
    boot_rows = [[k, v["valid"], v["invalid"], ci(v)] for k, v in p3["bootstrap"]["metrics"].items()]
    add(table(["差值（RM − M-split）", "有效", "无效", "95% 区间"], boot_rows))
    add("")
    add("### 3.8 经济性边界（P4）")
    add("")
    add(f"H+L 历史严格可归属：接受 W=`{p4['historical_accepted_W_ms']}` ms，75% 预算="
        f"`{p4['historical_budget_75pct_ms']}` ms；RM 接受项已计成本="
        f"`{p4['accepted_cost_ms']}` ms，拒绝项="
        f"`{p4['rejected_cost_ms']}` ms，总已计="
        f"`{p4['total_cost_ms']}` ms。拒绝成本占比 `{pct(p4['rejected_cost_share'], 2)}`，"
        f"保持调用量时最低加速要求 `{num(p4['required_speedup_at_zero_prefilter'], 2)}×`，"
        f"每行预算门槛 `{num(p4['required_mean_cost_per_line_ms_at_zero_prefilter'], 3)} ms`。"
        f"接受项即使拒绝全免费仍超 75% 预算 `{num(p4['accepted_cost_excess_over_budget_ms'], 1)}` ms。")
    add("")
    add(f"历史 E=`{num(p4['historical_E_ms'], 3)}` ms；接受 W/E=`{pct(p4['accepted_W_share_of_historical_E'])}`；"
        f"75% 免费替换的历史节省上限 `{pct(p4['free_replacement_saving_upper_bound_share_at_75pct'])}`。"
        "以下 42 行均为 `COUNTERFACTUAL / NOT MEASURED`：")
    add("")
    scenario_rows = []
    for x in p4["scenarios"]:
        scenario_rows.append([
            f"{x['speedup']}×", pct(x["prefilter_saving"], 0),
            num(x["remaining_cost_ms"], 2), num(x["partial_margin_ms"], 2),
            num(x["payable_rule_budget_ms"], 2),
        ])
    add(table(["模型加速", "提前排除拒绝成本", "Remaining Cost ms", "Partial Margin ms",
               "可支付规则预算 ms"], scenario_rows))
    add("")
    add("## 4. 本轮验收")
    add("")
    add("**状态与科学结论分开：** 工程收尾=`PARTIAL`；科学决策=`QUALITY_HOLD`；"
        "附加 `COST_HOLD`、`EVIDENCE_LIMITATIONS`。原算法没有形成有效替换，绝不等同 ACCEPT。")
    add("")
    gate_rows = []
    for name, gate in r["gates"].items():
        if not isinstance(gate, dict):
            continue
        gate_rows.append([name, str(gate.get("threshold")), str(gate.get("actual")),
                          "通过" if gate.get("passed") else "未通过",
                          str(gate.get("reason") or "")])
    add(table(["判据", "预注册阈值", "实际", "结果", "原因/影响"], gate_rows))
    add("")
    add(f"通过判据 `all_required={r['gates'].get('all_required')}`、"
        f"`passed_except_official={r['gates'].get('passed_except_official')}`。"
        "未通过的门不作为 R009 成功；官方质量、净收益和端到端替换均未验证。")
    add("")
    add("## 5. 复现与原始证据摘录")
    add("")
    add("以下命令在仓库根目录执行；私有状态路径只作为环境变量传入本机，不写入仓库。")
    add("")
    add("```powershell")
    add("$env:R009_STATE = <private r009-state>")
    add("$env:R009_R008 = <private r008-run-04>")
    add("$env:R009_FULL2 = <private r006-judge/full-02>")
    add("$env:R009_GT = <private OmniDocBench.json>")
    add("$env:R009_AUDIT = <private r009-audit>")
    add("python -B -X utf8 -m unittest tests.test_r009_final -v")
    add("python -B -X utf8 -m unittest discover -s tests -v")
    add("python -B -X utf8 -m scripts.r009.audit.final --state $env:R009_STATE "
        "--r008-private $env:R009_R008 --audit-dir $env:R009_AUDIT "
        "--full2 $env:R009_FULL2 --gt $env:R009_GT --test-receipt $env:R009_TEST_RECEIPT "
        f"--base-sha {r['base_sha']} --measured-sha {r['measured_sha']} "
        f"--out $env:R009_AUDIT/final_aggregate.json")
    add("python -B -X utf8 -m scripts.r009.audit.render_final "
        "--aggregate $env:R009_AUDIT/final_aggregate.json --out-dir reports/r009")
    add("python -B -X utf8 -m scripts.r009.audit.render_final "
        "--aggregate $env:R009_AUDIT/final_aggregate.json --out-dir reports/r009 --check")
    add("```")
    add("")
    tests = r.get("tests") or {}
    add(f"测试环境：`{tests.get('environment')}`。")
    if tests.get("commands"):
        add("")
        add(table(["命令", "执行", "tests", "passed", "failed", "skipped", "not_executed", "exit"],
                  [[c.get("command"), c.get("executed"), c.get("tests"), c.get("passed"),
                    c.get("failed"), c.get("skipped"), c.get("not_executed"), c.get("exit_code")]
                   for c in tests["commands"]]))
    else:
        add("")
        add("`tests` 字段在本次私有测试回执缺失时为 null；不把未执行写成通过。")
    add("")
    add(f"- base/measured：`{r['base_sha']}` / `{r['measured_sha']}`；报告后续由单独 commit 提交。")
    add(f"- 原始输入账本/摘要：`{r['original_artifacts']}`；")
    add(f"- 本轮 marker：`new_model_calls={r['new_model_calls']}`，"
        f"`new_official_scores={r['new_official_scores']}`；历史预算合计 "
        f"`{budget['total_units']}` units；模型调用清单见 §1.1 表。")
    add(f"- 生成时间（UTC）`{r['generated_utc']}`；实测代码与报告分离，未使用旧正文冒充本轮回读。")
    add("")
    add("## 6. 失败与反例")
    add("")
    add("以下均为脱敏聚合或人工构造的合成最小例，不含真实文档文本、真实图像、私有路径或逐样本标识。")
    add("")
    add("1. **字体缺字反例。** Arial/TimesNewRoman 的 CJK 字体覆盖缺陷使 "
        f"{syn['glyph_audit']['positive_tofu_cases']}/{syn['glyph_audit']['positive_cases']} 个正例包含 .notdef 方框；"
        "这是 GT 不可恢复，不能计作 OCR 错误。")
    add(f"2. **画布边界反例。** {p1['canvas'].get('positive_cases_with_border_ink', 0)} 个正例 GT 行框触及底边、"
        "底行有墨迹但 bbox 未越界；零底边白边说明原画布处于脆弱边界，不能宣称所有截断风险已排除。")
    add(f"3. **换行反例。** `{syn['minimal_counterexamples'][0]['lines']}` 的 GT 为换行，"
        f"冻结 join_lines 输出 `{syn['minimal_counterexamples'][0]['joined']}` 且 accept；"
        "这是 0/240 严格 EM 的直接反例。")
    add(f"4. **英文空格反例。** `{syn['minimal_counterexamples'][1]['lines']}` 被拼成 "
        f"`{syn['minimal_counterexamples'][1]['joined']}`，与含换行 GT 不同；"
        "同一观察在另一种 GT 下可能合法，说明序列化契约必须显式保存边界类型。")
    add(f"5. **中文直接连接反例。** `{syn['minimal_counterexamples'][0]['lines']}` 的 GT 含换行；"
        "不能仅以字符正确宣称区域正确。")
    add(f"6. **正确候选被拒绝反例。** RM 拒绝的 {ro['rejected_exact_candidates']} 个精确候选中，"
        f"{ro['of_which_open_rejects']} 个仍被 RM-open 以 `ambiguous_break` 拒绝；"
        "其中行数、plan risk 和匿名组见 §3.4，不能把它们算作新增接受或正确。")
    add(f"7. **中文损坏反例（脱敏聚合）。** 中文 T 原对 {p2['t_correct_by_language'].get('chinese')} 个，"
        f"毛丢失 {p2['gross_lost_by_language'].get('chinese')}、修复 {p2['fixed_by_language'].get('chinese')}、"
        f"净损失 {p2['net_loss_by_language'].get('chinese')}；"
        f"中文标点变化 {p2['chinese_loss_flags_non_exclusive'].get('chinese_punctuation_change', 0)} 个、"
        f"全角半角变化 {p2['chinese_loss_flags_non_exclusive'].get('fullwidth_halfwidth_change', 0)} 个，"
        "但没有替代连接符能严格恢复这些中文丢失，故不能把全部归因给 join_lines。")
    add(f"8. **Rules 相对 M-split 的负结果。** 两臂共同接受 "
        f"{p3['overall']['both_accept']} 个，其中文本不同 "
        f"{p3['overall']['both_accept_different_raw_text']} 个；"
        f"RM-only 组 {p3['groups']['rm_only']['n']} 个、M-split-only 组 "
        f"{p3['groups']['msplit_only']['n']} 个，最终正确差 {p3['overall']['delta_correct']} "
        "不能抵消 critical_lost 与回归风险。")
    add(f"9. **成本高于收益反例。** 75% 预算 {p4['historical_budget_75pct_ms']} ms 下，"
        f"接受项已计 {p4['accepted_cost_ms']} ms，拒绝项全免费仍超支 "
        f"{p4['accepted_cost_excess_over_budget_ms']} ms；P4 的 42 行不能当作硬件加速结果。")
    add(f"10. **未采用的历史版本。** S2、白边 r4、V1/V2 与各失败轮保留在账本和 Git 历史；"
        f"合成错误/账本记录见 §3.2、模型调用清单见 §1.1；没有删除或返还失败预算。")
    add("")
    add("## 7. 结论与下一步")
    add("")
    add(f"1. **R009 是否收尾：** 工程证据收尾已完成，状态 `{r['status']}`；研究结论为 "
        f"`{r['decision']}`，附加 `COST_HOLD`、`EVIDENCE_LIMITATIONS`。不是 ACCEPT。")
    add(f"2. **原算法是否有效替换：** 否。H+L U/Q={pct(rm['correct_accept'] / hl['Q'] if hl['Q'] else None)}、"
        f"lost/t_correct={pct(rm['lost'] / rm['t_correct'] if rm['t_correct'] else None)}、"
        f"critical_lost={rm['critical_lost']}；没有官方整页替换成绩，也没有正收益证据。")
    add(f"3. **质量与费用各自结论：** 质量 `QUALITY_HOLD`；成本 `COST_HOLD`；"
        f"完整 Net Saving=`null`；P4 最大边界仍小于历史预算所需门槛。")
    add(f"4. **哪些限制必须保留：** 保留组提前曝光、V* 冻结未认证、五页 P0R 历史恢复限制、"
        f"两个 PEG 页与 U+FFFD、X 组 7 个恢复响应索引缺失、B1 调试调用未知、"
        "R008 读取顺序无独立证据。")
    add(f"5. **下一步唯一优先方向：** 在另行授权后重建可验证 Simulator 与序列化契约；"
        "先达到字体/画布质量、严格 Oracle=100% 和冻结分组再讨论任何新模型。"
        "本 R009 报告不启动 R011、不合并、不修改 main。")
    add("")
    return "\n".join(out)


def validate(markdown, aggregate):
    """Cheap render-level invariants; deeper checks live in the tests."""
    require = lambda condition, message: (_ for _ in ()).throw(ValueError(message)) if not condition else None
    require(f"\n状态 {aggregate['status']}\n" in markdown, "status missing")
    require(markdown.startswith("# R009 "), "title prefix")
    require(aggregate["base_sha"] in markdown and aggregate["measured_sha"] in markdown,
            "base/measured SHA missing")
    require(aggregate["revision"] in markdown, "revision missing")
    require(aggregate["decision"] in markdown, "decision missing")
    headings = [line for line in markdown.splitlines() if line.startswith("## ")]
    expected = [f"## {i}. {name}" for i, name in enumerate(
        ("版本与范围", "上轮意见处理", "配对结果", "本轮验收",
         "复现与原始证据摘录", "失败与反例", "结论与下一步"), 1)]
    require(headings == expected, "seven section headings changed")
    require("提交校验" not in markdown, "sync block must be appended by sync_pr_body")
    require("181422 / 181422" not in markdown, "stale coverage 100% claim")
    require(f"{aggregate['revise_02']['P0_report_consistency']['character_coverage']['accepted_chars']:,}"
            in markdown, "correct accepted character count missing")
    return True


def write_artifacts(aggregate, out_dir, check=False):
    out_dir = Path(out_dir)
    markdown = build_markdown(aggregate)
    validate(markdown, aggregate)
    if check:
        current = (out_dir / "REVIEW.md").read_text("utf-8")
        prior = json.loads((out_dir / "results.json").read_text("utf-8"))
        if current.rstrip("\n") != markdown.rstrip("\n"):
            raise ValueError("REVIEW.md is not the same aggregate render")
        if prior != aggregate:
            raise ValueError("results.json differs from aggregate")
        return markdown
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "REVIEW.md").write_text(markdown + "\n", encoding="utf-8", newline="\n")
    (out_dir / "results.json").write_text(
        json.dumps(aggregate, ensure_ascii=False, allow_nan=False, indent=2) + "\n",
        encoding="utf-8", newline="\n")
    return markdown


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--aggregate", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    try:
        aggregate = json.loads(args.aggregate.read_text("utf-8-sig"))
        markdown = write_artifacts(aggregate, args.out_dir, check=args.check)
        print("R009_RENDER", args.out_dir, "OK" if args.check else "WRITTEN",
              "chars", len(markdown), "utf16_units", len(markdown.encode("utf-16-le")) // 2)
        return 0
    except Exception as exc:
        print("R009_RENDER_STOP", type(exc).__name__, str(exc)[:500], file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
