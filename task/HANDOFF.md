# Windows 交接 · R005 启发式表格结构恢复

**两个 PR 负责不同的事。** 任务 Draft PR 只发布 `task/`，实验 Draft PR 交付代码、测试与完整的脱敏 Markdown 结果。用户将复制实验 PR 首帖送审，不要求另传 ZIP 或日志。

**本轮没有实机入口。** R004 的实机采集已由提交内封印（`config/r004/seal.json`）永久关闭；R005 新增模型推理预算 0。全部工作纯 CPU 离线：不下载模型、不调用云端 OCR、不运行正式评测、不访问 R004 reserve 与任何正式材料。唯一的真实材料是 R004 已封存轨迹里的 4 个已授权表格区域（只读，结果标明曝光）。

## 1. 核对派工和已有实验

本次父实验为 [PR #5](https://github.com/AIwork4me/HeuristicDoc/pull/5)，第 3 次送审 head `da3326007f2e9ab1cd549d8c7cc334e9801c3ade`（measured `78c4f87441a474c8548dca72dcbce9c75dc5ec0a`）。主审对第 2 次提交限定接受三项研究结论（见 [R004 审阅结论](R004/REVIEW.md)），最终审阅待裁决；本轮派工来自用户 2026-12-30 的明确授权，不是主审 ACCEPT。常规任务分支 `docs/r005`，实验分支 `experiment/r005-xtx`。

- 新实验将任务分支名记为 `$Parent`、其核实后的完整任务提交记为 `$Base`。`$Base` 必须是 `da33260` 的后代（任务分支以 R004 最新经核对的实验提交为父版本，Git 历史连续）。确认 `git show "$($Base):task/CURRENT"` 为 R005，根目录有 R004 全部代码与两份报告、`config/r004/seal.json`、`task/sync_pr_body.py`、`task/R005/{TASK.md,prompt.txt,followup.txt,PR_BODY.md}`。
- 已有同一轮的 worktree、实验提交或 PR 时，先查 `git worktree list`、本地和远程分支、对应 Draft PR、`reports/r005` 及本机所有 R005 输出。同源同版本继续原实验；已完成且正文核验成功则返回结果，不重复执行。
- 实验开始后不得修改任务、评分口径、CURRENT 或默认解析路径。禁止强推、重置他人分支、清理旧工作区、改动 PaddleOCR-VL-ROCm 或另建无关仓库。不得解除 R004 封印，不得读取 R004 reserve。

## 2. 实验与提交

读 [任务书](R005/TASK.md)，执行 [首轮](R005/prompt.txt)，封存首版后执行 [追问](R005/followup.txt)。先提交代码、测试与预注册配置（`config/r005/prereg.json`），在干净提交上测量；**最终检查集只能在冻结提交之后生成并评估一次**。按 [专用模板](R005/PR_BODY.md) 填写 `reports/r005/REVIEW.md`，同时生成结构化结果。不得在报告文件中手填自身 head 或同步校验块。

只暂存经逐项审查的明确文件。全部提交都要检查。禁止上传路径、凭据、私有原文、逐页预测、真实页图、轨迹、日志、模型、真实设备标识、标注、保留集与可还原私有数据的映射。合成演示图如需入库，只能是模拟器生成的、无私有内容的图片，并逐张检查。不要把解压包、脚本或工作目录整体加入仓库。

在干净实验 worktree 根目录做本地检查（`$Package` 为用户交付包的绝对目录；`check_report.py` 若不适用于 R005，记录并以 `unittest` 与 `scripts.submit_task` 为准）。

```powershell
python -B -X utf8 -m unittest discover -s tests -p 'test_*.py'
if ($LASTEXITCODE -ne 0) { Write-Warning 'Inspect, fix or disclose test failures and use a non-COMPLETE status for unresolved failures' }
python -B -X utf8 -m scripts.submit_task --base $Base
if ($LASTEXITCODE -ne 0) { throw 'Local packaging failed' }
git diff --stat "$Base..HEAD"
git status --short
```

记录测试失败，勿删测试或伪造成功。缺证据或已知失败时，仍须报告 PARTIAL、BLOCKED 或 FAILED 和完整失败记录。

## 3. 推送并建立实验 Draft PR

先检查 `gh api user --jq .login` 为 AIwork4me，`origin` 的 fetch 与 push 只指向目标仓库。复核每一条待推送提交和本地审阅包。`$Branch` 为 `experiment/r005-xtx`，父分支为 `docs/r005`。

```powershell
$Repo = 'AIwork4me/HeuristicDoc'
$Branch = 'experiment/r005-xtx'
$Head = git rev-parse HEAD
if ($LASTEXITCODE -ne 0 -or (git branch --show-current) -ne $Branch) { throw 'Wrong branch' }
if (git status --porcelain) { throw 'Uncommitted work' }
$Remote = git ls-remote --heads origin "refs/heads/$Parent"
if ($LASTEXITCODE -ne 0 -or !$Remote -or ($Remote -split '\s+')[0] -ne $Base) { throw 'Check parent' }
git push --no-follow-tags --recurse-submodules=no origin "$($Head):refs/heads/$Branch"
if ($LASTEXITCODE -ne 0) { throw 'Push unverified' }
```

已存在的实验分支只允许已核实的本人同源 PR 快进。推送后核实远端实验 head 等于 `$Head`。仅首次且不存在实验 PR 时创建：

```powershell
gh pr create --repo $Repo --draft --base $Parent --head $Branch --title 'R005 | Heuristic Table Structure Recovery' --body-file reports/r005/REVIEW.md
```

## 4. 同步首帖与回读

首次和每次追加后都执行（见 [审阅流程](REVIEW_LOOP.md)）。`$Pr` 必须是 R005 实验 PR 号（大于 #5）。

```powershell
$Pr = [int](gh pr view $Branch --repo $Repo --json number --jq .number)
if ($LASTEXITCODE -ne 0 -or $Pr -le 5) { throw 'Check R005 experiment PR' }
python -B -X utf8 task/sync_pr_body.py --pr $Pr
if ($LASTEXITCODE -ne 0) { throw 'Check PR preflight and preserve manual edits' }
python -B -X utf8 task/sync_pr_body.py --pr $Pr --write --print-body
if ($LASTEXITCODE -ne 0) { throw 'PR body or SHA unverified' }
```

只有 `VERIFIED` 才能报告已同步。若 `sync_pr_body.py` 对 R005 的支持有问题，允许做必要的兼容性修复并增加测试，不得削弱已有检查。输出实验 PR 链接、核验后的 head、两句结果及可复制 Markdown 全文。列任务 PR 供追溯。若发布失败，标“未发布”并提供本地同版正文及阻塞原因。保持 Draft，等待用户转交审阅；不合并，不执行 R006。
