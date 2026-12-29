"""R003 judge · compares replay outputs with the sealed reference, after the replay processes exited.

Only this step may read judge/ (finished outputs). Volatile metadata declared up front:
`res.input_path` and `res.layout_det_res.input_path` (absolute paths). Everything else in the
Markdown bytes and the JSON structure must be identical.
"""
import json
from collections import Counter, defaultdict
from pathlib import Path

from scripts.r003 import replay as rp
from scripts.r003.trace import canonical, digest

VOLATILE = (("res", "input_path"), ("res", "layout_det_res", "input_path"))
STAGE_ORDER = ["input", "layout", "select", "crop", "request", "response", "parse", "order", "output"]


def _strip_volatile(obj):
    obj = json.loads(json.dumps(obj))
    for path in VOLATILE:
        node = obj
        for key in path[:-1]:
            node = node.get(key, {}) if isinstance(node, dict) else {}
        if isinstance(node, dict):
            node.pop(path[-1], None)
    return obj


def _error_class(reason):
    return (reason or "").split(":", 1)[0].strip()


def reference_terms(run_dir):
    run = json.loads((Path(run_dir) / "run.json").read_text(encoding="utf-8"))
    pages = {}
    for row in (json.loads(l) for l in (Path(run_dir) / "pages.jsonl").read_text(encoding="utf8").splitlines() if l.strip()):
        pid = row.get("page_id") or row["page"]
        pages[pid] = {"trial": row["trial"], "ms": row["ms"], "error": row["error"], "md_sha256": row["md_sha256"]}
    terms = {}
    for t in run.get("terminals", []):
        if t.get("source") == "warmup":
            continue
        pid = f"{t['page_id']}-t{t['trial']}"
        entry = {"state": t["state"], "failure_stage": t.get("failure_stage"), "source": t.get("source"),
                 "reason": t.get("reason")}
        if t["state"] == "ok":
            # r002_baseline.measure writes pass i under pass-{i+1}; the first pass sits at the run root
            dst = Path(run_dir) if t["trial"] == 1 else Path(run_dir) / f"pass-{t['trial']}"
            md = dst / "judge" / f"{pid}.md"
            js = dst / "judge" / f"{pid}.json"
            entry.update(md=md.read_bytes(), json=js.read_bytes())
        entry["live_ms"] = pages.get(pid, {}).get("ms")
        terms[pid] = entry
    return terms


def _replay_rows(out_dir):
    out_dir = Path(out_dir)
    if (out_dir / "process-1").is_dir():
        out_dir = out_dir / "process-1"                     # two-process layout: judge the first
    files = sorted(out_dir.glob("replay-[0-9]*.json"), key=lambda p: p.stat().st_mtime)
    if not files:
        raise ValueError(f"No replay summary in {out_dir}")
    summary = json.loads(files[-1].read_text(encoding="utf8"))
    rows = {r["page_id"]: r for r in summary["rows"]}
    outs = {}
    for pid, row in rows.items():
        base = Path(out_dir) / "out" / pid
        if row["state"] == "ok":
            outs[pid] = {"md": base.with_suffix(".md").read_bytes(), "json": base.with_suffix(".json").read_bytes()}
    return summary, rows, outs


def _first_divergence(mode, ref, replay_row, replay_out, parsed_ref):
    """Stage of the first observed difference between reference and replay for one page attempt."""
    if replay_row["state"] == "unresolved":
        return "unresolved"
    if ref["state"] != "ok":
        if replay_row["state"] == "failed" and replay_row.get("failure_stage") == ref.get("failure_stage") \
                and _error_class(replay_row.get("reason")) == _error_class(ref.get("reason")):
            return "match"
        return ref.get("failure_stage") or "unknown"
    if replay_row["state"] != "ok":
        return replay_row.get("failure_stage") or "output"
    md_equal = replay_out["md"] == ref["md"]
    json_equal = _strip_volatile(json.loads(replay_out["json"])) == _strip_volatile(json.loads(ref["json"]))
    if md_equal and json_equal:
        return "match"
    parsed_replay = json.loads(replay_out["json"])["res"]["parsing_res_list"]

    def trip(b):
        return (b.get("block_label", b.get("label")), list(b.get("block_bbox", b.get("bbox"))),
                b.get("block_content", b.get("content")))

    same_blocks = [trip(b) for b in parsed_replay] == [trip(b) for b in parsed_ref]
    if not same_blocks:
        return "parse"
    return "output"


def compare(reference_run, assembly_out=None, response_out=None):
    run_dir = Path(reference_run)
    terms = reference_terms(run_dir)
    ref_parsed = {}
    if (run_dir / "events.jsonl").exists():
        index = {o["sha256"]: o for o in json.loads((run_dir / "manifest.json").read_text(encoding="utf8"))["objects"]}
        for line in (run_dir / "events.jsonl").read_bytes().split(b"\n"):
            if not line:
                continue
            ev = json.loads(line)
            if ev["stage"] == "parse" and ev["state"] == "ok":
                for ref in ev["objects"]:
                    if ref["role"] == "parsed_blocks":
                        pid = f"{ev['page_id']}-t{ev['trial']}"
                        data = json.loads((run_dir / "objects" / ref["sha256"]).read_bytes().decode("utf8"))
                        blocks = data["parsing_res_list"]
                        ref_parsed[pid] = blocks[0] if blocks and isinstance(blocks[0], list) else blocks
    # reference parsed blocks also exist in judge json for A comparison
    for pid, t in terms.items():
        if t["state"] == "ok" and pid not in ref_parsed:
            ref_parsed[pid] = json.loads(t["json"])["res"]["parsing_res_list"]
    report = {"schema": "hd.trace.compare.v1", "reference": str(run_dir.name), "modes": {}}
    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf8"))
    evidence_bytes = manifest["events"]["bytes"] + sum(o["bytes"] for o in manifest["objects"])
    for mode, out_dir in (("assembly", assembly_out), ("response", response_out)):
        if not out_dir:
            continue
        summary, rows, outs = _replay_rows(out_dir)
        counts = Counter()
        divergences = Counter()
        per_page = []
        for pid, ref in sorted(terms.items()):
            row = rows.get(pid)
            if row is None:
                counts["not_attempted"] += 1
                per_page.append({"page_id": pid, "result": "not_attempted"})
                continue
            counts["attempted"] += 1
            eligible = ref["state"] == "ok" or ref.get("failure_stage") in rp.REPLAYABLE_FAILURES[mode]
            counts["eligible" if eligible else "ineligible_reference"] += 1
            verdict = _first_divergence(mode, ref, row, outs.get(pid), ref_parsed.get(pid, []))
            if row["state"] == "not_applicable":          # reference failed before this mode's boundary
                per_page.append({"page_id": pid, "result": "not_applicable", "reference": ref["state"],
                                 "replay": row["state"], "replay_ms": row.get("ms")})
                continue
            page = {"page_id": pid, "result": verdict, "reference": ref["state"],
                    "replay": row["state"], "replay_ms": row.get("ms")}
            if ref["state"] == "error" and verdict == "match":
                # A reproduced failure is one of two different things; keep them apart.
                page["failure_origin"] = row.get("failure_origin", "unknown")
                page["reason_identical"] = (row.get("reason") or "") == (ref.get("reason") or "")
            per_page.append(page)
            if verdict == "match":
                counts["matched"] += 1
                if ref["state"] == "ok":
                    counts["rebuilt_identical"] += 1
                elif row.get("failure_origin") == "error_events":
                    counts["failure_rebuilt_from_error_events"] += 1
                else:
                    counts["failure_reproduced_replayed_path"] += 1
                if ref["state"] == "error" and (row.get("reason") or "") == (ref.get("reason") or ""):
                    counts["failure_reason_identical"] += 1
            elif verdict in ("unresolved",) or row["state"] in ("unresolved", "blocked"):
                counts["unresolved"] += 1
                divergences[row["state"]] += 1
            else:
                counts["mismatched"] += 1
                divergences[verdict] += 1
        n = max(counts["attempted"], 1)
        replay_states = Counter(p.get("replay") for p in per_page if p.get("replay"))
        report["modes"][mode] = {
            "eligible": counts["eligible"], "attempted": counts["attempted"], "matched": counts["matched"],
            "mismatched": counts["mismatched"], "unresolved": counts["unresolved"],
            "replay_failed": replay_states["failed"], "replay_blocked": replay_states["blocked"],
            "ineligible_reference": counts["ineligible_reference"], "not_attempted": counts["not_attempted"],
            "reference_failures": sum(1 for p in per_page if p.get("reference") == "error"),
            "reference_failures_reproduced": sum(1 for p in per_page if p["result"] == "match" and p["reference"] == "error"),
            "rebuilt_identical": counts["rebuilt_identical"],
            "failure_reproduced_replayed_path": counts["failure_reproduced_replayed_path"],
            "failure_rebuilt_from_error_events": counts["failure_rebuilt_from_error_events"],
            "failure_reason_identical": counts["failure_reason_identical"],
            "first_divergence": dict(divergences),
            "consistency_rate": round(counts["matched"] / counts["eligible"], 6) if counts["eligible"] else None,
            "replayable_coverage": round(counts["eligible"] / len(terms), 6) if terms else None,
            "model_calls": summary["model_calls"], "network_calls": summary["network_calls"],
            "guard": summary["guard"], "guard_import": summary.get("guard_import"), "pid": summary["pid"],
            "elapsed_s": summary["elapsed_s"], "replay_ms": round(sum(r.get("ms", 0) for r in rows.values()), 3),
            "bytes_per_page": round(evidence_bytes / len(terms), 1) if terms else None,
            "evidence_bytes": evidence_bytes, "pages": per_page}
    return report


def twice_consistent(out_a, out_b):
    """Two replay processes produced byte-identical outputs for every page."""
    a = sorted((Path(out_a) / "out").glob("*"))
    diffs = []
    for fa in a:
        fb = Path(out_b) / "out" / fa.name
        if not fb.exists() or fb.read_bytes() != fa.read_bytes():
            diffs.append(fa.name)
    return len(diffs) == 0, diffs
