# R007 · 单栏正文布局替换 · A–D0 阶段累计（D1 NOT_RUN）

状态 PARTIAL

A 已锁定范围但真实来源规模不足；B 在合成 Dev/S 上冻结 V0（R；M 无可归因增益）；C 在 1,651 张真实页上严格正确接管 0 页、7 个接管全部在 A 范围之外、11 个 A 范围合格页全部被拒，真实安全条件失败。D0 以布局模块串行跑完 T、H 各 1,651 页：两臂均为 ok 1,157、error 493、no_crop 1，494 个页至少在一条臂上存在技术失败；H 仅接管 7 页（0 严格正确、全部范围外）且继承同一 V4 错误。T 计时误含学生预判，扣除该开销后 D0 净时间为负；T/回退最终几何也未落盘，无法按包协议独立裁判。因此 D0 不合格，D1 **NOT_RUN**，0.9B 请求和官方全量评分均为 0。本轮没有合并、没有改默认、没有启动 R008。

## 1. 版本与范围

| 记录 | 实际值 |
|---|---|
| base_sha | `00fbddbcfcf4c73cbf0f568ab0b51fa0a5103db6` |
| measured_sha | `8c739e48de16954d942efae1d967b4fe48f02e8c`（离线 D0 审计代码；真实布局实测为 `ded5dc614927b175fd26df683615d642557a5e47`，C 真实首测为 `62935f8fe0a903645b3e483a9baf91b1eddb1a9c`） |
| R006 来源 | PR #9 head `be156388764c4e28e227e00c302691b38af8c2d7`，第 2 次送审 PARTIAL；`full-02` 1,651 页、1,646 字节恒等、第 138 页 21 区域唯一绑定；R006 的 Z-01 可见与裁判变更已披露，隔离未认证。研究状态不是 ACCEPT。 |
| 任务与环境 | 任务 PR #10 head `00fbddbcfcf4c73cbf0f568ab0b51fa0a5103db6`；实验分支 `experiment/r007-xtx` → `docs/r007`；Windows 原生 + RX 7900 XTX 为原推理平台。D0 只调用本地 CPU PP-DocLayoutV4，端口 8118 无监听、无 llama-server，0.9B 识别请求为 0。 |
| 教师、学生、裁判与审计 | 教师：本地 `models/r002/layout` 的 PP-DocLayoutV4（布局专用 PaddleOCR-VL-1.8 配置）；B 正式 Dev 240 页、S 120 页各一次 V4 前向。学生：`scripts.r007.student` 的像素规则 R；M 为 10 维特征岭回归，训练 180 页/30 来源，未选中。裁判：`scripts.r007.judge` / `real_judge`；D0 离线审计：`scripts.r007.d0_eval`（`8c739e48…`）复算学生决定、比对 C 封存预测、生成私有 CSV 与 gate 事实。 |
| 数据与隔离 | OmniDocBench v1.6_full GT SHA-256 `a45cd84b04ad8b793e775089640e6b681209abea33ead54c1828ddca35fae496`；私有固定顺序 `keys.csv` SHA-256 `4e8a890f3ce02d07fcf9f5d47eaff7b92f7a068a588b658a0d892995e0d41039`；真实 1,651 张图以硬链接匿名化为 `000000..001650`，映射只在仓库外；A 只读聚合，B 合成 Dev/S 与真实分离，C 先封存完整预测再挂载 GT 裁判。D0 沿用同序真实图与既有 R006 full-02 清单。**R007 未实现 BUDGET 要求的本轮唯一活动 OS 文件锁或 SQLite 槽台账，只有追加日志与仓库外保存的输出；这是本轮明确披露的协议缺口。** |

| 阶段 | 版本及实测 SHA | 输入、配置、代码与输出锁摘要 | 起止与状态 | 实际模型调用/预算 |
|---|---|---|---|---|
| A 范围与成本 | `8c36c40af1c716aefa4b4371caa73433b79fc02a` | `keys.csv` SHA `4e8a890f…1039`；1,651 页、933 来源、138+1,513 续接 | 完成；选择 A，`scale_limited=true` | 新推理 0、V4 0、0.9B 0、评分 0 |
| B 教师与模拟学习 | 学生冻结 `284c043874a44f6bbc7cde4427f798af3dfcb600`；支持提交 `62935f8`、`ded5dc6` | `policy-v0.json` SHA `f2cb47effa3a8d69e0bbb04ae4fb1f0b892d582cf6ce0ebf79b8f2deb9c0de5c`；Dev 240 页、S 120 页；来源/模板/内容 hash 无重叠 | Dev 反馈后选 R；R+M 与 R 相同故不选；S 只评一次；合成资格阈值通过 | 正式 V4 360（Dev 240 + S 120）**加 4 次教师冒烟，实际 364，超上限 4**；0.9B 0、评分 0 |
| C 真实离线验证 | `62935f8fe0a903645b3e483a9baf91b1eddb1a9c`（V0 学生代码 `284c043` 未改） | 匿名预测 SHA `7fce2948e5e286bab1cb4dd622f351aad1c5ca134fd4b3eccb7069323296cb3a`；还原预测 SHA `9a0663a936d8a7c5ef2fe784d011bbde358b3e43c815cb3baf7eb02bfef52d95`；1,651 行；预测封存在判分前；V* 锁 SHA `708ec8f13663e63f2f2fd6761ebc8fffd1003c336db178e4e7fb21712e45bd13` | Z→Adapt→V*锁→H/L→X/ALL；严格正确 0，安全失败 | 学生 1,651 页一次；V4 0、0.9B 0、评分 0；Adapt 修改 0 |
| D 布局实测、识别及评分 | D0 运行 `ded5dc614927b175fd26df683615d642557a5e47`；D0 离线审计 `8c739e48de16954d942efae1d967b4fe48f02e8c` | T/H 各 1,651 页，独立串行，CPU PP-DocLayoutV4，deform 开、图表/印章/方向/unwarp 关、batch=1、并发=1；D0 CSV SHA `ae5cfe125f5304cedeb789cf72f514a0851226567143edcf8c6bce5fb0bc7119`；gate 事实 SHA `f98e4f8fbf54d409204fa3e7f24fbdb6a01f5cdf08b457e08732ab14aa711996` | T 于 2027-01-01 00:48–01:39 UTC，H 于 01:39–02:31 UTC；T→H；两臂有系统性错误，D1 NOT_RUN | D0 正式 V4 1,651+1,644；预热 3+0；额外真实页 6；合计 3,304（总上限 4 以内，但两臂真实页槽分别超出 4/2）；D1 未启动、0.9B 0、官方评分 0 |

## 2. 上轮意见处理

| 来源与原问题 | 处理、证据或反例 | 变化前后 | 限制与剩余问题 |
|---|---|---|---|
| R006 首审及收尾 | PR #9 已按 REVISE 完成离线收尾，head `be15638…`，状态 PARTIAL；台账 1,849、Z-01 可见、第二轮两个无独立证明的自然空已披露 | 旧 1,854 → 1,849；工程证据保留 | 研究 S 缺口、ZG-bind 不可估、隔离不认证仍存在 |
| A 本轮反例 | H/L 去重后 raw A 仅 2 来源、raw B 仅 3 来源，低于 30；按规则保持 A 并标 `scale_limited` | 未用 C 的 32 个 H/L 来源换范围 | 真实 A 页只有 11 个；11.7165 ms/页只是历史投影 |
| B 本轮反例 | R0 在 Dev 选择集把 30/30 复杂负例全部误接管；R 正确拒绝 30/30、严格正例 30/30；M/R+M 与 R 相同，不能证明 M 增益 | R0 在 Dev 全量 120 个负例误接管 → R 为 0；选中 R | S 与 Dev 共用程序生成语法，只能算合成门槛通过；另发现教师冒烟对两个 Dev 负例复跑，V4 实际 364 超上限 4 |
| C 本轮反例 | 真实首测严格正确 0/1,651；7 个接管（Z 2、H 3、L 2）全部在 A 外；11 个 raw A 合格页全部被拒 | 合成正例 60/60 严格 → 真实严格 0/1,651；Adapt 无改动 | C 安全失败，D1 被闸门关闭；历史教师缺项不补写 |
| D0 本轮反例（新增） | T/H 各 1,651 页相同状态：ok 1,157、`empty crop block` 493、no_crop 1；H 接管 7 页，全部是 C 的 7 个范围外页，严格 0、成功来源 0；T 计时误含学生预判；T/回退最终几何未保存；gate 退出 3、`arithmetic_pass=false` | 生成集 S 60/60 → 真实 C/D0 接管 0/7；原始 D0 净节省 +7.156 s（95% 区间跨零）在扣除 T 臂不应有的学生预判后为 −369.523 s | D0 不合格，D1 NOT_RUN；不在 R007 内修复、重跑或使用 D1 额度 |
| 本轮调整 | B 之后冻结学生与策略，C 零修改 V*=V0；D0 只接线与布局计时，未调用识别/评分；D0 后新增的 `d0_eval` 仅做离线复核，不回写预测 | 学生、阈值、政策未改；V4 实际调用与额外冒烟全部列入预算 | 缺少本轮持久槽台账；D0 两臂含技术失败；无法给出合格 D0 严格率或官方质量 |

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

教师 V4 对生成真值（块级 IoU≥0.5、同粗类映射）：Dev 240 页教师有框 239 页、原始框 917、GT 948、匹配 748、额外框 169，召回 0.7890、精度 0.8157；正例教师严格页 119/120。S 120 页教师有框 119 页、原始框 466、GT 478、匹配 378、额外框 88，召回 0.7908、精度 0.8112；正例教师严格页 59/60。V4 标签映射计数保留未映射键；教师不是 GT，未用教师输出训练或路由 C。B 正式 V4 调用为 360；另有两次 Dev 冒烟各 2 页、每页一次的重复前向，共 4 次，实际 364（详见第 4、6 节）。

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

真实学生 7 个接管全部是范围外误接管，0 个严格正确，来源成功 0；11 个 raw A 合格页全部不当退回。学生预测耗时总计 385,906.99 ms，模型调用 V4=0、0.9B=0、官方评分=0。Z 之后 Adapt 0 个接管、无正例可行动信号，0 次策略修改；V*=V0 锁（SHA `708ec8f1…45bd13`），不称适应成功。H/L 在锁后揭盲：严格成功与成功来源均为 0。R006 已有历史曝光，C 不称全新独立数据。

### D · 本机真实调用与端到端

D0 在 `ded5dc6` 的布局专用 runner 上串行运行 T、H 两臂；端口 8118 无监听，无 llama-server，0.9B 请求为 0。两臂均跑完 1,651 页，但**均出现 493 个 `empty crop block` 错误和 1 个 `no_crop` 页**，因此技术失败不是接管子集的偶发问题。下表时间来自主日志（每页从原图读入到布局/裁剪列表完成），单位秒；D0 不运行识别，故没有端到端识别时间或有效显存采样，全部写 null/N/A。

| 阶段/版本 | 页数及失败 | 接管/回退/重试 | V4 调用（正式，另有预热/额外） | 0.9B 请求 | 布局总秒 / P50 / P95 ms | 端到端 | 显存/工作集峰值 |
|---|---|---:|---:|---:|---|---|---|
| T（`ded5dc6`） | 1,651；ok 1,157 / error 493 / no_crop 1 | 接管 0 / 回退 1,651 / 救援重试 0 | 正式 1,651；预热 3 次；额外 4 次 | 0 | 3,070.960519 / 1,764.4832 / 2,253.5414 | N/A（无识别） | 未采样；null |
| H（`ded5dc6`） | 1,651；ok 1,157 / error 493 / no_crop 1 | 接管 7 / 回退 1,644 / 救援重试 0 | 正式 1,644；预热 0 次；额外 2 次 | 0 | 3,063.804025 / 1,767.3045 / 2,270.6031 | N/A（无识别） | 未采样；null |
| H−T | 同页 1,651 对 | 接管差 7 / 回退差 7 | 正式调用减少 7（1−H/T=0.004240，7/1,651） | 0 | 原始净省 +7.156494 s；扣除 T 误含预判后净省 −369.522518 s | N/A | 未采样 |

**计时口径的独立问题。** runner 在分支前对 T 也调用了 `student.decide`，而任务要求 T 直接走 V4。T 的学生预判累计 `376.679012 s`；H 的学生预判累计 `376.488292 s`（H 本应包含，不扣除）。原始日志因此把本应在 T 中省略的开销同时加到两臂；原始总和比较得出 +7.156494 s、速度比 1.002336，只在 7 个被 H 接管的页省下 V4。作为事后诊断，从 T 中减去其测到的学生预判开销得到 T-direct 2,694.281507 s，对比 H 3,063.804025 s，净省 **−369.522518 s**、速度比 **0.879391**。这不是重新测量的 T，但足以否定“原始正值就是部署收益”；即使按原始值，1−H/T 在页级波动下也不稳健。原始净省的 933 来源 bootstrap 95% 区间为 [−0.956, +16.206] s；调整后为 [−520.428, −267.800] s（933 来源、10,000 次重采样、种子 20270101、无效 0 次；百分位 2.5/97.5）。原始区间跨零，不能表述为显著收益；调整后的点估计和区间均为负。H 的 P50/P95 反而略高于 T。

**严格裁判与路由一致性。** 离线审计在干净提交 `8c739e48…` 上重算 1,651 张原图的 `student.decide` 输出：与 H 封存日志的 `decision_sha256` 不一致 0 页，与 C 封存预测的 `take/reason/blocks/risk/geometry` 不一致 0 页，1,651 张图像 SHA 全部核验通过；H 的 7 个实际接管页与 C 的 7 个封存接管页完全相同。H 的 7 个接管全部不在 A 范围，0 个严格正确、0 个成功来源；这与 C 的失败相同，不能把“接管数存在”当作独立成功。门禁给 HL 接管 5 页/4 来源、严格成功 0、严重风险未知 5；ALL 接管 7 页/6 来源，严重风险未知 7。T 和 H 回退页的最终布局几何均未被 runner 落盘，审计只能把它们标为未判定的 `?`；没有补造教师或学生结果。1 个 no_crop 页在 X 组、GT 非 ignore 对象 6 个，不能按自然空处理。

**D0 事实与 D1 门禁（`task/R007/support/gate.py`）。** 使用同一 1,651 页固定清单和私有 D0 CSV 复算。事实中：`lineage_checked=true`、`ledger_reconciled=true`（**仅 R006 交接**）、`baseline_trusted=true`、`pr9_verified=true`、`scope_locked=true`、`policy_consistent=true`、`C_first_sealed=true`、`C_final_sealed=true`、`dev_protected=true`、`S_before_real=true`；`scorer_ready=false`、`budget_locked=false`、`isolation_verified=false`、`recovery_frozen=false`、`C_final_safe=false`、`D0_complete=false`。数值为 S_sources 120、S_positive 60、S_negative 60、S_correct 60、S_taken 60、S_bad_accepts 0、D0_T_calls 1,651、D0_H_calls 1,644、D0_rescues 0、D0_technical_failures 494、D0_new_critical 0、D0_unresolved_new_risk 1,651。gate 退出码 3，`arithmetic_pass=false`，失败项为 `scorer_ready`、`budget_locked`、`isolation_verified`、`recovery_frozen`、`C_final_safe`、`D0_complete`、`D0_technical_failures`、`D0_unresolved_new_risk`、`all:quality`、`all:critical`、`all:unknown`、`HL:quality`、`HL:critical`、`HL:unknown`、`HL sources`。该脚本只做算术核对，不启动任何模型或授予预算。

**D1 与官方质量。** D1 **NOT_RUN**。硬性原因相互独立：C 最终安全为 false（严格 0、7 个范围外接管、11 个 A 合格页被拒）；D0 两臂技术和未决风险不符合零容忍，且 T/回退几何缺失使严格裁判不完整；原始 D0 速度区间跨零，计入 T 误含预判后为负；T 边界违反预注册；R007 没有持久槽台账，B 超 V4 上限 4、D0 两臂实际页槽分别超 4/2；R007 未重新核验评分器与恢复冻结；R006 隔离仍未认证。0.9B 请求 0、官方全量评分调用 0；六项官方指标、端到端时间和显存均为 N/A/null，不给估算值，不使用 D1 未用额度（至多 3,308 个整页尝试含 6 次预热，实际 0）。

## 4. 本轮验收

| 阶段与判据 | 事前标准/版本 | 实测值与分母 | 通过/未通过/未知 | 下一步 |
|---|---|---|---|---|
| A1 清单 | 1,651 唯一页、933 来源、138+1,513、keys 封存 | 1,651/933/0 缺重；138+1,513；keys SHA `4e8a890f…1039` | 通过 | 已锁定 A |
| A2 范围 | H+L 原始 A/B 来源数规则 | raw A 2、raw B 3；选 A；`scale_limited=true` | 规则通过、规模不足 | 不换 C |
| A3 上限 | 计时覆盖齐全 | 1,651 对分母；Ls/L=0.6993%，Ls/E=0.1731%，11.7165 ms/页 | 完成历史投影 | 非实测收益 |
| A4 首帖 | 完整七节、无外传 | A–C 累计稿已发布并回读 VERIFIED；本轮继续累计 | 完成 | 本稿覆盖前版 |
| B Dev/S | 合成 Dev≤240、S 120 新来源、只评冻结版一次 | Dev R 120/120 正例严格、0/120 误接管；S 60/60、0/60；M 无增益 | **合成通过，真实外推不成立** | 学生冻结，进入 C |
| B 预算 | Dev≤240 + S≤120，每页 V4 至多一次，总≤360 | 正式 360；两次 Dev 冒烟复跑两个页面，实际 364 | **未通过（超 4）** | 记录，不挪用后续额度 |
| C 首测与安全 | 真实 GT、隔离、V0 冻结 | ALL 严格 0/1,651；7/7 接管在 A 外；11/11 合格页被拒；V*=V0 | **未通过** | D1 关闭；D0 仅诊断 |
| C 封存与版本 | 先封存再揭盲、V* 锁、策略一致 | 匿名/还原 SHA 与 V* 锁均匹配；审计重算 1,651 页与 C 的五个判定字段一致 0 差异 | 通过 | 保留历史失败与限制 |
| D0 T/H 完整性 | 两臂各 1,651、同序、无技术失败、可严格裁判 | 两臂各 1,651，但 T/H 均 error 493、no_crop 1；union 494；T/回退几何未落盘；T 预判混入 | **未通过/不完整** | D1 关闭；不重跑占页 |
| D0 调用与时间 | T 全页各一次 V4，H 仅回退调用，总时间下降且区间不跨零 | 正式 V4 T 1,651/H 1,644；H/T=0.996→耗时比 1.002336（区间跨零）；扣除 T 预判后 0.879391 且净负；额外调用见预算 | **未通过** | 记录为受损运行 |
| D0 gate | 所有事实与两视图严格/严重/来源条件 | gate exit 3，`arithmetic_pass=false`，15 项失败；ALL/HL 严格 0；技术失败 494；未决风险 1,651 | **未通过** | D1 未运行 |
| D1 | 只在全部 gate 条件满足后跑完整 T/H 官方评分 | **NOT_RUN**；0.9B 0、V4 0、官方评分 0；六项 N/A、时间 N/A | 未运行 | 等主审；不以调阈值/缩水/重跑补过 |

**预算对账。** A 新推理 0；B 正式 V4 360（Dev 240 + S 120）+ 教师冒烟 4 = **364**，0.9B 0、评分 0；C 学生 1,651 页一次、V4 0、0.9B 0、评分 0、Adapt 修改 0；D0 正式 V4 T 1,651 + H 1,644 = 3,295，预热 T 3 + H 0 = 3，额外两次真实页冒烟/原型 T 4 + H 2 = 6，合计 **3,304**（D0 名义总 V4 上限 3,308 以内）；但两臂正式各 1,651 真实页槽已用满，额外真实页使 T 实际页槽 1,655、H 1,653，**分别超 4/2**。R007 实际 V4 总和 3,668，恰好等于 B 与 D0 名义上限之和，但这是 B 超 4、D0 总调用少 4 的巧合，不消除任何分阶段/分臂超限。D1 未启动，D1 额度未使用。没有把 R006 旧额度结转，没有改 P0 默认、没有合并、没有进入 R008。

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
# V* 锁后：H、L、HL、X、ALL 同命令依次运行
# D0：T 与 H 各一次，合成预热三张，禁止并发
& $P -B -X utf8 -m scripts.r007.layout_runner --arm T --plan "$J/full-02-plan.json" --manifest "$J/plan/private.json" --images-dir "$IMAGES" --assets "$ASSETS" --warmup-dir "$R7/warmup3" --warmup-count 3 --out "$R7/d0/T.jsonl"
& $P -B -X utf8 -m scripts.r007.layout_runner --arm H --plan "$J/full-02-plan.json" --manifest "$J/plan/private.json" --images-dir "$IMAGES" --assets "$ASSETS" --warmup-dir "$R7/warmup3" --warmup-count 3 --out "$R7/d0/H.jsonl"
# D0 离线审计（不运行 V4/0.9B）；输出私有 CSV、事实和摘要
& $P -B -X utf8 -m scripts.r007.d0_eval --plan "$J/full-02-plan.json" --manifest "$J/plan/private.json" --keys "$R7/keys.csv" --images-dir "$IMAGES" --t-log "$R7/d0/T.jsonl" --h-log "$R7/d0/H.jsonl" --c-pred "$R7/C-pred-V0-restored.jsonl" --c-anon "$R7/c-stage/pred-anon.jsonl" --c-seal "$R7/c-seal.txt" --vstar-lock "$R7/c-vstar-lock.json" --policy "$R7/policy-v0.json" --s-pred "$R7/S-pred-R.jsonl" --c-all "$R7/c-ALL.json" --results "reports/r007/results.json" --b-stage "$R7/b-stage.json" --gt $GT --out "$R7/d0/d0-eval.json" --rows-out "$R7/d0/D-all.csv" --hl-rows-out "$R7/d0/D-HL.csv" --facts-out "$R7/d0/d0_facts.json" --verify-images
# gate 必须使用私有 d0_facts.json 的实际 SHA-256
& $P -B -X utf8 task/R007/support/gate.py --facts "$R7/d0/d0_facts.json" --facts-sha256 $FactsDigest --manifest "$R7/keys.csv" --rows "$R7/d0/D-all.csv"
```

退出码：A inventory/self-test/配对与 A 审计 0；B teacher 进程 0、Dev/S 预测 0、train_m 0；C 预测 0、restore 0、Z/Adapt/H/L/HL/X/ALL 裁判 0；D0 T/H 进程均 0，D0 离线审计 0，gate **3**（事实与质量条件未通过，不是脚本错误）。关键摘要：

```text
A keys.csv=4e8a890f3ce02d07fcf9f5d47eaff7b92f7a068a588b658a0d892995e0d41039; L=2766336ms E=11176723.36ms Ls=19344ms
B teacher formal=360; extra smoke=4; actual V4=364
B data: dev 240p/40s; S 120p/120s (60 pos/60 neg); overlap source/template/content=0/0/0
B student: Dev R strict120/120 bad0; R0 bad120; S R strict60/60 bad0; M scores min0.627 max1.174 veto0
C seal anon=7fce2948e5e286bab1cb4dd622f351aad1c5ca134fd4b3eccb7069323296cb3a rows=1651
C views: Z 2 take/0 strict/2 outside; Adapt 0; H 3/0/3 with 10 eligible refused; L 2/0/2 with 1 refused; X 0; ALL 7/0/7 and 11 refused
C vstar lock=708ec8f13663e63f2f2fd6761ebc8fffd1003c336db178e4e7fb21712e45bd13; modifications=0
D0 T: rows 1651; ok 1157/error 493/no_crop 1; logged V4 1158, confirmed V4 1651; sum 3070960.519495 ms
D0 H: rows 1651; ok 1157/error 493/no_crop 1; take 7/fallback 1644; logged V4 1151, confirmed V4 1644; sum 3063804.025498 ms
D0 audit: recomputed 1651; H hash mismatches 0; H-vs-C mismatches 0; images verified 1651; H take set == C take set
D0 pair: raw net +7156.494 ms (speedup 1.002336; cluster 95% [-956.122,+16206.132] ms); T-direct adjusted net -369522.518 ms (speedup 0.879391; 95% [-520428.039,-267800.140] ms)
D0 gate: exit 3; arithmetic_pass=false; facts_sha256=f98e4f8fbf54d409204fa3e7f24fbdb6a01f5cdf08b457e08732ab14aa711996; rows_sha256=ae5cfe125f5304cedeb789cf72f514a0851226567143edcf8c6bce5fb0bc7119
```

R007 测试在 `8c739e48…` 干净树上运行：R007 单测 13 项 OK、support 19 项 OK、paired support 8 项 OK；D0 离线审计（1651 页、10,000 次来源重采样）退出 0；gate 退出 3。当前报告正文不含私有路径、逐页身份、真实标注或模型权重。

## 6. 失败与反例

**A 范围反例。** H/L 原始 A 仅 2 来源、B 仅 3 来源，不能支持 30 来源外推；A 的 11.7 ms/页是历史理论上限。**V4 字段反例。** 47,011 个原始框有 7,385 个缺顺序、2 页无 order 事件、1 页原始零框；没有填 0 或反推。**B 合成反例。** R0 误接管全部 120 个负例，被 R 的硬拒绝规则修正；M/R+M 完全重复 R，不能声称 M 有贡献；S 与 Dev 共享生成语法，不能外推真实分布。**B 预算反例。** 两个 Dev 负例在两次冒烟中各被 V4 处理，正式 240 页又各处理一次，实际 364 > 360；该重复不属于正式学习预算，已保留证据并在本稿披露。**C 真实反例（最重要）。** 规则在合成 60/60 正例严格、0 负例误接管，真实却 0/1,651 严格正确；7 个接管（Z 2、H 3、L 2）全部越过 A 范围，11 个 A 范围合格页全被拒。说明合成语法与真实版面分布存在严重域差异；不能把 S 通过当作可接管，更不能据此启动 0.9B、D1 或官方评分。**C 揭盲历史限制。** R006 的 Z-01 提前可见与隔离降级未消除；R007 C 的匿名预测虽先封存，仍不能抹去该历史曝光，所有真实结论继续受其限制。

**D0 工程失败（独立于 C 的安全失败，也单独关闭 D1）。** （1）两臂各 493 个页在 V4 布局前向之后抛出 `ValueError: empty crop block`，集中在 H（213）、L（144）、Z（126）、Adapt（6）、X（4）；另有 1 个 X 页 no_crop，GT 有 6 个非 ignore 对象，不能当自然空。两臂状态完全相同，H 的 7 个接管页没有消除这些失败，也未见回退/重试救援。按已发生的前向与调用日志，T 的日志 V4 字段合计 1,158，但确认前向 1,651；H 的日志字段合计 1,151、确认 1,644，差 493 次正是前向完成后的错误页。任何把日志 `v4_calls` 直接当作物理调用数的汇总都会低估，本稿按 `d0_eval` 的前向后错误证据对账并单独报出。**（2）计时边界错误。** T 臂在分支前也运行 `student.decide`（T 累计 376.679 s），使原始 T/H 比较表面为正；扣除此额外开销后净省为负。原始净省的来源 bootstrap 95% 区间还跨零，不能作为收益证据。**（3）证据不完整。** runner 没有保存 T 与 H 回退页的最终布局多边形；离线审计只能把 teacher/hybrid 标为 `?`，无法完成 D0 的严格 T/H 裁判；因此 `C_final_safe=false` 之外，`D0_complete=false` 还有独立的证据缺口。**（4）内存未测。** 没有 RSS 采样器，峰值内存和空档均为空，不能补造。**（5）预算与隔离。** 两次 D0 真实页冒烟（其中一次写行前失败）与一次真实页布局原型共额外 6 次 V4；T/H 真实页槽分别超出 4/2。R007 没有本轮唯一的 OS/SQLite 槽台账，只有日志和外部文件，故 `budget_locked=false`；须披露 B 超 4 和 D0 分臂超限。R006 的 Z-01 暴露和 R006 研究 PARTIAL 仍使 `isolation_verified=false`。**（6）不修复、不重跑。** 发现上述问题后没有改动测量中的候选、没有重跑已占页、没有启动识别或官方评分；D0 负结果与全部失败尝试原样保留，修复属于后续新任务，不得在 R007 内以换阈值、缩覆盖或重复试验补过。

## 7. 结论与下一步

A 只给出受限的历史范围上限（A 选中、只有 2 个 H/L 来源、`scale_limited=true`；布局占总计时 0.6993% 的上限）；B 在合成 Dev 上选出简单 R，S 的 60/60 正例严格、0/60 误接管只在同一生成语法下过门槛；C 的真实首测严格正确 **0/1,651**，7 个接管全部在 A 范围外，11 个 A 合格页全部被拒，V*=V0 无适应，真实安全条件失败；D0 虽跑完 T/H 各 1,651 页，但两臂各有 493 个前向后错误和 1 个 no_crop，T/回退最终几何未落盘，T 计时混入学生预判；原始净省 +7.156 s 的区间跨零，按正确 T 边界事后调整为 −369.523 s 且区间全负。没有任何合格 D0，不能声称独立布局接管成功、布局净收益、端到端质量保持、减少识别请求或卸载 V4；0.9B 请求为 0，官方全量评分未运行，六项官方指标与端到端指标均为 N/A。预算的正式/实际调用、超出项和未用 D1 额度已分别列出；B 的 4 次冒烟重复、D0 的 6 次额外真实页调用和缺少本轮持久台账均保留披露，不转入 D1。

**D1 未运行且保持关闭。** 触发条件不是单一“C 失败”：C 安全为 false、D0 完整性与技术失败、严格裁判缺几何、原始速度区间跨零且调整后为负、T 边界违反预注册、评分/恢复未重新核验、隔离未认证、分阶段预算超限和缺少唯一槽台账，任一都足以阻止 D1。D1 预算（至多 3,308 个整页尝试含 6 次预热）实际使用 0，不得转用或估算补分。

**可被证伪的下一假设（本轮不执行）。** 后续新轮次若仅修复 D0 接线：T 分支不调用学生、仅使用合成三页预热、将 V4 前向完成的空裁图错误与真实空分开、保存最终几何并用同一 C 裁判复核，则在候选不变的前提下应得到 0 个技术失败、可计算的两视图严格率和可复算的净时间；若修复后错误仍出现、或正确 T 边界的净时间仍为负，则“错误只是接线问题”的假设被证伪。本轮不把该假设当作结果，不自行开轮次或重跑。

最后有效检查点是 D0 两臂完成但资格失败，C 与 D0 的 gate 均为否证；待主审审阅 PR #9 与实验 PR #11 的当前完整 Markdown。未合并、未改默认分支、未启动 R008、未消耗 D1 额度，等待主审决定后续任务。
