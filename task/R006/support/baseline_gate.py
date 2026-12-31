"""Cross-check an immutable private P0R trace index against the reviewed official input set.
Inputs are issued separately by the pre-registration, capture and scoring jobs.
No GPU, labels, network, model calls or score estimation.
"""
from __future__ import annotations
import argparse
from collections import Counter
from pathlib import Path
import sys
from omni_plan import N,GT,REV,encode
from repair_contract import (require,sha,digest,load,check_page,check_empty_proof,HISTORICAL)
from rocm_score import save

def check(a):
    lock=load(a.lockfile,a.lock)
    plan=load(a.manifest,lock["manifest_sha256"])
    trial=load(a.trial,lock["trial_sha256"])
    trial_plan=load(a.trial_plan,trial["plan_sha256"])
    official=load(a.card,a.card_lock)
    require(len(plan)==N and len({p["uid"] for p in plan})==N,"page inventory")
    require(lock["phase"]=="full" and all(digest(lock[k]) for k in
        ("model_sha256","config_sha256","run_id","manifest_sha256","trial_sha256","gate_sha256")),"lock")
    require(trial["scope"]=="five_cases_only" and trial["checked"]==5 and trial["phase"]=="five"
        and trial["first_pass_ok"]+trial["verified_empty"]+trial["recovered"]==5,"invalid trial")
    require(trial_plan["phase"]=="five" and trial_plan["run_id"]!=lock["run_id"],"trial reused")
    for key in ("config_sha256","model_sha256"):
        require(lock[key]==trial_plan[key]==trial[key],"changed after five-case run")
    five=trial_plan["pages"]
    require(len(five)==5 and Counter(p["issue"] for p in five.values())==HISTORICAL,"case history")
    require(official["status"]=="REVIEWED" and official["arm"]=="P0R"
        and official["gate_sha256"]==lock["gate_sha256"],"wrong scorecard")
    scores,inputs=official["results"],official["inputs"]
    require(scores["page_count"]==inputs["pages"]==N and inputs["gt_sha256"]==GT
        and inputs["dataset_revision"]==REV,"scorecard coverage")
    require(set(scores["six_metrics"])=={"overall","text_edit","order_edit","cdm","teds","teds_s"},
            "missing metric")
    require(not a.root.is_symlink(),"invalid trace root")
    index=load(a.root/"index.json",a.seal)
    require(set(index)=={p["uid"] for p in plan} and set(five)<=set(index),"cohort drift")
    files,empty={},{}
    first,focus=Counter(),Counter()
    for ref in plan:
        uid=ref["uid"]
        require(digest(uid) and sha(("page\0"+ref["name"]).encode())==uid,"invalid UID")
        folder=a.root/uid
        require(not folder.is_symlink() and folder.resolve().parent==a.root.resolve(),"linked trace")
        row=load(folder/"trace.json",index[uid])
        case=check_page(lock,uid,ref,folder,row,pending_judgment=True)
        require(row["all_regions_accounted"] is True and row["omitted_regions"]==[]
             and row["errors"]==[] and type(row["attempts"]) is int and row["attempts"]==1,"incomplete page")
        key=Path(ref["name"]).stem+".md"
        require(key not in files,"duplicate MD stem")
        files[key]=row["md_sha256"]
        first[case]+=1
        if row["terminal"]=="natural_empty":
            empty[uid]=row
        if uid in five:
            require(ref["split"]=="X" and ref["image_sha256"]==five[uid]["image_sha256"]
                  and case in ("OK",five[uid]["issue"]),"historical case drift")
            focus[case]+=1
    if empty or a.empty_proof or a.empty_lock:
        check_empty_proof(a.empty_proof,a.empty_lock,a.root,a.seal,index,empty)
    require(len(empty)==inputs["empty"] and sha(encode(files))==inputs["predictions_sha256"],
            "scorer predictions differ from sealed P0R")
    require(inputs["fallback"]==N-first["OK"],"recovery count differs from run_stats")
    return dict(status="BASELINE_EVIDENCE_CHECKED",pages=N,unchanged_native=first["OK"],
          recovered_nonempty=N-first["OK"]-len(empty),verified_empty=len(empty),
          full_recheck=dict(focus),primary_outcomes=dict(first),card_sha256=a.card_lock,
          lock_sha256=a.lock,index_sha256=a.seal,empty_proof_sha256=a.empty_lock,
          note="Check capture provenance, independence and machine receipts separately.")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ("lockfile","trial","trial-plan","manifest","root","card","out"):
        p.add_argument("--"+k,type=Path,required=True)
    for k in ("lock","seal","card-lock"):
        p.add_argument("--"+k,required=True)
    p.add_argument("--empty-proof",type=Path)
    p.add_argument("--empty-lock")
    a=p.parse_args()
    try:
        save(a.out,check(a))
    except (OSError,ValueError,LookupError,TypeError,AttributeError) as exc:
        print("Baseline not accepted:",type(exc).__name__,file=sys.stderr)
        return 1
    print("Checked baseline evidence. Review machine provenance separately.")
    return 0
if __name__=="__main__":
    sys.exit(main())
