"""Dated evidence context for the read-only R009 revision audit.

All paths here are repository-relative or anonymous.  Private paths, page
keys, OCR text and model bytes are intentionally absent.
"""
from __future__ import annotations


VERSIONS = {
    "original_task_base": "38d556133718db9544d62d251e4740a55bd75448",
    "r008_parent": "8de5bf90472c40b59a4360dd866498e9ad5f2ce4",
    "original_experiment_head": "e470ce5f3e83da40cd9643c8ab036ba59b788df6",
    "original_measured_claim": "17b4fb860a7ab0d9d5f7574bc6ac6076184fd293",
    "original_results_sha256": "3cf168b0300d852a0bb845edf7cc08528f828c2ed3029f15c917b79a8660ce28",
    "original_review_sha256_normalized": "405c97a20cd238a4a0dcbbe29925a37d435916c9bfabd4a88499649c99bf93b5",
    "original_review_sha256_raw": "4a6729a4fe561b2d0df5d592cea3a4f15dc1e6a16a61a7d85f2518723b58c00d",
    "original_r008_head": "8de5bf90472c40b59a4360dd866498e9ad5f2ce4",
    "original_model_sha256": "da72dc72ca4dc220df0dfde68c1dedc31c58d3e76a25871122e5056227d50092",
    "original_config_sha256": "5dfeb2777f6d0db8177d8128a8acfcf6e6276dc4ac73ea3bf0dc06d6a5e85d8e",
    "original_charset_sha256": "d1979e9f794c464c0d2e0b70a7fe14dd978e9dc644c0e71f14158cdf8342af1b",
    "model_revision": "ed152b8b495f84de93cda5709d768548a9127622",
    "model_source": "PaddlePaddle/PP-OCRv5_mobile_rec_onnx",
    "gate_sha256": "f64da4e1de0aeeb79af1afed092e5fd5bb4cf30af457aa1775d66e02b3f9d88e",
    "strict_clock_sha256": "f211d1c6c77b8aedb4f56cc063cb4dda8b78fb2fcffa6ed92aac231ee283924c",
}

ORIGINAL_ARTIFACT_HASHES = {
    "index_manifest.json": "ae83d32f2d2e8de56e64faec379988167d6422d99e2a4a7d7bffc911388ec1f6",
    "c5_reference_private.jsonl": "bdcd4d72708fb0c80c4deeb706e8ae5954767bc085a8b891148c9f18097cb8ae",
    "c5_teacher_private.jsonl": "a032ac0f1a34a57a51fb3d4277495bc744d1315db48a55eadae309babe9ebd33b",
    "synthetic2_cases.jsonl": "989491e7ef261fc2efd76e37093a06c6a5f2ffda845c25fae205c829a26407c1",
    "synthetic2_eval.json": "57a27b2d33ba2c672b5fc2f1b7263d166ef7331ba189c80138d549099db1c271",
    "synthetic2_eval.predictions.jsonl": "905c213a8b4215f28c8a11544368240b6a21fc6a51818d490fe9a365eff6aa8c",
    "synthetic2_eval_trim.json": "90ab5e80345022b58f133d1203e9999d972ef341bc3e3f86e7e677ec82c6cd7d",
    "predict_v0.jsonl": "0a114138ea26499edc1219c00934704c570c6bd30d858524673e68bb2669f3f5",
    "predict_v0.summary.json": "bedb54f1480f6356b710e19e211a8254115d615ba6d2b2e1d9b9ce97c40d50d6",
    "evaluate.json": "69c6155d8e9d93c985c0c764683cc0ccda7bfe2323e1ca4c2f6f514209dde79f",
    "replay_audit.json": "7f200a3fa2437bf0e04ce20984830790386a884661c14a43be771afb02783eb2",
    "ledger.sqlite3": "b820aa6bad9f258bc8e0f85545ec4f48feb7eb55eb67dbd75b50718e345ff3de",
    "ledger_test.sqlite3": "1093781044b6f9a0c1f1f2af86677973bdad99d932d25fa05b197a690b580ce9",
}

STAGES = [
    {
        "stage": "A 索引与参考（最终物化）",
        "code": "2d0a03c99403d9fa670bb4dbb479d901886a1a4d",
        "window_utc": "2027-01-01 16:16:42.945–16:23:47.101",
        "output": "pages=1,651；sources=933；crops=30,577；C5=4,887；obligations=30,579；physical_starts=30,586；Q=2,008；screen_mismatch=0",
        "quality_reveal_utc": "未适用",
    },
    {
        "stage": "A 原生重放",
        "code": "3c6744bf693a72c12c1782c119ab5acc2b75db1a",
        "window_utc": "2027-01-01 16:23:50.334–16:25:05.612",
        "output": "byte_identical=1,646；missing_original_result=5；changed=0；failed=0",
        "quality_reveal_utc": "未适用",
    },
    {
        "stage": "B 首轮（失败）",
        "code": "2d0a03c99403d9fa670bb4dbb479d901886a1a4d（旧语料；无 run-tag）",
        "window_utc": "2027-01-01 16:23:57.873–16:24:13.918",
        "output": "478 输入（342 M + 136 行）均记 error；S0/S1 全部 abstain、M 全部 error；无有效完整结果",
        "quality_reveal_utc": "仅失败副本；无完整质量",
    },
    {
        "stage": "B r2 / S0+S1 首次完整成功",
        "code": "3c6744bf693a72c12c1782c119ab5acc2b75db1a",
        "window_utc": "2027-01-01 16:24:47.068–16:25:16.108",
        "output": "672 输入（342 M + 330 行）；旧 640 宽正例；S0/S1 接受 0 正例；M 接受 14 正例全错",
        "quality_reveal_utc": "2027-01-01 16:25:16.108（含全部 360 例）",
    },
    {
        "stage": "B r3 / S2 首次",
        "code": "60e28e7ce4edca8bccb966fe4537763e7ce1c937",
        "window_utc": "2027-01-01 16:25:45.244–16:26:48.717",
        "output": "1,118 输入（342 M + 776 行）；S2 接受 88 正例全错、7 负例；同时重判 S0/S1",
        "quality_reveal_utc": "2027-01-01 16:26:48.717（含全部 360 例）",
    },
    {
        "stage": "B r4 / 裁切白边",
        "code": "f755572cb6807f3f6f21af7d5364c19957fe067a",
        "window_utc": "2027-01-01 16:27:14.648–16:29:00.090",
        "output": "1,118 输入；S0/S1 各接受 6 负例；S2 接受 0 正例、13 负例；M 仍 25 接受全错",
        "quality_reveal_utc": "2027-01-01 16:29:00.090",
    },
    {
        "stage": "S0 策略",
        "code": "1fdaf1d5f97926c8d4c7edc435d89175690ed804（与 task/R009/support/policy0.py 逐字节相同）",
        "window_utc": "首轮 16:23:58–16:24:13；首次完整 r2 16:24:47–16:25:16",
        "output": "置信门 .97；r2/r3/r4 共享行解码后重判；最终选择的 V0",
        "quality_reveal_utc": "首次完整 2027-01-01 16:25:16.108",
    },
    {
        "stage": "S1 策略",
        "code": "1fdaf1d5f97926c8d4c7edc435d89175690ed804",
        "window_utc": "与 S0 共用首轮/r2；首次完整 r2 16:24:47–16:25:16",
        "output": "只把 .97 改为 .90；无独立模型调用",
        "quality_reveal_utc": "首次完整 2027-01-01 16:25:16.108",
    },
    {
        "stage": "S2 策略",
        "code": "60e28e7ce4edca8bccb966fe4537763e7ce1c937",
        "window_utc": "2027-01-01 16:25:45.244–16:26:48.717（r3）",
        "output": "只把 .97 改为 .50；但同一提交把单栏正例图宽改为 1100 并重造 240 张图",
        "quality_reveal_utc": "2027-01-01 16:26:48.717",
    },
    {
        "stage": "裁切白边实验",
        "code": "f755572cb6807f3f6f21af7d5364c19957fe067a",
        "window_utc": "2027-01-01 16:27:14.648–16:29:00.090（r4）",
        "output": "额外预处理版本，全部 360 例再次评测；1,118 输入；未采用，最终回退",
        "quality_reveal_utc": "2027-01-01 16:29:00.090",
    },
    {
        "stage": "V0 冻结",
        "code": "2175f07fac568c9adcf7c5d777df2301d9743ba0",
        "window_utc": "commit 2027-01-01 16:29:12Z；首个最终真实调用 16:29:17.262Z",
        "output": "撤销白边，固定 S0 原策略切块；仅运行 V0/s0",
        "quality_reveal_utc": "未适用",
    },
    {
        "stage": "Z 首次真实推理（质量前）",
        "code": "2175f07fac568c9adcf7c5d777df2301d9743ba0",
        "window_utc": "2027-01-01 16:29:17.263–16:37:15.800",
        "output": "C5 槽 N=1,175；无提前保存的 Z 质量文件",
        "quality_reveal_utc": "2027-01-01 17:06:18.516（与全部组一次性揭示）",
    },
    {
        "stage": "Adapt 真实推理（质量前）",
        "code": "2175f07fac568c9adcf7c5d777df2301d9743ba0",
        "window_utc": "2027-01-01 16:37:15.819–16:37:47.586",
        "output": "C5 槽 N=80；无提前保存的 Adapt 质量文件",
        "quality_reveal_utc": "2027-01-01 17:06:18.516（与全部组一次性揭示）",
    },
    {
        "stage": "V* 冻结",
        "code": "无可验证的独立锁/清单；实际最终运行版本仍为 V0",
        "window_utc": "未认证；“V*=V0”文字最早 16:32:28Z 出现在报告模板",
        "output": "无 V* 清单、摘要绑定、私有只读锁、标签或进程日志；V0 与 V* 实际同版本不等于完成冻结",
        "quality_reveal_utc": "未认证",
    },
    {
        "stage": "H 首次真实推理（质量前）",
        "code": "2175f07fac568c9adcf7c5d777df2301d9743ba0",
        "window_utc": "2027-01-01 16:37:47.611–16:52:45.777",
        "output": "N=1,874；无独立 H 质量文件",
        "quality_reveal_utc": "2027-01-01 17:06:18.516（一次性）",
    },
    {
        "stage": "L 首次真实推理（质量前）",
        "code": "2175f07fac568c9adcf7c5d777df2301d9743ba0",
        "window_utc": "2027-01-01 16:52:45.804–17:04:22.779",
        "output": "N=1,502；无独立 L 质量文件",
        "quality_reveal_utc": "2027-01-01 17:06:18.516（一次性）",
    },
    {
        "stage": "X 首次真实推理（质量前）",
        "code": "2175f07fac568c9adcf7c5d777df2301d9743ba0",
        "window_utc": "2027-01-01 17:04:22.809–17:05:34.793",
        "output": "N=256；无独立 X 质量文件",
        "quality_reveal_utc": "2027-01-01 17:06:18.516（一次性）",
    },
    {
        "stage": "真实质量揭示与评估",
        "code": "2f4483a8ff9b7f3daa3c82ddccd7224fd021da48（启动时 HEAD）",
        "window_utc": "日志创建 2027-01-01 17:05:38.379；evaluate.json 写入 17:06:18.516",
        "output": "一次读入 4,887 行全部表；循环 9 个视图；一次写 JSON：HL A_q=167、U=37、lost=33、critical_lost=23",
        "quality_reveal_utc": "2027-01-01 17:06:18.516",
    },
    {
        "stage": "最终报告生成与提交",
        "code": "17b4fb8…（报告）；e470ce5…（报告提交）",
        "window_utc": "2027-01-01 17:06:41–17:06:53",
        "output": "仅生成并提交 reports/r009；全部组质量已经在前一步可见",
        "quality_reveal_utc": "—",
    },
]

TIMELINE_FACTS = {
    "dispatch_utc": "2027-01-01 16:10:25Z（38d5561）",
    "branch_created_utc": "2027-01-01 16:10:42Z",
    "first_code_utc": "2027-01-01 16:16:39Z（1fdaf1d）",
    "first_synthetic_corpus_utc": "2027-01-01 16:23:50–16:23:54Z",
    "b_earlier_than_dispatch": False,
    "date_2026_12_31_source": "仅来自旧 report.py 的硬编码文本，无 Git 或文件时间支持",
    "measured_sha_problem": (
        "旧报告把单一全局 measured_sha=17b4fb8 印到 A–D 各行。17b4fb8 是质量揭示后的报告脚本提交"
        "（17:06:40Z），不是 A/B 的测量快照，也不是最终预测启动时的 HEAD。实际管线节点应分列："
        "index=2d0a03c；ledger/replay/r2=3c6744b；r3+S2+宽图=60e28e7；r4白边=f755572；"
        "final V0 prediction=2175f07；evaluation start=2f4483a；report generation=17b4fb8。"
    ),
    "v0_certified_before_quality": True,
    "v0_evidence": "2175f07 提交 16:29:12Z；首个真实调用 16:29:17Z；最早质量读取约 17:05:38Z",
    "vstar_certified_before_quality": False,
    "vstar_evidence": "无 V* 清单/锁/标签；模板文字仅出现于 2f4483a，无法认证冻结操作",
    "quality_opened_once_all_groups": True,
    "quality_reveal_start_utc": "2027-01-01 17:05:38.379Z（进程启动后读参考）",
    "quality_reveal_write_utc": "2027-01-01 17:06:18.516Z",
    "v0_vs_vstar": "实际最终可执行输出仍为 V0；但不能把“无更好版本/H-L 未达标”写为揭示前不修改的依据",
}

P0_CONFLICT = {
    "observed": {
        "A_q": 167, "A": 319, "U": 37, "lost": 33, "critical_lost": 23,
        "decision": "QUALITY_HOLD",
    },
    "stale_statement": "旧 REVIEW 第 6 节硬编码行：无可靠非空 RM 接管；HL A_q=0；决策 NO_TAKEOVER",
    "root_cause": (
        "报告生成器硬编码行，不是旧实验结果残留，也不是第二套底层数据。"
        "该行由 2f4483a 引入；17b4fb8 只改其他措辞和 model_dir 泄漏，未同步此行动态化；"
        "e470ce5 将冲突报告提交。"
    ),
    "evidence": [
        "evaluate.json：HL A_q=167、U=37、lost=33、critical_lost=23",
        "results.json：decision=QUALITY_HOLD，status=PARTIAL",
        "report.py 在 2f4483a 与 17b4fb8 均保留硬编码旧行",
        "私有状态无更早的 R009 evaluate 产物或 old batch",
    ],
    "fix": "将 report.py 失败行改为 no_takeover_row(aq, decision) 条件函数；新审计报告由同一聚合对象生成并自动检查。",
    "status": "SOLVED_BY_GENERATOR_FIX_AND_CROSSCHECK",
}

SYNTHETIC_PROTOCOL = {
    "total": 360, "dev": 240, "heldout": 120,
    "positives": 240, "negative": 120,
    "positives_dev": 160, "positives_heldout": 80,
    "negatives_dev": 80, "negatives_heldout": 40,
    "screen_C5": 342, "screen_C1": 18,
    "positive_line_counts": {"2": 80, "3": 80, "4": 80},
    "positive_line_counts_by_split": {
        "dev": {"2": 80, "3": 80, "4": 0},
        "heldout": {"2": 0, "3": 0, "4": 80},
    },
    "font_counts_positive": {
        "Arial": {"dev": 57, "heldout": 30, "total": 87, "tofu_cases": 87},
        "TimesNewRoman": {"dev": 47, "heldout": 28, "total": 75, "tofu_cases": 75},
        "MicrosoftYaHei": {"dev": 56, "heldout": 22, "total": 78, "tofu_cases": 0},
    },
    "negative_classes": {
        "two_columns": {"total": 21, "C5": 21},
        "table_3col": {"total": 21, "C5": 21},
        "sub_sup_formula": {"total": 21, "C5": 21},
        "touching": {"total": 21, "C5": 21},
        "truncated": {"total": 18, "C5": 18},
        "rotated": {"total": 18, "C5": 0, "C1": 18},
    },
    "s2_accepted_positives": {
        "dev": 62, "heldout": 26,
        "dev_2line": 30, "dev_3line": 32, "heldout_4line": 26,
        "family": {"MicrosoftYaHei": 45, "TimesNewRoman": 25, "Arial": 18},
    },
    "s2_accepted_negative": 7,
    "s2_accepted_negative_class": "sub_sup_formula",
    "selection": (
        "未做到只在开发组选择、V0 冻结后仅一次揭示保留组。synthetic_eval.py 单循环处理全部 360 例并同时"
        "计算 S0/S1/S2；保留组在 V0 前经历 r2、r3、r4（及失败首轮）多次计分。开发组无 4 行正例，"
        "保留组全为 4 行，split 与行数混杂。事后仅用开发子集复算仍选 S0，但不能改写为当时只看了开发组。"
    ),
    "extra_trim": (
        "f755572/r4 是额外预处理试验（非 S3/V1/V2），全部 360 例再次前向 1,118 次；"
        "S0/S1 各接受 6 个负例，S2 接受 0 个正例、13 个负例；最终被 2175f07 回退。"
    ),
    "r2_corpus": "r2 使用 640 宽正例旧图；60e28e7 同时加入 S2 并把 240 张正例改为 1100 宽；cases SHA 相同，240 张图不同。",
    "ledger_synthetic": {
        "total": 3386, "ok": 2908, "error": 478,
        "runs": {"legacy_failed_no_tag": 478, "r2": 672, "r3": 1118, "r4": 1118},
        "r3_line_whole": [776, 342], "r4_line_whole": [776, 342],
        "r2_line_whole": [330, 342],
    },
    "retrospective_dev": "S0/S1 在开发组均 0 接受；S2 开发接受 62 个全错正例 + 5 个负例，仍选 S0。",
}

REPLAY_FACTS = {
    "r006_official": {
        "pages": 1651,
        "overall": 96.7441064706112,
        "predictions_sha256": "5916b9a0801044dc0c9b714b4efade1796eed77f4ebe2134c1a4213ee3cf2d87",
        "p0r_export": {"ok": 1646, "fallback": 5, "empty": 2},
        "two_peg_pages": 2,
    },
    "file_level_identity": 1646,
    "fallback_pages": 5,
    "r009_zero_call_recovered_p0r": 5,
    "r009_original_primary_complete": 3,
    "p0r_files": 1651,
    "pages": [
        {"id": "XP-1", "case": "NO_BOX", "primary": "0 框/0 义务；final_json 1,229 B；primary blank",
         "p0r_bytes": 0, "p0r_sha": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
         "p0r_recovered": True, "original_primary_available": True,
         "note": "trial-2 全页 OCR 为空，natural-empty；无区域响应"},
        {"id": "XP-2", "case": "EMPTY_RESPONSE", "primary": "1 框/1 义务；final_json 2,512 B；primary blank",
         "p0r_bytes": 0, "p0r_sha": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
         "p0r_recovered": True, "original_primary_available": True,
         "note": "原始 r0 响应存在但空；扩裁后仍空"},
        {"id": "XP-3", "case": "PEG_500", "primary": "16 框/15 义务；primary error；无 complete final_json",
         "p0r_bytes": 2630, "p0r_sha": "6963a4a2c454513c73cdd4d086373b11b4246a083dc95efacb7197446a3d5e6a",
         "p0r_recovered": True, "original_primary_available": False,
         "note": "1 个原始成功响应，14 个恢复；compat 含 1 个 U+FFFD"},
        {"id": "XP-4", "case": "IGNORED_ONLY", "primary": "1 框/1 义务；final_json 2,407 B；header 被 ignore",
         "p0r_bytes": 14, "p0r_sha": "14807d0a0b66452bcd463bef671bb71246ee458c4a19c485e8e9fd639c44dbca",
         "p0r_recovered": True, "original_primary_available": True,
         "note": "原始区域响应非空但原 header 被忽略；export_header 无新模型调用"},
        {"id": "XP-5", "case": "PEG_500", "primary": "86 框/22 义务；primary error；无 complete final_json",
         "p0r_bytes": 3811, "p0r_sha": "bd9852324a8fe37c49134bad059853ccb621485e32651214ad7d7e772481d234",
         "p0r_recovered": True, "original_primary_available": False,
         "note": "21 个原始成功响应，1 个 compat 恢复；compat 含 2 个 U+FFFD"},
    ],
    "r009_index_teacher": {
        "accept": 4879, "error": 8,
        "missed_recovered_c5": 7, "missed_group": "X", "missed_in_Q": 2,
        "reason": "index.py 只读 response-r*.json，未读 recovery-r*.response",
    },
    "answers": {
        "r006_full_1651_official": "YES: 1,651-page P0R official card, Overall 96.7441064706112; 5 fallback / 2 natural-empty pages",
        "r009_rebuild_all_native_assembly_inputs": "NO: XP-3/XP-5 have no complete original primary; recovery contains U+FFFD; index also missed 7 recovered X-group C5 teacher texts",
        "r009_full_replacement_official_replay": "NO: official NOT_RUN; no post-replacement full Markdown/score",
    },
    "zero_call_method": "现有封存事件对象 + 原始/恢复响应 + R006 离线 assemble_from_settings/assemble_from_parsed_blocks；未读取最终 Markdown 作为输入；无模型调用",
}

R008_LEGACY = {
    "page138": {
        "correct": "q1116→r12；q1122→r18",
        "conflict": "旧事件 seq55 的 q1116/r18 是被覆盖映射留下的 skipped 归属；seq33/45 重复 q1122/r18",
        "evidence": [
            "repair-receipt 的 pairs：seq33→34 配 q1116/r12 (response SHA c5b287…d6f)；seq45→46 配 q1122/r18 (response SHA b15920…b80)",
            "最终 trace 的 resolved 与 response-r12.json/response-r18.json 字节哈希一致",
            "两条响应文本 SHA 相同；只能靠封存注册/HTTP 顺序与 receipt，不能靠文本区分",
        ],
    },
    "sha_roles": {
        "3ec11c21": "run-04 实际冻结代码（adapter 集合摘要 40d0132f…4fe0e1e2；run-04 started 09:01:36Z, finished 09:06:28Z）",
        "6dea927a": "C 发现锁检查点提交；仅报告，measured_sha=3ec11c21；D=NOT_RUN",
        "8c9a225": "run-04 完成后的报告/聚合修订；confirmation 写于 09:12:34Z，提交 09:13:46Z；不是原始运行执行代码",
    },
    "read_order": {
        "independent_proof": False,
        "what_is_proven": "C5 lock discovery 09:11:49Z / commit 6dea927a；assess.py 在 confirm 内先核锁再加载 H/L；R007 V* lock 文件本地时间",
        "what_is_not_proven": "锁前没有其他进程/人读取 H/L；H/L 归一化文件已在 C 锁前生成；无系统调用/文件访问审计/独立时间戳",
        "action": "保留 R008 原结论与限制，不改 PR13、不补锁、不改历史 entry/冻结文件",
    },
}

OCR_IMPLEMENTATION = {
    "summary": {
        "fatal_semantic_defect": "NONE_CONFIRMED",
        "preprocess_equivalent": False,
        "preprocess_evidence_level": "CONFIRMED_DIFFERENCE; causal accuracy effect UNKNOWN/LIKELY",
        "max_width_errors": 47,
        "max_width_errors_only_arm": "M_split",
        "max_width_errors_in_Q": 19,
        "max_width_errors_in_HL_Q": 14,
        "planned_msplit_slices": 12881,
        "actual_msplit_inputs": 12765,
        "msplit_slices_not_run": 116,
        "m_max_width_required": 1792,
        "rm_max_width_required": 1536,
        "msplit_max_width_required": 3583,
        "msplit_planned_regions": 4748,
        "current_max_width": 2048,
        "official_paddlex_max_width": 3200,
    },
    "metadata": {
        "input": ["DynamicDimension.0", 3, 48, "DynamicDimension.1"],
        "output": ["DynamicDimension.2", "DynamicDimension.3", 18385],
        "final_node": "Softmax.2",
        "output_kind": "probabilities",
        "nodes": 1019,
        "opset": 7,
    },
    "dictionary": {
        "tokens": 18383, "ascii_space_in_file": 0, "u3000_count": 1,
        "classes": 18385, "blank_index": 0, "space_class_index": 18384,
        "duplicates": 0, "yaml_match": True, "official_dict_sha_match": True,
    },
    "preprocess_difference": {
        "M": {"inputs": 4887, "width_plus_1px": 2506, "mean_abs_diff": 0.04551,
              "max_abs_diff": 1.7412, "same_size_elements_gt_0_1": 0.1458,
              "full_elements_gt_0_1": 0.1824},
        "RM": {"inputs": 8423, "width_plus_1px": 7151, "mean_abs_diff": 0.00364,
               "max_abs_diff": 1.3098, "same_size_elements_gt_0_1": 0.0100,
               "full_elements_gt_0_1": 0.1026},
        "M_split": {"inputs": 12765, "width_plus_1px": 10707, "mean_abs_diff": 0.00379,
                    "max_abs_diff": 1.4824, "same_size_elements_gt_0_1": 0.0098,
                    "full_elements_gt_0_1": 0.1012},
        "decode_diff_500_cases": 0,
    },
    "comparison": [
        {"item": "RGB/BGR", "official": "BGR (DecodeImage img_mode BGR; cv2.imread)",
         "current": "PIL RGB -> [:, :, ::-1] -> BGR", "consistent": "yes",
         "evidence": "inference.yml; rec_dml.py preprocess", "impact": "none confirmed",
         "conclusion": "CONFIRMED equal"},
        {"item": "灰度/三通道", "official": "cv2 IMREAD_COLOR expands gray to 3ch",
         "current": "PIL convert RGB then BGR; gray replicated", "consistent": "yes (semantics)",
         "evidence": "rec_dml.py; all 4,887 crops are RGB PNG", "impact": "gray path not covered by real data",
         "conclusion": "CONFIRMED semantics; limited empirical coverage"},
        {"item": "RecResizeImg", "official": "RecResizeImg / PaddleX OCRReisizeNormImg (cv2 INTER_LINEAR)",
         "current": "reimplemented PIL Image.resize BILINEAR", "consistent": "NO",
         "evidence": "rec_dml.py:61; processors.py; 26,075-input numeric comparison",
         "impact": "all inputs differ; accuracy impact UNKNOWN/LIKELY", "conclusion": "MISMATCH CONFIRMED"},
        {"item": "输入高度 48", "official": "imgH=48", "current": "height 48",
         "consistent": "yes", "evidence": "inference.yml; ONNX input; rec_dml.py:61-64",
         "impact": "none", "conclusion": "CONFIRMED equal"},
        {"item": "配置 [3,48,320]", "official": "baseline width 320; not fixed stretch; dynamic wider input",
         "current": "min width 320, height 48, dynamic wider", "consistent": "partly",
         "evidence": "inference.yml; PaddleX processors; ONNX dynamic width", "impact": "ceil/floor difference; not fixed 320",
         "conclusion": "320 minimum semantic consistent; not a fixed-320 model"},
        {"item": "宽高比/动态宽", "official": "int(48*max(320/48,w/h)); aspect preserved",
         "current": "max(320,ceil(48*w/h)); aspect preserved", "consistent": "NO (rounding)",
         "evidence": "processors.py; predict_rec.py; rec_dml.py:56-61",
         "impact": "84.9% RM inputs +1px; accuracy impact UNKNOWN", "conclusion": "1px rounding mismatch CONFIRMED"},
        {"item": "超宽/截断/max_width", "official": "PaddleX cap 3200, compress wider; old dynamic ONNX path has no 2048 cap",
         "current": "raise ValueError when used>2048", "consistent": "NO",
         "evidence": "rec_dml.py:56-60,170; recog.py:65; ONNX metadata",
         "impact": "all 47 errors are M_split preflight (19 Q, 14 HL Q); 116 planned slices not run",
         "conclusion": "self-imposed mismatch CONFIRMED"},
        {"item": "padding", "official": "right-pad float32 zeros after normalization", "current": "right-pad np.zeros",
         "consistent": "yes", "evidence": "processors.py; rec_dml.py:63-64", "impact": "none",
         "conclusion": "CONFIRMED equal"},
        {"item": "像素范围/mean/std", "official": "uint8/255; (x-0.5)/0.5, [-1,1]",
         "current": "same", "consistent": "yes", "evidence": "processors.py; rec_dml.py:64",
         "impact": "none", "conclusion": "CONFIRMED equal"},
        {"item": "NCHW/dtype", "official": "transpose(2,0,1), float32", "current": "(1,3,48,width), float32",
         "consistent": "yes", "evidence": "rec_dml.py:63-64; ONNX element type FLOAT",
         "impact": "none", "conclusion": "CONFIRMED equal"},
        {"item": "ONNX 输出维度", "official": "1,T,18385 dynamic; one input", "current": "checks 3D, batch1, class 18385, finite",
         "consistent": "yes", "evidence": "ONNX metadata", "impact": "none", "conclusion": "CONFIRMED equal"},
        {"item": "输出 logits/概率", "official": "Softmax final -> probabilities", "current": "checks probabilities; no production logits path",
         "consistent": "yes", "evidence": "ONNX final node Softmax.2; rec_dml.py:68-82; recog.py:80",
         "impact": "none", "conclusion": "CONFIRMED probabilities; no double softmax used"},
        {"item": "CTCLabelDecode", "official": "argmax, max-prob, collapse repeats, drop blank, concat", "current": "same logic",
         "consistent": "yes", "evidence": "PaddleX processors.py; rec_dml.decode_ctc; 500 synthetic probability cases 0 diff",
         "impact": "none", "conclusion": "CONFIRMED equal"},
        {"item": "blank 位置", "official": "index 0", "current": "index 0",
         "consistent": "yes", "evidence": "18385 classes; processors.py; rec_dml.py:32,80",
         "impact": "none", "conclusion": "CONFIRMED equal"},
        {"item": "字典内容/索引/空格", "official": "18,383 tokens + appended ASCII space at 18384; blank 0; U+3000 at 1",
         "current": "[''] + 18,383 tokens + [' ']", "consistent": "yes",
         "evidence": "dict SHA; yaml equality; 18385 output; no duplicates", "impact": "none; no off-by-one",
         "conclusion": "CONFIRMED equal"},
        {"item": "重复字符去重/间隔 blank", "official": "merge consecutive identical class; blank separates repeats",
         "current": "same keep mask", "consistent": "yes", "evidence": "A blank A synthetic comparison; processors.py; rec_dml.py:80",
         "impact": "none", "conclusion": "CONFIRMED equal"},
        {"item": "Unicode/特殊符号", "official": "UTF-8 strings; 10 two-codepoint entries; no normalization",
         "current": "strict UTF-8; no normalization; preserve strings", "consistent": "yes (decoder)",
         "evidence": "dict structure; processors.py; rec_dml.py:27-32,82", "impact": "no decoder loss; policy rejects U+FFFD/control separately",
         "conclusion": "CONFIRMED decoder equal"},
        {"item": "行级置信度", "official": "mean of max probabilities at kept positions; empty=0", "current": "same",
         "consistent": "yes", "evidence": "processors.py; rec_dml.py:81-82; 500 cases <1e-12",
         "impact": "calibration is a model-use question, not formula defect", "conclusion": "CONFIRMED equal"},
        {"item": "索引偏移/有效长度", "official": "no offset; decode full T; no valid_length input", "current": "same",
         "consistent": "yes", "evidence": "ONNX single input x; rec_dml.py:68-82", "impact": "none",
         "conclusion": "CONFIRMED equal"},
        {"item": "静默裁剪", "official": "no silent crop; PaddleX >3200 compresses", "current": "no silent crop; explicit >2048 error",
         "consistent": "partly", "evidence": "rec_dml.py; PaddleX processors; width reconstruction", "impact": "47 M_split errors; M/RM none",
         "conclusion": "no silent clipping; cap differs"},
    ],
    "source_basis": "official inference.yml SHA 5dfeb…; PP-OCRv5 dict SHA d1979…; PaddleOCR 5cf9233; local PaddleX 3.8.0; ONNX metadata (no forward)",
}

TEST_PLAN = {
    "new_audit_tests": 26,
    "note": "Run results are inserted after execution; this context only records the required scope.",
}
