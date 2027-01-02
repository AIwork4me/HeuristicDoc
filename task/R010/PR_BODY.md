# R010 · Real-World-Aligned Document Simulator and Heuristic Learning for Regional OCR

状态 <COMPLETE|PARTIAL|BLOCKED|FAILED 三选一/四选一，实际取值>

**决策与首屏。** <本稿为第几次提交；最重要的发现；R009 的主要失败是否解决；总计实际生成的合成数据量与分母；字体/渲染是否通过；Oracle 1 是否 100%；Oracle 2 实际能力；G0→G* 分布距离；Agent 实际反馈修订次数与增量价值；新门控提前避免的无效计算；保留原正确接管；新增 CPU 费用；相对原 RM 的 Partial Margin；相对原 T/PaddleOCR-VL 是否有正收益证据；是否值得进入新小模型实测；明确未测/UNKNOWN。>

## 1. 版本与范围

| 项 | 实测记录 |
|---|---|
| 父版本 / 任务 base / 实验 head / measured SHA | <完整 40 位 SHA；阶段 commits 分别列，不得统一填最后报告 SHA> |
| 任务状态 / 科学决定 / flags | <COMPLETE/PARTIAL/...；SIMULATOR_READY/HOLD...；COST_HOLD...> |
| 数据版本、split、冻结摘要 | <R008 C5、R009 历史、Z+Adapt；Real-Fit/Real-Audit 实际来源/槽位/比例、seed、像素/参考/输入清单 SHA> |
| 环境 | <Windows 版本、CPU 型号、线程、Python、依赖、电源模式、是否 GPU/NPU=0> |
| 预算与实际调用 | <模型推理=0、训练=0、GPU/NPU=0、外部云=0、官方评分=0；生成尝试、CPU 规则计时、资源；无伪预算> |
| 证据等级与保留组访问记录 | <合成/历史回放/反事实/真实测量/官方分数的区分；冻结前未打开保留组，独立揭示时间和范围> |

## 2. 上轮意见处理

| 问题 | 根因 | 本次改动与测试 | 证据 | 是否解决 | 剩余限制 |
|---|---|---|---|---|---|
| R009 合成缺字 | <实际验证> | <字体/画布/可见性修复与测试> | <分子分母/SHA> | <是/否/部分> | <...> |
| R009 真值换行 | <实际验证> | <边界类型与 Oracle 1> | <Strict EM/CER> | <...> | <...> |
| R009 开发/保留混杂 | <实际验证> | <预先锁定配方/独立模板/分组> | <...> | <...> | <...> |
| R009 历史硬编码报告 | <实际验证> | <同一 aggregate 生成/一致性测试> | <...> | <...> | <...> |
| R009 历史调用账本 | <实际验证> | <只读、预算 guard、0 调用> | <...> | <...> | <...> |
| 删除错误 | <P1 事实/可能/证实/未知> | <...> | <数字> | <...> | <...> |
| 中文损坏 | <P2> | <...> | <数字> | <...> | <...> |
| CPU 经济性 | <P4/42 情景> | <真实新规则 CPU 成本> | <...> | <...> | <...> |
| 历史曝光与泄漏风险 | <...> | <Real-Fit/Audit 冻结、隔离、负控> | <...> | <...> | <...> |

### 2.1 统一 Policy Revision Ledger

<每行 G0/G1/G2、B4 及后续、P1/P2 及后续：revision_id、policy_name、parent、feedback_source/time、failure_type、hypothesis、minimal_counterexample、code before/after SHA、input/output manifest SHA、correct/fixed/new_damage、cost before/after、adopted、reason。明确合成反馈、真实开发反馈、工程修复各多少次；上限 2/2/2，回滚也计数；逐次回答看到了什么、假设、改了哪段、为何有效、改善/损坏、采用/拒绝。>

## 3. 配对结果

### 3.1 数据生成与分母
<全部生成尝试→成功→有效正例→拒绝→失败→C5/其他桶→最终样本数；Balanced Challenge 开发/保留实际每格（3 语言×3 行数、6 负类）和 Natural Distribution 开发 1200/保留 600 的实际；失败不消失。>

### 3.2 字体覆盖与可见墨迹
<字体发现/使用条件/回退、逐字符 cmap/notdef/方框/空白/截断/画布、正例实际字形覆盖率与完整可见率、失败样本。>

### 3.3 逻辑文本与视觉行
<七类边界语义、GT 序列化、歧义样本、Oracle 1 结果、新模拟器与旧/新组装样本是否相同。>

### 3.4 Balanced Challenge Set
<开发/保留分表；按语言×行数/负类；B0–B4/B* 边界准确率、混淆矩阵、Hard/Soft/Hyphen、接受率/接受内/全体 EM/CER、CPU、修复/损坏；不能只报接受内。>

### 3.5 Natural Distribution Set
<G0/G1/G2/G* 每版实际生成尝试/质量/入 C5，与 Real-Fit 比较；保留组独立审计单列。>

### 3.6 Oracle 1
<严格 EM、CER、关键序列损坏、分母；只验证序列化，不是 OCR 自主性能。>

### 3.7 Oracle 2
<B0–B4/B* 实际能力、歧义/拒绝、失败反例、CPU、修订。>

### 3.8 原始组装与新组装
<四组合（旧模拟器+旧组装、新模拟器+旧组装、新模拟器+Oracle 1、新模拟器+新启发式）及样本同一性；R009 0/240、88 错误接受、缺字复现。>

### 3.9 真实 Real-Fit 分布
<12 核心特征 P5/P25/P50/P75/P95、KS、IQR-WD、TV/JS、缺失/支持外；同特征代码。>

### 3.10 Real-to-Real 基线
<Real-Fit 内至少 100 次来源拆分、等规模、中位/P95、来源自然波动、不足特征。>

### 3.11 G0/G1/G2/G* 特征距离
<每版核心平均/单特征 TV、KS/WD、生成成本、拒绝/失败，相对 G0 变化，是否达预注册门槛。>

### 3.12 联合分布
<五个指定联合对；冻结分箱；G0到G*和最终 Real-Audit 距离；模板/页面聚类 Bootstrap。>

### 3.13 保留组与 Real-Audit
<冻结 commit/时间、独立裁判、一次性打开；Balanced/Natural holdout 600、Real-Audit 来源配对 2000 Bootstrap、有效/无效、最大偏差；仅称先前暴露数据上新锁内部审计划分。>

### 3.14 Agent 修改记录
<实际反馈时间/来源/失败/反例/前后 commit/前后指标/修复/新增损坏/费用/采用；拒绝没有真实反馈的伪修订。>

### 3.15 前置过滤器
<P0/AllReject/Random/P1/P2/P*；输入白名单/隔离负控；无效拦截/误拒/漏拒/新增损坏、保留率、fixed/lost/critical_lost、有效接管、single-source、成本。>

### 3.16 正确接管保留率
<Retained U / Original U、fixed 保留率、错误接管拦截率、提前拒绝率、小模型输入避免、原无效成本避免（时间，不用样本比例）；分母零/null。>

### 3.17 错误和损坏
<按类型/来源/分桶；原始错误 vs 新门控造成；未采用版本；反例。>

### 3.18 CPU 耗时及成本
<固定环境、单进程单线程、warmup/5 repeat、总/均值/median/P95/P99、特征/决策、RSS、冷启动/加载、空路径、解码/缓冲；G；50/75/100 Partial Margin、恒等式、相对 T/RM。>

### 3.19 Bootstrap 置信区间
<各指标 draws=2000 seed、有效/无效、95%区间、退化原因；不能伪造/挑最好抽样。>

### 3.20 Sim2Real Gap
<G0 首次真实质量前迁移（未读真实质量）作为 Zero-shot Sim2Real；真实反馈修订次数/机制；Regression/Damage；与真实分布差距分开写。>

## 4. 本轮验收

<分别给出 SIMULATOR_VALIDITY、SERIALIZATION_VALIDITY、BOUNDARY_POLICY、DISTRIBUTION_ALIGNMENT、HEURISTIC_ITERATION、PRE_FILTER_QUALITY、PRE_FILTER_COST、EVIDENCE_INTEGRITY。每项含指标定义、预注册阈值、实际分子、实际分母、结果、95%区间、通过/失败、证据不足原因、后续影响。工程 COMPLETE 不等于研究门槛通过。>

| 判据 | 预注册阈值 | 实际分子/分母 | 结果 | 95%区间 | 证据不足原因/后续影响 |
|---|---|---|---|---|---|
| SIMULATOR_VALIDITY | <...> | <...> | <...> | <...> | <...> |
| SERIALIZATION_VALIDITY | <...> | <...> | <...> | <...> | <...> |
| BOUNDARY_POLICY | <...> | <...> | <...> | <...> | <...> |
| DISTRIBUTION_ALIGNMENT | <...> | <...> | <...> | <...> | <...> |
| HEURISTIC_ITERATION | <...> | <...> | <...> | <...> | <...> |
| PRE_FILTER_QUALITY | <...> | <...> | <...> | <...> | <...> |
| PRE_FILTER_COST | <...> | <...> | <...> | <...> | <...> |
| EVIDENCE_INTEGRITY | <...> | <...> | <...> | <...> | <...> |

## 5. 复现与原始证据摘录

```powershell
# <实际命令、变量用途、退出码、单测/全量测试 passed/failed/skipped/not_executed>
```

<实际提交、干净树证明、输入/输出/冻结摘要、实验锁、UTC 顺序、种子、测试计数、故障记录、预算、模型调用/官方评分计数、资源、未执行项。>

## 6. 失败与反例

<至少：字体缺字、画布截断、错误换行、英文连字符、中文直接连接、相同视觉逻辑歧义、错误切行、特征分布未对齐、前置误拒绝、前置漏拒绝、成本高于收益、未采用版本。只公开人工合成例或脱敏聚合。>

## 7. 结论与下一步

<用数据回答：Simulator 是否可靠？相比 R009 解决哪些？最大剩余分布差距？是否真正观察到反馈修改并改善？规则能否恢复逻辑边界？是否已证明小模型前可识别无效候选？CPU 规则经济性？误拒正确接管？哪些仅离线估计？是否具备重验 PP-OCRv5_mobile_rec 的实验条件？下一轮唯一优先验证什么（技术假设/证据依据/最小实验/拟用模型/预期预算/对照/预注册验收）；不启动下一轮。>

---

**最终头部由发布同步器追加。** 不得在 REVIEW.md 内手工写自身报告 head 或“提交校验”段；`task/sync_pr_body.py` 回读时追加 base/measured/head、results.json SHA-256、REVIEW.md 归一化 SHA-256。若同步失败，本地保留同版正文并明确未发布。
