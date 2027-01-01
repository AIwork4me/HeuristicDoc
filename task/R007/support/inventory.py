"""Local judge only. Prints aggregate opportunity counts, never page identities.
Uses the R006 v4 pin. Does not call V4, an OCR service or a benchmark scorer.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import unicodedata

PIN = "a45cd84b04ad8b793e775089640e6b681209abea33ead54c1828ddca35fae496"
LAYOUTS = {"single_column","double_column","three_column","1andmore_column","other_layout"}
ALLOW = ({"text_block"}, {"text_block","page_number"},
         {"text_block","page_number","header","footer","title"})

def require(ok, msg):
    if not ok:
        raise ValueError(msg)

def aggregate(rows):
    require(isinstance(rows,list) and len(rows)>0,"bad page list")
    seen=set()
    reasons=Counter()
    counts=Counter()
    totals=[[0,0,0],[0,0,0]]
    for page in rows:
        info=page.get("page_info",{})
        name=info.get("image_path")
        require(isinstance(name,str) and name.strip(),"missing identity")
        key=unicodedata.normalize("NFC",Path(name.replace("\\","/")).stem).casefold()
        require(key not in seen,"duplicate identity")
        seen.add(key)
        tags=info.get("page_attribute") or {}
        layout=tags.get("layout") if isinstance(tags,dict) else None
        counts["layout_known" if isinstance(layout,str) and layout in LAYOUTS else "layout_unknown"]+=1
        dets=page.get("layout_dets")
        require(isinstance(dets,list),"missing layout array")
        categories=set()
        active=set()
        flags=set()
        for d in dets:
            value=d.get("category_type")
            require(isinstance(value,str) and bool(value.strip()),"missing category")
            categories.add(value)
            if "ignore" not in d:
                flags.add("missing_ignore")
            elif type(d["ignore"]) not in (bool,int) or d["ignore"] not in (0,1):
                flags.add("unrecognized_ignore")
            elif not d["ignore"]:
                active.add(value)
            if value.endswith("_mask"):
                flags.add("has_mask")
            if value=="text_block":
                if d.get("merge_list"):
                    flags.add("has_merged_text")
                spans=d.get("line_with_spans")
                if not isinstance(spans,list) or not spans:
                    flags.add("text_without_span_evidence")
                elif any(e.get("category_type")=="equation_inline" for e in spans):
                    flags.add("inline_math")
        reasons.update(flags)
        if layout!="single_column":
            continue
        counts["single_column"]+=1
        if "text_block" in categories:
            counts["single_with_any_body"]+=1
        # Strict raw proxy includes ignored boxes. Active proxy is computed only
        # when every ignore flag is explicit. Neither is a routing decision.
        for variant,labels in enumerate((categories,active)):
            if variant and flags.intersection({"missing_ignore","unrecognized_ignore"}):
                counts["single_excluded_from_explicit_active"]+=1
                continue
            for idx,allow in enumerate(ALLOW):
                if "text_block" in labels and labels<=allow:
                    totals[variant][idx]+=1
                    if variant==0 and idx==0:
                        for flag in flags:
                            counts["raw_A_"+flag]+=1
    return {"pages":len(rows), "attributes":dict(sorted(counts.items())),
            "page_flags_all":dict(sorted(reasons.items())),
            "raw_A_B_C_nested":totals[0],"explicit_active_A_B_C_nested":totals[1],
            "schema":"A=body only, B=also page number, C=also header/footer/title. Single-column only. Nested, never sum.",
            "scope":"Metadata proxy only. Never select pages, infer actual coverage, or upload per-page data."}

def evaluate(raw):
    require(hashlib.sha256(raw).hexdigest()==PIN,"incorrect v1.6_full digest")
    rows=json.loads(raw)
    require(isinstance(rows,list) and len(rows)==1651,"incorrect page count")
    return dict(gt_sha256=PIN,**aggregate(rows))

def test():
    def page(i,cat,layout="single_column"):
        return {"page_info":{"image_path":f"private{i}.png","page_attribute":{"layout":layout}},
                "layout_dets":[{"category_type":label,"ignore":False} for label in cat]}
    p=page(1,["text_block"])
    q=page(2,["text_block","page_number"])
    r=page(3,["title","text_block"])
    s=page(4,["table","text_block"])
    t=page(5,["text_block"],"double_column")
    u=page(6,["text_block","figure"])
    u["layout_dets"][1]["ignore"]=True
    v=page(7,["text_block"])
    del v["layout_dets"][0]["ignore"]
    w=page(8,[])
    z=page(9,["text_block"],None)
    o=aggregate([p,q,r,s,t,u,v,w,z])
    require(o["raw_A_B_C_nested"]==[2,3,4],"raw counters")
    require(o["explicit_active_A_B_C_nested"]==[2,3,4],"active counters")
    require(o["attributes"]["single_column"]==7 and o["attributes"]["layout_unknown"]==1,"layout counters")
    require("private" not in json.dumps(o),"identity leak")
    for action in [lambda:aggregate([p,p]),lambda:evaluate(b"[]"),lambda:aggregate([{}])]:
        try:
            action()
        except ValueError:
            continue
        raise AssertionError("invalid input accepted")
    print("Synthetic self-check passed. Real dataset not accessed.")

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    modes=parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--self-test",action="store_true")
    modes.add_argument("--gt",type=Path)
    args=parser.parse_args()
    if args.self_test:
        test()
    else:
        require(args.gt.is_file() and not args.gt.is_symlink(),"expected local file")
        print(json.dumps(evaluate(args.gt.read_bytes()),indent=2))
