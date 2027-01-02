# R010 指标与统计口径

## 1. 共同口径

所有实验值必须标明数据版本、split、分母、样本数、来源数、尝试数、失败/未知数和证据等级。统一区分：合成实验、历史离线回放、数学估计/反事实、真实同期设备测量、官方整页评分。缺失为 `null`，无法判定为 `UNKNOWN`，零分母不给率，样本不足为 `INSUFFICIENT_EVIDENCE`；不得用 0 代替缺测或缺失成本。

文本评价沿用 R009 `quality.py`：先把 CRLF 统一为 LF，再做 Unicode NFC，保留其他空白、大小写、标点、字宽、上下标和换行；逐 Unicode 字符计算 Levenshtein。Strict EM = 整串严格相等数 / 固定分母；微平均 CER = 编辑距离总和 / GT 字符总数（分母为 0 时 null）。诊断用归一化不得替代主指标。关键投影串保持数字、标点、符号和换行的顺序/重复；不能用“忽略空格后的 EM”冒充严格结果。

## 2. A 模拟器

正例数据质量：
- 实际字形覆盖率 = 可验证渲染且有非空墨迹的预期字形数 / 预期字形数；目标 100%。
- 预期字形完整可见率 = 预期字形完整位于有效画布和墨迹区域的数 / 预期字形数；目标 100%。
- 非预期截断 = 等效边界截断或裁切造成的预期字符不可见；目标 0。
- 意外缺字/方框/空白 = 实际 .notdef、方框、空白或未覆盖字形；目标 0。
- GT 序列化一致率 = 严格重建 logical_text 的样本数 / 有效正例数；目标 100%。
- 同 seed 重生成像素 SHA/图像 SHA/GT 一致率 100%；配置改变必须使配置摘要变化，像素改变必须使像素摘要和图像文件摘要变化。
- 尝试漏斗：生成尝试、成功生成、有效正例、拒绝、失败、进入原 C5、未进入 C5 全部计数且守恒；失败不可静默删除。

Balanced Challenge Set：开发 360 正例（3 语言×3 行数×40）+180 负例（6 类×30），保留 180 正例（3×3×20）+90 负例（6×15）。报告每格数量、模板/字体覆盖和实际退化程度。Natural Distribution Set：开发 1200、保留 600 固定尝试，由 Real-Fit 聚合统计驱动，不用均衡挑战集证明真实分布匹配。

## 3. B 逻辑组装

边界类型：CONCAT、SPACE、SOFT_WRAP、HARD_BREAK、PARAGRAPH_BREAK、HYPHEN_CONTINUATION、LITERAL_HYPHEN。Oracle 1 接收正确逐行文本/边界/连接符语义，目标 Strict EM=100%、CER=0、关键序列损坏=0；它不是自主识别能力。Oracle 2 只接收正确物理行文字、可见行框和图像特征，输出完整逻辑文本或 ACCEPT/ABSTAIN/ERROR。

每个版本 B0–B4/B* 报告：
- Boundary Accuracy；边界混淆矩阵（行/列实际→预测或真值 vs 预测，方向写明）；
- Hard Break Precision/Recall；Soft Wrap Accuracy；Hyphen Recovery Accuracy；
- 完整区域 Strict EM/CER、关键序列损坏；
- 接受率、接受内 EM、全体有效正确率（拒绝/失败不计为正确）；
- 每区域 CPU 耗时（同一硬件、实现、输入格式和计时边界）；
- 新增修复数、新增损坏/回归数、保留正确数；按中文/英文/混排、2/3/4 行分桶；
- 视觉相同但逻辑合法的歧义样本数、不可区分数量及接受/拒绝处理。不得只报接受内指标。

## 4. C 分布

核心 12 视觉特征：宽、高、宽高比、水平墨迹带数、墨迹占比、有效字高代理、行间空白比例、左右留白比例、上下留白比例、前景背景对比度、连通域尺寸分布、归一化字符密度代理。补充：边缘截断、倾斜、模糊、噪声、背景不均匀、行宽相对比例、估计归一化内容宽度。相同特征代码处理真实/合成。墨迹带数不是真实行数；真实 GT 字符数不能当部署特征。

连续特征：P5/P25/P50/P75/P95、KS D、Wasserstein Distance；WD 用 Real-Fit IQR 归一化，IQR=0 使用预注册回退尺度并披露。类别：TV(P,Q)=0.5×Σ|Pi−Qi|、Jensen-Shannon（明确底数/是否 √JS，报告值须可复算）。连续特征 TV 使用预冻结 Real-Fit 五分位分箱；重复边界合并并固定；禁止观察后重分箱。缺失值、支持范围外分别报告。核心平均 TV、单特征 TV、联合分布 TV 按预注册。

联合分布：有效字高×宽高比；墨迹带数×墨迹占比；行间空白×有效字高；宽高比×左右留白；语言类型×文本长度（仅可比 Q 范围）。每个联合表固定边界与方向。

Real-to-Real：Real-Fit 内按来源至少 100 次独立拆分，可比等规模抽样，报告每个特征距离中位数/P95、样本不足特征和来源自然波动。生成器选择顺序：数据硬质量全通过 → 核心视觉平均 TV 更低 → 联合最大 TV 更低 → 支持缺失更少 → 生成成本更低 → 更早版本。G0/G1/G2 每次 1200 开发尝试上限；保留所有失败/负结果。工程门槛：核心平均 TV≤0.10、单核心 TV≤0.20、预注册视觉联合 TV≤0.25、真实占比≥5%重要分桶在合成中不完全缺失、正例字体/GT契约通过；未达标记 DISTRIBUTION_HOLD，不事后改阈值。

最终 Real-Audit：G0/G* 在 Natural holdout 各 600 次，共用内容计划/随机条件；按真实来源 2000 次 Bootstrap，保留模板家族/页面聚类；报告平均/各特征/联合距离、95%区间、有效/无效抽样、最大剩余偏差、是否通过预注册。Real-Audit 只由独立裁判一次打开。

## 5. D 前置过滤

D5 质量字段：N、Q、A、A_q、U、U/Q、U/A_q、U/N、T_correct、accepted_T_correct、lost、fixed、recovered_failure、critical_lost、EM、CER、fallback、unknown。另报原正确接管保留率 Retained U/Original U、原 fixed 保留率、原错误接管拦截率、提前拒绝率、小模型输入避免比例、原始无效计算成本避免比例、误拒绝损失、单一来源贡献。接管能力不能用拒绝堆高接受内准确率。

历史无效计算节省比例必须用时间：被提前拒绝且原 RM 最终拒绝的实际已计模型时间 / 原 RM 最终拒绝的全部实际已计模型时间；分母 0 则 null。不得用样本数比例替代。

D6 成本：c_i=原 RM 槽 i 的已记录 ONNX 前向和解码成本；a_i=原 RM 接受；W_i=R008 严格历史可归属；g_i=新门放行；G=全部需执行新门控区域实际新增 CPU 成本；q=历史成本可实现份额（主分析 75%）。Original Partial Margin = q×Σ(a_i W_i)−Σc_i；New Partial Margin = q×Σ(g_i a_i W_i)−Σ(g_i c_i)−G；Incremental = New−Original = Σ被拒绝槽(c_i−q a_i W_i)−G。报告 50/75/100%。未绑定 Q 的接受仍进完整成本；原未执行模型槽 c_i=0；缺必要成本完整 Net Saving=null；只报证据支持的 Partial Margin。相对 RM 改善不代表相对 PaddleOCR-VL 已正收益，需同时报告相对 T 基线方向。

CPU 测量：固定 CPU 型号、线程数、Python/依赖版本、电源模式、输入尺寸/格式、是否图像解码、是否复用原始缓冲；主基线单进程单线程；≥1 次预热、5 次完整重复；高精度单调计时。报告总墙钟、每区域均值、Median、P95、P99、特征提取、决策、峰值 RSS、冷启动、加载费用、全量 CPU 费用、执行波动、空路径对照。成本主分析用完整遍历中位总时间，不得假设昂贵特征免费。

预注册门槛（工程研究目标）：保留原正确接管≥95%；fixed 不减少；lost 不增加；critical_lost 不增加；原最终拒绝的已计小模型成本至少提前避免 25%；75% 情景 Incremental Improvement>0；真实新增 CPU 可测量；不得全拒绝；Real-Fit 与 Real-Audit 分报；小样本限制和来源 CI 明确；零分母/证据缺失不判过。门槛只判断是否值得继续研究前置过滤，不等同 OCR 替换通过。

## 6. 最终报告和状态

最终 `results.json` 顶层至少 `schema, task, revision, status, decision, flags, generated_utc, base_sha, measured_sha, new_model_calls, new_official_scores, stage_commits, data_versions, environment, freeze, gates, revisions, tests, failures, limitations, evidence`。`status` 只能是 COMPLETE/PARTIAL/BLOCKED/FAILED；科学决定单列如 SIMULATOR_READY/HOLD、DISTRIBUTION_HOLD、POLICY_HOLD、COST_HOLD、EVIDENCE_HOLD。完成负实验可工程 COMPLETE，但必须明确研究门槛是否通过。

Markdown 和 JSON 必须从同一 aggregate 生成，禁止硬编码实验数值/状态/commit/运行日期。所有表格含分母、单位、范围、失败数和证据等级。最终报告必须回答主任务第七节列出的全部问题，并只提出一个下一轮优先方向（不启动 R011）。
