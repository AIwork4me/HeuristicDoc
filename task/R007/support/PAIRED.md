# 校核同页布局损益

`paired.py` 只在本机隔离裁判运行。它复核页级指标和配对账目，不读取原图、不判断框是否正确、不替代官方评分、也不能证明一次前向真的被省掉。先由独立裁判依据冻结的分类、几何、顺序及切字协议得出每页状态。预测进程不得访问该工具的输入输出。

## 运行

在仓库根目录使用 Python 3.11 或更新版本。`$J` 为私有裁判目录，`$LockedSha` 来自预先封存的 CSV 摘要。按揭盲顺序各自运行，最后一条只在 D 有实测并允许完整披露后执行。PowerShell 每次执行后检查 `$LASTEXITCODE`。退出非零时修复裁判输入或报告阻塞，不能补零。

```powershell
python -B task/R007/support/test_paired.py
python -B task/R007/support/paired.py --stage C --view Z --manifest "$J/keys.csv" --manifest-sha256 "$LockedSha" --rows "$J/C-Z.csv"
python -B task/R007/support/paired.py --stage C --view HL --manifest "$J/keys.csv" --manifest-sha256 "$LockedSha" --rows "$J/C-HL.csv"
python -B task/R007/support/paired.py --stage D --view ALL --manifest "$J/keys.csv" --manifest-sha256 "$LockedSha" --rows "$J/D-all.csv"
```

## 数据契约

两个文件均为 UTF-8 CSV，必须有下列同序表头。每个分支、版本、遍次单独运行。

- 清单 `uid,group,split`。从已确认的 R006 私有分组和同一图像清单逐项核对后，按固定的 1,651 页顺序一次生成。前两列为原有 64 位小写十六进制匿名页键、来源键，第三列为 X、Adapt、Z、H 或 L。同一来源不跨组。记录 CSV 原字节 SHA-256，核对原有来源数和拆分。不得从当前候选结果反向生成这份清单或临时刷新摘要。
- 配对表 `uid,group,split,take,teacher,hybrid,critical,teacher_ms,hybrid_ms`。按 `--view` 指定切片过滤清单，保留原顺序，只传该切片的行。HL 在两组均已获准披露后取 H 和 L 的并集，保持原始交错顺序，不拼接两个分组文件。ALL 传全部。少页、多页、跨组、乱序、错摘要均拒绝。无结果的页仍占一行。裁判无法核定路由时停止该次汇总，单报事故。
- `take` 表示整页选定独立学生，1 是、0 否。C 是冻结路由意向，拒绝页按教师回放。D 以真实日志为准，若发生实际回退则计 0，并另报救援前的原始失败与全部调用。引擎故障或静默丢失不能伪装成正常拒绝。接管失败不能改写为未尝试。
- `teacher`、`hybrid` 以 1 表示该页严格正确、0 表示确认错误、? 表示未能判定。接管时 hybrid 是独立学生，C 的拒绝页必须等于 teacher；D 则用混合产线实际结果。缺失证据不能写作 0。已证实失败按错误计。
- `critical` 独立记录混合结果的严重错误，1 为有、0 为确认无、? 为无法判断。即使教师同样错误，也须保留严重错误。相对教师新增的严重错误另作归因，不能只统计翻转矩阵。未知风险不得放行。
- C 两个时间字段必须留空。D 用同图同边界、同一对照遍次的真实布局毫秒数，含判定、失败、切换与教师回退。未测或无法匹配时双方留空，孤立时钟另存。禁止用历史平均、模拟回退、裁判耗时、整页 OCR 或缓存响应填入。缺一对即不算该视图总提速。应分别核对接管、回退和故障页实测开销。

## 结果解读

`all_pages` 包含回退，`taken` 只统计接管。严格成功率以全部相应页面为分母，未知仍在分母。独立成功页除以全部页面为 `independent_success_per_page`。全退回的接管正确率为 null。HL 联合视图下，取 `taken.sources_with_success` 作为至少有一页严格成功接管的不同来源数，同源多页只计一次。不用 `all_pages.sources_with_success`，后者包括回退。矩阵键的首位是教师，末位是混合结果。教师正确而学生未知时回归率为 null，并列出 `rr_min` 和 `rr_max` 两个情形边界，它们不是置信区间。

无已知损害且证据完整时，以相关独立来源数 n 计算零事件单侧 95% 风险上界 1−0.05^(1/n)。严重错误看来源总数，回归只看含教师原正确页的来源。若来源独立性或同分布假设不足，仅作描述，不能据此认证上线。D 的 P50/P95 使用最近秩，速度比为教师布局总毫秒除以混合布局总毫秒。输出仅含汇总；公开前仍按揭盲顺序和发布规范检查。
