"""R007 private judge only. No models, GT files, per-page output or network."""
import argparse
import csv
import hashlib
import io
import json
import math
import re
from collections import Counter
from pathlib import Path

KEY = "uid,group,split".split(",")
FIELDS = KEY + "take,teacher,hybrid,critical,teacher_ms,hybrid_ms".split(",")
SPLITS = ("X", "Adapt", "Z", "H", "L")
VIEWS = SPLITS + ("HL", "ALL")
N = 1651


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def csv_rows(raw, header):
    reader = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    require(next(reader, None) == header, "bad header")
    rows = list(reader)
    require(all(len(r) == len(header) for r in rows), "bad column count")
    return rows


def ratio(a, b):
    return a / b if b else None


def zero_upper(n):
    return -math.expm1(math.log(0.05) / n) if n else None


def metrics(rows):
    # 1=correct, 0=wrong, ?=unresolved. Never convert ? to a zero event.
    matrix = Counter(r[4] + r[5] for r in rows)
    n = len(rows)
    correct = sum(r[5] == "1" for r in rows)
    base = sum(r[4] == "1" for r in rows)
    loss, unknown = matrix["10"], matrix["1?"]
    critical = Counter(r[6] for r in rows)
    groups = len({r[1] for r in rows})
    base_groups = len({r[1] for r in rows if r[4] == "1"})
    return {
        "pages": n, "sources": groups,
        "strict_success_pages": correct, "strict_success_rate": ratio(correct, n),
        "sources_with_success": len({r[1] for r in rows if r[5] == "1"}),
        "teacher_to_hybrid": {a+b: matrix[a+b] for a in "10?" for b in "10?"},
        "teacher_correct": base, "gains": matrix["01"], "losses": loss,
        "regression_rate": None if unknown else ratio(loss, base),
        "rr_min": ratio(loss, base), "rr_max": ratio(loss + unknown, base),
        "teacher_correct_sources": base_groups,
        "zero_regression_source_u95": None if loss or unknown else zero_upper(base_groups),
        "critical_pages": critical["1"], "critical_unknown": critical["?"],
        "zero_critical_source_u95": None if critical["1"] or critical["?"] else zero_upper(groups),
    }


def paired_time(times, n):
    result = {"measured_pairs": len(times), "missing_pairs": n-len(times),
              "teacher": None, "hybrid": None, "speedup": None, "net_saved_ms": None}
    if n and len(times) == n:
        for arm, values in zip(("teacher", "hybrid"), zip(*times)):
            v = sorted(values)
            result[arm] = {"sum_ms": math.fsum(v), "p50_ms": v[math.ceil(n*.5)-1],
                           "p95_ms": v[math.ceil(n*.95)-1]}
        a, b = result["teacher"]["sum_ms"], result["hybrid"]["sum_ms"]
        result.update(speedup=a/b, net_saved_ms=a-b)
    return result


def evaluate(manifest, digest, records, stage, view):
    require(stage in ("C", "D") and view in VIEWS, "bad stage or view")
    require(hashlib.sha256(manifest).hexdigest() == digest, "manifest digest mismatch")
    keys = csv_rows(manifest, KEY)
    require(len(keys) == N and len({k[0] for k in keys}) == N, "not 1651 unique pages")
    labels = {}
    for uid, group, split in keys:
        require(all(re.fullmatch("[a-f0-9]{64}", k) for k in (uid, group)), "bad opaque key")
        require(split in SPLITS and labels.setdefault(group, split) == split,
                "bad label or cross-split source")
    allowed = {"ALL": SPLITS, "HL": ("H", "L")}.get(view, (view,))
    expected = [k for k in keys if k[2] in allowed]
    rows = csv_rows(records, FIELDS)
    require([r[:3] for r in rows] == expected, "missing, extra, reordered or mismatched page")
    times = []
    for _, _, _, take, t, h, c, a, b in rows:
        require(take in ("1", "0") and all(v in ("0", "1", "?") for v in (t,h,c)),
                "unknown flag format")
        require(not (c == "1" and h == "1"), "critical failure marked correct")
        if stage == "C":
            require(not a and not b, "C must not report live timings")
            require(take == "1" or t == h, "C fallback differs from teacher")
        if a or b:
            require(bool(a and b), "orphan timing")
            x, y = float(a), float(b)
            require(all(math.isfinite(v) and v > 0 for v in (x,y)), "bad timing")
            times.append((x, y))
    taken = [r for r in rows if r[3] == "1"]
    m = metrics(taken)
    return {"stage": stage, "view": view, "all_pages": metrics(rows), "taken": m,
            "fallback_pages": len(rows) - len(taken), "take_rate": ratio(len(taken), len(rows)),
            "independent_success_per_page": ratio(m["strict_success_pages"], len(rows)),
            "live_layout": paired_time(times, len(rows)) if stage == "D" else None}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--manifest", type=Path, required=True)
    p.add_argument("--manifest-sha256", required=True)
    p.add_argument("--rows", type=Path, required=True)
    p.add_argument("--stage", choices=("C","D"), required=True)
    p.add_argument("--view", choices=VIEWS, required=True)
    a = p.parse_args()
    try:
        result = evaluate(a.manifest.read_bytes(), a.manifest_sha256, a.rows.read_bytes(),
                          a.stage, a.view)
        print(json.dumps(result, allow_nan=False, indent=2))
    except (ValueError, OSError, csv.Error, ArithmeticError):
        p.error("private judge input rejected; inspect local files and PAIRED.md")


if __name__ == "__main__":
    main()
