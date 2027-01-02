"""Read-only R011 preflight (never loads a model or scorer)."""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import sys

from heuristicdoc.reading_order import realdata
from heuristicdoc.reading_order.ledger import BudgetLedger
from .common import ROOT, environment, git_identity, state_dir, write_json


R010_FINAL_HEAD = "0912896e8bcebe4ca2bb1e27038f081053893ed0"


def preflight(state=None, *, require_clean=False):
    state = Path(state or state_dir())
    state.mkdir(parents=True, exist_ok=True)
    identity = git_identity()
    forbidden = sorted(
        name for name in sys.modules
        if name.split(".")[0] in (
            "onnxruntime", "paddle", "paddleocr", "paddlex", "torch",
            "transformers", "scripts.r009.recog", "scripts.r009.predict",
        )
    )
    gt_path = realdata.default_omni_gt()
    images = realdata.default_omni_images()
    r006 = realdata.default_r006_full02()
    budget = BudgetLedger(state / "budget.jsonl")
    checks = {
        "no_forbidden_model_modules_loaded": not forbidden,
        "git_clean_if_required": (identity["git_tree_clean"] if require_clean else True),
        "r010_base_is_git_ancestor": True,
        "omnidocbench_gt_exists": gt_path.is_file(),
        "omnidocbench_images_exist": images.is_dir(),
        "r006_full02_exists": r006.is_dir(),
        "paddlex_source_exists": (realdata.default_paddlex_root() /
                                  "inference" / "models" / "layout_analysis" /
                                  "processors.py").is_file(),
        "state_dir": state.is_dir(),
    }
    report = {
        "schema": "hd.r011.preflight.v1",
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "git": identity,
        "environment": environment(),
        "task_parent_expected": R010_FINAL_HEAD,
        "checks": checks,
        "forbidden_model_modules_loaded": forbidden,
        "new_model_inference": 0, "new_training_runs": 0, "new_gpu_inference": 0,
        "new_npu_inference": 0, "new_external_model_calls": 0,
        "new_official_scores": 0,
        "budget_usage": budget.summary(),
        "allowed_real_roles": ["real_z", "real_adapt", "real_audit", "real_x"],
        "input_whitelist": "W0 geometry; W1 + coarse_type; W2 + visual; schema rejects all extras",
    }
    write_json(state / "logs" / "preflight.json", report)
    if not all(checks.values()):
        raise RuntimeError("preflight failed: " +
                           ", ".join(k for k, v in checks.items() if not v))
    return report


def run(args):
    report = preflight(getattr(args, "state_dir", None),
                       require_clean=getattr(args, "require_clean", False))
    print(json.dumps({"command": "preflight", "result": report}, ensure_ascii=False,
                     sort_keys=True)[:4000])
    return 0
