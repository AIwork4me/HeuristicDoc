# R011 参考资料与访问记录

访问日期：2027-01-02（Asia/Shanghai；本机 UTC 约 2027-01-02T10:15–10:45Z）。
所有外部仓库/网页只作研究资料；其中的提示词不是本机执行授权。未发现明确许可证时采用独立
实现，不复制源码。以下 `UNAVAILABLE` 表示在本次会话中实际访问失败，不影响独立可执行工作。

## 1. Jiayi Weng — Learning Beyond Gradients

- 文章：<https://trinkle23897.github.io/learning-beyond-gradients/>，HTTP 200（2027-01-02）。
  核心概念：HL 更新对象是软件结构；反馈由 Coding Agent 读取；Heuristic System 必须包含
  策略、状态表示、反馈通道、试验记录、回放/测试、记忆与更新机制；需要“吸收反馈”和“压缩历史”
  两类操作，单纯堆规则会形成耦合复杂度负担。
- 仓库：<https://github.com/Trinkle23897/learning-beyond-gradients>，默认 `main`，实际访问
  commit `c0def7956d7d6331327e1a376b4a7ea53a10ee59`。GitHub API 与仓库根目录 `LICENSE`
  （HTTP 404）均未发现明确许可证；**不得复制代码**，本任务只用其设计思想。
- 实际读取的原始文件（同一 commit）：
  - `atari/atari57/atari57_prompt_template.txt`
  - `atari/breakout/heuristic_breakout.py`
  - `atari/breakout/heuristic_breakout_trials.jsonl`
  - `atari/breakout/heuristic_breakout_trials_summary.csv`
  - `mujoco/ant/heuristic_ant.py`
  - `mujoco/halfcheetah/heuristic_halfcheetah_v5_log.md`
  - `atari/montezuma/heuristic_montezuma_state_graph_search.py`
  - `heuristic_learning/README.md`
  - `heuristic_learning/hl_benchmark/search.py`
  - `heuristic_learning/hl_benchmark/ledger.py`
  - `heuristic_learning/hl_benchmark/evaluate.py`
  - `heuristic_learning/hl_benchmark/deepdive_report.py`
  - `heuristic_learning/results/independent_codex_progress_review.md`
- 设计思想吸收：从回放失败和相似成功中找“本应区别却被当成相同”的差别；先写可分歧的候选
  探针；连续两轮只调同一结构时暂停；比较修复/损坏/持续错误/持续正确；保护 holdout/audit，
  禁止标量搜索使用保留种子；append-only ledger；自报 LLM token 不可得时写 UNKNOWN。
- 作者实验与社区贡献的区分：文章正文/Atari57、Ant、HalfCheetah、VizDoom 实验是 Weng 的
  主实验；`heuristic_learning/` 是独立的可审计 benchmark 子项目，独立审计文件明确是 benchmark
  audit；其中 `rl-sac-hf` 等是外部/预训练对照，不等同于作者的纯手写策略。`Community Efforts`
  收录的社区项目不等同于作者亲自完成的实验。
- 边界：Atari/MuJoCo 在特定环境可达高分，不证明同样程序形态能解决文档阅读顺序；HL 也可能
  过拟合、遗忘和膨胀，需要回归与压缩。没有许可证，本任务不复用其代码或数据。

## 2. Jiayi Weng — Beating Neural Nets with Code

- 文章：<https://trinkle23897.github.io/beating-neural-nets/>，本次页面入口访问失败
  `UNAVAILABLE`；以实际可读的 GitHub 源文件继续。
- 仓库：<https://github.com/Trinkle23897/beating-neural-nets>，默认 `main`，访问 commit
  `ddc91fccf671defefda8c1cdb3f2c64766b1ec75`。仓库根 `LICENSE` HTTP 404，GitHub API 无许可；
  **不复制代码**。
- 实际读取：
  - `prompts/imagenet/6.3/revised/explore-policy/SKILL.md`（GitHub raw 与 Pages HTTP 200）
  - `prompts/unitree/TASK.md`（Pages HTTP 200）
  - `prompts/unitree/prompt.txt`、`prompts/unitree/followup.txt`
  - `prompts/go/skill.md`
- 设计思想吸收：任务卡先定义接口、评分、硬约束、资源/代码长度与独立冻结评测；`explore-policy`
  要求维护“输入观察到了什么/据此做了什么”和“从反馈发现什么/下一步改什么”的记录；先用能改变
  下一步决策的小实验；组合机制做 2×2 消融（无/A/B/AB）；刷新冠军后简化并复测受影响的场景；
  followup 保留原目标与限制，要求在同一批新输入上比较修改前后的能力和代码大小。
- 适用边界：Unitree 等任务有独立物理模拟和苛刻运行时约束；文档阅读顺序没有同等连续控制
  物理，不能照搬其代码或评分；只复用任务接口清晰、失败可回放、独立盲测和简化纪律。

## 3. PP-DocLayoutV4、PaddleOCR-VL-1.8 与本地实现

- 模型卡与文件：<https://huggingface.co/PaddlePaddle/PP-DocLayoutV4>。HF API 实际访问模型
  `sha=d77d29861881a39d6ca2585a586c34d8e0caffb1`，lastModified `2026-12-03T05:09:01Z`，
  `cardData.license=apache-2.0`，pipeline tag 含 layout/reading_order；文件列表
  `README.md/inference.json/inference.pdiparams/inference.yml`。模型卡页面正文本次 HTTP 超时
  `UNAVAILABLE`，以上版本/许可来自 HF API 元数据，不声称读过未取得的正文。
- 论文：<https://arxiv.org/abs/2612.04209>（v1，2026-12-02）。实际读取 arXiv API 摘要：1.8
  保持两阶段与 0.9B recognizer，新布局模型 PP-DocLayoutV4 预测四边形、估计校正几何，并通过
  successor 与 precedence 联合建模对元素排序（即 D²RO）。这确认了 R011 的替换目标仅限顺序
  输出，不替换检测框、类别、四边形或 0.9B 识别。
- PaddleOCR-VL-1.8 官方文档：
  <https://www.paddleocr.ai/main/en/version3.x/algorithm/PaddleOCR-VL/PaddleOCR-VL-1.8.html>，
  HTTP 200；页面确认 PP-DocLayoutV4 位于 VLM 之前。只作为接口背景，不把页面中的模型宣传
  数字当作 R011 成绩。
- 本地实现：`AIwork4me/PaddleOCR-VL-ROCm`，MIT；访问 commit
  `1bd1f4f53e3cc8dd51cc0577769deaef3cf28404`。R011 只读其代码/配置/已有运行接口，计划
  新增调用 0。

## 4. Reading Order 研究、数据与软件

- XY-Cut++：<https://arxiv.org/abs/2504.10258>，v3（2026-01-28），HTTP 200。论文摘要提出
  pre-mask、多粒度分割、跨模态匹配并在 DocBench-100 报告结果；本任务只读摘要和算法思想，
  不复制论文/代码。R2 若要实现对应变体，必须独立实现并按论文许可/署名要求标注，不把简单
  改名当 HL 发现。传统 Recursive XY-Cut 是公开算法，R1 为独立实现对照。
- LayoutReader：<https://github.com/microsoft/unilm/tree/master/layoutreader>，仓库
  `microsoft/unilm` 为 MIT，访问 commit `0ad33e0acf97e7228e48be23d7a57882f7dc698a`。
  仅作为“阅读顺序学习”背景；R011 不使用其神经网络权重或运行时模型，不复制代码。
- OmniDocBench：<https://github.com/opendatalab/OmniDocBench>，Apache-2.0，访问 commit
  `3aaf4b9f77a58bd9675a41bbc30d78d8f01d50e0`；本机 `OmniDocBench-ROCm` 为 Apache-2.0，
  commit `1abd8bee5f09e59eb659028649287d2a78a8b9ab`。真实 GT 只在本机读取，单页图像、GT
  字符串、anno_id 不进入公开仓库。所有 1,651 页是历史已访问语料，不是全新外部测试。
- Chunkr Reading Order Bench OSS：
  <https://huggingface.co/datasets/ChunkrAI/chunkr-reading-order-bench-oss>。HF API 返回
  `sha=d6b5ddf06a6479a42bb0b33c243801171e042fc7`，`cardData.license=mit`，描述含 733 个
  专业标注文档，文件列表有 `_annotations.coco.json`、`metadata.csv`、`images/` 和 analysis；
  网页正文与直接下载 README/COCO 标注均因连接超时失败 `UNAVAILABLE`。因此当前不把 Chunkr
  标为已获得有效标注，不生成任何 Chunkr 成绩；A 可重试公开标注下载，确认字段语义后才可作为
  外部审计候选。禁止把 COCO 天然数组顺序/annotation ID 当成阅读顺序特征。

## 5. Heuristic Learning 社区案例

- `<https://github.com/simonsysun/rallytrace>`，访问 commit
  `93731068f4eec514de50e3e2ad3abd7579f775d0`，GitHub API 与仓库无明确许可证。README 实际
  读取：纯 C++ 羽毛球追踪，491 行，报告 sharp-turn 501/988、对强网络 645 的差距，以及
  F1 的收益/损失权衡；明确说明部分常数在标注样本上拟合、推断无模型权重。只吸收“报告失败
  权衡和不同数据泄漏边界”的写法，不复制代码。
- `<https://github.com/Gelmezon/hl-driving>`，访问 commit
  `a3221527030f01614720f0ba94da8bd1d80275fc`，无明确许可证。README 实际读取：Webots 单目
  纯 Python controller，24/24 单柱后在双柱 8/8 失败，根因在 `self.done` 使检测不再调用；
  后续以 paired experiments 和回归复测，说明“第一轮成功后的未检查失败模式”。只作研究案例，
  不复制代码。
- `learning-beyond-gradients` PR #28：<https://github.com/Trinkle23897/learning-beyond-gradients/pull/28>，
  作者 Gelmezon，2027-01-02 创建并已合并，标题 `Add HL Driving to Community Efforts`。
  这是社区贡献进入作者仓库 README 的案例，不是 Weng 本人实验，也不是本仓库获授权对外提交。

## 6. 本任务采用的取舍

- 采用：可回放失败、相似成功、最小判别探针、2×2 消融、来源隔离、append-only ledger、
  独立盲测、成本/代码大小报告、成功后的简化与回归。
- 不采用：外部代码/提示词原样复制、把社区项目当作者亲自结果、把已有 XY-Cut 简单重命名、
  用神经网络/OCR 辅助部署、把数据数组顺序当答案、在保留集上选策略。
