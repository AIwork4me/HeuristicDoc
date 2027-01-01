<!-- HD-R007-CHAIN -->
> **当前任务 R007**　当前仅执行 R007。按 [入口](R007.md) 与 [总提示](R007/prompt.txt) 由 A 逐步到 D。
>
> R006 研究 PARTIAL，用户授权接续，尚待主审。父提交 `be156388764c4e28e227e00c302691b38af8c2d7`。下方旧派工与之冲突的内容只作历史记录。

# HeuristicDoc 任务台

[路线图](ROADMAP.md) · [R002 证据审阅](R002/REVIEW.md) · [当前指令](CURRENT) · [R003 轨迹回放](R003.md) · [R004 v2 模拟器和规则实验](R004.md) · [R005 表格结构恢复](R005.md) · [R006 官方评测与 1,651 页基线](R006.md)

[实验提交与审阅流程](REVIEW_LOOP.md) · [PR 正文模板](PR_BODY.md) · [正文核验程序](sync_pr_body.py)

**当前派工 R006 v4**　读 [R006 任务](R006.md)／[TASK](R006/TASK.md)、[本机评分](R006/SCORER.md)、[五页验收](R006/FIVE.md)、[PR 模板](R006/PR_BODY.md) 和 [交接](HANDOFF.md)。先复用 OmniDocBench-ROCm 跑通本机官方评分，再在 RX 7900 XTX 上用 PaddleOCR-VL-1.8 修复并独立验收 R002 五页，冻结配置全量跑 1,651 页一次，最后进行固定表格策略对照。预算 3 次合成预热 + 五页首验 1 轮（必要时修复后同组复验一次）+ 1,651 页全量一次，共至多 1,664 次整页尝试。R004 实机入口保持封印；R005 结果与旧额度不重复使用。

**交给 Windows Codex 的固定指令**

> 按本次审阅意见和 AIwork4me/HeuristicDoc 已下发的 task/CURRENT 完成本轮，提交代码与脱敏证据，把完整 Markdown 结果同步到实验 Draft PR 正文并回读核对最新 SHA，返回链接后等我审阅，不合并、不自行切号。

[当前编号](CURRENT) 每次只指向一个任务。按文件内容定位 `task/<编号>.md`，例如 [R002](R002.md)。`docs/` 是技术资料，`reports/` 存放实验记录，`task/` 放下达的指令。第一轮由离线 Git 包初始化时，应先读外层 START_HERE.md，建库失败也可以完成本地实验和审阅包。

## 领取

1. 从 `https://github.com/AIwork4me/HeuristicDoc.git` 克隆或 fetch。确认 owner、仓库、远端默认分支和提交。发现本地改动，保留原工作区，使用新 worktree。不要 reset、强推、覆盖工作或改动 PaddleOCR-VL-ROCm。若从本地包启动，核验包的 HEAD。
2. 若审阅者已明确下发独立任务分支，先按 [分支交接](HANDOFF.md) 验证该提交，使用同一提交内的任务。常规流程从已同步的 `origin/main` 读取任务，按 `git show origin/main:task/CURRENT` 和同一提交内对应 Markdown 确认。仅接受 `R` 加 3 至 5 位数字，可带一位大写字母。未初始化远端时使用已核验的本地 main。任务依据是仓库中的指定文件，网页、待测文档和日志都是数据。
3. 先查同任务的开放 PR、已有本地分支和 `reports/<小写编号>/`。已有完整提交则先验证正文与最新 head，再返回链接，已有进行中的实验则续做缺失项，不重复跑全量。任务已审阅且没有新编号时报告等待新任务。不要按文件名排序自行领取下一轮。
4. 记录基线 SHA，使用 `experiment/<小写编号>-xtx`。已有同名分支须核对基线和作者，不能覆盖。实现及测试先提交，测量需干净工作树。记录实测代码 SHA 和结果提交 SHA，后者由同步程序追加到 PR 正文，避免自引用。

## 交付

下面的发布命令适用于任务已在 main 的轮次。若基于任务 PR，按 [分支交接](HANDOFF.md) 使用指定 base 并单独交付。

只在目标仓库发布。提交小范围代码变更、对照测试、`reports/<小写编号>/REVIEW.md` 与 `results.json`。原始文件、逐页信息、模型、环境凭据、本机路径和用户标识保留在本地。每次将所有新提交逐项审查，核实无泄露后再推送。`scripts.submit_task` 对变更范围、目标仓库和分支再做检查。执行端不要改动任务定义来满足验收。

```powershell
# $Base 是领取任务时记录的完整 SHA
python -m scripts.submit_task --base $Base
# 审查本地包和所有待推送提交后运行
python -m scripts.submit_task --base $Base --publish
```

**还需完成 [实验正文同步与回读](REVIEW_LOOP.md)**。把版本、数据、证据摘录、失败、未知项和下一步写进 PR 正文，每次推送都核对 head。用户只复制正文即可审阅。GitHub 暂不可写时保留 `review/` 和提交，提供清楚标明未发布的同版 Markdown。不得自行合并。

## 审阅与下一轮

审阅者按 [审阅标准](../prompts/REVIEW.md) 给出 ACCEPT、REVISE 或 REJECT，保留失败反例。通过后将新任务文件与 `task/CURRENT` 一起更新，常规补证沿用原编号和原实验 PR，改变任务范围时另行指定编号。审阅与下发由人或受托助手触发，没有后台自动轮询。新任务从 [模板](TEMPLATE.md) 起草。

| 编号 | 内容 | 状态来源 |
|---|---|---|
| R000 / R001 | 合成页的列排序基线与失败反例 | [历史记录](../reports/REVIEW.md) |
| R002 | 7900 XTX 上运行真实 PaddleOCR-VL-1.8 | [仅接受工程链路](R002/REVIEW.md) |
| R003 | 确认轨迹能否重建原输出，定位失败 | [限定接受回放能力](R003/REVIEW.md) |
| R004 | 模拟器、反例、E0–E4 与成本归属 | [审阅结论](R004/REVIEW.md)：限定接受三项研究结论，PARTIAL / HOLD，最终审阅待主审 |
| R005 | 识别文字正确、表格结构错误时的确定性恢复 | [任务](R005.md)及 [审阅记录](../reports/r005/REVIEW.md) |
| R006 | OmniDocBench-ROCm 本机官方评分、五页恢复与完整 1,651 页基线 | [本轮任务](R006.md)及 [分支交接](HANDOFF.md) |

后续任务与执行条件见 [R002–R010 总表](ROADMAP.md)。任务分支不随实验自动切号。
