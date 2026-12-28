"""Paired synthetic trial. Always keeps partial evidence and fails closed on backend errors."""
from argparse import ArgumentParser
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip()


def invoke(log, *args):
    with log.open("xb") as f:
        result=subprocess.run([sys.executable,*map(str,args)],cwd=ROOT,stdout=f,stderr=subprocess.STDOUT)
    print(log.name,result.returncode)
    return result.returncode


def save(p,value):
    p.write_text(json.dumps(value,indent=2,ensure_ascii=False,allow_nan=False)+"\n",encoding="utf-8")


def safe_rec(r):
    info={k:r[k] for k in ["versions", "device_id_requested","model_sha256","charset_sha256",
                            "crop_count","exit_code","text_disagreements"] if k in r}
    info["providers"]={}
    for mode,p in r["providers"].items():
        info["providers"][mode]=({"status":"failed_local_logs_only"} if "error" in p else
             {k:p[k] for k in ["target","audit","p50_run_ms","p95_run_ms","trace_sha256"]})
    return info


def run(tag, device, cpu, skip_rec, model_dir):
    if not re.fullmatch(r"r[0-9]{3,5}[a-z]?",tag):
        raise ValueError("Use rNNN, optionally followed by a single lowercase letter.")
    folder, public = ROOT/"runs"/tag, ROOT/"reports"/tag
    if folder.exists() or public.exists():
        raise FileExistsError("Select a new round, never overwrite an old one")
    if not skip_rec and not cpu and (os.name != "nt" or device is None or device < 0):
        raise ValueError("Windows comparison requires an explicit DXGI --device-id")
    if git("status","--porcelain","--untracked-files=normal"):
        raise ValueError("Commit reviewed changes or use a clean worktree before measuring")
    commit=git("rev-parse","HEAD")
    os.environ["OMP_THREAD_LIMIT"]="1"
    folder.mkdir(parents=True)
    public.mkdir(parents=True)
    card=dict(round=tag,measured_commit=commit,scope="synthetic_development_only",
              mode="tesseract_only" if skip_rec else "ort_cpu" if cpu else "ort_cpu_vs_dml",
              platform=platform.system(),steps={},status="incomplete")
    report=public/"trial.json"
    save(report,card)
    steps=card["steps"]
    steps["tests"]=invoke(folder/"tests.log","-B","-m","unittest","discover","-s","tests","-v")
    if steps["tests"]:
        save(report,card)
        return 1
    for name in ("dev","stress"):
        source=folder/name
        steps[name]=invoke(folder/(name+".log"),"-m","heuristicdoc.dev","--out",source,
                           *(["--challenge"] if name=="stress" else []))
        if steps[name]:
            save(report,card)
            continue
        summary=json.loads((source/"summary.json").read_bytes())
        save(public/(name+".json"),summary)
        if skip_rec:
            continue
        lock=model_dir/"model.json"
        if not lock.is_file():
            steps[name+"_model_missing"]=1
            save(report,card)
            continue
        info=json.loads(lock.read_bytes())
        rec=source/"rec.json"
        steps[name+"_rec"]=invoke(folder/(name+"_rec.log"),"scripts/rec_dml.py",
             "--model",model_dir/"inference.onnx","--charset",model_dir/"ppocrv5_dict.txt",
             "--model-sha256",info["model_sha256"],"--charset-sha256",info["charset_sha256"],
             "--input",source/"crops","--output",rec,"--provider","cpu" if cpu else "both",
             "--device-id",str(device or 0))
        if rec.exists():
            save(public/(name+"_profile.json"),safe_rec(json.loads(rec.read_bytes())))
            steps[name+"_replay"]=invoke(folder/(name+"_replay.log"),"-m","heuristicdoc.replay",
              "--dev",source,"--rec",rec,"--out",source/"replay")
            result=source/"replay"/"summary.json"
            if result.is_file():
                save(public/(name+"_replay.json"),json.loads(result.read_bytes()))
        save(report,card)
    if git("rev-parse","HEAD")!=commit or git("status","--porcelain","--untracked-files=no"):
        steps["tracked_tree_changed"]=1
    card["status"]="needs_investigation" if any(steps.values()) else "needs_review"
    card["files"]={f.name:digest(f) for f in public.glob("*.json") if f!=report}
    save(report,card)
    print(card["status"],report)
    return int(any(steps.values()))


if __name__=="__main__":
    p=ArgumentParser(description=__doc__)
    p.add_argument("--round",required=True)
    p.add_argument("--device-id",type=int)
    p.add_argument("--models",type=Path,default=ROOT/"models"/"ocrv5")
    option=p.add_mutually_exclusive_group()
    option.add_argument("--cpu-only",action="store_true")
    option.add_argument("--skip-rec",action="store_true",help="Explicit synthetic Tesseract-only fallback")
    args=p.parse_args()
    sys.exit(run(args.round,args.device_id,args.cpu_only,args.skip_rec,args.models.resolve()))
