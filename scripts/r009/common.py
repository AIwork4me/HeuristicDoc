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
