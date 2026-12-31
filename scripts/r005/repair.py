"""R005 · repair algorithms. Every function sees only the dense recognised grid and the pixel context.

Two substantively different families:

* **P1 — grid-first structural repair.** The recognised grid is trusted; the pixels are used to
  confirm or refute one specific anomaly: a column whose data cells are all empty although the
  pixels show ink in that header's column band (a phantom column — the R004 failure). The repair
  deletes the empty data cells and re-seats the header anchors; texts are never touched. Everything
  that does not match the pattern is left alone (abstain with a reason).
* **A2 — pixel-first column recovery.** The pixel column structure (header clusters → column bands,
  data clusters per row) is trusted; the recognised texts are re-seated into that structure row by
  row. It repairs every fault that only moved cells, including phantom columns with an empty header
  and partial row shifts, and keeps legitimate empty columns when the header has ink there.

P0 returns the input unchanged. P2 / P3 are refinements of P1 (see the iteration log).
"""
from __future__ import annotations

import re
import statistics
from collections import Counter

from scripts.r005 import faults, otsl

NUMERIC = re.compile(r"^\s*[−\-+]?[\d][\d,]*(?:\.\d+)?\s*%?\s*(?:元|kg|mm|m|L|kWh|mg|t|件|套|台|m²|m³|g/cm³|MPa|h)?\s*$")


# ---------------------------------------------------------------------------------------------
# grid helpers (dense matrices: one dict object per spanned cell)
# ---------------------------------------------------------------------------------------------

def shape(M):
    return len(M), (len(M[0]) if M else 0)


def _txt(cell):
    return re.sub(r"\s+", " ", (cell or {}).get("text", "")).strip()


def row_anchors(M, r):
    """[(col, colspan, cell)] of the anchor cells of row r, left to right."""
    out, c = [], 0
    row = M[r]
    while c < len(row):
        cell = row[c]
        if cell is None:
            c += 1
            continue
        if r > 0 and M[r - 1][c] is cell:          # covered from above (rowspan)
            c += 1
            continue
        colspan = 1
        while c + colspan < len(row) and row[c + colspan] is cell:
            colspan += 1
        out.append((c, colspan, cell))
        c += colspan
    return out


def body_rowspans(M, n_header):
    for r in range(n_header, len(M)):
        for c, colspan, cell in row_anchors(M, r):
            if cell.get("rowspan", 1) > 1:
                return True
            # a cell that continues from above shows as 'covered' — detect by identity with the row above
            for cc in range(c, c + colspan):
                if r > n_header and M[r - 1][cc] is cell:
                    return True
    return False


def header_cover_count(M, n_header):
    """Does any body position continue a cell from the header (rowspan out of the header)?"""
    for r in range(n_header, len(M)):
        for c, cell in enumerate(M[r]):
            if cell is not None and r > 0 and M[r - 1][c] is cell:
                return True
    return False


def infer_header_rows(M, ctx):
    """Leading rows that carry no numeric cell; capped at 3; 0 when the first row is numeric or
    empty. A table whose rows are all non-numeric yields 1 (the usual case) when the row count ≥ 2."""
    R, _ = shape(M)
    H = 0
    for r in range(min(3, R)):
        texts = [_txt(cell) for _, _, cell in row_anchors(M, r)]
        non_empty = [t for t in texts if t]
        if not non_empty or any(NUMERIC.match(t) for t in non_empty):
            break
        H += 1
    if H >= R and R >= 2:
        H = 1
    if H == R:
        H = 0
    return H


def match_row(M, r, clusters):
    """Pair the non-empty anchor cells of row r with the band's clusters, in order.
    Returns [(col, text, cluster)] or None when the counts differ."""
    cells = [(c, _txt(cell)) for c, colspan, cell in row_anchors(M, r) if _txt(cell)]
    if len(cells) != len(clusters):
        return None
    return [(c, t, cl) for (c, t), cl in zip(cells, clusters)]


def rebuild(M):
    return otsl.to_otsl(faults.anchors(M))


def _delete_column(M, k):
    return [row[:k] + row[k + 1:] for row in M]


def _unpack_header(M, h, anchors_in_order, n_cols):
    """Rewrite header row h: the given texts placed into consecutive columns, colspan 1."""
    row = M[h]
    new = [{"text": t} for (_, _, t) in anchors_in_order]
    while len(new) < n_cols:
        new.append({"text": ""})
    return row[:0] + new[:n_cols]


# ---------------------------------------------------------------------------------------------
# P0
# ---------------------------------------------------------------------------------------------

def repair_P0(M, ctx, params=None):
    return M, {"changed": False, "abstain": None, "actions": ["P0: no repair"]}


# ---------------------------------------------------------------------------------------------
# P1 — grid-first structural repair (phantom column confirmed by pixel ink in its band)
# ---------------------------------------------------------------------------------------------

P1_DEFAULTS = {"skip_ruled": False, "max_unverified_rows": 0.2, "single_level_only": True, "min_data_rows": 2, "require_foreign_ink": True}


def repair_P1(M, ctx, params=None):
    p = dict(P1_DEFAULTS, **(params or {}))
    dec = {"changed": False, "abstain": None, "actions": []}

    def abstain(reason, detail=""):
        dec["abstain"] = reason + (f": {detail}" if detail else "")
        return M, dec

    R, C = shape(M)
    if p["skip_ruled"] and ctx.get("ruled"):
        return abstain("ruled_table")
    bands = ctx["bands"]
    if len(bands) != R:
        return abstain("row_bands", f"{len(bands)} text lines for {R} grid rows")
    H = infer_header_rows(M, ctx)
    if H == 0:
        return abstain("no_header_row")
    if p["single_level_only"] and H != 1:
        return abstain("header_levels", f"{H}")
    if body_rowspans(M, H) or header_cover_count(M, H):
        return abstain("rowspans")
    if R - H < p["min_data_rows"]:
        return abstain("too_few_data_rows")
    # ---- row ↔ band matching (the pixel evidence every later step relies on)
    matched = {}
    unverified = 0
    for r in range(R):
        m = match_row(M, r, ctx["clusters"][r])
        if m is None:
            unverified += 1
        else:
            matched[r] = m
    if unverified > p["max_unverified_rows"] * R:
        return abstain("clusters_mismatch", f"{unverified}/{R} rows")
    dec["actions"].append(f"matched {R - unverified}/{R} rows")
    if H == 1 and 0 not in matched:
        return abstain("header_clusters", "header row cells ≠ header clusters")
    # ---- candidate phantom columns: all data cells empty
    def col_data_empty(c):
        for r in range(H, R):
            cell = M[r][c]
            if cell is not None and _txt(cell):
                return False
        return True
    cands = [c for c in range(C) if col_data_empty(c)]
    if not cands:
        dec["actions"].append("no empty data column")
        return M, dec
    # header bands from the header row's clusters (anchors in order ↔ clusters in order)
    hdr = row_anchors(M, 0)                                   # (col, colspan, cell) for H == 1
    hdr_match = matched.get(0, [])
    # map grid column → header anchor index
    col_of_anchor = {}
    for j, (c0, cs, cell) in enumerate(hdr):
        for cc in range(c0, c0 + cs):
            col_of_anchor[cc] = j
    anchor_cluster = {}
    for (c, t, cl) in hdr_match:
        # the anchor that starts at column c
        j = next((i for i, (c0, cs, cell) in enumerate(hdr) if c0 == c), None)
        if j is not None:
            anchor_cluster[j] = cl
    starts = sorted((cl[0], j) for j, cl in anchor_cluster.items())
    def band_of_anchor(j):
        """x-interval of the column band of header anchor j: from its cluster start to the next anchor's start."""
        xs = [x for x, jj in starts]
        if j not in anchor_cluster:
            return None
        x0 = anchor_cluster[j][0]
        later = [x for x, jj in starts if x > x0]
        x1 = later[0] if later else ctx["size"][0] + 1
        return (x0, x1)
    # ---- a candidate is a phantom when ink the grid gave to OTHER columns falls in its header's band
    phantoms = []
    for c in cands:
        j = col_of_anchor.get(c)
        if j is None:
            continue
        band = band_of_anchor(j)
        if band is None:
            continue                                   # header cell without ink: ambiguous, leave it
        foreign = 0
        for r in range(H, R):
            for (cc, t, cl) in matched.get(r, []):
                if cc != c and band[0] <= (cl[0] + cl[1]) / 2 < band[1]:
                    foreign += 1
        hdr_text = _txt(hdr[j][2]) if j < len(hdr) else ""
        if (foreign or not p["require_foreign_ink"]) and hdr_text and (foreign or len(hdr) < C or any(cs > 1 for _, cs, _ in hdr)):
            phantoms.append((c, j, foreign))
    if not phantoms:
        dec["actions"].append(f"{len(cands)} empty data column(s) confirmed by pixels (legitimate)")
        return M, dec
    # ---- repair: delete the phantom data columns (right to left), re-seat the header anchors
    N = [list(row) for row in M]
    for c, j, foreign in sorted(phantoms, key=lambda x: -x[0]):
        N = _delete_column(N, c)
    texts = [t for (_, _, t) in [(c0, cs, _txt(cell)) for c0, cs, cell in hdr]]
    # drop header anchors that became empty AND sat on a deleted column with no text
    deleted = {c for c, _, _ in phantoms}
    kept = []
    for j, (c0, cs, cell) in enumerate(hdr):
        if c0 in deleted and not _txt(cell):
            continue
        kept.append((c0, cs, _txt(cell)))
    newC = shape(N)[1]
    dec["actions"].append(f"phantom columns {[c for c, _, _ in phantoms]} deleted (foreign ink {[f for _, _, f in phantoms]}); header anchors {len(kept)} for {newC} columns")
    if len(kept) != newC:
        return abstain("header_count", f"{len(kept)} header anchors for {newC} columns after deletion")
    N[0] = [{"text": t} for (_, _, t) in kept]
    dec["changed"] = True
    return N, dec


# ---------------------------------------------------------------------------------------------
# A2 — pixel-first column recovery
# ---------------------------------------------------------------------------------------------

A2_DEFAULTS = {"min_rows_consistent": 0.9, "skip_ruled": False}


def repair_A2(M, ctx, params=None):
    p = dict(A2_DEFAULTS, **(params or {}))
    dec = {"changed": False, "abstain": None, "actions": []}

    def abstain(reason, detail=""):
        dec["abstain"] = reason + (f": {detail}" if detail else "")
        return M, dec

    R, C = shape(M)
    if p["skip_ruled"] and ctx.get("ruled"):
        return abstain("ruled_table")
    bands = ctx["bands"]
    if len(bands) != R:
        return abstain("row_bands", f"{len(bands)} text lines for {R} grid rows")
    H = infer_header_rows(M, ctx)
    if H == 0:
        return abstain("no_header_row")
    if H != 1:
        return abstain("header_levels", f"{H}")
    if body_rowspans(M, H) or header_cover_count(M, H):
        return abstain("rowspans")
    hdr = row_anchors(M, 0)
    hm = match_row(M, 0, ctx["clusters"][0])
    if hm is None:
        return abstain("header_clusters", f"{len(hdr)} header cells vs {len(ctx['clusters'][0])} clusters")
    # column structure from the header clusters
    hdr_cells = [(c, _txt(cell)) for c, cs, cell in hdr if _txt(cell)]
    n_cols = len(hdr_cells)
    if n_cols < 2:
        return abstain("header_too_short")
    xs = [cl[0] for (_, _, cl) in hm]
    W = ctx["size"][0]
    bounds = [(xs[i], xs[i + 1] if i + 1 < len(xs) else W + 1) for i in range(len(xs))]
    # data rows: seat every non-empty recognised cell into the column its cluster falls in
    N = [[{"text": ""} for _ in range(n_cols)] for _ in range(R)]
    N[0] = [{"text": t} for (_, t) in hdr_cells]
    consistent = 0
    for r in range(H, R):
        cells = [(c, _txt(cell)) for c, cs, cell in row_anchors(M, r) if _txt(cell)]
        cls = ctx["clusters"][r]
        if len(cells) != len(cls):
            continue                                   # unverifiable row: copied as is (see below)
        cols = []
        for (c, t), cl in zip(cells, cls):
            cx = (cl[0] + cl[1]) / 2
            j = next((i for i, (a, b) in enumerate(bounds) if a <= cx < b), None)
            if j is None:
                cols = None
                break
            cols.append(j)
        if cols is None or len(set(cols)) != len(cols):
            continue                                   # a cluster outside every band or two in one column
        consistent += 1
        for j, (c, t) in zip(cols, cells):
            N[r][j] = {"text": t}
    if consistent < p["min_rows_consistent"] * (R - H):
        return abstain("rows_unseatable", f"{consistent}/{R - H}")
    # unverifiable rows: keep their cells in their original columns (clipped / padded)
    for r in range(H, R):
        if any(_txt(x) for x in N[r]):
            continue
        for c, cs, cell in row_anchors(M, r):
            if _txt(cell) and c < n_cols:
                N[r][c] = {"text": _txt(cell)}
    dec["actions"].append(f"seated {consistent}/{R - H} data rows into {n_cols} pixel columns (grid had {C})")
    dec["changed"] = rebuild(N) != rebuild(M)
    return N, dec


ALGORITHMS = {"P0": repair_P0, "P1": repair_P1, "A2": repair_A2}


# ---------------------------------------------------------------------------------------------
# P2 — iteration 2: P1's phantom repair + width-consistent re-seating of rows the pixels contradict
#
# Lessons from the first P2 (which broke 9 correct tables): a permutation of texts over clusters is
# adopted only when (a) the in-order assignment fits badly and (b) the alternative fits EVERY cell
# within tolerance; column bands come from the data rows that have exactly one cluster per column
# (guaranteed whitespace between the columns), never from header starts (headers may be centred);
# the header row is never re-ordered unless its own in-order fit is bad.
# ---------------------------------------------------------------------------------------------

def _cw(ch):
    """Relative advance of a character class (CJK ≈ 1 em, digits ≈ 0.56 em, …) — scale-free."""
    o = ord(ch)
    if ch == " ":
        return 0.30
    if 0x4E00 <= o <= 0x9FFF or 0x3000 <= o <= 0x303F or 0xFF00 <= o <= 0xFF60:
        return 1.0
    if ch in ".,:;'":
        return 0.26
    if ch.isdigit():
        return 0.56
    if ch in "−-+":
        return 0.55
    if ch in "/|":
        return 0.35
    if ch == "%":
        return 0.82
    if ch.isupper():
        return 0.66
    if ch.islower():
        return 0.52
    if 0x00B0 <= o <= 0x00FF:
        return 0.6
    return 0.8


def text_em(t):
    return sum(_cw(c) for c in t)


def fit_em(texts, widths):
    """The scale of this row's font: the median of actual / predicted widths (robust — a couple of
    mis-seated cells cannot drag it), falling back to least squares for a single cell."""
    ratios = [w / text_em(t) for t, w in zip(texts, widths) if text_em(t) > 0]
    if not ratios:
        return None
    ratios.sort()
    return ratios[len(ratios) // 2] if len(ratios) > 1 else ratios[0]


def _tol(text, clean_tol):
    """Per-cell width tolerance: short texts have coarser width predictions."""
    return clean_tol * (1 + 3.0 / max(1, len(text)))


def infer_header_rows2(M):
    """1 (the first row is the header) plus the number of further leading rows whose anchor count is
    smaller than the column count (a spanning group header); 0 when the first row is numeric/empty."""
    R, C = shape(M)
    if R == 0:
        return 0
    ne = [t for t in (_txt(cell) for _, _, cell in row_anchors(M, 0)) if t]
    if not ne or any(NUMERIC.match(t) for t in ne):
        return 0
    if R == 1:
        return 1
    # A leading row with fewer anchors than columns is a spanning (group) header only when the row
    # below is a header too (no numeric cell); a stretched single header above numeric data rows is
    # the compensation pattern of a phantom column and stays a one-level header.
    H = 1
    for r in range(min(2, R - 1)):
        below = [_txt(c) for c in M[r + 1]]
        below_ne = [t for t in below if t]
        if (len(row_anchors(M, r)) < C and below_ne and not any(NUMERIC.match(t) for t in below_ne)):
            H += 1
        else:
            break
    return H


def _cell_costs(texts, cls, em):
    """|log(actual / predicted width)| per text under the in-order pairing."""
    import math
    out = []
    for t, cl in zip(texts, cls):
        tw_ = em * text_em(t) if em else None
        out.append(abs(math.log(max(cl[1] - cl[0], 1) / max(tw_, 1))) if tw_ else 0.0)
    return out


def _best_permutation(texts, cls, em, clean_tol=0.25, min_gain=0.3, bad_tol=0.5):
    """Permutation of ``texts`` over ``cls`` (exhaustive ≤ 6, pairwise swaps otherwise) that is
    adopted only if the in-order pairing has a badly fitting cell and the alternative fits every
    cell within ``clean_tol`` with total gain ≥ ``min_gain``. Returns the text order (a list)."""
    import itertools
    k = len(texts)
    ident = tuple(range(k))
    in_costs = _cell_costs(texts, cls, em)
    if not in_costs or max(in_costs) < bad_tol:
        return list(texts), False
    best, best_c = ident, sum(in_costs)
    perms = itertools.permutations(range(k)) if k <= 6 else [ident] + [_swapped(ident, i, j) for i in range(k) for j in range(i + 1, k)]
    for perm in perms:
        new_texts = [texts[i] for i in perm]
        costs = _cell_costs(new_texts, cls, em)
        if all(c <= _tol(t, clean_tol) for c, t in zip(costs, new_texts)) and sum(costs) < best_c - min_gain:
            best, best_c = perm, sum(costs)
    return [texts[i] for i in best], best != ident


def _swapped(perm, i, j):
    p = list(perm); p[i], p[j] = p[j], p[i]
    return tuple(p)


def column_separators(rows_clusters, C):
    """x-intervals between consecutive columns from rows that have exactly ``C`` clusters: the gap
    between the right-most ink of column j and the left-most ink of column j+1 over those rows.
    Returns [(lo, hi)] for j = 0..C-2 (valid whitespace) or None when the rows are not consistent."""
    good = [cls for cls in rows_clusters if len(cls) == C]
    if len(good) < 2:
        return None
    seps = []
    for j in range(C - 1):
        right = max(cl[j][1] for cl in good)
        left = min(cl[j + 1][0] for cl in good)
        if right >= left:
            return None                                 # columns overlap horizontally: no clean separator
        seps.append((right, left))
    return seps


def _bands(cls, seps):
    """Column index of each cluster (by its centre) given the separators between columns."""
    mids = [(a + b) / 2 for a, b in seps]
    out = []
    for cl in cls:
        cx = (cl[0] + cl[1]) / 2
        out.append(sum(1 for m in mids if cx >= m))
    return out


P2_DEFAULTS = {"skip_ruled": False, "clean_tol": 0.25, "min_gain": 0.4, "bad_tol": 0.4}   # chosen on dev before the challenge / final sets


def repair_P2(M, ctx, params=None):
    p = dict(P2_DEFAULTS, **(params or {}))
    dec = {"changed": False, "abstain": None, "actions": []}

    def abstain(reason, detail=""):
        dec["abstain"] = reason + (f": {detail}" if detail else "")
        return M, dec

    R, C = shape(M)
    if p["skip_ruled"] and ctx.get("ruled"):
        return abstain("ruled_table")
    bands = ctx["bands"]
    if R >= 2 and len(bands) == R - 1 and not ctx["ruled"]:
        empties = [r for r in range(1, R) if not any(_txt(c) for c in M[r])]
        if len(empties) == 1:                               # a hallucinated empty row: no text line of its own
            M = M[:empties[0]] + M[empties[0] + 1:]
            R -= 1
            dec["actions"].append(f"deleted empty row {empties[0]} (no text line)")
    if len(bands) != R:
        return abstain("row_bands", f"{len(bands)} text lines for {R} grid rows")
    H = infer_header_rows2(M)
    if H == 0:
        return abstain("no_header_row")
    if H != 1:
        return abstain("header_levels", f"{H}")
    if body_rowspans(M, H) or header_cover_count(M, H):
        return abstain("rowspans")
    # ---- header row: anchors ↔ clusters in order (a re-order needs a bad in-order fit AND a clean alternative)
    hdr = row_anchors(M, 0)
    hcells = [(c, _txt(cell)) for c, cs, cell in hdr if _txt(cell)]
    hcls = ctx["clusters"][0]
    if len(hcells) != len(hcls) or len(hcells) < 2:
        return abstain("header_clusters", f"{len(hcells)} header cells vs {len(hcls)} clusters")
    htexts = [t for _, t in hcells]
    em0 = fit_em(htexts, [cl[1] - cl[0] for cl in hcls])
    hs, hperm = _best_permutation(htexts, hcls, em0, p["clean_tol"], p["min_gain"], p["bad_tol"])
    # ---- column separators from the data rows with exactly C clusters
    data_clusters = [ctx["clusters"][r] for r in range(H, R)]
    seps = column_separators(data_clusters, C)
    N = [list(row) for row in M]
    verified = reseated = permuted = 0
    for r in range(H, R):
        cells = [(c, _txt(cell)) for c, cs, cell in row_anchors(M, r) if _txt(cell)]
        cls = ctx["clusters"][r]
        if not cells or len(cells) != len(cls):
            continue
        texts = [t for _, t in cells]
        cur = [c for c, _ in cells]
        em = fit_em(texts, [cl[1] - cl[0] for cl in cls])
        new_texts, did = _best_permutation(texts, cls, em, p["clean_tol"], p["min_gain"], p["bad_tol"])
        verified += 1
        if not did and seps is None:
            continue                                        # nothing contradicts the grid, and no separators to check against
        target = None
        if seps is not None and len(cls) == C:
            cb = _bands(cls, seps)
            if len(set(cb)) == len(cb):
                target = cb                                 # the text in cluster j goes to column cb[j]
        if did and target is None:
            # widths say the texts are in the wrong clusters but the row is not band-checkable:
            # keep the texts in their clusters' grid order (in-order columns) with the permuted texts
            target = cur
        if target is None or target == cur:
            if did and target == cur:
                newrow = [{"text": ""} for _ in range(C)]
                for c, t in zip(target, new_texts):
                    newrow[c] = {"text": t}
                N[r] = newrow
                permuted += 1
            continue
        if len(set(target)) == len(target) and all(0 <= t < C for t in target):
            newrow = [{"text": ""} for _ in range(C)]
            for c, t in zip(target, new_texts):
                newrow[c] = {"text": t}
            N[r] = newrow
            reseated += 1
    dec["actions"].append(f"rows verified {verified}/{R - H}; separators {'yes' if seps else 'no'}; re-seated {reseated}; width-permuted {permuted}"
                          + ("; header re-ordered" if hperm else ""))
    if hperm and len(hs) == C:
        N[0] = [{"text": t} for t in hs]
    # ---- phantom column (P1's pixel-confirmed rule) on the re-seated grid
    N2, dec2 = repair_P1(N, ctx, {"skip_ruled": p["skip_ruled"], "max_unverified_rows": 0.6})
    if dec2.get("changed"):
        dec["actions"] += [a for a in dec2["actions"] if "phantom" in a]
    elif dec2.get("abstain") and reseated == 0 and permuted == 0 and not hperm:
        reason = dec2["abstain"]
        return abstain(reason.split(":")[0], reason.split(":", 1)[1] if ":" in reason else "")
    dec["changed"] = rebuild(N2) != rebuild(M)
    return N2, dec


ALGORITHMS["P2"] = repair_P2


def repair_P3(M, ctx, params=None):
    """Ablation (not an optimisation): P1's phantom rule WITHOUT the pixel-ink confirmation — any
    all-empty data column under a compensated header is deleted. Measures what the pixels buy."""
    return repair_P1(M, ctx, dict({"require_foreign_ink": False}, **(params or {})))


ALGORITHMS["P3"] = repair_P3
