"""Offline-only R007 budget guard and synthetic geometry test entry.

This module is intentionally independent of the measured runner, student, teacher,
and panda/PaddleX backends. It has no network imports and no real-model adapter.
It proves only the implementation exercised by --self-test; it does not retroactively
qualify the historical R007-B/C/D0 runs.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

RUN_SCHEMA = "hd.r007.budget_guard.v1"
PENDING = "pending_review"


class GuardError(RuntimeError):
    pass


class RunLockedError(GuardError):
    pass


class LedgerStateError(GuardError):
    pass


class IdentityMismatchError(GuardError):
    pass


class BudgetExceededError(GuardError):
    pass


class DuplicatePageError(GuardError):
    pass


class DuplicateCallError(GuardError):
    pass


class StateUnknownError(GuardError):
    pass


class GeometryError(GuardError):
    pass


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(value):
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


def wall_clock():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


class FakeClock:
    """Deterministic clock for the offline entry."""
    def __init__(self, start=0):
        self.value = start

    def __call__(self):
        self.value += 1
        return f"fake-{self.value:06d}"


def normalize_policy(policy):
    """Validate and canonicalize page/call cap rules."""
    if not isinstance(policy, dict):
        raise ValueError("policy must be a dict")
    out = {"page_caps": [], "call_caps": []}
    for rule in policy.get("page_caps", []):
        for key in ("stage", "arm", "input_kind", "max"):
            if key not in rule:
                raise ValueError("page cap missing " + key)
        out["page_caps"].append({
            "task": str(rule.get("task", "*")), "stage": str(rule["stage"]),
            "arm": str(rule["arm"]), "input_kind": str(rule["input_kind"]),
            "max": int(rule["max"])})
    for rule in policy.get("call_caps", []):
        for key in ("stage", "arm", "request_id", "max"):
            if key not in rule:
                raise ValueError("call cap missing " + key)
        out["call_caps"].append({
            "task": str(rule.get("task", "*")), "stage": str(rule["stage"]),
            "arm": str(rule["arm"]), "input_kind": str(rule.get("input_kind", "*")),
            "request_id": str(rule["request_id"]), "max": int(rule["max"])})
    out["page_caps"].sort(key=lambda r: (r["task"], r["stage"], r["arm"], r["input_kind"], r["max"]))
    out["call_caps"].sort(key=lambda r: (r["task"], r["stage"], r["arm"], r["input_kind"],
                                          r["request_id"], r["max"]))
    for group in ("page_caps", "call_caps"):
        if any(r["max"] < 0 for r in out[group]):
            raise ValueError("negative cap")
    return out


class RunFileLock:
    """Non-blocking OS-backed single active-run lock."""
    def __init__(self, path):
        self.path = Path(path)
        self.fd = None

    def acquire(self):
        self.fd = os.open(str(self.path), os.O_RDWR | os.O_CREAT, 0o600)
        try:
            if os.name == "nt":
                import msvcrt
                if os.fstat(self.fd).st_size == 0:
                    os.write(self.fd, b"0")
                os.lseek(self.fd, 0, os.SEEK_SET)
                msvcrt.locking(self.fd, msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            try:
                os.close(self.fd)
            finally:
                self.fd = None
            raise RunLockedError("run is already active") from exc

    def release(self):
        if self.fd is None:
            return
        try:
            if os.name == "nt":
                import msvcrt
                os.lseek(self.fd, 0, os.SEEK_SET)
                msvcrt.locking(self.fd, msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.fd, fcntl.LOCK_UN)
        finally:
            os.close(self.fd)
            self.fd = None


@dataclass(frozen=True)
class PageTicket:
    task: str
    stage: str
    arm: str
    input_kind: str
    page_id: str


@dataclass(frozen=True)
class CallTicket:
    task: str
    stage: str
    arm: str
    input_kind: str
    page_id: str
    request_id: str


class BudgetGuard:
    """Persistent transactional budget guard with one active run lock."""
    def __init__(self, base_dir, run_id, task, identity, policy, clock=None):
        if not run_id or any(ch in run_id for ch in "/\\") or run_id in (".", ".."):
            raise ValueError("unsafe run_id")
        self.base_dir = Path(base_dir)
        self.run_id = run_id
        self.task = str(task)
        self.identity = identity
        self.identity_sha256 = digest(identity)
        self.policy = normalize_policy(policy)
        self.policy_sha256 = digest(self.policy)
        self.clock = clock or wall_clock
        self.run_dir = self.base_dir / run_id
        self.anchor_path = self.run_dir / "run.anchor.json"
        self.ledger_path = self.run_dir / "ledger.sqlite3"
        self.lock_path = self.run_dir / "run.lock"
        self.lock = None
        self.conn = None
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.lock = RunFileLock(self.lock_path)
        self.lock.acquire()
        try:
            self._open()
        except Exception:
            self._close_quietly()
            raise

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()
        return False

    def _close_quietly(self):
        if self.conn is not None:
            try:
                self.conn.close()
            finally:
                self.conn = None
        if self.lock is not None:
            self.lock.release()

    def close(self):
        self._close_quietly()

    def _connect(self):
        return sqlite3.connect(str(self.ledger_path), timeout=5.0, isolation_level=None)

    def _init_new(self):
        conn = self._connect()
        try:
            conn.execute("PRAGMA synchronous=FULL")
            conn.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
            conn.execute(
                "CREATE TABLE page_slots ("
                "task TEXT NOT NULL, stage TEXT NOT NULL, arm TEXT NOT NULL, "
                "input_kind TEXT NOT NULL, page_id TEXT NOT NULL, status TEXT NOT NULL, "
                "created_at TEXT NOT NULL, updated_at TEXT NOT NULL, "
                "PRIMARY KEY(task, stage, arm, input_kind, page_id))")
            conn.execute(
                "CREATE TABLE calls ("
                "task TEXT NOT NULL, stage TEXT NOT NULL, arm TEXT NOT NULL, "
                "input_kind TEXT NOT NULL, page_id TEXT NOT NULL, request_id TEXT NOT NULL, "
                "status TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, "
                "error TEXT, PRIMARY KEY(task, stage, arm, input_kind, page_id, request_id))")
            init_token = os.urandom(24).hex()
            now = str(self.clock())
            meta = {"schema": RUN_SCHEMA, "run_id": self.run_id, "task": self.task,
                    "identity_sha256": self.identity_sha256,
                    "policy_sha256": self.policy_sha256, "init_token": init_token,
                    "created_at": now, "policy": canonical(self.policy),
                    "identity": canonical(self.identity)}
            conn.executemany("INSERT INTO meta(key, value) VALUES(?, ?)", list(meta.items()))
            conn.execute("COMMIT") if conn.in_transaction else None
        finally:
            conn.close()
        anchor = {"schema": RUN_SCHEMA, "run_id": self.run_id, "task": self.task,
                  "identity_sha256": self.identity_sha256, "policy_sha256": self.policy_sha256,
                  "init_token": meta["init_token"], "created_at": now}
        tmp = self.anchor_path.with_name(self.anchor_path.name + ".tmp")
        tmp.write_text(json.dumps(anchor, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
        os.replace(tmp, self.anchor_path)
        self.conn = self._connect()
        self.conn.execute("PRAGMA synchronous=FULL")

    def _validate_anchor(self):
        try:
            anchor = json.loads(self.anchor_path.read_text(encoding="utf-8"))
        except Exception as exc:
            raise LedgerStateError("anchor is unreadable") from exc
        if not isinstance(anchor, dict):
            raise LedgerStateError("anchor is malformed")
        checks = {
            "schema": RUN_SCHEMA, "run_id": self.run_id, "task": self.task,
            "identity_sha256": self.identity_sha256, "policy_sha256": self.policy_sha256}
        for key, expected in checks.items():
            if anchor.get(key) != expected:
                raise IdentityMismatchError("anchor mismatch: " + key)
        if not isinstance(anchor.get("init_token"), str) or not anchor["init_token"]:
            raise LedgerStateError("anchor init token missing")
        return anchor

    def _validate_ledger(self, anchor):
        if not self.ledger_path.is_file() or self.ledger_path.stat().st_size == 0:
            raise LedgerStateError("initialized ledger is missing or empty")
        conn = None
        try:
            conn = self._connect()
            meta = dict(conn.execute("SELECT key, value FROM meta").fetchall())
            tables = {row[0] for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        except sqlite3.DatabaseError as exc:
            try:
                if conn is not None:
                    conn.close()
            except Exception:
                pass
            raise LedgerStateError("ledger is unreadable or corrupt") from exc
        if not {"meta", "page_slots", "calls"} <= tables:
            conn.close()
            raise LedgerStateError("ledger schema tables missing")
        expected = {"schema": RUN_SCHEMA, "run_id": self.run_id, "task": self.task,
                    "identity_sha256": self.identity_sha256, "policy_sha256": self.policy_sha256,
                    "init_token": anchor["init_token"]}
        for key, value in expected.items():
            if meta.get(key) != value:
                conn.close()
                if key in ("identity_sha256", "policy_sha256", "run_id", "task"):
                    raise IdentityMismatchError("ledger mismatch: " + key)
                raise LedgerStateError("ledger state mismatch: " + key)
        self.conn = conn
        self.conn.execute("PRAGMA synchronous=FULL")

    def _open(self):
        anchor_exists = self.anchor_path.is_file()
        ledger_exists = self.ledger_path.is_file()
        if not anchor_exists and not ledger_exists:
            self._init_new()
            return
        if anchor_exists and not ledger_exists:
            raise LedgerStateError("initialized ledger is missing; refusing to recreate")
        if ledger_exists and not anchor_exists:
            raise LedgerStateError("ledger exists without init anchor; refusing to adopt")
        anchor = self._validate_anchor()
        self._validate_ledger(anchor)
        now = str(self.clock())
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            self.conn.execute("UPDATE page_slots SET status=?, updated_at=? WHERE status='reserved'",
                              (PENDING, now))
            self.conn.execute("UPDATE calls SET status=?, updated_at=? WHERE status='reserved'",
                              (PENDING, now))
            self.conn.execute("COMMIT")
        except Exception:
            self.conn.execute("ROLLBACK")
            raise
        pending = self.conn.execute(
            "SELECT (SELECT COUNT(*) FROM page_slots WHERE status IN ('reserved', ?)), "
            "(SELECT COUNT(*) FROM calls WHERE status IN ('reserved', ?))",
            (PENDING, PENDING)).fetchone()
        if pending[0] or pending[1]:
            raise StateUnknownError(
                "unknown unclosed state: reserved/pending pages=%s calls=%s; continuation refused"
                % (int(pending[0]), int(pending[1])))

    def _transaction(self, body):
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            result = body()
            self.conn.execute("COMMIT")
            return result
        except Exception:
            self.conn.execute("ROLLBACK")
            raise

    def _matches(self, rule, stage, arm, input_kind=None, request_id=None):
        if rule["task"] not in ("*", self.task) or rule["stage"] not in ("*", stage):
            return False
        if rule["arm"] not in ("*", arm):
            return False
        if input_kind is not None and rule.get("input_kind", "*") not in ("*", input_kind):
            return False
        if request_id is not None and rule.get("request_id", "*") not in ("*", request_id):
            return False
        return True

    def _count_pages_rule(self, rule, stage, arm, input_kind):
        where = ["task = ?"]
        args = [self.task]
        if rule["task"] != "*":
            where.append("task = ?"); args.append(rule["task"])
        if rule["stage"] != "*":
            where.append("stage = ?"); args.append(rule["stage"])
        if rule["arm"] != "*":
            where.append("arm = ?"); args.append(rule["arm"])
        if rule["input_kind"] != "*":
            where.append("input_kind = ?"); args.append(rule["input_kind"])
        return self.conn.execute("SELECT COUNT(*) FROM page_slots WHERE " + " AND ".join(where),
                                 args).fetchone()[0]

    def _count_calls_rule(self, rule):
        where = ["task = ?"]
        args = [self.task]
        for col in ("task", "stage", "arm", "input_kind", "request_id"):
            if rule[col] != "*":
                where.append(col + " = ?"); args.append(rule[col])
        return self.conn.execute("SELECT COUNT(*) FROM calls WHERE " + " AND ".join(where),
                                 args).fetchone()[0]

    def reserve_page(self, stage, arm, input_kind, page_id):
        stage, arm, input_kind, page_id = map(str, (stage, arm, input_kind, page_id))
        if not page_id:
            raise ValueError("empty page id")
        def body():
            old = self.conn.execute(
                "SELECT 1 FROM page_slots WHERE task=? AND stage=? AND arm=? AND input_kind=? AND page_id=?",
                (self.task, stage, arm, input_kind, page_id)).fetchone()
            if old:
                raise DuplicatePageError("duplicate page slot: %s/%s/%s/%s" %
                                         (stage, arm, input_kind, page_id))
            for rule in self.policy["page_caps"]:
                if self._matches(rule, stage, arm, input_kind):
                    count = self._count_pages_rule(rule, stage, arm, input_kind)
                    if count >= rule["max"]:
                        raise BudgetExceededError(
                            "page cap reached: stage=%s arm=%s input=%s count=%d cap=%d"
                            % (stage, arm, input_kind, count, rule["max"]))
            now = str(self.clock())
            self.conn.execute(
                "INSERT INTO page_slots(task, stage, arm, input_kind, page_id, status, "
                "created_at, updated_at) VALUES(?,?,?,?,?,?,?,?)",
                (self.task, stage, arm, input_kind, page_id, "reserved", now, now))
        self._transaction(body)
        return PageTicket(self.task, stage, arm, input_kind, page_id)

    def reserve_call(self, ticket, request_id):
        if not isinstance(ticket, PageTicket):
            raise TypeError("PageTicket required")
        request_id = str(request_id)
        def body():
            row = self.conn.execute(
                "SELECT status FROM page_slots WHERE task=? AND stage=? AND arm=? AND input_kind=? AND page_id=?",
                (self.task, ticket.stage, ticket.arm, ticket.input_kind, ticket.page_id)).fetchone()
            if row is None:
                raise GuardError("page ticket not in ledger")
            if row[0] != "reserved":
                raise GuardError("page is not open for a new call: " + str(row[0]))
            old = self.conn.execute(
                "SELECT 1 FROM calls WHERE task=? AND stage=? AND arm=? AND input_kind=? AND page_id=? AND request_id=?",
                (self.task, ticket.stage, ticket.arm, ticket.input_kind, ticket.page_id,
                 request_id)).fetchone()
            if old:
                raise DuplicateCallError("duplicate call request: " + request_id)
            for rule in self.policy["call_caps"]:
                if (self._matches(rule, ticket.stage, ticket.arm, ticket.input_kind, request_id)
                        and rule.get("request_id") in ("*", request_id)):
                    count = self._count_calls_rule(rule)
                    if count >= rule["max"]:
                        raise BudgetExceededError(
                            "call cap reached: stage=%s arm=%s request=%s count=%d cap=%d"
                            % (ticket.stage, ticket.arm, request_id, count, rule["max"]))
            now = str(self.clock())
            self.conn.execute(
                "INSERT INTO calls(task, stage, arm, input_kind, page_id, request_id, status, "
                "created_at, updated_at, error) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (self.task, ticket.stage, ticket.arm, ticket.input_kind, ticket.page_id,
                 request_id, "reserved", now, now, None))
        self._transaction(body)
        return CallTicket(self.task, ticket.stage, ticket.arm, ticket.input_kind,
                          ticket.page_id, request_id)

    def complete_call(self, call, status="completed", error=None):
        if not isinstance(call, CallTicket):
            raise TypeError("CallTicket required")
        if status not in ("completed", "failed"):
            raise ValueError("bad call status")
        if call.task != self.task:
            raise GuardError("ticket task mismatch")
        def body():
            now = str(self.clock())
            cur = self.conn.execute(
                "UPDATE calls SET status=?, updated_at=?, error=? WHERE task=? AND stage=? AND arm=? "
                "AND input_kind=? AND page_id=? AND request_id=? AND status='reserved'",
                (status, now, None if error is None else str(error)[:500], call.task, call.stage,
                 call.arm, call.input_kind, call.page_id, call.request_id))
            if cur.rowcount != 1:
                raise GuardError("call not open or missing")
        self._transaction(body)

    def complete_page(self, ticket, status="completed"):
        if not isinstance(ticket, PageTicket):
            raise TypeError("PageTicket required")
        if status not in ("completed", "failed"):
            raise ValueError("bad page status")
        def body():
            open_calls = self.conn.execute(
                "SELECT COUNT(*) FROM calls WHERE task=? AND stage=? AND arm=? AND input_kind=? "
                "AND page_id=? AND status IN ('reserved', ?)",
                (self.task, ticket.stage, ticket.arm, ticket.input_kind, ticket.page_id,
                 PENDING)).fetchone()[0]
            if open_calls:
                raise GuardError("page still has open calls")
            now = str(self.clock())
            cur = self.conn.execute(
                "UPDATE page_slots SET status=?, updated_at=? WHERE task=? AND stage=? AND arm=? "
                "AND input_kind=? AND page_id=? AND status='reserved'",
                (status, now, self.task, ticket.stage, ticket.arm, ticket.input_kind,
                 ticket.page_id))
            if cur.rowcount != 1:
                raise GuardError("page not open or missing")
        self._transaction(body)

    def count_pages(self, stage=None, arm=None, input_kind=None):
        clauses, args = ["task=?"], [self.task]
        for col, val in (("stage", stage), ("arm", arm), ("input_kind", input_kind)):
            if val is not None:
                clauses.append(col + "=?"); args.append(val)
        return self.conn.execute("SELECT COUNT(*) FROM page_slots WHERE " + " AND ".join(clauses),
                                 args).fetchone()[0]

    def count_calls(self, stage=None, arm=None, request_id=None, input_kind=None):
        clauses, args = ["task=?"], [self.task]
        for col, val in (("stage", stage), ("arm", arm), ("request_id", request_id),
                         ("input_kind", input_kind)):
            if val is not None:
                clauses.append(col + "=?"); args.append(val)
        return self.conn.execute("SELECT COUNT(*) FROM calls WHERE " + " AND ".join(clauses),
                                 args).fetchone()[0]


class FakePipeline:
    """Deterministic non-neural test double. is_real must be exactly False."""
    is_real = False

    def __init__(self, decision="take", crop_error=False):
        self.decision = decision
        self.crop_error = crop_error
        self.reads = 0
        self.student_calls = 0
        self.v4_forwards = 0
        self.crop_calls = 0

    def read_page(self, page_id):
        self.reads += 1
        return {"page": page_id}

    def student_decision(self, page_id):
        self.student_calls += 1
        return self.decision

    def v4_forward(self, page_id):
        self.v4_forwards += 1
        return {"boxes": [{"label": "text_block"}]}

    def crop(self, page_id):
        self.crop_calls += 1
        if self.crop_error:
            raise RuntimeError("crop failed after forward")
        return []


def ensure_offline_backend(pipeline):
    if getattr(pipeline, "is_real", None) is not False:
        raise GuardError("real backends are forbidden in the offline entry")


def execute_page(guard, spec, pipeline):
    """Execute one synthetic page with reserve-before-call accounting."""
    ensure_offline_backend(pipeline)
    mode = spec["mode"]
    ticket = guard.reserve_page(spec["stage"], spec["arm"], spec["input_kind"], spec["page_id"])
    try:
        pipeline.read_page(spec["page_id"])
        if mode in ("H_take", "H_fallback"):
            call = guard.reserve_call(ticket, "student")
            try:
                decision = pipeline.student_decision(spec["page_id"])
            except Exception as exc:
                guard.complete_call(call, "failed", repr(exc))
                raise
            guard.complete_call(call, "completed")
            if mode == "H_take" and decision != "take":
                raise GuardError("H_take expected student take")
            if mode == "H_fallback" and decision != "defer":
                raise GuardError("H_fallback expected student defer")
        if mode in ("T_direct", "H_fallback"):
            call = guard.reserve_call(ticket, "v4")
            try:
                pipeline.v4_forward(spec["page_id"])
                pipeline.crop(spec["page_id"])
            except Exception as exc:
                guard.complete_call(call, "failed", repr(exc))
                raise
            guard.complete_call(call, "completed")
        elif mode != "H_take":
            raise GuardError("unknown page mode")
        guard.complete_page(ticket, "completed")
        return ticket
    except Exception:
        try:
            guard.complete_page(ticket, "failed")
        except GuardError:
            pass
        raise


KNOWN_CATEGORIES = {"text_block", "title", "page_number", "header", "footer", "table",
                    "display_formula", "figure", "image", "text_mask", "chart", "seal",
                    "header_image", "footer_image", "aside_text"}
NO_RECOGNITION_CATEGORIES = {"figure", "image", "text_mask", "chart", "seal",
                             "header_image", "footer_image"}


def _finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))


def _transform_point(point, matrix):
    if matrix is None:
        return point
    x, y = point
    a, b, c, d, e, f = matrix
    return [a * x + b * y + c, d * x + e * y + f]


def _matrix(transform):
    if transform is None:
        return None
    if isinstance(transform, dict):
        transform = transform.get("matrix")
    if not isinstance(transform, (list, tuple)) or len(transform) != 6:
        raise GeometryError("bad transform: six finite coefficients required")
    mat = [float(v) for v in transform] if all(_finite(v) for v in transform) else None
    if mat is None or abs(mat[0] * mat[4] - mat[1] * mat[3]) < 1e-12:
        raise GeometryError("bad transform: singular or non-finite affine matrix")
    return mat


def normalize_ordered_geometry(blocks, image_size, transform=None, evidence_complete=True):
    """Keep every block in final order or raise; never silently drop a block."""
    if not evidence_complete:
        raise GeometryError("evidence incomplete: promotion is blocked")
    width, height = float(image_size[0]), float(image_size[1])
    if not (_finite(width) and _finite(height) and width > 0 and height > 0):
        raise GeometryError("bad image size")
    matrix = _matrix(transform)
    out = []
    orders = set()
    for block in blocks:
        if not isinstance(block, dict):
            raise GeometryError("block is not an object")
        category = block.get("category")
        if category not in KNOWN_CATEGORIES:
            raise GeometryError("unknown category: " + str(category))
        if "order" not in block or isinstance(block["order"], bool) or not isinstance(block["order"], int):
            raise GeometryError("missing or non-integer order")
        if block["order"] < 0 or block["order"] in orders:
            raise GeometryError("duplicate or negative order")
        orders.add(block["order"])
        if "polygon" in block:
            polygon = block["polygon"]
        elif "box" in block:
            box = block["box"]
            if not isinstance(box, (list, tuple)) or len(box) != 4:
                raise GeometryError("missing geometry: box needs four numbers")
            polygon = [[box[0], box[1]], [box[2], box[1]], [box[2], box[3]], [box[0], box[3]]]
        else:
            raise GeometryError("missing geometry: polygon or box required")
        if not isinstance(polygon, (list, tuple)) or len(polygon) < 3:
            raise GeometryError("missing geometry: polygon needs at least three points")
        points = []
        for point in polygon:
            if not isinstance(point, (list, tuple)) or len(point) < 2 or not all(
                    _finite(point[i]) for i in range(2)):
                raise GeometryError("non-finite or malformed polygon point")
            px, py = float(point[0]), float(point[1])
            tx, ty = _transform_point((px, py), matrix)
            if not (math.isfinite(tx) and math.isfinite(ty) and 0 <= tx <= width and 0 <= ty <= height):
                raise GeometryError("degenerate or out-of-bounds transformed polygon")
            points.append([tx, ty])
        area = 0.0
        for i, (x1, y1) in enumerate(points):
            x2, y2 = points[(i + 1) % len(points)]
            area += x1 * y2 - x2 * y1
        if abs(area) < 1e-9:
            raise GeometryError("degenerate box: zero area")
        if "needs_recognition" in block:
            needs = bool(block["needs_recognition"])
        else:
            needs = category not in NO_RECOGNITION_CATEGORIES
        out.append({"category": category, "polygon": points, "order": block["order"],
                    "needs_recognition": needs,
                    "ignored": bool(block.get("ignored", False))})
    out.sort(key=lambda b: b["order"])
    return out


def preflight_future_entry(independent_sources, guard_ready, geometry_evidence_complete=True,
                           unknown_critical_pages=0):
    """Future real-entry stub: report blocked before any model call."""
    reasons = []
    if not isinstance(independent_sources, int) or independent_sources < 30:
        reasons.append("insufficient_independent_sources")
    if not guard_ready:
        reasons.append("budget_guard_unavailable")
    if not geometry_evidence_complete:
        reasons.append("geometry_evidence_incomplete")
    if unknown_critical_pages:
        reasons.append("unknown_critical_pages")
    return {"ready": not reasons, "blocked": bool(reasons), "reasons": reasons, "model_calls": 0}


class Checks:
    def __init__(self):
        self.count = 0

    def check(self, condition, message):
        self.count += 1
        if not condition:
            raise AssertionError(message)

    def raises(self, expected, fn, message):
        self.count += 1
        try:
            fn()
        except expected:
            return
        except Exception as exc:
            raise AssertionError("%s: wrong exception %s" % (message, type(exc).__name__)) from exc
        raise AssertionError(message + ": did not raise")


WORKER_SOURCE = r'''
import json, os, sys, time
from pathlib import Path
repo = Path(sys.argv[1]); mode = sys.argv[2]; base = Path(sys.argv[3]); run_id = sys.argv[4]
identity = json.loads(sys.argv[5]); policy = json.loads(sys.argv[6])
sys.path.insert(0, str(repo))
from scripts.r007.budget_guard import BudgetGuard, GuardError
def guard():
    return BudgetGuard(base, run_id, "R007", identity, policy, clock=lambda: "fake-worker")
if mode == "hold":
    ready = Path(sys.argv[7]); release = Path(sys.argv[8])
    g = guard(); ready.write_text("ready", encoding="utf-8")
    deadline = time.time() + 20
    while not release.exists() and time.time() < deadline:
        time.sleep(0.02)
    g.close(); sys.exit(0)
if mode == "crash":
    g = guard()
    ticket = g.reserve_page("D0", "T", "real", "crash-page")
    call = g.reserve_call(ticket, "v4")
    os._exit(23)
if mode == "race":
    marker = Path(sys.argv[7])
    try:
        g = guard()
        ticket = g.reserve_page("D0", "T", "real", sys.argv[8])
        call = g.reserve_call(ticket, "v4")
        g.complete_call(call, "completed"); g.complete_page(ticket, "completed")
        line = {"ok": True}
        g.close()
    except Exception as exc:
        line = {"ok": False, "error": type(exc).__name__}
    with marker.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(line, sort_keys=True) + "\n")
    sys.exit(0)
sys.exit(2)
'''


def _worker_command(worker, repo, mode, base, run_id, identity, policy, *extra):
    return [sys.executable, "-B", "-X", "utf8", str(worker), str(repo), mode, str(base), run_id,
            json.dumps(identity, ensure_ascii=False, sort_keys=True),
            json.dumps(policy, ensure_ascii=False, sort_keys=True), *map(str, extra)]


def _wait_for(path, timeout=15.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if Path(path).exists():
            return True
        time.sleep(0.02)
    return False


def run_offline_scenarios():
    checks = Checks()
    try:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            base = root / "store"
            repo = Path(__file__).resolve().parents[2]
            worker = root / "worker.py"
            worker.write_text(WORKER_SOURCE, encoding="utf-8")

            # B: 360 V4 calls allowed; smoke counts, 361st prototype/warmup refused; restart preserves cap.
            b_policy = {"page_caps": [], "call_caps": [
                {"stage": "B", "arm": "*", "request_id": "v4", "max": 360}]}
            b_identity = {"task": "R007", "stage": "B", "candidate": "R", "config": "synthetic-test"}
            fake = FakePipeline("take")
            g = BudgetGuard(base, "b-cap", "R007", b_identity, b_policy, clock=FakeClock())
            for i in range(359):
                t = g.reserve_page("B", "teacher", "synthetic_dev", "b-%04d" % i)
                c = g.reserve_call(t, "v4")
                g.complete_call(c)
                g.complete_page(t)
            t = g.reserve_page("B", "teacher", "synthetic_smoke", "b-smoke-360")
            c = g.reserve_call(t, "v4")
            g.complete_call(c)
            g.complete_page(t)
            checks.check(g.count_calls("B", "teacher", "v4") == 360, "smoke call counts in 360")
            checks.check(g.count_pages("B", "teacher", "synthetic_dev") == 359, "formal B pages counted")
            checks.check(g.count_pages("B", "teacher", "synthetic_smoke") == 1, "smoke B page counted")
            g.close()
            g = BudgetGuard(base, "b-cap", "R007", b_identity, b_policy, clock=FakeClock())
            for label, kind in (("b-361-prototype", "prototype"), ("b-361-warmup", "warmup")):
                t = g.reserve_page("B", "teacher", kind, label)
                checks.raises(BudgetExceededError, lambda: g.reserve_call(t, "v4"),
                              "361st B V4 call must be refused across " + kind)
                checks.check(g.count_calls("B", "teacher", "v4") == 360, "refused call not inserted")
                g.complete_page(t, "failed")
            checks.check(fake.v4_forwards == 0, "no fake model call before refusal")
            g.close()

            # D0: 1651 real page slots per arm; 1652nd refused; duplicate page refused.
            d0_policy = {"page_caps": [
                {"stage": "D0", "arm": "T", "input_kind": "real", "max": 1651},
                {"stage": "D0", "arm": "H", "input_kind": "real", "max": 1651}], "call_caps": []}
            d0_identity = {"task": "R007", "stage": "D0", "candidate": "R", "config": "synthetic-test"}
            # Warmup has an explicit per-arm cap; the fourth synthetic warmup page is refused.
            warm_policy = {"page_caps": [
                {"stage": "D0", "arm": "T", "input_kind": "synthetic_warmup", "max": 3}],
                "call_caps": []}
            g = BudgetGuard(base, "warmup-cap", "R007", d0_identity, warm_policy, clock=FakeClock())
            for i in range(3):
                t = g.reserve_page("D0", "T", "synthetic_warmup", "warm-%d" % i)
                g.complete_page(t)
            checks.check(g.count_pages("D0", "T", "synthetic_warmup") == 3, "three warmups allowed")
            checks.raises(BudgetExceededError,
                          lambda: g.reserve_page("D0", "T", "synthetic_warmup", "warm-4"),
                          "fourth warmup must be refused")
            g.close()

            fake = FakePipeline("take")
            g = BudgetGuard(base, "d0-real-slot", "R007", d0_identity, d0_policy, clock=FakeClock())
            for i in range(1651):
                t = g.reserve_page("D0", "T", "real", "d0-%05d" % i)
                g.complete_page(t)
            checks.check(g.count_pages("D0", "T", "real") == 1651, "1651 real T slots filled")
            checks.raises(BudgetExceededError,
                          lambda: g.reserve_page("D0", "T", "real", "d0-1652"),
                          "1652nd real page must be refused")
            checks.raises(DuplicatePageError,
                          lambda: g.reserve_page("D0", "T", "real", "d0-00000"),
                          "duplicate page must be refused")
            checks.check(fake.v4_forwards == 0, "no model call on page refusal")
            g.close()

            # T direct, H take and H fallback: student/V4 counts 0/1, 1/0, 1/1; reads separate.
            arm_policy = {"page_caps": [
                {"stage": "D0", "arm": "T", "input_kind": "real", "max": 1651},
                {"stage": "D0", "arm": "H", "input_kind": "real", "max": 1651}], "call_caps": []}
            g = BudgetGuard(base, "arms", "R007", d0_identity, arm_policy, clock=FakeClock())
            for page, mode, arm, decision in (("t-direct", "T_direct", "T", "take"),
                                              ("h-take", "H_take", "H", "take"),
                                              ("h-fallback", "H_fallback", "H", "defer")):
                fake = FakePipeline(decision)
                execute_page(g, {"stage": "D0", "arm": arm, "input_kind": "real",
                                 "page_id": page, "mode": mode}, fake)
                if mode == "T_direct":
                    checks.check((fake.student_calls, fake.v4_forwards) == (0, 1),
                                 "T direct must be student 0 / V4 1")
                elif mode == "H_take":
                    checks.check((fake.student_calls, fake.v4_forwards) == (1, 0),
                                 "H take must be student 1 / V4 0")
                else:
                    checks.check((fake.student_calls, fake.v4_forwards) == (1, 1),
                                 "H fallback must be student 1 / V4 1")
                checks.check(fake.reads == 1, "image read is separate from model calls")
            checks.check(g.count_calls("D0", "T", "v4") == 1, "T V4 ledger count")
            checks.check(g.count_calls("D0", "T", "student") == 0, "T student ledger count")
            checks.check(g.count_calls("D0", "H", "student") == 2, "H student ledger count")
            checks.check(g.count_calls("D0", "H", "v4") == 1, "H V4 ledger count")
            checks.check(g.count_pages("D0", "T", "real") == 1, "T page slot count")
            checks.check(g.count_pages("D0", "H", "real") == 2, "H page slot count")
            checks.check(g.count_pages("D0", None, "real") == 3, "total page slot count")
            fake = FakePipeline("take")
            checks.raises(DuplicatePageError,
                          lambda: execute_page(g, {"stage": "D0", "arm": "H", "input_kind": "real",
                                                   "page_id": "h-take", "mode": "H_take"}, fake),
                          "duplicate completed page must be refused")
            checks.check((fake.reads, fake.student_calls, fake.v4_forwards) == (0, 0, 0),
                         "duplicate page rejected before read/model")
            t = g.reserve_page("D0", "H", "real", "dup-call")
            c = g.reserve_call(t, "student")
            checks.raises(DuplicateCallError, lambda: g.reserve_call(t, "student"),
                          "duplicate request key must be refused")
            g.complete_call(c)
            g.complete_page(t)
            g.close()

            # Post-forward crop exception: forward happened once, call/page consumed, no retry.
            crop_identity = {"task": "R007", "stage": "D0", "candidate": "R", "config": "crop-error"}
            g = BudgetGuard(base, "crop-error", "R007", crop_identity, arm_policy, clock=FakeClock())
            fake = FakePipeline("defer", crop_error=True)
            checks.raises(RuntimeError,
                          lambda: execute_page(g, {"stage": "D0", "arm": "H", "input_kind": "real",
                                                   "page_id": "crop-page", "mode": "H_fallback"}, fake),
                          "post-forward crop failure must propagate")
            checks.check(fake.v4_forwards == 1 and fake.crop_calls == 1, "one forward then crop error")
            checks.check(g.count_calls("D0", "H", "v4") == 1, "failed call remains counted")
            checks.check(g.count_calls("D0", "H", "student") == 1, "pre-decision remains counted")
            checks.check(g.count_pages("D0", "H", "real") == 1, "failed page slot remains counted")
            rows = g.conn.execute("SELECT request_id, status FROM calls ORDER BY request_id").fetchall()
            checks.check(("v4", "failed") in rows and ("student", "completed") in rows,
                         "crop failure closes call as failed, student completed")
            page_status = g.conn.execute("SELECT status FROM page_slots").fetchone()[0]
            checks.check(page_status == "failed", "page marked failed, not refunded")
            checks.raises(DuplicatePageError,
                          lambda: g.reserve_page("D0", "H", "real", "crop-page"),
                          "failed page cannot be reissued")
            checks.check(g.count_calls("D0", "H", "v4") == 1, "no duplicate forward after crop error")
            g.close()

            # Single active-run lock held by a separate process.
            lock_identity = {"task": "R007", "stage": "D0", "candidate": "R", "config": "lock-test"}
            lock_policy = {"page_caps": [], "call_caps": []}
            ready, release = root / "ready", root / "release"
            proc = subprocess.Popen(_worker_command(worker, repo, "hold", base, "lock-run",
                                                    lock_identity, lock_policy, ready, release))
            checks.check(_wait_for(ready), "lock-holder became ready")
            checks.check(proc.poll() is None, "lock-holder still alive")
            checks.raises(RunLockedError,
                          lambda: BudgetGuard(base, "lock-run", "R007", lock_identity, lock_policy,
                                              clock=FakeClock()),
                          "second process cannot acquire active run lock")
            release.write_text("release", encoding="utf-8")
            proc.wait(timeout=20)
            checks.check(proc.returncode == 0, "lock-holder exited cleanly")
            g = BudgetGuard(base, "lock-run", "R007", lock_identity, lock_policy, clock=FakeClock())
            g.close()

            # Crash after reservation: unknown state persists, reopening refuses, no duplicate forward.
            crash_identity = {"task": "R007", "stage": "D0", "candidate": "R", "config": "crash-test"}
            g = BudgetGuard(base, "crash-run", "R007", crash_identity, d0_policy, clock=FakeClock())
            g.close()
            proc = subprocess.run(_worker_command(worker, repo, "crash", base, "crash-run",
                                                   crash_identity, d0_policy),
                                   capture_output=True, text=True, timeout=20)
            checks.check(proc.returncode == 23, "crash worker exited without closing")
            checks.raises(StateUnknownError,
                          lambda: BudgetGuard(base, "crash-run", "R007", crash_identity, d0_policy,
                                              clock=FakeClock()),
                          "unknown reserved state refuses continuation")
            checks.raises(StateUnknownError,
                          lambda: BudgetGuard(base, "crash-run", "R007", crash_identity, d0_policy,
                                              clock=FakeClock()),
                          "pending state still refuses, no silent reset")
            db = sqlite3.connect(str(base / "crash-run" / "ledger.sqlite3"))
            try:
                statuses = db.execute("SELECT status FROM page_slots").fetchall()
                call_statuses = db.execute("SELECT status FROM calls").fetchall()
            finally:
                db.close()
            checks.check(len(statuses) == 1 and statuses[0][0] == PENDING,
                         "crash page remains pending_review")
            checks.check(len(call_statuses) == 1 and call_statuses[0][0] == PENDING,
                         "crash call remains pending_review")
            checks.check((base / "crash-run" / "run.anchor.json").is_file(),
                         "anchor remains after crash; pending state was not reset")

            # Ledger loss and identity/policy mismatch refuse; no auto-create/reset.
            loss_identity = {"task": "R007", "stage": "D0", "candidate": "R", "config": "loss-test"}
            g = BudgetGuard(base, "loss-run", "R007", loss_identity, d0_policy, clock=FakeClock())
            t = g.reserve_page("D0", "T", "real", "loss-page")
            c = g.reserve_call(t, "v4")
            g.complete_call(c)
            g.complete_page(t)
            g.close()
            ledger = base / "loss-run" / "ledger.sqlite3"
            checks.check(ledger.is_file(), "ledger exists before loss")
            ledger.unlink()
            checks.raises(LedgerStateError,
                          lambda: BudgetGuard(base, "loss-run", "R007", loss_identity, d0_policy,
                                              clock=FakeClock()),
                          "lost initialized ledger refuses continuation")
            checks.check(not ledger.exists(), "lost ledger is not automatically recreated")
            checks.check((base / "loss-run" / "run.anchor.json").is_file(),
                         "anchor remains after ledger loss")
            ident_identity = {"task": "R007", "stage": "D0", "candidate": "R", "config": "ident-test"}
            g = BudgetGuard(base, "ident-run", "R007", ident_identity, d0_policy, clock=FakeClock())
            g.close()
            other_identity = dict(ident_identity, candidate="R+M")
            checks.raises(IdentityMismatchError,
                          lambda: BudgetGuard(base, "ident-run", "R007", other_identity, d0_policy,
                                              clock=FakeClock()),
                          "identity mismatch refuses continuation")
            other_policy = {"page_caps": [], "call_caps": []}
            checks.raises(IdentityMismatchError,
                          lambda: BudgetGuard(base, "ident-run", "R007", ident_identity, other_policy,
                                              clock=FakeClock()),
                          "policy mismatch refuses continuation")

            # Two processes race for the one remaining page slot; at most one succeeds.
            race_identity = {"task": "R007", "stage": "D0", "candidate": "R", "config": "race-test"}
            race_policy = {"page_caps": [
                {"stage": "D0", "arm": "T", "input_kind": "real", "max": 1}], "call_caps": []}
            g = BudgetGuard(base, "race-run", "R007", race_identity, race_policy, clock=FakeClock())
            g.close()
            marker = root / "race-marker.jsonl"
            cmds = [_worker_command(worker, repo, "race", base, "race-run", race_identity,
                                    race_policy, marker, "race-page") for _ in range(2)]
            procs = [subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                     for cmd in cmds]
            for proc in procs:
                proc.communicate(timeout=20)
            results = [json.loads(line) for line in marker.read_text(encoding="utf-8").splitlines()
                       if line.strip()]
            checks.check(len(results) == 2, "two workers reported")
            checks.check(sum(1 for r in results if r.get("ok")) == 1,
                         "exactly one process wins the last slot")
            checks.check(any(not r.get("ok") for r in results), "loser was refused")
            g = BudgetGuard(base, "race-run", "R007", race_identity, race_policy, clock=FakeClock())
            checks.check(g.count_pages("D0", "T", "real") == 1, "race leaves one page slot")
            checks.check(g.count_calls("D0", "T", "v4") == 1, "race leaves one V4 call")
            g.close()

            # Synthetic geometry: no silent drops, explicit failures, evidence gate.
            valid = normalize_ordered_geometry([
                {"category": "text_block", "polygon": [[0, 0], [10, 0], [10, 10], [0, 10]],
                 "order": 1, "needs_recognition": True},
                {"category": "figure", "box": [20, 20, 40, 40], "order": 0,
                 "needs_recognition": False, "ignored": True}], (100, 100))
            checks.check(len(valid) == 2, "legal no-recognition block is retained, not silently dropped")
            checks.check([b["order"] for b in valid] == [0, 1], "final geometry is explicitly ordered")
            checks.check(valid[0]["category"] == "figure" and valid[0]["needs_recognition"] is False,
                         "no-recognition obligation retained")
            checks.check(valid[0]["ignored"] is True, "ignored flag retained")
            transformed = normalize_ordered_geometry(
                [{"category": "text_block", "box": [0, 0, 10, 10], "order": 0}],
                (100, 100), transform=[1, 0, 5, 0, 1, 7])
            checks.check(transformed[0]["polygon"][0] == [5.0, 7.0], "valid affine transform applied")
            checks.raises(GeometryError,
                          lambda: normalize_ordered_geometry(
                              [{"category": "text_block", "box": [0, 0, 0, 10], "order": 0}],
                              (100, 100)), "degenerate box fails")
            checks.raises(GeometryError,
                          lambda: normalize_ordered_geometry(
                              [{"category": "text_block", "order": 0}], (100, 100)),
                          "missing geometry fails")
            checks.raises(GeometryError,
                          lambda: normalize_ordered_geometry(
                              [{"category": "unknown_class", "box": [0, 0, 10, 10], "order": 0}],
                              (100, 100)), "unknown class fails")
            checks.raises(GeometryError,
                          lambda: normalize_ordered_geometry(
                              [{"category": "text_block", "box": [0, 0, 10, 10], "order": 0}],
                              (100, 100), transform=[1, 0, 0, 2, 0, 0]),
                          "bad singular transform fails")
            checks.raises(GeometryError,
                          lambda: normalize_ordered_geometry(
                              [{"category": "text_block", "box": [95, 95, 110, 110], "order": 0}],
                              (100, 100)), "out-of-bounds geometry fails")
            checks.raises(GeometryError,
                          lambda: normalize_ordered_geometry(
                              [{"category": "text_block", "box": [0, 0, 10, 10]}], (100, 100)),
                          "missing order fails")
            checks.raises(GeometryError,
                          lambda: normalize_ordered_geometry(
                              [{"category": "text_block", "box": [0, 0, 10, 10], "order": 0}],
                              (100, 100), evidence_complete=False),
                          "incomplete evidence fails, promotion blocked")
            old_gate = root / "old-gate.json"
            old_gate.write_text(json.dumps({"status": "original-gate", "facts": {"C_final_safe": False},
                                            "C_final_safe": False}, sort_keys=True),
                                encoding="utf-8")
            gate_sha = hashlib.sha256(old_gate.read_bytes()).hexdigest()
            blocked_sources = preflight_future_entry(2, True)
            checks.check(blocked_sources["blocked"] and
                         "insufficient_independent_sources" in blocked_sources["reasons"],
                         "only 2 sources blocks future entry")
            checks.check(blocked_sources["model_calls"] == 0, "blocked source check makes zero calls")
            blocked_guard = preflight_future_entry(30, False)
            checks.check(blocked_guard["blocked"] and "budget_guard_unavailable" in blocked_guard["reasons"],
                         "unavailable budget guard blocks future entry")
            blocked_ev = preflight_future_entry(30, True, geometry_evidence_complete=False)
            checks.check(blocked_ev["blocked"] and "geometry_evidence_incomplete" in blocked_ev["reasons"],
                         "incomplete geometry evidence blocks promotion")
            ready_entry = preflight_future_entry(30, True)
            checks.check(ready_entry["ready"] and not ready_entry["reasons"],
                         "30 sources and ready guard reach preflight only")
            checks.check(hashlib.sha256(old_gate.read_bytes()).hexdigest() == gate_sha,
                         "old gate bytes unchanged")

        return {"status": "PASS", "assertions": checks.count,
                "coverage": "offline budget guard, lock, ledger, race/crash/restart, fake-clock "
                            "T/H counts, geometry preservation/failure, future-entry preflight; "
                            "no real backend, no network, no retroactive qualification"}
    except Exception as exc:
        return {"status": "FAIL", "assertions": checks.count, "error": repr(exc)}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--self-test", action="store_true",
                    help="run the offline-only synthetic budget/geometry scenarios")
    args = ap.parse_args()
    if not args.self_test:
        ap.error("only --self-test is supported; this entry has no real backend")
    result = run_offline_scenarios()
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0 if result.get("status") == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
