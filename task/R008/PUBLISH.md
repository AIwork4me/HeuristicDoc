# Windows 发布协议 · 一张派工草稿、一张累计实验草稿

本次用户指定在 AIwork4me/HeuristicDoc 公开更新任务并执行 R008。只快进自己的分支。不要改默认分支、PR #9、#10、#11、权限或发布历史。保留人工正文。实际 checkout 的命令签名、文件白名单和同步器须先核实。下例每条命令检查 `$LASTEXITCODE`，非零先停当前依赖项，避免继续写入。

## 1. 核对目标

```powershell
$Repo = 'AIwork4me/HeuristicDoc'
$Parent = '08ec30d11a57fdc01c79c91794dda260222a9b8b'
$env:GH_HOST = 'github.com'
$env:PYTHONUTF8 = '1'
gh auth status --hostname github.com
gh api user --jq .login
gh api "repos/$Repo" --jq '[.full_name,.visibility,.fork,.default_branch]'
git remote get-url --all origin
git remote get-url --push --all origin
git status --short --branch
git fetch --no-tags origin
gh api "repos/$Repo/pulls/11" --jq '[.head.sha,.head.ref,.head.repo.full_name,.base.ref,.state,.draft]'
gh api "repos/$Repo/pulls/9" --jq '[.head.sha,.base.ref,.state,.draft]'
gh pr list --repo $Repo --state all --head docs/r008 --json number,url,state,isDraft,headRefOid,baseRefName
gh pr list --repo $Repo --state all --head experiment/r008-xtx --json number,url,state,isDraft,headRefOid,baseRefName
git worktree list
```

核实登录为 AIwork4me，目标公开、非 fork，remote 拉取和推送同指目标，不存在意外重写。核实 #11 head、基线、#9 补证和当前仓库分支。身份不符先查证，不要覆盖别人或把任务改到 main。已有任务检查 task-only 历史和每个文件，已完成阶段先验锁。若远端 #11 已变化，保留旧 SHA 和新差异并核查祖先，仅在可验证承接且不会混入其他变更的情况下继续独立本地分析，不悄悄改父版本。已有无关修改使用新 worktree。

## 2. 派工 PR

仅首次创建。`$Docs`、`$Exp` 为仓库外独立新 worktree 路径，`$Kit` 为解压目录。若分支已存在则切换到已核对的工作树复用。安装工具只改包内列出的任务文件，核对旧 R008 为历史候选。允许按既有文档结构精简更新 task/README.md、HANDOFF.md、ROADMAP.md 当前入口，保留旧任务记录。不要在旧任务、旧实验或主分支运行安装写入。

```powershell
git worktree add -b docs/r008 $Docs $Parent
Set-Location -LiteralPath $Docs
$Preview = python -B -X utf8 "$Kit/stage_task.py" --repo "$Docs" --parent $Parent
if ($LASTEXITCODE -ne 0) { throw 'Check parent and worktree' }
$Preview
if ($Preview[-1] -notmatch '^plan_sha256 ([0-9a-f]{64})$') { throw 'Check preview' }
$PlanDigest = $Matches[1]
# Codex 核对清单范围，自动继续，无需再次询问
python -B -X utf8 "$Kit/stage_task.py" --repo "$Docs" --parent $Parent --apply $PlanDigest
if ($LASTEXITCODE -ne 0) { throw 'Check task changes' }
git status --short --untracked-files=all
git add -- task/CURRENT task/R008.md task/R008
# 如有经审阅的三个索引变更，仅显式追加实际修改的文件
git diff --cached --name-only
git diff --cached --check
git commit -m 'Dispatch R008 offline crop and request opportunity study'
$Base = (git rev-parse HEAD).Trim()
git diff --name-only "$Parent..$Base"
git push --no-follow-tags --recurse-submodules=no origin HEAD:refs/heads/docs/r008
gh pr create --repo $Repo --draft --head docs/r008 --base experiment/r007-xtx --title 'R008 | Offline study plan for regional OCR substitution' --body-file "$Kit/TASK_PR.md"
gh pr view docs/r008 --repo $Repo --json number,state,isDraft,headRefOid,baseRefOid,baseRefName,body,url
```

任务 PR 只改 task/，首帖注明“派工记录，无运行结果”。检查旧 AGENTS 和实际白名单。确认任务 head=$Base、base=$Parent、正文与源文件一致。任务头锁定后不再移动。不得把包根工具、临时工作树或来源文件推送。用户已授权新任务，CURRENT 只在本步骤从 R007 更新为 R008。

## 3. 实验代码、测量和报告

从已核对任务头执行 `git worktree add -b experiment/r008-xtx $Exp $Base`，切换到 `$Exp`。提交审核过的 scripts/r008 下源码与 tests 下测试，仅在干净提交运行各阶段。每次报告保留相应代码 SHA、成本和封存证据。每次运行前确认 task/CURRENT 仍 R008。按仓库声明的 Python 版本执行。真图和原响应只在本地受控处理。严禁将输入路径、文件名或原内容放进提示词，日志脱敏后才供执行端查阅。先代码再证据，最新实测代码和报告之间只允许 reports/r008/ 变化。没有模型预算，输入阻塞时也可提交预检实现、只读运行失败记录和七节阻塞报告。

同一来源生成 `reports/r008/results.json` 与 `reports/r008/REVIEW.md`。JSON 顶层 base_sha、measured_sha、status 必须符合原同步器，另存版本、预算、checks、counts、views、timings、选择锁与复核决定、各阶段 UTC 和证据摘要、已知缺陷。正文按 [七节模板](PR_BODY.md)，首行 `# R008 ` 开头，状态单独成行。包含完整 base、measured SHA，不写未生成的自身 head，不手填“提交校验”。不要留占位符或空节。上限 60,000 个 UTF-16 单元含校验。缺失以 null 和原因表示，禁止外链代替结果。控制重复和冗长日志，不删除核心表和失败分母。

每次 A、C、D 或提前停止复用同一实验 PR，B 可合入 C。审核所有提交和报告脱敏，只有可复算的脱敏聚合与代码可以推送。禁止 git add .、提交私有证据或上传本地审核 ZIP。命令在实验 worktree 运行，`$Base` 从固定任务记录恢复，不能用 HEAD 临时代替。

```powershell
git add -- reports/r008/REVIEW.md reports/r008/results.json
git diff --cached --check
git commit -m 'Report R008 offline findings and review checkpoint'
$Head = (git rev-parse HEAD).Trim()
$Obj = Get-Content -Raw -Encoding utf8 reports/r008/results.json | ConvertFrom-Json
$Remote = git ls-remote --heads origin refs/heads/docs/r008
if ($LASTEXITCODE -ne 0 -or !$Remote -or ($Remote -split '\s+')[0] -cne $Base -or $Obj.base_sha -cne $Base) { throw 'Check fixed task SHA' }
git diff --name-only "$($Obj.measured_sha)..$Head"
python -B -X utf8 -m scripts.submit_task --base $Base
if ($LASTEXITCODE -ne 0) { throw 'Inspect local review archive' }
python -B -X utf8 -c "from task.sync_pr_body import render; import sys; text,base=render(999999999,sys.argv[1],'r008'); print(len(text.encode('utf-16-le'))//2)" $Head
if ($LASTEXITCODE -ne 0) { throw 'Inspect report' }
git push --no-follow-tags --recurse-submodules=no origin HEAD:refs/heads/experiment/r008-xtx
```

`render` 中的临时编号只做本地长度检查。堆叠 PR 禁用 `submit_task --publish`，该路径按 main 设计。**先查所有状态的同分支 PR。仅首次创建**才运行以下命令。超时先核对远端，不能重复创建。

```powershell
gh pr create --repo $Repo --draft --base docs/r008 --head experiment/r008-xtx --title 'R008 | Which OCR request should a small specialist handle first?' --body-file reports/r008/REVIEW.md
```

## 4. 必须同步首帖并回读

```powershell
$Info = gh pr view experiment/r008-xtx --repo $Repo --json number,url,state,isDraft,headRefOid,baseRefName,baseRefOid | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or !$Info -or !$Info.isDraft -or $Info.state -ne 'OPEN' -or $Info.headRefOid -cne $Head -or $Info.baseRefName -cne 'docs/r008' -or $Info.baseRefOid -cne $Base) { throw 'Check experiment identity' }
$Pr = [int]$Info.number
python -B -X utf8 task/sync_pr_body.py --pr $Pr
if ($LASTEXITCODE -ne 0) { throw 'Preserve remote edits' }
# READY 才写入，已 VERIFIED 则跳过写入。首次正文等于 REVIEW.md 原文。
python -B -X utf8 task/sync_pr_body.py --pr $Pr --write --print-body
if ($LASTEXITCODE -ne 0) { throw 'Re-read remote state before retrying' }
python -B -X utf8 task/sync_pr_body.py --pr $Pr --print-body
if ($LASTEXITCODE -ne 0) { throw 'Remote readback failed' }
# 最终 D 或停止时执行
$Dest = [Environment]::GetFolderPath('Desktop')
python -B -X utf8 "$Kit/export_review.py" --expect-base $Base --expect-head $Head --out-dir "$Dest"
if ($LASTEXITCODE -ne 0) { throw 'Inspect readback and export separately' }
```

若 gh 不支持 baseRefOid，改用 gh api "repos/$Repo/pulls/$Pr" 读取 base.sha 及其他同一组字段复核。READY 不能作回执。检查同步程序最后独立回读为 VERIFIED，提交号、正文、两个摘要、Git 文件均同版。旧正文有人改动时查差异，保留人工内容，不绕过安全检查。C 锁已提交后如远端故障，可继续 D，按实际时间说明本地锁和补发时间。网络不通保持本地提交，不伪造回执。

导出器只读检查真实 PR 号、作者、父链、结果状态、文件与两次首帖读取，输出带 UTC 和 head 前缀的最新 .md。首帖同步成功但导出失败，先单独重试导出。若接口持续不可达，保留同版完整本地正文和缺失项并明确未核实。Windows 桌面未知时用用户可写的仓库外目录。只给用户本次真实文件、两张 PR URL、head、决策、零模型说明与阻塞，不附旧稿。
