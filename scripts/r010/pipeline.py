"""R010 stage runners. All work is CPU/offline; no model or scorer is loaded."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import sys

from heuristicdoc.simulator import render
from heuristicdoc.simulator.generate import (
    generate_challenge, load_manifest, screen_image, manifest_summary, source_code_sha,
)
from heuristicdoc.simulator.schema import sha256_bytes

ROOT = Path(__file__).resolve().parents[2]


def _default_state():
    base = Path(os.environ.get("LOCALAPPDATA") or
                (Path.home() / "AppData" / "Local")) / "HeuristicDoc"
    return Path(os.environ.get("R010_STATE", str(base / "r010-state")))


def _json(path):
    return json.loads(Path(path).read_text("utf-8-sig"))


def _write(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
                    encoding="utf-8", newline="\n")


def preflight(state_dir=None, *, root=ROOT):
    state = Path(state_dir or _default_state())
    forbidden = [name for name in sys.modules
                 if name.split(".")[0] in ("onnxruntime", "paddle", "paddleocr", "paddlex",
                                           "torch", "transformers", "scripts.r009.recog",
                                           "scripts.r009.predict", "scripts.r009.rec_dml")]
    report = {
        "schema": "hd.r010.preflight.v1",
        "date_utc": datetime.now(timezone.utc).isoformat(),
        "platform": platform.platform(), "python": sys.version,
        "cpu": platform.processor(),
        "forbidden_model_modules_loaded": forbidden,
        "new_model_inference": 0, "new_training_runs": 0, "new_gpu_inference": 0,
        "new_npu_inference": 0, "new_external_model_calls": 0, "new_official_scores": 0,
        "task_base_loaded": True,
        "allowed_real_groups": ["Z", "Adapt"],
        "allowed_real_scope": "C5 only; Real-Fit profiling before final unified holdout reveal",
        "source_code_sha": source_code_sha(),
        "state_exists": state.exists(),
    }
    if forbidden:
        raise RuntimeError("forbidden model module loaded during R010 CPU preflight: " + repr(forbidden))
    return report


def generate_challenge_stage(*, split: str, variant: str, state_dir=None):
    state = Path(state_dir or _default_state())
    version = "r010-sim-v1-baseline" if variant == "baseline" else "r010-sim-v1"
    out = state / "challenge" / split / variant
    summary = generate_challenge(split, out, root=ROOT, generator_version=version,
                                 baseline=(variant == "baseline"))
    summary["out_dir_public"] = f"challenge/{split}/{variant}"
    return summary


def validate_stage(*, split: str, variant: str, state_dir=None):
    state = Path(state_dir or _default_state())
    out = state / "challenge" / split / variant
    manifest = load_manifest(out / "manifest.jsonl")
    checks = Counter()
    failures = []
    for record in manifest:
        path = out / "images" / (record["sample_key"] + ".png")
        if not path.is_file():
            checks["missing_image"] += 1
            failures.append({"sample_key": record["sample_key"], "reason": "missing_image"})
            continue
        raw = path.read_bytes()
        if sha256_bytes(raw) != record.get("image_file_sha256"):
            checks["image_file_sha_mismatch"] += 1
            failures.append({"sample_key": record["sample_key"], "reason": "image_file_sha_mismatch"})
        if record.get("positive_or_negative") == "positive":
            from PIL import Image
            import numpy as np
            with Image.open(path) as image:
                rgb = np.asarray(image.convert("RGB"), dtype=np.uint8)
            if sha256_bytes(rgb.tobytes()) != record.get("pixel_sha256"):
                checks["pixel_sha_mismatch"] += 1
                failures.append({"sample_key": record["sample_key"], "reason": "pixel_sha_mismatch"})
            if record.get("quality_status") != "valid":
                checks["positive_quality_failed"] += 1
                failures.append({"sample_key": record["sample_key"], "reason": "positive_quality_failed"})
            else:
                checks["positive_valid"] += 1
            if record.get("checks", {}).get("serialization_exact") is not True:
                checks["serialization_failure"] += 1
            if record.get("checks", {}).get("font_coverage_ok") is not True:
                checks["font_coverage_failure"] += 1
        else:
            checks["negative_hard"] += 1
        # Screen must be reproducible from saved pixels and frozen R008 code.
        current = screen_image(path, ROOT)
        if current != (record.get("screen") or {}):
            checks["screen_mismatch"] += 1
            failures.append({"sample_key": record["sample_key"], "reason": "screen_mismatch"})
    summary = {
        "schema": "hd.r010.validation.v1", "split": split, "variant": variant,
        "manifest_count": len(manifest), "checks": dict(checks),
        "failures": failures[:100], "failure_count": len(failures),
        "source_code_sha": source_code_sha(),
        "generated_utc": datetime.now(timezone.utc).isoformat(),
    }
    _write(out / "validation.json", summary)
    return summary


def profile_real_stage(*, state_dir=None):
    from heuristicdoc.simulator import realdata
    state = Path(state_dir or realdata.DEFAULT_R010_STATE)
    summary, manifest = realdata.make_real_split(state)
    features = realdata.make_real_fit_features(state)
    profile = realdata.profile_real(state)
    return {"split": summary, "real_fit_feature_rows": len(features["rows"]),
            "profile": profile, "source_code_sha": source_code_sha()}


def generate_natural_stage(*, split: str, version: str, state_dir=None, attempts=None):
    from heuristicdoc.simulator import natural, realdata
    state = Path(state_dir or realdata.DEFAULT_R010_STATE)
    profile = _json(state / "data" / "real_fit_profile.json")
    plan_path = state / "natural" / split / "plans.json"
    if plan_path.is_file():
        plans = _json(plan_path)
    else:
        n = int(attempts or (natural.NATURAL_DEV_ATTEMPTS if split == "natural_dev"
                             else natural.NATURAL_HOLDOUT_ATTEMPTS))
        plans = natural.make_plans(split, n, profile, out_path=plan_path)
    out = state / "natural" / split / version
    summary = natural.generate_natural(split, version, profile, plans, out, root=ROOT)
    return summary


def run_screen_validate_natural(*, split: str, version: str, state_dir=None):
    from heuristicdoc.simulator import realdata
    state = Path(state_dir or realdata.DEFAULT_R010_STATE)
    out = state / "natural" / split / version
    rows = load_manifest(out / "manifest.jsonl")
    checks = Counter()
    failures = []
    for record in rows:
        if record.get("image_file_sha256") is None:
            checks["generation_failed"] += 1
            continue
        path = out / "images" / (record["sample_key"] + ".png")
        if sha256_bytes(path.read_bytes()) != record.get("image_file_sha256"):
            checks["image_file_sha_mismatch"] += 1
            failures.append(record["sample_key"])
        current = screen_image(path, ROOT)
        if current != (record.get("screen") or {}):
            checks["screen_mismatch"] += 1
            failures.append(record["sample_key"])
        checks["screen_" + current["code"]] += 1
        checks["quality_" + str(record.get("quality_status"))] += 1
    summary = {"schema": "hd.r010.natural_validation.v1", "split": split,
               "version": version, "count": len(rows), "checks": dict(checks),
               "failure_count": len(failures), "failures": failures[:50],
               "source_code_sha": source_code_sha()}
    _write(out / "validation.json", summary)
    return summary
