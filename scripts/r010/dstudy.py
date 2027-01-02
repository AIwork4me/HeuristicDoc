"""R010-D offline counterfactual evaluation, worker isolation and cost metrics."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import random
import shutil
import subprocess
import sys
import tempfile
import time

from heuristicdoc.simulator import assembler, realdata
from heuristicdoc.simulator.generate import load_manifest
from heuristicdoc.simulator.render import source_code_sha
from heuristicdoc.simulator.schema import sha256_bytes, sha256_json

ROOT = Path(__file__).resolve().parents[2]
QUALITY = assembler.QUALITY
REPO = "AIwork4me/HeuristicDoc"


def _json(path):
    return json.loads(Path(path).read_text("utf-8-sig"))


def _write(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
                    encoding="utf-8", newline="\n")


def _int_jsonl(path):
    return [json.loads(x) for x in Path(path).read_text("utf-8-sig").splitlines() if x.strip()]


def _state(state_dir=None):
    return Path(state_dir or realdata.DEFAULT_R010_STATE)


def _r009_state():
    return Path(realdata.DEFAULT_R009_STATE)


def _text_ok(value):
    if type(value) is not str or not value.strip() or "\x00" in value or "\ufffd" in value:
        return False
    try:
        value.encode("utf-8")
    except UnicodeError:
        return False
    return True


def load_private_group(state_dir, split):
    state = _state(state_dir)
    r9 = _r009_state()
    split_manifest = _json(state / "data" / "real_split_manifest.json")
    rows = [r for r in split_manifest["rows"] if r["split"] == split]
    work = {r["slot"]: r for r in _int_jsonl(r9 / "index" / "c5_work.jsonl")}
    refs = {r["slot"]: r for r in _int_jsonl(r9 / "index" / "c5_reference_private.jsonl")}
    teacher = {r["slot"]: r for r in _int_jsonl(r9 / "index" / "c5_teacher_private.jsonl")}
    preds = {r["slot"]: r for r in _int_jsonl(r9 / "predict_v0.jsonl")}
    # Strict R008 clock attribution for Z+Adapt only (W_i in ms).
    from scripts.r009.audit import economics as r9econ
    credits, clock_summary = r9econ.strict_weights(realdata.DEFAULT_R008_PRIVATE)
    W = {}
    for row in rows:
        original = work[row["slot"]]["original_slot"]
        W[row["slot"]] = credits.get((row["page"], original), 0) / 1e6
        row["refs"] = refs[row["slot"]]
    return {"state": state, "r009": r9, "rows": rows, "work": work, "refs": refs,
            "teacher": teacher, "preds": preds, "W": W,
            "clock_summary": clock_summary}


def _make_worker_input(group, out_dir: Path, split: str, policy_version: str):
    out_dir = Path(out_dir)
    image_dir = out_dir / "images"
    image_dir.mkdir(parents=True, exist_ok=True)
    manifest = []
    token_map = {}
    rows = sorted(group["rows"], key=lambda r: r["slot"])
    for i, row in enumerate(rows, 1):
        token = f"t{i:07d}"
        image_file = f"{i:07d}.png"
        src = group["r009"] / "index" / "crops" / row["image"]
        shutil.copyfile(src, image_dir / image_file)
        manifest.append({
            "token": token, "width": int(row["width"]), "height": int(row["height"]),
            "coarse_class": "body", "scheduled": True, "image_file": image_file,
        })
        token_map[token] = row["slot"]
    manifest_path = out_dir / "manifest.jsonl"
    manifest_path.write_text(
        "\n".join(json.dumps(x, sort_keys=True) for x in manifest) + "\n",
        encoding="utf-8", newline="\n")
    _write(out_dir / "token_map.json", {
        "schema": "hd.r010.opaque_token_map.v1", "private": True,
        "split": split, "policy_version": policy_version, "token_to_slot": token_map,
    })
    return manifest_path, token_map


def _worker_env():
    env = os.environ.copy()
    for key in ("R010_STATE", "R010_R009_STATE", "R010_R008_PRIVATE", "R009_STATE"):
        env.pop(key, None)
    env["PYTHONPATH"] = str(ROOT)
    env["PYTHONHASHSEED"] = "0"
    env["OMP_NUM_THREADS"] = "1"
    env["OPENBLAS_NUM_THREADS"] = "1"
    env["MKL_NUM_THREADS"] = "1"
    env["NUMEXPR_NUM_THREADS"] = "1"
    env["GH_PROMPT_DISABLED"] = "1"
    return env


def run_worker(group, *, split, policy_version, out_root, repeat=1, warmup=0,
               tag="decisions"):
    out_root = Path(out_root)
    if out_root.exists():
        shutil.rmtree(out_root)
    out_root.mkdir(parents=True, exist_ok=True)
    manifest_path, token_map = _make_worker_input(group, out_root, split, policy_version)
    decisions = out_root / f"{tag}.decisions.jsonl"
    summary = out_root / f"{tag}.summary.json"
    cmd = [sys.executable, "-B", "-X", "utf8", "-m", "scripts.r010.worker",
           "--input", str(manifest_path), "--decisions", str(decisions),
           "--summary", str(summary), "--policy", policy_version,
           "--repeat", str(repeat), "--warmup", str(warmup)]
    start = time.perf_counter_ns()
    proc = subprocess.run(cmd, cwd=out_root / "images", env=_worker_env(), capture_output=True,
                          text=True, timeout=1800)
    outer_ms = (time.perf_counter_ns() - start) / 1e6
    if proc.returncode != 0:
        _write(out_root / f"{tag}.failure.json", {
            "schema": "hd.r010.policy_worker_failure.v1", "returncode": proc.returncode,
            "stderr": proc.stderr[-3000:], "stdout": proc.stdout[-1000:],
            "command": ["python", "-B", "-X", "utf8", "-m", "scripts.r010.worker"],
            "outer_wall_ms": outer_ms,
        })
        raise RuntimeError("policy worker failed; inspect failure record: " + proc.stderr[-500:])
    summary_obj = _json(summary)
    summary_obj["outer_wall_ms"] = outer_ms
    _write(summary, summary_obj)
    decision_rows = _int_jsonl(decisions)
    by_token = {d["token"]: d for d in decision_rows}
    if set(by_token) != set(token_map):
        raise RuntimeError("worker decision token mismatch")
    return {
        "token_map": token_map, "decisions_by_slot": {token_map[t]: d for t, d in by_token.items()},
        "worker_summary": summary_obj, "input_manifest_sha256": sha256_bytes(manifest_path.read_bytes()),
        "worker_stdout": proc.stdout[-1000:], "worker_stderr": proc.stderr[-1000:],
        "paths": {"decisions": str(decisions), "summary": str(summary),
                  "token_map": str(out_root / "token_map.json")},
    }


def _arms_for_group(group, decisions, pass_all=None):
    qrows = [r for r in group["rows"] if r["refs"].get("reference_state") == "accept"]
    manifest = [{"slot": r["slot"], "page": r["page"], "source": r["source"]} for r in qrows]
    refs = [{"slot": r["slot"], "page": r["page"], "source": r["source"],
             "gt": r["refs"]["gt"]} for r in qrows]
    arms = {"T": [], "R": [], "M": [], "RM": []}
    for r in qrows:
        slot = r["slot"]
        t = group["teacher"][slot]
        t_text = t.get("text") if t["state"] == "accept" and _text_ok(t.get("text")) else None
        arms["T"].append({"slot": slot, "page": r["page"], "source": r["source"],
                          "state": "accept" if t_text else "error",
                          "producer": "T" if t_text else None, "text": t_text})
        arms["R"].append({"slot": slot, "page": r["page"], "source": r["source"],
                          "state": "abstain", "producer": None, "text": None})
        arms["M"].append({"slot": slot, "page": r["page"], "source": r["source"],
                          "state": "abstain", "producer": None, "text": None})
        p = group["preds"][slot]["arms"]["RM"]
        passed = True if pass_all else bool(decisions.get(slot, {}).get("pass_or_reject"))
        if passed and p["state"] == "accept" and _text_ok(p.get("text")):
            arms["RM"].append({"slot": slot, "page": r["page"], "source": r["source"],
                               "state": "accept", "producer": "RM", "text": p["text"]})
        else:
            arms["RM"].append({"slot": slot, "page": r["page"], "source": r["source"],
                               "state": "abstain", "producer": None, "text": None})
    report = QUALITY.score(manifest, refs, arms, strata={r["source"]: r["group"] for r in qrows},
                           draws=1)
    return qrows, report


def _metrics_for(group, decisions, pass_all=None):
    qrows, report = _arms_for_group(group, decisions, pass_all)
    qset = {r["slot"] for r in qrows}
    all_slots = [r["slot"] for r in group["rows"]]
    n = len(all_slots)
    passes = {s: (True if pass_all else bool(decisions.get(s, {}).get("pass_or_reject"))) for s in all_slots}
    rm_accept = {s: group["preds"][s]["arms"]["RM"]["state"] == "accept"
                 and _text_ok(group["preds"][s]["arms"]["RM"].get("text")) for s in all_slots}
    a = sum(passes[s] and rm_accept[s] for s in all_slots)
    aq = sum(passes[s] and rm_accept[s] for s in all_slots if s in qset)
    q_rm = report["arms"]["RM"]
    t_rep = report["arms"]["T"]
    c = {s: sum(float(d.get("run_ms") or 0) for d in group["preds"][s].get("decoded", []))
         for s in all_slots}
    w = {s: float(group["W"].get(s, 0.0)) for s in all_slots}
    a_i = {s: bool(rm_accept[s]) for s in all_slots}
    g_i = passes
    qct = q_rm["counts"]
    original_u = set()
    original_fixed = set()
    original_wrong_accept = set()
    for q in qrows:
        slot = q["slot"]
        gt = QUALITY.canonical(q["refs"]["gt"])
        t = group["teacher"][slot]
        t_text = t.get("text") if t["state"] == "accept" and _text_ok(t.get("text")) else ""
        p = group["preds"][slot]["arms"]["RM"]
        rm_text = p.get("text") if p["state"] == "accept" and _text_ok(p.get("text")) else ""
        t_ok = bool(t_text) and QUALITY.canonical(t_text) == gt
        if rm_text and QUALITY.canonical(rm_text) == gt:
            original_u.add(slot)
        if bool(t_text) and not t_ok and rm_text and QUALITY.canonical(rm_text) == gt:
            original_fixed.add(slot)
        if rm_text and QUALITY.canonical(rm_text) != gt:
            original_wrong_accept.add(slot)
    rejected = {s for s in all_slots if not passes[s]}
    invalid_reject_slots = {s for s in rejected if not a_i[s]}
    invalid_cost_total = sum(c[s] for s in all_slots if not a_i[s])
    invalid_cost_avoided = sum(c[s] for s in rejected if not a_i[s])
    model_input_slots = {s for s in all_slots if c[s] > 0}
    u_ret = len(original_u & {s for s in all_slots if passes[s]})
    fixed_ret = len(original_fixed & {s for s in all_slots if passes[s]})
    wrong_intercept = len(original_wrong_accept & rejected)
    cost = {}
    for pct in (.5, .75, 1.0):
        original_margin = pct * sum(w[s] for s in all_slots if a_i[s]) - sum(c.values())
        new_margin = (pct * sum(w[s] for s in all_slots if g_i[s] and a_i[s])
                      - sum(c[s] for s in all_slots if g_i[s]))
        incremental = new_margin - original_margin
        identity = sum(c[s] - pct * (w[s] if a_i[s] else 0.0) for s in rejected)
        cost[str(int(pct * 100))] = {
            "original_partial_margin_ms": original_margin,
            "new_partial_margin_ms": new_margin,
            "incremental_ms": incremental,
            "rejected_identity_before_G_ms": identity,
            "relative_to_T_partial_margin_ms": new_margin,
        }
    return {
        "N": n, "Q": len(qrows), "A": a, "A_q": aq,
        "U": q_rm["counts"]["correct"], "U_over_Q": q_rm["counts"]["correct"] / len(qrows) if qrows else None,
        "U_over_A_q": q_rm["counts"]["correct"] / aq if aq else None,
        "U_over_N": q_rm["counts"]["correct"] / n if n else None,
        "T_correct": t_rep["counts"]["correct"],
        "accepted_T_correct": qct["accepted_t_correct"],
        "lost": qct["lost"], "fixed": qct["fixed"],
        "recovered_failure": qct["recovered_failure"], "critical_lost": qct["critical_lost"],
        "EM": q_rm["replay_em"], "CER": q_rm["replay_cer"],
        "fallback": q_rm["fallback"], "unknown_unbound_accepts": a - aq,
        "retained_U": u_ret, "original_U": len(original_u),
        "retained_U_rate": u_ret / len(original_u) if original_u else None,
        "retained_fixed": fixed_ret, "original_fixed": len(original_fixed),
        "retained_fixed_rate": fixed_ret / len(original_fixed) if original_fixed else None,
        "wrong_accepts_q": len(original_wrong_accept), "wrong_accept_intercepted_q": wrong_intercept,
        "wrong_accept_interception_rate": wrong_intercept / len(original_wrong_accept) if original_wrong_accept else None,
        "early_reject_rate": len(rejected) / n if n else None,
        "model_input_slots": len(model_input_slots),
        "model_inputs_avoided": len(rejected & model_input_slots),
        "model_input_avoidance_rate": len(rejected & model_input_slots) / len(model_input_slots) if model_input_slots else None,
        "invalid_cost_avoided_ms": invalid_cost_avoided,
        "invalid_cost_total_ms": invalid_cost_total,
        "invalid_cost_avoidance_rate": invalid_cost_avoided / invalid_cost_total if invalid_cost_total else None,
        "misreject_loss_ms": {str(int(p * 100)): p * sum(w[s] for s in rejected if a_i[s])
                               for p in (.5, .75, 1.0)},
        "source_contribution": {
            "sources_total": len({r["source"] for r in group["rows"]}),
            "sources_with_rejections": len({r["source"] for r in group["rows"] if r["slot"] in rejected}),
            "max_source_rejected_share": max(
                (sum(1 for r in group["rows"] if r["source"] == s and r["slot"] in rejected)
                 / max(1, len(rejected))
                 for s in {r["source"] for r in group["rows"]}), default=None),
        },
        "cost": cost,
        "G_ms": None,
    }


def evaluate_policy(group, decisions, *, policy_version, G_ms=0.0, label=""):
    metrics = _metrics_for(group, decisions)
    for key in ("50", "75", "100"):
        m = metrics["cost"][key]
        m["G_ms"] = G_ms
        m["new_partial_margin_ms"] = (m["new_partial_margin_ms"] - G_ms)
        m["incremental_ms"] = m["incremental_ms"] - G_ms
        m["identity_after_G_ms"] = m["rejected_identity_before_G_ms"] - G_ms
        m["relative_to_T_partial_margin_ms"] = m["new_partial_margin_ms"]
        # The identity is the exact same value, kept as a named field.
        m["identity_ok"] = abs(m["incremental_ms"] - m["identity_after_G_ms"]) < 1e-6
    return {"schema": "hd.r010.policy_metrics.v1", "policy_version": policy_version,
            "label": label, "metrics": metrics}


def baseline_metrics(group, *, split):
    all_pass = {r["slot"]: {"pass_or_reject": True} for r in group["rows"]}
    p0 = evaluate_policy(group, all_pass, policy_version="P0-ALWAYS-PASS", G_ms=0.0, label="P0 Always Pass")
    allreject = evaluate_policy(group, {r["slot"]: {"pass_or_reject": False} for r in group["rows"]},
                               policy_version="P-ALL-REJECT", G_ms=0.0, label="P-AllReject")
    return {"P0": p0, "P-AllReject": allreject}


def random_filter(group, pass_count, *, draws=1000, seed=20270106):
    """Same coverage random filter distribution; never select the best draw."""
    all_slots = [r["slot"] for r in group["rows"]]
    qrows = [r for r in group["rows"] if r["refs"].get("reference_state") == "accept"]
    qset = {r["slot"] for r in qrows}
    original_u = set()
    original_fixed = set()
    for q in qrows:
        slot = q["slot"]
        gt = QUALITY.canonical(q["refs"]["gt"])
        t = group["teacher"][slot]
        t_text = t.get("text") if t["state"] == "accept" and _text_ok(t.get("text")) else ""
        p = group["preds"][slot]["arms"]["RM"]
        rm_text = p.get("text") if p["state"] == "accept" and _text_ok(p.get("text")) else ""
        if rm_text and QUALITY.canonical(rm_text) == gt:
            original_u.add(slot)
        if bool(t_text) and QUALITY.canonical(t_text) != gt and rm_text and QUALITY.canonical(rm_text) == gt:
            original_fixed.add(slot)
    # Cost/quality summaries for each draw, using the same fixed Q denominator.
    c = {s: sum(float(d.get("run_ms") or 0) for d in group["preds"][s].get("decoded", []))
         for s in all_slots}
    w = {s: float(group["W"].get(s, 0.0)) for s in all_slots}
    a_i = {s: group["preds"][s]["arms"]["RM"]["state"] == "accept"
           and _text_ok(group["preds"][s]["arms"]["RM"].get("text")) for s in all_slots}
    orig_rej = {s for s in all_slots if not a_i[s]}
    draw_rows = []
    rng = random.Random(seed)
    for _ in range(draws):
        passed = set(rng.sample(all_slots, min(pass_count, len(all_slots))))
        # Quality on Q (simple direct projection with fixed fallback).
        correct = lost = fixed = critical_lost = 0
        for q in qrows:
            slot = q["slot"]
            gt = QUALITY.canonical(q["refs"]["gt"])
            t = group["teacher"][slot]
            t_text = t.get("text") if t["state"] == "accept" and _text_ok(t.get("text")) else ""
            p = group["preds"][slot]["arms"]["RM"]
            rm_text = p.get("text") if p["state"] == "accept" and _text_ok(p.get("text")) else ""
            final = rm_text if (slot in passed and rm_text) else t_text
            t_ok = bool(t_text) and QUALITY.canonical(t_text) == gt
            final_ok = bool(final) and QUALITY.canonical(final) == gt
            correct += int(final_ok)
            lost += int(t_ok and not final_ok)
            fixed += int(bool(t_text) and not t_ok and final_ok)
            tcrit = bool(t_text) and QUALITY.critical(QUALITY.canonical(t_text)) == QUALITY.critical(gt)
            fcrit = bool(final) and QUALITY.critical(QUALITY.canonical(final)) == QUALITY.critical(gt)
            critical_lost += int(tcrit and not fcrit)
        rejected = set(all_slots) - passed
        cost_avoid = sum(c[s] for s in rejected & orig_rej)
        margin = (.75 * sum(w[s] for s in passed if a_i[s])
                  - sum(c[s] for s in passed) - 0.0)
        orig_margin = (.75 * sum(w[s] for s in all_slots if a_i[s]) - sum(c.values()))
        draw_rows.append({
            "U_retained": len(original_u & passed),
            "fixed_retained": len(original_fixed & passed),
            "correct_q": correct, "lost": lost, "fixed": fixed, "critical_lost": critical_lost,
            "cost_avoided_ms": cost_avoid,
            "incremental75_ms": margin - orig_margin,
        })
    def dist(key):
        vals = sorted(float(r[key]) for r in draw_rows)
        def q(p):
            pos = (len(vals) - 1) * p
            lo, hi = int(pos), min(len(vals) - 1, int(pos) + 1)
            return vals[lo] + (vals[hi] - vals[lo]) * (pos - lo)
        return {"n": len(vals), "min": vals[0], "p05": q(.05), "p50": q(.50),
                "p95": q(.95), "max": vals[-1], "mean": sum(vals) / len(vals)}
    return {"schema": "hd.r010.random_filter.v1", "seed": seed, "draws": draws,
            "pass_count": pass_count, "distribution": {k: dist(k) for k in draw_rows[0]}}


def decisions_from_worker_dir(out_root, tag):
    """Load an already-sealed opaque decision file and map tokens to slots."""
    out_root = Path(out_root)
    token_map = _json(out_root / "token_map.json")["token_to_slot"]
    rows = _int_jsonl(out_root / f"{tag}.decisions.jsonl")
    mapping = {token_map[row["token"]]: row for row in rows}
    if set(mapping) != set(token_map.values()):
        raise ValueError("worker decision/token mapping mismatch")
    return mapping


def _bootstrap_indicators(group, decisions, *, G_ms):
    """Slot-level numerator/denominator indicators for source-cluster CIs."""
    by_source = {}
    q_rows = [r for r in group["rows"] if r["refs"].get("reference_state") == "accept"]
    q_slots = {r["slot"] for r in q_rows}
    for row in group["rows"]:
        slot = row["slot"]
        d = decisions[slot]
        p = group["preds"][slot]["arms"]["RM"]
        passed = bool(d.get("pass_or_reject"))
        rm_accept = p["state"] == "accept" and _text_ok(p.get("text"))
        rm_text = p["text"] if rm_accept else ""
        a_i = bool(rm_accept)
        values = {
            "N": 1, "Q": 0, "A": int(passed and a_i),
            "A_q": 0, "T_correct": 0, "accepted_T_correct": 0, "U": 0,
            "final_correct": 0, "final_chars": 0, "final_edits": 0,
            "lost": 0, "fixed": 0, "recovered_failure": 0, "critical_lost": 0,
            "retained_U_num": 0, "original_U_den": 0,
            "retained_fixed_num": 0, "original_fixed_den": 0,
            "wrong_accept_den": 0, "wrong_accept_intercepted": 0,
            "rejected": int(not passed), "model_input_den": 0,
            "model_input_avoided": 0,
            "invalid_cost_total": 0.0, "invalid_cost_avoided": 0.0,
            "orig_margin75_value": 0.0, "new_margin75_value": 0.0,
            "rejected_identity75_value": 0.0,
        }
        values["invalid_cost_total"] = 0.0
        c_i = sum(float(x.get("run_ms") or 0) for x in group["preds"][slot].get("decoded", []))
        w_i = float(group["W"].get(slot, 0.0))
        values["model_input_den"] = int(c_i > 0)
        values["model_input_avoided"] = int(not passed and c_i > 0)
        values["orig_margin75_value"] = .75 * (w_i if a_i else 0.0) - c_i
        values["new_margin75_value"] = (.75 * (w_i if passed and a_i else 0.0)
                                        - (c_i if passed else 0.0))
        values["rejected_identity75_value"] = (
            c_i - .75 * (w_i if a_i else 0.0)) if not passed else 0.0
        if not a_i:
            values["invalid_cost_total"] = c_i
            if not passed:
                values["invalid_cost_avoided"] = c_i
        if slot in q_slots:
            gt = QUALITY.canonical(row["refs"]["gt"])
            t = group["teacher"][slot]
            t_text = t.get("text") if t["state"] == "accept" and _text_ok(t.get("text")) else ""
            final = rm_text if (passed and rm_accept and _text_ok(rm_text)) else t_text
            t_ok = bool(t_text) and QUALITY.canonical(t_text) == gt
            final_ok = bool(final) and QUALITY.canonical(final) == gt
            own_ok = bool(passed and rm_accept) and QUALITY.canonical(rm_text) == gt
            symbols = QUALITY.critical(gt)
            t_sym_ok = bool(t_text) and QUALITY.critical(QUALITY.canonical(t_text)) == symbols
            final_sym_ok = bool(final) and QUALITY.critical(QUALITY.canonical(final)) == symbols
            original_u = a_i and QUALITY.canonical(rm_text) == gt
            original_fixed = bool(t_text) and not t_ok and original_u
            wrong_accept = a_i and not QUALITY.canonical(rm_text) == gt
            values.update({
                "Q": 1, "A_q": int(passed and a_i), "T_correct": int(t_ok),
                "accepted_T_correct": int(passed and a_i and t_ok),
                "U": int(own_ok), "final_correct": int(final_ok),
                "final_chars": len(gt),
                "final_edits": QUALITY.distance(gt, final) if final else len(gt),
                "lost": int(t_ok and not final_ok),
                "fixed": int(bool(t_text) and not t_ok and final_ok),
                "recovered_failure": int(not t_text and final_ok),
                "critical_lost": int(t_sym_ok and not final_sym_ok),
                "retained_U_num": int(original_u and passed),
                "original_U_den": int(original_u),
                "retained_fixed_num": int(original_fixed and passed),
                "original_fixed_den": int(original_fixed),
                "wrong_accept_den": int(wrong_accept),
                "wrong_accept_intercepted": int(wrong_accept and not passed),
            })
        source = str(row["source"])
        acc = by_source.setdefault(source, {})
        for key, value in values.items():
            acc[key] = acc.get(key, 0) + value
    return by_source


def source_bootstrap(group, decisions, *, G_ms, draws=2000, seed=20270107):
    """Cluster bootstrap over real sources for the P* quality/cost indicators.

    The measured gate wall time is held at its observed value, so these CIs
    quantify slot/source sampling only and not CPU-timing noise.
    """
    source_values = _bootstrap_indicators(group, decisions, G_ms=G_ms)
    names = sorted(source_values)
    if not names:
        return {"schema": "hd.r010.source_bootstrap.v1", "draws": draws, "seed": seed,
                "valid": 0, "invalid": draws, "reason": "empty_cluster_pool", "metrics": {}}
    metrics = {
        "U": ("U", None), "U_over_Q": ("U", "Q"), "U_over_A_q": ("U", "A_q"),
        "final_accuracy": ("final_correct", "Q"),
        "retained_U_rate": ("retained_U_num", "original_U_den"),
        "retained_fixed_rate": ("retained_fixed_num", "original_fixed_den"),
        "wrong_accept_interception_rate": ("wrong_accept_intercepted", "wrong_accept_den"),
        "early_reject_rate": ("rejected", "N"),
        "model_input_avoidance_rate": ("model_input_avoided", "model_input_den"),
        "invalid_cost_avoidance_rate": ("invalid_cost_avoided", "invalid_cost_total"),
        "lost": ("lost", None), "fixed": ("fixed", None),
        "critical_lost": ("critical_lost", None),
        "incremental75_ms": ("rejected_identity75_value", None),
        "new_partial_margin75_ms": ("new_margin75_value", None),
    }
    subtract_G = {"incremental75_ms", "new_partial_margin75_ms"}
    totals = {key: sum(acc.get(key, 0) for acc in source_values.values())
              for key in source_values[names[0]]}
    observed = {}
    for name, (num, den) in metrics.items():
        if den is None:
            observed[name] = totals[num]
        else:
            observed[name] = totals[num] / totals[den] if totals[den] else None
        if name in subtract_G and observed[name] is not None:
            observed[name] -= G_ms
    rng = random.Random(seed)
    series = {name: [] for name in metrics}
    invalid = {name: 0 for name in metrics}
    for _ in range(draws):
        chosen = [rng.choice(names) for _ in range(len(names))]
        draw = {}
        for key in totals:
            draw[key] = sum(source_values[s].get(key, 0) for s in chosen)
        for name, (num, den) in metrics.items():
            if den is not None and not draw[den]:
                invalid[name] += 1
                continue
            value = draw[num] / draw[den] if den else draw[num]
            if name in subtract_G:
                value -= G_ms
            series[name].append(float(value))
    out = {}
    for name, values in series.items():
        xs = sorted(values)
        if not xs:
            out[name] = {"observed": observed[name], "valid": 0, "invalid": draws,
                         "ci95": None, "reason": "zero_denominator_in_all_draws"}
            continue
        def q(frac):
            pos = (len(xs) - 1) * frac
            lo, hi = int(pos), min(len(xs) - 1, int(pos) + 1)
            return xs[lo] + (xs[hi] - xs[lo]) * (pos - lo)
        out[name] = {"observed": observed[name], "valid": len(xs),
                     "invalid": invalid[name], "ci95": [q(.025), q(.975)],
                     "mean": sum(xs) / len(xs)}
    return {"schema": "hd.r010.source_bootstrap.v1", "draws": draws, "seed": seed,
            "valid_draws": draws, "invalid_draws": 0, "clusters": len(names),
            "unit": "real source (resampled with replacement); G_ms fixed",
            "G_ms": G_ms, "metrics": out}


def run_policy_worker_eval(*, split, policy_version, state_dir=None, repeat=1,
                           warmup=0, tag="decisions", out_name=None):
    state = _state(state_dir)
    group = load_private_group(state, split)
    out_root = state / "policy" / split / (out_name or policy_version)
    result = run_worker(group, split=split, policy_version=policy_version,
                        out_root=out_root, repeat=repeat, warmup=warmup, tag=tag)
    decisions = result["decisions_by_slot"]
    summary = result["worker_summary"]
    G_ms = float(summary.get("median_full_pass_ms") or 0.0) if repeat > 0 else 0.0
    evaluated = evaluate_policy(group, decisions, policy_version=policy_version, G_ms=G_ms)
    baselines = baseline_metrics(group, split=split)
    payload = {
        "schema": "hd.r010.d_policy.v1", "split": split,
        "scope": "offline counterfactual replay on R009 V0; no new model calls",
        "policy": evaluated, "baselines": baselines,
        "worker": summary, "worker_input_manifest_sha256": result["input_manifest_sha256"],
        "decisions_sha256": sha256_bytes(Path(result["paths"]["decisions"]).read_bytes()),
        "token_map_sha256": sha256_bytes(Path(out_root / "token_map.json").read_bytes()),
        "measured_code_sha": source_code_sha(),
        "generated_utc": datetime.now(timezone.utc).isoformat(),
    }
    p0m = baselines["P0"]["metrics"]
    arm = baselines["P-AllReject"]["metrics"]
    payload["baseline_gates"] = {
        "P0_reproduces_RM": p0m["U"] == arm["original_U"]
        and p0m["A"] == baselines["P0"]["metrics"]["A"],
        "all_reject_U_zero": arm["U"] == 0 and arm["A"] == 0,
        "all_reject_reproduces_T_fixed": arm["fixed"] == 0 and arm["lost"] == 0,
    }
    _write(out_root / "policy_evaluation.json", payload)
    return payload


def replay_saved_evaluation(*, split, out_name, tag, policy_version, state_dir=None):
    """Re-evaluate sealed opaque decisions without reading labels into routing.

    This is a read-only replay check: it does not rerun or overwrite the
    worker, policy, decisions, or the original policy evaluation.
    """
    state = _state(state_dir)
    group = load_private_group(state, split)
    out_root = state / "policy" / split / out_name
    summary = _json(out_root / f"{tag}.summary.json")
    decisions_path = out_root / f"{tag}.decisions.jsonl"
    decisions = decisions_from_worker_dir(out_root, tag)
    G_ms = float(summary.get("median_full_pass_ms") or 0.0)
    evaluated = evaluate_policy(group, decisions, policy_version=policy_version,
                                G_ms=G_ms, label="replay")
    baselines = baseline_metrics(group, split=split)
    saved_path = out_root / "policy_evaluation.json"
    saved = _json(saved_path) if saved_path.is_file() else None
    comparisons = {}
    all_match = True
    if saved:
        def close(a, b, tol=1e-6):
            if isinstance(a, bool) or isinstance(b, bool):
                return a is b
            if isinstance(a, (int, float)) and isinstance(b, (int, float)):
                return abs(float(a) - float(b)) <= tol
            if isinstance(a, dict) and isinstance(b, dict):
                return (set(a) == set(b)
                        and all(close(a[key], b[key], tol) for key in a))
            if isinstance(a, list) and isinstance(b, list):
                return len(a) == len(b) and all(close(x, y, tol) for x, y in zip(a, b))
            return a == b
        comparisons["policy_metrics_equal"] = close(saved["policy"]["metrics"],
                                                    evaluated["metrics"])
        comparisons["baselines_equal"] = close(saved["baselines"], baselines)
        comparisons["decisions_sha256_equal"] = (
            saved.get("decisions_sha256") == sha256_bytes(decisions_path.read_bytes()))
        all_match = all(comparisons.values())
    payload = {
        "schema": "hd.r010.replay_check.v1", "split": split,
        "policy_version": policy_version, "out_name": out_name, "tag": tag,
        "scope": "offline counterfactual replay from sealed opaque decisions; no new calls",
        "G_ms": G_ms, "decisions_sha256": sha256_bytes(decisions_path.read_bytes()),
        "policy": evaluated, "baselines": baselines,
        "saved_present": saved is not None, "comparisons": comparisons,
        "saved_match": all_match if saved else None,
        "measured_code_sha": source_code_sha(),
        "generated_utc": datetime.now(timezone.utc).isoformat(),
    }
    _write(state / "stages" / f"D_replay_{split}_{out_name}.json", payload)
    return payload
