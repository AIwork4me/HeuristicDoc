"""R010 simulator/assembly/distribution/policy/evidence tests.

Numbered checks 01-60 plus four extra isolation/cost/robustness tests (64 total).
"""
from __future__ import annotations

import copy
import ast
from io import BytesIO
import json
import os
from pathlib import Path
import random
import shutil
import subprocess
import sys
import tempfile
import unittest

import numpy as np
from PIL import Image

from heuristicdoc.simulator import (
    assembler, distributions, features, fonts, generate, natural, realdata,
    render, runtime, schema, textgen,
)
from scripts.r010 import dstudy, report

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


def _make_worker_image(path, bands=2):
    from PIL import ImageDraw
    image = Image.new("RGB", (420, 120), (255, 255, 255))
    draw = ImageDraw.Draw(image)
    draw.rectangle([20, 20, 400, 30], fill=(0, 0, 0))
    if bands == 2:
        draw.rectangle([20, 60, 400, 70], fill=(0, 0, 0))
    image.save(path)


def _run_worker(images_dir, manifest_rows, work_dir, policy="P1-v1-cheap-geometry"):
    work_dir = Path(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    manifest = work_dir / "manifest.jsonl"
    manifest.write_text("\n".join(json.dumps(row, sort_keys=True) for row in manifest_rows)
                        + "\n", encoding="utf-8", newline="\n")
    decisions = work_dir / "decisions.jsonl"
    summary = work_dir / "summary.json"
    env = dict(os.environ, PYTHONPATH=str(ROOT), PYTHONHASHSEED="0",
               OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1",
               MKL_NUM_THREADS="1", NUMEXPR_NUM_THREADS="1")
    proc = subprocess.run([
        sys.executable, "-B", "-X", "utf8", "-m", "scripts.r010.worker",
        "--input", str(manifest), "--decisions", str(decisions),
        "--summary", str(summary), "--policy", policy,
    ], cwd=images_dir, env=env, capture_output=True, text=True, timeout=60)
    if proc.returncode != 0:
        raise AssertionError("worker failed: " + proc.stderr[-1500:])
    rows = [json.loads(line) for line in decisions.read_text("utf-8").splitlines() if line.strip()]
    return {row["token"]: row for row in rows}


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
        b = [a[0], a[0], a[3], a[3]]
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


def _dgroup():
    rows = []
    refs = {}
    teacher = {}
    preds = {}
    W = {}
    specs = [
        ("s1", "a", "a", None, "abstain", 10, 0, "s1"),
        ("s2", "b", "x", "b", "accept", 20, 100, "s1"),
        ("s3", "c", "x", "c", "accept", 30, 200, "s2"),
        ("s4", "d", "d", None, "abstain", 0, 0, "s2"),
        ("s5", "e1", "e1", "e2", "accept", 40, 50, "s3"),
    ]
    for slot, gt, t_text, rm_text, rm_state, cost, w, source in specs:
        ref = {"slot": slot, "state": "accept", "gt": gt, "reference_state": "accept"}
        refs[slot] = ref
        rows.append({"slot": slot, "page": "p-" + slot, "source": source, "group": "Z",
                     "refs": ref, "reference_state": "accept"})
        teacher[slot] = {"slot": slot, "state": "accept", "text": t_text}
        preds[slot] = {"slot": slot, "arms": {"RM": {"state": rm_state, "text": rm_text}},
                       "decoded": [{"run_ms": cost}] if cost else []}
        W[slot] = w
    return {"rows": rows, "refs": refs, "teacher": teacher, "preds": preds, "W": W}


class GateD039D050(unittest.TestCase):
    def test_39_always_pass_reproduces_rm(self):
        group = _dgroup()
        p0 = dstudy.baseline_metrics(group, split="real_fit")["P0"]["metrics"]
        self.assertEqual((p0["A"], p0["A_q"], p0["U"], p0["fixed"], p0["lost"],
                          p0["critical_lost"], p0["T_correct"]), (3, 3, 2, 2, 1, 1, 3))
        self.assertEqual(p0["U"], p0["original_U"])

    def test_40_always_reject_reproduces_t(self):
        group = _dgroup()
        out = dstudy.baseline_metrics(group, split="real_fit")["P-AllReject"]["metrics"]
        self.assertEqual((out["A"], out["A_q"], out["U"], out["fixed"], out["lost"],
                          out["critical_lost"]), (0, 0, 0, 0, 0, 0))
        self.assertAlmostEqual(out["EM"], 3 / 5)
        self.assertEqual(out["fallback"], 1.0)

    def test_41_native_recognition_cost_conservation(self):
        group = _dgroup()
        decisions = {s: {"pass_or_reject": s not in ("s2", "s5")}
                     for s in group["preds"]}
        out = dstudy.evaluate_policy(group, decisions, policy_version="test", G_ms=0.0)["metrics"]
        for pct in ("50", "75", "100"):
            row = out["cost"][pct]
            self.assertTrue(row["identity_ok"])
            self.assertAlmostEqual(row["incremental_ms"], row["identity_after_G_ms"], places=9)

    def test_42_zero_cost_slot_creates_no_fake_gain(self):
        group = _dgroup()
        decisions = {s: {"pass_or_reject": s != "s4"} for s in group["preds"]}
        out = dstudy.evaluate_policy(group, decisions, policy_version="test", G_ms=0.0)["metrics"]
        self.assertEqual(out["cost"]["75"]["incremental_ms"], 0.0)
        self.assertEqual(out["invalid_cost_avoided_ms"], 0.0)

    def test_43_gt_exchange_does_not_affect_routing(self):
        f = features.extract_cheap_features(self._make_image())
        before = policy_or_gate(f)
        changed = dict(f)
        changed.update({"gt": "SWAPPED", "reference": "SWAPPED", "accepted": True})
        self.assertEqual(before, policy_or_gate(changed))

    def test_44_teacher_exchange_does_not_affect_routing(self):
        f = features.extract_cheap_features(self._make_image())
        before = policy_or_gate(f)
        changed = dict(f, teacher_text="SWAPPED", teacher_answer="SWAPPED")
        self.assertEqual(before, policy_or_gate(changed))

    def test_45_history_time_exchange_does_not_affect_routing(self):
        f = features.extract_cheap_features(self._make_image())
        before = policy_or_gate(f)
        changed = dict(f, history_time=0.0, cost=999999.0, W_i=1.0)
        self.assertEqual(before, policy_or_gate(changed))

    def test_46_order_exchange_does_not_change_decisions(self):
        with tempfile.TemporaryDirectory() as td:
            images = Path(td) / "images"
            images.mkdir()
            _make_worker_image(images / "a.png", 2)
            _make_worker_image(images / "b.png", 1)
            def rows(order):
                specs = {"tA": "a.png", "tB": "b.png"}
                return [{"token": token, "width": 420, "height": 120,
                         "coarse_class": "body", "scheduled": True,
                         "image_file": specs[token]} for token in order]
            first = _run_worker(images, rows(["tA", "tB"]), Path(td) / "run1")
            second = _run_worker(images, rows(["tB", "tA"]), Path(td) / "run2")
            self.assertEqual(set(first), set(second))
            for token in first:
                for key in ("pass_or_reject", "reason_code", "error", "visible_features",
                            "policy_version"):
                    self.assertEqual(first[token][key], second[token][key])
            self.assertTrue(first["tA"]["pass_or_reject"])
            self.assertFalse(first["tB"]["pass_or_reject"])
            self.assertEqual(first["tA"]["reason_code"], "p1_geometry_ok")
            self.assertEqual(first["tB"]["reason_code"], "abnormal_line_gap")

    def test_47_false_rejection_of_correct_takeover_is_loss(self):
        group = _dgroup()
        decisions = {s: {"pass_or_reject": s not in ("s2", "s5")} for s in group["preds"]}
        out = dstudy.evaluate_policy(group, decisions, policy_version="test", G_ms=0.0)["metrics"]
        self.assertEqual(out["retained_U"], 1)
        self.assertEqual(out["original_U"], 2)
        self.assertAlmostEqual(out["retained_U_rate"], .5)
        self.assertAlmostEqual(out["misreject_loss_ms"]["75"], .75 * (100 + 50))

    def test_48_original_fixed_retention_accounted(self):
        group = _dgroup()
        keep = {s: {"pass_or_reject": True} for s in group["preds"]}
        out = dstudy.evaluate_policy(group, keep, policy_version="test", G_ms=0.0)["metrics"]
        self.assertEqual(out["original_fixed"], 2)
        self.assertEqual(out["retained_fixed"], 2)
        self.assertAlmostEqual(out["retained_fixed_rate"], 1.0)

    def test_49_cost_offset_identity(self):
        group = _dgroup()
        decisions = {s: {"pass_or_reject": s not in ("s2", "s5")} for s in group["preds"]}
        out = dstudy.evaluate_policy(group, decisions, policy_version="test", G_ms=3.0)["metrics"]
        for pct in ("50", "75", "100"):
            row = out["cost"][pct]
            self.assertAlmostEqual(row["incremental_ms"],
                                   row["rejected_identity_before_G_ms"] - 3.0, places=9)
            self.assertAlmostEqual(row["new_partial_margin_ms"],
                                   row["identity_after_G_ms"] + row["original_partial_margin_ms"],
                                   places=8)

    def test_50_missing_cost_returns_null(self):
        out = runtime.complete_net_saving(1000.0, {
            "cpu_screening": 10.0, "candidate_cutting": 20.0, "rm_recognition": None,
            "assembly_validation": 5.0, "fallback_switching": 1.0,
        })
        self.assertIsNone(out["net_saving_ms"])
        self.assertIn("rm_recognition", out["missing"])

    def test_worker_source_exchange_does_not_change_worker_input(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            r9 = td / "r9"
            crops = r9 / "index" / "crops"
            crops.mkdir(parents=True)
            _make_worker_image(crops / "a.png", 2)
            _make_worker_image(crops / "b.png", 1)
            base = [
                {"slot": "s1", "image": "a.png", "width": 420, "height": 120},
                {"slot": "s2", "image": "b.png", "width": 420, "height": 120},
            ]
            first_rows = [dict(base[0], source="srcA"), dict(base[1], source="srcB")]
            second_rows = [dict(base[0], source="srcB"), dict(base[1], source="srcA")]
            g1 = {"rows": first_rows, "r009": r9}
            g2 = {"rows": second_rows, "r009": r9}
            dstudy._make_worker_input(g1, td / "in1", "real_fit", "P1-v1-cheap-geometry")
            dstudy._make_worker_input(g2, td / "in2", "real_fit", "P1-v1-cheap-geometry")
            self.assertEqual((td / "in1" / "manifest.jsonl").read_bytes(),
                             (td / "in2" / "manifest.jsonl").read_bytes())
            self.assertEqual(json.loads((td / "in1" / "token_map.json").read_text("utf-8")),
                             json.loads((td / "in2" / "token_map.json").read_text("utf-8")))
            self.assertEqual(json.loads((td / "in1" / "manifest.jsonl").read_text("utf-8").splitlines()[0]),
                             json.loads((td / "in2" / "manifest.jsonl").read_text("utf-8").splitlines()[0]))

    def test_random_filter_same_coverage_reproducible(self):
        group = _dgroup()
        a = dstudy.random_filter(group, 3, draws=25, seed=20270106)
        b = dstudy.random_filter(group, 3, draws=25, seed=20270106)
        self.assertEqual(a, b)
        self.assertEqual((a["pass_count"], a["draws"], a["seed"]), (3, 25, 20270106))
        d = a["distribution"]
        self.assertLessEqual(d["U_retained"]["max"], 2)
        self.assertGreaterEqual(d["U_retained"]["min"], 0)
        self.assertLessEqual(d["fixed_retained"]["max"], 2)
        self.assertGreaterEqual(d["cost_avoided_ms"]["min"], 0)
        self.assertEqual(d["U_retained"]["n"], 25)
        different = dstudy.random_filter(group, 3, draws=25, seed=20270107)
        self.assertNotEqual(a, different)

    def test_cluster_bootstrap_feature_cis_and_degeneration(self):
        real = [_feature_row(width_px=float(100 + i * 3),
                             source="s1" if i < 8 else "s2",
                             template_family="f1" if i < 8 else "f2") for i in range(16)]
        synth = [_feature_row(width_px=float(110 + i * 2), height_px=float(80 + i),
                              source="s1", template_family="g1" if i < 8 else "g2",
                              logical_len=75 + i) for i in range(16)]
        spec = distributions.freeze_spec(real)
        out = distributions.cluster_bootstrap(real, synth, spec, draws=4, seed=123,
                                              max_rows=32)
        self.assertEqual(out["invalid"], 0)
        self.assertIn("feature_tv", out["metrics"])
        self.assertIn("joint_tv", out["metrics"])
        self.assertIn("width_px", out["metrics"]["feature_tv"])
        self.assertEqual(out["metrics"]["feature_tv"]["width_px"]["valid"], 4)
        self.assertIn("language__x__logical_len", out["metrics"]["joint_tv"])
        empty = distributions.cluster_bootstrap([], synth, spec, draws=3, seed=1)
        self.assertEqual((empty["valid"], empty["invalid"]), (0, 3))
        self.assertIsNone(empty["metrics"])

    def _make_image(self):
        image = Image.new("RGB", (420, 120), (255, 255, 255))
        from PIL import ImageDraw
        draw = ImageDraw.Draw(image)
        draw.text((20, 20), "Sample two lines", fill=(0, 0, 0))
        return image


def policy_or_gate(features_dict):
    from heuristicdoc.simulator.policy import decide, P1_V1
    return decide(features_dict, P1_V1)


class GovernanceE051E057(unittest.TestCase):
    def _freeze(self, td):
        receipt = td / "freeze.json"
        runtime.freeze_receipt(
            td / "state", receipt, task_base_sha="a" * 40, r009_final_head="b" * 40,
            version="R010-test", input_hashes={"manifest": "c" * 64},
            selection={"B": "v3", "G": "G2", "P": "v2"}, failures=[])
        return receipt

    def test_51_prelock_holdout_access_denied(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            guard = runtime.HoldoutAccessGuard(Path(td) / "state", Path(td) / "no-receipt.json")
            with self.assertRaises(runtime.AccessViolation):
                guard.read_protected("synthetic-holdout")

    def test_52_postlock_policy_change_denied(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            td = Path(td)
            receipt = self._freeze(td)
            guard = runtime.HoldoutAccessGuard(td / "state", receipt)
            guard.receipt()
            with self.assertRaises(runtime.AccessViolation):
                guard.receipt(expected_code_sha=("0" * 64,))
            receipt.chmod(0o644)
            obj = json.loads(receipt.read_text("utf-8"))
            obj["code_fingerprint"] = "0" * 64
            receipt.write_text(json.dumps(obj), encoding="utf-8")
            with self.assertRaises(runtime.AccessViolation):
                guard.receipt()

    def test_53_duplicate_reveal_logged_and_blocked(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            td = Path(td)
            receipt = self._freeze(td)
            guard = runtime.HoldoutAccessGuard(td / "state", receipt)
            guard.reveal_once("natural_holdout")
            with self.assertRaises(runtime.AccessViolation):
                guard.reveal_once("natural_holdout")
            state = json.loads((td / "state" / "reveal_state.json").read_text("utf-8"))
            self.assertEqual(len(state["violations"]), 1)
            self.assertEqual(state["violations"][0]["reason"], "duplicate_reveal_attempt")

    def test_54_wrong_version_digest_rejected(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as td:
            td = Path(td)
            receipt = self._freeze(td)
            obj = json.loads(receipt.read_text("utf-8"))
            obj["version"] = "WRONG"
            receipt.chmod(0o644)
            receipt.write_text(json.dumps(obj), encoding="utf-8")
            guard = runtime.HoldoutAccessGuard(td / "state", receipt)
            with self.assertRaises(runtime.AccessViolation):
                guard.receipt(expected_code_sha=(runtime.source_code_sha(),))

    def test_55_external_data_path_leak_check(self):
        self.assertTrue(runtime.public_leak(r"C:\Users\someone\private\data.json"))
        self.assertTrue(runtime.public_leak("r010-state/secret.json"))
        self.assertFalse(runtime.public_leak("sha256:" + "a" * 64))

    def test_56_forbidden_model_loading_and_call(self):
        guard = runtime.ForbiddenCallGuard()
        with self.assertRaises(runtime.AccessViolation):
            guard.attempt("pp_ocr_inference")
        self.assertEqual(guard.summary()["attempted"], 1)
        self.assertEqual(guard.summary()["allowed"], 0)

    def test_57_forbidden_official_scorer_call(self):
        guard = runtime.ForbiddenCallGuard()
        with self.assertRaises(runtime.AccessViolation):
            guard.attempt("official_score")
        self.assertEqual(guard.summary()["counts_attempted"]["official_score"], 1)

    def test_worker_rejects_forbidden_manifest_fields(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            (td / "manifest.jsonl").write_text(json.dumps({
                "token": "t1", "width": 1, "height": 1, "coarse_class": "body",
                "scheduled": True, "image_file": "x.png", "gt": "secret",
            }) + "\n", encoding="utf-8")
            proc = subprocess.run([
                sys.executable, "-B", "-X", "utf8", "-m", "scripts.r010.worker",
                "--input", "manifest.jsonl", "--decisions", "d.jsonl",
                "--summary", "s.json", "--policy", "P1-v1-cheap-geometry",
            ], cwd=td, env=dict(os.environ, PYTHONPATH=str(ROOT)), capture_output=True,
                text=True, timeout=60)
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("forbidden policy input fields", proc.stderr)


class ReportConsistencyE058E060(unittest.TestCase):
    def test_58_main_table_and_summary_consistency(self):
        entries = [
            {"label": "A", "attempts": 10, "generated": 10, "positives": 8,
             "valid_positives": 7, "negatives": 2, "quality_failed": 1,
             "generation_failed": 0, "entered_c5": 6, "non_c5": 4,
             "screen": {"C5": 6, "OTHER": 4},
             "glyph": {"expected_glyph_boxes": 10, "glyph_ink_count": 9}},
            {"label": "B", "attempts": 5, "generated": 5, "positives": 5,
             "valid_positives": 5, "negatives": 0, "quality_failed": 0,
             "generation_failed": 0, "entered_c5": 5, "non_c5": 0,
             "screen": {"C5": 5}, "glyph": {"expected_glyph_boxes": 5,
                                            "glyph_ink_count": 5}},
        ]
        totals = report.dataset_totals(entries)
        rows = report.dataset_table_rows(entries)
        self.assertEqual(len(rows), len(entries))
        for index, key in enumerate(("attempts", "generated", "positives",
                                     "valid_positives", "negatives", "quality_failed",
                                     "generation_failed", "entered_c5", "non_c5"), start=1):
            displayed = sum(int(str(row[index]).replace(",", "")) for row in rows)
            self.assertEqual(displayed, sum(e[key] for e in entries))
            self.assertEqual(totals[key], displayed)
        self.assertEqual(totals["screen"], {"C5": 11, "OTHER": 4})
        self.assertAlmostEqual(totals["glyph"]["glyph_ink_coverage"], 14 / 15)
        self.assertEqual(rows[0][0], "A")
        self.assertEqual(rows[1][3], 5)

    def test_59_pr_body_and_json_consistency(self):
        aggregate = {
            "schema": "hd.r010.report.v1", "status": "COMPLETE",
            "base_sha": "a" * 40, "measured_sha": "b" * 40,
        }
        body = report.document_header(aggregate)
        body += f"base {aggregate['base_sha']} measured {aggregate['measured_sha']}\n\n"
        for title in report.SECTION_TITLES:
            body += f"## {title}\n\ncontent for {title}\n\n"
        checks = report.publication_checks(aggregate, body)
        self.assertTrue(checks["passed"], checks["errors"])
        self.assertEqual(checks["headings"], report.SECTION_TITLES)
        wrong = dict(aggregate, status="PARTIAL")
        bad = report.publication_checks(wrong, body)
        self.assertFalse(bad["passed"])
        self.assertTrue(any("status line" in x for x in bad["errors"]))
        wrong_base = dict(aggregate, base_sha="c" * 40)
        bad = report.publication_checks(wrong_base, body)
        self.assertTrue(any("base or measured SHA" in x for x in bad["errors"]))
        marker = body + "\n提交校验\n"
        self.assertFalse(report.publication_checks(aggregate, marker)["passed"])

    def test_60_same_metric_has_no_conflict(self):
        names = ("SIMULATOR_VALIDITY", "SERIALIZATION_VALIDITY", "BOUNDARY_POLICY",
                 "DISTRIBUTION_ALIGNMENT", "HEURISTIC_ITERATION", "PRE_FILTER_QUALITY",
                 "PRE_FILTER_COST", "EVIDENCE_INTEGRITY")
        aggregate = {
            "schema": "hd.r010.report.v1", "status": "COMPLETE",
            "decision": "RESEARCH_READY", "flags": ["SIMULATOR_READY"],
            "base_sha": "a" * 40, "measured_sha": "b" * 40,
            "freeze": {"task_base_sha": "a" * 40, "git_head_sha": "b" * 40},
            "simulator": {"datasets": [], "totals": report.dataset_totals([])},
            "gates": {name: {"passed": True} for name in names},
            "evidence": {"final_audit": {"new_model_calls": 0,
                                          "new_official_scores": 0}},
            "new_model_calls": 0, "new_official_scores": 0,
            "stage_commits": [{"role": "test", "sha": "b" * 40}],
        }
        self.assertEqual(report.aggregate_consistency(aggregate), [])
        conflict = copy.deepcopy(aggregate)
        conflict["evidence"]["final_audit"]["new_model_calls"] = 1
        self.assertTrue(any("new_model_calls conflicts" in x
                            for x in report.aggregate_consistency(conflict)))
        conflict = copy.deepcopy(aggregate)
        conflict["simulator"]["totals"]["positives"] = 9
        self.assertTrue(any("simulator total conflict: positives" in x
                            for x in report.aggregate_consistency(conflict)))
        conflict = copy.deepcopy(aggregate)
        conflict["flags"] = []
        self.assertTrue(any("flags conflict with gates" in x
                            for x in report.aggregate_consistency(conflict)))
