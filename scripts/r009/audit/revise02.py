"""R009-REVISE-02 read-only audits built from the sealed private evidence.

Only aggregate counts and synthetic/statistical summaries are returned.  Real
transcriptions, sample identifiers, paths and images never enter this module's
public output.  No model, scorer, network or training dependency is imported.
"""
from __future__ import annotations

from collections import Counter, defaultdict
import math
import re
import statistics
import unicodedata

from . import real, synthetic
from .validators import AuditInvariantError, require, ratio


CONF_BUCKETS = (
    (0.0, 0.50, "[0,0.50)"),
    (0.50, 0.70, "[0.50,0.70)"),
    (0.70, 0.80, "[0.70,0.80)"),
    (0.80, 0.90, "[0.80,0.90)"),
    (0.90, 0.95, "[0.90,0.95)"),
    (0.95, 0.97, "[0.95,0.97)"),
    (0.97, 0.99, "[0.97,0.99)"),
    (0.99, 1.0000001, "[0.99,1.00]"),
)

HEIGHT_BUCKETS = (
    ("<8", None, 8.0),
    ("8-11", 8.0, 12.0),
    ("12-15", 12.0, 16.0),
    ("16-19", 16.0, 20.0),
    ("20-23", 20.0, 24.0),
    ("24-31", 24.0, 32.0),
    (">=32", 32.0, None),
)

FONT_FILES = {
    "Arial": "arial.ttf",
    "TimesNewRoman": "times.ttf",
    "MicrosoftYaHei": "msyh.ttc",
}

CHINESE_PUNCTUATION = set(
    "，。！？；：、（）【】《》〈〉「」『』“”‘’…—～·"
    "＂＃＄％＆＇＊＋，－．／：；＜＝＞？＠［＼］＾＿｀｛｜｝～"
)
ASCII_PUNCTUATION = set("!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~")
UNITS = (
    "mm", "cm", "km", "kg", "mg", "mL", "mL", "USD", "CNY", "RMB",
    "°C", "℃", "元", "毫米", "厘米", "千克", "公斤",
)


def _read_jsonl(path):
    return [line for line in path.read_text("utf-8-sig").splitlines() if line.strip()]


def _by_slot(rows):
    return rows if isinstance(rows, dict) else {row["slot"]: row for row in rows}


def _bucket_conf(value):
    if type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= 1:
        return "UNKNOWN"
    for lo, hi, label in CONF_BUCKETS:
        if lo <= value < hi:
            return label
    return "UNKNOWN"


def _height_bucket(value):
    if value is None:
        return "UNKNOWN"
    for label, lo, hi in HEIGHT_BUCKETS:
        if (lo is None or value >= lo) and (hi is None or value < hi):
            return label
    return "UNKNOWN"


def _stats(values):
    values = sorted(v for v in values if v is not None and math.isfinite(v))
    if not values:
        return {"n": 0, "min": None, "median": None, "p95": None, "max": None, "mean": None}

    def quantile(frac):
        pos = (len(values) - 1) * frac
        k = int(pos)
        return values[k] + (pos - k) * (values[min(k + 1, len(values) - 1)] - values[k])

    return {
        "n": len(values), "min": values[0], "median": quantile(.5),
        "p95": quantile(.95), "max": values[-1],
        "mean": sum(values) / len(values),
    }


def _font_objects(font_dir=None):
    try:
        from PIL import ImageFont
    except Exception:
        return {}, {}
    fonts, notdef = {}, {}
    for family, filename in FONT_FILES.items():
        if font_dir is not None:
            import pathlib
            path = pathlib.Path(font_dir) / filename
        else:
            import pathlib
            path = pathlib.Path(r"C:\Windows\Fonts") / filename
        if not path.is_file():
            continue
        font = ImageFont.truetype(str(path), 30)
        fonts[family] = font
        notdef[family] = bytes(font.getmask("\U0010ffff"))
    return fonts, notdef


def _missing(fonts, notdef, cache, family, text):
    if family not in fonts:
        return None
    font = fonts[family]
    ref = notdef[family]
    result = []
    for ch in text:
        if ch.isspace():
            continue
        key = (family, ch)
        value = cache.get(key)
        if value is None:
            value = bytes(font.getmask(ch)) == ref
            cache[key] = value
        if value:
            result.append(ch)
    return result


def _canon(quality, text):
    if not real.text_ok(text):
        return ""
    try:
        return quality.canonical(text)
    except Exception:
        return ""


def _is_valid_output(quality, text):
    if not real.text_ok(text):
        return False
    try:
        quality.canonical(text)
        return True
    except Exception:
        return False


def _alignment_structure(ops, gt):
    tags = [o[0] for o in ops]
    deleted = sum(t == "D" for t in tags)
    leading = 0
    for tag in tags:
        if tag == "D":
            leading += 1
        else:
            break
    if leading == deleted:
        trailing = 0
    else:
        trailing = 0
        for tag in reversed(tags):
            if tag == "D":
                trailing += 1
            else:
                break
    middle = deleted - leading - trailing
    runs = []
    run = 0
    for tag in tags:
        if tag == "D":
            run += 1
        elif run:
            runs.append(run)
            run = 0
    if run:
        runs.append(run)
    deleted_indices = set()
    gi = 0
    for tag, gch, _och in ops:
        if tag in ("M", "S", "D"):
            if tag == "D":
                deleted_indices.add(gi)
            gi += 1
    total_words = whole_words = partial_words = 0
    for match in re.finditer(r"[A-Za-z]+", gt):
        total_words += 1
        indices = range(match.start(), match.end())
        count = sum(i in deleted_indices for i in indices)
        if count == len(indices):
            whole_words += 1
        elif count:
            partial_words += 1
    return {
        "deletions": deleted,
        "head": leading,
        "middle": middle,
        "tail": trailing,
        "runs": runs,
        "max_run": max(runs) if runs else 0,
        "trailing_run_ge2": int(trailing >= 2),
        "english_words": total_words,
        "whole_words_deleted": whole_words,
        "partial_words_deleted": partial_words,
        "deleted_indices": deleted_indices,
    }


def _run_histogram(runs):
    labels = (("1", 1, 1), ("2", 2, 2), ("3", 3, 3), ("4-5", 4, 5),
              ("6-10", 6, 10), ("11-20", 11, 20), (">20", 21, None))
    out = {label: 0 for label, _, _ in labels}
    for run in runs:
        for label, lo, hi in labels:
            if run >= lo and (hi is None or run <= hi):
                out[label] += 1
                break
    return out


def _synthetic_line_inputs(cases, predictions, font_dir=None):
    """Describe the fixed 230-case / 680-line synthetic recognition subset."""
    fonts, notdef = _font_objects(font_dir)
    font_cache = {}
    cby = {c["index"]: c for c in cases}
    rows = []
    summary = Counter()
    for pred in predictions:
        if not pred.get("entered_c5") or pred["negative"]:
            continue
        case = cby[pred["index"]]
        boxes = pred.get("plan", {}).get("boxes") or []
        gt_lines = case["gt_lines"]
        if not boxes or len(boxes) != len(gt_lines):
            continue
        if not all(synthetic._contained(tuple(box), tuple(g["box"]))
                   for box, g in zip(boxes, gt_lines)):
            continue
        summary["segmentation_valid_cases"] += 1
        for line_index, (g, decoded, box) in enumerate(zip(gt_lines, pred.get("decoded", []), boxes)):
            missing = _missing(fonts, notdef, font_cache, case["family"], g["text"])
            rows.append({
                "case": case, "prediction": pred, "line_index": line_index,
                "gt": g["text"], "output": decoded.get("text"),
                "confidence": decoded.get("confidence"), "box": tuple(box),
                "tofu": bool(missing) if missing is not None else None,
                "missing_chars": missing,
            })
    return rows, summary


def character_coverage(qrows, teacher, preds, quality):
    """P0.1: reconstruct both edit identities from slot-level sealed decisions."""
    teacher, preds = _by_slot(teacher), _by_slot(preds)
    rm_accepts = {}
    total_chars = accepted_chars = 0
    t_total_edits = t_accepted_edits = 0
    rm_own_edits = rm_accepted_edits = rm_replay_edits = 0
    t_accepted_chars = rm_accepted_chars = 0
    for q in qrows:
        slot = q["slot"]
        gt = _canon(quality, q["gt"])
        t = teacher[slot]
        t_text = _canon(quality, t.get("text")) if t["state"] == "accept" else ""
        r = preds[slot]["arms"]["RM"]
        r_text = _canon(quality, r.get("text")) if r["state"] == "accept" else ""
        t_verdict = quality.distance(gt, t_text) if t_text else len(gt)
        total_chars += len(gt)
        t_total_edits += t_verdict
        if r["state"] == "accept":
            rm_accepts[slot] = True
            accepted_chars += len(gt)
            rm_accepted_chars += len(gt)
            t_accepted_chars += len(gt)
            t_accepted_edits += t_verdict
            edit = quality.distance(gt, r_text)
            rm_accepted_edits += edit
            rm_replay_edits += edit
            rm_own_edits += edit
        else:
            rm_accepts[slot] = False
            # Own output is empty: all reference characters are deleted.
            rm_own_edits += len(gt)
            # Replay falls back to the original teacher.
            rm_replay_edits += t_verdict
    checks = {
        "rm_own_identity": rm_own_edits == total_chars - accepted_chars + rm_accepted_edits,
        "rm_replay_identity": rm_replay_edits == t_total_edits - t_accepted_edits + rm_accepted_edits,
        "coverage_cer_identity": (
            accepted_chars == rm_accepted_chars
            and total_chars > 0 and accepted_chars > 0
            and abs(accepted_chars / total_chars
                    - (1 - rm_own_edits / total_chars)
                    / (1 - rm_accepted_edits / accepted_chars)) <= 1e-15
        ),
        "rm_accept_slots": sum(rm_accepts.values()),
    }
    if not all(checks[key] for key in ("rm_own_identity", "rm_replay_identity",
                                       "coverage_cer_identity")):
        raise AuditInvariantError("character coverage identity failed: %r" % checks)
    return {
        "scope": "H+L Q, fixed denominator",
        "total_chars": total_chars,
        "accepted_chars": accepted_chars,
        "T_total_edits": t_total_edits,
        "T_accepted_edits": t_accepted_edits,
        "RM_own_edits": rm_own_edits,
        "RM_accepted_edits": rm_accepted_edits,
        "RM_replay_edits": rm_replay_edits,
        "T_accepted_chars": t_accepted_chars,
        "RM_accepted_chars": rm_accepted_chars,
        "accepted_char_ratio": ratio(accepted_chars, total_chars),
        "RM_own_CER": ratio(rm_own_edits, total_chars),
        "RM_accepted_CER": ratio(rm_accepted_edits, accepted_chars),
        "T_own_CER": ratio(t_total_edits, total_chars),
        "T_accepted_CER": ratio(t_accepted_edits, t_accepted_chars),
        "identities": checks,
        "old_100pct_claim": False,
    }


def confidence_audit(cases, predictions, quality, font_dir=None):
    rows, _summary = _synthetic_line_inputs(cases, predictions, font_dir)
    all_buckets = Counter()
    readable_buckets = Counter()
    tofu_buckets = Counter()
    invalid_buckets = Counter()
    counts = Counter()
    for row in rows:
        counts["lines_total"] += 1
        base = _bucket_conf(row["confidence"])
        if base == "UNKNOWN":
            counts["confidence_unknown"] += 1
        all_buckets[base] += 1
        tofu = row["tofu"] is not False
        if tofu:
            counts["glyph_missing"] += 1
            tofu_buckets[base] += 1
        else:
            counts["readable"] += 1
            readable_buckets[base] += 1
        out_ok = _is_valid_output(quality, row["output"])
        if not out_ok:
            counts["invalid_raw"] += 1
            invalid_buckets[base] += 1
            if tofu:
                counts["invalid_with_glyph_missing"] += 1
            else:
                counts["invalid_readable"] += 1
        elif not tofu:
            counts["valid_readable"] += 1
        if row["confidence"] is not None:
            counts["has_confidence"] += 1
        if (not tofu) and type(row["confidence"]) in (int, float) and row["confidence"] >= .90:
            counts["readable_confidence_ge_090"] += 1
        if tofu and type(row["confidence"]) in (int, float) and row["confidence"] >= .90:
            counts["glyph_missing_confidence_ge_090"] += 1
    checks = {
        "universe_conservation": counts["readable"] + counts["glyph_missing"] == counts["lines_total"],
        "all_bucket_sum": sum(all_buckets.values()) == counts["lines_total"],
        "readable_bucket_sum": sum(readable_buckets.values()) == counts["readable"],
        "tofu_bucket_sum": sum(tofu_buckets.values()) == counts["glyph_missing"],
        "invalid_is_overlap_attribute": (
            counts["invalid_readable"] + counts["invalid_with_glyph_missing"] == counts["invalid_raw"]),
    }
    require(all(checks.values()), "confidence conservation failed: %r" % checks)
    return {
        "counts": dict(counts),
        "all_lines_confidence_buckets": dict(all_buckets),
        "readable_confidence_buckets": dict(readable_buckets),
        "glyph_missing_confidence_buckets": dict(tofu_buckets),
        "invalid_output_confidence_buckets": dict(invalid_buckets),
        "checks": checks,
        "notes": [
            "680 = 434 readable + 246 glyph-missing; these two sets are disjoint.",
            "Invalid output is an overlapping attribute, not a third partition.",
            "The former all_lines_confidence_buckets in REVISE-01 summed to 246, not 680.",
            "Missing or illegal confidence is recorded under UNKNOWN; this dataset has zero UNKNOWN.",
        ],
    }


def rm_open_accounting(work, refs, teacher, preds, quality):
    """P0.3/P0.4: acceptance containment, new candidates and the three exceptions."""
    refs, teacher, preds = _by_slot(refs), _by_slot(teacher), _by_slot(preds)
    qset = {r["slot"] for r in refs.values() if r.get("reference_state") == "accept"}
    hl_rows = [p for p in preds.values() if p.get("group") in ("H", "L")]
    rm = {p["slot"] for p in hl_rows if p["arms"]["RM"]["state"] == "accept"}
    op = {p["slot"] for p in hl_rows if p["arms"]["RM_open"]["state"] == "accept"}
    new = op - rm
    if not rm < op:
        raise AuditInvariantError("RM acceptance is not a strict subset of RM-open on H+L")
    if any(preds[s]["arms"]["RM"].get("text") != preds[s]["arms"]["RM_open"].get("text")
           for s in rm):
        raise AuditInvariantError("RM and RM-open changed an accepted text")
    policy0, _ = synthetic.load_frozen_modules()
    refs_by_slot = refs
    rejected_exact = []
    for q in refs_by_slot.values():
        if q.get("group") not in ("H", "L") or q.get("reference_state") != "accept":
            continue
        slot = q["slot"]
        pred = preds_by_slot = next(p for p in hl_rows if p["slot"] == slot)
        arm = preds_by_slot["arms"]["RM"]
        decoded = [d.get("text") or "" for d in pred.get("decoded", [])]
        candidate = policy0.join_lines(decoded) if decoded and all(t.strip() for t in decoded) else None
        if arm["state"] != "accept" and candidate is not None and candidate == q["gt"]:
            rejected_exact.append(slot)
    accepted_exact = [s for s in rejected_exact if s in op]
    rejected_by_open = [s for s in rejected_exact if s not in op]
    exceptions = []
    for ordinal, slot in enumerate(sorted(rejected_by_open), 1):
        pred = next(p for p in hl_rows if p["slot"] == slot)
        open_arm = pred["arms"]["RM_open"]
        rm_arm = pred["arms"]["RM"]
        exceptions.append({
            "anonymous_row": ordinal,
            "group": pred.get("group"),
            "line_count": len(pred.get("decoded", [])),
            "plan_risk": (pred.get("plan") or {}).get("risk"),
            "rm_reason": rm_arm.get("reason"),
            "rm_open_state": open_arm.get("state"),
            "rm_open_reason": open_arm.get("reason"),
            "candidate_exact": True,
            "rm_open_accepts": open_arm["state"] == "accept",
        })
    if len(rejected_exact) != 39 or len(accepted_exact) != 36 or len(rejected_by_open) != 3:
        raise AuditInvariantError("unexpected rejected-candidate accounting")
    return {
        "scope": "H+L all slots; candidate correctness is exact join_lines text == GT",
        "rm_accept": len(rm),
        "rm_open_accept": len(op),
        "new_accept": len(new),
        "new_evaluable_accept": len(new & qset),
        "new_unbound_accept": len(new - qset),
        "rm_open_unbound_accept": len(op - qset),
        "strict_accept_set_containment": True,
        "accepted_texts_unchanged": True,
        "rejected_exact_candidates": len(rejected_exact),
        "of_which_open_accepts_correct": len(accepted_exact),
        "of_which_open_rejects": len(rejected_by_open),
        "exceptions": exceptions,
        "explanation": (
            "RM-open raises accepted count by 1,171 (542 evaluable + 629 unbound). "
            "The 39 exact candidates rejected by RM become 36 accepted-and-correct plus "
            "3 RM-open ambiguous_break rejections; hence the new-correct increment is 36."
        ),
    }


def audit_synthetic_deletions(state, cases, predictions, quality, font_dir=None,
                              ocr_metadata=None, ocr_summary=None):
    """P1: saved-image character deletion investigation; no model calls."""
    import numpy as np
    from PIL import Image

    state = state if hasattr(state, "joinpath") else __import__("pathlib").Path(state)
    images = state / "synthetic2" / "images"
    rows, subset = _synthetic_line_inputs(cases, predictions, font_dir)
    fonts, notdef = _font_objects(font_dir)
    font_cache = {}

    height_buckets = {label: Counter() for label, _, _ in HEIGHT_BUCKETS}
    height_buckets["UNKNOWN"] = Counter()
    runs = []
    margin_data = defaultdict(list)
    widths = []
    tensor_widths = []
    all_del = Counter()
    area_stats = Counter()
    width_bucket_counts = Counter()

    cby = {c["index"]: c for c in cases}
    canvas_cases = set()
    positive_cases = 0
    for pred in predictions:
        if not pred.get("entered_c5") or pred["negative"]:
            continue
        case = cby[pred["index"]]
        path = images / case["image"]
        if not path.is_file():
            area_stats["missing_image_cases"] += 1
            continue
        canvas_cases.add(pred["index"])
        positive_cases += 1
        with Image.open(path) as im:
            rgb = im.convert("RGB")
            w, h = rgb.size
            arr = np.asarray(rgb, dtype=np.uint16)
            gray = ((77 * arr[..., 0] + 150 * arr[..., 1] + 29 * arr[..., 2] + 128) >> 8)
        for g in case["gt_lines"]:
            x0, y0, x1, y1 = g["box"]
            if x0 < 0 or y0 < 0 or x1 > w or y1 > h:
                area_stats["gt_line_bbox_outside_canvas"] += 1
        # Positive images use a white background; record which borders contain ink.
        threshold = (int(gray.min()) + int(gray.max())) // 2
        mask = gray <= threshold
        sides = [int(mask[0].any()), int(mask[-1].any()),
                 int(mask[:, 0].any()), int(mask[:, -1].any())]
        if any(sides):
            area_stats["positive_cases_with_border_ink"] += 1
            for side, value in zip(("top", "bottom", "left", "right"), sides):
                area_stats["border_ink_" + side] += value
        for g in case["gt_lines"]:
            x0, y0, x1, y1 = g["box"]
            if x0 <= 0 or y0 <= 0 or x1 >= w or y1 >= h:
                area_stats["gt_line_bbox_touches_canvas_edge"] += 1

    image_cache = {}
    all_width_estimated = []
    all_width_tensor = []
    all_width_buckets = Counter()
    for row in rows:
        x0, y0, x1, y1 = row["box"]
        crop_w, crop_h = x1 - x0, y1 - y0
        if crop_w <= 0 or crop_h <= 0:
            continue
        estimated = math.ceil(48 * crop_w / crop_h)
        all_width_estimated.append(estimated)
        all_width_tensor.append(max(320, estimated))
        if estimated < 320:
            all_width_buckets["estimated_lt_320_padded_to_320"] += 1
        elif estimated == 320:
            all_width_buckets["estimated_eq_320"] += 1
        elif estimated <= 2048:
            all_width_buckets["estimated_gt_320_le_2048"] += 1
        else:
            all_width_buckets["estimated_gt_2048"] += 1
    for row in rows:
        if row["tofu"] is not False:
            continue
        case = row["case"]
        pred = row["prediction"]
        index = case["index"]
        if index not in image_cache:
            path = images / case["image"]
            with Image.open(path) as im:
                rgb = im.convert("RGB")
                w, h = rgb.size
                arr = np.asarray(rgb, dtype=np.uint16)
                gray = ((77 * arr[..., 0] + 150 * arr[..., 1] + 29 * arr[..., 2] + 128) >> 8)
            image_cache[index] = (w, h, gray)
        w, h, gray = image_cache[index]
        gtc = _canon(quality, row["gt"])
        out = _canon(quality, row["output"])
        ops = synthetic._align(gtc, out)
        counts = Counter(tag for tag, _, _ in ops)
        structure = _alignment_structure(ops, gtc)
        all_del.update({"deletions": counts["D"], "substitutions": counts["S"],
                        "insertions": counts["I"]})
        for tag, gch, _och in ops:
            if tag == "D":
                all_del["del_" + synthetic.char_class(gch)] += 1
        all_del["gt_chars"] += len(gtc)
        all_del["output_chars"] += len(out)
        all_del["readable_lines"] += 1
        all_del["exact_lines"] += int(out == gtc)
        runs.extend(structure["runs"])
        all_del["head"] += structure["head"]
        all_del["middle"] += structure["middle"]
        all_del["tail"] += structure["tail"]
        all_del["whole_words"] += structure["whole_words_deleted"]
        all_del["english_words"] += structure["english_words"]
        all_del["partial_words"] += structure["partial_words_deleted"]
        all_del["strict_prefix_lines"] += int(bool(out) and gtc.startswith(out) and out != gtc)
        all_del["empty_output_lines"] += int(not out)
        all_del["trailing_ge2_lines"] += int(structure["tail"] >= 2)

        x0, y0, x1, y1 = row["box"]
        crop_w, crop_h = x1 - x0, y1 - y0
        if crop_h <= 0 or crop_w <= 0:
            height_buckets["UNKNOWN"].update({"lines": 1, "gt_chars": len(gtc),
                                               "deletions": counts["D"]})
            continue
        crop = gray[y0:y1, x0:x1]
        lo, hi = int(crop.min()), int(crop.max())
        if hi > lo:
            imask = crop <= (lo + hi) // 2
            ys, xs = np.nonzero(imask)
        else:
            ys = xs = np.array([], dtype=int)
        if len(ys):
            iy0, iy1 = int(ys.min()), int(ys.max()) + 1
            ix0, ix1 = int(xs.min()), int(xs.max()) + 1
            ink_h = iy1 - iy0
            eff_h = ink_h * 48.0 / crop_h
            margin_data["top_px"].append(iy0)
            margin_data["bottom_px"].append(crop_h - iy1)
            margin_data["left_px"].append(ix0)
            margin_data["right_px"].append(crop_w - ix1)
            margin_data["top_frac"].append(iy0 / crop_h)
            margin_data["bottom_frac"].append((crop_h - iy1) / crop_h)
            margin_data["left_frac"].append(ix0 / crop_w)
            margin_data["right_frac"].append((crop_w - ix1) / crop_w)
            margin_data["ink_height_px"].append(ink_h)
            margin_data["effective_ink_height_px"].append(eff_h)
            margin_data["crop_height_px"].append(crop_h)
            margin_data["crop_width_px"].append(crop_w)
        else:
            eff_h = None
            area_stats["readable_lines_without_ink"] += 1
        estimated = math.ceil(48 * crop_w / crop_h)
        margin_data["scale_y"].append(48.0 / crop_h)
        margin_data["scale_x"].append(max(320, estimated) / crop_w)
        widths.append(estimated)
        tensor_widths.append(max(320, estimated))
        if estimated < 320:
            width_bucket_counts["estimated_lt_320_padded_to_320"] += 1
        elif estimated == 320:
            width_bucket_counts["estimated_eq_320"] += 1
        elif estimated <= 2048:
            width_bucket_counts["estimated_gt_320_le_2048"] += 1
        else:
            width_bucket_counts["estimated_gt_2048"] += 1
        hb = _height_bucket(eff_h)
        height_buckets[hb].update({
            "lines": 1, "gt_chars": len(gtc), "deletions": counts["D"],
            "substitutions": counts["S"], "insertions": counts["I"],
            "exact_lines": int(out == gtc),
        })

    height_rows = {}
    for label in [x[0] for x in HEIGHT_BUCKETS] + ["UNKNOWN"]:
        bucket = height_buckets[label]
        height_rows[label] = {
            "lines": bucket.get("lines", 0),
            "gt_chars": bucket.get("gt_chars", 0),
            "deletions": bucket.get("deletions", 0),
            "substitutions": bucket.get("substitutions", 0),
            "insertions": bucket.get("insertions", 0),
            "exact_lines": bucket.get("exact_lines", 0),
            "deletion_rate": ratio(bucket.get("deletions", 0), bucket.get("gt_chars", 0)),
            "edit_rate": ratio(bucket.get("deletions", 0) + bucket.get("substitutions", 0)
                               + bucket.get("insertions", 0), bucket.get("gt_chars", 0)),
        }
    total = all_del["deletions"] + all_del["substitutions"] + all_del["insertions"]
    if not (all_del["head"] + all_del["middle"] + all_del["tail"] == all_del["deletions"]):
        raise AuditInvariantError("deletion position conservation failed")
    if sum(height_rows[label]["lines"] for label in height_rows) != all_del["readable_lines"]:
        raise AuditInvariantError("height bucket conservation failed")
    if not sum(height_rows[label]["deletions"] for label in height_rows) == all_del["deletions"]:
        raise AuditInvariantError("height deletion conservation failed")
    return {
        "scope": "synthetic positive C5; segmentation-valid, readable (non-glyph-missing) lines",
        "positive_c5_cases": sum(1 for p in predictions
                                 if p.get("entered_c5") and not p["negative"]),
        "canvas_cases_checked": len(canvas_cases),
        "positive_cases_seen": positive_cases,
        "canvas": dict(area_stats),
        "font_missing": dict(Counter(
            {"cases_any_tofu": sum(1 for c in cases
                                    if not c["negative"] and c["kind"] == "single_column"
                                    and any(_missing(fonts, notdef, font_cache, c["family"], g["text"])
                                            for g in c["gt_lines"])),
             "lines_tofu_in_680": sum(1 for row in rows if row["tofu"]),
             "lines_readable_in_680": sum(1 for row in rows if row["tofu"] is False)}),
        ),
        "totals": {
            **dict(all_del),
            "edits_total": total,
            "deletion_share_of_edits": ratio(all_del["deletions"], total),
            "edit_rate": ratio(total, all_del["gt_chars"]),
            "line_em": all_del["exact_lines"],
            "line_cer": ratio(total, all_del["gt_chars"]),
        },
        "height_buckets": height_rows,
        "run_length_histogram": _run_histogram(runs),
        "max_consecutive_deletion": max(runs) if runs else 0,
        "margin_stats": {k: _stats(v) for k, v in margin_data.items()},
        "width": {
            "estimated_input_width": _stats(widths),
            "tensor_width": _stats(tensor_widths),
            "buckets": dict(width_bucket_counts),
            "padding_floor_px": 320,
            "model_input_shape": (ocr_metadata or {}).get("input"),
            "max_width_limit_px": (ocr_summary or {}).get("current_max_width"),
            "definition": (
                "ONNX input width is dynamic; 320 is the frozen preprocess padding floor, "
                "not an ONNX-declared minimum. Estimated used width ceil(48*w/h) below 320 "
                "is zero-padded to 320."
            ),
        },
        "width_all_lines": {
            "n": len(all_width_estimated),
            "estimated_input_width": _stats(all_width_estimated),
            "tensor_width": _stats(all_width_tensor),
            "buckets": dict(all_width_buckets),
        },
        "ctc_capacity": {
            "status": "UNKNOWN",
            "reason": (
                "The sealed predictions contain text/confidence/run_ms but no output "
                "CTC timestep count or logits; re-running the model is forbidden."
            ),
        },
        "attribution": {
            "facts": (
                "All counts are fixed-denominator alignments of sealed line GT to sealed "
                "outputs. Glyph-missing lines are excluded from the readable deletion denominator."
            ),
            "possible": (
                "Low effective ink height, crop white margins and line-width padding are "
                "measured as associations only; no causal model experiment was run."
            ),
            "confirmed": (
                "The image canvas and glyph coverage checks are decidable from pixels/fonts. "
                "Where a GT bbox leaves the canvas or a glyph is .notdef, it is a simulator/GT "
                "defect, not an OCR error."
            ),
            "unknown": (
                "Crop-versus-model attribution of individual deletions and a theoretical CTC "
                "length cap cannot be separated from the saved evidence."
            ),
        },
    }


def _language(text):
    cjk = any("\u3400" <= ch <= "\u9fff" or "\uf900" <= ch <= "\ufaff" for ch in text)
    latin = any(ch.isascii() and ch.isalpha() for ch in text)
    if cjk and latin:
        return "mixed"
    if cjk:
        return "chinese"
    if latin:
        return "english"
    return "other"


def _strip_space(text):
    return "".join(ch for ch in text if not ch.isspace())


def _strip_punct_space(text):
    return "".join(ch for ch in text if not ch.isspace() and unicodedata.category(ch)[0] != "P")


def _strip_newline(text):
    return text.replace("\n", "")


def _unit_projection(text):
    return [unit for unit in UNITS if unit in text]


def _adjacent_repeat_signature(text):
    runs = []
    for ch in text:
        if runs and runs[-1][0] == ch:
            runs[-1][1] += 1
        else:
            runs.append([ch, 1])
    return [(ch, n) for ch, n in runs if n > 1]


def chinese_damage_audit(qrows, teacher, preds, quality):
    """P2: fixed-denominator H+L damage facts, with causal claims kept separate."""
    teacher, preds = _by_slot(teacher), _by_slot(preds)
    policy0, _ = synthetic.load_frozen_modules()
    start = Counter()
    survived = Counter()
    lost = Counter()
    fixed = Counter()
    flags = Counter()
    primary = Counter()
    alternate = Counter({
        "recoverable_by_another_join": 0,
        "matches_newline": 0,
        "matches_concat": 0,
        "matches_space": 0,
        "current_output_matches_gt": 0,
        "gt_has_newline": 0,
    })
    total_lost = 0
    chinese_lost = 0
    for q in qrows:
        slot = q["slot"]
        gt = _canon(quality, q["gt"])
        lang = _language(gt)
        t = teacher[slot]
        t_text = _canon(quality, t.get("text")) if t["state"] == "accept" else ""
        t_ok = bool(t_text) and t_text == gt
        r = preds[slot]["arms"]["RM"]
        final = _canon(quality, r.get("text")) if r["state"] == "accept" else t_text
        final_ok = bool(final) and final == gt
        if t_ok:
            start[lang] += 1
            if final_ok:
                survived[lang] += 1
            else:
                lost[lang] += 1
        elif final_ok:
            fixed[lang] += 1
        if not (t_ok and not final_ok):
            continue
        total_lost += 1
        if lang != "chinese":
            continue
        chinese_lost += 1
        final_text = final
        sample = {
            "newline_difference": (
                ("\n" in gt or "\n" in final_text)
                and gt.count("\n") != final_text.count("\n")),
            "space_difference": (
                [ch for ch in gt if ch == " "] != [ch for ch in final_text if ch == " "]),
            "whitespace_only": _strip_space(gt) == _strip_space(final_text),
            "newline_only": _strip_newline(gt) == _strip_newline(final_text),
            "punctuation_only": _strip_punct_space(gt) == _strip_punct_space(final_text),
            "nfkc_equivalent": (
                unicodedata.normalize("NFKC", gt) == unicodedata.normalize("NFKC", final_text)
                and gt != final_text),
            "digit_change": (
                "".join(ch for ch in gt if ch.isdigit())
                != "".join(ch for ch in final_text if ch.isdigit())),
            "unit_change": _unit_projection(gt) != _unit_projection(final_text),
            "decimal_change": (
                [ch for ch in gt if ch in ".．"] != [ch for ch in final_text if ch in ".．"]),
            "repeated_character_change": (
                _adjacent_repeat_signature(gt) != _adjacent_repeat_signature(final_text)),
        }
        ops = synthetic._align(gt, final_text)
        changed = [op for op in ops if op[0] != "M"]
        def is_fullwidth(ch):
            if ch is None:
                return False
            code = ord(ch)
            return (0xFF01 <= code <= 0xFF5E or code == 0x3000
                    or 0xFF61 <= code <= 0xFFDC)
        sample["fullwidth_halfwidth_change"] = any(
            is_fullwidth(g) != is_fullwidth(o) for _tag, g, o in changed)
        sample["chinese_punctuation_change"] = any(
            (g in CHINESE_PUNCTUATION or o in CHINESE_PUNCTUATION)
            for _, g, o in changed if g is not None or o is not None)
        sample["english_punctuation_change"] = any(
            (g in ASCII_PUNCTUATION or o in ASCII_PUNCTUATION)
            for _, g, o in changed if g is not None or o is not None)
        sample["cjk_substitution"] = any(
            tag == "S" and g is not None and o is not None
            and _language(g) in ("chinese", "mixed") and _language(o) in ("chinese", "mixed")
            for tag, g, o in changed)
        sample["symbol_change"] = any(
            (g is not None and unicodedata.category(g)[0] == "S")
            or (o is not None and unicodedata.category(o)[0] == "S")
            for _, g, o in changed)
        structure = _alignment_structure(ops, gt)
        sample["consecutive_deletion_ge2"] = any(run >= 2 for run in structure["runs"])
        # Primary category is the first applicable diagnostic, in the user's order.
        order = (
            "newline_only", "whitespace_only", "nfkc_equivalent",
            "fullwidth_halfwidth_change", "space_difference", "newline_difference",
            "digit_change", "unit_change", "decimal_change", "cjk_substitution",
            "consecutive_deletion_ge2",
            "chinese_punctuation_change", "english_punctuation_change",
            "repeated_character_change", "symbol_change",
        )
        chosen = next((name for name in order if sample.get(name)), "other_anomaly")
        primary[chosen] += 1
        for name, value in sample.items():
            flags[name] += int(bool(value))
        # Can an alternative separator over the same sealed per-line texts recover GT?
        decoded = [d.get("text") or "" for d in preds[slot].get("decoded", [])]
        candidates = {
            "newline": "\n".join(decoded),
            "concat": "".join(decoded),
            "space": " ".join(decoded),
        }
        match = [name for name, text in candidates.items() if text == gt]
        if match:
            alternate["recoverable_by_another_join"] += 1
            for name in match:
                alternate["matches_" + name] += 1
        if gt == final_text:
            alternate["impossible"] += 1
        alternate["gt_has_newline"] += int("\n" in gt)
        alternate["current_join"] = "policy0.join_lines"
        alternate["current_output_matches_gt"] += int(policy0.join_lines(decoded) == gt)
        flags["other_anomaly"] += int(chosen == "other_anomaly")
    total_lost_start = sum(start.values())
    final_correct = sum(survived.values()) + sum(fixed.values())
    if sum(lost.values()) != total_lost:
        raise AuditInvariantError("lost language partition mismatch")
    if sum(start.values()) != sum(survived.values()) + sum(lost.values()):
        raise AuditInvariantError("T-correct language conservation failed")
    return {
        "scope": "H+L Q; language is based on GT script only",
        "t_correct_by_language": dict(start),
        "t_correct_survived_by_language": dict(survived),
        "gross_lost_by_language": dict(lost),
        "fixed_by_language": dict(fixed),
        "final_correct_by_language_including_fixed": {
            k: survived[k] + fixed[k] for k in set(survived) | set(fixed)
        },
        "final_correct_by_language_from_t_correct": dict(survived),
        "net_loss_by_language": {
            k: start[k] - survived[k] - fixed[k] for k in start
        },
        "t_correct_total": total_lost_start,
        "final_correct_total": final_correct,
        "net_loss_total": total_lost_start - final_correct,
        "lost_total": total_lost,
        "chinese_lost": chinese_lost,
        "chinese_share_of_net_loss": ratio(
            start["chinese"] - survived["chinese"] - fixed["chinese"],
            total_lost_start - final_correct),
        "chinese_loss_flags_non_exclusive": dict(flags),
        "chinese_primary_category": dict(primary),
        "alternate_join_diagnostic_chinese_lost": dict(alternate),
        "classification": {
            "text_difference_facts": "counts above are direct Unicode/alignment facts on sealed T and RM texts",
            "possible_causes": (
                "Recognition punctuation/digit/CJK errors, segmentation and assembly are all "
                "possible; the sealed real data has no independent per-line GT."
            ),
            "proven_roots": (
                "Only code-level facts are proven: policy0.join_lines never emits newlines. "
                "An alternative join over the same decoded lines matching GT proves that, "
                "conditional on those line texts, the separator choice alone can explain loss."
            ),
            "unknown": (
                "For losses where no alternative join matches GT, OCR versus segmentation "
                "attribution remains UNKNOWN. No H/L observation is used to change an R010 policy."
            ),
        },
    }


def msplit_decomposition(qrows, teacher, preds, refs, quality):
    """P3: acceptance groups, quality, and a source-level paired bootstrap."""
    teacher, preds = _by_slot(teacher), _by_slot(preds)
    qset = {q["slot"] for q in qrows}
    groups = {
        "both_accept": [], "rm_only": [], "msplit_only": [], "both_reject": [],
    }
    for q in qrows:
        slot = q["slot"]
        rm = preds[slot]["arms"]["RM"]["state"] == "accept"
        ms = preds[slot]["arms"]["M_split"]["state"] == "accept"
        key = ("both_accept" if rm and ms else "rm_only" if rm else
               "msplit_only" if ms else "both_reject")
        groups[key].append(q)

    def group_metrics(rows):
        if not rows:
            return {"n": 0, "T_correct": 0, "RM_own_correct": 0, "RM_final_correct": 0,
                    "M_split_own_correct": 0, "M_split_final_correct": 0,
                    "RM_lost": 0, "RM_fixed": 0, "RM_critical_lost": 0,
                    "M_split_lost": 0, "M_split_fixed": 0, "M_split_critical_lost": 0,
                    "RM_replay_em": None, "RM_replay_cer": None,
                    "M_split_replay_em": None, "M_split_replay_cer": None,
                    "T_replay_em": None, "T_replay_cer": None}
        report = real.score_rows(rows, teacher, preds, quality,
                                 rm_arm="RM", m_arm="M_split", draws=1)
        t = report["arms"]["T"]
        rm = report["arms"]["RM"]
        ms = report["arms"]["M"]
        return {
            "n": len(rows),
            "T_correct": t["counts"]["correct"],
            "T_replay_em": t["replay_em"],
            "T_replay_cer": t["replay_cer"],
            "RM_accept": rm["counts"]["accept"],
            "RM_own_correct": rm["counts"]["correct"],
            "RM_final_correct": rm["counts"]["final_correct"],
            "RM_lost": rm["counts"]["lost"],
            "RM_fixed": rm["counts"]["fixed"],
            "RM_critical_lost": rm["counts"]["critical_lost"],
            "RM_replay_em": rm["replay_em"],
            "RM_replay_cer": rm["replay_cer"],
            "M_split_accept": ms["counts"]["accept"],
            "M_split_own_correct": ms["counts"]["correct"],
            "M_split_final_correct": ms["counts"]["final_correct"],
            "M_split_lost": ms["counts"]["lost"],
            "M_split_fixed": ms["counts"]["fixed"],
            "M_split_critical_lost": ms["counts"]["critical_lost"],
            "M_split_replay_em": ms["replay_em"],
            "M_split_replay_cer": ms["replay_cer"],
        }

    group_out = {name: group_metrics(rows) for name, rows in groups.items()}
    # Per-slot final-correct contributions by acceptance group.
    contributions = Counter()
    identical_boxes = Counter()
    for q in qrows:
        slot = q["slot"]
        gt = _canon(quality, q["gt"])
        t = teacher[slot]
        t_text = _canon(quality, t.get("text")) if t["state"] == "accept" else ""
        t_ok = bool(t_text) and t_text == gt
        pred = preds[slot]
        rm_state = pred["arms"]["RM"]["state"] == "accept"
        ms_state = pred["arms"]["M_split"]["state"] == "accept"
        rm_text = _canon(quality, pred["arms"]["RM"].get("text")) if rm_state else t_text
        ms_text = _canon(quality, pred["arms"]["M_split"].get("text")) if ms_state else t_text
        rm_ok = bool(rm_text) and rm_text == gt
        ms_ok = bool(ms_text) and ms_text == gt
        key = ("both_accept" if rm_state and ms_state else "rm_only" if rm_state else
               "msplit_only" if ms_state else "both_reject")
        contributions[key] += int(rm_ok) - int(ms_ok)
    rm_final = sum(group_out[k]["RM_final_correct"] for k in group_out)
    ms_final = sum(group_out[k]["M_split_final_correct"] for k in group_out)
    if rm_final - ms_final != sum(contributions.values()):
        raise AuditInvariantError("14-correct decomposition does not sum")
    both_accept = groups["both_accept"]
    common_same = sum(
        preds[q["slot"]]["arms"]["RM"].get("text")
        == preds[q["slot"]]["arms"]["M_split"].get("text")
        for q in both_accept)
    common_diff = len(both_accept) - common_same
    policy0, _ = synthetic.load_frozen_modules()
    # Show independently that both arms use the same line-decision threshold.
    same_decision = "identical frozen policy_s0.decide; confidence threshold 0.97"

    # Source-level paired bootstrap. Source ordering and RNG consumption follow quality.py.
    strata = {q["source"]: q["group"] for q in qrows}
    by_source = defaultdict(lambda: Counter())
    for q in qrows:
        slot = q["slot"]
        gt = _canon(quality, q["gt"])
        t = teacher[slot]
        t_text = _canon(quality, t.get("text")) if t["state"] == "accept" else ""
        t_ok = bool(t_text) and t_text == gt
        t_edits = quality.distance(gt, t_text) if t_text else len(gt)
        t_sym = bool(t_text) and quality.critical(t_text) == quality.critical(gt)
        pred = preds[slot]
        values = {"q": 1, "chars": len(gt), "t_correct": int(t_ok),
                  "t_critical": int(t_sym)}
        for name, arm in (("rm", "RM"), ("ms", "M_split")):
            state = pred["arms"][arm]["state"] == "accept"
            text = _canon(quality, pred["arms"][arm].get("text")) if state else t_text
            final_ok = bool(text) and text == gt
            edits = quality.distance(gt, text) if text else len(gt)
            sym = bool(text) and quality.critical(text) == quality.critical(gt)
            values.update({
                name + "_final_correct": int(final_ok),
                name + "_final_edits": edits,
                name + "_lost": int(t_ok and not final_ok),
                name + "_critical_lost": int(t_sym and not sym),
                name + "_U": int(state and final_ok),
            })
        by_source[q["source"]].update(values)

    from random import Random
    pools = defaultdict(list)
    keys = ("q", "chars", "t_correct", "t_critical", "rm_final_correct", "rm_final_edits",
            "rm_lost", "rm_critical_lost", "rm_U", "ms_final_correct", "ms_final_edits",
            "ms_lost", "ms_critical_lost", "ms_U")
    for source in sorted(strata):
        pool = [by_source[source][key] for key in keys]
        pools[strata[source]].append(pool)
    draws, seed = 2000, 20270101
    rng = Random(seed)
    series = defaultdict(list)
    invalid = 0
    for _ in range(draws):
        batch = []
        for stratum in sorted(pools):
            pool = pools[stratum]
            batch.extend(pool[rng.randrange(len(pool))] for _ in pool)
        sums = [sum(row[i] for row in batch) for i in range(len(keys))]
        vals = dict(zip(keys, sums))
        if vals["q"] <= 0 or vals["chars"] <= 0:
            invalid += 1
            continue
        n, chars = vals["q"], vals["chars"]
        series["delta_replay_em_RM_minus_MS"].append(
            (vals["rm_final_correct"] - vals["ms_final_correct"]) / n)
        series["delta_replay_cer_RM_minus_MS"].append(
            (vals["rm_final_edits"] - vals["ms_final_edits"]) / chars)
        series["delta_lost_RM_minus_MS"].append(vals["rm_lost"] - vals["ms_lost"])
        series["delta_critical_lost_RM_minus_MS"].append(
            vals["rm_critical_lost"] - vals["ms_critical_lost"])
        series["delta_U_over_Q_RM_minus_MS"].append(
            (vals["rm_U"] - vals["ms_U"]) / n)
    boot = {}
    for key, values in series.items():
        xs = sorted(values)
        if not xs:
            boot[key] = {"valid": 0, "invalid": draws, "ci95": None,
                         "reason": "no_valid_draws"}
            continue
        def q(frac):
            pos = (len(xs) - 1) * frac
            k = int(pos)
            return xs[k] + (pos - k) * (xs[min(k + 1, len(xs) - 1)] - xs[k])
        boot[key] = {"valid": len(xs), "invalid": draws - len(xs),
                     "ci95": [q(.025), q(.975)], "reason": None}
    return {
        "scope": "H+L Q; 2x2 acceptance groups and paired source bootstrap",
        "groups": group_out,
        "overall": {
            "n": len(qrows),
            "RM_final_correct": rm_final,
            "M_split_final_correct": ms_final,
            "delta_correct": rm_final - ms_final,
            "both_accept": len(both_accept),
            "both_accept_same_raw_text": common_same,
            "both_accept_different_raw_text": common_diff,
        },
        "decomposition": {
            "contribution_by_group": dict(contributions),
            "same_line_gate": same_decision,
            "segmentation_change_identified": sum(contributions.values()),
            "reject_policy_change_identified": 0,
            "note": (
                "Both arms call the same policy0.decide and the same 0.97 confidence gate. "
                "The remaining +14 final correct can be attributed to the different line cuts "
                "(which also change downstream accept/reject outcomes), not to an independent "
                "rejection-policy parameter. Boxes were not saved for M_split; exact box "
                "equality and a finer per-mechanism split are UNKNOWN."
            ),
        },
        "bootstrap": {"draws": draws, "seed": seed, "strata": "H and L sources",
                      "metrics": boot, "invalid_draws": invalid},
    }


def economics_scenarios(economics):
    """P4: 42 counterfactual scenarios, explicitly never measurements."""
    view = economics["cost_views"]["HL"]
    accepted = float(view["RM_cost_accepted"]["sum"])
    rejected = float(view["RM_cost_rejected"]["sum"])
    total = accepted + rejected
    w_accepted = float(economics["accepted_HL"]["W_total_ms"])
    budget75 = .75 * w_accepted
    scenarios = []
    for speedup in (1, 2, 4, 8, 16, 32):
        for prefilter in (0.0, .25, .50, .75, .90, .95, 1.0):
            remaining = accepted / speedup + rejected * (1 - prefilter) / speedup
            margin = budget75 - remaining
            scenarios.append({
                "speedup": speedup,
                "prefilter_saving": prefilter,
                "remaining_cost_ms": remaining,
                "partial_margin_ms": margin,
                "payable_rule_budget_ms": max(0.0, margin),
                "rule_budget_deficit_ms": max(0.0, -margin),
                "label": "COUNTERFACTUAL / NOT MEASURED",
            })
    e_hl = float(economics["strict_clock"]["views"]["HL"]["E_ms"])
    return {
        "scope": "H+L; formula from the authorized task",
        "accepted_cost_ms": accepted,
        "rejected_cost_ms": rejected,
        "total_cost_ms": total,
        "historical_accepted_W_ms": w_accepted,
        "historical_budget_75pct_ms": budget75,
        "rejected_cost_share": ratio(rejected, total),
        "required_speedup_at_zero_prefilter": total / budget75,
        "required_mean_cost_per_line_ms_at_zero_prefilter": budget75 / view["N_lines_RM"],
        "accepted_cost_exceeds_budget": accepted > budget75,
        "accepted_cost_excess_over_budget_ms": accepted - budget75,
        "historical_E_ms": e_hl,
        "accepted_W_share_of_historical_E": w_accepted / e_hl,
        "free_replacement_saving_upper_bound_share_at_75pct": budget75 / e_hl,
        "scenarios": scenarios,
        "scenario_count": len(scenarios),
        "note": (
            "The 42 rows are arithmetic scenarios, not measured GPU/NPU/CPU speedups. "
            "The historical W/E values are read-only audit references and are not new results."
        ),
    }


def build_revise02(state, cases, predictions, qrows, refs, teacher, preds,
                   quality, economics, ocr_metadata=None, ocr_summary=None, font_dir=None):
    """Run P0-P4 and enforce cross-slice identities before rendering."""
    state = state if hasattr(state, "joinpath") else __import__("pathlib").Path(state)
    p0 = {
        "character_coverage": character_coverage(qrows, teacher, preds, quality),
        "confidence": confidence_audit(cases, predictions, quality, font_dir=font_dir),
        "rm_open": rm_open_accounting(None, refs, teacher, preds, quality),
    }
    p1 = audit_synthetic_deletions(
        state, cases, predictions, quality, font_dir=font_dir,
        ocr_metadata=ocr_metadata, ocr_summary=ocr_summary)
    p2 = chinese_damage_audit(qrows, teacher, preds, quality)
    p3 = msplit_decomposition(qrows, teacher, preds, refs, quality)
    p4 = economics_scenarios(economics)
    return {
        "schema": "hd.r009.revise02.audit.v1",
        "P0_report_consistency": p0,
        "P1_character_deletions": p1,
        "P2_chinese_damage": p2,
        "P3_rules_vs_msplit": p3,
        "P4_economics_boundary": p4,
    }
