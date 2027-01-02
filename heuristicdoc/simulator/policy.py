"""R010 pre-inference CPU gates.  The policy only receives pixels and dimensions."""
from __future__ import annotations

from .features import extract_cheap_features, extract_features

P1_V1 = "P1-v1-cheap-geometry"


def gate_p1_v1(f):
    """Initial cheap geometry gate.  Only pre-call pixel features are read."""
    if f["edge_clipped"] > .01:
        return False, "edge_clipped"
    if f["contrast"] < .80:
        return False, "low_contrast"
    if f["width_px"] < 200:
        return False, "narrow_width"
    if f["height_px"] < 40:
        return False, "short_height"
    if f["aspect_ratio"] < 1.5 or f["aspect_ratio"] > 15:
        return False, "extreme_aspect"
    if f["line_gap_ratio"] < .02 or f["line_gap_ratio"] > .45:
        return False, "abnormal_line_gap"
    if f["ink_ratio"] < .05 or f["ink_ratio"] > .25:
        return False, "ink_ratio_outlier"
    return True, "p1_geometry_ok"


def decide(f, policy_version):
    if policy_version == P1_V1:
        return gate_p1_v1(f)
    raise ValueError("unknown policy version: " + repr(policy_version))


def extract_for_policy(image_rgb, policy_version):
    if policy_version == P1_V1:
        f = extract_cheap_features(image_rgb)
        return f, {
            "width_px": f["width_px"], "height_px": f["height_px"],
            "aspect_ratio": f["aspect_ratio"], "ink_ratio": f["ink_ratio"],
            "contrast": f["contrast"], "ink_band_count": f["ink_band_count"],
            "effective_char_height_px": f["effective_char_height_px"],
            "line_gap_ratio": f["line_gap_ratio"], "edge_clipped": f["edge_clipped"],
        }
    raise ValueError("unknown policy version: " + repr(policy_version))
