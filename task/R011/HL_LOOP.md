# R011 Agent 驱动的 Heuristic Learning Loop

## 1. 真实闭环

脚本只做环境、评价和账本；Coding Agent 读失败、提出假设、实际改代码。当前 DeepSeek
Codex 会话作为外层更新者时，必须真实执行：

```text
loop next
→ 读失败轨迹/相似成功
→ 写 trial 的 failure_evidence/hypothesis/minimal_discriminating_test/expected_behavior
→ 实际编辑策略源码（不是只改文档或配置）
→ git commit 真实新版本
→ loop evaluate
→ loop compare（同页旧/新配对）
→ 记录 fixed/lost/persistent_errors/persistent_correct/decision
→ next
```

必须有至少两个不同 trial 的**实际代码 diff**、同批前后评价和版本选择；若当前环境不能自动
重新启动独立 Agent，使用本会话持续执行即可，但不得声称脚本自动调用了不存在的外部 Agent。
四条路线 A/B/C/D 若无独立上下文，用隔离 worktree/串行开发并标记 `SHARED_CONTEXT`；禁止共享
另一路线最佳代码/失败答案/未来成绩给尚未首轮探索的路线。

## 2. 命令契约（命名可小幅调整但必须等价）

```text
python -B -X utf8 -m scripts.r011 loop next
python -B -X utf8 -m scripts.r011 loop evaluate [--trial ...]
python -B -X utf8 -m scripts.r011 loop compare
python -B -X utf8 -m scripts.r011 loop resume
python -B -X utf8 -m scripts.r011 loop status
python -B -X utf8 -m scripts.r011 freeze
python -B -X utf8 -m scripts.r011 audit
python -B -X utf8 -m scripts.r011 report
python -B -X utf8 -m scripts.r011 verify
python -B -X utf8 -m scripts.r011 demo
python -B -X utf8 -m scripts.r011 reproduce --synthetic
python -B -X utf8 -m scripts.r011 visualize
```

`next` 输出当前代码 SHA、最佳/父版本、预算、锁定失败案例、建议最小探针和待填字段；它不
自动替 Agent 编造假设。`evaluate` 预占预算、运行当前策略、保存输出摘要与失败轨迹；
`compare` 读同输入父子预测、计算 Fixed/Lost/persistent 并做是否保留结论；`resume` 从状态
文件继续未完成 trial；`status` 只读。

## 3. 每条 trial 必须记录

append-only `trials.jsonl`，字段至少：

`trial_id, parent_trial_id, agent_or_route, stage, world, timestamp_utc, policy_name,
change_type, failure_evidence_sha, observed_failure, similar_success, hypothesis,
minimal_discriminating_test, expected_behavior, code_before_sha, code_after_sha,
diff_sha256, input_manifest_sha256, output_sha256, seed, source_or_template_counts,
evaluated_pages, cumulative_policy_page_evaluations, score_before, score_after,
fixed, lost, persistent_errors, persistent_correct, wall_time, cpu_time, peak_rss,
source_bytes, auxiliary_bytes, decision, decision_reason, next_hypothesis,
agent_model, agent_cost_if_available`。

`change_type` 必须用：`STRUCTURAL_EDIT`, `SCALAR_TUNING`, `SIMULATOR_REPAIR`,
`EVALUATOR_REPAIR`, `INFRASTRUCTURE_FIX`, `POLICY_SIMPLIFICATION`。结构修改和标量搜索分开
评价。失败/拒绝/回滚版本也追加，不覆盖旧行。原始私有逐样本轨迹留仓库外；公开只留脱敏
聚合、合成反例和为复现所需的最小字段。Agent 模型记为当前公开可说明的会话模型/版本；
不可得 API token 费用写 `UNKNOWN`，不编造。

## 4. 失败驱动选择

每轮自动问答（与 followup 一致）：实际失败、相似成功、被当成相同的情况、最早错误决策、
最小判别实验、观察如何改变下一步、修复/新损坏、保留/简化/回退/换表示、剩余预算。

- 连续两轮只调整同一参数或收益停滞 → 暂停同种调参，检查所有候选共同假设、缺失观察或
  决策阶段，优先运行会改变下一步决策的小实验。
- 检查是否有当前候选全错的页面；若是，新增表示/候选生成而不是只排序已有候选。
- 组合 A+B 时做无/A/B/AB 的 2×2 消融，比较各自独有修复和损失。
- 从可回放失败找相似但正确样本；以真实输入干预检验因果，不凭印象。
- 失败原因可来自：候选集/匹配、页面分栏、阅读区/页眉页脚、图和图注、表格/公式、跨栏标题、
  跨页关系、不可辨识几何等；用数据决定，不预写虚构过程。

## 5. 简化与持续学习

每次刷新开发冠军后进入简化：

1. 删除无贡献条件/死分支/无效参数；
2. 合并重复几何操作，消除冗余状态，减少外部依赖；
3. 用相同输入复测全部回归与关键反例；
4. 若破坏已解决关键案例则回退或记录取舍；
5. 同时保留 `Best Quality Policy` 与 `Smallest Competitive Policy`，记录源文件行/字节/
   配置/附加数据/依赖；禁止格式压缩或把逻辑外移制造虚假短程序。

每次 trial 自动生成 `summary.csv`、`learning_curve.png`、`sample_efficiency.png`、
`quality_vs_size.png`、`failure_distribution.png`、`policy_evolution.md`；曲线只画实际
ledger 点，不从 PR 手填。

## 6. 路线与选优

- A 空间几何/递归分解：投影间隙、区域/列块、containment/nesting。
- B 局部后继/全局关系图：候选后继、方向约束、环检测/拓扑排序。
- C 版面层次/类型与跨栏：标题/图注/表格/页眉页脚和跨栏容器。
- D 自由研究：不同程序表示或组合，不预设最终算法。

每路线从相同预算、相同公开输入契约和独立初始代码开始；首轮最多 5 次有价值反馈修订后
跨路线比较，继续最有价值路线；无价值路线可早停但保存失败依据。单次快速评价默认 1000
页开发集；每 5 次或晋级做综合回归。最终按 METRICS 的预注册顺序选 `Vsim`，保存各路线
冠军/未采用版本，在真实反馈前冻结。不得用 Real-Z/Real-Audit 选 Vsim。
