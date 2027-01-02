<!-- HD-R010-CHAIN -->
> **当前任务 R010**　当前只执行 R010。按 [入口](R010.md)、[主任务](R010/TASK.md) 与 [总提示](R010/prompt.txt) 依次完成 A、B、C、D；阶段与冻结点以任务文件为准。
>
> R009 已按用户指定完成 R009-REVISE-02 收尾：状态 `PARTIAL`，主决策 `QUALITY_HOLD`，附加 `COST_HOLD`、`EVIDENCE_LIMITATIONS`；最终提交 `6e83b3916c2e0071d2bd6ce94bc49fbfc3a3ed2a`。R009 不构成有效替换或研究 ACCEPT。当前 R010 由用户显式授权，范围仅限无模型 Simulator 与离线研究。

# HeuristicDoc 任务台

[路线图](ROADMAP.md) · [当前指令](CURRENT) · [R009 收尾审阅](R009/REVIEW.md) · [R010 主任务](R010/TASK.md) · [R010 指标](R010/METRICS.md) · [数据契约](R010/DATA_CONTRACT.md) · [实验协议](R010/EXPERIMENT_PROTOCOL.md) · [发布](R010/PUBLISH.md)

[实验提交与审阅流程](REVIEW_LOOP.md) · [PR 正文模板](PR_BODY.md) · [正文核验程序](sync_pr_body.py)

**当前派工 R010 — Real-World-Aligned Document Simulator and Heuristic Learning。** 目标不是立刻提高真实 OCR 成绩，而是在零新模型调用条件下，建立可验证的文档模拟器、可逆逻辑文本组装、面向真实 C5 的分布对齐，以及只依赖调用前视觉信息的 CPU 前置过滤研究环境。先完成 `R009/REVIEW.md` 读取和 R009 最终证据核验，再从任务提交 `R010_BASE_SHA` 建立 `experiment/r010-xtx`。

## 硬边界

- 新模型推理、训练、GPU/NPU 推理、外部模型调用、官方评分为 0；不得加载模型做冒烟、预热或调试。
- R010 新开发只允许 Z+Adapt；H/L/X 已曝光且禁止用于新分布拟合、规则开发、阈值搜索、生成器选择、策略选择或新训练。R009 收尾可以复核历史 H/L，但不得写入任何 R010 算法。
- 真实文档图片、裁图、GT、原文、原始教师输出、逐样本私有标识和私有运行路径不得上传 GitHub；只提交代码、任务文档、测试、脱敏聚合和同源报告。
- 不修改历史封存输出、账本、输入、旧策略、冻结摘要、main 分支；不合并不强推；不启动 R011。

## 交付

代码放 `heuristicdoc/simulator/`、`scripts/r010/`、`tests/`。累计实验 Draft PR 标题为 `R010 | Real-World-Aligned Document Simulator and Heuristic Learning for Regional OCR`，从 `experiment/r010-xtx → docs/r010`。每个阶段先提交实现与测试，记录真实 measured SHA，再从干净树运行，封存原始证据，单独提交报告，并更新同一实验 PR 首帖。

`reports/r010/results.json` 与 `reports/r010/REVIEW.md` 必须由同一份机器可读 aggregate 生成，保留七节标题、实际 base/measured、全部分母、失败、冻结摘要、真实与反事实标记。最终把远端回读成功的完整 Markdown 保存到桌面并复制到 Windows 剪贴板。

## 历史索引

R006 官方 1,651 页历史基线、R009 的旧主结果、五页 P0R 恢复证据、两个 PEG 页限制、X 组 7 个教师恢复响应索引缺失、保留组提前曝光、V* 冻结未认证、B1 调试调用未知均保留，不得在本轮重写为新的被测成绩。R009 最终报告与完整失败保留在 PR #15 与 Git 历史。
