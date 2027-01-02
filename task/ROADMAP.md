<!-- HD-R010-CHAIN -->
> **当前任务 R010**　当前唯一执行任务是 [R010](R010/TASK.md)。R009 已收尾但未达到质量门槛，状态 `PARTIAL / QUALITY_HOLD / COST_HOLD / EVIDENCE_LIMITATIONS`；其负结果不阻止用户已授权的 R010 无模型研究。

# HeuristicDoc · R002–R010

长期目标是在 OmniDocBench 1,651 页上，用 CPU Rules + Small Specialized Models 逐步替换 PaddleOCR-VL-1.8 的文档解析模块：官方准确率先与历史本机基线打平，再降低端到端耗时、显存、通用 VLM 调用和异构部署成本。上述目标是研究目标，不是已经取得的成绩。

| 轮次 | 要回答的问题 | 当前交付或否决条件 |
|---|---|---|
| R002 | 真正执行的是哪条 1.8 链路，历史基线的成绩、耗时与显存是多少 | 核验 PR、实测提交、权重、设备和分母；历史成绩不得当成本轮成绩 |
| R003 | 脱离模型后能否用同一组区域和识别响应重建页面 | 透传、断网回放、首个分歧、损坏检测；禁止答案泄漏与隐式调用 |
| R004 | 哪类错误可由规则修复，哪类正确识别值得降低成本 | 独立真值、裁判诊断、离线反例、成本表；允许 HOLD |
| R005 | 表格结构恢复能否不修坏正确表格 | Table Simulator、参数化故障、P0–P3、冻结后独立审计；新增模型调用 0 |
| R006 | 本机官方评分与完整基线 | OmniDocBench-ROCm 六项先验收，P0/P0R 同次采集；历史 1,651 页、Overall 96.7441064706112、整页 11,176.7 s、峰值约 8,091.87 MiB 只作历史参考 |
| R007 | 布局替换是否可行 | 共享布局模型、独立页面与历史失败保留；不将负结果写成成功 |
| R008 | 哪条 OCR 请求值得小专模接管 | 冻结 C5 入口、严格时钟、离线机会、预算与独立参照 |
| R009 | C5 区域小模型能否可靠替换 | 2026 年至 2027 年的 R009 试验：状态 `PARTIAL`；主决策 `QUALITY_HOLD`；附加 `COST_HOLD`、`EVIDENCE_LIMITATIONS`；原算法未形成有效替换 |
| **R010** | **能否建立真实分布对齐、可验证、可重复修改的 Document Simulator 与 Heuristic Learning 环境** | **A 字形/像素/几何/逻辑真值；B Oracle 1=100% 与独立行界策略；C 分布差距、Real-to-Real 基线与 G0/G1/G2；D 调用前 CPU 前置过滤、离线反事实回放与成本；全程零新模型调用** |

## R010 的研究循环

Real-world Data → Document Simulator → Initial Heuristic Policy → Execution → Failure Analysis → Agent-generated Code Revision → Verification → Frozen Policy → Real-world Evaluation → Independent Review。

重点同时保留 Jiayi Weng 的 Heuristic Learning 指标：Zero-shot Sim2Real Performance、Number of Real-world Feedback Revisions、Regression / Damage Rate；以及 Accuracy、Latency、Peak VRAM、CPU Cost、Actual Model Calls、Effective Takeover Rate、Fallback Rate、Net Saving。合成、离线历史回放、数学估计和真实同期测量必须分开标注。

## 当前任务边界

R010 只研究 C5 多行文字区域，保留 PP-DocLayoutV4 历史输出与 R008 冻结 C5 入口，不扩展到全部 OCR。R009 的 H/L 旧结果只能用于 R009 收尾复核，不能进入 R010 的生成器选择、阈值、特征或策略。R010 的 Z+Adapt 内 Real-Fit/Real-Audit 是“已经暴露过的数据上重新锁定的内部审计划分”，不能称为全新外部测试集。

R011 只能由下一份显式审阅/派工启动；本任务不合并、不改 main、不改写历史证据。
