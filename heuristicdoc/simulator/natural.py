"""Natural Distribution Set plans and generator revisions G0/G1/G2."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import random
import time

from .generate import screen_image
from .render import render_plan, source_code_sha, write_manifest
from .textgen import make_sample_plan

NATURAL_DEV_ATTEMPTS = 1200
NATURAL_HOLDOUT_ATTEMPTS = 600
NATURAL_SEED = 20270105


def _stream_seed(seed, split, index, stream):
    raw = f"{seed}|{split}|{index}|{stream}".encode("utf-8")
    return int.from_bytes(hashlib.sha256(raw).digest()[:8], "big")


def _weighted(rng, choices, weights):
    return rng.choices(choices, weights=weights, k=1)[0]


def _quantile(values, u):
    vals = sorted(float(v) for v in values)
    if not vals:
        return None
    pos = max(0.0, min(1.0, u)) * (len(vals) - 1)
    lo, hi = int(pos), min(len(vals) - 1, int(pos) + 1)
    return vals[lo] + (vals[hi] - vals[lo]) * (pos - lo)


def make_plans(split: str, n_attempts: int, profile: dict, *, seed: int = NATURAL_SEED,
               root: Path | None = None, out_path: Path | None = None):
    """Fixed content plan shared by every G version and by G0/G* holdout."""
    from .fonts import font_for
    text = profile["text_stats"]
    lang_counts = Counter(text["language_counts"])
    if not lang_counts:
        lang_counts = Counter({"zh": 1, "en": 1, "mixed": 1})
    langs = sorted(lang_counts)
    lang_weights = [lang_counts[x] for x in langs]
    band_counts = Counter({int(k): int(v) for k, v in profile["band_counts"].items()
                           if int(k) in (2, 3, 4)})
    if not band_counts:
        band_counts = Counter({2: 1, 3: 1, 4: 1})
    modes = ("paragraph", "wrap", "hyphen", "literal", "concat")
    mode_weights = (0.42, 0.25, 0.12, 0.06, 0.15)
    plans = []
    for i in range(n_attempts):
        rng = random.Random(_stream_seed(seed, split, i, "content"))
        language = _weighted(rng, langs, lang_weights)
        n_lines = _weighted(rng, sorted(band_counts), [band_counts[x] for x in sorted(band_counts)])
        mode = _weighted(rng, modes, mode_weights)
        family = font_for(language, split)
        plan = make_sample_plan(i, language, n_lines, split, family=family,
                                font_size=26, mode=mode)
        # Stable family bucket for cluster-aware final Bootstrap.
        plan["template_family"] = f"natural-{split}-{language}-{n_lines}-{mode}"
        plan["attempt_index"] = i
        plan["attempt_seed"] = _stream_seed(seed, split, i, "content")
        plans.append(plan)
    payload = {
        "schema": "hd.r010.natural_plan.v1", "split": split,
        "seed": seed, "attempts": n_attempts, "plans": plans,
        "content_plan_note": ("language/line-count weights use Real-Fit aggregate counts; "
                              "the same content plan is reused across G0/G1/G2"),
        "generated_utc": datetime.now(timezone.utc).isoformat(),
    }
    if out_path:
        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
                            encoding="utf-8", newline="\n")
    return payload


def _g0_layout():
    return {"width": 900, "height": 360, "font_size": 26, "font_style": "normal",
            "line_spacing": 1.6, "paragraph_gap": 18.0, "letter_spacing": 0.0,
            "padding_x": 28, "padding_y": 24, "alignment": "left", "dpi": 150,
            "background": [255, 255, 255], "foreground": [0, 0, 0],
            "context_pad": 0, "rotation_deg": 0.0}


def _g1_layout(plan, profile, layout_rng):
    """G1: calibrate layout geometry/typography from Real-Fit conditional quantiles."""
    n = int(plan["line_count"])
    cond = profile["conditional_by_band"].get(str(n))
    if not cond or not cond.get("width_px"):
        cond = profile["conditional_by_band"].get("2")
    # Preserve the empirical joint relation among width, height and glyph size:
    # choose one real conditional row instead of combining three independent
    # marginal quantiles (which produced impossible high-font/short-box pairs).
    count = min(len(cond["width_px"]), len(cond["height_px"]),
                len(cond["effective_char_height_px"]))
    chosen = layout_rng.randrange(count)
    width = int(round(float(cond["width_px"][chosen])))
    height = int(round(float(cond["height_px"][chosen])))
    eff = float(cond["effective_char_height_px"][chosen])
    width = max(120, width)
    height = max(32, height)
    font_size = max(11, min(48, int(round(eff / 0.95))))
    padding_x = 4
    padding_y = 3
    paragraph_gap = max(1.0, min(6.0, font_size * .25))
    if n > 1:
        usable = max(8.0, height - 2 * padding_y - font_size * .98 - (n - 1) * paragraph_gap)
        line_spacing = max(1.02, min(1.9, usable / ((n - 1) * font_size + 1e-9)))
    else:
        line_spacing = 1.2
    return {"width": width, "height": height, "font_size": font_size,
            "font_style": "normal", "line_spacing": line_spacing,
            "paragraph_gap": paragraph_gap, "letter_spacing": 0.0,
            "padding_x": padding_x, "padding_y": padding_y, "alignment": "left",
            "dpi": 150, "background": [252, 251, 247], "foreground": [18, 18, 18],
            "context_pad": 0, "rotation_deg": 0.0}


def _g2_layout(plan, profile, layout_rng, tone_rng):
    """G2: keep G1 geometry and calibrate only the foreground/background tone range."""
    layout = _g1_layout(plan, profile, layout_rng)
    values = profile.get("contrast_values") or []
    target = _quantile(values, tone_rng.random()) if values else .30
    target = max(.20, min(.40, float(target)))
    # Real contrast values span 0.46..1.0 after the corrected uint16 gray
    # conversion.  A white background and a foreground selected from the target
    # contrast realize the full range without an arbitrary dark-text clamp.
    target = max(.20, min(1.0, float(target)))
    foreground = max(0, min(255, int(round(255 * (1.0 - target)))))
    layout["background"] = [255, 255, 255]
    layout["foreground"] = [foreground, foreground, foreground]
    return layout


def generate_natural(split: str, version: str, profile: dict, plans: dict, out_dir: Path,
                     *, root: Path, seed: int = NATURAL_SEED):
    out_dir = Path(out_dir)
    images = out_dir / "images"
    images.mkdir(parents=True, exist_ok=True)
    manifest_binding = f"r010-{split}-{version}"
    records = []
    failures = []
    start = time.perf_counter_ns()
    for plan in plans["plans"]:
        i = int(plan["attempt_index"])
        layout_rng = random.Random(_stream_seed(seed, split, i, "layout"))
        tone_rng = random.Random(_stream_seed(seed, split, i, "tone"))
        if version == "G0":
            layout = _g0_layout()
            degradations = []
        elif version == "G1":
            layout = _g1_layout(plan, profile, layout_rng)
            degradations = []
        elif version == "G2":
            layout = _g2_layout(plan, profile, layout_rng, tone_rng)
            degradations = []
        else:
            raise ValueError("natural generator version not yet implemented: " + version)
        key = f"natural-{split}-{i:04d}"
        path = images / f"{key}.png"
        attempt_start = time.perf_counter_ns()
        try:
            record = render_plan(
                plan, path, seed=int(plan.get("attempt_seed", 0)), split=split,
                sample_key=key, generator_version=version,
                manifest_binding=manifest_binding, layout=layout,
                degradations=degradations)
            record["screen"] = screen_image(path, root)
            record["attempt"] = i
            record["generation_time_ms"] = (time.perf_counter_ns() - attempt_start) / 1e6
        except Exception as exc:
            failures.append({"attempt": i, "error": type(exc).__name__,
                             "message": str(exc)[:300]})
            records.append({
                "sample_key": key, "generator_version": version, "split": split,
                "attempt": i, "quality_status": "generation_failed",
                "failure_reason": type(exc).__name__, "positive_or_negative": "positive",
                "language": plan.get("language"), "line_count": plan.get("line_count"),
                "template_family": plan.get("template_family"),
                "image_file_sha256": None, "pixel_sha256": None,
                "screen": {"code": "UNKNOWN", "reason": "generation_failed"},
            })
            continue
        records.append(record)
        if record["quality_status"] != "valid":
            failures.append({"attempt": i, "error": record["failure_reason"],
                             "sample_key": key})
    elapsed_ms = (time.perf_counter_ns() - start) / 1e6
    manifest_sha = write_manifest(records, out_dir / "manifest.jsonl")
    summary = {
        "schema": "hd.r010.natural.manifest.v1", "split": split,
        "generator_version": version, "attempts": len(plans["plans"]),
        "generated": sum(r.get("image_file_sha256") is not None for r in records),
        "valid_positives": sum(r.get("quality_status") == "valid" for r in records),
        "quality_failed": sum(r.get("quality_status") == "failed" for r in records),
        "generation_failed": sum(r.get("quality_status") == "generation_failed" for r in records),
        "entered_c5": sum((r.get("screen") or {}).get("code") == "C5" for r in records),
        "screen": dict(Counter((r.get("screen") or {}).get("code") for r in records)),
        "rejected_or_other": sum((r.get("screen") or {}).get("code") != "C5" for r in records),
        "generation_time_ms_total": elapsed_ms,
        "generation_time_ms_per_attempt": elapsed_ms / max(1, len(plans["plans"])),
        "manifest_sha256": manifest_sha, "source_code_sha": source_code_sha(),
        "failures": failures[:100], "failure_count": len(failures),
        "screen_filter": "frozen R008 screen.classify on CPU; no model inference",
        "generated_utc": datetime.now(timezone.utc).isoformat(),
    }
    (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
                                           encoding="utf-8", newline="\n")
    return summary
