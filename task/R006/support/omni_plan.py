"""Private evaluator utility for HeuristicDoc R006 v4, pure Python 3.11+.
Never pass its output, GT or group IDs to prediction. CLI requires the pinned v1.6 assets.
Grouping must be prepared from provenance before any scores are opened. See DATA.md.
"""
from __future__ import annotations
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import unicodedata

REV="d386947f7fc3bafdcd756c8485845a2f43a19875"
GT="a45cd84b04ad8b793e775089640e6b681209abea33ead54c1828ddca35fae496"
N=1651
## Preserve original v3 seed to avoid split changes.
SEED="HeuristicDoc-R006-v3-OmniDocBench-20261231"
def require(test, reason):
    if not test:
        raise ValueError(reason)

def sha(content):
    return hashlib.sha256(content).hexdigest()

def encode(x):
    return (json.dumps(x,ensure_ascii=False,sort_keys=True,indent=2)+"\n").encode("utf-8")

def read_file(p):
    require(p.is_file() and not p.is_symlink(),"expected local regular file")
    return p.read_bytes()

def name_key(s):
    return unicodedata.normalize("NFC",s).casefold()

def index(gt,images,r002):
    raw=read_file(gt)
    require(sha(raw)==GT,"incorrect OmniDocBench.json digest")
    rows=json.loads(raw)
    require(isinstance(rows,list) and len(rows)==N,"wrong page count")
    old=json.loads(read_file(r002))["protocol"]["images"]
    require(len(old)==N and len(dict(old))==N,"invalid R002 manifest")
    inventory=dict(old)
    require(set(p.name for p in images.iterdir())==set(inventory),"image folder differs from R002")
    stems=set()
    pages=[]
    for row in rows:
        info=row["page_info"]
        name=PurePosixPath(info["image_path"].replace("\\","/")).name
        stem=name_key(Path(name).stem)
        require(stem not in stems and name in inventory,"ambiguous or missing image")
        stems.add(stem)
        require(Path(name).suffix.lower() in (".jpg",".jpeg",".png"),"bad image type")
        digest=sha(read_file(images/name))
        require(inventory[name]==digest,"image differs from R002")
        dets=row["layout_dets"]
        require(isinstance(dets,list),"bad layout")
        tables=[d for d in dets if d.get("category_type")=="table"]
        require(all(type(d.get("ignore",False)) in (bool,int) and d.get("ignore",False) in (False,True) for d in tables),"unknown ignore flag")
        usable=[d for d in tables if not d.get("ignore",False)]
        has_html=sum(isinstance(t.get("html"),str) and bool(t["html"].strip()) for t in usable)
        pages.append(dict(name=name,uid=sha(("page\0"+name).encode("utf8")),
                          image_sha256=digest,table_count=len(usable),ignored=len(tables)-len(usable),
                          html_present=has_html,ignore_missing=sum("ignore" not in t for t in tables)))
    return sorted(pages,key=lambda p:p["name"])

def split(pages,identity):
    by=defaultdict(list)
    pixels={}
    require(set(identity)=={p["uid"] for p in pages},"identity coverage error")
    require(len(pages)==len(identity),"repeated page")
    for page in pages:
        ident=identity[page["uid"]]
        group,status=ident["group"],ident["status"]
        require(isinstance(group,str) and re.fullmatch("[0-9a-f]{64}",group),"opaque group required")
        require(status in ("clean","exposed","unknown"),"unknown exposure flag")
        require(pixels.setdefault(page["image_sha256"],group)==group,"same image in multiple families")
        by[group].append((page,status))
    def order(g):
        return sha((SEED+":"+g).encode())
    locked={}
    pools=defaultdict(list)
    for g,items in by.items():
        if any(s!="clean" for _,s in items):
            locked[g]="X"
        elif any(p["table_count"] for p,_ in items):
            pools["table"].append(g)
        else:
            pools["no_table"].append(g)
    for pool in ("table","no_table"):
        queue=sorted(pools[pool],key=order)
        n=len(queue)
        a=min(n//10,40) if pool=="table" else 0
        n-=a
        z=n*3//9
        h=n*4//9
        for g,label in zip(queue,["Adapt"]*a+["Z"]*z+["H"]*h+["L"]*(n-z-h),strict=True):
            locked[g]=label
    out=[dict(p,group=identity[p["uid"]]["group"],split=locked[identity[p["uid"]]["group"]]) for p in pages]
    return out

def report(pages):
    def count(rows):
        return dict(pages=len(rows),groups=len({p["group"] for p in rows}) if rows and "group" in rows[0] else None,
                    table_pages=sum(p["table_count"]>0 for p in rows),
                    tables=sum(p["table_count"] for p in rows),
                    ignored=sum(p["ignored"] for p in rows),
                    html_present=sum(p["html_present"] for p in rows),
                    missing_ignore_flags=sum(p["ignore_missing"] for p in rows))
    result={"revision":REV,"gt_sha256":GT,"all":count(pages),"private_manifest_sha256":sha(encode(pages))}
    if pages and "split" in pages[0]:
        result["splits"]={s:count([p for p in pages if p["split"]==s]) for s in ("Z","Adapt","H","L","X")}
        require(sum(v["pages"] for v in result["splits"].values())==len(pages),"split lost pages")
    return result

def main():
    ap=argparse.ArgumentParser()
    for name in ("gt","images","r002","out"):
        ap.add_argument("--"+name,type=Path,required=True)
    ap.add_argument("--groups",type=Path,help="private uid -> {group:64-hex,status:clean/exposed/unknown}")
    a=ap.parse_args()
    require(not a.out.exists() and not a.out.resolve().is_relative_to(a.images.resolve()),"use fresh private output outside images")
    rows=index(a.gt,a.images,a.r002)
    if a.groups:
        rows=split(rows,json.loads(read_file(a.groups)))
    a.out.mkdir(parents=True,exist_ok=False)
    (a.out/"private.json").write_bytes(encode(rows))
    (a.out/"judge_summary.json").write_bytes(encode(report(rows)))
    print("Prepared private judge inventory. Withhold statistics until the release stage.")

if __name__=="__main__":
    main()
