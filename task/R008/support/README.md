# R008 离线核算工具

纯 Python 3.10+ 标准库，无网络，无 OCR。工具已经覆盖冻结的像素代理、独占窗口、分组检查、情景排序、跨组复核和摘要绑定。**真实 R006 读取层由 Windows Codex 在实验分支实现。** 不能修改任务工具、手填汇总或把下方中间格式当成现有日志格式。不能直接对真实原件运行旧 runner。

## 私有中间格式

在仓库外全新目录 `$Private` 写 UTF-8、无 BOM、LF。五个 JSONL 的文件名固定为 `Z.jsonl, Adapt.jsonl, H.jsonl, L.jsonl, X.jsonl`。每个文件按锁定名单一页一行，字段唯一且集合精确。下面是造数示意，绝不用于补齐真实行。

```json
{"page":"opaque1","source":"opaque2","group":"Z","part":"first","scan_ns":700000,"wall_ns":90000000,"clock_ok":true,"quantum_ns":1000,"crops":[{"slot":"a","code":"C1","clean":true}],"windows":[{"attempt":"q1","slot":"a","start_ns":1000,"end_ns":30001000}]}
```

- `page/source` 是私有匿名键。注意 R007 `keys.csv` 字段映射为 `uid→page, group→source, split→group`。`part` 取 first 或 cont。每个页键唯一，来源不可跨 split。另用原始清单独立核对键集合与段落，不能仅比较数量。
- `scan_ns` 是同页 CPU 总成本中位数，`wall_ns` 为历史同口径页面耗时，整数 ns 或 null。无筛选的空页也做入站检查并计时，缺少完整测量时填 null。`clock_ok` 表示全页请求时间归属是否完整可用，时钟同域，原点和逐窗包含证据符合 METRICS.md，每个结束时刻不得超过 wall_ns，`quantum_ns` 为每端误差保护量。不明时填 false/null，不用零假定精确。
- `crops` 包括全部历史裁图槽。`slot` 在本页唯一，code 取 C1…C6、OTHER、UNKNOWN。`clean` 只来自后置裁判。`windows` 为本页已知、同域、合法的所有物理尝试时间，按半开区间表示。`attempt` 本页唯一，批共享、无所属、仅有恢复的窗口仍须出现，`slot=null`。多次尝试可绑同槽但 clean 必须 false。缺时钟尝试不能丢出原始总账，在中间表记 `clock_ok=false` 并保留可核窗口；跨域时只展示分域原数，不合并时间。
- 生成 `inputs.json`。`files` 为五个文件的原始字节 SHA-256，每项小写 64 位。`adapter_sha` 为固定映射、读取和计时代码清单的 SHA-256，`evidence_sha` 为原始输入摘要及控制测试回执清单的 SHA-256。清单不含自身或 inputs.json，避免循环自引用。`checks` 中三项为真实布尔值，基于 A 对账、B 筛选一致与控制测试。不要让子程序读取教师材料。证据缺失填 false。

```json
{"schema":"r008.1","files":{"Z":"<sha>","Adapt":"<sha>","H":"<sha>","L":"<sha>","X":"<sha>"},"adapter_sha":"<sha>","evidence_sha":"<sha>","checks":{"reconciled":false,"screen_verified":false,"controls_passed":false}}
```

## 运行与断点

```powershell
$S = 'task/R008/support'
python -B -X utf8 "$S/test_opportunity.py"
if ($LASTEXITCODE -ne 0) { throw 'Core tests failed' }
python -B -X utf8 "$S/test_assess.py"
if ($LASTEXITCODE -ne 0) { throw 'Receipt tests failed' }
# 以下仅在适配器已生成并封存私有文件后执行。先同独立清单核对 InputsSha。
$InputsSha = (Get-FileHash -Algorithm SHA256 -LiteralPath "$Private/inputs.json").Hash.ToLowerInvariant()
python -B -X utf8 "$S/assess.py" discover --private $Private --inputs-sha $InputsSha --out "$Private/discovery.json"
if ($LASTEXITCODE -ne 0) { throw 'Discovery unresolved' }
$LockSha = (Get-FileHash -Algorithm SHA256 -LiteralPath "$Private/discovery.json").Hash.ToLowerInvariant()
# 现在把 InputsSha、LockSha、UTC、DISC 聚合和选择作为 C 检查点提交。确认和该提交绑定后才运行下一条。
python -B -X utf8 "$S/assess.py" confirm --private $Private --inputs-sha $InputsSha --lock "$Private/discovery.json" --lock-sha $LockSha --out "$Private/confirmation.json"
if ($LASTEXITCODE -ne 0) { throw 'No verified confirmation' }
```

工具拒绝覆盖。断点时先按已有证据比对摘要并使用对应结果。confirm 重新计算 DISC 只核对冻结行，不再次计时。发现组文件若与原提交不一致，保留两个版本并停止相应结论。程序退出 0 只是完成核算，读 `lock.status` 和 `decision` 取结论。缺清单时仍可用 `summarize` 对可证的部分给描述统计，严禁绕过 `check_inventory` 获得正式决定。

## Windows 端必须补齐

- 真实 schema 适配、私有对账、像素证据和隔离。原始聚合、重复组、计时完整性、解码与筛选开销、裁判复核说明不得只填 true。
- 在独立脚本中对真实数据用另一种方法核对时长与总数，如端点扫描法对照区间相减。误差按真实 ns 严格核对；转换舍入另列。核查实际成本与候选命中数，覆盖 138/1,513 两段。原时钟精度不确定时说明保守降级。
- 生成额外分桶表、历史风险与参考可用性、结果 JSON 和完整 PR 正文。核对 confirm 的 paired_ci，resample.py 已实现按来源的配对区间。scenarios_ms 和 robust_scenarios_ms 分别是 G 和 J，按每格 J 与固定资格判断情景优胜项。核心脚本不验证真实输入来源或执行选择历史，不能代替物理账本、Git 锁和独立证据。
- 主脚本只允许必要的本地标准库及已核对的图像解码库。检查导入及子进程，离线分析进程阻断网络和启动模型/服务，记录实际执行命令、模块清单、出站/后端触发次数、失败/异常与 UTC。若无法证明零调用，报告不确定且禁止推荐。
