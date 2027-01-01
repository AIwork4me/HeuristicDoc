"""Frozen R008 mapping, constants and evidence pins.

The mapping below is fixed before candidate costs are computed. It uses the
PP-DocLayoutV4 label list and the installed PaddleOCR-VL-1.8 routing rule:
only ``table`` uses Table Recognition, labels containing ``formula`` (except
``formula_number``) use Formula Recognition, and the other recognised blocks
use OCR. Ambiguous special-section labels go to OTHER rather than being called
body text.
"""
from __future__ import annotations

SCHEMA_INPUTS = "r008.1"
SCHEMA_AUDIT = "hd.r008.audit.v1"
SCHEMA_REPORT = "hd.r008.report.v1"

# Labels with an unambiguous main-prose recognition contract.
COARSE_MAP = {
    "text": "body",
    "doc_title": "heading",
    "paragraph_title": "heading",
    "figure_title": "caption",
    "number": "folio",
    "header": "header",
    "footer": "footer",
    "display_formula": "display_math",
}

# Known V4 labels that are deliberately not promoted to one of the six
# candidates. Their prompt/output contract may still be OCR.
OTHER_RAW_LABELS = {
    "abstract", "algorithm", "aside_text", "chart", "content",
    "figure_title_extra", "footer_image", "footnote", "formula_number",
    "header_image", "image", "inline_formula", "reference", "reference_content",
    "seal", "table", "vertical_text", "vision_footnote",
}

PROMPT_OCR = "OCR:"
PROMPT_TABLE = "Table Recognition:"
PROMPT_FORMULA = "Formula Recognition:"

FORMULA_LABELS = {"display_formula", "inline_formula"}
TABLE_LABELS = {"table"}
IMAGE_ONLY_LABELS = {"chart", "image", "header_image", "footer_image", "seal"}

EXPECTED_PAGES = 1651
EXPECTED_SOURCES = 933
EXPECTED_GROUPS = {"Z": (382, 298), "Adapt": (47, 34), "H": (739, 397),
                   "L": (419, 200), "X": (64, 4)}
EXPECTED_PARTS = {"first": 138, "cont": 1513}
EXPECTED_CROPS = {"first": 1124, "cont": 29453}
EXPECTED_TOTAL_CROPS = 30577
EXPECTED_RAW_BOXES = (1907, 45104, 47011)
EXPECTED_MERGED_BLOCKS = (1163, 33159, 34322)
EXPECTED_BEGIN_EVENTS = 30571
EXPECTED_RESPONSE_OK = 30564
EXPECTED_RESPONSE_ERROR = 7
EXPECTED_SKIPPED_EVENTS = 13
EXPECTED_SDK_RETRIES = 4
EXPECTED_EXTRA_TRIAL2 = 2
EXPECTED_RESUME_HTTP = 13
EXPECTED_COMPAT_CLI = 2
EXPECTED_TOTAL_STARTS = 30586

PIN_KEYS_SHA256 = "4e8a890f3ce02d07fcf9f5d47eaff7b92f7a068a588b658a0d892995e0d41039"
PIN_GT_SHA256 = "a45cd84b04ad8b793e775089640e6b681209abea33ead54c1828ddca35fae496"
PIN_P0R_INPUT_SHA256 = "5916b9a0801044dc0c9b714b4efade1796eed77f4ebe2134c1a4213ee3cf2d87"

# Files whose bytes define the fixed mapping, real-input reading and timing
# adapter. Hashed as a sorted path->sha256 manifest for inputs.json.
ADAPTER_FILES = (
    "scripts/r008/config.py",
    "scripts/r008/evidence.py",
    "scripts/r008/pixels.py",
    "scripts/r008/controls.py",
    "scripts/r008/adapter.py",
)

# The archived event clock is integral milliseconds but only changes every
# 15/16 ms tick. The conservative per-endpoint guard is the ceiling tick.
TICK_MS = 16
QUANTUM_NS = TICK_MS * 1_000_000

NS_PER_MS = 1_000_000


def coarse_label(raw):
    """Return the frozen coarse routing label, or 'unknown' when unmapped."""
    if not isinstance(raw, str) or not raw:
        return "unknown"
    if raw in COARSE_MAP:
        return COARSE_MAP[raw]
    if raw in OTHER_RAW_LABELS:
        return "other"
    return "unknown"


def expected_prompt(raw):
    """Return the prompt contract observed in the V1.8 route for a raw label."""
    if raw in TABLE_LABELS:
        return PROMPT_TABLE
    if raw in FORMULA_LABELS:
        return PROMPT_FORMULA
    if raw in IMAGE_ONLY_LABELS:
        return None
    return PROMPT_OCR
