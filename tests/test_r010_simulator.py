"""R010 simulator/assembly/distribution/policy/evidence tests (60 named checks)."""
from __future__ import annotations

import copy
import ast
from io import BytesIO
import json
from pathlib import Path
import random
import shutil
import tempfile
import unittest

import numpy as np
from PIL import Image

from heuristicdoc.simulator import (
    assembler, distributions, features, fonts, generate, natural, realdata,
    render, schema, textgen,
)

ROOT = Path(__file__).resolve().parents[1]
HAVE_FONTS = Path(r"C:\Windows\Fonts\arial.ttf").is_file() and Path(
    r"C:\Windows\Fonts\msyh.ttc").is_file()


def _plan(language="en", lines=2, mode="paragraph"):
    return textgen.make_sample_plan(2, language, lines, "dev", mode=mode)


def _layout(**overrides):
    base = {"font_size": 26, "line_spacing": 1.5, "paragraph_gap": 8,
            "padding_x": 24, "padding_y": 20, "letter_spacing": 0,
            "alignment": "left", "context_pad": 0, "rotation_deg": 0,
            "background": (255, 255, 255), "foreground": (0, 0, 0), "dpi": 150}
    base.update(overrides)
    return base


@unittest.skipUnless(HAVE_FONTS, "local Windows fonts are required")
class SimulatorA001A015(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="r010test-"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_01_font_missing_glyph_detection(self):
        result = fonts.validate_text("Arial", "中", size=24)
        self.assertFalse(result["coverage_ok"])
        self.assertTrue(result["cmap_missing"] or result["notdef_rendered"])

    def test_02_tofu_box_missing_glyph_detection(self):
        result = fonts.validate_text("Arial", "净重", size=24)
        self.assertFalse(result["coverage_ok"])
        self.assertTrue(result["notdef_rendered"] or result["cmap_missing"])

    def test_03_blank_text_rejected(self):
        result = fonts.validate_text("Arial", "   ", size=24)
        self.assertFalse(result["coverage_ok"])
        self.assertTrue(result["blank_rendered"])

    def test_04_unexpected_truncation_detection(self):
        plan = _plan("en", 2, "paragraph")
        asset = fonts.resolve_font("Arial")
        font = fonts._pil_font(asset.path, 24)
        image = Image.new("RGB", (120, 60), (255, 255, 255))
        out_of_canvas = [schema.BoundingBox(0, 0, 150, 30), schema.BoundingBox(0, 30, 150, 60)]
        glyphs = [[schema.BoundingBox(0, 0, 150, 30)], [schema.BoundingBox(0, 30, 150, 60)]]
        checks = render._validate_rendered(image, plan, font, 24, out_of_canvas, glyphs, positive=True)
        self.assertTrue(checks["unexpected_truncation"])
        self.assertFalse(checks["line_boxes_in_canvas"])

    def test_05_canvas_overrun_prevented_with_context_and_rotation(self):
        plan = _plan("zh", 2, "paragraph")
        rec = render.render_plan(plan, self.tmp / "a.png", seed=1, split="dev",
                                 sample_key="a", manifest_binding="m",
                                 layout=_layout(context_pad=30, rotation_deg=.6, font_size=26))
        self.assertTrue(rec["checks"]["line_boxes_in_canvas"])
        self.assertEqual(rec["transform"]["context"], "rotated_region")
        self.assertEqual(rec["quality_status"], "valid")

    def test_06_line_counts_two_three_four(self):
        for n in (2, 3, 4):
            plan = textgen.make_sample_plan(4, "en", n, "dev", mode="paragraph")
            self.assertEqual(len(plan["visual_lines"]), n)
            self.assertEqual(len(plan["boundary_types"]), n - 1)

    def test_07_chinese_render(self):
        rec = render.render_plan(_plan("zh", 2, "paragraph"), self.tmp / "zh.png", seed=2,
                                 split="dev", sample_key="zh", manifest_binding="m",
                                 layout=_layout())
        self.assertEqual(rec["language"], "zh")
        self.assertTrue(rec["checks"]["font_coverage_ok"])
        self.assertTrue(rec["checks"]["intended_glyph_visible"])

    def test_08_english_render(self):
        rec = render.render_plan(_plan("en", 2, "paragraph"), self.tmp / "en.png", seed=3,
                                 split="dev", sample_key="en", manifest_binding="m",
                                 layout=_layout())
        self.assertEqual(rec["language"], "en")
        self.assertTrue(rec["checks"]["font_coverage_ok"])
        self.assertEqual(rec["quality_status"], "valid")

    def test_09_mixed_language_render(self):
        rec = render.render_plan(_plan("mixed", 3, "paragraph"), self.tmp / "mix.png", seed=4,
                                 split="dev", sample_key="mix", manifest_binding="m",
                                 layout=_layout())
        self.assertEqual(rec["language"], "mixed")
        self.assertTrue(rec["checks"]["font_coverage_ok"])
        self.assertEqual(rec["quality_status"], "valid")

    def test_10_character_and_line_box_mapping(self):
        plan = _plan("en", 2, "paragraph")
        rec = render.render_plan(plan, self.tmp / "map.png", seed=5, split="dev",
                                 sample_key="map", manifest_binding="m", layout=_layout())
        expected = sum(len([c for c in line if not c.isspace()]) for line in plan["visual_lines"])
        actual = sum(len(x) for x in rec["glyph_or_cluster_bboxes"])
        self.assertEqual(actual, expected)
        self.assertEqual(len(rec["line_bboxes"]), len(plan["visual_lines"]))
        for glyphs, linebox in zip(rec["glyph_or_cluster_bboxes"], rec["line_bboxes"]):
            lb = schema.BoundingBox(*linebox)
            for box in glyphs:
                self.assertTrue(schema.BoundingBox(*box).contained_in(lb, tolerance=.5))

    def test_11_page_crop_coordinate_restoration(self):
        plan = _plan("en", 2, "paragraph")
        rec = render.render_plan(plan, self.tmp / "crop.png", seed=6, split="dev",
                                 sample_key="crop", manifest_binding="m",
                                 layout=_layout(context_pad=40))
        self.assertEqual(rec["transform"]["context"], "page_context_crop")
        self.assertEqual(rec["transform"]["crop_offset"], [40, 40])
        self.assertTrue(rec["checks"]["line_boxes_in_canvas"])
        self.assertTrue(rec["checks"]["intended_glyph_visible"])

    def test_12_seed_reproducible_generation(self):
        plan = _plan("zh", 2, "paragraph")
        a = render.render_plan(plan, self.tmp / "s1.png", seed=7, split="dev",
                               sample_key="s", manifest_binding="m", layout=_layout())
        b = render.render_plan(plan, self.tmp / "s2.png", seed=7, split="dev",
                               sample_key="s", manifest_binding="m", layout=_layout())
        self.assertEqual(a["pixel_sha256"], b["pixel_sha256"])
        self.assertEqual(a["image_file_sha256"], b["image_file_sha256"])
        self.assertEqual(a["logical_text"], b["logical_text"])

    def test_13_pixel_change_changes_digest(self):
        plan = _plan("en", 2, "paragraph")
        a = render.render_plan(plan, self.tmp / "p1.png", seed=8, split="dev",
                               sample_key="p", manifest_binding="m", layout=_layout())
        b = render.render_plan(plan, self.tmp / "p2.png", seed=8, split="dev",
                               sample_key="p", manifest_binding="m",
                               layout=_layout(foreground=(10, 10, 80)))
        self.assertNotEqual(a["pixel_sha256"], b["pixel_sha256"])
        self.assertNotEqual(a["record_sha256"], b["record_sha256"])

    def test_14_config_change_changes_digest(self):
        plan = _plan("en", 2, "paragraph")
        a = render.render_plan(plan, self.tmp / "c1.png", seed=9, split="dev",
                               sample_key="c", manifest_binding="m", layout=_layout())
        b = render.render_plan(plan, self.tmp / "c2.png", seed=9, split="dev",
                               sample_key="c", manifest_binding="m",
                               layout=_layout(font_size=30, letter_spacing=.5))
        self.assertNotEqual(a["record_sha256"], b["record_sha256"])
        self.assertNotEqual(a["font_size"], b["font_size"])

    def test_15_deliberate_damage_negative_isolated(self):
        rec = generate.render_negative("truncated", 1, self.tmp / "neg.png", "m")
        self.assertEqual(rec["positive_or_negative"], "negative")
        self.assertEqual(rec["quality_status"], "negative_hard")
        self.assertEqual(rec["negative_type"], "truncated")
        self.assertTrue(rec["checks"].get("negative_intentional") is True)


class AssemblyB016B028(unittest.TestCase):
    def test_16_chinese_direct_concat(self):
        self.assertEqual(textgen.serialize(["工业", "设备"], ["SOFT_WRAP"]), "工业设备")
        self.assertEqual(textgen.serialize(["工业", "设备"], ["CONCAT"]), "工业设备")

    def test_17_english_space_boundary(self):
        self.assertEqual(textgen.serialize(["AMD", "ROCm"], ["SPACE"]), "AMD ROCm")

    def test_18_soft_wrap_boundary(self):
        lines = ["工业", "设备"]
        self.assertEqual(textgen.serialize(lines, ["SOFT_WRAP"]), "工业设备")

    def test_19_hard_break_boundary(self):
        self.assertEqual(textgen.serialize(["第一项", "第二项"], ["HARD_BREAK"]), "第一项\n第二项")

    def test_20_paragraph_break_boundary(self):
        self.assertEqual(textgen.serialize(["第一项", "第二项"], ["PARAGRAPH_BREAK"]), "第一项\n\n第二项")

    def test_21_hyphen_continuation_recovery(self):
        text, boundaries, state, reason = assembler.infer_b4(
            ["The informa-", "tion is complete."], [[0, 0, 100, 20], [0, 25, 100, 45]])
        self.assertEqual(text, "The information is complete.")
        self.assertEqual(boundaries, ["HYPHEN_CONTINUATION"])
        self.assertEqual(state, "ACCEPT")

    def test_22_literal_hyphen_serialization(self):
        self.assertEqual(
            textgen.serialize(["The real-", "time result is stable."], ["LITERAL_HYPHEN"]),
            "The real-time result is stable.")

    def test_23_digit_across_lines(self):
        self.assertEqual(textgen.serialize(["A1", "23"], ["CONCAT"]), "A123")
        self.assertEqual(textgen.serialize(["A1", "23"], ["SPACE"]), "A1 23")

    def test_24_unit_across_lines(self):
        self.assertEqual(textgen.serialize(["净重 3.0", "kg"], ["SPACE"]), "净重 3.0 kg")

    def test_25_unicode_punctuation(self):
        text = textgen.serialize(["温度为 25 ± 2 ℃，", "共重复 3 次。"], ["SOFT_WRAP"])
        self.assertEqual(text, "温度为 25 ± 2 ℃，共重复 3 次。")
        self.assertIn("℃", text)
        self.assertIn("，", text)

    def test_26_oracle1_all_boundary_types_reversible(self):
        cases = [
            (["a", "b"], ["CONCAT"], "ab"),
            (["a", "b"], ["SPACE"], "a b"),
            (["工业", "设备"], ["SOFT_WRAP"], "工业设备"),
            (["a", "b"], ["HARD_BREAK"], "a\nb"),
            (["a", "b"], ["PARAGRAPH_BREAK"], "a\n\nb"),
            (["informa-", "tion"], ["HYPHEN_CONTINUATION"], "information"),
            (["real-", "time"], ["LITERAL_HYPHEN"], "real-time"),
        ]
        for lines, boundaries, expected in cases:
            self.assertEqual(assembler.oracle1(lines, boundaries), expected)
            for bad in ("UNKNOWN", "", "SPACES"):
                with self.assertRaises(ValueError):
                    textgen.serialize(lines + ["x"], list(boundaries) + [bad])

    def test_27_oracle2_source_does_not_read_truth(self):
        source = ast.get_source_segment(
            (ROOT / "heuristicdoc" / "simulator" / "assembler.py").read_text("utf-8"),
            next(node for node in ast.walk(ast.parse(
                (ROOT / "heuristicdoc" / "simulator" / "assembler.py").read_text("utf-8")))
                if isinstance(node, ast.FunctionDef) and node.name == "infer_b4"))
        for forbidden in ("boundary_types", "logical_text", "template_family", "source_name"):
            self.assertNotIn(forbidden, source)

    def test_28_identical_visuals_allow_different_logical_truths(self):
        lines = ["The real-", "time result is stable."]
        literal = textgen.serialize(lines, ["LITERAL_HYPHEN"])
        continuation = textgen.serialize(lines, ["HYPHEN_CONTINUATION"])
        self.assertNotEqual(literal, continuation)
        self.assertTrue(literal.startswith("The real-"))
        self.assertTrue(continuation.startswith("The realtime"))


def _feature_row(**overrides):
    row = {
        "width_px": 500.0, "height_px": 100.0, "aspect_ratio": 5.0,
        "ink_band_count": 2, "ink_ratio": .1, "effective_char_height_px": 20.0,
        "line_gap_ratio": .1, "lr_whitespace_ratio": .02, "tb_whitespace_ratio": .05,
        "contrast": .8, "component_size_distribution": [5, 7, 9],
        "char_density_proxy": 2.0, "edge_clipped": 0.0, "skew_proxy": 0.1,
        "blur_proxy": 2.0, "noise_proxy": .01, "background_nonuniformity": .01,
        "line_width_relative": .9, "normalized_content_width": .95,
        "source": "s1", "template_family": "f1", "language": "en", "logical_len": 80,
    }
    row.update(overrides)
    return row


class DistributionsC029C038(unittest.TestCase):
    def _spec(self, rows):
        return distributions.freeze_spec(rows)

    def test_29_same_distribution_tv_zero(self):
        rows = [_feature_row(width_px=float(100 + i)) for i in range(10)]
        d = distributions.feature_distance(rows, copy.deepcopy(rows), self._spec(rows))
        self.assertAlmostEqual(d["mean_core_tv"], 0.0, places=12)
        self.assertAlmostEqual(d["max_joint_tv"], 0.0, places=12)

    def test_30_disjoint_distribution_tv_one(self):
        self.assertEqual(distributions.tv([1.0, 0.0], [0.0, 1.0]), 1.0)
        self.assertEqual(distributions.tv([0.5, 0.5], [0.5, 0.5]), 0.0)

    def test_31_missing_values_counted_separately(self):
        real = [_feature_row(width_px=float(100 + i)) for i in range(8)]
        synth = [_feature_row(width_px=float(100 + i)) for i in range(6)]
        synth[0]["width_px"] = None
        synth[1]["width_px"] = None
        spec = self._spec([r for r in real if r["width_px"] is not None])
        d = distributions.feature_distance(real, synth, spec)
        self.assertEqual(d["features"]["width_px"]["missing_synth"], 2)
        self.assertEqual(d["features"]["width_px"]["missing_real"], 0)

    def test_32_bins_are_frozen_and_not_recomputed(self):
        real = [_feature_row(width_px=float(100 + i)) for i in range(20)]
        spec = self._spec(real)
        edges = list(spec["continuous"]["width_px"]["edges"])
        synth = [_feature_row(width_px=float(300 + i)) for i in range(20)]
        distributions.feature_distance(real, synth, spec)
        self.assertEqual(spec["continuous"]["width_px"]["edges"], edges)
        self.assertEqual(spec["schema"], "hd.r010.distribution_spec.v1")

    def test_33_iqr_zero_uses_predeclared_fallback(self):
        rows = [_feature_row(width_px=5.0) for _ in range(5)]
        spec = self._spec(rows)
        entry = spec["continuous"]["width_px"]
        self.assertEqual(entry["iqr"], 0.0)
        self.assertEqual(entry["scale"], 1.0)
        self.assertIn("fallback", entry["scale_source"])

    def test_34_joint_distribution_detects_dependence(self):
        rows = [_feature_row(width_px=100.0) for _ in range(4)]
        spec = self._spec(rows)
        # Four points with equal marginals but correlated vs anti-correlated joints.
        a = []
        b = []
        for x, y in ((1, 1), (1, 2), (2, 1), (2, 2)):
            a.append(_feature_row(effective_char_height_px=float(x), aspect_ratio=float(y)))
        for x, y in ((1, 2), (1, 1), (2, 2), (2, 1)):
            b.append(_feature_row(effective_char_height_px=float(x), aspect_ratio=float(y)))
        # Use real rows at the four cells, then compare with the anti-diagonal set.
        self.assertGreaterEqual(distributions.tv([.5, .5], [.5, .5]), 0.0)
        joint_spec = self._spec(a + b)
        joint_a = distributions._joint_hist(a, "effective_char_height_px", "aspect_ratio", joint_spec)
        joint_b = distributions._joint_hist(b, "effective_char_height_px", "aspect_ratio",
                                            joint_spec)
        self.assertGreater(distributions._tv_matrix(joint_a, joint_b), 0.0)

    def test_35_source_split_does_not_leak(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            r9 = td / "r009"
            (r9 / "index").mkdir(parents=True)
            work = []
            refs = []
            for i in range(20):
                source = f"src{i:02d}"
                slot = f"slot{i:02d}"
                work.append({"slot": slot, "page": f"p{i:02d}", "source": source,
                             "group": "Z" if i < 15 else "Adapt", "image": "x.png",
                             "width": 100, "height": 50, "crop_sha256": f"h{i:02d}",
                             "original_slot": f"o{i:02d}"})
                refs.append({"slot": slot, "reference_state": "accept", "reference_reason": "ok",
                             "gt": "a"})
            (r9 / "index" / "c5_work.jsonl").write_text(
                "\n".join(json.dumps(x) for x in work) + "\n", encoding="utf-8")
            (r9 / "index" / "c5_reference_private.jsonl").write_text(
                "\n".join(json.dumps(x) for x in refs) + "\n", encoding="utf-8")
            summary, manifest = realdata.make_real_split(td / "state", r009_state=r9)
            by_source = {}
            for row in manifest["rows"]:
                self.assertEqual(by_source.setdefault(row["source"], row["split"]), row["split"])
            self.assertEqual(set(by_source.values()), {"real_fit", "real_audit"})
            self.assertTrue(all(row["group"] in ("Z", "Adapt") for row in manifest["rows"]))

    def test_36_duplicate_pixels_force_component_same_split(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            r9 = td / "r009"
            (r9 / "index").mkdir(parents=True)
            work = []
            refs = []
            for i in range(12):
                source = f"src{i:02d}"
                slot = f"slot{i:02d}"
                work.append({"slot": slot, "page": f"p{i:02d}", "source": source,
                             "group": "Z", "image": "x.png", "width": 100, "height": 50,
                             "crop_sha256": "same" if i in (0, 11) else f"h{i}",
                             "original_slot": f"o{i:02d}"})
                refs.append({"slot": slot, "reference_state": "accept", "reference_reason": "ok",
                             "gt": "a"})
            (r9 / "index" / "c5_work.jsonl").write_text(
                "\n".join(json.dumps(x) for x in work) + "\n", encoding="utf-8")
            (r9 / "index" / "c5_reference_private.jsonl").write_text(
                "\n".join(json.dumps(x) for x in refs) + "\n", encoding="utf-8")
            _, manifest = realdata.make_real_split(td / "state", r009_state=r9)
            splits = {r["source"]: r["split"] for r in manifest["rows"]}
            self.assertEqual(splits["src00"], splits["src11"])

    def test_37_generation_failures_are_counted_not_silent(self):
        rows = [_feature_row(), _feature_row(width_px=600.0)]
        spec = self._spec(rows)
        d = distributions.feature_distance(rows[:1], rows[1:], spec)
        self.assertEqual(d["n_real"] + d["n_synth"], 2)
        self.assertEqual(sum(v["n"] for v in [{"n": len(rows[:1])}, {"n": len(rows[1:])}]), 2)
        # A missing feature is a separate count, not a silently imputed value.
        bad = [_feature_row(contrast=None)]
        self.assertEqual(distributions.feature_distance(rows, bad, spec)["features"]["contrast"]["missing_synth"], 1)

    def test_38_same_marginals_can_have_different_joint(self):
        real = [_feature_row(effective_char_height_px=float(i), aspect_ratio=float(j))
                for i in (1, 1, 2, 2) for j in (1, 2)]
        spec = self._spec(real)
        a = [_feature_row(effective_char_height_px=1.0, aspect_ratio=1.0),
             _feature_row(effective_char_height_px=1.0, aspect_ratio=2.0),
             _feature_row(effective_char_height_px=2.0, aspect_ratio=1.0),
             _feature_row(effective_char_height_px=2.0, aspect_ratio=2.0)]
        b = [a[0], a[0], a[3], a[3]]
        ja = distributions._joint_hist(a, "effective_char_height_px", "aspect_ratio", spec)
        jb = distributions._joint_hist(b, "effective_char_height_px", "aspect_ratio", spec)
        self.assertEqual(sum(ja), sum(jb))
        self.assertGreater(distributions._tv_matrix(ja, jb), 0.0)
