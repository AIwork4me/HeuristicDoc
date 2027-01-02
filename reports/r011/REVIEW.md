# R011 · Learning to Read Without Reading — Heuristic Learning for Document Reading Order

状态 COMPLETE

**阶段/首屏。** 当前阶段 `final`；任务 base `f88b9e88e562079a212aadbf71df08e1b8442e90`；measured `c310014bc2f6842a2d5f562740c14ce63f72a7e2`；R010 父版本 `0912896e8bcebe4ca2bb1e27038f081053893ed0`。这是执行中的真实累计报告，不是主审 ACCEPT。新增 OCR/VLM/PP-DocLayoutV4 调用、训练、GPU/NPU、外部云与官方评分为 0；历史 R006 输出只读。

- **本轮目标：** 策略部署时只读匿名几何（W0）、可选粗类（W1）或非神经视觉线索（W2），输出完整合法排列；检验 Coding Agent 是否能由失败改代码、压缩并迁移到真实文档。
- **A 阶段真实结果：** 已读取真实 OmniDocBench 1,651 页；来源/重复连通分组后冻结 Real-Z/Adapt/Audit/X，页面数见下表。已只读扫描 R006 full-02 的 1646 个结果页；接口 trace 见 §3.1。
- **证据等级：** L1 为 `ANNOTATION_ONLY`（人工框，顺序/答案泄漏字段已移除）；L2 在已保存的 R006 postprocessed V4 框上重排，保守记 `POST_MERGE_RERANK`。`ORDER_FUNCTION_REPLACEMENT` 仅是静态代码路径可行性，未运行 0.9B，不得写成已替代 D²RO。
- **官方/Chunkr：** 尚无完整合法 L3 重放，官方 Reading Order 重评分 `NOT_RUN`；Chunkr 标注正文下载失败 `UNAVAILABLE`，未生成虚假外部结果。
- **B 阶段合成结果：** 实际生成 19020 次尝试、0 次失败；Dev/Regression/Holdout/Stress 为 10,000/2,000/5,000/2,000 个唯一逻辑页，另有 10 对不可辨识反例。Synthetic-Holdout 只生成与封存，质量尚未打开；W2 仅为受控子集。
- **C 阶段学习结果：** 实际 10 条 trial（9 结构修改、1 简化）；四路线冠军在完整 Synthetic-Dev（W0/W1, n=10,000）上比较，预注册选择 `D` （candidate_d）：family-equal primary Order Edit 0.052581、EM 0.9091、CPU P95 0.1307 ms、部署源码 4216 bytes。
- **D 阶段审计（一次性，冻结后读取）：** Synthetic-Holdout 5,000 页（W0/W1）+ 100 页受控 W2，Real-Audit L1 300 页 / L2 266 页（205 来源，34 页 L2 不可用）。科学判据：BEAT_XYCUT=`FAIL`、MATCH_V4=`FAIL`、BEAT_V4=`FAIL`、HL_LOOP_OBSERVED=`OBSERVED`；L3 `NOT_RUN/INSUFFICIENT_REPLAY`，Chunkr `UNAVAILABLE`，官方评分 `NOT_RUN`。当前结论：工程可复现，但真实文档替换门槛未通过（RESEARCH_HOLD），不是主审 ACCEPT。

## 1. 版本与范围
| 项 | 实际值 |
|---|---|
| 任务 | R011 · Heuristic Learning for Document Reading Order |
| R010 最终实验父提交（交接） | 0912896e8bcebe4ca2bb1e27038f081053893ed0 |
| R011 任务 Draft PR head / 实验 base | f88b9e88e562079a212aadbf71df08e1b8442e90 |
| 当前实验 measured SHA | c310014bc2f6842a2d5f562740c14ce63f72a7e2 |
| 环境 | Windows-11-10.0.26300-SP0; Python 3.12.10 |
| 新增调用/评分 | 模型=0（含 0.9B/PP-DocLayoutV4/OCR/VLM）；训练=0；GPU/NPU=0；云=0；官方评分=0 |
| 真实数据 | OmniDocBench v1.6_full 1,651 页（历史已访问）；R006 full-02 保存的 1,646 个 V4 result |
| 公开边界 | 真实图像、GT 文本、原始顺序和逐页私有标识只在仓库外；本报告为聚合/脱敏 |
| 作业目录 | 不写私有绝对路径；状态、冻结回执与原始输出在仓库外只读/私有目录 |

**真实来源角色（来源/重复像素连通分量整体划分，seed=20270111；全部为历史已访问语料的内部新角色，不是全新外测）：**
| role | pages | valid_L1_pages | sources |
|---|---|---|---|
| real_adapt | 658 | 658 | 491 |
| real_audit | 300 | 300 | 233 |
| real_x | 453 | 404 | 17 |
| real_z | 240 | 240 | 206 |

Real-X=453 页、17 组：凡同一来源连通分量中有页面有效有序 GT <2 或缺图，整个分量隔离，避免同源跨组；不是把坏页当策略失败。Real-Z 仅在 D 阶段冻结 Vsim 后首次迁移，Real-Adapt 是唯一真实反馈开发角色，Real-Audit 当前未被打开质量。

## 2. 上轮意见处理
| R010/R009 问题 | R011 处理 |
|---|---|
| R010 HARD_BREAK precision 漏 FP | 旧 R010 结论按 REVISE-01 保持，不用于 R011 训练；R011 指标独立按真实 GT 重新计算。 |
| R010 经验几何逐行抽样协议偏差 | 禁止继承；R011 由逻辑树生成布局，先有 logical_tree/column_id/GT 再生成几何，不按真实样本尺寸查表。 |
| R010 历史生成超预算/失败漏账 | R011 新建 30,000 生成/400,000 policy-page 上限，预算预占不退款，失败保留。 |
| R010 seed/split 偏差 | R011 新 seed 20270111 冻结角色；不用旧 R010 split，不称新外测。 |
| R009 替换质量 HOLD | 只研究阅读顺序，不做新 OCR；所有真实框只来自已有 V4 封存输出。 |
| R008 隔离/时钟纪律 | 白名单 schema、随机匿名 ID、GT 置换/IP 置换/ID 重命名不变性测试。 |

## 3. 配对结果
### 3.1 PP-DocLayoutV4 接口 trace（静态，不加载模型）

PaddleX `3.8.0` 的 `pp_doclayout_v4.py` 表明本地实现采用 S2R（ROOR direct-successor + relative-order），图外 DAG 解码。阅读顺序调用在 `inference/models/layout_analysis/processors.py` 第 1048 行；输入是 score/threshold/NMS 之前的 query 集合与 rel/roor logits，先追加 order 列。

首个消费点为第 1147 行附近的 `np.lexsort`（line 1149），随后 `update_order_index`（line 1259）重排并跳过 header/footer/image/table 等非有序标签。NMS 在 line 670 仅按 score 列排序，不读取刚追加的 order 列；containment 几何/标签同样不读取 order。

因此静态代码路径存在在首次下游 lexsort 前替换 order function 的 `ORDER_FUNCTION_REPLACEMENT` 槽位，检测框/类别/分数不变；但 R011-A 没有重跑真实 0.9B/流水线，不能验证像素/识别请求身份不变，也不能把 L2 结果升级为完整替代。L1=ANNOTATION_ONLY；L2=POST_MERGE_RERANK（已排序后处理框，策略输入剥离 order）；MARKDOWN_REORDER_ONLY 未使用；端到端请求身份=UNKNOWN。

### 3.2 R006 full-02 逐页对账
| segment | pages_with_result | raw_boxes | ordered_boxes | order_none_boxes | merged_blocks | orderable_candidates |
|---|---|---|---|---|---|---|
| initial_138 | 137 | 1867 | 1708 | 159 | 1142 | 1532 |
| resume_1513 | 1509 | 45040 | 37820 | 7220 | 33119 | 33708 |

总计 1646 个结果页、46907 个原始框、39528 个 order 框、34261 个 merged blocks。R006 原始记录/报告称完整 1,651 页，而当前 full-02 扫描可读结果为 1,646 页；缺失 5 页在 Real-X/L2_UNAVAILABLE 保留。历史叙述的 47,011 框/34,322 块/30,577 crop 与当前封存文件 46,907/34,261/30,538 存在小幅计数差异，来源可能是缺失页/统计时点，具体差异原因 UNKNOWN，未重造数据补齐。

### 3.3 L1 Oracle Layout Ordering 与 L2 Real Detection 基线

L1 用人工标注框、去掉 order/文本/anno_id/原类别标识后打乱；GT 是该页原始 order 序列。L2 用 R006 原始 V4 框、按非 order 字段过滤并匹配人工 GT，T 仅作原始顺序对照。所有指标先逐页后宏平均；Order Edit 越小越好，零分母=null。

| layer | policy | pages | valid | EM | Order Edit | Pairwise | Successor F1 | Kendall | CPU median ms |
|---|---|---|---|---|---|---|---|---|---|
| L1 | initial | 658 | 658 | 0.4225 | 0.3248 | 0.8908 | 0.4657 | 0.7816 | 0.0704 |
| L1 | r0 | 658 | 658 | 0.4225 | 0.3248 | 0.8908 | 0.4657 | 0.7816 | 0.0685 |
| L1 | r1 | 658 | 658 | 0.7264 | 0.0882 | 0.9731 | 0.8306 | 0.9463 | 0.1114 |
| L1 | r2_variant | 658 | 658 | 0.6474 | 0.1213 | 0.9626 | 0.7992 | 0.9252 | 0.1119 |
| L2 | T | 554 | 554 | 0.0993 | 0.0169 | 0.9931 | 0.9814 | 0.9861 | 0.1332 |
| L2 | initial | 554 | 554 | 0.0794 | 0.3098 | 0.8837 | 0.4423 | 0.7674 | 0.1404 |
| L2 | r0 | 554 | 554 | 0.0794 | 0.3098 | 0.8837 | 0.4423 | 0.7674 | 0.1423 |
| L2 | r1 | 554 | 554 | 0.0884 | 0.0527 | 0.9807 | 0.8838 | 0.9614 | 0.1959 |
| L2 | r2_variant | 554 | 554 | 0.0848 | 0.0939 | 0.9663 | 0.8443 | 0.9325 | 0.2000 |

| L2 detail | value |
|---|---|
| unavailable pages | 104 |
| unmatched candidates (sum) | 5041 |
| unmatched GT (sum) | 1034 |
| full one-to-one pages | 59 |
| partial-match pages | 495 |

```powershell
python -B -X utf8 -m scripts.r011 freeze --kind vsim --write
python -B -X utf8 -m scripts.r011 transfer
python -B -X utf8 -m scripts.r011 loop adapt-real
python -B -X utf8 -m scripts.r011 freeze --kind audit --write
python -B -X utf8 -m scripts.r011 audit --once
python -B -X utf8 -m scripts.r011 replay
python -B -X utf8 -m scripts.r011 demo
python -B -X utf8 -m scripts.r011 reproduce --synthetic
python -B -X utf8 -m scripts.r011 visualize
python -B -X utf8 -m scripts.r011 verify --remote
python -B -X utf8 -m unittest discover -s tests -p "test_r011_*.py"
```

### 3.4 合成逻辑树世界（B 阶段）

先由逻辑树/模板族/栏号构造 GT，再渲染 W0（匿名几何）/W1（+粗类）/W2（+非神经视觉统计）观察。每次生成尝试在预算 ledger 原子预占且不退款；失败尝试计入分母。W2 渲染仅对声明子集执行，不阻塞 W0/W1。

| split | attempts | generated | failures | unique logical pages | W0 | W1 | W2 | template families | mean regions | regions range |
|---|---|---|---|---|---|---|---|---|---|---|
| synthetic_dev | 10000 | 10000 | 0 | 10000 | 10000 | 10000 | 400 | 11 | 16.42 | 6..38 |
| synthetic_regression | 2000 | 2000 | 0 | 2000 | 2000 | 2000 | 100 | 11 | 16.44 | 6..37 |
| synthetic_holdout | 5000 | 5000 | 0 | 5000 | 5000 | 5000 | 100 | 7 | 25.52 | 8..47 |
| synthetic_stress | 2000 | 2000 | 0 | 2000 | 2000 | 2000 | 0 | 11 | 16.50 | 5..36 |
| synthetic_ambiguity | 20 | 20 | 0 | 20 | 20 | 20 | 20 | 10 | — | — |

Stress 的 2,000 页轮流注入 12 类故障；至少一种故障生效的页面 1942。前置条件不满足时故障为空操作、不是生成失败；空操作不补造记录。实际生效计数如下：

| fault class | recorded effect | applied pages |
|---|---|---|
| bbox_jitter | bbox_jitter | 167 |
| height_variation | height_variation | 167 |
| missing_box | missing_box | 167 |
| duplicate_box | duplicate_box | 164 |
| split_box | split_box | 126 |
| merge_box | merge_box | 167 |
| misclassified_type | misclassified_type | 167 |
| insert_region | insert_between_caption_and_figure | 153 |
| local_rotation | local_rotation | 166 |
| narrow_gap | narrow_column_gap | 166 |
| geometry_conflict | geometry_conflicts_with_logical_order | 166 |
| title_offset | title_offset | 166 |

不可辨识反例：10 对、10 对具有不同合法 GT；10 对在 W0/W1/W2 三种观察中候选几何、粗类与非神经视觉统计完全相同。它们按预注册口径计为不可辨识，不计为算法错误；W1/W2 在这些反例上不解除歧义，仍需真实语义。

**B 合成验证（Synthetic-Dev 前 1,000 页，W2 仅前 400 页；不是最终 Vsim 选优）：**

| world | policy | pages | valid | EM | Order Edit | Pairwise | Successor F1 | Kendall | CPU median ms | source bytes |
|---|---|---|---|---|---|---|---|---|---|---|
| W0 | candidate_a | 1000 | 1000 | 0.0910 | 0.4872 | 0.8806 | 0.3781 | 0.7611 | 0.0554 | 649 |
| W0 | candidate_b | 1000 | 1000 | 0.0000 | 0.6040 | 0.6439 | 0.4094 | 0.2879 | 0.1347 | 1863 |
| W0 | candidate_c | 1000 | 1000 | 0.7500 | 0.0741 | 0.9648 | 0.9440 | 0.9296 | 0.1093 | 1169 |
| W0 | candidate_d | 1000 | 1000 | 0.0000 | 0.7466 | 0.6104 | 0.3252 | 0.2208 | 0.0556 | 559 |
| W0 | initial | 1000 | 1000 | 0.0910 | 0.4872 | 0.8806 | 0.3781 | 0.7611 | 0.0577 | 4601 |
| W0 | r0 | 1000 | 1000 | 0.0910 | 0.4872 | 0.8806 | 0.3781 | 0.7611 | 0.0577 | 4601 |
| W0 | r1 | 1000 | 1000 | 0.7500 | 0.0741 | 0.9648 | 0.9440 | 0.9296 | 0.1121 | 4601 |
| W0 | r2_variant | 1000 | 1000 | 0.4740 | 0.1344 | 0.9547 | 0.8685 | 0.9094 | 0.1111 | 4601 |
| W1 | candidate_a | 1000 | 1000 | 0.0910 | 0.4872 | 0.8806 | 0.3781 | 0.7611 | 0.0585 | 649 |
| W1 | candidate_b | 1000 | 1000 | 0.0000 | 0.6040 | 0.6439 | 0.4094 | 0.2879 | 0.1362 | 1863 |
| W1 | candidate_c | 1000 | 1000 | 0.7500 | 0.0741 | 0.9648 | 0.9440 | 0.9296 | 0.1047 | 1169 |
| W1 | candidate_d | 1000 | 1000 | 0.0000 | 0.7466 | 0.6104 | 0.3252 | 0.2208 | 0.0584 | 559 |
| W1 | initial | 1000 | 1000 | 0.0910 | 0.4872 | 0.8806 | 0.3781 | 0.7611 | 0.0598 | 4601 |
| W1 | r0 | 1000 | 1000 | 0.0910 | 0.4872 | 0.8806 | 0.3781 | 0.7611 | 0.0615 | 4601 |
| W1 | r1 | 1000 | 1000 | 0.7500 | 0.0741 | 0.9648 | 0.9440 | 0.9296 | 0.1108 | 4601 |
| W1 | r2_variant | 1000 | 1000 | 0.4740 | 0.1344 | 0.9547 | 0.8685 | 0.9094 | 0.1137 | 4601 |
| W2 | candidate_a | 400 | 400 | 0.0925 | 0.4937 | 0.8783 | 0.3745 | 0.7566 | 0.1063 | 649 |
| W2 | candidate_b | 400 | 400 | 0.0000 | 0.6036 | 0.6466 | 0.4111 | 0.2933 | 0.1894 | 1863 |
| W2 | candidate_c | 400 | 400 | 0.7400 | 0.0761 | 0.9643 | 0.9422 | 0.9287 | 0.1520 | 1169 |
| W2 | candidate_d | 400 | 400 | 0.0000 | 0.7469 | 0.6099 | 0.3230 | 0.2197 | 0.1050 | 559 |
| W2 | initial | 400 | 400 | 0.0925 | 0.4937 | 0.8783 | 0.3745 | 0.7566 | 0.1069 | 4601 |
| W2 | r0 | 400 | 400 | 0.0925 | 0.4937 | 0.8783 | 0.3745 | 0.7566 | 0.1056 | 4601 |
| W2 | r1 | 400 | 400 | 0.7400 | 0.0761 | 0.9643 | 0.9422 | 0.9287 | 0.1608 | 4601 |
| W2 | r2_variant | 400 | 400 | 0.4675 | 0.1372 | 0.9535 | 0.8682 | 0.9070 | 0.1637 | 4601 |

### 3.5 C 阶段失败驱动 Heuristic Learning 与四路线比较

四条路线从同一公开输入契约和各自初版策略出发；当前环境只有一个会话，全部标记 `SHARED_CONTEXT`，没有声称四个独立 Agent。每个 trial 由真实开发失败触发：`loop next` 锁定失败证据与假设字段，外层 Agent 实际编辑策略源码并提交，`loop evaluate` 在同一固定 Synthetic-Dev 快速集（前 1,000 页，W0/W1）预占预算评价，`loop compare` 做同页父子配对；只有快速集严格改善且综合回归（Synthetic-Regression 2,000 页，W0/W1）不退化才晋级。第 10 条 trial C-D-003 是针对完整 dev 残差页锁定的 4 页 W0/W1 probe，仍写同一 append-only trial ledger。

| trial | policy | change_type | set | fast OE before→after | EM before→after | regression OE before→after | fixed/lost | decision |
|---|---|---|---|---|---|---|---|---|
| C-A-001 | candidate_a | STRUCTURAL_EDIT | fast1000 | 0.4873→0.0746 | 0.0910→0.7500 | 0.4881→0.0770 | 1342/24 | KEEP |
| C-A-002 | candidate_a | STRUCTURAL_EDIT | fast1000 | 0.0746→0.0541 | 0.7500→0.8900 | 0.0770→0.0552 | 280/0 | KEEP |
| C-A-003 | candidate_a | STRUCTURAL_EDIT | fast1000 | 0.0541→0.0848 | 0.8900→0.8130 | null→null | 40/194 | REJECT |
| C-A-004 | candidate_a | STRUCTURAL_EDIT | fast1000 | 0.0541→0.0523 | 0.8900→0.9040 | 0.0552→0.0529 | 40/12 | KEEP |
| C-B-001 | candidate_b | STRUCTURAL_EDIT | fast1000 | 0.6043→0.0518 | 0.0000→0.9100 | 0.6002→0.0526 | 1820/0 | KEEP |
| C-C-001 | candidate_c | STRUCTURAL_EDIT | fast1000 | 0.0746→0.0644 | 0.7500→0.8200 | 0.0770→0.0661 | 140/0 | KEEP |
| C-C-002 | candidate_c | STRUCTURAL_EDIT | fast1000 | 0.0644→0.0632 | 0.8200→0.8300 | 0.0661→0.0648 | 20/0 | KEEP |
| C-D-001 | candidate_d | STRUCTURAL_EDIT | fast1000 | 0.7467→0.0518 | 0.0000→0.9100 | 0.7479→0.0526 | 1820/0 | KEEP |
| C-D-002 | candidate_d | POLICY_SIMPLIFICATION | fast1000 | 0.0518→0.0518 | 0.9100→0.9100 | 0.0526→0.0526 | 0/0 | KEEP |
| C-D-003 | candidate_d | STRUCTURAL_EDIT | probe4 | 0.0804→0.0000 | 0.0000→1.0000 | 0.0526→0.0526 | 8/0 | KEEP |

- **C-A-001 · candidate_a · STRUCTURAL_EDIT → KEEP**：A recursive whitespace cut that chooses the larger relative x/y gap will separate columns and bands as blocks, removing column interleaving while preserving within-column vertical order; geometry alone should be sufficient for non-RTL layouts.
- **C-A-002 · candidate_a · STRUCTURAL_EDIT → KEEP**：A tiny box starting above a taller top-of-page box (page-number-like furniture) is placed after that box by recursive cuts because their vertical intervals overlap while a horizontal gap wins. Moving only top micro-regions upward to their top-edge position should fix these inversions without touching column ordering.
- **C-A-003 · candidate_a · STRUCTURAL_EDIT → REJECT**：Pages with a wide band-separator region (mid-band title) are being split on a competing x gap before the band boundary is honored, pushing the tail of the left column after the right columns. Making wide regions primary horizontal separators and recursing inside the bands should remove these interleavings.
- **C-A-004 · candidate_a · STRUCTURAL_EDIT → KEEP**：C-A-003 failed because a wide but left-anchored main column (vertical_sidebar) was treated as a separator. A true full-width separator must span both page sides; restricting separator status to boxes starting near the left margin and ending near the right margin should retain the L-shape fix without interleaving the sidebar.
- **C-B-001 · candidate_b · STRUCTURAL_EDIT → KEEP**：Greedy successor selection jumps locally without global precedence. Building a DAG from vertical precedence (lower top edge plus significant x-overlap), emitting it with Kahn topological order, continuing down the current column when possible, and forcing bottom micro-regions last should remove both page-number displacement and column backtracking.
- **C-C-001 · candidate_c · STRUCTURAL_EDIT → KEEP**：The initial type route extracts header/footer but leaves page_number in the XY-Cut body, where a competing x gap puts it after the title. W1/W2 coarse_type identifies page_number exactly, so removing it from the body and placing top instances in front matter (sorted by y0,x0) should fix those inversions without reading order or text.
- **C-C-002 · candidate_c · STRUCTURAL_EDIT → KEEP**：After page_number anchoring, W1 failures are only RTL and L-shape interleavings. Coarse type title identifies wide band boundaries directly; splitting the body at wide title-type separators and XY-Cutting each band should stop a competing x gap from interleaving the band tail in those 20 pages.
- **C-D-001 · candidate_d · STRUCTURAL_EDIT → KEEP**：The x-major ordering fails because axis priority alone cannot express a page grammar. A free band-column representation: spanning regions delimit horizontal bands, top front matter is ordered by top edge before the first separator, vertical projection gaps split each band into columns read left-to-right, and bottom micro boxes are sinks. This should resolve non-RTL layouts without recursive XY-Cut or a precedence graph.
- **C-D-002 · candidate_d · POLICY_SIMPLIFICATION → KEEP**：candidate_d has two identical geometry key functions and duplicated ordering logic in decision_trace. Removing the duplicate helper and calling predict_order from the trace cannot change the pure ordering decision, while reducing deployed source size.
- **C-D-003 · candidate_d · STRUCTURAL_EDIT → KEEP**：The bottom micro predicate uses only y-band and area, so small captions inside short figures near the page bottom are mistaken for footers and moved to the very end. A genuine footer is also narrow and short relative to the page; adding width < 20% page width and height < 5% page height should exclude column captions while retaining the footer sink.

**四路线冠军比较（完整 Synthetic-Dev n=10,000，W0/W1；主指标=先在每个世界内按模板族等权平均 Order Edit，再对 W0/W1 等权平均；Order Edit 越小越好）：**

| rank | route | policy | best trial | primary OE | EM macro | CPU P95 ms | source bytes | noncomment lines | severe lost vs route-init | W0/W1 EM |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | D | candidate_d | C-D-003 | 0.052581 | 0.9091 | 0.1307 | 4216 | 92 | 0 | 0.9091/0.9091 |
| 2 | B | candidate_b | C-B-001 | 0.052616 | 0.9087 | 0.2590 | 4817 | 105 | 0 | 0.9087/0.9087 |
| 3 | A | candidate_a | C-A-004 | 0.052973 | 0.9035 | 0.1965 | 4856 | 106 | 0 | 0.9035/0.9035 |
| 4 | C | candidate_c | C-C-002 | 0.064452 | 0.8299 | 0.1963 | 7327 | 142 | 0 | 0.7508/0.9091 |

**预注册选优顺序：** legal complete permutation and no input leakage → lower macro mean across W0,W1 of per-template-family equal-weight Normalized Order Edit → higher macro page EM → fewer severe regressions against route-initial baseline on Synthetic-Regression → lower CPU p95 → smaller deployed source bytes → earlier version

**选优结果：** `D` / `candidate_d`，选择时 code SHA `e705b0c71f69737f331dc29d4a8366c02c7c88b4`，路由冠军 trial `C-D-003`；选择只读 Synthetic-Dev，Synthetic-Holdout/Real-Audit 质量未打开。简化后与残差修复后分别重算选择，历史 selection 记录 2 条已归档。
**世界模型含义：** 路线 D 为纯几何，W0 与 W1 的指标相同；路线 C 使用粗类，W1 的 EM/Order Edit 明显优于其 W0 fallback，但 W0 被拖累，证明这些合成页的非 RTL 结构可从几何本身恢复，粗类对路线 C 有增益而非必需。10 对 Ambiguity 反例在 W0/W1/W2 下仍不可辨识，未作为算法错误。

### 3.6 Real-Z 首次零样本迁移（冻结 Vsim；只记录、不选型）

Real-Z：240 个 L1 页 / 206 个来源，206 个 L2 页 / 180 个来源，L2 不可用 34 页。首次迁移只执行一次并锁定；`feedback_visibility=EXPOSED`，结果没有用于修改 Vsim 或选择 Vsim。

**L1（人工框，W0）**
| policy | pages | valid | EM | Order Edit | Pairwise | Successor F1 | CPU median ms |
|---|---|---|---|---|---|---|---|
| vsim | 240 | 240 | 0.5500 | 0.2171 | 0.9401 | 0.6129 | 0.0936 |
| r0 | 240 | 240 | 0.3417 | 0.4039 | 0.8740 | 0.3955 | 0.0781 |
| r1 | 240 | 240 | 0.7042 | 0.0983 | 0.9696 | 0.8409 | 0.1244 |
| r2_variant | 240 | 240 | 0.5833 | 0.1489 | 0.9539 | 0.8062 | 0.1231 |

**L2（历史 V4 框，W0）**
| policy | pages | valid | EM | Order Edit | Pairwise | Successor F1 | CPU median ms |
|---|---|---|---|---|---|---|---|
| vsim | 206 | 206 | 0.0728 | 0.1591 | 0.9502 | 0.6298 | 0.1737 |
| r0 | 206 | 206 | 0.0680 | 0.3980 | 0.8511 | 0.3636 | 0.1524 |
| r1 | 206 | 206 | 0.0777 | 0.0613 | 0.9755 | 0.8594 | 0.2057 |
| r2_variant | 206 | 206 | 0.0728 | 0.1305 | 0.9481 | 0.8109 | 0.2067 |
| T | 206 | 206 | 0.0874 | 0.0167 | 0.9937 | 0.9822 | 0.1424 |

Real-Z 配对：Vsim 对 R1 的 L1 order edit 更差（fixed/lost/severe=10/47/27）；L2 对 R1 fixed/lost/severe=0/1/0；对 T(V4) fixed/lost/severe=0/3/2。

### 3.7 Real-Adapt 真实反馈修订（最多 5 次；实际执行 1 次 POLICY_UPDATE）

| trial | class | accepted | L1 EM before→after | L1 OE before→after | L2 EM before→after | L2 OE before→after | synthetic regression OE before→after | L1 fixed/lost | L2 fixed/lost |
|---|---|---|---|---|---|---|---|---|---|
| R-001 | POLICY_UPDATE | True | 0.5714→0.6155 | 0.1863→0.1617 | 0.0830→0.0848 | 0.1374→0.1271 | 0.0526→0.0526 | 32/3 | 1/0 |

唯一真实反馈修订 R-001 由 Real-Adapt L1 的同排 y 抖动与图注顺序失败触发，在候选 D 中加入“垂直重叠且水平不交”的行聚类；L1/L2 都非退化，旧 Synthetic-Regression 预测逐页不变（primary 0.052639→0.052639）。Real-Adapt 读取的页面/来源范围、旧版本代码与私有行输出在仓库外；本次没有修改模拟器，也没有用 Real-Z 或 Real-Audit 触发修改。

### 3.8 冻结后一次性审计（Synthetic-Holdout、Real-Audit）

读取范围：Synthetic-Holdout 5000 页 （W0/W1 全量、W2 受控 100 页）；Real-Audit L1 300 页 / 233 来源，L2 266 页 / 205 来源（34 页不可用）。冻结回执写于审计开始之前；审计只揭示一次。

**Synthetic-Holdout（模板族未见；EM W0/W1、Order Edit W0/W1、受控 W2 EM/OE、CPU median ms）**

| candidate | EM W0/W1 | OE W0/W1 | W2-100 EM/OE | CPU median |
|---|---|---|---|---|
| vsim | 0.8554/0.8554 | 0.1050/0.1050 | 0.8600/0.1036 | 0.1214 |
| vstar | 0.8554/0.8554 | 0.1050/0.1050 | 0.8600/0.1036 | 0.1449 |
| route_a | 0.8416/0.8416 | 0.1066/0.1066 | 0.8600/0.1041 | 0.1883 |
| route_b | 0.8552/0.8552 | 0.1051/0.1051 | 0.8600/0.1036 | 0.2359 |
| route_c | 0.6796/0.8468 | 0.1242/0.1061 | 0.8600/0.1041 | 0.1941 |
| r0_minimal | 0.0000/0.0000 | 0.6159/0.6159 | 0.0000/0.6040 | 0.0919 |
| r1 | 0.6796/0.6796 | 0.1242/0.1242 | 0.6500/0.1253 | 0.2041 |
| r2_variant | 0.3454/0.3454 | 0.1876/0.1876 | 0.4000/0.1754 | 0.2009 |

**Real-Audit L1（W0，人工框）**

| candidate | pages | valid | EM | Order Edit | Pairwise | Successor F1 | CPU median |
|---|---|---|---|---|---|---|---|
| vsim | 300 | 300 | 0.5000 | 0.2421 | 0.9356 | 0.5199 | 0.0882 |
| vstar | 300 | 300 | 0.5633 | 0.2180 | 0.9446 | 0.5332 | 0.0979 |
| route_a | 300 | 300 | 0.6300 | 0.1071 | 0.9696 | 0.8336 | 0.1144 |
| route_b | 300 | 300 | 0.4633 | 0.2376 | 0.9117 | 0.7511 | 0.1237 |
| route_c | 300 | 300 | 0.6733 | 0.1000 | 0.9710 | 0.8359 | 0.1195 |
| r0_minimal | 300 | 300 | 0.3667 | 0.3605 | 0.8927 | 0.3838 | 0.0763 |
| r1 | 300 | 300 | 0.6733 | 0.1000 | 0.9710 | 0.8359 | 0.1182 |
| r2_variant | 300 | 300 | 0.6133 | 0.1318 | 0.9626 | 0.8169 | 0.1187 |

**Real-Audit L2（W0 / W1；V4 历史候选框；T=PP-DocLayoutV4 原始顺序）**

| candidate | pages | valid | EM W0 / W1 | Order Edit W0 / W1 | L2 unavailable | CPU median W1 |
|---|---|---|---|---|---|---|
| vsim | 266 | 266 | 0.0564 / 0.0564 | 0.1787 / 0.1787 | 34 | 0.1563 |
| vstar | 266 | 266 | 0.0564 / 0.0564 | 0.1720 / 0.1720 | 34 | 0.1723 |
| route_a | 266 | 266 | 0.0602 / 0.0602 | 0.0657 / 0.0657 | 34 | 0.2031 |
| route_b | 266 | 266 | 0.0602 / 0.0602 | 0.1719 / 0.1719 | 34 | 0.1996 |
| route_c | 266 | 266 | 0.0564 / 0.0602 | 0.0651 / 0.0697 | 34 | 0.1970 |
| r0_minimal | 266 | 266 | 0.0526 / 0.0526 | 0.3361 / 0.3361 | 34 | 0.1417 |
| r1 | 266 | 266 | 0.0564 / 0.0564 | 0.0651 / 0.0651 | 34 | 0.1958 |
| r2_variant | 266 | 266 | 0.0602 / 0.0602 | 0.1030 / 0.1030 | 34 | 0.1958 |
| T | 266 | 266 | 0.0639 / 0.0639 | 0.0188 / 0.0188 | 34 | 0.1351 |

**预注册科学判据（Real-Audit L2 W1；HL=V*；266 页 / 205 来源；2000 次来源聚类配对 Bootstrap，seed=20270113）：**

| criterion | value |
|---|---|
| BEAT_V4 | FAIL |
| BEAT_XYCUT | FAIL |
| CHUNKR | UNAVAILABLE |
| HL_LOOP_OBSERVED | OBSERVED |
| L3 | INSUFFICIENT_REPLAY / NOT_RUN |
| MATCH_V4 | FAIL |
| OFFICIAL_ORDER_IMPROVED | INSUFFICIENT_EVIDENCE |
| bootstrap_draws | 2000 |
| bootstrap_seed | 20270113 |
| full_comparable_pages | 17 |
| primary_hl | vstar |
| real_audit_l2_available_pages | 266 |
| real_audit_l2_unavailable_pages | 34 |
| real_audit_l2_w1_sources | 205 |
| real_audit_l2_w1_valid_pages | 266 |

| paired comparison (delta=HL-baseline) | macro delta | 95% CI | valid draws | invalid draws | full comparable pages | EM drop pp |
|---|---|---|---|---|---|---|
| vsim_vs_r1_L2_W1 | 0.113622 | [0.078322, 0.152023] | 2000 | 0 | None | null |
| vstar_vs_r1_L2_W1 | 0.106928 | [0.072251, 0.144919] | 2000 | 0 | None | null |
| vsim_vs_T_L2_W1 | 0.159966 | [0.117993, 0.204927] | 2000 | 0 | 17 | 11.7647 |
| vstar_vs_T_L2_W1 | 0.153271 | [0.112221, 0.196912] | 2000 | 0 | 17 | 11.7647 |

Real-Audit L2 只有 17 个完整一一匹配页，完整页 EM drop = 11.7647 个百分点；因此 MATCH_V4/BEAT_V4 未通过，且完整页 EM 检验覆盖不足。审计的公开原始汇总与配对结果在 `reports/r011/results.json`，私有逐页行只在本机 state；未调用模型、OCR、VLM 或官方评分器。

**分桶（Real-Audit L2 W1，按 layout；V* / R1 / T 的 Order Edit）**

| layout | pages | V* OE | R1 OE | T OE |
|---|---|---|---|---|
| 1andmore_column | 30 | 0.3159 | 0.0638 | 0.0333 |
| double_column | 30 | 0.0256 | 0.0258 | 0.0074 |
| other_layout | 83 | 0.3977 | 0.1422 | 0.0340 |
| single_column | 118 | 0.0131 | 0.0158 | 0.0074 |
| three_column | 5 | 0.1920 | 0.1920 | 0.0133 |

## 4. 本轮验收
| A 验收项 | 结果/实际值 |
|---|---|
| 真实接口 trace | PASS（静态） |
| role freeze 先于策略结果 | PASS（状态文件时间先于 A baseline） |
| 真实角色规模 | Real-Z 240 页 / Real-Adapt 658 页 / Real-Audit 300 页 / Real-X 453 页 |
| L1 基线可执行 | 4/4 |
| L2 基线可执行 | 5/5 |
| 输入白名单/泄漏/置换/匹配/指标测试 | 见 §5 测试回执 |
| 模型/官方评分新增 | 0 / 0 |
| L3 全量重放 | NOT_RUN / INSUFFICIENT_REPLAY |
| Chunkr 外部评测 | UNAVAILABLE（下载超时，未生成成绩） |

**B 验收项（合成世界）**

| B 验收项 | 结果/实际值 |
|---|---|
| 生成尝试/失败 | 19020 / 0 |
| 唯一逻辑页（四角色+反例） | 19020 |
| W0/W1/W2 观察变体 | 19020/19020/620 |
| 模板族分离 | Dev 11 族、Holdout 7 族；Holdout 模板集合与 Dev 模板集合不相交 |
| 12 类故障 | 12/12 在 Stress 中实际生效 |
| 不可辨识反例 | 10/10 对在 W0/W1/W2 下证据相同且 GT 不同 |
| 生成预算 | 已用 19037 / 30,000；剩 10963 |
| 策略页评价预算 | 已用 319114 / 400,000 |
| Holdout / Real-Audit 质量 | NOT_OPENED（保留至 D 阶段统一冻结后一次性审计） |

**C 验收项（真实执行的 Heuristic Learning）**

| C 验收项 | 结果/实际值 |
|---|---|
| 闭环命令实际执行 | init / next / evaluate / compare / status / resume / select 均已执行 |
| trial 总数 | 10 条（append-only） |
| 结构修改 | 9 条：8 条晋级、1 条拒绝/回滚 |
| 策略简化 | 1 条（C-D-002，预测逐页完全相同，源码 4564→4092 bytes） |
| 失败/回滚保留 | 1 条拒绝：C-A-003 用宽区域做一级分隔，固定 20 页/世界 但丢失 97 页/世界（多为 sidebar），已回滚到 C-A-002；仍保留台账与 diff |
| 残差 probe | C-D-003 锁定完整 dev 的 4 页非 RTL 失败，4/4 页×2 世界修复；Synthetic-Regression 预测与主指标不变 |
| 路线冠军 | A=C-A-004、B=C-B-001、C=C-C-002、D=C-D-003；未采用/失败版本均保留 |
| Vsim 选择 | `D` / `candidate_d`；primary OE 0.052581；EM 0.9091 |
| 完整 dev 上选优后残差 | W0/W1 各 909/10,000 页 vertical_rtl 列反转；非 RTL 残差 0（W0/W1 EM 0.9091） |
| 策略页评价预算 | 已用 319114 / 400,000；每次 preflight 原子预占且失败不退款 |
| Holdout / Real-Audit 质量 | NOT_OPENED |

**D 验收项（零样本迁移、真实反馈与冻结后审计）**

| D 验收项 | 结果/实际值 |
|---|---|
| Vsim 只读冻结 | PASS；receipt sha256 `503427598da41942543b5b01f9e69f1066ae81b2a399b95c8babc4c6a5b53f1c` |
| 统一审计冻结先于揭示 | PASS；freeze `c459cf1fb81055dffaa66f904f2066535f1fa192ad19fdf305f282c482ede076` |
| Real-Z 首测 | LOCKED；L1 240 页，L2 206 页，feedback_visibility=EXPOSED，未用于调参 |
| Real-Adapt 真实反馈修订 | 1/5；采纳 True；V* commit `113429b23ace307a0ee2a8c37738c5af87b82787`；旧 Synthetic-Regression primary 0.052639→0.052639（预测逐页不变） |
| 一次性审计 | PASS：Synthetic-Holdout 5000 页，Real-Audit L1 300 页，L2 266 页/205 来源；重复审计拒绝 |
| Bootstrap | 2000 draws，seed 20270113；valid=2000，invalid=0 |
| 预注册判据 | BEAT_XYCUT=FAIL；MATCH_V4=FAIL；BEAT_V4=FAIL；HL_LOOP_OBSERVED=OBSERVED |
| 完整页 EM / L2 覆盖 | full_comparable_pages=17；EM drop=11.7647pp；L2 unavailable=34 页 |
| L3 / 官方评分 | NOT_RUN / INSUFFICIENT_REPLAY；官方 Reading Order 重评分 NOT_RUN |
| Chunkr | UNAVAILABLE（未生成外部成绩） |
| 模型/OCR/VLM/训练/GPU/NPU/云 | 0 / 0 / 0 / 0 / 0 / 0；官方评分 0 |
| 预算 | policy-page 319114 / 400,000；generation 19037 / 30,000 |

## 5. 复现与原始证据摘录
```powershell
python -B -X utf8 -m scripts.r011 preflight --task r011
python -B -X utf8 -m scripts.r011 index --real
python -B -X utf8 -m scripts.r011 index --v4
python -B -X utf8 -m scripts.r011 trace-layout
python -B -X utf8 -m scripts.r011 benchmark --dataset real --role real_adapt --layer L1,L2 --policies r0,r1,r2_variant,initial,T --tag A_real_adapt
python -B -X utf8 -m unittest tests.test_r011_a
```

```powershell
python -B -X utf8 -m scripts.r011 simulate --split all
python -B -X utf8 -m scripts.r011 benchmark --dataset synthetic --split synthetic_dev --worlds W0,W1,W2 --policies r0,r1,r2_variant,initial,candidate_a,candidate_b,candidate_c,candidate_d --limit 1000 --tag B_synthetic_verify
python -B -X utf8 -m unittest tests.test_r011_a tests.test_r011_b
```

```powershell
python -B -X utf8 -m scripts.r011 loop init
python -B -X utf8 -m scripts.r011 loop next --route A
python -B -X utf8 -m scripts.r011 loop evaluate --trial C-A-001
python -B -X utf8 -m scripts.r011 loop compare --trial C-A-001
python -B -X utf8 -m scripts.r011 loop status
python -B -X utf8 -m scripts.r011 loop resume
python -B -X utf8 -m scripts.r011 loop select
python -B -X utf8 -m unittest tests.test_r011_a tests.test_r011_b tests.test_r011_c
```

**测试：** `48` 项，通过 48、失败 0、错误 0、跳过 0。

**仓库回归：** `536` 项，通过 520、失败 0、错误 2、跳过 14；2 errors are legacy R004 tests importing paddlex, which is not installed in the global supervisor Python; no model was loaded. 14 skipped are repository-declared skips. The R011 suite passes 48/48 separately.

**预算：** {'policy_page_eval': {'used': 319114, 'events': 172}, 'synthetic_generation': {'used': 19037, 'events': 7}}；实际 policy-page evaluations 计入 ledger，生成预算 30,000（本轮阶段未耗尽），不看保留质量。

## 6. 失败与反例
- 真实 OmniDocBench 1,651 页中 49 页有效有序 GT<2，按来源连通分量隔离为 Real-X（453 页/17 组）。
- R006 当前封存结果仅 1,646/1,651 页可读，5 页缺失保留 `L2_UNAVAILABLE`，未静默删页。
- 历史 47011/34322/30577 与当前 46907/34261/30538 存在差异，原因 UNKNOWN，不作修补。
- Chunkr README/COCO 标注下载超时 UNAVAILABLE；外部审计留待可访问时再验证，不用数组顺序冒充 GT。
- 尚无 L3 等价性证明：不为重排顺序重跑 0.9B，也不把 annotation/L2 排序分数写成官方成绩。
- 合成不可辨识 10 对：W0/W1/W2 下证据相同而 GT 不同，不能靠更多几何/类型/视觉残差把它们当算法错误；需要方向或语义额外信息。
- Synthetic-Dev 验证中，初版路线 A/B/D 明显失败，路线 C 在 W0/W1 下退化到 XY-Cut；失败共同点包括顶栏小区域（page_number）与标题垂直重叠时被排到标题之后。
- Synthetic-Holdout 未运行策略质量评价；本阶段没有读取其失败或指标。
- C-A-003 的宽区域分隔假设被真实配对否决：每个世界修复 20 页却丢失 97 页（多数为 vertical_sidebar 主栏被误判为全宽分隔），已回滚；这是被保留的负结果。
- C-D-003 在完整 dev 暴露了 4 个非 RTL 残差：小型底部 caption 被 area/y-band 规则误当页脚；加入 narrow/shape 约束后在锁定 probe 上 4/4×2 世界修复且回归不变。
- Vsim 在完整 Synthetic-Dev 仍有 909/10,000 页/世界的 vertical_rtl 列反转；W0/W1 提供不了方向语义，本阶段不伪造修复，也不把它计为不可辨识算法错误—它是方向信息缺失的已知残差。
- 当前环境只有一个 Coding Agent，四路线是隔离初始代码 + `SHARED_CONTEXT` 串行探索，不是四个独立 Agent。
- Real-Audit L2 W1：V* vs T(V4) 的 macro delta = 0.153271，95% CI [0.11222061073255042, 0.1969119873028112]；V* vs R1 delta = 0.106928，95% CI [0.07225133618247437, 0.14491928279403643]。两者上界均 >0，MATCH_V4=FAIL、BEAT_V4=FAIL、BEAT_XYCUT=FAIL。
- 完整一一匹配页仅 17 页，EM drop 11.7647 个百分点；这是覆盖率和显著退化双重失败，不能用局部匹配排序质量掩盖。
- Real-Z 零样本迁移没有达到 R1：Vsim L1 Order Edit 0.2171 vs R1 0.0983，L2 0.1591 vs R1 0.0613 / T(V4) 0.0167；Real-Z 结果只记录，未用于调参。
- Real-Adapt 只有 1 次真实反馈修订被采用（≤5 上限）；L1/L2 仍分别有 250/507 个非精确页，失败机制仍以 OTHER_ORDER_MISMATCH / CAPTION_PARENT_SEPARATED / HEADER_FOOTER_DISPLACED 为主；没有更多简单可判别修改时停止，保留真实 Sim2Real Gap。
- Synthetic-Holdout 上 V* EM 0.8554 / Order Edit 0.1050（W0/W1 相同），仍低于合成开发集；Vsim 与 V* 在未见的 7 个 holdout 模板族上表现相同，说明真实反馈的行聚类没有改变合成 holdout 结果。
- 所有 10 对 Ambiguity 反例在 W0/W1/W2 下仍不可辨识；Synthetic-Holdout 的 909/10,000 vertical_rtl 页面在开发集上残差，方向语义未被现有观察提供，未伪造修复。

## 7. 结论与下一步
1. **Engineering: COMPLETE.** A/B/C/D 的接口、独立裁判、19,020 次合成生成、10 条 append-only trial（含 1 次拒绝回滚、1 次简化、1 次锁定残差 probe）、四路线冠军、只读 Vsim/V*/审计冻结、Real-Z 首测、Real-Adapt 1 次真实反馈更新、一次性审计与 L3 回执均已完成；新增模型/OCR/VLM/训练/GPU/官方评分调用为 0。
2. **Synthetic: PASS with limits.** Vsim/V* 在完整 dev 上 primary OE 0.052581、EM 0.9091；Synthetic-Holdout EM 0.8554、OE 0.1050（W0/W1），W2 受控 100 页 EM 0.86；909/10,000 dev 页/世界的 vertical_rtl 列反转与 10 对不可辨识反例仍需方向/语义信息。
3. **Zero-shot / Sim2Real: FAIL.** Real-Z 首次迁移只记录且 EXPOSED；Vsim 的 L1/L2 Order Edit 均差于 R1（L1 0.2171 vs 0.0983；L2 0.1591 vs 0.0613），也远差于 T(V4)（L2 0.0167）。历史已访问语料上的新内部角色不等于新外测。
4. **Real feedback / replacement: RESEARCH_HOLD.** Real-Adapt 仅 1/5 次可判别真实反馈修订（L1/L2 primary 0.161821→0.144406），仍有明显残差；统一冻结后审计 V* vs R1 的 L2 W1 delta 95% CI 上界仍为正（BEAT_XYCUT=FAIL），vs T 的 CI 上界 >0.005（MATCH_V4=FAIL、BEAT_V4=FAIL）；完整可比页仅 17 页、EM drop 11.7647pp。L3 请求身份等价未证明（NOT_RUN/INSUFFICIENT_REPLAY），Chunkr UNAVAILABLE，官方 Reading Order Edit NOT_RUN。
5. **不得写主审 ACCEPT：** 科学结论保持 `RESEARCH_HOLD`；不合并、不改 main、不强推、不启动 R012、不发布社交媒体。下一步需要更强的真实版面表征/跨栏与图形语义、修正真实请求等价重放和外部许可评测后，才能进入下一轮独立研究。

**停止声明：** 本阶段结论只覆盖到当前已执行证据；缺失及负结果保留，等待后续阶段和主审。
