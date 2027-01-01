"""Arithmetic cross-check, never an inference launcher or an authorization token."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
import paired

FLAGS = ("lineage_checked","ledger_reconciled","baseline_trusted","pr9_verified",
         "scorer_ready","budget_locked","scope_locked","isolation_verified",
         "recovery_frozen","C_first_sealed","C_final_sealed","C_final_safe",
         "policy_consistent","dev_protected","S_before_real","D0_complete")
NUM = ("S_sources","S_positive","S_negative","S_correct","S_taken","S_bad_accepts",
       "S_critical","S_risk_unknown","D0_T_calls","D0_H_calls","D0_rescues",
       "D0_technical_failures","D0_new_critical","D0_unresolved_new_risk")
def fingerprint(raw):
    return hashlib.sha256(raw).hexdigest()
def check(facts,manifest,rows):
    problems=[]
    def verify(ok,item):
        if not ok:
            problems.append(item)
    paired.require(isinstance(facts,dict) and set(facts)==set(FLAGS+NUM+("manifest_sha256","rows_sha256")),"field set mismatch")
    paired.require(all(type(facts[x]) is int and facts[x]>=0 for x in NUM),"bad counts")
    paired.require(all(type(facts[x]) is bool for x in FLAGS),"bad boolean")
    paired.require(facts["rows_sha256"]==fingerprint(rows),"D0 evidence changed")
    all_data=paired.evaluate(manifest,facts["manifest_sha256"],rows,"D","ALL")
    keys=paired.csv_rows(manifest,paired.KEY)
    pages=paired.csv_rows(rows,paired.FIELDS)
    subset=[p for p in pages if p[2] in ("H","L")]
    hl=paired.metrics([p for p in subset if p[3]=="1"])
    verify(Counter(p[2] for p in keys)==Counter(X=64,Adapt=47,Z=382,H=739,L=419),"split counts")
    verify(len({k[1] for k in keys})==933,"source count")
    for option in FLAGS:
        verify(facts[option],option)
    verify((facts["S_sources"],facts["S_positive"],facts["S_negative"])==(120,60,60),"S provenance/size")
    verify(30<=facts["S_correct"]<=facts["S_taken"]<=60 and 100*facts["S_correct"]>=95*facts["S_taken"],"S success")
    for item in ("S_bad_accepts","S_critical","S_risk_unknown","D0_rescues","D0_technical_failures","D0_new_critical","D0_unresolved_new_risk"):
        verify(facts[item]==0,item)
    for label,part in [("all",all_data["taken"]),("HL",hl)]:
        verify(part["pages"]>0 and part["strict_success_pages"]*100>=95*part["pages"],label+":quality")
        verify(not(part["critical_pages"] or part["critical_unknown"]),label+":critical")
        verify(not any(n for k,n in part["teacher_to_hybrid"].items() if "?" in k),label+":unknown")
    verify(hl["sources_with_success"]>=30,"HL sources")
    verify(facts["D0_T_calls"]==1651 and facts["D0_H_calls"]==all_data["fallback_pages"]<1651,"V4 calls")
    speed=all_data["live_layout"]
    verify(speed["measured_pairs"]==1651 and (speed["net_saved_ms"] or 0)>0,"paired net savings")
    return dict(arithmetic_pass=not problems,failed=problems,HL_taken=hl,ALL=all_data)
def strict_obj(pairs):
    obj=dict(pairs)
    paired.require(len(obj)==len(pairs),"duplicate key")
    return obj
def main():
    p=argparse.ArgumentParser()
    for arg in ("facts","manifest","rows"):
        p.add_argument("--"+arg,type=Path,required=True)
    p.add_argument("--facts-sha256",required=True)
    a=p.parse_args()
    try:
        raw=a.facts.read_bytes()
        paired.require(fingerprint(raw)==a.facts_sha256,"facts digest mismatch")
        out=check(json.loads(raw.decode("utf-8-sig"),object_pairs_hook=strict_obj),a.manifest.read_bytes(),a.rows.read_bytes())
    except (OSError,ValueError,ArithmeticError,paired.csv.Error,TypeError):
        p.error("missing or malformed private evidence")
    print(json.dumps(out,allow_nan=False,indent=2))
    return 0 if out["arithmetic_pass"] else 3
if __name__=="__main__":
    sys.exit(main())
