"""Render results.json and the seven-section REVIEW.md from one aggregate."""
from __future__ import annotations

import argparse
from decimal import Decimal
import json
from pathlib import Path
import sys


SECTIONS = ("版本与范围", "上轮意见处理", "配对结果", "本轮验收",
            "复现与原始证据摘录", "失败与反例", "结论与下一步")
VIEW_ORDER = ("Z", "Adapt", "H", "L", "HL", "DISC", "MAIN", "X", "ALL")
ARM_ORDER = ("T", "R", "M", "RM", "M_split", "RM_open")


def pct(value, digits=3):
    return "null" if value is None else f"{100 * value:.{digits}f}%"


def num(value, digits=4):
    return "null" if value is None else f"{value:.{digits}f}"


def scientific(value):
    if value is None:
        return "null"
    return f"{value:.3e}"


def table(headers, rows):
    def cell(value):
        if value is None:
            return "null"
        if isinstance(value, bool):
            return "是" if value else "否"
        return str(value).replace("|", "\\|").replace("\n", "<br>")

    out = ["| " + " | ".join(headers) + " |",
           "|" + "|".join("---" for _ in headers) + "|"]
    for row in rows:
        out.append("| " + " | ".join(cell(v) for v in row) + " |")
    return "\n".join(out)


def arm_map(view):
    return {a["arm"]: a for a in view["arms"]}


def ci_str(value, as_pct=False):
    if not value or value.get("ci95") is None:
        return "null"
    lo, hi = value["ci95"]
    return f"[{pct(lo, 2)}, {pct(hi, 2)}]" if as_pct else f"[{lo:.6g}, {hi:.6g}]"


def short(code):
    return code.split("（")[0].strip()[:12]


def build_markdown(r):
    out = []
    add = out.append
    synth = r["synthetic"]
    real = r["real"]
    econ = r["economics"]
    facts = r["forensics"]
    ocr = r["ocr_implementation"]
    versions = r["versions"]
    hl = real["views"]["HL"]
    hla = arm_map(hl)
    rm, t = hla["RM"], hla["T"]
    hl_ref = real["reference"]["groups"]["HL"]
    sync = ""
    add("# R009 · C5 Regional OCR Substitution – Root Cause Analysis and Evidence Revision")
    add("")
    add(f"状态 {r['status']}")
    add("")
    add(f"**决策 `{r['decision']}`。** 本稿为 R009 第 1 次返修（R009-REVISE-01），"
        "保留原 A–D 数据与全部失败，新增独立只读审计。新增模型调用为 0，新增官方评分为 0；"
        "未合并、未启动 E、未启动 R010。")
    add("")
    add("### Executive Summary")
    add("")
    add("1. **最重要发现。** 旧稿第 6 节的 `HL A_q=0 / NO_TAKEOVER` 是 `report.py` 的硬编码残留"
        "（2f4483a 引入，17b4fb8 未修），不是旧批次结果；封存数据一致为 "
        "`A=319、A_q=167、U=37、T原对=403、lost=33、critical_lost=23、QUALITY_HOLD`。"
        "更深层问题是 Simulator/GT、组装与真实小模型质量，而不是字典或 CTC 的一票否决错误。")
    add("2. **R009 失败的主因。** 合成侧即使逐行识别完美，原拼接也把 240 个正例的换行全部删掉，"
        "严格区域 EM 只能是 `0/240`（CER 1.933%）；88 个 S2 错误正例中 43 个是实际渲染为缺字方框的"
        "坏 GT、45 个是可读图上的识别错误，88/88 又都缺少换行。真实侧 V0 在 H+L 接受 167 个可评区域"
        "仅 37 个全对、33 个原对变错；主瓶颈是行识别/可读性和接受规则，真实接管的 GT 中仅 3 个含换行，"
        "换行 bug 不能解释 130 个错误接受。")
    add("3. **88 个合成正例调查。** 开发 62（2 行 30、3 行 32，0 个 4 行）、保留 26（全部 4 行）；"
        "字体 MicrosoftYaHei 45、TimesNewRoman 25、Arial 18。逐例最早失败："
        "**A 43（合成图缺字/GT 无效）、E 45（模型识别错误）**，其他类别 0，合计 88。"
        "重叠因素：G 换行丢失 88、H S2 低阈值接受 88、I 多因素 88。7 个负例接受全部为公式/上下标类。")
    add(f"4. **真实首次迁移。** Z：A=125、A_q=68、U=11，U/Q=**{pct(11/526)}**，"
        f"A_q/Q={pct(68/526)}；H+L：A=319、A_q=167、U=37，U/Q=**{pct(37/1413)}**，"
        f"A_q/Q={pct(167/1413)}，接受内 EM={pct(37/167)}。")
    add("5. **真实反馈修改次数。** 0 次（实际最终输出仍为 V0/s0，未运行 V1/V2）。"
        "V0 操作代码 `2175f07` 在质量揭示前锁定；但 V* 没有独立清单、只读锁或日志，"
        "冻结时序未认证；保留组在 V0 冻结前被多次打开。")
    add(f"6. **新增正确与损坏。** H+L：T 原对 403，`final_correct=403-33+6+0=376`；"
        f"fixed=6、recovered_failure=0、lost=33、critical_lost=23；"
        f"lost/t_correct={pct(33/403)}，critical_lost/t_critical_correct={pct(23/582)}，"
        "交集为 13，不能写成 23/33。")
    add("7. **小模型实现是否正确。** 未发现会独立导致全错的 BGR、归一化、字典索引、blank、"
        "ASCII space、Softmax 概率、CTC 去重或置信度缺陷；但预处理确认为**非官方等价**"
        "（PIL BILINEAR/ceil 对 cv2 INTER_LINEAR/floor，且自设 2048 宽度上限）。"
        "47 个运行错误全部是 M-split 预处理超宽，不是前向失败，其中 19 个属于 Q、14 个属于 H+L Q。")
    add("8. **Rules 相对 M-split 的价值。** 合成 M-split 质量 NOT_RUN；真实 H+L 上 M-split 为"
        " 211 接受/43 正确，RM 为 167/37；二者同时正确仅 32，M-split-only 11、RM-only 5。"
        "M-split 多 6 个正确，但也多 14 个 lost、3 个 critical_lost；未显示 Rules 有质量或安全增量价值。")
    add("9. **是否存在正收益空间。** 没有已证实际收益。H+L 接受集合历史可归属时间仅 50.984 s；"
        "全部目标 RM 行前向已测 289.147 s，即使按 100% 实现，仅扣模型前向的部分差额也为 "
        "-238.163 s，且尚未扣 CPU 筛选、切行、组装、回退。完整 Net Saving 因计缺失为 null。"
        "无新官方整页成绩、无 E 实机、无净收益主张。")
    add("10. **下一轮唯一优先建议。** 先重建 Simulator/GT/行界组装协议（字形覆盖、split 与 2/3/4 行正交、"
        "冻结行真值与严格换行 GT、Oracle 100% 门），在此之前不做任何新模型实验、不调阈值。"
        "这是证据可靠性前置，不声称直接提高真实 C5 准确率；R010 未创建。")
    add("")
    add("## 1. 版本与范围")
    add("")
    add(table(["对象", "内容"], [
        ["任务 / 状态", "R009 / R009-REVISE-01；`PARTIAL`；决策 `QUALITY_HOLD`"],
        ["base_sha", f"`{r['base_sha']}`（R009 任务提交；匹配原任务基线）"],
        ["measured_sha（本轮）", f"`{r['measured_sha']}`（本次审计代码提交；报告随后单独提交）"],
        ["原实验版本", f"task base `{versions['original_task_base']}`；head "
                       f"`{versions['original_experiment_head']}`；旧稿 claimed measured "
                       f"`{versions['original_measured_claim']}`"],
        ["原报告摘要", f"results.json SHA-256 `{versions['original_results_sha256']}`；"
                       f"REVIEW.md (UTF-8 LF, rstrip) `{versions['original_review_sha256_normalized']}`"],
        ["R008 父版本", f"`{versions['r008_parent']}`；entry=PILOT；gate "
                        f"`{versions['gate_sha256']}`；strict clock `{versions['strict_clock_sha256']}`"],
        ["模型与字典", f"ONNX `{versions['original_model_sha256']}`；字典 "
                       f"`{versions['original_charset_sha256']}`；配置 "
                       f"`{versions['original_config_sha256']}`；官方 revision `{versions['model_revision']}`"],
        ["环境", "Windows；AMD Radeon RX 7900 XTX（本轮未使用）；PP-OCRv5_mobile_rec "
                 "官方 ONNX 仅在 CPUExecutionProvider、单进程单线程历史运行；本轮零前向"],
        ["本轮新增调用", "模型推理 0；PaddleOCR-VL-1.8 / PP-DocLayoutV4 调用 0；官方评分 0；训练 0"],
        ["范围", "独立只读审计、离线原裁判复算、原生组装回放调查；不改变冻结产物、账本、task、PR #13 或任务 PR"],
    ]))
    add("")
    add("### 1.1 阶段时序与首次质量揭示（UTC）")
    add("")
    stage_rows = []
    for s in r["timeline"]["stages"]:
        stage_rows.append([s["stage"], short(s["code"]), s["window_utc"], s["output"],
                           s["quality_reveal_utc"]])
    add(table(["阶段", "代码前缀", "真实执行/记录时间窗", "输出摘要", "首次质量揭示"], stage_rows))
    add("")
    add("**B 时间为何看起来早于部分派工/交接记录。** 派工提交 `38d5561` 的本地时间为 "
        "2027-01-02 00:10:25 (+08) = 16:10:25Z，工作分支 16:10:42Z，首笔 R009 代码 16:16:39Z，"
        "首版 B 语料 16:23:50Z。author/committer、UTC、本地时间和文件 mtime 均不支持旧稿的"
        "“2026-12-31”；该日期只来自旧报告生成器的硬编码文字。")
    add("")
    add("**为什么多个阶段共用 measured SHA。** 旧 `report.py` 只有一个全局 `measured_sha` 参数，"
        "把它原样印在 A–D 四行；这不是 Git 事实。实际管线至少经过：index=`2d0a03c` → "
        "replay/r2=`3c6744b` → r3/S2=`60e28e7` → r4 白边=`f755572` → 最终 V0 预测=`2175f07` → "
        "评估启动 HEAD=`2f4483a` → 报告=`17b4fb8`。17b4fb8 直到质量写入后 17:06:40Z 才提交，"
        "只改报告脚本，不能称为 A–D 测量快照。")
    add("")
    add("**冻结与揭示。** V0 有明确提交：`2175f07` 16:29:12Z，首个最终真实调用 16:29:17Z，"
        "而最早质量读取约 17:05:38Z，故 V0 操作版本确实在 H/L 质量可见前锁定。"
        "V* 没有任何独立清单、摘要绑定、私有只读锁、标签或进程日志；最早“V*=V0”文字是 "
        "16:32:28Z 的报告模板，17b4fb8 又在 H/L 质量可见后改写了理由，故 **V* 时序未认证**。"
        "实际最终输出仍为 V0 不等于 V* 冻结被认证；不能以 H/L 未达标倒推“此前决定不修改”。"
        "最终 `evaluate.py` 启动时 HEAD 为 `2f4483a`，一次读入全部 4,887 行并循环九个视图，"
        "只在 17:06:18.516Z 写一次结果；没有 C 要求的 Z、Adapt 分阶段独立质量产物。")
    add("")

    add("## 2. 上轮意见处理")
    add("")
    add("### 主审意见逐项处理")
    add("")
    process_rows = [
        ["P0.1 接管矛盾", "对照旧 PR 主表、第 6 节、evaluate.json、report.py 两个版本和 Git 引入点",
         "数据一致：A=319/A_q=167/U=37/lost=33/critical_lost=23，QUALITY_HOLD；矛盾行是生成器硬编码",
         "旧 results.json 与 evaluate.json；2f4483a/17b4fb8 report.py；§3.9", "已解决（生成器修正）",
         "历史 PR 正文仍留旧错行，保留在 Git 历史"],
        ["P0.2 实验时序", "Git author/committer、日志/文件创建时间、逐调用槽位、V0/V* 锁搜索",
         "B 不早于派工；旧 measured_sha 错误；V0 已于质量前锁定；V* 无独立证据；质量一次全开",
         "逐阶段表 §1.1；timeline 审计；r009-audit 文件", "部分认证",
         "无进程级文件访问审计或可信外部时间戳；V* 不可补锁"],
        ["P0.3 合成使用", "360 例逐例核对 split、行数、字体、屏幕、S2 接受、三次运行和 3,386 次账本",
         "240 正/120 负；开发组无 4 行、保留组全为 4 行；S2 88=62+26；保留组被多次打开；白边 r4 是额外试验",
         "§3.2、§3.8；cases/eval/log/ledger 哈希", "未合规",
         "保留组不再可作为未触碰泛化证据"],
        ["P1.1 Oracle Recognition", "用 GT 逐行文本、虚拟行框、置信度 1.0 调 policy0.decide/quality",
         "240/240 严格 EM 失败；CER=480/24,829=1.933%；reject=0；240 个关键投影因换行失败",
         "§3.3；minimal counterexamples §6", "已复算",
         "该 Oracle 只检验文本/拼接口径，不替代真实视觉识别"],
        ["P1.2 Segmentation Audit", "合成保存的 plan/GT 行框、图像切行、六类负例；真实同槽计划",
         "正例 230 plan，230 行数正确且含完整 GT、切穿 GT 行界 0；raw IoU≥0.8=0 是行带留白定义所致；"
         "M-split 合成识别 NOT_RUN；真实 M 整图/等高/RM 结果见 §3.9–3.10",
         "§3.4；§3.9–3.10", "已复算",
         "真实数据没有独立逐行 GT；合成未运行 M-split 识别，不能比较其准确率"],
        ["P1.3 Recognition Audit", "只用封存行输出；先验证行数与 GT 框一一对应，再按可读字形、置信度、"
         "文本长度、宽度、字符类统计",
         "434 条可判读行 EM=0、CER=58.419%、平均置信度 .621；可判读行中无 ≥0.95 置信度样本；"
         "模型错误是合成侧主因之一",
         "§3.5；全 680 行含 tofu 的附表", "已复算",
         "真实 H/L 无逐行 GT；真实行级 EM 因此为 null"],
        ["P1.4 PaddleOCR 实现审计", "冻结 ONNX 元数据、配置/字典、官方 PaddleOCR/PaddleX 源码、"
         "26,075 个输入离线数值比较、47 错误复算",
         "无词典/CTC/blank/空格/概率致命错；预处理与官方不等价（PIL/cv2、ceil/floor）；"
         "2048 上限造成 47 个 M-split 预检错",
         "§3.6 官方实现对照表；ONNX Softmax 输出；模型/字典 SHA", "已审计",
         "修正预处理后准确率变化 UNKNOWN，必须另获推理授权"],
        ["P1.5 Assembly Audit", "对合成/真实已解码行调用冻结 join_lines，比 strict 及诊断归一化，"
         "并检查正确候选被拒/错误候选被接受",
         "合成理想 EM 0/240、88/88 无换行；真实 accepted 167 strict 37，忽略换行仍37、"
         "忽略空格44、去所有空白45；候选正确却被拒39、错误却被接受130",
         "§3.7；诊断只用于归因", "已复算（真实部分 UNKNOWN）",
         "真实无行级 GT，无法分离拼装/中英边界/连字符与 OCR 的贡献"],
        ["P1.6 88 例归因", "综合字形缺失、切行、行输出、拼接、阈值；输出互斥最早失败与重叠因素两表",
         "互斥：A=43、E=45、其余0（合计88）；重叠：A43/E45/G88/H88/I88",
         "§3.8；字体 notdef 检查", "已归因",
         "无独立人工语义标注；D（共同预处理偏差）只作背景风险，不作已证实主因"],
        ["P2 真实 C5 替换价值", "逐槽重算 quality.score 四个原始臂、九个视图、来源重采样、"
         "lost/critical 交集和固定分母守恒",
         "Q=1413、A=319、A_q=167、U=37、T原对=403、lost=33、critical=23；"
         "final_correct=403-33+6+0=376",
         "§3.9、§3.12；§3.1 分母", "已复算；质量门槛未过",
         "官方整页成绩 NOT_RUN；无 E 实测"],
        ["P2 M-split / RM-open / Oracle", "逐槽交并集、共同接受文本、全部新增候选、"
         "Oracle 选择界与质量门槛边界", "M-split 211/43，RM-open 709/73；RM 接受严格含于 open 且文本全同；"
         "新 Q 候选 542、新增正确 36（6.642%）；73/1413=5.166% 为 Q 上 Oracle 上限",
         "§3.10–3.11", "已复算",
         "Oracle 使用 GT，不可部署；未标注 781 个 RM-open 接受不能算正确"],
        ["P2 参考质量/分桶/Bootstrap", "独立几何重建、来源分层、长度、脚本、宽高比、数字符号、"
         "上下标、布局代理、窄参考、去重、去最大正贡献来源；2,000 次重采样",
         "2,008 个 Q 对应 2,008 个 GT key，无复用；H+L Q=1413/325 源；A_q=167 来自79源；"
         "accepted_chars=12,345/181,422=6.805%；bootstrap valid=2000/invalid=0",
         "§3.1、§3.13；reference_replay 结果", "已复算",
         "几何绑定代码只显式强制 crop→GT 唯一；实际观测双向唯一；变换/公式层级残余风险"],
        ["P3 经济价值", "逐槽 R008 robust W_i 关联，接受 319 项，50/75/100% 情景，"
         "只用已记录 run_ms 的成本，不乘总时间比例",
         "ΣW(接受)=50,984 ms；50/75/100%=25,492/38,238/50,984 ms；"
         "RM 全部 8,423 行前向=421.578 s、H+L=289.147 s；完整 Net Saving=null",
         "§3.14；R008 strict clock hash", "已核账；无正收益证据",
         "CPU 筛选、切行、拼接、回退、加载、M 整图计时缺失"],
        ["P3 预算/错误", "主账本只读聚合、逐 run-tag 键映射、predict JSON 逐项、"
         "47 个 2048 异常及测试账本",
         "真实 26,075=后向输入数=forward=batch；全部 ok；47 个异常是 M-split 预处理；"
         "合成 3,386=478 error+672+1,118+1,118；主账本 probe=0",
         "§3.14、§5；ledger sha", "已核账",
         "ledger_test 有 1 个未闭合预占；B1 调试前向 UNKNOWN；478 行 stop/receipt 为补记"],
        ["P3 五页原生重放", "追查 R006 full-02 事件/final_json/恢复凭据、P0/P0R、官方输入和 R009 replay/index",
         "R006 有完整 1,651 页 P0R 官方成绩；5 页 P0R 零调用复算全部一致；两 PEG 页无完整原始 primary；"
         "R009 仅 1,646 文件级 identity 重放",
         "§3.15；R006 卡；five-page 逐页表", "已核；R009 完整替换官方回放仍无",
         "不得把 P0R 当干净原始 primary；不得把五页缺失推断为 R006 成绩缺页"],
        ["R008 第138页映射", "原始事件、response 哈希、repair/apply receipt、最终 trace/P0P0R",
         "正确映射为 q1116→r12、q1122→r18；q1116/r18 是被覆盖映射的 skipped 残留；"
         "两条文本相同，只能靠 receipt/顺序",
         "§2；R008 私有 repair receipt", "已查清",
         "repair 语义依据非新请求；不修改 PR13"],
        ["R008 代码 SHA 关系", "Git 提交树、ADAPTER_FILES 集合摘要、run-04 文件时间",
         "3ec11c21 是 run-04 执行代码；6dea927 是 C 锁报告检查点；8c9a225 是完成后报告修订",
         "§2；run-04 build_audit/inputs", "已查清",
         "旧报告把 8c9a225 称最终运行代码是 provenance 错误"],
        ["R008 读取顺序", "discovery/confirm 时间、Git 检查点、assess 代码顺序、文件访问证据",
         "只能证明锁/检查点/confirm 顺序与代码顺序；H/L 归一化文件在 C 锁前已生成；"
         "无系统调用或独立时间戳",
         "§2；R008 assess.py/文件记录", "证据不足",
         "保留原结论与限制，不补锁、不改 PR13"],
    ]
    add(table(["原问题", "检查方法", "实际结果", "证据", "是否解决", "剩余限制"], process_rows))
    add("")
    add("### R008 遗留核查")
    add("")
    add("1. **第138页映射冲突已查清。** 正确映射是 `q1116→r12`、`q1122→r18`，不是 `q1116→r18`。"
        "repair receipt 把 begin/response seq 33→34 配给 r12（response SHA `c5b287…d6f`）、"
        "45→46 配给 r18（`b15920…b80`）；最终 trace/P0/P0R 与页目录 response 哈希一致。"
        "seq55 的 q1116/r18 是旧 pending 映射覆盖后留下的 skipped 事件。两条 response 的文本内容 SHA "
        "完全相同，故该修正依据封存注册顺序、HTTP 先后的语义归属与 repair/apply receipt，不能靠文本区分；"
        "repair receipt 也不主张物理线程身份。这是封存语义修正，不是新增请求或重新推理。")
    add("2. **三个代码 SHA 的角色不同。** `3ec11c21` = run-04 实际冻结执行代码（adapter 集合摘要 "
        "`40d0132f…4fe0e1e2`；run-04 09:01:36–09:06:28Z）；`6dea927a` = C 发现锁报告检查点提交，"
        "只改报告，measured_sha 仍记 `3ec11c21`，D=NOT_RUN；`8c9a225` = run-04 完成后的报告/聚合修订，"
        "confirmation 写于 09:12:34Z，提交 09:13:46Z。把 8c9a225 称为原始运行执行代码与私有记录不符。")
    add("3. **先锁 V* 后读 H/L 没有独立证据。** 可核的是 discovery/确认顺序、Git 检查点、"
        "`assess.py` 在 confirm 中先核锁再加载 H/L 的代码顺序，以及本地 R007 V* 锁文件的自报时间；"
        "但 R008 的 H/L 归一化文件在 C 锁前已生成，且无系统调用、文件访问审计、进程日志或独立时间戳。"
        "因此只接受“锁后复核程序先核锁”的弱结论，不接受“锁前从未读取 H/L”的强结论；"
        "保留原 R008 结论与限制，不修改 PR #13、不补锁。")
    add("")
    add("R008 原 PR #13、原 entry 与冻结文件均未修改；本轮的 R009 工作树与报告提交不合并任何历史任务。")
    add("")

    # Section 3
    add("## 3. 配对结果")
    add("")
    add("*本节即完整实验和诊断结果（3.1–3.15）。所有区域质量均按原 `quality.py` 的固定分母"
        "严格 EM/微平均 CER；诊断性归一化不替换主指标。*")
    add("")
    add("### 3.1 数据与参考覆盖")
    add("")
    ref = real["reference"]
    add(f"索引：pages={ref['pages']}，C5 pages={ref['c5_pages']}，无 C5 页={ref['pages_without_c5']}，"
        f"C5={ref['all_c5']}，manifest C5={ref['manifest_c5_sum']}；"
        "30,577 初始裁图 + 2 兜底 = 30,579 义务，30,586 物理启动；本轮 screen 复算 0 偏差。"
        "484 个无 C5 页均进入完整页面筛选成本（其逐页计时未保存）。")
    add("")
    coverage_rows = []
    for name in VIEW_ORDER:
        v = real["views"][name]
        a = arm_map(v)
        rm_v = a["RM"]
        coverage_rows.append([
            name, v["N"], v["Q"], v["Q_sources"], rm_v["A_all"], rm_v["accept_q"],
            rm_v["correct_accept"], rm_v["A_all"] - rm_v["accept_q"],
            num(v["Q"] / v["N"]) if v["N"] else None,
            num(rm_v["A_all"] / v["N"]) if v["N"] else None,
            num(rm_v["accept_q"] / v["Q"]) if v["Q"] else None,
            num(rm_v["accept_q"] / rm_v["A_all"]) if rm_v["A_all"] else None,
            num(rm_v["correct_accept"] / v["Q"]) if v["Q"] else None,
            num(rm_v["correct_accept"] / rm_v["accept_q"]) if rm_v["accept_q"] else None,
            num(rm_v["correct_accept"] / v["N"]) if v["N"] else None,
        ])
    add(table(["组", "N", "Q", "Q源", "A", "A_q", "U", "未绑定", "Q/N", "A/N", "A_q/Q",
               "A_q/A", "U/Q", "U/A_q", "U/N"], coverage_rows))
    add("")
    rr = ref["reference_reasons"]
    geo = r["reference_geometry"]
    add(f"参考 Q={ref['Q']}，来源={ref['Q_sources']}，窄 IoU≥0.95 Q={ref['Q_narrow']}；"
        f"拒绝 `no_unique_match={rr.get('reject:no_unique_match', 0)}`、"
        f"`other_content_overlap={rr.get('reject:other_content_overlap', 0)}`。"
        f"H+L：Q={hl_ref['Q']}/来源 {hl_ref['Q_sources']}，A={hl_ref['A']}/来源 {hl_ref['A_sources']}，"
        f"A_q={hl_ref['A_q']}/来源 {hl_ref['A_q_sources']}，未绑定 {hl_ref['A_unbound']}"
        f"（no_unique_match={hl_ref['unbound_reasons'].get('no_unique_match', 0)}、"
        f"other_content_overlap={hl_ref['unbound_reasons'].get('other_content_overlap', 0)}）。")
    add("")
    if geo.get("status") == "RECOMPUTED":
        add(f"独立几何重建：接受 Q 对应 **{geo['accepted_unique_gt_keys']}** 个不同 GT key，"
            f"重复 key={geo['accepted_duplicate_gt_keys']}，单 GT 最大裁图数={geo['max_crops_per_gt']}；"
            "实际观测为双向一一。注意代码只显式强制“裁图→唯一 GT”，没有通用的“GT→至多一裁图”"
            "注册守卫；当前数据恰好未复用。")
    else:
        add("独立 GT-key 几何重建本轮未执行（state/reference 参数不完整）；仍保留其对观测唯一性的限制。")
    add("")
    add("参考绑定只接受 `text_block`、唯一、无 ignore、IoU≥0.85、覆盖≥0.98、其他内容重叠<5%；"
        "因此公式 span/子层级没有独立展开，31 个 `other_content_overlap` 均被排除。"
        "页面原始变换未做独立仿射逆算复核（直接消费 R006 的 post-merge GT-space 坐标），"
        "变换误差不能宣称已单独量化；当前 Q 都是该绑定规则下与 GT 几何一致的观测。")
    add("")
    add(f"H+L 可评接管接受字符 `{t['accepted_chars']}` / 参考总字符 `{t['total_chars']}` = "
        f"**{pct(t['accepted_chars']/t['total_chars'])}**；接受区域占 Q={pct(167/1413)}，"
        f"但仅覆盖 {pct(t['accepted_chars']/t['total_chars'])} 的参考字符。"
        f"恒等式校验：`(1-{t['own_cer']:.6f})/(1-{rm['own_cer']:.6f})` 与直接字符比一致。"
        "存在明显的长度/覆盖偏差，不能把接管数量比例当作工作量或收益比例。")
    add("")

    add("### 3.2 Simulator 质量审计")
    add("")
    add("360 = 开发 240 + 保留 120；正例 240 = 160+80，负例 120 = 80+40；屏幕 C5=342、C1=18。"
        "旋转负例 18 个全部进入 C1，没有在 C5 合成实验中实际测试旋转拒识。")
    add("")
    add(table(["split", "正例", "正例 2 行", "正例 3 行", "正例 4 行", "负例", "C5", "C1"], [
        ["开发", 160, 80, 80, 0, 80, 228, 12],
        ["保留", 80, 0, 0, 80, 40, 114, 6],
        ["合计", 240, 80, 80, 80, 120, 342, 18],
    ]))
    add("")
    ga = synth["glyph_audit"]
    add("**字形覆盖/GT 有效性（独立 Pillow notdef 检查）。** "
        f"240 个正例中 **{ga['positive_tofu_cases']}/240** 至少一行含实际渲染为缺字方框的字符；"
        f"720 行中 {ga['positive_tofu_lines']} 行含缺字。Arial 正例 {ga['by_family']['Arial']['positive_cases']} "
        f"个全部含缺字，TimesNewRoman {ga['by_family']['TimesNewRoman']['positive_cases']} 个全部含缺字，"
        f"MicrosoftYaHei {ga['by_family']['MicrosoftYaHei']['positive_cases']} 个无缺字。"
        "这些样本的声明 GT 文本不是图像中的可见文字，任何 OCR 都无法达到严格 GT；"
        "这属于 **Simulator/GT 表达缺陷**，不是模型误差。")
    add("")
    add("**保留组与重复揭示。** `synthetic_eval.py` 单循环同时处理全部 360 例，无先锁 V0、后一次揭示保留组的分支。"
        "保留组在 V0 冻结前进入 r2、r3、r4（及失败首轮）完整计分；S2 88 个接受中 26 个来自保留组，"
        "且保留组正例全为 4 行。事后仅用开发子集复算仍选 S0（S0/S1 开发均 0 接受，S2 开发 62 个全错正例+5 负例），"
        "但这不能改写为当时只使用开发组。")
    add("")
    add("**两次额外变更。** 60e28e7 在加入 S2 的同一提交把单栏正例宽度 640→1100 并重造 240 张图；"
        "cases.jsonl SHA 不变（图像摘要未入 cases），所以不能仅凭 cases SHA 复现像素证据。"
        "f755572/r4 是额外预处理试验，不是 S3/V1/V2；用全部 360 例、同一模型再前向 1,118 次，"
        "S0/S1 各错误接受 6 个 two_columns 负例，S2 从 88 个错误接受正例变为 0 个、负例接受 7→13；"
        "最终 2175f07 回退，真实 C5 从未在该白边分支推理。以上均计入共享账本，未返还。")
    add("")

    add("### 3.3 Oracle Recognition")
    add("")
    o = synth["oracle_recognition"]
    add(f"用每例保存的逐行真值（非从区域 GT 猜测）和置信度 1.0 直接调用现有 `policy0`/`quality`："
        f"正例 n={o['n']}，**严格 EM={o['em']}/{o['n']}**，CER={num(o['cer'])}"
        f"（{o['edits']}/{o['chars']}），拒绝={o['rejected']}，关键投影变化={o['critical_changed']}，"
        f"GT 含换行={o['gt_has_newline']}。")
    add("")
    oracle_rows = []
    for b in o["buckets"]:
        if b["language"] != "all":
            continue
        if b["split"] == "all" and b["lines"] == "all":
            label = "全部"
        elif b["split"] != "all" and b["lines"] == "all":
            label = b["split"]
        elif b["split"] != "all" and b["lines"] != "all":
            label = f"{b['split']} / {b['lines']} 行"
        else:
            label = f"{b['lines']} 行"
        oracle_rows.append([label, b["n"], b["em"], num(b["cer"]), b["rejected"],
                            b["critical_changed"], b["newline_deleted_equal"]])
    add(table(["开发/保留/行数", "n", "EM", "CER", "拒绝", "关键变化", "仅删换行可等"], oracle_rows))
    add("")
    add("逐行脚本构成正好为中文含 CJK 行 360、英文行 360；**240 个区域全是中英混排**（每例同时含两类行），"
        "没有纯英文或纯中文区域桶可报。逐行真值本身不决定最终文本：`join_lines` 在所有正例上丢失换行，"
        "`decision` 均返回 accept，原始拒绝规则拒绝 0。"
        "因此即使 OCR 每行字符 100% 正确，当前程序在这个合成集上仍无法达到任何严格区域正确；"
        "5 项最小反例见 §6。")
    add("")

    add("### 3.4 Segmentation Audit")
    add("")
    s = synth["segmentation"]
    add(f"正例 C5={s['positive_c5']}，提出 plan={s['positive_proposed']}，风险分布={s['positive_risk']}。"
        f"230 个提出计划中，行数相等={s['count_equal']}、每行完整包含对应 GT 文本框={s['all_contained']}、"
        f"切穿 GT 行界={s['cut_boundaries']}、漏行（未提出计划按整例预期行计）={s['missed_lines']}、"
        f"重复映射={s['duplicate_mappings']}。原 `line_quality` 定义的垂直 IoU≥0.8 行匹配为 "
        f"{s['iou_ge_08_lines']}/{s['planned_expected_lines']}，原因是 plan 行带包含行间留白、GT 框只包围字形，"
        "不是切行把行切坏；该旧指标对留白裁剪口径不适当。")
    add("")
    add("2/3/4 行正例：80 个 2 行全部提出且完整包含，80 个 3 行全部，80 个 4 行中 70 个提出、10 个因 "
        "`edge` 拒绝（GT 行完整时为 10 个 4 行例）；字符级逐字符框未保存，故精确“切字率”不可独立计算，"
        "但所有提出切界落在无墨行、GT 条带切界计数为 0。")
    add("")
    add(f"GT 行间空白最小 {s['gt_line_gap_px']['min']} px、中位 {s['gt_line_gap_px']['median']} px，"
        f"<2px 的相邻行对={s['gt_line_gap_px']['count_lt_2']}；计划切块宽高比 "
        f"min/median/P95/max={num(s['planned_crop_aspect_w_over_h']['min'],2)}/"
        f"{num(s['planned_crop_aspect_w_over_h']['median'],2)}/"
        f"{num(s['planned_crop_aspect_w_over_h']['p95'],2)}/"
        f"{num(s['planned_crop_aspect_w_over_h']['max'],2)}，>32 的裁片={s['planned_crop_aspect_w_over_h']['count_gt_32']}。")
    add("")
    neg_rows = []
    for x in s["negative_by_kind"]:
        neg_rows.append([x["kind"], x["cases"], x["screen_C5"], x["screen_C1"], x["plan_proposed"],
                         x["plan_risk"], x["s0_accept"], x["s1_accept"], x["s2_accept"], x["open_accept"]])
    add(table(["负例类", "例", "C5", "C1", "提出 plan", "plan 风险", "S0接", "S1接", "S2接", "open接"],
              neg_rows))
    add("")
    add(f"S2 接受的 7 个负例全部为 `sub_sup_formula`；S0/S1 在同一合成的负例接受均为 0。"
        f"合成没有 M-split 识别输出（`synthetic_eval.py` 从不调用等分臂，quality=NOT_RUN）；"
        f"仅做纯像素几何复算时，240 个正例均能产生等高框且行数相等，但只有 "
        f"{synth.get('msplit_geometry', {}).get('all_contained', '?')}/240 包含完整 GT，"
        f"边界切穿 GT 行框 {synth.get('msplit_geometry', {}).get('cut_boundaries', '?')} 次。"
        "因此不能把真实集的 M-split 数字当合成验证；M 整图合成接受 25 个正例、正确 0。")
    add("")

    add("### 3.5 Recognition Audit")
    add("")
    rec = synth["recognition"]
    rs = rec["summary"]
    add(f"正例 240；切行可靠的 230；逐行总数 680，其中缺字行 246 行被排除，"
        f"**可判读行 {rs['lines_reliable']} 行**；无效/空行输出 {rs['invalid_line_output']} 行。"
        f"这些可判读行 Line-EM={rs['line_em']}/{rs['lines_reliable']}，Line-CER={num(rec['line_cer'])}"
        f"（{rs['line_edits']}/{rs['line_chars']}），平均置信度 {num(rec['mean_confidence_reliable'],4)}。")
    add("")
    cb_rows = []
    for _, _, label in [
        (0, 0.50, "[0,0.50)"), (0.50, 0.70, "[0.50,0.70)"), (0.70, 0.80, "[0.70,0.80)"),
        (0.80, 0.90, "[0.80,0.90)"), (0.90, 0.95, "[0.90,0.95)"), (0.95, 0.97, "[0.95,0.97)"),
        (0.97, 0.99, "[0.97,0.99)"), (0.99, 1.01, "[0.99,1.00]")]:
        b = rec["confidence_buckets"][label]
        cb_rows.append([label, b["n"], b["em"], num(b["edits"] / b["chars"]) if b["chars"] else None,
                        b["errors"]])
    add(table(["置信度", "行数", "EM", "CER", "错误行"], cb_rows))
    add("")
    add("可判读行中最高置信度桶为 [0.90,0.95)，没有 ≥0.95 的样本，`≥0.97` 或 `≥0.99` 高置信度错误率"
        "在可判读行上无定义（n=0，不能写成 0%）。若错误地把缺字行也当 GT，全部 680 行同样无 ≥0.90 "
        "置信度行（最高 [0.80,0.90) 19 行）；因此本数据不能支持“高置信度大量误识别”的说法，"
        "但也不能给出高置信度已校准证据。")
    add("")
    wb_rows = []
    for label in ("<320", "320-639", "640-1023", "1024-1535", ">=1536"):
        b = rec["width_buckets"].get(label)
        if b:
            wb_rows.append([label, b["n"], b["em"], num(b["edits"] / b["chars"])])
        else:
            wb_rows.append([label, 0, 0, None])
    add(table(["估计模型输入宽", "行数", "EM", "CER"], wb_rows))
    add("")
    tb_rows = []
    for label in ("1-10", "11-20", "21-40", "41-80", "81-160", ">160"):
        b = rec["length_buckets"].get(label)
        if b:
            tb_rows.append([label, b["n"], b["em"], num(b["edits"] / b["chars"])])
        else:
            tb_rows.append([label, 0, 0, None])
    add(table(["GT 行字符数", "行数", "EM", "CER"], tb_rows))
    add("")
    cls_rows = []
    labels = {"latin": "英文", "cjk": "中文", "digit": "数字", "symbol": "符号/标点", "space": "空格"}
    for key in ("latin", "cjk", "digit", "symbol", "space"):
        c = rec["char_classes"].get(key)
        if c:
            cls_rows.append([labels[key], c.get("ref_chars", 0), c.get("deletions", 0),
                             c.get("substitutions", 0), c.get("insertions", 0), num(c.get("error_rate"))])
    add(table(["字符类", "参考字符", "删除", "替换", "插入", "错误率"], cls_rows))
    add("")
    add("错误率为 `(删除+替换)/参考字符`；插入另列，不混入分母。CJK 看起来较低是因为缺字行已被排除，"
        "可判读 CJK 行仅来自 MicrosoftYaHei。总体仍为 0/434 完整行；结论是正确切行条件下小模型识别能力"
        "不足，而不是置信度门过严。真实 H/L 没有冻结逐行 GT，行级 EM 为 **null**，不能把合成行错误率直接外推。")
    add("")

    add("### 3.6 模型实现与官方配置对照")
    add("")
    add(f"模型：`{ocr['source_basis']}`。ONNX 元数据输入 "
        f"`{ocr['metadata']['input']}`、输出 `{ocr['metadata']['output']}`，最后节点 "
        f"`{ocr['metadata']['final_node']}`，即概率而非 logits；1,019 节点、opset 7。")
    add("")
    add(table(["检查项", "官方实现", "当前实现", "一致", "现有证据", "潜在影响", "结论"],
              [[x["item"], x["official"], x["current"], x["consistent"], x["evidence"],
                x["impact"], x["conclusion"]] for x in ocr["comparison"]]))
    add("")
    d = ocr["preprocess_difference"]
    add(f"**数值偏差实测（26,075 个真实输入；仅重采样，不加载模型）。** M 整图 "
        f"{d['M']['width_plus_1px']}/{d['M']['inputs']} 输入多 1px，同尺寸均值差 "
        f"{d['M']['mean_abs_diff']}、最大 {d['M']['max_abs_diff']}、>0.1 元素 "
        f"{pct(d['M']['same_size_elements_gt_0_1'])}；RM {d['RM']['width_plus_1px']}/{d['RM']['inputs']}、"
        f"{d['RM']['max_abs_diff']}、{pct(d['RM']['same_size_elements_gt_0_1'])}；M-split "
        f"{d['M_split']['width_plus_1px']}/{d['M_split']['inputs']}。"
        "这是官方等价性失败（CONFIRMED）；对具体识别错误的贡献为 UNKNOWN/LIKELY，本轮禁止推理，不能定量。")
    add("")
    mx = ocr["summary"]
    add(f"**宽度上限。** 自设 `max_width=2048`，官方 PaddleX 允许 3200（>3200 才整体压到3200）。"
        f"M 与 RM 的最大所需宽分别为 {mx['m_max_width_required']} 与 {mx['rm_max_width_required']}，"
        f"均不触发；M-split 的 {mx['msplit_planned_regions']} 个有切片计划中有 "
        f"{mx['max_width_errors']} 行含超限片（最大所需 {mx['msplit_max_width_required']}px），"
        f"造成全部 47 个 `model_ValueError`，其中 Q=19、H+L Q=14；计划切片 "
        f"{mx['planned_msplit_slices']}，实际输入 {mx['actual_msplit_inputs']}，"
        f"{mx['msplit_slices_not_run']} 个计划切片未成为输入。它们均发生在预处理、未计入 12,765 forward、"
        "未被判为 quality error，而被 M-split 记为 abstain。主 RM 与 M 的错误均为 0。")
    add("")
    add("**判定。** 未发现会独立导致“所有输出必错”的通道、归一化、字典、blank、空格、CTC、概率或"
        "索引缺陷。官方等价性仍不成立，最主要的两项是 PIL/cv2 插值与 ceil/floor，以及无官方依据的 2048 "
        "上限。M 整图臂本身把可能多行的整块 C5 送入行识别器，是实验设计偏差，不能作为 RM 的失败原因。"
        "本轮只保留诊断证据和建议，不修改原策略、不重新运行真实 H/L。")
    add("")

    add("### 3.7 Assembly Audit")
    add("")
    aa = synth["assembly"]
    ad = aa["accepted_s2_diagnostics"]
    add(f"**合成（实际模型行输出）。** 230 个有 plan 正例中，逐行全串严格正确 "
        f"{aa['counts']['all_lines_exact']} 例（0），"
        f"{aa['counts']['candidate_no_newline']} 个候选不含换行；GT 含换行 {aa['counts']['gt_has_newline']}。"
        f"S2 接受的 88 个正例在 strict/ignore_newline/ignore_space/normalize_whitespace 下均 "
        f"{ad['strict']['correct']}/{ad['strict']['n']}、{ad['ignore_newline']['correct']}/88、"
        f"{ad['ignore_space']['correct']}/88、{ad['normalize_whitespace']['correct']}/88；"
        f"critical 投影一致 {ad['critical_agreement']['correct']}/88。"
        "没有任何一个正例具备“全部行都正确、只坏在组装”的实际条件；但 Oracle 反事实证明"
        "只要行文本全对，当前拼接就把 240/240 都判错。")
    add("")
    add("**真实 H+L（Q=1413；诊断表不替换主严格指标）。**")
    ra = real["assembly_HL"]
    add(table(["指标", "接受 167", "T（全部Q）", "RM replay（固定Q）"], [
        ["strict EM", f"{ra['accepted']['strict']}/167", f"{ra['T_and_RM']['strict']['T']}/1413",
         f"{ra['T_and_RM']['strict']['RM_replay']}/1413"],
        ["忽略换行 EM", f"{ra['accepted']['ignore_newline']}/167",
         f"{ra['T_and_RM']['ignore_newline']['T']}/1413",
         f"{ra['T_and_RM']['ignore_newline']['RM_replay']}/1413"],
        ["忽略空格 EM", f"{ra['accepted']['ignore_space']}/167",
         f"{ra['T_and_RM']['ignore_space']['T']}/1413",
         f"{ra['T_and_RM']['ignore_space']['RM_replay']}/1413"],
        ["去所有空白 EM", f"{ra['accepted']['normalize_whitespace']}/167",
         f"{ra['T_and_RM']['normalize_whitespace']['T']}/1413",
         f"{ra['T_and_RM']['normalize_whitespace']['RM_replay']}/1413"],
    ]))
    add("")
    raa = ra["accepted"]
    add(f"accepted 中 GT 含换行 {raa['gt_has_newline']}、这些且 strict 正确 {raa['strict_correct_with_gt_newline']}、"
        f"newline_only_wrong={raa['newline_only_wrong']}；`join_lines` 在 {raa['join_added_separator']} 个接受中"
        f"插入了边界分隔，但“去掉该分隔即 GT”的 ={raa['join_added_separator_only']}。"
        f"候选 strict 正确却被拒绝 {ra['rejected']['candidate_correct_but_rejected']} 个，"
        f"候选错误却被接受 {ra['rejected']['candidate_wrong_but_accepted']} 个；"
        f"行序交换检测 {raa['line_order_swap_detected']} 个。真实 line-level EM=null，"
        "“所有行均正确但区域错”没有独立行 GT，标 UNKNOWN；连字符、中英边界、数字/标点/单位变化的"
        "拼装贡献也因缺少行 GT 标 UNKNOWN。")
    add("")
    add("**诊断结论。** 换行/空格确实能把严格 EM 抬高（T 403→411→586；RM accepted 37→44→45），"
        "但这只能作为错误归因，不能放宽冻结主指标。真实 accepted 130 个错误中，换行解释 0 个、"
        "忽略空格最多多解释 7 个、去全部空白最多多解释 8 个，仍有至少 122 个内容错误；"
        "因此不能把 R009 真实失败归咎于 `join_lines`。")
    add("")

    add("### 3.8 88 个错误的完整归因")
    add("")
    a88 = synth["accepted88_attribution"]
    add("第一张表：**互斥的首个可证明失败位置**，总计 88。A 为合成 GT/渲染问题，E 为模型识别，"
        "其他候选类均无证据；不为凑类别猜测。")
    add("")
    names = {"A": "A 合成样本/GT 定义", "B": "B C5 入口/版面分类", "C": "C 切行错误",
             "D": "D 图像预处理异常", "E": "E OCR 真实识别错误", "F": "F 字典/CTC 解码",
             "G": "G 行文本拼接", "H": "H 接受/拒绝策略", "I": "I 多重因素", "J": "J 证据不足"}
    add(table(["类别", "例数", "说明"], [
        [names[k], a88["primary"][k],
         "A：图像真实缺字方框，GT声称有中文字符；E：MicrosoftYaHei 可读，仍有行识别错误；其余无证据"
         if k in ("A", "E") else "—"] for k in "ABCDEFGHIJ"]))
    add("")
    add("第二张表：**非互斥因素（可重叠）**。D 的预处理偏差是全体输入共同存在的背景偏差，"
        "但在 88 例中没有证据证明它是首个独立失败，故不计入已证实因素；J 为 0 表示有足够证据判定最早原因。")
    add("")
    add(table(["因素", "涉及例数"], [[names[k], a88["overlap"][k]] for k in "ABCDEFGHIJ"]))
    add("")
    add("事实链：88 个接受正例 = 开发 62 + 保留 26；全部是 2/3/4 行正例，开发 2 行 30、3 行 32，"
        "保留 4 行 26；字体 Arial 18、TimesNewRoman 25、MicrosoftYaHei 45。"
        "43 个 Times/Arial 例至少一行是 Pillow 实际缺字，GT 却写中文字符；其余 45 个 MS YaHei 例"
        "没有缺字，全部行输出不完整（Line-EM=0/434）。88/88 的 GT 含换行、候选无换行；"
        "S2 接受时全部至少一行低于 S0 的 .97，故 S0 对同一候选全部拒绝。另 7 个负例接受全为"
        " `sub_sup_formula`（开发5、保留2），不属于 88 个正例归因分母。")
    add("")

    # Four-arm tables
    add("### 3.9 真实 C5 四臂对照")
    add("")
    add("表内 Q、源、接受/正确、EM/CER、lost 等均在固定参考 Q 上；A 为全 C5 接受数，A_q 为 Q "
        "内接受数（T 的 A 为有效 teacher 输出数）。`自主 EM/CER` 将拒绝/失败当空输出计入固定分母；"
        "`接受内` 只在接受槽上；`回放` 以 T 补回退。")
    add("")
    main_rows = []
    for vn in VIEW_ORDER:
        v = real["views"][vn]
        a = arm_map(v)
        for an in ("T", "R", "M", "RM"):
            x = a[an]
            main_rows.append([
                vn, an, f"{x['Q']}/{x['Q_sources']}", f"{x['A_all']}/{x['accept_q']}",
                x["correct_accept"],
                f"{num(x['own_em'])}/{num(x['own_cer'])}",
                f"{num(x['accepted_em'])}/{num(x['accepted_cer'])}",
                f"{num(x['replay_em'])}/{num(x['replay_cer'])}",
                x["fallback_q"], x["judge_error"], x["lost"], x["fixed"], x["recovered_failure"],
                x["critical_lost"],
            ])
    add(table(["组", "臂", "Q/Q源", "A/A_q", "正确接受", "自主EM/CER", "接受内EM/CER",
               "回放EM/CER", "回退", "失败", "lost", "fixed", "recovered", "critical_lost"], main_rows))
    add("")
    add("H+L 主判据读数：Q=1413/325源；A=319、A_q=167；T正确=403、T关键投影正确=582；"
        "RM正确接受=37、RM自有输出严格正确=37、最终回放正确=376；lost=33、fixed=6、"
        "recovered_failure=0、critical_lost=23；A_q/A=0.5235、A_q/Q=0.1182、U/Q=0.0262。"
        "满足 `376=403−33+6+0`。M 的整图直接识别 Q=413 接受仅1正确；M-split 与 RM-open 见下。")
    add("")
    add("### 3.10 M-split、RM-open 消融及交并集")
    add("")
    add("辅助臂均用同一 Q、同一 T 回退与同一 `quality.py`；不进入四臂排名。M-split 的 47 个预处理"
        "错误在 Q 上为 19 个（H+L Q=14）；质量表把它记 abstain，故 `失败` 列同时给"
        "judge error/pre-forward error。")
    add("")
    aux_rows = []
    for vn in VIEW_ORDER:
        v = real["views"][vn]
        a = arm_map(v)
        for an in ("M_split", "RM_open"):
            x = a[an]
            fail = f"{x['judge_error']}/{x['preforward_errors_q']}" if an == "M_split" else x["judge_error"]
            aux_rows.append([
                vn, an, f"{x['Q']}/{x['Q_sources']}", f"{x['A_all']}/{x['accept_q']}",
                x["correct_accept"],
                f"{num(x['own_em'])}/{num(x['own_cer'])}",
                f"{num(x['accepted_em'])}/{num(x['accepted_cer'])}",
                f"{num(x['replay_em'])}/{num(x['replay_cer'])}",
                x["fallback_q"], fail, x["lost"], x["fixed"], x["recovered_failure"],
                x["critical_lost"],
            ])
    add(table(["组", "臂", "Q/Q源", "A/A_q", "正确接受", "自主EM/CER", "接受内EM/CER",
               "回放EM/CER", "回退", "失败", "lost", "fixed", "recovered", "critical_lost"], aux_rows))
    add("")
    oi = real["oracle_open_HL"]
    add(f"H+L Q 正确集合：M={oi['correct_sets']['M']}、M-split={oi['correct_sets']['M_split']}、"
        f"RM={oi['correct_sets']['RM']}、RM-open={oi['correct_sets']['RM_open']}；"
        f"四集并集={oi['correct_union']}，四集交集={oi['correct_intersection']}。"
        f"RM 的 Q 接受集合严格包含于 RM-open（{oi['rm_accept_subset_rm_open']}）；真子集新 Q 候选 "
        f"{oi['rm_new_q_candidates']}，其中新增正确 {oi['rm_new_q_correct']}，正确率 "
        f"{pct(oi['rm_new_q_correct_rate'])}。全 C5 新增接受为 1,490−319=1,171 个，后者的正确性没"
        "有独立参考，不能按 Q 的6.64%外推。")
    add("")
    add(table(["臂对", "共同接受", "共同正确", "仅前对", "仅后对", "共同接受原文相同", "原文不同"],
              [[f"{k.split('&')[0]} / {k.split('&')[1]}", v["both_accept"], v["both_correct"],
                v["only_first_correct"], v["only_second_correct"],
                v["common_accept_same_raw_text"], v["common_accept_different_raw_text"]]
               for k, v in oi["pairwise"].items()]))
    add("")
    add("非零组合（位顺序 M/M-split/RM/RM-open，1=该臂正确）："
        + "；".join(f"`{k}`={v}" for k, v in oi["patterns"].items() if v) + "。")
    add("")
    add("RM−M-split 同时正确 32、M-split-only 11、RM-only 5、两者都错 1365。M-split 接受 211/正确 43/"
        "lost 47/critical 26，RM 为 167/37/33/23；M-split 多 6 个正确但牺牲更多正确原区与关键符号。"
        "这不是 Rules 有净增量价值的证据；合成 M-split 质量未运行，也不能在合成侧确认复杂切行优于等高切行。")
    add("")
    add("**共同接受文本。** RM/RM-open 在 167 个共同接受上原文完全一致（0 不同）；"
        "M 与任何其他臂的共同接受原文均 0 个相同，M-split×RM 的 133 个共同接受中 109 同、24 异。"
        "因此“共同接受区域原文一致”仅对设计上只改阈值的 RM/RM-open 成立，不能推广到所有臂；"
        "不同臂的输出本来就来自不同输入裁剪，原文差异不构成 RM-open 非法改变原文本的证据。")
    add("")
    add("**RM-open 合法性。** 代码 diff 只把置信条件从 `not .97<=p<=1` 改为"
        " `not 0<=p<=1`；类型/有限值、行数、空文本、控制字符、U+FFFD、数学/结构词、首尾空白、"
        "行尾连字符、重复行等硬拒绝均保留。数据核验：RM 接受集合严格包含于 open，共同接受原文全同；"
        "open 无权把既有文本改成另一文本。")
    add("")

    add("### 3.11 Oracle Upper Bound")
    add("")
    targets = oi["targets"]
    add(f"H+L Q={targets['Q']}。RM-open 在 Q 上接受 {oi['open_accept']}，其中正确 {oi['open_correct']}；"
        f"U/Q=5% 至少需 {targets['min_U_for_5pct']} 个正确；T原对={targets['t_correct']}，"
        f"lost/t_correct≤1% 最多允许 {targets['max_lost_for_1pct']} 个 lost。"
        f"现有 RM lost={targets['current_lost_rm']}、critical_lost={targets['current_critical_lost_rm']}；"
        f"若只筛选现有候选，至少需要保留 73 个正确中的 71 个（可保留全部），"
        f"同时消掉至少 {targets['lost_to_eliminate']} 个原有 lost 并清零关键损坏。")
    add("")
    add(f"Oracle 选择：若只保留全部 {oi['open_correct']} 个正确候选、强制回退其余，"
        f"Q 上 A_q=U={oi['open_correct']}、U/Q={pct(oi['open_correct']/targets['Q'])}、lost=0、"
        f"critical_lost=0、fixed={oi['open_correct_but_t_wrong']}、final_correct="
        f"{oi['oracle_keep_correct_only']['final_correct']}、"
        f"accepted_T_correct={oi['open_accepted_t_correct_and_final_correct']}。"
        "这只证明现有候选池在**知道 GT 的选择器**下存在可行性，不是可部署路由；使用 GT 选择被禁止，"
        "而且未绑定参考 781 个 open 接受全部没有正确性标签，不能算成功。即使不计这些，"
        "成本已使 75% 净空间为负（见 §3.14）。")
    add("")

    add("### 3.12 配对回归及关键符号损坏")
    add("")
    crit = real["critical_breakdown_HL"]
    add(f"H+L：T原对={crit['t_correct']}、T关键投影正确={crit['t_critical_correct']}；"
        f"lost={crit['counts'].get('lost', 0)}、critical_lost={crit['counts'].get('critical_lost', 0)}、"
        f"lost∩critical_lost={crit['counts'].get('lost_and_critical_lost', 0)}、"
        f"lost_with_critical_change={crit['counts'].get('lost_with_critical_change', 0)}、"
        f"lost-only={crit['counts'].get('lost', 0)-crit['counts'].get('lost_and_critical_lost', 0)}、"
        f"critical-only={crit['counts'].get('critical_lost', 0)-crit['counts'].get('lost_and_critical_lost', 0)}。")
    add("")
    add(f"`lost/t_correct={pct(crit['lost_rate'])}`（分母 {crit['t_correct']}）；"
        f"`critical_lost/t_critical_correct={pct(crit['critical_lost_rate'])}`（分母 "
        f"{crit['t_critical_correct']}）。分母不同，不能相加或写成 23/33。"
        "`final_correct = 403 − 33 + 6 + 0 = 376`。")
    add("")
    cf = crit["critical_lost_factors"]
    add("关键损坏的**字符串级**类别（非互斥；纯换行、标点、数字等投影可重叠；没有独立语义标注，"
        "因此不声称金额/单位语义正确）：")
    add("")
    add(table(["关键损坏因素", "例数"], [
        ["纯换行", cf.get("pure_newline", 0)], ["普通标点", cf.get("punctuation", 0)],
        ["数字", cf.get("digit", 0)], ["正负号", cf.get("sign", 0)],
        ["金额/货币", cf.get("currency_amount", 0)], ["小数点", cf.get("decimal", 0)],
        ["百分比", cf.get("percent", 0)], ["单位", cf.get("unit", 0)],
        ["上下标", cf.get("super_sub", 0)], ["公式符号", cf.get("formula", 0)],
        ["实际整行缺失（代理）", cf.get("missing_line", 0)],
    ]))
    add("")
    add("本报告没有把字符差分类别升级为语义错误；例如同样数字序列位置改变、单位邻接错误等需要"
        "独立人工/结构裁判才能确认，当前保持 UNKNOWN。`lost_with_critical_change=13` 是 T 全文正确"
        "且关键投影变化；`critical_lost=23` 还包含 T 并非全文正确但关键投影原本正确的 10 例。")
    add("")

    add("### 3.13 分桶、Bootstrap 和敏感性分析")
    add("")
    add("以下是 H+L Q 的描述性分层，不能据此再选版本或挑分组。`band` 来自冻结 S0 计划的段数，"
        "不是真实行数标签；`script` 以 GT 中 CJK/ASCII 字母混合定义；`layout_proxy` 以 plan 的 "
        "`cell_gutters/shared_gutter/long_rule` 作为表格/多栏嫌疑代理（R008 的 C5 raw_label 都是 text/body，"
        "没有真实表格标签）；`super_sub` 只认 Unicode 上下标或 `^_`。")
    add("")
    strata_rows = []
    for x in real["strata_HL"]:
        strata_rows.append([x["dimension"], x["bucket"], x["Q"], x["Q_sources"],
                            num(x["T_em"]), x["RM_accept"], x["RM_correct"], num(x["RM_replay_em"]),
                            x["lost"], x["critical_lost"], pct(x["accepted_char_ratio"])])
    add(table(["维度", "桶", "Q", "Q源", "T EM", "RM A_q", "RM正确", "回放EM", "lost",
               "critical_lost", "接受字符覆盖"], strata_rows))
    add("")
    add("主要读数：无 plan 的 364 个 Q 全部回退且 T EM 为 " +
        f"{num(next((x['T_em'] for x in real['strata_HL'] if x['dimension']=='band' and x['bucket']=='no_plan'), None))}；"
        "纯中文 516 Q RM 接受 125/正确 28，纯英文 710 Q 接受 19/正确 6，混排 187 Q 接受 23/正确 3；"
        "长度 >160 的 368 Q 接受 8/正确 2；上下标 290 Q T 全对 0、RM 接受 3/正确 0。"
        "所有桶都受参考绑定和 GT 表达限制，不把它们当总体分布估计。")
    add("")
    sens = real["sensitivity_HL"]
    nar = sens.get("narrow")
    if nar:
        z = nar["summary"]
        add(f"**窄参考（IoU≥0.95）敏感性。** H+L Q={nar['rows']}（{z['Q_sources']} 源）："
            f"T EM={num(z['T_em'])}，RM接受={z['RM_accept']}、正确={z['RM_correct']}、"
            f"回放EM={num(z['RM_replay_em'])}、lost={z['lost']}、critical_lost={z['critical_lost']}、"
            f"接受字符覆盖={pct(z['accepted_char_ratio'])}；方向与全参考一致，仍不达标。")
    add("")
    dup = sens.get("cross_group_duplicate")
    if dup:
        add(f"**去跨组重复。** 跨组重复 crop_sha 哈希={dup['duplicate_crop_hashes']}，"
            f"剔除 Q={dup['dropped_q']}；结果与主表相同。")
    dr = sens.get("drop_largest_positive_source")
    if dr:
        z = dr["summary"]
        add(f"**去最大正贡献来源。** 以 source 的 `final_correct − t_correct` 定义，最大正贡献来源"
            f"仅净增 {dr['source_net_correct']}（Q={dr['source_q']}，组={dr['source_group']}）；"
            f"删除该来源 {dr['dropped_q']} 个 Q 后：T正确={z['T_correct']}、RM接受={z['RM_accept']}、"
            f"RM正确={z['RM_correct']}、lost={z['lost']}、critical_lost={z['critical_lost']}、"
            f"回放EM={num(z['RM_replay_em'])}。主结论不由单一来源驱动，但也没有足够收益来源。")
    add("")
    base_p = real["bootstrap"]["primary"]["paired"]
    add("**来源级分层配对 Bootstrap（H+L，draws=2,000，seed=20270101）。** 主 RM 指标：")
    add("")
    add(table(["指标", "点估计", "95% CI", "valid", "invalid", "reason"], [
        ["RM−T replay EM", "-0.019108", ci_str(base_p["RM_minus_T_replay_em"], True),
         base_p["RM_minus_T_replay_em"]["valid"], base_p["RM_minus_T_replay_em"]["invalid"],
         base_p["RM_minus_T_replay_em"]["reason"]],
        ["RM−T replay CER", "+0.001505", ci_str(base_p["RM_minus_T_replay_cer"]),
         base_p["RM_minus_T_replay_cer"]["valid"], base_p["RM_minus_T_replay_cer"]["invalid"],
         base_p["RM_minus_T_replay_cer"]["reason"]],
        ["RM lost/t_correct", "0.081886", ci_str(base_p["RM_regression"], True),
         base_p["RM_regression"]["valid"], base_p["RM_regression"]["invalid"],
         base_p["RM_regression"]["reason"]],
        ["RM accepted regression", "0.515625", ci_str(base_p["RM_accepted_regression"], True),
         base_p["RM_accepted_regression"]["valid"], base_p["RM_accepted_regression"]["invalid"],
         base_p["RM_accepted_regression"]["reason"]],
        ["RM effective takeover", "0.026185", ci_str(base_p["RM_effective_takeover"], True),
         base_p["RM_effective_takeover"]["valid"], base_p["RM_effective_takeover"]["invalid"],
         base_p["RM_effective_takeover"]["reason"]],
    ]))
    add("")
    add("R 的零接管/零回归指标为确定性常量：valid=2000、invalid=0，但 `reason=degenerate_draws`，"
        "区间为 null；不能解释成风险为零。RM/其他随机指标的 95% 区间均含上述配对抽样，每次同时"
        "抽样所有臂和全部拒绝槽，使用来源级重采样而非仅接受样本。")
    add("")
    # add ablation bootstrap compact
    bo = real["bootstrap"]
    arm_boot = [
        ("M", 1/1413, bo["primary"]["paired"]["M_effective_takeover"],
         bo["primary"]["paired"]["M_regression"], 136/403),
        ("M-split", 43/1413, bo["msplit"]["paired"]["M_effective_takeover"],
         bo["msplit"]["paired"]["M_regression"], 47/403),
        ("RM", 37/1413, bo["primary"]["paired"]["RM_effective_takeover"],
         bo["primary"]["paired"]["RM_regression"], 33/403),
        ("RM-open", 73/1413, bo["rm_open"]["paired"]["RM_effective_takeover"],
         bo["rm_open"]["paired"]["RM_regression"], 184/403),
    ]
    br = []
    for name, em, ci_eff, ci_reg, reg in arm_boot:
        br.append([name, pct(em), ci_str(ci_eff, True), pct(reg), ci_str(ci_reg, True)])
    add(table(["臂", "U/Q点估计", "有效接管95% CI", "lost/t_correct点估计", "回归95% CI"], br))
    add("")
    add("Bootstrap 的 RM−T replay EM 区间完全为负、CER 区间跨 0 且上端 0.002708>0.002，"
        "lost 与 accepted regression 区间均远高于阈值；即使只看点估计也未通过。")
    add("")

    # Cost
    add("### 3.14 真实成本及盈亏平衡")
    add("")
    clock = econ["strict_clock"]
    add(f"R008 严格时钟锚点复核：ALL E={clock['historical_sum_ns']/1e9:.10f} s；"
        f"ALL C5 W={clock['views']['ALL']['W_ms']} ms（{pct(clock['views']['ALL']['W_over_E'])}）；"
        f"H+L W={clock['views']['HL']['W_ms']} ms；MAIN W={clock['views']['MAIN']['W_ms']} ms"
        f"（{pct(clock['views']['MAIN']['W_over_E'])}）；"
        f"本轮从 R008 逐槽 parse 复算 ALL C5 W={num(clock['computed_C5_W_ms'],1)} ms，匹配={clock['matches_computed_C5_W']}。")
    add("")
    ac = econ["accepted_HL"]
    add(f"H+L 实际接受 319 的逐槽历史值：ΣW={num(ac['W_total_ms'],1)} ms（参考绑定 {num(ac['W_accept_ref_ms'],1)}、"
        f"未绑定 {num(ac['W_unbound_ms'],1)}）；50/75/100% 可实现="
        f"{num(ac['realizable_ms']['50'],1)}/{num(ac['realizable_ms']['75'],1)}/{num(ac['realizable_ms']['100'],1)} ms。"
        "未绑定 152 个也全部计入，未把它们丢掉。")
    add("")
    ch = econ["cost_views"]["HL"]
    ca = econ["cost_views"]["ALL"]
    cost_rows = []
    for label, d in [("H+L", ch), ("ALL", ca)]:
        cost_rows += [
            [label, "RM全部目标", d["N"], num(d["RM_cost_all"]["sum"],1), num(d["RM_cost_all"]["mean"],2),
             num(d["RM_cost_all"]["p50"],2), num(d["RM_cost_all"]["p95"],2)],
            [label, "RM接受", d["A_RM"], num(d["RM_cost_accepted"]["sum"],1),
             num(d["RM_cost_accepted"]["mean"],2), num(d["RM_cost_accepted"]["p50"],2),
             num(d["RM_cost_accepted"]["p95"],2)],
            [label, "RM拒绝/abstain", d["R_RM"], num(d["RM_cost_rejected"]["sum"],1),
             num(d["RM_cost_rejected"]["mean"],2), num(d["RM_cost_rejected"]["p50"],2),
             num(d["RM_cost_rejected"]["p95"],2)],
            [label, "RM单行", d["N_lines_RM"], num(d["RM_line_cost"]["sum"],1),
             num(d["RM_line_cost"]["mean"],2), num(d["RM_line_cost"]["p50"],2),
             num(d["RM_line_cost"]["p95"],2)],
            [label, "M整图", d["N"], "null", "null", "null", "null"],
            [label, "M-split（独立臂）", d["N"], num(d["Msplit_cost_all"]["sum"],1),
             num(d["Msplit_cost_all"]["mean"],2), num(d["Msplit_cost_all"]["p50"],2),
             num(d["Msplit_cost_all"]["p95"],2)],
        ]
    add(table(["视图", "已记录成本口径", "区域数", "总ms", "均值ms", "P50ms", "P95ms"], cost_rows))
    add("")
    add("成本为 `run_ms`（实际 ONNX 前向 + CTC decode），不含 RGB 预处理、切行、裁图/PNG、拼接、"
        "校验、回退、加载/warmup 及最终在线组装；M 整图无计时，M-split 是独立消融，不能扣入 RM 主路径"
        "后称为部署收益。CPU 筛选成本为 null。")
    add("")
    ns = econ["net_saving"]
    nsa = econ["net_saving_all"]
    add(table(["份额", "H+L 可实现W ms", "H+L 已知RM行前向 ms", "H+L 仅扣已知部分 ms",
               "ALL 可实现W ms", "ALL 已知RM行前向 ms", "ALL 仅扣已知部分 ms", "完整Net Saving"], [
        [f"{p}%", num(ns[str(p)]["optimistic_partial_gap_ms"] + ch["known_RM_cost_ms"],1),
         num(ch["known_RM_cost_ms"],1), num(ns[str(p)]["optimistic_partial_gap_ms"],1),
         num(nsa[str(p)]["optimistic_partial_gap_ms"] + ca["known_RM_cost_ms"],1),
         num(ca["known_RM_cost_ms"],1), num(nsa[str(p)]["optimistic_partial_gap_ms"],1),
         "null（缺 cpu_screening / candidate_cutting / assembly_validation / fallback_switching）"]
        for p in (50, 75, 100)]))
    add("")
    add("表中“仅扣已知部分”仍是**不是净节省**；完整 Net Saving 因缺必要计时为 null，"
        "但已知部分已为负，因此符号是确定的负；不可能声称正收益。"
        f"实际 RM 接管率 H+L={pct(ch['takeover_rate'])}、ALL={pct(ca['takeover_rate'])}；"
        f"覆盖已知 RM 行前向所需历史份额 H+L={num(ch['required_share_known_pct'],2)}%、"
        f"ALL={num(ca['required_share_known_pct'],2)}%，均>100%。"
        f"机械接管率下界（仅假设 W 均值不变）H+L 100%份额={num(ch['be_rate_known_pct']['100'],2)}%、"
        f"ALL={num(ca['be_rate_known_pct']['100'],2)}%，均远高于实际；这不是可实现阈值。")
    add("")

    # Replay
    add("### 3.15 五页原生重放调查")
    add("")
    rep = facts["replay"]
    ro = rep["r006_official"]
    add(f"R006 full-02 官方卡：page_count={ro['pages']}，Overall={ro['overall']}，预测 SHA "
        f"`{ro['predictions_sha256']}`；P0R 导出 ok={ro['p0r_export']['ok']}、fallback={ro['p0r_export']['fallback']}、"
        f"empty={ro['p0r_export']['empty']}。R009 文件级重放 1,646/1,651、缺失 5、changed=0；"
        "这 5 页恰好全部是 fallback，不是 R009 重新发现了 5 个缺页事故。")
    add("")
    add(table(["匿名页", "case/路径", "primary 结果", "P0R 字节/恢复", "原始 primary 完整", "零调用 P0R 复算"], [
        [p["id"], p["case"], p["primary"], f"{p['p0r_bytes']} B；{p['note']}",
         p["original_primary_available"], p["p0r_recovered"]] for p in rep["pages"]]))
    add("")
    add("**本次只读复核。** 用事件对象中保存的原始/恢复响应和 R006 已有离线装配函数重走，"
        "未以最终 Markdown 作为输入、未加载模型、未运行评分器；5/5 页的 P0R 逐字节一致。"
        "XP-1/XP-2/XP-4 的原始 primary `final_json` 可从事件对象恢复；XP-3/XP-5 原始 primary 从未完成，"
        "只有后续恢复的 P0R，且 compat 输出分别含 1、2 个 U+FFFD。R009 索引只读 `response-r*.json`，"
        "漏掉 XP-3 的 7 个 X 组恢复 C5 教师文本（其中 2 个在 Q），全索引 teacher 4,879 accept/8 error；"
        "这不改变 H+L（7 个均在 X），但说明“索引 1,651 页”不等于“重建全部恢复响应输入”。")
    add("")
    add("**三个问题的区分。** ① R006 拥有完整 1,651 页官方 P0R 成绩（是）；② R009 可重建全部原始组装输入"
        "（否：XP-3/XP-5 原 primary 未完成，另有 7 个 C5 恢复教师缺失）；③ R009 具备完整区域替换后官方回放"
        "（否：official=NOT_RUN，未构造替换后的整页 Markdown/新评分）。五页缺失只限制 R009 的原生回放，"
        "不能反推 R006 官方成绩缺页。")
    add("")

    # Section 4
    add("## 4. 本轮验收")
    add("")
    add("*本节即验收判据：原阈值、实际值、分子分母、通过/失败、缺失证据、未执行原因。*")
    add("")
    gate_rows = []
    explanations = {
        "Q>=100": "参考可评槽下限",
        "Q_sources>=30": "独立来源下限",
        "HL_each_evaluable": "H/L 各有可评项",
        "A_q>=30": "可评接管数下限",
        "A_q_sources>=10": "可评接管来源下限",
        "U/Q>=5%": "自主正确接管率",
        "accepted_T_correct>=20": "被接管 T 原对",
        "A_q/A>=50%": "可评接受占比",
        "RM_replay_EM_drop<=1pp": "回放相对 T 的 EM 下降",
        "RM_replay_CER_delta<=0.002": "CER 增量",
        "lost/t_correct<=1%": "原对变错率",
        "critical_lost==0": "关键损坏为零",
        "official_quality_check": "D 官方整页质量检查",
        "75pct_net_space_positive": "75% 情景净空间",
        "D_injection_verified": "D 注入/回退验证",
    }
    for key, g in r["gates"].items():
        if not isinstance(g, dict) or "passed" not in g:
            continue
        actual = g.get("actual")
        if isinstance(actual, dict):
            actual = ", ".join(f"{k}={v}" for k, v in actual.items())
        if "numerator" in g and "denominator" in g:
            actual_s = f"{g['numerator']}/{g['denominator']} = {pct(g['actual'])}"
        elif isinstance(actual, float):
            actual_s = pct(actual) if key in ("U/Q>=5%", "A_q/A>=50%", "lost/t_correct<=1%") else f"{actual:.6f}"
        else:
            actual_s = actual
        gate_rows.append([explanations.get(key, key), g.get("threshold"),
                          actual_s, "通过" if g.get("passed") else "未过",
                          g.get("reason", "—")])
    add(table(["判据", "原阈值", "实际值（分子/分母）", "结论", "缺失证据/未执行原因"], gate_rows))
    add("")
    add(f"**最终：PARTIAL / QUALITY_HOLD。** E 门槛失败于 U/Q、lost/t_correct、critical_lost、"
        "回放 EM；官方回放为 NOT_RUN，75% 净空间为 null/已知部分为负，注入验证 NOT_RUN。"
        "R008 entry=PILOT、A 索引/重放、H/L 参考覆盖、预算硬上限的账面计数通过；但合成保留组协议、"
        "V* 冻结、B1 冒烟/账外尝试和报告一致性存在不合格或未认证项。HOLD 继续。")
    add("")

    # Section 5
    add("## 5. 复现与原始证据摘录")
    add("")
    add("*本节即复现及证据：脱敏命令、代码提交、输入/输出摘要、测试、历史预算与本次新增预算，"
        "原始运行与返修运行分开。*")
    add("")
    add("```powershell")
    add("$P = <Python 3.12 environment with Pillow/numpy/OpenCV/Shapely; audit imports no model runtime>")
    add("$State = <sealed r009-state outside repo>")
    add("$R008 = <sealed r008-run-04 outside repo>")
    add("$Audit = <sealed r009-audit outside repo>")
    add("$Full2 = <sealed R006 full-02 outside repo>")
    add("$GT = <frozen OmniDocBench.json outside repo>")
    add("& $P -B -X utf8 -m unittest tests.test_r009_audit -v  # exit 0")
    add("& $P -B -X utf8 -m scripts.r009.audit.build --state $State --r008-private $R008 --audit-dir $Audit `")
    add("  --full2 $Full2 --gt $GT --base-sha " + r["base_sha"] + " --measured-sha " + r["measured_sha"] + " `")
    add("  --out $Audit/revision_aggregate.json  # exit 0")
    add("& $P -B -X utf8 -m scripts.r009.audit.render --aggregate $Audit/revision_aggregate.json --out-dir reports/r009  # exit 0")
    add("& $P -B -X utf8 -m unittest discover -s tests -v  # full regression, see test table")
    add("```")
    add("")
    add("代码锚点：base/task=`" + r["base_sha"] + "`；本轮 measured/code=`" + r["measured_sha"] + "`；"
        "原实验 head=`" + r["original_experiment"]["head"] + "`；原实验 measured_claim=`" +
        r["original_experiment"]["measured_claim"] + "`；原实验预测节点=`" +
        r["original_experiment"]["pipeline_nodes"]["final_v0_prediction"] + "`。")
    add("")
    add("输入摘要（SHA-256）：")
    add("")
    hashes = r["original_artifacts"]
    add("```text")
    for k in ("index_manifest.json", "c5_reference_private.jsonl", "synthetic2_cases.jsonl",
              "synthetic2_eval.json", "synthetic2_eval.predictions.jsonl", "synthetic2_eval_trim.json",
              "predict_v0.jsonl", "evaluate.json", "replay_audit.json", "ledger.sqlite3",
              "ledger_test.sqlite3"):
        add(f"{k}: {hashes[k]}")
    add("```")
    add("")
    add(f"模型/配置/字典 SHA：`{versions['original_model_sha256']}` / "
        f"`{versions['original_config_sha256']}` / `{versions['original_charset_sha256']}`。"
        "原 REPORT 的 results.json 与 REVIEW.md sha 已在 §1 记录；新文件由同一 aggregate 生成。")
    add("")
    tests = r.get("tests")
    if tests:
        add("**测试回执。**")
        add("")
        rows = []
        for x in tests.get("commands", []):
            rows.append([x.get("command"), x.get("executed"), x.get("tests", "null"),
                         x.get("passed", "null"), x.get("failed", "null"),
                         x.get("errors", "null"), x.get("skipped", "null"),
                         x.get("not_executed", "null"), x.get("exit_code", "null")])
        add(table(["命令/范围", "实际执行", "run", "pass", "fail", "error", "skip", "未执行", "exit"], rows))
        add("")
        if tests.get("note"):
            add(tests["note"])
        add("")
    else:
        add("**测试回执。** 未提供测试回执；这不等于测试通过。")
        add("")
    budget = econ["budget"]
    add("**历史主账本（只读，不返还）与本次新增。**")
    add("")
    brows = []
    for x in budget["limits"]:
        brows.append([x["kind"], x["cap"], x["used"], x["ok"], x["error"], x["balance"]])
    add(table(["kind", "上限", "实际 units", "ok", "error", "余额"], brows))
    add("")
    add(f"主账本总 units={budget['total_units']}；真实模型输入/forward/batch 均为 "
        f"{budget['real_model_inputs']}（whole 4,887 + regional 8,423 + equal 12,765）；"
        f"47 个 predict errors 全部为 M-split 预处理 `model_ValueError`，不是前向失败；"
        "真实模型调用的 stop/result 均为 ok，无重试。历史合成 3,386=478 error（已预占、不退还）+ r2 672 + "
        "r3 1,118 + r4 1,118；主账本没有 probe 行。"
        f"测试账本 `ledger_test.sqlite3` 另有 1 个同槽 synthetic inflight（未闭合）；"
        "其是否完成前向 UNKNOWN。B1 冒烟没有受控已计费记录，调试脚本是否实际调用 UNKNOWN。"
        "本次返修新增模型调用=0，新增官方评分=0，未增加任何预算或返还失败占用。")
    add("")
    add(f"证据：账本只读 SHA `{budget['ledger_sha256']}`；测试账本 SHA `{budget['test_ledger_sha256']}`。"
        "历史主账本绑定存在多个 bound 值；本轮没有重建、补造、改表或启动新账本。")
    add("")

    # Section 6
    add("## 6. 失败与反例")
    add("")
    add("**保留的原实验失败。** QUALITY_HOLD；E NOT_RUN；HL A_q=167/U=37/lost=33/critical=23 未过阈值；"
        "共 478 个合成输入被计 error 且不返还；r4 白边分支未采用；5 个恢复页缺原始 result.json/P0；"
        "原报告 measured_sha 与 P0.1 硬编码矛盾。")
    add("")
    add("**最小可公开合成反例（冻结 policy0/quality；虚拟行框、置信度 1.0；无 OCR）。**")
    add("")
    rows = []
    for i, x in enumerate(synth["minimal_counterexamples"], 1):
        rows.append([i, " / ".join(x["lines"]), x["gt"].replace("\n", "\\n"), x["joined"].replace("\n", "\\n"),
                     "失败" if not x["final_exact"] else "成功",
                     x["decision"], "否" if not x["critical_exact"] else "是"])
    add(table(["#", "输入行", "GT", "原拼接", "严格EM", "decision", "critical一致"], rows))
    add("")
    add("**已确认的根因（CONFIRMED）。** "
        "① `join_lines` 不产生换行，Oracle 0/240；② 合成字体缺字使 162/240 正例 GT 不可达；"
        "③ split×行数混杂、保留组重复打开、白边 r4 未采用但额外计费；④ 真实 accepted 167 中仅 37 全对、"
        "lost 33、critical 23；⑤ 预处理非官方等价，2048 上限制造全部 47 个 M-split 预检错；"
        "⑥ 成本即使只扣 RM 行前向也为负；⑦ 旧报告矛盾来自生成器硬编码；⑧ R009 索引漏 7 个恢复 C5 教师文本；"
        "⑨ R006 完整官方 P0R 但两页原 primary 不可恢复。")
    add("")
    add("**假设/未确认（LIKELY 或 UNKNOWN）。** "
        "预处理 PIL/cv2/ceil/floor 对识别错误的贡献是 LIKELY，但无 A/B 时幅度 UNKNOWN；"
        "真实 accepted 130 个错误中拼装、连字符、中英边界、数字/单位各自贡献，因真实无逐行 GT 而 UNKNOWN；"
        "XP-3/XP-5 若重新推理能否恢复干净 primary UNKNOWN；B1 调试脚本是否执行、47 个 M-split 行若允许"
        " 3200 宽是否会被接受/正确 UNKNOWN。")
    add("")
    add("**尚未解决/不能在本轮解决。** R006 两个 PEG 页非法 UTF-8 恢复限制；R009 完整 1,651 页替换后"
        "官方 Markdown/分数未运行；无 E 实机、无新 GPU/显存/端到端计时；V* 冻结与 R008 读取顺序无"
        "独立时间证据；真实逐行 GT 缺失；CPU 筛选/切行/组装/回退计时缺失。以上保留为限制，不以删除"
        "失败段落或事后补锁解决。")
    add("")

    # Section 7
    add("## 7. 结论与下一步")
    add("")
    add("*本节即技术结论与下一步，用数据回答主审问题。*")
    add("")
    add("**1. 当前最主要的失败来自哪里？**")
    add("")
    add(table(["因素", "证据与判断", "证据等级"], [
        ["Simulator/GT", "162/240 正例至少一行实际缺字、GT 却写中文字符；开发无 4 行、保留全为4行；"
         "保留组多次揭示。对合成错误是首要数据原因。", "CONFIRMED"],
        ["切行规则", "230/240 正例提出且 230/230 行数正确、无切穿；10 个 4 行因 edge 拒绝。合成主因不是切错；"
         "真实 M-split/RM 质量对比不支持Rules增量。", "CONFIRMED（切行正确性受留白IoU口径限制）"],
        ["图片预处理", "PIL BILINEAR/ceil vs 官方 cv2 INTER_LINEAR/floor；2048上限触发47错误。"
         "影响真实输入数值但因果份额未测。", "差异CONFIRMED；质量贡献UNKNOWN/LIKELY"],
        ["OCR模型", "434可判读合成行 EM=0、CER=58.4%、无可靠高置信行；真实 accepted EM22.2%、CER5.86%。", "CONFIRMED"],
        ["字典/CTC", "18385类、blank0、追加space、Softmax概率、CTC/置信度与官方逐项一致；无fatal缺陷。", "CONFIRMED"],
        ["区域拼接", "Oracle0/240、88/88接受无换行；真实accepted换行解释0例、空格最多解释8例。", "CONFIRMED（代码）；真实主导性CONFIRMED否定"],
        ["置信度/接受", "S2 88正例全错+H88、S0全拒；真实接受167仅37正确。阈值与接受规则需重做。", "CONFIRMED"],
        ["经济性", "接受ΣW50.984s；RM全部行前向289.147s；完整Net Saving null但部分差额为负。", "CONFIRMED（负号上界）"],
    ]))
    add("")
    add("**2. 若逐行识别全部正确，拼接能有多高？** " + f"合成严格 EM = **{o['em']}/{o['n']}**；"
        "CER=1.933%（480 个换行编辑），拒绝 0；240/240 的关键投影变化；所有失败都只差换行。"
        "程序不可能达到目标，必须先修复行界协议。")
    add("")
    add("**3. 若切行完全正确，模型识别能力如何？** "
        "230 个切行正确正例中可判读 434 行：0/434 EM、CER 58.4%、平均置信度 .621；"
        "5 个最小反例同时说明模型误差与拼接误差可以叠加。真实已接管的 EM 22.2%/CER 5.86% "
        "看似好于合成，但接受样本经过强选择且无逐行 GT，不能据此称模型已达标。")
    add("")
    add("**4. RM 相对 M-split 是否有真正增量？** " + f"在共同 Q 上同时正确 {oi['pairwise']['M_split&RM']['both_correct']}、"
        f"RM-only {oi['pairwise']['M_split&RM']['only_second_correct']}、M-split-only "
        f"{oi['pairwise']['M_split&RM']['only_first_correct']}；M-split 43 正确/47 lost/26 critical，"
        "RM 37/33/23。没有质量或安全上的支配性提升；合成M-split未运行。答案是：**没有足够证据。**")
    add("")
    add("**5. RM-open 候选是否足以支撑 5%？** "
        f"Q 上有 {oi['open_correct']} 个正确，U/Q={pct(oi['open_correct']/targets['Q'])}，"
        "只比 71 个门槛多 2 个；用 GT 的全保留 Oracle 可在 Q 上满足质量阈值，"
        "但不是可部署策略，且有 781 个未绑定接受无法判正确、成本为负。所以：**仅作数学上界，"
        "现有候选质量不足以证明真实可部署接管。**")
    add("")
    add("**6. 多少能靠确定性代码修复，多少需要模型？** "
        "确定性部分：报告冲突/字典/CTC无待修；换行拼接对 Oracle 240/240 是确定性的，但实际88例没有"
        "任何一例行全对；2048限制只影响M-split，可确定修复；合成缺字/保留组/行界是真值协议修复。"
        "模型能力部分：45个可读合成正例的全行错误、真实130个错误接受中的至少122个；"
        "真实错例无逐行GT，不能把剩余错误精确分到模型/预处理。")
    add("")
    add("**7. 是否已证明 Rules + Small Specialized Model 有经济价值？** 没有。"
        "没有正确率/损失门槛通过，没有官方回放，没有E；历史可归属 50.984 s 小于全部RM行前向 "
        "289.147 s；且真实失败无法通过继续降阈值解决。")
    add("")
    add("**8. 下一轮唯一优先建议。** 见下。")
    add("")
    add("### 下一轮唯一优先建议（仅建议，不启动 R010）")
    add("")
    add("**优先问题：重建 Simulator 与 GT/行界组装协议，并以 Oracle=100% 作为任何新模型实验的入口门。** "
        "不是继续调置信度，也不是先在坏模拟器上做更多模型/阈值试验。")
    add("")
    add("- **根因证据与预期收益。** 当前 162/240 正例含缺字、246/720 行不可判读、开发/保留行数完全混杂、"
        "保留组多次打开；Oracle 逐行完美仍 0/240。重建字形覆盖（必要时字体回退/逐字覆盖检查）、"
        "每 split 2/3/4 均衡、行级真值与严格区域 GT、生成器/案例摘要绑定像素、newline-preserving 组装、"
        "Oracle 断言和一次性保留揭示，可消除 43/88 的坏 GT 归因歧义和整个学习信号的结构性错误。"
        "直接预期是数据可信与 Oracle 240/240，不是直接宣称真实 C5 准确率增加。")
    add("- **潜在风险。** 修 Simulator 不能自动提升真实OCR；可能继续产生与真实文档分布不符的容易样本。"
        "不得把合成 Oracle 门当真实泛化，也不得用 H/L 再调参；旧 R009 的 43/88、47 等发现应作为固定反例保留。")
    add("- **最小可验证实验。** 先仅重建合成数据/协议并运行 Oracle 与单测，**新增模型调用 0**；"
        "若之后主审另批，先只在开发组做一次冻结小模型基线，最多 240×4=960 个行输入 + 240 个整图输入 "
        "=1,200 输入上限，不运行保留组、不训练、不跑官方评分；保留组在 V0 锁定后仅一次揭示。")
    add("- **建议保留的对照组。** 旧 R009 封存 360 例/旧 88 例作为负对照；T=原 PaddleOCR-VL-1.8 区域输出；"
        "S0、M 整图、M-split、RM-open 保持独立；真实 H/L 仅作为已封存外部复核，不作为调参。")
    add("- **未来独立验收方法。** 字体覆盖 100%、每 split 行数/字体/负类预先平衡；GT 与渲染逐字符绑定；"
        "Oracle strict EM 100%；保留组访问只记录一次且发生在 V0 冻结后；源级分层 CI、严格主指标不变、"
        "T 基线 CER 存在性校验；真实 C5 新实验另行审批，且不得复用 R009 H/L 开发。")
    add("")
    add("**本轮维持 PARTIAL / QUALITY_HOLD，提交独立主审；不合并，不启动 E，不启动 R010。**")
    add("")
    return "\n".join(out).rstrip() + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--aggregate", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        aggregate = json.loads(args.aggregate.read_text("utf-8"))
        markdown = build_markdown(aggregate)
        if len(markdown.encode("utf-16-le")) // 2 > 59000:
            raise ValueError("REVIEW.md exceeds 59,000 UTF-16 units before submit block")
        args.out_dir.mkdir(parents=True, exist_ok=True)
        # results.json is the exact aggregate object that generated the Markdown.
        (args.out_dir / "results.json").write_text(
            json.dumps(aggregate, ensure_ascii=False, allow_nan=False, indent=2) + "\n",
            encoding="utf-8", newline="\n")
        (args.out_dir / "REVIEW.md").write_text(markdown, encoding="utf-8", newline="\n")
        print("R009_AUDIT_RENDER", {
            "utf16_units": len(markdown.encode("utf-16-le")) // 2,
            "results_bytes": (args.out_dir / "results.json").stat().st_size,
            "review_bytes": (args.out_dir / "REVIEW.md").stat().st_size,
            "base_sha": aggregate["base_sha"], "measured_sha": aggregate["measured_sha"],
        })
        return 0
    except Exception as exc:
        print("R009_AUDIT_RENDER_STOP", type(exc).__name__, str(exc)[:500], file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
