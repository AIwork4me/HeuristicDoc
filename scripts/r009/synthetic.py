"""B stage synthetic corpus and S0/V1 policy comparison. Uses no real document."""
from __future__ import annotations

import argparse
from collections import Counter
import json
import math
from pathlib import Path
import random
import sys

from scripts.r008.pixels import rgb_to_gray
from .common import read_json, sha, write_json, write_jsonl

FONTS = [
    (r"C:\Windows\Fonts\arial.ttf", "Arial"),
    (r"C:\Windows\Fonts\times.ttf", "TimesNewRoman"),
    (r"C:\Windows\Fonts\msyh.ttc", "MicrosoftYaHei"),
]
POS = [
    "Revenue increased by 12.5% in the second quarter.",
    "净重 3.0 kg，单价 ¥1,280.00。",
    "Total amount: -45.60 USD (tax included).",
    "温度范围为 25 ± 2 ℃，共 3 次重复。",
    "The quick brown fox jumps over the lazy dog.",
    "样本编号 A-17，误差不超过 0.05 mm。",
]
NEG_TEXT = {
    "two_columns": [
        ["Left column line one.", "Left column line two."],
        ["Right column line one.", "Right column line two."],
    ],
    "table_3col": [
        ["Q1", "Q2", "Q3"],
        ["12.5", "18.0", "9.75"],
        ["alpha", "beta", "gamma"],
    ],
    "sub_sup_formula": [
        ["x² + yᵢ = 3"],
        ["∑ aₙ = 1.0"],
    ],
    "touching": [
        ["First line very close to the next line."],
        ["Second line touches the first line."],
    ],
    "truncated": [
        ["This line is intentionally cut at the right edge of the image."],
        ["Another line closes the region."],
    ],
    "rotated": [
        ["Rotated line one for orientation risk."],
        ["Rotated line two for orientation risk."],
    ],
}


def draw_case(path, kind, lines, font_path, width=640, height=260, rotate=False, truncated=False):
    from PIL import Image, ImageDraw, ImageFont
    font = ImageFont.truetype(font_path, 30)
    im = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(im)
    boxes = []
    if kind == "two_columns":
        x_positions = [40, 350]
        for col, text_lines in enumerate(lines):
            for i, text in enumerate(text_lines):
                y = 35 + i * 60
                draw.text((x_positions[col], y), text, fill="black", font=font)
        gt = "\n".join([lines[0][0], lines[1][0]])
    elif kind == "table_3col":
        for i, row in enumerate(lines):
            for j, text in enumerate(row):
                draw.text((40 + j * 200, 35 + i * 60), text, fill="black", font=font)
        gt = "\n".join(" ".join(r) for r in lines)
    else:
        for i, text in enumerate(lines):
            y = 35 + i * 62
            x = -10 if truncated and i == 0 else 40
            draw.text((x, y), text, fill="black", font=font)
            if kind == "single_column":
                bbox = draw.textbbox((x, y), text, font=font)
                boxes.append(list(bbox))
        gt = "\n".join(lines)
    if rotate:
        im = im.rotate(8, resample=Image.Resampling.BICUBIC, fillcolor="white")
    im.save(path, format="PNG")
    return gt, boxes


def line_quality(plan_boxes, gt_lines):
    if not gt_lines:
        return None
    if len(plan_boxes) != len(gt_lines):
        return {"matched": 0, "iou_mean": 0.0, "cut_lines": 0, "expected_lines": len(gt_lines)}
    ious = []
    cut = 0
    for (x0, y0, x1, y1), (gx0, gy0, gx1, gy1) in zip(plan_boxes, gt_lines):
        inter = max(0, min(y1, gy1) - max(y0, gy0))
        union = max(y1, gy1) - min(y0, gy0)
        ious.append(inter / union if union else 0.0)
        if y0 > gy0 + 1 and y0 < gy1 - 1:
            cut += int(y0 > gy0 + 1)
    return {"matched": sum(i >= 0.8 for i in ious), "iou_mean": sum(ious) / len(ious),
            "cut_lines": cut, "expected_lines": len(gt_lines)}


def run(out, policy_names=("s0", "v1")):
    out = Path(out)
    if out.exists():
        raise ValueError("synthetic output directory already exists")
    out.mkdir(parents=True)
    (out / "images").mkdir()
    rng = random.Random(9009)
    cases = []
    # 240 positives + 120 negatives; 240 dev and 120 reserved.
    positive_counts = [2] * 80 + [3] * 80 + [4] * 80
    pos_index = 0
    for split, count in (("dev", 240), ("heldout", 120)):
        pos_n = 160 if split == "dev" else 80
        neg_n = 80 if split == "dev" else 40
        kinds = []
        if split == "heldout":
            kinds = ["two_columns"] * 7 + ["table_3col"] * 7 + ["sub_sup_formula"] * 7 + \
                    ["touching"] * 7 + ["truncated"] * 6 + ["rotated"] * 6
        else:
            kinds = ["two_columns"] * 14 + ["table_3col"] * 14 + ["sub_sup_formula"] * 14 + \
                    ["touching"] * 14 + ["truncated"] * 12 + ["rotated"] * 12
        for i in range(pos_n):
            nlines = positive_counts[pos_index]
            pos_index += 1
            lines = [POS[(i + k) % len(POS)] for k in range(nlines)]
            cases.append({"kind": "single_column", "split": split, "lines": lines,
                          "line_count": nlines, "negative": False})
        for i in range(neg_n):
            kind = kinds[i % len(kinds)]
            cases.append({"kind": kind, "split": split, "lines": NEG_TEXT[kind],
                          "line_count": None, "negative": True})
    if len(cases) != 360:
        raise ValueError("case count")
    # Shuffle deterministically so the reserved set is not simply a prefix by class.
    indexed = list(enumerate(cases))
    rng.shuffle(indexed)
    ordered = [c for _, c in indexed]
    for i, c in enumerate(ordered):
        font_path, family = FONTS[i % len(FONTS)]
        fn = "%04d.png" % i
        path = out / "images" / fn
        lines = c["lines"] if isinstance(c["lines"], list) else c["lines"]
        # For positives lines is a flat list; for negatives it is a list of columns/rows.
        draw_lines = lines if not c["negative"] else (
            lines if c["kind"] in ("two_columns", "table_3col") else
            [x[0] for x in lines])
        text, line_boxes = draw_case(path, c["kind"], draw_lines, font_path,
                                     width=1100 if c["kind"] == "single_column" else 640,
                                     truncated=c["kind"] == "truncated",
                                     rotate=c["kind"] == "rotated")
        c.update(index=i, image=fn, family=family, text=text,
                 gt_lines=[] if c["negative"] else
                 [{"text": t, "box": box} for t, box in zip(lines, line_boxes)])
    write_jsonl(out / "cases.jsonl", ordered)
    # Screen every case through the frozen R008 C5 input rule.
    support = Path(__file__).resolve().parents[2] / "task" / "R008" / "support"
    if str(support) not in sys.path:
        sys.path.insert(0, str(support))
    from screen import classify
    from PIL import Image
    for c in ordered:
        with Image.open(out / "images" / c["image"]) as im:
            rgb = im.convert("RGB")
            w, h = rgb.size
            gray = rgb_to_gray(rgb.tobytes(), w, h)
        c["screen"] = dict(zip(("code", "reason", "bands"),
                               (lambda x: (x.code, x.reason, x.bands))(classify(
                                   label="body", scheduled=True, pixels=gray, w=w, h=h))))
    write_jsonl(out / "cases.jsonl", ordered)
    return {"cases": len(ordered), "path": str(out), "case_sha": sha((out / "cases.jsonl").read_bytes())}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args(argv)
    try:
        print("R009_SYNTHETIC", run(a.out))
        return 0
    except Exception as exc:
        print("R009_SYNTHETIC_STOP", type(exc).__name__, str(exc)[:500], file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
