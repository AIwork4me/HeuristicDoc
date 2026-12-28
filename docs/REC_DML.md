# 在 RX 7900 XTX 上核验小型文本行识别器

本实验回答两个问题。相同输入下，CPU 和 DirectML 能否给出相同的文本？ORT 的实际计算节点落在哪个执行提供程序上？结果仅适用于预先裁好的文本行。两个后端一致仍可能同时识错，不能用一致率替代 OCR 准确率、整页分数或 GPU 加速比。

## 准备工作

在仓库根目录打开 Windows PowerShell。使用独立的 64 位 Python 环境，仅安装一种 ORT 包，避免多个包覆盖同名模块。命令以 Python 3.11 为例。先把模型、字典、来源与版本记录放入本地目录。不要提交权重、原图、文本或包含路径的跟踪文件。

```powershell
py -3.11 -m venv .venv-rec
$py = ".\.venv-rec\Scripts\python.exe"
& $py -m pip install numpy "Pillow>=9.1" onnxruntime-directml
New-Item -ItemType Directory -Force local\rec\crops, local\rec\run01 | Out-Null
& $py -m pip freeze | Out-File -Encoding utf8 local\rec\run01\packages.txt
& $py -m unittest discover -s tests -p test_rec_dml.py -v
& $py -c "import onnxruntime as o; print(o.__version__, o.get_available_providers())"
Get-CimInstance Win32_VideoController | Select-Object Name, DriverVersion, PNPDeviceID
```

- 模型须为可信来源、内嵌权重的 **PP-OCRv5_mobile_rec 中文多语版** 单文件 ONNX 导出，单个 FP32 输入 `[1,3,48,W]`，单个 FP32 输出 `[1,T,18385]`。宽度 W 可动态。拒绝额外输出、外部权重、已解码结果和其他字典版本。请记录上游版本、导出工具、opset、两个文件的 SHA-256 和来源。文件哈希只能验证与已知版本一致，不能判断同长度的字典是否适配模型。
- 使用对应版本原始 UTF-8 `ppocrv5_dict.txt`，18,383 条，不要排序、去空格或自行添加 blank。代码自动在前面加 blank、末尾加空格。默认接收概率，仅对明确输出原始分数的导出加 `--logits`。
- 在 `local\rec\crops\` 放入预先矫正、横向单行的 PNG，建议以 `page001/block03/line002.png` 命名。目录中只放测试行。行 ID 为相对路径去掉后缀，保留目录层级和正斜杠。不同格式同名会被拒绝。
- `--device-id` 是 DXGI 适配器索引，0 仅为示例。Windows 显卡清单和 `get_available_providers()` 都不能证明使用了目标卡。多 GPU 机器上先核对 DXGI 枚举，再用任务管理器的进程 GPU 引擎或 GPUView 对照设备和进程，保留实际证据。

## 对照运行

本地 `Get-FileHash` 供核对。首次记录要比对可信发布清单或受控导出的日志，以后复用冻结值。输入值应为 64 位十六进制串。请为每次实验换一个目录，避免覆盖已有报告。

```powershell
Get-FileHash local\rec\rec.onnx, local\rec\ppocrv5_dict.txt -Algorithm SHA256
$modelHash = Read-Host "Expected ONNX SHA256"
$dictHash = Read-Host "Expected dictionary SHA256"
& $py scripts\rec_dml.py --model local\rec\rec.onnx --charset local\rec\ppocrv5_dict.txt `
  --model-sha256 $modelHash --charset-sha256 $dictHash `
  --input local\rec\crops --output local\rec\run01\result.json --provider both --device-id 0
$exit = $LASTEXITCODE
$r = Get-Content -Raw -Encoding UTF8 local\rec\run01\result.json | ConvertFrom-Json
$r.providers.cpu.audit
$r.providers.dml.audit
$r.providers.dml.error
$r.text_disagreements
"Exit code $exit"
```

`--provider cpu` 可独立建立基线，`--provider dml` 可单测。默认 `both` 先 CPU 后 DML，同一模型和字典通过哈希验证后载入。若 DML 不可用，保留 CPU 结果和 DML 错误。缺包、哈希不匹配、无裁图等前置错误会在写报告前退出。

预处理使用 Pillow 双线性调整，按高 48 保持比例，BGR 转 CHW，归一化到 [−1, 1]，右侧补归一化后的 0。动态宽度取 320 与所需宽度的较大值。超过静态模型宽度或 `--max-width`（默认 2048）的行会报错，需记录后分行或改用已验证的宽模型。Pillow 和官方 OpenCV 插值可能存在像素差异。接入前请用几条有人工真值的中英文、数字和空格样例与上游识别器对照，严禁跳过失败行。

## 审阅证据

| 输出或状态 | 解释 |
| --- | --- |
| `providers.<cpu或dml>.lines` | 每行保留 ID、原图哈希、输入宽度、文本、CTC 保留字符的平均最大概率、单次运行毫秒数。置信度未校准。 |
| `audit.kernel_events` | 统计 ORT profile 中带提供程序标识的 Node 内核事件，排除显式 Memcpy。一个融合事件可能覆盖多个算子。计数不能表示计算量占比。 |
| `target_only` | 可见计算事件全部归属指定后端，仍需独立确认物理设备。 |
| `mixed_or_unknown`、`fallback`、`unverified` | 分别表示有混合或缺失归属、仅其他执行提供程序、没有可核验证据。查看 `other_ops` 和原始 trace。不以注册成功代替实际执行。 |
| 退出码 | 0 表示所选后端的可见内核归属通过，双后端时还要求文本一致。2 表示执行或审计异常，3 表示归属通过但文本有差异。 |
| `p50_run_ms`、`p95_run_ms` | 每后端首张先预热一次。统计值只覆盖开启分析时逐行的 `session.run`，不含裁剪、文件读取、解码和模型加载。其他宽度的首次编译可能计入。 |

接入整页时，用稳定的行 ID 回连页码、原图坐标和阅读序。合入前单独测字符错误率、漏行率、跨行拼接及端到端时延。提交审阅时只汇总裁图数量、哈希、版本、硬件核验、提供程序统计、错误数、文本分歧数和延迟分位数。保留原始 JSON 和 profile 供本地复核。

## 上游依据

- [PP-OCRv5_mobile_rec 模型配置](https://github.com/PaddlePaddle/PaddleOCR/blob/main/configs/rec/PP-OCRv5/PP-OCRv5_mobile_rec.yml) 与 [原始字典](https://github.com/PaddlePaddle/PaddleOCR/blob/main/ppocr/utils/dict/ppocrv5_dict.txt)
- [PaddleOCR 行图预处理](https://github.com/PaddlePaddle/PaddleOCR/blob/main/tools/infer/predict_rec.py) 和 [CTC 解码](https://github.com/PaddlePaddle/PaddleOCR/blob/main/ppocr/postprocess/rec_postprocess.py)
- [DirectML 执行提供程序与适配器索引](https://onnxruntime.ai/docs/execution-providers/DirectML-ExecutionProvider.html) 和 [ORT 性能跟踪](https://onnxruntime.ai/docs/performance/tune-performance/profiling-tools.html)

## 将真实识别结果接回合成开发页

在仓库根目录运行。下例复用前面的 Python 环境和两个预期哈希。若已有完整的 `runs/r000`，保留原目录并跳过生成步骤。生成新样本需要本机安装 Tesseract、英文语言包及可用字体。不要把不同批次的裁图或识别报告拼在一起。

```powershell
& $py -m heuristicdoc.dev --out runs/r000 --seeds 4
& $py scripts/rec_dml.py --model local/rec/rec.onnx --charset local/rec/ppocrv5_dict.txt `
  --model-sha256 $modelHash --charset-sha256 $dictHash `
  --input runs/r000/crops --output local/rec.json --provider both --device-id 0
& $py -m heuristicdoc.replay --dev runs/r000 --rec local/rec.json --out runs/replayed
```

回放检查整批页、裁图和识别行 ID，对照原页及裁图哈希，并核对裁图像素与原页区域。每个成功后端必须覆盖所有行。空字符串按实际空输出计分，缺行、重复、错配或哈希不一致直接中止。脚本使用最新代码中的全部解析策略，复用 Tesseract 定位的坐标，只更换分组框中的识别文本和置信度。识别用的外扩边距不会改变布局坐标。

`runs/replayed/summary.json` 保留哈希、执行证据状态和误差统计，不包含原文或识别行。审阅时先查 `profile_status`。必须将 ORT 跟踪文件保留在识别报告旁，才能核对哈希并重算执行提供程序归属。失败、混合或缺失证据会保留诊断结果并返回非零退出码。单方完成不能算双后端验证。

- `mean_loss.tesseract` 在原始词框上重跑，`tesseract_grouped` 在分组框上重跑，二者差异显示分组本身的影响。
- `vs_tesseract_grouped` 逐策略对比分组框的文本识别。按页归一化 Markdown 编辑距离再取均值。差值为候选减去分组基线，负数表示改善。查看 `better`、`worse`、`same` 和各页损失，避免只看均值。
- 若要验证新布局上的退化，用 `--challenge` 生成另一批数据，所有路径均换为新目录，冻结规则后再进行识别与回放。

此实验只能观察固定检测框内的文字变化如何影响解析。漏检区域不会因回放而补回，结果仅用于合成开发集，不计入整页公开榜单。

**选择导出宽度。** 本次 Linux 合成样例 `r001` 的 216 个框中有 143 个在缩放到高 48 后宽度超过 320，最宽 1,317。因此优先使用动态宽度 ONNX。Windows 的字体及定位结果可能不同，可在本机先运行以下检查。固定宽度 320 的导出无法覆盖全部长行，脚本会拒绝静默压缩或截断。

```powershell
& $py -c "from PIL import Image; from pathlib import Path; from math import ceil; sizes=[Image.open(p).size for p in Path('runs/r000/crops').glob('*.png')]; widths=[ceil(w*48/h) for w,h in sizes]; print('crops',len(widths),'over_320',sum(w>320 for w in widths),'max',max(widths))"
```

## 一键准备本项目锁定的首个模型

安装项目依赖含 PyYAML 后，`python scripts/fetch_rec.py` 在全新的 models/ocrv5 路径准备 [官方 ONNX 文件](https://huggingface.co/PaddlePaddle/PP-OCRv5_mobile_rec_onnx/blob/main/inference.onnx) 及[相同修订的配置](https://huggingface.co/PaddlePaddle/PP-OCRv5_mobile_rec_onnx/commit/ed152b8b495f84de93cda5709d768548a9127622)。模型哈希固定，字典由官方 inference.yml 中 PostProcess.character_dict 按原顺序导出，另存变换后哈希。网络下载和 ORT 实机均需要 Windows 执行端复核。已有独立字典应比较每一项而非只核对长度。

`python scripts/round.py --round r002 --device-id N` 用上述下载位置整合已有脚本，N 替换为核实过的整数。与手动分解步骤二选一。只有模型缺失时才用 --skip-rec 运行 Tesseract 基线。保留同一输入集合并记录所有失配。将输入清单和模型修订信息写入 REVIEW.md，原始 ORT 日志不要上传。
