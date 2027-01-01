"""Read-only, post-lock reconciliation of two paired arm traces. No OCR.
Per batch: send and backend must be independently sourced attempts with identical
opaque call/slot pairs. Only direct single-attempt, consumed baseline obligations
can prove an unambiguous replacement. Audit unpairable records separately.
"""
from collections import Counter

def require(ok,reason):
    if not ok: raise ValueError(reason)
def key(v):
    return type(v) is str and v and v==v.strip()

def calls(events):
    index={}
    for e in events:
        require(set(e)=={"call","slot"} and key(e["call"]) and key(e["slot"]),"event fields")
        require(e["call"] not in index,"duplicate call")
        index[e["call"]]=e["slot"]
    return index

def check(rows,*,t_send,t_backend,rm_send,rm_backend):
    t,m=calls(t_send),calls(rm_send)
    require(t==calls(t_backend) and m==calls(rm_backend),"controller / backend mismatch")
    require(not t.keys()&m.keys(),"attempt ids must be namespaced by arm and run")
    nt,nm=Counter(t.values()),Counter(m.values())
    seen=set()
    counts=Counter(dict(t_attempts=len(t),rm_attempts=len(m),net_calls=len(t)-len(m),
                        direct=0,accepted=0,verified_correct=0,unknown_reference=0,
                        verified_incorrect=0,other_net=0))
    for r in rows:
        require(set(r)==set("slot c5 paired sent_before_accept action producer consumed baseline_ok small_inputs truth".split()),
                "audit columns")
        slot=r["slot"]
        require(key(slot) and slot not in seen,"duplicate slot")
        seen.add(slot)
        require(all(type(r[k]) is bool for k in ("c5","paired","sent_before_accept","consumed","baseline_ok")),
                "bad flags")
        decision=r["action"]
        require(decision in ("accept","fallback","bypass","failed","unpaired"),"decision")
        require(type(r["small_inputs"]) is int and 0<=r["small_inputs"]<=4,"small inputs")
        require(r["truth"] is None or type(r["truth"]) is bool,"truth")
        if not r["c5"]:
            require(r["small_inputs"]==0 and decision not in ("accept","fallback"),"out of scope")
        credit=0
        if decision=="accept":
            counts["accepted"]+=1
            require(r["producer"]=="RM" and 2<=r["small_inputs"]<=4,"wrong producer")
            require(nm[slot]==0 and not r["sent_before_accept"],"shadow teacher call")
            if r["paired"] and r["consumed"] and r["baseline_ok"] and nt[slot]==1:
                credit=1
                counts["direct"]+=1
                name="unknown_reference" if r["truth"] is None else (
                     "verified_correct" if r["truth"] else "verified_incorrect")
                counts[name]+=1
        else:
            require(r["producer"] in ("T",None),"unknown producer")
            require(r["truth"] is None,"truth reserved for accepted student outputs")
            if decision=="fallback":
                require(nm[slot]>=1 and r["producer"]=="T","fallback was not executed")
        counts["other_net"]+=nt[slot]-nm[slot]-credit
    require(seen and (nt.keys() | nm.keys())<=seen,"unmapped events")
    require(counts["direct"]+counts["other_net"]==counts["net_calls"],"mass balance")
    counts["slots"]=len(seen)
    counts["unverified_accept"]=counts["accepted"]-counts["direct"]
    return dict(counts)
