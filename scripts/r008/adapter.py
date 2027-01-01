"""R008 adapter: read R006 full-02, verify A, screen B, seal private inputs.

Run from the repository root with the checked Python 3.11 environment:
    python -B -X utf8 -m scripts.r008.adapter build \
      --full2 <private full-02> --plan-private <.../plan/private.json> \
      --plan <.../full-02-plan.json> --keys <private keys.csv> --gt <GT json> \
      --out <new private output directory>

The process is offline. It imports only standard-library, Pillow and numpy
code (plus the frozen R008 screen/credit tools). Network sockets are blocked.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import ctypes
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import socket
import sys
import time
import traceback

import numpy as np

from . import config as C
from . import controls
from . import evidence as E
from .pixels import decode_png_rgb, route_rgb

ROOT = Path(__file__).resolve().parents[2]
SUPPORT = ROOT / "task" / "R008" / "support"
if str(SUPPORT) not in sys.path:
    sys.path.insert(0, str(SUPPORT))
from opportunity import union_ns  # noqa: E402


class GuardSocket:
    attempts = 0

    def __init__(self, *args, **kwargs):
        GuardSocket.attempts += 1
        raise RuntimeError("R008 offline guard rejected a socket")

    def __getattr__(self, name):
        raise RuntimeError("R008 offline guard rejected a socket")


def install_network_guard():
    original = socket.socket
    original_connect = socket.create_connection
    socket.socket = GuardSocket

    def blocked(*args, **kwargs):
        GuardSocket.attempts += 1
        raise RuntimeError("R008 offline guard rejected a connection")
    socket.create_connection = blocked
    return original, original_connect


def percentile(values, q):
    if not values:
        return None
    xs = sorted(values)
    idx = (len(xs) - 1) * q
    k = int(idx)
    return xs[k] + (idx - k) * (xs[min(k + 1, len(xs) - 1)] - xs[k])


def stats(values):
    xs = [v for v in values if v is not None]
    if not xs:
        return {"n": 0, "p50": None, "p95": None, "min": None, "max": None}
    return {"n": len(xs), "p50": percentile(xs, .50), "p95": percentile(xs, .95),
            "min": min(xs), "max": max(xs)}


def median3(values):
    return sorted(values)[len(values) // 2]


def working_set():
    try:
        if platform.system() != "Windows":
            return {"working_set_bytes": None, "peak_working_set_bytes": None,
                    "reason": "not Windows"}
        from ctypes import wintypes

        class PMC(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                        ("PeakWorkingSetSize", ctypes.c_size_t),
                        ("WorkingSetSize", ctypes.c_size_t),
                        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                        ("PagefileUsage", ctypes.c_size_t),
                        ("PeakPagefileUsage", ctypes.c_size_t)]
        proc = ctypes.windll.kernel32.GetCurrentProcess()
        counters = PMC()
        counters.cb = ctypes.sizeof(PMC)
        ok = ctypes.windll.psapi.GetProcessMemoryInfo(proc, ctypes.byref(counters), counters.cb)
        if not ok:
            return {"working_set_bytes": None, "peak_working_set_bytes": None,
                    "reason": "GetProcessMemoryInfo failed"}
        return {"working_set_bytes": int(counters.WorkingSetSize),
                "peak_working_set_bytes": int(counters.PeakWorkingSetSize), "reason": None}
    except Exception as exc:
        return {"working_set_bytes": None, "peak_working_set_size": None,
                "reason": type(exc).__name__}


def adapter_digest():
    parts = {}
    for rel in C.ADAPTER_FILES:
        parts[rel] = E.sha256_file(ROOT / rel)
    return E.sha256_bytes(E.canonical(parts)), parts


def file_identity(path):
    p = Path(path)
    return {"sha256": E.sha256_file(p), "bytes": p.stat().st_size}


def load_engine_meta(judge_root):
    full = Path(judge_root) / "full-02"
    return {"run": E.read_json(full / "run.json"),
            "manifest": E.read_json(full / "manifest.json"),
            "index": E.read_json(full / "index.json")}


def load_page_sources(judge_root, keys_path, gt_path, plan_order):
    keys = E.load_keys(keys_path)
    E.require(set(keys) == set(plan_order), "keys and plan page set differ")
    plan_private = E.read_json(Path(judge_root) / "plan" / "private.json")
    private_by_uid = {r["uid"]: r for r in plan_private}
    E.require(set(private_by_uid) == set(plan_order), "plan private page set differs")
    for uid, row in keys.items():
        p = private_by_uid[uid]
        E.require(row["source"] == p["group"] and row["group"] == p["split"],
                  "keys mapping differs from original manifest")
    # Source must never cross splits.
    seen = {}
    for uid in plan_order:
        row = keys[uid]
        E.require(seen.setdefault(row["source"], row["group"]) == row["group"],
                  "source crosses split")
    return keys, plan_private


def page_structure(events, page_dir, uid, keys, slot_entries):
    """Build crop, attempt, clock and A-ledger facts for one page."""
    row = keys[uid]
    traces = Path(page_dir) / "trace.json"
    trace = E.read_json(traces)
    page_events = events
    E.require(page_events and page_events[0].get("stage") == "input", "page lacks input event")
    origin = min(e["mono_ns"] for e in page_events)
    span = max(e["mono_ns"] for e in page_events) - origin
    # identify trial-1 transform and assembly-settings with entries
    tf = None
    asm = None
    encoded_meta = {}
    for e in page_events:
        if e.get("trial") != 1:
            continue
        if e.get("stage") == "crop" and e.get("state") == "ok":
            for ref in e.get("objects", []):
                if ref.get("role") == "transform":
                    obj = E.object_json(Path(page_dir).parent, ref["sha256"])
                    E.require("post_merge_blocks" in obj, "transform object mismatch")
                    if tf is None:
                        tf = obj
                    else:
                        E.require(tf == obj, "multiple differing transforms")
        if e.get("stage") == "select" and e.get("state") == "ok":
            for ref in e.get("objects", []):
                if ref.get("role") == "encoded_image":
                    encoded_meta[ref["sha256"]] = ref
                if ref.get("role") == "assembly_settings":
                    obj = E.object_json(Path(page_dir).parent, ref["sha256"])
                    if "entries" in obj:
                        if asm is None:
                            asm = obj
                        else:
                            E.require(asm == obj, "multiple differing assembly settings")
    E.require(tf is not None and asm is not None, "missing transform or assembly settings")
    blocks = tf["post_merge_blocks"]
    entries = asm["entries"]
    slots = {}
    for en in entries:
        j = en.get("j")
        E.require(type(j) is int and 0 <= j < len(blocks), "bad entry block index")
        slot = f"r{j}"
        E.require(slot not in slots, "duplicate entry slot")
        raw_label = blocks[j].get("label")
        prompt = en.get("prompt")
        coarse = C.coarse_label(raw_label)
        expected = C.expected_prompt(raw_label)
        prompt_ok = expected is not None and prompt == expected
        route_label = coarse if (coarse != "unknown" and prompt_ok) else "unknown"
        crop_sha = en.get("crop_sha256")
        e_meta = encoded_meta.get(crop_sha)
        E.require(e_meta is not None and e_meta.get("role") == "encoded_image"
                  and e_meta.get("format") == "png", "entry has no encoded-image object")
        slots[slot] = {"slot": slot, "j": j, "raw_label": raw_label, "coarse": coarse,
                       "prompt": prompt, "prompt_ok": bool(prompt_ok),
                       "route_label": route_label, "crop_sha256": crop_sha,
                       "declared_bytes": e_meta.get("bytes"), "clean": False,
                       "clean_blockers": [], "width": None, "height": None}
    # repair reattribution (page 138 only, offline and without model calls)
    page_path = Path(page_dir)
    repair = E.repair_binding(page_path) if (page_path / "apply-receipt.json").exists() else None
    binding = repair["binding"] if repair else None
    paired = E.pair_attempts(page_events, repair.get("pairs") if repair else None)
    attempts = []
    for a in paired["attempts"]:
        regions = list(a["regions"])
        if binding is not None and a["begin_event"] in binding:
            regions = list(binding[a["begin_event"]])
        slot = None
        if a["trial"] == 1 and len(regions) == 1 and regions[0] in slots:
            slot = regions[0]
        start = a["start_ns"] - origin
        end = a["end_ns"] - origin
        valid_time = (isinstance(a["start_ns"], int) and isinstance(a["end_ns"], int)
                      and 0 <= start <= end and a["same_key"])
        attempts.append({**a, "bound_regions": regions, "slot": slot,
                         "start_rel": start, "end_rel": end,
                         "valid_time": valid_time})
    skipped = [e for e in page_events if e.get("stage") == "request"
               and e.get("state") == "skipped"]
    recovery = (trace.get("extra") or {}).get("recovery")
    details = (recovery or {}).get("region_details") or {}
    # Only a recovery object with region_details represents extra model attempts.
    recovery_attempts = len(details) if isinstance(details, dict) else 0
    recovery_methods = Counter()
    if isinstance(details, dict):
        for v in details.values():
            recovery_methods[str(v.get("method"))] += 1
    missing = (recovery_attempts + len(paired["unpaired_begins"])
               + len(paired["orphan_responses"]) + len(paired["multiple_responses"]))
    raw_ns = int(math.floor((float(trace.get("ms", 0.0)) + float(trace.get("recovery_ms", 0.0)))
                            * C.NS_PER_MS + 0.5))
    q_ns = slot_entries.get("q_ns")
    wall_ns = max(raw_ns, span) + (q_ns or 0)
    max_end = max((a["end_rel"] for a in attempts if a["valid_time"]), default=0)
    union = union_ns([(a["start_rel"], a["end_rel"]) for a in attempts
                      if a["valid_time"]]) if attempts else 0
    clock_ok = bool(q_ns is not None and missing == 0 and all(a["valid_time"] for a in attempts)
                    and max_end <= wall_ns and union <= wall_ns
                    and slot_entries.get("no_cross_page_overlap", True))
    overflow = max(0, max_end - raw_ns) + max(0, span - raw_ns)
    info = {
        "uid": uid, "part": slot_entries["part"], "source": row["source"],
        "group": row["group"], "trace": trace, "row": {
            "case": trace.get("case"), "action": trace.get("action"),
            "terminal": trace.get("terminal"), "md_sha256": trace.get("md_sha256"),
            "ms": trace.get("ms"), "recovery_ms": trace.get("recovery_ms")},
        "slots": slots, "attempts": attempts, "repair": repair,
        "paired": paired, "skipped_events": len(skipped),
        "http_begins": len(attempts),
        "response_ok": sum(1 for a in attempts if a["state"] == "ok"),
        "response_error": sum(1 for a in attempts if a["state"] == "error"),
        "sdk_retries": sum(1 for a in attempts if (a["attempt_no"] or 1) > 1),
        "trial2_begins": sum(1 for a in attempts if a["trial"] == 2),
        "fallback_entries": 0,
        "recovery_attempts": recovery_attempts, "recovery_methods": dict(recovery_methods),
        "region_details": details if isinstance(details, dict) else {},
        "missing_attempts": missing, "origin": origin, "span_ns": span,
        "raw_wall_ns": raw_ns, "wall_ns": wall_ns, "clock_ok": clock_ok,
        "wall_overflow_over_raw": overflow,
        "raw_boxes": sum(len(e.get("regions") or []) for e in page_events
                         if e["trial"] == 1 and e["stage"] == "layout" and e["state"] == "ok"),
        "post_merge_blocks": len(blocks), "entries": len(entries),
        "block_crops": len(tf.get("block_crops") or []),
        "encoded_objects": len(encoded_meta),
        "input_bytes": None, "decode_ns": None, "scan_ns": None,
        "pass_scan_ns": [], "pass_decode_ns": [], "item_scan_ns": [],
    }
    return info


def clean_checks(info, slot, entry, pixel_ok, root):
    """Mechanical clean decision. Raw text is inspected only for structure/bools."""
    blockers = []
    row = info["row"]
    trace = info["trace"]
    page_normal = (row["case"] == "OK" and row["action"] == "identity"
                   and row["terminal"] == "ok" and trace.get("action") == "identity"
                   and trace.get("case") == "OK" and trace.get("terminal") == "ok"
                   and (trace.get("primary") or {}).get("terminal") == "ok"
                   and trace.get("all_regions_accounted") is True
                   and not (trace.get("omitted_regions") or [])
                   and not (trace.get("errors") or []))
    extra = trace.get("extra") or {}
    if extra.get("recovery"):
        page_normal = False
    if not page_normal:
        blockers.append("page_not_ordinary_identity_ok")
    if entry["coarse"] == "unknown" or not entry["prompt_ok"]:
        blockers.append("label_or_prompt_mapping_unknown")
    if not pixel_ok:
        blockers.append("pixel_evidence")
    if slot in info["region_details"]:
        blockers.append("recovery_region")
    if not info["clock_ok"]:
        blockers.append("clock_incomplete")
    # exact one attempt bound to this initial slot, normal first HTTP attempt
    slot_attempts = [a for a in info["attempts"] if a["slot"] == slot]
    if len(slot_attempts) != 1:
        blockers.append("attempt_count_%d" % len(slot_attempts))
    elif slot_attempts[0]["trial"] != 1 or slot_attempts[0]["attempt_no"] != 1:
        blockers.append("retry_or_recovery_attempt")
    # The original page-138 skipped event is removed by the sealed repair.
    raw_skips = info.get("_skipped_regions") or []
    if info["repair"] is None and slot in raw_skips:
        blockers.append("skipped")
    primary = trace.get("primary") or {}
    resolved = trace.get("resolved") or {}
    responses = primary.get("responses") or {}
    if len(responses) != info["entries"] or set(responses) != set(info["slots"]):
        blockers.append("primary_response_coverage")
    if len(resolved) != info["entries"] or set(resolved) != set(info["slots"]):
        blockers.append("resolved_coverage")
    if primary.get("obligation_count") != info["entries"]:
        blockers.append("obligation_count")
    if trace.get("md_sha256") != row["md_sha256"]:
        blockers.append("md_digest")
    page_dir = Path(info["_page_dir"])
    p0, p0r = page_dir / "P0.md", page_dir / "P0R.md"
    try:
        b0, b1 = E.read_bytes(p0), E.read_bytes(p0r)
        if b0 != b1 or E.sha256_bytes(b1) != trace.get("md_sha256"):
            blockers.append("p0_p0r_or_md_digest")
    except Exception:
        blockers.append("missing_p0_p0r")
    if len(slot_attempts) == 1:
        a = slot_attempts[0]
        if not a["valid_time"] or a["state"] != "ok":
            blockers.append("attempt_not_normal_ok")
        if a["bound_regions"] != [slot]:
            blockers.append("ambiguous_binding")
        request_obj = None
        encoded_shas = []
        for ref in a["begin_objects"]:
            if ref.get("role") == "request" and ref.get("format") == "json":
                request_obj = E.object_json(root, ref["sha256"])
            if ref.get("role") == "encoded_image":
                encoded_shas.append(ref.get("sha256"))
        spec_ok = (request_obj is not None and request_obj.get("region") == slot
                   and request_obj.get("attempt") == 1)
        # The sealed page-138 repair reattributes an identical duplicate
        # payload by event region; its original request-spec object still
        # carries the duplicate region label. Accept that sealed rewrite only.
        repaired_here = bool(
            info.get("repair") and request_obj is not None
            and request_obj.get("attempt") == 1
            and info["repair"]["binding"].get(a["begin_event"]) == [slot])
        if not (spec_ok or repaired_here):
            blockers.append("request_spec_binding")
        if entry["crop_sha256"] not in encoded_shas:
            blockers.append("request_image_not_entry")
        raw_refs = [r for r in a["response_objects"]
                    if r.get("role") == "raw_response" and r.get("format") == "json"]
        utf8_refs = [r for r in a["response_objects"]
                     if r.get("role") == "raw_response" and r.get("format") == "utf8"]
        raw_sha = raw_refs[0]["sha256"] if len(raw_refs) == 1 else None
        if raw_sha is None or raw_sha != responses.get(slot):
            blockers.append("response_digest_binding")
        if raw_sha is None or resolved.get(slot, {}).get("response_sha256") != raw_sha \
                or resolved.get(slot, {}).get("nonempty") is not True \
                or resolved.get(slot, {}).get("method") != "reuse":
            blockers.append("consumption_binding")
        if raw_sha is not None:
            try:
                raw = E.object_bytes(root, raw_sha)
                payload = json.loads(raw.decode("utf-8", errors="strict"))
                choices = payload.get("choices") or []
                message = (choices[0].get("message") or {}) if len(choices) == 1 else {}
                content = message.get("content")
                if len(choices) != 1 or choices[0].get("finish_reason") != "stop":
                    blockers.append("response_not_plain_stop")
                if not isinstance(content, str) or not content.strip():
                    blockers.append("empty_response_content")
                elif "\ufffd" in content:
                    blockers.append("replacement_char")
                if len(utf8_refs) != 1 or E.object_bytes(root, utf8_refs[0]["sha256"]) != \
                        (content or "").encode("utf-8"):
                    blockers.append("lossy_or_mismatched_utf8")
                response_file = page_dir / f"response-{slot}.json"
                if not E.regular_file(response_file) or E.sha256_file(response_file) != raw_sha:
                    blockers.append("response_file_digest")
            except Exception:
                blockers.append("response_malformed")
    return sorted(set(blockers))


def association_for_slot(info, slot, raw_primary_binding=False):
    """Return (known attempts, known responses, recovery attempts, responses)."""
    if raw_primary_binding:
        known = [a for a in info["_raw_attempts"] if len(a["raw_regions"]) == 1
                 and a["raw_regions"][0] == slot and a["trial"] == 1]
    else:
        known = [a for a in info["attempts"] if a["slot"] == slot]
    known_resp = sum(1 for a in known if a["state"] in ("ok", "error"))
    detail = info["region_details"].get(slot)
    rec = 1 if detail else 0
    rec_resp = 1 if detail and detail.get("ok") is True else 0
    return len(known), known_resp, rec, rec_resp


def association_class(att, resp):
    if att == 1 and resp == 1:
        return "1:1"
    if att == 1 and resp == 0:
        return "1:0"
    if att == 0 and resp == 1:
        return "0:1"
    if att == 0 and resp == 0:
        return "1:0"
    if att > 1 and resp == 1:
        return "N:1"
    if att == 1 and resp > 1:
        return "1:N"
    if att > 1 and resp > 1:
        return "N:M"
    return "ambiguous"


def jsonl_write(path, rows):
    with open(path, "x", encoding="utf-8", newline="\n") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False, sort_keys=True,
                               separators=(",", ":"), allow_nan=False) + "\n")


def build(args):
    start_utc = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    out = Path(args.out)
    E.require(not out.exists(), "private output directory already exists; use a fresh path")
    out.mkdir(parents=False)
    old_socket, old_connect = install_network_guard()
    guard_attempts_before = GuardSocket.attempts
    import importlib
    forbidden_before = sorted(m for m in ("paddle", "paddleocr", "torch", "transformers",
                                          "llama_cpp", "onnxruntime", "requests", "httpx")
                              if m in sys.modules)
    full2 = Path(args.full2).resolve()
    judge = Path(args.judge_root).resolve()
    plan_path = Path(args.plan).resolve()
    plan_private_path = Path(args.plan_private).resolve()
    keys_path = Path(args.keys).resolve()
    gt_path = Path(args.gt).resolve()
    E.require(full2.is_dir() and judge.is_dir(), "missing private evidence roots")
    # Identity pins and raw file digests.
    keys_sha = E.sha256_file(keys_path)
    gt_sha = E.sha256_file(gt_path)
    identity_issues = []
    if keys_sha != C.PIN_KEYS_SHA256:
        identity_issues.append("keys.csv digest differs from R007 lock")
    if gt_sha != C.PIN_GT_SHA256:
        identity_issues.append("GT digest differs from R006 pin")
    plan = E.load_plan_order(plan_path)
    order = plan["order"]
    plan_private = E.read_json(plan_private_path)
    keys, _ = load_page_sources(judge, keys_path, gt_path, order)
    run = E.read_json(full2 / "run.json")
    pages_rows = E.read_jsonl(full2 / "pages.jsonl")
    index = E.read_json(full2 / "index.json")
    events_all = E.read_jsonl(full2 / "events.jsonl")
    events_by = defaultdict(list)
    for e in events_all:
        events_by[e["page_id"]].append(e)
    if len(pages_rows) != len(order) or [r["uid"] for r in pages_rows] != list(order):
        identity_issues.append("pages.jsonl order differs from plan")
    if run.get("pages") != C.EXPECTED_PAGES or run.get("failures") != 0 \
            or run.get("status") != "recorded" or run.get("stage") != "full2":
        identity_issues.append("run.json full-02 metadata differs")
    if run.get("run_id") != plan.get("run_id") or set(index) != set(order):
        identity_issues.append("run/plan/index identity differs")
    # Verify every trace hash against index.json.
    trace_issues = 0
    for uid in order:
        p = full2 / uid / "trace.json"
        if not E.regular_file(p) or E.sha256_file(p) != index.get(uid):
            trace_issues += 1
    if trace_issues:
        identity_issues.append("trace index mismatches: %d" % trace_issues)
    qinfo = E.detect_quantum(events_by)
    q_ns = qinfo.get("q_ns")
    # cross-page same-clock spans
    spans = []
    for uid in order:
        es = events_by.get(uid, [])
        if es:
            spans.append((min(e["mono_ns"] for e in es),
                          max(e["mono_ns"] for e in es), uid))
    spans.sort()
    overlap_pages = set()
    overlap_pairs = 0
    max_active = 1
    active = []
    for start, end, uid in spans:
        active = [(s, e, u) for s, e, u in active if e > start]
        active.append((start, end, uid))
        max_active = max(max_active, len(active))
        if len(active) > 1:
            overlap_pairs += len(active) - 1
            for s, e, u in active:
                overlap_pages.add(u)
    if overlap_pairs:
        identity_issues.append("cross-page clock overlap: %d pairs" % overlap_pairs)

    page_infos = []
    part_counts = Counter()
    skipped_regions_total = 0
    for idx, uid in enumerate(order):
        part = "first" if idx < 138 else "cont"
        part_counts[part] += 1
        es = events_by.get(uid, [])
        if not es:
            identity_issues.append("missing events for a page")
            continue
        info = page_structure(es, full2 / uid, uid, keys, {
            "q_ns": q_ns, "part": part,
            "no_cross_page_overlap": uid not in overlap_pages})
        info["_page_dir"] = str(full2 / uid)
        info["_skipped_regions"] = sorted({r for e in es if e.get("stage") == "request"
                                           and e.get("state") == "skipped"
                                           for r in (e.get("regions") or [])})
        skipped_regions_total += info["skipped_events"]
        # retain raw primary attribution only for the A association comparison
        raw_attempts = []
        for a in info["paired"]["attempts"]:
            raw_regions = list(a["regions"])
            raw_attempts.append({"raw_regions": raw_regions, "trial": a["trial"],
                                 "state": a["state"]})
        info["_raw_attempts"] = raw_attempts
        page_infos.append(info)
    if len(page_infos) != C.EXPECTED_PAGES:
        identity_issues.append("page count differs from 1651")
    # ---- A ledger aggregates -------------------------------------------------
    group_pages = Counter(p["group"] for p in page_infos)
    group_sources = defaultdict(set)
    for p in page_infos:
        group_sources[p["group"]].add(p["source"])
    group_counts = {g: (group_pages[g], len(group_sources[g])) for g in C.EXPECTED_GROUPS}
    if group_counts != C.EXPECTED_GROUPS:
        identity_issues.append("group page/source inventory differs")
    part_crops = Counter()
    all_parts = Counter()
    for p in page_infos:
        part_crops[p["part"]] += p["entries"]
        all_parts[p["part"]] += 1
    if all_parts != Counter(C.EXPECTED_PARTS) or part_crops != Counter(C.EXPECTED_CROPS):
        identity_issues.append("page/crop segment totals differ")
    sum_raw_boxes = sum(p["raw_boxes"] for p in page_infos)
    first_boxes = sum(p["raw_boxes"] for p in page_infos[:138])
    sum_merged = sum(p["post_merge_blocks"] for p in page_infos)
    first_merged = sum(p["post_merge_blocks"] for p in page_infos[:138])
    if (first_boxes, sum_raw_boxes - first_boxes, sum_raw_boxes) != C.EXPECTED_RAW_BOXES:
        identity_issues.append("raw box totals differ")
    if (first_merged, sum_merged - first_merged, sum_merged) != C.EXPECTED_MERGED_BLOCKS:
        identity_issues.append("post-merge block totals differ")
    begin_count = sum(1 for e in events_all if e.get("stage") == "request"
                      and e.get("state") == "begin")
    ok_count = sum(1 for e in events_all if e.get("stage") == "response"
                   and e.get("state") == "ok")
    err_count = sum(1 for e in events_all if e.get("stage") == "response"
                    and e.get("state") == "error")
    skipped_count = sum(1 for e in events_all if e.get("stage") == "request"
                        and e.get("state") == "skipped")
    sdk_retry_count = sum(1 for e in events_all if e.get("stage") == "request"
                          and e.get("state") == "begin" and (e.get("attempt") or 1) > 1)
    trial2_begin = sum(1 for e in events_all if e.get("stage") == "request"
                       and e.get("state") == "begin" and e.get("trial") == 2)
    recovery_methods = Counter()
    for p in page_infos:
        recovery_methods.update(p["recovery_methods"])
    resume_count = recovery_methods.get("resume", 0)
    compat_count = recovery_methods.get("compat", 0)
    total_starts = begin_count + resume_count + compat_count
    if begin_count != C.EXPECTED_BEGIN_EVENTS or ok_count != C.EXPECTED_RESPONSE_OK \
            or err_count != C.EXPECTED_RESPONSE_ERROR or skipped_count != C.EXPECTED_SKIPPED_EVENTS:
        identity_issues.append("event ledger counts differ")
    if sdk_retry_count != C.EXPECTED_SDK_RETRIES or trial2_begin != C.EXPECTED_EXTRA_TRIAL2:
        identity_issues.append("retry/trial2 counts differ")
    if resume_count != C.EXPECTED_RESUME_HTTP or compat_count != C.EXPECTED_COMPAT_CLI \
            or total_starts != C.EXPECTED_TOTAL_STARTS:
        identity_issues.append("extra attempt counts differ")
    # fallback obligations: trial-2 assembly entries
    fallback_entries = 0
    fallback_requests = 0
    for p in page_infos:
        page_fallback = 0
        for e in events_by[p["uid"]]:
            if e.get("trial") == 2 and e.get("stage") == "select" and e.get("state") == "ok":
                for ref in e.get("objects", []):
                    if ref.get("role") == "assembly_settings":
                        obj = E.object_json(full2, ref["sha256"])
                        if "entries" in obj:
                            fallback_entries += len(obj["entries"])
                            page_fallback += len(obj["entries"])
        p["fallback_entries"] = page_fallback
    fallback_requests = trial2_begin
    logical_obligations = C.EXPECTED_TOTAL_CROPS + fallback_entries
    # page-138 binding
    p138 = next((p for p in page_infos if p["group"] == "Z" and p["repair"] and
                 len(p["slots"]) == 21), None)
    if p138 is None:
        p138 = next((p for p in page_infos if p["slots"] and len(p["slots"]) == 21
                     and p["skipped_events"] and p["repair"]), None)
    page138 = {"found": bool(p138)}
    if p138:
        raw_regs = Counter()
        for a in p138["paired"]["attempts"]:
            for r in a["regions"]:
                raw_regs[r] += 1
        fixed_regs = Counter()
        for a in p138["attempts"]:
            for r in a["bound_regions"]:
                fixed_regs[r] += 1
        page138.update({
            "regions": len(p138["slots"]), "http_begins": len(p138["paired"]["attempts"]),
            "raw_unique_regions": len([r for r, n in raw_regs.items() if n == 1]),
            "raw_duplicate_owners": sum(1 for r, n in raw_regs.items() if n > 1),
            "raw_missing_owners": len(set(p138["slots"]) - set(raw_regs)),
            "repaired_unique_bindings": sum(1 for s in p138["slots"]
                                            if fixed_regs.get(s) == 1),
            "repaired_owner_multiplicity": sorted(fixed_regs.values())[-1]
            if fixed_regs else None,
            "repair_written_files": p138["repair"]["written_files"],
            "repair_model_calls": 0,
        })
        if page138["repaired_unique_bindings"] != 21:
            identity_issues.append("page 138 repaired bindings differ")
    else:
        identity_issues.append("page 138 repair evidence not found")
    reconciled = not identity_issues
    # ---- B screening: three passes, page-by-page, offline --------------------
    ctrl = controls.run_controls()
    control_receipt = {"synthetic": ctrl, "network_guard_attempts": GuardSocket.attempts,
                       "forbidden_modules_loaded": sorted(m for m in
                           ("paddle", "paddleocr", "torch", "transformers", "llama_cpp",
                            "onnxruntime") if m in sys.modules)}
    controls_passed = bool(ctrl["passed"] and GuardSocket.attempts == 0
                           and not control_receipt["forbidden_modules_loaded"])
    page_by_uid = {p["uid"]: p for p in page_infos}
    code_final = {}
    reason_final = {}
    band_final = {}
    label_unknown_count = 0
    decoded_errors = 0
    missing_images = 0
    digest_errors = 0
    mode_errors = 0
    orientation_errors = 0
    unique_hashes = {}
    dims = []
    total_png_bytes = 0
    pass_meta = []
    passes = args.rounds
    page_orders = [list(order), list(order)]
    if passes >= 3:
        perm = sorted(order, key=lambda u: hashlib.sha256(("R008:" + u).encode()).hexdigest())
        page_orders = [list(order), list(order), perm]
    # cache verification of immutable objects only (not pixels)
    for pass_index in range(passes):
        order_pass = page_orders[pass_index] if pass_index < len(page_orders) else list(order)
        wall_t0 = time.perf_counter_ns()
        cpu_t0 = time.process_time_ns()
        pass_scan_total = 0
        pass_decode_total = 0
        first_page_decode = None
        first_page_scan = None
        mismatch = 0
        for page_no, uid in enumerate(order_pass, 1):
            p = page_by_uid[uid]
            items = []
            items_meta = []
            dec_t0 = time.perf_counter_ns()
            for slot, entry in sorted(p["slots"].items(), key=lambda kv: int(kv[0][1:])):
                path_obj = full2 / "objects" / entry["crop_sha256"]
                try:
                    data = E.read_bytes(path_obj)
                except Exception:
                    data = None
                decoded, meta = (None, {"error": "missing"})
                if data is not None:
                    total_bytes = len(data)
                    if pass_index == 0:
                        unique_hashes.setdefault(entry["crop_sha256"], []).append(uid)
                        digest = E.sha256_bytes(data)
                        if digest != entry["crop_sha256"]:
                            digest_errors += 1
                        if entry["declared_bytes"] != total_bytes:
                            digest_errors += 1
                        total_png_bytes += total_bytes
                    decoded, meta = decode_png_rgb(data)
                if decoded is None:
                    p["slots"][slot]["pixel_ok"] = False
                    if data is None:
                        missing_images += 1
                    elif meta.get("format") == "PNG" and meta.get("mode") != "RGB":
                        mode_errors += 1
                    elif meta.get("orientation") not in (None, 1):
                        orientation_errors += 1
                    else:
                        decoded_errors += 1
                    items.append({"label": entry["route_label"],
                                  "rgb": None, "w": None, "h": None})
                    items_meta.append({"slot": slot, "valid": False, "meta": meta})
                else:
                    rgb, w, h = decoded
                    p["slots"][slot]["pixel_ok"] = True
                    p["slots"][slot]["width"] = w
                    p["slots"][slot]["height"] = h
                    if pass_index == 0:
                        dims.append((w, h))
                    items.append({"label": entry["route_label"], "scheduled": True,
                                  "rgb": rgb, "w": w, "h": h,
                                  "entry": entry, "slot": slot})
                    items_meta.append({"slot": slot, "valid": True, "meta": meta})
            dec_t1 = time.perf_counter_ns()
            decode_ns = dec_t1 - dec_t0
            scan_t0 = time.perf_counter_ns()
            checksum = 0
            results = []
            item_times = []
            for item in items:
                checksum += 1
                if item["rgb"] is None or item["w"] is None:
                    from screen import classify as frozen_classify
                    res = frozen_classify(label=item["label"], scheduled=True,
                                          pixels=None, w=0, h=0)
                    item_ns = 0
                else:
                    if pass_index == 0:
                        it0 = time.perf_counter_ns()
                        res = route_rgb(label=item["label"], scheduled=True,
                                        rgb=item["rgb"], w=item["w"], h=item["h"])
                        item_ns = time.perf_counter_ns() - it0
                        p["item_scan_ns"].append(item_ns)
                    else:
                        res = route_rgb(label=item["label"], scheduled=True,
                                        rgb=item["rgb"], w=item["w"], h=item["h"])
                        item_ns = 0
                results.append((item.get("slot"), res.code, res.reason, res.bands))
            # an empty page still pays an inbound check/lookup
            if not items:
                checksum = checksum * 0 + 1
            scan_t1 = time.perf_counter_ns()
            scan_ns = scan_t1 - scan_t0
            if scan_ns <= 0:
                scan_ns = 1  # a real non-empty loop is never zero; guard only
            p["pass_scan_ns"].append(scan_ns)
            p["pass_decode_ns"].append(decode_ns)
            p["decode_ns"] = decode_ns if p["decode_ns"] is None else p["decode_ns"]
            pass_decode_total += decode_ns
            pass_scan_total += scan_ns
            if page_no == 1:
                first_page_decode = decode_ns
                first_page_scan = scan_ns
            for slot, code, reason, bands in results:
                if pass_index == 0:
                    code_final[(uid, slot)] = code
                    reason_final[(uid, slot)] = reason
                    band_final[(uid, slot)] = bands
                    if code == "UNKNOWN":
                        label_unknown_count += 1
                else:
                    if code_final.get((uid, slot)) != code:
                        mismatch += 1
                        screen_mismatch = True
        wall_t1 = time.perf_counter_ns()
        cpu_t1 = time.process_time_ns()
        pass_meta.append({
            "pass": pass_index + 1, "pages": len(order_pass), "wall_ms": (wall_t1 - wall_t0) / 1e6,
            "cpu_ms": (cpu_t1 - cpu_t0) / 1e6, "scan_ms": pass_scan_total / 1e6,
            "decode_io_ms": pass_decode_total / 1e6,
            "first_page_decode_ms": first_page_decode / 1e6,
            "first_page_scan_ms": first_page_scan / 1e6,
            "mismatches": mismatch, "working_set": working_set(),
            "order": "plan" if pass_index < 2 else "anonymous_sha256_permutation",
        })
    # final per-page timing and codes
    for p in page_infos:
        scans = p["pass_scan_ns"]
        p["scan_ns"] = median3(scans) if scans else None
        if not scans or len(scans) != passes or any(s is None or s <= 0 for s in scans):
            p["scan_valid"] = False
        else:
            p["scan_valid"] = True
    total_mismatch = sum(x["mismatches"] for x in pass_meta)
    screen_verified = bool(passes == 3 and total_mismatch == 0
                           and missing_images == 0 and decoded_errors == 0
                           and digest_errors == 0 and mode_errors == 0
                           and orientation_errors == 0
                           and all(p["scan_valid"] for p in page_infos))
    write_items_snapshot = {"items": len(code_final)}
    # ---- clean decisions, association table, public/private records ----------
    clean_blocker_counts = Counter()
    assoc_counts = Counter()
    assoc_raw_counts = Counter()
    clean_total = 0
    clean_by_group = Counter()
    clean_by_code = Counter()
    crop_by_group = Counter()
    reason_counts = Counter(reason_final.values())
    bucket_counts = Counter(code_final.values())
    pages_with_clean = set()
    page_anomaly_flags = Counter()
    for p in page_infos:
        for slot, entry in p["slots"].items():
            code = code_final[(p["uid"], slot)]
            entry["code"] = code
            entry["reason"] = reason_final[(p["uid"], slot)]
            pixel_ok = code != "UNKNOWN" or entry["route_label"] == "unknown"
            # pixel evidence validity: unknown only when mapping lacks evidence is
            # not a pixel failure; decode failures are tracked separately.
            blockers = clean_checks(p, slot, entry, entry.get("pixel_ok", True), full2)
            entry["clean_blockers"] = blockers
            entry["clean"] = not blockers
            if entry["clean"]:
                clean_total += 1
                clean_by_group[p["group"]] += 1
                clean_by_code[code] += 1
                pages_with_clean.add(p["uid"])
            else:
                for b in blockers:
                    clean_blocker_counts[b] += 1
            crop_by_group[p["group"]] += 1
            att, resp, rec, rec_resp = association_for_slot(p, slot)
            assoc_counts[association_class(att + rec, resp + rec_resp)] += 1
            r_att, r_resp, r_rec, r_rec_resp = association_for_slot(p, slot, raw_primary_binding=True)
            assoc_raw_counts[association_class(r_att + r_rec, r_resp + r_rec_resp)] += 1
        flags = set()
        if p["row"]["action"] != "identity" or p["row"]["case"] != "OK":
            flags.add("non_identity_or_non_ok")
        if p["recovery_attempts"]:
            flags.add("unrecorded_recovery_attempts")
        if p["skipped_events"]:
            flags.add("skipped_events")
        if p["repair"]:
            flags.add("offline_attribution_repair")
        if p["paired"]["unpaired_begins"] or p["paired"]["orphan_responses"]:
            flags.add("unpaired_attempt")
        if any(a["attempt_no"] not in (1, None) for a in p["attempts"]):
            flags.add("retry_attempt")
        if any(a["trial"] == 2 for a in p["attempts"]):
            flags.add("recovery_trial")
        p["anomaly_flags"] = sorted(flags)
        for f in flags:
            page_anomaly_flags[f] += 1
    # ---- private normalized files -------------------------------------------
    groups = {"Z": [], "Adapt": [], "H": [], "L": [], "X": []}
    for p in page_infos:
        crops = [{"slot": slot, "code": entry["code"], "clean": bool(entry["clean"])}
                 for slot, entry in sorted(p["slots"].items(), key=lambda kv: int(kv[0][1:]))]
        windows = []
        for a in p["attempts"]:
            if not a["valid_time"]:
                continue
            windows.append({"attempt": a["attempt"], "slot": a["slot"],
                            "start_ns": a["start_rel"], "end_ns": a["end_rel"]})
        windows.sort(key=lambda w: (w["start_ns"], w["attempt"]))
        rec = {"page": p["uid"], "source": p["source"], "group": p["group"],
               "part": p["part"], "scan_ns": p["scan_ns"], "wall_ns": p["wall_ns"],
               "clock_ok": bool(p["clock_ok"]), "quantum_ns": q_ns,
               "crops": crops, "windows": windows}
        groups[p["group"]].append(rec)
    files_meta = {}
    for g, rows in groups.items():
        data = "".join(json.dumps(r, ensure_ascii=False, sort_keys=True,
                                  separators=(",", ":"), allow_nan=False) + "\n"
                       for r in rows).encode("utf-8")
        (out / f"{g}.jsonl").write_bytes(data)
        files_meta[g] = E.sha256_bytes(data)
    adapter_sha, adapter_files = adapter_digest()
    # control + input evidence manifest
    evidence_manifest = {
        "schema": "hd.r008.evidence.v1",
        "raw": {
            "events.jsonl": file_identity(full2 / "events.jsonl"),
            "pages.jsonl": file_identity(full2 / "pages.jsonl"),
            "run.json": file_identity(full2 / "run.json"),
            "index.json": file_identity(full2 / "index.json"),
            "keys.csv": file_identity(keys_path),
            "full-02-plan.json": file_identity(plan_path),
            "plan/private.json": file_identity(plan_private_path),
            "OmniDocBench.json": file_identity(gt_path),
            "run_id": run.get("run_id"), "plan_sha256": run.get("plan_sha256"),
            "config_sha256": run.get("config_sha256"), "model_sha256": run.get("model_sha256"),
        },
        "clock": qinfo,
        "controls_receipt": control_receipt,
        "adapter_files": adapter_files,
        "pins": {"keys": C.PIN_KEYS_SHA256, "gt": C.PIN_GT_SHA256,
                 "p0r_input": C.PIN_P0R_INPUT_SHA256},
    }
    evidence_sha = E.sha256_bytes(E.canonical(evidence_manifest))
    (out / "evidence_manifest.json").write_text(
        json.dumps(evidence_manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8")
    checks = {"reconciled": bool(reconciled), "screen_verified": bool(screen_verified),
              "controls_passed": bool(controls_passed)}
    inputs = {"schema": C.SCHEMA_INPUTS, "files": files_meta,
              "adapter_sha": adapter_sha, "evidence_sha": evidence_sha, "checks": checks}
    (out / "inputs.json").write_text(
        json.dumps(inputs, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8")
    # private per-entry table (no text, no public paths)
    with (out / "entries_private.jsonl").open("x", encoding="utf-8", newline="\n") as f:
        for p in page_infos:
            for slot, entry in sorted(p["slots"].items(), key=lambda kv: int(kv[0][1:])):
                f.write(json.dumps({
                    "page": p["uid"], "source": p["source"], "group": p["group"],
                    "part": p["part"], "slot": slot, "code": entry["code"],
                    "clean": bool(entry["clean"]), "raw_label": entry["raw_label"],
                    "coarse": entry["coarse"], "prompt": entry["prompt"],
                    "width": entry.get("width"), "height": entry.get("height"),
                    "clean_blockers": entry["clean_blockers"],
                }, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n")
    with (out / "pages_private.jsonl").open("x", encoding="utf-8", newline="\n") as f:
        for p in page_infos:
            f.write(json.dumps({
                "page": p["uid"], "source": p["source"], "group": p["group"],
                "part": p["part"], "entries": p["entries"],
                "windows": len(p["attempts"]), "clock_ok": bool(p["clock_ok"]),
                "http_begins": p["http_begins"], "response_ok": p["response_ok"],
                "response_error": p["response_error"], "sdk_retries": p["sdk_retries"],
                "trial2_begins": p["trial2_begins"],
                "fallback_entries": p["fallback_entries"],
                "raw_wall_ns": p["raw_wall_ns"], "wall_ns": p["wall_ns"],
                "scan_ns": p["scan_ns"],
                "missing_attempts": p["missing_attempts"],
                "recovery_attempts": p["recovery_attempts"],
                "skipped_events": p["skipped_events"],
                "repair": bool(p["repair"]),
                "anomaly_flags": p.get("anomaly_flags", []),
            }, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n")
    # audit aggregate (private; contains no raw text)
    pass_totals = [x["scan_ms"] for x in pass_meta]
    page_scan_ms = [p["scan_ns"] / 1e6 for p in page_infos if p["scan_ns"]]
    item_scan_ms = [x / 1e6 for p in page_infos for x in p["item_scan_ns"]]
    audit = {
        "schema": C.SCHEMA_AUDIT, "started_utc": start_utc,
        "finished_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "identity": {"keys_sha256": keys_sha, "gt_sha256": gt_sha,
                     "plan_sha256": run.get("plan_sha256"), "run_id": run.get("run_id"),
                     "config_sha256": run.get("config_sha256"), "model_sha256": run.get("model_sha256"),
                     "trace_index_mismatches": trace_issues, "identity_issues": identity_issues},
        "checks": checks, "inputs_sha256": E.sha256_file(out / "inputs.json"),
        "adapter_sha": adapter_sha, "evidence_sha": evidence_sha,
        "A": {
            "pages": len(page_infos), "sources": sum(len(v) for v in group_sources.values()),
            "groups": {g: {"pages": group_counts[g][0], "sources": group_counts[g][1],
                           "crops": crop_by_group[g]} for g in groups},
            "parts": {"first": {"pages": all_parts["first"], "crops": part_crops["first"]},
                      "cont": {"pages": all_parts["cont"], "crops": part_crops["cont"]}},
            "raw_boxes": {"first": first_boxes, "cont": sum_raw_boxes - first_boxes,
                          "total": sum_raw_boxes},
            "post_merge_blocks": {"first": first_merged, "cont": sum_merged - first_merged,
                                  "total": sum_merged},
            "crop_entries": {"first": part_crops["first"], "cont": part_crops["cont"],
                             "total": sum(part_crops.values())},
            "block_crops_total": sum(p["block_crops"] for p in page_infos),
            "initial_obligations": C.EXPECTED_TOTAL_CROPS,
            "fallback_obligations": fallback_entries,
            "logical_obligations": logical_obligations,
            "physical_starts": {"http_events": begin_count, "resume_http": resume_count,
                                "compat_cli": compat_count, "total": total_starts},
            "requests": {"begin": begin_count, "response_ok": ok_count,
                         "response_error": err_count, "skipped_events": skipped_count,
                         "sdk_retry_attempts": sdk_retry_count, "trial2_begins": trial2_begin},
            "recovery": {"resume_http": resume_count, "compat_cli": compat_count,
                         "pages_with_unrecorded_attempts": sum(
                             1 for p in page_infos if p["recovery_attempts"]),
                         "missing_attempts": sum(p["missing_attempts"] for p in page_infos)},
            "page138": page138,
            "association_repaired": dict(assoc_counts),
            "association_raw": dict(assoc_raw_counts),
            "page_anomaly_flags": dict(page_anomaly_flags),
            "pages_with_zero_entries": sum(1 for p in page_infos if p["entries"] == 0),
        },
        "B": {
            "entries": len(code_final), "unique_crop_sha256": len(unique_hashes),
            "bucket_counts": dict(bucket_counts), "reason_counts": dict(reason_counts),
            "screen_rejected_or_unknown": sum(v for k, v in bucket_counts.items()
                                               if k not in C.COARSE_MAP.values()),
            "missing_images": missing_images, "decode_errors": decoded_errors,
            "digest_errors": digest_errors, "mode_errors": mode_errors,
            "orientation_errors": orientation_errors, "unknown_total": label_unknown_count,
            "png_bytes": total_png_bytes,
            "dimensions": {"min_w": min(d[0] for d in dims) if dims else None,
                           "max_w": max(d[0] for d in dims) if dims else None,
                           "min_h": min(d[1] for d in dims) if dims else None,
                           "max_h": max(d[1] for d in dims) if dims else None,
                           "total_pixels": sum(d[0] * d[1] for d in dims)},
            "passes": pass_meta, "pass_scan_totals_ms": pass_totals,
            "screen_verified": screen_verified, "classification_mismatches": total_mismatch,
            "page_scan_ms_stats": stats(page_scan_ms), "item_scan_ms_stats": stats(item_scan_ms),
            "clean_total": clean_total, "clean_by_group": dict(clean_by_group),
            "clean_by_code": dict(clean_by_code), "clean_blockers": dict(clean_blocker_counts),
            "pages_with_clean": len(pages_with_clean),
            "clock": qinfo,
            "clock_ok_pages": sum(1 for p in page_infos if p["clock_ok"]),
            "clock_incomplete_pages": sum(1 for p in page_infos if not p["clock_ok"]),
            "raw_hist_e_ms": sum(p["raw_wall_ns"] for p in page_infos) / 1e6,
            "wall_guarded_ms": sum(p["wall_ns"] for p in page_infos) / 1e6,
            "cross_page_overlap_pairs": overlap_pairs, "max_active_pages": max_active,
            "raw_box_pages": sum(1 for p in page_infos if p["raw_boxes"] == 0),
            "merged_zero_pages": sum(1 for p in page_infos if p["post_merge_blocks"] == 0),
        },
        "raw_label_counts": dict(Counter(entry["raw_label"] for p in page_infos
                                         for entry in p["slots"].values())),
        "coarse_counts": dict(Counter(entry["coarse"] for p in page_infos
                                      for entry in p["slots"].values())),
        "prompt_counts": dict(Counter(entry["prompt"] for p in page_infos
                                      for entry in p["slots"].values())),
        "prompt_mismatch_entries": sum(1 for p in page_infos for entry in p["slots"].values()
                                       if not entry["prompt_ok"]),
        "forbidden_modules_before": forbidden_before,
        "network_guard_attempts": GuardSocket.attempts,
        "synthetic_controls": ctrl,
        "screen_mismatch": total_mismatch,
        "commands": {"module": "scripts.r008.adapter build", "rounds": passes,
                     "python": sys.version.split()[0], "platform": platform.platform(),
                     "pillow": __import__("PIL").__version__, "numpy": np.__version__},
    }
    (out / "build_audit.json").write_text(
        json.dumps(audit, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8")
    socket.socket = old_socket
    socket.create_connection = old_connect
    print("BUILD", "reconciled", reconciled, "screen_verified", screen_verified,
          "controls_passed", controls_passed, "entries", len(code_final))
    if identity_issues:
        print("IDENTITY_ISSUES", " | ".join(identity_issues))
    return audit


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="command", required=True)
    b = sub.add_parser("build")
    b.add_argument("--full2", required=True)
    b.add_argument("--judge-root", required=True)
    b.add_argument("--plan", required=True)
    b.add_argument("--plan-private", required=True)
    b.add_argument("--keys", required=True)
    b.add_argument("--gt", required=True)
    b.add_argument("--out", required=True)
    b.add_argument("--rounds", type=int, default=3)
    sub.add_parser("controls")
    a = p.parse_args(argv)
    if a.command == "controls":
        controls.self_test()
        return 0
    if a.rounds not in (1, 2, 3):
        raise SystemExit("rounds must be 1..3")
    try:
        build(a)
        return 0
    except Exception as exc:
        print("BUILD_STOP", type(exc).__name__, str(exc)[:500], file=sys.stderr)
        traceback.print_exc(limit=3, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
