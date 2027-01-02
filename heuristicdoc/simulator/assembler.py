"""Logical-text boundaries, Oracle-1 serialization and independent assembly arms."""
from __future__ import annotations

from collections import Counter, defaultdict
import importlib.util
from pathlib import Path
import re
import sys
import time

from .schema import sha256_json
from .textgen import BOUNDARY_TYPES, serialize


def _root() -> Path:
    return Path(__file__).resolve().parents[2]


def _load_policy0():
    path = _root() / "task" / "R009" / "support" / "policy0.py"
    spec = importlib.util.spec_from_file_location("r010_frozen_policy0", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _load_quality():
    support = _root() / "task" / "R009" / "support"
    if str(support) not in sys.path:
        sys.path.insert(0, str(support))
    import quality
    return quality


POLICY0 = _load_policy0()
QUALITY = _load_quality()


def infer_b0(lines, boxes=None):
    out = lines[0]
    boundaries = []
    for right in lines[1:]:
        left = out[-1]
        sep = " " if left.isascii() and right[0].isascii() and left.isalnum() and right[0].isalnum() else ""
        boundaries.append("SPACE" if sep else "CONCAT")
        out += sep + right
    return out, boundaries, "ACCEPT", "legacy_join_lines"


def infer_b1(lines, boxes=None):
    return "\n".join(lines), ["HARD_BREAK"] * (len(lines) - 1), "ACCEPT", "keep_newlines"


def infer_b2(lines, boxes=None):
    return "".join(lines), ["CONCAT"] * (len(lines) - 1), "ACCEPT", "direct_concat"


def infer_b3(lines, boxes=None):
    out = lines[0]
    boundaries = []
    for right in lines[1:]:
        left = out[-1]
        if left.isascii() and left.isalnum() and right[0].isascii() and right[0].isalnum():
            boundaries.append("SPACE")
            out += " " + right
        else:
            boundaries.append("SOFT_WRAP")
            out += right
    return out, boundaries, "ACCEPT", "space_english_concat_chinese"


def _paragraph_gap(boxes, i, threshold=0.75):
    if not boxes or i >= len(boxes) - 1:
        return False
    prev, nxt = boxes[i], boxes[i + 1]
    gap = nxt[1] - prev[3]
    heights = [max(1.0, b[3] - b[1]) for b in boxes]
    median_h = sorted(heights)[len(heights) // 2]
    return gap > threshold * median_h


def infer_b4(lines, boxes, version="v1"):
    """Independent B4 heuristic; v2 adds a single paragraph-spacing mechanism."""
    n = len(lines)
    boundaries = []
    for i in range(n - 1):
        left, right = lines[i], lines[i + 1]
        first = right.lstrip()[:1]
        if left.endswith("-"):
            if first.islower():
                boundaries.append("HYPHEN_CONTINUATION")
            else:
                boundaries.append("LITERAL_HYPHEN")
            continue
        if version in ("v2", "v3") and _paragraph_gap(
                boxes, i, 0.75 if version == "v2" else 1.30):
            boundaries.append("PARAGRAPH_BREAK")
            continue
        if re.match(r"^(?:[-•*]\s+|\d+[.)]\s+|[（(]\d+[）)]\s*)", right.lstrip()):
            boundaries.append("HARD_BREAK")
            continue
        if left.rstrip()[-1:] in ".!?;。！？；":
            boundaries.append("HARD_BREAK")
            continue
        if (left[-1:].isascii() and left[-1:].isalnum()
                and first.isascii() and first.isalnum()):
            boundaries.append("SPACE")
        else:
            boundaries.append("SOFT_WRAP")
    candidate = serialize(lines, boundaries)
    return candidate, boundaries, "ACCEPT", "heuristic_accept"


ASSEMBLY_ARMS = {
    "B0": infer_b0,
    "B1": infer_b1,
    "B2": infer_b2,
    "B3": infer_b3,
}


def oracle1(visual_lines, boundary_types):
    """Return the structurally correct logical text from true boundaries."""
    return serialize(visual_lines, boundary_types)


def _canon(text):
    return QUALITY.canonical(text) if isinstance(text, str) and text.strip() else ""


def _score_arm(records, arm: str, version=None, abstain_errors=False):
    boundaries_true = Counter()
    boundaries_pred = Counter()
    confusion = defaultdict(Counter)
    total_boundaries = correct_boundaries = 0
    hard_tp = hard_pred = hard_true = 0
    soft_true = soft_correct = 0
    hyphen_true = hyphen_correct = 0
    accepted = correct_accept = 0
    accepted_edits = accepted_chars = 0
    all_edits = all_chars = 0
    region_correct = 0
    times = []
    reasons = Counter()
    per_region = []
    for record in records:
        if record.get("positive_or_negative") != "positive":
            continue
        lines = list(record["visual_lines"])
        true_b = list(record["boundary_types"])
        boxes = record.get("line_bboxes") or []
        t0 = time.perf_counter_ns()
        if arm in ASSEMBLY_ARMS:
            text, pred_b, state, reason = ASSEMBLY_ARMS[arm](lines, boxes)
        else:
            text, pred_b, state, reason = infer_b4(lines, boxes, version or "v1")
        times.append((time.perf_counter_ns() - t0) / 1e6)
        reasons[reason] += 1
        accepted_flag = state == "ACCEPT"
        accepted += int(accepted_flag)
        gt = _canon(record["logical_text"])
        candidate = _canon(text) if accepted_flag else ""
        edits = QUALITY.distance(gt, candidate) if candidate else len(gt)
        ok = bool(candidate) and candidate == gt
        correct_accept += int(accepted_flag and ok)
        region_correct += int(ok)
        all_edits += edits
        all_chars += len(gt)
        if accepted_flag:
            accepted_edits += edits
            accepted_chars += len(gt)
        if len(pred_b) != len(true_b):
            # Ensure comparability; cannot hide a malformed boundary prediction.
            for b in true_b:
                boundaries_true[b] += 1
                confusion[b]["MISSING"] += 1
            continue
        for true, pred in zip(true_b, pred_b):
            boundaries_true[true] += 1
            boundaries_pred[pred] += 1
            confusion[true][pred] += 1
            total_boundaries += 1
            correct_boundaries += int(true == pred)
            # Count every HARD_BREAK prediction in the precision denominator,
            # including false positives from the other six true classes.
            hard_pred += int(pred == "HARD_BREAK")
            if true == "HARD_BREAK":
                hard_true += 1
                hard_tp += int(pred == "HARD_BREAK")
            if true == "SOFT_WRAP":
                soft_true += 1
                soft_correct += int(pred == "SOFT_WRAP")
            if true in ("HYPHEN_CONTINUATION", "LITERAL_HYPHEN"):
                hyphen_true += 1
                hyphen_correct += int(pred == true)
        per_region.append({"sample_key": record["sample_key"], "correct": ok,
                           "accepted": accepted_flag, "candidate": candidate,
                           "boundaries": pred_b, "reason": reason})
    n = len(per_region)
    return {
        "arm": arm, "version": version, "n": n,
        "boundary_accuracy": correct_boundaries / total_boundaries if total_boundaries else None,
        "boundary_true": dict(boundaries_true), "boundary_pred": dict(boundaries_pred),
        "confusion": {k: dict(v) for k, v in confusion.items()},
        "hard_break_precision": hard_tp / hard_pred if hard_pred else None,
        "hard_break_recall": hard_tp / hard_true if hard_true else None,
        "soft_wrap_accuracy": soft_correct / soft_true if soft_true else None,
        "hyphen_recovery_accuracy": hyphen_correct / hyphen_true if hyphen_true else None,
        "acceptance_rate": accepted / n if n else None,
        "accepted_em": correct_accept / accepted if accepted else None,
        "all_effective_correct_rate": correct_accept / n if n else None,
        "region_em_all": region_correct / n if n else None,
        "region_cer": all_edits / all_chars if all_chars else None,
        "accepted_cer": accepted_edits / accepted_chars if accepted_chars else None,
        "cpu_ms_per_region": {
            "mean": sum(times) / len(times) if times else None,
            "median": sorted(times)[len(times) // 2] if times else None,
            "n": len(times),
        },
        "reasons": dict(reasons),
        "records": per_region,
    }


def evaluate_assembly(records, versions=("v1", "v2", "v3")):
    valid = [r for r in records if r.get("positive_or_negative") == "positive"
             and r.get("quality_status") == "valid"]
    oracle_rows = []
    for record in valid:
        rebuilt = oracle1(record["visual_lines"], record["boundary_types"])
        oracle_rows.append({"sample_key": record["sample_key"],
                            "exact": _canon(rebuilt) == _canon(record["logical_text"])})
    oracle = {"n": len(oracle_rows),
              "strict_em": sum(x["exact"] for x in oracle_rows) / len(oracle_rows) if oracle_rows else None,
              "correct": sum(x["exact"] for x in oracle_rows),
              "failures": [x for x in oracle_rows if not x["exact"]][:10],
              "scope": "valid development positives; serialization oracle, not autonomous OCR"}
    arms = {name: _score_arm(valid, name) for name in ASSEMBLY_ARMS}
    for version in versions:
        arms[f"B4-{version}"] = _score_arm(valid, "B4", version)
    comparisons = {}
    prior = None
    for version in versions:
        current = arms[f"B4-{version}"]
        if prior is not None:
            prev_correct = {x["sample_key"] for x in prior["records"] if x["correct"]}
            curr_correct = {x["sample_key"] for x in current["records"] if x["correct"]}
            comparisons[f"{prior['version']}->{version}"] = {
                "fixed": len(curr_correct - prev_correct),
                "new_damage": len(prev_correct - curr_correct),
                "correct_before": len(prev_correct), "correct_after": len(curr_correct),
                "net": len(curr_correct) - len(prev_correct),
            }
        prior = current
    # Public arm summaries omit per-sample strings.
    public_arms = {}
    for name, arm in arms.items():
        public_arms[name] = {k: v for k, v in arm.items() if k != "records"}
    return {
        "schema": "hd.r010.assembly.v1", "oracle1": oracle,
        "arms": public_arms, "comparisons": comparisons,
        "ambiguity": {
            "pairs": [
                {"visible_lines": ["The real-", "time result is stable."],
                 "literal_logical": "The real-time result is stable.",
                 "continuation_logical": "The realtime result is stable.",
                 "visual_evidence_identical": True},
                {"visible_lines": ["The informa-", "tion is complete."],
                 "literal_logical": "The informa-tion is complete.",
                 "continuation_logical": "The information is complete.",
                 "visual_evidence_identical": True},
            ],
            "note": "Same visible line pixels/topology and lowercase continuation; semantics are not recoverable without extra lexical/annotation context.",
        },
    }
