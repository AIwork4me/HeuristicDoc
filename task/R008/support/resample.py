"""Paired sensitivity analysis. Call after verifying the discovery lock only."""
from collections import defaultdict
from random import Random
try:
    from .opportunity import NS, CODES, GROUPS, parse, need
except ImportError:
    from opportunity import NS, CODES, GROUPS, parse, need

def _quantile(sorted_values, q):
    idx=(len(sorted_values)-1)*q
    k=int(idx)
    return sorted_values[k]+(idx-k)*(sorted_values[min(k+1,len(sorted_values)-1)]-sorted_values[k])

def _ci(values, draws):
    xs=sorted(values)
    return dict(valid=len(xs),invalid=draws-len(xs),
                interval_ms=[_quantile(xs,k) for k in (.025,.975)] if xs else None)

def paired(pages,order,draws=2000,seed=20270101):
    """Bootstrap fixed top two in DISC order on a caller-verified, complete view.
    Units within each source are quarter ns. No rank selection inside replicates.
    """
    if not order:
        return None
    codes=order[:2]
    need(len(codes)==len(set(codes)) and all(c in CODES for c in codes),"bad candidate order")
    strata=defaultdict(dict)
    seen=set()
    groups={}
    for p in pages:
        g,s=p["group"],p["source"]
        need(p["page"] not in seen and groups.setdefault(s,g)==g,"invalid bootstrap unit")
        seen.add(p["page"])
        earnings,_=parse(p)
        if p["scan_ns"] is None:
            return dict(reason="missing full screening cost",draws=draws,seed=seed,
                        estimates={k:_ci([],draws) for k in codes},difference=None)
        # One source, both candidates. Even pages with no hits incur full screening.
        a=strata[g].setdefault(s,[0,0,0,0])
        for i in range(len(codes)):
            a[i]-=4*p["scan_ns"]
        for item in p["crops"]:
            if item["code"] not in codes:
                continue
            i=codes.index(item["code"])
            a[i]-=40*NS
            if item["slot"] in earnings:
                a[i]+=3*earnings[item["slot"]][1]
                a[i+2]+=1
    need(seen and type(draws) is int and draws>0,"no bootstrap data")
    rng=Random(seed)
    pools=[[strata[g][s] for s in sorted(strata[g])] for g in GROUPS if g in strata]
    values={k:[] for k in codes}
    differences=[]
    for _ in range(draws):
        g1=g2=t1=t2=0
        for pool in pools:
            for _ in range(len(pool)):
                a,b,c,d=pool[rng.randrange(len(pool))]
                g1+=a
                g2+=b
                t1+=c
                t2+=d
        if t1:
            values[codes[0]].append(g1/(4*NS))
        if t2:
            values[codes[1]].append(g2/(4*NS))
        if t1 and t2:
            differences.append((g1-g2)/(4*NS))
    return dict(draws=draws,seed=seed,order=codes,estimates={k:_ci(xs,draws) for k,xs in values.items()},
                difference=_ci(differences,draws) if len(codes)==2 else None)
