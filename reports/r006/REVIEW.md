# R006 · OmniDocBench-ROCm 官方评分与五页恢复 · 第 2 次送审

状态 PARTIAL

第 2 次送审，取代 head `4ea6125939d3ce88ddaee904b89665130731afc0`（原审 REVISE）。本轮只做离线收尾：不重跑模型、不重开官方评分、不改策略或数据。审计代码与测试先独立提交为 `ee1a91421b54aa728e3cca9456191434473817dc`，随后只改 `reports/r006/`；原采集/裁判/评分版本仍为历史原值，不混作本次实测。

## 1. 版本与范围

| 项 | 本次核实 |
|---|---|
| 任务 / 父任务 / 原受审 | R006 v4；PR #9；`experiment/r006-xtx` → `docs/r006`；原受审 head `4ea6125939d3ce88ddaee904b89665130731afc0`，原 measured `7e687baa68f38c3fd8063666eb4814b1b07d870a`。 |
| base_sha | `8609dc19ffd8616f084c127857990f4d0de7efc3` |
| 原 measured_sha | `7e687baa68f38c3fd8063666eb4814b1b07d870a`（原采集、表格裁判与 bootstrap；保留） |
| 本次审计 measured_sha | `ee1a91421b54aa728e3cca9456191434473817dc`（仅新增 `scripts/r006/closeout.py` 与 `tests/test_r006_closeout.py`；之后只改报告目录） |
| 原采集代码 | 五页追加轮与 `full-01` 起于 `f4e78a0`；`full-02` 前 138 页起于 `cbda5eb`，第 138 页离线归因修复后 1,513 个未占槽位在 `e016d16` 续跑；两者均写入 `run.json`。 |
| 本次授权与边界 | 用户本次派工明确允许离线核对、补审计代码、更新原 PR #9 并回读；不授权重跑 R006、不授权额外全量/重复全量、不授权调参、不合并、不在本 PR 推进 R008。 |
| 审计范围 | 只读私有台账、五页与全量 trace、封存 P0R、官方评分卡、九臂首轮表格输出、GT 聚合。仅输出聚合、哈希和结构摘要；无原件外传。审计没有模型调用，也没有评分器调用。 |
| 平台与数据 | 原推理为 Windows + RX 7900 XTX，PaddleOCR/PaddleX 3.8.0、llama.cpp b9884；评分在 WSL2 Ubuntu 24.04.3 LTS、Python 3.11.18。OmniDocBench v1.6_full，GT SHA-256 `a45cd84b04ad8b793e775089640e6b681209abea33ead54c1828ddca35fae496`，1,651 页。 |
| 状态 | **PARTIAL**。工程里程碑（S0–S4，限定接受）证据已核实；S5 未完成，S6/S7 只是冻结输出的负结果观察，且 Z 隔离不能认证。没有代签 ACCEPT。 |

## 2. 上轮意见处理

### P0-1 台账、五页终态、P0R 恒等回放与额外调用

**先对账，不按旧算术改数。** 持久台账 `events.jsonl` 有 1,849 个唯一 claim，`slots/` 1,849 个文件，`results/` 1,848 个文件；逐阶段份额为 `3 + 5 + 5 + 5 + 180 + 1,651 = 1,849`。原报告 `1,854` 是报告算术错误，**没有**未解释的第 5 组占用页、孤立调用或额外全量；修订值为 **1,849**，不是把实耗强行凑成旧值。授权上限仍为 `1,664 + 5 + 1,651 = 3,320`；`full-01` 的 1,471 个未启动槽位永久保持未启动，不得结转。

| 阶段 | claim 槽位 | result | trace | 最终终态（ok/自然空/error） | 首遍 HTTP | SDK attempt>1 | 恢复 HTTP | CLI compat | 总生成调用 | 超首遍额外调用 | request skipped |
|---|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|
| 合成预热 | 3 | 3 | 3 | 3/0/0 | 3 | 0 | 0 | 0 | 3 | 0 | 0 |
| 五页首验 | 5 | 5 | 5 | 1/0/4 | 31 | 4 | 2 | 2 | 35 | 4 | 12 |
| 五页同组复验 | 5 | 5 | 5 | 1/2/2 | 31 | 4 | 2 | 2 | 35 | 4 | 12 |
| 授权追加五页 | 5 | 5 | 5 | 3/2/0 | 31 | 4 | 15 | 2 | 48 | 17 | 13 |
| 正式 `full-01` | 180 | 179 | 179 | 178/0/1 | 2,001 | 0 | 0 | 0 | 2,001 | 0 | 0 |
| 正式 `full-02` | 1,651 | 1,651 | 1,651 | 1,649/2/0 | 30,569 | 4 | 15 | 2 | 30,586 | 17 | 13 |
| **合计** | **1,849** | **1,848** | **1,848** | **1,835/6/7** | **32,666** | **16** | **34** | **8** | **32,708** | **42** | **49** |

计数口径：`request.begin` 事件覆盖首遍及全页/扩裁恢复的 HTTP 请求，不等于全部生成调用；PEG 的 resume HTTP 13×2=26 次与 raw multimodal CLI 8 次不出现在 `request.begin` 中，必须由 trace 的 `resolved`/`extra.recovery` 合并。合计 HTTP 32,700 次（含 SDK 重试 16 次），CLI 8 次，总生成 32,708 次；超过主请求 42 次 = 全页 4 + 扩裁 4 + PEG resume 26 + CLI 8。`full-01` 有 1 个已 claim、无 trace 的页（180 个 claim，179 个 trace/result；该中断页保留 10 个已开始请求、9 个响应与 1 个未闭合请求，未补发）；`full-02` 最初停在第 138 个已 claim 页（138 claim、137 trace），随后以 0 模型调用的离线归因修复闭合该页，再只续跑 1,513 个未占槽位，最终 1,651 trace、0 失败。历史失败均保留。

**第二轮五页终态修正。** 第二轮不是“1 个恢复非空、0 个空、2 个错误”，而是 **1 ok + 2 natural_empty + 2 error = 5**。当时两个自然空页尚无独立封存后证明，记为 `natural_empty / independent proof not issued`，不能作为严格空通过，也不能借用第三轮证明。第三轮才正式达到 5/5，并有 2 个独立空页证明（proof SHA-256 `f5bd7252…467cdc`）。第三轮与 `full-02` 的五页再次闭合如下；第三轮追加调用 17 次（全页 1 + 扩裁 1 + PEG CLI 2 + PEG resume 13 HTTP），`full-02` 的 5 个回退页同样是 17 次。

| 轮次 | 五页结果（均按匿名 case） | 第二/第三轮关键恢复证据 | 独立空证明 |
|---|---|---|---|
| 首验 | `NO_BOX error`、`EMPTY_RESPONSE error`、`PEG_500 error`、`IGNORED_ONLY ok`、`PEG_500 error` | 两个 PEG 的主路径 state 分别 `ok 1 / peg500 1 / aborted 1 / skipped 12`（16 boxes、15 obligations）和 `ok 21 / peg500 1`（86 boxes、22 obligations）；各 1 次 compat CLI 失败（completion）；第一页 13 个义务未响应，第二页 0 个未响应；`IGNORED_ONLY` 0 次模型调用 | 未签发 |
| 同组复验 | `NO_BOX natural_empty`、`EMPTY_RESPONSE natural_empty`、两个 `PEG_500 error`、`IGNORED_ONLY ok` | 两个 PEG 各 1 次 compat CLI 失败（missing_marker）；第一个 PEG 仍余 13 个未响应义务，第二个 PEG 主路径 21 个 ok 已保留 | 未签发 |
| 追加五页（接受轮） | 两个 `natural_empty ok`、两个 `PEG_500 ok`、`IGNORED_ONLY ok` | PEG#1：1 compat CLI（1 token，1 个 U+FFFD 替换）+ 13 次 resume HTTP；PEG#2：1 compat CLI（261 tokens，2 个 U+FFFD 替换）+ 21 个 reuse，0 次额外 resume；全页 1 次、扩裁 1 次、页眉 0 次新调用 | 2 页签发；通过 5/5 |
| `full-02` 回退页 | 同一 5 个 case：2 `natural_empty ok` + 2 `PEG_500 ok` + 1 `IGNORED_ONLY ok` | 与第三轮相同的 16/15 与 86/22 boxes/obligations、相同的 compat+resume、全页/扩裁各 1；全部在 continuation 段，独立空页证明已签发 | 2 页签发 |

raw multimodal CLI 语义已单列：它是同模型、同投影器、同图、同 prompt 文本/模板与采样设置的 single-turn 传输；`compat.py` 保存原始 CLI stdout 并校验 prompt token 数，不能改写提示或从多个响应挑优。两次 PEG 的 CLI 成功响应分别含 1/2 个无效 UTF-8 替换字符（U+FFFD），已保留在最终输出并以替换字符计数披露；首轮/复验的原始 stdout 如果无法按固定帧解析，就仍记 error，离线 salvage 结果只作诊断，未替换封存轮次。

**显示名和 771/766。** 表格九臂的内部键 `P0` 实际从封存 P0R 读入并逐字节回放，不是独立原生 P0 重跑；显示名改为 **`P0R 恒等回放`**，旧键保留。全量共 771 个预测表块：研究三指标只看 Z/H/L/Adapt 的 766 个，X 另有 5 个被排除（X 有 5 个 GT 表）；研究范围内 660 个 GT 表中 656 匹配、4 未匹配，额外预测表块为 110。原文“0 额外”仅能表示“相对 P0R 新增额外表块 0”，不能抹掉这 110 个存量额外块。

### P0-2 未回答的问题、适应成本与揭盲时序

研究状态改为 **PARTIAL**，S5 单列为 **NOT_COMPLETED**：未在 Z 揭盲前生成 120 个新源域 S 来源；看到 Z 后不能补造首次资格，sim2real gap 保持 `N/A`，未用 R005 历史合成值替代。ZG-bind 因 0/766 预测表有表头证据、GT 仅 33/660 有表头证据、语义可判格均为 0，保持不可估计。

| 成本项 | X 五页工程反馈 | 表格 Adapt | 可核合计 / 说明 |
|---|---:|---:|---|
| 页面槽位 | 15（3 轮 × 5） | 47 页 / 34 来源组（38 有表页，52 表） | X 不多占正式 1,651 槽位；Adapt 未超 40 组 |
| 可执行策略/传输修改 | **4**：自然空处理、PEG raw multimodal CLI、CRLF 帧解析、PEG 全义务续办 | **0** | 4 + 0 = **4**；X 期间纯记录器修复 0 |
| 墙钟 | 首验失败结束到接受轮结束 **1,803.852 s**；3 轮进程墙钟 126.679 s；其中等待用户授权未仪器化 | 记录窗口 79.298 s；从最早可见 Z 输出到 V* 锁 **775.981 s** | 均未超适用窗口；token/人工/CPU 秒未仪器化，保持 null |
| 生成调用 | 3 轮总 118（额外 25 = 4+4+17） | 表格臂模型调用 0 | X 的 4 次修改不是表格策略修改 |
| 表格输出改动 | 0 | 0（V*=V0） | 冻结九臂输出在 Z-01 前已锁定 |

X 的 4 个可执行变化来自 3 个提交：`7bb394d` 含自然空终态/0 字节接受与 PEG raw multimodal CLI 两个独立行为；`a38b1b1` 修 CLI stdout CRLF 帧；`c700333` 在单区域 PEG 失败后继续处理剩余义务。`cae48c7` 只更新预注册记录，不另计一次可执行变化。`full-01`/`full-02` 事故后的记录器/适配器修复（`874145d`、`8163387`）发生在 X 之后，不是 X 反馈修改，也不冒充表格策略修改。单次修改对应一个实际实现行为，不以 Git 提交数替代。

**可核查 UTC 时序。** 以下为文件/运行记录的时间；文件可见不等于已读，但本轮没有访问日志可以证明未读。

| UTC（2026-12-31） | 事件 |
|---|---|
| 04:56:28.940 | `full-02` 开始；此前输入与指纹已固定（`fingerprint.json`） |
| 11:33:29.275 | `full-02` 运行结束；1,651 页封存 |
| 11:36:33.100 → 11:52:13.674 | P0R 官方评分独立运行，退出 0；P0R 卡变为 REVIEWED（文件时间 11:55:00.677） |
| 12:09:41.902 | 九臂首轮输出锁（P0/P2/A/B/F/V/F+recheck/V0/D） |
| 12:10:18.597 → 12:26:05.863 | V0 独立官方评分运行（在 Z-01 之后仍在跑） |
| **12:16:06.763** | **Z-01 第一次产生可见 Z 汇总/日志** |
| 12:27:00.218 | V0 卡 REVIEWED（在 Z-01 之后） |
| 12:27:30.002 / 12:27:39.702 | Z-02 / Z-03 汇总；两者逐字节相同 |
| 12:27:43.445 | 原报告记录的 Z lock 与 `adapt_feedback_start_utc` |
| 12:28:04.453 | Adapt 汇总 |
| 12:29:02.744 | V* 锁定为 V0（0 修改、复用 V0 卡） |
| 12:29:28.182 | H/L 首次汇总 |
| 12:30:29.902 / 12:38:46.553 | 三指标汇总 / 独立指标裁判报告 |

**隔离降级（必须披露）。** Z-01 在正式 Z-03 锁前 11 分 33 秒已生成可见 Z 指标，故不能把 `12:27:43` 当作首次 Z 可见时间；从首次可见 Z 到 V* 锁为 775.981 s（仍小于 120 分钟）。Z-01 的评审输出还把所有九臂（包括 P0R 恒等回放）标为 `changed_vs_P0R=1`、`changed_cell_instances=72`，而 Z-02/Z-03 将同一错误归因修正为 0；Z-02 与 Z-03 的 summary SHA-256 均为 `6d8bedf8…9e71c`，Z-01 为 `e2ede1f2…be96`，九臂核心 ZG 数值未变。即：Z-01 输出可见，且裁判在 Z-01 后被修改过。冻结九臂输出锁早于 Z-01，未观察到 Z 后改策略或改表输出；但没有读访问审计，无法证明未读 Z-01，且 V0 官方卡在 Z-01 后才出现，因此 **不能认证协议隔离**。S6/S7 结论降为冻结输出上的负向观察，不能作为干净的首次迁移/适应证据。H/L 在 V* 锁后才汇总；未用 H/L 改表策略。

### P0-3 表格规则为何没有生效：逐级计数、上限与实现核验

**输入/识别。** 研究范围内 660 张 GT 表（全体 665 张，X 的 5 张单列）：656 个按冻结 P0R 多边形一对一匹配、4 个漏配（87 个 GT 格）；研究范围 766 个 P0R 预测表块（全体 771 个，X 的 5 个不进入三指标裁判），其中 110 个额外预测块（Z 4、H 94、L 10、Adapt 2）。全部 771 个预测表块都有可用裁图、原始响应、可解析 OTSL 并完成导出：九臂表记录无 skipped，P0 输入均可解析，P0 恒等回放输出 SHA 与封存 P0R 一致。656 个匹配表的有效输入链完整；4 个漏配 GT 表无可修上限，单列在分母外。

**宽松与收紧的可修上限（仅裁判，不用于选策略）。** 在匹配表的 43,568 个 GT 格中，P0R 原正确 36,049；其余 7,519 个错误格（4 个漏配表另有 87 格，全体合计 7,606）。按整格规范化字符串计数，先做宽松多集配对 `Σ_v min(count_pred(v), count_gt(v)) − 原正确格`，再依次施加同跨度签名、同固定行与跨度签名；均保留整格字符串，不把人为拆并计为可修。

| 切片 | GT 表 / 匹配 | 匹配 GT 格 | 原正确 | 宽松整串上界 | 同跨度上界 | 同行同跨度上界 | 原全对 / 宽松全对上限 / 同跨度 / 同行同跨度 |
|---|---:|---:|---:|---:|---:|---:|---|---|
| Z | 173 / 172 | 11,107 | 9,942 | 128 | 98 | 0 | 41 / 41 / 41 / 41 |
| H | 282 / 279 | 21,334 | 17,171 | 1,679 | 1,610 | 30 | 65 / 67 / 65 / 65 |
| L | 153 / 153 | 7,725 | 6,258 | 288 | 248 | 25 | 62 / 62 / 62 / 62 |
| Adapt | 52 / 52 | 3,402 | 2,678 | 170 | 160 | 0 | 11 / 11 / 11 / 11 |
| **合计** | **660 / 656** | **43,568** | **36,049** | **2,265** | **2,116** | **55** | **179 / 181 / 179 / 179** |

整串计数中，缺串格实例 5,254、多串格实例 5,385（不是字符编辑距离）；宽松额外 2,265 = 唯一串额外 1,386 + 重复签名配对 879（重复/歧义不等于可唯一重排）。匹配表的首个失败层级：179 原全对、65 表有额外预测锚点、24 表首个错误为缺失锚点、3 表为跨度错、385 表为纯文本错；另有 4 表漏配。P0R 的 7,519 个已匹配错误格按首个原因分为：纯文本 6,672、跨度 305、缺锚点 542。上表最紧上界仍只有 55 格/0 个新增全对表（H 30、L 25），说明大量错误不是“缺格重排”就能修；这是机会上界，也不是算法成功率。

**候选与拒绝。** P2/A 的 `abstain` 为空/有可执行报告 87 表（其中 153 表有 action 记录，但最终只形成 **2** 个真实变更输出，且都在 H）；这 2 个表进入 B 后全部被拒（2 表都有 width 原因，共 21 个 width 分量；1 表有 cluster 原因，共 21 个 cluster 分量），没有进入 F/V/灰度回查的下游验证。F、V、F+recheck、V0 各有 2 个候选到达 B 检查，但 0 个通过 B、0 次真实图像字形核验、0 改动。D 共处理 771 表：336 为 `unsupported_shape_or_merged`、7 `no_candidates`、54 `too_many_candidates`（每表记录到 121 个即停止生成）、374 `no_candidate_verified`；记录生成候选总计 17,210（其中 54 表超限后的 6,534 个未进入逐候选检查），10,676 个候选被逐项检查，0 个采纳。两张受损 H 表的匿名结构：一张 42 行 × 3 列无边合并，动作含 `width-permuted 2`；另一张 37 行 × 14 列、无跨行/列合并，动作含 `header re-ordered`。两表合计观察到 6 个原正确格变错（含 2 个关键格）、修复 0。

**F/V/灰度回查实现核验。** 实际后端是 `scripts.r006.glyph_backend.TemplateBank`（归一化梯度方向直方图 + 前景密度模板，无网络、无 ML 框架依赖），不是外部神经字形模型；代码文件 SHA-256 `251150be…9c7e6`，`GLYPH_PARAMS` 摘要 `ca3b290f…09d03`，D 参数摘要 `2dbd41fb…aad93`；运行时实际加载 10 个系统字体、71 个字符、4 个字号，共 2,840 个模板（`max_group=3`）。真实图片调用：F/V/F+recheck/V0 为 **0 次**（从未到达该分支）；D 有 22 表、427 个候选进入字形验证，**0 采纳**。没有保存过像素扰动负控结果，本项保持 null；只有已有的合成字符/倒置候选测试和合成回查测试，它们不是真实图片验证（本次审计发生在真实集揭盲之后，故不把事后合成测试冒充事前资格）。因此“F/V/灰度回查在当前冻结真实输入上无效”不能外推为“字形核验或合并表头修复本身无效”；B 后无样本进入验证，下游未真正受测，K=0，也不比较不同改写方案优劣。

### P1 评分、分组、时间与复核信息

**官方评分卡与运行凭据。** P0R 与 V0 两张卡均为 REVIEWED，均 page_count=1,651；CDM sample_count=2,352、TEDS sample_count=665；CDM/TEDS 的 timeout_case_count、error_case_count、exception_case_count 均为 0；两张卡均记录 1 次 `quick_match_timeout` 回退（阈值 quick 300 s、page 420 s、TEDS 120 s），没有跳过评分；`metric_result.json` 与 `stage_execution.json` 两臂逐字节相同，`run_summary.json` 仅 `save_name` 不同；六项数值一致。平台 `OmniDocBench-ROCm` commit `1abd8bee5f09e59eb659028649287d2a78a8b9ab`，上游官方评分器 commit `2b161d010d2e3aff77a0edef359ea3a6411d23cd`，bridge SHA `fe81ad75…72374`、metrics SHA `4d220b00…55ba7`；运行环境 WSL2 Ubuntu 24.04.3 LTS、Python 3.11.18、lxml 4.9.1、scipy 1.10.1。P0R 评分进程 11:36:33–11:52:13（exit 0），V0 独立重评分 12:10:18–12:26:05（exit 0）。V* 复用 V0 的依据另列：0 次策略修改，策略/配置/预测/统计与 V0 相同（预测 SHA `5916b9a0…fa3c`，stats SHA `7cffc7c4…0c10`），故显式复用 V0 卡，不虚构独立 V* 评分。

**字节恒等与第 138 页。** `full-02` 的 1,646 个 identity 页，逐页 `P0.md` 与 `P0R.md` 字节相同（1,646/1,646；聚合摘要 `92dc92b4…f296`）；1,651 个封存 `P0R.md` 与导出的 1,651 个文件逐字节相同。第 138 页的 21 个区域：修复 receipt 的 `raw_results_regions`、`trace.resolved` 键集合、21 个 `response-r*.json`、21 个 repair request 事件完全一致；21 个 request_id 唯一、21 个 response hash 唯一、21 个 `response ok`、0 个未闭合区域、全非空，绑定摘要 `7d32d62d…c19b`；原事件/对象/P0.md/result.json 未被改写。

**分组与单侧上界口径。** 933 个来源在固定 manifest 中各只属于一个切片（0 个跨切片）；按表裁判有行的来源计，Z 104 组、H 139 组、L 70 组、Adapt 34 组。Adapt 的 34 是“有 GT 表的来源组”，不是全部 40 个上限组；其中只有 31 组至少有原正确格可作回归率分母，只有 8 组至少有原全对表。单侧 95% 上界 `1−0.05^(1/n)`：Z 104→0.02839（表级 29→0.09814），H 139→0.02132（30→0.09503），L 70→0.04189（19→0.14587），Adapt 31→0.09211（表级 8→0.31234，因此 0.09211 不能按 34 反推）。这解释了原表推理不一致。零差异 bootstrap 区间 [0,0] 只描述同输出的样本，不证明改写安全。

**分段计时、采样覆盖与峰值。** `full-02` 前 138 页：墙钟 537.558 s（从 run 开始到 incident stop），逐页 `ms+recovery_ms` 和 510.332 s、均值 3.698 s、P50 3.364 s、P95 6.018 s、最大 7.063 s；采样 5,302 点、中位间隔 100.333 ms、最大空档 105.900 ms、名义间隔覆盖约 1.0003（样本抖动）、峰值 4,913.35 MiB、空闲中位 1,422.62 MiB。后 1,513 页：`elapsed_s` 10,988.450 s，从 `continuation_started_utc` 到 `finished_utc` 的墙钟 11,005.718 s，差值 17.268 s；代码在 `elapsed` 计时结束后还要校验 commit、重新指纹模型/配置并写收尾字段（`capture.py` 1001–1019 行），故 17.268 s 不是未记账页面时间。逐页和 10,666.391 s、均值 7.050 s、P50 5.434 s、P95 18.072 s、最大 63.797 s；采样 109,470 点、中位间隔 100.339 ms、最大空档 124.027 ms、名义覆盖约 1.0001、峰值 8,091.87 MiB、空闲中位 1,441.45 MiB（两段均 `variable_idle`）。两段之间没有连续采样，故不把 8,091.87 MiB 宣称为全程连续峰值；它只是两个分段观测峰值的较大者（第一段峰值单独为 4,913.35 MiB）。

**测试与复现命令（无模型、无评分）。** 在干净 audit measured `ee1a914` 上：完整 `python -B -X utf8 -m unittest discover -s tests -p test_*.py` 运行 318 项、跳过 5、其余 **313 通过**（不是“313 项全部通过含跳过”）；support 47 项 OK；新增 closeout 5 项 OK；`paired_metrics.py --test` PASS。原 measured `7e687ba` 的 313 运行/5 跳过历史保留在 `tests_at_original_measured_sha`。PowerShell 与 WSL 命令分开：

```powershell
# PowerShell：只读离线审计；不调用模型、不运行官方评分
$J = '<private R006 judge dir>'
$GT = '<private OmniDocBench.json>'
$P0R = '<private sealed P0R dir>'
$P = '<Python 3.11+ with repo dependencies>'
& $P -X utf8 -B -m scripts.r006.closeout --judge-root $J --gt $GT --p0r-dir $P0R --out "$J/closeout-audit.json"
if ($LASTEXITCODE -ne 0) { throw 'audit failed' }
& $P -B -X utf8 -m unittest tests.test_r006_closeout
if ($LASTEXITCODE -ne 0) { throw 'closeout tests failed' }
& $P -B -X utf8 -m unittest discover -s task/R006/support -p test_*.py
if ($LASTEXITCODE -ne 0) { throw 'support tests failed' }
& $P -B -X utf8 task/R006/support/paired_metrics.py --test
if ($LASTEXITCODE -ne 0) { throw 'paired metrics check failed' }
```

```bash
# WSL Bash：只读核对原 S0 证据，不重新运行评分或模型
cd "$WSL_REPO"
export PATH="$WSL_VENV/bin:$PATH"
export OMNIDOCBENCH_ROCM_DATA="$WSL_DATA"
$P -B task/R006/support/rocm_score.py verify --run "$RUN" --metric "$METRIC" --stage "$STAGE" --summary "$SUMMARY" --review "$REVIEW" --out "$CARD"
$P -B task/R006/support/paired_metrics.py --test
```

脱敏输出摘录：

```text
ledger: claims=1849 results=1848 traces=1848; claims_by_prefix warmup=3 five=5 retry=5 five-extra=5 full=180 full2=1651
requests: total_http=32700 cli_compat=8 total_generation=32708 extra=42 retry_attempts_gt1=16 skipped=49
five retry: final ok=1 natural_empty=2 error=2; empty proof=not issued
full2: 1651 pages; first 138 wall=537.558129s; cont elapsed=10988.450091s cont timestamp wall=11005.718058s diff=17.267967s
identity: 1646/1646 P0==P0R; 1651/1651 sealed P0R == exported; page138: 21 regions, 21 unique request IDs, 21 unique response hashes, 0 unresolved
Z attempts: Z-01 mtime=12:16:06.762627Z sha=e2ede1f2...be96 changed_cells=72(all arms); Z-02/Z-03 sha=6d8bedf8...9e71c changed_cells=0; core ZG equal
headroom totals: loose_extra=2265 span_extra=2116 row_span_extra=55; exact/loose/span/row full tables=179/181/179/179
B rejects=2 tables (width 21 components, clusters 21 components); F/V/F+recheck/V0 glyph real calls=0; D tables=22 candidate_glyph_rejections=427 accepted=0
official P0R/V0: page_count=1651 cdm_samples=2352 teds_samples=665 timeouts/errors/exceptions=0; six metrics identical; Overall=96.7441064706112
tests: full=318 skipped=5 passed=313; support=47 OK; closeout=5 OK; paired_metrics=PASS
```

审计命令退出码 0；完整套件退出码 0；support 退出码 0；原五页首验/复验/追加轮退出码分别为 2/2/0，`full-01` 1，`full-02` 0。上述命令全部离线，不消耗模型或评分额度。

## 3. 配对结果

S0 的 P0 结果未变（合成夹具，不是真实成绩）：A1/A2 Overall 100/100，B Overall 41.8415、Text Edit 0.256198、Order Edit 0.5、CDM 26.7、TEDS 24.4444、TEDS-S 44.4444；gate `dbd5380a…b68992` 保持。真实五页按轮次不拼轮：首验 1/5（4 error）、复验 1 ok+2 natural_empty（当时未证明）+2 error、追加轮 3 ok+2 natural_empty（独立证明）=5/5；仅追加轮通过。

官方全量三版六项（P0R 与 V0 为各自独立评分，预测与统计相同；V* 复用 V0，不另造数值）：

| 版本 | Overall ↑ | Text Edit ↓ | Order Edit ↓ | CDM ↑ | TEDS ↑ | TEDS-S ↑ | 预测/统计 SHA-256 |
|---|---:|---:|---:|---:|---:|---:|---|
| P0R | 96.744106 | 0.034942 | 0.117731 | 97.017091 | 96.709430 | 98.435676 | 预测 `5916b9a0…fa3c`；stats `7cffc7c4…0c10` |
| V0 | 96.744106 | 0.034942 | 0.117731 | 97.017091 | 96.709430 | 98.435676 | 与 P0R 相同；独立 REVIEWED 卡 `4dc93492…d62c7` |
| V*（=V0，0 修改失败诊断） | 96.744106 | 0.034942 | 0.117731 | 97.017091 | 96.709430 | 98.435676 | 显式复用 V0 卡；非独立评分 |

Overall 复算 `((1−0.03494202259695728)×100 + 96.70943045193734 + 97.01709121959196)/3 = 96.7441064706112`，与 reported 一致。S6 九臂首轮输出（`P0` 显示为 `P0R 恒等回放`）在 Z、Adapt 全为 0 改动；H 只有 P2/A 两个表发生修改，6 个原正确格变错（含 2 个关键格）、修复 0、相对 P0R 关键格损害 2；其余 B/F/V/F+recheck/V0/D 0 改动；全部九臂 `model_calls=0`。真实表规模：匹配 656/660、额外预测 110、原正确 36,049/43,568、原全对 179/660。D 的 22 表/427 个字形验证候选全部拒绝，0 采纳；F/V 路径无真实字形调用。

三项研究指标只能作负向观察：ZG-position Z=88.9346%、ZG-table=23.6994%、ZG-bind 不可估计；Adapt 0/3 次策略修改、79.298 s，V0 未达门槛，V*=V0，无合格版本；P0R→V0 在 Z/H/L/Adapt 的预测相同，零修复、零损害，Regression Rate 0 的区间 [0,0] 仅描述同输出。由于 Z-01 可见与裁判修改，不能把这些数值称为隔离认证的首次迁移；H/L 上 P2/A 的 6 格损害仍是明确负向反例，不能部署。

## 4. 本轮验收

- **工程里程碑：** S0 PASS；S1 分组锁定并完成；S2 第三轮 5/5（第二轮 2 个自然空有终态、无当时独立证明，已单列）；S3 `full-02` 1,651 页、最终 0 失败、1,646 原生页字节恒等、第 138 页 21 区域唯一绑定；S4 baseline_gate PASS、P0R/V0 REVIEWED、2 个封存后独立空证明。
- **研究里程碑：** S5 **NOT_COMPLETED**（无事前 120 来源 S）；S6/S7 仅冻结输出的负向观察，Adapt 无合格版本；整体 **PARTIAL**。Z 隔离不认证；没有代签 ACCEPT。
- **交接四项：** `baseline_trusted=true`（原图清单、P0R、恢复闭合、六项评分与封存 gate 均可核）；`ledger_reconciled=true`（1,849 槽位、1,848 结果、1,848 trace、请求/恢复调用逐阶段闭合）；`lineage_checked=true`（PR #9 的 base/head 与当前分支直系关系已核，无强推或改写）；`pr9_verified=true`（本报告将由 `task/sync_pr_body.py --write` 发布并回读为 VERIFIED）。另单列 `isolation_certified=false`，不冒充隔离背书。
- **预算：** 实际 1,849 页槽位；总授权上限 3,320；未再消耗任何模型/官方评分额度；未合并、未修改 P0 默认、未启动 R008。
- **摘要校验：** 本报告只改 `reports/r006/REVIEW.md` 与 `results.json`；原采集 SHA、原 measured、原实测日志及失败原件保留。`results.json` 顶层 `status=PARTIAL`、`measured_sha=ee1a914…7dc`、`base_sha=8609dc19…efc3`。

## 5. 复现与原始证据摘录

所有收尾实验都是离线、只读或仅写私有审计输出；没有调用 PaddleOCR-VL、没有启动模型服务、没有运行官方评分、没有改策略或数据。私有根目录/路径用 `$J`、`$GT`、`$P0R`、`$WSL_REPO` 等占位，不在公开正文给出本机路径。

1. 用干净 worktree 在 `experiment/r006-xtx` 上提交 `ee1a914`（`scripts/r006/closeout.py` 与 `tests/test_r006_closeout.py`），随后在干净树运行本报告第 2 节列出的 audit/tests/support/paired 命令；审计输入均来自原 `full-02` evidence、`sealed-full2/P0R`、`full2-*-card/review/run/artifacts`、`full2-offline-arms-01/table_records.jsonl`、`full2-three-metrics.json` 和 WSL 官方 GT 只读副本。
2. 台账与请求的复算函数只枚举 `ledger/slots`、`ledger/results`、`ledger/events.jsonl` 和每个 trace 的 `resolved`/`primary`/`recovery` 字段；没有从报告文字反推计数。`events.jsonl` 中的 `request.begin` 与 trace 中的 CLI/resume 收据分开，避免把“请求事件数”当成“模型调用数”。
3. 表格上限函数只使用官方 GT HTML 与封存 P0R 输出：先按 P0R 表块多边形与原表匹配，再对匹配表计算整串多集、跨度签名、固定行和跨度签名的逐级上界；4 个漏配表与 110 个额外预测块不混入匹配表分母。
4. 旧官方评分/封存 gate/空页 proof 未重跑；核验的是原凭据（卡、运行记录、stage_execution、artifact 哈希、封存索引），以免用新评分替换旧结果。
5. 测试证据：`python -B -X utf8 -m unittest discover -s tests -p test_*.py` 在 `ee1a914` 上 318 run、5 skipped、313 passed；`support` 47 OK；`closeout` 5 OK；`paired_metrics.py --test` PASS。原 `7e687ba` 的测量结果仍保存在 `results.json.tests_at_original_measured_sha`。

关键复算式：`Σ min(count_pred(v),count_gt(v)) − 36,049` 的逐切片结果相加为 2,265；再限制相同跨度签名为 2,116，再限制同行同跨度为 55；原全对表 179，宽松上限 181，收紧后仍 179。第 138 页绑定摘要为 `7d32d62d…c19b`，1,646 个 identity 页的 `uid:md_sha256` 聚合摘要为 `92dc92b4…f296`。

## 6. 失败与反例

**原报告算术错误（已修）。** 旧表 `3+5+5+5+180+1,651` 实际等于 1,849，原稿写 1,854；持久台账没有第 5 个额外组、没有未启动全量被重复用掉。此错误是报告层算术错误，不归咎于模型或策略；本次不重跑补数。

**Z-01 前移可见与裁判变化（已降级）。** Z-01 在 12:16:06 产生可见汇总/日志，Z-02 在 12:27:30，Z-03 在 12:27:39；Z-01 把所有臂的 changed-cell 误报为 72 格/1 表，Z-02/03 同一指标为 0；核心 ZG 数值未变，Z-02 与 Z-03 summary 同哈希。没有读访问日志，无法证明开发端未看 Z-01；因此“只在 Z-03 首次揭盲”的陈述撤回，Z 首次迁移/适应证据降级为描述性负向观察。V0 官方评分卡在 Z-01 后才生成也被披露。

**五页与全量事故留痕。** `full-01` recorder 重复对象 schema 失败，保留 180 槽/179 trace/178 ok/1 error/1 无 trace；`full-02` 第 138 页重复 crop 请求归因失败，先停 138 槽/137 trace，后按用户方案 1 以 21 个既有完整响应做 0 模型调用离线修复并只续跑 1,513 槽；`full-02` 的两个自然空页是在封存后由独立 proof 核对为无可评内容，不是用空字符串绕过失败。

**S5 缺口与负向表格反例。** 120 个新来源 S 未在 Z 前生成，sim2real 不可估计，ZG-bind 因预测表头证据为 0 不可估计；H 上 P2/A 造成 6 个原正确格（含 2 个关键格）损害、0 修复，不能上线；L 与 Z/Adapt 无改动。F/V/灰度回查在真实集没有到达验证的样本；D 的 22 表/427 候选验证全部拒绝。没有像素扰动负控，不能声称已对真实图片验证字形容错。

**表格上限边界。** 4 个 GT 表漏配，87 个 GT 格不进入匹配表上限；2,265/2,116/55 都是裁判上限，不是可实现修复数，不是模型收益；110 个额外预测块也不是可判负例；重复配对 879 只是歧义上界，不能唯一归因。

**未做与未测。** 无新模型推理、无新官方评分、无训练/调参、无对 H/L 的事后改策略；token/人时/CPU 秒未仪器化，保持 null；原评分器未在本轮重新执行，只读核验原凭据；未合并、未改默认、未切到 R008。

## 7. 结论与下一步

工程结论保持可保留：本机官方 P0R/V0 评分卡可核且一致（Overall 96.744106、Text Edit 0.034942、Order Edit 0.117731、CDM 97.017091、TEDS 96.709430、TEDS-S 98.435676）；`full-02` 1,651 页、0 最终失败、1,646 原字节与第 138 页 21 区绑定均有封存证据；持久台账实耗是 1,849 页槽位。

研究结论降级为 **PARTIAL**：源域 S 未完成，ZG-bind 不可估计，Adapt 0/3 次修改且无合格版本，表格九臂在 H 只有 P2/A 的 6 格损害、无修复；Z-01 可见与裁判修改使隔离不能认证。该结果只能说明“当前冻结表格策略未在这批真实输入上产生修复，较激进的 P2/A 造成损害”，不能否定字形核验、合并表头修复或后续独立布局研究。

下一步仅按用户本次派工在 R007 任务分支开展独立的 PP-DocLayoutV4 教师 Layout Learning；R006 本 PR 不合并、不启动 R008、不改 P0 默认。等待主审对 PARTIAL 收尾作出裁决。
