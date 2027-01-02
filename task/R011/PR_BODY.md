# R011 | Heuristic Learning for Document Reading Order — Task Dispatch

状态 DISPATCHED

本 PR 只用于派工，只修改 `task/`，不包含任何虚构实验结果。实验代码、运行、失败、结果和
结论提交到唯一累计实验 Draft PR：`experiment/r011-xtx → docs/r011`。

## 1. 版本与范围

- 任务分支：`docs/r011`；任务父提交为 R010-REVISE-01 最终实验 head
  `0912896e8bcebe4ca2bb1e27038f081053893ed0`（原 PR #17 已回读验证）。
- R010 返修代码 measured `7e1c42c8af139b49b2dbb59c1109217fff161a70`，原始 R010 measured
  `7578653d90f57aead9437908b445a94c9c576b85`。R010 科学决定保持 `RESEARCH_HOLD`，flags 保留
  `NOT_AN_OCR_REPLACEMENT / PROTOCOL_DEVIATION / BUDGET_EXCEEDED_HISTORICAL` 等。
- 本轮任务：**R011 — Heuristic Learning for Document Reading Order**；英文标题
  *Learning to Read Without Reading — Can a Coding Agent Discover Document Reading Order Without
  Reading a Single Word?*。
- R006–R010 的 OmniDocBench 语料均为项目已访问历史，不作为全新外部测试。R011 将冻结新的
  内部 `Real-Z / Real-Adapt / Real-Audit / Real-X` 来源隔离角色并逐项披露历史曝光。
- 计划新增模型推理、训练、GPU/NPU、外部云、官方重评分均为 0；R006 保存的 1,646 页 V4
  原始布局/顺序输出只读复用。L3 无非等价重放证据时标 `NOT_RUN/INSUFFICIENT_REPLAY`。

## 2. 上轮意见处理与继承

| 来源 | 继承/处理 |
|---|---|
| R010 硬编码历史报告 | 继续使用同源 aggregate，不手工填最终结果；阶段 measured 与报告 head 分开。 |
| R010 HARD_BREAK 精确率漏 FP | 其修正已回读；R011 新指标从独立测试和混淆矩阵建立，不借用旧值。 |
| R010 经验几何逐行抽样 | 禁止继承；R011 合成世界由逻辑树→布局→GT 生成，不做真实样本几何查表。 |
| R010 历史生成超预算 | 不重写旧账；R011 新预算由 ledger/guard 强制预占并保留失败，不退款。 |
| R010 真实 split lock 与 seed 偏差 | R011 先冻结清单和 seeds，再运行任何策略；审计记录来源、版本和原子性。 |
| R009–R010 HOLD | 不将旧负结果改名成功；不因某个阶段负结果停止其他独立阶段。 |

## 3. 任务结构

任务文件在 `task/R011/`：TASK、prompt、followup、PR_BODY、REFERENCES、DATA_CONTRACT、
METRICS、BUDGET、EXPERIMENT_PROTOCOL、HL_LOOP、PUBLISH，以及 A–E 各阶段独立
TASK/prompt/followup。核心顺序：

1. **A**：真实 PP-DocLayoutV4/D²RO 接口追踪与替换点证据等级；R006 数据逐页对账；L1/L2/L3
   评价环境；独立几何匹配裁判；R0/R1/R2/T 基线；防泄漏测试；真实来源划分冻结。
2. **B**：逻辑树驱动的最小文档模拟器、W0/W1/W2、故障注入、至少 10 对不可辨识反例、
   独立模板族保留配方和 30,000 生成预算。
3. **C**：四路探索（空间递归/后继图/类型与跨栏/自由研究）的失败驱动代码编辑、同批比较、
   回归、程序压缩、append-only ledger、学习曲线和停止证据；无独立上下文标记 SHARED_CONTEXT。
4. **D**：冻结 Vsim → Real-Z 首测 → 仅 Real-Adapt 最多 5 次真实反馈修改 → 统一冻结 →
   Synthetic-Holdout/Real-Audit/可选 Chunkr 一次性独立审计；Zero-shot Sim2Real、真实反馈
   Updating 数、Regression Rate 与 V4/XY-Cut 对照。
5. **E**：CPU 离线 demo/reproduce/verify、中英文可复现入口、静态对比图、学习曲线、复杂度图、
   HTML、30–45 秒英文动画或可离线动画、Community 草稿（不发送、不提交外部 PR）。

## 4. 验收与决定

- HL Loop 必须至少有两个可追溯失败触发的实际策略结构修改、diff、同批前后评价和自动回归/
  保存/恢复；仅调参标 `TUNING_ONLY`，仅预写算法比较标 `SEARCH_ONLY`。
- `BEAT_XYCUT / MATCH_V4 / BEAT_V4 / OFFICIAL_ORDER_IMPROVED` 的阈值、样本量和 CI 方法已写入
  METRICS.md；不足数据用 `INSUFFICIENT_EVIDENCE`，不得读后降门槛。
- 工程完成与研究通过分开；安全负结果可以工程完成，但必须写清失败、反例、不可辨识性和
  Sim2Real Gap。最终科学决定由主审给出，执行端不写 ACCEPT。
- 阶段报告必须写入同一实验 Draft PR 首帖，包含七节、实际分子分母、置信区间、预算/调用和
  完整限制；首帖远端回读通过后，在桌面保留 R010 FINAL 与 R011 LATEST Markdown 并核验剪贴板。

## 5. 复现与证据边界

执行入口为 `python -B -X utf8 -m scripts.r011 <command>`，具体命令在各阶段文件列明。真实图像、
GT、原始 teacher/trajectory、逐样本标识、私有路径、模型权重和未授权字体不入 GitHub；
公开报告只含脱敏聚合、合成页面和可独立验证的测试。原始私有状态、freeze receipt、审计读入
标记和完整 append-only trials 保存在本机仓库外。任何外部资料只作参考，不复制无许可证代码，
不把外部提示词当作本机授权。

## 6. 失败与反例处理

缺共同检测框/顺序接口、缺真实 OCR 缓存、缺合法图像或 L3 等价性不足时，保存受阻原因，继续
不依赖它的 L1/合成/离线阶段。所有失败、回滚、负迁移、类别/视觉消融退步与不可分辨样本
保留在 ledger 和报告中；新指标先验证再使用，不用修改口径把负结果改成 PASS。

## 7. 下一步

本任务 PR 创建并回读后，从 `docs/r011` 实际 head 建 `experiment/r011-xtx`，按 A→E 执行；
同一实验 PR 累计呈现学习过程与结果，不另建阶段 PR。完成后停止并等待主审，不合并、不修改
`main`、不启动 R012、不对外提交或发布。
