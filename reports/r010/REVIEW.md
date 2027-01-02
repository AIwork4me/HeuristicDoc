# R010 · Real-World-Aligned Document Simulator and Heuristic Learning for Regional OCR

状态 COMPLETE


**决策与首屏。** 本稿为 R010 最终累计七节首帖（A–D 全部阶段与一次独立统一审计之后）；工程状态 `COMPLETE`，科学决定 `RESEARCH_HOLD`，flags `SIMULATOR_READY, BOUNDARY_POLICY_HOLD, DISTRIBUTION_HOLD`；replacement status `NOT_AN_OCR_REPLACEMENT`。任务 base `cc78828657b33b29291a8574ed3e51e3d328f45f`，measured（冻结代码）`7578653d90f57aead9437908b445a94c9c576b85`；本报告提交的 head 由发布同步器回读时追加，不在正文自报。最重要的发现是：**合成字体/字形与可逆序列化契约通过，但真实边界推断、真实分布对齐、以及相对原 T/PaddleOCR-VL 的正收益均未通过；不能宣称有效替换。**

- **R009 主要失败是否解决：** 合成缺字（R009 162/240 正例、246/720 行）和真值换行契约（R009 理想行 0/240 Strict EM）在 R010 由验证字体和 Oracle 1 修复：最终保留正例 5,340/5,340 有效、Oracle 1 360/360 + 180/180 Strict EM；但 R009 的真实 OCR 删除/中文损坏与成本问题没有因本轮零新模型研究而解决。
- **实际生成量与分母：** 最终保留合成证据 6,150 次尝试（含基线失败变体 540 次；只数最终合格版本为 5,610 次），正例 5,700、有效正例 5,460、负例 450、入 C5 5,629；最终版本正例有效 5,340/5,340（100%），基线变体仍保留 240 个质量失败。
- **字体/渲染：** 最终保留正例的有效字形墨迹 372,926/372,926（100.00%），字体 cmap 缺失 0、notdef 0、意外截断 0；保留的基线字体失败 240 个未删除。
- **Oracle 1 / Oracle 2：** Oracle 1 是序列化契约，开发+保留 540/540（100%），不是 OCR；Oracle 2（B4-v3 启发式）开发 Strict EM 0.5278、保留 0.5333，边界准确率 0.6042/0.5972，接受率 1.000/1.000，且 2 组视觉相同但逻辑合法的歧义未区分、LITERAL_HYPHEN 开发 0/72 被误分为续行。
- **G0→G*：** 预注册顺序选 G*=G2；开发 mean core TV 0.5839→0.2693，max joint TV 0.9086→0.7610，但未达 mean≤0.10 / 单特征≤0.20 / 联合≤0.25（支持缺失 1）；Real-Audit 上 G0→G2 mean TV 0.5719→0.2973，max joint TV 0.9194→0.8288。
- **Agent 修改记录：** 实际反馈修订 5 次（G 2、B 2、P 1；上限 2/2/2），另有 13 次工程修复单列；G1/G2 降低了分布 TV，B4-v3 将 EM 从 B4-v2 的 0.2444 提升到 0.5278，P2 将无效时间避免从 P1 的 8.64% 提升到 48.18%。
- **新门控提前避免的无效小模型计算：** Real-Fit P2 拒绝 441/821（53.71%），原最终拒绝的已计 RM 时间避免 33,602/69,746 ms（48.18%）；Real-Audit P2 拒绝 196/434（45.16%），时间避免 14,738/42,371 ms（34.78%）。
- **正确接管保留与费用：** Real-Fit P2 保留原正确接管 9/9、retained fixed 3/3、新门控造成 U 丢失 0；Real-Audit P2 2/2、retained fixed 1/1、U 丢失 0。新增 CPU G：Real-Fit 2594.31 ms，Real-Audit 1683.82 ms；75% Incremental：Real-Fit 31,581 ms、Real-Audit 13,315 ms。
- **Partial Margin / PaddleOCR-VL：** 75% 情景 New Partial Margin 为 Real-Fit -40,974 ms、Real-Audit -30,839 ms；它们相对原 RM 的增量不等于相对 T/PaddleOCR-VL 的正收益；完整 Net Saving=null，且无新模型调用、训练、GPU/NPU、外部云或官方评分（全部 0）。
- **下一轮与未测：** 模型重验条件（两项冻结 gate 均过且证据完整）=是；唯一优先方向见 §7。官方整页成绩、真实小模型端到端加速和完整 Net Saving 为 UNKNOWN/null。

## 1. 版本与范围
| 项 | 实测记录 |
|---|---|
| 父版本 / 任务 base / 代码 measured / 报告 head | R009 最终父提交 6e83b3916c2e0071d2bd6ce94bc49fbfc3a3ed2a；任务 base cc78828657b33b29291a8574ed3e51e3d328f45f；代码 measured（冻结提交）7578653d90f57aead9437908b445a94c9c576b85；实验报告 head 由同步器回读时追加。 |
| 任务状态 / 科学决定 / flags | COMPLETE / RESEARCH_HOLD / SIMULATOR_READY, BOUNDARY_POLICY_HOLD, DISTRIBUTION_HOLD；replacement_status=NOT_AN_OCR_REPLACEMENT |
| 数据版本、split、冻结摘要 | R008 C5 + R009 历史只读 + R010 Z+Adapt；N=1,255、Q=566、来源=226；Real-Fit 821 槽/158 源、Real-Audit 434 槽/68 源；seed=20270102；Real-Fit 来源占比 69.91%；manifest SHA 5ff077fc279e7b8f8c05f2db5b43c11b008510ca4dc2b3e772b751be0d53fdd0；冻结版本 R010-A-D-unified-freeze-v1、seed/口径见 results.json。 |
| Real-Audit 限定语 | Previously exposed data with a newly locked internal audit split；分桶和模型可见性约束见 §3.13、§4 与限制。 |
| 环境 | Windows-10-10.0.26300-SP0；CPU Intel64 Family 6 Model 183 Stepping 1, GenuineIntel；逻辑处理器 24；Python 3.11.18；依赖 {'Pillow': '12.1.0', 'fontTools': '4.69.1', 'numpy': '2.3.5', 'opencv-python': '4.10.0', 'psutil': '7.2.2', 'scipy': '1.17.1'}；电源方案 平衡（GUID 381b4222-f694-41f0-9685-ff5bb260df2e）；单进程单线程 single-process single-thread worker; OMP/OPENBLAS/MKL/NUMEXPR_NUM_THREADS=1；GPU/NPU 推理=0。 |
| 预算与实际调用 | 新模型推理=0、训练=0、GPU=0、NPU=0、外部云模型=0、官方评分=0；合成生成尝试 6,150；CPU 成本按 D 实测，不覆盖历史耗时。 |
| 证据等级与保留组访问记录 | 合成/历史离线回放/反事实/真实 CPU 计时/官方分数：官方分数=0，全部 D 结果=offline counterfactual；冻结回执 UTC=2027-01-02T06:40:43.803835+00:00，审计开始 UTC=2027-01-02T06:40:49.947039+00:00、结束 UTC=2027-01-02T06:42:37.741078+00:00；最终审计 resume=False，一次性揭示（无重复）=True。 |

**阶段 commits（真实 Git SHA，不把最后报告提交当成所有阶段 measured SHA）。**

| 角色 | 说明 | 完整 SHA |
|---|---|---|
| task_dispatch | R010 task base (docs/r010) | cc78828657b33b29291a8574ed3e51e3d328f45f |
| A_initial | A simulator foundation initial validated implementation | 6ea6eee113191760c02f3822daf5668d42b9e731 |
| B_initial | B reversible assembly and Oracle 1 initial implementation | 72fb2c8a1604bf09a7858a5c2354649beb654c4c |
| B_v2 | B4 v2 paragraph spacing revision | f6799994111ea7cb1ece1d77e83bc72374afb6e5 |
| B_v3 | B4 v3 paragraph threshold revision (B*) | 755be648d56cdf9c3485b8ffef332d768955c368 |
| C_G0 | C shared features, Real-Fit profile and G0 | 6ec64d3091b77987ee81fa9948bafda50d657f52 |
| C_G1 | C G1 conditional geometry revision | ac5b9795e90797088eee15649fbfaf874b48e30b |
| C_G2 | C G2 tone contrast revision (G*) | ecca2b3c222de809fc07c83f9425a1a3b66ba773 |
| D_P1 | D P1 isolated cheap-geometry gate | 7210c82ee595d77c8dfbf9c7a6621b1fca60c916 |
| D_P2 | D P2 enhanced visual gate (P*) | 05043523a87233e237a76f23abd7c02b6de95c50 |
| D_guards_tests | D/E freeze guards and tests | f9f5da2804fd91c3ecbe81f825ab64f09227cf00 |
| A_B_revalidation | A/B evidence recomputed after gray overflow repair | 06a8096915d4fb86b971c5776b03c3d63c8581ca |
| code_freeze_and_independent_audit | A-D unified freeze code and one-time independent audit | 7578653d90f57aead9437908b445a94c9c576b85 |

代码冻结与独立审计入口的实测指纹为 `95479f9a05e22a5903db31f039784227c47e238c90d3d9f34f34b46546508ec1`（版本摘要），冻结回执 SHA-256 为 `a9f7b108f392442a2f224af80d7ef283696a28bdecf7f5ea7e7015d6a20f6e42`；输入哈希共 54 项，完整值在 results.json.freeze.input_hashes。所有阶段先提交实现、记录真实 measured SHA，再运行并封存；报告提交只改 reports/r010。

## 2. 上轮意见处理
| 问题 | R009 根因/事实 | R010 改动与测试 | 证据 | 是否解决 | 剩余限制 |
|---|---|---|---|---|---|
| R009 合成缺字 | R009 字体/字形审计：162/240 正例、246/720 行含缺字；R010 基线字体失败 240。 | R010-A 字体族验证、cmap/notdef/方框/空白/截断/画布检查；正例 ink/字形可见性与序列化绑定。最终保留正例 372926/372926 有效字形墨迹，字体覆盖 5340/5340；基线失败保留。 | 最终正例有效/总正例=5340/5340；cmap_missing=0。 | 部分解决（合成契约）；真实 OCR 缺字未重测 | R009 缺字是真实模型侧历史事实，R010 不新跑模型。 |
| R009 真值换行 | R009 理想逐行输入 Strict EM=0/240；封存 S2 接受正例 88、接受负例 7。 | R010-B 定义 7 类边界与可逆序列化；Oracle 1 只给序列化正确性；B0–B4 在相同新开发正例比较，保留 B4 v2 负结果。 | Oracle 1 dev 360/360、holdout 180/180；B4-v3 dev EM=0.5278。 | 是（序列化 Oracle）；否（自主行界策略） | B4 的接受内 EM 不能替代全体 EM；本轮保留 BOUNDARY_POLICY_HOLD。 |
| R009 开发/保留混杂 | R009 历史报告承认保留组提前曝光、V* 独立冻结证据缺失、证据限制未修复。 | R010 先冻结真实来源划分再拟合；只用 Real-Fit 选择 G*/B*/P*；Real-Audit 一次性由独立审计脚本打开。 | 总 1255 槽/566 Q/226 源；Real-Fit 来源 158、Real-Audit 68；源占比 69.91%；重复槽位按连通分量不跨组。 | 是（新划分/新审计） | Real-Audit 不是全新外测；原 split lock 的旧 source_code_sha 来自未提交草稿，提交代码复现 1255 个槽位归属完全一致，详见 split_reproduction.json。 |
| R009 历史硬编码报告 | 旧 renderer/正文存在多处手工数值、日期和状态，产生了 100%/6.805% 冲突。 | R010 单个 build_aggregate 同时生成 results.json 与 REVIEW.md；产物、七节标题、状态/计划、SHA 和关键数值均做自动检查。 | 测试回执通过=True；报告检查见 results.json.publication_checks。 | 是（本轮报告） | 旧 R009 报告与历史证据未改。 |
| R009 历史调用账本 | R009 封存新模型调用 0/官方评分 0，但保留组、V* 独立冻结证据与 B1 调试调用有未解决限制。 | R010 新增模型推理/训练/GPU/NPU/外部云/官方评分全为 0；preflight 禁止模型模块，审计重算新调用计数；离线回放不加载模型。 | new_model_calls=0、official=0；所有阶段测试通过=True。 | 是（R010 预算）；R009 历史限制保留 | 不做模型冒烟、不借用 R009 未用预算。 |
| R009 删除错误 | R009 P1 字符对齐删除=8178、替换=1911、插入=7；归因边界：Crop-versus-model attribution of individual deletions and a theoretical CTC length cap cannot be separated from the saved evidence. | R010 没有新 OCR；新增合成字形/画布验证与 B4 组装，但不把真实 OCR 删除归因重写成已解决。 | P1 事实/可能/证实/未知分层已从 R009 封存结果读取；R010 新 OCR 调用=0。 | 未解决（超出 R010 无模型能力） | 只能提供可验证 Simulator 与前置过滤，不声称修复 PaddleOCR-VL 删除。 |
| 中文损坏 | R009 P2：中文净损失 24、占净损失 88.89%；中文毛丢失 27、修复 3。 | R010 无真实 OCR 新推理；C/D 只做图像分布、边界序列化与离线前置过滤。B4 的英文连字符/中文连接失败作为负结果保留。 | B 开发 HYPHEN_RECOVERY=0.500；中文直接 CONCAT 行在 B4-v3 仍有误分；没有中文真实 OCR 新结果。 | 未解决（本轮无新 OCR） | 不得把合成分布或空白控制视为真实中文损坏修复。 |
| CPU 经济性 | R009 P4 42 个情景全部为反事实；拒绝项历史成本占比 86.51%，零过滤要求加速 7.562×。 | R010-D 真实计时 P1/P2 隔离 worker（单进程单线程、预热/5 repeats、中位墙钟、per-region P95/P99、RSS、失败数）；成本公式按 50/75/100% 并报告相对 T。 | Real-Fit P2 G=2594.31 ms；75% Incremental=31581.27 ms；New Partial Margin=-40974.32 ms。 | 部分（真实 CPU 已测；相对 T 未正收益） | 完整 Net Saving=null；G 与历史 W_i 不冒充实际加速。 |
| 历史曝光与泄漏风险 | R009 历史保留组提前曝光、V* 独立冻结证据缺失与调用账本限制未修复，作为历史失败保留。 | R010 使用仓库外只读冻结回执、白名单 worker、GT/教师/历史时间/顺序负控；Real-Audit 只在冻结后一次性打开；split 以来源/重复像素/页面连通分量划分。 | Real-Audit 范围=434 槽/68 源；新模型调用=0；冻结时间早于审计；Real-Audit 来源占比 30.09%。 | 受限接受（新分层可审计；旧限制保留） | Real-Audit 是先前已暴露数据上新锁的内部审计，不是完全未见外测。 |

### 2.1 统一 Policy Revision Ledger

反馈修订计数：G=2、B=2、P=1，合计 5；上限 G/B/P=2/2/2；工程修复单列 13 次（不计入策略反馈修订）。G1/G2 与 B4-v2/v3 分别属于真实开发分布反馈和合成开发反馈；P1→P2 为 Real-Fit 真实开发回放反馈。完整 40 位 SHA 与字段在 results.json.revisions。

- **B4-v1**（stage=B, B4 heuristic v1, parent=B3） 反馈来源=initial implementation; no earlier B4 feedback revision @ 2027-01-02T05:49:44+00:00； 看到失败=legacy heuristics miss visible-boundary semantics；假设=Use terminal punctuation, hyphen and list markers to infer HARD/soft/continuation boundaries while keeping one-pass CPU logic.； 反例=B3 kept all SOFT_WRAP as direct concat; 80/360 strict EM before B4.； 代码=6ea6eee11319→72fb2c8a1604； 输入manifest=f9019cb5e85c； 输出before=null、after=ae26ad7be8e6； correct 80→128、fixed=72、new_damage=24； cost 0.0007→0.0027；adopted=True；Intermediate B4 version; improved over B3 (128/360) but introduced 24 new strict-EM damages. Superseded by v2/v3.
- **B4-v2**（stage=B, B4 heuristic v2: paragraph spacing at 0.75 x median line height, parent=B4-v1） 反馈来源=synthetic Balanced Challenge dev, 360 valid positives @ 2027-01-02T05:50:57.230846+00:00； 看到失败=all 84 true PARAGRAPH_BREAK boundaries were missed by v1；假设=If the visible vertical gap exceeds 0.75 x median line height, infer PARAGRAPH_BREAK before length/punctuation rules.； 反例=Synthetic dev sample challenge-dev-pos-0014: visible gap ratio 0.902, true CONCAT; v2 emits PARAGRAPH_BREAK while v3 would fall through (v3 still emits wrong SOFT_WRAP).； 代码=cd7a1073fc0d→f6799994111e； 输入manifest=f9019cb5e85c； 输出before=ae26ad7be8e6、after=88525699c77c； correct 128→88、fixed=29、new_damage=69； cost 0.0027→0.0044；adopted=False；Rejected: paragraph threshold 0.75 over-triggers; strict EM fell 128->88 (net -40), new damage 69.
- **B4-v3**（stage=B, B4 heuristic v3: paragraph spacing at 1.30 x median line height, parent=B4-v2） 反馈来源=synthetic Balanced Challenge dev, 360 valid positives @ 2027-01-02T05:51:16.598997+00:00； 看到失败=v2 paragraph threshold 0.75 misclassified 277 non-paragraph gaps as PARAGRAPH_BREAK；假设=Raise only the paragraph gap threshold to 1.30 x median line height; keep all other boundary mechanisms fixed.； 反例=Synthetic dev samples with true SOFT_WRAP and gap ratio 0.90-1.10 were turned into PARAGRAPH_BREAK by v2; v3 keeps them non-paragraph.； 代码=f6799994111e→755be648d56c； 输入manifest=f9019cb5e85c； 输出before=88525699c77c、after=78ce511c1326； correct 88→190、fixed=108、new_damage=6； cost 0.0044→0.0031；adopted=True；Adopted as B*: strict EM 88->190, net +102; relative to v1 fixed 64, damaged 2. Boundary accuracy 0.6042.
- **G0**（stage=C, G0 uncalibrated natural generator, parent=None） 反馈来源=initial implementation from A capabilities; no Real-Fit feedback @ 2027-01-02T05:52:45+00:00； 看到失败=initial baseline only；假设=A fixed 900x360 canvas, 26 px font and pure black/white is an informative uncalibrated starting point.； 反例=初始版本无更早反馈； 代码=755be648d56c→6ec64d3091b7； 输入manifest=fa80ce858043； 输出before=null、after=d7a53eaec952； correct None→1、fixed=0、new_damage=0； cost null→27482.8069；adopted=True；Retained as G0 baseline; only 1/12 core features met the single-feature TV<=0.20 threshold.
- **G1**（stage=C, G1 Real-Fit conditional geometry and typography, parent=G0） 反馈来源=Real-Fit aggregate distribution (N=821), no Real-Audit @ 2027-01-02T05:54:44.867446+00:00； 看到失败=G0 geometry and whitespace were far from Real-Fit (width/height/aspect/whitespace TV about 0.80)；假设=Sample one empirical Real-Fit conditional width/height/effective-height row by line band and derive typography/line spacing from it; keep the content plan, templates and random streams fixed.； 反例=G0 always rendered 900x360, independent of the plan; Real-Fit crops are mostly far smaller and have non-zero whitespace. G0 height/width/lr/tb TV 0.7978-0.8002.； 代码=d971e2a004f1→ac5b9795e907； 输入manifest=fa80ce858043； 输出before=d7a53eaec952、after=431bb6b441d3； correct 1→5、fixed=4、new_damage=0； cost 27482.8069→24139.6912；adopted=True；Adopted as intermediate: mean core TV 0.5839->0.3333; 4 features crossed the <=0.20 gate, none crossed back. Still 7 features fail; not G*.
- **G2**（stage=C, G2 Real-Fit tone contrast calibration, parent=G1） 反馈来源=Real-Fit aggregate distribution (N=821), no Real-Audit @ 2027-01-02T05:58:24.829997+00:00； 看到失败=G1 contrast TV 0.8002; rendered text was always near-black against white；假设=Draw a contrast target from the empirical Real-Fit contrast quantiles in an independent tone stream, map it to a white background and foreground gray, and leave G1 geometry untouched.； 反例=G1 contrast distribution is concentrated at near-black/white while Real-Fit p5=0.8353; contrast TV 0.8002.； 代码=de75719744d4→ecca2b3c222d； 输入manifest=fa80ce858043； 输出before=431bb6b441d3、after=b32d7d4e8ca1； correct 5→6、fixed=1、new_damage=0； cost 24139.6912→24055.1998；adopted=True；Selected G*: mean core TV 0.3333->0.2693, contrast TV 0.8002->0.0326, support missing 4->1; pre-registered thresholds still fail (DISTRIBUTION_HOLD).
- **P1**（stage=D, P1-v1 cheap geometry gate, parent=P0 Always Pass） 反馈来源=initial implementation from R009 invalid-cost evidence; no earlier R010 gate feedback @ 2027-01-02T06:07:11+00:00； 看到失败=R009 showed invalid RM regions dominate cost；假设=Reject/accept from cheap pre-inference geometry only (edge clipping, contrast, width/height/aspect, line gap, ink ratio); no labels, time or confidence.； 反例=初始版本无更早反馈； 代码=ca544f5fe00a→7210c82ee595； 输入manifest=0c3ca6561fea； 输出before=null、after=79ee9e9ad402； correct 108→109、fixed=1、new_damage=0； cost 0.0000→1388.3038；adopted=False；Intermediate gate only: not selected as P* because invalid-cost avoidance 8.64% < 25%; its geometry rules remain inside P2.
- **P2**（stage=D, P2-v1-enhanced-visual gate, parent=P1-v1 cheap geometry） 反馈来源=Real-Fit offline counterfactual replay of sealed R009 V0 @ 2027-01-02T06:07:58.760415+00:00； 看到失败=P1 rejected only 163/821 slots and avoided 8.64% of originally invalid RM time; many high-background-nonuniformity regions still passed；假设=Add one pre-inference pixel mechanism: reject when background_nonuniformity > 0.025, after the P1 checks; keep all other gates fixed.； 反例=P1 pass set still includes visibly non-uniform-background regions that the original RM rejects; P1 invalid-cost avoidance 8.6429% vs P2 48.1779%.； 代码=1c3085bf57f9→05043523a872； 输入manifest=0c3ca6561fea； 输出before=79ee9e9ad402、after=7b2dffc0c322； correct 109→109、fixed=0、new_damage=0； cost 1388.3038→2594.3092；adopted=True；Selected P*: all eight Real-Fit quality/cost checks pass; early rejects 441/821, invalid time avoided 48.18%, retained U 9/9, fixed 3/3, incremental75 +31,581.27 ms; New Partial Margin remains -40,974.32 ms vs T.

**工程修复（不是策略反馈修订；保留原失败，不占用 2/2/2 上限）。**

- `d9254c26e71425a7ac5e6c755508c2aa1d42d815` [B] R009 replication：non-C5 prediction rows misaligned the sealed legacy join；处理=join only the target C5/positive rows before replicate。
- `cd7a1073fc0dad6e73f01f78be7ba6d2b314385c` [B] challenge generator：soft-wrap coverage was missing from the challenge generator；处理=include SOFT_WRAP cases in the generated dev/holdout mix。
- `2b5fe7f5464148202d263867de1a0d4a4b34b34c` [C] Pillow/lazy plugin init and joint test fixture：Pillow lazy initialization and a joint test fixture were unstable；处理=stabilize plugin initialization and construct a controlled joint distribution fixture。
- `d971e2a004f1fe32c02b0d7c248261641375e011` [C] real-to-real baseline：baseline joined language Q rows before filtering to comparable rows；处理=restrict the real-to-real distribution comparison before the language Q join。
- `75666a1b4835a56951946a82061098c6cea96fd4` [C] G1 implementation：width, height and effective height were sampled independently and created impossible font/box pairs；处理=sample one empirical Real-Fit conditional row and derive typography from it。
- `ffa7aaf9ee922a19fa7e4556589d46b0411b49c5` [C] natural renderer：fixed-height natural boxes did not shrink font deterministically；处理=apply an explicit deterministic shrink loop for fixed-height boxes。
- `50c5aac25602150b77a3d271f4c64f2455f50646` [C] glyph validation：inward pixel rounding rejected borderline glyph boxes；处理=use outward pixel rounding for glyph/slot box containment。
- `de75719744d45545df83b9daa289d04a14cc1111` [C] natural renderer：48 G1 positives had line/glyph boxes outside their planned boxes (valid 1152/1200)；处理=expand fixed natural boxes minimally when the planned text cannot fit。
- `06a8096915d4fb86b971c5776b03c3d63c8581ca` [C] feature/validation gray conversion：only the first RGB channel was promoted to uint16, overflowing the other channels；处理=promote all channels before RGB->grayscale arithmetic; recompute affected A/C evidence。
- `e170b50182b2a3ac292b63b0b6309ca8d8021b5d` [C] G2 implementation：tone mapping used an arbitrary contrast clamp and could not realize Real-Fit tone values；处理=use a white background and a Real-Fit quantile-derived foreground; remove the arbitrary clamp。
- `ca544f5fe00a7ff8b3c1ff73b522c5bbcc13ce20` [C] G2 implementation：a stale 0.40 contrast cap still blocked most Real-Fit tone targets；处理=remove the stale clamp so G2 can realize the full Real-Fit contrast range。
- `3c7e163b0418da7cdbf41c53ebe4534dd0061544` [D] policy metric：quality counts are nested under counts; KeyError correct_accept；处理=read counts["correct"] for U。
- `1c3085bf57f914f67e6a0f861837048230d702bb` [D] isolated worker：worker cwd made image_file paths fail and RSS read 0；处理=run the worker with cwd=images and read RSS with psutil。

**治理/证据基础设施提交（非策略修订）：** `f9f5da2804fd91c3ecbe81f825ab64f09227cf00` freeze/reveal governance and D/E tests。

## 3. 配对结果
### 3.1 数据生成与分母

| 数据集 | 尝试 | 生成 | 正例 | 有效正例 | 负例 | 质量失败 | 生成失败 | 入 C5 | 非 C5 |
|---|---|---|---|---|---|---|---|---|---|
| Balanced Challenge dev · baseline（保留失败变体） | 540 | 540 | 360 | 120 | 180 | 240 | 0 | 350 | 190 |
| Balanced Challenge dev · validated | 540 | 540 | 360 | 360 | 180 | 0 | 0 | 480 | 60 |
| Balanced Challenge holdout · validated | 270 | 270 | 180 | 180 | 90 | 0 | 0 | 239 | 31 |
| Natural Distribution dev · G0 | 1,200 | 1,200 | 1200 | 1200 | 0 | 0 | 0 | 1,130 | 70 |
| Natural Distribution dev · G1 | 1,200 | 1,200 | 1200 | 1200 | 0 | 0 | 0 | 1,169 | 31 |
| Natural Distribution dev · G2 / G* | 1,200 | 1,200 | 1200 | 1200 | 0 | 0 | 0 | 1,169 | 31 |
| Natural Distribution holdout · G0 | 600 | 600 | 600 | 600 | 0 | 0 | 0 | 531 | 69 |
| Natural Distribution holdout · G2 / G* | 600 | 600 | 600 | 600 | 0 | 0 | 0 | 561 | 39 |

最终保留合成证据共 6,150 次生成尝试/6,150 张图像，其中最终合格版本 5,610 次、基线失败变体 540 次；最终合格版本正例有效 5,340/5,340，质量失败 0、生成失败 0；全部证据（含基线）正例有效 5,460/5,700，负例 450（均按构造隔离，不计作 OCR 正例）。
Balanced Challenge dev 为 360 正例（3 语言×3 行数×[40]）+180 负例（6 类×[30]）；保留组为 180 正例（每格 [20]）+90 负例（每类 [15]）；9 个语言×行数格与 6 个负类完整保留。
Natural screen 分桶（含 C5/其他/失败外桶）：G0 {'OTHER': 70, 'C5': 1130}；G1 {'C5': 1169, 'C1': 9, 'C2': 19, 'OTHER': 3}；G2 / G* {'C5': 1169, 'C1': 9, 'C2': 19, 'OTHER': 3}；G0 {'C5': 531, 'OTHER': 69}；G2 / G* {'C5': 561, 'OTHER': 35, 'C2': 3, 'C1': 1}。失败与拒绝均按原样保留，不将质量失败样本从分母删除。

### 3.2 字体覆盖与可见墨迹

| 数据集 | 正例有效 | 字形墨迹/预期字形 | 字形覆盖率 | 字体 cmap 覆盖 | 可见样本 | 画布内行框 | 意外截断 | cmap 缺失字符次数 | notdef 次数 |
|---|---|---|---|---|---|---|---|---|---|
| Balanced Challenge dev · baseline（保留失败变体） | 120/360 | 19691/19691 | 100.00% | 120/360 | 360/360 | 360/360 | 0 | 6257 | 0 |
| Balanced Challenge dev · validated | 360/360 | 19667/19667 | 100.00% | 360/360 | 360/360 | 360/360 | 0 | 0 | 0 |
| Balanced Challenge holdout · validated | 180/180 | 9755/9755 | 100.00% | 180/180 | 180/180 | 180/180 | 0 | 0 | 0 |
| Natural Distribution dev · G0 | 1200/1200 | 85836/85836 | 100.00% | 1200/1200 | 1200/1200 | 1200/1200 | 0 | 0 | 0 |
| Natural Distribution dev · G1 | 1200/1200 | 85836/85836 | 100.00% | 1200/1200 | 1200/1200 | 1200/1200 | 0 | 0 | 0 |
| Natural Distribution dev · G2 / G* | 1200/1200 | 85836/85836 | 100.00% | 1200/1200 | 1200/1200 | 1200/1200 | 0 | 0 | 0 |
| Natural Distribution holdout · G0 | 600/600 | 42998/42998 | 100.00% | 600/600 | 600/600 | 600/600 | 0 | 0 | 0 |
| Natural Distribution holdout · G2 / G* | 600/600 | 42998/42998 | 100.00% | 600/600 | 600/600 | 600/600 | 0 | 0 | 0 |

开发正例字族=['Arial', 'MicrosoftYaHei']，保留正例字族=['SimSun', 'TimesNewRoman']；字体只在 Windows 本机用于渲染，字体文件未上传。验证不是只数墨迹：先用 fontTools cmap/notdef/空字形检查，再用渲染后墨迹可见性、行/字形框在画布内、意外截断和 GT 严格序列化判定；最终正例的字体、字形、画布和序列化契约全部通过。最终保留正例有效 5340/5340。

**保留的工程失败样本（非策略反馈修订，未从分母静默删除）：**

- E01 [A/baseline] attempts=540，valid=120，质量失败=240；Arial fallback for zh/mixed left 240/360 positives failing font coverage; 6257 cmap-missing character occurrences. 处理：Validated variant uses MicrosoftYaHei/Arial and passes 360/360.
- E02 [C/G1 implementation before render fixes] attempts=1200，valid=None，质量失败=592，入 C5=856；Initial G1 implementation had 592 positive quality failures; log retained (truncated at 4000 characters by CLI print). 处理：G1 layout conditional-row, font shrink, rounding and box-expansion repairs are listed in the ledger.
- E03 [C/G1 after outward rounding] attempts=1200，valid=None，质量失败=48，入 C5=1161；48 positives still had line/glyph boxes outside the planned box; 43 also failed intended glyph visibility. 处理：Expand fixed natural boxes minimally; final G1 reaches 1200/1200 valid.
- E04 [C/G2 first implementation] attempts=1200，valid=1197，质量失败=3；First G2 layout had 3 positive quality failures after the gray fix. 处理：G2 implementation repaired; final G2 reaches 1200/1200 valid with 1169 entered C5.

### 3.3 逻辑文本与视觉行

| 边界类型 | 序列化语义 |
|---|---|
| CONCAT | 直接连接，不插入任何字符 |
| SPACE | 连接一个 ASCII 空格 |
| SOFT_WRAP | 只表示视觉换行，不增加字符 |
| HARD_BREAK | 插入一个 `\n` |
| PARAGRAPH_BREAK | 插入段落换行（两个 `\n`） |
| HYPHEN_CONTINUATION | 去掉左行末尾连接符后连接 |
| LITERAL_HYPHEN | 保留左行真实连接符 |

GT 的 `logical_text` 保留大小写、标点、空白和换行；评价先按 `quality.py` 做 CRLF→LF、Unicode NFC，再按严格 Unicode 字符计算 Levenshtein/Strict EM，不使用空白归一化替代主指标。Oracle 1 在开发与保留有效正例上分别严格恢复 360/360 与 180/180。
视觉相同但逻辑合法的歧义共 2 组；例如：视觉行 ['The real-', 'time result is stable.'] 既可为 `The real-time result is stable.` 又可为 `The realtime result is stable.`；视觉行 ['The informa-', 'tion is complete.'] 既可为 `The informa-tion is complete.` 又可为 `The information is complete.`。B4 对正例全部 ACCEPT，不能据此区分语义；正确行为需要额外词法/注释或拒绝。

### 3.4 Balanced Challenge Set

开发/保留均按 3 语言×3 行数和 6 个视觉负类报告；B0–B4/B* 使用同一有效正例分母。下表同时给出全体 EM、接受内 EM、接受率、边界与 CER；拒绝/失败不计为正确。

**开发集 (n=360 valid positives)**

| 版本 | n | 全体 Strict EM | 接受内 EM | 接受率 | Boundary Accuracy | Hard P/R | Soft Wrap | Hyphen Recovery | CER | CPU 均值 ms/区域 |
|---|---|---|---|---|---|---|---|---|---|---|
| B0 | 360 | 0.2222 | 0.2222 | 1.000 | 0.1333 | null/0.000 | 0.000 | 0.000 | 0.02603 | 0.0007 |
| B1 | 360 | 0.0333 | 0.0333 | 1.000 | 0.2833 | 1.000/1.000 | 0.000 | 0.000 | 0.02603 | 0.0003 |
| B2 | 360 | 0.2667 | 0.2667 | 1.000 | 0.1000 | null/0.000 | 0.000 | 0.000 | 0.02603 | 0.0003 |
| B3 | 360 | 0.2222 | 0.2222 | 1.000 | 0.1333 | null/0.000 | 0.667 | 0.000 | 0.02603 | 0.0007 |
| B4-v1 | 360 | 0.3556 | 0.3556 | 1.000 | 0.5167 | 1.000/1.000 | 0.667 | 0.500 | 0.01328 | 0.0027 |
| B4-v2 | 360 | 0.2444 | 0.2444 | 1.000 | 0.3597 | 1.000/0.314 | 0.319 | 0.500 | 0.02705 | 0.0044 |
| B4-v3 | 360 | 0.5278 | 0.5278 | 1.000 | 0.6042 | 1.000/0.951 | 0.667 | 0.500 | 0.01147 | 0.0031 |

**保留组 (n=180 valid positives)**

| 版本 | n | 全体 Strict EM | 接受内 EM | 接受率 | Boundary Accuracy | Hard P/R | Soft Wrap | Hyphen Recovery | CER | CPU 均值 ms/区域 |
|---|---|---|---|---|---|---|---|---|---|---|
| B0 | 180 | 0.2222 | 0.2222 | 1.000 | 0.1333 | null/0.000 | 0.000 | 0.000 | 0.02627 | 0.0007 |
| B1 | 180 | 0.0333 | 0.0333 | 1.000 | 0.2833 | 1.000/1.000 | 0.000 | 0.000 | 0.02627 | 0.0003 |
| B2 | 180 | 0.2667 | 0.2667 | 1.000 | 0.1000 | null/0.000 | 0.000 | 0.000 | 0.02627 | 0.0003 |
| B3 | 180 | 0.2222 | 0.2222 | 1.000 | 0.1333 | null/0.000 | 0.667 | 0.000 | 0.02627 | 0.0006 |
| B4-v1 | 180 | 0.3556 | 0.3556 | 1.000 | 0.5167 | 1.000/1.000 | 0.667 | 0.500 | 0.01340 | 0.0033 |
| B4-v2 | 180 | 0.1389 | 0.1389 | 1.000 | 0.2556 | 1.000/0.059 | 0.056 | 0.500 | 0.03458 | 0.0033 |
| B4-v3 | 180 | 0.5333 | 0.5333 | 1.000 | 0.5972 | 1.000/0.951 | 0.667 | 0.500 | 0.01322 | 0.0030 |

修复/新增损坏（同一分母）：dev v1→v2 {'correct_after': 88, 'correct_before': 128, 'fixed': 29, 'net': -40, 'new_damage': 69}；v2→v3 {'correct_after': 190, 'correct_before': 88, 'fixed': 108, 'net': 102, 'new_damage': 6}；dev v1→v3 {'fixed': 64, 'new_damage': 2, 'correct_before': 128, 'correct_after': 190}；holdout v1→v2 {'correct_after': 25, 'correct_before': 64, 'fixed': 9, 'net': -39, 'new_damage': 48}；holdout v2→v3 {'correct_after': 96, 'correct_before': 25, 'fixed': 74, 'net': 71, 'new_damage': 3}；holdout v1→v3 {'fixed': 32, 'new_damage': 0, 'correct_before': 64, 'correct_after': 96}。B* = B4-v3：dev 接受率 1.0、接受内 EM 0.5277777777777778、全体有效正确率 0.5277777777777778；holdout 分别为 1.0/0.5333333333333333/0.5333333333333333。接受内与全体值相同，未用拒绝抬高接受内指标。

**B4-v3 开发混淆矩阵（行=真值，列=预测；n=360）**

| 真值 \ 预测 | CONCAT | SPACE | SOFT_WRAP | HARD_BREAK | PARAGRAPH_BREAK | HYPHEN_CONTINUATION | LITERAL_HYPHEN |
|---|---|---|---|---|---|---|---|
| CONCAT | 0 | 16 | 48 | 0 | 8 | 0 | 0 |
| SPACE | 0 | 45 | 56 | 37 | 6 | 0 | 0 |
| SOFT_WRAP | 0 | 16 | 48 | 0 | 8 | 0 | 0 |
| HARD_BREAK | 0 | 0 | 0 | 194 | 10 | 0 | 0 |
| PARAGRAPH_BREAK | 0 | 0 | 0 | 8 | 76 | 0 | 0 |
| HYPHEN_CONTINUATION | 0 | 0 | 0 | 0 | 0 | 72 | 0 |
| LITERAL_HYPHEN | 0 | 0 | 0 | 0 | 0 | 72 | 0 |

**B4-v3 保留混淆矩阵（行=真值，列=预测；n=180）**

| 真值 \ 预测 | CONCAT | SPACE | SOFT_WRAP | HARD_BREAK | PARAGRAPH_BREAK | HYPHEN_CONTINUATION | LITERAL_HYPHEN |
|---|---|---|---|---|---|---|---|
| CONCAT | 0 | 2 | 24 | 0 | 10 | 0 | 0 |
| SPACE | 0 | 19 | 28 | 17 | 8 | 0 | 0 |
| SOFT_WRAP | 0 | 3 | 24 | 0 | 9 | 0 | 0 |
| HARD_BREAK | 0 | 0 | 0 | 97 | 5 | 0 | 0 |
| PARAGRAPH_BREAK | 0 | 0 | 0 | 3 | 39 | 0 | 0 |
| HYPHEN_CONTINUATION | 0 | 0 | 0 | 0 | 0 | 36 | 0 |
| LITERAL_HYPHEN | 0 | 0 | 0 | 0 | 0 | 36 | 0 |

**B4-v3 分桶：语言×行数（开发 + 保留）**

| 语言:行数 | dev n | dev Strict EM | dev boundary | dev CER | holdout n | holdout Strict EM | holdout boundary | holdout CER |
|---|---|---|---|---|---|---|---|---|
| en:2 | 40 | 0.4000 | 0.4000 | 0.01067 | 20 | 0.4000 | 0.4000 | 0.01229 |
| en:3 | 40 | 0.5000 | 0.6125 | 0.01023 | 20 | 0.5500 | 0.6000 | 0.01305 |
| en:4 | 40 | 0.3750 | 0.6000 | 0.01250 | 20 | 0.3000 | 0.5333 | 0.01822 |
| mixed:2 | 40 | 0.6000 | 0.5000 | 0.01262 | 20 | 0.6000 | 0.5000 | 0.01278 |
| mixed:3 | 40 | 0.5750 | 0.5875 | 0.01272 | 20 | 0.6000 | 0.6000 | 0.01249 |
| mixed:4 | 40 | 0.5500 | 0.6750 | 0.01024 | 20 | 0.6000 | 0.7000 | 0.00910 |
| zh:2 | 40 | 0.6000 | 0.5000 | 0.01294 | 20 | 0.6000 | 0.5000 | 0.01309 |
| zh:3 | 40 | 0.6000 | 0.6000 | 0.01249 | 20 | 0.6000 | 0.6000 | 0.01233 |
| zh:4 | 40 | 0.5500 | 0.6833 | 0.01016 | 20 | 0.5500 | 0.6833 | 0.01036 |

B4-v3 dev Hard P/R=1.000/0.951，Soft Wrap Accuracy=0.667，Hyphen Recovery Accuracy=0.500，CPU 均值=0.0031 ms/区域；holdout Hard P/R=1.000/0.951，Soft Wrap=0.667，Hyphen=0.500。开发/保留的每格 n 与 CER 见上表；负类覆盖在 §3.1。

### 3.5 Natural Distribution Set

| 版本 | 尝试 | 有效正例 | 质量失败 | 生成失败 | 入 C5 | 非 C5 | mean core TV | max core TV | max joint TV | 支持缺失箱 | 硬质量全过 | 生成 ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| G0 | 1200 | 1200 | 0 | 0 | 1130 | 70 | 0.5839 | 0.8002 | 0.9086 | 31 | True | 27482.81 |
| G1 | 1200 | 1200 | 0 | 0 | 1169 | 31 | 0.3333 | 0.8002 | 0.7610 | 4 | True | 24139.69 |
| G2 | 1200 | 1200 | 0 | 0 | 1169 | 31 | 0.2693 | 0.7610 | 0.7610 | 1 | True | 24055.20 |

**独立保留组 Natural holdout（G0/G*，各 600 次；Real-Audit 尚未在开发中使用）：**

| 版本 | 尝试 | 有效正例 | 质量失败 | 生成失败 | 入 C5 | 非 C5 | mean core TV vs Real-Audit | max core TV | max joint TV | 支持缺失箱 | 硬质量全过 | 生成 ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| G2 | 600 | 600 | 0 | 0 | 561 | 39 | 0.2973 | 0.8288 | 0.8288 | 0 | True | 9040.90 |

G* 按预注册顺序（硬质量→平均 TV→最大联合 TV→支持缺失→成本→更早）从 G0/G1/G2 中选择，实数选择结果为 `G2`；选择规则和全部候选见 results.json.generation.selection。中间工程修复的失败记录保留，不把它们伪装成额外反馈修订。

### 3.6 Oracle 1

| split | n | Strict EM 正确 | Strict EM | CER | 关键序列损坏 |
|---|---|---|---|---|---|
| dev | 360 | 360 | 1.0000 | 0（严格全等推出） | 0（严格全等推出） |
| holdout | 180 | 180 | 1.0000 | 0（严格全等推出） | 0（严格全等推出） |

Oracle 1 只接收正确的逐行文本、真实边界类型和连接符语义；它验证 Simulator 的 GT 与序列化字典可逆，不读取图像、不构成任何 OCR 自主性能。开发与保留的严格 EM 均为 100%。

### 3.7 Oracle 2

Oracle 2 的接口是“正确物理行文本 + 可见行框/图像特征→逻辑文本或 ACCEPT/ABSTAIN/ERROR”；本轮实现的是 B4 可解释启发式（不是神经模型）。B0–B4 全部正例均 ACCEPT，因而不能靠拒绝抬高接受内准确率。B4-v3 开发 Strict EM=0.5278、边界准确率=0.6042、保留 Strict EM=0.5333、边界准确率=0.5972；hyphen recovery=0.500，refusal/abstain=0。
B4 的确切失败：视觉相同逻辑歧义 2 组全部未拒绝；LITERAL_HYPHEN 开发 72/72 被分为 HYPHEN_CONTINUATION；CONCAT 行只有 0 个正确，PARAGRAPH_BREAK 行只有 76/84 正确。因此 Oracle 2 是有效负结果，不是可靠组装器。

### 3.8 原始组装与新组装

| 组合 | 样本 | Strict EM | 其他读出 |
|---|---|---|---|
| 旧 Simulator + 旧组装（R009 sealed） | 240 个理想逐行输入 | 0/240 | 封存 S2 接受正例 88、接受负例 7；缺字（tofu）162/240 例、246/720 行。 |
| 新 Simulator + 旧组装（B0 原 join_lines） | 360 个新开发正例 | 80/360 | 率=0.2222、CER=0.02603 |
| 新 Simulator + Oracle 1 | 360 个新开发正例 | 360/360 | 率=1.0000 |
| 新 Simulator + 新启发式（B4-v3） | 360 个新开发正例 | 190/360 | 率=0.5278、边界=0.6042 |

R009 五个最小反例复算：5 个，全部接受；最终严格正确 2/5，失去换行 2，严格错误 3。旧、新四组不是同一批样本：旧组是 R009 的 240 个封存案例，新组是 R010 的 360 个新开发正例；两者只共享协议/指标，不能逐样本配对；新模拟器+旧组装与新模拟器+Oracle 1/新启发式则共享同一 360 个新正例。

### 3.9 真实 Real-Fit 分布

Real-Fit N=821、Q=393；下表为冻结 Real-Fit 分布对 G2 的 12 个核心特征。连续特征列 P5/P25/P50/P75/P95，KS、IQR 归一化 Wasserstein（IQR=0 时使用预注册回退，测试 33）、TV、Jensen-Shannon（自然对数）。TV/JS 使用冻结的 Real-Fit 五分位箱，不在本轮重分箱。

| 特征 | Real-Fit P5/P25/P50/P75/P95 | G2 TV | KS D | IQR-WD | JS | 缺失/支持外/缺失箱 |
|---|---|---|---|---|---|---|
| 区域宽 | 287.0000/469.0000/679.0000/1159.0000/1510.0000 | 0.0291 | 0.0342 | 0.0263 | 0.0005 | 缺R0/S0；缺箱0；外0 |
| 区域高 | 48.0000/74.0000/101.0000/133.0000/215.0000 | 0.0369 | 0.0352 | 0.0394 | 0.0010 | 缺R0/S0；缺箱0；外0 |
| 宽高比 | 2.8704/4.4118/6.8191/10.4615/15.7162 | 0.0355 | 0.0301 | 0.0312 | 0.0008 | 缺R0/S0；缺箱0；外0 |
| 墨迹占比 | 0.0507/0.0695/0.0882/0.1175/0.1626 | 0.2515 | 0.2806 | 0.5591 | 0.0488 | 缺R0/S0；缺箱0；外200 |
| 有效字高代理 | 14.5000/23.0000/25.0000/29.0000/62.0000 | 0.3726 | 0.3726 | 1.0292 | 0.0837 | 缺R0/S0；缺箱0；外49 |
| 行间空白比例 | 0.0625/0.1176/0.1732/0.2248/0.3167 | 0.1043 | 0.0707 | 0.1250 | 0.0110 | 缺R0/S0；缺箱0；外0 |
| 左右留白比例 | 0.0050/0.0074/0.0110/0.0154/0.0249 | 0.7610 | 0.8704 | 22.4032 | 0.3547 | 缺R0/S0；缺箱0；外737 |
| 上下留白比例 | 0.0214/0.0393/0.0518/0.0692/0.1000 | 0.6760 | 0.6888 | 2.5220 | 0.2808 | 缺R0/S0；缺箱0；外271 |
| 前景背景对比度 | 0.8353/0.9686/1.0000/1.0000/1.0000 | 0.0326 | 0.0326 | 0.0814 | 0.0006 | 缺R0/S0；缺箱0；外0 |
| 归一化字符密度代理 | 5.1537/9.0618/14.6895/32.6485/69.5297 | 0.6086 | 0.6859 | 0.7724 | 0.2742 | 缺R0/S0；缺箱1；外0 |
| 水平墨迹带数 | 类别计数 {'2': 370, '3': 218, '4': 233} | 0.0314 | 不适用 | 不适用 | 0.0007 | 缺R/S=0；缺箱0 |
| 连通域尺寸分布 | 直方图（real components 177146 / synth 104705） | 0.2918 | 不适用 | 不适用 | 0.0767 | 面积分箱，无连续分位 |

同一 `extract_features` 代码同时处理真实和合成；使用的灰度为全通道 uint16，旧 uint16 溢出 spec 已废弃并保留在仓库外 scratch，不作为最终证据。G2 支持缺失箱合计 1，合成样本超出冻结支持范围总计 1257。补充 7 项特征（边缘截断、倾斜、模糊、噪声、背景不均匀、行宽相对比例、归一化内容宽度）的分布和距离在 results.json 中；本轮 12 项核心之外不改变门槛。

### 3.10 Real-to-Real 基线

Real-Fit 内按来源独立拆分 100 次（请求 100、seed=20270103、来源 158），每次左右等规模、来源不相交；mean core TV 中位/P95=0.1038/0.1430；max joint TV 中位/P95=0.2330/0.3083。这是真实来源自然波动，不能全部归因于 Simulator；不足特征=[]。max joint 为该基线的 4 个视觉联合对（语言×长度仅 Q 可比，按协议分开）。

| 核心特征 | Real-to-Real 中位 TV | P95 TV |
|---|---|---|
| 区域宽 | 0.1501 | 0.2331 |
| 区域高 | 0.1095 | 0.1830 |
| 宽高比 | 0.0992 | 0.1831 |
| 墨迹占比 | 0.1085 | 0.2128 |
| 有效字高代理 | 0.1280 | 0.2083 |
| 行间空白比例 | 0.0882 | 0.1665 |
| 左右留白比例 | 0.0999 | 0.2024 |
| 上下留白比例 | 0.0670 | 0.1109 |
| 前景背景对比度 | 0.1107 | 0.2047 |
| 归一化字符密度代理 | 0.1282 | 0.2287 |
| 水平墨迹带数 | 0.0538 | 0.1236 |
| 连通域尺寸分布 | 0.0598 | 0.1630 |

### 3.11 G0/G1/G2/G* 特征距离

| 版本 | mean core TV | max single TV | max joint TV | 支持缺失箱 | 生成总 ms（1200 尝试） | 硬质量全过 | 过门槛 |
|---|---|---|---|---|---|---|---|
| G0 | 0.5839 | 0.8002 | 0.9086 | 31 | 27482.81 | True | False |
| G1 | 0.3333 | 0.8002 | 0.7610 | 4 | 24139.69 | True | False |
| G2 / G* | 0.2693 | 0.7610 | 0.7610 | 1 | 24055.20 | True | False |

| 核心特征 TV | G0 | G1 | G2 |
|---|---|---|---|
| 区域宽 | 0.8002 | 0.0291 | 0.0291 |
| 区域高 | 0.7978 | 0.0369 | 0.0369 |
| 宽高比 | 0.8002 | 0.0355 | 0.0355 |
| 墨迹占比 | 0.8002 | 0.2515 | 0.2515 |
| 有效字高代理 | 0.3426 | 0.3734 | 0.3726 |
| 行间空白比例 | 0.3564 | 0.1043 | 0.1043 |
| 左右留白比例 | 0.7978 | 0.7610 | 0.7610 |
| 上下留白比例 | 0.7966 | 0.6760 | 0.6760 |
| 前景背景对比度 | 0.4251 | 0.8002 | 0.0326 |
| 归一化字符密度代理 | 0.6480 | 0.6086 | 0.6086 |
| 水平墨迹带数 | 0.0321 | 0.0314 | 0.0314 |
| 连通域尺寸分布 | 0.4100 | 0.2915 | 0.2918 |

G2 相对 G0 的 mean core TV 变化 0.2693 − 0.5839 = -0.3147；G1 相对 G0 = -0.2506。工程门槛：mean core TV≤0.10、单核心≤0.20、预注册联合≤0.25、支持缺失=0；G2 的 1/5 项通过，未通过=mean_core_tv_le_0.10, single_core_tv_le_0.20, joint_tv_le_0.25, support_missing_bins_zero。所以 G*=G2 只代表预注册顺序最优，仍为 DISTRIBUTION_HOLD；相对 G0 平均 TV 下降不构成真实 OCR 提升。

### 3.12 联合分布

| 联合对 | dev G0 | dev G1 | dev G2 | Real-Audit G0 | Real-Audit G2 |
|---|---|---|---|---|---|
| 有效字高×宽高比 | 0.8319 | 0.3803 | 0.3795 | 0.8433 | 0.4685 |
| 墨迹带数×墨迹占比 | 0.8002 | 0.2567 | 0.2567 | 0.7650 | 0.4691 |
| 行间空白×有效字高 | 0.5347 | 0.4441 | 0.4441 | 0.5235 | 0.4981 |
| 宽高比×左右留白 | 0.9086 | 0.7610 | 0.7610 | 0.9194 | 0.8288 |
| 语言类型×文本长度（Q 可比） | 0.2941 | 0.3076 | 0.3076 | 0.2590 | 0.3151 |

联合表使用 Real-Fit 冻结边界（语言×长度只用可比 Q 行），方向/类别固定；dev 最大联合 TV：G0=0.9086、G1=0.7610、G2=0.7610；Real-Audit G0/G2 最大联合 TV=0.9194/0.8288。模板/页面聚类 Bootstrap 见 §3.19。

### 3.13 保留组与 Real-Audit

Balanced holdout：270 次尝试、180 正例、90 负例、有效正例 180/180、质量失败 0、入 C5 239；B4-v3 全体 EM=0.5333、边界准确率=0.5972、Oracle 1=180/180。

Real-Audit：434 槽、173 Q、68 来源；实际审计特征 434 行、Q=173。冻结回执时间=2027-01-02T06:40:43.803835+00:00，审计开始/结束=2027-01-02T06:40:49.947039+00:00/2027-01-02T06:42:37.741078+00:00；resume=False、已部分/完全揭示=False；Real-Audit 仅由一次性冻结审计打开，并用限定语 Previously exposed data with a newly locked internal audit split。
G0/G2 Natural holdout 的有效正例/尝试=600/600、600/600；对 Real-Audit 的来源聚类 Bootstrap 2000 次（seed=20270104、source clusters=68、template clusters=44、每边最多 300 行）。G0 mean core TV=0.5719、G2=0.2973；G2 max core TV=0.8288、max joint TV=0.8288。G2 的 mean_core_tv 95%CI=[0.2750, 0.3994]、max_core 95%CI=[0.6967, 0.9167]、max_joint 95%CI=[0.7100, 0.9200]；有效/无效 draws=2000/0。最大剩余单特征偏差=lr_whitespace_ratio(0.8288)，最大联合=aspect_ratio__x__lr_whitespace_ratio(0.8288)；预注册门槛 2/5 项通过，未过=mean_core_tv_le_0.10, single_core_tv_le_0.20, joint_tv_le_0.25。

结论：保留组分布对齐未通过；Real-Audit 是先前已暴露的 Z+Adapt 上新锁内部审计，不是全新外部测试；不重新调参或重开。

### 3.14 Agent 修改记录

以下只列有更早失败日志和独立代码提交的 5 次反馈修订；G0/B4-v1/P1 是初始实现，不计为反馈修订。另有 13 次工程修复、1 次治理基础设施提交，工程修复不进入策略学习计数。

- **B4-v2**：synthetic Balanced Challenge dev, 360 valid positives @ 2027-01-02T05:50:57.230846+00:00；失败=all 84 true PARAGRAPH_BREAK boundaries were missed by v1；改动 cd7a1073fc0d→f6799994111e；correct 128→88、fixed=29、new_damage=69、cost 0.0027→0.0044 ms；adopted=False；假设/反例/全 SHA 见 §2.1 与 results.json。
- **B4-v3**：synthetic Balanced Challenge dev, 360 valid positives @ 2027-01-02T05:51:16.598997+00:00；失败=v2 paragraph threshold 0.75 misclassified 277 non-paragraph gaps as PARAGRAPH_BREAK；改动 f6799994111e→755be648d56c；correct 88→190、fixed=108、new_damage=6、cost 0.0044→0.0031 ms；adopted=True；假设/反例/全 SHA 见 §2.1 与 results.json。
- **G1**：Real-Fit aggregate distribution (N=821), no Real-Audit @ 2027-01-02T05:54:44.867446+00:00；失败=G0 geometry and whitespace were far from Real-Fit (width/height/aspect/whitespace TV about 0.80)；改动 d971e2a004f1→ac5b9795e907；correct 1→5、fixed=4、new_damage=0、cost 27482.8069→24139.6912 ms；adopted=True；假设/反例/全 SHA 见 §2.1 与 results.json。
- **G2**：Real-Fit aggregate distribution (N=821), no Real-Audit @ 2027-01-02T05:58:24.829997+00:00；失败=G1 contrast TV 0.8002; rendered text was always near-black against white；改动 de75719744d4→ecca2b3c222d；correct 5→6、fixed=1、new_damage=0、cost 24139.6912→24055.1998 ms；adopted=True；假设/反例/全 SHA 见 §2.1 与 results.json。
- **P2**：Real-Fit offline counterfactual replay of sealed R009 V0 @ 2027-01-02T06:07:58.760415+00:00；失败=P1 rejected only 163/821 slots and avoided 8.64% of originally invalid RM time; many high-background-nonuniformity regions still passed；改动 1c3085bf57f9→05043523a872；correct 109→109、fixed=0、new_damage=0、cost 1388.3038→2594.3092 ms；adopted=True；假设/反例/全 SHA 见 §2.1 与 results.json。

### 3.15 前置过滤器

质量口径：N、Q、A、A_q、U、U/Q、U/A_q、T_correct、accepted_T_correct、lost、fixed、critical_lost、fallback、unknown。P0 Always Pass 逐槽复现原 RM；P-AllReject 复现原 T 的自主接管=0；P-Random 固定 seed=20270106、同覆盖量重复抽样，不挑最好。以下 P0/AllReject 基线来自同一 Real-Fit/Real-Audit 组。

**策略质量（Real-Fit 与 Real-Audit 分报；A/A_q/U 为离线反事实）**

| 数据 | 策略 | N | Q | A | A_q | U | U/Q | T_correct | lost | fixed | critical_lost | fallback |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Real-Fit | P0 Always Pass | 821 | 393 | 88 | 47 | 9 | 0.0229 | 113 | 8 | 3 | 4 | 0.8804 |
| Real-Fit | P-AllReject | 821 | 393 | 0 | 0 | 0 | 0.0000 | 113 | 0 | 0 | 0 | 1.0000 |
| Real-Fit | P1-v1-cheap-geometry | 821 | 393 | 81 | 45 | 9 | 0.0229 | 113 | 7 | 3 | 3 | 0.8855 |
| Real-Fit | P2-v1-enhanced-visual | 821 | 393 | 66 | 43 | 9 | 0.0229 | 113 | 7 | 3 | 3 | 0.8906 |
| Real-Audit | P0 Always Pass | 434 | 173 | 43 | 23 | 2 | 0.0116 | 47 | 3 | 1 | 4 | 0.8671 |
| Real-Audit | P-AllReject | 434 | 173 | 0 | 0 | 0 | 0.0000 | 47 | 0 | 0 | 0 | 1.0000 |
| Real-Audit | P2-v1-enhanced-visual | 434 | 173 | 31 | 19 | 2 | 0.0116 | 47 | 2 | 1 | 4 | 0.8902 |

**前置否决覆盖、保留与成本（P*=P2；P1 为未采用对照）**

| 数据 | 策略 | 拒绝/全部 | 提前拒绝率 | retained U | retained fixed | 漏拒原拒绝槽 | 无效时间避免率 | 避免 ms | 原无效 ms | audit rate |
|---|---|---|---|---|---|---|---|---|---|---|
| Real-Fit | P0 Always Pass | 0/821 | 0.0000 | 9/9 | 3/3 | 733/733 | 0.00% | 0 | 69746.36 | 0.0000 |
| Real-Fit | P-AllReject | 821/821 | 1.0000 | 0/9 | 0/3 | 0/733 | 100.00% | 69746.36 | 69746.36 | 1.0000 |
| Real-Fit | P1-v1-cheap-geometry | 163/821 | 0.1985 | 9/9 | 3/3 | 577/733 | 8.64% | 6026.29 | 69746.36 | 0.0864 |
| Real-Fit | P2/P* | 441/821 | 0.5371 | 9/9 | 3/3 | 314/733 | 48.18% | 33602.34 | 69746.36 | 0.4818 |
| Real-Audit | P0 Always Pass | 0/434 | 0.0000 | 2/2 | 1/1 | 391/391 | 0.00% | 0 | 42371.67 | 0.0000 |
| Real-Audit | P-AllReject | 434/434 | 1.0000 | 0/2 | 0/1 | 0/391 | 100.00% | 42371.67 | 42371.67 | 1.0000 |
| Real-Audit | P2/P* | 196/434 | 0.4516 | 2/2 | 1/1 | 207/391 | 34.78% | 14738.05 | 42371.67 | 0.3478 |

P-Random 的完整分布（同覆盖量重复抽样，mean [P5,P95]）：
| 数据 | U_retained mean [P5,P95] | fixed_retained | lost | critical_lost | cost_avoided_ms | incremental75_ms |
|---|---|---|---|---|---|---|
| Real-Fit | 4.20 [2.00, 7.00] | 1.48 [0.00, 3.00] | 3.72 [1.00, 6.00] | 1.84 [0.00, 3.00] | 37428.98 [35389.24, 39394.30] | 38946.23 [37000.02, 40925.66] |
| Real-Audit | 1.13 [0.00, 2.00] | 0.57 [0.00, 1.00] | 1.67 [0.00, 3.00] | 2.21 [1.00, 4.00] | 19125.55 [17718.51, 20648.55] | 19932.24 [18536.27, 21409.61] |
P-Random 覆盖量：Real-Fit pass=380、draws=1000；Real-Audit pass=238、draws=1000。没有挑最好抽样；P-Random 不是成功方案。

隔离合约：worker 输入闭集=['coarse_class', 'height', 'image_file', 'scheduled', 'token', 'width']；禁止字段=['RM', 'T', 'W_i', 'accepted', 'cost', 'future', 'group', 'gt', 'history_confidence', 'history_time', 'path', 'reference_match', 'sample_id', 'slot', 'source', 'teacher_text']；策略只看当前区域像素、宽高、调用前 coarse_class/scheduled 与匿名 token，GT、教师、来源、样本号、路径、组别、历史置信度/时间、成本、参考绑定和未来结果均不得输入。独立进程/白名单、GT/教师/历史时间/来源/顺序交换负控与 worker 禁止字段拒绝由测试覆盖；D 结果全部是离线反事实，不是实际新模型调用。

### 3.16 正确接管保留率

Retained U/Original U 与 retained fixed/orig fixed 用同一固定分母；新门控导致的正确 U 丢失 = original_U − retained_U；零分母返回 null，U 很小时不用大分母制造假稳定。

| 数据 | Retained U/Orig U | U 保留率 | source bootstrap 95%CI | retained fixed | 错误接管拦截率 | 提前拒绝 | 小模型输入避免 | 无效时间避免 | U 丢失/fixed 丢失 | 75% 误拒绝 W ms |
|---|---|---|---|---|---|---|---|---|---|---|
| Real-Fit | 9/9 | 1.0000 | [1.0000, 1.0000] | 3/3 | 0.1053 | 441/821（53.71%） | 0.4729 | 33602.34/69746.36 ms（48.18%） | 0/0 | 1968.75 |
| Real-Audit | 2/2 | 1.0000 | [1.0000, 1.0000] | 1/1 | 0.1905 | 196/434（45.16%） | 0.4043 | 14738.05/42371.67 ms（34.78%） | 0/0 | 825.75 |

Real-Fit/Real-Audit 均按同样公式计算；Real-Audit 只由冻结后一次性审计读取。source bootstrap CI 固定 G 的实测值，只反映来源/槽位抽样，不反映计时噪声；当 retained U 为全保留且原始 U 很小时，来源重采样 CI 可为 [1,1]，这是小样本自举的保守性限制，须结合原始分母和小样本解释。

### 3.17 错误和损坏

- **Real-Fit：** P0 final EM=0.2748、lost=8、fixed=3、critical_lost=4；P2 final EM=0.2774、lost=7、fixed=3、critical_lost=3；新门控拒绝原 RM 接受 22 个、原正确接管丢失 0 个；仍放行原拒绝槽 314 个，原 RM 错误接受中拦截 4/38；source 最大拒绝集中度=0.0431。
- **Real-Audit：** P0 final EM=0.2601、lost=3、fixed=1、critical_lost=4；P2 final EM=0.2659、lost=2、fixed=1、critical_lost=4；新门控拒绝原 RM 接受 12 个、原正确接管丢失 0 个；仍放行原拒绝槽 207 个，原 RM 错误接受中拦截 4/21；source 最大拒绝集中度=0.1429。
- **B4-v3 原始边界错误（不是新门控造成）：** 开发真 CONCAT 正确 0/72，真 PARAGRAPH_BREAK 正确 76/84，真 LITERAL_HYPHEN 正确 0/72；开发实际接受率=1.000，接受内 EM=0.5278。这些是合成 GT 上的组装错误，不能解释成真实 OCR 错误。
- **未采用/失败版本：** B4-v1 与 B4-v2、G0/G1、P1-v1-cheap-geometry 全部保留；B4-v2 的 0.75 段落阈值被 v3 1.30 取代，P1 未达 25% 无效时间避免而由 P2 取代；G1/G2 的工程修复和中间失败日志（G1 592/48、G2 3 个质量失败）没有被删除。
- **证据等级：** B/C 为合成开发/保留与真实图像分布；D 为历史离线反事实 + 真实 CPU 计时；没有官方整页分数、真实小模型调用或替换声明。

### 3.18 CPU 耗时及成本

| 数据/策略 | records | repeat+warmup | 全量中位 ms | 均值 ms/区域 | 中位 ms/区域 | P95 ms/区域 | P99 ms/区域 | 失败 | 峰值 RSS MiB | 加载 ms | 冷启动 ms | 特征合计 ms | 决策合计 ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Real-Fit/P1 | 821 | 5+1 | 1388.3038 | 1.6877 | 1.2288 | 4.2101 | 8.0179 | 0 | 57.37 | 279.89 | 279.89 | 6923.12 | 4.8504 |
| Real-Fit/P2 | 821 | 5+1 | 2594.3092 | 3.1625 | 2.2587 | 7.9457 | 13.9951 | 0 | 68.18 | 283.16 | 283.16 | 12975.96 | 6.0934 |
| Real-Audit/P2 | 434 | 5+1 | 1683.8236 | 3.9096 | 2.0310 | 9.9219 | 53.0432 | 0 | 71.70 | 296.88 | 296.88 | 8480.63 | 3.2809 |

空路径零记录控制：median_full_pass_ms=0.0001，load/cold=276.34/276.34 ms，RSS=52.04 MiB；单进程单线程 OMP/OPENBLAS/MKL/NUMEXPR=1，默认含图像解码、无缓冲复用；加载/冷启动不计入 G，G 用完整遍历中位墙钟。

| 数据/策略 | q | G ms | Original Partial Margin ms | New Partial Margin ms | Incremental ms | rejected identity before G | identity after G | identity_ok |
|---|---|---|---|---|---|---|---|---|
| Real-Fit/P1 | 50% | 1388.3038 | -75589.34 | -70564.08 | 5025.26 | 6413.56 | 5025.26 | True |
| Real-Fit/P1 | 75% | 1388.3038 | -72555.59 | -67747.83 | 4807.76 | 6196.06 | 4807.76 | True |
| Real-Fit/P1 | 100% | 1388.3038 | -69521.84 | -64931.58 | 4590.26 | 5978.56 | 4590.26 | True |
| Real-Fit/P2 | 50% | 2594.3092 | -75589.34 | -43351.82 | 32237.52 | 34831.83 | 32237.52 | True |
| Real-Fit/P2 | 75% | 2594.3092 | -72555.59 | -40974.32 | 31581.27 | 34175.58 | 31581.27 | True |
| Real-Fit/P2 | 100% | 2594.3092 | -69521.84 | -38596.82 | 30925.02 | 33519.33 | 30925.02 | True |
| Real-Audit/P2 | 50% | 1683.8236 | -45664.94 | -32074.47 | 13590.46 | 15274.29 | 13590.46 | True |
| Real-Audit/P2 | 75% | 1683.8236 | -44153.94 | -30838.72 | 13315.21 | 14999.04 | 13315.21 | True |
| Real-Audit/P2 | 100% | 1683.8236 | -42642.94 | -29602.97 | 13039.96 | 14723.79 | 13039.96 | True |

公式：Original = q×Σ(a_i W_i)−Σc_i；New = q×Σ(g_i a_i W_i)−Σ(g_i c_i)−G；Incremental=New−Original。W_i 是 R008 严格历史可归属，未重测旧模型；原未执行槽 c_i=0，不造虚假节省；完整 Net Saving 因缺少必要成本组件为 null。New Partial Margin 相对 T 方向为负时，不能把相对 RM 的增量写成替换收益。

### 3.19 Bootstrap 置信区间

分布端使用来源聚类/模板家族 Bootstrap（draws=20270104、seed=20270104；开发 Real-to-Real 另行 seed=20270103）；策略端使用真实来源聚类 Bootstrap（draws=2000、seed=20270107，保留 G 的实测墙钟固定）。

| 版本 | 指标 | 点估计 | 95%CI | 有效 draws | 无效 draws |
|---|---|---|---|---|---|
| G0 | mean_core_tv | 0.5719 | [0.5317, 0.6350] | 2000 | 0 |
| G0 | max_core_tv | 0.8502 | [0.8040, 0.9400] | 2000 | 0 |
| G0 | max_joint_tv | 0.9194 | [0.8433, 0.9733] | 2000 | 0 |
| G0 | support_missing_bins | 31 | [29.0000, 32.0000] | 2000 | 0 |
| G2 | mean_core_tv | 0.2973 | [0.2750, 0.3994] | 2000 | 0 |
| G2 | max_core_tv | 0.8288 | [0.6967, 0.9167] | 2000 | 0 |
| G2 | max_joint_tv | 0.8288 | [0.7100, 0.9200] | 2000 | 0 |
| G2 | support_missing_bins | 0 | [1.0000, 5.0000] | 2000 | 0 |

**Real-Audit G2 各核心/联合指标的 95%CI（点估计来自冻结 holdout 分布）**

| 类别 | 特征/联合 | 点估计 | 95%CI | 有效 draws | 无效 draws |
|---|---|---|---|---|---|
| core | aspect_ratio | 0.8041 | [0.7233, 0.8967] | 2000 | 0 |
| core | char_density_proxy | 0.4862 | [0.2467, 0.6901] | 2000 | 0 |
| core | component_size_distribution | 0.4064 | [0.1073, 0.5668] | 2000 | 0 |
| core | contrast | 0.4424 | [0.2533, 0.6067] | 2000 | 0 |
| core | effective_char_height_px | 0.3180 | [0.2200, 0.4888] | 2000 | 0 |
| core | height_px | 0.8272 | [0.7048, 0.9067] | 2000 | 0 |
| core | ink_band_count | 0.0650 | [0.0300, 0.3167] | 2000 | 0 |
| core | ink_ratio | 0.7650 | [0.6733, 0.8763] | 2000 | 0 |
| core | line_gap_ratio | 0.3665 | [0.2233, 0.5867] | 2000 | 0 |
| core | lr_whitespace_ratio | 0.8502 | [0.7167, 0.9367] | 2000 | 0 |
| core | tb_whitespace_ratio | 0.7811 | [0.7033, 0.8467] | 2000 | 0 |
| core | width_px | 0.7512 | [0.5500, 0.8967] | 2000 | 0 |
| joint | aspect_ratio__x__lr_whitespace_ratio | 0.9194 | [0.8381, 0.9733] | 2000 | 0 |
| joint | effective_char_height_px__x__aspect_ratio | 0.8433 | [0.7600, 0.9367] | 2000 | 0 |
| joint | ink_band_count__x__ink_ratio | 0.7650 | [0.6733, 0.8763] | 2000 | 0 |
| joint | language__x__logical_len | 0.2590 | [0.2041, 0.5511] | 2000 | 0 |
| joint | line_gap_ratio__x__effective_char_height_px | 0.5235 | [0.4367, 0.7267] | 2000 | 0 |
| core | aspect_ratio | 0.0690 | [0.0533, 0.2667] | 2000 | 0 |
| core | char_density_proxy | 0.4380 | [0.2000, 0.6400] | 2000 | 0 |
| core | component_size_distribution | 0.2545 | [0.0837, 0.3906] | 2000 | 0 |
| core | contrast | 0.0505 | [0.0300, 0.2500] | 2000 | 0 |
| core | effective_char_height_px | 0.4424 | [0.2872, 0.5933] | 2000 | 0 |
| core | height_px | 0.0744 | [0.0533, 0.2700] | 2000 | 0 |
| core | ink_band_count | 0.0462 | [0.0233, 0.2867] | 2000 | 0 |
| core | ink_ratio | 0.4691 | [0.3467, 0.6167] | 2000 | 0 |
| core | line_gap_ratio | 0.1675 | [0.0900, 0.2900] | 2000 | 0 |
| core | lr_whitespace_ratio | 0.8288 | [0.6967, 0.9167] | 2000 | 0 |
| core | tb_whitespace_ratio | 0.6135 | [0.5033, 0.7063] | 2000 | 0 |
| core | width_px | 0.1135 | [0.0867, 0.3633] | 2000 | 0 |
| joint | aspect_ratio__x__lr_whitespace_ratio | 0.8288 | [0.7100, 0.9200] | 2000 | 0 |
| joint | effective_char_height_px__x__aspect_ratio | 0.4685 | [0.3500, 0.6300] | 2000 | 0 |
| joint | ink_band_count__x__ink_ratio | 0.4691 | [0.3633, 0.6333] | 2000 | 0 |
| joint | language__x__logical_len | 0.3151 | [0.2233, 0.5656] | 2000 | 0 |
| joint | line_gap_ratio__x__effective_char_height_px | 0.4981 | [0.3700, 0.6600] | 2000 | 0 |

| 数据/策略 | 策略指标 | 点估计 | 95%CI | 有效 draws | 无效 draws |
|---|---|---|---|---|---|
| Real-Fit/P2 | retained_U_rate | 1.0000 | [1.0000, 1.0000] | 2000 | 0 |
| Real-Fit/P2 | early_reject_rate | 0.5371 | [0.4770, 0.5959] | 2000 | 0 |
| Real-Fit/P2 | invalid_cost_avoidance_rate | 0.4818 | [0.4067, 0.5577] | 2000 | 0 |
| Real-Fit/P2 | incremental75_ms | 31581.2695 | [24168.6689, 39844.8795] | 2000 | 0 |
| Real-Fit/P2 | new_partial_margin75_ms | -40974.3191 | [-51169.8097, -32088.3889] | 2000 | 0 |
| Real-Audit/P2 | retained_U_rate | 1.0000 | [1.0000, 1.0000] | 1740 | 260 |
| Real-Audit/P2 | early_reject_rate | 0.4516 | [0.3855, 0.5493] | 2000 | 0 |
| Real-Audit/P2 | invalid_cost_avoidance_rate | 0.3478 | [0.2560, 0.4715] | 2000 | 0 |
| Real-Audit/P2 | incremental75_ms | 13315.2122 | [6786.1811, 21756.2218] | 2000 | 0 |
| Real-Audit/P2 | new_partial_margin75_ms | -30838.7248 | [-47022.0382, -17560.6713] | 2000 | 0 |

退化/限制：Real-Audit 来源仅 68 个，来源重采样会重复整源；当 retained U 为全保留且原始 U 很小时，来源 CI 可为 [1,1]，不代表总体保证了 95% 保留；Bootstrap 不替代模型实际推理、官方整页评分或完整成本测量。

### 3.20 Sim2Real Gap

G0 是首次真实分布质量前的 zero-shot 起点（无 Real-Fit 反馈），其开发 mean core TV=0.5839、max joint TV=0.9086，对比真实 Real-Fit；G1（几何条件分布）和 G2（色调）由真实聚合反馈驱动，共 2 次反馈修订，G0→G1 的 mean TV 改善 0.2506、G1→G2 改善 0.0640。
但每次修订也伴随未跨越门槛的特征退步：G0→G1 变差的核心特征=['effective_char_height_px', 'contrast']；G1→G2 变差的核心特征=['component_size_distribution']；工程修复（条件行采样、font shrink、rounding、box expansion、uint16 gray、tone clamp）单列而不算 Agent 反馈修订。Real-Audit 上最终 mean core TV=0.2973（G0 为 0.5719），与真实分布的距离仍未达预注册门槛。Sim2Real 迁移没有被证明：本轮没有真实新模型质量或 OCR 准确率读数；以上只是合成视觉分布与离线反事实，不能推出真实 OCR 改善。


## 4. 本轮验收
下表每行含指标定义、预注册阈值、实际分子/分母、结果、95%区间、证据不足原因和后续影响。工程 `COMPLETE` 只说明授权步骤完成，不等于研究门槛通过；拒绝/失败不删除。

| 判据与定义 | 预注册阈值 | 实际分子/分母 | 结果 | 95%区间 | 证据不足原因/后续影响 |
|---|---|---|---|---|---|
| **SIMULATOR_VALIDITY**：最终保留正例的有效性、字体 cmap、可见墨迹、画布与 GT 序列化契约（不含 OCR 精度）。 | 最终保留正例有效、字体 cmap、可见墨迹、画布、GT 序列化全部 100%；失败与截断为 0 | 5340/5340 | PASS | [0.9993, 1.0000] | 最终保留的 7 个数据集，不含 540 次基线失败变体；合成契约不等于 OCR 性能；后续影响：字体、字形、画布和 GT 序列化契约可作为后续实验入口；不证明真实分布或真实 OCR 质量 |
| **SERIALIZATION_VALIDITY**：Oracle 1 对真实给定逐行文本/边界语义的 Strict EM；CER/关键损坏由严格全等推出。 | Oracle 1 在所有有效开发正例与保留正例上 Strict EM=100%、CER=0、关键序列损坏=0 | 540/540 | PASS | [0.9929, 1.0000] | 只验证给定正确逐行文本/边界类型后的可逆序列化；后续影响：Oracle 1 不是 OCR 自主性能；B4 仍是负结果需要单独判断 |
| **BOUNDARY_POLICY**：B4/B* 在 Balanced dev/holdout 的全体 Strict EM、边界错误、接受/拒绝和歧义处理；不把接受内指标当主指标。 | B 任务没有给 B4 预注册数值门槛；Oracle 1=100% 只验证序列化；本轮可靠性必要条件=dev/holdout 全体 EM 100%、存在歧义时允许拒绝；这是对 B 任务退出条件的独立审阅判定，不是新增数值调参门槛 | 190/360（dev=0.5278，holdout=0.5333） | FAIL / BOUNDARY_POLICY_HOLD | [0.4762, 0.5788] | B4 对所有正例 ACCEPT；2 个视觉相同但逻辑合法的歧义对无法区分；LITERAL_HYPHEN 与 HYPHEN_CONTINUATION 的语义歧义未解决；后续影响：不能把 B4/B* 当成可靠自主行界策略；保留为负结果，不进入替换主张 |
| **DISTRIBUTION_ALIGNMENT**：G*=G2 的 12 核心特征平均/单特征 TV、5 个预注册联合 TV、支持缺失与硬质量，开发与 Real-Audit 均须满足。 | 核心平均 TV<=0.10；单核心 TV<=0.20；预注册联合 TV<=0.25；真实>=5%重要分桶不在合成中完全缺失；字体/GT 硬质量全通过 | 3/10（dev G2 1/5，holdout G2 2/5） | FAIL / DISTRIBUTION_HOLD | [0.2750, 0.3994] | G* 由预注册顺序在未达阈值时仍必须选择；Real-Audit 不是全新外测；后续影响：G2 只能作为可追溯开发画像，不应被当成真实 C5 的无偏替代；不据此宣称 OCR 提升；下一轮仍需新的分布机制 |
| **HEURISTIC_ITERATION**：每次反馈修订的单机制性、更早失败证据、前后 SHA、修复/损坏、上限与工程修复分离。 | 生成器≤2、边界策略≤2、前置门控≤2 次反馈修订；每次单机制且有更早失败证据；工程修复与策略学习分开计 | {'G': 0, 'B': 2, 'P': 0, 'C': 2, 'D': 1}；工程修复 13 次（单列） | PASS | N/A | 反馈时间来自本机封存日志；G1/G2 合并了若干工程修复但未增加反馈修订计数；后续影响：5 次反馈修订可追溯；工程修复不构成策略学习证据，失败版本保留 |
| **PRE_FILTER_QUALITY**：P0/AllReject 对照、Retained U≥95%、fixed 不减、lost/critical_lost 不增、不得全拒绝；Real-Fit/Real-Audit 分报。 | 保留原正确接管>=95%；fixed 不减少；lost 不增加；critical_lost 不增加；不得全拒绝；P0 复现 RM 且 AllReject 复现 T | 14/14（Real-Fit + Real-Audit 两组的检查项合计） | PASS | [1.0000, 1.0000] | Real-Fit/Real-Audit 分别报告；Real-Audit 来源较少且不是全新外测；本结果不证明新模型上的实际质量；后续影响：P* 是否保留正确接管；未过则标记 POLICY_HOLD，不应进入小模型重验 |
| **PRE_FILTER_COST**：无效小模型时间至少避免 25%、75% 相对原 RM Incremental>0、真实 CPU 可测且非空路径；分报两组。 | 原最终拒绝的已计小模型时间至少提前避免 25%；75% 情景相对原 RM Incremental>0；真实 CPU 可测且非空路径；不得全拒绝 | 8/8（Real-Fit + Real-Audit 两组的检查项合计） | PASS | [0.2560, 0.4715] | G 是 5 次完整遍历的中位墙钟，不含进程加载；历史 W_i 为 R008 严格可归属，未重测旧模型；完整 Net Saving 因缺少全部组件保持 null；后续影响：前置过滤是否值得继续研究；相对 T/PaddleOCR-VL 无正收益证据，不得写成实际加速或替换成功 |
| **EVIDENCE_INTEGRITY**：冻结早于揭示、只读回执绑定代码/提交、一次性揭示、测试全过、零新模型/评分调用和公开文件无泄漏。 | 统一冻结早于任何保留组/Real-Audit 读取；仓库外只读回执与代码/提交绑定；一次性揭示；测试全过；新模型/训练/GPU/NPU/外部/官方评分=0；无泄漏 | 11/11 | PASS | N/A | Real-Audit 是先前已暴露的 Z+Adapt 上新锁定的内部审计划分；split lock 的旧 source_code_sha 来自未提交草稿，已用提交代码复现并保留全部 1255 个槽位归属；后续影响：证据完整性通过才允许发布；不代表质量或替换门槛通过 |

最终 flags：`SIMULATOR_READY, BOUNDARY_POLICY_HOLD, DISTRIBUTION_HOLD`；primary decision=`RESEARCH_HOLD`。其中 SIMULATOR_VALIDITY 与 SERIALIZATION_VALIDITY 通过；BOUNDARY_POLICY 明确为负结果，DISTRIBUTION_ALIGNMENT=FAIL / DISTRIBUTION_HOLD，PRE_FILTER_QUALITY=PASS，PRE_FILTER_COST=PASS，EVIDENCE_INTEGRITY=PASS。

区间说明：模拟器/序列化/B4 为槽位二项 Wilson 区间（非来源聚类）；分布为 Real-Audit source-cluster Bootstrap（seed=20270104）；策略质量/成本为来源聚类 Bootstrap（seed=20270107，固定 G 的实测墙钟）；HEURISTIC_ITERATION 和 EVIDENCE_INTEGRITY 是计数/审计结论，不适用抽样区间。

## 5. 复现与原始证据摘录
以下命令为本次实际入口（状态目录由本机 `R010_STATE`/LOCALAPPDATA 解析，公开报告不记录私有路径；生成/验证循环对 G0/G1/G2 使用相同参数）。`evaluate` 是唯一在冻结后一次性生成 holdout 并读取 Balanced holdout、Natural holdout 和 Real-Audit 的入口；未在冻结前运行任何 holdout。

```powershell
python -B -X utf8 -m scripts.r010 preflight
python -B -X utf8 -m scripts.r010 profile-real
python -B -X utf8 -m scripts.r010 generate --dataset challenge --split dev --variant baseline
python -B -X utf8 -m scripts.r010 generate --dataset challenge --split dev --variant validated
python -B -X utf8 -m scripts.r010 generate --dataset natural --split natural_dev --version G0
python -B -X utf8 -m scripts.r010 validate --dataset challenge --split dev --variant validated
python -B -X utf8 -m scripts.r010 validate --dataset natural --split natural_dev --version G2
python -B -X utf8 -m scripts.r010 oracle --split dev
python -B -X utf8 -m scripts.r010 align --split dev
python -B -X utf8 -m scripts.r010 align --version G2
# G1/G2 生成、G0/G1 align 与各版本 validate：同一入口仅替换 --version
python -B -X utf8 -m scripts.r010 policy --split real_fit --version P1-v1-cheap-geometry --repeat 5 --warmup 1
python -B -X utf8 -m scripts.r010 policy --split real_fit --version P2-v1-enhanced-visual --repeat 5 --warmup 1
python -B -X utf8 -m scripts.r010 replay --split real_fit --version P2-v1-enhanced-visual
python -B -X utf8 -m scripts.r010 freeze --write
python -B -X utf8 -m scripts.r010 evaluate
python -B -X utf8 -m scripts.r010 report --write
python -B -X utf8 -m unittest tests.test_r010_simulator
python -B -X utf8 -m unittest discover -s tests
python task/sync_pr_body.py --pr 17 --write
```

**测试回执。** R010 套件：64 tests，passed=64，failed=0，errors=0，skipped=0，not_executed=0，exit_code=0。仓库回归：474 tests，passed=469，failed=0，errors=0，skipped=5，not_executed=0，exit_code=0。回执 all_passed=True。未执行项和跳过项不从分母消失；测试文件未为隐藏失败改弱。

**提交与冻结。** 任务 base=cc78828657b33b29291a8574ed3e51e3d328f45f；代码 measured/冻结 head=7578653d90f57aead9437908b445a94c9c576b85；R009 父提交=6e83b3916c2e0071d2bd6ce94bc49fbfc3a3ed2a；冻结回执只读=True、git_tree_clean=True、审计时干净=True；冻结 UTC=2027-01-02T06:40:43.803835+00:00 早于审计开始 UTC=2027-01-02T06:40:49.947039+00:00，审计结束 UTC=2027-01-02T06:42:37.741078+00:00；freeze receipt SHA-256=a9f7b108f392442a2f224af80d7ef283696a28bdecf7f5ea7e7015d6a20f6e42；输入哈希项数=54。

**核心输入/输出摘要。** Real-Fit/Real-Audit manifest SHA=5ff077fc279e7b8f8c05f2db5b43c11b008510ca4dc2b3e772b751be0d53fdd0；split seed=20270102；split reproduction same_assignments=True；分布 spec SHA=1478bcdb6f4641e835fbe91b5638595143c0147c67fb71a7b5833d2ab1890e69；测试回执 all_passed=True。完整 SHA 清单在 results.json.evidence 与 freeze.input_hashes。

**阶段代码指纹。**
| 阶段 | 代码指纹（SHA-256） |
|---|---|
| B 最终开发证据指纹 | 48cd5e2e48b1412a8168f2206869922823f2e930fc8a09aafe4bb6b568a57628 |
| C G0 证据代码指纹 | 44728bf2f398b7e7427d3ef9113ff8c9a06a9d167957288e1f7f3d5712b5b8c3 |
| C G1 证据代码指纹 | 44728bf2f398b7e7427d3ef9113ff8c9a06a9d167957288e1f7f3d5712b5b8c3 |
| C G2 证据代码指纹 | 1a50a8ebce5a20c98787f28932c9bcea0811de5202b0bb526b78f1c683f86dee |
| D Real-Fit P1 | b455e84da111feb68dca18d273c4546820219de2b7206071b892ea27b0ff9f45 |
| D Real-Fit P2 | b455e84da111feb68dca18d273c4546820219de2b7206071b892ea27b0ff9f45 |
| D Real-Audit P2 | 4b28ef9c2444f7e76dc5ba0aa7a69191d8bd29bc96af8ed7acc8e685d0149265 |
| 最终冻结代码（审计读取） | 4b28ef9c2444f7e76dc5ba0aa7a69191d8bd29bc96af8ed7acc8e685d0149265 |

**共享随机种子/口径。** {'real_split': 20270102, 'real_to_real': 20270103, 'cluster_bootstrap': 20270104, 'natural_content': 20270105, 'random_filter': 20270106, 'source_bootstrap': 20270107}；Real-Audit 一次性揭示；冻结后不调参、不重开。所有 D 成本口径为 q=50/75/100%；完整 Net Saving 缺少全部成本组件时为 null。本轮新模型调用、训练、GPU/NPU、外部云模型和官方评分均为 0；所有历史 W_i/R009 输出只读，未重新加载模型。

**故障与资源记录。** 工程失败记录保留在工程 incidents（§3.2）；最终证据中基线 240 个质量失败、G1/G2 的中间失败日志和所有未采用版本均保留。CPU 资源/峰值 RSS/加载/空路径见 §3.18；审计前置条件、reveal 状态和测试回执的完整值见 results.json.

## 6. 失败与反例

- **字体缺字：** R009 封存 162/240 正例、246/720 行含 tofu；R010 基线 240 个正例因 Arial 缺字失败（cmap 缺失 6257 次），最终保留版本缺失 0、notdef 0。
- **画布截断：** 最终保留正例画布外行框=0、意外截断=0；工程中间 G1 曾出现 592/48 个质量失败（后者含画布外框），G2 第一次曾有 3 个；失败样本/日志保留。
- **错误换行/错误切行：** B4-v3 开发把真 PARAGRAPH_BREAK 的 8 个判成其他边界，把真 HARD_BREAK 错判为 PARAGRAPH_BREAK 10 个；开发边界准确率只有 0.6042，保留为 0.5972。
- **英文连字符：** B4-v3 的 Hyphen Recovery Accuracy=0.500；真 LITERAL_HYPHEN 被错误分为 HYPHEN_CONTINUATION 72/72；视觉相同但语义不同的断词无法靠像素消歧。
- **中文直接连接：** B4-v3 开发真 CONCAT 的正确数为 0/72，边界准确率与 EM 在 3.4；Oracle 1 的正确仅依赖真值边界，不等于自动恢复。
- **相同视觉逻辑歧义：** 构造 2 组（`real-`/`time`、`informa-`/`tion` 类）；B4 全部 ACCEPT、没有 ABSTAIN；这是有效负结果，不能把标签不可恢复性当成程序缺陷。
- **特征分布未对齐：** G2 开发 mean core TV=0.2693、max single=0.7610、max joint=0.7610、支持缺失 1；Real-Audit G2 mean=0.2973、max joint=0.8288；预注册门槛未过。
- **Real-Fit 前置误拒与漏拒：** Retained U=9/9、retained fixed=3/3，U 丢失=0；提前拒绝 441/821，漏拒原 RM 拒绝槽 314/733，无效时间避免 48.18%；错误接管拦截 4/38。
- **Real-Audit 前置误拒与漏拒：** Retained U=2/2、retained fixed=1/1，U 丢失=0；提前拒绝 196/434，漏拒原 RM 拒绝槽 207/391，无效时间避免 34.78%；错误接管拦截 4/21。
- **成本高于收益/Partial Margin：** Real-Fit 75% 原/新 Partial Margin=-72555.59/-40974.32 ms；Real-Audit=-44153.94/-30838.72 ms；即使相对原 RM 的 Incremental 为正，New Partial Margin 仍为负时不构成相对 T/PaddleOCR-VL 正收益。
- **未采用版本：** B4-v2、P1-v1-cheap-geometry、G0/G1（保留为开发/基线版本）、各中间工程修复版本和失败日志全部保留；没有删除或改写为成功。
- **未测/UNKNOWN：** 无真实新模型调用、无官方整页评分、无实际加速；R009 真实删除/中文损坏的逐条根因和 CTC 上限仍为 UNKNOWN（与本轮合成结果分开）。


## 7. 结论与下一步

1. **Simulator 是否可靠：** 合成可用性契约可靠（最终保留正例 5340/5340 有效、字形/字体/画布/Oracle 1 通过），但分布对齐未通过，所以不能把“SIMULATOR_READY”误读成真实 OCR 或真实分布已解决。
2. **相比 R009 解决什么：** 合成缺字和真值换行契约被修复；Oracle 1 100%。真实中文损坏、删除错误、真实 OCR 质量和 CPU/成本替换均未解决；R009 旧报告与失败保持不动。
3. **最大剩余分布差距：** G2 开发 lr_whitespace_ratio=0.7610、联合 aspect_ratio__x__lr_whitespace_ratio=0.7610；Real-Audit 单特征/联合最大=lr_whitespace_ratio(0.8288)/aspect_ratio__x__lr_whitespace_ratio(0.8288)。真实反馈修订改善了平均距离但没有跨过阈值，不能伪称已验证真实分布。
4. **是否观察到反馈修改并改善：** 观察到 5 次真实记录反馈修订（G/B/P=2/2/1）；G0→G2 mean TV 0.5839→0.2693，B4-v3 dev EM=0.5278，P2 无效时间避免=48.18%；同时保留负结果与工程修复。
5. **规则能否恢复逻辑边界：** 不能作为可靠自主策略；B4-v3 dev/holdout EM=0.5278/0.5333，接受率=1.000/1.000，歧义未拒绝；Oracle 1 只在真值边界输入下 100%。
6. **是否已证明小模型前可识别无效候选：** Real-Fit P2 提前拒绝 441/821，Real-Audit P2 196/434，原拒绝槽漏拒 314/733、207/391；质量 gate=通过，成本 gate=通过。这是离线反事实证据，不是新模型调用。
7. **CPU 规则经济性：** G 实测 Real-Fit/P2=2594.31 ms、Real-Audit/P2=1683.82 ms；75% Incremental=31581.27/13315.21 ms；New Partial Margin=-40974.32/-30838.72 ms。相对原 RM 的增量不等于相对 T/PaddleOCR-VL 正收益；完整 Net Saving=null。
8. **误拒正确接管：** Real-Fit U 丢失=0、fixed 丢失=0；Real-Audit U 丢失=0、fixed 丢失=0；U/fixed 的分母很小，须结合来源 bootstrap 和小样本限制。
9. **哪些仅离线估计：** P0/AllReject/Random/P1/P2 的质量、W_i 成本、Partial Margin、反事实节省和 Bootstrap 全部是历史离线回放；“真实 CPU 计时”只指新规则像素特征计算。没有新 OCR、没有官方整页分数、没有实际模型端到端加速。
10. **是否具备重验 PP-OCRv5_mobile_rec 的实验条件：** 离线质量/成本 gates 与证据完整性均通过，具备在**另行授权、新预注册**下做受控重验的条件；这仍不等于替换通过，也不能把分布差距写消失。
11. **下一轮唯一优先方向：** 在另行授权与新预注册下，以 P2-v1-enhanced-visual 作为唯一前置门控，对 PP-OCRv5_mobile_rec 做真实小模型端到端受控重验；仍须保留分布差距和负 Partial Margin 作为限制。

下一轮最小设计可以是在新的用户授权与预算下，以 PP-OCRv5_mobile_rec 为拟用模型，使用冻结的 Z+Adapt 1255 个槽位、Real-Fit/Real-Audit 原划分，P0 Always Pass 与 P2/P* 两臂，加 P-AllReject、P-Random 和原 T 对照；最小名义区域调用上限约 2510 次（1255×2 臂），失败/跳过单列。需另批预算；当前新增模型调用仍为 0。预注册验收沿用保留原正确接管≥95%、fixed 不减、lost/critical_lost 不增、无效时间避免≥25%、75% Incremental>0，并要求独立区域裁判和官方/独立质量口径另行说明；不因结果改阈值。

**停止声明：** 本轮工程结束，科学结论保持 HOLD；不修改 main、不合并 PR、不强推、不启动 R011。本报告不是有效替换声明，也不构成 PaddleOCR-VL 的官方成绩或正经济收益证据。
