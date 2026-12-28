# OmniDocBench v1.6_full 正式验收

仅在解析器、模型、规则和解码配置冻结后执行。推理进程只读取官方页面图像。标注、评测器和原始评测输出与推理隔离。日常误差分析使用单独的开发集。正式评测发现的问题若用于更新规则，后续同一测试集结果应披露已知样本影响。

## 口径与许可

- [官方数据](https://huggingface.co/datasets/opendatalab/OmniDocBench) 共 1,651 页，含 296 页新增难样本。此入口只接受完整的 [v1.6 发布提交](https://huggingface.co/datasets/opendatalab/OmniDocBench/commit/d386947f7fc3bafdcd756c8485845a2f43a19875) 及[标注文件 SHA-256](https://huggingface.co/datasets/opendatalab/OmniDocBench/blob/main/OmniDocBench.json)。脚本验证标注字节，图片来源由推理端记录与核对。
- [数据许可声明](https://github.com/opendatalab/OmniDocBench#copyright-statement) 限定为非商业研究。评测代码的 Apache-2.0 许可不覆盖页面内容。原始页面、标注、预测、逐页结果、日志及带原始文件名的清单只保存在本地。提交前检查摘要是否泄露内容。
- [PaddleOCR 作者报告](https://www.paddleocr.ai/main/en/version3.x/algorithm/PaddleOCR-VL/PaddleOCR-VL-1.8.html) 为 Overall 97.44、阅读顺序编辑距离 0.1131。[OmniDocBench 榜单](https://github.com/opendatalab/OmniDocBench#end-to-end-evaluation) 为 97.43、0.1129。两项对照分别记录，不能拼接。可复现实验还需保留同评测器、同一批图片上原模型的本地参考分数。
- Real5 和 Wild 使用 v1.5 对应标注，MDPBench 使用独立协议，均不能用本脚本替代。

## 1. 固定数据和镜像

在仓库根目录用 PowerShell 执行。Windows 原生 GPU 负责解析，Python 3.11 或更新版本负责调用脚本，Docker Desktop 的 Linux 容器负责 CPU 评分。提前安装 Hugging Face CLI 并启用 Linux 容器。数据先下载到独立空目录。

```powershell
$revision = 'd386947f7fc3bafdcd756c8485845a2f43a19875'
hf download opendatalab/OmniDocBench --repo-type dataset --revision $revision --include "images/*" "OmniDocBench.json" --local-dir data/omni16
if ($LASTEXITCODE -ne 0) { throw "Dataset download failed" }

$tag = 'ghcr.io/zeng-weijun/omnidocbench-eval:repro-ubuntu2204'
docker pull $tag
if ($LASTEXITCODE -ne 0) { throw "Docker pull failed" }
$image = docker image inspect $tag --format '{{index .RepoDigests 0}}'
if ($LASTEXITCODE -ne 0) { throw "Unable to resolve image digest" }
Write-Output $image
```

首次记录完整的 `ghcr.io/zeng-weijun/omnidocbench-eval@sha256:…`。后续对照实验直接复用相同摘要，若换电脑则按摘要拉取镜像。镜像标签可变，不能保证执行代码等于上游当前分支或历史榜单环境。更换摘要后，必须重跑参考组。详见[官方运行环境](https://github.com/opendatalab/OmniDocBench#environment-setup-and-running)。

## 2. 推理完成后预检

将仅根据图像推理得到的结果放在全新的 `runs/candidate01/md`，例如 `abc.v2.png` 输出为 `abc.v2.md`。单层目录，每页恰好一个 UTF-8 Markdown。大小写和文件名须完全一致，避免额外日志、隐藏文件、符号链接、子目录及陈旧文件。清单校验可以捕获增删改，无法判断同名预测是否真由所报模型生成。每次新建推理目录并保存推理端的提交号、模型及图片摘要、运行日志和失败数。

```powershell
$gt = 'data/omni16/OmniDocBench.json'
$pred = 'runs/candidate01/md'
$plan = 'runs/candidate01/plan'
$evalDir = 'runs/candidate01/scored'
python scripts/omni_eval.py --gt $gt --pred $pred --out $plan --image $image
if ($LASTEXITCODE -ne 0) { throw "Preflight failed" }
$signature = (Get-Content -Raw -Encoding UTF8 "$plan/receipt.json" | ConvertFrom-Json).predictions_sha256
```

每次 `--out` 必须是尚不存在的新目录。默认只做预检和配置生成，不调用 Docker。空白、缺失、错误编码的预测一律阻断验收，先记录失败和覆盖率，修复真实故障后重跑冻结版本。禁止丢弃失败页、使用占位文本或人工补答案。

## 3. 评分与复核

```powershell
python scripts/omni_eval.py --gt $gt --pred $pred --out $evalDir --image $image --expect-predictions $signature --run
if ($LASTEXITCODE -ne 0) { throw "Check verify.log and evaluation.log" }
Get-Content -Raw -Encoding UTF8 "$evalDir/receipt.json"
```

镜像先运行 `bash script/verify_repro_runtime.sh`，通过后才挂载只读 GT、只读预测、只读配置及独立输出目录，禁用网络。容器执行 `python pdf_validation.py --config configs/locked.yaml`。配置参照[上游 end2end.yaml](https://github.com/opendatalab/OmniDocBench/blob/main/configs/end2end.yaml)，保留 quick_match 和 CDM 渲染，三个阶段各设 2 个 worker 以节约内存，不设语言筛选。监控超时与回退，所有组使用同一配置。

| 文件 | 用途 |
| --- | --- |
| `receipt.json` | 数据修订、GT、预测集合、脚本、配置及结果文件摘要、镜像、状态和时间 |
| `predictions.json`、`config.yaml` | 本机核验逐页摘要和实际评分配置 |
| `verify.log`、`evaluation.log` | 检查运行环境、渲染失败、超时、跳页和评分异常 |
| `result/` | 保留上游原始产物，不在脚本里猜测字段或生成替代分数 |

`completed_needs_review` 仅表示程序退出正常、输入复核通过且发现 JSON 产物。逐项检查覆盖率、错误日志和官方聚合结果，确认真实 CDM、TEDS、Text Edit 均已计算，再核对 `Overall = ((1 - TextEdit) × 100 + TEDS + CDM) / 3`。TextEdit 使用 0 到 1 的距离，TEDS 与 CDM 使用 0 到 100 的分数。原始输出若在 0 到 1 范围，按其字段定义统一单位，仅换算一次。保留原始精度到最终展示。另报阅读顺序编辑距离与 TEDS-S。只提交脱敏汇总、复现命令、版本与摘要。若配置、输入或镜像改变，重新验收。

## 4. 从原始结果生成审阅卡

确认评测没有跳页、替换公式指标或隐含子集，检查全部 1,651 页与 CDM 渲染日志。只从评测器输出的 JSON 中选择**完整数据集聚合字段**。在 Windows 中先执行下列命令。

```powershell
(Get-FileHash runs/candidate01/scored/receipt.json -Algorithm SHA256).Hash.ToLowerInvariant()
Get-ChildItem runs/candidate01/scored/result -File -Recurse -Filter *.json
```

建立本地 `local/official.json`。下例中的文件名和路径仅演示结构，实际名称随评测器版本而变。将 `receipt_sha256` 改为上一步摘要，填入审阅人，在逐项检查后才将相应值改为 `true`。文件路径相对评分目录，使用正斜杠，字段路径按 JSON Pointer 格式填写。编辑距离单位为 `distance`，其他字段如果原值为 0 至 1 比例选 `fraction`，原值为 0 至 100 分选 `percent`。禁止抄入数字、引用开发集代理分数或把逐页数据当作全局汇总。找不到字段就从 `sources` 删除该项。

```json
{
  "receipt_sha256": "",
  "reviewed_by": "",
  "checks": {
    "all_pages": false, "real_cdm": false, "aggregate_fields": false, "logs_clean": false
  },
  "sources": {
    "overall":    {"file":"result/example.json", "pointer":"/all/overall",    "unit":"percent"},
    "text_edit":  {"file":"result/example.json", "pointer":"/all/text_edit",  "unit":"distance"},
    "cdm":        {"file":"result/example.json", "pointer":"/all/cdm",        "unit":"fraction"},
    "teds":       {"file":"result/example.json", "pointer":"/all/teds",       "unit":"fraction"},
    "teds_s":     {"file":"result/example.json", "pointer":"/all/teds_s",     "unit":"fraction"},
    "order_edit": {"file":"result/example.json", "pointer":"/all/order_edit", "unit":"distance"}
  }
}
```

```powershell
python scripts/scorecard.py --evaluation runs/candidate01/scored --metrics local/official.json --out local/gate.json
```

脚本拒绝覆盖旧卡。它检查评分回执、固定镜像格式、当前包装脚本、配置、预测清单及所有结果文件的完整性。日志只记录审阅时的哈希，回执没有更早的日志哈希。哈希能发现意外变化，不能独立证明机器执行、字段语义或数据隔离。

- `computed_overall` 用三项原始分量交叉核对官方 Overall。允许 0.005 分展示舍入差，比较目标时同时要求未舍入计算值达标。若上游只输出分项，则显示计算值，Overall 仍列为未知。不要往结果目录加自制文件。
- `author_numerically_eligible` 对照作者的 Overall ≥ 97.44、阅读顺序距离 ≤ 0.1131。`board_numerically_eligible` 独立要求榜单六项全部达到或优于 97.43、0.0259、98.2547、96.6264、98.3333、0.1129，顺序与示例字段一致。两者都要求六项来源完整。
- `unknown_metrics` 列出缺失证据。即使各项数值达到阈值，状态仍为 `requires_review`。审阅者须另行确认聚合字段、基线可比性、无泄漏及独立复跑，不能仅凭退出码宣称追平。


### 与论文表 1 逐项对齐

`author_profile_at_display_precision` 按论文展示精度逐项核对。Overall、CDM、TEDS、TEDS-S 保留两位，文本和阅读顺序距离保留四位，采用十进制四舍五入。目标向量依次为 97.44、98.35、96.56、98.31、0.0258、0.1131。若上游仅给三项原始分量，Overall 可以按公式计算，并显式标记 `overall_source=derived`。该情况下缺失的上游原始字段依然保留为未知。只有六项全达到展示阈值且三分量完整，`complete_profile_at_display_precision` 才为真。它与前述未舍入的两项保守门槛含义不同。两者都需检查原始精度、超时与参考线路。最终报告必须分别写出综合分是否达标、分项是否均达标和跨数据集验证范围。
