"""Read-only evidence helpers for R006 full-02 and the R007 locked keys.

Only schema, digests, counts and structural booleans are returned. Raw model
text is never logged or returned to the public report by this module.
"""
from __future__ import annotations

from collections import Counter, defaultdict
import hashlib
import json
import os
from pathlib import Path
import re

MS_NS = 1_000_000
Q_NS = 16 * MS_NS
HEX64 = re.compile(r"^[0-9a-f]{64}$")


def canonical(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1 << 20)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def require(ok, message):
    if not ok:
        raise ValueError(message)


def regular_file(path):
    p = Path(path)
    return p.is_file() and not p.is_symlink()


def read_bytes(path):
    p = Path(path)
    require(regular_file(p), "expected a regular evidence file")
    return p.read_bytes()


def read_json(path):
    return json.loads(read_bytes(path).decode("utf-8-sig"))


def read_jsonl(path):
    out = []
    for line in read_bytes(path).decode("utf-8-sig").splitlines():
        if line.strip():
            out.append(json.loads(line))
    return out


def object_bytes(root, digest):
    require(isinstance(digest, str) and HEX64.fullmatch(digest), "bad object digest")
    return read_bytes(Path(root) / "objects" / digest)


def object_json(root, digest):
    return json.loads(object_bytes(root, digest).decode("utf-8"))


def load_plan_order(path):
    plan = read_json(path)
    require(isinstance(plan, dict) and plan.get("phase") == "full", "full plan required")
    order = plan.get("order")
    require(isinstance(order, list) and len(order) == len(set(order)), "plan order invalid")
    return plan


def load_keys(path):
    import csv
    rows = list(csv.DictReader(open(path, encoding="utf-8-sig", newline="")))
    require(rows and rows[0].keys() == {"uid", "group", "split"}, "unexpected keys schema")
    by_uid = {}
    for row in rows:
        uid = row["uid"]
        require(HEX64.fullmatch(uid) and uid not in by_uid, "duplicate or bad uid")
        require(HEX64.fullmatch(row["group"]), "bad source key")
        require(row["split"] in ("Z", "Adapt", "H", "L", "X"), "bad split")
        by_uid[uid] = {"source": row["group"], "group": row["split"]}
    return by_uid


def detect_quantum(events_by_page):
    """Infer the conservative per-endpoint tick guard from archived event timestamps.

    The R006 recorder called time.monotonic_ns(). On the archived Windows host
    values are integer milliseconds but only change on ~15.625 ms ticks. Every
    positive adjacent difference is checked against floor/ceil multiples of
    15.625 ms; the ceiling tick (16 ms) is the conservative endpoint guard.
    """
    positive = []
    zero = 0
    negative = 0
    total = 0
    not_ms = 0
    for events in events_by_page.values():
        times = [e["mono_ns"] for e in events]
        for t in times:
            total += 1
            if not isinstance(t, int) or t < 0:
                not_ms += 1
            elif t % MS_NS:
                not_ms += 1
        for a, b in zip(times, times[1:]):
            d = b - a
            if d < 0:
                negative += 1
            elif d == 0:
                zero += 1
            else:
                positive.append(d)
    if not positive or negative or not_ms:
        return {"q_ns": None, "reason": "clock not integral monotonic milliseconds",
                "events": total, "positive_gaps": len(positive),
                "zero_gaps": zero, "negative_gaps": negative,
                "non_ms_values": not_ms}
    match = True
    tick_counts = Counter()
    for d in positive:
        ms = d / MS_NS
        k = max(1, round(ms / 15.625))
        lo = int(k * 15.625)  # floor for positive rational
        hi = -(-k * 15625 // 1000)  # ceil
        if ms not in (lo, hi):
            match = False
            break
        tick_counts[k] += 1
    if not match or min(positive) != 15 * MS_NS:
        return {"q_ns": None, "reason": "observed gaps are not the archived Windows tick pattern",
                "events": total, "positive_gaps": len(positive),
                "zero_gaps": zero, "negative_gaps": negative,
                "non_ms_values": not_ms, "min_positive_gap_ns": min(positive),
                "max_positive_gap_ns": max(positive)}
    return {"q_ns": Q_NS, "reason": "integer-ms values with 15/16 ms tick increments",
            "events": total, "positive_gaps": len(positive), "zero_gaps": zero,
            "negative_gaps": negative, "non_ms_values": not_ms,
            "min_positive_gap_ns": min(positive),
            "max_positive_gap_ns": max(positive),
            "gap_15ms": sum(1 for d in positive if d == 15 * MS_NS),
            "gap_16ms": sum(1 for d in positive if d == 16 * MS_NS),
            "tick_multipliers": dict(sorted(tick_counts.items())[:20]),
            "gap_distribution_checked": True}


def pair_attempts(events, pair_override=None):
    """Pair physical request.begin and response events by explicit parent links.

    The sealed page-138 repair supplies two explicit begin/response pairs because
    the recorder had attached both duplicate responses to the first begin.
    The override re-pairs existing physical events only; it never adds one.
    """
    by_id = {}
    for e in events:
        eid = e.get("event_id")
        require(isinstance(eid, str) and eid not in by_id, "duplicate or missing event id")
        by_id[eid] = e
    begins = [e for e in events if e.get("stage") == "request" and e.get("state") == "begin"]
    responses = [e for e in events if e.get("stage") == "response"]
    response_by_parent = defaultdict(list)
    orphan_responses = []
    response_by_id = {r.get("event_id"): r for r in responses}
    override_responses = set()
    override_pairs = {}
    if pair_override:
        for begin_id, response_id in pair_override.items():
            require(begin_id in by_id and response_id in response_by_id,
                    "repair pair refers to a missing physical event")
            require(by_id[begin_id].get("stage") == "request"
                    and by_id[begin_id].get("state") == "begin", "repair pair begin mismatch")
            require(response_by_id[response_id].get("stage") == "response",
                    "repair pair response mismatch")
            override_pairs[begin_id] = response_id
            override_responses.add(response_id)
    for r in responses:
        parents = [p for p in (r.get("parents") or []) if p in by_id]
        b = [p for p in parents
             if by_id[p].get("stage") == "request" and by_id[p].get("state") == "begin"]
        if len(b) == 1:
            if r.get("event_id") not in override_responses:
                response_by_parent[b[0]].append(r)
        else:
            orphan_responses.append(r.get("event_id"))
    attempts = []
    unpaired_begins = []
    multiple_responses = []
    for b in begins:
        if b["event_id"] in override_pairs:
            rs = [response_by_id[override_pairs[b["event_id"]]]]
        else:
            rs = response_by_parent.get(b["event_id"], [])
        if len(rs) != 1:
            if not rs:
                unpaired_begins.append(b["event_id"])
            else:
                multiple_responses.append(b["event_id"])
            continue
        r = rs[0]
        requires = (r.get("trial") == b.get("trial") and r.get("request_id") == b.get("request_id")
                    and r.get("attempt") == b.get("attempt"))
        attempts.append({
            "attempt": f"t{b.get('trial')}s{b.get('seq')}",
            "begin_event": b.get("event_id"), "begin_seq": b.get("seq"),
            "response_event": r.get("event_id"), "response_seq": r.get("seq"),
            "trial": b.get("trial"), "attempt_no": b.get("attempt"),
            "request_id": b.get("request_id"),
            "regions": list(b.get("regions") or []),
            "start_ns": b.get("mono_ns"), "end_ns": r.get("mono_ns"),
            "state": r.get("state"), "reason": r.get("reason"),
            "same_key": bool(requires),
            "begin_objects": list(b.get("objects") or []),
            "response_objects": list(r.get("objects") or []),
        })
    return {"attempts": attempts, "unpaired_begins": unpaired_begins,
            "orphan_responses": orphan_responses,
            "multiple_responses": multiple_responses,
            "begins": len(begins), "responses": len(responses),
            "repair_pair_overrides": len(override_pairs)}


def repair_binding(page_dir):
    """Return only the sealed reattribution map for page 138; never add requests."""
    page_dir = Path(page_dir)
    apply_path = page_dir / "apply-receipt.json"
    if not apply_path.exists():
        return None
    apply = read_json(apply_path)
    require(apply.get("schema") == "hd.r006.repair-apply.v1"
            and apply.get("status") == "APPLIED"
            and apply.get("confirmation") == "APPLY_OFFLINE_ATTRIBUTION_REPAIR"
            and apply.get("events_jsonl_modified") is False
            and apply.get("model_calls") == 0, "unrecognized repair receipt")
    repair_path = page_dir / "repair-receipt.json"
    require(sha256_file(repair_path) == apply.get("proposal_receipt_sha256"),
            "proposal receipt digest differs from apply receipt")
    require(sha256_file(page_dir / "trace.json") == apply.get("proposal_trace_sha256"),
            "proposal trace digest differs from apply receipt")
    proposal = read_json(repair_path)
    require(proposal.get("schema") == "hd.r006.repair-proposal.v1"
            and proposal.get("status") == "PROPOSAL_ONLY_NOT_APPLIED"
            and proposal.get("evidence_modified") is False
            and proposal.get("no_model_calls") is True, "unrecognized proposal receipt")
    repaired_path = page_dir / "repaired-events.jsonl"
    require(sha256_file(repaired_path) == apply.get("written_files", {}).get("repaired-events.jsonl"),
            "repaired event digest differs")
    for name, digest in (apply.get("written_files") or {}).items():
        require(regular_file(page_dir / name) and sha256_file(page_dir / name) == digest,
                "repair written file differs: " + name)
    pairs = {}
    for item in (proposal.get("correction") or {}).get("pairs") or []:
        begin_id, response_id = item.get("begin_event_id"), item.get("response_event_id")
        require(isinstance(begin_id, str) and isinstance(response_id, str),
                "repair pair schema differs")
        pairs[begin_id] = response_id
    repaired = read_jsonl(repaired_path)
    binding = {}
    for e in repaired:
        if e.get("stage") == "request" and e.get("state") == "begin":
            binding[e.get("event_id")] = list(e.get("regions") or [])
    return {"binding": binding, "apply_utc": apply.get("applied_utc"),
            "proposal_sha": apply.get("proposal_receipt_sha256"),
            "written_files": len(apply.get("written_files") or {}),
            "pairs": pairs}
