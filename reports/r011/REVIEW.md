# R011 · Learning to Read Without Reading — Heuristic Learning for Document Reading Order

状态 PARTIAL

**阶段/首屏。** 当前阶段 `B`；任务 base `f88b9e88e562079a212aadbf71df08e1b8442e90`；measured `06f690331408f1059eea0d918eeae43f14123b58`；R010 父版本 `0912896e8bcebe4ca2bb1e27038f081053893ed0`。这是执行中的真实累计报告，不是主审 ACCEPT。新增 OCR/VLM/PP-DocLayoutV4 调用、训练、GPU/NPU、外部云与官方评分为 0；历史 R006 输出只读。

- **本轮目标：** 策略部署时只读匿名几何（W0）、可选粗类（W1）或非神经视觉线索（W2），输出完整合法排列；检验 Coding Agent 是否能由失败改代码、压缩并迁移到真实文档。
- **A 阶段真实结果：** 已读取真实 OmniDocBench 1,651 页；来源/重复连通分组后冻结 Real-Z/Adapt/Audit/X，页面数见下表。已只读扫描 R006 full-02 的 1646 个结果页；接口 trace 见 §3.1。
- **证据等级：** L1 为 `ANNOTATION_ONLY`（人工框，顺序/答案泄漏字段已移除）；L2 在已保存的 R006 postprocessed V4 框上重排，保守记 `POST_MERGE_RERANK`。`ORDER_FUNCTION_REPLACEMENT` 仅是静态代码路径可行性，未运行 0.9B，不得写成已替代 D²RO。
- **官方/Chunkr：** 尚无完整合法 L3 重放，官方 Reading Order 重评分 `NOT_RUN`；Chunkr 标注正文下载失败 `UNAVAILABLE`，未生成虚假外部结果。
- **B 阶段合成结果：** 实际生成 19020 次尝试、0 次失败；Dev/Regression/Holdout/Stress 为 10,000/2,000/5,000/2,000 个唯一逻辑页，另有 10 对不可辨识反例。Synthetic-Holdout 只生成与封存，质量尚未打开；W2 仅为受控子集。

## 1. 版本与范围
| 项 | 实际值 |
|---|---|
| 任务 | R011 · Heuristic Learning for Document Reading Order |
| R010 最终实验父提交（交接） | 0912896e8bcebe4ca2bb1e27038f081053893ed0 |
| R011 任务 Draft PR head / 实验 base | f88b9e88e562079a212aadbf71df08e1b8442e90 |
| 当前实验 measured SHA | 06f690331408f1059eea0d918eeae43f14123b58 |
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
| 生成预算 | 已用 19020 / 30,000；剩 10980 |
| 策略页评价预算 | 已用 24602 / 400,000 |
| Holdout / Real-Audit 质量 | NOT_OPENED（保留至 D 阶段统一冻结后一次性审计） |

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

**测试：** `26` 项，通过 26、失败 0、错误 0、跳过 0。

**预算：** {'policy_page_eval': {'used': 24602, 'events': 33}, 'synthetic_generation': {'used': 19020, 'events': 5}}；实际 policy-page evaluations 计入 ledger，生成预算 30,000（本轮阶段未耗尽），不看保留质量。

## 6. 失败与反例
- 真实 OmniDocBench 1,651 页中 49 页有效有序 GT<2，按来源连通分量隔离为 Real-X（453 页/17 组）。
- R006 当前封存结果仅 1,646/1,651 页可读，5 页缺失保留 `L2_UNAVAILABLE`，未静默删页。
- 历史 47011/34322/30577 与当前 46907/34261/30538 存在差异，原因 UNKNOWN，不作修补。
- Chunkr README/COCO 标注下载超时 UNAVAILABLE；外部审计留待可访问时再验证，不用数组顺序冒充 GT。
- 尚无 L3 等价性证明：不为重排顺序重跑 0.9B，也不把 annotation/L2 排序分数写成官方成绩。
- 合成不可辨识 10 对：W0/W1/W2 下证据相同而 GT 不同，不能靠更多几何/类型/视觉残差把它们当算法错误；需要方向或语义额外信息。
- Synthetic-Dev 验证中，初版路线 A/B/D 明显失败，路线 C 在 W0/W1 下退化到 XY-Cut；失败共同点包括顶栏小区域（page_number）与标题垂直重叠时被排到标题之后。
- Synthetic-Holdout 未运行策略质量评价；本阶段没有读取其失败或指标。

## 7. 结论与下一步
1. A 阶段建立了真实角色、R006 对账、L1/L2 固定候选评价、独立几何匹配与 R0/R1/R2/T 基线；接口 trace 明确区分静态可行与运行验证。
2. B 阶段已生成四类合成世界与 10 对不可辨识反例，实际 19,020 次生成尝试、0 失败；逻辑树→GT 一致性、12 类故障、W2 渲染、模板族隔离与预算不退款均由测试覆盖。
3. 下一步进入 C：在固定开发/快速集上从真实失败驱动代码修订，运行审计与回滚账本；在 D 统一冻结前不打开 Synthetic-Holdout 与 Real-Audit 质量。
4. 当前科学决定未定（执行中）；不得写 ACCEPT，不合并、不改 main、不强推、不启动 R012。

**停止声明：** 本阶段结论只覆盖到当前已执行证据；缺失及负结果保留，等待后续阶段和主审。
