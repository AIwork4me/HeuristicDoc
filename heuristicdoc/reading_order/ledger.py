"""Append-only budget and trial ledgers stored outside the public repository."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import time
import uuid


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def sha256_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def sha256_json(value):
    return hashlib.sha256(json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")).hexdigest()


class BudgetExceeded(RuntimeError):
    pass


class LedgerLock:
    def __init__(self, path, timeout=30.0):
        self.path = Path(path)
        self.timeout = timeout

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        until = time.monotonic() + self.timeout
        while True:
            try:
                fd = os.open(str(self.path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.close(fd)
                return self
            except FileExistsError:
                if time.monotonic() >= until:
                    raise TimeoutError("ledger lock timeout")
                time.sleep(0.05)

    def __exit__(self, exc_type, exc, tb):
        try:
            self.path.unlink()
        except FileNotFoundError:
            pass
        return False


class BudgetLedger:
    """Reserve attempts before an action; append-only and non-refundable."""
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            self.path.write_text("", encoding="utf-8")

    def entries(self):
        return [json.loads(line) for line in self.path.read_text("utf-8-sig").splitlines()
                if line.strip()]

    def used(self, kind):
        return sum(int(item.get("amount", 0)) for item in self.entries()
                   if item.get("kind") == kind)

    def reserve(self, kind, amount, cap, *, reason, metadata=None):
        amount = int(amount)
        if amount < 0:
            raise ValueError("negative budget reservation")
        if amount == 0:
            return {"event_id": "no-op", "kind": kind, "amount": 0, "used": self.used(kind),
                    "remaining": max(0, cap - self.used(kind))}
        with LedgerLock(self.path.with_suffix(".lock")):
            entries = self.entries()
            used = sum(int(item.get("amount", 0)) for item in entries
                       if item.get("kind") == kind)
            if used + amount > cap:
                raise BudgetExceeded(
                    f"{kind}: used={used} requested={amount} cap={cap}")
            event = {
                "event_id": "BUD-" + uuid.uuid4().hex[:16],
                "timestamp_utc": utc_now(), "kind": kind, "amount": amount,
                "used_before": used, "used_after": used + amount, "cap": cap,
                "reason": reason, "metadata": metadata or {},
            }
            with self.path.open("a", encoding="utf-8", newline="\n") as handle:
                handle.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")
                handle.flush()
                os.fsync(handle.fileno())
            return {"event_id": event["event_id"], "kind": kind, "amount": amount,
                    "used": used + amount, "remaining": cap - used - amount}

    def summary(self):
        out = {}
        for item in self.entries():
            entry = out.setdefault(item["kind"], {"used": 0, "events": 0})
            entry["used"] += int(item.get("amount", 0))
            entry["events"] += 1
        return out


class TrialLedger:
    """Append-only experiment memory; older lines are never rewritten."""
    REQUIRED = {
        "trial_id", "parent_trial_id", "agent_or_route", "stage", "world",
        "timestamp_utc", "policy_name", "change_type", "failure_evidence_sha",
        "observed_failure", "similar_success", "hypothesis",
        "minimal_discriminating_test", "expected_behavior", "code_before_sha",
        "code_after_sha", "diff_sha256", "input_manifest_sha256", "output_sha256",
        "seed", "source_or_template_counts", "evaluated_pages",
        "cumulative_policy_page_evaluations", "score_before", "score_after",
        "fixed", "lost", "persistent_errors", "persistent_correct", "wall_time",
        "cpu_time", "peak_rss", "source_bytes", "auxiliary_bytes", "decision",
        "decision_reason", "next_hypothesis", "agent_model",
        "agent_cost_if_available",
    }
    CHANGE_TYPES = {
        "STRUCTURAL_EDIT", "SCALAR_TUNING", "SIMULATOR_REPAIR", "EVALUATOR_REPAIR",
        "INFRASTRUCTURE_FIX", "POLICY_SIMPLIFICATION",
    }

    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            self.path.write_text("", encoding="utf-8")

    def entries(self):
        return [json.loads(line) for line in self.path.read_text("utf-8-sig").splitlines()
                if line.strip()]

    def append(self, entry):
        item = dict(entry)
        missing = sorted(self.REQUIRED - set(item))
        if missing:
            raise ValueError("trial missing fields: " + ", ".join(missing))
        if item["change_type"] not in self.CHANGE_TYPES:
            raise ValueError("unknown change_type")
        if not item.get("timestamp_utc"):
            item["timestamp_utc"] = utc_now()
        if not item.get("trial_id"):
            item["trial_id"] = "TRIAL-" + uuid.uuid4().hex[:12]
        with LedgerLock(self.path.with_suffix(".lock")):
            existing = self.entries()
            if any(row.get("trial_id") == item["trial_id"] for row in existing):
                raise ValueError("trial_id already exists; ledger is append-only")
            with self.path.open("a", encoding="utf-8", newline="\n") as handle:
                handle.write(json.dumps(item, ensure_ascii=False, sort_keys=True) + "\n")
                handle.flush()
                os.fsync(handle.fileno())
        return item

    def write_summary_csv(self, output_dir):
        import csv
        rows = self.entries()
        output = Path(output_dir)
        output.mkdir(parents=True, exist_ok=True)
        fields = [
            "trial_id", "parent_trial_id", "agent_or_route", "stage", "world",
            "policy_name", "change_type", "code_before_sha", "code_after_sha",
            "evaluated_pages", "score_before", "score_after", "fixed", "lost",
            "persistent_errors", "persistent_correct", "decision", "wall_time",
            "cpu_time", "peak_rss", "source_bytes", "auxiliary_bytes",
        ]
        with (output / "summary.csv").open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)
