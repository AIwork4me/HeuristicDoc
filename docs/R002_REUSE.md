# R002 在 Windows 上复用 PaddleOCR-VL-ROCm

**B0 先跑完整单页。** 用已有仓库的 Windows HIP 运行时，让 RX 7900 XTX 执行官方 PaddleOCR-VL-1.8-0.9B 的 BF16 GGUF 和配套视觉投影器。用 PaddleOCR 3.8 的 CPU 版 PP-DocLayoutV4 完成版面检测、阅读顺序和形变校正，保留官方裁切、任务提示和 Markdown 重组。报告写明「CPU 布局 + HIP 识别」。即使权重相同，推理后端、数值精度和并发差异也可能改变成绩。97.44 是论文参考值。

主路径见 [task/R002.md](../task/R002.md)。先完成本文第 1 节，再用主路径的自动化脚本。本文第 2 至 4 节仅供手工排障，手工服务不得与测量脚本共用端口。

## 从旧项目拿什么

先检查本机 checkout 的提交和工作区。下表按 [公开 README](https://github.com/AIwork4me/PaddleOCR-VL-ROCm#verified-scope) 编写，项目会更新。把实际用到的链接从 `blob/main` 固定到本机提交，保留未提交修改，不覆盖旧配置、服务或输出。所有新增适配放在 HeuristicDoc。

| 已有入口 | 复用范围 | B0 边界 |
|---|---|---|
| [安装与缓存](https://github.com/AIwork4me/PaddleOCR-VL-ROCm#install)、[CLI](https://github.com/AIwork4me/PaddleOCR-VL-ROCm#cli)、[pyproject.toml](https://github.com/AIwork4me/PaddleOCR-VL-ROCm/blob/main/pyproject.toml) | `config.json` 定位 HIP 运行时，沿用 DLL 目录、健康诊断和本地服务接口 | 默认 `setup --auto` 启动 8111 的旧模型。B0 使用独立的 8118 和 1.8 模型目录 |
| [官方引擎接入](https://github.com/AIwork4me/PaddleOCR-VL-ROCm/blob/main/eval/README.md#official-local-artifact-route) | 对照 `scripts/check_official_paddleocr.py` 的构造检查和 `scripts/run_official_local_v16.ps1` 的阶段划分 | 旧调用示例指向 1.6。显式检查 v1.8、V4、形变、服务 URL 和模型名。旧脚本不要直接跑 `-Full` |
| [分阶段评测](https://github.com/AIwork4me/PaddleOCR-VL-ROCm/blob/main/eval/README.md#the-three-stages) | 参考 `eval/PaddleOCRVLROCm_img2md.py` 的每页输出、`eval/run_eval.py` 的清单与失败统计 | `--version v16` 选择 OmniDocBench 数据版本。R002 先用获授权的开发页，冻结后正式评分按 [OMNI_EVAL.md](OMNI_EVAL.md) |
| [性能脚本](https://github.com/AIwork4me/PaddleOCR-VL-ROCm/blob/main/eval/README.md#g4-performance-acceptance)、[旧成绩范围](https://github.com/AIwork4me/PaddleOCR-VL-ROCm/blob/main/docs/benchmarks/omnidocbench-v1.6.md#public-accuracy-records) | 参考 `scripts/run_g4_benchmark.py` 的计时与环境记录 | 不沿用 G4 的官方样本、不豁免旧失败页、不移植 1.6 成绩 |

## 1. 先读本机，再决定是否启动服务

以下分段在 HeuristicDoc 根目录的 PowerShell 执行。检查每条外部命令的退出码，失败即停在该步。进入新终端时重建变量。样例假设两个仓库相邻，可用环境变量指向已有 checkout 和自定义的托管根目录。若没有旧仓库，可在空的相邻路径克隆 [原项目](https://github.com/AIwork4me/PaddleOCR-VL-ROCm)。

```powershell
$ErrorActionPreference = 'Stop'
$Repo = if ($env:HD_ROCM_REPO) { $env:HD_ROCM_REPO } else { '..\PaddleOCR-VL-ROCm' }
$Repo = (Resolve-Path $Repo).Path
git -C $Repo rev-parse HEAD
git -C $Repo status --short
$Root = if ($env:HD_ROCM_ROOT) { $env:HD_ROCM_ROOT } else {
    Join-Path $env:LOCALAPPDATA 'PaddleOCR-VL-ROCm'
}
$Api = 'http://127.0.0.1:8118/v1'
$Alias18 = 'PaddleOCR-VL-1.8-0.9B'
$Listeners = @(Get-NetTCPConnection -State Listen | Where-Object { $_.LocalPort -in 8111,8118 })
$Listeners | Select-Object LocalAddress,LocalPort,OwningProcess
$Config = Join-Path $Root 'config.json'
if (Test-Path $Config) { (Get-Content $Config -Raw | ConvertFrom-Json).PSObject.Properties.Name }
$Runtime = Join-Path $Root 'runtime'
if (Test-Path $Runtime) {
    Get-ChildItem $Runtime -Filter llama-server.exe -Recurse -File | Select-Object FullName
}
Get-Command llama-server.exe -All -ErrorAction SilentlyContinue | Select-Object Source
```

- 8118 已占用时，先按 PID 确认服务归属。只探测已确认属于本实验的本地服务。核对 `Get-CimInstance Win32_Process -Filter "ProcessId = $ServerPid"` 的可执行路径和命令行、模型文件、启动日志和下文健康检查。全匹配可复用。仅有相同别名、无法核实权重或没有 HIP 日志时另开空闲端口，整套命令同步替换并登记。不要终止其他任务。干扰计时的常驻负载必须披露。
- 只看到 8111 时保留旧服务。根据配置中实际字段找到已验证的 HIP 版 `llama-server.exe`，不要取搜索结果的第一项。运行时缺失时，优先使用旧仓库已有虚拟环境的 `paddleocr-vl-rocm setup --help`。必要时在单独环境执行 `python -m pip install -e "${Repo}[download]"`，再执行 `paddleocr-vl-rocm setup --no-start --root <新的空目录>`。该命令也会下载旧权重，只复用运行时。不要加 `--force`。
- 记录二进制版本、SHA-256 和 HIP 库版本。若旧构建不能读 1.8、加载投影器或使用 XTX，在独立目录测试兼容的 [llama.cpp HIP 构建](https://github.com/ggml-org/llama.cpp/releases)，记录更换原因及构建号。CPU、Vulkan 或其他 GPU 的成功只算诊断。

## 2. 锁定权重和 CPU 端环境

参考 [PaddleOCR 3.8 安装和参数](https://www.paddleocr.ai/v3.8.0/version3.x/pipeline_usage/PaddleOCR-VL.html) 与 [官方 BF16 GGUF 双文件](https://huggingface.co/PaddlePaddle/PaddleOCR-VL-1.8-GGUF#run-the-gguf-pipeline)。官方服务示例使用 CUDA，下面把同一接口接到 HIP，需在 XTX 实测。避免跨环境升级旧项目。已有可验证的相同权重可直接指定目录，保留官方 revision 和文件摘要，跳过下载。

```powershell
py -3.11 -m venv .venv-b0
$P = '.\.venv-b0\Scripts\python.exe'
& $P -m pip install paddlepaddle==3.2.1 -i https://www.paddlepaddle.org.cn/packages/stable/cpu/
& $P -m pip install 'paddleocr[doc-parser]>=3.8.0,<3.9.0' huggingface_hub
& $P -m pip check
& $P -c "import paddle,paddleocr; print(paddle.__version__,paddleocr.__version__,paddle.device.get_device())"
$Cli = '.\.venv-b0\Scripts\paddleocr.exe'
& $Cli doc_parser --help
& $P -m scripts.r002_assets --out models/r002
$Dir = (Resolve-Path 'models/r002/gguf').Path
$Layout = (Resolve-Path 'models/r002/layout').Path
$Lm = Join-Path $Dir 'PaddleOCR-VL-1.8-GGUF.gguf'
$Mm = Join-Path $Dir 'PaddleOCR-VL-1.8-GGUF-mmproj.gguf'
Get-FileHash -Algorithm SHA256 -Path $Lm,$Mm
```

使用脚本锁定的 V4 本地目录。确认本机缓存实际是 PP-DocLayoutV4，记录权重与配置散列、PaddleX 版本和依赖锁。后续复跑使用同一份冻结资源及 revision。下载和编译不进入热测。若官方 CPU wheel 在本机不可用，按官方安装说明核对 Python、Windows x64 和可用 CPU wheel，记录经验证的版本组合。

## 3. 启动与验真

仅在需要新服务时执行下面一段。先将 `HD_LLAMA_SERVER` 设为上一步核实的完整 exe 路径。保留该进程及日志，便于核对显存和请求，日志仅存本地。

```powershell
$Exe = (Resolve-Path $env:HD_LLAMA_SERVER).Path
Get-FileHash $Exe -Algorithm SHA256
& $Exe --version
& $Exe --list-devices
$Run = (New-Item -ItemType Directory -Path ("runs\b0-" + [guid]::NewGuid().ToString('N'))).FullName
$Args18 = @('--model', ('"{0}"' -f $Lm), '--mmproj', ('"{0}"' -f $Mm),
    '--alias', $Alias18, '--n-gpu-layers', '99', '--host', '127.0.0.1',
    '--port', '8118', '--ctx-size', '16384', '--parallel', '1')
$Proc = Start-Process -FilePath $Exe -ArgumentList $Args18 -PassThru `
    -RedirectStandardOutput "$Run\server.out.log" -RedirectStandardError "$Run\server.err.log"
$ServerPid = $Proc.Id
```

多 GPU 时按本机构建的 `--help` 和 `--list-devices` 显式限定到 RX 7900 XTX，检查投影器和主要模型张量的实际设备。待日志显示就绪后执行。复用现有服务时，手动将 `$ServerPid` 设为已核验的 PID，并新建唯一 `$Run` 输出目录。

```powershell
$Owner = Get-NetTCPConnection -State Listen -LocalPort 8118 -LocalAddress 127.0.0.1
if ($Owner.OwningProcess -ne $ServerPid) { throw 'Unexpected endpoint process' }
$Health = Invoke-RestMethod 'http://127.0.0.1:8118/health' -TimeoutSec 10
$Models = Invoke-RestMethod "$Api/models" -TimeoutSec 10
if ($Health.status -ne 'ok' -or $Alias18 -cnotin @($Models.data.id)) { throw 'Unexpected server or alias' }
```

旧环境可另跑 `paddleocr-vl-rocm doctor --json --server-url http://127.0.0.1:8118/v1`。该诊断可能同时检查本地 V3 和 DirectML，分项解释。健康检查和别名只证明接口可用。还要核实服务进程加载的两个文件与散列、HIP 设备、实际 offload 层数、视觉编码路径，以及真实图像请求期间该 PID 的显存与 GPU 活动。记录 CPU 回落或精度转换。旧运行时不支持某个诊断参数时改查日志，不能根据请求参数推断实际设备。

## 4. 用同一张图贯通官方产线

```powershell
$Page = Join-Path $Repo 'examples\input\magazine.png'
if (-not (Test-Path $Page)) { throw 'Set $Page to an authorized local development image' }
& $Cli doc_parser --input $Page --device cpu --pipeline_version v1.8 --layout_detection_model_dir $Layout `
    --vl_rec_backend llama-cpp-server --vl_rec_server_url $Api `
    --vl_rec_api_model_name $Alias18 --vl_rec_max_concurrency 1 `
    --use_layout_deform True --save_path "$Run\smoke"
if ($LASTEXITCODE -ne 0) { throw 'B0 smoke failed' }
Get-ChildItem "$Run\smoke" -Recurse -File | Select-Object Name,Length
```

按 [1.8 官方说明](https://www.paddleocr.ai/v3.8.0/version3.x/algorithm/PaddleOCR-VL/PaddleOCR-VL-1.8.html) 核对实际配置。保持图表和印章识别关闭。若 CLI 缺某参数，先核对版本及 `--help`，再使用同版本 Python API 传入等价参数，检查生效值。检查 V4 区域、形变开关、裁图请求与响应、最终 Markdown 和 JSON 的内容与页数。补测自有文本、表格、公式页，确认任务提示和结果对应。单张示例只检查链路。

**转入配对测量。** 用常驻 Python 进程复用相同构造参数，每次只送一页，消费完整生成器并完成同样的序列化。关闭自己手工启动的诊断服务，改用主脚本重新测。记录冷启动，热测不反复启动 CLI。计时包含请求、裁切、重组和输出。同步采集 Python 与 HIP 服务在同一显卡上的专用显存，不能只看 Python。精度用独立 GT。任何环节未被核实就报告缺口，暂缓模块替换。

**下一步接入点。** 在 HeuristicDoc 中保留官方全页调用作 B0，在布局后、识别前记录稳定的区域 ID、顺序、校正后裁图及任务类型，另存识别后、重组前的结构。先测原样透传，核对区域数和 Markdown；再替换一种区域的识别器。裁图回放只解释误差，全页对照必须重新执行。旧项目的 V3 DirectML + 1.6 为可选历史对照，V3 + 1.8 属于混合实验。若后续引入 [V4 ONNX](https://huggingface.co/PaddlePaddle/PP-DocLayoutV4_onnx)，先单独验证四边形、阅读顺序、形变解码和裁切一致性，再测速度。不能将布局后端迁移与识别器替换合成一次实验。
