"""Evaluate frozen S0 and threshold-only S1 on the synthetic dev/held-out corpus."""
from __future__ import annotations

import argparse
from collections import Counter
from io import BytesIO
import json
from pathlib import Path
import sys

from PIL import Image

from scripts.r008.pixels import rgb_to_gray
from . import policy_s0, policy_v1, policy_v2, policy_open
from .common import read_jsonl, sha, text_ok, tight_vertical_box, write_json, write_jsonl
from .recog import Ledger, Recognizer
from .synthetic import line_quality


def arm_m(text, conf):
    if text_ok(text) and conf >= 0.5:
        return "accept", text
    return "abstain", None


def run(cases_path, model_dir, out, ledger_path=None, identity=None, binding=None,
        limit=None, run_tag="r1"):
    cases = read_jsonl(cases_path)
    if limit:
        cases = cases[:limit]
    ledger = Ledger(ledger_path, identity, binding) if ledger_path else None
    rec = Recognizer(model_dir, ledger)
    rows = []
    counts = Counter()
    by_split = {}
    for c in cases:
        path = Path(cases_path).parent / "images" / c["image"]
        with Image.open(path) as im:
            rgb_im = im.convert("RGB")
            rgb = rgb_im.tobytes()
            w, h = rgb_im.size
        gray = rgb_to_gray(rgb, w, h)
        screen = c["screen"]
        counts["cases"] += 1
        counts["screen_" + screen["code"]] += 1
        if screen["code"] != "C5":
            rows.append({"index": c["index"], "split": c["split"], "kind": c["kind"],
                         "screen": screen, "entered_c5": False})
            continue
        plan = policy_s0.segment(pixels=gray, w=w, h=h)
        dec = []
        rej = None
        if plan.boxes:
            for bi, (x0, y0, x1, y1) in enumerate(plan.boxes):
                crop = rgb_im.crop(tight_vertical_box(gray, w, h, (x0, y0, x1, y1)))
                buf = BytesIO()
                crop.save(buf, format="PNG")
                try:
                    out_i = rec.recognize(buf.getvalue(), kind="synthetic",
                                          ledger_key="synthetic|%s|%04d|line|%d"
                                                     % (run_tag, c["index"], bi),
                                          tag="line")
                    dec.append((out_i["text"], out_i["confidence"]))
                except Exception as exc:
                    rej = "model_" + type(exc).__name__
                    break
        if not plan.boxes:
            s0_dec = (None, plan.risk)
            v1_dec = (None, plan.risk)
            v2_dec = (None, plan.risk)
        elif rej:
            s0_dec = v1_dec = v2_dec = (None, rej)
        else:
            s0_dec = policy_s0.decide(plan, dec)
            v1_dec = policy_v1.decide(plan, dec)
            v2_dec = policy_v2.decide(plan, dec)
        open_dec = policy_open.decide(plan, dec) if plan.boxes and not rej else (None, plan.risk if not plan.boxes else rej)
        # M direct: one forward on the whole region.
        try:
            m = rec.recognize(path.read_bytes(), kind="synthetic",
                              ledger_key="synthetic|%s|%04d|whole"
                                         % (run_tag, c["index"]), tag="whole")
            m_state, m_text = arm_m(m["text"], m["confidence"])
        except Exception:
            m_state, m_text = "error", None
        q = line_quality(plan.boxes, [(x["box"][0], x["box"][1], x["box"][2], x["box"][3])
                                      for x in c["gt_lines"]]) if not c["negative"] else None
        row = {
            "index": c["index"], "split": c["split"], "kind": c["kind"],
            "negative": c["negative"], "screen": screen, "entered_c5": True,
            "text": c["text"], "plan": {"boxes": plan.boxes, "risk": plan.risk},
            "decoded": [{"text": t, "confidence": p} for t, p in dec],
            "s0": {"state": "accept" if s0_dec[0] is not None else "abstain",
                   "text": s0_dec[0], "reason": s0_dec[1]},
            "v1": {"state": "accept" if v1_dec[0] is not None else "abstain",
                   "text": v1_dec[0], "reason": v1_dec[1]},
            "v2": {"state": "accept" if v2_dec[0] is not None else "abstain",
                   "text": v2_dec[0], "reason": v2_dec[1]},
            "open": {"state": "accept" if open_dec[0] is not None else "abstain",
                     "text": open_dec[0], "reason": open_dec[1]},
            "M": {"state": m_state, "text": m_text},
            "line_quality": q,
        }
        for name in ("s0", "v1", "v2", "open"):
            if c["negative"]:
                counts[name + "_negative_c5_accept"] += int(row[name]["state"] == "accept")
                counts[name + "_negative_c5_reject"] += int(row[name]["state"] != "accept")
            else:
                counts[name + "_positive_c5_accept"] += int(row[name]["state"] == "accept")
                counts[name + "_positive_c5_correct"] += int(
                    row[name]["state"] == "accept" and row[name]["text"] == c["text"])
                counts[name + "_positive_c5_wrong"] += int(
                    row[name]["state"] == "accept" and row[name]["text"] != c["text"])
                counts[name + "_positive_c5_reject"] += int(row[name]["state"] != "accept")
        if c["negative"]:
            counts["M_negative_c5_accept"] += int(m_state == "accept")
        else:
            counts["M_positive_c5_accept"] += int(m_state == "accept")
            counts["M_positive_c5_correct"] += int(m_state == "accept" and m_text == c["text"])
        rows.append(row)
    report = {
        "schema": "hd.r009.synthetic.v1", "cases": len(cases), "counts": dict(counts),
        "model": {"model_dir": str(model_dir), "model_sha256": rec.info["model_sha256"],
                  "charset_sha256": rec.info["charset_sha256"],
                  "providers": rec.actual_providers},
        "scope": "synthetic only; no real document or teacher used",
    }
    write_json(out, report)
    write_jsonl(Path(out).with_suffix(".predictions.jsonl"), rows)
    return report


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cases", type=Path, required=True)
    p.add_argument("--model-dir", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--ledger", type=Path)
    p.add_argument("--identity")
    p.add_argument("--binding")
    p.add_argument("--limit", type=int)
    p.add_argument("--run-tag", default="r1")
    a = p.parse_args(argv)
    try:
        print("R009_SYNTHETIC_EVAL", json.dumps(
            run(a.cases, a.model_dir, a.out, a.ledger, a.identity, a.binding,
                a.limit, a.run_tag),
            ensure_ascii=False)[:1200])
        return 0
    except Exception as exc:
        print("R009_SYNTHETIC_EVAL_STOP", type(exc).__name__, str(exc)[:500], file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
