"""R004 · 0.9B request and cost attribution by region class (task/R004/TASK.md §6).

Sources, kept separate:
* ``events.jsonl`` of a sealed B1 run — every request begin / response, the region it belongs to
  (``r{j}`` ↔ post-merge block j) and the block's label; latency per attempt = response mono_ns −
  request begin mono_ns; logical requests = distinct request_id; HTTP attempts = begin events;
  retries = attempts − logical.
* ``server.log`` through ``scripts.r003.audit.stream_audit`` (read-only reuse): server-side
  request starts, image encodings, full prompt-cache hits, prompt-eval ms.

Attribution is by region class (paragraph_title / text / table / display_formula / image / header /
footer / …). "Confirmed correct" comes from the judge's matched blocks with no text / key-field
error for that block; "unknown" is everything the judge could not align. Post-processing saves
zero model requests by construction — the rule only permutes a list after every request has been
made — and the table states that as a measured 0, not an estimate.
"""
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

CLASSES = ("paragraph_title", "text", "table", "display_formula", "formula_number", "image", "figure_title",
           "header", "footer", "footnote", "number", "aside_text", "other")


def _class(label):
    return label if label in CLASSES else "other"


def read_events(run_dir):
    run_dir = Path(run_dir)
    with (run_dir / "events.jsonl").open("rb") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def _load(run_dir, sha):
    return json.loads((Path(run_dir) / "objects" / sha).read_text(encoding="utf8"))


def attribute(run_dir, judge_confirmed=None, judge_wrong=None):
    """Per-class request and latency table. ``judge_confirmed`` = {page_id: set(block_index)} of blocks
    the judge aligned AND whose own content check passed; ``judge_wrong`` = {page_id: set(block_index)} of
    matched blocks whose content check failed (optional). 'confirmed' is 0 / unknown when not given.
    The class of a block is its pipeline label, looked up by region index — never by judge class."""
    run_dir = Path(run_dir)
    events = read_events(run_dir)
    pages = defaultdict(lambda: {"labels": {}, "begins": defaultdict(list), "ok": {}, "errors": 0, "skipped": 0})
    for e in events:
        p = pages[(e["page_id"], e["trial"])]
        if e["stage"] == "crop" and e["state"] == "ok":
            for o in e["objects"]:
                if o["role"] == "transform":
                    for j, m in enumerate(_load(run_dir, o["sha256"])["post_merge_blocks"]):
                        p["labels"][f"r{j}"] = m.get("label")
        elif e["stage"] == "select" and e["state"] == "ok":
            for o in e["objects"]:
                if o["role"] == "assembly_settings":
                    d = _load(run_dir, o["sha256"])
                    for en in d.get("entries", []):
                        p["labels"].setdefault(f"r{en['j']}", p["labels"].get(f"r{en['j']}"))
        elif e["stage"] == "request" and e["state"] == "begin":
            for r in e["regions"]:
                p["begins"][e["request_id"]].append((r, e["attempt"], e["mono_ns"]))
        elif e["stage"] == "request" and e["state"] == "skipped":
            p["skipped"] += 1
        elif e["stage"] == "response" and e["state"] == "ok":
            for r in e["regions"]:
                p["ok"][e["request_id"]] = (r, e["attempt"], e["mono_ns"])
        elif e["stage"] == "response" and e["state"] == "error":
            p["errors"] += 1
    table = {c: {"unique_regions": 0, "confirmed_correct": 0, "confirmed_wrong": 0, "unknown": 0, "logical_requests": 0, "http_attempts": 0,
                 "retries": 0, "attributable_ms": 0.0, "unattributable_requests": 0} for c in CLASSES}
    per_page = {}
    for (page_id, trial), p in sorted(pages.items()):
        if not p["labels"] and not p["begins"]:
            continue
        regions_with_request = set()
        page_ms = 0.0
        for rid, begins in p["begins"].items():
            region = next((r for r, _, _ in begins if r), None)
            label = p["labels"].get(region) if region else None
            c = _class(label)
            regions_with_request.add(region)
            table[c]["logical_requests"] += 1
            table[c]["http_attempts"] += len(begins)
            table[c]["retries"] += len(begins) - 1
            last_begin = begins[-1][2]
            ok = p["ok"].get(rid)
            if ok is not None:
                ms = (ok[2] - last_begin) / 1e6
                table[c]["attributable_ms"] += ms
                page_ms += ms
            else:
                table[c]["unattributable_requests"] += 1
        for region, label in p["labels"].items():
            c = _class(label)
            table[c]["unique_regions"] += 1
            if region not in regions_with_request:
                pass                                     # image-class regions: no request by design
        confirmed = (judge_confirmed or {}).get(page_id, set())
        wrong = (judge_wrong or {}).get(page_id, set())
        for j in confirmed:
            c = _class(p["labels"].get(f"r{j}"))
            if c in table:
                table[c]["confirmed_correct"] += 1
        for j in wrong:
            c = _class(p["labels"].get(f"r{j}"))
            if c in table:
                table[c]["confirmed_wrong"] += 1
        for region in p["labels"]:
            c = _class(p["labels"][region])
            j = int(region[1:]) if region and region[1:].isdigit() else None
            if j is not None and j not in confirmed and j not in wrong:
                table[c]["unknown"] += 1
        per_page[page_id] = {"regions": len(p["labels"]), "logical_requests": len(p["begins"]), "http_attempts": sum(len(b) for b in p["begins"].values()),
                             "response_errors": p["errors"], "skipped_requests": p["skipped"], "attributable_ms": round(page_ms, 3)}
    for c in table:
        table[c]["attributable_ms"] = round(table[c]["attributable_ms"], 3)
    # server side
    server = None
    log = run_dir / "server.log"
    if log.is_file():
        try:
            from scripts.r003.audit import stream_audit
            rep = stream_audit(log)
            counts = rep.get("counts", rep)
            server = {k: counts.get(k) for k in ("request_starts", "releases", "image_encoded_requests", "full_cache_hits",
                                                  "image_decoded", "cache_evictions") if k in counts}
            server["prompt_eval_ms_total"] = counts.get("prompt_eval_ms_total")
            server["eval_ms_total"] = counts.get("eval_ms_total")
        except Exception as exc:                      # the server log is evidence, not a dependency
            server = {"error": f"{type(exc).__name__}: {exc}"[:200]}
    total = {k: sum(t[k] for t in table.values()) for k in ("unique_regions", "confirmed_correct", "confirmed_wrong", "unknown", "logical_requests",
                                                             "http_attempts", "retries", "attributable_ms", "unattributable_requests")}
    return {"per_class": table, "total": total, "per_page": per_page, "server": server,
            "post_processing_requests_saved": 0,
            "note": "post-processing saves 0 model requests by construction: the rule permutes the parsed list after every request was made; "
                    "'confirmed_correct' counts judge-aligned blocks whose own content check passed, 'confirmed_wrong' matched blocks whose check failed, "
                    "'unknown' regions the judge could not align"}


def expensive_correct_regions(run_dir, judge_confirmed, top=5):
    """Regions that were confirmed correct and cost the most: the takeover candidates for R006,
    with their visible filter (label, crop shape) so a mis-takeover can be predicted."""
    run_dir = Path(run_dir)
    events = read_events(run_dir)
    labels, shapes, lat = {}, {}, {}
    for e in events:
        if e["stage"] == "crop" and e["state"] == "ok":
            for o in e["objects"]:
                if o["role"] == "transform":
                    for j, m in enumerate(_load(run_dir, o["sha256"])["post_merge_blocks"]):
                        labels[(e["page_id"], f"r{j}")] = m.get("label")
                        shapes[(e["page_id"], f"r{j}")] = m.get("crop_shape")
        if e["stage"] == "request" and e["state"] == "begin" and e["regions"]:
            lat.setdefault((e["page_id"], e["regions"][0], e["request_id"]), {})["begin"] = e["mono_ns"]
        if e["stage"] == "response" and e["state"] == "ok" and e["regions"]:
            d = lat.setdefault((e["page_id"], e["regions"][0], e["request_id"]), {})
            d["end"] = e["mono_ns"]
            for o in e["objects"]:
                if o["role"] == "raw_response" and o["format"] == "utf8":
                    d["chars"] = o["bytes"]
    rows = []
    for (pid, region, rid), d in lat.items():
        if "begin" in d and "end" in d and int(region[1:]) in (judge_confirmed.get(pid) or set()):
            rows.append({"page": pid, "region": region, "label": labels.get((pid, region)), "crop_shape": shapes.get((pid, region)),
                         "ms": round((d["end"] - d["begin"]) / 1e6, 3), "chars": d.get("chars")})
    rows.sort(key=lambda r: -r["ms"])
    return rows[:top], len(rows)
