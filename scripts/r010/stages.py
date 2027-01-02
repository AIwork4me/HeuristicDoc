"""R010 B/C/D/evaluation stage commands (offline; no model inference)."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import numpy as np
from PIL import Image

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


def _synthetic_feature_rows(state: Path, split: str, version: str):
    from heuristicdoc.simulator import distributions, features
    out = state / "natural" / split / version
    manifest = load_manifest(out / "manifest.jsonl")
    summary = _json(out / "summary.json")
    rows = []
    for rec in manifest:
        code = (rec.get("screen") or {}).get("code")
        if code != "C5" or rec.get("image_file_sha256") is None:
            continue
        path = out / "images" / (rec["sample_key"] + ".png")
        with Image.open(path) as image:
            feat = features.extract_features(image.convert("RGB"))
        feat["sample_key"] = rec["sample_key"]
        feat["generator_version"] = version
        feat["template_family"] = rec.get("template_family")
        feat["language"] = rec.get("language")
        feat["logical_len"] = len(rec.get("logical_text") or "")
        rows.append(feat)
    return rows, summary


def c_evaluate(versions=("G0",), state_dir=None, write=True):
    from heuristicdoc.simulator import distributions
    state = _state(state_dir)
    real = _json(state / "data" / "real_fit_features.json")
    real_rows = real["rows"]
    spec = distributions.freeze_spec(real_rows)
    spec_path = state / "data" / "distribution_spec.json"
    if not spec_path.exists():
        _write(spec_path, spec)
    real_to_real = None
    if not (state / "stages" / "C_real_to_real.json").exists():
        real_to_real = distributions.real_to_real_baseline(real_rows, spec, splits=100,
                                                           seed=20270103)
        _write(state / "stages" / "C_real_to_real.json", real_to_real)
    else:
        real_to_real = _json(state / "stages" / "C_real_to_real.json")
    results = {}
    real_q = [r for r in real_rows if r.get("language") is not None
              and r.get("logical_len") is not None]
    for version in versions:
        rows, summary = _synthetic_feature_rows(state, "natural_dev", version)
        dist = distributions.feature_distance(real_rows, rows, spec,
                                              include_language_joint=False)
        # Language x length is restricted to the comparable Q range only.
        if real_q and rows:
            p = distributions._joint_hist(real_q, "language", "logical_len", spec)
            q = distributions._joint_hist(rows, "language", "logical_len", spec)
            dist["joint_tv"]["language__x__logical_len"] = distributions._tv_matrix(p, q)
            dist["max_joint_tv"] = max(dist["joint_tv"].values()) if dist["joint_tv"] else None
        results[version] = {
            "generator_version": version, "summary": summary,
            "c5_feature_rows": len(rows), "distribution": dist,
            "generation_cost_ms": summary.get("generation_time_ms_total"),
            "hard_quality_all_pass": (
                summary.get("generation_failed", 1) == 0
                and summary.get("quality_failed", 1) == 0
                and summary.get("valid_positives") == summary.get("attempts")),
        }
    spec["language_categories"] = sorted({str(r.get("language")) for r in real_q})
    payload = {"schema": "hd.r010.c.align.v1", "state": "Real-Fit only; Real-Audit not opened",
               "versions": list(versions), "real_fit_n": len(real_rows),
               "real_fit_q_n": len(real_q), "distribution_spec_sha256": sha256_json(spec),
               "real_to_real": real_to_real, "results": results,
               "measured_code_sha": source_code_sha(),
               "generated_utc": datetime.now(timezone.utc).isoformat()}
    if write:
        name = "C_align_" + "_".join(versions) + ".json"
        _write(state / "stages" / name, payload)
        _write(state / "stages" / "C_align.json", payload)
    return payload


def dispatch(args):
    state = getattr(args, "state_dir", None)
    if args.command == "oracle":
        return oracle_stage(getattr(args, "split", None) or "dev", state)
    if args.command == "align":
        if getattr(args, "version", None) in ("G0", "G1", "G2"):
            return c_evaluate((args.version,), state)
        return align_stage(getattr(args, "split", None) or "dev", state)
    if args.command == "policy":
        from . import dstudy
        from heuristicdoc.simulator.policy import P1_V1
        return dstudy.run_policy_worker_eval(
            split=getattr(args, "split", None) or "real_fit",
            policy_version=getattr(args, "version", None) or P1_V1,
            state_dir=state, repeat=getattr(args, "repeat", 1),
            warmup=getattr(args, "warmup", 0),
            tag=getattr(args, "version", None) or P1_V1,
            out_name=getattr(args, "version", None) or P1_V1)
    raise NotImplementedError("stage command not implemented yet: " + args.command)
