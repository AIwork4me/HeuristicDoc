# R011 · Heuristic Learning for Document Reading Order

## 1. 研究问题与长期目标

长期目标是用可审计的程序、规则和必要的小型专用模型逐步替换 PaddleOCR-VL-1.8 的文档解析能力。
R011 只研究**阅读顺序**：给定一页的区域候选及其允许观测，输出完整、合法的区域排列。

标题中的 “Without Reading” 指策略在部署时不得调用 OCR、VLM、神经网络或读取文字语义；不是禁止
研究与分析者读取公开合法标注。它也不承诺纯程序能够解决所有版面歧义，特别是必须依赖文字语义
才能判断的阅读顺序。

六个研究问题：

1. Coding Agent 能否通过自主实验，发现超过传统 XY-Cut 的阅读顺序算法？
2. 在保留 PP-DocLayoutV4 检测框与类别的前提下，能否用纯程序替代其 D²RO 阅读顺序预测？
3. 对阅读顺序，最小世界模型需要保留什么；哪些输入可以删除？
4. 合成环境学到的规则首次迁移到真实文档达到什么水平？
5. 至少多少次真实文档反馈修改才能继续缩小 Sim2Real Gap；零修改不等于零差距？
6. 哪些原本认为重要的信息实际上不必要？

## 2. 继承关系与已知限制

- R006 提供 1,651 页 OmniDocBench v1.6_full 历史基线、官方 Reading Order Edit=0.117731、
  Overall=96.744106 等历史参考；R007 提供布局替换和空裁图诊断；R008–R009 提供严格时钟、
  调用边界和 HITL/HOLD 文化；R010 提供可逆序列化、独立裁判、失败账本和冻结纪律。
- R010-REVISE-01 最终实验 head：`0912896e8bcebe4ca2bb1e27038f081053893ed0`，
  原始 measured `7578653d90f57aead9437908b445a94c9c576b85`，科学决定 `RESEARCH_HOLD`。
- 禁止继承 R010 G1/G2 的逐行 Real-Fit 几何向量抽样；禁止把其历史失败预算、退化 Bootstrap
  或缺失失败清单包装成新证据。R011 的合成数据从独立生成器开始，不使用真实文档逐样本尺寸查表。
- 所有 R006–R010 研究过的 OmniDocBench 950/1,651 页属于项目历史已访问语料，不是完全未知外测。
  R011 在开始任何策略结果前重新冻结 `Real-Z/Real-Adapt/Real-Audit/Real-X` 来源隔离的内部角色。

## 3. 真实应用目标与 PP-DocLayoutV4 边界

PP-DocLayoutV4 负责检测框、四边形、类别、几何估计和 D²RO 顺序。R011 保留其检测框和类别，
只研究能否用纯程序重新产生可比较的顺序。

必须在 A 阶段沿本机 PaddleOCR-VL-ROCm、PaddleX、R006 full-02 的真实版本追踪：
原始布局预测 → 类别/坐标解码 → 四边形 → 置信筛选/NMS → D²RO 顺序解码 → 区域合并/拆分 →
形变/裁图 → 0.9B 识别请求 → Markdown/JSON 组装。找到原始顺序第一次被下游使用的位置，检查
后续过滤、合并、裁图/调度依赖和同一组框改序后的身份/像素/请求变化。

证据等级必须分别标记：

- `ORDER_FUNCTION_REPLACEMENT`：在原顺序首次影响下游前替换，检测输入一致；
- `POST_MERGE_RERANK`：只能在受原顺序影响的合并区域上重排；
- `MARKDOWN_REORDER_ONLY`：只能重排已生成 Markdown；
- `ANNOTATION_ONLY`：只能用人工布局验证算法。

若只能达到低等级，不得写成完整替代 D²RO。R006 历史保存的 `layout_det_res.boxes[*].order`
是 T 基线和真实检测输入对账的重要材料，但只有在证明其未被后续排序污染后，才可用于 L2。

## 4. 允许与禁止

允许：读取本机 OmniDocBench 公开标注/图像（仅在本机，图像与 GT 不入库）；读取 R006–R010
封存布局、日志、代码和回执；CPU 几何、图像处理、NumPy/SciPy、图算法、DP、状态机、可解释规则；
合成生成、独立裁判、Bootstrap、CPU 计时、可视化；在私有仓库外状态中写原始证据。

禁止：任何新运行时神经网络、OCR、VLM、外部模型、梯度训练、隐藏权重、随机查表、按样本 ID/
来源/路径特判、读取 GT/文字/文件名/来源/组别/原始 D²RO 顺序/原始数组位置/anno_id/block_id/
历史时延或标签。禁止上传真实图像、裁图、原文字符串、逐样本私有标识、字体文件、模型权重、
完整私有轨迹和私有路径。禁止合并 PR、改 main、强推、修改仓库可见性、对外发布。

本轮计划的新模型推理、训练、GPU/NPU、外部云模型、官方重评分均为 **0**；R006 历史 V4 输出
可离线复用。如果 A 证明共同检测框/顺序接口缺失且确有必要，只有安装了共享账本、原子预占和
禁止调用的 guard 后，才允许在用户给定上限内考虑必要 CPU 布局补测；当前执行先按零调用推进，
不能为取得更好结果而重跑 V4。

## 5. 数据角色与权限隔离

R011 真实角色在执行策略前由 `scripts.r011 index` 构建并冻结：

- `Real-Z`：首次零样本迁移，只记录，不作为策略选择反馈；
- `Real-Adapt`：唯一允许查看真实失败并触发策略修改的真实开发角色；
- `Real-Audit`：不看结果、不选策略，统一冻结后一次性评分；
- `Real-X`：缺图、不可恢复缺失、过少有效标注、历史异常或无法比较页面，单列。

来源、同文档、重复页面/重复像素不得跨角色；冻结前只检查元数据、可用性和重复关系，不看策略
质量或误差排名。若暴露，保留并记录 `EXPOSED`，不能重新划分掩盖。

策略只接受白名单对象：`page_width/page_height`、随机匿名区域列表（匿名 id、允许的几何、
World 层允许的类别或非神经图像统计）。不得接收原始顺序、数组序号、真实标识、来源、路径、
OCR 文本、GT 顺序、测试角色或历史成绩。输入每次随机重编号，裁判持有映射。至少 5 个输入
置换；改变原 ID、路径、GT 或历史排序字段不得改变策略输出。几何完全重复的区域按预注册
等价组处理，无法唯一排列时单独计数为不可辨识，不作为算法错误或漏报。

## 6. 五阶段顺序

### A — Reading Order Interface, Baselines and Independent Judge

追踪真实 V4 调用路径，给出替换点证据等级；对账 R006 历史资料；建立 L1 Oracle Layout Ordering、
L2 Real Detection Ordering、L3 End-to-End Replay 三层环境；实现独立几何匹配裁判和白名单
输入；实现 R0/R1/R2/T 对照、来源聚类划分冻结、分层统计和防泄漏测试。若 L2/L3 技术阻塞，
继续 B/C 与 L1，不得停掉全部研究。

### B — Minimal World Models

生成逻辑树上再渲染的空间布局和真值，至少覆盖单栏/双栏/三栏/四栏、跨栏标题、图片+图注、
表格+标题、公式、页眉页脚、不规则栏宽、侧栏、嵌套、局部重叠、不等高多栏、L 形、多方向挑战；
实现坐标抖动、缺失/重复/分裂/合并、类别误判、说明被插入、局部旋转、窄间隔、几何与逻辑冲突
等故障；至少 10 对可见几何相同而正确顺序不同的不可辨识反例。比较 W0 几何、W1 几何+类别、
W2 几何+非神经视觉线索。W2 可缩到独立受控子集并单列，不能阻塞 W0/W1。

### C — Autonomous Heuristic Learning

实现策略接口、失败挖掘、自动评价、追加式 trial ledger、旧版/Git 版本保存、配对修复/损坏、
回归、程序压缩和状态恢复。A/B/C/D 四条路线从相同预算与公开输入开始；环境不支持独立上下文时
必须标记 `SHARED_CONTEXT`，不得声称四个独立 Agent。每条路线最多 30 次反馈修订，先最多 5 次
有价值修订做跨路线比较；每次由真实开发失败触发，先写假设与最小可判别实验再改代码、提交、
同批评价、决定保留/回滚/更换表示。参数网格不得冒充自主代码学习。

### D — Sim2Real and Replacement Validation

冻结 `Vsim` 后在 Real-Z 首次运行并保存；只在 Real-Adapt 做最多 5 次真实反馈策略修订，分别
统计真实反馈触发次数、采用修改、撤回和失败；工程修复/校准/模拟器更新分开计。再统一冻结
`Vsim/V*/四条路线冠军/R0/R1/R2/强基线/W0-W2/最小策略/T`、代码、输入、指标、裁判、预算和
数据清单，独立一次性揭示 Synthetic-Holdout、Real-Audit 和可选 Chunkr；不得看结果后改策略、
阈值、候选或口径。L3 若不能证明订单替换后区域身份、裁图和 OCR 缓存等价，标
`NOT_RUN/INSUFFICIENT_REPLAY`，可保留受限可比子集并报告覆盖率，不得冒充全量官方成绩。

### E — Reproducibility, Visualization, Community Evidence

建立英文 `docs/reading-order/` 文档、CPU 离线 demo/reproduce/verify、静态对比图、学习曲线、
复杂度-质量图、离线交互 HTML、约 30–45 秒英文演示动画；如需视频编码器不可用则优先 HTML/SVG
并记录格式。提供 Community Efforts 英文草稿、≤280 英文字符 X 草稿和 LinkedIn 草稿；不发送。

## 7. 指标与选优规则

详见 [METRICS.md](METRICS.md)。核心：Page Exact Match、逐页归一化 Order Edit 宏平均、
Pairwise Accuracy、Successor P/R/F1、Kendall's Tau、Cross-column Jump Error、Fixed/Lost/
Regression Rate、Order Coverage、CPU Median/P95/P99、峰值 RSS、源码/部署字节、累计试验与
实际页面调用。EM、部分匹配排序质量、覆盖率和官方 Reading Order Edit 分开解释；所有零分母
返回 `null`，不得用 0 代替。来源聚类 Bootstrap ≥2000 次，同源页面成组，95% CI，报告有效/
无效 draws。

合成冠军 `Vsim` 在查看真实反馈前按：合法排列/无泄漏 → 固定开发综合集按模板族等权 Order Edit
更低 → 整页 EM 更高 → 严重回归更少 → CPU P95 更低 → 部署字节更少 → 更早版本。不得用
Real-Z 或 Real-Audit 选择 `Vsim`。

## 8. 预注册研究判据

- `HL_LOOP_OBSERVED`：至少两个可追溯开发失败触发的实际策略结构修改，有代码 diff、同批前后
  评价，以及自动保存失败/回归/版本选择/恢复的证据；只有参数调整记 `TUNING_ONLY`，只预写
  算法比较记 `SEARCH_ONLY`。策略下降也可证明学习过程，但不能证明有效改善。
- `BEAT_XYCUT`：Real-Audit 相同可比页，HL 宏平均 Order Edit 优于 XY-Cut，来源聚类配对 95%
  CI 上界 <0。
- `MATCH_V4`：有真实原始 V4 顺序对照和相同未污染候选输入；≥200 有效审计页且 ≥30 来源；
  `delta=HL−V4` 的配对 95% CI 上界 ≤0.005；完整可比页 EM 下降不超过 1 个百分点；所有严重
  新增失败和未覆盖范围披露。
- `BEAT_V4`：满足 MATCH_V4 且 delta 双侧 95% CI 上界 <0，并报告类型/栏数/复杂度退步。
- `OFFICIAL_ORDER_IMPROVED`：同一版本、同一 1,651 页、可验证合法重放的官方配对评测中
  Reading Order Edit 改善且其他内容指标未被隐性破坏；否则 `INSUFFICIENT_EVIDENCE`。

以上是待检验判据，不能在结果前写成已实现事实；不得在看到结果后放宽阈值。

## 9. 预算、退出与失败处理

详见 [BUDGET.md](BUDGET.md)：合成生成尝试总预算 30,000（失败/重试计入），开发策略页评价
上限 400,000，真实反馈策略修订 ≤5，每条合成探索路线 ≤30，Bootstrap ≥2,000。上限不是目标，
不得为空改/重复凑数。停止须在 ledger 给出达到预算、所有可辨识开发任务解决、连续多机制无
改善且失败解释充分、或技术不可继续的证据。

若阶段失败：保存现场、失败输入、代码 SHA、指标、回归和原因；保持旧版本可回退；工程修复、
评测器修复、模拟器修复、标量调优、结构修改分开记录。即使最终没有超过 PP-DocLayoutV4，
只要完整记录发现、适用边界、不可辨识性与最小世界模型缺失，仍可工程完成并发 `HOLD`，
但不得宣称替换。

## 10. 证据范围、提交与复现

真实图像、GT、裁图、私有标识和原始轨迹只在本机仓库外；公开只提交代码、测试、脱敏聚合和
合成可视化。每个阶段：提交实现/测试 → 干净树记录 measured SHA → 执行 → 封存原件 → 生成
同源 results.json/REVIEW.md → 单独提交报告 → 推送 → 更新同一实验 PR 七节首帖 → 从 GitHub
实际回读。报告必须区分合成、真实 GT、真实检测框、真实回放、离线反事实和 UNKNOWN。

最终提供 `reports/r011/results.json`、`REVIEW.md`、`LEARNING_HISTORY.md`、`REPRODUCE.md`、
`POLICY_EXPLAINER.md`、学习曲线/对比图/HTML/动画、`docs/reading-order/README.md` 和
`COMMUNITY_DRAFT.md`。PR 首帖不超过 60,000 UTF-16 单位，首屏直接给出学习次数、对照成绩、
Zero-shot Sim2Real、真实反馈次数、Regression Rate、调用/预算/耗时、限制和科学决定。
