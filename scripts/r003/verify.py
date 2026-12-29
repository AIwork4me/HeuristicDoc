"""R003 V · integrity check of a sealed trajectory. Read-only; runs before any replay.

Checks (all must pass before any comparison is computed):
  seal ↔ manifest ↔ events ↔ objects digests; every object file present, no extras, hash = name;
  schema of every event; seq/event_id monotonic and unique; parents exist in the same page+trial;
  region references declared earlier; request/response pairing by request_id+attempt;
  exactly one terminal per page attempt, last in its stream;
  the text consumed at parse equals the last response recorded per region, and each response
  payload's content equals the text recorded with it (a re-sealed swap fails on one of these).
"""
import json
from collections import Counter, defaultdict
from pathlib import Path

from scripts.r003.schema import validate
from scripts.r003.trace import canonical, digest

ROLES = {"pixels", "layout", "transform", "crop", "encoded_image", "request", "raw_response",
         "parsed_blocks", "order", "assembly_settings", "error", "final_md", "final_json"}


def load_json(path):
    return json.loads(Path(path).read_bytes().decode("utf-8-sig"))


def _object_json(run_dir, sha):
    """An object's JSON, or None when it is missing or unreadable (reported by the digest checks)."""
    try:
        return json.loads((run_dir / "objects" / sha).read_bytes().decode("utf8"))
    except (OSError, ValueError):
        return None


def verify(run_dir, schema):
    run_dir = Path(run_dir)
    problems = []
    counts = Counter()
    manifest = load_json(run_dir / "manifest.json")
    seal = load_json(run_dir / "seal.json")
    raw_manifest = (run_dir / "manifest.json").read_bytes()
    if digest(raw_manifest) != seal["manifest_sha256"]:
        problems.append("seal: manifest digest mismatch (tampered manifest or seal)")
    if digest(canonical(manifest["objects"])) != seal["objects_sha256"]:
        problems.append("seal: objects digest mismatch")
    if manifest["events"]["sha256"] != seal["events_sha256"]:
        problems.append("seal: events digest mismatch (tampered seal)")
    if digest((run_dir / "run.json").read_bytes()) != manifest["config_sha256"]:
        problems.append("run.json changed since sealing")
    if digest(canonical(schema)) != manifest["event_schema_sha256"]:
        problems.append("event schema differs from the sealed one")

    # ---- objects -------------------------------------------------------------------------
    index = {o["sha256"]: o for o in manifest["objects"]}
    on_disk = {p.name: p for p in (run_dir / "objects").iterdir() if p.is_file()}
    for name in sorted(set(index) - set(on_disk)):
        problems.append(f"object missing: {name[:12]}")
    for name in sorted(set(on_disk) - set(index)):
        problems.append(f"object not in manifest: {name[:12]}")
    for name, path in on_disk.items():
        if name in index:
            data = path.read_bytes()
            if len(data) != index[name]["bytes"] or digest(data) != name:
                problems.append(f"object corrupted: {name[:12]}")
    counts["objects"] = len(index)
    counts["object_bytes"] = sum(o["bytes"] for o in index.values())
    roles = Counter(r for o in index.values() for r in o["roles"])

    # ---- events --------------------------------------------------------------------------
    raw = (run_dir / "events.jsonl").read_bytes()
    if digest(raw) != manifest["events"]["sha256"] or len(raw) != manifest["events"]["bytes"]:
        problems.append("events.jsonl digest/size mismatch (truncated or edited)")
    lines = raw.split(b"\n")
    if lines and lines[-1] == b"":
        lines.pop()
    else:
        problems.append("events.jsonl does not end with a newline (truncated last event)")
    seen_ids, declared, requests, last_seq, terminal_of, stream_end = {}, defaultdict(set), {}, {}, {}, {}
    stage_state = Counter()
    events = []
    for n, line in enumerate(lines, 1):
        try:
            ev = json.loads(line)
            validate(ev, schema)
        except (ValueError, KeyError, TypeError) as exc:
            problems.append(f"line {n}: invalid event ({str(exc)[:80]})")
            continue
        events.append(ev)
        key = (ev["page_id"], ev["trial"])
        eid = ev["event_id"]
        if eid != f"{ev['page_id']}t{ev['trial']}s{ev['seq']}":
            problems.append(f"{eid}: event_id does not match page/trial/seq")
        if eid in seen_ids:
            problems.append(f"{eid}: duplicate event_id")
        seen_ids[eid] = ev
        if key in terminal_of:
            problems.append(f"{eid}: event after terminal {terminal_of[key]}")
        if ev["seq"] != last_seq.get(key, 0) + 1:
            problems.append(f"{eid}: seq {ev['seq']} not consecutive after {last_seq.get(key, 0)}")
        last_seq[key] = ev["seq"]
        for parent in ev["parents"]:
            p = seen_ids.get(parent)
            if p is None:
                problems.append(f"{eid}: parent {parent} does not exist or comes later")
            elif (p["page_id"], p["trial"]) != key:
                problems.append(f"{eid}: parent {parent} belongs to another page attempt (cross-page reference)")
        if ev["stage"] in ("layout", "select", "crop") and ev["state"] == "ok":
            declared[key].update(ev["regions"])          # these events introduce their regions
        for region in ev["regions"]:
            if region not in declared[key]:
                problems.append(f"{eid}: region {region} was never declared in this page attempt")
        for obj in ev["objects"]:
            entry = index.get(obj["sha256"])
            if entry is None:
                problems.append(f"{eid}: object {obj['sha256'][:12]} not in manifest")
            else:
                if entry["bytes"] != obj["bytes"]:
                    problems.append(f"{eid}: object size differs from manifest")
                if obj["role"] not in entry["roles"]:
                    problems.append(f"{eid}: object role {obj['role']} not registered")
        if ev["stage"] == "request":
            rk = (ev["page_id"], ev["trial"], ev["request_id"], ev["attempt"])
            if rk in requests:
                problems.append(f"{eid}: duplicate request begin for {rk[2]}#{rk[3]}")
            if ev["state"] == "begin":
                requests[rk] = [1, 0, ev["regions"]]
            elif ev["state"] != "skipped":
                problems.append(f"{eid}: request state {ev['state']} is not begin/skipped")
        elif ev["stage"] == "response":
            rk = (ev["page_id"], ev["trial"], ev["request_id"], ev["attempt"])
            if rk not in requests:
                problems.append(f"{eid}: response without request begin ({rk[2]}#{rk[3]})")
            else:
                requests[rk][1] += 1
                if requests[rk][2] != ev["regions"]:
                    problems.append(f"{eid}: response region differs from its request")
            if ev["state"] == "ok":
                # Within one event: the server payload's content is the recorded text. Catches a
                # re-sealed swap even on a page that never reached parse (no consumer recorded).
                payload = next((o for o in ev["objects"] if o["role"] == "raw_response" and o["format"] == "json"), None)
                text = next((o for o in ev["objects"] if o["role"] == "raw_response" and o["format"] == "utf8"), None)
                if payload and text:
                    inner = _object_json(run_dir, payload["sha256"])
                    if inner is not None:                   # missing/corrupt objects are already reported above
                        content = (((inner.get("choices") or [{}])[0].get("message") or {}).get("content") or "")
                        if digest(content.encode("utf8")) != text["sha256"]:
                            problems.append(f"{eid}: response payload content differs from the recorded text (swapped or edited)")
                        counts["response_bindings"] += 1
        if ev["stage"] == "terminal":
            if terminal_of.get(key):
                problems.append(f"{eid}: second terminal for {key}")
            terminal_of[key] = eid
            counts[f"terminal_{ev['state']}"] += 1
            if ev["state"] == "error":
                counts[f"failure_stage_{ev.get('failure_stage')}"] += 1
        stage_state[f"{ev['stage']}.{ev['state']}"] += 1
        stream_end[key] = eid
    for (page, trial, rid, attempt), (begun, answered, _) in requests.items():
        if answered == 0:
            problems.append(f"{page}t{trial}: request {rid}#{attempt} begun but never answered")
        elif answered > 1:
            problems.append(f"{page}t{trial}: request {rid}#{attempt} answered {answered} times")
    per_request = defaultdict(list)
    for (page, trial, rid, attempt) in requests:
        per_request[(page, trial, rid)].append(attempt)
    for (page, trial, rid), attempts in per_request.items():
        if sorted(attempts) != list(range(1, len(attempts) + 1)):
            problems.append(f"{page}t{trial}: request {rid} attempts {sorted(attempts)} not contiguous from 1")
    if sorted(terminal_of) != sorted(stream_end):
        problems.append("some page attempts have no terminal event")
    # ---- stage binding: the text consumed at parse is the last response recorded per region -----
    # Digests cannot see a re-sealed swap of two blocks of one page; this binding can.
    last_ok = defaultdict(dict)
    for ev in events:
        if ev["stage"] == "response" and ev["state"] == "ok":
            for obj in ev["objects"]:
                if obj["role"] == "raw_response" and obj["format"] == "utf8":
                    for region in ev["regions"]:
                        last_ok[(ev["page_id"], ev["trial"])][region] = obj["sha256"]
    for ev in events:
        if ev["stage"] != "parse" or ev["state"] != "ok":
            continue
        for obj in ev["objects"]:
            if obj["role"] != "raw_response" or obj["format"] != "json":
                continue
            raw_results = _object_json(run_dir, obj["sha256"])
            if raw_results is None:                        # missing/corrupt objects are already reported above
                continue
            consumed = raw_results.get("raw_results", {})
            recorded = last_ok.get((ev["page_id"], ev["trial"]), {})
            for region, text in sorted(consumed.items()):
                if region not in recorded:
                    problems.append(f"{ev['event_id']}: region {region} consumed at parse has no recorded response")
                elif digest((text or "").encode("utf8")) != recorded[region]:
                    problems.append(f"{ev['event_id']}: response recorded for {region} is not the text consumed at parse")
            counts["parse_bindings"] += len(consumed)
    from_manifest = sorted(({k: v for k, v in t.items() if k not in ("source", "reason")} for t in manifest["terminals"]),
                           key=lambda t: (t["page_id"], t["trial"]))
    from_events = sorted(({"page_id": k[0], "trial": k[1], "event_id": v, "state": seen_ids[v]["state"],
                           "failure_stage": seen_ids[v].get("failure_stage")} for k, v in terminal_of.items()),
                         key=lambda t: (t["page_id"], t["trial"]))
    if from_manifest != from_events:
        problems.append("manifest terminal list differs from events")
    counts["events"] = len(events)
    counts["event_bytes"] = len(raw)
    counts["page_attempts"] = len(terminal_of)
    counts["requests"] = len(per_request)
    counts["http_attempts"] = len(requests)
    counts["retried_requests"] = sum(1 for v in per_request.values() if len(v) > 1)
    for k, v in stage_state.items():
        counts["stage_" + k] = v
    return {"ok": not problems, "problems": problems[:50], "problem_count": len(problems),
            "counts": dict(sorted(counts.items())), "roles": dict(sorted(roles.items())),
            "seal": {k: v for k, v in seal.items() if k != "schema"}}
