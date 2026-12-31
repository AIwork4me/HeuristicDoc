# R006 v4 辅助工具

将 `task/R006.md` 和 `task/R006/` 放入已核对的 HeuristicDoc 仓库，在仓库根用 Python 3.11+ 运行。主入口对接 OmniDocBench-ROCm，后备入口复用仓库 `scripts/omni_eval.py` 与 `scripts/scorecard.py`。本目录不携带模型权重、真实数据、第三方 OCR 代码和官方镜像。

## 先验证工具

```powershell
python -B -m unittest discover -s task/R006/support -p 'test_*.py'
python -B task/R006/support/paired_metrics.py --test
```

单测使用模拟平台、Docker 和小型输出，只验证编排、拒绝与复核逻辑。**模拟测试全部通过也不能启动 GPU**。优先用 [OmniDocBench-ROCm 评分协议](../SCORER.md) 的 `rocm_score.py` 和 `rocm_metrics.py` 跑本机官方评分。先核实固定版本的 CLI 与证据。`repair_contract.py` 的故障路径与证据约定见 [FIVE.md](../FIVE.md)。`official_doctor.py`、`official_full.py`、`setup_wsl_engine.sh` 仅供后备 Docker 路线，其中正式评分要求非空预测。不得以此为由人工补字。

## 本机裁判专用

下面的 `$J` 代表隔离的私有目录。数据与凭据不入库，不允许把终端中的原始日志、文件名或真值交给开发代理。字段不足时先写带测试的适配代码。任何自编脚本都不能代替真实官方评分。

```powershell
$Tools = 'task/R006/support'
$J = Join-Path $env:LOCALAPPDATA 'HeuristicDoc\r006-judge'
python -B "$Tools/omni_plan.py" --gt data/omni16/OmniDocBench.json --images data/omni16/images --r002 runs/b0-full/run.json --out "$J/inventory"
# 本地按 DATA.md 生成 groups.json，再锁清单
python -B "$Tools/omni_plan.py" --gt data/omni16/OmniDocBench.json --images data/omni16/images --r002 runs/b0-full/run.json --groups "$J/groups.json" --out "$J/plan"
$Lock = (Get-FileHash "$J/plan/private.json" -Algorithm SHA256).Hash.ToLowerInvariant()
# 先将 $Lock 写入预注册记录。实际检查从预注册记录读取，不得以新算的值覆盖已锁摘要。
python -B "$Tools/omni_check.py" --manifest "$J/plan/private.json" --lock $Lock --base "$J/p0r.jsonl" --candidate "$J/v0.jsonl" --tag V0 --out "$J/v0-parity.json"
```

- `omni_plan.py` 第一次索引全部原图和 GT，强校验 R002 原图及协议，输出 `private.json` 和本地 `judge_summary.json`。核对 `ignore` 漏标及版本语义后方可采用统计。第二次提供 `groups.json`，其为 UID 到 `{"group":"64个小写十六进制字符","status":"clean"}` 的完整映射，status 另可用 exposed 或 unknown。分组来源证据、聚类和近重复归并由执行端实现。脚本只检查成员和完全相同图像的组一致性。第一次输出不能当冻结版。
- `omni_check.py` 使用每臂独立的 UTF-8 JSONL，每个输入恰好一行，共 1,651 行。共同字段 uid、arm、image_sha256、evidence_sha256、config_sha256、non_table_sha256、attempts、http、terminal、md_sha256。摘要为 64 位小写十六进制，config 指原模型推理参数，策略配置另存。evidence 是冻结响应、裁图与失败证据的可验证摘要。terminal 取 ok、blank、error、timeout、interrupted。已核查的真实空输出在回放记录中标为 ok，另附 verified_empty 与真实零字节摘要，原始 P0 的 blank 和恢复终态仍在私有 trace 单列。失败没有有效 MD 时 md_sha256 用 null。失败原件另存。P0R 的 attempts 为 1，候选 attempts 和 http 为 0，候选再填布尔 changed、整数 errors 和 partial_returns。未开始槽位不得伪造终态。校验不代替从实际原件重算或审核模型日志。
- `paired_metrics.py` 使用一对策略、一个组、一个域的真值格对齐结果。每行字符串 domain、split、left、right、source、table、cell，a 与 b 取 C/W/U/I，布尔 critical、exact_a、exact_b、changed、abstain、same_bytes。table 在同一来源中唯一，含页标识。changed、same_bytes 表示右臂相对 P0R 的表格字节变化，两个字段互反。先按真值校验键集合，再调用 `python -B task/R006/support/paired_metrics.py aligned.jsonl --cells 120 --tables 5`，将示例数量替换为锁定的真实格和含格表数。无网格和无有效格表另计。区间、位置内容、严格整表、语义可判覆盖和证据归因按 [METRICS.md](../METRICS.md) 实现，不能把脚本的简化计数当完整裁判。
- `source_inventory.py` 只读检查本地 OCR 源码。可用 `python -I task/R006/support/source_inventory.py` 默认搜索约定的本地副本。结果仅在本机查看，按 [SOURCE_REVIEW.md](../SOURCE_REVIEW.md) 检查许可与外置模块。

## S4 全量基线的交叉复核

在正式采集前封存私有锁，字段为 phase=full、run_id、model_sha256、config_sha256、manifest_sha256、trial_sha256、gate_sha256。run_id 为独立随机生成的 64 位小写十六进制标识，其他取实际内容摘要。manifest 指 `omni_plan.py` 带分组的 private.json。trial 指通过轮的 `repair_contract.py` 输出，trial-plan 指对应的五页私有预注册计划。gate 指实际 S0 通过回执。正式运行与五页试验的模型及恢复配置摘要必须相同，run_id 必须不同。

```powershell
python -B task/R006/support/baseline_gate.py --lockfile $BaselinePlan --lock $PreRegisteredSha --manifest $FullManifest --trial $FiveReceipt --trial-plan $FivePlan --root $FullEvidence --seal $FullIndexSha --card $P0RCard --card-lock $ScoreReceiptSha --out $BaselineReceipt
```

`$FullEvidence` 的结构与 [五页协议](../FIVE.md) 一致，index.json 覆盖正式 1,651 个 UID。每页 trace.json 在五页契约基础上增加 attempts=1、all_regions_accounted=true、omitted_regions=[]、errors=[]，后两项为未解决的异常和未闭合识别义务，保留 primary 的全部原始错误。必须从真实台账核实后生成，禁止默认填值。P0RCard 为 `rocm_score.py verify` 生成的 P0R 私有卡。控制文件各自摘要应取自独立的注册、采集与评分封存记录。若存在自然空页，传入 `--empty-proof` 和 `--empty-lock`，要求与本次全量 index 同一份封存，含所有空预测。用全量独立重验替代对五页证据的手工拷贝。需要单独复核五页子清单时，保持同一 run_id 和完全相同的 trace 摘要，以实际子索引封存独立证明。

P0R 评分输入与全量轨迹的 MD 摘要集合必须相等。所有触发通用恢复的页面在 run_stats 中计入 fallback，真实空另报。脚本返回 BASELINE_EVIDENCE_CHECKED 只表示输入间一致，仍需验证执行进程、原始响应、真实设备、使用的评分器、访问隔离及不可篡改的外部封存记录。合成测试未获取真实成绩。
