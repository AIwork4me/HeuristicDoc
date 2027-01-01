"""R007-A private inventory and teacher-field audit. Reads evidence only; no model calls."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from collections import Counter, defaultdict
from pathlib import Path

from scripts.r006.core import canonical, file_sha

PIN = "a45cd84b04ad8b793e775089640e6b681209abea33ead54c1828ddca35fae496"
ALLOW = ({"text_block"},
         {"text_block", "page_number"},
         {"text_block", "page_number", "header", "footer", "title"})
SCOPES = ("A_body", "B_body_page_number", "C_body_page_title_header_footer")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def nearest_rank(values, p):
    values = sorted(values)
    if not values:
        return None
    return values[max(0, int(math.ceil(p * len(values))) - 1)]


def p50_p95(values):
    return nearest_rank(values, 0.50), nearest_rank(values, 0.95)


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def manifest_audit(manifest, plan, gt_path):
    rows_gt = read_json(gt_path)
    require(file_sha(gt_path) == PIN, "official GT digest mismatch")
    require(isinstance(manifest, list) and len(manifest) == 1651, "manifest must have 1651 pages")
    require(isinstance(plan, dict) and plan.get("phase") == "full" and len(plan.get("order", [])) == 1651,
            "full plan required")
    order = plan["order"]
    require(len(set(order)) == len(order), "plan order has duplicate uid")
    ids = [row["uid"] for row in manifest]
    require(len(set(ids)) == len(ids) and set(ids) == set(order), "manifest uid set differs from plan")
    names = [row["name"] for row in manifest]
    require(len(set(n.casefold() for n in names)) == len(names), "duplicate image name")
    gt_names = {Path(row["page_info"]["image_path"].replace("\\", "/")).name for row in rows_gt}
    require(set(names) == gt_names, "manifest names differ from GT names")
    groups = defaultdict(set)
    page_counts = Counter()
    group_counts = defaultdict(set)
    for row in manifest:
        groups[row["group"]].add(row["split"])
        page_counts[row["split"]] += 1
        group_counts[row["split"]].add(row["group"])
    return {
        "pages": len(manifest),
        "unique_uids": len(set(ids)),
        "unique_names": len(set(names)),
        "gt_pages": len(rows_gt),
        "gt_sha256": PIN,
        "sources": len(groups),
        "sources_crossing_splits": sum(1 for v in groups.values() if len(v) > 1),
        "pages_by_split": dict(sorted(page_counts.items())),
        "sources_by_split": {k: len(v) for k, v in sorted(group_counts.items())},
        "missing_or_extra": 0,
    }


def classify_page(row):
    info = row.get("page_info") or {}
    attr = info.get("page_attribute") or {}
    layout = attr.get("layout") if isinstance(attr, dict) else None
    dets = row.get("layout_dets")
    flags = Counter()
    raw_labels, active_labels = set(), set()
    explicit = True
    if not isinstance(dets, list):
        return {"layout": layout, "qualifies": [[False] * 3, [False] * 3],
                "flags": {"missing_layout_dets": 1}, "explicit_ignore": False,
                "raw_labels": [], "active_labels": []}
    for det in dets:
        value = det.get("category_type")
        if not isinstance(value, str) or not value.strip():
            flags["missing_category"] += 1
            continue
        raw_labels.add(value)
        if "ignore" not in det:
            explicit = False
            flags["missing_ignore"] += 1
        elif type(det["ignore"]) not in (bool, int) or det["ignore"] not in (0, 1):
            explicit = False
            flags["unrecognized_ignore"] += 1
        elif not det["ignore"]:
            active_labels.add(value)
        if value.endswith("_mask"):
            flags["has_mask"] += 1
        if value == "text_block":
            if det.get("merge_list"):
                flags["has_merged_text"] += 1
            spans = det.get("line_with_spans")
            if not isinstance(spans, list) or not spans:
                flags["text_without_span_evidence"] += 1
            elif any(isinstance(e, dict) and e.get("category_type") == "equation_inline" for e in spans):
                flags["inline_math"] += 1
    raw = []
    active = []
    for allow in ALLOW:
        raw.append(layout == "single_column" and "text_block" in raw_labels and raw_labels <= allow)
        active.append(explicit and layout == "single_column" and "text_block" in active_labels and active_labels <= allow)
    return {"layout": layout, "qualifies": [raw, active], "flags": dict(flags),
            "explicit_ignore": explicit, "raw_labels": sorted(raw_labels),
            "active_labels": sorted(active_labels)}


def scope_counts(pages, split=None):
    out = {"raw": {}, "active": {}}
    for variant, key in enumerate(("raw", "active")):
        for i, scope in enumerate(SCOPES):
            selected = [(row, cl) for row, cl in pages if split is None or row["split"] == split]
            hits = [(row, cl) for row, cl in selected if cl["qualifies"][variant][i]]
            out[key][scope] = {
                "pages": len(hits),
                "sources": len({row["group"] for row, _ in hits}),
            }
    return out


def teacher_fields(evidence, events_by_uid, uid):
    evidence = Path(evidence)
    events = events_by_uid.get(uid, [])
    tr = read_json(evidence / uid / "trace.json")
    primary = [e for e in events if e.get("trial", 1) == 1]
    lb = next((e["mono_ns"] for e in primary if e.get("stage") == "layout" and e.get("state") == "begin"), None)
    lo = next((e["mono_ns"] for e in primary if e.get("stage") == "layout" and e.get("state") == "ok"), None)
    layout_ms = (lo - lb) / 1e6 if lb is not None and lo is not None else None
    raw = transform = settings = order = None
    for ev in primary:
        for ref in ev.get("objects", []):
            if ref.get("format") != "json":
                continue
            try:
                obj = json.loads((evidence / "objects" / ref["sha256"]).read_bytes())
            except Exception:
                continue
            if not isinstance(obj, dict):
                continue
            if ev.get("stage") == "layout" and ev.get("state") == "ok" and "boxes" in obj and "image_shape" in obj:
                raw = obj
            elif ev.get("stage") == "crop" and "post_merge_blocks" in obj:
                transform = obj
            elif ev.get("stage") == "select" and "entries" in obj:
                settings = obj
            elif ev.get("stage") == "order" and "blocks" in obj:
                order = obj
    raw_boxes = raw.get("boxes") if raw else None
    merged = transform.get("post_merge_blocks") if transform else None
    entries = settings.get("entries") if settings else None
    crops = transform.get("block_crops") if transform else None
    order_blocks = order.get("blocks") if order else None
    raw_list = raw_boxes if isinstance(raw_boxes, list) else []
    merged_list = merged if isinstance(merged, list) else []
    shape = raw.get("image_shape") if raw else None
    warp = raw.get("warp_params") if raw else None
    return {
        "raw_boxes": len(raw_boxes) if isinstance(raw_boxes, list) else None,
        "post_merge_blocks": len(merged) if isinstance(merged, list) else None,
        "crop_entries": len(entries) if isinstance(entries, list) else None,
        "block_crops": len(crops) if isinstance(crops, list) else None,
        "order_blocks": len(order_blocks) if isinstance(order_blocks, list) else None,
        "raw_fields": {
            "coordinates": sum(1 for b in raw_list if isinstance(b.get("coordinate"), list) and len(b["coordinate"]) == 4),
            "labels": sum(1 for b in raw_list if isinstance(b.get("label"), str) and b["label"]),
            "scores": sum(1 for b in raw_list if isinstance(b.get("score"), (int, float))),
            "orders": sum(1 for b in raw_list if isinstance(b.get("order"), int) and b["order"] >= 0),
            "quads": sum(1 for b in raw_list if isinstance(b.get("quad"), list) and len(b["quad"]) == 4),
        },
        "merged_fields": {
            "labels": sum(1 for b in merged_list if isinstance(b.get("label"), str) and b["label"]),
            "boxes": sum(1 for b in merged_list if isinstance(b.get("box"), list) and len(b["box"]) == 4),
            "quads": sum(1 for b in merged_list if isinstance(b.get("quad"), list)),
        },
        "input_shape": shape,
        "warp_params_present": isinstance(warp, list) and len(warp) == 5,
        "warp_nonzero": any(abs(float(v)) > 1e-9 for v in warp) if isinstance(warp, list) and len(warp) == 5 else None,
        "use_layout_deform": transform.get("use_layout_deform") if transform else None,
        "merge_layout_blocks": transform.get("merge_layout_blocks") if transform else None,
        "layout_ms": layout_ms,
        "end_to_end_ms": (float(tr.get("ms") or 0) + float(tr.get("recovery_ms") or 0)) if tr.get("ms") is not None else None,
        "resolved_regions": len(tr.get("resolved") or {}),
        "primary_regions": len((tr.get("primary") or {}).get("regions") or {}),
        "terminal": tr.get("terminal"),
        "case": tr.get("case"),
    }


def _segment_summary(rows):
    def avail(key):
        return sum(1 for r in rows if r.get(key) is not None)
    def total(key):
        vals = [r[key] for r in rows if r.get(key) is not None]
        return sum(vals) if vals else None
    return {
        "pages": len(rows),
        "raw_boxes_total": sum(r["raw_boxes"] or 0 for r in rows),
        "post_merge_blocks_total": sum(r["post_merge_blocks"] or 0 for r in rows),
        "crop_entries_total": sum(r["crop_entries"] or 0 for r in rows),
        "order_blocks_total": sum(r["order_blocks"] or 0 for r in rows),
        "raw_zero_box_pages": sum(1 for r in rows if r["raw_boxes"] == 0),
        "merged_zero_block_pages": sum(1 for r in rows if r["post_merge_blocks"] == 0),
        "conversion_truncated_pages": sum(1 for r in rows if (r["raw_boxes"] or 0) != (r["post_merge_blocks"] or 0)),
        "layout_timing_available": avail("layout_ms"),
        "end_to_end_timing_available": avail("end_to_end_ms"),
        "input_shape_available": sum(1 for r in rows if r["input_shape"] is not None),
        "warp_params_present": sum(1 for r in rows if r["warp_params_present"]),
        "warp_nonzero_pages": sum(1 for r in rows if r["warp_nonzero"]),
        "use_layout_deform_true": sum(1 for r in rows if r["use_layout_deform"] is True),
        "missing_raw_boxes": sum(1 for r in rows if r["raw_boxes"] is None),
        "missing_post_merge_blocks": sum(1 for r in rows if r["post_merge_blocks"] is None),
        "layout_ms_total": total("layout_ms"),
        "end_to_end_ms_total": total("end_to_end_ms"),
    }


def build_audit(manifest_path, plan_path, gt_path, evidence_path, run_path):
    manifest = read_json(manifest_path)
    plan = read_json(plan_path)
    base = manifest_audit(manifest, plan, gt_path)
    rows_gt = read_json(gt_path)
    gt_by_name = {Path(row["page_info"]["image_path"].replace("\\", "/")).name: row for row in rows_gt}
    manifest_by_uid = {row["uid"]: row for row in manifest}
    plan_order = plan["order"]
    pages = []
    for uid in plan_order:
        ref = manifest_by_uid[uid]
        cl = classify_page(gt_by_name[ref["name"]])
        pages.append(({"uid": uid, "group": ref["group"], "split": ref["split"], "name": ref["name"]}, cl))
    evidence = Path(evidence_path)
    by_uid = defaultdict(list)
    for line in (evidence / "events.jsonl").read_text(encoding="utf-8").splitlines():
        if line.strip():
            ev = json.loads(line)
            if ev.get("page_id"):
                by_uid[ev["page_id"]].append(ev)
    teacher = []
    for row, cl in pages:
        t = teacher_fields(evidence, by_uid, row["uid"])
        t["uid"] = row["uid"]
        t["split"] = row["split"]
        t["qualify_raw"] = cl["qualifies"][0]
        t["qualify_active"] = cl["qualifies"][1]
        teacher.append(t)
    first, rest = teacher[:138], teacher[138:]
    counts = scope_counts(pages)
    hl = [(row, cl) for row, cl in pages if row["split"] in ("H", "L")]
    hl_counts = scope_counts(hl)
    raw_a = hl_counts["raw"]["A_body"]["sources"]
    raw_b = hl_counts["raw"]["B_body_page_number"]["sources"]
    active_a = hl_counts["active"]["A_body"]["sources"]
    active_b = hl_counts["active"]["B_body_page_number"]["sources"]
    if raw_a < 30 and raw_b >= 30:
        selected = "B_body_page_number"
        reason = "H+L raw A sources < 30 and raw B sources >= 30"
        scale_limited = False
    else:
        selected = "A_body"
        reason = "rule default A"
        scale_limited = raw_a < 30
    si = SCOPES.index(selected)
    selected_rows = [t for t, (row, cl) in zip(teacher, pages) if cl["qualifies"][0][si]]
    lv = [t["layout_ms"] for t in selected_rows if t["layout_ms"] is not None]
    ev = [t["end_to_end_ms"] for t in selected_rows if t["end_to_end_ms"] is not None]
    all_l = sum(t["layout_ms"] for t in teacher if t["layout_ms"] is not None)
    all_e = sum(t["end_to_end_ms"] for t in teacher if t["end_to_end_ms"] is not None)
    ls = sum(lv)
    per_scope = {}
    for i, scope in enumerate(SCOPES):
        for variant, key in enumerate(("raw", "active")):
            rows = [t for t, (row, cl) in zip(teacher, pages) if cl["qualifies"][variant][i]]
            lvals = [t["layout_ms"] for t in rows if t["layout_ms"] is not None]
            evals = [t["end_to_end_ms"] for t in rows if t["end_to_end_ms"] is not None]
            lp50, lp95 = p50_p95(lvals)
            ep50, ep95 = p50_p95(evals)
            per_scope[f"{key}_{scope}"] = {
                "pages": len(rows), "layout_timing_pages": len(lvals),
                "e2e_timing_pages": len(evals), "layout_ms_sum": sum(lvals) if lvals else None,
                "e2e_ms_sum": sum(evals) if evals else None, "layout_p50_ms": lp50,
                "layout_p95_ms": lp95, "e2e_p50_ms": ep50, "e2e_p95_ms": ep95,
            }
    run = read_json(run_path)
    continuation = (run.get("continuations") or [{}])[-1]
    known_layouts = {"single_column", "double_column", "three_column", "1andmore_column", "other_layout"}
    return {
        "schema": "hd.r007.a_inventory.v1",
        "scope": "private evaluator-only aggregate; never page identities",
        "manifest": base,
        "continuation": {
            "started_utc": run.get("started_utc"), "finished_utc": run.get("finished_utc"),
            "continuation_started_utc": continuation.get("started_utc"),
            "continuation_finished_utc": continuation.get("finished_utc"),
            "pages_total": run.get("pages"), "pages_reused": continuation.get("pages_reused"),
            "pages_this_continuation": continuation.get("pages_this_continuation"),
            "run_id": run.get("run_id"),
        },
        "GT_counts": {
            "layout_known": sum(1 for _, cl in pages if cl.get("layout") in known_layouts),
            "layout_unknown": sum(1 for _, cl in pages if cl.get("layout") not in known_layouts),
            "single_column": sum(1 for _, cl in pages if cl.get("layout") == "single_column"),
            "single_with_any_body_raw": sum(1 for _, cl in pages if cl.get("layout") == "single_column" and "text_block" in cl.get("raw_labels", [])),
        },
        "scope_counts_all": counts,
        "scope_counts_HL": hl_counts,
        "selected_scope": {
            "name": selected, "raw_A_sources_HL": raw_a, "raw_B_sources_HL": raw_b,
            "active_A_sources_HL": active_a, "active_B_sources_HL": active_b,
            "scale_limited": scale_limited, "reason": reason,
            "selection_uses_overall_metadata_only": True,
        },
        "timing": {
            "all_pages": len(teacher), "all_layout_ms_sum": all_l, "all_e2e_ms_sum": all_e,
            "selected_pages": len(selected_rows), "selected_layout_timing_pages": len(lv),
            "selected_e2e_timing_pages": len(ev), "selected_layout_ms_sum": ls,
            "selected_e2e_ms_sum": sum(ev), "selected_layout_p50_ms": p50_p95(lv)[0],
            "selected_layout_p95_ms": p50_p95(lv)[1], "selected_e2e_p50_ms": p50_p95(ev)[0],
            "selected_e2e_p95_ms": p50_p95(ev)[1],
            "Ls_over_L": (ls / all_l) if all_l else None,
            "Ls_over_E": (ls / all_e) if all_e else None,
            "per_page_ms_budget": (ls / 1651) if selected_rows else None,
            "L_complete": len(teacher) > 0 and all(t["layout_ms"] is not None for t in teacher),
            "E_complete": len(teacher) > 0 and all(t["end_to_end_ms"] is not None for t in teacher),
        },
        "scope_timing": per_scope,
        "segments": {"first138": _segment_summary(first), "remaining1513": _segment_summary(rest)},
        "teacher_fields": {
            "pages": len(teacher),
            "raw_boxes_total": sum(t["raw_boxes"] or 0 for t in teacher),
            "post_merge_blocks_total": sum(t["post_merge_blocks"] or 0 for t in teacher),
            "crop_entries_total": sum(t["crop_entries"] or 0 for t in teacher),
            "order_blocks_total": sum(t["order_blocks"] or 0 for t in teacher),
            "layout_timing_pages": sum(1 for t in teacher if t["layout_ms"] is not None),
            "e2e_timing_pages": sum(1 for t in teacher if t["end_to_end_ms"] is not None),
            "warp_params_pages": sum(1 for t in teacher if t["warp_params_present"]),
            "warp_nonzero_pages": sum(1 for t in teacher if t["warp_nonzero"]),
            "use_layout_deform_true_pages": sum(1 for t in teacher if t["use_layout_deform"] is True),
            "merge_layout_blocks_true_pages": sum(1 for t in teacher if t["merge_layout_blocks"] is True),
            "input_shape_pages": sum(1 for t in teacher if t["input_shape"] is not None),
            "raw_zero_box_pages": sum(1 for t in teacher if t["raw_boxes"] == 0),
            "merged_zero_block_pages": sum(1 for t in teacher if t["post_merge_blocks"] == 0),
            "raw_field_counts": {key: sum(t["raw_fields"][key] for t in teacher)
                                 for key in ("coordinates", "labels", "scores", "orders", "quads")},
            "merged_field_counts": {key: sum(t["merged_fields"][key] for t in teacher)
                                    for key in ("labels", "boxes", "quads")},
            "missing_fields_pages": {
                "raw_boxes": sum(1 for t in teacher if t["raw_boxes"] is None),
                "post_merge_blocks": sum(1 for t in teacher if t["post_merge_blocks"] is None),
                "crop_entries": sum(1 for t in teacher if t["crop_entries"] is None),
                "order_blocks": sum(1 for t in teacher if t["order_blocks"] is None),
                "layout_ms": sum(1 for t in teacher if t["layout_ms"] is None),
                "end_to_end_ms": sum(1 for t in teacher if t["end_to_end_ms"] is None),
            },
            "terminal_counts": dict(Counter(t["terminal"] for t in teacher)),
            "case_counts": dict(Counter(t["case"] for t in teacher)),
        },
    }


def write_keys(manifest_path, plan_path, out_path):
    manifest = read_json(manifest_path)
    plan = read_json(plan_path)
    by_uid = {row["uid"]: row for row in manifest}
    require(len(by_uid) == 1651 and len(plan.get("order", [])) == 1651, "keys require 1651 pages")
    lines = ["uid,group,split"]
    seen = set()
    for uid in plan["order"]:
        require(uid in by_uid and uid not in seen, "keys uid missing or duplicate")
        seen.add(uid)
        row = by_uid[uid]
        for value in (uid, row["group"], row["split"]):
            require(isinstance(value, str) and value and "," not in value and "\n" not in value,
                    "invalid key field")
        lines.append(f"{uid},{row['group']},{row['split']}")
    payload = ("\n".join(lines) + "\n").encode("utf-8")
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if out_path.exists() and out_path.read_bytes() != payload:
        raise ValueError("existing keys file differs; refuse to overwrite")
    out_path.write_bytes(payload)
    return {"bytes": len(payload), "sha256": hashlib.sha256(payload).hexdigest(), "rows": 1651}


def self_test():
    def page(cats, layout="single_column"):
        return {"page_info": {"image_path": "synthetic.png", "page_attribute": {"layout": layout}},
                "layout_dets": [{"category_type": c, "ignore": False} for c in cats]}
    a, b = classify_page(page(["text_block"])), classify_page(page(["text_block", "page_number"]))
    c = classify_page(page(["text_block", "page_number", "header"]))
    require(a["qualifies"][0] == [True, True, True], "A nesting")
    require(b["qualifies"][0] == [False, True, True], "B nesting")
    require(c["qualifies"][0] == [False, False, True], "C nesting")
    require(classify_page(page(["text_block"], "double_column"))["qualifies"][0] == [False, False, False], "layout gate")
    require(nearest_rank([1, 2, 3, 4, 5], .5) == 3 and nearest_rank([1, 2, 3, 4, 5], .95) == 5, "nearest rank")
    print("R007-A synthetic self-test passed; no real data accessed.")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--manifest", type=Path)
    ap.add_argument("--plan", type=Path)
    ap.add_argument("--gt", type=Path)
    ap.add_argument("--evidence", type=Path)
    ap.add_argument("--run", type=Path)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--keys-out", type=Path)
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        self_test()
        return
    require(all(v is not None for v in (args.manifest, args.plan, args.gt, args.evidence, args.run, args.out)),
            "all private input/output paths are required")
    require(args.gt.is_file() and not args.gt.is_symlink(), "GT must be a local file")
    out = build_audit(args.manifest, args.plan, args.gt, args.evidence, args.run)
    if args.keys_out:
        out["locked_keys"] = write_keys(args.manifest, args.plan, args.keys_out)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(out, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print("wrote", args.out)
    if args.keys_out:
        print("keys_sha256", out["locked_keys"]["sha256"])


if __name__ == "__main__":
    main()
