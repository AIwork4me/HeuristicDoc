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

Allowance is never derived from the ledger's own content alone (third-review hardening):
* ``init`` requires the inventory roots (``scan_roots``) and seals them into the ledger; the
  ledger is ``bound`` to exactly those roots.
* ``reserve`` refuses a ledger that was never ``reconciled`` (``unreconciled_ledger``), a legacy
  ledger without the binding (``ledger_unbound``) and a ledger that disagrees with the sealed
  run directories under its pinned roots (``ledger_out_of_sync``: more distinct attempts on disk
  than in the ledger — a lost-then-re-initialised or restored ledger).
* ``reconcile`` refuses roots other than the pinned ones (``scan_roots_mismatch``), so pointing it
  at an empty directory cannot "clean" a fresh ledger.
* Disk evidence is counted per distinct ``run_id`` + page + trial, so replay copies of a sealed
  run (same run_id) are not multiple attempts.
The committed seal (``scripts.r004.seal``) is the authority for R004 itself; this module only
makes the mechanism sound for any later round.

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
import uuid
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


def normalise_roots(scan_roots):
    """Resolved, sorted, de-duplicated inventory roots. An empty list is refused: a ledger cannot be
    created without declaring where prior spending would be found."""
    roots = []
    for r in scan_roots or ():
        p = str(Path(r).resolve())
        if p not in roots:
            roots.append(p)
    if not roots:
        raise Refused("init_requires_scan_roots", "a ledger must pin the inventory roots (scan_roots) at init")
    return sorted(roots)


def roots_digest(roots):
    return sha256_bytes(canonical(list(roots)))


def init(path, slots_file, scan_roots, r003_history=None):
    """Create and seal a fresh ledger from the frozen manifest, bound to the inventory roots.
    Refuses to touch an existing file; refuses to create an unbound one."""
    spec, digest = load_slots(slots_file)
    roots = normalise_roots(scan_roots)
    conn = _connect(path, create=True)
    try:
        _tables(conn)                      # executescript commits, so it must run outside the transaction
        conn.execute("BEGIN IMMEDIATE")
        conn.executemany("INSERT INTO slots(ord, slot_key, category, source, variant, role, image_sha256) VALUES(?,?,?,?,?,?,?)",
                         [(i, s["slot_key"], s["category"], s["source"], s["variant"], s["role"], s["image_sha256"])
                          for i, s in enumerate(spec["slots"])])
        meta = {"schema": SCHEMA, "slots_sha256": digest, "slots_json": slot_projection(spec),
                "created_ns": str(time.time_ns()), "r003_history": canonical(r003_history or {}).decode(),
                "prior_unknown": "0", "sealed": "1", "ledger_id": uuid.uuid4().hex,
                "scan_roots_json": canonical(roots).decode(), "scan_roots_sha256": roots_digest(roots)}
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


def scan_prior(scan_roots, exclude_dir=None):
    """Look for R004 real-model page attempts that predate the ledger.

    Returns (rows, unknown). ``rows`` are distinct page-level attempts found in run directories
    (pages.jsonl rows of R004-tagged runs), distinct by (run_id, page, trial) so that replay
    copies of one sealed run count once. ``unknown`` lists tagged runs of which no copy carries a
    readable pages.jsonl (a run whose spending therefore cannot be read off disk).
    ``exclude_dir`` is the run directory currently being written (its attempts are the ledger's
    own open reservations and its pages.jsonl does not exist yet).
    """
    exclude = Path(exclude_dir).resolve() if exclude_dir else None
    per_run, unknown_dirs = {}, {}
    for root in scan_roots or ():
        root = Path(root)
        if not root.is_dir():
            continue
        for run_json in sorted(root.rglob("run.json")):
            run_dir = run_json.parent
            if exclude is not None and run_dir.resolve() == exclude:
                continue
            try:
                run = json.loads(run_json.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                unknown_dirs[f"{run_dir.name}/run.json unreadable ({type(exc).__name__})"] = None
                continue
            if run.get("schema") not in R004_RUN_MARKERS:
                continue
            src = str(run.get("source", ""))
            if "r004" not in src and "dev" not in src:
                continue
            pages = run_dir / "pages.jsonl"
            if not pages.is_file():
                unknown_dirs[str(run.get("run_id") or run_dir.name)] = None
                continue
            try:
                for line in pages.read_text(encoding="utf8").splitlines():
                    if line.strip():
                        row = json.loads(line)
                        key = (str(run.get("run_id")), row.get("page"), row.get("trial"))
                        per_run.setdefault(key, {"run": run_dir.name, "run_id": run.get("run_id"),
                                                 "page": row.get("page"), "trial": row.get("trial"),
                                                 "image_sha256": row.get("image_sha256"), "error": row.get("error")})
            except (OSError, ValueError) as exc:
                unknown_dirs[f"{run_dir.name}: pages.jsonl unreadable ({type(exc).__name__})"] = None
    rows = [per_run[k] for k in sorted(per_run, key=lambda k: (k[0] or "", str(k[1]), str(k[2])))]
    unknown = sorted(unknown_dirs)
    return rows, unknown


def reconcile(path, scan_roots):
    """Import attempts found outside the ledger as consumed prior spending; record unknown spending.
    The roots must be the ones pinned at init (``scan_roots_mismatch`` otherwise)."""
    spec_digest = None
    conn = open_ledger(path)  # raises on prior_unknown already set
    try:
        meta = dict(conn.execute("SELECT key, value FROM meta"))
        pinned = meta.get("scan_roots_sha256")
        roots = normalise_roots(scan_roots)
        if not pinned:
            raise Refused("ledger_unbound", "legacy ledger without pinned inventory roots; cannot reconcile")
        if roots_digest(roots) != pinned:
            raise Refused("scan_roots_mismatch", "the scan roots differ from the ones pinned at init")
        rows, unknown = scan_prior(roots)
        conn.execute("BEGIN IMMEDIATE")
        imported = 0
        for r in rows:
            key = f"prior:{r['run_id']}:{r['page']}:t{r['trial']}"
            cur = conn.execute("INSERT OR IGNORE INTO attempts(token, slot_key, origin, state, image_sha256, run_id, started_ns, note) "
                               "VALUES(?,?,?,?,?,?,?,?)",
                               (key, _slot_for_digest(conn, r.get("image_sha256")), "prior_scan",
                                "ok" if r.get("error") in (None, "") else "failed", r.get("image_sha256") or "",
                                r.get("run_id"), 0, f"imported from {r['run']}"))
            imported += cur.rowcount if cur.rowcount and cur.rowcount > 0 else 0
        if unknown:
            conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('prior_unknown', '1')")
            conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('prior_unknown_reasons', ?)", (canonical(unknown).decode(),))
        if not unknown:
            # a clean scan never clears an earlier 'unknown': only a human may re-enable after unknown spending
            if conn.execute("SELECT COUNT(*) FROM meta WHERE key='prior_unknown' AND value='1'").fetchone()[0] == 0:
                conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('prior_unknown', '0')")
        conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('reconciled_ns', ?)", (str(time.time_ns()),))
        conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('scan_roots_count', ?)", (str(len(roots)),))
        conn.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('last_reconcile_found', ?)", (str(len(rows)),))
        conn.execute("COMMIT")
        meta = dict(conn.execute("SELECT key, value FROM meta"))
        spec_digest = meta.get("slots_sha256")
    except Exception:
        try:
            conn.execute("ROLLBACK")
        except sqlite3.OperationalError:
            pass                                   # refused before BEGIN: nothing to roll back
        raise
    finally:
        conn.close()
    return {"found": len(rows), "imported": imported, "unknown": unknown, "slots_sha256": spec_digest}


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


def in_sync(conn, exclude_dir=None):
    """Compare the ledger with the sealed run directories under its pinned roots.
    Returns None for a legacy (unbound) ledger, else {on_disk, in_ledger, unknown, ok}. ``ok`` is
    False when some tagged run cannot be read or when the disk holds MORE distinct attempts than
    the ledger (a ledger that lost track of spending); the disk holding fewer is normal while a
    run is still being written."""
    meta = dict(conn.execute("SELECT key, value FROM meta"))
    roots_json = meta.get("scan_roots_json")
    if not roots_json:
        return None
    rows, unknown = scan_prior(json.loads(roots_json), exclude_dir)
    on_disk, in_ledger = len(rows), _count_dev(conn)
    return {"on_disk": on_disk, "in_ledger": in_ledger, "unknown": unknown,
            "ok": not unknown and on_disk <= in_ledger}


def reserve(conn, slot_key, image_path, commit, out_dir="", origin="r004"):
    """Reserve one page attempt. Commits BEFORE returning; the caller then invokes the model.

    Every check below writes a refusal row (count only) and raises; nothing is reserved.
    Checks run inside one IMMEDIATE transaction in a fixed order: unknown spending, reconciled,
    bound, slot existence, role, duplicate, pixel drift, on-disk evidence, cumulative limit.
    """
    if origin != "r004":
        raise Refused("forbidden_origin", origin)
    conn.execute("BEGIN IMMEDIATE")
    try:
        meta = dict(conn.execute("SELECT key, value FROM meta"))
        if meta.get("prior_unknown") == "1":
            raise Refused("unknown_spending", "prior attempts unknown; new real-model calls disabled")
        if not meta.get("reconciled_ns"):
            raise Refused("unreconciled_ledger", "the ledger was never reconciled with the run directories; inventory first (reconcile), then spend")
        if not meta.get("scan_roots_json"):
            raise Refused("ledger_unbound", "legacy ledger without pinned inventory roots; it cannot be checked against the sealed runs")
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
        sync = in_sync(conn, exclude_dir=out_dir or None)
        if sync and not sync["ok"]:
            if sync["unknown"]:
                raise Refused("evidence_unreadable", f"tagged runs without readable pages.jsonl under the pinned roots: {sync['unknown'][:3]}")
            raise Refused("ledger_out_of_sync", f"{sync['on_disk']} distinct sealed attempts on disk but {sync['in_ledger']} in the ledger")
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
    """Counts for the report: budget used / remaining / refused / anomalies. Read-only."""
    meta = dict(conn.execute("SELECT key, value FROM meta"))
    rows = conn.execute("SELECT origin, state, slot_key FROM attempts").fetchall()
    prior = sum(1 for r in rows if r[0] == "prior_scan")
    new = sum(1 for r in rows if r[0] == "r004")
    reserved = [r[2] for r in rows if r[0] == "r004" and r[1] == "reserved"]
    refusals = dict(conn.execute("SELECT kind, COUNT(*) FROM refusals GROUP BY kind").fetchall())
    runner = conn.execute("SELECT pid FROM runner WHERE slot=1").fetchone()
    sync = in_sync(conn)
    return {
        "limit_dev_attempts": LIMIT_DEV, "prior_dev_attempts": prior, "new_dev_attempts": new,
        "official_attempts": 0, "reserve_attempts": 0, "extra_warmup_attempts": 0, "smoke_attempts": 0,
        "failed": sum(1 for r in rows if r[1] == "failed"),
        "reserved_unsettled": reserved, "refused": refusals,
        "remaining": max(0, LIMIT_DEV - prior - new),
        "anomalies": {"prior_unknown": meta.get("prior_unknown") == "1",
                      "stale_runner_locks": refusals.get("stale_runner_lock", 0),
                      "runner_active": bool(runner)},
        "protection": {"reconciled": bool(meta.get("reconciled_ns")), "bound": bool(meta.get("scan_roots_json")),
                       "ledger_id": meta.get("ledger_id"), "scan_roots_count": int(meta.get("scan_roots_count") or 0) or None,
                       "in_sync": sync},
        "slots_sha256": meta.get("slots_sha256"), "r003_history": json.loads(meta.get("r003_history") or "{}"),
    }


# ----------------------------------------------------------------------------------------------
# CLI
# ----------------------------------------------------------------------------------------------

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ledger", required=False, default=None, help=f"ledger path (default: env {ENV})")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("init", help="create and seal a fresh ledger from the frozen slots manifest, bound to the inventory roots")
    p.add_argument("--slots", type=Path, required=True)
    p.add_argument("--scan-root", type=Path, action="append", default=[], required=True,
                   help="inventory root searched for prior R004 attempts (repeatable; pinned into the ledger)")
    p.add_argument("--r003-history", type=Path, help="R003 results.json whose failure_budget is recorded for disclosure")
    p = sub.add_parser("reconcile", help="import prior R004 attempts found under the pinned scan roots; record unknown spending")
    p.add_argument("--scan-root", type=Path, action="append", default=[])
    p.add_argument("--check", action="store_true", help="read-only: compare the ledger with the sealed runs, change nothing")
    sub.add_parser("status", help="print budget counts")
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
        digest = init(path, a.slots, a.scan_root, hist)
        print(json.dumps({"initialised": True, "slots_sha256": digest, "ledger_basename": Path(path).name,
                          "scan_roots": len(a.scan_root)}))
        return 0
    if a.cmd == "reconcile":
        if a.check:
            conn = open_ledger(path)
            try:
                print(json.dumps({"in_sync": in_sync(conn)}, ensure_ascii=False))
            finally:
                conn.close()
            return 0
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
