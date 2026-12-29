"""R003 audit · read-only, streaming audit of an R002 B0 run (no content ever leaves the disk).

One pass over server.log (5.4 GB in the full run), one line at a time. Requests are counted by
the server's own markers: `srv operator(): chat format:` (request start), `slot release:` (end),
`slot process_mtmd:` (image encoding), `W ... need to evaluate at least 1 token` (full prompt-cache
hit), `W srv stop: cancel task` + `got exception` (server-side failure). The log has no HTTP
request/response lines, so HTTP attempts are reconstructed from those markers.
"""
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

TS = re.compile(r"^(\d+)\.(\d+)\.(\d+)\.(\d+)\s")
R_START = re.compile(r"chat format:")
R_MTMD = re.compile(r"process_mtmd:.*n_chunks = (\d+)")
R_RELEASE = re.compile(r"release:.*n_tokens = (\d+), truncated = (\d+)")
R_PEVAL = re.compile(r"prompt eval time =\s+([\d.]+) ms /\s+(\d+) tokens")
R_EVAL = re.compile(r"(?<!prompt )\beval time =\s+([\d.]+) ms /\s+(\d+) tokens")
R_TOTAL = re.compile(r"total time =\s+([\d.]+) ms /\s+(\d+) tokens")
R_HIT = re.compile(r"need to evaluate at least (\d+) token.*n_past = (\d+), task\.n_tokens\(\) = (\d+)")
R_CANCEL = re.compile(r"stop: cancel task, id_task = (\d+)")
R_EXC = re.compile(r"got exception: (\{.*\})\s*$")
R_EVICT = re.compile(r"cache size limit reached")
R_DECODE = re.compile(r"^\S+\s+I image decoded \(batch \d+/\d+\) in (\d+) ms")
R_TASK = re.compile(r"processing task, is_child")


def ts_seconds(m):
    return int(m.group(1)) * 60 + int(m.group(2)) + int(m.group(3)) / 1000 + int(m.group(4)) / 1e6


def stream_audit(path):
    """Yield nothing; return aggregate counts. Holds O(1) memory per line."""
    c = Counter()
    starts, hits, exceptions, cancels = [], [], [], []
    task_ids = []
    chunks = Counter()
    peval_ms = peval_tok = eval_ms = eval_tok = total_ms = 0
    truncated = 0
    n_tokens_generated = 0
    decode_ms = 0
    first_ts = last_ts = None
    lines = 0
    prev_release = None
    open_request = None
    contexts = []
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            lines += 1
            m = TS.match(line)
            t = ts_seconds(m) if m else None
            if t is not None:
                first_ts = t if first_ts is None else first_ts
                last_ts = t
            if " W " in line[:40] or " E " in line[:40]:
                c["warnings" if " W " in line[:40] else "errors"] += 1
            if R_START.search(line):
                c["request_starts"] += 1
                starts.append(t)
                open_request = {"start": t, "mtmd": False, "hit": False}
            elif "process_mtmd" in line:
                mm = R_MTMD.search(line)
                if mm:
                    chunks[int(mm.group(1))] += 1
                c["image_encoded_requests"] += 1
                if open_request is not None:
                    open_request["mtmd"] = True
            elif "need to evaluate at least" in line:
                mh = R_HIT.search(line)
                c["full_cache_hits"] += 1
                if open_request is not None:
                    open_request["hit"] = True
                hits.append((t, int(mh.group(2)) if mh else None, int(mh.group(3)) if mh else None))
            elif R_DECODE.match(line):
                c["image_decoded"] += 1
                decode_ms += int(R_DECODE.match(line).group(1))
            elif "print_timing" in line:
                for rx, name in ((R_PEVAL, "peval"), (R_EVAL, "eval"), (R_TOTAL, "total")):
                    mm = rx.search(line)
                    if mm:
                        c[f"timing_{name}"] += 1
                        ms, tok = float(mm.group(1)), int(mm.group(2))
                        if name == "peval":
                            peval_ms += ms; peval_tok += tok
                        elif name == "eval":
                            eval_ms += ms; eval_tok += tok
                        else:
                            total_ms += ms
            elif "release:" in line and "stop processing" in line:
                mr = R_RELEASE.search(line)
                c["releases"] += 1
                if mr:
                    n_tokens_generated += int(mr.group(1))
                    truncated += int(mr.group(2))
                if open_request is not None:
                    if open_request["hit"] and not open_request["mtmd"]:
                        c["hit_without_image_then_released"] += 1
                    open_request = None
            elif "stop: cancel task" in line:
                mc = R_CANCEL.search(line)
                c["cancels"] += 1
                cancels.append({"t": t, "id_task": int(mc.group(1)) if mc else None, "line": lines})
            elif "got exception" in line:
                me = R_EXC.search(line)
                code = None
                if me:
                    try:
                        code = json.loads(me.group(1))["error"]["code"]
                    except Exception:
                        code = "?"
                c[f"server_exceptions"] += 1
                c[f"server_exception_code_{code}"] += 1
                exceptions.append({"t": t, "line": lines, "code": code})
                open_request = None
            elif "processing task, is_child" in line:
                mt = re.search(r"task (-?\d+)", line)
                if mt:
                    task_ids.append(int(mt.group(1)))
            elif R_EVICT.search(line):
                c["cache_evictions"] += 1
            elif "update:" in line[:60] or " update:" in line:
                c["cache_update_lines"] += 1
    # ---- hit context: was a hit immediately preceded by an exception (i.e., a retry)?
    exc_times = sorted(e["t"] for e in exceptions if e["t"] is not None)
    hit_after_exc = 0
    for t, _, _ in hits:
        if t is None:
            continue
        if any(0 <= t - x <= 5.0 for x in exc_times):
            hit_after_exc += 1
    # ---- exception episodes: cancels+exceptions within 30 s of each other belong to one failing request
    timeline = sorted([{"t": c_["t"], "kind": "cancel", "id_task": c_["id_task"], "line": c_["line"]} for c_ in cancels]
                      + [{"t": e["t"], "kind": "exception", "id_task": None, "line": e["line"], "code": e["code"]} for e in exceptions],
                      key=lambda x: (x["t"] is None, x["t"] or 0))
    episodes = []
    for item in timeline:
        if episodes and item["t"] is not None and episodes[-1]["t_end"] is not None and item["t"] - episodes[-1]["t_end"] <= 30:
            ep = episodes[-1]
            ep["t_end"] = item["t"]
            if item["kind"] == "exception":
                ep["attempts"] += 1
                ep["lines"].append(item["line"])
            else:
                ep["id_tasks"].append(item["id_task"])
        else:
            episodes.append({"t_start": item["t"], "t_end": item["t"], "attempts": int(item["kind"] == "exception"),
                             "id_tasks": [item["id_task"]] if item["kind"] == "cancel" else [], "lines": [item["line"]]})
    task_gaps = [[b - a for a, b in zip(ep["id_tasks"], ep["id_tasks"][1:])] for ep in episodes]
    inter = []
    for ep in episodes:
        gaps = []
        for a, b in zip(ep["id_tasks"], ep["id_tasks"][1:]):
            gaps.append(b - a)
        inter.append(gaps)
    result = {
        "lines": lines, "log_bytes": Path(path).stat().st_size,
        "first_ts_s": first_ts, "last_ts_s": last_ts,
        **{k: v for k, v in c.items()},
        "n_chunks_histogram": dict(sorted(chunks.items())),
        "generated_tokens": n_tokens_generated, "truncated_releases": truncated,
        "image_decode_ms_total": decode_ms,
        "prompt_eval_ms_total": round(peval_ms, 1), "prompt_eval_tokens": peval_tok,
        "eval_ms_total": round(eval_ms, 1), "eval_tokens": eval_tok,
        "total_time_ms_sum": round(total_ms, 1),
        "full_cache_hits_after_exception_within_5s": hit_after_exc,
        "full_cache_hits_not_preceded_by_exception": c["full_cache_hits"] - hit_after_exc,
        "exception_episodes": episodes,
        "exception_task_id_gaps": inter,
        "requests_minus_image_encoded": c["releases"] - c["image_encoded_requests"],
        "requests_minus_cache_hits": c["releases"] - c["full_cache_hits"],
        "request_starts_minus_releases": c["request_starts"] - c["releases"],
        "task_id_monotonic": all(b >= a for a, b in zip(task_ids, task_ids[1:])),
    }
    return result


def vram_audit(vram_dir):
    summary = json.loads((Path(vram_dir) / "summary.json").read_text(encoding="utf-8"))
    samples = Path(vram_dir) / "samples.jsonl"
    gaps = []
    prev = None
    n = 0
    over_250 = over_500 = over_1000 = 0
    max_gap = 0.0
    with samples.open(encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            s = json.loads(line)
            n += 1
            t = s.get("wall_ns") or s.get("time_ns") or s.get("t")
            if t is None:
                continue
            if prev is not None:
                gap = (t - prev) / 1e6
                max_gap = max(max_gap, gap)
                if gap > 250:
                    over_250 += 1
                    gaps.append({"wall_ns": t, "gap_ms": round(gap, 3)})
                if gap > 500:
                    over_500 += 1
                if gap > 1000:
                    over_1000 += 1
            prev = t
    return {"summary": {k: summary.get(k) for k in ("interval_ms", "active_samples", "idle_samples", "idle_median_bytes",
                                                     "peak_dedicated_bytes", "peak_delta_bytes", "median_interval_ms",
                                                     "max_gap_ms", "warnings", "status", "luid", "dxgi_index")},
            "recomputed": {"samples_read": n, "gaps_over_250ms": over_250, "gaps_over_500ms": over_500,
                           "gaps_over_1000ms": over_1000, "max_gap_ms": round(max_gap, 3),
                           "gaps_over_250": gaps[:20]}}


def attribute(log, rows, run, warmup_dir=None):
    """Approximate page windows from cumulative per-page ms; count requests inside each window.

    pages.jsonl has durations but no start stamps, so page k starts at
    T0 + sum(ms[0..k-1]) + k*overhead with T0 = first formal request and overhead =
    (elapsed - sum ms) / n.  Requests in the warmup prefix or in gaps stay unattributed.
    """
    n = len(rows)
    if not log or not rows:
        return None
    overhead = (run["timing"]["elapsed_s"] - sum(r["ms"] for r in rows) / 1000) / max(n, 1)
    warm = 0
    if warmup_dir and Path(warmup_dir).is_dir():
        for f in sorted(Path(warmup_dir).glob("*.json")):
            try:
                d = json.loads(f.read_text(encoding="utf8"))["res"]["parsing_res_list"]
                warm += sum(1 for b in d if b["block_label"] not in ("image", "chart", "header_image", "footer_image", "seal"))
            except Exception:
                pass
    # Re-scan only the compact marker lines to get request start times and exception times.
    starts, exc = [], []
    with open(log, encoding="utf-8", errors="replace") as f:
        for line in f:
            if "chat format:" in line or "got exception" in line or "stop: cancel task" in line:
                m = TS.match(line)
                if not m:
                    continue
                t = ts_seconds(m)
                if "chat format:" in line:
                    starts.append(t)
                else:
                    exc.append((t, "exception" if "got exception" in line else "cancel"))
    starts.sort()
    if len(starts) <= warm:
        return {"error": "not enough request starts", "warmup_requests_expected": warm, "request_starts": len(starts)}
    t0 = starts[warm]
    windows = []
    cursor = t0
    for k, r in enumerate(rows):
        start = cursor
        end = start + r["ms"] / 1000
        windows.append((start, end))
        cursor = end + overhead
    last_end = windows[-1][1]
    per_page = []
    si = 0
    import bisect
    for k, (start, end) in enumerate(windows):
        i0 = bisect.bisect_left(starts, start, si)
        i1 = bisect.bisect_left(starts, end, i0)
        si = i1
        per_page.append({"index": k, "requests": i1 - i0, "start_s": round(start - t0, 3), "end_s": round(end - t0, 3),
                         "error": rows[k]["error"], "ms": round(rows[k]["ms"], 1)})
    before = bisect.bisect_left(starts, t0)
    after = bisect.bisect_left(starts, last_end)
    req_counts = [p["requests"] for p in per_page]
    gaps = after - before - sum(req_counts)
    failed = [p for p in per_page if p["error"]]
    for p in failed:
        s, e = windows[p["index"]]
        p["exceptions_in_window"] = sum(1 for t, kind in exc if kind == "exception" and s <= t <= e)
        p["cancels_in_window"] = sum(1 for t, kind in exc if kind == "cancel" and s <= t <= e)
        p["exception_offsets_s"] = [round(t - s, 3) for t, kind in exc if kind == "exception" and s <= t <= e]
    return {"method": "cumulative per-page ms + mean inter-page overhead; T0 = first request after the warmup prefix",
            "warmup_requests_expected": warm, "warmup_requests_observed": before,
            "request_starts": len(starts), "attributed": sum(req_counts), "unattributed_before": before,
            "unattributed_after": len(starts) - after, "unattributed_in_gaps": gaps,
            "overhead_s_per_page": round(overhead, 6),
            "pages_with_zero_requests": sum(1 for c in req_counts if c == 0),
            "requests_per_page_min": min(req_counts), "requests_per_page_median": sorted(req_counts)[n // 2],
            "requests_per_page_max": max(req_counts), "failed_pages": failed}


def blocks_from_traces(run_dir, sub="trace"):
    """Per-label decomposition of parsing_res_list across all page traces (counts only)."""
    folder = Path(run_dir) / sub
    if not folder.is_dir():
        return None
    total = Counter()
    nonempty = Counter()
    boxes = 0
    pages = 0
    for f in sorted(folder.glob("*.json")):
        try:
            d = json.loads(f.read_text(encoding="utf8"))["res"]
        except Exception:
            continue
        pages += 1
        boxes += len(d.get("layout_det_res", {}).get("boxes", []))
        for b in d.get("parsing_res_list", []):
            total[b["block_label"]] += 1
            if (b.get("block_content") or "").strip():
                nonempty[b["block_label"]] += 1
    text_labels = [l for l in total if l not in ("image", "chart", "header_image", "footer_image", "seal")]
    return {"pages": pages, "layout_boxes": boxes, "blocks": sum(total.values()),
            "blocks_nonempty": sum(nonempty.values()), "blocks_empty": sum(total.values()) - sum(nonempty.values()),
            "image_type_blocks": sum(total[l] for l in ("image", "chart", "header_image", "footer_image", "seal") if l in total),
            "text_type_blocks": sum(total[l] for l in text_labels),
            "text_type_empty_content": sum(total[l] - nonempty[l] for l in text_labels),
            "by_label": dict(total.most_common()), "nonempty_by_label": dict(nonempty.most_common())}


def audit(run_dir, server_log="server.log", vram="vram"):
    run_dir = Path(run_dir)
    run = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    rows = [json.loads(l) for l in (run_dir / "pages.jsonl").read_text(encoding="utf8").splitlines() if l.strip()]
    errors = []
    if (run_dir / "errors.log").exists():
        for line in (run_dir / "errors.log").read_text(encoding="utf8").splitlines():
            m = re.match(r"(\d+) (\S+) (.*)", line)
            if m:
                errors.append({"trial": int(m.group(1)), "error": m.group(3).split("(")[0], "detail": m.group(3)[:160]})
    ms_ok = sorted(r["ms"] for r in rows if not r["error"])
    ms_all = sorted(r["ms"] for r in rows)

    def pct(a, p):
        if not a:                                   # a run with no successful attempt has no percentile
            return None
        k = (len(a) - 1) * p
        f = int(k)
        return round(a[f] + (a[min(f + 1, len(a) - 1)] - a[f]) * (k - f), 1)

    log = stream_audit(run_dir / server_log) if (run_dir / server_log).exists() else None
    mem = vram_audit(run_dir / vram) if (run_dir / vram).is_dir() else None
    attribution = attribute(run_dir / server_log, rows, run, run_dir / "warmup") if (run_dir / server_log).exists() else None
    return {
        "schema": "hd.trace.audit.v1", "run": str(run_dir.name),
        "commit": run.get("commit"), "rocm_commit": run.get("rocm_commit"), "status": run.get("status"),
        "software": run.get("software"), "runtime_origin": run.get("runtime_origin"),
        "pipeline": {k: v for k, v in run.get("pipeline", {}).items() if "dir" not in k and "url" not in k},
        "protocol": {"scope": run["protocol"]["scope"], "passes": run["protocol"]["passes"],
                     "images": len(run["protocol"]["images"]), "batch": run["protocol"]["batch"],
                     "concurrency": run["protocol"]["concurrency"], "boundary": run["protocol"]["boundary"]},
        "assets_endpoint": run.get("assets", {}).get("endpoint"),
        "server_flags": [c for c in run.get("command", []) if c.startswith("--")],
        "pages": {"attempts": len(rows), "errors": len(errors), "error_types": dict(Counter(e["error"] for e in errors)),
                  "error_rows": errors, "ms_sum": round(sum(r["ms"] for r in rows) / 1000, 3),
                  "elapsed_s": round(run["timing"]["elapsed_s"], 3),
                  "inter_page_overhead_s": round(run["timing"]["elapsed_s"] - sum(r["ms"] for r in rows) / 1000, 3),
                  "p50_ok_ms": pct(ms_ok, .5), "p95_ok_ms": pct(ms_ok, .95), "p50_all_ms": pct(ms_all, .5),
                  "p95_all_ms": pct(ms_all, .95), "percentile_method": "linear interpolation on sorted values, index (n-1)*p",
                  "fail_ms_total": round(sum(r["ms"] for r in rows if r["error"]), 3)},
        "log": log, "vram": mem, "attribution": attribution, "blocks": blocks_from_traces(run_dir),
    }
