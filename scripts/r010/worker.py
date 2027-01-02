"""Isolated CPU policy worker.  It receives only opaque images and dimensions.

The manifest schema is closed: GT, teacher text, source, path, history time,
confidence, slot ids or future outcomes are rejected before any decision.
"""
from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path
import platform
import re
import statistics
import sys
import time

PROCESS_START_NS = time.perf_counter_ns()

from PIL import Image
from heuristicdoc.simulator import policy as policy_mod
from heuristicdoc.simulator.policy import decide, extract_for_policy

ALLOWED_KEYS = {"token", "width", "height", "coarse_class", "scheduled", "image_file"}
FORBIDDEN_KEYS = {"gt", "teacher_text", "source", "slot", "sample_id", "path", "group",
                  "history_confidence", "history_time", "reference_match", "accepted",
                  "future", "T", "RM", "cost", "W_i"}


def _peak_rss_mib():
    try:
        import psutil
        return psutil.Process(os.getpid()).memory_info().rss / (1024 * 1024)
    except Exception:
        pass
    try:
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes
            class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
                _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                            ("PeakWorkingSetSize", ctypes.c_size_t),
                            ("WorkingSetSize", ctypes.c_size_t),
                            ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                            ("PagefileUsage", ctypes.c_size_t),
                            ("PeakPagefileUsage", ctypes.c_size_t)]
            value = PROCESS_MEMORY_COUNTERS()
            value.cb = ctypes.sizeof(value)
            handle = ctypes.windll.kernel32.GetCurrentProcess()
            ctypes.windll.psapi.GetProcessMemoryInfo(handle, ctypes.byref(value), value.cb)
            return value.PeakWorkingSetSize / (1024 * 1024)
        import resource
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0
    except Exception:
        return None


def validate_manifest(path: Path):
    rows = []
    for line_no, line in enumerate(Path(path).read_text("utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except Exception as exc:
            raise ValueError(f"invalid JSON at line {line_no}") from exc
        if not isinstance(row, dict):
            raise ValueError(f"manifest line {line_no} is not an object")
        keys = set(row)
        if keys & FORBIDDEN_KEYS:
            raise ValueError("forbidden policy input fields: " + repr(sorted(keys & FORBIDDEN_KEYS)))
        if keys != ALLOWED_KEYS:
            raise ValueError(f"manifest schema mismatch at line {line_no}: {sorted(keys)}")
        if not isinstance(row["token"], str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", row["token"]):
            raise ValueError("bad opaque token")
        if not isinstance(row["image_file"], str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,120}", row["image_file"]):
            raise ValueError("bad opaque image name")
        if not isinstance(row["width"], int) or not isinstance(row["height"], int) or row["width"] < 1 or row["height"] < 1:
            raise ValueError("bad dimensions")
        if type(row["scheduled"]) is not bool:
            raise ValueError("scheduled must be bool")
        if not isinstance(row["coarse_class"], str):
            raise ValueError("coarse_class must be string")
        rows.append(row)
    return rows


def run(input_path: Path, decisions_path: Path, summary_path: Path, policy: str,
        repeat: int = 1, warmup: int = 0):
    rows = validate_manifest(input_path)
    t_loaded = time.perf_counter_ns()
    decisions = {}
    per_region = {row["token"]: [] for row in rows}
    feature_times = []
    decision_times = []
    pass_totals = []
    error_count = 0
    for pass_index in range(warmup + repeat):
        pass_start = time.perf_counter_ns()
        is_warm = pass_index < warmup
        current = []
        for row in rows:
            token = row["token"]
            t0 = time.perf_counter_ns()
            try:
                with Image.open(row["image_file"]) as image:
                    rgb = image.convert("RGB")
                    if rgb.size != (row["width"], row["height"]):
                        raise ValueError("image dimensions do not match opaque manifest")
                feat, visible = extract_for_policy(rgb, policy)
                t_feat = time.perf_counter_ns()
                passed, reason = decide(feat, policy)
                t_decision = time.perf_counter_ns()
                decision = {
                    "token": token, "pass_or_reject": bool(passed),
                    "reason_code": reason, "visible_features": visible,
                    "policy_version": policy,
                    "cpu_time_ms": (t_decision - t0) / 1e6,
                    "feature_time_ms": (t_feat - t0) / 1e6,
                    "decision_time_ms": (t_decision - t_feat) / 1e6,
                    "error": None,
                }
            except Exception as exc:
                t_end = time.perf_counter_ns()
                error_count += 1
                decision = {
                    "token": token, "pass_or_reject": False,
                    "reason_code": "worker_error:" + type(exc).__name__,
                    "visible_features": {}, "policy_version": policy,
                    "cpu_time_ms": (t_end - t0) / 1e6,
                    "feature_time_ms": None, "decision_time_ms": None,
                    "error": type(exc).__name__ + ": " + str(exc)[:200],
                }
            if not is_warm:
                per_region[token].append(decision["cpu_time_ms"])
                if decision["feature_time_ms"] is not None:
                    feature_times.append(decision["feature_time_ms"])
                    decision_times.append(decision["decision_time_ms"])
                current.append(decision)
        pass_totals.append((time.perf_counter_ns() - pass_start) / 1e6)
        if not is_warm:
            decisions = {d["token"]: d for d in current}
    # timing-free decision pass for the sealed record (not exposed to labels)
    decision_path = Path(decisions_path)
    decision_path.parent.mkdir(parents=True, exist_ok=True)
    with decision_path.open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(decisions[row["token"]], ensure_ascii=False, sort_keys=True) + "\n")
    flat_ms = []
    for token in per_region:
        flat_ms.extend(per_region[token])
    p95 = sorted(flat_ms)[max(0, math.ceil(.95 * len(flat_ms)) - 1)] if flat_ms else None
    p99 = sorted(flat_ms)[max(0, math.ceil(.99 * len(flat_ms)) - 1)] if flat_ms else None
    summary = {
        "schema": "hd.r010.policy_worker.v1", "policy_version": policy,
        "input_manifest_sha256": __import__("hashlib").sha256(Path(input_path).read_bytes()).hexdigest(),
        "records": len(rows), "repeat": repeat, "warmup": warmup,
        "timed_passes": repeat, "timed_pass_total_ms": pass_totals[-repeat:] if repeat else [],
        "median_full_pass_ms": statistics.median(pass_totals[-repeat:]) if repeat else None,
        "mean_per_region_ms": sum(flat_ms) / len(flat_ms) if flat_ms else None,
        "median_per_region_ms": statistics.median(flat_ms) if flat_ms else None,
        "p95_per_region_ms": p95, "p99_per_region_ms": p99,
        "feature_time_sum_ms": sum(feature_times) if feature_times else 0.0,
        "decision_time_sum_ms": sum(decision_times) if decision_times else 0.0,
        "peak_rss_mib": _peak_rss_mib(),
        "load_ms": (t_loaded - PROCESS_START_NS) / 1e6,
        "cold_start_ms": (t_loaded - PROCESS_START_NS) / 1e6,
        "python": sys.version, "platform": platform.platform(),
        "cpu": platform.processor(),
        "thread_env": {k: os.environ.get(k) for k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS",
                                                       "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS")},
        "decoding_included": True, "buffer_reuse": False,
        "failed_decisions": error_count,
        "contains_forbidden_inputs": False,
    }
    summary_path = Path(summary_path)
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
                            encoding="utf-8", newline="\n")
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--decisions", required=True, type=Path)
    parser.add_argument("--summary", required=True, type=Path)
    parser.add_argument("--policy", required=True)
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--warmup", type=int, default=0)
    args = parser.parse_args(argv)
    try:
        result = run(args.input, args.decisions, args.summary, args.policy,
                     repeat=args.repeat, warmup=args.warmup)
        print(json.dumps({"policy": args.policy, "records": result["records"],
                          "failed": result["failed_decisions"],
                          "median_full_pass_ms": result["median_full_pass_ms"]}, ensure_ascii=False))
        return 0
    except Exception as exc:
        print("R010_WORKER_STOP", type(exc).__name__, str(exc)[:500], file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
