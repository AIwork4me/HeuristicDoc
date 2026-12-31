"""Score-only bridge for AIwork4me/OmniDocBench-ROCm. All outputs private.
Run from a reviewed HeuristicDoc checkout. No model, downloader, publish or hub entry.
"""
from __future__ import annotations
import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
from official_doctor import fixture, compare, CASES
from omni_plan import GT, N, REV
from rocm_metrics import evaluate

FLAGS=("--platform","--predictions-dir","--version","--run-stats","--dataset-dir","--cdm")
ARMS=("P0R","V0","Vstar")
def need(ok,msg):
    if not ok:
        raise ValueError(msg)
def now():
    return datetime.now(timezone.utc).isoformat()
def sha(raw):
    return hashlib.sha256(raw).hexdigest()
def read(p):
    need(p.is_file() and not p.is_symlink(),"regular file required")
    return p.read_bytes()
def pairs(ps):
    d=dict(ps)
    need(len(d)==len(ps),"duplicate JSON keys")
    return d
def load(p):
    return json.loads(read(p),object_pairs_hook=pairs)
def encode(d):
    return (json.dumps(d,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False)+"\n").encode()
def save(p,d):
    with p.open("xb") as f:
        f.write(encode(d))
def git(root,*args):
    return subprocess.run(["git","-C",str(root),*args],check=True,capture_output=True,
                          timeout=45,text=True).stdout.strip()
def code(root,repo,path):
    url=git(root,"remote","get-url","origin").lower().removesuffix("/").removesuffix(".git")
    need(url in ("https://github.com/"+repo,"git@github.com:"+repo,"ssh://git@github.com/"+repo),"verify repository origin")
    need(not git(root,"status","--porcelain","--untracked-files=no"),"tracked checkout changes")
    return {"commit":git(root,"rev-parse","HEAD"),"file_sha256":sha(read(root/path))}
def environment(a):
    central=a.central.resolve(strict=True)
    upstream=a.upstream.resolve(strict=True)
    name="omnidocbench-rocm"
    cli=Path(shutil.which(name) or "").absolute()
    need(cli.is_file(),"install the reviewed CLI first")
    env=os.environ.copy()
    env["OMNIDOCBENCH_CHECKOUT"]=str(upstream)
    env["PYTHONUTF8"]="1"
    central_info=code(central,"aiwork4me/omnidocbench-rocm","engine/omnidocbench_rocm/cli.py")
    upstream_info=code(upstream,"opendatalab/omnidocbench","pdf_validation.py")
    help_text=subprocess.run([str(cli),"score","--help"],env=env,check=True,timeout=60,
                             capture_output=True,cwd=central).stdout
    need(all(k.encode() in help_text for k in FLAGS),"inspect installed score CLI before adapting")
    protocol=dict(central=central_info,upstream=upstream_info,platform=a.platform,
        cli_sha256=sha(cli.read_bytes()),help_sha256=sha(help_text),
        bridge_sha256=sha(read(Path(__file__))),metrics_sha256=sha(read(Path(__file__).with_name("rocm_metrics.py"))),
        doctor_sha256=sha(read(Path(__file__).with_name("official_doctor.py"))))
    return protocol,env,cli,help_text

def inspect_inputs(gt,pred,stats,arm):
    gt_raw=read(gt)
    is_full=arm in ARMS
    need(gt.name=="OmniDocBench.json","unexpected dataset filename")
    if is_full:
        need(sha(gt_raw)==GT,"wrong v1.6_full GT")
    else:
        test,expected=fixture()
        need(arm in CASES and gt_raw==encode(test) and read(pred/"s0.md")==expected[arm],"wrong S0")
    rows=json.loads(gt_raw,object_pairs_hook=pairs)
    n=N if is_full else 1
    need(type(rows) is list and len(rows)==n,"GT count")
    names=[PurePosixPath(r["page_info"]["image_path"].replace("\\","/")).name for r in rows]
    targets=[Path(s).stem+".md" for s in names]
    import unicodedata
    need(len({unicodedata.normalize("NFC",t).casefold() for t in targets})==n,"duplicate page")
    need(not pred.is_symlink() and {p.name for p in pred.iterdir()}==set(targets),"MD directory mismatch")
    by_name={}
    empty=[]
    for t in sorted(targets):
        b=read(pred/t)
        nonempty=b.decode("utf-8-sig").strip()
        need(b"\x00" not in b and (nonempty or b==b""),"invalid prediction encoding or whitespace filler")
        by_name[t]=sha(b)
        if not b:
            empty.append(t)
    s=load(stats)
    need(s["schema_version"]==1 and type(s["count"]) is int and s["count"]==n and
         type(s["fail"]) is int and s["fail"]==0 and isinstance(s["engine"],str)
         and s["engine"].strip() and len(s["stats"])==n,"invalid adapter statistics")
    if is_full:
        need(s["limit_pages"] is None,"not full")
    seen,states=[],Counter()
    for row in s["stats"]:
        seen.append(PurePosixPath(row["image"].replace("\\","/")).name)
        v=row["status"]
        need(v=="ok" or (isinstance(v,str) and v.startswith("fallback:") and v[9:].strip()),
             "unresolved page or unreported failure")
        states["ok" if v=="ok" else "fallback"]+=1
    need(sorted(seen)==sorted(names) and type(s["fallback"]) is int and s["fallback"]==states["fallback"]
         and type(s["ok"]) is int and s["ok"] in (states["ok"],n),"inconsistent statistics")
    return dict(pages=n,gt_sha256=sha(gt_raw),predictions_sha256=sha(encode(by_name)),
                stats_sha256=sha(read(stats)),empty=len(empty),empty_list_sha256=sha(encode(empty)),
                fallback=s["fallback"],dataset_revision=REV if is_full else "synthetic")
def execute(a):
    protocol,env,cli,help_text=environment(a)
    out=a.out.resolve()
    if a.action=="probe":
        out.mkdir(parents=True,exist_ok=False)
        save(out/"protocol.json",protocol)
        (out/"score-help.txt").write_bytes(help_text)
        return
    if a.arm in CASES:
        need(not any((a.gt,a.pred,a.stats,a.gate,a.lock)),"smoke uses synthetic inputs")
        out.mkdir(parents=True,exist_ok=False)
        test,md=fixture()
        gt=out/"dataset"/"OmniDocBench.json"
        gt.parent.mkdir()
        save(gt,test)
        pred=out/("fixture_"+a.arm)
        pred.mkdir()
        (pred/"s0.md").write_bytes(md[a.arm])
        stats=out/"_run_stats.json"
        save(stats,dict(schema_version=1,engine="synthetic-smoke-only",count=1,ok=1,fail=0,
             fallback=0,limit_pages=1,stats=[dict(image="s0.png",status="ok",seconds=0,attempts=0)]))
        gate_hash=None
    else:
        need(all((a.gt,a.pred,a.stats,a.gate,a.lock)),"supply frozen gate and full prediction inputs")
        gate_hash=sha(read(a.gate))
        gate=load(a.gate)
        need(gate_hash==a.lock and gate["status"]=="PASS" and gate["protocol"]==protocol,"S0 drift")
        need(gate["scope"]=="S0-only" and len(set(gate["card_hashes"]))==3 and
             all(re.fullmatch(r"[0-9a-f]{64}",d) for d in gate["card_hashes"]),"no distinct S0 evidence")
        compare(gate["metrics"])
        gt,pred,stats=(p.resolve(strict=True) for p in (a.gt,a.pred,a.stats))
        need(not out.is_relative_to(pred) and not out.is_relative_to(gt.parent),"keep inputs separate")
        out.mkdir(parents=True,exist_ok=False)
    inputs=inspect_inputs(gt,pred,stats,a.arm)
    command=[str(cli),"score","--platform",a.platform,"--predictions-dir",str(pred),
             "--version","v16","--run-stats",str(stats),"--dataset-dir",str(gt.parent),"--cdm"]
    rec=dict(status="FAILED",arm=a.arm,started=now(),protocol=protocol,inputs=inputs,gate_sha256=gate_hash,
             command=command,gt=str(gt),pred=str(pred),stats=str(stats))
    try:
        with (out/"eval.log").open("xb") as f:
            p=subprocess.run(command,env=env,cwd=out,stdout=f,stderr=subprocess.STDOUT)
        rec["exit_code"]=p.returncode
        need(p.returncode==0,"central scoring failed, inspect private log")
        need(inspect_inputs(gt,pred,stats,a.arm)==inputs,"inputs changed during scoring")
        need(environment(a)[0]==protocol,"runtime drift during scoring")
        rec["log_sha256"]=sha(read(out/"eval.log"))
        rec["status"]="NEEDS_REVIEW"
    finally:
        rec["finished"]=now()
        save(out/"run.json",rec)

def proof(a):
    raw=read(a.run/"run.json")
    r=load(a.run/"run.json")
    need(r["status"]=="NEEDS_REVIEW" and r["exit_code"]==0 and
         r["log_sha256"]==sha(read(a.run/"eval.log")),"incomplete scoring run")
    need(inspect_inputs(Path(r["gt"]),Path(r["pred"]),Path(r["stats"]),r["arm"])==r["inputs"],"input drift")
    files={"metric_result":a.metric,"stage_execution":a.stage}
    if a.summary:
        files["run_summary"]=a.summary
    prefixes=set()
    for k,path in files.items():
        suffix="_"+k+".json"
        need(path.name.endswith(suffix),"use unmodified upstream filenames")
        prefixes.add((path.resolve().parent,path.name[:-len(suffix)]))
    need(len(prefixes)==1,"cross-run artifacts")
    review=load(a.review)
    need(review["run_sha256"]==sha(raw) and review["reviewed_by"].strip(),"review not bound")
    required={"fresh_outputs","correct_checkout","actual_gt_and_pred","official_config",
              "real_cdm","no_skips","counts_reconciled","logs_reviewed"}
    if r["inputs"]["empty"]:
        required.add("empty_outputs_traced")
    need(all(review["checks"].get(k) is True for k in required),"review incomplete")
    hashes={k:sha(read(p)) for k,p in files.items()}
    need(review["artifacts"]==hashes,"reviewed artifacts changed")
    results=evaluate(load(a.metric),load(a.stage),load(a.summary) if a.summary else None,r["inputs"]["pages"])
    save(a.out,dict(status="REVIEWED",arm=r["arm"],protocol=r["protocol"],inputs=r["inputs"],
                run_sha256=sha(raw),gate_sha256=r["gate_sha256"],review_sha256=sha(read(a.review)),
                artifacts=hashes,results=results))
def gate(a):
    cards=[load(p) for p in a.cards]
    need([c["arm"] for c in cards]==list(CASES),"require A1 A2 B in order")
    need(len({c["run_sha256"] for c in cards})==3,"repeat missing")
    controls={}
    for k,c in zip(CASES,cards):
        need(c["status"]=="REVIEWED" and c["protocol"]==cards[0]["protocol"]
             and c["inputs"]["dataset_revision"]=="synthetic" and c["inputs"]["empty"]==0
             and c["inputs"]["pages"]==1,"smoke protocol drift")
        controls[k]=c["results"]["six_metrics"]
    compare(controls)
    save(a.out,dict(status="PASS",scope="S0-only",protocol=cards[0]["protocol"],metrics=controls,
                    card_hashes=[sha(read(p)) for p in a.cards]))
def main():
    ap=argparse.ArgumentParser(description=__doc__)
    sub=ap.add_subparsers(dest="action",required=True)
    for action in ("probe","run","verify","gate"):
        p=sub.add_parser(action)
        p.add_argument("--out",type=Path,required=True)
        if action in ("probe","run"):
            p.add_argument("--central",type=Path,required=True)
            p.add_argument("--upstream",type=Path,required=True)
            p.add_argument("--platform",choices=("linux-rocm","windows-hip"),default="linux-rocm")
        if action=="run":
            p.add_argument("--arm",choices=CASES+ARMS,required=True)
            for name in ("gt","pred","stats","gate"):
                p.add_argument("--"+name,type=Path)
            p.add_argument("--lock")
        if action=="verify":
            for name in ("run","review","metric","stage","summary"):
                p.add_argument("--"+name,type=Path,required=name!="summary")
        if action=="gate":
            p.add_argument("--cards",nargs=3,type=Path,required=True)
    a=ap.parse_args()
    {"run":execute,"probe":execute,"verify":proof,"gate":gate}[a.action](a)
    print(a.action,"finished", "private data only")
if __name__=="__main__":
    try:
        main()
    except (ValueError,LookupError,TypeError,AttributeError,OSError,subprocess.SubprocessError) as e:
        print("Not accepted:",type(e).__name__,"inspect private files and CLI compatibility",file=sys.stderr)
        sys.exit(1)
