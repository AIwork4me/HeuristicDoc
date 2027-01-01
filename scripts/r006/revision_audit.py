"""R006 post-review offline revision audit. No model or scoring calls."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

from scripts.r006 import closeout, compat
from scripts.r006.core import file_sha, sha

STAGES = ("warmup-01", "five-01", "five-02", "five-03", "full-01", "full-02")
CLI_TRANSPORT_COMMIT = "7bb394d833387e0e57f1543d9c03fc76d97eca55"


def jload(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def jlines(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def raw_tree_digest(directory):
    """Audit-only digest over sorted raw file bytes; not an official scorer field."""
    files = sorted((p for p in Path(directory).iterdir() if p.is_file() and not p.is_symlink()),
                   key=lambda p: p.name)
    h = hashlib.sha256()
    total = 0
    for p in files:
        b = p.read_bytes()
        total += len(b)
        h.update(p.name.encode("utf-8"))
        h.update(b"\x00")
        h.update(b)
        h.update(b"\x00")
    return {"algorithm": "sha256(name_utf8 + NUL + raw_bytes + NUL; sorted by name)",
            "files": len(files), "total_bytes": total, "raw_tree_sha256": h.hexdigest()}


def compare_directories(a, b):
    an = {p.name: p.read_bytes() for p in Path(a).iterdir() if p.is_file() and not p.is_symlink()}
    bn = {p.name: p.read_bytes() for p in Path(b).iterdir() if p.is_file() and not p.is_symlink()}
    names_equal = set(an) == set(bn)
    same = sum(1 for n in an if n in bn and an[n] == bn[n])
    return {"same_names": names_equal, "files_a": len(an), "files_b": len(bn),
            "equal_files": same, "different_files": len(set(an) | set(bn)) - same,
            "total_bytes_a": sum(len(x) for x in an.values()),
            "total_bytes_b": sum(len(x) for x in bn.values())}


def load_original_scoring_implementation(repo_root):
    support = Path(repo_root) / "task" / "R006" / "support"
    if str(support) not in sys.path:
        sys.path.insert(0, str(support))
    import rocm_score
    return rocm_score


def prediction_chain(judge_root, gt, sealed, p0r_input, p0r_stats, v0_input, v0_stats, repo_root):
    judge_root = Path(judge_root)
    rs = load_original_scoring_implementation(repo_root)
    checks = {}
    for label, pred, stats, arm in (
        ("sealed_p0r", sealed, p0r_stats, "P0R"),
        ("p0r_scoring_input", p0r_input, p0r_stats, "P0R"),
        ("v0_scoring_input", v0_input, v0_stats, "V0"),
    ):
        inputs = rs.inspect_inputs(Path(gt), Path(pred), Path(stats), arm)
        inputs["raw_tree"] = raw_tree_digest(pred)
        checks[label] = inputs

    cards = {}
    for arm in ("P0R", "V0"):
        card = jload(judge_root / f"full2-{arm}-card.json")
        run = jload(judge_root / f"full2-{arm}-run.json")
        ad = judge_root / f"full2-{arm}-artifacts"
        artifact_paths = {
            "metric_result": next(ad.glob("*metric_result.json")),
            "run_summary": next(ad.glob("*run_summary.json")),
            "stage_execution": next(ad.glob("*stage_execution.json")),
        }
        artifact_hashes = {k: file_sha(p) for k, p in artifact_paths.items()}
        cards[arm] = {
            "status": card.get("status"),
            "card_sha256": file_sha(judge_root / f"full2-{arm}-card.json"),
            "run_sha256": file_sha(judge_root / f"full2-{arm}-run.json"),
            "review_sha256": file_sha(judge_root / f"full2-{arm}-review.json"),
            "log_sha256": file_sha(judge_root / f"full2-{arm}-eval.log"),
            "inputs": card.get("inputs"),
            "card_run_hash_matches": file_sha(judge_root / f"full2-{arm}-run.json") == card.get("run_sha256"),
            "card_review_hash_matches": file_sha(judge_root / f"full2-{arm}-review.json") == card.get("review_sha256"),
            "run_log_hash_matches": file_sha(judge_root / f"full2-{arm}-eval.log") == run.get("log_sha256"),
            "artifact_hashes": artifact_hashes,
            "artifact_hashes_match_card": artifact_hashes == (card.get("artifacts") or {}),
            "card_inputs_equal_run_inputs": card.get("inputs") == run.get("inputs"),
            "run_exit_code": run.get("exit_code"),
            "page_count": (card.get("results") or {}).get("page_count"),
            "sample_counts": (card.get("results") or {}).get("sample_counts"),
            "quick_match_timeout_count": (card.get("results") or {}).get("quick_match_timeout_count"),
        }

    export = jload(judge_root / "full2-P0R-export.json")
    adapt = jload(judge_root / "full2-adapt-lock.json")
    gate = jload(judge_root / "full2-baseline-gate.json")
    v0_card_sha = cards["V0"]["card_sha256"]
    return {
        "normalization": {
            "official_hash_implementation": "task/R006/support/rocm_score.py inspect_inputs()",
            "key": "filename.md",
            "value": "sha256 of raw file bytes",
            "json": {"ensure_ascii": False, "sort_keys": True, "indent": 2,
                     "allow_nan": False, "trailing_newline": True, "encoding": "utf-8"},
            "hash": "sha256(UTF-8 JSON bytes)",
            "raw_bytes_split": "Audit-only raw_tree_sha256 is separate from the official normalized predictions_sha256.",
        },
        "inputs": checks,
        "sealed_vs_p0r_input": compare_directories(sealed, p0r_input),
        "p0r_vs_v0_input": compare_directories(p0r_input, v0_input),
        "export_summary": export,
        "export_checks": {
            "pages": export.get("pages") == checks["p0r_scoring_input"].get("pages"),
            "predictions_sha256": export.get("predictions_sha256") == checks["p0r_scoring_input"].get("predictions_sha256"),
            "stats_sha256": export.get("stats_sha256") == checks["p0r_scoring_input"].get("stats_sha256"),
        },
        "score_cards": cards,
        "card_vs_scoring_input": {
            armmap: {
                "inputs_equal": (cards[arm]["inputs"] or {}) == {
                    k: v for k, v in checks[key].items() if k != "raw_tree"
                },
            } for armmap, key in (("P0R", "p0r_scoring_input"), ("V0", "v0_scoring_input"))
        },
        "vstar_reference": {
            "adapt_lock_sha256": file_sha(judge_root / "full2-adapt-lock.json"),
            "status": adapt.get("status"),
            "src": adapt.get("vstar"),
            "v0_card_sha_matches_lock": v0_card_sha == (adapt.get("vstar") or {}).get("v0_official_card_sha256"),
            "independent_vstar_score": False,
        },
        "baseline_gate": {
            "status": gate.get("status"),
            "card_sha256": gate.get("card_sha256"),
            "p0r_card_sha_matches": gate.get("card_sha256") == cards["P0R"]["card_sha256"],
            "unchanged_native": gate.get("unchanged_native"),
            "verified_empty": gate.get("verified_empty"),
        },
    }


def frame_parts(stdout, marker):
    """Return raw and CRLF-normalized content using the original compat framing semantics."""
    prefix = marker.encode("utf-8")
    if stdout.startswith(prefix + b"\r\n"):
        nl = b"\r\n"
    elif stdout.startswith(prefix + b"\n"):
        nl = b"\n"
    else:
        return {"ok": False, "reason": "missing_marker", "raw_content": b"", "content": b"", "nl": None}
    head = prefix + nl + nl
    if not stdout.startswith(head):
        return {"ok": False, "reason": "missing_blank_line", "raw_content": b"", "content": b"", "nl": nl}
    rest = stdout[len(head):]
    suffix = nl * 3
    if not rest.endswith(suffix):
        return {"ok": False, "reason": "missing_trailing_newline", "raw_content": b"", "content": b"", "nl": nl}
    raw = rest[:-len(suffix)]
    content = raw.replace(b"\r\n", b"\n") if nl == b"\r\n" else raw
    return {"ok": True, "reason": None, "raw_content": raw, "content": content, "nl": nl}


def utf8_facts(raw):
    try:
        raw.decode("utf-8")
        strict = True
    except UnicodeDecodeError:
        strict = False
    decoded = raw.decode("utf-8", "replace")
    return {
        "strict_utf8": strict,
        "replacement_units_python_replace": decoded.count("\ufffd"),
        "native_efbfbd_bytes": raw.count(b"\xef\xbf\xbd"),
        "decoded_text_sha256": sha(decoded.encode("utf-8")),
    }


def _page_events(stage_dir):
    by_page = defaultdict(list)
    for e in jlines(Path(stage_dir) / "events.jsonl"):
        if e.get("page_id"):
            by_page[e["page_id"]].append(e)
    return by_page


def _labels_by_region(stage_dir, by_page, uid):
    refs = {}
    for e in by_page.get(uid, []):
        for o in e.get("objects") or []:
            if o.get("role") == "transform":
                refs[o.get("sha256")] = o
    labels = {}
    if len(refs) != 1:
        return labels
    obj = jload(Path(stage_dir) / "objects" / next(iter(refs)))
    for j, b in enumerate(obj.get("post_merge_blocks") or []):
        labels[f"r{j}"] = b.get("label")
    return labels


def peg_audit(judge_root, repo_root):
    judge_root = Path(judge_root)
    template = jload(Path(repo_root) / "config" / "r004" / "assembly_template.json")
    ignore = set((template.get("model_settings") or {}).get("markdown_ignore_labels") or [])
    rows = []
    for stage in ("five-03", "full-02"):
        stage_dir = judge_root / stage
        by_page = _page_events(stage_dir)
        for stdout_path in sorted((stage_dir).glob("*/compat-*.stdout")):
            uid = stdout_path.parent.name
            region = stdout_path.name[len("compat-"):-len(".stdout")]
            trace = jload(stdout_path.parent / "trace.json")
            detail = (((trace.get("extra") or {}).get("recovery") or {}).get("region_details") or {}).get(region) or {}
            stdout = stdout_path.read_bytes()
            prompt = (stdout_path.parent / f"compat-{region}.prompt.txt").read_bytes()
            crop = (stdout_path.parent / f"compat-{region}.crop.png").read_bytes()
            marker = "HD_R006_RESPONSE_" + hashlib.sha256(crop + prompt).hexdigest()[:16]
            parts = frame_parts(stdout, marker)
            parsed_ok, parsed_reason, parsed_content = compat.parse_cli_stdout(stdout, marker)
            content = parts["content"]
            u = utf8_facts(content)
            label = _labels_by_region(stage_dir, by_page, uid).get(region)
            log = (stdout_path.parent / f"compat-{region}.log").read_bytes()
            logtext = log.decode("utf-8", "replace")
            pm = re.search(r"prompt eval time\s*=\s*[\d.]+\s*ms\s*/\s*(\d+)\s+tokens", logtext)
            em = re.search(r"(?<!prompt )eval time\s*=\s*[\d.]+\s*ms\s*/\s*(\d+)\s+(?:runs|tokens)", logtext)
            md_path = stdout_path.parent / "P0R.md"
            md = md_path.read_bytes() if md_path.is_file() else b""
            md_fffd = md.decode("utf-8-sig", "replace").count("\ufffd")
            decoded = parts["raw_content"].decode("utf-8", "replace")
            frame_ok = bool(parts["ok"] and parsed_ok and parsed_reason is None)
            parser_agreement = (frame_ok == bool(parsed_ok)
                                and parts["reason"] == parsed_reason
                                and parts["content"] == parsed_content)
            if not frame_ok:
                classification = "frame_or_parse_failure"
            elif u["strict_utf8"]:
                classification = "raw_content_valid_utf8"
            elif u["native_efbfbd_bytes"] > 0:
                classification = "raw_content_contains_valid_replacement_character"
            elif u["replacement_units_python_replace"] > 0:
                classification = "raw_content_invalid_utf8_decode_is_lossy"
            else:
                classification = "insufficient_evidence"
            rows.append({
                "stage": stage, "uid": uid, "region": region, "label": label,
                "ignored_by_markdown": label in ignore if label is not None else None,
                "stdout_bytes": len(stdout), "stdout_sha256": sha(stdout),
                "frame_ok": frame_ok, "frame_reason": parts["reason"], "frame_parser_agreement": parser_agreement,
                "frame_nl": parts["nl"].hex() if parts["nl"] else None,
                "content_segment_bytes": len(parts["raw_content"]),
                "content_segment_sha256": sha(parts["raw_content"]),
                "content_normalized_bytes": len(content), "content_normalized_sha256": sha(content),
                "strict_utf8": u["strict_utf8"],
                "replacement_units": u["replacement_units_python_replace"],
                "native_efbfbd_in_content": u["native_efbfbd_bytes"],
                "native_efbfbd_in_stdout": stdout.count(b"\xef\xbf\xbd"),
                "content_sha256_detail_match": detail.get("raw_content_sha256") == sha(content),
                "decoded_text_sha256_detail_match": detail.get("content_sha256") == u["decoded_text_sha256"],
                "resolved_text_sha_match": (trace.get("resolved") or {}).get(region, {}).get("text_sha256") == u["decoded_text_sha256"],
                "response_sha_detail_match": detail.get("response_sha256") == sha(stdout),
                "valid_utf8_detail": detail.get("valid_utf8"),
                "replacement_chars_detail": detail.get("replacement_chars"),
                "cli_generated_tokens_detail": detail.get("cli_generated_tokens"),
                "cli_prompt_tokens_detail": detail.get("cli_prompt_tokens"),
                "chat_input_tokens_detail": detail.get("chat_input_tokens"),
                "n_predict": detail.get("n_predict"),
                "cli_generated_tokens_stderr": int(em.group(1)) if em else None,
                "cli_prompt_tokens_stderr": int(pm.group(1)) if pm else None,
                "log_bytes": len(log), "log_sha256": sha(log),
                "generated_below_n_predict": (int(detail.get("cli_generated_tokens") or 0) < int(detail.get("n_predict") or 0)),
                "exit_code_recorded": detail.get("returncode"),
                "exit_code_inferred_from_ok_path": 0 if detail.get("ok") else None,
                "stop_reason_recorded": detail.get("stop_reason") or detail.get("finish_reason"),
                "md_sha256": sha(md), "md_sha_matches_trace": sha(md) == trace.get("md_sha256"),
                "md_replacement_units": md_fffd,
                "md_expected_replacement_if_not_ignored": u["replacement_units_python_replace"] if not (label in ignore) else 0,
                "md_replacement_matches_expectation": md_fffd == (u["replacement_units_python_replace"] if not (label in ignore) else 0),
                "classification": classification,
            })
    summary = {
        "objects": len(rows),
        "frames_ok": sum(1 for r in rows if r["frame_ok"]),
        "strict_utf8_ok": sum(1 for r in rows if r["strict_utf8"]),
        "native_efbfbd_total": sum(r["native_efbfbd_in_stdout"] for r in rows),
        "replacement_units_total": sum(r["replacement_units"] for r in rows),
        "content_sha_mismatches": sum(1 for r in rows if not r["content_sha256_detail_match"]),
        "decoded_sha_mismatches": sum(1 for r in rows if not r["decoded_text_sha256_detail_match"]),
        "resolved_text_sha_mismatches": sum(1 for r in rows if not r["resolved_text_sha_match"]),
        "response_sha_mismatches": sum(1 for r in rows if not r["response_sha_detail_match"]),
        "md_sha_mismatches": sum(1 for r in rows if not r["md_sha_matches_trace"]),
        "md_replacement_mismatches": sum(1 for r in rows if not r["md_replacement_matches_expectation"]),
        "exit_code_records": sum(1 for r in rows if r["exit_code_recorded"] is not None),
        "stop_reason_records": sum(1 for r in rows if r["stop_reason_recorded"] is not None),
        "frame_parser_mismatches": sum(1 for r in rows if not r["frame_parser_agreement"]),
        "classification_counts": dict(Counter(r["classification"] for r in rows)),
    }
    return {"markdown_ignore_labels": sorted(ignore), "rows": rows, "summary": summary}


def git_is_ancestor(repo_root, ancestor, descendant):
    r = subprocess.run(["git", "-C", str(repo_root), "merge-base", "--is-ancestor", ancestor, descendant],
                       capture_output=True)
    return r.returncode == 0


def request_and_attempt_audit(judge_root, repo_root):
    judge_root = Path(judge_root)
    rows = []
    for stage in STAGES:
        d = judge_root / stage
        traces = closeout.stage_traces(d)
        summary = closeout.request_summary(d, traces)
        req = jlines(d / "events.jsonl")
        run = jload(d / "run.json")
        by_page = _page_events(d)
        skip_events = [e for e in req if e.get("stage") == "request" and e.get("state") == "skipped"]
        event_ids = [e.get("event_id") for e in skip_events]
        skip_events_unique = len({(e.get("run_id"), e.get("event_id"), e.get("page_id"), e.get("request_id")) for e in skip_events})
        primary_pegs = sum(sum(1 for state in ((tr.get("primary") or {}).get("regions") or {}).values() if state == "peg500")
                           for tr in traces.values())
        details = []
        for tr in traces.values():
            details.extend((((tr.get("extra") or {}).get("recovery") or {}).get("region_details") or {}).values())
        compat_success = sum(1 for tr in traces.values() for v in (tr.get("resolved") or {}).values() if v.get("method") == "compat")
        resume_details = [x for x in details if x.get("method") == "resume"]
        resume_attempts = len(resume_details)
        resume_success = sum(1 for x in resume_details if x.get("ok"))
        is_cli = git_is_ancestor(repo_root, CLI_TRANSPORT_COMMIT, run.get("commit") or "")
        if primary_pegs:
            compat_method = "cli" if is_cli else "http"
        else:
            compat_method = None
        cli_attempts = primary_pegs if compat_method == "cli" else 0
        http_compat_attempts = primary_pegs if compat_method == "http" else 0
        event_starts = summary["event_requests"]
        response_ok = summary["response_ok_events"]
        response_error = summary["response_error_events"]
        event_unclosed = event_starts - response_ok - response_error
        total_attempts = event_starts + resume_attempts + cli_attempts + http_compat_attempts
        completed = response_ok + response_error + resume_attempts + cli_attempts + http_compat_attempts
        successes = response_ok + resume_success + compat_success
        failures = response_error + (cli_attempts + http_compat_attempts - compat_success) + (resume_attempts - resume_success)
        extras = total_attempts - summary["primary_event_requests"]
        row = {
            "stage": stage, "commit": run.get("commit"), "compat_method": compat_method,
            "is_cli_transport_ancestor": is_cli,
            "event_request_starts": event_starts,
            "primary_event_request_starts": summary["primary_event_requests"],
            "trial2_recovery_http": event_starts - summary["primary_event_requests"],
            "retry_attempts_gt1": summary["retry_attempts_gt1"],
            "http_response_ok": response_ok, "http_response_error": response_error,
            "http_unclosed": event_unclosed,
            "compat_attempts_inferred_from_primary_peg500": primary_pegs,
            "cli_compat_attempts": cli_attempts, "http_compat_attempts": http_compat_attempts,
            "compat_successes": compat_success,
            "resume_attempts": resume_attempts, "resume_successes": resume_success,
            "request_skipped_events": len(skip_events), "request_skipped_unique": skip_events_unique,
            "skip_events_unique_event_ids": len(set(event_ids)),
            "total_generation_attempts": total_attempts,
            "total_generation_attempts_http": event_starts + resume_attempts + http_compat_attempts,
            "total_generation_attempts_cli": cli_attempts,
            "completed_attempts": completed,
            "successful_attempts": successes,
            "failed_attempts": failures,
            "unknown_unclosed_attempts": event_unclosed,
            "extra_attempts_beyond_primary": extras,
        }
        rows.append(row)

    # skip-event resolution against final sealed traces
    skip = Counter()
    skip_pages = set()
    for stage in ("five-01", "five-02", "five-03", "full-02"):
        d = judge_root / stage
        ev = jlines(d / "events.jsonl")
        traces = closeout.stage_traces(d)
        for e in ev:
            if e.get("stage") != "request" or e.get("state") != "skipped":
                continue
            tr = traces.get(e.get("page_id"))
            for region in e.get("regions") or []:
                resolved = ((tr or {}).get("resolved") or {}).get(region) if tr else None
                if resolved:
                    skip["resolved_" + str(resolved.get("method"))] += 1
                else:
                    state = (((tr or {}).get("primary") or {}).get("derived_states") or {}).get(region)
                    skip["unresolved_terminal_" + str((tr or {}).get("terminal")) + "_state_" + str(state)] += 1
            skip_pages.add((stage, e.get("page_id")))

    totals = {k: sum(r.get(k, 0) or 0 for r in rows) for k in (
        "event_request_starts", "primary_event_request_starts", "trial2_recovery_http",
        "retry_attempts_gt1", "http_response_ok", "http_response_error", "http_unclosed",
        "compat_attempts_inferred_from_primary_peg500", "cli_compat_attempts", "http_compat_attempts",
        "compat_successes", "resume_attempts", "resume_successes", "request_skipped_events",
        "request_skipped_unique", "total_generation_attempts", "total_generation_attempts_http",
        "total_generation_attempts_cli", "completed_attempts", "successful_attempts",
        "failed_attempts", "unknown_unclosed_attempts", "extra_attempts_beyond_primary",
    )}
    primary_states = Counter()
    for stage in STAGES:
        for tr in closeout.stage_traces(judge_root / stage).values():
            primary_states.update(((tr.get("primary") or {}).get("derived_states") or {}).values())
    ledger = closeout.ledger_summary(judge_root / "ledger")
    # locate the one no-trace page with unclosed request in full-01
    full01_ev = jlines(judge_root / "full-01" / "events.jsonl")
    full01_traces = closeout.stage_traces(judge_root / "full-01")
    page_begins = Counter(e.get("page_id") for e in full01_ev if e.get("stage") == "request" and e.get("state") == "begin")
    page_ok = Counter(e.get("page_id") for e in full01_ev if e.get("stage") == "response" and e.get("state") == "ok")
    page_err = Counter(e.get("page_id") for e in full01_ev if e.get("stage") == "response" and e.get("state") == "error")
    no_trace = [uid for uid in page_begins if uid not in full01_traces]
    unclosed_detail = []
    for uid in no_trace:
        if page_begins[uid] != page_ok[uid] + page_err[uid]:
            unclosed_detail.append({"request_begins": page_begins[uid], "responses_ok": page_ok[uid],
                                    "responses_error": page_err[uid],
                                    "unclosed_requests": page_begins[uid] - page_ok[uid] - page_err[uid],
                                    "page_has_trace": False})
    return {
        "stages": rows, "totals": totals,
        "primary_state_counts_final_traces": dict(primary_states),
        "skip_event_resolution": dict(skip),
        "skip_event_pages": len(skip_pages),
        "skipped_dedup_key": "stage + run_id + event_id (event_id already encodes page/trial/seq)",
        "ledger": ledger,
        "full01_unclosed_detail": unclosed_detail,
    }


def table_set_audit(judge_root):
    judge_root = Path(judge_root)
    rows = jlines(judge_root / "full2-offline-arms-01" / "table_records.jsonl")
    manifest = jload(judge_root / "plan" / "private.json")
    split = {r["uid"]: r["split"] for r in manifest}
    out = {}
    for arm in ("P2", "A"):
        arm_rows = [r for r in rows if r.get("arm") == arm]
        if len({(r["uid"], r["region"]) for r in arm_rows}) != len(arm_rows):
            raise ValueError("duplicate table block key")
        for scope, selected in (
            ("all771", arm_rows),
            ("research766", [r for r in arm_rows if split.get(r["uid"]) != "X"]),
        ):
            ex = {(r["uid"], r["region"]) for r in selected if r.get("abstain") is None}
            act = {(r["uid"], r["region"]) for r in selected if (r.get("decision") or {}).get("actions")}
            changed = {(r["uid"], r["region"]) for r in selected if r.get("changed")}
            out[arm + "_" + scope] = {
                "records": len(selected),
                "executable_tables": len(ex),
                "tables_with_actions": len(act),
                "intersection_executable_and_actions": len(ex & act),
                "action_elements": sum(len((r.get("decision") or {}).get("actions") or []) for r in selected),
                "max_actions_per_table": max((len((r.get("decision") or {}).get("actions") or []) for r in selected), default=0),
                "executable_tables_without_actions": len(ex - act),
                "action_tables_without_executable": len(act - ex),
                "changed_tables": len(changed),
                "changed_is_subset_of_actions": changed <= act,
                "changed_is_subset_of_executable": changed <= ex,
                "action_tables_by_abstain": dict(Counter("abstain_none" if r.get("abstain") is None else "abstain_nonnull"
                                                       for r in selected if (r.get("decision") or {}).get("actions"))),
            }
    out["x_scope_records_per_arm"] = len([r for r in rows if r.get("arm") == "P2" and split.get(r["uid"]) == "X"])
    out["x_contribution"] = {
        "executable": sum(1 for r in rows if r.get("arm") == "P2" and split.get(r["uid"]) == "X" and r.get("abstain") is None),
        "with_actions": sum(1 for r in rows if r.get("arm") == "P2" and split.get(r["uid"]) == "X" and (r.get("decision") or {}).get("actions")),
        "changed": sum(1 for r in rows if r.get("arm") == "P2" and split.get(r["uid"]) == "X" and r.get("changed")),
    }
    return out


def vram_segment(directory):
    directory = Path(directory)
    summary = jload(directory / "summary.json")
    samples_path = directory / "samples.jsonl"
    samples_raw = samples_path.read_bytes()
    lines = samples_raw.decode("utf-8").splitlines()
    peak = None
    peak_phase = None
    phase_counts = Counter()
    active = idle = 0
    for line in lines:
        row = json.loads(line)
        phase_counts[row.get("phase")] += 1
        if row.get("phase") == "active":
            active += 1
        elif row.get("phase") == "idle":
            idle += 1
        b = row.get("dedicated_bytes")
        if peak is None or b > peak:
            peak = b
            peak_phase = row.get("phase")
    return {
        "adapter": summary.get("adapter"), "dxgi_index": summary.get("dxgi_index"),
        "scope": summary.get("scope"), "capacity_bytes": summary.get("capacity_bytes"),
        "sample_interval_ms": summary.get("interval_ms"),
        "active_samples": summary.get("active_samples"), "idle_samples": summary.get("idle_samples"),
        "active_samples_from_raw": active, "idle_samples_from_raw": idle,
        "samples_file": samples_path.name, "samples_bytes": len(samples_raw),
        "samples_sha256": sha(samples_raw), "samples_sha256_matches_summary": sha(samples_raw) == summary.get("samples_sha256"),
        "raw_peak_dedicated_bytes": peak, "raw_peak_phase": peak_phase,
        "summary_peak_dedicated_bytes": summary.get("peak_dedicated_bytes"),
        "peak_bytes_match": peak == summary.get("peak_dedicated_bytes"),
        "peak_MiB": peak / 1048576.0 if peak is not None else None,
        "peak_delta_bytes": summary.get("peak_delta_bytes"),
        "idle_median_bytes": summary.get("idle_median_bytes"),
        "idle_median_MiB": summary.get("idle_median_bytes", 0) / 1048576.0,
        "median_sample_interval_ms": summary.get("median_interval_ms"),
        "max_gap_ms": summary.get("max_gap_ms"),
        "warnings": summary.get("warnings"),
        "status": summary.get("status"),
    }


def vram_audit(judge_root):
    judge_root = Path(judge_root)
    first = vram_segment(judge_root / "full-02" / "vram")
    cont = vram_segment(judge_root / "full-02" / "continuation-01" / "vram")
    return {
        "segments": {"first138": first, "remaining1513": cont},
        "whole_run_sampling_continuous": False,
        "observed_peak_MiB_across_segments": max(first.get("peak_MiB") or 0, cont.get("peak_MiB") or 0),
        "previous_8_091_96_value": {
            "raw_sample_support_found_in_current_evidence": False,
            "note": "The earlier report's 8,091.96 MiB is not reproduced by the current raw samples or summary; the same object converts to 8,091.87109375 MiB.",
        },
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--judge-root", type=Path, required=True)
    ap.add_argument("--gt", type=Path, required=True)
    ap.add_argument("--sealed-p0r", type=Path, required=True)
    ap.add_argument("--p0r-input", type=Path, required=True)
    ap.add_argument("--p0r-stats", type=Path, required=True)
    ap.add_argument("--v0-input", type=Path, required=True)
    ap.add_argument("--v0-stats", type=Path, required=True)
    ap.add_argument("--repo-root", type=Path, default=Path(__file__).resolve().parents[2])
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    out = {
        "schema": "hd.r006.revision_audit.v1",
        "scope": "read-only offline verification; no model or scorer execution",
        "prediction_chain": prediction_chain(a.judge_root, a.gt, a.sealed_p0r, a.p0r_input, a.p0r_stats,
                                             a.v0_input, a.v0_stats, a.repo_root),
        "peg": peg_audit(a.judge_root, a.repo_root),
        "request_attempts": request_and_attempt_audit(a.judge_root, a.repo_root),
        "table_sets": table_set_audit(a.judge_root),
        "vram": vram_audit(a.judge_root),
    }
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(out, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({
        "p0r_digest": out["prediction_chain"]["inputs"]["p0r_scoring_input"]["predictions_sha256"],
        "peg_summary": out["peg"]["summary"],
        "attempt_totals": {k: v for k, v in out["request_attempts"]["totals"].items() if k in (
            "total_generation_attempts", "total_generation_attempts_http", "total_generation_attempts_cli",
            "completed_attempts", "successful_attempts", "failed_attempts", "unknown_unclosed_attempts",
            "request_skipped_events")},
    }, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
