# HeuristicDoc 方法依据与复核笔记

核对日期为 2026-12-28。下文区分作者报告、公开源码中可检查的行为和本项目拟验证的假设。本次查阅了论文式技术文章、代码、原帖和发布记录，没有在本机重跑上游训练、下载运行发布包或获得文档解析分数。

## 1. 翁家翌的 Heuristic Learning 到底更新什么

在 [Learning Beyond Gradients](https://trinkle23897.github.io/learning-beyond-gradients/) 中，编程智能体接收失败样本、日志、评测和人工反馈，修改策略、状态提取、配置、测试或记忆，再回放验证。运行时长什么样，与开发时怎么学习，是两个问题。HeuristicDoc 采用规则和小型专用模型做推理，由 Codex 根据测试证据修改程序。引入神经网络专家是我们的扩展，不能把这条路线描述为完全无神经网络。

### 围棋给出的实验设计

[原文及复现附录 A.6](https://trinkle23897.github.io/beating-neural-nets/) 与 [原始任务约束](https://trinkle23897.github.io/beating-neural-nets/prompts/go/skill.md) 限制程序仅用自己的对局拟合。代码用蒙特卡洛树搜索、局部模式表和决策树评估落子，把搜索经验保存在约 34.9 MiB 的状态文件中。每轮对三个对手各下 32 局，智能体只能看三项胜率和自己的自弈材料。经过 300 轮搜索、36,000 局自弈，冻结程序后再独立测试。

| 对阵 Pachi 500 | 胜场 / 局数 | 解释 |
| --- | ---: | --- |
| 大模型直接落子 | 6 / 32 | 18.75%，样本量比程序测试小 |
| 程序初版 | 1 / 512 | 与终版使用配对测试条件 |
| 程序终版 | 384 / 512 | 75%，实战无需调用大模型 |

终版对 GNU Go 10 和 KataGo S65M 的胜率分别为 54.5% 和 12.5%。三种对手的差异提醒我们分开看文档类型。75% 也不能单独归因于某条规则，程序还用了树搜索、自弈和拟合状态。

- [Go 接口规范](https://trinkle23897.github.io/beating-neural-nets/prompts/go/API.md) 把训练、预测、资源上限和外部评估分开。独立终评换用 256 组新种子，双方交换颜色。未决局不获胜，仍计入分母。
- [verify.py](https://github.com/Trinkle23897/beating-neural-nets/blob/main/verify.py) 中的 `go()` 检查开发与终评种子不重合、初版和终版的测试集合相同，以及 `lineage.csv` 与程序和权重摘要一致。`vision()` 按图像核对输入摘要、真值、预测和时延。
- [代码与复现说明](https://github.com/Trinkle23897/beating-neural-nets/blob/main/REPRODUCE.md) 区分已有战绩复算、新对局和最后一次拟合。`go/replay.py` 的记录回放不能证明重跑了全部搜索。同理，解析器要分别标明读取已有结果、重新推理和重新训练。

### 从图像分类迁移过来的关键问题

[ImageNet 实验及附录 A.5](https://trinkle23897.github.io/beating-neural-nets/) 用 Fisher 向量、岭回归和候选重排。每轮四个独立会话从相同种子代码出发，在 16,000 张开发图上选优，第二轮继承首轮胜者。最终 Top-1 为 66.0%，AlexNet 为 56.5%，ResNet-18 为 69.8%。文中另外四项视觉任务均落后于对应 CNN，不能据此推断文档解析必然追平大模型。

最值得借鉴的是作者的[策略探索指令](https://trinkle23897.github.io/beating-neural-nets/prompts/imagenet/6.3/revised/explore-policy/SKILL.md)。执行端记录每个输入的观测、候选和决策，审阅端记录每次试验想区分的假设、反例、收益和回退。连续两轮仅更换排序仍无改善时，先查候选是否已有正确答案。

## 2. mattheliu 在 OpenDAL 做了什么

[OpenDAL 讨论 #9913](https://github.com/apache/opendal/discussions/9913) 关注 GitHub 标签工作流对个人云服务凭据的依赖。[作者对 v1 的说明](https://www.mail-archive.com/dev@opendal.apache.org/msg02239.html) 描述了路径和标题规则、动态读取工作区、降低附带修改的权重，以及模糊样本的模型判断。[v2 原帖](https://github.com/apache/opendal/discussions/9913#discussioncomment-20757207) 与[邮件归档](https://www.mail-archive.com/dev@opendal.apache.org/msg02257.html) 说明四个模型合并为一个六层、多头的 22.7M 参数 all-MiniLM-L6-v2，采用面向 x86 CPU 的 INT8 ONNX 导出。模型原始大小为 22.12 MiB，更新后的压缩包约 17 MiB。项目提供兼容原接口的适配器和只读并行运行方案。不能由此推断模型已在 Radeon 或 NPU 上加速。

[作者的基准表](https://github.com/mattheliu/opendal-labeler-ci#benchmark-summary-1-core-cpu-batch1-offline) 把整组组件、经核实的类别和适用的破坏性变更标记同时正确算作一次命中。以下均为作者的历史回放报告。

| 路线 | 近期 196 条中可比较的 188 条 | 历史 503 条中可比较的 461 条 |
| --- | ---: | ---: |
| 云端 Qwen 3.8 27B | 153 / 188（81.4%） | 365 / 461（79.2%） |
| v1 四模型与规则 | 168 / 188（89.4%） | 397 / 461（86.1%） |
| v2 单模型与规则 | 167 / 188（88.8%） | 396 / 461（85.9%） |

**v2 对云端多命中 14 条，同时比 v1 少命中 1 条。** 两组记录都参与过错误分析，不能用 7.45 个百分点的回放差距代表未来收益。作者修复了已见过的 #10101 后，原十条样例也应转入回归集。[另一项只比较组件集合的 200 条回放](https://www.mail-archive.com/dev@opendal.apache.org/msg02261.html) 尤其值得注意。规则加本地重排器共命中 180 条，云端为 179 条。前者在 PR 多对 6 条，在 Issue 少对 5 条。该比较采用不同系统和指标，不能与 v2 的 188 条结果合并。

### Windows 端可复核的版本细节

1. [v2.0.0 发布页](https://github.com/mattheliu/opendal-labeler-ci/releases/tag/v2.0.0) 的标签指向 [e0fa663](https://github.com/mattheliu/opendal-labeler-ci/commit/e0fa66348901b44cee174d2da630227d1d57dd00)。后续 [0b8e270](https://github.com/mattheliu/opendal-labeler-ci/commit/0b8e2707b3a4b01b4f42d2207d9d4e2d5ad47db4) 更新了同名包的校验值。若核对更新版，`OpenDAL-V28-ci-onnx.zip` 的 SHA-256 应与[该次提交的清单](https://github.com/mattheliu/opendal-labeler-ci/blob/0b8e2707b3a4b01b4f42d2207d9d4e2d5ad47db4/SHA256SUMS)和发布正文一致，为 `b3b518e2557c231a89a3be57c42c753b0057f1e44aeb643604450f50801ddb6b`。务必记录实际获取的提交和文件摘要。
2. [上游校验代码](https://github.com/mattheliu/opendal-labeler-ci/blob/main/verify_release.py) 在隔离环境中验证样例、适配器字段和网络访问限制，并使用 Unix 的 `resource` 统计内存。可用 WSL 复核上游 CPU 自检，把它与原生 Windows 的 RX 7900 XTX 解析测试分开。[CI 成功](https://github.com/mattheliu/opendal-labeler-ci/actions/runs/51895432585) 说明自检通过，不能代替完整评测。
3. 如要复核作者的 188 条回放，先问清是否能取得同一批输入、分组、参考标签、云端原始响应和排除的 8 条记录。若材料不齐，只报告已完成的校验层次。上游复核可独立进行，不阻塞 HeuristicDoc 的首轮实验。

## 3. 给文档解析实验的决策规则

以下是本项目的实验设计。诊断只允许使用开发集真值，冻结评测集不用来挑候选、调阈值或重写提示词。

| 开发集现象 | 下一轮最小对照 | 应提交的证据 |
| --- | --- | --- |
| 双栏跨列读错 | 对同一组框比较按行排序和先分栏再排序，补上相似的单栏与跨栏标题反例 | 区域框、两种顺序、选中依据、修好和改坏的页面 |
| 表格丢失合并关系 | 固定裁剪，保留几何规则与表格专家的候选。检查是否有任一候选恢复了行列跨度 | 候选结构、实际选择、开发集候选最高 TEDS 与选中 TEDS |
| 公式或文本错字 | 固定推理预算，比较原图与放大裁剪的识别候选 | 候选最低字符错误率与选中字符错误率，另报实际端到端结果 |
| 两项修改一起上线后反而退步 | 同一输入、相同精度和资源预算，比较基线、只改 A、只改 B、同时改 A 和 B | 四组逐页差异、误差类型、时延和峰值显存 |

**先分清生成问题和选择问题。** 如果最好的候选也错，检查检测漏框、切图、分辨率和专家覆盖。如果好候选经常被弃用，再改规则或训练选择器。利用真值选出的候选上限（oracle）只用于诊断，不能当作实际得分。区域上限也不能直接换算为整页官方成绩。

每轮提交同时报告新增修复、退化、持续失败和保持正确的数量。按文档来源与模板家族分组，避免同文档跨集合。保留空输出、超时和异常，按官方协议计分并单列。固定原始预测与版本后再做正式评测。下一轮优先验证能区分两个假设的小实验，得分改善后再尝试删去重复规则。
