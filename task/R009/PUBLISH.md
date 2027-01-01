# Windows 执行和交付

以下按仓库 AGENTS.md、task/README.md、task/REVIEW_LOOP.md 和实装同步器逐项核对。PowerShell 示例中的路径由 Windows Codex 解析为本机绝对路径，$Kit 是更新包根目录，$Audit 是私有新审计目录。所有外部命令检查 $LASTEXITCODE。非零先检查现场，查询状态后再决定能否续作。严禁推送其他仓库、修改主分支、改可见性、强推、推 tag、合并或创建重复 PR。

| 角色 | head → base | 要求 |
|---|---|---|
| 原 #13 | experiment/r008-xtx → docs/r008 | 只更新原实验的累计七节正文，继承 #12 |
| 新任务 | docs/r009 → experiment/r008-xtx | 只改 task/，直接父为实际修订 head |
| 新实验 | experiment/r009-xtx → docs/r009 | 一个 Draft PR 累计 A–E，每次首帖能单独审阅 |

## 1. 预检与 #13

```powershell
$Repo = 'AIwork4me/HeuristicDoc'
$env:GH_HOST = 'github.com'
$env:PYTHONUTF8 = '1'
$Base8 = 'b380300818cbc4510aa82aea187ae60d78fa517d'
$Reviewed = 'c9cd44f218aa3ac892f8c5f866c9622e67ad0460'
gh auth status --hostname github.com
gh api user --jq .login
gh api "repos/$Repo" --jq '[.full_name,.visibility,.fork,.default_branch]'
git remote get-url --all origin
git remote get-url --push --all origin
git status --short --branch
git worktree list
git fetch --no-tags origin
gh api "repos/$Repo/pulls/13" --jq '[.number,.user.login,.head.sha,.head.ref,.head.repo.full_name,.base.ref,.base.sha,.state,.draft]'
foreach ($Branch in @('docs/r009','experiment/r009-xtx')) {
  gh pr list --repo $Repo --state all --head $Branch --json number,url,state,isDraft,headRefOid,baseRefName
}
```

用户 AIwork4me、公开非 fork、远端原仓、正确草稿和祖先一致后执行。已有工作树不清理，不快进别人的改动。已有 R009 时先核对原父、版本、entry 和阶段锁。若 #13 此后变化不得悄悄重设 R009 基线。首次在原 experiment/r008-xtx 按包根 closeout 三文件返修。完成实测及报告提交后，在该工作树设 `$Tag='r008'`、`$Base=$Base8`、`$Dest=$Audit`，按第 4 节更新 #13。只对 #13 的最终修订导出。回读成功再执行以下操作。

```powershell
$Parent = (git rev-parse HEAD).Trim()
git merge-base --is-ancestor $Reviewed $Parent
if ($LASTEXITCODE -ne 0 -or $Parent -ceq $Reviewed) { throw 'Revised #13 required' }
$Readback = @(Get-ChildItem -LiteralPath $Audit -Filter "HeuristicDoc_R008_PR13_$($Parent.Substring(0,12))_*.md")
# 首次完整回执应唯一。恢复时以 entry 绑定的文件为准，不能选任意最新版
if ($Readback.Count -ne 1) { throw 'Reconcile receipts for this head' }
python -B -X utf8 "$Kit/closeout_gate.py" --repo . --parent $Parent --readback "$($Readback[0].FullName)"
if ($LASTEXITCODE -ne 0) { throw 'Reconcile #13 audit and readback' }
$Gate = Join-Path $Audit 'entry.json'
$GateSha = (Get-FileHash -LiteralPath $Gate -Algorithm SHA256).Hash.ToLowerInvariant()
$Mode = (Get-Content -Raw -Encoding UTF8 $Gate | ConvertFrom-Json).mode
```

## 2. 任务分支

从已核实的修订父提交开始。$Docs 与 $Exp 都为仓库外新的独立 worktree 路径。已有分支使用已核对工作树，切勿重复创建或把旧任务树当成新实验。安装只改本包声明的 task 文件，原索引按实际需要在 task 内显式更新三处阅读顺序。若旧 R009 已经有新工作，先比较，保留其内容，不可自动覆盖。只有本步允许派工方把 CURRENT 从 R008 更新到 R009。

```powershell
git worktree add -b docs/r009 $Docs $Parent
Set-Location -LiteralPath $Docs
$Opts = @('--repo',$Docs,'--parent',$Parent,'--gate',$Gate,'--gate-sha',$GateSha)
$Preview = @(python -B -X utf8 "$Kit/stage_task.py" @Opts)
if ($LASTEXITCODE -ne 0 -or $Preview[-1] -notmatch '^plan_sha256 ([0-9a-f]{64})$') { throw 'Review preview' }
$PlanDigest = $Matches[1]
$Preview
# 执行端自动核对范围后继续
python -B -X utf8 "$Kit/stage_task.py" @Opts --apply $PlanDigest
if ($LASTEXITCODE -ne 0) { throw 'Preserve existing work and inspect' }
git status --short --untracked-files=all
git add -- task/CURRENT task/R009.md task/R009
git diff --cached --check
git diff --cached --name-only
git commit -m 'Dispatch R009 C5 regional OCR after the R008 clock audit'
$Base9 = (git rev-parse HEAD).Trim()
git diff --name-only "$Parent..$Base9"
git push --no-follow-tags --recurse-submodules=no origin HEAD:refs/heads/docs/r009
$TaskBody = Join-Path $Audit 'dispatch.md'
$Template = Get-Content -LiteralPath "$Kit/TASK_PR.md" -Raw -Encoding utf8
$Body = $Template.Replace('@@PARENT@@',$Parent).Replace('@@MODE@@',$Mode).Replace('@@GATE@@',$GateSha)
if (Test-Path -LiteralPath $TaskBody) { throw 'Check prior task body' }
[System.IO.File]::WriteAllText($TaskBody,$Body,[System.Text.UTF8Encoding]::new($false))
gh pr create --repo $Repo --draft --head docs/r009 --base experiment/r008-xtx --title 'R009 | C5 regional OCR pilot and safety checks' --body-file $TaskBody
gh pr view docs/r009 --repo $Repo --json number,url,state,isDraft,headRefOid,baseRefName,baseRefOid,body
```

核实正文与三处绑定值、两个实际提交、草稿和目标分支。工作树变更只能位于 task/。不把包根、收据、用户文件或私有适配输入提交。任务提交后不再移动。若因旧 GitHub CLI 不支持 baseRefOid，使用 gh api 读取 base.sha。

## 3. 实验分支

首次运行 `git worktree add -b experiment/r009-xtx $Exp $Base9`。`Set-Location -LiteralPath $Exp`。核实任务树 SHA、AGENTS、CURRENT、entry 和冻结摘要后读取 task/R009/prompt.txt。

按阶段测试并先提交兼容仓库白名单的源码。仅从干净提交运行本次实际试验。每次报告以同一聚合对象生成 reports/r009/results.json、reports/r009/REVIEW.md。结果顶层必有 base_sha、measured_sha、status，按阶段另存版本、预算、证据摘要和全部失败。正文第一行以 “# R009 ” 开头，状态独占一行，含完整 base 和 measured，严格保留七个二级标题。替换所有占位，不允许自身报告 head 和手写提交校验段。每次实测后到该报告 head 只能改变本轮 reports 目录。没有真实模型权限时以真实执行的预检或合成审计代码为 measured，不可假装完成实机。

检查历史全部提交、隐私和文件大小，保持 Markdown 连同校验段不超过 60,000 UTF-16 单元。压缩重复日志、采用紧凑表，不删除分母、故障、关键数表、命令和反例。不能依赖评论、外链或本地 JSON 才能审阅。使用 `$Tag='r009'`、`$Base=$Base9`，最终 `$Dest=[Environment]::GetFolderPath('Desktop')`，若不可用选仓库外用户可写目录。每阶段使用第 4 节。避免在旧目录反复交替切分支。

## 4. 两张实验 PR 通用流程

每个报告检查点仅提交对应两份文件。重复执行前检查已有提交和本地审阅包。旧任务的报告也遵循相同校验器。不要运行 `submit_task --publish`，因其默认基线为 main。先按本地模式打包，推送指定实验分支，复用原草稿。

```powershell
$Branch = "experiment/$Tag-xtx"
$Target = "docs/$Tag"
if ((git branch --show-current).Trim() -cne $Branch) { throw 'Unexpected worktree' }
git add -- "reports/$Tag/REVIEW.md" "reports/$Tag/results.json"
git diff --cached --check
git commit -m "Report $Tag cumulative review checkpoint"
$Head = (git rev-parse HEAD).Trim()
$Remote = git ls-remote --heads origin "refs/heads/$Target"
if ($LASTEXITCODE -ne 0 -or !$Remote -or ($Remote -split '\s+')[0] -cne $Base) { throw 'Base changed' }
python -B -X utf8 -m scripts.submit_task --base $Base
if ($LASTEXITCODE -ne 0) { throw 'Inspect history and private archive' }
python -B -X utf8 -c "from task.sync_pr_body import render; import sys; t,b=render(999999999,sys.argv[1],sys.argv[2]); print(len(t.encode('utf-16-le'))//2)" $Head $Tag
if ($LASTEXITCODE -ne 0) { throw 'Check seven sections and SHA' }
git push --no-follow-tags --recurse-submodules=no origin "HEAD:refs/heads/$Branch"
gh pr list --repo $Repo --state all --head $Branch --json number,state,url,baseRefName,isDraft,headRefOid
```

仅当 r009 实验首次、远端确实没有该分支的 PR 时，运行 `gh pr create --repo $Repo --draft --head experiment/r009-xtx --base docs/r009 --title 'R009 | C5 regional OCR substitution on RX 7900 XTX' --body-file reports/r009/REVIEW.md`。绝不为 R008 再建 PR。超时、并发编辑或人工改动时先回读，不覆盖他人正文。

```powershell
$Info = gh pr view $Branch --repo $Repo --json number,url,state,isDraft,headRefOid,baseRefName,baseRefOid | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or !$Info.isDraft -or $Info.state -ne 'OPEN' -or $Info.headRefOid -cne $Head -or $Info.baseRefName -cne $Target -or $Info.baseRefOid -cne $Base) { throw 'Check experiment identity' }
$Pr = [int]$Info.number
if ($Tag -eq 'r008' -and $Pr -ne 13) { throw 'Check #13' }
python -B -X utf8 task/sync_pr_body.py --pr $Pr
if ($LASTEXITCODE -ne 0) { throw 'Preserve edits' }
# 只在 READY 时写，VERIFIED 时直接回读
python -B -X utf8 task/sync_pr_body.py --pr $Pr --write --print-body
if ($LASTEXITCODE -ne 0) { throw 'Inspect remote state before retrying' }
python -B -X utf8 task/sync_pr_body.py --pr $Pr --print-body
if ($LASTEXITCODE -ne 0) { throw 'Readback not verified' }
```

每次检查明确 VERIFIED。交接时、R009 终稿或提前停止时执行独立导出。示例中 $Parent 在 R009 表示已修订 #13 的 head。

```powershell
$Params = @('--round',$Tag,'--expect-base',$Base,'--expect-head',$Head,'--out-dir',$Dest)
if ($Tag -eq 'r009') { $Params += @('--parent',$Parent) }
python -B -X utf8 "$Kit/export_review.py" @Params
if ($LASTEXITCODE -ne 0) { throw 'Export unverified; do not submit stale Markdown' }
```

#13 的回读稿与 entry 原件留在私有目录，将脱敏的该份 Markdown 原样复制到桌面。R009 同时核验 #13 未漂移。只返回本次两份最新版、三条 URL、各自提交号、状态、决策和未完成项。若远端不可达，保留未发布提交及等价本地完整正文，声明缺少远端确认，不能用旧回执冒充本次。
