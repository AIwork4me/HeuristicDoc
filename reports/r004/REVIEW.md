# R004 · Document Simulator 与规则实验 · 第 2 次提交

状态 PARTIAL

第 2 次送审，取代 head e2b1a9089dce7349ff2789a4f0a4c317c886151f。本轮只对已封存的同一条实机轨迹做离线复核，新增模型调用 0（台账 12 / 12 用尽，剩余 0）。**顺序规则 P1 的撤回仍然成立**：修订裁判下 E3 仍在 12 页移动 0 块、字节与语义均未变，收益只在 y 排序的合成检测器下存在。首报有多处统计口径错误，已改正：几何匹配不等于正确（70 匹配 = 68 正确 + 2 错误，表格 2 / 4 正确而非 4 / 4）；缓存命中并非各类别 0 次而是 9 次且逐请求可证（text 3、paragraph_title 5、display_formula 1）；10 / 12 全对中有 4 页依赖看到结果后新增的内联数学归一化，关闭该归一化为 6 / 12。**表格首次可见错误在原始识别响应**：两张无线表的裁图完整（文字单元 20 / 20 有墨迹、切字 0），0.9B 直接输出 5 列 OTSL（单价后多一个空单元、表头“单位”跨 2 列），OTSL→HTML 转换与独立解读一致；加白页裁图宽 1 px 之差、并非缓存命中，模型重读后给出字节相同的错误输出。正确文字的成本：`text` 40 请求 4,487 ms（占请求时间 60.96%，占页耗时 13.28%），其中 12 个不含数字/单位的纯文字请求 705 ms，28 个含数字或单位 3,782 ms——不能把 40 个都当成可替代请求。局限：全部为合成页、6 个来源；裁判与 GT 在首轮结果后变更，修订分数为探索性复评；事件时钟粒度 15.6 ms；无 B0 同图对照；reserve 未送模型。请裁决：是否接受“识别层列结构错误”作为 R005 的唯一对照方向。

## 1. 版本与范围

| 项 | 可核对记录 |
|---|---|
| 父任务、上次审阅和允许范围 | 任务 PR #4（`docs/r004-v2`，仅 task/）；上次送审 head `e2b1a9089dce7349ff2789a4f0a4c317c886151f`，决定 REVISE（维持 PARTIAL / HOLD，接受撤回顺序规则 P1）。允许范围：已有材料的 CPU 离线回放、统计、检查与测试；禁止重新采集、预热、推理、改提示试跑、训练、查正式失败样本、解锁保留集、更改候选；不改 task/ 与 CURRENT，不合并，不进 R005 |
| base_sha | ef380710241c3aee7868676cbcc9687c2aba0cae |
| measured_sha | e6d73682c24012ebe32c013557d2e82398fed6e6（本轮代码与测试；base 之后共 15 个提交，其中代码 13、报告 2） |
| 第一版与本次修改 | 阶段 SHA：P1 冻结 `bf1d7577fcaa2d22e1aa33e5734616e91bda7c71` → 候选锁定 `76a86aacda60d599a3308aab3a90577219605b71` → 采集 `4e753bf923cb8bb4c16c5afe668c6caa08c07a83` → 首审 measured `4cca401285531ff13ae51ce0bb483be1516b53f5` → 本轮 measured `e6d73682c24012ebe32c013557d2e82398fed6e6`。本次只改裁判/统计/报告代码：新增 `scripts/r004/{revise,versions,report,testrun}.py`，修改 `judge.py`（AMOUNT 正则修正、独立 OTSL 读取器）、`check.py`、`cost.py`、`experiments.py`（E1/E2 输出块供块级判定）、`summarize.py`、`__main__.py`，新增 `tests/test_r004_revise.py`。采集路径（capture.py、ledger.py、rules.py、scripts/r003、r002 基线、config/r004、prompts）自采集提交起 `git diff --stat` 为空。规则、候选、预注册、槽位清单未变；封存轨迹 run.json `commit 4e753bf…`，封存摘要 `9202aad3e641a1946a4e097f7f023bd6fe1f39704b0037df0652adde97b7902f`，本轮 V 通过 |
| 环境与模型 | Windows 11 build 26300，Python 3.11.18；RX 7900 XTX 按 LUID 选中——LUID 值只经 `$env:HD_LUID` 绑定，枚举 3 个适配器命中 1 个（DXGI index 0，同名无计数器适配器 index 2），LUID 字符串 sha256 前 12 位 `2608f9270f4e`；驱动 32.0.32029.2010；PP-DocLayoutV4 在 CPU，PaddleOCR-VL-1.8 0.9B BF16，llama.cpp HIP 服务 `llama-server.exe` SHA-256 `26a27d75…`，参数 `--n-gpu-layers 99 --ctx-size 16384 --parallel 1 --device ROCm0 --log-verbosity 4`；paddleocr / paddlex 3.8.0、paddlepaddle 3.2.1、openai 3.76.1、httpx2 2.18.4、Pillow 12.1.0、numpy 2.3.5；字体 msyh.ttc（粗体 msyhbd.ttc，数学符号回退 cambria.ttc，sha256 逐页记录在 GT `font` 字段）；并发 1、batch 1、单遍；缓存 = llama-server 提示缓存；计时边界 `path-through-md-and-json-close-v1`；显存采样 100 ms |
| 数据与协议 | 实机 12 张 = 6 个合成来源 × {原图, 左加白 10%}，D1 来源，于 `4e753bf` 干净树采集一次，台账逐页预留，无预热，冷启动首页；本轮全部数字来自该轨迹的离线重放（V/A/B 回放、guard 子进程、独立 OTSL 读取、服务端日志对账）。标注由执行端用模拟器生成（非独立标注者）。事件时钟 `GetTickCount64` 粒度 15.625 ms，页计时 `perf_counter_ns` 亚毫秒 |

## 2. 上轮意见处理

| 优先级与原意见 | 采取的动作 | 实测证据和变化（修正前 → 后） | 仍未解决的部分 |
|---|---|---|---|
| **P0-A** 匹配、正确、可评字段混在一起 | 新增块级判定：每个匹配块按自身内容检查（文字 / 关键字段 / 表格拓扑 / 公式 / 图片绑定）判正确或错误；从真实标注逐项提取负号、小数位、数值、单位、表头→单元格绑定、合计联动，列应评 / 正确 / 错误 / 漏位 / 无法评；误加另列；JSON 与 Markdown 由同一份 results.json 生成（`scripts.r004.report`），测试锁定逐字一致；新增测试“框匹配但表头错不得记为正确” | 修正前“70 / 70 匹配、70 / 70 确认正确、4 / 4 表格正确、关键错误 0 / 0” → 修正后 70 匹配 = **68 正确 + 2 错误**（两张无线表，原因 table_topology），表格 **2 / 4 正确**；§3 原 0 / 0 指关键字段错误数 / 分母未算，现分母为负号 8、小数位 26、数值 80、单位 60、表头绑定 56、合计 4；原 0 / 64 指 64 个可比文本块语义差异 0（原始字节相同 43 / 64 不变）；原 2 / 70 指带表头归属错误的表格块 2 个 / 70 匹配块，现按单元格计为 16 / 56 绑定错（无线表每页 8）。另修裁判 `AMOUNT` 正则：四位数无千分位曾被拆成两段且负号挂错（`10083.65` → `100` + `83.65`），比较两侧同样误解析，故无页面判定依赖它（版本对比 0 翻转） | 修正后分数为探索性复评（裁判在看到结果后变更，见 P0-C） |
| **P0-B** 定位表格首次分歧 | 只读封存的四个表格区域，按来源 × 原图 / 加白输出四行（§3 表）；用有线表作正确对照；独立 OTSL 读取器（不共用生产转换代码）复核生产 HTML | 无线表两页：裁图 868×197 / 869×197 px，文字单元 20 / 20 有墨迹、切字 0，每数据行 4 个墨迹单元；请求 `Table Recognition:`，服务端图像编码、cached 5、**非命中**（加白页裁图宽 1 px 之差，编码图像摘要不同）；原始响应 5 行 × 5 列、合并 `(0,3,2)`、空单元在 (1..4, 2)，两页响应字节相同（摘要 `ad232dc22b…`）；生产 OTSL→HTML 与独立解读一致；最终数量值全在第 3 列、其上方表头“单位”（期望“库存”）。有线表两页全程无分歧。**首个可见错误在原始响应**，只能定位到这个观察边界 | 未观测区间：0.9B 内部为何把 4 列读成 5 列（像素上“库存”列因右对齐留下约 180 px 空白，只是可能线索）。E1 只调顺序、E2 保持结构，均未检验列结构修复 |
| **P0-C** 核对冻结裁判与修正版 | 用 `git show` 把候选锁定版（`76a86aa`）与首审版（`4cca401`）的裁判、E1/E2 助手、模拟器载入为独立模块，各自配套 GT（由该提交的模拟器重新生成，像素 = 封存页 12 / 12），在同一轨迹上并排报告；再加“修订版关闭表示归一化”变体；隔离自造块回归：E1 纠正一次已知错序且不改任何文字，E2 纠正一次已知错字且不改顺序 | 见 §3 裁判版本表：候选锁定版 0 / 12 全对、匹配 36 / 70、E1 全部 NameError、E2 签名不同（均保留为 null，不补造旧分数）；首审版 = 修订版 10 / 12、70 / 70、43 / 64、0 翻转；关闭表示归一化 **6 / 12**（单栏 ×2、双栏 ×2 翻为错）。预注册只声明指标名，未声明任何归一化；冻结版 norm（NFKC + 全角 + 去空白）足以等价 21 处字节差异中的 13 处，内联数学标记 6 处（4 页）依赖事后新增规则，单位前空格规则不影响判定。E1/E2 干预确已传到下游：E2 替换 64 块后恰有 7 页 Markdown 字节变化（= 原始字节与 GT 不同的 7 页）；E1 移动 0 块、Markdown 与实跑相同。安全表示判等（`m²` ≡ `$ m^{2} $`、`1590%` ≡ `1590 %`、`−` ≡ `-`），漏负号、m²→m³、丢 %、换错表头均判错（测试） | 候选锁定版 E1/E2 在当时不可运行，其顺序/文字上界只有首审版以后的分数 |
| **P0-D** 重建成本与缓存分组 | 客户端 68 请求与服务端 68 任务按序号对接（并发 1、无重试；客户端窗口 − 服务端窗口 −3.1 … +21.9 ms）；每请求分类首遍 / 完整命中 / 前缀复用 / 未知；命中以“同摘要编码图像 + n_past = n_tokens + 无图像编码”逐请求证明；`text` 单列调用前可见特征与事后内容切片；页耗时之和按事件时钟分解 | 修正前“类别行均 0 命中、合计 9” → 修正后 **9 / 9 命中逐请求证明**：text 3、paragraph_title 5、display_formula 1，全在加白页复用原图同摘要裁图；首遍 59、前缀复用 0、未知 0、同摘要在前却未命中 0；无法归属请求 0，不按比例拆分。成本表“确认正确”改为按块自身检查：table 4 区域 = 2 正确 + 2 错误。`text`：调用前可见——单行（高 ≤ 40 px）20 请求 1,534 ms、多行 20 请求 2,953 ms，均 40 / 40 正确；事后——纯文字 12 请求 705 ms、含数字或单位 28 请求 3,782 ms（含单位/符号 22 请求 3,079 ms）。剩余 26.44 s 分解闭合：版面检测 19,516 + 选块裁图编码 6,094 + 请求间隙 280 + 后处理 422 + 加载 47 + 残差 77.5 ms（残差为时钟量化） | 不用以上比例预测加速；版面检测内部（CPU 推理 / 预处理）、裁图内部、每请求管线开销未插桩，只报告边界 |
| **P0-E** 保留预算偏差并验证保护 | 披露首台账事件时间线与独立旁证；用隔离临时台账 + 假入口测试首次初始化后丢失、路径重定向、重复初始化（含两进程竞态）、并发争用，每次拒绝断言假入口调用数不变 | 时间线：`c028230`（08:47:43）→ 首台账 init 后被自身封印以 `ledger_tampered` 拒绝 → `4e753bf`（08:49:37）→ 重建 08:49:45、reconcile 08:49:46（扫描 3 个根，imported 0、unknown []）→ 采集 08:50:36–08:51:07。旁证：机器上唯一的 R004 服务端日志在 `b1-check`（08:51:10，服务进程只在 `open_ledger` 成功后启动），唯一的 R004 采集目录与唯一台账文件；现台账 12 条尝试全属 run `b1r4-6c8f3b9800`。测试：丢失后 `open_ledger` → `ledger_missing`，调用数不变；重定向到不存在路径 → `ledger_missing`；重定向到台账副本 → 同槽位 `duplicate`；重复 init → `ledger_exists`，两进程竞态恰一方成功、文件要么有效要么被判损坏（失败即关闭）；三进程争最后名额恰一方成功、额度 12 不越界 | **缺口**：(1) 首台账文件已删除，其内容（sha `369ced23…`）无法复核，“删除时 0 次尝试”依据执行端记录 + 上述文件系统旁证；(2) 现设计下“丢失 → 重新 init → 不经 reconcile 直接采集”会恢复 12 个额度（测试 `test_reinit_after_loss_without_reconcile_re_enables_the_limit_gap`），只有先 `reconcile` 才从封存运行目录导回已用尝试；建议 R005 前让 `capture` 拒绝未经 reconcile 的台账（本轮未改采集路径代码） |
| **P1** 计时口径 | 三个里程碑改按共同原点分段；整批墙钟写 null；CPU 峰值 RAM 标未测；新增事件时钟粒度披露 | `server_ready_s` 2.108（启动→就绪）、`pipeline_ready_s` 6.839 为累计里程碑 → 管线构建 4.731、`cold_first_output_s` 10.659 → 首页含台账 3.820（页边界内 3.732 + 边界外 0.088 = 台账预留/结清，按代码未再插桩）；首报 2.11 + 6.84 + 3.73 = 12.68 为重复相加。33.80 s 是 12 页页耗时之和；首页 input begin → 末页 terminal 34,000 ms；整批墙钟 null（驱动未记录）。事件时钟 `GetTickCount64` 粒度 15.625 ms：单请求窗口 ±15.6 ms，68 个窗口之和的量化误差均摊到几 ms；pages.jsonl 的页耗时为 `perf_counter_ns` 亚毫秒。CPU 峰值 RAM 未测（null） | 整批墙钟无记录 |
| **P1** 白边三方比较 | 分开 O vs T（仅平移记录）、O vs W（真实加白）、T vs W，各列原始字节相同、按已声明图片规则规范化后相同、语义等价、两者都正确 | 见 §3 白边表：O vs T 5 / 6 → 规范化 6 / 6、语义 6 / 6、都对 5 / 6；O vs W 3 / 6、3 / 6、6 / 6、5 / 6；T vs W 3 / 6、3 / 6、6 / 6、5 / 6。首报的 3 / 6 只对应 T vs W 规范化后一项 | 语义等价按判定指纹（状态、各错误列表、逆序数），不含原始字节计数 |
| **P1** 追溯 | 按 Git 列采集到 measured 的全部提交、完整 SHA 与改动文件；说明模板族目检范围、D2–D4 变体覆盖与漏测原因；命令中的适配器标识改为 `$env:HD_LUID` | 见 §3 追溯表：采集后共 8 个提交（首报清单第 7–12 项含采集提交，排除后 5 项；本轮 +1 代码 +2 报告）。目检：首轮**未目检**模板族框叠图（TASK §3.2 要求每族至少一对原图及变体）；本轮只看了两张表格裁图（无线、有线各一），其余 10 页仍未目检。D2–D4 变体覆盖：首轮自造块只跑原图 × 2 种检测器顺序；本轮补跑 5 个变体 × 2 顺序（D2/D3 120 页模式：错→对 10、对→错 0、未变 110；D4 60：5 / 0 / 55），P1 的顺序效果在 5 个变体上一致（逆序 21 → 0、9 → 0）；漏测原因是首轮实验只按原图几何设计。旋转变体上 E0/E3 各有 12 / 24、6 / 12 页漏块（自造块只有外接框无四角点，对齐失败，非规则效果；实机轨迹带四角点无此问题）。首报正文含适配器 LUID 原值，已披露 | 模板族目检仍不完整 |

## 3. 配对结果

### 模拟器与独立真值

| CPU 集合 | 计划图数 | 实际模板族 / 来源页 / 变体 | 尝试 / 拒绝 / 入集 | 独立抽查对数 / 问题 | 用时 s / 图每秒 / RAM 峰值 MiB / 磁盘 MiB |
|---|---:|---|---|---:|---|
| smoke | 12 | 1（dev 族）/ 6（S0）/ 2（原图、左加白） | 12 / 0 / 12 | 6 个标注恢复 + 结构质检，0 问题；重生成 12/12 像素与规范 GT 一致（本轮 regen 复核 12/12） | 0.35 / 34.1 / null / 1.2 |
| dev | 120 | 1（dev 族）/ 24（D1–D4）/ 5 | 120 / 0 / 120 | 24 个标注，0 问题（本轮修订裁判复核 0 问题）；重生成 120/120 | 4.27 / 28.1 / null / 12.3 |
| reserve | 120 | 1（结构不同的 reserve 族）/ 24（R1–R4）/ 5 | 120 / 0 / 120 | 裁判汇总：24 个标注（同一执行端，内部自检）恢复 + 结构质检 0 问题（本轮复核 0）；重生成 120/120；近重复跨集 0、重复内容 0、同像素异标签 0 | 4.29 / 28.0 / null / 12.2 |

RAM 峰值未单独插桩（null）。标注者即执行端本人；reserve 为内部自检，不是盲测。独立样本只按来源计：6 个检查来源。

### 同一批输入，比较干预（E0–E4，修订裁判，探索性复评）

E0：V 通过；A 回放 12/12、B 回放 12/12 与实跑 Markdown 逐字节相同；guard：网络 0、权重 0、成品/GT 目录 0、子进程 0、模型库 0。

| 路径 | 唯一改变 | 匹配块 / 正确 / 错误 | 整页全对 / 应评页 ↑ | 顺序错误 / 应评关系 ↓ | 相对 E0 |
|---|---|---|---|---|---|
| E0 · P0 | 原轨迹原策略 | 70 / 68 / 2 | 10 / 12 | 0 / 46 | 与实跑逐字节、结构和终态一致 12 / 12 |
| E1 · 仅裁判 | 只纠正可对齐块的顺序 | 70 / 68 / 2 | 10 / 12 | 0 / 46 | 移动 0 块；Markdown 字节不同页 0 |
| E2 · 仅裁判 | 只替换唯一配对块的文字 | 70 / 68 / 2 | 10 / 12 | 0 / 46 | 替换 64 块；Markdown 字节不同页 7（干预已传到下游）；表格不替换，拓扑错误不变 |
| E3 · P1（冻结 `bf1d757`） | 栏感知阅读顺序，仅几何 | 70 / 68 / 2 | 10 / 12 | 0 / 46 | 移动 0 块；字节变化 0 / 12 页 |

应评关系 46 = GT 阅读序关系数之和。E4 上游诊断（12 页）：漏框 0、额外框 0、错合并 0、类别变化 0、多对多 0、截断 0、未判 0。

| 块类别 | 匹配 | 正确 | 错误 | 漏块 | 多块 | 不适用 |
|---|---:|---:|---:|---:|---:|---:|
| caption（E0） | 2 | 2 | 0 | 0 | 0 | 0 |
| footnote（E0） | 2 | 2 | 0 | 0 | 0 | 0 |
| formula（E0） | 4 | 4 | 0 | 0 | 0 | 0 |
| image（E0） | 2 | 2 | 0 | 0 | 0 | 0 |
| table（E0） | 4 | 2 | 2 | 0 | 0 | 0 |
| text（E0） | 40 | 40 | 0 | 0 | 0 | 0 |
| title（E0） | 16 | 16 | 0 | 0 | 0 | 0 |
| 合计 E0（匹配 = 正确 + 错误 + 不适用；GT 节点 70 = 匹配 + 漏块；块 70 = 匹配 + 多块） | 70 | 68 | 2 | 0 | 0 | 0 |
| 合计 E1（匹配 = 正确 + 错误 + 不适用；GT 节点 70 = 匹配 + 漏块；块 70 = 匹配 + 多块） | 70 | 68 | 2 | 0 | 0 | 0 |
| 合计 E2（匹配 = 正确 + 错误 + 不适用；GT 节点 70 = 匹配 + 漏块；块 70 = 匹配 + 多块） | 70 | 68 | 2 | 0 | 0 | 0 |
| 合计 E3（匹配 = 正确 + 错误 + 不适用；GT 节点 70 = 匹配 + 漏块；块 70 = 匹配 + 多块） | 70 | 68 | 2 | 0 | 0 | 0 |

错误原因（E0）：table_topology 2。整页全对 / 12：E0 10、E1 10、E2 10、E3 10。

| 项 | E0 应评 / 正确 / 错误 / 漏位 / 无法评 | E1 | E2 | E3 |
|---|---|---|---|---|
| 负号 | 8 / 8 / 0 / 0 / 0 | 8 / 8 / 0 / 0 / 0 | 8 / 8 / 0 / 0 / 0 | 8 / 8 / 0 / 0 / 0 |
| 小数位 | 26 / 26 / 0 / 0 / 0 | 26 / 26 / 0 / 0 / 0 | 26 / 26 / 0 / 0 / 0 | 26 / 26 / 0 / 0 / 0 |
| 数值（整数位） | 80 / 72 / 0 / 8 / 0 | 80 / 72 / 0 / 8 / 0 | 80 / 72 / 0 / 8 / 0 | 80 / 72 / 0 / 8 / 0 |
| 单位 | 60 / 52 / 8 / 0 / 0 | 60 / 52 / 8 / 0 / 0 | 60 / 52 / 8 / 0 / 0 | 60 / 52 / 8 / 0 / 0 |
| 表头→单元格绑定 | 56 / 40 / 16 / 0 / 0 | 56 / 40 / 16 / 0 / 0 | 56 / 40 / 16 / 0 / 0 | 56 / 40 / 16 / 0 / 0 |
| 合计联动 | 4 / 4 / 0 / 0 / 0 | 4 / 4 / 0 / 0 / 0 | 4 / 4 / 0 / 0 / 0 | 4 / 4 / 0 / 0 / 0 |

误加（E0，另列）：cell 10。每行五数之和 = 应评数。

逐项来源：负号 = 标注中带负号的金额（单栏 2 段、无线表 1 格、有线表 1 格 × 2 变体）；表头绑定 = 每个数据格的“上方表头 + 格内文字”，无线表每页 8 格错（库存列空、数量与单位落在“单位”下）；数值漏位 8 = 四个库存值不在期望位置；单位错 8 = 单位格位置上是数量。E2 不替换表格块，故表格相关项与 E0 相同；段落金额项在 E2 下全部正确。

| 原始字节差异类别 | 块数 | 页数 |
|---|---:|---:|
| 空白（预注册：去空白） | 7 | 5 |
| 全角 / Unicode 负号（预注册：全角→ASCII） | 6 | 4 |
| 内联数学标记 `$ … $` / `^{}`（看到结果后新增） | 6 | 4 |
| 公式替身文本（不按文字比较） | 2 | 2 |
| 合计 | 21 | 7 |

### 表格首次分歧（只读封存轨迹）

| 来源 × 变体 | 渲染与裁图 | 请求与缓存 | 原始响应（独立 OTSL 解读） | 格式转换 | 最终结果 | 首个可见分歧 |
|---|---|---|---|---|---|---|
| numeric_right_aligned × 原图 | 868×197 px（crop_shape 记为 HWC 197×868）；每行墨迹单元 1 列 ×1 行、4 列 ×4 行；横线 1；GT 文字单元 20 / 20 有墨迹、切字 0；裁图框 [66, 142, 934, 339] | `Table Recognition:`，prompt 230 / completion 93 token，usage cached 5；服务端图像编码 True、cached 5、命中 False；编码图像摘要 a45efa8fad… | 5 行 × 5 列，合并 [[0, 3, 2, 1]]，空单元 [[1, 2], [2, 2], [3, 2], [4, 2]]，标记 {'<fcel>': 20, '<lcel>': 1, '<nl>': 5, '<ecel>': 4}；摘要 ad232dc22b… | 生产 OTSL→HTML 与独立解读一致 | 拓扑期望 [5, 4, []] 实得 [5, 5, [[0, 3, 2]]]；数量值实际所在列 {'3': 4}，其上方表头 ['单位']（期望 库存）；GT 文字 20 / 20 都在输出里，数量在期望位置 0 / 4 | **raw_response** |
| numeric_right_aligned × 加白 | 869×197 px（crop_shape 记为 HWC 197×869）；每行墨迹单元 1 列 ×1 行、4 列 ×4 行；横线 1；GT 文字单元 20 / 20 有墨迹、切字 0；裁图框 [65.0, 142.0, 934.0, 339.0] | `Table Recognition:`，prompt 230 / completion 93 token，usage cached 5；服务端图像编码 True、cached 5、命中 False；编码图像摘要 3f8bebcbe4… | 5 行 × 5 列，合并 [[0, 3, 2, 1]]，空单元 [[1, 2], [2, 2], [3, 2], [4, 2]]，标记 {'<fcel>': 20, '<lcel>': 1, '<nl>': 5, '<ecel>': 4}；摘要 ad232dc22b… | 生产 OTSL→HTML 与独立解读一致 | 拓扑期望 [5, 4, []] 实得 [5, 5, [[0, 3, 2]]]；数量值实际所在列 {'3': 4}，其上方表头 ['单位']（期望 库存）；GT 文字 20 / 20 都在输出里，数量在期望位置 0 / 4 | **raw_response** |
| table_bordered_merged_header × 原图 | 863×201 px（crop_shape 记为 HWC 201×863）；每行墨迹单元 1 列 ×1 行；横线 0；GT 文字单元 18 / 18 有墨迹、切字 0；裁图框 [69, 213, 932, 414] | `Table Recognition:`，prompt 230 / completion 79 token，usage cached 5；服务端图像编码 True、cached 5、命中 False；编码图像摘要 6336914965… | 5 行 × 4 列，合并 [[0, 0, 2, 1], [0, 2, 2, 1]]，空单元 无，标记 {'<fcel>': 18, '<lcel>': 2, '<nl>': 5}；摘要 9d501d6f34… | 生产 OTSL→HTML 与独立解读一致 | 拓扑期望 [5, 4, [[0, 0, 2], [0, 2, 2]]] 实得 [5, 4, [[0, 0, 2], [0, 2, 2]]]；数量值实际所在列 {'2': 3}，其上方表头 ['数量']（期望 数量）；GT 文字 18 / 18 都在输出里，数量在期望位置 3 / 3 | **none** |
| table_bordered_merged_header × 加白 | 863×202 px（crop_shape 记为 HWC 202×863）；每行墨迹单元 1 列 ×1 行；横线 0；GT 文字单元 18 / 18 有墨迹、切字 0；裁图框 [69.0, 212.0, 932.0, 414.0] | `Table Recognition:`，prompt 230 / completion 79 token，usage cached 5；服务端图像编码 True、cached 5、命中 False；编码图像摘要 1053c3a8cd… | 5 行 × 4 列，合并 [[0, 0, 2, 1], [0, 2, 2, 1]]，空单元 无，标记 {'<fcel>': 18, '<lcel>': 2, '<nl>': 5}；摘要 9d501d6f34… | 生产 OTSL→HTML 与独立解读一致 | 拓扑期望 [5, 4, [[0, 0, 2], [0, 2, 2]]] 实得 [5, 4, [[0, 0, 2], [0, 2, 2]]]；数量值实际所在列 {'2': 3}，其上方表头 ['数量']（期望 数量）；GT 文字 18 / 18 都在输出里，数量在期望位置 3 / 3 | **none** |

结论：对这份样本，重复得到同一答案（两页响应字节相同）仍把库存挂错表头；首个可见错误在原始识别响应，OTSL→HTML 转换忠实；后续若研究，只能针对识别步（固定裁图 + 表格专用识别或提示），且需要更多独立来源与正确对照。

### 裁判版本并排（同一轨迹，各自配套 GT）

| 裁判版本 | 提交 | 配套 GT 像素 = 封存页 | E0 匹配 | 可比文本块（原始字节相同） | 整页全对 | 文字错 / 关键字段错 / 表格错 / 漏块 | E1 | E2 | E0 相对修订版翻转 |
|---|---|---|---:|---|---:|---|---|---|---|
| candidate_lock | `76a86aa` | 12 / 12 | 36 | 0 / 0（未统计） | 0 / 12 | 6 / 10 / 2 / 34 | 错误 ['NameError']（['E1']，null） | 错误 ['TypeError']（['E2']，null） | 10 页 |
| first_review | `4cca401` | 12 / 12 | 70 | 43 / 64 | 10 / 12 | 0 / 0 / 2 / 0 | 移动 0，Markdown 字节不同页 0 | 替换 64，Markdown 字节不同页 7 | 0 页 |
| revised | `e6d7368` | 12 / 12 | 70 | 43 / 64 | 10 / 12 | 0 / 0 / 2 / 0 | 移动 0，Markdown 字节不同页 0 | 替换 64，Markdown 字节不同页 7 | 0 页 |
| revised_strict | `e6d7368` | 12 / 12 | 70 | 43 / 64 | 6 / 12 | 6 / 6 / 2 / 0 | 移动 0，Markdown 字节不同页 0 | 替换 64，Markdown 字节不同页 7 | 4 页 |

修订版分数为**探索性复评**：裁判与 GT 在首轮结果之后变更——内联数学定界符 `$ … $` 删除、`X^{n}` → `Xⁿ`（dbf4e2a，候选锁定版没有；仅此一项决定 4 页 6 块的判定）；`%` / `°C` / 单位前的空格删除（dbf4e2a；对判定无影响，预注册的去空白已覆盖）；`amounts()` 把 Unicode 负号与各种横线计为负号（dbf4e2a；冻结版 `norm()` 已把它们映射为 ASCII，此处只是补齐键字段提取）；`vision_footnote` 归入 footnote 类（候选锁定版为 aside，GT 的 footnote 块永远无法对齐）；GT 框改为紧贴渲染框而非布局单元（d0f80ad；候选锁定版用单元宽框，匹配 36/70）。预注册（prereg.json）只声明了主指标与次级指标名（sign / decimal / unit / header binding / sum），未声明任何表示归一化；冻结版 norm() = NFKC + 全角→ASCII + 去空白，足以等价 21 处字节差异中的 13 处（去空白 7、全角/负号 6），公式替身 2 处不按文字比较，其余 6 处内联数学标记依赖事后新增规则。

### 同一策略跨扰动（按来源计，6 对）

| 同一策略跨扰动 | 两者全对 | 仅原图对 | 仅变体对 | 两者都错 | 未判 |
|---|---:|---:|---:|---:|---:|
| P0 · 真实加白（原图 vs 左加白 10%） | 5 | 0 | 0 | 1 | 0 |
| P1 · 真实加白（同 6 对） | 5 | 0 | 0 | 1 | 0 |

| 比较（6 对同源） | 原始字节相同 | 按已声明图片规则规范化后相同 | 语义等价（判定与错误计数相同） | 两者都正确 |
|---|---:|---:|---:|---:|
| O vs T（原图 vs 仅平移记录） | 5 / 6 | 6 / 6 | 6 / 6 | 5 / 6 |
| O vs W（原图 vs 真实加白） | 3 / 6 | 3 / 6 | 6 / 6 | 5 / 6 |
| T vs W（仅平移记录 vs 真实加白） | 3 / 6 | 3 / 6 | 6 / 6 | 5 / 6 |

O = original page Markdown; W = real left +10 % white page Markdown (same source); T = the original's record with boxes shifted by the same 100 px and the canvas widened, pixels unchanged, re-sealed and replayed (A)。

受控平移（只平移记录坐标、像素不变，经 `shift_run` 重封、V 通过、A 回放，96 个对象）与真实加白对比：按图片规则规范化后相同 3 / 6（numeric、bordered、twocol），不同 3 / 6（dialogue 第 4 行、single_column 第 2 行、text_image_formula 第 7 行），差异为表示层（见字节差异表）。

### 自造块 S（CPU，无轨迹）

| 分组 | 错→对 | 对→错 | 错→另一错 | 未变 | 未判 | 总数 | 备注 |
|---|---:|---:|---:|---:|---:|---:|---|
| D2+D3 E0→E3，原图 × {gt, ysorted} | 2 | 0 | 0 | 22 | 0 | 24 | 仅 twocol_span_title 在 ysorted 下（逆序 21 → 0） |
| D4 E0→E3，原图 × {gt, ysorted} | 1 | 0 | 0 | 11 | 0 | 12 | D4 未用于写 P1 |
| D2+D3 E0→E3，5 变体 × 2 顺序（本轮补） | 10 | 0 | 0 | 110 | 0 | 120 | 每变体 2 / 24，与原图一致 |
| D4 E0→E3，5 变体 × 2 顺序（本轮补） | 5 | 0 | 0 | 55 | 0 | 60 | 每变体 1 / 12 |
| 显式合成负控：并排对话 D4 E0→E3 | 0 | 1 | 0 | 0 | 0 | 1 | 逆序 0 → 12（保留的反例） |

E0→E1 自造块：D2+D3 2 / 0 / 22，D4 1 / 0 / 11（与 E0→E3 相同：顺序神谕能挽回的恰是 P1 修好的）。

### R · 实机检查页配对分桶

| 分组 | 错→对 | 对→错 | 错→另一错 | 未变 | 未判 | 总数 |
|---|---:|---:|---:|---:|---:|---:|
| 12 条封存轨迹 E0→E3（修订裁判） | 0 | 0 | 0 | 12 | 0 | 12 |
| 同上 E0→E1 | 0 | 0 | 0 | 12 | 0 | 12 |
| 同上 E0→E2 | 0 | 0 | 0 | 12 | 0 | 12 |

### 0.9B 调用与资源

| 类别 | 唯一区域 | 确认正确 / 错误 / 未知 | 逻辑请求 = HTTP 尝试 | 首遍 / 完整命中（已证明） | 首遍 ms | 命中 ms | 可归属 ms | 占 7,361 ms | 占页耗时之和 33.80 s |
|---|---:|---|---:|---|---:|---:|---:|---:|---:|
| paragraph_title | 16 | 16 / 0 / 0 | 16 = 16 | 11 / 5（5） | 1,032.0 | 156.0 | 1,188.0 | 16.14% | 3.52% |
| text | 40 | 40 / 0 / 0 | 40 = 40 | 37 / 3（3） | 4,377.0 | 110.0 | 4,487.0 | 60.96% | 13.28% |
| table | 4 | 2 / 2 / 0 | 4 = 4 | 4 / 0（0） | 1,125.0 | 0.0 | 1,125.0 | 15.28% | 3.33% |
| display_formula | 2 | 2 / 0 / 0 | 2 = 2 | 1 / 1（1） | 62.0 | 31.0 | 93.0 | 1.26% | 0.28% |
| formula_number | 2 | 2 / 0 / 0 | 2 = 2 | 2 / 0（0） | 110.0 | 0.0 | 110.0 | 1.49% | 0.33% |
| figure_title | 2 | 2 / 0 / 0 | 2 = 2 | 2 / 0（0） | 124.0 | 0.0 | 124.0 | 1.68% | 0.37% |
| image | 2 | 2 / 0 / 0 | 0 = 0 | 0 / 0（0） | 0.0 | 0.0 | 0.0 | 0.00% | 0.00% |
| other | 2 | 2 / 0 / 0 | 2 = 2 | 2 / 0（0） | 234.0 | 0.0 | 234.0 | 3.18% | 0.69% |
| 合计 | 70 | 68 / 2 / 0 | 68 = 68 | 59 / 9（9） | 7,064.0 | 297.0 | 7,361.0 | 100.00% | 21.78% |

image 块 2 个按设计不发请求（N/A）。重试 0，失败 0，无法归属请求 0。纯后处理实际少发请求 = 0。

逐请求对账：客户端请求 68 = 服务端任务 68 = 已对接 68；首遍（图像编码、仅系统前缀 5 token 复用）59；完整提示缓存命中 9，其中以「同摘要编码图像 + n_past = n_tokens」逐请求证明 9；更长前缀复用 0；未知 0；同摘要图像在前但未命中 0。客户端窗口 − 服务端窗口：最小 -3.1 ms（release 行在响应发出后才记录），最大 21.9 ms。服务端总计（R003 审计）：请求开始 68、图像编码 59、完整命中 9、prompt eval 2,896.1 ms、eval 3,553.4 ms、驱逐 null。缓存类型：llama-server prompt cache (KV reuse of an identical prefix incl. image embeds; generation still runs; client-side the only cache is PaddleX's own image skip, not observed here)。

原本正确且代价最高的块（修订后，table 两区域因判错不再列入）：p000 r0 `paragraph_title` 343 ms（冷启动首页）、p007 / p006 r2 `table`（有线表）266 / 265 ms、p004 r1 / r2 `text` 各 172 ms。可见筛选条件 `label = table ∧ 裁图宽 ≥ 800 px` 的误接管反例正是同条件的两张无线表——首报把它们列为“已确认正确且代价最高”，是本轮改正的错误之一。

| `text` 切片 | 请求 | 确认正确 | 错误 | ms | 其中完整命中 |
|---|---:|---:|---:|---:|---:|
| 调用前可见 · single_line | 20 | 20 | 0 | 1,534.0 | 3 |
| 调用前可见 · multi_line | 20 | 20 | 0 | 2,953.0 | 0 |
| 调用前可见 · full_hit | 3 | 3 | 0 | 110.0 | 3 |
| 调用前可见 · first_pass | 37 | 37 | 0 | 4,377.0 | 0 |
| 事后（需读识别结果） · plain_text | 12 | 12 | 0 | 705.0 | 3 |
| 事后（需读识别结果） · digits_or_units | 28 | 28 | 0 | 3,782.0 | 0 |
| 事后（需读识别结果） · digits | 28 | 28 | 0 | 3,782.0 | 0 |
| 事后（需读识别结果） · unit_or_symbol | 22 | 22 | 0 | 3,079.0 | 0 |

调用前可观察的只有 label、裁图尺寸、墨迹占比；“是否含数字 / 单位 / 符号”必须读识别结果，只能作事后切片。可能误接管的反例：(1) 22 个含单位或符号的 text 请求——严格口径下 4 页因表示层差异翻错，小模型漏 `%`、`°C` 或负号的风险正落在这类内容；(2) 单行 20 个请求里 3 个本身是缓存命中，省掉的只是图像编码与 prompt eval（31–47 ms / 次），生成仍逐 token 运行。

| 页耗时之和的分解（事件时钟，12 页合计） | ms | 占 33.80 s |
|---|---:|---:|
| 版面检测（layout begin→ok） | 19,516.0 | 57.74% |
| 选块 + 裁图 + 编码（layout ok→首个请求） | 6,094.0 | 18.03% |
| 0.9B 请求首遍（Σ 请求窗口） | 7,064.0 | 20.90% |
| 0.9B 请求完整命中（Σ 请求窗口） | 297.0 | 0.88% |
| 请求之间的管线间隙 | 280.0 | 0.83% |
| 解析 + 组装 + 排序 + 序列化 + 终态（末响应→terminal） | 422.0 | 1.25% |
| 页内图像加载（input begin→layout begin） | 47.0 | 0.14% |
| 页计时边界残差（pages.jsonl ms − 事件窗） | 77.5 | 0.23% |
| 合计 | 33,797.5 | 100.00% |

非请求时间 26,436.5 ms = 上述除两行请求外之和 26,436.5 ms（闭合）。页间（terminal→下一页 input begin）另计 280.0 ms，在页计时边界之外；首页 input begin → 末页 terminal 34,000.0 ms。整批墙钟：null（not recorded by the capture driver; only the per-page sums, the perf_counter milestones and the event-clock window are on record）。时钟：time.monotonic_ns() of the R003 recorder = GetTickCount64 on this host, resolution 15.625 ms (time.get_clock_info('monotonic'))；time.perf_counter_ns() in attempt(): sub-millisecond (pages.jsonl ms)。every event interval is a multiple of ~15.6 ms (15/16/31/32/62/63 ms); one request window carries ±15.6 ms, a stage boundary ±15.6 ms; the sums over 12 pages / 68 windows average down to a few ms; the residual row is this quantisation, not work。未插桩：版面检测内部（CPU 推理 / 预处理）、裁图内部、PaddleX 每请求开销的细分——只报告边界，不归给 CPU 或 GPU。

| 范围 | 尝试 / 成功 / 失败 | 墙钟 s / 页每秒 | P50 / P95 ms | 专用显存 MiB 空闲 / 常驻 / 热峰 / 全程峰 | 0.9B 请求每页 / 回退数 |
|---|---|---|---|---|---|
| B0 既有可比对照 | null | null | null | null（本轮无 B0，预算不允许额外运行） | null |
| B1 实机采集，无预热，含记录开销 | 12 / 12 / 0 | 33.80（页耗时之和，非墙钟）/ 0.355 | 2,719.9 / 3,301.1（全部）；热页 2,711.9 / 2,917.3 | 1,094.8（空闲中位）/ 常驻 null（单遍无法区分加载与常驻）/ 3,875.8 热峰 / 3,875.8 全程峰，相对空闲 +2,781.0 | 5.67（68 ÷ 12）/ 0 |
| 离线各版本（E0–E3 回放、自造块、版本对比） | 12 + 12 + 12 + 12 + 120 + 60 | 不适用 | 不适用 | 不适用 | 模型 0、网络 0 |

可复算公式：`可归属 ms = Σ(response.mono_ns − request.begin.mono_ns) ÷ 1e6`，按每个逻辑请求的最后一次成功尝试；失败计时无（0 失败）；显存采样周期 100 ms（中位 100.4），最大空档 101.1 ms，活动采样 413、空闲 50，无告警。

| 区段（共同原点 = 服务进程启动前的 perf_counter） | s |
|---|---:|
| 服务进程启动 → 就绪（`server_ready_s`） | 2.108 |
| 管线构建（`pipeline_ready_s` 6.839 − 就绪） | 4.731 |
| 首页含台账预留 / 结清（`cold_first_output_s` 10.659 − 6.839） | 3.820 |
| 其中首页页计时边界内（pages.jsonl） | 3.732 |
| 其中边界外（台账预留 + 结清，按代码；未再插桩） | 0.088 |
| 合计 = `cold_first_output_s` | 10.659 |

首报把累计值当分段相加（12.68 s ≠ 10.66 s）：`pipeline_ready_s` 是累计里程碑，首页段应为 10.659 − 6.839。CPU 峰值 RAM：未测（null，未插桩）。

### H · R003 公开页旧轨迹（只读，无 GT，只报差异）

7 页 verify_ok、replay_ok、model_calls 0；p004（真实双栏）P1 会移动 0 / 34 块；p005（旋转 90° 竖排）P1 会移动 34 / 34 块——只说明风险，不是准确率。

### 追溯

| # | 提交 | 主题 | 改动文件 |
|---|---|---|---|
| 1 | `8e903f1f108dc4a9338e488c9564cf2abe01b1b2` | Fix the E1 judge helper on real traces (free variable in the sort key; moved-block count now com… | `scripts/r004/experiments.py` |
| 2 | `88356b6984ff4682687197a0c3e1c6d6f50ca78a` | Match E2 on the A bundle and apply the text replacement through the B bundle (parsed blocks are … | `scripts/r004/check.py`, `scripts/r004/experiments.py` |
| 3 | `d0f80adc73be0d696654d2d047005a98e4c46fd8` | Ground truth boxes are the actual render (ink) boxes, with the layout cell kept as cell_bbox | `scripts/r004/__main__.py`, `scripts/r004/judge.py`, `scripts/r004/sim.py`, `tests/test_r004_judge.py`, `tests/test_r004_rules.py` |
| 4 | `dbf4e2a9b0e5dd57b90860af695a6758f9c65ca0` | Judge fixes found on the sealed capture | `scripts/r004/experiments.py`, `scripts/r004/judge.py`, `scripts/r004/sim.py`, `tests/test_r004_judge.py` |
| 5 | `4cca401285531ff13ae51ce0bb483be1516b53f5` | Keep counts, buckets, E4, shift and cost in results.json but drop per-page expected/got values a… | `scripts/r004/summarize.py` |
| 6 | `15a1215124696f7881be0bfb501386319130d36f` | Record the R004 review and de-identified results | `reports/r004/REVIEW.md`, `reports/r004/results.json` |
| 7 | `e2b1a9089dce7349ff2789a4f0a4c317c886151f` | Cite the committed (LF-normalised) results.json digest in the review | `reports/r004/REVIEW.md` |
| 8 | `e6d73682c24012ebe32c013557d2e82398fed6e6` | Second-round offline re-check of the sealed capture (zero new model calls) | `scripts/r004/__main__.py`, `scripts/r004/check.py`, `scripts/r004/cost.py`, `scripts/r004/experiments.py`, `scripts/r004/judge.py`, `scripts/r004/report.py` … |

采集提交 `4e753bf923cb8bb4c16c5afe668c6caa08c07a83` 之后共 8 个提交（首报清单列第 7–12 项、含采集提交；排除采集提交后 5 项 + 本轮新增）。采集路径 未变：`git diff --stat 4e753bf <measured> -- scripts/r004/capture.py scripts/r003 scripts/r002_baseline.py scripts/r002_memory.py scripts/r004/rules.py scripts/r004/ledger.py config/r004/slots.json config/r004/prereg.json config/r004/candidate.json config/r004/assembly_template.json prompts` → (empty)。

## 4. 本轮验收

| 检查 | 判据与实测证据 | 通过 / 未通过 / 未测 |
|---|---|---|
| 可复现、结构、几何 | 重生成 smoke 12/12、dev 120/120、reserve 120/120（regen.json）；54 个标注经独立实现恢复全部一致；QC 三个分组 0 问题（本轮修订裁判复核）；白边逆投影误差为零，缩放与旋转按四角点逆投影（裁判测试 23 页 × 3 变体 IoU = 1）；版本对比中三个提交的模拟器重生成 GT 像素均 = 封存页 12 / 12 | 通过 |
| 真值与隔离 | 跨集重复 0、近重复 0、同像素异标签 0；E3 guard 子进程唯一读根为剪裁轨迹（GT 目录打开 0、裁判目录 0、权重 0）；A/B 回放 guard 全 0；本轮所有新命令（check、versions、historical、selfmade、report、testrun）无模型、无网络 | 通过 |
| 故障注入（修订裁判） | 漏负号 12/12、小数点偏移 12/12、单位错 9/9、表头串列 9/9、跨栏错序 23/23、删末段 23/23、漏图 4/4、错绑图片 4/4（与首报相同，`test_r004_judge` 19 项通过）；本轮新增：框匹配但拓扑错 → 块判错、换错表头 → 绑定项判错、漏负号 → sign 项判错、E1/E2 回归、归一化安全/不安全各例、OTSL 读取器、缓存对接、时间预算闭合、台账保护矩阵 | 通过 |
| 防止空解 | 空输出 → `blank_output`；恒定输出两次相同但判错；复制上页 → 块为空判错；错配页 → 全部漏框；推理失败按错计 | 通过 |
| 报告与 JSON 同源 | §3 的 12 张统计表由 `scripts.r004.report` 从 results.json 渲染，`test_every_generated_table_appears_verbatim_in_the_review` 要求逐字出现在本文 | measured 提交上 184 项：183 通过、0 失败、1 跳过（该测试在旧 results.json 无表名时跳过）；报告提交后在最终 head 复跑 184 / 184（§5） |
| 独立复核（像素先于预测） | 未做；本轮只目检两张表格裁图 | 未测 |
| reserve 盲测 | 同一执行端生成与质检，内部自检；未送模型 | 未测（非盲测） |
| 模板族框叠图目检 | 首轮与本轮均未按族产出并查看 | 未测 |

## 5. 复现与原始证据摘录

```powershell
# 在 HeuristicDoc-R004 worktree 根目录、干净已提交树（measured e6d7368）上执行；私有位置只经环境变量绑定。
$Orig = $env:HD_ORIG; $Repo = $env:HD_ROCM_REPO; $Luid = $env:HD_LUID; $env:HD_LEDGER = Join-Path $env:HD_EXP_ROOT 'ledger\r004-budget.sqlite3'
$P = Join-Path $Orig '.venv-b0\Scripts\python.exe'; $M = @('-B','-X','utf8','-m','scripts.r004')
& $P -B -X utf8 -m scripts.r004.testrun --out runs/r004/tests.json                                # 184 项：183 通过、0 失败、1 跳过（报告表格一致性：旧 results.json 无表名）；退出码 0；报告提交后在最终 head 复跑 184 / 184
& $P @M check --run runs/r004/b1-check --sim runs/r004/sim --out runs/r004/check-r2 --rule P1 --candidate-commit 76a86aacda60d599a3308aab3a90577219605b71   # V/A/B、E0-E4、块级判定、逐项字段、表格分歧、缓存账本、时间预算、白边三方；退出码 0
& $P @M versions --run runs/r004/b1-check --sim runs/r004/sim --replay-a runs/r004/check-r2/replay-a --replay-b runs/r004/check-r2/replay-b --e3 runs/r004/check-r2/e3 --scratch runs/r004/versions-scratch-r2 --out runs/r004/versions.json --candidate-lock 76a86aacda60d599a3308aab3a90577219605b71 --first-review 4cca401285531ff13ae51ce0bb483be1516b53f5 --head (git rev-parse HEAD)   # 三个裁判版本 + 严格表示；退出码 0
& $P @M historical --run $env:HD_R003_EXAMPLES_RUN --out runs/r004/historical-r2                 # 公开页只读；退出码 0
& $P @M selfmade --sources D2,D3 --out runs/r004/selfmade-p1.json --variants all                  # E0→E3 2/0/22；五变体 10/0/110；退出码 0
& $P @M selfmade --sources D4 --out runs/r004/selfmade-p1-d4.json --variants all                  # E0→E3 1/0/11；五变体 5/0/55；退出码 0
foreach ($s in 'smoke','dev','reserve') { & $P @M qc --split $s --sim runs/r004/sim --out "runs/r004/qc-$s.json" --unlock 'judge-stage' }   # 退出码均 0
& $P @M sim --split smoke --out runs/r004/regen --regen-check --unlock regen                     # 12/12；退出码 0
& $P @M ledger status                                                                          # 12 / 0，remaining 0；退出码 0
& $P @M summarize --sim runs/r004/sim --runs runs/r004 --out reports/r004/results.json --base ef380710241c3aee7868676cbcc9687c2aba0cae --measured e6d73682c24012ebe32c013557d2e82398fed6e6 --status PARTIAL --p1-freeze bf1d7577fcaa2d22e1aa33e5734616e91bda7c71 --candidate-lock 76a86aacda60d599a3308aab3a90577219605b71 --ledger $env:HD_LEDGER --capture runs/r004/check-r2 --historical runs/r004/historical-r2 --versions runs/r004/versions.json --selfmade-variants runs/r004/selfmade-p1.json --tests runs/r004/tests.json --supersedes e2b1a9089dce7349ff2789a4f0a4c317c886151f --first-review-measured 4cca401285531ff13ae51ce0bb483be1516b53f5   # 退出码 0
& $P -B -X utf8 -m scripts.r004.report --results reports/r004/results.json --out runs/r004/report-tables.md   # 本文 §3 的 12 张表；退出码 0
# 实机（历史记录，禁止重复消耗额度）：采集命令见首报，本轮未执行；台账 12 / 12，remaining 0，无越界
```

```text
# 台账（只读 status）：new_dev_attempts 12  failed 0  refused {}  remaining 0  anomalies {prior_unknown: false, stale_runner_locks: 0, runner_active: false}
# 现台账 meta：created 08:49:45  reconciled 08:49:46  prior_unknown 0  sealed 1；12 条尝试全部 run_id b1r4-6c8f3b9800、state ok、08:50:36–08:51:07
# check-r2：E0 verify_ok true；assembly {rows 12, ok 12, model_calls 0, network_calls 0}；response 同；live_identical 12 / 12（A 与 B）
# E3 guard（每页相同）：{network_attempts 1, process_spawns 3, model_lib_import_attempts 1, model_lib_probes 10, outside_opens 0, judge_opens 0, weight_opens 0}（PaddleX 导入期环境探测，均被拦截）
# 块级：total {matched 70, correct 68, wrong 2, missing 0, extra 0}；table {matched 4, correct 2, wrong 2}
# 逐项字段 E0：sign 8/8  decimal 26/26  value 72/80（漏位 8）  unit 52/60（错 8）  header 40/56（错 16）  sum 4/4；误加 cell 10
# 缓存：client 68 = server 68 = joined 68；first_pass 59；full_hit 9（proven 9：text 3、paragraph_title 5、display_formula 1）；prefix_reuse 0；unknown 0；same_image_earlier_not_hit 0
# 成本：total {unique_regions 70, confirmed_correct 68, confirmed_wrong 2, logical_requests 68, http_attempts 68, retries 0, attributable_ms 7361.0, unattributable 0}；server {request_starts 68, image_encoded 59, full_cache_hits 9}
# 时间预算：page_ms 33,797.5 = layout 19,516 + select_crop_encode 6,094 + requests_first_pass 7,064 + requests_full_hit 297 + between_requests 280 + post 422 + load 47 + residual 77.5；non_request 26,436.5 = decomposed 26,436.5
# 里程碑：2.108 + 4.731 + 3.820 = 10.659 s；首页边界内 3.732 + 边界外 0.088
# 表格分歧：numeric × {原图, 加白} first raw_response（crop ok 20/20，conv true）；bordered × {原图, 加白} first none；无线表两页响应摘要相同 ad232dc22b…，编码图像摘要 a45efa8fad… ≠ 3f8bebcbe4…
# 裁判版本：candidate_lock E0 0/12 matched 36 missing 34 text 6 key_field 10 table 2；E1 NameError ×12；E2 TypeError ×12 | first_review = revised：10/12，70，43/64，flips 0 | revised_strict：6/12，flips 4
# 字节差异 21：whitespace 7、fullwidth_or_minus 6、inline_math_markup 6、formula_stand_in 2、other 0
# 白边：O_vs_T 5/6 raw、6/6 norm、6/6 sem、5/6 both；O_vs_W 3/6、3/6、6/6、5/6；T_vs_W 3/6、3/6、6/6、5/6
# 自造块五变体：D2+D3 E0→E3 {10, 0, 0, 110, 120}；D4 {5, 0, 0, 55, 60}；rotate 漏块页 E0 = E3 = 12/24、6/12
# historical：verify_ok true，replay_ok true，model_calls 0；p004 P1_would_move 0/34；p005 34/34
# 测试：184 discovered，183 passed，0 failed，1 skipped（ReportConsistencyTests，最终 head 复跑 184 / 184）；ledger 23 + 7（本轮）、r004_revise 25、judge 19、rules 16、capture 3
# 台账保护（tests.test_r004_revise.LedgerProtectionTests）：lost→ledger_missing；redirect-missing→ledger_missing；redirect-copy→duplicate；re-init→ledger_exists；race init → 1 WON；race reserve → WON/REFUSED/REFUSED，(11, 1)；lost→re-init→no reconcile → remaining 12（缺口，已断言）
```

统计来源：smoke/dev/reserve 行来自 `manifest-*.json`、`qc-*.json`、`regen.json`；采集行来自 run.json / pages.jsonl / seal.json；E0–E4、块级、逐项、表格分歧、缓存、时间预算、白边、切片、追溯来自 `check-r2/check.json`；版本来自 `versions.json`；自造块来自 `selfmade-p1*.json`；公开页来自 `historical-r2/historical.json`；测试来自 `tests.json`；台账来自 SQLite 只读 status。原始轨迹、裁图、逐页预测、服务端日志与版本对比的逐页行只留本机。results.json SHA-256 0a12e1230cfadebe54ea37958d6b718f082903c72d251bfe5cd2bac2ab0a047c（Git 规范化为 LF 后的提交 blob，measured e6d7368 上生成）。

## 6. 失败与反例

**稳定但错（唯一自然失败）**：`numeric_right_aligned` 原图与左加白两页输出同一错误拓扑（5 行 × 5 列、`库存` 列空、`单位` 表头跨 2 列）。输入条件：无线右对齐 4 列表，表头下划线 1 条，每数据行 4 个墨迹单元，列 1 右缘 x≈420、列 2 墨迹起 x≈599（右对齐留下约 180 px 空白），裁图框 [66,142,934,339]（原图）。期望 5 行 × 4 列无合并；实际 5 × 5，`<fcel>`×20、`<lcel>`×1、`<ecel>`×4。首次分歧：原始响应（裁图与转换均排除）。影响 2 / 12 页、1 / 6 类；表头绑定项 16 / 56 错。重试 0；加白页裁图宽 1 px 之差且非缓存命中，模型重读后响应字节相同——重复得到相同答案。仍不能排除：模型内部把空白当列界的解释（未观测）；只有这一个来源，不能推断同类版式普遍出错。

**统计口径错误（首报，本轮改正）**：(1) 把“几何匹配”当“确认正确”（70 / 70）并把两张判错的无线表列为“已确认正确且代价最高的块”；(2) 成本表各类别缓存命中 0 次，实为 9 次且集中在加白页；(3) 把累计里程碑 `pipeline_ready_s` 当分段相加（12.68 ≠ 10.66）；(4) 3 / 6 只对应 T vs W 一项比较；(5) 命令中含适配器 LUID 原值。

**裁判自身缺陷（本轮新发现）**：`AMOUNT` 正则把四位数无千分位拆成两段且负号挂错；只在比较两侧同样误解析时无影响，逐项字段统计不能用它，已修并加测试；版本对比证明无页面判定依赖它。此前四项修正（GT 紧贴框、Unicode 负号、表示归一化、E1/E2 助手）保留，候选锁定版的 E1/E2 在当时不可运行。

**规则修好（仅合成）**：`twocol_span_title` 在 ysorted 下 D2 9 → 0、D3 12 → 0、D4 9 → 0 处逆序，五个变体上一致；**规则破坏**：并排对话合成负控 0 → 12 处逆序（对→错 1）；公开页 p005 会移动 34 / 34 块（无 GT，只报差异）。**真实页上规则空操作**：12 页移动 0 块。

**台账缺口**：丢失后重新 init 不经 reconcile 会恢复额度（测试断言现状）；本轮未改采集路径代码，建议 R005 前补 `capture` 的 reconcile 强制检查。

**反作弊检查**：主动注入 8 类全部检出；E3 guard 子进程 GT 不可达；A/B 回放与实跑逐字节一致；版本对比的旧代码经 `git show` 载入、不改工作树；测试与所有新命令无模型、无网络调用。

## 7. 结论与下一步

decision.action = **HOLD**，decision.module = **null**。**已验证**（合成页、6 个来源、探索性复评）：P1 撤回仍成立——实机检测器输出已是栏优先，E1 顺序神谕移动 0 块，E2 文字神谕不改判定，P1 收益只在合成 ysorted 下存在，预注册撤回条件第 2 条已触发；实机唯一的真实错误是无线右对齐表的列结构，首个可见错误在原始识别响应，裁图与转换排除；0.9B 请求 68 次 7,361 ms 全部可归属，9 次提示缓存命中逐请求证明，纯后处理实际少发请求 0；页耗时 33.80 s 中版面检测 19.5 s、0.9B 请求 7.4 s。**未验证**：真实文档上的顺序问题（实机材料只有合成页）；reserve 的任何实机表现；B0 同图对照；表格错误是否在更多独立来源上复现；简单文字专用识别器能否替代 12 个纯文字请求（705 ms，占请求时间 9.6%）。**假设被推翻**：阅读顺序不是一类可被后处理规则修复的真实错误（在可得材料上）。**保留**：默认策略不变，P0；候选 P1 撤回，保留为下一步可验证的假设。

只提一项后续实验：固定裁图的表格识别对照——收集更多独立来源的无线右对齐数字表（含有线表作正确对照），对同一裁图比较生产路径（同一 0.9B、`Table Recognition:` 提示）与一个表格专用识别器或表格专用提示，只看列数是否从 5 回到 4、库存列是否非空、表头绑定是否正确。可否决它的结果：专用识别器或提示在多个独立来源上同样给出 5 列或把数量挂到合并表头下——则限制在版式本身而非模型容量，应转向版式侧（如右对齐列的空白提示）。在此之前暂停：`task/CURRENT` 不改，不合并，不执行 R005，等待审阅。
