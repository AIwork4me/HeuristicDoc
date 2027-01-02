# R011-D — Zero-Shot Transfer and Replacement Validation

## 目标与前置

验证冻结 Vsim 首次迁移、真实反馈修订、V* 与 Vsim/V4/XY-Cut 的配对差异和回归，以及最小
世界模型。前置：C 已完成 Vsim 冻结、各路线冠军/未采用版本/预算账本存在；真实角色 manifest
已冻结且 Real-Audit 未被读取。D 负责决定本项目研究可信度的核心证据，不重跑模型来美化结果。

## 四个真实角色与信息边界

- Real-Z：冻结 Vsim 首次运行，只记录，不给修改理由；若聚合/逐页进入 Agent 上下文记
  `feedback_visibility=EXPOSED`，后续联合盲测 Real-Audit 作更严格证据。
- Real-Adapt：唯一允许读取真实失败并改策略；最多 5 次真实反馈策略修改，失败/撤回/回滚计；
  零修改允许但不得等于零 Gap。每次前版本、失败机制、合成是否出现、模拟器缺什么、最小合成
  反例、修改程序、修复/损坏、旧合成回归、是否采用、真实触发次数分开记；Policy Update/
  Simulator Update/Calibration/Engineering Fix 分开。
- Real-Audit：在 Vsim、V* 与所有对照统一冻结后一次读取，禁止调参/选候选/改阈值/重开。
- Real-X：数据缺失/不可恢复/不足样本单列，不混入主表。

## 操作步骤与命令

1. `python -B -X utf8 -m scripts.r011 freeze --kind vsim`：校验 Vsim 代码/输入/依赖/预算
   ledger，写仓库外只读 receipt；`loop status` 记 SHA/剩余。
2. `python -B -X utf8 -m scripts.r011 benchmark --split real_z --policy vsim --first-transfer`
   ：从干净树运行，立即保存首测时间/SHA/输入摘要/全指标/成本/失败/相对简单规则与 V4；不能
   改 Vsim 覆盖。禁止用 Real-Z 选策略。
3. `python -B -X utf8 -m scripts.r011 loop adapt-real`（可等价参数）：只读 Real-Adapt 失败，
   每次写 hypothesis/最小合成反例、实际改代码并 commit、同批 Real-Adapt + 旧合成回归评价，
   最多 5 次真实反馈策略修改；将实际采用/未采用/撤回分开。可构造最小合成反例但必须记为
   Simulator Update，不能冒充 Policy Update。
4. 统一冻结 `Vsim/V*`、四路线冠军、R0/R1/R2/强基线、W0/W1/W2、最小策略、T、指标/选择/
   裁判、数据/来源清单、代码/依赖/预算/版本；生成只读 receipt，确认冻结早于 audit started。
5. `python -B -X utf8 -m scripts.r011 audit --once`：独立进程/入口读取 Synthetic-Holdout、
   Real-Audit、合法 Chunkr（若标注语义/许可已核实）和预注册消融；输出各候选同页指标/Fixed/
   Lost/Regression/来源聚类 Bootstrap/分桶/CPU/字节。失败保留现场与读取范围；重复调用拒绝。
6. `python -B -X utf8 -m scripts.r011 replay`：L3 先 T 复用历史输出，逐页核验区域身份/
   合并/裁图/识别请求/内容；仅对完整等价页面生成 T vs V* Markdown；不能证明等价的页
   `NOT_RUN/INSUFFICIENT_REPLAY`。不改变文字/表格/公式内容，不调用 0.9B/PP-OCR/外部模型。
7. `python -B -X utf8 -m scripts.r011 report`；验证 KPI1 Zero-shot Sim2Real、KPI2 真实反馈
   修改数、KPI3 Regression Rate 和 MATCH/ BEAT 判据；按来源聚类 bootstrap≥2000、同一来源
   全页、成对同抽样、报告有效/无效 draws 和退化。

## L3 官方验证边界

优先复用本机 OmniDocBench-ROCm 的已核验官方能力；只有 T 原始重放与 R006 可逐字节核对时
才复用原成绩；V* 若不能提供完整 1,651 页合法等价输入，全量官方对照标
`NOT_RUN/INSUFFICIENT_REPLAY`。可提交受限可比子集，必须列覆盖率/缺失原因，并单列 Overall/
Text Edit/Reading Order Edit/CDM/TEDS/TEDS-S/回归/字节与区域内容一致性。Reading Order
Edit 单指标不能暗示当前版本官方 Overall；不得用官方全量分数反复调参。

## 验收与交接

- 验收：Vsim 首次结果和 SHA 不可覆盖；真实反馈修改≤5 且区分类型/失败/回滚；统一冻结早于
  audit 且有只读 receipt；Real-Z/Audit 来源/页面量、置信区间、分桶、EM/Order Edit 全报；
  Regression Rate/Fixed/Lost/Neither/Both；W 消融/最小策略/V4 真输入对照；
  Chunkr/L3/模型调用为真实执行或明确 UNAVAILABLE/NOT_RUN；报告同源、测试、回读。
- 交接 E：提供最终状态（含 PASS/FAIL/HOLD/INSUFFICIENT_EVIDENCE 的判据）、KPI 数字与分母、
  主要失败/反例、最小世界模型结论、策略源码/字节/依赖、完整 PR 正文和可复现入口。
