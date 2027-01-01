"""Untrained synthetic starting policy. The runner must add a real recognizer.
Only frozen C5 inputs reach this function. It never receives GT or teacher text.
"""
import math
import unicodedata as ud
from dataclasses import dataclass

@dataclass(frozen=True)
class Plan:
    boxes: tuple  # left, top, right, bottom; half open
    risk: str

def runs(indices,gap=0):
    a=[]
    for i in indices:
        if not a or i>a[-1][1]+gap:
            a.append([i,i+1])
        else:
            a[-1][1]=i+1
    return a

def segment(*,pixels,w,h):
    if type(w) is not int or type(h) is not int or not (8<=w<=4096 and 8<=h<=1024):
        return Plan((),"geometry")
    if type(pixels) is not bytes or len(pixels)!=w*h:
        return Plan((),"pixel_contract")
    lo,hi=min(pixels),max(pixels)
    if hi-lo<48:
        return Plan((),"contrast")
    mid=(lo+hi)//2
    m=pixels.translate(bytes([1])*(mid+1)+bytes(255-mid))
    row=[m.count(1,y*w,(y+1)*w) for y in range(h)]
    bands=runs((y for y,n in enumerate(row) if n>=max(2,(w+499)//500)),1)
    if len(bands) not in (2,3,4):
        return Plan((),"band_count")
    heights=[b-a for a,b in bands]
    if min(heights)<5 or max(heights)>2.1*min(heights):
        return Plan((),"imbalanced")
    if row[0]>1 or row[-1]>1:
        return Plan((),"edge")
    intervals=[]
    gaps=[]
    for (a,b),height in zip(bands,heights):
        mask=m[a*w:b*w]
        cols=[mask[x::w].count(1) for x in range(w)]
        ink=runs((x for x,z in enumerate(cols) if z))
        if not ink or any(z>=.82*w for z in row[a:b]):
            return Plan((),"long_rule")
        if ink[0][0]==0 or ink[-1][1]==w:
            return Plan((),"cut_edge")
        intervals.append((ink[0][0],ink[-1][1]))
        gaps.append([(u[1],v[0]) for u,v in zip(ink,ink[1:])
                     if v[0]-u[1]>=max(2*height,.10*w)])
    # Two aligned white gutters or one through multiple lines is suspicious.
    if any(len(g)>=2 for g in gaps):
        return Plan((),"cell_gutters")
    for i,g in enumerate(gaps):
        for u,v in g:
            if any(min(v,b)-max(u,a)>=.07*w for later in gaps[i+1:] for a,b in later):
                return Plan((),"shared_gutter")
    cuts=[0]+[(b+c)//2 for (_,b),(c,_) in zip(bands,bands[1:])]+[h]
    if any(row[t] or row[t-1] for t in cuts[1:-1]):
        return Plan((),"uncertain_cut")
    boxes=[]
    for i,(top,end) in enumerate(zip(cuts,cuts[1:])):
        # Keep all original columns, including faint outliers and trailing signs.
        if w>32*(end-top):
            return Plan((),"line_too_wide")
        boxes.append((0,top,w,end))
    return Plan(tuple(boxes),"propose")

def join_lines(lines):
    out=lines[0]
    for item in lines[1:]:
        left,right=out[-1],item[0]
        # Preserve the actual hyphen. V0 uses one ASCII space across Latin word breaks.
        sep=" " if left.isascii() and right.isascii() and left.isalnum() and right.isalnum() else ""
        out+=sep+item
    return out

def decide(plan,decoded):
    if not plan.boxes:
        return None,plan.risk
    if len(decoded)!=len(plan.boxes) or len(decoded) not in (2,3,4):
        return None,"missing_line"
    lines=[]
    for txt,p in decoded:
        if not isinstance(txt,str) or not txt.strip() or any(
                c=="\ufffd" or ud.category(c) in ("Cc","Cs") for c in txt):
            return None,"invalid_text"
        if type(p) not in (int,float) or not math.isfinite(p) or not 0<=p<=1:
            return None,"invalid_confidence"
        if any(c in txt for c in ("\\","$","^","_","|","∑","√","∫","=")):
            return None,"math_or_structure"
        if txt!=txt.strip() or txt.endswith(("-","\u00ad")):
            return None,"ambiguous_break"
        lines.append(txt)
    if len(set(lines))!=len(lines):
        return None,"duplicate_line"
    return join_lines(lines),"accept"
