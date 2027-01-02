# R011 数据、输入权限与划分契约

## 1. 数据类别与仓库外边界

- `Real-GT`：OmniDocBench v1.6_full 1,651 页的公开图像与 layout_dets。`category_type/poly/
  order/ignore/page_attribute/relation` 只在裁判侧。`order is None` 的标注不作为有效顺序；
  `ignore=true` 不进入 GT 序列。图像缺失、尺寸非法、有效有序区域 <2 的页面进入 `Real-X`。
- `Real-V4`：R006 full-02 的 PP-DocLayoutV4 原始 `layout_det_res.boxes`（label/score/quad/
  coordinate/order）只是历史真实检测输出。按 A 阶段审计报告逐页记录：结果存在、原始框数、
  order 完整数、类标签、四边形、与 GT 的覆盖、是否可安全作为 L2 输入。结果文件 1,646 页，
  不是 1,651 页；缺失 5 页保留为覆盖限制，不能补造。
- `Synthetic`：由 R011 生成器从逻辑文档模型生成，字段与真实页面隔离；不读取真实槽位尺寸。
- 真实图像/GT/原始顺序/私有样本映射只存本机仓库外或本机数据目录，不进 GitHub；公开报告
  仅聚合、测试和合成页面。

## 2. 真实角色冻结

在任何新策略结果/误差分析之前，由 `scripts.r011 index` 生成并写入仓库外只读清单：

1. 来源组：v1.6 页面文件名去扩展名后移除末尾 `_<digits>` 的文档名前缀；`page-<uuid>` 页面
   视为独立组。`sample_id` 只作页面级字段，不误当文档组。重复像素 SHA 与同页/同来源关系
   用 Union-Find 合并，来源组不拆。
2. `Real-X`：缺图、非正尺寸、有效有序 GT <2、或页面结构无法产生唯一合法排列者。使用可用性
   与结构元数据判定，不看任何策略分数。其余来源组构成可用池。
3. 以 seed `20270111` 对来源组作角色独立哈希排序：
   - Real-Z：随机排序后取累计页面数达到可用页数 20% 的首批组；
   - Real-Audit：余下组中再以 `seed|role|source` 哈希排序，取累计页面数达到 25% 的首批组；
   - Real-Adapt：剩余全部来源组。
   一个来源组只属于一个角色。实际页面/来源比例、是否达到审计 ≥200 页且 ≥30 来源由回执
   记录；若不足，冻结角色不重划，标记样本不足并继续可执行子集。
4. `split_lock` 记录 manifest SHA-256、组算法、seed、实际页面/来源数、创建 UTC、代码提交、
   历史暴露声明。任何后续划分修正都是新版本，不覆盖旧回执。

所有角色为 `Previously exposed OmniDocBench corpus under a newly locked internal role split`，
不是未见外部测试。若 Real-Z 或 Real-Audit 在任何策略选择前进入 Agent 可见上下文，写
`EXPOSED`；不得用重新划分掩盖。

## 3. 策略输入白名单

### 通用 PageObservation（不可变）

| 字段 | 约束 |
|---|---|
| `schema` | 常量 `hd.r011.page.v1` |
| `page_width`, `page_height` | 正有限数；真实/合成同代码 |
| `world` | `W0`/`W1`/`W2`，本轮只允许这三层 |
| `regions` | 随机排列的 RegionObservation 列表，匿名 id 随机且仅本轮有效 |
| `meta` | 仅 `n_regions`，不得含文件名、来源、组别、真实 ID、答案或历史字段 |

### RegionObservation

| 字段 | W0 | W1 | W2 | 说明 |
|---|---:|---:|---:|---|
| `id` | 是 | 是 | 是 | 随机匿名 token，不保留原下标/原始顺序；映射只在裁判与输入构造器 |
| `x0,y0,x1,y1` | 是 | 是 | 是 | 区域外接框，有限且正面积；可附带多边形凸包/四边形顶点 |
| `quad` | 可选 | 可选 | 可选 | 4 点坐标，仅几何 |
| `coarse_type` | 否 | 是 | 是 | 10 类白名单：title/text/figure/table/caption/formula/header/footer/page_number/other |
| `visual` | 否 | 否 | 是 | 非神经像素统计：墨迹比例、灰度对比度、水平投影墨迹带数、左右/上下留白、边缘截断代理、行宽代理；字段名/方法冻结 |

类别映射必须由 A 阶段预先固定：PP-DocLayoutV4/OmniDocBench 具体标签映射到粗粒度白名单，
不可从答案构造。W2 仅从页面/区域图像用 Pillow/NumPy/OpenCV 传统算法计算，不调用 OCR/NN，
不把 OCR 文本、字符数、语义或真实 GT 长度作为输入。

### 禁止字段（严格拒绝）

原 D²RO order、原始数组序号、anno_id、block_id、历史 block_group、原始排序置信度、
successor/precedence logits、教师顺序文本、GT 顺序、GT 文本、OCR 识别文本、页面文件名/
来源/路径、真实 sample/slot/token 标识、角色名称、真实成绩、历史反馈标签、未来是否接受、
未来成本、组别和任何不在上表的扩展字段。

策略输入构造器必须把输入 sequence/objects 先随机置换再重新编号；策略不得依赖 `id` 排序、
插入位置或字典顺序。至少 5 种置换；原始 ID 重命名、GT 置换、路径/历史字段改变不得改变
输出（按匿名映射回原候选后比较）。完全重复几何的等价区域在 GT 中记为等价组；若无法唯一
辨别顺序，作为 `indistinguishable` 单列，不把固定平局选择算作学到规律。

## 4. 真实 L1 / L2 输入

- L1：输入 OmniDocBench 人工标注区域外接框（四边形只供几何）；移除 `order/ignore/text/
  category_type/anno_id/relation` 后按 W0/W1/W2 白名单构造。类别仅来自标注类别，不来自文
  本；打乱后裁判用该页有效 GT 序列评分。GT 文本只在裁判侧产生类别映射或用于校验，不传给
  策略。
- L2：候选区域来自 PP-DocLayoutV4 原始检测框，标签只作为类别信息。为保持 T/V4 顺序字段的
  可解释性，A 阶段冻结一个只依赖 label/score/几何的候选过滤函数（不得读取 `order` 挑框）：
  有效正面积、score ≥0.5、非空；`orderable` 类别集合以 V4 接口固定语义为准。实际有序类别
  的标签集合和过滤后的候选数必须在查看策略结果前写入 `real_l2_contract`。T 是原 `.order`
  的排列；R0/R1/R2/HL 只接收不带 order 的同一候选集合。几何匹配到 GT 后，GT 序列取匹配到
  的 GT 区域在原 GT 顺序中的相对顺序；未匹配区域/重复框单列，不能用于挑最好子集。
- 若某页 L2 候选/顺序不完整，标 `L2_UNAVAILABLE` 并保留在总覆盖分母，不以策略失败代替数据
  缺失，不从结果中静默删除。

## 5. 合成契约

每页保存：`sample_key, split, seed, template_family, world_variants, logical_tree,
region_identity, grid_order, column_id, region_bbox/quad, coarse_type, render_parameters,
degradation_parameters, positive_status, source_code_sha, manifest_binding`。`split` 只允许
Synthetic-Dev/Regression/Holdout/Stress/Ambiguity。生成器先生成逻辑树、栏/容器和真值序列，
再生成几何和故障；策略不接收 logical_tree/template 名/column_id/真值/故障真相。

保留集使用不同模板族和独立参数范围，禁止只换种子。每个潜在逻辑页可产生 W0/W1/W2 多个观察
变体；报告唯一页面、生成尝试、渲染次数、输入变体数和策略评价数，四者不混用。

## 6. 冻结、重放与隐私

- 旧版本和失败输入不可改；新版本写新文件并记录 parent/hash。
- Real-Audit、Synthetic-Holdout 仅在统一 freeze receipt 校验后由独立 audit 入口打开；重开
  记录并拒绝覆盖，中断只恢复未执行部分。
- 公开前扫描：私有路径、真实图像字节/裁图、真实文本长串、模型权重、token/凭据、真实
  逐样本 ID、未授权字体。仅合成图像与合成文本可用于公开演示。
