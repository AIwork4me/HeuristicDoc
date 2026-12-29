# R003 · 从真实推理轨迹重建一页文档（旁路记录与 A/B 回放） · 第 1 次提交

状态 PARTIAL

B1 旁路记录共 50 次正式页面尝试（链路 3、透传 2×21、故障复现 5；含预热 62 次尝试）全部封存并通过 V；对同一条轨迹，A（从已识别块组装）与 B（从原始识别响应重组）各在两个新进程独立回放，48 个 A 适用项与 50 个 B 适用项 100% 得到逐字节相同的 Markdown 和仅差绝对路径的 JSON，两进程输出字节一致，回放阶段零模型、零网络调用；3 个空页与 2 个 PEG 500 均在回放中以相同阶段、相同错误类型复现。B0↔B1 同输入 Markdown 逐字节一致 45/45，服务端请求数相同；B1 的代价是每页系统性变慢（中位 +163 ms，21 次尝试墙钟 +4.9…+7.3 s，其中记录器计时 3.05–4.12 s）。**尚不能证明**：C 全链路对照、稳健性队列、减日志模式、同文本异像素与异裁图两个缓存对照均未做。**请裁决一项**：B 对响应阶段失败的"复现"是用授予的错误事件重建异常（阶段 + 错误类型），而非重跑流水线真实的 worker 异常路径，是否接受此口径作为"失败类型一致"。

## 1. 版本与范围

| 项 | 实测记录 |
|---|---|
| 父任务、上次审阅和允许范围 | R002 / PR #1 审阅决定 PARTIAL（task/R002/REVIEW.md；R002 实测 head d9cec8077a5f13f667094229a79fb85208f4d860），授权旁路观测、故障诊断与回放，不批准合并、不启动识别器替换。本轮执行 task/R003 §2 的链路检查、透传、故障复现三个队列和 §3/§4 的轨迹契约、V/A/B 回放与负控；稳健性队列未做；正式测试预算 0 页，未重跑、未读 GT、未看逐页分数、未改阈值、参数、模型或评分器。 |
| base_sha | 600cee53bae5bd26bd4b382acf554ca7a56f8515（`task/CURRENT` = r003） |
| measured_sha | 0e1c2a627c84f70d8e910162a94cd319135b1d85 |
| 第一版与本次修改 | 代码提交 12 个（341cf045 … 0e1c2a6，见 results.json `code_commits`）。单一变量：B1 = R002 的 B0 代码路径 + 进程内旁路适配器（`scripts/r003/adapters.py`，只包裹实例属性，不改 site-packages，不替换推理路径任何环节）。采集与回放代码自 ba39cab 起未再改动，之后 4 个提交只改 V、audit、summarize 与测试。验收条件事先约定于 TASK §6，未降低。共跑五个完整周期，前四个因工具缺口废弃（原因见 §6），本报告全部数字来自第五个周期。 |
| 环境与模型 | RX 7900 XTX（LUID `0x00000000_0x00013af9`，本次启动 DXGI index 0；R002 时为 index 2，LUID 不变；同名无计数器的适配器在 index 2），驱动 32.0.32029.2010，Windows 11 build 26300，Python 3.11.18，i7-13700K；paddleocr 3.8.0 / paddlex 3.8.0 / paddlepaddle 3.2.1（布局 PP-DocLayoutV4 在 CPU）；llama.cpp b9884 HIP 服务，`llama-server.exe` SHA-256 26a27d75…77f28，每次启动日志均有 `offloaded 19/19 layers to GPU` 与 `CLIP using ROCm0 backend`；openai 3.76.1 / httpx2 2.18.4；服务参数、资源校验、管线配置与 R002 相同（配置摘要 `pipeline_sha256` 见 results.json `environment`）。 |
| 数据与协议 | smoke：R002 的 3 张合成页 + 独立 3 张预热图，先 B0 后 B1，各 1 遍。examples：R002 的 7 张公开例页（输入摘要与 R002 相同），B0 两运行、B1 两运行，各 3 遍，batch 1、并发 1，每进程独立预热。failures：R002 的 5 个正式失败页复制到隔离目录，B1 各 1 遍，原生重试不变，仅作执行路径诊断，不入开发集、不评分、不展示原文。计时边界 path-through-md-and-json-close-v1（失败尝试也计时）；显存采样 100 ms；服务日志 4 级（与 R002 锁定相同）。不同队列不合并计时与分母。 |

## 2. 上轮意见处理

| 优先级与原意见 | 采取的动作 | 实测证据和变化 | 仍未解决的部分 |
|---|---|---|---|
| P0-1 空输出检查之后才写 JSON，失败丢上下文；查三页各在哪一步丢内容 | B1 适配器在空检查之前按阶段写事件，每次尝试恰一个终态并封存；5 页在隔离目录各重现 1 次 | 三页三类（只有计数）：p000 布局模型返回 0 框 → 0 请求、0 块、长度 0；p001 1 个 text 框（置信 0.807），1 请求 1 成功响应，响应文本 0 字符 → 1 块内容为空、长度 0；p003 1 个 header 框（置信 0.897），响应 14 字符，块标签 header ∈ markdown_ignore_labels → 被忽略、长度 0。A 回放三者都在 assemble 阶段以 `ValueError: Blank Markdown` 复现（3/3）。 | 原路径继续失败，未填占位符；模型为何对 p001 输出空、对 p003 只检出页眉未解释（超出本轮范围） |
| P0-1 两个 500：区分首次请求、重试、响应格式、服务端错误与客户端异常；"重试三次"是否含首次 | httpx 钩子逐 attempt 记录 request begin / response error / request skipped；服务日志独立核对 | p002：16 框 → 16 区域（1 个图像块按 image_label 不识别，15 个请求）；r1 的 q6 attempt 1/2/3 均为服务端 HTTP 500（PEG 语法拒绝），r2 的 q7 在途中止，12 个请求注册后未发出，页面以 RuntimeError 结束；p004：86 框 → 重叠过滤丢弃 64 → 22 区域，r21 的 q42 attempt 1/2/3 均 500，其余 21 区域成功，页面 RuntimeError。attempt 从 1 起含首次；SDK 默认 max_retries=2 → 共 3 次尝试，未改动。服务端在故障复现运行记录 33 次请求开始、6 次 500 异常、4 次完整缓存命中（全部是 500 后 5 s 内的重试）。两次都是服务端拒绝，不是客户端解析失败。B 回放两者都在 response 阶段以 RuntimeError 复现（2/2）。 | 模型为何产出非 PEG 输出未解释 |
| P0-2 完整评分缺三个条件（DEV 标注、缺 5 页、评分环境） | 本轮不重跑、不补页、不改评分器；保留首次失败清单；b0-full 只读扫描 | 正式集与预测目录未触碰；全量日志重算与 R002 报告一致（见 §4） | 评分环境（Docker）本机仍不可用；真实 DEV 标注仍无 |
| P1-1 显存分项与整卡增量"一致"证据不足；1,269 ms 空档；双 DXGI 枚举 | 本轮不重算分项；重新枚举 DXGI；从 101,460 个采样重算空档 | 13af9 在 index 0（有 PDH 计数器，本轮全部运行按 LUID 选中），同名 1f6f0 在 index 2（无计数器）；>250 ms 空档恰 1 段 1,268.0 ms（采样器自报 1,268.7），>500 ms 与 >1,000 ms 也只有这 1 段；本轮 7 个短运行最大空档 100.9 ms，无告警 | 827 MiB 分项余量仍未分摊 |
| P1-2 可复现性：例图命令、failed_pages 统计、环境记录 | §5 给出全部 PowerShell 命令与退出码；`audit` 从 pages.jsonl 复算分位数；`summarize` 从封存产物生成 results.json | 全量 p50/p95：成功页 4,785.2 / 15,825.8 ms，全部尝试 4,772.6 / 15,808.8 ms（线性插值；R002 报告为 15,842.9，差 17 ms 来自分位数方法）；失败 5 次共 20,592.9 ms；页间开销 9.19 s | — |
| P2-1 先找耗时来源；缓存证据；分开测 4 级日志与低日志模式 | `audit` 按页窗口归属请求并单列无法归属数；62 条差额逐条核对；B0/B1 锁定 4 级日志比较 | 全量：30,571 次请求开始，30,509 次带图像编码，差 62；完整提示缓存命中（显式标记 `need to evaluate at least 1 token`）恰 62 次 = 4 次 500 后 5 s 内的重试 + 58 次重复提示；页窗口无法归属 47 次。透传运行 B0/B1 服务日志行数与字节相同（38,294 行、4.18 MB，174,326 B/页） | 减日志模式未测；按块类型的耗时拆分未做；同文本异像素、异裁图两个对照未做 |

## 3. 配对结果

### 3.1 采集（指标方向：时延越低越好，页/s 越高越好，显存越低越好）

| 运行 | 模式 | 来源 | 尝试 / 成功 / 失败 | P50 / P95 ms（成功尝试） | 页/s（尝试 ÷ 墙钟） | 显存 MiB 空闲 / 热峰 | 最大采样空档 ms | 记录器 s | 服务日志 MiB |
|---|---|---|---|---|---|---|---|---|---|
| link-b0-smoke | B0 | smoke | 3 / 3 / 0 | 2,102.8 / 2,168.3 | 0.4755 | 1,279.6 / 4,053.9 | 100.9 | N/A | 0.03 |
| link-b1-smoke | B1 | smoke | 3 / 3 / 0 | 2,194.2 / 2,225.3 | 0.4537 | 1,261.3 / 4,057.9 | 100.7 | 0.180 | 0.03 |
| b0-examples-1 | B0 | examples | 21 / 21 / 0 | 3,033.4 / 7,506.0 | 0.2553 | 1,261.3 / 4,087.7 | 100.8 | N/A | 3.99 |
| b0-examples-2 | B0 | examples | 21 / 21 / 0 | 3,043.4 / 7,483.7 | 0.2593 | 1,265.1 / 4,061.4 | 100.9 | N/A | 3.99 |
| b1-examples-1 | B1 | examples | 21 / 21 / 0 | 3,173.7 / 8,332.1 | 0.2377 | 1,265.1 / 4,066.4 | 100.9 | 4.120 | 3.99 |
| b1-examples-2 | B1 | examples | 21 / 21 / 0 | 3,171.4 / 8,345.5 | 0.2410 | 1,265.1 / 4,061.4 | 100.7 | 3.054 | 3.99 |
| b1-failures | B1 | failures | 5 / 0 / 5 | null / null（无成功尝试） | 0.2361 | 1,265.1 / 4,204.7 | 100.7 | 0.766 | 0.15 |

- 墙钟与可复算式：透传 B0 82.25 / 81.00 s，B1 88.33 / 87.15 s（各 21 次尝试）。页/s = 21 ÷ 88.33 = 0.2377；记录器开销占比 = 4.120 s ÷ 88.311 s = 4.67%（B1-1），3.054 ÷ 87.114 = 3.51%（B1-2）。失败尝试计时：故障复现 5 次共 21,172.3 ms，不计入成功页分位数。
- 重复波动：B0 两运行墙钟差 1.25 s，B1 两运行差 1.18 s。逐页 B1−B0（同序号）：最小 +62、中位 +163、最大 +960 ms，每一页都为正；B0−B0 为 −497 / +7 / +47 ms。因此 B1 的开销是系统性的，不是噪声。
- 分类型耗时：记录器计时只覆盖 Recorder 调用（事件写入、对象存储、schema 校验），适配器自身对裁图的 PNG 重编码与哈希不在计时器内。记录器每页均耗时 145–196 ms；按区域数（第 2、3 遍）：≤9 区域的页 24–43 ms，40–41 区域的页 340–510 ms；第 1 遍另含对象写入（40 区域页 600–700 ms）。按遍合计：B1-1 2,038 / 648 / 1,434 ms，B1-2 2,032 / 523 / 500 ms。记录器秒在采集代码相同的四个周期里为 2.97–9.82 s / 21 次（差异来自第 1 遍写对象存储的 I/O），本周期 4.12 / 3.05 s。B1−B0 墙钟差 4.9–7.3 s 中记录器计时只解释 3.05–4.12 s，其余 1.9–3.2 s 未分摊（含适配器的重编码与页时波动）。
- 显存为整卡专用显存的空闲中位与热峰，采样 100 ms，无告警。本表不含正式集，不与 R002 的 1,651 页数字比较。

### 3.2 确定性与无侵入性（指标方向：一致数越高越好）

| 对照 A ↔ B | 可比尝试 | Markdown 逐字节一致 | 终态一致 | 自然漂移 |
|---|---|---|---|---|
| b0-examples-1 ↔ b1-examples-1 | 21 | 21 | 21 | 0 |
| b0-examples-2 ↔ b1-examples-2 | 21 | 21 | 21 | 0 |
| b0-examples-1 ↔ b0-examples-2 | 21 | 21 | 21 | 0 |
| b1-examples-1 ↔ b1-examples-2 | 21 | 21 | 21 | 0 |
| link-b0-smoke ↔ link-b1-smoke | 3 | 3 | 3 | 0 |

服务端请求数（独立于 B1 记录）：B0-1、B0-2、B1-1、B1-2 各 324 次请求开始、110 次图像编码、214 次完整缓存命中；链路 B0/B1 各 6 / 6 / 0。B1 相对 B0：无新增输出差异、无缺页、无错误、无额外模型请求；新增分歧 0，自然漂移 0（B0 对 B0 也为 0）；首个分歧：未观察到。

### 3.3 回放（指标方向：一致率越高越好；回放耗时只说明可重建，不是整页加速）

| 运行 | 来源 | 模式 | eligible | attempted | matched | mismatched | failed（复现） | unresolved | 模型 / 网络调用 | 两进程字节一致 | 回放 ms/页 | 证据 B/页 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| link-b1-smoke | smoke | V | 6 | 6 | 6 | 0 | 0 | 0 | 0 / 0 | N/A | N/A | 59,330 |
| link-b1-smoke | smoke | A | 3 | 3 | 3 | 0 | 0（0/0） | 0 | 0 / 0 | 是 | 8.46 | 118,659 |
| link-b1-smoke | smoke | B | 3 | 3 | 3 | 0 | 0（0/0） | 0 | 0 / 0 | 是 | 24.91 | 118,659 |
| b1-examples-1 | examples | V | 24 | 24 | 24 | 0 | 0 | 0 | 0 / 0 | N/A | N/A | 503,708 |
| b1-examples-1 | examples | A | 21 | 21 | 21 | 0 | 0（0/0） | 0 | 0 / 0 | 是 | 5.51 | 575,666 |
| b1-examples-1 | examples | B | 21 | 21 | 21 | 0 | 0（0/0） | 0 | 0 / 0 | 是 | 9.25 | 575,666 |
| b1-examples-2 | examples | V | 24 | 24 | 24 | 0 | 0 | 0 | 0 / 0 | N/A | N/A | 503,716 |
| b1-examples-2 | examples | A | 21 | 21 | 21 | 0 | 0（0/0） | 0 | 0 / 0 | 是 | 4.82 | 575,675 |
| b1-examples-2 | examples | B | 21 | 21 | 21 | 0 | 0（0/0） | 0 | 0 / 0 | 是 | 10.17 | 575,675 |
| b1-failures | failures | V | 8 | 8 | 8 | 0 | 0 | 0 | 0 / 0 | N/A | N/A | 1,364,760 |
| b1-failures | failures | A | 3 | 5 | 3 | 0 | 3（3/5） | 0 | 0 / 0 | 是 | 1.82 | 2,183,616 |
| b1-failures | failures | B | 5 | 5 | 5 | 0 | 5（5/5） | 0 | 0 / 0 | 是 | 2.12 | 2,183,616 |

- 可回放覆盖率：smoke 3/3，examples 21/21 ×2，failures A 3/5（2 个 500 页在 A 边界之前失败，记 not_applicable，计入分母）、B 5/5。V 的尝试数含预热页（A/B 不回放预热）。
- 沙箱拦截计数（回放阶段）：网络 0、权重文件 0、成品目录 0、子进程 0、模型库 0。导入 PaddleX 期间库自身的环境探测被拦截并单列：每进程网络 1 次、子进程 3 次、模型库导入 1 次，均发生在回放开始之前。
- 允许的易变差异仅 `res.input_path` 与 `res.layout_det_res.input_path`（绝对路径），事先声明于 `scripts/r003/compare.py` 的 VOLATILE；正文、数值、坐标、表格与数组顺序必须相同。
- 证据字节/页 = (events.jsonl + objects) ÷ 尝试数（含预热）：透传约 0.50–0.58 MB，故障页约 2.18 MB（裁图像素与原始响应）。
- 首个分歧：A/B 对所有适用项均为"一致"；唯一的分歧是反作弊修订（§3.4）中预期的 parse。

### 3.4 负控与反作弊

| 项 | 结果 |
|---|---|
| 损坏副本 9 种 × 2 个运行 | 17/17 被 V 拒绝，每个都写出 ok=false 的报告。delete-object → `object missing`；corrupt-object → `object corrupted`；truncate-events / duplicate-id / cross-page-ref / truncate-failure → `events.jsonl digest/size mismatch`；tamper-seal → `seal: events digest mismatch`；tamper-manifest → `seal: manifest digest mismatch`；swap-responses（重封后摘要一致）→ 仅靠绑定检查：examples-1 4 条（载荷≠文本 ×2、parse 消费≠记录 ×2），failures 2 条（该页无 parse 事件，只有载荷绑定） |
| 缺失响应 | 终态前统一结清：注册未发出 → `request/skipped`，在途被弃 → `response/error aborted_in_flight`（同 request_id+attempt），V 要求每个 begin 都有应答 |
| 合法修订（amend） | p004 r3 响应中一个数字 1→2，重封为新输入清单：原始 seal.json 摘要不变、原始运行 V 仍通过；V 对修订副本点名两条绑定；B 回放修订副本后 p004-t1 输出改变（首个分歧 parse），其余 20 项仍一致 |
| 成品与 GT 不可见 | 回放输入目录物理不含 judge/、md/、trace/，judge_opens 0，A/B 仍 100% 重建 |
| V 的边界 | 若把两条响应的连载荷一起交换，且该页在响应阶段就失败（没有 parse 事件），V 内部没有消费方可比对，识别不到；这种副本只能由服务端日志核对 |

## 4. 本轮验收

- **R002 核对项（达标）**：设备按 LUID 重枚举并选中（DXGI 序号 2→0 已记录）；服务二进制摘要与 R002 相同（`server_sha256` 26a27d75…），资源锁沿用 `models/r002` 的 lock；服务日志 19/19 层下放、CLIP ROCm0；R002 全量 1,651 次尝试 / 1,646 页非空 / 5 页失败的清单保留，评分前提（DEV 标注、缺页、评分环境）三项均未改变，仍未评分。
- **R003 完整性（达标）**：B1 四个运行 V 全过（尝试 62 = 终态 62；每个 begin 都有应答；parse 绑定 6+324+324+5、响应载荷绑定 6+324+324+27 全部一致）。17 个损坏副本全部被拒（明细 §3.4）。
- **R003 确定性（达标）**：A 48/48、B 50/50，两次独立进程字节一致，失败分类一致（assemble/ValueError ×3，response/RuntimeError ×5），零模型与网络调用。3 张合成页与 7 页例图的成功尝试无排除（smoke 3 + examples 42 全部在表）。
- **R003 反作弊（达标）**：见 §3.4。只检验哈希或固定返回上次输出都不能通过。
- **R003 无侵入性（达标，开销单列）**：见 §3.1–3.2。B1 每页系统性 +163 ms（中位），21 次尝试墙钟 +4.9…+7.3 s（+6.0…+9.0%）；无新增差异、缺页、错误或请求。
- **四个问题**：1 空页 **已定位**；2 PEG 500 **已定位**（服务端拒绝，原生重试 3 次，含首次）；3 62 条差额 **已定位**（= 完整缓存命中 4 + 58；同裁图重复的自然对照：透传第 2、3 遍 214 次重复请求 214 次命中、0 次额外图像编码；其余两个对照 **证据不足/未做**）；4 显存与日志 **已定位**（空档 1 段；DXGI 序号变化；4 级日志锁定，减日志 **未测**）。
- **未测**：C 全链路对照（原因：本轮预算用于五个采集与回放周期；A/B 耗时不构成整页加速声明）；稳健性队列（原图/左加白/右加白 + 区域记录平移回放）；减日志对照；按块类型的耗时归属；正式评分。

## 5. 复现与原始证据摘录

```powershell
# 在 HeuristicDoc-R003 worktree 根目录执行；私有位置只通过环境变量绑定，输出不含个人路径。
$Orig  = $env:HD_ORIG          # R002 原始检出（只读）：venv、模型、数据、runs
$Repo  = $env:HD_ROCM_REPO     # PaddleOCR-VL-ROCm 检出 @1bd1f4f5
$Fails = $env:HD_FAIL_IMAGES   # 5 个正式失败页的隔离副本目录
$P = Join-Path $Orig '.venv-b0\Scripts\python.exe'
$M = @('-B','-X','utf8','-m','scripts.r003_trace')
& $P -B -X utf8 -m unittest discover -s tests -p 'test_*.py'          # 89 项通过，0 失败（退出码 0）
$Server = (& $P -B -X utf8 -c "import json;print(json.load(open(r'$Orig\runs\b0-examples\run.json',encoding='utf8'))['command'][0])")
$Common = @('--rocm-repo',$Repo,'--server',$Server,'--luid','0x00000000_0x00013af9','--hip-device','ROCm0',
            '--driver','32.0.32029.2010','--bench-id','xtx-01','--warmup-images',(Join-Path $Orig 'data\r002\warmup'),
            '--assets',(Join-Path $Orig 'models\r002'),'--port','8118')
$Smoke = Join-Path $Orig 'data\r002\smoke'; $Examples = Join-Path $Orig 'data\r002\examples\images'
# 链路检查：3 张合成页，先 B0 后 B1（退出码 0, 0）
& $P @M capture @Common --mode b0 --source smoke    --images $Smoke    --repeats 1 --out runs/r003/link-b0-smoke
& $P @M capture @Common --mode b1 --source smoke    --images $Smoke    --repeats 1 --out runs/r003/link-b1-smoke
# 透传：7 张公开例页 ×3 遍，B0 两运行、B1 两运行（退出码均为 0）
foreach ($i in 1,2) { & $P @M capture @Common --mode b0 --source examples --images $Examples --repeats 3 --out runs/r003/b0-examples-$i }
foreach ($i in 1,2) { & $P @M capture @Common --mode b1 --source examples --images $Examples --repeats 3 --out runs/r003/b1-examples-$i }
# 故障复现：5 页各 1 次，B1（5 页仍失败 → status failed_pages，退出码 1 为设计行为）
& $P @M capture @Common --mode b1 --source failures --images $Fails --repeats 1 --out runs/r003/b1-failures
# V / A / B（各在两个新进程）/ 裁判，对四个 B1 运行（退出码均为 0）
foreach ($r in 'link-b1-smoke','b1-examples-1','b1-examples-2','b1-failures') {
  & $P @M verify  --run runs/r003/$r --out runs/r003/verify-$r.json
  & $P @M replay  --mode assembly --input runs/r003/$r --out runs/r003/replay-a-$r
  & $P @M replay  --mode response --input runs/r003/$r --out runs/r003/replay-b-$r
  & $P @M compare --reference runs/r003/$r --assembly runs/r003/replay-a-$r --response runs/r003/replay-b-$r --out runs/r003/compare-$r.json
}
# 第二对独立进程
& $P @M replay --mode assembly --input runs/r003/b1-examples-1 --out runs/r003/replay-a2-b1-examples-1
& $P @M replay --mode response --input runs/r003/b1-examples-1 --out runs/r003/replay-b2-b1-examples-1
# 损坏轨迹：每个副本 verify 退出码 1 且报告 ok=false
foreach ($src in 'b1-examples-1','b1-failures') {
  $list = 'delete-object','corrupt-object','swap-responses','truncate-events','duplicate-id','cross-page-ref','tamper-seal','tamper-manifest'
  if ($src -eq 'b1-failures') { $list += 'truncate-failure' }          # 需要一个失败页
  foreach ($d in $list) {
    & $P @M damage --run runs/r003/$src --out "runs/r003/damage/$src-$d" --what $d
    & $P @M verify --run "runs/r003/damage/$src-$d" --out "runs/r003/damage/$src-$d.verify.json"
  }
}
# 合法修订（反作弊）：p004 r3 响应中第一个数字 1→2，重封为新输入清单
& $P @M amend --run runs/r003/b1-examples-1 --out runs/r003/amended --page p004 --trial 1 --region r3 --find 1 --replace 2
& $P @M verify --run runs/r003/amended --out runs/r003/verify-amended.json            # 退出码 1：点名两条绑定
& $P @M verify --run runs/r003/b1-examples-1 --out runs/r003/verify-after-amend.json   # 退出码 0：原始运行未动
& $P @M replay --mode response --input runs/r003/amended --out runs/r003/replay-b-amended
& $P @M compare --reference runs/r003/b1-examples-1 --response runs/r003/replay-b-amended --out runs/r003/compare-amended.json
# 只读审计：R002 全量日志（约 5.4 GB，流式）与各运行（退出码均为 0）
& $P @M audit --run (Join-Path $Orig 'runs\b0-full') --out runs/r003/audit-full
foreach ($r in 'link-b0-smoke','link-b1-smoke','b0-examples-1','b0-examples-2','b1-examples-1','b1-examples-2','b1-failures') {
  & $P @M audit --run "runs/r003/$r" --out "runs/r003/audit-$r" }
# 汇总 → reports/r003/results.json（退出码 0）
& $P @M summarize --runs runs/r003 --out reports/r003/results.json --base 600cee53bae5bd26bd4b382acf554ca7a56f8515 --measured 0e1c2a627c84f70d8e910162a94cd319135b1d85 --status PARTIAL `
  --captures link-b0-smoke link-b1-smoke b0-examples-1 b0-examples-2 b1-examples-1 b1-examples-2 b1-failures `
  --replayed link-b1-smoke b1-examples-1 b1-examples-2 b1-failures `
  --pairs b0-examples-1:b1-examples-1 b0-examples-2:b1-examples-2 b0-examples-1:b0-examples-2 b1-examples-1:b1-examples-2 link-b0-smoke:link-b1-smoke `
  --environment-run b1-examples-1 --failures-run b1-failures --audit-dir runs/r003 --full-audit runs/r003/audit-full/audit.json `
  --q1 已定位 --q2 已定位 --q3 已定位 --q4 已定位
```

```text
# capture 末行（runs/r003/logs/*.log）
recorded runs\r003\link-b1-smoke b1-b777425de5 failures 0 elapsed_s 6.61 recorder_s 0.18 seal d6320491…
recorded runs\r003\b1-examples-1 b1-941909064b failures 0 elapsed_s 88.33 recorder_s 4.12 seal 9c11a524…
recorded runs\r003\b1-examples-2 b1-996646d192 failures 0 elapsed_s 87.15 recorder_s 3.054 seal bc3d299f…
failed_pages runs\r003\b1-failures b1-2006cbab50 failures 5 elapsed_s 21.18 recorder_s 0.766 seal b5606735…   （退出码 1，设计行为）
# verify-b1-failures.json counts
{"ok": true, "page_attempts": 8, "terminal_error": 5, "requests": 30, "http_attempts": 34, "stage_request.skipped": 12,
 "stage_response.error": 7, "response_bindings": 27, "parse_bindings": 5, "failure_stage_assemble": 3, "failure_stage_response": 2}
# replay-b-b1-failures/replay-summary.json
{"two_processes_identical": true, "differences": [], "states": [{"failed": 5}, {"failed": 5}], "pids": [2904, 22152],
 "guard": {"network_attempts": 0, "weight_opens": 0, "judge_opens": 0, "process_spawns": 0, "model_lib_import_attempts": 0}}
# compare-b1-failures.json
assembly: eligible 3 attempted 5 matched 3 reference_failures_reproduced 3 first_divergence {}
response: eligible 5 attempted 5 matched 5 reference_failures_reproduced 5 first_divergence {}
# 负控（17/17）
verify rejects b1-failures swap-responses exit=1 expected=1 OK
  ["p004t1s10: response payload content differs from the recorded text (swapped or edited)", "p004t1s12: …"]
amend p004 r3 '1'->'2' exit=0; verify amended copy (binding named) exit=1; original seal.json unchanged OK
compare-amended.json response: eligible 21 matched 20 mismatched 1 first_divergence {"parse": 1}
# audit-full（R002 全量日志，只读流式扫描：47,970,906 行，5,427,896,094 B）
request_starts 30571  image_encoded_requests 30509  requests_minus_image_encoded 62  full_cache_hits 62
full_cache_hits_after_exception_within_5s 4  full_cache_hits_not_preceded_by_exception 58  server_exceptions 6
vram recomputed: samples 101460  gaps_over_250ms 1  max_gap_ms 1268.032
pages: p50_ok_ms 4785.2  p95_ok_ms 15825.8  p50_all_ms 4772.6  p95_all_ms 15808.8  fail_ms_total 20592.93
# 透传运行服务端（B0-1/B0-2/B1-1/B1-2 相同）
request_starts 324  image_encoded 110  full_cache_hits 214  log_bytes 4184529–4184534
```

统计来源：capture 行来自各运行的 run.json / pages.jsonl；verify 行来自 verify-*.json 的 counts；replay 行来自 replay-*/replay-summary.json；compare 行来自 compare-*.json；audit 行来自 audit-*/audit.json。各文件 SHA-256 见 results.json `captures.*.evidence_sha256` 与 `replay.*.seal`。原始轨迹、裁图、逐页预测与日志只留本机。

## 6. 失败与反例

**最小脱敏案例：PEG 500 页 p002（正式失败页之一，隔离复现）。** 输入条件：布局 16 框，16 区域进入识别；期望（按原路径）：页面失败；实际：r1 的请求 q6 在 attempt 1/2/3 都收到服务端 HTTP 500（消息为 PEG 语法不匹配，属模型输出问题），r2 在途中止，12 个请求注册后未发出，页面在 response 阶段以 `RuntimeError: Exception from the 'vlm' worker: Error code: 500 …` 结束。首次分歧：无——回放 B 从授予的错误事件（q6 三次 500）重建出相同阶段与相同错误类型（RuntimeError），没有用成品的终态文本（裁剪后的输入不含终态原因）。影响数量：2/5 复现失败页（正式集 2/1,651）。重试：SDK 默认 3 次尝试，未改上限、未关语法约束。仍不能排除的解释：模型对该裁图为何生成非 PEG 输出（三次尝试内容相同，稳定复现）。服务端一侧：故障复现运行记录 33 次请求开始、6 次 500；客户端记录 34 次发出、12 次未发出；33 − 34 = 1 次为在途被取消、服务端未记到开始的请求。

**空页反例（3 页）**：三页在三个不同位置丢失内容（无框 / 识别为空 / 全部被忽略标签过滤），见 §2 第一行；A 回放三者都在 assemble 阶段复现 ValueError，证明空检查之前的事件已足够重建。

**记录器自身的反例（本轮）**：(1) 第一轮采集中 p002 有一个请求在批次失败后才发出，`begin` 没有应答就被终态截断，V 拒绝了该轨迹；修复为终态前统一结清，本周期 late_request_hooks 为 0。(2) 第二轮负控中，重封后的"同页两块交换"在响应阶段失败的页上未被识别；V 增加了响应载荷↔文本绑定。(3) 第三轮负控中 delete-object 以退出码 1"通过"，实际是 V 读已删除对象时崩溃而非报告；已修复并要求报告 ok=false。(4) `audit` 对零成功页的运行算分位数时崩溃；已修复。四项均在废弃周期中发现，废弃周期的采集保留在本机 runs/r003-prev*，不计入本报告数字。

**负控汇总**：17/17 损坏副本被拒；合法修订 1/1 输出改变、原始封存不变。

## 7. 结论与下一步

- **已验证**：在实测的 PaddleOCR 3.8.0 / PaddleX 3.8.0 上，给定区域、裁图元数据与原始识别响应，关闭网络与模型后，真实的响应解析、区域绑定、重组与序列化代码能对 3 张合成页 + 7 张公开例页（各 3 遍 × 2 运行）+ 5 个失败页逐字节重建 Markdown（A 48/48，B 50/50），两进程一致；3 个空页与 2 个 PEG 500 的失败阶段与类型可从记录重建；B1 相对 B0 无新增差异与请求，代价是每页中位 +163 ms；V 对 9 种损坏全部拒绝。
- **未验证**：C 全链路对照；稳健性（平移与改像素）；减日志模式；同文本异像素与异裁图的缓存对照；按类型的耗时归属；正式评分。
- **假设**：未被推翻——"失败发生在哪一步"可以只靠旁路记录定位；"62 = 缓存命中"由显式日志标记证实（4 + 58），不是推断。
- **保留上一版本**：R002 B0 基线与其全部原始记录未改动；本轮所有新证据在 `runs/r003/`，原工作区、R002 产物与 PaddleOCR-VL-ROCm 未修改。
- **尚缺**：稳健性队列与 C 路径；评分环境；真实 DEV 标注。
- **建议的下一项实验（只一项）**：稳健性队列——对 3 张公开例页做原图、左加白 10%、右加白 10% 三个同源变体，B1 各推理 1 遍；(a) 真实改像素后 B 回放输出与原图输出逐字节比较，(b) 只平移区域记录（不改像素）后 A 回放输出必须与原图逐字节相同。可否决它的结果：(b) 出现任何字节差异，或 (a) 中平移后的文本块输出与原图差异率超过 B0 自身重复的差异率（当前为 0）。
- 等待审阅。不合并，不进入 R004。
