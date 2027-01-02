# R011-A — Reading Order Interface, Baselines and Independent Judge

## 目标

先建立可信的排序任务和裁判，再开始学习：追踪真实 PP-DocLayoutV4/D²RO 接口及首个下游使用点，
逐页对账 R006 full-02，冻结真实角色和 L2 过滤合约，建立 L1/L2/L3 评价环境、独立几何匹配
裁判、R0/R1/R2/T 基线、指标和防泄漏测试。Real-Audit、Real-Z 质量在任何算法选择前不可见；
本阶段只在 Real-Adapt 跑基线可执行性检查（不用于调参）。

## 前置条件与允许/禁止读取

- 前置：任务 PR 已创建且实验分支从 `docs/r011` 实际 head 建立；R010 最终 head 已回读；
  本机 OmniDocBench v1.6_full 图像与 `OmniDocBench.json` 存在；R006 full-02 只读可得。
- 允许读取：这两套真实数据的公开图像/标注/布局结果（只在本机）；本地 PaddleOCR-VL-ROCm
  和 PaddleX 的代码/配置/版本；已有 R006 报告；模型卡/论文；不加载或运行模型。
- 禁止读取：策略结果出现前的 Real-Audit/Real-Z 质量、错误排名或逐页策略结果；R010 的经验
  几何 profile 作为生成器输入；测试角色名称/来源/路径进入策略输入；真实图像/GT 入公开库。

## 输入输出 schema

- 输入：`<Omni-GT>` JSON（list，页有 layout_dets/page_info/extra.rs）、`<images>/<image_path>`、
  `<R006-full02>` 的 page 结果 `result.json:res.layout_det_res.boxes`、`res.parsing_res_list`、
  `trace.json` 及模型/配置摘要。
- 冻结输出（仓库外 state）：
  `data/real_roles_manifest.json`、`data/real_split_summary.json`（角色/来源/页数/重复组）、
  `data/real_l2_contract.json`（过滤规则/ordered 标签/计数/版本）、
  `data/interface_trace.json`（文件、函数、行、输入/输出字段、首个 order 使用点、四个证据
  等级判断、原始记录 SHA）、`data/r006_inventory.json`（逐页可用性/框数/顺序/覆盖）、
  `data/l3_availability.json`。
- 公开派生：`reports/r011/A_MANIFEST.json`、`reports/r011/REVIEW.md` 的阶段累计节，只含聚合/
  来源匿名摘要，不含逐页真实文件名/GT 文本/真实 ID。

## 具体步骤与命令

1. `python -B -X utf8 -m scripts.r011 preflight --task r011`：验证仓库/分支/版本/数据摘要/
   禁止模型模块、磁盘和权限。
2. `python -B -X utf8 -m scripts.r011 index --real`：只读元数据生成来源连通分量、Real-X 和
   Real-Z/Adapt/Audit 冻结清单；不查看策略分数；写只读 hash。
3. `python -B -X utf8 -m scripts.r011 trace-layout`：静态检查本地 PaddleX/PaddleOCR-VL-ROCm
   真实源码与 R006 代码，输出首个原始 order 使用位置、合并/裁图/请求顺序依赖和
   `ORDER_FUNCTION_REPLACEMENT / POST_MERGE_RERANK / MARKDOWN_REORDER_ONLY / ANNOTATION_ONLY`
   各自证据等级。用同一组框改序的静态/无模型隔离测试检查身份、像素、请求变化；不得实际
   加载模型。
4. `python -B -X utf8 -m scripts.r011 index --v4`：逐页清点 R006 1,646 个 result、框数、order
   覆盖、merged 块、可恢复区域身份、可用缓存；对 138 页与后续 1,513 页分别对账并保留
   5 页限制。empty crop block 只做接口诊断，不算 V4 检测错误。
5. `python -B -X utf8 -m scripts.r011 benchmark --split real_adapt --baselines`：在 L1 人工 GT
   框上运行 R0/R1/R2；在 L2 共同候选上运行 T/R0/R1/R2；输出指标/覆盖/失败/CPU，不碰保留角色。
6. `python -B -X utf8 -m unittest tests.test_r011_*`：测试白名单拒绝 GT/顺序字段、U(1)
   几何匹配不依赖阅读顺序、5 种输入置换/ID 重命名/GT 置换/G路径字段不变性、非法排列、
   空/单区域、非法坐标、重复判定、指标手算、来源不跨组、holdout/audit 搜索拒绝。

## 真实 L2 约定

候选过滤只能依赖 label、score、正面积和有效坐标；不得用 per-box `order` 挑候选。A 生成
`real_l2_contract.json` 后冻结，实际 label 白名单与分数阈值写入 summary。T 的原 order 只在
裁判/基线侧解码；未有序的视觉类别单列，不能静默删除后宣称高覆盖。几何匹配用 IoU 最大权重
一对一（Hungarian/等价），阈值≥0.5，不读预测顺序或 OCR 文本帮助匹配；报告匹配/未匹配/
重复/full/partial。GT 匹配子序列保持原 GT 相对顺序，供排序评价。

## 失败与恢复、验收

- 缺 R006/L3 缓存时保留真实 GT L1，继续 L2 可用页；缺共同输入时标 `L2_UNAVAILABLE`，继续
  B/C/L1，不能因一个层阻塞全部研究。网络失败的外部 Chunkr 标 `UNAVAILABLE`。
- 验收：接口追踪有代码路径/版本/证据等级；真实角色冻结先于结果；逐页对账表；L1/L2 基线
  可执行；R0/R1/R2/T 同候选同规则；指标/匹配测试全过；决策记录是否允许 HL 学习。
- 提交实现与测试、记录实际 measured SHA、运行干净树、封存输出、单独报告 commit、推送
  实验分支并回读同一 PR。交接 B：提供冻结角色/模板隔离要求、L1/L2 数据入口、接口结论。
