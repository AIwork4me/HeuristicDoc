"""R006 offline table arms: initial geometry-only P0/P2/A/B implementations."""
from __future__ import annotations

import copy
import hashlib
import io
from collections import Counter
from itertools import permutations

import numpy as np
from PIL import Image

from scripts.r005 import faults, judge, otsl, pixels, repair
from scripts.r006 import glyph_backend as gb

ARMS = ("P0", "P2", "A", "B", "F", "V", "F+recheck", "V0", "D")
P2_PARAMS = {"skip_ruled": False, "clean_tol": 0.25, "min_gain": 0.4, "bad_tol": 0.4}
B_PARAMS = {"clean_tol": 0.25}
GLYPH_PARAMS = {"min_mean_similarity": 0.60, "max_free_gap": 0.35,
                "min_perm_margin": 0.10, "max_moved_cells": 6,
                "max_group": 3, "merge_penalty": 0.04, "length_penalty": 0.02}
D_PARAMS = {"max_cols": 6, "max_candidates": 120, "min_score_margin": 0.05}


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
    return Counter(tuple(sorted(_row_texts(M, r))) for r in range(len(M)) if _row_texts(M, r))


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


def _nonempty_rows(M):
    out = []
    for r in range(len(M)):
        texts = _row_texts(M, r)
        if texts:
            out.append((r, tuple(texts)))
    return out


def _moved_cells(M, N):
    """Rows/cells whose non-empty text order changed; None when row alignment is impossible."""
    mi, ni = _nonempty_rows(M), _nonempty_rows(N)
    if len(mi) != len(ni):
        return None
    moves = []
    for (_mr, mt), (nr, nt) in zip(mi, ni):
        if len(mt) != len(nt):
            return None
        pos = [k for k, (a, b) in enumerate(zip(mt, nt)) if a != b]
        if not pos:
            continue
        anchors = [c for c, _cs, cell in repair.row_anchors(N, nr) if repair._txt(cell)]
        moves.append({"row": nr, "nonempty_indices": pos,
                      "texts": [nt[k] for k in pos], "cols": [anchors[k] for k in pos]})
    return moves


def _supported_text(text):
    return bool(text) and all(c in gb.CHARS for c in text)


def _cell_segment(ctx, row, k):
    y0, y1 = ctx["bands"][row]
    x0, x1 = ctx["clusters"][row][k]
    return gb.SegmentSet(ctx["text"][y0:y1, x0:x1])


def _expanded_segment(ctx, N, row, k, col):
    W, H = ctx["size"]
    C = len(N[row]) if row < len(N) else 0
    rowcls = ctx["clusters"][row]
    y0, y1 = ctx["bands"][row]
    seps = repair.column_separators(ctx["clusters"], C) if C else None
    if seps is not None and 0 <= col < C:
        left = 0 if col == 0 else (seps[col - 1][0] + seps[col - 1][1]) // 2
        right = W if col == C - 1 else (seps[col][0] + seps[col][1]) // 2
    else:
        left = 0 if k == 0 else (rowcls[k - 1][1] + rowcls[k][0]) // 2
        right = W if k == len(rowcls) - 1 else (rowcls[k][1] + rowcls[k + 1][0]) // 2
    char_h = int(round(float(np.median([b - a for a, b in ctx["bands"]])))) if ctx["bands"] else 10
    x0, x1 = rowcls[k]
    pad = max(1, char_h // 2)
    left, right = max(left, x0 - pad), min(right, x1 + pad)
    ypad = max(1, char_h // 4)
    top = max((ctx["bands"][row - 1][1] + y0) // 2, y0 - ypad) if row > 0 else max(0, y0 - ypad)
    bottom = min((y1 + ctx["bands"][row + 1][0]) // 2, y1 + ypad) if row + 1 < len(ctx["bands"]) else min(H, y1 + ypad)
    return gb.SegmentSet(ctx["text"][top:bottom, left:right])


def _verify_free(move, segs, bank, p):
    reasons, recheckable = [], False
    details = {"mode": "free", "cells": []}
    if len(move["texts"]) > p["max_moved_cells"]:
        return False, ["too_many_moved_cells"], False, details
    if any(not _supported_text(t) for t in move["texts"]):
        return False, ["unsupported_chars"], False, details
    free_texts = []
    for seg, text in zip(segs, move["texts"]):
        free = gb.free_decode(seg, bank, max_group=p["max_group"], merge_penalty=p["merge_penalty"])
        free_texts.append(free["text"])
        details["cells"].append({"candidate": text, "free_text": free["text"], "free_score": free["score"]})
        if free["text"] is None:
            reasons.append("free_path_missing"); recheckable = True
        elif free["text"] != text:
            reasons.append("free_text_mismatch"); recheckable = True
    if Counter(free_texts) != Counter(move["texts"]):
        reasons.append("free_multiset_mismatch"); recheckable = True
    return not reasons, reasons, recheckable, details


def _verify_v(move, segs, bank, p):
    reasons, recheckable = [], False
    details = {"mode": "constrained", "cells": []}
    texts = list(move["texts"])
    if len(texts) > p["max_moved_cells"]:
        return False, ["too_many_moved_cells"], False, details
    if any(not _supported_text(t) for t in texts):
        return False, ["unsupported_chars"], False, details
    con, free = {}, []
    for j, seg in enumerate(segs):
        fr = gb.free_decode(seg, bank, max_group=p["max_group"], merge_penalty=p["merge_penalty"])
        free.append(fr)
        for cand in set(texts):
            con[(j, cand)] = gb.constrained_decode(seg, cand, bank, max_group=p["max_group"],
                                                   merge_penalty=p["merge_penalty"],
                                                   length_penalty=p["length_penalty"])
        prop = con.get((j, texts[j]))
        if prop is None:
            reasons.append("constrained_path_missing"); recheckable = True
        else:
            if prop["mean_similarity"] < p["min_mean_similarity"]:
                reasons.append("low_mean_similarity"); recheckable = True
            if fr["score"] is None or fr["text"] is None:
                reasons.append("free_path_missing"); recheckable = True
            elif prop["raw_score"] < fr["score"] - p["max_free_gap"]:
                reasons.append("free_score_gap"); recheckable = True
        details["cells"].append({"candidate": texts[j], "free_text": fr["text"],
                                  "free_score": fr["score"],
                                  "proposed_score": prop["score"] if prop else None,
                                  "proposed_mean": prop["mean_similarity"] if prop else None})
    if reasons:
        return False, reasons, recheckable, details
    scores = {}
    for seq in sorted(set(permutations(texts))):
        total, valid = 0.0, True
        for j, cand in enumerate(seq):
            v = con.get((j, cand))
            if v is None:
                valid = False; break
            total += v["score"]
        if valid:
            scores[seq] = total
    proposed = tuple(texts)
    if proposed not in scores:
        return False, ["proposed_permutation_unscoreable"], False, details
    others = [v for k, v in scores.items() if k != proposed]
    best_other = max(others) if others else None
    details["proposed_score"] = scores[proposed]
    details["second_score"] = best_other
    if best_other is not None:
        if scores[proposed] < best_other:
            reasons.append("not_best_permutation")
        elif scores[proposed] - best_other < p["min_perm_margin"]:
            reasons.append("small_permutation_margin")
    return not reasons, reasons, False, details


def _verify_moves(M, N, ctx, bank, mode, allow_recheck, p=None):
    p = dict(GLYPH_PARAMS, **(p or {}))
    moves = _moved_cells(M, N)
    if moves is None:
        return False, ["row_alignment"], False, []
    details = []
    verify = _verify_free if mode == "free" else _verify_v
    for move in moves:
        if len(move["texts"]) > p["max_moved_cells"]:
            return False, ["too_many_moved_cells"], False, details
        segs = [_cell_segment(ctx, move["row"], k) for k in move["nonempty_indices"]]
        ok, reasons, recheckable, det = verify(move, segs, bank, p)
        first_reasons = list(reasons)
        used, recovered = 0, False
        if not ok and allow_recheck and recheckable:
            segs = [_expanded_segment(ctx, N, move["row"], k, col)
                    for k, col in zip(move["nonempty_indices"], move["cols"])]
            ok, reasons, _recheckable2, det = verify(move, segs, bank, p)
            used, recovered = 1, bool(ok)
            det["recheck"] = {"used": True, "recovered": bool(ok),
                               "first_reasons": first_reasons, "reasons_after": reasons}
        det["move"] = move
        details.append(det)
        if not ok:
            return False, reasons, recovered, details
    return True, [], False, details

def _swap_columns(M, i, j, rows):
    N = copy.deepcopy(M)
    for r in rows:
        N[r][i], N[r][j] = N[r][j], N[r][i]
    return N


def _d_candidates(M, p):
    if not M or any(len(row) != len(M[0]) for row in M) or _span_sig(M):
        return None, None
    R, C = len(M), len(M[0])
    if C == 0 or C > p["max_cols"]:
        return None, None
    H = repair.infer_header_rows2(M)
    uniq, base = {}, _roundtrip(M)

    def add(N, desc):
        out = _roundtrip(N)
        if out != base and out not in uniq:
            uniq[out] = (N, desc)
        return len(uniq)

    for i in range(C):
        for j in range(i + 1, C):
            for mode, rows in (("header", list(range(H))),
                               ("data", list(range(H, R))),
                               ("both", list(range(R)))):
                if not rows:
                    continue
                if add(_swap_columns(M, i, j, rows), f"col:{mode}:{i}:{j}") > p["max_candidates"]:
                    return uniq, H
    for r in range(R):
        cols = [c for c in range(C) if repair._txt(M[r][c])]
        for ai in range(len(cols)):
            for bi in range(ai + 1, len(cols)):
                i, j = cols[ai], cols[bi]
                if repair._txt(M[r][i]) == repair._txt(M[r][j]):
                    continue
                N = copy.deepcopy(M)
                N[r][i], N[r][j] = N[r][j], N[r][i]
                kind = "header" if r < H else "data"
                if add(N, f"row:{kind}:{r}:{i}:{j}") > p["max_candidates"]:
                    return uniq, H
    return uniq, H


def _run_d(M, ctx, bank, params=None):
    p = dict(D_PARAMS, **(params or {}))
    dec = {"method": "D", "changed": False, "candidates_generated": 0,
           "reject_counts": {}, "accepted": []}

    def reject(reason):
        key = ";".join(reason) if isinstance(reason, list) else str(reason)
        dec["reject_counts"][key] = dec["reject_counts"].get(key, 0) + 1

    uniq, _H = _d_candidates(M, p)
    if uniq is None:
        dec["reason"] = "unsupported_shape_or_merged"
        return None, dec
    dec["candidates_generated"] = len(uniq)
    if not uniq:
        dec["reason"] = "no_candidates"
        return None, dec
    if len(uniq) > p["max_candidates"]:
        dec["reason"] = "too_many_candidates"
        return None, dec
    accepted = []
    for out, (N, desc) in uniq.items():
        try:
            M_out, _ = _grid(out)
            integrity = (len(M_out) == len(N) and
                         faults.text_units(M_out) == faults.text_units(N) and
                         repair.rebuild(M_out) == repair.rebuild(N))
        except Exception as exc:
            reject(f"roundtrip_exception:{type(exc).__name__}"); continue
        if not integrity:
            reject("roundtrip_mismatch"); continue
        ok, reasons = b_checks(M, N, ctx, **B_PARAMS)
        if not ok:
            reject(reasons); continue
        moves = _moved_cells(M, N)
        if not moves:
            reject("no_moved_text"); continue
        if any(not _supported_text(t) for move in moves for t in move["texts"]):
            reject("unsupported_chars"); continue
        ok, reasons, _recovered, details = _verify_moves(
            M, N, ctx, bank, "constrained", True)
        if not ok:
            reject(reasons); continue
        score = sum(float(d.get("proposed_score", 0.0)) for d in details)
        accepted.append({"out": out, "desc": desc, "score": score, "details": details})
    dec["accepted"] = [{"desc": a["desc"], "score": a["score"]} for a in accepted]
    if not accepted:
        dec["reason"] = "no_candidate_verified"
        return None, dec
    accepted.sort(key=lambda a: (-a["score"], a["desc"]))
    top = accepted[0]
    if len(accepted) > 1 and top["score"] - accepted[1]["score"] < p["min_score_margin"]:
        dec["reason"] = "no_unique_best"
        return None, dec
    dec.update({"changed": True, "chosen": top["desc"], "chosen_score": top["score"],
                "details": top["details"]})
    return top["out"], dec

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
        if arm == "D":
            out, ddec = _run_d(M, ctx, gb.get_bank(), params)
            record["decision"] = ddec
            record["abstain"] = ddec.get("abstain")
            if not out or out == otsl_text:
                record["reject_reason"] = ddec.get("reason")
                return record
            record["output_otsl"] = out
            record["output_sha256"] = sha(out.encode("utf8"))
            record["changed"] = True
            return record
        if arm in ("P2", "A", "B", "F", "V", "F+recheck", "V0"):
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
    if arm in ("B", "F", "V", "F+recheck", "V0"):
        ok, reasons = b_checks(M, N, ctx, **B_PARAMS)
        record["b_checks"] = {"ok": ok, "reasons": reasons}
        if not ok:
            record["reject_reason"] = ";".join(reasons)
            return record
    if arm in ("F", "V", "F+recheck", "V0"):
        moves = _moved_cells(M, N)
        mode = "free" if arm in ("F", "F+recheck") else "constrained"
        if moves is None:
            record["glyph_checks"] = {"ok": False, "mode": mode, "details": [],
                                      "reject_reason": "row_alignment"}
            record["reject_reason"] = "glyph:row_alignment"
            return record
        if moves:
            bank = gb.get_bank()
            allow = arm in ("F+recheck", "V0")
            ok, reasons, _recovered, details = _verify_moves(M, N, ctx, bank, mode, allow)
            record["glyph_checks"] = {"ok": ok, "mode": mode, "details": details}
            if not ok:
                record["reject_reason"] = "glyph:" + ";".join(reasons)
                return record
        else:
            record["glyph_checks"] = {"ok": True, "mode": mode, "details": []}
    record["output_otsl"] = out
    record["output_sha256"] = sha(out.encode("utf8"))
    record["changed"] = True
    return record
