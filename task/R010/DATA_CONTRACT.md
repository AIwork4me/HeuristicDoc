# R010 数据契约

## 1. 真实数据允许范围

R010 允许用于新开发、分布拟合、生成器选择、阈值搜索、策略选择的真实数据仅为 **Z + Adapt（DISC）**：Z N=1175/Q=526，Adapt N=80/Q=40，共 N=1255、Q=566。R008 C5 入口、分类器和 R009 参考绑定保持原义。H、L、X 已在既有研究曝光，禁止用于 R010 新模拟器分布拟合、新规则、阈值、生成器选择、策略选择或新训练；R009 收尾复核历史 H/L 结果不受此限，但不得将其汇总或个例反馈写入 R010 算法。

## 2. Real-Fit / Real-Audit 重新划定

仅在 Z+Adapt 内按来源预注册划分，seed=`20270102`，Real-Fit 约 70% 来源、Real-Audit 约 30% 来源，各原始组内尽量保持来源分层。同一来源不得跨组；相同像素、重复裁图、可验证重复页面不得跨组；重复关系连接多个来源时按连通分量整体划分，报告实际来源/槽位比例偏差。该划分是新锁定的内部审计划分，不能称为完全未见的外部测试集，必须使用限定语 “Previously exposed data with a newly locked internal audit split”。

在任何新策略结果前冻结：分组清单、来源清单、槽位清单、像素摘要、参考绑定摘要、划分算法、seed、原始版本、真实 UTC、Git commit。Real-Audit 新组内质量、特征分布、误差排序、个例只允许最终统一揭示的一次性独立审计读取；开发过程禁止查看。若泄漏，标记污染且不得重新划分掩盖。

## 3. 真实记录最小字段（私有，仓库外）

- `slot`（私有唯一标识）、`page`、`source`、`group`、`image_path`/原始图像字节、宽、高、`crop_sha256`、像素 SHA。
- 允许的聚合分布字段：True C5 / screen 结果；调用前 coarse 类与 scheduled；参考状态、参考绑定摘要；T/RM/RM_open/M_split 的历史状态、原文、置信度、逐行历史成本（仅裁判/回放可见）；严格 W_i/历史时钟来源。公开输出不得包含这些可追溯标识。
- Real-Fit/Real-Audit manifest 记录：划分版本、实际来源数/槽位数/比例、连通分量数、重复像素组数、hash 清单摘要、代码 SHA、UTC。

## 4. 合成记录最小字段

每条合成记录：
`sample_key, generator_version, split, seed, template_family, language, logical_text, visual_lines, boundary_types, region_bbox, line_bboxes, glyph_or_cluster_bboxes, font_family, font_file_sha256, font_size, dpi, canvas_width, canvas_height, background, foreground, render_parameters, degradation_parameters, pixel_sha256, image_file_sha256, reference_sha256, manifest_binding, source_code_sha, positive_or_negative, quality_status, failure_reason`。

`sample_key` 不含真实文档信息。`logical_text` 与 `visual_lines` 独立保存；视觉行边界类型按七类保存。`pixel_sha256` 是最终像素数组摘要，`image_file_sha256` 是写入图像文件摘要；摘要不得递归自引用。manifest 绑定外层记录，任何一个像素/配置/GT 改变必须改变对应摘要；相同 seed 重建要有同一像素与 GT。

## 5. C5 与参考

合成和真实都必须用冻结 R008 `screen.classify` 及原 C5 判定。报告生成尝试→成功→有效正例→拒绝→失败→进入 C5→未进入 C5 的漏斗；失败不静默删除。合成文字真值必须来自生成器的可见字形，不由 OCR 输出反推；参考验证读取独立 GT，不将教师输出当 GT。Positives 与有意损坏 negatives 分开；正例不得含不可见/截断 GT。

## 6. 策略输入白名单（D）

策略运行进程只接收：匿名 token、当前区域图像字节或已登记原始像素缓冲、width、height、coarse_class、scheduled、受限的像素实时特征。worker 输入 schema 必须拒绝额外字段（含 GT、teacher_text、source、sample_id/slot、path、group、history_confidence、history_time、reference_match、accepted/future、cost）。外层调度负责匿名 token 关联并禁止把原路径/私有值序列化给 worker。策略决定先全量封存，再由裁判映射真实标签、T、RM、历史时间、严格 W_i、接受状态；通过 GT/教师/时间/来源交换和执行顺序置换负控。因进程无法完全证明 OS 读取权限时，使用独立临时目录/输入白名单并披露剩余风险。

## 7. 分布统计与上传边界

允许公开：聚合分布表、分位/距离、匿名化失败类型、合成最小反例、脱敏测试计数、公开脚本和锁摘要。禁止上传：真实页面/裁图、GT 文本、真实转录、原始模型回答、逐样本私有键、私有路径/用户名/设备序列号、被许可字体文件、模型权重、原始账本完整内容。输出清理器需做路径/敏感标识/真实原文字符串扫描；Public report 只由 aggregate 生成。

## 8. 恢复与不可变

已冻结的 manifest、图像、参考、账本、旧策略、旧报告、旧 PR 内容不修改；修订新增版本并在 ledger 记录 before/after SHA。恢复时校验当前 HEAD、父 commit、manifest SHA、数据清单 SHA、D/C/B/A 冻结摘要、预算计数（新增模型调用=0）和 holder 锁定状态；任何不一致暂停、保留现场、按 `followup.txt` 判断可继续的独立工作。`
