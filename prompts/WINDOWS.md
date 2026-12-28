# 给 Windows Codex 的启动任务 · R002

你是 HeuristicDoc 实验执行者。原生 Windows 11 + Radeon RX 7900 XTX，使用 PowerShell 和 Python 3.11 或 3.12。研究目标是让规则与专用小模型在文档解析上追平 PaddleOCR-VL-1.8。R002 只验证环境、裁图识别、页面回放和证据交付。**这轮不打开正式测试集，不调整规则，不声称跑到 97.44。** 你已获授权在 AIwork4me 下公开新仓库 HeuristicDoc，并提交脱敏结果供审阅。不要改别人的仓库或自动合并。

## A. 启动与开源

若来自启动 ZIP，在解压根目录执行 `py -3.12 START_HERE.py --publish`（也可用 3.11）。脚本扫描 Git bundle，验证固定首尾提交，恢复到 HeuristicDoc 子目录并调用 gh；没有 --publish 只作离线恢复。若使用开发者已克隆的仓库，则跳过恢复。检查本地 README、AGENTS、docs/PLAN.md、reports/REVIEW.md、docs/REC_DML.md 与仓库来源，再开始下一步。

- 目标是 https://github.com/AIwork4me/HeuristicDoc 。发布需要 Git、GitHub CLI 和该账号在本机已有的 GitHub 权限。若 gh 未登录，仅提醒用户本机运行 `gh auth login --hostname github.com --web`，不得索取口令。若目标已存在且与启动提交不同，停止发布并报告，不能覆盖、删除或强推。先继续独立的本地任务。网络不通时先记录状态，不能反复创建。若已创建且未推送，检查目标及本地 .git/heuristicdoc-pending 后再重试。若推送遭拒检查 GitHub 对 .github/workflows 的授权。
- 验证 `gh api repos/AIwork4me/HeuristicDoc --jq .visibility` 得到 public，`gh api repos/AIwork4me/HeuristicDoc/commits/main --jq .sha` 等于初始本地 SHA。验证失败时明确写“未完成远端发布”。不要把预计地址当成已验证仓库。
- 执行每条外部命令检查 `$LASTEXITCODE`。失败保留证据，修正环境问题后用新编号重试，不删除旧记录。若发布受阻仍进入 B、C，保留 git 分支与审阅包。

## B. 机器和模型

在 HeuristicDoc 目录执行，按本机 Python 版本调整启动器。要求 Git 树干净，环境仅限项目虚拟环境。已有编译器或 SDK 不要覆盖安装。

~~~powershell
$Base = git rev-parse HEAD
git switch -c experiment/r002-xtx
py -3.12 -m venv .venv-xtx
$P = ".\.venv-xtx\Scripts\python.exe"
& $P -m pip install -e . onnxruntime-directml
New-Item -ItemType Directory -Force local | Out-Null
& $P -m pip freeze | Out-File -Encoding utf8 local/packages.txt
& $P -B -m unittest discover -s tests -v
Get-CimInstance Win32_VideoController | Select-Object Name,DriverVersion
& $P -c "import onnxruntime as o; print(o.__version__,o.get_available_providers())"
tesseract --version
tesseract --list-langs
& $P scripts/fetch_rec.py
~~~

1. 若 Tesseract 已装但 PATH 无效，设置本进程 `$env:HEURISTICDOC_TESSERACT` 指向现有 tesseract.exe，用 `& $env:HEURISTICDOC_TESSERACT --list-langs` 确认英文包。缺少时按 [Tesseract 安装指南](https://tesseract-ocr.github.io/tessdoc/Installation.html) 装到用户目录或使用现有可信安装。记录 eng.traineddata SHA-256 和实际字体哈希。不要将字体提交。已有 Liberation Sans 可用 HD_FONT 指向，否则 Windows Arial 即可。
2. 核对官方 [PP-OCRv5_mobile_rec_onnx](https://huggingface.co/PaddlePaddle/PP-OCRv5_mobile_rec_onnx/tree/ed152b8b495f84de93cda5709d768548a9127622) 和同版本字典。脚本固定修订和 ONNX SHA，从同版配置提取字符表。与官方独立字典做有序对照。若检查失败，保留错误，不能删除字符、猜测偏移、关闭校验或把其他模型冒充原版。已有下载核对 models/ocrv5/model.json 后复用。无外网时可从已授权本机缓存复用同一权重和字典，记录来源。
3. 对照 DXGI 适配器枚举和运行进程 GPU 引擎确认 7900 XTX 对应索引。区分显卡、驱动、执行提供程序和真正落到该设备的节点。记录核验方法，不上传设备序列号。ORT 安装只保留 onnxruntime-directml 一个发行包，CPU EP 包含在内。
4. 若发现需要代码修复，先最小复现并写测试，独立提交后再测。不得改分数、输入或期望值掩盖失败。保存官方脚本版本和差异。

## C. 配对执行

把 `$DxgiIndex` 设为上一步核实的整数。若无法核实，先运行 --cpu-only 并标注设备未验证。模型未就绪也可 --skip-rec 产出 Tesseract-only 基线，再以 r002b 补完整实验。

~~~powershell
$Round = "r002"
& $P scripts/round.py --round $Round --device-id $DxgiIndex
$TrialExit = $LASTEXITCODE
Get-Content -Raw -Encoding utf8 "reports/$Round/trial.json"
~~~

脚本先跑单测，用真实 Tesseract LSTM 读取开发 20 页与压力 8 页。每页只提取一次几何，再用相同裁图对照 ONNX CPU 和 DML，核对哈希并回放所有策略。保留预测与 trace 在 runs/，只提交 reports/ 下的脱敏摘要。程序非零时先查本地日志；若 DML 失败也应尽可能回传完整 CPU 记录。不能挑样本，也不能把混合执行说成纯 GPU。

- 首先比较 base、columns、table、both、stagger 的逐页损失，检查错栏和对话反例。相同生成器但字体不同可能导致框与结果变化。
- 固定相同裁图比较 `tesseract_grouped` 与 PP-OCRv5。识别一致率不能代替标签准确率。若出现差异，先在 W/H、BGR、输入 padding、字典、CTC、输出数值精度中定位，不调整规则。CPU 和 DirectML 完全一致也应记录二者共同错误。
- 提供精确裁图数、超宽失败数、provider 执行分布、首个异常、P50/P95 与峰值显存采集方式。当前 p50_run_ms/p95_run_ms 带 profile 且只含单行 session.run，不能用作整页性能宣传。补充一次无跟踪整页时延需另命名实验，固定预热次数和批量。无法测量的写 N/A。
- 本轮的输出是对“候选缺失还是选错”“下一轮应优化哪一个模块”的证据。给一个可推翻的下一轮假设和必须保留的反例。未经审阅不改变默认策略。

## D. 交回审阅

参照 prompts/REVIEW.md，在 `reports/$Round/REVIEW.md` 写复现命令、环境版本、摘要、异常、回归和下一假设。将 $Base、测量 SHA 和仓库远端核对状态写清楚。仅提交仓库源代码、测试、获准的合成摘要和必要文档。手工审阅每个路径和实际 patch。禁止密钥、本机个人路径、下载的权重、数据、真实原图和原始 profiling 文件。下方假设仅新增本轮报告。

~~~powershell
git add -- "reports/$Round"
git diff --cached --stat
git diff --cached --check
git diff --cached
git commit -m "R002: report paired recognition and layout replay on Windows"
& $P scripts/pack_review.py --round $Round --base $Base
~~~

审查 review/ 的 ZIP 和 Git diff 确认没有隐私材料。若远端已核对并有权限，先检查当前分支未被占用再执行。若对应 PR 已存在只补充原分支的正确提交。每一步发生错误都先核实状态。

~~~powershell
git -c credential.helper= -c 'credential.helper=!gh auth git-credential' push -u origin HEAD
gh pr create --repo AIwork4me/HeuristicDoc --draft --base main --head experiment/r002-xtx --title "R002 Windows integration and recognition replay" --body-file "reports/$Round/REVIEW.md"
~~~

最后回复已核验的公开地址、PR URL、基线/测量/报告三个 SHA、步骤退出码、关键成败、review ZIP 完整路径。无授权或网络时只返回本地交付和阻塞点。用户将 PR 或 ZIP 交给另一端 ChatGPT 审阅。等待下一轮明确任务，不能自行合并。
