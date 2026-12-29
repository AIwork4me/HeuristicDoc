# Windows 执行与分支交接

## 当前任务的来源

本次派工为 **R003**，先核对 [PR #1 的审阅结论](R002/REVIEW.md)。允许核对、旁路观测、故障诊断与回放。禁止对正式样本调参、替换模型、改评分或自动合并。R004–R010 只作为后续方案。

审阅者下发的任务分支为 `docs/r002-r010-task-plan`。若 PR #1 仍开着，任务 PR 以同仓库 `experiment/r002-xtx` 为基线，保留所有 Windows 实测代码。如果 PR #1 已合并，改从已核准的 `main` 起步。整个任务变更仅限 `task/`。禁止直接把旧版启动包复制到项目根目录。任务包里的发布程序只负责文档，不能代替实验 PR。

## 执行前

1. 确认目标是 `AIwork4me/HeuristicDoc`，核对任务 PR 的 base、head、文件范围与交付回执。若任务已进入 main，使用 main，否则从已验证的任务提交创建 `experiment/r003-xtx`，保留原工作区。如果有同名分支或 PR，先核对是否为同一实验，确认后续做，禁止覆盖。
2. 仅以选定 commit 中 `task/CURRENT` 为准。记录该完整提交为 `$Base`。检查 `reports/r002/REVIEW.md` 与 `results.json` 是否仍对应 `d9cec807`。核对该提交与 PR #1 的关系。合并后若提交号因 squash 改变，对照 PR head 的源文件摘要，记录转换关系。R002 的服务参数、资源校验和 Git 适配必须保留。
3. 任务代码与大型本地制品分开。新 worktree 中通过显式路径访问已验证模型和只读证据。不要把 R002 全量输出复制进 Git。缺失硬件或本地数据不影响契约与单测工作。不要在主分支已变化时冒用旧基线。

## 交付路径

- **常规**。若任务已在 main 且等于 `$Base`，按 [README](README.md) 的常规命令检查、打包并发布。
- **任务 PR 未合并**。确认 `$Base` 是远端任务分支当前 head，R003 实验从这里分出。运行下列本地打包命令。提交工具的远端模式要求 main 等于基线，因此堆叠 PR 使用明确目标分支。不要禁用工具的检查，不用 `--publish` 绕过基线核对。

```powershell
python -m scripts.submit_task --base $Base
if ($LASTEXITCODE -ne 0) { throw 'Local evidence checks failed' }
git diff --stat "$Base..HEAD"
git status --short
```

核对每个待推送提交、清单和报告无私有内容。确认 origin 的 fetch 与 push 均为指定仓库，排除 URL 重写，确认身份为 AIwork4me。仅在 `experiment/r003-xtx` 干净工作树，且父分支未变化、远端没有冲突时执行下面的堆叠交付。若已有同源 Draft PR，核对后仅快进自己的实验分支，不重复创建。

```powershell
$Parent = 'docs/r002-r010-task-plan'
$Remote = git ls-remote --heads origin "refs/heads/$Parent"
if ($LASTEXITCODE -ne 0 -or !$Remote -or ($Remote -split '\s+')[0] -ne $Base) { throw 'Task parent changed' }
if ((git branch --show-current) -ne 'experiment/r003-xtx') { throw 'Wrong experiment branch' }
git push --no-follow-tags --recurse-submodules=no origin HEAD:refs/heads/experiment/r003-xtx
if ($LASTEXITCODE -ne 0) { throw 'Experiment push unverified' }
gh pr create --repo AIwork4me/HeuristicDoc --draft --base $Parent --head experiment/r003-xtx --title 'R003 | Replay and failure attribution on RX 7900 XTX' --body-file reports/r003/REVIEW.md
```

最终通过 GitHub 再读 PR 的 head SHA、base、Draft 状态与两个报告文件，确认和本地一致。若父分支更新或合并，保持原提交，重新核对目标并记录新旧基线的关系。不能为了让数字一致而重写实测 SHA。未核验成功不宣称已发布。

**两个交付路径都必须执行 [正文同步与回读](REVIEW_LOOP.md)**。按 [正文模板](PR_BODY.md) 提交报告。向用户指明用于复制的是实验 PR 正文。任务 PR 仅存放计划。审阅前保持 CURRENT 不变。
