# D1 之前的数值复核

仅限独立裁判。脚本不读 GT、不会推理或开关模型。先实现逐页日志与独立证据核对程序，不接收操作员直接填写的通过标志。所有 facts 从不可变源记录提取，保存每字段的来源路径、提取命令、版本与证据摘要，独立校核并封存。哈希均来自不同时间点的原有锁或只读回执，不随候选更新。命令行校验不能代替权限、真实前向计数、数据隔离、合法来源和阶段核查。将账本的 D1 启动检查嵌入入口，不能凭脚本退出 0 独立启动。

```powershell
python -B task/R007/support/test_gate.py
python -B task/R007/support/gate.py --facts "$J/d0_facts.json" --facts-sha256 $FactsDigest --manifest "$J/keys.csv" --rows "$J/D-all.csv"
```

退出 0 只表示下列算术未发现违例，3 为研究条件未达到，2 为输入错误。非零时不启动 D1。现场记录与汇总相冲突时以未通过处理。处理真实资料只在私有目录中进行。两个 CSV 的格式见 [PAIRED](PAIRED.md)，rows 必须是单遍 D0 全部 1,651 行。

`d0_facts.json` 是单个 UTF-8 JSON 对象。字段只允许以下集合，禁止 null、数字代替布尔值或额外键。缺证据的布尔项用 false 并列原因，数字未知时不给脚本喂假值，记录无法复核，保持 D1 关闭。

- 64 位小写十六进制字符串 `manifest_sha256`（事前私有清单）和 `rows_sha256`（封存 D0 CSV）。
- 布尔值 `lineage_checked`、`ledger_reconciled`、`baseline_trusted`、`pr9_verified` 来自 R006 交接。`scorer_ready`、`budget_locked`、`scope_locked`、`isolation_verified`、`recovery_frozen`、`C_first_sealed`、`C_final_sealed`、`C_final_safe`、`policy_consistent`、`dev_protected`、`S_before_real`、`D0_complete` 分别来自评分预检、未用额度与联锁、范围、隔离、恢复、C 两次封存、最终版接管风险、版本一致、开发保护检查、S 早于本轮真实布局首测及 D0 两臂完整性。A 的事前元数据盘点不读布局预测质量。
- 非负整数 `S_sources`、`S_positive`、`S_negative`、`S_correct`（严格正确接管数）、`S_taken`、`S_bad_accepts`（负例误接管数）、`S_critical`、`S_risk_unknown`。正负例与来源身份另外逐条核对。
- 非负整数 `D0_T_calls`、`D0_H_calls`（仅正式实测 V4 前向，预热另报）、`D0_rescues`、`D0_technical_failures`、`D0_new_critical`、`D0_unresolved_new_risk`。最后两项是相对 T 新增严重错误或不能排除新增风险的页数，必须包含回退页，不能用接管页指标代替。

测试中的通过样本只是内存合成数据，禁止转作运行依据。
