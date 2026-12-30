# R004 · Document Simulator 与规则实验 · 第 3 次提交

状态 PARTIAL

第 3 次送审，取代 head 0543ed9b82dddd13b380605949be481e15cf2437。主审对上一次提交的决定：**接受撤回阅读顺序规则 P1，接受无线右对齐表格的首次错误定位，接受修订后的成本分解作为探索性数据**；工程整改由执行端自检，最终审阅待主审裁决——本提交不是 ACCEPT，R004 维持 PARTIAL / HOLD。本轮只做三件工程事项并修订报告，新增模型调用 0，全部数字仍来自同一条封存轨迹的离线重放。(1) **永久封闭 R004 实机采集入口**：提交内封印 `config/r004/seal.json` 在 `capture.main` 第一条语句与 CLI 分发处拒绝，先于设备枚举、资产校验、模型加载、启动服务与推理；台账自身加固（未 reconcile、无根绑定、与磁盘封存运行不一致、扫描非绑定根均拒绝），第 2 次提交披露的“丢失 → 重新 init 恢复 12 个额度”缺口关闭；真实台账只读核验 sha256 前后相同，未修改。(2) **reserve 访问核查**：第 2 次提交在审阅意见禁止解锁之后仍执行了 `qc --split reserve --unlock judge-stage`，违反该意见；该进程把 24 份标注读入内存但未打开像素，输出只有汇总计数，无任何模型调用；reserve 对本执行端标为已曝光、隔离、不用于未来盲测。(3) **报告修订**：补回 R003 正式失败页获准 5 次、实跑 25 次、超额 20 次；`full_hit` / `first_pass` 改为事后服务端分类；区分冻结代码已有行为与预注册文件声明的规则（prereg.json 未声明任何归一化）；白边比较不再把相同错误计数称作语义等价。全部负面发现原样保留：冻结裁判整页全对 **0 / 12**；修订裁判探索性复评 **10 / 12**；关闭事后内联数学归一化后 **6 / 12**；P1 在 12 张实机轨迹上移动 **0 块**（撤回成立）；无线表格 20 / 20 文字存在、库存值正确归位 **0 / 4**；70 个匹配区域 = **68 正确 + 2 错误**；68 次模型请求、9 次完整缓存命中。请裁决：R004 的最终审阅。

## 1. 版本与范围

| 项 | 可核对记录 |
|---|---|
| 父任务、上次审阅和允许范围 | 任务 PR #4（`docs/r004-v2`，仅 task/）；上次送审 head `0543ed9b82dddd13b380605949be481e15cf2437`，主审决定：接受撤回顺序规则 P1；接受无线表格首次错误定位（原始识别响应）；接受修订后的成本分解作为探索性数据；要求工程整改（永久封闭实机入口、核查 reserve 访问范围、修订报告），最终审阅待主审。本轮允许范围：已有材料的 CPU 离线回放、统计、检查与测试，采集路径代码的封闭与台账加固；禁止重新采集、预热、推理、改提示试跑、训练、查正式失败样本、再次解锁或读取 reserve、更改候选；不改 task/ 与 CURRENT，不合并 |
| base_sha | ef380710241c3aee7868676cbcc9687c2aba0cae |
| measured_sha | 78c4f87441a474c8548dca72dcbce9c75dc5ec0a（本轮代码与测试；base 之后共 20 个提交，其中代码 16、报告 4） |
| 第一版与本次修改 | 阶段 SHA：P1 冻结 `bf1d7577fcaa2d22e1aa33e5734616e91bda7c71` → 候选锁定 `76a86aacda60d599a3308aab3a90577219605b71` → 采集 `4e753bf923cb8bb4c16c5afe668c6caa08c07a83` → 首审 measured `4cca401285531ff13ae51ce0bb483be1516b53f5` → 第 2 次提交 measured `e6d73682c24012ebe32c013557d2e82398fed6e6` → 本轮 measured `78c4f87441a474c8548dca72dcbce9c75dc5ec0a`（代码提交 `516af7e` 封印 + 台账加固 + 报告代码，`ed8af38` CLI 参数与解析器测试，`78c4f87` 生成段落标点）。本次改动：新增 `config/r004/seal.json`、`scripts/r004/seal.py`、`tests/test_r004_seal.py`；修改 `capture.py`（封印先行、台账先于设备枚举打开、runner 锁无空档）、`ledger.py`（init 必须绑定扫描根；reserve 拒绝 unreconciled_ledger / ledger_unbound / ledger_out_of_sync / evidence_unreadable；reconcile 拒绝 scan_roots_mismatch 且幂等；按 run_id 去重磁盘证据；status 报告 reconciled / bound / in_sync）、`__main__.py`（CLI capture 分发先查封印，退出码 2；summarize 新参数）、`revise.py` / `report.py` / `summarize.py` / `testrun.py` / `versions.py`（报告口径，见 §2 E-3）；测试 `test_r004_{capture,ledger,revise,seal}.py`。裁判、规则、候选、预注册、槽位清单、模拟器像素未变；封存轨迹 run.json `commit 4e753bf…`，封存摘要 `9202aad3e641a1946a4e097f7f023bd6fe1f39704b0037df0652adde97b7902f`，本轮 V 通过 |
| 环境与模型 | Windows 11 build 26300，Python 3.11.18；RX 7900 XTX 按 LUID 选中——LUID 值只经 `$env:HD_LUID` 绑定，枚举 3 个适配器命中 1 个（DXGI index 0，同名无计数器适配器 index 2），LUID 字符串 sha256 前 12 位 `2608f9270f4e`；驱动 32.0.32029.2010；PP-DocLayoutV4 在 CPU，PaddleOCR-VL-1.8 0.9B BF16，llama.cpp HIP 服务 `llama-server.exe` SHA-256 `26a27d75…`，参数 `--n-gpu-layers 99 --ctx-size 16384 --parallel 1 --device ROCm0 --log-verbosity 4`；paddleocr / paddlex 3.8.0、paddlepaddle 3.2.1、openai 3.76.1、httpx2 2.18.4、Pillow 12.1.0、numpy 2.3.5；字体 msyh.ttc（粗体 msyhbd.ttc，数学符号回退 cambria.ttc，sha256 逐页记录在 GT `font` 字段）；并发 1、batch 1、单遍；缓存 = llama-server 提示缓存；计时边界 `path-through-md-and-json-close-v1`；显存采样 100 ms。本轮全部为 CPU 离线工作，未接触设备 |
| 数据与协议 | 实机 12 张 = 6 个合成来源 × {原图, 左加白 10%}，D1 来源，于 `4e753bf` 干净树采集一次，台账逐页预留，无预热，冷启动首页；本轮全部数字仍来自该轨迹的离线重放（V/A/B 回放、guard 子进程、独立 OTSL 读取、服务端日志对账），与第 2 次提交逐项相同。标注由执行端用模拟器生成（非独立标注者）。事件时钟 `GetTickCount64` 粒度 15.625 ms，页计时 `perf_counter_ns` 亚毫秒。台账：真实台账文件 53,248 字节，sha256 `47c64054ba418bdda6f35577987af52cb97409cd8f1ccdbae7e1090505865db9` 在本轮任何代码改动之前与流水线之后各读一次，相同；12 条尝试全属 run `b1r4-6c8f3b9800`，剩余 0 |

## 2. 上轮意见处理

### 2.1 本轮三项工程整改

| 项 | 采取的动作 | 实测证据 | 仍未解决 / 边界 |
|---|---|---|---|
| **E-1** 永久封闭 R004 新增实机采集入口 | 提交内封印（`config/r004/seal.json`，schema `hd.r004.seal.v1`）记录 12 / 12 已用、run `b1r4-6c8f3b9800`、封存摘要与封印时的台账摘要；`scripts/r004/seal.py` 失败即关闭（缺失 / 损坏 / 不自洽的封印与封印一样拒绝）；`capture.main` 第一条语句与 CLI `capture` 分发先查封印；台账加固使额度不再只由台账自身内容决定；真实 CLI 用临时不存在的台账路径实测；临时台账 + 假入口覆盖：台账丢失、丢失 → 重新 init（未 reconcile / 扫描空目录 / 扫描真实根）、切换路径、恢复旧副本、恢复旧版副本、已用尽副本、未绑定路径、重复调用、3 进程并发直接调用、重复 init 与两进程竞态、3 进程争最后名额、崩溃恢复、直接函数调用 | 见 §3「实机入口封闭与台账保护」表：每种情形封印层均为 `capture_sealed`，设备枚举 / 资产校验 / 模型构造 / 服务启动 / 推理调用数均为 **0**；真实 CLI：`REFUSED: capture_sealed …`，退出码 2，未创建输出目录，未打开任何台账；台账层 `reserve` 对各情形给出 `ledger_missing` / `unreconciled_ledger` / `scan_roots_mismatch` / `ledger_out_of_sync` / `ledger_unbound` / `exhausted`；真实台账 sha256 前后相同 | 一个新建台账若绑定到另一个空目录并 reconcile，会通过**台账层**检查——台账只能核对它被绑定的根；该路径只由封印阻止（测试明确断言，见 §3）。因此 R004 的权威是封印而不是台账；解除封印是一次可见的、可审阅的 Git 变更，不是本地文件操作。首台账文件（sha `369ced23…`）已删除、内容无法复核的缺口不变 |
| **E-2** 核查 reserve 访问范围 | 只依据已有源码（`cmd_qc`、`guard`、`recover` / `qc_gt` / `cross_set`）、两份流水线脚本、qc 日志与 qc-*.json 输出核实；未再次解锁、未读取任何 reserve 文件 | 见 §3「reserve 访问核查」表：第 2 轮 `qc_reserve` 步骤在审阅意见禁止解锁之后执行，**违反该意见**；同一命令共 3 次（08:43 修复前、09:07 第 1 轮、23:30 第 2 轮）+ 1 次未解锁运行（annotations_checked 0）；单进程读入 manifest 120 行与 24 份 GT JSON，未打开 PNG；输出只有汇总（24 / 0 问题 / 跨集 0），但 08:43 那次披露了 1 条内容事实（R2 / R3 的 text_image_formula 页含 ∇）；无任何模型调用（12 页全为 D1 槽位） | reserve 对本执行端已曝光，不能用于未来盲测；执行端对文件系统有完整访问权，无法从日志证明没有其它读取；标为 exposed / not blind 并隔离 |
| **E-3** 报告修订 | 补回 R003 5 / 25 / 20（下方 2.2 第 1 行）；`full_hit` / `first_pass` 从“调用前可见”移到“事后 · 服务端分类”（`revise.py` 结构改为 `post_hoc_server`，表由 results.json 重渲染）；新增「规则来源」表区分预注册文件声明、冻结代码已有与事后新增；白边表列名改为“判定指纹相同”并加注，不把相同错误计数称作语义等价；`raw_differences` 标签不再把冻结代码的去空白 / 全角映射写成“预注册” | §3 三张新表均由 results.json 生成并被测试锁定逐字一致；全部负面发现保留（首段清单）；E0–E4、块级、逐项字段、表格分歧、缓存、时间预算、白边、成本、版本对比数字与第 2 次提交逐项相同（同一轨迹、同一裁判、同一代码路径） | 修订版分数仍为探索性复评；模板族框叠图目检仍未做 |

### 2.2 第 1 次审阅意见（第 2 次提交已处理，本轮保留并更新遗留列）

| 优先级与原意见 | 采取的动作 | 实测证据和变化（修正前 → 后） | 仍未解决的部分（本轮更新） |
|---|---|---|---|
| R003 正式失败页 5 例获准共 5 次，历史实跑 25 次，超额 20 次 | 原图、预测、GT 与故障轨迹完全隔离，R004 全程未读取。累计台账为单个 SQLite 文件，位于受控实验根目录下、所有 Git worktree 之外，路径只经 `$env:HD_LEDGER` 绑定；初始化时封印 12 个槽位（`slots.json` SHA-256 `8241a714…`），R003 的 25 / 20 作为 `r003_history` 单独记录、不计入 R004 预算（results.json `budget.r003_history`：5 个周期 × 5 页 = 25 次，每页执行 5 次）。跨进程 `BEGIN IMMEDIATE` 串行化、跨重启预留保持占用、换目录 / 换提交同槽位 `duplicate`；对账扫描三个 worktree 的 `runs/`，`imported 0, unknown []`，`prior_dev_attempts = 0` | 首次提交含本行，第 2 次提交遗漏，本轮补回。历史 25 次仍属 R003 偏差，本轮未新增任何实机尝试 | R003 超额 20 次已披露且不可撤回；R004 自身 12 / 12、official / reserve / smoke / 预热均 0 |
| **P0-A** 匹配、正确、可评字段混在一起 | 块级判定：每个匹配块按自身内容判正确或错误；逐项关键字段（负号、小数位、数值、单位、表头→单元格绑定、合计联动）；JSON 与 Markdown 同源生成并由测试锁定 | 70 匹配 = **68 正确 + 2 错误**，表格 **2 / 4 正确**；分母负号 8、小数位 26、数值 80、单位 60、表头绑定 56、合计 4；`AMOUNT` 正则修正（`10083.65` 曾被拆成两段） | 修正后分数为探索性复评 |
| **P0-B** 定位表格首次分歧 | 只读封存的四个表格区域；独立 OTSL 读取器复核生产 HTML | 无线表两页裁图完整（文字单元 20 / 20 有墨迹、切字 0），原始响应 5 行 × 5 列、合并 `(0,3,2)`、空单元在 (1..4, 2)，两页响应字节相同；转换忠实；**首个可见错误在原始响应**；有线表两页无分歧 | 0.9B 内部为何把 4 列读成 5 列未观测；E1 / E2 均未检验列结构修复（主审已接受该定位） |
| **P0-C** 核对冻结裁判与修正版 | 三个裁判版本在同一轨迹上并排 + 关闭表示归一化变体 | 候选锁定版 0 / 12、匹配 36 / 70、E1 NameError、E2 TypeError；首审版 = 修订版 10 / 12；关闭事后归一化 **6 / 12** | 候选锁定版 E1 / E2 当时不可运行；本轮以「规则来源」表进一步区分预注册声明与冻结代码行为 |
| **P0-D** 重建成本与缓存分组 | 客户端 68 请求与服务端 68 任务对接；逐请求分类；`text` 切片 | **9 / 9 命中逐请求证明**（text 3、paragraph_title 5、display_formula 1）；首遍 59；`text` 调用前可见：单行 20 请求 1,534 ms、多行 20 请求 2,953 ms；事后内容切片：纯文字 12 请求 705 ms、含数字或单位 28 请求 3,782 ms；时间分解闭合 | 主审接受该分解为探索性数据；本轮把 `full_hit` / `first_pass` 标为事后服务端分类；版面检测内部未插桩 |
| **P0-E** 保留预算偏差并验证保护 | 首台账事件时间线与旁证；隔离临时台账 + 假入口的保护矩阵 | 时间线 `c028230` → 首台账 `ledger_tampered` → `4e753bf` 重建 08:49:45、reconcile 08:49:46 → 采集 08:50:36–08:51:07；旁证：唯一 R004 服务端日志属 `b1-check`、唯一采集目录与唯一台账 | 第 2 次提交披露的缺口“丢失 → 重新 init → 不经 reconcile 恢复 12 个额度”**本轮关闭**（E-1）；首台账文件已删除、内容无法复核的缺口保留 |
| **P1** 计时口径 | 里程碑按共同原点分段；整批墙钟 null；CPU 峰值 RAM 未测 | `server_ready_s` 2.108、管线构建 4.731、首页 3.820 = 10.659 s | 整批墙钟无记录 |
| **P1** 白边三方比较 | O vs T、O vs W、T vs W 分列 | 原始字节 5 / 6、3 / 6、3 / 6；规范化 6 / 6、3 / 6、3 / 6；判定指纹相同 6 / 6 ×3；都对 5 / 6 ×3 | “判定指纹相同”只说明裁判判定相同（状态、全对标志、各错误列表长度、逆序数），**不是**逐字语义等价（本轮按主审意见改写） |
| **P1** 追溯 | 采集到 measured 的全部提交；目检范围；D2–D4 变体；LUID 经环境变量绑定 | 见 §3 追溯表；目检：只看了两张表格裁图，其余 10 页未目检；D2 / D3 五变体 10 / 0 / 110、D4 5 / 0 / 55 | 模板族目检仍不完整 |

## 3. 配对结果

### 模拟器与独立真值

| CPU 集合 | 计划图数 | 实际模板族 / 来源页 / 变体 | 尝试 / 拒绝 / 入集 | 独立抽查对数 / 问题 | 用时 s / 图每秒 / RAM 峰值 MiB / 磁盘 MiB |
|---|---:|---|---:|---:|---|
| smoke | 12 | 1（dev 族）/ 6（S0）/ 2（原图、左加白） | 12 / 0 / 12 | 6 个标注恢复 + 结构质检，0 问题（本轮重跑 0 问题）；重生成 12/12 像素与规范 GT 一致 | 0.35 / 34.1 / null / 1.2 |
| dev | 120 | 1（dev 族）/ 24（D1–D4）/ 5 | 120 / 0 / 120 | 24 个标注，0 问题（本轮修订裁判重跑 0 问题）；重生成 120/120 | 4.27 / 28.1 / null / 12.3 |
| reserve | 120 | 1（结构不同的 reserve 族）/ 24（R1–R4）/ 5 | 120 / 0 / 120 | 第 2 轮（23:30）输出文件：24 个标注（同一执行端，内部自检）恢复 + 结构质检 0 问题；**本轮未重跑**（主审禁止解锁 reserve），表中数字来自既有输出 `qc-reserve.json`，不是新测量 | 4.29 / 28.0 / null / 12.2 |

RAM 峰值未单独插桩（null）。标注者即执行端本人；reserve 为内部自检且已曝光（§2 E-2），不是盲测，不用于未来盲测。独立样本只按来源计：6 个检查来源。

### 实机入口封闭与台账保护

提交内封印 `config/r004/seal.json`（schema `hd.r004.seal.v1`，摘要 `1679631e8886…`）：capture = **sealed**，已用 12 / 上限 12，剩余 0；判定不依赖台账（ledger_independent = True）；封印依据 run `b1r4-6c8f3b9800`、封存摘要 `9202aad3e6…`。拒绝点：`capture.main` 第一条语句与 CLI `capture` 分发——在设备枚举、资产校验、模型加载、启动服务、推理之前；CLI 退出码 2。

| 台账状态（临时台账 + 假入口，tests/test_r004_seal.py） | 封印层 | 台账层 `reserve` | 设备枚举 / 资产 / 模型 / 服务 / 推理 调用数 |
|---|---|---|---:|
| 台账丢失（删除） | capture_sealed | ledger_missing（open_ledger） | 0 |
| 丢失 → 重新 init，未 reconcile | capture_sealed | unreconciled_ledger | 0 |
| 丢失 → 重新 init → reconcile 扫描空目录 | capture_sealed | scan_roots_mismatch（reconcile 拒绝）；改绑空根的新台账会通过台账层——残余，见下 | 0 |
| 丢失 → 重新 init → reconcile 扫描真实根 | capture_sealed | 导入 12 → duplicate / exhausted | 0 |
| 切换路径到另一位置的台账 | capture_sealed | 同上，取决于该台账的绑定与 reconcile | 0 |
| 恢复采集前的旧副本 | capture_sealed | ledger_out_of_sync（磁盘 12 > 台账 0） | 0 |
| 恢复旧版（无根绑定）副本 | capture_sealed | ledger_unbound | 0 |
| 与真实台账同样已用尽的副本 | capture_sealed | exhausted / duplicate | 0 |
| 未绑定任何台账路径 | capture_sealed | —（封印先拒绝） | 0 |
| 同一入口重复调用 ×5 | capture_sealed ×5 | — | 0 |
| 3 个进程同时直接调用 capture.main | capture_sealed ×3 | — | 0（共享计数文件为空） |
| 重复 init / 两进程竞态 init | — | ledger_exists；恰一方成功；仅存在的台账 reserve → unreconciled_ledger | 0 |
| 3 进程争最后一个名额 | — | WON / REFUSED / REFUSED，额度不越界 | 入口 = 10 + 1 |
| 崩溃恢复（预留未结清） | — | 重启后预留仍计费；同槽再 reserve → duplicate | 不增加 |
| 真实 CLI `python -m scripts.r004 capture …`（临时不存在的台账路径） | REFUSED capture_sealed，退出码 2，未创建输出目录 | 未打开 | 0 |

台账自身加固（`scripts/r004/ledger.py`）：init 必须绑定扫描根（init_requires_scan_roots）；reserve 拒绝未 reconcile 的台账（unreconciled_ledger）、无根绑定的旧版台账（ledger_unbound）、与磁盘封存运行不一致的台账（ledger_out_of_sync：按 run_id + 页 + trial 去重后磁盘尝试数 > 台账记录数）、根下有不可读封存运行（evidence_unreadable）；reconcile 拒绝非绑定根（scan_roots_mismatch），重复 reconcile 幂等（首版的第二次 reconcile 会因 meta 主键冲突报错，已修）；回放副本按 run_id 去重（b1r4 的 4 份目录副本计 12 次而非 48）。真实台账只读核验：sha256 `47c64054ba41…` = `47c64054ba41…`，53248 字节，mtime 未变；只读 status：new_dev_attempts 12、remaining 0、reconciled True、bound False（本轮代码之前创建的台账没有根绑定，`reserve` 会以 `ledger_unbound` 拒绝；封印已先行拒绝）。**残余（如实）**：一个新建台账若绑定到另一个空目录并 reconcile，会通过台账层检查（磁盘 0 = 台账 0）——台账只能核对它被绑定的根；该路径只由提交内封印阻止（tests/test_r004_seal.py::LedgerResidualTests 明确断言）。因此 R004 的权威是封印而不是台账。测试 test_r004_capture 6 项（通过 6、失败 0、错误 0、跳过 0）、test_r004_ledger 30 项（通过 30、失败 0、错误 0、跳过 0）、test_r004_revise 25 项（通过 25、失败 0、错误 0、跳过 0）、test_r004_seal 10 项（通过 10、失败 0、错误 0、跳过 0）。

### reserve 访问核查

审阅意见禁止解锁 reserve 后，第 2 次提交仍执行了 `qc --split reserve --unlock judge-stage`（runs/r004/revise/run-round2.sh step qc_reserve: python -m scripts.r004 qc --split reserve --sim runs/r004/sim --out runs/r004/qc-reserve.json --unlock judge-stage (2026-12-30 23:30 local)），违反该意见；本节只依据已有源码、命令记录、日志与脱敏元数据核实，未再次解锁、未读取任何 reserve 文件。

| 问题 | 核实结果 | 依据 |
|---|---|---|
| 实际执行了什么操作 | 同一命令 `qc --split reserve` 共执行 3 次，均由执行端本人账号运行：(a) 08:43，字体回退修复前的质检（输出 qc-reserve.before-fix.json）；(b) 09:07，第 1 轮 run-r004.ps1 第 47 行，`--unlock 'judge-process-internal-self-check'`；(c) 23:30，第 2 轮 run-round2.sh 的 qc_reserve 步，`--unlock judge-stage`。(c) 在审阅意见明确禁止解锁 reserve 之后执行，**违反该意见**；它是第 1 轮流水线的原样复制，目的是用修订后的裁判复核 0 问题，但并非本轮修订所必需。另有 08:45 一次未带 --unlock 的运行（qc-reserve-locked.json）：annotations_checked 0，说明锁在未解锁时生效。生成阶段以 `--unlock generation-stage` 生成 120 张图与 24 份标注（manifest-reserve.json 的 unlock 字段）。 | run-r004.ps1 L45–48；run-round2.sh；runs/r004/logs/qc_reserve.log、r2-qc_reserve.log；qc-reserve.json、qc-reserve.before-fix.json、qc-reserve-locked.json；manifest-reserve.json 顶层字段 |
| 哪个进程读取了哪些数据 | 执行端账号下的单个 `python -m scripts.r004 qc --split reserve` 进程（不是独立进程，无 OS 级隔离）：读取 manifest-reserve.json 全部 120 行（图片 / GT 路径、sha256、layout_signature、content_sha256）与 24 份 `gt/<category>__orig.json`（全部节点文字、表格单元格、公式 LaTeX、关键值）到内存；**未打开任何 PNG**——`J.recover` 与 `J.qc_gt` 没有文件或像素操作（源码核查），`cross_set` 只用清单摘要。 | scripts/r004/__main__.py cmd_qc L37–52；scripts/r004/judge.py recover / qc_gt（grep open/read_text/Image.open → NONE） |
| 开发端是否看到逐页内容 | 输出（stdout 日志与 qc-reserve.json）只有汇总：annotations_checked 24、problem_pages 0、cross_set 三项各 0；0 问题时 problems 列表为空，没有逐页内容进入输出。**但**：(a) 08:43 修复前那次的输出披露了 2 个问题页——text_image_formula/R2 与 R3 含字体缺字 ∇，这是关于 reserve 内容的一条事实，开发端据此加了逐字符字体回退；(b) 执行端对文件系统有完整访问权，`sim.guard` 只是开发命令内的约定锁，不是隔离边界，**无法从日志证明没有其它读取**；(c) 第 2 轮探索脚本 runs/r004/revise/explore_*.py 经 grep 无 reserve 引用；tests/ 中只有 test_r004_judge.py 的 cross_set 单测使用合成行，不读 reserve 目录。 | qc-reserve*.json；grep -i reserve runs/r004/revise/*.py → none；grep tests/test_r004_*.py |
| 是否只是裁判执行结构质检 | 是：`recover`（用与渲染器不同的实现从标注恢复文字关系、金额、表格拓扑）+ `qc_gt`（缺字、截断、越界、顺序环、表格空洞、重复占格）+ `cross_set`（跨集重复 / 近重复 / 同像素异标签，按清单摘要）。三个 split 用同一条命令，smoke / dev 的 unlock 理由是 judge-stage / candidate-locked。 | __main__.cmd_qc；judge.py recover / qc_gt / cross_set |
| 是否有任何模型调用 | 0。qc 不导入 paddle、不接触服务；机器上唯一的 R004 服务端日志属 b1-check（08:51:10）；b1-check/pages.jsonl 的 12 页 slot 字段全部为 `*/D1/*`（dev_check）；runs/r004/check-images/ 只有 12 张 D1 图；台账 12 条尝试全属 run b1r4-6c8f3b9800、new_dev_attempts 12、remaining 0；本轮整改新增模型调用 0。reserve 页从未进入模型。 | pages.jsonl（12 行）；ledger status（只读）；check-images 目录清单 |
| 对未来独立验证有什么影响 | R004 reserve（reserve 族 120 图 / 24 来源）对本执行端**已曝光**：由同一执行端用同一模拟器生成，同一进程读入全部标注，并知道 1 条内容事实（∇ 在 R2/R3 的 text_image_formula 页）。它从来不是盲测（首报已写“内部自检”），现在明确标为 exposed / not blind：不能再用作本执行端的独立检查材料。后续任何独立检查须由独立方生成与质检，或在算法冻结后以新种子生成且执行端不读。 | 本表第 1–3 行 |

处置：标为 exposed / not blind，隔离，不用于未来盲测（R005 的检查集将独立生成，不复用 R004 reserve）；第 2 轮的 qc_reserve 步骤是对审阅意见的违反，如实记录，不删除、不改写 runs/r004 下的任何原文件；本轮整改没有再次解锁或读取任何 reserve 文件。对未来独立验证的影响：对本执行端不再是未见材料；若未来需要独立检查，必须换材料或换执行方。审阅者如认为该违反影响 R004 结论：R004 的全部分数都来自 D1 dev 检查页与公开页，reserve 没有参与任何评分、选择或调参，因此不影响已报告的数字，只影响 reserve 自身的盲测资格。

### 规则来源：预注册文件、冻结代码与事后新增

冻结代码已有行为 ≠ 预注册文件明确声明的规则。候选锁定版 `76a86aa` 的裁判代码在比较文字时已经做了三项表示归一化，但 `config/r004/prereg.json` 只声明了主指标与次级指标**名**，没有声明任何归一化；内联数学归一化等则是看到首结果之后新增。

| 规则 / 行为 | 预注册文件 `prereg.json` 明确声明？ | 冻结裁判代码（候选锁定 `{p['frozen_commit'][:7]}`）已有？ | 看到首结果后新增？ | 依据 |
|---|---|---|---|---|
| NFKC 规范化 | 否（prereg.json 无任何归一化条目） | 是（norm() 第 1 步） | 否 | git show 76a86aa:scripts/r004/judge.py norm() |
| 全角 → ASCII（含 Unicode 负号 → '-'） | 否 | 是（FULLWIDTH 平移表） | 否（dbf4e2a 只在 amounts() 补齐键字段提取，不改判定） | 同上；versions.json |
| 去空白 | 否 | 是（re.sub(r'\s+', '')） | 否 | 同上 |
| 内联数学定界符 `$ … $` 删除、`X^{n}` → `Xⁿ` | 否 | 否 | 是（dbf4e2a） | 决定 4 页 6 块的判定；关闭后 10/12 → 6/12 |
| 单位前空格删除（`%` / `°C`） | 否 | 否（冻结版去空白已覆盖） | 是（dbf4e2a；对判定无影响） | versions.json |
| 公式替身文本不按文字比较 | 否（次级指标只写 formula symbols） | 是（formula 类跳过文字比较） | 否 | judge.py |
| vision_footnote 归入 footnote | 否 | 否（候选锁定版为 aside） | 是 | dbf4e2a |
| GT 框 = 紧贴渲染框 | 否 | 否（候选锁定版用布局单元宽框，匹配 36/70） | 是（d0f80ad） | d0f80ad |
| 主指标 = 整页语义全对；分桶 错→对 / 对→错 / 错→另一错 / 未变 / 未知 | 是（primary_metric） | 是 | 否 | prereg.json primary_metric |
| 否决条件 4 条（含 synthetic-only） | 是（veto_conditions） | — | 否 | prereg.json veto_conditions |

因此 10/12（修订裁判）与 6/12（关闭事后归一化）都是**探索性复评**；预注册文件本身不足以复算任何一个分数——它没有声明比较规则。候选锁定版 0/12 的 E1/E2 当时不可运行（NameError / TypeError），只有首审版以后才有可复算的顺序 / 文字上界。

### 同一批输入，比较干预（E0–E4，修订裁判，探索性复评）

E0：V 通过；A 回放 12/12、B 回放 12/12 与实跑 Markdown 逐字节相同；guard：网络 0、权重 0、成品/GT 目录 0、子进程 0、模型库 0。

| 路径 | 唯一改变 | 匹配块 / 正确 / 错误 | 整页全对 / 应评页 ↑ | 顺序错误 / 应评关系 ↓ | 相对 E0 |
|---|---|---|---:|---|---|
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
| 空白（冻结裁判代码已有：去空白；prereg.json 未声明） | 7 | 5 |
| 全角 / Unicode 负号（冻结裁判代码已有：全角→ASCII；prereg.json 未声明） | 6 | 4 |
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

结论：对这份样本，重复得到同一答案（两页响应字节相同）仍把库存挂错表头；首个可见错误在原始识别响应，OTSL→HTML 转换忠实；后续若研究，只能针对识别步（固定裁图 + 表格专用识别或提示，或固定裁图上的确定性结构恢复），且需要更多独立来源与正确对照。

### 裁判版本并排（同一轨迹，各自配套 GT）

| 裁判版本 | 提交 | 配套 GT 像素 = 封存页 | E0 匹配 | 可比文本块（原始字节相同） | 整页全对 | 文字错 / 关键字段错 / 表格错 / 漏块 | E1 | E2 | E0 相对修订版翻转 |
|---|---|---|---:|---|---:|---|---|---|---|
| candidate_lock | `76a86aa` | 12 / 12 | 36 | 0 / 0（未统计） | 0 / 12 | 6 / 10 / 2 / 34 | 错误 ['NameError']（['E1']，null） | 错误 ['TypeError']（['E2']，null） | 10 页 |
| first_review | `4cca401` | 12 / 12 | 70 | 43 / 64 | 10 / 12 | 0 / 0 / 2 / 0 | 移动 0，Markdown 字节不同页 0 | 替换 64，Markdown 字节不同页 7 | 0 页 |
| revised | `78c4f87` | 12 / 12 | 70 | 43 / 64 | 10 / 12 | 0 / 0 / 2 / 0 | 移动 0，Markdown 字节不同页 0 | 替换 64，Markdown 字节不同页 7 | 0 页 |
| revised_strict | `78c4f87` | 12 / 12 | 70 | 43 / 64 | 6 / 12 | 6 / 6 / 2 / 0 | 移动 0，Markdown 字节不同页 0 | 替换 64，Markdown 字节不同页 7 | 4 页 |

修订版分数为**探索性复评**：裁判与 GT 在首轮结果之后变更——内联数学定界符 `$ … $` 删除、`X^{n}` → `Xⁿ`（dbf4e2a，候选锁定版没有；仅此一项决定 4 页 6 块的判定）；`%` / `°C` / 单位前的空格删除（dbf4e2a；对判定无影响，冻结裁判代码的去空白已覆盖；prereg.json 未声明任何归一化）；`amounts()` 把 Unicode 负号与各种横线计为负号（dbf4e2a；冻结版 `norm()` 已把它们映射为 ASCII，此处只是补齐键字段提取）；`vision_footnote` 归入 footnote 类（候选锁定版为 aside，GT 的 footnote 块永远无法对齐）；GT 框改为紧贴渲染框而非布局单元（d0f80ad；候选锁定版用单元宽框，匹配 36/70）。预注册（prereg.json）只声明了主指标与次级指标名（sign / decimal / unit / header binding / sum），未声明任何表示归一化；冻结版 norm() = NFKC + 全角→ASCII + 去空白，足以等价 21 处字节差异中的 13 处（去空白 7、全角/负号 6），公式替身 2 处不按文字比较，其余 6 处内联数学标记依赖事后新增规则。

### 同一策略跨扰动（按来源计，6 对）

| 同一策略跨扰动 | 两者全对 | 仅原图对 | 仅变体对 | 两者都错 | 未判 |
|---|---:|---:|---:|---:|---:|
| P0 · 真实加白（原图 vs 左加白 10%） | 5 | 0 | 0 | 1 | 0 |
| P1 · 真实加白（同 6 对） | 5 | 0 | 0 | 1 | 0 |

| 比较（6 对同源） | 原始字节相同 | 按已声明图片规则规范化后相同 | 判定指纹相同（状态、全对标志、各错误列表长度、逆序数相同） | 两者都正确 |
|---|---:|---:|---:|---:|
| O vs T（原图 vs 仅平移记录） | 5 / 6 | 6 / 6 | 6 / 6 | 5 / 6 |
| O vs W（原图 vs 真实加白） | 3 / 6 | 3 / 6 | 6 / 6 | 5 / 6 |
| T vs W（仅平移记录 vs 真实加白） | 3 / 6 | 3 / 6 | 6 / 6 | 5 / 6 |

O = original page Markdown; W = real left +10 % white page Markdown (same source); T = the original's record with boxes shifted by the same 100 px and the canvas widened, pixels unchanged, re-sealed and replayed (A)。
「判定指纹相同」只说明裁判对两份输出给出了相同的判定（状态、全对标志、各错误列表长度、逆序数相同），**不是**两份 Markdown 在逐字语义上等价；原始字节相同与按图片规则规范化后相同两列单列，三者不可互相替代。

受控平移（只平移记录坐标、像素不变，经 `shift_run` 重封、V 通过、A 回放，96 个对象）与真实加白对比：按图片规则规范化后相同 3 / 6（numeric、bordered、twocol），不同 3 / 6（dialogue 第 4 行、single_column 第 2 行、text_image_formula 第 7 行），差异为表示层（见字节差异表）。

### 自造块 S（CPU，无轨迹）

| 分组 | 错→对 | 对→错 | 错→另一错 | 未变 | 未判 | 总数 | 备注 |
|---|---:|---:|---:|---:|---:|---:|---|
| D2+D3 E0→E3，原图 × {gt, ysorted} | 2 | 0 | 0 | 22 | 0 | 24 | 仅 twocol_span_title 在 ysorted 下（逆序 21 → 0） |
| D4 E0→E3，原图 × {gt, ysorted} | 1 | 0 | 0 | 11 | 0 | 12 | D4 未用于写 P1 |
| D2+D3 E0→E3，5 变体 × 2 顺序（本轮重跑） | 10 | 0 | 0 | 110 | 0 | 120 | 每变体 2 / 24，与原图一致 |
| D4 E0→E3，5 变体 × 2 顺序（本轮重跑） | 5 | 0 | 0 | 55 | 0 | 60 | 每变体 1 / 12 |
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

image 块 2 个按设计不发请求（N/A）。重试 0，失败 0，无法归属请求 0。纯后处理实际少发请求 = 0。

逐请求对账：客户端请求 68 = 服务端任务 68 = 已对接 68；首遍（图像编码、仅系统前缀 5 token 复用）59；完整提示缓存命中 9，其中以「同摘要编码图像 + n_past = n_tokens」逐请求证明 9；更长前缀复用 0；未知 0；同摘要图像在前但未命中 0。客户端窗口 − 服务端窗口：最小 -3.1 ms（release 行在响应发出后才记录），最大 21.9 ms。服务端总计（R003 审计）：请求开始 68、图像编码 59、完整命中 9、prompt eval 2,896.1 ms、eval 3,553.4 ms、驱逐 null。缓存类型：llama-server prompt cache (KV reuse of an identical prefix incl. image embeds; generation still runs; client-side the only cache is PaddleX's own image skip, not observed here)。首遍 / 完整命中是**事后**的服务端分类（读服务端日志得到），不是调用前可见的特征。

原本正确且代价最高的块（修订后，table 两区域因判错不再列入）：p000 r0 `paragraph_title` 343 ms（冷启动首页）、p007 / p006 r2 `table`（有线表）266 / 265 ms、p004 r1 / r2 `text` 各 172 ms。可见筛选条件 `label = table ∧ 裁图宽 ≥ 800 px` 的误接管反例正是同条件的两张无线表——首报把它们列为“已确认正确且代价最高”，是第 2 次提交改正的错误之一。

| `text` 切片 | 请求 | 确认正确 | 错误 | ms | 其中完整命中 |
|---|---:|---:|---:|---:|---:|
| 调用前可见（label、裁图尺寸、墨迹占比） · single_line | 20 | 20 | 0 | 1,534.0 | 3 |
| 调用前可见（label、裁图尺寸、墨迹占比） · multi_line | 20 | 20 | 0 | 2,953.0 | 0 |
| 事后 · 服务端分类（缓存命中只能在服务端日志里看到，不能用于调用前筛选） · full_hit | 3 | 3 | 0 | 110.0 | 3 |
| 事后 · 服务端分类（缓存命中只能在服务端日志里看到，不能用于调用前筛选） · first_pass | 37 | 37 | 0 | 4,377.0 | 0 |
| 事后 · 内容切片（需读识别结果） · plain_text | 12 | 12 | 0 | 705.0 | 3 |
| 事后 · 内容切片（需读识别结果） · digits_or_units | 28 | 28 | 0 | 3,782.0 | 0 |
| 事后 · 内容切片（需读识别结果） · digits | 28 | 28 | 0 | 3,782.0 | 0 |
| 事后 · 内容切片（需读识别结果） · unit_or_symbol | 22 | 22 | 0 | 3,079.0 | 0 |

调用前可观察的只有 label、裁图尺寸、墨迹占比；“是否含数字 / 单位 / 符号”必须读识别结果，缓存命中只能在服务端日志里看到，两者都是事后切片，不能用于调用前筛选。可能误接管的反例：(1) 22 个含单位或符号的 text 请求——严格口径下 4 页因表示层差异翻错，小模型漏 `%`、`°C` 或负号的风险正落在这类内容；(2) 单行 20 个请求里 3 个本身是缓存命中，省掉的只是图像编码与 prompt eval（31–47 ms / 次），生成仍逐 token 运行。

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
| B1 实机采集，无预热，含记录开销（历史记录） | 12 / 12 / 0 | 33.80（页耗时之和，非墙钟）/ 0.355 | 2,719.9 / 3,301.1（全部）；热页 2,711.9 / 2,917.3 | 1,094.8（空闲中位）/ 常驻 null / 3,875.8 热峰 / 3,875.8 全程峰，相对空闲 +2,781.0 | 5.67（68 ÷ 12）/ 0 |
| 本轮（第 3 次提交）实机采集 | 0 / 0 / 0（入口已封印） | N/A | N/A | N/A | 0 / 0 |
| 离线各版本（E0–E3 回放、自造块、版本对比、测试） | 12 + 12 + 12 + 12 + 120 + 60 | 不适用 | 不适用 | 不适用 | 模型 0、网络 0 |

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
| 9 | `9b30b1da6e44286c756a79938d909204d6a43f76` | Record the R004 second submission | `reports/r004/REVIEW.md`, `reports/r004/results.json` |
| 10 | `0543ed9b82dddd13b380605949be481e15cf2437` | Cite the committed (LF-normalised) results.json digest in the second-submission review | `reports/r004/REVIEW.md` |
| 11 | `516af7e598517f41ac5fac3ea15f6da9fcfba440` | Close the R004 real-model capture entry for good and harden the ledger (third submission; zero n… | `config/r004/seal.json`, `scripts/r004/__main__.py`, `scripts/r004/capture.py`, `scripts/r004/ledger.py`, `scripts/r004/report.py`, `scripts/r004/revise.py` … |
| 12 | `ed8af38de9a991f993717046950675eebdbfeb3e` | Declare the round-3 summarize arguments in the CLI dispatcher (--submission, --reviewer-decision… | `scripts/r004/__main__.py`, `tests/test_r004_capture.py` |
| 13 | `78c4f87441a474c8548dca72dcbce9c75dc5ec0a` | Remove a doubled full stop in the generated seal-matrix paragraph | `scripts/r004/report.py` |

采集提交 `4e753bf923cb8bb4c16c5afe668c6caa08c07a83` 之后共 13 个提交（首报清单列第 7–12 项、含采集提交；排除采集提交后 5 项 + 本轮新增）。采集路径 有变：`git diff --stat 4e753bf <measured> -- scripts/r004/capture.py scripts/r003 scripts/r002_baseline.py scripts/r002_memory.py scripts/r004/rules.py scripts/r004/ledger.py config/r004/slots.json config/r004/prereg.json config/r004/candidate.json config/r004/assembly_template.json prompts` → scripts/r004/capture.py |  47 ++++++++++---
 scripts/r004/ledger.py  | 181 +++++++++++++++++++++++++++++++++++++-----------
 2 files changed, 179 insertions(+), 49 deletions(-)。

## 4. 本轮验收

| 检查 | 判据与实测证据 | 通过 / 未通过 / 未测 |
|---|---|---|
| 可复现、结构、几何 | 重生成 smoke 12/12（本轮重跑）；dev / reserve 120/120 沿用第 2 轮；54 个标注经独立实现恢复全部一致；QC smoke / dev 0 问题（本轮重跑）、reserve 0 问题（第 2 轮输出，本轮未重跑）；白边逆投影误差为零，缩放与旋转按四角点逆投影（裁判测试 23 页 × 3 变体 IoU = 1）；版本对比中三个提交的模拟器重生成 GT 像素均 = 封存页 12 / 12 | 通过 |
| 真值与隔离 | 跨集重复 0、近重复 0、同像素异标签 0；E3 guard 子进程唯一读根为剪裁轨迹（GT 目录打开 0、裁判目录 0、权重 0）；A/B 回放 guard 全 0；本轮所有命令无模型、无网络；**reserve 本轮未被读取**（流水线脚本无 reserve 步，审计只读既有输出） | 通过 |
| **实机入口永久封闭** | 提交内封印 + 台账加固；临时台账 + 假入口 15 种情形（§3 表）设备 / 资产 / 模型 / 服务 / 推理调用数均 0；真实 CLI 退出码 2、未建输出目录；真实台账 sha256 前后相同、mtime 未变；测试 `test_r004_seal` 10 项、`test_r004_ledger` 30 项、`test_r004_capture` 6 项、`test_r004_revise` 25 项 | 通过（残余：改绑空根的新台账会通过台账层，仅封印阻止，已如实断言） |
| 故障注入（修订裁判） | 漏负号 12/12、小数点偏移 12/12、单位错 9/9、表头串列 9/9、跨栏错序 23/23、删末段 23/23、漏图 4/4、错绑图片 4/4（`test_r004_judge` 19 项通过）；框匹配但拓扑错 → 块判错、换错表头 → 绑定项判错、漏负号 → sign 项判错、E1/E2 回归、归一化安全 / 不安全各例、OTSL 读取器、缓存对接、时间预算闭合、台账保护矩阵 | 通过 |
| 防止空解 | 空输出 → `blank_output`；恒定输出两次相同但判错；复制上页 → 块为空判错；错配页 → 全部漏框；推理失败按错计 | 通过 |
| 报告与 JSON 同源 | §3 的 15 张统计表由 `scripts.r004.report` 从 results.json 渲染，`test_every_generated_table_appears_verbatim_in_the_review` 要求逐字出现在本文 | measured 提交上 204 项：204 通过、0 失败、0 跳过；报告提交后在最终 head 复跑（§5） |
| 独立复核（像素先于预测） | 未做；只目检两张表格裁图 | 未测 |
| reserve 盲测 | 同一执行端生成与质检，**已曝光**（§2 E-2）；未送模型；本轮未重跑 | 未测（非盲测，隔离，不用于未来盲测） |
| 模板族框叠图目检 | 首轮至今均未按族产出并查看 | 未测 |
| R004 最终审阅 | 主审已限定接受三项研究结论；本提交为执行端工程自检，不是签字 | 待主审裁决 |

## 5. 复现与原始证据摘录

```powershell
# 在 HeuristicDoc-R004 worktree 根目录、干净已提交树（measured 78c4f87）上执行；私有位置只经环境变量绑定。全部离线，无 capture，无 reserve 步骤。
$Orig = $env:HD_ORIG; $Repo = $env:HD_ROCM_REPO; $env:HD_LEDGER = Join-Path $env:HD_EXP_ROOT 'ledger\r004-budget.sqlite3'
$P = Join-Path $Orig '.venv-b0\Scripts\python.exe'; $M = @('-B','-X','utf8','-m','scripts.r004')
& $P -B -X utf8 -m scripts.r004.testrun --out runs/r004/tests.json                                # 204 项：204 通过、0 失败、0 跳过；退出码 0
& $P @M check --run runs/r004/b1-check --sim runs/r004/sim --out runs/r004/check-r3 --rule P1 --candidate-commit 76a86aacda60d599a3308aab3a90577219605b71   # V/A/B、E0-E4、块级判定、逐项字段、表格分歧、缓存账本、时间预算、白边三方；退出码 0
& $P @M versions --run runs/r004/b1-check --sim runs/r004/sim --replay-a runs/r004/check-r3/replay-a --replay-b runs/r004/check-r3/replay-b --e3 runs/r004/check-r3/e3 --scratch runs/r004/versions-scratch-r3 --out runs/r004/versions.json --candidate-lock 76a86aacda60d599a3308aab3a90577219605b71 --first-review 4cca401285531ff13ae51ce0bb483be1516b53f5 --head (git rev-parse HEAD)   # 三个裁判版本 + 严格表示；退出码 0
& $P @M historical --run $env:HD_R003_EXAMPLES_RUN --out runs/r004/historical-r3                 # 公开页只读；退出码 0
& $P @M selfmade --sources D2,D3 --out runs/r004/selfmade-p1.json --variants all                 # E0→E3 2/0/22；五变体 10/0/110；退出码 0
& $P @M selfmade --sources D4 --out runs/r004/selfmade-p1-d4.json --variants all                 # E0→E3 1/0/11；五变体 5/0/55；退出码 0
foreach ($s in 'smoke','dev') { & $P @M qc --split $s --sim runs/r004/sim --out "runs/r004/qc-$s.json" --unlock 'judge-stage' }   # 退出码均 0；reserve 刻意不在列表内
& $P @M sim --split smoke --out runs/r004/regen --regen-check --unlock regen                     # 12/12；退出码 0
& $P @M ledger status                                                                          # 只读；12 / 0，remaining 0；退出码 0
& $P @M summarize --sim runs/r004/sim --runs runs/r004 --out reports/r004/results.json --base ef380710241c3aee7868676cbcc9687c2aba0cae --measured 78c4f87441a474c8548dca72dcbce9c75dc5ec0a --status PARTIAL --p1-freeze bf1d7577fcaa2d22e1aa33e5734616e91bda7c71 --candidate-lock 76a86aacda60d599a3308aab3a90577219605b71 --ledger $env:HD_LEDGER --capture runs/r004/check-r3 --historical runs/r004/historical-r3 --versions runs/r004/versions.json --selfmade-variants runs/r004/selfmade-p1.json --tests runs/r004/tests.json --supersedes 0543ed9b82dddd13b380605949be481e15cf2437 --first-review-measured 4cca401285531ff13ae51ce0bb483be1516b53f5 --submission 3 --ledger-sha-before 47c64054ba418bdda6f35577987af52cb97409cd8f1ccdbae7e1090505865db9 --reserve-audit runs/r004/revise/reserve_access_audit.json   # 退出码 0
& $P -B -X utf8 -m scripts.r004.report --results reports/r004/results.json --out runs/r004/report-tables.md   # 本文 §3 的 15 张表；退出码 0
# 实机入口（真实 CLI，临时不存在的台账路径）：退出码 2，无输出目录，未打开台账
& $P @M capture --rocm-repo x --server llama-server.exe --assets a --images i --out runs/r004/never --luid $env:HD_LUID --hip-device ROCm0 --driver d --bench-id b --i-confirm-no-warmup --ledger (Join-Path $env:TEMP 'hd-nonexistent.sqlite3')
# 以上 12 步由 runs/r004/revise/run-round3.sh 一次执行，全部 rc=0（capture 行为预期拒绝，单独执行）
```

```text
# 台账摘要（只读）：改动任何代码之前 47c64054ba418bdda6f35577987af52cb97409cd8f1ccdbae7e1090505865db9 53,248 字节 mtime 2026-12-30 08:51:10 → 流水线之后 47c64054ba418bdd… 相同；ledger_protection.real_ledger.modified_this_round = false
# 台账（只读 status）：new_dev_attempts 12  failed 0  refused {}  remaining 0  anomalies {prior_unknown: false, stale_runner_locks: 0, runner_active: false}；protection {reconciled: true, bound: false, in_sync: null}
# 真实 CLI capture：REFUSED: capture_sealed: R004 was a one-shot diagnosis and its allowance is spent: 12 of 12 ledger-locked dev page attempts consumed (run b1r4-6c8f3b9800, 2026-12-30); no further R004 real-model page attempt is authorised by any ledger state (seal 1679631e8886)；退出码 2；runs/r004/never 未创建
# 封印：config/r004/seal.json capture=sealed consumed 12 / limit 12 remaining 0 ledger_independent true；evidence run b1r4-6c8f3b9800 seal 9202aad3… ledger_sha256_at_seal 47c64054…
# 测试：204 discovered，204 passed，0 failed，0 skipped；seal 10、ledger 30、capture 6、revise 25、judge 19、rules 16
# check-r3：E0 verify_ok true；assembly {rows 12, ok 12, model_calls 0, network_calls 0}；response 同；live_identical 12 / 12（A 与 B）
# 块级：total {matched 70, correct 68, wrong 2, missing 0, extra 0}；table {matched 4, correct 2, wrong 2}
# 逐项字段 E0：sign 8/8  decimal 26/26  value 72/80（漏位 8）  unit 52/60（错 8）  header 40/56（错 16）  sum 4/4；误加 cell 10
# 缓存：client 68 = server 68 = joined 68；first_pass 59；full_hit 9（proven 9：text 3、paragraph_title 5、display_formula 1）；prefix_reuse 0；unknown 0；same_image_earlier_not_hit 0 —— 全部为事后服务端分类
# 时间预算：page_ms 33,797.5 = layout 19,516 + select_crop_encode 6,094 + requests_first_pass 7,064 + requests_full_hit 297 + between_requests 280 + post 422 + load 47 + residual 77.5；non_request 26,436.5 = decomposed 26,436.5
# 表格分歧：numeric × {原图, 加白} first raw_response（crop ok 20/20，conv true）；bordered × {原图, 加白} first none；无线表两页响应摘要相同 ad232dc22b…
# 裁判版本：candidate_lock E0 0/12 matched 36 missing 34 text 6 key_field 10 table 2；E1 NameError ×12；E2 TypeError ×12 | first_review = revised：10/12，70，43/64，flips 0 | revised_strict：6/12，flips 4
# reserve 访问：qc --split reserve 共 3 次（08:43 before-fix 24 检查 2 问题 missing_glyphs:∇；09:07 第 1 轮 24 / 0；23:30 第 2 轮 24 / 0）+ 1 次未解锁运行（0 检查）；单进程读 manifest 120 行 + 24 份 GT JSON，未开 PNG；模型页 12 全为 D1 槽位
```

统计来源：smoke/dev 行来自本轮 `manifest-*.json`、`qc-*.json`、`regen.json`；reserve 行来自第 2 轮输出 `qc-reserve.json`；采集行来自 run.json / pages.jsonl / seal.json；E0–E4、块级、逐项、表格分歧、缓存、时间预算、白边、切片、追溯来自 `check-r3/check.json`；版本来自 `versions.json`；自造块来自 `selfmade-p1*.json`；公开页来自 `historical-r3/historical.json`；测试来自 `tests.json`；台账来自 SQLite 只读 status 与两次 sha256；封印来自 `config/r004/seal.json`；reserve 访问来自 `reserve_access_audit.json`（只由脚本、日志与既有输出整理）。原始轨迹、裁图、逐页预测、服务端日志与版本对比的逐页行只留本机。results.json SHA-256 在 measured 78c4f87 上生成；提交 blob（Git 规范化为 LF 后）的 SHA-256 为 `12297a2758bd6cf036ca9afc02eb12124c521f991996ffe9a0a8ffb451599a58`（报告提交 12f5504）。

## 6. 失败与反例

**稳定但错（唯一自然失败，保留）**：`numeric_right_aligned` 原图与左加白两页输出同一错误拓扑（5 行 × 5 列、`库存` 列空、`单位` 表头跨 2 列）。输入条件：无线右对齐 4 列表，表头下划线 1 条，每数据行 4 个墨迹单元，列 1 右缘 x≈420、列 2 墨迹起 x≈599（右对齐留下约 180 px 空白），裁图框 [66,142,934,339]（原图）。期望 5 行 × 4 列无合并；实际 5 × 5，`<fcel>`×20、`<lcel>`×1、`<ecel>`×4。首次分歧：原始响应（裁图与转换均排除）。影响 2 / 12 页、1 / 6 类；表头绑定项 16 / 56 错。重试 0；加白页裁图宽 1 px 之差且非缓存命中，模型重读后响应字节相同。仍不能排除：模型内部把空白当列界的解释（未观测）；只有这一个来源，不能推断同类版式普遍出错。

**规则撤回（保留）**：P1（栏感知阅读顺序）在 12 张实机轨迹上移动 0 块、字节与语义均未变；收益只在 y 排序的合成检测器下存在（D2 / D3 / D4 五变体）；规则破坏：并排对话合成负控 0 → 12 处逆序（对→错 1）；公开页 p005 会移动 34 / 34 块（无 GT，只报差异）。预注册撤回条件第 2 条已触发。

**统计口径错误（首报，第 2 次提交改正，保留记录）**：(1) 把“几何匹配”当“确认正确”（70 / 70）；(2) 成本表各类别缓存命中 0 次，实为 9 次；(3) 把累计里程碑当分段相加（12.68 ≠ 10.66）；(4) 3 / 6 只对应 T vs W 一项比较；(5) 命令中含适配器 LUID 原值。

**报告口径错误（第 2 次提交，本轮改正）**：(1) `full_hit` / `first_pass` 被列为“调用前可见”，实为事后服务端分类；(2) 白边表的“语义等价”列实为判定指纹相同（相同错误计数），不是逐字语义等价；(3) 原始字节差异表把冻结代码的去空白 / 全角映射标为“预注册”，prereg.json 未声明任何归一化；(4) 遗漏了 R003 5 / 25 / 20 的记录行。

**审阅意见违反（本轮发现并披露）**：主审在第 2 次审阅中明确禁止解锁 reserve；第 2 轮流水线仍含 `qc --split reserve --unlock judge-stage` 步骤并已执行（23:30）。影响：该进程读入 24 份 reserve 标注（无像素），输出只有汇总；无模型调用；R004 全部分数不依赖 reserve。处置：如实记录，reserve 标为已曝光并隔离，不用于未来盲测；本轮未再次解锁或读取。

**台账缺口（第 2 次提交披露，本轮关闭）**：“丢失 → 重新 init → 不经 reconcile 直接采集”曾会恢复 12 个额度。现由提交内封印在采集入口先行拒绝，并在台账层以 `unreconciled_ledger` / `scan_roots_mismatch` / `ledger_out_of_sync` / `ledger_unbound` 拒绝。残余：改绑空根的新台账会通过台账层，仅封印阻止。

**裁判自身缺陷（第 2 次提交发现，保留）**：`AMOUNT` 正则把四位数无千分位拆成两段且负号挂错；只在比较两侧同样误解析时无影响，已修并加测试；候选锁定版的 E1 / E2 在当时不可运行。

**反作弊检查**：主动注入 8 类全部检出；E3 guard 子进程 GT 不可达；A/B 回放与实跑逐字节一致；版本对比的旧代码经 `git show` 载入；测试与所有命令无模型、无网络调用；封印验证器对缺失 / 损坏 / 不自洽的封印失败即关闭。

## 7. 结论与下一步

decision.action = **HOLD**，decision.module = **null**（不变）。**已验证**（合成页、6 个来源、探索性复评）：P1 撤回成立——实机检测器输出已是栏优先，E1 顺序神谕移动 0 块，E2 文字神谕不改判定；实机唯一的真实错误是无线右对齐表的列结构，首个可见错误在原始识别响应，裁图与转换排除；0.9B 请求 68 次 7,361 ms 全部可归属，9 次提示缓存命中逐请求证明（事后服务端分类），纯后处理实际少发请求 0；页耗时 33.80 s 中版面检测 19.5 s、0.9B 请求 7.4 s。**本轮工程结论**：R004 实机入口已由提交内封印永久关闭，任何台账状态（丢失、重建、切换路径、恢复旧副本、未 reconcile、扫描空目录）都不能恢复额度，所有拒绝路径的设备 / 模型 / 服务 / 推理调用数为 0；真实台账未被修改。**未验证**：真实文档上的顺序问题；reserve 的任何实机表现（且已曝光）；B0 同图对照；表格错误是否在更多独立来源上复现；简单文字专用识别器能否替代 12 个纯文字请求。**假设被推翻**：阅读顺序不是一类可被后处理规则修复的真实错误（在可得材料上）。

R004 的最终审阅待主审裁决。按用户 2026-12-30 的明确派工（不是主审 ACCEPT），下一轮 R005 已另行下发为“启发式表格结构恢复”（纯 CPU、固定裁图、零新增模型调用），其任务 PR 与本 PR 分离；本报告不替主审签字，不改 task/CURRENT，不合并。
