"""Static, model-free trace of the real PP-DocLayoutV4 reading-order interface."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re

from heuristicdoc.reading_order import realdata
from heuristicdoc.reading_order.ledger import sha256_file
from .common import state_dir, write_json


def _lines(path):
    return Path(path).read_text("utf-8-sig").splitlines()


def _line_number(lines, needle):
    for i, line in enumerate(lines, 1):
        if needle in line:
            return i
    return None


def trace(state=None, paddlex_root=None):
    state = Path(state or state_dir())
    root = Path(paddlex_root or realdata.default_paddlex_root())
    processors = root / "inference" / "models" / "layout_analysis" / "processors.py"
    utils = root / "inference" / "models" / "layout_analysis" / "utils.py"
    model = root / "inference" / "models" / "object_detection" / "modeling" / "pp_doclayout_v4.py"
    result_code = root / "inference" / "pipelines" / "paddleocr_vl" / "result.py"
    files = [processors, utils, model, result_code]
    missing = [str(path) for path in files if not path.is_file()]
    if missing:
        raise FileNotFoundError("PP-DocLayoutV4/PaddleX sources not found: " + ", ".join(missing))
    proc = _lines(processors)
    util = _lines(utils)
    model_text = model.read_text("utf-8-sig")
    call_line = _line_number(proc, "order = compute_reading_order(")
    sort_line = _line_number(proc, "# Sort boxes by their order")
    lexsort_line = _line_number(proc, "sorted_idx = np.lexsort(")
    index_line = _line_number(proc, "boxes = update_order_index(")
    skip_start = _line_number(proc, "SKIP_ORDER_LABELS = [")
    skip_end = None
    if skip_start:
        for i in range(skip_start, min(len(proc), skip_start + 30)):
            if "]" in proc[i - 1]:
                skip_end = i
                break
    skip_labels = []
    if skip_start and skip_end:
        for line in proc[skip_start:skip_end - 1]:
            match = re.search(r'"([^"]+)"', line)
            if match:
                skip_labels.append(match.group(1))
    nms_line = _line_number(proc, "def nms_quad(")
    nms_score_line = None
    if nms_line:
        for i in range(nms_line, min(len(proc), nms_line + 80)):
            if "np.argsort(boxes[:, 1])" in proc[i - 1]:
                nms_score_line = i
                break
    dist_info = list(root.parent.glob("paddlex-*.dist-info"))
    version = None
    if dist_info:
        version = dist_info[0].name.split("-", 1)[1].rsplit(".dist-info", 1)[0]
    result = {
        "schema": "hd.r011.interface_trace.v1",
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "model_free": True,
        "paddlex_version": version,
        "package": "paddlex",
        "sources": {
            str(path.relative_to(root)).replace("\\", "/"): {
                "sha256": sha256_file(path), "bytes": path.stat().st_size,
            } for path in files
        },
        "d2ro_note": (
            "Local PaddleX 3.8.0 PP-DocLayoutV4 calls its reading-order heads S2R: "
            "ROOR direct-successor closure fused with a relative-order head, then a DAG "
            "decode outside the model graph. The frozen interface still produces "
            "box.order and is the object under test; R011 does not rename the model "
            "internals as its own contribution."
        ),
        "reading_order_call": {
            "file": "inference/models/layout_analysis/processors.py",
            "line": call_line,
            "symbol": "compute_reading_order(qi[keep], rel_logits, roor_logits)",
            "computed_after_score_threshold_keep": True,
            "input_fields": ["query_indices_qi", "rel_logits", "roor_logits"],
            "outputs_rank": "0-based rank per kept candidate",
        },
        "first_downstream_use": {
            "file": "inference/models/layout_analysis/processors.py",
            "sort_comment_line": sort_line,
            "lexsort_line": lexsort_line,
            "use": "order column appended at reading-order call is used to sort boxes before restructured_boxes output",
            "update_order_index_line": index_line,
            "skip_order_labels": skip_labels,
        },
        "filter_dependency": {
            "order_computed_before_nms_and_containment_filtering": True,
            "nms_quad_score_sort_line": nms_score_line,
            "nms_quad_score_column_only": bool(nms_score_line),
            "statement": (
                "Static code path shows NMS sorts by score column 1 and containment uses "
                "geometry/labels; the appended order is not passed to nms_quad and is not "
                "used by containment. This supports an order-function replacement slot "
                "before the lexsort without changing the thresholded detection set."
            ),
            "runtime_pipeline_equivalence_tested": False,
        },
        "merge_crop_request_dependency": {
            "order_sort_can_change_sequence_before_restructured_boxes": True,
            "merge_identity_and_ocr_request_content_runtime_equal_after_reordering": "UNKNOWN",
            "reason": (
                "R011 performs no 0.9B/model forward pass and does not have a verified "
                "region-level identity-preserving replay after replacing order. "
                "POST_MERGE_RERANK is therefore used for measured L2 experiments; "
                "ORDER_FUNCTION_REPLACEMENT is only a code-path finding, not a validated "
                "end-to-end replacement."
            ),
        },
        "evidence_levels": {
            "ORDER_FUNCTION_REPLACEMENT": {
                "status": "CODE_PATH_ONLY_NOT_RUNTIME_VALIDATED",
                "evidence": "postprocessors.py reading-order call precedes box sort; detection filter set independent in static code",
            },
            "POST_MERGE_RERANK": {
                "status": "USED_FOR_L2_MEASURED_EXPERIMENTS_CONSERVATIVELY",
                "evidence": "R006 full-02 stores postprocessed layout_det_res.boxes after original D2RO sorting/filtering; R011 reorders these saved boxes with original order stripped from policy input",
            },
            "MARKDOWN_REORDER_ONLY": {
                "status": "NOT_USED",
                "evidence": "No R011 policy receives Markdown text; no end-to-end OCR replay is claimed",
            },
            "ANNOTATION_ONLY": {
                "status": "USED_FOR_L1_MEASURED_EXPERIMENTS",
                "evidence": "OmniDocBench human layout boxes with order removed from policy input",
            },
        },
        "changes_same_candidate_set": {
            "box_geometries_labels_scores_unchanged_by_static_reorder": True,
            "pixels_and_ocr_requests_runtime_verified": False,
            "verdict": "UNKNOWN for end-to-end pixel/request identity; no claim of full D2RO replacement",
        },
    }
    write_json(state / "data" / "interface_trace.json", result)
    return result


def run(args):
    result = trace(getattr(args, "state_dir", None))
    print(json.dumps({"command": "trace-layout", "result": result}, ensure_ascii=False,
                     sort_keys=True)[:4000])
    return 0
