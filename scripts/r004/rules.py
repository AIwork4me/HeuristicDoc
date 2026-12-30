"""R004 · post-processing reassembly rules. One decision only: the order of the ordered blocks.

PaddleOCR-VL 1.8 has no reading-order step: `_paddleocr_vl_assemble_parsing_results` iterates the
post-merge blocks in detector order and `MarkdownConverter.convert` emits them in list order. The
only reassembly decision a post-processing rule can make without touching upstream is therefore
*the order of that list*. Every rule here reads only deployment-visible geometry (bbox + label)
and returns a permutation of the block list; content, GT, page identity and templates are never
read.

P0 — identity (the production policy: keep detector order).
P1 — column-aware reading order (first self-proposed version, frozen before any check result):
     1. Only blocks whose label is in ORDERED_LABELS are reordered; the others keep their slots.
     2. Among the ordered blocks, a block whose width is ≥ FULL_WIDTH of the content width is a
        *separator* (a spanning title or a full-width paragraph); separators cut the page into
        horizontal bands between consecutive separators.
     3. Inside a band, the ordered blocks' x-intervals are clustered into columns: sort by x1, start
        a new column whenever the next block's x1 exceeds the running max x2 by more than GAP.
     4. A band with ≥ 2 columns is emitted column by column (left → right), each column top →
        bottom (y1, then x1). A single-column band is emitted top → bottom (y1, then x1).
     5. Separators are emitted at their own y1 position in the global sequence.
Predicted (written before testing): fixes cross-column interleaving on two-column pages; no
effect on single-column pages; may break pages whose side-by-side elements are *not* columns
(alternating left/right dialogue bubbles) and pages where a wide table or figure is misread as a
separator.
"""
from __future__ import annotations

ORDERED_LABELS = {"paragraph_title", "text", "display_formula", "formula_number"}
FULL_WIDTH = 0.70
GAP = 0.03          # of content width: a horizontal gap at least this wide starts a new column


def _ordered_blocks(blocks):
    return [b for b in blocks if b.get("label") in ORDERED_LABELS]


def order_p0(blocks):
    """Production policy: keep the detector order."""
    return list(range(len(blocks)))


def order_p1(blocks, page_width=None):
    """Column-aware reading order from geometry only. Returns a permutation of indices."""
    n = len(blocks)
    ordered_idx = [i for i, b in enumerate(blocks) if b.get("label") in ORDERED_LABELS and b.get("bbox")]
    if len(ordered_idx) < 2:
        return list(range(n))
    boxes = {i: blocks[i]["bbox"] for i in ordered_idx}
    xs1 = [boxes[i][0] for i in ordered_idx]
    xs2 = [boxes[i][2] for i in ordered_idx]
    content_x1, content_x2 = min(xs1), max(xs2)
    content_w = max(1.0, content_x2 - content_x1)
    if page_width is None:
        page_width = content_w
    gap = GAP * content_w
    full = FULL_WIDTH * content_w
    separators = sorted([i for i in ordered_idx if (boxes[i][2] - boxes[i][0]) >= full], key=lambda i: boxes[i][1])
    # bands between separators; the separators themselves are emitted in place
    cuts = [float("-inf")] + [boxes[s][1] for s in separators] + [float("inf")]
    seq = []
    placed = set()
    for k, s in enumerate(separators):
        band = [i for i in ordered_idx if i not in placed and i != s and cuts[k] <= boxes[i][1] < cuts[k + 1]]
        seq.extend(_band_order(band, boxes, gap))
        placed.update(band)
        seq.append(s)
        placed.add(s)
    band = [i for i in ordered_idx if i not in placed]
    seq.extend(_band_order(band, boxes, gap))
    # merge into the full list: ordered blocks take the positions of ordered blocks, in seq order
    positions = [i for i, b in enumerate(blocks) if b.get("label") in ORDERED_LABELS]
    perm = list(range(n))
    for pos, idx in zip(positions, seq):
        perm[pos] = idx
    return perm


def _band_order(band, boxes, gap):
    if not band:
        return []
    band = sorted(band, key=lambda i: (boxes[i][0], boxes[i][1]))
    columns, current, running_x2 = [], [], None
    for i in band:
        if current and boxes[i][0] >= running_x2 + gap:
            columns.append(current)
            current = []
            running_x2 = None
        current.append(i)
        running_x2 = boxes[i][2] if running_x2 is None else max(running_x2, boxes[i][2])
    if current:
        columns.append(current)
    out = []
    for col in columns:
        out.extend(sorted(col, key=lambda i: (boxes[i][1], boxes[i][0])))
    return out


RULES = {"P0": order_p0, "P1": order_p1}


def apply(rule, blocks, page_width=None):
    """Return a new block list in the rule's order (never mutates the input)."""
    perm = RULES[rule](blocks, page_width) if rule == "P1" else RULES[rule](blocks)
    assert sorted(perm) == list(range(len(blocks))), "rule must return a permutation"
    return [blocks[i] for i in perm]
