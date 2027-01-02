# R011-C — Autonomous Heuristic Learning and Policy Discovery

## 目标与前置

建立真正驱动 Coding Agent 修改程序的自动实验系统，不预写大量策略后编造学习理由。前置：
A/B 的冻结输入、指标、裁判、开发/回归 manifest 可用；合成预算 ledger 可工作；当前实验
分支与代码干净。真实 Real-Audit 与合成 Holdout 质量在本阶段禁止读取。

## 允许/禁止读取与代码结构

- 允许读取：A/B 公开契约、固定开发/快速/回归合成样本与失败、W0/W1/W2 观察、当前策略源码、
  旧 trial ledger、CPU 成本、Git diff/commit、真实开发反馈（仅 D 阶段允许的 Real-Adapt，
  不在 C 读取真实质量）。禁止读取保留集/Real-Audit、GT 作为策略输入、隐藏原始顺序、
  测试身份或利用样本 ID/路径特判；禁止运行时 NN/OCR/VLM/训练/外部模型；禁止外部付费模型。
- 建议实现 `heuristicdoc/reading_order/{schema,geometry,observations,policy_api,baselines,
  evaluator,metrics,matching,failure_mining,ledger,search,regression,replay,visualization}.py`、
  `policies/{initial,xycut,candidate_a,b,c,d,champion}.py`、`scripts/r011/{__main__,loop,
  benchmark,freeze,audit,report,verify,...}.py`、`tests/test_r011_*.py`；按工程实际合并，
  不创造无意义空模块。每条策略确定性、接收不可变白名单 PageObservation、返回完整合法排列、
  可给出可审阅 decision trace。

## 自动闭环（实际执行）

必须实现并实际使用：

```text
python -B -X utf8 -m scripts.r011 loop next
python -B -X utf8 -m scripts.r011 loop evaluate [--trial <id>]
python -B -X utf8 -m scripts.r011 loop compare
python -B -X utf8 -m scripts.r011 loop resume
python -B -X utf8 -m scripts.r011 loop status
```

每轮 Step：锁定当前代码 SHA/输入 → 跑当前策略并自动生成分数/失败 → Coding Agent 读真实
失败 → 聚合同机制案例并找相似成功 → 写 hypothesis/minimal test/预期 → Agent 实际编辑策略
源码 → Git 提交可复现新版本 → 同批旧/新配对评价 → 计算 fixed/lost/persistent/成本/字节 →
保留/拒绝/回滚/合并/换表示 → 写 append-only trial → 继续。当前会话无法由程序重新召唤时，
当前会话作为外层更新者连续执行；不得声称脚本自动调用了不存在的独立 Agent。

## 四条路线、预算与选择

- A 路线：空间几何/递归分解；B 路线：局部后继+全局图/环检测；C 路线：版面层次、类型、
  跨栏/图注；D 路线：自由表示。每路线同预算/公开契约/基础工具，从独立入口开始；首轮探索前
  不共享其他路线最佳代码/失败答案/成绩。实际没有四个独立上下文时用隔离 worktree 串行并写
  `SHARED_CONTEXT`。每条最多 30 次反馈修订，首阶段最多 5 次实质修订后跨路线比较，优先
  最有价值路线；允许早停但保存失败与依据。
- 单次快评默认固定 1000 页开发集；每 5 次/晋级做综合回归；行为修改与标量调参分开；只有
  同代码/输入/世界的封存输出可以复用，所有基线/候选/失败/调试/置换/回归/搜索/压缩前复测
  计入 400,000 policy-page evaluations，实际预占不足上限也停。
- 参数网格不等于代码学习。结构修改必须引用早期失败证据；至少两个真实 trial 有不同代码
  diff/同批 before-after/决定。收益停滞连续两轮只调参时暂停，用探针改变下一步决策；
  组合做无/A/B/AB 消融。

## 失败记忆、压缩与验收

- `trials.jsonl` append-only，字段遵循 HL_LOOP.md；change_type 只能用其六类。失败/回滚保留。
  自动生成 summary.csv、learning_curve.png、sample_efficiency.png、quality_vs_size.png、
  failure_distribution.png、policy_evolution.md；从真实 ledger 生成。
- 刷新冠军后简化/合并/删冗余，复测关键案例，破坏则回退并记录；最终保存 Best Quality 与
  Smallest Competitive，记录源码/部署字节/依赖/附加数据，禁止虚假短程序。
- 运行 `unittest tests.test_r011_*` 与 repo 回归；验证输入/标签/顺序泄漏拒绝、置换/ID 不变、
  非法输出、重复/缺失、空/单区域、跨栏/标题、环检测、指标手算、holdout/audit 搜索拒绝、
  ledger 只追加/预占/失败不退款、冻结/漂移/旧冠军可复现/回滚/报告同源/路径扫描。
- 验收：HL_LOOP_OBSERVED 有真实证据或诚实 TUNING_ONLY/SEARCH_ONLY；四路线/失败/版本/预算
  完整；在查看真实反馈前按 METRICS 顺序选并冻结 Vsim；保存路线冠军/未采用版本/停止理由。
  提交、封存、报告、回读后交接 D 的 Vsim SHA、代码/配置/manifest/依赖/预算。
