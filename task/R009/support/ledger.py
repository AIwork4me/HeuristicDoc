"""SQLite pre-charge primitive, on one local controller. No model or network.
Bind the immutable identity digest to plan + base + entry + run, not a per-variant SHA.
Calls remain responsible for gates, per-stage ACLs, backend isolation and receipts.
"""
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
import re
import sqlite3

LIMITS={"probe":256,"synthetic":5160,"whole":4887,"equal":19548,"regional":44116,
        "score_smoke":3,"score_T":2,"score_RM":2,
        "page_T":68,"page_RM":68,"v4_T":68,"v4_RM":68,
        "teacher_T":4096,"teacher_RM":4096,"live_small":8192}
def need(x):
    if not x: raise ValueError("R009 ledger refused operation")
def digest(x):
    return type(x) is str and re.fullmatch("[0-9a-f]{64}",x)
def now():
    return datetime.now(timezone.utc).isoformat()
@contextmanager
def tx(path):
    p=Path(path)
    need(p.is_file() and not p.is_symlink())
    conn=sqlite3.connect(p.resolve().as_uri()+"?mode=rw",uri=True,timeout=30,isolation_level=None)
    try:
        conn.execute("PRAGMA synchronous=FULL")
        conn.execute("BEGIN IMMEDIATE")
        yield conn
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()
def initialize(path,identity,mode):
    need(mode=="PILOT" and digest(identity))
    with Path(path).open("xb"): pass
    with tx(path) as db:
        db.execute("CREATE TABLE header (identity TEXT PRIMARY KEY)")
        db.execute("INSERT INTO header VALUES (?)",(identity,))
        db.execute("CREATE TABLE calls (kind TEXT, slot TEXT, units INTEGER, bound TEXT, start TEXT, result TEXT, stop TEXT, receipt TEXT, PRIMARY KEY(kind,slot))")
def check(db,identity):
    need(digest(identity) and db.execute("SELECT identity FROM header").fetchall()==[(identity,)])
def reserve(path,identity,charges,binding):
    """charges is [(kind, sha256(canonical slot), units), ...]. Charge related keys together.
    Typically use a separate 1-unit key per input, all in a single transaction for a batch.
    Return only after commit. A crash, failure or retry never refunds the original charge.
    """
    need(type(charges) in (tuple,list) and charges and digest(binding))
    with tx(path) as db:
        check(db,identity)
        for k,s,n in charges:
            need(k in LIMITS and digest(s) and type(n) is int and n>0)
            if k not in ("probe","synthetic","whole","equal","regional","live_small"):
                need(n==1)
            used=db.execute("SELECT COALESCE(SUM(units),0) FROM calls WHERE kind=?",(k,)).fetchone()[0]
            need(used+n<=LIMITS[k])
            db.execute("INSERT INTO calls VALUES (?,?,?,?,?,NULL,NULL,NULL)",(k,s,n,binding,now()))
def finish(path,identity,kind,slot,binding,result,receipt):
    need(kind in LIMITS and all(digest(x) for x in (slot,binding,receipt)) and result in ("ok","error","aborted"))
    with tx(path) as db:
        check(db,identity)
        cur=db.execute("UPDATE calls SET result=?,stop=?,receipt=? WHERE kind=? AND slot=? AND bound=? AND result IS NULL",
                       (result,now(),receipt,kind,slot,binding))
        need(cur.rowcount==1)
def snapshot(path,identity):
    with tx(path) as db:
        check(db,identity)
        return db.execute("SELECT kind,COALESCE(result,'inflight'),COUNT(*),SUM(units) FROM calls GROUP BY kind,result ORDER BY kind,result").fetchall()
