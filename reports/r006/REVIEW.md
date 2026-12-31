# R006 · OmniDocBench-ROCm 官方评分与五页恢复 · 最终提交

状态 COMPLETE

S0 本机官方评分器已真实通过；S1 分组完成；在用户追加授权下第三轮五页独立达到 5/5；`full-01` 的 recorder 故障证据保留；用户选择“全新全量”后 `full-02` 完成 **1,651 页、0 失败**并封存。P0R 导出、独立官方评分、自然空页封存后 GT 证明和 `baseline_gate` 全部通过。S6 已保存全部固定表格臂的首次输出并完成 V0 官方全量评分；S7 在 Adapt 反馈下未找到合格修改，V*=V0 以 0 次修改锁定为失败诊断候选并按规定复用 V0 官方收据。Z/H/L 的表格裁判、三项研究指标与按来源组 bootstrap 均由独立指标裁判复核 PASS。结论是否证性的：表格策略在真实集上没有产生修复，P2/A 在 H 上造成 6 格损害，ZG-bind 不可估计、sim2real 未测，Adaptation Cost 为 0/3 次修改且无合格版本；这些限制已完整披露。状态 COMPLETE 表示按计划交付了证据，不表示研究假设成立。未合并 PR，未修改 P0 默认策略；正式采集结束后模型保持关闭。

## 1. 版本与范围

| 项 | 实测记录 |
|---|---|
| 父任务、上次审阅和允许范围 | R006 v4；父实验 R005 head `782355758240ae564aa5c598d232747e8d58809c`（PR #7，Draft）；R005 二审 measured `5471e7aa4805657866fdfebf0ca687ab5f055607`，冻结规则 `839e17da9db950cc8fc4dc29cc05fad43c23ee10`。R004 入口未调用，R005 历史最终集未用作 R006 真实结果。追加授权依次来自用户消息：“授权再进行一次完整五页验收轮次, 若达到 5/5，再批准冻结配置执行 1,651 页全量及后续评分、策略对照”；“2.全新全量”；“选择方案 1。一次性授权第 1–4 步，但严格限定在现有 full-02 预算内，不授权额外全量或重复运行，并更新报告”。 |
| base_sha | `8609dc19ffd8616f084c127857990f4d0de7efc3` |
| measured_sha | `7e687baa68f38c3fd8063666eb4814b1b07d870a` |
| live 采集代码 | 五页追加轮次与 `full-01` 使用 `f4e78a0`；`full-02` 前 138 页使用 `cbda5eb`，第 138 页离线归因修复后 1,513 个未占用槽位使用 `e016d16` 追加续跑。两者均在 `run.json` 初始/continuation 记录中。S6 表格臂运行在离线代码 `b9f3d86`/`7e687ba` 上，不调用模型、不使用 GT 路由。`7e687ba` 之后只改本报告目录。 |
| 第一版与本次修改 | `ff7b882`（S0 合成夹具适配）；`7bb394d`、`cae48c7`（自然空终态、raw multimodal CLI、recovery-v2 预注册）；`a38b1b1`（CLI CRLF 帧解析）；`c700333`（PEG 恢复循环继续处理未闭合义务）；`f4e78a0`（追加五页阶段与独立台账命名空间）；`874145d`（recorder 对象去重、schema 失败后停止保护）；`cbda5eb`（全新 `full2` 阶段与槽位命名空间）；`8163387`（重复 crop+prompt 请求的适配器归因修复）；`a287787`（离线归因修复提案）；`57c82b7`（Recorder 重开与追加式续跑）；`e016d16`（显式确认的修复应用工具）；`b9f3d86`（合并离线表格臂与 S6 运行器）；`7e687ba`（评测端 HTML 表格裁判与来源组 bootstrap）。 |
| 授权与冻结边界 | 原 v4 两轮五页失败；用户追加一轮五页并通过 5/5。`full-01` 停止后用户选择全新 1,651 页预算；`full-02` 停止后授权方案 1 的第 1–4 步，并明确不授权额外全量或重复运行。第 138 页使用既有 21 个完整响应做离线归因修复（0 模型调用），不重跑该页；只运行未占用槽位。模型、配置、页面清单、恢复策略与官方评分口径保持冻结；未改 P0 默认策略，未调用 R004 入口，未合并 PR。 |
| 环境与模型 | 原生 Windows `Windows-10-10.0.26300-SP0`，AMD Radeon RX 7900 XTX，HIP 设备 `ROCm0`，驱动 `32.0.32029.2010`；Python 3.11.18，PaddleOCR/PaddleX 3.8.0，PaddlePaddle 3.2.1（CPU），Pillow 12.1.0，numpy 2.3.5，opencv 4.10.0，openai 3.76.1。llama.cpp b9884 `llama-server.exe` SHA-256 `26a27d7516cb0405e402f9c71efecc168c93635be54ddccf4eac3267b9677f28`；`llama-mtmd-cli.exe` SHA-256 `5f861aeb8ad41fb238c1c0501aa2ce0422c879ab1a60a3cf4a6ad0e9808f96b6`。服务：`-ngl 99 --device ROCm0 --ctx-size 16384 --parallel 1 --log-verbosity 4`，仅回环 8118。模型指纹 `5d57c9d28ca4ae761e07ca09a3e42c92f7fb65393b584aef5469226f90ad4ff9`；配置指纹 `3517112cad908748b1e6f2115bb86262af42c542c1291013df8cba171ca079d6`。 |
| 数据与协议 | OmniDocBench v1.6_full，GT SHA-256 `a45cd84b04ad8b793e775089640e6b681209abea33ead54c1828ddca35fae496`，私有清单 1,651 页；batch 1、并发 1；布局在 CPU，方向分类、unwarping、图表和印章关闭，布局检测与 deform 开启。S0 使用独立 WSL2/Ubuntu 24.04 评分环境；实机推理与评分没有并发。 |

## 2. 上轮意见处理

| 来源 | 前一轮问题 | 本次修改与验证 | 实测与剩余风险 |
|---|---|---|---|
| 前一份自报 BLOCKED | 五页首验 1/5、复验 3/5，S2 未通过 | 用户追加授权一轮；`five-extra` 使用独立命名空间，计划 SHA `d0c5d53b…775b2` | 退出码 0，5 页、0 失败；trial receipt `77e09b7e…cf8683d`，`verified_empty=2`、`recovered=3`、`checked=5` |
| 用户条件授权 | 5/5 后批准 1,651 页全量及评分、策略对照 | `full-01` 使用 `f4e78a0` 与计划 `51da6dda…e92e8c1` | 180 个槽位、179 份 trace（178 ok、1 recorder 错误、1 中断无 trace），1,471 未启动；保留为历史 |
| 用户选择“2.全新全量” | 旧全量因 recorder 故障不完整 | 新增 `full2` 阶段，预注册计划 `b9d540df…a6cb5`、锁 `03d0ee0a…9e25`、run_id `3d6f6a0a…7c38`；`cbda5eb` 启动 | 停在 138 个槽位、137 份 ok trace；第 138 页完成 21 个模型响应和输出但无 trace |
| 用户选择方案 1 第 1–4 步 | 需在现有 full-02 预算内完成采集并继续评分与策略 | 合并工具至 `e016d16`；应用第 138 页离线修复；`--resume` 只运行 1,513 个未占用页；导出 P0R；官方 P0R/V0 评分复核；独立空页证明；`baseline_gate`；S6 全臂输出与 Z 汇总；S7 Adapt/V*/H/L；表格裁判、bootstrap、三项指标独立复核 | `full-02` 1,651 页、0 失败，`BASELINE_EVIDENCE_CHECKED`；P0R/V0 卡 `REVIEWED`；V*=V0 复用 V0 收据；三项指标为负结果并完整披露限制；无额外全量/无重复运行/无合并 |
| 本轮研究结果 | 表格策略能否提升真实基线、适应成本与回归率 | 保存 P0/P2/A/B/F/V/F+recheck/V0/D 九臂首遍输出；V0 官方全量；Z/Adapt/H/L 表格裁判与按来源组 bootstrap | Z 上所有臂零修改；H 上 P2/A 修改 2 表、损害 6 格、修复 0；V0/V*=P0R 字节相同；ZG-position Z 88.93%、ZG-table 23.70%；Adapt 0 次修改、79.3 s、无合格版本；RR=0（CI [0,0]） |
| R005 / R004 继承约束 | R004 实机入口封印、R005 历史结果不作真实成绩 | 未调用 R004 入口、旧台账或 R005 历史最终集；未改 P0 默认策略；未合并 | 保留 |

## 3. 配对结果

S0 只验证本机评分能力，使用自造一页文档，不是真实数据成绩。指标方向：Overall/CDM/TEDS/TEDS-S 越高越好，Text Edit/Reading Order Edit 越低越好。

| S0 臂 | 页数 | Overall ↑ | Text Edit ↓ | Reading Order Edit ↓ | Formula CDM ↑ | Table TEDS ↑ | TEDS-S ↑ |
|---|---:|---:|---:|---:|---:|---:|---:|
| A1（正确预测） | 1 | 100.0000 | 0.000000 | 0.000000 | 100.0000 | 100.0000 | 100.0000 |
| A2（与 A1 逐字节相同） | 1 | 100.0000 | 0.000000 | 0.000000 | 100.0000 | 100.0000 | 100.0000 |
| B（破坏文字、顺序、公式、表格与结构） | 1 | 41.8415 | 0.256198 | 0.500000 | 26.7000 | 24.4444 | 44.4444 |

五页独立验收按轮次保留，不拼轮；第三轮是用户追加授权后的完整一轮，5/5 是唯一接受轮。

| 轮次 | 计划 SHA-256 | 首遍首次成功 | 恢复后非空 | 严格空输出（独立证明） | error | 单轮 5/5 | 退出码 | 封存 index SHA-256 |
|---|---|---:|---:|---:|---:|---|---:|---|
| 首验 | `754e1a01…0e70b` | 0 | 1 | 0（未证明） | 4 | 否 | 2 | `2d757642…b1188` |
| 同组复验 | `cac620b9…de1dee` | 0 | 1 | 0（未证明） | 2 | 否 | 2 | `5ee620e1…25c430` |
| 用户追加第三轮 | `d0c5d53b…775b2` | 0 | 3 | 2（`empty_proof` `f5bd7252…467cdc`） | 0 | 是 | 0 | `a28a719d…9b2` |

`full-02` 完成与官方基线：

| 项目 | 实测 |
|---|---|
| 计划 / lock / run_id | 计划 `b9d540df63f49266a7a251f631df15297f3c8e8ee97d4aa95d2155bfaeda6cb5`；full lock `03d0ee0acc81392a83b24ff8c63a2ab6b1405942b873127bda027a49ba9f9e25`；run_id `3d6f6a0a36776c1224914cec352f86e53e726936c8d9b96dda51196216e77c38` |
| 完成 | **1,651 页全部完成，0 失败，status `recorded`**；复用 138 页 + 续跑 1,513 页；terminal `ok` 1,649、`natural_empty` 2；OK 1,646、IGNORED_ONLY 1、PEG_500 2、NO_BOX 1、EMPTY_RESPONSE 1；fallback 5；未启动 0 |
| 时间与显存描述 | 原始启动 `2026-12-31T04:56:28.939871+00:00`；continuation 启动 `2026-12-31T08:29:59.480537+00:00`、完成 `2026-12-31T11:33:25.198595+00:00`；continuation 墙钟 10,988.45 s；全量逐页 `ms+recovery_ms` P50 5.224 s、P95 17.624 s、均值 6.77 s、最大 63.797 s；continuation 显存峰值 8,091.96 MiB、空闲中位 1,441.45 MiB、采样间隔 100.34 ms、最大空档 124.03 ms、warning `variable_idle` |
| 封存摘要 | index `64f9eb2d5ae396e663e921661667b5fef4de090cb529d4522e4d22f8372a2e5c`；manifest `da9310102fe7b764b758abc6eba9e034ea27a1c03466ec66076f97a75f86fe1e`；seal `309ce8519fbbc187d4cfc9cafd04251981450f1c2b52a4a575dc6f29e58267c8`；run.json `acbbe92e92e8a3739bd8b56a6faa9a309d760840edc89486537aab78a0211c2c`；事件 82,634 条 / 68,626,746 字节；对象 175,489 个 / 8,540,990,449 字节 |
| 第 138 页离线修复 | 原停止 138 槽位/137 trace，incident `238e8cec…4cc9`；提案 receipt `5ace34bd…67bc`、修复 trace `eaed1163…f630f`、apply receipt `df2678…7da8`；0 模型调用，原始事件/对象/`P0.md`/`result.json` 未改写；修复后 21/21 区域 ok |
| P0R 导出 | 1,651 文件；`pages=1651, ok=1646, fallback=5, empty=2`；predictions SHA `5916b9a0801044dc0c9b714b4efade1796eed77f4ebe2134c1a4213ee3cf2d87`；stats `7cffc7c452e2e45d854359c7be313e67b27a4f69878308023246908adbe10c10`；rows `75f3c9c3d24dec7e0f7e23d2b22d53cd5f9482bc20f1d1f4a287a2c8c5a93831` |
| 空页与基线 gate | 独立裁判在封存后核对 2 个 `natural_empty` 页的官方 GT，四类可评计数均 0；proof SHA `60c24c7bd133bfe2c0dca468a2a47d8ac9dc677944b0a644ae3bfaa03e4ee330`；`baseline_gate` file SHA `e07ff438d081bdcc3b17f790c35162284c88ac2cb46d40c914ea38ca6c80adae`，状态 `BASELINE_EVIDENCE_CHECKED`：unchanged_native 1,646、recovered_nonempty 3、verified_empty 2 |

官方全量评分（P0R 与 V0 均由独立裁判复核为 `REVIEWED`；V*=V0 在核对预测/统计/配置哈希后显式复用 V0 收据）：

| 版本 | Overall ↑ | Text Edit ↓ | Reading Order Edit ↓ | Formula CDM ↑ | Table TEDS ↑ | TEDS-S ↑ | 预测/统计 SHA-256 |
|---|---:|---:|---:|---:|---:|---:|---|
| P0R | 96.744106 | 0.034942 | 0.117731 | 97.017091 | 96.709430 | 98.435676 | 预测 `5916b9a0…cf2d87`；统计 `7cffc7c4…0abbe10c10`；卡 `2be27931…55b260` |
| V0 | 96.744106 | 0.034942 | 0.117731 | 97.017091 | 96.709430 | 98.435676 | 预测/统计与 P0R 相同；卡 `4dc93492…cd62c7` |
| V*（=V0 失败诊断候选，0 次修改） | 96.744106 | 0.034942 | 0.117731 | 97.017091 | 96.709430 | 98.435676 | 复用 V0 卡；预测 `5916b9a0…cf2d87`；0 修改 |

Overall 按公式复算：((1 − 0.03494202259695728) × 100 + 96.70943045193734 + 97.01709121959196) / 3 = 96.7441064706112；本机 P0R/V0 均为 reported 且复算一致。V0 的 `metric_result` 与 `stage_execution` 文件与 P0R 逐字节相同，`run_summary` 仅 `save_name` 元数据不同；两张卡的输入六项内部摘要完全相同。官方三版全量六项可核：P0R、V0 有独立 REVIEWED 卡，V* 满足零修改、同策略/配置/预测摘要条件并复用 V0 卡。

S6 表格策略臂首遍结果（不按效果选初版；全部输出在官方评分前锁定）：

| 臂 | Z 修改/修复/损害 | H 修改/修复/损害 | Adapt/L | 说明 |
|---|---|---|---|---|
| P0/P0R | 0/0/0 | 0/0/0 | 0/0/0 | P0 与封存 P0R 逐字节一致 |
| P2 | 0/0/0 | 2 表 / 0 / 6 格 | 0/0/0 | H 上 2 表被修改、644 个真值格实例受影响区域；delta −0.028104 pp，RR 0.000349，critical harm 2；未选为 V* |
| A | 0/0/0 | 2 表 / 0 / 6 格 | 0/0/0 | 与 P2 输出相同 |
| B | 0/0/0 | 0/0/0 | 0/0/0 | 拒绝全部 P2 提案 |
| F | 0/0/0 | 0/0/0 | 0/0/0 | 同上 |
| V | 0/0/0 | 0/0/0 | 0/0/0 | 同上 |
| F+recheck | 0/0/0 | 0/0/0 | 0/0/0 | 同上 |
| V0 | 0/0/0 | 0/0/0 | 0/0/0 | 与 P0R 逐字节相同；官方全量卡 REVIEWED |
| D | 0/0/0 | 0/0/0 | 0/0/0 | 独立交换提案未产生可采纳输出 |

真实表格裁判（评测端自建模块，独立指标裁判复核）：660 个 Z/H/L/Adapt GT 表中 656 个按冻结 P0R 检测框 polygon IoU 匹配；4 个 GT 表未匹配；110 个额外预测表块；全部 660 个 GT HTML 可解析；预测 HTML 中 0/766 个表有 th/thead/scope/headers 证据，GT 中 33/660 有表头证据。

| 切片 | GT 表 | 可建网格格数 | P0R/V0 位置内容正确 | ZG-position | 完全正确表 | ZG-table | ZG-bind | V0−P0R 修复/损害 |
|---|---:|---:|---:|---:|---:|---:|---|---|
| Z | 173 | 11,179 | 9,942 | 0.8893460954 | 41 | 0.2369942197 | 不可估计（语义可判格 0） | 0/0 |
| H | 282 | 21,349 | 17,171 | 0.8042999672 | 65 | 0.2304964539 | 不可估计（0） | 0/0 |
| L | 153 | 7,725 | 6,258 | 0.8100970874 | 62 | 0.4052287582 | 不可估计（0） | 0/0 |
| Adapt | 52 | 3,402 | 2,678 | 0.7871840094 | 11 | 0.2115384615 | 不可估计（0） | 0/0 |

三项研究指标（均独立复核）：

- **Zero-shot Generalization**：Z 上 V0 与 P0R 逐字节相同，首遍修复增量修复 0、损害 0、delta 0.0000 pp、表级 gain/loss 0；ZG-position 88.9346%、ZG-table 23.6994%（完全正确 41/173）、关键字段 6,660/7,442 正确；ZG-bind **不可估计**（预测表格 0/766 有表头证据，语义可判格 0）；源域 S 未生成，sim2real gap **N/A**，未引用 R005 历史数值。
- **Adaptation Cost**：查看 Adapt 去标识汇总反馈（34/40 个来源组；Adapt 共 47 页，其中 38 页有 GT 表；52 表、3,402 格）；**策略修改 0/3 次**，适应阶段墙钟 79.298491 s / 120 min。V0 在 Adapt 上 ZG-position 78.7184%、ZG-table 21.1538%（11/52），无修复/损害，不满足“净正确格增量为正”的筛选条件；未找到合格修改版本，锁定 V*=V0（同策略、0 修改、字节相同）作为最后一个可执行候选的**失败诊断**，并复用 V0 官方收据。token 计数、CPU 秒与人时未插桩，记录为 null 并说明原因。
- **Regression Rate**：Z P0R→V0、H/L 上 P0R→V0、P0R→V*、V0→V* 均因字节相同而为 0 损害、0 修复、0 额外预测表；矩阵只有 CC/WW/UU，无 C→W/U/I 迁移。按来源组 10,000 次 bootstrap（seed 20261231）delta_pp 与 RR 的 95% CI 均为 [0, 0]；Z 原正确 9,942/11,179、104 个来源、无损害来源单侧 95% 上界 0.02839、表级原全对 41/173、表级上界 0.09814；H 原正确 17,171/21,349、139 个来源、上界 0.02132、表级 65/282、上界 0.09503；L 原正确 6,258/7,725、70 个来源、上界 0.04189、表级 62/153、上界 0.14587；Adapt 原正确 2,678/3,402、34 个来源、上界 0.09211、表级 11/52、上界 0.31234（表级 bootstrap 无效样本 2，已记录）。H 上未被选中的 P2/A 参考：RR 0.000349（95% CI [0, 0.000879]），delta −0.028104 pp（CI [−0.070343, 0]），关键格损害 2。

## 4. 本轮验收

- **S0：PASS。** A1/A2 100/0/0/100/100/100，B 41.8415/0.256198/0.5/26.7/24.4444/44.4444；gate `dbd5380a…b68992`；只适配合成夹具，失败原件保留。
- **S1：完成。** 1,651 页、933 组；X 64 页/4 组，Adapt 47 页/34 组，Z 382、H 739、L 419 页；manifest `fe18c355…60610`，fingerprint `d54c1848…a5aa`。
- **S2：PASS。** 追加授权的第三轮五页 5/5，两个自然空页有封存后独立证明；receipt `77e09b7e…cf8683d`。
- **S3：COMPLETE。** `full-02` 1,651 页、0 失败、status `recorded`；138 页复用 + 1,513 页同一 plan/lock/run_id 追加续跑；第 138 页离线归因修复 0 模型调用、原证据未改写；封存 index/manifest/seal/run.json 见上。
- **S4：PASS。** P0R 导出 1,651 文件；独立官方评分卡 P0R `REVIEWED`；2 个自然空页独立 GT proof；`baseline_gate` `BASELINE_EVIDENCE_CHECKED`。
- **S5–S7：按计划交付，研究假设被否证。** S6 九臂首次输出已锁定（arms lock `ee49e1ad…7089`，Z summary lock `70f22b00…b8cd`）；V0 官方全量卡 `REVIEWED`；Z/Adapt/H/L 表格裁判、Adapt 失败诊断、V*=V0 复用和 bootstrap 均由独立指标裁判 PASS（1,182 项数值比较、235 项断言、0 不一致，报告 SHA `74e7d559…8fe`）。ZG-bind 不可估计、sim2real N/A、Adapt 0 修改且无合格版本，均已披露。
- **额度。** 预热 3 + 首验 5 + 复验 5 + 追加五页 5 + full-01 180 + full-02 1,651 = **1,854** 页槽位；授权上限（原 1,664 + 追加五页 5 + 显式全新 full 1,651）为 3,320。`full-02` 1,651 槽位全部完成；`full-01` 1,471 未启动槽位保持历史，未再调用。停止后无额外全量、无重复运行、无云端调用。
- **测试于 measured_sha `7e687ba`。** 全套 **313** 项通过（5 skipped）、工具子集 42 项通过、表格裁判 5 项通过、bootstrap 2 项通过、support 47 项通过、`paired_metrics.py --test` PASS；实测后只改报告目录。

## 5. 复现与原始证据摘录

`$J` 为私有裁判目录，`$D` 为本地 OmniDocBench v1.6_full 数据根，`$P` 为既有 R002 Python，`$SERVER/$ROCM/$ASSETS` 为锁定服务、平台仓库和模型目录；`$WSL_REPO` 为 WSL 中挂载的 HeuristicDoc 仓库根，`$WSL_J/$WSL_DATA/$WSL_VENV/$WSL_CENTRAL/$WSL_UPSTREAM` 为 WSL 私有裁判、数据、评分环境和两个只读仓库；私人路径不在公开文本中。

```powershell
# S0（WSL，独立评分，无模型）
$T = task/R006/support/rocm_score.py
python -B "$T" probe --central "$CENTRAL" --upstream "$UPSTREAM" --out "$J/probe-03"
foreach ($A in 'A1','A2','B') { python -B "$T" run --central "$CENTRAL" --upstream "$UPSTREAM" --arm $A --out "$J/$A-03" }
python -B "$T" verify --run "$R" --metric "$M" --stage "$ST" --summary "$SU" --review "$J/$A-review.json" --out "$J/$A-card.json"
python -B "$T" gate --cards "$J/A1-card.json" "$J/A2-card.json" "$J/B-card.json" --out "$J/s0-pass.json"
# exit 0; gate dbd5380a82d0f8af5aee59dd0d606741cce2ec8cce819219a32da34b14b68992

# 五页追加轮与 full-02 采集/续跑、离线修复与续跑（命令以 $PLAN/$LOCK/$RUN_ID/$UID 等占位）
$P -B -X utf8 -m scripts.r006.capture --stage five-extra --plan "$J/five-extra-plan.json" --lock d0c5d53b1e15653c253bee221839335445edc95d6211bc73a772f1a68f8775b2 --out "$J/five-03" ...
$P -B -X utf8 -m scripts.r006.repair_page --evidence "$J/full-02" --plan "$J/full-02-plan.json" --ledger "$J/ledger" --uid "$PRIVATE_UID" --stage full2 --out "$J/full-02-repair-proposal-01"
$P -B -X utf8 -m scripts.r006.apply_repair --evidence "$J/full-02" --plan "$J/full-02-plan.json" --ledger "$J/ledger" --uid "$PRIVATE_UID" --stage full2 --proposal "$J/full-02-repair-proposal-01" --proposal-sha 5ace34bd8bda48b89ad9f4733f3764add25a7c3657e383bb837d536d412267bc --confirm APPLY_OFFLINE_ATTRIBUTION_REPAIR
$P -B -X utf8 -m scripts.r006.capture --stage full2 --resume --plan "$J/full-02-plan.json" --lock b9d540df63f49266a7a251f631df15297f3c8e8ee97d4aa95d2155bfaeda6cb5 --out "$J/full-02" ...
# exit 0; pages=1651 failures=0; index 64f9eb2d5ae396e663e921661667b5fef4de090cb529d4522e4d22f8372a2e5c

# P0R 导出、官方 P0R/V0 评分、独立空页 proof 与 baseline gate
$P -B -X utf8 -m scripts.r006.export --evidence "$J/full-02" --manifest "$J/plan/private.json" --sealed "$J/sealed-full2/P0R" --stats "$J/full2-P0R-stats.json" --out "$J/full2-P0R-export.json"
cd "$WSL_REPO"
export PATH="$WSL_VENV/bin:$PATH"
export OMNIDOCBENCH_ROCM_DATA="$WSL_DATA"
python -B task/R006/support/rocm_score.py run --central "$WSL_CENTRAL" --upstream "$WSL_UPSTREAM" --arm P0R --gt "$WSL_DATA/full2/OmniDocBench.json" --pred "$WSL_J/r006_full2_P0R_pred" --stats "$WSL_J/r006_full2_P0R_stats.json" --gate "$WSL_J/s0-pass.json" --lock dbd5380a82d0f8af5aee59dd0d606741cce2ec8cce819219a32da34b14b68992 --out "$WSL_J/r006-full2-P0R-score-02"
python -B task/R006/support/rocm_score.py run --central "$WSL_CENTRAL" --upstream "$WSL_UPSTREAM" --arm V0 --gt "$WSL_DATA/full2/OmniDocBench.json" --pred "$WSL_J/r006_full2_V0_pred" --stats "$WSL_J/r006_full2_V0_stats.json" --gate "$WSL_J/s0-pass.json" --lock dbd5380a82d0f8af5aee59dd0d606741cce2ec8cce819219a32da34b14b68992 --out "$WSL_J/r006-full2-V0-score-01"
python -B task/R006/support/rocm_score.py verify --run <RUN> --metric <METRIC> --stage <STAGE> --summary <SUMMARY> --review <REVIEW> --out <CARD>
$P -B -X utf8 task/R006/support/baseline_gate.py --lockfile "$J/full-02-lock.json" --lock 03d0ee0acc81392a83b24ff8c63a2ab6b1405942b873127bda027a49ba9f9e25 --manifest "$J/plan/private.json" --trial "$J/five-03-trial-receipt.json" --trial-plan "$J/five-extra-plan.json" --root "$J/full-02" --seal 64f9eb2d5ae396e663e921661667b5fef4de090cb529d4522e4d22f8372a2e5c --card "$J/full2-P0R-card.json" --card-lock 2be2793125946becf11149400f5895f005f6262b0e011bfd156e335de555b260 --empty-proof "$J/empty-proof-full2/proof.json" --empty-lock 60c24c7bd133bfe2c0dca468a2a47d8ac9dc677944b0a644ae3bfaa03e4ee330 --out "$J/full2-baseline-gate.json"
# exit 0; BASELINE_EVIDENCE_CHECKED

# S6/S7：九臂离线首遍（无模型/无 GT）、V0 官方评分与表格裁判
$P -B -X utf8 -m scripts.r006.offline_tables --evidence "$J/full-02" --plan "$J/full-02-plan.json" --out "$J/full2-offline-arms-01"
$P -B -X utf8 -m scripts.r006.table_judge --evidence "$J/full-02" --gt "$D/OmniDocBench.json" --plan "$J/full-02-plan.json" --manifest "$J/plan/private.json" --p0r "$J/sealed-full2/P0R" --arms-root "$J/full2-offline-arms-01/arms" --splits Z --out "$J/full2-table-judge-Z-03"
# Adapt 只开去标识汇总；锁 V*=V0 后 H/L 一次性解盲
$P -B -X utf8 -m scripts.r006.table_judge --evidence "$J/full-02" --gt "$D/OmniDocBench.json" --plan "$J/full-02-plan.json" --manifest "$J/plan/private.json" --p0r "$J/sealed-full2/P0R" --arms-root "$J/full2-offline-arms-01/arms" --splits Adapt --out "$J/full2-table-judge-Adapt-01"
$P -B -X utf8 -m scripts.r006.table_judge --evidence "$J/full-02" --gt "$D/OmniDocBench.json" --plan "$J/full-02-plan.json" --manifest "$J/plan/private.json" --p0r "$J/sealed-full2/P0R" --arms-root "$J/full2-offline-arms-01/arms" --splits H,L --out "$J/full2-table-judge-HL-01"
$P -B -X utf8 -m scripts.r006.paired_ci "$J/full2-table-judge-Z-03/aligned-V0-Z.jsonl" --resamples 10000 --seed 20261231

# 干净 measured_sha 7e687ba 上的测试
$P -B -X utf8 -m unittest tests.test_r006 tests.test_r006_adapters tests.test_r006_repair_page tests.test_r006_resume tests.test_r006_apply_repair tests.test_r003_trace_resume   # 42 OK
$P -B -X utf8 -m unittest tests.test_r006_table_judge   # 5 OK
$P -B -X utf8 -m unittest tests.test_r006_paired_ci   # 2 OK
$P -B -X utf8 -m unittest discover -s tests -p 'test_*.py'   # 313 OK (skipped=5)
$P -B -X utf8 -m unittest discover -s task/R006/support -p 'test_*.py'   # 47 OK
$P -B -X utf8 task/R006/support/paired_metrics.py --test   # PASS
```

脱敏输出摘录：

```text
S0 gate: dbd5380a82d0f8af5aee59dd0d606741cce2ec8cce819219a32da34b14b68992; recheck identical
full-02: status=recorded pages=1651 failures=0 reused=138 continuation_pages=1513 elapsed_s=10988.45
full-02 outcomes: terminal_ok=1649 natural_empty=2; cases OK=1646 IGNORED_ONLY=1 PEG_500=2 NO_BOX=1 EMPTY_RESPONSE=1
full-02 hashes: index=64f9eb2d5ae396e663e921661667b5fef4de090cb529d4522e4d22f8372a2e5c manifest=da931010... seal=309ce851... run=acbbe92e...
P0R export: pages=1651 ok=1646 fallback=5 empty=2 predictions_sha256=5916b9a0...
empty proof: sha256=60c24c7bd133bfe2c0dca468a2a47d8ac9dc677944b0a644ae3bfaa03e4ee330; verified_empty=2
baseline_gate: sha256=e07ff438... status=BASELINE_EVIDENCE_CHECKED unchanged_native=1646 recovered_nonempty=3 verified_empty=2
official P0R: card REVIEWED 2be27931...; Overall=96.7441064706112 TextEdit=0.03494202259695728 OrderEdit=0.11773143318434781 CDM=97.01709121959196 TEDS=96.70943045193734 TEDS-S=98.4356758543973
official V0: card REVIEWED 4dc93492...; six metrics identical; predictions/stats identical to P0R; V*=V0 reuse true; modifications=0
S6: outputs lock=ee49e1ad...; Z summary=6d8bedf8...; 771 predicted table blocks; 660 GT tables in Z/H/L/Adapt; matched 656; 4 unmatched; 110 extra predicted tables
S6 ZG: Z position=0.8893460953573665 (9942/11179) table=0.23699421965317918 (41/173) bind=null; H position=0.804299967211579 table=0.23049645390070922; L position=0.8100970873786407 table=0.40522875816993464; Adapt position=0.7871840094062317 table=0.21153846153846154
S6 arms: Z/Adapt all arms changed=0; H P2/A changed=2 repair=0 harm=6 critical_harm=2 delta_pp=-0.02810436086 RR=0.00034942636; all other arms changed=0
S7: Adapt pages=47 (38 with GT tables) groups=34 tables=52 cells=3402; modifications=0/3; wall=79.298491s/120min; V0 screen fail; V*=V0 failure-diagnostic locked; adapt_lock=78907e10...; reuse V0 card explicitly
RR: Z/H/L V0/V* vs P0R all harm=0 repair=0 RR=0; bootstrap 10000/seed=20261231 delta_pp CI=[0,0], RR CI=[0,0]; source upper Z=0.02839 H=0.02132 L=0.04189 Adapt=0.09211
metrics judge: PASS; assertions=235; value_comparisons=1182; mismatches=0; report_sha256=74e7d55934d241dbff97e03bc785970c79cd77665ee5aba081bf1866832a38fe
```

## 6. 失败与反例

**工程失败与恢复（`full-01`/`full-02`）。** `full-01` 因 recorder 重复对象 schema 失败（`$/objects: items not unique`）停止，失败页没有发送模型请求；`874145d` 去重对象并在后续 recorder schema 失败后停止，历史 180 槽位/179 trace 保留。`full-02` 第 138 页因 r12/r18 重复 crop+prompt 归因错误无 trace，已由用户授权用既有 21 个完整响应离线重建归因并补齐台账（0 模型调用，原始事件/对象/P0.md/result.json 未改），随后同一 `full-02` 只用 `--resume` 追加 1,513 个未占用槽位；完整 1,651 页、0 失败。两条失败链的失败原件、原始退出码与停止偏差均保留。

**评分调用失败。** P0R 官方评分第一次 `score-01` 因未设置 `OMNIDOCBENCH_ROCM_DATA` 在评分阶段 `PermissionError` 失败（exit 1），另一次包装命令因 PATH 中找不到 `git` 而未生成输出目录；这些失败目录/错误保留，未覆盖。设置 `OMNIDOCBENCH_ROCM_DATA` 后新目录成功，独立复核后生成 `REVIEWED` 卡；V0 以唯一 basename 独立评分。S0 的 48 个 fixture 文件和旧结果目录未改动。

**表格研究裁判的限制。** 裁判基于官方 GT HTML 与封存 P0R/臂 Markdown HTML，自建 lxml 表格解析（thead/th、rowspan/colspan、锚点）、冻结 P0R 表块与 GT `poly` 的 polygon IoU 一对一匹配、位置/跨度/文本格状态和 ZG-position/ZG-table；只统计 Z/H/L/Adapt（X 的 5 个 GT 表未纳入研究指标），独立指标裁判复核了 1,182 项数值和 235 项断言但未改变裁判算法。预测 HTML 没有任何 th/thead/scope/headers（0/766），GT 仅 33/660 有表头证据，故 ZG-bind 按协议写“不可估计”，不声称语义归属；`zg_bind=null`。判定为精确表的口径是 GT 每个锚点 C 且无额外预测锚点；4 个未匹配 GT 表和 110 个额外预测表块分别披露，不隐藏。

**源域 S 与有限适应。** 本会话未生成事前冻结的 120 个源域 S 来源；由于目标 Z 已被揭示，事后生成 S 不能作为事前资格检查，故 sim2real gap 记录 N/A 而未用 R005 历史 81.16% 或 97% 替代。Adapt 反馈只以去标识汇总查看（34 来源组、38 个有表的 Adapt 页、52 表、3,402 格；无原始 GT 文本），0 次策略修改；V0 未满足 Adapt 正净增筛选，V*=V0 作为最后一个可执行候选的失败诊断并复用 V0 官方收据。该零修改结果不能证明主动表格修复规则的泛化安全性。

**负向反例与损害。** H 上 P2/A 修改 2 个表（644 个 GT 格实例所在表），产生 6 个 C→W 损害（2 个关键格），修复 0，关键格 RR 0.000199，总体 RR 0.000349（95% CI [0, 0.000879]）、delta −0.028104 pp（CI [−0.070343, 0]）；虽表级完全正确数仍为 65/282、表级损失 0，该候选未被选为 V* 且不能称为收益。D 在真实表上因 unsupported_shape_or_merged / no_candidate_verified 未产生可采纳修改；B/F/V/F+recheck/V0 拒绝全部提案。所有未修复错误和零字节自然空页均保留在固定分母中。

**披露边界。** 研究结果为负：ZG 改善 0、Adaptation Cost 0 次修改/无合格 V*、RR 0 仅因未改变预测。官方 P0R 与 V0 分数相同是因为 1,651 个预测与统计哈希完全相同，不是因为复用历史数值；V* 只在零修改且哈希核对一致时复用 V0 卡。官方六项原始分数、独立卡与失败日志均留在私有目录；公开报告只含聚合数值、计数、摘要与脱敏证据。

## 7. 结论与下一步

按计划交付的证据链完整：S0 本机官方评分器通过；S1 分组锁定；五页独立 5/5；`full-02` 1,651 页、0 失败并封存；`baseline_gate` 通过；P0R 与 V0 官方六项 REVIEWED（Overall 96.744106、Text Edit 0.034942、Order Edit 0.117731、CDM 97.017091、TEDS 96.709430、TEDS-S 98.435676）；V*=V0 零修改复用 V0 卡；三项研究指标经独立指标裁判 PASS 复核。**研究假设被否证**：表格策略在真实 Z/H/L/Adapt 上没有产生修复，P2/A 在 H 上造成 6 格损害，ZG-bind 不可估计、sim2real N/A、Adapt 无合格修改版，Regression Rate 的 0 仅来自零差异预测。状态 COMPLETE 仅表示按计划交付证据，不表示表格策略有效或官方分数为独立榜单成绩。

未合并 PR，P0 默认路径未改；正式采集结束后模型保持关闭，后续只读评分/评测不调用模型。建议主审基于私有 P0R/V0 卡、`baseline_gate`、空页 proof、九臂首遍输出、Adapt 锁与指标裁判报告作出裁决。下轮唯一假设（不自行执行）：先冻结新的源域 S（120 个独立来源）并实现能处理合并/多行表头的受约束候选生成器；若在 S 上不能达到净正确格增量为正、零新增关键格损害且零原全对表退化，则否证该假设，不进入目标域。
