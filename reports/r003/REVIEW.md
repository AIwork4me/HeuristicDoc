# R003 · 从真实推理轨迹重建一页文档（旁路记录与 A/B 回放）· 第 2 次提交

状态 PARTIAL

第 2 次送审，取代第 1 次提交的 head `64ab6cfbe52d94829d56f6370b59490c227cb93d`（measured `0e1c2a6`）。按上轮意见补证，保留第 1 次的全部采集与结论边界。

**先把三类"一致"分开**：周期 5 的 B1 轨迹上，A 回放 45 次成功重建（Markdown 逐字节 + JSON 去绝对路径后相同）+ 3 次组装异常（真实组装路径产出空 Markdown，空检查抛出）+ 0 次错误事件重建；B 回放 45 次成功重建 + 3 次组装异常 + 2 次错误事件重建。回放对响应阶段失败**不再只是"阶段 + 错误类型"相同**：从授予的错误事件按 openai 3.76.1 的格式重建原因文本，2/2 与实跑终态文本逐字相同；新增离线故障矩阵用回环 stub 驱动真实 PaddleX `_worker_vlm` 链，4/4 个 500 页与 4/4 个断连页的实跑异常与回放重建逐字相同，回放沙箱零网络、零模型调用。

**必须披露的偏差**：5 个正式失败页在第 1 次送审的 5 个周期里**各执行了 5 次，共 25 次尝试**（任务书允许每例最多 1 次）；上轮正文写的"各重现 1 次"只对报告采用的周期 5 成立。本轮正式页执行 0 次。

**62 次缓存命中改为逐请求账本**：4 次是 500 后的 SDK 重试（与前一异常请求同 prompt 长度、同生成长度，精确配对；两个事件各 3 次 HTTP 请求、1 次图像编码、2 次命中，三次输出完全相同），58 次是重复提示，服务端对每一次都自报 `sim = 1.000`，但服务端日志没有请求体，仅凭日志只能对 2/58 次唯一回指到原请求；B1 受控运行给出请求级证据：214/214 次命中都对应上一遍同一 (图像 sha256, 提示)。

**配对耗时修正**：按 (页, 遍) 配对，B1−B0 四对（周期 5 两对 + v2 重测两对）均值 +290 / +292 / +233 / +270 ms，中位 +163 / +165 / +146 / +199 ms，83/84 个差为正；上轮只给了一对的中位数并以"每页 +163 ms"概括，均值实为 +290 ms。

**稳健性与 C 路径**：只平移区域记录（不改像素）时，A/B × 左/右四组 JSON 均 21/21 等于"原图 JSON 平移后"，Markdown 文本 21/21 不变，唯一字节差异在图片块 `<img>` 标签（文件名内嵌绝对坐标、显示宽度按页宽百分比）——按我上轮预先声明的"任何字节差异即否决"标准，含图片块的 6 次尝试被否决，原因已定位为真实转换器的行为；真实加白像素经全链路（CPU 布局 + HIP 服务 + 重组）各 2 遍：42 次尝试、0 次失败，左加白 3/7 页、右加白 2/7 页 Markdown 与同运行原图逐字节相同（去掉图片标签后各 4/7：加白改变了逆投影后仍能匹配的框的裁图像素，3 页 + 3 页的识别文本随之改变 1–2 行；同像素第 2 遍对第 1 遍 21/21 相同，差异不是噪声）。

**尚不能证明**：减日志模式、同文本异像素与异裁图两个缓存对照、按块类型的耗时归属、正式评分（DEV 标注与评分环境仍缺）。**请裁决两项**：(1) 错误事件重建在离线真实 worker 链上得到逐字相同的异常后，是否接受为"失败类型一致"；(2) 正式失败页 25 次执行超出授权（每例 5 次）如何处置——本轮未再执行，建议后续任何正式页复现都按单次授权。

## 1. 版本与范围

| 项 | 实测记录 |
|---|---|
| 父任务、上次审阅和允许范围 | R003 / PR #3 第 1 次送审（head `64ab6cf`，measured `0e1c2a6`），审阅决定 REVISE，八项意见见 §2。授权不变：旁路观测、故障诊断、回放、公开例页与自造页上的稳健性与 C 对照；禁止新增正式集推理（本轮正式页 0 次）、不改模型/参数/阈值/评分器、不合并、不进入 R004。 |
| base_sha | 600cee53bae5bd26bd4b382acf554ca7a56f8515（`task/CURRENT` = r003） |
| measured_sha | 591d0a157003938a9a4dc4ccb805fc50fdedd1c1。本轮全部 GPU 采集、故障矩阵、修订与平移在其父提交 `32a2f5d65ebd68db3d9d1b2a0850362d9967cab6` 的干净树上执行，二者只差汇总脚本一个文件（`git diff 32a2f5d 591d0a15 --stat` = scripts/r003/summarize.py：账本读取层级修正与汇总分支覆盖修正），推理、记录、回放、审计代码逐字相同；每个 run.json 的 `commit` 字段可核对。周期 5 的 b1-failures、link-b1-smoke、b1-examples-1/2 仍是 `0e1c2a6` 的采集（记录器 v1）；本轮用 v2 记录器重测 B1 透传 b1-examples-3/4。 |
| 第一版与本次修改 | 第 1 次：12 个代码提交（341cf045…0e1c2a6）。本次：6 个提交（591d0a1、32a2f5d、bc14e3d、9acc7e6、685fdb2、3959e8d，按时间倒序），只改审计、回放/裁判、修订、稳健性、故障 harness 与汇总；推理路径与记录边界不变，记录器 v2 = v1 + 传输层异常应答（无传输错误时不触发，见 §6）。单一变量原则不变：每个新实验只改一个因素（§3 各表注明）。验收条件沿用 TASK §6，未降低。 |
| 环境与模型 | RX 7900 XTX（LUID `0x00000000_0x00013af9`，DXGI index 0；同名无计数器适配器在 index 2），驱动 32.0.32029.2010，Windows 11 build 26300，Python 3.11.18，i7-13700K；paddleocr 3.8.0 / paddlex 3.8.0 / paddlepaddle 3.2.1（布局 PP-DocLayoutV4 在 CPU）；llama.cpp b9884 HIP 服务，`llama-server.exe` SHA-256 26a27d75…7f28，每次启动日志均有 `offloaded 19/19 layers to GPU` 与 `CLIP using ROCm0 backend`；openai 3.76.1 / httpx2 2.18.4；服务参数、资源校验、管线配置与 R002 相同（`pipeline_sha256` 见 results.json `environment`）。离线故障 harness：无 GPU、无 llama-server、无模型权重，回环 stub 在 127.0.0.1 应答 OpenAI 兼容接口，其余全部为真实代码。 |
| 数据与协议 | 周期 5（第 1 次）：smoke 3 张合成页 + 独立 3 张预热图，先 B0 后 B1；examples 7 张公开例页，B0 两运行、B1 两运行，各 3 遍，batch 1、并发 1；failures 5 个正式失败页隔离目录各 1 次（仅周期 5 计入报告，全部周期共 25 次见 §2/§6）。本轮：fault-input = 3 张合成页 + 1 张公开例页（4 个故障运行，各 1 遍）；robust-input = 7 张公开例页 × {原图, 左加白 10%, 右加白 10%}，B1 两遍；b1-examples-3/4 与周期 5 同输入各 3 遍。计时边界 path-through-md-and-json-close-v1；显存采样 100 ms；服务日志 4 级。不同队列不合并计时与分母；故障 harness 的耗时不与实跑比较。 |

## 2. 上轮意见处理

优先级为执行端按 TASK §6 归类（P0 改变结论或口径，P1 影响可复现性）。

| 优先级与原意见 | 采取的动作 | 实测证据和变化 | 仍未解决的部分 |
|---|---|---|---|
| P0 区分 45 次成功重建、3 次组装异常、2 次错误事件重建 | compare 把 matched 拆成 rebuilt_identical / failure_reproduced_replayed_path / failure_rebuilt_from_error_events，并记录重建原因是否与实跑逐字相同；回放按 openai `_parse_status_error_response` 从记录的错误体重建 `Error code: <status> - <error.message>` | 旧：A 48/48、B 50/50 统称"逐字节相同"。新（周期 5，smoke 3 + examples 42）：A 45 次成功重建 + 3 次组装异常 + 0 次错误事件重建；B 45 + 3 + 2；错误事件重建原因逐字相同 2/2；组装异常（`ValueError: Blank Markdown`）逐字相同 3/3 | 错误事件重建不运行任何流水线代码，其合法性由 §3.5 的离线真实 worker 链测试支撑，仍需审阅者接受口径 |
| P0 补充离线合成 worker 故障测试 | 新增 `fault` 子命令：回环 stub 应答 /health、/v1/models、/v1/chat/completions，真实 PaddleOCRVL 3.8.0（CPU 布局、裁图、合并、DocVLM 预测器、OpenAI SDK 原生重试、PaddleX `_worker_vlm` 线程及其 RuntimeError 包装）在合成页 + 1 张公开例页上运行，B1 记录、V、A/B 回放、裁判与实跑完全相同 | 4 个运行（控制 / 全部 500 / 每三条 500 / 断连）全部 V 通过；500 全部：4/4 页在真实 worker 链以 `RuntimeError: Exception from the 'vlm' worker: Error code: 500 - The model produced output that does not match the expected peg-native format` 失败（与正式失败页逐字相同），失败请求各 3 次 HTTP 尝试，B 回放 4/4 逐字重建；断连：`… worker: Connection error.` 4/4 逐字重建；每三条 500：3 次失败响应全部被 SDK 原生重试吸收，0 页失败；控制 4/4 成功且 A/B 逐字节重建 | 合成故障只覆盖三种服务侧异常；PEG 乱码输出（模型侧原因）仍只能由正式页的记录说明 |
| P0 完整性验证通过的合法合成输入修改实验 | `amend` 同时改写文本、响应载荷 content、parse 消费的 raw_results、解析块 content，再重封为新清单；在合成控制运行上做一个数字、一个负号两次修订；独立期望 = 原 Markdown 做同一替换 | 旧：只改文本，V 以两条绑定拒绝（退出码 1），不是合法输入。新：amended2（`4821`→`4822`）与 amended3（`-3`→`3`）V 均 ok=true、退出码 0，重绑记录各 {response_payload 1, parse_raw_results 1, parsed_block_content 1}；A、B 回放输出均**等于**独立期望（4/4），其余 3 页不变；原始 seal.json 不变（runner 核对 OK，verify 仍通过） | 修订只在合成轨迹上做；正式页轨迹未修改 |
| P0 核查五个周期正式失败页实际执行次数 | 新增 `failure_budget`，逐周期读 pages.jsonl 与 run.json | **每例 5 次，共 25 次**（周期 1–5 各 5 次，输入摘要相同，25/25 同阶段失败：assemble 3 × 5、response 2 × 5）；旧正文"各重现 1 次"仅对周期 5 成立。超出任务书"每例最多 1 次"授权 | 偏差不可撤销；本轮 0 次；建议今后按单次授权执行 |
| P0 核查 62 次缓存命中的逐请求对应关系 | 审计改为逐请求账本（id_task、prompt token 数、n_past、sim、图像编码、生成 token 数、结局），每次命中与前一条请求配对；重复提示按 prompt 长度 + f_keep 推出的生成长度给候选集；页序号按归属窗口标注 | 旧：5 秒时间窗启发式 4 + 58。新：62 次命中 = 62 次无图像编码请求（同一集合），全部 n_past = n_tokens、prompt eval 仅 1 token；重试 4 次精确配对（请求 #[2793, 2794, 26858, 26859]）；重复 58 次全部 `sim = 1.000`，候选 2–135 个，唯一 2 次，最近候选间隔 4–1195 个请求；落在 49 个不同页 | 服务端日志无请求体，56/58 次重复提示无法唯一回指；B1 受控运行补足机制证据（见 §3.8） |
| P1 修正配对耗时统计 | `pair()` 增加按 (页, 遍) 的配对耗时：两对 B1−B0、两对交叉、B0−B0、B1−B1；均值、中位、分遍、墙钟、记录器份额 | 旧：只报 b1-1−b0-1 的最小/中位/最大（+62/+163/+960，可复算无误），并以"每页 +163 ms"概括。新：周期 5 两对均值 +290 / +292 ms（中位 +163 / +165），v2 重测两对 +233 / +270（中位 +146 / +199）；均值被两页 magazine 类页面（+600…+1,116 ms）抬高；分遍（b1-examples-3 − b0-examples-1）：第 1 遍均值 390.2 ms，第 2/3 遍 158.0 / 149.9 ms（第 1 遍写对象存储） | 适配器重编码/哈希仍不在计时器内，B1−B0 差中记录器未解释的部分见 §3.2 |
| P1 完成公开开发图左右各加 10% 白边的坐标平移回放与真实全链路对照 | 两组分开：`shift` 只平移记录坐标并重封，A/B 回放后与"原图 JSON 平移后"比较；`pad` 真实加白后 B1 全链路两遍，按逆投影 + 类别 + IoU ≥ 0.5 一对一匹配框，逐级定位首个分歧；C 路径 = 该实跑本身经 V/A/B 裁判 | 记录平移：四组 JSON 21/21 相同，Markdown 文本 21/21 相同，图片块 `<img>` 标签按设计变化（左移后文件名 x 坐标、页宽 +10% 后显示宽度百分比）；真实像素：见 §3.7 表 | 像素变化率未算也未当准确率；无 GT |
| P0 禁止新增正式集推理 | 本轮所有采集只用合成页与公开例页；failures 目录未触碰 | 正式页执行 0 次；正式集与预测目录未读取 | — |

## 3. 配对结果

### 3.1 采集（指标方向：时延越低越好，页/s 越高越好，显存越低越好）

| 运行 | 模式 | 来源 | 记录器 | 尝试 / 成功 / 失败 | P50 / P95 ms（成功尝试） | 页/s（尝试 ÷ 墙钟） | 显存 MiB 空闲 / 热峰 | 最大采样空档 ms | 记录器 s | 服务日志 MiB |
|---|---|---|---|---|---|---|---|---|---|---|
| link-b0-smoke | B0 | smoke | N/A | 3 / 3 / 0 | 2,102.8 / 2,168.3 | 0.4755 | 1,279.6 / 4,053.9 | 100.9 | N/A | 0.03 |
| link-b1-smoke | B1 | smoke | v1 | 3 / 3 / 0 | 2,194.2 / 2,225.3 | 0.4537 | 1,261.3 / 4,057.9 | 100.7 | 0.180 | 0.03 |
| b0-examples-1 | B0 | examples | N/A | 21 / 21 / 0 | 3,033.4 / 7,506.0 | 0.2553 | 1,261.3 / 4,087.7 | 100.8 | N/A | 3.99 |
| b0-examples-2 | B0 | examples | N/A | 21 / 21 / 0 | 3,043.4 / 7,483.7 | 0.2593 | 1,265.1 / 4,061.4 | 100.9 | N/A | 3.99 |
| b1-examples-1 | B1 | examples | v1 | 21 / 21 / 0 | 3,173.7 / 8,332.1 | 0.2377 | 1,265.1 / 4,066.4 | 100.9 | 4.120 | 3.99 |
| b1-examples-2 | B1 | examples | v1 | 21 / 21 / 0 | 3,171.4 / 8,345.5 | 0.241 | 1,265.1 / 4,061.4 | 100.7 | 3.054 | 3.99 |
| b1-failures | B1 | failures | v1 | 5 / 0 / 5 | null / null | 0.2361 | 1,265.1 / 4,204.7 | 100.7 | 0.766 | 0.15 |
| b1-examples-3 | B1 | examples | v2 | 21 / 21 / 0 | 3,149.1 / 8,255.6 | 0.241 | 1,178.1 / 3,971.9 | 101.1 | 3.431 | 3.99 |
| b1-examples-4 | B1 | examples | v2 | 21 / 21 / 0 | 3,180.0 / 8,272.4 | 0.2423 | 1,178.1 / 3,971.9 | 101.9 | 3.184 | 3.99 |
| b1-robustness | B1 | robustness | v2 | 42 / 42 / 0 | 3,260.2 / 8,400.3 | 0.2273 | 1,191.1 / 4,004.2 | 124.2 | 13.916 | 15.94 |

- 墙钟：b1-examples-3 87.14 s，b1-examples-4 86.67 s，b1-robustness 184.75 s（42 次尝试，页/s = 42 ÷ 184.75 = 0.2273）。 记录器开销占比（记录器秒 ÷ 尝试页时间之和）：b1-examples-3 3.94%，b1-examples-4 3.68%。 显存为整卡专用显存空闲中位与热峰，采样 100 ms，无告警。本表不含正式集。

### 3.2 配对耗时（指标方向：差值越接近 0 越好）

| 对照 A → B | 可比尝试 | Markdown 一致 | 差 ms 最小 / 中位 / 均值 / 最大 | 为正 / 为负 | Σ差 s | 墙钟差 s | 分遍均值 ms | 记录器 s | 记录器 ÷ Σ差 | 未解释 s |
|---|---|---|---|---|---|---|---|---|---|---|
| b0-examples-1 → b1-examples-1 | 21 | 21 | 62.1 / 163.1 / 290.1 / 960.3 | 21 / 0 | 6.092 | 6.09 | 368.9 / 180.6 / 320.8 | 4.12 | 0.68 | 1.972 |
| b0-examples-2 → b1-examples-2 | 21 | 21 | 50.7 / 165.2 / 292.0 / 861.8 | 21 / 0 | 6.132 | 6.145 | 494.4 / 229.5 / 152.2 | 3.054 | 0.50 | 3.078 |
| b0-examples-1 → b1-examples-3 | 21 | 21 | 54.0 / 146.3 / 232.7 / 1,115.5 | 21 / 0 | 4.887 | 4.893 | 390.2 / 158.0 / 149.9 | 3.431 | 0.70 | 1.457 |
| b0-examples-2 → b1-examples-4 | 21 | 21 | -316.3 / 198.6 / 269.5 / 871.9 | 20 / 1 | 5.659 | 5.663 | 424.0 / 215.4 / 169.0 | 3.184 | 0.56 | 2.475 |
| b0-examples-1 → b0-examples-2 | 21 | 21 | -496.9 / 7.4 / -59.0 / 47.4 | 13 / 8 | -1.238 | -1.243 | -134.3 / -52.6 / 10.1 | N/A | N/A | N/A |
| b1-examples-3 → b1-examples-4 | 21 | 21 | -500.8 / 5.2 / -22.2 / 96.7 | 12 / 9 | -0.466 | -0.472 | -100.6 / 4.7 / 29.2 | 3.184 | N/A | -3.651 |
| b1-examples-1 → b1-examples-2 | 21 | 21 | -678.8 / -2.3 / -57.0 / 61.7 | 9 / 12 | -1.198 | -1.188 | -8.8 / -3.7 / -158.5 | 3.054 | N/A | -4.252 |

- 配对键 = (页, 遍) = 图片文件名 + 遍号。均值 = Σ差 ÷ 21，与墙钟差 ÷ 21 一致（b1-examples-3：Σ差 4.89 s，墙钟差 4.89 s）；中位数描述典型页，均值描述吞吐，二者相差一倍是因为两页 magazine 类页面贡献了大部分差值。
- B0−B0 与 B1−B1 的同输入自比较给出自然波动范围；B1−B0 的 21 个差全为正且远大于该范围，因此 B1 开销是系统性的。未解释部分 = Σ差 − 记录器计时，含适配器对裁图的 PNG 重编码与哈希（不在计时器内）与页间波动。

### 3.3 确定性与无侵入性（指标方向：一致数越高越好）

| 对照 A ↔ B | 可比尝试 | Markdown 逐字节一致 | 终态一致 | 自然漂移 |
|---|---|---|---|---|
| b0-examples-1 ↔ b1-examples-1 | 21 | 21 | 21 | 0 |
| b0-examples-2 ↔ b1-examples-2 | 21 | 21 | 21 | 0 |
| b0-examples-1 ↔ b0-examples-2 | 21 | 21 | 21 | 0 |
| b1-examples-1 ↔ b1-examples-2 | 21 | 21 | 21 | 0 |
| b0-examples-1 ↔ b1-examples-3 | 21 | 21 | 21 | 0 |
| b0-examples-2 ↔ b1-examples-4 | 21 | 21 | 21 | 0 |
| b1-examples-3 ↔ b1-examples-4 | 21 | 21 | 21 | 0 |
| b1-examples-1 ↔ b1-examples-3 | 21 | 21 | 21 | 0 |
| link-b0-smoke ↔ link-b1-smoke | 3 | 3 | 3 | 0 |

服务端请求数（独立于 B1 记录，来自服务日志账本）：b0-examples-1 开始 324 / 图像编码 110 / 完整缓存命中 214；b0-examples-2 开始 324 / 图像编码 110 / 完整缓存命中 214；b1-examples-1 开始 324 / 图像编码 110 / 完整缓存命中 214；b1-examples-2 开始 324 / 图像编码 110 / 完整缓存命中 214；b1-examples-3 开始 324 / 图像编码 110 / 完整缓存命中 214；b1-examples-4 开始 324 / 图像编码 110 / 完整缓存命中 214。B1 相对 B0：无新增输出差异、无缺页、无错误、无额外模型请求；新增分歧 0，自然漂移 0；首个分歧：未观察到。

### 3.4 回放（指标方向：一致率越高越好；回放耗时只说明可重建，不是整页加速）

| 运行 | 来源 | 模式 | eligible | attempted | 成功重建（逐字节） | 组装异常（真实路径复现） | 错误事件重建 | 不符 | 未判 | 不适用 | 模型 / 网络调用 | 两进程字节一致 | 回放 ms/页 | 证据 B/页 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| link-b1-smoke | smoke | A | 3 | 3 | 3 | 0 | 0 | 0 | 0 | 0 | 0 / 0 | 是 | 11.38 | 118,659 |
| link-b1-smoke | smoke | B | 3 | 3 | 3 | 0 | 0 | 0 | 0 | N/A | 0 / 0 | 是 | 12.11 | 118,659 |
| b1-examples-1 | examples | A | 21 | 21 | 21 | 0 | 0 | 0 | 0 | 0 | 0 / 0 | 是 | 5.09 | 575,666 |
| b1-examples-1 | examples | B | 21 | 21 | 21 | 0 | 0 | 0 | 0 | N/A | 0 / 0 | 是 | 9.33 | 575,666 |
| b1-examples-2 | examples | A | 21 | 21 | 21 | 0 | 0 | 0 | 0 | 0 | 0 / 0 | 是 | 5.06 | 575,675 |
| b1-examples-2 | examples | B | 21 | 21 | 21 | 0 | 0 | 0 | 0 | N/A | 0 / 0 | 是 | 8.7 | 575,675 |
| b1-failures | failures | A | 3 | 5 | 0 | 3 | 0 | 0 | 0 | 2 | 0 / 0 | 是 | 5.26 | 2,183,616 |
| b1-failures | failures | B | 5 | 5 | 0 | 3 | 2 | 0 | 0 | N/A | 0 / 0 | 是 | 8.05 | 2,183,616 |
| b1-examples-3 | examples | A | 21 | 21 | 21 | 0 | 0 | 0 | 0 | 0 | 0 / 0 | 是 | 5.78 | 575,668 |
| b1-examples-3 | examples | B | 21 | 21 | 21 | 0 | 0 | 0 | 0 | N/A | 0 / 0 | 是 | 9.25 | 575,668 |
| b1-examples-4 | examples | A | 21 | 21 | 21 | 0 | 0 | 0 | 0 | 0 | 0 / 0 | 是 | 5.05 | 575,669 |
| b1-examples-4 | examples | B | 21 | 21 | 21 | 0 | 0 | 0 | 0 | N/A | 0 / 0 | 是 | 9.75 | 575,669 |
| b1-robustness | robustness | A | 42 | 42 | 42 | 0 | 0 | 0 | 0 | 0 | 0 / 0 | 是 | 5.85 | 797,277 |
| b1-robustness | robustness | B | 42 | 42 | 42 | 0 | 0 | 0 | 0 | N/A | 0 / 0 | 是 | 10.1 | 797,277 |

- 周期 5 三条成功轨迹（smoke 3 + examples 21 × 2）：A 成功重建 45/45，B 成功重建 45/45；b1-failures：A 组装异常 3/3（2 个 500 页在 A 边界之前失败，记 not_applicable，计入分母），B 组装异常 3/3 + 错误事件重建 2/2，原因逐字相同 5/5。
- 可回放覆盖率：smoke 3/3，examples 21/21（四个运行），failures A 3/5、B 5/5，robustness 见行。V 的尝试数含预热页（A/B 不回放预热）。
- 沙箱拦截计数（回放阶段）：网络 0、权重文件 0、成品目录 0、子进程 0、模型库 0；导入 PaddleX 期间库自身的环境探测被拦截并单列（每进程网络 1、子进程 3、模型库导入 1），均发生在回放开始之前。允许的易变差异仅 `res.input_path` 与 `res.layout_det_res.input_path`。

### 3.5 离线合成 worker 故障矩阵（真实 PaddleX worker 链；指标方向：实跑异常与回放重建逐字相同越高越好）

| 运行 | 故障 | stub 聊天请求 / 失败 | 尝试 / 失败 | 实跑终态（原因文本） | 失败页请求模式 | V | B 回放：错误事件重建 / 逐字相同 | A 回放：成功重建 / 不适用 |
|---|---|---|---|---|---|---|---|---|
| fault-none | none（每 1 条失败） | 8 / 0 | 4 / 0 | ok（合成完成内容） | N/A | 通过 | 0 / 0 | 4 / 0 |
| fault-500-all | http500（每 1 条失败） | 13 / 13 | 4 / 4 | RuntimeError: Exception from the 'vlm' worker: Error code: 500 - The model produced output that does not match the expected peg-native format | p000: 1 请求，各请求尝试次数 3，跳过 0，在途弃 0；p001: 1 请求，各请求尝试次数 3，跳过 0，在途弃 0；p002: 1 请求，各请求尝试次数 3，跳过 0，在途弃 0；p003: 2 请求，各请求尝试次数 1、3，跳过 3，在途弃 1 | 通过 | 4 / 4 | 0 / 4 |
| fault-500-every3 | http500（每 3 条失败） | 11 / 3 | 4 / 0 | ok（合成完成内容） | N/A | 通过 | 0 / 0 | 4 / 0 |
| fault-disconnect | disconnect（每 1 条失败） | 12 / 12 | 4 / 4 | RuntimeError: Exception from the 'vlm' worker: Connection error. | p000: 1 请求，各请求尝试次数 3，跳过 0，在途弃 0；p001: 1 请求，各请求尝试次数 3，跳过 0，在途弃 0；p002: 1 请求，各请求尝试次数 3，跳过 0，在途弃 0；p003: 2 请求，各请求尝试次数 1、3，跳过 3，在途弃 1 | 通过 | 4 / 4 | 0 / 4 |

- 每条失败请求恰 3 次 HTTP 尝试（SDK 默认 max_retries = 2，未改）；同页其余请求注册后未发出（skipped）或在途被弃（aborted_in_flight），与正式失败页的模式相同（p002：15 请求、1 个 3 次 500、12 个未发出）。
- 每三条 500 的运行说明原生重试对**瞬时**故障有效：3 次失败响应都被下一次尝试吸收，0 页失败；而正式页的 PEG 乱码是确定性的（三次尝试内容相同），重试不可能成功。
- 断连运行的记录器 v2 新增传输层应答（`transport: RemoteProtocolError` ×3），回放按 SDK 规则映射为 `Connection error.`；v1 记录器下这些尝试只能被标为 aborted_in_flight。

### 3.6 负控与反作弊

| 项 | 结果 |
|---|---|
| 损坏副本 | 17/17 被 V 拒绝（本轮用当前 V 重新核对，每个报告 ok=false）：corrupt-object 2/2；cross-page-ref 2/2；delete-object 2/2；duplicate-id 2/2；swap-responses 2/2；tamper-manifest 2/2；tamper-seal 2/2；truncate-events 2/2；truncate-failure 1/1 |
| 缺失响应 | 终态前统一结清：注册未发出 → `request/skipped`，在途被弃 → `response/error aborted_in_flight`（同 request_id+attempt），V 要求每个 begin 都有应答；v2 另有传输层错误应答 |
| 合法修订（amend） | 旧：文本单改，V 拒绝。新：amended2 `4821`→`4822`、amended3 `-3`→`3`，V 均 ok=true；A、B 回放输出 = 独立期望（原 Markdown 同一替换）各 2/2；对原运行的裁判：其余 3 页一致，p000 首个分歧 parse；原始 seal.json 不变 |
| 成品与 GT 不可见 | 回放输入目录物理不含 judge/、md/、trace/，judge_opens 0，A/B 仍 100% 重建 |
| 不一致修订的负控 | 单元测试：把合法修订副本的载荷改回原文（只改文本的旧做法）→ V 以两条绑定拒绝 |
| V 的边界 | 若两条响应连载荷一起交换且该页在响应阶段就失败（没有 parse 事件），V 内部没有消费方可比对，识别不到；只能由服务端日志核对 |

### 3.7 稳健性（同源变体成组；像素变化不是准确率）

**记录平移（不改像素，离线）**

| 侧 | 平移对象数 | V | 模式 | 参考 ok | 逐字节相同 | 仅图片标签不同 | 其他 | Markdown 同（去图片标签） | JSON 同（原图平移后） | 含图片块尝试 |
|---|---|---|---|---|---|---|---|---|---|---|
| left | 192 | 通过 | assembly | 21 | 18 | 3 | 0 | 21 | 21 | 6 |
| left | 192 | 通过 | response | 21 | 15 | 6 | 0 | 21 | 21 | 6 |
| right | 72 | 通过 | assembly | 21 | 18 | 3 | 0 | 21 | 21 | 6 |
| right | 72 | 通过 | response | 21 | 18 | 3 | 0 | 21 | 21 | 6 |

- 规则：左加白 x += W′ − W、页宽 W′ = round(1.1·W)；右加白 x 不变、页宽 W′。布局框、四边形、合并后块、页眉宽高、解析块与最终 JSON 全部按同一规则平移；裁图像素、文本、分数、顺序与 warp 参数不动。
- 唯一的 Markdown 差异在图片块 `<img>` 标签：文件名 `img_in_image_box_<x1>_<y1>_<x2>_<y2>.jpg` 内嵌绝对坐标（B 从平移后的 bbox 重新生成；A 沿用记录的 image_path 所以左移不变），`width="N%"` 为裁图宽 ÷ 页宽（页宽 +10% 后 11% → 10%）。文本内容 21/21 相同，JSON 21/21 精确等于平移后的原图 JSON。

**真实像素（左/右各加 10% 白，B1 全链路两遍，取第 1 遍与同运行原图比较）**

| 侧 | 页数 | Markdown 逐字节同 | 首个分歧分布 | 框匹配 / 缺 / 多 / 类别变 / 顺序变 | 原框数 → 变体框数 | 裁图摘要相同 / 原 | 响应文本相同 / 原 |
|---|---|---|---|---|---|---|---|
| left | 7 | 3 | crop 3、layout 4 | 128 / 4 / 4 / 0 / 16 | 132 → 132 | 15 / 107 | 96 / 107 |
| right | 7 | 2 | crop 4、layout 3 | 124 / 8 / 1 / 1 / 4 | 132 → 125 | 15 / 107 | 100 / 107 |

| 组 | 原图 page_id | 侧 | 原图 / 变体 终态 | 框数 原 → 变体 | 匹配 / 缺 / 多 / 类别变 | 裁图摘要同 / 原 | 响应同 / 原 | Markdown 同 | 首个分歧 | ms 原 / 变体 |
|---|---|---|---|---|---|---|---|---|---|---|
| 0 | p001 | left | ok / ok | 7 → 6 | 6 / 1 / 0 / 0 | 0 / 5 | 2 / 5 | 是 | layout | 2,804 / 2,788 |
| 0 | p001 | right | ok / ok | 7 → 6 | 6 / 1 / 0 / 0 | 0 / 5 | 2 / 5 | 是 | layout | 2,804 / 2,799 |
| 1 | p004 | left | ok / ok | 12 → 13 | 11 / 1 / 2 / 0 | 0 / 4 | 4 / 4 | 是 | layout | 2,319 / 2,328 |
| 1 | p004 | right | ok / ok | 12 → 5 | 5 / 7 / 0 / 0 | 0 / 4 | 3 / 4 | 否 | layout | 2,319 / 2,324 |
| 2 | p007 | left | ok / ok | 14 → 13 | 12 / 2 / 1 / 0 | 0 / 5 | 1 / 5 | 否 | layout | 2,370 / 2,006 |
| 2 | p007 | right | ok / ok | 14 → 15 | 14 / 0 / 1 / 1 | 0 / 5 | 5 / 5 | 否 | layout | 2,370 / 2,336 |
| 3 | p010 | left | ok / ok | 9 → 9 | 9 / 0 / 0 / 0 | 2 / 9 | 9 / 9 | 是 | crop | 3,751 / 3,767 |
| 3 | p010 | right | ok / ok | 9 → 9 | 9 / 0 / 0 / 0 | 1 / 9 | 9 / 9 | 是 | crop | 3,751 / 3,771 |
| 4 | p013 | left | ok / ok | 44 → 45 | 44 / 0 / 1 / 0 | 10 / 40 | 39 / 40 | 否 | layout | 6,413 / 6,386 |
| 4 | p013 | right | ok / ok | 44 → 44 | 44 / 0 / 0 / 0 | 11 / 40 | 39 / 40 | 否 | crop | 6,413 / 6,454 |
| 5 | p016 | left | ok / ok | 43 → 43 | 43 / 0 / 0 / 0 | 3 / 41 | 39 / 41 | 否 | crop | 6,479 / 6,466 |
| 5 | p016 | right | ok / ok | 43 → 43 | 43 / 0 / 0 / 0 | 3 / 41 | 40 / 41 | 否 | crop | 6,479 / 6,468 |
| 6 | p019 | left | ok / ok | 3 → 3 | 3 / 0 / 0 / 0 | 0 / 3 | 2 / 3 | 否 | crop | 3,144 / 3,172 |
| 6 | p019 | right | ok / ok | 3 → 3 | 3 / 0 / 0 / 0 | 0 / 3 | 2 / 3 | 否 | crop | 3,144 / 3,159 |

- 从同运行封存的 md 文件复算（不在 results.json 内，可按上式复算）：去掉 `<img …/>` 标签后 Markdown 相同 左 4/7、右 4/7（逐字节 3/7、2/7），即真实像素变化在左侧 3 页、右侧 3 页改变了识别文本，每页 1–2 行；同像素第 2 遍对第 1 遍 21/21 逐字节相同（自然漂移 0），所以文本差异来自像素变化本身（逆投影后的框只按 IoU 匹配，裁图像素并不相同：裁图摘要相同 15/107 左、15/107 右）。
- 匹配规则事先固定：变体框按加白偏移逆投影，类别相同且 IoU ≥ 0.5，按原框分数贪心，平局取中心距最小；缺框、多框、类别变化、顺序变化分别计数。原图 = 同一运行中的 `__orig` 副本（同进程、同预热、同遍）；其与普通 examples 运行同页 Markdown 一致 7/7（跨运行自然漂移）。

**C · 全链路对照**

| 项 | 实测 |
|---|---|
| 运行 | b1-robustness（b1-562e2e2610，commit 32a2f5d6）：真实 PaddleOCRVL 全链路——CPU 布局、裁图/合并、HIP llama-server 识别每个块、重组、序列化；输入 7 张公开例页 × {原图, 左加白 10% 白, 右加白 10% 白} × 2 遍 |
| 尝试 / 失败 | 42 / 0；V 通过 |
| A 回放 | eligible 42，attempted 42，成功重建 42，不符 0，未判 0，模型/网络 0/0，回放 5.85 ms/页 |
| B 回放 | eligible 42，attempted 42，成功重建 42，不符 0，未判 0，模型/网络 0/0，回放 10.1 ms/页 |
| 实跑耗时 | 成功尝试 P50 3,260.2 ms，P95 8,400.3 ms，n = 42 |
| 结论边界 | 回放耗时与实跑耗时分别报告，不相除，不构成整页加速声明；缓存不顶替实测 |

### 3.8 62 次命中的逐请求账本（R002 全量日志，只读流式扫描）

- 账本：30,571 次请求开始、30,509 次图像编码、62 次完整缓存命中、62 次命中无图像编码、62 次请求无图像编码（同一集合）；每次账本行都有 id_task 与结局（无结局 0）。
- 命中特征（全部 62 次）：`n_past = n_tokens` 62/62，prompt eval 仅 1 token 62/62，服务端自报相似度 1.000（重试走 `sim_best = 1.000` 4/4，重复走 `found better prompt … sim = 1.000` 58/58）。
- 重试 4 次：命中请求 #[2793, 2794, 26858, 26859]，前一条请求为 500 异常、同 prompt 长度、同生成长度；两个事件各 3 次 HTTP 请求、1 次图像编码、2 次命中，两次事件的三次尝试生成长度均相同（True、True），每次尝试都带 `unparsed peg-native output`（True、True），事件时长 1,437.1、3,357.5 ms，生成 token 数 2、262。确定性解码 + 全量提示缓存 ⇒ 重试复现同一输出，不可能成功。
- 重复 58 次：候选（更早的图像编码请求，同 prompt 长度 + f_keep 推出的生成长度）2–135 个，唯一 2 次；最近候选间隔 4–1195 个请求（0.5–488.4 s），落在 49 个不同页，最长连续重复 3 次。按 (prompt 长度, 生成长度) 分组最多的三组：(167, 2) × 15；(197, 8) × 4；(173, 10) × 3。
- 请求级证据（B1 受控运行，轨迹含每次请求的图像 sha256 与提示）：b1-examples-1 服务端 324 次请求、214 次命中 = 第 2、3 遍的全部重复请求（216）减去每遍第一条（前一条是另一张图，不可能命中）；用轨迹核对：214/214 命中的 (图像 sha256, 提示) 与上一遍同页同区域完全相同，间隔 107 个请求，生成长度相同 214/214；第 1 遍 108 次请求中重复 (sha256, 提示) 0 次。服务端账本对 214 次命中的分类：重复 214，唯一候选 116，与轨迹真值一致（真匹配全部在候选集内 214/214）。
- 判定：62 条差额 = 完整缓存命中 62 次（显式标记，不是推断）；其中 4 次原因已证明（500 后重试），58 次为重复提示（机制由受控运行证明，具体原请求 56/58 不能从服务端日志唯一回指）。

## 4. 本轮验收

- **R002 核对项（达标，沿用）**：设备按 LUID 选中；服务二进制摘要相同；全量 1,651 次尝试 / 1,646 页非空 / 5 页失败的清单保留；评分前提三项未变，仍未评分。
- **R003 完整性（达标）**：本轮全部 B1 运行 V 通过（周期 5 四个 + b1-examples-3/4 + b1-robustness + 四个故障运行 + 两个修订副本 + 两个平移副本）；17 个损坏副本全部被拒。
- **R003 确定性（达标）**：A 成功重建 87、B 87（smoke + 四个 examples 运行），两次独立进程字节一致，零模型与网络调用；失败分类：assemble/ValueError ×3、response/RuntimeError ×2，原因逐字相同 5/5。
- **R003 反作弊（达标，口径修正）**：合法修订 V 通过且输出 = 独立期望（2/2）；成品与 GT 不可见仍 100% 重建；只检验哈希或固定返回上次输出均不能通过。
- **R003 无侵入性（达标，v2 记录器重测）**：b1-examples-3/4 对 B0：Markdown 21/21 一致，服务端请求数相同；每尝试均值 +233 / +270 ms（中位 +146 / +199）。
- **稳健性（已做，结论有保留）**：记录平移 JSON 21/21 × 4、文本 21/21，图片标签按设计变化；真实像素左 3/7、右 2/7 页 Markdown 相同。C 路径已运行（§3.7）。
- **四个问题**：1 空页 **已定位**（3 页三类，25 次执行阶段不变）；2 PEG 500 **已定位**（服务端拒绝、确定性、重试不可能成功、每例 3 次 HTTP 请求）；3 62 条差额 **已定位**（= 完整缓存命中 62；重试 4 证明、重复 58 机制证明、56 次原请求不可唯一回指；同文本异像素、异裁图对照 **未做**）；4 显存与日志 **已定位**（空档 1 段；DXGI 序号变化；4 级日志锁定；减日志 **未测**）。
- **未测**：减日志对照；同文本异像素与异裁图的缓存对照；按块类型的耗时归属；正式评分。

## 5. 复现与原始证据摘录

```powershell
# 在 HeuristicDoc-R003 worktree 根目录、干净已提交树（measured 591d0a15）上执行；私有位置只通过环境变量绑定。
$Orig  = $env:HD_ORIG          # R002 原始检出（只读）：venv、模型、数据、runs
$Repo  = $env:HD_ROCM_REPO     # PaddleOCR-VL-ROCm 检出 @1bd1f4f5
$P = Join-Path $Orig '.venv-b0\Scripts\python.exe'; $M = @('-B','-X','utf8','-m','scripts.r003_trace')
& $P -B -X utf8 -m unittest discover -s tests -p 'test_*.py'                    # 98 项通过，0 失败（退出码 0）
# 第二轮 runner：三阶段，每步打印 exit 码并与期望比对（期望全部 0，损坏副本的 verify 期望 1）
foreach ($ph in 'offline','gpu','judge') {
  powershell -NoProfile -ExecutionPolicy Bypass -File runs/r003/run-round2.ps1 -Phase $ph }
# offline 阶段的实际命令（runner 内逐条执行；故障输入目录 = 3 张合成页 + 1 张公开例页）
& $P @M fault --fault none       --images runs/r003/fault-input --assets (Join-Path $Orig 'models\r002') --out runs/r003/fault-none
& $P @M fault --fault http500    --fail-every 1 --images runs/r003/fault-input --assets … --out runs/r003/fault-500-all
& $P @M fault --fault http500    --fail-every 3 --images runs/r003/fault-input --assets … --out runs/r003/fault-500-every3
& $P @M fault --fault disconnect --images runs/r003/fault-input --assets … --out runs/r003/fault-disconnect
foreach ($r in 'fault-none','fault-500-all','fault-500-every3','fault-disconnect') {   # 退出码均 0
  & $P @M verify  --run runs/r003/$r --out runs/r003/verify-$r.json
  & $P @M replay  --mode assembly --input runs/r003/$r --out runs/r003/replay-a-$r     # 两个新进程
  & $P @M replay  --mode response --input runs/r003/$r --out runs/r003/replay-b-$r     # 两个新进程
  & $P @M compare --reference runs/r003/$r --assembly runs/r003/replay-a-$r --response runs/r003/replay-b-$r --out runs/r003/compare-$r.json }
# 合法修订（数字、负号），V 必须通过
& $P @M amend --run runs/r003/fault-none --out runs/r003/amended2 --page p000 --trial 1 --region r0 --find=4821 --replace=4822
& $P @M amend --run runs/r003/fault-none --out runs/r003/amended3 --page p000 --trial 1 --region r0 --find=-3 --replace=3
foreach ($r in 'amended2','amended3') {
  & $P @M verify  --run runs/r003/$r --out runs/r003/verify-$r.json                                   # 退出码 0
  & $P @M replay  --mode assembly --input runs/r003/$r --out runs/r003/replay-a-$r
  & $P @M replay  --mode response --input runs/r003/$r --out runs/r003/replay-b-$r
  & $P @M compare --reference runs/r003/fault-none --assembly runs/r003/replay-a-$r --response runs/r003/replay-b-$r --out runs/r003/compare-$r.json }
# 记录平移（不改像素）
foreach ($s in 'left','right') {
  & $P @M shift   --run runs/r003/b1-examples-1 --side $s --out runs/r003/shift-$s
  & $P @M verify  --run runs/r003/shift-$s --out runs/r003/verify-shift-$s.json                           # 退出码 0
  & $P @M replay  --mode assembly --input runs/r003/shift-$s --out runs/r003/replay-a-shift-$s
  & $P @M replay  --mode response --input runs/r003/shift-$s --out runs/r003/replay-b-shift-$s
  & $P @M shifted --reference runs/r003/b1-examples-1 --shifted runs/r003/shift-$s --assembly runs/r003/replay-a-shift-$s --response runs/r003/replay-b-shift-$s --out runs/r003/shifted-$s.json }
# gpu 阶段：真实像素与 B1 重测（命令与 R002 $Common 相同；退出码均 0）
& $P @M pad --images (Join-Path $Orig 'data\r002\examples\images') --out runs/r003/robust-input
& $P @M capture @Common --mode b1 --source robustness --images runs/r003/robust-input --repeats 2 --out runs/r003/b1-robustness
foreach ($i in 3,4) { & $P @M capture @Common --mode b1 --source examples --images $Examples --repeats 3 --out runs/r003/b1-examples-$i }
# judge 阶段：对 link-b1-smoke、b1-examples-1/2/3/4、b1-failures、b1-robustness 各做 verify / replay A / replay B / compare（同上），再
& $P @M variants --orig-run runs/r003/b1-examples-1 --variant-run runs/r003/b1-robustness --out runs/r003/variants.json
# 损坏副本用当前 V 重新核对（17 个，verify 退出码均 1 且报告 ok=false）；审计（退出码均 0）
& $P @M audit --run (Join-Path $Orig 'runs\b0-full') --out runs/r003/audit-full        # 5.4 GB，流式，逐请求账本
foreach ($r in 'link-b0-smoke','link-b1-smoke','b0-examples-1','b0-examples-2','b1-examples-1','b1-examples-2','b1-failures','b1-examples-3','b1-examples-4','b1-robustness') { & $P @M audit --run runs/r003/$r --out runs/r003/audit-$r }
# 汇总 → reports/r003/results.json（退出码 0）
& $P @M summarize --runs runs/r003 --out reports/r003/results.json --base 600cee53bae5bd26bd4b382acf554ca7a56f8515 --measured 591d0a157003938a9a4dc4ccb805fc50fdedd1c1 --status PARTIAL `
  --captures link-b0-smoke link-b1-smoke b0-examples-1 b0-examples-2 b1-examples-1 b1-examples-2 b1-failures b1-examples-3 b1-examples-4 b1-robustness `
  --replayed link-b1-smoke b1-examples-1 b1-examples-2 b1-failures b1-examples-3 b1-examples-4 b1-robustness fault-none fault-500-all fault-500-every3 fault-disconnect `
  --pairs b0-examples-1:b1-examples-1 b0-examples-2:b1-examples-2 b0-examples-1:b0-examples-2 b1-examples-1:b1-examples-2 b0-examples-1:b1-examples-3 b0-examples-2:b1-examples-4 b1-examples-3:b1-examples-4 b1-examples-1:b1-examples-3 link-b0-smoke:link-b1-smoke `
  --environment-run b1-examples-1 --failures-run b1-failures --audit-dir runs/r003 --full-audit runs/r003/audit-full/audit.json `
  --faults fault-none fault-500-all fault-500-every3 fault-disconnect --prev-runs runs/r003-prev runs/r003-prev2 runs/r003-prev3 runs/r003-prev4 `
  --robust-run b1-robustness --q1 已定位 --q2 已定位 --q3 已定位 --q4 已定位
```

```text
# runner 日志（runs/r003/logs/round2-*.log）：每步 exit=0 expected=0 OK；损坏副本 exit=1 expected=1 OK
original fault-none seal.json unchanged      OK
# capture 末行
recorded runs\r003\b1-examples-3 b1-19ec6a79fe failures 0 elapsed_s 87.14 recorder_s 3.431
recorded runs\r003\b1-examples-4 b1-cd18d437dc failures 0 elapsed_s 86.67 recorder_s 3.184
recorded runs\r003\b1-robustness b1-562e2e2610 failures 0 elapsed_s 184.75 recorder_s 13.916
# verify（故障运行与修订、平移副本）：ok=true，problems=[]
# compare-fault-500-all.json / compare-fault-disconnect.json（B）
fault-500-all: eligible 4 matched 4 rebuilt_from_error_events 4 reason_identical 4 first_divergence {}
fault-disconnect: eligible 4 matched 4 rebuilt_from_error_events 4 reason_identical 4 first_divergence {}
# 实跑终态原因（fault-500-all，与正式失败页逐字相同）
RuntimeError: Exception from the 'vlm' worker: Error code: 500 - The model produced output that does not match the expected peg-native format
# 实跑终态原因（fault-disconnect）
RuntimeError: Exception from the 'vlm' worker: Connection error.
# compare-b1-failures.json（周期 5 轨迹，本轮用新裁判重判）
assembly: eligible 3 attempted 5 rebuilt_identical 0 by_path 3 from_events 0 reason_identical 3 first_divergence {}
response: eligible 5 attempted 5 rebuilt_identical 0 by_path 3 from_events 2 reason_identical 5 first_divergence {}
# verify-amended2.json / verify-amended3.json：ok=true；compare-amended2.json：response rebuilt_identical 3 mismatched 1（p000-t1，parse）
# audit-full（R002 全量日志只读流式扫描）
request_starts 30571 image_encoded 30509 full_cache_hits 62 hit_without_image_then_released 62
ledger: retry_after_exception 4 repeat_after_release 58 unexplained 0 unique_repeat_candidates 2 episodes 2 attempts [3, 3] encodings [1, 1] hits [2, 2] same_output [True, True]
episode 1: id_tasks [89415, 89419, 89423] n_tokens 187 eval_tokens [2, 2, 2] peval_tokens [182, 1, 1] duration_ms 1437.1
# failure_budget（五个周期的 b1-failures/pages.jsonl）
r003: run_id b1-2006cbab50 commit 0e1c2a62 attempts 5 same_inputs True stages {"assemble": 3, "response": 2}
r003-prev: run_id b1-1f5780dee3 commit 38b67bf4 attempts 5 same_inputs True stages {"assemble": 3, "response": 2}
r003-prev2: run_id b1-ca5233a1e2 commit ba39cab0 attempts 5 same_inputs True stages {"assemble": 3, "response": 2}
r003-prev3: run_id b1-5e619bf2c3 commit 39458e9c attempts 5 same_inputs True stages {"assemble": 3, "response": 2}
r003-prev4: run_id b1-6249d84232 commit 606f6e3f attempts 5 same_inputs True stages {"assemble": 3, "response": 2}
# shifted-left.json / shifted-right.json
left assembly: identical 18 image_tag_only 3 other 0 json_identical 21 / 21
left response: identical 15 image_tag_only 6 other 0 json_identical 21 / 21
right assembly: identical 18 image_tag_only 3 other 0 json_identical 21 / 21
right response: identical 18 image_tag_only 3 other 0 json_identical 21 / 21
# variants.json
{"left": {"pages": 7, "md_identical": 3, "first_divergence": {"layout": 4, "crop": 3}, "boxes_matched": 128, "boxes_missing": 4, "boxes_extra": 4, "label_changed": 0, "order_changed": 16, "crops_identical": 15, "crops_orig_total": 107, "responses_identical": 96, "responses_orig_total": 107}, "right": {"pages": 7, "md_identical": 2, "first_divergence": {"layout": 3, "crop": 4}, "boxes_matched": 124, "boxes_missing": 8, "boxes_extra": 1, "label_changed": 1, "order_changed": 4, "crops_identical": 15, "crops_orig_total": 107, "responses_identical": 100, "responses_orig_total": 107}, "orig_md_identical_to_examples_run": 7, "orig_compared_to_examples_run": 7}
```

统计来源：capture 行来自各运行 run.json / pages.jsonl；verify 行来自 verify-*.json；replay 行来自 replay-*/replay-summary.json；compare 行来自 compare-*.json；audit 行来自 audit-*/audit.json；failure_budget 直接读各周期 pages.jsonl。各文件 SHA-256 见 results.json `captures.*.evidence_sha256` 与 `replay.*.seal`。原始轨迹、裁图、逐页预测与日志只留本机。

## 6. 失败与反例

**反例 1 · 正式失败页执行 25 次（协议偏差，不可撤销）**。条件：第 1 次送审共跑 5 个完整周期，每周期含 failures 阶段；期望：每例最多 1 次。实际：每例 5 次、共 25 次尝试，输入摘要相同，25/25 在同阶段失败（assemble 15、response 10），第 1 次正文只报告了周期 5。影响：不改变任何技术结论（结果稳定），即每例比授权多执行 4 次。处置：本轮 0 次；建议今后按单次授权。

**反例 2 · 记录平移否决了我自己预先声明的标准**。上轮写明"(b) 出现任何字节差异"即否决。实际：四组回放共 84 次（页, 遍）尝试中 15 次的 Markdown 出现字节差异（左移 B 6、A 3，右移 A/B 各 3；全部落在 6 个含图片块的尝试上），全部限于 `<img>` 标签：文件名内嵌绝对坐标、`width%` 随页宽变化。文本 21/21 相同，JSON 21/21 精确平移。结论：平移不变性对文本成立；图片标签携带绝对坐标与相对宽度是真实转换器的行为，R004 造例时必须预期并在比较前规范化。

**反例 3 · 瞬时 500 被重试吸收**。fault-500-every3：每第 3 条聊天请求返回 500，stub 记录 3 次失败响应，但 SDK 的下一次尝试落在不受影响的序号上，4 页全部成功，回放 4/4 重建。说明：原生重试对瞬时服务错误有效；正式页的 PEG 失败不是瞬时错误（三次尝试内容相同）。

**反例 4 · 记录器 v1 看不到传输层异常**。断连故障在 v1 下只会在终态把尝试标为 aborted_in_flight，回放只能重建类别与阶段，原因是占位文本。v2 包装 httpx 传输层，以 `transport: <类名>` 应答同一 request_id+attempt，回放按 SDK 规则映射为 `Connection error.`，4/4 逐字相同。全部实跑日志中传输层异常 0 次，因此 v1 轨迹不受影响；v2 在无传输错误时与 v1 行为相同（b1-examples-3/4 对 B0 21/21 一致）。

**反例 5 · 第 1 次的修订实验不是合法输入**。只改响应文本、载荷与 parse 记录不动，V 以两条绑定拒绝；上轮把它当作"反作弊通过"报告，口径不准确。本轮改为四处一致重写，V 通过，且独立期望（原 Markdown 同一替换）成立。

**最小脱敏案例（沿用，口径修正）**：PEG 500 页 p002，隔离复现，布局 16 框、15 个请求；r1 的 q6 三次尝试均 500，r2 在途中止，12 个请求注册后未发出，页面以 `RuntimeError: Exception from the 'vlm' worker: Error code: 500 - …` 结束。回放 B 从授予的错误事件重建出**逐字相同**的原因；本轮离线真实 worker 链在合成页上产生完全相同的异常文本。服务端：33 次请求开始、6 次 500、4 次完整缓存命中；客户端 34 次发出、12 次未发出；33 − 34 = 1 为在途被取消、服务端未记到开始的请求。

## 7. 结论与下一步

- **已验证**：给定区域、裁图元数据与原始识别响应，关闭网络与模型后，真实解析、区域绑定、重组与序列化代码能对合成页与公开例页逐字节重建 Markdown（A 87，B 87，含 v2 重测）；三类一致已分开；组装异常由真实路径复现；错误事件重建的原因文本与实跑逐字相同，并由离线真实 worker 链在 500 与断连两种故障上验证；V 对 9 种损坏全部拒绝；合法修订通过 V 且输出按预期改变；62 次命中逐请求账本；配对耗时按 (页, 遍) 修正；稳健性两组完成，C 路径已运行。
- **未验证**：减日志模式；同文本异像素与异裁图的缓存对照；按类型的耗时归属；正式评分；错误事件重建对 PEG 以外的模型侧异常（如截断、超长输出）的表现。
- **假设**："失败发生在哪一步可以只靠旁路记录定位"未被推翻，且对响应阶段失败现在要求原因逐字相同；"62 = 缓存命中"由显式标记与账本证实。
- **保留上一版本**：周期 5 全部采集、R002 B0 基线与原始记录未改动；本轮所有新证据在 `runs/r003/` 下新增目录。
- **尚缺**：评分环境；真实 DEV 标注；减日志对照。
- **建议的下一项实验（只一项）**：同裁图重复、同文本异像素、不同裁图三个缓存对照的剩余两个——对同一区域分别发送同文本不同像素与不同裁图同文本的请求，观察服务端 `found better prompt` 行的 sim 与图像编码次数，确定缓存键是完整提示还是仅图像。可否决它的结果：同文本异像素的请求出现 sim = 1.000（缓存键不含图像）或不同裁图请求出现 sim = 1.000。
- 等待审阅。不合并，不进入 R004。
