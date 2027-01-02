# R011 实验协议、检查点与独立审计

## 1. 启动预检

1. 核实远端仓库仅 `AIwork4me/HeuristicDoc`、origin 与 push URL 一致，当前用户 `AIwork4me`。
2. 核实 R010 最终 head 是 `docs/r011` 的祖先；任务 PR 只含 `task/`；实验分支从任务分支
   实际 head 建立，实验 PR base 是 `docs/r011` 且唯一。
3. `gh pr view` 回读任务 PR 的 number/head/base/Draft/body；不重复创建、不覆盖他分支。
4. 预检 R006/R011 状态、OmniDocBench 源文件 SHA、R006 full-02 文件数、可用磁盘；禁止清理
   用户工作区。
5. 确认模型/OCR/VLM/训练/GPU/官方评分入口被 guard 禁用；本轮计划模型调用 0。
6. 先冻结真实角色 manifest 与 L2 候选过滤合约，再运行任何策略结果。

本地路径由环境变量/默认发现决定，不在公开报告写私人绝对路径。示例状态变量：
`R011_STATE`（私有生成/评价/账本）、`R011_FREEZE_DIR`、`R011_OMNI_GT`、
`R011_OMNIDOCBENCH_IMAGES`、`R011_R006_FULL02`。缺变量时由仓库相对/本机默认安全发现并
记录摘要，不把路径写入报告。

## 2. 检查点与提交顺序

### CP0 task dispatch

提交 `task/R011...` 与 `task/CURRENT=R011`，更新 README/ROADMAP/HANDOFF/REVIEW_LOOP；推送
`docs/r011`，创建任务 Draft PR；记录真实 `R011_BASE_SHA`。只改 `task/`。

### CP1 R011-A

先提交接口/数据/裁判/基线/测试实现；干净工作树记录 `A_measured_sha`；运行 `index` 生成
真实角色冻结、`preflight` 验证、R0/R1/R2/T 基线评价、L1/L2/L3 接口对账；封存私有输出；
生成阶段聚合报告（可以复用总报告脚本的阶段模式）单独提交；推送、更新实验 PR、回读。
不先看 Real-Audit 质量。

### CP2 R011-B

提交生成器/世界模型/故障/反例/测试，记录 `B_measured_sha`，按预算生成合成角色与至少 10 对
不可辨识反例；验证 W0/W1/W2 输入字段、模板族独立性、故障语义；封存；报告；回读。

### CP3 R011-C

提交 policy API、metrics、failure mining、search/loop/ledger/regression/simplification；
记录 `C_initial_measured_sha`；真实执行四路线各自初始/修订：`loop next` 写失败假设和最小
实验，外层 Coding Agent 实际编辑策略文件、提交真实 Git 版本，`loop evaluate` 同批评价，
`loop compare` 计算修复/损坏并写 trial，决定保留/拒绝/回滚/更换表示。旧版本保留，最终封存
`Vsim` 与各路线冠军/未采用版本；报告；回读。环境不能重新调用 Agent 时，当前会话就是外层；
没有四个独立上下文时必须标 `SHARED_CONTEXT`。

### CP4 R011-D

1. 冻结 `Vsim`（代码/输入/依赖/配置/manifest/记录），写仓库外只读 receipt；只在 Real-Z
   首测（不得调 Vsim），保存首次结果和代码 SHA。
2. Real-Adapt 上做真实反馈修订，最多 5 次；每次记录前版本、失败机制、合成是否出现、
   模拟器缺什么、最小合成反例、修改代码、修复/损坏、旧合成回归保持、是否采用、真实触发
   次数。失败/回滚也计数。零修改允许，但不能解释为零 Gap。
3. 在正式审计前统一冻结 `Vsim/V*`、四路线冠军、R0/R1/R2/强基线、W0/W1/W2、最小策略、
   T、指标/选择/裁判、数据清单、代码/依赖/预算，并创建只读 receipt。确认 freeze 早于
   Real-Audit/Synthetic-Holdout 读取。
4. `audit` 一次性读取 Synthetic-Holdout、Real-Audit、合法可用的外部 Chunkr（若标注语义
   和许可已验证）以及预注册消融；记录开始/结束 UTC、读入范围、结果摘要、失败、源聚类
   Bootstrap。重复揭示被拒绝并追加审计事件。
5. L3 只能复用真实识别内容：先用 T 复现历史输出（至少与已有 1,646 可逐字节子集对账），
   再检验新顺序是否改变区域合并/裁图/请求身份；无法证明等价的页面单列不可回放，不静默
   排除。若全量不可证明，官方对照 `NOT_RUN/INSUFFICIENT_REPLAY`；可报告受限合法子集。

### CP5 R011-E

完成英文文档、demo/reproduce/verify、图、HTML、动画、Community 草稿；扫描隐私/许可；
生成最终 `reports/r011/{results.json,REVIEW.md,LEARNING_HISTORY.md,REPRODUCE.md,
POLICY_EXPLAINER.md}` 与图；全量测试；最终实验 PR 首帖同步和实际回读；桌面/剪贴板核验。

每个检查点：代码提交 → 干净树记录实际 measured SHA → 执行 → 私有原件封存 → 同源聚合 →
单独报告 commit（只改报告目录） → push → 回读。报告 commit 不能冒充代码测量 commit。

## 3. 冻结 receipt

仓库外只读 JSON 至少包含：schema、version、created_utc、git HEAD/branch/clean、代码指纹、
task/R010 base、真实角色 manifest hash、合成配方/seed、L2 过滤合约 hash、指标/裁判代码
hash、预算 ledger hash、全部候选策略文件 hash、输入清单 hash、选择规则与选择结果、
read_only=true。写后设置只读；默认不覆盖，重复创建失败。

`audit` 读取前校验 receipt SHA/代码/树干净/冻结时间早于自身 started UTC。已存在揭示记录
时只允许 resume 未执行部分；结果被读取后不能重新调参。冻结/揭示异常保留现场并追加
`violation`，不把已读数据写成未见。

## 4. 真实反馈边界与顺序

- Real-Z：运行冻结 Vsim，记录首测；其后无论 Agent 是否看到聚合结果都记入
  `feedback_visibility`。Real-Z 永不作修改理由。Vsim 在最终 Real-Audit 的同口径结果作为
  KPI1 主要证据，Real-Z 保留首测。
- Real-Adapt：每次反馈读取都记 `feedback_event`（范围、文件 hash、涉及来源/页面聚合），
  每个策略修改挂接一个或多个早期真实失败证据。不得把 Real-Audit 作为反馈或选择依据。
- 修改分类：`POLICY_UPDATE`, `SIMULATOR_UPDATE`, `CALIBRATION`, `ENGINEERING_FIX`；
  分别累计；真实反馈触发总数、实际采用/撤回数、最终效果分开。
- Vsim 冻结后真正进入真实阶段；如果后续发现模拟器缺陷，保留 Vsim 原成绩并建立 V* 新版本，
  不得回写 Vsim。

## 5. 完整性与隐私

- 私有状态含真实图像路径/GT/原始顺序/逐样本标识，不能提交。公开聚合只使用项目符号化的
  统计、合成反例、代码/测试和哈希；不出现真实文本摘录、裁图、原始模型答案、机器用户名、
  私钥、模型权重。
- 所有报告先跑敏感扫描和泄漏负控：改变 GT/教师/原始 ID/来源/路径/历史字段必须不改变
  策略输出；伪造/删除字段被 schema 拒绝。无法证明 OS 级隔离时使用独立子进程、临时白名单
  和披露剩余风险。
- 缺测为 `UNKNOWN`，零分母 `null`，不可用为 `UNAVAILABLE`，未执行为 `NOT_RUN`，证据不足为
  `INSUFFICIENT_EVIDENCE`；不把 0 当缺测。

## 6. 恢复

持久化：当前阶段、最后一个成功 trial、预算已用/剩余、最佳策略 SHA、冻结状态与范围、已读
数据角色、未执行审计、下一命令、下一假设、PR 状态/head。恢复时校验 manifest/code hash；
不一致暂停并保留现场。绝不重复消耗已完成有效预算、重开正式审计集或为改善结果重置历史。
