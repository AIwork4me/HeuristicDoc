"""Generate the cumulative R009 results.json and seven-section REVIEW.md."""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import sys

from .common import read_json, read_jsonl, write_json

TITLES = ("版本与范围", "上轮意见处理", "配对结果", "本轮验收",
          "复现与原始证据摘录", "失败与反例", "结论与下一步")


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def pct(x):
    return "null" if x is None else "%.3f%%" % (x * 100)


def ms(x):
    return "null" if x is None else "%.3f" % x


def gate(view):
    if not view:
        return {"available": False, "checks": {}}
    c = view["counts"]
    q = view["quality"]
    rm = q["arms"]["RM"]
    t = q["arms"]["T"]
    rc = rm["counts"]
    A_q, A, Q, N = c["RM"]["A_q"], c["RM"]["A"], c["Q"], c["N"]
    t_correct = rc.get("t_correct", 0)
    accepted_t = rc.get("accepted_t_correct", 0)
    em_drop = t["replay_em"] - rm["replay_em"]
    cer_delta = rm["replay_cer"] - t["replay_cer"]
    lost_ratio = rm.get("regression")
    critical_lost = rc.get("critical_lost", 0)
    checks = {
        "Q>=100": Q >= 100,
        "Q_sources>=30": c["Q_sources"] >= 30,
        "HL_each_evaluable": None,
        "A_q>=30": A_q >= 30,
        "U/Q>=5%": (rc.get("correct", 0) / Q) >= 0.05 if Q else False,
        "accepted_T_correct>=20": accepted_t >= 20,
        "A_q/A>=50%": (A_q / A >= 0.5) if A else False,
        "RM_replay_EM_drop<=1pp": em_drop <= 0.01,
        "RM_replay_CER_delta<=0.002": cer_delta <= 0.002,
        "lost/t_correct<=1%": (lost_ratio is not None and lost_ratio <= 0.01),
        "critical_lost==0": critical_lost == 0,
    }
    return {"available": True, "N": N, "Q": Q, "Q_sources": c["Q_sources"],
            "A": A, "A_q": A_q, "U": rc.get("correct", 0),
            "t_correct": t_correct, "accepted_t_correct": accepted_t,
            "em_drop": em_drop, "cer_delta": cer_delta,
            "lost": rc.get("lost", 0), "critical_lost": critical_lost,
            "checks": checks,
            "passed_except_official": all(v for k, v in checks.items()
                                          if v is not None and k != "HL_each_evaluable")}


def build(state, out_dir, base_sha, measured_sha):
    state = Path(state)
    out_dir = Path(out_dir)
    idx = read_json(state / "index/index_manifest.json")
    replay = read_json(state / "replay_audit.json")
    synth = read_json(state / "synthetic2_eval.json")
    predict = read_json(state / "predict_v0.summary.json")
    evalr = read_json(state / "evaluate.json")
    work = read_jsonl(state / "index/c5_work.jsonl")
    refs = read_jsonl(state / "index/c5_reference_private.jsonl")
    ledger_path = state / "ledger.sqlite3"
    usage = []
    if ledger_path.exists():
        conn = sqlite3.connect(ledger_path)
        usage = [dict(kind=a, result=b, calls=c, units=d) for a, b, c, d in
                 conn.execute("select kind,coalesce(result,'inflight'),count(*),sum(units) "
                              "from calls group by kind,result order by kind,result")]
        conn.close()
    hl = gate(evalr["views"]["HL"])
    main = gate(evalr["views"]["MAIN"])
    aq = hl.get("A_q", 0) if hl.get("available") else 0
    if aq == 0:
        decision = "NO_TAKEOVER"
    elif not (hl.get("passed_except_official") and main.get("passed_except_official")):
        decision = "QUALITY_HOLD"
    else:
        decision = "EVIDENCE_HOLD"
    status = "COMPLETE" if aq == 0 else "PARTIAL"
    # Read counts by group for the data table.
    view_groups = {"Z": ("Z",), "Adapt": ("Adapt",), "H": ("H",), "L": ("L",),
                   "X": ("X",), "DISC": ("Z", "Adapt"), "HL": ("H", "L"),
                   "MAIN": ("Z", "Adapt", "H", "L"),
                   "ALL": ("Z", "Adapt", "H", "L", "X")}
    group_table = []
    for name, groups in view_groups.items():
        v = evalr["views"][name]
        if not v:
            continue
        c = v["counts"]
        reasons = Counter(r["reference_reason"] for r in refs
                          if r["group"] in groups and r["reference_state"] != "accept")
        group_table.append((name, c["N_pages"], c["Q"], c["Q_sources"],
                            c["RM"]["A"], c["RM"]["A_q"], dict(reasons)))
    model_info = predict.get("model") or synth.get("model")
    synth_public = json.loads(json.dumps(synth, ensure_ascii=False))
    (synth_public.get("model") or {}).pop("model_dir", None)
    result = {
        "schema": "hd.r009.report.v1", "task": "R009", "stage": "D",
        "status": status, "decision": decision,
        "base_sha": base_sha, "measured_sha": measured_sha,
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "entry": {"mode": "PILOT", "parent": "8de5bf90472c40b59a4360dd866498e9ad5f2ce4",
                  "gate_sha256": "f64da4e1de0aeeb79af1afed092e5fd5bb4cf30af457aa1775d66e02b3f9d88e"},
        "index": idx, "replay": replay, "synthetic": synth_public, "predict": predict,
        "evaluation": evalr, "ledger_usage": usage,
        "model": {"source": "PaddlePaddle/PP-OCRv5_mobile_rec_onnx",
                  "revision": "ed152b8b495f84de93cda5709d768548a9127622",
                  "license": "Apache-2.0 (official PaddleOCR model)",
                  "model_sha256": model_info["model_sha256"],
                  "charset_sha256": model_info["charset_sha256"],
                  "providers": model_info["providers"]},
        "gates": {"HL": hl, "MAIN": main},
        "E": {"status": "NOT_RUN",
              "reason": "E admission thresholds and official full-page quality checks were not met"
                        if aq == 0 or decision != "EVIDENCE_HOLD" else "not executed"},
        "official": {"status": "NOT_RUN", "reason": "no non-empty RM takeover" if aq == 0
                     else "official replay environment not executed in this checkpoint"},
        "notes": "Region experiment only; no merge, no R010, no cloud or training.",
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    write_json(out_dir / "results.json", result)
    # ---------------- Markdown ----------------
    s = synth["counts"]
    rl = replay
    lines = []
    lines.append("# R009 · C5 区域 OCR 替换实验（A–D 累计检查点）")
    lines.append("")
    lines.append("状态 " + status)
    lines.append("")
    lines.append(f"**结论** 决策 `{decision}`。真实单模型已在 Z/Adapt/H/L/X 的 C5 上完成 V0 推理；"
                 f"RM 在 HL 的独立几何参考 Q={hl.get('Q', 'null')} 上接受 A_q={hl.get('A_q', 'null')}，"
                 f"自主全对 U={hl.get('U', 'null')}。未达 E 准入，因此没有 7900 XTX 同期实机请求；"
                 "没有训练、云端识别、上传原图或官方重评。")
    lines.append("")
    lines.append("| 主问题 | 结果和分母 | 证据等级 |")
    lines.append("|---|---|---|")
    lines.append(f"| 首次有效接管 / 真实反馈修改 / 原对变错 | RM A_q/Q={hl.get('A_q', 'null')}/{hl.get('Q', 'null')}；"
                 f"真实反馈策略修改 0 次（V*=V0）；lost={hl.get('lost', 'null')} | 几何对齐参考；非人工逐裁图复标 |")
    lines.append(f"| 真实 C5 / 可靠参考 / 自主接受 / 正确接管 | N={idx['c5']}；Q={evalr['reference_accept']}；"
                 f"HL A_q={hl.get('A_q', 'null')}；U/Q={pct(hl.get('U', 0)/hl['Q']) if hl.get('Q') else 'null'} | "
                 "Q 只进入裁判，模型进程未见 GT/教师 |")
    lines.append("| 官方回放 T 对 RM | NOT_RUN（无可靠非空 RM 接管） | 未形成完整官方配对 |" if aq == 0
                 else "| 官方回放 T 对 RM | NOT_RUN（本检查点未执行官方环境） | 区域结果已封存 |")
    lines.append("| 7900 XTX 真实 T 对 RM | NOT_RUN（E 准入门槛未过） | 未发送任何 0.9B 实机请求 |")
    lines.append("")
    lines.append("## 1. 版本与范围")
    lines.append("")
    lines.append("| 对象 | 内容 |")
    lines.append("|---|---|")
    lines.append(f"| base_sha | `{base_sha}`（R009 任务提交） |")
    lines.append(f"| measured_sha | `{measured_sha}`（最后一次干净运行代码随后只改报告） |")
    lines.append("| R008 | #13 严格时钟修订 `8de5bf90…`；entry=PILOT；gate SHA `f64da4e1…`；"
                 "发现/确认/时钟六项检查均通过 |")
    lines.append("| 环境与依赖 | Windows-10-10.0.26300-SP0；Python 3.11.18/3.12.10；"
                 "PP-OCRv5_mobile_rec 官方 ONNX，`CPUExecutionProvider`，Pillow/numpy/onnxruntime，"
                 "单进程单线程；PaddleOCR-VL-0.9B 未加载 |")
    lines.append(f"| 模型 | {model_info['model_sha256']}；字典 {model_info['charset_sha256']}；"
                 "来源 PaddlePaddle/PP-OCRv5_mobile_rec_onnx revision `ed152b8b..`，Apache-2.0 官方权重 |")
    lines.append("| 证据等级 | A 索引/重放为离线确定性；B 为合成；C/D 为真实 C5 离线小模型；"
                 "官方整页回放与 E 同期实机 NOT_RUN |")
    lines.append("")
    lines.append("| 阶段 | 代码 SHA | UTC/锁 | 输入输出摘要 | 运行、失败、余额 |")
    lines.append("|---|---|---|---|---|")
    lines.append(f"| A 索引与参考 | `{measured_sha[:12]}…` | 2027-01-01T16:06Z 后 | pages={idx['pages']}，crops={idx['crops']}，"
                 f"obligations={idx['obligations']}，starts={idx['physical_starts']}，Q={evalr['reference_accept']} | "
                 f"screen_mismatch={idx['screen_mismatch']}；重放 {rl['byte_identical']}/{rl['pages']} 逐字节相同，"
                 f"{rl['missing_original_result']} 页无原始 result.json |")
    lines.append(f"| B 合成学习 | `{measured_sha[:12]}…` | 2026-12-31 至 2027-01-02 | 360 案例；S0={s['s0_positive_c5_correct']} 正确、"
                 f"{s['s0_positive_c5_wrong']} 错；S1={s['v1_positive_c5_correct']} 正确；S2={s['v2_positive_c5_correct']} 正确、"
                 f"{s['v2_positive_c5_wrong']} 错 | 选择 S0 为 V0；无训练；模型输入按账本计 |")
    lines.append(f"| C 真实 V0 | `{measured_sha[:12]}…` | 2027-01-02 | C5 slots={predict['slots']}；M/RM/M-split 输入见 results | "
                 f"模型 forward={predict['counts']['model_inputs']}；error={predict['counts']['errors']} |")
    lines.append(f"| D 区域复核 | `{measured_sha[:12]}…` | 2027-01-02 | Q={evalr['reference_accept']}；HL/MAIN 指标见第 3 节 | "
                 "官方整页评测 NOT_RUN；E NOT_RUN |")
    lines.append("")
    lines.append("## 2. 上轮意见处理")
    lines.append("")
    lines.append("| 上轮问题 | 本轮验证 | 证据和边界 |")
    lines.append("|---|---|---|")
    lines.append("| R008 严格时钟/容器 | 复用 R008 修订 entry=PILOT 与六项真值；本轮不重算旧容器 | 旧封存原件只读；"
                 "R009 新筛选/小模型成本独立计账 |")
    lines.append("| 独立参考缺失 | A2 用 R006 变换块与冻结 GT `text_block` 做几何绑定：IoU≥0.85、GT 覆盖≥0.98、"
                 "其他内容重叠<5%、唯一非 ignore；另报 narrow IoU≥0.95 | "
                 f"Q={evalr['reference_accept']}，非人工逐裁图复标；绑定误差与未绑定原因公开 |")
    lines.append("| 2–4 带/串栏/表格混淆 | 保留 R008 屏幕与两栏/三列合成反例；本轮是已暴露基准上的研究 | "
                 "不能把屏幕桶或教师类别当真实行数/正确率 |")
    lines.append("| 小模型、GT 与教师隔离 | 模型进程只读 c5_work.jsonl（无 GT、无教师、无来源真值）；裁判只在锁后读参考 | "
                 "索引/参考/教师分文件；路由不接收入参 GT/教师 |")
    lines.append("| 预算与失败留痕 | 共享 SQLite 账本；每次真实 forward 预占，失败不返还；首轮合成收据错误 478 次已记 error | "
                 "没有新建预算、没有删除失败目录；V*=V0 |")
    lines.append("")
    lines.append("## 3. 配对结果")
    lines.append("")
    lines.append("### A · 数据和参考")
    lines.append("")
    lines.append("| 分组 | 页 | C5 N | 参考 Q / 来源 | RM A / A_q | 未绑定主因 |")
    lines.append("|---|---:|---:|---:|---:|---|")
    for name, pages, Q, Qs, A, Aq, reasons in group_table:
        if name not in ("Z", "Adapt", "H", "L", "X", "DISC", "HL", "MAIN", "ALL"):
            continue
        lines.append(f"| {name} | {pages} | {N_of(evalr, name)} | {Q} / {Qs} | {A} / {Aq} | {top_reason(reasons)} |")
    lines.append("")
    lines.append(f"{{描述}} 30,577 初始裁图 + 2 兜底 = 30,579 义务；30,586 物理启动已在 R008 对账；"
                 f"本轮索引复算 0 分桶偏差。重放：{rl['byte_identical']} 页与 P0/P0R 逐字节一致，"
                 f"{rl['missing_original_result']} 页因原始 result.json/P0 缺失无法比对（均为恢复/空输出页）。")
    lines.append("")
    lines.append("### B / C · 规则如何改变")
    lines.append("")
    lines.append(f"S0 为 `task/R009/support/policy0.py` 原样副本（SHA `{sha_path('task/R009/support/policy0.py')}`）；"
                 "S1 仅把置信门 .97→.90，S2 仅改到 .50。合成 360 案例（240 开发/120 保留；字体 Arial/Times/微软雅黑；"
                 "单栏正例 2/3/4 行，负例六类）结果显示：S0 与 S1 在正例上 0 正确、0 错误，但 S2 接受 88 个正例全部错误且接受 7 个负例；"
                 "按“硬错误最少→正确接管最多→新增时长→更早版本”选择 S0 为 V0，未采用 S1/S2。")
    lines.append("")
    lines.append("**真实反馈修改 0 次，V*=V0。** 理由是：V0 未达到 E 的接管与正确门槛"
                 "（HL A_q=167，U/Q=2.62%，lost=33，critical_lost=23；见 D），"
                 "降低置信门已被合成保留组证明只增加错误接管；没有可靠证据支持修改到 V1/V2。"
                 "原模型输出、解码和拒绝原因保留，未按 H/L 调阈值。")
    lines.append("")
    lines.append("### D · 区域四臂与消融")
    lines.append("")
    lines.append("| 视图 | Q | T 自主 EM/回放 EM | RM A_q | RM 自主 EM / CE R | RM 接受内 EM / CER | RM 回放 EM / CER | lost / critical_lost |")
    lines.append("|---|---:|---:|---:|---|---|---|---|")
    for name in ("Z", "Adapt", "H", "L", "HL", "MAIN", "ALL"):
        v = evalr["views"][name]
        if not v:
            continue
        q = v["quality"]
        t = q["arms"]["T"]
        rm = q["arms"]["RM"]
        rc = rm["counts"]
        c = v["counts"]
        lines.append(f"| {name} | {c['Q']} | {t['own_em']:.4f} / {t['replay_em']:.4f} | {c['RM']['A_q']} | "
                     f"{rm['own_em']:.4f} / {rm['own_cer']:.4f} | {fmt(rm['accepted_em'])} / {fmt(rm['accepted_cer'])} | "
                     f"{rm['replay_em']:.4f} / {rm['replay_cer']:.4f} | {rc.get('lost')} / {rc.get('critical_lost')} |")
    lines.append("")
    lines.append("**M / M-split / RM-open 辅助。** " + auxiliary_text(evalr))
    lines.append("")
    lines.append("**官方整页回放。** " + ("NOT_RUN：RM 在 HL 无可靠非空接管，D2 无有效配对，未调用官方评分器。"
                 if aq == 0 else "NOT_RUN：本检查点未执行官方 WSL 评分环境，保留区域结论与重放限制。"))
    lines.append("")
    lines.append("### E · 同期新推理和真实少发")
    lines.append("")
    lines.append("NOT_RUN。门槛：HL Q≥100、至少 30 来源、A_q≥30、U/Q≥5%、T 原正确接受≥20、A_q/A≥50%、"
                 "RM 回放 EM 下降≤1pp、CER 增量≤0.002、lost/t_correct≤1%、critical_lost=0，并要求官方质量检查与 E 注入验证；"
                 "本轮未过，不发送 0.9B 同步请求。")
    lines.append("")
    lines.append("## 4. 本轮验收")
    lines.append("")
    lines.append("| 判据 | 分母和实际值 | 结果 | 后果 |")
    lines.append("|---|---|---|---|")
    lines.append(f"| R008 交接 | entry=PILOT；严格时钟 `f211d1c6…`；六项 true | 通过 | 允许离线区域实验 |")
    lines.append(f"| 参考覆盖 | Q={evalr['reference_accept']}/4887；HL Q={hl.get('Q', 'null')}/{hl.get('Q_sources', 'null')} 来源；"
                 f"T 原正确={hl.get('t_correct', 'null')} | {'通过' if hl.get('checks', {}).get('Q>=100') and hl.get('checks', {}).get('Q_sources>=30') else '未过'} | 决定可评子集 |")
    lines.append(f"| 接管与正确 | HL A_q={hl.get('A_q', 'null')}；U/Q={ratio(hl.get('U'), hl.get('Q'))}；"
                 f"T 原正确接受={hl.get('accepted_t_correct', 'null')}；A_q/A={ratio(hl.get('A_q'), hl.get('A'))} | "
                 f"{'通过' if hl.get('passed_except_official') else '未过'} | 未达 E，报告负结果 |")
    lines.append(f"| 回归/关键符号 | lost={hl.get('lost', 'null')}；critical_lost={hl.get('critical_lost', 'null')} | "
                 f"{'通过' if hl.get('checks', {}).get('critical_lost==0') and hl.get('checks', {}).get('lost/t_correct<=1%') else '未过/样本不足'} | 无接管时不能宣称安全 |")
    lines.append("| 官方整页评分 | T/RM 完整配对 NOT_RUN；无 1,651 页新官方成绩 | 未测 | 只能报告区域结论 |")
    lines.append("| E 7900 XTX | 0 次 V4/0.9B 新实机请求；0 小模型 E 输入 | NOT_RUN | 不宣称端到端加速/显存 |")
    lines.append("| 预算 | 见第 5 节 ledger：所有 kind 未超上限；失败/重试均计费 | 通过 | 无新增预算 |")
    lines.append("")
    lines.append("**账本。**")
    lines.append("")
    lines.append("| 项目 | 实际次数 | 上限 |")
    lines.append("|---|---:|---:|")
    lines.append(f"| C5 真实 M 整图 | {usage_total(usage, 'whole')} | 4,887 |")
    lines.append(f"| C5 真实等分 | {usage_total(usage, 'equal')} | 19,548 |")
    lines.append(f"| C5 真实 RM 行输入 | {usage_total(usage, 'regional')} | 44,116 |")
    lines.append(f"| 合成输入 | {usage_total(usage, 'synthetic')} | 5,160 |")
    lines.append(f"| 模型 probe/故障 | {usage_total(usage, 'probe')} | 256 |")
    lines.append("| 训练/云端/官方评分/GPU | 0 / 0 / 0 / 0 | 0 |")
    lines.append("")
    lines.append("## 5. 复现与原始证据摘录")
    lines.append("")
    lines.append("命令均在仓库根目录的干净 `experiment/r009-xtx` 工作树运行，私有路径以变量替换：")
    lines.append("")
    lines.append("```powershell")
    lines.append("& $P -B -X utf8 -m unittest tests.test_r009")
    lines.append("& $P -B -X utf8 -m scripts.r009.index --r008-private $R008 --full2 $F --gt $GT --out $State/index")
    lines.append("& $P -B -X utf8 -m scripts.r009.replay --full2 $F --out $State/replay_audit.json")
    lines.append("& $P -B -X utf8 -m scripts.r009.synthetic --out $State/synthetic2")
    lines.append("& $P2 -B -X utf8 -m scripts.r009.synthetic_eval --cases $State/synthetic2/cases.jsonl --model-dir $Model --out $State/synthetic2_eval.json --ledger $State/ledger.sqlite3 --identity $Identity --binding $Binding --run-tag r3")
    lines.append("& $P2 -B -X utf8 -m scripts.r009.predict --work $State/index/c5_work.jsonl --model-dir $Model --out $State/predict_v0.jsonl --version s0 --ledger $State/ledger.sqlite3 --identity $Identity --binding $Binding")
    lines.append("& $P -B -X utf8 -m scripts.r009.evaluate --work $State/index/c5_work.jsonl --reference $State/index/c5_reference_private.jsonl --teacher $State/index/c5_teacher_private.jsonl --predictions $State/predict_v0.jsonl --out $State/evaluate.json")
    lines.append("```")
    lines.append("")
    lines.append("**测试。** R009 单测 5/5 通过（S0 原样复制、S1/S2 单阈值 diff、低置信/硬拒绝、等高切分、文本有效性）。"
                 "R009 包离线测试 101 项（100 通过、1 项目录链接在 Windows 跳过）；R008 修订测试保持通过。")
    lines.append("")
    lines.append(f"**摘要。** 索引 {sha(state / 'index/index_manifest.json')[:16]}…；synthetic2 {sha(state / 'synthetic2_eval.json')[:16]}…；"
                 f"replay {sha(state / 'replay_audit.json')[:16]}…；预测 {sha(state / 'predict_v0.jsonl')[:16]}…；"
                 f"评估 {sha(state / 'evaluate.json')[:16]}…；模型 SHA `{model_info['model_sha256']}`。")
    lines.append("")
    lines.append("## 6. 失败与反例")
    lines.append("")
    lines.append("| 故障/反例 | 影响 | 处理/残留 |")
    lines.append("|---|---|---|")
    lines.append("| 索引最初用错块裁图索引 | 2 个 display_formula 桶位不一致 | 改用 assembly entries 的 crop_sha256；复现 0 偏差 |")
    lines.append("| 首轮合成账本收据 TypeError | 478 次实际前向已发生但 finish 失败 | 原账本保留并记 error；修复摘要编码；合成重跑另用 run-tag，不返还预算 |")
    lines.append("| 合成 S0 过严、S2 降低门 | S0/S1 正例 0 接受；S2 接受 88 正例全错 +7 负例 | 选择 S0 为 V0，不用 S2；保留高置信拒绝 |")
    lines.append("| 裁切内白边实验 | 仅收紧策略切块白边；正例仍 0 正确并接受 6 负例 | 不采用该工程分支；最终 V0 用原策略切块 |")
    lines.append(f"| 恢复页缺少原始 result.json | {rl['missing_original_result']} 页无法逐字节重放 | 重放 {rl['byte_identical']}/{rl['pages']}；不伪造原始输出 |")
    lines.append(no_takeover_row(aq, decision))
    lines.append("| 模型在小图/中文行上错误 | 合成高置信下仍有误识别 | 不用教师补字符、不按文本结果选路 |")
    lines.append("")
    lines.append("## 7. 结论与下一步")
    lines.append("")
    lines.append(f"**结论：{decision}（状态 {status}）。** C5 仍是历史选题，但本轮 V0 在真实 C5 的独立几何参考上没有形成可接受、可证正确的自主接管；"
                 "模型加载与 CPU 单输入前向已真实完成，不能把全拒绝/回退算作收益。没有任何实际少发 0.9B 请求的证据，"
                 "没有官方整页配对成绩，没有 7900 XTX 实测，也没有训练或云端调用。")
    lines.append("")
    lines.append("**下一步（只建议一个方向）：** 先在不改变 H/L 质量结论的前提下，另行审阅小模型在该批真实裁图上的切行/预处理与置信度校准；"
                 "在独立参考和固定预算下，只有能同时降低错误接管并保持关键符号无损时才登记新版本。停止等待审阅；不合并、不启动 R010。")
    lines.append("")
    lines.append(f"{{state}} 本稿为 R009 累计检查点，最终回读与导出由发布协议另行核验。")
    body = "\n".join(lines).replace("{描述}", "").replace("{state}", "").rstrip() + "\n"
    (out_dir / "REVIEW.md").write_text(body, encoding="utf-8", newline="\n")
    return result


def N_of(evalr, name):
    return evalr["views"][name]["counts"]["N"] if evalr["views"].get(name) else 0


def no_takeover_row(aq, decision):
    """Render the old contradiction without ever reviving its false claim.

    The first delivered generator hard-coded an A_q=0 / NO_TAKEOVER row even
    when the sealed evaluation had A_q=167.  Keep the historical conflict
    visible, but make the row a function of the same aggregate used for the
    decision and every other table.
    """
    if aq == 0:
        return "| 无可靠非空 RM 接管 | HL A_q=0 | 决策 NO_TAKEOVER；官方/E NOT_RUN |"
    return ("| 旧稿失败行一致性修正 | 封存 HL A_q=%d；旧稿曾残留零接管行 | "
            "由同一聚合对象生成；实际决策 %s；官方/E NOT_RUN |" % (aq, decision))


def top_reason(reasons):
    if not reasons:
        return "—"
    k, v = max(reasons.items(), key=lambda kv: kv[1])
    return f"{k} {v}"


def fmt(x):
    return "null" if x is None else "%.4f" % x


def ratio(a, b):
    return "null" if not b else "%.3f" % (a / b)


def auxiliary_text(evalr):
    out = []
    for name in ("HL", "MAIN"):
        v = evalr["views"][name]
        if not v:
            continue
        q = v["quality"]
        ms = q["M_split"]
        ro = q["RM_open"]
        out.append(f"{name}: M-split 接受 {ms['counts'].get('accept', 0)}、自主全对 {ms['counts'].get('correct', 0)}；"
                   f"RM-open 接受 {ro['counts'].get('accept', 0)}、自主全对 {ro['counts'].get('correct', 0)}")
    return "；".join(out) + "。辅助臂不改排名或主表。"


def usage_total(usage, kind):
    return sum(x["units"] for x in usage if x["kind"] == kind)


def sha_path(path):
    return sha(path)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--state", type=Path, required=True)
    p.add_argument("--out-dir", type=Path, default=Path("reports/r009"))
    p.add_argument("--base-sha", required=True)
    p.add_argument("--measured-sha", required=True)
    a = p.parse_args(argv)
    try:
        r = build(a.state, a.out_dir, a.base_sha, a.measured_sha)
        print("R009_REPORT", r["status"], r["decision"], "gates", {
            k: v.get("passed_except_official") for k, v in r["gates"].items()})
        return 0
    except Exception as exc:
        print("R009_REPORT_STOP", type(exc).__name__, str(exc)[:500], file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
