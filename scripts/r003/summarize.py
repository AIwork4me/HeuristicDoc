"""R003 summary · builds reports/r003/results.json from the sealed artifacts of one measurement cycle.

Reads only what the other subcommands wrote (captures, verify/compare/replay outputs, damaged copies,
audits) and computes counts, ratios and digests from them. Nothing here touches the model, the server
or the official set. Layout under --runs, by convention of the documented commands:

    <name>/                         capture (run.json, pages.jsonl, events.jsonl, manifest.json, seal.json …)
    verify-<name>.json compare-<name>.json replay-{a,b}-<name>/replay-summary.json
    damage/<src>-<what>/ (+ .verify.json)   amended2/ verify-amended2.json compare-amended2.json replay-{a,b}-amended2/
    audit-<name>/audit.json                 (the full-log audit carries the per-request cache-hit ledger)
    fault-<name>/ verify-fault-<name>.json compare-fault-<name>.json replay-{a,b}-fault-<name>/
    shift-{left,right}/ verify-shift-<side>.json shifted-<side>.json   (record shift, offline)
    b1-robustness/ variants.json replay-{a,b}-b1-robustness/ compare-b1-robustness.json   (real pixels, live chain)
Round 2 keeps the cycle-5 captures (b1-examples-1/2, b1-failures: adapter v1) and adds adapter-v2 captures.
"""
import argparse
import json
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

from scripts.r003.trace import digest, write

MIB = 1024 * 1024


def _j(path):
    return json.loads(Path(path).read_bytes().decode("utf-8-sig"))


def _pct(values, q):
    if not values:
        return None
    s = sorted(values)
    k = (len(s) - 1) * q
    lo, hi = int(k), min(int(k) + 1, len(s) - 1)
    return round(s[lo] + (s[hi] - s[lo]) * (k - lo), 1)


def _sha(path):
    path = Path(path)
    return digest(path.read_bytes()) if path.is_file() else None


def capture(run_dir):
    """One B0/B1 capture: counts, timing, memory and evidence digests. No content, no page names."""
    run_dir = Path(run_dir)
    run = _j(run_dir / "run.json")
    rows = [json.loads(l) for l in (run_dir / "pages.jsonl").read_text(encoding="utf8").splitlines() if l.strip()]
    ok_ms = [r["ms"] for r in rows if not r["error"]]
    formal = [r for r in rows]
    # sampler fields in MiB (keys renamed accordingly); counts, intervals and warnings as recorded
    vram = {}
    for k, v in run.get("memory", {}).items():
        if k in ("dxgi_index", "interval_ms", "active_samples", "idle_samples", "median_interval_ms", "max_gap_ms", "warnings"):
            vram[k] = v
        elif k in ("idle_median_bytes", "peak_dedicated_bytes", "peak_delta_bytes"):
            vram[k[:-6] + "_mib"] = round(v / MIB, 1) if v is not None else None
    entry = {
        "run_dir": run_dir.name, "run_id": run.get("run_id"), "mode": run["stage"], "source": run["source"],
        "commit": run["commit"], "rocm_commit": run["rocm_commit"], "status": run["status"],
        "scope": run["protocol"]["scope"], "passes": run["protocol"]["passes"],
        "pages": len(run["protocol"]["images"]), "warmup_pages": len(run["protocol"]["warmup"]),
        "batch": run["protocol"]["batch"], "concurrency": run["protocol"]["concurrency"],
        "timing_boundary": run["timing_boundary"],
        "attempts": run["timing"]["attempts"], "success": run["timing"]["attempts"] - run["timing"]["failures"],
        "failures": run["timing"]["failures"],
        "error_types": dict(Counter(r["error"] for r in formal if r["error"])),
        "elapsed_s": round(run["timing"]["elapsed_s"], 3),
        "pages_per_s": round(run["timing"]["attempts"] / run["timing"]["elapsed_s"], 4),
        "p50_ms": _pct(ok_ms, 0.5), "p95_ms": _pct(ok_ms, 0.95), "min_ms": round(min(ok_ms), 1) if ok_ms else None,
        "max_ms": round(max(ok_ms), 1) if ok_ms else None, "mean_ms": round(sum(ok_ms) / len(ok_ms), 1) if ok_ms else None,
        "failed_attempts_timed": True,
        "recorder_overhead_s": round(run["timing"].get("recorder_overhead_s", 0.0), 3) if run["stage"] == "B1" else None,
        "recorder_overhead_pct": (round(100 * run["timing"]["recorder_overhead_s"] / (sum(r["ms"] for r in formal) / 1000), 2)
                                  if run["stage"] == "B1" and formal else None),
        "unstable_pages": 0 if run["status"] == "recorded" else None,
        "cold_start": {k: round(run[k], 3) for k in ("server_ready_s", "pipeline_ready_s", "cold_first_output_s") if k in run},
        "vram": vram,
        "device": run["device"], "server_sha256": run["server_sha256"], "server_log_sha256": run.get("server_log_sha256"),
        "server_log_mib": round((run_dir / "server.log").stat().st_size / MIB, 2) if (run_dir / "server.log").is_file() else None,
        "software": run["software"], "pipeline_sha256": digest(json.dumps(run["pipeline"], sort_keys=True).encode("utf8")),
        "instrumentation": run["instrumentation"],
        "evidence_sha256": {n: _sha(run_dir / n) for n in ("run.json", "pages.jsonl", "events.jsonl", "manifest.json",
                                                          "seal.json", "errors.log") if (run_dir / n).is_file()},
    }
    if run["stage"] == "B1":
        entry["events"] = run.get("events")
        entry["terminals"] = dict(Counter(t["state"] for t in run["terminals"] if t.get("source") != "warmup"))
        entry["recorder_notes"] = run.get("recorder_notes")
        per_page = [r["recorder_overhead_ms"] for r in formal if r.get("recorder_overhead_ms") is not None]
        by_pass = defaultdict(list)
        for r in formal:
            by_pass[r["trial"]].append(r.get("recorder_overhead_ms") or 0.0)
        entry["recorder_overhead_ms"] = {
            "mean_per_attempt": round(sum(per_page) / len(per_page), 1) if per_page else None,
            "p50": _pct(per_page, 0.5), "max": round(max(per_page), 1) if per_page else None,
            "sum_by_pass": {str(k): round(sum(v), 1) for k, v in sorted(by_pass.items())},
            "note": "pass 1 includes writing every object once; later passes re-use the content-addressed objects"}
    return entry


def _pages(d):
    out = {}
    for l in (Path(d) / "pages.jsonl").read_text(encoding="utf8").splitlines():
        if l.strip():
            r = json.loads(l)
            out[(r["page"], r["trial"])] = r
    return out


def paired_timing(a_dir, b_dir, a_rows, b_rows):
    """B − A per (page, trial): the only pairing that compares the same input. Both pairs of a
    round are reported; the mean (what the wall clock shows) and the median (the typical page) are
    different numbers when a few large pages dominate, so both are given, also per pass."""
    keys = sorted(set(a_rows) & set(b_rows))
    diff = [b_rows[k]["ms"] - a_rows[k]["ms"] for k in keys]
    per_pass = defaultdict(list)
    for k, d in zip(keys, diff):
        per_pass[k[1]].append(d)
    run_a, run_b = _j(Path(a_dir) / "run.json"), _j(Path(b_dir) / "run.json")
    wall = run_b["timing"]["elapsed_s"] - run_a["timing"]["elapsed_s"]
    rec = run_b["timing"].get("recorder_overhead_s")
    out = {"n": len(diff), "min_ms": round(min(diff), 1) if diff else None, "p50_ms": _pct(diff, 0.5),
           "mean_ms": round(sum(diff) / len(diff), 1) if diff else None, "max_ms": round(max(diff), 1) if diff else None,
           "positive": sum(1 for d in diff if d > 0), "negative": sum(1 for d in diff if d < 0),
           "sum_s": round(sum(diff) / 1000, 3), "wall_s": round(wall, 3),
           "mean_by_pass_ms": {str(t): round(sum(v) / len(v), 1) for t, v in sorted(per_pass.items())},
           "sum_by_pass_s": {str(t): round(sum(v) / 1000, 3) for t, v in sorted(per_pass.items())},
           "recorder_s": round(rec, 3) if rec is not None else None,
           "recorder_share_of_sum": round(rec / (sum(diff) / 1000), 3) if rec and sum(diff) > 0 else None,
           "unexplained_s": round(sum(diff) / 1000 - rec, 3) if rec is not None else None,
           "pages_per_s_a": round(run_a["timing"]["attempts"] / run_a["timing"]["elapsed_s"], 4),
           "pages_per_s_b": round(run_b["timing"]["attempts"] / run_b["timing"]["elapsed_s"], 4),
           "pairing_key": "(page, trial) = image file name + pass number"}
    return out


def pair(a_dir, b_dir):
    """B0-vs-B1 (or B0-vs-B0) on the same inputs: per (page, trial) Markdown digest and timing."""
    a, b = _pages(a_dir), _pages(b_dir)
    comparable = sorted(set(a) & set(b))
    md_same = sum(1 for k in comparable if a[k]["md_sha256"] == b[k]["md_sha256"])
    state_same = sum(1 for k in comparable if (a[k]["error"] is None) == (b[k]["error"] is None))
    drift = [{"trial": k[1], "a_error": a[k]["error"], "b_error": b[k]["error"]} for k in comparable
             if a[k]["md_sha256"] != b[k]["md_sha256"] or (a[k]["error"] is None) != (b[k]["error"] is None)]
    return {"a": Path(a_dir).name, "b": Path(b_dir).name, "attempts": len(comparable), "md_identical": md_same,
            "state_identical": state_same, "natural_drift": drift, "timing": paired_timing(a_dir, b_dir, a, b)}


def replay_groups(name, runs_dir):
    """V / A / B for one capture, in the source/mode grouping the task asks for."""
    runs_dir = Path(runs_dir)
    verify = _j(runs_dir / f"verify-{name}.json")
    run = _j(runs_dir / name / "run.json")
    compare = _j(runs_dir / f"compare-{name}.json") if (runs_dir / f"compare-{name}.json").is_file() else None
    cap = capture(runs_dir / name)
    attempts = verify["counts"]["page_attempts"]
    per_page_bytes = (verify["counts"]["event_bytes"] + verify["counts"]["object_bytes"]) / max(attempts, 1)
    common = {"source": run["source"], "run": name, "run_id": run["run_id"], "commit": run["commit"],
              "seal": verify["seal"], "evidence_sha256": cap["evidence_sha256"]}
    groups = [dict(common, mode="V", eligible=attempts, attempted=attempts,
                   matched=attempts if verify["ok"] else 0, mismatched=0, failed=0, unresolved=verify["problem_count"],
                   model_calls=0, network_calls=0, overhead=None, bytes_per_page=round(per_page_bytes, 1),
                   requests=verify["counts"].get("requests", 0), http_attempts=verify["counts"].get("http_attempts", 0),
                   requests_per_page=round(verify["counts"].get("requests", 0) / max(attempts, 1), 3),
                   problems=verify["problems"], counts=verify["counts"], roles=verify["roles"])]
    for mode, letter in (("assembly", "a"), ("response", "b")):
        if not compare or mode not in compare["modes"]:
            continue
        m = compare["modes"][mode]
        summary_path = runs_dir / f"replay-{letter}-{name}" / "replay-summary.json"
        summary = _j(summary_path) if summary_path.is_file() else {}
        procs = summary.get("runs", [])
        # probes the libraries made while importing (counted apart from the replay itself)
        import_probes = Counter()
        for p in procs:
            for f in sorted((runs_dir / f"replay-{letter}-{name}" / p.get("dir", "")).glob("replay-[0-9]*.json")):
                import_probes.update(_j(f).get("guard_import") or {})
        groups.append(dict(common, mode="A" if mode == "assembly" else "B",
                           eligible=m["eligible"], attempted=m["attempted"], matched=m["matched"],
                           mismatched=m["mismatched"], failed=m.get("replay_failed"), unresolved=m["unresolved"],
                           ineligible_reference=m["ineligible_reference"], not_attempted=m["not_attempted"],
                           reference_failures=m.get("reference_failures"),
                           reference_failures_reproduced=m["reference_failures_reproduced"],
                           rebuilt_identical=m.get("rebuilt_identical"),
                           failure_reproduced_replayed_path=m.get("failure_reproduced_replayed_path"),
                           failure_rebuilt_from_error_events=m.get("failure_rebuilt_from_error_events"),
                           failure_reason_identical=m.get("failure_reason_identical"),
                           first_divergence=m["first_divergence"], consistency_rate=m["consistency_rate"],
                           replayable_coverage=m["replayable_coverage"],
                           model_calls=max((p["guard"].get("model_lib_import_attempts", 0) + p["guard"].get("weight_opens", 0)
                                            for p in procs), default=0),     # attempts during replay; imports counted apart
                           network_calls=max((p["guard"].get("network_attempts", 0) for p in procs), default=0),
                           guard_import_time_probes=dict(import_probes),
                           processes=len(procs), pids=[p["pid"] for p in procs],
                           two_processes_identical=summary.get("two_processes_identical"),
                           overhead={"replay_ms_per_page": round(m["replay_ms"] / max(m["attempted"], 1), 2),
                                     "recorder_ms_per_page": round(1000 * cap["recorder_overhead_s"] / max(attempts, 1), 2)
                                     if cap.get("recorder_overhead_s") is not None else None},
                           bytes_per_page=m["bytes_per_page"],
                           pages=[{k: p[k] for k in ("page_id", "result", "reference", "replay") if k in p} for p in m["pages"]]))
    return groups


LOG_KEYS = ("log_bytes", "request_starts", "image_encoded_requests", "releases", "requests_minus_image_encoded",
            "full_cache_hits", "full_cache_hits_after_exception_within_5s", "full_cache_hits_not_preceded_by_exception",
            "server_exceptions", "server_exception_code_500", "cancels", "cache_evictions", "warnings",
            "request_starts_minus_releases", "task_id_monotonic", "hit_without_image_then_released", "cache_update_lines",
            "image_decoded", "generated_tokens", "prompt_eval_tokens", "eval_tokens")
DAMAGES = ("delete-object", "corrupt-object", "swap-responses", "truncate-events", "truncate-failure",
           "duplicate-id", "cross-page-ref", "tamper-seal", "tamper-manifest")


def negative_controls(runs_dir):
    runs_dir = Path(runs_dir)
    out = []
    for d in sorted((runs_dir / "damage").glob("*")) if (runs_dir / "damage").is_dir() else []:
        if not d.is_dir():
            continue
        v = d.with_name(d.name + ".verify.json")
        report = _j(v) if v.is_file() else {}
        what = next((x for x in DAMAGES if d.name.endswith("-" + x)), d.name)
        out.append({"damage": what, "source_run": d.name[: -len(what) - 1],
                    "rejected": bool(report) and not report["ok"], "problems": report.get("problems", [])[:3]})
    amended = runs_dir / "amended2"
    am = {"run": "amended2", "present": amended.is_dir()}
    if amended.is_dir():
        run = _j(amended / "run.json")
        note = run.get("amended") or {}
        va = _j(runs_dir / "verify-amended2.json") if (runs_dir / "verify-amended2.json").is_file() else {}
        ca = _j(runs_dir / "compare-amended2.json") if (runs_dir / "compare-amended2.json").is_file() else {}
        b = ca.get("modes", {}).get("response", {})
        a = ca.get("modes", {}).get("assembly", {})
        # independent expectation: the original Markdown of the amended page with the same substitution
        expected = {}
        ref_run = runs_dir / note.get("source_run", "") if note.get("source_run") else None
        pid = f"{note.get('page')}-t{note.get('trial')}"
        for mode, letter in (("response", "b"), ("assembly", "a")):
            out_md = runs_dir / f"replay-{letter}-amended2" / "process-1" / "out" / f"{pid}.md"
            judge_md = amended / "judge" / f"{pid}.md"
            if out_md.is_file() and judge_md.is_file() and note.get("find") is not None:
                orig = judge_md.read_bytes().decode("utf8")
                want = orig.replace(note["find"], note["replace"], 1)
                expected[mode] = {"output_changed": out_md.read_bytes() != judge_md.read_bytes(),
                                  "equals_expected_substitution": out_md.read_bytes().decode("utf8") == want,
                                  "find_occurrences_in_original_md": orig.count(note["find"])}
        am.update(note=note, verify_ok=va.get("ok"), verify_problems=va.get("problems", [])[:3],
                  source_run_seal_unchanged=None,
                  replay_mismatched=b.get("mismatched"), replay_matched=b.get("matched"),
                  replay_rebuilt_identical=b.get("rebuilt_identical"), replay_a_rebuilt_identical=a.get("rebuilt_identical"),
                  changed_pages=[p["page_id"] for p in b.get("pages", []) if p["result"] not in ("match",)],
                  expected=expected)
    return {"damages": out, "damages_rejected": sum(1 for d in out if d["rejected"]), "damages_total": len(out),
            "amendment": am}


def failure_budget(dirs):
    """How often the five official failure pages were executed in total, from every cycle's pages.jsonl.
    The task allowed at most one reproduction per case; this counts what actually ran."""
    cycles, hashes, total = [], None, 0
    for d in dirs:
        f = Path(d) / "b1-failures" / "pages.jsonl"
        if not f.is_file():
            continue
        run = _j(Path(d) / "b1-failures" / "run.json")
        rows = [json.loads(l) for l in f.read_text(encoding="utf8").splitlines() if l.strip()]
        h = [r["image_sha256"] for r in rows]
        hashes = h if hashes is None else hashes
        stages = Counter(t.get("failure_stage") for t in run["terminals"] if t.get("source") != "warmup")
        cycles.append({"dir": Path(d).name, "run_id": run["run_id"], "commit": run["commit"], "attempts": len(rows),
                       "failures": sum(1 for r in rows if r["error"]), "same_inputs_as_first_cycle": h == hashes,
                       "failure_stages": dict(stages), "error_types": dict(Counter(r["error"] for r in rows if r["error"])),
                       "ms_total": round(sum(r["ms"] for r in rows))})
        total += len(rows)
    per_page = max((c["attempts"] for c in cycles), default=0)
    return {"cycles": cycles, "cycles_with_failures_run": len(cycles), "executions_total": total,
            "executions_per_page": per_page if cycles else 0, "pages": len(hashes) if hashes else 0,
            "authorized": "at most one reproduction per case (task/R003/TASK.md §2)",
            "deviation": "each case was executed once per cycle; the discarded cycles were not exempted from the budget" if per_page > 1 else None,
            "this_round": "0 (no official page was run in round 2)"}


def cache_hits(audit_full, audits):
    """Per-request ledger of the full-cache hits in the R002 log + the controlled B1 runs."""
    out = {}
    full = (audit_full or {}).get("official_r002", {})
    if full.get("cache_hits"):
        ch = full["cache_hits"]                        # attached by _main() from the full log's audit report
        rows = [{k: r.get(k) for k in ("hit_ordinal", "id_task", "n_tokens", "n_past", "sim", "sim_best", "f_keep",
                                       "peval_tokens", "eval_tokens", "outcome", "exc_code", "kind", "candidates",
                                       "match_ordinal", "match_gap_requests", "match_dt_s", "page_index",
                                       "match_page_index", "match_same_page", "prev_ordinal", "prev_id_task",
                                       "prev_outcome", "prev_n_tokens", "d_lines")} for r in ch["rows"]]
        out["official_r002"] = {"summary": ch["summary"], "episodes": ch["exception_episodes"], "rows": rows,
                                "hit_without_image_then_released": full.get("hit_without_image_then_released"),
                                "requests_minus_image_encoded": full.get("requests_minus_image_encoded"),
                                "exception_task_id_gaps": full.get("exception_task_id_gaps"),
                                "old_time_window_heuristic": {"after_exception_within_5s": full.get("full_cache_hits_after_exception_within_5s"),
                                                             "not_preceded_by_exception": full.get("full_cache_hits_not_preceded_by_exception")}}
    for name, a in (audits or {}).items():
        if name == "official_r002":
            continue                                            # the full ledger above, not the per-audit summary
        ch = (a.get("cache_hits") or {})                        # audits() already flattens summary + episodes
        if ch.get("summary") and ch["summary"].get("hits"):
            out[name] = {"summary": ch["summary"], "episodes": ch.get("exception_episodes")}
    return out


def faults(runs_dir, names):
    """Offline synthetic faults through the real worker chain: live error vs replayed error."""
    out = []
    for n in names:
        d = Path(runs_dir) / n
        if not (d / "run.json").is_file():
            continue
        run = _j(d / "run.json")
        va = _j(Path(runs_dir) / f"verify-{n}.json") if (Path(runs_dir) / f"verify-{n}.json").is_file() else {}
        ca = _j(Path(runs_dir) / f"compare-{n}.json") if (Path(runs_dir) / f"compare-{n}.json").is_file() else {}
        b = ca.get("modes", {}).get("response", {})
        a = ca.get("modes", {}).get("assembly", {})
        evs = defaultdict(list)
        for l in (d / "events.jsonl").read_bytes().split(b"\n"):
            if l:
                e = json.loads(l)
                evs[(e["page_id"], e["trial"])].append(e)
        per_page = []
        for t in run["terminals"]:
            if t.get("source") == "warmup":
                continue
            ev = evs[(t["page_id"], t["trial"])]
            begins = Counter(e["request_id"] for e in ev if e["stage"] == "request" and e["state"] == "begin")
            per_page.append({"page_id": t["page_id"], "state": t["state"], "failure_stage": t.get("failure_stage"),
                             "reason": t.get("reason"), "requests": len(begins),
                             "http_attempts_per_request": sorted(set(begins.values())),
                             "http_attempts": sum(begins.values()),
                             "requests_skipped": sum(1 for e in ev if e["stage"] == "request" and e["state"] == "skipped"),
                             "aborted_in_flight": sum(1 for e in ev if e["stage"] == "response" and (e.get("reason") or "").startswith("aborted_in_flight")),
                             "transport_errors": sum(1 for e in ev if (e.get("reason") or "").startswith("transport:")),
                             "http_errors": sum(1 for e in ev if (e.get("reason") or "").startswith("http ")),
                             "responses_ok": sum(1 for e in ev if e["stage"] == "response" and e["state"] == "ok")})
        out.append({"run": n, "fault": run.get("fault"), "stub": run.get("stub"), "run_id": run["run_id"], "commit": run["commit"],
                    "attempts": run["timing"]["attempts"], "failures": run["timing"]["failures"],
                    "error_classes": dict(Counter(p["reason"].split(":", 1)[0] for p in per_page if p["reason"])),
                    "live_reasons": sorted({p["reason"] for p in per_page if p["reason"]}),
                    "verify_ok": va.get("ok"), "pages": per_page,
                    "replay_B": {k: b.get(k) for k in ("eligible", "matched", "rebuilt_identical", "failure_rebuilt_from_error_events",
                                                       "failure_reproduced_replayed_path", "failure_reason_identical", "mismatched",
                                                       "unresolved", "model_calls", "network_calls")},
                    "replay_A": {k: a.get(k) for k in ("eligible", "matched", "rebuilt_identical", "ineligible_reference",
                                                       "mismatched", "unresolved", "model_calls", "network_calls")}})
    return out


def robustness(runs_dir):
    """Record shift (offline) and real padded pixels (live chain), kept apart."""
    out = {"record_shift": {}, "real_pixels": None}
    for side in ("left", "right"):
        f = Path(runs_dir) / f"shifted-{side}.json"
        v = Path(runs_dir) / f"verify-shift-{side}.json"
        if f.is_file():
            d = _j(f)
            out["record_shift"][side] = {"objects_shifted": d.get("objects_shifted"),
                                         "verify_ok": _j(v)["ok"] if v.is_file() else None,
                                         "modes": {m: {k: x for k, x in md.items() if k != "pages"} for m, md in d["modes"].items()},
                                         "image_tag_pages": {m: [p["page_id"] for p in md["pages"] if p["verdict"] == "image_tag_only"]
                                                             for m, md in d["modes"].items()}}
    f = Path(runs_dir) / "variants.json"
    if f.is_file():
        d = _j(f)
        out["real_pixels"] = {"original_run": d["original_run"], "variant_run": d["variant_run"], "iou_min": d["iou_min"],
                              "rule": d["rule"], "summary": d["summary"],
                              "groups": [{"stem_index": g["stem_index"], "orig": g["orig"], "variants": g["variants"]} for g in d["groups"]]}
    return out


def audits(runs_dir):
    out = {}
    for d in sorted(Path(runs_dir).glob("audit*")):
        if (d / "audit.json").is_file():
            a = _j(d / "audit.json")
            log = a.get("log", {})
            vram = a.get("vram", {})
            hits = (a.get("log") or {}).get("cache_hits") or {}
            out[d.name] = {"run": a.get("run"), "status": a.get("status"), "pages": a.get("pages"),
                           "log": {k: log.get(k) for k in LOG_KEYS},
                           "cache_hits": {"summary": hits.get("summary"),
                                          "episodes": [{k: e.get(k) for k in ("attempts", "image_encodings", "cache_hits",
                                                                              "eval_tokens", "peval_tokens", "duration_ms",
                                                                              "same_generated_length", "unparsed_output", "n_tokens")}
                                                       for e in hits.get("exception_episodes", [])]} if hits else None,
                           "exception_episodes": len(log.get("exception_episodes", [])),
                           "pages_ms": {k: a.get("pages", {}).get(k) for k in ("attempts", "errors", "p50_ok_ms", "p95_ok_ms",
                                                                               "p50_all_ms", "p95_all_ms", "fail_ms_total")
                                        if isinstance(a.get("pages"), dict)},
                           "vram": {k: vram.get(k) for k in ("summary", "recomputed") if k in vram}
                           if isinstance(vram, dict) else vram}
    return out


def failure_facts(run_dir):
    """Counts behind each failed page attempt of a capture: boxes, requests, responses, blocks, length."""
    run_dir = Path(run_dir)
    run = _j(run_dir / "run.json")
    by_page = defaultdict(list)
    for l in (run_dir / "events.jsonl").read_bytes().split(b"\n"):
        if l:
            e = json.loads(l)
            by_page[(e["page_id"], e["trial"])].append(e)
    index = {o["sha256"]: o for o in _j(run_dir / "manifest.json")["objects"]}
    facts = []
    for t in run["terminals"]:
        if t.get("source") == "warmup" or t["state"] != "error":
            continue
        evs = by_page[(t["page_id"], t["trial"])]
        layout = [e for e in evs if e["stage"] == "layout" and e["state"] == "ok"]
        raw_boxes = 0
        for e in layout:
            for o in e["objects"]:
                if o["role"] == "layout":
                    raw_boxes = len(json.loads((run_dir / "objects" / o["sha256"]).read_bytes().decode("utf8")).get("boxes", []))
        facts.append({
            "page_id": t["page_id"], "trial": t["trial"], "failure_stage": t.get("failure_stage"),
            "error_class": (t.get("reason") or "").split(":", 1)[0], "raw_layout_boxes": raw_boxes,
            "select": [e.get("reason") or e["state"] for e in evs if e["stage"] == "select" and e["state"] in ("skipped", "error")],
            "requests_begun": sum(1 for e in evs if e["stage"] == "request" and e["state"] == "begin"),
            "requests_skipped": sum(1 for e in evs if e["stage"] == "request" and e["state"] == "skipped"),
            "http_attempts": sum(1 for e in evs if e["stage"] == "request" and e["state"] == "begin"),
            "responses_ok": sum(1 for e in evs if e["stage"] == "response" and e["state"] == "ok"),
            "responses_error": sum(1 for e in evs if e["stage"] == "response" and e["state"] == "error"),
            "aborted_in_flight": sum(1 for e in evs if e["stage"] == "response" and (e.get("reason") or "").startswith("aborted_in_flight")),
            "parsed_blocks": next((len(json.loads((run_dir / "objects" / o["sha256"]).read_bytes().decode("utf8"))["parsing_res_list"])
                                   for e in evs if e["stage"] == "parse" and e["state"] == "ok"
                                   for o in e["objects"] if o["role"] == "parsed_blocks"), 0),
            "final_md_bytes": next((index[o["sha256"]]["bytes"] for e in evs if e["stage"] == "assemble" and e["state"] == "ok"
                                    for o in e["objects"] if o["role"] == "final_md"), None),
            "events": len(evs)})
    return facts


def git_log(base, measured):
    try:
        out = subprocess.run(["git", "log", "--format=%H %s", f"{base}..{measured}"], capture_output=True, text=True,
                             encoding="utf-8", errors="replace", check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return None
    return [{"sha": l.split(" ", 1)[0], "change": l.split(" ", 1)[1]} for l in out.splitlines() if l.strip()]


def c_path(runs_dir, robust_run):
    """C · the live full chain (CPU layout + HIP service + assembly) on the padded public pages, judged
    by V/A/B like any capture. Reported as a control, never as a speed-up claim."""
    d = Path(runs_dir) / robust_run
    if not (d / "run.json").is_file():
        return {"status": "not_run", "reason": "no robustness capture"}
    run = _j(d / "run.json")
    v = Path(runs_dir) / f"verify-{robust_run}.json"
    c = Path(runs_dir) / f"compare-{robust_run}.json"
    out = {"status": "run", "capture": robust_run, "run_id": run["run_id"], "commit": run["commit"],
           "attempts": run["timing"]["attempts"], "failures": run["timing"]["failures"],
           "what_ran": "real PaddleOCRVL: CPU layout, crop/merge, HIP llama-server for every block, assembly, serialisation",
           "inputs": "7 public example pages × {original, left +10 % white, right +10 % white} × passes as run",
           "verify_ok": _j(v)["ok"] if v.is_file() else None}
    if c.is_file():
        m = _j(c)["modes"]
        for mode in ("assembly", "response"):
            if mode in m:
                out[mode] = {k: m[mode].get(k) for k in ("eligible", "attempted", "matched", "rebuilt_identical", "mismatched",
                                                        "unresolved", "failure_rebuilt_from_error_events", "model_calls", "network_calls",
                                                        "replay_ms", "bytes_per_page")}
                out[mode]["replay_ms_per_page"] = round(m[mode]["replay_ms"] / max(m[mode]["attempted"], 1), 2)
    ms = sorted(r["ms"] for r in (json.loads(l) for l in (d / "pages.jsonl").read_text(encoding="utf8").splitlines() if l.strip()) if not r["error"])
    out["live_ms"] = {"p50": _pct(ms, 0.5), "p95": _pct(ms, 0.95), "n": len(ms), "sum_s": round(sum(ms) / 1000, 2)}
    out["note"] = "replay time and live time are reported separately; no page-speed claim is derived from their ratio"
    return out


def main(a):
    runs_dir = Path(a.runs)
    names = a.captures or sorted(d.name for d in runs_dir.iterdir()
                                 if d.is_dir() and (d / "run.json").is_file()
                                 and d.name not in ("damage", "amended") and not d.name.startswith(("replay", "audit")))
    caps = {n: capture(runs_dir / n) for n in names}
    env_run = _j(runs_dir / a.environment_run / "run.json")
    groups = []
    for n in a.replayed:
        groups.extend(replay_groups(n, runs_dir))
    official = a.audit_full.get("official_r002", {})
    examples = {n: c for n, c in caps.items() if c["source"] == "examples"}
    questions = [
        {"id": 1, "title": "3 blank Markdown pages", "label": a.q1,
         "facts": [f for f in failure_facts(runs_dir / a.failures_run) if f["failure_stage"] == "assemble"],
         "replay_A": next((g for g in groups if g["mode"] == "A" and g["run"] == a.failures_run), None),
         "basis": "b1-failures: layout boxes, select reasons, requests, responses, parsed blocks and final length per failed attempt; "
                  "classes: no boxes / recognised content empty / all blocks ignored by markdown_ignore_labels"},
        {"id": 2, "title": "2 PEG-500 pages", "label": a.q2,
         "facts": [f for f in failure_facts(runs_dir / a.failures_run) if f["failure_stage"] == "response"],
         "server_log": a.audit_full.get("audit-" + a.failures_run, {}).get("log"),
         "replay_B": next((g for g in groups if g["mode"] == "B" and g["run"] == a.failures_run), None),
         "basis": "per-attempt response errors recorded at the httpx hook; native retries unchanged; B must reproduce stage+error class"},
        {"id": 3, "title": "62 requests without image encoding in the R002 log", "label": a.q3,
         "r002_full_log": official.get("log"), "r002_exception_episodes": official.get("exception_episodes"),
         "same_crop_repeated": {n: {"server_log_mib": c["server_log_mib"], "requests": next(
             (g["requests"] for g in groups if g["mode"] == "V" and g["run"] == n), None)} for n, c in examples.items()
             if c["mode"] == "B1"},
         "passes": {n: c["passes"] for n, c in examples.items()},
         "audits": {k: v.get("log") for k, v in a.audit_full.items() if k != "official_r002"},
         "per_request_ledger": "cache_hits.official_r002 (62 rows: id_task, n_tokens, n_past, sim, previous request, candidates, page index)",
         "basis": "explicit llama.cpp marker 'need to evaluate at least 1 token' = full prompt-cache hit; denominators in audits"},
        {"id": 4, "title": "VRAM sampling gap and log level", "label": a.q4,
         "dxgi_enumeration": env_run["dxgi_enumeration"], "target": env_run["device"],
         "official_vram": official.get("vram"),
         "run_vram": {n: {"max_gap_ms": c["vram"].get("max_gap_ms"), "warnings": c["vram"].get("warnings"),
                          "peak_mib": c["vram"].get("peak_dedicated_mib")} for n, c in caps.items()},
         "log_bytes_per_page": {n: round(c["server_log_mib"] * MIB / (c["attempts"] + c["warmup_pages"]))
                                for n, c in caps.items() if c["server_log_mib"] is not None},
         "basis": "DXGI re-enumerated at capture time (indices change between boots); gap audit in official_vram.recomputed"},
    ]
    report = {
        "task": "R003", "stage": "A/B replay", "status": a.status, "base_sha": a.base, "measured_sha": a.measured,
        "code_commits": git_log(a.base, a.measured),
        "environment": {"device": env_run["device"], "dxgi_enumeration": env_run["dxgi_enumeration"],
                        "software": env_run["software"], "rocm_commit": env_run["rocm_commit"],
                        "server_sha256": env_run["server_sha256"], "pipeline_sha256": caps[a.environment_run]["pipeline_sha256"],
                        "machine": env_run["protocol"]["machine"], "timing_boundary": env_run["timing_boundary"],
                        "instrumentation": env_run["instrumentation"], "mode_definition": env_run["mode_definition"]},
        "captures": caps,
        "pairs": [pair(runs_dir / x, runs_dir / y) for x, y in (p.split(":") for p in a.pairs)],
        "replay": groups,
        "negative_controls": negative_controls(runs_dir),
        "failure_budget": failure_budget([runs_dir] + list(a.prev_runs or [])),
        "cache_hits": cache_hits(a.audit_full, a.audit_full),
        "faults": faults(runs_dir, a.faults or []),
        "robustness": robustness(runs_dir),
        "audits": a.audit_full,
        "c_path": c_path(runs_dir, a.robust_run) if a.robust_run else {"status": "not_run", "reason": a.c_reason},
        "questions": questions,
    }
    write(a.out, report)
    print(json.dumps({"status": report["status"], "captures": len(caps), "groups": len(groups),
                      "damages_rejected": report["negative_controls"]["damages_rejected"],
                      "damages_total": report["negative_controls"]["damages_total"]}, ensure_ascii=False))
    return 0


def add_arguments(ap):
    ap.add_argument("--runs", type=Path, required=True, help="directory holding all artifacts of the cycle")
    ap.add_argument("--out", type=Path, required=True)
    for arg in ("base", "measured", "status"):
        ap.add_argument("--" + arg, required=True)
    ap.add_argument("--captures", nargs="*", help="capture names under --runs (default: every sealed run dir)")
    ap.add_argument("--replayed", nargs="*", default=[], help="captures that have verify/compare/replay outputs")
    ap.add_argument("--pairs", nargs="*", default=[], help="A:B run names to compare per (page, trial)")
    ap.add_argument("--environment-run", required=True, help="B1 run whose run.json describes the environment")
    ap.add_argument("--failures-run", default="b1-failures")
    ap.add_argument("--audit-dir", type=Path, help="audit outputs; every audit*/audit.json under it is included")
    ap.add_argument("--full-audit", type=Path, help="audit.json of the R002 official run")
    for q in ("q1", "q2", "q3", "q4"):
        ap.add_argument("--" + q, required=True, help="已定位 / 未复现 / 未解释 / 证据不足")
    ap.add_argument("--c-reason", default="C (full-chain control against live inference) was not run; "
                                          "A/B timings are not page-speed claims")
    ap.add_argument("--robust-run", help="capture of the padded public pages (real pixels, live chain = C path)")
    ap.add_argument("--faults", nargs="*", default=[], help="fault-<name> captures made with the offline fault harness")
    ap.add_argument("--prev-runs", nargs="*", default=[], help="earlier cycle directories counted by the failure budget")
    return ap


def _main(a):
    a.audit_full = audits(a.audit_dir) if a.audit_dir else {}
    if a.full_audit and Path(a.full_audit).is_file():
        fa = _j(a.full_audit)
        a.audit_full["official_r002"] = {"run": fa.get("run"), "pages": fa.get("pages"), "status": fa.get("status"),
                                         "log": {k: fa.get("log", {}).get(k) for k in LOG_KEYS},
                                         "exception_episodes": len(fa.get("log", {}).get("exception_episodes", [])),
                                         "pages_ms": {k: fa.get("pages", {}).get(k) for k in (
                                             "attempts", "errors", "p50_ok_ms", "p95_ok_ms", "p50_all_ms", "p95_all_ms", "fail_ms_total")},
                                         "vram": {k: v for k, v in fa.get("vram", {}).items() if k != "samples"} if isinstance(fa.get("vram"), dict) else None,
                                         "cache_hits": fa.get("log", {}).get("cache_hits"), "hit_without_image_then_released": fa.get("log", {}).get("hit_without_image_then_released"),
                                         "exception_task_id_gaps": fa.get("log", {}).get("exception_task_id_gaps"),
                                         "full_cache_hits_after_exception_within_5s": fa.get("log", {}).get("full_cache_hits_after_exception_within_5s"),
                                         "full_cache_hits_not_preceded_by_exception": fa.get("log", {}).get("full_cache_hits_not_preceded_by_exception")}
    return main(a)


if __name__ == "__main__":
    try:
        sys.exit(_main(add_arguments(argparse.ArgumentParser(description=__doc__,
                                                             formatter_class=argparse.RawDescriptionHelpFormatter)).parse_args()))
    except (ValueError, KeyError, OSError) as exc:
        raise SystemExit(f"r003 summarize failed: {type(exc).__name__}: {exc}") from None
