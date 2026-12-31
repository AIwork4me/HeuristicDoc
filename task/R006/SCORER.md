# S0 到正式评分 · 优先复用 OmniDocBench-ROCm

本机 Windows 原生 RX 7900 XTX 执行 PaddleOCR-VL-1.8，评分在同一台主机的可用环境执行，优先复用本机已有的 [AIwork4me/OmniDocBench-ROCm](https://github.com/AIwork4me/OmniDocBench-ROCm) 和它调用的 [官方 OmniDocBench](https://github.com/opendatalab/OmniDocBench)。**先复用，后补缺。** 不要默认重装 Docker，不运行其他模型示例，不动注册表或榜单。

## 1. 先找真正跑过的环境

- 只读检查 Windows 兄弟仓库、已知开发目录和已有 WSL 发行版中的核心仓库、上游 checkout、评分 venv、CDM 脚本、缓存和历史复现命令。核验远端、工作树及实际安装包来源。无本地副本时从上述两个公开仓库拉到独立目录，在已核准的环境中安装。不得 reset、清理用户工作树、覆盖本机模型环境或强制升级已有依赖。脏工作树保留，使用相同提交的独立干净 worktree。
- 将平台仓库版本、官方评分代码版本、数据修订、模型及驱动分开锁。平台文档中 `2b161d0` 是上游代码引用示例，执行时解析实际完整 SHA、核对与 v16 的兼容性。GT 以 [DATA.md](DATA.md) 的 `d386947f7fc3bafdcd756c8485845a2f43a19875` 和内容摘要为准，不能将代码短 SHA 当数据版本。旧版 1.6 的模型得分、白名单、历史失败或容差不得用作本次 1.8 结论。
- 核对 [架构](https://github.com/AIwork4me/OmniDocBench-ROCm/blob/main/docs/architecture.md)、[操作说明](https://github.com/AIwork4me/OmniDocBench-ROCm/blob/main/docs/onboarding-runbook.md)、[Makefile](https://github.com/AIwork4me/OmniDocBench-ROCm/blob/main/Makefile)、[CDM 常见问题](https://github.com/AIwork4me/OmniDocBench-ROCm/blob/main/docs/pitfalls.md)。历史 Windows 成绩与部分版本的原生后端支持范围不同，实测本机 `omnidocbench-rocm score --help`、backend、`OMNIDOCBENCH_CHECKOUT`、`pdf_validation.py` 和实际 Python 路径。若 Windows 原生已能完整评分就复用。否则使用同机 WSL2 调用平台 Linux 评分器，Windows 推理平台如实记录 windows-hip，WSL 的 linux-rocm 仅表示评分后端，不能修改模型平台证据。
- 评分环境与模型环境分开，优先沿用上游 checkout 已经验证的 `.venv`，核对 Python、TeX、CJK 字体、ImageMagick 7、Ghostscript 和终端编码。S0 使用可再现的私有目录，禁止挂到 OneDrive 或公共 CI。测试含中文的公式能否正常渲染，检查空框与颜色通道，并用同式对照排除 CDM 静默零分。

在同机 Linux / WSL 从实际仓库路径设置环境变量。示例须根据本机实际 checkout 和 CLI 调整，不能不经检查照搬路径。

```bash
set -eu
export OMNIDOCBENCH_CHECKOUT="$U"
git -C "$C" rev-parse HEAD
git -C "$U" rev-parse HEAD
command -v omnidocbench-rocm
omnidocbench-rocm score --help
omnidocbench-rocm cdm --help
# 仅缺失时，在独立环境中使用当前已审版本的安装入口
# python -m pip install -e "$C"
# make -C "$C" setup-linux
# make -C "$C" provision-cdm
# bash "$C/engine/omnidocbench_rocm/cdm/smoke_cdm.sh"
```

C 指平台仓库，U 指上游仓库，J 指新建的本机私有裁判目录。独立 Python 3.11+ 运行本包工具。确定实际命令而非仅回显说明，旧版 `make repro-score` 可能只打印示例。原有安装不完整则主动补齐。若确需 WSL 权限、初始化或重启，由执行端保存恢复状态，不自行重启或修改组织安全设置。

## 2. 只做评分，不重复推理

平台的 [adapter 合约](https://github.com/AIwork4me/OmniDocBench-ROCm/blob/main/contracts/adapter.md) 与实际 CLI 是接口依据。典型入口如下。本包的 `rocm_score.py run` 会调用该子命令，**不要再手动重复运行**。

```bash
omnidocbench-rocm score --platform linux-rocm --version v16 --cdm \
  --predictions-dir "$MD" --run-stats "$STATS" --dataset-dir "$DATASET"
```

只允许执行 score 阶段，禁止触发 `infer`、`run --stage all`、`publish`、hub 更新或模型下载。推理由 HeuristicDoc 的受限入口单独完成。核对 `_run_stats.json` 来源，engine 填实际后端，count 为 1651、fail 为 0、limit_pages 为 null，逐页有真实耗时、尝试、结果和恢复标记。ok 与 fallback 的包含关系按本机锁定版本声明，核对逐页身份与总数，禁止将恢复写成原版成功。正式统计必须由采集台账生成，离线规则写清继承的原始推理和新增调用 0。将纯 MD 目录与统计文件分开。若平台只接受同目录的 sidecar，派生只读副本另放，逐页字节与原件一致。各臂使用唯一目录 basename，防止上游按 basename + match_method 生成同名结果覆盖。

## 3. S0 真实能力验收

以下示例在 HeuristicDoc 根运行。先确认命令行工具确由选定版本提供，核对安装包路径、版本、实际入口和 Git SHA。`probe` 记录两个来源与参数摘要，不能代替执行。已有本机方案与本包接口有出入时，在 HeuristicDoc 内写薄适配器加回归测试，保留原版调用链和输出，不能因参数变动跳过主仓库。默认示例为 WSL。先用上游原生的脚本或平台已有 CDM smoke 检查基础环境，跑 S0 前确认命令对应的 CLI 可在任意目录调用。原生支持已实测时改用 `--platform windows-hip`。

```bash
T=task/R006/support/rocm_score.py
python -B "$T" probe --central "$C" --upstream "$U" --out "$J/probe-01"
for A in A1 A2 B
do
  python -B "$T" run --central "$C" --upstream "$U" --arm "$A" --out "$J/$A-01"
done
```

S0 用自造的一页测试文档，A1、A2 两次相同，B 故意改错文字、阅读顺序、公式、表内容和表结构。工具把 GT、预测及合成 stats 写入本次私有目录，全程不读真实标签、不用模型。部分版本按固定路径读取 GT 或强制全量。必须从日志、有效配置和 `page_match.page_count=1` 确认实际用了合成 GT，不能把真实标签指给冒烟。若 CLI 仅支持全量，可调用该 checkout 实际使用的官方 `pdf_validation.py` 配合同配置的单页输入做 S0，复用平台环境与依赖，补测试及等效收据。P0R 必须实际执行平台全量入口，除非有明确的兼容性故障证据。

检查 `eval.log`、实际 YAML、上游原始 JSON、环境报告与公式渲染。原始输出可能位于上游 result 目录，先在独立工作副本隔离旧输出。每次以日志和文件摘要绑定本次产物，保留相同的上游文件前缀。不得套用旧发布成绩。以 [rocm_review.template.json](support/rocm_review.template.json) 为每次创建单独审核文件，填写本次 `run.json` 和实际上游原件的 SHA-256、实际复核主体。逐项核实才勾选，脚本可以在有明确证据时自动核对。下列命令对每个臂执行一次，`R` 为本次私有运行目录，`M`、`E`、`S` 分别为实际 metric_result、stage_execution、run_summary 原件路径。不得将平台简化报告当成官方原件。没有上游 summary 时删除模板中的 run_summary 并省略该参数，Overall 只能按公式明确派生。

```bash
python -B "$T" verify --run "$R" --metric "$M" --stage "$E" --summary "$S" \
  --review "$J/$A-review.json" --out "$J/$A-card.json"
# 所有三次均已独立复核后
python -B "$T" gate --cards "$J/A1-card.json" "$J/A2-card.json" "$J/B-card.json" --out "$J/s0-pass.json"
sha256sum "$J/s0-pass.json"
```

A1/A2 六项差值每项 ≤ 0.000001。A1 的 CDM、TEDS、TEDS-S、Overall 各 ≥ 90，两个 Edit 各 ≤ 0.05。B 四项分数需降低，两个 Edit 需上升。这是项目自检阈值。分数不符先检查指标路径、匹配与夹具。变更测试适配后重跑全部 S0，不删失败或调低标准。新终端再次运行 probe 及 gate，核对协议和收据一致，注册原回执摘要并在采集前独立验证。真实 CDM、CJK、软件指纹、生成的配置与原始输出必须有证据。模拟单测和手写 PASS 文件都不得解锁 GPU。

## 4. 用同一评分器给全量结果打分

先让独立裁判对冻结的 P0R 运行下列命令，核对通过后才进入表格臂。V0、Vstar 在各自预测封存后使用同样的路径。Vstar 未做任何修改且与 V0 代码、配置和完整预测摘要一致时，可明确复用同一评分卡。预注册的 LOCK 必须取自封存凭据，不能临时计算新值替换。

```bash
A=P0R
R="$J/$A-score-01"
python -B "$T" run --central "$C" --upstream "$U" --arm "$A" \
  --gt "$DATASET/OmniDocBench.json" --pred "$J/sealed/$A/md" \
  --stats "$J/sealed/$A/_run_stats.json" --gate "$J/s0-pass.json" --lock "$LOCK" --out "$R"
# 根据实际日志定位 M、E、S，在本机复核并生成独立 review 后，重复第 3 节的 verify
```

对照[上游结果说明](https://github.com/opendatalab/OmniDocBench/blob/main/skills/SKILL.md#result-parsing-and-validation)及当前固定版源码。`rocm_metrics.py` 读取下列官方字段，不按数字大小猜单位，不从单样本平均拼成绩。

| 指标 | 字段及单位 |
|---|---|
| Overall ↑ | run_summary 的 notebook_metric_summary.overall_notebook，百分制，核对 ((1−Text Edit)×100 + TEDS + CDM)/3 |
| Text Edit ↓ | text_block.all.Edit_dist.ALL_page_avg，0 到 1 |
| Formula CDM ↑ | display_formula.page.CDM.ALL × 100 |
| Table TEDS ↑ | table.page.TEDS.ALL × 100 |
| TEDS-S ↑ | table.page.TEDS_structure_only.ALL × 100 |
| Reading Order Edit ↓ | reading_order.all.Edit_dist.ALL_page_avg，0 到 1 |

必须同时满足 1,651 个唯一原图、1,651 个真实预测文件、无缺失或额外产物、1,651 个真实完成槽位、`stage_execution.page_match.page_count=1651`。逐页键集合必须完全匹配。CDM/TEDS 的 sample_count 均大于 0，timeout、error、exception 各 0，匹配超时回退计数单列。审查真实公式渲染、逐页遗漏、报错跳页、空预测和过滤原因。项目对空页的处理见 [FIVE.md](FIVE.md)，每个空输出的封存证据均须核查。官方有效得分、所有工程故障已解决和模型质量达标是三项独立判断。

若旧 revision 的字段或统计产物确有差异，核实对应聚合/分母和异常日志，添加有测试的版本适配。无法从旧版核实时优先升级到与同一数据版本兼容且具备明确证据的上游固定版，对所有臂同口径重评，切勿合成缺失计数。官方全量失败只修评分并使用相同已封存输出，不额外调用模型。所有全量分数及签名外的明细对开发侧隔离到 V* 锁定。基线通过时先在实验 PR 给出页数、五页验收、耗时和协议摘要，写明分数已封存，实验结束或终止时补全真实分数及实际限制。

## 5. 全量文件与推理逐页复核

按 [工具说明](support/README.md) 使用 `support/baseline_gate.py`。它把通过的五页试验、正式完整轨迹、P0R 评分卡和实送预测的摘要绑定起来，验证正式五页再次有完整终态，核对恢复页统计和未触发恢复的原始页。判据见 [FIVE.md](FIVE.md)。只有程序检查和本机原始证据审核均通过才允许继续。该脚本不向开发端释放任何分数。若使用等价后备路径，须提供同等字段的真实映射和测试，不能伪造主路径凭证。

## 6. 兼容问题与交付

先解决本地依赖、虚拟环境指向、路径、预检、权限、挂载、图像名编码、同名产物覆盖、TeX/CJK、后台 worker 和内存问题。不能因 Docker 未安装、CLI 参数改名或 Python 路径错误直接放弃。若主仓库某一层确与本机不兼容，保留版本、错误、尝试和退出码，先复用其可工作的环境与配置，按 [后备部署](FALLBACK.md) 执行同版本官方代码或上游固定镜像，S0 和三臂全部同口径。不得混用两套评分器数据。不得伪造主仓库接入或省略六项核验。不得把官方评分器与获官方榜单认可混为一谈。

提交能由新终端执行的复验和正式评分命令、环境锁、实测收据、脚本与测试，更新 HeuristicDoc 的 `docs/OMNI_EVAL.md`。只在 HeuristicDoc 派工和实验分支写入公开成果。不要更改外部两个仓库，不上传原始日志、模型、真值、逐页内容或含文件名清单。
