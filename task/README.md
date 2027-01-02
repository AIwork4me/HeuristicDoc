<!-- HD-R011-CHAIN -->
> **当前任务 R011**　只执行 Reading Order 研究。按 [入口](R011.md)、[主任务](R011/TASK.md)、
> [prompt](R011/prompt.txt) 和 A→B→C→D→E 阶段文件执行。R010-REVISE-01 已完成离线收尾并回读
> PR #17，实验 head `0912896e8bcebe4ca2bb1e27038f081053893ed0`，科学决定保持
> `RESEARCH_HOLD`；其历史超预算与协议偏差不阻塞本 R011。

# HeuristicDoc 任务台

[路线图](ROADMAP.md) · [当前指令](CURRENT) · [R011 主任务](R011/TASK.md) ·
[数据契约](R011/DATA_CONTRACT.md) · [指标](R011/METRICS.md) · [预算](R011/BUDGET.md) ·
[实验协议](R011/EXPERIMENT_PROTOCOL.md) · [HL Loop](R011/HL_LOOP.md) ·
[参考资料](R011/REFERENCES.md) · [发布](R011/PUBLISH.md)

[实验提交与审阅流程](REVIEW_LOOP.md) · [PR 正文模板](PR_BODY.md) · [正文核验程序](sync_pr_body.py)

**当前派工 R011 — Heuristic Learning for Document Reading Order。** 研究 Coding Agent 能否在不读取
文字的条件下，通过合成环境失败、实际修改程序、同批评价、回归与压缩，学习超过 XY-Cut、在
保留真实检测框和类别时替代 PP-DocLayoutV4 D²RO 顺序输出的纯程序策略；同时测量 Zero-shot
Sim2Real、真实反馈修改次数、Regression Rate 和最小世界模型缺失信息。

## 硬边界

- 新 PaddleOCR-VL-1.8/0.9B、PP-OCRv5_mobile_rec、其他 OCR、训练、GPU/NPU/外部模型调用为 0；
  R006 1,646 页历史 V4 布局/顺序输出只读复用，不无条件重跑 V4。官方重评分先计划 0，只有
  完整 1,651 页合法等价重放证明成立才讨论受限授权。
- 真实数据只在本机；OmniDocBench 1,651 页是历史已访问语料，R011 新冻结 Real-Z/Adapt/
  Audit/X 内部角色，不称完全未知外测。真实图像、裁图、GT 文本、原始顺序、私有标识/路径、
  字体/权重不入 GitHub。
- 策略只能收白名单匿名几何/可选粗类/非神经像素统计；不读原顺序、文字、来源、角色、历史
  成绩。所有正式评价从已提交干净代码运行；原 measured 与报告 head 分开。
- 不合并 PR、不修改 main、不强推、不修改可见性、不启动 R012、不向其他项目提交、不发布社交
  媒体。

## 交付

代码在 `heuristicdoc/reading_order/`、`scripts/r011/`、`tests/`；报告在 `reports/r011/`；
英文开源文档在 `docs/reading-order/`。任务 Draft PR 为 `docs/r011 → experiment/r010-xtx`，
只含 task；实验 Draft PR 为 `experiment/r011-xtx → docs/r011`，唯一累计首帖。

`results.json` 与 `REVIEW.md` 必须由同一 aggregate 生成，保留七节、实际 base/measured/
freeze/report SHA、分母、失败、置信区间、真实/合成/不可用标记。最终把远端回读成功的 R011
完整 Markdown 保存桌面并复制到 Windows 剪贴板；R010 最终稿同时保存在桌面。

## 历史索引

R006 官方全量基线与五页恢复、R007 布局接口、R008 严格时钟与请求机会、R009 C5 区域替换 HOLD、
R010 可逆组装/Real-Fit 分布/前置过滤与 REVISE-01 的离线审计均保留。R010 的
`PROTOCOL_DEVIATION / BUDGET_EXCEEDED_HISTORICAL / SEED_PROTOCOL_DEVIATION /
SMALL_SAMPLE_BOOTSTRAP` 不得在本轮写成已解决或用于新拟合。
