"""Reproducible paired development trial. No official annotations, no cloud."""
from __future__ import annotations
from argparse import ArgumentParser
from dataclasses import asdict
from pathlib import Path
from statistics import mean
import hashlib
import json
import os
import platform
import random
import subprocess
import time
import PIL
from PIL import Image, ImageDraw, ImageFont
from .engine import recognize, parse, POLICIES, rows_for, group_words


def digest(b):
    return hashlib.sha256(b).hexdigest()


def save(file, data):
    file.write_bytes((json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)+"\n").encode())


def edit(a, b):
    # Myers bit-vector Levenshtein over Unicode codepoints, unit substitution.
    if not a:
        return len(b)
    peq = {}
    for i,c in enumerate(a):
        peq[c] = peq.get(c,0) | (1 << i)
    pv, mv, dist = ~0, 0, len(a)
    top = 1 << (dist-1)
    for c in b:
        eq = peq.get(c,0)
        xv = eq | mv
        xh = ((((eq & pv) + pv) ^ pv) | eq)
        ph, mh = mv | ~(xh | pv), pv & xh
        dist += bool(ph & top) - bool(mh & top)
        ph = (ph << 1) | 1
        pv, mv = (mh << 1) | ~(xv | ph), ph & xv
    return dist


def loss(a,b):
    return edit(a,b) / max(1,len(a),len(b))


def document(kind, seed, font_file):
    # Synthetic ground truth is authored independently of the parser.
    rng = random.Random(seed)
    font = ImageFont.truetype(str(font_file),rng.choice([30,32,34]))
    page=Image.new("RGB",(1450,660),"white")
    d=ImageDraw.Draw(page)
    def put(x,y,s):
        d.text((x,y),s,fill="black",font=font)
    x,y = rng.randint(54,94),rng.randint(40,70)
    gap = rng.randint(64,77)
    lines = ["Weather station records", "Strong winds in May", "Rain fell before noon",
             "The river rose overnight", "Cloud cover was light", "No damage was found"]
    right = ["Field team notes", "Check the upper trail", "Inspect the north gate",
             "Replace worn tools", "Review the new maps", "Send the final report"]
    rng.shuffle(lines)
    rng.shuffle(right)
    if kind in ("one","two","staggered","dialogue","noisy"):
        for i, t in enumerate(lines):
            put(x,y+i*gap,t)
        if kind != "one":
            for i,t in enumerate(right):
                put(x+715,y+i*gap+(gap//2 if kind in ("staggered","dialogue","noisy") else 0),t)
        expected = "\n".join(lines+(right if kind!="one" else []))
        if kind=="dialogue":
            # Speaker turns in a chat transcript are meant to interleave.
            expected = "\n".join(t for pair in zip(lines,right) for t in pair)
        if kind=="noisy":
            page = page.resize((480,218)).rotate(0.7, resample=Image.Resampling.BICUBIC,fillcolor="white")
    elif kind=="wide":
        long = [a+" and "+b.lower()+" before the end of the day" for a,b in zip(lines,right)]
        for i,t in enumerate(long):
            put(x,y+i*gap,t)
        expected = "\n".join(long)
    elif kind=="table":
        content=[["Region","Cost","Units"]]+[
            [n,str(rng.randint(200,899)),str(rng.randint(300,899))]
            for n in ["North","South","East","West","Central"]]
        for i,row in enumerate(content):
            for off,s in zip([0,510,970],row):
                put(x+off,y+i*gap,s)
        expected = "<table>\n"+"\n".join("<tr><td>"+"</td><td>".join(r)+"</td></tr>"
                                          for r in content)+"\n</table>"
    else:
        raise ValueError(kind)
    return page, expected


def fontpath():
    names = [os.environ.get("HD_FONT",""),"C:/Windows/Fonts/arial.ttf",
             "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
             "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
             "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]
    if os.environ.get("HD_FONT") and not Path(names[0]).is_file():
        raise FileNotFoundError("HD_FONT must point at an existing TTF")
    for name in names:
        if Path(name).is_file():
            return Path(name)
    raise FileNotFoundError("Set HD_FONT to an existing local TrueType font")


def export_crops(im,spans,out,uid):
    mapping = []
    for i,row in enumerate(rows_for(spans)):
        for j,s in enumerate(group_words(row,im.width)):
            area = (max(0,s.x-7),max(0,s.y-5),min(im.width,s.right+7),min(im.height,s.y+s.h+5))
            cid = f"{uid}_{i:03}_{j:03}"
            path = out/(cid+".png")
            im.crop(area).save(path)
            mapping.append(dict(id=cid,box=area,ocr=s.text,sha256=digest(path.read_bytes())))
    return mapping


def summarize(records, before="both", after="stagger"):
    if not records or len({x["input_sha256"] for x in records}) != len(records):
        raise ValueError("Missing or duplicate pages")
    result = {"n":len(records),"comparison":[before,after]}
    for name in [*POLICIES,"oracle"]:
        result[name] = round(mean(x["loss"][name] for x in records),6)
    for tag in ["improved","regressed","unchanged","still_wrong","fixed","broken"]:
        result[tag] = []
    for row in records:
        a,b = (row["loss"][s] for s in (before,after))
        label = "improved" if b<a else "regressed" if b>a else "unchanged"
        result[label].append(row["id"])
        if a>0 and b==0:
            result["fixed"].append(row["id"])
        if a==0 and b>0:
            result["broken"].append(row["id"])
        if a>0 and b>0:
            result["still_wrong"].append(row["id"])
    return result


def run(out, seeds, challenge=False):
    out.mkdir(parents=True,exist_ok=False)
    for folder in ["images","crops","cases"]:
        (out/folder).mkdir()
    font=fontpath()
    cmd=os.environ.get("HEURISTICDOC_TESSERACT","tesseract")
    version=subprocess.check_output([cmd,"--version"],stderr=subprocess.STDOUT).decode().splitlines()[0]
    kinds=("one","wide","two","staggered","table")
    if challenge:
        kinds=("dialogue","noisy")
    trials=[]
    for n in range(seeds):
        for i,kind in enumerate(kinds):
            seed=(4900 if challenge else 2101)+n*10+i
            uid=f"{kind}-{seed}"
            im, expected=document(kind,seed,font)
            page=out/"images"/(uid+".png")
            im.save(page)
            start=time.perf_counter()
            words=recognize(page)
            ocr_ms=(time.perf_counter()-start)*1000
            predictions, traces, times = {}, {}, {}
            for policy in POLICIES:
                start=time.perf_counter()
                predictions[policy],traces[policy]=parse(words,im.width,policy)
                times[policy]=round((time.perf_counter()-start)*1000,3)
            # Labels enter only here; oracle cannot be selected at inference.
            losses={k:loss(expected,v) for k,v in predictions.items()}
            losses["oracle"]=min(losses.values())
            row=dict(id=uid,kind=kind,input_sha256=digest(page.read_bytes()),
                     target_sha256=digest(expected.encode()),loss=losses,
                     predictions_sha256={k:digest(v.encode()) for k,v in predictions.items()},
                     ocr_ms=round(ocr_ms,2),policy_ms=times)
            trials.append(row)
            save(out/"cases"/(uid+".json"),dict(**row,target=expected,predictions=predictions,
                 trace=traces,words=[asdict(x) for x in words],
                 crops=export_crops(im,words,out/"crops",uid)))
    summary=dict(scope="synthetic_development_only",metric="mean normalized Markdown Levenshtein (lower)",
                 engine=version,os=platform.system(),pillow=PIL.__version__,python=platform.python_version(),
                 font_sha256=digest(font.read_bytes()),source_sha256={p:digest(Path(__file__).with_name(p).read_bytes())
                                                                     for p in ["dev.py","engine.py"]},
                 seeds_per_kind=seeds,challenge=challenge,all=summarize(trials),
                 by_kind={k:summarize([t for t in trials if t["kind"]==k]) for k in kinds},
                 pages=trials)
    save(out/"summary.json",summary)
    print("Synthetic dev only. Lower is better.")
    for key,data in {"all":summary["all"],**summary["by_kind"]}.items():
        print(key, {k:data[k] for k in ["n",*POLICIES,"oracle"]})
    print("Review",out/"summary.json")


if __name__=="__main__":
    ap=ArgumentParser(description=__doc__)
    ap.add_argument("--out",type=Path,required=True)
    ap.add_argument("--seeds",type=int,default=4,choices=range(1,101),metavar="1..100")
    ap.add_argument("--challenge",action="store_true")
    args=ap.parse_args()
    run(args.out,args.seeds,args.challenge)
