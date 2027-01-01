# R008 · 真实裁图上的区域识别替换选题（A 检查点）

状态 PARTIAL

**本轮决定** NOT_EVALUATED。本稿为 A/B 初稿；C 发现锁定和 D 复核尚未执行，不作候选结论。

| 最重要的数 | 实际值 | 含义 |
|---|---|---|
| 全量裁图 / 独立逻辑义务 / 物理尝试 | 30,577 / 30,579 / 30,586 | 裁图为初始组装条目；义务含 2 条兜底生成；物理启动含 13 续办 HTTP 与 2 CLI |
| 所选任务 H+L 命中 / 来源 / 有效计时来源 | N/A（A/B 初稿） | 命中不是正确率；有效计时来源为 W>0 的来源 |
| 主分析历史时间占比、筛选费、专模预算与净空间 | N/A（A/B 初稿；C 尚未运行） | W/E、F、c*、J 分列；p=75%、c=10 ms 是研究情景，不是实测收益 |
| 最大风险与推翻条件 | 最大风险是几何规则放行近似反例或行内结构歧义；推翻条件见 7。 | 下一项检查见结论 |

本轮仅做零模型、离线、脱敏选题。没有新增 0.9B、V4、识别小模型、训练、官方评分或云端样本调用；页面历史时间、CPU 筛选时间和情景算术分列。

## 1. 版本与范围

| 项目 | 记录 |
|---|---|
| base_sha | `b380300818cbc4510aa82aea187ae60d78fa517d`（docs/r008 任务提交；任务 PR #12，父 #11 固定 `08ec30d11a57fdc01c79c91794dda260222a9b8b`） |
| measured_sha | `3ec11c21babf4fc5f5034c02ec985baf52e1c410`（最后一次实际运行的干净代码 SHA；之后只改 reports/r008/） |
| 承接 | R006 full-02：1,651 页、933 来源、47,011 原始框、34,322 合并块、30,577 初始裁图；#9 第三稿仅作补证；R007 #11 负结果与 PEG 限制保留 |
| 环境 | Windows-10-10.0.26300-SP0；Python 3.11.18；Pillow 12.1.0；numpy 2.3.5；单进程单线程；本地只读原件；网络套接字阻断；零模型模块导入 |
| 历史参考 | R006 历史官方 Overall 96.744106；1,651 页页面计时和 E=11,176.72336 s（均值 6.770 s/页）；适配器分段采样峰值 8,091.87 MiB；P0R 与 V0 评分输入相同，不能解释为算法收益；Z-01 提前可见，隔离未认证 |
| 本轮新 OCR 准确率 / 端到端耗时 / VRAM | null / null / null（本轮不调用识别器、不重跑官方评分，不产生新质量或显存数值） |

| 阶段 | 实际代码 SHA | 输入/输出摘要 | 起止、首次可见及封存 UTC | 状态和失败 |
|---|---|---|---|---|
| A 对账 | 3ec11c21babf4fc5f5034c02ec985baf52e1c410 | inputs 38a4deb1806ad6fb…；证据摘要 3e9523b4c232167e… | 2027-01-01T09:01:36Z 至 2027-01-01T09:06:28Z | 完成 |
| B 筛选 | 3ec11c21babf4fc5f5034c02ec985baf52e1c410 | 三次筛选 88690.1/86147.1/85795.6 ms（含 IO 的墙钟） | 2027-01-01T09:01:36Z 至 2027-01-01T09:06:28Z | 完成 |
| C 发现与锁定 | 3ec11c21babf4fc5f5034c02ec985baf52e1c410 | N/A | 尚未执行 | NOT_RUN |
| D 复核 | 3ec11c21babf4fc5f5034c02ec985baf52e1c410 | N/A | 尚未执行 | NOT_RUN |

## 2. 上轮意见处理

| 上轮问题 | 本轮验证 | 证据和边界 |
|---|---|---|
| R006 PEG、历史基线与隔离 | 保留 1,651 页历史基线、PEG 两例与 Z-01 隔离限制；本轮不重跑旧评分、不加载模型；只读核对 full-02 批与 R007 锁 | 历史 PEG 恢复帧非严格 UTF-8 的旧限制仍在；本轮 0 新推理；隔离仍未认证 |
| R007 合成独立性、否决器与漏接 | 保留 S 的 120 个来源为同生成器 seed 页的否证；M 只否决不挽回漏选；11 个漏接/7 个范围外接管不分摊到本轮 | 本轮不继承 R007 的任何推理资格；只参考其 11 页/2 源限制 |
| R007 来源不足、计时和额外调用 | 不把 11 页/2 源或 120 个同源种子当作独立来源；本轮使用 full-02 1,651 页/933 来源并重算来源覆盖与并发 | 历史范围平摊预算仅作旁证；本轮新模型准确率、端到端耗时、显存均为 null |
| 本轮首次失败和整改 | 离线控制构造的粘连行合成间隙用了 2 行，而冻结 screen 只桥接 1 行空行，控制失败 1/21；把合成样例改为 1 行间隙后 21/21 通过 | 只修测试夹具，不改冻结 screen、标签映射或阈值；真实数据运行未使用该合成样例 |
| 时钟精度与同域 | 事件 mono_ns 全为整数毫秒且只在约 15/16 ms 跳变；取每端保守 q=16 ms，窗口按同页首个事件归零 | 页面历史 ms 来自高分辨率 perf_counter，与事件时钟不同函数；用 max(历史耗时, 同钟跨度)+q 作为容器并披露 |

## 3. 配对结果

### A · 原始调用账

| 段 | 页/来源 | 原始框 | 合并块 | 裁图/初始义务 | HTTP 开始 | 响应 ok / error / skipped | 未计时恢复 / 兜底条目 | 兜底义务 |
|---|---|---|---|---|---|---|---|---|
| 前 138 页 | 138 / 39 | 1,907 | 1,163 | 1,124 | 1,124 | 1,124 / 0 / 1 | 0 / 2 | 0 |
| 后 1,513 页 | 1513 / 895 | 45,104 | 33,159 | 29,453 | 29,447 | 29,440 / 7 / 12 | 15 / 2 | 2 |
| 全部 | 1651 / 933 | 47,011 | 34,322 | 30,577 | 30,571 | 30,564 / 7 / 13 | 15 / 2 | 2 |

**关联与净差。** 初始裁图义务 30,577 条，另有恢复 trial 生成的兜底组装条目 2 条（全页 1、扩裁 1），逻辑义务合计 30,579 条；物理启动 30,586 次。请求事件 30,571 个开始（trial1 30,569 + trial2 2），响应 30,564 ok + 7 error，skipped 13 个事件；另有未进入 events 的 13 次续办 HTTP 与 2 次兼容 CLI，故物理启动 = 30,571 + 13 + 2 = 30,586。初始义务与物理启动的差额 9 = 2 条兜底首次启动 + 4 次 SDK 追加 attempt + 2 次兼容 CLI + 1 次被中止后的续办；相对 30,579 条总义务的差额为 7 次重复/额外尝试。配对复核后 1,651 页、933 来源、前后两段框数/合并块/裁图数、页 138 的 21 个唯一绑定均与历史记录一致；对账问题列表：空。

| 义务—物理尝试关系（修复后） | 义务数 |
|---|---|
| 1:1 | 30574 |
| N:M | 3 |

| 原始事件归属（修复前） | 义务数 |
|---|---|
| 1:0 | 1 |
| 1:1 | 30572 |
| N:M | 4 |

**页 138 与修复。** 原事件的 21 个 HTTP 开始中，r18 出现重复 q1122，r12 对应 q1116 为 skipped；封存离线修复只重归属同请求的第二个事件，不修改原事件、不新增模型调用。修复后 21 / 21 个 region 各唯一绑定一次，原事件 21 个物理请求不重复计入。两页 PEG 恢复共有 15 次续办/CLI 物理尝试没有逐窗时间，页面状态保留为 clock_ok=false；这些尝试不丢弃、不补造时间。

### B · 输入筛选可见性和费用

**插入点与路由输入。** 唯一插入点在 V4 裁图/形变完成、0.9B 首次调度之前；路由函数只接收 `label,scheduled,pixels,w,h`，不接收路径、UID、来源、时间、响应文本、教师值或识别完成状态。实际交接图是 R006 `select` 事件中的 `encoded_image` PNG；共 30,577 条裁图、30,511 个唯一像素摘要（66 条同像素重复仍逐槽计入）。全部为 RGB、无 EXIF 旋转、解码成功 30,577 条；缺图 0、解码错误 0、非 RGB 0、方向异常 0。灰度固定为 `(77R+150G+29B+128)//256`，用宽整数计算。

**原生类别映射。** 映射在查看候选成本前固定：V1.8 路由中 table 使用 Table Recognition，含 formula 的标签（formula_number 除外）使用 Formula Recognition，其余可识别块使用 OCR；特殊区块与页眉页脚等保持独立粗类或归 OTHER，不把 table、footnote、vertical_text、inline_formula、formula_number 等硬塞进正文。

| V4 原类别 | 粗类 | 原 prompt 契约 | 条目数 |
|---|---|---|---|
| text | body | OCR: | 已封存 |
| doc_title | heading | OCR: | 已封存 |
| paragraph_title | heading | OCR: | 已封存 |
| figure_title | caption | OCR: | 已封存 |
| number | folio | OCR: | 已封存 |
| header | header | OCR: | 已封存 |
| footer | footer | OCR: | 已封存 |
| display_formula | display_math | Formula Recognition: | 已封存 |
| table | other | Table Recognition: | 已封存 |
| inline_formula | other | Formula Recognition: | 已封存 |
| footnote | other | OCR: | 已封存 |
| formula_number | other | OCR: | 已封存 |
| aside_text | other | OCR: | 已封存 |
| vertical_text | other | OCR: | 已封存 |
| vision_footnote | other | OCR: | 已封存 |
| abstract | other | OCR: | 已封存 |
| algorithm | other | OCR: | 已封存 |
| content | other | OCR: | 已封存 |
| reference_content | other | OCR: | 已封存 |
| reference | other | OCR: | 已封存 |

**三次 CPU 筛选。** 全量逐页读入，每次只保留当前页；同一确定性函数执行三遍，第三遍使用按匿名 SHA-256 排序的第二排列。计时只包含新增灰度格式转换、规则、像素遍历和全部未选中路径；PNG 解码/审计读盘单列，不混入 `scan_ns`。

| 遍 | 排列 | 筛选 ms | 含 IO 墙钟 ms | 进程 CPU ms | 解码/IO ms | 首冷解码/首冷筛选 ms | 工作集/峰值 bytes | 分类不一致 |
|---|---|---|---|---|---|---|---|---|
| 1 | plan | 51709.6 | 88690.1 | 87500.0 | 36190.3 | 6.176 / 21.015 | None / None | 0 |
| 2 | plan | 51322.2 | 86147.1 | 85156.2 | 34267.5 | 4.891 / 18.902 | None / None | 0 |
| 3 | anonymous_sha256_permutation | 51329.7 | 85795.6 | 84671.9 | 33998.8 | 9.386 / 9.152 | None / None | 0 |

逐页 `scan_ns` 中位数合计口径：每页三遍中位数；页 P50/P95 = 17.394 / 115.393 ms；逐项 P50/P95 = 0.569 / 6.202 ms。三遍分类不一致 0 条；无图/解码/摘要/模式/方向失败均为 0。控制测试 21 / 21 通过；网络守卫触发 0 次；禁用模型模块加载 []。`checks` = {"controls_passed": true, "reconciled": true, "screen_verified": true}。

**拒绝与未知。** 冻结规则对全部输入逐条返回桶与拒绝原因；总体拒绝/非候选（OTHER+UNKNOWN）条目 30,577。拒绝原因计数（含 OTHER/UNKNOWN 与几何/墨迹/对比度/band 等）见 results.json；本报告 D 阶段给全量分桶，C 阶段只给 DISC 分桶，A/B 阶段不泄露 H/L/X 桶效果。

### C · 只用 DISC 的锁前排序

C 尚未执行；本检查点不展示候选排序、W 或锁。输入与筛选结果已由适配器写入私有封存目录，H/L/X 成本未在本稿读取。

### D · 锁后复核

D 尚未执行；本检查点未读取 H/L/X 时延或复核结果，未形成 PROPOSE_PILOT/HOLD/NO_PICK 结论。

## 4. 本轮验收

| 判据 | 分母和证据 | 通过/未过/未知 | 后果 |
|---|---|---|---|
| 输入、对账、筛选、归因 | 1,651 页/933 来源；条目 30,577；reconciled=True；screen_verified=True；controls=True | 通过 | 允许进入锁定与复核 |
| 来源数、时钟覆盖、净空间 | DISC 0 页；clock_ok 页 1649，不完整 2；HL/MAIN 复核门槛见 D | C/D 依固定规则判定 | 无合格项则 NO_PICK 或 HOLD |
| 锁定与隔离 | discovery=N/A；H/L 只在锁后确认程序读取；代码先于测量；未换人 | 尚未到 C | 锁后不改规则 |
| 零模型、隐私和复现 | 新 V4/0.9B/训练/其他 OCR/云端/评分/GPU 均为 0；CPU 筛选 154.361 s；测试与独立扫描复核见第 5 节 | 通过 | 只公开代码与脱敏聚合 |

**零模型账本。** | 项目 | 实际次数/证据 |
|---|---|
| 新 V4 | 0 |
| PaddleOCR-VL-0.9B | 0 |
| 训练/拟合/校准 | 0 |
| 小专模或其他 OCR | 0 |
| 云端样本/远程识别 | 0 |
| 官方评分 | 0 |
| GPU/NPU | 0 |
| CPU 规则筛选 | 154.361 s（三次全量；另计离线解码） |
| 网络/模型导入 | 套接字触发 0；禁用模块 [] |

工程交付是否 VERIFIED 与实验研究状态分列：本轮研究结论受输入对账、时钟和来源覆盖约束；Draft PR 不代替主审 ACCEPT，不授权合并。

## 5. 复现与原始证据摘录

实际命令在仓库根目录的干净 `experiment/r008-xtx` 工作树执行，私有输入路径以变量替换：

```powershell
$P = 'python'  # 仓库 Python 3.11.18，含 Pillow 12.1.0、numpy 2.3.5
$J = '<private R006 judge root>'; $F = '<private full-02>'; $K = '<private keys.csv>'
$GT = '<private OmniDocBench.json>'; $Private = '<fresh repo-external private output>'
& $P -B -X utf8 -m unittest tests.test_r008_adapter
& $P -B -X utf8 task/R008/support/test_opportunity.py
& $P -B -X utf8 task/R008/support/test_assess.py
& $P -B -X utf8 -m scripts.r008.adapter build --full2 $F --judge-root $J --plan "$J/full-02-plan.json" --plan-private "$J/plan/private.json" --keys $K --gt $GT --out $Private --rounds 3
$InputsSha = (Get-FileHash -Algorithm SHA256 -LiteralPath "$Private/inputs.json").Hash.ToLowerInvariant()
& $P -B -X utf8 task/R008/support/assess.py discover --private $Private --inputs-sha $InputsSha --out "$Private/discovery.json"
$LockSha = (Get-FileHash -Algorithm SHA256 -LiteralPath "$Private/discovery.json").Hash.ToLowerInvariant()
& $P -B -X utf8 task/R008/support/assess.py confirm --private $Private --inputs-sha $InputsSha --lock "$Private/discovery.json" --lock-sha $LockSha --out "$Private/confirmation.json"
```

**测试。**

| 测试集 | 运行 | 通过 | 失败 | 跳过 | 退出码 |
|---|---|---|---|---|---|
| adapter | 16 | 16 | 0 | 0 | 0 |
| support_opportunity | 28 | 28 | 0 | 0 | 0 |
| support_assess | 8 | 8 | 0 | 0 | 0 |
| package_verify_offline | 63 | 62 | 0 | 1 | 0 |
| build 合成控制 | 21 | 21 | 0 | 0 | 0 |

**关键证据摘要。** keys SHA-256 `4e8a890f3ce02d07fcf9f5d47eaff7b92f7a068a588b658a0d892995e0d41039`；GT SHA-256 `a45cd84b04ad8b793e775089640e6b681209abea33ead54c1828ddca35fae496`；plan SHA-256 `b9d540df63f49266a7a251f631df15297f3c8e8ee97d4aa95d2155bfaeda6cb5`；run_id `3d6f6a0a36776c1224914cec352f86e53e726936c8d9b96dda51196216e77c38`；config/model SHA 见 results.json；adapter SHA-256 `40d0132f3541ccc810ff73a64bc1c504279774fabbd36e1fa28b3b864fe0e1e2`；evidence SHA-256 `3e9523b4c232167e7ab06bc46f427eb7e914036676e4981e09557edfb564ecf9`；inputs SHA-256 `38a4deb1806ad6fbe2bf10dfbbe7599bf581f519a2fa631d72c73a5d3cd86fe4`；discovery SHA-256 `None`；confirmation SHA-256 `None`。

**真实匿名算术复核。** 1651 页、30571 个窗口，端点扫描对区间相减的并集不一致 0、窗口抵扣不一致 0；已知并集 6,904,319.000 ms。候选 W 尚未到 C，未计算。

**合成反例复核。** 冻结窗口示例 A [0,10) ms、B [5,15) ms，原始并集 15 ms、各自独占 5 ms、q=1 ms 后各自 3 ms；本例由控制 `synthetic_overlap_counterexample` 复核通过。合成墨迹带正例覆盖 C1–C6，零墨迹、低对比度、缺失标签、未知排程、侧信道、粘连行、同图两任务与非法色道均按预期拒绝或分桶。

## 6. 失败与反例

| 故障/反例 | 影响分母与处理 | 残余影响 |
|---|---|---|
| 首次离线控制故障 | 合成粘连行按 2 行间隙构造，与冻结 screen 的 1 行桥接语义不符；失败 1/21 | 改为 1 行间隙后 21/21 通过；不改真实规则或阈值 |
| 时钟分辨率 | 事件 mono_ns 最小正步长 15.0 ms；所有值为整数毫秒，约 15/16 ms 跳变；q=16000000 | q=16 ms 每端保守扣减；clock_ok 页 1649，不完整 2；页面容器加一 tick guard |
| 未计时恢复尝试 | 15 次续办/兼容 CLI（13 HTTP + 2 CLI）在 2 页没有逐窗时间 | 这些页 clock_ok=false，窗口不补造，命中仍付筛选成本 |
| 跳过与重试 | skipped 事件 13；SDK 追加 attempt 4；其中 12 条跳过义务后来续办，另有 1 条为页 138 的重复归属 | 非 clean；不把恢复成功覆盖首错；原事件与修复记录分开 |
| 页 138 重复归属 | 原 r18 两次 q1122、r12 的 q1116 为 skipped；离线 repair 只重归属第二个同载荷请求，不修改原事件、不加请求 | 修复后 21/21 唯一绑定；原始归属另表保留 |
| 空输出/异常页 | 1 个 X 页零初始裁图；2 个 X 页经历 NO_BOX/EMPTY_RESPONSE 兜底；另有 IGNORED_ONLY 与 PEG_500 页 | 均不计为普通 clean；X 只诊断，不参与晋级 |
| 无独立裁图 GT | 只有页级既有教师输出与布局标注，缺一一对应的裁图参考答案 | 教师原正确/错误/不可判与回归分母为 null；不重跑官方评分 |
| 教师值时序 | 响应文本和教师输出只在 C 锁提交后由本地匿名聚合读取；路由只看到调用前标签/像素/几何 | 任何后验数字/金额构成都不回流路由或排序 |

正常合成替身：水平墨迹带按 6 种几何/标签分别进入 C1–C6；两个混淆反例：全白或低对比度被判 OTHER，标签缺失/排程未知判 UNKNOWN。合成结果仅证明实现与冻结规则，不代表真实小专模能力。

## 7. 结论与下一步

本检查点不形成最终提名。C 只能使用 Z+Adapt 锁一项或空选；D 才读取 H/L/X 并给出 PROPOSE_PILOT/HOLD/NO_PICK。没有运行任何识别、训练、官方评分、GPU/NPU 或后续轮次。
