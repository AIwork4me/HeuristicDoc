"""R005 · OTSL text ⇄ grid.

The writer emits exactly the token grammar the production recogniser uses (``<fcel>text``,
``<ecel>``, ``<lcel>`` to extend a cell to the left, ``<ucel>`` to extend it upwards, ``<nl>`` at the
end of a row). The reader is the independent OTSL reader of the R004 judge (``parse_otsl``), which
shares no code with the production converter. A grid is a list of rows of cells
``{"text", "colspan", "rowspan"}``; a covered position (inside a span) holds a cell with
``rowspan == 0`` (for a rowspan continuation) or is simply absent (for a colspan continuation —
each row lists only its anchor cells). Both modules here work on the *anchor-cell* form.
"""
from __future__ import annotations

import re

from scripts.r004.judge import parse_otsl


def to_otsl(grid):
    """Anchor-cell grid → OTSL. Row r lists cells with rowspan ≥ 1; a cell whose rowspan covers
    rows below makes those rows emit ``<ucel>`` at that column."""
    out = []
    cover = {}                                   # (row, col) → rows still to cover from above
    for r, row in enumerate(grid):
        tokens = []
        c = 0
        while True:
            if (r, c) in cover:
                tokens.append("<ucel>")
                cover[(r, c)] -= 1
                if cover[(r, c)] == 0:
                    del cover[(r, c)]
                c += 1
                continue
            cell = _cell_at(row, c)
            if cell is None:
                break
            txt = (cell.get("text") or "").replace("<", "‹").replace(">", "›").replace("\n", " ")
            tokens.append(f"<fcel>{txt}" if txt else "<ecel>")
            for k in range(1, cell.get("colspan", 1)):
                tokens.append("<lcel>")
            for dr in range(1, cell.get("rowspan", 1)):
                cover[(r + dr, c)] = cell.get("colspan", 1)
            c += cell.get("colspan", 1)
        # columns covered only from above at the end of the row
        while (r, c) in cover:
            tokens.append("<ucel>")
            cover[(r, c)] -= 1
            if cover[(r, c)] == 0:
                del cover[(r, c)]
            c += 1
        out.append("".join(tokens) + "<nl>")
    return "".join(out)


def _cell_at(row, c):
    """The anchor cell starting at column c of a row (rows list anchors in order)."""
    cc = 0
    for cell in row:
        if cell.get("rowspan", 1) == 0:
            cc += 1
            continue
        if cc == c:
            return cell
        cc += cell.get("colspan", 1)
    return None


def from_otsl(text):
    """OTSL → anchor-cell grid + the reader's diagnostics (merged cells, row widths)."""
    p = parse_otsl(text)
    rows = []
    by_row = {}
    for cell in p["cells"]:
        by_row.setdefault(cell["row"], []).append(cell)
    for r in range(p["n_rows"]):
        rows.append(sorted(by_row.get(r, []), key=lambda x: x["col"]))
    return {"grid": rows, "n_rows": p["n_rows"], "n_cols": p["n_cols"], "row_widths": p["row_widths"],
            "merged": p["merged"], "tags": p["tags"]}


def grid_matrix(grid, n_cols=None):
    """ Dense view: matrix[r][c] = anchor cell dict or None (covered positions)."""
    n_rows = len(grid)
    n_cols = n_cols or max((c + cell.get("colspan", 1) for row in grid for c, cell in _anchors(row)), default=0)
    m = [[None] * n_cols for _ in range(n_rows)]
    for r, row in enumerate(grid):
        for c, cell in _anchors(row):
            for dr in range(cell.get("rowspan", 1)):
                for dc in range(cell.get("colspan", 1)):
                    if r + dr < n_rows and c + dc < n_cols:
                        m[r + dr][c + dc] = (r, c) if (dr or dc) else cell
    return m


def _anchors(row):
    out, c = [], 0
    for cell in row:
        if cell.get("rowspan", 1) == 0:
            c += 1
            continue
        out.append((c, cell))
        c += cell.get("colspan", 1)
    return out


def to_html(grid):
    """A plain HTML rendering (for the demo only)."""
    m = grid_matrix(grid)
    parts = ["<table>"]
    for r in range(len(m)):
        parts.append("<tr>")
        for c in range(len(m[r])):
            v = m[r][c]
            if v is None or isinstance(v, tuple):
                continue
            cell = v
            tag = "th" if r == 0 else "td"
            attrs = ""
            if cell.get("colspan", 1) > 1:
                attrs += f' colspan="{cell["colspan"]}"'
            if cell.get("rowspan", 1) > 1:
                attrs += f' rowspan="{cell["rowspan"]}"'
            parts.append(f"<{tag}{attrs}>{_esc(cell.get('text', ''))}</{tag}>")
        parts.append("</tr>")
    parts.append("</table>")
    return "".join(parts)


def _esc(t):
    return re.sub(r"&", "&amp;", re.sub(r"<", "&lt;", t or ""))
