# R011 指标、统计与选优口径

## 1. 评价对象与合法性

每页的评价对象是固定候选集合 `C`（匿名区域 token 与裁判映射），GT 是可区分的候选序列
（含已预注册等价组处理）。输出必须是 `C` 的**完整合法排列**：每个 token 恰好一次，不增删、
不重复；空页返回 `[]`，单区域返回该单 token。非法类型、缺失/多余/重复 token、NaN/异常、
超时、崩溃均计入该页失败（指标产生惩罚，不删除分母）。

候选集合、区域匹配和 GT 序列由独立裁判固定；策略不能选择只评价容易子集。L1 投影身份在
匿名 token 上评价；L2 使用与顺序无关的几何匹配。L3 若只可回放子集，报告覆盖率和局限。

## 2. 核心排序指标

设页 `p` 的 GT 序列 `G_p=(g1..gn)`，预测序列 `P_p=(p1..pn)`（token 映射回同一 GT 身份空间）。

1. **Page Exact Match (EM)**：`1[P_p == G_p]`，按页二值；宏平均。L2 的完全一一匹配页面单独
   报告，部分匹配页面不计入 strict EM 但计入部分排序质量。
2. **Normalized Order Edit**：对 token 序列用单位代价 Levenshtein（插入/删除/替换=1）；每页
   `ED(P_p,G_p)/max(len(P_p),len(G_p))`，两序列空时 `null`，宏平均。主指标对完全匹配页和
   不完整页都纳入（L2 匹配子集口径另列）；数值越小越好。
3. **Pairwise Accuracy**：GT 中所有可区分无序 token 对；预测相对顺序与 GT 相同数/总数。
   等价组内部对的不可判别对从分母排除并报告 `indistinguishable_pairs`；n<2 时 `null`。
4. **Successor Precision/Recall/F1**：GT 直接相邻有向对集合与预测相邻有向对集合的多重集合
   交集/各自大小；跨页微平均 P/R/F1，空分母 `null`。报告 `n_successor_tokens`。
5. **Kendall's Tau**：完整排列的 Kendall tau-b；`C`=一致对，`D`=不一致对，`T`=并列对，公式
   `(C-D)/sqrt((C+D+T_x)(C+D+T_y))`。排列中无重复 token 时 `T_x=T_y=0`；等价组并列按
   GT 侧处理并披露；n<2 或分母 0 返回 `null`。反向排列期望 `-1`。
6. **Cross-column Jump Error**：仅在合成逻辑树或裁判提供合法 `column_id` 时计算。遍历预测
   序列的相邻迁移；若从列 `c` 跳到其他列 `c'` 时，`c` 中仍有尚未出现的区域，记一次跨栏
   跳错；率=错误迁移数/有列信息的相邻迁移数，0 分母 `null`。真实页面没有可靠列真值时
   `null / APPLICABILITY_UNKNOWN`，不得用该指标偷偷读取 GT 顺序。
7. **Fixed / Lost / Regression Rate**：
   - Fixed = baseline 页 EM=0 且 candidate 页 EM=1；
   - Lost = baseline 页 EM=1 且 candidate 页 EM=0；
   - Both correct / Neither correct 分离计数；
   - Regression Rate = Lost / baseline 原本正确页数；0 分母 `null`。
   另报告 `severe_lost`：原 EM=1 且 candidate 的 Order Edit 增加 >0.25（预注册阈值）。
8. **Order Coverage**：有效可比较页/全部页；对 L2 另报告匹配 GT 数/全部 GT、未匹配 GT、
   未匹配预测、重复检测、full one-to-one pages、partial pages；对每层每个方法同口径。
9. **CPU**：单调高精度时钟，单进程单线程；报告 warmup、repeats、中位/P95/P99 页耗时、均值、
   峰值 RSS、加载/冷启动、特征/决策分项。成本主指标为完整遍历中位总时间；GPU/NPU 不用于
   本任务评价。
10. **程序规模**：源码非空行、源文件字节、配置字节、查表/附加数据字节、部署依赖；分别
    `Best Quality` 与 `Smallest Competitive`；不得靠压缩格式/外移逻辑制造虚假短程序。

EM、部分匹配 Order Edit、覆盖率和官方 Reading Order Edit 分开报告；局部 pair 正确率高不
能掩盖整页逻辑错误。所有零分母返回 `null`，缺失/不支持返回 `UNKNOWN`，不得写 0 代替。

## 3. 数据划分与统计

- 合成：固定开发综合集、1000 页快速迭代集（开发集子集，不额外造页）、固定 Regression、
  独立模板族未见的 Synthetic-Holdout、Stress、Ambiguity。模板族/页面为聚类；开发选择按
  模板族等权 Order Edit，防止大模板压倒。
- 真实：冻结 Real-Z、Real-Adapt、Real-Audit、Real-X，来源组不跨。Real-Z 只首次迁移观测，
  Real-Adapt 可反馈，Real-Audit 统一冻结后一次性。普通 OmniDocBench 已历史访问，不可称
  完全未知外部测试。
- 统一来源聚类配对 Bootstrap：固定 seed `20270113`，至少 2000 draws；每个 draw 对真实来源
  有放回抽样，同一来源内所有页面一起进入，**同一 draw 所有候选使用相同来源集合**。报告
  point estimate、95% CI、有效/无效 draws、来源数、页面分母、退化（如保留 U 少时 CI [1,1]）。
  若实际来源少于 30 或有效页 <200，MATCH_V4 必须 `INSUFFICIENT_EVIDENCE`。
- 分桶单列：单栏、双栏、三栏以上、复杂布局、论文、书籍、报纸、表格密集、公式密集、中文、
  英文、混合/其他；按真实 `page_attribute` 或合成模板族预先冻结，不在看结果后分桶。
- 区间报告至少覆盖：Order Edit 点估计和配对 delta、EM、Pairwise、Successor F1、Fixed/Lost/
  Regression Rate。Wilson 区间可用于二项描述但不得冒充来源聚类 CI。

## 4. 世界模型消融

在**同一候选集合和同一策略代码**上比较 W0（纯几何）、W1（+粗类）、W2（+非神经视觉统计）；
另可报告为每层分别优化的最好策略，但必须与同代码消融分开。删除信息后的 loss、修复、回归、
CPU/部署字节和不可辨识比例均报告。W2 若只覆盖受控子集，必须给出子集来源与不能外推的边界。

## 5. 预注册判据（在看到 R011 正式结果前冻结）

- `HL_LOOP_OBSERVED`：≥2 次由可追溯开发失败触发的实际策略结构修改；每次有真实 diff、
  同批前后评价、修复/新损坏、自动 ledger/版本保存/恢复。只有参数调整=`TUNING_ONLY`；
  只有预写算法比较=`SEARCH_ONLY`；下降也证明学习过程但不是有效改善。
- `BEAT_XYCUT`：Real-Audit 相同可比较页，HL 宏平均 Normalized Order Edit 比 XY-Cut 低，
  按真实来源聚类的配对 95% CI delta 上界 <0。
- `MATCH_V4`：存在真实原始 V4 顺序对照和未污染的共同候选输入；≥200 有效审计页且≥30 来源；
  `delta = HL - V4` 的宏平均 Order Edit 配对 95% CI 上界 ≤0.005；完整可比页 EM 下降不超过
  1 个百分点；严重新增失败、未覆盖范围和每页缺失披露。
- `BEAT_V4`：满足 MATCH_V4 输入/证据要求，且 delta 双侧 95% CI 上界 <0；同时报告文档类型、
  栏数、复杂度和语言的分层退步。
- `OFFICIAL_ORDER_IMPROVED`：同版本、同完整 1,651 页、可验证合法重放的官方配对评测中
  Reading Order Edit 改善，Text/Table/Formula 等内容指标没有隐性破坏；若无法证明输入、
  识别请求身份、缓存等价或完整输出，`INSUFFICIENT_EVIDENCE`，不得用子集冒充全量。
- `ZERO_SHOT_TRANSFER`：零真实反馈的 Vsim 在 Real-Z 首测结果只记录，不作为选择条件；
  另报统一冻结后 Vsim 在 Real-Audit 的同口径结果，禁止用 Real-Z 调 Vsim。

科学决定可为 `BEAT_XYCUT_PASS/FAIL/HOLD`、`V4_REPLACEMENT_MATCH/BEAT/FAIL/HOLD`、
`HL_LOOP_OBSERVED/TUNING_ONLY/SEARCH_ONLY`、`OFFICIAL_NOT_RUN` 等独立字段，禁止执行端写主审
`ACCEPT`。工程完成不等于科学门槛通过。

## 6. 选优规则

查看真实反馈前的合成冠军 `Vsim` 依次比较：

1. 合法完整排列且输入无泄漏；
2. 固定开发综合集按模板族等权的 Normalized Order Edit 更低；
3. 整页 EM 更高；
4. 严重回归更少；
5. CPU P95 更低；
6. 部署字节更少；
7. 更早版本。

保存每条路线冠军和未采用版本；进入真实阶段前冻结 Vsim 的 code SHA、输入字段、依赖、配置、
数据 manifest、选择记录和摘要。不得用 Real-Z/Real-Audit 选择 Vsim。
