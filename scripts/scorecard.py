"""Trace a reviewed official metric map to local OmniDocBench artifacts. No publication verdict."""
from __future__ import annotations

import argparse
from decimal import Decimal, ROUND_HALF_UP
import json
import math
from pathlib import Path
import re
import sys

if __package__:
    from . import omni_eval as omni
else:
    import omni_eval as omni

AUTHOR = {"overall": 97.44, "order_edit": 0.1131}
PROFILE = {"overall": (97.44,2), "text_edit": (0.0258,4), "cdm": (98.35,2),
           "teds": (96.56,2), "teds_s": (98.31,2), "order_edit": (0.1131,4)}
BOARD = {"overall": 97.43, "text_edit": 0.0259, "cdm": 98.2547, "teds": 96.6264,
         "teds_s": 98.3333, "order_edit": 0.1129}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), "Duplicate JSON keys")
    return obj


def read(path):
    require(path.is_file() and not path.is_symlink(), f"Expected regular file: {path}")
    return path.read_bytes()


def verify(root, raw):
    receipt = json.loads(raw, object_pairs_hook=unique)
    expected = {"status": "completed_needs_review", "protocol": "OmniDocBench/v1.6_full",
                "dataset_revision": omni.DATA_REVISION, "gt_sha256": omni.GT_SHA256,
                "pages": omni.PAGE_COUNT, "wrapper_sha256": omni.sha(read(Path(omni.__file__))),
                "config_sha256": omni.sha(omni.CONFIG.encode())}
    for key, value in expected.items():
        require(receipt.get(key) == value, "Receipt mismatch: " + key)
    require(re.fullmatch(re.escape(omni.IMAGE) + r"@sha256:[0-9a-f]{64}", receipt["image"]),
            "Unpinned or wrong evaluator image")
    require(read(root / "config.yaml") == omni.CONFIG.encode(), "Changed configuration")
    manifest = read(root / "predictions.json")
    entries = json.loads(manifest, object_pairs_hook=unique)
    require(omni.sha(manifest) == receipt["predictions_sha256"] and len(entries) == omni.PAGE_COUNT
            and all(k.endswith(".md") and re.fullmatch("[a-f0-9]{64}", v)
                    for k, v in entries.items()), "Invalid manifest")
    log_hashes = {key: omni.sha(read(root / key)) for key in ("evaluation.log", "verify.log")}
    result = root / "result"
    require(result.is_dir() and not result.is_symlink(), "Missing result directory or symlink")
    artifacts = {}
    for p in result.rglob("*"):
        require(not p.is_symlink(), "Symlink under result/")
        if p.is_file():
            artifacts[p.relative_to(root).as_posix()] = omni.sha(read(p))
    require(artifacts and artifacts == receipt["artifacts_sha256"], "Result files changed")
    return receipt, log_hashes


def pointer(node, path):
    require(path.startswith("/") and not re.search("~(?![01])", path), "Invalid JSON pointer")
    for token in path[1:].split("/"):
        key = token.replace("~1", "/").replace("~0", "~")
        if isinstance(node, list):
            require(re.fullmatch("0|[1-9][0-9]*", key), "Invalid array index")
            node = node[int(key)]
        else:
            require(isinstance(node, dict), "Invalid JSON path")
            node = node[key]
    require(type(node) in (int, float) and math.isfinite(node), "Non-numeric or non-finite metric")
    return node


def score(root: Path, mapping: Path) -> dict:
    raw = read(root / "receipt.json")
    receipt, logs = verify(root, raw)
    raw_map = read(mapping)
    spec = json.loads(raw_map, object_pairs_hook=unique)
    require(set(spec) == {"receipt_sha256", "reviewed_by", "checks", "sources"},
            "Expected receipt_sha256, reviewed_by, checks, sources")
    require(spec["receipt_sha256"] == omni.sha(raw), "Map does not match receipt")
    require(isinstance(spec["reviewed_by"], str) and spec["reviewed_by"].strip(), "Missing reviewer")
    checks = spec["checks"]
    require(set(checks) == {"all_pages", "real_cdm", "aggregate_fields", "logs_clean"}
            and all(v is True for v in checks.values()), "Unconfirmed manual checks")
    sources = spec["sources"]
    require(set(sources) <= set(BOARD), "Unexpected metric")
    values, used, cache = {}, set(), {}
    for key, src in sources.items():
        require(set(src) == {"file", "pointer", "unit"}, "Use raw JSON pointer and explicit unit")
        name, path, unit = src["file"], src["pointer"], src["unit"]
        require(name in receipt["artifacts_sha256"] and name.endswith(".json"), "Unknown artifact")
        require((name, path) not in used, "Reused metric pointer")
        used.add((name, path))
        if name not in cache:
            data = read(root / name)
            require(omni.sha(data) == receipt["artifacts_sha256"][name], "Changed metric file")
            cache[name] = json.loads(data, object_pairs_hook=unique)
        value = pointer(cache[name], path)
        if key.endswith("_edit"):
            require(unit == "distance" and 0 <= value <= 1, "Edit distance requires [0,1]")
        else:
            require(unit in ("fraction", "percent"), "Use percent or fraction")
            if unit == "fraction":
                value *= 100
            require(0 <= value <= 100, "Metric outside [0,100]")
        values[key] = value

    unknowns = sorted(set(BOARD) - values.keys())
    computed = None
    if {"text_edit", "teds", "cdm"} <= values.keys():
        computed = ((1 - values["text_edit"]) * 100 + values["teds"] + values["cdm"]) / 3
        if "overall" in values:
            require(abs(computed - values["overall"]) <= 0.00500001, "Overall crosscheck failed")

    def compare(target):
        return {k: None if k not in values else
                values[k] <= v if k.endswith("_edit") else values[k] >= v
                for k, v in target.items()}

    author, board = compare(AUTHOR), compare(BOARD)
    # Some evaluator revisions output the three components without Overall.
    display = dict(values)
    if computed is not None and "overall" not in values:
        display["overall"] = computed
    def reached(key):
        if key not in display:
            return None
        target, digits = PROFILE[key]
        val = Decimal(str(display[key])).quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP)
        return val <= Decimal(str(target)) if key.endswith("_edit") else val >= Decimal(str(target))
    by_metric = {key: reached(key) for key in PROFILE}
    return {
        "author_profile_at_display_precision": by_metric,
        "complete_profile_at_display_precision": all(by_metric.values()) and computed is not None,
        "overall_source": "reported" if "overall" in values else
                          "derived" if computed is not None else "unknown",
        "status": "requires_review", "unknown_metrics": unknowns,
        "receipt_sha256": omni.sha(raw), "mapping_sha256": omni.sha(raw_map),
        "logs_sha256_at_review": logs, "values": values, "computed_overall": computed,
        "author_thresholds_met": author, "leaderboard_thresholds_met": board,
        "author_numerically_eligible": not unknowns and all(author.values()) and computed >= AUTHOR["overall"],
        "board_numerically_eligible": not unknowns and all(board.values()) and computed >= BOARD["overall"],
        "requires_human_review": ["aggregate pointer semantics and units", "test isolation",
                                  "same-protocol local baseline", "independent reproducibility"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("evaluation", "metrics", "out"):
        parser.add_argument("--" + arg, required=True, type=Path)
    args = parser.parse_args()
    try:
        require(not args.out.resolve().is_relative_to(args.evaluation.resolve()),
                "Keep the scorecard outside the evaluation directory")
        result = score(args.evaluation, args.metrics)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("xb") as stream:
            stream.write(omni.encode(result))
    except (OSError, ValueError, TypeError, LookupError, AttributeError, OverflowError) as exc:
        print(f"scorecard: {exc}", file=sys.stderr)
        return 1
    print("requires_review", "unknown_metrics:", result["unknown_metrics"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
