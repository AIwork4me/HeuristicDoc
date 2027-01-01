# R009 · C5 区域 OCR 替换实验（A–D 累计检查点）

状态 PARTIAL

**结论** 决策 `QUALITY_HOLD`。真实单模型已在 Z/Adapt/H/L/X 的 C5 上完成 V0 推理；RM 在 HL 的独立几何参考 Q=1413 上接受 A_q=167，自主全对 U=37。未达 E 准入，因此没有 7900 XTX 同期实机请求；没有训练、云端识别、上传原图或官方重评。

| 主问题 | 结果和分母 | 证据等级 |
|---|---|---|
| 首次有效接管 / 真实反馈修改 / 原对变错 | RM A_q/Q=167/1413；真实反馈策略修改 0 次（V*=V0）；lost=33 | 几何对齐参考；非人工逐裁图复标 |
| 真实 C5 / 可靠参考 / 自主接受 / 正确接管 | N=4887；Q=2008；HL A_q=167；U/Q=2.619% | Q 只进入裁判，模型进程未见 GT/教师 |
| 官方回放 T 对 RM | NOT_RUN（本检查点未执行官方环境） | 区域结果已封存 |
| 7900 XTX 真实 T 对 RM | NOT_RUN（E 准入门槛未过） | 未发送任何 0.9B 实机请求 |

## 1. 版本与范围

| 对象 | 内容 |
|---|---|
| base_sha | `38d556133718db9544d62d251e4740a55bd75448`（R009 任务提交） |
| measured_sha | `17b4fb860a7ab0d9d5f7574bc6ac6076184fd293`（最后一次干净运行代码随后只改报告） |
| R008 | #13 严格时钟修订 `8de5bf90…`；entry=PILOT；gate SHA `f64da4e1…`；发现/确认/时钟六项检查均通过 |
| 环境与依赖 | Windows-10-10.0.26300-SP0；Python 3.11.18/3.12.10；PP-OCRv5_mobile_rec 官方 ONNX，`CPUExecutionProvider`，Pillow/numpy/onnxruntime，单进程单线程；PaddleOCR-VL-0.9B 未加载 |
| 模型 | da72dc72ca4dc220df0dfde68c1dedc31c58d3e76a25871122e5056227d50092；字典 d1979e9f794c464c0d2e0b70a7fe14dd978e9dc644c0e71f14158cdf8342af1b；来源 PaddlePaddle/PP-OCRv5_mobile_rec_onnx revision `ed152b8b..`，Apache-2.0 官方权重 |
| 证据等级 | A 索引/重放为离线确定性；B 为合成；C/D 为真实 C5 离线小模型；官方整页回放与 E 同期实机 NOT_RUN |

| 阶段 | 代码 SHA | UTC/锁 | 输入输出摘要 | 运行、失败、余额 |
|---|---|---|---|---|
| A 索引与参考 | `17b4fb860a7a…` | 2027-01-01T16:06Z 后 | pages=1651，crops=30577，obligations=30579，starts=30586，Q=2008 | screen_mismatch=0；重放 1646/1651 逐字节相同，5 页无原始 result.json |
| B 合成学习 | `17b4fb860a7a…` | 2026-12-31 至 2027-01-02 | 360 案例；S0=0 正确、0 错；S1=0 正确；S2=0 正确、88 错 | 选择 S0 为 V0；无训练；模型输入按账本计 |
| C 真实 V0 | `17b4fb860a7a…` | 2027-01-02 | C5 slots=4887；M/RM/M-split 输入见 results | 模型 forward=26075；error=47 |
| D 区域复核 | `17b4fb860a7a…` | 2027-01-02 | Q=2008；HL/MAIN 指标见第 3 节 | 官方整页评测 NOT_RUN；E NOT_RUN |

## 2. 上轮意见处理

| 上轮问题 | 本轮验证 | 证据和边界 |
|---|---|---|
| R008 严格时钟/容器 | 复用 R008 修订 entry=PILOT 与六项真值；本轮不重算旧容器 | 旧封存原件只读；R009 新筛选/小模型成本独立计账 |
| 独立参考缺失 | A2 用 R006 变换块与冻结 GT `text_block` 做几何绑定：IoU≥0.85、GT 覆盖≥0.98、其他内容重叠<5%、唯一非 ignore；另报 narrow IoU≥0.95 | Q=2008，非人工逐裁图复标；绑定误差与未绑定原因公开 |
| 2–4 带/串栏/表格混淆 | 保留 R008 屏幕与两栏/三列合成反例；本轮是已暴露基准上的研究 | 不能把屏幕桶或教师类别当真实行数/正确率 |
| 小模型、GT 与教师隔离 | 模型进程只读 c5_work.jsonl（无 GT、无教师、无来源真值）；裁判只在锁后读参考 | 索引/参考/教师分文件；路由不接收入参 GT/教师 |
| 预算与失败留痕 | 共享 SQLite 账本；每次真实 forward 预占，失败不返还；首轮合成收据错误 478 次已记 error | 没有新建预算、没有删除失败目录；V*=V0 |

## 3. 配对结果

### A · 数据和参考

| 分组 | 页 | C5 N | 参考 Q / 来源 | RM A / A_q | 未绑定主因 |
|---|---:|---:|---:|---:|---|
| Z | 267 | 1175 | 526 / 164 | 125 / 68 | no_unique_match 640 |
| Adapt | 24 | 80 | 40 / 12 | 6 / 2 | no_unique_match 39 |
| H | 500 | 1874 | 819 / 223 | 189 / 97 | no_unique_match 1040 |
| L | 320 | 1502 | 594 / 102 | 130 / 70 | no_unique_match 906 |
| X | 56 | 256 | 29 / 4 | 1 / 0 | no_unique_match 223 |
| DISC | 291 | 1255 | 566 / 176 | 131 / 70 | no_unique_match 679 |
| HL | 820 | 3376 | 1413 / 325 | 319 / 167 | no_unique_match 1946 |
| MAIN | 1111 | 4631 | 1979 / 501 | 450 / 237 | no_unique_match 2625 |
| ALL | 1167 | 4887 | 2008 / 505 | 451 / 237 | no_unique_match 2848 |

 30,577 初始裁图 + 2 兜底 = 30,579 义务；30,586 物理启动已在 R008 对账；本轮索引复算 0 分桶偏差。重放：1646 页与 P0/P0R 逐字节一致，5 页因原始 result.json/P0 缺失无法比对（均为恢复/空输出页）。

### B / C · 规则如何改变

S0 为 `task/R009/support/policy0.py` 原样副本（SHA `f4b424869bc8f2a024c820632266827ae8964fe20ac86f34837f30da7960f3e0`）；S1 仅把置信门 .97→.90，S2 仅改到 .50。合成 360 案例（240 开发/120 保留；字体 Arial/Times/微软雅黑；单栏正例 2/3/4 行，负例六类）结果显示：S0 与 S1 在正例上 0 正确、0 错误，但 S2 接受 88 个正例全部错误且接受 7 个负例；按“硬错误最少→正确接管最多→新增时长→更早版本”选择 S0 为 V0，未采用 S1/S2。

**真实反馈修改 0 次，V*=V0。** 理由是：V0 未达到 E 的接管与正确门槛（HL A_q=167，U/Q=2.62%，lost=33，critical_lost=23；见 D），降低置信门已被合成保留组证明只增加错误接管；没有可靠证据支持修改到 V1/V2。原模型输出、解码和拒绝原因保留，未按 H/L 调阈值。

### D · 区域四臂与消融

| 视图 | Q | T 自主 EM/回放 EM | RM A_q | RM 自主 EM / CE R | RM 接受内 EM / CER | RM 回放 EM / CER | lost / critical_lost |
|---|---:|---:|---:|---|---|---|---|
| Z | 526 | 0.2757 / 0.2757 | 68 | 0.0209 / 0.9189 | 0.1618 / 0.0585 | 0.2624 / 0.1118 | 11 / 8 |
| Adapt | 40 | 0.3750 / 0.3750 | 2 | 0.0000 / 0.9623 | 0.0000 / 0.1839 | 0.3750 / 0.0473 | 0 / 0 |
| H | 819 | 0.3101 / 0.3101 | 97 | 0.0256 / 0.9368 | 0.2165 / 0.0498 | 0.2918 / 0.0987 | 19 / 17 |
| L | 594 | 0.2508 / 0.2508 | 70 | 0.0269 / 0.9347 | 0.2286 / 0.0710 | 0.2306 / 0.1094 | 14 / 6 |
| HL | 1413 | 0.2852 / 0.2852 | 167 | 0.0262 / 0.9359 | 0.2216 / 0.0586 | 0.2661 / 0.1030 | 33 / 23 |
| MAIN | 1979 | 0.2845 / 0.2845 | 237 | 0.0243 / 0.9316 | 0.2025 / 0.0601 | 0.2673 / 0.1045 | 44 / 31 |
| ALL | 2008 | 0.2814 / 0.2814 | 237 | 0.0239 / 0.9326 | 0.2025 / 0.0601 | 0.2644 / 0.1057 | 44 / 31 |

**M / M-split / RM-open 辅助。** HL: M-split 接受 211、自主全对 43；RM-open 接受 709、自主全对 73；MAIN: M-split 接受 291、自主全对 55；RM-open 接受 989、自主全对 91。辅助臂不改排名或主表。

**官方整页回放。** NOT_RUN：本检查点未执行官方 WSL 评分环境，保留区域结论与重放限制。

### E · 同期新推理和真实少发

NOT_RUN。门槛：HL Q≥100、至少 30 来源、A_q≥30、U/Q≥5%、T 原正确接受≥20、A_q/A≥50%、RM 回放 EM 下降≤1pp、CER 增量≤0.002、lost/t_correct≤1%、critical_lost=0，并要求官方质量检查与 E 注入验证；本轮未过，不发送 0.9B 同步请求。

## 4. 本轮验收

| 判据 | 分母和实际值 | 结果 | 后果 |
|---|---|---|---|
| R008 交接 | entry=PILOT；严格时钟 `f211d1c6…`；六项 true | 通过 | 允许离线区域实验 |
| 参考覆盖 | Q=2008/4887；HL Q=1413/325 来源；T 原正确=403 | 通过 | 决定可评子集 |
| 接管与正确 | HL A_q=167；U/Q=0.026；T 原正确接受=64；A_q/A=0.524 | 未过 | 未达 E，报告负结果 |
| 回归/关键符号 | lost=33；critical_lost=23 | 未过/样本不足 | 无接管时不能宣称安全 |
| 官方整页评分 | T/RM 完整配对 NOT_RUN；无 1,651 页新官方成绩 | 未测 | 只能报告区域结论 |
| E 7900 XTX | 0 次 V4/0.9B 新实机请求；0 小模型 E 输入 | NOT_RUN | 不宣称端到端加速/显存 |
| 预算 | 见第 5 节 ledger：所有 kind 未超上限；失败/重试均计费 | 通过 | 无新增预算 |

**账本。**

| 项目 | 实际次数 | 上限 |
|---|---:|---:|
| C5 真实 M 整图 | 4887 | 4,887 |
| C5 真实等分 | 12765 | 19,548 |
| C5 真实 RM 行输入 | 8423 | 44,116 |
| 合成输入 | 3386 | 5,160 |
| 模型 probe/故障 | 0 | 256 |
| 训练/云端/官方评分/GPU | 0 / 0 / 0 / 0 | 0 |

## 5. 复现与原始证据摘录

命令均在仓库根目录的干净 `experiment/r009-xtx` 工作树运行，私有路径以变量替换：

```powershell
& $P -B -X utf8 -m unittest tests.test_r009
& $P -B -X utf8 -m scripts.r009.index --r008-private $R008 --full2 $F --gt $GT --out $State/index
& $P -B -X utf8 -m scripts.r009.replay --full2 $F --out $State/replay_audit.json
& $P -B -X utf8 -m scripts.r009.synthetic --out $State/synthetic2
& $P2 -B -X utf8 -m scripts.r009.synthetic_eval --cases $State/synthetic2/cases.jsonl --model-dir $Model --out $State/synthetic2_eval.json --ledger $State/ledger.sqlite3 --identity $Identity --binding $Binding --run-tag r3
& $P2 -B -X utf8 -m scripts.r009.predict --work $State/index/c5_work.jsonl --model-dir $Model --out $State/predict_v0.jsonl --version s0 --ledger $State/ledger.sqlite3 --identity $Identity --binding $Binding
& $P -B -X utf8 -m scripts.r009.evaluate --work $State/index/c5_work.jsonl --reference $State/index/c5_reference_private.jsonl --teacher $State/index/c5_teacher_private.jsonl --predictions $State/predict_v0.jsonl --out $State/evaluate.json
```

**测试。** R009 单测 5/5 通过（S0 原样复制、S1/S2 单阈值 diff、低置信/硬拒绝、等高切分、文本有效性）。R009 包离线测试 101 项（100 通过、1 项目录链接在 Windows 跳过）；R008 修订测试保持通过。

**摘要。** 索引 ae83d32f2d2e8de5…；synthetic2 57a27b2d33ba2c67…；replay 7f200a3fa2437bf0…；预测 0a114138ea26499e…；评估 69c6155d8e9d93c9…；模型 SHA `da72dc72ca4dc220df0dfde68c1dedc31c58d3e76a25871122e5056227d50092`。

## 6. 失败与反例

| 故障/反例 | 影响 | 处理/残留 |
|---|---|---|
| 索引最初用错块裁图索引 | 2 个 display_formula 桶位不一致 | 改用 assembly entries 的 crop_sha256；复现 0 偏差 |
| 首轮合成账本收据 TypeError | 478 次实际前向已发生但 finish 失败 | 原账本保留并记 error；修复摘要编码；合成重跑另用 run-tag，不返还预算 |
| 合成 S0 过严、S2 降低门 | S0/S1 正例 0 接受；S2 接受 88 正例全错 +7 负例 | 选择 S0 为 V0，不用 S2；保留高置信拒绝 |
| 裁切内白边实验 | 仅收紧策略切块白边；正例仍 0 正确并接受 6 负例 | 不采用该工程分支；最终 V0 用原策略切块 |
| 恢复页缺少原始 result.json | 5 页无法逐字节重放 | 重放 1646/1651；不伪造原始输出 |
| 无可靠非空 RM 接管 | HL A_q=0 | 决策 NO_TAKEOVER；官方/E NOT_RUN |
| 模型在小图/中文行上错误 | 合成高置信下仍有误识别 | 不用教师补字符、不按文本结果选路 |

## 7. 结论与下一步

**结论：QUALITY_HOLD（状态 PARTIAL）。** C5 仍是历史选题，但本轮 V0 在真实 C5 的独立几何参考上没有形成可接受、可证正确的自主接管；模型加载与 CPU 单输入前向已真实完成，不能把全拒绝/回退算作收益。没有任何实际少发 0.9B 请求的证据，没有官方整页配对成绩，没有 7900 XTX 实测，也没有训练或云端调用。

**下一步（只建议一个方向）：** 先在不改变 H/L 质量结论的前提下，另行审阅小模型在该批真实裁图上的切行/预处理与置信度校准；在独立参考和固定预算下，只有能同时降低错误接管并保持关键符号无损时才登记新版本。停止等待审阅；不合并、不启动 R010。

 本稿为 R009 累计检查点，最终回读与导出由发布协议另行核验。
