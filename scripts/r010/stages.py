"""R010 B/C/D/evaluation stage commands (offline; no model inference)."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
import json
import os
from pathlib import Path

from heuristicdoc.simulator import assembler, fonts
from heuristicdoc.simulator.generate import load_manifest
from heuristicdoc.simulator.render import source_code_sha
from heuristicdoc.simulator.schema import sha256_json

ROOT = Path(__file__).resolve().parents[2]


def _state(state_dir=None):
    return Path(state_dir or os.environ.get(
        "R010_STATE", r"C:\Users\Rocm\AppData\Local\HeuristicDoc\r010-state"))


def _write(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
                    encoding="utf-8", newline="\n")


def _json(path):
    return json.loads(Path(path).read_text("utf-8-sig"))


def _r009_state():
    return Path(os.environ.get(
        "R009_STATE", r"C:\Users\Rocm\AppData\Local\HeuristicDoc\r009-state"))


def legacy_replication():
    """Recompute R009 synthetic failure counts from its sealed artifacts (read-only)."""
    from scripts.r009.audit import synthetic as r9s
    policy, quality = r9s.load_frozen_modules()
    state = _r009_state()
    cases = []
    preds = []
    for line in (state / "synthetic2" / "cases.jsonl").read_text("utf-8").splitlines():
        if line.strip():
            cases.append(json.loads(line))
    for line in (state / "synthetic2_eval.predictions.jsonl").read_text("utf-8").splitlines():
        if line.strip():
            preds.append(json.loads(line))
    by_index = {c["index"]: c for c in cases}
    positives = [c for c in cases if not c["negative"]]
    ideal_correct = 0
    edits = chars = 0
    for case in positives:
        lines = [g["text"] for g in case["gt_lines"]]
        joined = policy.join_lines(lines)
        gt = quality.canonical(case["text"])
        out = quality.canonical(joined) if joined.strip() else ""
        ideal_correct += int(out == gt)
        edits += quality.distance(gt, out)
        chars += len(gt)
    accepted_pos = [p for p in preds if not by_index[p["index"]]["negative"]
                    and p.get("v2", {}).get("state") == "accept"]
    accepted_neg = [p for p in preds if by_index[p["index"]]["negative"]
                    and p.get("v2", {}).get("state") == "accept"]
    glyph = r9s.glyph_audit(cases, {p["index"] for p in accepted_pos})
    minimal = r9s.minimal_counterexamples(policy, quality)
    return {
        "scope": "historical R009 read-only replication; ideal line inputs, not OCR",
        "sealed_positive_cases": len(positives),
        "ideal_line_inputs": len(positives),
        "strict_em": ideal_correct,
        "strict_em_rate": ideal_correct / len(positives) if positives else None,
        "cer": edits / chars if chars else None,
        "s2_accepted_positives": len(accepted_pos),
        "s2_accepted_negative": len(accepted_neg),
        "glyph_audit": glyph,
        "minimal_counterexamples": minimal,
        "all_positive_gt_has_newline": all("\n" in c["text"] for c in positives),
        "note": ("Old simulator+old assembly uses these 240 historical cases; the three "
                 "new-simulator arms use the same 360 new dev positives. The old and new "
                 "sample sets are not identical."),
    }


def oracle_stage(split="dev", state_dir=None):
    state = _state(state_dir)
    manifest = load_manifest(state / "challenge" / split / "validated" / "manifest.jsonl")
    result = assembler.evaluate_assembly(manifest, versions=("v1", "v2", "v3"))
    payload = {"schema": "hd.r010.b.oracle.v1", "split": split,
               "measured_code_sha": source_code_sha(),
               "oracle1": result["oracle1"], "ambiguity": result["ambiguity"],
               "generated_utc": datetime.now(timezone.utc).isoformat()}
    _write(state / "stages" / "B_oracle.json", payload)
    return payload


def align_stage(split="dev", state_dir=None):
    state = _state(state_dir)
    manifest = load_manifest(state / "challenge" / split / "validated" / "manifest.jsonl")
    result = assembler.evaluate_assembly(manifest, versions=("v1", "v2", "v3"))
    legacy = legacy_replication()
    payload = {"schema": "hd.r010.b.align.v1", "split": split,
               "measured_code_sha": source_code_sha(), **result,
               "r009_replication": legacy,
               "generated_utc": datetime.now(timezone.utc).isoformat()}
    _write(state / "stages" / "B_align.json", payload)
    return payload


def dispatch(args):
    state = getattr(args, "state_dir", None)
    if args.command == "oracle":
        return oracle_stage(getattr(args, "split", None) or "dev", state)
    if args.command == "align":
        return align_stage(getattr(args, "split", None) or "dev", state)
    raise NotImplementedError("stage command not implemented yet: " + args.command)
