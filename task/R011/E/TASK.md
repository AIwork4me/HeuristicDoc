# R011-E — Reproducibility, Visualization and Community Evidence

## 目标与前置

让未参与项目的外部研究者在普通 CPU 上理解、验证、复现主要结果，并形成可主审的公开证据包。
前置：A–D 的代码/结果/冻结/审计/失败已存在；不新增模型调用；不将真实图像、GT、原文字符串、
裁图、私有标识/路径/字体/权重公开。允许在普通 CPU 上生成合成页面、算法路径、统计图、HTML/
SVG/视频、文档与社区草稿，不发送任何消息。

## 必须操作与命令

1. 实现 `python -B -X utf8 -m scripts.r011 demo`（最小 CPU demo，不依赖真实私有数据/模型/
   网络/GPU）、`reproduce --synthetic`（从固定 seed 复现合成主要结果与校验摘要）、
   `visualize`（真实预测生成图/HTML/动画）、`verify`（代码/结果/报告/图/PR 同源）。
2. 建立英文 `docs/reading-order/README.md`，标题 `HeuristicDoc — Learning to Read Without
   Reading`，至少含 The problem, Why reading order matters, What the policy can observe,
   What the coding agent can change, Minimal document simulator, Heuristic learning loop,
   Baselines, Learning history, Zero-shot transfer, Real-world feedback updates, Regression
   analysis, What failed, What the policy actually learned, Limitations, Reproduction,
   Credits and references。明确引用 Weng 的 Learning Beyond Gradients 与 Beating Neural
   Nets with Code、XY-Cut/XY-Cut++、PaddleOCR/PP-DocLayoutV4、OmniDocBench；区分外部算法、
   独立实现基线、Agent 真正发现的新策略。
3. 至少生成一份高质量英文静态对比图（同页：原文档区域、隐藏文字后矩形、随机输入顺序、
   简单规则路径、XY-Cut 路径、初始 HL、最终 HL、GT、错误跨栏跳转、Fixed/Lost、规则/决策
   依据）、学习曲线、复杂度-质量图（源字节/配置字节/依赖 vs 质量）、可离线交互 HTML
   演示（无外部 CDN/字体/服务）、约 30–45 秒英文动画/视频或独立可播放 HTML/SVG 动画。
   所有展示必须来自实际执行的算法输出，不手绘假路径；如最终无改善必须如实展示失败/反例/
   能力边界。只用自主合成文档和合法字体/图形，不上传真实文档裁图。
4. 提供 `docs/reading-order/REPRODUCE.md`（环境版本、依赖锁、准确命令、期望输出格式/校验、
   重放已记录冠军 vs 从头运行 Coding Agent 的区别；不承诺不同模型搜索到同一程序）、
   `POLICY_EXPLAINER.md`（策略实际规则/消融/失败）、`LEARNING_HISTORY.md`（trial 摘要与
   KPI）、`COMMUNITY_DRAFT.md`（一句话问题、方法、独立贡献、实测数字、最重要失败、
   Zero-shot Sim2Real、真实反馈次数、代码/演示链接、复现命令、适用范围、与现有工作差别），
   并生成≤280 英文字符 X 草稿、LinkedIn 草稿、Community Efforts 可用 Markdown。
5. 扫描公开包：真实图片/裁图/原文字符串、私有路径/用户名/机器名、凭据、未授权字体/权重/
   外部代码、断链/外网依赖；运行全部 `tests/test_r011_*.py` 和仓库回归，报告通过/失败/
   错误/跳过/未运行原因；`verify` 从真实结果重新计算 KPI/表格并与 REPORT/PR 核对。

## 失败与恢复、验收

- 视频编码器/字体不可用时优先离线 HTML/SVG/PNG 动画，记录实际可用格式与限制；不下载
  不合法素材；外部 Chunkr 再不可用保留 UNAVAILABLE；不得外发或提交到其他仓库。
- 验收：普通 CPU 外部用户可按英文文档完成合成 demo/reproduce/verify；所有图/动画与真实
  ledger 同源；许可证/参考/隐私已审；社区草稿数字真实且不写“首个/击败大模型”等未验证
  表述；最终报告七节、KPI、失败、限制、调用/预算/成本、源码大小完整；所有测试实际运行。
- 最终从 GitHub 远端重新导出 R010/R011 正文到桌面指定文件；把 R011 已验证完整正文写入
  Windows 剪贴板并回读字符/字节/UTF-16/SHA-256/七节/首尾。提交、推送、同步和回读完成
  后停止等待主审；不合并、不改 main、不强推、不启动 R012、不发布社交媒体。
