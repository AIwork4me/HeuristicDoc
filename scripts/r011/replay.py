"""L3 evidence receipt: never re-run OCR/VLM; mark non-equivalence honestly."""
from __future__ import annotations

import json
from pathlib import Path

from . import common
from .common import freeze_dir, read_json, utc_now, write_json


def run(args):
    state = Path(args.state_dir) if getattr(args, "state_dir", None) else common.state_dir()
    inventory_path = state / "data" / "r006_inventory.json"
    inventory = read_json(inventory_path)["summary"] if inventory_path.is_file() else {}
    vsim_path = freeze_dir() / "vsim.json"
    vsim = read_json(vsim_path) if vsim_path.is_file() else None
    audit_path = state / "audit" / "results.json"
    audit = read_json(audit_path) if audit_path.is_file() else None
    reveal = freeze_dir() / "audit_reveal.json"
    receipt = {
        "schema": "hd.r011.replay.l3.v1", "created_utc": utc_now(),
        "status": "NOT_RUN / INSUFFICIENT_REPLAY",
        "model_calls_new": 0, "official_scoring_calls_new": 0,
        "r006_pages_scope": 1651,
        "r006_pages_with_readable_result": inventory.get("pages_with_result"),
        "r006_raw_boxes": (inventory.get("total") or {}).get("raw_boxes"),
        "r006_ordered_boxes": (inventory.get("total") or {}).get("ordered_boxes"),
        "vsim_commit_sha": (vsim or {}).get("selected_commit_sha"),
        "audit_reveal_sha256": common.sha256_file(reveal) if reveal.is_file() else None,
        "T_original_order_replay": "NOT_RUN",
        "HL_vs_T_markdown_replay": "NOT_RUN",
        "official_Reading_Order_Edit": "NOT_RUN",
        "coverage": {
            "proven_equivalent_pages": 0,
            "proven_equivalent_page_worlds": 0,
            "available_historical_pages": inventory.get("pages_with_result"),
            "reason": "No model or official scorer call was made; frozen R006 outputs do not provide a request-identity proof for a reordered region set (region merge/crop and OCR request equivalence).",
        },
        "unavailable": ["full-page region identity proof", "crop equivalence proof",
                        "OCR request equivalence proof", "official content metrics"],
        "audit_criteria": (audit or {}).get("criteria"),
        "notes": "No restricted comparable subset is claimed without a verifiable identity mapping; all pages remain not run for L3. R006 historical V4 results were read-only and no model was loaded.",
    }
    out = state / "replay" / "l3_receipt.json"
    write_json(out, receipt)
    print(json.dumps({"command": "replay", "result": receipt,
                      "receipt": str(out)}, ensure_ascii=False, sort_keys=True)[:12000])
    return 0
