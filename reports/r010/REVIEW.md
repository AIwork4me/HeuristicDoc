# R010 · Real-World-Aligned Document Simulator and Heuristic Learning for Regional OCR

状态 COMPLETE

**决策与首屏。** 本稿为 R010-REVISE-01 累计七节首帖；工程状态 `COMPLETE`，科学决定 `RESEARCH_HOLD`，flags `SIMULATOR_READY, RESEARCH_HOLD, BOUNDARY_POLICY_HOLD, DISTRIBUTION_HOLD, NOT_AN_OCR_REPLACEMENT, STATS_CORRECTED, PROTOCOL_DEVIATION, BUDGET_EXCEEDED_HISTORICAL, SEED_PROTOCOL_DEVIATION, SMALL_SAMPLE_BOOTSTRAP, REVISION_CLASSIFICATION_SENSITIVITY`，replacement `NOT_AN_OCR_REPLACEMENT`。任务 base `cc78828657b33b29291a8574ed3e51e3d328f45f`；原始 measured `7578653d90f57aead9437908b445a94c9c576b85`；返修代码 measured/revision_code `7e1c42c8af139b49b2dbb59c1109217fff161a70`；原始报告 head `9bc0c1ef9e778240ece77bd689860a0ca00b8239`；报告生成提交 `1ffcd266c679a4ea2719731c35026aecfc2af648`。

- **本轮核心结论：** 合成字形/字体与序列化契约仍通过，但真实边界、分布对齐与相对 T 的正经济收益均未通过；独立复算把 B4-v3 的 HARD_BREAK 精确率从错误的上报值改为 0.811715（dev）/0.829060（holdout）。科学决定保持 HOLD，没有把负结果改写成 PASS。
- **新增预算：** 本轮返修 0 个新 OCR、0 个 PP-DocLayoutV4、0 个 PP-OCRv5_mobile_rec、0 个 PaddleOCR-VL-1.8、0 个正式 Simulator 样本、0 个候选策略、0 次保留组访问、0 次官方评分、0 次训练/GPU/NPU/云端推理；只读封存证据并做离线统计。
- **已确认偏差：** G1/G2 使用 Real-Fit 经验条件向量逐行抽样，最终宽高与原始真实三元组完全一致 1130/1200（dev）；违反原 C 预注册的“只学习聚合/条件分布和有限参数、禁止逐槽真实尺寸查表”，记为 `PROTOCOL_DEVIATION`。未发现 Real-Audit 提前暴露证据；这不是保留组泄漏。
- **历史预算已对账：** 最终保留 6,150 次，但实际可追踪生成 20,310 次、26 次运行，超出 14,160 次（3.30×）。本轮返修没有新增生成；历史超预算保留为限制，不通过改账消除。
- **统计与工程：** 原始 split lock 来自未提交草稿，但提交代码逐槽复现全部 1255 个归属；BUDGET.md 的 seed 20270101 未实际使用；Real-Audit retained U=2/2 的来源 Bootstrap 为有效 1740/无效 260、退化区间 [1,1]，只作小样本限制说明。

## 1. 版本与范围
| 项 | 实际值 |
|---|---|
| R009 最终父提交 | 6e83b3916c2e0071d2bd6ce94bc49fbfc3a3ed2a |
| R010 任务 base | cc78828657b33b29291a8574ed3e51e3d328f45f |
| 原始 measured | 7578653d90f57aead9437908b445a94c9c576b85 |
| 原始报告 head | 9bc0c1ef9e778240ece77bd689860a0ca00b8239 |
| REVISE-01 代码 measured / revision_code_sha | 7e1c42c8af139b49b2dbb59c1109217fff161a70 |
| REVISE-01 报告生成提交 | 1ffcd266c679a4ea2719731c35026aecfc2af648 |
| 原始 results.json SHA-256 | 6edb8a223d538dd9450b42ab972902bd2fe6d7aa6b8706f82e650a671de5d889 |
| 原始 REVIEW.md 规范化 SHA-256 | 18544456b440ffce17edacaab0d54315cb6054c0ae8b5e0cd7b14d478a20a5f7 |
| 工程状态 / 科学决定 / flags | COMPLETE / RESEARCH_HOLD / SIMULATOR_READY, RESEARCH_HOLD, BOUNDARY_POLICY_HOLD, DISTRIBUTION_HOLD, NOT_AN_OCR_REPLACEMENT, STATS_CORRECTED, PROTOCOL_DEVIATION, BUDGET_EXCEEDED_HISTORICAL, SEED_PROTOCOL_DEVIATION, SMALL_SAMPLE_BOOTSTRAP, REVISION_CLASSIFICATION_SENSITIVITY |
| 环境 | Windows; CPU Intel64 Family 6 Model 183 Stepping 1, GenuineIntel; Python 3.11.18; dependencies {'Pillow': '12.1.0', 'fontTools': '4.69.1', 'numpy': '2.3.5', 'opencv-python': '4.10.0', 'psutil': '7.2.2', 'scipy': '1.17.1'} |
| REVISE-01 离线环境 | Windows-11-10.0.26300-SP0; Python 3.12.10; REVISE-01 is an offline rescore on the current host; the original R010 measurements recorded Python 3.11.18. No model or OCR module was imported by the revision path. |
| 新增模型/训练/GPU/NPU/云端/官方评分 | 0/0/0/0/0/0；REVISE-01 新增生成 0、保留组访问 0 |
| 原始真实划分 | Z+Adapt N=1,255、Q=566、来源=226；Real-Fit 821/393/158；Real-Audit 434/173/68；seed=20270102 |
| 证据等级 | 合成/历史离线回放/反事实/真实 CPU 计时/官方分数 0；D 全部为 offline counterfactual；Real-Audit=Previously exposed data with a newly locked internal audit split |

**真实阶段提交（短 SHA；完整值在 results.json.stage_commits）。** task_dispatch=cc78828657b3；A_initial=6ea6eee11319；B_initial=72fb2c8a1604；B_v2=f6799994111e；B_v3=755be648d56c；C_G0=6ec64d3091b7；C_G1=ac5b9795e907；C_G2=ecca2b3c222d；D_P1=7210c82ee595；D_P2=05043523a872；D_guards_tests=f9f5da2804fd；A_B_revalidation=06a8096915d4；code_freeze_and_independent_audit=7578653d90f5

**原始七阶段冻结.** 统一冻结版本 `R010-A-D-unified-freeze-v1`；回执 UTC 2027-01-02T06:40:43.803835+00:00；冻结代码指纹 `4b28ef9c2444f7e76dc5ba0aa7a69191d8bd29bc96af8ed7acc8e685d0149265`；审计开始 2027-01-02T06:40:49.947039+00:00；审计结束 2027-01-02T06:42:37.741078+00:00；一次性揭示=True。

## 2. 上轮意见处理
| 主审/历史意见 | 本轮独立核实 | 处理/限制 |
|---|---|---|
| HARD_BREAK 精确率错误 | 旧代码只在 true==HARD_BREAK 时累加 hard_pred；False Positive 漏记。封存混淆矩阵重算 dev TP=194、FP=45、FN=10，holdout TP=97、FP=20、FN=5。 | 已修复 evaluator；原始 measured 与原始报告保留，旧上报 1.000 被明确撤回。 |
| G1/G2 几何抽样协议 | natural._g1_layout 用同一 Random 下标取 Real-Fit conditional_by_band 的 width/height/effective_char_height 完整一行；n=821 真实向量只按墨迹带存数组，不按 slot 查表。 | 确认逐条真实向量抽样与协议偏差；保留原始成绩，新增 PROTOCOL_DEVIATION；未发现 Real-Audit 提前读取。 |
| 生成预算 6,150 与 E02–E04 | 日志显示 A 段 8 次×540；C 段 12 次×1,200；另 holdout 1,470 与调试 120；共 20,310 次。E02=c_g1 592 失败（完整 manifest 在仓库外 scratch）；E03=c_g1d 48 失败仅截断日志；E04=c_g2 3 失败完整列表但原 manifest 未保留。 | 完整 ledger 入 results.json 与 ATTEMPT_LEDGER.csv；历史超 14,160 次；返修新增 0。 |
| 冻结/代码指纹 | Real-Fit P2 b455 在 commit 05043523；Real-Audit P2/freeze 4b28 在 7578653d。指纹是两目录整树哈希，freeze 新增 audit/runtime/report 等 3 文件并修改审计支持文件。 | policy.py、features.py、worker.py、render.py 逐字节相同；同一 CPU/Python/线程约定；Real-Fit P2 当时依赖包版本无独立回执=UNKNOWN。 |
| split lock 来自未提交草稿 | lock source_code_sha=03f079ed 不是 Git commit；提交代码复现来源 13bc5326。独立逐槽比较 1,255 个分配完全一致，manifest 哈希因 generated_utc/source_code 元数据不同而不同。 | 新划分仍为 Z+Adapt 内已暴露数据的内部审计划分；保留新证据限制。 |
| BUDGET seed / draws 与表格 | BUDGET.md 写 seed=20270101；实际 real_to_real=20270103、cluster_bootstrap seed=20270104/draws=2000、source_bootstrap seed=20270107/draws=2000。旧正文把 draws 写成 20270104，并漏版本标签。 | 已改为字段明确、版本明确、分母明确；seed 偏差保留为 SEED_PROTOCOL_DEVIATION。 |
| Bootstrap 小样本/退化 CI | G2 support_missing_bins 点估计 0、cluster CI [1,5]（bootstrap 分布不含点估计）；Real-Audit retained U 点估计 2/2、有效 draws 1740、无效 260、CI [1,1]；retained_fixed 有效 1267、无效 733。 | 均列明有效/无效计数，不把 [1,1] 当高可靠性保证，不改门槛。 |
| 13 次工程修复的边界 | 修复分类为基础设施 3、指标 4、实际影响数据生成 6、确定为新增策略修订 0；其中 75666a1/e170b50/ca544f5 在观察到失败后改变生成机制。 | 保留原 narrow count=5（B 2、G 2、P 1），但新增分类敏感性：若按机制变更定义，G 计数可能超过 2，HEURISTIC_ITERATION 不可无条件视作清晰通过。 |
| R009 旧限制 | R009 的真实删除/中文损坏、B1 调试调用未知、保留组早曝光等历史事实未被 R010 新模型实验修复。 | 仍未解决；R010 新模型/训练/评分新增 0；不得用本轮合成或离线结果覆盖 R009 负结果。 |

### 2.1 原始策略修订与工程修复复分类
原始 ledger 的窄定义反馈修订为 B=2、G=2、P=1（总 5）；G0/B4-v1/P1 为初始实现，不计入反馈修订；B4-v2/G0/G1/G2 的失败版本保留。工程修复原记录 13 次，不占策略 2/2/2 上限。

| commit/ID | stage | 原记录 | 独立分类 | 对最终证据的影响 |
|---|---|---|---|---|
| d9254c26e714 | B | ENGINEERING_REPAIR | INFRASTRUCTURE | R009 sealed-evidence join used only the target C5 rows; no generated image/policy change. |
| cd7a1073fc0d | B | ENGINEERING_REPAIR | DATA_GENERATION_BEHAVIOR | Challenge content plan changed to include SOFT_WRAP cases. |
| 2b5fe7f54641 | C | ENGINEERING_REPAIR | INFRASTRUCTURE | Pillow plugin initialization and a test fixture; no generated page or policy behavior. |
| d971e2a004f1 | C | ENGINEERING_REPAIR | METRIC | Real-to-Real comparison filter order; distance estimator only. |
| 75666a1b4835 | C | ENGINEERING_REPAIR | DATA_GENERATION_BEHAVIOR | Replaced independent marginal draws by one empirical Real-Fit row; generator geometry/typography changes. |
| ffa7aaf9ee92 | C | ENGINEERING_REPAIR | DATA_GENERATION_BEHAVIOR | Deterministic font shrink changes rendered pixels and glyph boxes. |
| 50c5aac25602 | C | ENGINEERING_REPAIR | METRIC | Glyph-box validity rounding; validator outcome changes, pixels and serialized text do not. |
| de75719744d4 | C | ENGINEERING_REPAIR | DATA_GENERATION_BEHAVIOR | Natural boxes expand when the planned text does not fit; final dimensions/pixels change. |
| 06a8096915d4 | C | ENGINEERING_REPAIR | METRIC | Shared feature/validation grayscale arithmetic; affects measured features and validation, not synthetic text generation. |
| e170b50182b2 | C | ENGINEERING_REPAIR | DATA_GENERATION_BEHAVIOR | G2 tone mapping changes foreground pixels and the realized contrast distribution. |
| ca544f5fe00a | C | ENGINEERING_REPAIR | DATA_GENERATION_BEHAVIOR | Removes a contrast cap; G2 tone targets and pixels change. |
| 3c7e163b0418 | D | ENGINEERING_REPAIR | METRIC | Policy U-count lookup corrected under the nested quality-count schema. |
| 1c3085bf57f9 | D | ENGINEERING_REPAIR | INFRASTRUCTURE | Worker working directory and RSS measurement; no policy input, output or page change. |

**分类结论：** DATA_GENERATION_BEHAVIOR=6，INFRASTRUCTURE=3，METRIC=4。Six repairs changed generation behavior. The original ledger treats them as implementation repairs; three of them (75666a1, e170b50, ca544f5) also changed the generator mechanism after observed failures. If a reviewer defines any such change as a policy revision, the recorded G=2 feedback count is not an upper bound. The official narrow count is preserved and the uncertainty is reported as REVISION_CLASSIFICATION_SENSITIVITY.

## 3. 配对结果
### 3.1 原始数据分母与保留样本
| 数据集 | attempts | 生成 | 正例 | 有效正例 | 负例 | 质量失败 | 入 C5 | 非 C5 |
|---|---|---|---|---|---|---|---|---|
| Challenge dev baseline（保留失败变体） | 540 | 540 | 360 | 120 | 180 | 240 | 350 | 190 |
| Challenge dev validated | 540 | 540 | 360 | 360 | 180 | 0 | 480 | 60 |
| Challenge holdout | 270 | 270 | 180 | 180 | 90 | 0 | 239 | 31 |
| Natural dev G0 | 1200 | 1200 | 1200 | 1200 | 0 | 0 | 1130 | 70 |
| Natural dev G1 | 1200 | 1200 | 1200 | 1200 | 0 | 0 | 1169 | 31 |
| Natural dev G2 | 1200 | 1200 | 1200 | 1200 | 0 | 0 | 1169 | 31 |
| Natural holdout G0 | 600 | 600 | 600 | 600 | 0 | 0 | 531 | 69 |
| Natural holdout G2 | 600 | 600 | 600 | 600 | 0 | 0 | 561 | 39 |

保留合成证据合计 6,150 次尝试/图像；最终合格版本 5,610 次（另 540 次为保留的 baseline 质量失败变体）；总正例 5,700、有效正例 5,460、负例 450、质量失败 240、生成失败 0。最终合格版本正例 5,340/5,340 有效；未把失败样本从对应分母删除。

### 3.2 独立重算的 HARD_BREAK 与全边界指标
**口径：** 逻辑边界分类正确率按 7 类逐边界精确匹配；连接动作正确率先把 CONCAT/SOFT_WRAP 合并为 DIRECT_CONCAT 后按串行化动作比较；Strict EM 与 CER 按区域/字符计算。区域分母（360/180）与边界分母（720/360）分开。零分母（例如 HARD_BREAK 没有预测）返回 null，不写成 0。

| split | arm | 区域n | 边界n | 逻辑边界acc | 连接动作acc | HARD P | HARD R | HARD F1 | Strict EM | CER |
|---|---|---|---|---|---|---|---|---|---|---|
| dev | B0 | 360 | 720 | 0.1333 | 0.2000 | null | 0.0000 | null | 0.2222 | 0.026034 |
| dev | B1 | 360 | 720 | 0.2833 | 0.2833 | 0.2833 | 1.0000 | 0.4416 | 0.0333 | 0.026034 |
| dev | B2 | 360 | 720 | 0.1000 | 0.2000 | null | 0.0000 | null | 0.2667 | 0.026034 |
| dev | B3 | 360 | 720 | 0.1333 | 0.2000 | null | 0.0000 | null | 0.2222 | 0.026034 |
| dev | B4-v1 | 360 | 720 | 0.5167 | 0.5833 | 0.6220 | 1.0000 | 0.7669 | 0.3556 | 0.013283 |
| dev | B4-v2 | 360 | 720 | 0.3597 | 0.3903 | 0.7805 | 0.3137 | 0.4476 | 0.2444 | 0.027052 |
| dev | B4-v3 | 360 | 720 | 0.6042 | 0.6708 | 0.8117 | 0.9510 | 0.8758 | 0.5278 | 0.011467 |
| holdout | B0 | 180 | 360 | 0.1333 | 0.2000 | null | 0.0000 | null | 0.2222 | 0.026266 |
| holdout | B1 | 180 | 360 | 0.2833 | 0.2833 | 0.2833 | 1.0000 | 0.4416 | 0.0333 | 0.026266 |
| holdout | B2 | 180 | 360 | 0.1000 | 0.2000 | null | 0.0000 | null | 0.2667 | 0.026266 |
| holdout | B3 | 180 | 360 | 0.1333 | 0.2000 | null | 0.0000 | null | 0.2222 | 0.026266 |
| holdout | B4-v1 | 180 | 360 | 0.5167 | 0.5833 | 0.6220 | 1.0000 | 0.7669 | 0.3556 | 0.013401 |
| holdout | B4-v2 | 180 | 360 | 0.2556 | 0.2611 | 0.6000 | 0.0588 | 0.1071 | 0.1389 | 0.034575 |
| holdout | B4-v3 | 180 | 360 | 0.5972 | 0.6639 | 0.8291 | 0.9510 | 0.8858 | 0.5333 | 0.013223 |

**B0–B3 的 CER 相同是否真实：** 三版在 dev 与 holdout 的 CER 均分别为 0.026034 和 0.026266；独立从封存 manifest 重跑确定性 B0–B3 连接函数后 CER 仍相同，而 Strict EM/边界错误不同。这是不同序列化错误的 Levenshtein 总编辑量偶然相等，不是删除了失败或把接受内指标当全体。

**B0–B4-v3 七分类每类指标（TP/FP/FN/TN、Support、Predicted Count、P/R/F1）**
| split | arm | 类别 | TP | FP | FN | TN | Support | Pred | P | R | F1 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| dev | B0 | CONCAT | 48 | 576 | 24 | 72 | 72 | 624 | 0.0769 | 0.6667 | 0.1379 |
| dev | B0 | SPACE | 48 | 48 | 96 | 528 | 144 | 96 | 0.5000 | 0.3333 | 0.4000 |
| dev | B0 | SOFT_WRAP | 0 | 0 | 72 | 648 | 72 | 0 | null | 0.0000 | null |
| dev | B0 | HARD_BREAK | 0 | 0 | 204 | 516 | 204 | 0 | null | 0.0000 | null |
| dev | B0 | PARAGRAPH_BREAK | 0 | 0 | 84 | 636 | 84 | 0 | null | 0.0000 | null |
| dev | B0 | HYPHEN_CONTINUATION | 0 | 0 | 72 | 648 | 72 | 0 | null | 0.0000 | null |
| dev | B0 | LITERAL_HYPHEN | 0 | 0 | 72 | 648 | 72 | 0 | null | 0.0000 | null |
| dev | B1 | CONCAT | 0 | 0 | 72 | 648 | 72 | 0 | null | 0.0000 | null |
| dev | B1 | SPACE | 0 | 0 | 144 | 576 | 144 | 0 | null | 0.0000 | null |
| dev | B1 | SOFT_WRAP | 0 | 0 | 72 | 648 | 72 | 0 | null | 0.0000 | null |
| dev | B1 | HARD_BREAK | 204 | 516 | 0 | 0 | 204 | 720 | 0.2833 | 1.0000 | 0.4416 |
| dev | B1 | PARAGRAPH_BREAK | 0 | 0 | 84 | 636 | 84 | 0 | null | 0.0000 | null |
| dev | B1 | HYPHEN_CONTINUATION | 0 | 0 | 72 | 648 | 72 | 0 | null | 0.0000 | null |
| dev | B1 | LITERAL_HYPHEN | 0 | 0 | 72 | 648 | 72 | 0 | null | 0.0000 | null |
| dev | B2 | CONCAT | 72 | 648 | 0 | 0 | 72 | 720 | 0.1000 | 1.0000 | 0.1818 |
| dev | B2 | SPACE | 0 | 0 | 144 | 576 | 144 | 0 | null | 0.0000 | null |
| dev | B2 | SOFT_WRAP | 0 | 0 | 72 | 648 | 72 | 0 | null | 0.0000 | null |
| dev | B2 | HARD_BREAK | 0 | 0 | 204 | 516 | 204 | 0 | null | 0.0000 | null |
| dev | B2 | PARAGRAPH_BREAK | 0 | 0 | 84 | 636 | 84 | 0 | null | 0.0000 | null |
| dev | B2 | HYPHEN_CONTINUATION | 0 | 0 | 72 | 648 | 72 | 0 | null | 0.0000 | null |
| dev | B2 | LITERAL_HYPHEN | 0 | 0 | 72 | 648 | 72 | 0 | null | 0.0000 | null |
| dev | B3 | CONCAT | 0 | 0 | 72 | 648 | 72 | 0 | null | 0.0000 | null |
| dev | B3 | SPACE | 48 | 48 | 96 | 528 | 144 | 96 | 0.5000 | 0.3333 | 0.4000 |
| dev | B3 | SOFT_WRAP | 48 | 576 | 24 | 72 | 72 | 624 | 0.0769 | 0.6667 | 0.1379 |
| dev | B3 | HARD_BREAK | 0 | 0 | 204 | 516 | 204 | 0 | null | 0.0000 | null |
| dev | B3 | PARAGRAPH_BREAK | 0 | 0 | 84 | 636 | 84 | 0 | null | 0.0000 | null |
| dev | B3 | HYPHEN_CONTINUATION | 0 | 0 | 72 | 648 | 72 | 0 | null | 0.0000 | null |
| dev | B3 | LITERAL_HYPHEN | 0 | 0 | 72 | 648 | 72 | 0 | null | 0.0000 | null |
| dev | B4-v1 | CONCAT | 0 | 0 | 72 | 648 | 72 | 0 | null | 0.0000 | null |
| dev | B4-v1 | SPACE | 48 | 48 | 96 | 528 | 144 | 96 | 0.5000 | 0.3333 | 0.4000 |
| dev | B4-v1 | SOFT_WRAP | 48 | 104 | 24 | 544 | 72 | 152 | 0.3158 | 0.6667 | 0.4286 |
| dev | B4-v1 | HARD_BREAK | 204 | 124 | 0 | 392 | 204 | 328 | 0.6220 | 1.0000 | 0.7669 |
| dev | B4-v1 | PARAGRAPH_BREAK | 0 | 0 | 84 | 636 | 84 | 0 | null | 0.0000 | null |
| dev | B4-v1 | HYPHEN_CONTINUATION | 72 | 72 | 0 | 576 | 72 | 144 | 0.5000 | 1.0000 | 0.6667 |
| dev | B4-v1 | LITERAL_HYPHEN | 0 | 0 | 72 | 648 | 72 | 0 | null | 0.0000 | null |
| dev | B4-v2 | CONCAT | 0 | 0 | 72 | 648 | 72 | 0 | null | 0.0000 | null |
| dev | B4-v2 | SPACE | 17 | 0 | 127 | 576 | 144 | 17 | 1.0000 | 0.1181 | 0.2112 |
| dev | B4-v2 | SOFT_WRAP | 23 | 59 | 49 | 589 | 72 | 82 | 0.2805 | 0.3194 | 0.2987 |
| dev | B4-v2 | HARD_BREAK | 64 | 18 | 140 | 498 | 204 | 82 | 0.7805 | 0.3137 | 0.4476 |
| dev | B4-v2 | PARAGRAPH_BREAK | 83 | 312 | 1 | 324 | 84 | 395 | 0.2101 | 0.9881 | 0.3466 |
| dev | B4-v2 | HYPHEN_CONTINUATION | 72 | 72 | 0 | 576 | 72 | 144 | 0.5000 | 1.0000 | 0.6667 |
| dev | B4-v2 | LITERAL_HYPHEN | 0 | 0 | 72 | 648 | 72 | 0 | null | 0.0000 | null |
| dev | B4-v3 | CONCAT | 0 | 0 | 72 | 648 | 72 | 0 | null | 0.0000 | null |
| dev | B4-v3 | SPACE | 45 | 32 | 99 | 544 | 144 | 77 | 0.5844 | 0.3125 | 0.4072 |
| dev | B4-v3 | SOFT_WRAP | 48 | 104 | 24 | 544 | 72 | 152 | 0.3158 | 0.6667 | 0.4286 |
| dev | B4-v3 | HARD_BREAK | 194 | 45 | 10 | 471 | 204 | 239 | 0.8117 | 0.9510 | 0.8758 |
| dev | B4-v3 | PARAGRAPH_BREAK | 76 | 32 | 8 | 604 | 84 | 108 | 0.7037 | 0.9048 | 0.7917 |
| dev | B4-v3 | HYPHEN_CONTINUATION | 72 | 72 | 0 | 576 | 72 | 144 | 0.5000 | 1.0000 | 0.6667 |
| dev | B4-v3 | LITERAL_HYPHEN | 0 | 0 | 72 | 648 | 72 | 0 | null | 0.0000 | null |
| holdout | B0 | CONCAT | 24 | 288 | 12 | 36 | 36 | 312 | 0.0769 | 0.6667 | 0.1379 |
| holdout | B0 | SPACE | 24 | 24 | 48 | 264 | 72 | 48 | 0.5000 | 0.3333 | 0.4000 |
| holdout | B0 | SOFT_WRAP | 0 | 0 | 36 | 324 | 36 | 0 | null | 0.0000 | null |
| holdout | B0 | HARD_BREAK | 0 | 0 | 102 | 258 | 102 | 0 | null | 0.0000 | null |
| holdout | B0 | PARAGRAPH_BREAK | 0 | 0 | 42 | 318 | 42 | 0 | null | 0.0000 | null |
| holdout | B0 | HYPHEN_CONTINUATION | 0 | 0 | 36 | 324 | 36 | 0 | null | 0.0000 | null |
| holdout | B0 | LITERAL_HYPHEN | 0 | 0 | 36 | 324 | 36 | 0 | null | 0.0000 | null |
| holdout | B1 | CONCAT | 0 | 0 | 36 | 324 | 36 | 0 | null | 0.0000 | null |
| holdout | B1 | SPACE | 0 | 0 | 72 | 288 | 72 | 0 | null | 0.0000 | null |
| holdout | B1 | SOFT_WRAP | 0 | 0 | 36 | 324 | 36 | 0 | null | 0.0000 | null |
| holdout | B1 | HARD_BREAK | 102 | 258 | 0 | 0 | 102 | 360 | 0.2833 | 1.0000 | 0.4416 |
| holdout | B1 | PARAGRAPH_BREAK | 0 | 0 | 42 | 318 | 42 | 0 | null | 0.0000 | null |
| holdout | B1 | HYPHEN_CONTINUATION | 0 | 0 | 36 | 324 | 36 | 0 | null | 0.0000 | null |
| holdout | B1 | LITERAL_HYPHEN | 0 | 0 | 36 | 324 | 36 | 0 | null | 0.0000 | null |
| holdout | B2 | CONCAT | 36 | 324 | 0 | 0 | 36 | 360 | 0.1000 | 1.0000 | 0.1818 |
| holdout | B2 | SPACE | 0 | 0 | 72 | 288 | 72 | 0 | null | 0.0000 | null |
| holdout | B2 | SOFT_WRAP | 0 | 0 | 36 | 324 | 36 | 0 | null | 0.0000 | null |
| holdout | B2 | HARD_BREAK | 0 | 0 | 102 | 258 | 102 | 0 | null | 0.0000 | null |
| holdout | B2 | PARAGRAPH_BREAK | 0 | 0 | 42 | 318 | 42 | 0 | null | 0.0000 | null |
| holdout | B2 | HYPHEN_CONTINUATION | 0 | 0 | 36 | 324 | 36 | 0 | null | 0.0000 | null |
| holdout | B2 | LITERAL_HYPHEN | 0 | 0 | 36 | 324 | 36 | 0 | null | 0.0000 | null |
| holdout | B3 | CONCAT | 0 | 0 | 36 | 324 | 36 | 0 | null | 0.0000 | null |
| holdout | B3 | SPACE | 24 | 24 | 48 | 264 | 72 | 48 | 0.5000 | 0.3333 | 0.4000 |
| holdout | B3 | SOFT_WRAP | 24 | 288 | 12 | 36 | 36 | 312 | 0.0769 | 0.6667 | 0.1379 |
| holdout | B3 | HARD_BREAK | 0 | 0 | 102 | 258 | 102 | 0 | null | 0.0000 | null |
| holdout | B3 | PARAGRAPH_BREAK | 0 | 0 | 42 | 318 | 42 | 0 | null | 0.0000 | null |
| holdout | B3 | HYPHEN_CONTINUATION | 0 | 0 | 36 | 324 | 36 | 0 | null | 0.0000 | null |
| holdout | B3 | LITERAL_HYPHEN | 0 | 0 | 36 | 324 | 36 | 0 | null | 0.0000 | null |
| holdout | B4-v1 | CONCAT | 0 | 0 | 36 | 324 | 36 | 0 | null | 0.0000 | null |
| holdout | B4-v1 | SPACE | 24 | 24 | 48 | 264 | 72 | 48 | 0.5000 | 0.3333 | 0.4000 |
| holdout | B4-v1 | SOFT_WRAP | 24 | 52 | 12 | 272 | 36 | 76 | 0.3158 | 0.6667 | 0.4286 |
| holdout | B4-v1 | HARD_BREAK | 102 | 62 | 0 | 196 | 102 | 164 | 0.6220 | 1.0000 | 0.7669 |
| holdout | B4-v1 | PARAGRAPH_BREAK | 0 | 0 | 42 | 318 | 42 | 0 | null | 0.0000 | null |
| holdout | B4-v1 | HYPHEN_CONTINUATION | 36 | 36 | 0 | 288 | 36 | 72 | 0.5000 | 1.0000 | 0.6667 |
| holdout | B4-v1 | LITERAL_HYPHEN | 0 | 0 | 36 | 324 | 36 | 0 | null | 0.0000 | null |
| holdout | B4-v2 | CONCAT | 0 | 0 | 36 | 324 | 36 | 0 | null | 0.0000 | null |
| holdout | B4-v2 | SPACE | 6 | 0 | 66 | 288 | 72 | 6 | 1.0000 | 0.0833 | 0.1538 |
| holdout | B4-v2 | SOFT_WRAP | 2 | 11 | 34 | 313 | 36 | 13 | 0.1538 | 0.0556 | 0.0816 |
| holdout | B4-v2 | HARD_BREAK | 6 | 4 | 96 | 254 | 102 | 10 | 0.6000 | 0.0588 | 0.1071 |
| holdout | B4-v2 | PARAGRAPH_BREAK | 42 | 217 | 0 | 101 | 42 | 259 | 0.1622 | 1.0000 | 0.2791 |
| holdout | B4-v2 | HYPHEN_CONTINUATION | 36 | 36 | 0 | 288 | 36 | 72 | 0.5000 | 1.0000 | 0.6667 |
| holdout | B4-v2 | LITERAL_HYPHEN | 0 | 0 | 36 | 324 | 36 | 0 | null | 0.0000 | null |
| holdout | B4-v3 | CONCAT | 0 | 0 | 36 | 324 | 36 | 0 | null | 0.0000 | null |
| holdout | B4-v3 | SPACE | 19 | 5 | 53 | 283 | 72 | 24 | 0.7917 | 0.2639 | 0.3958 |
| holdout | B4-v3 | SOFT_WRAP | 24 | 52 | 12 | 272 | 36 | 76 | 0.3158 | 0.6667 | 0.4286 |
| holdout | B4-v3 | HARD_BREAK | 97 | 20 | 5 | 238 | 102 | 117 | 0.8291 | 0.9510 | 0.8858 |
| holdout | B4-v3 | PARAGRAPH_BREAK | 39 | 32 | 3 | 286 | 42 | 71 | 0.5493 | 0.9286 | 0.6903 |
| holdout | B4-v3 | HYPHEN_CONTINUATION | 36 | 36 | 0 | 288 | 36 | 72 | 0.5000 | 1.0000 | 0.6667 |
| holdout | B4-v3 | LITERAL_HYPHEN | 0 | 0 | 36 | 324 | 36 | 0 | null | 0.0000 | null |

**B4-v3 开发七分类混淆矩阵（行=真值，列=预测）**
| 真值 \ 预测 | CONCAT | SPACE | SOFT_WRAP | HARD_BREAK | PARAGRAPH_BREAK | HYPHEN_CONTINUATION | LITERAL_HYPHEN |
|---|---|---|---|---|---|---|---|
| CONCAT | 0 | 16 | 48 | 0 | 8 | 0 | 0 |
| SPACE | 0 | 45 | 56 | 37 | 6 | 0 | 0 |
| SOFT_WRAP | 0 | 16 | 48 | 0 | 8 | 0 | 0 |
| HARD_BREAK | 0 | 0 | 0 | 194 | 10 | 0 | 0 |
| PARAGRAPH_BREAK | 0 | 0 | 0 | 8 | 76 | 0 | 0 |
| HYPHEN_CONTINUATION | 0 | 0 | 0 | 0 | 0 | 72 | 0 |
| LITERAL_HYPHEN | 0 | 0 | 0 | 0 | 0 | 72 | 0 |

**B4-v3 保留七分类混淆矩阵（行=真值，列=预测）**
| 真值 \ 预测 | CONCAT | SPACE | SOFT_WRAP | HARD_BREAK | PARAGRAPH_BREAK | HYPHEN_CONTINUATION | LITERAL_HYPHEN |
|---|---|---|---|---|---|---|---|
| CONCAT | 0 | 2 | 24 | 0 | 10 | 0 | 0 |
| SPACE | 0 | 19 | 28 | 17 | 8 | 0 | 0 |
| SOFT_WRAP | 0 | 3 | 24 | 0 | 9 | 0 | 0 |
| HARD_BREAK | 0 | 0 | 0 | 97 | 5 | 0 | 0 |
| PARAGRAPH_BREAK | 0 | 0 | 0 | 3 | 39 | 0 | 0 |
| HYPHEN_CONTINUATION | 0 | 0 | 0 | 0 | 0 | 36 | 0 |
| LITERAL_HYPHEN | 0 | 0 | 0 | 0 | 0 | 36 | 0 |

**关键修正与错误：** B1 若把所有边界预测为 HARD_BREAK，TP 在 dev 为 204、预测数为 720，precision=0.283333；旧实现误报 1.000。B4-v3 dev 真 CONCAT 正确 0/72、LITERAL_HYPHEN 正确 0/72、真 PARAGRAPH_BREAK 76/84；LITERAL_HYPHEN 72 个全部被预测为 HYPHEN_CONTINUATION，HYPHEN_CONTINUATION precision=0.5、recall=1.0，LITERAL_HYPHEN TP=0、FP=0、FN=72、F1=null。B4 所有正例 ACCEPT，视觉相同但逻辑合法的 2 组歧义未拒绝。因此边界分类器仍是负结果，不能当成可靠组装器。

### 3.2b G1/G2 Real-Fit 几何抽样审计
Real-Fit conditional_by_band 共有 821 行真实 (width,height,effective_char_height) 三元组，唯一 811 个，重复率 1.22%；重复分布为 1 次×801 组、2 次×10 组。分带唯一数：band 2=367/370；band 3=214/218；band 4=230/233。抽样方式是 G1/G2 代码按同一 layout 随机流 `randrange(count)` 直接选取一整行，不是通过源 ID/槽位查表，也不是仅拟合有限参数。

| split/version | attempts | 唯一选中真实三元组 | 重复多抽 | 最终宽高等于原真实对 | 宽/高 clamp | font clamp | 渲染后宽/高改于 clamp | 渲染后字体改于 clamp | 唯一最终宽高对 | 同对最大重复 | 宽/高最大扩张 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| natural_dev/G1 | 1200 | 626 | 574 | 1130/1200 (94.17%) | 5/14 | 123 | 46/23 | 829 | 656 | 7 | 268/6 px |
| natural_dev/G2 | 1200 | 626 | 574 | 1130/1200 (94.17%) | 5/14 | 123 | 46/23 | 829 | 656 | 7 | 268/6 px |
| natural_holdout/G2 | 600 | 412 | 188 | 570/600 (95.00%) | 1/8 | 63 | 19/5 | 313 | 420 | 4 | 165/3 px |

**判定：** 使用真实逐条几何向量=是；符合原 C 预注册的“只学习聚合/条件分布和有限参数、禁止逐槽真实尺寸查表”=否；发现 Real-Audit 提前暴露证据=否（profile 仅 Real-Fit 821 行，Real-Audit features 文件 mtime 晚于冻结）。因此这是经验向量抽样导致的 PROTOCOL_DEVIATION，不是保留组泄漏或按 slot ID 查表。clamp、font scaling 与框扩张会进一步改变最终像素几何，故不能把“样本分布”解释为纯参数合成。

### 3.3 Natural Distribution：开发、保留与 Real-Audit
| split/version | attempts | 有效正例 | 质量失败 | 生成失败 | 入 C5 | 非 C5 | Real-Audit N/Q | mean core TV | max core TV | max joint TV | 支持缺失 | 生成 ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| dev/G0 | 1200 | 1200 | 0 | 0 | 1130 | 70 | Real-Fit 821/393 | 0.5839 | 0.8002 | 0.9086 | 31 | 27482.81 |
| dev/G1 | 1200 | 1200 | 0 | 0 | 1169 | 31 | Real-Fit 821/393 | 0.3333 | 0.8002 | 0.7610 | 4 | 24139.69 |
| dev/G2 | 1200 | 1200 | 0 | 0 | 1169 | 31 | Real-Fit 821/393 | 0.2693 | 0.7610 | 0.7610 | 1 | 24055.20 |
| holdout/G0 | 600 | 600 | 0 | 0 | 531 | 69 | Real-Audit 434/173 | 0.5719 | 0.8502 | 0.9194 | 31 | 13575.41 |
| holdout/G2 | 600 | 600 | 0 | 0 | 561 | 39 | Real-Audit 434/173 | 0.2973 | 0.8288 | 0.8288 | 0 | 9040.90 |

G*=G2 是预注册顺序在硬质量→mean TV→max joint→支持缺失→成本→更早版本下的选择；其候选均未达到 mean core TV≤0.10、单核心≤0.20、联合≤0.25 的门槛，故仍为 DISTRIBUTION_HOLD。上述表格每行显式标注 split、版本、尝试/有效/失败分母；不再把 G0 与 G2 混在同一无标签行组。

**Real-Audit G2 最大五项剩余核心差距与贡献（贡献=该核心 TV/12 项核心 TV 总和；仅核心口径，联合另列）：**
| 排名 | 核心特征 | TV | 占核心 TV 总质量 |
|---|---|---|---|
| 1 | 左右留白比例 | 0.8288 | 23.23% |
| 2 | 上下留白比例 | 0.6135 | 17.20% |
| 3 | 墨迹占比 | 0.4691 | 13.15% |
| 4 | 有效字高代理 | 0.4424 | 12.40% |
| 5 | 归一化字符密度代理 | 0.4380 | 12.28% |

五项合计占 78.26% 的核心 TV 质量；联合分布最大五项（与核心不可相加）为：aspect_ratio__x__lr_whitespace_ratio=0.8288；line_gap_ratio__x__effective_char_height_px=0.4981；ink_band_count__x__ink_ratio=0.4691；effective_char_height_px__x__aspect_ratio=0.4685；language__x__logical_len=0.3151。

### 3.4 Oracle、组装与前置过滤原始结果
Oracle 1（给定正确逐行文本和真实边界的序列化契约）dev 360/360，holdout 180/180；它不是 OCR 自主性能。B4-v1/v2/v3 的 Strict EM 见 3.2；B4-v2 是已记录但不是最终版本的失败，B4-v3 仅代表当前启发式负结果。

| split/策略 | N | Q | A | A_q | U | T_correct | P0最终正确 | P2最终正确 | lost | fixed | critical_lost | fallback |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Real-Fit/P2 | 821 | 393 | 88 | 47 | 9 | 113 | 108 | 109 | 7 | 3 | 3 | 0.8906 |
| Real-Audit/P2 | 434 | 173 | 43 | 23 | 2 | 47 | 45 | 46 | 2 | 1 | 4 | 0.8902 |

前置策略输入闭集为 coarse_class/height/image_file/scheduled/token/width；GT、教师文本、来源、历史置信度/时间、成本、参考绑定和未来接受均为禁用字段。P0/P2/AllReject/Random 结果全部为历史离线反事实；没有新的小模型调用。原始报告中的 P2-gate 质量/成本门槛通过，但 P2 的 New Partial Margin 仍为负。

### 3.5 前置过滤经济性的逐槽独立复算
公式：W_accept=Σg_i a_i W_i；C_pass=Σg_i c_i；C_future_reject=Σg_i(1−a_i)c_i；C_accept=C_pass−C_future_reject；Original=q×W_original_accept−C_all；New=q×W_accept−C_pass−G；Incremental=New−Original。c_i 只取原 R009/RM 已记录前向+解码成本，W_i 只取 R008 严格历史可归属，原未执行槽 c_i=0；G 为 P2 worker 单进程单线程 1 warmup+5 完整遍历的中位墙钟，不含加载。

| split | W_accept ms | C_pass ms | C_future_reject ms | C_accept ms | G ms | 恒等式 |
|---|---|---|---|---|---|---|
| real_fit | 9510.00 | 45512.51 | 36144.03 | 9368.48 | 2594.3092 | True |
| real_audit | 4943.00 | 32862.15 | 27633.62 | 5228.53 | 1683.8236 | True |

| split | q | Original Partial Margin ms | New Partial Margin ms | Incremental ms | 理论全拒绝免费且G=0 ms | 余下RM盈亏平衡加速× (q75公式) |
|---|---|---|---|---|---|---|
| real_fit | 50 | -75589.34 | -43351.82 | 32237.52 | -4613.48 | — |
| real_fit | 75 | -72555.59 | -40974.32 | 31581.27 | -2235.98 | 10.03 |
| real_fit | 100 | -69521.84 | -38596.82 | 30925.02 | 141.52 | — |
| real_audit | 50 | -45664.94 | -32074.47 | 13590.46 | -2757.03 | — |
| real_audit | 75 | -44153.94 | -30838.72 | 13315.21 | -1521.28 | 16.24 |
| real_audit | 100 | -42642.94 | -29602.97 | 13039.96 | -285.53 | — |

Real-Audit 的 P2 保留 U=2/2（全部原始正确接管），P2 自主全对 U=2，critical_lost=4；P-Random 同覆盖放行 238/434 时，同时保留两个原正确候选的组合概率=30.02%。该概率只说明 P-Random 可能保住两个极小 U 候选，并不构成相对 T 的经济性成功；完整 Net Saving 因缺少端到端必需成本组件保持 null。

## 4. 本轮验收
| 原判据 | 结果 | 本轮独立审计后的实际值/限制 |
|---|---|---|
| BOUNDARY_POLICY | FAIL / BOUNDARY_POLICY_HOLD | 190/360；Corrected evaluator: HARD_BREAK precision now includes all false positives; seven-class confusion, connection-action accuracy and all per-class rates are in revise01.boundary. B4 remains a negative result and the two visual ambiguity pairs are not refused. |
| DISTRIBUTION_ALIGNMENT | FAIL / DISTRIBUTION_HOLD | 3/10；G* 由预注册顺序在未达阈值时仍必须选择；Real-Audit 不是全新外测 |
| EVIDENCE_INTEGRITY | PASS | 11/11；Freeze receipt and one-time reveal still verify, but the split lock came from an uncommitted draft (assignments were reproduced), the historical generation ledger exceeds the final retained budget, the empirical geometry sampler violates the original parameter constraint, and the BUDGET seed 20270101 was not used. |
| HEURISTIC_ITERATION | PASS (narrow ledger) / REVISION_CLASSIFICATION_SENSITIVITY | 5/5；Official narrow ledger count is B=2, G=2, P=1. Independent audit finds 6 of 13 engineering repairs changed generation behavior and 3 changed the generator mechanism after observed failures (75666a1/e170b50/ca544f5); a stricter policy-revision definition would push the G count above 2. The original narrow count is retained with an explicit classification sensitivity flag rather than silently reclassified. |
| PRE_FILTER_COST | PASS | 8/8；G 是 5 次完整遍历的中位墙钟，不含进程加载；历史 W_i 为 R008 严格可归属，未重测旧模型；完整 Net Saving 因缺少全部组件保持 null |
| PRE_FILTER_QUALITY | PASS | 14/14；Real-Fit/Real-Audit 分别报告；Real-Audit 来源较少且不是全新外测；本结果不证明新模型上的实际质量 |
| SERIALIZATION_VALIDITY | PASS | 540/540；只验证给定正确逐行文本/边界类型后的可逆序列化 |
| SIMULATOR_VALIDITY | PASS | 5340/5340；最终保留的 7 个数据集，不含 540 次基线失败变体；合成契约不等于 OCR 性能 |

**REVISE-01 专属验收：**
- 边界计分错误已修复：B4-v3 dev FP=45、recall=0.950980、precision=0.811715；holdout FP=20，precision=0.829060。
- 几何审计完成：Real-Fit 821 行、811 个唯一三元组、重复率 1.22%；G1/G2 的逐行抽样、clamp、font scaling、box expansion 全部可复算并披露。
- 预算 ledger 完成：26 次运行、20,310 次尝试、2,610 个不同内容计划页、189 个模板标签；最终保留 6,150 之外的全部重试保留为超额证据。
- 统一冻结/一次性揭示的证据仍在，但 split lock、seed、bootstrap 退化与协议偏差已加上明确限制；没有重开任何保留组。
- 本轮新增推理、训练、GPU/NPU、外部云、官方评分、保留组访问和新样本均为 0；工程完成不等于科学通过。

## 5. 复现与原始证据摘录
**关键命令（本轮实际新增的离线入口）：**
```powershell
python -B -X utf8 -m scripts.r010 revise01 --state-dir <sealed-r010-state> --scratch-root <scratch-root> --write
python -B -X utf8 -m unittest tests.test_r010_revise01
python -B -X utf8 -m unittest discover -s tests
```
旧测量入口和原始证据保留在 task/R010、reports/r010/archive 与 Git 历史；未重跑 A–D 正式流程。

**测试回执：** R010-REVISE-01 新测试 14 项；通过 14、失败 0、错误 0、跳过 0、未执行 0；仓库回归 488 项，通过 472、失败 0、错误 2、跳过 14；回归错误原因：test_r004_revise imports optional paddlex, unavailable in this Python 3.12 environment; no model was loaded or called。R010+新增测试合计 78 项，通过 78。

**完整性摘要：** 原始 results.json SHA-256 `6edb8a223d538dd9450b42ab972902bd2fe6d7aa6b8706f82e650a671de5d889`；原始 REVIEW.md 规范化 SHA-256 `18544456b440ffce17edacaab0d54315cb6054c0ae8b5e0cd7b14d478a20a5f7`；当前 results.json 的 SHA-256 由同步器提交校验段记录；原始 split manifest `5ff077fc279e7b8f8c05f2db5b43c11b008510ca4dc2b3e772b751be0d53fdd0`；复现 manifest `94017ed5955ca09387ec4a7976b292fd9d6013c6e2970ad4dba455eca845d66b`；统一冻结回执 `a9f7b108f392442a2f224af80d7ef283696a28bdecf7f5ea7e7015d6a20f6e42`。

**完整尝试 ledger（26 行）可从同目录 ATTEMPT_LEDGER.csv 与 results.json.revise01.budget.rows 逐行重算。** 摘要如下：
| budget group | 允许最终 | 实际尝试 | 超额 | 最终保留 | 运行数 | 失败记录数 |
|---|---|---|---|---|---|---|
| challenge-dev-baseline | 540 | 2160 | 1620 | 540 | 4 | 966 |
| challenge-dev-validated | 540 | 2160 | 1620 | 540 | 4 | 0 |
| challenge-dev-holdout | 270 | 270 | 0 | 270 | 1 | 0 |
| natural-dev-G0 | 1200 | 2400 | 1200 | 1200 | 2 | 0 |
| natural-dev-G1 | 1200 | 7200 | 6000 | 1200 | 6 | 1388 |
| natural-dev-G2 | 1200 | 4800 | 3600 | 1200 | 4 | 3 |
| natural-holdout-G0 | 600 | 600 | 0 | 600 | 1 | 0 |
| natural-holdout-G2 | 600 | 600 | 0 | 600 | 1 | 0 |
| debug-probes | 0 | 120 | 120 | 0 | 3 | 15 |

总实际 20,310，最终允许 6,150，差额 14,160，倍数 3.30×；全部运行失败记录合计 2,372（页面级，不是唯一失败内容）；最终保留失败 240、生成失败 0。

**失败保存完整性：** E02/G1 首次 592 失败的完整 1,200 行 manifest 位于仓库外 scratch；E03/G1 48 失败仅有截断日志，原始逐样本失败清单不完整；E04/G2 3 失败的日志完整，但原 1,200 行 manifest 未找到；c_g1b 597 与 c_g1c 151 失败未在原 E 列表单列，现纳入 ledger。原始失败缺失处保持 UNKNOWN，不补造、不退款。

**冻结与预处理的独立核对：** Real-Fit P2 commit=05043523a87233e237a76f23abd7c02b6de95c50、fingerprint=b455e84da111feb68dca18d273c4546820219de2b7206071b892ea27b0ff9f45；freeze/audit commit=7578653d90f57aead9437908b445a94c9c576b85、fingerprint=4b28ef9c2444f7e76dc5ba0aa7a69191d8bd29bc96af8ed7acc8e685d0149265；policy_path_equivalent=True；文件逐字节哈希：heuristicdoc/simulator/features.py=d996f1983102；heuristicdoc/simulator/policy.py=d239020f4e26；scripts/r010/worker.py=ff68cf9a953d；heuristicdoc/simulator/render.py=1fc2ab9088af；CPU/Python/线程运行时 metadata 同构=True，P2 当时依赖包精确版本=UNKNOWN。

**split lock：** source_code_sha=03f0799ed8838e2573a868b5bbc56470f306620167f23b604f979791c5d71d6b，is_git_commit=False；提交代码复现 True, 独立比较 1255 槽、相同=True；Real-Audit 特征文件 mtime=2027-01-02T06:41:24.798291+00:00（晚于冻结）。

**seed 实际值：** {'cluster_bootstrap': 20270104, 'natural_content': 20270105, 'random_filter': 20270106, 'real_split': 20270102, 'real_to_real': 20270103, 'source_bootstrap': 20270107}；BUDGET.md 中的 20270101 未使用=True；旧正文把 draws 误标为 seed 的问题已修正：cluster draws=2000、seed=20270104；source bootstrap draws=2000、seed=20270107。

## 6. 失败与反例
- **计分器错误（已纠正）：** HARD_BREAK 的 false positive 原先漏记；B4-v3 dev TP=194、FP=45、FN=10，holdout TP=97、FP=20、FN=5；原始 1.000 不再有效。
- **边界语义失败：** 真 CONCAT 0/72、LITERAL_HYPHEN 0/72，HYPHEN_CONTINUATION 被过度预测；歧义样本无法拒绝。
- **分布失败：** Real-Audit G2 mean core TV=0.2973、max joint=0.8288，均值/单特征/联合门槛未过；G0 仍保留。
- **协议偏差：** G1/G2 逐行复制 Real-Fit 尺寸三元组，不能称为只学习有限参数；最终样本中的物理尺寸不是独立合成参数。
- **预算偏差：** 20,310 次实际尝试 vs 6,150 次最终保留；E02/E03/E04 之外的 c_g1b/c_g1c/灰度重算/重试也计入；完整原始失败并非全部保存。
- **统计偏差：** Cluster bootstrap 的 G2 support CI 不含点估计、Real-Audit retained U 的有效样本仅 1740 且区间退化；source bootstrap 小样本不能当总体保证。
- **经济性负结果：** Real-Fit/Audit 的 New Partial Margin 在 q=50/75/100 全为负；即使所有最终拒绝项免费消除且 G=0，Audit q=100 仍约 −285.53 ms，q=75 约 −1521.28 ms；完整 Net Saving=null。
- **工程修复并非无关：** 6 次修复改变数据生成行为；G1/G2 经验抽样、字体缩放、框扩张、色调修复后的最终成绩只能标为当前封存版本的结果。
- **历史 UNKNOWN：** Real-Audit 原始 split lock 的 uncommitted 代码哈希、P2 当时包精确版本、缺失的 E03/E04 原始 manifest 仍为 UNKNOWN；R010 没有新 OCR 或官方评分。

## 7. 结论与下一步
1. **R010-REVISE-01 是否完成：** 是；工程收尾完成，离线修复、复算、预算 ledger、审计限制和回读流程均执行；但没有新模式调用、没有新增正式样本。
2. **哪些 R010 结果仍成立：** 合成字体/字形、画布和 Oracle 1 契约通过；B4-v3 边界/组装仍是负结果；G2 仅为预注册顺序下的分布候选，DISTRIBUTION_HOLD 保持；前置过滤的离线质量/成本相对 RM 门槛通过，但相对 T 的完整经济性为负。
3. **HARD_BREAK 真实成绩：** dev P/R/F1=0.8117/0.9510/0.8758，holdout=0.8291/0.9510/0.8858；已不再报 1.000。
4. **最小世界模型的剩余差距：** G2 核心分布最大缺口在左右留白/上下留白/墨迹占比/有效字高/字符密度；五项合计贡献 78.26% 的核心 TV 质量，联合最大为宽高比×左右留白。不能把合成接近真实解释为 OCR 提升。
5. **经济性：** 真实 CPU 门控成本已计入，Real-Audit G=1683.8236 ms；q75 的理论全拒绝免费/G=0 上限为 -1521.28 ms；在当前费用结构下，余下 RM 需加速约 16.24× 才盈亏平衡；不能写成已取得实际加速。
6. **是否值得发布：** 可作为带有明确负结果、预算/协议偏差和可复算账本的工程审计快照；不能作为 OCR 替换、官方成绩、真实加速或高可靠保留的证明。
7. **下一轮：** 用户本轮已授权独立的 R011 Reading Order 研究；R010 的负结果与限制不阻止 R011，但 R011 不得继承经验逐行几何采样、不得把 R010 的旧口径或未解决证据写成新结论。R011 的具体任务和预算以 task/R011 为准；不启动 R012。

**停止声明：** R010 工程返修结束，科学结论维持 HOLD；不修改 main、不合并 PR、不强推、不修改仓库可见性；原始证据与失败版本保留。
