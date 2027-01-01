"""Offline closeout audit for R006. Reads only private evidence, no model calls."""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

from scripts.r006.core import canonical, file_sha, sha

STAGES = (
    ("warmup", "warmup-01", "warmup", 0),
    ("five_first", "five-01", "five", 2),
    ("five_retry", "five-02", "retry", 2),
    ("five_extra", "five-03", "five-extra", 0),
    ("full1", "full-01", "full", 1),
    ("full2", "full-02", "full2", 0),
)
X_FEEDBACK_CHANGES = (
    {"commit": "7bb394d833387e0e57f1543d9c03fc76d97eca55", "change": "natural_empty terminal and zero-byte acceptance semantics", "executable": True, "recorder_only": False},
    {"commit": "7bb394d833387e0e57f1543d9c03fc76d97eca55", "change": "raw multimodal CLI transport for PEG compatibility requests", "executable": True, "recorder_only": False},
    {"commit": "a38b1b1e17cd170dc21ead3b43093be23dc228fc", "change": "CRLF stdout framing in CLI recovery", "executable": True, "recorder_only": False},
    {"commit": "c700333c86a03c6acc498c516b508485b61f7ebf", "change": "continue PEG recovery over all remaining obligations", "executable": True, "recorder_only": False},
)


def jload(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def jlines(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8-sig").splitlines() if line.strip()]


def utc_iso(value):
    if value is None:
        return None
    return datetime.fromtimestamp(value, timezone.utc).isoformat()


def parse_utc(text):
    return datetime.fromisoformat(text) if text else None


def slot_prefix(name):
    stem = Path(name).stem
    if stem.startswith("full2-"):
        return "full2"
    if stem.startswith("full-"):
        return "full"
    return stem.rsplit("-", 1)[0]


def ledger_summary(root):
    root = Path(root)
    slots = [p.name for p in (root / "slots").glob("*.json") if p.is_file()]
    results = [p.name for p in (root / "results").glob("*.json") if p.is_file()]
    claims = Counter(slot_prefix(n) for n in slots)
    finished = Counter(slot_prefix(n) for n in results)
    events = [json.loads(line) for line in (root / "events.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    by_stage = Counter((e.get("meta") or {}).get("stage") for e in events if e.get("event") == "claim")
    return {
        "claimed_by_prefix": dict(sorted(claims.items())),
        "finished_by_prefix": dict(sorted(finished.items())),
        "unique_claimed_slots": len(set(slots)),
        "claim_events": sum(1 for e in events if e.get("event") == "claim"),
        "finish_events": sum(1 for e in events if e.get("event") == "finish"),
        "claim_events_by_meta_stage": dict(sorted(by_stage.items(), key=lambda kv: str(kv[0]))),
        "total_claimed": len(slots),
        "total_finished": len(results),
    }


def trace_case(tr):
    primary = tr.get("primary") or {}
    resolved = tr.get("resolved") or {}
    rec = (tr.get("extra") or {}).get("recovery") or {}
    details = rec.get("region_details") or {}
    return {
        "case": tr.get("case"),
        "terminal": tr.get("terminal"),
        "action": tr.get("action"),
        "primary_boxes": primary.get("boxes"),
        "primary_obligations": primary.get("obligation_count"),
        "primary_states": dict(sorted(Counter((primary.get("regions") or {}).values()).items())),
        "resolved_methods": dict(sorted(Counter(v.get("method") for v in resolved.values()).items())),
        "compat_calls": sum(1 for d in details.values() if d.get("method") == "compat"),
        "compat_generated_tokens": sum(int(d.get("cli_generated_tokens") or 0) for d in details.values() if d.get("method") == "compat"),
        "compat_replacement_chars": sum(int(d.get("replacement_chars") or 0) for d in details.values() if d.get("method") == "compat"),
        "recovery_error": (tr.get("extra") or {}).get("recovery_error"),
        "capture_sha256": tr.get("capture_sha256"),
        "md_sha256": tr.get("md_sha256"),
    }


def stage_traces(stage_dir):
    stage_dir = Path(stage_dir)
    traces = {}
    for path in stage_dir.glob("*/trace.json"):
        tr = jload(path)
        if tr.get("uid"):
            traces[tr["uid"]] = tr
    return traces


def request_summary(stage_dir, traces):
    path = Path(stage_dir) / "events.jsonl"
    if not path.is_file():
        return None
    events = jlines(path)
    req = [e for e in events if e.get("stage") == "request" and e.get("state") == "begin"]
    primary_req = sum(1 for e in req if e.get("trial", 1) == 1)
    retried = sum(1 for e in req if (e.get("attempt") or 1) > 1)
    skipped = sum(1 for e in events if e.get("stage") == "request" and e.get("state") == "skipped")
    primary_pegs = sum(sum(1 for state in ((tr.get("primary") or {}).get("regions") or {}).values() if state == "peg500") for tr in traces.values())
    resume_calls = sum(1 for tr in traces.values() for v in (tr.get("resolved") or {}).values() if v.get("method") == "resume")
    success_compat = sum(1 for tr in traces.values() for v in (tr.get("resolved") or {}).values() if v.get("method") == "compat")
    recovery_http = (len(req) - primary_req) + resume_calls
    total_http = primary_req + recovery_http
    total_calls = total_http + primary_pegs
    return {
        "event_requests": len(req),
        "primary_event_requests": primary_req,
        "retry_attempts_gt1": retried,
        "request_skipped_events": skipped,
        "recovery_http_requests": recovery_http,
        "resume_http_calls": resume_calls,
        "compat_cli_calls_inferred": primary_pegs,
        "compat_cli_successes": success_compat,
        "total_http_requests": total_http,
        "total_generation_calls": total_calls,
        "extra_generation_calls_beyond_primary": total_calls - primary_req,
        "response_ok_events": sum(1 for e in events if e.get("stage") == "response" and e.get("state") == "ok"),
        "response_error_events": sum(1 for e in events if e.get("stage") == "response" and e.get("state") == "error"),
        "terminal_ok_events": sum(1 for e in events if e.get("stage") == "terminal" and e.get("state") == "ok"),
        "terminal_error_events": sum(1 for e in events if e.get("stage") == "terminal" and e.get("state") == "error"),
        "note": "CLI compat and resumed PEG calls are not request-begin events; counted from trace receipts. Full-page/expanded recovery HTTP requests are in the event log.",
    }


def stage_audit(judge_root, stage_dir_name, prefix, exit_code):
    judge_root = Path(judge_root)
    d = judge_root / stage_dir_name
    traces = stage_traces(d)
    pages_path = d / "pages.jsonl"
    rows = jlines(pages_path) if pages_path.is_file() else [traces[uid] for uid in sorted(traces)]
    final_terminals = Counter(r.get("terminal") for r in rows)
    return {
        "stage": stage_dir_name,
        "ledger_prefix": prefix,
        "exit_code": exit_code,
        "pages_final": len(rows),
        "traces": len(traces),
        "final_terminal_counts": dict(sorted(final_terminals.items())),
        "final_case_counts": dict(sorted(Counter(r.get("case") for r in rows).items())),
        "final_action_counts": dict(sorted(Counter(r.get("action") for r in rows).items())),
        "requests": request_summary(d, traces),
        "cases": [trace_case(traces.get(r.get("uid")) or r) for r in rows if r.get("case") != "OK"],
    }


def group_summary(rows):
    sources = {r["source"] for r in rows}
    correct = {r["source"] for r in rows if r["a"] == "C"}
    tables = {}
    for r in rows:
        tables[(r["source"], r["table"])] = (r["exact_a"], r["exact_b"])
    exact_sources = {k[0] for k, v in tables.items() if v[0]}
    return {
        "rows": len(rows),
        "tables": len(tables),
        "source_groups_total": len(sources),
        "source_groups_with_original_correct_cells": len(correct),
        "source_groups_with_original_exact_tables": len(exact_sources),
        "one_sided_95_cell_sources": (1.0 - 0.05 ** (1.0 / len(correct))) if correct else None,
        "one_sided_95_table_sources": (1.0 - 0.05 ** (1.0 / len(exact_sources))) if exact_sources else None,
    }


def multiset_extra(gt_counter, pred_counter, correct, span_gt=None, span_pred=None):
    loose_pairs = sum(min(gt_counter[v], pred_counter[v]) for v in set(gt_counter) | set(pred_counter))
    loose_extra = loose_pairs - correct
    ambiguous_pairs = sum(min(gt_counter[v], pred_counter[v]) for v in set(gt_counter) | set(pred_counter)
                          if gt_counter[v] > 1 or pred_counter[v] > 1)
    return {"pairs": loose_pairs, "extra": loose_extra, "ambiguous_pairs": ambiguous_pairs}


def headroom_audit(judge_root, gt_path, p0r_dir):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from scripts.r006 import table_judge as tj
    judge_root = Path(judge_root)
    gt_path = Path(gt_path)
    if tj.sha_file(gt_path) != tj.GT_SHA:
        raise ValueError("official GT digest mismatch")
    plan = jload(judge_root / "full-02-plan.json")
    manifest = {r["uid"]: r for r in jload(judge_root / "plan" / "private.json")}
    gt_rows = jload(gt_path)
    gt_by_name = {Path(r["page_info"]["image_path"].replace("\\", "/")).name: r for r in gt_rows}
    index = tj.load_event_index(judge_root / "full-02")
    out = {}
    for split in ("Z", "H", "L", "Adapt"):
        out[split] = {
            "gt_tables": 0, "valid_gt_grid": 0, "matched": 0, "unmatched": 0, "pred_tables": 0,
            "extra_pred": 0, "mapping_bad_pages": 0, "pairs_cells": 0, "correct_cells": 0,
            "missing_cell_strings": 0, "excess_cell_strings": 0, "loose_extra": 0,
            "loose_full_tables": 0, "span_extra": 0, "span_full_tables": 0,
            "row_span_extra": 0, "row_span_full_tables": 0, "unique_extra": 0, "ambiguous_extra": 0,
            "text_only_wrong_cells": 0, "span_wrong_cells": 0, "missing_anchor_wrong_cells": 0,
            "unmatched_gt_cells": 0, "invalid_pred_grid": 0, "pred_extra_anchors": 0,
            "tables_with_extra_anchors": 0, "table_first_failure": {},
        }
    for uid in plan["order"]:
        ref = manifest[uid]
        split = ref.get("split")
        if split not in out:
            continue
        s = out[split]
        evidence = judge_root / "full-02"
        trace = jload(evidence / uid / "trace.json")
        events = tj.primary_events(evidence, uid, index)
        blocks = tj.parsed_blocks(evidence, uid, events)
        if blocks is None:
            raise ValueError("parsed blocks missing for a judged page")
        table_blocks = [b for b in blocks if b.get("label") == "table"]
        s["pred_tables"] += len(table_blocks)
        gt_row = gt_by_name[Path(trace["name"]).name]
        gt_tables = tj._gt_table_entries(gt_row)
        s["gt_tables"] += len(gt_tables)
        md_tables = tj.extract_html_tables((Path(p0r_dir) / (Path(trace["name"]).stem + ".md")).read_text(encoding="utf-8", errors="replace"))
        mapping_bad = len(md_tables) != len(table_blocks)
        if mapping_bad:
            s["mapping_bad_pages"] += 1
        gt_polys = [t["points"] for t in gt_tables]
        pred_polys = [tj.points_from_geometry(b.get("quad") or b.get("polygon_points") or b.get("bbox")) for b in table_blocks]
        matches, unmatched_g, unmatched_p = tj.match_tables(gt_polys, pred_polys)
        s["matched"] += len(matches)
        s["unmatched"] += len(unmatched_g)
        s["extra_pred"] += len(unmatched_p)
        by_gt = {i: j for i, j, _ in matches}
        for gi, gt in enumerate(gt_tables):
            grid = gt["grid"]
            if grid is None:
                continue
            s["valid_gt_grid"] += 1
            pred_idx = by_gt.get(gi)
            pred = None
            if pred_idx is not None and not mapping_bad and pred_idx < len(md_tables):
                pred = tj.parse_table_html(md_tables[pred_idx])
            fail = "exact"
            if pred is None:
                s["unmatched_gt_cells"] += len(grid["anchors"])
                s["invalid_pred_grid"] += 1
                fail = "gt_unmatched_no_pred_grid"
                s["table_first_failure"][fail] = s["table_first_failure"].get(fail, 0) + 1
                continue
            cmp = tj.compare_grid(grid, pred)
            correct = sum(1 for v in cmp["states"].values() if v == "C")
            s["pairs_cells"] += len(grid["anchors"])
            s["correct_cells"] += correct
            s["pred_extra_anchors"] += cmp["extra_anchors"]
            s["tables_with_extra_anchors"] += int(cmp["extra_anchors"] > 0)
            missing_anchor = span_bad = text_bad = 0
            for key, gc in grid["anchors"].items():
                if cmp["states"][key] == "C":
                    continue
                pc = pred["anchors"].get(key)
                if pc is None:
                    missing_anchor += 1
                elif pc["rowspan"] != gc["rowspan"] or pc["colspan"] != gc["colspan"]:
                    span_bad += 1
                else:
                    text_bad += 1
            s["missing_anchor_wrong_cells"] += missing_anchor
            s["span_wrong_cells"] += span_bad
            s["text_only_wrong_cells"] += text_bad
            if not cmp["exact"]:
                if cmp["extra_anchors"] > 0:
                    fail = "extra_pred_anchors"
                elif missing_anchor:
                    fail = "missing_pred_anchor"
                elif span_bad:
                    fail = "span_mismatch"
                else:
                    fail = "text_mismatch"
                s["table_first_failure"][fail] = s["table_first_failure"].get(fail, 0) + 1
            else:
                s["table_first_failure"]["exact"] = s["table_first_failure"].get("exact", 0) + 1
            def values(cells):
                return Counter(tj.norm_text(c["text"]) for c in cells)
            gv, pv = values(grid["cells"]), values(pred["cells"])
            loose_pairs = sum(min(gv[v], pv[v]) for v in set(gv) | set(pv))
            loose_extra = loose_pairs - correct
            s["loose_extra"] += loose_extra
            s["loose_full_tables"] += int(loose_pairs == len(grid["anchors"]) and cmp["extra_anchors"] == 0)
            s["missing_cell_strings"] += sum(max(0, gv[v] - pv[v]) for v in set(gv) | set(pv))
            s["excess_cell_strings"] += sum(max(0, pv[v] - gv[v]) for v in set(gv) | set(pv))
            amb_pairs = sum(min(gv[v], pv[v]) for v in set(gv) | set(pv) if gv[v] > 1 or pv[v] > 1)
            amb_correct = sum(1 for k, gc in grid["anchors"].items() if cmp["states"][k] == "C"
                              and (gv[tj.norm_text(gc["text"])] > 1 or pv[tj.norm_text(gc["text"])] > 1))
            amb_extra = max(0, amb_pairs - amb_correct)
            s["ambiguous_extra"] += amb_extra
            s["unique_extra"] += max(0, loose_extra - amb_extra)
            gs = Counter((tj.norm_text(x["text"]), x["rowspan"], x["colspan"]) for x in grid["cells"])
            ps = Counter((tj.norm_text(x["text"]), x["rowspan"], x["colspan"]) for x in pred["cells"])
            sp_pairs = sum(min(gs[k], ps[k]) for k in set(gs) | set(ps))
            s["span_extra"] += max(0, sp_pairs - correct)
            s["span_full_tables"] += int(sp_pairs == len(grid["anchors"]) and cmp["extra_anchors"] == 0)
            gr = Counter((x["row"], tj.norm_text(x["text"]), x["rowspan"], x["colspan"]) for x in grid["cells"])
            pr = Counter((x["row"], tj.norm_text(x["text"]), x["rowspan"], x["colspan"]) for x in pred["cells"])
            rp = sum(min(gr[k], pr[k]) for k in set(gr) | set(pr))
            s["row_span_extra"] += max(0, rp - correct)
            s["row_span_full_tables"] += int(rp == len(grid["anchors"]) and cmp["extra_anchors"] == 0)
    totals = {k: sum(int(v) for v in [out[s].get(k, 0) for s in out]) for k in out["Z"] if not isinstance(out["Z"][k], dict)}
    table_first = Counter()
    for split in out:
        table_first.update(out[split]["table_first_failure"])
    totals["table_first_failure"] = dict(sorted(table_first.items()))
    return {"splits": out, "research_totals": totals}


def trace_file_audit(judge_root):
    judge_root = Path(judge_root)
    plan = jload(judge_root / "full-02-plan.json")
    order = plan["order"]
    evidence = judge_root / "full-02"
    p0r_dir = judge_root / "sealed-full2" / "P0R"
    pages = jlines(evidence / "pages.jsonl")
    identity = eq = export_eq = 0
    identity_digest = hashlib.sha256()
    for row in pages:
        uid = row["uid"]
        stem = Path(row["name"]).stem
        p0, p0r, exported = evidence / uid / "P0.md", evidence / uid / "P0R.md", p0r_dir / (stem + ".md")
        if row.get("action") == "identity" and row.get("terminal") == "ok":
            identity += 1
            if p0.is_file() and p0r.is_file() and p0.read_bytes() == p0r.read_bytes():
                eq += 1
            identity_digest.update((uid + ":" + str(row.get("md_sha256")) + "\n").encode("utf-8"))
        if p0r.is_file() and exported.is_file() and p0r.read_bytes() == exported.read_bytes():
            export_eq += 1
    uid = order[137]
    d = evidence / uid
    receipt = jload(d / "repair-receipt.json")
    trace = jload(d / "trace.json")
    regions = sorted(receipt["corrected"]["raw_results_regions"], key=lambda r: int(r[1:]))
    shas = receipt["corrected"]["response_sha256_by_region"]
    events = jlines(d / "repaired-events.jsonl")
    req = {}
    duplicates = []
    responses = 0
    for e in events:
        if e.get("stage") == "request" and e.get("state") == "begin":
            if e.get("request_id") in req:
                duplicates.append(e.get("request_id"))
            req[e.get("request_id")] = e.get("regions")
        if e.get("stage") == "response" and e.get("state") == "ok":
            responses += 1
    covered = sorted([r for rs in req.values() for r in rs], key=lambda r: int(r[1:]))
    return {
        "identity_pages": identity,
        "identity_p0_equals_p0r": eq,
        "sealed_export_matches_p0r_pages": export_eq,
        "total_pages": len(pages),
        "identity_uid_md_digest": identity_digest.hexdigest(),
        "page138": {
            "regions": len(regions),
            "unique_response_hashes": len(set(shas.values())),
            "trace_resolved_regions": len(trace.get("resolved") or {}),
            "trace_region_set_equal": sorted((trace.get("resolved") or {}).keys(), key=lambda r: int(r[1:])) == regions,
            "repaired_request_begins": len(req),
            "unique_request_ids": len(set(req)),
            "response_ok_events": responses,
            "duplicate_request_ids": duplicates,
            "all_regions_covered": covered == regions,
            "all_nonempty": all(v.get("nonempty") for v in (trace.get("resolved") or {}).values()),
            "response_files": len(list(d.glob("response-r*.json"))),
            "region_response_map_sha256": sha(json.dumps({r: shas[r] for r in regions}, sort_keys=True, separators=(",", ":")).encode("utf-8")),
            "capture_sha256": trace.get("capture_sha256"),
            "md_sha256": trace.get("md_sha256"),
        },
    }


def timing_audit(judge_root):
    judge_root = Path(judge_root)
    evidence = judge_root / "full-02"
    run = jload(evidence / "run.json")
    inc = jload(judge_root / "full-02-incident.json")
    cont = run["continuations"][-1]
    pages = jlines(evidence / "pages.jsonl")
    def pct(values, q):
        vals = sorted(values)
        return vals[max(0, int((q * len(vals) + 0.999999)) - 1)]
    def seg(rows):
        vals = [float(r.get("ms") or 0) + float(r.get("recovery_ms") or 0) for r in rows]
        return {"pages": len(vals), "sum_ms": sum(vals), "mean_ms": sum(vals) / len(vals) if vals else None,
                "p50_ms": pct(vals, .50) if vals else None, "p95_ms": pct(vals, .95) if vals else None,
                "max_ms": max(vals) if vals else None}
    first_mem = jload(evidence / "sampler.log") if (evidence / "sampler.log").is_file() else None
    cont_mem = jload(evidence / "continuation-01" / "sampler.log") if (evidence / "continuation-01" / "sampler.log").is_file() else None
    def mem(m):
        if not m:
            return None
        span = (m["active_last_wall_ns"] - m["active_first_wall_ns"]) / 1e9
        return {"active_samples": m.get("active_samples"), "active_span_s": span,
                "median_interval_ms": m.get("median_interval_ms"), "max_gap_ms": m.get("max_gap_ms"),
                "nominal_interval_coverage": (m["active_samples"] * m["median_interval_ms"] / 1000.0 / span) if span else None,
                "peak_bytes": m.get("peak_dedicated_bytes"), "peak_MiB": m.get("peak_dedicated_bytes", 0) / 1048576.0,
                "idle_median_bytes": m.get("idle_median_bytes"), "idle_median_MiB": m.get("idle_median_bytes", 0) / 1048576.0,
                "warnings": m.get("warnings")}
    t0, t1 = parse_utc(cont["started_utc"]), parse_utc(cont["finished_utc"])
    wall = (t1 - t0).total_seconds()
    return {
        "initial_started_utc": run.get("started_utc"),
        "initial_stopped_utc": inc.get("stopped_utc"),
        "initial_wall_s": (parse_utc(inc.get("stopped_utc")) - parse_utc(run.get("started_utc"))).total_seconds(),
        "continuation_started_utc": cont.get("started_utc"),
        "continuation_finished_utc": cont.get("finished_utc"),
        "continuation_timestamp_wall_s": wall,
        "continuation_elapsed_s": cont.get("elapsed_s"),
        "continuation_post_timer_s": wall - cont.get("elapsed_s"),
        "continuation_timer_note": "elapsed_s is perf_counter around capture; finished_utc is written after commit/model/config re-fingerprint verification (capture.py lines 1001-1019).",
        "first138": {"timing": seg(pages[:138]), "memory": mem(first_mem)},
        "remaining1513": {"timing": seg(pages[138:]), "memory": mem(cont_mem)},
        "whole_run_sampling_continuous": False,
        "observed_peak_MiB_across_segments": max((mem(first_mem) or {}).get("peak_MiB", 0), (mem(cont_mem) or {}).get("peak_MiB", 0)),
    }


def score_audit(judge_root):
    judge_root = Path(judge_root)
    out = {}
    for arm in ("P0R", "V0"):
        card = jload(judge_root / f"full2-{arm}-card.json")
        run = jload(judge_root / f"full2-{arm}-run.json")
        ad = judge_root / f"full2-{arm}-artifacts"
        summary_path = next(ad.glob("*run_summary.json"))
        artifact_summary = jload(summary_path)
        stage = artifact_summary.get("stage_execution") or {}
        metrics = card.get("results") or {}
        out[arm] = {
            "card_sha256": file_sha(judge_root / f"full2-{arm}-card.json"),
            "status": card.get("status"),
            "page_count": metrics.get("page_count"),
            "sample_counts": metrics.get("sample_counts"),
            "quick_match_timeout_count": metrics.get("quick_match_timeout_count"),
            "six_metrics": metrics.get("six_metrics"),
            "overall_source": metrics.get("overall_source"),
            "computed_overall": metrics.get("computed_overall"),
            "warnings": metrics.get("warnings"),
            "protocol": card.get("protocol"),
            "run_exit_code": run.get("exit_code"),
            "run_started_utc": run.get("started"),
            "run_finished_utc": run.get("finished"),
            "predictions_sha256": (card.get("inputs") or {}).get("predictions_sha256"),
            "stats_sha256": (card.get("inputs") or {}).get("stats_sha256"),
            "stage_execution": stage,
            "artifact_run_summary_sha256": file_sha(summary_path),
            "runtime_environment": {
                "os": (((artifact_summary.get("runtime_environment") or {}).get("system") or {}).get("os_release") or {}).get("PRETTY_NAME"),
                "python": ((artifact_summary.get("runtime_environment") or {}).get("system") or {}).get("python_version"),
                "packages": artifact_summary.get("runtime_environment", {}).get("python_packages"),
            },
        }
    a = next((judge_root / "full2-P0R-artifacts").glob("*metric_result.json")).read_bytes()
    b = next((judge_root / "full2-V0-artifacts").glob("*metric_result.json")).read_bytes()
    sa = next((judge_root / "full2-P0R-artifacts").glob("*stage_execution.json")).read_bytes()
    sb = next((judge_root / "full2-V0-artifacts").glob("*stage_execution.json")).read_bytes()
    ra = next((judge_root / "full2-P0R-artifacts").glob("*run_summary.json")).read_text(encoding="utf-8")
    rb = next((judge_root / "full2-V0-artifacts").glob("*run_summary.json")).read_text(encoding="utf-8")
    adapt = jload(judge_root / "full2-adapt-lock.json")
    return {"by_arm": out,
            "metric_result_identical": a == b,
            "stage_execution_identical": sa == sb,
            "run_summary_differs_only_save_name": (ra.replace("r006_full2_P0R_pred", "ARM") == rb.replace("r006_full2_V0_pred", "ARM")),
            "vstar": adapt.get("vstar"),
            "adapt_budget": adapt.get("budget")}


def group_audit(judge_root):
    judge_root = Path(judge_root)
    paths = {
        "Z": judge_root / "full2-table-judge-Z-03" / "aligned-V0-Z.jsonl",
        "H": judge_root / "full2-table-judge-HL-01" / "aligned-V0-H.jsonl",
        "L": judge_root / "full2-table-judge-HL-01" / "aligned-V0-L.jsonl",
        "Adapt": judge_root / "full2-table-judge-Adapt-01" / "aligned-V0-Adapt.jsonl",
    }
    manifest = jload(judge_root / "plan" / "private.json")
    groups = defaultdict(set)
    for row in manifest:
        groups[row["group"]].add(row["split"])
    return {split: group_summary(jlines(path)) for split, path in paths.items()} | {
        "independence": {"manifest_sources": len(groups), "sources_in_more_than_one_split": sum(1 for v in groups.values() if len(v) > 1),
                         "basis": "fixed 933-source manifest; each source appears in exactly one split"}}


def arm_audit(judge_root):
    judge_root = Path(judge_root)
    rows = jlines(judge_root / "full2-offline-arms-01" / "table_records.jsonl")
    by = defaultdict(list)
    for row in rows:
        by[row["arm"]].append(row)
    summary = jload(judge_root / "full2-offline-arms-01" / "run_summary.json")
    out = {"table_instances": len(by.get("P0", [])), "arms": {}, "run_errors": summary.get("errors"),
           "params_by_arm": summary.get("params_by_arm"), "defaults": summary.get("table_arms_defaults")}
    for arm, rs in by.items():
        rejects = Counter(r.get("reject_reason") for r in rs if r.get("reject_reason"))
        decs = [r.get("decision") or {} for r in rs]
        out["arms"][arm] = {
            "records": len(rs),
            "changed": sum(1 for r in rs if r.get("changed")),
            "exceptions": sum(1 for r in rs if r.get("exception")),
            "skipped": sum(1 for r in rs if r.get("skipped")),
            "model_calls": sum(int(r.get("model_calls") or 0) for r in rs),
            "reject_reasons": dict(rejects.most_common(8)),
            "abstain_none": sum(1 for r in rs if r.get("abstain") is None),
            "with_actions": sum(1 for d in decs if d.get("actions")),
            "decision_reasons": dict(Counter(d.get("reason") for d in decs if d.get("reason")).most_common(12)),
            "candidates_generated": sum(int(d.get("candidates_generated") or 0) for d in decs),
            "accepted_candidates": sum(len(d.get("accepted") or []) for d in decs),
            "b_checks_failed": sum(1 for r in rs if r.get("b_checks") and not r["b_checks"].get("ok")),
            "glyph_checks": sum(1 for r in rs if r.get("glyph_checks")),
        }
    # B/F/V/F+recheck/V0 share the two failed B-check candidates.
    b_fail = [r for r in by.get("B", []) if r.get("b_checks") and not r["b_checks"].get("ok")]
    out["b_failure_detail"] = {
        "tables": len(b_fail),
        "tables_with_width": sum(1 for r in b_fail if any(x.startswith("width:") for x in r["b_checks"]["reasons"])),
        "tables_with_clusters": sum(1 for r in b_fail if any(x.startswith("clusters:") for x in r["b_checks"]["reasons"])),
        "width_components": sum(sum(1 for x in r["b_checks"]["reasons"] if x.startswith("width:")) for r in b_fail),
        "cluster_components": sum(sum(1 for x in r["b_checks"]["reasons"] if x.startswith("clusters:")) for r in b_fail),
    }
    d_records = by.get("D", [])
    glyph_only = ("free_score_gap", "free_path_missing", "constrained_path_missing", "low_mean_similarity",
                  "proposed_permutation_unscoreable", "not_best_permutation", "small_permutation_margin",
                  "too_many_moved_cells", "row_alignment")
    d_tables = 0
    d_verifications = 0
    for r in d_records:
        rc = (r.get("decision") or {}).get("reject_counts") or {}
        keys = [k for k in rc if any(g in k for g in glyph_only)]
        if keys:
            d_tables += 1
        d_verifications += sum(rc[k] for k in keys)
    out["d_glyph_reach"] = {"tables": d_tables, "candidate_verifications_rejected": d_verifications,
                            "accepted": 0, "candidate_generation_total": out["arms"].get("D", {}).get("candidates_generated")}
    # Structural summaries only for the two changed tables.
    changed = [r for r in rows if r.get("changed")]
    out["changed_proposals"] = []
    for r in changed:
        if len(out["changed_proposals"]) >= 2:
            break
        if r["arm"] != "P2":
            continue
        out["changed_proposals"].append({"arm": r["arm"], "decision": r.get("decision"), "input_sha256": r.get("input_sha256"),
                                         "output_sha256": r.get("output_sha256"), "input_otsl_bytes": len(r.get("input_otsl", "").encode()),
                                         "output_otsl_bytes": len(r.get("output_otsl", "").encode())})
    out["all_frozen_arms_no_model_calls"] = all(v["model_calls"] == 0 for v in out["arms"].values())
    return out


def glyph_metadata(repo_root):
    sys.path.insert(0, str(Path(repo_root)))
    from scripts.r006 import glyph_backend as gb, table_arms
    bank = gb.get_bank()
    params = table_arms.GLYPH_PARAMS
    return {
        "backend": "scripts.r006.glyph_backend.TemplateBank (gradient histograms + density, no network, no ML framework)",
        "code_file_sha256": file_sha(Path(repo_root) / "scripts" / "r006" / "glyph_backend.py"),
        "params": params,
        "params_sha256": sha(canonical(params)),
        "d_params": table_arms.D_PARAMS,
        "d_params_sha256": sha(canonical(table_arms.D_PARAMS)),
        "font_count": len(bank.font_records),
        "font_names": [r["name"] for r in bank.font_records],
        "font_record_bytes_sha256": sha(canonical(bank.font_records)),
        "supported_chars": len(bank.chars),
        "available_chars": len(bank.by_char),
        "template_count": sum(len(v) for v in bank.by_char.values()),
        "sizes": list(bank.sizes),
        "max_group": params.get("max_group"),
        "pixel_perturbation_negative_control": None,
        "pixel_perturbation_reason": "No pixel-perturbation negative control was recorded in the sealed R006 evidence or tests; only synthetic positive/reversed-proposal tests exist.",
    }


def z_visibility_audit(judge_root):
    judge_root = Path(judge_root)
    attempts = []
    for name in ("full2-table-judge-Z-01", "full2-table-judge-Z-02", "full2-table-judge-Z-03"):
        d = judge_root / name
        summary_path = d / "summary.json"
        item = {"name": name, "exists": summary_path.is_file()}
        if summary_path.is_file():
            s = jload(summary_path)
            item.update({
                "summary_sha256": file_sha(summary_path),
                "summary_mtime_utc": utc_iso(summary_path.stat().st_mtime),
                "changed_vs_P0R_by_arm": {a: (v.get("paired") or {}).get("changed_vs_P0R") for a, v in ((s.get("slices") or {}).get("Z") or {}).get("arms", {}).items()},
                "abstentions_by_arm": {a: (v.get("paired") or {}).get("abstentions") for a, v in ((s.get("slices") or {}).get("Z") or {}).get("arms", {}).items()},
                "changed_cell_instances_by_arm": {a: v.get("changed_cell_instances") for a, v in ((s.get("slices") or {}).get("Z") or {}).get("arms", {}).items()},
                "core_metrics": {a: {k: v.get(k) for k in ("zg_position", "zg_table", "zg_bind", "cells", "exact_tables")}
                                 for a, v in ((s.get("slices") or {}).get("Z") or {}).get("arms", {}).items()},
            })
        attempts.append(item)
    if attempts[0]["exists"] and attempts[2]["exists"]:
        core = attempts[0]["core_metrics"] == attempts[2]["core_metrics"]
        attempts_diff = attempts[0]["summary_sha256"] != attempts[2]["summary_sha256"]
        visibility = {
            "z01_summary_visible": True,
            "z01_mtime_utc": attempts[0]["summary_mtime_utc"],
            "z02_mtime_utc": attempts[1].get("summary_mtime_utc"),
            "z03_mtime_utc": attempts[2]["summary_mtime_utc"],
            "core_metrics_equal_z01_z03": core,
            "summary_changed_z01_to_z03": attempts_diff,
            "judge_changed_after_first_visible_z": attempts_diff,
            "changed_cell_artifact": {"z01_all_arms_changed_cell_instances": attempts[0]["changed_cell_instances_by_arm"],
                                      "z03_all_arms_changed_cell_instances": attempts[2]["changed_cell_instances_by_arm"]},
            "isolation_certified": False,
            "reason": "Z-01 summary/log exposed Z metrics before Z-02/Z-03 and before the recorded Z lock; changed-cell attribution changed after Z-01 (all arms 72 changed cells / 1 changed table vs 0 after); no read-access log exists to prove the developer did not see Z-01.",
        }
    else:
        visibility = {"isolation_certified": False, "reason": "Z attempt summaries incomplete"}
    lock = jload(judge_root / "full2-z-summary-lock.json")
    adapt = jload(judge_root / "full2-adapt-lock.json")
    return {"attempts": attempts, "visibility": visibility,
            "z_summary_lock_mtime_utc": utc_iso((judge_root / "full2-z-summary-lock.json").stat().st_mtime),
            "z_summary_lock_sha256": file_sha(judge_root / "full2-z-summary-lock.json"),
            "adapt_feedback_start_utc": adapt.get("adapt_feedback_start_utc"),
            "adapt_locked_utc": adapt.get("locked_utc"),
            "adaptation_wall_seconds": adapt.get("adaptation_wall_seconds"),
            "visible_z_to_vstar_lock_seconds": (parse_utc(adapt.get("locked_utc")) - parse_utc(attempts[0].get("summary_mtime_utc"))).total_seconds() if attempts[0].get("summary_mtime_utc") else None,
            "z_summary_lock_equals_adapt_feedback_start": abs((judge_root / "full2-z-summary-lock.json").stat().st_mtime - parse_utc(adapt.get("adapt_feedback_start_utc")).timestamp()) < 0.001}


def timeline(judge_root):
    judge_root = Path(judge_root)
    files = {
        "manifest_config_fingerprint": judge_root / "fingerprint.json",
        "p0r_card": judge_root / "full2-P0R-card.json",
        "baseline_gate": judge_root / "full2-baseline-gate.json",
        "arms_lock": judge_root / "full2-offline-arms-01-lock.json",
        "v0_card": judge_root / "full2-V0-card.json",
        "z01_summary": judge_root / "full2-table-judge-Z-01" / "summary.json",
        "z02_summary": judge_root / "full2-table-judge-Z-02" / "summary.json",
        "z03_summary": judge_root / "full2-table-judge-Z-03" / "summary.json",
        "z_summary_lock": judge_root / "full2-z-summary-lock.json",
        "adapt_summary": judge_root / "full2-table-judge-Adapt-01" / "summary.json",
        "adapt_lock": judge_root / "full2-adapt-lock.json",
        "hl_summary": judge_root / "full2-table-judge-HL-01" / "summary.json",
        "three_metrics": judge_root / "full2-three-metrics.json",
        "metrics_judge": judge_root / "full2-metrics-judge-report.json",
    }
    return {k: utc_iso(v.stat().st_mtime) if v.exists() else None for k, v in files.items()}


def x_feedback(judge_root):
    jr = Path(judge_root)
    runs = {name: jload(jr / name / "run.json") for name in ("five-01", "five-02", "five-03")}
    feedback_end = parse_utc(runs["five-03"]["finished_utc"])
    first_finish = parse_utc(runs["five-01"]["finished_utc"])
    return {
        "page_slots": 15,
        "rounds": {name: {"started_utc": r.get("started_utc"), "finished_utc": r.get("finished_utc"), "elapsed_s": r.get("elapsed_s")} for name, r in runs.items()},
        "first_failure_to_passing_finish_wall_s": (feedback_end - first_finish).total_seconds(),
        "three_round_process_wall_s": sum(float(r.get("elapsed_s") or 0) for r in runs.values()),
        "executable_changes": list(X_FEEDBACK_CHANGES),
        "executable_change_count": len(X_FEEDBACK_CHANGES),
        "prereg_only_change": {"commit": "cae48c71857082ed1bd56f24cec976d079d7030c", "change": "record recovery-v2 and natural-empty handling in preregistration", "executable": False},
        "extra_generation_calls_beyond_primary": 25,
        "total_generation_calls_three_rounds": 35 + 35 + 48,
        "table_strategy_modifications_from_x_feedback": 0,
        "recorder_only_fixes_from_x_feedback": 0,
        "full_incident_recorder_changes_not_x_feedback": ["874145d2ea2444c74a45be03d32bc88eb3b2a3ad", "8163387bd2eefc690bad4447ca537205ed1cff30"],
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--judge-root", type=Path, required=True)
    ap.add_argument("--gt", type=Path)
    ap.add_argument("--p0r-dir", type=Path)
    ap.add_argument("--repo-root", type=Path, default=Path(__file__).resolve().parents[2])
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    J = args.judge_root
    ledger = ledger_summary(J / "ledger")
    stages = [stage_audit(J, d, prefix, code) for _, d, prefix, code in STAGES]
    out = {
        "schema": "hd.r006.closeout.v1",
        "scope": "offline-only closeout audit; no model calls, no scoring, no state mutation",
        "platform": platform.platform(),
        "ledger": ledger,
        "stages": stages,
        "budget": {
            "actual_total_page_slots": ledger["total_claimed"],
            "previous_report_claim": 1854,
            "correction": ledger["total_claimed"] - 1854,
            "authorized_total_cap": 3320,
            "stage_breakdown": {"warmup": 3, "five_first": 5, "five_retry": 5, "five_extra": 5, "full1": 180, "full2": 1651},
            "full1_unclaimed_never_run": 1471,
        },
        "five_and_full2_cases": {d: next(s for s in stages if s["stage"] == d)["cases"] for d in ("five-01", "five-02", "five-03", "full-02")},
        "timing": timing_audit(J),
        "scores": score_audit(J),
        "groups": group_audit(J),
        "identity": trace_file_audit(J),
        "arms": arm_audit(J),
        "glyph": glyph_metadata(args.repo_root),
        "z_visibility": z_visibility_audit(J),
        "timeline": timeline(J),
        "x_feedback": x_feedback(J),
    }
    if args.gt and args.p0r_dir:
        out["headroom"] = headroom_audit(J, args.gt, args.p0r_dir)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(out, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print("wrote", args.out)


if __name__ == "__main__":
    main()
