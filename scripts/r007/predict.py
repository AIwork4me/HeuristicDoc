"""Anonymised prediction interface for the R007 pixel student. Never reads GT."""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from scripts.r007 import student


def read_model(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def predict_images(images_dir, out_path, policy="r", model_path=None, limit=None):
    images = sorted([p for p in Path(images_dir).iterdir() if p.suffix.lower() in (".png", ".jpg", ".jpeg")])
    if limit is not None:
        images = images[:limit]
    model = read_model(model_path) if policy == "rm" and model_path else None
    if policy == "rm" and model is None:
        raise ValueError("rm policy needs model")
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as f:
        for path in images:
            t = time.perf_counter()
            if policy == "r0":
                rec = student.r0_decide(path)
            elif policy == "rm":
                rec = student.decide_rm(path, model, model.get("threshold", 0.5))
            else:
                rec = student.decide(path)
            ms = (time.perf_counter() - t) * 1000.0
            row = {"id": path.stem, "take": rec["take"], "reason": rec["reason"],
                   "blocks": rec.get("blocks", []), "risk": rec.get("risk", []),
                   "geometry": rec.get("geometry", "identity"), "ms": ms}
            if "m_score" in rec:
                row["m_score"] = rec["m_score"]
            f.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    print("predict_wrote", len(images), out)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--images-dir", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--policy", choices=("r0", "r", "rm"), default="r")
    ap.add_argument("--model", type=Path)
    ap.add_argument("--limit", type=int)
    a = ap.parse_args()
    predict_images(a.images_dir, a.out, a.policy, a.model, a.limit)


if __name__ == "__main__":
    main()
