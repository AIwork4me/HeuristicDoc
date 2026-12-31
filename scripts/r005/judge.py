"""R005 · independent judge — compares a repaired grid with the recognised input and the ground truth.

A grid is a dense matrix ``M[r][c]`` of cell dicts (a spanned cell is one dict object in every
position it covers). Metrics (task/R005/TASK.md §5):

1 ``structure_exact``   shape, every text at its position and every span equal to the ground truth
2 ``rows_ok`` / ``cols_ok``
3 ``cell_pos``          GT non-empty body cells whose text sits at the same (row, col) / GT non-empty body cells
4 ``binding``           GT body cells whose *header path* in the prediction equals the GT path
                        (cells of a row are aligned by a monotone text matching, so a swapped
                        column is judged by where its text ended up, not by where it should be)
5 ``spans``             recall / precision of merged cells; ``spans_exact`` when both are 1 (or both empty)
6 ``text_fidelity``     1 − (lost + added text units) / input units — the algorithm versus ITS OWN input
                        (it must never alter text); ``key_field_lost`` counts numeric / signed / unit units
7–9 transition buckets  wrong→right, right→wrong, wrong→other-wrong, stays-right, stays-wrong, undecidable
                        plus the algorithm's own abstain flag
"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter

NUMERIC = re.compile(r"^[\s]*[−\-+]?[\d][\d,]*(?:\.\d+)?\s*%?\s*(?:元|kg|mm|m|L|kWh|mg|t|件|套|台|m²|m³|g/cm³|MPa|h)?$")
SIGNED = re.compile(r"[−\-]")


_MINUS = {0x2212: "-", 0x2013: "-", 0x2014: "-", 0x2010: "-", 0x2011: "-", 0xFE63: "-", 0xFF0D: "-"}


def _norm(t):
    """Comparison key for a cell text: NFKC, every dash / minus → ASCII '-', whitespace collapsed.
    This is the representation normalisation the R004 judge already had in its frozen code; a
    recogniser that writes '-' for a printed '−' made no structural error."""
    t = unicodedata.normalize("NFKC", t or "").translate(_MINUS)
    return re.sub(r"\s+", " ", t).strip()


def dense_from_cells(cells, n_rows, n_cols):
    """Anchor cells [{row, col, text, colspan, rowspan}] → dense matrix with identity spans."""
    M = [[None] * n_cols for _ in range(n_rows)]
    for x in cells:
        cell = {"text": x["text"]}
        for dr in range(x["rowspan"]):
            for dc in range(x["colspan"]):
                r, c = x["row"] + dr, x["col"] + dc
                if r < n_rows and c < n_cols:
                    M[r][c] = cell
    return M


def dense_from_grid(grid):
    """Anchor-cell rows (otsl.from_otsl()['grid']) → dense matrix."""
    n_rows = len(grid)
    n_cols = max((c["col"] + c["colspan"] for row in grid for c in row), default=0)
    cells = [dict(c) for row in grid for c in row]
    return dense_from_cells(cells, n_rows, n_cols)


def anchors_set(M):
    out, seen = set(), set()
    for r, row in enumerate(M):
        for c, cell in enumerate(row):
            if cell is None or id(cell) in seen:
                continue
            seen.add(id(cell))
            colspan = 1
            while c + colspan < len(row) and row[c + colspan] is cell:
                colspan += 1
            rowspan = 1
            while r + rowspan < len(M) and c < len(M[r + rowspan]) and M[r + rowspan][c] is cell:
                rowspan += 1
            out.add((r, c, colspan, rowspan, _norm(cell.get("text", ""))))
    return out


def shape(M):
    return len(M), (len(M[0]) if M else 0)


def ragged(M):
    return any(len(row) != len(M[0]) for row in M)


def structure_exact(M_pred, M_gt):
    return (not ragged(M_pred)) and shape(M_pred) == shape(M_gt) and anchors_set(M_pred) == anchors_set(M_gt)


def cell_positions(M_pred, M_gt, n_header):
    ok = tot = 0
    for r in range(n_header, len(M_gt)):
        for c, cell in enumerate(M_gt[r]):
            if cell is None or not _norm(cell.get("text", "")):
                continue
            tot += 1
            if r < len(M_pred) and c < len(M_pred[r]):
                p = M_pred[r][c]
                if p is not None and _norm(p.get("text", "")) == _norm(cell.get("text", "")):
                    ok += 1
    return ok, tot


def header_path(M, n_header, c, r_body):
    """Header texts above body column ``c``: for each header row the anchor covering that column,
    skipping positions covered from above by a rowspan header cell (the topmost text counts once)."""
    path = []
    for h in range(min(n_header, len(M))):
        if c >= len(M[h]):
            break
        cell = M[h][c]
        if cell is None:
            path.append("")
            continue
        if h > 0 and M[h - 1][c] is cell:
            continue                                    # covered from above: same merged header
        path.append(_norm(cell.get("text", "")))
    return tuple(path)


def _row_cells(M, r, n_header):
    """[(col, text)] of the anchor cells of body row r, left to right, without duplicates."""
    out, seen = [], set()
    if r >= len(M):
        return out
    row = M[r]
    for c, cell in enumerate(row):
        if cell is None or id(cell) in seen:
            continue
        seen.add(id(cell))
        t = _norm(cell.get("text", ""))
        if t:
            out.append((c, t))
    return out


def _lcs_pairs(a, b):
    """Monotone matching of two text sequences → list of (i, j) index pairs (LCS on equality)."""
    n, m = len(a), len(b)
    dp = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            dp[i][j] = dp[i + 1][j + 1] + 1 if a[i] == b[j] else max(dp[i + 1][j], dp[i][j + 1])
    out, i, j = [], 0, 0
    while i < n and j < m:
        if a[i] == b[j]:
            out.append((i, j)); i += 1; j += 1
        elif dp[i + 1][j] >= dp[i][j + 1]:
            i += 1
        else:
            j += 1
    return out


def binding(M_pred, M_gt, n_header, gt_paths):
    """(bound correctly, evaluable). A GT body cell is evaluable when its text was matched to a
    predicted cell of the same row; it is bound correctly when the predicted header path equals
    the GT path of its column."""
    ok = tot = 0
    for r in range(n_header, len(M_gt)):
        g = _row_cells(M_gt, r, n_header)
        p = _row_cells(M_pred, r, n_header)
        if not g:
            continue
        pairs = _lcs_pairs([t for _, t in g], [t for _, t in p])
        for i, j in pairs:
            tot += 1
            gc, pc = g[i][0], p[j][0]
            gt_path = tuple(_norm(x) for x in gt_paths[gc]) if gc < len(gt_paths) else header_path(M_gt, n_header, gc, r)
            if header_path(M_pred, n_header, pc, r) == gt_path:
                ok += 1
    return ok, tot


def spans(M_pred, M_gt):
    s_gt = {(r, c, cs, rs) for (r, c, cs, rs, _) in anchors_set(M_gt) if cs > 1 or rs > 1}
    s_pr = {(r, c, cs, rs) for (r, c, cs, rs, _) in anchors_set(M_pred) if cs > 1 or rs > 1}
    rec = len(s_gt & s_pr) / len(s_gt) if s_gt else 1.0
    prec = len(s_gt & s_pr) / len(s_pr) if s_pr else 1.0
    return {"gt": len(s_gt), "pred": len(s_pr), "recall": rec, "precision": prec, "exact": (rec == 1.0 and prec == 1.0)}


def text_fidelity(M_pred, M_in):
    def units(M):
        out, seen = Counter(), set()
        for row in M:
            for cell in row:
                if cell is None or id(cell) in seen:
                    continue
                seen.add(id(cell))
                t = _norm(cell.get("text", ""))
                if t:
                    out[t] += 1
        return out
    a, b = units(M_in), units(M_pred)
    lost, added = a - b, b - a
    n_lost, n_added = sum(lost.values()), sum(added.values())
    key = sum(v for t, v in lost.items() if NUMERIC.match(t) or SIGNED.search(t)) + \
        sum(v for t, v in added.items() if NUMERIC.match(t) or SIGNED.search(t))
    n = sum(a.values())
    return {"input_units": n, "lost": n_lost, "added": n_added, "key_field_lost_or_added": key,
            "fidelity": max(0.0, 1.0 - (n_lost + n_added) / n) if n else 1.0,
            "changed": n_lost + n_added}


def bucket(ok_in, ok_pred, undecidable=False):
    if undecidable:
        return "undecidable"
    if ok_in and ok_pred:
        return "stays_right"
    if ok_in and not ok_pred:
        return "right_to_wrong"
    if (not ok_in) and ok_pred:
        return "wrong_to_right"
    return "stays_wrong"      # refined to wrong_to_other_wrong by the caller when the error changed


def judge_one(M_in, M_pred, M_gt, n_header, gt_paths, decision=None):
    """The full per-sample record. ``decision`` = the algorithm's {"changed", "abstain", "actions"}."""
    decision = decision or {}
    ok_in = structure_exact(M_in, M_gt)
    ok_pred = structure_exact(M_pred, M_gt)
    undec = ragged(M_pred) or not M_pred
    pos_ok, pos_tot = cell_positions(M_pred, M_gt, n_header)
    b_ok, b_tot = binding(M_pred, M_gt, n_header, gt_paths)
    sp = spans(M_pred, M_gt)
    fid = text_fidelity(M_pred, M_in)
    if undec:
        b = "undecidable"
    elif ok_in and ok_pred:
        b = "stays_right"
    elif ok_in:
        b = "right_to_wrong"
    elif ok_pred:
        b = "wrong_to_right"
    elif anchors_set(M_pred) == anchors_set(M_in):
        b = "stays_wrong"
    else:
        b = "wrong_to_other_wrong"
    return {"structure_exact": ok_pred, "input_exact": ok_in, "rows_ok": shape(M_pred)[0] == shape(M_gt)[0],
            "cols_ok": shape(M_pred)[1] == shape(M_gt)[1], "cell_pos": [pos_ok, pos_tot], "binding": [b_ok, b_tot],
            "spans": sp, "fidelity": fid, "bucket": b, "abstained": bool(decision.get("abstain")),
            "changed": bool(decision.get("changed")), "actions": decision.get("actions", []), "abstain_reason": decision.get("abstain")}


# ---------------------------------------------------------------------------------------------
# aggregation
# ---------------------------------------------------------------------------------------------

BUCKETS = ("wrong_to_right", "right_to_wrong", "wrong_to_other_wrong", "stays_right", "stays_wrong", "undecidable")


def aggregate(records, key=None):
    """Summaries over records (optionally grouped by ``key``)."""
    def agg(rs):
        n = len(rs)
        pos = sum(r["cell_pos"][0] for r in rs); pos_t = sum(r["cell_pos"][1] for r in rs)
        b = sum(r["binding"][0] for r in rs); b_t = sum(r["binding"][1] for r in rs)
        sp_exact = sum(1 for r in rs if r["spans"]["exact"])
        sp_rec = sum(r["spans"]["recall"] for r in rs) / n if n else None
        sp_prec = sum(r["spans"]["precision"] for r in rs) / n if n else None
        fid = sum(r["fidelity"]["fidelity"] for r in rs) / n if n else None
        keyf = sum(r["fidelity"]["key_field_lost_or_added"] for r in rs)
        bk = Counter(r["bucket"] for r in rs)
        p0_wrong = n - bk["stays_right"] - bk["right_to_wrong"]
        p0_right = bk["stays_right"] + bk["right_to_wrong"]
        abst = sum(1 for r in rs if r["abstained"])
        abst_on_wrong = sum(1 for r in rs if r["abstained"] and not r["input_exact"])
        abst_on_right = sum(1 for r in rs if r["abstained"] and r["input_exact"])
        return {"n": n, "structure_exact": sum(1 for r in rs if r["structure_exact"]), "input_exact": p0_right,
                "rows_ok": sum(1 for r in rs if r["rows_ok"]), "cols_ok": sum(1 for r in rs if r["cols_ok"]),
                "cell_pos": [pos, pos_t], "binding": [b, b_t], "spans_exact": sp_exact, "span_recall": sp_rec, "span_precision": sp_prec,
                "text_fidelity": fid, "key_field_lost_or_added": keyf,
                "buckets": {k: bk.get(k, 0) for k in BUCKETS},
                "repair_rate": bk["wrong_to_right"] / p0_wrong if p0_wrong else None,
                "damage_rate": bk["right_to_wrong"] / p0_right if p0_right else None,
                "abstained": abst, "abstain_rate": abst / n if n else None, "abstained_on_wrong": abst_on_wrong, "abstained_on_right": abst_on_right}
    if key is None:
        return agg(records)
    groups = {}
    for r in records:
        groups.setdefault(key(r), []).append(r)
    return {k: agg(v) for k, v in sorted(groups.items(), key=lambda kv: str(kv[0]))}
