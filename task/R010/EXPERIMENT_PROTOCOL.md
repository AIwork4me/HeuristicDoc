# R010 实验协议、检查点与统一揭示

## 1. 先决条件

执行前核对：(1) GitHub 仓库只能是 `AIwork4me/HeuristicDoc`，git remote 不指向其他仓库；(2) `docs/r010` 的父提交是 R009 最终 head `6e83b3916c2e0071d2bd6ce94bc49fbfc3a3ed2a`（除非已有合法任务提交与其祖先可验证）；(3) 任务分支只改 `task/`，任务提交为真实 `R010_BASE_SHA`；(4) 实验分支从 `R010_BASE_SHA` 建、Draft PR base 为 `docs/r010`；(5) 本地预检确认模型/训练/GPU/NPU/云/官方评分入口全部禁用，新增调用计数为 0；(6) 数据许可/拆分/冻结清单已生成；(7) 测试与公开输出清理器可用。任何条件不满足，记录阻塞并继续不依赖它的离线工作；不要伪造回执或覆盖他人分支。

## 2. 真实检查点与顺序

1. `R010 task dispatch`：任务文件提交、任务 PR 创建、确认只改 task/；记录 R010_BASE_SHA。
2. 先建立实验实现与测试的最小可运行骨架；提交实现，干净树记录 measured SHA；执行 A initial 并保存失败样本/原始证据，生成 A 报告并单 commit。
3. `R010-A validated simulator`：修复失败生成器，保留旧版本，验证字形/像素/几何/GT，锁定保留配方；提交报告。
4. `R010-B oracle and assembly`：提交 B 实现；Oracle 1/2、B0–B4/B*、修订账本、R009 负例复现；报告。
5. `R010-C G0`：提交 G0 代码/参数/指标、干净树执行 1200 开发尝试，封存；报告。
6. `R010-C G*`：根据真实分布反馈做 G1/G2（最多两次单机制），选择并冻结 G*；报告；此时不打开 Real-Audit。
7. `R010-D initial gate`：提交隔离 worker/P1/P2 初始、真实 CPU 计时与 Real-Fit 回放；报告。
8. `R010-D final gate`：真实反馈修改 P*（最多两次）、完整对照/成本；报告。
9. `R010 unified freeze`：在打开任何保留组/Real-Audit 前，对 A/B/C/D 最终代码、配置、输入清单、阈值、种子、评估脚本、失败记录、版本选择依据统一 Git commit，提交后写仓库外不可覆盖冻结回执（实际时间/OS 创建时间，不手写伪造）。确认冻结先于任何质量揭示。
10. `R010 independent audit`：由独立裁判模块/子进程一次性读取 Balanced holdout、Natural holdout、Real-Audit 和冻结对照，做质量、分布、成本、Bootstrap；保存失败现场和读取范围。
11. `R010 final report`：单 aggregate 生成 results.json 与 REVIEW.md，提交报告、推送、同步同一实验 Draft PR 首帖、远端回读、桌面/剪贴板验证。

每一步记录实际命令、退出码、Git measured SHA（不是最后报告 SHA）、输入/输出摘要、时间、测试计数、失败和预算；原始证据仓库外。检查点报告 commit 只改变对应阶段 reports/r010 文件，不能把代码变更混进报告 commit 改变实测语义。

## 3. 数据与防泄漏

- 真实新开发仅 Z+Adapt；H/L/X 禁止进入 R010 新拟合/规则/阈值/生成器/策略选择。Real-Fit/Real-Audit 按 seed 20270102 预注册，来源/重复连通分量不跨组；冻结清单后才能跑新策略。
- 开发期只读 Real-Fit。Real-Audit 在统一冻结前只可读来源/像素去重连接信息，质量、特征分布、误差排序、个例都禁止；一旦泄露标记污染并披露，不重划分掩盖。
- 合成 holdout 的配方/输入先锁定，开发中不查看质量；D 的策略输入白名单/独立 worker 保持禁止字段不可达。最终所有保留组由独立裁判一次打开；不允许执行端根据保留结果选版本。
- 真实图像/裁图/GT/原文/原始教师输出/逐样本私有键/私有路径/字体文件/模型权重均不进入 GitHub；所有 report 先经敏感路径/真实文本扫描。

## 4. 冻结与统一揭示

统一冻结前，必须提交：
- A：G* 或最终模拟器版本、保留组配方、生成/字体/渲染/验证代码、manifest。
- B：B* 行界策略、全部 B0–B4 对照、Oracle 1/2 输出、歧义/失败记录。
- C：G*/G0/G1/G2、Real-Fit 分位数箱、特征/距离评估代码、Real-to-Real 脚本。
- D：P* 及所有对照、隔离 worker、白名单 schema、CPU 计时脚本、Real-Fit 决策封存、成本字段、未采用版本。
- 统一 aggregate schema、指标公式、Bootstrap 设置、评估入口、失败记录与版本选择依据。

先 Git commit，后生成冻结回执（仓库外只读文件 + manifest 摘要 + 真实时间 + commit SHA），不得手工改时间；确认冻结 commit 早于任何保留组质量读取。统一审计入口要校验冻结 SHA/回执、工作树、代码摘要和访问状态；未冻结即拒绝打开保留组；重复揭示被记录并阻断。技术异常分“未读质量/部分读取/完整读取”，并保留现场，不把已读数据称未见。

## 5. D 隔离与回放协议

真实槽先由外层调度读取图像，生成只含允许字段的匿名 payload/临时缓冲；策略 worker 在独立进程（或等价强隔离）运行，只接受 schema 白名单字段并输出 decisions（pass_or_reject、reason_code、visible_features、policy_version、cpu_time、feature_time、decision_time、error）。外层先写并封存全部 decisions，再由裁判关联 GT、T、RM、成本、W_i、接受状态、历史时间。负控变换：假 GT、假教师回答、假历史时间、来源交换、输入顺序改变；策略决定必须逐槽一致。禁止一边读标签一边路由。

P0 Always Pass 必须逐槽复现 R009 V0 对应组 RM 状态/文本/接受与拒绝；P-AllReject 必须回退原 T、自主接管=0、大模型抵扣=0；P-Random 固定种子同覆盖量多次重复不挑最好。成本检查：c_i 只用原已记录 ONNX 前向+解码；W_i 用 R008 严格历史可归属；原无模型调用槽 c_i=0；缺成本完整 Net Saving=null；T 基线方向与 RM 增量分开。CPU 计时主分析遵循 METRICS 单进程单线程协议，真实测新规则，不重测/覆盖历史耗时。

## 6. 最终评估与报告

最终独立评估必须一次性覆盖 Balanced Challenge 保留组、Natural Distribution 保留组、Real-Audit 真实分布、Real-Audit 原始 RM 对照、Real-Audit P* 反事实回放、B0/B1/B2/B3/B* 组装对照、G0/G* 分布对照。保留组输入/评估代码/输出摘要绑定冻结。允许同一次统一评估中运行全部冻结对照和预注册统计，不得揭示后调参。

最终 aggregate 同时生成 `reports/r010/results.json` 与 `reports/r010/REVIEW.md`；七节严格匹配同步器：版本与范围、上轮意见处理、配对结果、本轮验收、复现与原始证据摘录、失败与反例、结论与下一步。首屏按任务要求列出最重要发现、R009 主要失败、生成量、字形/渲染、Oracle 1/2、G0→G*、实际反馈修订与增量、门控避免计算、保留正确接管、CPU 费用、相对 RM 与原 T/PaddleOCR-VL 的证据、是否值得继续。每个判据含定义/阈值/分子/分母/95%区间/通过或失败/证据不足/影响，并给出 SIMULATOR_VALIDITY、SERIALIZATION_VALIDITY、BOUNDARY_POLICY、DISTRIBUTION_ALIGNMENT、HEURISTIC_ITERATION、PRE_FILTER_QUALITY、PRE_FILTER_COST、EVIDENCE_INTEGRITY。

报告必须中文（算法名/术语可英文），包含真实命令、退出码、测试执行/通过/失败/跳过/未执行数、模型调用/官方评分计数、输入/输出 SHA、冻结回执、UTC 顺序、预算、失败/反例、未采用版本、环境/CPU/OS/Python/依赖、随机种子。不能把关键结论仅放日志/外链/附件；须可直接复制给独立主审。最终把回读验证成功的 Markdown 存桌面并放入剪贴板。

## 7. 状态、停止和恢复

`status` 用 COMPLETE/PARTIAL/BLOCKED/FAILED，研究决定单列。完成准备充分的负实验可工程 COMPLETE，但研究门槛未过须写 SIMULATOR_HOLD/DISTRIBUTION_HOLD/POLICY_HOLD/COST_HOLD/EVIDENCE_HOLD 等，不得写通过。工程收尾与研究质量分开表述。

恢复：读取本地 revision ledger、checkpoint 文件、冻结 manifest/回执、私有决策与测试回执；核对任务父提交/measured SHA/报告范围。保留旧失败/未采用版本和已读质量标记，不重新打开保留组来改善结果。遇网络故障保留同版本地正文/提交并声明未完成；不可用旧正文冒充最新回读。最终停止于 R010 独立审阅；不合并、不改 main、不启动 R011。
