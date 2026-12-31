# R006 · OmniDocBench-ROCm 官方评分与五页恢复 · 第 1 次提交

状态 PARTIAL

S0 本机官方评分器已真实通过，第三轮五页验收在用户明确追加授权下达到 5/5，独立裁判对两个严格空输出页的证明已绑定到 trial receipt。`full-01` 因 recorder 重复对象故障停止并保留；用户选择“2.全新全量”后，`full-02` 先因 R003 适配器重复请求归因缺陷停在 138 个槽位（137 份 ok trace，第 138 页已完成全部 21 个模型响应和输出但无 trace）。用户随后明确选择方案 1，一次性授权第 1–4 步且严格限定在现有 `full-02` 预算内：合并续跑/修复工具并更新报告；对第 138 页应用不调用模型的离线归因修复；在同一 `full-02` 的 plan/lock/run_id 下只续跑剩余 1,513 个未占用槽位；完成后继续既定导出、官方评分、独立空页证明、baseline gate、策略臂与三项研究指标。上述前四项已完成：`full-02` 共 **1,651 页、0 失败**、状态 `recorded`，P0R 导出与官方评分复核通过（卡状态 `REVIEWED`），两个自然空页有独立封存后 GT 证明，`baseline_gate` 返回 `BASELINE_EVIDENCE_CHECKED`。按协议，官方全量六项分数封存在独立评分卡中，尚未向开发侧披露，将在 V* 锁定或任务结束时补全。S5–S7 表格策略臂与三项研究指标尚未完成，因此状态为 PARTIAL。

## 1. 版本与范围

| 项 | 实测记录 |
|---|---|
| 父任务、上次审阅和允许范围 | R006 v4；父实验 R005 head `782355758240ae564aa5c598d232747e8d58809c`（PR #7，Draft）；R005 二审 measured `5471e7aa4805657866fdfebf0ca687ab5f055607`，冻结规则 `839e17da9db950cc8fc4dc29cc05fad43c23ee10`。R004 入口未调用，R005 历史最终集未用作 R006 真实结果。追加授权依次来自用户消息：“授权再进行一次完整五页验收轮次, 若达到 5/5，再批准冻结配置执行 1,651 页全量及后续评分、策略对照”；“2.全新全量”；以及“选择方案 1。一次性授权第 1–4 步，但严格限定在现有 full-02 预算内，不授权额外全量或重复运行，并更新报告”。 |
| base_sha | `8609dc19ffd8616f084c127857990f4d0de7efc3` |
| measured_sha | `e016d1696085193b5b82375a7affccfaf3ac47a3` |
| live 采集代码 | 五页追加轮次与 `full-01` 使用 `f4e78a0`；`full-02` 的前 138 页使用 `cbda5eb`（含 recorder 修复、独立 `full2` 槽位命名空间）。第 138 页离线归因修复后，续跑使用 `e016d16`（含离线修复工具、显式确认应用工具与追加式续跑），只在 1,513 个未占用槽位运行；因此同一 `full-02` 的采集代码为 `cbda5eb`（前 138 页）+ `e016d16`（后 1,513 页），均在 `run.json` 的初始与 continuation 记录中。`e016d16` 之后只修改本报告目录。 |
| 第一版与本次修改 | `ff7b882`（S0 合成夹具适配）；`7bb394d`、`cae48c7`（自然空终态、raw multimodal CLI、recovery-v2 预注册）；`a38b1b1`（CLI CRLF 帧解析）；`c700333`（PEG 恢复循环继续处理未闭合义务）；`f4e78a0`（追加五页阶段与独立台账命名空间）；`874145d`（recorder 对象去重、schema 失败后停止保护）；`cbda5eb`（全新 `full2` 阶段与槽位命名空间）；`8163387`（重复 crop+prompt 请求的适配器归因修复）；`a287787`（离线归因修复提案）；`57c82b7`（Recorder 重开与 `capture.py --resume` 追加式续跑）；`e016d16`（显式确认的修复应用工具）。 |
| 授权与冻结边界 | 原 v4 两轮五页失败；用户追加一轮五页并通过 5/5。`full-01` 停止后用户选择全新 1,651 页预算；`full-02` 停止在 138 槽位后，用户授权方案 1 的第 1–4 步，并明确不授权额外全量或重复运行。第 138 页使用既有完整模型输出做离线归因修复（0 模型调用），不重跑该页；其余只运行未占用槽位。模型、配置、页面清单与官方评分口径保持冻结；未改 P0 默认策略，未调用 R004 入口，未合并 PR。 |
| 环境与模型 | 原生 Windows `Windows-10-10.0.26300-SP0`，AMD Radeon RX 7900 XTX，HIP 设备 `ROCm0`，驱动 `32.0.32029.2010`；Python 3.11.18，PaddleOCR/PaddleX 3.8.0，PaddlePaddle 3.2.1（CPU），Pillow 12.1.0，numpy 2.3.5，opencv 4.10.0，openai 3.76.1。llama.cpp b9884 `llama-server.exe` SHA-256 `26a27d7516cb0405e402f9c71efecc168c93635be54ddccf4eac3267b9677f28`；`llama-mtmd-cli.exe` SHA-256 `5f861aeb8ad41fb238c1c0501aa2ce0422c879ab1a60a3cf4a6ad0e9808f96b6`。服务：`-ngl 99 --device ROCm0 --ctx-size 16384 --parallel 1 --log-verbosity 4`，仅回环 8118。模型指纹 `5d57c9d28ca4ae761e07ca09a3e42c92f7fb65393b584aef5469226f90ad4ff9`；配置指纹 `3517112cad908748b1e6f2115bb86262af42c542c1291013df8cba171ca079d6`。 |
| 数据与协议 | OmniDocBench v1.6_full，GT SHA-256 `a45cd84b04ad8b793e775089640e6b681209abea33ead54c1828ddca35fae496`，私有清单 1,651 页；batch 1、并发 1；布局在 CPU，方向分类、unwarping、图表和印章关闭，布局检测与 deform 开启。S0 使用独立 WSL2/Ubuntu 24.04 评分环境；实机推理与评分没有并发。 |

## 2. 上轮意见处理

| 来源 | 前一轮问题 | 本次修改与验证 | 实测与剩余风险 |
|---|---|---|---|
| 前一份自报 BLOCKED | 五页首验 1/5、复验 3/5，S2 未通过 | 用户追加授权一轮；`five-extra` 使用独立命名空间，计划 SHA `d0c5d53b…775b2`；整组五页执行 | 退出码 0，5 页、0 失败；trial receipt `77e09b7e…cf8683d`，`verified_empty=2`、`recovered=3`、`checked=5`；仅依据用户追加授权 |
| 用户条件授权 | 5/5 后批准 1,651 页全量及评分、策略对照 | `full-01` 使用 `f4e78a0` 与计划 `51da6dda…e92e8c1` | 180 个槽位、179 份 trace（178 ok、1 recorder 错误、1 中断无 trace），1,471 未启动；保留为历史，未用于 `full-02` 基线 |
| 用户选择“2.全新全量” | 旧全量因 recorder 故障不完整 | 新增 `full2` 阶段，预注册计划 `b9d540df…a6cb5`、锁 `03d0ee0a…9e25`、run_id `3d6f6a0a…7c38`；`cbda5eb` 启动 | 停在 138 个槽位、137 份 ok trace；第 138 页完成 21 个模型响应并写出 `P0.md`/`result.json`，但无 trace |
| 用户选择方案 1（第 1–4 步） | 需要在不新增全量、不重复运行已占用页的前提下完成同一 `full-02` 并继续后续评分与策略 | 合并 `a287787`/`57c82b7`/`e016d16` 至 measured；应用第 138 页离线归因修复（apply receipt `df2678…`）；`--resume` 只运行 1,513 个未占用槽位；导出 P0R；官方评分独立复核；独立空页证明；baseline gate | `full-02` 完成 1,651 页、0 失败，状态 `recorded`；index SHA `64f9eb2d…2a2e5c`；P0R 卡 `REVIEWED`；`BASELINE_EVIDENCE_CHECKED`；S5–S7 与三研究指标仍待完成 |
| R005 / R004 继承约束 | R004 实机入口封印、R005 历史结果不作真实成绩 | 未调用 R004 入口、旧台账或 R005 历史最终集；未改 P0 默认策略；未合并 | 保留；P0 仍为默认路径 |

## 3. 配对结果

S0 只验证本机评分能力，使用自造一页文档，不是真实数据成绩。指标方向：Overall/CDM/TEDS/TEDS-S 越高越好，Text Edit/Reading Order Edit 越低越好。

| S0 臂 | 页数 | Overall ↑ | Text Edit ↓ | Reading Order Edit ↓ | Formula CDM ↑ | Table TEDS ↑ | TEDS-S ↑ |
|---|---:|---:|---:|---:|---:|---:|---:|
| A1（正确预测） | 1 | 100.0000 | 0.000000 | 0.000000 | 100.0000 | 100.0000 | 100.0000 |
| A2（与 A1 相同逐字节预测） | 1 | 100.0000 | 0.000000 | 0.000000 | 100.0000 | 100.0000 | 100.0000 |
| B（破坏文字、顺序、公式、表格与结构） | 1 | 41.8415 | 0.256198 | 0.500000 | 26.7000 | 24.4444 | 44.4444 |

手工复算：B Overall = ((1 − 0.256198347107438) × 100 + 24.444444444444446 + 26.700000000000003) / 3 = 41.841536577900214。A1/A2/B 的 CDM 与 TEDS sample_count 均为 1，无 timeout/error/exception，warnings 为空。

五页独立验收按轮次保留，不拼轮。首验与复验失败保留；第三轮是在用户明确追加授权后执行的完整一轮，其 5/5 是唯一接受轮。

| 轮次 | 计划 SHA-256 | 首遍首次成功 | 恢复后非空 | 严格空输出（独立证明） | error | 单轮 5/5 | 退出码 | 封存 index SHA-256 |
|---|---|---:|---:|---:|---:|---|---:|---|
| 首验 | `754e1a01…0e70b` | 0 | 1 | 0（未证明） | 4 | 否 | 2 | `2d757642…b1188` |
| 同组复验 | `cac620b9…de1dee` | 0 | 1 | 0（未证明） | 2 | 否 | 2 | `5ee620e1…25c430` |
| 用户追加第三轮 | `d0c5d53b…775b2` | 0 | 3 | 2（`empty_proof` SHA `f5bd7252…467cdc`） | 0 | 是 | 0 | `a28a719d…9b2` |

`five-extra` 计划 run_id `7ef77fd1…3b6783`；trial receipt SHA-256 `77e09b7eee4006c919a9e3351587ea8d04ef38b8e3934c3265856ec54cf8683d`；独立裁判封存后核对官方 GT：两个自然空页 layout_dets 分别只有 1 个 `figure` + 5 个 `text_mask` 与 1 个 `figure` + 9 个 `text_mask`，四类可评内容计数均为 0。

`full-02` 是用户新授权的全新 1,651 页全量，在方案 1 授权下于同一 run_id 完成：

| 项目 | 实测 |
|---|---|
| 计划 / lock / run_id / 代码 | 计划 `b9d540df63f49266a7a251f631df15297f3c8e8ee97d4aa95d2155bfaeda6cb5`；full lock SHA-256 `03d0ee0acc81392a83b24ff8c63a2ab6b1405942b873127bda027a49ba9f9e25`；run_id `3d6f6a0a36776c1224914cec352f86e53e726936c8d9b96dda51196216e77c38`；前 138 页 `cbda5eb`，后 1,513 页 `e016d16` |
| 完成情况 | **1,651 页全部完成，0 失败，status `recorded`**；复用 138 页，续跑 1,513 页；未启动 0；terminal `ok` 1,649、`natural_empty` 2；case：OK 1,646、IGNORED_ONLY 1、PEG_500 2、NO_BOX 1、EMPTY_RESPONSE 1；fallback 5 |
| 时间与显存描述 | 原始启动 `2026-12-31T04:56:28.939871+00:00`；continuation 启动 `2026-12-31T08:29:59.480537+00:00`，完成 `2026-12-31T11:33:25.198595+00:00`；continuation 墙钟 10,988.45 s（1,513 页）；全量逐页 `ms + recovery_ms` P50 5.224 s、P95 17.624 s、均值 6.77 s、最大 63.797 s；continuation 显存峰值 8,091.96 MiB、空闲中位 1,441.45 MiB、采样间隔 100.34 ms、最大空档 124.03 ms、warning `variable_idle`；这些均为描述性数值，不是质量分数 |
| 封存摘要 | index SHA-256 `64f9eb2d5ae396e663e921661667b5fef4de090cb529d4522e4d22f8372a2e5c`；manifest `da9310102fe7b764b758abc6eba9e034ea27a1c03466ec66076f97a75f86fe1e`；seal `309ce8519fbbc187d4cfc9cafd04251981450f1c2b52a4a575dc6f29e58267c8`；run.json `acbbe92e92e8a3739bd8b56a6faa9a309d760840edc89486537aab78a0211c2c`；事件 82,634 条 / 68,626,746 字节；对象 175,489 个 / 8,540,990,449 字节 |
| 第 138 页离线修复 | 原 stop：138 槽位/137 trace，`ValueError: missing raw response for r12`，incident `238e8cec…4cc9`；提案 receipt `5ace34bd…67bc`，修复 trace `eaed1163…f630f`，apply receipt `df2678…7da8`；0 模型调用，原 `events.jsonl`/对象/`P0.md`/`result.json` 未改写；修复后该页 21/21 区域 ok、case OK、action identity |
| P0R 导出 | 1,651 个 Markdown 文件；`pages=1651, ok=1646, fallback=5, empty=2`；predictions SHA-256 `5916b9a0801044dc0c9b714b4efade1796eed77f4ebe2134c1a4213ee3cf2d87`；stats SHA-256 `7cffc7c452e2e45d854359c7be313e67b27a4f69878308023246908adbe10c10`；rows SHA-256 `75f3c9c3d24dec7e0f7e23d2b22d53cd5f9482bc20f1d1f4a287a2c8c5a93831` |
| P0R 官方评分（分数封存） | 独立裁判运行 `rocm_score.py`；首次尝试因未设置 `OMNIDOCBENCH_ROCM_DATA` 失败并保留；设置 `OMNIDOCBENCH_ROCM_DATA` 指向 WSL 数据根后在新目录成功。评分卡状态 `REVIEWED`，SHA-256 `2be2793125946becf11149400f5895f005f6262b0e011bfd156e335de555b260`；输入 pages=1651、empty=2、fallback=5、gate `dbd5380a…b68992`；review SHA `46748a84…641c36`；六个指标值已封存，未在报告披露 |
| 空页与基线 gate | 两个 `natural_empty` 页由独立裁判在全量封存后重新审计官方 GT，四类可评计数均 0；proof SHA-256 `60c24c7bd133bfe2c0dca468a2a47d8ac9dc677944b0a644ae3bfaa03e4ee330`；`baseline_gate` 返回 `BASELINE_EVIDENCE_CHECKED`（file SHA `e07ff438…80adae`）：unchanged_native 1,646、recovered_nonempty 3、verified_empty 2 |
| 三研究指标 | Zero-shot Generalization、Adaptation Cost、Regression Rate 仍未测（null）；S5–S7 未完成；CURRENT 状态 PARTIAL |

官方全量六项分数封存在独立评分卡，按协议尚未向开发侧披露；这不等于不存在实测分数，也不改变最终在 V* 锁定或任务结束时补全真实分数与限制的承诺。

## 4. 本轮验收

- **S0：PASS。** A1/A2 六项 100/0/0/100/100/100，B 41.8415/0.256198/0.5/26.7/24.4444/44.4444；gate SHA `dbd5380a…b68992`；只适配合成夹具，失败原件保留。
- **S1：完成。** 1,651 页、933 组；X 64 页/4 组，Adapt 47 页/34 组，Z 382、H 739、L 419 页；manifest `fe18c355…60610`，fingerprint `d54c1848…a5aa`。
- **S2：PASS。** 用户追加授权的第三轮五页 5/5，两个自然空页有独立证明，三个恢复页义务闭合；receipt `77e09b7e…cf8683d`。
- **S3：COMPLETE。** `full-02` 1,651 页、0 失败、状态 recorded；138 页复用 + 1,513 页在同一 plan/lock/run_id 下续跑；第 138 页离线归因修复 0 模型调用，原始证据未改写；index、manifest、seal 与 run.json 摘要见上表；无未启动槽位。
- **S4：PASS（分数封存）。** P0R 导出 1,651 文件；官方评分卡 `REVIEWED`；独立空页 proof 与 `baseline_gate` `BASELINE_EVIDENCE_CHECKED`；官方六项值按协议封存，等待 V* 锁定或任务结束后披露。
- **S5–S7 与三研究指标：未完成。** 固定表格策略臂 P2/A/B/F/V/F+recheck/V0/D 的真实封存轨迹离线运行、V0 官方全量评分、Adapt 反馈、V* 锁定与 H/L 揭盲均尚未执行；三指标为 null，状态 PARTIAL。
- **额度。** 预热 3 + 首验 5 + 复验 5 + 追加五页 5 + full-01 180 + full-02 1,651 = **1,854** 页槽位。上限：原 1,664；追加五页后 1,669；full-01 停止后用户再授权的全新 full 1,651 使总授权上限为 **3,320**。`full-02` 1,651 个槽位全部完成；`full-01` 剩余 1,471 槽位保持历史未启动、未再调用。停止后没有额外全量或重复运行。
- **本轮离线验证。** 在 `e016d16` 上：全套 **288** 项通过（5 skipped）、工具子集 **42** 项通过、support **47** 项通过、`paired_metrics.py --test` PASS；`a287787`/`57c82b7`/`e016d16` 的工具对 `full2-0138` 提案、显式确认应用和追加式续跑均在真实封存证据上校验通过。

## 5. 复现与原始证据摘录

`$J` 为私有裁判目录，`$D` 为本地 OmniDocBench v1.6_full 数据根，`$P` 为既有 R002 Python，`$SERVER/$ROCM/$ASSETS` 为锁定服务、平台仓库和模型目录；`$WSL_REPO` 为 WSL 中挂载的 HeuristicDoc 仓库根，`$WSL_J/$WSL_DATA/$WSL_VENV/$WSL_CENTRAL/$WSL_UPSTREAM` 分别为 WSL 私有裁判、数据、评分环境以及平台与上游只读仓库。命令中的私有路径只在本地绑定，公开文本不包含它们。WSL 评分路径为 Linux 文件系统，Windows 与 Linux 复制后已逐字节核对。

```powershell
# S0（WSL Ubuntu 24.04，独立评分环境，无模型）
$T = task/R006/support/rocm_score.py
python -B "$T" probe --central "$CENTRAL" --upstream "$UPSTREAM" --out "$J/probe-03"
foreach ($A in 'A1','A2','B') { python -B "$T" run --central "$CENTRAL" --upstream "$UPSTREAM" --arm $A --out "$J/$A-03" }
python -B "$T" verify --run "$R" --metric "$M" --stage "$ST" --summary "$SU" --review "$J/$A-review.json" --out "$J/$A-card.json"
python -B "$T" gate --cards "$J/A1-card.json" "$J/A2-card.json" "$J/B-card.json" --out "$J/s0-pass.json"
# exit 0; s0-pass.json = dbd5380a82d0f8af5aee59dd0d606741cce2ec8cce819219a32da34b14b68992

# 追加五页轮次（f4e78a0）
$P -B -X utf8 -m scripts.r006.capture --stage five-extra --plan "$J/five-extra-plan.json" --lock d0c5d53b1e15653c253bee221839335445edc95d6211bc73a772f1a68f8775b2 --images "$D/images" --ledger "$J/ledger" --out "$J/five-03" --server "$SERVER" --rocm-repo "$ROCM" --assets "$ASSETS" --luid "$PRIVATE_LUID" --hip-device ROCm0 --driver 32.0.32029.2010 --bench-id xtx-01 --port 8118
# exit 0; pages 5; index a28a719d9a3ba91894edb8982b6a48e369544d0d7a69dfa45a516c27ce04b9b2

# 全新 full-02 初始段（cbda5eb；计划/锁/run_id 见上）
$P -B -X utf8 -m scripts.r006.capture --stage full2 --plan "$J/full-02-plan.json" --lock b9d540df63f49266a7a251f631df15297f3c8e8ee97d4aa95d2155bfaeda6cb5 --images "$D/images" --ledger "$J/ledger" --out "$J/full-02" --server "$SERVER" --rocm-repo "$ROCM" --assets "$ASSETS" --luid "$PRIVATE_LUID" --hip-device ROCm0 --driver 32.0.32029.2010 --bench-id xtx-01 --port 8118
# 初始段停止于 138 槽位/137 trace；第 138 页输出完整但无 trace

# 方案 1：离线归因修复提案、显式确认应用与同一 run 的追加式续跑（e016d16）
$P -B -X utf8 -m scripts.r006.repair_page --evidence "$J/full-02" --plan "$J/full-02-plan.json" --ledger "$J/ledger" --uid "$PRIVATE_UID" --stage full2 --out "$J/full-02-repair-proposal-01"
$P -B -X utf8 -m scripts.r006.apply_repair --evidence "$J/full-02" --plan "$J/full-02-plan.json" --ledger "$J/ledger" --uid "$PRIVATE_UID" --stage full2 --proposal "$J/full-02-repair-proposal-01" --proposal-sha 5ace34bd8bda48b89ad9f4733f3764add25a7c3657e383bb837d536d412267bc --confirm APPLY_OFFLINE_ATTRIBUTION_REPAIR
$P -B -X utf8 -m scripts.r006.capture --stage full2 --resume --plan "$J/full-02-plan.json" --lock b9d540df63f49266a7a251f631df15297f3c8e8ee97d4aa95d2155bfaeda6cb5 --images "$D/images" --ledger "$J/ledger" --out "$J/full-02" --server "$SERVER" --rocm-repo "$ROCM" --assets "$ASSETS" --luid "$PRIVATE_LUID" --hip-device ROCm0 --driver 32.0.32029.2010 --bench-id xtx-01 --port 8118
# exit 0; pages 1651, failures 0; index 64f9eb2d5ae396e663e921661667b5fef4de090cb529d4522e4d22f8372a2e5c

# 导出 P0R 与评分输入
$P -B -X utf8 -m scripts.r006.export --evidence "$J/full-02" --manifest "$J/plan/private.json" --sealed "$J/sealed-full2/P0R" --stats "$J/full2-P0R-stats.json" --out "$J/full2-P0R-export.json"
# pages=1651 ok=1646 fallback=5 empty=2; predictions_sha256=5916b9a0...

# WSL 官方评分（首次因缺 OMNIDOCBENCH_ROCM_DATA 失败并保留；第二次成功）
cd "$WSL_REPO"
export PATH="$WSL_VENV/bin:$PATH"
export OMNIDOCBENCH_ROCM_DATA="$WSL_DATA"
python -B task/R006/support/rocm_score.py run --central "$WSL_CENTRAL" --upstream "$WSL_UPSTREAM" --arm P0R --gt "$WSL_DATA/full2/OmniDocBench.json" --pred "$WSL_J/r006_full2_P0R_pred" --stats "$WSL_J/r006_full2_P0R_stats.json" --gate "$WSL_J/s0-pass.json" --lock dbd5380a82d0f8af5aee59dd0d606741cce2ec8cce819219a32da34b14b68992 --out "$WSL_J/r006-full2-P0R-score-02"
# 独立裁判复核 run.json 与上游三份原件，生成 review 后 verify：
python -B task/R006/support/rocm_score.py verify --run <RUN> --metric <METRIC> --stage <STAGE> --summary <SUMMARY> --review <REVIEW> --out <P0R_CARD>
# card REVIEWED SHA 2be2793125946becf11149400f5895f005f6262b0e011bfd156e335de555b260; 六项值未在报告显示

# 自然空页独立证明由外部独立裁判在封存后读取官方 GT 生成，proof SHA 60c24c7b...
# baseline gate（Windows）
$P -B -X utf8 task/R006/support/baseline_gate.py --lockfile "$J/full-02-lock.json" --lock 03d0ee0acc81392a83b24ff8c63a2ab6b1405942b873127bda027a49ba9f9e25 --manifest "$J/plan/private.json" --trial "$J/five-03-trial-receipt.json" --trial-plan "$J/five-extra-plan.json" --root "$J/full-02" --seal 64f9eb2d5ae396e663e921661667b5fef4de090cb529d4522e4d22f8372a2e5c --card "$J/full2-P0R-card.json" --card-lock 2be2793125946becf11149400f5895f005f6262b0e011bfd156e335de555b260 --empty-proof "$J/empty-proof-full2/proof.json" --empty-lock 60c24c7bd133bfe2c0dca468a2a47d8ac9dc677944b0a644ae3bfaa03e4ee330 --out "$J/full2-baseline-gate.json"
# exit 0; status BASELINE_EVIDENCE_CHECKED

# 干净 measured_sha e016d16 上的测试
$P -B -X utf8 -m unittest tests.test_r006 tests.test_r006_adapters tests.test_r006_repair_page tests.test_r006_resume tests.test_r006_apply_repair tests.test_r003_trace_resume   # Ran 42 tests, OK
$P -B -X utf8 -m unittest discover -s tests -p 'test_*.py'   # Ran 288 tests, OK (skipped=5)
$P -B -X utf8 -m unittest discover -s task/R006/support -p 'test_*.py'   # Ran 47 tests, OK
$P -B -X utf8 task/R006/support/paired_metrics.py --test   # PASS
```

脱敏输出摘录：

```text
S0 gate: dbd5380a82d0f8af5aee59dd0d606741cce2ec8cce819219a32da34b14b68992; recheck identical
five-extra: pages=5, failures=0, index_sha256=a28a719d...; trial receipt=77e09b7e...cf8683d; empty_proof=f5bd7252...467cdc
full-02: status=recorded pages=1651 failures=0 pages_reused=138 pages_run=1513 elapsed_s=10988.45
full-02 outcomes: terminal_ok=1649 natural_empty=2 cases={OK:1646,IGNORED_ONLY:1,PEG_500:2,NO_BOX:1,EMPTY_RESPONSE:1}
full-02 hashes: index=64f9eb2d5ae396e663e921661667b5fef4de090cb529d4522e4d22f8372a2e5c manifest=da931010... seal=309ce851... run=acbbe92e...
full-02 export: pages=1651 ok=1646 fallback=5 empty=2 predictions_sha256=5916b9a0...
offline repair: slot=full2-0138 proposal_receipt=5ace34bd... trace=eaed1163... apply_receipt=df267829... model_calls=0
P0R score: card_status=REVIEWED card_sha256=2be27931... review_sha256=46748a84... (six metric values sealed; not shown)
empty proof: sha256=60c24c7bd133bfe2c0dca468a2a47d8ac9dc677944b0a644ae3bfaa03e4ee330; verified_empty=2
baseline_gate: sha256=e07ff438... status=BASELINE_EVIDENCE_CHECKED unchanged_native=1646 recovered_nonempty=3 verified_empty=2
tests: full_suite=288 OK skipped=5; tooling_subset=42 OK; support=47 OK; paired_metrics=PASS
```

## 6. 失败与反例

**`full-01` recorder 重复对象失败。** 一个全量页在 crop 后、任何 VLM 请求之前触发 `RuntimeError: Exception from the 'vlm' worker: Event violates schema: $/objects: items not unique`；该页没有发送模型请求。失败原因是 R003 适配器为重复 crop/encoded image 引用追加了重复对象引用，而事件 schema 的 `objects` 使用 `uniqueItems: true`。`874145d` 按 `(sha256, role, format)` 去重 Recorder 对象，并在 recorder schema 失败后停止后续页；`full-01` 的 180 个槽位/179 份 trace 与失败/中断证据保留为历史，未用于 `full-02` 基线。当时的停止偏差与两条后续恢复路径已如实披露，没有删除或补写失败。

**`full-02` 第 138 页重复 crop+prompt 归因失败。** r12 与 r18 的 encoded crop 和 prompt 完全相同；旧适配器以单一 `crop sha → region` 字典保存区域，后写的 r18 覆盖 r12，且 pending 选中最后一个条目，导致 21 个 request begin 中同一 request_id 重复两次、另一个 request_id 被记为 `request/skipped`；页面已写出 `P0.md`（1,625 字节）和 `result.json`（42,156 字节），21 个模型请求/响应全部成功，parse 的 `raw_results` 含 21 个区域，terminal 为 `ok`，但分析阶段报 `ValueError: missing raw response for r12`，未写 trace。修复 `8163387` 使用页面/attempt 作用域 FIFO 区域队列、pending `registered/open` 认领、请求 token 和 flush 处理，并有 6 项回归测试；同输入并发请求的残余物理线程身份歧义已披露。

**授权离线修复与续跑。** 第 138 页修复提案只读取既有对象，验证 crop/prompt、响应文本和 raw_results 一致性，生成 21/21 区域 ok、route OK、action identity 的 trace；`repair_page` 单页合同通过。经用户明确授权后，`apply_repair` 以精确确认令牌把 `P0R.md`、`trace.json`、21 份响应文件、修复 receipt 与 apply receipt 写入该页并完成台账，原 `events.jsonl`、objects、`P0.md`、`result.json` 未改写。随后 `capture.py --resume` 在相同 plan/lock/run_id/台账下创建 `continuation-01`，复用 138 页，只追加 1,513 个未占用槽位；续跑前后校验既有事件前缀摘要、全部对象摘要和台账/trace 一致性，最终写合并 run.json、seal、index、stats 与 pages.jsonl。没有重跑任何已占用页，没有新增整页槽位。

**评分调用失败保留。** P0R 官方评分第一次尝试 `r006-full2-P0R-score-01` 因命令环境未设置 `OMNIDOCBENCH_ROCM_DATA`，在评分阶段以 `PermissionError` 失败（exit 1），失败目录与日志保留，未覆盖；另有一次包装命令因 PowerShell/Linux PATH 丢失导致 `git` 找不到，未产生输出目录。设置 `OMNIDOCBENCH_ROCM_DATA` 指向 WSL 数据根并在新的 `score-02` 目录重跑成功，状态 `NEEDS_REVIEW`；之后独立复核进入 `verify` 生成 `REVIEWED` 卡。S0 的 48 个 fixture 结果文件和三个目录均未改动。所有失败均保留在私有目录，没有伪造成功或修改评分代码。

**分数披露边界。** 官方评分卡包含六项真实数值和逐页结果，本次报告只给出卡状态、输入计数、摘要和独立复核事实，未给出六项数值；这遵循 [SCORER.md](SCORER.md) 与 [METRICS.md](METRICS.md) 对 S4 后开发侧隔离到 V* 锁定的要求。最终结题或终止时补全真实分数及限制。

**空页、失败与配额。** 两个自然空页是模型/恢复路径的真实零字节输出，经独立裁判在封存后核对官方 GT，四类可评内容均为 0；不用于任何页级策略路由。`full-02` 的 `natural_empty` 为 2、非空恢复为 3，均计入固定 1,651 分母；没有删除空页、失败页或未启动页。`full-01` 的 1,471 个未启动槽位未再启动；没有额外全量、重复运行或云端调用。

**负控与边界。** 合成测试验证 recorder 去重、适配器重复 crop 区域队列、pending 认领、token 匹配、flush、续跑对象/事件一致性与修复拒绝路径；真实全量前后均验证对象摘要/事件连续性。所有原始页面、响应、裁图、trace 与评分原件仅保存在本机私有目录，公开报告只含聚合计数、哈希和脱敏摘要。

## 7. 结论与下一步

已验证：S0 本机评分器真实通过；S1 分组完成；S2 在用户追加授权下 5/5 通过；S3 `full-02` 完成 1,651 页、0 失败并封存；S4 的 P0R 导出、独立官方评分复核、独立空页证明与 `baseline_gate` 均通过（`BASELINE_EVIDENCE_CHECKED`）。官方全量六项分数已实测并封存于 REVIEWED 卡中，但按协议尚未向开发侧披露，等待 V* 锁定或任务终止时补全。

尚未完成且不可声称：S5–S7 的表格策略臂真实首遍输出、V0 官方全量评分、Adapt 反馈与 V*、H/L 揭盲，以及 Zero-shot Generalization、Adaptation Cost、Regression Rate 三项研究指标；当前三指标为 null。`full-02` 的完成不等于研究门槛通过，也不构成任何表格策略收益结论。

下一步仅进行离线、无模型调用的 S5–S7：先冻结并保存固定策略臂在封存轨迹上的首次输出，再运行 V0 官方全量评分；按协议只释放 Z 汇总，进入受限 Adapt，锁定 V* 后一次性解封 H/L，最后补全三指标、真实官方分数、失败与限制，更新并回读实验 Draft PR。正式采集结束后模型保持关闭；不合并 PR，不修改 P0 默认策略。
