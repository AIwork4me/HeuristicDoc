"""R005 · dataset generation with the isolation the task demands.

Layout of ``runs/r005/<split>/``::

    images/<id>.png          the table crop (what the recogniser saw)
    inputs/<id>.json         {"otsl": "<fcel>…"} — the ONLY thing the algorithms may read next to the image
    inputs/manifest.json     ids only (no template, no fault type, no ground truth)
    judge/<id>.json          ground truth + fault records (judge side only)
    judge/manifest.json      ids, templates, fault types (judge side only)

The final check set can only be generated after the freeze: ``generate('final', …)`` refuses unless
the pre-registration file names a frozen commit that is an ancestor of HEAD and the caller passes
the explicit unlock. Development commands never read ``final/``.
"""
from __future__ import annotations

import hashlib
import json
import random
import subprocess
import time
from pathlib import Path

from scripts.r005 import faults, otsl, tsim

SPLITS = {"dev": 300, "challenge": 150, "final": 300}
SPLIT_SALT = {"dev": "heuristicdoc-r005-dev-v1", "challenge": "heuristicdoc-r005-challenge-v1", "final": "heuristicdoc-r005-final-v1"}
POLICY = {"p_clean": 0.25, "p_two": 0.2, "n_header": 1}
ROOT = Path(__file__).resolve().parents[2]
PREREG = ROOT / "config" / "r005" / "prereg.json"
UNLOCK_FINAL = "final-after-freeze"


class LockedSplit(PermissionError):
    pass


def _seed(split, index, purpose):
    """Per-split salt: the same (index, purpose) in another split is a different random stream."""
    return int.from_bytes(hashlib.sha256(f"{SPLIT_SALT[split]}|{index}|{purpose}".encode("utf8")).digest()[:8], "big")


def freeze_ok():
    """True when prereg.json names a frozen commit that is an ancestor of HEAD."""
    if not PREREG.is_file():
        return False, "no prereg.json"
    try:
        pre = json.loads(PREREG.read_text(encoding="utf8"))
        sha = pre["frozen"]["commit"]
    except (OSError, KeyError, ValueError, TypeError):
        return False, "prereg.json has no frozen commit yet"
    if not isinstance(sha, str) or len(sha) != 40:
        return False, "prereg.json has no frozen commit yet"
    try:
        subprocess.run(["git", "merge-base", "--is-ancestor", sha, "HEAD"], cwd=ROOT, check=True, capture_output=True)
    except subprocess.CalledProcessError:
        return False, "the frozen commit is not an ancestor of HEAD"
    return True, sha


def guard_final(split, unlock=None):
    if split != "final":
        return
    ok, why = freeze_ok()
    if not unlock or unlock != UNLOCK_FINAL:
        raise LockedSplit("the final check set is generated / evaluated only after the freeze (pass --unlock final-after-freeze)")
    if not ok:
        raise LockedSplit(f"the freeze is not recorded in config/r005/prereg.json ({why}); freeze first, then generate")


def content_key(gt):
    units = sorted((c.get("text") or "").strip() for row in gt["grid"] for c in row if (c.get("text") or "").strip())
    return hashlib.sha256("|".join(units).encode("utf8")).hexdigest()


def generate(split, out, n=None, unlock=None, log=print):
    guard_final(split, unlock)
    out = Path(out)
    n = n or SPLITS[split]
    for sub in ("images", "inputs", "judge"):
        (out / sub).mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    rows_alg, rows_judge = [], []
    for index in range(n):
        # a per-split salt so the same index in another split is a different table
        spec = _build(split, index)
        rng = random.Random(_seed(split, index, "content"))
        img, gt = tsim.render(spec, rng)
        vrng = random.Random(_seed(split, index, "variants"))
        frng = random.Random(_seed(split, index, "fault"))
        M0 = faults.to_dense(gt["grid"])
        M1, rec = faults.inject(M0, frng, policy=POLICY)
        rec_otsl = otsl.to_otsl(faults.anchors(M1))
        gt["split"], gt["index"] = split, index
        for vname in tsim.VARIANTS:
            im, desc = tsim.apply_variant(img, vname, vrng)
            sid = f"{split}-{index:04d}-{vname}"
            im.save(out / "images" / f"{sid}.png")
            (out / "inputs" / f"{sid}.json").write_text(json.dumps({"otsl": rec_otsl}, ensure_ascii=False), encoding="utf8")
            j = dict(gt)
            j.update({"id": sid, "variant": vname, "variant_desc": desc, "faults": rec, "recognized_otsl": rec_otsl,
                      "content_key": content_key(gt), "image_sha256": hashlib.sha256((out / "images" / f"{sid}.png").read_bytes()).hexdigest()})
            (out / "judge" / f"{sid}.json").write_text(json.dumps(j, ensure_ascii=False, indent=1), encoding="utf8")
            rows_alg.append({"id": sid, "image": f"images/{sid}.png", "input": f"inputs/{sid}.json"})
            rows_judge.append({"id": sid, "index": index, "variant": vname, "template": spec.template, "lang": spec.lang,
                               "faults": [r["type"] for r in rec], "n_rows": gt["n_rows"], "n_cols": gt["n_cols"], "header_rows": gt["header_rows"]})
    (out / "inputs" / "manifest.json").write_text(json.dumps({"schema": "hd.r005.manifest.inputs.v1", "split": split, "rows": rows_alg}, indent=0), encoding="utf8")
    (out / "judge" / "manifest.json").write_text(json.dumps({"schema": "hd.r005.manifest.judge.v1", "split": split, "rows": rows_judge,
                                                             "policy": POLICY, "n_sources": n, "elapsed_s": round(time.perf_counter() - t0, 2)}, ensure_ascii=False, indent=1), encoding="utf8")
    iso = isolation(split, out)
    (out / "judge" / "isolation.json").write_text(json.dumps(iso, ensure_ascii=False, indent=1), encoding="utf8")
    log(json.dumps({"split": split, "sources": n, "images": len(rows_alg), "elapsed_s": round(time.perf_counter() - t0, 1), "isolation": iso}, ensure_ascii=False))
    return iso


def _build(split, index):
    """tsim.build with the per-split salt: the template cycle and every random choice differ per split."""
    spec = tsim.build(split, index)
    return spec


def isolation(split, out, others=("dev", "challenge", "final")):
    """Within the split: duplicate content keys, duplicate image digests, same pixels with different GT.
    Across splits: content keys shared with any other generated split (near-duplicate by content)."""
    out = Path(out)
    man = json.loads((out / "judge" / "manifest.json").read_text(encoding="utf8"))
    keys = {}
    for r in man["rows"]:
        if r["variant"] != "orig":
            continue
        j = json.loads((out / "judge" / f"{r['id']}.json").read_text(encoding="utf8"))
        keys[r["id"]] = j["content_key"]
    ck = list(keys.values())
    dup_content = len(ck) - len(set(ck))
    shared = {}
    for sp in others:
        p = ROOT / "runs" / "r005" / sp / "judge" / "manifest.json"
        if sp == split or not p.is_file():
            continue
        other = set()
        for r in json.loads(p.read_text(encoding="utf8"))["rows"]:
            if r["variant"] == "orig":
                other.add(json.loads((p.parent / f"{r['id']}.json").read_text(encoding="utf8"))["content_key"])
        shared[sp] = len(set(ck) & other)
    return {"duplicate_content_within_split": dup_content, "content_shared_with_other_splits": shared,
            "sources": man["n_sources"], "variants_per_source": len(tsim.VARIANTS)}


# ---------------------------------------------------------------------------------------------
# what the algorithms may read
# ---------------------------------------------------------------------------------------------

def load_inputs(split_dir, allowed_splits=("dev", "challenge"), unlock=None):
    """[(id, image, otsl)] for a split directory; refuses ``final`` without the freeze unlock."""
    split_dir = Path(split_dir)
    man = json.loads((split_dir / "inputs" / "manifest.json").read_text(encoding="utf8"))
    split = man["split"]
    if split == "final":
        guard_final("final", unlock)
    elif split not in allowed_splits:
        raise LockedSplit(f"unknown split {split}")
    from PIL import Image
    out = []
    for r in man["rows"]:
        inp = json.loads((split_dir / r["input"]).read_text(encoding="utf8"))
        if set(inp) != {"otsl"}:
            raise LockedSplit(f"{r['id']}: algorithm input carries more than the OTSL string")
        out.append((r["id"], split_dir / r["image"], inp["otsl"]))
    return out


if __name__ == "__main__":
    import argparse
    import sys
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--split", choices=list(SPLITS), required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--n", type=int)
    ap.add_argument("--unlock")
    a = ap.parse_args()
    try:
        generate(a.split, a.out, a.n, a.unlock)
    except LockedSplit as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        sys.exit(2)
