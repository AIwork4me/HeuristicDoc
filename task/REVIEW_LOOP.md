# 每轮审阅只需复制 PR 正文

**从 R003 起，每轮都把完整、脱敏、可独立审阅的 Markdown 写入项目实验 Draft PR 的首帖正文。** 同一轮追加代码、补跑、失败、撤回结论都要更新同一正文。R009 最终稿保留于 `experiment/r009-xtx → docs/r009` 的 PR #15；R010 另建累计实验 PR，不能把旧正文当新正文。

## 五步交接

1. **审阅者下达。** 用户在本次 R011 授权中指定任务、R010 最终父提交、阶段顺序、预算与数据边界。Windows Codex 核实仓库、任务提交和 base；不替换任务文件，不提前打开保留组。
2. **Windows Codex 执行。** 按 `task/R011/TASK.md` 和 A–E 文件，先提交实现与测试，记录真实 measured SHA；只从干净工作树执行；阶段报告写入同一实验 Draft PR 的累计首帖。每次修订必须有更早的失败证据，一次只改变一个可解释机制；结构修改、参数、评测/模拟器/基础设施修复分开记。
3. **提交与冻结。** 每阶段先提交代码，再运行，再封存原始证据，最后单独提交报告。冻结前保留全部失败版本、未采用版本和负结果。最终统一冻结 A–D，再一次性揭示所有保留组和 Real-Audit；禁止因结果不理想重开保留组。
4. **用户转交。** 用户只需复制实验 PR 的完整首帖 Markdown。任务 Draft PR 只含任务计划，不含实验结果，不能混用。
5. **审阅者决定。** 依据正文复算指标，区分 Aggregate、原始私有证据、离线估计、合成、真实回放和未来模型实验。收到新的明确授权前执行端保持当前轮，不自行合并、不启动 R011。

## R009 收尾流程

R009 的最终审计已经完成。原 PR #15 的完整首帖由 R009-REVISE-02 aggregate 生成，保留七节、真实 base/measured、旧失败与限制；任务分支 `docs/r010` 只增加 `task/R009/REVIEW.md`，记录主审的 R009-REVISE-02 意见与执行端收尾结论。不得改写 R009 任务定义、冻结策略或历史原始输出。

## 交付前自检

- 首屏写明状态、关键数据、结论边界和需要裁决的问题；正文删去外链仍足以判断是否达到本轮标准。
- 表格直接显示单位、样本范围、分母、失败数和比较对象；无法测量写 `null` 加原因，不写 0 代替缺测。
- 写实际执行命令、退出码、测试数、配置和关键输出；每项核心判断附脱敏证据或最小合成反例。
- 只放公开信息。禁止真实图片、裁图、GT、原文、私有样本标识、私有路径、设备序列号、密钥和正式集逐样本摘要。
- 报告包含本轮完整 `base_sha`、`measured_sha`；`results.json` 顶层必须有这两个 40 位小写 SHA 和 `status`（COMPLETE/PARTIAL/BLOCKED/FAILED）。`results.json` 与 `REVIEW.md` 必须由同一 aggregate 生成，所有实验数字、状态、版本和时间不得硬编码。
- Markdown 保留规定的七节二级标题和校验段；GitHub 长度限制以 `sync_pr_body.py` 的 UTF-16 校验为准。

## R011 正文同步

```powershell
$Branch = git branch --show-current
if ($LASTEXITCODE -ne 0 -or !$Branch) { throw 'Check experiment branch' }
$Pr = [int](gh pr view $Branch --repo AIwork4me/HeuristicDoc --json number --jq .number)
if ($LASTEXITCODE -ne 0 -or $Pr -le 1) { throw 'Check experiment PR' }
python -B -X utf8 task/sync_pr_body.py --pr $Pr
python -B -X utf8 task/sync_pr_body.py --pr $Pr --write
python -B -X utf8 task/sync_pr_body.py --pr $Pr
```

R011 继续使用通用 `sync_pr_body.py`（tag `r011` 已验证在其通用编号规则内），并实现独立的导出/回读验证器核验远端 `REVIEW.md`、`results.json` SHA-256、分支 HEAD、任务父提交、阶段 measured、revision/freeze/report SHA 和正文长度；不得省略回读。完整首帖须以 `gh pr view` 实际回读，并保存到桌面和 Windows 剪贴板。
