# C5 区域文字私有裁判

`quality.py` 使用 Python 3.11+ 标准库。仅在识别、路由决定和输出日志封存后交给独立裁判。它不加载模型，不访问图片、网络或官方评分器。结果中的质量仅针对有独立区域原文的固定评审集。计时、真实回退、少调多少次 0.9B 和整页质量由各自的独立记录验证。

## 交接

- 在看任何臂的结果前冻结完整 C5 清单、按来源的划分和可评 GT 子集。分别列出全量、抽中、绑定唯一、无法裁决、有效 GT、遗漏、未运行等数量及原因。每次调用只评一个已冻结的子集，禁止按识别结果筛行。不可判样本仍进整体覆盖和异常报告。无独立 GT 就不运行真值裁判，教师一致率不能替代。
- 由隔离调度器维护私有键和出处。路由端只见当次许可的可见输入，拿不到 GT、来源、槽号、路径、T 文本或计时。对每臂分别封存回退前的决定和原生输出，记录代码和权重、私有清单、审计日志的摘要。裁判只在锁后连表。不得将教师文本拷到自主接受行。相同文本本身无法判定来源，需核对调用轨迹、输入白名单和读权限。
- 按真实私有原件适配 Python 字典。若原件使用 JSON，读取器先做严格 UTF-8、重复字段与异常帧检查。表一行一个全局唯一的 crop slot，可用运行内复合键的私有编码。不可用内容摘要或答案匹配，同像素的两个槽必须保留。每个 page 归属唯一 source，各臂必须与冻结清单逐键一致，顺序可不同。保留真实原件在仓库外，仅发布脱敏聚合。

| 参数 | 行字段，禁止额外列 | 说明 |
|---|---|---|
| manifest | slot, page, source | 三个私有非空字符串，页面和槽位在本次评审中全局唯一标识 |
| refs | slot, page, source, gt | 独立审核且裁图粒度完全匹配的原文，保留标点、空格和原定行界 |
| arms | 四个键 T、R、M、RM 各对应一张表 | 每行 slot, page, source, state, producer, text |
| strata | 可选字典 source → 分层字符串 | 合并多个冻结分组报数时，若协议要求组内抽样就传入完整映射。默认所有来源同层 |

- `accept` 须有本臂产生的有效全文，producer 等于所在臂名，RM 表示由组合臂自主交付结果。已成功调用小专模却因校验拒绝的草稿另存私有日志。即便 RM 使用 M 组件，审计器也必须确认 RM 本次确实产生了自主交付决定。T 表仅表示原教师的已验证输出。
- `abstain` 是主动拒绝，只允许 R、M、RM。 `error` 是有证据的技术失败，四臂均允许。两者都要求 producer 和 text 为 null。空输出、异常编码、丢失正常停止证据不能写成接受，应保留原件并由调度器明确记录原因。空 GT、纯空白、未配对代理字符、U+FFFD 或 NUL 不进入可评文本。合法特殊字符遇此限制应列入单独待核记录，禁止私改原文。
- 仅在已执行且有证据的失败时填写 error。漏行、重复、替补、自行补拒绝都不能形成完整结果。臂未运行时按任务规定报告未测，不得给假结果。

## 合成调用示意

在 support 目录执行 `python -B -X utf8 test_quality.py`。以下仅示意字段含义，单来源没有可解释的区间。

```python
from quality import score
k = {"slot": "example01", "page": "p1", "source": "s1"}
def own(arm, value):
    return [{**k, "state": "accept", "producer": arm, "text": value}]
arms = {"T": own("T", "净重\n3.0 kg"),
        "R": [{**k, "state": "abstain", "producer": None, "text": None}],
        "M": own("M", "净重\n30 kg"),
        "RM": own("RM", "净重\n3.0 kg")}
out = score([k], [{**k, "gt": "净重\n3.0 kg"}], arms)
assert out["arms"]["R"]["effective_takeover"] == 0
assert out["arms"]["M"]["counts"]["critical_lost"] == 1
```

## 数值口径

统一 CRLF 为 LF，再做 Unicode NFC。保留单独 CR、前后空格、大小写、字宽、上下标、标点和换行。逐 Unicode 码点计算 Levenshtein 距离。EM 为整串完全相等的比例，微平均 CER 为全体编辑距离和除以对应 GT 总字符数，允许超过 1。所有率以 0–1 小数表达，CER 例外。分母为零返回 null。报告需列明样本分子分母。

| 每臂输出 | 定义 |
|---|---|
| counts | 含总数 n、字符数 chars、自主交付 accept、拒绝 abstain、失败 error、自主全对 correct、最终全对 final_correct、最终缺失 final_missing 等整数 |
| takeover / effective_takeover | 自主交付数 / n，自主且完全正确数 / n。二者仅对学生臂定义 |
| own_em / own_cer | 自主交付的全对数 / n。拒绝及失败按空输出计完整删除代价，是固定分母下的诊断。T 也按同一方式计算 |
| accepted_em / accepted_cer | 仅在自主交付的槽及其 GT 字符上计算，必须与接管率和分母同报 |
| fallback / replay_em / replay_cer | 首项为需回退的比例。裁判用原 T 补拒绝和错误项，T 本身缺失则该项仍按空输出计。后两项为固定集合的离线回放质量。不得写成已实测线上回退 |
| regression / accepted_regression | lost 为 T 全对但组合后变错的槽。分母依次为全部 T 全对数 t_correct、被接管且 T 全对数 accepted_t_correct |
| repair | fixed / t_incorrect_text，仅含原 T 有有效文本却识别错且后来修好的项。原 T 无输出而学生全对另列 recovered_failure |
| critical_regression | 关键投影串原正确后出错的槽 critical_lost / t_critical_correct，另报 T 原全文正确又发生符号损失的 lost_with_critical_change |

关键投影串按出现顺序保留 Unicode 数字、标点、符号和换行的每一次出现。增加、少写、交换位置或重复次数均可能改变投影。GT 无符号但学生新增符号也计风险。投影相等无法证明金额与单位绑定、上下标含义或符号相对文字位置正确，应另用独立标注复核。错误项无有效文本时不能以空投影冒充正确。

每臂必须满足 final_correct = t_correct − lost + fixed + recovered_failure。R 若全部拒绝，回放 EM 可以与 T 一致，但自主有效接管率仍为零。

## 成对来源重采样

同一次抽样给四臂使用同一组来源及其所有槽。各层内按私有来源键排序，以种子 20270101 有放回抽同数来源，默认 2,000 次。每次重算分子分母。out["paired"] 报告 RM_minus_T_replay_em、RM_minus_T_replay_cer、RM_regression、RM_accepted_regression、RM_effective_takeover 等，也含组合相对 R、M 的对应差异。减数顺序见字段名，EM 差越大越好，CER 差越小越好。ci95 取线性插值 2.5%、97.5% 分位，报告 valid、invalid 与 reason。样本分母为零的抽样记无效。单一来源、有效抽样为零或抽样结果完全相同均不给区间。

零次回归只说明此样本未观察到。若 m 个有回归机会的来源中无一发生回归，另列 `1 − 0.05^(1/m)` 作为各来源独立、同一风险下单侧 95% 的**来源发生率**参考上界。lost、accepted_lost、critical_lost 各自采用对应的 eligible_sources，分母为空则上界为 null。该上界不能用于逐裁图风险担保，存在来源相关或异质性时只作敏感性提示。不要把退化抽样当作安全证据。晋级条件按主任务执行。
