"""Deterministic synthetic controls for R008 B4. No real crops or models."""
from __future__ import annotations

from io import BytesIO
import sys

import numpy as np
from PIL import Image

from .pixels import decode_png_rgb, reference_gray, rgb_to_gray, route_rgb, SUPPORT

if str(SUPPORT) not in sys.path:
    sys.path.insert(0, str(SUPPORT))
from opportunity import credit  # noqa: E402  frozen task tool


def make_stripe(*, n=1, w=60, h=40, label="body", scheduled=True, gray=None):
    arr = np.full((h, w, 3), 250, dtype=np.uint8)
    for y in range(h):
        for x in range(w):
            ink = (y // 9 < n and 2 <= y % 9 <= 5 and 3 < x < w - 4 and x % 4 != 0)
            value = 20 if ink else 250
            if gray is not None:
                value = gray
            arr[y, x, :] = value
    return {"label": label, "scheduled": scheduled, "rgb": arr.tobytes(), "w": w, "h": h}


def _run(name, function, expect):
    try:
        got = function()
        ok = got == expect
        return {"name": name, "passed": bool(ok), "expected": expect, "actual": got}
    except Exception as exc:
        return {"name": name, "passed": False, "expected": expect,
                "error": type(exc).__name__ + ": " + str(exc)[:160]}


def run_controls():
    receipts = []
    # Positive controls for all six frozen buckets.
    cases = [
        ("C1", make_stripe(n=1, w=60, h=40, label="body")),
        ("C2", make_stripe(n=1, w=340, h=40, label="body")),
        ("C3", make_stripe(n=1, w=60, h=40, label="caption")),
        ("C4", make_stripe(n=1, w=60, h=40, label="folio")),
        ("C5", make_stripe(n=3, w=60, h=40, label="body")),
        ("C6", make_stripe(n=1, w=60, h=40, label="display_math")),
    ]
    for expected, item in cases:
        receipts.append(_run("positive_" + expected,
                             lambda item=item: route_rgb(**item).code, expected))
    receipts.append(_run("negative_zero_ink",
                         lambda: route_rgb(**make_stripe(gray=250)).code, "OTHER"))
    receipts.append(_run("negative_low_contrast",
                         lambda: route_rgb(**make_stripe(gray=230)).code, "OTHER"))
    receipts.append(_run("unknown_missing_label",
                         lambda: route_rgb(label=None, scheduled=True,
                                           rgb=make_stripe()["rgb"], w=60, h=40).code,
                         "UNKNOWN"))
    receipts.append(_run("unknown_schedule_none",
                         lambda: route_rgb(label="body", scheduled=None,
                                           rgb=make_stripe()["rgb"], w=60, h=40).code,
                         "UNKNOWN"))
    receipts.append(_run("negative_not_scheduled",
                         lambda: route_rgb(label="body", scheduled=False,
                                           rgb=make_stripe()["rgb"], w=60, h=40).code,
                         "OTHER"))
    receipts.append(_run("unknown_bad_pixels",
                         lambda: route_rgb(label="body", scheduled=True,
                                           rgb=None, w=60, h=40).code, "UNKNOWN"))
    receipts.append(_run("threshold_aspect_8_body",
                         lambda: route_rgb(**make_stripe(n=1, w=320, h=40, label="body")).code,
                         "C1"))
    receipts.append(_run("threshold_aspect_above_8_body",
                         lambda: route_rgb(**make_stripe(n=1, w=321, h=40, label="body")).code,
                         "C2"))

    def touching_rows():
        # Two 5-row ink runs separated by one blank row are bridged into one band.
        h, w = 30, 60
        arr = np.full((h, w, 3), 250, dtype=np.uint8)
        for y in list(range(5, 10)) + list(range(11, 16)):
            for x in range(5, 55, 3):
                arr[y, x:x + 2, :] = 20
        return route_rgb(label="body", scheduled=True, rgb=arr.tobytes(), w=w, h=h).code
    receipts.append(_run("touching_bands_not_split", touching_rows, "C1"))

    def side_channel():
        try:
            route_rgb(**make_stripe(), filename="x", group="H", teacher="x")
        except TypeError:
            return "rejected"
        return "accepted"
    receipts.append(_run("side_channel_rejected", side_channel, "rejected"))

    def permutation():
        items = [("a", cases[0][1]), ("b", cases[1][1]), ("c", cases[4][1]),
                 ("d", cases[3][1])]
        forward = {k: route_rgb(**v).code for k, v in items}
        backward = {k: route_rgb(**v).code for k, v in reversed(items)}
        return forward == backward
    receipts.append(_run("anonymous_permutation_invariance", permutation, True))

    def same_pixels_different_label():
        item = make_stripe(n=1, w=60, h=40, label="body")
        other = dict(item, label="folio")
        return [route_rgb(**item).code, route_rgb(**other).code]
    receipts.append(_run("same_image_two_tasks_kept_apart",
                         same_pixels_different_label, ["C1", "C4"]))

    def pgm_mode_rejected():
        buf = BytesIO()
        Image.new("L", (20, 12), 255).save(buf, format="PNG")
        decoded, _ = decode_png_rgb(buf.getvalue())
        return decoded is None
    receipts.append(_run("unknown_color_mode_rejected", pgm_mode_rejected, True))

    def gray_formula():
        rng = np.random.default_rng(8)
        rgb = rng.integers(0, 256, size=(7, 9, 3), dtype=np.uint8).tobytes()
        return rgb_to_gray(rgb, 9, 7) == reference_gray(rgb, 9, 7)
    receipts.append(_run("gray_formula_matches_reference", gray_formula, True))

    def overlap_counterexample():
        got, union = credit([("a", 0, 10), ("b", 5, 15)], 1)
        return [got, union]
    receipts.append(_run("synthetic_overlap_counterexample",
                         overlap_counterexample, [{"a": 3, "b": 3}, 15]))
    passed = all(r["passed"] for r in receipts)
    return {"passed": passed, "tests": len(receipts),
            "passed_count": sum(bool(r["passed"]) for r in receipts),
            "receipts": receipts}


def self_test():
    result = run_controls()
    if not result["passed"]:
        failed = [r["name"] for r in result["receipts"] if not r["passed"]]
        raise SystemExit("R008 controls failed: " + ", ".join(failed))
    print("R008 synthetic controls PASS", result["passed_count"], "of", result["tests"])


if __name__ == "__main__":
    self_test()
