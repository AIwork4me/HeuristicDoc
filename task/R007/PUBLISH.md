# R006 收尾至 R007-D · Windows 提交、回读与续作

只在用户下发本包后操作 [AIwork4me/HeuristicDoc](https://github.com/AIwork4me/HeuristicDoc)。按实仓 `AGENTS.md`、`task/REVIEW_LOOP.md` 与工具源码复核以下命令。R006 与 R007 分开送审。R007 的 A、B、C、D 共用一个编号、一条实验分支、一张实验 Draft PR，同一首帖逐次替换为截至本阶段的**完整累计报告**。每次可复制首帖单独审阅。不得把关键指标放在评论、附件或另一个 PR 里要求主审自行拼接。

## 1. 先辨认远端与正在进行的工作

在 Windows PowerShell 的仓库根运行。检查每条外部命令的退出码，失败时先定位，不能拿上一条命令的输出继续。使用独立干净 worktree，保留用户未提交修改。私有凭据、日志、真实页图、教师输出、GT、逐页标识、模型权重和数据集永不入库，也不写进 PR。PowerShell 与 WSL 命令分开保存。

```powershell
$Repo = 'AIwork4me/HeuristicDoc'
$env:GH_HOST = 'github.com'
$env:PYTHONUTF8 = '1'
gh auth status --hostname github.com
gh api user --jq .login
gh api "repos/$Repo" --jq '[.full_name,.visibility,.fork,.default_branch]'
git remote get-url --all origin
git remote get-url --push --all origin
git status --short --branch
git fetch --no-tags origin
gh api "repos/$Repo/pulls/9" --jq '[.number,.state,.draft,.user.login,.base.repo.full_name,.base.ref,.base.sha,.head.repo.full_name,.head.ref,.head.sha,.html_url]'
gh pr list --repo $Repo --state all --head docs/r007 --json number,url,state,isDraft,headRefName,headRefOid,baseRefName
gh pr list --repo $Repo --state all --head experiment/r007-xtx --json number,url,state,isDraft,headRefName,headRefOid,baseRefName
```

确认登录者为 AIwork4me，仓库公开、非 fork，拉取、推送和 PR 两侧均指向同一目标，无意外 URL 改写。本节 $Repo 为仓库名称，$Worktree 为本地路径，勿混用。每次发布前再次核对 base 分支、head、草稿状态、作者、旧正文和远端分支，无重复 PR 或他人未整合变更。分支已存在时先核对远端与本地祖先链、阶段回执和已有 PR，按最新可证状态续作。禁止强推、合并、改写历史、重新命名规避冲突、自动覆盖人工正文。任一不一致先保留工作、审计差异和恢复条件。

## 2. 三个交付点

| 对象 | head → base | 要交的内容 |
|---|---|---|
| 原实验 [PR #9](https://github.com/AIwork4me/HeuristicDoc/pull/9) | `experiment/r006-xtx` → `docs/r006` | 先返修 R006，同号首帖更新。受审 head 为 `4ea6125939d3ce88ddaee904b89665130731afc0`，受审 base 为 `8609dc19ffd8616f084c127857990f4d0de7efc3`，初审 measured 为 `7e687baa68f38c3fd8063666eb4814b1b07d870a`。若已有返修则核证，不重复发布更早版本 |
| R007 任务 Draft | `docs/r007` → `experiment/r006-xtx` | 只改 `task/`。列上次审阅、授权、父 SHA、阶段、退出条件、提交范围，首屏写“派工记录，无实测成绩”。无需执行实验正文同步脚本 |
| R007 实验 Draft | `experiment/r007-xtx` → `docs/r007` | 从任务 head 分出。每个阶段的代码、测试、脱敏证据和七节报告。不得切到其他基线或为阶段各开 PR |

1. **先在 R006 分支完成 #9。** 此时 `task/CURRENT` 仍为 `R006`，报告在 `reports/r006/`。保留原始实测 SHA 和所有历史事故。仅补报告时保留原 measured；新增离线审计代码须先提交、干净运行受影响的离线核验，再把新审核提交记入顶层 measured，原采集、裁判与审计版本分列。按第 3–4 节推送、同步并回读 #9。修订标题时仅改标题，保留首帖同步器管理正文。需要补证的研究状态据审阅单写 PARTIAL，不能代签 ACCEPT。
2. **再派工。** 以 #9 已核实最新 head 为直接父，核对同步回执和实际分支头。按包入口在独立 `docs/r007` 分支导入任务，只有这次用户授权的任务提交把 `task/CURRENT` 写为单行 `R007`。核查 `git diff --name-only "$Parent..HEAD"` 全部属于 `task/`，其中 `$Parent` 是最新 R006 实验 head。只推送该任务分支。首次才执行下例，`$TaskBody` 指向仓库外已检查的任务说明 UTF-8 文件。任务 PR 号由 GitHub 返回。

   ```powershell
   git push --no-follow-tags --recurse-submodules=no origin HEAD:refs/heads/docs/r007
   if ($LASTEXITCODE -ne 0) { throw 'Check remote task head before retry' }
   gh pr create --repo $Repo --draft --base experiment/r006-xtx --head docs/r007 --title 'R007 | Layout substitution plan and R006 review' --body-file "$TaskBody"
   if ($LASTEXITCODE -ne 0) { throw 'Inspect existing task PR before retry' }
   gh pr view docs/r007 --repo $Repo --json number,url,state,isDraft,headRefOid,baseRefName,baseRefOid,body
   ```

   将远端正文按 LF、去尾空白与任务说明比对，并核实 base/head。任务 head 的完整 SHA 是 R007 全程固定的 `base_sha`。实验分支创建后不要再推进任务分支。R006 若后来更新，须核对承接关系，不能把已有实测结果重标到新基线。
3. **阶段报告。** 先提交阶段实现和测试，再从干净提交实测。每个里程碑以及提前停止时，同步 Git 上这一张实验 PR。A 完成或受阻时首次创建。每次汇总只揭示该阶段允许公开的结果，未到揭盲时间的内容分开封存。前面阶段的表、分母、异常、证据和 SHA 持续保留。后续阶段提交新代码后用该阶段最后真实执行的干净提交更新顶层 `measured_sha`。不得重新采集先前阶段来凑同一 SHA。D 若有多段实测，逐段保留自己的代码 SHA、任务配置与输入锁摘要。每次报告提交后的 head 由同步器生成。
4. **状态与续作。** `results.json` 顶层固定 `base_sha`、`measured_sha`、`status`。另存阶段、前序回读 head、各阶段实测 SHA、输入/输出摘要、预算、受阻原因、恢复点和独立假设结论。未到预定终点使用 PARTIAL，有明确外部依赖用 BLOCKED，运行失败用 FAILED。完成协议才用 COMPLETE。协议预设的否证停止须明示后续阶段未执行与依据。交接失败单列，不能冒充实验失败或已交付。不因重复运行提示词重置任何台账。

## 3. 预检与推送

只供实验分支。在根目录使用和本轮环境一致的 Python。以 `$Tag='r006'` 配 `$ParentBranch='docs/r006'` 或以 `$Tag='r007'` 配 `$ParentBranch='docs/r007'`。下例从已提交 JSON 读取 `$Base`，还须比对保存的任务 head，切勿自动改写。每次送审在 `measured_sha..HEAD` 内只允许 `reports/<tag>/`。SHA 使用小写完整 40 位，base 是 measured 的祖先或自身，measured 是报告 head 的祖先。不能把当前报告 head 写入待提交的报告。

```powershell
$Tag = (Get-Content -LiteralPath task/CURRENT -Raw).Trim().ToLowerInvariant()
if ($Tag -notin @('r006','r007')) { throw 'Unexpected task' }
$Branch = "experiment/${Tag}-xtx"
$ParentBranch = "docs/$Tag"
$ActualBranch = git branch --show-current
if ($LASTEXITCODE -ne 0 -or $ActualBranch -ne $Branch) { throw 'Wrong experiment branch' }
$Dirty = git status --porcelain
if ($LASTEXITCODE -ne 0 -or $Dirty) { throw 'Use a clean committed tree' }
$Head = git rev-parse HEAD
if ($LASTEXITCODE -ne 0) { throw 'Cannot read head' }
$Obj = Get-Content -LiteralPath "reports/$Tag/results.json" -Raw -Encoding UTF8 | ConvertFrom-Json
$Base = $Obj.base_sha
$Remote = git ls-remote --heads origin "refs/heads/$ParentBranch"
if ($LASTEXITCODE -ne 0 -or !$Remote -or ($Remote -split '\s+')[0] -cne $Base) { throw 'Reconcile parent' }
python -X utf8 -B -m scripts.submit_task --base $Base
if ($LASTEXITCODE -ne 0) { throw 'Local packaging failed' }
git diff --stat "$Base..HEAD"
if ($LASTEXITCODE -ne 0) { throw 'Review local diff' }
# 已核实实仓提供同签名的 render 时，离线校验正文。占位编号不用于联网
python -X utf8 -B -c "from task.sync_pr_body import render; import sys; text,base=render(999999999,sys.argv[1],sys.argv[2]); print('render ok',len(text.encode('utf-16-le'))//2)" $Head $Tag
if ($LASTEXITCODE -ne 0) { throw 'Review Markdown structure' }
```

本地打包检查整个提交历史与文件白名单。公开报告优先只用 `reports/<tag>/results.json` 和 `REVIEW.md`，其余原始制品及本地审阅 ZIP 不推送。先检查实际打包工具与同步脚本。如本地版本提供 `render(number, rev, tag)`，可在发布前离线调用校验七节结构，首次未知编号只作长度预检，发布后仍用真实 PR 号。审核所有将推送的提交、命令输出和摘要无敏感值。堆叠 PR 不用指向 main 的 `scripts.submit_task --publish`。

已确认目标、工作树和远端头没有变动后，使用明确分支快进。新建前确认远端没有同分支或同轮 PR。下一段中创建命令**只适用于首次 R007 实验**，#9 和后续更新均跳过创建。

```powershell
git push --no-follow-tags --recurse-submodules=no origin "HEAD:refs/heads/$Branch"
if ($LASTEXITCODE -ne 0) { throw 'Read remote head before retry' }
if ($Tag -eq 'r007') {
    $Previous = gh pr list --repo $Repo --state all --head $Branch --json number --jq 'length'
    if ($LASTEXITCODE -ne 0 -or $Previous -notmatch '^[0-9]+$') { throw 'Cannot confirm existing PRs' }
    if ([int]$Previous -eq 0) {
        gh pr create --repo $Repo --draft --base docs/r007 --head experiment/r007-xtx --title 'R007 | Independent page layout on RX 7900 XTX' --body-file reports/r007/REVIEW.md
        if ($LASTEXITCODE -ne 0) { throw 'Re-read PR list before retry' }
    }
}
```

## 4. 每次推送后同步正文并回读

第一次开 PR 的 body 必须是本次提交的 REVIEW.md 原文。续作的旧正文应为同步器上次写入的完整文本。核对 base 分支名和固定任务 SHA，作者、双方仓库、状态与 head 由同步器复核。每次开新 shell 重设本节依赖的变量。若本机 gh 版本无 baseRefOid，可用 gh api 读取 pulls/<编号> 中的 base.sha 等效核对，不放宽校验。

```powershell
$Info = gh pr view $Branch --repo $Repo --json number,url,state,isDraft,headRefOid,baseRefName,baseRefOid | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or !$Info -or !$Info.isDraft -or $Info.state -ne 'OPEN' -or $Info.headRefOid -cne $Head -or $Info.baseRefName -cne $ParentBranch -or $Info.baseRefOid -cne $Base) { throw 'Reconcile remote PR' }
$Pr = [int]$Info.number
if ($Pr -le 1 -or ($Tag -eq 'r006' -and $Pr -ne 9)) { throw 'Invalid experiment PR' }
python -X utf8 -B task/sync_pr_body.py --pr $Pr
if ($LASTEXITCODE -ne 0) { throw 'Inspect preflight and preserve human edits' }
python -X utf8 -B task/sync_pr_body.py --pr $Pr --write --print-body
if ($LASTEXITCODE -ne 0) { throw 'Body delivery unverified' }
python -X utf8 -B task/sync_pr_body.py --pr $Pr --print-body
if ($LASTEXITCODE -ne 0) { throw 'Re-read failed' }
```

预检 READY 仅说明可以同步，末两次要求 **VERIFIED**。再读远端 PR，确认末尾校验区的 base、measured、head 与远端文件对应。results.json 按 Git 原始字节计算 SHA-256。REVIEW.md 用 UTF-8 去 BOM、CRLF 转 LF、右去空白再求 SHA-256。归档每次 UTC、PR URL、远端 SHA、校验摘要及脚本输出于仓库外。没有回读证据不标成功。正文发生变化时比较差异，保留人工内容，不能直接拿 `gh pr edit --body` 覆盖或绕过同步器。

超时先读状态和 head 再决定是否重试，已发布的同版本不重复创建或重跑。GitHub 不可用时保留本地完整 Markdown 和待送审提交，标明未发布及具体阻塞；继续协议允许的独立工作。交给用户 #9、任务 PR、R007 实验 PR 的真实链接和各自回读结果，附两张**实验**首帖的完整可复制 Markdown 或本地同版文件。停止时写明最后有效阶段、剩余预算、下个合法动作，不合并，不切到 R008。


## 5. 累计更新约定

A、B、C、D0、D1 或提前停止均有独立回执。每阶段只推已审查的完整提交组，始终保留旧阶段记录。推荐在 results.json 增加 stages 数组，每项含 id、state、measured_sha、input_digest、policy_digest、evidence_digest、command_exits、started_utc、ended_utc、counts、metrics、costs、failures、limitations、next_action。仅存聚合。阶段实测后生成报告不引用本次未生成的提交号。PR 历史、正文校验段和本机只读回执共同追踪真实 head。中间已完成的结论不能被最后一轮的零样本掩盖。

若接近 60,000 个 UTF-16 单元，合并重复环境描述和等值版本，缩短真实日志为可复核关键行。不能删指标、失败分母或结论边界，不用外链替代结果。若本轮原始材料或平台限制导致不能完整发布，在本机保留完整脱敏 Markdown，明确标记未验证与差额，不宣称已送达。
