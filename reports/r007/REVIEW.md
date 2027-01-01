# R007 · 单栏正文布局替换 · A–C 阶段累计（D0 进行中）

状态 PARTIAL

A 已锁定范围但真实来源规模不足；B 在合成 Dev/S 上完成 V0 冻结（R；M 无可归因增益）；C 已从 1,651 张匿名原图完成首次 V0 预测和独立裁判：**严格正确接管 0 页，7 个接管全部落在 A 范围之外，11 个 A 范围合格页全部被拒**，因此真实 C 安全条件未通过、D1 必然关闭。D0 的 T 布局全量正在后台执行，尚无完成结果；没有调用 0.9B、没有运行官方评分、没有合并。

## 1. 版本与范围

| 记录 | 实际值 |
|---|---|
| base_sha | `00fbddbcfcf4c73cbf0f568ab0b51fa0a5103db6` |
| measured_sha | `ded5dc614927b175fd26df683615d642557a5e47` |
| R006 来源 | PR #9 head `be156388764c4e28e227e00c302691b38af8c2d7`，第 2 次送审 PARTIAL；`full-02` 1,651 页、1,646 字节恒等、第 138 页 21 区域唯一绑定；R006 的 Z-01 可见与裁判变更已披露，隔离未认证。 |
| 任务与环境 | 任务 PR #10；实验分支 `experiment/r007-xtx` → `docs/r007`；Windows 原生 + RX 7900 XTX 为原推理平台。A/B/C 的 D0 之前阶段均未调用 0.9B；D0 布局专用运行只用本地 CPU PP-DocLayoutV4，端口 8118 无服务且未联系。 |
| 教师、学生、裁判 | 教师：本地 `models/r002/layout` 的 PP-DocLayoutV4，布局专用 PaddleOCR-VL-1.8 配置；B 的 Dev 240 页与 S 120 页各一次 V4 前向。学生：`scripts.r007.student` 的像素规则 R；M 为 10 维特征岭回归，训练 180 页/30 来源，未选中。裁判：`scripts.r007.judge` / `real_judge`，仅读生成真值/GT 做离线对比。 |
| 数据与隔离 | OmniDocBench v1.6_full GT SHA `a45cd84b…6496`；私有固定顺序 `keys.csv` SHA-256 `4e8a890f3ce02d07fcf9f5d47eaff7b92f7a068a588b658a0d892995e0d41039`；真实 1,651 张图以硬链接匿名化为 `000000..001650`，影射只在仓库外；A 只读聚合，B 合成 Dev/S 与真实分离，C 先封存完整预测再挂载 GT 裁判。 |

| 阶段 | 版本及实测 SHA | 输入/配置/输出锁摘要 | 顺序与状态 | 实际预算 |
|---|---|---|---|---|
| A 范围与成本 | `8c36c40af1c716aefa4b4371caa73433b79fc02a` | `keys.csv` SHA `4e8a890f…1039`；1,651 页、933 来源、138+1,513 续接 | A 完成；选择 A，scale_limited=true | 新推理 0、V4 0、0.9B 0、评分 0 |
| B 教师与模拟学习 | 学生冻结 `284c043874a44f6bbc7cde4427f798af3dfcb600`；后续支持 `62935f8`、`ded5dc6` | `policy-v0.json` SHA `f2cb47effa3a8d69e0bbb04ae4fb1f0b892d582cf6ce0ebf79b8f2deb9c0de5c`；Dev 240 页、S 120 页；S/Dev 来源/模板/内容 hash 无重叠 | Dev 反馈后选 R；R+M 同结果故不选；S 只评一次；合成资格阈值通过 | V4 360、0.9B 0、评分 0 |
| C 真实离线验证 | `62935f8fe0a903645b3e483a9baf91b1eddb1a9c`（V0 学生代码 `284c043` 未改） | 匿名预测 `7fce2948…96cb3a`；还原预测 `9a0663a9…52d95`；1651 行；预测封存在判分前；V* 锁 SHA `708ec8f1…45bd13` | Z→Adapt→V*锁→H/L→X/ALL；C 严格正确 0，安全失败 | 学生 1,651 页一次；V4 0、0.9B 0、评分 0；Adapt 修改 0 |
| D 布局实测、识别及评分 | `ded5dc614927b175fd26df683615d642557a5e47`（D0 T 运行中） | 布局器配置：CPU V4、deform 开、图表/印章/方向/unwarp 关、batch=1、并发=1；无 0.9B 服务 | D0 T 已启动；H 未开始；D1 **NOT_RUN** | D0 预算 1,651 页/臂，当前尚无完整结果 |

## 2. 上轮意见处理

| 来源与原问题 | 处理与证据 | 变化前后 | 限制与剩余问题 |
|---|---|---|---|
| R006 首审及收尾 | PR #9 已按 REVISE 完成离线收尾，head `be15638…`，状态 PARTIAL；台账 1,849、Z-01 可见、第二轮两个无独立证明的自然空已披露 | 旧 1,854 → 1,849；工程证据保留 | 研究 S 缺口、ZG-bind 不可估、隔离不认证仍存在 |
| A 本轮反例 | H/L 去重后 raw A 仅 2 来源、raw B 仅 3 来源，低于 30；按规则保持 A 并标 scale_limited | 未用 C 的 32 个 H/L 来源换范围 | 真实 A 页只有 11 个；上限 11.7165 ms/页只是历史投影 |
| B 本轮反例 | R0 在 Dev 选择集把 30/30 复杂负例全部误接管；R 正确拒绝 30/30、严格正例 30/30；M/R+M 与 R 相同，不能证明 M 增益 | R0 120 个负例误接管（全 Dev）→ R 0 误接管；选中 R | S 是程序生成、同生成器语法，不能把合成成功外推真实分布 |
| C 本轮反例 | 真实首测 0 个严格正确；7 页被接管但全部不在 A 范围（Z 2、H 3、L 2）；11 个 raw A 合格页全被拒 | 合成 positive 60/60 严格正确 → 真实严格正确 0/1651；Adapt 无改动 | C 安全失败，D1 被闸门永久关闭；历史教师比较待 D0 |
| 本轮调整 | B 之后学生/策略不再改动；C 先封存再裁判；V*=V0 零修改 | 真实推理/评分预算未越界 | D0 T 仍运行；D1 无授权执行条件 |

## 3. 配对结果

### A · 范围和理论成本

| 范围 | 原始块页数/active 页数 | 全体来源数 | 计时有效页 | 布局累计秒 | P50/P95 布局毫秒 | 理论上限 | 每页可承受额外毫秒 |
|---|---:|---:|---:|---:|---:|---|---:|
| 全集（仅分母） | 1,651 / 1,651 | 933 | 1,651 | 2,766.336 | 逐页值见 `results.json` | N/A | N/A |
| A 正文（选中） | 11 / 11 | 2（H/L） | 11 | 19.344 | 1,766 / 1,844 | Ls/L 0.6993%；Ls/E 0.1731% | 11.7165 |
| B 正文+页码 | 12 / 12 | 3 | 12 | 20.953 | 1,765 / 1,844 | 0.7574%；0.1875% | 12.6911 |
| C 正文+页码+页眉页脚标题 | 213 / 213 | 51 | 213 | 354.017 | 1,656 / 1,813 | 12.7973%；3.1674% | 214.4258 |

A 的 1,651 页原始 V4 字段：47,011 个原始框，坐标/类别/置信/四点各 47,011，顺序只有 39,626（2 页缺 order 事件）；合并后 34,322 个 blocks、30,577 个 crop entries、34,263 个 order blocks；零框页 1、零块页 1；布局与端到端计时均 1,651/1,651 可用；warp 参数存在 1,651 页、非零 1,651 页、记录 `use_layout_deform=true` 1,651 页；输入尺寸 1,651 页。前 138 页 / 后 1,513 页：原始框 1,907/45,104，合并 blocks 1,163/33,159，crop entries 1,124/29,453，布局耗时 213,582/2,552,754 ms。缺字段与真实为空分开；不从 Markdown 反推教师。以上是历史 R006 离线投影，不是实测节省。

### B · 教师示范、模拟开发与资格检查

数据审计：Dev 240 页/40 来源；S 120 页/120 独立程序来源（60 正、60 负）；Dev↔S source 重叠 0、template SHA 重叠 0、content SHA 重叠 0。正例只在 A 范围：single_column、仅 text_block 正文；负例覆盖 double_column、borderless_table、ruled_table、title_header_footer、display_formula、image_text、skewed、page_number_trap。生成器、字体许可和随机种子均为本地程序；真实样本未进入合成 Dev/S。

| 数据/版本 | 页/来源 | 学生严格正确/适用 | 复杂误接管/复杂页 | 不当退回 | 严重损害 |
|---|---|---:|---:|---:|---:|
| Dev 全量 R0 | 240/40 | 120 正例严格 / 120 | 120/120 全误接管 | 0 | 120 个范围外接管 |
| Dev 全量 R（选中 V0） | 240/40 | 120/120 | 0/120 | 0 | 0 |
| Dev 全量 R+M | 240/40 | 120/120 | 0/120 | 0 | 0（与 R 相同，不加分） |
| Dev 选择集（来源 015–019）R0 | 60/10 | 正例 30/30 严格；负例 30/30 误接管 | 30/30 | 0 | 30 |
| Dev 选择集 R | 60/10 | 30/30 严格；负例 30/30 正确拒绝 | 0/30 | 0 | 0 |
| Dev 选择集 R+M | 60/10 | 30/30 严格；负例 30/30 正确拒绝 | 0/30 | 0 | 0（M 无 veto） |
| S（冻结 R，唯一一次） | 120/120 | 正例 **60/60** 严格；负例 60/60 正确拒绝 | **0/60** | 0 | 0 |

教师 V4 对生成真值（块级 IoU≥0.5、同粗类映射）：Dev 240 页教师有框 239 页、原始框 917、GT 948、匹配 748、额外框 169，召回 0.7890、精度 0.8157；正例教师严格页 119/120。S 120 页教师有框 119 页、原始框 466、GT 478、匹配 378、额外框 88，召回 0.7908、精度 0.8112；正例教师严格页 59/60。V4 标签映射计数保留未映射键；教师不是 GT，未用教师输出训练或路由 C。

M：训练仅用 Dev 来源 000–014（180 页、30 来源，模型 SHA `7c42427c…82ee`）；R 已在选择集上严格 30/30、误接管 0，R+M 结果完全相同（M 在 R 接管页无 veto，分数最小 0.627、最大 1.174）；按 TASK 保留 R，不保留 M。S 合成资格：S_sources 120、正例来源 60、负例来源 60、正例严格正确 60、S_taken 60、S_bad_accepts 0，接管正确率 100%，严重错误/未知 0；**只按程序阈值通过**，但 S 与 Dev 共享生成器语法，不能当作真实分布独立测试。

### C · 真实页首测、适应与回归

冻结学生 `284c043`、策略 `f2cb47e…0de5c`。真实页以 1,651 张匿名硬链接输入，预测首次写入封存 SHA `7fce2948…96cb3a`；恢复原键后独立裁判按以下顺序读取；每个接管页在范围外均记错（不能把表面重合当成功）。预测端未读 GT/来源/教师输出。

| 切片 | 页/来源 | 接管 | 严格成功/接管 | 严格成功/全部 | 范围外接管 | A 合格页被拒 | 正确拒绝 |
|---|---|---:|---:|---:|---:|---:|---:|
| Z | 382/298 | 2 | 0/2 | 0/382 | 2 | 0（Z 无 raw A） | 380 |
| Adapt | 47/34 | 0 | N/A | 0/47 | 0 | 0 | 47 |
| H | 739/397 | 3 | 0/3 | 0/739 | 3 | 10 | 726 |
| L | 419/200 | 2 | 0/2 | 0/419 | 2 | 1 | 416 |
| HL | 1,158/597 | 5 | 0/5 | 0/1158 | 5 | 11 | 1,142 |
| X | 64/4 | 0 | N/A | 0/64 | 0 | 0 | 64 |
| **ALL** | **1,651/933** | **7** | **0/7** | **0/1,651** | **7** | **11** | **1,633** |

真实学生 7 个接管全部是范围外误接管，0 个严格正确，来源成功 0；11 个 raw A 合格页全部不当退回。学生预测耗时总计 385,907 ms，模型调用 V4=0、0.9B=0、官方评分=0。Z 之后 Adapt 0 个接管、无正例可行动信号，0 次策略修改；V*=V0 锁（SHA `708ec8f1…45bd13`），不称适应成功。H/L 在锁后揭盲：严格成功与成功来源均为 0。历史 V4 的严格教师比较因 R006 顺序字段缺失保持未知，D0 的同期 T 将另列，绝不补写成 C 的历史教师成绩。R006 已有历史曝光，C 不称全新独立数据。

### D · 本机真实调用与端到端

D0 T 已按 `ded5dc6` 的布局器启动（CPU V4、deform 开、图表/印章/方向/unwarp 关、batch=1/并发=1），H 未开始；尚无完成页数、布局秒、内存或配对结果，全部填 null/N/A，不把 A 的旧事件时间当 D0 时钟。D1 未运行（NOT_RUN），因为真实 C 严格正确=0、7 个范围外接管和 11 个合格页被拒已使其安全条件不成立；0.9B 请求=0，官方全量评分=未调用。D0 完成后将按 T/H 实际执行数、耗时、内存与 gate.py 再补；当前不能声称 D0 通过或 D1 有预算可用。

## 4. 本轮验收

| 阶段与判据 | 事前标准/版本 | 实测值与分母 | 通过/未知 | 下一步 |
|---|---|---|---|---|
| A1 清单 | 1,651 唯一页、933 来源、138+1,513、keys 封存 | 1,651/933/0 缺重；138+1,513；keys SHA `4e8a890f…1039` | 通过 | 已锁定 A |
| A2 范围 | H+L 原始 A/B 来源数规则 | raw A 2、raw B 3；选 A；scale_limited=true | 规则通过、规模不足 | 不换 C |
| A3 上限 | 计时覆盖齐全 | 1,651 对分母；Ls/L=0.6993%，Ls/E=0.1731%，11.7165 ms/页 | 完成历史投影 | 非实测收益 |
| A4 首帖 | 完整七节、无外传 | A 报告已发布并回读 VERIFIED | 完成 | 本累计稿覆盖 |
| B Dev/S | 合成 Dev≤240、S 120 新来源、只评冻结版一次 | Dev R 120/120 正例严格、0/120 误接管；S 60/60、0/60；M 无增益 | **合成通过，真实外推不成立** | 学生已冻结，进入 C |
| C 首测与安全 | 真实 GT、隔离、V0 冻结 | ALL 严格 0/1651；7/7 接管在 A 外；11/11 合格页被拒；V*=V0 | **未通过** | D1 关闭；D0 仅诊断 |
| D0 / D1 | D0 两臂各 1,651；D1 全部 gate 条件 | D0 T 运行中；H 未开始；0.9B 0 | **未知 / NOT_RUN** | 等 D0 收尾；不降低门槛 |

预算：A 0 推理；B V4 360（Dev 240 + S 120）、0.9B 0、评分 0；C 学生 1,651 页一次、V4 0、0.9B 0、Adapt 修改 0、V*=V0；D0 仅布局 T 运行中，H 与 D1 未启动，0.9B 0。没有把 R006 旧额度结转，没有改 P0 默认、没有合并、没有进入 R008。

## 5. 复现与原始证据摘录

以下为离线/布局专用命令格式，私有路径用占位；每个 PowerShell 命令检查退出码。D0 期间端口 8118 无监听，未调用 0.9B。

```powershell
$P = '<Python 3.11+ with numpy/Pillow/PaddleOCR/PaddleX>'
$J = '<private r006-judge>'; $R7 = '<private r007-private>'; $GT = '<OmniDocBench.json>'
# B: 生成合成数据，教师 V4（约 360 次布局前向，0 次 VLM 请求）
& $P -B -X utf8 -m scripts.r007.synthetic --which dev --out "$R7/synthetic/dev"
& $P -B -X utf8 -m scripts.r007.synthetic --which S --out "$R7/synthetic/S"
& $P -B -X utf8 -m scripts.r007.teacher --images-dir "$R7/synthetic/dev/images" --out "$R7/teacher/dev-teacher.jsonl" --model-dir "$ASSETS/layout"
& $P -B -X utf8 -m scripts.r007.teacher --images-dir "$R7/synthetic/S/images" --out "$R7/teacher/S-teacher.jsonl" --model-dir "$ASSETS/layout"
# 学生 R/R0/RM 预测、M 训练与 Dev/S 评分
& $P -B -X utf8 -m scripts.r007.predict --images-dir "$R7/synthetic/dev/images" --out "$R7/dev-pred-R.jsonl" --policy r
& $P -B -X utf8 -m scripts.r007.train_m --truth "$R7/synthetic/dev/truth.jsonl" --images-dir "$R7/synthetic/dev/images" --out "$R7/m-model.json"
# C: 匿名 staging、单次预测、先封存再还原/裁判
& $P -B -X utf8 -m scripts.r007.c_stage stage --plan "$J/full-02-plan.json" --manifest "$J/plan/private.json" --images-dir "$IMAGES" --out-dir "$R7/c-stage" --map "$R7/c-map.json"
& $P -B -X utf8 -m scripts.r007.predict --images-dir "$R7/c-stage" --out "$R7/c-stage/pred-anon.jsonl" --policy r
& $P -B -X utf8 -m scripts.r007.c_stage restore --anon "$R7/c-stage/pred-anon.jsonl" --map "$R7/c-map.json" --out "$R7/C-pred-V0-restored.jsonl"
& $P -B -X utf8 -m scripts.r007.real_judge --manifest "$J/plan/private.json" --gt $GT --predictions "$R7/C-pred-V0-restored.jsonl" --view Z --out "$R7/c-Z.json"
& $P -B -X utf8 -m scripts.r007.real_judge --manifest "$J/plan/private.json" --gt $GT --predictions "$R7/C-pred-V0-restored.jsonl" --view Adapt --out "$R7/c-Adapt.json"
# V* 锁后：H、L、HL、X、ALL 同命令依次运行；D0 布局专用
& $P -B -X utf8 -m scripts.r007.layout_runner --arm T --plan "$J/full-02-plan.json" --manifest "$J/plan/private.json" --images-dir "$IMAGES" --assets "$ASSETS" --warmup-dir "$R7/warmup3" --out "$R7/d0/T.jsonl"
```

退出码：A inventory/self-test/配对与 A 审计 0；B teacher 进程 0、Dev/S 预测 0、train_m 0；C 预测 0、restore 0、Z/Adapt/H/L/HL/X/ALL 裁判 0；D0 T 进程启动 0、暂无最终退出。关键摘要：

```text
A keys.csv=4e8a890f3ce02d07fcf9f5d47eaff7b92f7a068a588b658a0d892995e0d41039; L=2766336ms E=11176723.36ms Ls=19344ms
B data: dev 240p/40s; S 120p/120s (60 pos/60 neg); overlap source/template/content=0/0/0
B teacher: Dev raw917 match748/948 extra169; S raw466 match378/478 extra88
B student: Dev R strict120/120 bad0; R0 bad120; S R strict60/60 bad0; M scores min0.627 max1.174 veto0
C seal anon=7fce2948e5e286bab1cb4dd622f351aad1c5ca134fd4b3eccb7069323296cb3a rows=1651
C views: Z 2 take/0 strict/2 outside; Adapt 0; H 3/0/3 with 10 eligible refused; L 2/0/2 with 1 refused; X 0; ALL 7/0/7 and 11 refused
C vstar lock=708ec8f13663e63f2f2fd6761ebc8fffd1003c336db178e4e7fb21712e45bd13; modifications=0
D0 T started; no completion result in this edition
```

R007 单测 9 项 OK、support 19 项 OK、paired support 8 项 OK（在 `ded5dc6` 干净代码上运行）；C 代码在 `62935f8` 上干净预测。

## 6. 失败与反例

**A 规模反例。** H/L 原始 A 仅 2 来源、B 仅 3 来源，不能支持 30 来源外推；A 的 11.7 ms/页是历史理论单页预算。**V4 字段反例。** 47,011 个原始框有 7,385 个缺顺序、2 页无 order 事件、1 页原始零框；没有填 0 或反推。**B 合成反例。** R0 误接管全部 120 个负例，被 R 的规则硬拒绝修正；M/R+M 完全重复 R，不能声称 M 有贡献；S 是本任务程序生成的 120 个新来源，模板/内容/来源哈希不相交，但与 Dev 共享生成语法，真实分布不代表通过。**C 真实反例（最重要）。** 规则在合成上 60/60 正例严格、0 负例误接管，真实却 0/1651 严格成功；7 个接管（Z 2、H 3、L 2）全部越过 A 范围，11 个 A 范围合格页全被拒。它说明合成规则与真实版面分布存在严重域差异；不能把 S 通过当作可接管，更不能据此启动 0.9B 或 D1。**D0/D1 边界。** D0 T 运行中，H/D1 未执行；D1 NOT_RUN 是安全条件失败的结论，不是运行失败。**R006 继承。** R006 的 Z-01 提前可见与隔离降级未消除；所有真实研究结论仍受其限制。

## 7. 结论与下一步

A 给出可核历史范围上限（A 选中、2 个 H/L 来源、scale_limited，0.6993% 布局/0.1731% 端到端理论上限）；B 在合成 Dev 选出简单 R，S 的 60/60 正例与 0 负例误接管通过但仅合成；C 真实首测严格正确为 0/1651，全部接管在 A 外且所有合格页被拒，真实安全条件失败。V*=V0 零修改，无适应成功；D1 不启动，0.9B 与官方评分调用为 0。D0 正在执行 T 的布局计时，完成后补充 T/H 实测、计时覆盖和 gate.py；在此之前 D0 未完成、D1 明确 NOT_RUN。等待审阅；不合并、不改默认、不启动 R008。
