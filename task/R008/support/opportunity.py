"""Offline R008 cost accounting kernel. Private inputs only. No samples or model.
Windows adapter checks raw ledger and independently verifies every evidence flag.
One call to summarize() per authorized view, NOT a generic license to open a view.
"""
from collections import Counter, defaultdict
from math import isfinite
try:
    from .screen import CODES
except ImportError:
    from screen import CODES

NS = 1_000_000
GROUPS={"Z":(382,298),"Adapt":(47,34),"H":(739,397),"L":(419,200),"X":(64,4)}
VIEWS={"DISC":("Z","Adapt"),"HL":("H","L"),"MAIN":("Z","Adapt","H","L"),
       "ALL":tuple(GROUPS),**{g:(g,) for g in GROUPS}}
POSTURE=("C1","C2","C3","C4","C5","C6")
assert POSTURE == CODES

def need(ok, msg):
    if not ok:
        raise ValueError(msg)

def number(v):
    return type(v) is int and v>=0

def string(v):
    return type(v) is str and v.strip() and v==v.strip()

def union_ns(spans):
    end=None
    total=0
    for a,b in sorted(spans):
        need(number(a) and number(b) and a<=b,"invalid clock")
        total+=max(0,b-(a if end is None else max(a,end)))
        end=b if end is None else max(b,end)
    return total

def credit(windows, quantum_ns=0):
    """Per physical attempt: trimmed self minus expanded union of ALL other attempts.
    No credit for shared intervals, even with the same class. ns per attempt and raw union.
    Each item (attempt_key, start_ns, end_ns). Half-open intervals on one page clock.
    """
    need(number(quantum_ns),"invalid quantum")
    table={}
    for key,a,b in windows:
        need(string(key) and key not in table,"attempt key")
        need(number(a) and number(b) and b>=a,"invalid clock")
        table[key]=(a,b)
    ans={}
    q=quantum_ns
    for key,(a,b) in table.items():
        lo,hi=a+q,b-q
        overlap=[]
        if hi>lo:
            for other,(x,y) in table.items():
                if other==key:
                    continue
                left,right=max(x-q,lo),min(y+q,hi)
                if right>left:
                    overlap.append((left,right))
        ans[key]=max(0,hi-lo)-union_ns(overlap)
    total=union_ns(table.values())
    need(sum(ans.values())<=total,"credit > union")
    return ans,total

def fields(obj,names):
    need(type(obj) is dict and set(obj)==set(names.split()),"missing/extra field")

def parse(p):
    fields(p,"page source group part scan_ns wall_ns clock_ok quantum_ns crops windows")
    need(string(p["page"]) and string(p["source"]) and p["group"] in GROUPS,"identity")
    need(p["part"] in ("first","cont") and type(p["clock_ok"]) is bool,"part/clock flag")
    for k in ("scan_ns","wall_ns","quantum_ns"):
        need(p[k] is None or number(p[k]),k)
    need(p["wall_ns"]!=0 and p["scan_ns"]!=0,"zero wall or screen timer")
    need(type(p["crops"]) is list and type(p["windows"]) is list,"input grain")
    slots={}
    for item in p["crops"]:
        fields(item,"slot code clean")
        k=item["slot"]
        need(string(k) and k not in slots,"repeated slot")
        need(item["code"] in (*CODES,"UNKNOWN","OTHER") and type(item["clean"]) is bool,"slot class")
        slots[k]=item
    owners=defaultdict(list)
    tasks=[]
    for w in p["windows"]:
        fields(w,"attempt slot start_ns end_ns")
        if w["slot"] is not None:
            need(w["slot"] in slots,"dangling owner")
            owners[w["slot"]].append(w["attempt"])
        tasks.append((w["attempt"],w["start_ns"],w["end_ns"]))
    plain,total=credit(tasks,0)
    if not p["clock_ok"]:
        return {},total
    need(number(p["quantum_ns"]) and number(p["wall_ns"]) and total<=p["wall_ns"]
         and all(end<=p["wall_ns"] for _,_,end in tasks),
         "page clock completeness/containment")
    robust,_=credit(tasks,p["quantum_ns"])
    result={}
    for k,item in slots.items():
        if not item["clean"]:
            continue
        need(len(owners[k])==1,"clean slot requires one attempt")
        key=owners[k][0]
        result[k]=(plain[key],robust[key])
    return result,total

def check_inventory(pages,view):
    need(view in VIEWS,"view")
    counts=Counter()
    sources={}
    ids=set()
    parts=Counter()
    crops=Counter()
    for p in pages:
        g=p["group"]
        need(g in VIEWS[view] and p["page"] not in ids,"wrong group/duplicate page")
        ids.add(p["page"])
        need(sources.setdefault(p["source"],g)==g,"cross-group source")
        counts[g]+=1
        parts[p["part"]]+=1
        crops[p["part"]]+=len(p["crops"])
    ns=Counter(sources.values())
    for g in VIEWS[view]:
        need((counts[g],ns[g])==GROUPS[g],"incomplete page/source inventory")
    if view=="ALL":
        need(parts==Counter(first=138,cont=1513) and crops==Counter(first=1124,cont=29453),
             "full-02 segment totals differ")
    return dict(pages=len(ids),sources=len(sources),crops=sum(crops.values()))

def summarize(pages):
    # For discovery call ONLY with Z+Adapt. No identity/row fields in output.
    groups={}
    seen=set()
    per_source=defaultdict(lambda:defaultdict(Counter))
    cost=Counter()
    labels=Counter()
    totals=Counter()
    for p in pages:
        earns,union=parse(p)
        need(p["page"] not in seen,"duplicate page")
        seen.add(p["page"])
        s=p["source"]
        need(groups.setdefault(s,p["group"])==p["group"],"source split")
        if p["scan_ns"] is None:
            totals["missing_screen"]+=1
        if p["wall_ns"] is None:
            totals["missing_wall"]+=1
        totals["wall"]+=p["wall_ns"] or 0
        totals["unknown_clock_pages"]+=int(not p["clock_ok"])
        totals["union_known"]+=union
        cost[s]+=p["scan_ns"] or 0
        hits=set()
        for item in p["crops"]:
            code=item["code"]
            labels[code]+=1
            if code not in CODES:
                continue
            c=per_source[code][s]
            hits.add(code)
            c["n"]+=1
            c["clean"]+=int(item["clean"])
            if item["slot"] in earns:
                a,b=earns[item["slot"]]
                c.update(timed=1,raw=a,robust=b)
        for code in hits:
            per_source[code][s]["pages"]+=1
    need(seen,"empty view")
    rows=[]
    for code in CODES:
        sub=per_source[code]
        acc=Counter()
        for item in sub.values():
            acc.update(item)
        n=acc["n"]
        # Net is a planning scenario, never observed speed. All pages pay screening.
        f=sum(cost.values())
        measured=not totals["missing_screen"] and acc["timed"]>0
        v=acc["robust"]
        scenarios,robust_scenarios={},{}
        for pct in (50,75,100):
            for c in (5,10,25):
                name=f"p{pct}_c{c}"
                scenarios[name]=robust_scenarios[name]=None
                if measured:
                    # Integer hundredths of ns until the final unit conversion.
                    gain=pct*v-100*(f+c*NS*n)
                    largest=max(pct*sub.get(s,{}).get("robust",0)
                                -100*(c*NS*sub.get(s,{}).get("n",0)+cost[s]) for s in groups)
                    scenarios[name]=gain/(100*NS)
                    robust_scenarios[name]=(gain-max(0,largest))/(100*NS)
        rows.append(dict(code=code,hits=n,pages=acc["pages"],sources=len(sub),
                         clean=acc["clean"],timed=acc["timed"],
                         timed_sources=sum(t["timed"]>0 for t in sub.values()),
                         earning_sources=sum(t["robust"]>0 for t in sub.values()),
                         largest_share=max((t["robust"] for t in sub.values()),default=0)/v if v else None,
                         coverage=acc["timed"]/n if n else None,
                         raw_exclusive_ms=acc["raw"]/NS if acc["timed"] else None,
                         W_ms=v/NS if acc["timed"] else None,
                         break_even_ms=(.75*v-f)/n/NS if measured else None,
                         ideal_break_even_ms=(v-f)/n/NS if measured else None,
                         max_screen_per_crop_ms=(.75*v-10*NS*n)/sum(labels.values())/NS if measured else None,
                         net_ms=scenarios["p75_c10"],robust_ms=robust_scenarios["p75_c10"],
                         scenarios_ms=scenarios,robust_scenarios_ms=robust_scenarios))
    return dict(pages=len(seen),sources=len(groups),crops=sum(labels.values()),
                counts={k:labels[k] for k in (*CODES,"UNKNOWN","OTHER")},
                incomplete_clock_pages=totals["unknown_clock_pages"],
                union_of_known_intervals_ms=totals["union_known"]/NS,
                screen_ms=sum(cost.values())/NS if not totals["missing_screen"] else None,
                wall_ms=totals["wall"]/NS if not totals["missing_wall"] else None,rows=rows)

def eligible(r,minimum):
    return (r["coverage"] is not None and r["coverage"]>=.90 and
            r["earning_sources"]>=minimum and r["robust_ms"] is not None and
            isfinite(r["robust_ms"]) and r["robust_ms"]>0)

def select_discovery(summary, *, reconciled, screen_verified):
    """Call on the checked discovery summary only, before opening H,L,X.
    Returns the one locked proposal or an explicit diagnostic. Cannot authorize rollout.
    """
    rows=summary["rows"]
    need(sorted(r["code"] for r in rows)==list(CODES),"candidate set")
    valid=(reconciled is True and screen_verified is True and
           summary["pages"]==429 and summary["sources"]==332 and
           summary["screen_ms"] is not None and summary["wall_ms"] is not None and
           summary["crops"]>0 and summary["counts"]["UNKNOWN"]*20<=summary["crops"])
    passed=sorted((r for r in rows if valid and eligible(r,20)),
                  key=lambda r:(-r["robust_ms"],-r["earning_sources"],r["code"]))
    if passed:
        return dict(status="LOCKED",pick=passed[0]["code"],order=[r["code"] for r in passed])
    freq=sorted((r for r in rows if r["hits"]),key=lambda r:(-r["sources"],-r["hits"],r["code"]))
    return dict(status="NO_PICK",pick=None,order=[],diagnostic=freq[0]["code"] if freq else None)


def evaluate_holdout(lock, hl, main, *, reconciled, screen_verified, controls_passed):
    """Use one pre-locked discovery choice. No substitution with the runner-up."""
    if lock["status"]!="LOCKED":
        return "NO_PICK"
    code=lock["pick"]
    need(code in CODES and lock["order"][0]==code,"bad selection lock")
    if not all(x is True for x in (reconciled,screen_verified,controls_passed)):
        return "HOLD"
    for view,size in ((hl,(1158,597)),(main,(1587,929))):
        need((view["pages"],view["sources"])==size,"wrong confirmation view")
        need(sorted(row["code"] for row in view["rows"])==list(CODES),"candidate set")
        row=next(r for r in view["rows"] if r["code"]==code)
        if (view["wall_ms"] is None or view["screen_ms"] is None or not view["crops"]
            or view["counts"]["UNKNOWN"]*20>view["crops"] or not eligible(row,30)):
            return "HOLD"
    return "PROPOSE_PILOT"
