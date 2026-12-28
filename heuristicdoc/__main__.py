"""Input is a single rendered page, or a flat directory of page images."""
from argparse import ArgumentParser
from dataclasses import asdict
from pathlib import Path
import hashlib
import json
import time
from PIL import Image
from .engine import recognize, parse, POLICIES


def main():
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("input",type=Path)
    cli.add_argument("--out",type=Path,required=True)
    cli.add_argument("--lang",default="eng")
    cli.add_argument("--psm",type=int,default=6)
    cli.add_argument("--policy",choices=POLICIES,default="both")
    args = cli.parse_args()
    pages = sorted(args.input.iterdir()) if args.input.is_dir() else [args.input]
    pages = [x for x in pages if x.suffix.lower() in (".png",".jpeg",".jpg",".webp",".bmp") and x.is_file()]
    if not pages or len({x.stem.casefold() for x in pages}) != len(pages):
        cli.error("Supply rendered pages with unique stems")
    args.out.mkdir(parents=True,exist_ok=False)
    for sub in ["md", "trace"]:
        (args.out/sub).mkdir()
    for image in pages:
        start = time.perf_counter()
        with Image.open(image) as im:
            w,h=im.size
        spans = recognize(image,args.lang,args.psm)
        md,events = parse(spans,w,args.policy)
        (args.out/"md"/(image.stem+".md")).write_bytes((md+"\n").encode())
        audit = dict(page_sha256=hashlib.sha256(image.read_bytes()).hexdigest(),
                     width=w,height=h,lang=args.lang,psm=args.psm,policy=args.policy,
                     words=[asdict(s) for s in spans],events=events,
                     latency_ms=round((time.perf_counter()-start)*1000,2))
        (args.out/"trace"/(image.stem+".json")).write_text(
            json.dumps(audit,ensure_ascii=False,indent=2),encoding="utf8")
    print("Pages:",len(pages),"predictions:",args.out/"md")
if __name__=="__main__":
    main()
