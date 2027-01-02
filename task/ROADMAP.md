<!-- HD-R011-CHAIN -->
> **当前任务 R011**　唯一执行任务是 [R011 Reading Order](R011/TASK.md)。R010 已按用户授权
> 完成 REVISE-01 工程收尾并回读 PR #17，状态 `COMPLETE / RESEARCH_HOLD`，flags 保留
> `BOUNDARY_POLICY_HOLD / DISTRIBUTION_HOLD / NOT_AN_OCR_REPLACEMENT / PROTOCOL_DEVIATION /
> BUDGET_EXCEEDED_HISTORICAL`；其负结果不阻止 R011。

# HeuristicDoc · R002–R011

长期目标是在 OmniDocBench 1,651 页上，用 CPU Rules + Small Specialized Models 逐步替换
PaddleOCR-VL-1.8 的文档解析模块；先拆分可独立验证的能力，再逐项建立质量、成本与证据。
以上是研究目标，不是已经取得的替换成绩。

| 轮次 | 要回答的问题 | 当前交付或否决条件 |
|---|---|---|
| R002 | 真实 1.8 链路、历史基线、耗时/显存 | 核验 PR、权重、设备、分母；历史成绩不作本轮成绩 |
| R003 | 能否用同区域/识别响应重建页面 | 透传、断网回放、首个分歧、损坏检测、防泄漏 |
| R004 | 哪类错误可由规则修复、哪类值得降成本 | 独立真值、裁判、离线反例、允许 HOLD |
| R005 | 表格结构恢复能否不修坏正确表格 | 模拟器、故障、参数化、冻结审计 |
| R006 | 官方评分与完整 1,651 页基线 | Overall 96.744106、Reading Order Edit 0.117731；5 页恢复限制保留 |
| R007 | 布局替换是否可行 | 共享布局、独立页面、历史负结果与空裁图诊断 |
| R008 | 哪条 OCR 请求值得小专模接管 | 冻结 C5、严格时钟、离线机会、来源隔离 |
| R009 | C5 区域小模型能否可靠替换 | `PARTIAL / QUALITY_HOLD / COST_HOLD / EVIDENCE_LIMITATIONS`，未有效替换 |
| R010 | 真实分布对齐的 Document Simulator、组装和前置过滤 | 工程完成但 `RESEARCH_HOLD`；B4 负结果、DISTRIBUTION_HOLD、历史超预算/协议偏差/seed 限制保留；REVISE-01 已回读 |
| **R011** | **Coding Agent 能否在不读文字的部署约束下自主学习阅读顺序程序，并测量最小世界模型与 Sim2Real** | **A 接口/基线/独立裁判；B 合成世界/W0-W2/不可辨识；C 真实 HL 闭环/结构修订/压缩/Vsim；D Zero-shot、Real-Adapt≤5、冻结一次性 Real-Audit、V4/XY-Cut 对照；E 开源/复现/可视化** |

R011 的研究循环：

Logical document tree → minimal world observation → initial program → executable failure →
Coding Agent edits real policy code → paired page evaluation / fixed / lost → regress / simplify →
frozen Vsim → real first transfer → real-adapt feedback updates → one-time frozen audit →
reproducible release。

## 当前边界

R011 只研究阅读顺序，保留检测框/类别/四边形和 0.9B recognizer 边界；不做新 OCR、不训练、
不重跑模型。引用 R006 历史 V4 输出时必须报告逐页可用性（1,646/1,651 有 result），不能把
5 页缺失当策略错误或静默排除。所有真实角色是已访问语料上新锁的内部角色；合成 Holdout、
Real-Audit 和 Chunkr 外部审计均需统一冻结后一次性读取。

下一轮 R012 只能由新的显式派工启动；本任务不合并、不改 main、不改写历史证据。
