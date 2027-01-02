"""Frozen quantile bins, distribution distances and cluster resampling."""
from __future__ import annotations

from collections import Counter, defaultdict
import math
import random

import numpy as np
from scipy import stats

from .features import CORE_CATEGORICAL, CORE_COMPONENT, CORE_CONTINUOUS, CORE_KEYS, SUPPLEMENTAL

JOINT_PAIRS = (
    ("effective_char_height_px", "aspect_ratio"),
    ("ink_band_count", "ink_ratio"),
    ("line_gap_ratio", "effective_char_height_px"),
    ("aspect_ratio", "lr_whitespace_ratio"),
    ("language", "logical_len"),
)
PAIR_BY_CRITERION = (
    ("effective_char_height_px", "aspect_ratio"),
    ("ink_band_count", "ink_ratio"),
    ("line_gap_ratio", "effective_char_height_px"),
    ("aspect_ratio", "lr_whitespace_ratio"),
)


def _q(values, frac):
    values = sorted(float(x) for x in values)
    if not values:
        return None
    pos = (len(values) - 1) * frac
    lo, hi = int(math.floor(pos)), int(math.ceil(pos))
    return values[lo] + (values[hi] - values[lo]) * (pos - lo)


def summary(values):
    vals = [float(x) for x in values]
    return {"n": len(vals), "p5": _q(vals, .05), "p25": _q(vals, .25),
            "p50": _q(vals, .50), "p75": _q(vals, .75), "p95": _q(vals, .95),
            "mean": sum(vals) / len(vals) if vals else None,
            "min": min(vals) if vals else None, "max": max(vals) if vals else None}


def _internal_quintiles(values):
    vals = [float(x) for x in values]
    edges = sorted(set(float(x) for x in np.quantile(vals, [.2, .4, .6, .8]))) if vals else []
    if not edges:
        edges = []
    return edges


def freeze_spec(real_features):
    """Freeze Real-Fit quantile bins and fallback scales before any G version."""
    spec = {"schema": "hd.r010.distribution_spec.v1", "continuous": {}, "band_categories": [],
            "component_area_edges": [], "source": "Real-Fit only"}
    for key in CORE_CONTINUOUS:
        vals = [r[key] for r in real_features]
        s = summary(vals)
        iqr = (s["p75"] - s["p25"]) if s["p75"] is not None and s["p25"] is not None else 0.0
        fallback = max((s["p95"] - s["p5"]) if s["p95"] is not None and s["p5"] is not None else 0.0, 1.0)
        spec["continuous"][key] = {
            "edges": _internal_quintiles(vals), "summary": s,
            "iqr": iqr, "scale": iqr if iqr > 0 else fallback,
            "scale_source": "Real-Fit IQR" if iqr > 0 else "predeclared fallback max(P95-P5,1.0)",
            "min": s["min"], "max": s["max"], "n": len(vals),
        }
    spec["band_categories"] = sorted({int(r["ink_band_count"]) for r in real_features})
    areas = [a for r in real_features for a in r.get("component_size_distribution", [])]
    spec["component_area_edges"] = _internal_quintiles(areas) if areas else []
    spec["component_area_summary"] = summary(areas)
    for key in SUPPLEMENTAL:
        if key in ("edge_clipped", "skew_proxy", "blur_proxy", "noise_proxy",
                   "background_nonuniformity", "line_width_relative", "normalized_content_width"):
            vals = [r[key] for r in real_features]
            spec.setdefault("supplemental", {})[key] = summary(vals)
    # Language/length summaries are aggregate-only Q-range statistics.
    lang = Counter(r.get("language") for r in real_features if r.get("language") is not None)
    spec["language_counts"] = dict(lang)
    spec["language_categories"] = sorted(set(lang) | {"zh", "en", "mixed", "other"})
    lengths = [r.get("logical_len", 0) for r in real_features if r.get("logical_len")]
    spec["logical_len_summary"] = summary(lengths) if lengths else None
    return spec


def _hist(values, edges):
    vals = np.asarray([float(v) for v in values], dtype=float)
    boundaries = np.asarray([-np.inf] + list(edges) + [np.inf], dtype=float)
    counts = np.histogram(vals, bins=boundaries)[0] if vals.size else np.zeros(len(boundaries) - 1)
    total = int(counts.sum())
    return [float(x) / total if total else 0.0 for x in counts]


def _categorical_hist(values, categories):
    counts = Counter(values)
    total = sum(counts.values())
    return [counts.get(cat, 0) / total if total else 0.0 for cat in categories]


def tv(p, q):
    return 0.5 * sum(abs(float(a) - float(b)) for a, b in zip(p, q))


def js(p, q):
    """Jensen-Shannon divergence with natural log, bounded by ln(2)."""
    value = 0.0
    for a, b in zip(p, q):
        a, b = float(a), float(b)
        m = (a + b) / 2.0
        if a > 0:
            value += .5 * a * math.log(a / m)
        if b > 0:
            value += .5 * b * math.log(b / m)
    return max(0.0, value)


def _component_hist(rows, edges):
    vals = [a for r in rows for a in r.get("component_size_distribution", [])]
    return _hist(vals, edges)


def _joint_hist(rows, xkey, ykey, spec):
    def values_for(key):
        return [r[key] for r in rows]

    if xkey == "language":
        xcats = sorted(set(values_for("language")))
    elif xkey in CORE_CATEGORICAL:
        xcats = spec.get("band_categories", sorted(set(values_for(xkey))))
    else:
        xedges = spec["continuous"][xkey]["edges"]
    if ykey == "logical_len":
        yedges = spec.get("logical_len_summary") and [spec["logical_len_summary"][k] for k in ("p25", "p50", "p75")]
        yvals = [r.get("logical_len", 0) for r in rows]
    elif ykey in CORE_CATEGORICAL:
        ycats = spec.get("band_categories", sorted(set(values_for(ykey))))
    elif ykey in CORE_CONTINUOUS:
        yedges = spec["continuous"][ykey]["edges"]
        yvals = values_for(ykey)
    else:
        ycats = sorted(set(values_for(ykey)))
    # Normalize to discrete bins.
    def bins(vals, key):
        if key == "language":
            cats = sorted(set(vals))
            return [(vals_count / len(vals) if vals else 0.0) for vals_count in
                    [vals.count(c) for c in cats]], cats
        if key in CORE_CATEGORICAL:
            cats = spec.get("band_categories") or sorted(set(vals))
            return [(vals.count(c) / len(vals) if vals else 0.0) for c in cats], cats
        if key == "logical_len":
            edges = [spec["logical_len_summary"][k] for k in ("p25", "p50", "p75")] if spec.get("logical_len_summary") else []
            return _hist(vals, sorted(set(edges))), None
        return _hist(vals, spec["continuous"][key]["edges"]), None
    xvals = values_for(xkey)
    yvals = values_for("logical_len") if ykey == "logical_len" else values_for(ykey)
    if xkey == "language":
        xlabels = list(spec.get("language_categories") or ["zh", "en", "mixed", "other"])
        xi = {v: i for i, v in enumerate(xlabels)}
    elif xkey in CORE_CATEGORICAL:
        xlabels = spec.get("band_categories") or sorted(set(xvals))
        xi = {v: i for i, v in enumerate(xlabels)}
    else:
        xedges = [-np.inf] + list(spec["continuous"][xkey]["edges"]) + [np.inf]
        xi = None
    if ykey == "logical_len":
        yedges = ([-np.inf] + sorted(set([spec["logical_len_summary"][k] for k in ("p25", "p50", "p75")])) + [np.inf]
                  if spec.get("logical_len_summary") else [-np.inf, np.inf])
        yi = None
    elif ykey in CORE_CATEGORICAL:
        ylabels = spec.get("band_categories") or sorted(set(yvals))
        yi = {v: i for i, v in enumerate(ylabels)}
    else:
        yedges = [-np.inf] + list(spec["continuous"][ykey]["edges"]) + [np.inf]
        yi = None
    xbins = np.digitize(vals := np.asarray([float(x) for x in (xvals if xkey != "language" else [0])]), xedges) if xkey not in ("language",) and xkey not in CORE_CATEGORICAL else None
    if xkey == "language":
        xidx = [xi[v] for v in xvals]
    elif xkey in CORE_CATEGORICAL:
        xidx = [xi[v] for v in xvals]
    else:
        xidx = [int(x) for x in np.digitize(np.asarray(xvals, dtype=float), xedges)]
    if ykey == "logical_len" or ykey not in CORE_CATEGORICAL:
        yidx = [int(y) for y in np.digitize(np.asarray(yvals, dtype=float), yedges)]
    else:
        yidx = [yi[v] for v in yvals]
    nx = len(xlabels) if xkey == "language" or xkey in CORE_CATEGORICAL else len(xedges) + 1
    ny = len(ylabels) if ykey in CORE_CATEGORICAL else len(yedges) + 1
    matrix = np.zeros((nx, ny), dtype=float)
    for a, b in zip(xidx, yidx):
        matrix[a, b] += 1
    if matrix.sum():
        matrix /= matrix.sum()
    return matrix.ravel().tolist()


def _tv_matrix(p, q):
    return 0.5 * float(np.abs(np.asarray(p) - np.asarray(q)).sum())


def feature_distance(real_rows, synth_rows, spec, *, include_language_joint=True):
    out = {"n_real": len(real_rows), "n_synth": len(synth_rows), "features": {}, "joint": {}}
    core_tv = {}
    support_missing = 0
    for key in CORE_CONTINUOUS:
        rraw = [r.get(key) for r in real_rows]
        sraw = [r.get(key) for r in synth_rows]
        rv = [v for v in rraw if isinstance(v, (int, float)) and math.isfinite(float(v))]
        sv = [v for v in sraw if isinstance(v, (int, float)) and math.isfinite(float(v))]
        sp = spec["continuous"][key]
        p, q = _hist(rv, sp["edges"]), _hist(sv, sp["edges"])
        tvv = tv(p, q)
        core_tv[key] = tvv
        ks = float(stats.ks_2samp(rv, sv).statistic) if rv and sv else None
        wd = float(stats.wasserstein_distance(rv, sv)) if rv and sv else None
        outside = sum(1 for v in sv if v < sp["min"] or v > sp["max"]) if sp["min"] is not None else 0
        missing_bins = sum(1 for pi, qi in zip(p, q) if pi >= .05 and qi == 0)
        support_missing += missing_bins
        out["features"][key] = {
            "kind": "continuous", "real_percentiles": sp["summary"],
            "synth_percentiles": summary(sv), "ks": ks,
            "wasserstein": wd, "wasserstein_normalized": wd / sp["scale"] if wd is not None else None,
            "scale": sp["scale"], "scale_source": sp["scale_source"],
            "real_bins": p, "synth_bins": q, "tv": tvv, "js": js(p, q),
            "support_outside_synth": outside, "support_missing_bins_real_ge_5pct": missing_bins,
            "missing_real": sum(v is None for v in rraw),
            "missing_synth": sum(v is None for v in sraw),
        }
    cats = sorted(set(spec.get("band_categories", [])) |
                  {int(r["ink_band_count"]) for r in real_rows + synth_rows})
    p = _categorical_hist([int(r["ink_band_count"]) for r in real_rows], cats)
    q = _categorical_hist([int(r["ink_band_count"]) for r in synth_rows], cats)
    core_tv["ink_band_count"] = tv(p, q)
    support_missing += sum(1 for pi, qi in zip(p, q) if pi >= .05 and qi == 0)
    out["features"]["ink_band_count"] = {
        "kind": "categorical", "categories": cats, "real_bins": p, "synth_bins": q,
        "tv": tv(p, q), "js": js(p, q),
        "real_counts": dict(Counter(int(r["ink_band_count"]) for r in real_rows)),
        "synth_counts": dict(Counter(int(r["ink_band_count"]) for r in synth_rows)),
        "support_missing_bins_real_ge_5pct": sum(1 for pi, qi in zip(p, q) if pi >= .05 and qi == 0),
    }
    p = _component_hist(real_rows, spec["component_area_edges"])
    q = _component_hist(synth_rows, spec["component_area_edges"])
    core_tv[CORE_COMPONENT] = tv(p, q)
    out["features"][CORE_COMPONENT] = {
        "kind": "component_histogram", "area_edges": spec["component_area_edges"],
        "real_bins": p, "synth_bins": q, "tv": tv(p, q), "js": js(p, q),
        "real_component_count": sum(len(r.get("component_size_distribution", [])) for r in real_rows),
        "synth_component_count": sum(len(r.get("component_size_distribution", [])) for r in synth_rows),
    }
    out["core_tv"] = core_tv
    valid_core = [float(v) for v in core_tv.values() if v is not None]
    out["mean_core_tv"] = sum(valid_core) / len(valid_core) if valid_core else None
    out["max_core_tv"] = max(valid_core) if valid_core else None
    out["support_missing_bins"] = support_missing
    # Joint feature comparison, including the specified language x text-length pair.
    joint_tv = {}
    for xkey, ykey in JOINT_PAIRS[:4]:
        p = _joint_hist(real_rows, xkey, ykey, spec) if False else _joint_hist(real_rows, xkey, ykey, spec)
        q = _joint_hist(synth_rows, xkey, ykey, spec) if False else _joint_hist(synth_rows, xkey, ykey, spec)
        joint_tv[f"{xkey}__x__{ykey}"] = _tv_matrix(p, q)
    # Language x logical length uses frozen Q-range quantile edges when available.
    lang_spec = dict(spec)
    if not lang_spec.get("logical_len_summary"):
        lang_spec["logical_len_summary"] = {"p25": 0.0, "p50": 0.0, "p75": 0.0}
    if include_language_joint:
        p = _joint_hist(real_rows, "language", "logical_len", lang_spec)
        q = _joint_hist(synth_rows, "language", "logical_len", lang_spec)
        joint_tv["language__x__logical_len"] = _tv_matrix(p, q)
    out["joint_tv"] = joint_tv
    out["max_joint_tv"] = max(joint_tv.values()) if joint_tv else None
    return out


def real_to_real_baseline(features, spec, *, splits=100, seed=20270103, max_n=None):
    """Repeated source-disjoint, equal-size splits within Real-Fit."""
    by_source = defaultdict(list)
    for row in features:
        by_source[str(row["source"])].append(row)
    sources = sorted(by_source)
    rng = random.Random(seed)
    runs = []
    if len(sources) < 2:
        return {"runs": 0, "reason": "fewer_than_two_sources", "median": None}
    for _ in range(splits):
        shuffled = list(sources)
        rng.shuffle(shuffled)
        cut = len(shuffled) // 2
        left_sources, right_sources = shuffled[:cut], shuffled[cut:]
        left = [r for s in left_sources for r in by_source[s]]
        right = [r for s in right_sources for r in by_source[s]]
        n = min(len(left), len(right))
        if max_n:
            n = min(n, max_n)
        if n < 2:
            continue
        left_s = rng.sample(left, n)
        right_s = rng.sample(right, n)
        dist = feature_distance(left_s, right_s, spec, include_language_joint=False)
        runs.append({"mean_core_tv": dist["mean_core_tv"],
                     "max_joint_tv": dist["max_joint_tv"],
                     "core_tv": dist["core_tv"]})
    if not runs:
        return {"runs": 0, "reason": "no_comparable_splits", "median": None}

    def q(values, frac):
        return _q(values, frac)
    return {
        "runs": len(runs), "seed": seed, "splits_requested": splits,
        "sources": len(sources), "equal_sample_note": "equal n per side within each split",
        "median": {
            "mean_core_tv": q([r["mean_core_tv"] for r in runs], .5),
            "max_joint_tv": q([r["max_joint_tv"] for r in runs], .5),
        },
        "p95": {
            "mean_core_tv": q([r["mean_core_tv"] for r in runs], .95),
            "max_joint_tv": q([r["max_joint_tv"] for r in runs], .95),
        },
        "per_feature_median": {
            key: q([r["core_tv"][key] for r in runs], .5) for key in CORE_KEYS
        },
        "per_feature_p95": {
            key: q([r["core_tv"][key] for r in runs], .95) for key in CORE_KEYS
        },
        "insufficient_features": [k for k in CORE_KEYS
                                  if not any(k in r["core_tv"] for r in runs)],
    }


def select_generator(candidates, order=("G0", "G1", "G2")):
    """Pre-registered selection: hard quality, mean TV, joint TV, support, cost, earlier."""
    rows = []
    for name in order:
        item = candidates.get(name)
        if not item:
            continue
        quality = item.get("hard_quality_all_pass", False)
        mean_tv = item.get("mean_core_tv")
        joint = item.get("max_joint_tv")
        missing = item.get("support_missing_bins", 10**9)
        cost = item.get("generation_cost_ms", float("inf"))
        rank = (0 if quality else 1,
                float("inf") if mean_tv is None else mean_tv,
                float("inf") if joint is None else joint,
                missing, cost, order.index(name))
        rows.append((rank, name, {
            "hard_quality_all_pass": quality, "mean_core_tv": mean_tv,
            "max_joint_tv": joint, "support_missing_bins": missing,
            "generation_cost_ms": cost,
        }))
    if not rows:
        return None, []
    rows.sort(key=lambda x: x[0])
    return rows[0][1], [{"name": name, **values, "rank": list(rank)} for rank, name, values in rows]


def cluster_bootstrap(real_rows, synth_rows, spec, *, draws=2000, seed=20270104,
                      max_rows=500):
    """Cluster-resampled distribution distance.

    Real clusters are private source keys; synthetic clusters are template
    families.  Each draw resamples clusters with replacement and uses equal
    sample counts (at most max_rows) to avoid comparing sample-size noise.
    """
    rng = random.Random(seed)
    real_clusters = defaultdict(list)
    synth_clusters = defaultdict(list)
    for row in real_rows:
        real_clusters[str(row["source"])].append(row)
    for row in synth_rows:
        synth_clusters[str(row.get("template_family", row.get("sample_key", "unknown")))].append(row)
    r_names, s_names = sorted(real_clusters), sorted(synth_clusters)
    if not r_names or not s_names:
        return {"draws": draws, "seed": seed, "valid": 0, "invalid": draws,
                "reason": "empty_cluster_pool", "metrics": None}
    metrics = defaultdict(list)
    feature_series = defaultdict(list)
    joint_series = defaultdict(list)
    support_series = []
    invalid = 0
    for _ in range(draws):
        rsel = [rng.choice(r_names) for _ in range(len(r_names))]
        ssel = [rng.choice(s_names) for _ in range(len(s_names))]
        rp = [row for name in rsel for row in real_clusters[name]]
        sp = [row for name in ssel for row in synth_clusters[name]]
        n = min(len(rp), len(sp), max_rows)
        if len(r_names) < 2 or len(s_names) < 2 or n < 2:
            invalid += 1
            continue
        rp = rng.sample(rp, n)
        sp = rng.sample(sp, n)
        dist = feature_distance(rp, sp, spec, include_language_joint=False)
        # The language x logical-length pair uses Q-comparable rows only,
        # exactly as the development and holdout point estimates do.
        rq = [r for r in rp if r.get("language") is not None
              and r.get("logical_len") is not None]
        sq = [r for r in sp if r.get("language") is not None
              and r.get("logical_len") is not None]
        if rq and sq:
            p = _joint_hist(rq, "language", "logical_len", spec)
            q = _joint_hist(sq, "language", "logical_len", spec)
            dist["joint_tv"]["language__x__logical_len"] = _tv_matrix(p, q)
            dist["max_joint_tv"] = max(dist["joint_tv"].values())
        metrics["mean_core_tv"].append(dist["mean_core_tv"])
        metrics["max_core_tv"].append(dist["max_core_tv"])
        metrics["max_joint_tv"].append(dist["max_joint_tv"])
        support_series.append(dist.get("support_missing_bins"))
        for key, value in dist["core_tv"].items():
            if value is not None:
                feature_series[key].append(float(value))
        for key, value in dist["joint_tv"].items():
            if value is not None:
                joint_series[key].append(float(value))
    out = {}
    def summarize(vals):
        xs = sorted(vals)
        if not xs:
            return {"valid": 0, "invalid": draws, "ci95": None, "reason": "no_valid_draws"}
        def q(frac):
            pos = (len(xs) - 1) * frac
            lo, hi = int(pos), min(len(xs) - 1, int(pos) + 1)
            return xs[lo] + (xs[hi] - xs[lo]) * (pos - lo)
        return {"valid": len(xs), "invalid": draws - len(xs),
                "ci95": [q(.025), q(.975)], "mean": sum(xs) / len(xs)}
    for k, vals in metrics.items():
        out[k] = summarize(vals)
    out["feature_tv"] = {key: summarize(vals) for key, vals in sorted(feature_series.items())}
    out["joint_tv"] = {key: summarize(vals) for key, vals in sorted(joint_series.items())}
    out["support_missing_bins"] = summarize(support_series)
    return {"draws": draws, "seed": seed, "valid": sum(len(v) for v in metrics.values()) // max(1, len(metrics)),
            "invalid": invalid, "metrics": out, "real_clusters": len(r_names),
            "synth_clusters": len(s_names), "max_rows_per_side": max_rows}
