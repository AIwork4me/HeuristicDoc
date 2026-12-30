"""R004 · cumulative page-attempt budget ledger (SQLite; cross-process, cross-branch, cross-worktree).

One authoritative ledger lives in a persistent location shared by every checkout of the controlled
experiment root and outside every Git worktree, output directory and run round. The path is bound
only through the environment (``HD_LEDGER``) or an explicit ``--ledger``; nothing here knows a
machine path.

Rules (task/R004/TASK.md §2.2):
* A page attempt is reserved and durably written BEFORE the model entry point is called.
* An attempt is never refunded: exception, interrupt, timeout, blank output or disk failure all
  stay consumed. A reservation whose runner died stays ``reserved`` and keeps counting.
* Only the 12 pre-locked development pages (6 categories × {original, left +10 % white}) may be
  reserved. Smoke, reserve, official, warm-up and re-run pages are refused.
* Rebuilding the ledger, renaming it, moving it, switching branch, directory or seed, re-running a
  failure or adding warm-up images cannot create new allowance.
* Prior spending that cannot be reconciled disables every new real-model call.
* The ledger counts R004 attempts only. The R003 history (25 official failure-page attempts, 20
  over the then-authorised 5) is recorded for disclosure and never mixed into the R004 budget.

Concurrency: every reservation runs inside ``BEGIN IMMEDIATE`` (SQLite's writer lock), so two
processes racing for the last slot serialise and exactly one wins. A single runner lock keeps two
runners from reserving at the same time; a lock left by a dead process is reported as an anomaly,
never silently reused.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
import sys
import time
from pathlib import Path

SCHEMA = "hd.r004.ledger.v1"
SLOTS_SCHEMA = "hd.r004.slots.v1"
LIMIT_DEV = 12
DEV_ROLE = "dev_check"
FORBIDDEN_ROLES = ("smoke", "reserve", "official", "warmup", "extra", "unknown")
STATES = ("reserved", "ok", "failed")
ENV = "HD_LEDGER"


class Refused(RuntimeError):
    """A reservation was rejected. ``kind`` is the stable reason code; nothing was written."""

    def __init__(self, kind, detail=""):
        super().__init__(f"{kind}: {detail}" if detail else kind)
        self.kind = kind
        self.detail = detail


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def canonical(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf8")


# ----------------------------------------------------------------------------------------------
# slots manifest
# ----------------------------------------------------------------------------------------------

def load_slots(path):
    """Read and structurally validate the frozen slots manifest. Returns (spec, sha256_of_file)."""
    raw = Path(path).read_bytes()
    spec = json.loads(raw.decode("utf8"))
    if spec.get("schema") != SLOTS_SCHEMA:
        raise Refused("tampered_manifest", "slots schema")
    if spec.get("limit_dev_attempts") != LIMIT_DEV:
        raise Refused("tampered_manifest", "dev limit")
    slots = spec.get("slots")
    if not isinstance(slots, list) or len(slots) != LIMIT_DEV:
        raise Refused("tampered_manifest", f"expected {LIMIT_DEV} slots, got {len(slots) if isinstance(slots, list) else type(slots).__name__}")
    keys, pairs = set(), set()
    for s in slots:
        for k in ("slot_key", "category", "source", "variant", "role", "image_sha256"):
            if k not in s:
                raise Refused("tampered_manifest", f"slot missing {k}")
        if s["role"] != DEV_ROLE:
            raise Refused("tampered_manifest", f"slot {s['slot_key']} role {s['role']}")
        if s["slot_key"] in keys:
            raise Refused("tampered_manifest", f"duplicate slot {s['slot_key']}")
        if not (isinstance(s["image_sha256"], str) and len(s["image_sha256"]) == 64):
            raise Refused("tampered_manifest", f"bad digest {s['slot_key']}")
        keys.add(s["slot_key"])
        pairs.add((s["category"], s["source"], s["variant"]))
    variants = {p[2] for p in pairs}
    if variants != {"orig", "pad_left_10pct"} or len(pairs) != LIMIT_DEV:
        raise Refused("tampered_manifest", "slots must be 6 categories × {orig, pad_left_10pct} of one source")
    if len({p[0] for p in pairs}) != 6 or len({p[1] for p in pairs}) != 1:
        raise Refused("tampered_manifest", "slots must cover 6 categories of a single source")
    return spec, sha256_bytes(raw)


# ----------------------------------------------------------------------------------------------
# open / init
# ----------------------------------------------------------------------------------------------

def _connect(path, create):
    path = Path(path)
    if not create and not path.is_file():
        raise Refused("ledger_missing", "ledger not found; an initialised ledger that was lost disables new calls")
    if create and path.exists():
        raise Refused("ledger_exists", "never rebuild a ledger over an existing one")
    if create:
        path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=30.0, isolation_level=None)
    conn.execute("PRAGMA journal_mode=DELETE")
    conn.execute("PRAGMA synchronous=FULL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def _tables(conn):
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS slots(
            ord INTEGER PRIMARY KEY, slot_key TEXT NOT NULL UNIQUE, category TEXT NOT NULL,
            source TEXT NOT NULL, variant TEXT NOT NULL, role TEXT NOT NULL, image_sha256 TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS attempts(
            token TEXT PRIMARY KEY, slot_key TEXT NOT NULL,
            origin TEXT NOT NULL, state TEXT NOT NULL, image_sha256 TEXT NOT NULL,
            run_id TEXT, commit_sha TEXT, out_dir TEXT, started_ns INTEGER NOT NULL,
            finished_ns INTEGER, note TEXT);
        CREATE INDEX IF NOT EXISTS attempts_slot ON attempts(slot_key);
        CREATE TABLE IF NOT EXISTS refusals(
            id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, detail TEXT, ns INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS runner(
            slot INTEGER PRIMARY KEY CHECK(slot=1), pid INTEGER NOT NULL, ns INTEGER NOT NULL);
    """)


def slot_projection(spec):
    """The canonical form that is sealed and later rebuilt from the slot table: only the six
    columns the table holds, so a manifest carrying extra descriptive fields still verifies."""
    return canonical({"schema": SLOTS_SCHEMA, "limit_dev_attempts": LIMIT_DEV,
                      "slots": [{k: s[k] for k in ("slot_key", "category", "source", "variant", "role", "image_sha256")}
                                for s in spec["slots"]]}).decode()


def init(path, slots_file, r003_history=None):
    """Create and seal a fresh ledger from the frozen manifest. Refuses to touch an existing file."""
    spec, digest = load_slots(slots_file)
    conn = _connect(path, create=True)
    try:
        _tables(conn)                      # executescript commits, so it must run outside the transaction
        conn.execute("BEGIN IMMEDIATE")
        conn.executemany("INSERT INTO slots(ord, slot_key, category, source, variant, role, image_sha256) VALUES(?,?,?,?,?,?,?)",
                         [(i, s["slot_key"], s["category"], s["source"], s["variant"], s["role"], s["image_sha256"])
                          for i, s in enumerate(spec["slots"])])
        meta = {"schema": SCHEMA, "slots_sha256": digest, "slots_json": slot_projection(spec),
                "created_ns": time.time_ns(), "r003_history": canonical(r003_history or {}).decode(),
                "prior_unknown": "0", "sealed": "1"}
        conn.executemany("INSERT INTO meta(key, value) VALUES(?,?)", sorted(meta.items()))
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()
    return digest


def open_ledger(path):
    """Open an existing ledger and verify its integrity. Any doubt raises Refused."""
    conn = _connect(path, create=False)
    try:
        _tables(conn)
        meta = dict(conn.execute("SELECT key, value FROM meta").fetchall())
    except sqlite3.DatabaseError as exc:
        conn.close()
        raise Refused("ledger_corrupt", f"{type(exc).__name__}") from exc
    try:
        if meta.get("schema") != SCHEMA or meta.get("sealed") != "1":
            raise Refused("ledger_corrupt", "schema or seal")
        slots = conn.execute("SELECT ord, slot_key, category, source, variant, role, image_sha256 FROM slots ORDER BY ord").fetchall()
        rebuilt = [{"slot_key": s[1], "category": s[2], "source": s[3], "variant": s[4], "role": s[5], "image_sha256": s[6]}
                   for s in slots]
        if canonical({"schema": SLOTS_SCHEMA, "limit_dev_attempts": LIMIT_DEV, "slots": rebuilt}).decode() != meta.get("slots_json"):
            raise Refused("ledger_tampered", "slot table differs from the sealed manifest")
        if len(slots) != LIMIT_DEV:
            raise Refused("ledger_corrupt", f"{len(slots)} slots")
        bad = conn.execute("SELECT COUNT(*) FROM attempts WHERE slot_key NOT IN (SELECT slot_key FROM slots) "
                           "AND NOT (slot_key='__unmapped__' AND origin='prior_scan')").fetchone()[0]
        if bad:
            raise Refused("ledger_tampered", f"{bad} attempts outside the locked slots")
        states = {r[0] for r in conn.execute("SELECT DISTINCT state FROM attempts")}
        if not states <= set(STATES):
            raise Refused("ledger_corrupt", f"unknown attempt states {sorted(states)}")
        if meta.get("prior_unknown") == "1":
            raise Refused("unknown_spending", "prior attempts could not be reconciled; new calls disabled")
    except sqlite3.DatabaseError as exc:
        conn.close()
        raise Refused("ledger_corrupt", f"{type(exc).__name__}") from exc
    except Refused:
        conn.close()
        raise
    return conn


# ----------------------------------------------------------------------------------------------
# reconcile prior spending
# ----------------------------------------------------------------------------------------------

R004_RUN_MARKERS = ("hd.r004.capture.v1", "hd.trace.run.v1")


def scan_prior(scan_roots):
    """Look for R004 real-model page attempts that predate the ledger.

    Returns (rows, unknown). ``rows`` are page-level attempts found in run directories
    (pages.jsonl rows of R004-tagged runs); ``unknown`` is a list of reasons why the scan could
    not be trusted (a tagged run whose pages.jsonl is missing or unreadable).
    """
    rows, unknown = [], []
    for root in scan_roots or ():
        root = Path(root)
        if not root.is_dir():
            continue
        for run_json in root.rglob("run.json"):
            try:
                run = json.loads(run_json.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                unknown.append(f"{run_json.parent.name}/run.json unreadable ({type(exc).__name__})")
                continue
            if run.get("schema") not in R004_RUN_MARKERS:
                continue
            src = str(run.get("source", ""))
            if "r004" not in src and "dev" not in src:
                continue
            pages = run_json.parent / "pages.jsonl"
            if not pages.is_file():
                unknown.append(f"{run_json.parent.name}: tagged run without pages.jsonl")
                continue
            try:
                for line in pages.read_text(encoding="utf8").splitlines():
                    if line.strip():
                        row = json.loads(line)
                        rows.append({"run": run_json.parent.name, "run_id": run.get("run_id"),
                                     "page": row.get("page"), "trial": row.get("trial"),
                                     "image_sha256": row.get("image_sha256"), "error": row.get("error")})
            except (OSError, ValueError) as exc:
                unknown.append(f"{run_json.parent.name}: pages.jsonl unreadable ({type(exc).__name__})")
    return rows, unknown


def reconcile(path, scan_roots):
    """Import attempts found outside the ledger as consumed prior spending; record unknown spending."""
    spec_digest = None
    conn = open_ledger(path)  # raises on prior_unknown already set
    try:
        rows, unknown = scan_prior(scan_roots)
        conn.execute("BEGIN IMMEDIATE")
        for r in rows:
            key = f"prior:{r['run_id']}:{r['page']}:t{r['trial']}"
            conn.execute("INSERT OR IGNORE INTO attempts(token, slot_key, origin, state, image_sha256, run_id, started_ns, note) "
                         "VALUES(?,?,?,?,?,?,?,?)",
                         (key, _slot_for_digest(conn, r.get("image_sha256")), "prior_scan",
                          "ok" if r.get("error") in (None, "") else "failed", r.get("image_sha256") or "",
                          r.get("run_id"), 0, f"imported from {r['run']}"))
        if unknown:
            conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('prior_unknown', '1')")
            conn.execute("INSERT INTO meta(key, value) VALUES('prior_unknown_reasons', ?)", (canonical(unknown).decode(),))
        else:
            existing = conn.execute("SELECT COUNT(*) FROM meta WHERE key='prior_unknown'").fetchone()[0]
            if not existing:
                conn.execute("INSERT INTO meta(key, value) VALUES('prior_unknown', '0')")
        conn.execute("INSERT INTO meta(key, value) VALUES('reconciled_ns', ?)", (str(time.time_ns()),))
        conn.execute("INSERT INTO meta(key, value) VALUES('scan_roots_count', ?)", (str(len(list(scan_roots or []))),))
        conn.execute("COMMIT")
        meta = dict(conn.execute("SELECT key, value FROM meta"))
        spec_digest = meta.get("slots_sha256")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()
    return {"imported": len(rows), "unknown": unknown, "slots_sha256": spec_digest}


def _slot_for_digest(conn, digest):
    row = conn.execute("SELECT slot_key FROM slots WHERE image_sha256=?", (digest,)).fetchone() if digest else None
    return row[0] if row else "__unmapped__"


# ----------------------------------------------------------------------------------------------
# runner lock
# ----------------------------------------------------------------------------------------------

def _pid_alive(pid):
    if sys.platform == "win32":
        import ctypes
        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x1000, False, pid)
        if not h:
            return False
        try:
            code = ctypes.c_ulong()
            return k.GetExitCodeProcess(h, ctypes.byref(code)) and code.value == 259
        finally:
            k.CloseHandle(h)
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def acquire_runner(conn, pid=None):
    pid = pid or os.getpid()
    conn.execute("BEGIN IMMEDIATE")
    row = conn.execute("SELECT pid, ns FROM runner WHERE slot=1").fetchone()
    if row:
        if _pid_alive(row[0]):
            conn.execute("ROLLBACK")
            raise Refused("runner_busy", f"runner pid category already reserving (held {time.time_ns() - row[1]} ns)")
        conn.execute("INSERT INTO refusals(kind, detail, ns) VALUES(?,?,?)",
                     ("stale_runner_lock", f"dead runner pid category left a lock", time.time_ns()))
        conn.execute("DELETE FROM runner WHERE slot=1")
    conn.execute("INSERT INTO runner(slot, pid, ns) VALUES(1, ?, ?)", (pid, time.time_ns()))
    conn.execute("COMMIT")


def release_runner(conn, pid=None):
    pid = pid or os.getpid()
    conn.execute("BEGIN IMMEDIATE")
    conn.execute("DELETE FROM runner WHERE slot=1 AND pid=?", (pid,))
    conn.execute("COMMIT")


# ----------------------------------------------------------------------------------------------
# reserve / settle / status
# ----------------------------------------------------------------------------------------------

def _count_dev(conn):
    """Every R004 page attempt regardless of origin, state or slot mapping: the cumulative figure.
    A prior attempt whose image is not one of the locked slots still consumed a real-model call."""
    return conn.execute("SELECT COUNT(*) FROM attempts WHERE origin IN ('prior_scan','r004')").fetchone()[0]


def reserve(conn, slot_key, image_path, commit, out_dir="", origin="r004"):
    """Reserve one page attempt. Commits BEFORE returning; the caller then invokes the model.

    Every check below writes a refusal row (count only) and raises; nothing is reserved.
    Checks run inside one IMMEDIATE transaction in a fixed order: unknown spending, slot
    existence, role, duplicate, pixel drift, cumulative limit.
    """
    if origin != "r004":
        raise Refused("forbidden_origin", origin)
    conn.execute("BEGIN IMMEDIATE")
    try:
        meta = dict(conn.execute("SELECT key, value FROM meta"))
        if meta.get("prior_unknown") == "1":
            raise Refused("unknown_spending", "prior attempts unknown; new real-model calls disabled")
        slot = conn.execute("SELECT category, source, variant, role, image_sha256 FROM slots WHERE slot_key=?", (slot_key,)).fetchone()
        if not slot:
            raise Refused("unknown_slot", slot_key)
        if slot[3] != DEV_ROLE:
            raise Refused("forbidden_role", f"{slot_key} is {slot[3]}")
        used = conn.execute("SELECT state FROM attempts WHERE slot_key=?", (slot_key,)).fetchone()
        if used:
            raise Refused("duplicate", f"{slot_key} already {used[0]}")
        path = Path(image_path)
        if not path.is_file():
            raise Refused("image_missing", slot_key)
        digest = sha256_file(path)
        if slot[4] != digest:
            raise Refused("content_drift", f"{slot_key} pixels differ from the locked digest")
        total = _count_dev(conn)
        if total >= LIMIT_DEV:
            raise Refused("exhausted", f"{total} of {LIMIT_DEV} dev attempts used")
        token = f"{slot_key}@{time.time_ns()}"
        conn.execute("INSERT INTO attempts(token, slot_key, origin, state, image_sha256, commit_sha, out_dir, started_ns) "
                     "VALUES(?,?,?,?,?,?,?,?)", (token, slot_key, origin, "reserved", digest, commit, str(out_dir), time.time_ns()))
        conn.execute("COMMIT")
        return token
    except Refused as exc:
        conn.execute("ROLLBACK")
        conn.execute("INSERT INTO refusals(kind, detail, ns) VALUES(?,?,?)", (exc.kind, exc.detail[:160], time.time_ns()))
        raise
    except Exception:
        conn.execute("ROLLBACK")
        raise


def settle(conn, token, state, run_id=None, note=None):
    """Close a reservation. ``state`` is 'ok' or 'failed'; both consume the slot."""
    if state not in ("ok", "failed"):
        raise ValueError("state must be ok or failed")
    conn.execute("BEGIN IMMEDIATE")
    try:
        row = conn.execute("SELECT state FROM attempts WHERE token=?", (token,)).fetchone()
        if not row or row[0] != "reserved":
            conn.execute("ROLLBACK")
            raise Refused("not_reserved", token)
        conn.execute("UPDATE attempts SET state=?, run_id=?, finished_ns=?, note=? WHERE token=?",
                     (state, run_id, time.time_ns(), (note or "")[:300], token))
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise


def status(conn):
    """Counts for the report: budget used / remaining / refused / anomalies."""
    meta = dict(conn.execute("SELECT key, value FROM meta"))
    rows = conn.execute("SELECT origin, state, slot_key FROM attempts").fetchall()
    prior = sum(1 for r in rows if r[0] == "prior_scan")
    new = sum(1 for r in rows if r[0] == "r004")
    reserved = [r[2] for r in rows if r[0] == "r004" and r[1] == "reserved"]
    refusals = dict(conn.execute("SELECT kind, COUNT(*) FROM refusals GROUP BY kind").fetchall())
    runner = conn.execute("SELECT pid FROM runner WHERE slot=1").fetchone()
    return {
        "limit_dev_attempts": LIMIT_DEV, "prior_dev_attempts": prior, "new_dev_attempts": new,
        "official_attempts": 0, "reserve_attempts": 0, "extra_warmup_attempts": 0, "smoke_attempts": 0,
        "failed": sum(1 for r in rows if r[1] == "failed"),
        "reserved_unsettled": reserved, "refused": refusals,
        "remaining": max(0, LIMIT_DEV - prior - new),
        "anomalies": {"prior_unknown": meta.get("prior_unknown") == "1",
                      "stale_runner_locks": refusals.get("stale_runner_lock", 0),
                      "runner_active": bool(runner)},
        "slots_sha256": meta.get("slots_sha256"), "r003_history": json.loads(meta.get("r003_history") or "{}"),
    }


# ----------------------------------------------------------------------------------------------
# CLI
# ----------------------------------------------------------------------------------------------

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ledger", required=False, default=None, help=f"ledger path (default: env {ENV})")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("init", help="create and seal a fresh ledger from the frozen slots manifest")
    p.add_argument("--slots", type=Path, required=True)
    p.add_argument("--r003-history", type=Path, help="R003 results.json whose failure_budget is recorded for disclosure")
    p = sub.add_parser("reconcile", help="import prior R004 attempts found under the scan roots; record unknown spending")
    p.add_argument("--scan-root", type=Path, action="append", default=[])
    p = sub.add_parser("status", help="print budget counts")
    a = ap.parse_args(argv)
    path = a.ledger or os.environ.get(ENV)
    if not path:
        raise SystemExit(f"Refused: bind the ledger through ${ENV} or --ledger")
    if a.cmd == "init":
        hist = None
        if a.r003_history and a.r003_history.is_file():
            data = json.loads(a.r003_history.read_text(encoding="utf-8"))
            hist = {"source": "reports/r003/results.json#failure_budget", "failure_budget": data.get("failure_budget"),
                    "official_page_attempts": 25, "over_authorisation": 20}
        digest = init(path, a.slots, hist)
        print(json.dumps({"initialised": True, "slots_sha256": digest, "ledger_basename": Path(path).name}))
        return 0
    if a.cmd == "reconcile":
        out = reconcile(path, a.scan_root)
        print(json.dumps(out, ensure_ascii=False))
        return 0
    conn = open_ledger(path)
    try:
        print(json.dumps(status(conn), ensure_ascii=False, indent=1))
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
