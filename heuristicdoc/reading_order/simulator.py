"""Logical-tree-first synthetic document world for R011 (W0/W1/W2)."""
from __future__ import annotations

from collections import Counter
from copy import deepcopy
import hashlib
import json
import math
import random
from typing import Any


DEV_TEMPLATES = [
    "single_column", "two_column", "three_column", "four_column",
    "cross_band", "asymmetric_columns", "academic_captions",
    "vertical_sidebar", "l_shape", "nested_panels", "vertical_rtl",
]
HOLDOUT_TEMPLATES = [
    "holdout_mosaic", "holdout_pullquote", "holdout_dual_band",
    "holdout_narrow_gutters", "holdout_caption_stack",
    "holdout_vertical_rtl", "holdout_irregular_columns",
]
STRESS_TEMPLATES = DEV_TEMPLATES + ["overlap_edge"]
LANG = ("zh", "en", "mixed", "other")


def _rng(seed, split, index):
    value = int.from_bytes(hashlib.sha256(
        f"{seed}|{split}|{index}".encode("utf-8")).digest()[:8], "big")
    return random.Random(value)


def _spec(family):
    base = {
        "columns": 1, "bands": 1, "header": True, "footer": True,
        "page_number": True, "doc_title": True, "mid_title": False,
        "sidebar": False, "vertical_rtl": False, "caption_mode": "mixed",
        "irregular": False, "nested": False, "widths": None,
        "narrow_gutter": False, "overlap": False,
    }
    if family == "single_column":
        base.update(columns=1, caption_mode="mixed")
    elif family == "two_column":
        base.update(columns=2)
    elif family == "three_column":
        base.update(columns=3)
    elif family == "four_column":
        base.update(columns=4)
    elif family == "cross_band":
        base.update(columns=3, bands=2, mid_title=True)
    elif family == "asymmetric_columns":
        base.update(columns=3, irregular=True, widths=[0.42, 0.23, 0.18])
    elif family == "academic_captions":
        base.update(columns=2, caption_mode="figure_after", bands=2, mid_title=True)
    elif family == "vertical_sidebar":
        base.update(columns=2, sidebar=True, widths=[0.67, 0.22])
    elif family == "l_shape":
        base.update(columns=3, irregular=True, widths=[0.48, 0.22, 0.20], bands=2, mid_title=True)
    elif family == "nested_panels":
        base.update(columns=2, nested=True)
    elif family == "vertical_rtl":
        base.update(columns=3, vertical_rtl=True, caption_mode="figure_after")
    elif family == "overlap_edge":
        base.update(columns=2, overlap=True, nested=True)
    elif family == "holdout_mosaic":
        base.update(columns=4, bands=2, mid_title=True, caption_mode="table_before", narrow_gutter=True)
    elif family == "holdout_pullquote":
        base.update(columns=2, bands=2, mid_title=True, widths=[0.30, 0.30], irregular=True)
    elif family == "holdout_dual_band":
        base.update(columns=3, bands=2, mid_title=True, caption_mode="figure_after")
    elif family == "holdout_narrow_gutters":
        base.update(columns=4, narrow_gutter=True)
    elif family == "holdout_caption_stack":
        base.update(columns=2, caption_mode="figure_after", nested=True)
    elif family == "holdout_vertical_rtl":
        base.update(columns=4, vertical_rtl=True, bands=2, mid_title=True)
    elif family == "holdout_irregular_columns":
        base.update(columns=4, widths=[0.31, 0.12, 0.24, 0.17], irregular=True, bands=2, mid_title=True)
    return base


def _coarse(kind):
    return {
        "text": "text", "title": "title", "figure": "figure", "table": "table",
        "caption": "caption", "formula": "formula", "header": "header",
        "footer": "footer", "page_number": "page_number", "other": "other",
    }.get(kind, "other")


def _add(record, bbox, coarse_type, column_id, logical_order, *, quad=False,
         nested_inside=None):
    rid = f"r{len(record['candidate_regions']):03d}"
    x0, y0, x1, y1 = [round(float(v), 3) for v in bbox]
    region = {"id": rid, "x0": x0, "y0": y0, "x1": x1, "y1": y1,
              "coarse_type": coarse_type}
    if quad:
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        angle = 0.08
        corners = []
        for px, py in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):
            dx, dy = px - cx, py - cy
            corners.append([
                round(cx + dx * math.cos(angle) - dy * math.sin(angle), 3),
                round(cy + dx * math.sin(angle) + dy * math.cos(angle), 3),
            ])
        region["quad"] = corners
    if nested_inside is not None:
        region["nested_inside"] = nested_inside
    record["candidate_regions"].append(region)
    logical_order.append(rid)
    record["column_by_region"][rid] = column_id
    return rid


def _draw_vertical_band(record, rng, *, x, y0, y1, width, column_id, logical_order,
                        spec, family, band_index):
    usable_top, usable_bottom = y0, y1
    cursor = usable_top
    types = []
    n_blocks = rng.randint(2, 4) if not spec["nested"] else rng.randint(2, 3)
    for _ in range(n_blocks):
        pick = rng.choices(
            ["text", "figure", "table", "formula"],
            weights=[0.58, 0.18, 0.10, 0.14], k=1)[0]
        if pick in ("figure", "table"):
            caption = {"id": None}
            kind = pick
        else:
            kind = pick
        height = {
            "text": rng.uniform(65, 118), "figure": rng.uniform(105, 160),
            "table": rng.uniform(85, 135), "formula": rng.uniform(38, 66),
        }[kind]
        cap_height = rng.uniform(24, 34) if kind in ("figure", "table") else 0.0
        remaining = usable_bottom - cursor - (24 if n_blocks else 0)
        if remaining < height:
            height = max(24.0, remaining)
            if height < 24:
                break
        pad = min(3.0, max(0.2, width * 0.01)) if spec["narrow_gutter"] else 4.0
        bx0, bx1 = x + pad, x + width - pad
        if kind == "title":
            pass
        if kind == "figure" and rng.random() < 0.55:
            # Nested container: a child caption is geometrically contained.
            rid = _add(record, (bx0, cursor, bx1, cursor + height),
                       "figure", column_id, logical_order)
            record["nested_groups"].append({"container": rid, "children": []})
            child_id = _add(record, (bx0 + width * .12, cursor + height * .55,
                                     bx1 - width * .12, cursor + height - 2),
                            "caption", column_id, logical_order,
                            nested_inside=rid)
            record["nested_groups"][-1]["children"].append(child_id)
            cursor += height + 2
        else:
            caption_before = (
                (spec["caption_mode"] == "table_before" and kind == "table") or
                (spec["caption_mode"] == "mixed" and kind == "table" and rng.random() < .35)
            )
            if kind in ("figure", "table") and caption_before:
                cap_top = cursor
                cap_bottom = cap_top + cap_height
                if cap_bottom + height <= usable_bottom:
                    _add(record, (bx0 + width * .08, cap_top, bx1 - width * .08, cap_bottom),
                         "caption", column_id, logical_order)
                    cursor = cap_bottom + 2
                _add(record, (bx0, cursor, bx1, cursor + height),
                     kind, column_id, logical_order)
                cursor += height + 5
            else:
                _add(record, (bx0, cursor, bx1, cursor + height),
                     kind, column_id, logical_order)
                cursor += height
                if kind in ("figure", "table"):
                    cap_top = cursor + 2
                    cap_bottom = cap_top + cap_height
                    if cap_bottom <= usable_bottom:
                        _add(record, (bx0 + width * .08, cap_top, bx1 - width * .08, cap_bottom),
                             "caption", column_id, logical_order)
                    cursor = cap_bottom + 5
        cursor += rng.uniform(4, 10)
        if cursor > usable_bottom - 30:
            break


def _generate_base(index, split, seed, family):
    rng = _rng(seed, split, index)
    spec = _spec(family)
    width = rng.choice([800, 960, 1100, 1280])
    height = rng.choice([1050, 1200, 1360, 1500])
    record: dict[str, Any] = {
        "schema": "hd.r011.synthetic.page.v1",
        "sample_key": f"{split}-{index:05d}",
        "split": split, "seed": seed, "attempt_index": index,
        "template_family": f"{split}:{family}:v1",
        "page_width": float(width), "page_height": float(height),
        "language": rng.choice(LANG),
        "candidate_regions": [], "column_by_region": {},
        "nested_groups": [], "faults": [],
        "answer_definition": "gt_semantic_order", "equivalence_groups": [],
    }
    order: list[str] = []
    margin_x = rng.uniform(28, 55)
    y = rng.uniform(26, 44)
    if spec["header"]:
        _add(record, (width * .43, y, width * .57, y + rng.uniform(26, 36)),
             "header", None, order)
        y += 42
    if spec["page_number"]:
        _add(record, (width * .93, y - 10, width * .97, y + 9),
             "page_number", None, order)
    if spec["doc_title"]:
        title_h = rng.uniform(55, 85)
        _add(record, (margin_x * 1.4, y, width - margin_x * 1.4, y + title_h),
             "title", None, order)
        y += title_h + 18
    body_bottom = height - (74 if spec["footer"] else 34)
    if spec["bands"] == 2:
        band_gap = 18
        mid_h = 46
        split_y = y + (body_bottom - y - mid_h - 2 * band_gap) * rng.uniform(.43, .57)
        bands = [(y, split_y), (split_y + mid_h + band_gap, body_bottom)]
    else:
        bands = [(y, body_bottom)]
    for band_index, (band_top, band_bottom) in enumerate(bands):
        if band_index > 0 and spec["mid_title"]:
            _add(record, (margin_x * 1.5, band_top - mid_h - band_gap * .35,
                          width - margin_x * 1.5, band_top - 10),
                 "title", None, order)
        ncols = spec["columns"]
        if spec["widths"]:
            widths = list(spec["widths"])
            if len(widths) < ncols:
                widths += [max(.08, (1 - sum(widths)) / max(1, ncols - len(widths)))] * (ncols - len(widths))
            widths = widths[:ncols]
        else:
            widths = [1.0 / ncols] * ncols
        total = sum(widths)
        widths = [w / total for w in widths]
        gutter = 7 if spec["narrow_gutter"] else rng.uniform(14, 30)
        usable_w = width - 2 * margin_x - gutter * (ncols - 1)
        xs, cursor_x = [], margin_x
        for frac in widths:
            xs.append((cursor_x, cursor_x + usable_w * frac))
            cursor_x += usable_w * frac + gutter
        col_order = list(range(ncols))
        if spec["vertical_rtl"]:
            col_order = list(reversed(col_order))
        for logical_col, physical_col in enumerate(col_order):
            if spec["sidebar"] and physical_col == 1:
                # A narrow sidebar is deliberately read after the main column.
                col_top = band_top
                col_bottom = band_top + (band_bottom - band_top) * rng.uniform(.55, .85)
            elif spec["irregular"] and physical_col > 0:
                col_top = band_top + rng.uniform(8, 35)
                col_bottom = band_top + (band_bottom - band_top) * rng.uniform(.55, .95)
            else:
                col_top, col_bottom = band_top, band_bottom
            _draw_vertical_band(
                record, rng, x=xs[physical_col][0], y0=col_top, y1=col_bottom,
                width=xs[physical_col][1] - xs[physical_col][0],
                column_id=physical_col, logical_order=order, spec=spec,
                family=family, band_index=band_index)
            # Mid-title is not part of a column; one shared band marker is enough.
        if spec["vertical_rtl"] and ncols >= 2:
            pass
    if spec["footer"]:
        _add(record, (width * .46, height - 50, width * .54, height - 26),
             "footer", None, order)
    record["gt_order"] = order
    record["logical_tree"] = {
        "columns": spec["columns"], "bands": spec["bands"],
        "vertical_rtl": spec["vertical_rtl"], "family": family,
        "children": list(order),
    }
    record["render_parameters"] = {
        "mode": "non_textual_proxy", "w2_width": 240, "w2_height": 320,
    }
    # Ensure GT unique and candidate count aligned.
    ids = [region["id"] for region in record["candidate_regions"]]
    if len(ids) != len(set(ids)) or set(ids) != set(order):
        raise ValueError("simulator produced inconsistent logical regions")
    return record


def _fault_jitter(record, rng):
    for region in record["candidate_regions"]:
        dx = rng.uniform(-2, 2)
        dy = rng.uniform(-2, 2)
        region["x0"] = max(0, min(record["page_width"] - 1, region["x0"] + dx))
        region["x1"] = max(region["x0"] + 1, min(record["page_width"], region["x1"] + dx))
        region["y0"] = max(0, min(record["page_height"] - 1, region["y0"] + dy))
        region["y1"] = max(region["y0"] + 1, min(record["page_height"], region["y1"] + dy))
    record["faults"].append("bbox_jitter")


def _fault_height(record, rng):
    for region in record["candidate_regions"][:max(1, len(record["candidate_regions"]) // 2)]:
        if region["y1"] + 18 <= record["page_height"]:
            region["y1"] += rng.uniform(4, 18)
    record["faults"].append("height_variation")


def _fault_drop(record, rng):
    if len(record["candidate_regions"]) <= 4:
        return
    region = rng.choice(record["candidate_regions"])
    record["candidate_regions"] = [r for r in record["candidate_regions"] if r["id"] != region["id"]]
    record["gt_order"] = [rid for rid in record["gt_order"] if rid != region["id"]]
    record["column_by_region"].pop(region["id"], None)
    record["answer_definition"] = "gt_restricted_to_visible_candidates_after_drop"
    record["faults"].append("missing_box")


def _fault_duplicate(record, rng):
    if len(record["candidate_regions"]) > 30:
        return
    region = deepcopy(rng.choice(record["candidate_regions"]))
    original = region["id"]
    duplicate = f"{original}_dup"
    region["id"] = duplicate
    record["candidate_regions"].append(region)
    at = record["gt_order"].index(original)
    record["gt_order"].insert(at + 1, duplicate)
    record["column_by_region"][duplicate] = record["column_by_region"].get(original)
    record["equivalence_groups"].append([original, duplicate])
    record["faults"].append("duplicate_box")
    record["answer_definition"] = "equivalent_adjacent_duplicate_group"


def _fault_split(record, rng):
    if len(record["candidate_regions"]) > 32:
        return
    region = rng.choice(record["candidate_regions"])
    if region["y1"] - region["y0"] < 35:
        return
    original = region["id"]
    original_column = record["column_by_region"].get(original)
    a = deepcopy(region); b = deepcopy(region)
    a["id"], b["id"] = original + "_a", original + "_b"
    split_y = (a["y0"] + a["y1"]) / 2
    a["y1"] = split_y
    b["y0"] = split_y + 1
    index = record["candidate_regions"].index(region)
    record["candidate_regions"] = record["candidate_regions"][:index] + [a, b] + record["candidate_regions"][index + 1:]
    pos = record["gt_order"].index(original)
    record["gt_order"] = record["gt_order"][:pos] + [a["id"], b["id"]] + record["gt_order"][pos + 1:]
    record["column_by_region"].pop(original, None)
    record["column_by_region"][a["id"]] = record["column_by_region"][b["id"]] = original_column
    record["faults"].append("split_box")
    record["answer_definition"] = "split_parts_replace_original_in_gt"


def _fault_merge(record, rng):
    if len(record["gt_order"]) < 3:
        return
    for i in range(len(record["gt_order"]) - 1):
        a_id, b_id = record["gt_order"][i], record["gt_order"][i + 1]
        if a_id.endswith("_dup") or b_id.endswith("_dup"):
            continue
        a = next(r for r in record["candidate_regions"] if r["id"] == a_id)
        b = next(r for r in record["candidate_regions"] if r["id"] == b_id)
        ca, cb = record["column_by_region"].get(a_id), record["column_by_region"].get(b_id)
        if ca != cb or ca is None:
            continue
        merged = deepcopy(a)
        merged["id"] = a_id + "_merged"
        merged["x0"] = min(a["x0"], b["x0"]); merged["x1"] = max(a["x1"], b["x1"])
        merged["y0"] = min(a["y0"], b["y0"]); merged["y1"] = max(a["y1"], b["y1"])
        record["candidate_regions"] = [r for r in record["candidate_regions"] if r["id"] not in (a_id, b_id)]
        record["candidate_regions"].append(merged)
        pos = record["gt_order"].index(a_id)
        record["gt_order"] = [x for x in record["gt_order"] if x not in (a_id, b_id)]
        record["gt_order"].insert(min(pos, len(record["gt_order"])), merged["id"])
        record["column_by_region"].pop(a_id, None); record["column_by_region"].pop(b_id, None)
        record["column_by_region"][merged["id"]] = ca
        record["faults"].append("merge_box")
        record["answer_definition"] = "merged_box_replaces_adjacent_pair"
        return


def _fault_misclass(record, rng):
    if not record["candidate_regions"]:
        return
    region = rng.choice(record["candidate_regions"])
    allowed = ("title", "text", "figure", "table", "caption", "formula", "other")
    region["coarse_type"] = rng.choice([x for x in allowed if x != region["coarse_type"]])
    record["faults"].append("misclassified_type")


def _fault_insert_region(record, rng):
    order = [rid for rid in record["gt_order"] if not rid.endswith("_dup")]
    for i in range(len(order) - 1):
        a_id, b_id = order[i], order[i + 1]
        a = next(r for r in record["candidate_regions"] if r["id"] == a_id)
        b = next(r for r in record["candidate_regions"] if r["id"] == b_id)
        if record["column_by_region"].get(a_id) != record["column_by_region"].get(b_id):
            continue
        gap = b["y0"] - a["y1"]
        if gap < 8 or len(record["candidate_regions"]) > 28:
            continue
        new = {"id": "r_insert", "x0": min(a["x0"], b["x0"]) + 4,
               "y0": a["y1"] + max(1, gap * .25),
               "x1": max(a["x1"], b["x1"]) - 4,
               "y1": b["y0"] - max(1, gap * .25),
               "coarse_type": "text"}
        if new["y1"] <= new["y0"]:
            continue
        # Keep the exact id unique even if a split already created one.
        suffix = 1
        while new["id"] in {r["id"] for r in record["candidate_regions"]}:
            suffix += 1
            new["id"] = f"r_insert{suffix}"
        pos = record["gt_order"].index(a_id)
        record["candidate_regions"].append(new)
        record["column_by_region"][new["id"]] = record["column_by_region"][a_id]
        record["gt_order"].insert(pos + 1, new["id"])
        record["faults"].append("insert_between_caption_and_figure")
        record["answer_definition"] = "inserted_candidate_is_in_gt_between_pair"
        return


def _fault_rotation(record, rng):
    if not record["candidate_regions"]:
        return
    region = rng.choice(record["candidate_regions"])
    x0, y0, x1, y1 = region["x0"], region["y0"], region["x1"], region["y1"]
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    angle = rng.choice([-0.18, 0.18])
    corners = []
    for px, py in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):
        dx, dy = px - cx, py - cy
        corners.append([
            round(max(0, min(record["page_width"], cx + dx * math.cos(angle) - dy * math.sin(angle))), 3),
            round(max(0, min(record["page_height"], cy + dx * math.sin(angle) + dy * math.cos(angle))), 3),
        ])
    region["quad"] = corners
    record["faults"].append("local_rotation")


def _fault_narrow_gap(record, rng):
    by_x = sorted(record["candidate_regions"], key=lambda r: (r["x0"], r["y0"]))
    for region in by_x:
        if region["x0"] > 0 and region["x1"] - region["x0"] > 50:
            region["x0"] += min(3.0, record["page_width"] * .004)
            region["x1"] -= min(3.0, record["page_width"] * .004)
    record["faults"].append("narrow_column_gap")


def _fault_geometry_conflict(record, rng):
    order = [rid for rid in record["gt_order"] if not rid.endswith("_dup")]
    if len(order) < 4:
        return
    for i in range(len(order) - 3):
        ids = order[i:i + 4]
        regions = [next(r for r in record["candidate_regions"] if r["id"] == rid) for rid in ids]
        # Only swap boxes of distinct adjacent columns where boxes have similar sizes.
        cols = [record["column_by_region"].get(rid) for rid in ids]
        if len(set(cols)) >= 2 and all(abs((r["y1"] - r["y0"]) - (regions[0]["y1"] - regions[0]["y0"])) < 70 for r in regions):
            a, b = regions[0], regions[1]
            # Every fault keeps a valid bbox and the logical-tree GT. Swapping
            # quads is only safe when both regions carry one; a lone quad would
            # otherwise describe the wrong box, so it is dropped instead.
            for key in ("x0", "x1", "y0", "y1"):
                a[key], b[key] = b[key], a[key]
            if "quad" in a and "quad" in b:
                a["quad"], b["quad"] = b["quad"], a["quad"]
            else:
                a.pop("quad", None)
                b.pop("quad", None)
            record["faults"].append("geometry_conflicts_with_logical_order")
            record["answer_definition"] = "logical_tree_order_is_truth_despite_spatial_swap"
            return


def _fault_title_offset(record, rng):
    titles = [r for r in record["candidate_regions"] if r["coarse_type"] == "title"]
    if not titles:
        return
    region = titles[0]
    if region["y0"] + 25 < region["y1"] and region["x0"] + 30 < region["x1"]:
        region["y0"] += 25
        region["x0"] += 30
        record["faults"].append("title_offset")


FAULTS = {
    "bbox_jitter": _fault_jitter, "height_variation": _fault_height,
    "missing_box": _fault_drop, "duplicate_box": _fault_duplicate,
    "split_box": _fault_split, "merge_box": _fault_merge,
    "misclassified_type": _fault_misclass, "insert_region": _fault_insert_region,
    "local_rotation": _fault_rotation, "narrow_gap": _fault_narrow_gap,
    "geometry_conflict": _fault_geometry_conflict, "title_offset": _fault_title_offset,
}


def generate_page(index, split, seed, *, family=None, faults=(), w2=False):
    family = family or (DEV_TEMPLATES if split not in ("synthetic_holdout",) else HOLDOUT_TEMPLATES)[
        index % len(DEV_TEMPLATES if split not in ("synthetic_holdout",) else HOLDOUT_TEMPLATES)]
    record = _generate_base(index, split, seed, family)
    rng = _rng(seed, split, index)
    for fault in faults:
        if fault not in FAULTS:
            raise ValueError("unknown fault " + fault)
        FAULTS[fault](record, rng)
    # Keep ids and order exactly aligned after non-destructive faults.
    ids = [r["id"] for r in record["candidate_regions"]]
    if set(ids) != set(record["gt_order"]) or len(ids) != len(set(ids)):
        raise ValueError("fault produced inconsistent GT/candidates")
    record["faults"] = list(dict.fromkeys(record["faults"]))
    record["world_variants"] = ["W0", "W1"] + (["W2"] if w2 else [])
    if w2:
        from .visual import ensure_visual
        ensure_visual(record)
    record.pop("_w2_image", None)
    return record


def ambiguity_pairs(seed=20270112, count=10):
    """Pairs with identical geometry/type/visual evidence and different legal GT."""
    pairs = []
    for i in range(count):
        width, height = 900.0, 1200.0
        x0 = 90.0 + (i % 3) * 12
        y0 = 130.0 + (i % 4) * 9
        w = 300.0
        h = 170.0
        boxes = [
            (x0, y0, x0 + w, y0 + h),
            (x0, y0 + h + 40, x0 + w, y0 + 2 * h + 40),
            (x0 + w + 55, y0, x0 + 2 * w + 55, y0 + h),
            (x0 + w + 55, y0 + h + 40, x0 + 2 * w + 55, y0 + 2 * h + 40),
        ]
        base = {
            "schema": "hd.r011.synthetic.page.v1",
            "split": "synthetic_ambiguity", "seed": seed,
            "template_family": f"ambiguity-grid-{i:02d}",
            "page_width": width, "page_height": height,
            "candidate_regions": [
                {"id": f"r{j}", "x0": b[0], "y0": b[1], "x1": b[2], "y1": b[3],
                 "coarse_type": "text"} for j, b in enumerate(boxes)
            ],
            "column_by_region": {"r0": 0, "r1": 0, "r2": 1, "r3": 1},
            "nested_groups": [], "faults": [], "equivalence_groups": [],
        }
        # W0/W1/W2 observations are derived from exactly the same candidates.
        for variant, order, definition in (
            ("two_column_article", ["r0", "r1", "r2", "r3"],
             "double_column_read_columns_then_rows"),
            ("four_independent_cards", ["r0", "r2", "r1", "r3"],
             "four_cards_read_rows"),
        ):
            item = deepcopy(base)
            item["sample_key"] = f"ambiguity-{i:02d}-{variant}"
            item["pair_id"] = i
            item["world_interpretation"] = variant
            item["gt_order"] = list(order)
            item["answer_definition"] = definition
            item["logical_tree"] = {"interpretation": variant, "children": list(order)}
            item["world_variants"] = ["W0", "W1", "W2"]
            # The same non-neural visual statistics are attached to both worlds.
            for region in item["candidate_regions"]:
                region["visual"] = {
                    "ink_ratio": .08, "contrast": .95, "ink_band_count": 5.0,
                    "left_margin_ratio": .04, "right_margin_ratio": .04,
                    "top_margin_ratio": .06, "bottom_margin_ratio": .06,
                    "edge_clipped": 0.0, "line_width_proxy": .12,
                }
            pairs.append(item)
    return pairs


def summarize_records(records):
    records = list(records)
    family = Counter(record["template_family"] for record in records)
    regions = [len(record["candidate_regions"]) for record in records]
    faults = Counter(f for record in records for f in record.get("faults", []))
    return {
        "pages": len(records),
        "unique_template_families": len(family),
        "template_families": dict(sorted(family.items())),
        "regions_total": sum(regions),
        "regions_min": min(regions) if regions else None,
        "regions_max": max(regions) if regions else None,
        "regions_mean": sum(regions) / len(regions) if regions else None,
        "fault_counts": dict(sorted(faults.items())),
        "equivalence_groups": sum(len(r.get("equivalence_groups", [])) for r in records),
        "indistinguishable_pages": sum(bool(r.get("equivalence_groups")) for r in records),
    }
