"""Challenge-set generation, negative hard cases and the frozen R008 C5 filter."""
from __future__ import annotations

from collections import Counter
from io import BytesIO
import json
from pathlib import Path
import sys

import numpy as np
from PIL import Image, ImageDraw

from . import fonts as fontmod
from .fonts import font_for, resolve_font
from .render import render_plan, source_code_sha, write_manifest, load_manifest, SIMULATOR_VERSION
from .schema import BoundingBox, Reference, sha256_bytes, sha256_json
from .textgen import make_sample_plan, serialize

NEGATIVE_TYPES = ("two_columns", "table_like", "formula_superscript",
                  "touching_lines", "truncated", "rotated")
DEV_PER_GROUP = 40
HOLDOUT_PER_GROUP = 20
DEV_NEG_PER_TYPE = 30
HOLDOUT_NEG_PER_TYPE = 15


def _sd(root: Path):
    support = root / "task" / "R008" / "support"
    if str(support) not in sys.path:
        sys.path.insert(0, str(support))


def screen_image(path: Path, root: Path | None = None) -> dict:
    from scripts.r008.pixels import rgb_to_gray
    from PIL import Image as _Image
    if root is not None:
        _sd(Path(root))
    import screen
    with _Image.open(path) as im:
        rgb = im.convert("RGB")
        w, h = rgb.size
        gray = rgb_to_gray(rgb.tobytes(), w, h)
    value = screen.classify(label="body", scheduled=True, pixels=gray, w=w, h=h)
    return {"code": value.code, "reason": value.reason, "bands": value.bands}


def _layout(index: int, split: str, family: str, font_size: int, *, baseline=False):
    supports_bold = None
    try:
        supports_bold = resolve_font(family, bold=True).style_key == "bold"
    except Exception:
        supports_bold = False
    bold = bool(index % 11 == 0 and supports_bold)
    italic = bool(index % 13 == 0 and family in ("Arial", "TimesNewRoman")
                  and resolve_font(family, italic=True).style_key == "italic")
    style = ("bold" if bold else "") + ("italic" if italic else "") or "normal"
    degradations = []
    if not baseline:
        kind = index % 8
        if kind == 1:
            degradations = [{"name": "jpeg", "params": {"quality": 92}}]
        elif kind == 2:
            degradations = [{"name": "gaussian_blur", "params": {"radius": 0.35}}]
        elif kind == 3:
            degradations = [{"name": "noise", "params": {"sigma": 1.2}}]
        elif kind == 4:
            degradations = [{"name": "brightness", "params": {"factor": 0.96}}]
        elif kind == 5:
            degradations = [{"name": "contrast", "params": {"factor": 0.94}}]
        elif kind == 6:
            degradations = [{"name": "shadow", "params": {"strength": 0.04}}]
        elif kind == 7:
            degradations = [{"name": "background_texture", "params": {"amplitude": 1.5, "phase": index}}]
    background = (250, 248, 240) if index % 29 == 0 else (255, 255, 255)
    foreground = (25, 25, 25) if index % 29 == 0 else ((70, 70, 70) if index % 43 == 0 else (0, 0, 0))
    layout = {
        "font_size": font_size, "font_style": style,
        "line_spacing": 1.55 + (index % 3) * 0.12,
        "paragraph_gap": font_size * .85,
        "letter_spacing": 0.25 if index % 17 == 0 else 0.0,
        "padding_x": 32, "padding_y": 24,
        "alignment": "left", "dpi": (120, 150, 200)[index % 3],
        "background": background, "foreground": foreground,
        "context_pad": 32 if index % 6 == 0 else 0,
        "rotation_deg": (0.7 if index % 19 == 0 else (-0.6 if index % 23 == 0 else 0.0)),
    }
    if baseline:
        layout["font_size"] = 28
        layout["padding_y"] = 0
        layout["context_pad"] = 0
        layout["rotation_deg"] = 0.0
    return layout, degradations


def _negative_plan(kind: str, index: int, language: str, split: str, family: str):
    if kind == "two_columns":
        lines = [["Left column line one.", "Left column line two."],
                 ["Right column line one.", "Right column line two."]]
        return {"visual_lines": [lines[0][0], lines[1][0]], "boundary_types": ["HARD_BREAK"],
                "logical_text": lines[0][0] + "\n" + lines[1][0], "lines": lines,
                "language": "en", "split": split, "font_family": family,
                "font_size": 26, "mode": kind, "content_type": kind, "content_tags": [kind],
                "line_count": 2, "template_family": f"{split}-negative-{kind}-v1"}
    if kind == "table_like":
        rows = [["Q1", "Q2", "Q3"], ["12.5", "18.0", "9.75"], ["alpha", "beta", "gamma"]]
        lines = ["  ".join(row) for row in rows]
        return {"visual_lines": lines, "boundary_types": ["HARD_BREAK", "HARD_BREAK"],
                "logical_text": "\n".join(lines), "rows": rows, "language": "en",
                "split": split, "font_family": family, "font_size": 26, "mode": kind,
                "content_type": kind, "content_tags": [kind], "line_count": 3,
                "template_family": f"{split}-negative-{kind}-v1"}
    if kind == "formula_superscript":
        lines = ["x² + y = 3", "∑ aₙ = 1.0 + ε", "H₂O and CO₂ balance"]
        return {"visual_lines": lines, "boundary_types": ["HARD_BREAK", "HARD_BREAK"],
                "logical_text": "\n".join(lines), "language": "en", "split": split,
                "font_family": "MicrosoftYaHei", "font_size": 26, "mode": kind,
                "content_type": kind, "content_tags": [kind], "line_count": 3,
                "template_family": f"{split}-negative-{kind}-v1"}
    if kind == "touching_lines":
        lines = ["First line is too close to the next line.",
                 "Second line touches the first line."]
        return {"visual_lines": lines, "boundary_types": ["HARD_BREAK"],
                "logical_text": "\n".join(lines), "language": "en", "split": split,
                "font_family": family, "font_size": 26, "mode": kind, "content_type": kind,
                "content_tags": [kind], "line_count": 2,
                "template_family": f"{split}-negative-{kind}-v1"}
    if kind == "truncated":
        lines = ["This line is intentionally cut at the right canvas edge and keeps going.",
                 "A second line is visible below the clipped line."]
        return {"visual_lines": lines, "boundary_types": ["HARD_BREAK"],
                "logical_text": "\n".join(lines), "language": "en", "split": split,
                "font_family": family, "font_size": 26, "mode": kind, "content_type": kind,
                "content_tags": [kind], "line_count": 2,
                "template_family": f"{split}-negative-{kind}-v1"}
    if kind == "rotated":
        lines = ["Rotated line one for orientation risk.", "Rotated line two for orientation risk."]
        return {"visual_lines": lines, "boundary_types": ["HARD_BREAK"],
                "logical_text": "\n".join(lines), "language": "en", "split": split,
                "font_family": family, "font_size": 26, "mode": kind, "content_type": kind,
                "content_tags": [kind], "line_count": 2,
                "template_family": f"{split}-negative-{kind}-v1"}
    raise ValueError(kind)


def render_negative(kind: str, index: int, out_path: Path, manifest_binding: str,
                    split: str = "dev", font_size: int = 26,
                    sample_key: str | None = None) -> dict:
    family = "MicrosoftYaHei" if kind in ("formula_superscript", "table_like") else (
        "Arial" if split == "dev" else "TimesNewRoman")
    plan = _negative_plan(kind, index, plan_language := "en", split, family)
    asset = resolve_font(family)
    font = fontmod._pil_font(asset.path, font_size)
    background = (255, 255, 255)
    degrade = []
    if kind == "two_columns":
        image = Image.new("RGB", (700, 220), background)
        draw = ImageDraw.Draw(image)
        for c, x in enumerate((36, 370)):
            for r, text in enumerate(plan["lines"][c]):
                draw.text((x, 36 + r * 58), text, font=font, fill=(0, 0, 0))
    elif kind == "table_like":
        image = Image.new("RGB", (700, 230), background)
        draw = ImageDraw.Draw(image)
        for y in (35, 100, 165, 220):
            draw.line((30, y, 670, y), fill=(0, 0, 0), width=2)
        for x in (30, 250, 460, 670):
            draw.line((x, 35, x, 220), fill=(0, 0, 0), width=2)
        for r, row in enumerate(plan["rows"]):
            for c, text in enumerate(row):
                draw.text((40 + c * 215, 55 + r * 65), text, font=font, fill=(0, 0, 0))
    elif kind == "formula_superscript":
        image = Image.new("RGB", (700, 220), background)
        draw = ImageDraw.Draw(image)
        for r, text in enumerate(plan["visual_lines"]):
            draw.text((40, 35 + r * 58), text, font=font, fill=(0, 0, 0))
        degrade = [{"name": "gaussian_blur", "params": {"radius": 0.4}}]
    elif kind == "touching_lines":
        image = Image.new("RGB", (700, 150), background)
        draw = ImageDraw.Draw(image)
        for r, text in enumerate(plan["visual_lines"]):
            draw.text((36, 38 + r * 28), text, font=font, fill=(0, 0, 0))
    elif kind == "truncated":
        image = Image.new("RGB", (620, 190), background)
        draw = ImageDraw.Draw(image)
        for r, text in enumerate(plan["visual_lines"]):
            draw.text((-50 if r == 0 else 36, 34 + r * 58), text, font=font, fill=(0, 0, 0))
    elif kind == "rotated":
        image = Image.new("RGB", (700, 220), background)
        draw = ImageDraw.Draw(image)
        for r, text in enumerate(plan["visual_lines"]):
            draw.text((36, 42 + r * 58), text, font=font, fill=(0, 0, 0))
        image = image.rotate(8, resample=Image.Resampling.BICUBIC, expand=True, fillcolor=background)
        degrade = []
    else:
        raise ValueError(kind)
    if kind == "table_like":
        # Grid lines are intentional structural signals; not a font/glyph failure.
        pass
    out_path.parent.mkdir(parents=True, exist_ok=True)
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    raw = buffer.getvalue()
    out_path.write_bytes(raw)
    rgb = np.asarray(image.convert("RGB"), dtype=np.uint8)
    reference = Reference.make(plan["logical_text"], plan["visual_lines"], plan["boundary_types"])
    return {
        "sample_key": sample_key or f"challenge-{split}-negative-{index:04d}-{kind}",
        "generator_version": SIMULATOR_VERSION, "split": split, "seed": 19000 + index,
        "template_family": plan["template_family"], "language": plan["language"],
        "logical_text": plan["logical_text"], "visual_lines": plan["visual_lines"],
        "boundary_types": plan["boundary_types"], "region_bbox": [0, 0, image.size[0], image.size[1]],
        "line_bboxes": [], "glyph_or_cluster_bboxes": [],
        "font_family": family, "font_style": "normal", "font_file_sha256": asset.sha256,
        "font_size": font_size, "dpi": 150, "canvas_width": image.size[0],
        "canvas_height": image.size[1], "background": list(background),
        "foreground": [0, 0, 0], "render_parameters": {"negative_kind": kind},
        "degradation_parameters": degrade, "degradation_order": [d.get("name") for d in degrade],
        "applied_degradations": degrade, "pixel_sha256": sha256_bytes(rgb.tobytes()),
        "image_file_sha256": sha256_bytes(raw), "reference_sha256": reference.logical_sha256,
        "manifest_binding": manifest_binding, "source_code_sha": source_code_sha(),
        "transform": {"matrix": [[1, 0, 0], [0, 1, 0], [0, 0, 1]], "context": kind,
                      "rotation_deg": 8.0 if kind == "rotated" else 0.0},
        "positive_or_negative": "negative", "negative_type": kind,
        "mode": kind, "content_type": kind, "content_tags": [kind], "line_count": plan["line_count"],
        "quality_status": "negative_hard", "failure_reason": None,
        "checks": {"negative_intentional": True, "positive_glyph_contract": "not applicable"},
    }


def generate_challenge(split: str, out_dir: Path, *, root: Path,
                       generator_version: str = SIMULATOR_VERSION,
                       baseline: bool = False, limit_groups: int | None = None):
    out_dir = Path(out_dir)
    images = out_dir / "images"
    images.mkdir(parents=True, exist_ok=True)
    per_group = DEV_PER_GROUP if split == "dev" else HOLDOUT_PER_GROUP
    neg_per_type = DEV_NEG_PER_TYPE if split == "dev" else HOLDOUT_NEG_PER_TYPE
    manifest_binding = f"r010-challenge-{split}-{generator_version}"
    records = []
    failures = []
    index = 0
    for language in ("zh", "en", "mixed"):
        for n_lines in (2, 3, 4):
            for group_i in range(per_group):
                if limit_groups is not None and group_i >= limit_groups:
                    continue
                family = "Arial" if baseline else font_for(language, split)
                plan = make_sample_plan(index, language, n_lines, split,
                                        family=family, font_size=26,
                                        mode=None)
                layout, degradations = _layout(index, split, family, 26, baseline=baseline)
                if baseline:
                    layout["width"] = 640
                key = f"challenge-{split}-pos-{index:04d}"
                path = images / f"{key}.png"
                record = render_plan(plan, path, seed=101000 + index, split=split,
                                     sample_key=key, generator_version=generator_version,
                                     manifest_binding=manifest_binding, layout=layout,
                                     degradations=degradations)
                record["screen"] = screen_image(path, root)
                record["generation_attempt"] = index + 1
                records.append(record)
                if record["quality_status"] != "valid":
                    failures.append({"sample_key": key, "failure_reason": record["failure_reason"],
                                     "quality_status": record["quality_status"]})
                index += 1
    positives = len(records)
    for kind_i, kind in enumerate(NEGATIVE_TYPES):
        for j in range(neg_per_type):
            if limit_groups is not None and j >= limit_groups:
                continue
            n_index = kind_i * 1000 + j
            key = f"challenge-{split}-neg-{kind}-{j:04d}"
            path = images / f"{key}.png"
            record = render_negative(kind, n_index, path, manifest_binding, split=split,
                                     font_size=26, sample_key=key)
            record["generator_version"] = generator_version
            record["screen"] = screen_image(path, root)
            record["generation_attempt"] = len(records) + 1
            records.append(record)
    manifest_sha = write_manifest(records, out_dir / "manifest.jsonl")
    manifest = {
        "schema": "r010.challenge.manifest.v1", "split": split,
        "generator_version": generator_version, "baseline": baseline,
        "manifest_sha256": manifest_sha, "count": len(records),
        "positives": positives, "negatives": len(records) - positives,
        "valid_positives": sum(r.get("positive_or_negative") == "positive"
                               and r.get("quality_status") == "valid" for r in records),
        "quality_failures": len(failures),
        "c5": sum(r.get("screen", {}).get("code") == "C5" for r in records),
        "screen": dict(Counter(r.get("screen", {}).get("code") for r in records)),
        "positive_by_group": {
            f"{lang}:{n}": sum(1 for r in records if r.get("positive_or_negative") == "positive"
                               and r.get("language") == lang and r.get("line_count") == n
                               and r.get("quality_status") in ("valid", "failed"))
            for lang in ("zh", "en", "mixed") for n in (2, 3, 4)
        },
        "failures": failures[:100],
        "failure_count": len(failures),
        "source_code_sha": source_code_sha(),
    }
    (out_dir / "summary.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                                           encoding="utf-8", newline="\n")
    return manifest


def manifest_summary(manifest_path: Path):
    records = load_manifest(manifest_path)
    return {
        "count": len(records),
        "positive_or_negative": dict(Counter(r.get("positive_or_negative") for r in records)),
        "quality_status": dict(Counter(r.get("quality_status") for r in records)),
        "screen": dict(Counter((r.get("screen") or {}).get("code") for r in records)),
        "font_family": dict(Counter(r.get("font_family") for r in records)),
        "line_count_positive": dict(Counter(str(r.get("line_count")) for r in records
                                            if r.get("positive_or_negative") == "positive")),
        "language": dict(Counter(r.get("language") for r in records)),
        "boundary_types": dict(Counter(b for r in records
                                       if r.get("positive_or_negative") == "positive"
                                       for b in r.get("boundary_types", []))),
        "content_tags": dict(Counter(tag for r in records
                                     if r.get("positive_or_negative") == "positive"
                                     for tag in r.get("content_tags", []))),
    }
