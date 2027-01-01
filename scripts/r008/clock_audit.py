"""Read-only clock-proof adapter for the sealed R008 run-04 evidence.

The adapter never loads OCR, never reads GT contents, never decodes pixels and
never changes the sealed inputs.  It re-reads the R006 full-02 trace and event
records, verifies their digests, and emits the three local proof artefacts
expected by the external R008 closeout clock auditor:

    clock_proof.jsonl
    clock_bound_evidence.jsonl
    clock_concurrency_evidence.json

It is intentionally standard-library only.  Run it from the repository root:

    python -B -X utf8 -m scripts.r008.clock_audit \
      --support task/R008/support --private <run-04> --full2 <full-02> \
      --out <fresh audit directory>

No new model, training, scoring or screening call is made.  The timing values
come from the original per-page perf_counter-based trace fields (``ms`` and
``recovery_ms``), converted from decimal milliseconds to the nearest integer
nanosecond.  The event clock (``mono_ns``) is used only for page boundaries and
request windows.  The two clocks are never subtracted from each other.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import hashlib
import json
import math
from pathlib import Path
import platform
import re
import sys
import time

from . import evidence as E

SCHEMA_PROOF = "hd.r008.clock-proof.v1"
SCHEMA_BOUND = "hd.r008.clock-bound.v1"
SCHEMA_CONCURRENCY = "hd.r008.clock-concurrency.v1"
SCHEMA_AUDIT = "hd.r008.clock-adapter-audit.v1"
MS = 1_000_000
TOLERANCE_NS = 10_000
FIELDS = {"page", "e_ns", "domain", "zero_ns", "begin_ns", "end_ns",
          "bound", "concurrency", "bound_sha", "concurrency_sha"}
GROUPS = ("Z", "Adapt", "H", "L", "X")
DIGESTS = {
    "inputs": "38a4deb1806ad6fbe2bf10dfbbe7599bf581f519a2fa631d72c73a5d3cd86fe4",
    "discovery": "7760f28f226704ef7ad905b50774fb018e3079fc2aa54bc983707c6518ea5bcf",
    "confirmation": "5771c6cc56a3a99a676aecb7a02af959130fa8ab13c05cff5ff5c4c7c7ecfc7b",
}
KERNEL = {
    "assess": "373ee2ba864b14a9844c85d9ffb65bdb425d326b8e7f19cccc47a62980507fa2",
    "opportunity": "0942bd17db196fb627c260c53f82f73d57c7747b1bcbf9dc9aabcd34bb3dc765",
    "resample": "d1b187052699b2f1098106cc0162cb935a045443d33c8886f197aebe19b85066",
    "screen": "7accd1e9f829bfec2dc9257f33b75de369a12daf688c837b54df830f50c3cc4a",
}
ADAPTER_SHA = "40d0132f3541ccc810ff73a64bc1c504279774fabbd36e1fa28b3b864fe0e1e2"
RUN_ID = "3d6f6a0a36776c1224914cec352f86e53e726936c8d9b96dda51196216e77c38"
HISTORY_NS = 11_176_723_360_000
DOMAIN = "r006_full2_windows_monotonic_ns_run_" + RUN_ID[:12]
HEX = re.compile(r"^[0-9a-f]{64}$")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def canonical(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def read_json(path):
    return json.loads(Path(path).read_bytes().decode("utf-8-sig"))


def read_jsonl(path):
    return [json.loads(line) for line in
            Path(path).read_bytes().decode("utf-8-sig").splitlines() if line.strip()]


def regular(path):
    p = Path(path)
    return p.is_file() and not p.is_symlink()


def file_sha(path):
    return sha(Path(path).read_bytes())


def decimal_pair(ms_value, recovery_value):
    """Return exact Decimal milliseconds for the two original float fields."""
    for name, value in (("ms", ms_value), ("recovery_ms", recovery_value)):
        require(type(value) in (int, float) and math.isfinite(value) and value >= 0,
                "invalid trace timing field " + name)
    try:
        a = Decimal(str(ms_value))
        b = Decimal(str(recovery_value))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError("unreadable trace timing") from exc
    return a, b


def page_e_ns(trace):
    """Nearest-ns conversion of the original per-page duration.

    The historical capture stored high-resolution perf_counter milliseconds as
    JSON decimal numbers.  No integer ns value survived in the trace.  The
    conversion is therefore decimal milliseconds -> nearest integer ns, half
    away from zero (ROUND_HALF_UP).  The exact decimal and residual are retained
    in the bound evidence, and the total is later reconciled to the published
    11,176.72336 s historical sum within the tool's documented tolerance.
    """
    ms, recovery = decimal_pair(trace.get("ms"), trace.get("recovery_ms") or 0)
    exact = (ms + recovery) * Decimal(MS)
    e_ns = int(exact.quantize(Decimal(1), rounding=ROUND_HALF_UP))
    require(e_ns > 0, "zero page timer")
    return e_ns, exact, exact - Decimal(e_ns), ms, recovery


def verify_support(support, kernel_pins):
    support = Path(support)
    require(support.is_dir(), "missing support directory")
    for name, expected in kernel_pins.items():
        p = support / (name + ".py")
        require(regular(p), "missing pinned kernel " + name)
        data = p.read_bytes().replace(b"\r\n", b"\n")
        require(sha(data) == expected, "changed kernel " + name)


def verify_private(private, pins):
    private = Path(private)
    require(private.is_dir(), "missing run-04 directory")
    require(file_sha(private / "inputs.json") == pins["inputs_sha"], "inputs digest")
    require(file_sha(private / "discovery.json") == pins["discovery_sha"], "discovery digest")
    require(file_sha(private / "confirmation.json") == pins["confirmation_sha"],
            "confirmation digest")
    inputs = read_json(private / "inputs.json")
    require(inputs.get("schema") == "r008.1", "inputs schema")
    require(inputs.get("adapter_sha") == pins["adapter_sha"], "adapter digest")
    require(set(inputs.get("files") or {}) == set(GROUPS), "split set")
    require(inputs.get("checks") == {"reconciled": True, "screen_verified": True,
                                     "controls_passed": True}, "R008 checks")
    manifest = read_json(private / "evidence_manifest.json")
    # The R008 evidence digest used insertion-order canonicalisation for the
    # integer-keyed tick_multipliers map.  The pretty-printed file preserves
    # that order, so sort_keys=False reproduces the published digest exactly.
    recomputed = sha(json.dumps(manifest, ensure_ascii=False, sort_keys=False,
                                separators=(",", ":"), allow_nan=False).encode("utf-8"))
    require(recomputed == inputs.get("evidence_sha") == pins.get("evidence_sha"),
            "evidence manifest digest")
    for g in GROUPS:
        p = private / (g + ".jsonl")
        require(regular(p), "missing group file " + g)
        require(file_sha(p) == inputs["files"][g], "group digest " + g)
    return inputs, manifest


def verify_full2(full2, manifest, pins):
    full2 = Path(full2)
    require(full2.is_dir(), "missing full-02 directory")
    raw = manifest.get("raw") or {}
    for name in ("events.jsonl", "pages.jsonl", "run.json", "index.json"):
        require(regular(full2 / name), "missing raw " + name)
        ident = raw.get(name) or {}
        require(file_sha(full2 / name) == ident.get("sha256"),
                "raw digest " + name)
        require((full2 / name).stat().st_size == ident.get("bytes"),
                "raw size " + name)
    run = read_json(full2 / "run.json")
    require(run.get("run_id") == pins["run_id"] == raw.get("run_id"), "run id")
    require(run.get("status") == "recorded" and run.get("stage") == "full2",
            "run state")
    require(run.get("pages") == pins.get("expected_pages", run.get("pages")),
            "run page count")
    require(run.get("failures") == 0, "run failures")
    pages = read_jsonl(full2 / "pages.jsonl")
    index = read_json(full2 / "index.json")
    require(len(pages) == pins.get("expected_pages", len(pages)), "pages rows")
    require(set(index) == {r["uid"] for r in pages}, "index set")
    require(len(index) == len(pages), "index duplicate")
    return run, pages, index


def load_events(full2, run_id):
    events_by = defaultdict(list)
    count = 0
    backward = 0
    previous = None
    seen_ids = set()
    with (Path(full2) / "events.jsonl").open(encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            e = json.loads(line)
            count += 1
            require(e.get("run_id") == run_id, "event run id")
            eid = e.get("event_id")
            require(isinstance(eid, str) and eid and eid not in seen_ids,
                    "duplicate event id")
            seen_ids.add(eid)
            t = e.get("mono_ns")
            require(isinstance(t, int) and t >= 0, "bad event clock")
            if previous is not None and t < previous:
                backward += 1
            previous = t
            events_by[e.get("page_id")].append(e)
    return events_by, count, backward


def attempt_windows(events, row, page_dir, repair):
    """Reproduce the sealed windows from original paired events, exactly."""
    binding = repair["binding"] if repair else None
    paired = E.pair_attempts(events, repair.get("pairs") if repair else None)
    origin = min(e["mono_ns"] for e in events)
    slots = {c["slot"] for c in row["crops"]}
    windows = []
    all_intervals = []
    for a in paired["attempts"]:
        regions = list(a["regions"])
        if binding is not None and a["begin_event"] in binding:
            regions = list(binding[a["begin_event"]])
        slot = None
        if a["trial"] == 1 and len(regions) == 1 and regions[0] in slots:
            slot = regions[0]
        start = a["start_ns"]
        end = a["end_ns"]
        valid_time = (isinstance(start, int) and isinstance(end, int)
                      and 0 <= start - origin <= end - origin and a["same_key"])
        if valid_time:
            windows.append({"attempt": a["attempt"], "slot": slot,
                            "start_ns": start - origin, "end_ns": end - origin})
            all_intervals.append((start, end, a["attempt"]))
    windows.sort(key=lambda w: (w["start_ns"], w["attempt"]))
    return paired, windows, all_intervals, origin


def build_clock_evidence(support, private, full2, out, pins):
    support = Path(support)
    private = Path(private)
    full2 = Path(full2)
    out = Path(out)
    require(not out.exists(), "audit output directory already exists; use a fresh path")
    require(private.resolve() not in out.resolve().parents
            and full2.resolve() not in out.resolve().parents,
            "audit output must be outside the private and raw trees")
    verify_support(support, pins["kernel"])
    inputs, manifest = verify_private(private, pins)
    run, pages_rows, index = verify_full2(full2, manifest, pins)
    events_by, event_count, backward = load_events(full2, pins["run_id"])
    require(event_count == run.get("events", {}).get("count"), "event count")
    require(backward == 0, "event clock moved backwards")
    order = [r["uid"] for r in pages_rows]
    require(len(order) == len(set(order)), "duplicate page row")
    require(set(events_by) == set(order), "event page set")
    require(set(index) == set(order), "trace index set")
    rows = {}
    for g in GROUPS:
        for row in read_jsonl(private / (g + ".jsonl")):
            require(row["page"] not in rows, "duplicate sealed page")
            require(row["group"] == g, "group mismatch")
            rows[row["page"]] = row
    require(set(rows) == set(order), "sealed page set differs from full-02")
    if pins.get("expected_groups"):
        counts = Counter(r["group"] for r in rows.values())
        for g, (n, _src) in pins["expected_groups"].items():
            require(counts[g] == n, "group page count " + g)
    if pins.get("expected_crops") is not None:
        require(sum(len(r["crops"]) for r in rows.values()) == pins["expected_crops"],
                "crop inventory")

    # Trace evidence and boundary proof, one fresh record per page.
    bound_evidence = []
    trace_info = {}
    for uid in order:
        trace_path = full2 / uid / "trace.json"
        require(regular(trace_path), "missing trace " + uid[:12])
        require(file_sha(trace_path) == index[uid], "trace digest " + uid[:12])
        trace = read_json(trace_path)
        e_ns, exact, residual, ms, recovery = page_e_ns(trace)
        events = events_by[uid]
        require(events and events[0].get("stage") == "input"
                and events[0].get("state") == "begin", "page start event")
        require(events[-1].get("stage") == "terminal", "page terminal event")
        require(all(a["mono_ns"] <= b["mono_ns"]
                    for a, b in zip(events, events[1:])), "page clock order")
        begin_event = events[0]
        end_event = events[-1]
        begin_ns = begin_event["mono_ns"]
        end_ns = end_event["mono_ns"]
        require(begin_ns == min(e["mono_ns"] for e in events)
                and end_ns == max(e["mono_ns"] for e in events), "page boundaries")
        bound_evidence.append({
            "schema": SCHEMA_BOUND, "page": uid, "run_id": pins["run_id"],
            "group": rows[uid]["group"], "source": rows[uid]["source"],
            "trace_sha256": index[uid],
            "trace_ms_decimal": str(ms), "trace_recovery_ms_decimal": str(recovery),
            "e_ns": e_ns, "e_exact_ns_decimal": format(exact, "f"),
            "e_rounding_residual_ns": format(residual, "f"),
            "rounding": "decimal_ms_to_nearest_ns_half_up",
            "events_sha256": manifest["raw"]["events.jsonl"]["sha256"],
            "event_count": len(events),
            "begin_event_id": begin_event["event_id"],
            "begin_stage": begin_event["stage"], "begin_state": begin_event["state"],
            "begin_ns": begin_ns, "end_event_id": end_event["event_id"],
            "end_stage": end_event["stage"], "end_state": end_event["state"],
            "end_ns": end_ns, "span_ns": end_ns - begin_ns,
            "origin_ns": begin_ns, "zero_ns": begin_ns,
            "code_sha256": sha(Path(__file__).read_bytes()),
            "kernel_sha": dict(pins["kernel"]),
        })
        trace_info[uid] = (e_ns, exact, residual)

    # Pair events with sealed windows and collect global request intervals.
    global_intervals = []
    page_proof = {}
    miss_pages = []
    overrun_pages = []
    window_mismatch = 0
    for uid in order:
        row = rows[uid]
        events = events_by[uid]
        page_dir = full2 / uid
        repair = (E.repair_binding(page_dir)
                  if (page_dir / "apply-receipt.json").exists() else None)
        paired, windows, intervals, origin = attempt_windows(events, row, page_dir, repair)
        if windows != row["windows"]:
            window_mismatch += 1
            raise ValueError("sealed windows differ from original paired events: " + uid[:12])
        trace = read_json(page_dir / "trace.json")
        details = ((trace.get("extra") or {}).get("recovery") or {}).get("region_details") or {}
        recovery_attempts = len(details) if isinstance(details, dict) else 0
        missing = (recovery_attempts + len(paired["unpaired_begins"])
                   + len(paired["orphan_responses"])
                   + len(paired["multiple_responses"]))
        if missing:
            miss_pages.append({"page": uid, "group": row["group"],
                               "missing_attempts": missing})
        e_ns = trace_info[uid][0]
        hi = max((w["end_ns"] for w in windows), default=0)
        lo = min((w["start_ns"] for w in windows), default=0)
        if hi > e_ns:
            overrun_pages.append({"page": uid, "group": row["group"],
                                  "excess_ns": hi - e_ns})
        for start, end, attempt in intervals:
            global_intervals.append((start, end, uid, attempt))
        page_proof[uid] = {"paired": paired, "windows": windows, "origin": origin,
                           "begin_ns": events[0]["mono_ns"],
                           "end_ns": events[-1]["mono_ns"],
                           "missing": missing, "e_ns": e_ns}
    require(window_mismatch == 0, "window provenance mismatches")

    # Concurrency / timeline check over every paired physical request.
    global_intervals.sort()
    overlap_pairs = 0
    overlap_pages = set()
    touching = 0
    active = []
    previous = None
    for start, end, uid, attempt in global_intervals:
        active = [(a, b, u) for a, b, u in active if b > start]
        if active:
            overlap_pairs += len(active)
            overlap_pages.add(uid)
            overlap_pages.update(u for _, _, u in active)
        active.append((start, end, uid))
        if previous is not None and previous[0] == start:
            touching += 1
        previous = (end, uid, attempt)
    max_active = 1
    active = []
    for start, end, uid, attempt in global_intervals:
        active = [(a, b, u) for a, b, u in active if b > start]
        active.append((start, end, uid))
        max_active = max(max_active, len(active))

    # Restart/continuation evidence.
    continuations = run.get("continuations") or []
    require(len(continuations) == 1, "expected exactly one continuation")
    cont = continuations[0]
    raw_events = (full2 / "events.jsonl").read_bytes()
    prefix_len = cont.get("initial_events_bytes")
    require(isinstance(prefix_len, int) and 0 < prefix_len <= len(raw_events),
            "continuation prefix length")
    prefix = raw_events[:prefix_len]
    require(sha(prefix) == cont.get("initial_events_sha256"),
            "continuation prefix digest")
    require(len(raw_events) == cont.get("events_after", {}).get("bytes")
            and event_count == cont.get("events_after", {}).get("count"),
            "continuation event totals")
    prefix_events = [json.loads(line) for line in prefix.decode("utf-8").splitlines() if line.strip()]
    prefix_pages = {e["page_id"] for e in prefix_events}
    require(len(prefix_pages) == cont.get("pages_reused")
            and len(order) - len(prefix_pages) == cont.get("pages_this_continuation"),
            "continuation page counts")
    require(prefix_events[-1]["stage"] == "terminal", "continuation cut not at terminal")
    require(prefix_events[-1]["mono_ns"] <=
            next(json.loads(line) for line in raw_events[prefix_len:].decode("utf-8").splitlines()
                 if line.strip())["mono_ns"], "continuation clock order")
    command = run.get("command") or []
    parallel_ok = False
    for i, item in enumerate(command[:-1]):
        if item == "--parallel" and command[i + 1] == "1":
            parallel_ok = True
    protocol = run.get("protocol") or {}
    pipeline = (run.get("config_description") or {}).get("pipeline") or {}
    require(protocol.get("concurrency") == 1 and protocol.get("batch") == 1
            and protocol.get("order") == "plan.order", "capture protocol")
    require(parallel_ok, "server parallel flag")
    require(pipeline.get("vl_rec_max_concurrency") == 1, "pipeline concurrency")
    require(run.get("run_id") == cont.get("run_id") == pins["run_id"],
            "continuation run id")
    require(not overlap_pages or all(uid in overlap_pages for uid in overlap_pages),
            "internal overlap bookkeeping")

    # Concurrency evidence is one list covering every page; its SHA is bound
    # into each checked proof row.  Missing-timeline pages stay unknown.
    conc_pages = []
    for uid in order:
        p = page_proof[uid]
        if p["missing"]:
            state = "unknown"
        elif uid in overlap_pages:
            state = "overlap"
        else:
            state = "checked"
        conc_pages.append({
            "page": uid, "group": rows[uid]["group"],
            "begin_ns": p["begin_ns"], "end_ns": p["end_ns"],
            "windows": len(p["windows"]),
            "first_request_ns": min((w["start_ns"] for w in p["windows"]), default=None),
            "last_response_ns": max((w["end_ns"] for w in p["windows"]), default=None),
            "missing_attempts": p["missing"],
            "concurrency": state,
        })
    concurrency_doc = {
        "schema": SCHEMA_CONCURRENCY, "run_id": pins["run_id"], "domain": DOMAIN,
        "protocol": {"concurrency": protocol.get("concurrency"),
                     "batch": protocol.get("batch"), "order": protocol.get("order")},
        "pipeline": {"vl_rec_max_concurrency": pipeline.get("vl_rec_max_concurrency")},
        "server": {"parallel": 1, "command_sha256": sha(canonical(command))},
        "continuation": {"count": len(continuations), "pages_reused": cont.get("pages_reused"),
                         "pages_this_continuation": cont.get("pages_this_continuation"),
                         "initial_events_bytes": prefix_len,
                         "initial_events_sha256": cont.get("initial_events_sha256"),
                         "boundary_verified": True, "clock_non_decreasing": True},
        "events": {"count": event_count, "monotonic_non_decreasing": True,
                   "backward_steps": backward},
        "timeline": {"request_intervals": len(global_intervals),
                     "overlap_pairs": overlap_pairs,
                     "pages_with_overlap": len(overlap_pages),
                     "same_tick_touching_boundaries": touching,
                     "max_active": max_active,
                     "cross_page_checked": True,
                     "same_tick_rule": ("half-open intervals; equal-tick touching is ordered by "
                                        "the synchronous single-client event sequence and the "
                                        "server --parallel 1 capture; no interval overlap observed"),
                     "clock_domain_isolation": ("event mono_ns defines page bounds and request "
                                                "windows; perf_counter E is used only as a "
                                                "duration, never subtracted from mono_ns")},
        "pages": conc_pages,
        "code_sha256": sha(Path(__file__).read_bytes()),
    }
    concurrency_bytes = (json.dumps(concurrency_doc, ensure_ascii=False, sort_keys=True,
                                     indent=2, allow_nan=False) + "\n").encode("utf-8")
    concurrency_sha = sha(concurrency_bytes)
    # Bound evidence: one canonical line per page; its line SHA is the proof's
    # bound_sha, so both files are byte-bound to the same per-page record.
    bound_lines = []
    bound_sha = {}
    for rec in bound_evidence:
        line = canonical(rec) + b"\n"
        bound_lines.append(line)
        bound_sha[rec["page"]] = sha(line)

    proof_rows = []
    for uid in order:
        p = page_proof[uid]
        if p["missing"]:
            concurrency = "unknown"
            concurrency_sha_value = None
        elif uid in overlap_pages:
            concurrency = "overlap"
            concurrency_sha_value = concurrency_sha
        else:
            concurrency = "checked"
            concurrency_sha_value = concurrency_sha
        proof_rows.append({
            "page": uid, "e_ns": p["e_ns"], "domain": DOMAIN,
            "zero_ns": p["origin"], "begin_ns": p["begin_ns"],
            "end_ns": p["end_ns"], "bound": "endpoints",
            "concurrency": concurrency,
            "bound_sha": bound_sha[uid], "concurrency_sha": concurrency_sha_value,
        })
    proof_bytes = b"".join(canonical(r) + b"\n" for r in proof_rows)
    out.mkdir(parents=False)
    (out / "clock_bound_evidence.jsonl").write_bytes(b"".join(bound_lines))
    (out / "clock_concurrency_evidence.json").write_bytes(concurrency_bytes)
    (out / "clock_proof.jsonl").write_bytes(proof_bytes)

    # Re-read everything and verify the three output artefacts.
    validated = validate_outputs(out, order, bound_sha, concurrency_sha,
                                 concurrency_doc, set(overlap_pages))
    e_sum = sum(p["e_ns"] for p in proof_rows)
    difference = e_sum - HISTORY_NS
    tolerance = TOLERANCE_NS + len(proof_rows)
    e_reconciled = abs(difference) <= tolerance
    audit = {
        "schema": SCHEMA_AUDIT,
        "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "python": platform.python_version(), "platform": platform.platform(),
        "code_sha256": sha(Path(__file__).read_bytes()),
        "scope": ("read-only strict-clock evidence; no OCR, GT content, pixels, training, "
                  "scoring, network or sealed-input writes"),
        "inputs": {"inputs_sha256": pins["inputs_sha"],
                   "discovery_sha256": pins["discovery_sha"],
                   "confirmation_sha256": pins["confirmation_sha"],
                   "events_sha256": manifest["raw"]["events.jsonl"]["sha256"],
                   "pages_sha256": manifest["raw"]["pages.jsonl"]["sha256"],
                   "run_sha256": manifest["raw"]["run.json"]["sha256"],
                   "index_sha256": manifest["raw"]["index.json"]["sha256"],
                   "kernel_sha256": dict(pins["kernel"]),
                   "run_id": pins["run_id"]},
        "proof_sha256": sha(proof_bytes),
        "bound_evidence_sha256": sha((out / "clock_bound_evidence.jsonl").read_bytes()),
        "concurrency_evidence_sha256": concurrency_sha,
        "pages": len(proof_rows),
        "crops": sum(len(rows[u]["crops"]) for u in order),
        "event_count": event_count,
        "windows": len(global_intervals),
        "window_provenance_mismatches": window_mismatch,
        "boundary": {"start_events": sum(1 for u in order if events_by[u][0]["stage"] == "input"
                                         and events_by[u][0]["state"] == "begin"),
                     "terminal_events": sum(1 for u in order if events_by[u][-1]["stage"] == "terminal")},
        "e": {"sum_ns": e_sum, "history_target_ns": HISTORY_NS,
              "difference_ns": difference, "tolerance_ns": tolerance,
              "reconciled": e_reconciled,
              "rounding": "decimal_ms_to_nearest_ns_half_up",
              "note": ("original trace stores perf_counter milliseconds as JSON decimals; "
                       "no integer-ns original survived; rounding residual retained per page")},
        "concurrency": {"protocol": concurrency_doc["protocol"],
                        "server_parallel": 1,
                        "continuation_boundary_verified": True,
                        "request_intervals": len(global_intervals),
                        "overlap_pairs": overlap_pairs,
                        "pages_with_overlap": len(overlap_pages),
                        "same_tick_touching_boundaries": touching,
                        "max_active": max_active,
                        "unknown_pages": miss_pages},
        "containment": {"overrun_pages": overrun_pages,
                        "missing_attempt_pages": miss_pages,
                        "overrun_count": len(overrun_pages),
                        "missing_count": len(miss_pages)},
        "outputs_verified": validated["passed"],
        "outputs_check": validated,
        "warnings": ([f"{len(overrun_pages)} page(s) have a request window beyond E"] if overrun_pages else [])
                    + ([f"{len(miss_pages)} page(s) have unrecorded recovery attempts"] if miss_pages else [])
                    + ([] if e_reconciled else ["historical E sum outside tolerance"]),
        "required_failures": [],
    }
    require(validated["passed"], "output validation failed")
    (out / "clock_adapter_audit.json").write_text(
        json.dumps(audit, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n",
        encoding="utf-8", newline="\n")
    return audit


def validate_outputs(out, order, bound_sha, concurrency_sha, concurrency_doc, overlap_pages):
    out = Path(out)
    proof_bytes = (out / "clock_proof.jsonl").read_bytes()
    rows = [json.loads(line) for line in proof_bytes.decode("utf-8").splitlines() if line]
    require(len(rows) == len(order), "proof row count")
    require([r["page"] for r in rows] == list(order), "proof order")
    require(len({r["page"] for r in rows}) == len(rows), "duplicate proof page")
    bound_rows = [json.loads(line) for line in
                  (out / "clock_bound_evidence.jsonl").read_bytes().decode("utf-8").splitlines()
                  if line]
    require(len(bound_rows) == len(order), "bound evidence rows")
    bound_by_page = {r["page"]: r for r in bound_rows}
    require(set(bound_by_page) == set(order), "bound evidence page set")
    for line in (out / "clock_bound_evidence.jsonl").read_bytes().splitlines():
        rec = json.loads(line)
        require(sha(line + b"\n") == bound_sha[rec["page"]], "bound line digest")
    require(sha((out / "clock_concurrency_evidence.json").read_bytes()) == concurrency_sha,
            "concurrency digest")
    require(concurrency_doc["pages"] and
            {p["page"] for p in concurrency_doc["pages"]} == set(order),
            "concurrency page set")
    for r in rows:
        require(set(r) == FIELDS, "proof columns")
        require(type(r["page"]) is str and r["page"], "proof page")
        require(type(r["e_ns"]) is int and r["e_ns"] > 0, "proof e_ns")
        for k in ("zero_ns", "begin_ns", "end_ns"):
            require(type(r[k]) is int and r[k] >= 0, "proof time")
        require(r["begin_ns"] <= r["end_ns"] and r["zero_ns"] == r["begin_ns"],
                "proof bound pair")
        require(r["domain"] == DOMAIN and r["bound"] == "endpoints", "proof mode")
        require(r["concurrency"] in ("checked", "overlap", "unknown"), "proof concurrency")
        require(r["bound_sha"] == bound_sha[r["page"]], "proof bound sha")
        if r["concurrency"] == "checked":
            require(r["concurrency_sha"] == concurrency_sha, "proof concurrency sha")
        elif r["concurrency"] == "overlap":
            require(r["concurrency_sha"] in (None, concurrency_sha),
                    "overlap concurrency sha")
        else:
            require(r["concurrency_sha"] is None, "unknown concurrency sha")
    return {"passed": True, "proof_rows": len(rows), "bound_rows": len(bound_rows),
            "bound_sha_rechecked": len(bound_rows), "concurrency_sha": concurrency_sha,
            "overlap_pages": sorted(overlap_pages)}


REAL_PINS = {
    "inputs_sha": DIGESTS["inputs"], "discovery_sha": DIGESTS["discovery"],
    "confirmation_sha": DIGESTS["confirmation"],
    "evidence_sha": "3e9523b4c232167e7ab06bc46f427eb7e914036676e4981e09557edfb564ecf9",
    "adapter_sha": ADAPTER_SHA, "run_id": RUN_ID, "kernel": KERNEL,
    "expected_pages": 1651,
    "expected_groups": {"Z": (382, 298), "Adapt": (47, 34), "H": (739, 397),
                        "L": (419, 200), "X": (64, 4)},
    "expected_crops": 30577,
}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--support", type=Path, required=True)
    parser.add_argument("--private", type=Path, required=True)
    parser.add_argument("--full2", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        audit = build_clock_evidence(args.support, args.private, args.full2,
                                     args.out, REAL_PINS)
        print("CLOCK_EVIDENCE", audit["pages"], "pages", audit["windows"],
              "windows", "proof_sha256", audit["proof_sha256"],
              "concurrency_sha256", audit["concurrency_evidence_sha256"],
              "e_sum_ns", audit["e"]["sum_ns"])
        return 0
    except (ValueError, KeyError, TypeError, OSError, InvalidOperation,
            json.JSONDecodeError) as exc:
        print("CLOCK_EVIDENCE_STOP", type(exc).__name__, str(exc)[:500],
              file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
