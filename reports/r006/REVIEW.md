# R006 · OmniDocBench-ROCm 官方评分与五页恢复 · 第 1 次提交

状态 BLOCKED

S0 本机官方评分器已真实通过：A1/A2 六项均为满分、负例 B 的 overall 为 41.8415。五页复验在授权轮次内只有 3/5 可用终态（其中 2 页为严格空输出，尚无独立裁判 empty proof），2 个 PEG_500 页仍为 error；首验为 1/5。复验后只用离线代码和只读诊断修复了 CLI 帧解析与“首个失败区即中止”的恢复控制流，未新增模型调用；诊断显示 86 框/22 义务页可离线重组 22/22，但 16 框/15 义务页仍缺 13 个响应。按 R006 v4，S2 未单轮 5/5，1,651 页全量未启动，官方六项基线、三研究指标和 S5–S7 表格策略均未测。请裁决是否另行授权一次新的五页轮次；否则本轮以 BLOCKED 收尾，不启动全量。

## 1. 版本与范围

| 项 | 实测记录 |
|---|---|
| 父任务、上次审阅和允许范围 | R006 v4。父实验 R005 实验分支 head `782355758240ae564aa5c598d232747e8d58809c`（PR #7，Draft）；R005 二审 measured `5471e7aa4805657866fdfebf0ca687ab5f055607`，冻结规则 `839e17da9db950cc8fc4dc29cc05fad43c23ee10`。R006 任务 PR #8 的目标为 `experiment/r005-xtx`，本实验分支从 `docs/r006` 建立，实验 PR 目标为 `docs/r006`。R004 实机入口未调用，R005 历史最终集未用作真实结果。 |
| base_sha | `8609dc19ffd8616f084c127857990f4d0de7efc3` |
| measured_sha | `c700333c86a03c6acc498c516b508485b61f7ebf` |
| 第一版与本次修改 | S0 合成夹具适配提交 `ff7b88200b7ab69940210e0a33744ac9c77fb169`；首验失败后的通用修正为 `7bb394d`（自然空终态与 raw multimodal CLI 传输）和 `cae48c71857082ed1bd56f24cec976d079d7030c`（recovery-v2 预注册）。复验仍失败后提交 `a38b1b1e17cd170dc21ead3b43093be23dc228fc`（CLI stdout Windows CRLF 帧解析）和 `c700333c86a03c6acc498c516b508485b61f7ebf`（PEG 恢复对每个义务隔离失败并继续处理，新增 2 个 mock 回归）；两项修正均没有新增模型调用，只经离线验证。实际消耗页面额度的 live 采集提交是 `ff7b882`（预热、首验）和 `cae48c7`（复验）；在 `measured_sha` 之后只新增本报告目录。 |
| 环境与模型 | 原生 Windows `Windows-10-10.0.26300-SP0`，AMD Radeon RX 7900 XTX，HIP 设备 `ROCm0`，驱动 `32.0.32029.2010`；Python 3.11.18，PaddleOCR/PaddleX 3.8.0，PaddlePaddle 3.2.1（CPU），Pillow 12.1.0，numpy 2.3.5，opencv 4.10.0，openai 3.76.1。llama.cpp b9884 `llama-server.exe` SHA-256 `26a27d7516cb0405e402f9c71efecc168c93635be54ddccf4eac3267b9677f28`；同 runtime 的 `llama-mtmd-cli.exe` SHA-256 `5f861aeb8ad41fb238c1c0501aa2ce0422c879ab1a60a3cf4a6ad0e9808f96b6`。服务参数：`-ngl 99 --device ROCm0 --ctx-size 16384 --parallel 1 --log-verbosity 4`，仅回环端口 8118。模型指纹 `5d57c9d28ca4ae761e07ca09a3e42c92f7fb65393b584aef5469226f90ad4ff9`；recovery-v2 配置指纹 `3517112cad908748b1e6f2115bb86262af42c542c1291013df8cba171ca079d6`。 |
| 数据与协议 | OmniDocBench v1.6_full，私有清单 1,651 页；batch 1、并发 1；布局在 CPU，方向分类、unwarping、图表和印章关闭，布局检测与 deform 开启。预算上限为 3 次合成预热 + 5 页首验 + 必要时 5 页同组复验 + 1,651 页全量一次，共 1,664 次整页尝试；页面级槽位由跨进程持久台账原子占用。S0 用独立 WSL2/Ubuntu 24.04 评分环境；实机推理和评分没有并发。 |

## 2. 上轮意见处理

| 优先级与原意见 | 采取的动作 | 实测证据和变化 | 仍未解决的部分 |
|---|---|---|---|
| 本轮为 R006 v4 首次送审；没有上轮 R006 审阅意见 | 按 R006 v4 顺序先做 S0，再做预热、五页首验、修复后同组复验 | S0 通过；预热 3/3；首验 1/5；复验 3/5 可用终态 | S2 未通过单轮 5/5，不能进入全量 |
| 继承约束：R005 PR #7 只接受研究结题，不是 R006 的 ACCEPT | 未把 R005 的 175/53 或 686 格等历史数字挪作 R006 真实基线；未读取 R005 历史最终集 | 本轮没有真实质量分数，研究指标全部为 null；R003 历史 25 次（超额 20 次）单列且不抵扣 | 仍需一次合格的 P0R 官方全量基线后才能比较策略 |
| 继承约束：R004 永久封印、不得换模型或改 P0 默认策略 | 未调用 R004 入口、旧台账或 reserve；未改默认策略、未换权重、未调阈值 | 所有捕获仅用锁定的 R002 权重和既定服务参数；P0 主路径与 P0R 恢复同次记录 | 无 |

## 3. 配对结果

S0 只验证本机评分能力，使用自造一页文档，不是真实数据成绩。指标方向：Overall/CDM/TEDS/TEDS-S 越高越好，Text Edit/Reading Order Edit 越低越好。

| S0 臂 | 页数 | Overall ↑ | Text Edit ↓ | Reading Order Edit ↓ | Formula CDM ↑ | Table TEDS ↑ | TEDS-S ↑ |
|---|---:|---:|---:|---:|---:|---:|---:|
| A1（正确预测） | 1 | 100.0000 | 0.000000 | 0.000000 | 100.0000 | 100.0000 | 100.0000 |
| A2（与 A1 相同的逐字节预测） | 1 | 100.0000 | 0.000000 | 0.000000 | 100.0000 | 100.0000 | 100.0000 |
| B（故意破坏文字、顺序、公式、表格与结构） | 1 | 41.8415 | 0.256198 | 0.500000 | 26.7000 | 24.4444 | 44.4444 |

手工可复算：B Overall = ((1 − 0.256198347107438) × 100 + 24.444444444444446 + 26.700000000000003) / 3 = 41.841536577900214；A1/A2 的六项均精确相同。真实 CDM 样本数 A1/A2/B 均为 1，TEDS 样本数均为 1，无 timeout/error/exception，warnings 为空。

本轮五个历史故障页面的终态如下。这里只统计五页验收，不是 1,651 页质量分；自然空必须在预测封存后由独立裁判证明，不能以“输出为空”代替。

| 运行 | 页面尝试 | 恢复后非空 ok | natural_empty（待独立证明） | error | 单轮 5/5 | 退出码 | 封存 index SHA-256 |
|---|---:|---:|---:|---:|---|---:|---|
| 五页首验 | 5 | 1 | 0 | 4 | 否 | 2 | `2d757642addf799fd7268655214ffe774273a68c4fdfff2d481b5d905f9b1188` |
| 五页复验 | 5 | 1 | 2 | 2 | 否 | 2 | `5ee620e1584749624c7542a521b31b544c1730ea57ce7dcea37f5e452325c430` |

描述性运行数据（不是合格基线，不能替代 P0R 全量性能）：

| 运行 | 页面尝试 | 可用终态 | 墙钟 s | 页/s（含加载） | 页 P50 / P95 ms | 专用显存峰值 / 容量 MiB | 最大采样空档 ms |
|---|---:|---:|---:|---:|---:|---:|---:|
| 合成预热 | 3 | 3 | 20.04 | 0.1497 | 2579 / 3162 | 4147.1 / 24536.2 | 101.7 |
| 五页首验 | 5 | 1 | 39.14 | 0.1278 | 4660 / 11701 | 4309.4 / 24536.2 | 105.3 |
| 五页复验 | 5 | 3（含 2 个待证明空） | 44.03 | 0.1136 | 5420 / 13773 | 7030.6 / 24536.2 | 106.0 |

页/s = 页面数 / 该运行墙钟（墙钟包含模型加载）；P50/P95 来自逐页 `ms + recovery_ms`，五页轮次只有 5 个样本，仅供描述。显存空闲中位数 1390.5 MiB，采样间隔目标 100 ms；三次运行的最大空档均略超 100 ms 目标但低于 250 ms 的不可靠阈值，已标注意外回落风险。B0、P0R 真实全量的 P50/P95、页/s、显存和调用/页均为未测，原因是 S2 未通过、全量未启动。

## 4. 本轮验收

- **S0 官方评分器：达标（PASS）。** A1/A2 六项完整结果为 100/0/0/100/100/100，B 为 41.8415/0.256198/0.5/26.7/24.4444/44.4444；两张正例卡与一张负例卡均可独立复核。gate SHA-256 为 `dbd5380a82d0f8af5aee59dd0d606741cce2ec8cce819219a32da34b14b68992`，新终端复跑得到同一摘要。协议绑定：上游 `2b161d010d2e3aff77a0edef359ea3a6411d23cd`，平台 `1abd8bee5f09e59eb659028649287d2a78a8b9ab`，平台桥 `fe81ad756c046d13771662902ae080e91b306a18c96b83512d1c74276c772374`，doctor `a6a60d243ef980243308b288138eed1272b970f31102ce71349ec68de132dd07`。最初三次判定暴露了上游首表 `pred_position` 的已知缺陷（issue #273 / PR #260）；只适配了合成 S0 夹具的 table block `order` 字段，三次失败原始证据保留，没有修改官方算法、阈值或真实 GT。
- **S1 预注册与隔离：完成。** 1,651 页分为 933 组；暴露组 X 为 64 页/4 组，Adapt 可用为 47 页/34 组，Z 382 页，H 739 页，L 419 页。私有 manifest SHA-256 `fe18c355d11ef52c5b209dc5fc66b1290cdf07ddb13ce8e66340062de0b60610`，fingerprint 文件 SHA-256 `d54c1848fe7ae02e8e3a6f61de35bd7de79f9f941fd0e8d21978f3a90989d5aa`。预热 3 页全部成功；未运行全量计划已锁定为 `51da6dda493593e0143230d8041987a166f34ddfde0b7431f134f623fd92e8c1`，最终未使用。
- **S2 五页独立验收：未达标（FAIL）。** 首验（plan `754e1a01ea22800df6e0f1edfd9618343afc2cc25c1e4589273c9f3bb140e70b`，run_id `02ea8911119e5f05aca14cd980363518b19f6fedc24eb811f56cc103bb8cb40e`）为 1/5：NO_BOX 与 EMPTY_RESPONSE 的首遍恢复输出触发记录器终态 schema 拒绝，2 个 PEG_500 的 `/completion` 兼容传输仍被 b9884 PEG 解析器以 HTTP 500 拒绝，仅 IGNORED_ONLY 成功。修复后复验（plan `cac620b9693a09044800252a40f190d2098515d0fa40d6124b90f1146deb1dee`，run_id `ce614f8308ec954ab09a94368e6f749f5ca879d9087a113a629347d64ebdebb9`）为 3/5 可用终态：1 个 IGNORED_ONLY 零新增调用导出成功，2 个 NO_BOX/EMPTY_RESPONSE 返回严格空且 `finish_reason=stop`，2 个 PEG_500 页仍为 error。独立 `repair_contract.py` 对复验退出码为 1，输出 `Rejected five-case evidence: ValueError`，没有生成 receipt。两个空页没有独立裁判证明，因此不能记为 verified_empty；本轮未满足单轮 5/5。
- **PEG_500 复验的精确闭合缺口。** 16 框/15 个识别义务的页面首遍状态为 1 ok、1 peg500、1 aborted、12 skipped；复验只发出 1 次兼容请求，同一恢复循环在该请求的解析错误处中止，`r2` 与 12 个 skipped 从未续办，最终有 13 个义务没有本轮响应。86 框/22 个义务的页面首遍为 21 ok、1 peg500；复验保存了该失败区的 1 次兼容生成，但解析错误使终态仍为 error，原有 21 个成功响应保留在失败证据中。两页的原生失败区各记录 3 次 HTTP 500（SDK 自动重试 2 次），恢复请求关闭自动重试。
- **复验后的离线修复与只读重组（不改变失败轮次、不新增额度）。** `c700333` 让 PEG 恢复对每个义务尝试一次并记录失败，不再在首个失败区抛出中止；两个 mock 测试证明一个 compat 失败或传输异常后 `r2`、`r3` 仍各被处理一次。对 `five-02` 已保存原始输出的只读重放（0 模型调用、未改写证据、只用同次运行的流水线配置）显示：86 框/22 义务页可从 21 个原始成功响应加 `r21` 原始 stdout 重组为 22/22，Markdown 3,811 字节，2 个 U+FFFD 仍保留在输出中；16 框/15 义务页只有 2/15 可用，仍缺 13 个义务响应。该诊断不构成合同通过的证据，也不能替代被授权的独立轮次。
- **额度。** 已用整页槽位 13/1,664：预热 3/3、首验 5/5、复验 5/5、正式 0/1,651。两轮各额外产生 4 次恢复生成请求（全页/扩框各 1，兼容传输 2），合计 8 次；它们属于页面恢复，不伪装成新页面或额外整页额度。R003 历史 25 次（超出原授权 20 次）单列，未计入本轮。正式 1,651 页额度**未使用，且因 S2 未通过当前不可用**。
- **S3/S4：未执行。** 没有正式 P0/P0R 预测目录、评分卡或 `baseline_gate.py` 收据；1,651 页分母下没有任何已测质量指标。
- **S5–S7 与三研究指标：未开始。** Zero-shot Generalization、Adaptation Cost、Regression Rate 均为 null；未启动任何表格策略、Adapt 或 H/L 揭盲，也未复用 R005 历史成绩。

## 5. 复现与原始证据摘录

私有目录、模型、图片、原始响应、轨迹和逐页输出均留在本机，以下变量故意不展开为个人路径；命令中的 `$J` 为私有裁判目录，`$D` 为本地 OmniDocBench v1.6_full 数据根，`$E` 为实验 worktree，`$P` 为既有 R002 Python，`$SERVER/$ROCM/$ASSETS` 为锁定服务、平台仓库和模型目录。

```powershell
# S0：WSL Ubuntu-24.04 独立评分环境；真实平台评分，无模型调用
$T = task/R006/support/rocm_score.py
python -B "$T" probe --central "$CENTRAL" --upstream "$UPSTREAM" --out "$J/probe-03"              # exit 0
foreach ($A in 'A1','A2','B') {
  python -B "$T" run --central "$CENTRAL" --upstream "$UPSTREAM" --arm $A --out "$J/$A-03"          # 3 次 exit 0
}
python -B "$T" verify --run "$R" --metric "$M" --stage "$ST" --summary "$SU" --review "$J/$A-review.json" --out "$J/$A-card.json"  # 每臂独立复核，exit 0
python -B "$T" gate --cards "$J/A1-card.json" "$J/A2-card.json" "$J/B-card.json" --out "$J/s0-pass.json"  # exit 0
sha256sum "$J/s0-pass.json" "$J/s0-pass-recheck.json"

# 原生 Windows 实机采集；不并发评分
$P -B -X utf8 -m scripts.r006.capture --stage warmup --plan "$J/warmup-plan.json" --lock 353346dadefdfa0eae58e81d2c88f115bfd6847cbf900610ff300cfe30071ef9 --images "$D/images" --ledger "$J/ledger" --out "$J/warmup-01" --server "$SERVER" --rocm-repo "$ROCM" --assets "$ASSETS" --luid "$PRIVATE_LUID" --hip-device ROCm0 --driver 32.0.32029.2010 --bench-id xtx-01 --port 8118  # exit 0, 3 pages, failures 0
$P -B -X utf8 -m scripts.r006.capture --stage five --plan "$J/five-plan.json" --lock 754e1a01ea22800df6e0f1edfd9618343afc2cc25c1e4589273c9f3bb140e70b --images "$D/images" --ledger "$J/ledger" --out "$J/five-01" --server "$SERVER" --rocm-repo "$ROCM" --assets "$ASSETS" --luid "$PRIVATE_LUID" --hip-device ROCm0 --driver 32.0.32029.2010 --bench-id xtx-01 --port 8118  # exit 2, failures 4
$P -B -X utf8 -m scripts.r006.capture --stage retry --plan "$J/five-retry-plan.json" --lock cac620b9693a09044800252a40f190d2098515d0fa40d6124b90f1146deb1dee --images "$D/images" --ledger "$J/ledger" --out "$J/five-02" --server "$SERVER" --rocm-repo "$ROCM" --assets "$ASSETS" --luid "$PRIVATE_LUID" --hip-device ROCm0 --driver 32.0.32029.2010 --bench-id xtx-01 --port 8118  # exit 2, failures 2

# 独立五页合同检查：未通过，没有 receipt
$P -B -X utf8 task/R006/support/repair_contract.py --plan "$J/five-retry-plan.json" --lock cac620b9693a09044800252a40f190d2098515d0fa40d6124b90f1146deb1dee --root "$J/five-02" --seal 5ee620e1584749624c7542a521b31b544c1730ea57ce7dcea37f5e452325c430 --out "$J/five-02-repair-receipt.json"  # exit 1

# 在干净实测提交 c700333c86a03c6acc498c516b508485b61f7ebf 上重跑
$P -B -X utf8 -m unittest tests.test_r006                                      # Ran 12 tests, OK, exit 0
$P -B -X utf8 -m unittest discover -s tests -p 'test_*.py'                   # Ran 258 tests, OK (skipped=5), exit 0
$P -B -X utf8 -m unittest discover -s task/R006/support -p 'test_*.py'       # Ran 47 tests, OK, exit 0
$P -B -X utf8 task/R006/support/paired_metrics.py --test                     # PASS, exit 0
```

真实输出摘录（脱敏）：

```text
S0 gate SHA-256: dbd5380a82d0f8af5aee59dd0d606741cce2ec8cce819219a32da34b14b68992; recheck SHA-256 identical
S0 A1/A2 overall=100.0, B overall=41.841536577900214; B CDM/TEDS/TEDS-S sample_count=1
warmup-01: status=recorded, pages=3, failures=0, elapsed_s=20.04, index_sha256=3951ab373ea56903ffc0a7ed5a327b90b3de64a4a50bb533080f98d077ae6dcb
five-01: status=failed_pages, pages=5, failures=4, elapsed_s=39.14, index_sha256=2d757642addf799fd7268655214ffe774273a68c4fdfff2d481b5d905f9b1188
five-02: status=failed_pages, pages=5, failures=2, elapsed_s=44.03, index_sha256=5ee620e1584749624c7542a521b31b544c1730ea57ce7dcea37f5e452325c430
five-02 repair_contract: exit 1, Rejected five-case evidence: ValueError, receipt_exists=false
offline audit: calls_added=0, evidence_modified=false, sha256=434771986c4030433f80cab293958eaaabac6928db7ff7cca952d17dd36aa264
  r1: stdout_bytes=44, content_bytes=1, cli_eval_runs=1 < 4096, prompt_tokens=187 == server_task_tokens=187, invalid_utf8_replacements=1
  r21: stdout_bytes=800, content_bytes=757, cli_eval_runs=261 < 4096, prompt_tokens=473 == server_task_tokens=473, invalid_utf8_replacements=2
offline audit checks: crop_sha256_matches_entry=true, prompt_matches_entry=true for both regions
offline salvage (read-only, 0 calls, no evidence rewrite):
  86 boxes / 22 obligations: 22 contents present, md_bytes=3811, md_nonempty=true, replacement chars in md=2
  16 boxes / 15 obligations: 2 contents present, 13 obligations missing, partial md_bytes=144 (diagnostic only)
  audit sha256: 86-box=c24cb75f115fe4491994381444d482cf6fcd1dedd3c639d04398077abeb0bd0a; 16-box=cbb2fd0664c873b309a050156855930ebd754f0b06a88d3983786cf5e18e210d
```

## 6. 失败与反例

**最小脱敏案例（CLI 帧解析）。** 使用合成标题标记与内容字节构造 b9884 的真实单轮 stdout 形态：`marker + CRLF + CRLF + content + CRLF + CRLF + CRLF`，其中 content 含一个合法换行和无效 UTF-8 字节 `0x81`。期望解析出 `line1\nline2\n0x81`；旧实现在 marker 后只接受 LF 并要求只去掉一个结尾换行，实际报 `mtmd_cli/missing_marker`，首次分歧在 stdout 帧边界，不在模型生成。影响为复验 2/5 页被记为 error，并使 16 框页在 `r1` 中止后缺少 13 个义务响应。新实现按源码固定帧接受 CRLF/LF、去掉三处程序换行并逆转 Windows CRT 的换行扩展；两个回归测试覆盖正例、空内容、错误 marker、缺空行和缺结尾换行。该修复未再调用模型，未改动或覆盖五页原始失败目录。

**恢复循环提前退出。** 复验实现在 `r1` 的兼容返回未通过校验时直接抛出，导致同页 `r2` 与 12 个 skipped 义务从未发出，共缺 13 个本轮响应。该控制流错误在 `c700333` 中修复：每个义务只尝试一次，失败与异常进入 `unresolved` 并继续后续义务；页面仍因未闭合义务保持 error，但在错误轨迹中保留全部尝试详情。两个新增 mock 回归分别覆盖返回 `ok=false` 和抛出传输异常两种情况，均验证其余义务仍被处理且不重试已成功区域。修复没有改写已封存的 `five-02`，也没有产生新的 live 结果。

**自然空记录器失败。** 首验两个页面的恢复已得到正常 `finish_reason=stop`，但记录器因空 Markdown 终态事件不满足 `$/objects: fewer than 1 matching item(s)` 而拒绝，终态为 error；改成显式 `natural_empty_candidate` 对象后，复验得到 0 字节预测。严格空必须同时满足正常完成、真实零字节和独立裁判的四类可评计数全 0；只有响应对象、没有裁判证明的页面仍留在待证明状态，不冒充通过。

**PEG 的真实剩余风险。** 两页兼容 stdout 的原文分别为 1 字节和 757 字节，其中分别有 1 和 2 个无效 UTF-8 替换字符。按预注册的传输语义，客户端以 U+FFFD 替换坏字节，这是可见的行为变化，不能声称与原 HTTP assistant 内容逐字节等价；坏字节可能正好位于公式或中文字符内部。已保存的 crop 与条目摘要、条目 prompt 与 CLI prompt 文本均逐一相等，CLI 生成数 1/261 均小于 4,096 且进程正常退出，但完整的 `/apply-template` 响应字符串没有单独落盘，因此目前只能证明 prompt token 数和服务端原始任务计数逐一相等，不能证明模板展开的每一个字节相同。这个解释仍不能排除。

**负控与发布边界。** 合成 parser 负控覆盖错 marker、缺空行、缺结尾程序换行；自然空合同要求 `evaluable_counts` 四类全 0、`all_categories_checked=true`、`ambiguous=false`，不允许把 500、截断或缺失区域当空白。模型路径没有 GT、文件名白名单或按文件身份路由；私有图片、逐页预测、原始响应和 UID 未进入仓库或本报告。所有测试数据均为合成，报告只含聚合计数、哈希和脱敏环境。

## 7. 结论与下一步

已验证：S0 官方评分能力真实通过；预热 3/3；五页首验 1/5；一轮通用修复后复验 3/5 可用终态，但独立合同仍拒绝，且一个 PEG 页缺 13 个义务响应。后续离线修复了 CLI 帧解析和恢复循环提前退出的控制流，并证明 86 框/22 义务页可用既有原始输出只读重组为 22/22；16 框页仍缺 13 个响应。未验证且当前不可声称：P0R 1,651 页官方六项、零工程失败、B0/P0R 配对性能、任何表格策略增益或三研究指标。原假设“兼容传输修复即可在第二轮达标”被推翻；第二个假设“仅 parser 修复即可让复验通过”也被推翻，因为同一循环在失败区提前退出，未续完剩余义务。

保留当前代码与全部失败证据，P0 默认策略不变，未合并、未启动全量。请审阅者裁决是否另行授权一次新的五页验收轮次。唯一后续实验假设：在新预注册的同一配置和模型下，使用已提交的 `c700333`（CLI 帧解析加全义务续办）后，五页可在新单轮达到独立合同 5/5；证伪条件是任一页仍非 `ok`/有独立证明的 `natural_empty`、或任一义务没有本轮响应，此时立即停止、不得启动 1,651 页全量；若审阅者不接受 U+FFFD 这一行为变化，则该假设也判失败，不能以替换后的文本冒充等价的 P0R。
