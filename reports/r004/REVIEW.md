# R004 · Document Simulator 与规则实验 · 第 1 次提交

状态 PARTIAL

六类合成页上唯一能被顺序规则修复的错误（y 排序检测器造成的双栏交错）在 12 张实机检查页上一次也没有出现：E3（P1）12 页移动 0 块、字节与语义均未变，错→对 0、对→错 0、未变 12，而实机唯一的真实错误是无线右对齐表的拓扑与表头串列（4 列识别成 5 列、库存列空、数量挂到合并表头下），属识别层，后处理无法修。纯后处理实际少发 0.9B 请求 0 次（68 逻辑请求 = 68 HTTP 尝试，0 重试，7,361 ms 全部可归属），候选触发预注册的撤回条件"仅合成有效"，决定 HOLD；缺口是一份能产生真实顺序错误的多栏真实样本，以及针对表格拓扑的识别层对照。

## 1. 版本与范围

| 项 | 可核对记录 |
|---|---|
| 父实验与审阅范围 | PR #3 · c81a5160fbb890b02ca662c5a1c9bab6e1885b59 · 仅接受回放工程能力。本轮任务 PR #4（`docs/r004-v2`，仅 task/）；第 1 次送审，无上次版本 |
| base_sha | ef380710241c3aee7868676cbcc9687c2aba0cae（PR #4 头提交，`task/CURRENT` = R004，10 个 task 文件 blob 与 `plan.json` 逐一相符） |
| measured_sha | 4cca401285531ff13ae51ce0bb483be1516b53f5（与 results.json 一致；12 个代码提交，见 §5） |
| 采集、回放、裁判、汇总 | 采集在 `4e753bf`（第 7 个提交）的干净树上执行一次，run.json 的 `commit` 可核对，封存摘要 `9202aad3…`；裁判与汇总在 measured `4cca401` 上重跑。采集提交到 measured 之间 6 个提交只改 `scripts/r004/{experiments,judge,sim,summarize,__main__,check}.py` 与测试（E1/E2 助手 bug、GT 框改为紧贴渲染框、Unicode 负号、内联数学归一化、汇总瘦身）；`git diff --stat 4e753bf..4cca401 -- scripts/r004/capture.py scripts/r003 scripts/r002_baseline.py scripts/r002_memory.py scripts/r004/rules.py scripts/r004/ledger.py config/r004/` 为空，即推理路径、规则、台账、预注册、候选与槽位清单自采集起未变；12 张锁定检查图像素在每次修正前后逐字节相同（120/120 dev、12/12 锁定） |
| 运行环境与锁定项 | Windows 11 build 26300，Python 3.11.18；RX 7900 XTX（LUID `0x00000000_0x00013af9`，DXGI index 0，按 LUID 选中；同名无计数器适配器在 index 2），驱动 32.0.32029.2010；PP-DocLayoutV4 在 CPU，PaddleOCR-VL-1.8 0.9B BF16，llama.cpp b9884 HIP 服务 `llama-server.exe` SHA-256 `26a27d75…`，参数 `--n-gpu-layers 99 --ctx-size 16384 --parallel 1 --device ROCm0 --log-verbosity 4`；paddleocr/paddlex 3.8.0、paddlepaddle 3.2.1、openai 3.76.1、httpx2 2.18.4、Pillow 12.1.0、numpy 2.3.5；字体 msyh.ttc（粗体 msyhbd.ttc，数学符号回退 cambria.ttc，sha256 逐页记录在 GT `font` 字段）；并发 1、batch 1、单遍；缓存 = 服务端提示缓存（不顶替实测）；计时边界 `path-through-md-and-json-close-v1`，显存采样 100 ms |
| 假设与冻结顺序 | 可见输入：块的 `bbox` 与 `label`，不读内容、GT、页面身份、模板、来源 ID、文件名、评测日志、权重；唯一允许改动：解析之后、`PaddleOCRVLResult` 之前"有序块列表的顺序"一处；主指标：有 GT 的整页语义全对数（配对分桶 错→对 / 对→错 / 错→另一错 / 未变 / 未判，总和 = 尝试数）；否决条件 4 条（任一对→错；仅合成有序收益；只变字节不变语义；任何越界实机调用）；改动前预期：修复 y 排序检测器下的双栏交错，无作用于单栏/标签式对话/表格/图文公式，可能破坏并排对话与被误当作分隔符的宽表宽图；顺序：P1 冻结 `bf1d757`（第 4 个提交）→ D4 挑战 → 候选锁定 `76a86aa`（第 5 个提交，写下预期/最可能伤害/撤回条件）→ 之后才解锁 D1、初始化台账、实机采集；已暴露数据：R003 公开例页 7 张（无 GT，看过块顺序与 Markdown）、D2/D3/D4 自造块、smoke |

## 2. 上轮意见处理

| 问题 | 实施与证据 | 遗留风险 |
|---|---|---|
| R003 正式失败页 5 例获准共 5 次，历史实跑 25 次，超额 20 次 | 原图、预测、GT 与故障轨迹完全隔离，本轮未读取。累计台账为单个 SQLite 文件，位于受控实验根目录下、所有 Git worktree 之外，路径只经 `$env:HD_LEDGER` 绑定；初始化时封印 12 个槽位（`slots.json` SHA-256 `8241a714…`），R003 的 25/20 作为 `r003_history` 单独记录、不计入 R004 预算。跨进程：`BEGIN IMMEDIATE` 串行化，两进程争最后一个名额恰好一方成功（测试）；跨重启：未结清的预留保持占用（测试）；换目录/换提交：同一槽位重复请求一律 `duplicate`（测试）；23 项假入口测试覆盖第 13 次、重复、并发、崩溃、未知支出、篡改清单、篡改台账、错 split、图片缺失、内容漂移、死亡 runner 锁，每次拒绝都断言假入口调用数不增加。对账：扫描三个 worktree 的 `runs/`，`imported 0, unknown []`，`prior_dev_attempts = 0` | 台账文件本身若被删除，按设计所有新增实机调用禁用；本次未演练该路径的真机恢复 |
| 损坏轨迹与真实入口 | R004 回放入口先跑独立 V，V 不通过则在 `r003.replay.prepare` 读取任何事件之前抛 `DamagedTrace`；用 R003 的 `tamper.damage` 造 8 种损坏副本（corrupt-object、cross-page-ref、delete-object、duplicate-id、swap-responses、tamper-manifest、tamper-seal、truncate-events），8/8 被拒且 `prepare` 调用计数 0。**披露**：R003 自身的 `replay` 命令不先验证，测试证明它对损坏副本会直接调用 `prepare`；R004 入口才补上这一步。实机入口 `capture` 要求显式 `--i-confirm-no-warmup` 与有效台账，否则在任何设备枚举或模型导入前退出 | `truncate-failure` 需要含失败页的轨迹，本轮合成轨迹未覆盖该种 |
| 首次台账初始化被自身封印拒绝（本轮自查项） | 第一个台账在 `c028230` 初始化后立即被 `open_ledger` 以 `ledger_tampered` 拒绝（封印投影 bug：封印了含描述字段的整份清单，打开时比对 6 列投影）。当时台账 0 次尝试、0 次拒绝（删除前 sha256 `369ced23…`），删除后用 `4e753bf` 重新初始化；回归测试已加 | 无 |

**R004 实机预算**按页面尝试跨周期累计，失败也占额度。历史 R003 单列。

| 范围 | 上限 | 旧版已用 | 本次新增 | 累计 / 剩余 | 失败 / 未执行原因 |
|---|---:|---:|---:|---:|---|
| dev 六类各首份原图与左加白 10% | 12 | 0 | 12 | 12 / 0 | 0 失败；12/12 终态 ok，封存完整 |
| smoke | 0 | 0 | 0 | 0 / 0 | 仅 CPU 生成与质检 |
| reserve | 0 | 0 | 0 | 0 / 0 | 仅 CPU 生成与质检，未送模型 |
| 额外预热 | 0 | 0 | 0 | 0 / 0 | 驱动无预热代码路径，run.json `warmup: []`，`warmup_attempts 0` |
| 正式集 | 0 | 0 | 0 | 0 / 0 | 未访问 |

新预热、补跑、smoke 与 reserve 实机尝试各 0。旧轨迹复用 0 条（本机无任何既有 R004 尝试：本地与远端无 R004 分支或 PR、无 `reports/r004`、无 `runs/r004*`、无台账）。R003 公开例页轨迹只读复用于 §3 的 H 组（7 页，无新推理）。原生请求重试：68 次逻辑请求对应 68 次 HTTP 尝试，重试 0；服务端完整缓存命中 9 次（加白页与原图裁图相同的区域）。预算未知时按设计 `prior_dev_attempts = null` 且禁用新增；本次为 0。无越界。

## 3. 配对结果

### 模拟器与独立真值

| CPU 集合 | 计划图数 | 实际模板族 / 来源页 / 变体 | 尝试 / 拒绝 / 入集 | 独立抽查对数 / 问题 | 用时 s / 图每秒 / RAM 峰值 MiB / 磁盘 MiB |
|---|---:|---|---|---|---|
| smoke | 12 | 1（dev 族）/ 6（S0）/ 2（原图、左加白） | 12 / 0 / 12 | 6 个标注恢复 + 结构质检，0 问题；重生成 12/12 像素与规范 GT 一致 | 0.35 / 34.1 / null / 1.2 |
| dev | 120 | 1（dev 族）/ 24（D1–D4）/ 5 | 120 / 0 / 120 | 24 个标注，0 问题；重生成 120/120 | 4.27 / 28.1 / null / 12.3 |
| reserve | 120 | 1（结构不同的 reserve 族）/ 24（R1–R4）/ 5 | 120 / 0 / 120 | 裁判汇总：24 个标注（同一执行端，内部自检）恢复 + 结构质检 0 问题；重生成 120/120；近重复跨集 0、重复内容 0、同像素异标签 0 | 4.29 / 28.0 / null / 12.2 |

RAM 峰值未单独插桩（null）。开发与一次性检查分组：D2、D3 用于写 P1，D4 用于复查，D1 原图与左加白 10% 共 6 对锁定到候选冻结之后，D1 其余 3 个变体与 reserve 一起放在 `locked/` 目录，开发命令无 `--unlock` 读不到（测试与 CLI 均拒绝）。标注者即执行端本人，已看过 D2–D4 全部输出；reserve 由同一执行端生成与质检，属内部自检，不是盲测。独立样本只按来源计：6 个检查来源，不是 12 个独立文档。

### 同一批输入，比较干预

三组分开报告。**S · 自造块**（CPU，无轨迹）：6 类 × 来源 × 2 种模拟检测器顺序（`gt` = 阅读序，`ysorted` = 按中心 y 排序）。**R · 12 条封存实机轨迹**：6 对检查页各一次 B1 采集。**H · R003 公开页旧轨迹**：7 页，无 GT，只报差异。E0 先核对：V 通过；A 回放 12/12、B 回放 12/12 与实跑 Markdown 逐字节相同；两进程一致；沙箱网络 0、权重 0、成品/GT 目录 0、子进程 0、模型库 0。

| 路径 | 唯一改变 | 适用块 / 全部块 | 整页全对 / 应评页 ↑ | 关键错误 / 应评字段 ↓ | 顺序错误 / 应评关系 ↓ | 相对 E0 的绝对差与单位 |
|---|---|---|---|---|---|---|
| E0 · P0 | 原轨迹原策略 | 70 / 70 | 10 / 12 | 0 / 0（表格拓扑 2 页） | 0 / 46 | 与实跑逐字节、结构和终态一致 12 / 12 |
| E1 · 仅裁判 | 只纠正可对齐块的顺序 | 70 / 70 | 10 / 12 | 0 / 0 | 0 / 46 | 移动 0 块（12 页均无需移动） |
| E2 · 仅裁判 | 只纠正唯一配对块的文字 | 64 / 70 | 10 / 12 | 0 / 0 | 0 / 46 | 每页替换 2–9 块，判定不变 |
| E3 · P1（冻结 `bf1d757`） | 栏感知阅读顺序，仅几何 | 70 / 70 | 10 / 12 | 0 / 0 | 0 / 46 | 移动 0 块；字节变化 0 / 12 页 |

应评字段按块内金额/符号/单位/小数点提取；E0 关键字段错误 0（语义归一化后），原始字节标准另列：64 个可比文本块中 43 个字节完全相同，21 个差异全部为表示层（`m³` ↔ `$ m^{3} $`、`1590%` ↔ `1590 %`），语义 64 / 64 相同。E1 与 E2 不相加；E1、E2 是裁判诊断上界，不是候选收益。

E4 上游问题（12 页，整页分母保留）：漏框 0、额外框 0、错合并 0、类别变化 0、多对多 0、截断 0、未判 0；唯一真实错误为 `numeric_right_aligned` 原图与加白各 1 处表格拓扑：期望 5 行 × 4 列无合并，实际 5 行 × 5 列且表头第 4 格 `colspan=2`（`库存` 列 4 个空单元，数量被放到合并的 `单位` 表头下），需重新识别才能修，不能由旧响应推测收益。

| 分组及同一输入对照 | 错→对 | 对→错 | 错→另一错 | 未变 | 未判 | 总数 | 新增关键错 / 丢页 / 静默回退 |
|---|---:|---:|---:|---:|---:|---:|---|
| R · 实机检查页 E0→P1，按版式：dialogue 2、numeric 2、single 2、bordered 2、formula 2、twocol 2 | 0 | 0 | 0 | 12 | 0 | 12 | 0 / 0 / 0 |
| S · 自造块 D2+D3 E0→P1（24 页） | 2 | 0 | 0 | 22 | 0 | 24 | 0 / 0 / 0 |
| S · 自造块 D4（复查，12 页） | 1 | 0 | 0 | 11 | 0 | 12 | 0 / 0 / 0 |
| S · 显式合成负控：并排对话 D4（奇数轮右移 50%）E0→P1 | 0 | 1 | 0 | 0 | 0 | 1 | 逆序 0 → 12 |

S 组的 3 处错→对全部是 `twocol_span_title` 在 `ysorted` 检测器下（D2 9 处、D3 12 处、D4 9 处关系逆序 → 0）；同一构造下的真双栏仍被修复。D4 未用于写 P1。

| 同一策略跨扰动 | 两者全对 | 仅原图对 | 仅变体对 | 两者都错 | 未判 | 字节变化 / 配对数 | 语义变化 / 配对数 |
|---|---:|---:|---:|---:|---:|---|---|
| P0 · 真实加白（原图 vs 左加白 10%，6 对） | 5 | 0 | 0 | 1 | 0 | 3 / 6（受控平移对照，见下） | 0 / 6 |
| P1 · 真实加白（同 6 对） | 5 | 0 | 0 | 1 | 0 | 3 / 6 | 0 / 6 |

受控平移（只平移记录坐标、不改像素，经 `shift_run` 重封、V 通过、A 回放）与真实加白的同源原图/左加白 Markdown 做对比，图片标签只按事先约定规范化文件名坐标与宽度百分比、不删标签：字节相同 3 / 6（numeric、bordered、twocol），不同 3 / 6（dialogue 第 4 行、single_column 第 2 行、formula 第 7 行），差异为表示层；语义 6 / 6 相同。负号、小数点、单位、表头归属、公式、图片引用与几何错误的分子分母：负号 0 / 64、小数点 0 / 64、单位 0 / 64、表头归属 2 / 70（numeric 两页）、公式 0 / 2、图片引用 2 / 2 存在且归属正确、逆投影几何误差：白边为零（纯平移），缩放与旋转按四角点逆投影，裁判测试中 23 个页面 × 3 变体全部对齐（IoU = 1）。模拟与真实的共同错误：无线右对齐表的拓扑在真实页上错、在自造块上对（自造块的表格内容直接来自 GT）；独有错误：真实页的表示层差异（内联数学）；稳定区域：单栏、双栏、对话、有线表、图文公式五类两版全对。

### 0.9B 调用与资源

| 来源 / 类型 / 首遍或缓存 | 唯一区域 / 已确认正确 / 未知 | 逻辑请求 / HTTP 尝试 / 重试 | 命中 / 未知 | 可归属 ms / 无法归属请求数 |
|---|---|---|---|---|
| paragraph_title（正文标题，首遍） | 16 / 16 / 0 | 16 / 16 / 0 | 0 / 0 | 1,188.0 / 0 |
| text（正文、说话人、话语，首遍） | 40 / 40 / 0 | 40 / 40 / 0 | 0 / 0 | 4,487.0 / 0 |
| table（有线表、无线表，首遍） | 4 / 4 / 0 | 4 / 4 / 0 | 0 / 0 | 1,125.0 / 0 |
| display_formula + formula_number | 4 / 4 / 0 | 4 / 4 / 0 | 0 / 0 | 203.0 / 0 |
| figure_title（图题） | 2 / 2 / 0 | 2 / 2 / 0 | 0 / 0 | 124.0 / 0 |
| 其他（vision_footnote 注释） | 2 / 2 / 0 | 2 / 2 / 0 | 0 / 0 | 234.0 / 0 |
| image（图片块） | 2 / 2 / 0 | 0 / 0 / 0 | N/A | 0 / 0（按设计不发请求） |
| 未归属 | 0 | 0 | 0 / 0 | 0 / 0 |
| 总计 | 70 / 70 / 0 | 68 / 68 / 0 | 9（服务端完整缓存命中，加白页复用原图裁图）/ 0 | 7,361.0 / 0 |

服务端账本：请求开始 68、图像编码 59、完整缓存命中 9（68 − 59 = 9，与逐请求一致）、prompt eval 2,896.1 ms、eval 3,553.4 ms、缓存驱逐 0。

| 范围 | 尝试 / 成功 / 失败 | 墙钟 s / 页每秒 | P50 / P95 ms | 专用显存 MiB 空闲 / 常驻 / 热峰 / 全程峰 | 0.9B 请求每页 / 回退数 |
|---|---|---|---|---|---|
| B0 既有可比对照 | null | null | null | null（本轮无 B0，预算不允许额外运行） | null |
| B1 实机采集，无预热，含记录开销 | 12 / 12 / 0 | 33.80（页时间之和）/ 0.355 | 2,719.9 / 3,301.1（全部）；热页 2,711.9 / 2,917.3 | 1,094.8（空闲中位）/ 常驻 null（单遍无法区分加载与常驻）/ 3,875.8 热峰 / 3,875.8 全程峰，相对空闲 +2,781.0 | 5.67（68 ÷ 12）/ 0 |
| 离线各版本（E0–E3 回放与自造块） | 12 + 12 + 12 + 36 | 不适用 | 不适用 | 不适用 | 模型 0、网络 0 |

可复算公式：`可归属 ms = Σ(response.mono_ns − request.begin.mono_ns) ÷ 1e6`，按每个逻辑请求的最后一次成功尝试；失败计时无（0 失败）；显存采样周期 100 ms（中位 100.4），最大空档 101.1 ms，活动采样 413、空闲 50，无告警；冷启动首输出 10.66 s（服务就绪 2.11 + 管线就绪 6.84 + 首页 3.73 s）。并行重叠：无（并发 1）。不可比项：无 B0 同图对照。纯后处理实际少发请求数 = 0（规则在全部请求发出后只置换列表）；潜在可替代区域 = 本轮无：已确认正确且代价最高的块是 p000 r0 的 `paragraph_title` 343 ms（冷启动首页）与 p002/p003 r1 的 `table` 各 297 ms（裁图 197 × 868），可见筛选条件 `label = table ∧ 裁图宽 ≥ 800 px`，最易误接管的反例正是这两页的无线表——0.9B 在那里已把 4 列读成 5 列，小模型接管需先证明拓扑正确。

## 4. 本轮验收

| 检查 | 判据与实测证据 | 通过 / 未通过 / 未测 |
|---|---|---|
| 可复现、结构、几何 | 锁定字体与种子重建：smoke 12/12、dev 120/120、reserve 120/120 解码像素与规范 GT 一致；54 个标注经独立实现恢复（阅读序拓扑排序、行金额求和、表拓扑重建、参考文本重组）全部一致；结构错误 0；白边逆投影误差为零（纯平移），缩放 75% 与旋转 1.5° 按四角点逆投影，裁判测试 23 页 × 3 变体对齐 IoU = 1；QC 曾检出 `∇` 与 Unicode 下标缺字形（reserve R2/R3），修复为按字符回退字体后重建全组 | 通过 |
| 真值与隔离 | 跨集重复 0、近重复 0、同像素异标签 0（歧义分母 0）；D1 与 reserve 在 `locked/`，开发命令与 QC 无解锁读不到（测试）；E3 在 guard 子进程运行，唯一读根为剪裁后的轨迹：GT 目录打开 0、裁判目录打开 0、权重打开 0；子进程计数中的网络 1、子进程 3、模型库导入 1、探测 10 为 PaddleX 导入期的环境探测，均被拦截，与 R003 记录的模式相同 | 通过 |
| 故障注入 | 漏负号 12/12、小数点偏移 12/12、单位错 9/9、表头串列 9/9、跨栏错序 23/23、删末段 23/23、漏图 4/4、错绑图片 4/4（注入 / 检出相同，分母为适用页面数）；同像素异标签与内容矛盾由 `qc_gt` 的 row_hole / sum_minor / order_cycle 测试覆盖 | 通过 |
| 防止空解 | 空输出 → `blank_output`；恒定输出两次相同但判错；复制上页 → 块为空判错；错配页（全部框偏移 2000 px）→ 全部漏框；推理失败按错计 | 通过 |
| R003 对接与候选 | 输入权限（A 只读 parsed_blocks/header/layout，B 不读 parsed_blocks，E3 只读剪裁轨迹）；V 通过；A/B 12/12；派生副本（受控平移）`shift_run` 重封后 V 通过；P1 与候选按冻结顺序提交；真实资料交叉核对：R003 公开双栏页 p004 原始检测输出已是栏优先，P1 会移动 0 块；否决条件第 2 条（仅合成有效）已触发 | 通过 |
| 独立复核（像素先于预测） | 未做：公开页预测在写任何独立参考之前已被看过，只报差异 | 未测 |
| reserve 盲测 | 同一执行端生成与质检，内部自检 | 未测（非盲测） |

## 5. 复现与原始证据摘录

```powershell
# 在 HeuristicDoc-R004 worktree 根目录、干净已提交树（measured 4cca401）上执行；私有位置只经环境变量绑定。
$Orig = $env:HD_ORIG; $Repo = $env:HD_ROCM_REPO; $env:HD_LEDGER = Join-Path $env:HD_EXP_ROOT 'ledger\r004-budget.sqlite3'
$P = Join-Path $Orig '.venv-b0\Scripts\python.exe'; $M = @('-B','-X','utf8','-m','scripts.r004')
& $P -B -X utf8 -m unittest discover -s tests -p 'test_*.py'                        # 159 项通过（98 既有 + 61 本轮），0 失败，退出码 0
# CPU：模拟器（D1 与 reserve 需 --unlock）、质检、自造块实验（D2/D3 写 P1，D4 复查）；退出码均 0
foreach ($s in 'smoke','dev','reserve') { & $P @M sim --split $s --out runs/r004/sim --unlock 'generation-stage' }
foreach ($s in 'smoke','dev','reserve') { & $P @M qc --split $s --sim runs/r004/sim --out "runs/r004/qc-$s.json" --unlock 'judge-stage' }
& $P @M sim --split smoke --out runs/r004/regen --regen-check --unlock regen         # 12/12 像素与 GT 一致
& $P @M selfmade --sources D2,D3 --out runs/r004/selfmade-p1.json                   # E0→E3 2/0/22
& $P @M selfmade --sources D4 --out runs/r004/selfmade-p1-d4.json                    # E0→E3 1/0/11
# 台账：封印初始化 → 对账三个 worktree → 状态（prior 0 / new 0 / remaining 12）；退出码均 0
& $P @M ledger init --slots config/r004/slots.json --r003-history reports/r003/results.json
& $P @M ledger reconcile --scan-root (Join-Path $env:HD_EXP_ROOT 'HeuristicDoc\runs') --scan-root (Join-Path $env:HD_EXP_ROOT 'HeuristicDoc-R003\runs') --scan-root runs
# 实机（历史记录，禁止重复消耗额度）：无预热受限驱动，台账逐页预留后才调用管线；在采集提交 4e753bf 上执行，退出码 0
& $P @M capture --rocm-repo $Repo --server $env:HD_LLAMA_SERVER --assets (Join-Path $Orig 'models\r002') --luid 0x00000000_0x00013af9 --hip-device ROCm0 --driver 32.0.32029.2010 --bench-id xtx-01 --port 8118 --images runs/r004/check-images --out runs/r004/b1-check --i-confirm-no-warmup
# 裁判（measured 4cca401）：V/A/B、E0–E4（E3 为 guard 子进程）、受控平移对照、成本；公开页只读；汇总；退出码均 0
& $P @M check --run runs/r004/b1-check --sim runs/r004/sim --out runs/r004/check --rule P1 --candidate-commit 76a86aacda60d599a3308aab3a90577219605b71
& $P @M historical --run $env:HD_R003_EXAMPLES_RUN --out runs/r004/historical
& $P @M summarize --sim runs/r004/sim --runs runs/r004 --out reports/r004/results.json --base ef380710241c3aee7868676cbcc9687c2aba0cae --measured 4cca401285531ff13ae51ce0bb483be1516b53f5 --status PARTIAL --p1-freeze bf1d7577fcaa2d22e1aa33e5734616e91bda7c71 --candidate-lock 76a86aacda60d599a3308aab3a90577219605b71 --ledger $env:HD_LEDGER --capture runs/r004/check --historical runs/r004/historical
# 12 个代码提交（base 之后，按时间）：afc735f 台账 · 1ca018a 模拟器 · 5f5e906 裁判 · bf1d757 P1 冻结 · 76a86aa 候选锁定 · c028230 采集驱动/成本/CLI · 4e753bf 台账封印修正（采集提交）· 8e903f1 E1 助手 · 88356b6 E2 助手 · d0f80ad GT 紧贴框 · dbf4e2a 裁判负号/归一化 · 4cca401 汇总瘦身（measured）
```

```text
# 台账：初始化 → 对账 → 采集后（路径只经 $HD_LEDGER 绑定）
{"initialised": true, "slots_sha256": "8241a714405afa2db11a057633c68c86eef9a579b66060d309d732da656f158a", "ledger_basename": "r004-budget.sqlite3"}
{"imported": 0, "unknown": [], "slots_sha256": "8241a714…"}
prior_dev_attempts 0  new_dev_attempts 0  official 0  reserve 0  extra_warmup 0  smoke 0  remaining 12
prior_dev_attempts 0  new_dev_attempts 12  failed 0  refused {}  remaining 0  anomalies {prior_unknown: false, stale_runner_locks: 0, runner_active: false}
# capture 末行（runs/r004/logs/capture_b1-check.log）
recorded runs\r004\b1-check b1r4-6c8f3b9800 attempts 12 failures 0 refused 0 warmup 0 seal 9202aad3e641a1946a4e097f7f023bd6fe1f39704b0037df0652adde97b7902f
# run.json：commit 4e753bf…；warmup []；cold_start true；server_ready_s 2.11；pipeline_ready_s 6.84；cold_first_output_s 10.66；events 292；terminals 12 × ok
# 显存：interval 100 ms，idle_median 1094.8 MiB，peak_dedicated 3875.8 MiB，max_gap 101.1 ms，warnings []
# 损坏轨迹（tests.test_r004_rules.ReplayEntryTests）：8/8 种损坏在解析前拒绝，prepare 调用 0；R003 入口对损坏副本会调用 prepare（披露）
# check.json：E0 verify_ok true；assembly {rows 12, ok 12, model_calls 0, network_calls 0}；response 同；live_identical 12 / 12（A 与 B）
# E3 guard（每页相同）：{network_attempts 1, process_spawns 3, model_lib_import_attempts 1, model_lib_probes 10, outside_opens 0, judge_opens 0, weight_opens 0}
# E4 合计：missing 0 extra 0 category_changed 0 wrong_merge 0 many_to_many 0 matched 70 / 70
# numeric_right_aligned：expected [5, 4, []] got [5, 5, [[0, 3, 2]]]（原图与加白相同）
# 自造块 D2,D3：E0_to_E3 {wrong_to_right 2, right_to_wrong 0, unchanged 22, total 24}；D4：{1, 0, 11, 12}
# 受控平移 vs 真实加白：identical_after_img_normalisation true ×3（numeric/bordered/twocol），false ×3，语义 6/6 相同
# 成本：total {unique_regions 70, confirmed_correct 70, logical_requests 68, http_attempts 68, retries 0, attributable_ms 7361.0, unattributable 0}；server {request_starts 68, image_encoded 59, full_cache_hits 9}
# historical.json：verify_ok true，replay_ok true，model_calls 0；p004（真实双栏）P1_would_move 0；p005（旋转 90° 竖排）P1_would_move 34 / 34
# results.json SHA-256 43be745f39f21c1e2d1be2deebdd6143cf34f82f0f258f00379256333ba7f13a（Git 规范化为 LF 后的提交 blob）（measured 4cca401 上生成）
```

统计来源：smoke/dev/reserve 行来自 `manifest-*.json` 与 `qc-*.json`；采集行来自 run.json / pages.jsonl / seal.json；E0–E4 与成本来自 `check.json`；自造块来自 `selfmade-p1*.json`；公开页来自 `historical.json`；台账来自 SQLite 状态。原始轨迹、裁图、逐页预测与日志只留本机。

## 6. 失败与反例

**稳定但错**：`numeric_right_aligned` 原图与左加白两页输出同一错误拓扑（5 行 × 5 列、`库存` 空列、`colspan=2` 表头），E1/E2/E3 均不改变判定；首次分歧在识别响应（表格 OTSL→HTML），不在后处理；影响 2 / 12 页、1 / 6 类；原因待排除：加白页的裁图像素与原图相同（缓存命中 9 次包含该页），所以不是像素扰动造成，而是该无线右对齐版式本身让 0.9B 读错列数。

**字节变但语义正确**：64 个可比文本块中 21 个原始字节不同、语义相同（`m³` ↔ `$ m^{3} $` 12 处、`%` 前空格 9 处）；受控平移与真实加白的 Markdown 3 / 6 页字节不同、语义 6 / 6 相同。原始字节标准保留并单列，不计入语义判定。

**规则修好**（仅合成）：`twocol_span_title` 在 `ysorted` 检测器下 D2 9 → 0、D3 12 → 0、D4 9 → 0 处逆序；真双栏同构造 9 → 0。**规则破坏**：并排对话合成负控 0 → 12 处逆序（对→错 1）；真实公开页 p005（旋转 90° 竖排，无 GT）P1 会移动全部 34 个有序块——预测的破坏类别"非 LTR 竖排"，未在六类检查页中，只作差异报告。**真实页上规则空操作**：12 页移动 0 块，检测器输出已是栏优先。回答 followup 的问题：仅凭 bbox 几何不能区分并排对话与双栏正文（两者 x 间隙模式相同），区分线索（气泡边框、说话人标签内容）不在 P1 声明的输入内。

**裁判自身缺陷（采集后发现，三轮修正，均无实机追加）**：(1) GT 框为布局单元宽而非紧贴渲染框，短文本（标题、说话人标签）与检测器紧贴框 IoU < 0.5 被计为漏框，影响首轮 12 页全部"漏 n00"——`d0f80ad` 修正，QC 增加紧贴度检查；(2) `amounts()` 的负号正则只认 ASCII `-`，GT 的 U+2212 被当作正号，真发生漏负号时关键字段检查会漏检（当时靠文本比较兜底）——`dbf4e2a` 修正并加直接测试；(3) 内联数学与单位前空格被当作文本/关键字段错误——同一提交改为预声明的表示层归一化，原始字节另列；(4) E1/E2 助手各一处 bug（自由变量；在 B 束上取 A 束才有的 parsed_blocks）——`8e903f1`、`88356b6`。每次修正后像素逐字节不变、自造块分桶不变、裁判全部重跑。

**其他**：reserve QC 检出 `∇` 与 Unicode 下标缺字形（2 页），改为按字符回退字体后重建整个 CPU 分组；首个台账被自身封印拒绝（0 次尝试），删除重建。主动注入 8 类全部检出；自然失败 1 类（表格拓扑）。

## 7. 结论与下一步

decision.action = **HOLD**，decision.module = **null**。主假设"阅读顺序是一类可被后处理规则修复的真实错误"**未成立**：实机检测器在真实双栏页上已是栏优先顺序，E1 顺序神谕在 12 页上移动 0 块、E2 文本神谕不改变任何判定，顺序与文字都没有可挽回空间；P1 的收益只在 y 排序的合成检测器下存在，触发预注册撤回条件第 2 条，候选**撤回**，保留为"下一步可验证的假设"而非结果。实机唯一的真实错误（无线右对齐表拓扑）在识别层，改上游裁图或模型会使下游响应失效，不能由旧响应推测收益；它对应 TASK §7 的"固定裁图的专用模型对照"方向。只适用于合成或探索的证据：S 组全部 3 处错→对、并排对话破坏案例；只适用于公开页的差异：p005 的 34 块移动；未知：reserve 的任何实机表现（按预算未送模型）、B0 同图对照、公开页独立参考。

若审阅者愿意给出一个可证伪的 R005 实验，建议只做一项：对 `numeric_right_aligned` 这一类无线右对齐表，把固定裁图（不改编码、解码与请求重试）送一个表格专用模型或同一 0.9B 的表格提示，只看拓扑是否从 5 列回到 4 列、`库存` 列是否非空；可否决它的结果：专用模型同样给出 5 列或把数量放到合并表头下，则说明限制在版式本身而非模型容量。在此之前暂停：默认策略不变，`task/CURRENT` 不改，不合并，不执行 R005，等待审阅。
