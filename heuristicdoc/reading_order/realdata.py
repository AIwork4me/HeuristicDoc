"""Local-only OmniDocBench and R006 PP-DocLayoutV4 readers and split lock."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
from typing import Any

from .matching import match_boxes
from .schema import sha256_json


SPLIT_SEED = 20270111
SKIP_ORDER_LABELS = [
    "figure_title", "vision_footnote", "image", "chart", "table",
    "header", "header_image", "footer", "footer_image", "footnote",
    "aside_text",
]
ORDERED_COARSE = {"title", "text", "formula", "page_number", "other"}
L2_ORDERABLE_GT_CATEGORIES = {
    "text_block", "title", "equation_isolated", "equation_semantic",
    "page_number", "reference", "list_group", "code_txt", "text_mask",
}


def workspace_root():
    return Path(__file__).resolve().parents[3]


def default_omni_gt():
    return Path(os.environ.get(
        "R011_OMNI_GT",
        str(workspace_root() / "HeuristicDoc" / "data" / "omni16" / "OmniDocBench.json"),
    ))


def default_omni_images():
    return Path(os.environ.get(
        "R011_OMNIDOCBENCH_IMAGES",
        str(default_omni_gt().parent / "images"),
    ))


def default_r006_full02():
    local = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    return Path(os.environ.get(
        "R011_R006_FULL02",
        str(local / "HeuristicDoc" / "r006-judge" / "full-02"),
    ))


def default_paddlex_root():
    return Path(os.environ.get(
        "R011_PADDLEX_ROOT",
        str(workspace_root() / "HeuristicDoc" / ".venv-b0" / "Lib" / "site-packages" / "paddlex"),
    ))


def default_state():
    local = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    return Path(os.environ.get("R011_STATE", str(local / "HeuristicDoc" / "r011-state")))


def read_json(path):
    return json.loads(Path(path).read_text("utf-8-sig"))


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def source_group_name(image_path):
    stem = Path(image_path).stem
    if stem.startswith("page-"):
        return stem
    match = re.match(r"^(.*?)[_-](\d+)$", stem)
    return match.group(1) if match else stem


def coarse_from_omni(category):
    if category in ("title",):
        return "title"
    if category in ("figure", "chart"):
        return "figure"
    if category == "table":
        return "table"
    if category in ("figure_caption", "table_caption", "equation_caption"):
        return "caption"
    if category in ("equation_isolated", "equation_semantic", "formula"):
        return "formula"
    if category == "header":
        return "header"
    if category == "footer":
        return "footer"
    if category == "page_number":
        return "page_number"
    if category in (
        "text_block", "reference", "list_group", "code_txt", "text_mask",
        "page_footnote", "figure_footnote", "table_footnote", "abstract",
    ):
        return "text"
    return "other"


def coarse_from_v4(label):
    if label in ("doc_title", "paragraph_title"):
        return "title"
    if label in ("inline_formula", "display_formula", "formula_number"):
        return "formula"
    if label in ("number",):
        return "page_number"
    if label in (
        "text", "abstract", "reference", "reference_content", "vertical_text",
        "algorithm", "content", "footnote",
    ):
        return "text"
    if label in ("image", "chart"):
        return "figure"
    if label == "table":
        return "table"
    if label in ("figure_title", "vision_footnote"):
        return "caption"
    if label in ("header", "header_image"):
        return "header"
    if label in ("footer", "footer_image"):
        return "footer"
    if label in ("aside_text",):
        return "text"
    return "other"


def bbox_from_poly(poly):
    xs = [float(poly[i]) for i in range(0, len(poly), 2)]
    ys = [float(poly[i + 1]) for i in range(0, len(poly), 2)]
    return [min(xs), min(ys), max(xs), max(ys)]


def load_omni(gt_path=None):
    return read_json(gt_path or default_omni_gt())


def _page_key(image_path):
    return hashlib.sha256(str(image_path).encode("utf-8")).hexdigest()[:24]


def build_real_index(state_dir=None):
    """Build metadata/source roles from available local data; no policy score."""
    state = Path(state_dir or default_state())
    data_dir = state / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    gt_path = default_omni_gt()
    images = default_omni_images()
    pages = load_omni(gt_path)
    records = []
    group_pages = defaultdict(list)
    boundary_clipped = 0
    for index, page in enumerate(pages):
        info = page["page_info"]
        image_path = images / info["image_path"]
        page_width, page_height = float(info.get("width", 0)), float(info.get("height", 0))
        source_name = source_group_name(info["image_path"])
        source = "src-" + hashlib.sha256(source_name.encode("utf-8")).hexdigest()[:16]
        dets = []
        for j, det in enumerate(page.get("layout_dets", [])):
            if det.get("ignore", False):
                continue
            bbox = bbox_from_poly(det["poly"])
            clipped = [
                max(0.0, min(page_width, bbox[0])),
                max(0.0, min(page_height, bbox[1])),
                max(0.0, min(page_width, bbox[2])),
                max(0.0, min(page_height, bbox[3])),
            ]
            if clipped != bbox:
                boundary_clipped += 1
            bbox = clipped
            if bbox[2] <= bbox[0] or bbox[3] <= bbox[1]:
                continue
            dets.append({
                "id": f"g{j:03d}", "bbox": bbox, "raw_order": det.get("order"),
                "category": det.get("category_type", "other"),
                "coarse_type": coarse_from_omni(det.get("category_type", "other")),
                "quad": [[bbox[0], bbox[1]], [bbox[2], bbox[1]],
                         [bbox[2], bbox[3]], [bbox[0], bbox[3]]],
            })
        ordered = sorted([d for d in dets if d["raw_order"] is not None],
                         key=lambda d: (d["raw_order"], d["id"]))
        valid_l1 = len(ordered) >= 2 and page_width > 0 and page_height > 0
        image_exists = image_path.is_file()
        pixel_sha = sha256_file(image_path) if image_exists else None
        record = {
            "page_key": _page_key(info["image_path"]), "index": index,
            "image_path": str(image_path), "file_name": info["image_path"],
            "image_exists": image_exists, "pixel_sha256": pixel_sha,
            "source": source, "source_name_private": source_name,
            "page_info": info, "page_attribute": info.get("page_attribute", {}),
            "gt_regions": dets, "gt_order": [d["id"] for d in ordered],
            "valid_l1": bool(valid_l1 and image_exists),
            "l2_orderable_gt": [d["id"] for d in ordered
                                if d["category"] in L2_ORDERABLE_GT_CATEGORIES],
        }
        records.append(record)
        group_pages[source].append(record["page_key"])

    # Union sources sharing exact pixel bytes; page/source union components
    # are never split across roles.
    parent = {source: source for source in group_pages}
    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra
    by_pixel = defaultdict(set)
    for record in records:
        if record["pixel_sha256"]:
            by_pixel[record["pixel_sha256"]].add(record["source"])
    duplicate_groups = 0
    for values in by_pixel.values():
        if len(values) > 1:
            duplicate_groups += 1
            values = sorted(values)
            for other in values[1:]:
                union(values[0], other)
    component_pages = defaultdict(list)
    for record in records:
        component_pages[find(record["source"])].append(record["page_key"])
    component_valid = {}
    for root, keys in component_pages.items():
        source_records = [r for r in records if find(r["source"]) == root]
        component_valid[root] = all(r["valid_l1"] for r in source_records)
    # Re-key to an anonymized, deterministic component id.
    component_id = {
        root: "cmp-" + hashlib.sha256("|".join(sorted(keys)).encode()).hexdigest()[:16]
        for root, keys in component_pages.items()
    }
    page_role, page_component = {}, {}
    for record in records:
        root = find(record["source"])
        page_component[record["page_key"]] = component_id[root]
        if not component_valid[root]:
            page_role[record["page_key"]] = "real_x"

    usable_groups = {}
    for root, keys in component_pages.items():
        if not component_valid[root]:
            continue
        usable_groups[component_id[root]] = list(keys)
    usable_pages = sum(len(keys) for keys in usable_groups.values())
    target_z = round(usable_pages * 0.20)
    target_audit = round(usable_pages * 0.25)

    remaining = set(usable_groups)
    def assign(role, target):
        nonlocal remaining
        order = sorted(remaining, key=lambda gid: hashlib.sha256(
            f"{SPLIT_SEED}|{role}|{gid}".encode()).hexdigest())
        chosen, total = [], 0
        for gid in order:
            if total >= target:
                break
            chosen.append(gid)
            total += len(usable_groups[gid])
        for gid in chosen:
            remaining.remove(gid)
            for key in usable_groups[gid]:
                page_role[key] = role
        return chosen, total

    z_groups, z_pages = assign("real_z", target_z)
    audit_groups, audit_pages = assign("real_audit", target_audit)
    for gid in remaining:
        for key in usable_groups[gid]:
            page_role[key] = "real_adapt"
    for record in records:
        record["role"] = page_role.get(record["page_key"], "real_x")
        record["component"] = page_component[record["page_key"]]

    roles = {}
    for role in ("real_z", "real_adapt", "real_audit", "real_x"):
        subset = [r for r in records if r["role"] == role]
        roles[role] = {
            "pages": len(subset),
            "sources": len({r["component"] for r in subset}),
            "valid_l1_pages": sum(r["valid_l1"] for r in subset),
            "data_source": dict(Counter(r["page_attribute"].get("data_source") for r in subset)),
            "layout": dict(Counter(r["page_attribute"].get("layout") for r in subset)),
            "language": dict(Counter(r["page_attribute"].get("language") for r in subset)),
        }
    manifest = {
        "schema": "hd.r011.real_roles.v1", "seed": SPLIT_SEED,
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "scope": "Previously exposed OmniDocBench corpus under a newly locked internal role split",
        "source_grouping": "document-prefix/filename group + exact pixel SHA union-find",
        "role_allocation": "whole components; Real-X if any page in component lacks valid L1 order/image; then 20% Real-Z, 25% Real-Audit by hash-rank page targets, remaining Real-Adapt",
        "exposure": "ALL_PAGES_PREVIOUSLY_EXPOSED_DUE_TO_R006_R010_HISTORICAL_USE",
        "roles": roles,
        "total_pages": len(records),
        "total_sources": len(component_pages),
        "duplicate_pixel_groups_unioned": duplicate_groups,
        "real_x_reasons": {
            "fewer_than_two_ordered_regions_or_missing_image":
                sum(not r["valid_l1"] for r in records),
            "annotation_boxes_clipped_to_page_bounds": boundary_clipped,
        },
        "target_real_z_pages": target_z, "target_real_audit_pages": target_audit,
        "actual_real_z_pages": z_pages, "actual_real_audit_pages": audit_pages,
        "manifest_sha256": None,
    }
    manifest_bytes = json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2).encode()
    manifest["manifest_sha256"] = hashlib.sha256(manifest_bytes).hexdigest()
    (data_dir / "real_roles_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8", newline="\n")
    # Private page view is needed by evaluators but never uploaded.
    (data_dir / "real_roles_private.json").write_text(
        json.dumps(records, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    return manifest, records


def load_real_records(state_dir=None):
    state = Path(state_dir or default_state())
    path = state / "data" / "real_roles_private.json"
    if not path.is_file():
        build_real_index(state)
    return read_json(path)


def load_roles_manifest(state_dir=None):
    state = Path(state_dir or default_state())
    path = state / "data" / "real_roles_manifest.json"
    if not path.is_file():
        build_real_index(state)
    return read_json(path)


def real_cases(role, *, state_dir=None):
    """Return L1 cases for one frozen role, including judge-only GT fields."""
    records = load_real_records(state_dir)
    output = []
    for page in records:
        if page["role"] != role or not page["valid_l1"]:
            continue
        by_id = {region["id"]: region for region in page["gt_regions"]}
        candidates = []
        for region in (by_id[rid] for rid in page["gt_order"]):
            bbox = region["bbox"]
            candidates.append({
                "id": region["id"], "x0": bbox[0], "y0": bbox[1],
                "x1": bbox[2], "y1": bbox[3], "quad": region.get("quad"),
                "coarse_type": region["coarse_type"], "category": region["category"],
            })
        output.append({
            "sample_key": page["page_key"], "source": page["component"],
            "page_width": float(page["page_info"]["width"]),
            "page_height": float(page["page_info"]["height"]),
            "candidate_regions": candidates, "gt_order": list(page["gt_order"]),
            "column_by_region": {}, "equivalence_groups": [],
            "image_path": page["image_path"], "page_attribute": page["page_attribute"],
            "layer": "L1", "role": role,
        })
    return output


def build_r006_index(full02=None, gt_path=None, state_dir=None):
    base = Path(full02 or default_r006_full02())
    pages = load_omni(gt_path or default_omni_gt())
    by_name = {Path(p["page_info"]["image_path"]).name: p for p in pages}
    candidates = defaultdict(list)
    scanned = 0
    for directory in base.iterdir():
        if not directory.is_dir() or len(directory.name) != 64:
            continue
        trace_path, result_path = directory / "trace.json", directory / "result.json"
        if not trace_path.is_file() or not result_path.is_file():
            continue
        scanned += 1
        try:
            trace = read_json(trace_path)
        except Exception:
            continue
        if trace.get("terminal") != "ok":
            continue
        name = Path(str(trace.get("name", ""))).name
        if name not in by_name:
            continue
        priority = (
            int(trace.get("arm") == "P0R"),
            int(trace.get("phase") == "full"),
            directory.stat().st_mtime_ns,
        )
        candidates[name].append((priority, directory, trace))
    index = {}
    for page in pages:
        info = page["page_info"]
        name = Path(info["image_path"]).name
        choices = candidates.get(name, [])
        if choices:
            chosen = max(choices, key=lambda x: x[0])
            index[_page_key(info["image_path"])] = {
                "name": name, "dir": str(chosen[1].relative_to(base)),
                "trace_arm": chosen[2].get("arm"),
                "trace_phase": chosen[2].get("phase"),
                "trace_path": str(chosen[1] / "trace.json"),
                "result_path": str(chosen[1] / "result.json"),
                "result_sha256": sha256_file(chosen[1] / "result.json"),
            }
    summary = {
        "schema": "hd.r011.r006_index.v1",
        "full02_result_trace_dirs_scanned": scanned,
        "matched_unique_pages": len(index),
        "unmatched_pages": len(pages) - len(index),
        "selected_from_raw_r006_outputs": True,
        "model_calls_this_run": 0,
    }
    state = Path(state_dir or default_state())
    (state / "data").mkdir(parents=True, exist_ok=True)
    (state / "data" / "r006_layout_index.json").write_text(
        json.dumps({"summary": summary, "pages": index}, ensure_ascii=False, sort_keys=True,
                   indent=2) + "\n", encoding="utf-8")
    return summary, index


def load_r006_index(state_dir=None):
    state = Path(state_dir or default_state())
    path = state / "data" / "r006_layout_index.json"
    if not path.is_file():
        build_r006_index(state_dir=state)
    return read_json(path)


def r006_candidate_regions(entry):
    result = read_json(entry["result_path"])["res"]
    width, height = float(result.get("width", 0)), float(result.get("height", 0))
    candidates = []
    for index, box in enumerate(result["layout_det_res"]["boxes"]):
        label = box.get("label")
        if label in SKIP_ORDER_LABELS:
            continue
        score = float(box.get("score", 0))
        if score < 0.50:
            continue
        coord = [float(x) for x in box.get("coordinate", [])]
        if len(coord) != 4 or coord[2] <= coord[0] or coord[3] <= coord[1]:
            continue
        coord = [
            max(0.0, min(width, coord[0])), max(0.0, min(height, coord[1])),
            max(0.0, min(width, coord[2])), max(0.0, min(height, coord[3])),
        ]
        if coord[2] <= coord[0] or coord[3] <= coord[1]:
            continue
        candidates.append({
            "id": f"v{index:04d}", "x0": coord[0], "y0": coord[1],
            "x1": coord[2], "y1": coord[3], "coarse_type": coarse_from_v4(label),
            "raw_label": label, "score": score, "raw_order": box.get("order"),
            "quad": (box.get("quad") if (
                isinstance(box.get("quad"), (list, tuple)) and len(box.get("quad")) == 4
                and all(isinstance(p, (list, tuple)) and len(p) == 2
                        and 0 <= float(p[0]) <= width and 0 <= float(p[1]) <= height
                        for p in box.get("quad")))
            else None),
        })
    return candidates, width, height, len(result["layout_det_res"]["boxes"]), len(result["parsing_res_list"])


def real_l2_cases(role, *, state_dir=None, min_iou=0.5):
    """Return L2 cases and coverage audit for one frozen role."""
    state = Path(state_dir or default_state())
    records = {r["page_key"]: r for r in load_real_records(state)}
    index = load_r006_index(state)["pages"]
    cases, unavailable = [], []
    for key, page in records.items():
        if page["role"] != role:
            continue
        if key not in index:
            unavailable.append({"page_key": key, "reason": "no_r006_result"})
            continue
        try:
            candidates, width, height, raw_count, merged = r006_candidate_regions(index[key])
        except Exception as exc:
            unavailable.append({"page_key": key, "reason": "result_read_error"})
            continue
        if not candidates or any(c["raw_order"] is None for c in candidates):
            unavailable.append({"page_key": key, "reason": "ordered_candidate_missing"})
            continue
        gt = {region["id"]: region for region in page["gt_regions"]}
        gt_orderable = [gt[rid] for rid in page["l2_orderable_gt"] if rid in gt]
        if len(gt_orderable) < 2:
            unavailable.append({"page_key": key, "reason": "fewer_than_two_orderable_gt"})
            continue
        cand_for_match = [{"id": c["id"], "x0": c["x0"], "y0": c["y0"],
                           "x1": c["x1"], "y1": c["y1"]} for c in candidates]
        match = match_boxes(cand_for_match, [
            {"id": g["id"], "x0": g["bbox"][0], "y0": g["bbox"][1],
             "x1": g["bbox"][2], "y1": g["bbox"][3]} for g in gt_orderable
        ], min_iou=min_iou)
        matched_pairs = match["mapping"]
        # GT order is the original GT order restricted to matched orderable boxes.
        matched_gt_order = [gid for gid in page["l2_orderable_gt"] if gid in set(matched_pairs.values())]
        if len(matched_gt_order) < 2:
            unavailable.append({"page_key": key, "reason": "fewer_than_two_matched"})
            continue
        cases.append({
            "sample_key": key, "source": page["component"],
            "page_width": width, "page_height": height,
            "candidate_regions": candidates, "gt_order": matched_gt_order,
            "candidate_to_gt": matched_pairs,
            "raw_t_order": [c["id"] for c in sorted(candidates, key=lambda c: c["raw_order"])],
            "column_by_region": {}, "equivalence_groups": [],
            "full_comparable": (
                len(match["unmatched_candidates"]) == 0
                and len(match["unmatched_gt"]) == 0 and len(matched_gt_order) == len(gt_orderable)
            ),
            "unmatched_candidates": len(match["unmatched_candidates"]),
            "unmatched_gt": len(match["unmatched_gt"]),
            "gt_orderable_total": len(gt_orderable),
            "raw_boxes": raw_count, "merged_blocks": merged,
            "page_attribute": page["page_attribute"], "layer": "L2", "role": role,
        })
    return cases, unavailable
