"""Compute a sealed discovery or a confirmation report from PRIVATE normalized files."""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from opportunity import (GROUPS, VIEWS, check_inventory, evaluate_holdout,
                         fields, need, select_discovery, summarize)
from resample import paired
HERE=Path(__file__).resolve().parent

def sha(b):
    return hashlib.sha256(b).hexdigest()

def ordered(items):
    obj=dict(items)
    need(len(obj)==len(items),"duplicate key")
    return obj

def decode(b):
    return json.loads(b,object_pairs_hook=ordered)

def valid(value):
    return type(value) is str and re.fullmatch(r"[a-f0-9]{64}",value)

def read(p,digest):
    need(valid(digest) and not p.is_symlink() and p.is_file(),"expected a sealed regular file")
    b=p.read_bytes()
    need(sha(b)==digest,"digest mismatch")
    return b

def encode(obj):
    return (json.dumps(obj,sort_keys=True,indent=2,allow_nan=False)+"\n").encode("utf-8")

def compute(root,expected,lock=None,lock_sha=None):
    meta=decode(read(root/"inputs.json",expected))
    fields(meta,"schema files checks adapter_sha evidence_sha")
    need(meta["schema"]=="r008.1" and valid(meta["adapter_sha"]) and valid(meta["evidence_sha"]),
         "input schema/digest")
    need(set(meta["files"])==set(GROUPS) and all(valid(v) for v in meta["files"].values()),"split set")
    checks=meta["checks"]
    fields(checks,"reconciled screen_verified controls_passed")
    need(all(type(v) is bool for v in checks.values()),"checks must be true/false")
    def load(g):
        b=read(root/(g+".jsonl"),meta["files"][g])
        rows=[decode(x) for x in b.splitlines()]
        check_inventory(rows,g)
        return rows
    inputs={"input_sha":expected,"kernel_sha":{s:sha((HERE/s).read_bytes()) for s in
            ("assess.py","screen.py","opportunity.py","resample.py")},"checks":checks}
    if lock is not None:
        # Check the persistent receipt before loading any confirmatory split.
        locked=read(lock,lock_sha)
    ds={g:load(g) for g in ("Z","Adapt")}
    def view(k):
        pages=[p for g in VIEWS[k] for p in ds[g]]
        check_inventory(pages,k)
        return summarize(pages)
    discovery=view("DISC")
    choice=select_discovery(discovery,reconciled=checks["reconciled"],
                           screen_verified=checks["screen_verified"] and checks["controls_passed"])
    report={**inputs,"stage":"DISC","summary":discovery,"lock":choice}
    if lock is None:
        return report
    need(locked==encode(report),"discovery lock does not reproduce")
    ds.update({g:load(g) for g in ("H","L","X")})
    views={name:view(name) for name in VIEWS}
    decision=evaluate_holdout(choice,views["HL"],views["MAIN"],**checks)
    paired_ci={k:paired([p for g in VIEWS[k] for p in ds[g]],choice["order"])
               for k in ("DISC","HL","MAIN")}
    return {**inputs,"stage":"CONFIRM","lock_sha":lock_sha,"lock":choice,"views":views,
            "paired_ci":paired_ci,"decision":decision,
            "claims":"planning only: no predicted OCR accuracy or observed speedup"}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("stage",choices=("discover","confirm"))
    p.add_argument("--private",type=Path,required=True)
    p.add_argument("--inputs-sha",required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--lock",type=Path)
    p.add_argument("--lock-sha")
    a=p.parse_args()
    need((a.stage=="discover" and a.lock is None and a.lock_sha is None) or
         (a.stage=="confirm" and a.lock is not None and valid(a.lock_sha)),"wrong lock parameters")
    out=compute(a.private,a.inputs_sha,a.lock,a.lock_sha)
    data=encode(out)
    with a.out.open("xb") as f:
        f.write(data)
    print(out["stage"],out.get("decision",out["lock"]["status"]),"sha256",sha(data))

if __name__=="__main__":
    try:
        main()
    except (ValueError,KeyError,TypeError,OSError,OverflowError) as e:
        print("STOP",type(e).__name__,"inspect private evidence, do not overwrite prior results",file=sys.stderr)
        sys.exit(2)
