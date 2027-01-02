# R010 · Real-World-Aligned Document Simulator and Heuristic Learning

## 1. 研究问题与长期目标

本轮要建立一个长期可复用的 Document Simulator：能生成具有可验证像素、可验证字形、可验证几何结构和完整逻辑真值的文档区域，能对真实 C5 分布做量化对齐，能在不读取真实标签的前提下先用极低 CPU 成本过滤无效候选，并把每次规则修改记录为可复现的 Heuristic Learning 过程。未来可扩展到 OCR、Layout Detection、Reading Order、Table Structure、Formula 和 Document Assembly；本轮具体研究严格聚焦 **R008 冻结 C5 多行文字区域**，保留 PP-DocLayoutV4 历史输出与冻结 C5 入口，禁止扩大到全部 OCR。

长期目标是用 CPU Rules + Small Specialized Models 逐步替换 PaddleOCR-VL-1.8。R006 官方 1,651 页、Overall 96.7441064706112、历史整页 11,176.72336 s、平均约 6.770 s/页、峰值约 8,091.87 MiB 只作历史基线，不得当作新实验成绩。R009 最终状态为 `PARTIAL / QUALITY_HOLD / COST_HOLD / EVIDENCE_LIMITATIONS`，原算法尚未形成有效替换；本轮不以质量结果不理想为由伪造成功，也不因负结果停止已授权的无模型研究。

## 2. 输入数据与权限

- 允许读取：本机已有真实文档与 R006–R009 封存记录、R008 C5 分组与严格时钟、R009 原始逐槽 T/RM 输出及独立参考、封存图像、字体（仅本机使用且不得上传字体文件）、CPU 图像计算工具。
- R010 新开发、分布拟合、阈值搜索、生成器选择、策略选择只允许 **Z + Adapt**（N=1255，Q=566）。H、L、X 已曝光，禁止进入 R010 的任何新拟合、规则、阈值、特征选择、生成器选择或策略选择；R009 收尾仍可引用其历史结果，但不得把它们写进 R010 算法。
- 在 Z+Adapt 内按来源预注册 Real-Fit（约 70% 来源）与 Real-Audit（约 30% 来源），固定 seed `20270102`。同来源不跨组，相同像素、重复裁图、可验证重复页面按连通分量整体划分；报告实际比例偏差。Real-Audit 必须称 “Previously exposed data with a newly locked internal audit split”，不得称为完全未见的外测。
- 在任何新策略结果前冻结分组清单、来源清单、槽位清单、像素摘要、参考绑定摘要、划分算法、随机种子、原始版本、UTC 时间和 Git commit。Real-Audit 只在 B/C/D 最终版本全部冻结后，由独立裁判一次性复核；开发中禁止查看它的新组内质量、特征分布、误差排序或个例。
- 策略运行进程只允许当前区域图像、宽高、调用前已知类别、原始调度状态和从像素实时计算的特征。禁止 GT、教师输出、真实文本、来源名称、样本编号、文件路径、组别、历史置信度、历史推理时间、参考绑定和未来接受/拒绝结果。外层调度和裁判持有私有键映射。必须用独立进程、输入白名单或等效可验证隔离，并做上下文泄漏负控测试。
- 禁止上传真实文档图片、裁图、GT、原文、原始模型回答、真实逐样本私有标识、私有运行路径。公开只交代码、测试和脱敏聚合。

## 3. 新增预算

PaddleOCR-VL-1.8、PP-DocLayoutV4、PP-OCRv5_mobile_rec、其他 OCR、训练、GPU 推理、NPU 推理、外部云模型推理、OmniDocBench 官方评分全部为 **0**。允许离线读取已有模型输出和独立区域裁判复算。禁止重新加载模型做冒烟、预热或调试。禁止借用 R009 未用模型预算。允许测量新实现规则的 CPU 成本，不覆盖原 R008/R009 历史耗时。总预算及尝试上限见 [BUDGET.md](BUDGET.md)。

## 4. 模块与执行入口

按 `heuristicdoc/simulator/`、`scripts/r010/`、`tests/` 组织，按项目实际结构可调整。至少实现独立契约的模块：

1. Synthetic Document Generator；2. Font and Glyph Validator；3. Layout and Rendering Engine；4. Ground Truth Generator；5. Image Degradation Engine；6. Visual Feature Extractor；7. Logical Text Assembler；8. Independent Evaluator；9. Distribution Alignment Evaluator；10. Heuristic Policy Runner；11. Failure Analyzer；12. Experiment Ledger；13. Evidence and Report Generator。

CLI 必须真实实现并测试：

```text
python -B -X utf8 -m scripts.r010 preflight
python -B -X utf8 -m scripts.r010 profile-real
python -B -X utf8 -m scripts.r010 generate
python -B -X utf8 -m scripts.r010 validate
python -B -X utf8 -m scripts.r010 oracle
python -B -X utf8 -m scripts.r010 align
python -B -X utf8 -m scripts.r010 policy
python -B -X utf8 -m scripts.r010 replay
python -B -X utf8 -m scripts.r010 freeze
python -B -X utf8 -m scripts.r010 evaluate
python -B -X utf8 -m scripts.r010 report
```

## 5. 阶段目标

按 [A](A/TASK.md) → [B](B/TASK.md) → [C](C/TASK.md) → [D](D/TASK.md) 自动顺序执行，不等待中间人工回复。A 建立数据模型、字体/字形验证、页面/区域渲染与退化、可重复合成数据和像素绑定摘要。B 分离 logical_text 与 visual_lines，实现边界类型和可逆序列化，Oracle 1 在全部有效开发正例上严格恢复，独立比较 B0–B4，并复现 R009 负例。C 只用 Real-Fit 画像，建立 G0、至多两次单一机制修订 G1/G2，按预注册顺序选 G*；完成 12 项核心特征、联合分布、Real-to-Real 基线、分位数冻结和保留组配方。D 用 R009 V0 逐槽记录做零模型调用反事实回放，比较 P0/AllReject/Random/P1/P2，真实测 CPU 成本，至多两次单机制修订，完成统一冻结后由独立裁判一次性揭示。

## 6. 统一 Heuristic Learning 记录

所有生成器 G0/G1/G2、组装规则 B4 及后续、前置过滤 P1/P2 及后续，都必须进入统一 Policy Revision Ledger。每次变化记录：revision_id、stage、policy_name、parent_version、feedback_source、feedback_time_utc、failure_type、hypothesis、minimal_counterexample、code_before_sha、code_after_sha、input_manifest_sha、output_before_sha、output_after_sha、correct_before、correct_after、fixed、new_damage、cost_before、cost_after、adopted、reason。

每次反馈只改变一个可解释机制；失败/回滚版本也计入尝试上限。必须区分合成反馈修订、真实开发数据反馈修订、工程修复；工程修复不等于策略学习。上限：生成器 2 次反馈修订、行界策略 2 次、前置门控 2 次；不得换名绕过。最终 PR 必须逐次回答：Agent 看到了什么失败、提出什么假设、改了哪段代码、为什么认为有效、实验改善了什么、同时损坏了什么、为何采用或拒绝。

## 7. 版本、冻结与独立审计

按 [EXPERIMENT_PROTOCOL.md](EXPERIMENT_PROTOCOL.md) 执行：每个检查点先提交实现，确认干净树，记录实际 measured SHA，再执行、封存原始证据、聚合、单独提交报告、更新同一 PR 首帖并回读；不得把所有阶段写成最后一个报告 SHA。

在访问任何保留组或 Real-Audit 前统一冻结 A–D：G*、B*、P*、全部对照、代码提交、输入清单、随机种子、阈值、数据划分、指标公式、评估脚本、失败记录、版本选择依据。冻结后写仓库外不可覆盖回执。之后只由独立裁判一次完成 Balanced Challenge 保留组、Natural Distribution 保留组、Real-Audit、Real-Audit 原始 RM 对照、P* 反事实回放、B0–B* 组装对照和 G0/G* 分布对照。冻结后禁止重调；评估异常必须保留现场并披露已读质量范围。

## 8. 失败、退出与交付

无法证明的地方写 `UNKNOWN`；缺失成本写 `null`，不得用 0 代替；不得用样本比例替代时间比例；不得把离线反事实说成实际小模型调用或硬件加速；不得把合成分布接近真实说成 OCR 准确率提升。质量门槛未过仍须完成不依赖它的阶段和负结果。最终状态使用 COMPLETE/PARTIAL/BLOCKED/FAILED，科学决策单列 SIMULATOR_READY/HOLD、DISTRIBUTION_HOLD、POLICY_HOLD、COST_HOLD、EVIDENCE_HOLD 等。工程完成不等于研究门槛通过。

交付：`reports/r010/results.json`、`reports/r010/REVIEW.md`（同一 aggregate、七节中文正文）；全部测试真实结果；A–D 原始封存摘要、失败版本、修订账本；PR 首帖远端回读；桌面 R009/R010 最新正文；剪贴板 R010 完整 Markdown。任务提交是 R010 唯一 base，不修改 main，不合并 PR，不强推，不启动 R011。
