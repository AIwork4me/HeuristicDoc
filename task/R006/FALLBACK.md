# 后备评分路径 · 仅在主仓库部署确有兼容问题时启用

先按 [SCORER.md](SCORER.md) 完成现有 OmniDocBench-ROCm 盘点和接入。这里的脚本适用于上游固定镜像。仅在不能从主仓库完成对应环节时补齐，失败必须有版本与复现证据。按主协议先独立验收 P0R，再进入离线规则评估。此后备全量包装器沿用旧仓严格非空检查。若存在自然空，必须使用主路径或上游原生的独立审计入口，禁止给空页填字。官方六项与 stage_execution 仍须按主协议核对，后备卡不能放宽验收。

[上游部署、验证及版本说明](https://github.com/opendatalab/OmniDocBench#environment-setup-and-running) · [配置](https://github.com/opendatalab/OmniDocBench/blob/main/configs/end2end.yaml) · [WSL 命令](https://learn.microsoft.com/windows/wsl/basic-commands) · [Docker Engine](https://docs.docker.com/engine/install/ubuntu/) · [Rootless](https://docs.docker.com/engine/security/rootless/) · [WSL systemd](https://learn.microsoft.com/windows/wsl/systemd)

## A. 先把本地环境建好

1. 读仓库 `docs/OMNI_EVAL.md`、`scripts/omni_eval.py`、`scripts/scorecard.py` 和本包脚本，核对版本与改动。检查现有 OmniDocBench-ROCm、本机评分缓存、WSL 和 Docker。可复用此前已验证的镜像及运行环境，仍须做 S0。记录 Windows 版本、虚拟化能力、磁盘、可用内存和 CPU 线程，记录实际评分器 revision 或镜像内容摘要。镜像和数据修订分开锁，不拿当前 main 推定镜像代码。评分只使用 CPU，推理继续用 Windows 原生 ROCm。
2. 若已有符合组织许可且可用的 Docker Desktop Linux 引擎，使用原配置和 Windows Python 3.11+。若主机尚无 Docker，主动在本机 WSL2 专用 Ubuntu 22.04 下部署 Docker Engine。不得将“没有安装”当成结束理由。只用本机守护进程，不把评测数据交给远程 Docker、在线 API 或公共 CI。勿在同一发行版让 Desktop 集成与独立 Engine 冲突。用本地私有未同步目录，避开 OneDrive、公开仓库、凭据目录，先核对 WSL 和 Windows 路径对应关系。
3. 以下命令逐条按适用情况执行，先探测再安装。没有 WSL 时按微软流程安装。已有发行版不得重置、注销、改默认或删除。需要 Windows 提权、首次 Linux 账户初始化、组织许可或重启而当前会话办不到时，落盘恢复状态，注明卡住的命令、错误码和下一条命令。不要自行重启主机、关安全防护或代用户接受条款。继续离线单测与源域开发，恢复后从 S0 未完成项接着做。

```powershell
wsl --status
wsl --version
wsl --list --verbose
Get-Command docker -ErrorAction SilentlyContinue
docker context show
docker version
docker info --format '{{.OSType}}'
wsl --list --online
# 仅在需要新建且系统提供该版本时
wsl --install -d Ubuntu-22.04 --no-launch
wsl -d Ubuntu-22.04
```

4. 新装专用 WSL2 内，从已核对的项目根运行。辅助脚本在专用 Ubuntu 22.04 amd64 内通过 Docker 官方 APT 源安装，不会卸载冲突组件，不会自动把用户加到高权限组。若需恢复中断的安装，复核 APT 配置后按官方步骤续装，保留错误日志。已有引擎优先复用。检查当前用户可运行 Docker。按本机现有权限或官方 rootless 路线配置，避免用管理员权限直接运行未审查的仓库代码。主动排查 daemon 服务、WSL 版本、磁盘、网络代理、GHCR 访问、挂载与路径编码，不能只运行一次 version 就退出。

```bash
bash task/R006/support/setup_wsl_engine.sh --install-in-dedicated-distro
docker context inspect --format '{{.Endpoints.docker.Host}}'
docker version
docker info --format '{{.OSType}}'
python3 --version
```

5. 宿主评分控制脚本建议独立 Python 3.11+，不要改动 Windows `.venv-b0`。Ubuntu 22.04 宿主可用已有隔离 Python 3.11+ 环境。镜像内部则保持上游 Python 3.10、TeX Live 2025、ImageMagick 7.1.1-47、Ghostscript 9.55.0。WSL 下将评分工作目录放在 Linux 文件系统，输入只读，Windows 与 Linux 间复制后逐字节比对。所有脚本从同一份签出的项目根运行，避免 Git 自动换行改变文件摘要。检查工作树编码、Bash 用 LF，修复不能改变语义。
6. 环境故障恢复优先级为已缓存的上游固定镜像、上游提供的 GHCR 镜像、上游同版构建脚本、官方原生环境。禁止跳过 CDM、更改匹配算法、用第三方复刻或把本机分数发送到线上。官方原生路线见 F 节。

## B. S0 可执行的正负对照

在项目根运行下列命令。示例为 PowerShell。WSL 内使用同名相对路径，用 `python3` 或独立 3.11 解释器，`$J` 换成 Linux 私有绝对路径。命令失败先检查退出码。每次运行写新目录，原失败保留。

```powershell
$J = Join-Path $env:LOCALAPPDATA 'HeuristicDoc\r006-judge'
New-Item -ItemType Directory -Force -Path $J | Out-Null
$D = 'task/R006/support/official_doctor.py'
python -B -m unittest discover -s task/R006/support -p 'test_*.py'
if ($LASTEXITCODE -ne 0) { throw 'Fix local tests first' }
python -B $D run --pull --out "$J/s0-01"
if ($LASTEXITCODE -ne 0) { throw 'Inspect S0 and repair before any inference' }
Get-FileHash "$J/s0-01/s0.json" -Algorithm SHA256
Copy-Item task/R006/support/s0_review.template.json "$J/s0-review-01.json"
```

- 首次使用上游 `ghcr.io/zeng-weijun/omnidocbench-eval:repro-ubuntu2204`，解析为 `ghcr.io/zeng-weijun/omnidocbench-eval@sha256:<64位>`。本机已有已审摘要时用 `--image <完整摘要引用>` 代替 `--pull`，后续重跑复用摘要，不随 tag 漂移。不得通过暴露账号密钥解决拉取问题。
- `official_doctor.py` 在相同已锁镜像中调用上游 `bash script/verify_repro_runtime.sh`，再用 `python pdf_validation.py --config configs/locked.yaml` 跑三次。使用仓库全量配置的同一份字节，保留 quick_match、真实公式渲染和 TEDS，配置与 GT、预测只读，容器禁网。只用自产测试页，含 3 段文字、1 个独立公式和 1 张 HTML 表。A1 和 A2 是完全相同的预测，B 故意改错正文、块顺序、公式、表内容和结构。它们既不消耗模型额度，也不能进入真实分母。
- 上游镜像与示例有版本差异时，从实际代码核对字段、公式定界、匹配和路径。若上游更改夹具格式，记录原错误，修改本包测试适配和对应测试后重新冻结、从头做 S0。不能改官方算法、修改通过阈值、手填分数或删除失败记录来让程序通过。查看实际日志确认 CDM 有渲染且无异常、全部元素匹配参与计分、没有隐式过滤。容器正常退出并不保证指标有效。

## C. 验收 S0 并绑定推理入口

核对 `s0-01/s0.json`、`verify.log`、各目录 `evaluation.log` 与 `result/` 原始结果。把 `s0.json` 文件的 SHA-256 小写值、实际审核主体和检查结果写入外部 `s0-review-01.json`。只有检查完的字段可标 true。`sources` 下各项要填相对每个 A1/A2/B 目录的 `result/实际文件.json`、真实全局聚合值的 JSON Pointer 和单位。两项 Edit 选 `distance`，CDM、TEDS、TEDS-S 按上游实际定义选 `fraction` 或 `percent`。以实际仓库为准，不能靠数值大小猜单位。三次应使用同一套字段映射。若路径含运行时间，编写独立的一一映射适配，验证来源，保留原始路径和摘要。

```powershell
$Pass = "$J/pass-01.json"
python -B $D verify --s0 "$J/s0-01" --map "$J/s0-review-01.json" --out $Pass
if ($LASTEXITCODE -ne 0) { throw 'S0 failed, keep GPU locked' }
Get-FileHash $Pass -Algorithm SHA256
```

这是本项目预选的自检门槛。A1/A2 六项最大绝对差 ≤ 0.000001。A1 的 CDM、TEDS、TEDS-S、Overall 各 ≥ 90，两个 Edit 各 ≤ 0.05。B 必须四项分数都降低，两项 Edit 都升高。五个原始字段必须可核。Overall 根据官方公式复算。脚本还会核对文件摘要、环境端点、镜像、夹具和运行日志。核对结果里的真实渲染次数与失败记录，不以测试中模拟出的 PASS 作为证据。

**验证可重复使用**。退出当前终端，在新会话里以同一用户、同一镜像摘要和原封存材料再次执行 verify，输出到新回执文件，检查环境仍可访问、输入与数值一致。保留首次有效回执，写入本轮预注册配置的摘要，不因时间戳变化替换。正式采集入口必须检验原回执摘要、对应机器和实际协议，伪造一个写有 PASS 的文件不得解锁。首次评分器验收失败可在本地修复再验，无需调用模型。

## D. 全量正式评测

先由隔离裁判核对 GT 和图像清单。在各自独立封存后，**先对 P0R、再对 V0** 逐臂执行。只向开发者报告评分是否成功。适应政策锁定 V* 后对 Vstar 执行，并解封三份汇总。仅当完全无修改且策略与预测摘要均相同，Vstar 可引用 V0 同一份实测卡。三版绝不可混用不同镜像、数据、预处理和运行参数。

```powershell
$Full = 'task/R006/support/official_full.py'
$GT = (Resolve-Path 'data/omni16/OmniDocBench.json').Path
$Arm = 'P0R'  # 之后分别 V0、Vstar
$Pred = Join-Path $J "sealed/$Arm/md"
$Run = Join-Path $J "$Arm-01"
python -B $Full run --gate $Pass --gt $GT --pred $Pred --out $Run --arm $Arm
if ($LASTEXITCODE -ne 0) { throw 'Inspect private status and fix the failed stage' }
Get-FileHash "$Run/scored/receipt.json" -Algorithm SHA256
```

`official_full.py` 调用仓库 `omni_eval.evaluate` 两次，第一次严格预检，第二次带预检预测清单摘要实际评分。检查 `status.json`、`preflight/receipt.json`、`scored/receipt.json`、实际镜像与原始评分输出。按 `docs/OMNI_EVAL.md` 第 4 节建立每一臂自己的私有映射 `$J/P0R-map.json` 等，使用该臂 `scored/receipt.json` 的摘要。逐项复核全量分母、真实 CDM、字段含义、异常及日志后填写检查表，不得盲设通过。映射、原始日志和逐页数据仅保存在本机裁判目录。

```powershell
python -B $Full verify --gate $Pass --evaluation $Run --metrics "$J/$Arm-map.json" --out "$J/$Arm-card-01.json" --arm $Arm
if ($LASTEXITCODE -ne 0) { throw 'Missing or inconsistent official evidence' }
```

评分卡保留仓库 `requires_review`。核对所有 1,651 个目标页确实进入官方评测。记录各类 GT 元素数、匹配、跳过、缺失、渲染失败、超时、回退与退出码，核对五个基础字段及 Overall。上游未直接产出 Overall 时，按 [公式](METRICS.md) 复算并标 derived，不能补写到官方原始 JSON。只要算法未动、输入封存有效，环境修复和重新评分无需再次调用模型。评测耗时和推理耗时分列。

## F. 本地容器确实受限时

官方提供 Ubuntu 原生 Conda 路径。按锁定上游代码版本完整安装 Python 3.10、TeX Live 2025 含 CJK、Ghostscript 9.55.0、ImageMagick 7.1.1-47，按该版说明执行 `python -m pytest tools/test_environment_and_smoke.py::TestEnvironmentVersions -v -s` 和官方 `pdf_validation.py`。记录仓库 revision、安装和运行环境锁、依赖检查、版本、输出与错误。主机上官方原生执行也可以证明评分能力。

本包的 doctor 与 full 只包装官方 Docker 镜像。若必须走官方原生或源码构建，执行端另写带测试的同等路径，复用同一 S0 夹具和阈值、数据及预测严格预检、隔离条件、日志、五个聚合字段指针及总分复核。建立真实原生或构建来源回执，不能伪造 GHCR 摘要或削弱仓库现有验证。报告明确区别运行路径，不称镜像协议等价，未满足仓库特定发布约束须标待审。全程不允许使用评分器代理。
