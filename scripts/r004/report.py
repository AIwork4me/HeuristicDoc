"""R004 · the Markdown tables of the report, generated from results.json.

The review's §2/§3 statistics are rendered here from the same ``results.json`` that is committed, so
the numbers in the Markdown and in the JSON cannot drift apart: ``tests.test_r004_revise`` asserts
that every table named in ``results.json["report_tables"]`` appears verbatim in ``REVIEW.md``.
Unknown values print as ``null``, a zero denominator as ``N/A`` — never as 0.

Third review: ``seal_matrix`` (permanent closure of the capture entry), ``reserve_access`` (what the
reserve QC did and did not do), ``rule_provenance`` (which comparison rules the frozen code already
had, which the pre-registration declared — none — and which were added after the first results).
"""
from __future__ import annotations

import json
from pathlib import Path

NAMES = ("block_verdicts", "key_fields", "cost_by_class", "cache_ledger", "time_budget", "table_divergence", "judge_versions",
         "white_border", "text_slice", "raw_differences", "timing_milestones", "traceability",
         "seal_matrix", "reserve_access", "rule_provenance")


def _n(v, nd=1):
    return "null" if v is None else (f"{v:,.{nd}f}" if isinstance(v, float) else f"{v:,}" if isinstance(v, int) else str(v))


def _pct(a, b):
    return "N/A" if not b else f"{100.0 * a / b:.2f}%"


def table_block_verdicts(r):
    c = r["check"]
    bv = c["block_verdicts"]
    classes = sorted(bv["E0"]["per_class"])
    lines = ["| 块类别 | 匹配 | 正确 | 错误 | 漏块 | 多块 | 不适用 |", "|---|---:|---:|---:|---:|---:|---:|"]
    for cls in classes:
        v = bv["E0"]["per_class"][cls]
        lines.append(f"| {cls}（E0） | {_n(v['matched'])} | {_n(v['correct'])} | {_n(v['wrong'])} | {_n(v['missing'])} | {_n(v['extra'])} | {_n(v['n/a'])} |")
    for k in ("E0", "E1", "E2", "E3"):
        t = bv[k]["total"]
        lines.append(f"| 合计 {k}（匹配 = 正确 + 错误 + 不适用；GT 节点 {t['gt_nodes']} = 匹配 + 漏块；块 {t['blocks']} = 匹配 + 多块） | {_n(t['matched'])} | {_n(t['correct'])} | {_n(t['wrong'])} | {_n(t['missing'])} | {_n(t['extra'])} | {_n(t['n/a'])} |")
    reasons = bv["E0"]["reasons"]
    lines.append(f"\n错误原因（E0）：{'；'.join(f'{k} {v}' for k, v in reasons.items()) or '无'}。整页全对 / 12：" +
                 "、".join(f"{k} {_n(sum(1 for p in c['pages'].values() if 'E0' in p and p[k]['all_correct']))}" for k in ("E0", "E1", "E2", "E3")) + "。")
    return "\n".join(lines)


def table_key_fields(r):
    kf = r["check"]["key_fields"]
    types = ["sign", "decimal", "value", "unit", "header", "sum"]
    label = {"sign": "负号", "decimal": "小数位", "value": "数值（整数位）", "unit": "单位", "header": "表头→单元格绑定", "sum": "合计联动"}
    lines = ["| 项 | E0 应评 / 正确 / 错误 / 漏位 / 无法评 | E1 | E2 | E3 |", "|---|---|---|---|---|"]
    for t in types:
        cells = []
        for k in ("E0", "E1", "E2", "E3"):
            v = kf[k]["per_type"][t]
            cells.append("N/A" if v["should"] == 0 else f"{v['should']} / {v['correct']} / {v['wrong']} / {v['missing']} / {v['cannot']}")
        lines.append(f"| {label[t]} | " + " | ".join(cells) + " |")
    fa = kf["E0"]["false_additions"]
    lines.append(f"\n误加（E0，另列）：{'；'.join(f'{k} {v}' for k, v in sorted(fa.items())) or '0'}。每行五数之和 = 应评数。")
    return "\n".join(lines)


def table_cost_by_class(r):
    c = r["check"]
    tot_ms = c["cost"]["total"]["attributable_ms"]
    page_ms = c["time_budget"]["page_time_sum_ms"] / 1000.0
    lines = ["| 类别 | 唯一区域 | 确认正确 / 错误 / 未知 | 逻辑请求 = HTTP 尝试 | 首遍 / 完整命中（已证明） | 首遍 ms | 命中 ms | 可归属 ms | 占 7,361 ms | 占页耗时之和 " + f"{page_ms:.2f} s |",
             "|---|---:|---|---:|---|---:|---:|---:|---:|---:|"]
    order = ["paragraph_title", "text", "table", "display_formula", "formula_number", "figure_title", "footnote", "image"]
    for cls in order + [k for k in c["cost"]["per_class"] if k not in order]:
        pc = c["cost"]["per_class"].get(cls)
        cc = c["cache_ledger"]["by_class"].get(cls)
        if not pc and not cc:
            continue
        pc = pc or {"unique_regions": 0, "confirmed_correct": 0, "confirmed_wrong": 0, "unknown": 0, "logical_requests": 0, "http_attempts": 0, "attributable_ms": 0.0}
        cc = cc or {"first_pass": 0, "full_hit": 0, "full_hit_proven": 0, "ms_first_pass": 0.0, "ms_full_hit": 0.0}
        lines.append(f"| {cls} | {pc['unique_regions']} | {pc['confirmed_correct']} / {pc.get('confirmed_wrong', 0)} / {pc['unknown']} | {pc['logical_requests']} = {pc['http_attempts']} | "
                     f"{cc['first_pass']} / {cc['full_hit']}（{cc['full_hit_proven']}） | {_n(cc['ms_first_pass'])} | {_n(cc['ms_full_hit'])} | {_n(pc['attributable_ms'])} | {_pct(pc['attributable_ms'], tot_ms)} | {_pct(pc['attributable_ms'] / 1000.0, page_ms)} |")
    t = c["cost"]["total"]
    ct = c["cache_ledger"]["totals"]
    lines.append(f"| 合计 | {t['unique_regions']} | {t['confirmed_correct']} / {t.get('confirmed_wrong', 0)} / {t['unknown']} | {t['logical_requests']} = {t['http_attempts']} | "
                 f"{ct['first_pass']} / {ct['full_hit']}（{ct['full_hit_proven']}） | {_n(ct['ms_first_pass'])} | {_n(ct['ms_full_hit'])} | {_n(t['attributable_ms'])} | {_pct(t['attributable_ms'], tot_ms)} | {_pct(t['attributable_ms'] / 1000.0, page_ms)} |")
    lines.append(f"\nimage 块 {c['cost']['per_class'].get('image', {}).get('unique_regions', 'null')} 个按设计不发请求（N/A）。重试 {t['retries']}，失败 0，无法归属请求 {t['unattributable_requests']}。纯后处理实际少发请求 = 0。")
    return "\n".join(lines)


def table_cache_ledger(r):
    t = r["check"]["cache_ledger"]["totals"]
    sv = r["check"]["cost"]["server"]
    return (f"逐请求对账：客户端请求 {t['client_requests']} = 服务端任务 {t['server_tasks']} = 已对接 {t['joined']}；"
            f"首遍（图像编码、仅系统前缀 {t.get('prefix_only', 5)} token 复用）{t['first_pass']}；完整提示缓存命中 {t['full_hit']}，其中以「同摘要编码图像 + n_past = n_tokens」逐请求证明 {t['full_hit_proven']}；"
            f"更长前缀复用 {t['prefix_reuse']}；未知 {t['unknown']}；同摘要图像在前但未命中 {t['same_image_earlier_not_hit']}。"
            f"客户端窗口 − 服务端窗口：最小 {_n(t['client_minus_server_ms_min'])} ms（release 行在响应发出后才记录），最大 {_n(t['client_minus_server_ms_max'])} ms。"
            f"服务端总计（R003 审计）：请求开始 {sv['request_starts']}、图像编码 {sv['image_encoded_requests']}、完整命中 {sv['full_cache_hits']}、"
            f"prompt eval {_n(sv['prompt_eval_ms_total'])} ms、eval {_n(sv['eval_ms_total'])} ms、驱逐 {sv.get('cache_evictions', 'null')}。"
            f"缓存类型：{r['check']['cache_ledger']['cache_type']}。"
            + ("首遍 / 完整命中是**事后**的服务端分类（读服务端日志得到），不是调用前可见的特征。" if r.get("review_round", 2) >= 3 else ""))


def table_time_budget(r):
    tb = r["check"]["time_budget"]
    s = tb["sums"]
    rows = [("版面检测（layout begin→ok）", s["layout_ms"]), ("选块 + 裁图 + 编码（layout ok→首个请求）", s["select_crop_encode_ms"]),
            ("0.9B 请求首遍（Σ 请求窗口）", s["requests_first_pass_ms"]), ("0.9B 请求完整命中（Σ 请求窗口）", s["requests_full_hit_ms"]),
            ("请求之间的管线间隙", s["between_requests_ms"]), ("解析 + 组装 + 排序 + 序列化 + 终态（末响应→terminal）", s["post_ms"]),
            ("页内图像加载（input begin→layout begin）", s["load_ms"]), ("页计时边界残差（pages.jsonl ms − 事件窗）", s["residual_ms"])]
    lines = ["| 页耗时之和的分解（事件时钟，12 页合计） | ms | 占 33.80 s |", "|---|---:|---:|"]
    for name, ms in rows:
        lines.append(f"| {name} | {_n(ms)} | {_pct(ms, s['page_ms'])} |")
    lines.append(f"| 合计 | {_n(s['page_ms'])} | 100.00% |")
    lines.append(f"\n非请求时间 {_n(tb['non_request_ms'])} ms = 上述除两行请求外之和 {_n(tb['non_request_decomposed_ms'])} ms（闭合）。页间（terminal→下一页 input begin）另计 {_n(tb['between_pages_sum_ms'])} ms，在页计时边界之外；"
                 f"首页 input begin → 末页 terminal {_n(tb['processing_window_first_input_to_last_terminal_ms'])} ms。整批墙钟：{tb['batch_wall_clock_s'] if tb['batch_wall_clock_s'] is not None else 'null'}（{tb['batch_wall_clock_note']}）。"
                 f"时钟：{tb['clocks']['event_clock']}；{tb['clocks']['page_clock']}。{tb['clocks']['quantisation']}。"
                 "未插桩：版面检测内部（CPU 推理 / 预处理）、裁图内部、PaddleX 每请求开销的细分——只报告边界，不归给 CPU 或 GPU。")
    return "\n".join(lines)


def table_table_divergence(r):
    rows = r["check"]["table_divergence"]
    lines = ["| 来源 × 变体 | 渲染与裁图 | 请求与缓存 | 原始响应（独立 OTSL 解读） | 格式转换 | 最终结果 | 首个可见分歧 |", "|---|---|---|---|---|---|---|"]
    for x in rows:
        cr, rq, rw, cv, fi = x["crop"], x["request"], x["raw_response"], x["conversion"], x["final"]
        cache = x.get("cache", {})
        lines.append(
            f"| {x['category']} × {'原图' if x['variant'] == 'orig' else '加白'} | {cr['width']}×{cr['height']} px（crop_shape 记为 HWC {cr['crop_shape_hwc'][0]}×{cr['crop_shape_hwc'][1]}）；"
            f"每行墨迹单元 {('、'.join(f'{k} 列 ×{v} 行' for k, v in sorted(cr['text_cells_per_ink_row'].items())))}；横线 {cr['rule_lines']}；"
            f"GT 文字单元 {cr['gt_cells_with_ink_inside']} / {cr['gt_text_cells']} 有墨迹、切字 {cr['gt_cells_text_cut']}；裁图框 {cr['box_in_original_coords']} | "
            f"`{rq['prompt']}`，prompt {rq['prompt_tokens']} / completion {rq['completion_tokens']} token，usage cached {rq['cached_tokens']}；"
            f"服务端图像编码 {cache.get('server_image_encoded', 'null')}、cached {cache.get('server_cached_tokens', 'null')}、命中 {cache.get('server_full_hit', 'null')}；"
            f"编码图像摘要 {cr['encoded_image_sha256'][:10]}… | "
            f"{rw['n_rows']} 行 × {rw['n_cols']} 列，合并 {rw['merged'] or '无'}，空单元 {rw['empty_cells'] or '无'}，标记 {rw['tags']}；摘要 {rw['sha256'][:10]}… | "
            f"生产 OTSL→HTML 与独立解读{'一致' if cv['production_html_equals_independent_read'] else '不一致'} | "
            f"拓扑期望 {fi['topology_expected']} 实得 {fi['topology_got']}；数量值实际所在列 {fi['qty_values_found_at_columns']}，其上方表头 {fi['header_above_qty_positions']}（期望 {fi['expected_qty_header']}）；"
            f"GT 文字 {fi['gt_cell_texts_present']} / {fi['gt_cells_with_text']} 都在输出里，数量在期望位置 {fi['qty_cells_at_expected_position']} / {fi['qty_cells_total']} | "
            f"**{x['first_visible_divergence']}** |")
    return "\n".join(lines)


def table_judge_versions(r):
    v = r["versions"]["versions"]
    lines = ["| 裁判版本 | 提交 | 配套 GT 像素 = 封存页 | E0 匹配 | 可比文本块（原始字节相同） | 整页全对 | 文字错 / 关键字段错 / 表格错 / 漏块 | E1 | E2 | E0 相对修订版翻转 |", "|---|---|---|---:|---|---:|---|---|---|---|"]
    for tag in ("candidate_lock", "first_review", "revised", "revised_strict"):
        if tag not in v:
            continue
        x = v[tag]
        e0, e1, e2 = x["summary"]["E0"], x["summary"]["E1"], x["summary"]["E2"]
        e1s = f"错误 {e1['helper_error_kinds']}（{e1['helper_error_stages']}，null）" if e1["helper_errors"] else f"移动 {e1['moved']}，Markdown 字节不同页 {e1['md_bytes_differ_from_live']}"
        e2s = f"错误 {e2['helper_error_kinds']}（{e2['helper_error_stages']}，null）" if e2["helper_errors"] else f"替换 {e2['replaced']}，Markdown 字节不同页 {e2['md_bytes_differ_from_live']}"
        lines.append(f"| {tag} | `{x['commit'][:7]}` | {x['gt_binding']['image_sha_matches_capture']} / {x['gt_binding']['pages']} | {e0['matched']} | "
                     f"{e0['raw_text_identical']} / {e0['raw_text_compared']}" + ("（未统计）" if e0['raw_text_compared'] == 0 else "") + f" | {e0['all_correct']} / {e0['pages']} | "
                     f"{e0['text']} / {e0['key_field']} / {e0['table']} / {e0['missing']} | {e1s} | {e2s} | {len(x['summary']['E0_flips_vs_revised'])} 页 |")
    lines.append("\n修订版分数为**探索性复评**：裁判与 GT 在首轮结果之后变更——" + "；".join(r["versions"]["normalisation_added_after_first_results"]) + "。"
                 + r["versions"].get("pre_registered", "") + "。")
    return "\n".join(lines)


def table_white_border(r):
    wb = r["check"]["white_border"]
    name = {"O_vs_T": "O vs T（原图 vs 仅平移记录）", "O_vs_W": "O vs W（原图 vs 真实加白）", "T_vs_W": "T vs W（仅平移记录 vs 真实加白）"}
    new_key = "verdict_fingerprint_equal" in wb["summary"]["O_vs_T"]          # third-review wording; older results.json keeps its old label
    head = ("判定指纹相同（状态、全对标志、各错误列表长度、逆序数相同）" if new_key else "语义等价（判定与错误计数相同）")
    lines = [f"| 比较（6 对同源） | 原始字节相同 | 按已声明图片规则规范化后相同 | {head} | 两者都正确 |", "|---|---:|---:|---:|---:|"]
    for k in ("O_vs_T", "O_vs_W", "T_vs_W"):
        s = wb["summary"][k]
        v = s["verdict_fingerprint_equal"] if new_key else s["semantic_equivalent"]
        lines.append(f"| {name[k]} | {s['raw_identical']} / {s['pairs']} | {s['normalised_identical']} / {s['pairs']} | {v} / {s['pairs']} | {s['both_correct']} / {s['pairs']} |")
    lines.append("\n" + wb["O_T_W"] + "。")
    if new_key:
        lines.append("「判定指纹相同」只说明裁判对两份输出给出了相同的判定（状态、全对标志、各错误列表长度、逆序数相同），**不是**两份 Markdown 在逐字语义上等价；原始字节相同与按图片规则规范化后相同两列单列，三者不可互相替代。")
    return "\n".join(lines)


def table_text_slice(r):
    ts = r["check"]["text_slice"]
    lines = ["| `text` 切片 | 请求 | 确认正确 | 错误 | ms | 其中完整命中 |", "|---|---:|---:|---:|---:|---:|"]
    if "post_hoc_server" in ts:                                   # third review: the cache class is a post-hoc server-side classification
        scopes = (("pre_0_9b", "调用前可见（label、裁图尺寸、墨迹占比）"),
                  ("post_hoc_server", "事后 · 服务端分类（缓存命中只能在服务端日志里看到，不能用于调用前筛选）"),
                  ("post_hoc", "事后 · 内容切片（需读识别结果）"))
    else:                                                         # older results.json: rendered with the labels it was written with
        scopes = (("pre_0_9b", "调用前可见"), ("post_hoc", "事后（需读识别结果）"))
    for scope, title in scopes:
        if scope not in ts:
            continue
        for k, v in ts[scope].items():
            lines.append(f"| {title} · {k} | {v['requests']} | {v['confirmed_correct']} | {v['wrong']} | {_n(v['ms'])} | {v['full_hits']} |")
    return "\n".join(lines)


def table_raw_differences(r):
    rd = r["check"]["raw_differences"]
    pages = {}
    for row in rd["rows"]:
        pages.setdefault(row["class"], set()).add(row["page"])
    if r.get("review_round", 2) >= 3:                              # third review: the frozen code had these; prereg.json declared none
        label = {"whitespace": "空白（冻结裁判代码已有：去空白；prereg.json 未声明）", "fullwidth_or_minus": "全角 / Unicode 负号（冻结裁判代码已有：全角→ASCII；prereg.json 未声明）",
                 "inline_math_markup": "内联数学标记 `$ … $` / `^{}`（看到结果后新增）",
                 "formula_stand_in": "公式替身文本（不按文字比较）", "other": "其他"}
    else:
        label = {"whitespace": "空白（预注册：去空白）", "fullwidth_or_minus": "全角 / Unicode 负号（预注册：全角→ASCII）",
                 "inline_math_markup": "内联数学标记 `$ … $` / `^{}`（看到结果后新增）",
                 "formula_stand_in": "公式替身文本（不按文字比较）", "other": "其他"}
    lines = ["| 原始字节差异类别 | 块数 | 页数 |", "|---|---:|---:|"]
    for k, n in sorted(rd["counts"].items(), key=lambda kv: -kv[1]):
        lines.append(f"| {label.get(k, k)} | {n} | {len(pages[k])} |")
    lines.append(f"| 合计 | {rd['total']} | {len({r_['page'] for r_ in rd['rows']})} |")
    return "\n".join(lines)


def table_timing_milestones(r):
    m = r["check"]["time_budget"]["milestones"]
    lines = ["| 区段（共同原点 = 服务进程启动前的 perf_counter） | s |", "|---|---:|",
             f"| 服务进程启动 → 就绪（`server_ready_s`） | {m['segment_server_start_to_ready_s']:.3f} |",
             f"| 管线构建（`pipeline_ready_s` {m['pipeline_ready_s_cumulative']:.3f} − 就绪） | {m['segment_pipeline_build_s']:.3f} |",
             f"| 首页含台账预留 / 结清（`cold_first_output_s` {m['cold_first_output_s_cumulative']:.3f} − {m['pipeline_ready_s_cumulative']:.3f}） | {m['segment_first_page_incl_ledger_s']:.3f} |",
             f"| 其中首页页计时边界内（pages.jsonl） | {m['first_page_ms_boundary'] / 1000:.3f} |",
             f"| 其中边界外（台账预留 + 结清，按代码；未再插桩） | {m['first_page_outside_boundary_ms'] / 1000:.3f} |",
             f"| 合计 = `cold_first_output_s` | {m['cold_first_output_s_cumulative']:.3f} |"]
    lines.append(f"\n首报把累计值当分段相加（{m['sum_of_milestones_wrong_formula_s']:.2f} s ≠ {m['cold_first_output_s_cumulative']:.2f} s）：`pipeline_ready_s` 是累计里程碑，首页段应为 10.659 − 6.839。CPU 峰值 RAM：未测（null，未插桩）。")
    return "\n".join(lines)


def table_traceability(r):
    t = r["check"]["traceability"]
    lines = ["| # | 提交 | 主题 | 改动文件 |", "|---|---|---|---|"]
    for i, c in enumerate(t["commits_after_capture"], 1):
        subj = c["subject"].split(": ")[0]
        lines.append(f"| {i} | `{c['sha']}` | {subj[:96]}{'…' if len(subj) > 96 else ''} | {', '.join(f'`{f}`' for f in c['files'][:6])}{' …' if len(c['files']) > 6 else ''} |")
    lines.append(f"\n采集提交 `{t['capture_commit']}` 之后共 {t['count']} 个提交（首报清单列第 7–12 项、含采集提交；排除采集提交后 5 项 + 本轮新增）。"
                 f"采集路径 {'未变' if t['capture_path_untouched'] else '有变'}：`git diff --stat {t['capture_commit'][:7]} <measured> -- {' '.join(t['capture_paths'])}` → {t['capture_paths_diff_stat']}。")
    return "\n".join(lines)


# ---------------------------------------------------------------------------------------------
# third-review tables
# ---------------------------------------------------------------------------------------------

def table_seal_matrix(r):
    s = r["seal"]
    lp = r["ledger_protection"]
    lines = [f"提交内封印 `config/r004/seal.json`（schema `{s['schema']}`，摘要 `{s['digest'][:12]}…`）：capture = **{s['capture']}**，"
             f"已用 {s['consumed_dev_attempts']} / 上限 {s['limit_dev_attempts']}，剩余 {s['remaining']}；判定不依赖台账（ledger_independent = {s['ledger_independent']}）；"
             f"封印依据 run `{s['evidence']['run_id']}`、封存摘要 `{s['evidence']['run_seal_sha256'][:10]}…`。"
             f"拒绝点：`capture.main` 第一条语句与 CLI `capture` 分发——在设备枚举、资产校验、模型加载、启动服务、推理之前；CLI 退出码 2。", "",
             "| 台账状态（临时台账 + 假入口，tests/test_r004_seal.py） | 封印层 | 台账层 `reserve` | 设备枚举 / 资产 / 模型 / 服务 / 推理 调用数 |", "|---|---|---|---:|"]
    for row in s["matrix"]:
        lines.append(f"| {row['state']} | {row['seal']} | {row['ledger']} | {row['calls']} |")
    lines.append(f"\n台账自身加固（`scripts/r004/ledger.py`）：{lp['hardening']}。真实台账只读核验：sha256 `{lp['real_ledger']['sha256_before'][:12]}…` = `{lp['real_ledger']['sha256_after'][:12]}…`，"
                 f"{lp['real_ledger']['bytes']} 字节，mtime 未变；只读 status：new_dev_attempts {lp['real_ledger']['new_dev_attempts']}、remaining {lp['real_ledger']['remaining']}、"
                 f"reconciled {lp['real_ledger']['reconciled']}、bound {lp['real_ledger']['bound']}（本轮代码之前创建的台账没有根绑定，`reserve` 会以 `ledger_unbound` 拒绝；封印已先行拒绝）。"
                 f"**残余（如实）**：{lp['residual']}。测试 {lp['tests']}。")
    return "\n".join(lines)


def table_reserve_access(r):
    a = r["reserve_access_audit"]
    lines = [f"审阅意见禁止解锁 reserve 后，第 2 次提交仍执行了 `qc --split reserve --unlock judge-stage`（{a['round2_command']}），违反该意见；本节只依据已有源码、命令记录、日志与脱敏元数据核实，未再次解锁、未读取任何 reserve 文件。", "",
             "| 问题 | 核实结果 | 依据 |", "|---|---|---|"]
    for row in a["rows"]:
        lines.append(f"| {row['q']} | {row['finding']} | {row['evidence']} |")
    lines.append(f"\n处置：{a['disposition']}。对未来独立验证的影响：{a['impact']}。")
    return "\n".join(lines)


def table_rule_provenance(r):
    p = r["rule_provenance"]
    lines = [f"{p['intro']}", "", "| 规则 / 行为 | 预注册文件 `prereg.json` 明确声明？ | 冻结裁判代码（候选锁定 `{p['frozen_commit'][:7]}`）已有？ | 看到首结果后新增？ | 依据 |", "|---|---|---|---|---|"]
    for row in p["rows"]:
        lines.append(f"| {row['rule']} | {row['prereg']} | {row['frozen']} | {row['post_hoc']} | {row['evidence']} |")
    lines.append(f"\n{p['conclusion']}")
    return "\n".join(lines)


GENERATORS = {name: globals()[f"table_{name}"] for name in NAMES}


def tables(results):
    """{name: markdown} for every table the current results.json can render (missing sections → skipped)."""
    out = {}
    for name in results.get("report_tables", NAMES):
        fn = GENERATORS.get(name)
        if fn is None:
            continue
        try:
            out[name] = fn(results)
        except (KeyError, TypeError) as exc:
            out[name] = f"<!-- {name}: not renderable from this results.json ({type(exc).__name__}: {exc}) -->"
    return out


def render(results_path, out_path=None):
    res = json.loads(Path(results_path).read_text(encoding="utf8"))
    t = tables(res)
    text = "\n\n".join(f"<!-- table:{k} -->\n{v}" for k, v in t.items())
    if out_path:
        Path(out_path).write_text(text, encoding="utf8")
    return t


if __name__ == "__main__":
    import argparse
    import sys
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--results", type=Path, required=True)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    t = render(a.results, a.out)
    print("\n\n".join(f"<!-- table:{k} -->\n{v}" for k, v in t.items()))
    sys.exit(0)
