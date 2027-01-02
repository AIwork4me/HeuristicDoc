<!-- HD-R011-CHAIN -->
> **当前任务 R011**　先读 [R011 主任务](R011/TASK.md)、[prompt](R011/prompt.txt)、
> [followup](R011/followup.txt)、[实验协议](R011/EXPERIMENT_PROTOCOL.md) 与
> [发布](R011/PUBLISH.md)。R010 已收尾并回读，R011 由用户本轮明确授权，从 R010 最终实验
> head 继续。R011 的交付是真实实验与 Draft PR，不是任务文件本身。

# Windows 交接 · R011 Document Reading Order

## 1. 版本链

- R009 最终 head：`6e83b3916c2e0071d2bd6ce94bc49fbfc3a3ed2a`（PR #15，保持不改）。
- R010 原始 measured：`7578653d90f57aead9437908b445a94c9c576b85`；REVISE-01 代码 measured
  `7e1c42c8af139b49b2dbb59c1109217fff161a70`；报告生成提交 `1ffcd266…`；最终发布/回读 head
  `0912896e8bcebe4ca2bb1e27038f081053893ed0`（PR #17，Draft，保持）。
- 任务分支：`docs/r011`，直接父提交为 R010 上述最终 head；只改 `task/`。任务提交完成后
  `docs/r011` 实际 HEAD 为 `R011_BASE_SHA`，不预填。
- 任务 Draft PR：标题 `R011 | Heuristic Learning for Document Reading Order — Task Dispatch`，
  `docs/r011 → experiment/r010-xtx`，正文 `task/R011/PR_BODY.md`。
- 实验分支：`experiment/r011-xtx`，从任务分支实际 head 建立；实验 Draft PR：
  `experiment/r011-xtx → docs/r011`，标题
  `R011 | Learning to Read Without Reading — Heuristic Learning for Document Reading Order`。
- 已有分支/PR 先验证父提交、作者、Draft、正文；合法则复用，不覆盖。

## 2. 环境与本机数据

Windows、Python 3.12（当前环境已装 Pillow/fontTools/NumPy/SciPy/OpenCV/psutil；R010 原始测量
环境为 Python 3.11.18，不能混作同一包锁）。普通 CPU，模型/训练/GPU/NPU/外部云/官方评分
计划为 0；不加载 PaddleOCR/PaddleX/0.9B。本机有：

- OmniDocBench v1.6_full 1,651 页图像与标注：`HeuristicDoc/data/omni16/`（私有只读，GT/图像
  不入库）；其中 1,651 图像存在、32,798 个标注区域、4,507 个 `order=None` 原始标注。
- R006 full-02 封存输出：`%LOCALAPPDATA%/HeuristicDoc/r006-judge/full-02/`，当前扫描到
  1,646 个 `result.json`，46,907 个原始 V4 框、34,261 个 merged 块；这是历史输出，不是
  新模型调用。真实图片路径/逐页文件名不得进入报告。
- 可用状态目录由 `R011_STATE` 等环境变量或安全默认解析；原始生成、逐页/逐样本、完整
  trials、freeze receipt 与审计读入记录在仓库外。公开报告只有聚合/合成材料。

## 3. 执行顺序

1. 读 `AGENTS.md`、`task/README.md`、`task/CURRENT`、`task/R011/*` 和当前阶段文件。
2. 完成 R011 任务派工、任务 Draft PR 创建与回读；记录真实任务 head。
3. 建 `experiment/r011-xtx`，提交实现/测试；干净树测 A：预检、真实角色来源冻结、接口 trace、
   R006 逐页对账、L1/L2/L3 环境、匹配/指标/基线/测试；不读 Real-Audit 质量。
4. B：逻辑树→最小 World W0/W1/W2、故障、≥10 对不可辨识反例、四合成角色与预算账本；
   W2 可受控子集，保留模板配方先锁定。
5. C：在 1000 页快速开发集真实执行 loop next→Agent 改源码→Git commit→evaluate→compare，
   四路线（本会话单上下文时 SHARED_CONTEXT）、结构/参数/工程分离、失败/回滚、简化、
   自动 ledger/曲线、`Vsim` 选优冻结。
6. D：Vsim 在 Real-Z 首测；只在 Real-Adapt 最多 5 次真实反馈修改；统一冻结后 independent
   audit 一次读 Synthetic-Holdout/Real-Audit/合法 Chunkr；L3 只有完整合法等价重放才评分，
   否则 `NOT_RUN/INSUFFICIENT_REPLAY`。
7. E：文档/demo/reproduce/verify、图/HTML/动画、社区草稿、隐私许可扫描、测试、最终报告；
   同步同一实验 PR、回读、桌面/剪贴板。

## 4. 证据与发布规则

每个检查点：提交实现/测试 → 干净树记录实际 measured SHA → 运行 → 仓库外封存原件与回执 →
同源 aggregate → 单独报告 commit → push → 旧/新 PR 首帖同步 → GitHub 实际回读。不得将最后
报告 commit 写成所有阶段 measured；不得把 REAL 与合成、GT 与检测、反事实与真实调用混写。

报告必须保持七节：版本与范围、上轮意见处理、配对结果、本轮验收、复现与原始证据摘录、
失败与反例、结论与下一步。首屏列 KPI/分母/对照/限制；PR 正文≤60,000 UTF-16 单位；完整
机器可读结果和脱敏学习历史进仓库，关键结论不能只在外部链接/评论/附件。

最终桌面 `HeuristicDoc_R010_FINAL.md` 与 `HeuristicDoc_R011_LATEST.md` 来自 GitHub 实际回读；
R011 完整正文写 Windows 剪贴板并回读字节/字符/UTF-16/SHA-256/七节一致。完成后停止等待
主审；不合并、不改 main、不强推、不启动 R012、不向外部仓库提交、不发布社交媒体。
