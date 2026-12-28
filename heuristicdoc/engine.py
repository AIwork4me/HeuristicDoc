"""Text line evidence -> layout decisions -> Markdown. All coordinates are pixels."""
import csv
import html
import io
import os
import re
import statistics
import subprocess
from dataclasses import dataclass
from pathlib import Path

@dataclass(frozen=True)
class Span:
    x: int
    y: int
    w: int
    h: int
    text: str
    score: float

    @property
    def cy(self):
        return self.y + self.h / 2

    @property
    def right(self):
        return self.x + self.w


def recognize(image, lang="eng", psm=6):
    """One LSTM pass, no reading-order information from external files."""
    if not re.fullmatch(r"[A-Za-z0-9_+]+", lang):
        raise ValueError("Invalid Tesseract language")
    exe = os.environ.get("HEURISTICDOC_TESSERACT", "tesseract")
    p = subprocess.run([exe, str(Path(image).resolve()), "stdout", "-l", lang,
                        "--oem", "1", "--psm", str(psm), "tsv"],
                       timeout=150, check=True, capture_output=True)
    r = csv.DictReader(io.StringIO(p.stdout.decode("utf-8-sig")), delimiter="\t",
                       quoting=csv.QUOTE_NONE)
    return [Span(*(int(d[k]) for k in ["left", "top", "width", "height"]),
                 d["text"].strip(), float(d["conf"])/100)
            for d in r if d["level"] == "5" and d.get("text", "").strip()]


def rows_for(spans):
    rows = []
    for w in sorted(spans, key=lambda s: (s.cy, s.x)):
        if not rows or abs(w.cy - rows[-1][0].cy) > .55 * max(w.h, rows[-1][0].h):
            rows.append([w])
        else:
            rows[-1].append(w)
    return [sorted(r, key=lambda b: b.x) for r in rows]


def group_words(row, width):
    # Keep large whitespace as a candidate boundary, independent of text content.
    cells = []
    for token in row:
        if not cells or token.x - cells[-1][-1].right > max(
                1.55 * statistics.median(s.h for s in row), 0.022 * width):
            cells.append([])
        cells[-1].append(token)
    return [Span(c[0].x, min(z.y for z in c), max(z.right for z in c)-c[0].x,
                 max(z.y+z.h for z in c)-min(z.y for z in c),
                 " ".join(z.text for z in c), min(z.score for z in c)) for c in cells]


def table_end(rows, i, width):
    # Conservative baseline for borderless tables with aligned numeric columns.
    head = rows[i]
    if len(head) < 3:
        return i
    j = i + 1
    while j < len(rows):
        row = rows[j]
        if len(row) != len(head) or any(min(abs(a.x-b.x), abs(a.right-b.right))
                                      > .036*width for a,b in zip(head,row)):
            break
        if row[0].cy - rows[j-1][0].cy > 5 * max(z.h for z in row):
            break
        j += 1
    numeric = sum(bool(re.search(r"\d", x.text)) for r in rows[i+1:j] for x in r[1:])
    if j-i >= 3 and numeric >= (j-i-1)*(len(head)-1)*.6:
        return j
    return i


def emit_table(rows):
    return "<table>\n" + "\n".join(
        "<tr>" + "".join("<td>" + html.escape(z.text, quote=False) + "</td>"
                        for z in r) + "</tr>" for r in rows) + "\n</table>"


def staggered(rows, width):
    # Two persistent left margins, a clear gutter, and vertical overlap.
    # Deliberately conservative: ordinary single-column indents do not qualify.
    if len(rows) < 6 or any(len(row) != 1 for row in rows):
        return None
    vals = [row[0] for row in rows]
    left = [s for s in vals if s.right <= width*.50]
    right = [s for s in vals if s.x >= width*.50]
    if min(len(left),len(right))<3 or len(left)+len(right)!=len(vals):
        return None
    if min(s.x for s in right) - max(s.right for s in left) < .055*width:
        return None
    for col in [left,right]:
        if max(s.x for s in col)-min(s.x for s in col) > .08*width:
            return None
    overlap = min(left[-1].cy,right[-1].cy) - max(left[0].cy,right[0].cy)
    if overlap < .60 * (vals[-1].cy - vals[0].cy):
        return None
    return [s.text for s in left + right]


def order_region(rows, width, use_columns, events):
    if not rows:
        return []
    if use_columns == "adaptive":
        alt = staggered(rows,width)
        if alt is not None:
            events.append({"rule":"staggered_gutter","rows":len(rows)})
            return alt
    if use_columns:
        # Look for a supported gutter. A full-width line splits the page into bands.
        options = []
        for pct in range(34, 67, 2):
            x = width*pct/100
            split = [k for k,r in enumerate(rows) if any(z.x < x < z.right for z in r)]
            paired = sum(any(z.right <= x for z in r) and any(z.x >= x for z in r)
                         for r in rows)
            if paired >= 2:
                options.append(((paired-len(split)*.25, -abs(50-pct)), x, split))
        if options:
            _, cut, dividers = max(options)
            result, a = [], 0
            for b in dividers + [len(rows)]:
                sub = rows[a:b]
                l = [[z for z in r if z.right <= cut] for r in sub]
                rgt = [[z for z in r if z.x >= cut] for r in sub]
                if min(sum(map(bool,l)),sum(map(bool,rgt))) >= 2:
                    result.extend(" ".join(z.text for z in r) for r in l+rgt if r)
                    events.append({"rule":"two_columns","gutter_px":cut,
                                   "rows":len(sub)})
                else:
                    result.extend(" ".join(z.text for z in r) for r in sub)
                if b < len(rows):
                    result.append(" ".join(z.text for z in rows[b]))
                a = b+1
            return result
    return [" ".join(z.text for z in r) for r in rows]


POLICIES = {"base": (False,False), "columns": (True,False),
            "table": (False,True), "both": (True,True),
            "stagger": ("adaptive", True)}


def parse(spans, width, policy="both"):
    use_columns, use_tables = POLICIES[policy]
    rows = [group_words(r, width) for r in rows_for(spans)]
    out, events, pending = [], [], []
    i = 0
    while i < len(rows):
        j = table_end(rows, i, width) if use_tables else i
        if j > i:
            out.extend(order_region(pending, width, use_columns, events))
            pending = []
            out.append(emit_table(rows[i:j]))
            events.append({"rule":"numeric_table", "rows":j-i,"cols":len(rows[i])})
            i = j
        else:
            pending.append(rows[i])
            i += 1
    out.extend(order_region(pending, width, use_columns, events))
    return "\n".join(out), events
