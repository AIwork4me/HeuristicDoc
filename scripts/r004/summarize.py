"""R004 · build reports/r004/results.json from the artefacts of the round (counts and digests only).

Reads: the three simulator manifests and their QC reports, the self-made experiment, the ledger
status, the check on the sealed capture (optional when the budget allowed no new call), the
historical public-page diagnostics, and the pre-registration / candidate files. Writes the
required top-level fields ``base_sha``, ``measured_sha``, ``status``, ``budget`` and ``decision``
plus environment, stage SHAs, splits, quality, E0–E4, cost, counterexamples, tests and digests.
Unknown quantities are null; never NaN.
"""
from __future__ import annotations

import argparse
import json
import platform
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _j(path):
    return json.loads(Path(path).read_text(encoding="utf8")) if Path(path).is_file() else None


def _git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, encoding="utf8").strip()


def _slim_check(check):
    """Keep counts, buckets, E4 diagnosis, shift, cost and the second-round tables; drop per-page
    expected/got values, error detail, recognised text and raw responses so no per-page prediction
    or ground-truth text travels in results.json."""
    if not check:
        return check
    out = dict(check)
    pages = {}
    for stem, r in (check.get("pages") or {}).items():
        if "E0" not in r:
            pages[stem] = {"status": r.get("status")}
            continue
        pages[stem] = {"category": r["category"], "variant": r["variant"], "cold": r.get("cold"),
                       "E0": {"all_correct": r["E0"]["all_correct"], "status": r["E0"]["status"], "counts": r["E0"]["counts"], "raw_text": r["E0"].get("raw_text")},
                       "E1": {"all_correct": r["E1"]["all_correct"], "counts": r["E1"]["counts"], "moved": r["E1"].get("e1_moved"), "pairs": r["E1"].get("e1_pairs"), "md_bytes_differ": r.get("E1_md_bytes_differ")},
                       "E2": {"all_correct": r["E2"]["all_correct"], "counts": r["E2"]["counts"], "replaced": r["E2"].get("e2_replaced"), "md_bytes_differ": r.get("E2_md_bytes_differ")},
                       "E3": {"all_correct": r["E3"]["all_correct"], "counts": r["E3"]["counts"], "moved": r["E3_moved"],
                              "guard": r["E3_guard"], "bytes_changed": r["bytes_changed_E3"], "semantics_changed": r["semantics_changed_E3"]},
                       "E4": {k: v for k, v in r["E4"].items() if k != "missing"}}
    out["pages"] = pages
    out["cost"]["per_class"] = {k: v for k, v in out["cost"]["per_class"].items() if v["unique_regions"]}
    # table divergence: counts, topologies and digests only (no recognised cell text, no HTML)
    for row in out.get("table_divergence", []):
        row["crop"].pop("ink_rows", None)
        row["crop"].pop("qty_values", None)
        row["raw_response"].pop("header_row", None)
        row["conversion"].pop("production_html", None)
    out.pop("cache_requests", None)                       # per-request rows stay local; by_class / per_page / totals travel
    out["cache_ledger"] = {k: v for k, v in out["cache_ledger"].items() if k != "requests"} if isinstance(out.get("cache_ledger"), dict) else out.get("cache_ledger")
    if isinstance(out.get("text_slice"), dict):
        out["text_slice"] = {k: v for k, v in out["text_slice"].items() if k != "rows"}   # aggregates only
    return out


def _slim_versions(versions):
    """Per version: commit, GT binding totals, E0–E3 summaries and the E0 flips; the per-page rows stay local."""
    if not versions:
        return versions
    out = dict(versions)
    vs = {}
    for tag, v in (versions.get("versions") or {}).items():
        gb = dict(v.get("gt_binding") or {})
        gb.pop("per_page", None)
        vs[tag] = {"commit": v["commit"], "gt_binding": gb, "summary": v["summary"], **({"note": v["note"]} if v.get("note") else {})}
    out["versions"] = vs
    return out


def _count(rows, split, variant=None):
    return sum(1 for r in rows if r["split"] == split and (variant is None or r["variant"] == variant))


def main(a):
    sys.path.insert(0, str(ROOT))
    from scripts.r004 import ledger as L, seal as S
    sim_rows = []
    for sp in ("smoke", "dev", "reserve"):
        m = _j(a.sim / f"manifest-{sp}.json")
        if m:
            sim_rows += m["rows"]
    qc = {sp: _j(a.runs / f"qc-{sp}.json") for sp in ("smoke", "dev", "reserve")}
    selfmade = {"D2,D3": _j(a.runs / "selfmade-p1.json"), "D4": _j(a.runs / "selfmade-p1-d4.json")}
    check = _j(a.capture / "check.json") if a.capture else None
    hist = _j(a.historical / "historical.json") if a.historical else None
    versions = _j(a.versions) if a.versions else None
    self_variants = (_j(a.selfmade_variants) or {}).get("variants") if a.selfmade_variants else None
    tests = _j(a.tests) if a.tests else None
    prereg = _j(ROOT / "config/r004/prereg.json")
    candidate = _j(ROOT / "config/r004/candidate.json")
    budget = dict.fromkeys(("prior_dev_attempts", "new_dev_attempts", "official_attempts", "reserve_attempts",
                            "extra_warmup_attempts", "smoke_attempts"), 0)
    budget.update(failed=0, refused=0, remaining=12, reused=0, anomalies=None, ledger=None, prior_unknown=False)
    if a.ledger:
        conn = L.open_ledger(a.ledger)
        try:
            st = L.status(conn)
        finally:
            conn.close()
        budget.update(prior_dev_attempts=st["prior_dev_attempts"], new_dev_attempts=st["new_dev_attempts"],
                      official_attempts=st["official_attempts"], reserve_attempts=st["reserve_attempts"],
                      extra_warmup_attempts=st["extra_warmup_attempts"], smoke_attempts=st["smoke_attempts"],
                      failed=st["failed"], refused=sum(st["refused"].values()), refusals_by_kind=st["refused"],
                      remaining=st["remaining"], reserved_unsettled=st["reserved_unsettled"], anomalies=st["anomalies"],
                      ledger={"kind": "sqlite", "location": "one authoritative ledger per controlled experiment root, outside every Git worktree (path bound through $HD_LEDGER)",
                              "slots_sha256": st["slots_sha256"], "basename": Path(a.ledger).name,
                              "sha256_read_only": L.sha256_file(a.ledger), "bytes": Path(a.ledger).stat().st_size,
                              "protection": st.get("protection")},
                      r003_history=st["r003_history"])
    else:
        budget["prior_dev_attempts"] = None
    # ---- decision
    e03 = check["buckets"] if check else {}
    right_to_wrong = sum(b["E0_to_E3"]["right_to_wrong"] for b in e03.values()) if e03 else 0
    wrong_to_right = sum(b["E0_to_E3"]["wrong_to_right"] for b in e03.values()) if e03 else 0
    unchanged = sum(b["E0_to_E3"]["unchanged"] for b in e03.values()) if e03 else 0
    synthetic_only = bool(check) and wrong_to_right == 0 and right_to_wrong == 0
    budget_ok = budget["prior_dev_attempts"] is not None and budget["official_attempts"] == 0 and budget["reserve_attempts"] == 0 and budget["extra_warmup_attempts"] == 0 and budget["smoke_attempts"] == 0
    if (not budget_ok) or right_to_wrong > 0 or synthetic_only or not check:
        decision = {"action": "HOLD", "module": None}
    else:
        decision = {"action": "PROPOSE_R005", "module": "reading-order reassembly (column-aware post-merge block ordering)"}
    status = a.status
    # ---- splits and quality
    splits = {}
    for sp, (plan, srcs, variants) in {"smoke": (12, 1, ["orig", "pad_left_10pct"]), "dev": (120, 4, None), "reserve": (120, 4, None)}.items():
        rows = [r for r in sim_rows if r["split"] == sp]
        q = qc[sp] or {}
        splits[sp] = {"planned": plan, "generated": len(rows), "families": sorted({r["source"] for r in rows}), "categories": sorted({r["category"] for r in rows}),
                      "variants": sorted({r["variant"] for r in rows}),
                      "qc": {"annotations_checked": q.get("annotations_checked"), "problem_pages": q.get("problem_pages"),
                             "same_pixels_conflicting_gt": len((q.get("cross_set") or {}).get("same_pixels_conflicting_gt", [])),
                             "near_duplicate_across_splits": len((q.get("cross_set") or {}).get("near_duplicate_across_splits", [])),
                             "duplicate_content": len((q.get("cross_set") or {}).get("duplicate_content", [])),
                             "independence": q.get("independence")},
                      "regen_identical": _j(a.runs / "regen.json") if sp == "smoke" else None}
    capture_commit = (check or {}).get("run_commit")
    # ---- third-review sections: committed seal, ledger hardening, reserve access audit, rule provenance
    sealed = S.validate(json.loads((ROOT / "config/r004/seal.json").read_text(encoding="utf8")))
    audit = _j(a.reserve_audit) if a.reserve_audit else None
    per_mod = (tests or {}).get("per_module", {})
    tests_line = "、".join(f"{m} {sum(v.values())} 项（通过 {v.get('passed', 0)}、失败 {v.get('failed', 0)}、错误 {v.get('error', 0)}、跳过 {v.get('skipped', 0)}）"
                           for m, v in per_mod.items() if m in ("test_r004_seal", "test_r004_ledger", "test_r004_capture", "test_r004_revise"))
    protection = {
        "hardening": "init 必须绑定扫描根（init_requires_scan_roots）；reserve 拒绝未 reconcile 的台账（unreconciled_ledger）、无根绑定的旧版台账（ledger_unbound）、"
                     "与磁盘封存运行不一致的台账（ledger_out_of_sync：按 run_id + 页 + trial 去重后磁盘尝试数 > 台账记录数）、根下有不可读封存运行（evidence_unreadable）；"
                     "reconcile 拒绝非绑定根（scan_roots_mismatch），重复 reconcile 幂等（首版的第二次 reconcile 会因 meta 主键冲突报错，已修）；"
                     "回放副本按 run_id 去重（b1r4 的 4 份目录副本计 12 次而非 48）",
        "real_ledger": {"sha256_before": a.ledger_sha_before, "sha256_after": (budget.get("ledger") or {}).get("sha256_read_only"),
                        "bytes": (budget.get("ledger") or {}).get("bytes"), "new_dev_attempts": budget.get("new_dev_attempts"),
                        "remaining": budget.get("remaining"), "reconciled": ((budget.get("ledger") or {}).get("protection") or {}).get("reconciled"),
                        "bound": ((budget.get("ledger") or {}).get("protection") or {}).get("bound"),
                        "modified_this_round": a.ledger_sha_before != (budget.get("ledger") or {}).get("sha256_read_only")},
        "residual": "一个新建台账若绑定到另一个空目录并 reconcile，会通过台账层检查（磁盘 0 = 台账 0）——台账只能核对它被绑定的根；"
                    "该路径只由提交内封印阻止（tests/test_r004_seal.py::LedgerResidualTests 明确断言）。因此 R004 的权威是封印而不是台账。",
        "tests": tests_line or "null",
    }
    seal_block = {
        "schema": sealed["schema"], "capture": sealed["capture"], "reason": sealed["reason"], "digest": S.digest(sealed),
        "limit_dev_attempts": sealed["limit_dev_attempts"], "consumed_dev_attempts": sealed["consumed_dev_attempts"], "remaining": sealed["remaining"],
        "ledger_independent": sealed["ledger_independent"], "sealed_by": sealed["sealed_by"], "evidence": sealed["evidence"],
        "matrix": [
            {"state": "台账丢失（删除）", "seal": "capture_sealed", "ledger": "ledger_missing（open_ledger）", "calls": "0"},
            {"state": "丢失 → 重新 init，未 reconcile", "seal": "capture_sealed", "ledger": "unreconciled_ledger", "calls": "0"},
            {"state": "丢失 → 重新 init → reconcile 扫描空目录", "seal": "capture_sealed", "ledger": "scan_roots_mismatch（reconcile 拒绝）；改绑空根的新台账会通过台账层——残余，见下", "calls": "0"},
            {"state": "丢失 → 重新 init → reconcile 扫描真实根", "seal": "capture_sealed", "ledger": "导入 12 → duplicate / exhausted", "calls": "0"},
            {"state": "切换路径到另一位置的台账", "seal": "capture_sealed", "ledger": "同上，取决于该台账的绑定与 reconcile", "calls": "0"},
            {"state": "恢复采集前的旧副本", "seal": "capture_sealed", "ledger": "ledger_out_of_sync（磁盘 12 > 台账 0）", "calls": "0"},
            {"state": "恢复旧版（无根绑定）副本", "seal": "capture_sealed", "ledger": "ledger_unbound", "calls": "0"},
            {"state": "与真实台账同样已用尽的副本", "seal": "capture_sealed", "ledger": "exhausted / duplicate", "calls": "0"},
            {"state": "未绑定任何台账路径", "seal": "capture_sealed", "ledger": "—（封印先拒绝）", "calls": "0"},
            {"state": "同一入口重复调用 ×5", "seal": "capture_sealed ×5", "ledger": "—", "calls": "0"},
            {"state": "3 个进程同时直接调用 capture.main", "seal": "capture_sealed ×3", "ledger": "—", "calls": "0（共享计数文件为空）"},
            {"state": "重复 init / 两进程竞态 init", "seal": "—", "ledger": "ledger_exists；恰一方成功；仅存在的台账 reserve → unreconciled_ledger", "calls": "0"},
            {"state": "3 进程争最后一个名额", "seal": "—", "ledger": "WON / REFUSED / REFUSED，额度不越界", "calls": "入口 = 10 + 1"},
            {"state": "崩溃恢复（预留未结清）", "seal": "—", "ledger": "重启后预留仍计费；同槽再 reserve → duplicate", "calls": "不增加"},
            {"state": "真实 CLI `python -m scripts.r004 capture …`（临时不存在的台账路径）", "seal": "REFUSED capture_sealed，退出码 2，未创建输出目录", "ledger": "未打开", "calls": "0"},
        ],
    }
    out = {
        "task": "R004", "schema": "hd.r004.results.v2", "base_sha": a.base, "measured_sha": a.measured, "status": status,
        "review_round": 3,
        "submission": {"number": a.submission, "supersedes_head": a.supersedes,
                       "kind": "engineering self-check after the second review: capture entry sealed, ledger hardened, reserve access audited; zero new model calls",
                       "scores_after_judge_change": "exploratory re-evaluation (the judge and GT changed after the first results; see versions)",
                       "reviewer_decision_quoted": a.reviewer_decision or None},
        "seal": seal_block, "ledger_protection": protection,
        "reserve_access_audit": audit,
        "rule_provenance": {
            "intro": "冻结代码已有行为 ≠ 预注册文件明确声明的规则。候选锁定版 `76a86aa` 的裁判代码在比较文字时已经做了三项表示归一化，但 `config/r004/prereg.json` 只声明了主指标与次级指标**名**，没有声明任何归一化；内联数学归一化等则是看到首结果之后新增。",
            "frozen_commit": "76a86aacda60d599a3308aab3a90577219605b71",
            "rows": [
                {"rule": "NFKC 规范化", "prereg": "否（prereg.json 无任何归一化条目）", "frozen": "是（norm() 第 1 步）", "post_hoc": "否", "evidence": "git show 76a86aa:scripts/r004/judge.py norm()"},
                {"rule": "全角 → ASCII（含 Unicode 负号 → '-'）", "prereg": "否", "frozen": "是（FULLWIDTH 平移表）", "post_hoc": "否（dbf4e2a 只在 amounts() 补齐键字段提取，不改判定）", "evidence": "同上；versions.json"},
                {"rule": "去空白", "prereg": "否", "frozen": "是（re.sub(r'\\s+', '')）", "post_hoc": "否", "evidence": "同上"},
                {"rule": "内联数学定界符 `$ … $` 删除、`X^{n}` → `Xⁿ`", "prereg": "否", "frozen": "否", "post_hoc": "是（dbf4e2a）", "evidence": "决定 4 页 6 块的判定；关闭后 10/12 → 6/12"},
                {"rule": "单位前空格删除（`%` / `°C`）", "prereg": "否", "frozen": "否（冻结版去空白已覆盖）", "post_hoc": "是（dbf4e2a；对判定无影响）", "evidence": "versions.json"},
                {"rule": "公式替身文本不按文字比较", "prereg": "否（次级指标只写 formula symbols）", "frozen": "是（formula 类跳过文字比较）", "post_hoc": "否", "evidence": "judge.py"},
                {"rule": "vision_footnote 归入 footnote", "prereg": "否", "frozen": "否（候选锁定版为 aside）", "post_hoc": "是", "evidence": "dbf4e2a"},
                {"rule": "GT 框 = 紧贴渲染框", "prereg": "否", "frozen": "否（候选锁定版用布局单元宽框，匹配 36/70）", "post_hoc": "是（d0f80ad）", "evidence": "d0f80ad"},
                {"rule": "主指标 = 整页语义全对；分桶 错→对 / 对→错 / 错→另一错 / 未变 / 未知", "prereg": "是（primary_metric）", "frozen": "是", "post_hoc": "否", "evidence": "prereg.json primary_metric"},
                {"rule": "否决条件 4 条（含 synthetic-only）", "prereg": "是（veto_conditions）", "frozen": "—", "post_hoc": "否", "evidence": "prereg.json veto_conditions"},
            ],
            "conclusion": "因此 10/12（修订裁判）与 6/12（关闭事后归一化）都是**探索性复评**；预注册文件本身不足以复算任何一个分数——它没有声明比较规则。候选锁定版 0/12 的 E1/E2 当时不可运行（NameError / TypeError），只有首审版以后才有可复算的顺序 / 文字上界。",
        },
        "budget": budget, "decision": decision,
        "decision_basis": {"check_pairs_right_to_wrong": right_to_wrong, "check_pairs_wrong_to_right": wrong_to_right, "check_pairs_unchanged": unchanged,
                           "synthetic_only_gain": synthetic_only, "budget_ok": budget_ok, "check_available": bool(check)},
        "stages": {"p1_freeze": a.p1_freeze, "candidate_lock": a.candidate_lock, "capture": capture_commit,
                   "first_review_measured": a.first_review_measured, "measured": a.measured,
                   "git_head": _git("rev-parse", "HEAD"), "code_commits_since_base": int(_git("rev-list", "--count", f"{a.base}..HEAD")),
                   "commits_after_capture": int(_git("rev-list", "--count", f"{capture_commit}..{a.measured}")) if capture_commit else None},
        "environment": {"os": platform.platform(), "python": platform.python_version(), "pillow": __import__("PIL").__version__,
                        "numpy": __import__("numpy").__version__, "font": "msyh.ttc (sha256 recorded per page)",
                        "gpu": (check or {}).get("E0") and (check.get("run_commit") and "RX 7900 XTX (LUID-selected, see capture run.json)") or None},
        "prereg": prereg, "candidate": candidate,
        "splits": splits,
        "selfmade": selfmade, "selfmade_variants": self_variants,
        "check": _slim_check(check), "historical": hist, "versions": _slim_versions(versions), "tests": tests,
        "report_tables": ["block_verdicts", "key_fields", "cost_by_class", "cache_ledger", "time_budget", "table_divergence", "judge_versions",
                          "white_border", "text_slice", "raw_differences", "timing_milestones", "traceability",
                          "seal_matrix", "reserve_access", "rule_provenance"],
        "disclosure": a.disclosure or None,
    }
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(out, ensure_ascii=False, indent=1, allow_nan=False) + "\n", encoding="utf8")
    print(json.dumps({"status": status, "decision": decision, "budget": {k: v for k, v in budget.items() if not isinstance(v, (dict, list))}}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sim", type=Path, required=True); ap.add_argument("--runs", type=Path, required=True); ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--base", required=True); ap.add_argument("--measured", required=True); ap.add_argument("--status", required=True)
    ap.add_argument("--p1-freeze", required=True); ap.add_argument("--candidate-lock", required=True)
    ap.add_argument("--supersedes", default="", help="head of the submission this one replaces")
    ap.add_argument("--first-review-measured", default="", help="measured commit of the first submission")
    ap.add_argument("--ledger", type=Path); ap.add_argument("--capture", type=Path); ap.add_argument("--historical", type=Path)
    ap.add_argument("--versions", type=Path); ap.add_argument("--selfmade-variants", type=Path); ap.add_argument("--tests", type=Path)
    ap.add_argument("--disclosure", default="")
    ap.add_argument("--submission", type=int, default=3, help="submission number (1 = first review, 2 = second, 3 = this engineering self-check)")
    ap.add_argument("--reviewer-decision", default="", help="the reviewer's decision on the previous head, quoted; not a signature")
    ap.add_argument("--reserve-audit", type=Path, help="local JSON with the reserve-access audit rows (facts from scripts, logs and metadata)")
    ap.add_argument("--ledger-sha-before", default="", help="sha256 of the real ledger taken before this round touched any code (read-only)")
    sys.exit(main(ap.parse_args()))
