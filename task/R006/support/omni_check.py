"""Aggregate parity guard. Local judge only, not a capture tool or an official evaluator."""
from collections import Counter
import argparse,json,re
from pathlib import Path
from omni_plan import N,GT,REV,read_file,require,sha,encode,report

def digest(v):
    return isinstance(v,str) and re.fullmatch("[a-f0-9]{64}",v) is not None

def keyed(rows):
    index={}
    for r in rows:
        require(digest(r["uid"]) and r["uid"] not in index,"invalid or duplicate page")
        index[r["uid"]]=r
    return index

def check(plan,base,candidate,tag):
    idx=keyed(plan)
    left=keyed(base)
    right=keyed(candidate)
    require(set(idx)==set(left)==set(right),"page cohort mismatch or missing failure row")
    counts=Counter()
    for uid,ref in idx.items():
        b,c=left[uid],right[uid]
        require(b["arm"]=="P0R" and c["arm"]==tag,"wrong arm")
        require(b["image_sha256"]==ref["image_sha256"] and digest(b["image_sha256"]),"wrong image")
        for k in ("image_sha256","evidence_sha256","config_sha256","non_table_sha256"):
            require(digest(b[k]) and b[k]==c[k],"evidence/config/non-table drift")
        require(b["attempts"]==1 and c["attempts"]==0,"not a one-pass capture with offline replay")
        require(b["terminal"] in ("ok","blank","error","timeout","interrupted"),"unknown terminal")
        require(c["terminal"]==b["terminal"],"model terminal changed")
        require(type(b["http"]) is int and b["http"]>=0 and c["http"]==0,"bad request accounting")
        require(type(c["partial_returns"]) is int and c["partial_returns"]>=0,"bad abstention count")
        require(type(c["errors"]) is int and c["errors"]>=0,"bad error count")
        success=b["terminal"]=="ok"
        for row in (b,c):
            require(digest(row["md_sha256"]) if success else row["md_sha256"] is None,"missing MD or disguised failure")
        changed=b["md_sha256"]!=c["md_sha256"]
        require(type(c["changed"]) is bool and changed==c["changed"],"inconsistent output change")
        counts.update(attempted=1,successes=int(success),failed=int(not success),
            table_pages=int(ref["table_count"]>0),failed_page_gt_tables=ref["table_count"]*int(not success),
            baseline_http=b["http"],changed_pages=int(changed),errors=c["errors"],
            partial_returns=c["partial_returns"],changed_on_no_gt_table=int(changed and not ref["table_count"]))
    return dict(counts)

def records(p):
    return [json.loads(s) for s in read_file(p).decode("utf-8-sig").splitlines() if s.strip()]

if __name__=="__main__":
    args=argparse.ArgumentParser()
    for k in ("manifest","base","candidate"):
        args.add_argument("--"+k,required=True,type=Path)
    args.add_argument("--tag",required=True)
    args.add_argument("--lock",required=True,help="precommitted private manifest SHA-256")
    args.add_argument("--out",required=True,type=Path)
    a=args.parse_args()
    raw=read_file(a.manifest)
    require(sha(raw)==a.lock,"manifest mismatch")
    plan=json.loads(raw)
    require(len(plan)==N and all(r["split"] in ("Z","Adapt","H","L","X") for r in plan),"need locked full plan")
    totals=check(plan,records(a.base),records(a.candidate),a.tag)
    with a.out.open("xb") as f:
        f.write(encode(dict(revision=REV,gt_sha256=GT,counts=totals,arm=a.tag)))
    print("Checked page identity and declared parity. Inspect actual trace digests and quality separately.")
