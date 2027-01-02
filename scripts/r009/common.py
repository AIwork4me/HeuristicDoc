"""Shared read-only helpers for the R009 pipeline. Standard library only."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path


def sha(data):
    return hashlib.sha256(data).hexdigest()


def canonical(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def read_json(path):
    return json.loads(Path(path).read_bytes().decode("utf-8-sig"))


def read_jsonl(path):
    return [json.loads(line) for line in
            Path(path).read_bytes().decode("utf-8-sig").splitlines() if line.strip()]


def write_json(path, obj):
    Path(path).write_text(json.dumps(obj, ensure_ascii=False, sort_keys=True,
                                     indent=2, allow_nan=False) + "\n",
                          encoding="utf-8", newline="\n")


def write_jsonl(path, rows):
    Path(path).write_bytes(b"".join(canonical(r) + b"\n" for r in rows))


def text_ok(text):
    if type(text) is not str or not text.strip():
        return False
    try:
        text.encode("utf-8")
    except UnicodeError:
        return False
    return "\x00" not in text and "\ufffd" not in text


def tight_vertical_box(gray, w, h, box, pad=3):
    """Trim only white rows inside a policy cut; preserve the full original width."""
    x0, y0, x1, y1 = [int(v) for v in box]
    y0, y1 = max(0, y0), min(h, y1)
    lo, hi = min(gray), max(gray)
    if hi - lo < 48:
        return (x0, y0, x1, y1)
    threshold = (lo + hi) // 2
    rows = [y for y in range(y0, y1)
            if min(gray[y * w + x0:y * w + x1]) < threshold]
    if not rows:
        return (x0, y0, x1, y1)
    return (x0, max(y0, rows[0] - pad), x1, min(y1, rows[-1] + 1 + pad))
