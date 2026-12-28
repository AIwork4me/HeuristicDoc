# R002 在 Windows 上测 RX 7900 XTX 的专用显存

**每个方案独立启动一次，测同一块显卡的总用量。** B0 的 HIP 服务与后续可能加入的 DirectML 进程都要覆盖。Windows 的 [GPU 内存统计](https://devblogs.microsoft.com/directx/gpus-in-the-task-manager/) 会把共享资源计入多个进程。相加会重复计算。单个进程的 [DXGI CurrentUsage](https://learn.microsoft.com/en-us/windows/win32/api/dxgi1_4/nf-dxgi1_4-idxgiadapter3-queryvideomemoryinfo) 也无法覆盖整条链路。

脚本只读 Windows 性能计数器，不修改驱动或推理代码。离线测试仅覆盖模拟输入。Windows 原生接口、驱动计数器和实际数值都需在目标电脑验证。

## 独立采样排障

运行 `scripts.r002_baseline` 时已经自动采样，下面的手工命令只用于独立排查，不要重复采集。自动采样在服务启动前开始，覆盖热测并在结束本轮自有服务后停止，热测窗口用 `warm_ready_ns` 和 `warm_end_ns` 截取。

先下载并核对资源，参见 [B0 复用说明](R002_REUSE.md)。在同一个仓库根目录打开两个 PowerShell 窗口，使用 Windows x64 Python 3.11 或 3.12。每轮换一对全新路径。例子里的 LUID 是占位值，重启系统后需重新枚举。

**窗口 A** 先列出 DXGI 设备，核对 RX 7900 XTX 的名称和容量。把第二条命令的 LUID 换成第一条实际输出。程序会一直采样到收到停止信号。

```powershell
python scripts/r002_memory.py list
python scripts/r002_memory.py sample --luid 0x00000000_0x00001234 --out runs/r002/b0-01/vram --stop runs/r002/b0-01/stop.flag --interval-ms 100 --idle-seconds 5
```

**窗口 B** 先等待空闲采样完成。保持桌面负载稳定，按相同条件对照，避免并行测两个方案。此期间保持本轮推理服务与模型未加载。

```powershell
$RunMem = 'runs/r002/b0-01'
$Deadline = (Get-Date).AddSeconds(45)
while (-not (Test-Path "$RunMem/vram/ready.json")) {
    if ((Test-Path "$RunMem/vram/summary.json") -or (Get-Date) -ge $Deadline) {
        throw 'Check sampler in terminal A'
    }
    Start-Sleep -Milliseconds 100
}
```

现在启动本轮服务、加载模型、预热、跑完整评测。记录阶段起止时间及进程归属。DXGI 索引和 HIP 设备号应分别核实。多 GPU 环境需从服务日志和实际活动确认各后端使用同一张卡。已有服务无法卸载时保留原服务，标记为常驻环境，禁止拿这次的增量推断卸载大模型能节省多少显存。

等全部结果写出后，在窗口 B 单独执行停止命令。失败的推理同样要结束采样并登记失败。等 A 正常退出再读汇总，随后才释放本轮服务。不要关闭他人的服务。自动化时将停止动作放在 `finally`。

```powershell
New-Item -ItemType File -Path "$RunMem/stop.flag"
```

```powershell
Get-Content "$RunMem/vram/summary.json" -Raw -Encoding UTF8 | ConvertFrom-Json
```

## 如何读数

| 本地字段 | 审阅口径 |
| --- | --- |
| `samples.jsonl` | 每行含 `wall_ns`、`mono_ns`、`luid`、`phase`、`dedicated_bytes`。先 idle，再 active。报告只发布去标识化汇总 |
| `idle_median_bytes` | 启动待测工作负载前整卡专用显存中位数。同步检查空闲极差 |
| `peak_dedicated_bytes` | active 窗内整卡专用显存的最大采样值，含桌面和背景进程。不包括共享系统内存 |
| `peak_delta_bytes` | 以上峰值减去空闲中位数，保留负号。所有字节数除以 1,048,576 转为 MiB |
| `interval_ms`、`median_interval_ms`、`max_gap_ms` | 目标间隔、实际中位间隔和最长空档，涵盖全程。记录 `idle_samples`、`active_samples` 和实际窗口 |
| `status`、`warnings`、`samples_sha256` | completed 只表示采集结束。复核原始文件散列、时窗覆盖、警告和工作负载是否完成 |

- **冷启动与热测分列。** 全程峰值包含加载和预热。另取热测起止范围内的实际采样最大值，仍减同一次加载前的空闲中位数。按同一范围比较 B0、候选和上一个方案。若仍保留 0.9B 兜底，必须计入其驻留显存。不要相加各模块独立峰值。
- **时间边界。** 同机 Python 以 `time.time_ns()` 标记阶段边界，按闭区间筛选 active 行。耗时用 `time.perf_counter_ns()` 差值。逐页等待完整服务响应、消费生成器、读取输出到 CPU、完成相同的 Markdown 和 JSON 写入再停表。异步运行时需在发起进程中同步。同一张卡上另一个进程的同步调用无法替代 HIP 服务完成响应。
- **采样不确定性。** 100 ms 是目标间隔，驱动更新可能更慢。短暂分配可能被漏掉，报告写“采样峰值”。短页窗口无采样时填 N/A，延长配对批次，不能填零。首次运行对照任务管理器“性能”页同一 GPU 的专用显存变化，核对从空闲到模型加载再到释放的趋势。有争议时用 [WPR/WPA](https://learn.microsoft.com/en-us/troubleshoot/windows-client/performance/gpu-process-memory-counters-report-wrong-value) 复核。
- **质量检查。** `sampling_gap` 表示最长间隔超过目标 2.5 倍，`wall_clock_discontinuity` 表示相邻两种时钟的增量相差超过 25 ms，`variable_idle` 表示空闲极差超过 64 MiB。以上为本项目排查阈值。遇到这些警告、`peak_below_idle`、`all_zero`、数值持续不随模型加载变化或时窗覆盖不足时，先标为待复测。缺计数器、LUID 歧义、采集中断均不能据此宣称显存改善。

脚本通过 [PdhAddEnglishCounterW](https://learn.microsoft.com/en-us/windows/win32/api/pdh/nf-pdh-pdhaddenglishcounterw) 解析本地化名称，再用 [PdhExpandWildCardPathW](https://learn.microsoft.com/en-us/windows/win32/api/pdh/nf-pdh-pdhexpandwildcardpathw) 展开 `\GPU Adapter Memory(*)\Dedicated Usage`。只接受与目标 LUID 对应的唯一物理实例。若该驱动不提供可验证的数据，保留准确率和计时，显存列填 N/A 并附原因。
