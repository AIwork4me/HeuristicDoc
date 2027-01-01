"""R007-B synthetic document source generator (Pillow only, no model)."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import string
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W, H = 1200, 1700
CHINESE_WORDS = ("文档版面", "段落排版", "页面布局", "实验记录", "样本来源", "正文内容", "行距变化",
                 "独立生成", "标题样式", "规则验证", "对照样本", "视觉证据", "版面替换", "边界条件")
LATIN_WORDS = ("layout", "line", "paragraph", "document", "study", "sample", "rule", "evidence",
               "measure", "source", "column", "margin", "spacing", "token", "visual", "page")
NEGATIVES = ("double_column", "borderless_table", "ruled_table", "title_header_footer",
             "display_formula", "image_text", "skewed", "page_number_trap")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def font_path():
    for name in ("msyh.ttc", "simhei.ttf", "arial.ttf"):
        p = Path(r"C:\Windows\Fonts") / name
        if p.is_file():
            return p
    raise FileNotFoundError("no usable local font")


def random_words(rng, count, chinese_mix=True):
    words = []
    for _ in range(count):
        if chinese_mix and rng.random() < 0.25:
            words.append(rng.choice(CHINESE_WORDS))
        else:
            if rng.random() < 0.30:
                words.append("".join(rng.choice(string.ascii_lowercase) for _ in range(rng.randint(5, 9))))
            else:
                words.append(rng.choice(LATIN_WORDS))
    return " ".join(words)


def new_rng(kind, source):
    seed = int(hashlib.sha256(f"{kind}:{source}".encode()).hexdigest()[:16], 16)
    return random.Random(seed)


def make_style(kind, source):
    rng = new_rng(kind, source)
    return {
        "margin_left": rng.randint(105, 175),
        "margin_right": rng.randint(105, 175),
        "font_size": rng.randint(22, 30),
        "line_gap": rng.choice((1.35, 1.45, 1.55)),
        "paragraph_gap": rng.choice((1.9, 2.1, 2.3)),
        "indent_em": rng.choice((0.0, 1.0, 1.5, 2.0)),
        "gray": rng.choice((30, 60, 110, 150, 185)),
        "paragraphs": rng.randint(3, 5),
        "font": font_path().name,
    }


def template_signature(kind, source, style):
    payload = dict(style)
    payload["negative_kind"] = kind
    payload["source_family"] = hashlib.sha256(("family:" + kind + ":" + source).encode()).hexdigest()
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def draw_paragraph(draw, rng, x, y, max_width, font, fill, lines_count, indent, style):
    line_boxes = []
    space = draw.textlength(" ", font=font)
    gap = int(round(style["font_size"] * style["line_gap"]))
    for li in range(lines_count):
        text = random_words(rng, rng.randint(7, 10))
        words = text.split(" ")
        line = ""
        for word in words:
            candidate = word if not line else line + " " + word
            if draw.textlength(candidate, font=font) <= max_width:
                line = candidate
            else:
                if not line:
                    line = word
                break
        if not line:
            line = random_words(rng, 2)
        xx = x + (int(round(style["font_size"] * indent)) if li == 0 else 0)
        bbox = draw.textbbox((xx, y), line, font=font)
        draw.text((xx, y), line, font=font, fill=fill)
        line_boxes.append((bbox[0] - 2, bbox[1] - 2, bbox[2] + 2, bbox[3] + 2))
        y += gap
    bx0 = min(b[0] for b in line_boxes)
    by0 = min(b[1] for b in line_boxes)
    bx1 = max(b[2] for b in line_boxes)
    by1 = max(b[3] for b in line_boxes)
    return {"category_type": "text_block", "ignore": False, "box": [max(0, bx0), max(0, by0), min(W, bx1), min(H, by1)]}, y


def render_positive(style, rng):
    img = Image.new("RGB", (W, H), "white")
    draw = ImageDraw.Draw(img)
    font = ImageFont.truetype(str(font_path()), style["font_size"])
    fill = (style["gray"],) * 3
    x0 = style["margin_left"]
    max_width = W - x0 - style["margin_right"]
    y = 150 + rng.randint(0, 80)
    objects = []
    contents = []
    gap = int(round(style["font_size"] * style["line_gap"]))
    for _ in range(style["paragraphs"]):
        lines = rng.randint(2, 4)
        obj, y = draw_paragraph(draw, rng, x0, y, max_width, font, fill, lines, style["indent_em"], style)
        objects.append(obj)
        y += int(round(gap * (style["paragraph_gap"] - 1.3)))
    return img, objects, " ".join(str(o["box"]) for o in objects)


def draw_text_block(draw, x, y, width, font, text, fill=(35, 35, 35)):
    words = text.split(" ")
    lines = []
    line = ""
    for word in words:
        cand = word if not line else line + " " + word
        if draw.textlength(cand, font=font) <= width:
            line = cand
        else:
            if line:
                lines.append(line)
            line = word
    if line:
        lines.append(line)
    boxes = []
    for ln in lines:
        bbox = draw.textbbox((x, y), ln, font=font)
        draw.text((x, y), ln, font=font, fill=fill)
        boxes.append((bbox[0] - 2, bbox[1] - 2, bbox[2] + 2, bbox[3] + 2))
        y += int(round(font.size * 1.4))
    if not boxes:
        return y
    return y, [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)]


def make_negative(kind, style, rng):
    base, _, _ = render_positive(style, random.Random(rng.randint(0, 10**9)))
    if kind == "skewed":
        angle = rng.choice((3.0, -3.0, 4.5, -4.5))
        rotated = base.rotate(angle, resample=Image.BICUBIC, fillcolor="white")
        objects = [{"category_type": "text_block", "ignore": False, "box": [0, 0, 1, 1],
                    "geometry_unknown": True}]
        return rotated, objects, "skewed"
    img = base
    draw = ImageDraw.Draw(img)
    font = ImageFont.truetype(str(font_path()), 24)
    small = ImageFont.truetype(str(font_path()), 18)
    if kind == "double_column":
        img = Image.new("RGB", (W, H), "white")
        draw = ImageDraw.Draw(img)
        objects = []
        for col, x0 in enumerate((105, 640)):
            y = 150
            for _ in range(4):
                lines = rng.randint(3, 4)
                obj, y = draw_paragraph(draw, rng, x0, y, 440, font, (35, 35, 35), lines, 0.0, style)
                objects.append(obj)
                y += 22
        return img, objects, "double_column"
    if kind == "borderless_table":
        img = Image.new("RGB", (W, H), "white")
        draw = ImageDraw.Draw(img)
        cols = [130, 370, 610, 850]
        y = 220
        objects = []
        for row in range(9):
            for col, x in enumerate(cols):
                txt = ("col" if row == 0 else str(rng.randint(10, 99))) if col < 3 else random_words(rng, 1, False)
                draw.text((x, y), txt, font=font, fill=(30, 30, 30))
            y += 58
        objects.append({"category_type": "table", "ignore": False, "box": [120, 200, 1100, y - 10]})
        return img, objects, kind
    if kind == "ruled_table":
        img = Image.new("RGB", (W, H), "white")
        draw = ImageDraw.Draw(img)
        x0, y0, x1, y1 = 120, 220, 1080, 1050
        for r in range(11):
            yy = y0 + (y1 - y0) * r // 10
            draw.line((x0, yy, x1, yy), fill=(40, 40, 40), width=2)
        for c in range(5):
            xx = x0 + (x1 - x0) * c // 4
            draw.line((xx, y0, xx, y1), fill=(40, 40, 40), width=2)
        for r in range(10):
            for c in range(4):
                draw.text((x0 + (x1 - x0) * c // 4 + 18, y0 + (y1 - y0) * r // 10 + 16),
                          f"{r}-{c}" if c else random_words(rng, 1, False), font=small, fill=(35, 35, 35))
        objects = [{"category_type": "table", "ignore": False, "box": [x0, y0, x1, y1]}]
        return img, objects, kind
    if kind == "title_header_footer":
        img = Image.new("RGB", (W, H), "white")
        draw = ImageDraw.Draw(img)
        draw.text((140, 60), random_words(rng, 5), font=small, fill=(60, 60, 60))
        title_font = ImageFont.truetype(str(font_path()), 44)
        draw.text((150, 120), random_words(rng, 4), font=title_font, fill=(20, 20, 20))
        y = 260
        objects = [{"category_type": "header", "ignore": False, "box": [138, 58, 1000, 84]},
                   {"category_type": "title", "ignore": False, "box": [148, 118, 1050, 180]}]
        for _ in range(3):
            obj, y = draw_paragraph(draw, rng, 150, y, 900, font, (30, 30, 30), 4, 0.0, style)
            objects.append(obj)
            y += 28
        draw.text((120, 1600), random_words(rng, 5), font=small, fill=(70, 70, 70))
        draw.text((1060, 1640), "17", font=small, fill=(50, 50, 50))
        objects += [{"category_type": "footer", "ignore": False, "box": [118, 1598, 1000, 1624]},
                    {"category_type": "page_number", "ignore": False, "box": [1058, 1638, 1100, 1664]}]
        return img, objects, kind
    if kind == "display_formula":
        img = Image.new("RGB", (W, H), "white")
        draw = ImageDraw.Draw(img)
        objects = []
        y = 150
        obj, y = draw_paragraph(draw, rng, 150, y, 900, font, (30, 30, 30), 4, 0.0, style)
        objects.append(obj)
        formula_font = ImageFont.truetype(str(font_path()), 34)
        draw.text((390, y + 60), "f(x) = sum_i a_i x_i + 1", font=formula_font, fill=(35, 35, 35))
        objects.append({"category_type": "display_formula", "ignore": False, "box": [380, y + 50, 1000, y + 125]})
        y += 190
        obj, y = draw_paragraph(draw, rng, 150, y, 900, font, (30, 30, 30), 4, 0.0, style)
        objects.append(obj)
        return img, objects, kind
    if kind == "image_text":
        img = Image.new("RGB", (W, H), "white")
        draw = ImageDraw.Draw(img)
        draw.rectangle((760, 180, 1040, 460), fill=(180, 200, 220), outline=(40, 70, 110), width=3)
        draw.ellipse((800, 230, 900, 330), fill=(220, 180, 90))
        objects = [{"category_type": "image", "ignore": False, "box": [760, 180, 1040, 460]}]
        y = 180
        for _ in range(4):
            obj, y = draw_paragraph(draw, rng, 130, y, 560, font, (30, 30, 30), 4, 0.0, style)
            objects.append(obj)
            y += 26
        return img, objects, kind
    if kind == "page_number_trap":
        img = Image.new("RGB", (W, H), "white")
        draw = ImageDraw.Draw(img)
        y = 150
        objects = []
        for _ in range(4):
            obj, y = draw_paragraph(draw, rng, 150, y, 900, font, (30, 30, 30), 4, 0.0, style)
            objects.append(obj)
            y += 28
        draw.text((1080, 1630), "2024", font=small, fill=(50, 50, 50))
        objects.append({"category_type": "page_number", "ignore": False, "box": [1078, 1628, 1140, 1656]})
        return img, objects, kind
    raise ValueError("unknown negative kind " + kind)


def make_page(kind, source, page_index=0):
    style = make_style("positive" if kind == "positive" else kind, source)
    rng = new_rng(kind + str(page_index), source)
    if kind == "positive":
        img, objects, digest_extra = render_positive(style, rng)
        expected_take = True
    else:
        img, objects, digest_extra = make_negative(kind, style, rng)
        expected_take = False
    template_sha = template_signature(kind, source, style)
    content_sha = sha_text(source + ":" + str(page_index) + ":" + digest_extra + ":" + json.dumps(objects, sort_keys=True))
    return img, {
        "source": source, "page_index": page_index, "kind": kind,
        "expected_take": expected_take, "template_sha256": template_sha,
        "content_sha256": content_sha, "objects": objects, "style": style,
    }


def build_dataset(out_dir, which="dev"):
    out = Path(out_dir)
    if out.exists():
        raise ValueError("use a fresh synthetic dataset directory")
    out.mkdir(parents=True)
    img_dir = out / "images"
    img_dir.mkdir()
    records = []
    if which == "dev":
        sources = [(f"dev-pos-{i:03d}", "positive") for i in range(20)] + \
                  [(f"dev-neg-{i:03d}", NEGATIVES[i % len(NEGATIVES)]) for i in range(20)]
        for source, kind in sources:
            for page_index in range(6):
                img, rec = make_page(kind, source, page_index)
                page_id = f"{source}-p{page_index}"
                img.save(img_dir / (page_id + ".png"))
                rec["id"] = page_id
                rec["split"] = "dev"
                records.append(rec)
    elif which == "S":
        for i in range(60):
            source = f"S-pos-{i:03d}"
            img, rec = make_page("positive", source, 0)
            rec["id"] = source
            rec["split"] = "S"
            img.save(img_dir / (source + ".png"))
            records.append(rec)
        for i in range(60):
            source = f"S-neg-{i:03d}"
            kind = NEGATIVES[i % len(NEGATIVES)]
            img, rec = make_page(kind, source, 0)
            rec["id"] = source
            rec["split"] = "S"
            img.save(img_dir / (source + ".png"))
            records.append(rec)
    else:
        raise ValueError("unknown dataset")
    (out / "truth.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False, sort_keys=True) for r in records) + "\n", encoding="utf-8")
    print("wrote", out, "pages", len(records))


def audit_disjoint(dev_truth, s_truth):
    dev_sources = {r["source"] for r in dev_truth}
    s_sources = {r["source"] for r in s_truth}
    require(not (dev_sources & s_sources), "source overlap between Dev and S")
    require(len(s_sources) == 120 and len(s_truth) == 120, "S must have 120 unique sources and pages")
    dev_templates = {r["template_sha256"] for r in dev_truth}
    s_templates = {r["template_sha256"] for r in s_truth}
    require(len(s_templates) == 120, "S templates not unique")
    require(not (dev_templates & s_templates), "template overlap between Dev and S")
    dev_contents = {r["content_sha256"] for r in dev_truth}
    s_contents = {r["content_sha256"] for r in s_truth}
    require(len(s_contents) == 120 and not (dev_contents & s_contents), "content hash overlap")
    return {"dev_pages": len(dev_truth), "dev_sources": len(dev_sources), "s_pages": len(s_truth),
            "s_sources": len(s_sources), "s_positive": sum(1 for r in s_truth if r["expected_take"]),
            "s_negative": sum(1 for r in s_truth if not r["expected_take"]),
            "template_overlap": 0, "source_overlap": 0, "content_overlap": 0}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--which", choices=("dev", "S"), required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()
    build_dataset(a.out, a.which)


if __name__ == "__main__":
    main()
