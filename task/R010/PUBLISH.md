# R010 发布、回读与桌面交付

## 1. 分支和 PR（不得交换/重复）

| 对象 | head → base | 约束 |
|---|---|---|
| R009 原实验 PR | `experiment/r009-xtx → docs/r009` | PR #15；R009-REVISE-02 已更新，不重写 |
| R010 任务 PR | `docs/r010 → experiment/r009-xtx` | 只改 `task/`；首个任务 commit 是 R010_BASE_SHA；Draft |
| R010 实验 PR | `experiment/r010-xtx → docs/r010` | 唯一累计实验 Draft；七节首帖不断更新；不得另建第二个 |

实验基准是任务 Draft PR 的 head（R010_BASE_SHA），不是 main；任务 PR 的目标是 R009 最终实验分支。若分支/PR 已存在，先核对父提交、作者、标题、Draft 和内容，合法复用，不覆盖。不要改 main，不要合并，不强推，不推 tag，不访问其他仓库。目标仓库只能是 `AIwork4me/HeuristicDoc`。

## 2. 预检与新分支（真实路径示例）

```powershell
$Repo = 'AIwork4me/HeuristicDoc'
gh auth status --hostname github.com
gh api user --jq .login
gh api "repos/$Repo" --jq '[.full_name,.visibility,.fork,.default_branch]'
git remote get-url --all origin
git status --short --branch
gh pr list --repo $Repo --state all --limit 20 --json number,title,state,isDraft,headRefName,baseRefName,headRefOid,url
git fetch --no-tags origin
gh pr view 15 --repo $Repo --json headRefOid,baseRefName,state,isDraft,url
```

R009 最终 head 必须为真实 `6e83b3916c2e0071d2bd6ce94bc49fbfc3a3ed2a` 或经核对的后继；R010 任务 base 为 docs/r010 实际提交。所有写入命令检查 exit code；发现冲突保留现场。

任务文件提交后推送并创建/复用任务 Draft PR。创建前确认 `git diff --name-only base..HEAD` 全部为 `task/`：

```powershell
git diff --name-only "$Parent..$TaskBase"
git push --no-follow-tags --recurse-submodules=no origin HEAD:refs/heads/docs/r010
gh pr create --repo $Repo --draft --base experiment/r009-xtx --head docs/r010 --title 'R010 | Document Simulator task dispatch' --body-file <task-pr-body.md>
gh pr view docs/r010 --repo $Repo --json number,url,state,isDraft,headRefOid,baseRefName,baseRefOid,body
```

任务 PR 创建后从 docs/r010 HEAD 建 `experiment/r010-xtx`（新 worktree，仓库外目录），实验 PR base 必须是 docs/r010。实验 PR 标题：
`R010 | Real-World-Aligned Document Simulator and Heuristic Learning for Regional OCR`

## 3. 每阶段报告和 PR 首帖

每个阶段：
1. 只提交代码/测试；确认工作树干净；记录实际 measured SHA。
2. 从该干净提交运行真实实验；封存原始私有证据；保存测试回执。
3. 用同一 aggregate 生成 `reports/r010/results.json` 与 `reports/r010/REVIEW.md`；让七节标题、全部首屏问题、数据分母、失败、冻结摘要、版本和准确结果真实。
4. 单独提交报告（从 measured 到报告 head 只改变 `reports/r010/` 文件）。
5. 推送实验分支；使用 `task/sync_pr_body.py --pr $Pr` 和 `--write`；再次回读 `VERIFIED`。
6. 若阶段报告只是中间快照，更新同一实验 PR 首帖并继续；不新建实验 PR。

同步前检查正文长度、七节、状态、base/measured、报告与 aggregate 一致、没有私有内容；正文过长时优先压缩重复描述而不是删结果/分母/反例。`results.json` 与 `REVIEW.md` 不应硬编码最终数值；每个检查点有真实历史版本。

## 4. 兼容 R010 的独立导出/验证

旧 `export_review.py` 只支持 R008/R009。必须为 R010 实现独立导出/验证器（可放任务支持脚本或任务目录外只读验证器），不得破坏 R008/R009 行为。验证器从 GitHub CLI 实际读取 PR 正文并核对：
- PR 号、仓库、作者、Draft、OPEN、head/base 分支与真实 HEAD；
- 任务父提交、实验 base、measured SHA；
- 本地和远端 `REVIEW.md` / `results.json` 字节/sha 摘要；
- PR 正文与 REVIEW.md 加同步块一致；
- results.json/REVIEW.md SHA-256 与头块一致；
- 正文 UTF-16 长度不超过 60,000；
- 任务分支仅 task/、实验报告范围、无私有路径/真实文本/秘密。

同步块由 `task/sync_pr_body.py` 自动追加；执行端不得手工伪造 head/哈希。若回读失败，保留本地同版 Markdown、提交、错误和未完成声明，不得用旧正文。

## 5. 最终桌面与剪贴板

最终只使用远端回读验证成功的正文：
- Windows 桌面 `HeuristicDoc_R009_FINAL.md`：R009-REVISE-02 最新完整 PR 首帖（含同步块，来自实际回读）。
- Windows 桌面 `HeuristicDoc_R010_LATEST.md`：R010 最终完整 PR 首帖（含同步块，来自实际回读）。
- R010 完整 Markdown 用 PowerShell `Set-Clipboard` 或等效方式写入剪贴板；回读剪贴板，比较字符/字节长度和 SHA-256，确认未截断。可读回并确认首尾标记、七节与提交校验。

最终返回：R009 收尾状态；A–D 各阶段；三个最重要技术发现；Simulator 字形/渲染合格率；Oracle 1/2 成绩；G0→G* 分布距离；Agent 反馈修订次数；提前避免的无效模型计算；保留原正确接管；相对原 RM 成本变化；相对原 PaddleOCR-VL 正收益证据；全部测试计数；新增模型调用数（必须为 0）；三个 PR 链接；最新 commit；回读/剪贴板状态；下一轮唯一优先建议。不得声称 RX 7900 XTX/NPU 实机加速或 PaddleOCR-VL 官方成绩；不合并，不启动 R011。
