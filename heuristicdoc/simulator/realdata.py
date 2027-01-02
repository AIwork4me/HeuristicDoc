"""Allowed real-data loading, frozen source split and Real-Fit profiling.

Only Z+Adapt are admitted.  The split uses source, page and duplicate crop pixel
relations; it intentionally does not open Real-Audit images or quality results.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import random
import statistics
import unicodedata

import numpy as np
from PIL import Image

from .features import CORE_CONTINUOUS, SUPPLEMENTAL, extract_features
from .render import source_code_sha
from .schema import sha256_bytes, sha256_json

_LOCAL_APP_ROOT = Path(os.environ.get("LOCALAPPDATA") or
                       (Path.home() / "AppData" / "Local")) / "HeuristicDoc"
DEFAULT_R009_STATE = Path(os.environ.get(
    "R010_R009_STATE", str(_LOCAL_APP_ROOT / "r009-state")))
DEFAULT_R008_PRIVATE = Path(os.environ.get(
    "R010_R008_PRIVATE", str(_LOCAL_APP_ROOT / "r008-run-04")))
DEFAULT_R010_STATE = Path(os.environ.get(
    "R010_STATE", str(_LOCAL_APP_ROOT / "r010-state")))
SPLIT_SEED = 20270102


def read_jsonl(path):
    return [json.loads(x) for x in Path(path).read_text("utf-8-sig").splitlines() if x.strip()]


def _json(path):
    return json.loads(Path(path).read_text("utf-8-sig"))


def _sha_file(path):
    return sha256_bytes(Path(path).read_bytes())


class UnionFind:
    def __init__(self):
        self.parent = {}

    def add(self, x):
        self.parent.setdefault(x, x)

    def find(self, x):
        self.add(x)
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[rb] = ra


def make_real_split(state: Path, *, seed: int = SPLIT_SEED, r009_state: Path | None = None):
    state = Path(state)
    r009_state = Path(r009_state or DEFAULT_R009_STATE)
    work = [r for r in read_jsonl(r009_state / "index" / "c5_work.jsonl")
            if r.get("group") in ("Z", "Adapt")]
    refs = {r["slot"]: r for r in read_jsonl(r009_state / "index" / "c5_reference_private.jsonl")}
    # Connect sources sharing a crop pixel hash, a page, or a source occurrence.
    uf = UnionFind()
    by_crop = defaultdict(set)
    by_page = defaultdict(set)
    for row in work:
        uf.add(row["source"])
        by_crop[row["crop_sha256"]].add(row["source"])
        by_page[row["page"]].add(row["source"])
    duplicate_hash_groups = 0
    for values in list(by_crop.values()) + list(by_page.values()):
        values = sorted(values)
        if len(values) > 1:
            duplicate_hash_groups += 1
            for other in values[1:]:
                uf.union(values[0], other)
    components = defaultdict(list)
    for source in uf.parent:
        components[uf.find(source)].append(source)
    # Assign whole components within each original group; never split a source.
    groups = defaultdict(list)
    for root, sources in components.items():
        group = next(r["group"] for r in work if r["source"] == sources[0])
        groups[group].append(sorted(sources))
    fit_sources, audit_sources = set(), set()
    rng = random.Random(seed)
    assignment = {}
    for group in sorted(groups):
        comps = sorted(groups[group], key=lambda xs: hashlib.sha256(
            (str(seed) + "|" + group + "|" + "|".join(xs)).encode()).hexdigest())
        total = sum(len(x) for x in comps)
        target = max(1, min(total - 1, round(total * .70))) if total >= 2 else total
        chosen = 0
        for sources in comps:
            if chosen + len(sources) <= target:
                for s in sources:
                    fit_sources.add(s)
                    assignment[s] = "real_fit"
                chosen += len(sources)
            else:
                for s in sources:
                    audit_sources.add(s)
                    assignment[s] = "real_audit"
    rows = []
    for row in work:
        ref = refs.get(row["slot"], {})
        rows.append({
            "slot": row["slot"], "page": row["page"], "source": row["source"],
            "group": row["group"], "image": row["image"], "width": row["width"],
            "height": row["height"], "crop_sha256": row["crop_sha256"],
            "split": assignment[row["source"]],
            "reference_state": ref.get("reference_state"),
            "reference_reason": ref.get("reference_reason"),
        })
    rows.sort(key=lambda r: (r["split"], r["group"], r["slot"]))
    manifest = {
        "schema": "hd.r010.real_split.v1", "seed": seed,
        "parent_group_scope": ["Z", "Adapt"],
        "allowed_groups": ["Z", "Adapt"],
        "selection_algorithm": (
            "source-level connected components from shared page, shared C5 crop pixel hash, "
            "and same source; whole components were assigned within original group to "
            "approximately 70% Real-Fit / 30% Real-Audit using seed 20270102. "
            "Real-Audit was not opened for image features or quality."),
        "rows": rows,
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "source_code_sha": source_code_sha(),
    }
    private_path = state / "data" / "real_split_manifest.json"
    private_path.parent.mkdir(parents=True, exist_ok=True)
    private_path.write_text(json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
                            encoding="utf-8", newline="\n")
    manifest_sha = _sha_file(private_path)
    summary = real_split_summary(rows, seed)
    summary["manifest_sha256"] = manifest_sha
    summary["created_utc"] = manifest["generated_utc"]
    summary["seed"] = seed
    lock = {"schema": "hd.r010.split_lock.v1", "manifest_sha256": manifest_sha,
            "seed": seed, "created_utc": manifest["generated_utc"],
            "source_code_sha": source_code_sha(), "scope": "Z+Adapt only",
            "real_audit_opened": False}
    lock_path = state / "data" / "split_lock.json"
    lock_path.write_text(json.dumps(lock, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
                         encoding="utf-8", newline="\n")
    summary["split_lock_sha256"] = _sha_file(lock_path)
    (state / "data" / "split_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8", newline="\n")
    return summary, manifest


def real_split_summary(rows, seed=SPLIT_SEED):
    out = {"scope": "Z+Adapt; previously exposed data with a newly locked internal audit split",
           "seed": seed, "splits": {}, "total": {}}
    for split in ("real_fit", "real_audit"):
        subset = [r for r in rows if r["split"] == split]
        q = [r for r in subset if r["reference_state"] == "accept"]
        out["splits"][split] = {
            "N": len(subset), "Q": len(q), "sources": len({r["source"] for r in subset}),
            "Q_sources": len({r["source"] for r in q}),
            "pages": len({r["page"] for r in subset}),
            "groups": {g: {"N": sum(r["group"] == g for r in subset),
                           "Q": sum(r["group"] == g for r in q),
                           "sources": len({r["source"] for r in subset if r["group"] == g})}
                       for g in ("Z", "Adapt")},
        }
    total_n = len(rows)
    total_q = sum(r["reference_state"] == "accept" for r in rows)
    total_s = len({r["source"] for r in rows})
    fit_s = out["splits"]["real_fit"]["sources"]
    fit_q = out["splits"]["real_fit"]["Q"]
    out["total"] = {"N": total_n, "Q": total_q, "sources": total_s,
                    "fit_source_share": fit_s / total_s if total_s else None,
                    "fit_q_share": fit_q / total_q if total_q else None,
                    "fit_slot_share": out["splits"]["real_fit"]["N"] / total_n if total_n else None}
    return out


def load_split_manifest(state: Path):
    return _json(Path(state) / "data" / "real_split_manifest.json")


def load_reference_rows(r009_state: Path | None = None):
    r009_state = Path(r009_state or DEFAULT_R009_STATE)
    return read_jsonl(r009_state / "index" / "c5_reference_private.jsonl")


def _language(text):
    cjk = any("\u3400" <= ch <= "\u9fff" or "\uf900" <= ch <= "\ufaff" for ch in text)
    latin = any(ch.isascii() and ch.isalpha() for ch in text)
    if cjk and latin:
        return "mixed"
    if cjk:
        return "zh"
    if latin:
        return "en"
    return "other"


def _text_stats(refs):
    q = [r for r in refs if r.get("reference_state") == "accept" and r.get("gt")]
    langs = Counter(_language(r["gt"]) for r in q)
    cats = Counter()
    chars = 0
    nl = spaces = digits = punct = symbols = special = 0
    lengths = []
    for row in q:
        text = row["gt"]
        lengths.append(len(text))
        chars += len(text)
        nl += text.count("\n")
        spaces += sum(ch.isspace() and ch != "\n" for ch in text)
        digits += sum(ch.isdigit() for ch in text)
        punct += sum(unicodedata.category(ch)[0] == "P" for ch in text)
        symbols += sum(unicodedata.category(ch)[0] == "S" for ch in text)
        special += sum(unicodedata.category(ch) in ("So", "Sm", "Sk") for ch in text)
    return {
        "q_n": len(q), "language_counts": dict(langs),
        "language_share": {k: v / len(q) if q else None for k, v in langs.items()},
        "length_q": {"n": len(lengths), "p25": _percentile(lengths, .25),
                     "p50": _percentile(lengths, .50), "p75": _percentile(lengths, .75),
                     "p95": _percentile(lengths, .95), "min": min(lengths) if lengths else None,
                     "max": max(lengths) if lengths else None},
        "char_rates": {"newline": nl / chars if chars else None,
                       "space": spaces / chars if chars else None,
                       "digit": digits / chars if chars else None,
                       "punctuation": punct / chars if chars else None,
                       "symbol": symbols / chars if chars else None,
                       "special": special / chars if chars else None},
        "denominator_chars": chars,
    }


def _percentile(values, frac):
    vals = sorted(float(v) for v in values)
    if not vals:
        return None
    pos = (len(vals) - 1) * frac
    lo, hi = int(pos), min(len(vals) - 1, int(pos) + 1)
    return vals[lo] + (vals[hi] - vals[lo]) * (pos - lo)


def make_real_fit_features(state: Path, *, r009_state: Path | None = None):
    state = Path(state)
    r009_state = Path(r009_state or DEFAULT_R009_STATE)
    split = load_split_manifest(state)
    refs = {r["slot"]: r for r in load_reference_rows(r009_state)}
    version = _sha_file(state / "data" / "real_split_manifest.json")
    rows = []
    for row in split["rows"]:
        if row["split"] != "real_fit":
            continue
        path = r009_state / "index" / "crops" / row["image"]
        with Image.open(path) as image:
            feat = extract_features(image.convert("RGB"))
        feat["slot"] = row["slot"]
        feat["source"] = row["source"]
        feat["group"] = row["group"]
        feat["split"] = row["split"]
        feat["crop_sha256"] = row["crop_sha256"]
        ref = refs.get(row["slot"]) or {}
        if ref.get("reference_state") == "accept" and isinstance(ref.get("gt"), str):
            feat["language"] = _language(ref["gt"])
            feat["logical_len"] = len(ref["gt"])
            feat["reference_state"] = "accept"
        else:
            feat["language"] = None
            feat["logical_len"] = None
            feat["reference_state"] = ref.get("reference_state")
        rows.append(feat)
    q_text = _text_stats([refs[row["slot"]] for row in split["rows"]
                          if row["split"] == "real_fit" and row["slot"] in refs])
    out = {"schema": "hd.r010.real_fit_features.v1", "split_manifest_sha256": version,
           "rows": rows, "text_stats": q_text}
    path = state / "data" / "real_fit_features.json"
    path.write_text(json.dumps(out, ensure_ascii=False, sort_keys=True), encoding="utf-8", newline="\n")
    return out


def profile_real(state: Path):
    state = Path(state)
    data = _json(state / "data" / "real_fit_features.json")
    rows = data["rows"]
    bands = {}
    for n in (2, 3, 4):
        subset = [r for r in rows if int(r["ink_band_count"]) == n]
        bands[str(n)] = {
            "n": len(subset),
            "width_px": [float(r["width_px"]) for r in subset],
            "height_px": [float(r["height_px"]) for r in subset],
            "aspect_ratio": [float(r["aspect_ratio"]) for r in subset],
            "effective_char_height_px": [float(r["effective_char_height_px"]) for r in subset],
            "line_gap_ratio": [float(r["line_gap_ratio"]) for r in subset],
        }
    stat_keys = ["width_px", "height_px", "aspect_ratio", "ink_ratio",
                 "effective_char_height_px", "line_gap_ratio", "lr_whitespace_ratio",
                 "tb_whitespace_ratio", "contrast", "char_density_proxy"] + list(SUPPLEMENTAL)
    summary = {}
    for key in stat_keys:
        vals = [r[key] for r in rows]
        summary[key] = {"n": len(vals), "p5": _percentile(vals, .05),
                        "p25": _percentile(vals, .25), "p50": _percentile(vals, .50),
                        "p75": _percentile(vals, .75), "p95": _percentile(vals, .95)}
    profile = {
        "schema": "hd.r010.real_fit_profile.v1",
        "split_manifest_sha256": data["split_manifest_sha256"],
        "n": len(rows), "sources": len({r["source"] for r in rows}),
        "band_counts": dict(Counter(int(r["ink_band_count"]) for r in rows)),
        "core_summary": summary, "conditional_by_band": bands,
        "text_stats": data["text_stats"],
        "contrast_values": sorted(float(r["contrast"]) for r in rows),
        "note": "Aggregate-only Real-Fit profile; Real-Audit not opened.",
    }
    (state / "data" / "real_fit_profile.json").write_text(
        json.dumps(profile, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8", newline="\n")
    return profile
