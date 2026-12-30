# Windows 交接 · R004 v2

**两个 PR 负责不同的事。** 任务 Draft PR 只发布 `task/`，实验 Draft PR 交付代码、测试与完整的脱敏 Markdown 结果。用户将复制实验 PR 首帖送审，不要求另传 ZIP 或日志。

## 1. 核对派工和已有实验

本次父实验为 [PR #3](https://github.com/AIwork4me/HeuristicDoc/pull/3)，已审 head `c81a5160fbb890b02ca662c5a1c9bab6e1885b59`。核对 [审阅范围](R003/REVIEW.md) 和实际文件，使用已验证的任务分支与完整提交。常规任务分支 `docs/r004-v2`，实验分支 `experiment/r004-xtx`。若任务已合并，使用经核验的落地提交。只在 AIwork4me/HeuristicDoc 操作。

- 新实验将任务分支名记为 `$Parent`、其核实后的完整任务提交记为 `$Base`。`$Base` 不等于 PR #3 的 head。确认 `git show "$($Base):task/CURRENT"` 为 R004，根目录有 R003 代码、两份 R003 报告、`task/sync_pr_body.py` 和 `task/R004/example.json`。
- 已有同一轮的 worktree、实验提交或 PR 时，先查 `git worktree list`、本地和远程分支、对应 Draft PR、`reports/r004` 及本机所有 R004 输出。确认身份、已审父实验、分支来源和原额度。同源同版本继续原实验。已经完成且正文核验成功则返回结果，不重复执行。
- 若 v1 已经在独立 R004 父任务上开始，保留原实验 PR 与基线。先核实旧基线的 CURRENT 为 R004、其 R003 源码及证据与已审提交一致。用新任务提交的独立只读 worktree 作为这次显式下发的说明，把新任务 PR 与 SHA 写进正文。`$Parent`、`$Base` 仍为原实验实际父分支和基线。新任务说明不混入实验提交。无法确认关系时保留工作并列清差异，先做不依赖争议版本的离线自检，不发布到错误 PR。
- 实验开始后不得修改任务、评分口径、CURRENT 或默认解析路径。禁止强推、重置他人分支、清理旧工作区、改动 PaddleOCR-VL-ROCm 或另建无关仓库。旧版额度跟随 R004，不跟随分支。

## 2. 实验与提交

读 [任务书](R004/TASK.md)，执行 [首轮](R004/prompt.txt)，封存 P1 后执行 [追问](R004/followup.txt)。独立提交源码、测试和版本化参数，记录干净树的实际实测 SHA。按 [专用模板](R004/PR_BODY.md) 填写 `reports/r004/REVIEW.md`，同时生成结构化结果。不得在报告文件中手填自身 head 或同步校验块。

只暂存经逐项审查的明确文件。全部提交都要检查。禁止上传路径、凭据、私有原文、逐页预测、图片、轨迹、日志、模型、真实设备标识、标注、保留集与可还原私有数据的映射。不要把解压包、脚本或工作目录整体加入仓库。按 `scripts/pack_review.py` 允许的源码与报告路径组织文件。实测提交以后仅允许该轮报告变化。

在干净实验 worktree 根目录做本地检查。`$Package` 为用户交付包的绝对目录。若命令失败，修复原因并重新核验受影响部分。不得自动追加模型预算。

```powershell
python -B -X utf8 -m unittest discover -s tests -p 'test_*.py'
if ($LASTEXITCODE -ne 0) { Write-Warning 'Inspect, fix or disclose test failures and use a non-COMPLETE status for unresolved failures' }
python -B -X utf8 (Join-Path $Package 'check_report.py') --repo (Get-Location).Path
if ($LASTEXITCODE -ne 0) { throw 'Check the two committed reports' }
python -B -X utf8 -m scripts.submit_task --base $Base
if ($LASTEXITCODE -ne 0) { throw 'Local packaging failed' }
git diff --stat "$Base..HEAD"
git status --short
```

`check_report.py` 只核对结构及预算字段。逐条确认实际数字、未知值和脱敏。不能用自检代替实测。缺设备、缺证据或已知失败时，在确保可安全提交的前提下仍须报告 PARTIAL、BLOCKED 或 FAILED 和完整失败记录。记录测试失败，勿删测试或伪造成功。

## 3. 推送并建立实验 Draft PR

先检查 `gh api user --jq .login` 为 AIwork4me，`origin` 的 fetch 与 push 只指向目标仓库，不存在重写、额外推送目标或意外镜像。复核每一条待推送提交和本地审阅包。下面是堆叠发布步骤，父分支必须是实际任务分支。`scripts.submit_task --publish` 要求 main 等于实际 base，堆叠时只用上面的本地模式。

```powershell
$Repo = 'AIwork4me/HeuristicDoc'
$Branch = 'experiment/r004-xtx'
$Head = git rev-parse HEAD
if ($LASTEXITCODE -ne 0 -or (git branch --show-current) -ne $Branch) { throw 'Wrong branch' }
if (git status --porcelain) { throw 'Uncommitted work' }
$Remote = git ls-remote --heads origin "refs/heads/$Parent"
if ($LASTEXITCODE -ne 0 -or !$Remote -or ($Remote -split '\s+')[0] -ne $Base) { throw 'Check parent' }
git push --no-follow-tags --recurse-submodules=no origin "$($Head):refs/heads/$Branch"
if ($LASTEXITCODE -ne 0) { throw 'Push unverified' }
```

已存在的实验分支只允许已核实的本人同源 PR 快进，推送前比较远端旧 head 和本地祖先关系。推送后核实远端实验 head 等于 `$Head`。仅首次且不存在实验 PR 时创建下列 Draft。若已有 PR，跳过创建并复用。PR 目标或父分支发生变化时先核实，保留测量历史。

```powershell
gh pr create --repo $Repo --draft --base $Parent --head $Branch --title 'R004 | Document Simulator, rule experiments and 0.9B cost' --body-file reports/r004/REVIEW.md
```

## 4. 同步首帖与回读

首次和每次追加后都执行。仅有正文文件、评论或链接均不算交付完成。检查目标 PR 属于同一仓库、正确分支、正确 `$Base` 且处于开放 Draft 状态。以下命令中的 `$Pr` 必须是实验 PR 号。

```powershell
$Pr = [int](gh pr view $Branch --repo $Repo --json number --jq .number)
if ($LASTEXITCODE -ne 0 -or $Pr -le 3) { throw 'Check R004 experiment PR' }
python -B -X utf8 task/sync_pr_body.py --pr $Pr
if ($LASTEXITCODE -ne 0) { throw 'Check PR preflight and preserve manual edits' }
python -B -X utf8 task/sync_pr_body.py --pr $Pr --write --print-body
if ($LASTEXITCODE -ne 0) { throw 'PR body or SHA unverified' }
```

只有 `VERIFIED` 才能报告已同步。输出实验 PR 链接、核验后的 head、两句结果及可复制 Markdown 全文。列任务 PR 供追溯。若远端有未识别的手工修改，保留并核对内容，不自动覆盖。若发布失败，按 [审阅流程](REVIEW_LOOP.md) 标“未发布”并提供本地同版正文及阻塞原因。保持 Draft，等待用户转交审阅。
