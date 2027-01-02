# R011 发布、回读与桌面交付

## 1. 分支与目标

目标仓库只能是 `AIwork4me/HeuristicDoc`。不访问/提交其他项目，不合并，不改 `main`，不强推，
不改变可见性，不启动 R012，不发送社交媒体，不向外部仓库提 PR。

| 对象 | head → base | 标题/约束 |
|---|---|---|
| R010 已收尾实验 | `experiment/r010-xtx` PR #17 | 已回读，不再改 #17；R011 父版本为其实验 head |
| R011 任务 | `docs/r011 → experiment/r010-xtx` | `R011 | Heuristic Learning for Document Reading Order — Task Dispatch`；只改 `task/`，无实验结果 |
| R011 实验 | `experiment/r011-xtx → docs/r011` | `R011 | Learning to Read Without Reading — Heuristic Learning for Document Reading Order`；唯一累计实验 Draft PR |

已有分支/PR 先验证身份、父提交、内容和进度，合法则复用，不覆盖。

## 2. 开题与任务 PR 命令

```powershell
gh auth status --hostname github.com
gh api user --jq .login
gh api repos/AIwork4me/HeuristicDoc --jq '{full_name,default_branch,visibility}'
git remote get-url --all origin
git remote get-url --push --all origin
git fetch --no-tags origin
git worktree list
git status --short --branch
gh pr view 17 --repo AIwork4me/HeuristicDoc --json number,headRefOid,baseRefOid,headRefName,baseRefName,isDraft,state,body,url
```

任务分支只提交 task/，用逐文件 git add；`git diff --name-only "$Parent..$TaskBase"` 必须全部
位于 `task/`。推送后用 `gh pr create --draft`，正文用 `task/R011/PR_BODY.md`，标题精确。
创建后 `gh pr view docs/r011 --json ...` 回读 number/head/base/Draft/body；记录实际
`R011_BASE_SHA`。尚无 R011 分支时按此新建；若已有先审计。

## 3. 每阶段提交与首帖

1. 提交代码/测试；干净工作树记录实际 measured SHA（不是最后报告 commit）。
2. 从干净树执行对应阶段，封存私有原件与回执（runs/trials/per-sample 仓库外）。
3. 同源 aggregate 生成 `reports/r011/results.json` 和 `REVIEW.md`，自动检查七节、数值、
   分母、UNAVAILABLE/NULL/UNKNOWN、真实/合成标记和无泄漏。
4. 单独提交报告（measured→report 只改 reports/r011）；推送实验分支。
5. 使用 `python -B -X utf8 task/sync_pr_body.py --pr <实验PR>` 与 `--write`、再次只读验证；
   R011 同步器需向后兼容 R008–R011，不破坏旧行为。
6. `gh pr view` 实际回读 number/headRefName/baseRefName/headRefOid/baseRefOid/Draft/body，
   核验正文非空、七节完整、无截断、无旧稿、数字/哈希一致。

## 4. 七节正文与首屏

首帖保持：

1. `## 1. 版本与范围`
2. `## 2. 上轮意见处理`
3. `## 3. 配对结果`（A–P 子项、学习历史、至少 5 个实际修改或全部实际修改）
4. `## 4. 本轮验收`
5. `## 5. 复现与原始证据摘录`
6. `## 6. 失败与反例`
7. `## 7. 结论与下一步`

首屏直接回答：当前阶段/状态；是否真正观察到 HL；策略修改数（结构/参数/工程分列）；合成与
真实页面/评价数；初始/最佳/XY-Cut/V4 成绩；Zero-shot Sim2Real；真实反馈修改数；Fixed/
Lost/Regression Rate；是否优于 XY-Cut/达到 V4；真实原始替代证据等级；官方成绩/不可用原因；
最小世界模型需要/可删信息；源码/CPU 成本；最大失败和限制；当前决定（不写主审 ACCEPT）。

建议≤60,000 UTF-16 单位。紧凑表格优先，关键结论/分母/负结果/限制必须在正文；详细数据可
链接到固定 commit 的仓库文件，不能只给外链或附件。评论/单独 ZIP 不能承载唯一结论。

## 5. 证据、SHA 与同步器

正文明确区分 `base_sha, measured_sha, stage_commits, freeze_sha, report_head_sha,
input_manifest_sha256, results_sha256, review_sha256`；报告不得把自己最后的 report head
写成所有阶段 measured。`results.json` 顶层至少 `task,status,decision,flags,base_sha,
measured_sha,generated_utc,new_model_calls,...`，`base/measured` 为真实 40 位小写，measured
必须是 base 后代，measured 后至报告 commit 只能改 `reports/r011/`。

`sync_pr_body.py` 若扩展 R011：兼容 tag `r011`，验证七节、状态、SHA、祖先、报告路径、
敏感扫描、UTF-16 长度；不改变 R008/R009/R010 逻辑。完成后独立 `gh api/get` 回读，从远端
导出真实正文比对本地 REVIEW.md+同步校验段；保存 SHA-256、字节、UTF-16 长度、head/base。

## 6. 隐私、许可证与发布前扫描

公开前扫描并记录：私有绝对路径/用户名、真实图像或裁图、真实 GT/OCR 文本、真实文件名/
来源、逐样本 ID、凭据/ token、模型权重、未授权字体、外部无许可源码片段。仅合成页面与
已验证来源材料进入英文文档/演示；许可证/署名见 REFERENCES.md。若扫描或远端回读失败，保留
本地版本和错误，声明未完成，不用旧正文冒充最新。

## 7. 最终桌面与剪贴板

从 GitHub 远端重新导出：

- R010 最终完整 PR 正文（含提交校验段）→ Windows 桌面 `HeuristicDoc_R010_FINAL.md`
- R011 最新完整 PR 正文 → Windows 桌面 `HeuristicDoc_R011_LATEST.md`

R011 已远端核验正文完整写入 Windows 剪贴板，回读比较字符/字节长度、UTF-16 单位、SHA-256、
七节和首尾标记；R010 只需保留桌面最终稿。最终短复述列 R010/#17、R011 任务/实验 PR、最终
commit、合成迭代/真实反馈次数、XY-Cut/V4/HL 关键成绩、Zero-shot/Regression、三项最重要
发现、调用/预算/耗时、开源传播价值、剪贴板状态和未完成/需主审事项。不要求用户合并报告。
