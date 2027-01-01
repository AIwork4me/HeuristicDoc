"""Local S0 for HeuristicDoc. Run from a reviewed repository root. No OCR or real data."""
from __future__ import annotations
import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

KEYS = {"text_edit","cdm","teds","teds_s","order_edit"}
CHECKS = {"runtime_ok","actual_formula_render","all_blocks_scored","no_skips_or_exceptions",
          "correct_global_fields_and_units","local_machine"}
CASES = ("A1","A2","B")
FLAGS = ["docker","run","--rm","--pull=never","--network","none","--cap-drop=ALL",
         "--security-opt=no-new-privileges","--workdir","/workspace","--entrypoint","bash"]

def need(ok,what):
    if not ok:
        raise ValueError(what)

def load_project():
    root=Path.cwd().resolve()
    need((root/"scripts/omni_eval.py").is_file(),"Run from verified HeuristicDoc root")
    sys.path.insert(0,str(root))
    from scripts import omni_eval as omni, scorecard as score
    for mod in (omni,score):
        need(Path(mod.__file__).resolve().parent==root/"scripts","unexpected module")
    return omni,score

def fixture():
    t1="Three copper wires connect the sensor to the board."
    t2="A second reading confirms that the bridge is stable."
    t3="The final count was recorded before sunset."
    formula=r"\frac{x^2+3y}{7}=42"
    html=("<table><tr><td>Pin</td><td>Count</td></tr>"
          "<tr><td>North</td><td>17</td></tr><tr><td>South</td><td>24</td></tr></table>")
    blocks=[]
    for i,(category,key,value) in enumerate([("text_block","text",t1),
                ("equation_isolated","latex","$$"+formula+"$$"),("text_block","text",t2),
                ("table","html",html),("text_block","text",t3)],1):
        y=140*i
        block={"category_type":category,"poly":[50,y,920,y,920,y+96,50,y+96],
            "ignore":False,"order":i,"anno_id":i,key:value,"attribute":{},"line_with_spans":[]}
        # Upstream 2b161d0 match_gt2pred_simple drops pred_position for the first
        # matched table (opendatalab/OmniDocBench issue #273). The synthetic S0
        # fixture therefore keeps the table out of the reading-order ground truth;
        # the official scorer, thresholds and real GT are untouched.
        if category=="table":
            block.pop("order")
        blocks.append(block)
    gt=[{"page_info":{"image_path":"s0.png","width":1000,"height":900,"page_no":0,
                       "page_attribute":{}},"layout_dets":blocks,"extra":{"relation":[]}}]
    def md(items):
        return ("\n\n".join(items)+"\n").encode()
    a=md([t1,"$$\n"+formula+"\n$$",t2,html,t3])
    b=md([t3,"$$\na+b=1\n$$",t2,"<table><tr><td>Wrong</td></tr><tr><td>0</td></tr></table>",
          "A drift of ice moves out to sea."])
    return gt,dict(A1=a,A2=a,B=b)

def cli(*args):
    return subprocess.run(["docker",*args],check=True,stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE,text=True,timeout=90).stdout.strip()

def endpoint():
    need(not os.environ.get("DOCKER_HOST"),"Use a reviewed local Docker context, no DOCKER_HOST")
    e=cli("context","inspect","--format","{{.Endpoints.docker.Host}}")
    need(e.startswith(("unix:///","npipe:////./pipe/")) and "\n" not in e and "\r" not in e,"local Docker endpoint required")
    need(cli("info","--format","{{.OSType}}")=="linux","select local Linux containers")
    return e

def image_id(omni,image,pull,out):
    name=omni.IMAGE
    pattern=re.escape(name)+r"@sha256:[a-f0-9]{64}"
    need(image is None or re.fullmatch(pattern,image),"invalid upstream digest")
    ref=image or name+":repro-ubuntu2204"
    if pull:
        omni.execute(["docker","pull",ref],out/"pull.log")
    digests=json.loads(cli("image","inspect",ref,"--format","{{json .RepoDigests}}")) or []
    good={d for d in digests if re.fullmatch(pattern,d) and (not image or image==d)}
    need(len(good)==1,"no unique upstream digest, supply --image")
    return good.pop()

def tree(root,omni):
    hashes={}
    for p in sorted(root.rglob("*")):
        need(not p.is_symlink(),"no symlinks in S0")
        if p.is_file() and p!=root/"s0.json":
            hashes[p.relative_to(root).as_posix()]=omni.sha(p.read_bytes())
    return hashes

def run(omni,out,image,pull):
    out=out.resolve()
    out.mkdir(parents=True,exist_ok=False)
    receipt=dict(status="FAILED",scope="synthetic_only",started_utc=omni.stamp(),
        wrapper_sha256=omni.sha(Path(omni.__file__).read_bytes()),
        doctor_sha256=omni.sha(Path(__file__).read_bytes()),config_sha256=omni.sha(omni.CONFIG.encode()))
    try:
        receipt["stage"]="docker_context"
        e=endpoint()
        receipt["docker_endpoint"]=e
        receipt["stage"]="resolve_image"
        digest=image_id(omni,image,pull,out)
        receipt["image"]=digest
        receipt["engine_version"]=cli("version","--format","{{.Server.Version}}")
        receipt["stage"]="verify_runtime"
        omni.execute(FLAGS+[digest,"-lc","bash script/verify_repro_runtime.sh"],out/"verify.log")
        gt,md=fixture()
        (out/"gt.json").write_bytes(omni.encode(gt))
        (out/"config.yaml").write_bytes(omni.CONFIG.encode())
        for case in CASES:
            receipt["stage"]="score_"+case
            need(endpoint()==e,"Docker context changed")
            folder=out/case
            pred=folder/"md"
            pred.mkdir(parents=True)
            (pred/"s0.md").write_bytes(md[case])
            res=folder/"result"
            res.mkdir()
            mounts=(omni.mount(out/"gt.json","gt_full.json")+omni.mount(pred,"data_md/predictions")
                +omni.mount(out/"config.yaml","configs/locked.yaml")+omni.mount(res,"result",False))
            omni.execute(FLAGS+mounts+[digest,"-c","python pdf_validation.py --config configs/locked.yaml"],
                         folder/"evaluation.log")
            need(any(p.is_file() for p in res.rglob("*.json")),"no raw JSON from evaluator")
        receipt["files"]=tree(out,omni)
        receipt["stage"]="review"
        receipt["status"]="NEEDS_REVIEW"
    except (Exception,KeyboardInterrupt) as err:
        receipt["error_type"]=type(err).__name__
        receipt["exit_code"]=getattr(err,"returncode",None)
        if isinstance(err,subprocess.CalledProcessError) and err.stderr:
            (out/"docker_error.log").write_text(str(err.stderr),encoding="utf-8")
        raise
    finally:
        receipt["finished_utc"]=omni.stamp()
        (out/"s0.json").write_bytes(omni.encode(receipt))
    print("NEEDS_REVIEW. Check logs, rendered formulas and aggregate paths, then run verify.")

def mapped(root,sources,score):
    need(set(sources)==KEYS,"need five primary aggregate pointers")
    values={}
    used=set()
    for key,src in sources.items():
        need(set(src)=={"file","pointer","unit"},"bad source object")
        file,ptr,u=src["file"],src["pointer"],src["unit"]
        p=(root/file).resolve()
        need(p.is_relative_to((root/"result").resolve()) and p.suffix==".json"
             and p.relative_to(root).as_posix()==file,"path must be a raw result JSON")
        need((file,ptr) not in used,"reused metric field")
        used.add((file,ptr))
        n=score.pointer(json.loads(score.read(p),object_pairs_hook=score.unique),ptr)
        if key.endswith("_edit"):
            need(u=="distance" and 0<=n<=1,"bad distance")
        else:
            need(u in ("percent","fraction"),"missing scale")
            n*=100 if u=="fraction" else 1
            need(0<=n<=100,"bad percent")
        values[key]=n
    values["overall"]=((1-values["text_edit"])*100+values["cdm"]+values["teds"])/3
    return values

def compare(v):
    a,aa,b=(v[k] for k in CASES)
    for k in KEYS|{"overall"}:
        need(abs(a[k]-aa[k])<=1e-6,"repeat mismatch: "+k)
    for k in ("cdm","teds","teds_s","overall"):
        need(a[k]>b[k] and a[k]>=90,"failed positive/negative control: "+k)
    need(a["text_edit"]<=0.05 and b["text_edit"]>a["text_edit"],"text control failed")
    need(a["order_edit"]<=0.05 and b["order_edit"]>a["order_edit"],"reading order control failed")

def verify(omni,score,root,mapping,out):
    root=root.resolve(strict=True)
    need(not out.resolve().is_relative_to(root) and not mapping.resolve().is_relative_to(root),
         "keep review map and gate outside S0")
    raw=score.read(root/"s0.json")
    rec=json.loads(raw,object_pairs_hook=score.unique)
    need(rec["status"]=="NEEDS_REVIEW" and rec["scope"]=="synthetic_only","incomplete S0")
    need(rec["files"]==tree(root,omni),"artifacts or logs changed")
    need(rec["docker_endpoint"]==endpoint(),"Docker context drift")
    need(image_id(omni,rec["image"],False,root)==rec["image"],"image drift")
    need(rec["wrapper_sha256"]==omni.sha(Path(omni.__file__).read_bytes())
         and rec["doctor_sha256"]==omni.sha(Path(__file__).read_bytes())
         and rec["config_sha256"]==omni.sha(omni.CONFIG.encode())
         and score.read(root/"config.yaml")==omni.CONFIG.encode(),"code/config drift")
    gt,md=fixture()
    need(score.read(root/"gt.json")==omni.encode(gt),"unexpected fixture")
    for k in CASES:
        need(score.read(root/k/"md"/"s0.md")==md[k],"unexpected probe")
        need((root/k/"evaluation.log").is_file(),"missing execution log")
    need((root/"verify.log").is_file(),"missing verification log")
    data=score.read(mapping)
    spec=json.loads(data,object_pairs_hook=score.unique)
    need(spec["s0_sha256"]==omni.sha(raw),"map refers to another S0 receipt")
    need(isinstance(spec["reviewed_by"],str) and spec["reviewed_by"].strip(),"missing reviewer")
    need(set(spec["checks"])==CHECKS and all(v is True for v in spec["checks"].values()),
         "runtime, metric or rendering review incomplete")
    values={k:mapped(root/k,spec["sources"],score) for k in CASES}
    compare(values)
    rec.pop("files")
    rec.update(status="PASS",smoke_only=True,reviewed_by=spec["reviewed_by"],metrics=values,
               s0_sha256=omni.sha(raw),review_sha256=omni.sha(data),verified_utc=omni.stamp())
    with out.open("xb") as f:
        f.write(omni.encode(rec))
    print("S0 PASS, synthetic readiness only. Full real scoring still required.")

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    sub=ap.add_subparsers(required=True,dest="mode")
    runp=sub.add_parser("run")
    runp.add_argument("--image")
    runp.add_argument("--pull",action="store_true")
    check=sub.add_parser("verify")
    for key in ("s0","map"):
        check.add_argument("--"+key,type=Path,required=True)
    for p in (runp,check):
        p.add_argument("--out",type=Path,required=True)
    a=ap.parse_args()
    omni,score=load_project()
    if a.mode=="run":
        run(omni,a.out,a.image,a.pull)
    else:
        verify(omni,score,a.s0,a.map,a.out)

if __name__=="__main__":
    try:
        main()
    except (OSError,ValueError,LookupError,TypeError,subprocess.SubprocessError) as err:
        print("S0 NOT READY:",type(err).__name__, "inspect local diagnostics" if isinstance(err,OSError) else str(err),file=sys.stderr)
        sys.exit(1)
