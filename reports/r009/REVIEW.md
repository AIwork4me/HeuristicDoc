# R009 · C5 Regional OCR Substitution – Root Cause Analysis and Evidence Revision

状态 PARTIAL

**决策 `QUALITY_HOLD`。** 本稿为 `R009-REVISE-02`，保留原 A–D 数据与全部失败，新增只读审计与同源报告修正。本轮新增模型调用 `0`、官方评分 `0`；未合并、未启动 E。

### Executive Summary

1. **本轮最重要的修正。** H+L 可评接受的字符覆盖为 `12,345/181,422 = 6.805%`，不是旧稿另一处的 `100%`。三项字符恒等式均已从逐槽封存输出独立复算并全部通过。
2. **置信度矛盾消除。** `680` 行 = `434` 可读 + `246` 缺字；全部行中置信度 ≥0.90 为 `25` 行，其中缺字行中为 `0`。无效输出是重叠属性，不是第三个分桶。
3. **RM-open 与拒绝解释。** RM 接受严格包含于 RM-open；H+L 新增接受 `1,171` = 可评 `542` + 未绑定 `629`，全部 RM-open 未绑定接受 `781`。`39` 个正确候选被 RM 拒绝，其中 `36` 个被 RM-open 接受且正确，另外 `3` 个被 RM-open 以 `ambiguous_break` 拒绝。
4. **合成删除错误。** 可读 434 行的字符编辑为删除 `8,178`、替换 `1,911`、插入 `7`，删除占 `81.002%`；头部/中部/尾部删除分别为 `827`/`6883`/`468`。整词删除 `530` 个；连续后缀缺失 ≥2 的行 `50`。
5. **真实中文区域。** T 原对的区域按语言为英 `155`、混 `16`、中 `232`；最终正确为 `154`/`14`/`208`。中文净损失 `24`，占全部净损失 `88.889%`；中文毛丢失 `27`、修复 `3`。
6. **Rules 相对 M-split。** 二者共同接受 `133` 个；共同文本相同 `109`、不同 `24`。RM 最终正确 `376`、M-split `362`，RM 多保留 `14` 个；两臂调用同一拒绝判定与同一 0.97 阈值，可识别差异来自切行输入，独立拒绝策略变化为 0，更细的盒级归因 UNKNOWN。
7. **经济性边界。** H+L 已计模型成本接受项 `38994.2` ms、拒绝项 `250153.1` ms；拒绝项占 `86.51%`。75% 历史预算 `38238.0` ms 下，即使拒绝项免费，接受项仍超预算 `756.2` ms。完整 Net Saving 仍为 null。
8. **总体结论。** 原算法仍未形成有效替换：H+L `A=319`、`A_q=167`、`U=37`、`lost=33`、`critical_lost=23`，`U/Q=2.619%`。最终状态 `PARTIAL`，主决策 `QUALITY_HOLD`，附加限制 `COST_HOLD`、`EVIDENCE_LIMITATIONS`。
9. **预算与证据。** 新模型调用 `0`、官方评分 `0`、训练 `0`、GPU 推理 `0`、NPU 推理 `0`、外部模型调用 `0`；历史 R009 账本与旧失败原样保留，P4 的 42 行全部标记为 `COUNTERFACTUAL / NOT MEASURED`。
10. **下一步。** R009 的工程收尾完成但质量门槛未通过；本结论不构成 PaddleOCR-VL 官方成绩、净收益或实机加速主张。后续若获授权，只能从可验证 Simulator、逐行真值和严格组装契约重新开始。

## 1. 版本与范围

| 对象 | 内容 |
|---|---|
| 任务 / 修订 / 状态 | R009 / `R009-REVISE-02` / `PARTIAL` |
| 主决策 | `QUALITY_HOLD`（附加 `COST_HOLD`、`EVIDENCE_LIMITATIONS`） |
| base_sha | `38d556133718db9544d62d251e4740a55bd75448` |
| measured_sha | `25b284c918e8ea30787fad66783a0bd552ff6998`（本轮只读审计代码；报告随后单独提交） |
| 原实验版本 | task base `38d556133718db9544d62d251e4740a55bd75448`；head `e470ce5f3e83da40cd9643c8ab036ba59b788df6`；旧稿 measured `17b4fb860a7ab0d9d5f7574bc6ac6076184fd293` |
| 任务 branch / PR | `experiment/r009-xtx → docs/r009`；原 Draft PR #15 |
| 原报告摘要 | results.json `3cf168b0300d852a0bb845edf7cc08528f828c2ed3029f15c917b79a8660ce28`；REVIEW.md（LF, rstrip）`405c97a20cd238a4a0dcbbe29925a37d435916c9bfabd4a88499649c99bf93b5` |
| R008 父版本 | `8de5bf90472c40b59a4360dd866498e9ad5f2ce4`；gate `f64da4e1de0aeeb79af1afed092e5fd5bb4cf30af457aa1775d66e02b3f9d88e`；strict clock `f211d1c6c77b8aedb4f56cc063cb4dda8b78fb2fcffa6ed92aac231ee283924c` |
| 模型 / 配置 / 字典 | `da72dc72ca4dc220df0dfde68c1dedc31c58d3e76a25871122e5056227d50092` / `5dfeb2777f6d0db8177d8128a8acfcf6e6276dc4ac73ea3bf0dc06d6a5e85d8e` / `d1979e9f794c464c0d2e0b70a7fe14dd978e9dc644c0e71f14158cdf8342af1b` |
| 生成 UTC | 2027-01-02T05:32:59.255720+00:00 |
| 本轮新增调用 | 模型 0；官方评分 0；训练 0；GPU 0；NPU 0；外部模型 0 |
| 历史 R006 基线（非本轮） | pages=1651；Overall=96.7441064706112；整页秒合计=11176.7；均值=6.77；峰值显存约=8091.87109375 MiB |

**范围与不可变边界。** 本轮只补 R009 报告一致性、只读失败审计和证据核对；未改历史原始输出、账本、冻结摘要、旧策略、R008/R009 任务定义、main 分支或其他仓库。保留 R006 官方基线的历史属性；不将旧测量写成本轮新成绩。

### 1.1 历史基线、保留组与限制

- R006 官方完整基线为历史 `1651` 页、Overall `96.7441064706112`；本轮没有新增官方评分或整页替换回放。
- 五页 P0R 历史恢复证据保留：`r009_zero_call_recovered_p0r=5`、原始 primary 完整 `3`/`5`、P0R 文件 `1651`；XP-3/XP-5 仍有 U+FFFD 限制。
- 保留组提前曝光、V* 独立冻结证据缺失、B1 调试调用未核实、R008 读取顺序证据不足均未修复。V0 质量前认证=`True`；V* 质量前认证=`False`；质量一次打开=`True`。
- 已知历史失败：X 组 7 个教师恢复响应未纳入索引；五个保留组仍不得当作未见泛化；旧账本 probe=0、合成/真实调用数与失败记录如下表，不返还、不覆盖。

| 历史账本 kind | result | calls | units |
|---|---|---|---|
| equal | ok | 12765 | 12765 |
| regional | ok | 8423 | 8423 |
| synthetic | error | 478 | 478 |
| synthetic | ok | 2908 | 2908 |
| whole | ok | 4887 | 4887 |

历史账本合计 units `29461`；`test_ledger` 仍有不可抹去的未闭合预占记录。

## 2. 上轮意见处理

### 2.1 R009-REVISE-02 意见逐项

| 问题 | 根因/核实 | 本轮改动与测试 | 证据 | 是否解决 | 剩余限制 |
|---|---|---|---|---|---|
| P0.1 字符覆盖率 | 旧报告一处置 `100%`；原始计数为 181422 与 12345 | 新增 coverage 恒等式复算与测试；报告删除硬编码错误值 | `accepted/total=6.805%`；三项恒等式=True | 已解决 | 仅就封存口径；不改旧报告或历史 JSON |
| P0.2 置信度矛盾 | 旧 all_lines 桶误把 246 个缺字行当全部；可读 434 中有 25 行 ≥0.90 | 全量/可读/缺字/无效属性守恒及 UNKNOWN 测试 | 680 桶和=680；可读桶和=434；无效=可读内 7+缺字内 9（重叠属性） | 已解决 | 置信度合法性与输出合法性分开；缺失置信度记 UNKNOWN |
| P0.3 正确候选被拒 39 vs 新增正确 36 | 39 个 RM 拒绝且 candidate 严格等于 GT；其中 3 个被 RM-open 以 `ambiguous_break` 拒绝 | 逐槽复算并匿名列出 3 个异常行 | 36/542 新增正确；3 行均 propose、plan risk=propose | 已解释 | 匿名行不含私有槽号；无从公开原始行标识 |
| P0.4 RM-open 新增/未绑定 | 接受集合严格包含且已接受文本逐槽不变 | 新增 H+L 全槽与可评/未绑定守恒 | 新增 1171；可评 542；未绑定 629；全部 open 未绑定 781 | 已解决 | 未绑定的正确性仍不可判 |
| P0.5 报告同源生成 | 旧 render 模板含多个硬编码实验数值和日期 | 新 final/render 入口从同一 aggregate 生成 JSON 与 Markdown；测试变更/状态/摘要同步 | 本报告 `R009-REVISE-02` 的 status/decision/version/结果均由 aggregate 读取 | 已解决 | 旧 renderer 作为历史保留；本报告不依赖它生成数字 |
| P1 字符删除调查 | 删除 8178，替换 1911，插入 7；删除占 81.002% | 用封存图像/字体/Pillow 检查字形、画布、墨迹高度、白边、宽度、位置和缺字 | §3.3；画布外溢 0，底边触边 10，CTC 能力 UNKNOWN | 部分解决 | 不能从封存行输出证明逐删除的模型/预处理因果；无 CTC logits |
| P2 真实中文损坏 | 中文净损失 24，占净损失 88.889% | 按 GT 文字类型、对齐、兼容字符、标点、数字、单位、空格和连接符做脱敏计数 | §3.6；全文差异与可能的 OCR/组装归因分开，H/L 未用于 R010 策略 | 已复算事实 | 真实无独立逐行 GT；不能证实每个中文损坏的根因 |
| P3 Rules 相对 M-split | 两臂共同接受 133，共同文本不同 24 | 四象限、同槽正确/丢失/关键丢失、同策略事实、来源配对 Bootstrap | RM 最终多 14 个正确；Bootstrap 见 §3.7 | 部分归因 | M-split 盒未保存，切行与接受翻转的更细机制无法分离 |
| P4 经济性边界 | 拒绝项成本 86.51%；接受项已高于 75% 预算 | 复算 6×7 矩阵、成本预算与历史占比，全部标注反事实 | 42 情景；要求加速 7.56×；每行门槛 6.587 ms | 已核账 | G 与完整成本仍缺，完整 Net Saving=null |
| P5 原实验收尾 | 质量未过；历史失败不可抹除 | 保留 PARTIAL、QUALITY_HOLD、COST_HOLD、EVIDENCE_LIMITATIONS 与全部限制 | 本轮 status=PARTIAL；模型/评分调用=0/0 | 已收尾（非研究晋级） | 不等同 ACCEPT；无新实机或官方成绩 |

### 2.2 R009-REVISE-01 已审结论的保留

- **旧稿矛盾：** 旧第 6 节 `HL A_q=0 / NO_TAKEOVER` 是 hardcode；封存数据为 A=319、A_q=167、U=37、T原对=403、lost=33、critical_lost=23。
- **合成质量：** 字体逐字检查确认 162/240 个正例至少一行含实际 .notdef 方框，246/720 行含缺字。声明 GT 不是图像中可见文字，不能要求 OCR 严格恢复。
- **88 个错误正例：** 互斥主因 A=43（合成图缺字/GT 无效）、E=45（识别错误），其余 0；重叠项 G=88、H=88、I=88。
- **组装 Oracle：** 240 个理想逐行输入严格区域 EM=0/240；CER=0.019332；拒绝=0；关键投影变化=240。这是序列化失败，不是 OCR 自主成绩。
- **切行：** 正例 C5=240，提出 plan=230；行数相等=230；完整包含=230；切穿=0；漏行=40。
- **PaddleOCR 实现：** `fatal_semantic_defect`=`NONE_CONFIRMED`，但预处理等价=`False`；47 个错误全在 M_split 的宽度预检，H+L Q 中 14 个。修正后的精度变化未实测，UNKNOWN。
- **真实替换质量：** H+L Q=1413、A=319、A_q=167、U=37、T原对=403、final=376、lost=33、critical_lost=23；完整官方整页成绩仍未测。

## 3. 配对结果

### 3.1 固定分母与数据覆盖

| 组 | N | Q | Q源 | A | A_q | U | T原对 | lost | fixed | critical_lost | T replay EM | RM replay EM | RM replay CER |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Z | 1175 | 526 | 164 | 125 | 68 | 11 | 145 | 11 | 4 | 8 | 27.567% | 26.236% | 11.181% |
| Adapt | 80 | 40 | 12 | 6 | 2 | 0 | 15 | 0 | 0 | 0 | 37.500% | 37.500% | 4.726% |
| H | 1874 | 819 | 223 | 189 | 97 | 21 | 254 | 19 | 4 | 17 | 31.013% | 29.182% | 9.868% |
| L | 1502 | 594 | 102 | 130 | 70 | 16 | 149 | 14 | 2 | 6 | 25.084% | 23.064% | 10.938% |
| HL | 3376 | 1413 | 325 | 319 | 167 | 37 | 403 | 33 | 6 | 23 | 28.521% | 26.610% | 10.301% |
| DISC | 1255 | 566 | 176 | 131 | 70 | 11 | 160 | 11 | 4 | 8 | 28.269% | 27.032% | 10.787% |
| ALL | 4887 | 2008 | 505 | 451 | 237 | 48 | 565 | 44 | 10 | 31 | 28.137% | 26.444% | 10.568% |

参考拒绝原因：`{'reject:no_unique_match': 2848, 'accept:unique_text_block_iou085_cov098': 2008, 'reject:other_content_overlap': 31}`；Q=2008，Q 源=505，H+L Q=1413/325 源。全部质量使用原 quality.py 固定分母；诊断性空白归一化不替代严格 EM/CER。

### 3.2 合成 Simulator 与 88 个错误正例

| 项目 | 开发 | 保留 | 合计 |
|---|---|---|---|
| 正例 | 160 | 80 | 240 |
| 负例 | 80 | 40 | 120 |
| C5 | 342 | - | - |
| C1 | 18 | - | - |
| S2 错误正例 | 62 | 26 | 88 |

正例按 2/3/4 行={'2': 80, '3': 80, '4': 80}，但 split 与行数不正交：`{'dev': {'2': 80, '3': 80, '4': 0}, 'heldout': {'2': 0, '3': 0, '4': 80}}`。保留组在 V0 前被多次打开；这是研究协议未合规，不能把该保留组当作未触碰的泛化证据。

字体缺字：Pillow glyph mask byte-identical to the font notdef mask；正例含缺字 162/240，行含缺字 246/720。88 个 S2 错误正例中 A=43、E=45；负例接受=7（全部 sub_sup_formula）。

### 3.3 字符删除错误专项（P1）

分母为 segmentation-valid 且非缺字的 `434` 行；GT 字符 `17282`，输出字符 `9111`。删除/替换/插入=8178/1911/7；删除份额 `81.002%`，整体 CER `58.419%`。

- 删除位置：头 `827`、中 `6883`、尾 `468`；连续删除 runs 分布 `{'1': 815, '2': 358, '3': 222, '4-5': 211, '6-10': 245, '11-20': 146, '>20': 34}`；最大连续删除 `49`。
- 整词删除：`530/2473` 个英文词被整删；部分删除 `1048`；严格后缀丢失 `22` 行，尾部连续 ≥2 `50` 行，空输出 `7` 行。
- 画布：检查 240 个 C5 正例；GT 行框越界=`0`；底边有墨迹/触边 `10` 行/例（全部为 bottom，bbox touches edge=10），left/right/top 边墨迹=0/0/0。未观察到 bbox 越界，但底边零白边属于脆弱数据。
- 字体缺字：`162` 个正例、`246`/`680` 行；它们与可读 434 行分开统计。

| 有效字高 px（缩放后） | 行 | GT 字符 | 删除 | 删除率 | 编辑率 |
|---|---|---|---|---|---|
| <8 | 32 | 1410 | 1271 | 90.142% | 91.844% |
| 8-11 | 35 | 1287 | 844 | 65.579% | 74.514% |
| 12-15 | 131 | 5451 | 3162 | 58.008% | 77.931% |
| 16-19 | 80 | 3140 | 1456 | 46.369% | 58.344% |
| 20-23 | 83 | 3451 | 642 | 18.603% | 22.254% |
| 24-31 | 73 | 2543 | 803 | 31.577% | 39.088% |
| >=32 | 0 | 0 | 0 | null | null |

墨迹实际高度（原始）中位 `28.00` px；缩放后有效墨迹高度中位 `16.72` px、P95 `25.36` px。上下左右白边中位（px）=`20.0` / `17.0` / `41.0` / `481.0`；缩放比例中位 x/y=`0.5582`/`0.5581`。

行宽估计 `ceil(48*w/h)` 中位 `614.0` px、范围 `297`–`1124`；张量宽度 `max(320, estimated)` 中位 `614.0` px；宽度桶 `{'estimated_gt_320_le_2048': 381, 'estimated_lt_320_padded_to_320': 53}`。ONNX input shape=`['DynamicDimension.0', 3, 48, 'DynamicDimension.1']`（宽度 Dynamic），320 是冻结预处理的 padding floor，不是 ONNX 声明的最小宽度；另有最大宽度限制 `2048`。
- 全部 680 行（含缺字）宽度：估计中位 `637.0` px、范围 `297`–`1124`，张量宽度桶 `{'estimated_gt_320_le_2048': 600, 'estimated_lt_320_padded_to_320': 80}`；可见缺字并不等于宽度裁剪。
- CTC 时间步/长文本上限：`UNKNOWN`。封存预测文件只有 text/confidence/run_ms，没有输出时间步数或 logits；禁止重跑模型，故不能证明理论长度上限。
- P1 归因边界：已确认的只是像素/字体可判定的画布与缺字事实；墨迹高度、白边、行宽与删除率的关联不能当作因果。单个删除属于预处理、裁切还是模型本体，以及 CTC 理论上限，均保持 UNKNOWN。

### 3.4 字符覆盖、置信度与 39 个候选

| 身份/统计 | 值 |
|---|---|
| total_chars | 181422 |
| accepted_chars | 12345 |
| T_total_edits | 18416 |
| T_accepted_edits | 451 |
| RM_own_edits | 169801 |
| RM_accepted_edits | 724 |
| RM_replay_edits | 18689 |
| accepted_chars / total_chars | 6.805% |
| RM_own_CER | 0.935945 |
| RM_accepted_CER | 0.058647 |
| 三项恒等式 | {'rm_own_identity': True, 'rm_replay_identity': True, 'coverage_cer_identity': True, 'rm_accept_slots': 167} |

**置信度集合守恒（680 = 可读 434 + 缺字 246）：**

| 置信度桶 | 全部 680 | 可读 434 | 缺字 246 |
|---|---|---|---|
| [0,0.50) | 176 | 107 | 69 |
| [0.50,0.70) | 273 | 176 | 97 |
| [0.70,0.80) | 109 | 48 | 61 |
| [0.80,0.90) | 97 | 78 | 19 |
| [0.90,0.95) | 25 | 25 | 0 |
| [0.95,0.97) | 0 | 0 | 0 |
| [0.97,0.99) | 0 | 0 | 0 |
| [0.99,1.00] | 0 | 0 | 0 |
| UNKNOWN | 0 | 0 | 0 |

无效/空输出属性共 `16` 行 = 可读内 `7` + 缺字内 `9`；不是与可读/缺字并列的第三个集合。没有合法置信度记 UNKNOWN（本数据 0）。

**RM-open 计数：** 接受集合严格包含，已接受文本不变；RM A=319、RM-open A=1490、新增=1171、新增可评=542、新增未绑定=629、全部 RM-open 未绑定=781。

| 匿名异常行 | 组 | 行数 | plan risk | RM reason | RM-open state/reason | 候选严格=GT |
|---|---|---|---|---|---|---|
| 1 | L | 3 | propose | ambiguous_break | abstain/ambiguous_break | 是 |
| 2 | L | 2 | propose | ambiguous_break | abstain/ambiguous_break | 是 |
| 3 | H | 2 | propose | ambiguous_break | abstain/ambiguous_break | 是 |

### 3.5 原始组装、Oracle 与失败复现

极小反例显示 `join_lines` 会把换行改成空串/空格并触发 accept；示例：`工业|设备`→`工业设备`（GT 有换行；strict=False）；`AMD|ROCm`→`AMD ROCm`；它们不是新模型输出，只是冻结拼接函数的确定性反例。

原组装复算：正例 240 中 C5 可提出 plan=230；所有 GT 均含换行 `230`；S2 接受正例 `88`、其中候选无换行 `214`、全错 `88`。S2 接受 7 个负例全部为公式类。

### 3.6 真实配对质量与中文区域（P2）

| 臂 | Q | 接受 | 接受内正确 | EM | CER | lost | fixed | critical_lost |
|---|---|---|---|---|---|---|---|---|
| T | 1413 | - | - | 28.521% | 10.151% | - | - | - |
| RM | 1413 | 319 | 37 | 26.610% | 10.301% | 33 | 6 | 23 |
| M-split | 1413 | 413 | 43 | 25.619% | 10.295% | 47 | 6 | 26 |

T 原对 403；RM 回放正确 376=403−33+6+0。critical_lost/t_critical_correct=3.952%；lost 与 critical_lost 交集=13，不能把 critical_lost 当作 lost 子集。

| GT 语言 | T 原对 | T 原对仍对 | 修复 | 最终正确 | 毛丢失 | 净损失 |
|---|---|---|---|---|---|---|
| english | 155 | 153 | 1 | 154 | 2 | 1 |
| mixed | 16 | 12 | 2 | 14 | 4 | 2 |
| chinese | 232 | 205 | 3 | 208 | 27 | 24 |

**中文区域损坏事实（denominator: 27 个 T 原对但最终错的中文区域）。**
| 非互斥文本事实 | 样本数 | 占 27 |
|---|---|---|
| 空格差异 | 2 | 7.407% |
| 仅标点差异 | 6 | 22.222% |
| NFKC 兼容等价 | 3 | 11.111% |
| 重复字符变化 | 3 | 11.111% |
| 全角/半角变化 | 11 | 40.741% |
| 中文标点变化 | 11 | 40.741% |
| 英文标点变化 | 11 | 40.741% |
| 中文字符替换 | 1 | 3.704% |
| 连续删除 ≥2 | 7 | 25.926% |
| 其他异常 | 9 | 33.333% |

主类别（按预注册优先级，仅作失败诊断、不用于策略）：`{'nfkc_equivalent': 3, 'fullwidth_halfwidth_change': 8, 'other_anomaly': 9, 'consecutive_deletion_ge2': 4, 'cjk_substitution': 1, 'repeated_character_change': 1, 'space_difference': 1}`。另有 `0` 个中文丢失可通过同一批逐行文本的另一个连接符严格恢复；其中 GT 含换行 `0` 个。

**事实/可能/证实/未知：** 上述计数直接来自封存 T 与 RM 文本的 Unicode 对齐，是文本差异事实；识别、切行与组装均可能是原因，但真实数据没有独立逐行 GT；可证实的只是冻结 `policy0.join_lines` 永不输出换行这一代码事实，以及在同一批逐行文本上换连接符能否严格恢复 GT；若替代连接符也不能恢复，则 OCR 与切行的归因保持 UNKNOWN。H/L 观察未用于修改 R010 策略。

### 3.7 Rules 相对 M-split（P3）

| 接受组 | n | T 原对 | RM 接 | RM 自对 | RM 最终 | MS 接 | MS 自对 | MS 最终 | RM EM | MS EM | RM CER | MS CER |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| both_accept | 133 | 54 | 133 | 33 | 33 | 133 | 32 | 32 | 24.812% | 24.060% | 5.419% | 5.563% |
| rm_only | 34 | 10 | 34 | 4 | 4 | 0 | 0 | 10 | 11.765% | 29.412% | 7.506% | 5.155% |
| msplit_only | 78 | 30 | 0 | 0 | 30 | 78 | 11 | 11 | 38.462% | 14.103% | 4.761% | 5.181% |
| both_reject | 1168 | 309 | 0 | 0 | 309 | 0 | 0 | 309 | 26.455% | 26.455% | 10.938% | 10.938% |

| 接受组 | n | RM lost | MS lost | RM fixed | MS fixed | RM critical_lost | MS critical_lost |
|---|---|---|---|---|---|---|---|
| both_accept | 133 | 27 | 28 | 6 | 6 | 18 | 18 |
| rm_only | 34 | 6 | 0 | 0 | 0 | 5 | 0 |
| msplit_only | 78 | 0 | 19 | 0 | 0 | 0 | 8 |
| both_reject | 1168 | 0 | 0 | 0 | 0 | 0 | 0 |

最终正确差 14 的逐组贡献：`{'both_reject': 0, 'msplit_only': 19, 'rm_only': -6, 'both_accept': 1}`。两者使用 `identical frozen policy_s0.decide; confidence threshold 0.97`；可识别的切行贡献 `14`、独立拒绝策略贡献 `0`。Both arms call the same policy0.decide and the same 0.97 confidence gate. The remaining +14 final correct can be attributed to the different line cuts (which also change downstream accept/reject outcomes), not to an independent rejection-policy parameter. Boxes were not saved for M_split; exact box equality and a finer per-mechanism split are UNKNOWN.

来源级配对 Bootstrap（draws=2000，seed=20270101，H and L sources，每次重抽来源并保留其全部槽）：

| 差值（RM − M-split） | 有效 | 无效 | 95% 区间 |
|---|---|---|---|
| delta_replay_em_RM_minus_MS | 2000 | 0 | [0.0014, 0.0202] |
| delta_replay_cer_RM_minus_MS | 2000 | 0 | [-0.0011, 0.0019] |
| delta_lost_RM_minus_MS | 2000 | 0 | [-28.0000, -2.0000] |
| delta_critical_lost_RM_minus_MS | 2000 | 0 | [-11.0000, 5.0000] |
| delta_U_over_Q_RM_minus_MS | 2000 | 0 | [-0.0099, 0.0007] |

### 3.8 经济性边界（P4）

H+L 历史严格可归属：接受 W=`50984.0` ms，75% 预算=`38238.0` ms；RM 接受项已计成本=`38994.209999999985` ms，拒绝项=`250153.0631` ms，总已计=`289147.2731` ms。拒绝成本占比 `86.51%`，保持调用量时最低加速要求 `7.56×`，每行预算门槛 `6.587 ms`。接受项即使拒绝全免费仍超 75% 预算 `756.2` ms。

历史 E=`7816276.948` ms；接受 W/E=`0.652%`；75% 免费替换的历史节省上限 `0.489%`。以下 42 行均为 `COUNTERFACTUAL / NOT MEASURED`：

| 模型加速 | 提前排除拒绝成本 | Remaining Cost ms | Partial Margin ms | 可支付规则预算 ms |
|---|---|---|---|---|
| 1× | 0% | 289147.27 | -250909.27 | 0.00 |
| 1× | 25% | 226609.01 | -188371.01 | 0.00 |
| 1× | 50% | 164070.74 | -125832.74 | 0.00 |
| 1× | 75% | 101532.48 | -63294.48 | 0.00 |
| 1× | 90% | 64009.52 | -25771.52 | 0.00 |
| 1× | 95% | 51501.86 | -13263.86 | 0.00 |
| 1× | 100% | 38994.21 | -756.21 | 0.00 |
| 2× | 0% | 144573.64 | -106335.64 | 0.00 |
| 2× | 25% | 113304.50 | -75066.50 | 0.00 |
| 2× | 50% | 82035.37 | -43797.37 | 0.00 |
| 2× | 75% | 50766.24 | -12528.24 | 0.00 |
| 2× | 90% | 32004.76 | 6233.24 | 6233.24 |
| 2× | 95% | 25750.93 | 12487.07 | 12487.07 |
| 2× | 100% | 19497.10 | 18740.90 | 18740.90 |
| 4× | 0% | 72286.82 | -34048.82 | 0.00 |
| 4× | 25% | 56652.25 | -18414.25 | 0.00 |
| 4× | 50% | 41017.69 | -2779.69 | 0.00 |
| 4× | 75% | 25383.12 | 12854.88 | 12854.88 |
| 4× | 90% | 16002.38 | 22235.62 | 22235.62 |
| 4× | 95% | 12875.47 | 25362.53 | 25362.53 |
| 4× | 100% | 9748.55 | 28489.45 | 28489.45 |
| 8× | 0% | 36143.41 | 2094.59 | 2094.59 |
| 8× | 25% | 28326.13 | 9911.87 | 9911.87 |
| 8× | 50% | 20508.84 | 17729.16 | 17729.16 |
| 8× | 75% | 12691.56 | 25546.44 | 25546.44 |
| 8× | 90% | 8001.19 | 30236.81 | 30236.81 |
| 8× | 95% | 6437.73 | 31800.27 | 31800.27 |
| 8× | 100% | 4874.28 | 33363.72 | 33363.72 |
| 16× | 0% | 18071.70 | 20166.30 | 20166.30 |
| 16× | 25% | 14163.06 | 24074.94 | 24074.94 |
| 16× | 50% | 10254.42 | 27983.58 | 27983.58 |
| 16× | 75% | 6345.78 | 31892.22 | 31892.22 |
| 16× | 90% | 4000.59 | 34237.41 | 34237.41 |
| 16× | 95% | 3218.87 | 35019.13 | 35019.13 |
| 16× | 100% | 2437.14 | 35800.86 | 35800.86 |
| 32× | 0% | 9035.85 | 29202.15 | 29202.15 |
| 32× | 25% | 7081.53 | 31156.47 | 31156.47 |
| 32× | 50% | 5127.21 | 33110.79 | 33110.79 |
| 32× | 75% | 3172.89 | 35065.11 | 35065.11 |
| 32× | 90% | 2000.30 | 36237.70 | 36237.70 |
| 32× | 95% | 1609.43 | 36628.57 | 36628.57 |
| 32× | 100% | 1218.57 | 37019.43 | 37019.43 |

## 4. 本轮验收

**状态与科学结论分开：** 工程收尾=`PARTIAL`；科学决策=`QUALITY_HOLD`；附加 `COST_HOLD`、`EVIDENCE_LIMITATIONS`。原算法没有形成有效替换，绝不等同 ACCEPT。

| 判据 | 预注册阈值 | 实际 | 结果 | 原因/影响 |
|---|---|---|---|---|
| Q>=100 | >=100 | 1413 | 通过 |  |
| Q_sources>=30 | >=30 | 325 | 通过 |  |
| HL_each_evaluable | H and L both have Q>0 | {'H_Q': 819, 'L_Q': 594} | 通过 |  |
| A_q>=30 | >=30 | 167 | 通过 |  |
| A_q_sources>=10 | >=10 | 79 | 通过 |  |
| U/Q>=5% | >=0.05 | 0.026185421089879687 | 未通过 |  |
| accepted_T_correct>=20 | >=20 | 64 | 通过 |  |
| A_q/A>=50% | >=0.5 | 0.5235109717868338 | 通过 |  |
| RM_replay_EM_drop<=1pp | <=0.01 | 0.019108280254777066 | 未通过 |  |
| RM_replay_CER_delta<=0.002 | <=0.002 | 0.0015047789132519862 | 通过 |  |
| lost/t_correct<=1% | <=0.01 | 0.08188585607940446 | 未通过 |  |
| critical_lost==0 | ==0 | 23 | 未通过 |  |
| official_quality_check | required | NOT_RUN | 未通过 | no full replacement official replay |
| 75pct_net_space_positive | >0 | unknown; known-forward upper bound negative | 未通过 | required cost components not timed |
| D_injection_verified | required | NOT_RUN | 未通过 |  |

通过判据 `all_required=False`、`passed_except_official=False`。未通过的门不作为 R009 成功；官方质量、净收益和端到端替换均未验证。

## 5. 复现与原始证据摘录

以下命令在仓库根目录执行；私有状态路径只作为环境变量传入本机，不写入仓库。

```powershell
$env:R009_STATE = <private r009-state>
$env:R009_R008 = <private r008-run-04>
$env:R009_FULL2 = <private r006-judge/full-02>
$env:R009_GT = <private OmniDocBench.json>
$env:R009_AUDIT = <private r009-audit>
python -B -X utf8 -m unittest tests.test_r009_final -v
python -B -X utf8 -m unittest discover -s tests -v
python -B -X utf8 -m scripts.r009.audit.final --state $env:R009_STATE --r008-private $env:R009_R008 --audit-dir $env:R009_AUDIT --full2 $env:R009_FULL2 --gt $env:R009_GT --test-receipt $env:R009_TEST_RECEIPT --base-sha 38d556133718db9544d62d251e4740a55bd75448 --measured-sha 25b284c918e8ea30787fad66783a0bd552ff6998 --out $env:R009_AUDIT/final_aggregate.json
python -B -X utf8 -m scripts.r009.audit.render_final --aggregate $env:R009_AUDIT/final_aggregate.json --out-dir reports/r009
python -B -X utf8 -m scripts.r009.audit.render_final --aggregate $env:R009_AUDIT/final_aggregate.json --out-dir reports/r009 --check
```

测试环境：`.venv-b0 (Python 3.11.18; Pillow 12.1.0, numpy 2.3.5, scipy 1.17.1, fontTools 4.69.1); R009_REPORT_DIR pointed at the rendered final preview aggregate`。

| 命令 | 执行 | tests | passed | failed | skipped | not_executed | exit |
|---|---|---|---|---|---|---|---|
| R009_REPORT_DIR=<rendered final preview> python -B -X utf8 -m unittest tests.test_r009_audit tests.test_r009 tests.test_r009_final -v | 是 | 46 | 46 | 0 | 0 | 0 | 0 |
| R009_REPORT_DIR=<rendered final preview> python -B -X utf8 -m unittest discover -s tests -v | 是 | 410 | 405 | 0 | 5 | 0 | 0 |

- base/measured：`38d556133718db9544d62d251e4740a55bd75448` / `25b284c918e8ea30787fad66783a0bd552ff6998`；报告后续由单独 commit 提交。
- 原始输入账本/摘要：`{'index_manifest.json': 'ae83d32f2d2e8de56e64faec379988167d6422d99e2a4a7d7bffc911388ec1f6', 'c5_reference_private.jsonl': 'bdcd4d72708fb0c80c4deeb706e8ae5954767bc085a8b891148c9f18097cb8ae', 'c5_teacher_private.jsonl': 'a032ac0f1a34a57a51fb3d4277495bc744d1315db48a55eadae309babe9ebd33b', 'synthetic2_cases.jsonl': '989491e7ef261fc2efd76e37093a06c6a5f2ffda845c25fae205c829a26407c1', 'synthetic2_eval.json': '57a27b2d33ba2c672b5fc2f1b7263d166ef7331ba189c80138d549099db1c271', 'synthetic2_eval.predictions.jsonl': '905c213a8b4215f28c8a11544368240b6a21fc6a51818d490fe9a365eff6aa8c', 'synthetic2_eval_trim.json': '90ab5e80345022b58f133d1203e9999d972ef341bc3e3f86e7e677ec82c6cd7d', 'predict_v0.jsonl': '0a114138ea26499edc1219c00934704c570c6bd30d858524673e68bb2669f3f5', 'predict_v0.summary.json': 'bedb54f1480f6356b710e19e211a8254115d615ba6d2b2e1d9b9ce97c40d50d6', 'evaluate.json': '69c6155d8e9d93c985c0c764683cc0ccda7bfe2323e1ca4c2f6f514209dde79f', 'replay_audit.json': '7f200a3fa2437bf0e04ce20984830790386a884661c14a43be771afb02783eb2', 'ledger.sqlite3': 'b820aa6bad9f258bc8e0f85545ec4f48feb7eb55eb67dbd75b50718e345ff3de', 'ledger_test.sqlite3': '1093781044b6f9a0c1f1f2af86677973bdad99d932d25fa05b197a690b580ce9'}`；
- 本轮 marker：`new_model_calls=0`，`new_official_scores=0`；历史预算合计 `29461` units；模型调用清单见 §1.1 表。
- 生成时间（UTC）`2027-01-02T05:32:59.255720+00:00`；实测代码与报告分离，未使用旧正文冒充本轮回读。

## 6. 失败与反例

以下均为脱敏聚合或人工构造的合成最小例，不含真实文档文本、真实图像、私有路径或逐样本标识。

1. **字体缺字反例。** Arial/TimesNewRoman 的 CJK 字体覆盖缺陷使 162/240 个正例包含 .notdef 方框；这是 GT 不可恢复，不能计作 OCR 错误。
2. **画布边界反例。** 10 个正例 GT 行框触及底边、底行有墨迹但 bbox 未越界；零底边白边说明原画布处于脆弱边界，不能宣称所有截断风险已排除。
3. **换行反例。** `['工业', '设备']` 的 GT 为换行，冻结 join_lines 输出 `工业设备` 且 accept；这是 0/240 严格 EM 的直接反例。
4. **英文空格反例。** `['AMD', 'ROCm']` 被拼成 `AMD ROCm`，与含换行 GT 不同；同一观察在另一种 GT 下可能合法，说明序列化契约必须显式保存边界类型。
5. **中文直接连接反例。** `['工业', '设备']` 的 GT 含换行；不能仅以字符正确宣称区域正确。
6. **正确候选被拒绝反例。** RM 拒绝的 39 个精确候选中，3 个仍被 RM-open 以 `ambiguous_break` 拒绝；其中行数、plan risk 和匿名组见 §3.4，不能把它们算作新增接受或正确。
7. **中文损坏反例（脱敏聚合）。** 中文 T 原对 232 个，毛丢失 27、修复 3、净损失 24；中文标点变化 11 个、全角半角变化 11 个，但没有替代连接符能严格恢复这些中文丢失，故不能把全部归因给 join_lines。
8. **Rules 相对 M-split 的负结果。** 两臂共同接受 133 个，其中文本不同 24 个；RM-only 组 34 个、M-split-only 组 78 个，最终正确差 14 不能抵消 critical_lost 与回归风险。
9. **成本高于收益反例。** 75% 预算 38238.0 ms 下，接受项已计 38994.209999999985 ms，拒绝项全免费仍超支 756.2099999999846 ms；P4 的 42 行不能当作硬件加速结果。
10. **未采用的历史版本。** S2、白边 r4、V1/V2 与各失败轮保留在账本和 Git 历史；合成错误/账本记录见 §3.2、模型调用清单见 §1.1；没有删除或返还失败预算。

## 7. 结论与下一步

1. **R009 是否收尾：** 工程证据收尾已完成，状态 `PARTIAL`；研究结论为 `QUALITY_HOLD`，附加 `COST_HOLD`、`EVIDENCE_LIMITATIONS`。不是 ACCEPT。
2. **原算法是否有效替换：** 否。H+L U/Q=2.619%、lost/t_correct=8.189%、critical_lost=23；没有官方整页替换成绩，也没有正收益证据。
3. **质量与费用各自结论：** 质量 `QUALITY_HOLD`；成本 `COST_HOLD`；完整 Net Saving=`null`；P4 最大边界仍小于历史预算所需门槛。
4. **哪些限制必须保留：** 保留组提前曝光、V* 冻结未认证、五页 P0R 历史恢复限制、两个 PEG 页与 U+FFFD、X 组 7 个恢复响应索引缺失、B1 调试调用未知、R008 读取顺序无独立证据。
5. **下一步唯一优先方向：** 在另行授权后重建可验证 Simulator 与序列化契约；先达到字体/画布质量、严格 Oracle=100% 和冻结分组再讨论任何新模型。本 R009 报告不启动 R011、不合并、不修改 main。

