"""Pure Python, evaluator-only. A checked counter, not an OTSL scorer.
Usage: python paired_metrics.py --test  OR  python paired_metrics.py aligned.jsonl
Each JSON line describes one fixed truth cell for one paired comparison, including
unmatched/ambiguous cells. Preserve missing candidate rows by emitting state U.
Never import this file from the predictor. See METRICS.md for data contracts.
"""
import argparse
import itertools
import json
from collections import Counter, defaultdict
from pathlib import Path

STATES = ("C", "W", "U", "I")


def ratio(a, b):
    return a / b if b else None


def matrix_summary(m):
    if not set(m) <= {a+b for a,b in itertools.product(STATES, repeat=2)}:
        raise ValueError("unexpected states")
    counts = {a+b:m.get(a+b,0) for a,b in itertools.product(STATES, repeat=2)}
    if any(type(x) is not int or x < 0 for x in counts.values()):
        raise ValueError("negative/noninteger count")
    n = sum(counts.values())
    old = sum(counts["C"+s] for s in STATES)
    new = sum(counts[s+"C"] for s in STATES)
    harm = old - counts["CC"]
    fix = new - counts["CC"]
    return dict(n=n, old_correct=old, new_correct=new, old_rate=ratio(old,n),
                new_rate=ratio(new,n), delta_pp=ratio(100*(new-old),n),
                repair=fix, harm=harm, wrong_new=counts["CW"],
                lost=counts["CU"], uncertain_new=counts["CI"],
                regression_rate=ratio(harm,old), matrix=counts)


def paired(rows, expected_cells=None, expected_tables=None):
    rows_seen = set()
    tables = {}
    m = Counter()
    critical = Counter()
    by_source = defaultdict(Counter)
    changed_with_harm = set()
    tags = set()
    for r in rows:
        if not all(isinstance(r[k],str) and r[k].strip()
                   for k in ("domain","split","left","right","source","table","cell")):
            raise ValueError("missing string id")
        tags.add(tuple(r[k] for k in ("domain","split","left","right")))
        if len(tags)>1:
            raise ValueError("pooling different domains, splits or arms")
        source,table = r["source"],(r["source"], r["table"])
        uid = table+(r["cell"],)
        if uid in rows_seen:
            raise ValueError("duplicate GT key")
        rows_seen.add(uid)
        if r["a"] not in STATES or r["b"] not in STATES:
            raise ValueError("unknown state")
        if any(type(r[k]) is not bool for k in ("critical","exact_a","exact_b","changed","abstain","same_bytes")):
            raise ValueError("expected boolean flags")
        meta = tuple(r[k] for k in ("exact_a","exact_b","changed","abstain","same_bytes"))
        if tables.setdefault(table,meta) != meta:
            raise ValueError("conflicting metadata for a table")
        if r["changed"] == r["same_bytes"]:
            raise ValueError("changed must be the inverse of same_bytes against P0R")
        if r["left"] == "P0R" and r["same_bytes"] and (r["a"]!=r["b"] or r["exact_a"]!=r["exact_b"]):
            raise ValueError("identical predictions have different scores")
        pair = r["a"]+r["b"]
        m[pair]+=1
        by_source[source][pair]+=1
        if r["critical"]:
            critical[pair]+=1
        if r["a"]=="C" and r["b"]!="C":
            changed_with_harm.add(table)
    if not rows_seen:
        raise ValueError("no truth cells, report N/A separately")
    if expected_cells is not None and len(rows_seen)!=expected_cells:
        raise ValueError("denominator differs from locked manifest")
    if expected_tables is not None and len(tables)!=expected_tables:
        raise ValueError("missing table")
    meta = list(tables.values())
    n = len(meta)
    good = sum(a for a,*_ in meta)
    regression = sum(a and not b for a,b,*_ in meta)
    return dict(comparison=next(iter(tags)), independent_sources=len(by_source),
                tables=n, cells=matrix_summary(m), critical_union=matrix_summary(critical),
                table_exact_a=good, table_exact_b=sum(b for a,b,*_ in meta),
                table_gain=sum(not a and b for a,b,*_ in meta),
                table_loss=regression, table_regression_rate=ratio(regression,good),
                tables_with_cell_harm=len(changed_with_harm),
                changed_vs_P0R=sum(c for a,b,c,d,s in meta),
                abstentions=sum(d for a,b,c,d,s in meta),
                partial_returns=sum(d and not s for a,b,c,d,s in meta),
                source_macro_binding=sum(matrix_summary(c)["new_rate"]
                                         for c in by_source.values())/len(by_source))


def check():
    # Published aggregate only. No re-evaluation of R005.
    h = matrix_summary(dict(CC=18960,CW=175,CU=53,WC=213,WW=813,UC=701,UW=250,UU=2958,II=363))
    assert (h["n"],h["old_correct"],h["new_correct"],h["repair"],h["harm"])==(24486,19188,19874,914,228)
    assert matrix_summary(dict(UC=1))["regression_rate"] is None
    assert matrix_summary(dict(CI=1))["harm"]==1
    r = dict(domain="toy",split="Z",left="P0R",right="V0",source="a",table="t",
             cell="1",a="C",b="W",critical=True,exact_a=True,exact_b=False,
             changed=True,abstain=True,same_bytes=False)
    x = paired([r,dict(r,cell="2",a="C",b="U")],2,1)
    assert x["cells"]["harm"]==2 and x["partial_returns"]==1 and x["table_loss"]==1
    for rows,size in (([r,r],2),([r],2),([r,dict(r,cell="2",split="H")],2),
                      ([dict(r,changed=False,same_bytes=True)],1),([dict(r,a="X")],1)):
        try:
            paired(rows,size)
        except ValueError:
            continue
        raise AssertionError("bad evidence accepted")
    print("PASS. Historical aggregate and synthetic counter checks only. No R006 evaluation.")


if __name__ == "__main__":
    p=argparse.ArgumentParser()
    p.add_argument("file",nargs="?",type=Path)
    p.add_argument("--test",action="store_true")
    p.add_argument("--cells",type=int)
    p.add_argument("--tables",type=int)
    args=p.parse_args()
    if args.test:
        check()
    elif args.file and args.cells and args.tables:
        with args.file.open(encoding="utf-8-sig") as f:
            print(json.dumps(paired((json.loads(line) for line in f),args.cells,args.tables),indent=2))
    else:
        p.error("use --test or FILE --cells N --tables N")
