"""C/D offline inference for real C5 crops. The process reads only c5_work.jsonl."""
from __future__ import annotations

import argparse
from io import BytesIO
import json
from pathlib import Path
import sys

from PIL import Image

from scripts.r008.pixels import rgb_to_gray
from . import policy_s0, policy_v1, policy_open
from .common import read_jsonl, sha, text_ok, tight_vertical_box, write_json, write_jsonl
from .recog import Ledger, Recognizer


def equal_slices(pixels, w, h):
    lo, hi = min(pixels), max(pixels)
    if hi - lo < 48:
        return None
    mid = (lo + hi) // 2
    m = pixels.translate(bytes([1]) * (mid + 1) + bytes(255 - mid))
    row = [m.count(1, y * w, (y + 1) * w) for y in range(h)]
    gaps = []
    active = [y for y, n in enumerate(row) if n >= max(2, (w + 499) // 500)]
    for y in active:
        if not gaps or y > gaps[-1][1] + 2:
            gaps.append([y, y + 1])
        else:
            gaps[-1][1] = y + 1
    n = len(gaps)
    if n not in (2, 3, 4):
        return None
    return [(0, round(i * h / n), w, round((i + 1) * h / n)) for i in range(n)]


def arm_m(text, conf):
    return ("accept", text) if text_ok(text) and conf >= 0.5 else ("abstain", None)


def run(work_path, model_dir, out, version, *, ledger_path=None, identity=None,
        binding=None, msplit=True, limit=None):
    work = read_jsonl(work_path)
    if limit:
        work = work[:limit]
    policy = policy_s0 if version == "s0" else policy_v1
    ledger = Ledger(ledger_path, identity, binding) if ledger_path else None
    rec = Recognizer(model_dir, ledger)
    rows = []
    counts = {"slots": 0, "rm_accept": 0, "rm_abstain": 0, "rm_error": 0,
              "m_accept": 0, "msplit_accept": 0, "rm_open_accept": 0,
              "model_inputs": 0, "errors": 0}
    for item in work:
        image_path = Path(work_path).parent / "crops" / item["image"]
        raw = image_path.read_bytes()
        with Image.open(BytesIO(raw)) as im:
            rgb_im = im.convert("RGB")
            rgb = rgb_im.tobytes()
            w, h = rgb_im.size
        gray = rgb_to_gray(rgb, w, h)
        base = item["page"][:16] + "|" + item["slot"][:16]
        plan = policy.segment(pixels=gray, w=w, h=h)
        decoded = []
        line_error = None
        if plan.boxes:
            for bi, box in enumerate(plan.boxes):
                x0, y0, x1, y1 = box
                crop = rgb_im.crop(tight_vertical_box(gray, w, h, box))
                buf = BytesIO()
                crop.save(buf, format="PNG")
                try:
                    r = rec.recognize(buf.getvalue(), kind="regional",
                                      ledger_key="real|%s|rm|%s|%d" % (base, version, bi),
                                      tag="line")
                    decoded.append({"text": r["text"], "confidence": r["confidence"],
                                    "run_ms": r["run_ms"]})
                    counts["model_inputs"] += 1
                except Exception as exc:
                    line_error = type(exc).__name__
                    counts["errors"] += 1
                    break
        if plan.boxes and line_error is None:
            rm = policy.decide(plan, [(x["text"], x["confidence"]) for x in decoded])
            rm_open = policy_open.decide(plan, [(x["text"], x["confidence"]) for x in decoded])
            rm_state = "accept" if rm[0] is not None else "abstain"
            rm_text, rm_reason = rm
            open_state = "accept" if rm_open[0] is not None else "abstain"
            open_text, open_reason = rm_open
        elif line_error is not None:
            rm_state, rm_text, rm_reason = "error", None, "model_" + line_error
            open_state, open_text, open_reason = "error", None, "model_" + line_error
        else:
            rm_state, rm_text, rm_reason = "abstain", None, plan.risk
            open_state, open_text, open_reason = "abstain", None, plan.risk
        # M direct: unified image norm, minimal validity only.
        try:
            mr = rec.recognize(raw, kind="whole", ledger_key="real|%s|m" % base, tag="whole")
            counts["model_inputs"] += 1
            m_state, m_text = arm_m(mr["text"], mr["confidence"])
            m_conf, m_error = mr["confidence"], None
        except Exception as exc:
            m_state, m_text, m_conf, m_error = "error", None, None, type(exc).__name__
            counts["errors"] += 1
        # Auxiliary equal-height slices using the pixel band count.
        ms_state, ms_text, ms_reason, ms_dec = "abstain", None, "not_run", []
        if msplit:
            boxes = equal_slices(gray, w, h)
            if boxes:
                for bi, (x0, y0, x1, y1) in enumerate(boxes):
                    crop = rgb_im.crop(tight_vertical_box(gray, w, h, (x0, y0, x1, y1)))
                    buf = BytesIO()
                    crop.save(buf, format="PNG")
                    try:
                        r = rec.recognize(buf.getvalue(), kind="equal",
                                          ledger_key="real|%s|msplit|%d" % (base, bi),
                                          tag="line")
                        ms_dec.append({"text": r["text"], "confidence": r["confidence"],
                                       "run_ms": r["run_ms"]})
                        counts["model_inputs"] += 1
                    except Exception as exc:
                        ms_reason = "model_" + type(exc).__name__
                        counts["errors"] += 1
                        break
                if ms_reason == "not_run":
                    from .policy_s0 import Plan
                    decision = policy.decide(Plan(tuple(boxes), "equal"),
                                             [(x["text"], x["confidence"]) for x in ms_dec])
                    ms_state = "accept" if decision[0] is not None else "abstain"
                    ms_text, ms_reason = decision
            else:
                ms_reason = "band_count"
        counts[{"rm_accept": "rm_accept", "rm_abstain": "rm_abstain",
                "rm_error": "rm_error"}.get("rm_" + rm_state, "rm_abstain")] += 1
        counts["m_accept"] += int(m_state == "accept")
        counts["msplit_accept"] += int(ms_state == "accept")
        counts["rm_open_accept"] += int(open_state == "accept")
        rows.append({
            "slot": item["slot"], "page": item["page"], "source": item["source"],
            "group": item["group"], "version": version,
            "plan": {"boxes": plan.boxes, "risk": plan.risk},
            "decoded": decoded,
            "arms": {
                "R": {"state": "abstain", "text": None, "reason": plan.risk or "rule_only"},
                "M": {"state": m_state, "text": m_text, "confidence": m_conf,
                      "reason": m_error},
                "RM": {"state": rm_state, "text": rm_text, "reason": rm_reason},
                "RM_open": {"state": open_state, "text": open_text, "reason": open_reason},
                "M_split": {"state": ms_state, "text": ms_text, "reason": ms_reason,
                            "decoded": ms_dec},
            },
            "image_sha256": sha(raw),
            "width": w, "height": h,
        })
        counts["slots"] += 1
    report = {"schema": "hd.r009.predict.v1", "version": version, "slots": len(rows),
              "counts": counts,
              "model": {"model_sha256": rec.info["model_sha256"],
                        "charset_sha256": rec.info["charset_sha256"],
                        "providers": rec.actual_providers},
              "msplit": msplit, "limit": limit}
    write_jsonl(out, rows)
    write_json(Path(out).with_suffix(".summary.json"), report)
    return report


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--work", type=Path, required=True)
    p.add_argument("--model-dir", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--version", choices=("s0", "v1"), default="s0")
    p.add_argument("--ledger", type=Path)
    p.add_argument("--identity")
    p.add_argument("--binding")
    p.add_argument("--no-msplit", action="store_true")
    p.add_argument("--limit", type=int)
    a = p.parse_args(argv)
    try:
        rep = run(a.work, a.model_dir, a.out, a.version, ledger_path=a.ledger,
                  identity=a.identity, binding=a.binding, msplit=not a.no_msplit,
                  limit=a.limit)
        print("R009_PREDICT", json.dumps(rep["counts"], ensure_ascii=False))
        return 0
    except Exception as exc:
        print("R009_PREDICT_STOP", type(exc).__name__, str(exc)[:500], file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
