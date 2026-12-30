"""R005 · parametrised fault injector — turns a correct structure into a "recognised" one.

Every fault changes the *structure* only (where cells sit, how headers span, how many columns a row
has); the recognised text units stay as they are except where the fault's very nature is to lose,
duplicate or merge a unit (``header_dropped``, ``cell_dup``, ``header_span``) — those are recorded so
the judge can tell a text-changing fault from a structure-only one.

Grids are dense matrices ``M[r][c]`` of cell dicts ``{"text", ...}``; a cell that spans several
positions is the *same dict object* in every position it covers (identity = span). ``anchors``
rebuilds the anchor-cell form for the OTSL writer. All faults return a new matrix; the input is
never mutated in place.
"""
from __future__ import annotations

import copy
import random
import re

TYPES = ("phantom_col", "split_col", "merge_cols", "header_span", "cell_shift", "wrong_header", "empty_deleted",
         "row_swap", "col_swap", "header_dropped", "extra_row", "cell_dup")


def to_dense(grid):
    """anchor-cell grid → dense matrix (covered positions hold the anchor's dict object)."""
    n_rows = len(grid)
    n_cols = 0
    for row in grid:
        c = 0
        for cell in row:
            if cell.get("rowspan", 1) == 0:
                c += 1
                continue
            c += cell.get("colspan", 1)
        n_cols = max(n_cols, c)
    M = [[None] * n_cols for _ in range(n_rows)]
    for r, row in enumerate(grid):
        c = 0
        for cell in row:
            if cell.get("rowspan", 1) == 0:
                c += 1
                continue
            new = dict(cell)                                # ONE dict per anchor, shared by every position it covers
            for dr in range(cell.get("rowspan", 1)):        # (identity is how a span is encoded in a dense grid)
                for dc in range(cell.get("colspan", 1)):
                    if r + dr < n_rows and c + dc < n_cols:
                        M[r + dr][c + dc] = new
            c += cell.get("colspan", 1)
    return M


def anchors(M):
    """dense matrix → anchor-cell grid (identity runs become colspan / rowspan)."""
    grid = []
    for r, row in enumerate(M):
        out = []
        for c, cell in enumerate(row):
            if cell is None:
                out.append({"text": "", "colspan": 1, "rowspan": 1})
                continue
            if r > 0 and M[r - 1][c] is cell:
                out.append({"text": "", "colspan": 1, "rowspan": 0})   # covered from above: placeholder keeps the column offset
                continue
            if c > 0 and row[c - 1] is cell:
                continue                               # covered from the left (part of the anchor's colspan)
            colspan = 1
            while c + colspan < len(row) and row[c + colspan] is cell:
                colspan += 1
            rowspan = 1
            while r + rowspan < len(M) and M[r + rowspan][c] is cell:
                rowspan += 1
            out.append({"text": cell.get("text", ""), "colspan": colspan, "rowspan": rowspan})
        grid.append(out)
    return grid


def shape(M):
    return len(M), (len(M[0]) if M else 0)


def _empty():
    return {"text": ""}


def _is_empty(cell):
    return cell is None or not (cell.get("text") or "").strip()


def _insert_col(M, k):
    return [row[:k] + [_empty()] + row[k:] for row in M]


def _delete_col(M, k):
    return [row[:k] + row[k + 1:] for row in M]


# ---------------------------------------------------------------------------------------------
# faults
# ---------------------------------------------------------------------------------------------

def phantom_col(M, k, header="stretch_last", n_header=1):
    """An empty column appears at ``k`` in every data row. Header compensation:
    ``stretch_last`` — the header row is NOT shifted; the last header stretches over the new last
    column (the R004 pattern: hole under its own header, the following header spans two columns);
    ``stretch_prev`` — the header left of the hole spans it; ``shift`` — an empty header cell."""
    k = max(1, min(k, len(M[0]) - 1))
    N = _insert_col(M, k)
    if header == "stretch_prev":
        for h in range(n_header):
            if k - 1 >= 0 and N[h][k - 1] is not None:
                N[h][k] = N[h][k - 1]
    elif header == "shift":
        pass
    else:                                              # stretch_last
        for h in range(n_header):
            row = N[h]
            row.pop(k)                                 # header row unshifted
            row.append(row[-1])                        # last header covers the new last column
    return N


def split_col(M, c, mode="space", n_header=1):
    """Column ``c`` read as two: every non-empty text is split, the header spans both halves."""
    c = max(0, min(c, len(M[0]) - 1))
    N = [row[:c] + [row[c], _empty()] + row[c + 1:] for row in M]
    for r, row in enumerate(N):
        cell = row[c]
        if _is_empty(cell):
            continue
        parts = _split_text(cell["text"], mode)
        if parts is None:
            row[c + 1] = _empty()
            continue
        a, b = parts
        row[c] = {"text": a}
        row[c + 1] = {"text": b}
    for h in range(n_header):
        row = N[h]
        if row[c] is not None and not _is_empty(row[c]):
            if row[c + 1] is not None and not _is_empty(row[c + 1]):
                row[c] = {"text": row[c]["text"]}
            row[c + 1] = row[c]
    return N


def _split_text(t, mode):
    if mode == "space":
        i = t.find(" ")
        if i <= 0:
            return None
        return t[:i], t[i + 1:]
    if mode == "digit":
        m = re.search(r"\d", t)
        if not m or m.start() == 0 or m.start() == len(t):
            return None
        return t[:m.start()], t[m.start():]
    if mode == "middle":
        if len(t) < 2:
            return None
        i = max(1, len(t) // 2)
        return t[:i], t[i:]
    return None


def merge_cols(M, c, sep=" ", n_header=1):
    """Two adjacent columns read as one (texts joined)."""
    c = max(0, min(c, len(M[0]) - 2))
    N = []
    for r, row in enumerate(M):
        a, b = row[c], row[c + 1]
        ta = (a or {}).get("text", "") if a else ""
        tb = (b or {}).get("text", "") if b else ""
        if r < n_header and ta and tb:
            merged = ta + (" / " if sep == " " else sep) + tb
        else:
            merged = (ta + (" " if ta and tb else "") + tb)
        N.append(row[:c] + [{"text": merged}] + row[c + 2:])
    return N


def header_span(M, h, c, d=1):
    """Header cell (h, c) spans ``d`` columns more (each covered header's text is appended to the
    spanning cell, so no text unit is lost) or one column fewer (the freed column gets an empty
    header)."""
    row = M[h]
    c = max(0, min(c, len(row) - 1))
    cur = row[c]
    if _is_empty(cur):
        return M
    if d > 0:
        text = cur.get("text", "")
        for k in range(1, d + 1):
            if c + k >= len(row):
                break
            other = row[c + k]
            if other is not None and other is not cur and not _is_empty(other):
                text = (text + " " + other["text"]).strip()
        new = {"text": text}
        row[c] = new
        k = c + 1
        while k < len(row) and row[k] is cur:           # columns the cell already covered
            row[k] = new; k += 1
        for j in range(c + d, c, -1):                   # the newly covered columns (right to left)
            if j < len(row):
                row[j] = new
    else:
        k = c + 1
        while k < len(row) and row[k] is cur:
            k += 1
        if k - 1 > c:
            row[k - 1] = _empty()
    return M


def cell_shift(M, r, c, d=1):
    """In body row ``r`` the non-empty cell at ``c`` moves to ``c + d`` (swap if occupied)."""
    r = max(1, min(r, len(M) - 1))
    row = M[r]
    c = max(0, min(c, len(row) - 1))
    t = max(0, min(c + d, len(row) - 1))
    row[c], row[t] = row[t], row[c]
    return M


def wrong_header(M, c1, c2, n_header=1):
    """The data of two columns are swapped for every body row: values sit under the wrong headers."""
    N = [list(row) for row in M]
    for r in range(n_header, len(N)):
        N[r][c1], N[r][c2] = N[r][c2], N[r][c1]
    return N


def empty_deleted(M, r, c):
    """A legitimate empty cell is dropped from row ``r``: the suffix shifts left, the row ends empty."""
    r = max(1, min(r, len(M) - 1))
    row = M[r]
    empties = [i for i, x in enumerate(row) if _is_empty(x)]
    if not empties:
        return M
    c = min(empties, key=lambda i: (abs(i - c), i))
    row[:] = row[:c] + row[c + 1:] + [_empty()]
    return M


def row_swap(M, r1, r2, n_header=1):
    lo, hi = n_header, len(M) - 1
    if hi <= lo:
        return M
    r1 = max(lo, min(r1, hi)); r2 = max(lo, min(r2, hi))
    M[r1], M[r2] = M[r2], M[r1]
    return M


def col_swap(M, c1, c2):
    if c1 == c2:
        return M
    for row in M:
        row[c1], row[c2] = row[c2], row[c1]
    return M


def header_dropped(M, h, c):
    M[h][c] = _empty()
    return M


def extra_row(M, r, n_header=1):
    r = max(n_header, min(r, len(M)))
    return M[:r] + [[_empty() for _ in M[0]]] + M[r:]


def cell_dup(M, r, c, d=1):
    """Text of (r, c) copied into the neighbouring empty cell (r, c + d)."""
    r = max(1, min(r, len(M) - 1))
    row = M[r]
    t = max(0, min(c + d, len(row) - 1))
    if _is_empty(row[t]) and not _is_empty(row[c]):
        row[t] = {"text": row[c]["text"]}
    return M


# ---------------------------------------------------------------------------------------------
# sampling
# ---------------------------------------------------------------------------------------------

DEFAULT_POLICY = {"p_clean": 0.25, "p_two": 0.2, "n_header": 1}


def _pick_positions(M, rng, n_header):
    R, C = shape(M)
    return R, C


def _applicable(R, C, nh):
    types = list(TYPES)
    if C < 3:
        types = [t for t in types if t not in ("merge_cols", "col_swap", "wrong_header", "header_span")]
    if R - nh < 2:
        types = [t for t in types if t not in ("row_swap",)]
    return types


def inject(M, rng, policy=None, forced=None):
    """Apply one fault (or two different ones) chosen by ``rng`` under ``policy``; the positions of
    the second fault are sampled against the shape the first fault left behind.
    Returns (matrix, records). ``forced`` = [(type, params | None), …] for deterministic tests."""
    policy = dict(DEFAULT_POLICY, **(policy or {}))
    nh = policy["n_header"]
    records = []
    if forced is None:
        if rng.random() < policy["p_clean"]:
            return copy.deepcopy(M), []
        n_faults = 2 if rng.random() < policy["p_two"] else 1
        R, C = shape(M)
        forced = [(t, None) for t in rng.sample(_applicable(R, C, nh), min(n_faults, len(_applicable(R, C, nh))))]
    N = copy.deepcopy(M)
    for ftype, params in forced:
        before_shape = shape(N)
        if params is None:
            params = _fault_params(ftype, *before_shape, nh, rng)
        N = globals()[ftype](N, **params)
        records.append({"type": ftype, "params": params, "shape_before": before_shape, "shape_after": shape(N)})
    return N, records


def _fault_params(t, R, C, nh, rng):
    body_rows = list(range(nh, R))
    cols = list(range(C))
    r = rng.choice(body_rows) if body_rows else nh
    if t == "phantom_col":
        return {"k": rng.randint(1, C - 1), "header": rng.choice(["stretch_last", "stretch_last", "stretch_prev", "shift"]), "n_header": nh}
    if t == "split_col":
        return {"c": rng.choice(cols), "mode": rng.choice(["space", "digit", "middle"]), "n_header": nh}
    if t == "merge_cols":
        return {"c": rng.randint(0, C - 2), "n_header": nh}
    if t == "header_span":
        return {"h": rng.randrange(nh), "c": rng.randint(0, C - 2), "d": rng.choice([1, -1])}
    if t == "cell_shift":
        return {"r": r, "c": rng.choice(cols), "d": rng.choice([1, -1])}
    if t == "wrong_header":
        c1 = rng.choice(cols); c2 = rng.choice([c for c in cols if c != c1])
        return {"c1": c1, "c2": c2, "n_header": nh}
    if t == "empty_deleted":
        return {"r": r, "c": rng.choice(cols)}
    if t == "row_swap":
        return {"r1": rng.choice(body_rows), "r2": rng.choice(body_rows), "n_header": nh}
    if t == "col_swap":
        c1 = rng.choice(cols); c2 = rng.choice([c for c in cols if c != c1])
        return {"c1": c1, "c2": c2}
    if t == "header_dropped":
        return {"h": rng.randrange(nh), "c": rng.choice(cols)}
    if t == "extra_row":
        return {"r": rng.randint(nh, R), "n_header": nh}
    if t == "cell_dup":
        return {"r": r, "c": rng.choice(cols), "d": rng.choice([1, -1])}
    raise ValueError(t)


def text_units(M):
    """Multiset of non-empty text units of a matrix, one per anchor cell (a spanned cell counts once)."""
    from collections import Counter
    seen, out = set(), Counter()
    for r, row in enumerate(M):
        for c, cell in enumerate(row):
            if cell is None or id(cell) in seen:
                continue
            seen.add(id(cell))
            t = (cell.get("text") or "").strip()
            if t:
                out[t] += 1
    return out
