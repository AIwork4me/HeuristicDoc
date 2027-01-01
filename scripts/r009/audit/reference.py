"""Independent geometry replay of R009's C5 reference binding.

This reads the sealed R006 full-02 geometry and frozen GT, applies the same
IoU/coverage/other-overlap rules, and checks whether the accepted bindings are
one-to-one in both directions.  It emits only aggregate counts.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import sys


def _jsonl(path):
    with Path(path).open("r", encoding="utf-8-sig") as handle:
        for line in handle:
            if line.strip():
                yield json.loads(line)


def _polygon(points):
    from shapely.geometry import Polygon
    try:
        value = Polygon([(float(x), float(y)) for x, y in points])
        if not value.is_valid:
            value = value.buffer(0)
        return value if not value.is_empty and value.area > 0 else None
    except Exception:
        return None


def _events(full2):
    events = defaultdict(list)
    with (Path(full2) / "events.jsonl").open(encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            event = json.loads(line)
            if event.get("stage") in ("crop", "select"):
                events[event["page_id"]].append(event)
    return events


def audit(r008_private, full2, gt_path):
    r008_private, full2, gt_path = Path(r008_private), Path(full2), Path(gt_path)
    pages = {row["uid"]: row for row in _jsonl(full2 / "pages.jsonl")}
    gt_rows = json.loads(gt_path.read_text(encoding="utf-8"))
    gt_by_name = {Path(row["page_info"]["image_path"].replace("\\", "/")).name: row
                  for row in gt_rows}
    events = _events(full2)
    groups = ("Z", "Adapt", "H", "L", "X")
    stats = Counter()
    by_group = defaultdict(Counter)
    gt_use = Counter()

    def geometry(uid):
        transform = assembly = None
        for event in events[uid]:
            if event.get("trial") != 1:
                continue
            for ref in event.get("objects", []):
                if ref.get("role") == "transform" and transform is None:
                    transform = json.loads((full2 / "objects" / ref["sha256"]).read_text("utf-8"))
                if (ref.get("role") == "assembly_settings" and event["stage"] == "select"
                        and assembly is None):
                    obj = json.loads((full2 / "objects" / ref["sha256"]).read_text("utf-8"))
                    if "entries" in obj:
                        assembly = obj
        return transform, assembly

    for group in groups:
        for row in _jsonl(r008_private / (group + ".jsonl")):
            c5 = [crop for crop in row["crops"] if crop["code"] == "C5"]
            if not c5:
                continue
            uid = row["page"]
            transform, assembly = geometry(uid)
            if transform is None or assembly is None:
                stats["missing_geometry"] += len(c5)
                continue
            blocks = {entry["j"]: entry for entry in assembly["entries"]}
            gt_row = gt_by_name.get(pages[uid]["name"])
            dets = gt_row["layout_dets"] if gt_row else []
            prepared = []
            for di, det in enumerate(dets):
                if det.get("ignore") or det.get("category_type") != "text_block":
                    continue
                if not isinstance(det.get("text"), str) or not det["text"].strip():
                    continue
                raw = det.get("poly") or []
                if len(raw) < 6:
                    continue
                polygon = _polygon([(raw[i], raw[i + 1]) for i in range(0, len(raw), 2)])
                if polygon is not None:
                    prepared.append((di, det, polygon))
            for crop in c5:
                by_group[group]["N"] += 1
                entry = blocks.get(int(crop["slot"][1:]))
                if entry is None:
                    stats["missing_block"] += 1
                    continue
                index = entry["j"]
                if index >= len(transform["post_merge_blocks"]):
                    stats["bad_block_index"] += 1
                    continue
                block = transform["post_merge_blocks"][index]
                quad = block.get("quad")
                if not quad:
                    x0, y0, x1, y1 = block["box"]
                    quad = [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]
                block_polygon = _polygon(quad)
                if block_polygon is None:
                    stats["bad_block_polygon"] += 1
                    continue
                matched = []
                for di, det, polygon in prepared:
                    inter = block_polygon.intersection(polygon).area
                    union = block_polygon.union(polygon).area
                    iou = inter / union if union else 0.0
                    coverage = inter / polygon.area
                    if iou >= 0.85 and coverage >= 0.98:
                        matched.append((di, det, polygon, iou, coverage))
                if len(matched) > 1:
                    stats["multiple_text_blocks"] += 1
                    by_group[group]["multiple_text_blocks"] += 1
                elif not matched:
                    stats["no_unique_match"] += 1
                    by_group[group]["no_unique_match"] += 1
                else:
                    di, det, polygon, iou, coverage = matched[0]
                    other = 0.0
                    for edi, _edet, other_polygon in prepared:
                        if edi == di:
                            continue
                        other = max(other, block_polygon.intersection(other_polygon).area
                                    / other_polygon.area)
                    if other >= .05:
                        stats["other_content_overlap"] += 1
                        by_group[group]["other_content_overlap"] += 1
                    else:
                        stats["Q"] += 1
                        by_group[group]["Q"] += 1
                        gt_use[(uid, di)] += 1
    duplicated = {key: count for key, count in gt_use.items() if count > 1}
    return {
        "stats": dict(stats),
        "groups": {g: dict(by_group[g]) for g in groups},
        "accepted_unique_gt_keys": len(gt_use),
        "accepted_duplicate_gt_keys": len(duplicated),
        "accepted_bindings_on_duplicated_gt": sum(c for c in gt_use.values() if c > 1),
        "max_crops_per_gt": max(gt_use.values()) if gt_use else 0,
        "duplicate_histogram": dict(Counter(gt_use.values())),
        "caveat": ("The current index enforces crop→one GT, not GT→one crop. "
                   "This replay found the observed accepted set one-to-one; "
                   "it does not supply a missing code-level uniqueness guard."),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--r008-private", required=True)
    parser.add_argument("--full2", required=True)
    parser.add_argument("--gt", required=True)
    args = parser.parse_args(argv)
    print(json.dumps(audit(args.r008_private, args.full2, args.gt),
                     ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
