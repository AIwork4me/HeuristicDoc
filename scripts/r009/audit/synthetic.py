"""Offline audit of the R009 synthetic corpus, recognition crops and assembly."""
from __future__ import annotations

from collections import Counter, defaultdict
import math
from pathlib import Path
import sys

from .validators import require, ratio


BUCKETS_CONF = [
    (0.00, 0.50, "[0,0.50)"),
    (0.50, 0.70, "[0.50,0.70)"),
    (0.70, 0.80, "[0.70,0.80)"),
    (0.80, 0.90, "[0.80,0.90)"),
    (0.90, 0.95, "[0.90,0.95)"),
    (0.95, 0.97, "[0.95,0.97)"),
    (0.97, 0.99, "[0.97,0.99)"),
    (0.99, 1.0000001, "[0.99,1.00]"),
]
TEXT_BUCKETS = [(1, 10, "1-10"), (11, 20, "11-20"), (21, 40, "21-40"),
                (41, 80, "41-80"), (81, 160, "81-160"), (161, 10**9, ">160")]
MINIMAL = [
    (["工业", "设备"], "工业\n设备"),
    (["AMD", "ROCm"], "AMD\nROCm"),
    (["A1", "23"], "A123"),
    (["工业", "设备"], "工业设备"),
    (["AMD", "ROCm"], "AMD ROCm"),
]


def load_frozen_modules():
    """Load only the frozen policy and offline judge, never an OCR entry point."""
    root = Path(__file__).resolve().parents[3]
    support = root / "task" / "R009" / "support"
    if str(support) not in sys.path:
        sys.path.insert(0, str(support))
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    import quality  # noqa: PLC0415  frozen standard-library judge
    from scripts.r009 import policy_s0  # noqa: PLC0415  frozen pure policy
    return policy_s0, quality


def canonical_or_empty(text, quality):
    try:
        return quality.canonical(text), True
    except (ValueError, TypeError):
        return "", False


def script_kind(text):
    cjk = any("\u3400" <= ch <= "\u9fff" or "\uf900" <= ch <= "\ufaff" for ch in text)
    latin = any(ch.isascii() and ch.isalpha() for ch in text)
    if cjk and latin:
        return "mixed"
    if cjk:
        return "zh"
    return "en"


def line_script_kind(text):
    cjk = any("\u3400" <= ch <= "\u9fff" or "\uf900" <= ch <= "\ufaff" for ch in text)
    return "zh" if cjk else "en"


def ideal(lines, gt, policy0, quality):
    boxes = tuple((0, i * 20, 100, (i + 1) * 20) for i in range(len(lines)))
    plan = policy0.Plan(boxes, "propose")
    out, reason = policy0.decide(plan, [(line, 1.0) for line in lines])
    out_text = out or ""
    joined = policy0.join_lines(lines)
    return {
        "join_exact": canonical_or_empty(joined, quality)[1]
        and quality.canonical(joined) == quality.canonical(gt),
        "decision": reason,
        "final_exact": bool(out) and quality.canonical(out) == quality.canonical(gt),
        "critical_exact": bool(out) and quality.critical(quality.canonical(out))
        == quality.critical(quality.canonical(gt)),
        "gt_has_newline": "\n" in gt,
        "joined": joined,
        "output": out_text,
    }


def minimal_counterexamples(policy0, quality):
    rows = []
    for lines, gt in MINIMAL:
        r = ideal(lines, gt, policy0, quality)
        r.update({"lines": lines, "gt": gt, "joined": policy0.join_lines(lines)})
        rows.append(r)
    return rows


def oracle_audit(cases, policy0, quality):
    rows = []
    for c in cases:
        if c["negative"]:
            continue
        r = ideal(c["lines"], c["text"], policy0, quality)
        cgt = quality.canonical(c["text"])
        cout = quality.canonical(r["output"])
        edits = quality.distance(cgt, cout)
        rows.append({
            "split": c["split"], "line_count": c["line_count"],
            "language": script_kind("\n".join(c["lines"])),
            "family": c["family"],
            "em": int(r["output"] == c["text"]),
            "edits": edits, "chars": len(cgt),
            "rejected": int(r["decision"] != "accept"),
            "critical_changed": int(quality.critical(cout) != quality.critical(cgt)),
            "gt_has_newline": int("\n" in c["text"]),
            "newline_deleted_equal": int(r["output"] == c["text"].replace("\n", "")),
            "newline_space_equal": int(r["output"] == c["text"].replace("\n", " ")),
            "whitespace_deleted_equal": int(
                r["output"].replace(" ", "").replace("\t", "")
                == c["text"].replace("\n", "").replace(" ", "").replace("\t", "")),
        })
    n = len(rows)
    chars = sum(r["chars"] for r in rows)

    def agg(sub):
        ch = sum(r["chars"] for r in sub)
        return {
            "n": len(sub), "em": sum(r["em"] for r in sub),
            "cer": ratio(sum(r["edits"] for r in sub), ch),
            "edits": sum(r["edits"] for r in sub), "chars": ch,
            "rejected": sum(r["rejected"] for r in sub),
            "critical_changed": sum(r["critical_changed"] for r in sub),
            "gt_has_newline": sum(r["gt_has_newline"] for r in sub),
            "newline_deleted_equal": sum(r["newline_deleted_equal"] for r in sub),
            "newline_space_equal": sum(r["newline_space_equal"] for r in sub),
            "whitespace_deleted_equal": sum(r["whitespace_deleted_equal"] for r in sub),
        }

    buckets = defaultdict(list)
    for r in rows:
        buckets[(r["split"], "all", "all")].append(r)
        buckets[(r["split"], r["line_count"], "all")].append(r)
        buckets[("all", r["line_count"], "all")].append(r)
        buckets[(r["split"], r["line_count"], r["language"])].append(r)
        buckets[("all", "all", r["language"])].append(r)
    return {
        "n": n, "chars": chars, "em": sum(r["em"] for r in rows),
        "edits": sum(r["edits"] for r in rows),
        "cer": ratio(sum(r["edits"] for r in rows), chars),
        "rejected": sum(r["rejected"] for r in rows),
        "critical_changed": sum(r["critical_changed"] for r in rows),
        "gt_has_newline": sum(r["gt_has_newline"] for r in rows),
        "newline_only_failure": sum(r["newline_deleted_equal"] for r in rows),
        "newline_to_space": sum(r["newline_space_equal"] for r in rows),
        "after_whitespace_removal_equal": sum(r["whitespace_deleted_equal"] for r in rows),
        "line_scripts": dict(Counter(line_script_kind(line) for c in cases
                                     if not c["negative"] for line in c["lines"])),
        "buckets": [
            {"split": k[0], "lines": k[1], "language": k[2], **agg(v)}
            for k, v in sorted(buckets.items(), key=lambda x: str(x[0]))
        ],
    }


def _font_objects(font_dir=None):
    try:
        from PIL import ImageFont
    except Exception:
        return None, {}
    root = Path(font_dir) if font_dir else Path(r"C:\Windows\Fonts")
    files = {"Arial": "arial.ttf", "TimesNewRoman": "times.ttf",
             "MicrosoftYaHei": "msyh.ttc"}
    fonts = {}
    for family, name in files.items():
        path = root / name
        if not path.is_file():
            return None, {}
        fonts[family] = ImageFont.truetype(str(path), 30)
    return fonts, {}


def _notdef(font):
    m = font.getmask("\U0010ffff")
    return (m.size, bytes(m))


def missing_glyphs(font, text, cache=None):
    cache = cache if cache is not None else {}
    ref = _notdef(font)
    missing = []
    for ch in text:
        if ch.isspace():
            continue
        key = (id(font), ch)
        if key not in cache:
            m = font.getmask(ch)
            cache[key] = (m.size, bytes(m)) == ref
        if cache[key]:
            missing.append(ch)
    return missing


def glyph_audit(cases, accepted_indices, font_dir=None):
    fonts, _ = _font_objects(font_dir)
    if not fonts:
        return {"available": False, "reason": "PIL or the pinned Windows fonts unavailable"}
    cache = {}
    by_family = defaultdict(Counter)
    pos_total = pos_tofu = pos_lines = tofu_lines = 0
    accepted_total = accepted_tofu = 0
    accepted_by_family = Counter()
    for c in cases:
        if c["negative"]:
            continue
        font = fonts[c["family"]]
        per = [missing_glyphs(font, line["text"], cache) for line in c["gt_lines"]]
        any_tofu = any(per)
        pos_total += 1
        pos_tofu += int(any_tofu)
        pos_lines += len(per)
        tofu_lines += sum(bool(x) for x in per)
        by_family[c["family"]]["positive_cases"] += 1
        by_family[c["family"]]["tofu_cases"] += int(any_tofu)
        by_family[c["family"]]["lines"] += len(per)
        by_family[c["family"]]["tofu_lines"] += sum(bool(x) for x in per)
        if c["index"] in accepted_indices:
            accepted_total += 1
            accepted_tofu += int(any_tofu)
            accepted_by_family[c["family"]] += 1
    return {
        "available": True, "positive_cases": pos_total, "positive_tofu_cases": pos_tofu,
        "positive_lines": pos_lines, "positive_tofu_lines": tofu_lines,
        "accepted_cases": accepted_total, "accepted_tofu_cases": accepted_tofu,
        "accepted_by_family": dict(accepted_by_family),
        "by_family": {k: dict(v) for k, v in sorted(by_family.items())},
        "criterion": "Pillow glyph mask byte-identical to the font notdef mask",
    }


def _contained(plan_box, gt_box):
    x0, y0, x1, y1 = plan_box
    gx0, gy0, gx1, gy1 = gt_box
    return x0 <= gx0 and y0 <= gy0 and x1 >= gx1 and y1 >= gy1


def _vertical_iou(plan_box, gt_box):
    y0, y1 = plan_box[1], plan_box[3]
    gy0, gy1 = gt_box[1], gt_box[3]
    inter = max(0, min(y1, gy1) - max(y0, gy0))
    union = max(y1, gy1) - min(y0, gy0)
    return inter / union if union else 0.0


def _geom_for(row, case):
    boxes = [tuple(b) for b in row.get("plan", {}).get("boxes") or []]
    gt = case["gt_lines"]
    out = {
        "plan_boxes": len(boxes), "expected_lines": len(gt),
        "count_equal": len(boxes) == len(gt),
        "all_contained": False, "cut_boundaries": 0, "missed_lines": 0,
        "duplicate_mappings": 0, "iou_ge_08_lines": 0,
        "iou": [], "aspects": [], "gaps": [],
    }
    for (x0, y0, x1, y1) in boxes:
        out["aspects"].append((x1 - x0) / (y1 - y0) if y1 > y0 else None)
    for left, right in zip(gt, gt[1:]):
        out["gaps"].append(right["box"][1] - left["box"][3])
    if not boxes:
        out["missed_lines"] = len(gt)
        return out
    if len(boxes) == len(gt):
        for p, g in zip(boxes, gt):
            out["iou"].append(_vertical_iou(p, g["box"]))
        out["all_contained"] = all(_contained(p, g["box"]) for p, g in zip(boxes, gt))
        out["iou_ge_08_lines"] = sum(i >= 0.8 for i in out["iou"])
    cuts = [b[3] for b in boxes[:-1]]
    for g in gt:
        gy0, gy1 = g["box"][1], g["box"][3]
        out["cut_boundaries"] += sum(gy0 < t < gy1 for t in cuts)
        hits = sum(_contained(b, g["box"]) for b in boxes)
        out["missed_lines"] += int(hits == 0)
        out["duplicate_mappings"] += int(hits > 1)
    return out


def segmentation_audit(cases, predictions):
    by_index = {c["index"]: c for c in cases}
    pos = [r for r in predictions if r.get("entered_c5") and not r["negative"]]
    neg = [r for r in predictions if r.get("entered_c5") and r["negative"]]
    positive_geom = []
    risk = Counter()
    by_lines = defaultdict(Counter)
    for r in pos:
        c = by_index[r["index"]]
        g = _geom_for(r, c)
        g["risk"] = (r.get("plan") or {}).get("risk")
        g["line_count"] = c["line_count"]
        g["split"] = c["split"]
        risk[g["risk"]] += 1
        by_lines[c["line_count"]]["cases"] += 1
        by_lines[c["line_count"]]["proposed"] += int(g["plan_boxes"] > 0)
        by_lines[c["line_count"]]["count_equal"] += int(g["count_equal"])
        by_lines[c["line_count"]]["all_contained"] += int(g["all_contained"])
        positive_geom.append(g)
    planned = [g for g in positive_geom if g["plan_boxes"]]
    expected_planned_lines = sum(g["expected_lines"] for g in planned)
    aspects = sorted(x for g in planned for x in g["aspects"] if x is not None)
    gaps = sorted(x for g in positive_geom for x in g["gaps"])

    neg_rows = []
    for kind in ("two_columns", "table_3col", "sub_sup_formula",
                 "touching", "truncated", "rotated"):
        sub = [r for r in predictions if r["kind"] == kind]
        c5 = [r for r in sub if r.get("entered_c5")]
        kinds_risk = Counter((r.get("plan") or {}).get("risk") for r in c5)
        neg_rows.append({
            "kind": kind, "cases": len(sub),
            "screen_C5": len(c5), "screen_C1": sum(r.get("screen", {}).get("code") == "C1" for r in sub),
            "plan_proposed": sum(bool((r.get("plan") or {}).get("boxes")) for r in c5),
            "plan_risk": {str(k): v for k, v in kinds_risk.items()},
            "s0_accept": sum(r.get("s0", {}).get("state") == "accept" for r in c5),
            "s1_accept": sum(r.get("v1", {}).get("state") == "accept" for r in c5),
            "s2_accept": sum(r.get("v2", {}).get("state") == "accept" for r in c5),
            "open_accept": sum(r.get("open", {}).get("state") == "accept" for r in c5),
        })
    neg_acc = [r for r in neg if r.get("v2", {}).get("state") == "accept"]
    return {
        "positive_c5": len(pos), "positive_proposed": len(planned),
        "positive_risk": {str(k): v for k, v in risk.items()},
        "positive_by_line_count": {str(k): dict(v) for k, v in sorted(by_lines.items())},
        "count_equal": sum(g["count_equal"] for g in positive_geom),
        "all_contained": sum(g["all_contained"] for g in positive_geom),
        "cut_boundaries": sum(g["cut_boundaries"] for g in positive_geom),
        "missed_lines": sum(g["missed_lines"] for g in positive_geom),
        "duplicate_mappings": sum(g["duplicate_mappings"] for g in positive_geom),
        "iou_ge_08_lines": sum(g["iou_ge_08_lines"] for g in positive_geom),
        "planned_expected_lines": expected_planned_lines,
        "raw_iou_positive_planned_all_lines": ratio(sum(g["iou_ge_08_lines"] for g in planned),
                                                    expected_planned_lines),
        "gt_line_gap_px": {"min": gaps[0] if gaps else None,
                           "median": gaps[len(gaps) // 2] if gaps else None,
                           "count_lt_2": sum(x < 2 for x in gaps), "n": len(gaps)},
        "planned_crop_aspect_w_over_h": {
            "min": aspects[0] if aspects else None,
            "median": aspects[len(aspects) // 2] if aspects else None,
            "p95": aspects[max(0, math.ceil(.95 * len(aspects)) - 1)] if aspects else None,
            "max": aspects[-1] if aspects else None,
            "count_gt_32": sum(x > 32 for x in aspects), "n": len(aspects),
        },
        "negative_by_kind": neg_rows,
        "negative_c5": len(neg), "negative_s2_accept": len(neg_acc),
        "negative_s2_accept_kinds": dict(Counter(r["kind"] for r in neg_acc)),
        "screen": dict(Counter(r.get("screen", {}).get("code") for r in predictions)),
        "s0_positive_accept": sum(r.get("s0", {}).get("state") == "accept" for r in pos),
        "s1_positive_accept": sum(r.get("v1", {}).get("state") == "accept" for r in pos),
        "s2_positive_accept": sum(r.get("v2", {}).get("state") == "accept" for r in pos),
        "m_positive_accept": sum(r.get("M", {}).get("state") == "accept" for r in pos),
        "m_positive_correct": sum(
            r.get("M", {}).get("state") == "accept"
            and r.get("M", {}).get("text") == by_index[r["index"]]["text"] for r in pos),
        "msplit_quality": "NOT_RUN",
        "msplit_reason": "synthetic_eval.py never calls equal_slices or the M-split arm",
    }


def equal_slices(pixels, w, h):
    """Exact pure-pixel geometry from predict.equal_slices, without importing the model runner."""
    lo, hi = min(pixels), max(pixels)
    if hi - lo < 48:
        return None
    mid = (lo + hi) // 2
    mask = pixels.translate(bytes([1]) * (mid + 1) + bytes(255 - mid))
    row = [mask.count(1, y * w, (y + 1) * w) for y in range(h)]
    gaps = []
    active = [y for y, value in enumerate(row) if value >= max(2, (w + 499) // 500)]
    for y in active:
        if not gaps or y > gaps[-1][1] + 2:
            gaps.append([y, y + 1])
        else:
            gaps[-1][1] = y + 1
    count = len(gaps)
    if count not in (2, 3, 4):
        return None
    return [(0, round(i * h / count), w, round((i + 1) * h / count)) for i in range(count)]


def msplit_geometry(cases, predictions, images_dir):
    """Geometry only: no synthetic M-split recognition output exists in the seal."""
    try:
        from PIL import Image
        import numpy as np
    except Exception:
        return {"available": False, "reason": "Pillow/numpy unavailable"}
    images_dir = Path(images_dir)
    cby = {c["index"]: c for c in cases}
    out = {"available": True, "positive_c5": 0, "proposed": 0, "boxes_equal_lines": 0,
           "all_contained": 0, "cut_boundaries": 0, "recognition": "NOT_RUN"}
    for r in predictions:
        if not r.get("entered_c5") or r["negative"]:
            continue
        c = cby[r["index"]]
        path = images_dir / c["image"]
        if not path.is_file():
            continue
        with Image.open(path) as im:
            rgb = im.convert("RGB")
            w, h = rgb.size
            arr = np.asarray(rgb, dtype=np.uint16)
            gray = ((77 * arr[..., 0] + 150 * arr[..., 1] + 29 * arr[..., 2] + 128) >> 8).astype(np.uint8)
            pixels = gray.tobytes()
        boxes = equal_slices(pixels, w, h)
        out["positive_c5"] += 1
        if not boxes:
            continue
        out["proposed"] += 1
        out["boxes_equal_lines"] += int(len(boxes) == len(c["gt_lines"]))
        if len(boxes) == len(c["gt_lines"]):
            out["all_contained"] += int(all(_contained(p, g["box"]) for p, g in zip(boxes, c["gt_lines"])))
        cuts = [b[3] for b in boxes[:-1]]
        out["cut_boundaries"] += sum(
            g["box"][1] < t < g["box"][3] for g in c["gt_lines"] for t in cuts)
    return out


def _align(a, b):
    la, lb = len(a), len(b)
    dp = [[0] * (lb + 1) for _ in range(la + 1)]
    for i in range(la + 1):
        dp[i][0] = i
    for j in range(lb + 1):
        dp[0][j] = j
    for i in range(1, la + 1):
        for j in range(1, lb + 1):
            dp[i][j] = min(dp[i - 1][j] + 1, dp[i][j - 1] + 1,
                           dp[i - 1][j - 1] + (a[i - 1] != b[j - 1]))
    ops = []
    i, j = la, lb
    while i or j:
        if i and j and dp[i][j] == dp[i - 1][j - 1] + (a[i - 1] != b[j - 1]):
            ops.append(("M" if a[i - 1] == b[j - 1] else "S", a[i - 1], b[j - 1]))
            i -= 1
            j -= 1
        elif i and dp[i][j] == dp[i - 1][j] + 1:
            ops.append(("D", a[i - 1], None))
            i -= 1
        else:
            ops.append(("I", None, b[j - 1]))
            j -= 1
    return list(reversed(ops))


def char_class(ch):
    if ch.isdigit():
        return "digit"
    if ch.isascii() and ch.isalpha():
        return "latin"
    if ch.isspace():
        return "space"
    cp = ord(ch)
    if 0x3400 <= cp <= 0x9fff or 0xf900 <= cp <= 0xfaff:
        return "cjk"
    return "symbol"


def _add_line_sample(bucket, gt, out, em, edits):
    bucket["n"] += 1
    bucket["em"] += int(em)
    bucket["edits"] += edits
    bucket["chars"] += len(gt)
    bucket["errors"] += int(not em)


def recognition_audit(cases, predictions, font_dir=None):
    policy0, quality = load_frozen_modules()
    fonts, _ = _font_objects(font_dir)
    cache = {}
    cby = {c["index"]: c for c in cases}
    buckets = {label: {"n": 0, "em": 0, "edits": 0, "chars": 0, "errors": 0}
               for _, _, label in BUCKETS_CONF}
    width_buckets = defaultdict(lambda: {"n": 0, "em": 0, "edits": 0, "chars": 0, "errors": 0})
    length_buckets = defaultdict(lambda: {"n": 0, "em": 0, "edits": 0, "chars": 0, "errors": 0})
    classes = defaultdict(Counter)
    summary = Counter()
    all_buckets = {label: {"n": 0, "em": 0, "edits": 0, "chars": 0, "errors": 0}
                   for _, _, label in BUCKETS_CONF}
    confs = []
    all_confs = []
    for r in predictions:
        if not r.get("entered_c5") or r["negative"]:
            continue
        c = cby[r["index"]]
        boxes = r.get("plan", {}).get("boxes") or []
        gt = c["gt_lines"]
        summary["positive_c5"] += 1
        if not boxes or len(boxes) != len(gt):
            summary["excluded_segmentation"] += 1
            continue
        if not all(_contained(tuple(p), tuple(g["box"])) for p, g in zip(boxes, gt)):
            summary["excluded_segmentation"] += 1
            continue
        summary["segmentation_valid"] += 1
        for j, (g, d, box) in enumerate(zip(gt, r["decoded"], boxes)):
            summary["lines_total"] += 1
            tofu = bool(missing_glyphs(fonts[c["family"]], g["text"], cache)) if fonts else True
            if tofu:
                summary["lines_tofu"] += 1
            gtc, gt_ok = canonical_or_empty(g["text"], quality)
            out, out_ok = canonical_or_empty(d.get("text"), quality)
            em = out_ok and gtc == out
            edits = quality.distance(gtc, out)
            conf = d.get("confidence")
            if tofu or not fonts:
                if conf is not None:
                    for lo, hi, label in BUCKETS_CONF:
                        if lo <= conf < hi:
                            _add_line_sample(all_buckets[label], gtc, out, em, edits)
                            break
                all_confs.append(conf)
                continue
            summary["lines_reliable"] += 1
            summary["invalid_line_output"] += int(not out_ok)
            summary["line_em"] += int(em)
            summary["line_edits"] += edits
            summary["line_chars"] += len(gtc)
            confs.append(conf)
            crop_w, crop_h = box[2] - box[0], box[3] - box[1]
            width_used = max(320, math.ceil(48 * crop_w / crop_h)) if crop_h else 320
            wlabel = ("<320" if width_used <= 320 else "320-639" if width_used < 640
                      else "640-1023" if width_used < 1024 else "1024-1535"
                      if width_used < 1536 else ">=1536")
            tlabel = next(label for lo, hi, label in TEXT_BUCKETS if lo <= len(gtc) <= hi)
            _add_line_sample(width_buckets[wlabel], gtc, out, em, edits)
            _add_line_sample(length_buckets[tlabel], gtc, out, em, edits)
            for lo, hi, label in BUCKETS_CONF:
                if lo <= conf < hi:
                    _add_line_sample(buckets[label], gtc, out, em, edits)
                    break
            for tag, a, b in _align(gtc, out):
                cls = char_class(a) if a is not None else char_class(b)
                if tag == "D":
                    classes[cls]["deletions"] += 1
                elif tag == "I":
                    classes[cls]["insertions"] += 1
                elif tag == "S":
                    classes[cls]["substitutions"] += 1
            # Ref character counts are independent of the alignment path.
            for ch in gtc:
                classes[char_class(ch)]["ref_chars"] += 1
    for cls, counter in classes.items():
        n = counter.get("ref_chars", 0)
        counter["error_rate"] = ratio(counter.get("substitutions", 0) + counter.get("deletions", 0), n)
    return {
        "summary": dict(summary), "confidence_buckets": buckets,
        "all_lines_confidence_buckets": all_buckets,
        "width_buckets": dict(width_buckets), "length_buckets": dict(length_buckets),
        "char_classes": {k: dict(v) for k, v in classes.items()},
        "line_em": summary["line_em"], "line_cer": ratio(summary["line_edits"], summary["line_chars"]),
        "mean_confidence_reliable": sum(x for x in confs if x is not None) / len(confs) if confs else None,
        "mean_confidence_all": sum(x for x in all_confs if x is not None) / len(all_confs) if all_confs else None,
        "high_confidence_reliable": {
            "threshold_0_97": {"n": sum((c or 0) >= .97 for c in confs)},
            "threshold_0_99": {"n": sum((c or 0) >= .99 for c in confs)},
        },
        "caveat": "line-level denominator is 434 readable (non-tofu) lines in the 230 segmentation-valid positive cases",
    }


def _boundary_rule(lines):
    emitted = []
    for left, right in zip(lines, lines[1:]):
        a, b = left[-1:], right[:1]
        sep = " " if a and b and a.isascii() and b.isascii() and a.isalnum() and b.isalnum() else ""
        emitted.append(sep)
    return emitted


def assembly_audit(cases, predictions, font_dir=None):
    policy0, quality = load_frozen_modules()
    cby = {c["index"]: c for c in cases}
    fonts, _ = _font_objects(font_dir)
    cache = {}
    result = Counter()
    by_policy = {p: Counter() for p in ("s0", "v1", "v2", "open")}
    boundary = Counter()
    diag = defaultdict(Counter)
    for r in predictions:
        c = cby[r["index"]]
        pboxes = r.get("plan", {}).get("boxes") or []
        dec = r.get("decoded", [])
        if c["negative"]:
            for p in by_policy:
                acc = r.get(p, {}).get("state") == "accept"
                if acc:
                    by_policy[p]["negative_accept"] += 1
            continue
        if not pboxes:
            continue
        result["planned_positives"] += 1
        texts = [d.get("text") or "" for d in dec]
        candidate = policy0.join_lines(texts) if dec and all(t.strip() for t in texts) else None
        all_lines_exact = len(dec) == len(c["gt_lines"]) and all(
            d.get("text") == g["text"] for d, g in zip(dec, c["gt_lines"]))
        candidate_exact = candidate is not None and candidate == c["text"]
        result["all_lines_exact"] += int(all_lines_exact)
        result["all_lines_exact_region_wrong"] += int(all_lines_exact and not candidate_exact)
        result["candidate_no_newline"] += int(candidate is not None and "\n" not in candidate)
        result["gt_has_newline"] += int("\n" in c["text"])
        result["order_swapped"] += int(
            sorted(d.get("text") or "" for d in dec) == sorted(g["text"] for g in c["gt_lines"])
            and any((d.get("text") or "") != g["text"] for d, g in zip(dec, c["gt_lines"])))
        seps = _boundary_rule(texts) if candidate is not None else []
        boundary["separators"] += len(seps)
        boundary["space_separators"] += sum(s == " " for s in seps)
        for left, right in zip([d.get("text") or "" for d in dec], [d.get("text") or "" for d in dec][1:]):
            if left and right:
                a, b = left[-1], right[0]
                if (ord(a) < 128) != (ord(b) < 128):
                    boundary["mixed_ascii_boundaries"] += 1
                if left.endswith(("-", "\u00ad")):
                    boundary["hyphen_boundaries"] += 1
        for p in by_policy:
            acc = r.get(p, {}).get("state") == "accept"
            by_policy[p]["accept"] += int(acc)
            by_policy[p]["accept_wrong"] += int(acc and not candidate_exact)
            by_policy[p]["accept_correct"] += int(acc and candidate_exact)
            by_policy[p]["reject_candidate_correct"] += int(
                (r.get(p, {}).get("state") != "accept") and candidate_exact)
        # diagnostic metrics only on the accepted S2 arm (88 positive accepts)
        if r.get("v2", {}).get("state") == "accept" and candidate is not None:
            diag["n"]["n"] += 1
            for label, fn in (
                ("strict", lambda x: x),
                ("ignore_newline", lambda x: x.replace("\n", "")),
                ("ignore_space", lambda x: x.replace(" ", "")),
                ("normalize_whitespace", lambda x: "".join(x.split())),
            ):
                diag[label]["n"] += 1
                ok = fn(candidate) == fn(c["text"])
                diag[label]["correct"] += int(ok)
            out = quality.canonical(candidate) if candidate.strip() else ""
            gt = quality.canonical(c["text"])
            diag["critical_agreement"]["n"] += 1
            diag["critical_agreement"]["correct"] += int(bool(out) and quality.critical(out) == quality.critical(gt))
            if candidate != c["text"]:
                diag["strict"]["wrong"] += 1
    return {
        "counts": dict(result), "by_policy": {k: dict(v) for k, v in by_policy.items()},
        "boundary": dict(boundary),
        "accepted_s2_diagnostics": {k: dict(v) for k, v in diag.items()},
        "note": "all synthetic positives contain newline GT; line-level recognition is reported separately",
    }


def accepted88_attribution(cases, predictions, font_dir=None):
    """Mutually exclusive earliest failure and overlapping-factor attribution."""
    policy0, _ = load_frozen_modules()
    fonts, _ = _font_objects(font_dir)
    cache = {}
    cby = {c["index"]: c for c in cases}
    categories = ["A", "B", "C", "D", "E", "F", "G", "H", "I", "J"]
    primary = {key: 0 for key in categories}
    overlap = {key: 0 for key in categories}
    detail = []
    for r in predictions:
        if (not r.get("entered_c5") or r.get("negative")
                or r.get("v2", {}).get("state") != "accept"):
            continue
        c = cby[r["index"]]
        g = _geom_for(r, c)
        boxes = [tuple(b) for b in r.get("plan", {}).get("boxes") or []]
        dec = r.get("decoded", [])
        texts = [d.get("text") or "" for d in dec]
        candidate = policy0.join_lines(texts) if dec and all(t.strip() for t in texts) else None
        tofu = bool(fonts and any(missing_glyphs(fonts[c["family"]], line["text"], cache)
                                  for line in c["gt_lines"]))
        seg_ok = (g["count_equal"] and g["all_contained"] and g["cut_boundaries"] == 0)
        lines_exact = len(dec) == len(c["gt_lines"]) and all(
            d.get("text") == gt["text"] for d, gt in zip(dec, c["gt_lines"]))
        candidate_exact = candidate is not None and candidate == c["text"]
        loss_newline = "\n" in c["text"] and (candidate is None or "\n" not in candidate)
        policy_factor = r.get("s0", {}).get("state") != "accept" and not candidate_exact
        if tofu:
            first = "A"
        elif not seg_ok:
            first = "C"
        elif not lines_exact:
            first = "E"
        elif not candidate_exact:
            first = "G"
        else:
            first = None
        if first in primary:
            primary[first] += 1
        factors = {
            "A": tofu, "B": r.get("screen", {}).get("code") != "C5", "C": not seg_ok,
            "D": False, "E": (not tofu) and (not lines_exact), "F": False,
            "G": loss_newline, "H": policy_factor,
        }
        for key, value in factors.items():
            overlap[key] += int(bool(value))
        if sum(bool(v) for v in factors.values()) >= 2:
            overlap["I"] += 1
        if first is None and not candidate_exact:
            overlap["J"] += 1
        detail.append({
            "first": first, "tofu": tofu, "seg_ok": seg_ok,
            "lines_exact": lines_exact, "candidate_exact": candidate_exact,
            "newline_lost": loss_newline, "s0_rejected": policy_factor,
        })
    require(len(detail) == 88, "expected exactly 88 accepted synthetic positives")
    require(sum(primary.values()) == len(detail), "88 attribution must be exhaustive")
    return {"n": len(detail), "primary": primary, "overlap": overlap,
            "detail": detail}


def build(cases, predictions, trim_predictions=None, images_dir=None, font_dir=None,
          acceptance_report=None):
    policy0, quality = load_frozen_modules()
    accepted_s2 = {r["index"] for r in predictions
                   if r.get("entered_c5") and not r["negative"]
                   and r.get("v2", {}).get("state") == "accept"}
    out = {
        "minimal_counterexamples": minimal_counterexamples(policy0, quality),
        "oracle_recognition": oracle_audit(cases, policy0, quality),
        "glyph_audit": glyph_audit(cases, accepted_s2, font_dir),
        "segmentation": segmentation_audit(cases, predictions),
        "recognition": recognition_audit(cases, predictions, font_dir),
        "assembly": assembly_audit(cases, predictions, font_dir),
        "accepted88_attribution": accepted88_attribution(cases, predictions, font_dir),
        "s2_accept_distribution": {
            "by_split": dict(Counter(r["split"] for r in predictions
                                     if r.get("entered_c5") and not r["negative"]
                                     and r.get("v2", {}).get("state") == "accept")),
            "by_split_line_count": {f"{k[0]}|{k[1]}": v for k, v in sorted(Counter(
                (r["split"], {c["index"]: c for c in cases}[r["index"]]["line_count"])
                for r in predictions if r.get("entered_c5") and not r["negative"]
                and r.get("v2", {}).get("state") == "accept").items())},
            "by_family": dict(Counter({c["index"]: c for c in cases}[r["index"]]["family"]
                                      for r in predictions if r.get("entered_c5")
                                      and not r["negative"] and r.get("v2", {}).get("state") == "accept")),
            "negative_accept": dict(Counter(r["kind"] for r in predictions
                                            if r.get("entered_c5") and r["negative"]
                                            and r.get("v2", {}).get("state") == "accept")),
        },
    }
    if trim_predictions is not None:
        out["white_trim"] = {
            "positive_s0_accept": sum(r.get("s0", {}).get("state") == "accept"
                                      and not r.get("negative") for r in trim_predictions),
            "positive_s2_accept": sum(r.get("v2", {}).get("state") == "accept"
                                      and not r.get("negative") for r in trim_predictions),
            "negative_s0_accept": sum(r.get("s0", {}).get("state") == "accept"
                                      and r["negative"] for r in trim_predictions),
            "negative_s2_accept": sum(r.get("v2", {}).get("state") == "accept"
                                      and r["negative"] for r in trim_predictions),
            "negative_s0_kinds": dict(Counter(r["kind"] for r in trim_predictions
                                              if r.get("negative") and r.get("s0", {}).get("state") == "accept")),
            "model_inputs": 1118,
        }
    if images_dir is not None:
        out["msplit_geometry"] = msplit_geometry(cases, predictions, images_dir)
    if acceptance_report is not None:
        out["sealed_synthetic_eval"] = acceptance_report
    return out
