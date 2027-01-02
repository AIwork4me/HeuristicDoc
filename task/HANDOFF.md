<!-- HD-R010-CHAIN -->
> **当前任务 R010**　先读 [R010 主任务](R010/TASK.md)、[prompt](R010/prompt.txt)、[followup](R010/followup.txt) 与 [发布](R010/PUBLISH.md)。R009 已由项目负责人指定完成 R009-REVISE-02 收尾，最终 head 为 `6e83b3916c2e0071d2bd6ce94bc49fbfc3a3ed2a`；其状态 `PARTIAL / QUALITY_HOLD` 保留。

# Windows 交接 · R010 Document Simulator 与 Heuristic Learning

## 1. 版本链

- R009 最终实验 head：`6e83b3916c2e0071d2bd6ce94bc49fbfc3a3ed2a`（`experiment/r009-xtx`，PR #15）。
- 任务分支：`docs/r010`，直接父提交为上述 R009 最终 head；只改 `task/`。
- 任务 Draft PR：`docs/r010 → experiment/r009-xtx`。
- 任务提交完成后，`docs/r010` 的实际 HEAD 记为 `R010_BASE_SHA`；禁止在未知时编造或预填。
- 实验分支：`experiment/r010-xtx`，直接父提交为 `R010_BASE_SHA`；实验 Draft PR：`experiment/r010-xtx → docs/r010`。
- 若分支/PR 已存在，先核对父提交和内容，合法则复用；不重复创建、不覆盖已有工作。不得改变 main，不合并 PR，不强推。

## 2. 环境与数据

本机：Windows、AMD Radeon RX 7900 XTX、既有 Python/ROCm/PaddleOCR/ONNX Runtime 环境、R006–R009 本地封存轨迹。R010 新增预算中模型 inference、训练、GPU/NPU 推理、外部云模型 inference 与官方评分全部为 0。禁止为冒烟或调试加载模型。

R010 新策略/生成器开发只允许 Z+Adapt（N=1255，Q=566）。H/L/X 已曝光，禁止用于新拟合、阈值、生成器选择或策略；其历史结果只在 R009 收尾中保留。真实数据留在仓库外的非同步盘，公开输出只含脱敏聚合。

## 3. 执行顺序

1. 读取并核验 R009 最终 head、task/CURRENT 与 docs/r010。
2. 建立 R010 任务文件并先提交，发布任务 Draft PR；记录 `R010_BASE_SHA`。
3. 从 `R010_BASE_SHA` 建 `experiment/r010-xtx`，实现测试并通过后提交。
4. 第一阶段：A 原子模拟器与 Balanced Challenge Set；先锁保留配方，再提交代码、干净树运行、封存原始证据。
5. 第二阶段：B 可逆逻辑文本与 Oracle 1，再做 B0–B4 独立组装；只允许反馈驱动的单机制修订并保留旧版本。
6. 第三阶段：C 只用 Real-Fit 画像，G0 初版、最多两次单机制修订 G1/G2，按预注册规则选 G*；此时不打开 Real-Audit。
7. 第四阶段：D 实现隔离前置过滤；用 R009 原始逐槽记录做离线反事实回放、真实 CPU 计时和最多两次反馈修订。
8. 在访问任何保留组/Real-Audit 前统一冻结 A–D 代码、配置、输入、种子和对照；写仓库外不可覆盖回执。然后独立裁判一次性揭示 Balanced holdout、Natural holdout、Real-Audit 与全部冻结对照。
9. 用同一 aggregate 生成 `reports/r010/results.json` 与 `reports/r010/REVIEW.md`，同步实验 Draft PR 首帖并回读；保留失败版本和反例。

## 4. 证据与版本规则

每个检查点都遵循：提交实现 → 干净树记录实际 measured SHA → 执行 → 封存原始证据 → 聚合 → 单独提交报告 → 更新同一 PR 首帖 → 回读。不得所有阶段都写最后一个报告 SHA。优先复用 `scripts.submit_task`、`task/sync_pr_body.py`、已有私有验证逻辑；旧 R009 的导出器只支持 R008/R009，R010 必须实现独立兼容的导出/回读验证器，不得省略验证。

R010 最终建议至少保留这些检查点：`R010 task dispatch`、`R010-A initial simulator`、`R010-A validated simulator`、`R010-B oracle and assembly`、`R010-C G0`、`R010-C G*`、`R010-D initial gate`、`R010-D final gate`、`R010 unified freeze`、`R010 independent audit`、`R010 final report`。只提交真实执行过的检查点。

## 5. 发布

任务 PR 建好后，用 `gh pr view docs/r010 --json number,url,headRefOid,baseRefName` 核对。实验 PR 永远只有一个累计首帖；标题为 `R010 | Real-World-Aligned Document Simulator and Heuristic Learning for Regional OCR`。`task/sync_pr_body.py` 校验七节标题、SHA、状态、正文与代码变更范围；最终回读正文和 `results.json` SHA-256，桌面保存 R009/R010 最新正文，并把回读验证成功的 R010 完整 Markdown 放入 Windows 剪贴板。

不修改 R009 历史原始输出、账本、旧策略、冻结摘要或任务定义。R009 原 PR #15 只保留其修订报告；R010 不将 R009 的负结果重命名为成功。
