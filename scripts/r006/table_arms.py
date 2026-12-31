"""R006 offline table arms: initial geometry-only P0/P2/A/B implementations."""
from __future__ import annotations

import copy
import hashlib
import io
from collections import Counter

from PIL import Image

from scripts.r005 import faults, judge, otsl, pixels, repair

ARMS = ("P0", "P2", "A", "B")
P2_PARAMS = {"skip_ruled": False, "clean_tol": 0.25, "min_gain": 0.4, "bad_tol": 0.4}
B_PARAMS = {"clean_tol": 0.25}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def _grid(otsl_text):
    parsed = otsl.from_otsl(otsl_text)
    cells = [c for row in parsed["grid"] for c in row]
    return judge.dense_from_cells(cells, parsed["n_rows"], parsed["n_cols"]), parsed


def _roundtrip(M):
    return otsl.to_otsl(faults.anchors(M))


def _row_texts(M, r):
    return [repair._txt(cell) for _c, _cs, cell in repair.row_anchors(M, r) if repair._txt(cell)]


def _rows_multiset(M):
    return Counter(tuple(_row_texts(M, r)) for r in range(len(M)) if _row_texts(M, r))


def _span_sig(M):
    out = Counter()
    for row in faults.anchors(M):
        for cell in row:
            if cell.get("rowspan", 1) == 0:
                continue
            if cell.get("colspan", 1) > 1 or cell.get("rowspan", 1) > 1:
                out[(cell.get("text", ""), cell.get("colspan", 1), cell.get("rowspan", 1))] += 1
    return out


def b_checks(M, N, ctx, clean_tol=0.25):
    """Independent geometry/ink/structure checks for a proposal (no glyph identity)."""
    reasons = []
    if len(ctx.get("bands") or []) != len(N):
        reasons.append("row_bands")
    if faults.text_units(M) != faults.text_units(N):
        reasons.append("text_units")
    if _span_sig(N) - _span_sig(M):
        reasons.append("new_spans")
    if _rows_multiset(M) != _rows_multiset(N):
        reasons.append("row_membership")
    for r, _row in enumerate(N):
        texts = _row_texts(N, r)
        cls = (ctx.get("clusters") or [])[r] if r < len(ctx.get("clusters") or []) else []
        if len(texts) != len(cls):
            reasons.append(f"clusters:{r}:{len(texts)}!={len(cls)}")
            continue
        if not texts:
            continue
        widths = [cl[1] - cl[0] for cl in cls]
        em = repair.fit_em(texts, widths)
        costs = repair._cell_costs(texts, cls, em)
        if any(c > repair._tol(t, clean_tol) for c, t in zip(costs, texts)):
            reasons.append(f"width:{r}")
    return not reasons, reasons


def run_arm(arm, otsl_text, crop_png, params=None):
    """Run one offline arm on one table; unchanged paths return the exact input string."""
    if arm not in ARMS:
        raise KeyError(arm)
    record = {"arm": arm, "input_sha256": sha(otsl_text.encode("utf8")),
              "output_sha256": sha(otsl_text.encode("utf8")),
              "input_otsl": otsl_text, "output_otsl": otsl_text,
              "changed": False, "decision": {}, "abstain": None,
              "exception": None, "reject_reason": None, "model_calls": 0}
    if arm == "P0":
        return record
    try:
        M, _parsed = _grid(otsl_text)
        img = Image.open(io.BytesIO(crop_png))
        ctx = pixels.analyse(img, target_rows=len(M))
        if arm in ("P2", "A", "B"):
            N, dec = repair.repair_P2(copy.deepcopy(M), ctx, params=P2_PARAMS)
        else:
            raise KeyError(arm)
    except Exception as exc:
        record["exception"] = f"{type(exc).__name__}: {exc}"
        return record
    record["decision"] = dec
    record["abstain"] = dec.get("abstain")
    if not dec.get("changed"):
        return record
    out = _roundtrip(N)
    if not out or out == otsl_text:
        return record
    try:
        M_out, _ = _grid(out)
        roundtrip_ok = (len(M_out) == len(N) and
                        faults.text_units(M_out) == faults.text_units(N) and
                        repair.rebuild(M_out) == repair.rebuild(N))
    except Exception as exc:
        record["reject_reason"] = f"roundtrip_exception: {type(exc).__name__}: {exc}"
        return record
    if not roundtrip_ok:
        record["reject_reason"] = "roundtrip_mismatch"
        return record
    if arm == "B":
        ok, reasons = b_checks(M, N, ctx, **B_PARAMS)
        record["b_checks"] = {"ok": ok, "reasons": reasons}
        if not ok:
            record["reject_reason"] = ";".join(reasons)
            return record
    record["output_otsl"] = out
    record["output_sha256"] = sha(out.encode("utf8"))
    record["changed"] = True
    return record
