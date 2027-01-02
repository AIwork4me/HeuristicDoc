"""R010 freeze, one-time holdout access and forbidden-call guards (CPU only)."""
from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import stat
import subprocess
from typing import Any

from .render import source_code_sha
from .schema import sha256_bytes, sha256_json

DISALLOWED_CALL_KINDS = (
    "paddleocr_vl_inference", "pp_doclayout_inference", "pp_ocr_inference",
    "other_ocr_inference", "training", "gpu_inference", "npu_inference",
    "external_model", "official_score",
)
PUBLIC_LEAK_PATTERNS = (
    re.compile(r"(?i)[A-Z]:[\\/]Users[\\/]"),
    re.compile(r"(?i)[A-Z]:[\\/].*AppData[\\/]"),
    re.compile(r"(?i)r009-state|r010-state|r006-judge|r008-run-"),
    re.compile(r"(?i)[\\/](?:Desktop|Documents|Downloads)[\\/]"),
    re.compile(r"(?i)gh[pousr]_[0-9A-Za-z]{25,}|github_pat_[0-9a-z_]{20,}"),
)


class AccessViolation(PermissionError):
    pass


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def read_json(path):
    return json.loads(Path(path).read_text("utf-8-sig"))


def write_json(path, value, *, read_only=False):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
                    encoding="utf-8", newline="\n")
    if read_only:
        os.chmod(path, stat.S_IREAD)
    return path


def sha_file(path):
    return sha256_bytes(Path(path).read_bytes())


def git_identity(root=None):
    """Return the repository commit/branch and whether the tree is clean.

    The frozen commit is part of the external receipt so a later checkout or
    uncommitted edit cannot silently stand in for the measured code.
    """
    root = Path(root or Path(__file__).resolve().parents[2])
    try:
        head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root,
                                       stderr=subprocess.DEVNULL, timeout=15).decode().strip()
        branch = subprocess.check_output(["git", "branch", "--show-current"], cwd=root,
                                         stderr=subprocess.DEVNULL, timeout=15).decode().strip()
        dirty = subprocess.check_output(["git", "status", "--porcelain"], cwd=root,
                                        stderr=subprocess.DEVNULL, timeout=15).decode().strip()
        return {"git_head_sha": head, "git_branch": branch, "git_tree_clean": dirty == ""}
    except Exception:
        return {"git_head_sha": None, "git_branch": None, "git_tree_clean": False}


def public_leak(text) -> list[str]:
    return [p.pattern for p in PUBLIC_LEAK_PATTERNS if p.search(str(text))]


def complete_net_saving(realizable_history_ms, costs):
    """Full Net Saving is null whenever a required cost component is missing."""
    required = ("cpu_screening", "candidate_cutting", "rm_recognition",
                "assembly_validation", "fallback_switching")
    missing = [k for k in required if costs.get(k) is None]
    if realizable_history_ms is None or missing:
        return {"net_saving_ms": None,
                "missing": (["history"] if realizable_history_ms is None else []) + missing}
    total = sum(costs[k] for k in required)
    return {"net_saving_ms": realizable_history_ms - total, "missing": [],
            "total_measured_cost_ms": total}


class ForbiddenCallGuard:
    """A counter that hard-fails any attempted model/training/score invocation."""
    def __init__(self):
        self.attempts = {k: 0 for k in DISALLOWED_CALL_KINDS}
        self.allowed = {k: 0 for k in DISALLOWED_CALL_KINDS}

    def attempt(self, kind):
        if kind not in self.attempts:
            raise ValueError("unknown call kind")
        self.attempts[kind] += 1
        raise AccessViolation("R010 forbids " + kind)

    def summary(self):
        return {"attempted": sum(self.attempts.values()),
                "allowed": sum(self.allowed.values()),
                "counts_attempted": dict(self.attempts), "counts_allowed": dict(self.allowed)}


class HoldoutAccessGuard:
    """Receipt-gated holdout access with one-time reveal logging."""
    def __init__(self, state_dir, receipt_path):
        self.state_dir = Path(state_dir)
        self.receipt_path = Path(receipt_path)

    def receipt(self, expected_code_sha=None):
        if not self.receipt_path.is_file():
            raise AccessViolation("holdout/freeze receipt missing")
        receipt = read_json(self.receipt_path)
        if receipt.get("schema") != "hd.r010.freeze_receipt.v1":
            raise AccessViolation("wrong freeze receipt schema")
        if receipt.get("code_fingerprint") != source_code_sha():
            raise AccessViolation("policy/code fingerprint changed after freeze")
        expected = ((expected_code_sha,) if isinstance(expected_code_sha, str)
                    else (expected_code_sha or ()))
        if expected and receipt.get("code_fingerprint") not in expected:
            raise AccessViolation("wrong version digest")
        if receipt.get("read_only") is not True:
            raise AccessViolation("holdout receipt is not marked read-only")
        dims = ("code_fingerprint", "input_hashes", "version",
                "version_digest", "task_base_sha", "r009_final_head", "created_utc")
        for key in dims:
            if key not in receipt or receipt[key] in (None, "", {}):
                raise AccessViolation("receipt missing " + key)
        expected_digest = sha256_json({
            "version": receipt["version"], "selection": receipt.get("selection"),
            "code_fingerprint": receipt["code_fingerprint"],
        })
        if receipt["version_digest"] != expected_digest:
            raise AccessViolation("wrong frozen version digest")
        return receipt

    def read_protected(self, path):
        self.receipt()  # accessing any held-out path before freeze is refused
        return Path(path).read_text("utf-8-sig")

    def reveal_once(self, which, *, expected_code_sha=None):
        receipt = self.receipt(expected_code_sha) if expected_code_sha else self.receipt()
        state_path = self.state_dir / "reveal_state.json"
        state = read_json(state_path) if state_path.is_file() else {
            "schema": "hd.r010.reveal_state.v1", "revealed": {}, "violations": []}
        if which in state["revealed"]:
            state["violations"].append({"at_utc": utc_now(), "which": which,
                                       "reason": "duplicate_reveal_attempt"})
            write_json(state_path, state)
            self._append_log({"event": "duplicate_reveal_blocked", "which": which,
                              "at_utc": utc_now()})
            raise AccessViolation("holdout already revealed; duplicate blocked and logged")
        state["revealed"][which] = {"at_utc": utc_now(),
                                   "code_fingerprint": receipt["code_fingerprint"]}
        write_json(state_path, state)
        self._append_log({"event": "reveal_once", "which": which, "at_utc": utc_now(),
                          "code_fingerprint": receipt["code_fingerprint"]})
        return receipt

    def _append_log(self, event):
        state = self.state_dir / "reveal_state.json"
        if state.is_file():
            payload = read_json(state)
            payload.setdefault("audit_log", []).append(event)
            write_json(state, payload)


def freeze_receipt(state_dir, receipt_path, *, task_base_sha, r009_final_head,
                   version, input_hashes, selection, failures=None, notes=None,
                   allow_overwrite=False):
    """Write one repository-external read-only receipt; never rewrite by default."""
    receipt_path = Path(receipt_path)
    if receipt_path.exists() and not allow_overwrite:
        raise FileExistsError("freeze receipt already exists; refusing to overwrite")
    if public_leak(str(input_hashes)):
        raise ValueError("freeze inputs appear to contain a private path")
    payload = {
        "schema": "hd.r010.freeze_receipt.v1",
        "created_utc": utc_now(),
        "task_base_sha": task_base_sha,
        "r009_final_head": r009_final_head,
        "code_fingerprint": source_code_sha(),
        "version": version,
        "version_digest": sha256_json({
            "version": version, "selection": selection,
            "code_fingerprint": source_code_sha(),
        }),
        "selection": selection,
        "input_hashes": input_hashes,
        "failures": failures or [],
        "notes": notes or [],
        "read_only": True,
        "scope": "A-D unified freeze before any holdout or Real-Audit reveal",
    }
    payload.update(git_identity())
    write_json(receipt_path, payload, read_only=True)
    return payload


def verify_freeze(receipt_path):
    receipt = read_json(receipt_path)
    if receipt.get("schema") != "hd.r010.freeze_receipt.v1":
        raise AccessViolation("wrong freeze schema")
    if receipt.get("code_fingerprint") != source_code_sha():
        raise AccessViolation("code changed after freeze")
    if receipt.get("read_only") is not True:
        raise AccessViolation("freeze receipt not marked read-only")
    return receipt
