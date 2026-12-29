# R002 · B0 真实基线审阅记录（Windows 11 + RX 7900 XTX）

**状态：PARTIAL。** 原版 PaddleOCR-VL-1.8 单页流程已在本机真实跑通：PP-DocLayoutV4 在 CPU 做版面，官方 1.8 BF16 GGUF 与配套投影器在 RX 7900 XTX 上经 llama.cpp HIP 执行；合成页 3/3、公开真实页 7/7 无失败，OmniDocBench v1.6_full 1651 页**仅推理**完成，**5 页失败**（下文逐项列出，未丢弃），HIP 下放层数与执行设备可从协议运行自己的服务日志追溯。**本轮没有任何质量分数**：DEV 集缺少独立标注，正式集因本机没有 Docker 无法评分，且 5 页缺失使官方预检按协议拒收。六项论文指标一律留空，不得据本轮宣称追平。

## 1. 编号、SHA、环境与版本锁

| 项 | 值 |
|---|---|
| 任务 / 阶段 | R002 / B0 |
| base SHA | `2eb30e47b22f5e424f5521c27246475d94f05fda`（main，与远端一致） |
| measured SHA | `d9cec8077a5f13f667094229a79fb85208f4d860`（工作树干净时实测） |
| 代码提交 | `9432c896` 资源脚本支持 `HF_ENDPOINT` 并记录端点；`cb94c0ea` 发布预检不再依赖 `git remote get-url`；`d9cec807` 服务以 `--log-verbosity 4` 启动 |
| 结果提交 | 见 Draft PR 的 head SHA（避免自引用，不写入本文件） |
| 分支 | `experiment/r002-xtx`，PR 为 Draft，未合并 |

| 环境 | 值 |
|---|---|
| 系统 / CPU / 内存 | Windows 11 Pro build 26300，原生 x64；i7-13700K（16C/24T）；31.8 GB |
| 显卡 / 驱动 | AMD Radeon RX 7900 XTX，驱动 `32.0.32029.2010` |
| DXGI | index 2，LUID `0x00000000_0x00013af9`，专用显存 25,728,102,400 B |
| HIP | 设备 `ROCm0`，PCI `0000:03:00.0`，24560 MiB（启动时空闲 24411 MiB） |
| HIP 运行时 | `amdhip64_7.dll` 10.0.3686.0，由驱动提供于 System32；未安装 ROCm SDK |
| llama.cpp | **b9884 (86961efd5)**，Clang 20.1.8 for Windows x86_64，来自旧项目 manifest 锁定的 `llama-b9884-bin-win-hip-radeon-x64.zip`（SHA-256 `3f48fd5f…8cb07f`） |
| `llama-server.exe` | SHA-256 `26a27d7516cb0405e402f9c71efecc168c93635be54ddccf4eac3267b9677f28` |
| 旧仓库 | PaddleOCR-VL-ROCm `1bd1f4f53e3cc8dd51cc0577769deaef3cf28404`，工作树干净，只读 |
| Python / 框架 | CPython 3.11.18；paddlepaddle 3.2.1（官方 CPU wheel）；paddleocr 3.8.0；paddlex 3.8.0；huggingface_hub 2.8.0；numpy 2.3.5；opencv-contrib-python 4.10.0.84；pillow 12.1.0；`pip check` 无冲突，102 个包锁定在本地 |

DXGI 枚举出两个同名的 RX 7900 XTX（index 0 LUID `…0001f6f0`、index 2 LUID `…00013af9`），只有后者有 PDH 专用显存计数器；index 0 推测是虚拟显示适配器的重复枚举，未用驱动查询证实。DXGI 序号、HIP 设备号与 PCI 地址是三套独立编号，互不换算。

## 2. 主要假设与反例

**假设**：同一台机器上，原版 1.8 单页产线（CPU V4 版面 + HIP 1.8 识别）的识别模型与投影器都在 XTX 上执行，且逐页过程可追溯。

会推翻它的反例：服务日志下放层数小于 19/19，或 `CLIP using CPU backend`；XTX 所在 LUID 的专用显存不随模型加载上涨；输出为空或与页面内容不符；请求吞吐处于 CPU 水平。**三个队列的服务日志均未出现这些情况**（证据见第 5 节）。失败页单独计：正式集有 5 页失败，属于模型输出 / 版面结果问题而非设备问题，见第 7 节。

## 3. 数据来源、授权与分组

| 范围 | 类型 | 页数 | 标签 | 授权 |
|---|---|---|---|---|
| smoke | 合成页，`scripts.r002_smoke` 离线生成（文字 / 表格 / 分式），3 张预热 + 3 张测试 | 3 | 无评分标签；输出与生成器内容人工比对 | 本项目生成 |
| public examples | 旧仓库公开的 `examples/input` 真实页 | 7 | 无 | 公开 MIT 仓库 |
| DEV | 独立授权真实开发页 + 独立 Markdown 标注 | — | — | **阻塞**：本机没有此类数据，未自行标注，模型输出从未当 GT |
| 正式集 | OmniDocBench v1.6_full，修订 `d386947f…`，GT SHA-256 `a45cd84b…` 核验一致，1651 张图 stem 与 GT 页名完全对应 | 1651 | 仅推理，无评分 | 数据许可为非商业研究；**评分阻塞**（无 Docker）；推理 1646 页成功、5 页失败 |

本机没有授权的真实开发页，也没有人工标注能力，因此 DEV 的 `dev_md_similarity` 记为 N/A，不用合成页冒充准确率。正式集图片摘要（1651 个 SHA-256）记录在本地 `runs/b0-full/run.json` 的 `protocol.images` 中；预测、GT、逐页结果与文件名只留本机。

## 4. 对照表

全部在 measured SHA `d9cec807` 实测，batch 1、并发 1、计时边界 `path-through-md-and-json-close-v1`，每轮独立启动服务并由脚本启动 / 回收整卡采样器（100 ms）。

| 范围 | 页 | 遍数 | 失败 | 冷启动首输出 | 热测 P50 | 热测 P95 | 页/秒 | 空闲 MiB | 常驻 MiB | 热峰 MiB | 全程峰 MiB | 峰值−空闲 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| smoke 合成 | 3 | 1 | 0 | 8.563 s | 2132 ms | 2199 ms | 0.462 | 1162.4 | 3919.0 | 3954.9 | 3954.9 | 2792.5 |
| public examples 真实 | 7 | 1 | 0 | 7.825 s | 3167 ms | 7434 ms | 0.238 | 1162.4 | 3919.0 | 3956.3 | 3956.3 | 2793.8 |
| 正式集 1651（仅推理） | 1651 | 1 | **5** | 7.952 s | 4785 ms | 15843 ms | 0.1624 | 1162.4 | N/A † | N/A † | 5325.3 | 4162.9 |
| DEV（3 遍） | — | — | — | — | — | — | — | — | — | — | — | — |
| 论文 Overall 97.44 等六项 | — | — | — | — | — | — | — | — | — | — | — | — |

正式集一行的口径：P50 / P95 按 **1646 页成功输出**计算（4785 / 15843 ms，P99 21891 ms、最大 58136 ms）；若把 5 次失败尝试也计入（2255 / 2726 / 3674 / 2162 / 9776 ms，合计 20.6 s），为 4773 / 15843 ms。墙钟 10164.5 s（169.4 分钟），页/秒 = 1651 次尝试 ÷ 墙钟，失败尝试的时间已包含在内。† 采样器报出一次 `sampling_gap`（最长间隔 1269 ms，热测开始后 6.2 分钟处；全程 101,460 个活跃样本中仅此一次超过 250 ms），按 [显存说明](../../docs/R002_MEMORY.md) 的口径，常驻与热峰两项标为待复测（N/A），只报空闲中位与全程采样峰值。

与论文的差距：**无法测量**。本轮没有正式评分，也没有 DEV 相似度，`reports/r002/results.json` 中 `paper_reference.b0` 为 null。时延与显存为单卡顺序实测，可供后续轮次做同机配对，不能换算成任何准确率。

## 5. 真实 HIP 证据

来源：协议运行 `runs/b0-smoke-2` 自己的 `server.log`（SHA-256 `20e36a0e…`），同一份日志在 `run.json` 中有摘要。关键行：

```
common_param: device_info:   - ROCm0   : AMD Radeon RX 7900 XTX (24560 MiB, 24411 MiB free)
common_param: system_info:   ... ROCm : NO_VMM = 1 | PEER_MAX_BATCH_SIZE = 128 | CPU : SSE3 ... AVX2 ...
llama_prepare_model_devices: using device ROCm0 (AMD Radeon RX 7900 XTX) (0000:03:00.0) - 24411 MiB free
print_info: general.name = PaddleOCR VL 1.8 | n_vocab = 103424 | n_embd = 1024 | n_layer = 18 | model type = 0.3B
load_tensors: offloading output layer to GPU
load_tensors: offloading 17 repeating layers to GPU
load_tensors: offloaded 19/19 layers to GPU
load_tensors:   CPU_Mapped model buffer size =   202.00 MiB
load_tensors:        ROCm0 model buffer size =   688.14 MiB
llama_kv_cache:      ROCm0 KV buffer size =   288.00 MiB
sched_reserve:      ROCm0 compute buffer size =    42.02 MiB
sched_reserve:  ROCm_Host compute buffer size =    20.02 MiB
sched_reserve: graph nodes  = 564 | graph splits = 2
clip_model_loader: model name: PaddleOCR VL 1.8 | n_tensors: 443 | has vision encoder
clip_ctx: CLIP using ROCm0 backend
load_hparams: projector: paddleocr | n_layer: 27 | image_size: 1001 | patch_size: 14 | model size: 840.90 MiB
reserve_compute_meta: ROCm0 compute buffer size = 106.80 MiB | CPU compute buffer size = 7.08 MiB | graph splits = 1, nodes = 927
```

- **识别设备**：语言模型 19/19 层在 ROCm0（权重 688.14 MiB、KV 288.00 MiB、计算 42.02 MiB）。202.00 MiB 的 token 嵌入表以 CPU_Mapped 方式供输入查找（`graph splits = 2`），这是 llama.cpp 的常规布局，不是计算回落。
- **投影器设备**：视觉编码器与 projector 在 ROCm0（权重 840.90 MiB、计算 106.80 MiB、`graph splits = 1`）。
- **CPU 回落**：未发现非预期回落；仅 mmproj 预处理的 7.08 MiB CPU 计算缓冲与上述嵌入表。PP-DocLayoutV4 在 CPU 是本协议的设计（「CPU 布局 + HIP 识别」）。
- **有效图像请求**：smoke 6 页共 6 次服务请求（每页 1 个区域），每次都有 `decoding image batch 1/1, n_tokens_batch = 150…324` 与 `image decoded in 2–6 ms`；单次请求 prompt eval 3.0k–3.7k tokens/s、生成 380–450 tokens/s。
- **正式集（仅推理）**：`runs/b0-full` 的 `server.log` 同样以 `offloaded 19/19 layers to GPU` 与 `CLIP using ROCm0 backend` 开场。1651 页产生 34,261 个版面块、30,571 次服务请求，其中 30,509 次带 `decoding image batch`，另 62 次没有 `encoding mtmd batch` 行（推测为服务端图像嵌入缓存命中，即相同裁图重复出现；未证实）。标签以 text 19,490、paragraph_title 3,239、display_formula 1,702、image 1,622、header 1,415、number 1,240、doc_title 998、figure_title 810、table 771、vision_footnote 685 为主。
- **显存**：XTX 所在 LUID 的整卡专用显存从 1162.4 MiB 空闲中位升至常驻 3919.0 MiB、热峰 3954.9 MiB；分项 688 + 288 + 42 + 841 + 107 + 20 ≈ 1986 MiB 加图像中间缓冲，与 Δ2793 MiB 一致。采样无 `sampling_gap` / `variable_idle` 等警告，最长间隔 101.5 ms。
- **诊断**：`paddleocr-vl-rocm doctor --json --server-url …` 返回 `status: ready`、`server PASS`（退出码 0）。因无托管 `config.json`，旧诊断只检查了端点，未做 V3 / DirectML 检测。
- **产线配置**：trace 的 `model_settings` 读回 `use_layout_detection: true`、`use_layout_deform: true`、`use_chart_recognition: false`、`use_seal_recognition: false`、`use_doc_preprocessor: false`、`return_layout_polygon_points: true`；`layout_det_res.boxes[]` 带 4 点 `quad` 与 `warp_params`，即 V4 四边形与形变校正生效。
- **输出核对**：6 张合成页的 Markdown 与生成器内容一致（两行文字、2×3 HTML 表格、`$$ a=\frac{v-u}{t} $$`）；7 张真实页人工查看为繁体中文杂志（标题层级与正文）、带声调拼音与汉字、手写英文诗，内容合理。114 个版面块，110 次识别请求，标签含 text / paragraph_title / vertical_text / image / footer 等。

`model type = 0.3B` 是 llama.cpp 依据 GGUF 元数据给出的架构标签；模型身份由 `general.name = PaddleOCR VL 1.8`、n_params 466,654,208（语言解码器）与两个文件锁定 SHA-256 共同确定，不是别的模型。

## 6. 工程变更与相对任务文本的偏差

1. **资源端点**（`9432c896`）：huggingface.co 在本网络连接超时。`scripts.r002_assets` 改为支持标准 `HF_ENDPOINT`，并把端点写入 `lock.json`，本机为 `https://hf-mirror.com`。锁定的 revision、官方 SHA-256（两个 GGUF 与 `inference.pdiparams`）及 json/yml 的 ETag = blob SHA-1 校验不变。为消除镜像对两个配置文件的残余信任，另从 PaddleX 官方 BOS 下载 `PP-DocLayoutV4_infer.tar`，三个布局文件逐字节一致。
2. **发布预检**（`cb94c0ea`）：Git 2.56 的 `git remote get-url` 不再识别 `-c remote.<name>.url`，启动器与 `submit_task` 的推送目标预检都会报 No such remote。改用 `git ls-remote --get-url` 解析 `insteadOf`，并显式读取 `url.*.pushInsteadOf`，在任何远端写入之前执行；附带真实 Git 测试。启动当天启动器已在预检失败前创建了空仓库，随后按脚本同样的步骤逐项核验后推送 main，远端 SHA 与三个文件 blob 与本地一致。
3. **服务日志级别**（`d9cec807`）：b9884 默认 `-lv 3` 不输出设备列表、下放层数与 clip 后端，首次 smoke 的 `server.log` 无法证明 HIP 执行（`runs/b0-smoke`，measured `cb94c0ea`，保留作证据）。`server_args()` 增加 `--log-verbosity 4` 后在新目录重测，日志不变推理。
4. **Python 3.11**：本机只有 3.12，`py -3.11` 不可用。用 uv 安装 CPython 3.11.18 并以完整路径建 `.venv-b0`。
5. **HIP 运行时安装**：旧项目 `setup --no-start` 需从 HF 下载 1.6 旧权重，因网络失败，未写 `config.json`。运行时 zip 已完整下载并通过 manifest 锁定摘要，用旧包自身的 `_extract_runtime` / `_verify_runtime` / `_activate_runtime` 装入托管根 `runtime\`（安全路径检查与 b9884 版本核验保留），B0 以 `--server` 显式指定（`runtime_origin: explicit`）。未下载用不到的 1.6 权重，未使用 `--force`，未更新 HIP 构建。
6. **doctor** 仅作端点诊断；`8118` 空闲，`8111` 无服务，未动其他进程。

## 7. 失败页、未完成、不可复核项与下一轮

- **正式集 5 页失败**（1651 次尝试，`status: failed_pages`，脚本按设计以退出码 1 结束）：3 页 `ValueError: Blank Markdown`（版面重组后 Markdown 为空；失败页不写 trace，根因未进一步定位，可能是版面无可识别块或全部为忽略标签）；2 页 `RuntimeError: Error code: 500 - The model produced output that does not match the expected peg-native format`（服务端 PEG 语法校验拒绝模型输出，PaddleX 对同一块重试 3 次均失败，分别发生在热测第 15 与第 144 分钟）。这是 B0 的真实失败页：未丢弃、未额外重试、未人工补答案。官方预检 `omni_eval.py` 因 `missing 5` 拒收（退出码 1，未生成 plan 目录）；1646 个已有预测均非空。
- **正式集显存采样**报一次 `sampling_gap`，常驻 / 热峰两项待复测（见第 4 节）。
- **未完成**：DEV 独立标注集（需授权来源）；正式集评分（本机无 Docker Desktop / Linux 容器，无法拉取或运行固定摘要的 `ghcr.io/zeng-weijun/omnidocbench-eval`，也未解析镜像摘要）；未记录 GPU 频率、温度与功率；100 ms 采样可能漏掉短尖峰。
- **不可复核项**：DXGI index 0 重复适配器的来源（推测为虚拟显示驱动）；镜像站下载的两个配置文件已用 BOS 交叉核对，但 GGUF 只能依据官方页面摘要；62 次无图像编码行的请求未定位；5 个失败页的根因未定位。
- **工程提示**：`--log-verbosity 4` 下正式集 `server.log` 达 5.4 GB（4200 万行，约 3.3 MB/页）。长跑应考虑只在启动阶段取 4 级证据或改用 `--log-file`，本轮未改，以免测量 SHA 中途变化。
- **下一轮建议**：按任务文本仅验证插桩透传（B1）——在布局后、识别前记录区域 ID、顺序、校正后裁图与任务类型，原样透传，对照 B0 重跑噪声并逐页比框、顺序、类型、提示、文本与最终 Markdown；插桩若改变输出先修复。B1 的插桩恰好能定位这 5 页失败。在此之前不要替换任何识别器，也不要用本轮时延做性能声明。

## 8. 复现命令

在 HeuristicDoc 根目录的 PowerShell 执行。`$Repo` 为旧仓库 checkout，运行时位于 `%LOCALAPPDATA%\PaddleOCR-VL-ROCm\runtime\`，资源在 `models/r002`（本机需 `HF_ENDPOINT` 指向可达镜像）。

```powershell
$Base = '2eb30e47b22f5e424f5521c27246475d94f05fda'
$P = '.\.venv-b0\Scripts\python.exe'
$Repo = (Resolve-Path '..\PaddleOCR-VL-ROCm').Path
$Exe = Join-Path $env:LOCALAPPDATA 'PaddleOCR-VL-ROCm\runtime\llama-server.exe'
$env:HF_ENDPOINT = 'https://hf-mirror.com'
& $P -m scripts.r002_assets --out models/r002
& $P -m scripts.r002_assets --out models/r002 --offline
& $P -m scripts.r002_memory list          # 取有 PDH 计数器的 RX 7900 XTX LUID
& $Exe --version                          # 9884 (86961efd5)
& $Exe --list-devices                     # ROCm0
& $P -m scripts.r002_smoke --out data/r002
$Common = @('--server',$Exe,'--rocm-repo',$Repo,'--luid','0x00000000_0x00013af9','--hip-device','ROCm0',
  '--driver','32.0.32029.2010','--bench-id','xtx-01','--warmup-images','data/r002/warmup','--port','8118')
& $P -m scripts.r002_baseline @Common --scope smoke --images data/r002/smoke --out runs/b0-smoke-2
& $P -m scripts.r002_compare --baseline runs/b0-smoke-2 --out runs/b0-smoke-2/summary.json
# 正式集（仅推理，约 2.8 小时；评分需 Docker，本机不可用）
& $P -m scripts.r002_baseline @Common --scope official --images data/omni16/images --out runs/b0-full
python scripts/omni_eval.py --gt data/omni16/OmniDocBench.json --pred runs/b0-full/md --out runs/b0-full/plan  # 预检；本机因 missing 5 拒收
python -m unittest discover -s tests -q   # 71 tests
python -m scripts.submit_task --base $Base
```

数据集按 [OMNI_EVAL.md 第 1 节](../../docs/OMNI_EVAL.md) 的修订号下载到 `data/omni16`（本机用 `huggingface_hub.snapshot_download` 的等价调用，`HF_ENDPOINT` 指向镜像），GT SHA-256 核验一致、1651 个图像 stem 与 GT 页名完全对应。

LUID 重启后会变化，复跑前重新枚举。原始日志、逐页预测、`trace/`、`vram/samples.jsonl`、数据集与模型只留本机；各产物 SHA-256 见 `reports/r002/results.json` 的 `evidence_sha256`。
