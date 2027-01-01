"""A stage: offline native-assembler replay of the sealed R006 full-02 pages."""
from __future__ import annotations

import argparse
from collections import defaultdict
import json
from pathlib import Path
import sys

from scripts.r006.assemble import assemble_from_settings
from .common import read_json, read_jsonl, sha, write_json


def run(full2, out):
    full2, out = Path(full2), Path(out)
    pages = read_jsonl(full2 / "pages.jsonl")
    events = defaultdict(list)
    with (full2 / "events.jsonl").open(encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                e = json.loads(line)
                if e.get("stage") in ("crop", "select"):
                    events[e["page_id"]].append(e)
    ok = 0
    missing_original = 0
    failures = []
    changed = 0
    for row in pages:
        uid = row["uid"]
        if not (full2 / uid / "result.json").is_file() or not (full2 / uid / "P0.md").is_file():
            missing_original += 1
            continue
        transform = settings = None
        for e in events[uid]:
            if e.get("trial") != 1:
                continue
            for ref in e.get("objects", []):
                if ref.get("role") == "transform" and transform is None:
                    transform = read_json(full2 / "objects" / ref["sha256"])
                if ref.get("role") == "assembly_settings" and e["stage"] == "select" and settings is None:
                    obj = read_json(full2 / "objects" / ref["sha256"])
                    if "entries" in obj:
                        settings = obj
        res = read_json(full2 / uid / "result.json")["res"]
        header = {"header": {k: res[k] for k in
                             ("input_path", "page_index", "page_count", "width", "height")},
                  "model_settings": res["model_settings"]}
        layout = res["layout_det_res"]
        contents = {}
        for e in settings["entries"]:
            rp = full2 / uid / ("response-r%d.json" % e["j"])
            contents["r%d" % e["j"]] = (
                json.loads(rp.read_text("utf-8"))["choices"][0]["message"]["content"] or ""
                if rp.exists() else "")
        try:
            md, _js, _parsing = assemble_from_settings(settings, transform, layout, header, contents)
            p0 = (full2 / uid / "P0.md").read_bytes()
            p0r = (full2 / uid / "P0R.md").read_bytes()
            if md == p0 == p0r:
                ok += 1
            else:
                changed += 1
                failures.append({"page": uid, "reason": "bytes_differ"})
        except Exception as exc:
            failures.append({"page": uid, "reason": type(exc).__name__})
    report = {"schema": "hd.r009.replay.v1", "pages": len(pages), "byte_identical": ok,
              "missing_original_result": missing_original,
              "changed": changed, "failed": len(failures),
              "failures": failures[:20],
              "scope": "offline reassembly from original settings and unmodified teacher texts"}
    write_json(out, report)
    return report


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--full2", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args(argv)
    try:
        print("R009_REPLAY", run(a.full2, a.out))
        return 0
    except Exception as exc:
        print("R009_REPLAY_STOP", type(exc).__name__, str(exc)[:500], file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
