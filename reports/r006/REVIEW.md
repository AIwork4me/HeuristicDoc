# R006 · OmniDocBench-ROCm 官方评分与五页恢复 · 第 1 次提交

状态 PARTIAL

S0 本机官方评分器已真实通过。经用户明确追加授权的第三轮五页验收达到 5/5，独立裁判对两个严格空输出页的证明已绑定到 trial receipt。用户随后条件授权 1,651 页全量：第一次全量 `full-01` 在 180 个槽位（179 份 trace：178 ok、1 recorder schema error、1 页中断无 trace）后停止，剩余 1,471 个槽位未启动。用户明确选择“2.全新全量”后，按新的 1,651 页预算预注册并启动 `full-02`；`full-02` 在 138 个槽位（137 份 ok trace）后因 R003 适配器重复请求归因缺陷停止。第 138 页实际已完成全部 21 个模型响应并写出 `P0.md`/`result.json`，但因分析报缺 r12 原始响应而未写 trace。recorder 修复 `874145d` 与适配器修复 `8163387` 均已提交并离线测试，但未用于已停止的采集。没有完整 1,651 页预测，也没有官方六项分数。请审阅者裁决：修复后同次继续 `full-02`、再授权全新 1,651 页全量，或接受 PARTIAL 收尾。

## 1. 版本与范围

| 项 | 实测记录 |
|---|---|
| 父任务、上次审阅和允许范围 | R006 v4；父实验 R005 head `782355758240ae564aa5c598d232747e8d58809c`（PR #7，Draft）；R005 二审 measured `5471e7aa4805657866fdfebf0ca687ab5f055607`，冻结规则 `839e17da9db950cc8fc4dc29cc05fad43c23ee10`。R004 入口未调用，R005 历史最终集未用作 R006 真实结果。后续追加授权来自用户消息：“授权再进行一次完整五页验收轮次, 若达到 5/5，再批准冻结配置执行 1,651 页全量及后续评分、策略对照”；`full-01` 停止后用户又明确选择“2.全新全量”。 |
| base_sha | `8609dc19ffd8616f084c127857990f4d0de7efc3` |
| measured_sha | `8163387bd2eefc690bad4447ca537205ed1cff30` |
| live 采集代码 | 五页追加轮次和 `full-01` 使用 `f4e78a0f1efe7c8fc9dc82a980ce340f397fd75e`；`full-01` 保存 179 份 trace 后于 2026-12-31T03:36:39.135000+00:00 停止。`874145d` 是停止后的 recorder 去重修复与离线测试。全新 `full-02` 使用 `cbda5ebeca511df85d87d03d95657c3ea49901e3`（含 recorder 修复、独立 `full2` 槽位命名空间）；`full-02` 于 2026-12-31T04:56:28.939871+00:00 启动，2026-12-31T05:05:26.498000+00:00 停止。`8163387` 是停止后的 R003 适配器重复请求归因修复与离线测试，不是这 137 份 trace 的生产代码。在 `8163387` 之后只新增本报告目录。 |
| 第一版与本次修改 | `ff7b88200b7ab69940210e0a33744ac9c77fb169`（S0 合成夹具适配）；`7bb394d` 与 `cae48c71857082ed1bd56f24cec976d079d7030c`（自然空终态、raw multimodal CLI、recovery-v2 预注册）；`a38b1b1e17cd170dc21ead3b43093be23dc228fc`（CLI CRLF 帧解析）；`c700333c86a03c6acc498c516b508485b61f7ebf`（PEG 恢复循环继续处理未闭合义务）；`f4e78a0`（新增追加五页阶段与独立台账命名空间）；`874145d`（recorder 对象去重、schema 失败后后续停止保护）；`cbda5eb`（新增全新 `full2` 阶段与槽位命名空间）；`8163387`（重复 crop+prompt 的区域队列、pending 认领协议、请求 token 和 flush 处理；仅离线测试，未用于这 137 页）。 |
| 授权与冻结边界 | 原 v4 只允许最多两轮五页，第二轮最终为 3/5；用户明确追加授权第三轮完整五页并通过 5/5，同时条件授权 1,651 页全量。`full-01` 因 recorder 工程故障停止后，用户明确选择“2.全新全量”；`full-02` 使用新的计划、全量锁、run_id 与 `full2-*` 槽位命名空间，旧 `full-01` 证据保留但不计入新基线。`full-02` 停止后尚无新的授权。 |
| 环境与模型 | 原生 Windows `Windows-10-10.0.26300-SP0`，AMD Radeon RX 7900 XTX，HIP 设备 `ROCm0`，驱动 `32.0.32029.2010`；Python 3.11.18，PaddleOCR/PaddleX 3.8.0，PaddlePaddle 3.2.1（CPU），Pillow 12.1.0，numpy 2.3.5，opencv 4.10.0，openai 3.76.1。llama.cpp b9884 `llama-server.exe` SHA-256 `26a27d7516cb0405e402f9c71efecc168c93635be54ddccf4eac3267b9677f28`；同 runtime 的 `llama-mtmd-cli.exe` SHA-256 `5f861aeb8ad41fb238c1c0501aa2ce0422c879ab1a60a3cf4a6ad0e9808f96b6`。服务：`-ngl 99 --device ROCm0 --ctx-size 16384 --parallel 1 --log-verbosity 4`，仅回环端口 8118。模型指纹 `5d57c9d28ca4ae761e07ca09a3e42c92f7fb65393b584aef5469226f90ad4ff9`；配置指纹 `3517112cad908748b1e6f2115bb86262af42c542c1291013df8cba171ca079d6`。 |
| 数据与协议 | OmniDocBench v1.6_full，GT SHA-256 `a45cd84b04ad8b793e775089640e6b681209abea33ead54c1828ddca35fae496`，私有清单 1,651 页；batch 1、并发 1；布局在 CPU，方向分类、unwarping、图表和印章关闭，布局检测与 deform 开启。S0 使用独立 WSL2/Ubuntu 24.04 评分环境；实机推理和评分没有并发。 |

## 2. 上轮意见处理

| 来源 | 前一轮问题 | 本次修改与验证 | 实测与剩余风险 |
|---|---|---|---|
| 前一份自报 BLOCKED | 五页首验 1/5、复验 3/5，S2 未通过且预算用尽 | 用户追加授权一轮五页；`f4e78a0` 使用独立 `five-extra` 命名空间，计划 SHA `d0c5d53b…775b2`；执行整组五页 | `five-extra` 退出码 0，5 页、0 失败；trial receipt `77e09b7e…cf8683d`，`verified_empty=2`、`recovered=3`、`checked=5`；该通过仅依据用户追加授权 |
| 用户条件授权 | 5/5 后批准 1,651 页全量及后续评分、策略对照 | 构建 full lock `5f8e8bb1…566cfc` 后启动 `full-01`，使用计划 SHA `51da6dda…e92e8c1` | 180 个全量槽位已占用，仅 179 份 trace；1 页 recorder 错误、1 页中断无 trace；1,471 页未启动；未运行官方全量评分与策略对照 |
| 用户选择“2.全新全量” | `full-01` 因 recorder 工程故障停止，旧证据不能作为完整基线 | 修复 recorder 后新增 `full2` 阶段，预注册新计划 `b9d540df…a6cb5`、新全量锁 `03d0ee0a…9e25` 和新 run_id，使用独立 `full2-*` 槽位命名空间启动全新 1,651 页预算 | 138 个 `full2` 槽位已占用，137 份 trace 全部 ok；第 138 页完成 21 个模型响应并写出 `P0.md`/`result.json`，但因适配器重复请求归因错误未写 trace；1,513 个槽位未启动；未运行官方全量评分与策略对照 |
| R005 / R004 继承约束 | R004 实机入口封印、R005 历史结果不作真实成绩 | 未调用 R004 入口、旧台账或 R005 历史最终集；未改 P0 默认策略 | 保留；P0 仍为默认路径，无合并 |

## 3. 配对结果

S0 只验证本机评分能力，使用自造一页文档，不是真实数据成绩。指标方向：Overall/CDM/TEDS/TEDS-S 越高越好，Text Edit/Reading Order Edit 越低越好。

| S0 臂 | 页数 | Overall ↑ | Text Edit ↓ | Reading Order Edit ↓ | Formula CDM ↑ | Table TEDS ↑ | TEDS-S ↑ |
|---|---:|---:|---:|---:|---:|---:|---:|
| A1（正确预测） | 1 | 100.0000 | 0.000000 | 0.000000 | 100.0000 | 100.0000 | 100.0000 |
| A2（与 A1 相同的逐字节预测） | 1 | 100.0000 | 0.000000 | 0.000000 | 100.0000 | 100.0000 | 100.0000 |
| B（破坏文字、顺序、公式、表格与结构） | 1 | 41.8415 | 0.256198 | 0.500000 | 26.7000 | 24.4444 | 44.4444 |

手工复算：B Overall = ((1 − 0.256198347107438) × 100 + 24.444444444444446 + 26.700000000000003) / 3 = 41.841536577900214。A1/A2/B 的 CDM 与 TEDS sample_count 均为 1，无 timeout/error/exception，warnings 为空。

五页独立验收按轮次保留，不拼轮。首验与复验的失败均保留；第三轮是在用户明确追加授权后执行的完整一轮，其 5/5 是本次唯一接受轮。

| 轮次 | 计划 SHA-256 | 首遍首次成功 | 恢复后非空 | 严格空输出（独立证明） | error | 单轮 5/5 | 退出码 | 封存 index SHA-256 |
|---|---|---:|---:|---:|---:|---|---:|---|
| 首验 | `754e1a01…0e70b` | 0 | 1 | 0（未证明） | 4 | 否 | 2 | `2d757642…b1188` |
| 同组复验 | `cac620b9…de1dee` | 0 | 1 | 0（未证明） | 2 | 否 | 2 | `5ee620e1…25c430` |
| 用户追加第三轮 | `d0c5d53b…775b2` | 0 | 3 | 2（`empty_proof` SHA `f5bd7252…467cdc`） | 0 | 是 | 0 | `a28a719d…9b2` |

`five-extra` 计划 run_id 为 `7ef77fd1…3b6783`；trial receipt SHA-256 `77e09b7eee4006c919a9e3351587ea8d04ef38b8e3934c3265856ec54cf8683d`，其中 `checked=5`、`phase=five`、`verified_empty=2`、`recovered=3`、`first_pass_ok=0`。独立裁判在封存后核对官方 GT：两个自然空页的 layout_dets 分别只有 1 个 `figure` + 5 个 `text_mask` 与 1 个 `figure` + 9 个 `text_mask`，没有 text、table 或 `equation_isolated` 项，四类可评内容计数均为 0；原始证据未改写。该轮 elapsed 43.51 s，peak dedicated memory 7,034.4 MiB，采样间隔 100 ms、最大空档 104.25 ms。

`full-01` 停止记录（历史证据，不并入全新 `full-02` 基线）：

| 项目 | 实测 |
|---|---|
| 全量计划 / run_id | 计划 `51da6dda493593e0143230d8041987a166f34ddfde0b7431f134f623fd92e8c1`；run_id `73bd8b2b27e0d279610f7098fae7d55f069423baf2a3296dd36d2ef42a1f1dae`；代码提交 `f4e78a0`；全量锁 SHA-256 `5f8e8bb1…566cfc` |
| 已占用 / 已写 trace | 180 个槽位已占用；179 份 trace：`ok` 178、`error` 1；1 个槽位无 trace；1,471 个全量槽位未启动 |
| 失败页 | 40 个 layout box，0 个 request/response；`RuntimeError: Exception from the 'vlm' worker: Event violates schema: $/objects: items not unique`；case `UNKNOWN`、action `stop`、terminal `error` |
| 运行中停止页 | 16 个 layout entry；10 个 request begin，9 个 response ok，0 个 response error；最后 1 个请求状态未解决；未写 trace |
| 官方六项 | 未测；没有完整 1,651 页预测、没有 P0R 评分卡、没有 `baseline_gate` 收据 |
| 三研究指标 | Zero-shot Generalization、Adaptation Cost、Regression Rate 均未测；S5–S7 未评估 |

`full-02` 是用户新授权的全新 1,651 页预算，使用独立槽位命名空间；其停止记录：

| 项目 | 实测 |
|---|---|
| 全量计划 / run_id | 计划 `b9d540df63f49266a7a251f631df15297f3c8e8ee97d4aa95d2155bfaeda6cb5`；run_id `3d6f6a0a36776c1224914cec352f86e53e726936c8d9b96dda51196216e77c38`；代码提交 `cbda5eb`；全量锁 SHA-256 `03d0ee0acc81392a83b24ff8c63a2ab6b1405942b873127bda027a49ba9f9e25` |
| 已占用 / 已写 trace | 138 个槽位已占用；137 份 trace 全部 `ok`（case 全部 `OK`）；1 个槽位无 trace；1,513 个槽位未启动 |
| 第 138 页 | 21 个 request begin，其中 20 个不同 request_id，1 个 request_id 重复两次；1 个 request skipped；21 个 response ok、0 个 error；parse 的 `raw_results` 含 21 个区域；terminal 事件为 `ok`；`P0.md` 1,625 字节，`result.json` 42,156 字节；无 trace |
| 停止错误 | 页面结束后分析报 `ValueError: missing raw response for r12`；原因是 r12 与 r18 的 crop+prompt 完全相同，旧适配器把两个请求/响应都记成同一 request_id 和 r18，另一个请求被记成 skipped |
| 官方六项 | 未测；没有完整 1,651 页预测、没有 P0R 评分卡、没有 `baseline_gate` 收据 |
| 三研究指标 | Zero-shot Generalization、Adaptation Cost、Regression Rate 均未测；S5–S7 未评估 |

两次全量都不产生可报告的质量分数；178/179 与 137/137 只是采集健康状态，不能当成 P0R 的官方成绩或质量结论。故障、停止和未启动分别计数，不用 0 填充。

## 4. 本轮验收

- **S0：PASS。** A1/A2 六项为 100/0/0/100/100/100，B 为 41.8415/0.256198/0.5/26.7/24.4444/44.4444；gate SHA-256 `dbd5380a…b68992`，新终端复跑同摘要。协议：上游 `2b161d0…`、平台 `1abd8be…`、平台桥 `fe81ad75…`、doctor `a6a60d24…`；只适配合成夹具，保留三次失败原件。
- **S1：完成。** 1,651 页、933 组；X 64 页/4 组，Adapt 47 页/34 组，Z 382、H 739、L 419 页；manifest `fe18c355…60610`，fingerprint 文件 `d54c1848…a5aa`。
- **S2：PASS（在用户追加授权下）。** 原 v4 两轮均失败；用户明确授权后第三轮 `five-extra` 独立达到 5/5：2 个严格空输出有独立、封存后 GT 证明，2 个 PEG 页 15/15 与 22/22 义务闭合，IGNORED_ONLY 保持 0 新增调用，独立 `repair_contract.py` 通过。该授权轮不抵扣原五页尝试，原失败全部保留。
- **S3：未完成（INCOMPLETE_STOPPED）。** `full-01` 在 `f4e78a0` 上占用 180 个槽位（179 份 trace）后因 recorder 故障停止，剩余 1,471 个槽位未启动。用户选择全新全量后，`full-02` 在 `cbda5eb` 上占用 138 个槽位（137 份 ok trace，1 页有完整模型输出但无 trace）后因适配器重复请求归因错误停止，剩余 1,513 个槽位未启动。两次都没有完整同次 1,651 页 P0/P0R 证据，也没有完成召回或评分。
- **S4：未执行。** 没有完整全量 P0R 分数、官方六项、独立卡或 `baseline_gate` 收据；因此未发布任何 P0R 官方基线数值。
- **S5–S7 与三研究指标：未评估。** 无表格策略结果、无 Adapt 反馈、无 H/L 揭盲；三指标均为 null，不能用 R005 历史数字替代。
- **额度。** 原始五页与预热合计 13 页；用户追加五页实际使用 5 页；`full-01` 已占用 180 页；全新 `full-02` 已占用 138 页。合计已占用/尝试 336 页槽位。上限：原 1,664 页；加追加五页授权为 1,669 页；再加用户“2.全新全量”授予的新 1,651 页预算为 3,320 页。R003 历史 25 次（超额 20 次）单列，未计入。两次全量停止后均**未再调用模型**；`full-01` 剩余 1,471 个槽位和 `full-02` 剩余 1,513 个槽位均未启动。
- **本轮离线验证。** 在 `8163387` 上：`tests.test_r006` 15 项通过、`tests.test_r006_adapters` 6 项通过（合并 21 项通过）、全套 267 项通过（5 skipped）、support 47 项通过、`paired_metrics.py --test` PASS。该提交包含 recorder 修复与 R003 适配器重复请求归因修复；适配器修复未用于这 137 页；没有新增模型调用。

## 5. 复现与原始证据摘录

`$J` 为私有裁判目录，`$D` 为本地 OmniDocBench v1.6_full 数据根，`$P` 为既有 R002 Python，`$SERVER/$ROCM/$ASSETS` 为锁定服务、平台仓库和模型目录；所有路径只在私有命令中绑定，公开文本不包含它们。

```powershell
# S0（WSL Ubuntu 24.04，独立评分环境，无模型）
$T = task/R006/support/rocm_score.py
python -B "$T" probe --central "$CENTRAL" --upstream "$UPSTREAM" --out "$J/probe-03"
foreach ($A in 'A1','A2','B') { python -B "$T" run --central "$CENTRAL" --upstream "$UPSTREAM" --arm $A --out "$J/$A-03" }
python -B "$T" verify --run "$R" --metric "$M" --stage "$ST" --summary "$SU" --review "$J/$A-review.json" --out "$J/$A-card.json"
python -B "$T" gate --cards "$J/A1-card.json" "$J/A2-card.json" "$J/B-card.json" --out "$J/s0-pass.json"
# exit 0; s0-pass.json = dbd5380a82d0f8af5aee59dd0d606741cce2ec8cce819219a32da34b14b68992

# 原生 Windows 冻结代码 f4e78a0 上执行的追加五页轮次
$P -B -X utf8 -m scripts.r006.capture --stage five-extra --plan "$J/five-extra-plan.json" --lock d0c5d53b1e15653c253bee221839335445edc95d6211bc73a772f1a68f8775b2 --images "$D/images" --ledger "$J/ledger" --out "$J/five-03" --server "$SERVER" --rocm-repo "$ROCM" --assets "$ASSETS" --luid "$PRIVATE_LUID" --hip-device ROCm0 --driver 32.0.32029.2010 --bench-id xtx-01 --port 8118
# exit 0; pages 5; failures 0; index a28a719d9a3ba91894edb8982b6a48e369544d0d7a69dfa45a516c27ce04b9b2

# 封存后独立裁判的 GT 检查（外部 proof 目录）及合同收据
$P -B -X utf8 task/R006/support/repair_contract.py --plan "$J/five-extra-plan.json" --lock d0c5d53b1e15653c253bee221839335445edc95d6211bc73a772f1a68f8775b2 --root "$J/five-03" --seal a28a719d9a3ba91894edb8982b6a48e369544d0d7a69dfa45a516c27ce04b9b2 --empty-proof "$J/empty-proof-five-03/proof.json" --empty-lock f5bd725216b531dc0d28bb8816723cde65aad410fb41f1af0e8596d750467cdc --out "$J/five-03-trial-receipt.json"
# exit 0; receipt sha256 77e09b7eee4006c919a9e3351587ea8d04ef38b8e3934c3265856ec54cf8683d

# 第一次全量完整锁与启动；随后按 recorder-failure 规则停止，没有最终 index 或评分
$P -B -X utf8 -m scripts.r006.plan build-full-lock --plan "$J/full-plan.json" --manifest "$J/plan/private.json" --trial "$J/five-03-trial-receipt.json" --gate "$J/s0-pass.json" --out "$J/full-lock.json"
# exit 0; full-lock.json sha256 5f8e8bb1fd94afe05bcb569cb873790c6753aac6594c451a6eb0a89fe0566cfc
$P -B -X utf8 -m scripts.r006.capture --stage full --plan "$J/full-plan.json" --lock 51da6dda493593e0143230d8041987a166f34ddfde0b7431f134f623fd92e8c1 --images "$D/images" --ledger "$J/ledger" --out "$J/full-01" --server "$SERVER" --rocm-repo "$ROCM" --assets "$ASSETS" --luid "$PRIVATE_LUID" --hip-device ROCm0 --driver 32.0.32029.2010 --bench-id xtx-01 --port 8118
# stopped; 180 full slots claimed, 179 traces, 178 ok, 1 error, 1 partial without trace, 1471 unstarted

# 用户选择“2.全新全量”后的新计划、新锁与新槽位命名空间
$P -B -X utf8 -m scripts.r006.plan build-plan --manifest "$J/plan/private.json" --phase full --run-id 3d6f6a0a36776c1224914cec352f86e53e726936c8d9b96dda51196216e77c38 --config-sha256 3517112cad908748b1e6f2115bb86262af42c542c1291013df8cba171ca079d6 --model-sha256 5d57c9d28ca4ae761e07ca09a3e42c92f7fb65393b584aef5469226f90ad4ff9 --out "$J/full-02-plan.json"
$P -B -X utf8 -m scripts.r006.plan build-full-lock --plan "$J/full-02-plan.json" --manifest "$J/plan/private.json" --trial "$J/five-03-trial-receipt.json" --gate "$J/s0-pass.json" --out "$J/full-02-lock.json"
# plan sha256 b9d540df63f49266a7a251f631df15297f3c8e8ee97d4aa95d2155bfaeda6cb5; full-lock sha256 03d0ee0acc81392a83b24ff8c63a2ab6b1405942b873127bda027a49ba9f9e25
$P -B -X utf8 -m scripts.r006.capture --stage full2 --plan "$J/full-02-plan.json" --lock b9d540df63f49266a7a251f631df15297f3c8e8ee97d4aa95d2155bfaeda6cb5 --images "$D/images" --ledger "$J/ledger" --out "$J/full-02" --server "$SERVER" --rocm-repo "$ROCM" --assets "$ASSETS" --luid "$PRIVATE_LUID" --hip-device ROCm0 --driver 32.0.32029.2010 --bench-id xtx-01 --port 8118
# exit 1; ValueError: missing raw response for r12; 138 slots claimed, 137 ok traces, 1 completed page without trace, 1513 unstarted

# 在干净的 measured_sha 8163387 上运行
$P -B -X utf8 -m unittest tests.test_r006                                      # Ran 15 tests, OK
$P -B -X utf8 -m unittest tests.test_r006_adapters                             # Ran 6 tests, OK
$P -B -X utf8 -m unittest discover -s tests -p 'test_*.py'                   # Ran 267 tests, OK (skipped=5)
$P -B -X utf8 -m unittest discover -s task/R006/support -p 'test_*.py'       # Ran 47 tests, OK
$P -B -X utf8 task/R006/support/paired_metrics.py --test                     # PASS
```

脱敏输出摘录：

```text
S0 gate: dbd5380a82d0f8af5aee59dd0d606741cce2ec8cce819219a32da34b14b68992; recheck identical
five-extra: status=recorded, pages=5, failures=0, elapsed_s=43.51, index_sha256=a28a719d9a3ba91894edb8982b6a48e369544d0d7a69dfa45a516c27ce04b9b2
trial: checked=5, phase=five, first_pass_ok=0, recovered=3, verified_empty=2; receipt_sha256=77e09b7e...cf8683d
empty proof sha256=f5bd725216b531dc0d28bb8816723cde65aad410fb41f1af0e8596d750467cdc
full-01: lock_sha256=5f8e8bb1...566cfc; started_utc=2026-12-31T03:23:19.695708+00:00; stopped_utc=2026-12-31T03:36:39.135000+00:00
full-01: slots_claimed=180, traces=179, ok=178, error=1, partial_no_trace=1, unstarted=1471
full-01 failed page: 40 layout boxes; requests=0, responses=0; error='Event violates schema: $/objects: items not unique'; terminal=error; case=UNKNOWN
full-01 partial page: 16 entries; request_begin=10; response_ok=9; response_error=0; in_flight_unresolved=1; trace=none
full-01 incident_record_sha256=0fb25598d42a7e1e1dd1111df50bc8e6b9dfcbe582218b8755f97b255177d8b7
full-02: plan_sha256=b9d540df63f49266a7a251f631df15297f3c8e8ee97d4aa95d2155bfaeda6cb5; lock_sha256=03d0ee0acc81392a83b24ff8c63a2ab6b1405942b873127bda027a49ba9f9e25
full-02: run_id=3d6f6a0a36776c1224914cec352f86e53e726936c8d9b96dda51196216e77c38; code=cbda5eb; started_utc=2026-12-31T04:56:28.939871+00:00; stopped_utc=2026-12-31T05:05:26.498000+00:00
full-02: slots_claimed=138, traces=137, ok=137, error=0, completed_page_without_trace=1, unstarted=1513
full-02 completed page without trace: terminal=ok; request_begin=21; distinct_request_ids_begun=20; response_ok=21; response_error=0; parse_raw_results_regions=21; P0.md=1625 bytes; result.json=42156 bytes
full-02 stop error: ValueError: missing raw response for r12
full-02 incident_record_sha256=238e8cecd74705b7eda9f011bea9f453606907746a337b400f0c1de0417c4cc9
```

## 6. 失败与反例

**`full-01` recorder 重复对象失败。** 一个全量页的事件序列为 input、layout（40 个 box）、select、crop（21 个区域）、随后 terminal error；期间没有任何 request/response 事件。错误原文为 `RuntimeError: Exception from the 'vlm' worker: Event violates schema: $/objects: items not unique`。记录的事件显示失败发生在 crop 之后、任何 request 之前；该阶段 R003 适配器会为每个 crop/encoded image 对象追加一条引用，而 R003 事件 schema 的 `objects` 使用 `uniqueItems: true`，对象列表不唯一时 Recorder 拒绝整条事件。失败页没有发送 0.9B 请求，因此没有可复用的原始模型输出。该失败是工程 recorder 故障，不是识别质量结果。

**`full-01` 停止与偏差。** 按 BASELINE/FIVE，recorder 失效应先停止后续发起、保护剩余额度。实际 capture 代码在单页失败后继续了后续页面；发现时已写到 179 份 trace，我随即停止后台作业和服务器。这是执行偏差，已如实保留并披露；这次停止造成第二页已占用一个全量槽位但没有 trace（16 个 layout entry、10 个 request begin、9 个 response ok、1 个 in-flight 未解决）。两页的失败/中断证据均已保留，之后没有再发送任何模型请求。修复提交 `874145d` 在 `capture.py` 中按 `(sha256, role, format)` 去重所有 R006 Recorder 事件的对象，并在后续 capture 遇到 `Event violates schema`/Recorder 错误时停止后续页面；新增回归测试覆盖重复引用和停止判定。该修复没有重跑或改写 `full-01` 的 180 个槽位。

**`full-02` 重复 crop+prompt 请求归因失败。** `full-02` 的第 138 页在解析后已写出 `P0.md`（1,625 字节）和 `result.json`（42,156 字节），21 个模型请求全部返回 HTTP 200，parse 的 `raw_results` 含全部 21 个区域，页面 terminal 事件为 `ok`；但 capture 在页面结束后的分析阶段抛出 `ValueError: missing raw response for r12`，退出码 1，未写该页 trace，也未启动剩余 1,513 个槽位。事件诊断显示：该页 r12 与 r18 两个区域的 encoded crop 和 prompt 完全相同；旧 R003 适配器在 `collect_call` 用单一 `crop sha → region` 字典，后写的 r18 覆盖了 r12；`specs_call` 因此给两个请求都标了 r18；请求/响应 hook 又用 pending 列表的 `[-1]` 条目，导致 21 个 request begin 中同一 request_id 重复两次、另一个 request_id 被记为 `request/skipped`，r12 没有自己的 response ok 事件。该失败是 R003 instrumentation 归因缺陷，不是模型失败，也不是质量结果。

**适配器修复与测试（`8163387`）。** 修复按页面/attempt 作用域隔离状态：`collect_call` 为每个 `(crop sha, prompt)` 建立 FIFO 区域队列，重复项依次分配不同 region；`specs_call` 登记 `registered` pending 条目；请求 hook 先依次认领 registered 条目，仅在没有待发条目时按既有语义为 error/open 请求创建 retry attempt；每个 httpx 请求对象带 token（extensions 与属性），响应与 transport 异常按 token 精确匹配同一 pending 条目；`flush_requests` 分别把未发送的 `registered` 条目记为 `request/skipped`、已发送未回答的 `open` 条目记为与 begin 相同 request_id+attempt 的 `response/error`。新增 `tests/test_r006_adapters.py` 6 项测试，覆盖相同 crop+prompt 的 FIFO 区域队列、跨页面作用域重置、两个 registered 请求依次认领、响应乱序时 token 匹配、HTTP 500 后 attempt 2 重试、registered 与 open 的 flush 行为；全套 267 项测试通过（5 skipped）。修复未用于已停止的 137 份 trace。

**残余歧义披露。** 当两个 `(encoded image, prompt)` 完全相同的请求同时在飞时，两个 HTTP 交换的请求字节和响应内容完全一致，仅凭 HTTP 层无法区分线程身份；本修复保证每个已登记 query 都得到唯一的 request_id/region 和一次响应、且 token 使响应不会错配到其他请求，但不声称恢复同一内容请求之间的物理线程身份。相同输入下交换这两个物理交换不影响模型输出；若相同输入并发时发生 SDK 重试，attempt 分配按登记顺序保持确定性，但物理尝试身份在同一输入之间仍是可互换的。该限制已在适配器测试和本报告中披露，没有把这种仪器归因问题当作模型质量结果。

**未获授权的恢复。** `full-01` 停止后，用户明确选择“2.全新全量”，因此按新预算、新计划、新锁、新 run_id 与独立 `full2-*` 槽位启动 `full-02`；旧 `full-01` 证据完整保留，未用于 `full-02`。`full-02` 停止后没有新的授权；我没有继续 `full-02`、没有启动第三个 1,651 页全量、没有运行官方评分、没有修改已停止采集的 trace 或手工补页、没有删除失败。任何恢复路径都需要明确授权：同次继续 `full-02` 需复用 137 个完整页与第 138 页已保存的 21 个模型响应/输出，离线重建该页的归因 trace 与台账闭合，并在同一 run_id/槽位下继续 1,513 个未启动槽位；否则需要新的 1,651 页预算；或接受 PARTIAL。

**负控与边界。** 重复对象回归测试验证相同 `(bytes, role, format)` 只保留一次且不同 role/format 不合并；适配器回归测试验证重复 crop+prompt 不再合并为同一 request_id/region，响应乱序仍按 token 匹配，retry 产生新 attempt。全部数据、失败页、原图、trace 与预测均留在私有目录；报告只有聚合计数、哈希和脱敏事件摘要，没有官方样本 ID、页面 ID、GT 路径或原始模型输出。

## 7. 结论与下一步

已验证：S0 本机评分器真实通过；S1 分组完成；在用户追加授权下，第三轮五页独立达到 5/5，两个自然空页有封存后 GT 证明，S2 通过；`full-01` 的 180 个槽位（179 份 trace，其中 178 页完整 ok）与 `full-02` 的 138 个槽位（137 份 ok trace，第 138 页有完整 21 个响应和输出但无 trace）均已保留；recorder 修复 `874145d`、全新 `full2` 阶段 `cbda5eb` 与 R003 适配器重复请求归因修复 `8163387` 均已提交并通过离线测试。未验证且不可声称：完整 1,651 页 P0R、官方六项基线、P0/P0R 质量、表格策略 P2/A/B/F/V/V0/D、Adapt/H/L 和三项研究指标。由于两次全量都未完成，S4 不能通过，任何真实质量或策略收益结论都不成立。

保留所有已封存五页证据、`full-01` 的 178 个完整 ok 页及失败/中断证据、全新 `full-02` 的 137 个 ok 页及第 138 页的 `P0.md`/`result.json`（无 trace）和原事件；采集/模型/配置不变，P0 默认路径不变，未合并。请审阅者明确选择其一：
1. **同次继续 `full-02`**：授权使用修复后的适配器继续同一 `full-02`：复用 137 个完整页和第 138 页已保存的 21 个模型响应（不新增这页的模型调用，先按既有对象离线重建/纠正该页归因 trace 与台账），随后只运行剩余 1,513 个未启动槽位；不新增整页槽位。
2. **再授权全新全量**：明确授权修复后的新一轮 1,651 页全量预算（新的计划、锁、run_id 和槽位命名空间）。
3. **停止**：不追加运行，将当前证据以 PARTIAL 收尾。

在收到明确授权前，我不会再发起任何模型调用、`full-02` 续跑、第三轮全量或官方评分；等待审阅者裁决。
