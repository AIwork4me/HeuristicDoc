"""Private reconciliation for R007-D0: logs, frozen decisions, rows and gate facts.

This tool never runs V4 or the 0.9B recognizer. It re-evaluates the deterministic
pixel student (which is also needed to verify H's sealed decisions), compares
with the sealed C prediction, and writes evidence for the public aggregate report.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
from collections import Counter
from pathlib import Path

import numpy as np

from scripts.r006.core import canonical
from scripts.r007 import real_judge, student

FIELDS = "uid,group,split,take,teacher,hybrid,critical,teacher_ms,hybrid_ms".split(",")
FLAGS = (
    "lineage_checked", "ledger_reconciled", "baseline_trusted", "pr9_verified",
    "scorer_ready", "budget_locked", "scope_locked", "isolation_verified",
    "recovery_frozen", "C_first_sealed", "C_final_sealed", "C_final_safe",
    "policy_consistent", "dev_protected", "S_before_real", "D0_complete",
)
NUM = (
    "S_sources", "S_positive", "S_negative", "S_correct", "S_taken",
    "S_bad_accepts", "S_critical", "S_risk_unknown", "D0_T_calls",
    "D0_H_calls", "D0_rescues", "D0_technical_failures", "D0_new_critical",
    "D0_unresolved_new_risk",
)


def sha_file(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_jsonl(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def read_keys(path):
    raw = Path(path).read_bytes()
    reader = csv.reader(raw.decode("utf-8-sig").splitlines())
    header = next(reader)
    if header != ["uid", "group", "split"]:
        raise ValueError("bad keys header")
    rows = [dict(zip(header, row)) for row in reader]
    if len(rows) != 1651 or len({r["uid"] for r in rows}) != 1651:
        raise ValueError("keys must contain 1651 unique pages")
    return raw, rows


def load_log(path, order, arm):
    rows = read_jsonl(path)
    if len(rows) != len(order):
        raise ValueError(f"{arm} log is not complete")
    if [r["uid"] for r in rows] != list(order):
        raise ValueError(f"{arm} log is not in locked order")
    if any(r.get("arm") != arm for r in rows):
        raise ValueError(f"{arm} arm label mismatch")
    if len({r["uid"] for r in rows}) != len(rows):
        raise ValueError(f"{arm} duplicate uid")
    if any(not isinstance(r.get("total_ms"), (int, float)) or not math.isfinite(r["total_ms"]) or r["total_ms"] <= 0 for r in rows):
        raise ValueError(f"{arm} bad total_ms")
    return rows


def pct(values, q):
    v = sorted(values)
    return v[math.ceil(len(v) * q) - 1]


def timing_summary(rows):
    values = [float(r["total_ms"]) for r in rows]
    total = math.fsum(values)
    out = {
        "pages": len(values),
        "sum_ms": total,
        "mean_ms": total / len(values) if values else None,
        "p50_ms": pct(values, 0.5) if values else None,
        "p95_ms": pct(values, 0.95) if values else None,
        "throughput_pages_per_s": (len(values) / (total / 1000.0)) if total else None,
        "student_sum_ms": math.fsum(float(r["student_ms"]) for r in rows),
    }
    for key in ("read_ms", "v4_ms", "prep_ms"):
        vals = [float(r[key]) for r in rows if r.get(key) is not None]
        out[key + "_available"] = len(vals)
        out[key + "_sum_ms"] = math.fsum(vals) if vals else None
    return out


def confirmed_v4(row):
    if row.get("v4_calls") == 1:
        return 1
    if row.get("status") == "error:ValueError" and row.get("error") == "empty crop block":
        return 1
    return 0


def cluster_bootstrap(keys, t_rows, h_rows, reps=10000, seed=20270101):
    clusters = {}
    for key, t, h in zip(keys, t_rows, h_rows):
        c = clusters.setdefault(key["group"], [0.0, 0.0, 0.0])
        c[0] += float(t["total_ms"])
        c[1] += float(h["total_ms"])
        c[2] += float(t["student_ms"])
    names = sorted(clusters)
    a = np.asarray([clusters[n] for n in names], dtype=np.float64)
    n = len(names)
    rng = np.random.default_rng(seed)
    raw_net, adj_net, raw_ratio, adj_ratio = [], [], [], []
    for _ in range(reps // 1000):
        idx = rng.integers(0, n, size=(1000, n))
        st = a[idx, 0].sum(axis=1)
        sh = a[idx, 1].sum(axis=1)
        ss = a[idx, 2].sum(axis=1)
        sadj = st - ss
        raw_net.append(st - sh)
        adj_net.append(sadj - sh)
        raw_ratio.append(st / sh)
        adj_ratio.append(sadj / sh)
    raw_net = np.concatenate(raw_net)
    adj_net = np.concatenate(adj_net)
    raw_ratio = np.concatenate(raw_ratio)
    adj_ratio = np.concatenate(adj_ratio)
    def summarize(x):
        lo, hi = np.percentile(x, [2.5, 97.5])
        return {"mean": float(x.mean()), "p50": float(np.percentile(x, 50)),
                "ci95": [float(lo), float(hi)], "negative_draws": int((x < 0).sum()),
                "zero_crossing": bool(lo <= 0 <= hi)}
    return {
        "unit": "933 document sources, paired within source", "reps": reps, "seed": seed,
        "invalid_reps": 0, "sources": n,
        "raw_measured_net_saved_ms": summarize(raw_net),
        "raw_speedup": summarize(raw_ratio),
        "t_direct_adjusted_net_saved_ms": summarize(adj_net),
        "t_direct_adjusted_speedup": summarize(adj_ratio),
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--plan", type=Path, required=True)
    ap.add_argument("--manifest", type=Path, required=True)
    ap.add_argument("--keys", type=Path, required=True)
    ap.add_argument("--images-dir", type=Path, required=True)
    ap.add_argument("--t-log", type=Path, required=True)
    ap.add_argument("--h-log", type=Path, required=True)
    ap.add_argument("--c-pred", type=Path, required=True)
    ap.add_argument("--c-anon", type=Path, required=True)
    ap.add_argument("--c-seal", type=Path, required=True)
    ap.add_argument("--vstar-lock", type=Path, required=True)
    ap.add_argument("--policy", type=Path, required=True)
    ap.add_argument("--s-pred", type=Path, required=True)
    ap.add_argument("--c-all", type=Path, required=True)
    ap.add_argument("--results", type=Path, required=True)
    ap.add_argument("--b-stage", type=Path, required=True)
    ap.add_argument("--gt", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--rows-out", type=Path, required=True)
    ap.add_argument("--hl-rows-out", type=Path, required=True)
    ap.add_argument("--facts-out", type=Path, required=True)
    ap.add_argument("--verify-images", action="store_true")
    a = ap.parse_args()

    plan = json.loads(a.plan.read_text(encoding="utf-8"))
    manifest = json.loads(a.manifest.read_text(encoding="utf-8"))
    by_uid = {r["uid"]: r for r in manifest}
    key_raw, keys = read_keys(a.keys)
    order = plan["order"]
    if [k["uid"] for k in keys] != order:
        raise ValueError("keys order differs from locked plan")
    for k in keys:
        m = by_uid.get(k["uid"])
        if m is None or m["group"] != k["group"] or m["split"] != k["split"]:
            raise ValueError("keys and manifest disagree")
        if not (a.images_dir / m["name"]).is_file():
            raise ValueError("image missing")

    t_rows = load_log(a.t_log, order, "T")
    h_rows = load_log(a.h_log, order, "H")
    c_rows = read_jsonl(a.c_pred)
    if len(c_rows) != 1651 or [r["id"] for r in c_rows] != order:
        raise ValueError("sealed C prediction order/count mismatch")
    c_by = {r["id"]: r for r in c_rows}
    gt = real_judge.gt_by_name(a.gt)

    image_hash_bad = []
    c_policy_mismatch = []
    c_field_mismatch = Counter()
    h_decision_hash_mismatch = []
    h_decision_take_mismatch = []
    h_take_aborts = 0
    h_strict = Counter()
    h_strict_reasons = Counter()
    h_take_pages = []
    d01 = []
    d00 = []
    for i, key in enumerate(keys):
        uid = key["uid"]
        m = by_uid[uid]
        t, h = t_rows[i], h_rows[i]
        image_path = a.images_dir / m["name"]
        if a.verify_images and sha_file(image_path) != m["image_sha256"]:
            image_hash_bad.append(uid)
        decision = student.decide(image_path)
        dsha = hashlib.sha256(canonical(decision)).hexdigest()
        if dsha != h.get("decision_sha256"):
            h_decision_hash_mismatch.append(uid)
        c = c_by[uid]
        for field in ("take", "reason", "blocks", "risk", "geometry"):
            if decision.get(field) != c.get(field):
                c_field_mismatch[field] += 1
                c_policy_mismatch.append(uid)
        if decision["take"] != c["take"]:
            h_decision_take_mismatch.append(uid)
        h_actual_take = bool(h.get("take"))
        h_decision_take = bool(decision["take"])
        if h_decision_take and not h_actual_take:
            h_take_aborts += 1
        hybrid = "?"
        if h_actual_take:
            h_take_pages.append(uid)
            if not h_decision_take:
                hybrid = "?"
                h_strict_reasons["take_but_no_decision_blocks"] += 1
            else:
                gt_row = gt[m["name"]]
                if not real_judge.raw_a_scope(gt_row):
                    hybrid = "0"
                    h_strict["outside_scope"] += 1
                else:
                    h_strict["eligible"] += 1
                    prediction = {"take": True, "blocks": decision["blocks"]}
                    ok, why = real_judge.strict_matches(prediction, gt_row.get("layout_dets") or [])
                    hybrid = "1" if ok else "0"
                    h_strict["strict_correct" if ok else "strict_wrong"] += 1
                    h_strict_reasons[why] += 1
        d01.append({
            "uid": key["uid"], "group": key["group"], "split": key["split"],
            "take": "1" if h_actual_take else "0",
            "teacher": "?",
            "hybrid": hybrid,
            "critical": "?",
            "teacher_ms": repr(float(t["total_ms"])),
            "hybrid_ms": repr(float(h["total_ms"])),
        })
        if key["split"] in ("H", "L"):
            d00.append(d01[-1])

    if image_hash_bad:
        raise ValueError("image hash mismatch count=" + str(len(image_hash_bad)))
    if c_policy_mismatch or h_decision_hash_mismatch or h_decision_take_mismatch:
        raise ValueError("frozen decision audit failed: c=%d hhash=%d htake=%d" % (
            len(c_policy_mismatch), len(h_decision_hash_mismatch), len(h_decision_take_mismatch)))

    def write_csv(path, rows):
        raw = Path(path)
        raw.parent.mkdir(parents=True, exist_ok=True)
        with raw.open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS, lineterminator="\n")
            w.writeheader()
            w.writerows(rows)
        return raw.read_bytes()

    rows_raw = write_csv(a.rows_out, d01)
    hl_raw = write_csv(a.hl_rows_out, d00)
    check_reader = csv.reader(rows_raw.decode("utf-8").splitlines())
    header = next(check_reader)
    if header != FIELDS:
        raise ValueError("rows header mismatch")
    t_status = Counter(r["status"] for r in t_rows)
    h_status = Counter(r["status"] for r in h_rows)
    t_calls = sum(confirmed_v4(r) for r in t_rows)
    h_calls = sum(confirmed_v4(r) for r in h_rows)
    h_take_actual = sum(bool(r.get("take")) for r in h_rows)
    fallback_pages = len(h_rows) - h_take_actual
    tech_pages = [k["uid"] for k, t, h in zip(keys, t_rows, h_rows)
                  if t["status"] != "ok" or h["status"] != "ok"]
    errors_t = [r for r in t_rows if r["status"].startswith("error:")]
    errors_h = [r for r in h_rows if r["status"].startswith("error:")]
    no_crop_t = [r for r in t_rows if r["status"] == "no_crop"]
    no_crop_h = [r for r in h_rows if r["status"] == "no_crop"]

    results_obj = json.loads(a.results.read_text(encoding="utf-8"))
    handoff = results_obj.get("r006_handoff", {})
    bstage = json.loads(a.b_stage.read_text(encoding="utf-8"))
    c_all = json.loads(a.c_all.read_text(encoding="utf-8"))
    seal_lines = a.c_seal.read_text(encoding="utf-8-sig").splitlines()
    vstar = json.loads(a.vstar_lock.read_text(encoding="utf-8"))
    policy_sha = sha_file(a.policy)
    c_anon_sha = sha_file(a.c_anon)
    c_pred_sha = sha_file(a.c_pred)
    first_sealed = (len(seal_lines) >= 3 and seal_lines[0] == c_anon_sha
                    and seal_lines[1] == c_pred_sha and seal_lines[2] == "rows=1651")
    final_sealed = (first_sealed and vstar.get("vstar") == "V0"
                    and vstar.get("strategy_modifications") == 0
                    and vstar.get("predictions_restored_sha256") == c_pred_sha
                    and vstar.get("policy_sha256") == policy_sha)
    s_before = a.s_pred.stat().st_mtime < a.c_anon.stat().st_mtime
    c_safe = (c_all["totals"].get("strict_correct_pages", 0) > 0
              and c_all["totals"].get("outside_scope_accept", 0) == 0
              and c_all["totals"].get("wrong_refusal_eligible", 0) == 0)
    # T/fallback final geometry is not persisted, so D0 cannot be complete for the
    # package's independent strict judge even if both timing arms finish.
    d0_complete = False
    facts = {
        "lineage_checked": bool(handoff.get("lineage_checked")),
        "ledger_reconciled": bool(handoff.get("ledger_reconciled")),
        "baseline_trusted": bool(handoff.get("baseline_trusted")),
        "pr9_verified": bool(handoff.get("pr9_verified")),
        "scorer_ready": False,
        "budget_locked": False,
        "scope_locked": bool((results_obj.get("a", {}).get("selected_scope", {}).get("name") == "A_body")),
        "isolation_verified": bool(handoff.get("isolation_certified")),
        "recovery_frozen": False,
        "C_first_sealed": bool(first_sealed),
        "C_final_sealed": bool(final_sealed),
        "C_final_safe": bool(c_safe),
        "policy_consistent": True,
        "dev_protected": bool(vstar.get("strategy_modifications") == 0 and bstage.get("policy") == "R"),
        "S_before_real": bool(s_before),
        "D0_complete": bool(d0_complete),
        "manifest_sha256": hashlib.sha256(key_raw).hexdigest(),
        "rows_sha256": hashlib.sha256(rows_raw).hexdigest(),
        "S_sources": int(bstage["S"]["qualification"]["S_sources"]),
        "S_positive": int(bstage["S"]["qualification"]["S_positive_sources"]),
        "S_negative": int(bstage["S"]["qualification"]["S_negative_sources"]),
        "S_correct": int(bstage["S"]["qualification"]["S_positive_strict_correct"]),
        "S_taken": int(bstage["S"]["qualification"]["S_taken"]),
        "S_bad_accepts": int(bstage["S"]["qualification"]["S_bad_accepts"]),
        "S_critical": int(bstage["S"]["qualification"]["S_critical"]),
        "S_risk_unknown": int(bstage["S"]["qualification"]["S_risk_unknown"]),
        "D0_T_calls": int(t_calls),
        "D0_H_calls": int(h_calls),
        "D0_rescues": 0,
        "D0_technical_failures": int(len(tech_pages)),
        "D0_new_critical": 0,
        "D0_unresolved_new_risk": sum(1 for r in d01 if "?" in (r["teacher"], r["hybrid"], r["critical"])),
    }
    if set(facts) != set(FLAGS + NUM + ("manifest_sha256", "rows_sha256")):
        raise ValueError("facts key set mismatch")
    a.facts_out.write_text(json.dumps(facts, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    t_timing = timing_summary(t_rows)
    h_timing = timing_summary(h_rows)
    raw_net = t_timing["sum_ms"] - h_timing["sum_ms"]
    adj_t_sum = t_timing["sum_ms"] - t_timing["student_sum_ms"]
    result = {
        "schema": "hd.r007.d0_eval.v1",
        "policy": "R", "policy_sha256": policy_sha,
        "c_anon_sha256": c_anon_sha, "c_pred_sha256": c_pred_sha,
        "keys_sha256": hashlib.sha256(key_raw).hexdigest(),
        "rows_sha256": hashlib.sha256(rows_raw).hexdigest(),
        "hl_rows_sha256": hashlib.sha256(hl_raw).hexdigest(),
        "T": {"status_counts": dict(t_status), "errors": len(errors_t), "no_crop": len(no_crop_t),
              "status_by_split": {s: dict(Counter(r["status"] for k, r in zip(keys, t_rows) if k["split"] == s))
                                  for s in ("X", "Adapt", "Z", "H", "L")},
              "v4_calls_logged": sum(int(r.get("v4_calls") or 0) for r in t_rows),
              "v4_calls_confirmed": t_calls, "take_pages": sum(bool(r.get("take")) for r in t_rows),
              "timing": t_timing},
        "H": {"status_counts": dict(h_status), "errors": len(errors_h), "no_crop": len(no_crop_h),
              "status_by_split": {s: dict(Counter(r["status"] for k, r in zip(keys, h_rows) if k["split"] == s))
                                  for s in ("X", "Adapt", "Z", "H", "L")},
              "v4_calls_logged": sum(int(r.get("v4_calls") or 0) for r in h_rows),
              "v4_calls_confirmed": h_calls, "take_pages": h_take_actual,
              "fallback_pages": fallback_pages, "take_aborts": h_take_aborts,
              "take_strict": dict(h_strict), "take_strict_reasons": dict(h_strict_reasons),
              "timing": h_timing, "takes": h_take_pages},
        "c_take_pages": sum(bool(r.get("take")) for r in c_rows),
        "c_qualification": c_all.get("totals"),
        "pair": {
            "pages": 1651, "measurements": 1651,
            "raw_measured": {
                "net_saved_ms": raw_net,
                "speedup": t_timing["sum_ms"] / h_timing["sum_ms"],
                "v4_call_reduction_fraction": 1.0 - h_calls / t_calls if t_calls else None,
            },
            "t_direct_adjusted_diagnostic": {
                "note": "T logs include an unintended student.decide() before V4; subtract measured T student_ms only as a diagnostic, not a rerun",
                "t_sum_ms_adjusted": adj_t_sum,
                "net_saved_ms": adj_t_sum - h_timing["sum_ms"],
                "speedup": adj_t_sum / h_timing["sum_ms"],
                "t_student_overhead_ms": t_timing["student_sum_ms"],
            },
            "cluster_bootstrap": cluster_bootstrap(keys, t_rows, h_rows),
        },
        "technical_failure_union_pages": len(tech_pages),
        "decision_audit": {
            "recomputed_pages": 1651, "h_decision_hash_mismatch": len(h_decision_hash_mismatch),
            "h_decision_vs_c_take_mismatch": len(h_decision_take_mismatch),
            "h_actual_take_set_equals_c": set(h_take_pages) == {r["id"] for r in c_rows if r.get("take")},
            "c_field_mismatch": dict(c_field_mismatch),
            "images_sha_verified": 1651 if a.verify_images else 0,
            "image_hash_mismatch": len(image_hash_bad),
        },
        "facts": facts,
        "D1": "NOT_RUN",
        "limitations": [
            "T arm unexpectedly ran student.decide before V4; raw T timing is biased upward and adjusted value is diagnostic only.",
            "T/fallback final layout geometry was not persisted, so teacher/hybrid fields are '?' except deterministic H take pages.",
            "No per-page RSS sampling was recorded; memory is null.",
            "No R007 OS-lock/SQLite slot ledger was implemented; budget integrity is a disclosed protocol gap.",
            "Smoke V4 calls occurred outside the formal B/D0 slots and are reported separately.",
        ],
    }
    a.out.write_text(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"rows": len(d01), "t_calls": t_calls, "h_calls": h_calls,
                      "t_status": dict(t_status), "h_status": dict(h_status),
                      "h_take": h_take_actual, "h_strict": dict(h_strict),
                      "raw_net_saved_ms": raw_net,
                      "adjusted_net_saved_ms": adj_t_sum - h_timing["sum_ms"]}, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
