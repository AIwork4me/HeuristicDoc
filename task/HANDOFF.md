<!-- HD-R007-CHAIN -->
> **当前任务 R007**　本次授权以 [R006 收尾记录](R006/PR9_CLOSEOUT/TASK.md) 和 [R007 发布说明](R007/PUBLISH.md) 为准。当前实验分支 experiment/r007-xtx 指向 docs/r007，四阶段同一张实验 Draft PR。
>
> R006 研究 PARTIAL，用户授权接续，尚待主审。父提交 `be156388764c4e28e227e00c302691b38af8c2d7`。下方旧派工与之冲突的内容只作历史记录。

# Windows 交接 · R006 OmniDocBench-ROCm 与完整 1,651 页基线

**两个 PR 负责不同的事。** 任务 Draft PR 只发布 `task/` 与任务文档更新；实验 Draft PR 交付代码、测试、脱敏证据和完整的七节 Markdown 结果。用户复制实验 PR 首帖送审，不要求另传 ZIP 或日志。

## 1. 核对派工和已有实验

本次父实验为 R005 实验分支 head `782355758240ae564aa5c598d232747e8d58809c`（PR #7，Draft），二审 measured `5471e7aa4805657866fdfebf0ca687ab5f055607`，冻结规则 `839e17da9db950cc8fc4dc29cc05fad43c23ee10`。R005 任务 PR #6 的 `docs/r005` 是其祖先；R006 从已核对的 R005 实验 head 建 `docs/r006`，再从任务提交建 `experiment/r006-xtx`，实验 PR 目标为 `docs/r006`。若已有同源分支、工作树或 PR，先核对状态与预算再续做，不重复发起全量。

本轮依据用户 2026-12-31 转交的 R006 v4 指令执行，不是主审 ACCEPT，也不替代 R005 的审阅。任务文件为 `task/R006.md` 与 `task/R006/`（v4 取代 v3 的部署顺序、失败处理和预算）。R004 实机入口仍由 `config/r004/seal.json` 永久关闭；禁止调用 R004 实机入口、旧台账、reserve，禁止读取 R005 历史最终集作为真实成绩。R005 冻结规则仅在按 ARMS/SOURCE_REVIEW 核对后作为 P2 对照。禁止云端 OCR、按文件身份作答、白名单、删除失败页、跨轮拼接、空文件占位和改写官方评分代码。

## 2. 额度与执行顺序

- 先 S0：复用本机 OmniDocBench-ROCm 与官方依赖，独立评分入口必须真实通过（两次正例稳定、一次负例生效、真实 CDM、六项核验、新终端复用）。S0 未通过不得启动模型。
- 再 S1/S2：预注册并隔离 X；最多 3 个合成预热，R002 五页首验 1 轮（必要时提交一项有证据的通用修复后同组复验 1 轮）。首验通过不得复验；每轮独立 5/5，不能跨轮拼接。
- 通过后 S3：冻结代码、配置、模型与恢复策略，全新 run_id、空输出目录、无试验缓存，对同一入口的 1,651 页各一次，含独立重测五页；同次封存 P0 与 P0R。总上限 3 + 5（必要时再 5）+ 1,651 = 1,664 次整页尝试；R003 历史 25 次、超额 20 次单独披露，不抵扣本轮。
- S4：关闭模型，隔离裁判对 P0R 全量官方评分，运行 `baseline_gate.py` 核验轨迹与评分卡，先交付官方六项基线。S4 通过后才进入 S5–S7 的固定表格策略对照（P2/A/B/F/V/V0/D、Adapt、H/L 与三指标）；`V0` 官方全量在封存后执行。
- 所有真实模型、图片、标签、逐页输出、原始日志、绝对路径与凭据仅在本机私有目录；公开仓库只放代码、锁文件、测试和脱敏汇总。真实标注仅隔离裁判可读。

## 3. 环境与证据目录

私有工作区建议 `%LOCALAPPDATA%\HeuristicDoc\r006-judge`（禁止 OneDrive/公共 CI），其中分别保存 S0、计划、采集、五页证据、封存预测、评分与复核；不提交该目录。S0 与全量评分使用独立 CPU 环境；Windows 原生 RX 7900 XTX + HIP 负责推理并记录 `windows-hip`，同机 WSL2 的 `linux-rocm` 只表示评分后端。先以 `probe` 与 `omnidocbench-rocm score --help` 核对实际 CLI、backend、`OMNIDOCBENCH_CHECKOUT`、Python 路径与 CDM；外部仓库保持原状。

S0 通过收据、私有预注册计划、封存索引、评分原件与复核卡的 SHA-256 分别写入私有锁文件；实验 PR 只引用脱敏摘要。正式采集和评分前提交代码并锁定干净实测 SHA；采集、首版、适应最终版与报告 SHA 分列。

## 4. 实现、测试与提交

新代码放入 `scripts/r006/`（采集、恢复、台账、封存、评分/报告适配）及对应测试；保留 R002/R003 历史证据只读。先做离线单测与故障注入，再按顺序运行 S0→五页→全量。用 `python -B -X utf8 -m unittest discover -s tests -p 'test_*.py'` 与包内 `task/R006/support` 的 47 项离线测试，以及 `paired_metrics.py --test`。任何修复都需回归测试，不得删测试或降低标准。

在 `experiment/r006-xtx` 干净树运行实测；采集封存、原始失败、退出码、耗时、显存与调用计数全部保留。`reports/r006/REVIEW.md` 按 `task/R006/PR_BODY.md` 七节模板生成，`reports/r006/results.json` 至少含完整 `base_sha`、`measured_sha` 与 `status`（COMPLETE/PARTIAL/BLOCKED/FAILED），两者同源可复算。提交与推送前逐项审查，禁止提交真值、逐页内容、原始日志、模型、凭据或本机绝对路径。

## 5. 推送、正文同步与边界

`$Base` 为 `docs/r006` 建实验分支时的完整 SHA；`experiment/r006-xtx` 的 Draft PR 目标为 `docs/r006`。推送后执行：

```powershell
$Pr = [int](gh pr view experiment/r006-xtx --repo AIwork4me/HeuristicDoc --json number --jq .number)
python -B -X utf8 task/sync_pr_body.py --pr $Pr
python -B -X utf8 task/sync_pr_body.py --pr $Pr --write --print-body
```

只有 `VERIFIED` 才能报告同步成功；保留本地同版 Markdown。任务 PR 与实验 PR 都保持 Draft，不合并、不执行 R007、不改 P0 默认策略。若发布失败，保存同版正文、提交与真实阻碍。最终返回实验 PR 链接、核验后的 head、可复制全文和一行结论。
