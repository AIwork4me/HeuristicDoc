"""R011-A index: real-source role lock, V4 label contract, interface inventory."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

from heuristicdoc.reading_order import realdata
from heuristicdoc.reading_order.ledger import sha256_file
from .common import state_dir, write_json


def build_real(state=None):
    state = Path(state or state_dir())
    manifest, records = realdata.build_real_index(state)
    # Write a separate immutable lock file once; reruns keep existing lock.
    lock = state / "data" / "real_split_lock.json"
    if not lock.is_file():
        write_json(lock, {
            "schema": "hd.r011.real_split_lock.v1",
            "manifest_sha256": sha256_file(state / "data" / "real_roles_manifest.json"),
            "seed": realdata.SPLIT_SEED,
            "created_utc": manifest["created_utc"],
            "git_head_sha": manifest.get("git_head_sha"),
            "scope": manifest["scope"],
            "role_counts": {k: {"pages": v["pages"], "sources": v["sources"]}
                            for k, v in manifest["roles"].items()},
        })
    return manifest


def write_l2_contract(state=None, index=None):
    state = Path(state or state_dir())
    index = index or realdata.load_r006_index(state)
    entries = index["pages"]
    # Enumerate labels from the actual selected results without reading order
    # values for filtering. The skip list comes from frozen PP-DocLayoutV4 API.
    label_counts = Counter()
    per_page = {}
    for page_key, entry in entries.items():
        try:
            result = realdata.read_json(entry["result_path"])["res"]
            trace = realdata.read_json(entry["trace_path"])
            primary = trace.get("primary") or {}
        except Exception:
            continue
        for box in result.get("layout_det_res", {}).get("boxes", []):
            label_counts[str(box.get("label"))] += 1
        per_page[page_key] = result.get("layout_det_res", {}).get("boxes", [])
    contract = {
        "schema": "hd.r011.l2_contract.v1",
        "source": "R006 full-02 PP-DocLayoutV4 raw layout_det_res",
        "candidate_filter": {
            "label_not_in": list(realdata.SKIP_ORDER_LABELS),
            "score_min_inclusive": 0.50,
            "bbox": "positive finite area, inside page coordinates",
            "order_field_used_for_filtering": False,
        },
        "raw_order_source": "box.order, decoded by the frozen PP-DocLayoutV4 postprocessor",
        "ordered_coarse_types": sorted(realdata.ORDERED_COARSE),
        "matching": {"method": "maximum-IoU one-to-one Hungarian",
                     "min_iou": 0.5,
                     "uses_order_or_text": False},
        "labels_observed": dict(sorted(label_counts.items())),
        "ordered_labels": dict(sorted((k, v) for k, v in label_counts.items()
                                      if k not in realdata.SKIP_ORDER_LABELS)),
        "note": "figure/table/header/footer/caption-aside visual boxes are outside V4 D2RO/ROOR order scope; L2 measures only the orderable label subset.",
    }
    contract["contract_sha256"] = hashlib.sha256(json.dumps(
        contract, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")).hexdigest()
    write_json(state / "data" / "l2_contract.json", contract)
    return contract


def inventory_r006(state=None):
    state = Path(state or state_dir())
    index = realdata.load_r006_index(state)["pages"]
    pages = []
    summary_by_segment = {}
    for key, entry in index.items():
        result = realdata.read_json(entry["result_path"])["res"]
        trace = realdata.read_json(entry["trace_path"])
        primary = trace.get("primary") or {}
        boxes = result.get("layout_det_res", {}).get("boxes", [])
        merged = result.get("parsing_res_list", [])
        ordered = [box for box in boxes if box.get("order") is not None]
        candidates, width, height, raw_boxes, merged_blocks = realdata.r006_candidate_regions(entry)
        trace_path = Path(entry["trace_path"])
        mtime = datetime.fromtimestamp(trace_path.stat().st_mtime, timezone.utc)
        segment = "initial_138" if mtime.hour < 6 else "resume_1513"
        page = {
            "page_key": key, "segment": segment,
            "raw_boxes": raw_boxes, "merged_blocks": merged_blocks,
            "ordered_boxes": len(ordered), "order_none_boxes": len(boxes) - len(ordered),
            "parsing_order_nonnull": sum(b.get("block_order") is not None for b in merged),
            "orderable_candidates": len(candidates),
            "orderable_missing_order": sum(c.get("raw_order") is None for c in candidates),
            "obligation_count": int(primary.get("obligation_count") or 0),
            "raw_order_monotone_in_source": all(
                (boxes[i].get("order") or 0) <= (boxes[i + 1].get("order") or 0)
                for i in range(max(0, len(boxes) - 1))
                if boxes[i].get("order") is not None and boxes[i + 1].get("order") is not None
            ),
        }
        pages.append(page)
        target = summary_by_segment.setdefault(segment, Counter())
        target["pages_with_result"] += 1
        for field in ("raw_boxes", "merged_blocks", "ordered_boxes", "order_none_boxes",
                      "parsing_order_nonnull", "orderable_candidates",
                      "orderable_missing_order", "obligation_count"):
            target[field] += page[field]
        target["orderable_complete_pages"] += int(page["orderable_missing_order"] == 0)
    total = Counter()
    for segment in summary_by_segment.values():
        total.update(segment)
    summary = {
        "schema": "hd.r011.r006_inventory.v1",
        "trace_directories": 1651,
        "historical_initial_slots_claimed": 138,
        "historical_resume_unclaimed_slots": 1513,
        "historical_initial_traces_written": 137,
        "pages_with_result": len(pages),
        "coverage_of_1651": len(pages) / 1651,
        "by_time_segment": {k: dict(v) for k, v in sorted(summary_by_segment.items())},
        "total": dict(total),
        "caveat": "Five pages lack a usable result/trace in the frozen full-02 set; the time-segment classification is derived from trace receipt mtimes and retains the historical 137 traces vs 138 claimed slots distinction.",
    }
    write_json(state / "data" / "r006_inventory.json", {"summary": summary, "pages": pages})
    return summary


def build_v4(state=None, force=False):
    state = Path(state or state_dir())
    summary, _index = realdata.build_r006_index(state_dir=state)
    contract = write_l2_contract(state)
    inventory = inventory_r006(state)
    return {"index_summary": summary, "l2_contract_sha256": contract["contract_sha256"],
            "inventory_summary": inventory}


def inspect_roles(state=None):
    state = Path(state or state_dir())
    manifest = realdata.load_roles_manifest(state)
    return manifest


def run(args):
    state = Path(args.state_dir) if getattr(args, "state_dir", None) else state_dir()
    if args.what in ("real", "all"):
        result = build_real(state)
        print(json.dumps({"command": "index.real", "result": result}, ensure_ascii=False,
                         sort_keys=True)[:4000])
    if args.what in ("v4", "all"):
        result = build_v4(state)
        print(json.dumps({"command": "index.v4", "result": result}, ensure_ascii=False,
                         sort_keys=True)[:4000])
    return 0
