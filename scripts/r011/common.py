"""Shared paths, JSON/hash helpers and policy registry for R011 commands."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[2]


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def read_json(path):
    return json.loads(Path(path).read_text("utf-8-sig"))


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
                    encoding="utf-8", newline="\n")
    return path


def state_dir():
    local = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    return Path(os.environ.get("R011_STATE", str(local / "HeuristicDoc" / "r011-state")))


def freeze_dir():
    local = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    return Path(os.environ.get("R011_FREEZE_DIR", str(local / "HeuristicDoc" / "r011-freeze")))


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def sha256_json(value):
    return hashlib.sha256(json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")).hexdigest()


def git(*args):
    try:
        return subprocess.check_output(["git", "-C", str(ROOT), *args],
                                       timeout=45, stderr=subprocess.DEVNULL).decode().strip()
    except Exception:
        return None


def git_identity():
    try:
        head = subprocess.check_output(["git", "-C", str(ROOT), "rev-parse", "HEAD"],
                                       timeout=30).decode().strip()
        branch = subprocess.check_output(["git", "-C", str(ROOT), "branch", "--show-current"],
                                         timeout=30).decode().strip()
        dirty = subprocess.check_output(["git", "-C", str(ROOT), "status", "--porcelain"],
                                         timeout=30).decode().strip()
        return {"git_head_sha": head, "git_branch": branch, "git_tree_clean": dirty == ""}
    except Exception:
        return {"git_head_sha": None, "git_branch": None, "git_tree_clean": False}


def environment():
    return {
        "platform": platform.platform(), "python": sys.version.split()[0],
        "cpu": platform.processor(), "generated_utc": utc_now(),
    }


def policy_map():
    from heuristicdoc.reading_order import baselines
    from heuristicdoc.reading_order.policies import candidate_a, candidate_b, candidate_c, candidate_d
    return {
        "r0": baselines.policy_r0,
        "r1": baselines.policy_r1,
        "r2_variant": baselines.policy_r2_variant,
        "initial": baselines.policy_initial,
        "candidate_a": candidate_a.predict_order,
        "candidate_b": candidate_b.predict_order,
        "candidate_c": candidate_c.predict_order,
        "candidate_d": candidate_d.predict_order,
    }


def policy_source_files(name):
    names = {
        "r0": ["heuristicdoc/reading_order/baselines.py"],
        "r1": ["heuristicdoc/reading_order/baselines.py"],
        "r2_variant": ["heuristicdoc/reading_order/baselines.py"],
        "initial": ["heuristicdoc/reading_order/baselines.py"],
        "candidate_a": ["heuristicdoc/reading_order/policies/candidate_a.py"],
        "candidate_b": ["heuristicdoc/reading_order/policies/candidate_b.py"],
        "candidate_c": ["heuristicdoc/reading_order/policies/candidate_c.py"],
        "candidate_d": ["heuristicdoc/reading_order/policies/candidate_d.py"],
    }.get(name, [])
    return [ROOT / path for path in names if (ROOT / path).is_file()]


def source_bytes(name):
    files = policy_source_files(name)
    payload = sum(path.stat().st_size for path in files)
    lines = 0
    for path in files:
        lines += sum(1 for line in path.read_text("utf-8-sig").splitlines()
                     if line.strip() and not line.lstrip().startswith("#"))
    return {"files": len(files), "bytes": payload, "nonempty_noncomment_lines": lines,
            "hashes": {str(path.relative_to(ROOT)).replace("\\", "/"): sha256_file(path)
                       for path in files}}
