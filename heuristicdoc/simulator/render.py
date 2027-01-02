"""Deterministic C5 region rendering, crop bookkeeping and image degradation."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
from io import BytesIO
import json
from pathlib import Path
import random
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter
Image.init()

from . import fonts as fontmod
from .fonts import font_for, resolve_font
from .schema import BoundingBox, Degradation, Reference, Transform, sha256_bytes, sha256_json
from .textgen import BOUNDARY_TYPES, make_sample_plan, serialize


SIMULATOR_VERSION = "r010-sim-v1"


def source_code_sha() -> str:
    """Hash R010 simulator source files (order deterministic, no private paths)."""
    root = Path(__file__).resolve().parents[2]
    files = list((root / "heuristicdoc" / "simulator").glob("*.py"))
    files += list((root / "scripts" / "r010").glob("*.py"))
    payload = []
    for path in sorted(files, key=lambda p: p.as_posix()):
        payload.append((path.relative_to(root).as_posix(), sha256_bytes(path.read_bytes())))
    return sha256_json(payload)


def _font_available(family, style):
    try:
        return resolve_font(family, bold="bold" in style, italic="italic" in style).style_key == style
    except Exception:
        return False


def _rgb_tensor(image: Image.Image):
    return np.asarray(image.convert("RGB"), dtype=np.uint8)


def _union(boxes):
    if not boxes:
        return None
    return BoundingBox(min(b.x0 for b in boxes), min(b.y0 for b in boxes),
                       max(b.x1 for b in boxes), max(b.y1 for b in boxes))


def _rotate_rgb(image, matrix, size, background):
    import cv2
    arr = np.asarray(image.convert("RGB"), dtype=np.uint8)
    moved = cv2.warpAffine(arr, matrix, size, flags=cv2.INTER_CUBIC,
                           borderMode=cv2.BORDER_CONSTANT, borderValue=tuple(background))
    return Image.fromarray(moved, "RGB")


def _rotation_matrix(w, h, degrees):
    import cv2
    import math
    raw = cv2.getRotationMatrix2D((w / 2.0, h / 2.0), degrees, 1.0)
    corners = np.array([[0, 0, 1], [w, 0, 1], [w, h, 1], [0, h, 1]], dtype=float).T
    moved = raw @ corners
    minx, miny = float(moved[0].min()), float(moved[1].min())
    maxx, maxy = float(moved[0].max()), float(moved[1].max())
    out_w, out_h = int(math.ceil(maxx - minx)), int(math.ceil(maxy - miny))
    raw[0, 2] -= minx
    raw[1, 2] -= miny
    return raw, out_w, out_h


def _perspective_matrix(w, h, inset=0.015):
    import cv2
    d = max(1.0, inset * min(w, h))
    src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    dst = np.float32([[d, d * .4], [w - d * .3, d], [w - d, h - d * .4], [d * .4, h - d]])
    matrix = cv2.getPerspectiveTransform(src, dst)
    return matrix, w, h


def _perspective_rgb(image, matrix, size, background):
    import cv2
    arr = np.asarray(image.convert("RGB"), dtype=np.uint8)
    moved = cv2.warpPerspective(arr, matrix, size, flags=cv2.INTER_CUBIC,
                                borderMode=cv2.BORDER_CONSTANT, borderValue=tuple(background))
    return Image.fromarray(moved, "RGB")


def _apply_degradation(image: Image.Image, spec: dict, rng: random.Random, background):
    name = spec.get("name")
    p = spec.get("params") or {}
    if name == "gaussian_blur":
        return image.filter(ImageFilter.GaussianBlur(radius=float(p.get("radius", .4))))
    if name == "motion_blur":
        import cv2
        k = int(p.get("kernel", 3))
        angle = float(p.get("angle", 0.0))
        kernel = np.zeros((k, k), dtype=np.float32)
        center = k // 2
        kernel[center, :] = 1.0 / k
        if angle:
            matrix = cv2.getRotationMatrix2D((center, center), angle, 1.0)
            kernel = cv2.warpAffine(kernel, matrix, (k, k), flags=cv2.INTER_LINEAR)
            if kernel.sum() == 0:
                kernel[center, :] = 1.0 / k
            kernel = kernel / kernel.sum()
        arr = np.asarray(image.convert("RGB"), dtype=np.float32)
        arr = cv2.filter2D(arr, -1, kernel)
        return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")
    if name == "jpeg":
        quality = int(p.get("quality", 92))
        buffer = BytesIO()
        image.save(buffer, format="JPEG", quality=quality, subsampling=0)
        return Image.open(BytesIO(buffer.getvalue())).convert("RGB")
    if name == "scale":
        factor = float(p.get("factor", 1.0))
        w, h = image.size
        size = (max(1, round(w * factor)), max(1, round(h * factor)))
        return image.resize(size, Image.Resampling.BILINEAR).resize((w, h), Image.Resampling.BILINEAR)
    if name == "noise":
        sigma = float(p.get("sigma", 1.5))
        arr = np.asarray(image.convert("RGB"), dtype=np.float32)
        noise = np.array([[rng.gauss(0, sigma) for _ in range(3)]], dtype=np.float32)
        # Independent per-pixel Gaussian noise for a deterministic seed.
        np_rng = np.random.default_rng(rng.randrange(1 << 32))
        arr = arr + np_rng.normal(0, sigma, arr.shape).astype(np.float32)
        return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")
    if name == "brightness":
        return ImageEnhance.Brightness(image).enhance(float(p.get("factor", .96)))
    if name == "contrast":
        return ImageEnhance.Contrast(image).enhance(float(p.get("factor", .95)))
    if name == "shadow":
        arr = np.asarray(image.convert("RGB"), dtype=np.float32)
        h, w = arr.shape[:2]
        yy, xx = np.mgrid[0:h, 0:w]
        strength = float(p.get("strength", .05))
        grad = strength * ((xx / max(1, w - 1)) * .6 + (yy / max(1, h - 1)) * .4)
        arr = arr * (1.0 - grad[..., None])
        return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")
    if name == "background_texture":
        arr = np.asarray(image.convert("RGB"), dtype=np.float32)
        h, w = arr.shape[:2]
        yy, xx = np.mgrid[0:h, 0:w]
        amp = float(p.get("amplitude", 2.0))
        phase = float(p.get("phase", 0.0))
        texture = amp * (np.sin((xx + phase) / 17.0) * .5 + np.sin(yy / 23.0) * .5)
        arr = arr + texture[..., None]
        return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")
    if name == "occlusion":
        im = image.copy()
        draw = ImageDraw.Draw(im)
        x0, y0, x1, y1 = p.get("bbox", [0, 0, 1, 1])
        draw.rectangle([x0, y0, x1, y1], fill=tuple(p.get("color", background)))
        return im
    if name == "truncate":
        x0, y0, x1, y1 = p.get("bbox", [0, 0, image.size[0], image.size[1]])
        return image.crop((x0, y0, x1, y1))
    if name in ("rotate", "skew", "perspective"):
        return image  # geometry transforms are applied with box transforms in the caller
    raise ValueError("unknown degradation " + repr(name))


def _degradation_output_size(image, specs):
    w, h = image.size
    for spec in specs:
        if spec.get("name") in ("rotate", "skew", "perspective"):
            raise ValueError("geometry degradation should be handled separately")
        if spec.get("name") == "truncate":
            x0, y0, x1, y1 = spec.get("params", {}).get("bbox", [0, 0, w, h])
            w, h = int(x1 - x0), int(y1 - y0)
    return w, h


def _line_geometry(plan, font, font_size, *, line_spacing, paragraph_gap,
                   padding_x, padding_y, letter_spacing, alignment, width):
    text_widths = []
    for text in plan["visual_lines"]:
        text_widths.append(font.getlength(text) + letter_spacing * max(0, len(text) - 1))
    content_w = max(1, width - 2 * padding_x)
    y = padding_y
    line_positions = []
    for i, (text, text_w) in enumerate(zip(plan["visual_lines"], text_widths)):
        if i:
            boundary = plan["boundary_types"][i - 1]
            if boundary == "PARAGRAPH_BREAK":
                y += paragraph_gap
            elif boundary == "HARD_BREAK":
                y += paragraph_gap * .18
        if alignment == "center":
            x = padding_x + max(0.0, (content_w - text_w) / 2.0)
        elif alignment == "right":
            x = padding_x + max(0.0, content_w - text_w)
        else:
            x = padding_x
        line_positions.append((x, y))
        y += font_size * line_spacing
    return line_positions, y - font_size * line_spacing


def _render_lines(image: Image.Image, plan, font, font_size, positions, *, letter_spacing,
                  foreground, origin_offset=(0.0, 0.0)):
    draw = ImageDraw.Draw(image)
    ox, oy = origin_offset
    line_boxes = []
    glyph_boxes = []
    for text, (x, y) in zip(plan["visual_lines"], positions):
        x = x + ox
        y = y + oy
        cursor = x
        glyphs = []
        for ch in text:
            advance = font.getlength(ch) + letter_spacing
            if not ch.isspace():
                bbox = draw.textbbox((cursor, y), ch, font=font)
                if bbox[2] > bbox[0] and bbox[3] > bbox[1]:
                    glyphs.append(BoundingBox(*bbox))
                draw.text((cursor, y), ch, font=font, fill=foreground)
            cursor += advance
        if not glyphs:
            raise ValueError("visual line has no glyph ink")
        box = _union(glyphs)
        line_boxes.append(box)
        glyph_boxes.append(glyphs)
    return line_boxes, glyph_boxes


def _validate_rendered(image, plan, font, font_size, line_boxes, glyph_boxes, *, positive):
    rgb = np.asarray(image.convert("RGB"), dtype=np.uint8)
    h, w = rgb.shape[:2]
    rgbf = rgb.astype(np.uint16)
    gray = ((77 * rgbf[..., 0] + 150 * rgbf[..., 1] + 29 * rgbf[..., 2] + 128) >> 8).astype(np.uint8)
    lo, hi = int(gray.min()), int(gray.max())
    threshold = (lo + hi) // 2
    checks = {"serialization_exact": serialize(plan["visual_lines"], plan["boundary_types"]) == plan["logical_text"]}
    serialized = serialize(plan["visual_lines"], plan["boundary_types"])
    checks["serialization_exact"] = serialized == plan["logical_text"] and serialized.replace("\r\n", "\n") == plan["logical_text"]
    in_bounds = True
    inside_canvas_boxes = []
    for lb, gl in zip(line_boxes, glyph_boxes):
        if not lb.contained_in(BoundingBox(0, 0, w, h)):
            in_bounds = False
        for gb in gl:
            if not gb.contained_in(BoundingBox(0, 0, w, h)):
                in_bounds = False
    checks["line_boxes_in_canvas"] = in_bounds
    checks["expected_glyph_boxes"] = sum(len(g) for g in glyph_boxes)
    glyphs_with_ink = 0
    glyphs_checked = 0
    for gl in glyph_boxes:
        for gb in gl:
            gx0, gy0, gx1, gy1 = gb.as_list()
            x0 = max(0, int(np.floor(gx0)))
            y0 = max(0, int(np.floor(gy0)))
            x1 = min(w, max(x0 + 1, int(np.ceil(gx1))))
            y1 = min(h, max(y0 + 1, int(np.ceil(gy1))))
            glyphs_checked += 1
            patch = gray[y0:y1, x0:x1]
            if patch.size and int((patch <= threshold).sum()) > 0:
                glyphs_with_ink += 1
    checks["glyph_ink_count"] = glyphs_with_ink
    checks["glyph_coverage"] = glyphs_with_ink / glyphs_checked if glyphs_checked else 0.0
    checks["intended_glyph_visible"] = glyphs_with_ink == glyphs_checked
    checks["unexpected_truncation"] = not in_bounds
    # Font-level coverage is checked separately and propagated by the caller.
    return checks


def render_plan(plan: dict, out_path: Path, *, seed: int, split: str, sample_key: str,
                generator_version: str = SIMULATOR_VERSION, manifest_binding: str,
                layout: dict | None = None, degradations: list[dict] | None = None,
                negative_type: str | None = None) -> dict:
    layout = dict(layout or {})
    degradations = list(degradations or [])
    family = plan.get("font_family") or font_for(plan["language"], split)
    font_size = int(layout.get("font_size", plan.get("font_size", 26)))
    style = layout.get("font_style", "normal")
    bold = "bold" in style
    italic = "italic" in style
    asset = resolve_font(family, bold=bold, italic=italic)
    actual_style = asset.style_key
    font = fontmod._pil_font(asset.path, font_size)
    line_spacing = float(layout.get("line_spacing", 1.6))
    paragraph_gap = float(layout.get("paragraph_gap", font_size * .7))
    letter_spacing = float(layout.get("letter_spacing", 0.0))
    padding_x = int(layout.get("padding_x", 32))
    padding_y = int(layout.get("padding_y", 24))
    alignment = layout.get("alignment", "left")
    background = tuple(layout.get("background", (255, 255, 255)))
    foreground = tuple(layout.get("foreground", (0, 0, 0)))
    widths = [font.getlength(t) + letter_spacing * max(0, len(t) - 1)
              for t in plan["visual_lines"]]
    min_width = int(layout.get("width", max(640, int(max(widths)) + 2 * padding_x + 16)))
    width = max(int(layout.get("width", min_width)), int(max(widths)) + 2 * padding_x + 8)
    # If a fixed natural width was requested and the text does not fit, keep the
    # requested region and allow a deterministic font shrink only for that case.
    shrink_note = None
    if "width" in layout and width > int(layout["width"]):
        target = int(layout["width"])
        if target <= 2 * padding_x + 8:
            raise ValueError("requested width cannot contain the render padding")
        factor = (target - 2 * padding_x - 8) / max(1.0, max(widths))
        font_size = max(10, int(font_size * factor))
        font = fontmod._pil_font(asset.path, font_size)
        widths = [font.getlength(t) + letter_spacing * max(0, len(t) - 1)
                  for t in plan["visual_lines"]]
        width = target
        shrink_note = {"requested_width": target, "font_size": font_size,
                       "reason": "fixed natural width"}
    positions, content_bottom = _line_geometry(
        plan, font, font_size, line_spacing=line_spacing, paragraph_gap=paragraph_gap,
        padding_x=padding_x, padding_y=padding_y, letter_spacing=letter_spacing,
        alignment=alignment, width=width)
    def ink_extent(pos):
        bottom = 0.0
        right = 0.0
        for text, (x, y) in zip(plan["visual_lines"], pos):
            box = font.getbbox(text)
            if box:
                right = max(right, x + box[2])
                bottom = max(bottom, y + box[3])
        return right, bottom
    ink_right, ink_bottom = ink_extent(positions)
    required_height = int(np.ceil(ink_bottom + padding_y + 4))
    height = max(int(layout.get("height", 0)), required_height)
    # For a fixed natural height, shrink the font so the planned lines fit.
    if "height" in layout and required_height > int(layout["height"]):
        target_h = int(layout["height"])
        for _ in range(6):
            if required_height <= target_h:
                break
            factor = max(.45, min(.98, (target_h - 2 * padding_y - 2)
                                    / max(1.0, required_height - 2 * padding_y - 2)))
            new_size = max(10, int(font_size * factor))
            if new_size >= font_size:
                new_size = max(10, font_size - 1)
            font_size = new_size
            font = fontmod._pil_font(asset.path, font_size)
            positions, content_bottom = _line_geometry(
                plan, font, font_size, line_spacing=line_spacing, paragraph_gap=paragraph_gap,
                padding_x=padding_x, padding_y=padding_y, letter_spacing=letter_spacing,
                alignment=alignment, width=width)
            ink_right, ink_bottom = ink_extent(positions)
            required_height = int(np.ceil(ink_bottom + padding_y + 4))
        height = max(target_h, required_height)
        shrink_note = {"requested_height": target_h, "font_size": font_size,
                       "expanded_to_height": height,
                       "reason": "fixed natural height"}
    # If a requested natural width cannot fit the planned text even at the
    # font-size floor, expand minimally rather than emitting a truncated positive.
    if "width" in layout:
        ink_right, _ = ink_extent(positions)
        required_w = int(np.ceil(ink_right + padding_x + 2))
        if required_w > width:
            width = required_w
            positions, content_bottom = _line_geometry(
                plan, font, font_size, line_spacing=line_spacing, paragraph_gap=paragraph_gap,
                padding_x=padding_x, padding_y=padding_y, letter_spacing=letter_spacing,
                alignment=alignment, width=width)
            ink_right, ink_bottom = ink_extent(positions)
            height = max(height, int(np.ceil(ink_bottom + padding_y + 4)))
            if shrink_note is None:
                shrink_note = {"requested_width": int(layout["width"]),
                               "expanded_to_width": width,
                               "reason": "fixed natural width overflow"}
    # Auto-width still needs the true rendered ink width (font advances are
    # sometimes smaller than the final glyph bbox).
    if "width" not in layout and ink_right + padding_x + 4 > width:
        width = int(np.ceil(ink_right + padding_x + 4))
        positions, content_bottom = _line_geometry(
            plan, font, font_size, line_spacing=line_spacing, paragraph_gap=paragraph_gap,
            padding_x=padding_x, padding_y=padding_y, letter_spacing=letter_spacing,
            alignment=alignment, width=width)
        ink_right, ink_bottom = ink_extent(positions)
        height = max(height, int(np.ceil(ink_bottom + padding_y + 4)))
    context_pad = int(layout.get("context_pad", 0))
    page_w, page_h = width + 2 * context_pad, height + 2 * context_pad
    page = Image.new("RGB", (page_w, page_h), background)
    line_boxes_page, glyph_boxes_page = _render_lines(
        page, plan, font, font_size, positions, letter_spacing=letter_spacing,
        foreground=foreground, origin_offset=(context_pad, context_pad))
    # Crop the target region (context pages exercise page->crop coordinate tracking).
    crop_box = (context_pad, context_pad, context_pad + width, context_pad + height)
    image = page.crop(crop_box)
    line_boxes = [BoundingBox(b.x0 - context_pad, b.y0 - context_pad,
                              b.x1 - context_pad, b.y1 - context_pad) for b in line_boxes_page]
    glyph_boxes = [[BoundingBox(b.x0 - context_pad, b.y0 - context_pad,
                                b.x1 - context_pad, b.y1 - context_pad) for b in gl]
                   for gl in glyph_boxes_page]
    transform = Transform(
        matrix=[[1, 0, -context_pad], [0, 1, -context_pad], [0, 0, 1]],
        page_bbox=[0, 0, page_w, page_h], crop_offset=[context_pad, context_pad],
        rotation_deg=0.0, scale=1.0,
        context="page_context_crop" if context_pad else "direct_region")

    # Apply geometry transforms first (if any) and transform GT boxes with them.
    rotation = float(layout.get("rotation_deg", 0.0))
    if rotation:
        matrix, out_w, out_h = _rotation_matrix(width, height, rotation)
        image = _rotate_rgb(image, matrix, (out_w, out_h), background)
        affine = [[float(matrix[0][0]), float(matrix[0][1]), float(matrix[0][2])],
                  [float(matrix[1][0]), float(matrix[1][1]), float(matrix[1][2])],
                  [0.0, 0.0, 1.0]]
        line_boxes = [b.transform(affine) for b in line_boxes]
        glyph_boxes = [[b.transform(affine) for b in gl] for gl in glyph_boxes]
        width, height = out_w, out_h
        transform = Transform(matrix=affine, page_bbox=[0, 0, width, height],
                              crop_offset=[0.0, 0.0], rotation_deg=rotation,
                              scale=1.0, context="rotated_region")
    # Perspective is supported for documented negative/hard examples; actual
    # positive records only use it if the caller asks for an explicit zero risk.
    perspective = layout.get("perspective_inset")
    if perspective:
        matrix, out_w, out_h = _perspective_matrix(width, height, float(perspective))
        image = _perspective_rgb(image, matrix, (out_w, out_h), background)
        affine = [[float(matrix[0][0]), float(matrix[0][1]), float(matrix[0][2])],
                  [float(matrix[1][0]), float(matrix[1][1]), float(matrix[1][2])],
                  [float(matrix[2][0]), float(matrix[2][1]), float(matrix[2][2])]]
        def map_box(box):
            pts = [(box.x0, box.y0), (box.x1, box.y0), (box.x1, box.y1), (box.x0, box.y1)]
            out = []
            for x, y in pts:
                z = affine[2][0] * x + affine[2][1] * y + affine[2][2]
                out.append(((affine[0][0] * x + affine[0][1] * y + affine[0][2]) / z,
                            (affine[1][0] * x + affine[1][1] * y + affine[1][2]) / z))
            return BoundingBox(min(p[0] for p in out), min(p[1] for p in out),
                               max(p[0] for p in out), max(p[1] for p in out))
        line_boxes = [map_box(b) for b in line_boxes]
        glyph_boxes = [[map_box(b) for b in gl] for gl in glyph_boxes]
        width, height = out_w, out_h
        transform = Transform(matrix=affine, page_bbox=[0, 0, width, height],
                              crop_offset=[0.0, 0.0], rotation_deg=rotation,
                              scale=1.0, context="perspective_region")
    # Non-geometric degradations with deterministic RNG.
    rng = random.Random(int(seed))
    applied = []
    for spec in degradations:
        if spec.get("name") in ("rotate", "skew", "perspective", "truncate"):
            continue
        image = _apply_degradation(image, spec, rng, background)
        applied.append(spec)
    if negative_type == "truncated" or any(s.get("name") == "truncate" for s in degradations):
        for spec in degradations:
            if spec.get("name") == "truncate":
                x0, y0, x1, y1 = spec.get("params", {}).get("bbox", [0, 0, width, height])
                image = image.crop((x0, y0, x1, y1))
                line_boxes = [BoundingBox(b.x0 - x0, b.y0 - y0, b.x1 - x0, b.y1 - y0) for b in line_boxes]
                glyph_boxes = [[BoundingBox(b.x0 - x0, b.y0 - y0, b.x1 - x0, b.y1 - y0)
                                for b in gl] for gl in glyph_boxes]
                width, height = image.size
                applied.append(spec)
                break
    # Font coverage check is separate from the pixel validator.
    font_checks = [fontmod.validate_text(family, line, size=font_size,
                                         bold=bold, italic=italic)
                   for line in plan["visual_lines"]]
    checks = _validate_rendered(image, plan, font, font_size, line_boxes, glyph_boxes,
                                positive=negative_type is None)
    checks["font_checks"] = font_checks
    checks["font_coverage_ok"] = all(x["coverage_ok"] for x in font_checks)
    checks["actual_font_style"] = actual_style
    checks["requested_font_style"] = style
    checks["render_shrunk"] = shrink_note
    if negative_type is None:
        quality_ok = bool(checks["serialization_exact"] and checks["line_boxes_in_canvas"]
                          and checks["font_coverage_ok"] and checks["intended_glyph_visible"])
        quality_status = "valid" if quality_ok else "failed"
        failure_reason = None if quality_ok else "positive_quality_check_failed"
    else:
        quality_status = "negative_hard"
        failure_reason = None
    image_bytes_buffer = BytesIO()
    image.save(image_bytes_buffer, format="PNG")
    image_bytes = image_bytes_buffer.getvalue()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(image_bytes)
    rgb = _rgb_tensor(image)
    reference = Reference.make(plan["logical_text"], plan["visual_lines"], plan["boundary_types"])
    record = {
        "sample_key": sample_key, "generator_version": generator_version,
        "split": split, "seed": int(seed), "template_family": plan.get("template_family"),
        "language": plan.get("language"), "logical_text": plan["logical_text"],
        "visual_lines": list(plan["visual_lines"]),
        "boundary_types": list(plan["boundary_types"]),
        "region_bbox": [0, 0, width, height],
        "line_bboxes": [b.as_list() for b in line_boxes],
        "glyph_or_cluster_bboxes": [[b.as_list() for b in gl] for gl in glyph_boxes],
        "font_family": family, "font_style": style, "font_file_sha256": asset.sha256,
        "font_size": font_size, "dpi": int(layout.get("dpi", 150)),
        "canvas_width": width, "canvas_height": height,
        "background": list(background), "foreground": list(foreground),
        "render_parameters": {k: v for k, v in layout.items()},
        "degradation_parameters": degradations,
        "degradation_order": [d.get("name") for d in degradations],
        "applied_degradations": applied,
        "pixel_sha256": sha256_bytes(rgb.tobytes()),
        "image_file_sha256": sha256_bytes(image_bytes),
        "reference_sha256": reference.logical_sha256,
        "manifest_binding": manifest_binding,
        "source_code_sha": source_code_sha(),
        "transform": transform.as_dict(),
        "positive_or_negative": "positive" if negative_type is None else "negative",
        "negative_type": negative_type,
        "mode": plan.get("mode"), "content_type": plan.get("content_type"),
        "content_tags": list(plan.get("content_tags") or []),
        "line_count": len(plan["visual_lines"]),
        "quality_status": quality_status, "failure_reason": failure_reason,
        "checks": checks,
    }
    record["record_sha256"] = sha256_json({k: v for k, v in record.items()
                                            if k != "record_sha256"})
    return record


def write_manifest(records, path: Path) -> str:
    import json as _json
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    for record in records:
        lines.append(_json.dumps(record, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
    text = "\n".join(lines) + ("\n" if lines else "")
    path.write_text(text, encoding="utf-8", newline="\n")
    return sha256_json({"schema": "r010.manifest.v1", "count": len(records),
                        "records_sha256": [sha256_bytes(x.encode("utf-8")) for x in lines]})


def load_manifest(path: Path):
    import json as _json
    return [_json.loads(x) for x in Path(path).read_text("utf-8-sig").splitlines() if x.strip()]
