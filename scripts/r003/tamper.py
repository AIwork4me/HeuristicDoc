"""Independent copies of a sealed run: fault injection for the integrity check (damage) and a
legitimate, re-sealed amendment for the anti-cheat check (amend). Neither touches the source run.
"""
import json
import shutil
from pathlib import Path

from scripts.r003.trace import MANIFEST_SCHEMA, canonical, digest, load_schema, write

DAMAGES = ("delete-object", "corrupt-object", "swap-responses", "truncate-events", "truncate-failure",
           "duplicate-id", "cross-page-ref", "tamper-seal", "tamper-manifest")


def copy_run(run, out, keep_outputs=False):
    run, out = Path(run), Path(out)
    if out.exists():
        raise ValueError(f"{out} exists; damage/amend need a fresh directory")
    ignore = () if keep_outputs else ("md", "trace", "judge", "pass-*", "vram", "warmup", "server.log", "sampler.log")
    shutil.copytree(run, out, ignore=shutil.ignore_patterns(*ignore))
    return out


def _events(dst):
    return [json.loads(l) for l in (dst / "events.jsonl").read_bytes().split(b"\n") if l]


def _write_events(dst, events):
    (dst / "events.jsonl").write_bytes(b"\n".join(json.dumps(e, ensure_ascii=False, separators=(",", ":")).encode("utf8")
                                                  for e in events) + b"\n")


def _utf8(event):
    return next(o for o in event["objects"] if o["role"] == "raw_response" and o["format"] == "utf8")


def _reseal(dst, events, note):
    """Legitimately rebuild manifest and seal over edited events, exactly as an honest amendment would."""
    used = {}
    for e in events:
        for ref in e["objects"]:
            used.setdefault(ref["sha256"], {"bytes": ref["bytes"], "roles": set()})["roles"].add(ref["role"])
    for p in list((dst / "objects").iterdir()):
        if p.name not in used:
            p.unlink()
    old = json.loads((dst / "manifest.json").read_bytes())
    schema = load_schema()
    manifest = {"schema": MANIFEST_SCHEMA, "run_id": old["run_id"],
                "events": {"count": len(events), "bytes": len((dst / "events.jsonl").read_bytes()),
                           "sha256": digest((dst / "events.jsonl").read_bytes())},
                "objects": [{"sha256": s, "bytes": used[s]["bytes"], "roles": sorted(used[s]["roles"])} for s in sorted(used)],
                "terminals": old["terminals"], "config_sha256": digest((dst / "run.json").read_bytes()),
                "event_schema_sha256": digest(canonical(schema)), "amended": note}
    run = json.loads((dst / "run.json").read_text(encoding="utf-8"))
    run["amended"] = note
    write(dst / "run.json", run)
    manifest["config_sha256"] = digest((dst / "run.json").read_bytes())    # covers the amended run.json
    data = json.dumps(manifest, ensure_ascii=False, indent=1, sort_keys=True).encode("utf8")
    (dst / "manifest.json").write_bytes(data)
    seal = {"schema": "hd.trace.seal.v1", "run_id": old["run_id"], "manifest_sha256": digest(data),
            "events_sha256": manifest["events"]["sha256"], "objects_sha256": digest(canonical(manifest["objects"])),
            "terminals": len(old["terminals"])}
    (dst / "seal.json").write_bytes(json.dumps(seal, sort_keys=True, separators=(",", ":")).encode())
    return digest((dst / "seal.json").read_bytes())


def damage(run, out, what, page=None):
    dst = copy_run(run, out)
    objects = dst / "objects"
    events = _events(dst)
    if what == "delete-object":
        ref = next(o for e in events if e["stage"] == "response" and e["state"] == "ok"
                   for o in e["objects"] if o["role"] == "raw_response")
        (objects / ref["sha256"]).unlink()
    elif what == "corrupt-object":
        ref = next(o for e in events if e["stage"] == "terminal" and e["state"] == "ok" for o in e["objects"] if o["role"] == "final_md")
        p = objects / ref["sha256"]
        p.write_bytes(p.read_bytes()[:-1] + b"X")
    elif what == "swap-responses":
        # Two recognised blocks of one page exchange their responses, then the copy is re-sealed
        # legitimately: digests stay consistent, only the response→parse binding can catch it.
        counts = {}
        for e in events:
            if e["stage"] == "response" and e["state"] == "ok" and (page is None or e["page_id"] == page):
                counts.setdefault((e["page_id"], e["trial"]), []).append(e)
        target = next((v for v in counts.values() if len(v) >= 2 and _utf8(v[0])["sha256"] != _utf8(v[1])["sha256"]), None)
        if target is None:
            raise ValueError("no page attempt has two different responses")
        e1, e2 = target[0], target[1]
        r1, r2 = _utf8(e1), _utf8(e2)
        e1["objects"] = [r2 if o is r1 else o for o in e1["objects"]]
        e2["objects"] = [r1 if o is r2 else o for o in e2["objects"]]
        _write_events(dst, events)
        _reseal(dst, events, {"damage": "swap-responses", "page": e1["page_id"], "trial": e1["trial"]})
    elif what == "truncate-events":
        _write_events(dst, events[:len(events) // 2])
        with (dst / "events.jsonl").open("ab") as f:      # a torn final line, as a crash would leave
            f.write(json.dumps(events[len(events) // 2])[:40].encode())
    elif what == "truncate-failure":
        cut = next(i for i, e in enumerate(events) if e["stage"] == "terminal" and e["state"] == "error")
        _write_events(dst, events[:cut])
    elif what == "duplicate-id":
        first = next(e for e in events if e["stage"] == "response" and e["state"] == "ok")
        events.insert(events.index(first) + 1, dict(first))
        _write_events(dst, events)
    elif what == "cross-page-ref":
        pages = sorted({e["page_id"] for e in events})
        if len(pages) < 2:
            raise ValueError("need two pages")
        victim = next(e for e in events if e["page_id"] == pages[1] and e["stage"] == "response")
        victim["parents"] = [next(e["event_id"] for e in events if e["page_id"] == pages[0])]
        _write_events(dst, events)
    elif what == "tamper-seal":
        seal = json.loads((dst / "seal.json").read_bytes())
        seal["events_sha256"] = "0" * 64
        (dst / "seal.json").write_bytes(json.dumps(seal, sort_keys=True, separators=(",", ":")).encode())
    elif what == "tamper-manifest":
        manifest = json.loads((dst / "manifest.json").read_bytes())
        manifest["objects"] = manifest["objects"][1:]
        (dst / "manifest.json").write_bytes(json.dumps(manifest, ensure_ascii=False, indent=1, sort_keys=True).encode())
    else:
        raise ValueError("unknown damage " + what)
    return dst


def _put_object(dst, data):
    """Write an object into the copy's store (content-addressed) and return its reference fields."""
    sha = digest(data)
    (dst / "objects" / sha).write_bytes(data)
    return sha, len(data)


def amend(run, out, page, trial, region, find, replace):
    """Change one raw response of one region legitimately, then rebuild manifest and seal.

    Every record that V binds to that text is rebuilt consistently, in this order: the text recorded
    with the response, the response payload's `content`, the text the parse consumed (`raw_results`)
    and the parsed block's `content`. The copy is therefore a new, self-consistent *input* that
    passes V (the first-round version edited only the text and V rightly rejected it). The judge's
    finished outputs (final_md / final_json objects and judge/) are left exactly as the unamended
    run produced them, so a replay of the amended input can be compared with that reference and with
    the expected substitution. The source run is never touched.

    Returns (dst, hits) where hits counts the response events that carried `find`.
    """
    dst = copy_run(run, out, keep_outputs=True)
    events = _events(dst)
    hit, old_text, new_text = 0, None, None

    def same(e):
        return e["page_id"] == page and e["trial"] == trial

    for e in events:
        if not same(e) or e["stage"] != "response" or e["state"] != "ok":
            continue
        if region and region not in e["regions"]:
            continue
        for ref in e["objects"]:
            if ref["role"] == "raw_response" and ref["format"] == "utf8":
                text = (dst / "objects" / ref["sha256"]).read_bytes().decode("utf8")
                if find in text:
                    old_text, new_text = text, text.replace(find, replace, 1)
                    ref["sha256"], ref["bytes"] = _put_object(dst, new_text.encode("utf8"))
                    hit += 1
                    break
        if hit:
            for ref in e["objects"]:
                if ref["role"] == "raw_response" and ref["format"] == "json":
                    payload = json.loads((dst / "objects" / ref["sha256"]).read_bytes().decode("utf8"))
                    payload["choices"][0]["message"]["content"] = new_text
                    ref["sha256"], ref["bytes"] = _put_object(dst, canonical(payload))
            break
    if not hit:
        raise ValueError("text not found in any response of the page")
    bound = {"response_payload": 1, "parse_raw_results": 0, "parsed_block_content": 0}
    for e in events:
        if not same(e) or e["stage"] != "parse" or e["state"] != "ok":
            continue
        for ref in e["objects"]:
            if ref["role"] == "raw_response" and ref["format"] == "json":
                raw = json.loads((dst / "objects" / ref["sha256"]).read_bytes().decode("utf8"))
                if raw.get("raw_results", {}).get(region) == old_text:
                    raw["raw_results"][region] = new_text
                    ref["sha256"], ref["bytes"] = _put_object(dst, canonical(raw))
                    bound["parse_raw_results"] += 1
            elif ref["role"] == "parsed_blocks":
                blocks = json.loads((dst / "objects" / ref["sha256"]).read_bytes().decode("utf8"))
                lst = blocks["parsing_res_list"]
                lst = lst[0] if lst and isinstance(lst[0], list) else lst
                for b in lst:
                    if f"r{b['j']}" == region and b.get("content") == old_text:
                        b["content"] = new_text
                        bound["parsed_block_content"] += 1
                ref["sha256"], ref["bytes"] = _put_object(dst, canonical(blocks))
    note = {"page": page, "trial": trial, "region": region, "find": find, "replace": replace,
            "source_run": Path(run).name, "response_events": hit, "records_rebound": bound,
            "judge_outputs": "unchanged copies of the unamended run (reference for the judge, not an input)"}
    _write_events(dst, events)
    _reseal(dst, events, note)
    return dst, hit
